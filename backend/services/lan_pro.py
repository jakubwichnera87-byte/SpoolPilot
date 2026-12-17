"""Bambu Lab LAN-Only & Developer Mode detection, SSDP discovery, and validated MQTT Pro commands.

Zero `import *`. Provides:
1. UDP SSDP discovery (`urn:bambulab-com:device:3dprinter:1` on ports 2021/1990) parsing `DevConnect.bambu.com: lan`.
2. Direct LAN TLS MQTT (`:8883`, user `bblp` + `access_code`) handshake & telemetry probe.
3. 3-tier live LAN capability evaluator (`cloud_only` | `lan_configured_offline` | `lan_locked` | `lan_unlocked`).
4. Pure, validated Bambu LAN MQTT builders:
   - Virtual RFID spool push (`ams_filament_setting` + `extrusion_cali_set`)
   - Direct LAN print dispatch (`project_file` with 0-based `ams_mapping` hang guard)
   - Safe live G-code macros, Nozzle/Bed temperatures, 3-channel Fan sliders (P1/P2/P3), and cold-extrusion-guarded XYZ/E Jog.
"""

from __future__ import annotations

import asyncio
import json
import logging
import posixpath
import re
import secrets
import socket
import ssl
import time
from typing import Any

import paho.mqtt.client as mqtt

logger = logging.getLogger(__name__)

SSDP_MULTICAST_ADDR = "239.255.255.250"
SSDP_PORTS: tuple[int, ...] = (1990, 2021)

BAMBU_SSDP_MODEL_MAP: dict[str, str] = {
    "N1": "A1 Mini",
    "C11": "P1P",
    "C12": "P1S",
    "C13": "X1E",
    "N2S": "A1",
    "3DPRINTER-X1-CARBON": "X1 Carbon",
    "3DPRINTER-X1": "X1",
    "BL-P001": "X1 Carbon",
    "BL-P002": "X1",
    "O1D": "H2D",
    "O1S": "H2S",
}

MATERIAL_DEFAULT_TEMPS_AND_IDX: dict[str, tuple[str, int, int]] = {
    "PLA": ("GFL99", 190, 240),
    "PETG": ("GFG99", 220, 260),
    "ABS": ("GFB99", 240, 280),
    "ASA": ("GFB98", 240, 280),
    "TPU": ("GFU99", 200, 240),
    "PA": ("GFN99", 260, 300),
    "PA-CF": ("GFN98", 260, 300),
    "PA6-CF": ("GFN05", 260, 300),
    "PC": ("GFC99", 260, 290),
    "PVA": ("GFS99", 190, 220),
    "PLA-CF": ("GFL98", 200, 240),
    "PETG-CF": ("GFG98", 230, 270),
}

# Dangerous G-code commands never permitted via web/mobile macro console
_BLOCKED_GCODE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bM997\b", re.IGNORECASE),  # Firmware update / bootloader jump
    re.compile(r"\bM502\b", re.IGNORECASE),  # Factory EEPROM reset
    re.compile(r"\bM500\b", re.IGNORECASE),  # EEPROM overwrite
    re.compile(r"\bM112\b", re.IGNORECASE),  # Hard MCU shutdown (use normal Stop command instead)
    re.compile(r"\bM28\b|\bM29\b|\bM30\b", re.IGNORECASE),  # Raw SD write/delete via G-code
)

# Motion / homing commands blocked while a print job is actively RUNNING
_MOTION_WHILE_PRINTING_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bG28\b", re.IGNORECASE),
    re.compile(r"\bG29\b", re.IGNORECASE),
    re.compile(r"\bG0\b|\bG1\b", re.IGNORECASE),
    re.compile(r"\bG91\b", re.IGNORECASE),
    re.compile(r"\bM18\b|\bM84\b", re.IGNORECASE),
)

LAN_UNLOCKED_FEATURES: list[str] = [
    "virtual_rfid",
    "pa_k_sync",
    "ams_rfid_toggle",
    "ams_filament_control",
    "auto_refill_spoof",
    "ftps_3mf_archiver",
    "sdcard_browser",
    "direct_lan_print",
    "skip_objects",
    "live_temp_fan_jog",
    "gcode_macros",
    "hms_error_clear",
]

