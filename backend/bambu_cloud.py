"""Bambu Lab Cloud HTTP client & Full History + Live Synchronization Engine.

Handles:
- Cloud token validation & UID lookup (/v1/design-user-service/my/preference)
- Bound printer discovery & automatic Access Code refresh (/v1/iot-service/api/user/bind)
- Cloud Slicer Presets inspection (/v1/iot-service/api/slicer/setting)
- Paginated full lifetime Cloud task history import (all pages: offset=0, 50, 100...)
  with S3 cover caching, MakerWorld designId links, slicer metadata & deduplication!
- Exact per-slot gram deduction via amsDetailMapping for new prints (even when PC was OFF!)
  while safely marking pre-baseline historical tasks as already accounted for (zero double-charging!).
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable

import aiosqlite
import httpx

from .bambu_hardware import (
    AMS_HT_BASE_ID,
    EXTERNAL_AMS_ID_2,
    detect_model_from_cloud_device,
    format_slot_label,
)
from .db import (
    ensure_dirs,
    format_spool_display_name,
    format_spool_filament_label,
    get_all_settings,
    get_data_dir,
    get_db,
    get_setting,
    set_setting,
)
from .filament_catalog import resolve_bambu_rfid_color_name, resolve_bambu_rfid_line
from .gcode_analysis import (
    apply_filament_loss_factor,
    build_filament_accounting_breakdown,
    resolve_effective_waste_pct,
)

logger = logging.getLogger(__name__)

EXTERNAL_AMS_ID = 255
EXTERNAL_SLOT_ID = 0

_cloud_sync_locks: dict[int, asyncio.Lock] = {}


def _cloud_float_pref(settings: dict[str, Any], key: str, fallback: float) -> float:
    raw_v = settings.get(key)
    if raw_v is None or str(raw_v).strip() == "":
        return fallback
    try:
        v = float(raw_v)
        return v if math.isfinite(v) else fallback
    except (TypeError, ValueError):
        return fallback


def _get_cloud_sync_lock() -> asyncio.Lock:
    lid = id(asyncio.get_running_loop())
    lk = _cloud_sync_locks.get(lid)
    if lk is None:
        lk = asyncio.Lock()
        _cloud_sync_locks[lid] = lk
    return lk


_last_sync_info: dict[str, Any] = {
    "last_sync_at": None,
    "last_ok": None,
    "imported_count": 0,
    "linked_count": 0,
    "total_cloud_tasks": 0,
    "error": None,
    "session_expired": False,
    "session_error": "",
}


def mark_cloud_session_expired(reason: str = "Bambu Cloud session expired — please sign in again.") -> None:
    _last_sync_info["session_expired"] = True
    _last_sync_info["session_error"] = str(reason or "Bambu Cloud session expired — please sign in again.")


def clear_cloud_session_expired() -> None:
    _last_sync_info["session_expired"] = False
    _last_sync_info["session_error"] = ""


def get_last_sync_info() -> dict[str, Any]:
    return dict(_last_sync_info)


def _api_base(region: str = "global") -> str:
    return "https://api.bambulab.cn" if str(region or "").strip().lower() in ("china", "cn") else "https://api.bambulab.com"


def _web_base(region: str = "global") -> str:
    return "https://bambulab.cn" if str(region or "").strip().lower() in ("china", "cn") else "https://bambulab.com"


def get_cloud_mqtt_host(region: str = "global") -> str:
    return "cn.mqtt.bambulab.com" if str(region or "").strip().lower() in ("china", "cn") else "us.mqtt.bambulab.com"


def _headers(token: str | None = None) -> dict[str, str]:
    h = {
        "User-Agent": "BambuSpool/2.0",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


_HEX_CHARS = frozenset("0123456789ABCDEF")


def normalize_rgba(color: str | None) -> str:
    """Normalize '#RGB', '#RGBA', '#RRGGBB' or 'RRGGBBAA' to 'RRGGBBAA'; anything non-hex falls back to white."""
    if not color:
        return "FFFFFFFF"
    c = str(color).strip().lstrip("#").upper()
    if len(c) in (3, 4) and set(c) <= _HEX_CHARS:
        c = "".join(ch * 2 for ch in c)
    if len(c) == 6 and set(c) <= _HEX_CHARS:
        return f"{c}FF"
    if len(c) >= 8 and set(c[:8]) <= _HEX_CHARS:
        return c[:8]
    return "FFFFFFFF"


def hex6(color: str | None) -> str:
    rgba = normalize_rgba(color)
    return f"#{rgba[:6]}"


def color_distance(col_a: str | None, col_b: str | None) -> float:
    a = normalize_rgba(col_a)[:6]
    b = normalize_rgba(col_b)[:6]
    try:
        ra, ga, ba = int(a[0:2], 16), int(a[2:4], 16), int(a[4:6], 16)
        rb, gb, bb = int(b[0:2], 16), int(b[2:4], 16), int(b[4:6], 16)
        return ((ra - rb) ** 2 + (ga - gb) ** 2 + (ba - bb) ** 2) ** 0.5
    except ValueError:
        return 999.0


def _parse_iso(ts: str | None) -> datetime | None:
    if ts is None or isinstance(ts, (dict, list, bool)):
        return None
    s = str(ts).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return None


parse_iso = _parse_iso


def _norm_title(t: str | None) -> str:
    if not t:
        return ""
    s = str(t).lower().strip()
    for suffix in (".gcode.3mf", ".3mf", ".gcode"):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
    return "".join(ch for ch in s if ch.isalnum())


def extract_uid_from_jwt(token: str | None) -> str:
    """Decode Bambu Cloud JWT payload (offline, no verification) to recover numeric UID if settings lack it."""
    raw = str(token or "").strip()
    parts = raw.split(".")
    if len(parts) < 2:
        return ""
    try:
        payload_b64 = parts[1].replace("-", "+").replace("_", "/")
        pad = (-len(payload_b64)) % 4
        if pad:
            payload_b64 += "=" * pad
        data = json.loads(base64.b64decode(payload_b64).decode("utf-8", errors="ignore"))
        if not isinstance(data, dict):
            return ""
        for key in ("username", "uid", "user_id", "sub"):
            val = str(data.get(key) or "").strip()
            if val.lower().startswith("u_"):
                val = val[2:].strip()
            if val and val.isdigit():
                return val
    except Exception:
        return ""
    return ""


async def validate_and_get_uid(token: str, region: str = "global") -> dict[str, Any]:
    if not token:
        return {"valid": False, "error": "No Cloud token"}
    url = f"{_api_base(region)}/v1/design-user-service/my/preference"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, headers=_headers(token))
        if resp.status_code in (401, 403):
            record_cloud_http_status(resp.status_code)
            return {"valid": False, "error": f"HTTP {resp.status_code}"}
        if resp.status_code == 200:
            record_cloud_http_status(200)
            data = resp.json()
            if not isinstance(data, dict):
                return {"valid": False, "error": "Unexpected response format"}
            uid = str(data.get("uid") or "").strip() or extract_uid_from_jwt(token)
            return {
                "valid": bool(uid),
                "uid": uid,
                "name": data.get("name") or "",
                "avatar": data.get("avatar") or "",
            }
        return {"valid": False, "error": f"HTTP {resp.status_code}"}
    except Exception as exc:
        return {"valid": False, "error": str(exc)}


async def get_bound_devices(token: str, region: str = "global") -> list[dict[str, Any]]:
    if not token:
        return []
    url = f"{_api_base(region)}/v1/iot-service/api/user/bind"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, headers=_headers(token))
        if resp.status_code in (401, 403):
            record_cloud_http_status(resp.status_code)
            return []
        if resp.status_code == 200:
            record_cloud_http_status(200)
            data = resp.json()
            devices = data.get("devices") if isinstance(data, dict) else []
            if isinstance(devices, list):
                return [d for d in devices if isinstance(d, dict)]
    except Exception as exc:
        logger.warning("Failed to fetch bound cloud devices: %s", exc)
    return []


async def get_cloud_slicer_settings(token: str, region: str = "global") -> dict[str, Any]:
    if not token:
        return {}
    url = f"{_api_base(region)}/v1/iot-service/api/slicer/setting"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, headers=_headers(token), params={"version": "01.09.00.00"})
        if resp.status_code == 200:
            data = resp.json()
            if not isinstance(data, dict):
                return {"filament": [], "print": [], "printer": []}
            settings_block = data.get("settings") if isinstance(data.get("settings"), dict) else data
            out: dict[str, list[dict[str, Any]]] = {"filament": [], "print": [], "printer": []}
            for cat in ("filament", "print", "printer"):
                val = settings_block.get(cat) or data.get(cat)
                if isinstance(val, dict):
                    for sub_list in val.values():
                        if isinstance(sub_list, list):
                            for item in sub_list[:40]:
                                if isinstance(item, dict):
                                    out[cat].append(
                                        {
                                            "name": item.get("name") or item.get("setting_id") or "",
                                            "setting_id": item.get("setting_id") or "",
                                        }
                                    )
                elif isinstance(val, list):
                    for item in val[:40]:
                        if isinstance(item, dict):
                            out[cat].append(
                                {
                                    "name": item.get("name") or item.get("setting_id") or "",
                                    "setting_id": item.get("setting_id") or "",
                                }
                            )
            return out
    except Exception as exc:
        logger.debug("Cloud slicer settings fetch failed: %s", exc)
    return {"filament": [], "print": [], "printer": []}


_CLOUD_429_BACKOFF: dict[str, Any] = {"streak": 0, "until": 0.0}
_CLOUD_429_BASE_SEC: float = 120.0  # 2 min initial backoff on HTTP 429
_CLOUD_429_MAX_SEC: float = 300.0  # 5 min max backoff on consecutive HTTP 429


def is_cloud_rate_limited(now_mono: float | None = None) -> tuple[bool, float]:
    now_m = time.monotonic() if now_mono is None else now_mono
    until = float(_CLOUD_429_BACKOFF.get("until", 0.0) or 0.0)
    if until > now_m:
        return True, round(until - now_m, 1)
    return False, 0.0


def record_cloud_http_status(
    status_code: int,
    retry_after_header: str | None = None,
    now_mono: float | None = None,
) -> float:
    """Track HTTP 429 rate-limits from api.bambulab.com with exponential backoff (2–5 min)."""
    now_m = time.monotonic() if now_mono is None else now_mono
    if status_code == 429:
        streak = int(_CLOUD_429_BACKOFF.get("streak", 0) or 0) + 1
        _CLOUD_429_BACKOFF["streak"] = streak
        delay = min(_CLOUD_429_MAX_SEC, _CLOUD_429_BASE_SEC * (2 ** (streak - 1)))
        if retry_after_header:
            try:
                ra = float(str(retry_after_header).strip())
                if math.isfinite(ra) and ra > delay:
                    delay = min(600.0, ra)
            except ValueError:
                pass
        _CLOUD_429_BACKOFF["until"] = now_m + delay
        logger.warning(
            "Bambu Cloud HTTP 429 rate limit (streak=%s) — backing off for %ds",
            streak,
            int(round(delay)),
        )
        return delay
    if status_code in (401, 403):
        mark_cloud_session_expired(f"Bambu Cloud session expired or unauthorized (HTTP {status_code}) — please sign in again.")
        return 0.0
    if 200 <= status_code < 400:
        _CLOUD_429_BACKOFF["streak"] = 0
        _CLOUD_429_BACKOFF["until"] = 0.0
        clear_cloud_session_expired()
    return 0.0


def reset_cloud_rate_limit_backoff() -> None:
    _CLOUD_429_BACKOFF["streak"] = 0
    _CLOUD_429_BACKOFF["until"] = 0.0


async def fetch_cloud_tasks(
    token: str,
    region: str = "global",
    limit: int = 50,
    offset: int = 0,
    device_id: str | None = None,
) -> dict[str, Any]:
    limited, rem_sec = is_cloud_rate_limited()
    if limited:
        raise RuntimeError(f"Bambu Cloud HTTP 429 backoff active ({int(round(rem_sec))}s remaining)")
    url = f"{_api_base(region)}/v1/user-service/my/tasks"
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if device_id:
        params["deviceId"] = device_id
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.get(url, headers=_headers(token), params=params)
        record_cloud_http_status(resp.status_code, (getattr(resp, "headers", None) or {}).get("Retry-After"))
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            return {"total": 0, "hits": []}
        try:
            total = int(data.get("total") or 0)
        except (ValueError, TypeError):
            total = 0
        _last_sync_info["total_cloud_tasks"] = total
        raw_hits = data.get("hits")
        hits = [h for h in raw_hits if isinstance(h, dict)] if isinstance(raw_hits, list) else []
        return {
            "total": total,
            "hits": hits,
        }


async def fetch_all_cloud_tasks_paginated(
    token: str,
    region: str = "global",
    max_tasks: int = 500,
) -> list[dict[str, Any]]:
    """Paginate through ALL historical Bambu Cloud tasks (offset=0, 50, 100...)."""
    all_hits: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    page_size = 50
    offset = 0

    while offset < max_tasks:
        page = await fetch_cloud_tasks(token, region, limit=page_size, offset=offset)
        hits = page.get("hits") or []
        try:
            total = int(page.get("total") or 0)
        except (ValueError, TypeError):
            total = 0
        if not hits:
            break
        added = 0
        for h in hits:
            try:
                tid = int(h.get("id") or 0)
            except (ValueError, TypeError):
                tid = 0
            if tid and tid not in seen_ids:
                seen_ids.add(tid)
                all_hits.append(h)
                added += 1
        offset += len(hits)
        if offset >= total or added == 0:
            break
    return all_hits


async def login_request(email: str, password: str, region: str = "global") -> dict[str, Any]:
    base = _api_base(region)
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{base}/v1/user-service/user/login",
                headers=_headers(),
                json={"account": email.strip(), "password": password, "apiError": ""},
            )
            data = resp.json() if resp.content else {}
            if not isinstance(data, dict):
                data = {}
            token = data.get("accessToken") or ""
            if token:
                return {"status": "ok", "access_token": token}
            login_type = data.get("loginType") or ""
            if login_type == "verifyCode":
                code_resp = await client.post(
                    f"{base}/v1/user-service/user/sendemail/code",
                    headers=_headers(),
                    json={"email": email.strip(), "type": "codeLogin"},
                )
                if code_resp.status_code >= 400:
                    code_err = f"Could not send verification e-mail (HTTP {code_resp.status_code})."
                    try:
                        cj = code_resp.json()
                        if isinstance(cj, dict) and (cj.get("message") or cj.get("error")):
                            code_err = str(cj.get("message") or cj.get("error"))
                    except Exception as exc:
                        logger.debug("Could not parse verify-code error response JSON: %s", exc)
                    return {"status": "error", "error": code_err, "message": code_err}
                return {
                    "status": "verify_code",
                    "message": "A verification code has been sent to your e-mail.",
                }
            if login_type == "tfa":
                return {
                    "status": "tfa",
                    "tfa_key": data.get("tfaKey") or "",
                    "message": "Enter the 6-digit 2FA code from your authenticator app.",
                }
            err = data.get("message") or data.get("error") or f"Login failed (HTTP {resp.status_code})"
            return {"status": "error", "error": err, "message": err}
    except Exception as exc:
        return {"status": "error", "error": str(exc), "message": str(exc)}


async def verify_email_code(email: str, code: str, region: str = "global") -> dict[str, Any]:
    base = _api_base(region)
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{base}/v1/user-service/user/login",
                headers=_headers(),
                json={"account": email.strip(), "code": code.strip()},
            )
            data = resp.json() if resp.content else {}
            if not isinstance(data, dict):
                data = {}
            token = data.get("accessToken") or ""
            if token:
                return {"status": "ok", "access_token": token}
            err = data.get("message") or data.get("error") or "Invalid e-mail code."
            return {"status": "error", "error": err, "message": err}
    except Exception as exc:
        return {"status": "error", "error": str(exc), "message": str(exc)}


async def verify_totp_code(tfa_key: str, code: str, region: str = "global") -> dict[str, Any]:
    web = _web_base(region)
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            csrf_resp = await client.get(f"{web}/api/csrf", headers={"User-Agent": "BambuSpool/2.0"})
            csrf_data = csrf_resp.json() if csrf_resp.content else {}
            csrf_token = (csrf_data.get("csrfToken") if isinstance(csrf_data, dict) else "") or ""
            headers = {
                "User-Agent": "BambuSpool/2.0",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            if csrf_token:
                headers["X-CSRF-Token"] = csrf_token
            resp = await client.post(
                f"{web}/api/sign-in/tfa",
                headers=headers,
                json={"tfaKey": tfa_key, "tfaCode": code.strip()},
            )
            token = client.cookies.get("token") or ""
            body: dict[str, Any] = {}
            if not token and resp.content:
                parsed_body = resp.json()
                if isinstance(parsed_body, dict):
                    body = parsed_body
                token = body.get("token") or body.get("accessToken") or ""
            if token:
                return {"status": "ok", "access_token": token}
            err = body.get("message") or body.get("error") or "Invalid 2FA code."
            return {"status": "error", "error": err, "message": err}
    except Exception as exc:
        return {"status": "error", "error": str(exc), "message": str(exc)}


async def refresh_printer_access_code_from_cloud(conn: aiosqlite.Connection | None = None) -> dict[str, Any]:
    own_conn = False
    if conn is None:
        conn = await get_db()
        own_conn = True
    try:
        token = await get_setting(conn, "bambu_cloud_token")
        region = await get_setting(conn, "bambu_cloud_region", "global") or "global"
        if not token:
            return {"ok": False, "updated": False, "message": "No Bambu Cloud account is logged in."}

        devices = await get_bound_devices(token, region)
        if not devices:
            return {"ok": False, "updated": False, "message": "No printers are bound to this Cloud account (disable LAN Only Mode and pair the printer in Bambu Handy)."}

        cur = await conn.execute(
            "SELECT * FROM printers WHERE LOWER(COALESCE(driver_type, 'bambu')) = 'bambu' ORDER BY is_active DESC, id ASC LIMIT 1"
        )
        printer = await cur.fetchone()
        matched_dev = None
        printer_serial = str(printer["serial_number"] or "").strip() if printer else ""
        if printer_serial:
            for d in devices:
                if str(d.get("dev_id") or "").strip().upper() == printer_serial.upper():
                    matched_dev = d
                    break
            if matched_dev is None:
                return {
                    "ok": False,
                    "updated": False,
                    "message": f"Printer {printer_serial} was not found on this Bambu Cloud account.",
                    "devices_count": len(devices),
                }
        else:
            matched_dev = devices[0]

        new_code = str(matched_dev.get("dev_access_code") or "").strip()
        dev_serial = str(matched_dev.get("dev_id") or "").strip()
        dev_model = detect_model_from_cloud_device(matched_dev)
        dev_name = str(matched_dev.get("name") or f"Bambu Lab {dev_model}").strip()

        updated = False
        if printer and new_code:
            if new_code != printer["access_code"]:
                await conn.execute(
                    "UPDATE printers SET access_code = ?, updated_at = datetime('now') WHERE id = ?",
                    (new_code, printer["id"]),
                )
                await conn.commit()
                updated = True
                logger.info("Updated printer %s access_code from Bambu Cloud!", dev_serial)
        return {
            "ok": True,
            "updated": updated,
            "serial_number": dev_serial,
            "printer_name": dev_name,
            "model": dev_model,
            "access_code": new_code,
            "online": matched_dev.get("online"),
            "devices_count": len(devices),
        }
    finally:
        if own_conn:
            await conn.close()


async def download_cover_thumbnail(
    cover_url: str | None,
    file_stem: str,
    http_client: httpx.AsyncClient | None = None,
) -> str | None:
    if not cover_url or not cover_url.startswith("http"):
        return None
    ensure_dirs()
    thumbs_dir = get_data_dir() / "thumbnails"
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{file_stem}.png"
    dest = thumbs_dir / filename
    if dest.is_file() and dest.stat().st_size > 100:
        return filename
    try:
        if http_client is not None:
            resp = await http_client.get(cover_url)
            if resp.status_code == 200 and len(resp.content) > 100:
                dest.write_bytes(resp.content)
                return filename
        else:
            async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
                resp = await client.get(cover_url)
                if resp.status_code == 200 and len(resp.content) > 100:
                    dest.write_bytes(resp.content)
                    return filename
    except Exception as exc:
        logger.debug("Cover thumbnail download failed (%s): %s", file_stem, exc)
    return None


def map_cloud_ams_detail(item: dict[str, Any]) -> tuple[int, int]:
    ams_raw = item.get("ams")
    ams_id_raw = item.get("amsId")
    slot_id_raw = item.get("slotId")

    try:
        ams_int = int(ams_raw) if ams_raw is not None else None
    except (ValueError, TypeError):
        ams_int = None
    try:
        ams_id_int = int(ams_id_raw) if ams_id_raw is not None else None
    except (ValueError, TypeError):
        ams_id_int = None
    try:
        slot_id_int = int(slot_id_raw) if slot_id_raw is not None else None
    except (ValueError, TypeError):
        slot_id_int = None

    # Bambu protocol: tray 254 & 255 = External #1 (255:0), tray 253 (or explicit amsId=254) = External #2 (254:0)
    if ams_int in (254, 255) or ams_id_int == 255 or slot_id_int in (254, 255):
        return (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)

    if ams_int == 253 or ams_id_int in (253, 254) or slot_id_int == 253:
        return (EXTERNAL_AMS_ID_2, EXTERNAL_SLOT_ID)

    # Real Bambu Cloud /v1/user-service/my/tasks responses (A1/P1/X1 & AMS Lite) commonly send the
    # global tray index in `ams` (0=A1, 1=A2, 2=A3, 3=A4, 4=B1, 128=AMS HT...) while leaving
    # `amsId: 0, slotId: 0` as Go zero-values. Honor `ams` whenever `amsId`/`slotId` are both 0/absent!
    if (
        ams_int is not None
        and ams_int > 0
        and (ams_id_int is None or ams_id_int == 0)
        and (slot_id_int is None or slot_id_int == 0)
    ):
        if ams_int >= 512:
            return (AMS_HT_BASE_ID + ((ams_int - 512) // 4), (ams_int - 512) % 4)
        if AMS_HT_BASE_ID <= ams_int < 253:
            return (ams_int, 0)
        if ams_int < 64:
            return (ams_int // 4, ams_int % 4)

    if slot_id_int is not None and slot_id_int >= 512:
        return (AMS_HT_BASE_ID + ((slot_id_int - 512) // 4), (slot_id_int - 512) % 4)
    if ams_int is not None and ams_int >= 512:
        return (AMS_HT_BASE_ID + ((ams_int - 512) // 4), (ams_int - 512) % 4)

    if ams_id_int is not None and AMS_HT_BASE_ID <= ams_id_int < 253:
        return (ams_id_int, slot_id_int if (slot_id_int is not None and 0 <= slot_id_int < 4) else 0)
    if ams_int is not None and AMS_HT_BASE_ID <= ams_int < 253:
        return (ams_int, slot_id_int if (slot_id_int is not None and 0 <= slot_id_int < 4) else 0)

    if ams_id_int is not None and 0 <= ams_id_int < 16:
        ams_id = ams_id_int
    elif ams_int is not None and 0 <= ams_int < 64:
        ams_id = ams_int // 4
    elif slot_id_int is not None and 4 <= slot_id_int < 64:
        ams_id = slot_id_int // 4
    else:
        ams_id = 0

    if slot_id_int is not None and 0 <= slot_id_int <= 3:
        slot_id = slot_id_int
    elif slot_id_int is not None and 4 <= slot_id_int < 64:
        slot_id = slot_id_int % 4
    elif ams_int is not None and 0 <= ams_int < 64:
        slot_id = ams_int % 4
    else:
        slot_id = 0

    return (ams_id, slot_id)


def material_family(raw: str | None) -> str:
    """Normalise a material label to its base family for matching: "PLA Matte" / "PLA+" / "pla basic" -> "PLA",
    "PETG-CF" -> "PETG-CF" (fibre-filled grades stay distinct), "PET-G" -> "PETG"."""
    val = re.sub(r"\s+", " ", str(raw or "").strip().upper())
    if not val:
        return ""
    val = val.replace("PET-G", "PETG")
    head = val.split(" ")[0]
    head = head.rstrip("+")
    for suffix in ("-HF", "-BASIC", "-MATTE", "-SILK", "-PRO"):
        if head.endswith(suffix):
            head = head[: -len(suffix)]
    return head


async def resolve_spool_for_slot(
    conn: aiosqlite.Connection,
    printer_id: int | None,
    ams_id: int,
    slot_id: int,
    filament_type: str | None = None,
    color_rgba: str | None = None,
) -> aiosqlite.Row | None:
    if printer_id is not None:
        cur = await conn.execute(
            """
            SELECT s.*
            FROM slot_assignments sa
            JOIN spools s ON s.id = sa.spool_id
            WHERE sa.printer_id = ? AND sa.ams_id = ? AND sa.slot_id = ? AND s.archived = 0
            """,
            (printer_id, ams_id, slot_id),
        )
        assigned = await cur.fetchone()
        if assigned is not None:
            return assigned

    if (filament_type or color_rgba) and printer_id is not None:
        # Fallback ONLY among spools that are physically on THIS printer (assigned to one of its slots or
        # mounted on it). Matching against the whole inventory used to deduct grams from a spool sitting on a
        # shelf or loaded on another printer, just because its colour looked similar.
        cur = await conn.execute(
            """
            SELECT DISTINCT s.*
            FROM spools s
            WHERE s.archived = 0
              AND (
                s.id IN (SELECT spool_id FROM slot_assignments WHERE printer_id = ?)
                OR s.id = (SELECT mounted_spool_id FROM printers WHERE id = ?)
              )
            ORDER BY s.last_used_at DESC, s.id ASC
            """,
            (printer_id, printer_id),
        )
        candidates = await cur.fetchall()
        wanted_mat = material_family(filament_type)
        best_row = None
        best_dist = 999.0
        for row in candidates:
            row_mat = material_family(row["material"])
            if wanted_mat and row_mat and wanted_mat != row_mat:
                continue
            dist = color_distance(row["rgba"], color_rgba) if color_rgba else 0.0
            if dist < best_dist:
                best_dist = dist
                best_row = row
        if best_row is not None and best_dist <= 75.0:
            return best_row

    return None


def compute_cloud_failed_scale(
    status_code: int,
    start_time_str: str | None,
    end_time_str: str | None,
    cost_time_sec: float,
    est_total_grams: float,
) -> float:
    if status_code == 2:
        return 1.0

    dt_start = _parse_iso(start_time_str)
    dt_end = _parse_iso(end_time_str)
    elapsed_sec = 0.0
    if dt_start and dt_end and dt_end > dt_start:
        elapsed_sec = (dt_end - dt_start).total_seconds()
    elif cost_time_sec > 0:
        elapsed_sec = float(cost_time_sec)

    calibration_sec = 270.0
    if elapsed_sec <= calibration_sec:
        return 0.0

    if cost_time_sec > elapsed_sec * 1.15:
        predicted_sec = float(cost_time_sec)
    else:
        predicted_sec = max(float(cost_time_sec), calibration_sec + max(est_total_grams, 1.0) * 180.0)

    ratio = (elapsed_sec - calibration_sec) / max(predicted_sec - calibration_sec, 60.0)
    return round(min(0.95, max(0.0, ratio)), 4)


def _extract_cloud_task_rich_fields(h: dict[str, Any]) -> tuple[str, str | None, str | None]:
    """Extract (clean_title, makerworld_url, notes_summary) from a Bambu Cloud task dict."""
    raw_title = str(h.get("designTitle") or h.get("title") or f"Wydruk #{h.get('id')}").strip()
    inst_title = str(h.get("instanceTitle") or "").strip()
    try:
        design_id = int(h.get("designId") or 0)
    except (ValueError, TypeError):
        design_id = 0
    mw_url = f"https://makerworld.com/en/models/{design_id}" if design_id > 0 else None

    meta_parts: list[str] = []
    if inst_title and inst_title.lower() != raw_title.lower():
        meta_parts.append(f"MakerWorld: {inst_title}")
    client_type = str(h.get("createClientType") or "").strip()
    if client_type:
        meta_parts.append("App: Bambu Handy" if "handy" in client_type.lower() else f"Source: {client_type}")
    bed_type = str(h.get("bedType") or "").strip()
    if bed_type:
        meta_parts.append(f"Plate: {bed_type.replace('_', ' ')}")
    notes_summary = " • ".join(meta_parts) if meta_parts else None
    return raw_title, mw_url, notes_summary


async def sync_cloud_tasks(
    conn: aiosqlite.Connection | None = None,
    broadcast_cb: Callable[[], Any] | None = None,
    full_history: bool = False,
    on_spools_deducted_cb: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Synchronize Bambu Cloud tasks.

    - Default (`full_history=False`): fast incremental poll of latest 30 tasks; deducts spools for `tid > baseline`.
    - Full History (`full_history=True`): paginates through ALL historical Cloud tasks (94+ prints!),
      downloads S3 cover thumbnails concurrently, populates MakerWorld links & slicer metadata,
      deduplicates against Bambuddy/LAN records, and safely imports pre-baseline historical tasks
      WITHOUT subtracting old historical grams from today's active spools!
    """
    async with _get_cloud_sync_lock():
        own_conn = False
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        limited, rem_sec = is_cloud_rate_limited()
        if limited:
            _last_sync_info.update(
                {
                    "last_sync_at": now_iso,
                    "last_ok": False,
                    "error": f"HTTP 429 backoff ({int(round(rem_sec))}s remaining)",
                }
            )
            return {
                "ok": False,
                "skipped": True,
                "rate_limited": True,
                "retry_after_sec": rem_sec,
                "reason": "rate_limited_429",
            }
        try:
            if conn is None:
                conn = await get_db()
                own_conn = True
            settings = await get_all_settings(conn)
            token = settings.get("bambu_cloud_token") or ""
            if not token:
                _last_sync_info.update({"last_sync_at": now_iso, "last_ok": False, "error": "No Bambu Cloud token"})
                return {"ok": False, "reason": "no_token"}

            region = settings.get("bambu_cloud_region") or "global"
            default_cost_kg = max(0.0, _cloud_float_pref(settings, "default_cost_per_kg", 60.0))
            energy_rate = max(0.0, _cloud_float_pref(settings, "energy_cost_per_kwh", 1.15))
            avg_watts = max(0.0, _cloud_float_pref(settings, "printer_avg_watts", 95.0))
            waste_mult_pct = max(0.0, _cloud_float_pref(settings, "waste_multiplier_pct", 2.0))
            per_print_overhead_g = max(0.0, _cloud_float_pref(settings, "per_print_overhead_g", 1.5))
            use_per_mat_cal = str(settings.get("per_material_calibration") or "true").strip().lower() == "true"
            mat_waste_factors: dict[str, Any] = {}
            _raw_mwf_c = settings.get("material_waste_factors_json") or ""
            if _raw_mwf_c:
                try:
                    _pmwf = json.loads(_raw_mwf_c)
                    if isinstance(_pmwf, dict):
                        mat_waste_factors = _pmwf
                except Exception:
                    mat_waste_factors = {}

            uid = settings.get("bambu_cloud_uid") or ""
            if not uid:
                v = await validate_and_get_uid(token, region)
                if v.get("valid") and v.get("uid"):
                    uid = v["uid"]
                    await set_setting(conn, "bambu_cloud_uid", uid)
                    await conn.commit()

            cur_all_p = await conn.execute("SELECT * FROM printers ORDER BY is_active DESC, id ASC")
            all_printers = await cur_all_p.fetchall()
            printers_by_serial = {
                str(p["serial_number"]).strip().upper(): p
                for p in all_printers
                if p["serial_number"] and str(p["serial_number"]).strip()
            }
            bambu_printers = [
                p
                for p in all_printers
                if str((p["driver_type"] if "driver_type" in p.keys() else None) or "bambu").strip().lower() == "bambu"
            ]
            bambu_printers_by_serial = {
                str(p["serial_number"]).strip().upper(): p
                for p in bambu_printers
                if p["serial_number"] and str(p["serial_number"]).strip()
            }
            bambu_default_printer = next(
                (p for p in bambu_printers if p["is_active"]),
                bambu_printers[0] if bambu_printers else None,
            )

            await conn.execute(
                "CREATE TABLE IF NOT EXISTS deleted_cloud_tasks (cloud_task_id TEXT PRIMARY KEY, deleted_at TEXT DEFAULT (datetime('now')))"
            )
            cur_del_tasks = await conn.execute("SELECT cloud_task_id FROM deleted_cloud_tasks")
            deleted_task_ids: set[str] = {
                str(r["cloud_task_id"]).strip()
                for r in await cur_del_tasks.fetchall()
                if r["cloud_task_id"] and str(r["cloud_task_id"]).strip()
            }

            baseline_raw = settings.get("cloud_baseline_task_id")
            cloud_task_spool_hints: dict[str, dict[str, int]] = {}
            try:
                _raw_hints = json.loads(settings.get("cloud_task_spool_hints_json") or "{}")
                if isinstance(_raw_hints, dict):
                    for _tk, _tv in _raw_hints.items():
                        if isinstance(_tv, dict):
                            cloud_task_spool_hints[str(_tk).strip()] = {
                                str(sk): int(sv)
                                for sk, sv in _tv.items()
                                if sv is not None and str(sv).lstrip("-").isdigit() and int(sv) > 0
                            }
            except Exception:
                cloud_task_spool_hints = {}
            baseline_id = 0
            if baseline_raw is not None:
                try:
                    baseline_id = int(float(baseline_raw or 0))
                except (ValueError, TypeError):
                    baseline_id = 0

            def _safe_tid(item_dict: dict[str, Any]) -> int:
                try:
                    return int(item_dict.get("id") or 0)
                except (ValueError, TypeError):
                    return 0

            if full_history:
                hits = await fetch_all_cloud_tasks_paginated(token, region, max_tasks=600)
            else:
                data = await fetch_cloud_tasks(token, region, limit=30)
                first_page_hits = list(data.get("hits") or [])
                hits = list(first_page_hits)
                if baseline_raw is not None and len(first_page_hits) >= 30:
                    cur_known = await conn.execute(
                        "SELECT cloud_task_id, subtask_id FROM prints WHERE cloud_task_id IS NOT NULL OR subtask_id IS NOT NULL"
                    )
                    known_task_ids: set[str] = set(deleted_task_ids)
                    for kr in await cur_known.fetchall():
                        if kr["cloud_task_id"]:
                            known_task_ids.add(str(kr["cloud_task_id"]).strip())
                        if kr["subtask_id"]:
                            known_task_ids.add(str(kr["subtask_id"]).strip())

                    seen_page_tids: set[int] = {_safe_tid(h) for h in hits if _safe_tid(h) > 0}
                    prev_page = first_page_hits
                    for next_offset in (30, 60):
                        if len(prev_page) < 30:
                            break
                        oldest_tid = min((_safe_tid(ph) for ph in prev_page if _safe_tid(ph) > 0), default=0)
                        if oldest_tid <= baseline_id or str(oldest_tid) in known_task_ids:
                            break
                        nxt_data = await fetch_cloud_tasks(token, region, limit=30, offset=next_offset)
                        prev_page = list(nxt_data.get("hits") or [])
                        if not prev_page:
                            break
                        for ph in prev_page:
                            ptid = _safe_tid(ph)
                            if ptid > 0 and ptid not in seen_page_tids:
                                seen_page_tids.add(ptid)
                                hits.append(ph)

            def _safe_status_code(entry: dict[str, Any]) -> int:
                try:
                    raw = entry.get("status")
                    return int(raw) if raw is not None and str(raw).strip() != "" else 0
                except (TypeError, ValueError):
                    return 0

            if baseline_raw is None:
                # Only anchor baseline on terminal tasks (2=completed, 3=cancelled/failed) so an actively
                # running task (1/4) is never swallowed forever once it finishes!
                max_existing_id = max(
                    (_safe_tid(h) for h in hits if _safe_status_code(h) in (2, 3)),
                    default=0,
                )
                await set_setting(conn, "cloud_baseline_task_id", str(max_existing_id))
                await conn.commit()
                baseline_id = max_existing_id
                if not full_history:
                    _last_sync_info.update(
                        {"last_sync_at": now_iso, "last_ok": True, "imported_count": 0, "linked_count": 0, "error": None}
                    )
                    return {"ok": True, "baseline_initialized": max_existing_id, "imported": 0, "linked": 0}

            cur_open = await conn.execute(
                "SELECT id, subtask_id, cloud_task_id, started_at, created_at FROM prints WHERE status IN ('printing', 'finalizing')"
            )
            open_printing_rows = await cur_open.fetchall()
            open_printing_tids: set[str] = set()
            min_open_ts: float | None = None
            for opr in open_printing_rows:
                for col_k in ("cloud_task_id", "subtask_id"):
                    v_id = str(opr[col_k] or "").strip()
                    if v_id and v_id != "0":
                        open_printing_tids.add(v_id)
                dt_op = _parse_iso(opr["started_at"] or opr["created_at"])
                if dt_op is not None:
                    ts_op = dt_op.timestamp()
                    if min_open_ts is None or ts_op < min_open_ts:
                        min_open_ts = ts_op

            terminal_hits = []
            for h in hits:
                tid = _safe_tid(h)
                if tid <= 0:
                    continue
                if str(tid) in deleted_task_ids:
                    continue
                status_code = _safe_status_code(h)
                if status_code not in (2, 3):
                    continue
                matches_open_printing = str(tid) in open_printing_tids
                if not matches_open_printing and min_open_ts is not None:
                    dt_h = _parse_iso(h.get("startTime") or h.get("endTime"))
                    if dt_h is not None and dt_h.timestamp() >= (min_open_ts - 900.0):
                        matches_open_printing = True
                if not full_history and tid <= baseline_id and not matches_open_printing:
                    continue
                dev_id = str(h.get("deviceId") or "").strip().upper()
                if bambu_printers and bambu_printers_by_serial and dev_id and dev_id not in bambu_printers_by_serial:
                    continue
                terminal_hits.append(h)

            terminal_hits.sort(key=_safe_tid)

            # Pre-download S3 cover thumbnails in parallel batches for snappy full-history import!
            sem = asyncio.Semaphore(8)
            thumb_map: dict[str, str | None] = {}

            async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as dl_client:
                async def _grab_cover(hit_item: dict[str, Any]) -> None:
                    t_str = str(_safe_tid(hit_item))
                    c_url = hit_item.get("cover")
                    if not c_url:
                        return
                    async with sem:
                        thumb_map[t_str] = await download_cover_thumbnail(c_url, f"cloud_{t_str}", dl_client)

                await asyncio.gather(*[_grab_cover(h) for h in terminal_hits])

            imported_count = 0
            linked_count = 0
            spools_deducted_any = False

            for h in terminal_hits:
                tid_int = _safe_tid(h)
                tid_str = str(tid_int)
                if tid_str in deleted_task_ids:
                    continue
                should_deduct_spools = tid_int > baseline_id
                dev_id = str(h.get("deviceId") or "").strip().upper()
                task_printer = bambu_printers_by_serial.get(dev_id) or printers_by_serial.get(dev_id) or bambu_default_printer
                task_printer_id = task_printer["id"] if task_printer else None
                task_ams_type = (
                    task_printer["ams_type"]
                    if (task_printer and "ams_type" in task_printer.keys() and task_printer["ams_type"])
                    else "ams_lite"
                )
                task_avg_watts = float(
                    (task_printer["avg_watts"] if (task_printer and "avg_watts" in task_printer.keys() and task_printer["avg_watts"]) else 0)
                    or avg_watts
                )

                title, mw_url, auto_notes = _extract_cloud_task_rich_fields(h)
                try:
                    status_code = int(h.get("status") or 2)
                except (ValueError, TypeError):
                    status_code = 2
                is_cancelled_cloud = status_code == 3
                status_str = "completed" if status_code == 2 else "cancelled"
                start_str = h.get("startTime")
                end_str = h.get("endTime")
                try:
                    cost_time = int(float(h.get("costTime") or 0))
                except (ValueError, TypeError, OverflowError):
                    cost_time = 0
                dt_s_task = _parse_iso(start_str)
                dt_e_task = _parse_iso(end_str)
                elapsed_sec = (
                    int((dt_e_task - dt_s_task).total_seconds())
                    if (dt_s_task and dt_e_task and dt_e_task > dt_s_task)
                    else 0
                )
                if is_cancelled_cloud:
                    if elapsed_sec > 0 and cost_time > 0:
                        eff_task_dur = min(cost_time, elapsed_sec)
                    elif elapsed_sec > 0:
                        eff_task_dur = elapsed_sec
                    else:
                        eff_task_dur = cost_time
                else:
                    eff_task_dur = cost_time if cost_time > 0 else elapsed_sec
                plate_idx = h.get("plateIndex")
                thumb_file = thumb_map.get(tid_str)

                # 1. Exact match by cloud_task_id (prioritized over subtask_id to avoid UNIQUE conflicts)
                cur = await conn.execute(
                    "SELECT * FROM prints WHERE cloud_task_id = ? OR subtask_id = ? ORDER BY CASE WHEN cloud_task_id = ? THEN 0 ELSE 1 END, id DESC LIMIT 1",
                    (tid_str, tid_str, tid_str),
                )
                existing = await cur.fetchone()

                # Race guard: if LAN finalizer is actively finalizing/printing this job right now, defer Cloud sync
                # briefly (<=120–180s) so LAN Skip Object / AMS backup split-spool accounting completes first —
                # but NEVER defer forever once Bambu Cloud already confirms the task ended (>120s ago)!
                now_utc_dt = datetime.now(timezone.utc)
                dt_cloud_end = _parse_iso(end_str) if end_str else None
                cloud_ended_long_ago = (
                    dt_cloud_end is not None and (now_utc_dt - dt_cloud_end).total_seconds() > 120
                )
                if existing is not None and str(existing["status"] or "") in ("printing", "finalizing"):
                    ex_st = str(existing["status"] or "")
                    dt_fin = _parse_iso(existing["completed_at"]) if existing["completed_at"] else None
                    dt_st_ex = _parse_iso(existing["started_at"] or existing["created_at"])
                    if ex_st == "finalizing":
                        stale_fin = dt_fin is not None and (now_utc_dt - dt_fin).total_seconds() > 180
                    else:
                        stale_fin = cloud_ended_long_ago or (
                            dt_cloud_end is None and dt_st_ex is not None and (now_utc_dt - dt_st_ex).total_seconds() > 1800
                        )
                    if not stale_fin:
                        logger.debug("Deferring cloud task %s while LAN print #%s is %s", tid_str, existing["id"], ex_st)
                        continue

                if existing is None:
                    if task_printer_id is not None:
                        cur_act = await conn.execute(
                            "SELECT id, status, started_at, completed_at, created_at FROM prints WHERE status IN ('printing', 'finalizing') AND (printer_id = ? OR printer_id IS NULL)",
                            (task_printer_id,),
                        )
                    else:
                        cur_act = await conn.execute(
                            "SELECT id, status, started_at, completed_at, created_at FROM prints WHERE status IN ('printing', 'finalizing')"
                        )
                    act_rows = await cur_act.fetchall()
                    dt_cloud_check = _parse_iso(start_str) if start_str else None
                    should_defer = False
                    for ar in act_rows:
                        dt_ar = _parse_iso(ar["started_at"] or ar["created_at"])
                        if str(ar["status"] or "") == "finalizing":
                            # Staleness guard: measure from completed_at (stamped when finalizing starts),
                            # never started_at (which is hours old on long prints).
                            dt_ar_fin = _parse_iso(ar["completed_at"]) if ar["completed_at"] else None
                            if dt_ar_fin is None or (now_utc_dt - dt_ar_fin).total_seconds() <= 180:
                                should_defer = True
                                break
                        elif (
                            not cloud_ended_long_ago
                            and dt_cloud_check is not None
                            and dt_ar is not None
                            and abs((dt_cloud_check - dt_ar).total_seconds()) <= 900
                            and (dt_cloud_end is not None or (now_utc_dt - dt_ar).total_seconds() <= 1800)
                        ):
                            should_defer = True
                            break
                    if should_defer:
                        logger.debug("Deferring cloud task %s while printer %s has an active printing/finalizing LAN row", tid_str, task_printer_id)
                        continue

                # 2. Fuzzy match against LAN/Cloud-MQTT-recorded print (including stale orphaned printing/finalizing rows
                #    that passed the deferral guard above!) within +-15 minutes (pick closest timestamp!)
                if existing is None and start_str:
                    dt_cloud = _parse_iso(start_str)
                    if dt_cloud is not None:
                        if task_printer_id is not None:
                            cur = await conn.execute(
                                "SELECT * FROM prints WHERE cloud_task_id IS NULL AND started_at IS NOT NULL AND (printer_id = ? OR printer_id IS NULL)",
                                (task_printer_id,),
                            )
                        else:
                            cur = await conn.execute(
                                "SELECT * FROM prints WHERE cloud_task_id IS NULL AND started_at IS NOT NULL"
                            )
                        cand_rows = await cur.fetchall()
                        wanted_norm = _norm_title(title)
                        wanted_tokens = {w for w in re.findall(r"[a-z0-9]{3,}", (title or "").lower())}
                        generic_norms = {"aktywnywydruk", "activeprint", "wydruk", "printjob"}
                        best_cand = None
                        best_diff_sec = 901.0
                        for r in cand_rows:
                            dt_lan = _parse_iso(r["started_at"] or r["created_at"])
                            if dt_lan is None:
                                continue
                            diff_sec = abs((dt_cloud - dt_lan).total_seconds())
                            if diff_sec <= 900 and diff_sec < best_diff_sec:
                                r_norm = _norm_title(r["title"]) or _norm_title(r["filename"])
                                r_tokens = {
                                    w
                                    for w in re.findall(r"[a-z0-9]{3,}", f"{r['title'] or ''} {r['filename'] or ''}".lower())
                                    if w not in {"gcode", "3mf", "plate"}
                                }
                                has_title_overlap = bool(
                                    wanted_norm
                                    and r_norm
                                    and r_norm not in generic_norms
                                    and (wanted_norm in r_norm or r_norm in wanted_norm or bool(wanted_tokens & r_tokens))
                                )
                                is_untitled_lan = (not r_norm) or (r_norm in generic_norms)
                                if has_title_overlap or (is_untitled_lan and diff_sec <= 180):
                                    best_cand = r
                                    best_diff_sec = diff_sec
                        if best_cand is not None:
                            existing = best_cand

                if not full_history and tid_int <= baseline_id:
                    if existing is None or str(existing["status"] or "") not in ("printing", "finalizing"):
                        continue

                # Belt-and-suspenders: also check spool_usage_logs for existing print_id so we NEVER double-deduct!
                already_deducted = False
                if existing is not None:
                    already_deducted = int(existing["grams_deducted"] or 0) == 1
                    if not already_deducted:
                        cur_ul = await conn.execute(
                            "SELECT 1 FROM spool_usage_logs WHERE print_id = ? LIMIT 1",
                            (existing["id"],),
                        )
                        if await cur_ul.fetchone() is not None:
                            already_deducted = True
                            await conn.execute("UPDATE prints SET grams_deducted = 1 WHERE id = ?", (existing["id"],))

                if existing is not None and already_deducted:
                    local_dur = int(existing["duration_seconds"] or 0)
                    ex_was_open = str(existing["status"] or "") in ("printing", "finalizing")
                    # Never overwrite a short aborted/cancelled LAN duration with Bambu Cloud's full predicted costTime
                    needs_dur_fix = (not is_cancelled_cloud) and (str(existing["status"] or "") == "completed" or ex_was_open) and local_dur < 90 and eff_task_dur > 90
                    if (
                        ex_was_open
                        or existing["cloud_task_id"] != tid_str
                        or (thumb_file and not existing["thumbnail_file"])
                        or (mw_url and not existing["makerworld_url"])
                        or needs_dur_fix
                    ):
                        new_source = "hybrid" if existing["source"] == "lan" else existing["source"]
                        upd_dur = eff_task_dur if needs_dur_fix else local_dur
                        upd_kwh = (
                            round((eff_task_dur / 3600.0) * (task_avg_watts / 1000.0), 3)
                            if needs_dur_fix
                            else float(existing["energy_kwh"] or 0.0)
                        )
                        upd_e_pln = (
                            round(upd_kwh * energy_rate, 2)
                            if needs_dur_fix
                            else float(existing["energy_cost_pln"] or 0.0)
                        )
                        upd_status = status_str if ex_was_open else existing["status"]
                        upd_end_iso = dt_e_task.strftime("%Y-%m-%d %H:%M:%S") if dt_e_task else now_iso
                        await conn.execute(
                            """
                            UPDATE prints
                            SET cloud_task_id = ?,
                                status = ?,
                                completed_at = COALESCE(completed_at, ?),
                                thumbnail_file = COALESCE(thumbnail_file, ?),
                                makerworld_url = COALESCE(makerworld_url, ?),
                                notes = COALESCE(notes, ?),
                                duration_seconds = ?,
                                energy_kwh = ?,
                                energy_cost_pln = ?,
                                source = ?
                            WHERE id = ?
                            """,
                            (
                                tid_str,
                                upd_status,
                                upd_end_iso,
                                thumb_file,
                                mw_url,
                                auto_notes,
                                upd_dur,
                                upd_kwh,
                                upd_e_pln,
                                new_source,
                                existing["id"],
                            ),
                        )
                        linked_count += 1
                    continue

                # Never re-process ANY already-imported terminal cloud task (cancelled OR completed-unassigned):
                # otherwise an unassigned completed print silently charges a future unrelated spool loaded weeks later!
                if existing is not None and existing["cloud_task_id"] == tid_str and str(existing["status"] or "") not in ("printing", "finalizing"):
                    continue

                # Preserve terminal LAN / Cloud-MQTT records (e.g. failed 0g at layer 0 or unassigned print with G-code breakdown):
                # link Cloud metadata without clobbering locally recorded grams/duration/breakdown.
                if (
                    existing is not None
                    and str(existing["source"] or "") in ("lan", "cloud")
                    and not existing["cloud_task_id"]
                    and str(existing["status"] or "") in ("completed", "failed", "cancelled")
                    and (
                        (is_cancelled_cloud and str(existing["status"] or "") == "failed" and float(existing["filament_grams"] or 0.0) <= 0.0)
                        or (existing["slot_breakdown_json"] and existing["slot_breakdown_json"] not in ("[]", ""))
                    )
                ):
                    await conn.execute(
                        """
                        UPDATE prints
                        SET cloud_task_id = ?,
                            thumbnail_file = COALESCE(thumbnail_file, ?),
                            makerworld_url = COALESCE(makerworld_url, ?),
                            notes = COALESCE(notes, ?),
                            source = 'hybrid'
                        WHERE id = ?
                        """,
                        (tid_str, thumb_file, mw_url, auto_notes, existing["id"]),
                    )
                    linked_count += 1
                    continue

                raw_ams_details = h.get("amsDetailMapping")
                ams_details = [d for d in raw_ams_details if isinstance(d, dict)] if isinstance(raw_ams_details, list) else []
                try:
                    est_total = float(h.get("weight") or 0.0)
                    if not math.isfinite(est_total):
                        est_total = 0.0
                except (ValueError, TypeError, OverflowError):
                    est_total = 0.0
                detail_sum = 0.0
                for d in ams_details:
                    try:
                        dw = float(d.get("weight") or 0.0)
                        if math.isfinite(dw) and dw > 0:
                            detail_sum += dw
                    except (ValueError, TypeError, OverflowError):
                        pass
                if detail_sum > 0:
                    est_total = detail_sum

                # v8.2.0 Strict Single-Ledger Rule:
                # When PC was OFF and Bambu Cloud reports status == 3 (Cancelled/Failed), Bambu Cloud lacks exact failure %.
                # Record as Cancelled with 0g deducted & grams_deducted = 0 so the user can 1-tap [25%][50%][75%][Custom g]!
                if is_cancelled_cloud:
                    scale = 0.0
                    effective_deduct = False
                else:
                    scale = 1.0
                    effective_deduct = should_deduct_spools or (
                        existing is not None and str(existing["status"] or "") in ("printing", "finalizing")
                    )

                breakdown: list[dict[str, Any]] = []
                total_deducted_grams = 0.0
                total_cost_pln = 0.0
                primary_type = None
                primary_color = None
                planned_total_g = round(max(0.0, est_total), 2)

                if ams_details and detail_sum > 0:
                    aggregated: dict[tuple[int, int], dict[str, Any]] = {}
                    for item in ams_details:
                        try:
                            raw_w = float(item.get("weight") or 0.0)
                        except (ValueError, TypeError, OverflowError):
                            continue
                        if not math.isfinite(raw_w) or raw_w <= 0:
                            continue
                        ams_id, slot_id = map_cloud_ams_detail(item)
                        ftype = (item.get("targetFilamentType") or item.get("filamentType") or "").strip()
                        fcol = normalize_rgba(item.get("targetColor") or item.get("sourceColor"))
                        key = (ams_id, slot_id)
                        if key not in aggregated:
                            aggregated[key] = {
                                "ams_id": ams_id,
                                "slot_id": slot_id,
                                "raw_grams": 0.0,
                                "filament_type": ftype,
                                "rgba": fcol,
                            }
                        aggregated[key]["raw_grams"] += raw_w

                    overhead_added = False
                    for (ams_id, slot_id), info in aggregated.items():
                        planned_slot_g = round(info["raw_grams"], 2)
                        raw_scaled_g = round(info["raw_grams"] * scale, 2)
                        ftype = info["filament_type"]
                        fcol = info["rgba"]
                        if primary_type is None and ftype:
                            primary_type = ftype
                        if primary_color is None and fcol:
                            primary_color = hex6(fcol)

                        spool = None
                        if effective_deduct or is_cancelled_cloud:
                            _task_h = cloud_task_spool_hints.get(tid_str) or {}
                            _hint_sid = _task_h.get(f"{ams_id}:{slot_id}")
                            if not _hint_sid and ams_id in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2):
                                _hint_sid = _task_h.get(f"{EXTERNAL_AMS_ID}:0") or _task_h.get(f"{EXTERNAL_AMS_ID_2}:0")
                            if _hint_sid:
                                _cur_hs = await conn.execute("SELECT * FROM spools WHERE id = ?", (int(_hint_sid),))
                                spool = await _cur_hs.fetchone()
                                if spool is not None:
                                    logger.info(
                                        "[CloudSync] Task %s slot %s:%s resolved via mobile historical hint -> spool #%s",
                                        tid_str,
                                        ams_id,
                                        slot_id,
                                        spool["id"],
                                    )
                            if spool is None:
                                spool = await resolve_spool_for_slot(conn, task_printer_id, ams_id, slot_id, None, None)
                            if spool is None and ams_id == EXTERNAL_AMS_ID_2:
                                spool = await resolve_spool_for_slot(
                                    conn, task_printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, None, None
                                )
                            if (
                                spool is None
                                and ams_id in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2)
                                and task_printer is not None
                                and "mounted_spool_id" in task_printer.keys()
                                and task_printer["mounted_spool_id"]
                            ):
                                cur_ms = await conn.execute(
                                    "SELECT * FROM spools WHERE id = ? AND archived = 0",
                                    (int(task_printer["mounted_spool_id"]),),
                                )
                                spool = await cur_ms.fetchone()
                            if spool is None:
                                spool = await resolve_spool_for_slot(conn, task_printer_id, ams_id, slot_id, ftype, fcol)

                        sp_mat_c = (spool["material"] if spool else ftype) or "PLA"
                        sp_sub_c = (spool["subtype"] if (spool and "subtype" in spool.keys()) else "") or ""
                        eff_waste_c, waste_src_c = resolve_effective_waste_pct(
                            waste_mult_pct, mat_waste_factors, sp_mat_c, sp_sub_c, use_per_material=use_per_mat_cal
                        )
                        if effective_deduct and raw_scaled_g > 0.0 and (eff_waste_c > 0.0 or per_print_overhead_g > 0.0):
                            add_ov_c = not overhead_added
                            grams, acct_c = build_filament_accounting_breakdown(
                                raw_scaled_g,
                                waste_multiplier_pct=eff_waste_c,
                                waste_source=waste_src_c,
                                startup_overhead_g=per_print_overhead_g,
                                add_overhead=add_ov_c,
                                overhead_source="cloud_static_fallback",
                                density_ratio=1.0,
                                density_meta={
                                    "slicer_density_g_cm3": None,
                                    "density_factor": 1.0,
                                    "density_source": "skipped_cloud_no_gcode_meta",
                                    "applied": False,
                                },
                                ams_changes_count=0,
                                ams_change_waste_g=0.0,
                                ams_waste_skipped_reason="cloud_weight_includes_flush",
                            )
                            overhead_added = True
                        else:
                            grams, acct_c = build_filament_accounting_breakdown(
                                raw_scaled_g,
                                waste_multiplier_pct=0.0,
                                waste_source=waste_src_c,
                                startup_overhead_g=0.0,
                                add_overhead=False,
                                overhead_source="none",
                                density_ratio=1.0,
                                density_meta={"density_factor": 1.0, "density_source": "skipped_cloud_no_gcode_meta", "applied": False},
                                ams_waste_skipped_reason="cloud_weight_includes_flush",
                            )
                        logger.debug(
                            "[Accounting/Cloud] task=%s slot=%s:%s spool=#%s base=%.2fg dens=1.0(cloud) ov=%.2fg waste=%.2fg(%.2f%% %s) -> total=%.2fg",
                            tid_str,
                            ams_id,
                            slot_id,
                            spool["id"] if spool else None,
                            acct_c["base_slicer_g"],
                            acct_c["startup_overhead_g"],
                            acct_c["waste_factor_g"],
                            acct_c["waste_pct"],
                            acct_c["waste_source"],
                            acct_c["total_deducted_g"],
                        )

                        spool_cost_kg = (
                            float(spool["cost_per_kg"])
                            if (spool is not None and spool["cost_per_kg"] is not None)
                            else default_cost_kg
                        )
                        slot_cost = round((grams / 1000.0) * spool_cost_kg, 2)
                        total_deducted_grams = round(total_deducted_grams + grams, 2)
                        total_cost_pln = round(total_cost_pln + slot_cost, 2)

                        breakdown.append(
                            {
                                "ams_id": ams_id,
                                "slot_id": slot_id,
                                "slot_label": format_slot_label(ams_id, slot_id, task_ams_type),
                                "grams": grams,
                                "planned_grams": planned_slot_g,
                                "filament_type": ftype or (spool["material"] if spool else "PLA"),
                                "color": hex6(fcol),
                                "spool_id": spool["id"] if spool else None,
                                "spool_name": format_spool_display_name(spool)
                                if spool
                                else (f"{ftype or 'PLA'} ({hex6(fcol)})"),
                                "filament_label": format_spool_filament_label(spool) if spool else "",
                                "cost_pln": slot_cost,
                                "accounting": acct_c,
                            }
                        )
                elif est_total > 0:
                    # External / Non-AMS fallback: check historical mobile hint FIRST, then printer.mounted_spool_id, External Slot 255/0, Slot 0/0!
                    raw_ext_g = round(est_total * scale, 2)
                    spool = None
                    if effective_deduct or is_cancelled_cloud:
                        _task_h_ext = cloud_task_spool_hints.get(tid_str) or {}
                        _hint_ext_sid = (
                            _task_h_ext.get(f"{EXTERNAL_AMS_ID}:0")
                            or _task_h_ext.get(f"{EXTERNAL_AMS_ID_2}:0")
                            or (next(iter(_task_h_ext.values())) if len(_task_h_ext) == 1 else None)
                        )
                        if _hint_ext_sid:
                            _cur_hse = await conn.execute("SELECT * FROM spools WHERE id = ?", (int(_hint_ext_sid),))
                            spool = await _cur_hse.fetchone()
                            if spool is not None:
                                logger.info(
                                    "[CloudSync] Task %s (external) resolved via mobile historical hint -> spool #%s",
                                    tid_str,
                                    spool["id"],
                                )
                        msid = None
                        if spool is None and task_printer is not None and "mounted_spool_id" in task_printer.keys() and task_printer["mounted_spool_id"]:
                            msid = int(task_printer["mounted_spool_id"])
                        if spool is None and msid:
                            cur_ms = await conn.execute("SELECT * FROM spools WHERE id = ? AND archived = 0", (msid,))
                            spool = await cur_ms.fetchone()
                        if spool is None:
                            spool = await resolve_spool_for_slot(conn, task_printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, None, None)
                        if spool is None:
                            spool = await resolve_spool_for_slot(conn, task_printer_id, 0, 0, None, None)

                    sp_mat_e = (spool["material"] if spool else "PLA") or "PLA"
                    sp_sub_e = (spool["subtype"] if (spool and "subtype" in spool.keys()) else "") or ""
                    eff_waste_e, waste_src_e = resolve_effective_waste_pct(
                        waste_mult_pct, mat_waste_factors, sp_mat_e, sp_sub_e, use_per_material=use_per_mat_cal
                    )
                    if effective_deduct and raw_ext_g > 0.0 and (eff_waste_e > 0.0 or per_print_overhead_g > 0.0):
                        grams, acct_e = build_filament_accounting_breakdown(
                            raw_ext_g,
                            waste_multiplier_pct=eff_waste_e,
                            waste_source=waste_src_e,
                            startup_overhead_g=per_print_overhead_g,
                            add_overhead=True,
                            overhead_source="cloud_static_fallback",
                            density_ratio=1.0,
                            density_meta={
                                "slicer_density_g_cm3": None,
                                "density_factor": 1.0,
                                "density_source": "skipped_cloud_no_gcode_meta",
                                "applied": False,
                            },
                            ams_changes_count=0,
                            ams_change_waste_g=0.0,
                            ams_waste_skipped_reason="cloud_weight_includes_flush",
                        )
                    else:
                        grams, acct_e = build_filament_accounting_breakdown(
                            raw_ext_g,
                            waste_multiplier_pct=0.0,
                            waste_source=waste_src_e,
                            startup_overhead_g=0.0,
                            add_overhead=False,
                            overhead_source="none",
                            density_ratio=1.0,
                            density_meta={"density_factor": 1.0, "density_source": "skipped_cloud_no_gcode_meta", "applied": False},
                            ams_waste_skipped_reason="cloud_weight_includes_flush",
                        )

                    spool_cost_kg = (
                        float(spool["cost_per_kg"])
                        if (spool is not None and spool["cost_per_kg"] is not None)
                        else default_cost_kg
                    )
                    slot_cost = round((grams / 1000.0) * spool_cost_kg, 2)
                    total_deducted_grams = grams
                    total_cost_pln = slot_cost
                    if spool:
                        primary_type = spool["material"]
                        primary_color = hex6(spool["rgba"])
                    breakdown.append(
                        {
                            "ams_id": EXTERNAL_AMS_ID,
                            "slot_id": EXTERNAL_SLOT_ID,
                            "slot_label": "External / Mounted Spool",
                            "grams": grams,
                            "planned_grams": planned_total_g,
                            "filament_type": primary_type or "PLA",
                            "color": primary_color or "#00AE42",
                            "spool_id": spool["id"] if spool else None,
                            "spool_name": format_spool_display_name(spool)
                            if spool
                            else "Bambu Cloud Archive",
                            "filament_label": format_spool_filament_label(spool) if spool else "",
                            "cost_pln": slot_cost,
                            "accounting": acct_e,
                        }
                    )

                dt_start_iso = (
                    _parse_iso(start_str).strftime("%Y-%m-%d %H:%M:%S") if _parse_iso(start_str) else now_iso
                )
                dt_end_iso = (
                    _parse_iso(end_str).strftime("%Y-%m-%d %H:%M:%S") if _parse_iso(end_str) else now_iso
                )
                e_kwh = round((eff_task_dur / 3600.0) * (task_avg_watts / 1000.0), 3) if eff_task_dur > 0 else 0.0
                e_pln = round(e_kwh * energy_rate, 2) if e_kwh > 0 else 0.0
                has_mapped_deduction = any(
                    b.get("spool_id") and float(b.get("grams") or 0.0) > 0.0 for b in breakdown
                )
                if is_cancelled_cloud:
                    mark_deducted_flag = 0
                elif effective_deduct and breakdown and not has_mapped_deduction:
                    mark_deducted_flag = 0
                else:
                    mark_deducted_flag = 1

                if existing is not None:
                    print_id = existing["id"]
                    eff_cloud_dur = (
                        eff_task_dur
                        if eff_task_dur > 0 and (is_cancelled_cloud or eff_task_dur > 90)
                        else max(int(existing["duration_seconds"] or 0), eff_task_dur)
                    )
                    eff_e_kwh = round((eff_cloud_dur / 3600.0) * (task_avg_watts / 1000.0), 3) if eff_cloud_dur > 0 else e_kwh
                    eff_e_pln = round(eff_e_kwh * energy_rate, 2) if eff_e_kwh > 0 else e_pln
                    cur_claim_cloud = await conn.execute(
                        """
                        UPDATE prints
                        SET title = ?,
                            status = ?,
                            source = 'cloud',
                            cloud_task_id = ?,
                            subtask_id = COALESCE(subtask_id, ?),
                            plate_index = COALESCE(plate_index, ?),
                            filament_grams = ?,
                            planned_grams = ?,
                            filament_type = COALESCE(?, filament_type),
                            filament_color = COALESCE(?, filament_color),
                            cost_pln = ?,
                            energy_kwh = ?,
                            energy_cost_pln = ?,
                            duration_seconds = ?,
                            thumbnail_file = COALESCE(?, thumbnail_file),
                            makerworld_url = COALESCE(?, makerworld_url),
                            notes = COALESCE(notes, ?),
                            grams_deducted = ?,
                            slot_breakdown_json = ?,
                            started_at = COALESCE(started_at, ?),
                            completed_at = ?
                        WHERE id = ? AND COALESCE(grams_deducted, 0) = 0
                        """,
                        (
                            title,
                            status_str,
                            tid_str,
                            tid_str,
                            plate_idx,
                            total_deducted_grams,
                            planned_total_g,
                            primary_type,
                            primary_color,
                            total_cost_pln,
                            eff_e_kwh,
                            eff_e_pln,
                            eff_cloud_dur,
                            thumb_file,
                            mw_url,
                            auto_notes,
                            mark_deducted_flag,
                            json.dumps(breakdown, ensure_ascii=False),
                            dt_start_iso,
                            dt_end_iso,
                            print_id,
                        ),
                    )
                    if cur_claim_cloud.rowcount == 0:
                        # The LAN finalizer claimed this print between our read and this write: it has already
                        # been deducted, so deducting again here would double-count it.
                        linked_count += 1
                        continue
                else:
                    cur = await conn.execute(
                        """
                        INSERT INTO prints (
                            printer_id, title, filename, status, source, subtask_id, cloud_task_id,
                            plate_index, filament_grams, planned_grams, filament_type, filament_color, cost_pln,
                            energy_kwh, energy_cost_pln, duration_seconds, thumbnail_file,
                            makerworld_url, notes, grams_deducted, slot_breakdown_json,
                            started_at, completed_at
                        ) VALUES (?, ?, ?, ?, 'cloud', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            task_printer_id,
                            title,
                            f"{title}.3mf",
                            status_str,
                            tid_str,
                            tid_str,
                            plate_idx,
                            total_deducted_grams,
                            planned_total_g,
                            primary_type,
                            primary_color,
                            total_cost_pln,
                            e_kwh,
                            e_pln,
                            eff_task_dur,
                            thumb_file,
                            mw_url,
                            auto_notes,
                            mark_deducted_flag,
                            json.dumps(breakdown, ensure_ascii=False),
                            dt_start_iso,
                            dt_end_iso,
                        ),
                    )
                    print_id = cur.lastrowid

                # Deduct grams ONLY for completed prints newer than baseline_id!
                auto_arch_g = 0.0
                try:
                    auto_arch_g = max(0.0, float(settings.get("auto_archive_empty_g") or 0.0))
                except (TypeError, ValueError):
                    auto_arch_g = 0.0
                if existing is None and status_str == "completed" and eff_task_dur > 0 and task_printer_id is not None:
                    await conn.execute(
                        "UPDATE printers SET runtime_seconds = COALESCE(runtime_seconds, 0) + ? WHERE id = ?",
                        (int(eff_task_dur), int(task_printer_id)),
                    )
                if effective_deduct:
                    for entry in breakdown:
                        sp_id = entry.get("spool_id")
                        g_used = float(entry.get("grams") or 0.0)
                        if sp_id and g_used > 0:
                            # If user physically weighed the spool AFTER this print finished, don't double-charge it
                            cur_lw = await conn.execute("SELECT last_weighed_at FROM spools WHERE id = ?", (sp_id,))
                            row_lw = await cur_lw.fetchone()
                            last_w_at = str(row_lw["last_weighed_at"] or "").strip() if row_lw else ""
                            weighed_after_print = bool(last_w_at and dt_end_iso and last_w_at > dt_end_iso)
                            if not weighed_after_print:
                                spools_deducted_any = True
                                await conn.execute(
                                    """
                                    UPDATE spools
                                    SET weight_used = ROUND(COALESCE(weight_used, 0.0) + ?, 2),
                                        grams_used_since_last_weigh = ROUND(COALESCE(grams_used_since_last_weigh, 0.0) + ?, 2),
                                        last_used_at = CASE WHEN last_used_at IS NULL OR last_used_at < ? THEN ? ELSE last_used_at END,
                                        updated_at = CASE WHEN updated_at IS NULL OR updated_at < ? THEN ? ELSE updated_at END
                                    WHERE id = ?
                                    """,
                                    (g_used, g_used, dt_end_iso, dt_end_iso, dt_end_iso, dt_end_iso, sp_id),
                                )
                                if auto_arch_g > 0.0:
                                    cur_sp_rem = await conn.execute(
                                        "SELECT label_weight, weight_used FROM spools WHERE id = ?",
                                        (sp_id,),
                                    )
                                    sp_rem_row = await cur_sp_rem.fetchone()
                                    if sp_rem_row:
                                        rem_after = max(0.0, float(sp_rem_row["label_weight"] or 1000.0) - float(sp_rem_row["weight_used"] or 0.0))
                                        if rem_after <= auto_arch_g:
                                            await conn.execute(
                                                "UPDATE spools SET archived = 1, drying_started_at = NULL, drying_until = NULL, drying_target_temp = NULL, updated_at = datetime('now') WHERE id = ?",
                                                (sp_id,),
                                            )
                            await conn.execute(
                                """
                                INSERT INTO spool_usage_logs (
                                    spool_id, print_id, printer_id, print_title,
                                    grams_used, cost_pln, status, source, created_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    sp_id,
                                    print_id,
                                    task_printer_id,
                                    title,
                                    g_used,
                                    entry.get("cost_pln") or 0.0,
                                    status_str,
                                    "cloud_pre_weigh" if weighed_after_print else "cloud",
                                    dt_end_iso,
                                ),
                            )

                imported_count += 1

            await set_setting(conn, "last_cloud_sync_at", now_iso)
            await conn.commit()

            _last_sync_info.update(
                {
                    "last_sync_at": now_iso,
                    "last_ok": True,
                    "imported_count": imported_count,
                    "linked_count": linked_count,
                    "error": None,
                }
            )
            if spools_deducted_any and on_spools_deducted_cb is not None:
                try:
                    cb_res = on_spools_deducted_cb()
                    if asyncio.iscoroutine(cb_res):
                        await cb_res
                except Exception as exc:
                    logger.debug("Post-cloud-deduction filament sync callback error: %s", exc)

            if (imported_count > 0 or linked_count > 0) and broadcast_cb is not None:
                try:
                    res = broadcast_cb()
                    if asyncio.iscoroutine(res):
                        await res
                except Exception as exc:
                    logger.debug("Cloud sync broadcast callback failed: %s", exc)

            return {
                "ok": True,
                "imported": imported_count,
                "linked": linked_count,
                "spools_deducted": spools_deducted_any,
                "checked": len(terminal_hits),
                "total_cloud_tasks": _last_sync_info.get("total_cloud_tasks", len(hits)),
                "last_sync_at": now_iso,
            }
        except Exception as exc:
            if conn is not None:
                try:
                    await conn.rollback()
                except Exception as exc:
                    logger.debug("Cloud sync rollback failed: %s", exc)
            logger.warning("Cloud sync error: %s", exc)
            _last_sync_info.update({"last_sync_at": now_iso, "last_ok": False, "error": str(exc)})
            return {"ok": False, "error": str(exc)}
        finally:
            if own_conn and conn is not None:
                await conn.close()


