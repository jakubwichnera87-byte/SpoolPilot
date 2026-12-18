"""Bambu Lab Implicit TLS FTPS (port 990) client with A1/A1 Mini data-channel compatibility.

Zero `import *`. Supports:
- Implicit TLS on control channel (port 990 by default, or custom port for local emulator tests)
- Automatic encrypted data channel (`PROT P`) with seamless fallback to clear data channel (`PROT C`)
  for A1 / A1 Mini firmware where SSL data-channel session reuse can stall transfers
- Path traversal sanitization
- SD card `.3mf` / `.gcode.3mf` / `.gcode` browsing, active print `.3mf` discovery/download,
  direct `.3mf` upload for LAN print start, and cache cleanup.
"""

from __future__ import annotations

import asyncio
import ftplib
import logging
import os
import posixpath
import re
import socket
import ssl
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

ALLOWED_SD_EXTENSIONS: tuple[str, ...] = (".3mf", ".gcode", ".bbl")


def parse_host_and_ftps_port(ip_address: str, default_port: int = 990) -> tuple[str, int]:
    """Extract clean hostname/IP from `ip_address` and resolve FTPS port.

    Note: If `ip_address` includes an explicit port (`127.0.0.1:18883`), that port is the MQTT port,
    so FTPS still uses `SPOOLPILOT_FTPS_PORT` (if set) or `default_port` (990).
    """
    raw = str(ip_address or "").strip()
    if not raw:
        return "", default_port
    if "://" in raw:
        raw = raw.split("://", 1)[1]
    raw = raw.split("/", 1)[0].strip()
    host = raw
    if raw.startswith("[") and "]" in raw:
        host = raw[1 : raw.index("]")]
    elif raw.count(":") == 1:
        h_part, p_part = raw.split(":", 1)
        if p_part.isdigit():
            host = h_part
    env_port = str(os.environ.get("SPOOLPILOT_FTPS_PORT") or "").strip()
    eff_port = int(env_port) if env_port.isdigit() and int(env_port) > 0 else int(default_port or 990)
    return host.strip(), eff_port


def sanitize_remote_sd_path(remote_path: str, default_dir: str = "/cache") -> str:
    """Normalize an SD card path and reject any `..` traversal or null bytes."""
    raw = str(remote_path or "").replace("\\", "/").strip()
    if "\x00" in raw:
        raise ValueError("Invalid null byte in SD card path.")
    if not raw:
        raw = default_dir
    if not raw.startswith("/"):
        raw = f"{default_dir.rstrip('/')}/{raw}"
    norm = posixpath.normpath(raw)
    if not norm.startswith("/"):
        norm = "/" + norm
    if ".." in norm.split("/"):
        raise ValueError("Path traversal outside printer SD root is not allowed.")
    return norm


def _is_a1_family(model: str) -> bool:
    m = str(model or "").strip().lower()
    return "a1" in m or m in ("n1", "n2s")


def _build_ftps_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


class ImplicitBambuFTPS(ftplib.FTP_TLS):
    """Implicit TLS FTP client (wraps socket in SSL immediately upon TCP connect on port 990,
    and reuses TLS session on data channel when supported by Python/OpenSSL)."""

    def __init__(self, context: ssl.SSLContext | None = None, timeout: float = 15.0) -> None:
        super().__init__(context=context or _build_ftps_ssl_context(), timeout=timeout)
        self._sock_timeout = timeout

    def connect(self, host: str = "", port: int = 990, timeout: float = -999.0, source_address: Any = None) -> str:
        if host != "":
            self.host = host
        if port > 0:
            self.port = port
        eff_timeout = self._sock_timeout if timeout == -999.0 else timeout
        self.timeout = eff_timeout
        raw_sock = socket.create_connection((self.host, self.port), eff_timeout, source_address)
        self.af = raw_sock.family
        self.sock = self.context.wrap_socket(raw_sock, server_hostname=self.host)
        self.file = self.sock.makefile("r", encoding=self.encoding)
        self.welcome = self.getresp()
        return self.welcome

    def ntransfercmd(self, cmd: str, rest: Any = None) -> tuple[socket.socket, int | None]:
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            session = getattr(self.sock, "session", None)
            try:
                conn = self.context.wrap_socket(
                    conn,
                    server_hostname=self.host,
                    session=session,
                )
            except TypeError:
                conn = self.context.wrap_socket(conn, server_hostname=self.host)
        return conn, size


