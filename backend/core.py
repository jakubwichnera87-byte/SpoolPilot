"""Shared core state, serializers, schemas, and domain helpers for SpoolPilot."""

from __future__ import annotations

import sys

from . import pi_server
from .stock_rules import material_reserves, stored_reserves

APP_VERSION = "20.0.18"

_CORS_ORIGIN_REGEX = (
    r"^https?://("
    r"localhost|127\.\d{1,3}\.\d{1,3}\.\d{1,3}|\[::1\]"
    r"|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
    r"|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}"
    r"|[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net"
    r"|[a-z0-9-]+\.local"
    r")(:\d{1,5})?$"
)


def _get_app_version() -> str:
    main_mod = sys.modules.get("backend.main")
    app_obj = getattr(main_mod, "app", None)
    return str(getattr(app_obj, "version", APP_VERSION) or APP_VERSION)


import asyncio

import csv

import hashlib

import html

import io

import json

import hmac

import logging

import math

import os

import re

import sqlite3

import time

import uuid

from contextlib import asynccontextmanager

from datetime import datetime, timedelta, timezone

from pathlib import Path

from typing import Any

import httpx

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect

from fastapi.exceptions import RequestValidationError

from fastapi.middleware.cors import CORSMiddleware

from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse

from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from .updater import (
    _is_temp_data_dir,
    check_for_updates,
    get_installed_build_info,
    get_updater_status,
    install_windows_update,
    normalize_channel,
)

from .backup_sync import (
    _is_isolated_temp_runtime,
    detect_cloud_and_local_targets,
    get_allowed_reveal_roots,
    get_default_exports_dir,
    is_path_within_allowed_roots,
    list_existing_backups,
    restore_backup_from_bytes_or_path,
    reveal_path_in_windows_explorer,
    run_backup_now,
)

from .bambu_cloud import (
    EXTERNAL_AMS_ID,
    EXTERNAL_SLOT_ID,
    clear_cloud_session_expired,
    color_distance,
    fetch_cloud_breakdown_for_print,
    get_bound_devices,
    get_cloud_slicer_settings,
    get_last_filament_manager_sync_info,
    get_last_sync_info,
    hex6,
    login_request,
    mark_cloud_session_expired,
    normalize_rgba,
    parse_iso,
    sync_cloud_filament_manager,
    sync_cloud_tasks,
    validate_and_get_uid,
    verify_email_code,
    verify_totp_code,
)

from .bambu_hardware import (
    AMS_TYPES,
    EXTERNAL_AMS_ID_2,
    PRINTER_MODELS,
    SUPPORTED_LANGUAGES,
    build_slot_definitions,
    detect_model_from_cloud_device,
    format_slot_label,
    get_default_maintenance_items,
    get_printer_spec,
)

from .burn_rate import enrich_spools_with_burn_rate

from .gcode_analysis import (
    apply_filament_loss_factor,
    build_filament_accounting_breakdown,
    classify_runout_risk,
    compute_density_ratio,
    compute_density_ratio_with_meta,
    compute_drift_margin_g,
    compute_segmented_used_g,
    compute_self_calibrated_waste_pct,
    default_density_for_material,
    normalize_material_cal_key,
    resolve_effective_waste_pct,
    update_material_waste_factors,
)

from .services.active_feed import save_feed
from .db import (
    BASE_DIR,
    DB_PATH,
    LIBRARY_DIR,
    PHOTOS_DIR,
    TEMP_DIR,
    THUMBNAILS_DIR,
    ensure_dirs,
    format_spool_display_name,
    format_spool_filament_label,
    get_all_settings,
    get_data_dir,
    get_db,
    get_db_path,
    get_setting,
    init_db,
    set_setting,
)

from .drivers import (
    create_printer_driver,
    get_driver_badge,
    normalize_driver_type,
)

from .importer import DEFAULT_BAMBUDDY_DATA_DIR, import_from_bambuddy

from .notifier import (
    _parse_dt as _parse_drying_dt,
    check_daily_drying_reminders,
    check_daily_maintenance_reminders,
    emit_notification,
    evaluate_spool_drying,
    get_average_energy_rate,
    get_effective_energy_rate,
    get_material_drying_preset,
)

from .printer_hub import PrinterHub, plan_slots_to_trays

from .printer_presets import (
    PRINTER_PRESETS,
    get_printer_preset_by_id,
    get_printer_preset_by_model,
)

from .net_utils import (
    FX_RATES_FROM_PLN,
    convert_pln,
    get_local_lan_ip,
    get_tailscale_ip,
    make_qr_data_uri,
    make_qr_png_bytes,
    render_mobile_pair_landing_page,
)

logger = logging.getLogger(__name__)

FRONTEND_DIR = BASE_DIR / "frontend"

hub = PrinterHub()

async def _cloud_and_reminders_loop(stop_ev: asyncio.Event) -> None:
    await asyncio.sleep(8.0)
    last_reminder_check = 0.0
    last_cloud_fm_mono = 0.0
    last_bkp_fail_mono = 0.0
    while not stop_ev.is_set():
        interval = 60
        try:
            conn = await get_db()
            try:
                settings = await get_all_settings(conn)
                enabled = (settings.get("cloud_sync_enabled") or "true").lower() == "true"
                interval = max(20, _int_set(settings, "cloud_sync_interval_sec", 60))
                has_token = bool(settings.get("bambu_cloud_token"))
                backup_auto = (settings.get("backup_auto_enabled") or "true").lower() == "true"
                backup_interval_h = max(1.0, _float_set(settings, "backup_interval_hours", 24.0))
                last_bkp_iso = settings.get("last_backup_at") or ""
            finally:
                await conn.close()

            if enabled and has_token:
                await sync_cloud_tasks(
                    broadcast_cb=lambda: hub.broadcast("refresh"),
                    running_cb=hub.accept_cloud_tasks,
                )

            now_m = asyncio.get_running_loop().time()
            if enabled and has_token and (last_cloud_fm_mono == 0.0 or now_m - last_cloud_fm_mono >= 180.0):
                last_cloud_fm_mono = now_m
                try:
                    fm_res = await sync_cloud_filament_manager(force=False)
                    if fm_res.get("imported", 0) > 0:
                        await hub.broadcast("refresh")
                except Exception as exc:
                    logger.debug("Periodic Cloud Filament Manager sync error: %s", exc)

            if backup_auto:
                dt_bkp = parse_iso(last_bkp_iso)
                due_bkp = dt_bkp is None or ((datetime.now(timezone.utc) - dt_bkp).total_seconds() >= backup_interval_h * 3600.0)
                # After a failure (disk full, DB locked, folder gone) retry every 30 min, not on every 60 s loop tick.
                if due_bkp and (last_bkp_fail_mono == 0.0 or now_m - last_bkp_fail_mono >= 1800.0):
                    try:
                        await run_backup_now()
                        last_bkp_fail_mono = 0.0
                    except Exception as exc:
                        last_bkp_fail_mono = now_m
                        logger.warning("Scheduled auto-backup error: %s", exc)

            if now_m - last_reminder_check > 1800.0:
                last_reminder_check = now_m
                await check_daily_drying_reminders(broadcast_ws_cb=hub.broadcast_raw)
                await check_daily_maintenance_reminders(broadcast_ws_cb=hub.broadcast_raw)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Background cloud/reminders loop error: %s", exc)

        try:
            await asyncio.wait_for(stop_ev.wait(), timeout=float(interval))
        except asyncio.TimeoutError:
            pass

async def _read_upload_capped(
    upload: UploadFile,
    max_bytes: int,
    *,
    status_code: int = 400,
    detail: str | None = None,
) -> bytes:
    """Read an UploadFile in chunks without exceeding max_bytes in memory."""
    chunks: list[bytes] = []
    total = 0
    chunk_size = 1024 * 1024
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status_code,
                detail=detail or f"File too large (max {max(1, max_bytes // (1024 * 1024))} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)

_BACKGROUND_TASKS: set[asyncio.Task[Any]] = set()

def _track_bg_task(coro: Any, name: str) -> asyncio.Task[Any]:
    t = asyncio.create_task(coro, name=name)
    _BACKGROUND_TASKS.add(t)
    t.add_done_callback(_BACKGROUND_TASKS.discard)
    return t

@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_dirs()
    await init_db()

    from . import debug_logger as _dbg_log
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT COUNT(*) AS cnt FROM color_catalog")
        cc_cnt = int((await cur.fetchone())["cnt"] or 0)
        dbg_raw = await get_setting(conn, "debug_logging", "false")
    finally:
        await conn.close()

    _dbg_log.install_debug_logging(
        enabled=str(dbg_raw or "").strip().lower() in ("1", "true", "yes", "on")
    )
    logger.info("SpoolPilot v%s started (debug_logging=%s)", _app.version, _dbg_log.is_debug_logging_enabled())

    bambuddy_dir = getattr(sys.modules.get("backend.main"), "DEFAULT_BAMBUDDY_DATA_DIR", DEFAULT_BAMBUDDY_DATA_DIR)
    if cc_cnt == 0 and (bambuddy_dir / "bambuddy.db").is_file():
        logger.info("Importing / enriching catalogs, maintenance, and metadata from Bambuddy...")
        await import_from_bambuddy()

    stop_ev = asyncio.Event()
    await hub.start()
    sync_task = asyncio.create_task(_cloud_and_reminders_loop(stop_ev), name="cloud-sync-loop")
    try:
        yield
    finally:
        stop_ev.set()
        sync_task.cancel()
        bg_snapshot = [t for t in list(_BACKGROUND_TASKS) if not t.done()]
        for bt in bg_snapshot:
            bt.cancel()
        await asyncio.gather(sync_task, *bg_snapshot, return_exceptions=True)
        await hub.stop()

def _core_weight_or_default(raw: Any) -> float:
    """Empty-spool (core) weight; an explicit 0 g (refill / tared scale) is valid and must not become 250 g."""
    if raw is None or raw == "":
        return 250.0
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return 250.0
    return val if math.isfinite(val) and val >= 0 else 250.0

def _sanitize_json_obj(obj: Any) -> Any:
    if isinstance(obj, float):
        return str(obj) if not math.isfinite(obj) else obj
    if isinstance(obj, dict):
        return {k: _sanitize_json_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json_obj(v) for v in obj]
    if isinstance(obj, BaseException):
        return str(obj)
    return obj

ensure_dirs()

THUMBNAILS_DIR.mkdir(parents=True, exist_ok=True)

PHOTOS_DIR.mkdir(parents=True, exist_ok=True)

def _resolve_media_file(subdir: str, filename: str, fallback_dir: Path) -> Path:
    raw = (filename or "").strip().lstrip("/\\")
    if not raw or "\x00" in raw:
        raise HTTPException(status_code=404, detail="File not found")
    for base in (get_data_dir() / subdir, fallback_dir):
        try:
            root = base.resolve()
            cand = (root / raw).resolve()
            if (cand == root or root in cand.parents) and cand.is_file():
                return cand
        except Exception:
            continue
    raise HTTPException(status_code=404, detail="File not found")

def _check_finite_float(v: float | None, lo: float, hi: float, name: str) -> float | None:
    if v is None:
        return None
    if isinstance(v, bool):
        raise ValueError(f"{name} must be a finite number")
    fv = float(v)
    if not math.isfinite(fv):
        raise ValueError(f"{name} must be a finite number")
    if fv < lo or fv > hi:
        raise ValueError(f"{name} must be between {lo} and {hi}")
    return fv

def _check_int_bounds(v: int | float | None, lo: int, hi: int, name: str) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool):
        raise ValueError(f"{name} must be a finite integer")
    if isinstance(v, float) and not math.isfinite(v):
        raise ValueError(f"{name} must be a finite integer")
    iv = int(v)
    if iv < lo or iv > hi:
        raise ValueError(f"{name} must be between {lo} and {hi}")
    return iv

class SpoolCreate(BaseModel):
    brand: str = "Bambu Lab"
    material: str = "PLA"
    subtype: str = ""
    color_name: str = ""
    color_hex: str | None = None
    hex: str | None = None
    rgba: str | None = None
    label_weight: float = 1000.0
    core_weight: float = 250.0
    remaining_grams: float | None = None
    remaining_g: float | None = None
    weight_used: float = 0.0
    cost_per_kg: float | None = None
    dry_interval_days: int | None = None
    notes: str | None = None
    cloud_spool_id: int | None = None
    spoolman_id: int | None = None
    client_uuid: str | None = None
    ean_barcode: str | None = None
    storage_location: str | None = Field(default=None, max_length=120)
    nozzle_temp_min: int | None = None
    nozzle_temp_max: int | None = None
    nozzle_temp: int | None = None
    bed_temp: int | None = None
    flow_ratio: float | None = None
    pa_k: float | None = None
    diameter_mm: float | None = None
    density_g_cm3: float | None = None
    new_full_gross_g: float | None = None
    is_refill: bool | None = None
    tray_uuid: str | None = None
    tag_uid: str | None = None
    is_rfid: bool | None = None

    @field_validator("label_weight")
    @classmethod
    def _val_label_weight(cls, v: float) -> float:
        return float(_check_finite_float(v, 1.0, 50000.0, "label_weight"))

    @field_validator("core_weight")
    @classmethod
    def _val_core_weight(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 10000.0, "core_weight"))

    @field_validator("weight_used")
    @classmethod
    def _val_weight_used(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 50000.0, "weight_used"))

    @field_validator("remaining_grams", "remaining_g")
    @classmethod
    def _val_remaining(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 50000.0, "remaining_g")

    @field_validator("cost_per_kg")
    @classmethod
    def _val_cost(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100000.0, "cost_per_kg")

    @field_validator("dry_interval_days")
    @classmethod
    def _val_dry_days(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 0, 365, "dry_interval_days")

    @field_validator("flow_ratio")
    @classmethod
    def _val_flow_ratio(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.50, 1.50, "flow_ratio")

    @field_validator("pa_k")
    @classmethod
    def _val_pa_k(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 2.0, "pa_k")

    @field_validator("nozzle_temp")
    @classmethod
    def _val_nozzle_temp(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 150, 500, "nozzle_temp")

    @field_validator("bed_temp")
    @classmethod
    def _val_bed_temp(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 0, 200, "bed_temp")

    @field_validator("nozzle_temp_min", "nozzle_temp_max")
    @classmethod
    def _val_nozzle_temp_bounds(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 0, 500, "nozzle_temp_range")

    @field_validator("diameter_mm")
    @classmethod
    def _val_diameter_mm(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 1.0, 3.5, "diameter_mm")

    @field_validator("density_g_cm3")
    @classmethod
    def _val_density_g_cm3(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.6, 3.0, "density_g_cm3")

    @field_validator("new_full_gross_g")
    @classmethod
    def _val_new_full_gross_g(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 50.0, 50000.0, "new_full_gross_g")

class SpoolUpdate(BaseModel):
    brand: str | None = None
    material: str | None = None
    subtype: str | None = None
    color_name: str | None = None
    color_hex: str | None = None
    hex: str | None = None
    rgba: str | None = None
    label_weight: float | None = None
    core_weight: float | None = None
    weight_used: float | None = None
    remaining_grams: float | None = None
    remaining_g: float | None = None
    cost_per_kg: float | None = None
    clear_custom_cost: bool = False
    dry_interval_days: float | None = None
    clear_custom_dry_interval: bool = False
    notes: str | None = None
    archived: int | None = None
    ean_barcode: str | None = None
    storage_location: str | None = Field(default=None, max_length=120)
    nozzle_temp_min: int | None = None
    nozzle_temp_max: int | None = None
    nozzle_temp: int | None = None
    bed_temp: int | None = None
    flow_ratio: float | None = None
    is_refill: bool | None = None
    pa_k: float | None = None
    clear_calibration: bool = False
    diameter_mm: float | None = None
    density_g_cm3: float | None = None
    expected_updated_at: str | None = None
    expected_fields: dict[str, str | float | bool | None] | None = Field(default=None, max_length=24)

    @field_validator("label_weight")
    @classmethod
    def _val_label_weight(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 1.0, 50000.0, "label_weight")

    @field_validator("core_weight")
    @classmethod
    def _val_core_weight(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 10000.0, "core_weight")

    @field_validator("weight_used", "remaining_grams", "remaining_g")
    @classmethod
    def _val_weights(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 50000.0, "weight")

    @field_validator("cost_per_kg")
    @classmethod
    def _val_cost(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100000.0, "cost_per_kg")

    @field_validator("dry_interval_days")
    @classmethod
    def _val_dry_days(cls, v: float | None) -> float | None:
        if v is None:
            return None
        return float(_check_int_bounds(v, 0, 365, "dry_interval_days"))

    @field_validator("flow_ratio")
    @classmethod
    def _val_flow_ratio(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.50, 1.50, "flow_ratio")

    @field_validator("pa_k")
    @classmethod
    def _val_pa_k(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 2.0, "pa_k")

    @field_validator("nozzle_temp")
    @classmethod
    def _val_nozzle_temp(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 150, 500, "nozzle_temp")

    @field_validator("bed_temp")
    @classmethod
    def _val_bed_temp(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 0, 200, "bed_temp")

    @field_validator("nozzle_temp_min", "nozzle_temp_max")
    @classmethod
    def _val_nozzle_temp_bounds(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 0, 500, "nozzle_temp_range")

    @field_validator("diameter_mm")
    @classmethod
    def _val_diameter_mm(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 1.0, 3.5, "diameter_mm")

    @field_validator("density_g_cm3")
    @classmethod
    def _val_density_g_cm3(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.6, 3.0, "density_g_cm3")

class _MeasurementRequest(BaseModel):
    op_id: str | None = Field(default=None, max_length=160)
    expected_weight_used: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    expected_label_weight: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    expected_core_weight: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class SpoolCalibrateTareRequest(_MeasurementRequest):
    new_full_gross_g: float
    label_weight_g: float | None = None
    reset_used_to_zero: bool = True

    @field_validator("new_full_gross_g")
    @classmethod
    def _val_gross(cls, v: float) -> float:
        return float(_check_finite_float(v, 50.0, 50000.0, "new_full_gross_g"))

    @field_validator("label_weight_g")
    @classmethod
    def _val_lbl(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 50.0, 50000.0, "label_weight_g")

class SpoolWeighRequest(_MeasurementRequest):
    gross_weight_g: float | None = None
    remaining_filament_g: float | None = None
    core_weight_g: float | None = None

    @field_validator("gross_weight_g", "remaining_filament_g")
    @classmethod
    def _val_weigh_grams(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 50000.0, "weight_g")

    @field_validator("core_weight_g")
    @classmethod
    def _val_core_weight(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 10000.0, "core_weight_g")

class SpoolDryRequest(BaseModel):
    duration_hours: float
    temp_c: int | None = None
    dried_at: str | None = None
    dry_interval_days: int | None = None
    notes: str | None = None

    @field_validator("duration_hours")
    @classmethod
    def _val_duration(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.1, 72.0, "duration_hours"))

    @field_validator("temp_c")
    @classmethod
    def _val_temp(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 30, 150, "temp_c")

    @field_validator("dry_interval_days")
    @classmethod
    def _val_dry_days(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 0, 365, "dry_interval_days")

class SpoolDryerStartRequest(BaseModel):
    duration_hours: float | None = None
    temp_c: int | None = None
    target_temp_c: int | None = None
    started_at: str | None = None
    drying_until: str | None = None
    client_uuid: str | None = None
    cloud_spool_id: int | None = None
    notes: str | None = None

    @field_validator("duration_hours")
    @classmethod
    def _val_duration(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.25, 72.0, "duration_hours")

    @field_validator("temp_c", "target_temp_c")
    @classmethod
    def _val_temp(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 30, 150, "temp_c")

class SpoolDryerStopRequest(BaseModel):
    complete: bool = True
    notes: str | None = None
    completed_at: str | None = None
    client_uuid: str | None = None
    cloud_spool_id: int | None = None

class SpoolSnoozeDryingRequest(BaseModel):
    days: int = 3
    disable_permanently: bool = False
    requested_at: datetime | None = None

    @field_validator("days")
    @classmethod
    def _val_days(cls, v: int) -> int:
        return int(_check_int_bounds(v, 1, 3650, "days"))

class SlotAssignRequest(BaseModel):
    expected_owner_id: int | None = None
    ams_id: int
    slot_id: int
    spool_id: int
    link_tag: str = ""
    link_uuid: str = ""
    manual_lock: bool = True
    dryer_feed: bool | None = None
    printer_id: int | None = None

class SlotUnassignRequest(BaseModel):
    ams_id: int
    slot_id: int
    printer_id: int | None = None

class BedCooldownWatchRequest(BaseModel):
    arm: bool = True
    active_fan: bool | None = None
    target_c: float | None = None
    persist_default: bool = True

    @field_validator("target_c")
    @classmethod
    def _val_watch_target_c(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 15.0, 80.0, "target_c")

class PrinterLightRequest(BaseModel):
    on: bool

class PrinterSpeedRequest(BaseModel):
    level: int

class PrinterActionRequest(BaseModel):
    action: str  # "pause", "resume", "stop"

class PrintNoteRequest(BaseModel):
    note: str = Field(min_length=1, max_length=4000)
    op_id: str = Field(min_length=1, max_length=160)
    title: str | None = None


class PrintPatchRequest(BaseModel):
    is_favorite: bool | None = None
    notes: str | None = None
    makerworld_url: str | None = None
    title: str | None = None
    purge_grams: float | None = None
    status: str | None = None
    filament_grams: float | None = None
    photo_base64: str | None = None
    photo_file: str | None = None

    @field_validator("purge_grams")
    @classmethod
    def _val_purge_grams(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 50000.0, "purge_grams")

    @field_validator("filament_grams")
    @classmethod
    def _val_patch_fil_grams(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 500000.0, "filament_grams")

    @field_validator("makerworld_url")
    @classmethod
    def _val_makerworld_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if s and not s.lower().startswith(("http://", "https://")):
            raise ValueError("makerworld_url must start with http:// or https://")
        return s

class MaintenancePerformRequest(BaseModel):
    notes: str | None = None
    op_id: str | None = Field(default=None, max_length=160)

class MaintenanceCreateRequest(BaseModel):
    name: str
    op_id: str | None = Field(default=None, max_length=160)
    current_hours: float | None = Field(default=None, ge=0, le=10000000)
    description: str = ""
    interval_hours: float = 50.0
    icon: str = "🔧"
    printer_id: int | None = None

    @field_validator("interval_hours")
    @classmethod
    def _val_interval_hours(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.1, 100000.0, "interval_hours"))

class PrinterHoursOffsetRequest(BaseModel):
    print_hours_offset: float
    printer_id: int | None = None

    @field_validator("print_hours_offset")
    @classmethod
    def _val_hours_offset(cls, v: float) -> float:
        return float(_check_finite_float(v, -100000.0, 500000.0, "print_hours_offset"))

class PrinterConfigUpdate(BaseModel):
    lan_only: bool | None = None
    clear_lan: bool = False
    expected_serial: str | None = None
    name: str | None = None
    brand: str | None = None
    driver_type: str | None = None
    ip_address: str | None = None
    port: int | None = None
    api_key: str | None = None
    camera_url: str | None = None
    access_code: str | None = None
    serial_number: str | None = None
    model: str | None = None
    bed_x: int | None = None
    bed_y: int | None = None
    bed_z: int | None = None
    avg_watts: int | None = None
    mounted_spool_id: int | None = None
    ams_type: str | None = None
    ams_count: int | None = None
    ht_count: int | None = None

class PrinterCreatePayload(BaseModel):
    lan_only: bool | None = None
    preset_id: str = ""
    name: str = ""
    brand: str = ""
    driver_type: str = ""
    serial_number: str = ""
    ip_address: str = ""
    port: int = 0
    api_key: str = ""
    camera_url: str = ""
    access_code: str = ""
    model: str = "A1 Mini"
    bed_x: int = 0
    bed_y: int = 0
    bed_z: int = 0
    avg_watts: int = 0
    mounted_spool_id: int | None = None
    ams_type: str | None = None
    ams_count: int = 1
    ht_count: int = 0
    print_hours_offset: float = 0.0
    set_active: bool = True
    activate: bool | None = None

    @field_validator("print_hours_offset")
    @classmethod
    def _val_create_hours_offset(cls, v: float) -> float:
        return float(_check_finite_float(v, -100000.0, 500000.0, "print_hours_offset"))

class PrinterTestConnectionPayload(BaseModel):
    printer_id: int | None = None
    driver_type: str = ""
    ip_address: str = ""
    port: int = 0
    api_key: str = ""
    access_code: str = ""
    serial_number: str = ""
    camera_url: str = ""
    model: str = ""

class MountSpoolPayload(BaseModel):
    spool_id: int | None = None
    printer_id: int | None = None

class CloudLoginPayload(BaseModel):
    email: str
    password: str
    region: str = "global"

class CloudVerifyPayload(BaseModel):
    email: str = ""
    code: str
    tfa_key: str = ""
    mode: str = "email"
    region: str = "global"

class CloudTokenPayload(BaseModel):
    token: str
    email: str = ""
    region: str = "global"

def _bool_set(settings: dict[str, Any], key: str, default: bool = True) -> bool:
    val = settings.get(key)
    if val is None:
        return default
    return str(val).lower() == "true"

def _parse_json_dict_setting(settings: dict[str, Any], key: str) -> dict[str, Any]:
    raw = settings.get(key)
    if isinstance(raw, dict):
        return raw
    if not raw or not isinstance(raw, str):
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}

def _float_set(settings: dict[str, Any], key: str, default: float) -> float:
    raw = settings.get(key)
    if raw is None or raw == "" or isinstance(raw, bool):
        return default
    try:
        fv = float(raw)
        return fv if math.isfinite(fv) else default
    except (ValueError, TypeError):
        return default

def _int_set(settings: dict[str, Any], key: str, default: int) -> int:
    raw = settings.get(key)
    if raw is None or raw == "" or isinstance(raw, bool):
        return default
    try:
        fv = float(raw)
        return int(fv) if math.isfinite(fv) else default
    except (ValueError, TypeError):
        return default

def _compute_printer_total_hours(printer_row: Any) -> float:
    if not printer_row:
        return 0.0
    offset = float(printer_row["print_hours_offset"] or 0.0)
    runtime_s = float(printer_row["runtime_seconds"] or 0.0)
    return round(offset + (runtime_s / 3600.0), 2)

def _serialize_printer_row(printer_row: Any, due_maint_count: int = 0) -> dict[str, Any]:
    if not printer_row:
        spec = dict(get_printer_spec("A1 Mini"))
        spec["driver_type"] = "bambu"
        spec["support_badge"] = "Verified"
        spec["brand"] = "Bambu Lab"
        return {
            "id": None,
            "name": "Bambu Lab A1 Mini",
            "brand": "Bambu Lab",
            "driver_type": "bambu",
            "support_badge": "Verified",
            "serial_number": "",
            "ip_address": "",
            "port": 8883,
            "api_key_set": False,
            "camera_url": "",
            "access_code": "",
            "model": "A1 Mini",
            "bed_x": 180,
            "bed_y": 180,
            "bed_z": 180,
            "avg_watts": 95,
            "mounted_spool_id": None,
            "supports_ams": True,
            "ams_type": "ams_lite",
            "ams_count": 1,
            "ht_count": 0,
            "is_active": True,
            "print_hours_offset": 0.0,
            "runtime_seconds": 0,
            "total_motogodziny": 0.0,
            "motogodziny": 0.0,
            "due_maintenance_count": 0,
            "spec": spec,
        }
    keys = printer_row.keys() if hasattr(printer_row, "keys") else printer_row
    drv_type = normalize_driver_type(printer_row["driver_type"] if ("driver_type" in keys and printer_row["driver_type"]) else "bambu")
    badge = get_driver_badge(drv_type)
    raw_model = str(printer_row["model"] if ("model" in keys and printer_row["model"]) else ("A1 Mini" if drv_type == "bambu" else "Klipper")).strip()
    preset = get_printer_preset_by_model(raw_model)

    if drv_type == "bambu":
        spec = dict(get_printer_spec(raw_model))
        model_name = spec["model"]
        brand = str((printer_row["brand"] if "brand" in keys else "") or "Bambu Lab").strip() or "Bambu Lab"
    else:
        base_spec = dict(get_printer_spec("A1 Mini"))
        model_name = preset["name"] if preset else raw_model
        brand = str((printer_row["brand"] if "brand" in keys else "") or (preset["brand"] if preset else drv_type.title())).strip()
        spec = {
            **base_spec,
            "model": model_name,
            "full_name": model_name,
            "series": brand,
            "default_ams_type": "none",
            "supported_ams": ["none"],
            "max_ams_units": 0,
            "max_ht_units": 0,
            "enclosed": False,
            "chamber_sensor": False,
            "chamber_heater": False,
            "dual_nozzle": False,
            "camera_protocol": "http",
        }

    bx = int((printer_row["bed_x"] if ("bed_x" in keys and printer_row["bed_x"]) else 0) or (preset["bed_x"] if preset else 0) or spec.get("bed_x") or 220)
    by = int((printer_row["bed_y"] if ("bed_y" in keys and printer_row["bed_y"]) else 0) or (preset["bed_y"] if preset else 0) or spec.get("bed_y") or 220)
    bz = int((printer_row["bed_z"] if ("bed_z" in keys and printer_row["bed_z"]) else 0) or (preset["bed_z"] if preset else 0) or spec.get("bed_z") or 250)
    watts = int((printer_row["avg_watts"] if ("avg_watts" in keys and printer_row["avg_watts"]) else 0) or (preset["avg_watts"] if preset else 0) or spec.get("avg_watts") or 120)
    vol_label = f"{bx}³ mm" if (bx == by == bz) else f"{bx}×{by}×{bz} mm"
    spec["bed_x"] = bx
    spec["bed_y"] = by
    spec["bed_z"] = bz
    spec["bed_dims_mm"] = [bx, by, bz]
    spec["build_volume_label"] = vol_label
    spec["avg_watts"] = watts
    spec["driver_type"] = drv_type
    spec["support_badge"] = badge
    spec["brand"] = brand

    ams_type = (
        printer_row["ams_type"]
        if ("ams_type" in keys and printer_row["ams_type"])
        else ("none" if drv_type != "bambu" else spec.get("default_ams_type", "ams_lite"))
    )
    if drv_type != "bambu" or ams_type not in AMS_TYPES:
        ams_type = "none" if drv_type != "bambu" else spec.get("default_ams_type", "ams_lite")
    ams_count = int(printer_row["ams_count"]) if ("ams_count" in keys and printer_row["ams_count"] is not None) else (1 if drv_type == "bambu" else 0)
    ht_count = int(printer_row["ht_count"]) if ("ht_count" in keys and printer_row["ht_count"] is not None) else 0
    port_val = int(printer_row["port"] or 0) if ("port" in keys and printer_row["port"] is not None) else 0
    eff_port = port_val or (8883 if drv_type == "bambu" else (7125 if drv_type == "moonraker" else 80))
    api_key_str = str(printer_row["api_key"] or "").strip() if "api_key" in keys else ""
    cam_url = str(printer_row["camera_url"] or "").strip() if "camera_url" in keys else ""
    mounted_id = int(printer_row["mounted_spool_id"]) if ("mounted_spool_id" in keys and printer_row["mounted_spool_id"] is not None) else None
    total_h = _compute_printer_total_hours(printer_row)
    return {
        "id": int(printer_row["id"]),
        "name": printer_row["name"] or (f"Bambu Lab {model_name}" if drv_type == "bambu" else model_name),
        "brand": brand,
        "driver_type": drv_type,
        "support_badge": badge,
        "serial_number": printer_row["serial_number"] or "",
        "lan_only": bool(printer_row["lan_only"]) if "lan_only" in keys and printer_row["lan_only"] is not None else None,
        "ip_address": printer_row["ip_address"] or "",
        "port": eff_port,
        "api_key_set": bool(api_key_str),
        "camera_url": cam_url,
        "access_code": printer_row["access_code"] or "",
        "model": model_name,
        "bed_x": bx,
        "bed_y": by,
        "bed_z": bz,
        "avg_watts": watts,
        "mounted_spool_id": mounted_id,
        "supports_ams": bool(drv_type == "bambu" and ams_type != "none"),
        "ams_type": ams_type,
        "ams_count": ams_count,
        "ht_count": ht_count,
        "is_active": bool(printer_row["is_active"]) if "is_active" in keys else True,
        "print_hours_offset": round(float(printer_row["print_hours_offset"] or 0.0), 2),
        "runtime_seconds": int(printer_row["runtime_seconds"] or 0),
        "total_motogodziny": total_h,
        "motogodziny": total_h,
        "due_maintenance_count": due_maint_count,
        "spec": spec,
    }

async def _load_all_printers_serialized(conn: Any) -> list[dict[str, Any]]:
    cur_all = await conn.execute("SELECT * FROM printers ORDER BY is_active DESC, id ASC")
    rows = await cur_all.fetchall()
    if not rows:
        return []
    cur_m = await conn.execute("SELECT * FROM maintenance_items WHERE enabled = 1")
    maint_by_pid: dict[int, list[Any]] = {}
    for mr in await cur_m.fetchall():
        maint_by_pid.setdefault(int(mr["printer_id"]), []).append(mr)

    out: list[dict[str, Any]] = []
    for pr in rows:
        pid = int(pr["id"])
        total_h = _compute_printer_total_hours(pr)
        due_cnt = sum(
            1 for mr in maint_by_pid.get(pid, []) if _serialize_maintenance_item(mr, total_h)["status"] == "due"
        )
        out.append(_serialize_printer_row(pr, due_maint_count=due_cnt))
    return out