LAN_LOCKED_READONLY_FEATURES: list[str] = [
    "ftps_3mf_archiver",
    "sdcard_browser",
    "local_subsecond_telemetry",
]


def parse_host_and_mqtt_port(ip_address: str, explicit_port: int = 0, default_port: int = 8883) -> tuple[str, int]:
    """Extract `(host, mqtt_port)` from `ip_address` (supporting `127.0.0.1:18883` for local simulator)."""
    raw = str(ip_address or "").strip()
    if not raw:
        return "", int(explicit_port or default_port)
    if "://" in raw:
        raw = raw.split("://", 1)[1]
    raw = raw.split("/", 1)[0].strip()
    host = raw
    parsed_port = 0
    if raw.startswith("[") and "]" in raw:
        rb = raw.index("]")
        host = raw[1:rb]
        tail = raw[rb + 1 :]
        if tail.startswith(":") and tail[1:].isdigit():
            parsed_port = int(tail[1:])
    elif raw.count(":") == 1:
        h_part, p_part = raw.split(":", 1)
        if p_part.isdigit():
            host = h_part
            parsed_port = int(p_part)
    if parsed_port > 0:
        eff = parsed_port
    elif int(explicit_port or 0) > 0:
        eff = int(explicit_port)
    else:
        eff = int(default_port)
    return host.strip(), eff


def parse_bambu_ssdp_packet(raw_text: str, sender_ip: str = "") -> dict[str, Any] | None:
    """Parse a Bambu Lab SSDP NOTIFY or M-SEARCH response packet into a structured printer dict."""
    if not raw_text or "bambu" not in raw_text.lower():
        return None
    headers: dict[str, str] = {}
    for line in raw_text.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        headers[k.strip().lower()] = v.strip()

    usn = headers.get("usn", "")
    # USN may look like `0309CA471800745` or `uuid:...::urn:...`
    serial = usn.split("::")[0].replace("uuid:", "").strip()
    loc = headers.get("location", "").strip()
    ip = loc.replace("http://", "").replace("https://", "").split(":")[0].split("/")[0].strip() or sender_ip
    if not ip:
        return None

    raw_model = headers.get("devmodel.bambu.com", "").strip()
    model_upper = raw_model.upper()
    friendly_model = BAMBU_SSDP_MODEL_MAP.get(model_upper, raw_model or "A1 Mini")
    dev_connect = headers.get("devconnect.bambu.com", "").strip().lower()
    dev_bind = headers.get("devbind.bambu.com", "").strip().lower()

    return {
        "ip_address": ip,
        "serial_number": serial,
        "name": headers.get("devname.bambu.com") or f"Bambu Lab {friendly_model}",
        "model": friendly_model,
        "raw_model_code": raw_model,
        "connect_mode": dev_connect or "unknown",
        "lan_only": dev_connect == "lan",
        "bind_state": dev_bind or "unknown",
        "firmware_version": headers.get("devversion.bambu.com", ""),
        "secure_link": headers.get("devseclink.bambu.com", ""),
    }


def _discover_ssdp_sync(timeout_s: float = 1.8) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    msearch = (
        f"M-SEARCH * HTTP/1.1\r\n"
        f"HOST: {SSDP_MULTICAST_ADDR}:1990\r\n"
        f'MAN: "ssdp:discover"\r\n'
        f"MX: 1\r\n"
        f"ST: urn:bambulab-com:device:3dprinter:1\r\n"
        f"\r\n"
    ).encode("ascii")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.settimeout(0.25)
        try:
            sock.bind(("", 0))
        except OSError:
            pass
        for port in SSDP_PORTS:
            try:
                sock.sendto(msearch, (SSDP_MULTICAST_ADDR, port))
            except OSError:
                pass

        deadline = time.monotonic() + max(0.3, float(timeout_s))
        while time.monotonic() < deadline:
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            parsed = parse_bambu_ssdp_packet(data.decode("utf-8", errors="ignore"), sender_ip=addr[0])
            if parsed:
                key = parsed["serial_number"] or parsed["ip_address"]
                found[key] = parsed
    finally:
        sock.close()

    return list(found.values())