class FileAccessDenied(ftplib.error_perm):
    """The login succeeded. Rotating credentials cannot fix a refused data operation."""


def check_login(address, code):
    host, port = parse_host_and_ftps_port(address)
    ftps = ImplicitBambuFTPS(timeout=4)
    try:
        ftps.connect(host=host, port=port, timeout=4)
        ftps.login(user="bblp", passwd=code)
        return True
    except (OSError, ftplib.Error, ValueError):
        return False
    finally:
        ftps.close()


def _open_bambu_ftps_sync(
    host: str,
    port: int,
    access_code: str,
    *,
    prot_p: bool = True,
    timeout: float = 15.0,
) -> ImplicitBambuFTPS:
    ftps = ImplicitBambuFTPS(timeout=timeout)
    try:
        ftps.connect(host=host, port=port, timeout=timeout)
        ftps.login(user="bblp", passwd=str(access_code or "").strip())
        try:
            if prot_p:
                ftps.prot_p()
            else:
                ftps.voidcmd("PBSZ 0")
                ftps.prot_c()
        except ftplib.error_perm as exc:
            if str(exc).startswith("530"):
                raise FileAccessDenied("530 Data protection refused") from None
            raise
        ftps.set_pasv(True)
        return ftps
    except Exception:
        ftps.close()
        raise


def _run_with_prot_fallback(
    ip_address: str,
    access_code: str,
    fn: Any,
    *,
    model: str = "",
    timeout: float = 15.0,
    ftps_port: int = 0,
    retries: int = 2,
) -> Any:
    host, port = parse_host_and_ftps_port(ip_address, default_port=ftps_port or 990)
    if not host or not str(access_code or "").strip():
        raise ValueError("Printer LAN IP address and 8-digit Access Code are required for FTPS.")

    # A1 / A1 Mini prefers PROT C on data channel (control channel remains TLS-encrypted);
    # CoreXY (P1/X1/H2) prefers PROT P first and falls back to PROT C if data TLS stalls.
    prot_modes = [False, True] if _is_a1_family(model) else [True, False]
    last_exc: Exception | None = None

    for attempt in range(max(1, retries)):
        for use_prot_p in prot_modes:
            ftps: ImplicitBambuFTPS | None = None
            try:
                ftps = _open_bambu_ftps_sync(
                    host,
                    port,
                    access_code,
                    prot_p=use_prot_p,
                    timeout=timeout,
                )
                return fn(ftps)
            except ftplib.error_perm as exc:
                # 530 Login incorrect or 550 File not found — do not retry auth errors across modes unless 522/521 PROT
                msg = str(exc)
                last_exc = exc
                if msg.startswith("530"):
                    if ftps is not None:
                        raise FileAccessDenied("530 File operation refused") from None
                    raise
                if not any(msg.startswith(code) for code in ("521", "522", "425", "426")):
                    raise
            except Exception as exc:
                last_exc = exc
            finally:
                if ftps is not None:
                    try:
                        ftps.quit()
                    except Exception:
                        try:
                            ftps.close()
                        except Exception:
                            pass
        if attempt + 1 < retries:
            time.sleep(0.6)

    assert last_exc is not None
    raise last_exc


def _parse_ftp_list_line(line: str, parent_dir: str) -> dict[str, Any] | None:
    raw = line.strip()
    if not raw or raw.startswith("total "):
        return None
    parts = raw.split(None, 8)
    if len(parts) < 9:
        return None
    perms, _links, _owner, _group, size_s, mon, day, time_or_yr, name = parts
    if name in (".", ".."):
        return None
    is_dir = perms.startswith("d")
    try:
        size_b = int(size_s)
    except ValueError:
        size_b = 0
    full_path = posixpath.join(parent_dir, name)
    return {
        "name": name,
        "path": full_path,
        "is_dir": is_dir,
        "size_bytes": size_b,
        "modified_hint": f"{mon} {day} {time_or_yr}",
    }