async def _seed_default_maintenance_if_empty(
    conn: Any, printer_id: int, model: str, current_hours: float = 0.0, lang: str = ""
) -> int:
    cur = await conn.execute("SELECT COUNT(*) AS cnt FROM maintenance_items WHERE printer_id = ?", (printer_id,))
    cnt = int((await cur.fetchone())["cnt"] or 0)
    if cnt > 0:
        return 0
    eff_lang = lang or (await get_setting(conn, "language", "en") or "en")
    defaults = get_default_maintenance_items(model, lang=eff_lang)
    for m_name, m_desc, m_hours, m_icon in defaults:
        await conn.execute(
            """
            INSERT INTO maintenance_items (printer_id, name, description, interval_hours, icon, enabled, last_performed_hours)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (printer_id, m_name, m_desc, float(m_hours), m_icon, round(max(0.0, current_hours), 2)),
        )
    return len(defaults)

def _hardware_catalog_dict() -> dict[str, Any]:
    return {
        "printers": PRINTER_MODELS,
        "presets": PRINTER_PRESETS,
        "ams_types": AMS_TYPES,
        "languages": SUPPORTED_LANGUAGES,
        "drivers": [
            {"id": "bambu", "name": "Bambu Lab LAN MQTT", "badge": "Verified", "default_port": 8883},
            {"id": "moonraker", "name": "Klipper / Moonraker REST", "badge": "Beta", "default_port": 7125},
            {"id": "prusalink", "name": "PrusaLink REST v1", "badge": "Beta", "default_port": 80},
            {"id": "octoprint", "name": "OctoPrint / Marlin REST", "badge": "Beta", "default_port": 80},
        ],
    }

def _serialize_maintenance_item(row: Any, current_hours: float, warn_before_hours: float = 5.0) -> dict[str, Any]:
    interval_h = max(1.0, float(row["interval_hours"] or 50.0))
    last_h = float(row["last_performed_hours"] or 0.0)
    since_h = round(max(0.0, current_hours - last_h), 1)
    rem_h = round(interval_h - since_h, 1)
    pct_worn = round(min(100.0, (since_h / interval_h) * 100.0), 1)
    warn_h = max(0.0, float(warn_before_hours or 0.0))
    is_soon = (warn_h > 0 and rem_h <= warn_h) or pct_worn >= 80.0
    status = "due" if rem_h <= 0 else ("soon" if is_soon else "ok")
    keys = row.keys() if hasattr(row, "keys") else ()
    name_val = row["name"] if ("name" in keys and row["name"]) else (row["title"] if "title" in keys else "")
    return {
        "id": int(row["id"]),
        "printer_id": int(row["printer_id"]) if "printer_id" in keys and row["printer_id"] is not None else None,
        "name": name_val,
        "title": name_val,
        "description": (row["description"] if "description" in keys else "") or "",
        "interval_hours": interval_h,
        "icon": (row["icon"] if "icon" in keys else None) or "🔧",
        "enabled": bool(row["enabled"]) if "enabled" in keys else True,
        "last_performed_at": row["last_performed_at"] if "last_performed_at" in keys else None,
        "last_performed_hours": round(last_h, 1),
        "current_hours": round(current_hours, 2),
        "hours_since": since_h,
        "hours_remaining": rem_h,
        "pct_worn": pct_worn,
        "status": status,
    }

def _serialize_spool(
    row: Any,
    default_cost_kg: float,
    assignments_by_spool: dict[int, list[dict[str, Any]]] | None = None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    label_w = float(row["label_weight"] or 1000.0)
    used_w = round(float(row["weight_used"] or 0.0), 2)
    core_w = _core_weight_or_default(row["core_weight"])
    theoretical_remaining_g = round(label_w - used_w, 1)
    remaining_g = round(max(0.0, theoretical_remaining_g), 1)
    pct_left = round(max(0.0, min(100.0, (remaining_g / max(label_w, 1.0)) * 100.0)), 1)
    eff_cost = float(row["cost_per_kg"]) if row["cost_per_kg"] is not None else default_cost_kg
    rgba = normalize_rgba(row["rgba"])
    sid = int(row["id"])
    assigned = (assignments_by_spool or {}).get(sid, [])
    in_ams = any(a.get("ams_id") not in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2) for a in assigned)
    drying_info = evaluate_spool_drying(row, settings, is_mounted_in_ams=in_ams)
    low_thresh = max(0.0, _float_set(settings or {}, "low_spool_threshold_g", 100.0))

    row_keys = set(row.keys())
    nozzle_temp_val = int(row["nozzle_temp"]) if ("nozzle_temp" in row_keys and row["nozzle_temp"] is not None) else None
    bed_temp_val = int(row["bed_temp"]) if ("bed_temp" in row_keys and row["bed_temp"] is not None) else None
    flow_ratio_val = round(float(row["flow_ratio"]), 3) if ("flow_ratio" in row_keys and row["flow_ratio"] is not None) else None
    pa_k_val = round(float(row["pa_k"]), 4) if ("pa_k" in row_keys and row["pa_k"] is not None) else None

    dryer_active_obj: dict[str, Any] | None = None
    if drying_info.get("is_drying"):
        dt_start = _parse_drying_dt(drying_info.get("drying_started_at"))
        dt_until = _parse_drying_dt(drying_info.get("drying_until"))
        if dt_start is not None and dt_until is not None and dt_until > dt_start:
            target_mins = max(1, int(round((dt_until - dt_start).total_seconds() / 60.0)))
        else:
            target_mins = max(1, int(round(float(drying_info.get("recommended_hours") or 4.0) * 60.0)))
        rem_sec = int(drying_info.get("drying_remaining_sec") or 0)
        rem_mins = max(0, int((rem_sec + 59) // 60)) if rem_sec > 0 else 0
        eff_temp = (
            drying_info.get("drying_target_temp")
            if drying_info.get("drying_target_temp") is not None
            else drying_info.get("recommended_temp_c") or 55
        )
        dryer_active_obj = {
            "started_at": drying_info.get("drying_started_at"),
            "target_minutes": target_mins,
            "temp_c": int(eff_temp),
            "remaining_minutes": rem_mins,
        }

    days_since_d = drying_info.get("days_since_dried")
    interval_d = int(drying_info.get("interval_days") or 0)
    days_rem_d = (
        round(max(0.0, float(interval_d) - float(days_since_d)), 1)
        if (interval_d > 0 and days_since_d is not None)
        else None
    )
    raw_dry_status = str(drying_info.get("status") or "ok")
    if raw_dry_status == "due":
        dry_level = "overdue" if (days_since_d is not None and interval_d > 0 and float(days_since_d) > interval_d * 1.5) else "due"
    elif raw_dry_status == "soon":
        dry_level = "soon"
    else:
        dry_level = "ok"
    drying_status_obj = {
        "level": dry_level,
        "days_since_dried": days_since_d,
        "days_remaining": days_rem_d,
        "recommended_temp_c": int(drying_info.get("recommended_temp_c") or 55),
        "recommended_hours": float(drying_info.get("recommended_hours") or 6.0),
    }

    return {
        "id": sid,
        "brand": row["brand"] or "Bambu Lab",
        "material": row["material"] or "PLA",
        "subtype": row["subtype"] or "",
        "color_name": row["color_name"] or "",
        "rgba": rgba,
        "hex": hex6(rgba),
        "label_weight": label_w,
        "core_weight": core_w,
        "weight_used": used_w,
        "remaining_g": remaining_g,
        "theoretical_remaining_g": theoretical_remaining_g,
        "gross_estimate_g": round(remaining_g + core_w, 1),
        "pct_left": pct_left,
        "is_low_spool": (remaining_g <= low_thresh) if low_thresh > 0 else False,
        "cost_per_kg": float(row["cost_per_kg"]) if row["cost_per_kg"] is not None else None,
        "effective_cost_per_kg": eff_cost,
        "remaining_value_pln": round((remaining_g / 1000.0) * eff_cost, 2),
        "is_rfid": bool(row["is_rfid"]),
        "tag_uid": row["tag_uid"],
        "tray_uuid": row["tray_uuid"],
        "cloud_spool_id": int(row["cloud_spool_id"]) if ("cloud_spool_id" in row_keys and row["cloud_spool_id"] is not None) else None,
        "spoolman_id": int(row["spoolman_id"]) if ("spoolman_id" in row_keys and row["spoolman_id"] is not None) else None,
        "client_uuid": row["client_uuid"] if "client_uuid" in row_keys else None,
        "ean_barcode": (row["ean_barcode"] or "") if "ean_barcode" in row_keys else "",
        "storage_location": (row["storage_location"] or "") if "storage_location" in row_keys else "",
        "nozzle_temp_min": row["nozzle_temp_min"] if "nozzle_temp_min" in row_keys else None,
        "nozzle_temp_max": row["nozzle_temp_max"] if "nozzle_temp_max" in row_keys else None,
        "nozzle_temp": nozzle_temp_val,
        "nozzle_temp_opt": nozzle_temp_val,
        "bed_temp": bed_temp_val,
        "bed_temp_opt": bed_temp_val,
        "flow_ratio": flow_ratio_val,
        "pa_k": pa_k_val,
        "diameter_mm": float(row["diameter_mm"]) if ("diameter_mm" in row_keys and row["diameter_mm"] is not None) else 1.75,
        "density_g_cm3": round(float(row["density_g_cm3"]), 3) if ("density_g_cm3" in row_keys and row["density_g_cm3"] is not None) else None,
        "effective_density_g_cm3": round(
            float(row["density_g_cm3"])
            if ("density_g_cm3" in row_keys and row["density_g_cm3"] is not None and 0.6 <= float(row["density_g_cm3"]) <= 3.0)
            else default_density_for_material(row["material"] or "PLA", row["subtype"] or ""),
            3,
        ),
        "material_cal_key": normalize_material_cal_key(row["material"] or "PLA", row["subtype"] or ""),
        "updated_at": row["updated_at"] if "updated_at" in row_keys else None,
        "notes": row["notes"] or "",
        "archived": bool(row["archived"]),
        # Bambu "Refill" (filament only, goes on a reusable spool) vs a spool sold with its own plastic spool
        "is_refill": bool(row["is_refill"]) if "is_refill" in row_keys and row["is_refill"] is not None else False,
        "last_used_at": row["last_used_at"],
        "last_weighed_at": row["last_weighed_at"] if "last_weighed_at" in row_keys else None,
        "grams_used_since_last_weigh": round(
            float(row["grams_used_since_last_weigh"] or 0.0)
            if ("grams_used_since_last_weigh" in row_keys and (row["last_weighed_at"] or float(row["grams_used_since_last_weigh"] or 0.0) > 0.0))
            else used_w,
            1,
        ),
        "drift_margin_g": compute_drift_margin_g(
            float(row["grams_used_since_last_weigh"] or 0.0)
            if ("grams_used_since_last_weigh" in row_keys and (row["last_weighed_at"] or float(row["grams_used_since_last_weigh"] or 0.0) > 0.0))
            else used_w
        ),
        "assigned_slots": assigned,
        "last_dried_at": drying_info.get("last_dried_at"),
        "dry_interval_days": drying_info.get("custom_interval_days"),
        "created_at": row["created_at"] if "created_at" in row_keys else None,
        "drying_started_at": row["drying_started_at"] if "drying_started_at" in row_keys else None,
        "drying_until": row["drying_until"] if "drying_until" in row_keys else None,
        "drying_target_temp": int(row["drying_target_temp"]) if ("drying_target_temp" in row_keys and row["drying_target_temp"] is not None) else None,
        "drying_snoozed_until": row["drying_snoozed_until"] if "drying_snoozed_until" in row_keys else None,
        "dryer_active": dryer_active_obj,
        "drying_status": drying_status_obj,
        "drying": drying_info,
    }

def dryer_elapsed_hours(started_at: datetime, ended_at: datetime) -> float:
    # Preserve the selected minute across PC and mobile, including a 15 minute cycle.
    seconds = (ended_at - started_at).total_seconds()
    return round(max(1, min(72 * 3600, seconds)) / 3600, 5)


async def _auto_complete_expired_dryers(conn: Any) -> int:
    """Persist completion for any active spool dryer timers whose drying_until <= now UTC."""
    cur = await conn.execute(
        "SELECT id, material, drying_started_at, drying_until, drying_target_temp, last_dried_at FROM spools WHERE drying_until IS NOT NULL"
    )
    rows = await cur.fetchall()
    if not rows:
        return 0
    now = datetime.now(timezone.utc)
    completed_count = 0
    for r in rows:
        dt_until = _parse_drying_dt(r["drying_until"])
        if dt_until is None or dt_until > now:
            continue
        dt_started = _parse_drying_dt(r["drying_started_at"])
        preset = get_material_drying_preset(r["material"])
        if dt_started is not None and dt_until > dt_started:
            hrs = dryer_elapsed_hours(dt_started, dt_until)
        else:
            hrs = round(float(preset["hours"]), 1)
        temp_c = int(r["drying_target_temp"]) if r["drying_target_temp"] is not None else int(preset["temp_c"])
        dried_iso = dt_until.strftime("%Y-%m-%d %H:%M:%S")
        dt_prev = _parse_drying_dt(r["last_dried_at"])
        should_update_latest = dt_prev is None or dt_until >= dt_prev
        if should_update_latest:
            upd_cur = await conn.execute(
                """
                UPDATE spools
                SET last_dried_at = ?,
                    last_dried_hours = ?,
                    last_dried_temp = ?,
                    drying_started_at = NULL,
                    drying_until = NULL,
                    drying_target_temp = NULL,
                    drying_snoozed_until = NULL,
                    updated_at = datetime('now')
                WHERE id = ? AND drying_until = ? AND drying_started_at IS ?
                """,
                (dried_iso, hrs, temp_c, int(r["id"]), r["drying_until"], r["drying_started_at"]),
            )
        else:
            upd_cur = await conn.execute(
                """
                UPDATE spools
                SET drying_started_at = NULL,
                    drying_until = NULL,
                    drying_target_temp = NULL,
                    drying_snoozed_until = NULL,
                    updated_at = datetime('now')
                WHERE id = ? AND drying_until = ? AND drying_started_at IS ?
                """,
                (int(r["id"]), r["drying_until"], r["drying_started_at"]),
            )
        if upd_cur.rowcount == 1:
            await conn.execute(
                """
                INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c, notes)
                VALUES (?, ?, ?, ?, ?)
                """,
                (int(r["id"]), dried_iso, hrs, temp_c, "Auto-completed dryer timer"),
            )
            completed_count += 1
    if completed_count:
        await conn.commit()
    return completed_count

async def _compute_waste_summary(conn: Any, days: int = 0) -> dict[str, Any]:
    """Compute non-overlapping purge/flush + failed-print scrap waste metrics (zero-division safe)."""
    period_clause = ""
    period_params: tuple[Any, ...] = ()
    if days and int(days) > 0:
        period_clause = " AND COALESCE(completed_at, started_at, created_at) >= datetime('now', ?)"
        period_params = (f"-{int(days)} days",)
    cur = await conn.execute(
        f"""
        SELECT
            COALESCE(SUM(COALESCE(filament_grams, 0.0)), 0.0) AS total_filament_grams,
            COALESCE(SUM(COALESCE(purge_grams, 0.0)), 0.0) AS total_purge_grams,
            COALESCE(SUM(CASE
                WHEN status = 'completed'
                THEN MIN(COALESCE(filament_grams, 0.0), COALESCE(purge_grams, 0.0))
                ELSE 0.0
            END), 0.0) AS completed_purge_grams,
            COALESCE(SUM(CASE
                WHEN status IN ('failed', 'cancelled', 'aborted')
                THEN COALESCE(filament_grams, 0.0)
                ELSE 0.0
            END), 0.0) AS failed_scrap_grams,
            COALESCE(SUM(CASE
                WHEN status IN ('failed', 'cancelled', 'aborted')
                THEN 1
                ELSE 0
            END), 0) AS failed_prints_count,
            COALESCE(SUM(CASE
                WHEN status IN ('failed', 'cancelled', 'aborted')
                THEN COALESCE(cost_pln, 0.0) + COALESCE(energy_cost_pln, 0.0)
                ELSE 0.0
            END), 0.0) AS failed_scrap_cost_pln,
            COALESCE(SUM(CASE
                WHEN status = 'completed' AND COALESCE(filament_grams, 0.0) > 0
                THEN COALESCE(cost_pln, 0.0) * MIN(1.0, COALESCE(purge_grams, 0.0) / filament_grams)
                ELSE 0.0
            END), 0.0) AS purge_cost_pln
        FROM prints
        WHERE status NOT IN ('printing', 'finalizing')
          {period_clause}
        """,
        period_params,
    )
    row = await cur.fetchone()
    total_fil = round(max(0.0, float(row["total_filament_grams"] or 0.0)), 1)
    total_purge = round(max(0.0, float(row["total_purge_grams"] or 0.0)), 1)
    comp_purge = round(max(0.0, float(row["completed_purge_grams"] or 0.0)), 1)
    failed_scrap = round(max(0.0, float(row["failed_scrap_grams"] or 0.0)), 1)
    failed_cnt = int(row["failed_prints_count"] or 0)
    total_waste = round(min(total_fil, comp_purge + failed_scrap) if total_fil > 0 else 0.0, 1)
    waste_pct = round(max(0.0, min(100.0, (total_waste / total_fil) * 100.0)), 1) if total_fil > 0 else 0.0
    purge_cost = round(max(0.0, float(row["purge_cost_pln"] or 0.0)), 2)
    failed_cost = round(max(0.0, float(row["failed_scrap_cost_pln"] or 0.0)), 2)
    total_waste_cost = round(purge_cost + failed_cost, 2)
    return {
        "total_filament_grams": total_fil,
        "total_purge_grams": total_purge,
        "completed_purge_grams": comp_purge,
        "failed_scrap_grams": failed_scrap,
        "failed_prints_count": failed_cnt,
        "total_waste_grams": total_waste,
        "waste_pct": waste_pct,
        "purge_cost_pln": purge_cost,
        "failed_scrap_cost_pln": failed_cost,
        "total_waste_cost_pln": total_waste_cost,
    }

async def _load_spools_lookup(conn: Any) -> dict[int, dict[str, Any]]:
    cur = await conn.execute("SELECT id, brand, material, subtype, color_name, rgba, archived, weight_used FROM spools")
    out: dict[int, dict[str, Any]] = {}
    for r in await cur.fetchall():
        d = dict(r)
        d["hex"] = hex6(d.get("rgba"))
        out[int(d["id"])] = d
    return out

def _enrich_breakdown_entry(
    entry: Any,
    spools_by_id: dict[int, Any] | None,
    infer_hex_color_names: bool = True,
) -> Any:
    if not isinstance(entry, dict):
        return entry
    out = dict(entry)
    sid_raw = out.get("spool_id")
    sp = None
    if spools_by_id and sid_raw is not None:
        try:
            sp = spools_by_id.get(int(sid_raw))
        except (TypeError, ValueError):
            sp = None
    if sp is not None:
        fil_label = format_spool_filament_label(sp)
        full_name = format_spool_display_name(sp)
        if fil_label:
            out["filament_label"] = fil_label
        if full_name:
            out["spool_name"] = full_name
        out["material"] = str(sp.get("material") or out.get("filament_type") or "").strip()
        out["subtype"] = str(sp.get("subtype") or "").strip()
        out["color_name"] = str(sp.get("color_name") or "").strip()
        if not out.get("color") and sp.get("hex"):
            out["color"] = sp["hex"]
    elif not out.get("filament_label"):
        raw_nm = str(out.get("spool_name") or "").strip()
        if raw_nm and not re.match(r"^(?:Nieprzypisana szpula|Unassigned spool|Bambu Cloud Archive)$", raw_nm, re.I):
            cleaned = re.sub(r"^(?:Bambu Lab|Bambu)\s+", "", raw_nm, flags=re.I).strip()
            out["filament_label"] = cleaned or str(out.get("filament_type") or "").strip()
        else:
            out["filament_label"] = str(out.get("filament_type") or "").strip()
    # Clean raw hex tags like "PETG (#000000)" / "PLA (#000000)" when no spool matched by ID
    if sp is None and infer_hex_color_names:
        cur_lbl = str(out.get("filament_label") or "").strip()
        m_hex_tag = re.match(r"^([A-Za-z0-9+\-]+(?:\s+(?:Basic|Matte|HF|Silk|Pro|Plus))?)\s*\(#?([0-9A-Fa-f]{6,8})\)$", cur_lbl, re.I)
        if m_hex_tag:
            mat_tok = m_hex_tag.group(1).strip()
            hx6 = m_hex_tag.group(2)[:6].upper()
            r_v, g_v, b_v = int(hx6[0:2], 16), int(hx6[2:4], 16), int(hx6[4:6], 16)
            if not out.get("color"):
                out["color"] = f"#{hx6}"
            has_sub = " " in mat_tok
            if max(r_v, g_v, b_v) <= 42:
                out["filament_label"] = f"{mat_tok} {'Black' if has_sub else 'Basic Black'}"
            elif min(r_v, g_v, b_v) >= 232:
                out["filament_label"] = f"{mat_tok} {'White' if has_sub else 'Basic White'}"
            elif (max(r_v, g_v, b_v) - min(r_v, g_v, b_v)) <= 18 and 95 <= max(r_v, g_v, b_v) <= 195:
                out["filament_label"] = f"{mat_tok} {'Gray' if has_sub else 'Basic Gray'}"
            else:
                out["filament_label"] = mat_tok
    return out

def _serialize_print(row: Any, spools_by_id: dict[int, Any] | None = None) -> dict[str, Any]:
    breakdown = []
    if row["slot_breakdown_json"]:
        try:
            raw_bd = json.loads(row["slot_breakdown_json"])
            if isinstance(raw_bd, list):
                breakdown = [_enrich_breakdown_entry(b, spools_by_id) for b in raw_bd]
        except Exception:
            breakdown = []
    thumb = row["thumbnail_file"]
    photo = row["photo_file"]
    arch_path = row["archive_3mf_path"]
    has_3mf = bool(arch_path and Path(arch_path).is_file())
    fil_cost = round(float(row["cost_pln"] or 0.0), 2)
    en_cost = round(float(row["energy_cost_pln"] or 0.0), 2)
    row_keys = set(row.keys())
    recovery = {}
    if row["status"] in ("printing", "finalizing", "needs_review") and "active_feed_json" in row_keys:
        from .services.active_feed import mobile_feed
        recovery["running_feed"] = mobile_feed(row["active_feed_json"])
    return {
        **recovery,
        "reported_task_id": row["reported_task_id"] if "reported_task_id" in row_keys else None,
        "id": int(row["id"]),
        "printer_id": row["printer_id"] if "printer_id" in row_keys else None,
        "title": row["title"],
        "filename": row["filename"] or "",
        "status": row["status"] or "completed",
        "source": row["source"] or "lan",
        "subtask_id": row["subtask_id"],
        "cloud_task_id": row["cloud_task_id"],
        "plate_index": row["plate_index"],
        "filament_grams": round(float(row["filament_grams"] or 0.0), 2),
        "planned_grams": round(float(row["planned_grams"] or 0.0), 2) if "planned_grams" in row_keys else 0.0,
        "purge_grams": round(float(row["purge_grams"] or 0.0), 2) if "purge_grams" in row_keys else 0.0,
        "filament_type": row["filament_type"] or "",
        "filament_color": row["filament_color"] or "#00AE42",
        "cost_pln": fil_cost,
        "energy_kwh": round(float(row["energy_kwh"] or 0.0), 3),
        "energy_cost_pln": en_cost,
        "total_cost_pln": round(fil_cost + en_cost, 2),
        "duration_seconds": int(row["duration_seconds"] or 0),
        "thumbnail_url": f"/thumbnails/{thumb}" if thumb else None,
        "photo_url": f"/photos/{photo}" if photo else None,
        "has_3mf": has_3mf,
        "is_favorite": bool(row["is_favorite"]),
        "makerworld_url": row["makerworld_url"] or "",
        "designer": row["designer"] or "",
        "notes": row["notes"] or "",
        "layer_height": row["layer_height"],
        "total_layers": row["total_layers"],
        "grams_deducted": bool(row["grams_deducted"]),
        "slot_breakdown": breakdown,
        "settings": _json_or(row["settings_json"] if "settings_json" in row_keys else None, None),
        "objects": _json_or(row["objects_json"] if "objects_json" in row_keys else None, []),
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"] or row["created_at"],
    }

def _json_or(raw: Any, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default

async def _other_mounts(conn: Any, current_id: int | None) -> dict[int, dict[str, Any]]:
    """Include remote holders without changing the active printer's slot layout."""
    cursor = await conn.execute(
        """
        SELECT p.id AS pid, p.name, p.ams_type, a.spool_id, a.ams_id, a.slot_id
        FROM slot_assignments a JOIN printers p ON p.id = a.printer_id
        WHERE p.id != ? AND a.spool_id IS NOT NULL
        UNION ALL
        SELECT p.id, p.name, p.ams_type, p.mounted_spool_id, 255, 0
        FROM printers p WHERE p.id != ? AND p.mounted_spool_id IS NOT NULL
        ORDER BY pid
        """,
        (current_id or -1, current_id or -1),
    )
    result = {}
    for row in await cursor.fetchall():
        label = "EXT" if row["ams_id"] == 255 else format_slot_label(
            int(row["ams_id"]), int(row["slot_id"]), row["ams_type"] or "ams_lite", lang="en"
        )
        result[int(row["spool_id"])] = {"printer_id": int(row["pid"]), "name": row["name"] or "", "label": label}
    return result


async def _mark_other_mounts(conn: Any, spools: list[dict[str, Any]], current_id: int | None) -> None:
    other = await _other_mounts(conn, current_id)
    for spool in spools:
        if spool["id"] in other:
            spool["other_mount"] = other[spool["id"]]


async def _build_slots_view(
    conn: Any,
    printer_row: Any,
    default_cost_kg: float,
    settings: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[int, list[dict[str, Any]]]]:
    if isinstance(printer_row, int):
        cur_pr = await conn.execute("SELECT * FROM printers WHERE id = ?", (printer_row,))
        printer_row = await cur_pr.fetchone()
    elif printer_row is not None:
        p_keys = printer_row.keys() if hasattr(printer_row, "keys") else printer_row
        if "model" not in p_keys and "id" in p_keys:
            cur_pr = await conn.execute("SELECT * FROM printers WHERE id = ?", (int(printer_row["id"]),))
            printer_row = await cur_pr.fetchone()

    p_ser = _serialize_printer_row(printer_row)
    printer_id = p_ser["id"]
    model_name = p_ser["model"]
    ams_type = p_ser["ams_type"]
    ams_count = p_ser["ams_count"]
    ht_count = p_ser["ht_count"]

    assignments: dict[tuple[int, int], Any] = {}
    assignments_by_spool: dict[int, list[dict[str, Any]]] = {}

    ui_lang = str(settings.get("language") or "en").strip().lower()
    mounted_spool_id = p_ser.get("mounted_spool_id")

    slot_overrides_all: dict[str, Any] = {}
    raw_ov = str(settings.get("ams_slot_overrides") or "").strip()
    if raw_ov:
        try:
            parsed_ov = json.loads(raw_ov)
            if isinstance(parsed_ov, dict):
                slot_overrides_all = parsed_ov
        except Exception:
            slot_overrides_all = {}

    if printer_id is not None:
        cur = await conn.execute(
            """
            SELECT sa.ams_id, sa.slot_id, sa.spool_id, sa.manual_lock, sa.updated_at AS assigned_at, s.*
            FROM slot_assignments sa
            JOIN spools s ON s.id = sa.spool_id
            WHERE sa.printer_id = ? AND s.archived = 0
            """,
            (printer_id,),
        )
        for r in await cur.fetchall():
            key = (int(r["ams_id"]), int(r["slot_id"]))
            assignments[key] = r
            sp_id = int(r["spool_id"])
            label = format_slot_label(key[0], key[1], ams_type, lang=ui_lang)
            assignments_by_spool.setdefault(sp_id, []).append(
                {"ams_id": key[0], "slot_id": key[1], "label": label, "manual_lock": bool(r["manual_lock"])}
            )
        # Ensure mounted_spool_id on non-AMS printers is reflected in External slot (255:0)
        if mounted_spool_id and (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID) not in assignments:
            cur_ms = await conn.execute(
                "SELECT * FROM spools WHERE id = ? AND archived = 0",
                (int(mounted_spool_id),),
            )
            ms_row = await cur_ms.fetchone()
            if ms_row:
                assignments[(EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)] = ms_row
                label = format_slot_label(EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, ams_type, lang=ui_lang)
                assignments_by_spool.setdefault(int(mounted_spool_id), []).append(
                    {"ams_id": EXTERNAL_AMS_ID, "slot_id": EXTERNAL_SLOT_ID, "label": label, "manual_lock": True}
                )

    is_hub_active = bool(p_ser.get("is_active")) and (
        hub.state.get("printer_id") is None or printer_id is None or int(hub.state.get("printer_id")) == int(printer_id)
    )
    live_trays = (hub.state.get("ams_trays") or {}) if is_hub_active else {}
    live_backup_groups = (hub.state.get("ams_backup_groups") or []) if is_hub_active else []
    slot_defs = build_slot_definitions(
        model=model_name,
        ams_type=ams_type,
        ams_count=ams_count,
        ht_count=ht_count,
        live_ams_trays=live_trays,
        lang=ui_lang,
    )
    active_slot = hub.state.get("active_slot") if is_hub_active else None
    units_info = (hub.state.get("ams_units_info") or {}) if is_hub_active else {}
    slots_out: list[dict[str, Any]] = []

    for sdef in slot_defs:
        ams_id = int(sdef["ams_id"])
        slot_id = int(sdef["slot_id"])
        hw = live_trays.get(f"{ams_id}:{slot_id}") if is_hub_active else None
        assigned_row = assignments.get((ams_id, slot_id))
        has_manual_lock = (
            bool(assigned_row["manual_lock"])
            if (assigned_row is not None and "manual_lock" in assigned_row.keys())
            else bool(mounted_spool_id and ams_id == EXTERNAL_AMS_ID)
        )
        spool_dict = (
            _serialize_spool(assigned_row, default_cost_kg, assignments_by_spool, settings)
            if assigned_row is not None
            else None
        )
        is_active = bool(
            (active_slot and active_slot.get("ams_id") == ams_id and active_slot.get("slot_id") == slot_id)
            or (p_ser["driver_type"] != "bambu" and ams_id == EXTERNAL_AMS_ID and spool_dict is not None)
        )
        ov_key = f"{int(printer_id)}:{ams_id}:{slot_id}" if printer_id is not None else ""
        raw_slot_ov = slot_overrides_all.get(ov_key) if ov_key else None
        dryer_feed_obj = None
        if isinstance(raw_slot_ov, dict) and str(raw_slot_ov.get("mode") or "").lower() == "dryer_feed":
            dryer_feed_obj = {
                **raw_slot_ov,
                "active": True,
                "rfid_drift": bool(_tray_is_rfid_locked(hw)) if isinstance(hw, dict) else False,
            }
        slot_key = f"{ams_id}:{slot_id}"
        peer_labels: list[str] = []
        for grp in live_backup_groups:
            if isinstance(grp, list) and slot_key in grp:
                for member in grp:
                    if member != slot_key and ":" in str(member):
                        try:
                            m_aid, m_sid = str(member).split(":", 1)
                            lbl = format_slot_label(int(m_aid), int(m_sid), ams_type, lang=ui_lang)
                            if lbl not in peer_labels:
                                peer_labels.append(lbl)
                        except (TypeError, ValueError):
                            pass
        slots_out.append(
            {
                "ams_id": ams_id,
                "slot_id": slot_id,
                "title": sdef["title"],
                "subtitle": sdef["subtitle"],
                "unit_group": sdef["unit_group"],
                "ams_type": sdef["ams_type"],
                "unit_telemetry": units_info.get(str(ams_id)),
                "is_external": bool(sdef.get("is_external", ams_id in (EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2))),
                "is_active_extruder": is_active,
                "manual_lock": has_manual_lock,
                "assigned_at": (assigned_row["assigned_at"] if assigned_row is not None
                                and "assigned_at" in assigned_row.keys() else None),
                "spool_id": spool_dict["id"] if spool_dict is not None else None,
                "spool": spool_dict,
                "hardware": hw,
                "dryer_feed": dryer_feed_obj,
                "backup_group_peers": peer_labels,
            }
        )

    return slots_out, assignments_by_spool

