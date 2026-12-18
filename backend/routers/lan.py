"""SpoolPilot API router: Bambu Lab LAN-Only & Developer Mode Pro Suite (zero import *)."""

from __future__ import annotations

import asyncio

import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

from ..core import _request_has_pair_auth, get_all_settings, get_data_dir, get_db, hub
from ..gcode_studio.plates import plate_numbers
from ..gcode_studio.router import resolve_wizard_download_token
from ..printer_hub import plan_slots_to_trays
from ..threemf import parse_3mf_file
from ..services.lan_ftps import (
    ftps_delete_file,
    ftps_list_files,
    ftps_probe,
    ftps_upload_file,
)
from ..services.lan_pro import (
    build_fan_gcode,
    build_jog_gcode,
    build_project_file_command,
    build_temp_gcode,
    build_virtual_rfid_from_spool,
    discover_bambu_lan_printers,
    evaluate_lan_mode_status,
    probe_bambu_lan_mqtt,
    validate_safe_gcode_macro,
)

router = APIRouter()


async def _load_active_printer_and_settings() -> tuple[dict[str, Any] | None, dict[str, str]]:
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        row = await cur.fetchone()
        return (dict(row) if row else None), settings
    finally:
        await conn.close()


def _require_lan_write_unlocked() -> None:
    if hub.is_mqtt_write_restricted():
        raise HTTPException(
            status_code=409,
            detail="Blocked by Bambu Authorization Control — enable Settings > Network > LAN Only > Developer Mode on the printer.",
        )
    if not (hub.state.get("lan_connected") or hub.state.get("cloud_mqtt_connected") or hub.state.get("broker_connected")):
        raise HTTPException(status_code=503, detail="No active MQTT connection to the printer.")


def _loaded_global_trays_from_hub() -> set[int]:
    loaded: set[int] = set()
    trays = hub.state.get("ams_trays") or {}
    for tr in trays.values():
        if not isinstance(tr, dict) or not tr.get("present", True):
            continue
        aid = int(tr.get("ams_id", 0))
        sid = int(tr.get("slot_id", 0))
        if 0 <= aid <= 3 and 0 <= sid <= 3 and (tr.get("tray_type") or tr.get("rgba") or tr.get("tray_color")):
            loaded.add(aid * 4 + sid)
        elif aid == 255:
            loaded.add(254)
    return loaded


def _auto_resolve_ams_mapping_for_3mf(local_path: Path, plate_index: int = 1) -> list[int] | None:
    """Automatically build 0-based `ams_mapping` for a sliced `.3mf` / `.gcode.3mf` by matching each
    plate filament's material + color against currently loaded AMS trays (so 1-click UI LAN printing
    maps multicolor jobs accurately without requiring manual tray index input)."""
    if not local_path.is_file() or not local_path.name.lower().endswith(".3mf"):
        return None
    try:
        parsed = parse_3mf_file(local_path, plate_index)
        if not parsed.slots:
            return None
        trays_live = hub.state.get("ams_trays") or {}
        loaded_pairs: list[tuple[int, int]] = []
        for tr in trays_live.values():
            if not isinstance(tr, dict) or not tr.get("present", True):
                continue
            aid = int(tr.get("ams_id", 0))
            sid = int(tr.get("slot_id", 0))
            if 0 <= aid <= 3 and 0 <= sid <= 3 and (tr.get("tray_type") or tr.get("rgba") or tr.get("tray_color")):
                loaded_pairs.append((aid, sid))
        loaded_pairs.sort()
        if not loaded_pairs:
            return None
        plan = plan_slots_to_trays(parsed.slots, loaded_pairs, None, trays_live)
        max_sid = max(int(s.slot_id) for s in parsed.slots)
        if max_sid <= 0 or max_sid > 32:
            return None
        fallback_global = loaded_pairs[0][0] * 4 + loaded_pairs[0][1]
        used_sids = {int(s.slot_id) for s in parsed.slots}
        mapping: list[int] = []
        for sid_1based in range(1, max_sid + 1):
            if sid_1based not in used_sids:
                mapping.append(-1)
                continue
            pair = plan.get(sid_1based)
            if pair and 0 <= pair[0] <= 3 and 0 <= pair[1] <= 3:
                mapping.append(pair[0] * 4 + pair[1])
            else:
                idx_fb = min(sid_1based - 1, len(loaded_pairs) - 1)
                p_fb = loaded_pairs[idx_fb]
                mapping.append(p_fb[0] * 4 + p_fb[1] if 0 <= p_fb[0] <= 3 else fallback_global)
        return mapping
    except Exception:
        return None


