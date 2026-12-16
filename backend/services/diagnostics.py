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
    if len(clean) <= 8:
        return "***" if clean else ""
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


async def run_connection_diagnostic(
    hub_state: dict[str, Any], app_version: str, language: str | None = None,
) -> dict[str, Any]:
    """Report transport reachability separately from a confirmed printer reading."""
    from .lan_pro import parse_host_and_mqtt_port

    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur = await conn.execute(
            "SELECT name, model, serial_number, ip_address, port, access_code "
            "FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1"
        )
        printer = dict(await cur.fetchone() or {})
    finally:
        await conn.close()

    pl = str(language or settings.get("language") or "en").lower().startswith("pl")

    def tr(en: str, polish: str) -> str:
        return polish if pl else en

    steps: list[dict[str, Any]] = []

    def step(key: str, label: str, status: str, detail: str, latency: int | None = None):
        steps.append({"id": key, "label": label, "status": status, "detail": detail, "latency_ms": latency})

    serial = str(printer.get("serial_number") or "").strip()
    host, port = parse_host_and_mqtt_port(printer.get("ip_address") or "", int(printer.get("port") or 0))
    has_lan = bool(host and str(printer.get("access_code") or "").strip())
    token = str(settings.get("bambu_cloud_token") or "").strip()
    cloud_region = str(settings.get("bambu_cloud_region") or "global").strip().lower()
    expires = _decode_jwt_exp(token) if token else None
    expired = bool(hub_state.get("cloud_session_expired") or (expires is not None and expires <= time.time()))
    mode = str(hub_state.get("connection_mode") or ("cloud" if token else "lan"))
    online = bool(hub_state.get("printer_online", hub_state.get("online")) and not hub_state.get("awaiting_report"))
    cloud_optional = online and mode == "lan"
    recommendation = ""
    if not serial:
        recommendation = tr("Add your printer in Settings or sign in to Bambu Cloud.",
                            "Dodaj drukarkę w ustawieniach lub zaloguj się do Bambu Cloud.")
    step("printer_config", tr("Active printer", "Aktywna drukarka"), "ok" if serial else "fail",
         f"{printer.get('name') or printer.get('model')} · {_mask_serial(serial)}" if serial else
         tr("No active serial number.", "Brak numeru seryjnego aktywnej drukarki."))

    auth = tr("Bambu Cloud session", "Sesja Bambu Cloud")
    if not token:
        step("cloud_auth", auth, "skip" if has_lan else "warn",
             tr("Optional with direct LAN.", "Opcjonalna przy połączeniu LAN.") if has_lan else
             tr("Signed out.", "Brak zalogowanego konta."))
        if not has_lan and not recommendation:
            recommendation = tr("Enter the printer IP and LAN access code or sign in to Bambu Cloud.",
                                "Podaj adres IP drukarki i kod dostępu LAN lub zaloguj się do Bambu Cloud.")
    elif expired:
        step("cloud_auth", auth, "warn" if cloud_optional else "fail",
             tr("Session expired. Sign in again.", "Sesja wygasła. Zaloguj się ponownie."))
    else:
        step("cloud_auth", auth, "ok", tr("Signed in", "Zalogowano") + f" · {cloud_region}")

    # Independent probes share a deadline. An optional file channel must not
    # mask a working MQTT connection. Do not send credentials to probe ports.
    async def probe(target: str, number: int):
        if not target:
            return False, None, ""
        ok, ms, _ = await _probe_tcp(target, number, use_tls=True, timeout_s=2.5)
        return ok, ms, f"TLS {number} · " + (tr("reachable", "dostępny") if ok else tr("no response", "brak odpowiedzi"))

    broker = "cn.mqtt.bambulab.com" if cloud_region in ("cn", "china") else "us.mqtt.bambulab.com"
    cloud, mqtt, ftp = await asyncio.gather(probe(broker if token else "", 8883), probe(host, port), probe(host, 990))
    if token:
        step("cloud_mqtt", "Bambu Cloud MQTT", "ok" if cloud[0] else "warn" if cloud_optional else "fail",
             cloud[2], cloud[1])
    else:
        step("cloud_mqtt", "Bambu Cloud MQTT", "skip", tr("No saved session.", "Brak zapisanej sesji."))
    if host:
        step("lan_mqtt", "LAN · MQTT", "ok" if mqtt[0] and has_lan else "warn",
             mqtt[2] + ("" if has_lan else tr(" · missing access code", " · brak kodu dostępu")), mqtt[1])
        step("lan_ftps", tr("LAN · file transfer", "LAN · przesyłanie plików"), "ok" if ftp[0] else "warn",
             ftp[2] + ("" if ftp[0] else tr(" · optional for live readings", " · opcjonalny do odczytu stanu")), ftp[1])
    else:
        step("lan_mqtt", "LAN · MQTT", "skip", tr("No LAN address.", "Brak adresu LAN."))

    if online:
        detail = tr("Printer reported its state.", "Drukarka przesłała stan.")
    elif hub_state.get("broker_connected") or hub_state.get("awaiting_report"):
        detail = tr("MQTT connected. Waiting for the first reading.", "Połączono z MQTT. Czekam na pierwszy odczyt.")
    else:
        detail = tr("No live reading. Check printer power and network.", "Brak odczytu. Sprawdź zasilanie i sieć drukarki.")
    step("hub_live", tr("Live printer data", "Bieżące dane drukarki"), "ok" if online else "warn", detail)
    failed = any(s["status"] == "fail" for s in steps)
    warnings = any(s["status"] == "warn" for s in steps)
    if online:
        summary = (tr("Printer online. Check the highlighted services.", "Drukarka online. Sprawdź wyróżnione usługi.")
                   if warnings or failed else tr("Receiving printer data.", "Dane drukarki są dostępne."))
    else:
        summary = tr("No confirmed printer reading.", "Brak potwierdzonego odczytu z drukarki.")
    return {"ok": not failed and not warnings, "summary": summary, "recommendation": recommendation,
            "mode": mode, "version": app_version, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "steps": steps}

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