def _compute_active_print_filament(
    pr_state: dict[str, Any],
    slots: list[dict[str, Any]],
    spools: list[dict[str, Any]],
    recent_prints: list[dict[str, Any]] | None = None,
    lang: str = "en",
    settings: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Computes read-only live spool & gram usage summary for the narrow Live Status Bar (PC, Mini-HUD & Android)."""
    is_pl = str(lang or "en").strip().lower() == "pl"
    gstate = str(pr_state.get("gcode_state") or "OFFLINE").upper()
    is_printing = gstate in ("RUNNING", "PREPARE", "PAUSE", "SLICING")
    act_slot = pr_state.get("active_slot")
    mounted_id = pr_state.get("mounted_spool_id")

    raw_sess = getattr(hub, "_active_session", None)
    sess = raw_sess if (raw_sess is not None and not getattr(raw_sess, "finalized", False)) else None
    if sess and (sess.printer_id != pr_state.get("printer_id") or (
            pr_state.get("subtask_id") and sess.subtask_id and str(pr_state["subtask_id"]) != str(sess.subtask_id))):
        sess = None
    parsed_3mf = getattr(sess, "parsed_3mf", None) if sess is not None else None

    # Resolve effective physical (ams_id, slot_id) for the active print:
    # 0) During PREPARE / Layer 0 (e.g. 140°C bed leveling BEFORE filament load), Bambu often still broadcasts the
    #    PREVIOUS print's `tray_now` (e.g. Slot A3 PLA) while `ams_mapping` already targets the new print's tray
    #    (e.g. External Spool 254 / PETG). When `ams_mapping` unambiguously points to one tray at Layer 0, prefer it!
    # 1) Live `active_slot` (tray_now != 255)
    # 2) Session's last physically feeding tray (`sess.active_trays_seen[-1]`) — keeps the true spool
    #    during End G-code cooling / post-print unload (`tray_now == 255`) or mid-swap!
    # 3) Printer's `ams_mapping` fallback
    eff_pair: tuple[int, int] | None = None
    cur_layer_live = int(pr_state.get("current_layer") or 0)
    raw_map_live = (getattr(sess, "ams_mapping", None) if sess is not None else None) or pr_state.get("ams_mapping") or []
    mapped_single_pair: tuple[int, int] | None = None
    if is_printing and raw_map_live:
        from .printer_hub import decode_tray_index

        uniq_dec_pre = list(dict.fromkeys(p for p in (decode_tray_index(v) for v in raw_map_live) if p is not None))
        if len(uniq_dec_pre) == 1:
            mapped_single_pair = uniq_dec_pre[0]
    if is_printing and pr_state.get("use_ams") is False:
        act_ams_id = int(act_slot.get("ams_id", -1)) if isinstance(act_slot, dict) and act_slot.get("ams_id") is not None else -1
        eff_pair = (254, 0) if act_ams_id == 254 else (255, 0)
    if eff_pair is None and is_printing and (gstate == "PREPARE" or cur_layer_live <= 0) and mapped_single_pair is not None:
        eff_pair = mapped_single_pair
    if eff_pair is None and isinstance(act_slot, dict) and act_slot.get("ams_id") is not None:
        try:
            eff_pair = (int(act_slot.get("ams_id", -1)), int(act_slot.get("slot_id", 0)))
        except (TypeError, ValueError):
            eff_pair = None
    if eff_pair is None and is_printing and sess is not None:
        seen_tr = getattr(sess, "active_trays_seen", None) or []
        if seen_tr:
            eff_pair = (int(seen_tr[-1][0]), int(seen_tr[-1][1]))
    if eff_pair is None and is_printing and raw_map_live:
        if parsed_3mf is not None and getattr(parsed_3mf, "slots", None):
            try:
                m_plan = plan_slots_to_trays(
                    parsed_3mf.slots,
                    list(getattr(sess, "active_trays_seen", None) or []) if sess is not None else [],
                    raw_map_live,
                    pr_state.get("ams_trays") or {},
                    getattr(getattr(sess, "gcode", None), "filament_ids", None) if sess is not None else None,
                )
                if m_plan:
                    ga_s = getattr(sess, "gcode", None) if sess is not None else None
                    start_sid = (
                        (int(ga_s.start_tool) + 1)
                        if (ga_s is not None and getattr(ga_s, "start_tool", None) is not None)
                        else None
                    )
                    eff_pair = m_plan[start_sid] if start_sid in m_plan else next(iter(m_plan.values()))
            except (TypeError, ValueError, AttributeError):
                pass
        if eff_pair is None and mapped_single_pair is not None:
            eff_pair = mapped_single_pair

    # If stale tray_now still points to an AMS slot that Bambu explicitly reports as EMPTY (spool removed from AMS
    # Lite spindle while a dryer PTFE tube is fed straight into External Spool vt_tray), switch to External Spool!
    if is_printing and eff_pair is not None and eff_pair[0] not in (-1, 254, 255):
        ams_trays_map = pr_state.get("ams_trays") or {}
        eff_live_t = ams_trays_map.get(f"{eff_pair[0]}:{eff_pair[1]}")
        ext_live_t = ams_trays_map.get("255:0")
        if (
            isinstance(eff_live_t, dict)
            and eff_live_t.get("present") is False
            and isinstance(ext_live_t, dict)
            and ext_live_t.get("present") is True
            and str(ext_live_t.get("tray_type") or "").strip()
            and (gstate == "PREPARE" or cur_layer_live <= 0)
        ):
            eff_pair = (255, 0)

    matched_slot: dict[str, Any] | None = None
    eff_is_ams = eff_pair is not None and eff_pair[0] not in (-1, 254, 255)
    eff_is_ext = eff_pair is not None and eff_pair[0] in (254, 255)
    if eff_pair is not None:
        matched_slot = next(
            (
                sl
                for sl in slots
                if int(sl.get("ams_id", -9)) == eff_pair[0]
                and int(sl.get("slot_id", -9)) == eff_pair[1]
            ),
            None,
        )

    # When actively printing from a KNOWN physical tray (AMS slot like A4 OR External Spool 255:0),
    # lock strictly to that tray — NEVER silently blame Slot A1's spool if A4/External is empty/unloaded!
    exact_active_ams_slot = bool(is_printing and eff_is_ams and matched_slot is not None)
    exact_active_ext_slot = bool(is_printing and eff_is_ext)
    mounted_sp = next((s for s in spools if int(s.get("id") or -1) == int(mounted_id or -2)), None) if mounted_id else None

    if exact_active_ams_slot:
        sp = matched_slot.get("spool") if matched_slot else None
        using_mounted_sp = False
    elif exact_active_ext_slot:
        sp = (matched_slot.get("spool") if matched_slot else None) or mounted_sp
        using_mounted_sp = bool(sp is not None and (matched_slot is None or not matched_slot.get("spool")) and mounted_sp is sp)
    else:
        if matched_slot is None or not matched_slot.get("spool"):
            matched_slot = next((sl for sl in slots if sl.get("is_active_extruder") and sl.get("spool")), None)
        if matched_slot is None or not matched_slot.get("spool"):
            occ_slots = [sl for sl in slots if sl.get("spool")]
            if is_printing and parsed_3mf is not None and len(getattr(parsed_3mf, "slots", None) or []) == 1 and occ_slots:
                want_s = parsed_3mf.slots[0]
                want_hex = str(getattr(want_s, "color_hex", "") or "").strip()
                want_mat = str(getattr(want_s, "filament_type", "") or "").strip().upper().partition(" ")[0]
                if want_hex:
                    scored = []
                    for sl in occ_slots:
                        csp = sl["spool"]
                        c_mat = str(csp.get("material") or "").strip().upper().partition(" ")[0]
                        m_pen = 0 if (not want_mat or not c_mat or want_mat == c_mat) else 1
                        cd = color_distance(want_hex, str(csp.get("hex") or csp.get("rgba") or ""))
                        scored.append((m_pen, cd, sl))
                    scored.sort(key=lambda x: (x[0], x[1]))
                    if scored[0][1] <= 55.0:
                        matched_slot = scored[0][2]
                    elif len(occ_slots) == 1 and scored[0][1] <= 85.0:
                        matched_slot = occ_slots[0]
                    else:
                        # Never falsely claim e.g. Ash Grey is printing a Red model!
                        matched_slot = None
                else:
                    matched_slot = occ_slots[0] if len(occ_slots) == 1 else None
            elif not is_printing or len(occ_slots) == 1:
                matched_slot = occ_slots[0] if occ_slots else None
            else:
                matched_slot = None

        if eff_is_ams and matched_slot and matched_slot.get("spool"):
            sp = matched_slot.get("spool")
            using_mounted_sp = False
        else:
            sp = mounted_sp or (matched_slot.get("spool") if matched_slot else None)
            using_mounted_sp = bool(mounted_sp and sp is mounted_sp)

    # Live Bambu tray material sanity guard: if Bambu explicitly reports e.g. PETG Basic in this physical tray
    # (such as a dryer-fed PTFE tube straight into AMS Lite / External without RFID), NEVER display a stale PLA spool!
    # Skip when this slot explicitly has Dryer Bypass enabled, because in Cloud-Safe mode the physical hanging RFID
    # spool on the AMS spindle still reports its old material while the PTFE tube feeds the dryer spool.
    dryer_bypass_active = bool(matched_slot and (matched_slot.get("dryer_feed") or {}).get("active"))
    live_tray_fallback: dict[str, Any] | None = None
    if is_printing and eff_pair is not None and not dryer_bypass_active:
        live_tray = (pr_state.get("ams_trays") or {}).get(f"{eff_pair[0]}:{eff_pair[1]}")
        if isinstance(live_tray, dict) and live_tray.get("present") and str(live_tray.get("tray_type") or "").strip():
            lt_mat_raw = str(live_tray.get("tray_type") or "").strip()
            lt_sub_raw = str(live_tray.get("tray_sub_brands") or "").strip()
            lt_base = lt_mat_raw.upper().split(" ")[0].split("-")[0]
            sp_base = str((sp or {}).get("material") or "").strip().upper().split(" ")[0].split("-")[0] if sp else ""
            if not sp or (lt_base and sp_base and sp_base != lt_base):
                lt_rgba = normalize_rgba(live_tray.get("rgba") or live_tray.get("hex") or "")
                lt_sub_low = lt_sub_raw.lower()
                best_live_sp: tuple[tuple[int, float, int], dict[str, Any]] | None = None
                for cand_sp in ([] if eff_pair[0] == 0 and pr_state.get("ams_type") == "ams_lite" else spools):
                    if cand_sp.get("archived"):
                        continue
                    c_base = str(cand_sp.get("material") or "").strip().upper().split(" ")[0].split("-")[0]
                    if c_base != lt_base:
                        continue
                    cd = color_distance(normalize_rgba(cand_sp.get("rgba") or cand_sp.get("hex") or ""), lt_rgba)
                    if cd > 55.0:
                        continue
                    c_sub_low = str(cand_sp.get("subtype") or "").strip().lower()
                    sub_rank = 0 if (c_sub_low and c_sub_low in lt_sub_low) else (1 if not c_sub_low else 2)
                    rk = (sub_rank, round(cd, 2), int(cand_sp.get("id") or 0))
                    if best_live_sp is None or rk < best_live_sp[0]:
                        best_live_sp = (rk, cand_sp)
                if best_live_sp is not None:
                    sp = best_live_sp[1]
                    using_mounted_sp = False
                elif sp_base and sp_base != lt_base:
                    sp = None
                    using_mounted_sp = False
                    live_tray_fallback = live_tray
                elif not sp:
                    live_tray_fallback = live_tray
    if not sp and not is_printing:
        return None

    live_g = float(pr_state.get("filament_used_g") or 0.0)
    est_g = float(pr_state.get("estimated_job_grams") or 0.0)
    per_slot_g = None
    live_sid: int | None = None  # which project filament this spool is feeding (for G-code based live grams)
    mapped_sids: list[int] = []
    if parsed_3mf is not None and len(getattr(parsed_3mf, "slots", None) or []) == 1:
        live_sid = int(parsed_3mf.slots[0].slot_id)
        mapped_sids = [live_sid]
    if parsed_3mf is not None and len(getattr(parsed_3mf, "slots", None) or []) > 1 and matched_slot is not None and not using_mounted_sp:
        # Multi-colour job: sum ALL project filaments mapped to this physical tray (handles both 1-to-1 slots and
        # multi-filament projects printed in one colour by mapping multiple project filaments onto the same tray).
        try:
            want_pair = (int(matched_slot.get("ams_id", -1)), int(matched_slot.get("slot_id", -1)))
            seen_now = list(getattr(sess, "active_trays_seen", None) or [])
            if want_pair not in seen_now:
                seen_now.append(want_pair)
            plan = plan_slots_to_trays(
                parsed_3mf.slots,
                seen_now,
                getattr(sess, "ams_mapping", None) or pr_state.get("ams_mapping") or [],
                pr_state.get("ams_trays") or {},
                getattr(getattr(sess, "gcode", None), "filament_ids", None),
            )
            mapped_sids = [int(sid) for sid, tp in plan.items() if tp == want_pair]
            if mapped_sids:
                mapped_set = set(mapped_sids)
                sum_g = sum(float(s_est.used_g or 0.0) for s_est in parsed_3mf.slots if int(s_est.slot_id) in mapped_set)
                if sum_g > 0.0:
                    per_slot_g = round(sum_g, 2)
                    live_sid = mapped_sids[0]
        except (TypeError, ValueError, AttributeError):
            per_slot_g = None
            mapped_sids = []
    # Time remaining describes motion, heating and pauses too. Never convert
    # minutes to grams or use an unrelated database row as the live plan.
    plan = getattr(sess, "cloud_plan", None)
    if plan and (pr_state.get("lan_only") or not plan.matches(pr_state, sess)):
        plan = None
    source = "printer" if est_g > 0 else "unknown"
    plate_g = float(getattr(parsed_3mf, "total_grams", 0.0) or 0)
    multi = len(getattr(parsed_3mf, "slots", None) or []) > 1
    if multi:
        est_g = per_slot_g or 0.0
        source = "3mf" if est_g else "unknown"
    elif plate_g > 0:
        est_g, source = plate_g, "3mf"
    if est_g <= 0 and plan:
        single = (not multi and eff_pair is not None and
                  (mapped_single_pair == eff_pair or sess.ams_type == "none") and
                  all(pair == eff_pair for pair in sess.active_trays_seen))
        est_g = plan.portion(eff_pair, (sp or {}).get("material"), single)
        source = "cloud" if est_g or not plate_g else "3mf"
    if not plate_g:
        plate_g = plan.total if plan else est_g
    from .services.studio_plan import matches as studio_matches
    studio = getattr(sess,"studio_plan",None)
    if (not parsed_3mf and (est_g <= 0 or (studio and studio.get("confirmed")))
            and studio_matches(studio, sess, eff_pair, (sp or {}).get("id"), (sp or {}).get("material"))):
        est_g = plate_g = studio["grams"]
        source = studio["source"]
    if est_g <= 0 and live_g > 0 and 0 < float(pr_state.get("progress_pct") or 0) <= 100:
        est_g = round(live_g * 100 / float(pr_state["progress_pct"]), 1)
        source = "telemetry"
    material_mismatch = False
    if sp and eff_pair is not None and sess and hasattr(sess,"accepts_material"):
        polymers = [getattr(slot,"filament_type","") for slot in getattr(parsed_3mf,"slots",[])
                    if slot.slot_id in mapped_sids]
        material_mismatch = any(not sess.accepts_material(eff_pair,sp.get("material"),kind)
                                for kind in polymers or [""])
        if material_mismatch:
            est_g = 0.0  # The plate total is still known, the reel debit is not.
    is_estimated = source == "telemetry"

    ga_live = getattr(sess, "gcode", None) if sess is not None else None
    skipped_map = getattr(sess, "skipped_objects", None) if sess is not None else None
    skip_snapshots = list(getattr(sess, "skipped_snapshots", None) or []) if sess is not None else list(pr_state.get("skipped_snapshots") or [])
    global_waste_pct = max(0.0, _float_set(settings, "waste_multiplier_pct", 2.0)) if settings is not None else 0.0
    static_overhead_g = max(0.0, _float_set(settings, "per_print_overhead_g", 1.5)) if settings is not None else 0.0
    use_dyn_ov = _bool_set(settings, "dynamic_gcode_overhead", True) if settings is not None else False
    m983_ov_g = max(0.0, min(5.0, _float_set(settings, "m983_flow_cal_overhead_g", 0.95))) if settings is not None else 0.95
    use_dens_live = _bool_set(settings, "use_density_correction", True) if settings is not None else False
    use_pmat_live = _bool_set(settings, "per_material_calibration", True) if settings is not None else False
    ams_swap_g_live = max(0.0, min(3.0, _float_set(settings, "ams_change_waste_g", 0.10))) if settings is not None else 0.0
    mat_factors_live = _parse_json_dict_setting(settings, "material_waste_factors_json") if settings is not None else {}

    sp_mat_live = str((sp or {}).get("material") or "PLA")
    sp_sub_live = str((sp or {}).get("subtype") or "")
    from .services.nozzles import job_nozzle
    waste_mult_pct, _ = resolve_effective_waste_pct(
        global_waste_pct, mat_factors_live, sp_mat_live, sp_sub_live, use_per_material=use_pmat_live,
        nozzle_mm=job_nozzle(sess, parsed_3mf) if _bool_set(settings or {}, "per_nozzle_calibration", True) else None
    )
    from .services.plate_accounting import PlateAccounting
    factors = (PlateAccounting(parsed_3mf, ga_live, session=sess)
               if source == "3mf" and mapped_sids else None)
    overhead_g = static_overhead_g
    if ga_live is not None and use_dyn_ov:
        saw_fc_live: bool | None = (
            bool(getattr(sess, "saw_flow_cali", False))
            if (sess is not None and getattr(sess, "saw_prepare_stages", False))
            else None
        )
        overhead_g, _ = ga_live.compute_dynamic_startup_overhead_g(
            fallback_overhead_g=static_overhead_g,
            m983_extra_g=m983_ov_g,
            density_g_cm3=factors.startup_density() if factors else ga_live.slicer_density_for_tool(0, sp_mat_live),
            saw_flow_cali=saw_fc_live,
        )
    if ((factors and factors.start_sid not in mapped_sids)
            or (source == "cloud" and plan and plan.trays and eff_pair != next(iter(plan.trays)))
            or (sp and (getattr(sess, "slot_snapshot", None) or {}).get(eff_pair, sp.get("id")) != sp.get("id"))):
        overhead_g = 0.0

    raw_original_est_g = est_g
    # Compute each project filament independently even if several feed from one physical reel.
    components = {sid: factors.slots[sid].used_g for sid in mapped_sids if factors and sid in factors.slots}
    if not components or not raw_original_est_g:
        components = {None: raw_original_est_g}
    ratios = {}
    if factors and use_dens_live and sp:
        for sid in components:
            if sid is not None:
                density, origin = factors.density(sid)
                ratios[sid], _ = compute_density_ratio_with_meta(
                    sp.get("density_g_cm3"), sp_mat_live, sp_sub_live, slicer_density=density,
                    slicer_material=factors.slots[sid].filament_type or sp_mat_live, slicer_density_source=origin)

    def estimate(*, skipped=None, layer=None, scale=1.0):
        total = 0.0
        changes = factors.swaps_until(layer) if factors and ga_live and layer else None
        for sid, grams in components.items():
            raw = grams * scale
            starts, count, flushed = True, 0, False
            if factors and sid is not None:
                tool = factors.tool(sid)
                starts = sid == factors.start_sid
                count = (changes if changes is not None else factors.changes).get(tool, 0)
                flushed = factors.includes_flush(sid)
                if ga_live and (skipped or layer):
                    length = ga_live.tool_total_mm(tool)
                    if length > 0:
                        done = ga_live.counted_mm(tool, layer - 1 if layer else None, skipped)
                        if layer:
                            done += .5 * ga_live.counted_mm_in_layer(tool, layer, skipped)
                        raw *= min(1.0, done / length)
                    elif layer:
                        continue
            if raw <= 0:
                continue
            if settings is None or live_g > 0:
                total += raw
            else:
                total += apply_filament_loss_factor(
                    round(raw, 2), waste_mult_pct, overhead_g, add_overhead=starts,
                    density_ratio=ratios.get(sid, 1.0), ams_changes_count=count,
                    ams_change_waste_g=0 if flushed else ams_swap_g_live)
        return round(total, 2)

    original_est_g = est_g = estimate()
    if is_printing and raw_original_est_g > 0.0:
        if ga_live and skipped_map:
            est_g = estimate(skipped=skipped_map)
        elif ga_live is None and skip_snapshots:
            slot_ratio = min(1.0, per_slot_g / plate_g) if per_slot_g and plate_g else 1.0
            saved = sum(max(0.0, float(s.get("saved_grams") or 0.0)) for s in skip_snapshots if isinstance(s, dict))
            est_g = estimate(scale=max(0.0, 1 - saved * slot_ratio / raw_original_est_g))
    skipped_saved_g = round(max(0.0, original_est_g - est_g), 1)
    rem_now = round(float(sp.get("remaining_g") or 0.0), 1) if sp else 0.0
    after_raw_g = (rem_now - est_g) if sp else 0.0
    after_g = round(max(0.0, after_raw_g), 1) if sp else 0.0

    since_weigh_g = 0.0
    if sp:
        raw_sw = sp.get("grams_used_since_last_weigh")
        if raw_sw is not None and (sp.get("last_weighed_at") or float(raw_sw or 0.0) > 0.0):
            since_weigh_g = max(0.0, float(raw_sw or 0.0))
        else:
            since_weigh_g = max(0.0, float(sp.get("weight_used") or 0.0))
    base_drift_margin_g = compute_drift_margin_g(since_weigh_g)
    learned_tray_reserve_g = 0.0
    if settings is not None and eff_pair is not None:
        from .services.ams_tray_drift import effective_tray_drift_margin_g
        drift_margin_g, learned_tray_reserve_g = effective_tray_drift_margin_g(
            base_drift_margin_g,
            _parse_json_dict_setting(settings, "ams_tray_drift_json"),
            pr_state.get("serial_number"),
            eff_pair[0],
            eff_pair[1],
            pr_state.get("printer_id"),
            enabled=_bool_set(settings, "ams_tray_drift_enabled", True),
        )
    else:
        drift_margin_g = base_drift_margin_g
    risk_info = classify_runout_risk(after_raw_g, drift_margin_g) if (sp and is_printing and est_g > 0.0) else {
        "level": "unknown",
        "drift_margin_g": drift_margin_g,
        "shortfall_g": 0.0,
    }

    pct_now_f = max(0.0, min(100.0, float(pr_state.get("progress_pct") or 0)))
    if gstate == "PREPARE" or (cur_layer_live <= 0 and pr_state.get("total_layers") and live_g <= 0):
        pct_now_f = 0.0
    mono_key = f"spool:{sp.get('id')}" if (sp and sp.get("id") is not None) else "default"
    max_by_sp = getattr(sess, "max_used_by_spool", None) if sess is not None else None
    prev_max_used = float((max_by_sp or {}).get(mono_key, 0.0))
    if prev_max_used <= 0.0 and sess is not None and not max_by_sp:
        # Backward-compat / restored session where only aggregate max_used_so_far_g was persisted
        prev_max_used = float(getattr(sess, "max_used_so_far_g", 0.0) or 0.0)

    used_so_far_g = 0.0
    used_source = "none"
    cur_layer_live = int(pr_state.get("current_layer") or 0)
    if is_printing and not material_mismatch:
        if live_g > 0.0:
            used_so_far_g, used_source = live_g, "printer"  # exact telemetry (Moonraker/PrusaLink/OctoPrint)
        elif (ga_live and factors and raw_original_est_g > 0 and cur_layer_live > 0 and gstate != "PREPARE"
              and any(sid is not None and ga_live.tool_total_mm(factors.tool(sid)) > 0 for sid in components)):
            used_so_far_g = estimate(skipped=skipped_map, layer=cur_layer_live)
            used_source = "gcode"
        if used_source == "none" and est_g > 0.0 and (pct_now_f > 0.0 or skip_snapshots or prev_max_used > 0.0):
            eff_snaps = skip_snapshots
            if skip_snapshots and per_slot_g is not None and sess is not None and sess.parsed_3mf and float(sess.parsed_3mf.total_grams or 0.0) > 0.0:
                s_ratio = max(0.0, min(1.0, float(per_slot_g) / float(sess.parsed_3mf.total_grams)))
                eff_snaps = [
                    {
                        **s,
                        "used_at_skip": round(float(s.get("used_at_skip") or 0.0) * s_ratio, 3),
                        "saved_grams": round(float(s.get("saved_grams") or 0.0) * s_ratio, 3),
                    }
                    for s in skip_snapshots
                    if isinstance(s, dict)
                ]
            used_so_far_g, used_source = compute_segmented_used_g(
                est_g,
                pct_now_f,
                skip_snapshots=eff_snaps,
                prev_max_used_g=prev_max_used,
            )
        # Strict monotonicity for estimated/G-code/segmented tracking: used_so_far_g never drops mid-print,
        # and "now" never jumps upward after a skip. Authoritative hardware telemetry ("printer") is kept exact.
        if used_source != "printer":
            if prev_max_used > 0.0:
                used_so_far_g = max(used_so_far_g, prev_max_used)
            if est_g > 0.0:
                used_so_far_g = min(used_so_far_g, max(est_g, prev_max_used))
            if sess is not None and used_so_far_g > prev_max_used:
                if isinstance(max_by_sp, dict):
                    max_by_sp[mono_key] = used_so_far_g
                sess.max_used_so_far_g = max(float(getattr(sess, "max_used_so_far_g", 0.0) or 0.0), used_so_far_g)
        elif est_g > 0.0:
            used_so_far_g = min(used_so_far_g, est_g)
    used_so_far_g = round(used_so_far_g, 1)
    to_use_g = round(max(0.0, est_g - used_so_far_g), 1) if (is_printing and est_g > 0.0) else 0.0
    spool_live_g = round(max(0.0, rem_now - used_so_far_g), 1) if sp else 0.0
    # 3-state runout risk ("safe" | "risk" | "shortage"): shortfall_g reports positive deficit when after_raw_g < 0.
    shortfall_g = round(max(0.0, est_g - rem_now), 1) if (sp and is_printing and est_g > 0.0 and after_raw_g < 0.0) else 0.0
    runout_risk = str(risk_info["level"])

    from .services.ams_backup import evaluate_ams_backup_coverage
    act_ams_id: int | None = None
    act_slot_id: int | None = None
    if matched_slot is not None:
        try:
            act_ams_id = int(matched_slot.get("ams_id"))
            act_slot_id = int(matched_slot.get("slot_id"))
        except (TypeError, ValueError):
            act_ams_id, act_slot_id = None, None
    elif eff_pair is not None:
        act_ams_id, act_slot_id = int(eff_pair[0]), int(eff_pair[1])

    backup_info = evaluate_ams_backup_coverage(
        active_spool=sp,
        active_ams_id=act_ams_id,
        active_slot_id=act_slot_id,
        slots=slots,
        after_print_g=after_raw_g if (sp and is_printing and est_g > 0.0) else None,
        drift_margin_g=drift_margin_g,
    )
    backup_covered = bool(backup_info.get("backup_covered"))
    if backup_covered and runout_risk in ("shortage", "risk"):
        runout_risk = "safe"

    # Print end time: printer-reported remaining minutes; fallback to sliced 3MF duration x (1 - progress).
    rem_min = max(0, int(pr_state.get("remaining_minutes") or 0))
    if rem_min <= 0 and is_printing and sess is not None and getattr(sess, "parsed_3mf", None) is not None:
        est_sec = float(getattr(sess.parsed_3mf, "estimated_time_sec", 0) or 0)
        if est_sec > 0 and pct_now_f < 100.0:
            rem_min = max(1, int(round(est_sec * (1.0 - pct_now_f / 100.0) / 60.0)))
    finish_epoch = int(time.time() + rem_min * 60) if (is_printing and rem_min > 0) else None
    if using_mounted_sp:
        slot_lbl = "Zamontowana szpula" if is_pl else "Mounted Spool"
    else:
        slot_lbl = (
            (matched_slot.get("title") if matched_slot else None)
            or (act_slot.get("label") if isinstance(act_slot, dict) else None)
            or ("Magazyn" if is_pl else "Inventory")
        )
    if sp:
        spool_lbl = f"{sp.get('material', 'PLA')} {sp.get('subtype', '')} {sp.get('color_name', '')}".replace("  ", " ").strip()
        spool_hex = sp.get("hex", "#00ae42")
    elif live_tray_fallback is not None:
        lt_sub = str(live_tray_fallback.get("tray_sub_brands") or "").strip()
        lt_mat = str(live_tray_fallback.get("tray_type") or "").strip()
        spool_lbl = lt_sub or lt_mat or ("Brak przypisanej szpuli" if is_pl else "No spool mounted")
        spool_hex = str(live_tray_fallback.get("hex") or "#64748b")
    else:
        spool_lbl = "Brak przypisanej szpuli" if is_pl else "No spool mounted"
        spool_hex = "#64748b"
    skipped_cnt = len(skipped_map) if skipped_map else int(pr_state.get("skipped_objects_count") or 0)
    skipped_names = list(pr_state.get("skipped_object_names") or [])
    if skipped_map and ga_live is not None and not skipped_names:
        obj_map = getattr(ga_live, "objects", None) or {}
        skipped_names = [str(obj_map.get(int(oid)) or f"#{oid}") for oid in sorted(skipped_map.keys())]
    return {
        "is_printing": is_printing,
        "slot_label": slot_lbl,
        "active_ams_id": act_ams_id,
        "active_slot_id": act_slot_id,
        "tracking_id": getattr(sess, "print_db_id", None),
        "plan_confirmed": bool(studio and studio.get("confirmed") and source in ("studio","manual")),
        "spool_id": sp.get("id") if sp else None,
        "spool_label": spool_lbl,
        "hex": spool_hex,
        "remaining_now_g": rem_now,
        "live_used_g": round(live_g, 2),
        "live_used_mm": round(float(pr_state.get("filament_used_mm") or 0.0), 1),
        "estimated_total_g": round(est_g, 2),
        "raw_estimated_total_g": round(raw_original_est_g, 2),
        "plate_grams": round(plate_g, 2),
        "plan_source": source,
        "material_mismatch": material_mismatch,
        "has_usage_estimate": est_g > 0,
        "after_print_g": after_g,
        "is_approx_estimate": is_estimated,
        # Spool state in three explicit moments (grams are committed to the DB only at print end)
        "spool_before_g": rem_now,
        "spool_live_g": spool_live_g,
        "spool_after_g": after_g,
        "used_so_far_g": used_so_far_g,
        "used_source": used_source,
        "used_anchor_pct": round(pct_now_f, 1),
        "to_use_g": to_use_g,
        "shortfall_g": shortfall_g,
        "runout_risk": runout_risk,  # "safe" | "risk" | "shortage"
        "backup_covered": backup_covered,
        "pooled_after_print_g": backup_info.get("pooled_after_print_g"),
        "backup_spools": backup_info.get("backup_spools") or [],
        "drift_margin_g": drift_margin_g,
        "learned_tray_reserve_g": learned_tray_reserve_g,
        "grams_used_since_last_weigh": round(since_weigh_g, 1),
        "waste_multiplier_pct": round(waste_mult_pct, 2),
        "per_print_overhead_g": round(overhead_g, 2),
        "skipped_objects_count": skipped_cnt,
        "skipped_object_names": skipped_names,
        "skipped_saved_g": skipped_saved_g,
        "skipped_snapshots": [dict(s) for s in skip_snapshots],
        "remaining_minutes": rem_min,
        "finish_epoch": finish_epoch,
        "next_color_change": _next_color_change(sess, pr_state, rem_min, is_printing),
    }

def _gcode_total_min(sess: Any) -> int:
    """Slicer's total print time in minutes (first M73 R mark), 0 when unknown."""
    ga = getattr(sess, "gcode", None) if sess is not None else None
    marks = getattr(ga, "layer_remaining_min", None) or {}
    try:
        return int(max(marks.values())) if marks else 0
    except (TypeError, ValueError):
        return 0

def _start_filament(sess: Any, labels: dict[int, str], colors: dict[int, str]) -> dict[str, Any] | None:
    st = getattr(getattr(sess, "gcode", None), "start_tool", None)
    if st is None:
        return None
    fid = int(st) + 1
    return {"filament": fid, "slot_label": labels.get(fid, ""), "color": colors.get(fid, "")}

def _start_filament_with_tray(sess: Any, labels: dict[int, str], colors: dict[int, str], trays_of: dict[int, tuple[int, int]]) -> dict[str, Any] | None:
    out = _start_filament(sess, labels, colors)
    if out is not None and out["filament"] in trays_of:
        out["ams_id"], out["slot_id"] = trays_of[out["filament"]]
    return out

def _next_color_change(sess: Any, pr_state: dict[str, Any], rem_min: int, is_printing: bool) -> dict[str, Any] | None:
    """Time until the next planned physical filament change, from the slicer's remaining-time marks (M73 R) at each
    tool change. Collapses consecutive switches mapped to the same physical AMS tray (e.g. a 2-filament 3MF printed
    in one colour by mapping both filaments to A2 -> returns None), and uses proportional scaling against the current
    layer mark so Layer 0 / Sport / Ludicrous / Silent modes stay accurate."""
    changes = list(getattr(sess, "color_changes", None) or []) if sess is not None else []
    parsed = getattr(sess, "parsed_3mf", None) if sess is not None else None
    total_slicer_min_pre = _gcode_total_min(sess) if sess is not None else 0
    gstate_now = str(pr_state.get("gcode_state") or "").upper()
    eff_rem_min = rem_min if rem_min > 0 else (total_slicer_min_pre if gstate_now == "PREPARE" else 0)
    if not is_printing or not changes or eff_rem_min <= 0:
        return None
    rem_min = eff_rem_min
    cur_layer = int(pr_state.get("current_layer") or 0)
    labels: dict[int, str] = {}
    colors: dict[int, str] = {}
    trays_of: dict[int, tuple[int, int]] = {}
    try:
        slots = list(getattr(parsed, "slots", None) or [])
        for s_est in slots:
            colors[int(s_est.slot_id)] = s_est.color_hex or ""
        if slots:
            trays_live = pr_state.get("ams_trays") or {}
            ams_map = getattr(sess, "ams_mapping", None) or pr_state.get("ams_mapping") or []
            fil_ids = getattr(getattr(sess, "gcode", None), "filament_ids", None)
            # Trust explicit printer ams_mapping first without passing unused loaded AMS trays as `seen_trays`
            # (passing all loaded trays discarded valid 2- or 3-color ams_mappings on a 4-slot AMS!).
            plan: dict[int, tuple[int, int]] = {}
            if ams_map:
                plan = plan_slots_to_trays(slots, [], ams_map, trays_live, fil_ids)
            if not plan:
                present = []
                for key, t in trays_live.items():
                    if str((t or {}).get("tray_type") or "").strip():
                        a, _, b = str(key).partition(":")
                        present.append((int(a), int(b)))
                plan = plan_slots_to_trays(slots, present, [], trays_live, fil_ids)
            ams_type_cur = str(pr_state.get("ams_type") or "ams_lite")
            for sid, tp in plan.items():
                if tp[0] < 26:
                    labels[int(sid)] = f"{chr(ord('A') + tp[0])}{tp[1] + 1}"
                else:
                    labels[int(sid)] = format_slot_label(int(tp[0]), int(tp[1]), ams_type_cur)
                trays_of[int(sid)] = (int(tp[0]), int(tp[1]))
    except (TypeError, ValueError, AttributeError):
        pass

    # Collapse consecutive tool switches that resolve to the SAME physical AMS tray (e.g. a multi-filament 3MF where
    # the user mapped all filaments to Slot A2 -> zero physical swaps, so no bogus per-layer list!).
    def _phys_key(fid: int) -> tuple[Any, ...]:
        if fid in trays_of:
            return ("tray", trays_of[fid][0], trays_of[fid][1])
        lbl = labels.get(fid, "").strip()
        if lbl:
            return ("label", lbl)
        return ("fil", fid)

    ga = getattr(sess, "gcode", None)
    start_tool_raw = getattr(ga, "start_tool", None)
    cur_phys_key: tuple[Any, ...] | None = _phys_key(int(start_tool_raw) + 1) if start_tool_raw is not None else None
    effective_changes: list[dict[str, int]] = []
    seen_phys_keys: set[tuple[Any, ...]] = set()
    if cur_phys_key is not None:
        seen_phys_keys.add(cur_phys_key)
    for c in changes:
        fid_c = int(c.get("tool", 0)) + 1
        pk = _phys_key(fid_c)
        seen_phys_keys.add(pk)
        if cur_phys_key is not None and pk == cur_phys_key:
            continue
        effective_changes.append(c)
        cur_phys_key = pk
    if not effective_changes or len(seen_phys_keys) <= 1:
        return None

    total_slicer_min = _gcode_total_min(sess)
    slicer_rem_cur: int | None = None
    if cur_layer <= 0 and total_slicer_min > 0:
        slicer_rem_cur = total_slicer_min
    elif ga is not None and cur_layer > 0 and hasattr(ga, "slicer_remaining_at_layer"):
        slicer_rem_cur = ga.slicer_remaining_at_layer(cur_layer)
    cmp_rem = slicer_rem_cur if (slicer_rem_cur is not None and slicer_rem_cur > 0) else rem_min

    # Never drop future-layer changes just because printer's rem_min lags behind slicer M73 R
    # (e.g. when printing slower/in silent mode or after a pause).
    upcoming = [
        c for c in effective_changes
        if int(c.get("layer", 0)) > cur_layer
        or (int(c.get("layer", 0)) == cur_layer and int(c.get("remaining_min", 0)) < cmp_rem)
    ]
    done_count = len(effective_changes) - len(upcoming)
    windowed_changes = effective_changes
    _tf = hub.pace_factor() if getattr(hub, "_active_session", None) is sess else 1.0
    schedule = [
        {
            "layer": int(c.get("layer", 0)),
            "remaining_min": int(c.get("remaining_min", 0)),
            "filament": int(c.get("tool", 0)) + 1,
            "slot_label": labels.get(int(c.get("tool", 0)) + 1, ""),
            "color": colors.get(int(c.get("tool", 0)) + 1, ""),
            # tray the change goes to, so the client can name the spool loaded there
            "ams_id": trays_of.get(int(c.get("tool", 0)) + 1, (None, None))[0],
            "slot_id": trays_of.get(int(c.get("tool", 0)) + 1, (None, None))[1],
        }
        for c in windowed_changes
    ]
    base_meta: dict[str, Any] = {
        "schedule": schedule,
        "total_min": total_slicer_min,
        "slicer_rem_cur": slicer_rem_cur,
        # Real minutes per slicer minute measured on THIS print (pauses excluded); clients multiply countdowns by it
        "time_factor": _tf,
        # filament printing before the first change, so the whole bar can be coloured by segment
        "start": _start_filament_with_tray(sess, labels, colors, trays_of),
        "total_layers": int(getattr(ga, "total_layers", 0) or pr_state.get("total_layers") or 0),
    }
    if not upcoming:
        return {"minutes": None, "remaining_changes": 0, **base_meta}
    nxt = upcoming[0]
    slot_id = int(nxt.get("tool", 0)) + 1
    nxt_rem = int(nxt.get("remaining_min", 0))
    if slicer_rem_cur is not None and slicer_rem_cur > 0:
        eta_mins = int(round(rem_min * (max(0, slicer_rem_cur - nxt_rem) / float(slicer_rem_cur))))
    else:
        eta_mins = int(round(max(0, rem_min - nxt_rem) * _tf))
    out: dict[str, Any] = {
        "minutes": eta_mins,
        "layer": int(nxt.get("layer", 0)),
        "filament": slot_id,
        "remaining_changes": len(upcoming),
        "color": colors.get(slot_id, ""),
        "slot_label": labels.get(slot_id, ""),
        **base_meta,
    }
    return out

async def _get_active_printer_creds() -> tuple[str, str, int | None]:
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT id, ip_address, access_code FROM printers WHERE is_active = 1 LIMIT 1")
        row = await cur.fetchone()
        if not row:
            return ("", "", None)
        return (str(row["ip_address"] or ""), str(row["access_code"] or ""), int(row["id"]))
    finally:
        await conn.close()

async def _get_active_printer_camera_info() -> tuple[str, str, str, int | None, str, str]:
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        row = await cur.fetchone()
        if not row:
            return ("", "", "tls_6000", None, "bambu", "")
        keys = row.keys()
        drv = normalize_driver_type(row["driver_type"] if "driver_type" in keys else "bambu")
        cam_url = str((row["camera_url"] if "camera_url" in keys else "") or "").strip()
        spec = get_printer_spec(row["model"] or "A1 Mini") if drv == "bambu" else {"camera_protocol": "http"}
        return (
            str(row["ip_address"] or "").strip(),
            str(row["access_code"] or "").strip(),
            str(spec.get("camera_protocol") or "tls_6000"),
            int(row["id"]),
            drv,
            cam_url,
        )
    finally:
        await conn.close()

def build_bambu_connect_url(abs_path: Path, name: str = "") -> str:
    """Build official Bambu Lab Bambu Connect URL scheme for 1-click .gcode.3mf handoff on locked Cloud-mode printers.
    Documented by Bambu Lab wiki: bambu-connect://import-file?path=<encoded_path>&name=<encoded_name>&version=1.0.0"""
    from urllib.parse import quote

    resolved = str(abs_path.resolve())
    display_name = str(name or abs_path.name).strip() or abs_path.name
    return (
        f"bambu-connect://import-file?path={quote(resolved, safe='')}"
        f"&name={quote(display_name, safe='')}&version=1.0.0"
    )

class MqttCloudSafeRequest(BaseModel):
    mode: str = Field("auto", pattern="^(auto|on|off)$")
    clear_block: bool = False

class BambuConnectOpenRequest(BaseModel):
    file_path: str = Field(..., min_length=1, max_length=1024)
    name: str = Field(default="", max_length=256)
    launch_local: bool = False

class CoolBedNowRequest(BaseModel):
    arm: bool = True
    target_c: float | None = None

    @field_validator("target_c")
    @classmethod
    def _val_cool_target_c(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 15.0, 120.0, "target_c")

class ClearPlateRequest(BaseModel):
    washed_pei: bool = False

class MaintenanceUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    interval_hours: float | None = None
    icon: str | None = None
    enabled: bool | None = None

    @field_validator("interval_hours")
    @classmethod
    def _val_maint_upd_interval(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 1.0, 50000.0, "interval_hours")

class CatalogColorCreateIn(BaseModel):
    manufacturer: str
    material: str
    color_name: str
    hex_color: str = "#888888"

class BackupRunPayload(BaseModel):
    include_thumbnails: bool | None = None
    custom_dir: str | None = None

class CsvExportDiskPayload(BaseModel):
    kind: str = "all"  # "all" | "prints" | "spools" | "orders"
    target_dir: str | None = None
    delimiter: str | None = None

class RevealPathPayload(BaseModel):
    path: str

async def _build_archived_calibration_preview(conn: Any, settings: dict[str, Any], selected_ids: set[int] | None = None) -> dict[str, Any]:
    """Non-destructive preview of safe self-calibration from archived spools (>=500 g used, realistic 1..80 g residual, <=12% drift).

    Supports BOTH:
    - Spools archived with residual 1..80 g (`archived_residual`), AND
    - Spools finished to 0 g (`empty_spool` log in `spool_usage_logs`, recovering `pre_finish_used = label_weight - residual_g`).

    Double-count protection: when `use_density_correction == true` and an archived spool has density != 1.24 g/cm³
    (e.g. PLA Matte 1.32) with no prior density-corrected prints recorded, the observed drift is adjusted by
    `density / 1.24` so the density gap is not counted a second time into the waste multiplier.
    """
    cur = await conn.execute(
        "SELECT * FROM spools WHERE archived = 1 ORDER BY updated_at ASC, id ASC"
    )
    rows = await cur.fetchall()
    cur_global = _float_set(settings, "waste_multiplier_pct", 2.0)
    cur_mat_factors = _parse_json_dict_setting(settings, "material_waste_factors_json")
    use_density_corr = _bool_set(settings, "use_density_correction", True)

    sim_global = cur_global
    sim_mat_factors = json.loads(json.dumps(cur_mat_factors))
    qualified: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for r in rows:
        sid = int(r["id"])
        if selected_ids is not None and sid not in selected_ids:
            continue
        r_keys = set(r.keys())
        label_w = float(r["label_weight"] or 1000.0)
        used_w = float(r["weight_used"] or 0.0)
        residual_g = round(label_w - used_w, 1)
        residual_source = "archived_residual"
        if residual_g < 1.0:
            # Spools closed via "Finish / 0 g" store the pre-finish residual in spool_usage_logs (source = 'empty_spool').
            cur_es = await conn.execute(
                "SELECT grams_used FROM spool_usage_logs WHERE spool_id = ? AND source = 'empty_spool' ORDER BY id DESC LIMIT 1",
                (sid,),
            )
            es_row = await cur_es.fetchone()
            if es_row is not None and es_row["grams_used"] is not None:
                es_res = round(float(es_row["grams_used"] or 0.0), 1)
                if es_res > 0.0:
                    residual_g = es_res
                    used_w = round(max(0.0, label_w - es_res), 1)
                    residual_source = "empty_spool"

        raw_dens = r["density_g_cm3"] if ("density_g_cm3" in r_keys and r["density_g_cm3"] is not None) else None
        spool_density = (
            float(raw_dens)
            if (raw_dens is not None and 0.6 <= float(raw_dens) <= 3.0)
            else default_density_for_material(r["material"] or "PLA", r["subtype"] or "")
        )
        mkey = normalize_material_cal_key(r["material"] or "PLA", r["subtype"] or "")
        source_label_pl = "zakończona 0 g (empty_spool)" if residual_source == "empty_spool" else "archiwalna resztka"
        source_label_en = "finished 0 g (empty_spool)" if residual_source == "empty_spool" else "archived residual"
        base_info = {
            "id": sid,
            "brand": r["brand"] or "",
            "material": r["material"] or "PLA",
            "subtype": r["subtype"] or "",
            "color_name": r["color_name"] or "",
            "material_key": mkey,
            "label_weight": label_w,
            "weight_used": round(used_w, 1),
            "residual_g": residual_g,
            "raw_residual_g": residual_g,
            "residual_source": residual_source,
            "source_label_pl": source_label_pl,
            "source_label_en": source_label_en,
            "density_g_cm3": round(spool_density, 3),
            "density_adjusted": False,
            "density_ratio": round(spool_density / 1.24, 4),
        }
        # Archived residuals cannot be bound to the period since the last weighing.
        if _bool_set(settings, "per_nozzle_calibration", True):
            skipped.append({**base_info, "reason": "unknown_nozzle"})
            continue
        if used_w < 500.0:
            skipped.append({**base_info, "reason": "used_under_500g"})
            continue
        if residual_g < 1.0 or residual_g > 80.0:
            skipped.append({**base_info, "reason": "residual_outside_1_80g"})
            continue

        # Only keep raw residual; never blindly assume archived spools were sliced at 1.24 g/cm³
        # (Bambu Studio / OrcaSlicer profiles for PLA Matte / PETG already use native density).
        eff_residual_g = residual_g

        obs_pct = round((eff_residual_g / used_w) * 100.0, 2)
        if abs(obs_pct) > 12.0:
            skipped.append({**base_info, "reason": "outlier_over_12pct", "observed_extra_pct": obs_pct})
            continue

        exp_rem_in = max(0.0, eff_residual_g)
        meas_rem_in = max(0.0, -eff_residual_g)
        g_res = compute_self_calibrated_waste_pct(
            sim_global,
            expected_remaining_g=exp_rem_in,
            measured_remaining_g=meas_rem_in,
            grams_used_since_last_weigh=used_w,
            min_sample_g=500.0,
            max_outlier_pct=12.0,
            ema_alpha=0.28,
            min_pct=0.0,
            max_pct=6.0,
        )
        if g_res.get("updated"):
            sim_global = float(g_res["new_waste_pct"])
        sim_mat_factors, m_res = update_material_waste_factors(
            sim_mat_factors,
            r["material"] or "PLA",
            r["subtype"] or "",
            cur_global,
            expected_remaining_g=exp_rem_in,
            measured_remaining_g=meas_rem_in,
            grams_used_since_last_weigh=used_w,
            timestamp_str=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            min_sample_g=500.0,
            max_outlier_pct=12.0,
            ema_alpha=0.28,
        )
        qualified.append({
            **base_info,
            "observed_extra_pct": obs_pct,
            "material_new_waste_pct": m_res.get("new_waste_pct"),
        })

    return {
        "ok": True,
        "qualified_count": len(qualified),
        "skipped_count": len(skipped),
        "qualified_spools": qualified,
        "skipped_spools": skipped,
        "current_global_waste_pct": round(cur_global, 2),
        "proposed_global_waste_pct": round(sim_global, 2),
        "current_material_waste_factors": cur_mat_factors,
        "proposed_material_waste_factors": sim_mat_factors,
        "use_density_correction": use_density_corr,
        "retroactive_changes": False,
    }

async def _build_accounting_repair_preview(
    conn: Any,
    settings: dict[str, Any],
    *,
    target_waste_pct: float = 2.0,
    reset_ema: bool = True,
    selected_spool_ids: set[int] | None = None,
) -> dict[str, Any]:
    """Read-only BEFORE / AFTER audit of active spools & deducted prints affected by historical v2 over-deduction.

    Recalculates ONLY genuinely over-deducted prints (never inflates past prints, skips prints before `last_weighed_at`,
    and is 100% idempotent once applied):
    1. Removes unverified density ratios (e.g. blind 1.32/1.24 = +6.45% on Bambu PLA Matte without proven G-code mismatch)
    2. Removes double-counted static + M983 startup overhead (`2.45 g -> 1.5 g`)
    3. Removes duplicate AMS color-change waste when slicer/Cloud weight already includes flush/prime tower
    4. Re-computes prints charged at a poisoned high EMA waste factor (e.g. 3.2%) down to `target_waste_pct` (default 2.0%)
    """
    clean_waste_pct = round(max(0.0, min(15.0, float(target_waste_pct if target_waste_pct is not None else 2.0))), 2)
    cur_global_waste = round(_float_set(settings, "waste_multiplier_pct", 2.0), 2)
    per_print_overhead_g = max(0.0, _float_set(settings, "per_print_overhead_g", 1.5))
    cur_cal_samples = _int_set(settings, "waste_calibration_samples", 0)
    cur_last_drift = round(_float_set(settings, "waste_last_drift_g", 0.0), 1)
    cur_mat_factors = _parse_json_dict_setting(settings, "material_waste_factors_json")
    default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)

    cur_sp = await conn.execute("SELECT * FROM spools WHERE COALESCE(archived, 0) = 0 ORDER BY id ASC")
    sp_rows = await cur_sp.fetchall()
    spools_by_id: dict[int, Any] = {}
    for sr in sp_rows:
        sid = int(sr["id"])
        if selected_spool_ids is not None and sid not in selected_spool_ids:
            continue
        spools_by_id[sid] = sr

    from .filament_catalog import resolve_bambu_rfid_color_name

    cat_rows_bambu: list[tuple[str, str, str, str]] = []
    try:
        cur_cb = await conn.execute(
            "SELECT manufacturer, material, color_name, hex_color FROM color_catalog WHERE LOWER(manufacturer) LIKE '%bambu%'"
        )
        cat_rows_bambu = [
            (str(r["manufacturer"]), str(r["material"]), str(r["color_name"]), str(r["hex_color"]))
            for r in await cur_cb.fetchall()
        ]
    except Exception:
        cat_rows_bambu = []

    spool_acc: dict[int, dict[str, Any]] = {}
    for sid, sr in spools_by_id.items():
        sr_keys = set(sr.keys())
        label_w = float(sr["label_weight"] or 1000.0)
        used_w = round(float(sr["weight_used"] or 0.0), 2)
        sp_dens = (
            float(sr["density_g_cm3"])
            if ("density_g_cm3" in sr_keys and sr["density_g_cm3"] is not None and 0.6 <= float(sr["density_g_cm3"]) <= 3.0)
            else default_density_for_material(sr["material"] or "PLA", sr["subtype"] or "")
        )
        raw_brand = str(sr["brand"] or "").strip()
        raw_cname = str(sr["color_name"] or "").strip()
        is_bambu_sp = ("bambu" in raw_brand.lower()) or bool(sr["is_rfid"] if "is_rfid" in sr_keys else 0)
        color_after = ""
        if is_bambu_sp and (not raw_cname or raw_cname.startswith("#")):
            cand_cname = resolve_bambu_rfid_color_name(
                normalize_rgba(sr["rgba"]),
                material=str(sr["material"] or "PLA"),
                subtype=str(sr["subtype"] or ""),
                extra_catalog=cat_rows_bambu,
            )
            if cand_cname and not cand_cname.startswith("#"):
                color_after = cand_cname
        spool_acc[sid] = {
            "spool_id": sid,
            "name": " ".join(x for x in [sr["brand"], sr["material"], sr["subtype"], sr["color_name"]] if x).strip() or f"Spool #{sid}",
            "material": sr["material"] or "PLA",
            "subtype": sr["subtype"] or "",
            "hex": hex6(normalize_rgba(sr["rgba"])),
            "label_weight": label_w,
            "spool_density": sp_dens,
            "cost_per_kg": float(sr["cost_per_kg"]) if sr["cost_per_kg"] is not None else default_cost_kg,
            "last_weighed_at": str(sr["last_weighed_at"] or "").strip() if "last_weighed_at" in sr_keys else "",
            "before_weight_used_g": used_w,
            "before_theoretical_remaining_g": round(label_w - used_w, 1),
            "before_remaining_g": round(max(0.0, label_w - used_w), 1),
            "recovered_g": 0.0,
            "density_saved_g": 0.0,
            "waste_saved_g": 0.0,
            "overhead_saved_g": 0.0,
            "ams_saved_g": 0.0,
            "prints_affected": 0,
            "color_before": raw_cname if color_after else "",
            "color_after": color_after,
        }

    cur_pr = await conn.execute(
        """
        SELECT id, title, source, status, filament_grams, planned_grams, purge_grams,
               slot_breakdown_json, completed_at, created_at
        FROM prints
        WHERE COALESCE(grams_deducted, 0) = 1
          AND slot_breakdown_json IS NOT NULL
          AND slot_breakdown_json != ''
        ORDER BY id ASC
        """
    )
    pr_rows = await cur_pr.fetchall()
    print_patches: list[dict[str, Any]] = []
    affected_print_ids: set[int] = set()

    for pr in pr_rows:
        try:
            bds = json.loads(pr["slot_breakdown_json"])
        except Exception:
            continue
        if not isinstance(bds, list) or not bds:
            continue

        pr_ts = str(pr["completed_at"] or pr["created_at"] or "").strip()
        pr_source = str(pr["source"] or "").lower()
        pr_purge_g = float(pr["purge_grams"] or 0.0)
        pr_planned_total = float(pr["planned_grams"] or 0.0)
        new_bds: list[dict[str, Any]] = []
        pr_changed = False
        pr_usage_deltas: list[tuple[int, float, float]] = []  # (spool_id, old_g, new_g)

        for idx_bd, raw_bd in enumerate(bds):
            if not isinstance(raw_bd, dict):
                new_bds.append(raw_bd)
                continue
            bd = dict(raw_bd)
            sid_val = bd.get("spool_id")
            try:
                sid = int(sid_val) if sid_val is not None else 0
            except (TypeError, ValueError):
                sid = 0
            old_g = round(float(bd.get("grams") or 0.0), 2)
            if sid <= 0 or sid not in spool_acc or old_g <= 0.0:
                new_bds.append(bd)
                continue

            sp_info = spool_acc[sid]
            # Never retroactively touch prints that happened BEFORE a physical scale weigh-in!
            if sp_info["last_weighed_at"] and pr_ts and pr_ts <= sp_info["last_weighed_at"]:
                new_bds.append(bd)
                continue

            ac = bd.get("accounting") if isinstance(bd.get("accounting"), dict) else None
            new_g = old_g
            new_acct = dict(ac) if ac else None
            d_save = 0.0
            w_save = 0.0
            ov_save = 0.0
            ams_save = 0.0

            if ac is not None:
                base_g = float(ac.get("base_slicer_g") or ac.get("raw_g") or 0.0)
                if base_g > 0.0:
                    old_dens = float(ac.get("density_factor") or ac.get("density_ratio") or 1.0)
                    old_ov = float(ac.get("startup_overhead_g") or ac.get("overhead_g") or 0.0)
                    ov_src = str(ac.get("overhead_source") or "static_fallback")
                    old_ams = float(ac.get("ams_waste_g") or ac.get("ams_swap_waste_g") or 0.0)
                    old_wpct = float(ac.get("waste_pct") or 0.0)
                    old_swaps = int(ac.get("ams_swaps") or 0)

                    # 1. Density: keep != 1.0 ONLY when proven real slicer_density_g_cm3 differed > 0.01 g/cm³
                    sl_d_raw = ac.get("slicer_density_g_cm3")
                    d_src = str(ac.get("density_source") or "")
                    proven_mismatch = False
                    if sl_d_raw is not None and d_src in ("gcode_filament_density", "3mf_project_settings"):
                        try:
                            sl_d_f = float(sl_d_raw)
                            if 0.6 <= sl_d_f <= 3.0 and round(abs(sp_info["spool_density"] - sl_d_f), 4) > 0.01:
                                proven_mismatch = True
                        except (TypeError, ValueError):
                            proven_mismatch = False
                    new_dens = old_dens if proven_mismatch else 1.0
                    new_d_src = d_src if proven_mismatch else "repaired_no_slicer_mismatch"

                    # 2. Startup overhead: fix static_fallback double-count (e.g. 1.5 + 0.95 = 2.45 g -> 1.5 g)
                    new_ov = per_print_overhead_g if (ov_src == "static_fallback" and old_ov > per_print_overhead_g + 0.05) else old_ov
                    # 3. AMS color-change waste: skip when slicer/Cloud already includes flush/prime tower
                    flush_included = pr_purge_g > 0.05 or pr_source in ("cloud", "hybrid")
                    new_ams_per = 0.0 if flush_included else (old_ams / max(1, old_swaps) if old_swaps > 0 else 0.0)
                    # 4. Waste %: bring poisoned high EMA % down to clean_waste_pct (never increase!)
                    new_wpct = min(old_wpct, clean_waste_pct) if old_wpct > 0.0 else 0.0

                    cand_g, cand_acct = build_filament_accounting_breakdown(
                        base_g,
                        waste_multiplier_pct=new_wpct,
                        waste_source="repaired_clean" if new_wpct < old_wpct else str(ac.get("waste_source") or "global"),
                        startup_overhead_g=new_ov,
                        add_overhead=(new_ov > 0.0),
                        overhead_source=ov_src if new_ov > 0.0 else "none",
                        flow_cali_active=bool(ac.get("flow_cali_active", False)),
                        density_ratio=new_dens,
                        density_meta={
                            "spool_density_g_cm3": round(sp_info["spool_density"], 3),
                            "slicer_density_g_cm3": sl_d_raw if proven_mismatch else None,
                            "density_factor": new_dens,
                            "density_source": new_d_src,
                            "applied": proven_mismatch,
                        },
                        ams_changes_count=old_swaps if not flush_included else 0,
                        ams_change_waste_g=new_ams_per,
                        ams_waste_skipped_reason="repaired_flush_included" if (flush_included and old_ams > 0.0) else str(ac.get("ams_waste_skipped_reason") or ""),
                    )
                    if old_g > cand_g + 0.04:
                        new_g = cand_g
                        new_acct = cand_acct
                        d_save = max(0.0, round(base_g * (old_dens - new_dens), 2))
                        w_save = max(0.0, round(base_g * old_dens * (old_wpct / 100.0) - base_g * new_dens * (new_wpct / 100.0), 2))
                        ov_save = max(0.0, round(old_ov - new_ov, 2))
                        ams_save = max(0.0, round(old_ams - cand_acct["ams_waste_g"], 2))
            else:
                # Older Bambu Cloud / LAN print without `accounting` dict: use saved `planned_grams`!
                base_g = float(bd.get("planned_grams") or 0.0)
                if base_g <= 0.0 and len(bds) == 1 and pr_planned_total > 0.0:
                    base_g = pr_planned_total
                if base_g > 0.0 and old_g > base_g:
                    clean_ov = per_print_overhead_g if idx_bd == 0 else 0.0
                    cand_g, cand_acct = build_filament_accounting_breakdown(
                        base_g,
                        waste_multiplier_pct=clean_waste_pct,
                        waste_source="repaired_clean",
                        startup_overhead_g=clean_ov,
                        add_overhead=(clean_ov > 0.0),
                        overhead_source="cloud_static_fallback" if clean_ov > 0.0 else "none",
                        density_ratio=1.0,
                        density_meta={
                            "spool_density_g_cm3": round(sp_info["spool_density"], 3),
                            "slicer_density_g_cm3": None,
                            "density_factor": 1.0,
                            "density_source": "repaired_no_slicer_meta",
                            "applied": False,
                        },
                        ams_changes_count=0,
                        ams_change_waste_g=0.0,
                        ams_waste_skipped_reason="repaired_flush_included",
                    )
                    if old_g > cand_g + 0.04:
                        new_g = cand_g
                        new_acct = cand_acct
                        excess = round(old_g - cand_g, 2)
                        # Attribute excess cleanly (density gap if spool_density > 1.25 and old_g matches ~density/1.24, else waste/overhead)
                        est_dens_gap = round(base_g * max(0.0, sp_info["spool_density"] / 1.24 - 1.0), 2) if sp_info["spool_density"] > 1.25 else 0.0
                        if est_dens_gap > 0.1 and excess >= est_dens_gap * 0.7:
                            d_save = min(excess, est_dens_gap)
                            w_save = round(max(0.0, excess - d_save), 2)
                        else:
                            w_save = excess

            if new_g < old_g - 0.04:
                delta_g = round(old_g - new_g, 2)
                bd["grams"] = new_g
                bd["cost_pln"] = round((new_g / 1000.0) * sp_info["cost_per_kg"], 2)
                if new_acct is not None:
                    bd["accounting"] = new_acct
                sp_info["recovered_g"] = round(sp_info["recovered_g"] + delta_g, 2)
                sp_info["density_saved_g"] = round(sp_info["density_saved_g"] + d_save, 2)
                sp_info["waste_saved_g"] = round(sp_info["waste_saved_g"] + w_save, 2)
                sp_info["overhead_saved_g"] = round(sp_info["overhead_saved_g"] + ov_save, 2)
                sp_info["ams_saved_g"] = round(sp_info["ams_saved_g"] + ams_save, 2)
                sp_info["prints_affected"] += 1
                pr_changed = True
                pr_usage_deltas.append((sid, old_g, new_g))
            new_bds.append(bd)

        if pr_changed:
            affected_print_ids.add(int(pr["id"]))
            new_tot_g = round(sum(float(x.get("grams") or 0.0) for x in new_bds if isinstance(x, dict)), 2)
            new_tot_cost = round(sum(float(x.get("cost_pln") or 0.0) for x in new_bds if isinstance(x, dict)), 2)
            print_patches.append(
                {
                    "print_id": int(pr["id"]),
                    "new_bds_json": json.dumps(new_bds, ensure_ascii=False),
                    "new_filament_grams": new_tot_g,
                    "new_cost_pln": new_tot_cost,
                    "usage_deltas": pr_usage_deltas,
                }
            )

    affected_spools: list[dict[str, Any]] = []
    total_recovered_g = 0.0
    color_fixes_count = 0
    for sid, info in spool_acc.items():
        has_color_fix = bool(info.get("color_after"))
        if info["recovered_g"] <= 0.04 and not has_color_fix:
            continue
        if has_color_fix:
            color_fixes_count += 1
        after_used = round(max(0.0, info["before_weight_used_g"] - info["recovered_g"]), 2)
        actual_rec = round(info["before_weight_used_g"] - after_used, 2)
        after_theo_rem = round(info["label_weight"] - after_used, 1)
        after_rem = round(max(0.0, after_theo_rem), 1)
        total_recovered_g = round(total_recovered_g + actual_rec, 2)
        affected_spools.append(
            {
                "spool_id": sid,
                "name": info["name"],
                "material": info["material"],
                "subtype": info["subtype"],
                "hex": info["hex"],
                "label_weight": info["label_weight"],
                "prints_affected": info["prints_affected"],
                "before_weight_used_g": info["before_weight_used_g"],
                "after_weight_used_g": after_used,
                "before_remaining_g": info["before_remaining_g"],
                "after_remaining_g": after_rem,
                "before_theoretical_remaining_g": info["before_theoretical_remaining_g"],
                "after_theoretical_remaining_g": after_theo_rem,
                "recovered_g": actual_rec,
                "density_saved_g": info["density_saved_g"],
                "waste_saved_g": info["waste_saved_g"],
                "overhead_saved_g": info["overhead_saved_g"],
                "ams_saved_g": info["ams_saved_g"],
                "color_before": info.get("color_before") or "",
                "color_after": info.get("color_after") or "",
            }
        )

    ema_needs_reset = bool(
        reset_ema
        and (
            abs(cur_global_waste - clean_waste_pct) > 0.005
            or cur_cal_samples > 0
            or abs(cur_last_drift) > 0.05
            or bool(cur_mat_factors)
        )
    )
    return {
        "ok": True,
        "target_waste_pct": clean_waste_pct,
        "reset_ema": bool(reset_ema),
        "ema_needs_reset": ema_needs_reset,
        "ema_before": {
            "waste_multiplier_pct": cur_global_waste,
            "calibration_samples": cur_cal_samples,
            "last_drift_g": cur_last_drift,
            "material_waste_factors": cur_mat_factors,
        },
        "ema_after": {
            "waste_multiplier_pct": clean_waste_pct if reset_ema else cur_global_waste,
            "calibration_samples": 0 if reset_ema else cur_cal_samples,
            "last_drift_g": 0.0 if reset_ema else cur_last_drift,
            "material_waste_factors": {} if reset_ema else cur_mat_factors,
        },
        "affected_spools_count": len(affected_spools),
        "affected_prints_count": len(affected_print_ids),
        "color_fixes_count": color_fixes_count,
        "total_recovered_g": total_recovered_g,
        "affected_spools": affected_spools,
        "_print_patches": print_patches,
    }