_cloud_filament_locks: dict[int, asyncio.Lock] = {}


def _get_cloud_filament_lock() -> asyncio.Lock:
    lid = id(asyncio.get_running_loop())
    lk = _cloud_filament_locks.get(lid)
    if lk is None:
        lk = asyncio.Lock()
        _cloud_filament_locks[lid] = lk
    return lk


_last_filament_manager_sync: dict[str, Any] = {
    "last_sync_at": None,
    "last_ok": None,
    "updated_count": 0,
    "created_count": 0,
    "imported_count": 0,
    "deleted_count": 0,
    "unchanged_count": 0,
    "total_cloud_spools": 0,
    "error": None,
}


def get_last_filament_manager_sync_info() -> dict[str, Any]:
    return dict(_last_filament_manager_sync)


def _clean_cloud_rfid(val: Any) -> str:
    if not val:
        return ""
    s = re.sub(r"[\s-]+", "", str(val).strip().upper())
    if len(s) < 8 or all(ch == "0" for ch in s):
        return ""
    return s


def _extract_cloud_hit_rfid(hit: dict[str, Any] | None) -> str:
    if not isinstance(hit, dict):
        return ""
    for key in ("RFID", "rfid", "tray_uuid", "trayUuid", "tagUid", "rfidUid"):
        cleaned = _clean_cloud_rfid(hit.get(key))
        if cleaned:
            return cleaned
    return ""