class PushSpoolToAmsRequest(BaseModel):
    ams_id: int = 0
    slot_id: int = 0
    spool_id: int | None = None
    push_pa_k: bool = True


class AmsRfidSettingsRequest(BaseModel):
    ams_id: int = 0
    tray_read_option: bool | None = None
    startup_read_option: bool | None = None
    calibrate_remain_flag: bool | None = None
    rescan_slot_id: int | None = None


class AmsFilamentActionRequest(BaseModel):
    action: str = Field(..., description="load | unload | resume | reset | pause")
    ams_id: int = 0
    slot_id: int = 0
    target_temp_c: int = 220


class AmsPrintOptionsRequest(BaseModel):
    auto_switch_filament: bool | None = None
    auto_recovery: bool | None = None


class CrossColorSpoofRequest(BaseModel):
    primary_ams_id: int = 0
    primary_slot_id: int = 0
    backup_ams_id: int = 0
    backup_slot_id: int = 1


class SkipObjectsRequest(BaseModel):
    object_ids: list[int] = Field(..., min_length=1)


class LanTempControlRequest(BaseModel):
    target: str = Field(..., description="nozzle | bed")
    temp_c: int = Field(..., ge=0, le=300)


class LanFanControlRequest(BaseModel):
    fan: str = Field("part", description="part | aux | chamber")
    pct: int = Field(..., ge=0, le=100)


class LanJogControlRequest(BaseModel):
    axis: str = Field(..., description="X | Y | Z | E | HOME | HOME_XY | MOTORS_OFF")
    step_mm: float = 10.0
    feedrate: int = 1800


class LanGcodeMacroRequest(BaseModel):
    gcode: str = Field(..., min_length=1, max_length=4000)


class SdCardPrintRequest(BaseModel):
    remote_path: str
    plate_index: int = Field(1, ge=1, le=32)
    expected_printer_id: int | None = None
    expected_serial: str = ""
    use_ams: bool = True
    ams_mapping: list[int] | None = None
    bed_leveling: bool = True
    flow_cali: bool = False
    vibration_cali: bool = False
    timelapse: bool = False
    subtask_name: str = ""


class WizardTokenLanPrintRequest(BaseModel):
    download_token: str
    start_print: bool = True
    plate_index: int = Field(1, ge=1, le=32)
    expected_printer_id: int | None = None
    expected_serial: str = ""
    use_ams: bool = True
    ams_mapping: list[int] | None = None
    bed_leveling: bool = True
    flow_cali: bool = False
    vibration_cali: bool = False
    timelapse: bool = False


@router.get("/api/lan/status")
async def get_lan_mode_status():
    pr_row, settings = await _load_active_printer_and_settings()
    cloud_auth = bool((settings.get("bambu_cloud_token") or "").strip())
    status = evaluate_lan_mode_status(
        hub_state=hub.state,
        printer_cfg=pr_row,
        cloud_authenticated=cloud_auth,
        mqtt_write_restricted=hub.is_mqtt_write_restricted(),
    )
    return {
        "ok": True,
        **status,
        "objects": hub.get_active_print_objects(),
    }


@router.post("/api/lan/discover")
async def discover_lan_printers_endpoint(timeout_s: float = Query(1.8, ge=0.4, le=6.0)):
    printers = await discover_bambu_lan_printers(timeout_s=timeout_s)
    pr_row, _ = await _load_active_printer_and_settings()
    active_probe: dict[str, Any] | None = None
    if pr_row and str(pr_row.get("ip_address") or "").strip() and str(pr_row.get("access_code") or "").strip():
        ip = str(pr_row["ip_address"]).strip()
        code = str(pr_row["access_code"]).strip()
        mqtt_p = await probe_bambu_lan_mqtt(
            ip,
            code,
            serial_number=str(pr_row.get("serial_number") or ""),
            explicit_port=int(pr_row.get("port") or 0),
            timeout_s=2.5,
        )
        ftps_p = await ftps_probe(ip, code, timeout=2.5)
        active_probe = {"mqtt": mqtt_p, "ftps": ftps_p}
    return {
        "ok": True,
        "discovered": printers,
        "active_printer_probe": active_probe,
    }