async def discover_bambu_lan_printers(timeout_s: float = 1.8) -> list[dict[str, Any]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _discover_ssdp_sync, timeout_s)


def _probe_lan_mqtt_sync(
    host: str,
    port: int,
    access_code: str,
    serial_number: str = "",
    timeout_s: float = 3.5,
) -> dict[str, Any]:
    """Perform a fast, non-destructive Direct LAN TLS MQTT handshake (`bblp` + `access_code`)."""
    t0 = time.monotonic()
    result: dict[str, Any] = {
        "ok": False,
        "host": host,
        "port": port,
        "auth_ok": False,
        "telemetry_received": False,
        "gcode_state": "",
        "firmware_version": "",
        "error": "",
    }
    from ..printer_hub import has_printer_reading
    import threading

    ev = threading.Event()
    got_report = threading.Event()

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"sp_probe_{secrets.token_hex(3)}",
        protocol=mqtt.MQTTv311,
    )
    client.username_pw_set("bblp", str(access_code or "").strip())
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    client.tls_set_context(ctx)

    def on_connect(cl: mqtt.Client, _ud: Any, _fl: Any, rc: Any, _pr: Any = None) -> None:
        rc_val = getattr(rc, "value", rc)
        is_fail = getattr(rc, "is_failure", bool(rc_val != 0))
        if is_fail:
            rc_str = str(rc).lower()
            if "not authorized" in rc_str or "bad user" in rc_str or rc_val in (4, 5, 134, 135):
                result["error"] = "MQTT connection refused: Not authorized (check 8-digit LAN Access Code)"
            else:
                result["error"] = f"MQTT handshake failed (rc={rc_val})"
            ev.set()
            return
        result["ok"] = True
        result["auth_ok"] = True
        topic = f"device/{serial_number}/report" if serial_number else "device/+/report"
        cl.subscribe(topic, qos=0)
        if serial_number:
            cl.publish(
                f"device/{serial_number}/request",
                json.dumps({"pushing": {"sequence_id": "1", "command": "pushall"}}),
                qos=0,
            )
        ev.set()

    def on_message(_cl: mqtt.Client, _ud: Any, msg: mqtt.MQTTMessage) -> None:
        try:
            payload = json.loads(msg.payload.decode("utf-8", errors="ignore"))
            parts = msg.topic.split("/")
            if len(parts) != 3 or parts[0] != "device" or parts[2] != "report" or not parts[1]:
                return
            if (serial_number and parts[1] != serial_number) or msg.retain:
                return
            pr = payload.get("print")
            if not has_printer_reading(pr):
                return
            result["telemetry_received"] = True
            result["detected_serial"] = parts[1]
            if pr.get("gcode_state"):
                result["gcode_state"] = str(pr["gcode_state"]).upper()
            got_report.set()
        except Exception:
            pass

    client.on_connect = on_connect
    client.on_message = on_message

    try:
        client.connect_timeout = max(1.0, timeout_s)
        client.connect(host, port, keepalive=10)
        client.loop_start()
        ev.wait(timeout=max(1.0, timeout_s))
        if result["ok"]:
            got_report.wait(timeout=min(1.2, max(0.3, timeout_s * 0.35)))
    except Exception as exc:
        result["error"] = f"Cannot reach {host}:{port} ({type(exc).__name__}: {exc})"
    finally:
        try:
            client.loop_stop()
        except Exception:
            pass
        try:
            client.disconnect()
        except Exception:
            pass

    result["latency_ms"] = round((time.monotonic() - t0) * 1000.0, 1)
    return result


async def probe_bambu_lan_mqtt(
    ip_address: str,
    access_code: str,
    *,
    serial_number: str = "",
    explicit_port: int = 0,
    timeout_s: float = 3.5,
) -> dict[str, Any]:
    host, port = parse_host_and_mqtt_port(ip_address, explicit_port=explicit_port, default_port=8883)
    if not host or not str(access_code or "").strip():
        return {"ok": False, "error": "Printer LAN IP and Access Code are required."}
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: _probe_lan_mqtt_sync(host, port, access_code, serial_number=serial_number, timeout_s=timeout_s),
    )