def _normalize_cloud_filament_type(raw_mat: Any) -> str:
    m = str(raw_mat or "PLA").strip().upper().split()[0] if str(raw_mat or "").strip() else "PLA"
    if m.startswith("NYLON") or m in ("PA6", "PA12", "PAHT", "PA-CF", "PAHT-CF"):
        return "PA"
    for fam in ("PLA", "PETG", "TPU", "ABS", "ASA", "PC", "PVA", "PET", "PPA", "PPS"):
        if m == fam or m.startswith(f"{fam}-") or m.startswith(f"{fam}+"):
            return fam
    if m.startswith("PLA"):
        return "PLA"
    if m.startswith("PETG"):
        return "PETG"
    if m.startswith("TPU"):
        return "TPU"
    return m or "PLA"


_CLOUD_BAMBU_FILAMENT_IDS: dict[str, str] = {
    "PLA BASIC": "GFA00",
    "PLA MATTE": "GFA01",
    "PLA METAL": "GFA02",
    "PLA SILK": "GFA05",
    "PLA SILK+": "GFA06",
    "PLA MARBLE": "GFA07",
    "PLA SPARKLE": "GFA08",
    "PLA TOUGH": "GFA09",
    "PLA TOUGH+": "GFA10",
    "PLA AERO": "GFA11",
    "PLA GLOW": "GFA12",
    "PLA DYNAMIC": "GFA13",
    "PLA GALAXY": "GFA15",
    "PLA WOOD": "GFA16",
    "PLA TRANSLUCENT": "GFA17",
    "PLA LITE": "GFA18",
    "PLA PURE": "GFA19",
    "PLA-CF": "GFA50",
    "PETG BASIC": "GFG00",
    "PETG TRANSLUCENT": "GFG01",
    "PETG HF": "GFG02",
    "PETG MATTE": "GFG03",
    "PETG-CF": "GFG50",
    "ABS": "GFB00",
    "ABS BASIC": "GFB00",
    "ABS-GF": "GFB50",
    "ASA": "GFB01",
    "ASA BASIC": "GFB01",
    "ASA-AERO": "GFB02",
    "ASA-CF": "GFB51",
    "TPU 95A HF": "GFU00",
    "TPU 95A": "GFU01",
    "TPU BASIC": "GFU01",
    "TPU FOR AMS": "GFU02",
    "TPU 90A": "GFU03",
    "TPU 85A": "GFU04",
    "PC": "GFC00",
    "PC BASIC": "GFC00",
    "PC FR": "GFC01",
    "PA-CF": "GFN03",
    "PAHT-CF": "GFN04",
    "PA6-CF": "GFN05",
    "PPA-CF": "GFN06",
    "PA6-GF": "GFN08",
    "PET-CF": "GFT01",
    "PPS-CF": "GFT02",
    "PVA": "GFS04",
    "PVA BASIC": "GFS04",
    "SUPPORT FOR PLA": "GFS02",
    "SUPPORT FOR PLA/PETG": "GFS05",
}

