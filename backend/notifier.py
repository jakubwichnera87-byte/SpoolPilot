"""Notification dispatcher (Windows 10/11 Toast, WebSocket/Browser, ntfy.sh, Discord)
and Filament Drying Tracker / Reminder evaluator.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import httpx

from .db import get_all_settings, get_db, set_setting

logger = logging.getLogger(__name__)

# Material drying recommendations (Temp °C, Duration Hours, Hygroscopic flag, 3-tier decay)
DRYING_PRESETS: dict[str, dict[str, Any]] = {
    "PPA-CF": {"temp_c": 100, "hours": 12.0, "hygroscopic": True, "tier": "high"},
    "PPS-CF": {"temp_c": 100, "hours": 12.0, "hygroscopic": True, "tier": "high"},
    "PET-CF": {"temp_c": 80, "hours": 10.0, "hygroscopic": True, "tier": "high"},
    "NYLON": {"temp_c": 80, "hours": 12.0, "hygroscopic": True, "tier": "high"},
    "PAHT": {"temp_c": 80, "hours": 12.0, "hygroscopic": True, "tier": "high"},
    "PA-CF": {"temp_c": 80, "hours": 12.0, "hygroscopic": True, "tier": "high"},
    "PA": {"temp_c": 80, "hours": 12.0, "hygroscopic": True, "tier": "high"},
    "TPU": {"temp_c": 70, "hours": 8.0, "hygroscopic": True, "tier": "high"},
    "TPE": {"temp_c": 65, "hours": 8.0, "hygroscopic": True, "tier": "high"},
    "PVA": {"temp_c": 75, "hours": 10.0, "hygroscopic": True, "tier": "high"},
    "BVOH": {"temp_c": 70, "hours": 8.0, "hygroscopic": True, "tier": "high"},
    "PETG": {"temp_c": 65, "hours": 8.0, "hygroscopic": True, "tier": "medium"},
    "PET-G": {"temp_c": 65, "hours": 8.0, "hygroscopic": True, "tier": "medium"},
    "PCTG": {"temp_c": 65, "hours": 8.0, "hygroscopic": True, "tier": "medium"},
    "ABS": {"temp_c": 75, "hours": 8.0, "hygroscopic": True, "tier": "medium"},
    "ASA": {"temp_c": 75, "hours": 8.0, "hygroscopic": True, "tier": "medium"},
    "PC": {"temp_c": 80, "hours": 10.0, "hygroscopic": True, "tier": "medium"},
    "PLA": {"temp_c": 50, "hours": 6.0, "hygroscopic": False, "tier": "low"},
}

_DRYING_PATTERNS: list[tuple[str, re.Pattern[str], dict[str, Any]]] = [
    (
        prefix,
        re.compile(
            r"(?:^|[^A-Z0-9])PA(?:\d+)?(?:[^A-Z0-9]|$)"
            if prefix == "PA"
            else (
                r"(?:^|[^A-Z0-9])TPU(?:\d{2}[AD])?(?:[^A-Z0-9]|$)"
                if prefix == "TPU"
                else (r"(?:^|[^A-Z0-9])" + re.escape(prefix) + r"(?:[^A-Z0-9]|$)")
            )
        ),
        info,
    )
    for prefix, info in sorted(DRYING_PRESETS.items(), key=lambda kv: -len(kv[0]))
]

_aumid_registered = False
_BACKGROUND_TASKS: set[asyncio.Task[Any]] = set()


def _parse_dt(ts: str | None) -> datetime | None:
    if not ts:
        return None
    s = ts.strip()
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
        for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return None


def _format_remaining_hm(remaining_sec: int) -> str:
    sec = max(0, int(remaining_sec))
    hrs = sec // 3600
    mins = (sec % 3600) // 60
    if hrs > 0:
        return f"{hrs}h {mins:02d}m"
    if mins > 0:
        return f"{mins}m"
    return "<1m"


def _safe_pos_days(val: Any, default: int) -> int:
    if val is None or val == "":
        return default
    try:
        fv = float(val)
        if math.isfinite(fv) and fv >= 1.0:
            return int(fv)
    except (ValueError, TypeError):
        pass
    return default


def get_material_drying_preset(material: str | None, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    mat_full = (material or "PLA").strip().upper() or "PLA"
    matched_prefix = ""
    for prefix, pat, info in _DRYING_PATTERNS:
        if pat.search(mat_full):
            preset = dict(info)
            matched_prefix = prefix
            break
    else:
        preset = {"temp_c": 55, "hours": 6.0, "hygroscopic": False, "tier": "low"}

    s = settings or {}
    tier = preset.get("tier") or ("high" if preset.get("hygroscopic") else "low")
    raw_petg_tpu = s.get("dry_days_petg_tpu")
    if tier == "high":
        raw_high = s.get("dry_days_pa_tpu")
        if raw_high not in (None, ""):
            preset["default_days"] = _safe_pos_days(raw_high, 3)
        elif matched_prefix == "TPU" and raw_petg_tpu not in (None, ""):
            preset["default_days"] = _safe_pos_days(raw_petg_tpu, 3)
        else:
            preset["default_days"] = 3
    elif tier == "medium":
        raw_med = s.get("dry_days_petg_abs")
        if raw_med not in (None, ""):
            preset["default_days"] = _safe_pos_days(raw_med, 7)
        elif matched_prefix in ("PETG", "PET-G") and raw_petg_tpu not in (None, ""):
            preset["default_days"] = _safe_pos_days(raw_petg_tpu, 7)
        else:
            preset["default_days"] = 7
    else:
        preset["default_days"] = _safe_pos_days(s.get("dry_days_pla"), 30)
    return preset


def evaluate_spool_drying(
    spool_row: Any,
    settings: dict[str, Any] | None = None,
    is_mounted_in_ams: bool = False,
) -> dict[str, Any]:
    """Compute drying status, 4-state moisture_state, active dryer countdown, and reminder state for a spool."""
    row_keys = set(spool_row.keys())
    material = spool_row["material"] if "material" in row_keys else "PLA"
    preset = get_material_drying_preset(material, settings)

    custom_interval = spool_row["dry_interval_days"] if "dry_interval_days" in row_keys else None
    parsed_custom_interval: int | None = None
    if custom_interval is not None and str(custom_interval).strip() != "":
        try:
            fv_ci = float(custom_interval)
            if math.isfinite(fv_ci):
                parsed_custom_interval = int(fv_ci)
        except (ValueError, TypeError, OverflowError):
            parsed_custom_interval = None
    interval_days = parsed_custom_interval if parsed_custom_interval is not None else int(preset["default_days"])

    last_dried_at = spool_row["last_dried_at"] if "last_dried_at" in row_keys else None
    last_dried_temp = spool_row["last_dried_temp"] if "last_dried_temp" in row_keys else None
    last_dried_hours = spool_row["last_dried_hours"] if "last_dried_hours" in row_keys else None
    snoozed_until = spool_row["drying_snoozed_until"] if "drying_snoozed_until" in row_keys else None
    created_at = spool_row["created_at"] if "created_at" in row_keys else None
    drying_started_at = spool_row["drying_started_at"] if "drying_started_at" in row_keys else None
    drying_until = spool_row["drying_until"] if "drying_until" in row_keys else None
    drying_target_temp = spool_row["drying_target_temp"] if "drying_target_temp" in row_keys else None

    now = datetime.now(timezone.utc)
    dt_dried = _parse_dt(last_dried_at)
    dt_snooze = _parse_dt(snoozed_until)
    dt_created = _parse_dt(created_at)
    dt_started = _parse_dt(drying_started_at)
    dt_until = _parse_dt(drying_until)

    def _safe_opt_int(val: Any) -> int | None:
        if val is None or val == "":
            return None
        try:
            fv = float(val)
            return int(fv) if math.isfinite(fv) else None
        except (ValueError, TypeError, OverflowError):
            return None

    def _safe_opt_float(val: Any) -> float | None:
        if val is None or val == "":
            return None
        try:
            fv = float(val)
            return round(fv, 1) if math.isfinite(fv) else None
        except (ValueError, TypeError, OverflowError):
            return None

    is_drying = False
    drying_remaining_sec = 0
    eff_last_dried_at = last_dried_at
    eff_last_dried_temp = _safe_opt_int(last_dried_temp)
    eff_last_dried_hours = _safe_opt_float(last_dried_hours)

    if dt_until is not None:
        if dt_until > now:
            is_drying = True
            drying_remaining_sec = int(max(0, (dt_until - now).total_seconds()))
        else:
            # Expired drying timer auto-completes on read
            if dt_dried is None or dt_until > dt_dried:
                dt_dried = dt_until
                eff_last_dried_at = dt_until.strftime("%Y-%m-%d %H:%M:%S")
                if drying_target_temp is not None:
                    eff_last_dried_temp = _safe_opt_int(drying_target_temp)
                if dt_started is not None and dt_until > dt_started:
                    eff_last_dried_hours = round(max(0.1, min(72.0, (dt_until - dt_started).total_seconds() / 3600.0)), 1)
            drying_started_at = None
            drying_until = None
            drying_target_temp = None

    days_since_dried: float | None = None
    if dt_dried is not None:
        days_since_dried = round(max(0.0, (now - dt_dried).total_seconds() / 86400.0), 1)

    is_snoozed = bool(dt_snooze and dt_snooze > now)
    is_pl = str((settings or {}).get("language") or "en").strip().lower() == "pl"

    needs_drying = False
    status = "ok"
    moisture_state = "dry"
    label_pl = "OK"

    parsed_drying_temp = _safe_opt_int(drying_target_temp)
    if is_drying:
        status = "drying"
        moisture_state = "drying"
        needs_drying = False
        rem_txt = _format_remaining_hm(drying_remaining_sec)
        temp_sfx = f" · {parsed_drying_temp}°C" if parsed_drying_temp is not None else ""
        label_pl = f"Suszenie ({rem_txt}{temp_sfx})" if is_pl else f"Drying ({rem_txt}{temp_sfx})"
    elif interval_days <= 0:
        status = "disabled"
        moisture_state = "dry"
        label_pl = "Przypomnienia wyłączone" if is_pl else "Reminders disabled"
    elif dt_dried is not None and days_since_dried is not None:
        days_int = int(days_since_dried)
        if is_pl:
            when_txt = "dzisiaj" if days_since_dried < 0.8 else (
                "wczoraj" if days_since_dried < 1.8 else f"{days_int} dni temu"
            )
        else:
            when_txt = "today" if days_since_dried < 0.8 else (
                "yesterday" if days_since_dried < 1.8 else f"{days_int}d ago"
            )
        if days_since_dried >= interval_days:
            if is_snoozed:
                status = "snoozed"
                moisture_state = "dry"
                label_pl = f"Wyciszono (suszony {when_txt})" if is_pl else f"Snoozed (dried {when_txt})"
            else:
                needs_drying = True
                status = "due"
                moisture_state = "wet"
                label_pl = f"Wysusz filament! ({when_txt})" if is_pl else f"Dry filament! ({when_txt})"
        elif days_since_dried >= interval_days * 0.75:
            rem_days = max(1, round(interval_days - days_since_dried))
            status = "soon"
            moisture_state = "soon"
            label_pl = f"Wkrótce wysusz (za ~{rem_days} dni)" if is_pl else f"Dry soon (~{rem_days}d)"
        else:
            status = "ok"
            moisture_state = "dry"
            label_pl = f"Wysuszony ({when_txt})" if is_pl else f"Dried ({when_txt})"
    else:
        # Never dried in log yet
        age_days = (now - dt_created).total_seconds() / 86400.0 if dt_created else 0.0
        if preset["hygroscopic"]:
            if is_snoozed:
                status = "snoozed"
                moisture_state = "dry"
                label_pl = "Wyciszono przypomnienie" if is_pl else "Reminder snoozed"
            else:
                needs_drying = True
                status = "due"
                moisture_state = "wet"
                if is_pl:
                    label_pl = (
                        f"Wysusz {material}! (otwarty AMS Lite)"
                        if is_mounted_in_ams
                        else f"Wysusz {material} przed drukiem"
                    )
                else:
                    label_pl = (
                        f"Dry {material}! (open mount)"
                        if is_mounted_in_ams
                        else f"Dry {material} before printing"
                    )
        elif age_days >= interval_days:
            if is_snoozed:
                status = "snoozed"
                moisture_state = "dry"
                label_pl = "Wyciszono przypomnienie" if is_pl else "Reminder snoozed"
            else:
                needs_drying = True
                status = "due"
                moisture_state = "wet"
                label_pl = (
                    f"Wysusz! (ponad {interval_days} dni od otwarcia)"
                    if is_pl
                    else f"Dry filament! (> {interval_days}d since opened)"
                )
        else:
            status = "never_ok"
            moisture_state = "dry"
            label_pl = "Brak zapisu suszenia" if is_pl else "No drying record"

    return {
        "last_dried_at": eff_last_dried_at,
        "last_dried_temp": eff_last_dried_temp,
        "last_dried_hours": eff_last_dried_hours,
        "days_since_dried": days_since_dried,
        "interval_days": interval_days,
        "custom_interval_days": parsed_custom_interval,
        "hygroscopic": preset["hygroscopic"],
        "hygroscopic_tier": preset.get("tier", "low"),
        "recommended_temp_c": preset["temp_c"],
        "recommended_hours": preset["hours"],
        "needs_drying": needs_drying,
        "is_due": bool(needs_drying),
        "status": status,
        "moisture_state": moisture_state,
        "is_drying": is_drying,
        "drying_started_at": drying_started_at,
        "drying_until": drying_until,
        "drying_target_temp": parsed_drying_temp,
        "drying_remaining_sec": drying_remaining_sec,
        "label": label_pl,
        "label_pl": label_pl,
    }



def _send_windows_toast_sync(title: str, body: str, play_sound: bool = True) -> bool:
    """Display a native Windows 10/11 desktop notification via WinRT Toast API."""
    global _aumid_registered
    if sys.platform != "win32":
        return False

    # Escape XML special chars safely in Python before passing via env vars
    def _xml_esc(s: str) -> str:
        return (
            s.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&apos;")
        )

    audio_xml = '<audio silent="true"/>' if not play_sound else '<audio src="ms-winsoundevent:Notification.Default"/>'
    toast_xml = (
        f"<toast><visual><binding template=\"ToastGeneric\">"
        f"<text>{_xml_esc(title)}</text>"
        f"<text>{_xml_esc(body)}</text>"
        f"</binding></visual>{audio_xml}</toast>"
    )

    ps_script = r"""