async def _apply_accounting_repair(
    conn: Any,
    settings: dict[str, Any],
    *,
    target_waste_pct: float = 2.0,
    reset_ema: bool = True,
    selected_spool_ids: set[int] | None = None,
) -> dict[str, Any]:
    """Execute the idempotent accounting repair transaction inside `conn`."""
    preview = await _build_accounting_repair_preview(
        conn,
        settings,
        target_waste_pct=target_waste_pct,
        reset_ema=reset_ema,
        selected_spool_ids=selected_spool_ids,
    )
    patches = preview.pop("_print_patches", [])
    nothing_to_do = (preview["affected_spools_count"] <= 0) and (not preview["ema_needs_reset"])
    if nothing_to_do:
        return {**preview, "applied": False}

    for pt in patches:
        await conn.execute(
            """
            UPDATE prints
            SET slot_breakdown_json = ?,
                filament_grams = ?,
                cost_pln = ?
            WHERE id = ?
            """,
            (pt["new_bds_json"], pt["new_filament_grams"], pt["new_cost_pln"], pt["print_id"]),
        )
        for sid, _old_g, new_g in pt["usage_deltas"]:
            await conn.execute(
                """
                UPDATE spool_usage_logs
                SET grams_used = ?
                WHERE print_id = ? AND spool_id = ?
                """,
                (new_g, pt["print_id"], sid),
            )

    for sp_item in preview["affected_spools"]:
        rec_g = float(sp_item["recovered_g"] or 0.0)
        sid = int(sp_item["spool_id"])
        col_after = str(sp_item.get("color_after") or "").strip()
        if col_after:
            await conn.execute(
                """
                UPDATE spools
                SET weight_used = ?,
                    grams_used_since_last_weigh = ROUND(MAX(0.0, COALESCE(grams_used_since_last_weigh, 0.0) - ?), 2),
                    color_name = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (float(sp_item["after_weight_used_g"]), rec_g, col_after, sid),
            )
        else:
            await conn.execute(
                """
                UPDATE spools
                SET weight_used = ?,
                    grams_used_since_last_weigh = ROUND(MAX(0.0, COALESCE(grams_used_since_last_weigh, 0.0) - ?), 2),
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (float(sp_item["after_weight_used_g"]), rec_g, sid),
            )

    if preview["ema_needs_reset"]:
        clean_pct = float(preview["target_waste_pct"])
        await set_setting(conn, "waste_multiplier_pct", f"{clean_pct:.2f}")
        await set_setting(conn, "waste_calibration_samples", "0")
        await set_setting(conn, "waste_last_drift_g", "0.0")
        await set_setting(conn, "waste_last_calibrated_at", "")
        await set_setting(conn, "material_waste_factors_json", "{}")

    logger.info(
        "[AccountingRepair] Applied repair: %d spools (+%.2fg recovered across %d prints, %d color fixes), ema_reset=%s (target=%.2f%%)",
        preview["affected_spools_count"],
        preview["total_recovered_g"],
        preview["affected_prints_count"],
        preview.get("color_fixes_count", 0),
        preview["ema_needs_reset"],
        preview["target_waste_pct"],
    )
    return {**preview, "applied": True}

def _plate_busy() -> bool:
    return str(hub.state.get("gcode_state") or "").upper() in {
        "RUNNING", "PAUSE", "PAUSED", "PREPARE", "SLICING", "PRINTING", "RESUME",
    }


def _session_effective_slot_spools(sess: Any) -> dict[tuple[int, int], int]:
    """Return the effective currently-active spool ID per (ams_id, slot_id) for an active session,
    accounting for mid-print reassignments recorded in `assign_log`."""
    snap = getattr(sess, "slot_snapshot", None) or {}
    eff: dict[tuple[int, int], int] = {
        (int(k[0]), int(k[1])): int(v)
        for k, v in snap.items()
        if v is not None
    }
    for _lay, tp, sid in getattr(sess, "assign_log", None) or []:
        if tp is not None and sid is not None:
            try:
                eff[(int(tp[0]), int(tp[1]))] = int(sid)
            except (TypeError, ValueError):
                continue
    return eff


def _iter_active_print_sessions() -> list[Any]:
    sessions: list[Any] = []
    seen_ids: set[int] = set()
    act = getattr(hub, "_active_session", None)
    if act is not None and not getattr(act, "finalized", False):
        sessions.append(act)
        seen_ids.add(id(act))
    for attr in ("_sessions", "_printer_sessions"):
        mp = getattr(hub, attr, None)
        if isinstance(mp, dict):
            for s in mp.values():
                if s is not None and not getattr(s, "finalized", False) and id(s) not in seen_ids:
                    sessions.append(s)
                    seen_ids.add(id(s))
    return sessions


def _is_spool_actively_printing(spool_id: int) -> bool:
    # A different printer can still be printing while the one on screen is idle.
    # If a spool was already swapped out mid-print (replaced in every slot via assign_log),
    # it is no longer actively feeding and may be marked empty/finished safely.
    for sess in _iter_active_print_sessions():
        eff = _session_effective_slot_spools(sess)
        if spool_id in eff.values():
            return True
        if int(getattr(sess, "mounted_spool_id", 0) or 0) == spool_id:
            ext_key = (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
            if ext_key not in eff or eff[ext_key] == spool_id:
                return True
    return False

class SpoolUndoFinishRequest(BaseModel):
    previous_weight_used_g: float | None = None
    previous_grams_used_since_last_weigh: float | None = None
    previous_last_weighed_at: str | None = None
    usage_log_id: int | None = None
    calibration_revision: str | None = None
    revert_calibration: bool = False
    previous_waste_multiplier_pct: float | None = None
    previous_waste_calibration_samples: int | None = None
    previous_waste_last_calibrated_at: str | None = None
    previous_waste_last_drift_g: float | None = None
    previous_material_waste_factors_json: str | None = None

    @field_validator("previous_weight_used_g")
    @classmethod
    def _v_prev_used(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100000.0, "previous_weight_used_g")

    @field_validator("previous_grams_used_since_last_weigh")
    @classmethod
    def _v_prev_since_weigh(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100000.0, "previous_grams_used_since_last_weigh")

    @field_validator("previous_waste_multiplier_pct")
    @classmethod
    def _v_prev_waste_pct(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 15.0, "previous_waste_multiplier_pct")

    @field_validator("previous_waste_last_drift_g")
    @classmethod
    def _v_prev_drift(cls, v: float | None) -> float | None:
        return _check_finite_float(v, -50000.0, 50000.0, "previous_waste_last_drift_g")

    @field_validator("previous_waste_calibration_samples")
    @classmethod
    def _v_prev_samples(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 0, 1000000, "previous_waste_calibration_samples")

async def _finish_spool_impl(
    spool_id: int,
    skip_calibration: bool = False,
    allow_during_pause_swap: bool = False,
):
    if not allow_during_pause_swap and _is_spool_actively_printing(spool_id):
        raise HTTPException(status_code=409, detail="Cannot finish a spool currently loaded in an active print.")
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Spool not found")

        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        row_keys = set(row.keys())
        is_refill = bool(row["is_refill"]) if "is_refill" in row_keys else False
        if int(row["archived"] or 0) == 1:
            await conn.rollback()
            out_existing = _serialize_spool(row, default_cost_kg, None, settings)
            return {
                "ok": True,
                "already_archived": True,
                "spool_id": spool_id,
                "previous_remaining_g": 0.0,
                "previous_weight_used_g": round(float(row["weight_used"] or 0.0), 2),
                "final_weight_used_g": round(float(row["weight_used"] or 0.0), 2),
                "drift_g": 0.0,
                "reusable_spool_added": False,
                "waste_calibration": None,
                "spool": out_existing,
            }

        label_w = float(row["label_weight"] or 1000.0)
        prev_used_w = float(row["weight_used"] or 0.0)
        expected_remaining_raw = label_w - prev_used_w
        expected_remaining = round(max(0.0, expected_remaining_raw), 2)
        raw_since_weigh = float(row["grams_used_since_last_weigh"] or 0.0) if "grams_used_since_last_weigh" in row_keys else 0.0
        prev_last_weighed_at = row["last_weighed_at"] if "last_weighed_at" in row_keys else None
        has_last_weigh = bool(prev_last_weighed_at)
        since_weigh_g = raw_since_weigh if (has_last_weigh or raw_since_weigh > 0.0) else prev_used_w

        # Atomically claim the active spool row so concurrent/double clicks never double-calibrate or double-log
        final_used_w = round(max(label_w, prev_used_w), 2)
        cur_claim = await conn.execute(
            """
            UPDATE spools
            SET weight_used = ?,
                grams_used_since_last_weigh = 0.0,
                last_weighed_at = datetime('now'),
                drying_started_at = NULL,
                drying_until = NULL,
                drying_target_temp = NULL,
                archived = 1,
                updated_at = datetime('now')
            WHERE id = ? AND COALESCE(archived, 0) = 0
            """,
            (final_used_w, spool_id),
        )
        if (cur_claim.rowcount or 0) != 1:
            await conn.rollback()
            cur_chk = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
            row_chk = await cur_chk.fetchone()
            out_existing = _serialize_spool(row_chk, default_cost_kg, None, settings) if row_chk else None
            return {
                "ok": True,
                "already_archived": True,
                "spool_id": spool_id,
                "previous_remaining_g": 0.0,
                "previous_weight_used_g": round(prev_used_w, 2),
                "final_weight_used_g": final_used_w,
                "drift_g": 0.0,
                "reusable_spool_added": False,
                "waste_calibration": None,
                "spool": out_existing,
            }

        prev_cal_waste_pct = _float_set(settings, "waste_multiplier_pct", 2.0)
        prev_cal_samples = _int_set(settings, "waste_calibration_samples", 0)
        prev_cal_at = settings.get("waste_last_calibrated_at") or ""
        prev_cal_drift = _float_set(settings, "waste_last_drift_g", 0.0)
        prev_mat_waste_json = settings.get("material_waste_factors_json") or "{}"

        # If this spool ran out mid-print and was already swapped out of an active session,
        # skip EMA calibration (its layers from the in-flight print haven't finalized yet) and
        # register it in `finished_swap_spools` so finalization preserves it in the breakdown
        # without double-deducting an already-zeroed reel.
        swapped_sessions = [
            sess
            for sess in _iter_active_print_sessions()
            if spool_id in (getattr(sess, "slot_snapshot", None) or {}).values()
            or any(int(sid or 0) == spool_id for _, _, sid in (getattr(sess, "assign_log", None) or []))
        ]
        eff_skip_calibration = bool(skip_calibration or swapped_sessions)

        from .services.calibration import calibrate
        waste_cal, mat_waste_cal = await calibrate(
            conn, settings, row, expected_remaining_raw, 0., since_weigh_g, skip=eff_skip_calibration)

        # Reconcile remaining grams into spool_usage_logs so usage history sums cleanly to 100% of spool
        usage_log_id: int | None = None
        if expected_remaining >= 0.05:
            unit_cost = float(row["cost_per_kg"]) if row["cost_per_kg"] is not None else default_cost_kg
            delta_cost = round((expected_remaining / 1000.0) * unit_cost, 2)
            cur_ul = await conn.execute(
                """
                INSERT INTO spool_usage_logs (
                    spool_id, print_id, printer_id, print_title,
                    grams_used, cost_pln, status, source, created_at
                ) VALUES (?, NULL, NULL, ?, ?, ?, 'completed', 'empty_spool', datetime('now'))
                """,
                (spool_id, "Spool finished (0 g calibration)", expected_remaining, delta_cost),
            )
            usage_log_id = int(cur_ul.lastrowid) if cur_ul.lastrowid else None

        # Record cloud tombstone so Bambu Cloud never resurrects finished/archived spools
        if row["cloud_spool_id"]:
            await conn.execute(
                "INSERT OR IGNORE INTO deleted_cloud_spools (cloud_spool_id) VALUES (?)",
                (int(row["cloud_spool_id"]),),
            )

        # Unmount from AMS slots, printers, and queue
        await conn.execute("DELETE FROM slot_assignments WHERE spool_id = ?", (spool_id,))
        await conn.execute(
            "UPDATE printers SET mounted_spool_id = NULL, updated_at = datetime('now') WHERE mounted_spool_id = ?",
            (spool_id,),
        )
        await conn.commit()

        if swapped_sessions:
            from .services.active_feed import save_feed
            for sess_sw in swapped_sessions:
                sess_sw.finished_swap_spools.add(int(spool_id))
                try:
                    await save_feed(sess_sw)
                except Exception:
                    pass

        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        out_sp = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        await hub.reload_active_printer_meta()
        await hub.broadcast("refresh")
        return {
            "ok": True,
            "spool_id": spool_id,
            "previous_remaining_g": expected_remaining,
            "previous_weight_used_g": round(prev_used_w, 2),
            "final_weight_used_g": final_used_w,
            "drift_g": round(expected_remaining_raw, 1),
            "reusable_spool_added": not is_refill,
            "waste_calibration": waste_cal,
            "material_waste_calibration": mat_waste_cal,
            "undo_snapshot": {
                "previous_weight_used_g": round(prev_used_w, 2),
                "previous_grams_used_since_last_weigh": round(raw_since_weigh, 2),
                "previous_last_weighed_at": prev_last_weighed_at,
                "usage_log_id": usage_log_id,
                "calibration_revision": json.dumps([settings.get(k) for k in (
                    "waste_calibration_samples", "waste_last_calibrated_at", "waste_multiplier_pct", "material_waste_factors_json")]),
                "revert_calibration": bool((waste_cal and waste_cal.get("updated")) or (mat_waste_cal and mat_waste_cal.get("updated"))),
                "previous_waste_multiplier_pct": prev_cal_waste_pct,
                "previous_waste_calibration_samples": prev_cal_samples,
                "previous_waste_last_calibrated_at": prev_cal_at,
                "previous_waste_last_drift_g": prev_cal_drift,
                "previous_material_waste_factors_json": prev_mat_waste_json,
            },
            "spool": out_sp,
        }
    finally:
        await conn.close()

async def _resolve_dryer_spool_row(
    conn: Any,
    spool_id: int,
    client_uuid: str | None = None,
    cloud_spool_id: int | None = None,
) -> Any:
    if spool_id and int(spool_id) > 0:
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (int(spool_id),))
        row = await cur.fetchone()
        if row is not None:
            return row
    c_uuid = (client_uuid or "").strip()
    if c_uuid:
        cur_u = await conn.execute("SELECT * FROM spools WHERE client_uuid = ? LIMIT 1", (c_uuid,))
        row = await cur_u.fetchone()
        if row is not None:
            return row
    if cloud_spool_id and int(cloud_spool_id) > 0:
        cur_c = await conn.execute("SELECT * FROM spools WHERE cloud_spool_id = ? LIMIT 1", (int(cloud_spool_id),))
        row = await cur_c.fetchone()
        if row is not None:
            return row
    return None