def evaluate_lan_mode_status(
    *,
    hub_state: dict[str, Any],
    printer_cfg: dict[str, Any] | None,
    cloud_authenticated: bool,
    mqtt_write_restricted: bool,
    ssdp_lan_only: bool | None = None,
) -> dict[str, Any]:
    """Classify the active printer's live LAN-Only / Developer Mode state and unlocked features."""
    cfg = printer_cfg or {}
    ip = str(cfg.get("ip_address") or hub_state.get("ip_address") or "").strip()
    has_code = bool(str(cfg.get("access_code") or "").strip()) or bool(hub_state.get("lan_connected"))
    lan_configured = bool(ip and has_code)
    lan_connected = bool(hub_state.get("lan_connected"))
    cloud_mqtt = bool(hub_state.get("cloud_mqtt_connected"))
    conn_mode = str(hub_state.get("connection_mode") or "disconnected")

    if lan_connected and not mqtt_write_restricted:
        tier = "lan_unlocked"
        unlocked = list(LAN_UNLOCKED_FEATURES)
    elif lan_connected and mqtt_write_restricted:
        tier = "lan_locked"
        unlocked = list(LAN_LOCKED_READONLY_FEATURES)
    elif lan_configured and not cloud_mqtt:
        tier = "lan_configured_offline"
        unlocked = []
    else:
        tier = "cloud_only"
        unlocked = []

    is_lan_only = bool(cfg["lan_only"]) if cfg.get("lan_only") is not None else bool(
        ssdp_lan_only is True
        or (lan_connected and not cloud_authenticated)
        or (lan_connected and hub_state.get("cloud_device_online") is False)
    )

    host, mqtt_port = parse_host_and_mqtt_port(ip, explicit_port=int(cfg.get("port") or 0))
    return {
        "tier": tier,
        "lan_configured": lan_configured,
        "ip_address": host,
        "mqtt_port": mqtt_port,
        "lan_mqtt_connected": lan_connected,
        "cloud_mqtt_connected": cloud_mqtt,
        "connection_mode": conn_mode,
        "is_lan_only": is_lan_only,
        "developer_mode_unlocked": tier == "lan_unlocked",
        "mqtt_write_restricted": mqtt_write_restricted,
        "mqtt_write_blocked_cmd": str(hub_state.get("mqtt_write_blocked_cmd") or ""),
        "ftps_available": lan_configured,
        "unlocked_features": unlocked,
        "ams_hardware": {
            "auto_switch_filament": hub_state.get("ams_auto_switch"),
            "rfid_insert_read": hub_state.get("ams_rfid_insert_read"),
            "rfid_startup_read": hub_state.get("ams_rfid_startup_read"),
            "backup_groups": hub_state.get("ams_backup_groups") or [],
        },
        "hms_alerts": hub_state.get("hms_alerts") or [],
    }


def build_virtual_rfid_from_spool(spool: dict[str, Any]) -> dict[str, Any]:
    """Derive Bambu `ams_filament_setting` fields (`tray_type`, `tray_info_idx`, `tray_color`, temps) from any Spool."""
    raw_mat = str(spool.get("material") or "PLA").strip().upper()
    subtype = str(spool.get("subtype") or "").strip().upper()
    combined = f"{raw_mat}-{subtype}" if subtype in ("CF", "GF") and not raw_mat.endswith(f"-{subtype}") else raw_mat
    base_mat = combined if combined in MATERIAL_DEFAULT_TEMPS_AND_IDX else (raw_mat.split()[0] if raw_mat else "PLA")

    def_idx, def_min, def_max = MATERIAL_DEFAULT_TEMPS_AND_IDX.get(base_mat, ("GFL99", 190, 240))
    tray_idx = str(spool.get("tray_info_idx") or "").strip() or def_idx

    raw_col = str(spool.get("rgba") or spool.get("hex") or "00AE42FF").strip().lstrip("#").upper()
    if len(raw_col) == 6:
        raw_col = raw_col + "FF"
    elif len(raw_col) != 8 or not all(c in "0123456789ABCDEF" for c in raw_col):
        raw_col = "00AE42FF"

    t_min = int(spool.get("nozzle_temp_min") or def_min)
    t_max = int(spool.get("nozzle_temp_max") or def_max)
    t_min = max(160, min(320, t_min))
    t_max = max(t_min, min(340, t_max))

    pa_k_raw = spool.get("pa_k")
    pa_k: float | None = None
    if pa_k_raw is not None and str(pa_k_raw).strip() != "":
        try:
            kv = round(float(pa_k_raw), 4)
            if 0.0 < kv <= 0.3:
                pa_k = kv
        except (TypeError, ValueError):
            pa_k = None

    return {
        "tray_type": base_mat[:16],
        "tray_info_idx": tray_idx,
        "tray_color": raw_col,
        "nozzle_temp_min": t_min,
        "nozzle_temp_max": t_max,
        "pa_k": pa_k,
    }