$ErrorActionPreference = 'Stop'
$regPath = 'HKCU:\Software\Classes\AppUserModelId\SpoolPilot.Desktop'
if (-not (Test-Path $regPath)) {
    New-Item -Path $regPath -Force | Out-Null
    New-ItemProperty -Path $regPath -Name 'DisplayName' -Value 'SpoolPilot — 3D Command Center' -PropertyType String -Force | Out-Null
}
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($env:BAMBUSPOOL_TOAST_XML)
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('SpoolPilot.Desktop').Show($toast)
"""
    env = dict(**__import__("os").environ)
    env["BAMBUSPOOL_TOAST_XML"] = toast_xml
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_script],
            env=env,
            capture_output=True,
            text=True,
            timeout=8.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
        _aumid_registered = res.returncode == 0
        if res.returncode != 0:
            logger.debug("Windows Toast exit %d: %s", res.returncode, res.stderr.strip())
        return res.returncode == 0
    except Exception as exc:
        logger.debug("Windows Toast exception: %s", exc)
        return False


def _is_safe_external_push_url(url: str, *, discord_only: bool = False) -> bool:
    """Block loopback, link-local, cloud-metadata, and non-HTTP(S) targets to prevent SSRF."""
    import ipaddress
    import socket
    from urllib.parse import urlparse

    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False
    try:
        _ = parsed.port
    except ValueError:
        return False
    if discord_only:
        if scheme != "https":
            return False
        if not (host == "discord.com" or host.endswith(".discord.com") or host == "discordapp.com" or host.endswith(".discordapp.com")):
            return False
        return True
    if scheme not in ("http", "https"):
        return False
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "metadata.google.internal") or host.endswith(".localhost"):
        return False
    def _is_blocked_ip(ip_obj: Any) -> bool:
        return bool(
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_unspecified
            or ip_obj.is_multicast
            or ip_obj.is_reserved
        )

    try:
        ip = ipaddress.ip_address(host)
        if _is_blocked_ip(ip):
            return False
        return True
    except ValueError:
        pass
    # Catch shorthand IPv4 literals (e.g. 127.1, 0, 2130706433)
    try:
        sh_ip = ipaddress.IPv4Address(socket.inet_aton(host))
        if _is_blocked_ip(sh_ip):
            return False
        return True
    except OSError:
        pass
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if scheme == "https" else 80), type=socket.SOCK_STREAM)
        for info in infos:
            ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
            if _is_blocked_ip(ip):
                return False
    except Exception:
        return False
    return True


async def _send_external_pushes(
    title: str,
    body: str,
    severity: str,
    ntfy_topic: str,
    discord_webhook: str,
) -> None:
    async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
        if ntfy_topic.strip():
            topic = ntfy_topic.strip().strip("/")
            url = topic if topic.lower().startswith(("http://", "https://")) else f"https://ntfy.sh/{topic}"
            if await asyncio.to_thread(_is_safe_external_push_url, url, discord_only=False):
                prio = "4" if severity in ("warning", "error") else "3"
                try:
                    await client.post(
                        url,
                        content=f"{title}\n{body}".encode("utf-8"),
                        headers={
                            "Title": "SpoolPilot",
                            "Priority": prio,
                            "Tags": "printer,package",
                        },
                    )
                except Exception as exc:
                    logger.debug("ntfy push failed: %s", exc)
            else:
                logger.warning("Blocked unsafe ntfy URL: %s", url)

        if discord_webhook.strip().lower().startswith(("http://", "https://")):
            if _is_safe_external_push_url(discord_webhook.strip(), discord_only=True):
                color = 0x00AE42 if severity == "success" else (0xEF4444 if severity == "error" else (0xF59E0B if severity == "warning" else 0x38BDF8))
                try:
                    await client.post(
                        discord_webhook.strip(),
                        json={
                            "username": "SpoolPilot",
                            "embeds": [{"title": title, "description": body, "color": color}],
                        },
                    )
                except Exception as exc:
                    logger.debug("Discord webhook failed: %s", exc)
            else:
                logger.warning("Blocked unsafe Discord webhook URL")


def _is_hhmm_in_window(now_minutes: int, start_hhmm: str, end_hhmm: str) -> bool:
    try:
        sh, sm = (int(x) for x in start_hhmm.strip().split(":", 1))
        eh, em = (int(x) for x in end_hhmm.strip().split(":", 1))
        if not (0 <= sh <= 23 and 0 <= sm <= 59 and 0 <= eh <= 23 and 0 <= em <= 59):
            return False
        start_m = sh * 60 + sm
        end_m = eh * 60 + em
    except Exception:
        return False
    if start_m == end_m:
        return False
    if start_m < end_m:
        return start_m <= now_minutes < end_m
    return now_minutes >= start_m or now_minutes < end_m


def is_quiet_hours_active(settings: dict[str, Any] | None, now_dt: datetime | None = None) -> bool:
    s = settings or {}
    if (s.get("quiet_hours_enabled") or "false").lower() != "true":
        return False
    dt = now_dt or datetime.now()
    now_m = dt.hour * 60 + dt.minute
    return _is_hhmm_in_window(now_m, str(s.get("quiet_hours_start") or "22:00"), str(s.get("quiet_hours_end") or "07:00"))


def _eu_warsaw_offset(utc_naive: datetime) -> timedelta:
    def _last_sun(yr: int, mo: int) -> datetime:
        d = datetime(yr, mo, 31, 1, 0)
        return d - timedelta(days=(d.weekday() + 1) % 7)

    start = _last_sun(utc_naive.year, 3)
    end = _last_sun(utc_naive.year, 10)
    return timedelta(hours=2) if start <= utc_naive < end else timedelta(hours=1)


def get_effective_energy_rate(settings: dict[str, Any] | None, now_dt: datetime | None = None) -> float:
    s = settings or {}
    try:
        raw_day = s.get("energy_cost_per_kwh")
        day_val = float(raw_day if raw_day not in (None, "") else 1.15)
        day_rate = max(0.0, day_val) if math.isfinite(day_val) else 1.15
    except (ValueError, TypeError):
        day_rate = 1.15
    night_raw = s.get("energy_night_rate_kwh")
    if night_raw is None or str(night_raw).strip() == "":
        return day_rate
    night_enabled = (s.get("energy_night_tariff_enabled") or "false").lower() == "true"
    if not night_enabled:
        return day_rate
    try:
        night_val = float(night_raw)
        if not math.isfinite(night_val):
            return day_rate
        night_rate = max(0.0, night_val)
    except (ValueError, TypeError):
        return day_rate
    dt = now_dt or datetime.now()
    # G12w weekend cheap rate (Sat=5, Sun=6)
    weekend_enabled = (
        (s.get("energy_g12_weekend_enabled") or s.get("energy_weekend_cheap_enabled") or "false").strip().lower()
        == "true"
    )
    if weekend_enabled and dt.weekday() >= 5:
        return night_rate
    now_m = dt.hour * 60 + dt.minute
    start_s = str(s.get("energy_night_start") or "22:00")
    end_s = str(s.get("energy_night_end") or "06:00")
    if _is_hhmm_in_window(now_m, start_s, end_s):
        return night_rate
    # G12 midday cheap window (typically 13:00-15:00)
    midday_enabled = (
        (s.get("energy_g12_midday_enabled") or s.get("energy_midday_cheap_enabled") or "false").strip().lower()
        == "true"
    )
    if midday_enabled:
        mid_start = str(s.get("energy_g12_midday_start") or s.get("energy_midday_start") or "13:00")
        mid_end = str(s.get("energy_g12_midday_end") or s.get("energy_midday_end") or "15:00")
        if _is_hhmm_in_window(now_m, mid_start, mid_end):
            return night_rate
    return day_rate


def get_average_energy_rate(settings: dict[str, Any] | None, duration_sec: float, end_dt: datetime | None = None) -> float:
    """Average electricity rate over a print that ran for `duration_sec` and ended at `end_dt` (local time).

    Uses timezone-aware / local-epoch elapsed seconds so spring-forward & fall-back DST boundaries are weighted
    accurately across real elapsed minutes."""
    end_local = end_dt or datetime.now()
    try:
        dur = float(duration_sec or 0.0)
    except (TypeError, ValueError):
        dur = 0.0
    if not math.isfinite(dur):
        dur = 0.0
    total_min = int(max(0.0, dur) // 60)
    if total_min <= 0:
        return get_effective_energy_rate(settings, end_local)
    total_min = min(total_min, 14 * 24 * 60)
    step = 5 if total_min > 600 else 1

    if end_local.tzinfo is not None:
        tz = end_local.tzinfo
        end_utc = end_local.astimezone(timezone.utc)

        def _sample_dt(mins_ago: int) -> datetime:
            return (end_utc - timedelta(minutes=mins_ago)).astimezone(tz)
    else:
        mar_off = datetime(2026, 3, 29, 12, 0).astimezone().utcoffset()
        jan_off = datetime(2026, 1, 15, 12, 0).astimezone().utcoffset()
        if mar_off == jan_off == timedelta(0):
            # Host OS has no local DST (e.g. UTC container); apply Central European (Europe/Warsaw) DST rules
            naive_end = end_local
            guess_utc = naive_end - timedelta(hours=2)
            end_utc_naive = naive_end - timedelta(hours=2) if _eu_warsaw_offset(guess_utc) == timedelta(hours=2) else naive_end - timedelta(hours=1)

            def _sample_dt(mins_ago: int) -> datetime:
                u = end_utc_naive - timedelta(minutes=mins_ago)
                return u + _eu_warsaw_offset(u)
        else:
            end_ts = end_local.timestamp()

            def _sample_dt(mins_ago: int) -> datetime:
                return datetime.fromtimestamp(end_ts - mins_ago * 60)

    samples = 0
    acc = 0.0
    for m in range(0, total_min, step):
        acc += get_effective_energy_rate(settings, _sample_dt(total_min - m))
        samples += 1
    return round(acc / samples, 4) if samples else get_effective_energy_rate(settings, end_local)


async def emit_notification(
    category: str,
    title: str,
    body: str,
    severity: str = "info",
    meta: dict[str, Any] | None = None,
    broadcast_ws_cb: Callable[[dict[str, Any]], Any] | None = None,
    force_deliver: bool = False,
) -> dict[str, Any]:
    """Persist notification to SQLite and dispatch to Windows Toast, WebSocket/Browser, and Phone Push."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur = await conn.execute(
            """
            INSERT INTO notifications (category, severity, title, body, is_read, meta_json, created_at)
            VALUES (?, ?, ?, ?, 0, ?, ?)
            """,
            (category, severity, title, body, json.dumps(meta or {}, ensure_ascii=False), now_iso),
        )
        notif_id = int(cur.lastrowid)
        # Keep history bounded to latest 300 entries
        await conn.execute(
            "DELETE FROM notifications WHERE id NOT IN (SELECT id FROM notifications ORDER BY id DESC LIMIT 300)"
        )
        await conn.commit()
    finally:
        await conn.close()

    quiet_muted = is_quiet_hours_active(settings) and not force_deliver and severity != "error"

    notif_obj = {
        "id": notif_id,
        "category": category,
        "severity": severity,
        "title": title,
        "body": body,
        "is_read": False,
        "created_at": now_iso,
        "play_sound": ((settings.get("notify_sound") or "true").lower() == "true") and not quiet_muted,
        "browser_push": ((settings.get("notify_browser") or "true").lower() == "true") and not quiet_muted,
    }

    # 1. Broadcast immediately to any open WebSocket browser/phone tabs
    if broadcast_ws_cb is not None:
        try:
            res = broadcast_ws_cb({"type": "notification", "notification": notif_obj})
            if asyncio.iscoroutine(res):
                await res
        except Exception:
            pass

    # 2. Native Windows 10/11 Toast notification (suppressed during quiet hours unless error/forced, never if disabled)
    win_enabled = (settings.get("notify_windows_toast") or "true").lower() == "true"
    if win_enabled and (not quiet_muted or force_deliver):
        play_snd = ((settings.get("notify_sound") or "true").lower() == "true") and not quiet_muted
        asyncio.get_running_loop().run_in_executor(None, _send_windows_toast_sync, title, body, play_snd)

    # 3. Optional ntfy.sh / Discord phone push
    ntfy_topic = settings.get("ntfy_topic") or ""
    discord_url = settings.get("discord_webhook_url") or ""
    if (ntfy_topic.strip() or discord_url.strip()) and (not quiet_muted or force_deliver):
        t = asyncio.create_task(_send_external_pushes(title, body, severity, ntfy_topic, discord_url))
        _BACKGROUND_TASKS.add(t)
        t.add_done_callback(_BACKGROUND_TASKS.discard)

    logger.info("Notification [%s/%s]: %s — %s", category, severity, title, body)
    return notif_obj