_CLOUD_GENERIC_FILAMENT_IDS: dict[str, str] = {
    "PLA": "GFL99",
    "PLA-CF": "GFL98",
    "PETG": "GFG99",
    "PETG-CF": "GFG98",
    "TPU": "GFU99",
    "ABS": "GFB99",
    "ASA": "GFB98",
    "PC": "GFC99",
    "PA": "GFN99",
    "PA-CF": "GFN98",
    "PVA": "GFS99",
    "PET": "GFT97",
    "PPA": "GFN97",
    "PPS": "GFT97",
}


def _resolve_cloud_filament_id(vendor: str, fil_type: str, fil_name: str) -> str:
    v_low = vendor.strip().lower()
    fn_up = fil_name.strip().upper()
    ft_up = fil_type.strip().upper()
    if "bambu" in v_low:
        if fn_up in _CLOUD_BAMBU_FILAMENT_IDS:
            return _CLOUD_BAMBU_FILAMENT_IDS[fn_up]
        for k, code in sorted(_CLOUD_BAMBU_FILAMENT_IDS.items(), key=lambda kv: len(kv[0]), reverse=True):
            if k in fn_up:
                return code
        return {
            "PLA": "GFA00",
            "PETG": "GFG02",
            "ABS": "GFB00",
            "ASA": "GFB01",
            "TPU": "GFU01",
            "PC": "GFC00",
            "PA": "GFN04",
            "PVA": "GFS04",
        }.get(ft_up, "GFA00")
    if "polymaker" in v_low:
        if "POLYTERRA" in fn_up:
            return "GFL01"
        if ft_up == "PLA":
            return "GFL00"
        if ft_up == "PETG":
            return "GFG60"
        if ft_up == "ABS":
            return "GFB60"
        if ft_up == "ASA":
            return "GFB61"
    if "esun" in v_low and ft_up == "PLA":
        return "GFL03"
    if "overture" in v_low and ft_up == "PLA":
        return "GFL05" if "MATTE" in fn_up else "GFL04"
    if "sunlu" in v_low:
        if ft_up == "PETG":
            return "GFSNL08"
        if "MATTE" in fn_up:
            return "GFSNL02"
        if "SILK" in fn_up:
            return "GFSNL05"
        if ft_up == "PLA":
            return "GFSNL03"
    if "SILK" in fn_up and ft_up == "PLA":
        return "GFL96"
    for k, code in sorted(_CLOUD_GENERIC_FILAMENT_IDS.items(), key=lambda kv: len(kv[0]), reverse=True):
        if k == fn_up or ("-" in k and k in fn_up):
            return code
    return _CLOUD_GENERIC_FILAMENT_IDS.get(ft_up, "GFL99")


