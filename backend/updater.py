"""Built-in 1-Click GitHub Auto-Updater for SpoolPilot v8.2.0.

Security & Print-Safety Guardrails:
- Strict HTTPS download allowlist: ONLY allows GitHub release URLs from
  `https://github.com/jakubwichnera87-byte/SpoolPilot/releases/`. GitHub's asset CDN hosts
  (`objects.githubusercontent.com`, `release-assets.githubusercontent.com`) are accepted ONLY as
  redirect targets of such a URL, never as a caller-supplied starting URL (they serve every repo's assets).
- Verifies the asset's SHA-256 against the `digest` GitHub publishes for it, when available.
- Allows updating even while a print is active (SpoolPilot re-attaches cleanly to the ongoing print after restart).
- Creates a verified `.zip` safety backup of `bambuspool.db` BEFORE downloading/launching any installer.
- Strict semantic version comparison (`8.10.0 > 8.2.0 > 8.1.1`).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import posixpath
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import httpx

from .db import BACKUPS_INTERNAL_DIR, DOWNLOADS_DIR, ensure_dirs, get_data_dir, get_db_path

logger = logging.getLogger(__name__)

GITHUB_REPO = "jakubwichnera87-byte/SpoolPilot"
GITHUB_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_ALPHA_TAG_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/tags/alpha-latest"
GITHUB_RELEASES_LIST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=10"
CACHE_TTL_SECONDS = 6 * 3600  # 6 hours

ALLOWED_URL_PREFIXES = (
    f"https://github.com/{GITHUB_REPO}/",
    "https://objects.githubusercontent.com/",
    "https://release-assets.githubusercontent.com/",
)
GITHUB_ASSET_CDN_HOSTS = ("objects.githubusercontent.com", "release-assets.githubusercontent.com")
ACTIVE_PRINT_STATES = ("RUNNING", "PREPARE", "PAUSE", "SLICING")

_release_cache: dict[str, dict[str, Any]] = {
    "stable": {"fetched_at": 0.0, "data": None},
    "alpha": {"fetched_at": 0.0, "data": None},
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


def normalize_channel(channel: str | None) -> str:
    return "alpha" if str(channel or "").strip().lower() == "alpha" else "stable"


def clear_release_cache() -> None:
    for key in ("stable", "alpha"):
        _release_cache[key] = {"fetched_at": 0.0, "data": None}


def get_installed_build_info(current_version: str, base_dir: Path | None = None) -> dict[str, str]:
    """Read optional build_info.json packaged into alpha/cloud builds, falling back to stable defaults."""
    candidates: list[Path] = []
    if base_dir is not None:
        candidates.append(Path(base_dir) / "build_info.json")
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "build_info.json")
    repo_root = Path(__file__).resolve().parent.parent
    candidates.append(repo_root / "build_info.json")
    candidates.append(Path(__file__).resolve().parent / "build_info.json")

    for cand in candidates:
        try:
            if cand.is_file():
                raw = json.loads(cand.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    raw_ver = str(raw.get("version") or "").strip()
                    if raw_ver and current_version and parse_semver(raw_ver) != parse_semver(current_version):
                        logger.debug(
                            "Ignoring stale build_info.json at %s (version=%s != current=%s)",
                            cand,
                            raw_ver,
                            current_version,
                        )
                        continue
                    return {
                        "version": raw_ver or str(current_version).strip(),
                        "channel": normalize_channel(raw.get("channel")),
                        "commit_sha": str(raw.get("commit_sha") or raw.get("build_sha") or "").strip().lower()[:12],
                        "built_at": str(raw.get("built_at") or "").strip(),
                    }
        except Exception as exc:
            logger.debug("Ignoring unreadable build_info.json at %s: %s", cand, exc)

    return {
        "version": str(current_version),
        "channel": "stable",
        "commit_sha": "",
        "built_at": "",
    }


def extract_build_sha(raw_release: dict[str, Any]) -> str:
    """Extract short commit SHA from release body/name (e.g. `Build SHA: `abc1234`` or `**Build SHA:** `abc1234``)."""
    body = str(raw_release.get("body") or "")
    name = str(raw_release.get("name") or "")
    for text in (body, name):
        for pat in (
            r"Build\s+SHA[*:\s`]+([0-9a-fA-F]{7,40})\b",
            r"commit(?:_sha)?[*:\s=`]+([0-9a-fA-F]{7,40})\b",
            r"\bsha\s*[:=][*\s`]*([0-9a-fA-F]{7,40})\b",
        ):
            m = re.search(pat, text, flags=re.IGNORECASE)
            if m:
                return m.group(1).lower()[:12]
    target = str(raw_release.get("target_commitish") or "").strip()
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", target):
        return target.lower()[:12]
    return ""


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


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
    """Allow official SpoolPilot GitHub release URLs and GitHub's asset CDN (valid as a redirect target only).

    Use `is_allowed_initial_download_url` for any URL that starts a download: the CDN hosts serve assets of
    EVERY GitHub repository, so they must only be reached by following a redirect from this repo's release URL.
    """
    if not url or not isinstance(url, str):
        return False
    clean = url.strip()
    if not clean or not clean.startswith("https://"):
        return False
    if any(ord(ch) < 32 or ord(ch) == 127 or ch in (" ", "\\") for ch in clean):
        return False

    try:
        parsed = urlparse(clean)
        port = parsed.port
    except ValueError:
        return False

    if parsed.scheme != "https" or not parsed.netloc:
        return False
    if parsed.username is not None or parsed.password is not None or port is not None:
        return False

    host = (parsed.hostname or "").lower()
    if host != "github.com" and host not in GITHUB_ASSET_CDN_HOSTS:
        return False
    if parsed.netloc.lower() != host:
        return False

    raw_path = parsed.path or ""
    if not raw_path.startswith("/"):
        return False

    decoded_once = unquote(raw_path)
    decoded_twice = unquote(decoded_once)
    for candidate_path in (raw_path, decoded_once, decoded_twice):
        if "\\" in candidate_path or "//" in candidate_path:
            return False
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in candidate_path):
            return False
        segments = candidate_path.split("/")
        if any(seg in (".", "..") for seg in segments):
            return False

    norm_path = posixpath.normpath(decoded_once)
    if not norm_path.startswith("/") or ".." in norm_path.split("/"):
        return False

    if host == "github.com":
        required_prefix = f"/{GITHUB_REPO}/releases/"
        return norm_path.startswith(required_prefix) and len(norm_path) > len(required_prefix)

    # host is one of GITHUB_ASSET_CDN_HOSTS
    return len(norm_path) > 1


def is_allowed_initial_download_url(url: str | None) -> bool:
    """Strict check for a URL that STARTS a download: only this repo's `github.com/.../releases/` paths."""
    if not is_allowed_download_url(url):
        return False
    return (urlparse(str(url).strip()).hostname or "").lower() == "github.com"