async def check_daily_drying_reminders(
    broadcast_ws_cb: Callable[[dict[str, Any]], Any] | None = None,
) -> int:
    """Emit at most one polite daily reminder if any active (especially AMS-mounted) spools need drying."""
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        if (settings.get("notify_drying_reminder") or "true").lower() != "true":
            return 0
        if is_quiet_hours_active(settings):
            return 0

        today_str = datetime.now().strftime("%Y-%m-%d")  # once per LOCAL calendar day
        if settings.get("last_drying_reminder_date") == today_str:
            return 0

        cur_sa = await conn.execute("SELECT DISTINCT spool_id FROM slot_assignments")
        mounted_ids = {int(r["spool_id"]) for r in await cur_sa.fetchall()}

        cur_sp = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        due_names: list[str] = []
        is_pl = str(settings.get("language") or "en").strip().lower() == "pl"
        for sp in await cur_sp.fetchall():
            in_ams = int(sp["id"]) in mounted_ids
            ev = evaluate_spool_drying(sp, settings, is_mounted_in_ams=in_ams)
            if ev["needs_drying"]:
                slot_note = (" [w AMS]" if is_pl else " [mounted]") if in_ams else ""
                due_names.append(f"{sp['material']} {sp['color_name']}{slot_note}")

        if not due_names:
            return 0

        await set_setting(conn, "last_drying_reminder_date", today_str)
        await conn.commit()
    finally:
        await conn.close()

    preview = ", ".join(due_names[:3]) + (f" (+{len(due_names) - 3})" if len(due_names) > 3 else "")
    await emit_notification(
        category="drying",
        severity="warning",
        title=(
            f"💧 Przypomnienie o suszeniu ({len(due_names)})"
            if is_pl
            else f"💧 Filament Drying Reminder ({len(due_names)})"
        ),
        body=(
            f"Warto wysuszyć filament: {preview}. Otwórz Magazyn szpul, aby sprawdzić parametry."
            if is_pl
            else f"Recommended to dry: {preview}. Open Spool Inventory for temperature & time."
        ),
        broadcast_ws_cb=broadcast_ws_cb,
    )
    return len(due_names)