def build_project_file_command(
    *,
    remote_filename: str,
    sequence_id: str,
    plate_index: int = 1,
    ams_mapping: list[int] | None = None,
    loaded_global_trays: set[int] | None = None,
    use_ams: bool = True,
    bed_leveling: bool = True,
    flow_cali: bool = False,
    vibration_cali: bool = False,
    layer_inspect: bool = False,
    timelapse: bool = False,
    subtask_name: str = "",
    remote_dir: str = "/cache",
) -> dict[str, Any]:
    """Build a verified Bambu `print.project_file` MQTT payload for LAN-Only SD card printing.

    Validates `ams_mapping` 0-based global tray IDs against `loaded_global_trays` (when provided)
    so an out-of-range tray index never hangs the printer in `stg_cur: 77`.
    """
    fname = posixpath.basename(str(remote_filename or "").replace("\\", "/").strip())
    if not fname:
        raise ValueError("Remote .3mf filename is required.")
    if not fname.lower().endswith(".3mf"):
        raise ValueError("This print command requires a sliced .3mf project.")
    plate = int(plate_index)
    if not 1 <= plate <= 32:
        raise ValueError("Choose a plate from 1 to 32.")
    clean_dir = str(remote_dir or "/cache").strip().strip("/")
    sd_rel = f"{clean_dir}/{fname}" if clean_dir else fname
    url = f"file:///sdcard/{sd_rel}"

    clean_mapping: list[int] = [0]
    if use_ams:
        if ams_mapping and len(ams_mapping) > 0:
            clean_mapping = []
            for idx_val in ams_mapping:
                iv = int(idx_val)
                if iv != -1 and not (0 <= iv <= 15 or iv in (253, 254)):
                    raise ValueError(f"Invalid AMS tray index {iv} in ams_mapping (must be 0..15, 254, or -1).")
                if iv >= 0 and iv < 16 and loaded_global_trays and iv not in loaded_global_trays:
                    raise ValueError(
                        f"AMS tray #{iv} (A{iv // 4 + 1}/slot {iv % 4 + 1}) has no loaded filament — refusing start to prevent AMS prepare hang."
                    )
                clean_mapping.append(iv)
        elif loaded_global_trays:
            first_tray = sorted(t for t in loaded_global_trays if 0 <= t < 16)
            clean_mapping = first_tray if first_tray else [0]
    else:
        clean_mapping = [254]

    clean_subtask = (
        str(subtask_name or "").strip()
        or re.sub(r"\.(?:gcode\.3mf|3mf|gcode)$", "", fname, flags=re.IGNORECASE).strip()
        or "LAN_Print"
    )

    return {
        "print": {
            "sequence_id": str(sequence_id),
            "command": "project_file",
            "param": f"Metadata/plate_{plate}.gcode",
            "project_id": "0",
            "profile_id": "0",
            "task_id": "0",
            "subtask_id": "0",
            "subtask_name": clean_subtask,
            "file": "",
            "url": url,
            "md5": "",
            "timelapse": bool(timelapse),
            "bed_type": "auto",
            "bed_levelling": bool(bed_leveling),
            "flow_cali": bool(flow_cali),
            "vibration_cali": bool(vibration_cali),
            "layer_inspect": bool(layer_inspect),
            "ams_mapping": clean_mapping,
            "use_ams": bool(use_ams),
        }
    }