def _build_cloud_filament_fields(spool_row: Any) -> tuple[str, str, str, str, str]:
    """Return `(filamentVendor, filamentType, filamentName, filamentId, color_hex)` for Bambu Filament Manager v2."""
    keys = spool_row.keys() if hasattr(spool_row, "keys") else spool_row
    brand = str((spool_row["brand"] if "brand" in keys else "") or "Generic").strip() or "Generic"
    raw_mat = str((spool_row["material"] if "material" in keys else "") or "PLA").strip() or "PLA"
    fil_type = _normalize_cloud_filament_type(raw_mat)
    sub = str((spool_row["subtype"] if "subtype" in keys else "") or "").strip()
    if sub:
        if sub.upper().startswith(fil_type.upper()):
            fil_name = sub
        elif fil_type.upper() in sub.upper().split():
            fil_name = sub
        else:
            fil_name = f"{fil_type} {sub}"
    else:
        raw_up = raw_mat.upper()
        if raw_up != fil_type.upper() and ("-" in raw_mat or raw_up.startswith(fil_type.upper())):
            fil_name = raw_mat
        else:
            fil_name = f"{fil_type} Basic" if "bambu" in brand.lower() else fil_type
    # Non-Bambu vendors in Bambu Cloud use Genericvendor or known third-party vendor name
    known_vendors = {"bambu lab", "polymaker", "esun", "overture", "sunlu", "generic"}
    cloud_vendor = brand if brand.lower() in known_vendors else "Generic"
    if cloud_vendor == "Generic" and brand.lower() not in ("generic", ""):
        fil_id = _resolve_cloud_filament_id("Generic", fil_type, fil_name)
    else:
        fil_id = _resolve_cloud_filament_id(cloud_vendor, fil_type, fil_name)
    raw_col = (
        spool_row["rgba"]
        if ("rgba" in keys and spool_row["rgba"])
        else (spool_row["hex"] if "hex" in keys else "#FFFFFF")
    )
    col_hex = hex6(str(raw_col or "#FFFFFF")).upper()
    return cloud_vendor, fil_type, fil_name, fil_id, col_hex


