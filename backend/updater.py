"""Built-in 1-Click GitHub Auto-Updater for SpoolPilot v8.2.0.

Security & Print-Safety Guardrails:
- Strict HTTPS download allowlist: ONLY allows GitHub release URLs from
  `https://github.com/jakubwichnera87-byte/SpoolPilot/` and
  `https://objects.githubusercontent.com/`.
- Never interrupts an active RUNNING/PREPARE print.
- Creates a verified `.zip` safety backup of `bambuspool.db` BEFORE downloading/launching any installer.
- Strict semantic version comparison (`8.10.0 > 8.2.0 > 8.1.1`).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import subprocess
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .db import BACKUPS_INTERNAL_DIR, DOWNLOADS_DIR, ensure_dirs, get_data_dir, get_db_path

logger = logging.getLogger(__name__)

GITHUB_REPO = "jakubwichnera87-byte/SpoolPilot"
GITHUB_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
CACHE_TTL_SECONDS = 6 * 3600  # 6 hours

ALLOWED_URL_PREFIXES = (
    f"https://github.com/{GITHUB_REPO}/",
    "https://objects.githubusercontent.com/",
)

_release_cache: dict[str, Any] = {
    "fetched_at": 0.0,
    "data": None,
}

_updater_state: dict[str, Any] = {
    "status": "idle",  # idle | backing_up | downloading | installing | ready | error
    "progress_pct": 0.0,
    "downloaded_bytes": 0,
    "total_bytes": 0,
    "downloaded_mb": 0.0,
    "total_mb": 0.0,
    "target_version": "",
    "asset_name": "",
    "file_path": "",
    "backup_path": "",
    "message": "",
    "error": None,
    "updated_at": None,
}


def parse_semver(ver: str | None) -> tuple[int, int, int]:
    if not ver:
        return (0, 0, 0)
    s = str(ver).strip().lstrip("vV")
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?", s)
    if not m:
        return (0, 0, 0)
    return (int(m.group(1) or 0), int(m.group(2) or 0), int(m.group(3) or 0))


def is_newer_version(latest: str | None, current: str | None) -> bool:
    return parse_semver(latest) > parse_semver(current)


def is_allowed_download_url(url: str | None) -> bool:
    """Strictly allow ONLY official SpoolPilot GitHub release URLs and objects.githubusercontent.com."""
    if not url or not isinstance(url, str):
        return False
    clean = url.strip()
    if not clean.startswith("https://"):
        return False
    parsed = urlparse(clean)
    if parsed.scheme != "https" or not parsed.netloc:
        return False
    if any(clean.startswith(pref) for pref in ALLOWED_URL_PREFIXES):
        return True
    return False


def get_updater_status() -> dict[str, Any]:
    return dict(_updater_state)


def _set_status(**kwargs: Any) -> None:
    _updater_state.update(kwargs)
    _updater_state["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _extract_release_assets(raw_release: dict[str, Any], current_version: str) -> dict[str, Any]:
    tag = str(raw_release.get("tag_name") or "").strip()
    latest_ver = tag.lstrip("vV") or "0.0.0"
    assets_raw = raw_release.get("assets") or []

    windows_exe: dict[str, Any] | None = None
    android_apk: dict[str, Any] | None = None
    streamdeck_plugin: dict[str, Any] | None = None

    for a in assets_raw:
        if not isinstance(a, dict):
            continue
        name = str(a.get("name") or "").strip()
        dl_url = str(a.get("browser_download_url") or "").strip()
        size_b = int(a.get("size") or 0)
        if not name or not is_allowed_download_url(dl_url):
            continue
        low = name.lower()
        entry = {
            "name": name,
            "url": dl_url,
            "size_bytes": size_b,
            "size_mb": round(size_b / (1024 * 1024), 2) if size_b > 0 else 0.0,
        }
        if low.startswith("spoolpilot_setup_v") and low.endswith(".exe"):
            windows_exe = entry
        elif low.startswith("spoolpilot-v") and low.endswith(".apk"):
            android_apk = entry
        elif low.startswith("spoolpilot-streamdeck-v") and low.endswith(".streamdeckplugin"):
            streamdeck_plugin = entry

    return {
        "ok": True,
        "current_version": current_version,
        "latest_version": latest_ver,
        "tag_name": tag or f"v{latest_ver}",
        "update_available": is_newer_version(latest_ver, current_version),
        "release_name": str(raw_release.get("name") or f"SpoolPilot v{latest_ver}"),
        "release_notes": str(raw_release.get("body") or ""),
        "html_url": str(raw_release.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases/latest"),
        "published_at": str(raw_release.get("published_at") or ""),
        "assets": {
            "windows_exe": windows_exe,
            "android_apk": android_apk,
            "streamdeck_plugin": streamdeck_plugin,
        },
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
    }


async def check_for_updates(
    current_version: str,
    force: bool = False,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    now_mono = time.monotonic()
    if (
        not force
        and _release_cache["data"] is not None
        and (now_mono - float(_release_cache["fetched_at"])) < CACHE_TTL_SECONDS
    ):
        cached = dict(_release_cache["data"])
        cached["current_version"] = current_version
        cached["update_available"] = is_newer_version(cached.get("latest_version"), current_version)
        cached["cached"] = True
        return cached

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"SpoolPilot/{current_version}",
    }
    own_client = http_client is None
    if own_client:
        http_client = httpx.AsyncClient(timeout=12.0, follow_redirects=True)
    try:
        resp = await http_client.get(GITHUB_LATEST_API, headers=headers)
        if resp.status_code != 200:
            return {
                "ok": False,
                "current_version": current_version,
                "update_available": False,
                "error": f"GitHub API returned HTTP {resp.status_code}",
            }
        parsed = _extract_release_assets(resp.json(), current_version)
        parsed["cached"] = False
        _release_cache["fetched_at"] = now_mono
        _release_cache["data"] = parsed
        return parsed
    except Exception as exc:
        logger.debug("GitHub update check failed: %s", exc)
        return {
            "ok": False,
            "current_version": current_version,
            "update_available": False,
            "error": str(exc),
        }
    finally:
        if own_client and http_client is not None:
            await http_client.aclose()


def create_pre_update_zip_backup() -> Path:
    """Create a verified `.zip` safety backup of the SQLite DB before launching any installer."""
    ensure_dirs()
    db_file = get_db_path()
    backup_dir = get_data_dir() / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    zip_path = backup_dir / f"pre_update_backup_{stamp}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if db_file.is_file():
            zf.write(db_file, arcname="bambuspool.db")
        else:
            zf.writestr("EMPTY_DB_MARKER.txt", "Created pre-update safety archive before first DB write.")
    # Verify zip integrity before returning!
    with zipfile.ZipFile(zip_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Pre-update safety backup failed integrity test: {bad}")
    return zip_path


async def _stream_verified_download(
    download_url: str,
    dest_path: Path,
    current_version: str,
    http_client: httpx.AsyncClient | None = None,
) -> Path:
    if not is_allowed_download_url(download_url):
        raise ValueError(f"Blocked untrusted download URL (outside GitHub allowlist): {download_url}")

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
    own_client = http_client is None
    if own_client:
        http_client = httpx.AsyncClient(timeout=180.0, follow_redirects=False)

    try:
        current_url = download_url
        hops = 0
        while hops < 5:
            hops += 1
            if not is_allowed_download_url(current_url):
                raise ValueError(f"Blocked redirect to untrusted domain: {current_url}")
            async with http_client.stream(
                "GET",
                current_url,
                headers={"User-Agent": f"SpoolPilot/{current_version}"},
            ) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location") or ""
                    if not is_allowed_download_url(loc):
                        raise ValueError(f"Blocked redirect to untrusted domain: {loc}")
                    current_url = loc
                    continue
                resp.raise_for_status()
                total = int(resp.headers.get("content-length") or 0)
                downloaded = 0
                with open(tmp_path, "wb") as fh:
                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        downloaded += len(chunk)
                        pct = round((downloaded / total) * 100.0, 1) if total > 0 else 0.0
                        _set_status(
                            status="downloading",
                            downloaded_bytes=downloaded,
                            total_bytes=total,
                            downloaded_mb=round(downloaded / (1024 * 1024), 2),
                            total_mb=round(total / (1024 * 1024), 2),
                            progress_pct=pct,
                        )
                break
        if not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            raise RuntimeError("Downloaded update file is empty.")
        tmp_path.replace(dest_path)
        return dest_path
    except Exception:
        if tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        raise
    finally:
        if own_client and http_client is not None:
            await http_client.aclose()


async def install_windows_update(
    current_version: str,
    printer_gcode_state: str = "IDLE",
    force_download_url: str | None = None,
    dry_run: bool = False,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Safely back up DB, download SpoolPilot_Setup_v*.exe from allowlisted GitHub, and launch silent Inno upgrade."""
    p_state = str(printer_gcode_state or "IDLE").upper()
    if p_state in ("RUNNING", "PREPARE"):
        msg = "Active print in progress! Wait until the print finishes before installing an update."
        _set_status(status="error", error=msg, message=msg)
        return {"ok": False, "printing_active": True, "error": msg}

    if force_download_url:
        dl_url = force_download_url.strip()
        if not is_allowed_download_url(dl_url):
            msg = "Blocked untrusted update URL (strict GitHub allowlist)."
            _set_status(status="error", error=msg, message=msg)
            return {"ok": False, "blocked": True, "error": msg}
        asset_name = Path(urlparse(dl_url).path).name or "SpoolPilot_Setup_update.exe"
        target_ver = ""
    else:
        info = await check_for_updates(current_version, force=True, http_client=http_client)
        if not info.get("ok"):
            return {"ok": False, "error": info.get("error") or "Update check failed"}
        exe_asset = (info.get("assets") or {}).get("windows_exe")
        if not exe_asset or not exe_asset.get("url"):
            return {"ok": False, "error": "No Windows Setup .exe found in the latest GitHub release."}
        dl_url = exe_asset["url"]
        asset_name = exe_asset["name"]
        target_ver = info.get("latest_version") or ""

    _set_status(
        status="backing_up",
        progress_pct=0.0,
        target_version=target_ver,
        asset_name=asset_name,
        message="Creating verified pre-update .zip safety backup…",
        error=None,
    )
    try:
        backup_path = await asyncio.get_running_loop().run_in_executor(None, create_pre_update_zip_backup)
        _set_status(
            status="downloading",
            backup_path=str(backup_path),
            message=f"Downloading {asset_name}…",
        )
        dl_dir = get_data_dir() / "downloads"
        dest_exe = dl_dir / asset_name
        await _stream_verified_download(dl_url, dest_exe, current_version, http_client=http_client)

        launch_cmd = [str(dest_exe), "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"]
        if dry_run or os.environ.get("PYTEST_CURRENT_TEST"):
            _set_status(
                status="ready",
                progress_pct=100.0,
                file_path=str(dest_exe),
                message=f"Verified & staged {asset_name} (dry-run / test mode — installer not launched).",
            )
            return {
                "ok": True,
                "dry_run": True,
                "launched": False,
                "command": launch_cmd,
                "file_path": str(dest_exe),
                "backup_path": str(backup_path),
                "target_version": target_ver,
            }

        _set_status(
            status="installing",
            progress_pct=100.0,
            file_path=str(dest_exe),
            message=f"Launching silent installer {asset_name}…",
        )
        subprocess.Popen(launch_cmd, close_fds=True)
        return {
            "ok": True,
            "launched": True,
            "file_path": str(dest_exe),
            "backup_path": str(backup_path),
            "target_version": target_ver,
        }
    except Exception as exc:
        _set_status(status="error", error=str(exc), message=str(exc))
        return {"ok": False, "error": str(exc)}


