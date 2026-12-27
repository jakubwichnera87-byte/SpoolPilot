"""Hybrid LAN + Cloud MQTT Printer Hub for Bambu Lab A1 Mini.

Features:
- Local LAN MQTT (<ip>:8883) + Cloud MQTT fallback (us.mqtt.bambulab.com:8883)
- Auto Access Code refresh from Bambu Cloud API when switching LAN Only Mode ON/OFF
- Live telemetry: Nozzle/Bed temps, Progress %, Layers, ETA, Fans, Speed Level, LED Light
- Explicit user-triggered controls: LED Light ON/OFF, Speed Mode (Silent/Std/Sport/Ludicrous), Pause/Resume/Stop
- Runtime hours (Motogodziny) tracking + Maintenance due alerts
- Auto .3mf archive preservation + Auto Finish Camera Photo on completion
- Real-time notifications: stages, milestones, layer 1, finish/fail, wet spool warning, PEI bed cooled sensor
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import secrets
import shutil
import ssl
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt

from .services import job_file, print_recovery
from .backup_sync import run_backup_now
from .bambu_cloud import (
    EXTERNAL_AMS_ID,
    EXTERNAL_SLOT_ID,
    _norm_title,
    clear_cloud_session_expired,
    color_distance,
    get_bound_devices,
    get_cloud_mqtt_host,
    hex6,
    mark_cloud_session_expired,
    normalize_rgba,
    parse_iso,
    resolve_spool_for_slot,
    material_conflict,
    sync_cloud_tasks,
)
from .services.live_plan import LivePlan, read_plan
from .services import studio_plan
from .bambu_hardware import (
    AMS_HT_BASE_ID,
    EXTERNAL_AMS_ID_2,
    format_slot_label,
    get_printer_spec,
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
from .drivers import (
    BasePrinterDriver,
    create_printer_driver,
    get_driver_badge,
    mm_to_grams,
    normalize_driver_type,
)
from .filament_catalog import resolve_bambu_rfid_color_name, resolve_bambu_rfid_line
from .notifier import emit_notification, evaluate_spool_drying, get_average_energy_rate, get_effective_energy_rate
from .printer_presets import get_printer_preset_by_model
from .services.active_feed import restore_feed, save_feed
from .services.spool_split import allocate_reels, feeding_weights
from .gcode_analysis import (
    analyze_gcode_in_3mf,
    apply_filament_loss_factor,
    build_filament_accounting_breakdown,
    compute_density_ratio,
    compute_density_ratio_with_meta,
    compute_segmented_used_g,
    default_density_for_material,
    resolve_effective_waste_pct,
    settings_summary,
    slot_grams_from_analysis,
)
from .threemf import Parsed3MF, compute_partial_slot_grams, parse_3mf_file

logger = logging.getLogger(__name__)


def _calc_bed_cooldown_progress(bed_c: float, start_c: float, target_c: float) -> int:
    """Return 0..100 bed cooldown progress from start_c down to target_c."""
    if bed_c <= 0.0:
        return 0
    if bed_c <= target_c:
        return 100
    eff_start = max(start_c, bed_c, target_c + 5.0)
    span = max(5.0, eff_start - target_c)
    pct = round(((eff_start - bed_c) / span) * 100.0)
    return max(0, min(99, int(pct)))


def _is_completed_on_idle(sess: Any, state: dict[str, Any]) -> bool:
    """Determine if a direct RUNNING/PAUSE -> IDLE transition represents a completed print (missed brief FINISH frame)."""
    max_pct = int(getattr(sess, "max_progress", 0) or 0)
    max_lay = int(getattr(sess, "max_layer", 0) or 0)
    tot_lay = int(getattr(sess, "total_layers", 0) or 0)
    if max_pct >= 98:
        return True
    if tot_lay > 0 and max_lay >= tot_lay and max_pct >= 90:
        return True
    noz_tar = float(state.get("nozzle_target") or 0.0)
    bed_tar = float(state.get("bed_target") or 0.0)
    if max_pct >= 95 and noz_tar <= 0.1 and bed_tar <= 0.1:
        return True
    return False


def _preferred_print_title(subtask_name: str | None, parsed_title: str | None, fallback: str = "Wydruk") -> str:
    """Prefer the active plate/subtask name over a multi-plate .3mf project title unless subtask is generic."""
    sub = str(subtask_name or "").strip()
    if sub.lower().endswith(".gcode.3mf"):
        sub = sub[:-10].strip()
    elif sub.lower().endswith((".3mf", ".gcode")):
        sub = sub.rsplit(".", 1)[0].strip()
    generic = (
        not sub
        or sub.isdigit()
        or bool(re.fullmatch(r"(?:metadata/)?plate[_\s-]*\d+", sub, flags=re.I))
        or sub.lower() in ("untitled", "wydruk", "print job", "unknown")
    )
    pt = str(parsed_title or "").strip()
    if not generic:
        return sub
    return pt or sub or fallback


async def download_print_3mf(
    *,
    ip_address: str = "",
    access_code: str = "",
    subtask_name: str = "",
    gcode_file: str = "",
    dest_dir: Path | None = None,
    model: str = "",
    report: Any = None,
    digest: str = "",
    **_kwargs: Any,
) -> Path | None:
    """Download active print `.3mf` / `.gcode.3mf` over Direct LAN Implicit FTPS (:990)
    when printer `ip_address` and `access_code` are configured (essential in LAN-Only Mode!).
    Returns None cleanly when no LAN credentials are configured."""
    ip_clean = str(ip_address or "").strip()
    code_clean = str(access_code or "").strip()
    if not ip_clean or not code_clean or dest_dir is None:
        if report:
            report("missing_ip" if not ip_clean else "missing_code" if not code_clean else "transfer")
        return None
    from .services.lan_ftps import ftps_find_and_download_active_3mf

    try:
        return await ftps_find_and_download_active_3mf(
            ip_address=ip_clean,
            access_code=code_clean,
            subtask_name=subtask_name,
            gcode_file=gcode_file,
            dest_dir=dest_dir,
            model=model, report=report, digest=digest,
        )
    except Exception as exc:
        logger.debug("Direct LAN FTPS 3MF fetch skipped/failed: %s", exc)
        return None


def _safe_float_pref(prefs: dict[str, Any] | None, key: str, default: float) -> float:
    try:
        raw = (prefs or {}).get(key)
        if raw is None or str(raw).strip() == "":
            return default
        val = float(raw)
        return val if math.isfinite(val) else default
    except (TypeError, ValueError):
        return default


# Bambu Lab Authorization Control (HMS_0500_0500_0001_0007):
# On locked Cloud-mode firmware (without LAN-Only + Developer Mode), Bambu printers explicitly
# allow read-only telemetry + `system/ledctrl` (Chamber LED ON/OFF & blink), while cryptographically
# rejecting unsigned write commands (`ams_filament_setting`, `gcode_line`, `pause`, etc.).
BAMBU_MQTT_WHITELIST_COMMANDS: frozenset[str] = frozenset(
    {"ledctrl", "pushall", "get_version", "get_accessories"}
)
BAMBU_MQTT_RESTRICTED_COMMANDS: frozenset[str] = frozenset(
    {
        "ams_filament_setting",
        "ams_user_setting",
        "ams_get_rfid",
        "extrusion_cali_set",
        "print_option",
        "gcode_line",
        "pause",
        "resume",
        "stop",
        "print_speed",
        "skip_objects",
        "project_file",
        "unload_filament",
        "ams_change_filament",
    }
)
HMS_MQTT_VERIFY_FAILED_ATTR: int = 0x05000500  # 83887360
HMS_MQTT_VERIFY_FAILED_CODE: int = 0x00010007  # 65543
MQTT_VERIFY_FAILED_ERR_CODES: frozenset[int] = frozenset({84033547, 0x0502050B})


def _parse_fw_tuple(fw: str) -> tuple[int, ...] | None:
    raw = str(fw or "").strip()
    if not raw:
        return None
    m = re.search(r"(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?", raw)
    if not m:
        return None
    return tuple(int(g or 0) for g in m.groups())


def is_bambu_auth_locked_firmware(model: str, fw: str) -> bool:
    """Returns True when the reported Bambu firmware version is at or above Bambu's Authorization Control
    enforcement threshold (informational — Developer Mode on LAN-Only still allows writes)."""
    ver = _parse_fw_tuple(fw)
    if not ver:
        return False
    m = str(model or "").upper()
    if any(tag in m for tag in ("H2D", "H2C", "H2S", "P2S")):
        return True
    if "A1" in m:
        return ver >= (1, 5, 0, 0)
    if "P1" in m:
        return ver >= (1, 8, 2, 0)
    if "X1" in m:
        return ver >= (1, 8, 3, 0)
    return False


def _hms_has_mqtt_verify_failed(hms_list: Any) -> bool:
    """Detect HMS_0500_0500_0001_0007 ('MQTT command verification failed') inside print.hms."""
    if not isinstance(hms_list, list):
        return False
    for entry in hms_list:
        if not isinstance(entry, dict):
            continue
        attr_raw = entry.get("attr")
        code_raw = entry.get("code")
        try:
            a_int = int(attr_raw, 16) if isinstance(attr_raw, str) and attr_raw.lower().startswith("0x") else int(attr_raw)
            c_int = int(code_raw, 16) if isinstance(code_raw, str) and code_raw.lower().startswith("0x") else int(code_raw)
            if a_int == HMS_MQTT_VERIFY_FAILED_ATTR and c_int == HMS_MQTT_VERIFY_FAILED_CODE:
                return True
        except (TypeError, ValueError):
            pass
        joined = f"{attr_raw}_{code_raw}".replace("-", "_").upper()
        if "0500_0500_0001_0007" in joined or "05000500_00010007" in joined:
            return True
    return False


def _payload_has_mqtt_verify_failed(data: dict[str, Any]) -> tuple[bool, str]:
    """Inspect an incoming Bambu MQTT report/reply for command verification rejection."""
    for sec_key in ("print", "system", "mc_print", "xcam"):
        sec = data.get(sec_key)
        if not isinstance(sec, dict):
            continue
        cmd = str(sec.get("command") or "").strip().lower()
        res = str(sec.get("result") or "").strip().lower()
        reason = str(sec.get("reason") or sec.get("err_msg") or "").strip().lower()
        err_code = sec.get("err_code") if sec.get("err_code") is not None else sec.get("return_code")
        err_int = None
        if err_code is not None:
            try:
                err_int = int(err_code, 16) if isinstance(err_code, str) and err_code.lower().startswith("0x") else int(err_code)
            except (TypeError, ValueError):
                err_int = None
        if err_int in MQTT_VERIFY_FAILED_ERR_CODES:
            return True, cmd
        if res in ("fail", "failed", "error") and (
            "verif" in reason
            or "authoriz" in reason
            or "0500_0500_0001_0007" in reason
            or "0500-0500-0001-0007" in reason
        ):
            return True, cmd
    return False, ""


STATE_PL: dict[str, str] = {
    "IDLE": "Gotowa",
    "RUNNING": "Drukowanie",
    "PAUSE": "Wstrzymano",
    "PREPARE": "Przygotowanie",
    "FINISH": "Zakończono",
    "FAILED": "Przerwano / Błąd",
    "SLICING": "Cięcie modelu",
    "OFFLINE": "Rozłączona",
}

STATE_EN: dict[str, str] = {
    "IDLE": "Ready",
    "RUNNING": "Printing",
    "PAUSE": "Paused",
    "PREPARE": "Preparing",
    "FINISH": "Finished",
    "FAILED": "Stopped / Failed",
    "SLICING": "Slicing",
    "OFFLINE": "Offline",
}

SPEED_LEVEL_PL: dict[int, str] = {
    1: "Cichy (50%)",
    2: "Standard (100%)",
    3: "Sport (124%)",
    4: "Szalony (166%)",
}

SPEED_LEVEL_EN: dict[int, str] = {
    1: "Silent (50%)",
    2: "Standard (100%)",
    3: "Sport (124%)",
    4: "Ludicrous (166%)",
}

STAGE_PL: dict[int, str] = {
    -1: "Bezczynna",
    0: "Drukowanie",
    1: "Autopoziomowanie stołu",
    2: "Nagrzewanie stołu",
    3: "Tłumienie drgań",
    4: "Zmiana filamentu",
    5: "Czyszczenie dyszy",
    6: "Błąd czujnika filamentu",
    7: "Nagrzewanie dyszy",
    8: "Kalibracja przepływu",
    13: "Bazowanie głowicy",
    14: "Czyszczenie końcówki dyszy",
    17: "Wstrzymano przez użytkownika",
    22: "Rozładowywanie filamentu",
    24: "Ładowanie filamentu",
    255: "Gotowa",
}

STAGE_EN: dict[int, str] = {
    -1: "Idle",
    0: "Printing",
    1: "Auto bed leveling",
    2: "Heating build plate",
    3: "Vibration resonance check",
    4: "Changing filament",
    5: "Cleaning nozzle",
    6: "Filament runout / tangle sensor",
    7: "Heating nozzle",
    8: "Flow dynamics calibration",
    13: "Homing toolhead",
    14: "Wiping nozzle tip",
    17: "Paused by user",
    22: "Unloading filament",
    24: "Loading filament",
    255: "Ready",
}

NOTIFY_STAGE_MESSAGES: dict[int, tuple[str, str, str]] = {
    1: ("📐 Poziomowanie stołu", "{printer} rozpoczęła autopoziomowanie stołu przed wydrukiem.", "info"),
    4: ("🎨 Zmiana filamentu", "System AMS zmienia aktywną szpulę filamentu.", "info"),
    6: ("⚠️ Problem z filamentem!", "Czujnik filamentu zgłosił problem (koniec szpuli lub splątanie).", "error"),
    8: ("🧪 Kalibracja przepływu", "Trwa kalibracja Flow Dynamics — za chwilę ruszy pierwsza warstwa.", "info"),
    17: ("⏸️ Wydruk wstrzymany", "Drukarka {printer} została wstrzymana (pauza).", "warning"),
}

NOTIFY_STAGE_MESSAGES_EN: dict[int, tuple[str, str, str]] = {
    1: ("📐 Auto Bed Leveling", "{printer} started automatic bed leveling before the print.", "info"),
    4: ("🎨 Filament Swap", "AMS is changing the active filament spool.", "info"),
    6: ("⚠️ Filament Sensor Alert!", "Filament sensor detected runout or a tangled spool.", "error"),
    8: ("🧪 Flow Calibration", "Running dynamic flow calibration — first layer starts shortly.", "info"),
    17: ("⏸️ Print Paused", "{printer} was paused.", "warning"),
}

BAMBU_COLOR_NAMES: dict[str, str] = {
    "000000": "Black",
    "FFFFFF": "Ivory White",
    "DE4343": "Scarlet Red",
    "9B9EA0": "Ash Gray",
    "8E9089": "Gray",
    "00AE42": "Bambu Green",
    "F7D959": "Lemon Yellow",
    "FF6A13": "Orange",
    "0056B8": "Cobalt Blue",
    "A3D8E1": "Ice Blue",
    "E8AFCF": "Sakura Pink",
    "AE835B": "Latte Brown",
}


def _rfid_initial_used_g(label_g: float, remaining_pct: int) -> float:
    """AMS lite reports nonpositive remaining capacity when no estimate is available."""
    if not 0 < remaining_pct <= 100:
        return 0.0
    return round((100 - remaining_pct) * label_g / 100, 1)


def _is_real_rfid(val: str | None) -> bool:
    if not val:
        return False
    s = val.strip().upper()
    return len(s) >= 8 and any(ch != "0" for ch in s)


def _guess_color_name(
    rgba: str,
    material: str = "",
    subtype: str = "",
    tray_info_idx: str = "",
    catalog_rows: list[tuple[str, str, str, str]] | None = None,
) -> str:
    return resolve_bambu_rfid_color_name(
        normalize_rgba(rgba),
        material=material,
        subtype=subtype,
        tray_info_idx=tray_info_idx,
        extra_catalog=catalog_rows,
    )


def _fan_raw_to_pct(raw_val: Any) -> int:
    try:
        v = int(str(raw_val))
        if v <= 15:
            return min(100, round((v / 15.0) * 100))
        return min(100, max(0, v))
    except (ValueError, TypeError):
        return 0


def _int_or_none(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        fv = float(str(val).strip())
    except (ValueError, TypeError):
        return None
    if not math.isfinite(fv):
        return None
    return int(fv)



def decode_tray_index(raw: Any) -> tuple[int, int] | None:
    """Bambu global tray index (tray_now / print.mapping) -> (ams_id, slot_id); 255 / unknown -> None."""
    try:
        v = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if v == 254:
        return (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
    if v == 253:
        return (EXTERNAL_AMS_ID_2, 0)
    if 0 <= v < 64:
        return (v // 4, v % 4)
    if AMS_HT_BASE_ID <= v < 253:
        return (v, 0)
    if AMS_HT_BASE_ID * 4 <= v < 1024:
        return (v // 4, v % 4)
    return None


def snow_to_global_tray(raw: Any) -> int:
    """Status-field `mapping` value ((ams_id << 8) | slot, 0xFFFF unused) -> global tray index like tray_now."""
    v = _int_or_none(raw)
    if v is None or v < 0 or v == 0xFFFF:
        return -1
    if v < 256:  # already a plain index (older firmware)
        return v
    ams_id, slot = v >> 8, v & 0xFF
    if ams_id == 255:
        return 254 if slot == 0 else 253  # external main / deputy
    if ams_id == 254:
        return 253
    if ams_id >= AMS_HT_BASE_ID:
        return ams_id
    if ams_id < 16 and slot < 4:
        return ams_id * 4 + slot
    return -1


def plan_slots_to_trays(
    parsed_slots: list[Any],
    seen_trays: list[tuple[int, int]],
    ams_mapping: list[int] | None,
    trays_live: dict[str, Any],
    filament_ids: list[str] | None = None,
) -> dict[int, tuple[int, int]]:
    """Which AMS tray fed which project filament (3MF slot_id -> (ams_id, slot_id)).

    1. The printer's own mapping (MQTT print.mapping), used whenever it maps every used slot to a valid tray
       and accounts for every tray actually observed feeding (allowing two project filaments mapped to the same
       physical spool, and allowing trays that haven't fed yet during live print / early abort).
    2. Otherwise a one-to-one match over the trays seen: same material first, then closest colour, and the
       "filament N -> slot N" default only breaks ties. (Taking the default first swapped spools whenever the user
       mapped e.g. filament 1 -> slot A2 in Bambu Studio.)
    Slots that get no tray are left out (callers fall back to their previous behaviour).
    """
    plan: dict[int, tuple[int, int]] = {}
    seen = list(dict.fromkeys(seen_trays or []))
    if ams_mapping:
        for s in parsed_slots:
            idx = max(0, int(s.slot_id) - 1)
            pair = decode_tray_index(ams_mapping[idx]) if idx < len(ams_mapping) else None
            if pair is None and len(parsed_slots) == 1:
                uniq_valid = list(dict.fromkeys(p for p in (decode_tray_index(v) for v in ams_mapping) if p is not None))
                if len(uniq_valid) == 1:
                    pair = uniq_valid[0]
            if pair is None:
                plan = {}
                break
            plan[int(s.slot_id)] = pair
        if plan and len(plan) == len(parsed_slots) and (
            not seen
            or all(tp in plan.values() for tp in seen)
            or (len(set(plan.values())) == len(parsed_slots) and set(plan.values()).issubset(seen))
        ):
            return plan
        plan = {}
    if not seen:
        return plan
    cands: list[tuple[tuple[int, float, int], int, tuple[int, int]]] = []
    for s in parsed_slots:
        idx0 = max(0, int(s.slot_id) - 1)
        default_pair = (idx0 // 4, idx0 % 4)
        want_mat = (s.filament_type or "").strip().upper().partition(" ")[0]
        for tp in seen:
            t_live = trays_live.get(f"{tp[0]}:{tp[1]}") or {}
            t_mat = str(t_live.get("tray_type") or "").strip().upper()
            mat_pen = 0 if (not want_mat or not t_mat or want_mat == t_mat or want_mat.startswith(t_mat)) else 1
            t_hex = t_live.get("hex") or t_live.get("rgba") or ""
            cdist = color_distance(s.color_hex, t_hex) if (s.color_hex and t_hex) else 50.0
            # Bambu filament code (GFA01 = PLA Matte...) from the project vs the tray: settles near-identical colours.
            want_id = (filament_ids[idx0] if filament_ids and idx0 < len(filament_ids) else "").strip()
            have_id = str(t_live.get("tray_info_idx") or "").strip()
            id_pen = 0 if (want_id and have_id and want_id == have_id) else 1
            cands.append(
                ((mat_pen, int(float(cdist) // 10), id_pen, round(float(cdist), 1), 0 if tp == default_pair else 1), int(s.slot_id), tp)
            )
    cands.sort(key=lambda c: c[0])
    used_trays: set[tuple[int, int]] = set()
    for _cost, sid, tp in cands:
        if sid in plan or tp in used_trays:
            continue
        plan[sid] = tp
        used_trays.add(tp)
    return plan

def _float_or_none(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        fv = float(str(val).strip())
    except (ValueError, TypeError):
        return None
    return round(fv, 1) if math.isfinite(fv) else None


def has_printer_reading(report: Any) -> bool:
    """Only real readings confirm the printer is reporting, never an ACK or version."""
    if not isinstance(report, dict):
        return False
    state = report.get("gcode_state")
    if isinstance(state, str) and state.strip():
        return True
    if any(_float_or_none(report.get(k)) is not None for k in (
        "mc_percent", "nozzle_temper", "bed_temper", "layer_num",
    )):
        return True
    return any(isinstance(report.get(k), dict) and report[k] for k in ("ams", "vt_tray"))


def _k_value(val: Any) -> float | None:
    """Pressure advance K (needs 3 decimals, unlike temperatures)."""
    try:
        kv = float(str(val).strip())
    except (ValueError, TypeError):
        return None
    return round(kv, 4) if math.isfinite(kv) and 0 <= kv < 10 else None


@dataclass
class ActivePrintSession:
    print_db_id: int | None = None
    printer_id: int | None = None
    ams_type: str = "ams_lite"
    avg_watts: float = 0.0
    subtask_name: str = ""
    gcode_file: str = ""
    subtask_id: str = ""
    started_at_iso: str = ""
    started_monotonic: float = 0.0
    max_layer: int = 0
    total_layers: int = 0
    max_progress: int = 0
    max_filament_mm: float = 0.0
    max_filament_g: float = 0.0
    max_bed_temp: float = 0.0
    driver_type: str = "bambu"
    mounted_spool_id: int | None = None
    slot_snapshot: dict[tuple[int, int], int] = field(default_factory=dict)
    active_trays_seen: list[tuple[int, int]] = field(default_factory=list)
    # Printer-reported project-filament -> global tray index list (MQTT print.mapping), if the firmware sends it.
    ams_mapping: list[int] = field(default_factory=list)
    # Planned filament changes from the G-code: [{"layer", "tool" (0-based), "remaining_min"}] (see threemf).
    color_changes: list[dict[str, int]] = field(default_factory=list)
    gcode: Any = None  # GcodeAnalysis of this job's plate, when the sliced 3MF could be read
    # Trays actually feeding over time: [(layer, (ams_id, slot_id))], appended whenever tray_now changes in a print.
    tray_log: list[tuple[int, tuple[int, int]]] = field(default_factory=list)
    # Spool (re)assignments made while printing: [(layer, (ams_id, slot_id), spool_id)].
    assign_log: list[tuple[int, tuple[int, int], int]] = field(default_factory=list)
    observed_nozzles: set[float] = field(default_factory=set)
    layer_forecast_cache: tuple | None = field(default=None, repr=False, compare=False)
    feed_revision: tuple | None = field(default=None, repr=False, compare=False)
    feed_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False, compare=False)
    # Objects skipped on the printer: object id -> layer at which it was skipped.
    skipped_objects: dict[int, int] = field(default_factory=dict)
    # Rich chronological skip snapshots: [{"object_id", "skip_layer", "skip_progress", "used_at_skip", "saved_grams"}]
    skipped_snapshots: list[dict[str, Any]] = field(default_factory=list)
    # Monotonic high-water marks for live filament consumption during this print session.
    max_used_so_far_g: float = 0.0
    max_used_by_spool: dict[str, float] = field(default_factory=dict)
    mapping_warned: bool = False
    mapping_from_command: bool = False
    # Pace calibration: real printing seconds vs slicer minutes consumed (M73 R) -> how this print really runs
    pace_anchor_rem: int = -1
    pace_run_secs: float = 0.0
    pace_last_mono: float = 0.0
    parsed_3mf: Parsed3MF | None = None
    late_finalize: bool = False  # finished while SpoolPilot was offline: real end time unknown
    path_3mf: Path | None = None
    resume_file_json: str | None = None
    thumbnail_file: str | None = None
    ftps_attempted: bool = False
    ftps_running_retried: bool = False
    ftps_in_flight: bool = False
    ftps_status: str = "waiting"
    ftps_retry_at: float = 0.0
    ftps_failures: int = 0
    project_hint: job_file.JobFile | None = field(default=None, repr=False, compare=False)
    ftps_checked_code: bool = False
    ftps_manual_at: float = 0.0
    ftps_hint: dict | None = None
    plate_idx: int | None = None
    finalized: bool = False
    notified_layer1: bool = False
    notified_milestones: set[int] = field(default_factory=set)
    notified_stages: set[int] = field(default_factory=set)
    wet_spool_checked: bool = False
    mid_print_swaps: list[dict[str, Any]] = field(default_factory=list)
    finished_swap_spools: set[int] = field(default_factory=set)
    # Precision Filament Accounting v2 live signals (v8.4.7)
    saw_flow_cali: bool = False
    saw_prepare_stages: bool = False
    live_ams_swaps: int = 0
    # Optional test/caller alias + active runtime & pause duration tracking
    started_at_mono: float | None = None
    runtime_seconds: float = 0.0
    paused_at_mono: float | None = None
    total_paused_sec: float = 0.0
    saw_pause: bool = False
    prolonged_pause_notified: bool = False
    seen_hms_keys: set[str] = field(default_factory=set)

    cloud_plan: LivePlan | None = None
    task_id: str = ""
    forecast_grams: dict[tuple[int, int], tuple[int, float]] = field(default_factory=dict)
    studio_plan: dict | None = None
    dashboard_mass: dict | None = None
    studio_checked: bool = False
    repeat_plate: Any = None
    profile_key: tuple | None = None
    profile_plate: Parsed3MF | None = None
    profile_retry_at: float = 0
    start_remaining: dict[tuple[int, int], int] = field(default_factory=dict)
    drift_start_remaining: dict[tuple[int, int], int] = field(default_factory=dict)
    tray_last_remain: dict[tuple[int, int], tuple[int, str]] = field(default_factory=dict)
    tray_empty_streak: dict[tuple[int, int], int] = field(default_factory=dict)
    pending_run_dries: dict[tuple[int, int], dict[str, Any]] = field(default_factory=dict)
    ignore_tags: bool = False
    feed_tags: dict[tuple[int, int], dict] = field(default_factory=dict)
    feed_materials: dict[tuple[int, int], str] = field(default_factory=dict)

    def observe_material(self, pair: tuple[int, int], trays: dict) -> None:
        tray = trays.get(f"{pair[0]}:{pair[1]}") or {}
        if self.ams_type == "ams_lite" and tray.get("present") is not False:
            from .services.slot_forecast import tags, tag_conflict
            current = {k: tray.get(k) for k in ("tag_uid", "tray_uuid")}
            if tags(current):
                previous_tag = self.feed_tags.get(pair)
                if previous_tag and (previous_tag.get("changed") or tag_conflict(previous_tag, current)):
                    self.feed_tags[pair] = {"changed": True}
                else:
                    self.feed_tags[pair] = current
        value = str(tray.get("tray_type") or "").strip()
        if not value or tray.get("present") is False:
            return
        previous = self.feed_materials.get(pair)
        # One tray reporting incompatible polymers cannot identify a single reel.
        self.feed_materials[pair] = "?" if material_conflict(previous, value) else value

    def has_recorded_swap(self, pair: tuple[int, int]) -> bool:
        pair_norm = (int(pair[0]), int(pair[1]))
        if any(
            (int(tp[0]), int(tp[1])) == pair_norm
            for _lay, tp, _sid in (self.assign_log or [])
            if tp is not None
        ):
            return True
        return any(
            (int(sw.get("ams_id", -1)), int(sw.get("slot_id", -1))) == pair_norm
            for sw in (self.mid_print_swaps or [])
            if isinstance(sw, dict)
        )

    def accepts_spool(self, pair, spool, project="", *, allow_swapped: bool = False):
        from .services.slot_forecast import tag_conflict
        seen = {} if self.ignore_tags else self.feed_tags.get(pair, {})
        if seen.get("changed"):
            if not (allow_swapped and self.has_recorded_swap(pair)):
                return False
            return self.accepts_material(pair, spool["material"], project)
        return (not tag_conflict(seen, dict(spool))
                and self.accepts_material(pair, spool["material"], project))

    def accepts_material(self, pair: tuple[int, int], material: str, project: str = "") -> bool:
        live = self.feed_materials.get(pair)
        return live != "?" and not material_conflict(live, material) and not material_conflict(project, material)

    def __post_init__(self) -> None:
        if self.started_at_mono is not None and self.started_monotonic == 0.0:
            self.started_monotonic = float(self.started_at_mono)


def mqtt_preference(lan_only, settings, default="auto"):
    # Profiles from before the switch retain their original routing until edited.
    if lan_only is None:
        return default
    if lan_only:
        return "lan_only"
    if settings.get("bambu_cloud_token") and settings.get("bambu_cloud_uid"):
        return "cloud_only"
    return "auto"


class PrinterHub:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event = asyncio.Event()
        self._reconnect_event = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._ws_clients: set[Any] = set()
        self._mqtt_client: mqtt.Client | None = None
        self._active_driver: BasePrinterDriver | None = None
        self._mqtt_payload_locks: dict[int, asyncio.Lock] = {}
        self._seq_id: int = 1
        self._initial_state_seen: bool = False
        self._last_gcode_state: str = "OFFLINE"
        self._pending_project: job_file.JobFile | None = None
        self._active_session: ActivePrintSession | None = None
        self._printer_sessions: dict[int, ActivePrintSession] = {}
        self._sessions: dict[int, ActivePrintSession] = self._printer_sessions
        self._printer_states: dict[int, dict[str, Any]] = {}
        self._hms_notified_keys: set[str] = set()
        self._deferred_finalizations: list[tuple[ActivePrintSession, str]] = []
        self._finalizing_tasks: set[asyncio.Task[Any]] = set()
        self._finalizing_print_ids: set[int] = set()
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self._inside_mqtt_lock: bool = False
        self._pending_offline_reattach_sec: float = 0.0
        self._ams_mapping_mono: float = 0.0
        self._ams_mapping_from_command: bool = False
        # A1 / P1 printers send only the CHANGED fields of a tray (e.g. just `remain` or just the colour). Keep the
        # last full raw dict per tray and merge, so a partial report never blanks the slot's material and colour.
        self._raw_trays: dict[str, dict[str, Any]] = {}
        self._last_rfid_sig: dict[tuple[int, int], str] = {}
        self._last_bambu_slot_sig: dict[tuple[int, int], str] = {}
        self._last_hum_logged: dict[int, tuple[float, float | None]] = {}
        self._last_broadcast_mono: float = 0.0
        self._last_orphan_reconcile_mono: float = 0.0

        # Runtime (motogodziny) tracking
        self._last_running_tick_mono: float | None = None
        self._unflushed_runtime_sec: float = 0.0
        self._runtime_printer_id: int | None = None

        # Bed cooldown & plate clearance state
        self._bed_cooldown_armed: bool = False
        self._bed_cooldown_target_c: float = 35.0
        self._bed_cooldown_target_override: float | None = None
        self._bed_cooldown_start_c: float = 0.0
        self._bed_cooldown_title: str = ""

        # Idle manual Load / Purge (stg_cur == 24) tracker outside active prints (v8.4.7)
        self._idle_load_active: bool = False
        self._idle_load_started_mono: float = 0.0
        self._idle_load_tray: tuple[int, int] | None = None
        self._idle_load_printer_id: int | None = None
        self._last_idle_load_deduct_mono: float = 0.0
        self._active_cool_fan_on: bool = False
        self._active_cool_aux_only: bool = False
        self._active_cool_started_mono: float | None = None
        self._active_cool_reconfirm_task: asyncio.Task | None = None
        self._active_cool_sweep_task: asyncio.Task | None = None
        self._active_cool_sweep_cfg: dict[str, float] | None = None
        self._ams_lite_unlock_watch: dict[str, Any] | None = None
        self._slot_overrides: dict[str, dict[str, Any]] = {}
        self._cleared_subtask: str = ""
        self.on_spools_updated_cb: Any = None

        # Cached notification preferences
        self._notif_prefs: dict[str, str] = {}
        self._prefs_loaded_mono: float = 0.0

        # Online / Offline tracking & staleness watchdog
        self._active_mqtt_mode: str = ""
        self._last_rx_mono: float = 0.0
        self._offline_since_mono: float | None = None
        self._had_confirmed_online: bool = False
        self._last_status_notif_mono: float = 0.0

        # Bambu Authorization Control (HMS_0500_0500_0001_0007) & Cloud-Safe write gate
        self._mqtt_auth_lock_notified: bool = False
        self._mqtt_cloud_safe_setting: str = "auto"

        self.state: dict[str, Any] = {
            "printer_id": None,
            "name": "Bambu Lab A1 Mini",
            "brand": "Bambu Lab",
            "driver_type": "bambu",
            "support_badge": "Verified",
            "port": 8883,
            "camera_url": "",
            "supports_ams": True,
            "supports_chamber_light": True,
            "mounted_spool_id": None,
            "bed_x": 180,
            "bed_y": 180,
            "bed_z": 180,
            "avg_watts": 95,
            "serial_number": "",
            "ip_address": "",
            "model": "A1 Mini",
            "ams_type": "ams_lite",
            "ams_count": 1,
            "ht_count": 0,
            "printer_spec": get_printer_spec("A1 Mini"),
            "firmware_version": "",
            "auth_locked_fw_suspected": False,
            "mqtt_write_blocked": False,
            "mqtt_write_blocked_source": "",
            "mqtt_write_blocked_cmd": "",
            "mqtt_write_blocked_at": None,
            "mqtt_cloud_safe_mode": "auto",
            "mqtt_allowed_commands": ["ledctrl", "pushall", "get_version"],
            # Extra printer report fields (v8.3.14): nozzle, SD card, timelapse, download %, speed %, error,
            # firmware update, MakerWorld ids, AI camera settings. Filled by _parse_printer_info().
            "printer_info": {},
            "job_settings": None,
            "connected": False,
            "printer_online": False,
            "broker_connected": False,
            "awaiting_report": False,
            "last_report_ms": None,
            "lan_connected": False,
            "cloud_mqtt_connected": False,
            "cloud_device_online": None,
            "cloud_session_expired": False,
            "cloud_session_error": "",
            "connection_mode": "disconnected",
            "last_message_at": None,
            "last_seen": None,
            "online_since": None,
            "offline_since": None,
            "lan_error": None,
            "wifi_signal": None,
            "gcode_state": "OFFLINE",
            "state_pl": STATE_EN["OFFLINE"],
            "stage_code": -1,
            "stage_pl": "Waiting for connection",
            "nozzle_temp": 0.0,
            "nozzle_target": 0.0,
            "nozzle_2_temp": None,
            "nozzle_2_target": 0.0,
            "dual_nozzle": False,
            "bed_temp": 0.0,
            "bed_target": 0.0,
            "chamber_temp": None,
            "chamber_target": 0.0,
            "progress_pct": 0,
            "remaining_minutes": 0,
            "current_layer": 0,
            "total_layers": 0,
            "filament_used_mm": 0.0,
            "filament_used_g": 0.0,
            "subtask_name": "",
            "gcode_file": "",
            "subtask_id": "",
            "task_id": "",
            "chamber_light": False,
            "speed_level": 2,
            "speed_label_pl": SPEED_LEVEL_EN[2],
            "cooling_fan_pct": 0,
            "heatbreak_fan_pct": 0,
            "aux_fan_pct": 0,
            "chamber_fan_pct": 0,
            "hms_alerts": [],
            "tray_now": None,
            "use_ams": None,
            "active_slot": None,
            "ams_trays": {},
            "ams_units_info": {},
            "ams_backup_groups": [],
            "ams_auto_switch": None,
            "ams_rfid_insert_read": None,
            "ams_rfid_startup_read": None,
            "ams_slot_overrides": {},
            "bed_cooldown_waiting": False,
            "bed_cooldown_target": 35.0,
            "bed_cooldown_start_temp": 0.0,
            "bed_cooldown_progress_pct": 0,
            "active_bed_cooling": False,
            "active_bed_sweep": False,
            "plate_cleared": False,
            "finish_ready_to_clear": False,
            "last_finished_title": "",
            "prints_since_pei_wash": 0,
            "skipped_objects_count": 0,
            "skipped_objects": {},
            "skipped_object_names": [],
            "skipped_snapshots": [],
        }

    def _sync_skipped_state(self, sess: ActivePrintSession | None) -> None:
        sk = dict(sess.skipped_objects) if (sess is not None and not sess.finalized) else {}
        snaps = [dict(s) for s in (getattr(sess, "skipped_snapshots", None) or [])] if (sess is not None and not sess.finalized) else []
        obj_map = getattr(getattr(sess, "gcode", None), "objects", None) or {}
        names = [str(obj_map.get(int(oid)) or f"#{oid}") for oid in sorted(sk.keys())]
        self.state["skipped_objects_count"] = len(sk)
        self.state["skipped_objects"] = {str(k): int(v) for k, v in sk.items()}
        self.state["skipped_object_names"] = names
        self.state["skipped_snapshots"] = snaps

    def _record_skipped_object(self, sess: ActivePrintSession, oid: int, skip_layer: int, skip_progress: float) -> bool:
        """Record a newly skipped object with its exact pre-skip anchor (`used_at_skip`, `skip_progress`, `saved_grams`)."""
        oid_i = int(oid)
        if oid_i in sess.skipped_objects:
            return False
        lay_i = max(0, int(skip_layer))
        pct_f = max(0.0, min(100.0, float(skip_progress or 0.0)))

        ga = getattr(sess, "gcode", None)
        parsed = getattr(sess, "parsed_3mf", None)
        orig_total_g = float(getattr(parsed, "total_grams", 0.0) or self.state.get("estimated_job_grams") or 0.0)
        live_g = float(self.state.get("filament_used_g") or 0.0)

        used_before = float(sess.max_used_so_far_g or 0.0)
        if live_g > 0.0:
            used_before = max(used_before, live_g)
        elif ga is not None and orig_total_g > 0.0 and lay_i > 0:
            tools_all = ga.tools()
            tot_mm = sum(ga.tool_total_mm(t) for t in tools_all)
            if tot_mm > 0.0:
                done_mm = sum(
                    ga.counted_mm(t, lay_i - 1, sess.skipped_objects)
                    + 0.5 * ga.counted_mm_in_layer(t, lay_i, sess.skipped_objects)
                    for t in tools_all
                )
                used_before = max(used_before, orig_total_g * min(1.0, done_mm / tot_mm))
        elif orig_total_g > 0.0:
            prev_saved = sum(max(0.0, float(s.get("saved_grams") or 0.0)) for s in (sess.skipped_snapshots or []))
            eff_before_g = max(0.0, orig_total_g - prev_saved)
            seg_used, _ = compute_segmented_used_g(eff_before_g, pct_f, sess.skipped_snapshots, used_before)
            used_before = max(used_before, seg_used)

        sess.skipped_objects[oid_i] = lay_i

        obj_saved_g = 0.0
        if ga is not None and orig_total_g > 0.0:
            tools_all = ga.tools()
            tot_mm = sum(ga.tool_total_mm(t) for t in tools_all)
            if tot_mm > 0.0:
                rem_mm = sum(ga.object_remaining_mm(oid_i, lay_i, t) for t in tools_all)
                obj_saved_g = round(orig_total_g * min(1.0, max(0.0, rem_mm) / tot_mm), 2)

        if not any(int(s.get("object_id", -1)) == oid_i for s in sess.skipped_snapshots):
            sess.skipped_snapshots.append(
                {
                    "object_id": oid_i,
                    "skip_layer": lay_i,
                    "skip_progress": round(pct_f, 2),
                    "used_at_skip": round(max(0.0, used_before), 2),
                    "saved_grams": round(max(0.0, obj_saved_g), 2),
                }
            )
        sess.max_used_so_far_g = max(float(sess.max_used_so_far_g or 0.0), used_before)
        return True

    def _backfill_skipped_snapshots(self, sess: ActivePrintSession) -> None:
        """Backfill `saved_grams` on recorded skip snapshots once 3MF G-code analysis becomes available."""
        ga = getattr(sess, "gcode", None)
        parsed = getattr(sess, "parsed_3mf", None)
        if ga is None or not sess.skipped_objects:
            return
        orig_total_g = float(getattr(parsed, "total_grams", 0.0) or self.state.get("estimated_job_grams") or 0.0)
        if orig_total_g <= 0.0:
            return
        tools_all = ga.tools()
        tot_mm = sum(ga.tool_total_mm(t) for t in tools_all)
        if tot_mm <= 0.0:
            return
        by_oid = {int(s["object_id"]): s for s in sess.skipped_snapshots if isinstance(s, dict) and "object_id" in s}
        for oid, skip_lay in sess.skipped_objects.items():
            rem_mm = sum(ga.object_remaining_mm(int(oid), int(skip_lay), t) for t in tools_all)
            saved_g = round(orig_total_g * min(1.0, max(0.0, rem_mm) / tot_mm), 2)
            if int(oid) in by_oid:
                if float(by_oid[int(oid)].get("saved_grams") or 0.0) <= 0.0 and saved_g > 0.0:
                    by_oid[int(oid)]["saved_grams"] = saved_g
            else:
                done_mm = sum(
                    ga.counted_mm(t, max(0, int(skip_lay) - 1), {k: v for k, v in sess.skipped_objects.items() if k != oid})
                    for t in tools_all
                )
                est_pct = round(min(100.0, (int(skip_lay) / max(1, int(ga.total_layers or 1))) * 100.0), 2)
                sess.skipped_snapshots.append(
                    {
                        "object_id": int(oid),
                        "skip_layer": int(skip_lay),
                        "skip_progress": est_pct,
                        "used_at_skip": round(orig_total_g * min(1.0, done_mm / tot_mm), 2),
                        "saved_grams": saved_g,
                    }
                )

    async def _save_skipped_objects(self, sess: ActivePrintSession) -> None:
        self._sync_skipped_state(sess)
        payload = {
            "print_db_id": sess.print_db_id,
            "printer_id": self.state.get("printer_id"),
            "subtask": _norm_title(sess.subtask_name) or _norm_title(sess.gcode_file),
            "skipped": {str(k): int(v) for k, v in sess.skipped_objects.items()},
            "snapshots": [dict(s) for s in (sess.skipped_snapshots or [])],
            "mass_basis": "plan-or-telemetry",
            "max_used_so_far_g": round(max(0.0, float(sess.max_used_so_far_g or 0.0)), 2),
            "max_used_by_spool": {
                str(k): round(max(0.0, float(v)), 2) for k, v in (sess.max_used_by_spool or {}).items()
            },
        }
        try:
            conn = await get_db()
            try:
                await set_setting(conn, "active_skipped_objects_json", json.dumps(payload))
                await conn.commit()
            finally:
                await conn.close()
        except Exception as exc:
            logger.debug("Failed to persist skipped_objects: %s", exc)

    async def _load_skipped_state(
        self, print_db_id: int | None, subtask: str
    ) -> tuple[dict[int, int], list[dict[str, Any]], float, dict[str, float]]:
        try:
            conn = await get_db()
            try:
                settings = await get_all_settings(conn)
            finally:
                await conn.close()
            raw = str(settings.get("active_skipped_objects_json") or "").strip()
            if not raw:
                return {}, [], 0.0, {}
            data = json.loads(raw)
            if not isinstance(data, dict):
                return {}, [], 0.0, {}
            same_id = print_db_id is not None and data.get("print_db_id") == print_db_id
            cur_sub = _norm_title(subtask)
            saved_sub = str(data.get("subtask") or "")
            same_job = (
                (print_db_id is None or data.get("print_db_id") is None)
                and data.get("printer_id") == self.state.get("printer_id")
                and bool(cur_sub)
                and cur_sub == saved_sub
            )
            if not (same_id or same_job):
                return {}, [], 0.0, {}
            sk_raw = data.get("skipped") or {}
            out: dict[int, int] = {}
            for k, v in sk_raw.items():
                try:
                    out[int(k)] = max(0, int(v))
                except (ValueError, TypeError):
                    continue
            snaps_out: list[dict[str, Any]] = []
            for s in (data.get("snapshots") or []):
                if not isinstance(s, dict) or "object_id" not in s:
                    continue
                try:
                    snaps_out.append(
                        {
                            "object_id": int(s["object_id"]),
                            "skip_layer": max(0, int(s.get("skip_layer", out.get(int(s["object_id"]), 0)))),
                            "skip_progress": max(0.0, min(100.0, float(s.get("skip_progress", 0.0)))),
                            "used_at_skip": max(0.0, float(s.get("used_at_skip", 0.0))),
                            "saved_grams": max(0.0, float(s.get("saved_grams", 0.0))),
                        }
                    )
                except (ValueError, TypeError):
                    continue
            # Older versions included a time-only estimate in these high-water marks.
            # Keep skip events, but never debit an unverified estimate after an upgrade.
            if data.get("mass_basis") != "plan-or-telemetry":
                for snap in snaps_out:
                    snap["used_at_skip"] = 0.0
                return out, snaps_out, 0.0, {}
            max_used = max(0.0, float(data.get("max_used_so_far_g") or 0.0))
            by_sp: dict[str, float] = {}
            for sk_k, sk_v in (data.get("max_used_by_spool") or {}).items():
                try:
                    by_sp[str(sk_k)] = max(0.0, float(sk_v))
                except (ValueError, TypeError):
                    continue
            return out, snaps_out, max_used, by_sp
        except Exception as exc:
            logger.debug("Failed to load persisted skipped_objects: %s", exc)
            return {}, [], 0.0, {}

    async def _load_skipped_objects(self, print_db_id: int | None, subtask: str) -> dict[int, int]:
        sk, _snaps, _max_u, _by_sp = await self._load_skipped_state(print_db_id, subtask)
        return sk

    async def _clear_skipped_objects(self) -> None:
        self.state["skipped_objects_count"] = 0
        self.state["skipped_objects"] = {}
        self.state["skipped_object_names"] = []
        self.state["skipped_snapshots"] = []
        try:
            conn = await get_db()
            try:
                await set_setting(conn, "active_skipped_objects_json", "")
                await conn.commit()
            finally:
                await conn.close()
        except Exception as exc:
            logger.debug("Failed to clear skipped_objects: %s", exc)

    @property
    def _mqtt_payload_lock(self) -> asyncio.Lock:
        loop_id = id(asyncio.get_running_loop())
        lk = self._mqtt_payload_locks.get(loop_id)
        if lk is None:
            lk = asyncio.Lock()
            self._mqtt_payload_locks[loop_id] = lk
        return lk

    def _is_pl(self) -> bool:
        return str((self._notif_prefs or {}).get("language") or "en").strip().lower() == "pl"

    def _state_label(self, code: str) -> str:
        tbl = STATE_PL if self._is_pl() else STATE_EN
        return tbl.get(code, code)

    def _stage_label(self, stg: int, fallback_gstate: str = "IDLE") -> str:
        tbl = STAGE_PL if self._is_pl() else STAGE_EN
        return tbl.get(stg, self._state_label(fallback_gstate))

    def _speed_label(self, lvl: int) -> str:
        tbl = SPEED_LEVEL_PL if self._is_pl() else SPEED_LEVEL_EN
        return tbl.get(lvl, tbl[2])

    def supports_chamber_light(self) -> bool:
        return bool(self.state.get("supports_chamber_light", True))

    def _printer_label(self) -> str:
        return str(self.state.get("name") or self.state.get("model") or "3D Printer")

    def get_active_session(self, printer_id: int | None = None) -> ActivePrintSession | None:
        """Return active print session for `printer_id` (or currently active printer when None)."""
        if printer_id is None:
            return self._active_session
        pid = int(printer_id)
        if self._active_session is not None and self._active_session.printer_id == pid and not self._active_session.finalized:
            return self._active_session
        sess = self._printer_sessions.get(pid)
        if sess is not None and not sess.finalized:
            return sess
        return None

    def all_active_sessions(self) -> list[ActivePrintSession]:
        """Return all non-finalized active print sessions across the multi-printer farm."""
        out: list[ActivePrintSession] = []
        seen_ids: set[int] = set()
        # A restore worker may read these while the user is switching printers.
        current = self._active_session
        if current is not None and not current.finalized:
            out.append(current)
            seen_ids.add(id(current))
        for sess in tuple(self._printer_sessions.values()):
            if sess is not None and not sess.finalized and id(sess) not in seen_ids:
                out.append(sess)
                seen_ids.add(id(sess))
        return out

    def has_unsettled_prints(self) -> bool:
        """A lost link or a profile change can hide a job that still owns database rows."""
        return bool(self._finalizing_print_ids or self._deferred_finalizations or self.all_active_sessions())

    def _apply_printer_row_to_state(self, printer: Any, material_hint: str = "PLA") -> dict[str, Any]:
        keys = printer.keys() if hasattr(printer, "keys") else printer
        new_id = int(printer["id"])
        prev_id = self.state.get("printer_id")
        if prev_id is not None and prev_id != new_id:
            # Flush any accumulated runtime seconds to the PREVIOUS printer before switching
            flush_pid = self._runtime_printer_id or int(prev_id)
            sec_to_flush = int(self._unflushed_runtime_sec)
            self._unflushed_runtime_sec = 0.0
            if sec_to_flush > 0:
                try:
                    running_loop = asyncio.get_running_loop()
                    running_loop.create_task(self._flush_runtime_seconds(flush_pid, explicit_seconds=sec_to_flush))
                except RuntimeError as exc:
                    logger.debug("Runtime flush loop unavailable on switch: %s", exc)
            self._last_running_tick_mono = None

            # Preserve Printer A's active session in _printer_sessions so switching printers in a farm
            # never drops running print tracking or zeros filament deduction!
            prev_sess = self._active_session
            if prev_sess is not None and not prev_sess.finalized:
                prev_pid = int(prev_sess.printer_id if prev_sess.printer_id is not None else prev_id)
                self._printer_sessions[prev_pid] = prev_sess
            self._printer_states[int(prev_id)] = dict(self.state)

            restored_sess = self._printer_sessions.get(new_id)
            if restored_sess is not None and not restored_sess.finalized:
                self._active_session = restored_sess
            else:
                self._active_session = None
            self._initial_state_seen = False
            self._last_gcode_state = "OFFLINE"
            self._pending_project = None
            self._last_rfid_sig.clear()
            self._last_bambu_slot_sig.clear()
            self._raw_trays.clear()
            self._last_hum_logged.clear()
            self.state.pop("ams_mapping", None)
            self._ams_mapping_mono = 0.0
            self._ams_mapping_from_command = False
            self.state["printer_info"] = {}
            self._bed_cooldown_armed = False
            self._bed_cooldown_target_override = None
            self._bed_cooldown_title = ""
            self._cancel_active_cool_reconfirm()
            self._cancel_active_cool_sweep()
            self._active_cool_fan_on = False
            self._active_cool_aux_only = False
            self._active_cool_started_mono = None
            self._active_cool_sweep_cfg = None
            self._ams_lite_unlock_watch = None
            self._pending_offline_reattach_sec = 0.0
            self.state["ams_lite_unlock"] = None
            self.state["skipped_snapshots"] = []
            self.state["bed_cooldown_waiting"] = False
            self.state["active_bed_cooling"] = False
            self.state["active_bed_sweep"] = False
            self._cleared_subtask = ""
            self._active_mqtt_mode = ""
            self._last_rx_mono = 0.0
            self._offline_since_mono = None
            self._had_confirmed_online = False
            self._mqtt_auth_lock_notified = False
            self.state.update(
                {
                    "connected": False,
                    "printer_online": False,
                    "broker_connected": False,
                    "awaiting_report": False,
                    "last_report_ms": None,
                    "lan_connected": False,
                    "cloud_mqtt_connected": False,
                    "cloud_device_online": None,
                    "connection_mode": "disconnected",
                    "last_message_at": None,
                    "last_seen": None,
                    "online_since": None,
                    "offline_since": None,
                    "lan_error": None,
                    "wifi_signal": None,
                    "gcode_state": "OFFLINE",
                    "state_pl": self._state_label("OFFLINE"),
                    "stage_code": -1,
                    "stage_pl": "Przełączanie drukarki…" if self._is_pl() else "Switching active printer…",
                    "nozzle_temp": 0.0,
                    "nozzle_target": 0.0,
                    "nozzle_2_temp": None,
                    "nozzle_2_target": 0.0,
                    "bed_temp": 0.0,
                    "bed_target": 0.0,
                    "chamber_temp": None,
                    "chamber_target": 0.0,
                    "progress_pct": 0,
                    "remaining_minutes": 0,
                    "current_layer": 0,
                    "total_layers": 0,
                    "filament_used_mm": 0.0,
                    "filament_used_g": 0.0,
                    "subtask_name": "",
                    "gcode_file": "",
                    "subtask_id": "",
                    "task_id": "",
                    "chamber_light": False,
                    "speed_level": 2,
                    "speed_label_pl": self._speed_label(2),
                    "cooling_fan_pct": 0,
                    "heatbreak_fan_pct": 0,
                    "aux_fan_pct": 0,
                    "chamber_fan_pct": 0,
                    "hms_alerts": [],
                    "tray_now": None,
                    "use_ams": None,
                    "active_slot": None,
                    "ams_trays": {},
                    "ams_units_info": {},
                    "bed_cooldown_waiting": False,
                    "active_bed_cooling": False,
                    "active_bed_sweep": False,
                    "plate_cleared": False,
                    "finish_ready_to_clear": False,
                    "last_finished_title": "",
                    "job_settings": None,
                    "skipped_objects": {},
                    "skipped_objects_count": 0,
                    "skipped_object_names": [],
                    "firmware_version": "",
                    "auth_locked_fw_suspected": False,
                    "mqtt_write_blocked": False,
                    "mqtt_write_blocked_source": "",
                    "mqtt_write_blocked_cmd": "",
                    "mqtt_write_blocked_at": None,
                    "ams_backup_groups": [],
                    "ams_auto_switch": None,
                    "ams_rfid_insert_read": None,
                    "ams_rfid_startup_read": None,
                }
            )

        drv_type = normalize_driver_type(printer["driver_type"] if ("driver_type" in keys and printer["driver_type"]) else "bambu")
        badge = get_driver_badge(drv_type)
        raw_model = str(printer["model"] if ("model" in keys and printer["model"]) else ("A1 Mini" if drv_type == "bambu" else "Klipper")).strip()
        preset = get_printer_preset_by_model(raw_model)

        if drv_type == "bambu":
            spec = dict(get_printer_spec(raw_model))
            model_name = spec["model"]
            brand = str((printer["brand"] if "brand" in keys else "") or "Bambu Lab").strip() or "Bambu Lab"
        else:
            base_spec = dict(get_printer_spec("A1 Mini"))
            model_name = preset["name"] if preset else raw_model
            brand = str((printer["brand"] if "brand" in keys else "") or (preset["brand"] if preset else drv_type.title())).strip()
            spec = {
                **base_spec,
                "code": preset["model_code"] if preset else raw_model,
                "model": model_name,
                "series": brand,
                "default_ams_type": "none",
                "enclosed": False,
                "chamber_sensor": False,
                "chamber_heater": False,
                "dual_nozzle": False,
                "camera_protocol": "http",
            }

        bx = int((printer["bed_x"] if ("bed_x" in keys and printer["bed_x"]) else 0) or (preset["bed_x"] if preset else 0) or spec.get("bed_x") or 220)
        by = int((printer["bed_y"] if ("bed_y" in keys and printer["bed_y"]) else 0) or (preset["bed_y"] if preset else 0) or spec.get("bed_y") or 220)
        bz = int((printer["bed_z"] if ("bed_z" in keys and printer["bed_z"]) else 0) or (preset["bed_z"] if preset else 0) or spec.get("bed_z") or 250)
        watts = int((printer["avg_watts"] if ("avg_watts" in keys and printer["avg_watts"]) else 0) or (preset["avg_watts"] if preset else 0) or 120)
        spec["bed_x"] = bx
        spec["bed_y"] = by
        spec["bed_z"] = bz
        spec["driver_type"] = drv_type
        spec["support_badge"] = badge
        spec["brand"] = brand

        ams_type = (
            printer["ams_type"]
            if ("ams_type" in keys and printer["ams_type"])
            else ("none" if drv_type != "bambu" else spec.get("default_ams_type", "ams_lite"))
        )
        if drv_type != "bambu":
            ams_type = "none"
        ams_count = int(printer["ams_count"]) if ("ams_count" in keys and printer["ams_count"] is not None) else (1 if drv_type == "bambu" else 0)
        ht_count = int(printer["ht_count"]) if ("ht_count" in keys and printer["ht_count"] is not None) else 0
        ip = str(printer["ip_address"] or "").strip()
        access_code = str(printer["access_code"] or "").strip()
        api_key = str(printer["api_key"] or "").strip() if "api_key" in keys else ""
        cam_url = str(printer["camera_url"] or "").strip() if "camera_url" in keys else ""
        port_val = int(printer["port"] or 0) if ("port" in keys and printer["port"] is not None) else 0
        mounted_id = int(printer["mounted_spool_id"]) if ("mounted_spool_id" in keys and printer["mounted_spool_id"] is not None) else None

        self.state["printer_id"] = new_id
        self._runtime_printer_id = new_id
        self._refresh_active_slot_overrides_state()
        if self._active_session is not None and not self._active_session.finalized:
            self._sync_skipped_state(self._active_session)
        try:
            pei_map_raw = (self._notif_prefs or {}).get("pei_wash_by_printer_json") or ""
            if pei_map_raw:
                pei_map = json.loads(pei_map_raw)
                if isinstance(pei_map, dict) and str(new_id) in pei_map:
                    entry_pei = pei_map[str(new_id)]
                    if isinstance(entry_pei, dict):
                        self.state["prints_since_pei_wash"] = max(0, int(entry_pei.get("total") or 0))
        except Exception as exc:
            logger.debug("Could not restore per-printer PEI wash count: %s", exc)
        self.state["name"] = printer["name"] or (f"Bambu Lab {model_name}" if drv_type == "bambu" else model_name)
        self.state["brand"] = brand
        self.state["driver_type"] = drv_type
        self.state["support_badge"] = badge
        self.state["port"] = port_val or (8883 if drv_type == "bambu" else (7125 if drv_type == "moonraker" else 80))
        self.state["camera_url"] = cam_url
        self.state["supports_ams"] = bool(drv_type == "bambu" and ams_type != "none")
        self.state["supports_chamber_light"] = bool(drv_type == "bambu")
        self.state["mounted_spool_id"] = mounted_id
        self.state["bed_x"] = bx
        self.state["bed_y"] = by
        self.state["bed_z"] = bz
        self.state["avg_watts"] = watts
        self.state["lan_only"] = bool(printer["lan_only"]) if "lan_only" in printer.keys() and printer["lan_only"] is not None else None
        self.state["serial_number"] = str(printer["serial_number"] or "").strip()
        self.state["ip_address"] = ip
        self.state["model"] = model_name
        self.state["ams_type"] = ams_type
        self.state["ams_count"] = ams_count
        self.state["ht_count"] = ht_count
        self.state["printer_spec"] = spec
        self.state["dual_nozzle"] = bool(spec.get("dual_nozzle", False))

        self._active_driver = create_printer_driver(
            driver_type=drv_type,
            ip_address=ip,
            port=port_val,
            api_key=api_key,
            access_code=access_code,
            serial_number=self.state["serial_number"],
            camera_url=cam_url,
            model_code=raw_model,
            material_hint=material_hint,
            hub=self,
        )
        return spec

    async def reload_active_printer_meta(self) -> None:
        conn = await get_db()
        mat_hint = "PLA"
        raw_overrides = ""
        try:
            cur = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
            printer = await cur.fetchone()
            cur_ov = await conn.execute("SELECT value FROM settings WHERE key = 'ams_slot_overrides' LIMIT 1")
            ov_row = await cur_ov.fetchone()
            if ov_row and ov_row["value"]:
                raw_overrides = str(ov_row["value"])
            if printer:
                p_keys = printer.keys()
                msid = printer["mounted_spool_id"] if "mounted_spool_id" in p_keys else None
                if msid:
                    cur_s = await conn.execute("SELECT material FROM spools WHERE id = ?", (int(msid),))
                    srow = await cur_s.fetchone()
                    if srow and srow["material"]:
                        mat_hint = str(srow["material"])
        finally:
            await conn.close()
        self._load_slot_overrides_from_raw(raw_overrides)
        if printer:
            async with self._mqtt_payload_lock:
                prev_id = self.state.get("printer_id")
                if prev_id is not None and int(printer["id"]) != int(prev_id):
                    await self._flush_runtime_seconds(self._runtime_printer_id or int(prev_id))
                self._apply_printer_row_to_state(printer, material_hint=mat_hint)

    def register_ws(self, ws: Any) -> None:
        self._ws_clients.add(ws)

    def unregister_ws(self, ws: Any) -> None:
        self._ws_clients.discard(ws)

    async def broadcast_raw(self, obj: dict[str, Any]) -> None:
        if not self._ws_clients:
            return
        payload = json.dumps(obj, ensure_ascii=False)
        stale = []
        for ws in list(self._ws_clients):
            try:
                await ws.send_text(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._ws_clients.discard(ws)

    async def broadcast(self, event_type: str = "state") -> None:
        await self.broadcast_raw({"type": event_type, "printer": self.state})

    async def refresh_prefs(self) -> dict[str, str]:
        conn = await get_db()
        try:
            self._notif_prefs = await get_all_settings(conn)
            self._prefs_loaded_mono = time.monotonic()
            target_c = _safe_float_pref(self._notif_prefs, "bed_cooled_temp_c", 35.0)
            eff_target_c = self._bed_cooldown_target_override if self._bed_cooldown_target_override is not None else target_c
            self._bed_cooldown_target_c = eff_target_c
            self.state["bed_cooldown_target"] = eff_target_c
            self.state["prints_since_pei_wash"] = max(
                0, int(_safe_float_pref(self._notif_prefs, "prints_since_pei_wash", 0.0))
            )
            cs_mode = str(self._notif_prefs.get("bambu_mqtt_cloud_safe_mode") or "auto").strip().lower()
            if cs_mode not in ("auto", "on", "off"):
                cs_mode = "auto"
            self._mqtt_cloud_safe_setting = cs_mode
            self.state["mqtt_cloud_safe_mode"] = cs_mode
            gstate = str(self.state.get("gcode_state") or "OFFLINE").upper()
            self.state["state_pl"] = self._state_label(gstate)
            self.state["speed_label_pl"] = self._speed_label(int(self.state.get("speed_level") or 2))
            if gstate == "OFFLINE":
                self.state["stage_pl"] = "Oczekiwanie na połączenie" if self._is_pl() else "Waiting for connection"
            elif gstate == "IDLE":
                self.state["stage_pl"] = "Gotowa do druku" if self._is_pl() else "Ready to print"
            else:
                self.state["stage_pl"] = self._stage_label(int(self.state.get("stage_code") or -1), gstate)
            return self._notif_prefs
        finally:
            await conn.close()

    async def _get_prefs(self) -> dict[str, str]:
        if not self._notif_prefs or (time.monotonic() - self._prefs_loaded_mono > 30.0):
            await self.refresh_prefs()
        return self._notif_prefs

    # --- Bambu Authorization Control (HMS_0500_0500_0001_0007) & Cloud-Safe Mode ---

    def is_mqtt_write_restricted(self) -> bool:
        """True when unsigned Bambu MQTT write commands should be suppressed to prevent
        HMS_0500_0500_0001_0007 popups on locked Cloud-mode firmware.
        Whitelisted commands (`ledctrl`, `pushall`, `get_version`) remain 100% allowed."""
        if str(self.state.get("driver_type") or "bambu").lower() != "bambu":
            return False
        mode = str(getattr(self, "_mqtt_cloud_safe_setting", "auto") or "auto").strip().lower()
        if mode == "on":
            return True
        if mode == "off":
            return False
        return bool(self.state.get("mqtt_write_blocked"))

    def get_mqtt_capabilities(self) -> dict[str, Any]:
        restricted = self.is_mqtt_write_restricted()
        fw = str(self.state.get("firmware_version") or "")
        model = str(self.state.get("model") or "")
        suspected = is_bambu_auth_locked_firmware(model, fw)
        self.state["auth_locked_fw_suspected"] = suspected
        return {
            "driver_type": str(self.state.get("driver_type") or "bambu").lower(),
            "model": model,
            "firmware_version": fw,
            "auth_locked_fw_suspected": suspected,
            "mqtt_write_blocked": bool(self.state.get("mqtt_write_blocked")),
            "mqtt_write_blocked_source": str(self.state.get("mqtt_write_blocked_source") or ""),
            "mqtt_write_blocked_cmd": str(self.state.get("mqtt_write_blocked_cmd") or ""),
            "mqtt_write_blocked_at": self.state.get("mqtt_write_blocked_at"),
            "mqtt_cloud_safe_mode": str(self.state.get("mqtt_cloud_safe_mode") or "auto"),
            "mqtt_write_restricted": restricted,
            "ledctrl_allowed": True,
            "telemetry_allowed": True,
            "ftps_allowed": True,
            "camera_allowed": True,
            "write_commands_allowed": not restricted,
            "bambu_connect_supported": True,
        }

    async def mark_mqtt_write_blocked(self, source: str, cmd: str = "") -> None:
        """Record live detection of Bambu Authorization Control (HMS_0500_0500_0001_0007)."""
        already = bool(self.state.get("mqtt_write_blocked"))
        self.state["mqtt_write_blocked"] = True
        self.state["mqtt_write_blocked_source"] = str(source or "hms_0500_0500_0001_0007")
        if cmd:
            self.state["mqtt_write_blocked_cmd"] = str(cmd)
        if not self.state.get("mqtt_write_blocked_at"):
            self.state["mqtt_write_blocked_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        if not self._mqtt_auth_lock_notified:
            self._mqtt_auth_lock_notified = True
            is_pl = self._is_pl()
            try:
                await emit_notification(
                    category="info",
                    severity="warning",
                    title=(
                        "🛡️ Tryb Cloud-Safe aktywny (Bambu Authorization Control)"
                        if is_pl
                        else "🛡️ Cloud-Safe Mode Active (Bambu Authorization Control)"
                    ),
                    body=(
                        "Drukarka odrzuciła komendę zapisu MQTT (HMS 0500_0500_0001_0007). "
                        "SpoolPilot automatycznie wstrzymał blokowane komendy, aby uniknąć komunikatów błędu — "
                        "Światło LED (ledctrl), Telemetria, Kamera, FTPS, Licznik gramów, Spool-Finisher 3MF "
                        "i Podajnik z suszarki (tryb programowy) działają dalej bez przeszkód."
                        if is_pl
                        else "Printer rejected an unsigned MQTT write command (HMS 0500_0500_0001_0007). "
                        "SpoolPilot automatically suppressed blocked writes to stop printer popups — "
                        "Chamber LED (ledctrl), Telemetry, Camera, FTPS, Gram Tracking, Spool-Finisher 3MF, "
                        "and Dryer Feed Bypass (software mode) continue working seamlessly."
                    ),
                    broadcast_ws_cb=self.broadcast_raw,
                )
            except Exception as exc:
                logger.debug("Auth-lock notification skipped: %s", exc)
        if not already:
            logger.warning(
                "Bambu Authorization Control detected (%s, cmd=%s) — switching to Cloud-Safe MQTT write gate (ledctrl stays allowed).",
                source,
                cmd or "-",
            )
        await self.broadcast("state")

    async def clear_mqtt_write_blocked(self) -> None:
        self.state["mqtt_write_blocked"] = False
        self.state["mqtt_write_blocked_source"] = ""
        self.state["mqtt_write_blocked_cmd"] = ""
        self.state["mqtt_write_blocked_at"] = None
        self._mqtt_auth_lock_notified = False
        await self.broadcast("state")

    async def set_mqtt_cloud_safe_mode(self, mode: str, clear_block: bool = False) -> dict[str, Any]:
        norm = str(mode or "auto").strip().lower()
        if norm not in ("auto", "on", "off"):
            norm = "auto"
        conn = await get_db()
        try:
            await set_setting(conn, "bambu_mqtt_cloud_safe_mode", norm)
            await conn.commit()
        finally:
            await conn.close()
        self._mqtt_cloud_safe_setting = norm
        self._notif_prefs["bambu_mqtt_cloud_safe_mode"] = norm
        self.state["mqtt_cloud_safe_mode"] = norm
        if clear_block or norm == "off":
            self.state["mqtt_write_blocked"] = False
            self.state["mqtt_write_blocked_source"] = ""
            self.state["mqtt_write_blocked_cmd"] = ""
            self.state["mqtt_write_blocked_at"] = None
            self._mqtt_auth_lock_notified = False
        await self.broadcast("state")
        return self.get_mqtt_capabilities()

    SWEEP_STEP_INTERVAL_SEC: float = 4.0

    def _cancel_active_cool_reconfirm(self) -> None:
        task = getattr(self, "_active_cool_reconfirm_task", None)
        if task is not None and not task.done():
            task.cancel()
        self._active_cool_reconfirm_task = None

    def _cancel_active_cool_sweep(self) -> None:
        task = getattr(self, "_active_cool_sweep_task", None)
        if task is not None and not task.done():
            task.cancel()
        self._active_cool_sweep_task = None

    def _is_enclosed_bambu(self) -> bool:
        model = str(self.state.get("model") or "").strip()
        if not model:
            return False
        low = model.lower()
        if "p1p" in low:
            return False
        spec = get_printer_spec(model)
        if spec and "enclosed" in spec:
            return bool(spec.get("enclosed"))
        return any(k in low for k in ("x1", "p1s", "p2", "h2"))

    def _is_corexy_bambu(self) -> bool:
        model = str(self.state.get("model") or "").strip()
        if not model:
            return False
        spec = get_printer_spec(model)
        if spec and spec.get("kinematics"):
            return str(spec.get("kinematics")).lower() == "corexy"
        low = model.lower()
        return any(k in low for k in ("x1", "p1", "p2", "h2"))

    def _bed_xy_bounds(self) -> tuple[float, float, float]:
        """Returns safe (bed_min, bed_max, max_z) for the active printer."""
        drv = str(self.state.get("driver_type") or "bambu").lower()
        model = str(self.state.get("model") or "").lower()
        if drv != "bambu":
            bx = float(self.state.get("bed_x") or 220.0)
            by = float(self.state.get("bed_y") or 220.0)
            bz = float(self.state.get("bed_z") or 250.0)
            return 15.0, max(40.0, min(bx, by) - 15.0), max(50.0, bz)
        if "h2" in model:
            return 15.0, 305.0, 325.0
        if any(k in model for k in ("x1", "p1", "p2")):
            return 15.0, 241.0, 250.0
        if "a1" in model and "mini" not in model and "a1m" not in model:
            return 15.0, 241.0, 256.0
        if "mini" in model or "a1m" in model:
            return 15.0, 165.0, 180.0
        bx = float(self.state.get("bed_x") or 0.0)
        by = float(self.state.get("bed_y") or 0.0)
        bz = float(self.state.get("bed_z") or 0.0)
        if bx > 40.0 and by > 40.0 and bz > 40.0:
            return 15.0, max(40.0, min(bx, by) - 15.0), bz
        return 15.0, 165.0, 180.0

    def _bed_xy_bounds_4(self) -> tuple[float, float, float, float, float]:
        """Returns asymmetric safe (min_x, max_x, min_y, max_y, max_z) for the active printer."""
        model = str(self.state.get("model") or "").lower()
        drv = str(self.state.get("driver_type") or "bambu").lower()
        if drv == "bambu" and "h2" in model:
            return 15.0, 335.0, 15.0, 305.0, 325.0
        bmin, bmax, max_z = self._bed_xy_bounds()
        bx = float(self.state.get("bed_x") or 0.0)
        by = float(self.state.get("bed_y") or 0.0)
        if drv != "bambu" and bx > 40.0 and by > 40.0:
            return bmin, max(40.0, bx - 15.0), bmin, max(40.0, by - 15.0), max_z
        return bmin, bmax, bmin, bmax, max_z

    def _build_sweep_waypoints(self, sweep: dict[str, float]) -> list[tuple[float, float]]:
        """Builds a smooth 9-point inset-ring XY loop over the printed model (clamped inside bed bounds).
        Never includes Z coordinates so the head stays safely locked at +10 mm above the tallest layer."""
        min_x, max_x, min_y, max_y, _max_z = self._bed_xy_bounds_4()

        def _cl_x(v: Any, fallback: float) -> float:
            try:
                fv = float(v)
                if not math.isfinite(fv):
                    fv = fallback
            except (TypeError, ValueError):
                fv = fallback
            return round(max(min_x, min(max_x, fv)), 1)

        def _cl_y(v: Any, fallback: float) -> float:
            try:
                fv = float(v)
                if not math.isfinite(fv):
                    fv = fallback
            except (TypeError, ValueError):
                fv = fallback
            return round(max(min_y, min(max_y, fv)), 1)

        def_x = (min_x + max_x) / 2.0
        def_y = (min_y + max_y) / 2.0
        x_mid = _cl_x(sweep.get("xmid", def_x), def_x)
        y_mid = _cl_y(sweep.get("ymid", def_y), def_y)
        x_min = _cl_x(sweep.get("xmin", x_mid), x_mid)
        x_max = _cl_x(sweep.get("xmax", x_mid), x_mid)
        y_min = _cl_y(sweep.get("ymin", y_mid), y_mid)
        y_max = _cl_y(sweep.get("ymax", y_mid), y_mid)
        if x_min > x_max:
            x_min, x_max = x_max, x_min
        if y_min > y_max:
            y_min, y_max = y_max, y_min
        # Ensure tiny parts (<16 mm wide) still get a gentle +-12 mm micro-sweep across the part & PEI bed
        if (x_max - x_min) < 16.0:
            x_min = _cl_x(x_mid - 12.0, min_x)
            x_max = _cl_x(x_mid + 12.0, max_x)
        if (y_max - y_min) < 16.0:
            y_min = _cl_y(y_mid - 12.0, min_y)
            y_max = _cl_y(y_mid + 12.0, max_y)

        ring = [
            (x_mid, y_min),
            (x_max, y_min),
            (x_max, y_mid),
            (x_max, y_max),
            (x_mid, y_max),
            (x_min, y_max),
            (x_min, y_mid),
            (x_min, y_min),
            (x_mid, y_mid),
        ]
        dedup: list[tuple[float, float]] = []
        for pt in ring:
            if not dedup or dedup[-1] != pt:
                dedup.append(pt)
        return dedup or [(x_mid, y_mid)]

    async def _run_active_cool_sweep_loop(self, sweep: dict[str, float]) -> None:
        """Continuously glides the part-cooling fan +10 mm over the model in X/Y only (`F900`)
        until `bed_temp <= target_c`, timeout, cancel, or a new print starts. NEVER moves Z!"""
        waypoints = self._build_sweep_waypoints(sweep)
        min_x, max_x, min_y, max_y, max_z = self._bed_xy_bounds_4()
        idx = 0
        try:
            # Hybrid Dual-Mode: if G-code timed cooling already parked the head off-bed, safely lift to ZUP FIRST,
            # move to (XMID, YMID), then descend to ZHOVER (+10 mm above model) before gentle XY sweeping!
            zhover_val = sweep.get("zhover")
            zup_val = sweep.get("zup")
            if zhover_val is not None and zup_val is not None:
                try:
                    raw_xh = float(zhover_val)
                except (TypeError, ValueError):
                    raw_xh = 25.0
                try:
                    raw_zu = float(zup_val)
                except (TypeError, ValueError):
                    raw_zu = max_z
                try:
                    raw_xm = float(sweep.get("xmid", waypoints[0][0]))
                except (TypeError, ValueError):
                    raw_xm = waypoints[0][0]
                try:
                    raw_ym = float(sweep.get("ymid", waypoints[0][1]))
                except (TypeError, ValueError):
                    raw_ym = waypoints[0][1]

                safe_zhover = max(10.0, min(max_z, raw_xh if math.isfinite(raw_xh) else 25.0))
                safe_zup = max(safe_zhover, min(max_z, raw_zu if math.isfinite(raw_zu) else max_z))
                if safe_zup < safe_zhover + 5.0 and safe_zhover + 5.0 <= max_z:
                    safe_zup = safe_zhover + 5.0
                xmid_val = max(min_x, min(max_x, raw_xm if math.isfinite(raw_xm) else waypoints[0][0]))
                ymid_val = max(min_y, min(max_y, raw_ym if math.isfinite(raw_ym) else waypoints[0][1]))
                self._publish_command(
                    {
                        "print": {
                            "sequence_id": self._next_seq(),
                            "command": "gcode_line",
                            "param": (
                                f"G90\n"
                                f"G1 Z{safe_zup:.1f} F1200\n"
                                f"G1 X{xmid_val:.1f} Y{ymid_val:.1f} F4500\n"
                                f"G1 Z{safe_zhover:.1f} F1200\n"
                            ),
                        }
                    }
                )
                await asyncio.sleep(2.5)
            while self._active_cool_fan_on and self._bed_cooldown_armed:
                gstate = str(self.state.get("gcode_state") or "").upper()
                if gstate in ("RUNNING", "PREPARE", "PAUSE", "SLICING", "OFFLINE"):
                    return
                bed_c = float(self.state.get("bed_temp") or 0.0)
                if 1.0 < bed_c <= float(self._bed_cooldown_target_c or 35.0):
                    return
                wx, wy = waypoints[idx % len(waypoints)]
                idx += 1
                self._publish_command(
                    {
                        "print": {
                            "sequence_id": self._next_seq(),
                            "command": "gcode_line",
                            "param": f"G90\nG1 X{wx:.1f} Y{wy:.1f} F900\n",
                        }
                    }
                )
                await asyncio.sleep(max(0.01, float(self.SWEEP_STEP_INTERVAL_SEC)))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("Active cooling sweep loop stopped: %s", exc)

    async def _finish_active_cool_and_park(self, park_head: bool = True) -> bool:
        """Stops active cooling sweep & fan(s). If a +10 mm overhead sweep was active, atomically
        lifts Z FIRST, parks toolhead aside, presents the build plate forward, and disables steppers (M18)."""
        self._cancel_active_cool_reconfirm()
        self._cancel_active_cool_sweep()
        sweep = self._active_cool_sweep_cfg
        self._active_cool_sweep_cfg = None
        self.state["active_bed_sweep"] = False

        gstate = str(self.state.get("gcode_state") or "").upper()
        if (
            park_head
            and sweep is not None
            and str(self.state.get("driver_type") or "bambu").lower() == "bambu"
            and gstate not in ("RUNNING", "PREPARE", "PAUSE", "SLICING")
        ):
            _min_x, max_x, _min_y, max_y, max_z = self._bed_xy_bounds_4()
            try:
                raw_zup = float(sweep.get("zup", max_z))
            except (TypeError, ValueError):
                raw_zup = max_z
            try:
                raw_px = float(sweep.get("parkx", -13.0))
            except (TypeError, ValueError):
                raw_px = -13.0
            try:
                raw_py = float(sweep.get("parky", max_y))
            except (TypeError, ValueError):
                raw_py = max_y
            z_up = round(max(15.0, min(max_z, raw_zup if math.isfinite(raw_zup) else max_z)), 1)
            is_corexy = self._is_corexy_bambu()
            min_px = 0.0 if is_corexy else -50.0
            max_px = max_x + 15.0
            max_py = max_y + 20.0
            park_x = round(max(min_px, min(max_px, raw_px if math.isfinite(raw_px) else (max_x / 2.0 if is_corexy else -13.0))), 1)
            park_y = round(max(0.0, min(max_py, raw_py if math.isfinite(raw_py) else max_y)), 1)
            fan_off = "M106 P1 S0\nM106 P2 S0\nM106 P3 S0\n" if self._is_enclosed_bambu() else "M106 P1 S0\n"
            gcode = (
                "M400\n"
                f"{fan_off}"
                "G90\n"
                f"G1 Z{z_up:.1f} F1200\n"
                f"G1 X{park_x:g} F6000\n"
                f"G1 X{park_x:g} Y{park_y:g} F6000\n"
                "M18\n"
            )
            ok = self._publish_command(
                {
                    "print": {
                        "sequence_id": self._next_seq(),
                        "command": "gcode_line",
                        "param": gcode,
                    }
                }
            )
            self._active_cool_fan_on = False
            self._active_cool_started_mono = None
            self.state["active_bed_cooling"] = False
            self.state["cooling_fan_pct"] = 0
            await self.broadcast("state")
            return ok

        ok = await self.set_cooling_fans(False)
        self._active_cool_fan_on = False
        self._active_cool_started_mono = None
        self.state["active_bed_cooling"] = False
        return ok

    async def set_cooling_fans(self, on: bool, aux_chamber_only: bool = False) -> bool:
        """Turns Bambu cooling fan(s) ON (100%) or OFF (0%) over LAN MQTT (`gcode_line`).
        Used by SpoolPilot's closed-loop active bed cooldown until `bed_temp <= target_c`.
        - A1 / A1 mini: part-cooling fan `M106 P1 S255` / `S0` (NEVER started when `aux_chamber_only=True`,
          so tall models stay in silent passive cooldown instead of blowing P1 uselessly over the wiper).
        - Enclosed CoreXY (P1 / X1 / P2 / H2): `P1+P2+P3` normally, or ONLY `P2+P3` (`M106 P1 S0`) when
          `aux_chamber_only=True` (tall/by-object models where toolhead is parked over the purge chute).
        Strictly refuses to start fans while a print is RUNNING/PREPARE/PAUSE/SLICING."""
        if str(self.state.get("driver_type") or "bambu").lower() != "bambu":
            return False
        gstate = str(self.state.get("gcode_state") or "").upper()
        if on and gstate in ("RUNNING", "PREPARE", "PAUSE", "SLICING"):
            return False
        val = 255 if on else 0
        enclosed = self._is_enclosed_bambu()
        if on and aux_chamber_only:
            if not enclosed:
                # A1 / A1 Mini has no P2/P3 — never run P1 over wiper on tall models!
                return False
            gcode = "M106 P1 S0\nM106 P2 S255\nM106 P3 S255\n"
        elif enclosed:
            gcode = f"M106 P1 S{val}\nM106 P2 S{val}\nM106 P3 S{val}\n"
        else:
            gcode = f"M106 P1 S{val}\n"
        ok = self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "gcode_line",
                    "param": gcode,
                }
            }
        )
        if ok:
            self._active_cool_fan_on = bool(on)
            self._active_cool_aux_only = bool(on and aux_chamber_only and enclosed)
            self.state["active_bed_cooling"] = bool(on)
            self.state["cooling_fan_pct"] = 0 if (on and aux_chamber_only) else (100 if on else 0)
            if not on:
                self._active_cool_started_mono = None
                self._active_cool_aux_only = False
                self._cancel_active_cool_reconfirm()
                self._cancel_active_cool_sweep()
                self._active_cool_sweep_cfg = None
                self.state["active_bed_sweep"] = False
            await self.broadcast("state")
        return ok

    async def send_ams_filament_setting(
        self,
        ams_id: int,
        tray_id: int,
        tray_info_idx: str,
        tray_color_rgba: str,
        nozzle_temp_min: int,
        nozzle_temp_max: int,
        tray_type: str,
        setting_id: str = "",
    ) -> bool:
        """Send Bambu LAN MQTT `ams_filament_setting` to update an AMS slot's reported color/type/temps.
        Used for Virtual RFID (1-click spool profile push) and Auto-Refill Any Color spoof/restore."""
        if str(self.state.get("driver_type") or "bambu").lower() != "bambu":
            return False
        col = str(tray_color_rgba or "FFFFFFFF").strip().lstrip("#").upper()
        if len(col) == 6:
            col = col + "FF"
        elif len(col) != 8:
            col = "FFFFFFFF"
        t_min = max(160, min(320, int(nozzle_temp_min or 190)))
        t_max = max(t_min, min(340, int(nozzle_temp_max or 230)))
        aid_i = int(ams_id)
        tid_i = int(tray_id)
        if aid_i in (EXTERNAL_AMS_ID, 255):
            wire_ams_id, wire_tray_id = 255, 254
        elif aid_i == EXTERNAL_AMS_ID_2:
            wire_ams_id, wire_tray_id = 255, 253
        else:
            wire_ams_id = max(0, aid_i)
            wire_tray_id = max(0, tid_i)
        inner: dict[str, Any] = {
            "sequence_id": self._next_seq(),
            "command": "ams_filament_setting",
            "ams_id": wire_ams_id,
            "tray_id": wire_tray_id,
            "tray_info_idx": str(tray_info_idx or "GFL99"),
            "tray_color": col,
            "nozzle_temp_min": t_min,
            "nozzle_temp_max": t_max,
            "tray_type": str(tray_type or "PLA").upper()[:16],
        }
        if setting_id:
            inner["setting_id"] = str(setting_id)
        ok = self._publish_command({"print": inner})
        if ok:
            # Request fresh pushall so UI reflects updated AMS tray immediately
            self._publish_command({"pushing": {"sequence_id": self._next_seq(), "command": "pushall"}})
        return ok

    async def send_extrusion_cali_set(
        self,
        ams_id: int,
        slot_id: int,
        k_value: float,
        n_coef: float = 1.4,
        bed_temp: int | None = None,
        nozzle_temp: int | None = None,
        max_volumetric_speed: float | None = None,
    ) -> bool:
        """Send Bambu LAN MQTT `extrusion_cali_set` to push Pressure Advance K-factor directly to an AMS/External slot."""
        if str(self.state.get("driver_type") or "bambu").lower() != "bambu":
            return False
        try:
            kv = round(float(k_value), 4)
        except (TypeError, ValueError):
            return False
        if not math.isfinite(kv) or kv < 0.0 or kv > 0.3:
            return False
        aid = int(ams_id)
        sid = int(slot_id)
        if aid == EXTERNAL_AMS_ID:
            global_tray = 254
        elif aid == EXTERNAL_AMS_ID_2:
            global_tray = 253
        elif AMS_HT_BASE_ID <= aid < EXTERNAL_AMS_ID_2:
            global_tray = aid
        else:
            global_tray = max(0, aid * 4 + sid)
        inner: dict[str, Any] = {
            "sequence_id": self._next_seq(),
            "command": "extrusion_cali_set",
            "tray_id": global_tray,
            "k_value": kv,
            "n_coef": round(float(n_coef or 1.4), 2),
        }
        if bed_temp is not None and 0 <= int(bed_temp) <= 130:
            inner["bed_temp"] = int(bed_temp)
        if nozzle_temp is not None and 160 <= int(nozzle_temp) <= 340:
            inner["nozzle_temp"] = int(nozzle_temp)
        if max_volumetric_speed is not None and 1.0 <= float(max_volumetric_speed) <= 80.0:
            inner["max_volumetric_speed"] = round(float(max_volumetric_speed), 1)
        ok = self._publish_command({"print": inner})
        if ok:
            self._publish_command({"pushing": {"sequence_id": self._next_seq(), "command": "pushall"}})
        return ok

    async def send_ams_get_rfid(self, ams_id: int, slot_id: int) -> bool:
        """Send Bambu LAN MQTT `ams_get_rfid` to re-scan the physical Bambu RFID tag on a slot."""
        if str(self.state.get("driver_type") or "bambu").lower() != "bambu":
            return False
        ok = self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "ams_get_rfid",
                    "ams_id": max(0, int(ams_id)),
                    "slot_id": max(0, min(3, int(slot_id))),
                }
            }
        )
        return ok

    def _load_slot_overrides_from_raw(self, raw_json: str | None) -> None:
        parsed: dict[str, dict[str, Any]] = {}
        if raw_json:
            try:
                obj = json.loads(raw_json)
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if isinstance(v, dict):
                            parsed[str(k)] = dict(v)
            except Exception:
                parsed = {}
        self.set_slot_overrides(parsed)

    def _refresh_active_slot_overrides_state(self) -> None:
        pr_id = self.state.get("printer_id")
        active: dict[str, dict[str, Any]] = {}
        prefix = f"{int(pr_id)}:" if pr_id is not None else None
        for k, v in self._slot_overrides.items():
            if not isinstance(v, dict):
                continue
            if prefix is not None:
                if k.startswith(prefix):
                    active[k[len(prefix):]] = dict(v)
            else:
                parts = k.split(":")
                if len(parts) == 3:
                    active[f"{parts[1]}:{parts[2]}"] = dict(v)
        self.state["ams_slot_overrides"] = active

    def set_slot_overrides(self, overrides: dict[str, dict[str, Any]] | None) -> None:
        clean: dict[str, dict[str, Any]] = {}
        if isinstance(overrides, dict):
            for k, v in overrides.items():
                if isinstance(v, dict):
                    clean[str(k)] = dict(v)
        self._slot_overrides = clean
        self._refresh_active_slot_overrides_state()

    def get_slot_override(self, printer_id: int | None, ams_id: int, slot_id: int) -> dict[str, Any] | None:
        pid = printer_id if printer_id is not None else self.state.get("printer_id")
        if pid is None:
            return None
        rec = self._slot_overrides.get(f"{int(pid)}:{int(ams_id)}:{int(slot_id)}")
        return dict(rec) if isinstance(rec, dict) else None

    def is_slot_bypassed(self, printer_id: int | None, ams_id: int, slot_id: int) -> bool:
        rec = self.get_slot_override(printer_id, ams_id, slot_id)
        return bool(rec and str(rec.get("mode") or "").lower() == "dryer_feed")

    def has_any_bypass_on_ams(self, printer_id: int | None, ams_id: int) -> bool:
        pid = printer_id if printer_id is not None else self.state.get("printer_id")
        if pid is None:
            return False
        prefix = f"{int(pid)}:{int(ams_id)}:"
        for k, v in self._slot_overrides.items():
            if k.startswith(prefix) and isinstance(v, dict) and str(v.get("mode") or "").lower() == "dryer_feed":
                return True
        return False

    @staticmethod
    def decode_filam_bak_groups(raw_filam_bak: Any) -> list[list[str]]:
        """Decode Bambu firmware `print.filam_bak` auto-refill backup groups into lists of `ams_id:slot_id` keys."""
        if not isinstance(raw_filam_bak, list):
            return []
        groups: list[list[str]] = []
        for entry in raw_filam_bak:
            members: list[str] = []
            if isinstance(entry, int) and entry > 0:
                for bit in range(16):
                    if entry & (1 << bit):
                        members.append(f"{bit // 4}:{bit % 4}")
            elif isinstance(entry, str) and entry.strip():
                try:
                    val = int(entry.strip(), 0)
                    if val > 0:
                        for bit in range(16):
                            if val & (1 << bit):
                                members.append(f"{bit // 4}:{bit % 4}")
                except ValueError:
                    pass
            elif isinstance(entry, list):
                for item in entry:
                    if isinstance(item, int) and 0 <= item < 16:
                        members.append(f"{item // 4}:{item % 4}")
                    elif isinstance(item, str) and ":" in item:
                        members.append(item.strip())
            if len(members) >= 2:
                groups.append(members)
        return groups

    def is_pair_in_backup_group(self, src_ams: int, src_slot: int, bak_ams: int, bak_slot: int) -> bool:
        k1 = f"{int(src_ams)}:{int(src_slot)}"
        k2 = f"{int(bak_ams)}:{int(bak_slot)}"
        for grp in (self.state.get("ams_backup_groups") or []):
            if isinstance(grp, list) and k1 in grp and k2 in grp:
                return True
        return False

    async def send_print_option(
        self,
        auto_switch_filament: bool | None = None,
        auto_recovery: bool | None = None,
    ) -> bool:
        """Send Bambu LAN MQTT `print_option` to enable/disable AMS Filament Backup (auto_switch_filament)."""
        if str(self.state.get("driver_type") or "bambu").lower() != "bambu":
            return False
        inner: dict[str, Any] = {
            "sequence_id": self._next_seq(),
            "command": "print_option",
        }
        if auto_switch_filament is not None:
            inner["auto_switch_filament"] = bool(auto_switch_filament)
        if auto_recovery is not None:
            inner["auto_recovery"] = bool(auto_recovery)
        ok = self._publish_command({"print": inner})
        if ok:
            if auto_switch_filament is not None:
                self.state["ams_auto_switch"] = bool(auto_switch_filament)
            self._publish_command({"pushing": {"sequence_id": self._next_seq(), "command": "pushall"}})
        return ok

    async def send_ams_user_setting(
        self,
        ams_id: int,
        tray_read_option: bool | None = None,
        startup_read_option: bool | None = None,
        calibrate_remain_flag: bool | None = None,
    ) -> bool:
        """Send Bambu LAN MQTT `ams_user_setting` (e.g. temporarily toggle RFID read on insertion)."""
        if str(self.state.get("driver_type") or "bambu").lower() != "bambu":
            return False
        inner: dict[str, Any] = {
            "sequence_id": self._next_seq(),
            "command": "ams_user_setting",
            "ams_id": max(0, int(ams_id)),
        }
        if tray_read_option is not None:
            inner["tray_read_option"] = bool(tray_read_option)
        if startup_read_option is not None:
            inner["startup_read_option"] = bool(startup_read_option)
        if calibrate_remain_flag is not None:
            inner["calibrate_remain_flag"] = bool(calibrate_remain_flag)
        ok = self._publish_command({"print": inner})
        if ok:
            if tray_read_option is not None:
                self.state["ams_rfid_insert_read"] = bool(tray_read_option)
            if startup_read_option is not None:
                self.state["ams_rfid_startup_read"] = bool(startup_read_option)
        return ok

    async def send_raw_gcode_line(self, gcode: str) -> bool:
        """Publish a validated G-code macro via Bambu `print.gcode_line`."""
        if str(self.state.get("driver_type") or "bambu").lower() != "bambu":
            return False
        if not str(gcode or "").strip():
            return False
        return self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "gcode_line",
                    "param": str(gcode),
                }
            }
        )

    async def send_ams_control(self, cmd: str) -> bool:
        """Send Bambu `print.ams_control` (`resume`, `reset`, or `pause`)."""
        norm = str(cmd or "").strip().lower()
        if norm not in ("resume", "reset", "pause"):
            return False
        return self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "ams_control",
                    "param": norm,
                }
            }
        )

    async def send_ams_change_filament(
        self,
        target_tray: int,
        curr_temp: int = 220,
        tar_temp: int = 220,
    ) -> bool:
        """Send Bambu `print.ams_change_filament` to load a specific global tray (0..15 or 254 external)."""
        t_id = int(target_tray)
        if not (0 <= t_id <= 15 or t_id in (253, 254, 255)):
            return False
        c_t = max(170, min(310, int(curr_temp or 220)))
        n_t = max(170, min(310, int(tar_temp or 220)))
        return self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "ams_change_filament",
                    "target": t_id,
                    "curr_temp": c_t,
                    "tar_temp": n_t,
                }
            }
        )

    async def send_clean_print_error(self, subtask_id: str = "0", print_error: int = 0) -> bool:
        """Send Bambu `print.clean_print_error` to clear a latched print error on LAN-Only firmware."""
        ok = self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "clean_print_error",
                    "subtask_id": str(subtask_id or self.state.get("subtask_id") or "0"),
                    "print_error": int(print_error or 0),
                }
            }
        )
        if ok:
            self.state["hms_alerts"] = []
            await self.broadcast("state")
        return ok

    async def send_project_file(self, payload: dict[str, Any]) -> bool:
        """Dispatch a verified `print.project_file` job over LAN MQTT and prime AMS mapping state."""
        inner = payload.get("print") if isinstance(payload.get("print"), dict) else payload
        if not isinstance(inner, dict):
            return False
        msg = {"print": {**inner, "sequence_id": str(inner.get("sequence_id") or self._next_seq())}}
        ok = self._publish_command(msg)
        if ok:
            mapping = inner.get("ams_mapping")
            if isinstance(mapping, list) and mapping:
                self.state["ams_mapping"] = list(mapping)
                self._ams_mapping_mono = time.monotonic()
                self._ams_mapping_from_command = True
            self.state["use_ams"] = bool(inner.get("use_ams", True))
        return ok

    def get_active_print_objects(self) -> list[dict[str, Any]]:
        """Return active plate objects (from parsed 3MF G-code) enriched with skipped status & saved grams."""
        job_set = self.state.get("job_settings")
        raw_objs = (job_set.get("objects") if isinstance(job_set, dict) else None) or []
        skipped_map = self.state.get("skipped_objects") or {}
        snaps = self.state.get("skipped_snapshots") or []
        saved_by_id: dict[int, float] = {}
        for sn in snaps:
            if isinstance(sn, dict) and "object_id" in sn:
                try:
                    saved_by_id[int(sn["object_id"])] = float(sn.get("saved_grams") or 0.0)
                except (TypeError, ValueError):
                    pass
        out: list[dict[str, Any]] = []
        for obj in raw_objs:
            if not isinstance(obj, dict) or "id" not in obj:
                continue
            oid = int(obj["id"])
            is_sk = str(oid) in skipped_map or oid in skipped_map
            out.append(
                {
                    "id": oid,
                    "name": str(obj.get("name") or f"Object #{oid}"),
                    "grams": float(obj.get("grams") or 0.0),
                    "skipped": bool(is_sk),
                    "saved_grams": saved_by_id.get(oid, 0.0),
                }
            )
        return out

    async def send_skip_objects(self, obj_ids: list[int]) -> tuple[bool, str]:
        """Publish Bambu `print.skip_objects` mid-print and record exact gram refund in ActivePrintSession."""
        clean_ids = sorted({int(x) for x in (obj_ids or []) if int(x) >= 0})
        if not clean_ids:
            return False, "No object IDs specified."
        gstate = str(self.state.get("gcode_state") or "").upper()
        if gstate not in ("RUNNING", "PAUSE", "PREPARE"):
            return False, "Object skipping is only available during an active print."
        if self.is_mqtt_write_restricted():
            return False, "Blocked by Bambu Authorization Control — enable LAN Developer Mode."

        sess = self._active_session
        already = set(sess.skipped_objects.keys()) if sess is not None else set()
        combined_ids = sorted(already | set(clean_ids))

        ok = self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "skip_objects",
                    "obj_list": combined_ids,
                }
            }
        )
        if not ok:
            return False, "Failed to publish skip_objects over MQTT."

        if sess is not None and not sess.finalized:
            cur_layer = int(self.state.get("current_layer") or sess.max_layer or 0)
            cur_pct = float(self.state.get("progress_pct") or sess.max_progress or 0.0)
            changed = False
            for oid in clean_ids:
                if self._record_skipped_object(sess, oid, cur_layer, cur_pct):
                    changed = True
            if changed:
                await self._save_skipped_objects(sess)
                await self._update_active_session_metrics()
        await self.broadcast("state")
        return True, f"Skipped {len(clean_ids)} object(s)"

    def record_mid_print_spool_swap(
        self,
        ams_id: int,
        slot_id: int,
        old_spool_id: int | None,
        new_spool_id: int,
        progress_pct: float | None = None,
        old_spool_finished: bool = False,
    ) -> dict[str, Any]:
        """Record a user-initiated mid-print spool swap (e.g. during runout PAUSE) on the active session
        so print finalization splits grams cleanly and never double-charges an already-finished old spool."""
        sess = self._active_session
        cur_layer = int(self.state.get("current_layer") or (sess.max_layer if sess else 0) or 1)
        eff_pct = (
            float(progress_pct)
            if progress_pct is not None
            else float(self.state.get("progress_pct") or (sess.max_progress if sess else 0) or 0)
        )
        eff_pct = max(0.0, min(100.0, round(eff_pct, 1)))
        rec = {
            "ams_id": int(ams_id),
            "slot_id": int(slot_id),
            "old_spool_id": int(old_spool_id) if old_spool_id else None,
            "new_spool_id": int(new_spool_id),
            "layer": cur_layer,
            "progress_pct": eff_pct,
            "old_spool_finished": bool(old_spool_finished),
        }
        if sess is not None and not sess.finalized:
            sess.assign_log.append((cur_layer, (int(ams_id), int(slot_id)), int(new_spool_id)))
            sess.mid_print_swaps.append(rec)
            if old_spool_finished and old_spool_id:
                sess.finished_swap_spools.add(int(old_spool_id))
        return rec

    async def _reconfirm_active_cool_fan(self) -> None:
        """Bambu firmware can briefly clear M106 right after entering FINISH/M18.
        Wait 3s and re-assert M106 once if active cooling is still armed and fan dropped to 0%."""
        try:
            await asyncio.sleep(3.0)
            if not (self._active_cool_fan_on and self._bed_cooldown_armed):
                return
            gstate = str(self.state.get("gcode_state") or "").upper()
            if gstate in ("RUNNING", "PREPARE", "PAUSE", "SLICING"):
                return
            bed_c = float(self.state.get("bed_temp") or 0.0)
            if bed_c > float(self._bed_cooldown_target_c or 35.0):
                if self._active_cool_aux_only:
                    await self.set_cooling_fans(True, aux_chamber_only=True)
                elif int(self.state.get("cooling_fan_pct") or 0) == 0:
                    await self.set_cooling_fans(True, aux_chamber_only=False)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("Active cooling fan reconfirm skipped: %s", exc)

    async def _engage_active_bed_cooling(
        self,
        target_c: float,
        bed_c: float,
        reconfirm: bool = True,
        sweep: dict[str, float] | None = None,
        aux_chamber_only: bool = False,
    ) -> bool:
        if bed_c <= target_c:
            return False
        ok = await self.set_cooling_fans(True, aux_chamber_only=aux_chamber_only)
        if ok:
            self._active_cool_started_mono = time.monotonic()
            has_sweep = bool(sweep) and not aux_chamber_only
            self._active_cool_sweep_cfg = dict(sweep) if has_sweep else None
            self.state["active_bed_sweep"] = has_sweep
            if has_sweep:
                self.state["stage_pl"] = (
                    f"❄️💨 Omiatanie +10 mm nad modelem: {bed_c:.0f}°C → {target_c:.0f}°C"
                    if self._is_pl()
                    else f"❄️💨 Sweeping +10 mm over model: {bed_c:.0f}°C → {target_c:.0f}°C"
                )
                self._cancel_active_cool_sweep()
                try:
                    self._active_cool_sweep_task = asyncio.create_task(self._run_active_cool_sweep_loop(dict(sweep)))
                except Exception as exc:
                    logger.debug("Could not schedule active cool sweep loop: %s", exc)
            elif aux_chamber_only:
                self.state["stage_pl"] = (
                    f"❄️💨 Chłodzenie CoreXY (Aux P2 + Komora P3, P1 wył.): {bed_c:.0f}°C → {target_c:.0f}°C"
                    if self._is_pl()
                    else f"❄️💨 CoreXY cooling (Aux P2 + Chamber P3, P1 off): {bed_c:.0f}°C → {target_c:.0f}°C"
                )
            else:
                self.state["stage_pl"] = (
                    f"❄️ Aktywne chłodzenie stołu: {bed_c:.0f}°C → {target_c:.0f}°C"
                    if self._is_pl()
                    else f"❄️ Active bed cooling: {bed_c:.0f}°C → {target_c:.0f}°C"
                )
            if reconfirm:
                self._cancel_active_cool_reconfirm()
                try:
                    self._active_cool_reconfirm_task = asyncio.create_task(self._reconfirm_active_cool_fan())
                except Exception as exc:
                    logger.debug("Could not schedule fan reconfirm task: %s", exc)
            await self.broadcast("state")
        return ok

    async def _persist_bed_cooled_temp_default(self, target_c: float) -> None:
        """Persist updated default bed cooldown target temperature to SQLite settings."""
        conn = await get_db()
        try:
            await set_setting(conn, "bed_cooled_temp_c", f"{target_c:.1f}".rstrip("0").rstrip("."))
            await conn.commit()
        finally:
            await conn.close()
        if isinstance(self._notif_prefs, dict):
            self._notif_prefs["bed_cooled_temp_c"] = f"{target_c:.1f}".rstrip("0").rstrip(".")

    def _sync_bed_cooldown_progress(self, bed_c: float, target_c: float) -> None:
        if bed_c > self._bed_cooldown_start_c:
            self._bed_cooldown_start_c = bed_c
        eff_start = max(self._bed_cooldown_start_c, bed_c, target_c + 5.0) if bed_c > 0.0 else 0.0
        self.state["bed_cooldown_target"] = round(target_c, 1)
        self.state["bed_cooldown_start_temp"] = round(eff_start, 1)
        self.state["bed_cooldown_progress_pct"] = _calc_bed_cooldown_progress(bed_c, eff_start, target_c)

    async def set_bed_cooldown_watch(
        self,
        arm: bool,
        title: str = "",
        active_fan: bool | None = None,
        target_c: float | None = None,
        persist_default: bool = True,
    ) -> dict[str, Any]:
        prefs = await self.refresh_prefs()
        eff_target = (
            max(20.0, min(65.0, round(float(target_c), 1)))
            if target_c is not None
            else _safe_float_pref(prefs, "bed_cooled_temp_c", 35.0)
        )
        if target_c is not None and persist_default:
            await self._persist_bed_cooled_temp_default(eff_target)
        self._bed_cooldown_target_c = eff_target
        bed_c = float(self.state.get("bed_temp") or 0.0)
        if arm:
            self._bed_cooldown_armed = True
            self._bed_cooldown_target_override = eff_target if target_c is not None else None
            if bed_c > 0.0:
                self._bed_cooldown_start_c = max(self._bed_cooldown_start_c, bed_c, eff_target + 5.0)
            self._bed_cooldown_title = title or self.state.get("subtask_name") or ""
            use_fan = (
                bool(active_fan)
                if active_fan is not None
                else ((prefs.get("active_fan_until_bed_cooled") or "false").lower() == "true")
            )
            gstate = str(self.state.get("gcode_state") or "").upper()
            if use_fan and bed_c > eff_target and gstate not in ("RUNNING", "PREPARE", "PAUSE", "SLICING"):
                if not self.is_mqtt_write_restricted():
                    self._publish_command(
                        {
                            "print": {
                                "sequence_id": self._next_seq(),
                                "command": "gcode_line",
                                "param": "M140 S0\nM104 S0\n",
                            }
                        }
                    )
                    await self._engage_active_bed_cooling(eff_target, bed_c, reconfirm=False)
        else:
            self._bed_cooldown_armed = False
            self._bed_cooldown_target_override = None
            if self._active_cool_fan_on or self._active_cool_sweep_cfg is not None:
                await self._finish_active_cool_and_park(park_head=True)
                if self.state.get("gcode_state") == "FINISH" and not self.state.get("plate_cleared"):
                    self.state["stage_pl"] = (
                        "Wydruk zakończony" if self._is_pl() else "Print finished"
                    )
            else:
                self._cancel_active_cool_reconfirm()
                self._cancel_active_cool_sweep()
        self.state["bed_cooldown_waiting"] = self._bed_cooldown_armed
        self._sync_bed_cooldown_progress(bed_c, eff_target)
        await self.broadcast("state")
        return {
            "ok": True,
            "armed": self._bed_cooldown_armed,
            "target_c": eff_target,
            "start_c": self.state["bed_cooldown_start_temp"],
            "progress_pct": self.state["bed_cooldown_progress_pct"],
            "current_bed_c": self.state["bed_temp"],
            "active_bed_cooling": bool(self.state.get("active_bed_cooling")),
            "active_bed_sweep": bool(self.state.get("active_bed_sweep")),
        }

    async def cool_bed_now(self, arm: bool = True, target_c: float | None = None) -> dict[str, Any]:
        """On-demand 1-click 'Cool Bed Now' over Bambu LAN MQTT.

        - Strictly refuses while printing (`RUNNING`/`PREPARE`/`PAUSE`/`SLICING`).
        - When `arm=True`: sends `M140 S0` + `M104 S0` (ensures heaters are off), starts 100% cooling
          fan(s), and arms closed-loop monitoring until `bed_temp <= target_c` (auto-stops fans & alerts).
        - When `arm=False`: immediately stops active cooling fans and clears the watch.
        """
        prefs = await self.refresh_prefs()
        eff_target = (
            max(20.0, min(65.0, round(float(target_c), 1)))
            if target_c is not None
            else _safe_float_pref(prefs, "bed_cooled_temp_c", 35.0)
        )
        if target_c is not None:
            await self._persist_bed_cooled_temp_default(eff_target)
        bed_c = float(self.state.get("bed_temp") or 0.0)
        if arm and bed_c > 0.0:
            self._bed_cooldown_start_c = max(self._bed_cooldown_start_c, bed_c, eff_target + 5.0)
        gstate = str(self.state.get("gcode_state") or "").upper()

        if not arm:
            res = await self.set_bed_cooldown_watch(False)
            return {"ok": True, "stopped": True, **res}

        if gstate in ("RUNNING", "PREPARE", "PAUSE", "SLICING"):
            return {
                "ok": False,
                "reason": "printing",
                "error": "Nie można włączyć chłodzenia stołu w trakcie aktywnego wydruku."
                if self._is_pl()
                else "Cannot start manual bed cooling while a print is active.",
                "armed": self._bed_cooldown_armed,
                "target_c": eff_target,
                "current_bed_c": bed_c,
                "active_bed_cooling": bool(self.state.get("active_bed_cooling")),
            }

        if bed_c > 0.0 and bed_c <= eff_target:
            return {
                "ok": True,
                "already_cool": True,
                "armed": False,
                "target_c": eff_target,
                "current_bed_c": bed_c,
                "active_bed_cooling": False,
            }

        if str(self.state.get("driver_type") or "bambu").lower() != "bambu":
            return {
                "ok": False,
                "reason": "unsupported_driver",
                "error": "Aktywne chłodzenie stołu 1-klikiem jest dostępne dla drukarek Bambu Lab (LAN MQTT)."
                if self._is_pl()
                else "One-click active bed cooling requires a Bambu Lab LAN MQTT printer.",
                "armed": False,
                "target_c": eff_target,
                "current_bed_c": bed_c,
                "active_bed_cooling": False,
            }

        if self.is_mqtt_write_restricted():
            self._bed_cooldown_armed = True
            self._bed_cooldown_target_c = eff_target
            self._bed_cooldown_target_override = eff_target if target_c is not None else None
            self._bed_cooldown_title = self.state.get("subtask_name") or self.state.get("last_finished_title") or ""
            self.state["bed_cooldown_waiting"] = True
            self._sync_bed_cooldown_progress(bed_c, eff_target)
            self.state["active_bed_cooling"] = False
            self.state["active_bed_sweep"] = False
            self.state["stage_pl"] = (
                f"❄️ Ciche chłodzenie pasywne (Cloud-Safe): {bed_c:.0f}°C → {eff_target:.0f}°C"
                if self._is_pl()
                else f"❄️ Passive cooldown watch (Cloud-Safe): {bed_c:.0f}°C → {eff_target:.0f}°C"
            )
            await self.broadcast("state")
            return {
                "ok": True,
                "armed": True,
                "passive_only": True,
                "mqtt_write_blocked": True,
                "target_c": eff_target,
                "current_bed_c": bed_c,
                "active_bed_cooling": False,
                "active_bed_sweep": False,
                "message": (
                    f"Tryb Cloud-Safe: uzbrojono pasywny alert chłodzenia stołu ({eff_target:.0f}°C) + miganie LED bez wysyłania zablokowanego G-code."
                    if self._is_pl()
                    else f"Cloud-Safe mode: armed passive bed cooldown alert ({eff_target:.0f}°C) + LED blink without sending blocked G-code."
                ),
            }

        # Ensure bed & nozzle heaters are explicitly turned off before blasting cooling fans
        self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "gcode_line",
                    "param": "M140 S0\nM104 S0\n",
                }
            }
        )

        self._bed_cooldown_armed = True
        self._bed_cooldown_target_c = eff_target
        self._bed_cooldown_target_override = eff_target if target_c is not None else None
        self._bed_cooldown_title = self.state.get("subtask_name") or self.state.get("last_finished_title") or ""
        # Engage cooling fans even if telemetry bed_c is 0 (e.g., right after reconnect) by passing max(bed_c, eff_target + 1)
        engaged = await self._engage_active_bed_cooling(
            eff_target,
            bed_c if bed_c > eff_target else (eff_target + 1.0),
            reconfirm=True,
        )
        if not engaged:
            self._bed_cooldown_armed = False
            self._bed_cooldown_target_override = None
            self.state["bed_cooldown_waiting"] = False
            self.state["active_bed_cooling"] = False
            await self.broadcast("state")
            return {
                "ok": False,
                "reason": "offline",
                "error": "Drukarka jest offline lub brak połączenia LAN MQTT."
                if self._is_pl()
                else "Printer is offline or LAN MQTT is not connected.",
                "armed": False,
                "target_c": eff_target,
                "current_bed_c": bed_c,
                "active_bed_cooling": False,
            }

        self.state["bed_cooldown_waiting"] = True
        self._sync_bed_cooldown_progress(bed_c, eff_target)
        await self.broadcast("state")
        return {
            "ok": True,
            "armed": True,
            "target_c": eff_target,
            "start_c": self.state["bed_cooldown_start_temp"],
            "progress_pct": self.state["bed_cooldown_progress_pct"],
            "current_bed_c": bed_c,
            "active_bed_cooling": True,
            "active_bed_sweep": bool(self.state.get("active_bed_sweep")),
        }

    async def acknowledge_plate_cleared(self, washed_pei: bool = False) -> dict[str, Any]:
        """Marks the finished build plate as cleared, resetting progress/layer UI until a new print starts."""
        cur_sub = str(self.state.get("subtask_name") or "").strip()
        if cur_sub:
            self.state["last_finished_title"] = cur_sub
        self._cleared_subtask = cur_sub
        self._bed_cooldown_armed = False
        self._bed_cooldown_target_override = None
        self._bed_cooldown_start_c = 0.0
        if self._active_cool_fan_on or self._active_cool_sweep_cfg is not None:
            await self._finish_active_cool_and_park(park_head=True)
        else:
            self._cancel_active_cool_reconfirm()
            self._cancel_active_cool_sweep()
        self._active_cool_fan_on = False
        self._active_cool_started_mono = None
        self._active_cool_sweep_cfg = None
        self.state["bed_cooldown_waiting"] = False
        self.state["bed_cooldown_start_temp"] = 0.0
        self.state["bed_cooldown_progress_pct"] = 0
        self.state["active_bed_cooling"] = False
        self.state["active_bed_sweep"] = False
        self.state["plate_cleared"] = True
        self.state["finish_ready_to_clear"] = False
        self.state["gcode_state"] = "IDLE"
        self.state["state_pl"] = self._state_label("IDLE")
        self.state["stage_pl"] = "Gotowa na kolejny wydruk" if self._is_pl() else "Ready for next print"
        self.state["progress_pct"] = 0
        self.state["current_layer"] = 0
        self.state["total_layers"] = 0
        self.state["remaining_minutes"] = 0
        self.state["cooling_fan_pct"] = 0
        self.state["subtask_name"] = ""
        self.state["job_settings"] = None

        if washed_pei:
            self.state["prints_since_pei_wash"] = 0
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            is_pl = self._is_pl()
            conn = await get_db()
            try:
                await set_setting(conn, "prints_since_pei_wash", "0")
                printer_id = self.state.get("printer_id")
                cur_map_row = await (await conn.execute("SELECT value FROM settings WHERE key = 'pei_wash_by_printer_json' LIMIT 1")).fetchone()
                pei_map: dict[str, Any] = {}
                if cur_map_row and cur_map_row["value"]:
                    try:
                        parsed_map = json.loads(str(cur_map_row["value"]))
                        if isinstance(parsed_map, dict):
                            pei_map = parsed_map
                    except Exception as exc:
                        logger.debug("Invalid pei_wash_by_printer_json: %s", exc)
                if printer_id:
                    pei_map[str(int(printer_id))] = {"total": 0, "by_material": {}}
                    await set_setting(conn, "pei_wash_by_printer_json", json.dumps(pei_map, ensure_ascii=False))
                    cur_p = await conn.execute("SELECT * FROM printers WHERE id = ?", (printer_id,))
                    pr = await cur_p.fetchone()
                    total_h = (
                        round(float(pr["print_hours_offset"] or 0.0) + float(pr["runtime_seconds"] or 0.0) / 3600.0, 2)
                        if pr
                        else 0.0
                    )
                    cur_m = await conn.execute(
                        "SELECT id, name FROM maintenance_items WHERE printer_id = ? AND (LOWER(name) LIKE '%pei%' OR LOWER(COALESCE(key_code, '')) = 'wash_pei') LIMIT 1",
                        (printer_id,),
                    )
                    pei_item = await cur_m.fetchone()
                    if pei_item:
                        await conn.execute(
                            "UPDATE maintenance_items SET last_performed_at = ?, last_performed_hours = ? WHERE id = ?",
                            (now_iso, total_h, int(pei_item["id"])),
                        )
                        wash_note = (
                            "Umyto płytę stołu PEI przy zdejmowaniu wydruku"
                            if is_pl
                            else "Washed PEI build plate after print removal"
                        )
                        await conn.execute(
                            """
                            INSERT INTO maintenance_logs (maintenance_item_id, printer_id, item_name, performed_at, hours_at_maintenance, notes)
                            VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (
                                int(pei_item["id"]),
                                printer_id,
                                pei_item["name"],
                                now_iso,
                                total_h,
                                wash_note,
                            ),
                        )
                await conn.commit()
            finally:
                await conn.close()
            if self._notif_prefs:
                self._notif_prefs["prints_since_pei_wash"] = "0"
                if printer_id and "pei_map" in locals():
                    self._notif_prefs["pei_wash_by_printer_json"] = json.dumps(pei_map, ensure_ascii=False)

        await self.broadcast("state")
        await self.broadcast("refresh")
        return {
            "ok": True,
            "plate_cleared": True,
            "washed_pei": bool(washed_pei),
            "prints_since_pei_wash": self.state["prints_since_pei_wash"],
            "last_finished_title": self.state["last_finished_title"],
        }

    # --- Explicit User Printer Control Commands ---

    def is_ams_auto_unload_disabled(self) -> bool:
        return False

    @staticmethod
    def _is_ams_unload_payload(payload: dict[str, Any], cmd: str) -> bool:
        if cmd == "unload_filament":
            return True
        if cmd == "gcode_line":
            param = str((payload.get("print") or {}).get("param") or "")
            if re.search(r"\bM620\s+S255\b|\bT255\b", param, flags=re.IGNORECASE):
                return True
        return False

    def _publish_command(self, payload: dict[str, Any], *, allow_ams_unload: bool = False) -> bool:
        cl = self._mqtt_client
        serial = self.state.get("serial_number")
        if cl is None or not serial:
            return False
        cmd = ""
        for section_val in payload.values():
            if isinstance(section_val, dict) and section_val.get("command"):
                cmd = str(section_val.get("command") or "").strip().lower()
                break
        if not allow_ams_unload and self._is_ams_unload_payload(payload, cmd) and self.is_ams_auto_unload_disabled():
            logger.info(
                "AMS auto-unload disabled in settings: suppressed automatic '%s' command.",
                cmd,
            )
            return False
        # Whitelisted commands (`ledctrl`, `pushall`, `get_version`, `get_accessories`) are ALWAYS allowed!
        if cmd not in BAMBU_MQTT_WHITELIST_COMMANDS and self.is_mqtt_write_restricted():
            if cmd in BAMBU_MQTT_RESTRICTED_COMMANDS or bool(cmd):
                logger.info(
                    "Cloud-Safe gate: suppressed restricted Bambu MQTT write '%s' to prevent HMS_0500_0500_0001_0007.",
                    cmd,
                )
                return False
        try:
            info = cl.publish(f"device/{serial}/request", json.dumps(payload), qos=1)
            return info.rc == mqtt.MQTT_ERR_SUCCESS
        except Exception as exc:
            logger.warning("Failed to publish MQTT command: %s", exc)
            return False

    async def unload_ams_filament(self, *, manual: bool = False) -> dict[str, Any]:
        """Trigger AMS filament unload unless automatic AMS unloading is disabled in settings."""
        prefs = await self._get_prefs()
        disabled = str((prefs or {}).get("disable_ams_auto_unload") or "false").strip().lower() in (
            "true",
            "1",
            "yes",
            "on",
        )
        if not manual and disabled:
            logger.info("AMS auto-unload disabled in settings: skipping automatic unload_filament.")
            return {"ok": False, "skipped": True, "reason": "ams_auto_unload_disabled"}
        ok = self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "unload_filament",
                    "param": "",
                }
            },
            allow_ams_unload=manual,
        )
        return {"ok": bool(ok), "skipped": False}

    async def set_chamber_light(self, on: bool) -> bool:
        if not self.supports_chamber_light():
            return False
        ok = self._publish_command(
            {
                "system": {
                    "sequence_id": self._next_seq(),
                    "command": "ledctrl",
                    "led_node": "chamber_light",
                    "led_mode": "on" if on else "off",
                    "led_on_time": 500,
                    "led_off_time": 500,
                    "loop_times": 0,
                    "interval_time": 0,
                }
            }
        )
        if ok:
            self.state["chamber_light"] = on
            await self.broadcast("state")
        return ok

    async def blink_chamber_light(self, blinks: int = 3, on_ms: int = 450, off_ms: int = 450) -> bool:
        """Flashes the physical Bambu chamber/camera LED `blinks` times over LAN MQTT (`ledctrl`),
        then restores the original light state. Works on A1, A1 mini, P1P, P1S, X1C, and H2D
        (where Bambu firmware ignores G-code `M960 S5` on A1/P1 series)."""
        if not self.supports_chamber_light():
            return False
        n = max(1, min(10, int(blinks or 3)))
        was_on = bool(self.state.get("chamber_light"))
        t_first = max(0.15, min(2.0, float(off_ms if was_on else on_ms) / 1000.0))
        t_second = max(0.15, min(2.0, float(on_ms if was_on else off_ms) / 1000.0))
        any_ok = False
        try:
            for idx in range(n):
                ok1 = await self.set_chamber_light(not was_on)
                any_ok = any_ok or ok1
                await asyncio.sleep(t_first)
                ok2 = await self.set_chamber_light(was_on)
                any_ok = any_ok or ok2
                if idx < n - 1:
                    await asyncio.sleep(t_second)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("Chamber light blink sequence aborted: %s", exc)
        return any_ok

    async def set_speed_level(self, level: int) -> bool:
        if level not in (1, 2, 3, 4):
            return False
        ok = self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": "print_speed",
                    "param": str(level),
                }
            }
        )
        if ok:
            self.state["speed_level"] = level
            self.state["speed_label_pl"] = self._speed_label(level)
            await self.broadcast("state")
        return ok

    async def _bambu_print_action(self, action: str) -> tuple[bool, str]:
        if self.is_mqtt_write_restricted():
            return (
                False,
                "Blocked by Bambu Authorization Control (Cloud-Safe mode active — use Bambu Handy or enable LAN Developer Mode).",
            )
        ok = self._publish_command(
            {
                "print": {
                    "sequence_id": self._next_seq(),
                    "command": action,
                    "param": "",
                }
            }
        )
        return ok, ("MQTT command sent" if ok else "Bambu MQTT disconnected")

    async def send_print_action(self, action: str) -> bool:
        if action not in ("pause", "resume", "stop"):
            return False
        if self.state.get("printer_id") is None or self._active_driver is None:
            await self.reload_active_printer_meta()
        drv_type = str(self.state.get("driver_type") or "bambu").lower()
        if drv_type == "bambu":
            ok, _ = await self._bambu_print_action(action)
            return ok
        if self._active_driver is None:
            return False
        fn = getattr(self._active_driver, action, None)
        if fn is None:
            return False
        ok, _msg = await fn()
        if ok:
            self._spawn_bg_task(self.poll_rest_driver_once(), name="rest-driver-poll")
        return bool(ok)

    async def get_camera_snapshot(self, force_refresh: bool = False) -> bytes | None:
        if self.state.get("printer_id") is None or self._active_driver is None:
            await self.reload_active_printer_meta()
        if self._active_driver is None:
            return None
        if force_refresh:
            try:
                return await self._active_driver.get_camera_snapshot(force_refresh=True)
            except TypeError:
                pass
        return await self._active_driver.get_camera_snapshot()


    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop_event = asyncio.Event()
        self._reconnect_event = asyncio.Event()
        await self.refresh_prefs()
        self._task = asyncio.create_task(self._connection_supervisor(), name="printer-hub-supervisor")

    async def stop(self) -> None:
        await self._flush_runtime_seconds()
        self._stop_event.set()
        self._cancel_active_cool_reconfirm()
        self._cancel_active_cool_sweep()
        self._bed_cooldown_armed = False
        self._bed_cooldown_target_override = None
        self._active_cool_fan_on = False
        self._active_cool_aux_only = False
        self._active_cool_started_mono = None
        self._active_cool_sweep_cfg = None
        await self._disconnect_mqtt_async()
        cur_loop = asyncio.get_running_loop()
        if self._task:
            try:
                task_loop = self._task.get_loop()
            except Exception:
                task_loop = None
            if task_loop is cur_loop:
                self._task.cancel()
                try:
                    await self._task
                except asyncio.CancelledError:
                    pass
        if getattr(self, "_deferred_finalizations", None):
            pending_jobs = list(self._deferred_finalizations)
            self._deferred_finalizations.clear()
            for sess, outcome in pending_jobs:
                self._spawn_finalize_task(sess, outcome)
        try:
            await self.wait_for_finalizations(timeout=15.0)
        except Exception as exc:
            logger.debug("Shutdown wait_for_finalizations ended early: %s", exc)
        bg_same_loop = []
        for t in list(self._bg_tasks):
            if t.done():
                continue
            try:
                t_loop = t.get_loop()
            except Exception:
                t_loop = None
            if t_loop is cur_loop:
                t.cancel()
                bg_same_loop.append(t)
        if bg_same_loop:
            await asyncio.gather(*bg_same_loop, return_exceptions=True)
        self._bg_tasks.clear()

    @staticmethod
    def _close_mqtt_client(client: mqtt.Client | None) -> None:
        if client is None:
            return
        if getattr(client, "_spoolpilot_closed", False):
            return
        try:
            setattr(client, "_spoolpilot_closed", True)
        except Exception as exc:
            logger.debug("Could not flag MQTT client closed: %s", exc)
        try:
            client.disconnect()
        except Exception as exc:
            logger.debug("MQTT disconnect raised: %s", exc)
        try:
            client.loop_stop()
        except Exception as exc:
            logger.debug("MQTT loop_stop raised: %s", exc)

    async def _disconnect_mqtt_async(self, client: mqtt.Client | None = None) -> None:
        target = client
        if target is None:
            target = self._mqtt_client
            self._mqtt_client = None
        elif self._mqtt_client is target:
            self._mqtt_client = None
        if target is not None:
            loop = asyncio.get_running_loop()
            try:
                await loop.run_in_executor(None, self._close_mqtt_client, target)
            except RuntimeError:
                self._close_mqtt_client(target)

    async def force_reconnect(self) -> None:
        self._reconnect_event.set()
        await self._disconnect_mqtt_async()

    def _disconnect_mqtt(self) -> None:
        client = self._mqtt_client
        self._mqtt_client = None
        self._close_mqtt_client(client)

    def _next_seq(self) -> str:
        self._seq_id += 1
        return str(self._seq_id)

    def _request_initial_push(self, client: mqtt.Client, serial: str, *, version: bool = True) -> None:
        topic = f"device/{serial}/request"
        try:
            client.publish(
                topic,
                json.dumps({"pushing": {"sequence_id": self._next_seq(), "command": "pushall"}}),
                qos=0,
            )
            if not version:
                return
            client.publish(
                topic,
                json.dumps({"info": {"sequence_id": self._next_seq(), "command": "get_version"}}),
                qos=0,
            )
        except Exception as exc:
            logger.debug("Initial MQTT request publish error: %s", exc)

    async def _wait_for_reconnect(self, seconds: float) -> None:
        # A saved profile or a user retry must wake an idle supervisor immediately.
        try:
            await asyncio.wait_for(self._reconnect_event.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    async def _connection_supervisor(self) -> None:
        auth_fail_streak = 0
        failures = 0
        while not self._stop_event.is_set():
            if self._reconnect_event.is_set():
                failures = auth_fail_streak = 0
            self._reconnect_event.clear()
            try:
                conn = await get_db()
                mat_hint = "PLA"
                try:
                    cur = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
                    printer = await cur.fetchone()
                    settings = await get_all_settings(conn)
                    self._notif_prefs = settings
                    self._prefs_loaded_mono = time.monotonic()
                    self._load_slot_overrides_from_raw(settings.get("ams_slot_overrides") or "")
                    if printer:
                        p_keys = printer.keys()
                        msid = printer["mounted_spool_id"] if "mounted_spool_id" in p_keys else None
                        if msid:
                            cur_s = await conn.execute("SELECT material FROM spools WHERE id = ?", (int(msid),))
                            srow = await cur_s.fetchone()
                            if srow and srow["material"]:
                                mat_hint = str(srow["material"])
                finally:
                    await conn.close()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Printer supervisor DB read failed (will retry): %s", exc)
                await self._wait_for_reconnect(5.0)
                continue

            if not printer:
                await self._wait_for_reconnect(5.0)
                continue

            prev_id = self.state.get("printer_id")
            if prev_id is not None and int(printer["id"]) != int(prev_id):
                await self._flush_runtime_seconds(self._runtime_printer_id or int(prev_id))
            async with self._mqtt_payload_lock:
                self._apply_printer_row_to_state(printer, material_hint=mat_hint)
            drv_type = str(self.state.get("driver_type") or "bambu").lower()

            if drv_type != "bambu":
                try:
                    await self._run_rest_driver_polling_loop()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("REST printer polling loop error (will retry): %s", exc)
                    await self._wait_for_reconnect(5.0)
                continue

            if not printer["serial_number"]:
                await self._wait_for_reconnect(5.0)
                continue

            serial = printer["serial_number"].strip()
            p_keys_sup = printer.keys()
            raw_ip_sup = str(printer["ip_address"] or "").strip() if "ip_address" in p_keys_sup else ""
            raw_port_sup = int(printer["port"] or 0) if ("port" in p_keys_sup and printer["port"]) else 0
            lan_code = str(printer["access_code"] or "").strip() if "access_code" in p_keys_sup else ""
            from .services.lan_pro import parse_host_and_mqtt_port

            lan_host, lan_port = parse_host_and_mqtt_port(raw_ip_sup, explicit_port=raw_port_sup, default_port=8883)
            conn_pref = str(settings.get("bambu_connection_preference") or "auto").strip().lower()
            conn_pref = mqtt_preference(printer["lan_only"] if "lan_only" in p_keys_sup else None,
                                        settings, conn_pref)
            lan_attempted_auth_fail = False
            attempted = False
            cycle_start = time.monotonic()

            # 1. Direct LAN TLS MQTT, also available in LAN-only mode.
            if (
                lan_host
                and lan_code
                and conn_pref != "cloud_only"
                and not self._stop_event.is_set()
                and not self._reconnect_event.is_set()
            ):
                attempted = True
                rc_lan = await self._run_single_mqtt_session(
                    host=lan_host,
                    port=lan_port,
                    username="bblp",
                    password=lan_code,
                    serial=serial,
                    mode="lan",
                    max_duration_sec=None,
                )
                if self._stop_event.is_set():
                    break
                if self._reconnect_event.is_set():
                    continue
                # Give a recently working local route one quick retry before
                # handing off to Cloud. Do not retry rejected credentials here.
                if rc_lan == "telemetry_lost":
                    # The route works. Distinguish repeated short *working* sessions
                    # from a host that cannot be reached or rejects the connection.
                    stable = time.monotonic() - cycle_start >= 15.0
                    await self._wait_for_reconnect(0.25 if stable or failures == 0 else 0.75)
                    failures = 1
                    continue
                if rc_lan == "auth_failed":
                    lan_attempted_auth_fail = True
                    self.state["lan_error"] = (
                        "Direct LAN MQTT rejected Access Code — check 8-digit LAN Access Code on printer screen."
                    )
                    logger.warning("Direct LAN MQTT auth rejected on %s:%d — check Access Code.", lan_host, lan_port)

            # 2. Bambu Cloud MQTT (primary in Cloud-only setups, or seamless fallback when outside LAN)
            cloud_token = settings.get("bambu_cloud_token") or ""
            cloud_uid = settings.get("bambu_cloud_uid") or ""
            region = settings.get("bambu_cloud_region") or "global"
            if (
                cloud_token
                and cloud_uid
                and conn_pref != "lan_only"
                and not self._stop_event.is_set()
                and not self._reconnect_event.is_set()
            ):
                reprobe_sec = 180.0 if (lan_host and lan_code and not lan_attempted_auth_fail and conn_pref == "auto") else None
                attempted = True
                rc_reason = await self._run_single_mqtt_session(
                    host=get_cloud_mqtt_host(region),
                    port=8883,
                    username=f"u_{cloud_uid}",
                    password=cloud_token,
                    serial=serial,
                    mode="cloud_mqtt",
                    max_duration_sec=reprobe_sec,
                )
                if self._stop_event.is_set():
                    break
                if self._reconnect_event.is_set():
                    continue
                if rc_reason == "lan_reprobe_handover":
                    continue
                if rc_reason == "auth_failed":
                    auth_fail_streak += 1
                    err_msg = "Bambu Cloud session expired or rejected (MQTT auth) — please sign in again."
                    self.state["cloud_session_expired"] = True
                    self.state["cloud_session_error"] = err_msg
                    mark_cloud_session_expired(err_msg)
                    logger.warning("Bambu Cloud MQTT auth rejected — marked session expired.")
                else:
                    auth_fail_streak = 0
            else:
                auth_fail_streak = 1 if lan_attempted_auth_fail else 0

            if self._mqtt_client is None and self.state.get("printer_online"):
                self._mark_disconnected()

            if not self._stop_event.is_set() and not self._reconnect_event.is_set():
                if not attempted or lan_attempted_auth_fail or auth_fail_streak:
                    wait_sec = 60.0 if self.state.get("cloud_session_expired") else (5.0 if auth_fail_streak < 3 else 15.0)
                else:
                    if self._last_rx_mono >= cycle_start and time.monotonic() - cycle_start >= 15.0:
                        failures = 0
                    wait_sec = (0.25, 0.75, 1.5, 3.0, 5.0)[min(failures, 4)]
                    failures += 1
                await self._wait_for_reconnect(wait_sec)

    async def _run_rest_driver_polling_loop(self) -> None:
        while not self._stop_event.is_set() and not self._reconnect_event.is_set():
            await self.poll_rest_driver_once()
            gstate = str(self.state.get("gcode_state") or "OFFLINE").upper()
            interval = 2.5 if gstate in ("RUNNING", "PAUSE", "PREPARE") else 5.0
            try:
                await asyncio.wait_for(self._reconnect_event.wait(), timeout=interval)
                break
            except asyncio.TimeoutError:
                pass

    async def poll_rest_driver_once(self) -> dict[str, Any]:
        """Poll Moonraker / PrusaLink / OctoPrint driver once and drive full session & deduction lifecycle."""
        if self._active_driver is None:
            await self.reload_active_printer_meta()
        drv = self._active_driver
        if drv is None or drv.driver_type == "bambu":
            return self.state

        # Refresh mounted spool material hint before querying mm->g math
        conn = await get_db()
        try:
            cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
            prow = await cur_p.fetchone()
            if prow:
                p_keys = prow.keys()
                msid = prow["mounted_spool_id"] if "mounted_spool_id" in p_keys else None
                self.state["mounted_spool_id"] = int(msid) if msid is not None else None
                sp_row = None
                if msid is not None:
                    cur_s = await conn.execute("SELECT material FROM spools WHERE id = ? AND archived = 0", (int(msid),))
                    sp_row = await cur_s.fetchone()
                if sp_row is None:
                    sp_row = await resolve_spool_for_slot(conn, int(prow["id"]), EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
                if sp_row and sp_row["material"]:
                    drv.material_hint = str(sp_row["material"])
        finally:
            await conn.close()

        tel = await drv.get_status()
        detached_jobs: list[tuple[ActivePrintSession, str]] = []
        async with self._mqtt_payload_lock:
            self._inside_mqtt_lock = True
            try:
                if drv is not self._active_driver:
                    return self.state
                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                if not tel.online:
                    self._set_printer_offline(
                        reason=tel.error_message or (
                            "Brak połączenia z drukarką" if self._is_pl() else "Printer unreachable"
                        ),
                        keep_broker=False,
                        broadcast=False,
                    )
                    await self.broadcast("state")
                    return self.state

                self._set_printer_online(drv.driver_type, now_iso=now_iso, broadcast=False)
                self.state["last_message_at"] = now_iso
                self.state["last_report_ms"] = int(time.time() * 1000)
                if tel.firmware_version:
                    self.state["firmware_version"] = tel.firmware_version

                self.state["nozzle_temp"] = tel.nozzle_temp
                self.state["nozzle_target"] = tel.nozzle_target
                self.state["bed_temp"] = tel.bed_temp
                self.state["bed_target"] = tel.bed_target
                self.state["chamber_temp"] = tel.chamber_temp
                self.state["progress_pct"] = tel.progress_pct
                self.state["current_layer"] = tel.layer
                self.state["total_layers"] = tel.total_layers
                self.state["remaining_minutes"] = tel.remaining_minutes
                self.state["filament_used_mm"] = tel.filament_used_mm
                self.state["filament_used_g"] = tel.filament_used_g
                if tel.job_name:
                    self.state["subtask_name"] = tel.job_name
                if tel.gcode_file:
                    self.state["gcode_file"] = tel.gcode_file

                if self.state.get("plate_cleared") and (
                    tel.state in ("PREPARE", "RUNNING", "PAUSE", "SLICING")
                    or (tel.job_name and tel.job_name != self._cleared_subtask)
                ):
                    self.state["plate_cleared"] = False
                    self.state["finish_ready_to_clear"] = False
                    self._cleared_subtask = ""

                new_state = tel.state
                prev_state = self._last_gcode_state
                if self.state.get("plate_cleared") and new_state in ("FINISH", "FAILED", "IDLE"):
                    self.state["gcode_state"] = "IDLE"
                    self.state["state_pl"] = self._state_label("IDLE")
                    self.state["stage_pl"] = "Gotowa na kolejny wydruk" if self._is_pl() else "Ready for next print"
                    self.state["progress_pct"] = 0
                    self.state["current_layer"] = 0
                    self.state["total_layers"] = 0
                    self.state["remaining_minutes"] = 0
                    self.state["subtask_name"] = ""
                    new_state = "IDLE"
                else:
                    self.state["gcode_state"] = new_state
                    self.state["state_pl"] = self._state_label(new_state)
                    if new_state == "IDLE":
                        self.state["stage_pl"] = "Gotowa do druku" if self._is_pl() else "Ready to print"
                    elif new_state == "RUNNING":
                        self.state["stage_pl"] = "Drukowanie" if self._is_pl() else "Printing"
                    elif new_state == "PAUSE":
                        self.state["stage_pl"] = "Wstrzymano" if self._is_pl() else "Paused"
                    elif new_state == "FINISH":
                        if self.state.get("subtask_name"):
                            self.state["last_finished_title"] = self.state["subtask_name"]
                        self.state["stage_pl"] = "Wydruk ukończony" if self._is_pl() else "Print finished"
                    elif new_state == "FAILED":
                        self.state["stage_pl"] = "Wydruk przerwany" if self._is_pl() else "Print stopped"

                # Record peak filament usage BEFORE state transition finalizes a cancelled/finished session!
                if self._active_session is not None and not self._active_session.finalized:
                    if tel.filament_used_mm > self._active_session.max_filament_mm:
                        self._active_session.max_filament_mm = tel.filament_used_mm
                    if tel.filament_used_g > self._active_session.max_filament_g:
                        self._active_session.max_filament_g = tel.filament_used_g

                if new_state != prev_state or not self._initial_state_seen:
                    was_initial = not self._initial_state_seen
                    await self._on_gcode_state_update(prev_state, new_state)
                    self._last_gcode_state = new_state
                    self._initial_state_seen = True
                    if not was_initial and new_state in ("PREPARE", "RUNNING", "PAUSE"):
                        if new_state != "PREPARE" and 0 < tel.progress_pct < 99:
                            self.state["progress_pct"] = tel.progress_pct
                            self.state["current_layer"] = tel.layer
                            self.state["total_layers"] = tel.total_layers
                            self.state["remaining_minutes"] = tel.remaining_minutes
                            self.state["filament_used_mm"] = tel.filament_used_mm
                            self.state["filament_used_g"] = tel.filament_used_g
                            await self._update_active_session_metrics()
                    elif self._active_session is not None and not self._active_session.finalized:
                        if tel.filament_used_mm > self._active_session.max_filament_mm:
                            self._active_session.max_filament_mm = tel.filament_used_mm
                        if tel.filament_used_g > self._active_session.max_filament_g:
                            self._active_session.max_filament_g = tel.filament_used_g
                elif self._active_session is not None:
                    await self._update_active_session_metrics()

                await self._tick_runtime_counter()
                await self._check_bed_cooldown()
                await self.broadcast("state")
            finally:
                self._inside_mqtt_lock = False
                if self._deferred_finalizations:
                    detached_jobs = list(self._deferred_finalizations)
                    self._deferred_finalizations.clear()

        for sess_fin, out_fin in detached_jobs:
            self._spawn_finalize_task(sess_fin, out_fin)
        if detached_jobs or any(not t.done() for t in getattr(self, "_finalizing_tasks", ())):
            try:
                await self.wait_for_finalizations(timeout=10.0)
            except Exception as exc:
                logger.debug("REST driver wait_for_finalizations timed out/failed: %s", exc)
        return self.state

    async def _run_single_mqtt_session(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        serial: str,
        mode: str,
        max_duration_sec: float | None = None,
    ) -> str:
        disconnected_ev = asyncio.Event()
        exit_reason = {"reason": "disconnected"}
        loop = asyncio.get_running_loop()

        client_id = f"bambuspool_{mode}_{secrets.token_hex(4)}"
        # Only the supervisor owns retries. Paho's second retry loop can keep
        # the previous printer alive after a switch and delay loop_stop().
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, protocol=mqtt.MQTTv311,
                             reconnect_on_failure=False)
        client.connect_timeout = 2.5 if mode == "lan" else 5.0
        client.username_pw_set(username, password)

        tls_ctx = ssl.create_default_context()
        if mode == "lan":
            tls_ctx.check_hostname = False
            tls_ctx.verify_mode = ssl.CERT_NONE
        client.tls_set_context(tls_ctx)

        session_meta: dict[str, Any] = {
            "connect_mono": 0.0,
            "last_rx_mono": 0.0,
            "last_probe_mono": 0.0,
            "has_state": False,
        }

        def _safe_call_soon(fn: Any, *args: Any) -> None:
            if not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(fn, *args)
                except RuntimeError:
                    pass

        def _is_current_session(cl: mqtt.Client) -> bool:
            return cl is self._mqtt_client and str(self.state.get("serial_number") or "") == str(serial or "")

        def on_connect(cl: mqtt.Client, _userdata: Any, _flags: Any, reason_code: Any, _props: Any = None) -> None:
            if not _is_current_session(cl):
                _safe_call_soon(disconnected_ev.set)
                return
            rc_val = getattr(reason_code, "value", reason_code)
            is_failure = getattr(reason_code, "is_failure", bool(rc_val != 0))
            if is_failure:
                rc_str = str(reason_code).lower()
                if "not authorized" in rc_str or "bad user" in rc_str or rc_val in (4, 5, 134, 135):
                    exit_reason["reason"] = "auth_failed"
                else:
                    exit_reason["reason"] = f"rc_{rc_val}"
                _safe_call_soon(disconnected_ev.set)
                return

            logger.info("Connected to %s broker for printer %s (%s:%d)", mode.upper(), serial, host, port)
            session_meta["connect_mono"] = time.monotonic()
            cl.subscribe(f"device/{serial}/report", qos=0)
            self._request_initial_push(cl, serial)
            # Authentication can succeed before a subscription delivers any readings.
            _safe_call_soon(lambda: _is_current_session(cl) and self._mark_broker_connected(mode))

        def on_disconnect(cl: mqtt.Client, _userdata: Any, _flags: Any, reason_code: Any, _props: Any = None) -> None:
            rc_str = str(reason_code).lower()
            if "not authorized" in rc_str or "bad user" in rc_str:
                exit_reason["reason"] = "auth_failed"
            _safe_call_soon(lambda: _is_current_session(cl) and self._mark_disconnected())
            _safe_call_soon(disconnected_ev.set)

        def on_message(cl: mqtt.Client, _userdata: Any, msg: mqtt.MQTTMessage) -> None:
            if not _is_current_session(cl) or msg.topic != f"device/{serial}/report":
                return
            try:
                data = json.loads(msg.payload.decode("utf-8", errors="ignore"))
            except Exception:
                return
            if not isinstance(data, dict):
                return
            if has_printer_reading(data.get("print")):
                now_m = time.monotonic()
                session_meta["last_rx_mono"] = now_m
                self._last_rx_mono = now_m
                session_meta["has_state"] = True
            _safe_call_soon(
                lambda d=data, c=cl, sn=serial: _is_current_session(c)
                and asyncio.create_task(self._handle_mqtt_payload(d, source_client=c, source_serial=sn))
            )

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message

        # A Wi-Fi route can vanish without a FIN/RST. Paho detects a missing
        # PINGRESP after roughly two keepalive intervals on an idle link.
        keepalive_sec = 5 if mode == "lan" else 30
        opening = loop.run_in_executor(None, lambda: client.connect(host, port, keepalive=keepalive_sec))
        changed = asyncio.create_task(self._reconnect_event.wait())

        def _discard_opening(future: asyncio.Future[Any]) -> None:
            if not future.cancelled():
                future.exception()  # Consume a failed handshaking socket after a switch.
                self._close_mqtt_client(client)

        try:
            await asyncio.wait([opening, changed], return_when=asyncio.FIRST_COMPLETED,
                               timeout=4.0 if mode == "lan" else 10.0)
            if self._stop_event.is_set() or self._reconnect_event.is_set():
                opening.add_done_callback(_discard_opening)
                return "reconnecting" if self._reconnect_event.is_set() else "disconnected"
            if not opening.done():
                opening.add_done_callback(_discard_opening)
                if mode == "lan":
                    self.state["lan_error"] = "LAN MQTT connection timeout"
                return "connect_error"
            opening.result()
            self._mqtt_client = client
            self._active_mqtt_mode = mode
            client.loop_start()
        except asyncio.CancelledError:
            opening.add_done_callback(_discard_opening)
            raise
        except Exception as exc:
            logger.debug("MQTT connect to %s:%d (%s) failed: %s", host, port, mode, exc)
            self.state["lan_error"] = str(exc) if mode == "lan" else self.state.get("lan_error")
            await self._disconnect_mqtt_async(client)
            return "connect_error"
        finally:
            changed.cancel()

        async def _staleness_watchdog() -> None:
            cloud_checked_initial = False
            last_cloud_api_probe_mono = 0.0
            waiting_since = time.monotonic()
            probes = [0.8, 2.5] if mode == "lan" else [3.0]
            while not disconnected_ev.is_set() and not self._stop_event.is_set() and not self._reconnect_event.is_set():
                await asyncio.sleep(0.2 if not session_meta["has_state"] and
                                    (not session_meta["connect_mono"] or probes or mode == "lan") else 5.0)
                if not _is_current_session(client):
                    return
                conn_m = float(session_meta["connect_mono"] or 0.0)
                if conn_m <= 0.0:
                    if time.monotonic() - waiting_since >= (3.0 if mode == "lan" else 8.0):
                        exit_reason["reason"] = "connack_timeout"
                        if mode == "lan":
                            self.state["lan_error"] = "LAN MQTT CONNACK timeout"
                        disconnected_ev.set()
                        return
                    continue
                now_m = time.monotonic()
                if not session_meta["has_state"]:
                    if probes and now_m - conn_m >= probes[0]:
                        probes.pop(0)
                        self._request_initial_push(client, serial, version=False)
                    if mode == "lan" and now_m - conn_m >= 8.0:
                        exit_reason["reason"] = "no_telemetry"
                        self.state["lan_error"] = "LAN MQTT no initial state"
                        disconnected_ev.set()
                        return
                last_rx = float(session_meta["last_rx_mono"] or 0.0)
                is_on = bool(self.state.get("printer_online"))

                if mode == "cloud_mqtt":
                    if not is_on:
                        # No telemetry reply within 12s of Cloud broker connect -> printer is powered off
                        if last_rx <= 0.0 and (now_m - conn_m) >= 12.0 and not cloud_checked_initial:
                            cloud_checked_initial = True
                            last_cloud_api_probe_mono = now_m
                            cloud_on = await self._check_cloud_device_online(serial, password, host)
                            self.state["cloud_device_online"] = cloud_on
                            if not _is_current_session(client):
                                return
                            if float(session_meta["last_rx_mono"] or 0.0) <= 0.0:
                                self._set_printer_offline(
                                    reason=(
                                        "Drukarka wyłączona lub offline (Cloud nasłuchuje)"
                                        if self._is_pl()
                                        else "Printer powered off or offline (Cloud listening)"
                                    ),
                                    keep_broker=True,
                                    broadcast=True,
                                )
                        elif (now_m - max(float(session_meta["last_probe_mono"] or 0.0), last_rx, conn_m)) >= 45.0:
                            session_meta["last_probe_mono"] = now_m
                            self._request_initial_push(client, serial)
                    else:
                        silent_s = now_m - (last_rx or conn_m)
                        if silent_s >= 45.0 and float(session_meta["last_probe_mono"] or 0.0) < (last_rx or conn_m):
                            session_meta["last_probe_mono"] = now_m
                            self._request_initial_push(client, serial)
                        elif silent_s >= 65.0 and (now_m - last_cloud_api_probe_mono) >= 45.0:
                            last_cloud_api_probe_mono = now_m
                            cloud_on = await self._check_cloud_device_online(serial, password, host)
                            self.state["cloud_device_online"] = cloud_on
                            if not _is_current_session(client):
                                return
                            # Re-check whether a report arrived while querying cloud API
                            if (time.monotonic() - float(session_meta["last_rx_mono"] or conn_m)) >= 60.0 and cloud_on is not True:
                                self._set_printer_offline(
                                    reason=(
                                        "Drukarka przeszła w tryb offline (brak odpowiedzi)"
                                        if self._is_pl()
                                        else "Printer went offline (no response)"
                                    ),
                                    keep_broker=True,
                                    broadcast=True,
                                )
                else:
                    # A live broker can keep replying to PING while the print
                    # topic has stopped. Probe just the report, never a control.
                    active = self.state.get("gcode_state") in {"RUNNING", "PREPARE", "PAUSE"}
                    probe_after, drop_after = (10.0, 20.0) if active else (45.0, 65.0)
                    silent_s = now_m - (last_rx or conn_m)
                    if silent_s >= probe_after and float(session_meta["last_probe_mono"] or 0.0) < (last_rx or conn_m):
                        session_meta["last_probe_mono"] = now_m
                        self._request_initial_push(client, serial, version=False)
                    elif silent_s >= drop_after:
                        logger.info("LAN MQTT silent for %.0fs on %s — marking printer offline", silent_s, serial)
                        self.state["lan_error"] = "LAN MQTT heartbeat timeout"
                        disconnected_ev.set()
                        return

        watchdog_task = asyncio.create_task(_staleness_watchdog())
        duration_handover = False
        wait_tasks: list[asyncio.Task[Any]] = []
        try:
            dur_task = asyncio.create_task(asyncio.sleep(max_duration_sec)) if max_duration_sec else None
            wait_tasks = [
                asyncio.create_task(disconnected_ev.wait()),
                asyncio.create_task(self._stop_event.wait()),
                asyncio.create_task(self._reconnect_event.wait()),
            ]
            if dur_task is not None:
                wait_tasks.append(dur_task)
            done_tasks, pending = await asyncio.wait(wait_tasks, return_when=asyncio.FIRST_COMPLETED)
            if dur_task is not None and dur_task in done_tasks and not disconnected_ev.is_set() and not self._stop_event.is_set() and not self._reconnect_event.is_set():
                duration_handover = True
                exit_reason["reason"] = "lan_reprobe_handover"
            if self._reconnect_event.is_set():
                exit_reason["reason"] = "reconnecting"
        finally:
            for wt in wait_tasks:
                if not wt.done():
                    wt.cancel()
            if wait_tasks:
                await asyncio.gather(*wait_tasks, return_exceptions=True)
            watchdog_task.cancel()
            try:
                await watchdog_task
            except asyncio.CancelledError:
                pass
            await self._disconnect_mqtt_async(client)
            if not duration_handover:
                self._mark_disconnected()

        if mode == "lan" and session_meta["has_state"] and exit_reason["reason"] == "disconnected":
            return "telemetry_lost"
        return exit_reason["reason"]

    async def _check_cloud_device_online(self, serial: str, token: str, mqtt_host: str) -> bool | None:
        if not serial or not token:
            return None
        region = "china" if "cn." in str(mqtt_host or "").lower() else "global"
        try:
            devices = await get_bound_devices(token, region=region)
            sn_u = serial.strip().upper()
            for dev in devices or []:
                if str(dev.get("dev_id") or "").strip().upper() == sn_u:
                    if "online" in dev:
                        return bool(dev.get("online"))
        except Exception as exc:
            logger.debug("Cloud device online probe failed: %s", exc)
        return None

    async def _emit_online_offline_notif(self, came_online: bool, mode: str = "") -> None:
        try:
            prefs = await self._get_prefs()
            pref_key = "notify_printer_online" if came_online else "notify_printer_offline"
            if (prefs.get(pref_key) or "true").strip().lower() != "true":
                return
            is_pl = self._is_pl()
            pname = str(self.state.get("name") or self.state.get("model") or "Printer")
            if came_online:
                mode_lbl = "LAN MQTT" if mode == "lan" else ("Cloud MQTT" if mode == "cloud_mqtt" else str(mode or "").upper())
                title = f"🟢 {pname} — Online"
                body = (
                    f"Drukarka jest dostępna ({mode_lbl})." if is_pl else f"Printer is online ({mode_lbl})."
                )
            else:
                title = f"🔴 {pname} — Offline"
                body = (
                    "Drukarka została wyłączona lub utraciła połączenie z siecią."
                    if is_pl
                    else "Printer was powered off or lost network connection."
                )
            await emit_notification(
                category="printer_online" if came_online else "printer_offline",
                severity="success" if came_online else "warning",
                title=title,
                body=body,
                broadcast_ws_cb=self.broadcast_raw,
            )
        except Exception as exc:
            logger.debug("Printer online/offline notification failed: %s", exc)

    def _set_printer_online(self, mode: str, now_iso: str | None = None, broadcast: bool = True) -> None:
        ts = now_iso or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        was_online = bool(self.state.get("printer_online"))
        was_confirmed_before = self._had_confirmed_online
        self._had_confirmed_online = True
        if self._offline_since_mono is not None:
            self._pending_offline_reattach_sec = max(
                float(getattr(self, "_pending_offline_reattach_sec", 0.0) or 0.0),
                time.monotonic() - self._offline_since_mono,
            )
        self._offline_since_mono = None
        self.state["connected"] = True
        self.state["printer_online"] = True
        self.state["broker_connected"] = True
        self.state["awaiting_report"] = False
        self.state["lan_connected"] = mode == "lan" or mode not in ("cloud_mqtt", "disconnected", "cloud_standby", "")
        self.state["cloud_mqtt_connected"] = mode == "cloud_mqtt"
        if mode == "cloud_mqtt":
            self.state["cloud_device_online"] = True
            self.state["cloud_session_expired"] = False
            self.state["cloud_session_error"] = ""
            clear_cloud_session_expired()
        self.state["connection_mode"] = mode or "cloud_mqtt"
        self.state["last_seen"] = ts
        self.state["lan_error"] = None
        if not was_online:
            self.state["online_since"] = ts
            self.state["offline_since"] = None
        if self.state.get("gcode_state") == "OFFLINE":
            self.state["gcode_state"] = "IDLE"
            self.state["state_pl"] = self._state_label("IDLE")
            self.state["stage_pl"] = "Połączono" if self._is_pl() else "Connected"
        if not was_online and was_confirmed_before:
            now_m = time.monotonic()
            if now_m - self._last_status_notif_mono >= 20.0:
                self._last_status_notif_mono = now_m
                try:
                    self._spawn_bg_task(self._emit_online_offline_notif(True, mode), name="notif-online")
                except RuntimeError:
                    pass
        if broadcast:
            try:
                self._spawn_bg_task(self.broadcast("state"), name="broadcast-state")
            except RuntimeError:
                pass

    def _set_printer_offline(
        self,
        reason: str = "",
        keep_broker: bool = False,
        broadcast: bool = True,
    ) -> None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        was_online = bool(self.state.get("printer_online"))
        if self._offline_since_mono is None:
            self._offline_since_mono = time.monotonic()
        self.state["connected"] = False
        self.state["printer_online"] = False
        self.state["broker_connected"] = bool(keep_broker)
        self.state["awaiting_report"] = False
        self.state["lan_connected"] = False
        self.state["cloud_mqtt_connected"] = False
        if keep_broker:
            self.state["cloud_device_online"] = False
        self.state["connection_mode"] = "cloud_standby" if keep_broker else "disconnected"
        if was_online or not self.state.get("offline_since"):
            self.state["offline_since"] = ts
        self.state["online_since"] = None
        self.state["gcode_state"] = "OFFLINE"
        self.state["state_pl"] = self._state_label("OFFLINE")
        self.state["stage_code"] = -1
        self.state["stage_pl"] = reason or (
            "Drukarka wyłączona lub brak połączenia" if self._is_pl() else "Printer offline or unreachable"
        )
        # Clear misleading stale live readings when powered off / disconnected
        self.state["nozzle_temp"] = 0.0
        self.state["nozzle_target"] = 0.0
        self.state["nozzle_2_temp"] = None
        self.state["nozzle_2_target"] = 0.0
        self.state["bed_temp"] = 0.0
        self.state["bed_target"] = 0.0
        self.state["chamber_temp"] = None
        self.state["chamber_target"] = 0.0
        self.state["cooling_fan_pct"] = 0
        self._cancel_active_cool_reconfirm()
        self._cancel_active_cool_sweep()
        self._bed_cooldown_armed = False
        self._bed_cooldown_target_override = None
        self._active_cool_fan_on = False
        self._active_cool_aux_only = False
        self._active_cool_started_mono = None
        self._active_cool_sweep_cfg = None
        self.state["bed_cooldown_waiting"] = False
        self.state["active_bed_cooling"] = False
        self.state["active_bed_sweep"] = False
        self.state["heatbreak_fan_pct"] = 0
        self.state["aux_fan_pct"] = 0
        self.state["chamber_fan_pct"] = 0
        self.state["wifi_signal"] = None
        self.state["remaining_minutes"] = 0
        self._last_running_tick_mono = None
        if was_online:
            now_m = time.monotonic()
            if now_m - self._last_status_notif_mono >= 20.0:
                self._last_status_notif_mono = now_m
                try:
                    self._spawn_bg_task(self._emit_online_offline_notif(False), name="notif-offline")
                except RuntimeError:
                    pass
        if broadcast:
            try:
                self._spawn_bg_task(self.broadcast("state"), name="broadcast-state")
            except RuntimeError:
                pass

    def _mark_broker_connected(self, mode: str) -> None:
        self.state["broker_connected"] = True
        self.state["awaiting_report"] = True
        # A periodic Cloud -> LAN handover can start with the old session still
        # marked online. Don't apply its status to the new transport.
        self.state["connected"] = self.state["printer_online"] = False
        self.state["lan_connected"] = self.state["cloud_mqtt_connected"] = False
        self.state["connection_mode"] = "lan_standby" if mode == "lan" else "cloud_standby"
        self.state["stage_pl"] = "Oczekiwanie na dane drukarki…" if self._is_pl() else "Waiting for printer data…"
        try:
            self._spawn_bg_task(self.broadcast("state"), name="broadcast-state")
        except RuntimeError:
            pass

    def _mark_disconnected(self) -> None:
        self._set_printer_offline(keep_broker=False, broadcast=True)

    async def _tick_runtime_counter(self) -> None:
        mono = time.monotonic()
        gstate_cur = str(self.state.get("gcode_state") or "").upper()
        sess = self._active_session
        if gstate_cur == "RUNNING":
            if self.state.get("printer_id") is not None:
                self._runtime_printer_id = int(self.state["printer_id"])
            if self._last_running_tick_mono is not None:
                delta = mono - self._last_running_tick_mono
                if 0 < delta < 120.0:
                    self._unflushed_runtime_sec += delta
                    if sess is not None and not sess.finalized:
                        sess.runtime_seconds += delta
            self._last_running_tick_mono = mono
            if self._unflushed_runtime_sec >= 60.0:
                await self._flush_runtime_seconds()
        else:
            self._last_running_tick_mono = None
            if gstate_cur == "PAUSE" and sess is not None and not sess.finalized:
                if sess.paused_at_mono is None:
                    sess.paused_at_mono = mono
                paused_so_far = sess.total_paused_sec + max(0.0, mono - sess.paused_at_mono)
                if paused_so_far >= 1800.0 and not sess.prolonged_pause_notified:
                    sess.prolonged_pause_notified = True
                    is_pl = self._is_pl()
                    job = sess.subtask_name or ("Wydruk" if is_pl else "Print job")
                    mins = int(paused_so_far // 60)
                    try:
                        await emit_notification(
                            category="stage",
                            severity="warning",
                            title=(f"⏸️ Długa pauza ({mins} min) — {job}" if is_pl else f"⏸️ Prolonged Pause ({mins} min) — {job}"),
                            body=(
                                f"Wydruk jest wstrzymany od {mins} minut. Czas pauzy nie jest doliczany do czasu druku ani aktywnej energii."
                                if is_pl
                                else f"Print has been paused for {mins} minutes. Idle pause time is excluded from active print duration and extrusion energy."
                            ),
                            broadcast_ws_cb=self.broadcast_raw,
                        )
                    except Exception as exc:
                        logger.debug("Prolonged pause notification failed: %s", exc)
            if self._unflushed_runtime_sec >= 5.0:
                await self._flush_runtime_seconds()

    async def _flush_runtime_seconds(
        self,
        target_printer_id: int | None = None,
        explicit_seconds: int | None = None,
    ) -> None:
        pid = target_printer_id if target_printer_id is not None else (self._runtime_printer_id or self.state.get("printer_id"))
        if explicit_seconds is not None:
            sec_int = int(explicit_seconds)
        else:
            sec_int = int(self._unflushed_runtime_sec)
        if sec_int <= 0 or not pid:
            return
        conn = await get_db()
        try:
            await conn.execute(
                "UPDATE printers SET runtime_seconds = COALESCE(runtime_seconds, 0) + ?, updated_at = datetime('now') WHERE id = ?",
                (sec_int, int(pid)),
            )
            await conn.commit()
            if explicit_seconds is None:
                self._unflushed_runtime_sec = max(0.0, self._unflushed_runtime_sec - sec_int)
        finally:
            await conn.close()

    async def _handle_mqtt_payload(
        self,
        data: dict[str, Any],
        source_client: mqtt.Client | None = None,
        source_serial: str | None = None,
    ) -> None:
        detached_jobs: list[tuple[ActivePrintSession, str]] = []
        try:
            async with self._mqtt_payload_lock:
                if source_client is not None and source_client is not self._mqtt_client:
                    return
                if source_serial and str(self.state.get("serial_number") or "") != str(source_serial):
                    return
                self._inside_mqtt_lock = True
                try:
                    await self._handle_mqtt_payload_locked(data)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug("MQTT payload handler error: %s", exc)
                finally:
                    self._inside_mqtt_lock = False
                    if self._deferred_finalizations:
                        detached_jobs = list(self._deferred_finalizations)
                        self._deferred_finalizations.clear()
        finally:
            for sess, outcome in detached_jobs:
                self._spawn_finalize_task(sess, outcome)

    def _spawn_finalize_task(self, sess: ActivePrintSession, outcome: str) -> asyncio.Task[Any]:
        async def _runner() -> None:
            try:
                await self._finalize_detached_session(sess, outcome)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Detached print finalization failed (%s): %s", outcome, exc)

        task = asyncio.create_task(_runner())
        self._finalizing_tasks.add(task)
        task.add_done_callback(lambda t: self._finalizing_tasks.discard(t))
        return task

    def _spawn_bg_task(self, coro: Any, name: str | None = None) -> asyncio.Task[Any]:
        """Spawn a tracked background task so Python never GCs it mid-run and stop() can cancel/await it cleanly."""
        task = asyncio.create_task(coro, name=name)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return task

    async def wait_for_finalizations(self, timeout: float = 30.0) -> None:
        """Await any background detached print-finalization tasks cleanly without cancelling timed-out tasks."""
        pending = [t for t in list(self._finalizing_tasks) if not t.done()]
        if pending:
            await asyncio.wait(pending, timeout=timeout)

    def _attach_project(self, sess: ActivePrintSession) -> None:
        hint = self._pending_project
        if not hint or not sess or sess.parsed_3mf or not hint.can_attach(self.state,sess):
            return
        self._pending_project = None
        if sess.project_hint and (sess.project_hint.digest != hint.digest
                                  or sess.project_hint.target == hint.target):
            return
        sess.project_hint = hint
        if hint.mapping and any(v >= 0 for v in hint.mapping):
            sess.ams_mapping = list(hint.mapping)
            sess.mapping_from_command = True
        if not sess.ftps_in_flight and sess.ftps_attempted:
            sess.ftps_retry_at = time.monotonic()

    async def _handle_mqtt_payload_locked(self, data: dict[str, Any]) -> None:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        self.state["last_message_at"] = now_iso
        reading = has_printer_reading(data.get("print"))
        if reading:
            self.state["last_report_ms"] = int(time.time() * 1000)
            self.state["last_seen"] = now_iso
            # If the printer returns after being offline for >60s, treat the first telemetry packet as a re-attach
            # so a print that started while offline does not trigger a fake "Print Started" or wipe live progress.
            offline_dur = (
                (time.monotonic() - self._offline_since_mono)
                if self._offline_since_mono is not None
                else 0.0
            )
            pending_reattach = float(getattr(self, "_pending_offline_reattach_sec", 0.0) or 0.0)
            if max(offline_dur, pending_reattach) > 60.0:
                self._initial_state_seen = False
            self._pending_offline_reattach_sec = 0.0
            if not self.state.get("printer_online"):
                mode = self._active_mqtt_mode or ("lan" if self.state.get("lan_connected") else "cloud_mqtt")
                self._set_printer_online(mode, now_iso=now_iso, broadcast=False)

        info_block = data.get("info")
        if isinstance(info_block, dict) and info_block.get("command") == "get_version":
            modules = info_block.get("module") or []
            for mod in modules:
                if isinstance(mod, dict) and mod.get("name") in ("ota", "ap", "mc"):
                    sw = mod.get("sw_ver") or ""
                    if sw:
                        self.state["firmware_version"] = sw
                        self.state["auth_locked_fw_suspected"] = is_bambu_auth_locked_firmware(
                            str(self.state.get("model") or ""), sw
                        )
                        if mod.get("name") == "ota":
                            break
            if not reading:
                await self.broadcast("state")
                return

        # Live detection of Bambu Authorization Control MQTT command rejection
        # (result=fail with verify/authorization reason or err_code=84033547)
        verify_failed, failed_cmd = _payload_has_mqtt_verify_failed(data)
        if verify_failed:
            await self.mark_mqtt_write_blocked("mqtt_verify_failed", failed_cmd)

        pr = data.get("print")
        if not isinstance(pr, dict):
            return

        # Detect HMS_0500_0500_0001_0007 ("MQTT command verification failed") directly from telemetry
        if pr.get("command") == "project_file" and not verify_failed:
            self._pending_project = job_file.announcement(self.state,pr)
            if self._pending_project:
                if self._active_session:
                    self._attach_project(self._active_session)
                return  # A command echo is not a progress report.
            # Preserve mapping support on firmware which sends no file identity.
            pr = {k:pr[k] for k in ("command","ams_mapping","ams_mapping2","use_ams") if k in pr}
        if _hms_has_mqtt_verify_failed(pr.get("hms")):
            await self.mark_mqtt_write_blocked("hms_0500_0500_0001_0007")

        if not reading and not self.state.get("printer_online"):
            return

        if "nozzle_temper" in pr:
            self.state["nozzle_temp"] = _float_or_none(pr.get("nozzle_temper")) or 0.0
        if "nozzle_target_temper" in pr:
            self.state["nozzle_target"] = _float_or_none(pr.get("nozzle_target_temper")) or 0.0
        if "bed_temper" in pr:
            self.state["bed_temp"] = _float_or_none(pr.get("bed_temper")) or 0.0
        if "bed_target_temper" in pr:
            self.state["bed_target"] = _float_or_none(pr.get("bed_target_temper")) or 0.0
        p_spec = self.state.get("printer_spec") or {}
        has_real_chamber = bool(p_spec.get("enclosed") or p_spec.get("chamber_sensor") or p_spec.get("chamber_heater"))
        if not has_real_chamber:
            self.state["chamber_temp"] = None
            self.state["chamber_target"] = 0.0
        else:
            if "chamber_temper" in pr and pr.get("chamber_temper") is not None:
                try:
                    ct_val = round(float(pr["chamber_temper"]), 1)
                    if -20.0 <= ct_val <= 150.0:
                        self.state["chamber_temp"] = ct_val
                except (ValueError, TypeError):
                    pass
            if "chamber_target_temper" in pr or "ctt" in pr:
                raw_ctt = pr.get("chamber_target_temper") if pr.get("chamber_target_temper") is not None else pr.get("ctt")
                if raw_ctt is not None:
                    try:
                        self.state["chamber_target"] = round(float(raw_ctt), 1)
                    except (ValueError, TypeError):
                        pass

        # Dual-nozzle extruder array (Bambu Lab H2D / H2D Laser)
        if "extruder" in pr and isinstance(pr.get("extruder"), dict):
            try:
                ext_info = pr["extruder"].get("info")
                if isinstance(ext_info, list):
                    for ext_head in ext_info:
                        if not isinstance(ext_head, dict):
                            continue
                        head_id = _int_or_none(ext_head.get("id"))
                        raw_t = ext_head.get("temp")
                        cur_t: float | None = None
                        tar_t: float | None = None
                        has_explicit_tar = any(ext_head.get(tk) is not None for tk in ("target_temp", "temp_target", "tar"))
                        if isinstance(raw_t, int) and not isinstance(raw_t, bool) and (raw_t > 65535 or not has_explicit_tar):
                            cur_t = round(float(raw_t & 0xFFFF), 1)
                            tar_t = round(float((raw_t >> 16) & 0xFFFF), 1)
                        elif raw_t is not None and not isinstance(raw_t, bool):
                            cur_t = round(float(raw_t), 1)
                        for tk in ("target_temp", "temp_target", "tar"):
                            if ext_head.get(tk) is not None:
                                tar_t = round(float(ext_head[tk]), 1)
                                break
                        if head_id == 0 and "nozzle_temper" not in pr and cur_t is not None:
                            self.state["nozzle_temp"] = cur_t
                            if tar_t is not None and "nozzle_target_temper" not in pr:
                                self.state["nozzle_target"] = tar_t
                        elif head_id == 1:
                            self.state["dual_nozzle"] = True
                            if cur_t is not None:
                                self.state["nozzle_2_temp"] = cur_t
                            if tar_t is not None:
                                self.state["nozzle_2_target"] = tar_t
            except Exception as exc:
                logger.debug("Dual extruder telemetry parse skipped: %s", exc)
        incoming_gstate = str(pr.get("gcode_state") or "").upper() if pr.get("gcode_state") else ""
        incoming_sub = str(pr.get("subtask_name") or "").strip() if pr.get("subtask_name") is not None else None

        if self.state.get("plate_cleared"):
            if incoming_gstate in ("PREPARE", "RUNNING", "PAUSE", "SLICING") or (
                incoming_sub and incoming_sub != self._cleared_subtask
            ):
                self.state["plate_cleared"] = False
                self.state["finish_ready_to_clear"] = False
                self._cleared_subtask = ""

        # A partial start frame can arrive before the full snapshot. Another job
        # can start without the previous FINISH ever reaching our MQTT client.
        next_sid = str(pr.get("subtask_id") or "").strip()
        old_sid = str(self.state.get("subtask_id") or "").strip()
        next_task = str(pr.get("task_id") or "").strip()
        old_task = str(self.state.get("task_id") or "").strip()
        changed_id = next_sid not in ("", "0") and old_sid not in ("", "0") and next_sid != old_sid
        if next_task not in ("", "0") and old_task not in ("", "0") and next_task != old_task:
            changed_id = True
        if changed_id:
            self.state["task_id"] = ""
        if (
            incoming_gstate in ("PREPARE", "RUNNING", "PAUSE")
            and self._initial_state_seen
            and (self._last_gcode_state in ("IDLE", "FINISH", "FAILED") or changed_id)
        ):
            self.state["subtask_name"] = ""
            self.state["gcode_file"] = ""
            self.state["subtask_id"] = ""
            self.state["task_id"] = ""
            self.state["plate_idx"] = None
            self.state["progress_pct"] = 0
            self.state["current_layer"] = 0
            self.state["total_layers"] = 0
            self.state["remaining_minutes"] = 0
            self.state["plate_cleared"] = False
            self.state["finish_ready_to_clear"] = False
            self._cleared_subtask = ""

        eff_gstate_for_parse = incoming_gstate or self.state["gcode_state"]

        if "wifi_signal" in pr:
            self.state["wifi_signal"] = pr.get("wifi_signal")
        if "mc_percent" in pr:
            raw_pct = max(0, min(100, _int_or_none(pr.get("mc_percent")) or 0))
            if eff_gstate_for_parse == "PREPARE" and raw_pct >= 99:
                raw_pct = 0
            self.state["progress_pct"] = raw_pct
        if "mc_remaining_time" in pr:
            self.state["remaining_minutes"] = max(0, _int_or_none(pr.get("mc_remaining_time")) or 0)
        if "layer_num" in pr:
            raw_layer = max(0, _int_or_none(pr.get("layer_num")) or 0)
            if eff_gstate_for_parse == "PREPARE" and raw_layer > 1 and self.state["progress_pct"] == 0:
                raw_layer = 0
            self.state["current_layer"] = raw_layer
        if "total_layer_num" in pr and (_int_or_none(pr.get("total_layer_num")) or 0) > 0:
            self.state["total_layers"] = _int_or_none(pr.get("total_layer_num")) or 0
        if "subtask_name" in pr and pr.get("subtask_name") is not None:
            self.state["subtask_name"] = str(pr.get("subtask_name") or "").strip()
        if "gcode_file" in pr and pr.get("gcode_file") is not None:
            self.state["gcode_file"] = str(pr.get("gcode_file") or "").strip()
        if "subtask_id" in pr and pr.get("subtask_id") is not None:
            self.state["subtask_id"] = str(pr.get("subtask_id") or "").strip()

        if "plate_idx" in pr:
            self.state["plate_idx"] = _int_or_none(pr["plate_idx"])
        if next_task and next_task != "0":
            self.state["task_id"] = next_task

        # Chamber LED light, Speed mode, and Fans
        if isinstance(pr.get("lights_report"), list):
            for lr in pr["lights_report"]:
                if isinstance(lr, dict) and lr.get("node") == "chamber_light":
                    self.state["chamber_light"] = str(lr.get("mode") or "").lower() == "on"
        if "spd_lvl" in pr and pr["spd_lvl"] is not None:
            try:
                slvl = int(pr["spd_lvl"])
                if slvl in SPEED_LEVEL_PL:
                    self.state["speed_level"] = slvl
                    self.state["speed_label_pl"] = self._speed_label(slvl)
            except (ValueError, TypeError):
                pass
        if "cooling_fan_speed" in pr:
            self.state["cooling_fan_pct"] = _fan_raw_to_pct(pr.get("cooling_fan_speed"))
        if "heatbreak_fan_speed" in pr:
            self.state["heatbreak_fan_pct"] = _fan_raw_to_pct(pr.get("heatbreak_fan_speed"))
        if "big_fan1_speed" in pr:
            self.state["aux_fan_pct"] = _fan_raw_to_pct(pr.get("big_fan1_speed"))
        if "big_fan2_speed" in pr:
            self.state["chamber_fan_pct"] = _fan_raw_to_pct(pr.get("big_fan2_speed"))

        if "hms" in pr:
            raw_hms = pr.get("hms")
            parsed_hms: list[dict[str, Any]] = []
            if isinstance(raw_hms, list):
                for entry in raw_hms:
                    if not isinstance(entry, dict):
                        continue
                    attr_raw = entry.get("attr")
                    code_raw = entry.get("code")
                    try:
                        a_int = int(attr_raw, 16) if isinstance(attr_raw, str) and attr_raw.lower().startswith("0x") else int(attr_raw or 0)
                        c_int = int(code_raw, 16) if isinstance(code_raw, str) and code_raw.lower().startswith("0x") else int(code_raw or 0)
                    except (TypeError, ValueError):
                        a_int, c_int = 0, 0
                    hms_code = f"HMS_{(a_int >> 16) & 0xFFFF:04X}_{a_int & 0xFFFF:04X}_{(c_int >> 16) & 0xFFFF:04X}_{c_int & 0xFFFF:04X}"
                    if a_int == HMS_MQTT_VERIFY_FAILED_ATTR and c_int == HMS_MQTT_VERIFY_FAILED_CODE:
                        continue
                    is_spag = ((a_int >> 16) & 0xFFFF) in (0x0C00, 0x0500) or "spag" in str(entry).lower()
                    parsed_hms.append(
                        {
                            "attr": a_int,
                            "code": c_int,
                            "hms_code": hms_code,
                            "is_spaghetti_related": is_spag,
                        }
                    )
                    if hms_code not in self._hms_notified_keys:
                        if len(self._hms_notified_keys) > 200:
                            self._hms_notified_keys.clear()
                        self._hms_notified_keys.add(hms_code)
                        is_pl_hms = self._is_pl()
                        try:
                            await emit_notification(
                                category="hms",
                                severity="error",
                                title=(f"🚨 Alert HMS ({hms_code})" if is_pl_hms else f"🚨 HMS Printer Alert ({hms_code})"),
                                body=(
                                    f"Drukarka {self._printer_label()} zgłosiła kod błędu {hms_code}."
                                    if is_pl_hms
                                    else f"{self._printer_label()} reported firmware HMS alert {hms_code}."
                                ),
                                broadcast_ws_cb=self.broadcast_raw,
                            )
                        except Exception as exc:
                            logger.debug("HMS notification failed: %s", exc)
            self.state["hms_alerts"] = parsed_hms

        stage_changed_to: int | None = None
        if "stg_cur" in pr:
            try:
                stg = int(pr["stg_cur"])
                if stg != self.state["stage_code"]:
                    stage_changed_to = stg
                self.state["stage_code"] = stg
                self.state["stage_pl"] = self._stage_label(stg, self.state["gcode_state"])
            except (ValueError, TypeError):
                pass

        await self._parse_printer_info(pr)
        if incoming_gstate:
            self.state["gcode_state"] = incoming_gstate
        await self._update_ams_and_trays(pr)

        if incoming_gstate:
            new_state = incoming_gstate
            prev_state = self._last_gcode_state
            self.state["gcode_state"] = new_state
            self.state["state_pl"] = self._state_label(new_state)
            if new_state in ("FINISH", "IDLE", "FAILED"):
                self.state["remaining_minutes"] = 0
                if not self._active_cool_fan_on and "cooling_fan_speed" not in pr:
                    self.state["cooling_fan_pct"] = 0
            if new_state == "IDLE":
                self.state["stage_pl"] = "Gotowa do druku" if self._is_pl() else "Ready to print"
                self.state["finish_ready_to_clear"] = False
            elif new_state == "FINISH":
                if self.state.get("subtask_name"):
                    self.state["last_finished_title"] = self.state["subtask_name"]
                self.state["stage_pl"] = "Wydruk ukończony" if self._is_pl() else "Print finished"
            elif new_state == "FAILED":
                self.state["stage_pl"] = "Wydruk przerwany" if self._is_pl() else "Print stopped"
                self.state["finish_ready_to_clear"] = False

            await self._on_gcode_state_update(prev_state, new_state, initial_report=pr)
            self._last_gcode_state = new_state
            self._initial_state_seen = True
        elif self._active_session is not None:
            await self._update_active_session_metrics()

        # Backfill active_trays_seen when a single-color print transitions from PREPARE -> RUNNING
        sess_tr = self._active_session
        if (sess_tr and not sess_tr.finalized and self.state.get("gcode_state") in ("RUNNING", "PAUSE")
                and _int_or_none(pr.get("stg_cur", self.state.get("stage_code"))) not in (4, 24)):
            from .services.nozzles import diameter
            mm = diameter(pr.get("nozzle_diameter"))
            if mm:
                sess_tr.observed_nozzles.add(mm)
        cur_slot_tr = self.state.get("active_slot")
        if (
            sess_tr is not None
            and not sess_tr.finalized
            and str(self.state.get("gcode_state") or "").upper() in ("RUNNING", "PAUSE")
            and isinstance(cur_slot_tr, dict)
            and cur_slot_tr.get("ams_id") is not None
            and cur_slot_tr.get("slot_id") is not None
        ):
            pair_tr = (int(cur_slot_tr["ams_id"]), int(cur_slot_tr["slot_id"]))
            if not self.is_slot_bypassed(sess_tr.printer_id, *pair_tr):
                sess_tr.observe_material(pair_tr, self.state.get("ams_trays") or {})
            if pair_tr not in sess_tr.active_trays_seen:
                sess_tr.active_trays_seen.append(pair_tr)
            if not sess_tr.tray_log or sess_tr.tray_log[-1][1] != pair_tr:
                if sess_tr.tray_log and int(self.state.get("current_layer") or 0) >= 1:
                    sess_tr.live_ams_swaps += 1
                sess_tr.tray_log.append((int(self.state.get("current_layer") or 0), pair_tr))

        # Track live PREPARE / Flow Dynamics Calibration (stg_cur == 8) during active print,
        # OR idle manual filament Load / Purge (stg_cur == 24) strictly OUTSIDE active prints.
        cur_stg_val = int(self.state.get("stage_code") if self.state.get("stage_code") is not None else -1)
        cur_gstate_up = str(self.state.get("gcode_state") or "").upper()
        is_printing_now = (
            (self._active_session is not None and not self._active_session.finalized)
            or cur_gstate_up in ("RUNNING", "PREPARE", "PAUSE")
        )
        if is_printing_now:
            self._idle_load_active = False
            self._idle_load_tray = None
            if self._active_session is not None and not self._active_session.finalized:
                if cur_stg_val == 8:
                    self._active_session.saw_flow_cali = True
                    self._active_session.saw_prepare_stages = True
                elif cur_stg_val in (1, 2, 3, 7, 14, 15, 22):
                    self._active_session.saw_prepare_stages = True
        else:
            await self._track_idle_manual_load_purge(cur_stg_val)

        s_obj = pr.get("s_obj")
        sess_o = self._active_session
        cur_state_o = str(self.state.get("gcode_state") or "").upper()
        lay_o = int(self.state.get("current_layer") or 0)
        if (
            isinstance(s_obj, list)
            and sess_o is not None
            and not sess_o.finalized
            and cur_state_o in ("RUNNING", "PAUSE")
            and lay_o >= 1
        ):
            # Objects skipped on the printer ("Skip objects"): remember from which layer & progress, plus pre-skip anchor.
            pct_o = float(self.state.get("progress_pct") or 0.0)
            added_skip = False
            for ov in s_obj:
                oid = _int_or_none(ov)
                if oid is not None and self._record_skipped_object(sess_o, oid, lay_o, pct_o):
                    added_skip = True
            if added_skip:
                await self._save_skipped_objects(sess_o)

        if sess_o is not None and not sess_o.finalized:
            await save_feed(sess_o)

        await self._tick_runtime_counter()

        if stage_changed_to is not None and self._active_session is not None and not self._active_session.finalized:
            await self._check_stage_notification(stage_changed_to)

        await self._check_bed_cooldown()

        # Keep clean terminal state & plate_cleared view consistent across periodic MQTT reports
        if self.state.get("plate_cleared"):
            self.state["gcode_state"] = "IDLE"
            self.state["state_pl"] = self._state_label("IDLE")
            self.state["stage_pl"] = "Gotowa na kolejny wydruk" if self._is_pl() else "Ready for next print"
            self.state["progress_pct"] = 0
            self.state["current_layer"] = 0
            self.state["total_layers"] = 0
            self.state["remaining_minutes"] = 0
            if not self._active_cool_fan_on:
                self.state["cooling_fan_pct"] = 0
            self.state["subtask_name"] = ""
            self.state["finish_ready_to_clear"] = False
        elif self.state["gcode_state"] in ("FINISH", "IDLE", "FAILED"):
            self.state["remaining_minutes"] = 0
            if self.state["gcode_state"] == "FINISH":
                prefs_now = await self._get_prefs()
                target_c_now = (
                    self._bed_cooldown_target_override
                    if self._bed_cooldown_target_override is not None
                    else _safe_float_pref(prefs_now, "bed_cooled_temp_c", 35.0)
                )
                auto_clr = (prefs_now.get("auto_clear_finished_after_cooldown") or "true").lower() == "true"
                if self.state.get("subtask_name"):
                    self.state["last_finished_title"] = self.state["subtask_name"]
                if not self._bed_cooldown_armed and float(self.state.get("bed_temp") or 0.0) <= target_c_now:
                    self.state["stage_pl"] = (
                        "Wydruk gotowy — zdejmij ze stołu" if self._is_pl() else "Print ready — remove from build plate"
                    )
                    self.state["finish_ready_to_clear"] = auto_clr
                else:
                    self.state["finish_ready_to_clear"] = False

        mono = time.monotonic()
        if mono - self._last_broadcast_mono >= 0.8 or "gcode_state" in pr:
            self._last_broadcast_mono = mono
            await self.broadcast("state")

    async def _track_idle_manual_load_purge(self, cur_stg: int) -> None:
        """Detect manual Load / Purge (`stg_cur == 24`) performed while printer is IDLE and deduct purge grams once per cycle."""
        now_m = time.monotonic()
        cur_slot = self.state.get("active_slot")
        cur_pair: tuple[int, int] | None = None
        if isinstance(cur_slot, dict) and cur_slot.get("ams_id") is not None and cur_slot.get("slot_id") is not None:
            cur_pair = (int(cur_slot["ams_id"]), int(cur_slot["slot_id"]))

        if cur_stg == 24:
            if not self._idle_load_active:
                self._idle_load_active = True
                self._idle_load_started_mono = now_m
                self._idle_load_tray = cur_pair
                self._idle_load_printer_id = self.state.get("printer_id")
            elif cur_pair is not None:
                # Update tray if Bambu reports the newly loaded tray mid-stage
                self._idle_load_tray = cur_pair
            return

        if not self._idle_load_active:
            return

        # Exited stg_cur == 24 while idle -> complete the manual load/purge cycle
        tray_pair = cur_pair or self._idle_load_tray
        pid = self._idle_load_printer_id or self.state.get("printer_id")
        self._idle_load_active = False
        self._idle_load_tray = None
        self._idle_load_printer_id = None

        # Debounce rapid MQTT reconnect/chatter (min 12s between manual purge deductions)
        if self._last_idle_load_deduct_mono > 0.0 and (now_m - self._last_idle_load_deduct_mono) < 12.0:
            return
        self._last_idle_load_deduct_mono = now_m
        await self._deduct_idle_manual_load_purge(pid, tray_pair)

    async def _deduct_idle_manual_load_purge(
        self,
        printer_id: int | None,
        tray_pair: tuple[int, int] | None,
    ) -> dict[str, Any] | None:
        """Deduct configured manual Load/Purge waste grams from the active tray's spool when idle."""
        conn = await get_db()
        try:
            settings = await get_all_settings(conn)
            enabled = (settings.get("track_manual_load_purge") or "true").lower() == "true"
            purge_g = round(max(0.0, min(10.0, _safe_float_pref(settings, "manual_load_purge_g", 1.0))), 2)
            if not enabled or purge_g <= 0.0:
                return None
            default_cost_kg = _safe_float_pref(settings, "default_cost_per_kg", 60.0)
            is_pl = (settings.get("language") or "en").lower() == "pl"

            spool = None
            ams_id = tray_pair[0] if tray_pair else EXTERNAL_AMS_ID
            slot_id = tray_pair[1] if tray_pair else EXTERNAL_SLOT_ID
            if printer_id is not None:
                cur_sa = await conn.execute(
                    """
                    SELECT s.*
                    FROM slot_assignments sa
                    JOIN spools s ON s.id = sa.spool_id
                    WHERE sa.printer_id = ? AND sa.ams_id = ? AND sa.slot_id = ? AND s.archived = 0
                    LIMIT 1
                    """,
                    (int(printer_id), int(ams_id), int(slot_id)),
                )
                spool = await cur_sa.fetchone()
                if spool is None and ams_id in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2):
                    cur_ms = await conn.execute("SELECT mounted_spool_id FROM printers WHERE id = ?", (int(printer_id),))
                    r_ms = await cur_ms.fetchone()
                    if r_ms and r_ms["mounted_spool_id"] is not None:
                        cur_sp = await conn.execute(
                            "SELECT * FROM spools WHERE id = ? AND archived = 0",
                            (int(r_ms["mounted_spool_id"]),),
                        )
                        spool = await cur_sp.fetchone()
            if spool is None:
                return None

            sp_id = int(spool["id"])
            cost_kg = float(spool["cost_per_kg"]) if spool["cost_per_kg"] is not None else default_cost_kg
            cost_pln = round((purge_g / 1000.0) * cost_kg, 3)
            now_iso = datetime.now(timezone.utc).isoformat()
            slot_lbl = format_slot_label(ams_id, slot_id, self.state.get("ams_type", "ams_lite"))
            title = (
                f"Ręczne ładowanie / płukanie ({slot_lbl})"
                if is_pl
                else f"Manual Load / Purge ({slot_lbl})"
            )

            await conn.execute(
                """
                UPDATE spools
                SET weight_used = ROUND(COALESCE(weight_used, 0.0) + ?, 2),
                    grams_used_since_last_weigh = ROUND(COALESCE(grams_used_since_last_weigh, 0.0) + ?, 2),
                    last_used_at = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (purge_g, purge_g, now_iso, sp_id),
            )
            await conn.execute(
                """
                INSERT INTO spool_usage_logs (
                    spool_id, print_id, printer_id, print_title,
                    grams_used, cost_pln, status, source, created_at
                ) VALUES (?, NULL, ?, ?, ?, ?, 'completed', 'manual_purge', ?)
                """,
                (sp_id, printer_id, title, purge_g, cost_pln, now_iso),
            )
            await conn.commit()
            logger.info("Idle manual Load/Purge (stg_cur=24): deducted %.2fg from spool #%d (%s)", purge_g, sp_id, slot_lbl)
            await self.broadcast("refresh")
            return {"spool_id": sp_id, "grams_deducted": purge_g, "slot_label": slot_lbl}
        except Exception as exc:
            logger.debug("Idle manual load/purge deduction skipped: %s", exc)
            return None
        finally:
            await conn.close()

    async def _check_stage_notification(self, stg: int) -> None:
        sess = self._active_session
        msg_tbl = NOTIFY_STAGE_MESSAGES if self._is_pl() else NOTIFY_STAGE_MESSAGES_EN
        if sess is None or stg in sess.notified_stages or stg not in msg_tbl:
            return
        prefs = await self._get_prefs()
        if (prefs.get("notify_stage_changes") or "true").lower() != "true":
            return

        sess.notified_stages.add(stg)
        title_short, msg_tpl, sev = msg_tbl[stg]
        job = sess.subtask_name or ("Aktywny wydruk" if self._is_pl() else "Active print")
        await emit_notification(
            category="stage",
            severity=sev,
            title=f"{title_short} — {job}",
            body=msg_tpl.format(printer=self._printer_label()),
            broadcast_ws_cb=self.broadcast_raw,
        )

    async def _check_bed_cooldown(self) -> None:
        if self._bed_cooldown_armed and self.state["gcode_state"] in ("RUNNING", "PREPARE"):
            # New print started — cancel sweep & clear active cooling state WITHOUT sending G1/M106/M18 mid-print!
            self._bed_cooldown_armed = False
            self._bed_cooldown_target_override = None
            self._bed_cooldown_start_c = 0.0
            self._cancel_active_cool_reconfirm()
            self._cancel_active_cool_sweep()
            self._active_cool_fan_on = False
            self._active_cool_started_mono = None
            self._active_cool_sweep_cfg = None
            self.state["bed_cooldown_waiting"] = False
            self.state["bed_cooldown_start_temp"] = 0.0
            self.state["bed_cooldown_progress_pct"] = 0
            self.state["active_bed_cooling"] = False
            self.state["active_bed_sweep"] = False
            return

        prefs = await self._get_prefs()
        is_pl = self._is_pl()
        target_c = (
            float(self._bed_cooldown_target_override)
            if self._bed_cooldown_target_override is not None
            else _safe_float_pref(prefs, "bed_cooled_temp_c", 35.0)
        )
        self._bed_cooldown_target_c = target_c
        bed_c = float(self.state.get("bed_temp") or 0.0)

        if not self._bed_cooldown_armed:
            # Keep progress telemetry fresh on FINISH / idle warm bed even when passive alert is not armed
            if self.state.get("gcode_state") not in ("RUNNING", "PREPARE", "PAUSE") and bed_c > 0.0:
                self._sync_bed_cooldown_progress(bed_c, target_c)
            return

        self._sync_bed_cooldown_progress(bed_c, target_c)
        if 1.0 < bed_c <= target_c:
            self.state["bed_cooldown_progress_pct"] = 100
            was_active_fan = bool(self._active_cool_fan_on)
            was_sweep = self._active_cool_sweep_cfg is not None
            self._bed_cooldown_armed = False
            self._bed_cooldown_target_override = None
            self.state["bed_cooldown_waiting"] = False
            if was_active_fan or was_sweep:
                await self._finish_active_cool_and_park(park_head=True)
            else:
                self._cancel_active_cool_reconfirm()
                self._cancel_active_cool_sweep()
            if self.state.get("gcode_state") == "FINISH" and not self.state.get("plate_cleared"):
                self.state["stage_pl"] = (
                    "Wydruk gotowy — zdejmij ze stołu" if is_pl else "Print ready — remove from build plate"
                )
                self.state["finish_ready_to_clear"] = (
                    prefs.get("auto_clear_finished_after_cooldown") or "true"
                ).lower() == "true"
            if (prefs.get("notify_bed_cooled") or "true").lower() == "true":
                job = self._bed_cooldown_title or self.state.get("last_finished_title") or ("ostatni wydruk" if is_pl else "finished print")
                if was_sweep:
                    fan_suffix = (
                        " Wentylator wyłączony, głowica zaparkowana z boku, stół wysunięty."
                        if is_pl
                        else " Cooling fan off, toolhead parked aside, build plate presented."
                    )
                elif was_active_fan:
                    fan_suffix = (
                        " Wentylator chłodzący został automatycznie wyłączony."
                        if is_pl
                        else " Cooling fan was turned off automatically."
                    )
                else:
                    fan_suffix = ""
                await emit_notification(
                    category="bed_cooled",
                    severity="success",
                    title=(f"❄️ Stół wystygł ({bed_c:.1f}°C)!" if is_pl else f"❄️ Build Plate Cooled ({bed_c:.1f}°C)!"),
                    body=(
                        f"Możesz bezpiecznie zdjąć „{job}” z płyty PEI — model powinien sam lekko odejść.{fan_suffix}"
                        if is_pl
                        else f"Safe to remove '{job}' from the build plate — part should release cleanly.{fan_suffix}"
                    ),
                    broadcast_ws_cb=self.broadcast_raw,
                )
            if (was_active_fan or self.is_mqtt_write_restricted()) and (prefs.get("blink_led_on_finish") or "false").lower() == "true" and self.supports_chamber_light():
                try:
                    self._spawn_bg_task(self.blink_chamber_light(3), name="blink-chamber-light")
                except Exception as exc:
                    logger.debug("Could not schedule post-cool LED blink task: %s", exc)
            return

        if (
            self._active_cool_fan_on
            and self._active_cool_started_mono is not None
            and (time.monotonic() - self._active_cool_started_mono) >= 1500.0
        ):
            self._bed_cooldown_armed = False
            self._bed_cooldown_target_override = None
            self.state["bed_cooldown_waiting"] = False
            await self._finish_active_cool_and_park(park_head=True)
            if self.state.get("gcode_state") == "FINISH" and not self.state.get("plate_cleared"):
                self.state["stage_pl"] = (
                    "Wydruk gotowy — limit czasu chłodzenia" if is_pl else "Print ready — cooling timeout reached"
                )
            await emit_notification(
                category="bed_cooled",
                severity="info",
                title=(
                    f"⏱️ Zakończono aktywne chłodzenie ({bed_c:.1f}°C)"
                    if is_pl
                    else f"⏱️ Active Bed Cooling Stopped ({bed_c:.1f}°C)"
                ),
                body=(
                    f"Minął bezpieczny limit 25 min — wyłączono wentylator (stół: {bed_c:.1f}°C, cel: {target_c:.0f}°C)."
                    if is_pl
                    else f"25-minute safety limit reached — cooling fan turned off (bed: {bed_c:.1f}°C, target: {target_c:.0f}°C)."
                ),
                broadcast_ws_cb=self.broadcast_raw,
            )
            return

        if self._active_cool_fan_on and bed_c > target_c:
            if self._active_cool_sweep_cfg is not None:
                self.state["stage_pl"] = (
                    f"❄️💨 Omiatanie +10 mm nad modelem: {bed_c:.0f}°C → {target_c:.0f}°C"
                    if is_pl
                    else f"❄️💨 Sweeping +10 mm over model: {bed_c:.0f}°C → {target_c:.0f}°C"
                )
            else:
                self.state["stage_pl"] = (
                    f"❄️ Aktywne chłodzenie stołu: {bed_c:.0f}°C → {target_c:.0f}°C"
                    if is_pl
                    else f"❄️ Active bed cooling: {bed_c:.0f}°C → {target_c:.0f}°C"
                )


    async def _update_ams_and_trays(self, pr: dict[str, Any]) -> None:
        ams_block = pr.get("ams")
        trays_updated = False

        if "filam_bak" in pr:
            self.state["ams_backup_groups"] = self.decode_filam_bak_groups(pr.get("filam_bak"))
        if "auto_switch_filament" in pr and pr.get("auto_switch_filament") is not None:
            self.state["ams_auto_switch"] = bool(pr.get("auto_switch_filament"))

        if isinstance(ams_block, dict):
            if "insert_flag" in ams_block and ams_block.get("insert_flag") is not None:
                self.state["ams_rfid_insert_read"] = bool(ams_block.get("insert_flag"))
            if "power_on_flag" in ams_block and ams_block.get("power_on_flag") is not None:
                self.state["ams_rfid_startup_read"] = bool(ams_block.get("power_on_flag"))
            if "tray_now" in ams_block and ams_block["tray_now"] is not None:
                self._apply_tray_now(ams_block["tray_now"])

            ams_units = ams_block.get("ams")
            if isinstance(ams_units, list):
                for unit in ams_units:
                    if not isinstance(unit, dict):
                        continue
                    try:
                        ams_id = int(unit.get("id") or 0)
                    except (ValueError, TypeError):
                        ams_id = 0

                    hum_idx = _int_or_none(unit.get("humidity"))
                    hum_pct = _int_or_none(unit.get("humidity_raw"))
                    temp_c = _float_or_none(unit.get("temp"))
                    dry_time_val = _int_or_none(unit.get("dry_time"))
                    prev_u = dict(self.state["ams_units_info"].get(str(ams_id)) or {"id": ams_id})
                    prev_u["id"] = ams_id
                    if hum_idx is not None:
                        prev_u["humidity_idx"] = hum_idx
                    elif "humidity_idx" not in prev_u:
                        prev_u["humidity_idx"] = None
                    if hum_pct is not None:
                        prev_u["humidity_pct"] = hum_pct
                    elif "humidity_pct" not in prev_u:
                        prev_u["humidity_pct"] = None
                    if temp_c is not None:
                        prev_u["temp_c"] = temp_c
                    elif "temp_c" not in prev_u:
                        prev_u["temp_c"] = None
                    if dry_time_val is not None:
                        prev_u["dry_time_min"] = int(dry_time_val)
                    elif "dry_time_min" not in prev_u:
                        prev_u["dry_time_min"] = 0
                    self.state["ams_units_info"][str(ams_id)] = prev_u

                    def _parse_exist_bits(raw_bits: Any) -> int | None:
                        if raw_bits is None or isinstance(raw_bits, bool):
                            return None
                        if isinstance(raw_bits, int):
                            return raw_bits
                        s_bits = str(raw_bits).strip()
                        if not s_bits:
                            return None
                        try:
                            return int(s_bits, 16)
                        except ValueError:
                            return None

                    global_exist_mask = _parse_exist_bits(ams_block.get("tray_exist_bits"))
                    unit_exist_mask = _parse_exist_bits(unit.get("tray_exist_bits"))

                    def _slot_present_from_mask(s_id: int) -> bool | None:
                        if unit_exist_mask is not None:
                            return bool(unit_exist_mask & (1 << s_id))
                        if global_exist_mask is not None and 0 <= ams_id < 4 and 0 <= s_id < 4:
                            return bool(global_exist_mask & (1 << (ams_id * 4 + s_id)))
                        return None

                    reported_slots: set[int] = set()
                    empty_syncs: list[tuple[int, int, dict[str, Any]]] = []
                    present_syncs: list[tuple[int, int, dict[str, Any]]] = []
                    raw_unit_trays = unit.get("tray")
                    for raw_t in (raw_unit_trays if isinstance(raw_unit_trays, list) else []):
                        if not isinstance(raw_t, dict):
                            continue
                        try:
                            slot_id = int(raw_t.get("id") or 0)
                        except (ValueError, TypeError):
                            continue
                        reported_slots.add(slot_id)
                        mask_present = _slot_present_from_mask(slot_id)
                        is_empty_report = set(raw_t.keys()) <= {"id"}
                        if mask_present is False or (mask_present is None and is_empty_report):
                            self._raw_trays.pop(f"{ams_id}:{slot_id}", None)
                            self._last_rfid_sig.pop((ams_id, slot_id), None)
                            self._last_bambu_slot_sig.pop((ams_id, slot_id), None)
                            t = {}
                            present = False
                        else:
                            t = self._merge_raw_tray(ams_id, slot_id, raw_t)
                            present = True if mask_present is True else bool(t.get("tray_type") or _is_real_rfid(t.get("tray_uuid")))

                        tray_info = self._build_tray_dict(ams_id, slot_id, t, present=present)
                        self.state["ams_trays"][f"{ams_id}:{slot_id}"] = tray_info
                        trays_updated = True
                        if present:
                            present_syncs.append((ams_id, slot_id, tray_info))
                        else:
                            empty_syncs.append((ams_id, slot_id, tray_info))

                    unit_slots = 1 if ams_id >= AMS_HT_BASE_ID else 4
                    for slot_id in range(unit_slots):
                        if slot_id not in reported_slots and _slot_present_from_mask(slot_id) is False:
                            key = f"{ams_id}:{slot_id}"
                            self._raw_trays.pop(key, None)
                            self._last_rfid_sig.pop((ams_id, slot_id), None)
                            self._last_bambu_slot_sig.pop((ams_id, slot_id), None)
                            empty_info = {
                                "ams_id": ams_id,
                                "slot_id": slot_id,
                                "present": False,
                                "tray_type": "",
                                "tray_sub_brands": "",
                                "rgba": "FFFFFFFF",
                                "hex": "#FFFFFF",
                                "tag_uid": "",
                                "tray_uuid": "",
                                "is_rfid": False,
                                "remain": -1,
                            }
                            self.state["ams_trays"][key] = empty_info
                            empty_syncs.append((ams_id, slot_id, empty_info))

                    # Clear unloaded slots FIRST so a spool moved from another slot is freed before matching.
                    for u_id, s_id, t_info in empty_syncs:
                        await self._sync_bambu_slot(u_id, s_id, t_info)
                        self._observe_tray_drift_sample(u_id, s_id, t_info)
                    for u_id, s_id, t_info in present_syncs:
                        await self._sync_bambu_slot(u_id, s_id, t_info)
                        self._observe_tray_drift_sample(u_id, s_id, t_info)

        if "use_ams" in pr and pr.get("use_ams") is not None:
            self.state["use_ams"] = bool(pr.get("use_ams"))
        # Three sources, one normalised form (global tray index list, -1 = unused):
        #  * structured "ams_mapping2": [{ams_id, slot_id}, ...] (H2D / H2C / H3C);
        #  * echoed print command (command == project_file) "ams_mapping": plain global indices
        #    (ams_id*4 + slot, 254/255 external, -1 unused) — the user's exact choice; preferred;
        #  * status field "mapping": "snow" encoded, (ams_id << 8) | slot, 0xFFFF = unused.
        def _parse_ams_mapping2(raw_m2: Any) -> list[int]:
            if not isinstance(raw_m2, list):
                return []
            out_m2: list[int] = []
            for item in raw_m2:
                if not isinstance(item, dict):
                    out_m2.append(-1)
                    continue
                a_id = _int_or_none(item.get("ams_id"))
                s_id = _int_or_none(item.get("slot_id"))
                if a_id is None or s_id is None or a_id < 0 or s_id < 0:
                    out_m2.append(-1)
                elif a_id in (254, 255):
                    out_m2.append(254 if s_id == 0 else 253)
                elif a_id >= AMS_HT_BASE_ID:
                    out_m2.append(a_id)
                elif a_id < 16 and s_id < 4:
                    out_m2.append(a_id * 4 + s_id)
                else:
                    out_m2.append(-1)
            return out_m2

        raw_mapping = None
        parsed_m2 = _parse_ams_mapping2(pr.get("ams_mapping2"))
        has_valid_m2 = any(v >= 0 for v in parsed_m2)
        is_cmd_mapping = str(pr.get("command") or "") == "project_file" and (
            has_valid_m2 or isinstance(pr.get("ams_mapping"), list)
        )
        cmd_map_fresh = (
            (self._active_session is not None and self._active_session.mapping_from_command)
            or (self._ams_mapping_from_command and (time.monotonic() - self._ams_mapping_mono) < 180.0)
        )
        if has_valid_m2 and (is_cmd_mapping or not cmd_map_fresh):
            raw_mapping = parsed_m2
        elif is_cmd_mapping or (isinstance(pr.get("ams_mapping"), list) and not cmd_map_fresh):
            cand_m: list[int] = []
            for mv in pr["ams_mapping"]:
                mi = _int_or_none(mv)
                if mi is None:
                    cand_m.append(-1)
                elif mi == 255:
                    cand_m.append(254)
                else:
                    cand_m.append(mi)
            # Reject dummy all-zero legacy ams_mapping like [0, 0, 0, 0] sent alongside ams_mapping2 on H2D/H3C.
            if not (len(cand_m) > 1 and all(v == 0 for v in cand_m)):
                raw_mapping = cand_m
        elif isinstance(pr.get("mapping"), list) and not cmd_map_fresh:
            cand_s = [snow_to_global_tray(mv) for mv in pr["mapping"]]
            if not (len(cand_s) > 1 and all(v == 0 for v in cand_s)):
                raw_mapping = cand_s
        if isinstance(raw_mapping, list) and raw_mapping and len(raw_mapping) <= 64 and any(v >= 0 for v in raw_mapping):
            parsed_map = raw_mapping
            self._ams_mapping_from_command = bool(is_cmd_mapping)
            if self._active_session is not None and is_cmd_mapping:
                self._active_session.mapping_from_command = True
            self.state["ams_mapping"] = parsed_map
            self._ams_mapping_mono = time.monotonic()
            if self._active_session is not None and not self._active_session.finalized:
                self._active_session.ams_mapping = parsed_map
                if self._active_session.gcode is not None and not self._active_session.mapping_warned:
                    await self._check_filament_mismatch(self._active_session)
        if "tray_now" in pr and pr["tray_now"] is not None:
            self._apply_tray_now(pr["tray_now"])

        vt = pr.get("vt_tray")
        if isinstance(vt, dict):
            vt = self._merge_raw_tray(EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, vt)
            has_type = bool((vt.get("tray_type") or "").strip())
            ext_info = self._build_tray_dict(EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, vt, present=has_type)
            self.state["ams_trays"][f"{EXTERNAL_AMS_ID}:{EXTERNAL_SLOT_ID}"] = ext_info
            trays_updated = True
            await self._sync_bambu_slot(EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, ext_info)
        elif isinstance(vt, list) and vt:
            if isinstance(vt[0], dict):
                vt0 = self._merge_raw_tray(EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, vt[0])
                has_type = bool((vt0.get("tray_type") or "").strip())
                ext_info = self._build_tray_dict(EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, vt0, present=has_type)
                self.state["ams_trays"][f"{EXTERNAL_AMS_ID}:{EXTERNAL_SLOT_ID}"] = ext_info
                trays_updated = True
                await self._sync_bambu_slot(EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, ext_info)
            if len(vt) >= 2 and isinstance(vt[1], dict):
                vt1 = self._merge_raw_tray(EXTERNAL_AMS_ID_2, 0, vt[1])
                has_type_2 = bool((vt1.get("tray_type") or "").strip())
                ext_info_2 = self._build_tray_dict(EXTERNAL_AMS_ID_2, 0, vt1, present=has_type_2)
                self.state["ams_trays"][f"{EXTERNAL_AMS_ID_2}:0"] = ext_info_2
                trays_updated = True
                await self._sync_bambu_slot(EXTERNAL_AMS_ID_2, 0, ext_info_2)

        if trays_updated:
            if self._ws_clients:
                await self.broadcast("slots_updated")

    def _apply_tray_now(self, raw_val: Any) -> None:
        try:
            t_now = int(str(raw_val))
        except (ValueError, TypeError):
            return
        self.state["tray_now"] = t_now
        slot_pair: tuple[int, int] | None = None
        if t_now == 255:
            self.state["active_slot"] = None
            return
        if t_now == 254:
            slot_pair = (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
        elif t_now == 253:
            slot_pair = (EXTERNAL_AMS_ID_2, 0)
        elif 0 <= t_now < 64:
            slot_pair = (t_now // 4, t_now % 4)
        elif AMS_HT_BASE_ID <= t_now < 253:
            slot_pair = (t_now, 0)
        elif t_now >= AMS_HT_BASE_ID * 4:
            slot_pair = (t_now // 4, t_now % 4)

        if slot_pair is not None:
            self.state["active_slot"] = {"ams_id": slot_pair[0], "slot_id": slot_pair[1]}
            sess_t = self._active_session
            cur_layer = int(self.state.get("current_layer") or 0)
            gstate = str(self.state.get("gcode_state") or "").upper()
            # During PREPARE / layer 0, Bambu often still broadcasts the previous print's tray_now before loading the
            # new spool. Only record into active_trays_seen once extrusion has started (RUNNING or layer >= 1).
            extruding_started = (cur_layer >= 1) or (gstate == "RUNNING")
            if sess_t is not None and not sess_t.finalized and extruding_started:
                if slot_pair not in sess_t.active_trays_seen:
                    sess_t.active_trays_seen.append(slot_pair)
                # Timeline of which tray fed from which layer (AMS backup switches are split by it at the end).
                if not sess_t.tray_log or sess_t.tray_log[-1][1] != slot_pair:
                    sess_t.tray_log.append((cur_layer, slot_pair))

    def _merge_raw_tray(self, ams_id: int, slot_id: int, raw: dict[str, Any]) -> dict[str, Any]:
        key = f"{ams_id}:{slot_id}"
        merged = dict(self._raw_trays.get(key) or {})
        raw_tu = str(raw.get("tray_uuid") or "").strip().upper() if ("tray_uuid" in raw and raw.get("tray_uuid") is not None) else None
        raw_tag = str(raw.get("tag_uid") or "").strip().upper() if ("tag_uid" in raw and raw.get("tag_uid") is not None) else None
        old_tu = str(merged.get("tray_uuid") or "").strip().upper()
        has_new_real_rfid = bool((raw_tu and _is_real_rfid(raw_tu)) or (raw_tag and _is_real_rfid(raw_tag)))

        # Detect material / product-line change even on incremental Bambu Studio/Handy packets that omit tray_uuid
        # (e.g. user takes an RFID PLA spool off AMS Lite spindle and feeds PETG Basic straight into the PTFE inlet).
        old_type = str(merged.get("tray_type") or "").strip().upper().split(" ")[0]
        new_type = str(raw.get("tray_type") or "").strip().upper().split(" ")[0] if raw.get("tray_type") else ""
        old_idx = str(merged.get("tray_info_idx") or "").strip().upper()
        new_idx = str(raw.get("tray_info_idx") or "").strip().upper() if raw.get("tray_info_idx") else ""
        old_sub = str(merged.get("tray_sub_brands") or "").strip().lower()
        new_sub = str(raw.get("tray_sub_brands") or "").strip().lower() if raw.get("tray_sub_brands") else ""
        material_or_preset_changed = bool(
            (new_type and old_type and new_type != old_type)
            or (new_idx and old_idx and new_idx != old_idx)
            or (new_sub and old_sub and new_sub != old_sub)
        )

        # If incoming tray explicitly reports a zeroed/different tray_uuid OR swaps material/preset without a new RFID,
        # purge stale RFID identifiers & sub-brand metadata so the old spool never bleeds into the new roll!
        if (raw_tu is not None and (not _is_real_rfid(raw_tu) or (old_tu and raw_tu != old_tu))) or (
            material_or_preset_changed and not has_new_real_rfid
        ):
            if raw_tag is None or not _is_real_rfid(raw_tag):
                merged.pop("tag_uid", None)
            if raw_tu is None or not _is_real_rfid(raw_tu):
                merged.pop("tray_uuid", None)
            if material_or_preset_changed or (raw_tu is not None and raw_tu != old_tu):
                for stale_k in ("tray_sub_brands", "tray_info_idx", "remain"):
                    if stale_k not in raw:
                        merged.pop(stale_k, None)
        merged.update({k: v for k, v in raw.items() if v is not None})
        self._raw_trays[key] = merged
        return merged

    def _build_tray_dict(self, ams_id: int, slot_id: int, raw: dict[str, Any], present: bool) -> dict[str, Any]:
        rgba = normalize_rgba(raw.get("tray_color"))
        tag_uid = str(raw.get("tag_uid") or "").strip().upper()
        tray_uuid = str(raw.get("tray_uuid") or "").strip().upper()
        is_rfid = _is_real_rfid(tray_uuid) or _is_real_rfid(tag_uid)
        try:
            remain = int(float(raw.get("remain") if raw.get("remain") is not None else -1))
        except (ValueError, TypeError, OverflowError):
            remain = -1
        try:
            tray_weight = float(raw.get("tray_weight") or 1000.0)
            if not math.isfinite(tray_weight) or tray_weight <= 0 or tray_weight > 20000:
                tray_weight = 1000.0
        except (ValueError, TypeError):
            tray_weight = 1000.0
        return {
            "ams_id": ams_id,
            "slot_id": slot_id,
            "present": present,
            "tray_type": str(raw.get("tray_type") or "").strip(),
            "tray_sub_brands": str(raw.get("tray_sub_brands") or "").strip(),
            "rgba": rgba,
            "hex": hex6(rgba),
            "tag_uid": tag_uid if _is_real_rfid(tag_uid) else "",
            "tray_uuid": tray_uuid if _is_real_rfid(tray_uuid) else "",
            "is_rfid": is_rfid,
            "remain": remain,
            "tray_weight": tray_weight,
            # Bambu filament preset id (e.g. GFA01 = PLA Matte), same code the slicer writes as filament_ids.
            "tray_info_idx": str(raw.get("tray_info_idx") or "").strip(),
            # Pressure advance (K) the printer uses for this tray, and its calibration slot (-1 = default)
            "k": _k_value(raw.get("k")),
            "cali_idx": _int_or_none(raw.get("cali_idx")),
            "nozzle_temp_min": _int_or_none(raw.get("nozzle_temp_min")),
            "nozzle_temp_max": _int_or_none(raw.get("nozzle_temp_max")),
        }

    async def _parse_printer_info(self, pr: dict[str, Any]) -> None:
        """Fields of the Bambu report that SpoolPilot did not use before. Partial reports only update what they carry."""
        info = dict(self.state.get("printer_info") or {})
        before = dict(info)
        eff_gstate = str(pr.get("gcode_state") or self.state.get("gcode_state") or "").strip().upper()
        stg_cur = _int_or_none(pr.get("stg_cur")) if "stg_cur" in pr else _int_or_none(self.state.get("stage_code"))
        if pr.get("nozzle_diameter") not in (None, ""):
            raw_nozzle = str(pr.get("nozzle_diameter")).strip()
            # A1 / A1 mini firmware intermittently emits bogus nozzle_diameter jumps (e.g. "0.8" on a 0.4 mm hotend)
            # during PREPARE or Filament Swap stages (stg_cur in (4, 24)). Track the confirmed stable diameter in
            # IDLE/RUNNING/non-swap states and ignore transient glitches while preserving real mismatch detection.
            is_transient_nozzle_stage = (eff_gstate == "PREPARE") or (stg_cur in (4, 24))
            stable_nozzle = str(info.get("stable_nozzle_diameter") or "").strip()
            if not is_transient_nozzle_stage:
                info["nozzle_diameter"] = raw_nozzle
                if eff_gstate in ("IDLE", "RUNNING", "FINISH", "FAILED", "PAUSE", ""):
                    info["stable_nozzle_diameter"] = raw_nozzle
            elif stable_nozzle:
                # Keep confirmed stable diameter; ignore transient PREPARE/swap spike.
                info["nozzle_diameter"] = stable_nozzle
            else:
                # No stable diameter known yet — record raw value without marking it stable.
                info["nozzle_diameter"] = raw_nozzle
        if pr.get("nozzle_type") not in (None, ""):
            info["nozzle_type"] = str(pr.get("nozzle_type")).strip()
        if "sdcard" in pr:
            info["sdcard"] = bool(pr.get("sdcard"))
        if "spd_mag" in pr:
            info["speed_pct"] = _int_or_none(pr.get("spd_mag"))
        if "gcode_file_prepare_percent" in pr:
            dl = _int_or_none(pr.get("gcode_file_prepare_percent"))
            info["download_pct"] = dl if dl is not None and 0 <= dl <= 100 else None
        if "print_error" in pr:
            err = _int_or_none(pr.get("print_error")) or 0
            info["print_error"] = f"{(err >> 16) & 0xFFFF:04X}_{err & 0xFFFF:04X}" if err else ""
        if "mc_print_sub_stage" in pr:
            info["sub_stage"] = _int_or_none(pr.get("mc_print_sub_stage"))
        ipcam = pr.get("ipcam")
        if isinstance(ipcam, dict):
            if "timelapse" in ipcam:
                info["timelapse"] = str(ipcam.get("timelapse") or "").lower() == "enable"
            if "ipcam_record" in ipcam:
                info["camera_record"] = str(ipcam.get("ipcam_record") or "").lower() == "enable"
            if "resolution" in ipcam:
                info["camera_resolution"] = str(ipcam.get("resolution") or "")
        xcam = pr.get("xcam")
        if isinstance(xcam, dict):
            for key in ("first_layer_inspector", "spaghetti_detector", "buildplate_marker_detector", "allow_skip_parts"):
                if key in xcam:
                    info[key] = bool(xcam.get(key))
            if "halt_print_sensitivity" in xcam:
                info["ai_sensitivity"] = str(xcam.get("halt_print_sensitivity") or "")
        for key in ("design_id", "profile_id", "model_id", "project_id", "task_id"):
            if key in pr:
                val = str(pr.get(key) or "").strip()
                info[key] = "" if val in ("0", "-1") else val
        if info.get("design_id"):
            prof = info.get("profile_id") or ""
            info["makerworld_url"] = f"https://makerworld.com/models/{info['design_id']}" + (f"#profileId-{prof}" if prof else "")
        elif "design_id" in pr:
            info["makerworld_url"] = ""
        upg = pr.get("upgrade_state")
        if isinstance(upg, dict):
            new_list = upg.get("new_ver_list") or []
            fw_new = ""
            for item in new_list if isinstance(new_list, list) else []:
                if isinstance(item, dict) and item.get("name") == "ota":
                    cur_v, new_v = str(item.get("cur_ver") or ""), str(item.get("new_ver") or "")
                    if new_v and new_v != cur_v:
                        fw_new = new_v
            if not fw_new:
                ota_new = str(upg.get("ota_new_version_number") or "").strip()
                if ota_new and ota_new != str(self.state.get("firmware_version") or "") and (_int_or_none(upg.get("new_version_state")) or 0) == 1:
                    fw_new = ota_new
            info["firmware_new"] = fw_new
        if info == before:
            return
        self.state["printer_info"] = info
        fw_key = f"{self.state.get('printer_id') or ''}:{info.get('firmware_new') or ''}"
        if info.get("firmware_new") and info.get("firmware_new") != before.get("firmware_new"):
            prefs_fw = await self._get_prefs()
            if prefs_fw.get("firmware_notified") == fw_key:
                return  # already told about this version (survives app restarts)
            try:
                conn_fw = await get_db()
                try:
                    await set_setting(conn_fw, "firmware_notified", fw_key)
                    await conn_fw.commit()
                finally:
                    await conn_fw.close()
                self._notif_prefs["firmware_notified"] = fw_key
            except Exception as exc:  # noqa: BLE001
                logger.debug("firmware_notified save failed: %s", exc)
            is_pl = self._is_pl()
            try:
                await emit_notification(
                    category="firmware",
                    severity="info",
                    title=("⬆️ Nowy firmware drukarki" if is_pl else "⬆️ New printer firmware"),
                    body=(
                        f"{self._printer_label()}: dostępna wersja {info['firmware_new']} (masz {self.state.get('firmware_version') or '?'}). "
                        "Aktualizację zrobisz w Bambu Handy lub na ekranie drukarki — nie w trakcie wydruku."
                        if is_pl
                        else f"{self._printer_label()}: version {info['firmware_new']} is available (you have "
                        f"{self.state.get('firmware_version') or '?'}). Update from Bambu Handy or the printer screen, not mid-print."
                    ),
                    broadcast_ws_cb=self.broadcast_raw,
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug("Firmware notification failed: %s", exc)

    async def resync_slots_from_live_trays(
        self,
        *,
        unlock_slots: bool = False,
        request_pushall: bool = False,
    ) -> dict[str, Any]:
        """Re-sync all AMS & External slots from live Bambu Cloud/LAN MQTT telemetry.
        - When request_pushall=True, triggers a fresh `pushall` on the active Cloud MQTT or LAN MQTT session.
        - When unlock_slots=True, clears stale manual_lock=1 flags on the active printer so Bambu AMS takes over.
        - Re-evaluates every cached tray in self.state["ams_trays"] against current DB spools.
        """
        printer_id = self.state.get("printer_id")
        pushall_sent = False
        if request_pushall and self._mqtt_client is not None:
            serial = str(self.state.get("serial_number") or "").strip()
            if serial:
                try:
                    self._request_initial_push(self._mqtt_client, serial)
                    pushall_sent = True
                except Exception as exc:  # noqa: BLE001
                    logger.debug("resync pushall failed: %s", exc)

        unlocked_count = 0
        if unlock_slots and printer_id and self.state.get("ams_type") != "ams_lite":
            conn = await get_db()
            try:
                cur_u = await conn.execute(
                    "UPDATE slot_assignments SET manual_lock = 0, updated_at = datetime('now') "
                    "WHERE printer_id = ? AND manual_lock = 1",
                    (int(printer_id),),
                )
                unlocked_count = int(cur_u.rowcount or 0)
                await conn.commit()
            except Exception as exc:  # noqa: BLE001
                logger.debug("resync unlock_slots failed: %s", exc)
            finally:
                await conn.close()

        self._last_rfid_sig.clear()
        self._last_bambu_slot_sig.clear()

        trays_snapshot = dict(self.state.get("ams_trays") or {})
        synced_trays = 0
        if printer_id and trays_snapshot:
            # Clear empty/unloaded slots FIRST so moved spools are freed before matching present trays (RFID then non-RFID).
            ordered_items = sorted(
                trays_snapshot.items(),
                key=lambda kv: (
                    0 if not (isinstance(kv[1], dict) and kv[1].get("present"))
                    else (1 if kv[1].get("is_rfid") else 2),
                    kv[0],
                ),
            )
            for key, tray_info in ordered_items:
                if not isinstance(tray_info, dict):
                    continue
                try:
                    a_s, s_s = str(key).split(":", 1)
                    ams_id, slot_id = int(a_s), int(s_s)
                except (ValueError, TypeError):
                    continue
                await self._sync_bambu_slot(ams_id, slot_id, tray_info)
                synced_trays += 1

        if self._ws_clients:
            await self.broadcast("slots_updated")

        return {
            "ok": True,
            "printer_id": printer_id,
            "pushall_sent": pushall_sent,
            "unlocked_slots": unlocked_count,
            "trays_evaluated": synced_trays,
            "transport": "cloud_mqtt" if self.state.get("cloud_mqtt_connected") else ("lan" if self.state.get("lan_connected") else "offline"),
        }

    async def _sync_bambu_slot(self, ams_id: int, slot_id: int, tray_info: dict[str, Any]) -> None:
        """Read-only Bambu ecosystem slot sync (works over Bambu Cloud MQTT without LAN-Only AND LAN MQTT):
        - Empty slot (present=False): clears stale auto-synced (manual_lock=0) assignment when idle.
        - Bambu RFID spool: delegates to _sync_rfid_slot (deduplicates manual Bambu spools & accurate color name).
        - Non-RFID spool set in Bambu Studio / Handy (AMS or External vt_tray): matches existing inventory spool
          by material + color (+ brand/subtype), assigns slot_assignments (manual_lock=0), and clears stale slots.
        """
        printer_id = self.state.get("printer_id")
        if not printer_id or not isinstance(tray_info, dict):
            return
        if self.is_slot_bypassed(printer_id, ams_id, slot_id):
            return

        # 1. Physically unloaded / empty slot -> clear stale auto-synced slot assignment (never mid-print!)
        if not tray_info.get("present"):
            self._last_rfid_sig.pop((ams_id, slot_id), None)
            prev_empty = self._last_bambu_slot_sig.get((ams_id, slot_id)) == "__EMPTY__"
            if prev_empty:
                return
            gstate = str(self.state.get("gcode_state") or "").upper()
            if gstate in ("RUNNING", "PAUSE", "PREPARE"):
                return
            conn = await get_db()
            try:
                cur_del = await conn.execute(
                    "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ? AND manual_lock = 0",
                    (printer_id, ams_id, slot_id),
                )
                await conn.commit()
                self._last_bambu_slot_sig[(ams_id, slot_id)] = "__EMPTY__"
                if cur_del.rowcount and self._ws_clients:
                    await self.broadcast("slots_updated")
            except Exception as exc:  # noqa: BLE001
                logger.debug("Bambu empty slot clear failed: %s", exc)
            finally:
                await conn.close()
            return

        # 2. Bambu RFID spool -> full RFID dedup + color naming pipeline
        if tray_info.get("is_rfid"):
            self._last_bambu_slot_sig.pop((ams_id, slot_id), None)
            await self._sync_rfid_slot(ams_id, slot_id, tray_info, exact_only=ams_id == 0 and self.state.get("ams_type") == "ams_lite")
            return

        if ams_id == 0 and self.state.get("ams_type") == "ams_lite":
            # Never infer the physical reel from material/colour. Clear a stale
            # automatic match on incompatible readings, keep manual pins.
            self._last_rfid_sig.pop((ams_id, slot_id), None)
            kind = tray_info.get("tray_type")
            if kind and self._last_bambu_slot_sig.get((ams_id, slot_id)) != kind:
                conn = await get_db()
                try:
                    row = await (await conn.execute(
                        "SELECT s.material, s.id FROM slot_assignments a JOIN spools s ON s.id=a.spool_id "
                        "WHERE a.printer_id=? AND a.ams_id=0 AND a.slot_id=? AND a.manual_lock=0",
                        (printer_id, slot_id))).fetchone()
                    if row and material_conflict(kind, row["material"]):
                        await conn.execute("DELETE FROM slot_assignments WHERE printer_id=? AND ams_id=0 AND slot_id=? "
                                           "AND manual_lock=0 AND spool_id=?", (printer_id, slot_id, row["id"]))
                        await conn.commit()
                    self._last_bambu_slot_sig[ams_id, slot_id] = kind
                finally:
                    await conn.close()
            return

        # 3. Non-RFID spool configured in Bambu Studio / Bambu Handy / printer screen (AMS or External vt_tray)
        tray_type = str(tray_info.get("tray_type") or "").strip()
        if not tray_type:
            return
        tray_sub = str(tray_info.get("tray_sub_brands") or "").strip()
        tray_idx = str(tray_info.get("tray_info_idx") or "").strip()
        tray_rgba = normalize_rgba(tray_info.get("rgba") or "")
        sig = f"nonrfid|{tray_type.upper()}|{tray_sub.lower()}|{tray_idx.upper()}|{tray_rgba}"
        if self._last_bambu_slot_sig.get((ams_id, slot_id)) == sig:
            return

        material, subtype, _ = resolve_bambu_rfid_line(tray_type, tray_sub, tray_idx)
        mat_up = (material or tray_type).strip().upper()
        sub_norm = (subtype or "").strip().lower().rstrip("+")
        sub_low = tray_sub.lower()
        idx_up = tray_idx.upper()
        is_ext_slot = ams_id in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2)

        conn = await get_db()
        try:
            cur_lock = await conn.execute(
                "SELECT spool_id, manual_lock FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                (printer_id, ams_id, slot_id),
            )
            lock_row = await cur_lock.fetchone()
            prev_spool_id: int | None = None
            if lock_row is not None:
                if lock_row["spool_id"] is not None:
                    prev_spool_id = int(lock_row["spool_id"])
                if int(lock_row["manual_lock"] or 0) == 1:
                    self._last_bambu_slot_sig[(ams_id, slot_id)] = sig
                    return

            # Canonical Bambu color name (helps match e.g. PLA Matte #000000 -> Charcoal #1E293B)
            bambu_cname_low = ""
            if idx_up.startswith(("GFA", "GFB", "GFC", "GFG", "GFN", "GFS", "GFU")) or "bambu" in sub_low:
                bambu_cname_low = _guess_color_name(
                    tray_rgba, material=mat_up, subtype=subtype or "", tray_info_idx=tray_idx
                ).strip().lower()

            # Check if currently auto-assigned spool in this slot ALREADY matches Bambu tray -> keep it stable!
            if prev_spool_id is not None:
                cur_prev = await conn.execute("SELECT * FROM spools WHERE id = ? AND archived = 0", (prev_spool_id,))
                prev_sp = await cur_prev.fetchone()
                if prev_sp is not None:
                    p_mat, p_sub, _ = resolve_bambu_rfid_line(str(prev_sp["material"] or ""), str(prev_sp["subtype"] or ""))
                    if p_mat.strip().upper() == mat_up:
                        p_dist = color_distance(normalize_rgba(prev_sp["rgba"]), tray_rgba)
                        p_cname = str(prev_sp["color_name"] or "").strip().lower()
                        if p_dist <= 48.0 or (bambu_cname_low and not bambu_cname_low.startswith("#") and p_cname == bambu_cname_low):
                            self._last_bambu_slot_sig[(ams_id, slot_id)] = sig
                            return

            # Build set of spools occupied elsewhere (manual_lock=1 or live-present in another slot)
            live_trays = self.state.get("ams_trays") or {}
            live_present_slots: set[tuple[int, int]] = set()
            for tk, tv in live_trays.items():
                if isinstance(tv, dict) and tv.get("present"):
                    try:
                        a_s, s_s = tk.split(":", 1)
                        live_present_slots.add((int(a_s), int(s_s)))
                    except (TypeError, ValueError):
                        pass

            occupied_elsewhere: set[int] = set()
            cur_asgn = await conn.execute(
                "SELECT printer_id, ams_id, slot_id, spool_id, manual_lock FROM slot_assignments WHERE spool_id IS NOT NULL"
            )
            for ar in await cur_asgn.fetchall():
                a_pid, a_aid, a_sid = int(ar["printer_id"]), int(ar["ams_id"]), int(ar["slot_id"])
                a_spool = int(ar["spool_id"])
                if (a_pid, a_aid, a_sid) == (int(printer_id), int(ams_id), int(slot_id)):
                    continue
                if int(ar["manual_lock"] or 0) == 1 or (
                    a_pid == int(printer_id) and (a_aid, a_sid) in live_present_slots
                ):
                    occupied_elsewhere.add(a_spool)

            # Match against active user inventory spools (never auto-creating fake generic spools!)
            cur_cands = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
            best_match = None
            ambiguous = False
            for cand in await cur_cands.fetchall():
                cid = int(cand["id"])
                if cid in occupied_elsewhere:
                    continue
                c_mat, c_sub, _ = resolve_bambu_rfid_line(str(cand["material"] or ""), str(cand["subtype"] or ""))
                if c_mat.strip().upper() != mat_up:
                    continue
                c_brand_low = str(cand["brand"] or "").strip().lower()
                c_sub_norm = c_sub.strip().lower().rstrip("+")
                # Strip candidate's own brand prefix from Bambu's tray_sub_brands (e.g. "Sunlu PLA Matte" -> "matte")
                eff_sub_norm = sub_norm
                if c_brand_low and eff_sub_norm.startswith(c_brand_low):
                    eff_sub_norm = eff_sub_norm[len(c_brand_low):].strip(" -_/")
                sub_compat = (
                    not c_sub_norm
                    or not eff_sub_norm
                    or c_sub_norm == eff_sub_norm
                    or c_sub_norm in eff_sub_norm
                    or eff_sub_norm in c_sub_norm
                )
                c_rgba = normalize_rgba(cand["rgba"])
                cdist = color_distance(c_rgba, tray_rgba)
                c_cname = str(cand["color_name"] or "").strip().lower()
                cname_match = bool(bambu_cname_low and not bambu_cname_low.startswith("#") and c_cname == bambu_cname_low)
                if cdist > 48.0 and not cname_match:
                    continue

                brand_hit = bool(c_brand_low and (c_brand_low in sub_low or (c_brand_low.startswith("bambu") and (idx_up.startswith(("GFA", "GFB", "GFC", "GFG", "GFN", "GFS", "GFU")) or "bambu" in sub_low))))
                brand_rank = 0 if brand_hit else (1 if ("generic" in sub_low or not sub_low) else 2)
                if c_sub_norm and eff_sub_norm and (c_sub_norm == eff_sub_norm or c_sub_norm in eff_sub_norm):
                    sub_rank = 0
                elif sub_compat:
                    sub_rank = 1
                else:
                    # Same base material + matching color (e.g. PETG HF vs PETG Basic): prefer exact subtype,
                    # but still match the user's PETG spool rather than failing and keeping a stale PLA spool!
                    sub_rank = 2
                rfid_rank = 0 if (is_ext_slot or not (_is_real_rfid(cand["tray_uuid"]) or _is_real_rfid(cand["tag_uid"]))) else 1
                rank = (brand_rank, sub_rank, rfid_rank, round(cdist if not cname_match else min(cdist, 5.0), 2))
                if best_match is None or rank < best_match[0]:
                    best_match = (rank, cid)
                    ambiguous = False
                elif rank == best_match[0]:
                    ambiguous = True

            if best_match is not None and not ambiguous:
                matched_id = best_match[1]
                await conn.execute(
                    """
                    INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
                    VALUES (?, ?, ?, ?, 0, datetime('now'))
                    ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE
                    SET spool_id = excluded.spool_id, manual_lock = 0, updated_at = datetime('now')
                    WHERE slot_assignments.manual_lock = 0
                    """,
                    (printer_id, ams_id, slot_id, matched_id),
                )
                cur_chk = await conn.execute(
                    "SELECT spool_id FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                    (printer_id, ams_id, slot_id),
                )
                row_chk = await cur_chk.fetchone()
                if row_chk is not None and int(row_chk["spool_id"] or 0) == matched_id:
                    await conn.execute(
                        "DELETE FROM slot_assignments WHERE spool_id = ? AND manual_lock = 0 "
                        "AND NOT (printer_id = ? AND ams_id = ? AND slot_id = ?)",
                        (matched_id, printer_id, ams_id, slot_id),
                    )
                    sess = self._active_session
                    gstate_now = str(self.state.get("gcode_state") or "").upper()
                    if (
                        sess is not None
                        and not getattr(sess, "finalized", True)
                        and int(getattr(sess, "printer_id", 0) or 0) == int(printer_id)
                        and gstate_now in ("RUNNING", "PAUSE", "PREPARE")
                    ):
                        cur_layer_now = int(self.state.get("current_layer") or 0)
                        if cur_layer_now <= 1 and isinstance(getattr(sess, "slot_snapshot", None), dict):
                            sess.slot_snapshot[(int(ams_id), int(slot_id))] = int(matched_id)
                        if prev_spool_id is not None and prev_spool_id != matched_id and gstate_now in ("RUNNING", "PAUSE"):
                            if not sess.assign_log or sess.assign_log[-1][1:] != ((ams_id, slot_id), matched_id):
                                sess.assign_log.append((cur_layer_now, (ams_id, slot_id), matched_id))
                await conn.commit()
                if self._active_session is not None:
                    await save_feed(self._active_session)
                self._last_bambu_slot_sig[(ams_id, slot_id)] = sig
                if self._ws_clients:
                    await self.broadcast("slots_updated")
            else:
                # No matching spool in inventory: clear stale auto-assignment when idle OR whenever the assigned
                # spool's base material contradicts Bambu's live tray (e.g. stale PLA on a PETG tray!).
                gstate_now = str(self.state.get("gcode_state") or "").upper()
                prev_material_mismatch = False
                if prev_spool_id is not None:
                    cur_pm = await conn.execute("SELECT material, subtype FROM spools WHERE id = ?", (prev_spool_id,))
                    pm_row = await cur_pm.fetchone()
                    if pm_row is not None:
                        pm_mat, _, _ = resolve_bambu_rfid_line(str(pm_row["material"] or ""), str(pm_row["subtype"] or ""))
                        prev_material_mismatch = bool(pm_mat.strip().upper() and pm_mat.strip().upper() != mat_up)
                if prev_spool_id is not None and (prev_material_mismatch or gstate_now not in ("RUNNING", "PAUSE", "PREPARE")):
                    await conn.execute(
                        "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ? AND manual_lock = 0",
                        (printer_id, ams_id, slot_id),
                    )
                    await conn.commit()
                    if self._ws_clients:
                        await self.broadcast("slots_updated")
                self._last_bambu_slot_sig[(ams_id, slot_id)] = sig
        except Exception as exc:  # noqa: BLE001
            logger.debug("Bambu non-RFID slot sync failed: %s", exc)
        finally:
            await conn.close()

    async def _sync_rfid_slot(self, ams_id: int, slot_id: int, tray_info: dict[str, Any], *, exact_only: bool = False) -> None:
        printer_id = self.state.get("printer_id")
        if not printer_id or not tray_info.get("is_rfid") or not tray_info.get("present"):
            return
        if self.is_slot_bypassed(printer_id, ams_id, slot_id):
            # AMS inlet is in Dryer Feed Bypass mode — never let the parked spool's RFID overwrite it!
            return

        sig = f"{tray_info['tray_uuid']}|{tray_info['tag_uid']}"
        if self._last_rfid_sig.get((ams_id, slot_id)) == sig:
            return

        conn = await get_db()
        prev_spool_id: int | None = None
        try:
            if exact_only:
                await conn.execute("BEGIN IMMEDIATE")
            cur_ignore = await conn.execute("SELECT value FROM settings WHERE key = 'ignore_ams_rfid'")
            ignore = await cur_ignore.fetchone()
            if ignore and str(ignore["value"]).lower() == "true":
                return
            cur_lock = await conn.execute(
                "SELECT spool_id, manual_lock FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                (printer_id, ams_id, slot_id),
            )
            lock_row = await cur_lock.fetchone()
            if lock_row is not None:
                if lock_row["spool_id"] is not None:
                    prev_spool_id = int(lock_row["spool_id"])
                if int(lock_row["manual_lock"] or 0) == 1:
                    return

            spool = None
            if exact_only:
                from .services.slot_forecast import tags, tag_conflict
                ids = tags(tray_info)
                if not ids:
                    return
                uid, uuid = sorted(ids)[0], sorted(ids)[-1]
                matches = await (await conn.execute(
                    "SELECT * FROM spools WHERE UPPER(tag_uid) IN (?,?) OR UPPER(tray_uuid) IN (?,?)",
                    (uid, uuid, uid, uuid))).fetchall()
                if len(matches) != 1 or matches[0]["archived"] or tag_conflict(tray_info, dict(matches[0])) or material_conflict(
                        tray_info.get("tray_type"), matches[0]["material"]):
                    # Hardware RFID proves a different roll is now physically loaded in this slot:
                    # clear any stale auto-synced (manual_lock=0) spool whose own RFID conflicts so
                    # the UI immediately shows the new roll color and lets the user link/assign it.
                    if prev_spool_id is not None:
                        prev_row = await (await conn.execute(
                            "SELECT * FROM spools WHERE id = ?",
                            (prev_spool_id,),
                        )).fetchone()
                        if prev_row is not None and tag_conflict(tray_info, dict(prev_row)):
                            sess = self._active_session
                            needs_feed_save = False
                            if (
                                sess is not None
                                and not getattr(sess, "finalized", True)
                                and int(getattr(sess, "printer_id", 0) or 0) == int(printer_id)
                            ):
                                if (int(ams_id), int(slot_id)) not in sess.slot_snapshot:
                                    sess.slot_snapshot[(int(ams_id), int(slot_id))] = prev_spool_id
                                    needs_feed_save = True
                            await conn.execute(
                                "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ? AND manual_lock = 0",
                                (printer_id, ams_id, slot_id),
                            )
                            await conn.commit()
                            if needs_feed_save and sess is not None:
                                try:
                                    await save_feed(sess)
                                except Exception:
                                    pass
                            self._last_rfid_sig[(ams_id, slot_id)] = sig
                            if self._ws_clients:
                                await self.broadcast("slots_updated")
                    return
                spool = matches[0]
                blocked = await (await conn.execute(
                    "SELECT 1 FROM slot_assignments WHERE spool_id=? AND (manual_lock=1 OR printer_id!=?) "
                    "UNION ALL SELECT 1 FROM printers WHERE mounted_spool_id=?",
                    (spool["id"], printer_id, spool["id"]))).fetchone()
                if blocked or any(k != f"{ams_id}:{slot_id}" and t.get("present") and tags(t) & ids
                                  for k,t in (self.state.get("ams_trays") or {}).items()):
                    return
            elif tray_info["tray_uuid"]:
                cur = await conn.execute(
                    "SELECT * FROM spools WHERE UPPER(tray_uuid) = ? AND archived = 0 LIMIT 1",
                    (tray_info["tray_uuid"],),
                )
                spool = await cur.fetchone()
            if spool is None and tray_info["tag_uid"]:
                cur = await conn.execute(
                    "SELECT * FROM spools WHERE UPPER(tag_uid) = ? AND archived = 0 LIMIT 1",
                    (tray_info["tag_uid"],),
                )
                spool = await cur.fetchone()

            if spool is None:
                archived_spool = None
                rfid_ids_chk = [
                    rid
                    for rid in (
                        str(tray_info.get("tray_uuid") or "").strip().upper(),
                        str(tray_info.get("tag_uid") or "").strip().upper(),
                    )
                    if len(rid) >= 8 and not all(ch == "0" for ch in rid)
                ]
                for rid in rfid_ids_chk:
                    cur_arch = await conn.execute(
                        "SELECT id FROM spools WHERE (UPPER(tray_uuid) = ? OR UPPER(tag_uid) = ?) AND archived = 1 LIMIT 1",
                        (rid, rid),
                    )
                    archived_spool = await cur_arch.fetchone()
                    if archived_spool is not None:
                        break
                if archived_spool is not None:
                    self._last_rfid_sig[(ams_id, slot_id)] = sig
                    return

                label_w = float(tray_info.get("tray_weight") or 1000.0)
                material, subtype, _canonical_line = resolve_bambu_rfid_line(
                    tray_info.get("tray_type") or "",
                    tray_info.get("tray_sub_brands") or "",
                    tray_info.get("tray_info_idx") or "",
                )
                cat_rows: list[tuple[str, str, str, str]] = []
                try:
                    cur_cat = await conn.execute(
                        "SELECT manufacturer, material, color_name, hex_color FROM color_catalog WHERE LOWER(manufacturer) LIKE '%bambu%'"
                    )
                    cat_rows = [
                        (str(r["manufacturer"]), str(r["material"]), str(r["color_name"]), str(r["hex_color"]))
                        for r in await cur_cat.fetchall()
                    ]
                except Exception:
                    cat_rows = []
                color_name = _guess_color_name(
                    tray_info["rgba"],
                    material=material,
                    subtype=subtype,
                    tray_info_idx=tray_info.get("tray_info_idx") or "",
                    catalog_rows=cat_rows,
                )

                # Deduplication: link an existing active manually-added Bambu Lab spool (without RFID)
                # instead of inserting a duplicate row when the physical RFID roll is loaded into AMS.
                occupied_elsewhere: set[int] = set()
                live_present_slots: set[tuple[int, int]] = set()
                for tkey, tr in (self.state.get("ams_trays") or {}).items():
                    if not isinstance(tr, dict) or not tr.get("present"):
                        continue
                    try:
                        a_part, s_part = str(tkey).split(":", 1)
                        live_present_slots.add((int(a_part), int(s_part)))
                    except (TypeError, ValueError):
                        continue
                cur_asgn = await conn.execute(
                    "SELECT printer_id, ams_id, slot_id, spool_id, manual_lock FROM slot_assignments WHERE spool_id IS NOT NULL"
                )
                for ar in await cur_asgn.fetchall():
                    a_pid = int(ar["printer_id"])
                    a_aid = int(ar["ams_id"])
                    a_sid_slot = int(ar["slot_id"])
                    a_spool = int(ar["spool_id"])
                    if (a_pid, a_aid, a_sid_slot) == (int(printer_id), int(ams_id), int(slot_id)):
                        continue
                    if int(ar["manual_lock"] or 0) == 1 or (
                        a_pid == int(printer_id) and (a_aid, a_sid_slot) in live_present_slots
                    ):
                        occupied_elsewhere.add(a_spool)

                cur_unlinked = await conn.execute(
                    "SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC"
                )
                rfid_cname_low = color_name.strip().lower()
                best_manual: tuple[tuple[int, int, int, float, int], Any] | None = None
                for cand in await cur_unlinked.fetchall():
                    if _is_real_rfid(cand["tray_uuid"]) or _is_real_rfid(cand["tag_uid"]):
                        continue
                    cand_id = int(cand["id"])
                    if cand_id in occupied_elsewhere:
                        continue
                    cand_brand = str(cand["brand"] or "").strip().lower()
                    if cand_brand and "bambu" not in cand_brand:
                        continue
                    cand_lw = float(cand["label_weight"] or 1000.0)
                    if abs(cand_lw - label_w) > 150.0:
                        continue
                    cand_mat, cand_sub, _ = resolve_bambu_rfid_line(
                        str(cand["material"] or ""),
                        str(cand["subtype"] or ""),
                    )
                    if cand_mat.strip().upper() != material.strip().upper():
                        continue
                    c_sub_norm = cand_sub.strip().lower().rstrip("+")
                    r_sub_norm = subtype.strip().lower().rstrip("+")
                    if c_sub_norm and r_sub_norm and c_sub_norm != r_sub_norm:
                        continue
                    exact_sub = bool(c_sub_norm and r_sub_norm and c_sub_norm == r_sub_norm) or (
                        not c_sub_norm and not r_sub_norm
                    )
                    cand_rgba = normalize_rgba(cand["rgba"])
                    cdist = color_distance(cand_rgba, tray_info["rgba"])
                    cand_cname_low = str(cand["color_name"] or "").strip().lower()
                    name_match = bool(
                        cand_cname_low
                        and rfid_cname_low
                        and not cand_cname_low.startswith("#")
                        and not rfid_cname_low.startswith("#")
                        and cand_cname_low == rfid_cname_low
                    )
                    canonical_match = False
                    if not name_match and rfid_cname_low and not rfid_cname_low.startswith("#"):
                        cand_resolved_cname = _guess_color_name(
                            cand_rgba,
                            material=cand_mat,
                            subtype=cand_sub or subtype,
                            catalog_rows=cat_rows,
                        ).strip().lower()
                        if cand_resolved_cname and not cand_resolved_cname.startswith("#"):
                            canonical_match = cand_resolved_cname == rfid_cname_low
                    if not (name_match or canonical_match or cdist <= 28.0):
                        continue
                    score = (
                        0 if (prev_spool_id is not None and cand_id == prev_spool_id) else 1,
                        0 if exact_sub else 1,
                        0 if (name_match or canonical_match) else 1,
                        round(cdist, 2),
                        cand_id,
                    )
                    if best_manual is None or score < best_manual[0]:
                        best_manual = (score, cand)

                if best_manual is not None:
                    matched_row = best_manual[1]
                    spool_id = int(matched_row["id"])
                    await conn.execute(
                        """
                        UPDATE spools
                        SET tray_uuid = ?,
                            tag_uid = ?,
                            is_rfid = 1,
                            brand = CASE WHEN TRIM(COALESCE(brand, '')) = '' THEN 'Bambu Lab' ELSE brand END,
                            subtype = CASE WHEN TRIM(COALESCE(subtype, '')) = '' THEN ? ELSE subtype END,
                            color_name = CASE
                                WHEN TRIM(COALESCE(color_name, '')) = '' OR TRIM(color_name) LIKE '#%'
                                THEN ?
                                ELSE color_name
                            END
                        WHERE id = ?
                        """,
                        (
                            tray_info["tray_uuid"] or None,
                            tray_info["tag_uid"] or None,
                            subtype,
                            color_name,
                            spool_id,
                        ),
                    )
                    logger.info(
                        "Linked Bambu RFID (%s) to existing manual spool #%d (%s %s %s) instead of creating duplicate",
                        sig,
                        spool_id,
                        material,
                        subtype,
                        matched_row["color_name"],
                    )
                else:
                    auto_create = await conn.execute(
                        "SELECT value FROM settings WHERE key = 'auto_create_rfid_spools'"
                    )
                    row_ac = await auto_create.fetchone()
                    if row_ac is None or str(row_ac["value"]).lower() == "true":
                        # remain <= 0 is deliberately treated as "unknown": AMS Lite and AMS units with the
                        # "Update remaining capacity" option off do not estimate it, and a brand-new spool must not
                        # be created as empty.
                        raw_remain = tray_info.get("remain")
                        remain = int(raw_remain) if raw_remain is not None else -1
                        used_w = _rfid_initial_used_g(label_w, remain)
                        cur = await conn.execute(
                            """
                            INSERT INTO spools (
                                brand, material, subtype, color_name, rgba,
                                label_weight, core_weight, weight_used,
                                tag_uid, tray_uuid, is_rfid
                            ) VALUES ('Bambu Lab', ?, ?, ?, ?, ?, 250.0, ?, ?, ?, 1)
                            """,
                            (
                                material,
                                subtype,
                                color_name,
                                tray_info["rgba"],
                                label_w,
                                used_w,
                                tray_info["tag_uid"] or None,
                                tray_info["tray_uuid"] or None,
                            ),
                        )
                        spool_id = cur.lastrowid
                    else:
                        return
            else:
                spool_id = spool["id"]
                existing_cname = str(spool["color_name"] or "").strip()
                if not existing_cname or existing_cname.startswith("#"):
                    mat_h, sub_h, _ = resolve_bambu_rfid_line(
                        tray_info.get("tray_type") or str(spool["material"] or ""),
                        tray_info.get("tray_sub_brands") or str(spool["subtype"] or ""),
                        tray_info.get("tray_info_idx") or "",
                    )
                    cat_rows_h: list[tuple[str, str, str, str]] = []
                    try:
                        cur_cat_h = await conn.execute(
                            "SELECT manufacturer, material, color_name, hex_color FROM color_catalog WHERE LOWER(manufacturer) LIKE '%bambu%'"
                        )
                        cat_rows_h = [
                            (str(r["manufacturer"]), str(r["material"]), str(r["color_name"]), str(r["hex_color"]))
                            for r in await cur_cat_h.fetchall()
                        ]
                    except Exception:
                        cat_rows_h = []
                    healed_cname = _guess_color_name(
                        tray_info.get("rgba") or str(spool["rgba"] or ""),
                        material=mat_h,
                        subtype=sub_h,
                        tray_info_idx=tray_info.get("tray_info_idx") or "",
                        catalog_rows=cat_rows_h,
                    )
                    if healed_cname and not healed_cname.startswith("#"):
                        await conn.execute(
                            """
                            UPDATE spools
                            SET color_name = ?,
                                subtype = CASE WHEN TRIM(COALESCE(subtype, '')) = '' THEN ? ELSE subtype END,
                                updated_at = datetime('now')
                            WHERE id = ?
                            """,
                            (healed_cname, sub_h, spool_id),
                        )
                        logger.info("Healed Bambu RFID spool #%d color_name: %s -> %s", spool_id, existing_cname or "(empty)", healed_cname)

            await conn.execute(
                """
                INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
                VALUES (?, ?, ?, ?, 0, datetime('now'))
                ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE
                SET spool_id = excluded.spool_id, manual_lock = 0, updated_at = datetime('now')
                WHERE slot_assignments.manual_lock = 0
                """,
                (printer_id, ams_id, slot_id, spool_id),
            )
            cur_chk = await conn.execute(
                "SELECT spool_id FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                (printer_id, ams_id, slot_id),
            )
            row_chk = await cur_chk.fetchone()
            if row_chk is not None and int(row_chk["spool_id"] or 0) == int(spool_id):
                # The RFID tag proves this physical roll now sits in THIS slot: any other auto-assignment is stale.
                await conn.execute(
                    "DELETE FROM slot_assignments WHERE spool_id = ? AND manual_lock = 0 "
                    "AND NOT (printer_id = ? AND ams_id = ? AND slot_id = ?)",
                    (spool_id, printer_id, ams_id, slot_id),
                )
                for old_k in [k for k, v in list(self._last_rfid_sig.items()) if k != (ams_id, slot_id) and v == sig]:
                    self._last_rfid_sig.pop(old_k, None)
            await conn.commit()
            self._last_rfid_sig[(ams_id, slot_id)] = sig
            # Mid-print RFID spool swap in the SAME AMS slot (e.g. during runout PAUSE):
            # record (cur_layer, (ams_id, slot_id), new_spool_id) in sess.assign_log so print
            # finalization splits G-code layer grams automatically between the old and new spool.
            if row_chk is not None and int(row_chk["spool_id"] or 0) == int(spool_id):
                sess = self._active_session
                gstate_now = str(self.state.get("gcode_state") or "").upper()
                if (
                    sess is not None
                    and not getattr(sess, "finalized", True)
                    and int(getattr(sess, "printer_id", 0) or 0) == int(printer_id)
                    and gstate_now in ("RUNNING", "PAUSE")
                ):
                    pair = (int(ams_id), int(slot_id))
                    new_sid = int(spool_id)
                    if pair not in sess.slot_snapshot and prev_spool_id and prev_spool_id != new_sid:
                        sess.slot_snapshot[pair] = int(prev_spool_id)
                    prior_sid = prev_spool_id if prev_spool_id is not None else sess.slot_snapshot.get(pair)
                    last_for_pair = None
                    for _lay, _tp, _sid in reversed(sess.assign_log):
                        if _tp == pair:
                            last_for_pair = int(_sid)
                            break
                    effective_prev = last_for_pair if last_for_pair is not None else prior_sid
                    if effective_prev is not None and int(effective_prev) != new_sid:
                        cur_layer = int(self.state.get("current_layer") or sess.max_layer or 0)
                        sess.assign_log.append((cur_layer, pair, new_sid))
                        await save_feed(sess)
                        logger.info(
                            "Print #%s: auto-detected mid-print RFID swap on %s at layer %s (spool #%s -> #%s)",
                            sess.print_db_id,
                            pair,
                            cur_layer,
                            effective_prev,
                            new_sid,
                        )
        finally:
            await conn.close()

    async def _split_breakdown_by_layers(
        self,
        conn: Any,
        breakdown: list[dict[str, Any]],
        sess: ActivePrintSession | None = None,
        parsed: Parsed3MF | None = None,
        stop_layer: int | None = None,
        printer_id: int | None = None,
        default_cost_kg: float = 60.0,
        is_pl: bool = False,
    ) -> list[dict[str, Any]]:
        """Share a filament's grams between spools by where in the print each one fed it.

        Supports both the full 8-argument signature used by finalization and the compact
        2-argument ``(sess, breakdown)`` form used in unit tests.
        """
        owns_conn = False
        if isinstance(conn, ActivePrintSession):
            # Called as _split_breakdown_by_layers(sess, breakdown)
            sess = conn
            if parsed is None:
                parsed = sess.parsed_3mf if sess.parsed_3mf is not None else Parsed3MF()
            if printer_id is None:
                printer_id = self.state.get("printer_id")
            conn = await get_db()
            owns_conn = True

        try:
            if sess is None:
                return breakdown
            if parsed is None:
                parsed = sess.parsed_3mf if sess.parsed_3mf is not None else Parsed3MF()

            ga = sess.gcode
            last_layer = int(stop_layer if stop_layer is not None else (getattr(ga, "total_layers", 0) or sess.max_layer or 0))
            if last_layer <= 0:
                return breakdown

            def share(tool: int, a: int, b: int) -> float:
                """mm (or layer-count fallback) of `tool` in layers (a, b]."""
                if ga is not None and ga.tool_total_mm(tool) > 0:
                    if sess.skipped_objects:
                        hi = ga.counted_mm(tool, b, sess.skipped_objects)
                        lo = ga.counted_mm(tool, a, sess.skipped_objects) if a >= 0 else 0.0
                        return max(0.0, hi - lo)
                    return ga.mm_in_layers(tool, a, b)
                return float(max(0, min(b, last_layer) - max(a, 0)))

            # Preload spools & slot assignments in batches to avoid N+1 queries on high swap counts (H2-06).
            all_sids: set[int] = set()
            for e in breakdown:
                if e.get("spool_id"):
                    all_sids.add(int(e["spool_id"]))
            for sp_id in sess.slot_snapshot.values():
                if sp_id:
                    all_sids.add(int(sp_id))
            for _lay, _tp, sp_id in sess.assign_log:
                if sp_id:
                    all_sids.add(int(sp_id))

            spool_cache: dict[int, Any] = {}
            sid_list = sorted(all_sids)
            for idx in range(0, len(sid_list), 500):
                chunk = sid_list[idx : idx + 500]
                placeholders = ",".join("?" for _ in chunk)
                cur = await conn.execute(f"SELECT * FROM spools WHERE id IN ({placeholders})", chunk)
                if hasattr(cur, "fetchall"):
                    for row in await cur.fetchall():
                        spool_cache[int(row["id"])] = row

            slot_cache: dict[tuple[int, int], Any] = {}
            if printer_id is not None:
                cur = await conn.execute(
                    "SELECT sa.ams_id, sa.slot_id, s.* FROM slot_assignments sa JOIN spools s ON s.id = sa.spool_id "
                    "WHERE sa.printer_id = ? AND s.archived = 0",
                    (printer_id,),
                )
                if hasattr(cur, "fetchall"):
                    for row in await cur.fetchall():
                        slot_cache[(int(row["ams_id"]), int(row["slot_id"]))] = row

            async def spool_row(spool_id: int | None) -> Any:
                if not spool_id:
                    return None
                sid_i = int(spool_id)
                row = spool_cache.get(sid_i)
                if row is None:
                    cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (sid_i,))
                    row = await cur.fetchone()
                    if row is not None:
                        spool_cache[sid_i] = row
                if row is None:
                    return None
                row_arch = row["archived"] if "archived" in row.keys() else 0
                if int(row_arch or 0) != 0 and sid_i not in sess.finished_swap_spools:
                    return None
                return row

            async def spool_for_tray(pair: tuple[int, int]) -> Any:
                sp = await spool_row(sess.slot_snapshot.get(pair))
                if sp is None:
                    sp = slot_cache.get(pair)
                return sp

            def make_entry(base: dict[str, Any], pair: tuple[int, int], sp: Any, grams: float) -> dict[str, Any]:
                if sp is not None and not sess.accepts_spool(pair, sp, base.get("filament_type"), allow_swapped=True):
                    sp = None
                cost_kg = float(sp["cost_per_kg"]) if (sp is not None and sp["cost_per_kg"] is not None) else default_cost_kg
                e = dict(base)
                e.update(
                    {
                        "ams_id": pair[0],
                        "slot_id": pair[1],
                        "slot_label": format_slot_label(pair[0], pair[1], self.state.get("ams_type", "ams_lite")),
                        "grams": round(grams, 2),
                        "spool_id": sp["id"] if sp is not None else None,
                        "spool_name": format_spool_display_name(sp)
                        if sp is not None
                        else ("Nieprzypisana szpula" if is_pl else "Unassigned spool"),
                        "filament_label": format_spool_filament_label(sp) if sp is not None else "",
                        "cost_pln": round((grams / 1000.0) * cost_kg, 2),
                    }
                )
                return e

            # Build per-filament tray sequences from sess.tray_log (including external AMS slots & multi-color auto-refill).
            assigned_pairs: set[tuple[int, int]] = {
                (int(e.get("ams_id", -1)), int(e.get("slot_id", -1)))
                for e in breakdown
                if int(e.get("ams_id", -1)) >= 0 and int(e.get("slot_id", -1)) >= 0
            }
            single_filament = len(parsed.slots) <= 1 and len(breakdown) <= 1
            single_t0 = len(parsed.slots) == 1 and ga is not None and ga.tools() == [0]

            # Clean pre-layer-1 chatter for single-filament prints; in multi-color prints attribute unowned backup trays
            # to the most recently active filament tray.
            owner_logs: dict[tuple[int, int], list[tuple[int, tuple[int, int]]]] = {p: [] for p in assigned_pairs}
            if single_filament:
                raw_log = list(sess.tray_log)
                pre = [e for e in raw_log if e[0] < 1]
                clean_log = ([(0, pre[-1][1])] if pre else []) + [e for e in raw_log if e[0] >= 1]
                if assigned_pairs:
                    owner_logs[next(iter(assigned_pairs))] = clean_log
            else:
                current_owner: tuple[int, int] | None = None
                for lay, tp in sess.tray_log:
                    tp_pair = (int(tp[0]), int(tp[1]))
                    if tp_pair in assigned_pairs:
                        current_owner = tp_pair
                        owner_logs[current_owner].append((int(lay), tp_pair))
                    elif current_owner is not None:
                        owner_logs[current_owner].append((int(lay), tp_pair))

            out: list[dict[str, Any]] = []
            for entry in breakdown:
                grams = float(entry.get("grams") or 0.0)
                tool = 0 if single_t0 else max(0, int(entry.get("_filament") or 1) - 1)
                pair = (int(entry.get("ams_id", -1)), int(entry.get("slot_id", -1)))
                if grams <= 0:
                    out.append(entry)
                    continue

                # Combine both timelines: a backup tray can itself receive a
                # new reel during the same print. Resolve the physical reel at
                # each boundary before rounding the shares of this filament.
                initial = dict(sess.slot_snapshot)
                if entry.get("spool_id"):
                    initial.setdefault(pair, int(entry["spool_id"]))
                weights = feeding_weights(
                    pair, owner_logs.get(pair, []), initial, sess.assign_log, last_layer,
                    lambda start, end: share(tool, start, end),
                )
                if not weights:
                    out.append(entry)
                    continue
                allocations = allocate_reels(grams, entry.get("accounting"), list(weights.values()))
                for (tray, spool_id), (part_g, details) in zip(weights, allocations):
                    if part_g <= 0:
                        continue
                    reel = await spool_row(spool_id) if spool_id else await spool_for_tray(tray)
                    part = make_entry(entry, tray, reel, part_g)
                    if entry.get("accounting"):
                        part["accounting"] = details
                    out.append(part)
            return out
        finally:
            if owns_conn:
                await conn.close()

    async def _after_gcode_analysis(self, sess: ActivePrintSession, parsed: Parsed3MF, persist_only: bool = False) -> None:
        """Store the slicer settings and object list with the print, then check the loaded filaments."""
        ga = sess.gcode
        if ga is None or not sess.print_db_id:
            return
        try:
            ga_tools = ga.tools()
            single_t0 = len(parsed.slots) == 1 and ga_tools == [0]
            used_by_tool = {
                (0 if single_t0 else int(s.slot_id) - 1): float(s.used_g or 0.0)
                for s in parsed.slots
            }

            def obj_grams(oid: int) -> float:
                g = 0.0
                for tool, used_g in used_by_tool.items():
                    tot = ga.tool_total_mm(tool)
                    if tot > 0:
                        g += used_g * ga.object_mm(oid, tool) / tot
                return round(g, 2)

            objects = [{"id": oid, "name": name, "grams": obj_grams(oid)} for oid, name in sorted(ga.objects.items())]
            summary = settings_summary(ga)
            planned_purge_g = 0.0
            for s_w in parsed.slots:
                t_w = 0 if single_t0 else (int(s_w.slot_id) - 1)
                tot_w = ga.tool_total_mm(t_w)
                if tot_w > 0:
                    planned_purge_g += float(s_w.used_g or 0.0) * min(1.0, ga.waste_mm(t_w) / tot_w)
            if planned_purge_g <= 0 and float(parsed.purge_grams or 0.0) > 0:
                planned_purge_g = float(parsed.purge_grams)
            planned_purge_g = round(min(planned_purge_g, float(parsed.total_grams or planned_purge_g)), 2) if planned_purge_g > 0 else 0.0
            if not persist_only:
                # Live copy for the dashboard / phone (cleared when the job ends)
                self.state["job_settings"] = {"settings": summary, "objects": objects, "title": sess.subtask_name or ""}
                await self._check_nozzle_mismatch(summary)
                await self.broadcast("state")
            conn = await get_db()
            try:
                await conn.execute(
                    """
                    UPDATE prints
                    SET settings_json = ?,
                        objects_json = ?,
                        total_layers = COALESCE(NULLIF(total_layers, 0), ?),
                        purge_grams = CASE WHEN ? > 0 THEN ? ELSE COALESCE(purge_grams, 0) END
                    WHERE id = ?
                    """,
                    (
                        json.dumps(summary, ensure_ascii=False),
                        json.dumps(objects, ensure_ascii=False),
                        int(ga.total_layers or 0),
                        planned_purge_g,
                        planned_purge_g,
                        sess.print_db_id,
                    ),
                )
                await conn.commit()
            finally:
                await conn.close()
        except Exception as exc:
            logger.debug("Storing print settings failed: %s", exc)
        await self._check_filament_mismatch(sess)

    async def _check_nozzle_mismatch(self, summary: dict[str, Any]) -> None:
        """Warn when the job was sliced for another nozzle size than the one installed (wrong flow / failed print)."""
        pinfo = self.state.get("printer_info") or {}
        stable_raw = str(pinfo.get("stable_nozzle_diameter") or "").strip()
        gstate_now = str(self.state.get("gcode_state") or "").strip().upper()
        stg_now = _int_or_none(self.state.get("stage_code"))
        if not stable_raw and (gstate_now == "PREPARE" or stg_now in (4, 24)):
            # Do not raise a false alarm on unconfirmed transient A1/A1 mini PREPARE / Filament Swap readings.
            return
        fitted_raw = stable_raw or str(pinfo.get("nozzle_diameter") or "").strip()
        try:
            sliced = float(str(summary.get("nozzle") or "0").replace(",", "."))
            fitted = float(fitted_raw.replace(",", ".") or "0")
        except ValueError:
            return
        if sliced <= 0 or fitted <= 0 or abs(sliced - fitted) < 0.01:
            return
        is_pl = self._is_pl()
        await emit_notification(
            category="filament_mismatch",
            severity="warning",
            title=("⚠️ Inna dysza niż w slicerze" if is_pl else "⚠️ Nozzle differs from the slicer"),
            body=(
                f"Plik pocięty na dyszę {sliced:g} mm, a w drukarce jest {fitted:g} mm. Sprawdź, zanim ruszy pierwsza warstwa."
                if is_pl
                else f"The file was sliced for a {sliced:g} mm nozzle but the printer has {fitted:g} mm. Check before the first layer."
            ),
            broadcast_ws_cb=self.broadcast_raw,
        )

    async def _check_filament_mismatch(self, sess: ActivePrintSession) -> None:
        """Once per print: warn when a tray the job uses holds a different material (or a different Bambu product)
        than the project expects. Needs the printer's mapping and the sliced G-code."""
        ga = sess.gcode
        parsed = sess.parsed_3mf
        if sess.mapping_warned or ga is None or parsed is None or not sess.ams_mapping:
            return
        trays = self.state.get("ams_trays") or {}
        types = [x.strip() for x in str(ga.settings.get("filament_type", "")).split(";")]
        names = [x.strip().strip('"') for x in str(ga.settings.get("filament_settings_id", "")).split(";")]
        problems: list[tuple[bool, str]] = []  # (material differs, text)
        is_pl = self._is_pl()
        for s_est in parsed.slots:
            idx = max(0, int(s_est.slot_id) - 1)
            pair = decode_tray_index(sess.ams_mapping[idx]) if idx < len(sess.ams_mapping) else None
            if pair is None:
                continue
            tray = trays.get(f"{pair[0]}:{pair[1]}") or {}
            if not tray.get("present"):
                continue
            want_type = (types[idx] if (idx < len(types) and types[idx]) else (s_est.filament_type or "")).upper()
            have_type = str(tray.get("tray_type") or "").upper()
            want_id = ga.filament_ids[idx] if idx < len(ga.filament_ids) else ""
            have_id = str(tray.get("tray_info_idx") or "")
            lbl = format_slot_label(pair[0], pair[1], self.state.get("ams_type", "ams_lite"))
            want_name = names[idx] if (idx < len(names) and names[idx]) else want_type
            have_name = str(tray.get("tray_sub_brands") or have_type)
            if want_type and have_type and want_type != have_type:
                problems.append((True, f"{lbl}: {have_name} ≠ {want_name}"))
            elif want_id.startswith("GF") and have_id.startswith("GF") and want_id != have_id:
                problems.append((False, f"{lbl}: {have_name} ≠ {want_name}"))
        sess.mapping_warned = True
        if not problems:
            return
        severe = any(p[0] for p in problems)
        await emit_notification(
            category="filament_mismatch",
            severity="warning" if severe else "info",
            title=(
                ("⚠️ Inny materiał w slocie niż w projekcie" if severe else "ℹ️ Inny filament w slocie niż w projekcie")
                if is_pl
                else ("⚠️ Different material loaded than the project expects" if severe else "ℹ️ Different filament loaded than the project expects")
            ),
            body=" • ".join(p[1] for p in problems),
            broadcast_ws_cb=self.broadcast_raw,
        )

    def _update_pace(self, sess: ActivePrintSession, now_mono: float | None = None) -> None:
        """Counts real RUNNING seconds since an anchor remaining-time; pauses and preparation are not counted."""
        now = time.monotonic() if now_mono is None else now_mono
        state = str(self.state.get("gcode_state") or "").upper()
        rem = int(self.state.get("remaining_minutes") or 0)
        if state != "RUNNING" or rem <= 0 or int(self.state.get("current_layer") or 0) < 1:
            sess.pace_last_mono = 0.0  # stop the clock (paused / preparing / finished)
            return
        if sess.pace_anchor_rem < 0 or rem > sess.pace_anchor_rem:
            sess.pace_anchor_rem = rem  # first sample, or the printer re-estimated upwards: restart the anchor
            sess.pace_run_secs = 0.0
            sess.pace_last_mono = now
            return
        if sess.pace_last_mono > 0:
            sess.pace_run_secs += max(0.0, min(now - sess.pace_last_mono, 1800.0))
        sess.pace_last_mono = now

    def pace_factor(self) -> float:
        """Real minutes per slicer minute for the running print (1.0 until ~8 slicer minutes have passed)."""
        sess = self._active_session
        if sess is None or sess.pace_anchor_rem < 0:
            return 1.0
        rem = int(self.state.get("remaining_minutes") or 0)
        consumed = sess.pace_anchor_rem - rem
        if consumed < 8 or sess.pace_run_secs <= 0:
            return 1.0
        f = (sess.pace_run_secs / 60.0) / consumed
        return round(max(0.7, min(1.4, f)), 3)

    async def _update_active_session_metrics(self) -> None:
        sess = self._active_session
        if sess is None or sess.finalized:
            return

        cur_layer = int(self.state["current_layer"] or 0)
        tot_layers = int(self.state["total_layers"] or 0)
        pct = int(self.state["progress_pct"] or 0)
        cur_mm = float(self.state.get("filament_used_mm") or 0.0)
        cur_g = float(self.state.get("filament_used_g") or 0.0)
        if str(self.state.get("gcode_state") or "").upper() == "PREPARE":
            # While heating / levelling nothing has been printed yet, but the printer can still report the PREVIOUS
            # job's progress and layer (100 %, 250/250) for a few messages. Recording those as maxima fired the
            # 25/50/75 % notifications at once and turned an early failure into "completed" (full grams deducted).
            pct = 0
            cur_layer = 0
        elif sess.max_progress >= 95 and 0 < pct < 10 and cur_layer <= 2 and tot_layers > 2:
            # A real print never goes from ~100 % back to its first layers: the maxima were the previous job's
            # stale values (e.g. captured while attaching). Start over from what the printer reports now.
            logger.info("Session #%s: progress restarted (%s%% -> %s%%), dropping stale maxima", sess.print_db_id, sess.max_progress, pct)
            sess.max_progress = 0
            sess.max_layer = 0
            sess.notified_milestones = set()

        self._update_pace(sess)
        if not sess.studio_checked and cur_layer>0 and tot_layers and (self.state.get("active_slot") or sess.ams_mapping) and sess.subtask_name:
            sess.studio_checked=True
            self._spawn_bg_task(studio_plan.discover(self,sess),name="studio-first-layer")

        if cur_layer > sess.max_layer:
            sess.max_layer = cur_layer
        bed_cur = float(self.state.get("bed_temp") or 0.0)
        if bed_cur > sess.max_bed_temp:
            sess.max_bed_temp = bed_cur
        if tot_layers > sess.total_layers:
            sess.total_layers = tot_layers
        if pct > sess.max_progress:
            sess.max_progress = pct
        if cur_mm > sess.max_filament_mm:
            sess.max_filament_mm = cur_mm
        if cur_g > sess.max_filament_g:
            sess.max_filament_g = cur_g
        if self.state["subtask_name"] and not sess.subtask_name:
            sess.subtask_name = self.state["subtask_name"]
        if not sess.plate_idx and self.state.get("plate_idx"):
            sess.plate_idx = self.state["plate_idx"]
        if self.state["gcode_file"] and not sess.gcode_file:
            sess.gcode_file = self.state["gcode_file"]
        new_task = str(self.state.get("task_id") or "")
        if new_task not in ("", "0") and sess.task_id in ("", "0"):
            sess.task_id = new_task
            await save_feed(sess)
            self._spawn_bg_task(self._initial_cloud_plan(sess), name="read-live-mass-task")
        if self.state["subtask_id"] and sess.subtask_id in (None, "", "0"):
            sess.subtask_id = self.state["subtask_id"]
            if sess.subtask_id != "0" and sess.driver_type == "bambu":
                await save_feed(sess)
                self._spawn_bg_task(self._initial_cloud_plan(sess), name="read-live-mass")

        self._attach_project(sess)
        if self.state.get("driver_type", "bambu") == "bambu" and not sess.ftps_in_flight:
            cur_gstate = str(self.state.get("gcode_state") or "").upper()
            if not sess.ftps_attempted and (sess.subtask_name or sess.gcode_file):
                sess.ftps_attempted = True
                if cur_gstate == "RUNNING":
                    sess.ftps_running_retried = True
                self._spawn_bg_task(self._fetch_and_parse_active_3mf(sess), name="ftps-fetch-3mf")
            elif (
                sess.ftps_attempted
                and not sess.ftps_running_retried
                and cur_gstate == "RUNNING"
                and sess.parsed_3mf is None
                and sess.subtask_name
            ):
                sess.ftps_running_retried = True
                self._spawn_bg_task(self._fetch_and_parse_active_3mf(sess), name="ftps-fetch-3mf-retry")

            elif (sess.ftps_retry_at and time.monotonic() >= sess.ftps_retry_at
                  and cur_gstate in ("RUNNING", "PAUSE") and not sess.finalized
                  and not sess.parsed_3mf and (sess.subtask_name or sess.gcode_file)):
                sess.ftps_retry_at = 0.0
                self._spawn_bg_task(self._fetch_and_parse_active_3mf(sess), name="ftps-live-retry")

        prefs = await self._get_prefs()
        is_pl = self._is_pl()
        job = sess.subtask_name or ("Wydruk" if is_pl else "Print job")

        if not sess.wet_spool_checked and self.state["active_slot"]:
            sess.wet_spool_checked = True
            if (prefs.get("notify_drying_reminder") or "true").lower() == "true":
                await self._warn_if_active_spool_needs_drying(
                    self.state["active_slot"]["ams_id"],
                    self.state["active_slot"]["slot_id"],
                    job,
                    prefs,
                )

        if not sess.notified_layer1 and cur_layer == 1:
            sess.notified_layer1 = True
            if (prefs.get("notify_stage_changes") or "true").lower() == "true":
                tot_txt = f"1 / {tot_layers}" if tot_layers > 0 else "1"
                await emit_notification(
                    category="stage",
                    severity="info",
                    title=(f"🟢 Pierwsza warstwa — {job}" if is_pl else f"🟢 First Layer — {job}"),
                    body=(
                        f"Rozpoczęto nakładanie warstwy {tot_txt}. Dobry moment, aby sprawdzić przyczepność do stołu!"
                        if is_pl
                        else f"Started printing layer {tot_txt}. Good time to verify first-layer bed adhesion!"
                    ),
                    broadcast_ws_cb=self.broadcast_raw,
                )

        if (prefs.get("notify_progress_milestones") or "true").lower() == "true":
            for m in (25, 50, 75):
                if pct >= m and m not in sess.notified_milestones:
                    sess.notified_milestones.add(m)
                    rem_min = int(self.state.get("remaining_minutes") or 0)
                    if is_pl:
                        eta_str = f", pozostało ok. {rem_min} min" if rem_min > 0 else ""
                        layer_str = f"warstwa {cur_layer}/{tot_layers}" if tot_layers > 0 else f"postęp {pct}%"
                        title_txt = f"⏳ Postęp wydruku: {m}% — {job}"
                        body_txt = f"Ukończono {pct}% ({layer_str}{eta_str})."
                    else:
                        eta_str = f", ~{rem_min} min left" if rem_min > 0 else ""
                        layer_str = f"layer {cur_layer}/{tot_layers}" if tot_layers > 0 else f"{pct}% complete"
                        title_txt = f"⏳ Print Progress: {m}% — {job}"
                        body_txt = f"Completed {pct}% ({layer_str}{eta_str})."
                    await emit_notification(
                        category="stage",
                        severity="info",
                        title=title_txt,
                        body=body_txt,
                        broadcast_ws_cb=self.broadcast_raw,
                    )

    async def _warn_if_active_spool_needs_drying(
        self,
        ams_id: int,
        slot_id: int,
        job_title: str,
        prefs: dict[str, str],
    ) -> None:
        conn = await get_db()
        try:
            spool = await resolve_spool_for_slot(conn, self.state.get("printer_id"), ams_id, slot_id)
        finally:
            await conn.close()
        if spool is None:
            return
        ev = evaluate_spool_drying(spool, prefs, is_mounted_in_ams=(ams_id not in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2)))
        if ev["needs_drying"]:
            is_pl = self._is_pl()
            slot_lbl = format_slot_label(ams_id, slot_id, self.state.get("ams_type", "ams_lite"))
            await emit_notification(
                category="drying",
                severity="warning",
                title=(
                    f"💧 Szpula w {slot_lbl} może być wilgotna!"
                    if is_pl
                    else f"💧 Spool in {slot_lbl} may need drying!"
                ),
                body=(
                    f"Drukujesz „{job_title}” z {spool['brand']} {spool['material']} {spool['color_name']} "
                    f"({ev['label_pl']}). Zalecane suszenie: {ev['recommended_temp_c']}°C przez {ev['recommended_hours']:.0f} godz."
                    if is_pl
                    else f"Printing '{job_title}' with {spool['brand']} {spool['material']} {spool['color_name']} "
                    f"({ev.get('label_en') or ev.get('label') or ''}). Recommended drying: {ev['recommended_temp_c']}°C for {ev['recommended_hours']:.0f}h."
                ),
                broadcast_ws_cb=self.broadcast_raw,
            )

    async def _has_orphan_print_for_current_job(self) -> bool:
        """After downtime a repeated filename cannot establish which job ended."""
        printer_id = self.state.get("printer_id")
        conn = await get_db()
        try:
            cur = await conn.execute(
                "SELECT subtask_id, reported_task_id FROM prints WHERE status IN ('printing', 'finalizing') "
                "AND printer_id = ? AND COALESCE(grams_deducted, 0) = 0",
                (printer_id,),
            )
            rows = await cur.fetchall()
        finally:
            await conn.close()
        return any(print_recovery.same_job(
            row["reported_task_id"], row["subtask_id"], self.state.get("task_id"), self.state.get("subtask_id")
        ) is True for row in rows)

    async def _reconcile_orphaned_printing_rows(self, initial_state: str, min_age_sec: int = 0) -> None:
        """Close orphaned `status IN ('printing', 'finalizing')` SQLite records found when connecting to an already IDLE/FINISH/FAILED printer."""
        self._last_orphan_reconcile_mono = time.monotonic()
        printer_id = self.state.get("printer_id")
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        live_sess = self._active_session
        live_db_id = (
            int(live_sess.print_db_id)
            if (live_sess is not None and not live_sess.finalized and live_sess.print_db_id)
            else None
        )
        finalizing_ids: set[int] = set(getattr(self, "_finalizing_print_ids", set()) or ())
        if live_db_id is not None:
            finalizing_ids.add(live_db_id)
        for _ps in (getattr(self, "_printer_sessions", None) or {}).values():
            if _ps is not None and not _ps.finalized and getattr(_ps, "print_db_id", None):
                finalizing_ids.add(int(_ps.print_db_id))
        for _df_sess, _ in getattr(self, "_deferred_finalizations", ()) or ():
            if getattr(_df_sess, "print_db_id", None):
                finalizing_ids.add(int(_df_sess.print_db_id))

        conn = await get_db()
        closed_count = 0
        try:
            cur = await conn.execute(
                "SELECT id, title, status, started_at, completed_at, duration_seconds FROM prints WHERE status IN ('printing', 'finalizing') AND (printer_id = ? OR printer_id IS NULL)",
                (printer_id,),
            )
            orphans = await cur.fetchall()
            if not orphans:
                return

            # A terminal state for an unrelated job says nothing about these open records.
            # Preserve the plan for an explicit decision or a later Cloud receipt.
            resolved_status = "needs_review"
            for r in orphans:
                rid = int(r["id"])
                if (live_db_id is not None and rid == live_db_id) or rid in finalizing_ids:
                    continue
                if min_age_sec > 0:
                    dt_ref = parse_iso(r["completed_at"] or r["started_at"])
                    if dt_ref is not None and (now_dt - dt_ref).total_seconds() < min_age_sec:
                        continue
                dt_s = parse_iso(r["started_at"])
                dur_s = int(r["duration_seconds"] or 0)
                if dur_s < 60 and dt_s is not None:
                    diff_s = int((now_dt - dt_s).total_seconds())
                    if diff_s > 0:
                        dur_s = min(172800, diff_s)
                await conn.execute(
                    """
                    UPDATE prints
                    SET status = ?,
                        planned_grams = CASE WHEN COALESCE(grams_deducted, 0) = 0 AND COALESCE(planned_grams, 0.0) <= 0 THEN COALESCE(filament_grams, 0.0) ELSE planned_grams END,
                        filament_grams = CASE WHEN COALESCE(grams_deducted, 0) = 0 THEN 0.0 ELSE filament_grams END,
                        duration_seconds = CASE WHEN COALESCE(duration_seconds, 0) < 60 AND ? > 0 THEN ? ELSE duration_seconds END,
                        completed_at = COALESCE(completed_at, ?)
                    WHERE id = ? AND status IN ('printing', 'finalizing')
                    """,
                    (resolved_status, dur_s, dur_s, now_iso, rid),
                )
                closed_count += 1
            await conn.commit()
        finally:
            await conn.close()

        if closed_count > 0:
            logger.info("Reconciled %d orphaned 'printing' record(s) as '%s' (state=%s).", closed_count, resolved_status, initial_state)
            await self.broadcast("refresh")
            self._spawn_bg_task(sync_cloud_tasks(broadcast_cb=lambda: self.broadcast("refresh")), name="cloud-sync-orphan")

    async def _on_gcode_state_update(
        self, prev_state: str, new_state: str, *, initial_report: dict[str, Any] | None = None
    ) -> None:
        active_states = {"RUNNING", "PAUSE", "PREPARE"}
        terminal_states = {"FINISH", "FAILED", "IDLE"}

        if new_state in active_states:
            if self._active_session is not None and not self._active_session.finalized:
                cur_sid = str(self.state.get("subtask_id") or "").strip()
                sess_sid = str(self._active_session.subtask_id or "").strip()
                sid_changed = bool(cur_sid and sess_sid and cur_sid != "0" and sess_sid != "0" and cur_sid != sess_sid)
                cur_norm = _norm_title(self.state.get("subtask_name")) or _norm_title(self.state.get("gcode_file"))
                sess_norm = _norm_title(self._active_session.subtask_name) or _norm_title(self._active_session.gcode_file)
                generic_norms = {"aktywnywydruk", "activeprint", "wydruk", "printjob"}
                cur_pct = int(self.state.get("progress_pct") or 0)
                name_changed = bool(
                    cur_norm
                    and sess_norm
                    and cur_norm not in generic_norms
                    and sess_norm not in generic_norms
                    and cur_norm != sess_norm
                    and (new_state == "PREPARE" or cur_pct + 20 < self._active_session.max_progress)
                )
                task_now = self.state.get("task_id")
                old_task = self._active_session.task_id
                task_changed = task_now not in (None, "", "0") and old_task not in ("", "0") and task_now != old_task
                if sid_changed or name_changed or task_changed:
                    prev_outcome = "completed" if _is_completed_on_idle(self._active_session, self.state) else "failed"
                    logger.info(
                        "Detected new print job ('%s') while previous session ('%s') was still open — finalizing previous as %s.",
                        self.state.get("subtask_name") or self.state.get("gcode_file"),
                        self._active_session.subtask_name or self._active_session.gcode_file,
                        prev_outcome,
                    )
                    await self._queue_finalize_print_session(prev_outcome)
            if self._active_session is None or self._active_session.finalized:
                await self._start_print_session(
                    attaching_mid_print=not self._initial_state_seen, initial_report=initial_report
                )
            else:
                await self._update_active_session_metrics()
            if self._active_session is not None and not self._active_session.finalized:
                if new_state == "PAUSE":
                    self._active_session.saw_pause = True
                    if self._active_session.paused_at_mono is None:
                        self._active_session.paused_at_mono = time.monotonic()
                elif prev_state == "PAUSE" and self._active_session.paused_at_mono is not None:
                    self._active_session.total_paused_sec += max(
                        0.0, time.monotonic() - float(self._active_session.paused_at_mono)
                    )
                    self._active_session.paused_at_mono = None
            if new_state == "PAUSE" and prev_state != "PAUSE" and self._initial_state_seen:
                prefs = await self._get_prefs()
                is_pl = self._is_pl()
                if (prefs.get("notify_stage_changes") or "true").lower() == "true":
                    job = (self._active_session.subtask_name if self._active_session else "") or ("Wydruk" if is_pl else "Print job")
                    await emit_notification(
                        category="stage",
                        severity="warning",
                        title=(f"⏸️ Wstrzymano wydruk — {job}" if is_pl else f"⏸️ Print Paused — {job}"),
                        body=(
                            f"Etap: {self.state['stage_pl']} (warstwa {self.state['current_layer']}/{self.state['total_layers']})."
                            if is_pl
                            else f"Stage: {self.state['stage_pl']} (layer {self.state['current_layer']}/{self.state['total_layers']})."
                        ),
                        broadcast_ws_cb=self.broadcast_raw,
                    )
        elif new_state in terminal_states:
            if self._active_session is not None and not self._active_session.finalized:
                if not self._initial_state_seen:
                    self._active_session.late_finalize = True
                    if new_state == "FINISH":
                        self._active_session.max_progress = max(self._active_session.max_progress, 100)
                if not self._initial_state_seen and (new_state == "IDLE" or print_recovery.same_job(
                    self._active_session.task_id, self._active_session.subtask_id,
                    self.state.get("task_id"), self.state.get("subtask_id")
                ) is not True):
                    # The session survived an MQTT outage. Do not bill the last observed layer as an abort.
                    pending = self._active_session
                    self._active_session = None
                    if self._printer_sessions.get(pending.printer_id) is pending:
                        self._printer_sessions.pop(pending.printer_id, None)
                    await self._reconcile_orphaned_printing_rows(new_state)
                    return
                outcome = "completed" if (new_state == "FINISH" or (new_state == "IDLE" and _is_completed_on_idle(self._active_session, self.state))) else "failed"
                await self._queue_finalize_print_session(outcome)
                if not self._initial_state_seen:
                    await self._reconcile_orphaned_printing_rows(new_state)
            elif not self._initial_state_seen:
                if new_state in ("FINISH", "FAILED") and await self._has_orphan_print_for_current_job():
                    # A fresh IDLE can still expose the last layer or percentage of a cancelled job.
                    await self._start_print_session(attaching_mid_print=True)
                    sess_late = self._active_session
                    if sess_late is not None and not sess_late.finalized:
                        sess_late.late_finalize = True
                        if new_state == "FINISH":
                            sess_late.max_progress = max(sess_late.max_progress, 100)
                        late_outcome = "completed" if new_state == "FINISH" else "failed"
                        logger.info("Late-finalizing print '%s' that ended while offline (%s).", sess_late.subtask_name, late_outcome)
                        await self._queue_finalize_print_session(late_outcome)
                await self._reconcile_orphaned_printing_rows(new_state)
                if new_state in ("FINISH", "FAILED"):
                    prefs_f = await self._get_prefs()
                    if bool(prefs_f.get("bambu_cloud_token")) and (prefs_f.get("cloud_sync_enabled") or "true").lower() == "true":
                        self._spawn_bg_task(sync_cloud_tasks(broadcast_cb=lambda: self.broadcast("refresh")), name="cloud-sync-terminal")
                if new_state == "FINISH":
                    prefs = await self._get_prefs()
                    is_pl = self._is_pl()
                    target_c = _safe_float_pref(prefs, "bed_cooled_temp_c", 35.0)
                    bed_c = float(self.state.get("bed_temp") or 0.0)
                    if self.state.get("subtask_name"):
                        self.state["last_finished_title"] = self.state["subtask_name"]
                    if bed_c > target_c:
                        self._bed_cooldown_armed = True
                        self._bed_cooldown_target_c = target_c
                        self._bed_cooldown_start_c = max(self._bed_cooldown_start_c, bed_c, target_c + 5.0)
                        self._bed_cooldown_title = self.state.get("subtask_name") or (
                            "ostatni wydruk" if is_pl else "finished print"
                        )
                        self.state["bed_cooldown_waiting"] = True
                        self._sync_bed_cooldown_progress(bed_c, target_c)
                        self.state["finish_ready_to_clear"] = False
                        if (prefs.get("active_fan_until_bed_cooled") or "false").lower() == "true" and not self._active_cool_fan_on:
                            await self._engage_active_bed_cooling(target_c, bed_c, reconfirm=True)
                    else:
                        self._bed_cooldown_armed = False
                        self._cancel_active_cool_reconfirm()
                        self._cancel_active_cool_sweep()
                        self._active_cool_fan_on = False
                        self._active_cool_started_mono = None
                        self._active_cool_sweep_cfg = None
                        self.state["bed_cooldown_waiting"] = False
                        self.state["active_bed_cooling"] = False
                        self.state["active_bed_sweep"] = False
                        self.state["stage_pl"] = (
                            "Wydruk gotowy — zdejmij ze stołu"
                            if is_pl
                            else "Print finished — ready to remove from plate"
                        )
                        self.state["finish_ready_to_clear"] = (
                            prefs.get("auto_clear_finished_after_cooldown") or "true"
                        ).lower() == "true"
            elif (time.monotonic() - self._last_orphan_reconcile_mono) >= 30.0:
                await self._reconcile_orphaned_printing_rows(new_state, min_age_sec=60)

    async def _start_print_session(
        self, attaching_mid_print: bool = False, *, initial_report: dict[str, Any] | None = None
    ) -> None:
        drv_type = str(self.state.get("driver_type") or "bambu").lower()
        self.state["job_settings"] = None  # refilled once this job's G-code is read
        # The MQTT parser has already normalized the current frame. A session can
        # start with RUNNING instead of PREPARE, including after a missed transition.
        # Never inherit missing counters or the previous job's terminal 100%.
        fresh = initial_report if self.state.get("gcode_state") == "RUNNING" else None
        if not attaching_mid_print:
            if self.state.get("progress_pct") == 100:
                fresh = None
            for field, key in (("mc_percent", "progress_pct"), ("layer_num", "current_layer"),
                               ("total_layer_num", "total_layers"), ("mc_remaining_time", "remaining_minutes")):
                if not fresh or field not in fresh:
                    self.state[key] = 0
            self.state["filament_used_mm"] = 0.0
            self.state["filament_used_g"] = 0.0
            self.state["plate_cleared"] = False
            self.state["finish_ready_to_clear"] = False
            self._cleared_subtask = ""

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        existing_started_at: str | None = None
        is_pl = self._is_pl()
        conn = await get_db()
        try:
            printer_id = self.state.get("printer_id")
            cur = await conn.execute(
                "SELECT ams_id, slot_id, spool_id FROM slot_assignments WHERE printer_id = ?",
                (printer_id,),
            )
            rows = await cur.fetchall()
            snapshot = {(int(r["ams_id"]), int(r["slot_id"])): int(r["spool_id"]) for r in rows}

            default_job_lbl = "Aktywny wydruk" if is_pl else "Active Print"
            title = self.state["subtask_name"] or self.state["gcode_file"] or default_job_lbl
            subtask_id = str(self.state["subtask_id"] or "").strip() or None
            cur_norm = _norm_title(self.state["subtask_name"]) or _norm_title(self.state["gcode_file"])

            existing_id = None
            existing_thumb = None
            if subtask_id and subtask_id != "0":
                if printer_id is not None:
                    cur2 = await conn.execute(
                        "SELECT id, thumbnail_file, started_at, title, status, grams_deducted, reported_task_id FROM prints "
                        "WHERE subtask_id = ? AND (printer_id = ? OR printer_id IS NULL) ORDER BY id DESC LIMIT 1",
                        (subtask_id, printer_id),
                    )
                else:
                    cur2 = await conn.execute(
                        "SELECT id, thumbnail_file, started_at, title, status, grams_deducted, reported_task_id FROM prints "
                        "WHERE subtask_id = ? ORDER BY id DESC LIMIT 1",
                        (subtask_id,),
                    )
                r2 = await cur2.fetchone()
                if r2 and print_recovery.same_job(
                    r2["reported_task_id"], subtask_id, self.state.get("task_id"), subtask_id
                ) is False:
                    r2 = None
                # Some devices send a bare IDLE before their first full RUNNING frame.
                # Only reclaim this same printer/task after a short reconnect, before any user decision.
                if r2 and r2["status"]=="needs_review" and self.state.get("gcode_state") in ("RUNNING","PAUSE"):
                    restored=await conn.execute(
                        "UPDATE prints SET status='printing',completed_at=NULL WHERE id=? AND printer_id=? "
                        "AND subtask_id=? AND status='needs_review' AND grams_deducted=0 "
                        "AND completed_at>=datetime('now','-2 minutes')",
                        (r2["id"],printer_id,subtask_id))
                    if restored.rowcount:
                        r2=dict(r2,status="printing")
                # Only re-attach to an open printing row (or a stuck finalizing row when attaching mid-print).
                # Never hijack a terminal failed/cancelled/completed row on a fresh reprint of the same subtask_id,
                # which would otherwise keep status='failed' and inflate duration/energy by days.
                r2_status = str(r2["status"] or "") if r2 else ""
                r2_reusable = bool(r2) and (
                    r2_status == "printing"
                    or (attaching_mid_print and r2_status == "finalizing" and not int(r2["grams_deducted"] or 0))
                )
                if r2 and r2_reusable:
                    existing_id = int(r2["id"])
                    existing_thumb = r2["thumbnail_file"]
                    existing_started_at = r2["started_at"]

            orphan_titles: list[str] = []
            finalizing_ids: set[int] = set(getattr(self, "_finalizing_print_ids", set()) or ())
            for _df_sess, _ in getattr(self, "_deferred_finalizations", ()) or ():
                if getattr(_df_sess, "print_db_id", None):
                    finalizing_ids.add(int(_df_sess.print_db_id))
            if existing_id is not None and int(existing_id) in finalizing_ids:
                existing_id = None
                existing_thumb = None
                existing_started_at = None
            # Inspect open 'printing'/'finalizing' rows: attach ONLY if same subtask_name, close any mismatched orphaned rows!
            cur_act = await conn.execute(
                """
                SELECT id, thumbnail_file, started_at, title, filename, filament_grams, grams_deducted, subtask_id, reported_task_id
                FROM prints
                WHERE status IN ('printing', 'finalizing') AND (printer_id = ? OR printer_id IS NULL)
                ORDER BY id DESC
                """,
                (printer_id,),
            )
            open_rows = await cur_act.fetchall()
            for r_act in open_rows:
                rid = int(r_act["id"])
                if existing_id == rid or rid in finalizing_ids:
                    continue
                r_norm = _norm_title(r_act["title"]) or _norm_title(r_act["filename"])
                same_job = bool(
                    (cur_norm and r_norm and cur_norm == r_norm)
                    or (
                        attaching_mid_print
                        and existing_id is None
                        and (not cur_norm or r_act["title"] in ("Aktywny wydruk", "Active Print"))
                    )
                )
                identity = print_recovery.same_job(
                    r_act["reported_task_id"], r_act["subtask_id"], self.state.get("task_id"), subtask_id
                )
                if identity is not None:
                    same_job = identity
                if existing_id is None and same_job:
                    existing_id = rid
                    existing_thumb = r_act["thumbnail_file"]
                    existing_started_at = r_act["started_at"]
                else:
                    orphan_status = "needs_review"
                    if not int(r_act["grams_deducted"] or 0):
                        orphan_titles.append(str(r_act["title"] or r_act["filename"] or ""))
                    await conn.execute(
                        """
                        UPDATE prints
                        SET status = ?,
                            planned_grams = CASE
                                WHEN COALESCE(planned_grams, 0.0) > 0 THEN planned_grams
                                ELSE COALESCE(filament_grams, 0.0)
                            END,
                            filament_grams = CASE
                                WHEN COALESCE(grams_deducted, 0) = 1 THEN filament_grams
                                ELSE 0.0
                            END,
                            completed_at = COALESCE(completed_at, ?)
                        WHERE id = ?
                        """,
                        (orphan_status, now_iso, rid),
                    )

            src_tag = drv_type if drv_type != "bambu" else ("lan" if self.state["lan_connected"] else "cloud")
            feed_json = None
            studio_json = None
            resume_file_json = None
            if existing_id is not None:
                # Use the exact open row, never a title or a previous printer's mapping.
                feed = await conn.execute(
                    "SELECT active_feed_json,studio_plan_json,resume_file_json FROM prints WHERE id = ? AND printer_id = ? "
                    "AND status IN ('printing', 'finalizing') AND grams_deducted = 0",
                    (existing_id, printer_id),
                )
                saved = await feed.fetchone()
                feed_json = saved["active_feed_json"] if saved else None
                studio_json = saved["studio_plan_json"] if saved else None
                if saved and attaching_mid_print:
                    resume_file_json = saved["resume_file_json"]
            else:
                cur3 = await conn.execute(
                    """
                    INSERT INTO prints (
                        printer_id, title, filename, status, source, subtask_id,
                        grams_deducted, started_at
                    ) VALUES (?, ?, ?, 'printing', ?, ?, 0, ?)
                    """,
                    (
                        printer_id,
                        title,
                        self.state["gcode_file"] or "",
                        src_tag,
                        subtask_id if subtask_id != "0" else None,
                        now_iso,
                    ),
                )
                existing_id = cur3.lastrowid
            await conn.commit()
        finally:
            await conn.close()

        prefs_o = await self._get_prefs() if orphan_titles else {}
        cloud_on = bool(prefs_o.get("bambu_cloud_token")) and (prefs_o.get("cloud_sync_enabled") or "true").lower() == "true"
        if orphan_titles and cloud_on:
            # Signed in to Bambu Cloud: the cloud task history fills the real usage in on the next sync.
            self._spawn_bg_task(sync_cloud_tasks(broadcast_cb=lambda: self.broadcast("refresh")), name="cloud-sync-reconcile")
        elif orphan_titles:
            # A job that ended while SpoolPilot was off (PC asleep/closed) and a new one has started since: its real
            # end is unknown here. Cloud sync fixes it automatically when signed in; otherwise ask the user.
            is_pl_o = self._is_pl()
            names = ", ".join(t for t in orphan_titles[:3] if t) or ("poprzedni wydruk" if is_pl_o else "previous print")
            try:
                await emit_notification(
                    category="print_unconfirmed",
                    severity="warning",
                    title=("❓ Potwierdź zużycie filamentu" if is_pl_o else "❓ Confirm filament usage"),
                    body=(
                        f"{names} — brakuje wyniku. W Historii potwierdź wynik, szpule i zużycie."
                        if is_pl_o
                        else f"{names} — outcome unknown. Confirm the result, reels and usage in History."
                    ),
                    broadcast_ws_cb=self.broadcast_raw,
                )
            except Exception as exc:  # noqa: BLE001 - a notification must never break attaching
                logger.debug("Unconfirmed-print notification failed: %s", exc)

        # Attaching while the printer is still PREPARE-ing (e.g. SpoolPilot restarted after an update during heating):
        # it still reports the PREVIOUS job's 100 % / last layer. Taking those as the new job's maxima made a print
        # cancelled at layer 3 count as finished (full grams deducted). Nothing is printed in PREPARE: start at 0.
        attach_in_prepare = attaching_mid_print and str(self.state.get("gcode_state") or "").upper() == "PREPARE"
        cur_pct = int(self.state["progress_pct"] or 0) if ((attaching_mid_print or fresh) and not attach_in_prepare) else 0
        cur_layer = int(self.state["current_layer"] or 0) if ((attaching_mid_print or fresh) and not attach_in_prepare) else 0
        tot_layers = int(self.state["total_layers"] or 0) if (attaching_mid_print or fresh) else 0
        cur_mm = float(self.state.get("filament_used_mm") or 0.0) if attaching_mid_print else 0.0
        cur_g = float(self.state.get("filament_used_g") or 0.0) if attaching_mid_print else 0.0
        already_passed = {m for m in (25, 50, 75) if cur_pct >= m} if attaching_mid_print else set()
        sess_started_iso = str(existing_started_at) if existing_started_at else now_iso

        restored_skipped: dict[int, int] = {}
        restored_snapshots: list[dict[str, Any]] = []
        restored_max_used_g: float = 0.0
        restored_max_by_spool: dict[str, float] = {}
        if attaching_mid_print and not attach_in_prepare:
            restored_skipped, restored_snapshots, restored_max_used_g, restored_max_by_spool = (
                await self._load_skipped_state(existing_id, title)
            )
        else:
            await self._clear_skipped_objects()

        sess = ActivePrintSession(
            print_db_id=existing_id,
            printer_id=printer_id,
            ams_type=str(self.state.get("ams_type") or "ams_lite"),
            avg_watts=float(self.state.get("avg_watts") or 0.0),
            subtask_name=self.state["subtask_name"],
            gcode_file=self.state["gcode_file"],
            plate_idx=self.state.get("plate_idx"),
            subtask_id=self.state["subtask_id"],
            task_id=str(self.state.get("task_id") or ""),
            started_at_iso=sess_started_iso,
            started_monotonic=time.monotonic(),
            max_layer=cur_layer,
            total_layers=tot_layers,
            max_progress=cur_pct,
            skipped_objects=restored_skipped,
            skipped_snapshots=restored_snapshots,
            max_used_so_far_g=restored_max_used_g,
            max_used_by_spool=restored_max_by_spool,
            max_filament_mm=cur_mm,
            max_filament_g=cur_g,
            driver_type=drv_type,
            mounted_spool_id=self.state.get("mounted_spool_id"),
            slot_snapshot=snapshot,
            thumbnail_file=existing_thumb,
            notified_layer1=(attaching_mid_print and cur_layer >= 1),
            notified_milestones=already_passed,
            wet_spool_checked=attaching_mid_print,
        )
        if not attaching_mid_print and not feed_json and cur_layer <= 1 and sess.ams_type != "none":
            for pair in snapshot:
                if pair[0] in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2):
                    continue
                tray = (self.state.get("ams_trays") or {}).get(f"{pair[0]}:{pair[1]}") or {}
                remain = tray.get("remain")
                if (type(remain) is int and 0 < remain <= 100 and tray.get("present") is not False
                        and not self.is_slot_bypassed(sess.printer_id, *pair)):
                    sess.drift_start_remaining[pair] = remain
                    if sess.ams_type == "ams_lite":
                        sess.start_remaining[pair] = remain
        restore_feed(sess, feed_json)
        sess.resume_file_json = resume_file_json
        if studio_json and attaching_mid_print:
            try:
                saved_plan = json.loads(studio_json)
                if isinstance(saved_plan, dict) and saved_plan.get("job") == existing_id:
                    sess.studio_plan = saved_plan
            except (TypeError, ValueError):
                pass
        # During PREPARE / layer 0, Bambu often still reports the PREVIOUS print's loaded tray in tray_now.
        # Only record the initial tray in active_trays_seen once extrusion has actually started (RUNNING or layer >= 1).
        if self.state["active_slot"]:
            init_tray = (self.state["active_slot"]["ams_id"], self.state["active_slot"]["slot_id"])
            if cur_layer >= 1 or str(self.state.get("gcode_state") or "").upper() == "RUNNING":
                if not self.is_slot_bypassed(sess.printer_id, *init_tray):
                    sess.observe_material(init_tray, self.state.get("ams_trays") or {})
                if init_tray not in sess.active_trays_seen:
                    sess.active_trays_seen.append(init_tray)
                if not sess.tray_log or sess.tray_log[-1][1] != init_tray:
                    sess.tray_log.append((cur_layer, init_tray))
        # The job's mapping may arrive in the same MQTT report as the state change, just before this session:
        # adopt it only if it is fresh, never a previous job's.
        if (not sess.mapping_from_command and self.state.get("ams_mapping")
                and (time.monotonic() - self._ams_mapping_mono) < 180.0):
            sess.ams_mapping = list(self.state["ams_mapping"])
            sess.mapping_from_command = bool(self._ams_mapping_from_command)
        self._active_session = sess
        self._attach_project(sess)
        if printer_id is not None:
            self._printer_sessions[int(printer_id)] = sess
        await save_feed(sess)
        if restored_skipped:
            self._sync_skipped_state(sess)
        self._bed_cooldown_armed = False
        self._bed_cooldown_target_override = None
        self._cancel_active_cool_reconfirm()
        self._cancel_active_cool_sweep()
        self._active_cool_fan_on = False
        self._active_cool_started_mono = None
        self._active_cool_sweep_cfg = None
        self.state["bed_cooldown_waiting"] = False
        self.state["active_bed_cooling"] = False
        self.state["active_bed_sweep"] = False
        logger.info("Started tracking print session #%s (%s): '%s'", existing_id, drv_type, sess.subtask_name or sess.gcode_file)

        if not attaching_mid_print:
            prefs = await self._get_prefs()
            if (prefs.get("notify_stage_changes") or "true").lower() == "true":
                job_lbl = sess.subtask_name or ("Nowy wydruk" if is_pl else "New print job")
                await emit_notification(
                    category="stage",
                    severity="info",
                    title=(f"🚀 Rozpoczęto zadanie — {job_lbl}" if is_pl else f"🚀 Print Started — {job_lbl}"),
                    body=(
                        f"Drukarka {self._printer_label()} rozpoczęła przygotowanie do druku."
                        if is_pl
                        else f"{self._printer_label()} started preparing the print job."
                    ),
                    broadcast_ws_cb=self.broadcast_raw,
                )

        if drv_type == "bambu" and cur_layer>0 and tot_layers and sess.active_trays_seen:
            sess.studio_checked=True
            self._spawn_bg_task(studio_plan.discover(self,sess),name="studio-resume")
        if drv_type == "bambu" and any(v not in (None, "", "0") for v in (sess.subtask_id, sess.task_id)):
            self._spawn_bg_task(self._initial_cloud_plan(sess), name="read-live-mass")
        if drv_type == "bambu" and (sess.subtask_name or sess.gcode_file or sess.resume_file_json):
            sess.ftps_attempted = True
            if str(self.state.get("gcode_state") or "").upper() == "RUNNING":
                sess.ftps_running_retried = True
            self._spawn_bg_task(self._fetch_and_parse_active_3mf(sess), name="ftps-fetch-3mf")

    async def accept_cloud_tasks(self, tasks: list) -> None:
        session = self._active_session
        if session is None or session.finalized or self.state.get("lan_only"):
            return
        plan = read_plan(self.state, session, tasks)
        if plan is None and session.cloud_plan and session.cloud_plan.matches(self.state,session):
            # A partial page without this job does not invalidate its already verified estimate.
            if not any(isinstance(t,dict) and str(t.get("id"))==session.cloud_plan.task
                       and str(t.get("deviceId") or "").strip().upper()==session.cloud_plan.device for t in tasks):
                return
        from .services import cloud_plate
        key = cloud_plate.identify(self.state, session, tasks)
        if key != session.profile_key:
            session.profile_key = key
            session.profile_plate = None
            session.profile_retry_at = 0
        if session.cloud_plan != plan:
            session.cloud_plan = plan
            await self.broadcast("refresh")
        if key and session.ftps_failures:
            self._spawn_bg_task(cloud_plate.recover(self,session), name="cloud-plate-header")

    async def _initial_cloud_plan(self, session: ActivePrintSession) -> None:
        from .bambu_cloud import fetch_cloud_tasks, is_cloud_rate_limited
        if self.state.get("lan_only"):
            return
        prefs = await self._get_prefs()
        token = prefs.get("bambu_cloud_token")
        if not token or (prefs.get("cloud_sync_enabled") or "true").lower() != "true":
            return
        await asyncio.sleep(3)
        if (self.state.get("lan_only") or self._active_session is not session or session.finalized or session.cloud_plan
                or session.parsed_3mf or is_cloud_rate_limited()[0]):
            return
        try:
            page = await fetch_cloud_tasks(token, prefs.get("bambu_cloud_region") or "global", limit=30,
                                           device_id=self.state.get("serial_number") or None)
            if self._active_session is session and not session.cloud_plan:
                await self.accept_cloud_tasks(page.get("hits") or [])
        except Exception:
            logger.debug("Running task mass unavailable. Waiting for regular sync.")

    async def _fetch_and_parse_active_3mf(self, sess: ActivePrintSession, during_finalize: bool = False) -> None:
        if sess.ftps_in_flight:
            return
        if not during_finalize and sess.finalized and sess.parsed_3mf is not None:
            return
        sess.ftps_in_flight = True
        hint = None
        sess.ftps_status = "reading"
        sess.ftps_retry_at = 0.0
        try:
            if not during_finalize and not sess.resume_file_json:
                import os as _os_ftps

                delay_s = 0.2 if _os_ftps.environ.get("SPOOLPILOT_FAST_FTPS_FETCH") == "1" else 4.0
                await asyncio.sleep(delay_s)
            if not during_finalize and sess.finalized and sess.parsed_3mf is not None:
                return
            is_tracked = (self._active_session is sess) or (
                sess.printer_id is not None and self._printer_sessions.get(int(sess.printer_id)) is sess
            )
            if not is_tracked and not sess.finalized:
                return
            target_pid = sess.printer_id if sess.printer_id is not None else self.state.get("printer_id")
            conn = await get_db()
            try:
                cur = await conn.execute("SELECT id, serial_number, ip_address, access_code, model, lan_only FROM printers WHERE id = ?", (target_pid,))
                prow = await cur.fetchone()
            finally:
                await conn.close()
            if not prow:
                return

            ensure_dirs()
            data_dir = get_data_dir()
            temp_dir = data_dir / "temp"
            thumbs_dir = data_dir / "thumbnails"
            temp_dir.mkdir(parents=True, exist_ok=True)
            thumbs_dir.mkdir(parents=True, exist_ok=True)

            wanted_plate = studio_plan.plate_number({"gcode_file": sess.gcode_file, "plate_idx": sess.plate_idx}) or None
            hint = sess.project_hint
            if hint and not hint.matches(self.state, sess):
                if hint.mapping and sess.ams_mapping == list(hint.mapping):
                    sess.mapping_from_command = False
                    sess.ams_mapping = []
                sess.project_hint = hint = None
            if hint and hint.plate and not wanted_plate:
                wanted_plate = hint.plate
            via_cloud = False
            cached = None
            if sess.resume_file_json:
                cached = await asyncio.to_thread(print_recovery.recover, data_dir, sess, wanted_plate)
            if cached:
                dl_path, wanted_plate = cached
            else:
                async def read_plate(code):
                    return await download_print_3mf(
                        ip_address=prow["ip_address"], access_code=code, subtask_name=sess.subtask_name,
                        gcode_file=hint.local if hint and hint.local else sess.gcode_file, dest_dir=temp_dir,
                        report=lambda reason: setattr(sess, "ftps_status", reason),
                        model=prow["model"] or str(self.state.get("model") or ""),
                        digest=hint.digest if hint else "",
                    )

                def active():
                    return (self._active_session is sess and not sess.finalized
                            and self.state.get("printer_id")==target_pid and not self.state.get("lan_only")
                            and str(self.state.get("serial_number") or "").strip().upper()
                            ==str(prow["serial_number"] or "").strip().upper())

                dl_path = await read_plate(prow["access_code"])
                if (not dl_path and sess.ftps_status in {"auth","missing_code"} and not during_finalize
                        and not sess.ftps_checked_code and active()):
                    from .services import printer_login
                    sess.ftps_checked_code = True
                    if await printer_login.refresh(prow,active) and active():
                        conn = await get_db()
                        try:
                            updated = await (await conn.execute(
                                "SELECT access_code FROM printers WHERE id=? AND serial_number=? AND ip_address=?",
                                (target_pid,prow["serial_number"],prow["ip_address"]))).fetchone()
                        finally:
                            await conn.close()
                        if updated and active():
                            sess.ftps_status = "reading"
                            dl_path = await read_plate(updated["access_code"])
                if not dl_path and sess.ftps_status in {"auth","denied"}:
                    sess.ftps_running_retried = True
                if hint and not dl_path and hint.host and not during_finalize:
                    async def eligible():
                        if not active() or not hint.matches(self.state,sess) or sess.project_hint is not hint:
                            return False
                        conn = await get_db()
                        try:
                            row = await (await conn.execute(
                                "SELECT 1 FROM printers WHERE id=? AND is_active=1 AND serial_number=? "
                                "AND COALESCE(lan_only,0)=0",(target_pid,hint.serial))).fetchone()
                            return bool(row) and str(await get_setting(conn,"cloud_sync_enabled","true")).lower()=="true"
                        finally:
                            await conn.close()
                    if await eligible():
                        dl_path = await asyncio.to_thread(job_file.retrieve,hint,temp_dir)
                        if dl_path and not await eligible():
                            dl_path.unlink(missing_ok=True)
                            return
                        via_cloud = bool(dl_path)
                if dl_path and sess.project_hint and (not hint or sess.project_hint.digest != hint.digest):
                    dl_path.unlink(missing_ok=True)
                    sess.ftps_status = "mismatch"
                    return
            sess.ftps_hint = None
            if not dl_path:
                if (not during_finalize and not sess.finalized and wanted_plate
                        and sess.ftps_status == "missing_file" and not sess.cloud_plan and not sess.studio_plan):
                    from .services.lan_ftps import ftps_slice_hint
                    sess.ftps_hint = await ftps_slice_hint(
                        prow["ip_address"], prow["access_code"], prow["model"], wanted_plate)
                return
            try:
                parsed = await asyncio.get_running_loop().run_in_executor(None, parse_3mf_file, dl_path, wanted_plate)
            except Exception as exc:
                sess.ftps_status = "invalid"
                logger.warning("Failed to parse downloaded .3mf '%s': %s", dl_path.name, exc)
                try:
                    if not cached:
                        dl_path.unlink(missing_ok=True)
                except OSError:
                    pass
                return
            is_tracked_dl = (self._active_session is sess) or (
                sess.printer_id is not None and self._printer_sessions.get(int(sess.printer_id)) is sess
            )
            if not is_tracked_dl and not sess.finalized:
                try:
                    if not cached:
                        dl_path.unlink(missing_ok=True)
                except OSError as exc:
                    logger.debug("Cleanup temp 3MF failed: %s", exc)
                return
            if hint and not cached and not hint.matches(self.state,sess):
                dl_path.unlink(missing_ok=True)
                return
            if (wanted_plate and parsed.plate_index != wanted_plate) or (
                    parsed.total_layers and sess.total_layers and parsed.total_layers != sess.total_layers):
                sess.ftps_status = "mismatch"
                if not cached:
                    dl_path.unlink(missing_ok=True)
                return
            if not parsed.total_grams or not parsed.slots:
                sess.ftps_status = "invalid"
                if not cached:
                    dl_path.unlink(missing_ok=True)
                return
            receipt = sess.resume_file_json if cached else None
            if not cached and not during_finalize and not sess.finalized:
                dl_path, receipt = await asyncio.to_thread(print_recovery.preserve, data_dir, sess, dl_path, parsed)
            if parsed.thumbnail_bytes and sess.print_db_id and not sess.thumbnail_file:
                thumb_name = f"lan_{sess.print_db_id}.png"
                (thumbs_dir / thumb_name).write_bytes(parsed.thumbnail_bytes)
                sess.thumbnail_file = thumb_name

            if sess.print_db_id and not sess.finalized:
                conn = await get_db()
                try:
                    clean_title = _preferred_print_title(sess.subtask_name, parsed.title, "Wydruk")
                    await conn.execute(
                        """
                        UPDATE prints
                        SET title = ?,
                            plate_index = COALESCE(?, plate_index),
                            resume_file_json = ?,
                            archive_3mf_path = COALESCE(?, archive_3mf_path),
                            total_layers = COALESCE(?, total_layers),
                            planned_grams = CASE WHEN ? > 0 THEN ? ELSE planned_grams END,
                            filament_grams = CASE WHEN grams_deducted = 0 AND ? > 0 THEN ? ELSE filament_grams END,
                            thumbnail_file = COALESCE(?, thumbnail_file)
                        WHERE id = ? AND status = 'printing'
                        """,
                        (
                            clean_title,
                            parsed.plate_index,
                            receipt,
                            str(dl_path) if receipt else None,
                            parsed.total_layers,
                            parsed.total_grams,
                            parsed.total_grams,
                            parsed.total_grams,
                            parsed.total_grams,
                            sess.thumbnail_file,
                            sess.print_db_id,
                        ),
                    )
                    await conn.commit()
                finally:
                    await conn.close()
                sess.resume_file_json = receipt
            sess.ftps_status = "cached" if cached else "cloud_3mf" if via_cloud else "ready"
            sess.project_hint = None
            sess.path_3mf = dl_path
            sess.parsed_3mf = parsed
            try:
                sess.gcode = await asyncio.get_running_loop().run_in_executor(
                    None, analyze_gcode_in_3mf, dl_path, parsed.plate_index or wanted_plate
                )
            except Exception as exc:  # optional extra, never block the session
                logger.debug("G-code analysis unavailable: %s", exc)
                sess.gcode = None
            if sess.gcode is not None and len(parsed.slots) >= 2:
                sess.color_changes = list(sess.gcode.color_changes)
            await self._after_gcode_analysis(sess, parsed, persist_only=(during_finalize or sess.finalized))

            if sess.gcode is not None and sess.skipped_objects:
                self._backfill_skipped_snapshots(sess)
                await self._save_skipped_objects(sess)
            if sess.print_db_id and not sess.finalized:
                await self.broadcast("refresh")
        finally:
            sess.ftps_in_flight = False
            if sess.ftps_status == "reading":
                sess.ftps_status = "transfer"
            if not sess.parsed_3mf and not sess.finalized and not during_finalize:
                # The next live report drives retries. No timer survives a finished job.
                delays = (15, 30, 60, 120, 300)
                delay = delays[min(sess.ftps_failures, len(delays)-1)]
                if sess.ftps_status in {"missing_ip", "missing_code", "auth", "denied"}:
                    delay = 300
                if sess.project_hint and sess.project_hint is not hint:
                    delay = 0  # A matching command arrived while the first FTPS request was in flight.
                sess.ftps_retry_at = time.monotonic() + delay
                sess.ftps_failures += 1
                if sess.profile_key:
                    from .services import cloud_plate
                    self._spawn_bg_task(cloud_plate.recover(self,sess), name="cloud-plate-header")
                await self.broadcast("refresh")

    async def _detach_session_for_finalize(self) -> ActivePrintSession | None:
        sess = self._active_session
        if sess is None or sess.finalized:
            return None
        if getattr(sess, "paused_at_mono", None) is not None:
            sess.total_paused_sec += max(0.0, time.monotonic() - float(sess.paused_at_mono))
            sess.paused_at_mono = None
        await self._update_active_session_metrics()
        # Retain ownership while runtime is flushed, until the detached job is registered.
        await self._flush_runtime_seconds()
        sess.finalized = True
        self._active_session = None
        sess_pid = getattr(sess, "printer_id", None)
        pr_sessions = getattr(self, "_printer_sessions", None)
        if sess_pid is not None and isinstance(pr_sessions, dict) and pr_sessions.get(int(sess_pid)) is sess:
            pr_sessions.pop(int(sess_pid), None)
        # Snapshot printer-specific live state while still on Print #1 so concurrent Print #2 or printer switch never leaks into Print #1
        sess._detached_camera_protocol = (self.state.get("printer_spec") or {}).get("camera_protocol", "tls_6000")
        sess._detached_ams_trays = dict(self.state.get("ams_trays") or {})
        sess.max_filament_mm = max(
            float(getattr(sess, "max_filament_mm", 0.0) or 0.0),
            float(self.state.get("filament_used_mm") or 0.0),
        )
        sess.max_filament_g = max(
            float(getattr(sess, "max_filament_g", 0.0) or 0.0),
            float(self.state.get("filament_used_g") or 0.0),
        )
        self.state["job_settings"] = None
        # Clear Print #1's mapping immediately so a quick Print #2 started within 180s from the printer screen
        # is never blocked from receiving its own print.mapping.
        self.state.pop("ams_mapping", None)
        self.state["use_ams"] = None
        self._ams_mapping_from_command = False
        self._ams_mapping_mono = 0.0
        if sess.print_db_id:
            if not hasattr(self, "_finalizing_print_ids"):
                self._finalizing_print_ids = set()
            self._finalizing_print_ids.add(int(sess.print_db_id))
            try:
                conn_fin = await get_db()
                try:
                    await conn_fin.execute(
                        "UPDATE prints SET status = 'finalizing', completed_at = COALESCE(completed_at, datetime('now')) WHERE id = ? AND status = 'printing'",
                        (sess.print_db_id,),
                    )
                    await conn_fin.commit()
                finally:
                    await conn_fin.close()
            except Exception as exc:
                logger.debug("Could not mark print #%s finalizing: %s", sess.print_db_id, exc)
        return sess

    async def _queue_finalize_print_session(self, outcome: str) -> None:
        """Detach active session under _mqtt_payload_lock and defer heavy FTPS/camera/backup I/O until lock release."""
        sess = await self._detach_session_for_finalize()
        if sess is None:
            return
        if getattr(self, "_inside_mqtt_lock", False):
            self._deferred_finalizations.append((sess, outcome))
        else:
            await self._finalize_detached_session(sess, outcome)

    async def _finalize_print_session(self, outcome: str) -> None:
        sess = await self._detach_session_for_finalize()
        if sess is None:
            return
        await self._finalize_detached_session(sess, outcome)

    async def _finalize_detached_session(self, sess: ActivePrintSession, outcome: str) -> None:
        try:
            await self._finalize_detached_session_body(sess, outcome)
        finally:
            if getattr(sess, "print_db_id", None) and hasattr(self, "_finalizing_print_ids"):
                self._finalizing_print_ids.discard(int(sess.print_db_id))

    def _observe_tray_drift_sample(self, ams_id: int, slot_id: int, tray_info: dict[str, Any]) -> None:
        """Track per-slot AMS % readings, mid-print run-dry events, and tangle retractions purely from MQTT."""
        sess = self._active_session
        if sess is None or sess.finalized or ams_id in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2):
            return
        if self.is_slot_bypassed(sess.printer_id, int(ams_id), int(slot_id)):
            return
        gstate = str(self.state.get("gcode_state") or "").upper()
        if gstate not in ("RUNNING", "PAUSE"):
            return
        pair = (int(ams_id), int(slot_id))
        present = bool(tray_info.get("present"))
        tag_id = str(tray_info.get("tray_uuid") or tray_info.get("tag_uid") or "").strip().upper()
        if tag_id and not tag_id.strip("0"):
            tag_id = ""
        remain = tray_info.get("remain")
        if present:
            sess.tray_empty_streak[pair] = 0
            if isinstance(remain, int) and 0 < remain <= 100:
                if pair not in sess.drift_start_remaining and sess.max_layer <= 1:
                    sess.drift_start_remaining[pair] = remain
                pending = sess.pending_run_dries.get(pair)
                if (
                    pending is not None
                    and not pending.get("retracted")
                    and tag_id
                    and pending.get("tag_uid") == tag_id
                    and remain < int(pending.get("last_pct", 0))
                ):
                    pending["retracted"] = True
                sess.tray_last_remain[pair] = (remain, tag_id)
            return

        # Tray became empty mid-print: require 2 consecutive empty reports on an active tray
        # with last seen remain <= 15% (MAX_RUN_DRY_PCT) to filter transient sensor glitches / full removals.
        act = self.state.get("active_slot")
        act_pair = (int(act["ams_id"]), int(act["slot_id"])) if isinstance(act, dict) and act.get("ams_id") is not None else None
        if pair != act_pair and pair not in sess.active_trays_seen:
            return
        streak = sess.tray_empty_streak.get(pair, 0) + 1
        sess.tray_empty_streak[pair] = streak
        if streak >= 2 and pair not in sess.pending_run_dries:
            last_rec = sess.tray_last_remain.get(pair)
            if last_rec is not None:
                last_pct, last_tag = last_rec
                if 1 <= last_pct <= 15:
                    sess.pending_run_dries[pair] = {
                        "last_pct": int(last_pct),
                        "tag_uid": last_tag,
                        "retracted": False,
                    }

    async def _update_ams_tray_drift_at_finalize(
        self,
        conn: Any,
        sess: ActivePrintSession,
        outcome: str,
        settings: dict[str, str],
        breakdown_for_drift: list[dict[str, Any]],
        now_iso: str,
    ) -> None:
        """Persist per-slot AMS % drift EMA updates and non-retracted run-dry reserves."""
        if str(settings.get("ams_tray_drift_enabled", "true")).strip().lower() != "true":
            return
        if sess.ams_type == "none":
            return
        from .services.ams_tray_drift import (
            commit_tray_run_dry,
            update_tray_drift_from_print,
        )

        raw_map = settings.get("ams_tray_drift_json") or "{}"
        try:
            drift_map = json.loads(raw_map)
            if not isinstance(drift_map, dict):
                drift_map = {}
        except Exception:
            drift_map = {}

        printer_id = sess.printer_id if sess.printer_id is not None else self.state.get("printer_id")
        serial = str(self.state.get("serial_number") or "").strip() if self.state.get("printer_id") == printer_id else ""
        if not serial and printer_id is not None:
            try:
                r_ser = await (await conn.execute("SELECT serial_number FROM printers WHERE id = ?", (int(printer_id),))).fetchone()
                if r_ser and r_ser["serial_number"]:
                    serial = str(r_ser["serial_number"]).strip()
            except Exception:
                serial = ""

        label_cache: dict[int, float] = {}

        async def _label_weight(sp_id: int | None) -> float:
            if not sp_id:
                return 1000.0
            sid_i = int(sp_id)
            if sid_i in label_cache:
                return label_cache[sid_i]
            try:
                r_lw = await (await conn.execute("SELECT label_weight FROM spools WHERE id = ?", (sid_i,))).fetchone()
                lw = float(r_lw["label_weight"]) if (r_lw and r_lw["label_weight"]) else 1000.0
            except Exception:
                lw = 1000.0
            label_cache[sid_i] = lw
            return lw

        changed = False
        # 1. Commit real mid-print run-dry events (retracted tangles and dryer-bypassed bays are ignored).
        for (u_id, s_id), info in (sess.pending_run_dries or {}).items():
            if info.get("retracted") or self.is_slot_bypassed(printer_id, u_id, s_id):
                continue
            lw = await _label_weight(sess.slot_snapshot.get((u_id, s_id)))
            drift_map, accepted = commit_tray_run_dry(
                drift_map,
                serial_number=serial,
                printer_id=printer_id,
                ams_id=u_id,
                slot_id=s_id,
                last_pct=int(info.get("last_pct") or 0),
                label_weight_g=lw,
                retracted_by_tangle=False,
                now_iso=now_iso,
            )
            if accepted:
                changed = True

        # 2. Learn % vs actual grams drift on sound completed prints (never from skips/swaps/late/measured/bypassed).
        if (
            outcome == "completed"
            and not sess.skipped_objects
            and not sess.late_finalize
            and not sess.mid_print_swaps
            and breakdown_for_drift
        ):
            trays = getattr(sess, "_detached_ams_trays", None)
            if trays is None and self.state.get("printer_id") == printer_id:
                trays = self.state.get("ams_trays") or {}
            trays = trays or {}
            actual_by_pair: dict[tuple[int, int], tuple[float, int | None]] = {}
            for entry in breakdown_for_drift:
                u_raw = entry.get("ams_id")
                s_raw = entry.get("slot_id")
                g_val = float(entry.get("grams") or 0.0)
                if u_raw is None or s_raw is None or g_val <= 0.0:
                    continue
                pair = (int(u_raw), int(s_raw))
                if pair[0] in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2):
                    continue
                prev_g, prev_sid = actual_by_pair.get(pair, (0.0, None))
                sp_id = entry.get("spool_id")
                actual_by_pair[pair] = (round(prev_g + g_val, 2), int(sp_id) if sp_id is not None else prev_sid)

            for pair, (actual_g, sp_id) in actual_by_pair.items():
                if self.is_slot_bypassed(printer_id, pair[0], pair[1]):
                    continue
                if sp_id is not None and sp_id in sess.finished_swap_spools:
                    continue
                if any(bay == pair and (sp_id is None or other != sp_id) for _, bay, other in sess.assign_log):
                    continue
                start_pct = sess.drift_start_remaining.get(pair)
                end_tray = trays.get(f"{pair[0]}:{pair[1]}") or {}
                end_pct = end_tray.get("remain")
                if start_pct is None or type(end_pct) is not int or end_tray.get("present") is False:
                    continue
                lw = await _label_weight(sp_id or sess.slot_snapshot.get(pair))
                drift_map, accepted = update_tray_drift_from_print(
                    drift_map,
                    serial_number=serial,
                    printer_id=printer_id,
                    ams_id=pair[0],
                    slot_id=pair[1],
                    start_pct=int(start_pct),
                    end_pct=int(end_pct),
                    actual_g=actual_g,
                    label_weight_g=lw,
                    now_iso=now_iso,
                )
                if accepted:
                    changed = True

        if changed:
            serialized = json.dumps(drift_map, separators=(",", ":"))
            await set_setting(conn, "ams_tray_drift_json", serialized)
            if isinstance(self._notif_prefs, dict):
                self._notif_prefs["ams_tray_drift_json"] = serialized

    async def _finalize_detached_session_body(self, sess: ActivePrintSession, outcome: str) -> None:

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        paused_sec = float(getattr(sess, "total_paused_sec", 0.0) or 0.0)
        mono_dur = max(1, int(time.monotonic() - sess.started_monotonic - paused_sec))
        dt_start = parse_iso(sess.started_at_iso)
        if dt_start is not None:
            wall_dur = int((now_dt - dt_start).total_seconds() - paused_sec)
            duration_sec = max(mono_dur, wall_dur) if wall_dur > 0 else mono_dur
        else:
            duration_sec = mono_dur
        if getattr(sess, "saw_pause", False) and float(getattr(sess, "runtime_seconds", 0.0) or 0.0) > 0.0:
            duration_sec = max(1, int(round(float(sess.runtime_seconds))))
        printer_id = sess.printer_id if sess.printer_id is not None else self.state.get("printer_id")
        data_dir = get_data_dir()

        drv_type = str(sess.driver_type or self.state.get("driver_type") or "bambu").lower()
        if drv_type == "bambu" and (sess.subtask_name or sess.gcode_file or sess.resume_file_json):
            # Wait unconditionally for any in-flight FTPS download + G-code analysis so finalization
            # never moves the .3mf out from under the worker thread or misses G-code purge/skip accounting.
            waited = 0.0
            while sess.ftps_in_flight and waited < 90.0:
                await asyncio.sleep(0.5)
                waited += 0.5
            if sess.parsed_3mf is None:
                try:
                    await self._fetch_and_parse_active_3mf(sess, during_finalize=True)
                except Exception as exc:
                    logger.warning("FTPS .3mf fetch during finalization failed for '%s': %s", sess.subtask_name, exc)

        if sess.late_finalize:
            # Wall-clock "now - start" also counts the hours the printer sat finished while we were offline,
            # which would inflate duration & energy cost. Cap it by the sliced estimate (+25 %) when known.
            est_sec = int(getattr(sess.parsed_3mf, "estimated_time_sec", 0) or 0) if sess.parsed_3mf else 0
            if est_sec > 0:
                duration_sec = min(duration_sec, int(est_sec * 1.25))

        # Preserve .3mf in dynamic archives dir so user can re-download it later
        saved_3mf_path: str | None = None
        if sess.path_3mf and sess.path_3mf.is_file() and sess.print_db_id:
            try:
                ensure_dirs()
                arch_dir = data_dir / "archives"
                arch_dir.mkdir(parents=True, exist_ok=True)
                arch_dest = arch_dir / f"print_{sess.print_db_id}.gcode.3mf"
                if sess.path_3mf != arch_dest:
                    shutil.move(str(sess.path_3mf), str(arch_dest))
                saved_3mf_path = str(arch_dest)
                sess.path_3mf = None
            except Exception as exc:
                logger.debug("Could not archive temp 3MF for print #%s: %s", sess.print_db_id, exc)

        # Capture finish camera snapshot if enabled (works across Bambu TLS/RTSPS & Moonraker/PrusaLink/OctoPrint HTTP!)
        finish_photo: str | None = None
        prefs = await self._get_prefs()
        is_pl = self._is_pl()
        finish_photo = None

        total_g = 0.0
        total_cost = 0.0
        final_title = sess.subtask_name or ("Wydruk" if is_pl else "Print job")
        low_spool_warnings: list[str] = []
        grams_unknown = False
        unassigned_labels: list[str] = []
        unassigned_g = 0.0
        unassigned_fixable_in_history = True
        claimed_row = False

        conn = await get_db()
        try:
            settings = await get_all_settings(conn)
            self._notif_prefs = settings
            is_pl = self._is_pl()
            default_cost_kg = _safe_float_pref(settings, "default_cost_per_kg", 60.0)
            energy_rate = get_effective_energy_rate(settings)
            avg_watts = float(sess.avg_watts or self.state.get("avg_watts") or _safe_float_pref(settings, "printer_avg_watts", 95.0))
            low_thresh_g = max(0.0, _safe_float_pref(settings, "low_spool_threshold_g", 100.0))
            auto_arch_g = max(0.0, _safe_float_pref(settings, "auto_archive_empty_g", 0.0))

            cur_pr_row = await conn.execute(
                "SELECT duration_seconds, started_at FROM prints WHERE id = ?",
                (sess.print_db_id,),
            )
            existing_pr_row = await cur_pr_row.fetchone()
            if existing_pr_row and existing_pr_row["started_at"] and dt_start is None:
                dt_db_start = parse_iso(existing_pr_row["started_at"])
                if dt_db_start is not None and not (getattr(sess, "saw_pause", False) and float(getattr(sess, "runtime_seconds", 0.0) or 0.0) > 0.0):
                    duration_sec = max(duration_sec, int((now_dt - dt_db_start).total_seconds() - paused_sec))
            prev_dur = int(existing_pr_row["duration_seconds"] or 0) if existing_pr_row else 0
            if getattr(sess, "saw_pause", False) and float(getattr(sess, "runtime_seconds", 0.0) or 0.0) > 0.0:
                eff_dur = duration_sec
            else:
                eff_dur = max(prev_dur, duration_sec)
            e_kwh = round((eff_dur / 3600.0) * (avg_watts / 1000.0), 3)
            energy_rate = get_average_energy_rate(settings, eff_dur)
            e_pln = round(e_kwh * energy_rate, 2)

            per_print_overhead_g = max(0.0, _safe_float_pref(settings, "per_print_overhead_g", 1.5))
            waste_mult_pct = max(0.0, _safe_float_pref(settings, "waste_multiplier_pct", 2.0))
            use_dynamic_overhead = (settings.get("dynamic_gcode_overhead") or "true").lower() == "true"
            m983_extra_g = max(0.0, min(5.0, _safe_float_pref(settings, "m983_flow_cal_overhead_g", 0.95)))
            use_density_corr = (settings.get("use_density_correction") or "true").lower() == "true"
            from .services.nozzles import job_nozzle
            nozzle_mm = job_nozzle(sess, sess.parsed_3mf)
            profile_mm = nozzle_mm if (settings.get("per_nozzle_calibration") or "true").lower() == "true" else None
            use_per_mat_cal = (settings.get("per_material_calibration") or "true").lower() == "true"
            ams_change_waste_g = max(0.0, min(3.0, _safe_float_pref(settings, "ams_change_waste_g", 0.10)))
            mat_waste_factors: dict[str, Any] = {}
            raw_mwf = settings.get("material_waste_factors_json") or ""
            if raw_mwf:
                try:
                    parsed_mwf = json.loads(raw_mwf)
                    if isinstance(parsed_mwf, dict):
                        mat_waste_factors = parsed_mwf
                except Exception:
                    mat_waste_factors = {}

            sess.ignore_tags = str(settings.get("ignore_ams_rfid", "false")).lower() == "true"
            breakdown_for_drift: list[dict[str, Any]] = []
            measured = []
            if (outcome == "completed" and not sess.late_finalize and sess.start_remaining
                    and not sess.parsed_3mf and not sess.cloud_plan and not sess.mid_print_swaps
                    and not (sess.studio_plan or {}).get("confirmed")
                    and not sess.max_filament_g and not sess.max_filament_mm
                    and not self.state.get("filament_used_g") and not self.state.get("filament_used_mm")):
                from .services.slot_forecast import measured_entries
                trays = getattr(sess, "_detached_ams_trays", None)
                if trays is None and self.state.get("printer_id") == printer_id:
                    trays = self.state.get("ams_trays")
                measured = await measured_entries(conn, sess, trays or {}, default_cost_kg, sess.started_at_iso)
            if measured or (sess.parsed_3mf and sess.parsed_3mf.slots):
                # Empty tool list for AMS measurements. Use the same atomic per-reel booking below.
                parsed = sess.parsed_3mf or Parsed3MF()
                ga = sess.gcode
                stop_layer: int | None = None if outcome == "completed" else int(sess.max_layer or 0)
                started_extruding = (
                    (outcome == "completed")
                    or (sess.max_layer >= 1)
                    or (float(sess.max_filament_mm or 0.0) > 0.0)
                    or (float(sess.max_filament_g or 0.0) > 0.0)
                )
                before_stop_layer: dict[int, float] = {}
                if not started_extruding:
                    slot_grams = {s.slot_id: 0.0 for s in parsed.slots}
                elif ga is not None:
                    # One rule for everything: slicer weight x share of that filament's G-code actually run
                    # (up to the stop layer for a failed/cancelled print, minus objects skipped on the printer).
                    tool_weights = {s.slot_id: float(s.used_g or 0.0) for s in parsed.slots}
                    slot_grams = slot_grams_from_analysis(ga, tool_weights, stop_layer, sess.skipped_objects)
                    if stop_layer and stop_layer > 0:
                        # Telemetry identifies the layer, not a position within its toolpath.
                        before_stop_layer = slot_grams_from_analysis(
                            ga, tool_weights, stop_layer - 1, sess.skipped_objects
                        )
                elif outcome == "completed":
                    slot_grams = {s.slot_id: s.used_g for s in parsed.slots}
                else:
                    src_for_partial = Path(saved_3mf_path) if saved_3mf_path else (sess.path_3mf or Path(""))
                    slot_grams = await asyncio.get_running_loop().run_in_executor(
                        None,
                        compute_partial_slot_grams,
                        src_for_partial,
                        parsed,
                        sess.max_layer,
                        float(sess.max_progress),
                    )

                # Dynamic startup overhead from G-code (strictly mutually exclusive with static per_print_overhead_g: ZERO double-counting!)
                from .services.plate_accounting import PlateAccounting
                factors = PlateAccounting(parsed, ga, session=sess, stop_layer=stop_layer)
                eff_overhead_g = per_print_overhead_g
                overhead_meta: dict[str, Any] = {"source": "static_fallback", "overhead_g": round(per_print_overhead_g, 2)}
                if ga is not None and use_dynamic_overhead:
                    saw_fc_arg: bool | None = bool(sess.saw_flow_cali) if sess.saw_prepare_stages else None
                    eff_overhead_g, overhead_meta = ga.compute_dynamic_startup_overhead_g(
                        fallback_overhead_g=per_print_overhead_g,
                        m983_extra_g=m983_extra_g,
                        density_g_cm3=factors.startup_density(),
                        saw_flow_cali=saw_fc_arg,
                    )

                overhead_added = False

                breakdown: list[dict[str, Any]] = []
                primary_type = None
                primary_col = None
                ams_type_cur = str(sess.ams_type or self.state.get("ams_type") or "ams_lite").lower()
                default_pairs = {(max(0, s.slot_id - 1) // 4, max(0, s.slot_id - 1) % 4) for s in parsed.slots}
                claimed_seen_trays: set[tuple[int, int]] = default_pairs & set(sess.active_trays_seen)
                ams_trays_live = getattr(sess, "_detached_ams_trays", None)
                if ams_trays_live is None:
                    ams_trays_live = self.state.get("ams_trays") or {}
                # Resolve slot->tray plan when printer reported explicit ams_mapping OR multi-colour with 2+ trays seen.
                multi_plan: dict[int, tuple[int, int]] = {}
                if ams_type_cur != "none" and (
                    bool(sess.ams_mapping)
                    or (len(parsed.slots) >= 2 and len(set(sess.active_trays_seen)) >= 2)
                ):
                    multi_plan = plan_slots_to_trays(
                        parsed.slots, sess.active_trays_seen, sess.ams_mapping, ams_trays_live,
                        getattr(sess.gcode, "filament_ids", None),
                    )

                db_mounted_id: int | None = None
                if printer_id:
                    cur_ms_3mf = await conn.execute("SELECT mounted_spool_id FROM printers WHERE id = ?", (printer_id,))
                    r_ms_3mf = await cur_ms_3mf.fetchone()
                    if r_ms_3mf and r_ms_3mf["mounted_spool_id"] is not None:
                        db_mounted_id = int(r_ms_3mf["mounted_spool_id"])

                for s_idx, s_est in enumerate(parsed.slots):
                    raw_sg = round(float(slot_grams.get(s_est.slot_id, 0.0) or 0.0), 2)
                    if primary_type is None and s_est.filament_type:
                        primary_type = s_est.filament_type
                    if primary_col is None and s_est.color_hex:
                        primary_col = s_est.color_hex

                    idx0 = max(0, s_est.slot_id - 1)
                    default_pair = (idx0 // 4, idx0 % 4)

                    if s_est.slot_id in multi_plan:
                        hw_ams, hw_slot = multi_plan[s_est.slot_id]
                    elif ams_type_cur == "none":
                        if sess.active_trays_seen:
                            hw_ams, hw_slot = (
                                sess.active_trays_seen[s_idx]
                                if s_idx < len(sess.active_trays_seen)
                                else sess.active_trays_seen[-1]
                            )
                        else:
                            hw_ams, hw_slot = EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID
                    elif len(parsed.slots) == 1 and sess.active_trays_seen:
                        hw_ams, hw_slot = sess.active_trays_seen[-1]
                    elif len(parsed.slots) >= 2 and sess.active_trays_seen:
                        if default_pair in sess.active_trays_seen:
                            hw_ams, hw_slot = default_pair
                            claimed_seen_trays.add(default_pair)
                        elif len(sess.active_trays_seen) == 1 and (
                            sess.active_trays_seen[0] not in default_pairs
                            or default_pair not in sess.slot_snapshot
                        ):
                            hw_ams, hw_slot = sess.active_trays_seen[0]
                        else:
                            unclaimed_seen = [tp for tp in sess.active_trays_seen if tp not in claimed_seen_trays]
                            if unclaimed_seen:
                                wanted_mat = (s_est.filament_type or "").strip().upper().strip().partition(" ")[0] if s_est.filament_type else ""
                                best_tp = unclaimed_seen[0]
                                best_score = (2, 999.0)
                                for tp in unclaimed_seen:
                                    t_live = ams_trays_live.get(f"{tp[0]}:{tp[1]}") or {}
                                    t_mat = str(t_live.get("tray_type") or "").strip().upper()
                                    mat_penalty = 0 if (not wanted_mat or not t_mat or wanted_mat == t_mat or wanted_mat.startswith(t_mat)) else 1
                                    cdist = color_distance(s_est.color_hex, t_live.get("hex") or t_live.get("rgba") or "") if s_est.color_hex else 50.0
                                    if (mat_penalty, cdist) < best_score:
                                        best_score = (mat_penalty, cdist)
                                        best_tp = tp
                                hw_ams, hw_slot = best_tp
                                claimed_seen_trays.add(best_tp)
                            else:
                                hw_ams, hw_slot = default_pair
                    else:
                        hw_ams, hw_slot = default_pair

                    spool = None
                    # 1. Prefer slot_snapshot captured at print start (handles mid/post-print spool swap)
                    snap_sp_id = sess.slot_snapshot.get((hw_ams, hw_slot))
                    if snap_sp_id is not None:
                        snap_sid_i = int(snap_sp_id)
                        if snap_sid_i in sess.finished_swap_spools:
                            cur_snap = await conn.execute("SELECT * FROM spools WHERE id = ?", (snap_sid_i,))
                        else:
                            cur_snap = await conn.execute(
                                "SELECT * FROM spools WHERE id = ? AND archived = 0",
                                (snap_sid_i,),
                            )
                        spool = await cur_snap.fetchone()

                    # 2. Check live slot_assignments for (printer_id, hw_ams, hw_slot)
                    if spool is None and printer_id is not None:
                        cur_sa = await conn.execute(
                            """
                            SELECT s.*
                            FROM slot_assignments sa
                            JOIN spools s ON s.id = sa.spool_id
                            WHERE sa.printer_id = ? AND sa.ams_id = ? AND sa.slot_id = ? AND s.archived = 0
                            """,
                            (printer_id, hw_ams, hw_slot),
                        )
                        spool = await cur_sa.fetchone()

                    # 3. Fallback to mounted_spool_id / external tray when printing without AMS or on external tray
                    if spool is None and (
                        ams_type_cur == "none" or hw_ams in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2)
                    ):
                        same_pr_state = self.state.get("printer_id") == printer_id
                        ext_cand_id = (
                            sess.slot_snapshot.get((EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID))
                            or sess.mounted_spool_id
                            or (self.state.get("mounted_spool_id") if same_pr_state else None)
                            or db_mounted_id
                        )
                        if ext_cand_id is not None:
                            cur_ext_sp = await conn.execute(
                                "SELECT * FROM spools WHERE id = ? AND archived = 0",
                                (int(ext_cand_id),),
                            )
                            spool = await cur_ext_sp.fetchone()
                        if spool is None and printer_id is not None and (hw_ams, hw_slot) != (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID):
                            cur_ext_sa = await conn.execute(
                                """
                                SELECT s.*
                                FROM slot_assignments sa
                                JOIN spools s ON s.id = sa.spool_id
                                WHERE sa.printer_id = ? AND sa.ams_id = ? AND sa.slot_id = ? AND s.archived = 0
                                """,
                                (printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID),
                            )
                            spool = await cur_ext_sa.fetchone()

                    # An unassigned tray cannot borrow a similar reel from another tray.
                    if spool is None:
                        spool = await resolve_spool_for_slot(
                            conn, printer_id, hw_ams, hw_slot, s_est.filament_type, s_est.color_hex
                        )

                    if spool is not None and not sess.accepts_spool((hw_ams, hw_slot), spool, s_est.filament_type, allow_swapped=True):
                        spool = None

                    # Precision Filament Accounting v2: real slicer density (never blind 1.24) + per-material waste % + dynamic G-code overhead + non-duplicating AMS swap waste
                    sp_keys = set(spool.keys()) if spool is not None else set()
                    sp_mat = str(spool["material"] or s_est.filament_type or "PLA") if spool is not None else str(s_est.filament_type or "PLA")
                    sp_sub = str(spool["subtype"] or "") if (spool is not None and "subtype" in sp_keys) else ""
                    sp_dens = float(spool["density_g_cm3"]) if (spool is not None and "density_g_cm3" in sp_keys and spool["density_g_cm3"] is not None) else None
                    slicer_dens, slicer_dens_src = factors.density(s_est.slot_id)
                    if use_density_corr and spool is not None:
                        dens_ratio, dens_meta = compute_density_ratio_with_meta(
                            sp_dens,
                            sp_mat,
                            sp_sub,
                            slicer_density=slicer_dens,
                            slicer_material=s_est.filament_type or sp_mat,
                            slicer_density_source=slicer_dens_src,
                        )
                    else:
                        dens_ratio = 1.0
                        dens_meta = {
                            "spool_density_g_cm3": round(sp_dens, 3) if sp_dens is not None else round(default_density_for_material(sp_mat, sp_sub), 3),
                            "slicer_density_g_cm3": round(slicer_dens, 3) if slicer_dens is not None else None,
                            "density_factor": 1.0,
                            "density_source": "disabled" if not use_density_corr else "no_spool",
                            "applied": False,
                        }
                    eff_waste_pct, waste_src = resolve_effective_waste_pct(
                        waste_mult_pct, mat_waste_factors, sp_mat, sp_sub, use_per_material=use_per_mat_cal, nozzle_mm=profile_mm
                    )
                    slot_swaps = factors.changes.get(factors.tool(s_est.slot_id), 0)
                    slicer_includes_flush = factors.includes_flush(s_est.slot_id)
                    eff_ams_swap_g = 0.0 if slicer_includes_flush else ams_change_waste_g
                    ams_skip_reason = "slicer_already_includes_flush" if (slicer_includes_flush and slot_swaps > 0 and ams_change_waste_g > 0.0) else ""

                    if started_extruding and raw_sg > 0.0:
                        add_ov = s_est.slot_id == factors.start_sid and eff_overhead_g > 0.0 and not overhead_added
                        overhead_added |= add_ov
                        g, acct_breakdown = build_filament_accounting_breakdown(
                            raw_sg,
                            waste_multiplier_pct=eff_waste_pct,
                            waste_source=waste_src,
                            startup_overhead_g=eff_overhead_g,
                            add_overhead=add_ov,
                            overhead_source=str(overhead_meta.get("source", "static_fallback")),
                            flow_cali_active=bool(overhead_meta.get("flow_cali_active", False)),
                            density_ratio=dens_ratio,
                            density_meta=dens_meta,
                            ams_changes_count=slot_swaps,
                            ams_change_waste_g=eff_ams_swap_g,
                            ams_waste_skipped_reason=ams_skip_reason,
                        )
                    else:
                        g, acct_breakdown = build_filament_accounting_breakdown(
                            raw_sg,
                            waste_multiplier_pct=0.0,
                            waste_source=waste_src,
                            startup_overhead_g=0.0,
                            add_overhead=False,
                            overhead_source="none",
                            flow_cali_active=False,
                            density_ratio=1.0,
                            density_meta=dens_meta,
                            ams_changes_count=0,
                            ams_change_waste_g=0.0,
                            ams_waste_skipped_reason=ams_skip_reason,
                        )
                    before = before_stop_layer.get(s_est.slot_id)
                    if before is not None and 0 <= before < raw_sg:
                        acct_breakdown["stopped_layer"] = stop_layer
                        acct_breakdown["base_before_stop_layer_g"] = before
                    logger.debug(
                        "[Accounting/3MF] slot=%s:%s spool=#%s base=%.2fg dens=%.4f(%s) ov=%.2fg(%s) ams=%.2fg waste=%.2fg(%.2f%% %s) -> total=%.2fg",
                        hw_ams,
                        hw_slot,
                        spool["id"] if spool else None,
                        acct_breakdown["base_slicer_g"],
                        acct_breakdown["density_factor"],
                        acct_breakdown["density_source"],
                        acct_breakdown["startup_overhead_g"],
                        acct_breakdown["overhead_source"],
                        acct_breakdown["ams_waste_g"],
                        acct_breakdown["waste_factor_g"],
                        acct_breakdown["waste_pct"],
                        acct_breakdown["waste_source"],
                        acct_breakdown["total_deducted_g"],
                    )
                    slot_grams[s_est.slot_id] = g

                    cost_kg = (
                        float(spool["cost_per_kg"])
                        if (spool is not None and spool["cost_per_kg"] is not None)
                        else default_cost_kg
                    )
                    c_pln = round((g / 1000.0) * cost_kg, 2)
                    total_g = round(total_g + g, 2)
                    total_cost = round(total_cost + c_pln, 2)

                    breakdown.append(
                        {
                            "_filament": int(s_est.slot_id),
                            "ams_id": hw_ams,
                            "slot_id": hw_slot,
                            "slot_label": format_slot_label(hw_ams, hw_slot, sess.ams_type or self.state.get("ams_type", "ams_lite")),
                            "grams": g,
                            "filament_type": s_est.filament_type or (spool["material"] if spool else ""),
                            "color": s_est.color_hex or (hex6(spool["rgba"]) if spool else "#CCCCCC"),
                            "spool_id": spool["id"] if spool else None,
                            "spool_name": format_spool_display_name(spool)
                            if spool
                            else ("Nieprzypisana szpula" if is_pl else "Unassigned spool"),
                            "filament_label": format_spool_filament_label(spool) if spool else "",
                            "cost_pln": c_pln,
                            "nozzle_mm": nozzle_mm,
                            "accounting": acct_breakdown,
                        }
                    )

                # Cancelled early after extrusion started (e.g. prime line / layer 1): charge startup overhead ONCE
                if started_extruding and not overhead_added and eff_overhead_g > 0.0 and breakdown:
                    b0 = next((b for b in breakdown if b.get("_filament") == factors.start_sid), breakdown[0])
                    b0["grams"] = round(eff_overhead_g, 2)
                    b0_cost_kg = default_cost_kg
                    if b0.get("spool_id"):
                        cur_b0 = await conn.execute("SELECT cost_per_kg FROM spools WHERE id = ?", (int(b0["spool_id"]),))
                        r_b0 = await cur_b0.fetchone()
                        if r_b0 and r_b0["cost_per_kg"] is not None:
                            b0_cost_kg = float(r_b0["cost_per_kg"])
                    b0["cost_pln"] = round((b0["grams"] / 1000.0) * b0_cost_kg, 2)
                    if isinstance(b0.get("accounting"), dict):
                        b0["accounting"].update(overhead_g=b0["grams"], startup_overhead_g=b0["grams"],
                                                total_deducted_g=b0["grams"], overhead_source=overhead_meta.get("source", "static_fallback"))

                # Mid-print spool reassignments and AMS backup switches: share the filament between the spools.
                try:
                    breakdown = await self._split_breakdown_by_layers(
                        conn, breakdown, sess, parsed, stop_layer, printer_id, default_cost_kg, is_pl
                    )
                except Exception as exc:  # never lose the whole finalize over a split
                    logger.warning("Spool split skipped: %s", exc)
                if measured:
                    breakdown = measured
                    primary_type, primary_col = measured[0]["filament_type"], measured[0]["color"]
                else:
                    breakdown_for_drift = list(breakdown)
                for b_ent in breakdown:
                    b_ent.pop("_filament", None)
                total_g = round(sum(float(b.get("grams") or 0.0) for b in breakdown), 2)
                total_cost = round(sum(float(b.get("cost_pln") or 0.0) for b in breakdown), 2)
                purge_g_val = 0.0
                if ga is not None:
                    single_t0 = len(parsed.slots) == 1 and ga.tools() == [0]
                    for s_w in parsed.slots:
                        t_w = 0 if single_t0 else (int(s_w.slot_id) - 1)
                        tot_w = ga.tool_total_mm(t_w)
                        if tot_w > 0:
                            purge_g_val += float(s_w.used_g or 0.0) * min(1.0, ga.waste_mm(t_w, stop_layer) / tot_w)
                purge_g_val = round(min(purge_g_val, total_g), 2)

                final_title = _preferred_print_title(sess.subtask_name, parsed.title, "Wydruk" if is_pl else "Print job")
                planned_3mf_g = round(sum(float(s.used_g or 0.0) for s in parsed.slots), 2)
                used_entries = [b for b in breakdown if float(b.get("grams") or 0.0) > 0.0]
                unassigned_entries = [b for b in used_entries if not b.get("spool_id")]
                unassigned_labels = [str(b.get("slot_label") or "") for b in unassigned_entries]
                unassigned_g = round(sum(float(b.get("grams") or 0.0) for b in unassigned_entries), 1)
                # If NO used slot maps to a spool (or a failed print has 0 g), nothing was deducted: keep
                # grams_deducted = 0 so History still offers manual deduct buttons instead of locking the record.
                deducted_flag = (
                    0
                    if ((used_entries and len(unassigned_entries) == len(used_entries)) or (outcome == "failed" and not used_entries))
                    else 1
                )
                unassigned_fixable_in_history = deducted_flag == 0
                overwrite_purge = 1 if (ga is not None or outcome != "completed") else 0
                cur_claim = await conn.execute(
                    """
                    UPDATE prints
                    SET title = ?,
                        status = ?,
                        filament_grams = ?,
                        planned_grams = ?,
                        filament_type = ?,
                        filament_color = ?,
                        cost_pln = ?,
                        duration_seconds = ?,
                        energy_kwh = ?,
                        energy_cost_pln = ?,
                        thumbnail_file = COALESCE(?, thumbnail_file),
                        photo_file = COALESCE(?, photo_file),
                        archive_3mf_path = COALESCE(?, archive_3mf_path),
                        grams_deducted = ?,
                        slot_breakdown_json = ?,
                        completed_at = ?,
                        purge_grams = CASE WHEN ? = 1 OR ? > 0 THEN ? ELSE COALESCE(purge_grams, 0) END
                    WHERE id = ? AND grams_deducted = 0
                    """,
                    (
                        final_title,
                        outcome,
                        total_g,
                        planned_3mf_g,
                        primary_type,
                        primary_col,
                        total_cost,
                        eff_dur,
                        e_kwh,
                        e_pln,
                        sess.thumbnail_file,
                        finish_photo,
                        saved_3mf_path,
                        deducted_flag,
                        json.dumps(breakdown, ensure_ascii=False),
                        now_iso,
                        overwrite_purge,
                        purge_g_val,
                        purge_g_val,
                        sess.print_db_id,
                    ),
                )

                claimed_row = cur_claim.rowcount > 0
                if cur_claim.rowcount > 0:
                    for entry in breakdown:
                        sp_id = entry.get("spool_id")
                        g_used = float(entry.get("grams") or 0.0)
                        if sp_id and g_used > 0:
                            if int(sp_id) not in sess.finished_swap_spools:
                                await conn.execute(
                                    """
                                    UPDATE spools
                                    SET weight_used = ROUND(COALESCE(weight_used, 0.0) + ?, 2),
                                        grams_used_since_last_weigh = ROUND(COALESCE(grams_used_since_last_weigh, 0.0) + ?, 2),
                                        last_used_at = ?,
                                        updated_at = datetime('now')
                                    WHERE id = ?
                                    """,
                                    (g_used, g_used, now_iso, sp_id),
                                )
                                await conn.execute(
                                    """
                                    INSERT INTO spool_usage_logs (
                                        spool_id, print_id, printer_id, print_title,
                                        grams_used, cost_pln, status, source, created_at
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'lan', ?)
                                    """,
                                    (sp_id, sess.print_db_id, printer_id, final_title, g_used, entry["cost_pln"], outcome, now_iso),
                                )
                            if low_thresh_g > 0 or auto_arch_g > 0:
                                cur_sp = await conn.execute(
                                    "SELECT brand, material, color_name, label_weight, weight_used FROM spools WHERE id = ?",
                                    (sp_id,),
                                )
                                sp_after = await cur_sp.fetchone()
                                if sp_after:
                                    rem_after = max(0.0, float(sp_after["label_weight"] or 1000.0) - float(sp_after["weight_used"] or 0.0))
                                    if auto_arch_g > 0 and rem_after <= auto_arch_g:
                                        await conn.execute(
                                            "UPDATE spools SET archived = 1, drying_started_at = NULL, drying_until = NULL, drying_target_temp = NULL, updated_at = datetime('now') WHERE id = ?",
                                            (sp_id,),
                                        )
                                    elif low_thresh_g > 0 and rem_after <= low_thresh_g:
                                        low_spool_warnings.append(
                                            f"#{sp_id} {sp_after['brand']} {sp_after['material']} {sp_after['color_name']} ({rem_after:.0f} g)"
                                        )
                logger.info("Finalized LAN/FTPS print '%s' (%s): %.2fg, %.2f", final_title, outcome, total_g, total_cost)
            else:
                # Single-spool / Non-AMS / Moonraker / PrusaLink / OctoPrint exact mm->g deduction on finish OR cancel!
                same_idle_state = self._active_session is None and self.state.get("printer_id") == printer_id
                used_mm = max(
                    sess.max_filament_mm,
                    float(self.state.get("filament_used_mm") or 0.0) if same_idle_state else 0.0,
                )
                fallback_g = max(
                    sess.max_filament_g,
                    float(self.state.get("filament_used_g") or 0.0) if same_idle_state else 0.0,
                )

                spool = None
                resolved_ams = EXTERNAL_AMS_ID
                resolved_slot = EXTERNAL_SLOT_ID
                if sess.active_trays_seen:
                    # An unsliced total cannot be charged in full to the last
                    # tray of a multicolour print, nor to a later replacement.
                    resolved_ams, resolved_slot = sess.active_trays_seen[-1]
                    feeds = set(sess.active_trays_seen)
                    ids = {sess.slot_snapshot.get(pair) for pair in feeds}
                    ids.update(sid for _, pair, sid in sess.assign_log if pair in feeds)
                    if len(ids) == 1 and None not in ids:
                        sid = ids.pop()
                        spool = await (await conn.execute(
                            "SELECT * FROM spools WHERE id=? AND (archived=0 OR ?)",
                            (sid, sid in sess.finished_swap_spools))).fetchone()
                    elif len(feeds) == 1 and ids == {None}:
                        # Old sessions lack a saved feed. Accept only the observed
                        # tray and an assignment already present at job start.
                        spool = await resolve_spool_for_slot(
                            conn, printer_id, resolved_ams, resolved_slot, finished=dt_start or now_dt)
                elif sess.mounted_spool_id or sess.slot_snapshot.get((EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)):
                    sid = sess.mounted_spool_id or sess.slot_snapshot[(EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)]
                    spool = await (await conn.execute(
                        "SELECT * FROM spools WHERE id=? AND (archived=0 OR ?)",
                        (sid, sid in sess.finished_swap_spools))).fetchone()
                pair_single = (resolved_ams, resolved_slot)
                if spool is not None and not sess.accepts_spool(pair_single, spool):
                    spool = None
                mat_type = str(spool["material"] or "PLA") if spool else sess.feed_materials.get(pair_single, "")
                sp_sub_s = str(spool["subtype"] or "") if (spool is not None and "subtype" in spool.keys()) else ""
                col_hex = hex6(spool["rgba"]) if spool else "#00AE42"
                diam_mm = float(spool["diameter_mm"] or 1.75) if (spool is not None and "diameter_mm" in spool.keys() and spool["diameter_mm"]) else 1.75
                sp_dens_s = float(spool["density_g_cm3"]) if (spool is not None and "density_g_cm3" in spool.keys() and spool["density_g_cm3"] is not None) else None
                if used_mm > 0.0:
                    eff_dens_s = sp_dens_s if (sp_dens_s is not None and 0.6 <= sp_dens_s <= 3.0) else default_density_for_material(mat_type, sp_sub_s)
                    raw_single_g = round((used_mm * math.pi * ((diam_mm / 2.0) ** 2) / 1000.0) * eff_dens_s, 2)
                else:
                    raw_single_g = round(fallback_g, 2)
                    if (outcome=="completed" and not raw_single_g and spool and sess.studio_plan
                            and sess.studio_plan.get("confirmed") and studio_plan.matches(
                                sess.studio_plan,sess,pair_single,spool["id"],mat_type)):
                        raw_single_g = sess.studio_plan["grams"]
                eff_waste_single, waste_src_single = resolve_effective_waste_pct(
                    waste_mult_pct, mat_waste_factors, mat_type, sp_sub_s, use_per_material=use_per_mat_cal, nozzle_mm=profile_mm
                )
                # Static fallback when no G-code is available: NEVER sum per_print_overhead_g + m983_extra_g!
                single_over_g = round(per_print_overhead_g, 2)
                if raw_single_g > 0.0 and (eff_waste_single > 0.0 or single_over_g > 0.0 or (sess.live_ams_swaps > 0 and ams_change_waste_g > 0.0)):
                    g_used, single_acct = build_filament_accounting_breakdown(
                        raw_single_g,
                        waste_multiplier_pct=eff_waste_single,
                        waste_source=waste_src_single,
                        startup_overhead_g=single_over_g,
                        add_overhead=True,
                        overhead_source="static_fallback",
                        flow_cali_active=bool(sess.saw_flow_cali),
                        density_ratio=1.0,
                        density_meta={
                            "spool_density_g_cm3": round(sp_dens_s, 3) if sp_dens_s is not None else round(default_density_for_material(mat_type, sp_sub_s), 3),
                            "slicer_density_g_cm3": None,
                            "density_factor": 1.0,
                            "density_source": "skipped_no_slicer_meta",
                            "applied": False,
                        },
                        ams_changes_count=int(sess.live_ams_swaps or 0),
                        ams_change_waste_g=ams_change_waste_g,
                    )
                else:
                    g_used, single_acct = build_filament_accounting_breakdown(
                        raw_single_g,
                        waste_multiplier_pct=0.0,
                        waste_source=waste_src_single,
                        startup_overhead_g=0.0,
                        add_overhead=False,
                        overhead_source="none",
                        density_ratio=1.0,
                        density_meta={"density_source": "skipped_no_slicer_meta", "density_factor": 1.0, "applied": False},
                    )
                if (
                    g_used <= 0.0
                    and outcome != "completed"
                    and ((sess.max_layer >= 1) or (float(sess.max_filament_mm or 0.0) > 0.0) or (sess.max_used_so_far_g > 0.0))
                ):
                    # Cancelled/aborted print without FTPS .3mf or hardware mm telemetry: deduct tracked used_so_far (or overhead on early cancel)
                    tracked_g = max(0.0, float(sess.max_used_so_far_g or 0.0))
                    if tracked_g > 0.0:
                        g_used = round(tracked_g, 2)
                    elif per_print_overhead_g > 0.0:
                        g_used = round(per_print_overhead_g, 2)
                    single_acct["total_deducted_g"] = g_used

                if g_used > 0.0:
                    total_g = g_used
                    slot_lbl_single = (
                        format_slot_label(resolved_ams, resolved_slot, sess.ams_type or self.state.get("ams_type", "ams_lite"))
                        if resolved_ams != EXTERNAL_AMS_ID
                        else ("Zamontowana szpula" if is_pl else "Mounted Spool")
                    )

                    deduct_entries: list[tuple[Any, float, float]] = []
                    by_sid_acct: dict[int, dict[str, Any]] = {}
                    valid_swaps = [
                        sw for sw in (sess.mid_print_swaps or [])
                        if sw.get("old_spool_id") and sw.get("new_spool_id")
                    ]
                    if spool is not None and valid_swaps:
                        max_sw_pct = max(max(0.0, min(99.0, float(sw.get("progress_pct") or 0.0))) for sw in valid_swaps)
                        denom_pct = 100.0 if outcome == "completed" else max(max_sw_pct, float(sess.max_progress or 0.0), 1.0)
                        segs: list[tuple[float, int]] = []
                        first_old = int(valid_swaps[0]["old_spool_id"])
                        segs.append((0.0, first_old))
                        prev_p = 0.0
                        for sw in valid_swaps:
                            p_sw = max(prev_p, min(denom_pct, max(0.0, min(99.0, float(sw.get("progress_pct") or 0.0)))))
                            segs.append((p_sw, int(sw["new_spool_id"])))
                            prev_p = p_sw
                        weights_sw: list[float] = []
                        for idx_sw in range(len(segs)):
                            b_lo = segs[idx_sw][0]
                            b_hi = segs[idx_sw + 1][0] if idx_sw + 1 < len(segs) else denom_pct
                            weights_sw.append(max(0.0, b_hi - b_lo))
                        wsum_sw = sum(weights_sw)
                        if wsum_sw > 0:
                            by_sid_weight: dict[int, float] = {}
                            for (_, sid), weight in zip(segs, weights_sw):
                                if weight > 0:
                                    by_sid_weight[sid] = by_sid_weight.get(sid, 0.0) + weight
                            allocation = allocate_reels(g_used, single_acct, list(by_sid_weight.values()))
                            by_sid_g = {sid: part[0] for sid, part in zip(by_sid_weight, allocation) if part[0] > 0}
                            by_sid_acct = {sid: part[1] for sid, part in zip(by_sid_weight, allocation)}
                            if by_sid_g:
                                sid_keys = list(by_sid_g.keys())
                                ph = ",".join("?" for _ in sid_keys)
                                cur_sw_rows = await conn.execute(f"SELECT * FROM spools WHERE id IN ({ph})", sid_keys)
                                sw_row_map = {int(r["id"]): r for r in await cur_sw_rows.fetchall()}
                                for seg_sid, seg_g in by_sid_g.items():
                                    row_sw = sw_row_map.get(seg_sid)
                                    if row_sw is not None and seg_g > 0:
                                        ck_sw = float(row_sw["cost_per_kg"]) if row_sw["cost_per_kg"] is not None else default_cost_kg
                                        deduct_entries.append((row_sw, seg_g, round((seg_g / 1000.0) * ck_sw, 2)))
                    if spool is not None and not deduct_entries:
                        ck_s = float(spool["cost_per_kg"]) if spool["cost_per_kg"] is not None else default_cost_kg
                        deduct_entries.append((spool, g_used, round((g_used / 1000.0) * ck_s, 2)))

                    if deduct_entries:
                        total_cost = round(sum(c for _, _, c in deduct_entries), 2)
                        breakdown_single = [
                            {
                                "ams_id": resolved_ams,
                                "slot_id": resolved_slot,
                                "slot_label": slot_lbl_single,
                                "grams": part_g,
                                "length_mm": round(used_mm * (part_g / g_used), 1) if g_used > 0 else 0.0,
                                "filament_type": str(part_sp["material"] or mat_type),
                                "color": hex6(part_sp["rgba"]) if part_sp["rgba"] else col_hex,
                                "spool_id": int(part_sp["id"]),
                                "spool_name": format_spool_display_name(part_sp),
                                "filament_label": format_spool_filament_label(part_sp),
                                "cost_pln": part_cost,
                                "nozzle_mm": nozzle_mm,
                                "accounting": by_sid_acct.get(int(part_sp["id"]), dict(single_acct, total_deducted_g=part_g)),
                            }
                            for part_sp, part_g, part_cost in deduct_entries
                        ]
                    else:
                        total_cost = round((g_used / 1000.0) * default_cost_kg, 2)
                        breakdown_single = [
                            {
                                "ams_id": resolved_ams,
                                "slot_id": resolved_slot,
                                "slot_label": slot_lbl_single,
                                "grams": g_used,
                                "length_mm": round(used_mm, 1),
                                "filament_type": mat_type,
                                "color": col_hex,
                                "spool_id": None,
                                "spool_name": ("Nieprzypisana szpula" if is_pl else "Unassigned spool"),
                                "filament_label": "",
                                "cost_pln": total_cost,
                                "nozzle_mm": nozzle_mm,
                                "accounting": single_acct,
                            }
                        ]
                    cur_claim_single = await conn.execute(
                        """
                        UPDATE prints
                        SET title = ?,
                            status = ?,
                            filament_grams = ?,
                            planned_grams = CASE WHEN COALESCE(planned_grams, 0) > 0 THEN planned_grams ELSE ? END,
                            filament_type = ?,
                            filament_color = ?,
                            cost_pln = ?,
                            duration_seconds = ?,
                            energy_kwh = ?,
                            energy_cost_pln = ?,
                            thumbnail_file = COALESCE(?, thumbnail_file),
                            photo_file = COALESCE(?, photo_file),
                            archive_3mf_path = COALESCE(?, archive_3mf_path),
                            grams_deducted = ?,
                            slot_breakdown_json = ?,
                            completed_at = ?
                        WHERE id = ? AND grams_deducted = 0
                        """,
                        (
                            final_title,
                            outcome,
                            total_g,
                            total_g,
                            mat_type,
                            col_hex,
                            total_cost,
                            eff_dur,
                            e_kwh,
                            e_pln,
                            sess.thumbnail_file,
                            finish_photo,
                            saved_3mf_path,
                            1 if deduct_entries else 0,
                            json.dumps(breakdown_single, ensure_ascii=False),
                            now_iso,
                            sess.print_db_id,
                        ),
                    )
                    claimed_row = cur_claim_single.rowcount > 0
                    if not deduct_entries:
                        unassigned_labels = ["Zamontowana szpula" if is_pl else "Mounted spool"]
                        unassigned_g = round(g_used, 1)
                    if deduct_entries and cur_claim_single.rowcount > 0:
                        for part_sp, target_g, share_cost in deduct_entries:
                            target_sid = int(part_sp["id"])
                            if target_sid not in sess.finished_swap_spools:
                                await conn.execute(
                                    """
                                    UPDATE spools
                                    SET weight_used = ROUND(COALESCE(weight_used, 0.0) + ?, 2),
                                        grams_used_since_last_weigh = ROUND(COALESCE(grams_used_since_last_weigh, 0.0) + ?, 2),
                                        last_used_at = ?,
                                        updated_at = datetime('now')
                                    WHERE id = ?
                                    """,
                                    (target_g, target_g, now_iso, target_sid),
                                )
                                await conn.execute(
                                    """
                                    INSERT INTO spool_usage_logs (
                                        spool_id, print_id, printer_id, print_title,
                                        grams_used, cost_pln, status, source, created_at
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                    """,
                                    (
                                        target_sid,
                                        sess.print_db_id,
                                        printer_id,
                                        final_title,
                                        target_g,
                                        share_cost,
                                        outcome,
                                        drv_type,
                                        now_iso,
                                    ),
                                )
                            if (low_thresh_g > 0 or auto_arch_g > 0) and target_sid not in sess.finished_swap_spools:
                                cur_sp = await conn.execute(
                                    "SELECT brand, material, color_name, label_weight, weight_used FROM spools WHERE id = ?",
                                    (target_sid,),
                                )
                                sp_after = await cur_sp.fetchone()
                                if sp_after:
                                    rem_after = max(0.0, float(sp_after["label_weight"] or 1000.0) - float(sp_after["weight_used"] or 0.0))
                                    if auto_arch_g > 0 and rem_after <= auto_arch_g:
                                        await conn.execute(
                                            "UPDATE spools SET archived = 1, drying_started_at = NULL, drying_until = NULL, drying_target_temp = NULL, updated_at = datetime('now') WHERE id = ?",
                                            (target_sid,),
                                        )
                                    elif low_thresh_g > 0 and rem_after <= low_thresh_g:
                                        low_spool_warnings.append(
                                            f"#{target_sid} {sp_after['brand']} {sp_after['material']} {sp_after['color_name']} ({rem_after:.0f} g)"
                                        )
                    logger.info(
                        "Finalized %s print '%s' (%s): %.1f mm -> %.2f g (%s)",
                        drv_type,
                        final_title,
                        outcome,
                        used_mm,
                        total_g,
                        mat_type,
                    )
                else:
                    cur_unknown = await conn.execute(
                        """
                        UPDATE prints
                        SET status = ?, duration_seconds = ?, energy_kwh = ?, energy_cost_pln = ?,
                            filament_grams = 0,
                            thumbnail_file = COALESCE(?, thumbnail_file),
                            photo_file = COALESCE(?, photo_file),
                            archive_3mf_path = COALESCE(?, archive_3mf_path),
                            completed_at = ?
                        WHERE id = ? AND grams_deducted = 0
                        """,
                        (
                            outcome,
                            eff_dur,
                            e_kwh,
                            e_pln,
                            sess.thumbnail_file,
                            finish_photo,
                            saved_3mf_path,
                            now_iso,
                            sess.print_db_id,
                        ),
                    )
                    grams_unknown = cur_unknown.rowcount > 0 and (
                        outcome == "completed" or sess.max_progress > 2 or sess.max_layer > 0
                    )

            if sess.print_db_id:
                await conn.execute(
                    """
                    UPDATE prints
                    SET status = ?,
                        completed_at = COALESCE(completed_at, ?)
                    WHERE id = ? AND status IN ('printing', 'finalizing')
                    """,
                    (outcome, now_iso, sess.print_db_id),
                )

            if outcome == "completed":
                new_pei = max(0, int(_safe_float_pref(settings, "prints_since_pei_wash", 0.0))) + 1
                await set_setting(conn, "prints_since_pei_wash", str(new_pei))
                self.state["prints_since_pei_wash"] = new_pei
                if printer_id is not None:
                    try:
                        pei_map = json.loads(settings.get("pei_wash_by_printer_json") or "{}")
                        if not isinstance(pei_map, dict):
                            pei_map = {}
                    except Exception:
                        pei_map = {}
                    p_key = str(int(printer_id))
                    prev_entry = pei_map.get(p_key)
                    if isinstance(prev_entry, dict):
                        cur_total = int(prev_entry.get("total", 0) or 0) + 1
                        by_mat = prev_entry.get("by_material")
                        if not isinstance(by_mat, dict):
                            by_mat = {}
                        pei_map[p_key] = {"total": cur_total, "by_material": by_mat}
                    else:
                        pei_map[p_key] = {"total": int(prev_entry or 0) + 1, "by_material": {}}
                    await set_setting(conn, "pei_wash_by_printer_json", json.dumps(pei_map, ensure_ascii=False))
                pei_thresh = max(1, int(_safe_float_pref(settings, "pei_wash_interval_prints", 10.0)))
                if new_pei >= pei_thresh:
                    await emit_notification(
                        category="maintenance",
                        severity="warning",
                        title=("🧼 Czas umyć płytę PEI" if is_pl else "🧼 Time to wash the PEI plate"),
                        body=(
                            f"Wykonano już {new_pei} wydruków od ostatniego mycia płyty PEI (próg: {pei_thresh})."
                            if is_pl
                            else f"{new_pei} prints completed since the last PEI plate wash (threshold: {pei_thresh})."
                        ),
                        broadcast_ws_cb=self.broadcast_raw,
                    )

            try:
                await self._update_ams_tray_drift_at_finalize(
                    conn, sess, outcome, settings, breakdown_for_drift, now_iso
                )
            except Exception as drift_exc:
                logger.debug("AMS tray drift learning skipped: %s", drift_exc)

            await conn.commit()
        except Exception as fin_exc:
            logger.exception("Print #%s finalization failed (%s) — forcing terminal status '%s'", sess.print_db_id, fin_exc, outcome)
            if sess.print_db_id:
                try:
                    await conn.rollback()
                    await conn.execute(
                        "UPDATE prints SET status = ?, completed_at = COALESCE(completed_at, ?) WHERE id = ? AND status IN ('printing', 'finalizing')",
                        (outcome, now_iso, sess.print_db_id),
                    )
                    await conn.commit()
                except Exception as rec_exc:
                    logger.warning("Could not recover finalizing print #%s: %s", sess.print_db_id, rec_exc)
        finally:
            await conn.close()
            if sess.path_3mf and sess.path_3mf.parent.name == "temp" and sess.path_3mf.is_file():
                sess.path_3mf.unlink(missing_ok=True)

        live_same_printer_idle = (
            self._active_session is None
            and self.state.get("printer_id") == printer_id
            and str(self.state.get("gcode_state") or "").upper() not in ("PREPARE", "RUNNING", "PAUSE")
        )
        if live_same_printer_idle:
            await self._clear_skipped_objects()
            self.state["last_finished_title"] = final_title
            self.state["remaining_minutes"] = 0
            self.state["cooling_fan_pct"] = 0
            if outcome == "completed" and self.supports_chamber_light():
                blink_pref = (prefs.get("blink_led_on_finish") or "false").lower() == "true"
                blink_gcode = bool(getattr(getattr(sess, "gcode", None), "wants_led_blink", False))
                if blink_pref or blink_gcode:
                    try:
                        self._spawn_bg_task(self.blink_chamber_light(3), name="blink-chamber-light")
                    except Exception as exc:
                        logger.debug("Could not schedule LED blink task: %s", exc)

        if claimed_row and unassigned_labels and unassigned_g > 0:
            slots_txt = ", ".join(lbl for lbl in unassigned_labels if lbl) or "?"
            try:
                await emit_notification(
                    category="print_finish",
                    severity="warning",
                    title=(f"🧵 Brak przypisanej szpuli — {final_title}" if is_pl else f"🧵 No spool assigned — {final_title}"),
                    body=(
                        f"{unassigned_g:.1f} g z: {slots_txt} nie zostało odjęte, bo do tego slotu nie przypisano szpuli. "
                        + (
                            "Przypisz szpulę do slotu, a ten wydruk odlicz ręcznie w Historii."
                            if unassigned_fixable_in_history
                            else "Przypisz szpulę do slotu i zważ ją albo popraw jej wagę ręcznie (pozostałe sloty odjęto)."
                        )
                        if is_pl
                        else f"{unassigned_g:.1f} g from: {slots_txt} was not deducted because no spool is assigned to that slot. "
                        + (
                            "Assign a spool to the slot and deduct this print from History."
                            if unassigned_fixable_in_history
                            else "Assign a spool to the slot and weigh it or correct its weight (the other slots were deducted)."
                        )
                    ),
                    broadcast_ws_cb=self.broadcast_raw,
                )
            except Exception as exc:
                logger.debug("Unassigned-spool notification failed: %s", exc)

        if grams_unknown:
            # No 3MF (FTP unreachable / no SD card) and no extrusion telemetry: nothing was deducted. Say so,
            # so the user can confirm the grams from History instead of the inventory silently drifting.
            try:
                await emit_notification(
                    category="print_finish",
                    severity="warning",
                    title=(f"⚖️ Nie ustalono zużycia — {final_title}" if is_pl else f"⚖️ Filament usage unknown — {final_title}"),
                    body=(
                        "Nie udało się odczytać pliku wydruku ani zużycia z drukarki, więc nic nie odjęto ze szpuli. "
                        "Potwierdź gramy w Historii (25/50/75/100% lub własne g)."
                        if is_pl
                        else "Could not read the print file or extrusion data, so nothing was deducted from any spool. "
                        "Confirm the grams in History (25/50/75/100% or custom g)."
                    ),
                    broadcast_ws_cb=self.broadcast_raw,
                )
            except Exception as exc:
                logger.debug("Unknown-grams notification failed: %s", exc)

        target_c = _safe_float_pref(prefs, "bed_cooled_temp_c", 35.0)
        gcode_target = getattr(getattr(sess, "gcode", None), "mqtt_bed_cool_target_c", None)
        if gcode_target is not None and 20.0 <= float(gcode_target) <= 65.0:
            target_c = float(gcode_target)
            self._bed_cooldown_target_override = target_c
        else:
            self._bed_cooldown_target_override = None
        auto_clear = (prefs.get("auto_clear_finished_after_cooldown") or "true").lower() == "true"
        bed_c = float(self.state.get("bed_temp") or 0.0)
        currency = str(prefs.get("currency") or "PLN").strip()
        bed_note = ""
        gcode_obj = getattr(sess, "gcode", None)
        sweep_cfg = getattr(gcode_obj, "mqtt_cool_sweep", None)
        model_max_z = float(getattr(gcode_obj, "max_z_mm", 0.0) or 0.0)
        _, _, printer_max_z = self._bed_xy_bounds()
        is_tall_no_overhead = (not sweep_cfg) and (
            bool(getattr(gcode_obj, "passive_tall_cooldown", False))
            or bool(getattr(gcode_obj, "corexy_aux_only_cooldown", False))
            or (model_max_z > 0.0 and model_max_z > (printer_max_z - 5.0))
        )
        if live_same_printer_idle and bed_c > target_c:
            self._bed_cooldown_armed = True
            self._bed_cooldown_target_c = target_c
            self._bed_cooldown_start_c = max(float(getattr(sess, "max_bed_temp", 0.0) or 0.0), bed_c, target_c + 5.0)
            self._bed_cooldown_title = final_title
            self.state["bed_cooldown_waiting"] = True
            self._sync_bed_cooldown_progress(bed_c, target_c)
            self.state["finish_ready_to_clear"] = False
            gcode_timed_cool_done = (
                bool(getattr(gcode_obj, "has_gcode_timed_cool", False))
                and not bool(sweep_cfg)
                and not bool(getattr(gcode_obj, "wants_mqtt_bed_cool", False))
            )
            wants_active_cool = (
                outcome == "completed"
                and (
                    (prefs.get("active_fan_until_bed_cooled") or "false").lower() == "true"
                    or bool(getattr(gcode_obj, "wants_mqtt_bed_cool", False))
                    or bool(sweep_cfg)
                )
            )
            engaged_fan = False
            used_aux_only = False
            passive_tall = False
            passive_cloud_safe = False
            passive_after_gcode_cool = False
            if wants_active_cool:
                if self.is_mqtt_write_restricted():
                    # Cloud-Safe firmware blocks gcode_line (M106/G1) -> passive watch + 35°C alert + allowed LED blink!
                    passive_cloud_safe = True
                    self.state["active_bed_cooling"] = False
                    self.state["active_bed_sweep"] = False
                    self.state["stage_pl"] = (
                        f"❄️ Ciche chłodzenie pasywne (Cloud-Safe): {bed_c:.0f}°C → {target_c:.0f}°C"
                        if is_pl
                        else f"❄️ Passive cooldown watch (Cloud-Safe): {bed_c:.0f}°C → {target_c:.0f}°C"
                    )
                elif gcode_timed_cool_done:
                    # G-code Studio already finished its timed overhead fan blow and parked the toolhead off-bed.
                    # Never scream P1 over the purge wiper; on CoreXY finish gently with Aux+Chamber only, on A1 watch passively!
                    if self._is_enclosed_bambu():
                        used_aux_only = True
                        engaged_fan = await self._engage_active_bed_cooling(
                            target_c, bed_c, reconfirm=True, sweep=None, aux_chamber_only=True
                        )
                    else:
                        passive_after_gcode_cool = True
                        self.state["active_bed_cooling"] = False
                        self.state["active_bed_sweep"] = False
                        self.state["stage_pl"] = (
                            f"❄️ Chłodzenie G-code zakończone — dogasanie pasywne: {bed_c:.0f}°C → {target_c:.0f}°C"
                            if is_pl
                            else f"❄️ G-code cooling finished — passive watch: {bed_c:.0f}°C → {target_c:.0f}°C"
                        )
                elif is_tall_no_overhead:
                    if self._is_enclosed_bambu():
                        # CoreXY: run ONLY Aux (P2) + Chamber (P3); keep P1 OFF over purge chute!
                        used_aux_only = True
                        engaged_fan = await self._engage_active_bed_cooling(
                            target_c, bed_c, reconfirm=True, sweep=None, aux_chamber_only=True
                        )
                    else:
                        # A1 / A1 Mini: silent passive cooldown (no space over model — never scream P1 over wiper!)
                        passive_tall = True
                        self.state["active_bed_cooling"] = False
                        self.state["active_bed_sweep"] = False
                        self.state["stage_pl"] = (
                            f"❄️ Ciche chłodzenie pasywne (wysoki model — P1 wył.): {bed_c:.0f}°C → {target_c:.0f}°C"
                            if is_pl
                            else f"❄️ Silent passive cooldown (tall model — P1 off): {bed_c:.0f}°C → {target_c:.0f}°C"
                        )
                else:
                    engaged_fan = await self._engage_active_bed_cooling(
                        target_c, bed_c, reconfirm=True, sweep=sweep_cfg, aux_chamber_only=False
                    )
            if engaged_fan and sweep_cfg:
                bed_note = (
                    f" Aktywne omiatanie +10 mm nad modelem (100%) aż stół ostygnie z {bed_c:.0f}°C do {target_c:.0f}°C."
                    if is_pl
                    else f" Live +10 mm fan sweep (100%) over model until bed cools from {bed_c:.0f}°C to {target_c:.0f}°C."
                )
            elif engaged_fan and used_aux_only:
                bed_note = (
                    f" Wysoki model: chłodzenie CoreXY wyłącznie Aux P2 + Komora P3 (P1 wyłączony) z {bed_c:.0f}°C do {target_c:.0f}°C."
                    if is_pl
                    else f" Tall model: CoreXY Aux P2 + Chamber P3 cooling only (P1 off) from {bed_c:.0f}°C to {target_c:.0f}°C."
                )
            elif passive_cloud_safe:
                bed_note = (
                    f" Tryb Cloud-Safe: pasywne chłodzenie stołu ({bed_c:.0f}°C → {target_c:.0f}°C) + powiadomienie i mrugnięcie LED po ostygnięciu."
                    if is_pl
                    else f" Cloud-Safe mode: passive bed cooldown watch ({bed_c:.0f}°C → {target_c:.0f}°C) + alert and LED blink once cool."
                )
            elif passive_after_gcode_cool:
                bed_note = (
                    f" Chłodzenie z G-code Studio zakończone (głowica zaparkowana): ciche dogasanie z {bed_c:.0f}°C do {target_c:.0f}°C + alert."
                    if is_pl
                    else f" G-code Studio timed cooling finished (head parked): silent passive cooldown from {bed_c:.0f}°C to {target_c:.0f}°C + alert."
                )
            elif passive_tall:
                bed_note = (
                    f" Wysoki model (brak miejsca nad wydrukiem na P1): ciche chłodzenie pasywne z {bed_c:.0f}°C do {target_c:.0f}°C."
                    if is_pl
                    else f" Tall model (no overhead clearance for P1): silent passive cooldown from {bed_c:.0f}°C to {target_c:.0f}°C."
                )
            elif engaged_fan:
                bed_note = (
                    f" Aktywne chłodzenie wentylatorem (100%) aż stół ostygnie z {bed_c:.0f}°C do {target_c:.0f}°C."
                    if is_pl
                    else f" Active fan cooling (100%) running until bed cools from {bed_c:.0f}°C to {target_c:.0f}°C."
                )
            else:
                bed_note = (
                    f" Stół ma {bed_c:.0f}°C — powiadomię Cię, gdy ostygnie do {target_c:.0f}°C."
                    if is_pl
                    else f" Bed is at {bed_c:.0f}°C — you will be notified once it cools to {target_c:.0f}°C."
                )
        elif live_same_printer_idle and self.state.get("gcode_state") == "FINISH":
            self._bed_cooldown_armed = False
            self.state["bed_cooldown_waiting"] = False
            if outcome == "completed" and sweep_cfg:
                # Bed already at/below target_c (e.g. Cool Plate) — immediately stop fan, park head aside & present plate!
                self._active_cool_sweep_cfg = dict(sweep_cfg)
                await self._finish_active_cool_and_park(park_head=True)
            else:
                self._cancel_active_cool_reconfirm()
                self._cancel_active_cool_sweep()
                self._active_cool_fan_on = False
                self._active_cool_started_mono = None
                self._active_cool_sweep_cfg = None
                self.state["active_bed_cooling"] = False
                self.state["active_bed_sweep"] = False
            self.state["stage_pl"] = (
                "Wydruk gotowy — zdejmij ze stołu" if is_pl else "Print ready — remove from build plate"
            )
            self.state["finish_ready_to_clear"] = auto_clear

        if outcome == "completed" and (prefs.get("notify_print_finish") or "true").lower() == "true":
            if is_pl:
                grams_txt = f"Zużyto {total_g:.1f} g ({total_cost:.2f} {currency})." if total_g > 0 else "Synchronizacja zużycia…"
                fin_title = f"✅ Wydruk zakończony — {final_title}"
            else:
                grams_txt = f"Used {total_g:.1f} g ({total_cost:.2f} {currency})." if total_g > 0 else "Finalizing filament usage…"
                fin_title = f"✅ Print Completed — {final_title}"
            await emit_notification(
                category="print_finish",
                severity="success",
                title=fin_title,
                body=f"{grams_txt}{bed_note}",
                broadcast_ws_cb=self.broadcast_raw,
            )
        elif outcome != "completed" and (prefs.get("notify_print_failed") or "true").lower() == "true":
            ded_note = (f" Deducted {total_g:.1f} g." if not is_pl else f" Odliczono {total_g:.1f} g.") if total_g > 0 else ""
            await emit_notification(
                category="print_failed",
                severity="error",
                title=(f"❌ Wydruk przerwany — {final_title}" if is_pl else f"❌ Print Stopped — {final_title}"),
                body=(
                    f"Zatrzymano na {sess.max_progress}% (warstwa {sess.max_layer}/{sess.total_layers}).{ded_note}{bed_note}"
                    if is_pl
                    else f"Stopped at {sess.max_progress}% (layer {sess.max_layer}/{sess.total_layers}).{ded_note}{bed_note}"
                ),
                broadcast_ws_cb=self.broadcast_raw,
            )

        if low_spool_warnings and (prefs.get("notify_low_spool") or "true").lower() == "true":
            await emit_notification(
                category="spool",
                severity="warning",
                title=("🧵 Końcówka filamentu na szpuli!" if is_pl else "🧵 Low Filament Spool Warning!"),
                body=(
                    f"Po wydruku pozostało mało materiału: {', '.join(low_spool_warnings)}."
                    if is_pl
                    else f"Low remaining filament after print: {', '.join(low_spool_warnings)}."
                ),
                broadcast_ws_cb=self.broadcast_raw,
            )

        if (prefs.get("backup_after_print") or "true").lower() == "true":
            try:
                await run_backup_now()
            except Exception as exc:
                logger.debug("Post-print auto-backup error: %s", exc)

        await self.broadcast("refresh")
        if drv_type == "bambu":
            self._spawn_bg_task(self._delayed_cloud_sync(), name="delayed-cloud-sync")

    async def _maybe_auto_restore_ams_refill_spoof(self, printer_id: int | None, is_pl: bool) -> bool:
        """If an AMS Auto-Refill Any-Color spoof was armed with auto_restore_on_finish=True,
        automatically restore the spoofed slot's real profile & RFID auto-read once the print finishes."""
        conn = await get_db()
        rec: dict[str, Any] | None = None
        try:
            cur = await conn.execute("SELECT value FROM settings WHERE key = 'ams_refill_spoof_state' LIMIT 1")
            row = await cur.fetchone()
            raw = str(row["value"] or "") if row else ""
            if not raw:
                return False
            parsed = json.loads(raw)
            if not isinstance(parsed, dict) or not parsed.get("active"):
                return False
            if parsed.get("auto_restore_on_finish") is False:
                return False
            rec_pid = parsed.get("printer_id")
            if rec_pid is not None and printer_id is not None and int(rec_pid) != int(printer_id):
                return False
            active_pid = self.state.get("printer_id")
            target_pid = int(rec_pid) if rec_pid is not None else (int(printer_id) if printer_id is not None else None)
            if target_pid is not None and active_pid is not None and int(active_pid) != target_pid:
                return False
            rec = parsed
        finally:
            await conn.close()

        if not rec:
            return False

        # In Cloud-Safe mode (or when MQTT writes are restricted), no printer-side spoof was sent via MQTT;
        # clear the software spoof record cleanly when the print finishes so it doesn't stay stuck forever.
        if rec.get("cloud_safe") or self.is_mqtt_write_restricted():
            conn_clr = await get_db()
            try:
                await set_setting(conn_clr, "ams_refill_spoof_state", "")
                await conn_clr.commit()
            finally:
                await conn_clr.close()
            return True

        restore_ams = int(rec.get("spoofed_ams_id", rec.get("backup_ams_id", 0)))
        restore_slot = int(rec.get("spoofed_slot_id", rec.get("backup_slot_id", 1)))
        restore_lbl = str(
            rec.get("spoofed_label")
            or rec.get("backup_label")
            or format_slot_label(restore_ams, restore_slot, self.state.get("ams_type", "ams_lite"))
        )
        ok_sent = await self.send_ams_filament_setting(
            ams_id=restore_ams,
            tray_id=restore_slot,
            tray_info_idx=str(rec.get("orig_tray_info_idx") or "GFL99"),
            tray_color_rgba=str(rec.get("orig_color") or "FFFFFFFF"),
            nozzle_temp_min=int(rec.get("orig_nozzle_temp_min") or 190),
            nozzle_temp_max=int(rec.get("orig_nozzle_temp_max") or 230),
            tray_type=str(rec.get("orig_type") or "PLA"),
        )
        if not ok_sent:
            logger.warning(
                "Auto-restore AMS refill spoof on slot %s deferred (MQTT write failed or printer offline)",
                restore_lbl,
            )
            return False

        conn_clr = await get_db()
        try:
            await set_setting(conn_clr, "ams_refill_spoof_state", "")
            await conn_clr.commit()
        finally:
            await conn_clr.close()
        if rec.get("rfid_disabled") and not self.has_any_bypass_on_ams(printer_id, restore_ams):
            await self.send_ams_user_setting(
                ams_id=restore_ams,
                tray_read_option=True,
                startup_read_option=True,
            )
            await self.send_ams_get_rfid(restore_ams, restore_slot)

        await emit_notification(
            category="info",
            severity="info",
            title=(
                f"↩️ Przywrócono prawdziwy kolor slotu {restore_lbl}"
                if is_pl
                else f"↩️ Restored Real Color on Slot {restore_lbl}"
            ),
            body=(
                f"Po zakończeniu wydruku SpoolPilot automatycznie cofnął maskowanie Auto-Refill na slocie {restore_lbl} ({rec.get('orig_type', 'PLA')})."
                if is_pl
                else f"After print completion, SpoolPilot automatically restored the real profile on slot {restore_lbl} ({rec.get('orig_type', 'PLA')})."
            ),
            broadcast_ws_cb=self.broadcast_raw,
        )
        return True

    async def _delayed_cloud_sync(self) -> None:
        for wait_s in (15.0, 45.0):
            await asyncio.sleep(wait_s)
            await sync_cloud_tasks(
                broadcast_cb=lambda: self.broadcast("refresh"),
                on_spools_deducted_cb=self.on_spools_updated_cb,
            )
