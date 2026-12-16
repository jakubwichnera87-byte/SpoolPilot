"""Implicit FTPS (port 990) client for Bambu Lab A1 / A1 Mini SD card access.

Works in BOTH LAN Only Mode AND Cloud Mode!
Handles:
- Downloading active .3mf files (including Cloud '2f' escaped filenames)
- Listing SD card models (/ and /cache) & Timelapse videos (/timelapse)
- Downloading any file from the printer's SD card directly to the browser
"""

from __future__ import annotations

import asyncio
import ftplib
import logging
import posixpath
import re
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from ftplib import FTP, FTP_TLS
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_ftp_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="bambuspool-ftp")
_working_skip_ssl_cache: dict[str, bool] = {}

SEARCH_DIRS = ("/", "/cache/", "/model/", "/data/")
ALLOWED_LIST_FOLDERS = {"all", "timelapse", "/", "/cache", "/model", "/data"}


def sanitize_sdcard_remote_path(raw_path: str) -> str | None:
    """Validate and normalize an SD card path against traversal, backslashes, and FTP CRLF injection."""
    if not raw_path or not isinstance(raw_path, str):
        return None
    if any(ch in raw_path for ch in ("\r", "\n", "\x00", "\\")):
        return None
    s = raw_path.strip()
    if not s.startswith("/") or ".." in s.split("/"):
        return None
    norm = posixpath.normpath(s)
    if not norm.startswith("/") or norm in ("/", "/.", "/..") or ".." in norm.split("/"):
        return None
    return norm