async def check_daily_maintenance_reminders(
    broadcast_ws_cb: Callable[[dict[str, Any]], Any] | None = None,
) -> int:
    """Emit at most one daily reminder if any enabled printer maintenance tasks are due or within lead-time."""
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        if (settings.get("notify_maintenance_due") or "true").lower() != "true":
            return 0
        if is_quiet_hours_active(settings):
            return 0

        today_str = datetime.now().strftime("%Y-%m-%d")
        if settings.get("last_maintenance_reminder_date") == today_str:
            return 0

        try:
            warn_h = max(0.0, float(settings.get("maintenance_warn_before_hours") or 5.0))
        except (TypeError, ValueError):
            warn_h = 5.0

        cur_pr = await conn.execute(
            "SELECT id, name, runtime_seconds, print_hours_offset FROM printers ORDER BY id ASC"
        )
        printers = await cur_pr.fetchall()
        if not printers:
            return 0
        is_pl = str(settings.get("language") or "en").strip().lower() == "pl"
        multi_printer = len(printers) > 1
        due_list: list[str] = []
        for pr in printers:
            pid = int(pr["id"])
            pname = str(pr["name"] or f"Printer #{pid}")
            total_h = (float(pr["runtime_seconds"] or 0.0) / 3600.0) + float(pr["print_hours_offset"] or 0.0)
            cur_m = await conn.execute(
                "SELECT name, interval_hours, last_performed_hours FROM maintenance_items WHERE printer_id = ? AND enabled = 1",
                (pid,),
            )
            for row in await cur_m.fetchall():
                interval_h = max(1.0, float(row["interval_hours"] or 50.0))
                since_h = max(0.0, total_h - float(row["last_performed_hours"] or 0.0))
                rem_h = interval_h - since_h
                label = f"[{pname}] {row['name']}" if multi_printer else str(row["name"])
                if rem_h <= 0:
                    due_list.append(f"{label} ({'po terminie' if is_pl else 'overdue'})")
                elif warn_h > 0 and rem_h <= warn_h:
                    due_list.append(f"{label} ({rem_h:.1f}h)")

        if not due_list:
            return 0

        await set_setting(conn, "last_maintenance_reminder_date", today_str)
        await conn.commit()
    finally:
        await conn.close()

    preview = ", ".join(due_list[:3]) + (f" (+{len(due_list) - 3})" if len(due_list) > 3 else "")
    await emit_notification(
        category="maintenance",
        severity="warning",
        title=(
            f"🔧 Przypomnienie serwisowe ({len(due_list)})"
            if is_pl
            else f"🔧 Printer Maintenance Due ({len(due_list)})"
        ),
        body=(
            f"Wymagany lub zbliżający się serwis: {preview}."
            if is_pl
            else f"Maintenance due or coming up soon: {preview}."
        ),
        broadcast_ws_cb=broadcast_ws_cb,
    )
    return len(due_list)