async def _load_all_drying_logs(
    conn: Any,
    spool_id: int | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    where_sql = "WHERE dl.spool_id = ?" if spool_id is not None else ""
    params: list[Any] = [int(spool_id)] if spool_id is not None else []
    params.append(max(1, min(50000, int(limit))))
    cur = await conn.execute(
        f"""
        SELECT dl.id, dl.spool_id, dl.dried_at, dl.duration_hours, dl.temp_c, dl.notes, dl.created_at,
               s.brand, s.material, s.subtype, s.color_name, s.rgba, s.archived
        FROM spool_drying_logs dl
        LEFT JOIN spools s ON s.id = dl.spool_id
        {where_sql}
        ORDER BY dl.dried_at DESC, dl.id DESC
        LIMIT ?
        """,
        params,
    )
    items: list[dict[str, Any]] = []
    for r in await cur.fetchall():
        d = dict(r)
        d["hex"] = hex6(d.get("rgba")) if d.get("rgba") else "#64748b"
        d["filament_label"] = format_spool_filament_label(d) or f"#{d['spool_id']}"
        d["spool_name"] = format_spool_display_name(d) or f"Spool #{d['spool_id']}"
        items.append(d)
    return items

class DryingLogsClearRequest(BaseModel):
    spool_id: int | None = None

async def _load_spool_usage_logs(
    conn: Any,
    spool_id: int | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Return enriched filament usage history rows joined with prints & printers (plus legacy fallback)."""
    lim = max(1, min(50000, int(limit or 200)))
    where_sql = "WHERE l.spool_id = ?" if spool_id is not None else ""
    params: tuple[Any, ...] = (int(spool_id), lim) if spool_id is not None else (lim,)
    cur = await conn.execute(
        f"""
        SELECT l.*,
               COALESCE(p.status, l.status, 'completed') AS print_status,
               p.duration_seconds AS duration_seconds,
               p.thumbnail_file AS thumbnail_file,
               COALESCE(pr.name, pr.model, '') AS printer_name,
               COALESCE(p.completed_at, p.started_at, l.created_at) AS event_time
        FROM spool_usage_logs l
        LEFT JOIN prints p ON p.id = l.print_id
        LEFT JOIN printers pr ON pr.id = COALESCE(l.printer_id, p.printer_id)
        {where_sql}
        ORDER BY COALESCE(p.completed_at, p.started_at, l.created_at) DESC, l.id DESC
        LIMIT ?
        """,
        params,
    )
    rows: list[dict[str, Any]] = []
    seen_print_ids: set[int] = set()
    for r in await cur.fetchall():
        d = dict(r)
        thumb = d.pop("thumbnail_file", None)
        d["thumbnail_url"] = f"/thumbnails/{thumb}" if thumb else None
        if d.get("print_id"):
            seen_print_ids.add(int(d["print_id"]))
        rows.append(d)

    # Fallback for legacy / pre-ledger prints linked via prints.slot_breakdown_json without a spool_usage_logs entry
    if spool_id is not None and len(rows) < lim:
        sid_int = int(spool_id)
        cur_leg = await conn.execute(
            """
            SELECT p.id AS print_id, p.printer_id, p.title AS print_title,
                   p.cost_pln, p.status AS print_status, p.source AS print_source,
                   p.duration_seconds, p.thumbnail_file, p.slot_breakdown_json,
                   COALESCE(pr.name, pr.model, '') AS printer_name,
                   COALESCE(p.completed_at, p.started_at, p.created_at) AS event_time,
                   COALESCE(p.completed_at, p.started_at, p.created_at) AS created_at
            FROM prints p
            LEFT JOIN printers pr ON pr.id = p.printer_id
            WHERE p.slot_breakdown_json IS NOT NULL
              AND json_valid(p.slot_breakdown_json)
              AND EXISTS (
                  SELECT 1 FROM json_each(p.slot_breakdown_json) je
                  WHERE CAST(json_extract(je.value, '$.spool_id') AS INTEGER) = ?
              )
            ORDER BY COALESCE(p.completed_at, p.started_at, p.created_at) DESC, p.id DESC
            LIMIT ?
            """,
            (sid_int, lim),
        )
        for lr in await cur_leg.fetchall():
            pid = int(lr["print_id"])
            if pid in seen_print_ids:
                continue
            try:
                bd_list = json.loads(lr["slot_breakdown_json"] or "[]")
            except Exception:
                continue
            if not isinstance(bd_list, list):
                continue
            matched_g = 0.0
            matched_c = 0.0
            for item in bd_list:
                if isinstance(item, dict) and item.get("spool_id") is not None:
                    try:
                        if int(item["spool_id"]) == sid_int:
                            matched_g += float(item.get("grams") or item.get("grams_used") or 0.0)
                            matched_c += float(item.get("cost_pln") or 0.0)
                    except (ValueError, TypeError):
                        continue
            if matched_g <= 0.0:
                continue
            thumb = lr["thumbnail_file"]
            rows.append(
                {
                    "id": -pid,
                    "spool_id": sid_int,
                    "print_id": pid,
                    "printer_id": lr["printer_id"],
                    "print_title": lr["print_title"],
                    "grams_used": round(matched_g, 2),
                    "cost_pln": round(matched_c, 2),
                    "status": lr["print_status"] or "completed",
                    "print_status": lr["print_status"] or "completed",
                    "source": lr["print_source"] or "legacy",
                    "duration_seconds": lr["duration_seconds"],
                    "printer_name": lr["printer_name"] or "",
                    "thumbnail_url": f"/thumbnails/{thumb}" if thumb else None,
                    "event_time": lr["event_time"],
                    "created_at": lr["created_at"],
                }
            )
            seen_print_ids.add(pid)
        rows.sort(key=lambda x: str(x.get("event_time") or x.get("created_at") or ""), reverse=True)
        rows = rows[:lim]
    return rows

class MountSpoolRequest(BaseModel):
    spool_id: int | None = None
    printer_id: int | None = None

class AmsSyncNowRequest(BaseModel):
    unlock_slots: bool = True
    request_pushall: bool = True

class ManualPrintCreateRequest(BaseModel):
    title: str
    printer_id: int | None = None
    op_id: str | None = Field(default=None, max_length=160)
    spool_id: int | None = None
    filament_grams: float = 0.0
    duration_minutes: float = 0.0
    status: str = "completed"
    filament_type: str = "PLA"
    filament_color: str = ""
    notes: str = ""
    deduct_spool: bool = True
    completed_at: str | None = None

    @field_validator("filament_grams")
    @classmethod
    def _val_man_grams(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 100000.0, "filament_grams"))

    @field_validator("duration_minutes")
    @classmethod
    def _val_man_mins(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 100000.0, "duration_minutes"))

async def _insert_manual_print_record(
    conn: Any,
    payload: ManualPrintCreateRequest,
    *,
    commit: bool = True,
) -> dict[str, Any]:
    clean_title = (payload.title or "").strip()
    if not clean_title:
        raise HTTPException(status_code=422, detail="Print title must not be empty")
    status_norm = (payload.status or "completed").strip().lower()
    if status_norm not in ("completed", "cancelled", "failed"):
        status_norm = "completed"

    settings = await get_all_settings(conn)
    default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
    watts = _float_set(settings, "printer_avg_watts", 95.0)
    if payload.printer_id is not None:
        cur_pr = await conn.execute("SELECT * FROM printers WHERE id = ?", (payload.printer_id,))
    else:
        cur_pr = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
    pr_row = await cur_pr.fetchone()
    if payload.printer_id is not None and not pr_row:
        raise HTTPException(status_code=404, detail="Printer not found")
    printer_id = int(pr_row["id"]) if pr_row else None
    if pr_row and pr_row["avg_watts"]:
        watts = float(pr_row["avg_watts"])

    comp_dt = _parse_mobile_op_ts(payload.completed_at) if payload.completed_at else None
    if payload.completed_at and not comp_dt:
        raise HTTPException(status_code=422, detail="Invalid time of completion")
    grams = round(max(0.0, float(payload.filament_grams or 0.0)), 2)
    dur_sec = int(round(max(0.0, float(payload.duration_minutes or 0.0)) * 60.0))
    energy_rate = get_average_energy_rate(settings, dur_sec, comp_dt)
    en_kwh = round((dur_sec / 3600.0) * (watts / 1000.0), 3)
    en_cost = round(en_kwh * energy_rate, 2)

    sp_row = None
    if payload.spool_id is not None:
        cur_sp = await conn.execute("SELECT * FROM spools WHERE id = ?", (int(payload.spool_id),))
        sp_row = await cur_sp.fetchone()

    if sp_row is not None:
        sp_ser = _serialize_spool(sp_row, default_cost_kg, None, settings)
        unit_cost = float(sp_ser.get("effective_cost_per_kg", default_cost_kg))
        fil_cost = round((grams / 1000.0) * unit_cost, 2)
        fil_type = f"{sp_row['material']} {sp_row['subtype'] or ''}".strip() or (payload.filament_type or "PLA")
        fil_col = hex6(sp_row["rgba"]) if sp_row["rgba"] else (payload.filament_color or "#00AE42")
        bd_json = json.dumps(
            [
                {
                    "spool_id": int(sp_row["id"]),
                    "spool_name": format_spool_display_name(sp_row),
                    "filament_label": format_spool_filament_label(sp_row),
                    "filament_type": fil_type,
                    "material": sp_row["material"],
                    "color": fil_col,
                    "grams": grams,
                    "planned_grams": grams,
                    "cost_pln": fil_cost,
                }
            ]
        )
    else:
        fil_cost = round((grams / 1000.0) * default_cost_kg, 2)
        fil_type = (payload.filament_type or "PLA").strip() or "PLA"
        fil_col = (payload.filament_color or "#00AE42").strip() or "#00AE42"
        bd_json = None

    finished = comp_dt or datetime.now(timezone.utc)
    now_iso = finished.strftime("%Y-%m-%d %H:%M:%S")
    start_iso = (finished - timedelta(seconds=dur_sec)).strftime("%Y-%m-%d %H:%M:%S")
    # A physical measurement already includes older jobs, even if they arrive from a phone later.
    measured = _parse_drying_dt(sp_row["last_weighed_at"]) if sp_row else None
    historical = bool(measured and finished < measured)
    should_deduct = bool(payload.deduct_spool and sp_row is not None and grams > 0.0 and not historical)

    cur_ins = await conn.execute(
        """
        INSERT INTO prints (
            printer_id, title, filename, status, source, filament_grams, planned_grams,
            filament_type, filament_color, cost_pln, duration_seconds, notes,
            energy_kwh, energy_cost_pln, grams_deducted, slot_breakdown_json,
            started_at, completed_at
        ) VALUES (?, ?, '', ?, 'manual', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            printer_id,
            clean_title,
            status_norm,
            grams,
            grams,
            fil_type,
            fil_col,
            fil_cost,
            dur_sec,
            (payload.notes or "").strip() or None,
            en_kwh,
            en_cost,
            1 if should_deduct else 0,
            bd_json,
            start_iso,
            now_iso,
        ),
    )
    new_pid = int(cur_ins.lastrowid)

    if should_deduct and sp_row is not None:
        sid = int(sp_row["id"])
        await conn.execute(
            """
            UPDATE spools
            SET weight_used = ROUND(COALESCE(weight_used, 0.0) + ?, 2),
                grams_used_since_last_weigh = ROUND(COALESCE(grams_used_since_last_weigh, 0.0) + ?, 2),
                last_used_at = CASE WHEN last_used_at IS NULL OR last_used_at < ? THEN ? ELSE last_used_at END,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (grams, grams, now_iso, now_iso, sid),
        )
        await conn.execute(
            """
            INSERT INTO spool_usage_logs (
                spool_id, print_id, printer_id, print_title,
                grams_used, cost_pln, status, source, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'manual', ?)
            """,
            (sid, new_pid, printer_id, clean_title, grams, fil_cost, status_norm, now_iso),
        )

    if commit:
        await conn.commit()
    cur_new = await conn.execute("SELECT * FROM prints WHERE id = ?", (new_pid,))
    spools_lookup = await _load_spools_lookup(conn)
    return _serialize_print(await cur_new.fetchone(), spools_lookup)

class QuickDeductPrintRequest(BaseModel):
    percent: float | None = None
    grams: float | None = None
    spool_id: int | None = None

    @field_validator("percent")
    @classmethod
    def _val_percent(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100.0, "percent")

    @field_validator("grams")
    @classmethod
    def _val_grams(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100000.0, "grams")

class ShoppingItemIn(BaseModel):
    only_if_missing: bool = False
    brand: str = "Bambu Lab"
    material: str = "PLA"
    subtype: str = ""
    color_name: str = ""
    color_hex: str | None = None
    is_refill: bool = False
    qty: int = 1
    quantity: int | None = None
    refill_qty: int | None = None
    spool_qty: int | None = None
    label_weight: float = 1000.0
    note: str = ""
    notes: str | None = None
    source_spool_id: int | None = None
    bought: bool = False
    op_id: str | None = None

    @field_validator("qty", "quantity")
    @classmethod
    def _val_qty(cls, v: int | None) -> int | None:
        if v is not None and (v < 1 or v > 99):
            raise ValueError("qty must be 1-99")
        return v

    @field_validator("refill_qty", "spool_qty")
    @classmethod
    def _val_split_qty(cls, v: int | None) -> int | None:
        if v is not None and (v < 0 or v > 99):
            raise ValueError("split qty must be 0-99")
        return v

    @field_validator("label_weight")
    @classmethod
    def _val_lw(cls, v: float) -> float:
        return _check_finite_float(v, 50.0, 10000.0, "label_weight")

class ShoppingItemPatch(BaseModel):
    qty: int | None = None
    is_refill: bool | None = None
    refill_qty: int | None = None
    spool_qty: int | None = None
    bought: bool | None = None
    note: str | None = None

    @field_validator("qty")
    @classmethod
    def _val_qty(cls, v: int | None) -> int | None:
        if v is not None and (v < 1 or v > 99):
            raise ValueError("qty must be 1-99")
        return v

    @field_validator("refill_qty", "spool_qty")
    @classmethod
    def _val_split_qty(cls, v: int | None) -> int | None:
        if v is not None and (v < 0 or v > 99):
            raise ValueError("split qty must be 0-99")
        return v

def _resolve_shop_split(
    qty: int,
    is_refill: bool,
    refill_qty: int | None = None,
    spool_qty: int | None = None,
) -> tuple[int, int, int, bool]:
    """Normalize (qty, is_refill, refill_qty, spool_qty) -> (qty, refill_qty, spool_qty, is_refill_all)."""
    if refill_qty is not None and spool_qty is not None:
        rq = max(0, min(99, int(refill_qty)))
        sq = max(0, min(99, int(spool_qty)))
        tot = max(1, min(99, rq + sq))
        if rq + sq == 0:
            rq = 1 if is_refill else 0
            sq = tot - rq
        elif rq > tot:
            rq = tot
            sq = 0
        else:
            sq = tot - rq
        return tot, rq, sq, (rq > 0 and sq == 0)
    if refill_qty is not None:
        rq = max(0, min(99, int(refill_qty)))
        tot = max(1, min(99, max(int(qty or 1), rq)))
        sq = max(0, tot - rq)
        return tot, rq, sq, (rq > 0 and sq == 0)
    if spool_qty is not None:
        sq = max(0, min(99, int(spool_qty)))
        tot = max(1, min(99, max(int(qty or 1), sq)))
        rq = max(0, tot - sq)
        return tot, rq, sq, (rq > 0 and sq == 0)
    tot = max(1, min(99, int(qty or 1)))
    rq = tot if is_refill else 0
    sq = tot - rq
    return tot, rq, sq, bool(is_refill)

def _row_refill_qty(r: Any) -> int:
    tot = max(1, int(r["qty"] or 1))
    keys = r.keys() if hasattr(r, "keys") else ()
    raw_rq = r["refill_qty"] if "refill_qty" in keys else None
    if raw_rq is not None:
        return max(0, min(tot, int(raw_rq)))
    return tot if bool(r["is_refill"]) else 0

def _shop_store_url(brand: str, material: str, subtype: str, color: str, refill: bool) -> str:
    """Search link in the Bambu Lab EU store for Bambu filament; other brands get a web search."""
    from urllib.parse import quote_plus

    words = " ".join(w for w in (material, subtype, color) if w).strip()
    if "bambu" in (brand or "").lower():
        return "https://eu.store.bambulab.com/search?q=" + quote_plus(f"{material} {subtype}".strip())
    return "https://www.google.com/search?q=" + quote_plus(f"{brand} {words} filament {'refill' if refill else ''}".strip())

def _serialize_shop_item(r: Any) -> dict[str, Any]:
    tot = max(1, int(r["qty"] or 1))
    rq = _row_refill_qty(r)
    sq = max(0, tot - rq)
    eff_refill = rq > 0 and sq == 0
    return {
        "id": int(r["id"]),
        "brand": r["brand"] or "",
        "material": r["material"] or "",
        "subtype": r["subtype"] or "",
        "color_name": r["color_name"] or "",
        "hex": hex6(r["rgba"]),
        "is_refill": eff_refill,
        "qty": tot,
        "refill_qty": rq,
        "spool_qty": sq,
        "label_weight": float(r["label_weight"] or 1000.0),
        "note": r["note"] or "",
        "source_spool_id": r["source_spool_id"],
        "bought": bool(r["bought"]),
        "store_url": _shop_store_url(r["brand"] or "", r["material"] or "", r["subtype"] or "", r["color_name"] or "", rq > 0),
        "created_at": r["created_at"],
    }

def _shop_key(brand: Any, material: Any, subtype: Any, color: Any) -> str:
    return "|".join(str(x or "").strip().lower() for x in (brand, material, subtype, color))

class ShoppingToStockRequest(BaseModel):
    count: int | None = Field(default=None, ge=1, le=99)
    refill_count: int | None = Field(default=None, ge=0, le=99)
    expected_qty: int | None = Field(default=None, ge=1, le=99)
    expected_refill_qty: int | None = Field(default=None, ge=0, le=99)
    op_id: str | None = Field(default=None, max_length=160)
    prefer_refill: bool | None = None
    brand: str | None = Field(default=None, max_length=80)
    material: str | None = Field(default=None, max_length=60)
    subtype: str | None = Field(default=None, max_length=60)
    color_name: str | None = Field(default=None, max_length=80)
    rgba: str | None = Field(default=None, max_length=16)
    label_weight: float | None = Field(default=None, gt=0.0, le=20000.0)
    core_weight: float | None = Field(default=None, ge=0.0, le=10000.0)
    cost_per_kg: float | None = Field(default=None, ge=0.0, le=10000.0)
    is_refill: bool | None = None
    notes: str | None = Field(default=None, max_length=500)

def _brand_default_tare(brand: str | None, fallback: float = 250.0) -> float:
    from .filament_catalog import REFILL_BRANDS

    b_low = str(brand or "").strip().lower()
    if b_low in REFILL_BRANDS:
        return float(REFILL_BRANDS[b_low].get("default_tare_g") or fallback)
    for k, meta in REFILL_BRANDS.items():
        if k and (k in b_low or b_low in k):
            return float(meta.get("default_tare_g") or fallback)
    return fallback

def _clean_rfid_norm(val: Any) -> str:
    s = str(val or "").strip().upper()
    return s if (len(s) >= 8 and any(ch != "0" for ch in s)) else ""

class SpoolMergeRequest(BaseModel):
    keep_spool_id: int
    merge_spool_id: int
    weight_mode: str = Field(default="max")  # "max" | "sum" | "keep"

class UsageCorrectionEntry(BaseModel):
    spool_id: int
    grams: float

    @field_validator("grams")
    @classmethod
    def _val_grams(cls, v: float) -> float:
        return _check_finite_float(v, 0.0, 20000.0, "grams")

class UsageCorrectionRequest(BaseModel):
    offline_outcome: str | None = None
    expected_status: str | None = None
    expected_grams: float | None = None
    entries: list[UsageCorrectionEntry]
    # False: the spools were already corrected by hand (weighing / editing) -> only fix the print record & ledger
    adjust_spools: bool = True

def _remove_print_owned_files(print_id: int, archive_path: str | None) -> None:
    """Delete files SpoolPilot created for exactly this print (archived .gcode.3mf, finish photos, LAN thumbnail).

    Only files inside SpoolPilot's own data folders and named after this print id are touched; an archive path that
    points elsewhere (e.g. imported from Bambuddy) is left alone.
    """
    try:
        data_dir = get_data_dir().resolve()
        arch_root = (data_dir / "archives").resolve()
        cands = [arch_root / f"print_{print_id}.gcode.3mf", data_dir / "thumbnails" / f"lan_{print_id}.png"]
        if archive_path:
            ap = Path(str(archive_path))
            try:
                if arch_root in ap.resolve().parents:
                    cands.append(ap)
            except (OSError, RuntimeError):
                pass
        cands.append(data_dir / "photos" / f"finish_{print_id}.jpg")
        cands.extend((data_dir / "photos").glob(f"finish_{print_id}_*.jpg"))
        for fp in cands:
            try:
                fp.unlink(missing_ok=True)
            except OSError:
                pass
    except Exception as exc:  # cleanup must never fail the delete itself
        logger.debug("Print file cleanup failed for #%s: %s", print_id, exc)

class StudioOpenRequest(BaseModel):
    project_path: str | None = None
    slicer_id: str | None = None

class SlicerExportRequest(BaseModel):
    slicers: list[str] | None = None

class MobilePendingOp(BaseModel):
    op_id: str | None = None
    skip_calibration: bool = False
    ts: str | int | float | None = None
    kind: str  # "dry" | "dryer_start" | "dryer_stop" | "delete_drying_log" | "weigh" | "slot" | "maint_done" | "spool_create" | "spool_update" | "spool_refill" | "spool_restore" | "spool_delete" | "dry_snooze" | "queue_del" | "bookmark_add" | "bookmark_del" | "print_quick_deduct" | "print_fav" | "mount_spool" | "clear_plate"
    spool_id: int | None = 0
    printer_id: int | None = None
    printer_serial: str | None = None
    client_temp_id: int | None = None
    client_uuid: str | None = None
    cloud_spool_id: int | None = None
    print_id: int | None = None
    print_op_id: str | None = None
    cloud_task_id: str | None = None
    is_favorite: bool | None = None
    is_refill: bool | None = None
    deduct_percent: float | None = None
    deduct_grams: float | None = None
    maint_id: int | None = None
    maint_op_id: str | None = None
    expected_owner_id: int | None = None
    queue_id: int | None = None
    duration_hours: float | None = None
    temp_c: float | None = None
    target_temp_c: int | None = None
    started_at: str | None = None
    drying_until: str | None = None
    complete: bool | None = None
    measured_gross_g: float | None = None
    gross_weight_g: float | None = None
    remaining_filament_g: float | None = None
    core_weight_g: float | None = None
    snooze_days: int | None = None
    drying_log_id: int | None = None
    ams_id: int | None = None
    slot_id: int | None = None
    link_tag: str = ""
    link_uuid: str = ""
    manual_lock: bool | None = None
    dryer_feed: bool | None = None
    notes: str | None = None
    permanent: bool = False
    restore_grams: bool = False
    direction: str | None = None
    mode: str | None = None
    spool_data: dict[str, Any] | None = None
    bookmark_data: dict[str, Any] | None = None
    queue_data: dict[str, Any] | None = None
    maint_data: dict[str, Any] | None = None
    print_data: dict[str, Any] | None = None
    shop_item_id: int | None = None
    shop_op_id: str | None = None
    shop_count: int | None = None
    stock_temp_ids: list[int] | None = None
    shop_data: dict[str, Any] | None = None
    platform: str | None = None
    external_id: str | None = None
    slot_spool_map: dict[str, int] | None = None
    observed_running: bool | None = None
    nozzle_mm: float | None = None
    target_waste_pct: float | None = None
    reset_ema: bool | None = None
    settings_data: dict[str, Any] | None = None
    printer_data: dict[str, Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_v10_nested_op(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if not out.get("op_id") and out.get("id"):
            out["op_id"] = str(out["id"])
        raw_payload = out.get("payload")
        if isinstance(raw_payload, dict):
            for pk, pv in raw_payload.items():
                if pk not in out or out[pk] is None:
                    out[pk] = pv
            kind = str(out.get("kind") or "")
            if kind in ("spool_create", "spool_update") and out.get("spool_data") is None:
                out["spool_data"] = {
                    k: v for k, v in raw_payload.items() if k not in ("spool_id", "client_temp_id")
                }
            if kind == "settings_patch" and out.get("settings_data") is None:
                out["settings_data"] = dict(raw_payload)
        return out

    @field_validator("deduct_percent")
    @classmethod
    def _val_deduct_pct(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100.0, "deduct_percent")

    @field_validator("deduct_grams", "measured_gross_g", "gross_weight_g", "remaining_filament_g")
    @classmethod
    def _val_grams_fields(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 50000.0, "grams")

    @field_validator("core_weight_g")
    @classmethod
    def _val_core_w(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 10000.0, "core_weight_g")

    @field_validator("duration_hours")
    @classmethod
    def _val_dur_h(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.1, 72.0, "duration_hours")

    @field_validator("temp_c")
    @classmethod
    def _val_temp_c(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 150.0, "temp_c")

    @field_validator("target_temp_c")
    @classmethod
    def _val_target_temp_c(cls, v: int | None) -> int | None:
        return _check_int_bounds(v, 0, 150, "target_temp_c")

class MobileSyncOpsPayload(BaseModel):
    ops: list[MobilePendingOp] = []

def _parse_mobile_op_ts(ts_val: Any) -> datetime | None:
    if ts_val is None or ts_val == "":
        return None
    try:
        if isinstance(ts_val, (int, float)):
            sec = float(ts_val) / 1000.0 if float(ts_val) > 1e11 else float(ts_val)
            return datetime.fromtimestamp(sec, tz=timezone.utc)
        s = str(ts_val).strip()
        if s.isdigit():
            num = float(s)
            sec = num / 1000.0 if num > 1e11 else num
            return datetime.fromtimestamp(sec, tz=timezone.utc)
        return parse_iso(s)
    except Exception:
        return None

_mobile_sync_ops_locks: dict[int, asyncio.Lock] = {}

def _get_mobile_sync_ops_lock() -> asyncio.Lock:
    lid = id(asyncio.get_running_loop())
    lock = _mobile_sync_ops_locks.get(lid)
    if lock is None:
        lock = asyncio.Lock()
        _mobile_sync_ops_locks[lid] = lock
    return lock

def _sanitize_mobile_spool_dict(sdata: dict[str, Any]) -> dict[str, Any]:
    """Normalize mobile-friendly spool fields (e.g. percentage Flow Ratio 97.5 -> 0.975 and blank strings -> None)
    while preserving Pydantic bounds validation so invalid ops still land in rejected_op_ids."""
    out = dict(sdata)
    for opt_num in ("flow_ratio", "pa_k", "nozzle_temp", "bed_temp", "nozzle_temp_min", "nozzle_temp_max", "diameter_mm"):
        if opt_num in out and isinstance(out[opt_num], str) and not out[opt_num].strip():
            out[opt_num] = None
    if "flow_ratio" in out and out["flow_ratio"] is not None:
        try:
            fv = float(out["flow_ratio"])
            if 50.0 <= fv <= 150.0:
                fv = round(fv / 100.0, 4)
            if math.isfinite(fv) and 0.50 <= fv <= 1.50:
                out["flow_ratio"] = round(fv, 4)
        except (ValueError, TypeError):
            pass
    if "pa_k" in out and out["pa_k"] is not None:
        try:
            kv = float(out["pa_k"])
            if math.isfinite(kv) and 0.0 <= kv <= 2.0:
                out["pa_k"] = round(kv, 4)
        except (ValueError, TypeError):
            pass
    return out

async def _link_print_history(op: MobilePendingOp, spool_id: int | None) -> bool:
    """Annotate an unassigned print without ever touching the inventory or debit ledger."""
    data = op.print_data or {}
    index = int(data.get("index", -1))
    cloud_id = str(op.cloud_task_id or "").strip()
    if not cloud_id and not op.print_id:
        raise ValueError("Missing print identifier")
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        if cloud_id:
            cur = await conn.execute("SELECT * FROM prints WHERE cloud_task_id = ?", (cloud_id,))
        else:
            cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (op.print_id,))
        rows = await cur.fetchall()
        if not rows:
            return False
        row = rows[0]
        if len(rows) != 1 or row["title"] != data.get("title") or row["status"] in ("printing", "finalizing"):
            raise ValueError("Print changed")
        items = json.loads(row["slot_breakdown_json"] or "[]")
        if not isinstance(items, list) or not 0 <= index < len(items) or not isinstance(items[index], dict):
            raise ValueError("No matching slot")
        item = items[index]
        if item.get("spool_id") or any(item.get(k) != data.get(k) for k in ("ams_id", "slot_id")):
            raise ValueError("Slot changed")
        if round(float(item.get("grams", 0)), 2) != round(float(data.get("grams", -1)), 2):
            raise ValueError("Usage changed")
        if spool_id:
            cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
            spool = await cur.fetchone()
            if not spool or spool["material"] != data.get("material") or hex6(spool["rgba"]) != hex6(data.get("rgba") or ""):
                raise ValueError("Spool changed")
            item["history_spool_id"] = spool_id
            item["history_spool_name"] = format_spool_display_name(spool)
        else:
            item.pop("history_spool_id", None)
            item.pop("history_spool_name", None)
        await conn.execute("UPDATE prints SET slot_breakdown_json = ? WHERE id = ?",
                           (json.dumps(items, ensure_ascii=False), row["id"]))
        await conn.commit()
        return True
    finally:
        await conn.close()


async def _apply_mobile_pending_ops_locked(payload: MobileSyncOpsPayload):
    from .routers.maintenance import (
        create_maintenance_item,
        delete_maintenance_item,
        _record_maintenance,
        _update_maintenance_item,
    )
    from .routers.prints import (
        _append_print_note,
        _save_manual_print,
        delete_print,
        quick_deduct_cancelled_print,
    )
    from .routers.shopping import delete_shopping_item, _transfer_to_stock, _add_shopping_item
    from .routers.slots import assign_slot, unassign_slot
    from .routers.spools import (
        _calibrate_tare,
        clear_drying_logs,
        create_spool,
        delete_drying_log,
        delete_spool,
        finish_spool,
        record_spool_drying,
        snooze_spool_drying,
        start_spool_dryer,
        stop_spool_dryer,
        update_spool,
        _weigh_spool,
    )

    applied = 0
    skipped_duplicates = 0
    skipped_stale = 0
    temp_id_map: dict[int, int] = {}
    batch_created_spools: set[int] = set()
    archived_auto_rfid_temp_ids: set[int] = set()
    unapplied_op_ids: list[str] = []
    failed_op_ids: list[str] = []
    rejected_op_ids: list[str] = []

    pre_batch_updated: dict[int, datetime] = {}
    cloud_synced_before_batch = False
    needs_cloud_pre_sync = any(
        op.kind in ("weigh", "spool_weigh", "spool_tare", "spool_update", "spool_finish", "print_quick_deduct") for op in payload.ops
    )

    c_init = await get_db()
    try:
        cur_ap = await c_init.execute("SELECT id FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        row_ap = await cur_ap.fetchone()
        active_printer_id: int | None = int(row_ap["id"]) if row_ap else None
        if needs_cloud_pre_sync:
            cur_s_upd = await c_init.execute("SELECT id, updated_at FROM spools")
            for sr in await cur_s_upd.fetchall():
                dt_s = parse_iso(str(sr["updated_at"])) if sr["updated_at"] else None
                if dt_s is not None:
                    pre_batch_updated[int(sr["id"])] = dt_s
            s_tok = await get_setting(c_init, "bambu_cloud_token", "")
            s_en = (await get_setting(c_init, "cloud_sync_enabled", "true") or "true").lower() == "true"
        else:
            s_tok, s_en = "", False
    finally:
        await c_init.close()

    async def _target_printer(op: MobilePendingOp) -> int | None:
        # A phone's local SQLite ID may refer to another machine on the PC.
        serial = (op.printer_serial or "").strip()
        if not serial:
            return op.printer_id or active_printer_id
        conn = await get_db()
        try:
            rows = await conn.execute(
                "SELECT id FROM printers WHERE serial_number = ? COLLATE NOCASE LIMIT 2", (serial,)
            )
            matches = await rows.fetchall()
            return int(matches[0]["id"]) if len(matches) == 1 else None
        finally:
            await conn.close()

    async def _save_and_reconcile_cloud_task_spool_hint(
        tid_raw: str,
        raw_map: dict[str, Any],
        op: MobilePendingOp,
        reconcile_existing: bool = True,
    ) -> int:
        tid_s = str(tid_raw or "").strip()
        # Legacy clients omitted observed_running. Modern clients distinguish
        # an in-print reading from a guess made only after completion.
        if op.observed_running is False:
            return 0
        serial = str(op.printer_serial or "").strip().upper()
        if not tid_s or not isinstance(raw_map, dict):
            return 0
        clean_map: dict[str, int] = {}
        for sk, sv in raw_map.items():
            try:
                iv = int(sv)
            except (TypeError, ValueError):
                continue
            if iv < 0 and iv in temp_id_map:
                iv = int(temp_id_map[iv])
            if iv > 0:
                clean_map[str(sk).strip()] = iv
        if not clean_map:
            return 0

        reattributed = 0
        c_h = await get_db()
        try:
            await c_h.execute("BEGIN IMMEDIATE")
            if serial:
                owner = await (await c_h.execute(
                    "SELECT p.serial_number FROM prints j LEFT JOIN printers p ON j.printer_id=p.id WHERE j.cloud_task_id=?",
                    (tid_s,))).fetchone()
                if owner and str(owner[0] or "").strip().upper() != serial:
                    return 0
            raw_existing = await get_setting(c_h, "cloud_task_spool_hints_json", "{}")
            try:
                hints_obj = json.loads(raw_existing or "{}")
                if not isinstance(hints_obj, dict):
                    hints_obj = {}
            except Exception:
                hints_obj = {}
            key = f"{serial}/{tid_s}" if serial else tid_s
            merged_entry = dict(hints_obj.get(key) or {}) if isinstance(hints_obj.get(key), dict) else {}
            merged_entry.update(clean_map)
            if serial and op.observed_running and op.nozzle_mm is not None:
                from .services.nozzles import agreed
                merged_entry["_nozzle_mm"] = agreed(merged_entry.get("_nozzle_mm"), op.nozzle_mm) or 0
            hints_obj[key] = merged_entry
            if len(hints_obj) > 200:
                for old_k in list(hints_obj.keys())[:-200]:
                    hints_obj.pop(old_k, None)
            await set_setting(c_h, "cloud_task_spool_hints_json", json.dumps(hints_obj, separators=(",", ":")))

            if reconcile_existing:
                from .services.cloud_receipts import apply_observation
                reattributed = await apply_observation(c_h, tid_s, clean_map, serial)
            await c_h.commit()
        finally:
            await c_h.close()
        return reattributed

    # Pre-persist positive-ID cloud_task_spool_map hints BEFORE pre-sync runs sync_cloud_tasks()
    for _pre_op in payload.ops:
        if _pre_op.kind == "cloud_task_spool_map" and _pre_op.cloud_task_id and isinstance(_pre_op.slot_spool_map, dict):
            if any(sid < 0 for sid in _pre_op.slot_spool_map.values()):
                continue  # wait for all temporary IDs before saving any part of the map
            try:
                await _save_and_reconcile_cloud_task_spool_hint(
                    _pre_op.cloud_task_id,
                    _pre_op.slot_spool_map, _pre_op,
                    reconcile_existing=False,
                )
            except Exception as exc:
                logger.debug("Pre-save cloud_task_spool_map hint skipped: %s", exc)

    if needs_cloud_pre_sync and s_en and s_tok:
        try:
            await sync_cloud_tasks(
                broadcast_cb=lambda: hub.broadcast("refresh"),
            )
            cloud_synced_before_batch = True
        except Exception as exc:
            logger.debug("Pre-sync_ops cloud sync skipped: %s", exc)

    async def _is_op_processed(oid: str) -> bool:
        c = await get_db()
        try:
            cur = await c.execute("SELECT stock_map_json FROM processed_sync_ops WHERE op_id = ?", (oid,))
            receipt = await cur.fetchone()
            if receipt and receipt["stock_map_json"]:
                temp_id_map.update({int(k): int(v) for k, v in json.loads(receipt["stock_map_json"]).items()})
            return receipt is not None
        finally:
            await c.close()

    async def _mark_op_processed(oid: str) -> None:
        if not oid:
            return
        c = await get_db()
        try:
            await c.execute("INSERT OR IGNORE INTO processed_sync_ops (op_id) VALUES (?)", (oid,))
            await c.commit()
        finally:
            await c.close()

    async def _is_stale_spool_write(sid: int, op_ts_raw: Any) -> bool:
        if sid in batch_created_spools:
            return False
        op_dt = _parse_mobile_op_ts(op_ts_raw)
        if op_dt is None or sid <= 0:
            return False
        eff_dt = pre_batch_updated.get(sid)
        c = await get_db()
        try:
            if cloud_synced_before_batch:
                # Compare against pre-batch updated_at AND actual completion time of prints touching this spool,
                # so weighing AFTER an offline cloud print is preserved while weighing BEFORE it is rejected as stale!
                cur_lp = await c.execute(
                    """
                    SELECT MAX(COALESCE(p.completed_at, p.started_at, l.created_at)) AS last_ts
                    FROM spool_usage_logs l
                    LEFT JOIN prints p ON p.id = l.print_id
                    WHERE l.spool_id = ?
                    """,
                    (sid,),
                )
                lr = await cur_lp.fetchone()
                lp_dt = parse_iso(str(lr["last_ts"])) if (lr and lr["last_ts"]) else None
                if lp_dt is not None and (eff_dt is None or lp_dt > eff_dt):
                    eff_dt = lp_dt
                return eff_dt is not None and op_dt < eff_dt
            if eff_dt is None:
                cur = await c.execute("SELECT updated_at FROM spools WHERE id = ?", (sid,))
                r = await cur.fetchone()
                if not r or not r["updated_at"]:
                    return False
                eff_dt = parse_iso(str(r["updated_at"]))
            if eff_dt is None:
                return False
            # Guard: if DB spool was updated strictly AFTER the offline mobile op was recorded, reject stale weight write!
            return op_dt < eff_dt
        finally:
            await c.close()

    async def _is_stale_archive_write(sid: int, op_ts_raw: Any) -> bool:
        """Explicit finish/archive/delete from phone must NOT be dropped just because Bambu Cloud
        synced a print or bumped updated_at. Only treat as stale if the spool is still active and
        was explicitly weighed on PC strictly >60s AFTER the offline mobile op."""
        if sid in batch_created_spools:
            return False
        op_dt = _parse_mobile_op_ts(op_ts_raw)
        if op_dt is None or sid <= 0:
            return False
        c = await get_db()
        try:
            cur = await c.execute("SELECT archived, last_weighed_at FROM spools WHERE id = ?", (sid,))
            r = await cur.fetchone()
            if not r or int(r["archived"] or 0) == 1 or not r["last_weighed_at"]:
                return False
            weighed_dt = parse_iso(str(r["last_weighed_at"]))
            if weighed_dt is None:
                return False
            return (weighed_dt - op_dt).total_seconds() > 60.0
        finally:
            await c.close()

    async def _resolve_existing_spool_id(
        c_uuid_in: str,
        c_cid_in: Any,
        tray_uuid_in: str = "",
        tag_uid_in: str = "",
        include_archived: bool = False,
    ) -> int | None:
        clean_rfids = []
        for raw_rf in (tray_uuid_in, tag_uid_in):
            cleaned = re.sub(r"[\s-]+", "", str(raw_rf or "").strip().upper())
            if len(cleaned) >= 8 and not all(ch == "0" for ch in cleaned) and cleaned not in clean_rfids:
                clean_rfids.append(cleaned)
        if not c_uuid_in and not c_cid_in and not clean_rfids:
            return None
        c_chk = await get_db()
        try:
            if c_uuid_in:
                cur_u = await c_chk.execute("SELECT id FROM spools WHERE client_uuid = ? LIMIT 1", (c_uuid_in,))
                ru = await cur_u.fetchone()
                if ru:
                    return int(ru["id"])
            if c_cid_in:
                cur_c = await c_chk.execute("SELECT id FROM spools WHERE cloud_spool_id = ? LIMIT 1", (int(c_cid_in),))
                rc = await cur_c.fetchone()
                if rc:
                    return int(rc["id"])
            for rf in clean_rfids:
                cur_r = await c_chk.execute(
                    "SELECT id FROM spools WHERE (UPPER(tray_uuid) = ? OR UPPER(tag_uid) = ?) AND archived = 0 LIMIT 1",
                    (rf, rf),
                )
                rr = await cur_r.fetchone()
                if rr:
                    return int(rr["id"])
            if include_archived:
                for rf in clean_rfids:
                    cur_ra = await c_chk.execute(
                        "SELECT id FROM spools WHERE (UPPER(tray_uuid) = ? OR UPPER(tag_uid) = ?) AND archived = 1 LIMIT 1",
                        (rf, rf),
                    )
                    rra = await cur_ra.fetchone()
                    if rra:
                        return int(rra["id"])
        finally:
            await c_chk.close()
        return None

    async def _link_existing_manual_bambu_spool_for_rfid(sdata_in: dict[str, Any]) -> int | None:
        """If an incoming mobile RFID spool_create matches an existing unlinked manual Bambu spool on PC, link RFID instead of duplicating."""
        rf_tray = _clean_rfid_norm(sdata_in.get("tray_uuid"))
        rf_tag = _clean_rfid_norm(sdata_in.get("tag_uid"))
        if not rf_tray and not rf_tag:
            return None
        from .filament_catalog import resolve_bambu_rfid_color_name, resolve_bambu_rfid_line

        in_mat, in_sub, _ = resolve_bambu_rfid_line(
            str(sdata_in.get("material") or "PLA"),
            str(sdata_in.get("subtype") or ""),
        )
        in_rgba = normalize_rgba(sdata_in.get("color_hex") or sdata_in.get("hex") or sdata_in.get("rgba") or "#FFFFFF")
        in_lw = float(sdata_in.get("label_weight") or 1000.0)
        c_m = await get_db()
        try:
            cat_rows_m: list[tuple[str, str, str, str]] = []
            try:
                cur_cm = await c_m.execute(
                    "SELECT manufacturer, material, color_name, hex_color FROM color_catalog WHERE LOWER(manufacturer) LIKE '%bambu%'"
                )
                cat_rows_m = [
                    (str(r["manufacturer"]), str(r["material"]), str(r["color_name"]), str(r["hex_color"]))
                    for r in await cur_cm.fetchall()
                ]
            except Exception:
                cat_rows_m = []
            in_cname = str(sdata_in.get("color_name") or "").strip()
            if not in_cname or in_cname.startswith("#"):
                in_cname = resolve_bambu_rfid_color_name(
                    in_rgba, material=in_mat, subtype=in_sub, extra_catalog=cat_rows_m
                )
            in_cname_low = in_cname.strip().lower()

            cur_un = await c_m.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
            best_cand: tuple[tuple[int, int, float, int], Any] | None = None
            for cand in await cur_un.fetchall():
                if _clean_rfid_norm(cand["tray_uuid"]) or _clean_rfid_norm(cand["tag_uid"]):
                    continue
                c_brand = str(cand["brand"] or "").strip().lower()
                if c_brand and "bambu" not in c_brand:
                    continue
                c_lw = float(cand["label_weight"] or 1000.0)
                if abs(c_lw - in_lw) > 150.0:
                    continue
                c_mat, c_sub, _ = resolve_bambu_rfid_line(str(cand["material"] or ""), str(cand["subtype"] or ""))
                if c_mat.strip().upper() != in_mat.strip().upper():
                    continue
                c_sub_n = c_sub.strip().lower().rstrip("+")
                i_sub_n = in_sub.strip().lower().rstrip("+")
                if c_sub_n and i_sub_n and c_sub_n != i_sub_n:
                    continue
                exact_sub = bool(c_sub_n and i_sub_n and c_sub_n == i_sub_n) or (not c_sub_n and not i_sub_n)
                c_rgba = normalize_rgba(cand["rgba"])
                cdist = color_distance(c_rgba, in_rgba)
                c_cname_low = str(cand["color_name"] or "").strip().lower()
                name_match = bool(
                    c_cname_low and in_cname_low and not c_cname_low.startswith("#") and not in_cname_low.startswith("#") and c_cname_low == in_cname_low
                )
                canon_match = False
                if not name_match and in_cname_low and not in_cname_low.startswith("#"):
                    c_res = resolve_bambu_rfid_color_name(
                        c_rgba, material=c_mat, subtype=c_sub or in_sub, extra_catalog=cat_rows_m
                    ).strip().lower()
                    if c_res and not c_res.startswith("#"):
                        canon_match = c_res == in_cname_low
                if not (name_match or canon_match or cdist <= 28.0):
                    continue
                score = (0 if exact_sub else 1, 0 if (name_match or canon_match) else 1, round(cdist, 2), int(cand["id"]))
                if best_cand is None or score < best_cand[0]:
                    best_cand = (score, cand)

            if best_cand is None:
                return None
            matched_sid = int(best_cand[1]["id"])
            await c_m.execute(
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
                    END,
                    cloud_spool_id = CASE
                        WHEN cloud_spool_id IS NULL AND ? IS NOT NULL THEN ?
                        ELSE cloud_spool_id
                    END,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (
                    rf_tray or None,
                    rf_tag or None,
                    in_sub,
                    in_cname,
                    sdata_in.get("cloud_spool_id"),
                    sdata_in.get("cloud_spool_id"),
                    matched_sid,
                ),
            )
            await c_m.commit()
            logger.info("[SyncOps] Linked mobile RFID spool_create (%s) to existing manual PC spool #%d", rf_tray or rf_tag, matched_sid)
            return matched_sid
        finally:
            await c_m.close()

    def _create_uuid(op: MobilePendingOp) -> str:
        # Legacy offline clients only persist op_id. Derive a stable key so a
        # lost acknowledgement can recover the same spool on a later request.
        explicit = (op.client_uuid or (op.spool_data or {}).get("client_uuid") or "").strip()
        oid = (op.op_id or "").strip()
        return explicit or (str(uuid.uuid5(uuid.NAMESPACE_URL, f"spoolpilot:mobile:{oid}")) if oid else "")

    for op in payload.ops:
        op_id = (op.op_id or "").strip()
        try:
            if op_id and await _is_op_processed(op_id):
                # On a retried batch where spool_create was already processed, still populate temp_id_map so
                # subsequent dependent ops (weigh/slot/dry) referencing the negative temp ID can resolve it!
                if op.kind == "spool_create" and isinstance(op.spool_data, dict):
                    dup_uuid = _create_uuid(op)
                    dup_cid = op.cloud_spool_id or op.spool_data.get("cloud_spool_id")
                    dup_real_id = await _resolve_existing_spool_id(
                        dup_uuid,
                        dup_cid,
                        tray_uuid_in=str(op.spool_data.get("tray_uuid") or ""),
                        tag_uid_in=str(op.spool_data.get("tag_uid") or ""),
                        include_archived=bool(op.spool_data.get("_auto_rfid")),
                    )
                    if dup_real_id is not None:
                        if op.client_temp_id is not None:
                            temp_id_map[int(op.client_temp_id)] = dup_real_id
                        if op.spool_id and op.spool_id != dup_real_id:
                            temp_id_map[int(op.spool_id)] = dup_real_id
                skipped_duplicates += 1
                continue

            if op.kind in ("shop_del", "shop_to_stock") and op.shop_op_id:
                # The shopping request may have committed just before losing the response.
                lookup = await get_db()
                try:
                    prior = await (await lookup.execute(
                        "SELECT created_shop_id FROM processed_sync_ops WHERE op_id = ?", (op.shop_op_id,)
                    )).fetchone()
                finally:
                    await lookup.close()
                if not prior:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                if not prior["created_shop_id"]:
                    await _mark_op_processed(op_id)
                    skipped_stale += 1
                    continue
                op = op.model_copy(update={"shop_item_id": int(prior["created_shop_id"])})

            if op.kind in ("maint_done", "maint_patch") and op.maint_op_id:
                # The receipt, unlike a phone's temporary ID, is stable across retries and restarts.
                lookup = await get_db()
                try:
                    prior = await (await lookup.execute(
                        "SELECT created_maintenance_id FROM processed_sync_ops WHERE op_id = ?", (op.maint_op_id,)
                    )).fetchone()
                finally:
                    await lookup.close()
                if not prior:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                if not prior["created_maintenance_id"]:
                    await _mark_op_processed(op_id)
                    skipped_stale += 1
                    continue
                op = op.model_copy(update={"maint_id": int(prior["created_maintenance_id"])})

            if op.kind in ("print_del", "print_fav", "print_note") and op.print_op_id:
                c_manual = await get_db()
                try:
                    prior = await (await c_manual.execute(
                        "SELECT created_print_id FROM processed_sync_ops WHERE op_id = ?", (op.print_op_id,)
                    )).fetchone()
                finally:
                    await c_manual.close()
                if not prior:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                if not prior["created_print_id"]:
                    await _mark_op_processed(op_id)
                    skipped_stale += 1
                    continue
                op = op.model_copy(update={"print_id": int(prior["created_print_id"]), "cloud_task_id": None})

            # Remap any client_temp_id created earlier in this same batch!
            eff_spool_id = temp_id_map.get(op.spool_id, op.spool_id) if op.spool_id is not None else None
            eff_temp_val = op.target_temp_c if op.target_temp_c is not None else (int(op.temp_c) if op.temp_c is not None else None)
            op_dt = _parse_mobile_op_ts(op.ts)

            # Never treat an unresolved negative client_temp_id as NULL/unassign on slot/mount/delete ops!
            if op.kind != "spool_create" and eff_spool_id is not None and int(eff_spool_id) < 0:
                if op_id:
                    unapplied_op_ids.append(op_id)
                continue

            if op.kind == "dry" and op.duration_hours and eff_spool_id and eff_spool_id > 0:
                await record_spool_drying(
                    int(eff_spool_id),
                    SpoolDryRequest(
                        duration_hours=float(op.duration_hours),
                        temp_c=int(eff_temp_val or 55),
                        dried_at=op_dt.strftime("%Y-%m-%d %H:%M:%S") if op_dt else None,
                        notes=op.notes or "Recorded from Android Companion",
                    ),
                )
                applied += 1
            elif op.kind == "dryer_start" and (eff_spool_id or op.client_uuid or op.cloud_spool_id):
                resolved_sid = int(eff_spool_id) if (eff_spool_id and int(eff_spool_id) > 0) else None
                if resolved_sid is None and (op.client_uuid or op.cloud_spool_id):
                    resolved_sid = await _resolve_existing_spool_id((op.client_uuid or "").strip(), op.cloud_spool_id)
                if resolved_sid is None:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                # Stale guard: do not resurrect an old offline dryer_start if a newer drying session already finished after op.ts!
                c_chk_ds = await get_db()
                is_stale_dryer_start = False
                try:
                    cur_ds_row = await c_chk_ds.execute(
                        "SELECT id, last_dried_at, drying_started_at FROM spools WHERE id = ?",
                        (int(resolved_sid),),
                    )
                    ds_row = await cur_ds_row.fetchone()
                    if ds_row is None and (op.client_uuid or op.cloud_spool_id):
                        fb_sid = await _resolve_existing_spool_id((op.client_uuid or "").strip(), op.cloud_spool_id)
                        if fb_sid:
                            resolved_sid = fb_sid
                            cur_ds_row = await c_chk_ds.execute(
                                "SELECT id, last_dried_at, drying_started_at FROM spools WHERE id = ?",
                                (int(resolved_sid),),
                            )
                            ds_row = await cur_ds_row.fetchone()
                    if ds_row is not None and op_dt is not None:
                        dt_last_dried = _parse_drying_dt(ds_row["last_dried_at"])
                        current_start = _parse_drying_dt(ds_row["drying_started_at"])
                        if any(t is not None and t > op_dt + timedelta(seconds=1) for t in (dt_last_dried, current_start)):
                            is_stale_dryer_start = True
                finally:
                    await c_chk_ds.close()
                if is_stale_dryer_start:
                    skipped_stale += 1
                else:
                    eff_started_iso = op.started_at or (op_dt.strftime("%Y-%m-%d %H:%M:%S") if op_dt else None)
                    await start_spool_dryer(
                        int(resolved_sid),
                        SpoolDryerStartRequest(
                            duration_hours=float(op.duration_hours) if op.duration_hours is not None else None,
                            temp_c=int(eff_temp_val) if eff_temp_val is not None else None,
                            started_at=eff_started_iso,
                            drying_until=op.drying_until,
                            client_uuid=op.client_uuid,
                            cloud_spool_id=op.cloud_spool_id,
                            notes=op.notes or "Started on Android Companion",
                        ),
                    )
                    applied += 1
            elif op.kind == "dryer_stop" and (eff_spool_id or op.client_uuid or op.cloud_spool_id):
                resolved_stop_sid = int(eff_spool_id) if (eff_spool_id and int(eff_spool_id) > 0) else 0
                comp_flag = True if op.complete is None else bool(op.complete)
                await stop_spool_dryer(
                    int(resolved_stop_sid),
                    SpoolDryerStopRequest(
                        complete=comp_flag,
                        notes=op.notes or "Completed on Android Companion",
                        completed_at=op_dt.strftime("%Y-%m-%d %H:%M:%S") if op_dt else None,
                        client_uuid=op.client_uuid,
                        cloud_spool_id=op.cloud_spool_id,
                    ),
                )
                applied += 1
            elif op.kind == "dry_snooze" and eff_spool_id and eff_spool_id > 0:
                snooze = SpoolSnoozeDryingRequest(requested_at=op_dt, days=max(1, min(3650, int(op.snooze_days or 3))))
                if op_dt and op_dt <= datetime.now(timezone.utc) - timedelta(days=snooze.days):
                    skipped_stale += 1
                else:
                    await snooze_spool_drying(int(eff_spool_id), snooze)
                    applied += 1
            elif op.kind == "delete_drying_log" and op.drying_log_id and int(op.drying_log_id) > 0:
                try:
                    await delete_drying_log(int(op.drying_log_id))
                    applied += 1
                except HTTPException as hex_exc:
                    if hex_exc.status_code == 404:
                        skipped_duplicates += 1
                    else:
                        raise
            elif op.kind == "spool_tare" and eff_spool_id and eff_spool_id > 0 and op.gross_weight_g is not None:
                if await _is_stale_spool_write(int(eff_spool_id), op.ts):
                    skipped_stale += 1
                else:
                    prior_weight = op.spool_data or {}
                    result = await _calibrate_tare(
                        int(eff_spool_id),
                        SpoolCalibrateTareRequest(
                            op_id=op_id, new_full_gross_g=op.gross_weight_g,
                            expected_label_weight=prior_weight.get("expected_label_weight"),
                            expected_core_weight=prior_weight.get("expected_core_weight"),
                            expected_weight_used=prior_weight.get("expected_weight_used"),
                        ),
                        measured_at=op_dt,
                    )
                    if result.get("deduplicated"):
                        skipped_duplicates += 1
                    else:
                        applied += 1
                    continue
            elif (
                op.kind in ("weigh", "spool_weigh")
                and (op.measured_gross_g is not None or op.gross_weight_g is not None or op.remaining_filament_g is not None)
                and eff_spool_id
                and eff_spool_id > 0
            ):
                if await _is_stale_spool_write(int(eff_spool_id), op.ts):
                    skipped_stale += 1
                else:
                    eff_gross = op.measured_gross_g if op.measured_gross_g is not None else op.gross_weight_g
                    result = await _weigh_spool(
                        int(eff_spool_id),
                        SpoolWeighRequest(
                            op_id=op_id,
                            gross_weight_g=float(eff_gross) if eff_gross is not None else None,
                            remaining_filament_g=float(op.remaining_filament_g) if op.remaining_filament_g is not None else None,
                            core_weight_g=float(op.core_weight_g) if op.core_weight_g is not None else None,
                        ),
                        measured_at=op_dt,
                    )
                    if result.get("deduplicated"):
                        skipped_duplicates += 1
                    else:
                        applied += 1
                    continue
            elif op.kind == "slot_forecast" and isinstance(op.print_data, dict):
                from .services.slot_forecast import set_forecast
                if await set_forecast(hub, await _target_printer(op), op.slot_id, eff_spool_id, op.print_data):
                    applied += 1
                else:
                    skipped_stale += 1
            elif op.kind == "slot" and op.ams_id is not None and op.slot_id is not None:
                if op.spool_id is not None and int(op.spool_id) in archived_auto_rfid_temp_ids:
                    skipped_duplicates += 1
                    continue
                target_pr_id = await _target_printer(op)
                if target_pr_id is None:
                    unapplied_op_ids.append(op_id)
                    continue
                if eff_spool_id and eff_spool_id > 0:
                    await assign_slot(SlotAssignRequest(
                        printer_id=target_pr_id, ams_id=op.ams_id, slot_id=op.slot_id,
                        expected_owner_id=op.expected_owner_id, link_tag=op.link_tag, link_uuid=op.link_uuid,
                        spool_id=int(eff_spool_id), manual_lock=bool(op.manual_lock),
                        dryer_feed=op.dryer_feed,
                    ))
                else:
                    await unassign_slot(SlotUnassignRequest(
                        printer_id=target_pr_id, ams_id=op.ams_id, slot_id=op.slot_id,
                    ))
                applied += 1
            elif op.kind == "mount_spool":
                target_pr_id = await _target_printer(op)
                if target_pr_id is None:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                mount_sid = int(eff_spool_id) if (eff_spool_id and eff_spool_id > 0) else None
                await _set_printer_mounted_spool(target_pr_id, mount_sid)
                applied += 1
            elif op.kind == "maint_done" and op.maint_id:
                owner = await _target_printer(op) if op.printer_serial or op.printer_id else None
                if op.printer_serial and not owner:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                hours = (op.maint_data or {}).get("current_hours")
                if hours is not None:
                    hours = _check_finite_float(hours, 0.0, 10000000.0, "current_hours")
                result = await _record_maintenance(
                    op.maint_id, MaintenancePerformRequest(notes=op.notes, op_id=op_id),
                    performed_at=op_dt, observed_hours=hours, printer_id=owner,
                )
                if result.get("deduplicated"):
                    skipped_duplicates += 1
                else:
                    applied += 1
                continue
            elif op.kind == "clear_plate":
                target = await _target_printer(op)
                title = str((op.print_data or {}).get("title") or "").strip()
                live_title = str(hub.state.get("subtask_name") or "").strip()
                if (_plate_busy() or target is None or target != active_printer_id
                        or target != hub.state.get("printer_id") or (title and title != live_title)):
                    skipped_stale += 1
                else:
                    await hub.acknowledge_plate_cleared(washed_pei=op.notes == "washed")
                    applied += 1
            elif op.kind == "spool_create" and isinstance(op.spool_data, dict):
                is_auto_rfid = bool(op.spool_data.get("_auto_rfid"))
                sdata = _sanitize_mobile_spool_dict(dict(op.spool_data))
                c_uuid = _create_uuid(op)
                c_cid = op.cloud_spool_id or sdata.get("cloud_spool_id")
                if c_uuid:
                    sdata["client_uuid"] = c_uuid
                if c_cid:
                    sdata["cloud_spool_id"] = int(c_cid)
                # Hard-ID idempotency: if a spool with this exact client_uuid, cloud_spool_id, or RFID already exists, reuse it!
                existing_real_id = await _resolve_existing_spool_id(
                    c_uuid,
                    c_cid,
                    tray_uuid_in=str(sdata.get("tray_uuid") or ""),
                    tag_uid_in=str(sdata.get("tag_uid") or ""),
                    include_archived=is_auto_rfid,
                )
                if existing_real_id is not None:
                    real_id = existing_real_id
                    if is_auto_rfid:
                        c_ar = await get_db()
                        try:
                            ar_row = await (await c_ar.execute("SELECT archived FROM spools WHERE id = ? LIMIT 1", (int(real_id),))).fetchone()
                        finally:
                            await c_ar.close()
                        if ar_row and int(ar_row["archived"] or 0) == 1:
                            if op.client_temp_id is not None:
                                archived_auto_rfid_temp_ids.add(int(op.client_temp_id))
                            if op.spool_id is not None and int(op.spool_id) < 0:
                                archived_auto_rfid_temp_ids.add(int(op.spool_id))
                    skipped_duplicates += 1
                else:
                    linked_manual_id = None if op.spool_data.get("_explicit_rfid") else await _link_existing_manual_bambu_spool_for_rfid(sdata)
                    if linked_manual_id is not None:
                        real_id = linked_manual_id
                        applied += 1
                    else:
                        created = await create_spool(SpoolCreate(**{k: v for k, v in sdata.items() if k in SpoolCreate.model_fields}))
                        real_id = int(created["id"])
                        batch_created_spools.add(real_id)
                        applied += 1
                if op.client_temp_id is not None:
                    temp_id_map[int(op.client_temp_id)] = real_id
                if op.spool_id and op.spool_id != real_id:
                    temp_id_map[int(op.spool_id)] = real_id
            elif op.kind == "spool_update" and eff_spool_id and eff_spool_id > 0 and isinstance(op.spool_data, dict):
                sdata = _sanitize_mobile_spool_dict(dict(op.spool_data))
                weight_keys = {"weight_used", "remaining_grams", "remaining_g", "label_weight"}
                stale_weight = bool(weight_keys.intersection(sdata)) and await _is_stale_spool_write(int(eff_spool_id), op.ts)
                if stale_weight:
                    for wk in weight_keys:
                        sdata.pop(wk, None)
                update_fields = {k: v for k, v in sdata.items() if k in SpoolUpdate.model_fields}
                if update_fields:
                    await update_spool(int(eff_spool_id), SpoolUpdate(**update_fields))
                # Exactly one outcome per operation. A reminder or label can be
                # applied even when the weight part is older than a fresh weigh-in.
                if stale_weight:
                    skipped_stale += 1
                elif update_fields:
                    applied += 1
                else:
                    raise ValueError("No supported spool fields")
            elif op.kind == "spool_refill" and eff_spool_id and eff_spool_id > 0:
                refill_val = op.is_refill
                if refill_val is None and isinstance(op.spool_data, dict) and "is_refill" in op.spool_data:
                    refill_val = bool(op.spool_data["is_refill"])
                if refill_val is not None:
                    await update_spool(int(eff_spool_id), SpoolUpdate(is_refill=bool(refill_val)))
                    applied += 1
                else:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
            elif op.kind == "spool_restore" and eff_spool_id and eff_spool_id > 0:
                await update_spool(int(eff_spool_id), SpoolUpdate(archived=0))
                applied += 1
            elif op.kind == "spool_finish" and (eff_spool_id or op.cloud_spool_id):
                fin_target_id = int(eff_spool_id) if (eff_spool_id and eff_spool_id > 0) else None
                if op.cloud_spool_id:
                    c_f = await get_db()
                    try:
                        await c_f.execute(
                            "INSERT OR IGNORE INTO deleted_cloud_spools (cloud_spool_id) VALUES (?)",
                            (int(op.cloud_spool_id),),
                        )
                        if fin_target_id is None:
                            cur_fl = await c_f.execute("SELECT id FROM spools WHERE cloud_spool_id = ? LIMIT 1", (int(op.cloud_spool_id),))
                            r_fl = await cur_fl.fetchone()
                            if r_fl:
                                fin_target_id = int(r_fl["id"])
                        await c_f.commit()
                    finally:
                        await c_f.close()
                if fin_target_id and fin_target_id > 0:
                    if await _is_stale_archive_write(int(fin_target_id), op.ts):
                        skipped_stale += 1
                    else:
                        c_chk = await get_db()
                        try:
                            ex = await (await c_chk.execute("SELECT id, archived FROM spools WHERE id = ? LIMIT 1", (int(fin_target_id),))).fetchone()
                        finally:
                            await c_chk.close()
                        if ex:
                            if int(ex["archived"] or 0) == 1:
                                skipped_duplicates += 1
                            else:
                                await finish_spool(int(fin_target_id), skip_calibration=op.skip_calibration)
                                applied += 1
                        else:
                            # Already permanently deleted on PC -> treat as idempotent duplicate so queue clears cleanly.
                            skipped_duplicates += 1
                else:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
            elif op.kind == "spool_delete" and (eff_spool_id or op.cloud_spool_id):
                del_target_id = int(eff_spool_id) if (eff_spool_id and eff_spool_id > 0) else None
                if op.cloud_spool_id:
                    c_t = await get_db()
                    try:
                        await c_t.execute("INSERT OR IGNORE INTO deleted_cloud_spools (cloud_spool_id) VALUES (?)", (int(op.cloud_spool_id),))
                        if del_target_id is None:
                            cur_loc = await c_t.execute("SELECT id FROM spools WHERE cloud_spool_id = ? LIMIT 1", (int(op.cloud_spool_id),))
                            r_loc = await cur_loc.fetchone()
                            if r_loc:
                                del_target_id = int(r_loc["id"])
                        await c_t.commit()
                    finally:
                        await c_t.close()
                if del_target_id and del_target_id > 0:
                    if await _is_stale_archive_write(int(del_target_id), op.ts):
                        skipped_stale += 1
                    else:
                        c_chk = await get_db()
                        try:
                            ex = await (await c_chk.execute("SELECT id, archived FROM spools WHERE id = ? LIMIT 1", (int(del_target_id),))).fetchone()
                        finally:
                            await c_chk.close()
                        if ex:
                            if not op.permanent and int(ex["archived"] or 0) == 1:
                                skipped_duplicates += 1
                            else:
                                await delete_spool(int(del_target_id), permanent=bool(op.permanent))
                                applied += 1
                        else:
                            # Already permanently deleted on PC -> treat as idempotent duplicate so queue clears cleanly.
                            skipped_duplicates += 1
                else:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
            elif op.kind == "history_link":
                if not await _link_print_history(op, eff_spool_id):
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                applied += 1
            elif op.kind == "print_quick_deduct" and (op.print_id or op.cloud_task_id):
                target_pid: int | None = None
                c_p = await get_db()
                try:
                    if op.print_id:
                        cur_pid = await c_p.execute("SELECT id FROM prints WHERE id = ? LIMIT 1", (int(op.print_id),))
                        r_pid = await cur_pid.fetchone()
                        if r_pid:
                            target_pid = int(r_pid["id"])
                    if target_pid is None and op.cloud_task_id:
                        cur_pr = await c_p.execute("SELECT id FROM prints WHERE cloud_task_id = ? LIMIT 1", (str(op.cloud_task_id),))
                        r_pr = await cur_pr.fetchone()
                        if r_pr:
                            target_pid = int(r_pr["id"])
                finally:
                    await c_p.close()
                if target_pid is None:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                qd_res = await quick_deduct_cancelled_print(
                    int(target_pid),
                    QuickDeductPrintRequest(
                        percent=op.deduct_percent,
                        grams=op.deduct_grams,
                        spool_id=int(eff_spool_id) if (eff_spool_id and eff_spool_id > 0) else None,
                    ),
                )
                _ = qd_res
                applied += 1
            elif op.kind == "print_note" and (op.print_id or op.cloud_task_id):
                result = await _append_print_note(
                    op.print_id, PrintNoteRequest(note=op.notes or "", op_id=op_id, title=(op.print_data or {}).get("title")),
                    task=str(op.cloud_task_id or "").strip(),
                )
                if result.get("waiting"):
                    unapplied_op_ids.append(op_id)
                elif result.get("deduplicated"):
                    skipped_duplicates += 1
                else:
                    applied += 1
                continue
            elif op.kind == "print_fav" and op.is_favorite is not None and (op.print_id or op.cloud_task_id):
                # An imported mobile print can have a different local row id.
                # Prefer the stable task id, or match the local id and its original title.
                c_pf = await get_db()
                try:
                    await c_pf.execute("BEGIN IMMEDIATE")
                    task = str(op.cloud_task_id or "").strip()
                    if task and task != "0":
                        cur_pf = await c_pf.execute("SELECT id, title FROM prints WHERE cloud_task_id = ? LIMIT 2", (task,))
                    else:
                        cur_pf = await c_pf.execute("SELECT id, title FROM prints WHERE id = ?", (op.print_id,))
                    found = await cur_pf.fetchall()
                    if not found and task and task != "0":
                        if op_id:
                            unapplied_op_ids.append(op_id)
                        continue
                    expect_title = (op.print_data or {}).get("title") if task in ("", "0") else None
                    matches = len(found) == 1 and (expect_title is None or found[0]["title"] == expect_title)
                    if matches:
                        await c_pf.execute("UPDATE prints SET is_favorite = ? WHERE id = ?",
                                           (int(op.is_favorite), found[0]["id"]))
                    if op_id:
                        await c_pf.execute("INSERT INTO processed_sync_ops (op_id) VALUES (?)", (op_id,))
                    await c_pf.commit()
                    if matches:
                        applied += 1
                    else:
                        skipped_stale += 1
                    continue
                finally:
                    await c_pf.close()
            elif op.kind == "bookmark_add" and isinstance(op.bookmark_data, dict):
                await save_model_bookmark(
                    ModelBookmarkPayload(**{k: v for k, v in op.bookmark_data.items() if k in ModelBookmarkPayload.model_fields})
                )
                applied += 1
            elif op.kind == "bookmark_del":
                bm = op.bookmark_data if isinstance(op.bookmark_data, dict) else {}
                plat_v = str(op.platform or bm.get("platform") or "").strip()
                ext_v = str(op.external_id or bm.get("external_id") or bm.get("id") or "").strip()
                if ext_v:
                    await delete_model_bookmark(ext_v, platform=plat_v, model_id=ext_v)
                    applied += 1
                else:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue

            elif op.kind == "drying_clear":
                await clear_drying_logs(DryingLogsClearRequest(spool_id=int(eff_spool_id) if (eff_spool_id and eff_spool_id > 0) else None))
                applied += 1
            elif op.kind == "maint_add" and isinstance(op.maint_data, dict):
                data = {k: v for k, v in op.maint_data.items() if k in MaintenanceCreateRequest.model_fields}
                if op.printer_serial or op.printer_id:
                    owner = await _target_printer(op)
                    if not owner:
                        if op_id:
                            unapplied_op_ids.append(op_id)
                        continue
                    data["printer_id"] = owner
                data["op_id"] = op_id
                result = await create_maintenance_item(MaintenanceCreateRequest(**data))
                if result.get("deduplicated"):
                    skipped_duplicates += 1
                else:
                    applied += 1
                continue
            elif op.kind == "maint_patch" and op.maint_id and isinstance(op.maint_data, dict):
                owner = await _target_printer(op) if op.printer_serial or op.printer_id else None
                if op.printer_serial and not owner:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                result = await _update_maintenance_item(
                    int(op.maint_id),
                    MaintenanceUpdateRequest(**{k: v for k, v in op.maint_data.items() if k in MaintenanceUpdateRequest.model_fields}),
                    printer_id=owner, op_id=op_id,
                )
                if result.get("deduplicated"):
                    skipped_duplicates += 1
                else:
                    applied += 1
                continue
            elif op.kind == "maint_del" and op.maint_id:
                await delete_maintenance_item(int(op.maint_id))
                applied += 1
            elif op.kind == "print_manual" and isinstance(op.print_data, dict):
                pdata = dict(op.print_data)
                if op.printer_serial or op.printer_id:
                    owner = await _target_printer(op)
                    if not owner:
                        if op_id:
                            unapplied_op_ids.append(op_id)
                        continue
                    pdata["printer_id"] = owner
                if eff_spool_id and eff_spool_id > 0:
                    pdata["spool_id"] = int(eff_spool_id)
                elif pdata.get("spool_id") is not None:
                    try:
                        nested_sid = int(pdata["spool_id"])
                        mapped_sid = temp_id_map.get(nested_sid, nested_sid)
                        if mapped_sid < 0:
                            if op_id:
                                unapplied_op_ids.append(op_id)
                            continue
                        pdata["spool_id"] = int(mapped_sid)
                    except (TypeError, ValueError):
                        pass
                if op.ts and not pdata.get("completed_at"):
                    pdata["completed_at"] = str(op.ts)
                saved_manual = await _save_manual_print(
                    ManualPrintCreateRequest(**{k: v for k, v in pdata.items() if k in ManualPrintCreateRequest.model_fields}),
                    op_id=op_id,
                )
                if saved_manual.get("deduplicated"):
                    skipped_duplicates += 1
                else:
                    applied += 1
                continue  # The creation receipt is committed alongside the debit.
            elif op.kind == "print_del" and (op.print_id or op.cloud_task_id):
                target_del_pid: int | None = None
                c_pd = await get_db()
                try:
                    if op.print_id:
                        cur_pd = await c_pd.execute("SELECT id FROM prints WHERE id = ? LIMIT 1", (int(op.print_id),))
                        r_pd = await cur_pd.fetchone()
                        if r_pd:
                            target_del_pid = int(r_pd["id"])
                    if target_del_pid is None and op.cloud_task_id:
                        cur_pd2 = await c_pd.execute("SELECT id FROM prints WHERE cloud_task_id = ? LIMIT 1", (str(op.cloud_task_id),))
                        r_pd2 = await cur_pd2.fetchone()
                        if r_pd2:
                            target_del_pid = int(r_pd2["id"])
                finally:
                    await c_pd.close()
                if target_del_pid is not None:
                    await delete_print(int(target_del_pid), restore_grams=bool(op.restore_grams))
                    applied += 1
                else:
                    skipped_duplicates += 1
            elif op.kind == "shop_to_stock" and op.shop_item_id:
                sdata = op.shop_data if isinstance(op.shop_data, dict) else {}
                req_dict = {k: v for k, v in sdata.items() if k in ShoppingToStockRequest.model_fields}
                if op.shop_count is not None and "count" not in req_dict:
                    req_dict["count"] = int(op.shop_count)
                purchase = await _transfer_to_stock(
                    int(op.shop_item_id), ShoppingToStockRequest(**req_dict) if req_dict else None,
                    op_id, op.stock_temp_ids,
                )
                if purchase.get("deduplicated"):
                    temp_id_map.update(purchase["stock_map"])
                    skipped_duplicates += 1
                    continue
                if op.stock_temp_ids:
                    temp_id_map.update(zip(op.stock_temp_ids, purchase["spool_ids"]))
                    batch_created_spools.update(purchase["spool_ids"])
                applied += 1
            elif op.kind == "shop_add" and isinstance(op.shop_data, dict):
                sd_in = dict(op.shop_data)
                source_id = sd_in.get("source_spool_id")
                if source_id is not None:
                    source_id = temp_id_map.get(int(source_id), int(source_id))
                    if source_id <= 0:
                        if op_id:
                            unapplied_op_ids.append(op_id)
                        continue
                # Share the same transaction as the web UI, including the idempotency key.
                item = ShoppingItemIn(
                    brand=sd_in.get("brand") or "Bambu Lab", material=sd_in.get("material") or "PLA",
                    subtype=sd_in.get("subtype") or "", color_name=sd_in.get("color_name") or "",
                    color_hex=sd_in.get("rgba") or sd_in.get("color_hex") or "#00AE42",
                    qty=max(1, min(99, int(sd_in.get("qty") or sd_in.get("quantity") or 1))),
                    refill_qty=sd_in.get("refill_qty"), spool_qty=sd_in.get("spool_qty"),
                    label_weight=sd_in.get("label_weight", 1000), source_spool_id=source_id,
                    is_refill=bool(sd_in.get("is_refill")), note=sd_in.get("note") or sd_in.get("notes") or "",
                    only_if_missing=sd_in.get("only_if_missing") is True, op_id=op_id,
                )
                added = await _add_shopping_item(item)
                if added.get("deduplicated"):
                    skipped_duplicates += 1
                else:
                    applied += 1
                continue
            elif op.kind == "shop_del" and op.shop_item_id:
                if int(op.shop_item_id) > 0:
                    data = op.shop_data or {}
                    await delete_shopping_item(int(op.shop_item_id), data.get("expected_qty"), data.get("expected_refill_qty"))
                    applied += 1
                else:
                    skipped_duplicates += 1
            elif op.kind == "printer_save" and isinstance(op.printer_data, dict):
                pd_in = dict(op.printer_data)
                sn_in = str(pd_in.get("serial_number") or "").strip()
                if sn_in:
                    p_name = str(pd_in.get("name") or f"Bambu Lab {pd_in.get('model') or 'A1 Mini'}").strip()
                    p_model = get_printer_spec(str(pd_in.get("model") or "A1 Mini"))["model"]
                    clear_lan = pd_in.get("clear_lan") is True
                    p_ip = str(pd_in.get("ip_address") or "").strip()
                    p_code = str(pd_in.get("access_code") or "").strip()
                    p_ams = str(pd_in.get("ams_type") or "ams_lite").strip().lower()
                    if p_ams not in AMS_TYPES:
                        p_ams = "ams_lite"
                    p_ams_cnt = max(0, min(4, int(pd_in.get("ams_count") if pd_in.get("ams_count") is not None else 1)))
                    c_pr = await get_db()
                    try:
                        cur_ex_pr = await c_pr.execute("SELECT * FROM printers WHERE serial_number = ? LIMIT 1", (sn_in,))
                        ex_pr = await cur_ex_pr.fetchone()
                        if ex_pr:
                            await c_pr.execute(
                                """UPDATE printers
                                   SET name = ?,
                                       model = ?,
                                       ip_address = CASE WHEN ? THEN '' ELSE COALESCE(NULLIF(?, ''), ip_address) END,
                                       access_code = CASE WHEN ? THEN '' ELSE COALESCE(NULLIF(?, ''), access_code) END,
                                       ams_type = ?,
                                       ams_count = ?,
                                       updated_at = datetime('now')
                                   WHERE id = ?""",
                                (p_name, p_model, clear_lan, p_ip, clear_lan, p_code, p_ams, p_ams_cnt, int(ex_pr["id"])),
                            )
                        else:
                            cur_cnt = await c_pr.execute("SELECT COUNT(*) AS cnt FROM printers WHERE is_active = 1")
                            has_act = int((await cur_cnt.fetchone())["cnt"] or 0) > 0
                            await c_pr.execute(
                                """INSERT INTO printers (name, serial_number, ip_address, access_code, model, ams_type, ams_count, is_active)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                                (p_name, sn_in, p_ip, p_code, p_model, p_ams, p_ams_cnt, 0 if has_act else 1),
                            )
                        if type(pd_in.get("lan_only")) is bool:
                            await c_pr.execute("UPDATE printers SET lan_only = ? WHERE serial_number = ?",
                                               (pd_in["lan_only"], sn_in))
                        await c_pr.commit()
                    finally:
                        await c_pr.close()
                    await hub.reload_active_printer_meta()
                    await hub.force_reconnect()
                    await hub.broadcast("refresh")
                    applied += 1
                else:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
            elif op.kind == "cloud_task_spool_map" and op.cloud_task_id and isinstance(op.slot_spool_map, dict):
                if any(sid < 0 and sid not in temp_id_map for sid in op.slot_spool_map.values()):
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                await _save_and_reconcile_cloud_task_spool_hint(
                    op.cloud_task_id,
                    op.slot_spool_map, op,
                    reconcile_existing=True,
                )
                applied += 1
            elif op.kind == "repair_accounting":
                c_rep = await get_db()
                try:
                    await c_rep.execute("BEGIN IMMEDIATE")
                    rep_settings = await get_all_settings(c_rep)
                    await _apply_accounting_repair(
                        c_rep,
                        rep_settings,
                        target_waste_pct=float(op.target_waste_pct if op.target_waste_pct is not None else 2.0),
                        reset_ema=bool(op.reset_ema if op.reset_ema is not None else True),
                    )
                    await c_rep.commit()
                finally:
                    await c_rep.close()
                applied += 1
            elif op.kind == "settings_patch" and isinstance(op.settings_data, dict):
                safe_mobile_settings_keys = {
                    "language",
                    "ui_theme",
                    "theme",
                    "update_channel",
                    "waste_multiplier_pct",
                    "filament_waste_pct",
                    "per_print_overhead_g",
                    "m983_flow_cal_overhead_g",
                    "ams_change_waste_g",
                    "dynamic_gcode_overhead",
                    "use_density_correction",
                    "auto_calibrate_waste_factor",
                    "per_nozzle_calibration",
                    "ams_tray_drift_enabled",
                    "ams_tray_drift_json",
                    "auto_create_rfid_spools",
                    "ignore_ams_rfid",
                    "auto_add_rfid_spools",
                    "energy_cost_per_kwh",
                    "energy_night_tariff_enabled",
                    "energy_night_rate_kwh",
                    "energy_g12_midday_enabled",
                    "energy_g12_weekend_enabled",
                    "energy_g12_weekends_enabled",
                    "printer_avg_watts",
                    "low_spool_threshold_g",
                    "material_reserves_g",
                    "bed_cooled_temp_c",
                    "voice_tts_enabled",
                    "tts_enabled",
                    "drying_reminder_enabled",
                    "debug_logging",
                    "debug_logging_enabled",
                }
                key_aliases = {
                    "filament_waste_pct": "waste_multiplier_pct",
                    "theme": "ui_theme",
                    "auto_add_rfid_spools": "auto_create_rfid_spools",
                    "energy_g12_weekends_enabled": "energy_g12_weekend_enabled",
                    "tts_enabled": "voice_tts_enabled",
                    "debug_logging_enabled": "debug_logging",
                }
                c_set = await get_db()
                try:
                    wrote_any = False
                    for raw_k, raw_v in op.settings_data.items():
                        k = str(raw_k or "").strip()
                        if k not in safe_mobile_settings_keys or raw_v is None:
                            continue
                        db_k = key_aliases.get(k, k)
                        if db_k == "material_reserves_g":
                            val_str = json.dumps(material_reserves(raw_v), sort_keys=True)
                        else:
                            val_str = "true" if raw_v is True else ("false" if raw_v is False else str(raw_v))
                        await set_setting(c_set, db_k, val_str)
                        wrote_any = True
                    if wrote_any:
                        await c_set.commit()
                finally:
                    await c_set.close()
                applied += 1
            elif str(op.kind or "").startswith(("queue_", "order_", "smart_plug_", "ai_", "ams_swap_")):
                # Retired v8.x feature op from an upgraded Android offline queue: discard cleanly so it never retries forever.
                logger.info("Retiring obsolete v8 mobile sync op %s (kind=%r)", op_id or "?", op.kind)
                skipped_duplicates += 1
            else:
                logger.warning("Mobile sync op %s has unsupported/incomplete kind=%r — not marking processed", op_id or "?", op.kind)
                if op_id:
                    unapplied_op_ids.append(op_id)
                continue

            if op_id:
                await _mark_op_processed(op_id)
        except HTTPException as exc:
            if exc.status_code in (409, 429, 500, 502, 503, 504):
                logger.warning("Mobile sync op %s transient HTTP %s (%s) — keeping queued for retry", op_id or "?", exc.status_code, exc.detail)
                if op_id:
                    failed_op_ids.append(op_id)
            else:
                # A permanent rejection (404 unknown spool, 400/422 invalid data): retrying will never succeed.
                logger.info("Mobile sync op %s rejected (%s): %s", op_id or "?", exc.status_code, exc.detail)
                if op_id:
                    rejected_op_ids.append(op_id)
                    await _mark_op_processed(op_id)
        except (ValidationError, ValueError) as exc:
            # Permanent schema/validation error: retrying will never succeed.
            logger.info("Mobile sync op %s rejected (validation): %s", op_id or "?", exc)
            if op_id:
                rejected_op_ids.append(op_id)
                await _mark_op_processed(op_id)
        except Exception as exc:
            # Transient failure (e.g. "database is locked"): NOT applied and NOT marked processed. Report it so
            # the phone keeps the op queued instead of silently dropping the offline change.
            logger.warning("Mobile sync op %s failed, phone should retry: %s", op_id or "?", exc)
            if op_id:
                failed_op_ids.append(op_id)
    try:
        c_post_dry = await get_db()
        try:
            await _auto_complete_expired_dryers(c_post_dry)
            await c_post_dry.commit()
        finally:
            await c_post_dry.close()
    except Exception:
        pass
    return {
        "ok": True,
        "applied": applied,
        "skipped_duplicates": skipped_duplicates,
        "skipped_stale": skipped_stale,
        "unapplied_op_ids": unapplied_op_ids,
        "failed_op_ids": failed_op_ids,
        "rejected_op_ids": rejected_op_ids,
        "id_map": temp_id_map,
    }

def _serialize_saved_bookmark(row: Any) -> dict[str, Any]:
    d = dict(row)
    d["has_3mf"] = bool(d.get("has_3mf"))
    d["weight_g"] = round(float(d.get("weight_g") or 0.0), 1)
    d["duration_sec"] = int(d.get("duration_sec") or 0)
    return d

def _is_private_lan_request(request: Request) -> bool:
    """True when client IP is loopback, RFC1918 LAN, or Tailscale CGNAT (100.64.0.0/10)."""
    import ipaddress
    host = (request.client.host if request.client else "") or ""
    host = host.strip().lower()
    if host.startswith("::ffff:"):
        host = host[len("::ffff:"):]
    if host in _LOCAL_CLIENT_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_loopback or ip.is_private or ip.is_link_local:
            return True
        if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"):
            return True
    except ValueError:
        return False
    return False


async def _request_has_pair_auth(request: Request) -> bool:
    """Loopback clients, opted-in headless private LAN/Tailscale clients, or paired mobile Bearer token."""
    _is_local_fn = getattr(sys.modules.get("backend.main"), "_is_local_request", _is_local_request)
    if _is_local_fn(request):
        return True
    if not pi_server.enabled() and (os.environ.get("SPOOLPILOT_ALLOW_LAN_UI") or "").strip().lower() in ("1", "true", "yes", "on"):
        if _is_private_lan_request(request):
            return True
    auth = (request.headers.get("authorization") or "").strip()
    supplied = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not supplied and not (pi_server.enabled() and request.cookies.get(pi_server.COOKIE)):
        return False
    conn = await get_db()
    try:
        saved = (await get_setting(conn, "mobile_pair_token", "") or "").strip()
    finally:
        await conn.close()
    if supplied:
        return bool(saved) and hmac.compare_digest(supplied.encode(), saved.encode())
    return pi_server.valid_cookie(request, saved)

def _redact_bundle_account_secrets(bundle: dict[str, Any]) -> dict[str, Any]:
    """Strip Bambu account and printer credentials from a bundle served to an unpaired LAN client."""
    cloud = bundle.get("cloud")
    if isinstance(cloud, dict):
        cloud["token"] = ""
    bundle.pop("paired_gemini_api_key", None)
    st_b = bundle.get("settings")
    if isinstance(st_b, dict):
        st_b["ntfy_topic"] = ""
        st_b["discord_webhook_url"] = ""
    for key in ("printer", "printer_config"):
        p = bundle.get(key)
        if isinstance(p, dict):
            p["access_code"] = ""
            p["api_key"] = ""
    for plist_key in ("printers_list", "printers"):
        for p_item in (bundle.get(plist_key) or []):
            if isinstance(p_item, dict):
                p_item["access_code"] = ""
                p_item["api_key"] = ""
    bundle["secrets_redacted"] = True
    return bundle

async def _build_mobile_standalone_bundle(port: int = 8090, lang: str = "", full_export: bool = False):
    """Export complete state so the Android APK works 100% standalone when PC is powered OFF."""
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        printer_id = int(pr["id"]) if pr else None

        slots, assignments_by_spool = await _build_slots_view(conn, pr, default_cost_kg, settings)
        if full_export:
            cur_s = await conn.execute("SELECT * FROM spools ORDER BY id ASC")
            spools = [_serialize_spool(r, default_cost_kg, assignments_by_spool, settings) for r in await cur_s.fetchall()]
            archived_spools = [sp for sp in spools if sp.get("archived")]
            active_spools = [sp for sp in spools if not sp.get("archived")]
        else:
            cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
            spools = [_serialize_spool(r, default_cost_kg, assignments_by_spool, settings) for r in await cur_s.fetchall()]
            active_spools = spools
            cur_arch = await conn.execute("SELECT * FROM spools WHERE archived = 1 ORDER BY id DESC LIMIT 200")
            archived_spools = [_serialize_spool(r, default_cost_kg, assignments_by_spool, settings) for r in await cur_arch.fetchall()]
        await _mark_other_mounts(conn, active_spools, printer_id)
        filament_shopping_list = await enrich_spools_with_burn_rate(conn, active_spools, settings)
        waste_summary = await _compute_waste_summary(conn)
        spools_lookup_mob = await _load_spools_lookup(conn)
        if full_export:
            cur_pr = await conn.execute(
                "SELECT * FROM prints ORDER BY COALESCE(completed_at, started_at, created_at) DESC, id DESC"
            )
            prints = [_serialize_print(r, spools_lookup_mob) for r in await cur_pr.fetchall()]
            drying_logs = await _load_all_drying_logs(conn, limit=50000)
            spool_usage_logs = await _load_spool_usage_logs(conn, spool_id=None, limit=50000)
            queue_items: list[dict[str, Any]] = []
            lib_items: list[dict[str, Any]] = []
            ord_items: list[dict[str, Any]] = []
            cur_bm = await conn.execute("SELECT * FROM saved_models ORDER BY id DESC")
            bookmarks_items = [_serialize_saved_bookmark(r) for r in await cur_bm.fetchall()]
        else:
            cur_pr = await conn.execute(
                "SELECT * FROM prints ORDER BY COALESCE(completed_at, started_at, created_at) DESC, id DESC LIMIT 400"
            )
            prints = [_serialize_print(r, spools_lookup_mob) for r in await cur_pr.fetchall()]
            drying_logs = await _load_all_drying_logs(conn, limit=150)
            spool_usage_logs = await _load_spool_usage_logs(conn, spool_id=None, limit=600)
            queue_items = []
            lib_items = []
            ord_items = []
            cur_bm = await conn.execute("SELECT * FROM saved_models ORDER BY id DESC LIMIT 120")
            bookmarks_items = [_serialize_saved_bookmark(r) for r in await cur_bm.fetchall()]
        cur_sa_all = await conn.execute("SELECT printer_id, ams_id, slot_id, spool_id, manual_lock FROM slot_assignments ORDER BY printer_id, ams_id, slot_id")
        all_slot_assignments = [
            {
                "printer_id": int(r["printer_id"]),
                "ams_id": int(r["ams_id"]),
                "slot_id": int(r["slot_id"]),
                "spool_id": int(r["spool_id"]),
                "manual_lock": bool(r["manual_lock"]),
            }
            for r in await cur_sa_all.fetchall()
        ]
        all_printers_rows = await (await conn.execute("SELECT * FROM printers ORDER BY is_active DESC, id ASC")).fetchall()
        maint_items = []
        due_maint_count = 0
        warn_h = _float_set(settings, "maintenance_warn_before_hours", 5.0)
        for pr_row in all_printers_rows:
            pid_i = int(pr_row["id"])
            total_h = _compute_printer_total_hours(pr_row)
            cur_m = await conn.execute("SELECT * FROM maintenance_items WHERE printer_id = ? ORDER BY interval_hours ASC", (pid_i,))
            for mr in await cur_m.fetchall():
                mi = _serialize_maintenance_item(mr, total_h, warn_h)
                mi["printer_name"] = pr_row["name"] or pr_row["model"] or f"Printer #{pid_i}"
                maint_items.append(mi)
                if pid_i == printer_id and mi.get("enabled") and mi.get("status") == "due":
                    due_maint_count += 1
        cur_ml = await conn.execute("SELECT * FROM maintenance_logs ORDER BY id ASC")
        maint_logs = [dict(r) for r in await cur_ml.fetchall()]

        active_printer_cfg = _serialize_printer_row(pr, due_maint_count=due_maint_count)
        printers_list = await _load_all_printers_serialized(conn)
        cur_all_p = await conn.execute("SELECT * FROM printers ORDER BY id ASC")
        raw_printers_by_id = {int(r["id"]): r for r in await cur_all_p.fetchall()}
        for p_item in printers_list:
            pid = int(p_item.get("id") or 0)
            if pid and pid == printer_id:
                p_item["slots"] = slots
            elif pid in raw_printers_by_id:
                p_slots, _ = await _build_slots_view(conn, raw_printers_by_id[pid], default_cost_kg, settings)
                p_item["slots"] = p_slots
        lib_enriched: list[dict[str, Any]] = []
        ui_lang = (lang or settings.get("language") or "en").strip()
        active_print_filament = _compute_active_print_filament(hub.state, slots, active_spools, prints, lang=ui_lang, settings=settings)

        from .services.slot_forecast import forecasts
        slot_forecasts = forecasts(hub._active_session, hub.state, slots, settings)
        cur_del_cs = await conn.execute("SELECT cloud_spool_id FROM deleted_cloud_spools")
        deleted_cloud_spool_ids = [int(r["cloud_spool_id"]) for r in await cur_del_cs.fetchall() if r["cloud_spool_id"]]
        cur_del_ct = await conn.execute("SELECT cloud_task_id FROM deleted_cloud_tasks")
        deleted_cloud_task_ids = [str(r["cloud_task_id"]) for r in await cur_del_ct.fetchall() if r["cloud_task_id"]]

        try:
            shop_sql = "SELECT * FROM shopping_list ORDER BY bought ASC, id DESC" if full_export else "SELECT * FROM shopping_list ORDER BY bought ASC, id DESC LIMIT 200"
            cur_shop = await conn.execute(shop_sql)
            shopping_items = [_serialize_shop_item(r) for r in await cur_shop.fetchall()]
        except Exception:  # noqa: BLE001 - optional in the bundle
            shopping_items = []
        try:
            cur_cat = await conn.execute(
                "SELECT manufacturer, material, color_name, hex_color FROM color_catalog ORDER BY manufacturer ASC, material ASC, color_name ASC"
            )
            catalog_colors = [
                {
                    "manufacturer": r["manufacturer"],
                    "material": r["material"],
                    "color_name": r["color_name"],
                    "hex_color": r["hex_color"],
                }
                for r in await cur_cat.fetchall()
            ]
        except Exception:  # noqa: BLE001 - optional in the bundle
            catalog_colors = []
        try:
            cur_tares = await conn.execute("SELECT name, core_weight FROM spool_catalog ORDER BY name ASC")
            spool_tares = [
                {"name": r["name"], "core_weight": float(r["core_weight"] or 250.0)}
                for r in await cur_tares.fetchall()
            ]
        except Exception:  # noqa: BLE001 - optional in the bundle
            spool_tares = []
        return {
            "version": _get_app_version(),
            "app_name": "SpoolPilot",
            "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "lan_base_url": f"http://{get_local_lan_ip()}:{port}",
            "has_configured_printer": pr is not None,
            "deleted_cloud_spool_ids": deleted_cloud_spool_ids,
            "deleted_cloud_task_ids": deleted_cloud_task_ids,
            "printer": active_printer_cfg,
            "slot_forecasts": slot_forecasts,
            "active_print_filament": active_print_filament,
            "printer_config": active_printer_cfg,
            "printers_list": printers_list,
            "hardware_catalog": _hardware_catalog_dict(),
            "catalog_colors": catalog_colors,
            "spool_tares": spool_tares,
            "cloud": {
                "token": settings.get("bambu_cloud_token") or "",
                "email": settings.get("bambu_cloud_email") or "",
                "uid": settings.get("bambu_cloud_uid") or "",
                "region": settings.get("bambu_cloud_region") or "global",
                "baseline_task_id": settings.get("cloud_baseline_task_id") or "0",
            },
            "settings": {
                "language": settings.get("language") or "en",
                "currency": settings.get("currency") or "PLN",
                "fx_rates": dict(FX_RATES_FROM_PLN),
                "bambu_cloud_region": settings.get("bambu_cloud_region") or "global",
                "auto_check_updates": _bool_set(settings, "auto_check_updates", True),
                "update_channel": normalize_channel(settings.get("update_channel")),
                "preferred_slicer": settings.get("preferred_slicer") or "auto",
                "export_all_slicers": _bool_set(settings, "export_all_slicers", True),
                "default_cost_per_kg": default_cost_kg,
                "energy_cost_per_kwh": _float_set(settings, "energy_cost_per_kwh", 1.15),
                "energy_night_rate_kwh": _float_set(settings, "energy_night_rate_kwh", 0.75),
                "energy_night_tariff_enabled": _bool_set(settings, "energy_night_tariff_enabled", False),
                "energy_night_start": settings.get("energy_night_start") or "22:00",
                "energy_night_end": settings.get("energy_night_end") or "06:00",
                "energy_g12_midday_enabled": _bool_set(settings, "energy_g12_midday_enabled", False),
                "energy_g12_midday_start": settings.get("energy_g12_midday_start") or "13:00",
                "energy_g12_midday_end": settings.get("energy_g12_midday_end") or "15:00",
                "energy_g12_weekend_enabled": _bool_set(settings, "energy_g12_weekend_enabled", False),
                "printer_avg_watts": _float_set(settings, "printer_avg_watts", 95.0),
                "machine_depreciation_pln_h": _float_set(settings, "machine_depreciation_pln_h", 1.50),
                "labor_rate_pln_h": _float_set(settings, "labor_rate_pln_h", 40.0),
                "printer_purchase_price_pln": _float_set(settings, "printer_purchase_price_pln", 899.0),
                "voice_tts_enabled": _bool_set(settings, "voice_tts_enabled", False),
                "debug_logging": _bool_set(settings, "debug_logging", False),
                "auto_finish_photo": _bool_set(settings, "auto_finish_photo", True),
                "auto_clear_finished_after_cooldown": _bool_set(settings, "auto_clear_finished_after_cooldown", True),
                "blink_led_on_finish": _bool_set(settings, "blink_led_on_finish", False),
                "active_fan_until_bed_cooled": _bool_set(settings, "active_fan_until_bed_cooled", False),
                "disable_ams_auto_unload": _bool_set(settings, "disable_ams_auto_unload", False),
                "prints_since_pei_wash": _int_set(settings, "prints_since_pei_wash", 0),
                "low_spool_threshold_g": _float_set(settings, "low_spool_threshold_g", 100.0),
                "material_reserves_g": stored_reserves(settings),
                "notify_low_spool": _bool_set(settings, "notify_low_spool", True),
                "per_print_overhead_g": _float_set(settings, "per_print_overhead_g", 1.5),
                "dynamic_gcode_overhead": _bool_set(settings, "dynamic_gcode_overhead", True),
                "m983_flow_cal_overhead_g": _float_set(settings, "m983_flow_cal_overhead_g", 0.95),
                "track_manual_load_purge": _bool_set(settings, "track_manual_load_purge", True),
                "manual_load_purge_g": _float_set(settings, "manual_load_purge_g", 1.0),
                "use_density_correction": _bool_set(settings, "use_density_correction", True),
                "per_material_calibration": _bool_set(settings, "per_material_calibration", True),
                "per_nozzle_calibration": _bool_set(settings, "per_nozzle_calibration", True),
                "material_waste_factors": _parse_json_dict_setting(settings, "material_waste_factors_json"),
                "ams_change_waste_g": _float_set(settings, "ams_change_waste_g", 0.10),
                "waste_multiplier_pct": _float_set(settings, "waste_multiplier_pct", 2.0),
                "auto_calibrate_waste_factor": _bool_set(settings, "auto_calibrate_waste_factor", True),
                "waste_calibration_samples": _int_set(settings, "waste_calibration_samples", 0),
                "waste_last_calibrated_at": settings.get("waste_last_calibrated_at") or "",
                "waste_last_drift_g": _float_set(settings, "waste_last_drift_g", 0.0),
                "ams_tray_drift_enabled": _bool_set(settings, "ams_tray_drift_enabled", True),
                "ams_tray_drift": _parse_json_dict_setting(settings, "ams_tray_drift_json"),
                "extra_reusable_spools": _int_set(settings, "extra_reusable_spools", 0),
                "cloud_sync_enabled": _bool_set(settings, "cloud_sync_enabled", True),
                "cloud_sync_interval_sec": _int_set(settings, "cloud_sync_interval_sec", 60),
                "auto_create_rfid_spools": _bool_set(settings, "auto_create_rfid_spools", True),
                "ignore_ams_rfid": _bool_set(settings, "ignore_ams_rfid", False),
                "quiet_hours_enabled": _bool_set(settings, "quiet_hours_enabled", False),
                "quiet_hours_start": settings.get("quiet_hours_start") or "22:00",
                "quiet_hours_end": settings.get("quiet_hours_end") or "07:00",
                "notify_windows_toast": _bool_set(settings, "notify_windows_toast", True),
                "notify_browser": _bool_set(settings, "notify_browser", True),
                "notify_sound": _bool_set(settings, "notify_sound", True),
                "notify_print_finish": _bool_set(settings, "notify_print_finish", True),
                "notify_print_failed": _bool_set(settings, "notify_print_failed", True),
                "notify_stage_changes": _bool_set(settings, "notify_stage_changes", True),
                "notify_progress_milestones": _bool_set(settings, "notify_progress_milestones", True),
                "notify_bed_cooled": _bool_set(settings, "notify_bed_cooled", True),
                "notify_drying_reminder": _bool_set(settings, "notify_drying_reminder", True),
                "notify_maintenance_due": _bool_set(settings, "notify_maintenance_due", True),
                "notify_printer_offline": _bool_set(settings, "notify_printer_offline", True),
                "notify_printer_online": _bool_set(settings, "notify_printer_online", True),
                "ntfy_topic": settings.get("ntfy_topic") or "",
                "discord_webhook_url": settings.get("discord_webhook_url") or "",
                "ai_guard_enabled": _bool_set(settings, "ai_guard_enabled", True),
                "ai_guard_auto_pause": _bool_set(settings, "ai_guard_auto_pause", False),
                "ai_guard_auto_light": _bool_set(settings, "ai_guard_auto_light", True),
                "ai_guard_interval_sec": _int_set(settings, "ai_guard_interval_sec", 150),
                "ai_guard_sensitivity": _float_set(settings, "ai_guard_sensitivity", 72.0),
                "gemini_vision_configured": bool((settings.get("gemini_api_key") or "").strip()),
                "smart_plug_enabled": _bool_set(settings, "smart_plug_enabled", False),
                "smart_plug_type": settings.get("smart_plug_type") or "shelly",
                "smart_plug_ip": settings.get("smart_plug_ip") or "",
                "smart_plug_user": settings.get("smart_plug_user") or "",
                "smart_plug_device_id": settings.get("smart_plug_device_id") or "",
                "smart_plug_auto_off_night": _bool_set(settings, "smart_plug_auto_off_night", False),
                "smart_plug_off_nozzle_c": _float_set(settings, "smart_plug_off_nozzle_c", 50.0),
                "watch_windows_downloads": _bool_set(settings, "watch_windows_downloads", True),
                "auto_open_caught_in_studio": _bool_set(settings, "auto_open_caught_in_studio", False),
                "studio_inject_ams_spools": _bool_set(settings, "studio_inject_ams_spools", True),
                "studio_auto_sync_spools": _bool_set(settings, "studio_auto_sync_spools", True),
                "studio_sync_interval_min": _int_set(settings, "studio_sync_interval_min", 15),
                "studio_weight_in_preset_name": False,
                "start_with_windows": _bool_set(settings, "start_with_windows", True),
                "close_to_tray": _bool_set(settings, "close_to_tray", True),
                "last_studio_sync_at": settings.get("last_studio_sync_at") or settings.get("last_studio_filament_sync_at") or "",
                "last_studio_sync_count": _int_set(settings, "last_studio_sync_count", _int_set(settings, "last_studio_filament_sync_count", 0)),
                "backup_auto_enabled": _bool_set(settings, "backup_auto_enabled", True),
                "backup_after_print": _bool_set(settings, "backup_after_print", True),
                "backup_interval_hours": _int_set(settings, "backup_interval_hours", 24),
                "backup_keep_count": _int_set(settings, "backup_keep_count", 10),
                "backup_include_thumbnails": _bool_set(settings, "backup_include_thumbnails", False),
                "backup_local_dir": settings.get("backup_local_dir") or "",
                "backup_sync_documents_local": _bool_set(settings, "backup_sync_documents_local", True),
                "backup_sync_gdrive_local": _bool_set(settings, "backup_sync_gdrive_local", True),
                "backup_sync_onedrive_local": _bool_set(settings, "backup_sync_onedrive_local", True),
                "backup_sync_dropbox_local": _bool_set(settings, "backup_sync_dropbox_local", False),
                "backup_sync_mega_local": _bool_set(settings, "backup_sync_mega_local", False),
                "webdav_url": settings.get("webdav_url") or "",
                "webdav_user": settings.get("webdav_user") or "",
                "webdav_configured": bool((settings.get("webdav_url") or "").strip()),
                "dropbox_configured": bool((settings.get("dropbox_access_token") or "").strip()),
                "thingiverse_configured": bool((settings.get("thingiverse_api_token") or "").strip()),
                "last_backup_at": settings.get("last_backup_at") or "",
                "last_backup_path": settings.get("last_backup_path") or "",
                "csv_delimiter": settings.get("csv_delimiter") or ";",
                "search_bilingual_enabled": _bool_set(settings, "search_bilingual_enabled", True),
                "search_default_sort": settings.get("search_default_sort") or "smart",
                "reorder_lead_days": _int_set(settings, "reorder_lead_days", 5),
                "bed_cooled_temp_c": _float_set(settings, "bed_cooled_temp_c", 35.0),
                "dry_days_pa_tpu": _int_set(settings, "dry_days_pa_tpu", 3),
                "dry_days_petg_abs": _int_set(settings, "dry_days_petg_abs", 7),
                "dry_days_pla": _int_set(settings, "dry_days_pla", 30),
                "dry_days_petg_tpu": _int_set(settings, "dry_days_petg_tpu", 14),
                "pei_wash_interval_prints": _int_set(settings, "pei_wash_interval_prints", 15),
                "maintenance_warn_before_hours": _float_set(settings, "maintenance_warn_before_hours", 5.0),
                "ams_humidity_alert_pct": _int_set(settings, "ams_humidity_alert_pct", 35),
                "notify_ams_humidity": _bool_set(settings, "notify_ams_humidity", True),
                "quote_default_margin_pct": _float_set(settings, "quote_default_margin_pct", 30.0),
                "quote_default_vat_pct": _float_set(settings, "quote_default_vat_pct", 23.0),
                "quote_default_waste_pct": _float_set(settings, "quote_default_waste_pct", 10.0),
                "quote_default_risk_pct": _float_set(settings, "quote_default_risk_pct", 5.0),
                "default_spool_tare_g": _float_set(settings, "default_spool_tare_g", 250.0),
                "default_filament_diameter_mm": _float_set(settings, "default_filament_diameter_mm", 1.75),
                "auto_archive_empty_g": _float_set(settings, "auto_archive_empty_g", 0.0),
                "temp_unit": (settings.get("temp_unit") or "C").upper(),
                "ui_theme": (settings.get("ui_theme") or "dark").lower(),
                "ui_density": (settings.get("ui_density") or "comfortable").lower(),
                "ui_experience_mode": (settings.get("ui_experience_mode") or "clean").lower(),
            },
            "slots": [
                {
                    "ams_id": s["ams_id"],
                    "slot_id": s["slot_id"],
                    "title": s["title"],
                    "subtitle": s["subtitle"],
                    "unit_group": s["unit_group"],
                    "ams_type": s["ams_type"],
                    "is_external": s["is_external"],
                    "unit_telemetry": s["unit_telemetry"],
                    "spool_id": s["spool"]["id"] if s["spool"] else None,
                    "hardware": s.get("hardware"),
                    "manual_lock": bool(s.get("manual_lock")),
                    "assigned_at": s.get("assigned_at"),
                    "dryer_feed": s.get("dryer_feed"),
                    "backup_group_peers": s.get("backup_group_peers") or [],
                }
                for s in slots
            ],
            "ams_slot_overrides": hub.state.get("ams_slot_overrides") or {},
            "ams_backup_groups": hub.state.get("ams_backup_groups") or [],
            "ams_auto_switch": hub.state.get("ams_auto_switch"),
            "mqtt_capabilities": hub.get_mqtt_capabilities(),
            "auth_locked_fw_suspected": bool(hub.state.get("auth_locked_fw_suspected")),
            "mqtt_write_blocked": bool(hub.state.get("mqtt_write_blocked")),
            "mqtt_write_restricted": bool(hub.is_mqtt_write_restricted()),
            "mqtt_cloud_safe_mode": str(hub.state.get("mqtt_cloud_safe_mode") or "auto"),
            "slot_assignments": all_slot_assignments,
            "spools": spools,
            "archived_spools": archived_spools,
            "filament_shopping_list": filament_shopping_list,
            "shopping_items": shopping_items,
            "waste_summary": waste_summary,
            "prints": prints,
            "drying_logs": drying_logs,
            "spool_usage_logs": spool_usage_logs,
            "queue": queue_items,
            "library": lib_enriched,
            "bookmarks": bookmarks_items,
            "saved_models": bookmarks_items,
            "orders": ord_items,
            "maintenance": maint_items,
            "maintenance_items": maint_items,
            "maintenance_logs": maint_logs,
            "fx_rates": dict(FX_RATES_FROM_PLN),
        }
    finally:
        await conn.close()

async def _ensure_mobile_pair_token(conn: Any, rotate: bool = False) -> str:
    import secrets

    existing = (await get_setting(conn, "mobile_pair_token", "") or "").strip()
    if existing and not rotate:
        return existing
    fresh = secrets.token_urlsafe(18)
    await set_setting(conn, "mobile_pair_token", fresh)
    await conn.commit()
    return fresh

def _resolve_server_port(request: Request | None = None) -> int:
    import os

    if request is not None and request.url.port:
        return int(request.url.port)
    return int(os.environ.get("SPOOLPILOT_PORT") or os.environ.get("BAMBUSPOOL_PORT") or 8090)

def _build_mobile_pair_urls(port: int, pair_token: str) -> dict[str, str]:
    from urllib.parse import urlencode

    lan_ip = get_local_lan_ip()
    ts_ip = get_tailscale_ip()
    lan_base = f"http://{lan_ip}:{port}"
    ts_base = f"http://{ts_ip}:{port}" if ts_ip else ""
    qs = urlencode({"lan": lan_base, "ts": ts_base, "t": pair_token})
    pair_http_url = f"{lan_base}/pair?{qs}"
    pair_deep_link = f"spoolpilot://pair?{qs}"
    return {
        "lan_url": lan_base,
        "tailscale_url": ts_base,
        "pair_url": pair_http_url,
        "pair_deep_link": pair_deep_link,
    }

_LOCAL_CLIENT_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}