def validate_safe_gcode_macro(gcode: str, *, is_printing: bool = False) -> tuple[bool, str, str]:
    """Validate and sanitize a multi-line G-code macro before sending via `print.gcode_line`."""
    lines_out: list[str] = []
    for raw_ln in str(gcode or "").splitlines():
        code_part = raw_ln.split(";", 1)[0].strip()
        if not code_part:
            continue
        for pat in _BLOCKED_GCODE_PATTERNS:
            if pat.search(code_part):
                return False, "", f"Blocked unsafe G-code command in: '{code_part}'"
        if is_printing:
            for mpat in _MOTION_WHILE_PRINTING_PATTERNS:
                if mpat.search(code_part):
                    return False, "", f"Motion/homing G-code '{code_part}' is blocked while a print is active."
        lines_out.append(code_part)

    if not lines_out:
        return False, "", "G-code macro is empty."
    if len(lines_out) > 60:
        return False, "", "G-code macro exceeds 60 lines safety limit."
    return True, "\n".join(lines_out) + "\n", ""


def build_fan_gcode(fan: str, pct: int) -> tuple[bool, str, str]:
    """Convert `(fan_channel, 0..100%)` to Bambu `M106 P<1|2|3> S<0..255>`."""
    ch_map = {"part": 1, "p1": 1, "aux": 2, "p2": 2, "chamber": 3, "p3": 3}
    key = str(fan or "part").strip().lower()
    if key not in ch_map:
        return False, "", f"Unknown fan channel '{fan}' (expected part, aux, or chamber)."
    clamped = max(0, min(100, int(pct)))
    pwm = int(round((clamped / 100.0) * 255.0))
    return True, f"M106 P{ch_map[key]} S{pwm}\n", ""


def build_temp_gcode(target: str, temp_c: int) -> tuple[bool, str, str]:
    """Build safe Nozzle (`M104`) or Bed (`M140`) temperature setpoint G-code."""
    tgt = str(target or "").strip().lower()
    val = int(temp_c)
    if tgt == "nozzle":
        if val < 0 or val > 300:
            return False, "", "Nozzle temperature must be between 0°C and 300°C."
        return True, f"M104 S{val}\n", ""
    if tgt == "bed":
        if val < 0 or val > 120:
            return False, "", "Bed temperature must be between 0°C and 120°C."
        return True, f"M140 S{val}\n", ""
    return False, "", "Target must be 'nozzle' or 'bed'."


def build_jog_gcode(
    *,
    axis: str,
    step_mm: float = 10.0,
    feedrate: int = 1800,
    nozzle_temp: float = 0.0,
    is_printing: bool = False,
) -> tuple[bool, str, str]:
    """Build safe relative XYZ/Extruder jog or homing G-code with cold-extrusion guard."""
    if is_printing:
        return False, "", "Axis jogging and manual extrusion are blocked while a print is running."
    ax = str(axis or "").strip().upper()
    if ax == "HOME":
        return True, "G28\n", ""
    if ax == "HOME_XY":
        return True, "G28 X Y\n", ""
    if ax == "MOTORS_OFF":
        return True, "M18\n", ""
    if ax not in ("X", "Y", "Z", "E"):
        return False, "", f"Unsupported axis '{axis}' (expected X, Y, Z, E, HOME, or MOTORS_OFF)."

    dist = float(step_mm)
    if abs(dist) < 0.05 or abs(dist) > 100.0:
        return False, "", "Step distance must be between ±0.1 mm and ±100 mm."

    if ax == "E":
        if float(nozzle_temp or 0.0) < 170.0:
            return (
                False,
                "",
                f"Cold extrusion blocked: nozzle is {nozzle_temp:.0f}°C (heat nozzle to at least 170°C first).",
            )
        fr = max(60, min(900, int(feedrate or 300)))
        return True, f"M83\nG1 E{dist:.1f} F{fr}\n", ""

    fr_xyz = max(120, min(9000, int(feedrate or (600 if ax == "Z" else 3000))))
    return True, f"G91\nG1 {ax}{dist:.1f} F{fr_xyz}\nG90\n", ""