async def fetch_cloud_filament_v2(
    token: str,
    region: str = "global",
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Fetch all spools from Bambu Cloud Filament Manager (`GET /v1/design-user-service/my/filament/v2`)."""
    if not token:
        return []
    url = f"{_api_base(region)}/v1/design-user-service/my/filament/v2"
    all_hits: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    own_client = False
    if client is None:
        client = httpx.AsyncClient(timeout=20.0)
        own_client = True
    try:
        offset = 0
        limit = 100
        while offset < 2000:
            limited, rem_sec = is_cloud_rate_limited()
            if limited:
                raise RuntimeError(f"Bambu Cloud HTTP 429 backoff active ({int(round(rem_sec))}s remaining)")
            resp = await client.get(url, headers=_headers(token), params={"offset": offset, "limit": limit})
            record_cloud_http_status(resp.status_code, (getattr(resp, "headers", None) or {}).get("Retry-After"))
            if resp.status_code in (401, 403):
                raise PermissionError(f"Bambu Cloud token expired/unauthorized (HTTP {resp.status_code}) — sign in again")
            resp.raise_for_status()
            data = resp.json() if resp.content else {}
            hits = []
            if isinstance(data, dict):
                if isinstance(data.get("hits"), list):
                    hits = data["hits"]
                elif isinstance(data.get("data"), dict) and isinstance(data["data"].get("hits"), list):
                    hits = data["data"]["hits"]
            if not hits:
                break
            added = 0
            for h in hits:
                if not isinstance(h, dict):
                    continue
                try:
                    hid = int(h.get("id") or 0)
                except (ValueError, TypeError):
                    continue
                if hid > 0 and hid not in seen_ids:
                    seen_ids.add(hid)
                    all_hits.append(h)
                    added += 1
            if len(hits) < limit or added == 0:
                break
            offset += len(hits)
        return all_hits
    finally:
        if own_client:
            await client.aclose()


async def delete_cloud_filament_v2(
    token: str,
    cloud_spool_id: int,
    region: str = "global",
    client: httpx.AsyncClient | None = None,
    *,
    fallback_filament_name: str = "PLA Basic",
    fallback_total_weight: int = 1000,
) -> tuple[bool, str]:
    """Delete an archived/finished spool from Bambu Cloud Filament Manager v2.

    Tries standard REST `DELETE .../my/filament/v2/{id}`, falls back to `DELETE .../my/filament/v2?id={id}`,
    and if Bambu rejects deletion (e.g. AMS-bound OEM RFID spool) gracefully zeroes `netWeight = 0` via PUT
    so Bambu Handy never shows stale remaining grams for finished/deleted spools!
    """
    cid = int(cloud_spool_id or 0)
    if not token or cid <= 0:
        return False, "missing_token_or_id"
    url = f"{_api_base(region)}/v1/design-user-service/my/filament/v2"
    own_client = False
    if client is None:
        client = httpx.AsyncClient(timeout=15.0)
        own_client = True
    try:
        try:
            r1 = await client.delete(f"{url}/{cid}", headers=_headers(token))
            if 200 <= r1.status_code < 300:
                return True, "deleted_path"
            if r1.status_code in (401, 403):
                return False, f"HTTP {r1.status_code}"
        except Exception as exc:
            r1 = None
            logger.debug("Cloud Filament DELETE /{id} fallback for %s: %s", cid, exc)

        try:
            r2 = await client.delete(url, headers=_headers(token), params={"id": cid})
            if 200 <= r2.status_code < 300:
                return True, "deleted_query"
            if r2.status_code in (401, 403):
                return False, f"HTTP {r2.status_code}"
        except Exception as exc:
            logger.debug("Cloud Filament DELETE ?id= fallback for %s: %s", cid, exc)

        # Fallback for AMS-locked OEM RFID spools: zero remaining weight so Handy shows 0g (empty)
        try:
            r3 = await client.put(
                url,
                headers=_headers(token),
                json={
                    "id": cid,
                    "filamentName": str(fallback_filament_name or "PLA Basic"),
                    "netWeight": 0,
                    "totalNetWeight": max(50, int(fallback_total_weight or 1000)),
                },
            )
            if 200 <= r3.status_code < 300:
                return True, "zeroed_fallback"
            return False, f"HTTP {r3.status_code}"
        except Exception as exc:
            return False, str(exc)
    finally:
        if own_client:
            await client.aclose()


def _cloud_vendors_compatible(local_vendor: str, cloud_vendor: str) -> bool:
    lv = str(local_vendor or "").strip().lower()
    cv = str(cloud_vendor or "").strip().lower()
    if not lv or not cv or lv == "generic" or cv == "generic":
        return True
    return lv == cv or (lv in cv) or (cv in lv)


async def sync_cloud_filament_manager(
    conn: aiosqlite.Connection | None = None,
    force: bool = False,
    token_override: str | None = None,
    region_override: str | None = None,
) -> dict[str, Any]:
    """Bidirectional Sync with official Bambu Studio / Bambu Handy Cloud Filament Manager v2!

    Guarantees:
    1. Multi-Roll Safe Deduplication:
       1) cloud_spool_id -> 2) rfid_uid/tray_uid -> 3) spoolman_id note -> 4) client_uuid note
       -> 5) explicit "SpoolPilot #<id>" / "BambuSpool #<id>" note tag
       -> 6) Safe 1-to-1 unclaimed non-RFID match (exact material + RGB <= 18 + compatible vendor + totalWeight +-50g)
       so pre-existing non-RFID spools in Bambu Handy & SpoolPilot link cleanly without duplicating!
    2. Bidirectional New Spool Import: genuinely new Cloud spools (not deleted/archived) are imported
       automatically into SpoolPilot so spools added/scanned in Bambu Handy appear right away!
    3. Stale Cloud Cleanup: spools finished, archived, or deleted in SpoolPilot are deleted (or zeroed to 0g
       on RFID-locked OEM spools) in Bambu Cloud so Bambu Handy never shows stale phantom spools!
    4. Full Metadata PUT + OEM Fallback: updates weight, color, name, vendor & notes (with automatic
       weight-only PUT fallback for read-only OEM RFID metadata).
    5. CRITICAL Single-Ledger Weight Rule: Cloud Filament Manager import NEVER overwrites `weight_used`
       of an already-tracked local spool; SpoolPilot's print ledger remains the single source of truth!
    """
    async with _get_cloud_filament_lock():
        own_conn = False
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        limited, rem_sec = is_cloud_rate_limited()
        if limited:
            _last_filament_manager_sync.update(
                {
                    "last_sync_at": now_iso,
                    "last_ok": False,
                    "error": f"HTTP 429 backoff ({int(round(rem_sec))}s remaining)",
                }
            )
            return {
                "ok": False,
                "skipped": True,
                "rate_limited": True,
                "retry_after_sec": rem_sec,
                "reason": "rate_limited_429",
            }
        try:
            if conn is None:
                conn = await get_db()
                own_conn = True

            # Ensure required columns & tombstone table exist even on pre-migration connections
            cur_cols = await conn.execute("PRAGMA table_info(spools)")
            spool_cols = {r["name"] for r in await cur_cols.fetchall()}
            for col_name, col_def in (
                ("cloud_spool_id", "INTEGER"),
                ("spoolman_id", "INTEGER"),
                ("client_uuid", "TEXT"),
            ):
                if col_name not in spool_cols:
                    await conn.execute(f"ALTER TABLE spools ADD COLUMN {col_name} {col_def}")
            await conn.execute(
                "CREATE TABLE IF NOT EXISTS deleted_cloud_spools (cloud_spool_id INTEGER PRIMARY KEY, deleted_at TEXT DEFAULT (datetime('now')), cloud_deleted INTEGER DEFAULT 0)"
            )
            cur_dcols = await conn.execute("PRAGMA table_info(deleted_cloud_spools)")
            del_cols = {r["name"] for r in await cur_dcols.fetchall()}
            if "cloud_deleted" not in del_cols:
                await conn.execute("ALTER TABLE deleted_cloud_spools ADD COLUMN cloud_deleted INTEGER DEFAULT 0")
            await conn.commit()

            token = (
                token_override
                if token_override is not None
                else (await get_setting(conn, "bambu_cloud_token") or "")
            ).strip()
            if not token:
                return {"ok": False, "skipped": True, "reason": "no_token"}

            region = (
                region_override
                if region_override is not None
                else (await get_setting(conn, "bambu_cloud_region", "global") or "global")
            ).strip() or "global"

            cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
            active_spools = await cur_s.fetchall()

            # Load deleted tombstones + archived cloud IDs so deleted spools NEVER resurrect from Cloud!
            cur_del = await conn.execute("SELECT cloud_spool_id, COALESCE(cloud_deleted, 0) AS cloud_deleted FROM deleted_cloud_spools")
            deleted_cloud_ids: set[int] = set()
            already_cloud_deleted_ids: set[int] = set()
            for r in await cur_del.fetchall():
                if r["cloud_spool_id"]:
                    cid_d = int(r["cloud_spool_id"])
                    deleted_cloud_ids.add(cid_d)
                    if int(r["cloud_deleted"] or 0) == 1:
                        already_cloud_deleted_ids.add(cid_d)
            cur_arch = await conn.execute("SELECT id, cloud_spool_id, tray_uuid, tag_uid, client_uuid FROM spools WHERE archived = 1")
            archived_rfids: set[str] = set()
            archived_client_uuids: set[str] = set()
            archived_local_ids: set[int] = set()
            for ar in await cur_arch.fetchall():
                archived_local_ids.add(int(ar["id"]))
                if ar["cloud_spool_id"]:
                    deleted_cloud_ids.add(int(ar["cloud_spool_id"]))
                for rf in (_clean_cloud_rfid(ar["tray_uuid"]), _clean_cloud_rfid(ar["tag_uid"])):
                    if rf:
                        archived_rfids.add(rf)
                c_uuid_ar = str(ar["client_uuid"] or "").strip() if "client_uuid" in ar.keys() else ""
                if c_uuid_ar:
                    archived_client_uuids.add(c_uuid_ar)

            url = f"{_api_base(region)}/v1/design-user-service/my/filament/v2"
            async with httpx.AsyncClient(timeout=20.0) as client:
                cloud_hits = await fetch_cloud_filament_v2(token, region=region, client=client)
                hits_by_id: dict[int, dict[str, Any]] = {int(h["id"]): h for h in cloud_hits if h.get("id")}
                claimed_cloud_ids: set[int] = set()
                matched_by_local_id: dict[int, dict[str, Any]] = {}

                # Pass 1: Deterministic `cloud_spool_id` match
                for sp in active_spools:
                    sid = int(sp["id"])
                    saved_cid = int(sp["cloud_spool_id"]) if sp["cloud_spool_id"] is not None else 0
                    if saved_cid > 0 and saved_cid in hits_by_id and saved_cid not in claimed_cloud_ids:
                        cand_h = hits_by_id[saved_cid]
                        local_tray = _clean_cloud_rfid(sp["tray_uuid"])
                        cand_rfid = _extract_cloud_hit_rfid(cand_h)
                        if not (cand_rfid and local_tray and cand_rfid != local_tray):
                            matched_by_local_id[sid] = cand_h
                            claimed_cloud_ids.add(saved_cid)

                # Pass 2: Deterministic RFID (`tray_uuid` or `tag_uid` == `RFID`, ignoring empty / 0000000000000000)
                for sp in active_spools:
                    sid = int(sp["id"])
                    if sid in matched_by_local_id:
                        continue
                    local_rfids = {
                        r
                        for r in (_clean_cloud_rfid(sp["tray_uuid"]), _clean_cloud_rfid(sp["tag_uid"]))
                        if r
                    }
                    if not local_rfids:
                        continue
                    for h in cloud_hits:
                        cid = int(h.get("id") or 0)
                        if cid <= 0 or cid in claimed_cloud_ids:
                            continue
                        h_rfid = _extract_cloud_hit_rfid(h)
                        if h_rfid and h_rfid in local_rfids:
                            matched_by_local_id[sid] = h
                            claimed_cloud_ids.add(cid)
                            break

                # Pass 3: Deterministic `spoolman_id` note tag (`Spoolman #<id>`)
                for sp in active_spools:
                    sid = int(sp["id"])
                    if sid in matched_by_local_id:
                        continue
                    sm_id = sp["spoolman_id"] if "spoolman_id" in sp.keys() else None
                    if sm_id is None:
                        continue
                    sm_pat = re.compile(rf"\bSpoolman\s*#{int(sm_id)}\b", re.IGNORECASE)
                    for h in cloud_hits:
                        cid = int(h.get("id") or 0)
                        if cid <= 0 or cid in claimed_cloud_ids:
                            continue
                        if sm_pat.search(str(h.get("note") or "")):
                            matched_by_local_id[sid] = h
                            claimed_cloud_ids.add(cid)
                            break

                # Pass 4: Deterministic `client_uuid` note tag (`UUID:<uuid>`)
                for sp in active_spools:
                    sid = int(sp["id"])
                    if sid in matched_by_local_id:
                        continue
                    c_uuid = str(sp["client_uuid"] or "").strip() if "client_uuid" in sp.keys() else ""
                    if not c_uuid:
                        continue
                    for h in cloud_hits:
                        cid = int(h.get("id") or 0)
                        if cid <= 0 or cid in claimed_cloud_ids:
                            continue
                        if c_uuid in str(h.get("note") or ""):
                            matched_by_local_id[sid] = h
                            claimed_cloud_ids.add(cid)
                            break

                # Pass 5: Explicit `"SpoolPilot #<id>"` or `"BambuSpool #<id>"` note tag
                for sp in active_spools:
                    sid = int(sp["id"])
                    if sid in matched_by_local_id:
                        continue
                    note_pat = re.compile(rf"\b(?:SpoolPilot|BambuSpool)\s*#{sid}\b", re.IGNORECASE)
                    for h in cloud_hits:
                        cid = int(h.get("id") or 0)
                        if cid <= 0 or cid in claimed_cloud_ids:
                            continue
                        if note_pat.search(str(h.get("note") or "")):
                            matched_by_local_id[sid] = h
                            claimed_cloud_ids.add(cid)
                            break

                # Pass 6: Strict 1-to-1 safe unclaimed non-RFID match (prevents Handy <-> SpoolPilot duplicates!)
                # Links an unlinked (or stale-cloud-id) local non-RFID spool to a matching unclaimed non-RFID Cloud spool
                # (exact normalized material, RGB distance <= 18, compatible vendor, totalNetWeight +-50g)
                any_tag_pat = re.compile(r"\b(?:SpoolPilot|BambuSpool|Spoolman)\s*#\d+\b|UUID:[A-Za-z0-9_-]{6,}", re.IGNORECASE)
                for sp in active_spools:
                    sid = int(sp["id"])
                    if sid in matched_by_local_id:
                        continue
                    saved_cid = int(sp["cloud_spool_id"]) if sp["cloud_spool_id"] is not None else 0
                    # Only skip if saved_cid still exists in Cloud; if stale/missing in Cloud, allow relinking!
                    if saved_cid > 0 and saved_cid in hits_by_id:
                        continue
                    local_rfids = {
                        r
                        for r in (_clean_cloud_rfid(sp["tray_uuid"]), _clean_cloud_rfid(sp["tag_uid"]))
                        if r
                    }
                    if local_rfids:
                        continue
                    loc_vendor, loc_type, _, _, loc_hex = _build_cloud_filament_fields(sp)
                    loc_label_w = float(sp["label_weight"] or 1000.0)
                    best_cand: tuple[float, dict[str, Any]] | None = None
                    for h in cloud_hits:
                        cid = int(h.get("id") or 0)
                        if cid <= 0 or cid in claimed_cloud_ids or cid in deleted_cloud_ids:
                            continue
                        if _extract_cloud_hit_rfid(h):
                            continue
                        h_note_s = str(h.get("note") or "")
                        if any_tag_pat.search(h_note_s):
                            continue
                        h_type = _normalize_cloud_filament_type(h.get("filamentType") or "PLA")
                        if h_type != loc_type:
                            continue
                        if not _cloud_vendors_compatible(loc_vendor, str(h.get("filamentVendor") or "")):
                            continue
                        try:
                            h_tot_w = float(h.get("totalNetWeight") or 1000.0)
                        except (TypeError, ValueError):
                            h_tot_w = 1000.0
                        if abs(h_tot_w - loc_label_w) > 50.0:
                            continue
                        cdist = color_distance(loc_hex, str(h.get("color") or ""))
                        if cdist <= 18.0:
                            if best_cand is None or cdist < best_cand[0]:
                                best_cand = (cdist, h)
                    if best_cand is not None:
                        matched_by_local_id[sid] = best_cand[1]
                        claimed_cloud_ids.add(int(best_cand[1]["id"]))

                # Pass 6b: Link an unlinked local manual Bambu Lab spool (no RFID yet) to an unclaimed
                # Bambu Lab RFID Cloud spool of matching material/subtype/color/weight so loading an RFID
                # roll in Bambu Handy / Cloud NEVER creates a duplicate local spool!
                rfid_link_updates: list[tuple[str, str, int]] = []
                for sp in active_spools:
                    sid = int(sp["id"])
                    if sid in matched_by_local_id:
                        continue
                    saved_cid = int(sp["cloud_spool_id"]) if sp["cloud_spool_id"] is not None else 0
                    if saved_cid > 0 and saved_cid in hits_by_id:
                        continue
                    local_rfids = {
                        r
                        for r in (_clean_cloud_rfid(sp["tray_uuid"]), _clean_cloud_rfid(sp["tag_uid"]))
                        if r
                    }
                    if local_rfids:
                        continue
                    loc_vendor, loc_type, _, _, loc_hex = _build_cloud_filament_fields(sp)
                    if "bambu" not in loc_vendor.lower():
                        continue
                    loc_mat, loc_sub, _ = resolve_bambu_rfid_line(
                        str(sp["material"] or ""),
                        str(sp["subtype"] or ""),
                    )
                    loc_cname_low = str(sp["color_name"] or "").strip().lower()
                    loc_label_w = float(sp["label_weight"] or 1000.0)
                    best_rfid_cand: tuple[tuple[int, float], dict[str, Any], str] | None = None
                    for h in cloud_hits:
                        cid = int(h.get("id") or 0)
                        if cid <= 0 or cid in claimed_cloud_ids or cid in deleted_cloud_ids:
                            continue
                        h_rfid_c = _extract_cloud_hit_rfid(h)
                        if not h_rfid_c or h_rfid_c in archived_rfids:
                            continue
                        h_note_s = str(h.get("note") or "")
                        if any_tag_pat.search(h_note_s):
                            continue
                        if not _cloud_vendors_compatible(loc_vendor, str(h.get("filamentVendor") or "")):
                            continue
                        h_type = _normalize_cloud_filament_type(h.get("filamentType") or "PLA")
                        if h_type != loc_type:
                            continue
                        h_fname_c = str(h.get("filamentName") or "").strip()
                        h_mat_c, h_sub_c, _ = resolve_bambu_rfid_line(h_type, h_fname_c)
                        c_sub_norm = loc_sub.strip().lower().rstrip("+")
                        h_sub_norm = h_sub_c.strip().lower().rstrip("+")
                        if c_sub_norm and h_sub_norm and c_sub_norm != h_sub_norm:
                            continue
                        try:
                            h_tot_w = float(h.get("totalNetWeight") or 1000.0)
                        except (TypeError, ValueError):
                            h_tot_w = 1000.0
                        if abs(h_tot_w - loc_label_w) > 50.0:
                            continue
                        h_rgba_c = normalize_rgba(h.get("color") or "#FFFFFF")
                        cdist = color_distance(loc_hex, h_rgba_c)
                        h_cname_c = (
                            str(h.get("colorName") or "").strip()
                            or resolve_bambu_rfid_color_name(h_rgba_c, material=h_mat_c, subtype=h_sub_c)
                        )
                        h_cname_low = h_cname_c.strip().lower()
                        loc_canon_low = resolve_bambu_rfid_color_name(
                            loc_hex, material=loc_mat, subtype=loc_sub or h_sub_c
                        ).strip().lower()
                        name_match = bool(
                            h_cname_low
                            and not h_cname_low.startswith("#")
                            and (loc_cname_low == h_cname_low or loc_canon_low == h_cname_low)
                        )
                        if name_match or cdist <= 28.0:
                            cand_score = (0 if name_match else 1, round(cdist, 2))
                            if best_rfid_cand is None or cand_score < best_rfid_cand[0]:
                                best_rfid_cand = (cand_score, h, h_rfid_c)
                    if best_rfid_cand is not None:
                        matched_by_local_id[sid] = best_rfid_cand[1]
                        claimed_cloud_ids.add(int(best_rfid_cand[1]["id"]))
                        h_matched = best_rfid_cand[1]
                        h_col_healed = str(h_matched.get("colorName") or "").strip()
                        if not h_col_healed or h_col_healed.startswith("#"):
                            h_rgba_m = normalize_rgba(h_matched.get("color") or sp["rgba"] or "#FFFFFF")
                            h_type_m = str(h_matched.get("filamentType") or sp["material"] or "PLA").strip()
                            h_name_m = str(h_matched.get("filamentName") or "").strip()
                            h_sub_m = (
                                re.sub(rf"^{re.escape(h_type_m)}\s*", "", h_name_m, flags=re.IGNORECASE).strip()
                                if h_name_m
                                else str(sp["subtype"] or "").strip()
                            )
                            h_col_healed = resolve_bambu_rfid_color_name(h_rgba_m, material=h_type_m, subtype=h_sub_m)
                        rfid_link_updates.append((best_rfid_cand[2], best_rfid_cand[2], h_col_healed, sid))

                if rfid_link_updates:
                    for t_uuid, t_uid, healed_col, sid_u in rfid_link_updates:
                        if healed_col and not healed_col.startswith("#"):
                            await conn.execute(
                                """
                                UPDATE spools
                                SET tray_uuid = ?,
                                    tag_uid = ?,
                                    is_rfid = 1,
                                    color_name = CASE
                                        WHEN TRIM(COALESCE(color_name, '')) = '' OR TRIM(color_name) LIKE '#%'
                                        THEN ?
                                        ELSE color_name
                                    END
                                WHERE id = ?
                                """,
                                (t_uuid, t_uid, healed_col, sid_u),
                            )
                        else:
                            await conn.execute(
                                "UPDATE spools SET tray_uuid = ?, tag_uid = ?, is_rfid = 1 WHERE id = ?",
                                (t_uuid, t_uid, sid_u),
                            )
                    await conn.commit()

                # Bidirectional Import: Import NEW spools added in Bambu Handy / Bambu Studio Cloud
                # (ONLY unclaimed cloud_spool_id NOT in tombstones and NOT duplicating any active local spool!)
                active_spool_ids: set[int] = {int(sp["id"]) for sp in active_spools}
                active_rfids: set[str] = {r_u for r_u, _, _, _ in rfid_link_updates}
                active_client_uuids: set[str] = set()
                active_spoolman_ids: set[int] = set()
                for sp in active_spools:
                    for rf in (_clean_cloud_rfid(sp["tray_uuid"]), _clean_cloud_rfid(sp["tag_uid"])):
                        if rf:
                            active_rfids.add(rf)
                    cu_a = str(sp["client_uuid"] or "").strip() if "client_uuid" in sp.keys() else ""
                    if cu_a:
                        active_client_uuids.add(cu_a)
                    if "spoolman_id" in sp.keys() and sp["spoolman_id"] is not None:
                        active_spoolman_ids.add(int(sp["spoolman_id"]))

                orphaned_tag_pat = re.compile(r"\b(?:SpoolPilot|BambuSpool)\s*#(\d+)\b", re.IGNORECASE)
                spoolman_tag_pat = re.compile(r"\bSpoolman\s*#(\d+)\b", re.IGNORECASE)
                has_local_inventory = bool(active_spool_ids or archived_local_ids or deleted_cloud_ids)
                stale_cloud_to_delete: list[dict[str, Any]] = []
                imported_from_cloud = 0
                imported_rfids_this_run: set[str] = set()
                for h in cloud_hits:
                    cid = int(h.get("id") or 0)
                    if cid <= 0 or cid in claimed_cloud_ids:
                        continue
                    h_rfid = _extract_cloud_hit_rfid(h)
                    h_note_str = str(h.get("note") or "")
                    m_orphan = orphaned_tag_pat.search(h_note_str)
                    m_sm = spoolman_tag_pat.search(h_note_str)
                    is_deleted_or_archived = (
                        cid in deleted_cloud_ids
                        or (bool(h_rfid) and h_rfid in archived_rfids)
                        or (bool(archived_client_uuids) and any(cu in h_note_str for cu in archived_client_uuids))
                        or (
                            m_orphan is not None
                            and (
                                int(m_orphan.group(1)) in archived_local_ids
                                or (has_local_inventory and int(m_orphan.group(1)) not in active_spool_ids)
                            )
                        )
                    )
                    if is_deleted_or_archived:
                        # Queue for Cloud deletion / zeroing so Bambu Handy drops finished/deleted spools!
                        if cid not in already_cloud_deleted_ids:
                            stale_cloud_to_delete.append(h)
                        continue
                    # Duplicate-cloud-entry protection: if this unclaimed Cloud spool has the SAME RFID,
                    # client_uuid, spoolman_id, or SpoolPilot #<id> as an already-tracked active spool,
                    # NEVER import it as a duplicate local spool — clean up the redundant Cloud duplicate!
                    is_duplicate_of_active = (
                        (bool(h_rfid) and (h_rfid in active_rfids or h_rfid in imported_rfids_this_run))
                        or (bool(active_client_uuids) and any(cu in h_note_str for cu in active_client_uuids))
                        or (m_sm is not None and int(m_sm.group(1)) in active_spoolman_ids)
                        or (m_orphan is not None and int(m_orphan.group(1)) in matched_by_local_id)
                    )
                    if is_duplicate_of_active:
                        if cid not in already_cloud_deleted_ids:
                            stale_cloud_to_delete.append(h)
                        continue
                    # Double-check DB before INSERT so concurrent/repeat syncs are 100% idempotent.
                    dup_chk_cur = await conn.execute(
                        "SELECT id FROM spools WHERE cloud_spool_id = ? LIMIT 1",
                        (cid,),
                    )
                    if await dup_chk_cur.fetchone() is not None:
                        claimed_cloud_ids.add(cid)
                        continue
                    if h_rfid:
                        dup_rfid_cur = await conn.execute(
                            "SELECT id FROM spools WHERE (UPPER(tray_uuid) = ? OR UPPER(tag_uid) = ?) AND archived = 0 LIMIT 1",
                            (h_rfid, h_rfid),
                        )
                        if await dup_rfid_cur.fetchone() is not None:
                            claimed_cloud_ids.add(cid)
                            continue
                    h_vendor = str(h.get("filamentVendor") or "Bambu Lab").strip() or "Bambu Lab"
                    h_type = _normalize_cloud_filament_type(h.get("filamentType") or "PLA")
                    h_fname = str(h.get("filamentName") or "").strip()
                    h_sub = h_fname
                    if h_sub.upper().startswith(h_type.upper()):
                        h_sub = h_sub[len(h_type):].strip()
                    h_rgba = normalize_rgba(h.get("color") or "#FFFFFF")

                    def _safe_cloud_w(raw_v: Any, default_v: float) -> float:
                        if raw_v is None or (isinstance(raw_v, str) and not raw_v.strip()):
                            return default_v
                        try:
                            val = float(raw_v)
                            return val if math.isfinite(val) else default_v
                        except (TypeError, ValueError):
                            return default_v

                    tot_w = _safe_cloud_w(h.get("totalNetWeight"), 1000.0)
                    if tot_w < 50.0:
                        tot_w = 1000.0
                    net_w = _safe_cloud_w(h.get("netWeight"), tot_w)
                    net_w = max(0.0, min(net_w, tot_w))
                    used_w = round(max(0.0, tot_w - net_w), 2)
                    core_w = 250.0 if "bambu" in h_vendor.lower() else 195.0
                    h_note = str(h.get("note") or "").strip()
                    col_name = str(h.get("colorName") or "").strip()
                    if not col_name or col_name.startswith("#"):
                        if "bambu" in h_vendor.lower():
                            col_name = resolve_bambu_rfid_color_name(h_rgba, material=h_type, subtype=h_sub)
                        else:
                            col_name = f"#{h_rgba[:6]}"
                    await conn.execute(
                        """
                        INSERT INTO spools (
                            brand, material, subtype, color_name, rgba,
                            label_weight, core_weight, weight_used,
                            tag_uid, tray_uuid, is_rfid, cloud_spool_id, notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            h_vendor,
                            h_type,
                            h_sub,
                            col_name,
                            h_rgba,
                            round(tot_w, 1),
                            core_w,
                            used_w,
                            h_rfid or None,
                            h_rfid or None,
                            1 if h_rfid else 0,
                            cid,
                            h_note or "Imported from Bambu Cloud Filament Manager",
                        ),
                    )
                    claimed_cloud_ids.add(cid)
                    if h_rfid:
                        imported_rfids_this_run.add(h_rfid)
                        active_rfids.add(h_rfid)
                    imported_from_cloud += 1

                if imported_from_cloud > 0:
                    await conn.commit()

                # Clean up finished / archived / deleted spools in Bambu Cloud so Bambu Handy stays tidy!
                deleted_from_cloud = 0
                cleanup_warnings: list[str] = []
                cloud_deleted_confirmed: list[int] = []
                for stale_h in stale_cloud_to_delete:
                    scid = int(stale_h.get("id") or 0)
                    if scid <= 0:
                        continue
                    try:
                        s_tot = int(round(float(stale_h.get("totalNetWeight") or 1000)))
                    except (TypeError, ValueError):
                        s_tot = 1000
                    ok_del, del_mode = await delete_cloud_filament_v2(
                        token,
                        scid,
                        region=region,
                        client=client,
                        fallback_filament_name=str(stale_h.get("filamentName") or "PLA Basic"),
                        fallback_total_weight=max(50, s_tot),
                    )
                    if ok_del:
                        deleted_from_cloud += 1
                        cloud_deleted_confirmed.append(scid)
                    else:
                        cleanup_warnings.append(f"DELETE cloud #{scid}: {del_mode}")

                if cloud_deleted_confirmed:
                    for scid in cloud_deleted_confirmed:
                        await conn.execute(
                            "INSERT INTO deleted_cloud_spools (cloud_spool_id, cloud_deleted) VALUES (?, 1) "
                            "ON CONFLICT(cloud_spool_id) DO UPDATE SET cloud_deleted = 1",
                            (scid,),
                        )
                    await conn.commit()

                updated_count = 0
                unchanged_count = 0
                created_local_ids: list[int] = []
                db_id_updates: list[tuple[int, int]] = []
                errors: list[str] = []

                for sp in active_spools:
                    sid = int(sp["id"])
                    label_w = float(sp["label_weight"] or 1000.0)
                    used_w = float(sp["weight_used"] or 0.0)
                    rem_g_int = max(0, int(round(max(0.0, label_w - used_w))))
                    tot_g_int = max(rem_g_int, max(1, int(round(label_w))))
                    vendor, fil_type, exp_fname, fil_id, sp_hex = _build_cloud_filament_fields(sp)
                    orig_brand = str(sp["brand"] or "").strip()
                    col_name_sp = str(sp["color_name"] or "").strip()
                    local_rfid = _clean_cloud_rfid(sp["tray_uuid"]) or _clean_cloud_rfid(sp["tag_uid"])
                    note_parts = [f"SpoolPilot #{sid}"]
                    if orig_brand and orig_brand.lower() != vendor.lower():
                        note_parts.append(f"({orig_brand})")
                    if "spoolman_id" in sp.keys() and sp["spoolman_id"] is not None:
                        note_parts.append(f"Spoolman #{int(sp['spoolman_id'])}")
                    if "client_uuid" in sp.keys() and sp["client_uuid"]:
                        note_parts.append(f"UUID:{str(sp['client_uuid']).strip()}")
                    note_txt = " ".join(note_parts)

                    matched_h = matched_by_local_id.get(sid)
                    if matched_h is not None:
                        cid = int(matched_h["id"])
                        if sp["cloud_spool_id"] != cid:
                            db_id_updates.append((cid, sid))
                        cur_net = matched_h.get("netWeight")
                        cur_tot = matched_h.get("totalNetWeight")
                        cur_col_hex = hex6(str(matched_h.get("color") or "")).upper() if matched_h.get("color") else ""
                        is_cloud_rfid = bool(_clean_cloud_rfid(matched_h.get("RFID")))
                        exact_fname = str(matched_h.get("filamentName") or exp_fname) if is_cloud_rfid else exp_fname
                        cur_fname = str(matched_h.get("filamentName") or "")
                        metadata_changed = (
                            (not is_cloud_rfid)
                            and (
                                (cur_col_hex and cur_col_hex != sp_hex)
                                or (cur_fname and cur_fname != exact_fname)
                            )
                        )
                        if not force and cur_net == rem_g_int and cur_tot == tot_g_int and not metadata_changed:
                            unchanged_count += 1
                            continue
                        minimal_put_body = {
                            "id": cid,
                            "filamentName": str(matched_h.get("filamentName") or exp_fname),
                            "netWeight": rem_g_int,
                            "totalNetWeight": tot_g_int,
                        }
                        if is_cloud_rfid:
                            put_body: dict[str, Any] = minimal_put_body
                        else:
                            put_body = {
                                "id": cid,
                                "filamentVendor": vendor,
                                "filamentType": fil_type,
                                "filamentName": exact_fname,
                                "filamentId": fil_id,
                                "color": sp_hex,
                                "netWeight": rem_g_int,
                                "totalNetWeight": tot_g_int,
                                "note": note_txt,
                            }
                            if col_name_sp:
                                put_body["colorName"] = col_name_sp
                        r_put = await client.put(url, headers=_headers(token), json=put_body)
                        if not (200 <= r_put.status_code < 300) and (not is_cloud_rfid) and r_put.status_code in (400, 422):
                            # Automatic fallback to minimal weight-only PUT if Bambu rejects metadata edit
                            r_put = await client.put(url, headers=_headers(token), json=minimal_put_body)
                        if 200 <= r_put.status_code < 300:
                            updated_count += 1
                        else:
                            errors.append(f"PUT #{sid} (cloud {cid}): HTTP {r_put.status_code} {r_put.text[:140]}")
                    else:
                        is_sup = ("support" in exp_fname.lower()) or (fil_type == "PVA")
                        post_body: dict[str, Any] = {
                            "createType": "manual",
                            "filamentVendor": vendor,
                            "filamentType": fil_type,
                            "filamentName": exp_fname,
                            "filamentId": fil_id,
                            "color": sp_hex,
                            "colorType": 2,
                            "isSupport": is_sup,
                            "netWeight": rem_g_int,
                            "totalNetWeight": tot_g_int,
                            "note": note_txt,
                        }
                        if col_name_sp:
                            post_body["colorName"] = col_name_sp
                        if local_rfid:
                            post_body["RFID"] = local_rfid
                        r_post = await client.post(url, headers=_headers(token), json=post_body)
                        if 200 <= r_post.status_code < 300:
                            created_local_ids.append(sid)
                            try:
                                p_data = r_post.json() if r_post.content else {}
                                direct_id = int(p_data.get("id") or (p_data.get("data") or {}).get("id") or 0) if isinstance(p_data, dict) else 0
                                if direct_id > 0:
                                    db_id_updates.append((direct_id, sid))
                            except Exception as exc:
                                logger.debug("Could not parse POST spool response JSON for #%s: %s", sid, exc)
                        else:
                            errors.append(f"POST #{sid}: HTTP {r_post.status_code} {r_post.text[:140]}")

                # Follow-up GET after POST to resolve & persist `cloud_spool_id` for all newly created spools!
                # Matches deterministically by RFID -> client_uuid -> Spoolman tag -> SpoolPilot tag -> safe attribute fallback
                # so stripped/truncated Cloud notes NEVER leave `cloud_spool_id` NULL and cause duplicates on next sync.
                if created_local_ids:
                    refreshed_hits = await fetch_cloud_filament_v2(token, region=region, client=client)
                    cloud_hits = refreshed_hits
                    active_by_sid = {int(sp_r["id"]): sp_r for sp_r in active_spools}
                    already_mapped_sids = {sid_u for _cid_u, sid_u in db_id_updates}
                    claimed_after_post: set[int] = set(claimed_cloud_ids) | {cid_u for cid_u, _sid_u in db_id_updates}
                    for sid in created_local_ids:
                        if sid in already_mapped_sids:
                            continue
                        sp_r = active_by_sid.get(sid)
                        found_cid: int | None = None
                        # 1) RFID match
                        if sp_r is not None:
                            loc_rfs = {r for r in (_clean_cloud_rfid(sp_r["tray_uuid"]), _clean_cloud_rfid(sp_r["tag_uid"])) if r}
                            if loc_rfs:
                                for h in refreshed_hits:
                                    cid = int(h.get("id") or 0)
                                    if cid > 0 and cid not in claimed_after_post and _extract_cloud_hit_rfid(h) in loc_rfs:
                                        found_cid = cid
                                        break
                        # 2) client_uuid / Spoolman / SpoolPilot note match
                        if found_cid is None:
                            c_uuid_s = (
                                str(sp_r["client_uuid"] or "").strip()
                                if (sp_r is not None and "client_uuid" in sp_r.keys())
                                else ""
                            )
                            note_pat = re.compile(rf"\b(?:SpoolPilot|BambuSpool)\s*#{sid}\b", re.IGNORECASE)
                            for h in refreshed_hits:
                                cid = int(h.get("id") or 0)
                                if cid <= 0 or cid in claimed_after_post:
                                    continue
                                hn = str(h.get("note") or "")
                                if (c_uuid_s and c_uuid_s in hn) or note_pat.search(hn):
                                    found_cid = cid
                                    break
                        # 3) Unclaimed exact material/vendor/color/weight fallback (when Cloud omits note)
                        if found_cid is None and sp_r is not None:
                            lv, lt, _, _, lhex = _build_cloud_filament_fields(sp_r)
                            lw = float(sp_r["label_weight"] or 1000.0)
                            best_post: tuple[float, int] | None = None
                            for h in refreshed_hits:
                                cid = int(h.get("id") or 0)
                                if cid <= 0 or cid in claimed_after_post:
                                    continue
                                if _normalize_cloud_filament_type(h.get("filamentType") or "PLA") != lt:
                                    continue
                                if not _cloud_vendors_compatible(lv, str(h.get("filamentVendor") or "")):
                                    continue
                                try:
                                    htw = float(h.get("totalNetWeight") or 1000.0)
                                except (TypeError, ValueError):
                                    htw = 1000.0
                                if abs(htw - lw) > 50.0:
                                    continue
                                cd = color_distance(lhex, str(h.get("color") or ""))
                                if cd <= 18.0 and (best_post is None or cd < best_post[0]):
                                    best_post = (cd, cid)
                            if best_post is not None:
                                found_cid = best_post[1]
                        if found_cid is not None:
                            db_id_updates.append((found_cid, sid))
                            claimed_after_post.add(found_cid)
                            already_mapped_sids.add(sid)

            if db_id_updates:
                for cid, sid in db_id_updates:
                    await conn.execute("UPDATE spools SET cloud_spool_id = ? WHERE id = ?", (cid, sid))
                await conn.commit()

            if errors:
                logger.warning("Cloud Filament Manager v2 partial/sync errors: %s", "; ".join(errors[:5]))
            ok = len(errors) == 0
            _last_filament_manager_sync.update(
                {
                    "last_sync_at": now_iso,
                    "last_ok": ok,
                    "updated_count": updated_count,
                    "created_count": len(created_local_ids),
                    "imported_count": imported_from_cloud,
                    "deleted_count": deleted_from_cloud,
                    "unchanged_count": unchanged_count,
                    "total_cloud_spools": len(cloud_hits),
                    "error": "; ".join(errors) if errors else None,
                }
            )
            return {
                "ok": ok,
                "synced_at": now_iso,
                "updated": updated_count,
                "created": len(created_local_ids),
                "imported": imported_from_cloud,
                "deleted": deleted_from_cloud,
                "unchanged": unchanged_count,
                "synced_total": updated_count + len(created_local_ids) + unchanged_count + imported_from_cloud,
                "total_cloud_spools": len(cloud_hits),
                "errors": errors,
                "error": "; ".join(errors) if errors else None,
                "cleanup_warnings": cleanup_warnings,
            }
        except Exception as exc:
            logger.warning("Cloud Filament Manager v2 sync failed: %s", exc)
            _last_filament_manager_sync.update(
                {"last_sync_at": now_iso, "last_ok": False, "error": str(exc)}
            )
            return {"ok": False, "error": str(exc)}
        finally:
            if own_conn and conn is not None:
                await conn.close()


