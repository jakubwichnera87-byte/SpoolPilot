"""Base interface and unified telemetry payload for SpoolPilot multi-vendor printer drivers."""

from __future__ import annotations

import io
import ipaddress
import logging
import math
import os
import re
import socket
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from PIL import Image

logger = logging.getLogger(__name__)

BADGE_VERIFIED = "Verified"
BADGE_BETA = "Beta"


def as_dict(val: Any) -> dict[str, Any]:
    """Return val if it is a dict, otherwise an empty dict."""
    return val if isinstance(val, dict) else {}


def finite_float(val: Any, default: float = 0.0) -> float:
    """Parse val into a finite float, returning default on invalid/NaN/Infinity."""
    if val is None or val == "" or isinstance(val, bool):
        return default
    try:
        fv = float(val)
        return fv if math.isfinite(fv) else default
    except (ValueError, TypeError):
        return default


def finite_float_or_none(val: Any) -> float | None:
    """Parse val into a finite float, or None on invalid/NaN/Infinity."""
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        fv = float(val)
        return fv if math.isfinite(fv) else None
    except (ValueError, TypeError):
        return None


def safe_int(val: Any, default: int = 0) -> int:
    """Parse val into a finite integer, returning default on invalid/NaN/Infinity."""
    fv = finite_float_or_none(val)
    if fv is None:
        return default
    try:
        return int(round(fv))
    except (ValueError, OverflowError):
        return default


def normalize_host_and_base_url(ip_or_url: str, port: int = 0, default_port: int = 80) -> tuple[str, int, str]:
    """Normalize raw IP, host:port, or http(s):// URL into (host, effective_port, base_url)."""
    raw = str(ip_or_url or "").strip()
    if not raw:
        return "", port or default_port, ""

    def _fmt_host(h: str) -> str:
        return f"[{h}]" if (":" in h and not h.startswith("[")) else h

    if "://" in raw:
        parsed = urlparse(raw)
        scheme = (parsed.scheme or "http").lower()
        if scheme not in ("http", "https"):
            scheme = "http"
        host = parsed.hostname or ""
        if not host:
            return "", int(port or 0) or default_port, ""
        path = (parsed.path or "").rstrip("/")
        try:
            parsed_port = parsed.port
        except ValueError:
            parsed_port = None
        if int(port or 0) > 0:
            eff_port = int(port)
        elif parsed_port:
            eff_port = parsed_port
        elif scheme == "https":
            eff_port = 443
        elif path:
            # Explicit http://host/subpath reverse-proxy URL (e.g. MainsailOS/nginx on port 80)
            eff_port = 80
        else:
            eff_port = default_port
        url_host = _fmt_host(host)
        if (scheme == "http" and eff_port == 80) or (scheme == "https" and eff_port == 443):
            base = f"{scheme}://{url_host}{path}"
        else:
            base = f"{scheme}://{url_host}:{eff_port}{path}"
        return host, eff_port, base.rstrip("/")

    raw_clean = raw.rstrip("/")
    path = ""
    if "/" in raw_clean:
        host_part, path_part = raw_clean.split("/", 1)
        host = host_part
        path = "/" + path_part.rstrip("/")
    else:
        host = raw_clean
    parsed_port = 0
    if host.startswith("[") and "]" in host:
        rb = host.index("]")
        tail = host[rb + 1 :]
        host = host[1:rb]
        if tail.startswith(":") and tail[1:].isdigit():
            parsed_port = int(tail[1:])
    elif ":" in host and host.count(":") == 1:
        h_part, p_part = host.split(":", 1)
        if p_part.isdigit():
            host = h_part
            parsed_port = int(p_part)

    eff_port = int(port) if int(port or 0) > 0 else (parsed_port or default_port)
    url_host = _fmt_host(host)
    if eff_port == 80:
        base = f"http://{url_host}{path}"
    else:
        base = f"http://{url_host}:{eff_port}{path}"
    return host, eff_port, base.rstrip("/")