@router.post("/api/lan/retest-unlock")
async def retest_lan_developer_unlock():
    """Clear any cached HMS write-block flag and trigger a fresh MQTT pushall / reconnect."""
    await hub.clear_mqtt_write_blocked()
    pr_row, settings = await _load_active_printer_and_settings()
    if pr_row and str(pr_row.get("ip_address") or "").strip() and str(pr_row.get("access_code") or "").strip():
        if not hub.state.get("lan_connected"):
            await hub.force_reconnect()
    status = evaluate_lan_mode_status(
        hub_state=hub.state,
        printer_cfg=pr_row,
        cloud_authenticated=bool((settings.get("bambu_cloud_token") or "").strip()),
        mqtt_write_restricted=hub.is_mqtt_write_restricted(),
    )
    return {"ok": True, **status}


@router.post("/api/lan/ams/push-spool")
async def push_spool_virtual_rfid_to_ams(payload: PushSpoolToAmsRequest):
    """Push any SpoolPilot spool (including 3rd-party non-RFID!) into AMS/External memory (`ams_filament_setting` + `extrusion_cali_set`)."""
    _require_lan_write_unlocked()
    conn = await get_db()
    try:
        spool_id = payload.spool_id
        if spool_id is None:
            pr_id = hub.state.get("printer_id")
            if payload.ams_id == 255:
                cur_m = await conn.execute("SELECT mounted_spool_id FROM printers WHERE id = ?", (pr_id,))
                mrow = await cur_m.fetchone()
                spool_id = int(mrow["mounted_spool_id"]) if (mrow and mrow["mounted_spool_id"]) else None
            if spool_id is None and pr_id is not None:
                cur_sl = await conn.execute(
                    "SELECT spool_id FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ? LIMIT 1",
                    (int(pr_id), int(payload.ams_id), int(payload.slot_id)),
                )
                sl_row = await cur_sl.fetchone()
                spool_id = int(sl_row["spool_id"]) if (sl_row and sl_row["spool_id"]) else None
        if not spool_id:
            raise HTTPException(status_code=400, detail="Assign a spool to this slot first (or pass spool_id).")
        cur_sp = await conn.execute("SELECT * FROM spools WHERE id = ?", (int(spool_id),))
        sp_row = await cur_sp.fetchone()
        if not sp_row:
            raise HTTPException(status_code=404, detail=f"Spool #{spool_id} not found.")
        spool_dict = dict(sp_row)
    finally:
        await conn.close()

    vrfid = build_virtual_rfid_from_spool(spool_dict)
    ok_fil = await hub.send_ams_filament_setting(
        ams_id=payload.ams_id,
        tray_id=payload.slot_id,
        tray_info_idx=vrfid["tray_info_idx"],
        tray_color_rgba=vrfid["tray_color"],
        nozzle_temp_min=vrfid["nozzle_temp_min"],
        nozzle_temp_max=vrfid["nozzle_temp_max"],
        tray_type=vrfid["tray_type"],
    )
    if not ok_fil:
        raise HTTPException(status_code=503, detail="Failed to send ams_filament_setting to printer.")

    ok_pa = False
    if payload.push_pa_k and vrfid["pa_k"] is not None:
        ok_pa = await hub.send_extrusion_cali_set(
            ams_id=payload.ams_id,
            slot_id=payload.slot_id,
            k_value=float(vrfid["pa_k"]),
            nozzle_temp=int((vrfid["nozzle_temp_min"] + vrfid["nozzle_temp_max"]) // 2),
        )

    return {
        "ok": True,
        "spool_id": int(spool_id),
        "ams_id": payload.ams_id,
        "slot_id": payload.slot_id,
        "pushed_filament": vrfid,
        "pushed_pa_k": ok_pa,
    }


@router.post("/api/ams/rfid-settings")
async def legacy_ams_rfid_settings(payload: AmsRfidSettingsRequest, request: Request):
    """Keep the 9.5.8 response format and use the same LAN write checks as v10."""
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Local PC access or paired mobile token required.")
    if payload.tray_read_option is None and payload.startup_read_option is None:
        raise HTTPException(status_code=400, detail="Provide tray_read_option or startup_read_option.")
    error = ""
    if str(hub.state.get("driver_type") or "bambu").lower() != "bambu":
        error = "Only Bambu Lab printers support AMS RFID."
    else:
        try:
            await update_ams_rfid_hardware_settings(AmsRfidSettingsRequest(
                ams_id=max(0, payload.ams_id),
                tray_read_option=payload.tray_read_option,
                startup_read_option=payload.startup_read_option,
            ))
        except HTTPException as exc:
            if exc.status_code not in (409, 503):
                raise
            error = str(exc.detail)
        else:
            await hub.broadcast("state")
    return {
        "ok": not error, "sent": not error, "error": error,
        "mqtt_write_restricted": hub.is_mqtt_write_restricted(),
        "ams_rfid_insert_read": hub.state.get("ams_rfid_insert_read"),
        "ams_rfid_startup_read": hub.state.get("ams_rfid_startup_read"),
    }


@router.post("/api/lan/ams/rfid-settings")
async def update_ams_rfid_hardware_settings(payload: AmsRfidSettingsRequest):
    """Toggle AMS hardware RFID reader options (`tray_read_option`, `startup_read_option`, `calibrate_remain_flag`) or re-scan tag."""
    _require_lan_write_unlocked()
    rescan_ok = False
    setting_ok = False

    if (
        payload.tray_read_option is not None
        or payload.startup_read_option is not None
        or payload.calibrate_remain_flag is not None
    ):
        setting_ok = await hub.send_ams_user_setting(
            ams_id=payload.ams_id,
            tray_read_option=payload.tray_read_option,
            startup_read_option=payload.startup_read_option,
            calibrate_remain_flag=payload.calibrate_remain_flag,
        )
        if not setting_ok:
            raise HTTPException(status_code=503, detail="Failed to send ams_user_setting to AMS.")

    if payload.rescan_slot_id is not None:
        rescan_ok = await hub.send_ams_get_rfid(payload.ams_id, payload.rescan_slot_id)
        if not rescan_ok:
            raise HTTPException(status_code=503, detail="Failed to trigger ams_get_rfid on AMS.")

    return {
        "ok": True,
        "setting_applied": setting_ok,
        "rescan_triggered": rescan_ok,
        "ams_hardware": {
            "rfid_insert_read": hub.state.get("ams_rfid_insert_read"),
            "rfid_startup_read": hub.state.get("ams_rfid_startup_read"),
        },
    }


@router.post("/api/lan/ams/filament-action")
async def execute_ams_filament_action(payload: AmsFilamentActionRequest):
    """Load/change an AMS slot, unload active filament, or resume/reset AMS."""
    _require_lan_write_unlocked()
    act = payload.action.strip().lower()
    if act == "unload":
        res = await hub.unload_ams_filament(manual=True)
        if not res.get("ok"):
            raise HTTPException(status_code=503, detail="Failed to send unload_filament.")
        return {"ok": True, "action": "unload"}
    if act == "load":
        gstate = str(hub.state.get("gcode_state") or "").upper()
        if gstate in ("RUNNING", "PREPARE"):
            raise HTTPException(status_code=409, detail="Pause or finish the current print before changing filament.")
        target_tray = 254 if payload.ams_id == 255 else (max(0, payload.ams_id) * 4 + max(0, min(3, payload.slot_id)))
        cur_t = max(180, int(hub.state.get("nozzle_temp") or payload.target_temp_c or 220))
        ok = await hub.send_ams_change_filament(
            target_tray=target_tray,
            curr_temp=cur_t,
            tar_temp=payload.target_temp_c,
        )
        if not ok:
            raise HTTPException(status_code=503, detail="Failed to send ams_change_filament.")
        return {"ok": True, "action": "load", "target_tray": target_tray}
    if act in ("resume", "reset", "pause"):
        ok = await hub.send_ams_control(act)
        if not ok:
            raise HTTPException(status_code=503, detail=f"Failed to send ams_control ({act}).")
        return {"ok": True, "action": act}
    raise HTTPException(status_code=400, detail=f"Unsupported AMS action '{payload.action}'.")


@router.post("/api/lan/ams/print-options")
async def update_ams_print_options(payload: AmsPrintOptionsRequest):
    """Toggle Bambu `print_option` (`auto_switch_filament` AMS Auto-Refill & `auto_recovery`)."""
    _require_lan_write_unlocked()
    ok = await hub.send_print_option(
        auto_switch_filament=payload.auto_switch_filament,
        auto_recovery=payload.auto_recovery,
    )
    if not ok:
        raise HTTPException(status_code=503, detail="Failed to send print_option to printer.")
    return {"ok": True, "auto_switch_filament": hub.state.get("ams_auto_switch")}


@router.post("/api/lan/ams/spoof-backup")
async def spoof_cross_color_ams_backup(payload: CrossColorSpoofRequest):
    """Spoof backup AMS slot to match primary slot's exact material + color so Bambu firmware
    performs seamless Auto-Refill failover even across two different colors!"""
    _require_lan_write_unlocked()
    if payload.primary_ams_id == payload.backup_ams_id and payload.primary_slot_id == payload.backup_slot_id:
        raise HTTPException(status_code=400, detail="Primary and backup slots must be different.")

    trays = hub.state.get("ams_trays") or {}
    prim_key = f"{payload.primary_ams_id}:{payload.primary_slot_id}"
    prim_tray = trays.get(prim_key) if isinstance(trays, dict) else None

    pr_id = hub.state.get("printer_id")
    conn = await get_db()
    try:
        prim_sp = None
        if pr_id is not None:
            cur = await conn.execute(
                """SELECT s.* FROM slot_assignments sl
                   JOIN spools s ON s.id = sl.spool_id
                   WHERE sl.printer_id = ? AND sl.ams_id = ? AND sl.slot_id = ?
                   LIMIT 1""",
                (int(pr_id), payload.primary_ams_id, payload.primary_slot_id),
            )
            prim_sp = await cur.fetchone()
    finally:
        await conn.close()

    if prim_sp:
        vrfid = build_virtual_rfid_from_spool(dict(prim_sp))
    elif prim_tray:
        vrfid = {
            "tray_type": str(prim_tray.get("tray_type") or "PLA"),
            "tray_info_idx": str(prim_tray.get("tray_info_idx") or "GFL99"),
            "tray_color": str(prim_tray.get("rgba") or prim_tray.get("tray_color") or "00AE42FF"),
            "nozzle_temp_min": int(prim_tray.get("nozzle_temp_min") or 190),
            "nozzle_temp_max": int(prim_tray.get("nozzle_temp_max") or 240),
        }
    else:
        raise HTTPException(status_code=400, detail="Primary slot has no loaded filament or assigned spool.")

    await hub.send_print_option(auto_switch_filament=True)
    ok = await hub.send_ams_filament_setting(
        ams_id=payload.backup_ams_id,
        tray_id=payload.backup_slot_id,
        tray_info_idx=vrfid["tray_info_idx"],
        tray_color_rgba=vrfid["tray_color"],
        nozzle_temp_min=vrfid["nozzle_temp_min"],
        nozzle_temp_max=vrfid["nozzle_temp_max"],
        tray_type=vrfid["tray_type"],
    )
    if not ok:
        raise HTTPException(status_code=503, detail="Failed to apply Cross-Color Auto-Refill spoof on backup slot.")
    return {
        "ok": True,
        "primary": prim_key,
        "backup": f"{payload.backup_ams_id}:{payload.backup_slot_id}",
        "spoofed_profile": vrfid,
    }


@router.get("/api/lan/objects")
async def list_active_plate_objects():
    return {
        "ok": True,
        "gcode_state": hub.state.get("gcode_state") or "OFFLINE",
        "objects": hub.get_active_print_objects(),
        "skipped_count": int(hub.state.get("skipped_objects_count") or 0),
    }


@router.post("/api/lan/skip-objects")
async def skip_objects_mid_print(payload: SkipObjectsRequest):
    _require_lan_write_unlocked()
    ok, msg = await hub.send_skip_objects(payload.object_ids)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "ok": True,
        "message": msg,
        "objects": hub.get_active_print_objects(),
        "skipped_snapshots": hub.state.get("skipped_snapshots") or [],
    }