def _is_local_request(request: Request) -> bool:
    """True when the HTTP client is this PC itself (loopback). The mobile pairing token is a secret that unlocks
    `/api/mobile/pair-claim` (printer access code + Gemini key), so it may only be shown on the PC's own screen."""
    host = (request.client.host if request.client else "") or ""
    host = host.strip().lower()
    if host.startswith("::ffff:"):
        host = host[len("::ffff:"):]
    return host in _LOCAL_CLIENT_HOSTS or host.startswith("127.")

_PAIR_LOCAL_ONLY_DETAIL = (
    "The pairing QR code can only be shown on the PC running SpoolPilot (open SpoolPilot on that PC). "
    "Headless server? Start it with SPOOLPILOT_ALLOW_LAN_PAIRING=1 to allow pairing from the LAN."
)

def _pairing_allowed(request: Request) -> bool:
    """Pairing secrets are shown on the PC itself, or on any LAN client when explicitly enabled for headless
    installs (Raspberry Pi / NAS / Docker) via SPOOLPILOT_ALLOW_LAN_PAIRING=1."""
    _is_local_fn = getattr(sys.modules.get("backend.main"), "_is_local_request", _is_local_request)
    if _is_local_fn(request):
        return True
    import os

    flag = (os.environ.get("SPOOLPILOT_ALLOW_LAN_PAIRING") or os.environ.get("BAMBUSPOOL_ALLOW_LAN_PAIRING") or "").strip().lower()
    return flag in ("1", "true", "yes", "on")