async def download_streamdeck_update(
    current_version: str,
    force_download_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    if force_download_url:
        dl_url = force_download_url.strip()
        if not is_allowed_download_url(dl_url):
            return {"ok": False, "blocked": True, "error": "Blocked untrusted download URL (strict GitHub allowlist)."}
        asset_name = Path(urlparse(dl_url).path).name or "SpoolPilot-StreamDeck.streamDeckPlugin"
        target_ver = ""
    else:
        info = await check_for_updates(current_version, force=True, http_client=http_client)
        if not info.get("ok"):
            return {"ok": False, "error": info.get("error") or "Update check failed"}
        sd_asset = (info.get("assets") or {}).get("streamdeck_plugin")
        if not sd_asset or not sd_asset.get("url"):
            return {"ok": False, "error": "No .streamDeckPlugin asset found in the latest GitHub release."}
        dl_url = sd_asset["url"]
        asset_name = sd_asset["name"]
        target_ver = info.get("latest_version") or ""

    try:
        dl_dir = get_data_dir() / "downloads"
        dest_file = dl_dir / asset_name
        await _stream_verified_download(dl_url, dest_file, current_version, http_client=http_client)
        _set_status(
            status="ready",
            progress_pct=100.0,
            file_path=str(dest_file),
            asset_name=asset_name,
            target_version=target_ver,
            message=f"Downloaded {asset_name}",
        )
        return {
            "ok": True,
            "asset_name": asset_name,
            "file_path": str(dest_file),
            "download_url": f"/api/updater/downloads/{asset_name}",
            "target_version": target_ver,
        }
    except Exception as exc:
        _set_status(status="error", error=str(exc), message=str(exc))
        return {"ok": False, "error": str(exc)}
