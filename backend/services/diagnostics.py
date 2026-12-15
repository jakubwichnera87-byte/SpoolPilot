"""Step-by-step Connection Diagnostic, System Info, and Sanitized Support Package (.zip).

Inspired by Bambuddy's Connection Diagnostic, System Info & Support Package bundle.
Designed with zero wildcard imports and zero extra dependencies so it runs smoothly
on both Windows desktop and 1 GB RAM Raspberry Pi 3B headless servers.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import platform
import ssl
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..db import get_all_settings, get_db, get_db_path
from ..debug_logger import get_recent_logs

_SERVER_START_MONO = time.monotonic()

_SECRET_KEY_SUBSTRINGS = (
    "token",
    "password",
    "secret",
    "api_key",
    "access_code",
    "cookie",
    "webhook",
    "authorization",
    "private_key",
    "refresh",
)


def _mask_serial(sn: str) -> str:
    clean = str(sn or "").strip()
    if len(clean) <= 6:
        return clean
    return f"{clean[:4]}***{clean[-4:]}"


def redact_settings_dict(settings: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in sorted((settings or {}).items()):
        kl = str(k).lower()
        if any(sub in kl for sub in _SECRET_KEY_SUBSTRINGS):
            out[k] = "[REDACTED]" if str(v or "").strip() else ""
        else:
            out[k] = v
    return out


def _decode_jwt_exp(token: str) -> int | None:
    try:
        parts = str(token or "").strip().split(".")
        if len(parts) < 2:
            return None
        payload_b64 = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8"))
        exp = decoded.get("exp")
        return int(exp) if exp is not None else None
    except Exception:
        return None


def _read_linux_memory_mb() -> dict[str, float] | None:
    meminfo = Path("/proc/meminfo")
    if not meminfo.is_file():
        return None
    try:
        vals: dict[str, int] = {}
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ":" not in line:
                continue
            k, rest = line.split(":", 1)
            toks = rest.strip().split()
            if toks and toks[0].isdigit():
                vals[k.strip()] = int(toks[0])
        total_kb = vals.get("MemTotal", 0)
        avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
        if total_kb <= 0:
            return None
        used_kb = max(0, total_kb - avail_kb)
        return {
            "total_mb": round(total_kb / 1024.0, 1),
            "available_mb": round(avail_kb / 1024.0, 1),
            "used_mb": round(used_kb / 1024.0, 1),
            "used_pct": round((used_kb / total_kb) * 100.0, 1),
        }
    except Exception:
        return None


def _detect_pi_model() -> str | None:
    model_path = Path("/proc/device-tree/model")
    if model_path.is_file():
        try:
            txt = model_path.read_text(encoding="utf-8", errors="ignore").replace("\x00", "").strip()
            if txt:
                return txt
        except Exception:
            return None
    return None


async def collect_system_info(app_version: str) -> dict[str, Any]:
    db_path = get_db_path()
    db_size_mb = round(db_path.stat().st_size / (1024 * 1024), 2) if db_path.is_file() else 0.0
    table_counts: dict[str, int] = {}
    quick_check = "unknown"

    conn = await get_db()
    try:
        cur_qc = await conn.execute("PRAGMA quick_check")
        row_qc = await cur_qc.fetchone()
        if row_qc:
            quick_check = str(row_qc[0])
        for tbl in ("printers", "spools", "prints", "maintenance_items", "drying_logs", "shopping_items"):
            try:
                cur_c = await conn.execute(f"SELECT COUNT(*) FROM {tbl}")
                rc = await cur_c.fetchone()
                table_counts[tbl] = int(rc[0]) if rc else 0
            except Exception:
                table_counts[tbl] = -1
    finally:
        await conn.close()

    pi_model = _detect_pi_model()
    return {
        "app": "SpoolPilot",
        "version": app_version,
        "python": sys.version.split()[0],
        "os": platform.system(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "raspberry_pi_model": pi_model,
        "headless": os.environ.get("SPOOLPILOT_HEADLESS", "").strip().lower() in ("1", "true", "yes"),
        "uptime_seconds": int(max(0, time.monotonic() - _SERVER_START_MONO)),
        "memory": _read_linux_memory_mb(),
        "database": {
            "path": str(db_path),
            "size_mb": db_size_mb,
            "quick_check": quick_check,
            "counts": table_counts,
        },
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


async def _probe_tcp(host: str, port: int, use_tls: bool = False, timeout_s: float = 2.5) -> tuple[bool, int, str]:
    t0 = time.monotonic()
    ssl_ctx = None
    if use_tls:
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=ssl_ctx),
            timeout=timeout_s,
        )
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), timeout=0.5)
        except Exception:
            pass
        _ = reader
        ms = int(round((time.monotonic() - t0) * 1000))
        return True, ms, f"Connected to {host}:{port}" + (" (TLS)" if use_tls else "")
    except Exception as exc:
        ms = int(round((time.monotonic() - t0) * 1000))
        return False, ms, f"{host}:{port} unreachable ({type(exc).__name__}: {exc})"


async def run_connection_diagnostic(hub_state: dict[str, Any], app_version: str) -> dict[str, Any]:
    """Run non-blocking step-by-step checks across printer config, Bambu Cloud, MQTT, LAN, and Hub."""
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur = await conn.execute(
            "SELECT id, name, model, serial_number, ip_address, access_code, ams_type, is_active "
            "FROM printers ORDER BY is_active DESC, id ASC LIMIT 1"
        )
        pr_row = await cur.fetchone()
        printer = dict(pr_row) if pr_row else None
    finally:
        await conn.close()

    steps: list[dict[str, Any]] = []
    recommendation = ""

    # Step 1: Active Printer Configuration
    if printer and str(printer.get("serial_number") or "").strip():
        sn = str(printer["serial_number"]).strip()
        steps.append(
            {
                "id": "printer_config",
                "label": "Active Bambu Lab Printer",
                "status": "ok",
                "detail": f"{printer.get('name') or printer.get('model')} ({printer.get('model')}, SN: {_mask_serial(sn)})",
                "latency_ms": None,
            }
        )
    else:
        steps.append(
            {
                "id": "printer_config",
                "label": "Active Bambu Lab Printer",
                "status": "fail",
                "detail": "No active printer configured with a serial number.",
                "latency_ms": None,
            }
        )
        recommendation = "Add your Bambu Lab printer in Settings → Add Printer or sign in to Bambu Cloud."

    # Step 2: Bambu Cloud Auth & Token Expiry
    cloud_token = str(settings.get("bambu_cloud_token") or "").strip()
    cloud_uid = str(settings.get("bambu_cloud_uid") or "").strip()
    cloud_email = str(settings.get("bambu_cloud_email") or "").strip()
    cloud_region = str(settings.get("bambu_cloud_region") or "global").strip().lower()
    cloud_expired = bool(hub_state.get("cloud_session_expired"))

    if cloud_token:
        exp_ts = _decode_jwt_exp(cloud_token)
        now_ts = int(time.time())
        if cloud_expired or (exp_ts is not None and exp_ts <= now_ts):
            steps.append(
                {
                    "id": "cloud_auth",
                    "label": "Bambu Cloud Session",
                    "status": "fail",
                    "detail": f"Token expired for {cloud_email or cloud_uid or 'account'} (region={cloud_region}). Sign in again.",
                    "latency_ms": None,
                }
            )
            if not recommendation:
                recommendation = "Your Bambu Cloud session expired. Sign in again in Settings → Bambu Cloud."
        else:
            days_left = int((exp_ts - now_ts) / 86400) if exp_ts else None
            exp_note = f", expires in ~{days_left}d" if days_left is not None else ""
            steps.append(
                {
                    "id": "cloud_auth",
                    "label": "Bambu Cloud Session",
                    "status": "ok",
                    "detail": f"Authenticated as {cloud_email or cloud_uid or 'Bambu user'} (region={cloud_region}{exp_note})",
                    "latency_ms": None,
                }
            )
    else:
        has_lan = bool(printer and str(printer.get("ip_address") or "").strip() and str(printer.get("access_code") or "").strip())
        steps.append(
            {
                "id": "cloud_auth",
                "label": "Bambu Cloud Session",
                "status": "skip" if has_lan else "warn",
                "detail": "Not signed in to Bambu Cloud." if not has_lan else "Skipped (using Direct LAN credentials).",
                "latency_ms": None,
            }
        )
        if not has_lan and not recommendation:
            recommendation = "Sign in to Bambu Cloud (works without LAN Only) or enter LAN IP + Access Code."

    # Step 3: Bambu Cloud MQTT Broker Reachability (TLS 8883)
    mqtt_host = "cn.mqtt.bambulab.com" if cloud_region in ("cn", "china") else "us.mqtt.bambulab.com"
    if cloud_token:
        ok_cmqtt, ms_cmqtt, msg_cmqtt = await _probe_tcp(mqtt_host, 8883, use_tls=True, timeout_s=2.5)
        steps.append(
            {
                "id": "cloud_mqtt",
                "label": "Bambu Cloud MQTT Broker (TLS 8883)",
                "status": "ok" if ok_cmqtt else "fail",
                "detail": msg_cmqtt,
                "latency_ms": ms_cmqtt,
            }
        )
        if not ok_cmqtt and not recommendation:
            recommendation = f"Cannot reach {mqtt_host}:8883. Check internet access or firewall outbound port 8883."
    else:
        steps.append(
            {
                "id": "cloud_mqtt",
                "label": "Bambu Cloud MQTT Broker (TLS 8883)",
                "status": "skip",
                "detail": "Skipped (no Bambu Cloud token saved).",
                "latency_ms": None,
            }
        )

    # Step 4: Optional Local LAN MQTT (8883) & FTPS (990)
    lan_ip = str((printer or {}).get("ip_address") or "").strip()
    if lan_ip:
        ok_lan, ms_lan, msg_lan = await _probe_tcp(lan_ip, 8883, use_tls=True, timeout_s=2.0)
        ok_ftp, ms_ftp, msg_ftp = await _probe_tcp(lan_ip, 990, use_tls=True, timeout_s=2.0)
        steps.append(
            {
                "id": "lan_mqtt",
                "label": "Local Printer LAN MQTT (8883) & FTPS (990)",
                "status": "ok" if ok_lan else "warn",
                "detail": f"MQTT: {msg_lan} | FTPS: {msg_ftp}",
                "latency_ms": ms_lan if ok_lan else ms_ftp,
            }
        )
    else:
        steps.append(
            {
                "id": "lan_mqtt",
                "label": "Local Printer LAN MQTT (8883) & FTPS (990)",
                "status": "skip",
                "detail": "Skipped — Cloud mode active (no LAN IP configured, LAN Only not required).",
                "latency_ms": None,
            }
        )

    # Step 5: Live Printer Hub Telemetry State
    is_online = bool(
        hub_state.get("printer_online")
        or hub_state.get("online")
        or hub_state.get("connected")
        or hub_state.get("cloud_mqtt_connected")
        or hub_state.get("lan_connected")
    )
    gstate = str(hub_state.get("gcode_state") or "IDLE")
    conn_mode = str(hub_state.get("connection_mode") or ("cloud" if cloud_token else "lan"))
    steps.append(
        {
            "id": "hub_live",
            "label": "SpoolPilot Live Telemetry Hub",
            "status": "ok" if is_online else "warn",
            "detail": (
                f"Online ({conn_mode}), printer state: {gstate}"
                if is_online
                else f"Waiting for printer telemetry (mode={conn_mode}, state={gstate}). Ensure printer is powered on."
            ),
            "latency_ms": None,
        }
    )

    has_fail = any(s["status"] == "fail" for s in steps)
    has_warn = any(s["status"] == "warn" for s in steps)
    summary = (
        "Connection issue detected — fix the failed step below."
        if has_fail
        else "All connection layers healthy."
        if not has_warn
        else "Server ready, waiting on printer telemetry or optional credentials."
    )
    return {
        "ok": not has_fail and not has_warn,
        "summary": summary,
        "recommendation": recommendation,
        "mode": conn_mode,
        "version": app_version,
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "steps": steps,
    }


async def build_support_package_zip(hub_state: dict[str, Any], app_version: str) -> bytes:
    """Create a sanitized in-memory .zip support package (zero secrets leaked)."""
    sys_info = await collect_system_info(app_version)
    diag = await run_connection_diagnostic(hub_state, app_version)

    conn = await get_db()
    try:
        raw_settings = await get_all_settings(conn)
        cur_p = await conn.execute(
            "SELECT id, name, model, serial_number, ip_address, ams_type, ams_count, is_active, total_print_hours "
            "FROM printers ORDER BY id ASC"
        )
        printers_redacted = []
        for r in await cur_p.fetchall():
            d = dict(r)
            d["serial_number"] = _mask_serial(str(d.get("serial_number") or ""))
            printers_redacted.append(d)
    finally:
        await conn.close()

    settings_clean = redact_settings_dict(raw_settings)
    recent_logs = get_recent_logs(limit=400)
    logs_txt = "\n".join(
        f"{e.get('ts', '')} [{e.get('level', 'INFO')}] {e.get('logger', '')}: {e.get('message', '')}"
        for e in recent_logs
    ) or "No debug log entries recorded yet."

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("system_info.json", json.dumps(sys_info, indent=2, ensure_ascii=False))
        zf.writestr("connection_diagnostic.json", json.dumps(diag, indent=2, ensure_ascii=False))
        zf.writestr("settings_redacted.json", json.dumps(settings_clean, indent=2, ensure_ascii=False))
        zf.writestr("printers_redacted.json", json.dumps(printers_redacted, indent=2, ensure_ascii=False))
        zf.writestr("debug_logs.txt", logs_txt)
    return buf.getvalue()