def _parse_sha256_digest(raw: Any) -> str:
    """Return a lowercase hex SHA-256 from GitHub's asset `digest` ("sha256:<hex>"), or "" when absent/invalid."""
    val = str(raw or "").strip().lower()
    if val.startswith("sha256:"):
        val = val[len("sha256:"):]
    return val if re.fullmatch(r"[0-9a-f]{64}", val) else ""


def _resolve_download_target(dl_dir: Path, raw_name: str | None) -> tuple[str, Path]:
    """Sanitize an update asset filename and guarantee the target stays strictly inside dl_dir."""
    cleaned = str(raw_name or "").strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or "\x00" in cleaned:
        raise ValueError(f"Unsafe update asset filename rejected: {raw_name!r}")
    safe_name = Path(cleaned).name
    if not safe_name or safe_name in (".", "..") or safe_name != cleaned:
        raise ValueError(f"Unsafe update asset filename rejected: {raw_name!r}")
    dl_root = dl_dir.resolve()
    dest_path = (dl_root / safe_name).resolve()
    if not dest_path.is_relative_to(dl_root) or dest_path == dl_root:
        raise ValueError(f"Download target escapes downloads directory: {raw_name!r}")
    return safe_name, dest_path


def get_updater_status() -> dict[str, Any]:
    return dict(_updater_state)