def _list_files_sync(
    ip_address: str,
    access_code: str,
    directory: str = "/cache",
    model: str = "",
    ftps_port: int = 0,
) -> list[dict[str, Any]]:
    clean_dir = sanitize_remote_sd_path(directory, default_dir="/")

    def _op(ftps: ImplicitBambuFTPS) -> list[dict[str, Any]]:
        lines: list[str] = []
        try:
            ftps.cwd(clean_dir)
            ftps.retrlines("LIST", lines.append)
        except ftplib.error_perm:
            return []

        items: list[dict[str, Any]] = []
        if lines:
            for ln in lines:
                parsed = _parse_ftp_list_line(ln, clean_dir)
                if not parsed:
                    continue
                if parsed["is_dir"]:
                    continue
                low = parsed["name"].lower()
                if any(low.endswith(ext) for ext in ALLOWED_SD_EXTENSIONS):
                    items.append(parsed)
        else:
            # Fallback to NLST if server outputs empty/non-standard LIST
            try:
                names = ftps.nlst()
            except Exception:
                names = []
            for nm in names:
                base = posixpath.basename(nm.strip())
                low = base.lower()
                if base and any(low.endswith(ext) for ext in ALLOWED_SD_EXTENSIONS):
                    sz = 0
                    try:
                        sz = int(ftps.size(base) or 0)
                    except Exception:
                        sz = 0
                    items.append(
                        {
                            "name": base,
                            "path": posixpath.join(clean_dir, base),
                            "is_dir": False,
                            "size_bytes": sz,
                            "modified_hint": "",
                        }
                    )
        items.sort(key=lambda x: (x["name"].lower().endswith(".3mf"), x["size_bytes"]), reverse=True)
        return items

    return _run_with_prot_fallback(
        ip_address,
        access_code,
        _op,
        model=model,
        timeout=12.0,
        ftps_port=ftps_port,
    )


async def ftps_probe(
    ip_address: str,
    access_code: str,
    *,
    timeout: float = 4.0,
    ftps_port: int = 0,
) -> dict[str, Any]:
    host, port = parse_host_and_ftps_port(ip_address, default_port=ftps_port or 990)
    if not host or not str(access_code or "").strip():
        return {"ok": False, "error": "Missing IP or Access Code"}

    def _probe() -> dict[str, Any]:
        t0 = time.monotonic()
        ftps = _open_bambu_ftps_sync(host, port, access_code, prot_p=False, timeout=timeout)
        try:
            pwd = ftps.pwd()
            return {
                "ok": True,
                "host": host,
                "port": port,
                "pwd": pwd,
                "latency_ms": round((time.monotonic() - t0) * 1000.0, 1),
            }
        finally:
            try:
                ftps.quit()
            except Exception:
                ftps.close()

    try:
        return await asyncio.get_running_loop().run_in_executor(None, _probe)
    except Exception as exc:
        return {"ok": False, "host": host, "port": port, "error": f"{type(exc).__name__}: {exc}"}


async def ftps_list_files(
    ip_address: str,
    access_code: str,
    *,
    directory: str = "/cache",
    model: str = "",
    ftps_port: int = 0,
) -> list[dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: _list_files_sync(ip_address, access_code, directory=directory, model=model, ftps_port=ftps_port),
    )


async def ftps_download_file(
    ip_address: str,
    access_code: str,
    remote_path: str,
    dest_path: Path,
    *,
    model: str = "",
    ftps_port: int = 0,
) -> Path:
    clean_remote = sanitize_remote_sd_path(remote_path, default_dir="/cache")
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    def _op(ftps: ImplicitBambuFTPS) -> Path:
        tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
        with tmp_path.open("wb") as fh:
            ftps.retrbinary(f"RETR {clean_remote}", fh.write, blocksize=65536)
        tmp_path.replace(dest_path)
        return dest_path

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: _run_with_prot_fallback(
            ip_address,
            access_code,
            _op,
            model=model,
            timeout=45.0,
            ftps_port=ftps_port,
        ),
    )