async def _auto_import_bound_cloud_printers(token: str, region: str) -> int:
    """1-click Bambu Cloud Onboarding: auto-import any bound Bambu printers missing from local DB."""
    if not token:
        return 0
    try:
        _get_bound_fn = getattr(sys.modules.get("backend.main"), "get_bound_devices", get_bound_devices)
        devs = await _get_bound_fn(token, region)
    except Exception as exc:
        logger.debug("Auto-import bound Cloud devices skipped: %s", exc)
        return 0
    if not devs:
        return 0
    imported = 0
    conn = await get_db()
    try:
        existing_rows = await (await conn.execute("SELECT id, serial_number, is_active FROM printers")).fetchall()
        existing_sns = {str(r["serial_number"] or "").strip().upper() for r in existing_rows if r["serial_number"]}
        has_active = any(int(r["is_active"] or 0) == 1 for r in existing_rows)
        for d in devs:
            if not isinstance(d, dict):
                continue
            sn = str(d.get("dev_id") or d.get("serial_number") or "").strip()
            if not sn or sn.upper() in existing_sns:
                continue
            name = str(d.get("name") or f"Bambu {sn[-4:]}").strip() or f"Bambu {sn[-4:]}"
            model = detect_model_from_cloud_device(d) or "A1"
            spec = get_printer_spec(model)
            ams_type = str(spec.get("default_ams_type") or "ams")
            ams_count = 1 if ams_type != "none" else 0
            make_active = 1 if (not has_active and imported == 0) else 0
            cur = await conn.execute(
                """INSERT INTO printers (name, brand, driver_type, model, serial_number, ip_address, access_code, ams_type, ams_count, bed_x, bed_y, bed_z, avg_watts, is_active)
                   VALUES (?, 'Bambu Lab', 'bambu', ?, ?, '', '', ?, ?, ?, ?, ?, ?, ?)""",
                (
                    name,
                    model,
                    sn,
                    ams_type,
                    ams_count,
                    int(spec.get("bed_x") or 256),
                    int(spec.get("bed_y") or 256),
                    int(spec.get("bed_z") or 256),
                    float(spec.get("avg_watts") or 110.0),
                    make_active,
                ),
            )
            pid = cur.lastrowid
            if pid:
                await _seed_default_maintenance_if_empty(conn, int(pid), model, 0.0)
                if make_active:
                    has_active = True
            existing_sns.add(sn.upper())
            imported += 1
        if imported:
            await conn.commit()
    finally:
        await conn.close()
    return imported