def _set_status(**kwargs: Any) -> None:
    _updater_state.update(kwargs)
    _updater_state["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _compute_channel_update_flags(
    *,
    channel: str,
    latest_ver: str,
    current_version: str,
    build_sha: str,
    published_at: str,
    installed_sha: str,
    installed_built_at: str,
    installed_channel: str,
) -> tuple[bool, bool]:
    norm_ch = normalize_channel(channel)
    inst_ch = normalize_channel(installed_channel)

    if norm_ch == "stable":
        if inst_ch == "alpha":
            return True, True
        return is_newer_version(latest_ver, current_version), False

    # Alpha channel comparison:
    if build_sha and installed_sha:
        a = build_sha.lower()
        b = installed_sha.lower()
        cmp_len = min(len(a), len(b), 12)
        if cmp_len >= 7 and a[:cmp_len] == b[:cmp_len]:
            return False, False
        if cmp_len < 7 and a == b:
            return False, False
    if inst_ch != "alpha":
        return True, False
    if build_sha and installed_sha:
        return True, False
    if published_at and installed_built_at:
        pub_dt = _parse_iso_dt(published_at)
        inst_dt = _parse_iso_dt(installed_built_at)
        if pub_dt is not None and inst_dt is not None:
            # Allow 30-min CI build-to-publish delay so a fresh install never immediately reports an update
            return ((pub_dt - inst_dt) > timedelta(minutes=30)), False
        return (published_at > installed_built_at), False
    return bool(build_sha or published_at), False