async def ftps_upload_file(
    ip_address: str,
    access_code: str,
    local_path: Path,
    remote_filename: str | None = None,
    *,
    remote_dir: str = "/cache",
    model: str = "",
    ftps_port: int = 0,
) -> dict[str, Any]:
    if not local_path.is_file():
        raise FileNotFoundError(f"Local file not found: {local_path}")
    raw_name = posixpath.basename(str(remote_filename or local_path.name).replace("\\", "/").strip())
    safe_name = re.sub(r"[^A-Za-z0-9._\- ()+\[\]]+", "_", raw_name).strip() or "SpoolPilot_Job.gcode.3mf"
    clean_dir = sanitize_remote_sd_path(remote_dir, default_dir="/cache")
    target_path = sanitize_remote_sd_path(posixpath.join(clean_dir, safe_name), default_dir="/cache")
    file_size = local_path.stat().st_size

    def _op(ftps: ImplicitBambuFTPS) -> dict[str, Any]:
        if clean_dir != "/":
            try:
                ftps.cwd(clean_dir)
            except ftplib.error_perm:
                try:
                    ftps.mkd(clean_dir)
                except Exception:
                    pass
                ftps.cwd(clean_dir)
        else:
            ftps.cwd("/")
        with local_path.open("rb") as fh:
            ftps.storbinary(f"STOR {safe_name}", fh, blocksize=65536)
        return {
            "ok": True,
            "remote_dir": clean_dir,
            "remote_filename": safe_name,
            "remote_path": target_path,
            "size_bytes": file_size,
        }

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: _run_with_prot_fallback(
            ip_address,
            access_code,
            _op,
            model=model,
            timeout=90.0,
            ftps_port=ftps_port,
        ),
    )


async def ftps_delete_file(
    ip_address: str,
    access_code: str,
    remote_path: str,
    *,
    model: str = "",
    ftps_port: int = 0,
) -> bool:
    clean_remote = sanitize_remote_sd_path(remote_path, default_dir="/cache")

    def _op(ftps: ImplicitBambuFTPS) -> bool:
        ftps.delete(clean_remote)
        return True

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: _run_with_prot_fallback(
            ip_address,
            access_code,
            _op,
            model=model,
            timeout=15.0,
            ftps_port=ftps_port,
        ),
    )


def _norm_stem(s: str) -> str:
    txt = posixpath.basename(str(s or "").replace("\\", "/").strip()).lower()
    for suf in (".gcode.3mf", ".3mf", ".gcode"):
        if txt.endswith(suf):
            txt = txt[: -len(suf)]
            break
    return txt.casefold().strip()