@router.post("/api/lan/control/temperature")
async def set_lan_temperature(payload: LanTempControlRequest):
    _require_lan_write_unlocked()
    valid, gcode, err = build_temp_gcode(payload.target, payload.temp_c)
    if not valid:
        raise HTTPException(status_code=400, detail=err)
    ok = await hub.send_raw_gcode_line(gcode)
    if not ok:
        raise HTTPException(status_code=503, detail="Failed to send temperature setpoint.")
    return {"ok": True, "target": payload.target, "temp_c": payload.temp_c}


@router.post("/api/lan/control/fan")
async def set_lan_fan_speed(payload: LanFanControlRequest):
    _require_lan_write_unlocked()
    valid, gcode, err = build_fan_gcode(payload.fan, payload.pct)
    if not valid:
        raise HTTPException(status_code=400, detail=err)
    ok = await hub.send_raw_gcode_line(gcode)
    if not ok:
        raise HTTPException(status_code=503, detail="Failed to send fan speed command.")
    return {"ok": True, "fan": payload.fan, "pct": payload.pct}


@router.post("/api/lan/control/jog")
async def send_lan_jog_command(payload: LanJogControlRequest):
    _require_lan_write_unlocked()
    gstate = str(hub.state.get("gcode_state") or "").upper()
    is_printing = gstate in ("RUNNING", "PREPARE")
    valid, gcode, err = build_jog_gcode(
        axis=payload.axis,
        step_mm=payload.step_mm,
        feedrate=payload.feedrate,
        nozzle_temp=float(hub.state.get("nozzle_temp") or 0.0),
        is_printing=is_printing,
    )
    if not valid:
        raise HTTPException(status_code=400, detail=err)
    ok = await hub.send_raw_gcode_line(gcode)
    if not ok:
        raise HTTPException(status_code=503, detail="Failed to send jog G-code.")
    return {"ok": True, "axis": payload.axis, "step_mm": payload.step_mm}