def ensure_jpeg_bytes(raw_bytes: bytes | None) -> bytes | None:
    """Validate image bytes (JPEG/PNG/WebP) and normalize to JPEG for AI Spaghetti Guard."""
    if not raw_bytes or len(raw_bytes) < 64:
        return None
    if raw_bytes[:2] == b"\xff\xd8":
        return raw_bytes
    try:
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88)
        return buf.getvalue()
    except Exception:
        return None


@dataclass
class PrinterTelemetry:
    online: bool = False
    state: str = "OFFLINE"  # IDLE | PREPARE | RUNNING | PAUSE | FINISH | FAILED | OFFLINE
    progress_pct: int = 0
    layer: int = 0
    total_layers: int = 0
    nozzle_temp: float = 0.0
    nozzle_target: float = 0.0
    bed_temp: float = 0.0
    bed_target: float = 0.0
    chamber_temp: float | None = None
    filament_used_mm: float = 0.0
    filament_used_g: float = 0.0
    job_name: str = ""
    gcode_file: str = ""
    remaining_minutes: int = 0
    firmware_version: str = ""
    driver_type: str = "bambu"
    support_badge: str = BADGE_VERIFIED
    supports_ams: bool = False
    supports_chamber_light: bool = False
    raw_state: str = ""
    error_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BasePrinterDriver(ABC):
    """Abstract base class implemented by Bambu, Moonraker, PrusaLink, and OctoPrint drivers."""

    driver_type: str = "generic"
    support_badge: str = BADGE_BETA
    supports_ams: bool = False
    supports_chamber_light: bool = False
    default_port: int = 80

    def __init__(
        self,
        ip_address: str,
        port: int = 0,
        api_key: str = "",
        access_code: str = "",
        serial_number: str = "",
        camera_url: str = "",
        model_code: str = "",
        material_hint: str = "PLA",
        timeout_sec: float = 4.5,
    ) -> None:
        self.raw_ip = str(ip_address or "").strip()
        self.host, self.port, self.base_url = normalize_host_and_base_url(
            self.raw_ip, int(port or 0), self.default_port
        )
        self.api_key = str(api_key or "").strip()
        self.access_code = str(access_code or "").strip()
        self.serial_number = str(serial_number or "").strip()
        self.camera_url = str(camera_url or "").strip()
        self.model_code = str(model_code or "").strip()
        self.material_hint = str(material_hint or "PLA").strip() or "PLA"
        self.timeout_sec = float(timeout_sec)

    def _is_safe_camera_url(self, url: str) -> bool:
        """Validate camera snapshot / redirect URLs against SSRF (metadata, unspecified, cross-host loopback)."""
        raw = str(url or "").strip()
        if not raw:
            return False
        try:
            parsed = urlparse(raw)
        except ValueError:
            return False
        if (parsed.scheme or "").lower() not in ("http", "https"):
            return False
        host = (parsed.hostname or "").strip().lower().rstrip(".")
        if not host:
            return False
        if host in ("metadata.google.internal", "metadata.goog", "169.254.169.254", "fd00:ec2::254"):
            return False

        self_host = (self.host or "").strip().lower().rstrip(".")
        loopback_names = {"127.0.0.1", "localhost", "::1"}
        same_as_printer = bool(
            self_host
            and (host == self_host or (host in loopback_names and self_host in loopback_names))
        )

        def _ip_blocked(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
            if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
                return True
            if ip_obj.is_loopback and not same_as_printer:
                return True
            return False

        # Direct IPv4/IPv6 check
        try:
            ip_obj = ipaddress.ip_address(host)
            return not _ip_blocked(ip_obj)
        except ValueError:
            pass

        # Shorthand IPv4 check (e.g. 127.1, 2130706433, 0x7f000001)
        try:
            packed = socket.inet_aton(host)
            ip_obj = ipaddress.IPv4Address(packed)
            return not _ip_blocked(ip_obj)
        except OSError:
            pass

        if host == "localhost" or host.endswith(".localhost"):
            return same_as_printer

        try:
            infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
            for info in infos:
                addr_str = info[4][0]
                try:
                    resolved_ip = ipaddress.ip_address(addr_str.split("%", 1)[0])
                    if _ip_blocked(resolved_ip):
                        return False
                except ValueError:
                    continue
        except OSError as exc:
            logger.debug("Camera host DNS check skipped for %s: %s", host, exc)
        return True

    def resolve_camera_candidates(self, default_paths: list[str]) -> list[str]:
        """Build ordered list of candidate HTTP snapshot URLs (SSRF-filtered)."""
        candidates: list[str] = []
        url_host = f"[{self.host}]" if (":" in self.host and not self.host.startswith("[")) else self.host
        if self.camera_url:
            if "://" in self.camera_url:
                if self._is_safe_camera_url(self.camera_url):
                    candidates.append(self.camera_url)
            elif url_host:
                rel = self.camera_url if self.camera_url.startswith("/") else f"/{self.camera_url}"
                cand = f"{self.base_url}{rel}"
                if self._is_safe_camera_url(cand):
                    candidates.append(cand)
                http_cand = f"http://{url_host}{rel}"
                if http_cand not in candidates and self._is_safe_camera_url(http_cand):
                    candidates.append(http_cand)
        if url_host:
            for p in default_paths:
                url = p.format(host=url_host, base_url=self.base_url)
                if url not in candidates and self._is_safe_camera_url(url):
                    candidates.append(url)
        return candidates

    async def _fetch_http_snapshot(
        self,
        urls: list[str],
        headers: dict[str, str] | None = None,
        auth: httpx.Auth | None = None,
    ) -> bytes | None:
        verify_tls = str(os.environ.get("SPOOLPILOT_TLS_VERIFY", "")).strip().lower() in ("1", "true", "yes")
        for url in urls:
            if not url or not self._is_safe_camera_url(url):
                continue
            try:
                cur_url = url
                async with httpx.AsyncClient(timeout=self.timeout_sec, follow_redirects=False, verify=verify_tls) as client:
                    for _hop in range(5):
                        if not self._is_safe_camera_url(cur_url):
                            logger.warning("Blocked unsafe camera snapshot redirect/target URL: %s", cur_url)
                            break
                        target_host = (urlparse(cur_url).hostname or "").strip().lower()
                        same_host = bool(self.host and target_host and target_host == self.host.strip().lower())
                        req_headers: dict[str, str] = {}
                        for hk, hv in (headers or {}).items():
                            hkl = hk.lower()
                            if hkl == "accept" and "json" in str(hv).lower():
                                continue
                            if not same_host and hkl in ("x-api-key", "authorization"):
                                continue
                            req_headers[hk] = hv
                        req_headers.setdefault("Accept", "image/*,*/*;q=0.8")
                        req_auth = auth if same_host else None
                        async with client.stream("GET", cur_url, headers=req_headers, auth=req_auth) as resp:
                            if resp.status_code in (301, 302, 303, 307, 308):
                                loc = (resp.headers.get("location") or "").strip()
                                if not loc:
                                    break
                                next_url = urljoin(cur_url, loc)
                                if not self._is_safe_camera_url(next_url):
                                    logger.warning("Blocked SSRF camera redirect target: %s", next_url)
                                    break
                                cur_url = next_url
                                continue
                            if resp.status_code != 200:
                                break
                            ct_raw = resp.headers.get("content-type") or ""
                            ct = ct_raw.lower()
                            if "multipart/x-mixed-replace" in ct:
                                m_b = re.search(r'boundary\s*=\s*"?([^";\s]+)"?', ct_raw, re.IGNORECASE)
                                b_tok = m_b.group(1).lstrip("-") if m_b else ""
                                boundary_bytes = (b"--" + b_tok.encode("ascii", errors="ignore")) if b_tok else b""
                                buf = bytearray()
                                deadline = time.monotonic() + max(5.0, float(self.timeout_sec or 4.0) * 2.5)
                                async for chunk in resp.aiter_bytes(chunk_size=16384):
                                    if time.monotonic() > deadline:
                                        break
                                    buf.extend(chunk)
                                    start = buf.find(b"\xff\xd8")
                                    if start >= 0:
                                        if boundary_bytes:
                                            next_b = buf.find(boundary_bytes, start + 2)
                                            if next_b > start:
                                                part = bytes(buf[start:next_b])
                                                end_rel = part.rfind(b"\xff\xd9")
                                                if end_rel > 0:
                                                    return part[: end_rel + 2]
                                            # Also honor per-part Content-Length if present so we don't stall waiting for frame #2
                                            hdr_raw = bytes(buf[:start])
                                            m_cl = re.search(rb"content-length\s*:\s*(\d+)", hdr_raw, re.IGNORECASE)
                                            if m_cl:
                                                part_len = int(m_cl.group(1))
                                                if 2 <= part_len <= 10 * 1024 * 1024 and len(buf) >= start + part_len:
                                                    part = bytes(buf[start : start + part_len])
                                                    end_rel = part.rfind(b"\xff\xd9")
                                                    if end_rel > 0:
                                                        return part[: end_rel + 2]
                                        else:
                                            end = buf.find(b"\xff\xd9", start + 2)
                                            if end > start:
                                                return bytes(buf[start : end + 2])
                                    if len(buf) > 2 * 1024 * 1024:
                                        break
                                start = buf.find(b"\xff\xd8")
                                if start >= 0:
                                    end_last = buf.rfind(b"\xff\xd9", start + 2)
                                    if end_last > start:
                                        return bytes(buf[start : end_last + 2])
                            else:
                                raw_buf = bytearray()
                                max_snap = 10 * 1024 * 1024
                                deadline = time.monotonic() + max(5.0, float(self.timeout_sec or 4.0) * 2.5)
                                async for chunk in resp.aiter_bytes(chunk_size=32768):
                                    if time.monotonic() > deadline:
                                        raw_buf.clear()
                                        break
                                    raw_buf.extend(chunk)
                                    if len(raw_buf) > max_snap:
                                        raw_buf.clear()
                                        break
                                jpg = ensure_jpeg_bytes(bytes(raw_buf)) if raw_buf else None
                                if jpg:
                                    return jpg
                            break
            except Exception:
                continue
        return None

    @abstractmethod
    async def get_status(self) -> PrinterTelemetry:
        """Query live telemetry from the printer."""

    @abstractmethod
    async def pause(self) -> tuple[bool, str]:
        """Pause the active print job."""

    @abstractmethod
    async def resume(self) -> tuple[bool, str]:
        """Resume a paused print job."""

    @abstractmethod
    async def stop(self) -> tuple[bool, str]:
        """Cancel/stop the active print job."""

    @abstractmethod
    async def get_camera_snapshot(self) -> bytes | None:
        """Capture a single JPEG frame for AI Spaghetti Guard or finish photo."""

    async def get_slots(self) -> list[dict[str, Any]]:
        """Return hardware filament slots (single external mount for non-AMS printers)."""
        return [
            {
                "ams_id": 255,
                "slot_id": 0,
                "present": True,
                "is_external": True,
                "driver_type": self.driver_type,
            }
        ]

    async def test_connection(self) -> dict[str, Any]:
        """Non-destructive connectivity probe used by the Add-Printer Wizard."""
        status = await self.get_status()
        return {
            "ok": bool(status.online),
            "driver_type": self.driver_type,
            "support_badge": self.support_badge,
            "state": status.state,
            "firmware_version": status.firmware_version,
            "nozzle_temp": status.nozzle_temp,
            "bed_temp": status.bed_temp,
            "job_name": status.job_name,
            "message": (
                f"Connected ({self.driver_type.upper()} • {status.state})"
                if status.online
                else (status.error_message or f"Could not reach {self.base_url or self.raw_ip}")
            ),
        }