class ImplicitBambuFTPS(FTP_TLS):
    """Implicit FTPS on port 990 with PROT P session reuse + A1 PROT C fallback."""

    def __init__(self, skip_data_ssl: bool = False, **kwargs):
        super().__init__(**kwargs)
        self.skip_data_ssl = skip_data_ssl
        self.ssl_context = ssl.create_default_context()
        self.ssl_context.check_hostname = False
        self.ssl_context.verify_mode = ssl.CERT_NONE
        self.ssl_context.minimum_version = ssl.TLSVersion.TLSv1_2

    def connect(self, host: str = "", port: int = 990, timeout: float = 25.0, source_address=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        sock = socket.create_connection((host, port), timeout, source_address=source_address)
        try:
            self.sock = self.ssl_context.wrap_socket(sock, server_hostname=host)
            self.af = self.sock.family
            self.file = self.sock.makefile("r", encoding=self.encoding)
            self.welcome = self.getresp()
            return self.welcome
        except Exception:
            try:
                if self.sock is not None:
                    self.sock.close()
                else:
                    sock.close()
            except Exception as exc:
                logger.debug("FTPS socket close failed: %s", exc)
            self.sock = None
            raise

    def ntransfercmd(self, cmd, rest=None):
        conn, size = FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p and not self.skip_data_ssl:
            try:
                conn = self.ssl_context.wrap_socket(
                    conn,
                    server_hostname=self.host,
                    session=self.sock.session,
                )
            except Exception:
                try:
                    conn.close()
                except Exception as exc:
                    logger.debug("FTPS data connection close failed: %s", exc)
                raise
        return conn, size


class SDCardUnreachableError(ConnectionError):
    """Raised when the printer's FTPS control channel (port 990) cannot be reached or rejects the login."""


def _modes_for_ip(ip_address: str) -> list[bool]:
    cached = _working_skip_ssl_cache.get(ip_address)
    return [cached, not cached] if cached is not None else [False, True]


def _safe_local_filename(name: str) -> str:
    """Sanitize a remote SD filename so it is safe to create on Windows NTFS and POSIX."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(name or "")).strip(" .")
    return cleaned or "print_job.3mf"


def build_candidate_3mf_names(subtask_name: str | None, gcode_file: str | None) -> list[str]:
    """Generate candidate .3mf filenames including Cloud '2f' slash escaping."""
    candidates: list[str] = []

    raw_inputs: list[str] = []
    if subtask_name:
        s = re.sub(r"[\r\n\x00]+", "", subtask_name).strip()
        if s:
            raw_inputs.append(s)
            if "/" in s:
                raw_inputs.append(s.replace("/", "2f"))
    if gcode_file:
        base = re.sub(r"[\r\n\x00]+", "", gcode_file).strip().rsplit("/", 1)[-1]
        if base and not base.lower().startswith("plate_"):
            raw_inputs.append(base)

    for item in raw_inputs:
        clean = item.replace("\\", "_").strip()
        if not clean or clean in (".", "..") or ".." in clean.split("/"):
            continue
        lower = clean.lower()
        if lower.endswith(".gcode.3mf"):
            stem = clean[:-10]
            candidates.extend([clean, f"{stem}.3mf"])
        elif lower.endswith(".3mf"):
            stem = clean[:-4]
            candidates.extend([f"{stem}.gcode.3mf", clean])
        elif lower.endswith(".gcode"):
            stem = clean[:-6]
            candidates.extend([f"{stem}.gcode.3mf", f"{stem}.3mf"])
        else:
            candidates.extend([f"{clean}.gcode.3mf", f"{clean}.3mf"])

    extra = [c.replace(" ", "_") for c in candidates if " " in c]
    candidates.extend(extra)

    seen: set[str] = set()
    unique: list[str] = []
    for c in candidates:
        if c not in seen and "/" not in c and not any(ch in c for ch in ("\r", "\n", "\x00")):
            seen.add(c)
            unique.append(c)
    return unique


def _download_3mf_sync(
    ip_address: str,
    access_code: str,
    candidate_names: list[str],
    dest_dir: Path,
    timeout: float = 25.0,
) -> Path | None:
    dest_dir.mkdir(parents=True, exist_ok=True)

    import uuid

    for skip_data_ssl in _modes_for_ip(ip_address):
        ftp: ImplicitBambuFTPS | None = None
        control_ready = False
        had_err = False
        try:
            ftp = ImplicitBambuFTPS(skip_data_ssl=skip_data_ssl)
            ftp.connect(ip_address, 990, timeout=timeout)
            ftp.login("bblp", access_code)
            control_ready = True
            if skip_data_ssl:
                ftp.prot_c()
            else:
                ftp.prot_p()
            ftp.set_pasv(True)
            try:
                ftp.voidcmd("TYPE I")
            except Exception as exc:
                logger.debug("FTPS TYPE I command failed: %s", exc)

            had_data_error = False
            # 1. Direct path probes (fast SIZE check first)
            for name in candidate_names:
                if had_data_error:
                    break
                for directory in SEARCH_DIRS:
                    remote_path = f"{directory}{name}"
                    try:
                        sz = ftp.size(remote_path)
                        if sz is not None and sz <= 0:
                            continue
                    except ftplib.error_perm as sz_err:
                        if str(sz_err).startswith("550"):
                            continue
                    except Exception as exc:
                        logger.debug("FTPS SIZE probe failed for %s: %s", remote_path, exc)

                    local_path = dest_dir / _safe_local_filename(name)
                    tmp_path = dest_dir / f".tmp_{uuid.uuid4().hex[:8]}_{local_path.name}"
                    try:
                        with tmp_path.open("wb") as wf:
                            ftp.retrbinary(f"RETR {remote_path}", wf.write, blocksize=65536)
                        if tmp_path.is_file() and tmp_path.stat().st_size > 100:
                            tmp_path.replace(local_path)
                            _working_skip_ssl_cache[ip_address] = skip_data_ssl
                            logger.info(
                                "Downloaded 3MF over FTPS (prot_%s): %s (%d bytes)",
                                "c" if skip_data_ssl else "p",
                                remote_path,
                                local_path.stat().st_size,
                            )
                            return local_path
                        tmp_path.unlink(missing_ok=True)
                        had_data_error = True
                        break
                    except ftplib.error_perm as perm_err:
                        tmp_path.unlink(missing_ok=True)
                        if str(perm_err).startswith("550"):
                            continue
                        had_data_error = True
                        break
                    except OSError as os_err:
                        tmp_path.unlink(missing_ok=True)
                        had_data_error = True
                        logger.debug("FTPS transfer/IO error on %s (skip_ssl=%s): %s", remote_path, skip_data_ssl, os_err)
                        break
                    except Exception as dl_err:
                        tmp_path.unlink(missing_ok=True)
                        had_data_error = True
                        logger.debug("FTPS transfer error on %s (skip_ssl=%s): %s", remote_path, skip_data_ssl, dl_err)
                        break

            # 2. Directory listing fallback in /cache and /
            stems = [
                n[:-10].lower() if n.lower().endswith(".gcode.3mf") else n[:-4].lower()
                for n in candidate_names
                if len(n) > 4
            ]
            stems_set = {st for st in stems if st}
            long_stems = sorted((st for st in stems_set if len(st) >= 4), key=len, reverse=True)
            if stems_set and not had_data_error:
                for directory in ("/cache", "/"):
                    lines: list[str] = []
                    try:
                        ftp.retrlines(f"LIST {directory}", lines.append)
                    except ftplib.error_perm as perm_err:
                        if str(perm_err).startswith("550"):
                            continue
                        had_data_error = True
                        break
                    except Exception as list_err:
                        had_data_error = True
                        logger.debug("FTPS LIST error on %s (skip_ssl=%s): %s", directory, skip_data_ssl, list_err)
                        break
                    exact_fnames: list[str] = []
                    substr_fnames: list[str] = []
                    for line in lines:
                        parts = line.split(None, 8)
                        if len(parts) < 9 or parts[0].startswith("d"):
                            continue
                        fname = parts[8].strip()
                        if not fname.lower().endswith(".3mf") or any(ch in fname for ch in ("\r", "\n", "\x00", "/")):
                            continue
                        fl = fname.lower()
                        fl_stem = fl[:-10] if fl.endswith(".gcode.3mf") else fl[:-4]
                        if fl_stem in stems_set:
                            exact_fnames.append(fname)
                        elif any(st in fl_stem for st in long_stems):
                            substr_fnames.append(fname)
                    for fname in exact_fnames + substr_fnames:
                        remote_path = f"{directory.rstrip('/')}/{fname}"
                        local_path = dest_dir / _safe_local_filename(fname)
                        tmp_path = dest_dir / f".tmp_{uuid.uuid4().hex[:8]}_{local_path.name}"
                        try:
                            with tmp_path.open("wb") as wf:
                                ftp.retrbinary(f"RETR {remote_path}", wf.write, blocksize=65536)
                            if tmp_path.is_file() and tmp_path.stat().st_size > 100:
                                tmp_path.replace(local_path)
                                _working_skip_ssl_cache[ip_address] = skip_data_ssl
                                logger.info("Downloaded 3MF via LIST match: %s", remote_path)
                                return local_path
                            tmp_path.unlink(missing_ok=True)
                            had_data_error = True
                            break
                        except ftplib.error_perm as perm_err:
                            tmp_path.unlink(missing_ok=True)
                            if not str(perm_err).startswith("550"):
                                had_data_error = True
                                break
                        except Exception:
                            tmp_path.unlink(missing_ok=True)
                            had_data_error = True
                            break
                    if had_data_error:
                        break

            if had_data_error:
                had_err = True
                continue
            return None

        except ftplib.error_perm as auth_err:
            had_err = True
            if not control_ready:
                logger.warning("FTPS login rejected by %s: %s", ip_address, auth_err)
                return None
            logger.debug("FTPS PROT/data perm error (skip_ssl=%s) on %s: %s — retrying alternate mode", skip_data_ssl, ip_address, auth_err)
            continue
        except Exception as conn_err:
            had_err = True
            logger.debug("FTPS connection attempt (skip_ssl=%s) to %s failed: %s", skip_data_ssl, ip_address, conn_err)
            if not control_ready:
                break  # TCP/TLS control channel unreachable: retrying the other data-channel mode only doubles the wait
            continue
        finally:
            _close_ftp_safely(ftp, had_error=(not control_ready or had_err))
    return None


def _close_ftp_safely(ftp: ImplicitBambuFTPS | None, had_error: bool = False) -> None:
    if ftp is None:
        return
    if had_error:
        try:
            ftp.close()
        except Exception as exc:
            logger.debug("FTPS close failed after error: %s", exc)
        return
    try:
        if getattr(ftp, "sock", None) is not None:
            ftp.sock.settimeout(3.0)
        ftp.quit()
    except Exception:
        try:
            ftp.close()
        except Exception as exc:
            logger.debug("FTPS close failed after quit timeout: %s", exc)


def _list_sdcard_sync(ip_address: str, access_code: str, folder: str = "all") -> list[dict[str, Any]]:
    dirs_to_scan = ["/timelapse"] if folder == "timelapse" else (["/", "/cache", "/timelapse"] if folder == "all" else [folder])
    allowed_exts = (".3mf", ".gcode", ".avi", ".mp4", ".jpg", ".png")

    for skip_data_ssl in _modes_for_ip(ip_address):
        ftp: ImplicitBambuFTPS | None = None
        control_ready = False
        had_err = False
        try:
            ftp = ImplicitBambuFTPS(skip_data_ssl=skip_data_ssl)
            ftp.connect(ip_address, 990, timeout=20.0)
            ftp.login("bblp", access_code)
            control_ready = True
            if skip_data_ssl:
                ftp.prot_c()
            else:
                ftp.prot_p()
            ftp.set_pasv(True)
            try:
                ftp.voidcmd("TYPE I")
            except Exception as exc:
                logger.debug("FTPS TYPE I command failed: %s", exc)

            items: list[dict[str, Any]] = []
            listed_any = False
            had_data_error = False
            for d in dirs_to_scan:
                lines: list[str] = []
                try:
                    ftp.retrlines(f"LIST {d}", lines.append)
                    listed_any = True
                except ftplib.error_perm as perm_err:
                    if str(perm_err).startswith("550"):
                        continue
                    had_data_error = True
                    break
                except Exception as list_err:
                    had_data_error = True
                    logger.debug("FTPS LIST %s failed (skip_ssl=%s): %s", d, skip_data_ssl, list_err)
                    break
                for line in lines:
                    parts = line.split(None, 8)
                    if len(parts) < 9 or parts[0].startswith("d"):
                        continue
                    fname = parts[8].strip()
                    if not fname.lower().endswith(allowed_exts):
                        continue
                    try:
                        sz = int(parts[4])
                    except ValueError:
                        sz = 0
                    date_str = f"{parts[5]} {parts[6]} {parts[7]}"
                    rpath = f"{d.rstrip('/')}/{fname}" if d != "/" else f"/{fname}"
                    kind = "timelapse" if fname.lower().endswith((".avi", ".mp4")) else "model"
                    items.append(
                        {
                            "name": fname,
                            "remote_path": rpath,
                            "folder": d,
                            "size_bytes": sz,
                            "size_mb": round(sz / (1024 * 1024), 2),
                            "date_label": date_str,
                            "kind": kind,
                        }
                    )

            if not listed_any and had_data_error:
                had_err = True
                continue

            _working_skip_ssl_cache[ip_address] = skip_data_ssl
            items.sort(key=lambda x: (0 if x["kind"] == "timelapse" else 1, -x["size_bytes"]))
            return items
        except Exception as exc:
            had_err = True
            logger.debug("FTPS list failed (skip_ssl=%s): %s", skip_data_ssl, exc)
            if not control_ready:
                raise SDCardUnreachableError(str(exc) or type(exc).__name__) from exc
            continue
        finally:
            _close_ftp_safely(ftp, had_error=(not control_ready or had_err))
    return []


def _download_arbitrary_sync(ip_address: str, access_code: str, remote_path: str, dest_file: Path) -> bool:
    dest_file.parent.mkdir(parents=True, exist_ok=True)
    for skip_data_ssl in _modes_for_ip(ip_address):
        ftp: ImplicitBambuFTPS | None = None
        control_ready = False
        had_err = False
        try:
            ftp = ImplicitBambuFTPS(skip_data_ssl=skip_data_ssl)
            ftp.connect(ip_address, 990, timeout=30.0)
            ftp.login("bblp", access_code)
            control_ready = True
            if skip_data_ssl:
                ftp.prot_c()
            else:
                ftp.prot_p()
            ftp.set_pasv(True)
            try:
                ftp.voidcmd("TYPE I")
            except Exception as exc:
                logger.debug("FTPS TYPE I command failed: %s", exc)
            with dest_file.open("wb") as wf:
                ftp.retrbinary(f"RETR {remote_path}", wf.write, blocksize=65536)
            if dest_file.is_file() and dest_file.stat().st_size > 0:
                _working_skip_ssl_cache[ip_address] = skip_data_ssl
                return True
            dest_file.unlink(missing_ok=True)
        except Exception as exc:
            had_err = True
            dest_file.unlink(missing_ok=True)
            logger.debug("FTPS arbitrary download failed (%s): %s", remote_path, exc)
            if not control_ready:
                break
            continue
        finally:
            _close_ftp_safely(ftp, had_error=(not control_ready or had_err))
    return False


async def download_print_3mf(
    ip_address: str,
    access_code: str,
    subtask_name: str | None,
    gcode_file: str | None,
    dest_dir: Path,
) -> Path | None:
    candidates = build_candidate_3mf_names(subtask_name, gcode_file)
    if not candidates or not ip_address or not access_code:
        return None
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        _ftp_pool,
        _download_3mf_sync,
        ip_address,
        access_code,
        candidates,
        dest_dir,
        25.0,
    )


async def list_sdcard_files(ip_address: str, access_code: str, folder: str = "all") -> list[dict[str, Any]]:
    if not ip_address or not access_code:
        return []
    clean_folder = (folder or "all").strip()
    if clean_folder not in ALLOWED_LIST_FOLDERS:
        return []
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_ftp_pool, _list_sdcard_sync, ip_address, access_code, clean_folder)


async def download_sdcard_file(ip_address: str, access_code: str, remote_path: str, dest_file: Path) -> bool:
    safe_remote = sanitize_sdcard_remote_path(remote_path)
    if not ip_address or not access_code or not safe_remote:
        return False
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_ftp_pool, _download_arbitrary_sync, ip_address, access_code, safe_remote, dest_file)