@router.post("/api/lan/control/gcode")
async def send_lan_custom_gcode(payload: LanGcodeMacroRequest):
    _require_lan_write_unlocked()
    gstate = str(hub.state.get("gcode_state") or "").upper()
    is_printing = gstate in ("RUNNING", "PREPARE")
    valid, clean_gcode, err = validate_safe_gcode_macro(payload.gcode, is_printing=is_printing)
    if not valid:
        raise HTTPException(status_code=400, detail=err)
    ok = await hub.send_raw_gcode_line(clean_gcode)
    if not ok:
        raise HTTPException(status_code=503, detail="Failed to publish gcode_line.")
    return {"ok": True, "lines_sent": len(clean_gcode.strip().splitlines())}


@router.post("/api/lan/control/clear-error")
async def clear_lan_print_error():
    _require_lan_write_unlocked()
    ok = await hub.send_clean_print_error()
    if not ok:
        raise HTTPException(status_code=503, detail="Failed to send clean_print_error.")
    return {"ok": True}


async def _checked_printer(expected_id: int | None, serial: str) -> dict[str, Any]:
    row, _ = await _load_active_printer_and_settings()
    if not row:
        raise HTTPException(status_code=400, detail="No active printer configured.")
    if ((expected_id is not None and row["id"] != expected_id)
            or (serial and serial != row.get("serial_number"))):
        raise HTTPException(status_code=409, detail="Printer changed. Refresh and confirm again.")
    return row