async def _save_cloud_token(token: str, email: str, region: str, uid: str | None = None) -> int:
    if not uid:
        v = await validate_and_get_uid(token, region)
        uid = v.get("uid") or ""
    conn = await get_db()
    try:
        await set_setting(conn, "bambu_cloud_token", token)
        if email:
            await set_setting(conn, "bambu_cloud_email", email.strip())
        await set_setting(conn, "bambu_cloud_region", region)
        if uid:
            await set_setting(conn, "bambu_cloud_uid", uid)
        await conn.commit()
    finally:
        await conn.close()
    hub.state["cloud_session_expired"] = False
    hub.state["cloud_session_error"] = ""
    clear_cloud_session_expired()
    imported = await _auto_import_bound_cloud_printers(token, region)
    await hub.force_reconnect()
    return imported

def _build_actionable_conn_hint(drv_type: str, err_msg: str, ip: str, port: int) -> str:
    low = (err_msg or "").lower()
    if drv_type == "bambu":
        if "auth" in low or "rc=4" in low or "rc=5" in low or "expired" in low or "401" in low or "403" in low:
            return "Your Bambu Cloud session expired or was rejected — sign in again in Settings → Bambu Cloud."
        return "Sign in to your Bambu Cloud account in Settings to receive live AMS & print telemetry."
    if drv_type == "moonraker":
        if "401" in low or "403" in low or "auth" in low or "key" in low:
            return "Moonraker rejected authentication — paste your Moonraker API Key or add your PC's IP to [authorization] trusted_clients in moonraker.conf."
        return f"Port {port or 7125} did not respond on {ip or 'host'}. Verify Klipper/Moonraker is running (port 7125; on Creality K1/K2 enable Fluidd/Moonraker via Helper Script) and check Windows Firewall / Wi-Fi subnet."
    if drv_type == "prusalink":
        if "401" in low or "403" in low or "auth" in low:
            return "PrusaLink rejected credentials — copy the exact API Key or Digest Password from the printer LCD (Settings → Network → PrusaLink)."
        return f"Could not reach PrusaLink on {ip or 'host'}:{port or 80}. Verify PrusaLink is enabled on the printer LCD and both devices share the same Wi-Fi."
    if drv_type == "octoprint":
        if "401" in low or "403" in low or "key" in low or "auth" in low:
            return "OctoPrint rejected the API Key — copy the Global or Application Key from OctoPrint Settings → API."
        if "409" in low or "serial" in low:
            return "OctoPrint server is online, but the USB serial connection to the printer is closed — click 'Connect' inside OctoPrint."
        return f"Could not reach OctoPrint on {ip or 'host'}:{port or 80}. Try port 5000 (direct OctoPrint) or port 80 (OctoPi HAProxy) and verify the IP."
    return "Verify the printer IP, port, and API key, and ensure both devices are on the same local network."

async def _set_printer_mounted_spool(printer_id: int | None, spool_id: int | None) -> dict[str, Any]:
    conn = await get_db()
    try:
        if printer_id is None:
            cur_p = await conn.execute("SELECT id FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
            prow = await cur_p.fetchone()
            if not prow:
                raise HTTPException(status_code=404, detail="No active printer configured.")
            printer_id = int(prow["id"])
        else:
            cur_p = await conn.execute("SELECT id FROM printers WHERE id = ?", (printer_id,))
            if not await cur_p.fetchone():
                raise HTTPException(status_code=404, detail="Printer not found.")

        if spool_id is not None and int(spool_id) > 0:
            cur_s = await conn.execute("SELECT id FROM spools WHERE id = ? AND archived = 0", (int(spool_id),))
            if not await cur_s.fetchone():
                raise HTTPException(status_code=404, detail="Spool not found.")
            clean_sid: int | None = int(spool_id)
        else:
            clean_sid = None

        await conn.execute(
            "UPDATE printers SET mounted_spool_id = ?, updated_at = datetime('now') WHERE id = ?",
            (clean_sid, printer_id),
        )
        if clean_sid is not None:
            await _release_spool_from_other_slots(conn, clean_sid, printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
            await conn.execute(
                """
                INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
                VALUES (?, ?, ?, ?, 1, datetime('now'))
                ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE
                SET spool_id = excluded.spool_id, manual_lock = 1, updated_at = datetime('now')
                """,
                (printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, clean_sid),
            )
        else:
            await conn.execute(
                "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                (printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID),
            )
        await conn.commit()
    finally:
        await conn.close()

    await hub.reload_active_printer_meta()
    sess = getattr(hub, "_active_session", None)
    cur_gstate = str(hub.state.get("gcode_state") or "").upper()
    if (
        clean_sid is not None
        and sess is not None
        and not getattr(sess, "finalized", True)
        and cur_gstate in ("RUNNING", "PAUSE")
        and int(getattr(sess, "printer_id", 0) or 0) == int(printer_id)
    ):
        cur_layer = int(hub.state.get("current_layer") or 0)
        sess.assign_log.append((cur_layer, (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID), int(clean_sid)))
        await save_feed(sess)
    await hub.broadcast("refresh")
    return {"ok": True, "printer_id": printer_id, "mounted_spool_id": clean_sid}

def _port_from_ip(ip: str | None) -> int:
    """Return an explicit port embedded in 'host:port' / 'http://host:port' (0 when absent)."""
    from .drivers.base import normalize_host_and_base_url

    raw = str(ip or "").strip()
    if not raw:
        return 0
    try:
        return int(normalize_host_and_base_url(raw, 0, 0)[1] or 0)
    except Exception:
        return 0

async def _release_spool_from_other_slots(conn: Any, spool_id: int, printer_id: int, ams_id: int, slot_id: int) -> None:
    """A physical spool can only sit in ONE slot/holder across the fleet: drop stale assignments elsewhere.

    Without this, moving a roll from AMS slot 1 to slot 3 left slot 1 still pointing at it, so prints from a
    new unassigned roll in slot 1 silently deducted grams from the wrong spool.
    """
    sid, pid, aid, slid = int(spool_id), int(printer_id), int(ams_id), int(slot_id)
    await conn.execute(
        "DELETE FROM slot_assignments WHERE spool_id = ? AND NOT (printer_id = ? AND ams_id = ? AND slot_id = ?)",
        (sid, pid, aid, slid),
    )
    keep_mounted_on = pid if (aid, slid) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID) else -1
    await conn.execute(
        "UPDATE printers SET mounted_spool_id = NULL, updated_at = datetime('now') WHERE mounted_spool_id = ? AND id != ?",
        (sid, keep_mounted_on),
    )

async def _require_existing_spool_id(conn: Any, spool_id: int) -> int:
    """Return spool_id if it exists and is not archived, otherwise raise a clean 404 (instead of a raw FOREIGN KEY 500)."""
    cur = await conn.execute("SELECT id FROM spools WHERE id = ? AND archived = 0", (int(spool_id),))
    if not await cur.fetchone():
        raise HTTPException(status_code=404, detail=f"Spool #{int(spool_id)} not found or archived.")
    return int(spool_id)

async def _sync_external_slot_assignment(conn: Any, printer_id: int, spool_id: int | None) -> None:
    """Keep External Slot (255, 0) in sync with printers.mounted_spool_id."""
    if spool_id is not None:
        await _release_spool_from_other_slots(conn, spool_id, printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
        await conn.execute(
            """
            INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
            VALUES (?, ?, ?, ?, 1, datetime('now'))
            ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE
            SET spool_id = excluded.spool_id, manual_lock = 1, updated_at = datetime('now')
            """,
            (printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, spool_id),
        )
    else:
        await conn.execute(
            "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
            (printer_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID),
        )

async def _apply_active_printer_update(conn, pr, payload, fset, eff_drv, clean_model, clean_ams_type, clean_ams_count, clean_ht_count, clear_mounted, mounted_val) -> None:
    if pr:
        pr_id = int(pr["id"])
        await conn.execute(
            """
            UPDATE printers
            SET name = COALESCE(NULLIF(?, ''), name),
                brand = COALESCE(NULLIF(?, ''), brand),
                driver_type = COALESCE(NULLIF(?, ''), driver_type),
                ip_address = CASE WHEN ? THEN '' ELSE COALESCE(NULLIF(?, ''), ip_address) END,
                port = COALESCE(?, port),
                api_key = COALESCE(NULLIF(?, ''), api_key),
                camera_url = COALESCE(?, camera_url),
                access_code = CASE WHEN ? THEN '' ELSE COALESCE(NULLIF(?, ''), access_code) END,
                serial_number = COALESCE(NULLIF(?, ''), serial_number),
                model = COALESCE(?, model),
                bed_x = COALESCE(?, bed_x),
                bed_y = COALESCE(?, bed_y),
                bed_z = COALESCE(?, bed_z),
                avg_watts = COALESCE(?, avg_watts),
                mounted_spool_id = CASE WHEN ? = 1 THEN NULL ELSE COALESCE(?, mounted_spool_id) END,
                ams_type = COALESCE(?, ams_type),
                ams_count = COALESCE(?, ams_count),
                ht_count = COALESCE(?, ht_count),
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.name.strip() if payload.name is not None else None,
                payload.brand.strip() if payload.brand is not None else None,
                eff_drv if payload.driver_type is not None else None,
                payload.clear_lan,
                payload.ip_address.strip() if payload.ip_address is not None else None,
                int(payload.port) if payload.port is not None else None,
                payload.api_key.strip() if payload.api_key is not None else None,
                payload.camera_url.strip() if payload.camera_url is not None else None,
                payload.clear_lan,
                payload.access_code.strip() if payload.access_code is not None else None,
                payload.serial_number.strip() if payload.serial_number is not None else None,
                clean_model,
                int(payload.bed_x) if payload.bed_x is not None else None,
                int(payload.bed_y) if payload.bed_y is not None else None,
                int(payload.bed_z) if payload.bed_z is not None else None,
                int(payload.avg_watts) if payload.avg_watts is not None else None,
                clear_mounted,
                mounted_val,
                clean_ams_type,
                clean_ams_count,
                clean_ht_count,
                pr_id,
            ),
        )
        if payload.lan_only is not None:
            await conn.execute("UPDATE printers SET lan_only = ? WHERE id = ?", (payload.lan_only, pr_id))
        if "mounted_spool_id" in fset:
            await _sync_external_slot_assignment(conn, pr_id, mounted_val)
        if clean_model:
            await _seed_default_maintenance_if_empty(conn, pr_id, clean_model, _compute_printer_total_hours(pr))
    elif payload.serial_number or (eff_drv != "bambu" and payload.ip_address):
        ins_ip = (payload.ip_address or "").strip()
        ins_port = int(payload.port) if payload.port is not None else (8883 if eff_drv == "bambu" else (7125 if eff_drv == "moonraker" else 80))
        ins_serial = (payload.serial_number or "").strip()
        if not ins_serial:
            host_slug = (ins_ip or "local").replace("http://", "").replace("https://", "").replace(".", "_").replace(":", "_").strip("/")
            ins_serial = f"{eff_drv}_{host_slug}_{ins_port}"
        if eff_drv == "bambu":
            ins_model = clean_model or "A1 Mini"
            ins_spec = get_printer_spec(ins_model)
            ins_brand = (payload.brand or "Bambu Lab").strip() or "Bambu Lab"
            ins_ams = clean_ams_type or ins_spec.get("default_ams_type", "ams_lite")
            ins_ams_cnt = clean_ams_count if clean_ams_count is not None else 1
            ins_ht_cnt = clean_ht_count if clean_ht_count is not None else 0
            ins_bx = int(payload.bed_x or ins_spec.get("bed_x", 180))
            ins_by = int(payload.bed_y or ins_spec.get("bed_y", 180))
            ins_bz = int(payload.bed_z or ins_spec.get("bed_z", 180))
            ins_watts = int(payload.avg_watts or ins_spec.get("avg_watts", 95))
            def_name = f"Bambu Lab {ins_model}"
        else:
            ins_model = clean_model or eff_drv.title()
            ins_brand = (payload.brand or eff_drv.title()).strip()
            ins_ams = "none"
            ins_ams_cnt = 0
            ins_ht_cnt = 0
            ins_bx = int(payload.bed_x or 220)
            ins_by = int(payload.bed_y or 220)
            ins_bz = int(payload.bed_z or 250)
            ins_watts = int(payload.avg_watts or 140)
            def_name = ins_model
        cur_ins = await conn.execute(
            """
            INSERT INTO printers (
                name, brand, driver_type, serial_number, ip_address, port, api_key, camera_url, access_code,
                model, bed_x, bed_y, bed_z, avg_watts, mounted_spool_id,
                ams_type, ams_count, ht_count, is_active
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                (payload.name or "").strip() or def_name,
                ins_brand,
                eff_drv,
                ins_serial,
                ins_ip,
                ins_port,
                (payload.api_key or "").strip(),
                (payload.camera_url or "").strip(),
                (payload.access_code or "").strip(),
                ins_model,
                ins_bx,
                ins_by,
                ins_bz,
                ins_watts,
                mounted_val,
                ins_ams,
                ins_ams_cnt,
                ins_ht_cnt,
            ),
        )
        new_pr_id = int(cur_ins.lastrowid)
        if payload.lan_only is not None:
            await conn.execute("UPDATE printers SET lan_only = ? WHERE id = ?", (payload.lan_only, new_pr_id))
        if mounted_val is not None:
            await _sync_external_slot_assignment(conn, new_pr_id, mounted_val)
        await _seed_default_maintenance_if_empty(conn, new_pr_id, ins_model, 0.0)

def _apply_windows_autostart_pref(enabled: bool) -> None:
    """Safely enable or disable Windows auto-start (HKCU Run + Startup folder shortcut) when running installed."""
    import sys

    if sys.platform != "win32" or _is_isolated_temp_runtime():
        return
    try:
        import winreg

        run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as k:
            if enabled and getattr(sys, "frozen", False):
                winreg.SetValueEx(k, "SpoolPilot", 0, winreg.REG_SZ, f'"{sys.executable}" --minimized')
            elif not enabled:
                try:
                    winreg.DeleteValue(k, "SpoolPilot")
                except FileNotFoundError:
                    pass
    except Exception as exc:
        logger.debug("Windows autostart registry update skipped: %s", exc)
    if not enabled:
        try:
            appdata = os.environ.get("APPDATA") or ""
            if appdata:
                lnk = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "SpoolPilot.lnk"
                if lnk.is_file():
                    lnk.unlink(missing_ok=True)
        except Exception as exc:
            logger.debug("Windows Startup .lnk removal skipped: %s", exc)

class GeminiKeyTestPayload(BaseModel):
    api_key: str | None = None

class SmartPlugPowerPayload(BaseModel):
    on: bool

class SmartPlugAutoOffPayload(BaseModel):
    armed: bool

class QuoteCalcRequest(BaseModel):
    title: str = "Wydruk 3D"
    grams: float | None = None
    filament_grams: float | None = None
    print_seconds: int | None = None
    duration_seconds: int | None = None
    filament_cost_per_kg: float | None = None
    energy_rate_kwh: float | None = None
    avg_watts: float | None = None
    depreciation_pln_h: float | None = None
    labor_rate_pln_h: float | None = None
    waste_pct: float = 8.0
    prep_minutes: float = 10.0
    failure_risk_pct: float = 10.0
    friend_markup_pct: float = 15.0
    client_markup_pct: float = 120.0
    quantity: int = 1
    vat_pct: float = 0.0

    @field_validator("grams", "filament_grams")
    @classmethod
    def _val_q_grams(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 500000.0, "grams")

    @field_validator("filament_cost_per_kg")
    @classmethod
    def _val_q_cost(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100000.0, "filament_cost_per_kg")

    @field_validator("energy_rate_kwh", "depreciation_pln_h", "labor_rate_pln_h")
    @classmethod
    def _val_q_rates(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 10000.0, "rate")

    @field_validator("avg_watts")
    @classmethod
    def _val_q_watts(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 50000.0, "avg_watts")

    @field_validator("waste_pct", "failure_risk_pct", "friend_markup_pct", "client_markup_pct", "vat_pct")
    @classmethod
    def _val_q_pcts(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 5000.0, "percentage"))

    @field_validator("prep_minutes")
    @classmethod
    def _val_q_prep(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 10000.0, "prep_minutes"))

def _map_upstream_model_error(exc: Exception, label: str) -> HTTPException:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (400, 404):
            return HTTPException(status_code=404, detail=f"{label} unavailable: {code}")
        if code in (401, 403, 429):
            return HTTPException(status_code=code, detail=f"{label} upstream rejected ({code})")
        return HTTPException(status_code=502, detail=f"{label} unavailable: {code}")
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, httpx.HTTPError):
        return HTTPException(status_code=502, detail=f"{label} network error: {exc}")
    return HTTPException(status_code=502, detail=f"{label} lookup error: {exc}")

async def _load_serialized_spools(
    conn,
    *,
    include_archived: bool = False,
    return_shopping_list: bool = False,
) -> tuple[Any, ...]:
    await _auto_complete_expired_dryers(conn)
    settings = await get_all_settings(conn)
    default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
    cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
    pr = await cur_p.fetchone()
    _, assignments_by_spool = await _build_slots_view(conn, pr, default_cost_kg, settings)
    res_map: dict[int, float] = {}
    sql_spools = "SELECT * FROM spools ORDER BY id ASC" if include_archived else "SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC"
    cur_s = await conn.execute(sql_spools)
    all_spools = []
    for r in await cur_s.fetchall():
        sd = _serialize_spool(r, default_cost_kg, assignments_by_spool, settings)
        rg = res_map.get(sd["id"], 0.0)
        sd["reserved_queue_g"] = round(rg, 1)
        sd["free_after_queue_g"] = round(max(0.0, sd["remaining_g"] - rg), 1)
        all_spools.append(sd)
    active_spools = [s for s in all_spools if not s.get("archived")]
    shopping_list = await enrich_spools_with_burn_rate(conn, active_spools, settings)
    ams_spools = [s for s in active_spools if s.get("assigned_slots")] or active_spools[:4]
    if return_shopping_list:
        return all_spools, ams_spools, settings, shopping_list
    return all_spools, ams_spools, settings

class MakerWorldOpenPayload(BaseModel):
    instance_id: int | str
    open_studio: bool = True
    title: str = ""

class PrintablesOpenPayload(BaseModel):
    model_id: str
    file_id: str
    filename: str = "model.stl"
    open_studio: bool = True
    inject_spools: bool | None = None

class ImportAnyUrlPayload(BaseModel):
    url: str
    open_studio: bool = True
    inject_spools: bool | None = None

class OpenPlatePayload(BaseModel):
    model_ids: list[int] = []
    file_paths: list[str] = []
    inject_spools: bool = True
    plate_name: str = "SpoolPilot_Combined_Plate.3mf"

class QueueMovePayload(BaseModel):
    direction: str = "up"  # "up" | "down"

class QueueClearPayload(BaseModel):
    mode: str = "all"  # "all" | "done"

class WorkshopPresetPayload(BaseModel):
    preset: str

class ClientOrderPatchPayload(BaseModel):
    status: str

class UpdaterInstallRequest(BaseModel):
    download_url: str | None = None
    dry_run: bool = False
    channel: str | None = None

def _windows_autostart_command(minimized: bool = True) -> str:
    import sys

    flag = " --minimized" if minimized else ""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"{flag}'
    entry = Path(__file__).resolve().parent.parent / "desktop_app.py"
    return f'"{sys.executable}" "{entry}"{flag}'

def _read_windows_autostart() -> dict[str, Any]:
    import sys

    if sys.platform != "win32":
        return {"supported": False, "enabled": False, "minimized": True, "command": ""}
    try:
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as k:
            try:
                val, _ = winreg.QueryValueEx(k, "SpoolPilot")
                s = str(val or "").strip()
                return {"supported": True, "enabled": bool(s), "minimized": "--minimized" in s, "command": s}
            except FileNotFoundError:
                return {"supported": True, "enabled": False, "minimized": True, "command": ""}
    except Exception as exc:
        return {"supported": True, "enabled": False, "minimized": True, "command": "", "error": str(exc)}

class DesktopAutostartPayload(BaseModel):
    enabled: bool = True
    minimized: bool = True

class AmsAutoRefillBridgeRequest(BaseModel):
    source_ams_id: int = Field(0, ge=0, le=3)
    source_slot_id: int = Field(0, ge=0, le=3)
    backup_ams_id: int = Field(0, ge=0, le=3)
    backup_slot_id: int = Field(1, ge=0, le=3)
    disable_rfid_read: bool = False

class PauseSpoolSwapRequest(BaseModel):
    old_spool_id: int | None = None
    new_spool_id: int
    ams_id: int = Field(0, ge=0, le=255)
    slot_id: int = Field(0, ge=0, le=3)
    finish_old_spool: bool = True
    progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)

    @field_validator("ams_id")
    @classmethod
    def _v_swap_ams_id(cls, v: int) -> int:
        if v not in (0, 1, 2, 3, 254, 255) and not (128 <= v <= 135):
            raise ValueError("ams_id must be 0..3 (AMS), 128..135 (AMS HT), or 254/255 (External)")
        return v

async def _get_active_printer_row(conn):
    cur = await conn.execute("SELECT * FROM printers ORDER BY COALESCE(is_active, 0) DESC, id ASC LIMIT 1")
    return await cur.fetchone()

def _find_live_ams_tray(ams_id: int, slot_id: int) -> dict[str, Any] | None:
    trays_map = hub.state.get("ams_trays") or {}
    key = f"{int(ams_id)}:{int(slot_id)}"
    if isinstance(trays_map, dict) and key in trays_map and isinstance(trays_map[key], dict):
        return trays_map[key]
    for unit in (hub.state.get("ams_units") or []):
        try:
            uid = int(unit.get("id", unit.get("ams_id", 0)))
        except (ValueError, TypeError):
            continue
        if uid != int(ams_id):
            continue
        for tr in (unit.get("trays") or []):
            try:
                tid = int(tr.get("id", tr.get("slot_id", -1)))
            except (ValueError, TypeError):
                continue
            if tid == int(slot_id):
                return tr
    return None

def _tray_is_rfid_locked(tray: dict[str, Any] | None) -> bool:
    if not isinstance(tray, dict):
        return False
    if tray.get("is_rfid"):
        return True
    uid = str(tray.get("tag_uid") or tray.get("tray_uuid") or "").strip().strip("0")
    return bool(uid)

async def _load_ams_slot_overrides(conn) -> dict[str, dict[str, Any]]:
    raw = await get_setting(conn, "ams_slot_overrides", "")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): dict(v) for k, v in parsed.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}

async def _save_ams_slot_overrides(conn, overrides: dict[str, dict[str, Any]]) -> None:
    clean = {str(k): dict(v) for k, v in (overrides or {}).items() if isinstance(v, dict)}
    await set_setting(conn, "ams_slot_overrides", json.dumps(clean, ensure_ascii=False))
    hub.set_slot_overrides(clean)

def _resolve_manual_pdf(lang: str = "en") -> tuple[Path, str]:
    import sys as _sys
    is_pl = str(lang or "").strip().lower().startswith("pl")
    fname = "SpoolPilot_Instrukcja_PC_Windows.pdf" if is_pl else "SpoolPilot_Manual_PC_Windows_EN.pdf"
    candidates: list[Path] = [Path(__file__).resolve().parent.parent / "docs" / fname]
    meipass = getattr(_sys, "_MEIPASS", None)
    if meipass:
        candidates.insert(0, Path(meipass) / "docs" / fname)
    for cand in candidates:
        if cand.is_file():
            return cand, fname
    # Fallback to the other language if only one PDF is bundled
    alt = "SpoolPilot_Manual_PC_Windows_EN.pdf" if is_pl else "SpoolPilot_Instrukcja_PC_Windows.pdf"
    for base in ([Path(meipass)] if meipass else []) + [Path(__file__).resolve().parent.parent]:
        p = base / "docs" / alt
        if p.is_file():
            return p, alt
    raise HTTPException(status_code=404, detail="Manual PDF not found.")



__all__ = [
    "dryer_elapsed_hours",
    "_plate_busy",
    "annotations",
    "sys",
    "APP_VERSION",
    "_CORS_ORIGIN_REGEX",
    "_get_app_version",
    "asyncio",
    "csv",
    "hashlib",
    "html",
    "io",
    "json",
    "hmac",
    "logging",
    "math",
    "os",
    "re",
    "sqlite3",
    "time",
    "uuid",
    "asynccontextmanager",
    "datetime",
    "timedelta",
    "timezone",
    "Path",
    "Any",
    "httpx",
    "FastAPI",
    "File",
    "Form",
    "HTTPException",
    "Query",
    "Request",
    "Response",
    "UploadFile",
    "WebSocket",
    "WebSocketDisconnect",
    "RequestValidationError",
    "CORSMiddleware",
    "FileResponse",
    "HTMLResponse",
    "JSONResponse",
    "StreamingResponse",
    "StaticFiles",
    "BaseModel",
    "Field",
    "ValidationError",
    "field_validator",
    "_is_temp_data_dir",
    "check_for_updates",
    "get_installed_build_info",
    "get_updater_status",
    "install_windows_update",
    "normalize_channel",
    "_is_isolated_temp_runtime",
    "detect_cloud_and_local_targets",
    "get_allowed_reveal_roots",
    "get_default_exports_dir",
    "is_path_within_allowed_roots",
    "list_existing_backups",
    "restore_backup_from_bytes_or_path",
    "reveal_path_in_windows_explorer",
    "run_backup_now",
    "EXTERNAL_AMS_ID",
    "EXTERNAL_SLOT_ID",
    "clear_cloud_session_expired",
    "color_distance",
    "fetch_cloud_breakdown_for_print",
    "get_bound_devices",
    "get_cloud_slicer_settings",
    "get_last_filament_manager_sync_info",
    "get_last_sync_info",
    "hex6",
    "login_request",
    "mark_cloud_session_expired",
    "normalize_rgba",
    "parse_iso",
    "sync_cloud_filament_manager",
    "sync_cloud_tasks",
    "validate_and_get_uid",
    "verify_email_code",
    "verify_totp_code",
    "AMS_TYPES",
    "EXTERNAL_AMS_ID_2",
    "PRINTER_MODELS",
    "SUPPORTED_LANGUAGES",
    "build_slot_definitions",
    "detect_model_from_cloud_device",
    "format_slot_label",
    "get_default_maintenance_items",
    "get_printer_spec",
    "enrich_spools_with_burn_rate",
    "apply_filament_loss_factor",
    "build_filament_accounting_breakdown",
    "classify_runout_risk",
    "compute_density_ratio",
    "compute_density_ratio_with_meta",
    "compute_drift_margin_g",
    "compute_segmented_used_g",
    "compute_self_calibrated_waste_pct",
    "default_density_for_material",
    "normalize_material_cal_key",
    "resolve_effective_waste_pct",
    "update_material_waste_factors",
    "BASE_DIR",
    "DB_PATH",
    "LIBRARY_DIR",
    "PHOTOS_DIR",
    "TEMP_DIR",
    "THUMBNAILS_DIR",
    "ensure_dirs",
    "format_spool_display_name",
    "format_spool_filament_label",
    "get_all_settings",
    "get_data_dir",
    "get_db",
    "get_db_path",
    "get_setting",
    "init_db",
    "set_setting",
    "create_printer_driver",
    "get_driver_badge",
    "normalize_driver_type",
    "DEFAULT_BAMBUDDY_DATA_DIR",
    "import_from_bambuddy",
    "_parse_drying_dt",
    "check_daily_drying_reminders",
    "check_daily_maintenance_reminders",
    "emit_notification",
    "evaluate_spool_drying",
    "get_average_energy_rate",
    "get_effective_energy_rate",
    "get_material_drying_preset",
    "PrinterHub",
    "plan_slots_to_trays",
    "PRINTER_PRESETS",
    "get_printer_preset_by_id",
    "get_printer_preset_by_model",
    "FX_RATES_FROM_PLN",
    "convert_pln",
    "get_local_lan_ip",
    "get_tailscale_ip",
    "make_qr_data_uri",
    "make_qr_png_bytes",
    "render_mobile_pair_landing_page",
    "logger",
    "FRONTEND_DIR",
    "hub",
    "_cloud_and_reminders_loop",
    "_read_upload_capped",
    "_BACKGROUND_TASKS",
    "_track_bg_task",
    "lifespan",
    "_core_weight_or_default",
    "_sanitize_json_obj",
    "_resolve_media_file",
    "_check_finite_float",
    "_check_int_bounds",
    "SpoolCreate",
    "SpoolUpdate",
    "SpoolCalibrateTareRequest",
    "SpoolWeighRequest",
    "SpoolDryRequest",
    "SpoolDryerStartRequest",
    "SpoolDryerStopRequest",
    "SpoolSnoozeDryingRequest",
    "SlotAssignRequest",
    "SlotUnassignRequest",
    "BedCooldownWatchRequest",
    "PrinterLightRequest",
    "PrinterSpeedRequest",
    "PrinterActionRequest",
    "PrintPatchRequest",
    "PrintNoteRequest",
    "MaintenancePerformRequest",
    "MaintenanceCreateRequest",
    "PrinterHoursOffsetRequest",
    "PrinterConfigUpdate",
    "PrinterCreatePayload",
    "PrinterTestConnectionPayload",
    "MountSpoolPayload",
    "CloudLoginPayload",
    "CloudVerifyPayload",
    "CloudTokenPayload",
    "_bool_set",
    "_parse_json_dict_setting",
    "_float_set",
    "_int_set",
    "_compute_printer_total_hours",
    "_serialize_printer_row",
    "_load_all_printers_serialized",
    "_seed_default_maintenance_if_empty",
    "_hardware_catalog_dict",
    "_serialize_maintenance_item",
    "_serialize_spool",
    "_auto_complete_expired_dryers",
    "_compute_waste_summary",
    "_load_spools_lookup",
    "_enrich_breakdown_entry",
    "_serialize_print",
    "_json_or",
    "_build_slots_view",
    "_other_mounts",
    "_mark_other_mounts",
    "_compute_active_print_filament",
    "_gcode_total_min",
    "_start_filament",
    "_start_filament_with_tray",
    "_next_color_change",
    "_get_active_printer_creds",
    "_get_active_printer_camera_info",
    "build_bambu_connect_url",
    "MqttCloudSafeRequest",
    "BambuConnectOpenRequest",
    "CoolBedNowRequest",
    "ClearPlateRequest",
    "MaintenanceUpdateRequest",
    "CatalogColorCreateIn",
    "BackupRunPayload",
    "CsvExportDiskPayload",
    "RevealPathPayload",
    "_build_archived_calibration_preview",
    "_build_accounting_repair_preview",
    "_apply_accounting_repair",
    "_is_spool_actively_printing",
    "SpoolUndoFinishRequest",
    "_finish_spool_impl",
    "_resolve_dryer_spool_row",
    "_load_all_drying_logs",
    "DryingLogsClearRequest",
    "_load_spool_usage_logs",
    "MountSpoolRequest",
    "AmsSyncNowRequest",
    "ManualPrintCreateRequest",
    "_insert_manual_print_record",
    "QuickDeductPrintRequest",
    "ShoppingItemIn",
    "ShoppingItemPatch",
    "_resolve_shop_split",
    "_row_refill_qty",
    "_shop_store_url",
    "_serialize_shop_item",
    "_shop_key",
    "ShoppingToStockRequest",
    "_brand_default_tare",
    "_clean_rfid_norm",
    "SpoolMergeRequest",
    "UsageCorrectionEntry",
    "UsageCorrectionRequest",
    "_remove_print_owned_files",
    "StudioOpenRequest",
    "SlicerExportRequest",
    "MobilePendingOp",
    "MobileSyncOpsPayload",
    "_parse_mobile_op_ts",
    "_mobile_sync_ops_locks",
    "_get_mobile_sync_ops_lock",
    "_sanitize_mobile_spool_dict",
    "_apply_mobile_pending_ops_locked",
    "_serialize_saved_bookmark",
    "_request_has_pair_auth",
    "_redact_bundle_account_secrets",
    "_build_mobile_standalone_bundle",
    "_ensure_mobile_pair_token",
    "_resolve_server_port",
    "_build_mobile_pair_urls",
    "_LOCAL_CLIENT_HOSTS",
    "_is_local_request",
    "_PAIR_LOCAL_ONLY_DETAIL",
    "_pairing_allowed",
    "_auto_import_bound_cloud_printers",
    "_save_cloud_token",
    "_build_actionable_conn_hint",
    "_set_printer_mounted_spool",
    "_port_from_ip",
    "_release_spool_from_other_slots",
    "_require_existing_spool_id",
    "_sync_external_slot_assignment",
    "_apply_active_printer_update",
    "_apply_windows_autostart_pref",
    "GeminiKeyTestPayload",
    "SmartPlugPowerPayload",
    "SmartPlugAutoOffPayload",
    "QuoteCalcRequest",
    "_map_upstream_model_error",
    "_load_serialized_spools",
    "MakerWorldOpenPayload",
    "PrintablesOpenPayload",
    "ImportAnyUrlPayload",
    "OpenPlatePayload",
    "QueueMovePayload",
    "QueueClearPayload",
    "WorkshopPresetPayload",
    "ClientOrderPatchPayload",
    "UpdaterInstallRequest",
    "_windows_autostart_command",
    "_read_windows_autostart",
    "DesktopAutostartPayload",
    "AmsAutoRefillBridgeRequest",
    "PauseSpoolSwapRequest",
    "_get_active_printer_row",
    "_find_live_ams_tray",
    "_tray_is_rfid_locked",
    "_load_ams_slot_overrides",
    "_save_ams_slot_overrides",
    "_resolve_manual_pdf",
]