async def fetch_cloud_breakdown_for_print(
    conn: aiosqlite.Connection,
    print_row: aiosqlite.Row,
) -> dict[str, Any]:
    """Re-fetch a saved print's exact per-slot AMS breakdown from Bambu Cloud using fixed map_cloud_ams_detail()."""
    settings = await get_all_settings(conn)
    token = (settings.get("bambu_cloud_token") or "").strip()
    if not token:
        return {"ok": False, "error": "Bambu Cloud is not connected."}
    region = (settings.get("bambu_cloud_region") or "global").strip() or "global"
    default_cost_kg = max(0.0, _cloud_float_pref(settings, "default_cost_per_kg", 60.0))

    target_tid = str(print_row["cloud_task_id"] or print_row["subtask_id"] or "").strip()
    if not target_tid:
        return {"ok": False, "error": "This print has no Bambu Cloud task ID."}

    task_printer = None
    task_printer_id = print_row["printer_id"]
    if task_printer_id is not None:
        cur_p = await conn.execute("SELECT * FROM printers WHERE id = ?", (int(task_printer_id),))
        task_printer = await cur_p.fetchone()
    task_ams_type = (
        task_printer["ams_type"]
        if (task_printer and "ams_type" in task_printer.keys() and task_printer["ams_type"])
        else "ams_lite"
    )

    task_serial = (
        str(task_printer["serial_number"] or "").strip()
        if (task_printer and "serial_number" in task_printer.keys() and task_printer["serial_number"])
        else None
    )
    matched_task: dict[str, Any] | None = None
    try:
        for page in range(12):  # up to 600 tasks (12 x 50), matching full history import window
            data = await fetch_cloud_tasks(
                token,
                region,
                limit=50,
                offset=page * 50,
                device_id=task_serial or None,
            )
            hits = list(data.get("hits") or [])
            if not hits:
                break
            for h in hits:
                if str(h.get("id") or "") == target_tid:
                    matched_task = h
                    break
            if matched_task is not None or len(hits) < 50:
                break
    except Exception as exc:
        return {"ok": False, "error": f"Bambu Cloud request failed: {exc}"}

    if matched_task is None:
        return {"ok": False, "error": f"Cloud task #{target_tid} not found in recent Bambu Cloud history."}

    raw_ams_details = matched_task.get("amsDetailMapping")
    ams_details = [d for d in raw_ams_details if isinstance(d, dict)] if isinstance(raw_ams_details, list) else []
    detail_sum = 0.0
    for d in ams_details:
        try:
            dw = float(d.get("weight") or 0.0)
            if math.isfinite(dw) and dw > 0:
                detail_sum += dw
        except (ValueError, TypeError, OverflowError):
            pass
    if not ams_details or detail_sum <= 0:
        return {"ok": False, "error": "Bambu Cloud task has no per-slot amsDetailMapping weights."}

    aggregated: dict[tuple[int, int], dict[str, Any]] = {}
    for item in ams_details:
        try:
            raw_w = float(item.get("weight") or 0.0)
        except (ValueError, TypeError, OverflowError):
            continue
        if not math.isfinite(raw_w) or raw_w <= 0:
            continue
        ams_id, slot_id = map_cloud_ams_detail(item)
        ftype = str(item.get("targetFilamentType") or item.get("filamentType") or "").strip()
        fcol = normalize_rgba(item.get("targetColor") or item.get("sourceColor"))
        key = (ams_id, slot_id)
        if key not in aggregated:
            aggregated[key] = {
                "ams_id": ams_id,
                "slot_id": slot_id,
                "raw_grams": 0.0,
                "filament_type": ftype,
                "rgba": fcol,
            }
        aggregated[key]["raw_grams"] += raw_w

    p_status = str(print_row["status"] or "").strip().lower()
    try:
        cloud_status_code = int(matched_task.get("status") or 0)
    except (ValueError, TypeError):
        cloud_status_code = 0
    is_incomplete = p_status in ("cancelled", "failed", "aborted") or cloud_status_code == 3
    recorded_g = float(print_row["filament_grams"] or 0.0)
    scale_ratio = 1.0
    if is_incomplete and detail_sum > 0 and 0.0 < recorded_g < detail_sum:
        scale_ratio = recorded_g / detail_sum

    breakdown: list[dict[str, Any]] = []
    total_g = 0.0
    for (ams_id, slot_id), info in aggregated.items():
        planned_slot_g = round(info["raw_grams"], 2)
        grams = round(info["raw_grams"] * scale_ratio, 2)
        ftype = info["filament_type"]
        fcol = info["rgba"]
        spool = await resolve_spool_for_slot(conn, task_printer_id, ams_id, slot_id, None, None)
        if spool is None and ams_id == EXTERNAL_AMS_ID_2:
            spool = await resolve_spool_for_slot(conn, task_printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, None, None)
        if (
            spool is None
            and ams_id in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2)
            and task_printer is not None
            and "mounted_spool_id" in task_printer.keys()
            and task_printer["mounted_spool_id"]
        ):
            cur_ms = await conn.execute(
                "SELECT * FROM spools WHERE id = ? AND archived = 0",
                (int(task_printer["mounted_spool_id"]),),
            )
            spool = await cur_ms.fetchone()
        if spool is None:
            spool = await resolve_spool_for_slot(conn, task_printer_id, ams_id, slot_id, ftype, fcol)
        cost_kg = float(spool["cost_per_kg"]) if (spool is not None and spool["cost_per_kg"] is not None) else default_cost_kg
        slot_cost = round((grams / 1000.0) * cost_kg, 2)
        total_g = round(total_g + grams, 2)
        breakdown.append(
            {
                "ams_id": ams_id,
                "slot_id": slot_id,
                "slot_label": format_slot_label(ams_id, slot_id, task_ams_type),
                "grams": grams,
                "planned_grams": planned_slot_g,
                "filament_type": ftype or (spool["material"] if spool else "PLA"),
                "color": hex6(fcol),
                "spool_id": int(spool["id"]) if spool else None,
                "spool_name": format_spool_display_name(spool)
                if spool
                else f"{ftype or 'PLA'} ({hex6(fcol)})",
                "filament_label": format_spool_filament_label(spool) if spool else "",
                "cost_pln": slot_cost,
            }
        )

    return {
        "ok": True,
        "cloud_task_id": target_tid,
        "total_grams": total_g,
        "planned_total_grams": round(detail_sum, 2),
        "is_incomplete": is_incomplete,
        "is_planned_estimate": bool(is_incomplete and scale_ratio >= 0.999),
        "breakdown": breakdown,
    }