async def _check_dispatch(row: dict[str, Any]) -> None:
    """FTPS may take minutes. Verify the destination again before sending MQTT."""
    serial = str(row.get("serial_number") or "")
    fresh = await _checked_printer(row["id"], serial)
    if (any(fresh.get(k) != row.get(k) for k in ("ip_address", "access_code", "model"))
            or hub.state.get("printer_id") not in (None, row["id"])
            or (serial and hub.state.get("serial_number") not in (None, "", serial))):
        raise HTTPException(status_code=409, detail="Printer changed. Refresh and confirm again.")
    _require_lan_write_unlocked()
    if str(hub.state.get("gcode_state") or "").upper() in ("RUNNING", "PREPARE", "PAUSE"):
        raise HTTPException(status_code=409, detail="Printer is already busy with an active job.")


async def _check_sliced_plate(path: Path, number: int) -> None:
    try:
        if number in await asyncio.to_thread(plate_numbers, path):
            return
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid 3MF archive.") from exc
    raise HTTPException(status_code=400, detail="Missing sliced plate. Re-slice the project first.")


async def _require_ftps_credentials(pr_row: dict[str, Any] | None = None) -> tuple[str, str, str]:
    if pr_row is None:
        pr_row, _ = await _load_active_printer_and_settings()
    if not pr_row:
        raise HTTPException(status_code=400, detail="No active printer configured.")
    ip = str(pr_row.get("ip_address") or "").strip()
    code = str(pr_row.get("access_code") or "").strip()
    model = str(pr_row.get("model") or hub.state.get("model") or "")
    if not ip or not code:
        raise HTTPException(
            status_code=400,
            detail="Configure printer LAN IP Address and 8-digit Access Code in Settings > Fleet first.",
        )
    return ip, code, model


