"""Native Bambu Lab A1 / A1 Mini Camera Service (Port 6000 TLS Chamber Protocol).

Bambu A1 Mini allows only ONE concurrent camera TCP connection on port 6000.
This module provides a single-connection fan-out broadcaster:
- Multiple browser/phone tabs can watch live MJPEG simultaneously over one printer socket.
- Snapshot requests reuse the buffered live frame if active, or perform a coalesced single-frame grab.
- Automatically disconnects from port 6000 8 seconds after the last viewer leaves.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import ssl
import struct
import time
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

from .db import ensure_dirs, get_data_dir

logger = logging.getLogger(__name__)

JPEG_START = b"\xff\xd8"
JPEG_END = b"\xff\xd9"


def _build_auth_packet(access_code: str) -> bytes:
    return struct.pack(
        "<II8s32s32s",
        0x40,
        0x3000,
        b"\x00" * 8,
        b"bblp".ljust(32, b"\x00"),
        access_code.encode("utf-8").ljust(32, b"\x00"),
    )


def _ssl_ctx() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


class CameraBroadcaster:
    def __init__(self) -> None:
        self._viewers: int = 0
        self._frame: bytes | None = None
        self._frame_ip: str = ""
        self._frame_id: int = 0
        self._frame_mono: float = 0.0
        self._frame_evs: dict[int, asyncio.Event] = {}
        self._worker_task: asyncio.Task | None = None
        self._locks: dict[int, asyncio.Lock] = {}
        self._ip: str = ""
        self._code: str = ""
        self._protocol: str = "tls_6000"
        self._active_tls_ip: str = ""

    def _get_lock(self) -> asyncio.Lock:
        lid = id(asyncio.get_running_loop())
        lock = self._locks.get(lid)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[lid] = lock
        return lock

    def _get_frame_ev(self) -> asyncio.Event:
        lid = id(asyncio.get_running_loop())
        ev = self._frame_evs.get(lid)
        if ev is None:
            ev = asyncio.Event()
            self._frame_evs[lid] = ev
        return ev

    def _pulse_frame_ev(self) -> None:
        try:
            lid = id(asyncio.get_running_loop())
        except RuntimeError:
            self._frame_evs.clear()
            return
        ev = self._frame_evs.get(lid)
        if ev is not None:
            ev.set()
        self._frame_evs[lid] = asyncio.Event()

    def configure(self, ip_address: str, access_code: str, protocol: str | None = None) -> None:
        target_changed = False
        if ip_address != self._ip or access_code != self._code:
            if ip_address != self._ip:
                self._frame = None
                self._frame_ip = ""
                self._frame_mono = 0.0
                target_changed = True
            self._ip = ip_address
            self._code = access_code
        if protocol and protocol != self._protocol:
            self._frame = None
            self._frame_ip = ""
            self._frame_mono = 0.0
            self._protocol = protocol
            target_changed = True
        elif protocol:
            self._protocol = protocol
        if target_changed:
            self._pulse_frame_ev()

    def _resolve_protocol(self, ip_address: str, protocol: str | None) -> str:
        if protocol:
            return protocol
        if ip_address == self._ip and self._protocol:
            return self._protocol
        return "tls_6000"

    async def get_snapshot(
        self,
        ip_address: str,
        access_code: str,
        timeout: float = 10.0,
        protocol: str | None = None,
        force_refresh: bool = False,
    ) -> bytes | None:
        eff_proto = self._resolve_protocol(ip_address, protocol)
        req_mono = time.monotonic()
        if (
            not force_refresh
            and self._frame
            and self._frame_ip == ip_address
            and self._protocol == eff_proto
            and (req_mono - self._frame_mono) < 3.0
        ):
            return self._frame

        async with self._get_lock():
            is_other_active_stream = bool(
                self._viewers > 0
                and self._worker_task is not None
                and not self._worker_task.done()
                and self._ip
                and self._ip != ip_address
            )
            if not is_other_active_stream:
                self.configure(ip_address, access_code, protocol=eff_proto)
            if (
                not force_refresh
                and self._frame
                and self._frame_ip == ip_address
                and (time.monotonic() - self._frame_mono) < 2.5
            ):
                return self._frame

            # Bambu A1/A1 Mini permits only 1 TCP socket on port 6000: if the live MJPEG worker
            # is actively streaming (or still holding the socket during its 8s idle grace window) on this IP,
            # wait for its next frame instead of opening a competing socket.
            worker_holding_port = (
                eff_proto == "tls_6000"
                and (self._viewers > 0 or self._active_tls_ip == ip_address)
                and self._worker_task is not None
                and not self._worker_task.done()
                and self._ip == ip_address
            )
            if worker_holding_port:
                deadline = time.monotonic() + max(1.0, float(timeout))
                while time.monotonic() < deadline:
                    if self._frame and self._frame_ip == ip_address:
                        if not force_refresh or self._frame_mono > req_mono:
                            return self._frame
                    if self._viewers <= 0 and self._active_tls_ip != ip_address:
                        break
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    try:
                        await asyncio.wait_for(self._get_frame_ev().wait(), timeout=min(rem, 2.0))
                    except asyncio.TimeoutError:
                        if self._worker_task is None or self._worker_task.done() or (self._viewers <= 0 and self._active_tls_ip != ip_address):
                            break
                if self._frame and self._frame_ip == ip_address and (not force_refresh or self._frame_mono > req_mono):
                    return self._frame
                # If worker is still actively serving/connecting on port 6000,
                # never open a competing socket (Bambu A1/A1 Mini only allows 1 connection on port 6000).
                if (self._viewers > 0 or self._active_tls_ip == ip_address) and self._worker_task is not None and not self._worker_task.done():
                    return self._frame if self._frame_ip == ip_address else None

            if eff_proto == "rtsps_322":
                frame = await self._capture_rtsps_frame(ip_address, access_code, timeout=timeout)
            else:
                frame = await self._capture_single_frame(ip_address, access_code, timeout=timeout)
            if frame and self._ip == ip_address:
                self._publish_frame(frame, frame_ip=ip_address)
            return frame

    async def save_finish_photo(
        self,
        ip_address: str,
        access_code: str,
        print_id: int,
        protocol: str | None = None,
    ) -> str | None:
        frame = await self.get_snapshot(ip_address, access_code, timeout=12.0, protocol=protocol)
        if not frame:
            return None
        ensure_dirs()
        photos_dir = get_data_dir() / "photos"
        photos_dir.mkdir(parents=True, exist_ok=True)
        fname = f"finish_{print_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
        dest: Path = photos_dir / fname
        dest.write_bytes(frame)
        logger.info("Saved finish photo %s (%d bytes)", fname, len(frame))
        return fname

    async def stream_mjpeg(
        self,
        ip_address: str,
        access_code: str,
        protocol: str | None = None,
    ) -> AsyncIterator[bytes]:
        eff_proto = self._resolve_protocol(ip_address, protocol)
        self.configure(ip_address, access_code, protocol=eff_proto)
        self._viewers += 1
        self._ensure_worker()
        last_sent_id = -1
        try:
            # Yield cached frame immediately if fresh
            if self._frame and self._frame_ip == ip_address and (time.monotonic() - self._frame_mono) < 5.0:
                last_sent_id = self._frame_id
                yield (
                    b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                    + str(len(self._frame)).encode()
                    + b"\r\n\r\n"
                    + self._frame
                    + b"\r\n"
                )
            while True:
                if self._ip != ip_address:
                    break
                if not (self._frame and self._frame_ip == ip_address and self._frame_id != last_sent_id):
                    try:
                        await asyncio.wait_for(self._get_frame_ev().wait(), timeout=8.0)
                    except asyncio.TimeoutError:
                        if self._ip != ip_address:
                            break
                        self._ensure_worker()
                        if not self._frame:
                            continue
                if self._ip != ip_address:
                    break
                if self._frame and self._frame_ip == ip_address and self._frame_id != last_sent_id:
                    last_sent_id = self._frame_id
                    chunk = self._frame
                    yield (
                        b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                        + str(len(chunk)).encode()
                        + b"\r\n\r\n"
                        + chunk
                        + b"\r\n"
                    )
                else:
                    await asyncio.sleep(0.12)
        finally:
            self._viewers = max(0, self._viewers - 1)

    def _publish_frame(self, jpeg: bytes, frame_ip: str | None = None) -> None:
        self._frame = jpeg
        self._frame_ip = frame_ip if frame_ip is not None else self._ip
        self._frame_id += 1
        self._frame_mono = time.monotonic()
        self._pulse_frame_ev()

    def _ensure_worker(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._stream_worker(), name="a1m-camera-worker")

    async def _stream_worker(self) -> None:
        idle_since: float | None = None
        while True:
            if self._viewers <= 0:
                if idle_since is None:
                    idle_since = time.monotonic()
                elif time.monotonic() - idle_since >= 8.0:
                    logger.debug("No active camera viewers for 8s — closing A1 Mini port 6000 stream.")
                    return
                await asyncio.sleep(0.5)
                continue
            idle_since = None

            if not self._ip or not self._code:
                await asyncio.sleep(2.0)
                continue

            conn_ip = self._ip
            conn_code = self._code
            conn_proto = self._protocol

            if conn_proto == "rtsps_322":
                try:
                    jpeg = await self._capture_rtsps_frame(conn_ip, conn_code, timeout=6.0)
                    if jpeg and self._ip == conn_ip:
                        self._publish_frame(jpeg, frame_ip=conn_ip)
                        await asyncio.sleep(0.35)
                    else:
                        await asyncio.sleep(3.0)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug("RTSPS camera worker poll error (%s): %s", conn_ip, exc)
                    await asyncio.sleep(3.0)
                continue

            writer = None
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(conn_ip, 6000, ssl=_ssl_ctx()),
                    timeout=10.0,
                )
                self._active_tls_ip = conn_ip
                writer.write(_build_auth_packet(conn_code))
                await writer.drain()
                logger.info("Opened live camera stream from A1 Mini (%s:6000)", conn_ip)

                while True:
                    if self._ip != conn_ip or self._code != conn_code or self._protocol != conn_proto:
                        logger.info("Camera target changed (%s -> %s) — reconnecting stream.", conn_ip, self._ip)
                        break
                    if self._viewers <= 0:
                        if idle_since is None:
                            idle_since = time.monotonic()
                        elif time.monotonic() - idle_since >= 8.0:
                            break
                    else:
                        idle_since = None

                    header = await asyncio.wait_for(reader.readexactly(16), timeout=12.0)
                    payload_size = struct.unpack("<I", header[0:4])[0]
                    if payload_size <= 0 or payload_size > 10_000_000:
                        break
                    jpeg = await asyncio.wait_for(reader.readexactly(payload_size), timeout=12.0)
                    if jpeg.startswith(JPEG_START) and self._ip == conn_ip:
                        self._publish_frame(jpeg, frame_ip=conn_ip)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("Camera stream reconnect (%s): %s", self._ip, exc)
                await asyncio.sleep(2.5)
            finally:
                if self._active_tls_ip == conn_ip:
                    self._active_tls_ip = ""
                if writer is not None:
                    try:
                        writer.close()
                        await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                    except Exception:
                        try:
                            writer.transport.abort()
                        except Exception:
                            pass

    async def _capture_single_frame(self, ip_address: str, access_code: str, timeout: float = 10.0) -> bytes | None:
        writer = None
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(ip_address, 6000, ssl=_ssl_ctx()),
                timeout=timeout,
            )
            writer.write(_build_auth_packet(access_code))
            await writer.drain()
            header = await asyncio.wait_for(reader.readexactly(16), timeout=timeout)
            payload_size = struct.unpack("<I", header[0:4])[0]
            if payload_size <= 0 or payload_size > 10_000_000:
                return None
            jpeg = await asyncio.wait_for(reader.readexactly(payload_size), timeout=timeout)
            return jpeg if jpeg.startswith(JPEG_START) else None
        except Exception as exc:
            logger.debug("Single camera frame grab failed (%s): %s", ip_address, exc)
            return None
        finally:
            if writer is not None:
                try:
                    writer.close()
                    await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                except Exception:
                    try:
                        writer.transport.abort()
                    except Exception:
                        pass

    async def _capture_rtsps_frame(self, ip_address: str, access_code: str, timeout: float = 10.0) -> bytes | None:
        """Grab a single JPEG frame over RTSPS port 322 (X1 / X1C / X1E / H2D) via ffmpeg, or fallback safely."""
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin:
            from urllib.parse import quote as _url_quote

            enc_code = _url_quote(str(access_code or ""), safe="")
            host_fmt = f"[{ip_address}]" if (":" in ip_address and not ip_address.startswith("[")) else ip_address
            rtsps_url = f"rtsps://bblp:{enc_code}@{host_fmt}:322/streaming/live/1"
            proc: asyncio.subprocess.Process | None = None
            try:
                proc = await asyncio.create_subprocess_exec(
                    ffmpeg_bin,
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-rtsp_transport",
                    "tcp",
                    "-i",
                    rtsps_url,
                    "-frames:v",
                    "1",
                    "-f",
                    "image2",
                    "-",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                stdout_data, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
                if stdout_data:
                    start_idx = stdout_data.find(JPEG_START)
                    end_idx = stdout_data.rfind(JPEG_END)
                    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
                        return stdout_data[start_idx : end_idx + 2]
                    if stdout_data.startswith(JPEG_START):
                        return stdout_data
            except asyncio.CancelledError:
                if proc is not None and proc.returncode is None:
                    try:
                        proc.kill()
                        await proc.wait()
                    except Exception:
                        pass
                raise
            except Exception as exc:
                logger.debug("RTSPS 322 ffmpeg frame grab failed (%s): %s", ip_address, exc)
                if proc is not None and proc.returncode is None:
                    try:
                        proc.kill()
                        await proc.wait()
                    except Exception:
                        pass

        # Fallback probe on TLS port 6000 (returns None cleanly without hanging if unsupported/unreachable)
        return await self._capture_single_frame(ip_address, access_code, timeout=min(timeout, 3.0))


camera_broadcaster = CameraBroadcaster()