async def ftps_find_and_download_active_3mf(
    *,
    ip_address: str,
    access_code: str,
    subtask_name: str,
    gcode_file: str,
    dest_dir: Path,
    model: str = "",
    ftps_port: int = 0,
    report: Any = None,
    digest: str = "",
) -> Path | None:
    """Locate and download the active print's `.3mf` / `.gcode.3mf` from the printer SD card over FTPS."""
    host, _ = parse_host_and_ftps_port(ip_address, default_port=ftps_port or 990)
    if not host or not str(access_code or "").strip():
        return None

    wanted_stems: list[str] = []
    is_archive = str(gcode_file or "").strip().lower().endswith(".3mf")
    valid_title = not any(c in subtask_name for c in ("/", chr(92), "\r", "\n"))
    for raw in (gcode_file, subtask_name if valid_title and not is_archive else ""):
        st = _norm_stem(raw)
        if st and not re.fullmatch(r"plate_\d+", st) and st not in wanted_stems:
            wanted_stems.append(st)

    # Direct exact candidate paths first if gcode_file itself points to a .3mf
    direct_candidates: list[str] = []
    gf_clean = str(gcode_file or "").replace("\\", "/").strip()
    if gf_clean.lower().endswith(".3mf"):
        direct_candidates.append(gf_clean if gf_clean.startswith("/") else f"/cache/{gf_clean}")
        if not gf_clean.startswith("/"):
            direct_candidates.append(f"/{gf_clean}")
    if valid_title and not is_archive and subtask_name.strip():
        sn = posixpath.basename(subtask_name.strip())
        for cand in (f"/cache/{sn}.gcode.3mf", f"/cache/{sn}.3mf", f"/{sn}.gcode.3mf", f"/{sn}.3mf"):
            if cand not in direct_candidates:
                direct_candidates.append(cand)

    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time() * 1000)

    def record(reason):
        if report:
            report(reason)

    def failed(exc):
        if isinstance(exc, FileAccessDenied):
            record("denied")
            return True
        if isinstance(exc, ftplib.error_perm) and str(exc).startswith("530"):
            record("auth")
            return True
        if isinstance(exc, (ConnectionError, socket.gaierror, TimeoutError, ssl.SSLError)):
            record("network")
            return True
        return False

    async def download(remote):
        safe = sanitize_remote_sd_path(remote)
        dest = dest_dir / f"lan_active_{stamp}_{time.monotonic_ns()}.gcode.3mf"
        try:
            await ftps_download_file(ip_address, access_code, safe, dest, model=model, ftps_port=ftps_port)
            if dest.is_file() and dest.stat().st_size > 128:
                if not digest:
                    return dest
                from .job_file import verified
                if await asyncio.to_thread(verified,dest,digest):
                    return dest
                record("mismatch")
            dest.unlink(missing_ok=True)
            return None
        finally:
            dest.with_suffix(dest.suffix + ".part").unlink(missing_ok=True)

    for candidate in direct_candidates:
        try:
            found = await download(candidate)
            if found:
                return found
        except Exception as exc:
            if failed(exc):
                return None

    # A substring or a generic plate_1.gcode can belong to a different job.
    matches = set()
    listed = False
    for folder in ("/cache", "/", "/model", "/data"):
        try:
            entries = await ftps_list_files(ip_address, access_code, directory=folder, model=model, ftps_port=ftps_port)
            listed = True
        except Exception as exc:
            if failed(exc):
                return None
            continue
        for item in entries:
            name = str(item.get("name") or "")
            if name.lower().endswith(".3mf") and _norm_stem(name) in wanted_stems and item.get("path"):
                matches.add(item["path"])
    if len(matches) == 1:
        try:
            found = await download(matches.pop())
            if found:
                return found
        except Exception as exc:
            if failed(exc):
                return None
        record("transfer")
    else:
        record("ambiguous" if matches else "missing_file" if listed else "transfer")
    return None


def slice_hint(raw: bytes, plate_index: int) -> dict | None:
    """An unbound metadata file may be stale. Only propose a single feed for review."""
    import math
    from xml.etree import ElementTree
    from ..threemf import _read_plate_idx
    if not plate_index or len(raw) > 1024*1024 or b"<!DOCTYPE" in raw:
        return None
    try:
        root = ElementTree.fromstring(raw)
        plates = [p for p in root.iter("plate") if _read_plate_idx(p) == plate_index]
        if len(plates) != 1:
            return None
        filaments = [(f, float(f.get("used_g", ""))) for f in plates[0].findall("filament")]
        if any(not math.isfinite(g) or g < 0 for _, g in filaments):
            return None
        active = [(f, g) for f, g in filaments if g > 0]
        if len(active) != 1:
            return None
        f, grams = active[0]
        if not 0 < round(grams, 2) <= 10000:
            return None
        return dict(name="FTPS · slice_info.config", plate=plate_index, grams=round(grams, 2),
                    material=(f.get("type") or "").strip()[:80])
    except (ElementTree.ParseError, ValueError, LookupError):
        return None


async def ftps_slice_hint(ip_address, access_code, model, plate_index):
    def read(ftp):
        for folder in ("/data/Metadata", "/Metadata"):
            raw = bytearray()

            def append(chunk):
                if len(raw) + len(chunk) > 1024*1024:
                    raise ValueError("Oversized metadata")
                raw.extend(chunk)
            try:
                ftp.retrbinary(f"RETR {folder}/slice_info.config", append)
                return slice_hint(bytes(raw), plate_index)
            except ftplib.error_perm as exc:
                if not str(exc).startswith("550"):
                    raise
        return None

    try:
        return await asyncio.to_thread(_run_with_prot_fallback, ip_address, access_code, read,
                                       model=model, timeout=5, retries=1)
    except (OSError, ftplib.Error, ValueError):
        return None