def _extract_release_assets(
    raw_release: dict[str, Any],
    current_version: str,
    *,
    channel: str = "stable",
    installed_sha: str = "",
    installed_built_at: str = "",
    installed_channel: str = "stable",
) -> dict[str, Any]:
    norm_ch = normalize_channel(channel)
    inst_ch = normalize_channel(installed_channel)
    tag = str(raw_release.get("tag_name") or "").strip()
    latest_ver = tag.lstrip("vV") or ("alpha-latest" if norm_ch == "alpha" else "0.0.0")
    assets_raw = raw_release.get("assets")
    if not isinstance(assets_raw, list):
        assets_raw = []

    windows_exe: dict[str, Any] | None = None
    android_apk: dict[str, Any] | None = None
    streamdeck_plugin: dict[str, Any] | None = None

    for a in assets_raw:
        if not isinstance(a, dict):
            continue
        name = str(a.get("name") or "").strip()
        dl_url = str(a.get("browser_download_url") or "").strip()
        raw_size = a.get("size")
        if isinstance(raw_size, bool):
            size_b = 0
        else:
            try:
                size_b = max(0, int(raw_size or 0))
            except (TypeError, ValueError):
                size_b = 0
        if (
            not name
            or "/" in name
            or "\\" in name
            or "\x00" in name
            or name in (".", "..")
            or Path(name).name != name
            or not is_allowed_initial_download_url(dl_url)
        ):
            continue
        low = name.lower()
        entry = {
            "name": name,
            "url": dl_url,
            "sha256": _parse_sha256_digest(a.get("digest")),
            "size_bytes": size_b,
            "size_mb": round(size_b / (1024 * 1024), 2) if size_b > 0 else 0.0,
        }
        if low.startswith("spoolpilot_setup_") and low.endswith(".exe"):
            windows_exe = entry
        elif low.startswith("spoolpilot-") and low.endswith(".apk"):
            android_apk = entry
        elif low.startswith("spoolpilot-streamdeck-") and low.endswith(".streamdeckplugin"):
            streamdeck_plugin = entry

    is_prerelease = bool(raw_release.get("prerelease", False))
    build_sha = extract_build_sha(raw_release)
    published_at = str(raw_release.get("published_at") or "")
    update_available, switch_to_stable = _compute_channel_update_flags(
        channel=norm_ch,
        latest_ver=latest_ver,
        current_version=current_version,
        build_sha=build_sha,
        published_at=published_at,
        installed_sha=installed_sha,
        installed_built_at=installed_built_at,
        installed_channel=inst_ch,
    )
    default_html_url = (
        f"https://github.com/{GITHUB_REPO}/releases/tag/alpha-latest"
        if norm_ch == "alpha"
        else f"https://github.com/{GITHUB_REPO}/releases/latest"
    )
    html_url = str(raw_release.get("html_url") or default_html_url)

    return {
        "ok": True,
        "current_version": current_version,
        "latest_version": latest_ver,
        "tag_name": tag or (f"v{latest_ver}" if norm_ch == "stable" else "alpha-latest"),
        "update_available": update_available,
        "update_channel": norm_ch,
        "is_prerelease": is_prerelease,
        "build_sha": build_sha,
        "installed_sha": installed_sha,
        "installed_channel": inst_ch,
        "switch_to_stable_available": switch_to_stable,
        "release_name": str(raw_release.get("name") or f"SpoolPilot {tag or latest_ver}"),
        "release_notes": str(raw_release.get("body") or ""),
        "html_url": html_url,
        "release_url": html_url,
        "published_at": published_at,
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
    channel: str = "stable",
    installed_sha: str | None = None,
    installed_built_at: str | None = None,
    installed_channel: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    norm_ch = normalize_channel(channel)
    if installed_sha is None or installed_built_at is None or installed_channel is None:
        bi = get_installed_build_info(current_version)
        if installed_sha is None:
            installed_sha = bi["commit_sha"]
        if installed_built_at is None:
            installed_built_at = bi["built_at"]
        if installed_channel is None:
            installed_channel = bi["channel"]
    inst_ch = normalize_channel(installed_channel)
    inst_sha = str(installed_sha or "").strip().lower()[:12]
    inst_built = str(installed_built_at or "").strip()

    now_mono = time.monotonic()
    ch_cache = _release_cache[norm_ch]
    if (
        not force
        and ch_cache["data"] is not None
        and (now_mono - float(ch_cache["fetched_at"])) < CACHE_TTL_SECONDS
    ):
        cached = dict(ch_cache["data"])
        cached["current_version"] = current_version
        cached["installed_sha"] = inst_sha
        cached["installed_channel"] = inst_ch
        upd_avail, switch_stable = _compute_channel_update_flags(
            channel=norm_ch,
            latest_ver=str(cached.get("latest_version") or ""),
            current_version=current_version,
            build_sha=str(cached.get("build_sha") or ""),
            published_at=str(cached.get("published_at") or ""),
            installed_sha=inst_sha,
            installed_built_at=inst_built,
            installed_channel=inst_ch,
        )
        cached["update_available"] = upd_avail
        cached["switch_to_stable_available"] = switch_stable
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
        raw_release: dict[str, Any] | None = None
        if norm_ch == "stable":
            resp = await http_client.get(GITHUB_LATEST_API, headers=headers)
            if resp.status_code != 200:
                return {
                    "ok": False,
                    "current_version": current_version,
                    "update_available": False,
                    "update_channel": norm_ch,
                    "is_prerelease": False,
                    "build_sha": "",
                    "installed_sha": inst_sha,
                    "installed_channel": inst_ch,
                    "switch_to_stable_available": False,
                    "error": f"GitHub API returned HTTP {resp.status_code}",
                }
            candidate = resp.json()
            if isinstance(candidate, dict) and candidate.get("prerelease") is True:
                return {
                    "ok": False,
                    "current_version": current_version,
                    "update_available": False,
                    "update_channel": norm_ch,
                    "is_prerelease": True,
                    "build_sha": "",
                    "installed_sha": inst_sha,
                    "installed_channel": inst_ch,
                    "switch_to_stable_available": False,
                    "error": "Stable channel rejected a pre-release payload.",
                }
            raw_release = candidate
        else:
            resp = await http_client.get(GITHUB_ALPHA_TAG_API, headers=headers)
            if resp.status_code == 200:
                raw_release = resp.json()
            elif resp.status_code == 404:
                list_resp = await http_client.get(GITHUB_RELEASES_LIST_API, headers=headers)
                if list_resp.status_code != 200:
                    return {
                        "ok": False,
                        "current_version": current_version,
                        "update_available": False,
                        "update_channel": norm_ch,
                        "is_prerelease": False,
                        "build_sha": "",
                        "installed_sha": inst_sha,
                        "installed_channel": inst_ch,
                        "switch_to_stable_available": False,
                        "error": f"GitHub releases list returned HTTP {list_resp.status_code}",
                    }
                releases = list_resp.json()
                if isinstance(releases, list):
                    for item in releases:
                        if isinstance(item, dict) and item.get("prerelease") is True and not item.get("draft"):
                            raw_release = item
                            break
                if raw_release is None:
                    return {
                        "ok": False,
                        "current_version": current_version,
                        "update_available": False,
                        "update_channel": norm_ch,
                        "is_prerelease": False,
                        "build_sha": "",
                        "installed_sha": inst_sha,
                        "installed_channel": inst_ch,
                        "switch_to_stable_available": False,
                        "error": "No Alpha pre-release published yet.",
                    }
            else:
                return {
                    "ok": False,
                    "current_version": current_version,
                    "update_available": False,
                    "update_channel": norm_ch,
                    "is_prerelease": False,
                    "build_sha": "",
                    "installed_sha": inst_sha,
                    "installed_channel": inst_ch,
                    "switch_to_stable_available": False,
                    "error": f"GitHub API returned HTTP {resp.status_code}",
                }

        if not isinstance(raw_release, dict):
            return {
                "ok": False,
                "current_version": current_version,
                "update_available": False,
                "update_channel": norm_ch,
                "is_prerelease": False,
                "build_sha": "",
                "installed_sha": inst_sha,
                "installed_channel": inst_ch,
                "switch_to_stable_available": False,
                "error": "Invalid GitHub release payload.",
            }

        parsed = _extract_release_assets(
            raw_release,
            current_version,
            channel=norm_ch,
            installed_sha=inst_sha,
            installed_built_at=inst_built,
            installed_channel=inst_ch,
        )
        parsed["cached"] = False
        _release_cache[norm_ch] = {"fetched_at": now_mono, "data": parsed}
        return parsed
    except Exception as exc:
        logger.debug("GitHub update check failed: %s", exc)
        return {
            "ok": False,
            "current_version": current_version,
            "update_available": False,
            "update_channel": norm_ch,
            "is_prerelease": False,
            "build_sha": "",
            "installed_sha": inst_sha,
            "installed_channel": inst_ch,
            "switch_to_stable_available": False,
            "error": str(exc),
        }
    finally:
        if own_client and http_client is not None:
            await http_client.aclose()


def create_pre_update_zip_backup() -> Path:
    """Create a verified, WAL-consistent `.zip` safety backup of the SQLite DB before launching any installer."""
    import sqlite3

    ensure_dirs()
    db_file = get_db_path()
    backup_dir = get_data_dir() / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    zip_path = backup_dir / f"pre_update_backup_{stamp}.zip"
    snap_tmp = backup_dir / f".pre_update_snap_{os.getpid()}_{time.time_ns()}.db"
    try:
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            if db_file.is_file() and db_file.stat().st_size > 0:
                src_conn = None
                dst_conn = None
                try:
                    src_conn = sqlite3.connect(str(db_file), timeout=15.0)
                    dst_conn = sqlite3.connect(str(snap_tmp), timeout=15.0)
                    src_conn.backup(dst_conn)
                finally:
                    if dst_conn is not None:
                        dst_conn.close()
                    if src_conn is not None:
                        src_conn.close()
                zf.write(snap_tmp, arcname="bambuspool.db")
            else:
                zf.writestr("EMPTY_DB_MARKER.txt", "Created pre-update safety archive before first DB write.")
        # Verify zip integrity before returning!
        with zipfile.ZipFile(zip_path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                raise RuntimeError(f"Pre-update safety backup failed integrity test: {bad}")
    except Exception:
        zip_path.unlink(missing_ok=True)
        raise
    finally:
        snap_tmp.unlink(missing_ok=True)
    return zip_path


async def _stream_verified_download(
    download_url: str,
    dest_path: Path,
    current_version: str,
    http_client: httpx.AsyncClient | None = None,
    expected_sha256: str = "",
) -> Path:
    if not is_allowed_initial_download_url(download_url):
        raise ValueError(f"Blocked untrusted download URL (outside GitHub allowlist): {download_url}")
    want_sha = _parse_sha256_digest(expected_sha256)
    hasher = hashlib.sha256()

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
    own_client = http_client is None
    if own_client:
        http_client = httpx.AsyncClient(timeout=180.0, follow_redirects=False)

    try:
        tmp_path.unlink(missing_ok=True)
        current_url = download_url
        hops = 0
        expected_total = 0
        downloaded = 0
        while hops < 5:
            hops += 1
            if not is_allowed_download_url(current_url):
                raise ValueError(f"Blocked redirect to untrusted domain: {current_url}")
            async with http_client.stream(
                "GET",
                current_url,
                headers={"User-Agent": f"SpoolPilot/{current_version}"},
                follow_redirects=False,
            ) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location") or ""
                    if not is_allowed_download_url(loc):
                        raise ValueError(f"Blocked redirect to untrusted domain: {loc}")
                    current_url = loc
                    continue
                resp.raise_for_status()
                try:
                    expected_total = max(0, int(resp.headers.get("content-length") or 0))
                except (TypeError, ValueError):
                    expected_total = 0
                downloaded = 0
                with open(tmp_path, "wb") as fh:
                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        pct = round((downloaded / expected_total) * 100.0, 1) if expected_total > 0 else 0.0
                        _set_status(
                            status="downloading",
                            downloaded_bytes=downloaded,
                            total_bytes=expected_total,
                            downloaded_mb=round(downloaded / (1024 * 1024), 2),
                            total_mb=round(expected_total / (1024 * 1024), 2),
                            progress_pct=pct,
                        )
                break
        else:
            raise RuntimeError("Too many redirects while downloading update.")
        if not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            raise RuntimeError("Downloaded update file is empty.")
        if expected_total > 0 and downloaded != expected_total:
            raise RuntimeError(f"Incomplete update download ({downloaded} of {expected_total} bytes).")
        if want_sha and hasher.hexdigest() != want_sha:
            raise RuntimeError("SHA-256 of the downloaded file does not match the digest published on GitHub.")
        tmp_path.replace(dest_path)
        return dest_path
    except Exception:
        if tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        raise
    finally:
        if own_client and http_client is not None:
            await http_client.aclose()


def _is_temp_data_dir(path: Path | None = None) -> bool:
    """Return True when `path` (default: active data_dir) lives inside the OS temporary directory."""
    try:
        tmp_root = Path(tempfile.gettempdir()).resolve()
        target = (path if path is not None else get_data_dir()).resolve()
        return target == tmp_root or target.is_relative_to(tmp_root)
    except Exception:
        return False


def _sanitized_installer_env() -> dict[str, str]:
    """Strip temporary/sandbox data-dir env overrides before spawning Inno Setup so the upgraded
    SpoolPilot.exe never inherits a temp DB path instead of the user's real SpoolPilotData folder."""
    env = os.environ.copy()
    for key in ("BAMBUSPOOL_DATA_DIR", "SPOOLPILOT_DATA_DIR", "BAMBUSPOOL_BACKUP_DIR", "BAMBUSPOOL_EXPORT_DIR"):
        raw = (env.get(key) or "").strip()
        if raw and _is_temp_data_dir(Path(raw)):
            env.pop(key, None)
    return env


def _launch_detached_installer(launch_cmd: list[str]) -> None:
    """Start the installer in its own process group, detached from SpoolPilot's console, so it keeps running when
    it closes SpoolPilot.exe to replace the files. (The installer itself no longer kills the whole process tree —
    `taskkill /T` used to kill the installer too, because it is our child process.)"""
    clean_env = _sanitized_installer_env()
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen(
            launch_cmd,
            close_fds=True,
            creationflags=flags,
            env=clean_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        subprocess.Popen(launch_cmd, close_fds=True, start_new_session=True, env=clean_env)


_install_locks: dict[int, asyncio.Lock] = {}


def _get_install_lock() -> asyncio.Lock:
    lid = id(asyncio.get_running_loop())
    lock = _install_locks.get(lid)
    if lock is None:
        lock = asyncio.Lock()
        _install_locks[lid] = lock
    return lock


def _validate_forced_asset_url(dl_url: str, expected_suffix: str) -> tuple[bool, str, str]:
    """Validate that a user-supplied force_download_url points to a real release asset with the expected extension."""
    if not is_allowed_initial_download_url(dl_url):
        return False, "", "Blocked untrusted update URL (strict GitHub allowlist)."
    parsed = urlparse(dl_url)
    path_dec = unquote(parsed.path or "")
    if "/releases/download/" not in path_dec:
        return False, "", "Blocked update URL: must point directly to a /releases/download/ asset."
    asset_name = Path(path_dec).name
    if not asset_name or not asset_name.lower().endswith(expected_suffix.lower()):
        return False, "", f"Blocked update URL: expected a {expected_suffix} release asset."
    return True, asset_name, ""


async def install_windows_update(
    current_version: str,
    printer_gcode_state: str = "IDLE",
    force_download_url: str | None = None,
    dry_run: bool = False,
    channel: str = "stable",
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Safely back up DB, download SpoolPilot_Setup_*.exe from allowlisted GitHub, and launch silent Inno upgrade."""
    lock = _get_install_lock()
    if lock.locked():
        return {"ok": False, "error": "An update installation is already in progress."}
    async with lock:
        return await _install_windows_update_locked(
            current_version=current_version,
            printer_gcode_state=printer_gcode_state,
            force_download_url=force_download_url,
            dry_run=dry_run,
            channel=channel,
            http_client=http_client,
        )


async def _install_windows_update_locked(
    current_version: str,
    printer_gcode_state: str = "IDLE",
    force_download_url: str | None = None,
    dry_run: bool = False,
    channel: str = "stable",
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    norm_ch = normalize_channel(channel)
    p_state = str(printer_gcode_state or "IDLE").upper()
    if p_state in ACTIVE_PRINT_STATES:
        logger.info(
            "Proceeding with Windows update while printer state is %s (active print session will re-attach after restart).",
            p_state,
        )

    # Transition out of "idle" immediately so the frontend progress poller does not abort during GitHub API check
    _set_status(
        status="backing_up",
        progress_pct=0.0,
        message="Preparing update & checking release asset…",
        error=None,
    )

    if force_download_url:
        dl_url = force_download_url.strip()
        ok_u, asset_name, err_u = _validate_forced_asset_url(dl_url, ".exe")
        if not ok_u:
            _set_status(status="error", error=err_u, message=err_u)
            return {"ok": False, "blocked": True, "error": err_u}
        target_ver = ""
        expected_sha = ""
    else:
        info = await check_for_updates(current_version, force=True, channel=norm_ch, http_client=http_client)
        if not info.get("ok"):
            msg = info.get("error") or "Update check failed"
            _set_status(status="error", error=msg, message=msg)
            return {"ok": False, "error": msg}
        exe_asset = (info.get("assets") or {}).get("windows_exe")
        if not exe_asset or not exe_asset.get("url"):
            msg = f"No Windows Setup .exe found in the latest {norm_ch} GitHub release."
            _set_status(status="error", error=msg, message=msg)
            return {"ok": False, "error": msg}
        dl_url = exe_asset["url"]
        asset_name = exe_asset["name"]
        target_ver = info.get("latest_version") or ""
        expected_sha = str(exe_asset.get("sha256") or "")

    dl_dir = get_data_dir() / "downloads"
    try:
        asset_name, dest_exe = _resolve_download_target(dl_dir, asset_name)
    except ValueError as exc:
        msg = str(exc)
        _set_status(status="error", error=msg, message=msg)
        return {"ok": False, "blocked": True, "error": msg}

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
        dl_kwargs: dict[str, Any] = {"http_client": http_client}
        if expected_sha:
            dl_kwargs["expected_sha256"] = expected_sha
        await _stream_verified_download(dl_url, dest_exe, current_version, **dl_kwargs)

        launch_cmd = [str(dest_exe), "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"]
        if dry_run or os.environ.get("PYTEST_CURRENT_TEST") or _is_temp_data_dir():
            _set_status(
                status="ready",
                progress_pct=100.0,
                file_path=str(dest_exe),
                message=f"Verified & staged {asset_name} (dry-run / test / temp sandbox mode — installer not launched).",
            )
            return {
                "ok": True,
                "dry_run": True,
                "launched": False,
                "command": launch_cmd,
                "file_path": str(dest_exe),
                "backup_path": str(backup_path),
                "target_version": target_ver,
                "update_channel": norm_ch,
            }

        _set_status(
            status="installing",
            progress_pct=100.0,
            file_path=str(dest_exe),
            message=f"Launching silent installer {asset_name}…",
        )
        _launch_detached_installer(launch_cmd)
        return {
            "ok": True,
            "launched": True,
            "file_path": str(dest_exe),
            "backup_path": str(backup_path),
            "target_version": target_ver,
            "update_channel": norm_ch,
        }
    except Exception as exc:
        _set_status(status="error", error=str(exc), message=str(exc))
        return {"ok": False, "error": str(exc)}


async def download_streamdeck_update(
    current_version: str,
    force_download_url: str | None = None,
    channel: str = "stable",
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    lock = _get_install_lock()
    if lock.locked():
        return {"ok": False, "error": "Another update download or installation is already in progress."}
    async with lock:
        return await _download_streamdeck_update_locked(
            current_version=current_version,
            force_download_url=force_download_url,
            channel=channel,
            http_client=http_client,
        )


async def _download_streamdeck_update_locked(
    current_version: str,
    force_download_url: str | None = None,
    channel: str = "stable",
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    norm_ch = normalize_channel(channel)
    if force_download_url:
        dl_url = force_download_url.strip()
        ok_u, asset_name, err_u = _validate_forced_asset_url(dl_url, ".streamdeckplugin")
        if not ok_u:
            return {"ok": False, "blocked": True, "error": err_u}
        target_ver = ""
        expected_sha = ""
    else:
        info = await check_for_updates(current_version, force=True, channel=norm_ch, http_client=http_client)
        if not info.get("ok"):
            return {"ok": False, "error": info.get("error") or "Update check failed"}
        sd_asset = (info.get("assets") or {}).get("streamdeck_plugin")
        if not sd_asset or not sd_asset.get("url"):
            return {"ok": False, "error": f"No .streamDeckPlugin asset found in the latest {norm_ch} GitHub release."}
        dl_url = sd_asset["url"]
        asset_name = sd_asset["name"]
        target_ver = info.get("latest_version") or ""
        expected_sha = str(sd_asset.get("sha256") or "")

    dl_dir = get_data_dir() / "downloads"
    try:
        asset_name, dest_file = _resolve_download_target(dl_dir, asset_name)
    except ValueError as exc:
        msg = str(exc)
        _set_status(status="error", error=msg, message=msg)
        return {"ok": False, "blocked": True, "error": msg}

    try:
        dl_kwargs: dict[str, Any] = {"http_client": http_client}
        if expected_sha:
            dl_kwargs["expected_sha256"] = expected_sha
        await _stream_verified_download(dl_url, dest_file, current_version, **dl_kwargs)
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
            "update_channel": norm_ch,
        }
    except Exception as exc:
        _set_status(status="error", error=str(exc), message=str(exc))
        return {"ok": False, "error": str(exc)}