@router.get("/api/lan/sdcard/files")
async def list_sdcard_files(directory: str = Query("/cache")):
    ip, code, model = await _require_ftps_credentials()
    try:
        files = await ftps_list_files(ip, code, directory=directory, model=model)
        return {"ok": True, "directory": directory, "files": files}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"FTPS SD card listing failed: {exc}") from exc


@router.delete("/api/lan/sdcard/files")
async def delete_sdcard_file(path: str = Query(...), expected_printer_id: int | None = None, expected_serial: str = ""):
    row = await _checked_printer(expected_printer_id, expected_serial)
    ip, code, model = await _require_ftps_credentials(row)
    try:
        await ftps_delete_file(ip, code, path, model=model)
        return {"ok": True, "deleted": path}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"FTPS delete failed: {exc}") from exc


@router.post("/api/lan/sdcard/print")
async def start_sdcard_print(payload: SdCardPrintRequest):
    row = await _checked_printer(payload.expected_printer_id, payload.expected_serial)
    await _check_dispatch(row)

    raw_path = str(payload.remote_path or "").replace("\\", "/").strip()
    if "/" in raw_path.lstrip("/"):
        parts = raw_path.lstrip("/").rsplit("/", 1)
        rem_dir = "/" + parts[0]
        rem_name = parts[1]
    else:
        rem_dir = "" if raw_path.startswith("/") else "/cache"
        rem_name = raw_path.lstrip("/")

    try:
        cmd_payload = build_project_file_command(
            remote_filename=rem_name,
            remote_dir=rem_dir,
            sequence_id="0",
            plate_index=payload.plate_index,
            ams_mapping=payload.ams_mapping,
            loaded_global_trays=_loaded_global_trays_from_hub(),
            use_ams=payload.use_ams,
            bed_leveling=payload.bed_leveling,
            flow_cali=payload.flow_cali,
            vibration_cali=payload.vibration_cali,
            timelapse=payload.timelapse,
            subtask_name=payload.subtask_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ok = await hub.send_project_file(cmd_payload)
    if not ok:
        raise HTTPException(status_code=503, detail="Failed to dispatch project_file print command over LAN MQTT.")
    return {"ok": True, "dispatched": cmd_payload["print"]}


@router.post("/api/lan/sdcard/upload-and-print")
async def upload_and_print_lan_3mf(
    file: UploadFile = File(...),
    start_print: bool = Form(True),
    plate_index: int = Form(1, ge=1, le=32),
    expected_printer_id: int | None = Form(None),
    expected_serial: str = Form(""),
    use_ams: bool = Form(True),
    bed_leveling: bool = Form(True),
    flow_cali: bool = Form(False),
    vibration_cali: bool = Form(False),
    timelapse: bool = Form(False),
):
    row = await _checked_printer(expected_printer_id, expected_serial)
    ip, code, model = await _require_ftps_credentials(row)
    if start_print:
        await _check_dispatch(row)

    orig_name = Path(file.filename or "SpoolPilot_Upload.gcode.3mf").name
    if not orig_name.lower().endswith((".3mf", ".gcode")):
        raise HTTPException(status_code=400, detail="Only .3mf, .gcode.3mf, or .gcode files are supported.")

    tmp_dir = get_data_dir() / "temp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_file = tmp_dir / f"lan_up_{secrets.token_hex(6)}_{orig_name}"
    auto_mapping: list[int] | None = None
    try:
        content = await file.read()
        if len(content) > 250 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="File exceeds 250 MB limit.")
        tmp_file.write_bytes(content)
        if start_print:
            await _check_sliced_plate(tmp_file, plate_index)
        if start_print and use_ams:
            auto_mapping = _auto_resolve_ams_mapping_for_3mf(tmp_file, plate_index)
        up_res = await ftps_upload_file(ip, code, tmp_file, remote_filename=orig_name, remote_dir="/cache", model=model)
        from ..services import repeat_plate
        await repeat_plate.remember(row["id"], up_res["remote_filename"], tmp_file, plate_index)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"FTPS upload failed: {exc}") from exc
    finally:
        tmp_file.unlink(missing_ok=True)

    dispatched = None
    if start_print:
        try:
            cmd_payload = build_project_file_command(
                remote_filename=up_res["remote_filename"],
                remote_dir="/cache",
                sequence_id="0",
                plate_index=plate_index,
                ams_mapping=auto_mapping,
                loaded_global_trays=_loaded_global_trays_from_hub(),
                use_ams=use_ams,
                bed_leveling=bed_leveling,
                flow_cali=flow_cali,
                vibration_cali=vibration_cali,
                timelapse=timelapse,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await _check_dispatch(row)
        ok = await hub.send_project_file(cmd_payload)
        if not ok:
            raise HTTPException(status_code=503, detail="Uploaded to SD card, but MQTT project_file dispatch failed.")
        dispatched = cmd_payload["print"]

    return {"ok": True, "uploaded": up_res, "started": bool(start_print), "dispatched": dispatched}


@router.post("/api/lan/sdcard/print-wizard-token")
async def send_wizard_token_to_lan_printer(payload: WizardTokenLanPrintRequest):
    """1-click Direct LAN upload (& optional immediate start) of a G-code Studio Wizard patched `.3mf`."""
    resolved = resolve_wizard_download_token(payload.download_token)
    if not resolved:
        raise HTTPException(status_code=404, detail="Patched .3mf token expired — apply G-code Wizard again.")
    local_path, out_filename = resolved

    if payload.start_print:
        await _check_sliced_plate(local_path, payload.plate_index)
    row = await _checked_printer(payload.expected_printer_id, payload.expected_serial)
    ip, code, model = await _require_ftps_credentials(row)
    if payload.start_print:
        await _check_dispatch(row)

    try:
        up_res = await ftps_upload_file(
            ip, code, local_path, remote_filename=out_filename, remote_dir="/cache", model=model
        )
        from ..services import repeat_plate
        await repeat_plate.remember(row["id"], up_res["remote_filename"], local_path, payload.plate_index)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"FTPS upload to printer SD card failed: {exc}") from exc

    dispatched = None
    if payload.start_print:
        eff_mapping = payload.ams_mapping
        if not eff_mapping and payload.use_ams:
            eff_mapping = _auto_resolve_ams_mapping_for_3mf(local_path, payload.plate_index)
        try:
            cmd_payload = build_project_file_command(
                remote_filename=up_res["remote_filename"],
                remote_dir="/cache",
                sequence_id="0",
                plate_index=payload.plate_index,
                ams_mapping=eff_mapping,
                loaded_global_trays=_loaded_global_trays_from_hub(),
                use_ams=payload.use_ams,
                bed_leveling=payload.bed_leveling,
                flow_cali=payload.flow_cali,
                vibration_cali=payload.vibration_cali,
                timelapse=payload.timelapse,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await _check_dispatch(row)
        ok = await hub.send_project_file(cmd_payload)
        if not ok:
            raise HTTPException(status_code=503, detail="Uploaded to SD card, but MQTT project_file dispatch failed.")
        dispatched = cmd_payload["print"]

    return {"ok": True, "uploaded": up_res, "started": bool(payload.start_print), "dispatched": dispatched}
