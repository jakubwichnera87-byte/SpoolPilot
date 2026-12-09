"""FastAPI backend & WebSocket server for SpoolPilot v8.1.0 — Universal 3D Printer & Filament Command Center."""

from __future__ import annotations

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
from pydantic import BaseModel, Field, ValidationError, field_validator

from .ai_guard import ai_camera_guard
from .label_scanner import scan_spool_label_with_gemini
from .lan_discovery import discover_lan_printers
from .preflight_and_spoolman import (
    fetch_spoolman_live_spools,
    parse_spoolman_csv_bytes,
    parse_spoolman_csv_bytes_with_errors,
    parse_spoolman_json_bytes,
    parse_spoolman_json_bytes_with_errors,
    run_preflight_check_3mf,
    run_preflight_check_3mf_bytes,
)
from .updater import (
    _is_temp_data_dir,
    check_for_updates,
    download_streamdeck_update,
    get_installed_build_info,
    get_updater_status,
    install_windows_update,
    normalize_channel,
)
from .backup_sync import (
    _is_isolated_temp_runtime,
    detect_cloud_and_local_targets,
    export_csv_to_disk,
    generate_csv_bytes,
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
    color_distance,
    fetch_cloud_breakdown_for_print,
    get_bound_devices,
    get_cloud_slicer_settings,
    get_last_filament_manager_sync_info,
    get_last_sync_info,
    hex6,
    login_request,
    normalize_rgba,
    parse_iso,
    refresh_printer_access_code_from_cloud,
    sync_cloud_filament_manager,
    sync_cloud_tasks,
    validate_and_get_uid,
    verify_email_code,
    verify_totp_code,
)
from .bambu_ftp import (
    ALLOWED_LIST_FOLDERS,
    SDCardUnreachableError,
    download_print_3mf,
    download_sdcard_file,
    list_sdcard_files,
    sanitize_sdcard_remote_path,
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
from .bambu_studio import (
    analyze_uploaded_3mf_bytes,
    detect_bambu_studio_user_targets,
    export_spools_to_bambu_studio_presets,
    find_bambu_studio_exe,
    get_bambu_studio_overview,
    launch_bambu_studio,
    launch_bambu_studio_smart_plate,
    match_bambu_studio_calibrations_to_spools,
)
from .burn_rate import enrich_spools_with_burn_rate
from .camera_stream import camera_broadcaster
from .gcode_analysis import (
    apply_filament_loss_factor,
    classify_runout_risk,
    compute_density_ratio,
    compute_drift_margin_g,
    compute_segmented_used_g,
    compute_self_calibrated_waste_pct,
    default_density_for_material,
    normalize_material_cal_key,
    resolve_effective_waste_pct,
    update_material_waste_factors,
)
from .categories_catalog import (
    get_blueprints_localized,
    get_categories_48_localized,
    get_departments_localized,
)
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
from .inspiration_hub import (
    CURATED_IDEA_CARDS,
    TRENDING_CATEGORIES,
    evaluate_print_challenges,
    get_trending_and_curated_feed,
)
from .mesh_engine import (
    SUPPORTED_3D_EXTS,
    evaluate_a1_mini_fit,
    extract_preview_triangles_json,
    ingest_3d_file_or_zip,
    zip_contains_3d_models,
)
from .model_hub import (
    SORT_MODES_28,
    download_and_open_makerworld_instance,
    download_and_open_printables_file,
    download_direct_3d_url,
    import_from_any_3d_url,
    inspect_github_3d_repo,
    inspect_makerworld_design,
    inspect_printables_model,
    inspect_thangs_model,
    search_all_3d_platforms,
    search_similar_models,
)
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
from .qr_nfc_pricing import (
    FX_RATES_FROM_PLN,
    calculate_print_quote,
    convert_pln,
    get_local_lan_ip,
    get_tailscale_ip,
    make_qr_data_uri,
    make_qr_png_bytes,
    render_mobile_pair_landing_page,
    render_printable_qr_labels_html,
    render_printable_quote_sheet_html,
    render_quick_spool_nfc_page,
)
from .recommendation_engine import (
    EXPANDED_BLUEPRINTS,
    TASTE_THEMES,
    build_offline_curated_recommendations,
    evaluate_rpg_gamification,
    get_personalized_recommendations,
)
from .slicer_bridge import (
    cleanup_duplicate_slicer_presets,
    detect_installed_slicers,
    export_spools_to_all_slicers,
    open_in_slicer,
    resolve_preferred_slicer,
)
from .smart_plug import smart_plug_manager

logger = logging.getLogger(__name__)

FRONTEND_DIR = BASE_DIR / "frontend"
hub = PrinterHub()
_studio_sync_locks: dict[int, asyncio.Lock] = {}


def _get_studio_sync_lock() -> asyncio.Lock:
    loop_id = id(asyncio.get_running_loop())
    lk = _studio_sync_locks.get(loop_id)
    if lk is None:
        lk = asyncio.Lock()
        _studio_sync_locks[loop_id] = lk
    return lk


async def _run_studio_filament_sync(force: bool = False) -> dict[str, Any]:
    """Synchronizes active SpoolPilot spools into:
    1) Bambu Studio / OrcaSlicer / PrusaSlicer / Creality Print local user filament presets, AND
    2) Official Bambu Cloud Filament Manager (`PUT/POST /v1/design-user-service/my/filament/v2`) for AMS Lite & Bambu Handy!
    """
    async with _get_studio_sync_lock():
        conn = await get_db()
        try:
            all_spools, _, settings = await _load_serialized_spools(conn)
            auto_on = _bool_set(settings, "studio_auto_sync_spools", True)
            cloud_on = _bool_set(settings, "cloud_sync_enabled", True)
            uid = settings.get("bambu_cloud_uid")
            inc_grams = False
            export_all = _bool_set(settings, "export_all_slicers", True)
            has_cloud_tok = bool((settings.get("bambu_cloud_token") or "").strip()) and (cloud_on or force)
            # Slicer preset export (local files) and the Bambu Cloud Filament Manager weights are independent:
            # turning the presets off must not stop the weights shown in Handy / Studio.
            presets_on = force or auto_on
            if not presets_on and not has_cloud_tok:
                return {"ok": False, "skipped": True}
            cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
            pr = await cur_p.fetchone()
            active_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
        finally:
            await conn.close()

        loop = asyncio.get_running_loop()
        res: dict[str, Any] = {"ok": False, "skipped": True, "reason": "presets_off", "exported_count": 0}
        if presets_on:
            try:
                res = await loop.run_in_executor(
                    None,
                    lambda: export_spools_to_bambu_studio_presets(
                        all_spools,
                        bambu_uid=uid,
                        printer_spec=active_spec,
                        include_grams_in_name=inc_grams,
                    ),
                )
            except Exception as exc:
                logger.warning("Local Bambu Studio preset export error: %s", exc)
                res = {"ok": False, "error": str(exc), "exported_count": 0}

            if export_all:
                try:
                    installed_ids = [
                        s["id"]
                        for s in detect_installed_slicers()
                        if s["id"] != "bambu_studio" and (s["installed"] or s["config_dir"])
                    ]
                    if installed_ids:
                        multi_res = await loop.run_in_executor(
                            None,
                            lambda: export_spools_to_all_slicers(
                                all_spools,
                                bambu_uid=uid,
                                include_remaining_in_name=inc_grams,
                                target_slicers=installed_ids,
                                printer_spec=active_spec,
                            ),
                        )
                        res["multi_slicer"] = multi_res
                except Exception as exc:
                    logger.debug("Multi-slicer preset export skipped: %s", exc)

        cloud_fm_res: dict[str, Any] = {"ok": False, "skipped": True, "reason": "no_token"}
        if has_cloud_tok:
            try:
                cloud_fm_res = await sync_cloud_filament_manager(force=force)
            except Exception as exc:
                logger.debug("Cloud Filament Manager sync error inside Studio sync: %s", exc)
                cloud_fm_res = {"ok": False, "error": str(exc)}
        res["cloud_filament_manager"] = cloud_fm_res

        if res.get("ok") or cloud_fm_res.get("ok"):
            conn2 = await get_db()
            try:
                synced_at = str(res.get("synced_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
                cnt_str = str(int(res.get("exported_count") or 0))
                await set_setting(conn2, "last_studio_sync_at", synced_at)
                await set_setting(conn2, "last_studio_filament_sync_at", synced_at)
                await set_setting(conn2, "last_studio_sync_count", cnt_str)
                await set_setting(conn2, "last_studio_filament_sync_count", cnt_str)
                await conn2.commit()
            finally:
                await conn2.close()
        return res


def _trigger_studio_filament_autosync() -> None:
    try:
        asyncio.get_running_loop()
        _track_bg_task(_run_studio_filament_sync(force=False), name="studio-filament-autosync")
    except RuntimeError:
        pass


hub.on_spools_updated_cb = lambda: _run_studio_filament_sync(force=False)


async def _cloud_and_reminders_loop(stop_ev: asyncio.Event) -> None:
    await asyncio.sleep(8.0)
    last_reminder_check = 0.0
    last_studio_sync_mono = 0.0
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
                studio_auto = (settings.get("studio_auto_sync_spools") or "true").lower() == "true"
                studio_interval_sec = max(60.0, _float_set(settings, "studio_sync_interval_min", 15.0) * 60.0)
                backup_auto = (settings.get("backup_auto_enabled") or "true").lower() == "true"
                backup_interval_h = max(1.0, _float_set(settings, "backup_interval_hours", 24.0))
                last_bkp_iso = settings.get("last_backup_at") or ""
            finally:
                await conn.close()

            if enabled and has_token:
                await sync_cloud_tasks(
                    broadcast_cb=lambda: hub.broadcast("refresh"),
                    on_spools_deducted_cb=lambda: _run_studio_filament_sync(force=False),
                )

            now_m = asyncio.get_running_loop().time()
            ran_full_studio_sync = False
            if (studio_auto or (enabled and has_token)) and (
                last_studio_sync_mono == 0.0 or (now_m - last_studio_sync_mono >= studio_interval_sec)
            ):
                last_studio_sync_mono = now_m
                last_cloud_fm_mono = now_m
                ran_full_studio_sync = True
                try:
                    st_res = await _run_studio_filament_sync(force=False)
                    if (st_res.get("cloud_filament_manager") or {}).get("imported", 0) > 0:
                        await hub.broadcast("refresh")
                except Exception as exc:
                    logger.debug("Periodic Studio filament sync error: %s", exc)

            # Fast 3-minute Bambu Handy / Cloud Filament Manager sync independent of heavy local slicer file export
            if (not ran_full_studio_sync) and enabled and has_token and (now_m - last_cloud_fm_mono >= 180.0):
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


_seen_win_downloads: set[tuple[str, int]] = set()
_win_downloads_primed: bool = False


def _record_seen_win_download(sig: tuple[str, int]) -> None:
    if len(_seen_win_downloads) >= 5000:
        _seen_win_downloads.clear()
    _seen_win_downloads.add(sig)


async def _upsert_ingested_to_library(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not items:
        return []
    saved: list[dict[str, Any]] = []
    conn = await get_db()
    try:
        for it in items:
            await conn.execute(
                """
                INSERT INTO model_library (
                    title, platform, source_url, file_path, filename, file_ext, size_bytes,
                    thumbnail_url, dim_x_mm, dim_y_mm, dim_z_mm, volume_cm3, triangles,
                    fits_a1_mini, estimated_grams, estimated_seconds, filament_type
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_path) DO UPDATE SET
                    title = excluded.title,
                    size_bytes = excluded.size_bytes,
                    thumbnail_url = COALESCE(NULLIF(excluded.thumbnail_url, ''), model_library.thumbnail_url),
                    dim_x_mm = excluded.dim_x_mm,
                    dim_y_mm = excluded.dim_y_mm,
                    dim_z_mm = excluded.dim_z_mm,
                    volume_cm3 = excluded.volume_cm3,
                    triangles = excluded.triangles,
                    fits_a1_mini = excluded.fits_a1_mini,
                    estimated_grams = excluded.estimated_grams,
                    estimated_seconds = excluded.estimated_seconds
                """,
                (
                    it["title"],
                    it.get("platform") or "local",
                    it.get("source_url") or "",
                    it["file_path"],
                    it["filename"],
                    it["file_ext"],
                    int(it.get("size_bytes") or 0),
                    it.get("thumbnail_url") or "",
                    float(it.get("dim_x_mm") or 0.0),
                    float(it.get("dim_y_mm") or 0.0),
                    float(it.get("dim_z_mm") or 0.0),
                    float(it.get("volume_cm3") or 0.0),
                    int(it.get("triangles") or 0),
                    it.get("fits_a1_mini") or "ok",
                    float(it.get("estimated_grams") or 0.0),
                    int(it.get("estimated_seconds") or 0),
                    it.get("filament_type") or "PLA",
                ),
            )
            cur = await conn.execute("SELECT * FROM model_library WHERE file_path = ?", (it["file_path"],))
            row = await cur.fetchone()
            if row:
                saved.append(dict(row))
        await conn.commit()
    finally:
        await conn.close()
    return saved


def _bambu_studio_is_running() -> bool:
    """True when bambu-studio.exe is running (Windows only; elsewhere False = previous behaviour)."""
    if os.name != "nt":
        return False
    try:
        import subprocess

        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq bambu-studio.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        return "bambu-studio.exe" in (out or "").lower()
    except Exception:
        return False


def _downloaded_by_browser(path: Path) -> bool:
    """Windows browsers tag downloads with a Zone.Identifier stream ("Mark of the Web"); files that Bambu Studio
    writes itself (MakerWorld "Open in Bambu Studio" saves into Downloads) don't have it."""
    if os.name != "nt":
        return True
    try:
        with open(f"{path}:Zone.Identifier", "rb"):
            return True
    except OSError:
        return False


async def _poll_windows_downloads_watcher() -> None:
    global _win_downloads_primed
    dl_dir = Path.home() / "Downloads"
    if _is_isolated_temp_runtime() and not _is_temp_data_dir(dl_dir):
        return
    if not dl_dir.is_dir():
        return

    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        watch_on = (settings.get("watch_windows_downloads") or "true").lower() == "true"
        auto_open = (settings.get("auto_open_caught_in_studio") or "false").lower() == "true"
        inject = (settings.get("studio_inject_ams_spools") or "true").lower() == "true"
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        p_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
        _, ab_sp = await _build_slots_view(conn, pr, default_cost_kg, settings)
        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        active_spools = [_serialize_spool(r, default_cost_kg, ab_sp, settings) for r in await cur_s.fetchall() if ab_sp.get(int(r["id"]))]
    finally:
        await conn.close()

    if not watch_on:
        return

    loop = asyncio.get_running_loop()
    candidates: list[tuple[Path, tuple[str, int]]] = []
    for f in dl_dir.iterdir():
        try:
            if not f.is_file():
                continue
            ext = f.suffix.lower()
            if ext.endswith((".crdownload", ".part", ".tmp")):
                continue
            if ext not in SUPPORTED_3D_EXTS and ext != ".zip":
                continue
            st = f.stat()
            sig = (str(f), int(st.st_size))
            if not _win_downloads_primed:
                _record_seen_win_download(sig)
                continue
            if sig in _seen_win_downloads:
                continue
            # Ensure file finished writing (older than 1.5s)
            if (datetime.now().timestamp() - st.st_mtime) < 1.5:
                continue
            if ext == ".zip" and not await loop.run_in_executor(None, zip_contains_3d_models, f):
                _record_seen_win_download(sig)
                continue
            candidates.append((f, sig))
        except Exception:
            continue

    _win_downloads_primed = True

    is_pl_dl = str(settings.get("language") or "en").strip().lower() == "pl"
    for cand, sig in candidates[:4]:
        _record_seen_win_download(sig)
        ingested = await loop.run_in_executor(
            None,
            lambda p=cand: ingest_3d_file_or_zip(p, platform="downloads", source_url="", preferred_title=p.stem.replace("_", " ")),
        )
        if not ingested:
            continue
        saved = await _upsert_ingested_to_library(ingested)
        first = saved[0]
        await emit_notification(
            category="model_caught",
            severity="info",
            title=(
                f"📥 Przechwycono model 3D: {first['title']}"
                if is_pl_dl
                else f"📥 3D Model Captured: {first['title']}"
            ),
            body=(
                f"Dodano {len(saved)} plik(i) z folderu Pobrane ({first['dim_x_mm']}×{first['dim_y_mm']}×{first['dim_z_mm']} mm, ~{first['estimated_grams']} g)."
                if is_pl_dl
                else f"Added {len(saved)} file(s) from Downloads ({first['dim_x_mm']}×{first['dim_y_mm']}×{first['dim_z_mm']} mm, ~{first['estimated_grams']} g)."
            ),
            broadcast_ws_cb=hub.broadcast_raw,
        )
        await hub.broadcast_raw({"type": "library_caught", "items": saved})
        if auto_open and await loop.run_in_executor(None, _bambu_studio_is_running):
            # MakerWorld "Open in Bambu Studio" makes Studio save the .3mf into Downloads and open it itself.
            # Opening the same file again launched a second import and Studio reported an error.
            if not await loop.run_in_executor(None, _downloaded_by_browser, cand):
                logger.info("Downloads watcher: %s was saved by Bambu Studio itself, not opening it again", cand.name)
                continue
        if auto_open:
            launch_bambu_studio_smart_plate([x["file_path"] for x in saved[:6]], active_spools, inject_spools=inject, printer_spec=p_spec)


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


async def _ai_guard_and_plug_loop(stop_ev: asyncio.Event) -> None:
    await asyncio.sleep(6.0)
    last_ai_mono = 0.0
    was_running = False
    while not stop_ev.is_set():
        try:
            await _poll_windows_downloads_watcher()
            await smart_plug_manager.poll_status()
            await smart_plug_manager.check_night_auto_off(hub)

            gstate = (hub.state.get("gcode_state") or "").upper()
            if gstate == "RUNNING" and not was_running:
                ai_camera_guard.reset_session()
            was_running = gstate == "RUNNING"

            conn = await get_db()
            try:
                completed_dryers = await _auto_complete_expired_dryers(conn)
                ai_enabled = (await get_setting(conn, "ai_guard_enabled", "true") or "true").lower() == "true"
                ai_interval = max(45.0, float(await get_setting(conn, "ai_guard_interval_sec", "150") or 150.0))
            finally:
                await conn.close()
            if completed_dryers > 0:
                await hub.broadcast("refresh")

            is_hub_online = bool(
                hub.state.get("printer_online")
                or hub.state.get("connected")
                or hub.state.get("lan_connected")
                or hub.state.get("cloud_mqtt_connected")
            )
            now_m = asyncio.get_running_loop().time()
            if (
                ai_enabled
                and is_hub_online
                and gstate == "RUNNING"
                and int(hub.state.get("current_layer") or 0) >= 2
                and (now_m - last_ai_mono >= ai_interval)
            ):
                last_ai_mono = now_m
                await ai_camera_guard.inspect_now(hub, manual_trigger=False)
        except Exception as exc:
            logger.debug("AI/Plug background loop error: %s", exc)

        try:
            await asyncio.wait_for(stop_ev.wait(), timeout=12.0)
        except asyncio.TimeoutError:
            pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_dirs()
    await init_db()

    conn = await get_db()
    try:
        cur = await conn.execute("SELECT COUNT(*) AS cnt FROM color_catalog")
        cc_cnt = int((await cur.fetchone())["cnt"] or 0)
        init_ai_en = (await get_setting(conn, "ai_guard_enabled", "true") or "true").strip().lower() == "true"
        init_lang = (await get_setting(conn, "language", "en") or "en").strip().lower()
        init_uid = (await get_setting(conn, "bambu_cloud_uid", "") or "").strip() or None
    finally:
        await conn.close()
    ai_camera_guard.set_enabled(init_ai_en, init_lang)

    if cc_cnt == 0 and (DEFAULT_BAMBUDDY_DATA_DIR / "bambuddy.db").is_file():
        logger.info("Importing / enriching catalogs, maintenance, and metadata from Bambuddy...")
        await import_from_bambuddy()

    if not os.environ.get("PYTEST_CURRENT_TEST") and not _is_isolated_temp_runtime():
        async def _startup_cleanup_duplicates() -> None:
            try:
                loop = asyncio.get_running_loop()
                res = await loop.run_in_executor(None, lambda: cleanup_duplicate_slicer_presets(bambu_uid=init_uid))
                removed = int(res.get("removed_files") or 0)
                if removed > 0:
                    logger.info("Cleaned up %d legacy duplicate slicer preset files on startup.", removed)
            except Exception as exc:
                logger.debug("Startup duplicate slicer preset cleanup skipped: %s", exc)
        _track_bg_task(_startup_cleanup_duplicates(), name="startup-slicer-dedup")

    stop_ev = asyncio.Event()
    await hub.start()
    sync_task = asyncio.create_task(_cloud_and_reminders_loop(stop_ev), name="cloud-sync-loop")
    guard_task = asyncio.create_task(_ai_guard_and_plug_loop(stop_ev), name="ai-plug-loop")
    try:
        yield
    finally:
        stop_ev.set()
        sync_task.cancel()
        guard_task.cancel()
        bg_snapshot = [t for t in list(_BACKGROUND_TASKS) if not t.done()]
        for bt in bg_snapshot:
            bt.cancel()
        await asyncio.gather(sync_task, guard_task, *bg_snapshot, return_exceptions=True)
        await hub.stop()


app = FastAPI(title="SpoolPilot", version="8.4.8", lifespan=lifespan)
# CORS: only the app's own UIs may read API responses cross-origin. Android WebView loads
# file:///android_asset/www/index.html (which sends Origin: null) or https://appassets.androidplatform.net.
# Sensitive mutations & secret endpoints still require loopback or paired Bearer/X-SpoolPilot-Token auth.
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
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://appassets.androidplatform.net"],
    allow_origin_regex=_CORS_ORIGIN_REGEX,
    allow_methods=["*"],
    allow_headers=["*"],
)


_REMOTE_PUBLIC_API_GET_PATHS = frozenset(
    {
        "/api/health",
        "/api/mobile/pair-claim",
        "/api/mobile/pair-info",
        "/api/mobile/bundle",
        "/api/dashboard",
        "/api/dryers/active",
        "/api/cloud/devices",
        "/api/downloads/info",
        "/api/backup/export-json",
    }
)


@app.middleware("http")
async def _remote_pair_auth_middleware(request: Request, call_next):
    path = request.url.path or ""
    if path.startswith("/api/") and not _is_local_request(request):
        method = request.method.upper()
        # PATCH /api/settings enforces per-key pair_auth_only_keys inside patch_settings (403 on secrets/paths, 200 on UI lang)
        if method == "PATCH" and path == "/api/settings":
            return await call_next(request)
        is_public_read = method in ("GET", "HEAD", "OPTIONS") and path in _REMOTE_PUBLIC_API_GET_PATHS
        is_sensitive_get = method in ("GET", "HEAD") and path.startswith(
            ("/api/backups/", "/api/backup/", "/api/settings", "/api/system/", "/api/updater/", "/api/ai-guard/", "/api/cloud/")
        ) and path not in _REMOTE_PUBLIC_API_GET_PATHS
        if (not is_public_read and method not in ("GET", "HEAD", "OPTIONS")) or is_sensitive_get:
            if not await _request_has_pair_auth(request):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Remote API access requires local PC access or Authorization: Bearer <mobile_pair_token>."},
                )
    return await call_next(request)

from .gcode_studio.router import router as gcode_studio_router  # noqa: E402

app.include_router(gcode_studio_router)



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


@app.exception_handler(RequestValidationError)
async def _validation_exception_handler(_request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": _sanitize_json_obj(exc.errors())})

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


@app.api_route("/thumbnails/{filename:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_thumbnail_file(filename: str):
    return FileResponse(_resolve_media_file("thumbnails", filename, THUMBNAILS_DIR))


@app.api_route("/photos/{filename:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_photo_file(filename: str):
    return FileResponse(_resolve_media_file("photos", filename, PHOTOS_DIR))


if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# --- Pydantic Schemas ---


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


class SpoolCalibrateTareRequest(BaseModel):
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


class SpoolWeighRequest(BaseModel):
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

    @field_validator("days")
    @classmethod
    def _val_days(cls, v: int) -> int:
        return int(_check_int_bounds(v, 1, 3650, "days"))


class SlotAssignRequest(BaseModel):
    ams_id: int
    slot_id: int
    spool_id: int
    manual_lock: bool = True
    printer_id: int | None = None


class SlotUnassignRequest(BaseModel):
    ams_id: int
    slot_id: int
    printer_id: int | None = None


class BedCooldownWatchRequest(BaseModel):
    arm: bool = True
    active_fan: bool | None = None


class PrinterLightRequest(BaseModel):
    on: bool


class PrinterSpeedRequest(BaseModel):
    level: int


class PrinterActionRequest(BaseModel):
    action: str  # "pause", "resume", "stop"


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


class MaintenanceCreateRequest(BaseModel):
    name: str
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


# --- Helpers ---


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
    remaining_g = round(max(0.0, label_w - used_w), 1)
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
        "drying_started_at": row["drying_started_at"] if "drying_started_at" in row_keys else None,
        "drying_until": row["drying_until"] if "drying_until" in row_keys else None,
        "drying_target_temp": int(row["drying_target_temp"]) if ("drying_target_temp" in row_keys and row["drying_target_temp"] is not None) else None,
        "drying_snoozed_until": row["drying_snoozed_until"] if "drying_snoozed_until" in row_keys else None,
        "drying": drying_info,
    }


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
            hrs = round(max(0.1, min(72.0, (dt_until - dt_started).total_seconds() / 3600.0)), 1)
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
                WHERE id = ? AND drying_until IS NOT NULL
                """,
                (dried_iso, hrs, temp_c, int(r["id"])),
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
                WHERE id = ? AND drying_until IS NOT NULL
                """,
                (int(r["id"]),),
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
    return {
        "id": int(row["id"]),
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
            SELECT sa.ams_id, sa.slot_id, sa.spool_id, sa.manual_lock, s.*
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
    parsed_3mf = getattr(sess, "parsed_3mf", None) if sess is not None else None

    # Resolve effective physical (ams_id, slot_id) for the active print:
    # 1) Live `active_slot` (tray_now != 255)
    # 2) Session's last physically feeding tray (`sess.active_trays_seen[-1]`) — keeps the true spool
    #    during End G-code cooling / post-print unload (`tray_now == 255`) or mid-swap!
    # 3) Printer's `ams_mapping` (via `plan_slots_to_trays` or single valid decoded tray) — works even
    #    if SpoolPilot was started/restarted during PREPARE or End G-code cooling!
    eff_pair: tuple[int, int] | None = None
    if isinstance(act_slot, dict) and act_slot.get("ams_id") is not None:
        try:
            eff_pair = (int(act_slot.get("ams_id", -1)), int(act_slot.get("slot_id", 0)))
        except (TypeError, ValueError):
            eff_pair = None
    if eff_pair is None and is_printing and sess is not None:
        seen_tr = getattr(sess, "active_trays_seen", None) or []
        if seen_tr:
            eff_pair = (int(seen_tr[-1][0]), int(seen_tr[-1][1]))
    if eff_pair is None and is_printing:
        raw_map = (getattr(sess, "ams_mapping", None) if sess is not None else None) or pr_state.get("ams_mapping") or []
        if raw_map:
            if parsed_3mf is not None and getattr(parsed_3mf, "slots", None):
                try:
                    m_plan = plan_slots_to_trays(
                        parsed_3mf.slots,
                        list(getattr(sess, "active_trays_seen", None) or []) if sess is not None else [],
                        raw_map,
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
            if eff_pair is None:
                from .printer_hub import decode_tray_index

                uniq_dec = list(dict.fromkeys(p for p in (decode_tray_index(v) for v in raw_map) if p is not None))
                if len(uniq_dec) == 1:
                    eff_pair = uniq_dec[0]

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
    if per_slot_g is not None and per_slot_g > 0.0:
        est_g = per_slot_g
    if est_g <= 0.0 and parsed_3mf is not None:
        est_g = float(getattr(parsed_3mf, "total_grams", 0.0) or 0.0)
    if est_g <= 0.0 and live_g > 0.0:
        pct_now = max(1, min(100, int(pr_state.get("progress_pct") or 100)))
        est_g = round(live_g / (pct_now / 100.0), 1) if pct_now < 100 else round(live_g, 1)
    if est_g <= 0.0 and recent_prints:
        active_db_pr = next((p for p in recent_prints if str(p.get("status") or "") == "printing"), None)
        if active_db_pr and float(active_db_pr.get("filament_grams") or 0.0) > 0:
            est_g = float(active_db_pr["filament_grams"])
    is_estimated = False
    if est_g <= 0.0 and is_printing:
        pct = max(1, min(99, int(pr_state.get("progress_pct") or 0)))
        rem_m = max(0, int(pr_state.get("remaining_minutes") or 0))
        if rem_m > 0:
            tot_m = rem_m / max(0.05, (100.0 - pct) / 100.0)
            est_g = round(max(4.0, tot_m * 0.42), 1)
            is_estimated = True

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
    waste_mult_pct, _ = resolve_effective_waste_pct(
        global_waste_pct, mat_factors_live, sp_mat_live, sp_sub_live, use_per_material=use_pmat_live
    )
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
            density_g_cm3=ga_live.slicer_density_for_tool(0, sp_mat_live),
            saw_flow_cali=saw_fc_live,
        )
    dens_ratio_live = 1.0
    if use_dens_live and sp is not None:
        sp_d_live = sp.get("density_g_cm3")
        sl_d_live = ga_live.slicer_density_for_tool(0, sp_mat_live) if ga_live is not None else default_density_for_material(sp_mat_live, "")
        dens_ratio_live = compute_density_ratio(sp_d_live, sp_mat_live, sp_sub_live, sl_d_live, sp_mat_live)
    swaps_live_cnt = len(ga_live.color_changes) if (ga_live is not None and getattr(ga_live, "color_changes", None)) else 0
    apply_loss = bool(
        settings is not None
        and live_g <= 0.0
        and (waste_mult_pct > 0.0 or overhead_g > 0.0 or abs(dens_ratio_live - 1.0) >= 0.004 or (swaps_live_cnt > 0 and ams_swap_g_live > 0.0))
    )

    raw_original_est_g = est_g
    original_est_g = (
        apply_filament_loss_factor(
            raw_original_est_g,
            waste_mult_pct,
            overhead_g,
            add_overhead=True,
            density_ratio=dens_ratio_live,
            ams_changes_count=swaps_live_cnt,
            ams_change_waste_g=ams_swap_g_live,
        )
        if (apply_loss and raw_original_est_g > 0.0)
        else raw_original_est_g
    )
    est_g = original_est_g
    skipped_saved_g = 0.0
    single_t0_live = bool(
        ga_live is not None
        and parsed_3mf is not None
        and len(getattr(parsed_3mf, "slots", None) or []) == 1
        and ga_live.tools() == [0]
    )
    active_tools_live = (
        [0] if single_t0_live else ([sid - 1 for sid in mapped_sids] if mapped_sids else ([live_sid - 1] if live_sid is not None else []))
    )
    tools_live = active_tools_live if active_tools_live else (ga_live.tools() if ga_live is not None else [])
    if is_printing and ga_live is not None and skipped_map and raw_original_est_g > 0.0 and tools_live:
        tot_adj = sum(ga_live.tool_total_mm(t_adj) for t_adj in tools_live)
        if tot_adj > 0:
            adj_mm = sum(ga_live.counted_mm(t_adj, None, skipped_map) for t_adj in tools_live)
            raw_adj_g = raw_original_est_g * min(1.0, adj_mm / tot_adj)
            est_g = round(
                apply_filament_loss_factor(
                    raw_adj_g,
                    waste_mult_pct,
                    overhead_g,
                    add_overhead=True,
                    density_ratio=dens_ratio_live,
                    ams_changes_count=swaps_live_cnt,
                    ams_change_waste_g=ams_swap_g_live,
                )
                if apply_loss
                else raw_adj_g,
                1,
            )
            skipped_saved_g = round(max(0.0, original_est_g - est_g), 1)
    elif is_printing and ga_live is None and skip_snapshots and raw_original_est_g > 0.0:
        slot_ratio = 1.0
        if per_slot_g is not None and sess is not None and sess.parsed_3mf and float(sess.parsed_3mf.total_grams or 0.0) > 0.0:
            slot_ratio = max(0.0, min(1.0, float(per_slot_g) / float(sess.parsed_3mf.total_grams)))
        snap_saved = sum(max(0.0, float(s.get("saved_grams") or 0.0)) for s in skip_snapshots if isinstance(s, dict)) * slot_ratio
        if snap_saved > 0.0:
            raw_adj_g = max(0.0, raw_original_est_g - snap_saved)
            est_g = round(
                apply_filament_loss_factor(
                    raw_adj_g,
                    waste_mult_pct,
                    overhead_g,
                    add_overhead=True,
                    density_ratio=dens_ratio_live,
                    ams_changes_count=swaps_live_cnt,
                    ams_change_waste_g=ams_swap_g_live,
                )
                if apply_loss
                else raw_adj_g,
                1,
            )
            skipped_saved_g = round(max(0.0, original_est_g - est_g), 1)

    # NOTE: grams are written to the spool only when the print ends, so during a print the DB
    # value (`remaining_g`) is the "before print" state. We derive the live value ourselves.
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
    drift_margin_g = compute_drift_margin_g(since_weigh_g)
    risk_info = classify_runout_risk(after_raw_g, drift_margin_g) if (sp and is_printing and est_g > 0.0) else {
        "level": "safe",
        "drift_margin_g": drift_margin_g,
        "shortfall_g": 0.0,
    }

    pct_now_f = max(0.0, min(100.0, float(pr_state.get("progress_pct") or 0)))
    mono_key = f"spool:{sp.get('id')}" if (sp and sp.get("id") is not None) else "default"
    max_by_sp = getattr(sess, "max_used_by_spool", None) if sess is not None else None
    prev_max_used = float((max_by_sp or {}).get(mono_key, 0.0))
    if prev_max_used <= 0.0 and sess is not None and not max_by_sp:
        # Backward-compat / restored session where only aggregate max_used_so_far_g was persisted
        prev_max_used = float(getattr(sess, "max_used_so_far_g", 0.0) or 0.0)

    used_so_far_g = 0.0
    used_source = "none"
    cur_layer_live = int(pr_state.get("current_layer") or 0)
    if is_printing:
        if live_g > 0.0:
            used_so_far_g, used_source = live_g, "printer"  # exact telemetry (Moonraker/PrusaLink/OctoPrint)
        elif ga_live is not None and tools_live and raw_original_est_g > 0.0 and cur_layer_live > 0 and str(pr_state.get("gcode_state") or "").upper() != "PREPARE":
            # Exact from the G-code: finished layers (including skipped objects up to their skip_layer)
            # plus half of the current active layer (excluding objects already skipped before this layer).
            tot_l = sum(ga_live.tool_total_mm(t_l) for t_l in tools_live)
            if tot_l > 0:
                done_mm = sum(ga_live.counted_mm(t_l, cur_layer_live - 1, skipped_map) for t_l in tools_live)
                done_mm += 0.5 * sum(ga_live.counted_mm_in_layer(t_l, cur_layer_live, skipped_map) for t_l in tools_live)
                raw_done_g = raw_original_est_g * min(1.0, done_mm / tot_l)
                used_so_far_g = (
                    apply_filament_loss_factor(raw_done_g, waste_mult_pct, overhead_g, add_overhead=True)
                    if apply_loss
                    else raw_done_g
                )
                used_source = "gcode"
        if used_source == "none" and (est_g > 0.0 or prev_max_used > 0.0) and (pct_now_f > 0.0 or skip_snapshots or prev_max_used > 0.0):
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
    spool_lbl = (
        f"{sp.get('material', 'PLA')} {sp.get('subtype', '')} {sp.get('color_name', '')}".replace("  ", " ").strip()
        if sp
        else ("Brak przypisanej szpuli" if is_pl else "No spool mounted")
    )
    skipped_cnt = len(skipped_map) if skipped_map else int(pr_state.get("skipped_objects_count") or 0)
    skipped_names = list(pr_state.get("skipped_object_names") or [])
    if skipped_map and ga_live is not None and not skipped_names:
        obj_map = getattr(ga_live, "objects", None) or {}
        skipped_names = [str(obj_map.get(int(oid)) or f"#{oid}") for oid in sorted(skipped_map.keys())]
    return {
        "is_printing": is_printing,
        "slot_label": slot_lbl,
        "spool_id": sp.get("id") if sp else None,
        "spool_label": spool_lbl,
        "hex": sp.get("hex", "#00ae42") if sp else "#64748b",
        "remaining_now_g": rem_now,
        "live_used_g": round(live_g, 2),
        "live_used_mm": round(float(pr_state.get("filament_used_mm") or 0.0), 1),
        "estimated_total_g": round(est_g, 1),
        "raw_estimated_total_g": round(raw_original_est_g, 1),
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
        "drift_margin_g": drift_margin_g,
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


@app.get("/api/printer/layer-eta")
async def printer_layer_eta(layer: int = Query(0, ge=0, le=100000)):
    """Minutes until the printer reaches `layer` (from the slicer's remaining-time marks in the job's G-code).
    Without `layer` (or 0): the next layer."""
    raw_sess = getattr(hub, "_active_session", None)
    sess = raw_sess if (raw_sess is not None and not getattr(raw_sess, "finalized", False)) else None
    ga = getattr(sess, "gcode", None) if sess is not None else None
    gstate = str(hub.state.get("gcode_state") or "").upper()
    if ga is None or gstate not in ("RUNNING", "PAUSE", "PREPARE"):
        # 200 + available=false: nothing is wrong with the request, there is just no print to look into
        return {"available": False, "detail": "No running print with readable G-code."}
    cur = int(hub.state.get("current_layer") or 0)
    if layer <= 0:
        layer = cur + 1
    total = int(ga.total_layers or hub.state.get("total_layers") or 0)
    if layer <= cur:
        return {"layer": layer, "current_layer": cur, "total_layers": total, "minutes": 0, "reached": True, "available": True}
    if total and layer > total:
        raise HTTPException(status_code=400, detail=f"This print has {total} layers.")
    used_proportional = bool(cur > 0 and ga.slicer_remaining_at_layer(cur))
    mins = ga.minutes_until_layer(layer, int(hub.state.get("remaining_minutes") or 0), cur_layer=cur)
    if mins is None:
        raise HTTPException(status_code=404, detail="No time data for that layer.")
    if not used_proportional:
        try:
            pf = float(hub.pace_factor()) if hasattr(hub, "pace_factor") else 1.0
            if 0.4 <= pf <= 2.5 and mins > 0:
                mins = max(1, int(round(mins * pf)))
        except Exception:
            pass
    return {
        "layer": layer,
        "current_layer": cur,
        "total_layers": total,
        "minutes": mins,
        "reached": False,
        "available": True,
        "eta_epoch": int(time.time() + mins * 60),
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


# --- Core Routes ---


@app.get("/")
async def index_page():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    origin = (ws.headers.get("origin") or "").strip()
    if origin:
        origin_ok = origin == "https://appassets.androidplatform.net" or bool(
            re.match(_CORS_ORIGIN_REGEX, origin, re.IGNORECASE)
        )
        if not origin_ok:
            await ws.close(code=1008)
            return
    if not _is_local_request(ws):  # type: ignore[arg-type]
        tok_q = (ws.query_params.get("token") or "").strip()
        auth_h = (ws.headers.get("authorization") or "").strip()
        bearer = auth_h[7:].strip() if auth_h.lower().startswith("bearer ") else ""
        supplied = bearer or tok_q
        conn_ws = await get_db()
        try:
            saved_tok = (await get_setting(conn_ws, "mobile_pair_token", "") or "").strip()
        finally:
            await conn_ws.close()
        if not supplied or not saved_tok or not hmac.compare_digest(supplied.encode(), saved_tok.encode()):
            await ws.close(code=1008)
            return
    await ws.accept()
    hub.register_ws(ws)
    try:
        await ws.send_text(
            json.dumps(
                {"type": "state", "printer": hub.state, "ai_guard": ai_camera_guard.last_result},
                ensure_ascii=False,
            )
        )
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister_ws(ws)


@app.get("/api/ams/humidity-history")
async def get_ams_humidity_history(ams_id: int | None = None, limit: int = 48):
    lim = max(1, min(200, int(limit or 48)))
    conn = await get_db()
    try:
        if ams_id is not None:
            cur = await conn.execute(
                "SELECT ams_id, humidity_pct, humidity_idx, temp_c, recorded_at FROM ams_humidity_history WHERE ams_id = ? ORDER BY id DESC LIMIT ?",
                (int(ams_id), lim),
            )
        else:
            cur = await conn.execute(
                "SELECT ams_id, humidity_pct, humidity_idx, temp_c, recorded_at FROM ams_humidity_history ORDER BY id DESC LIMIT ?",
                (lim * 4,),
            )
        rows = await cur.fetchall()
    finally:
        await conn.close()

    units: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        ak = str(int(r["ams_id"] or 0))
        lst = units.setdefault(ak, [])
        if len(lst) < lim:
            lst.append(
                {
                    "humidity_pct": round(float(r["humidity_pct"]), 1) if r["humidity_pct"] is not None else None,
                    "humidity_idx": int(r["humidity_idx"]) if r["humidity_idx"] is not None else None,
                    "temp_c": round(float(r["temp_c"]), 1) if r["temp_c"] is not None else None,
                    "recorded_at": r["recorded_at"],
                }
            )
    for ak in list(units.keys()):
        units[ak] = list(reversed(units[ak]))
    return {"ok": True, "units": units}


@app.get("/api/dashboard")
async def get_dashboard(request: Request, lang: str = ""):
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)

        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        printer_row = await cur_p.fetchone()
        printer_id = int(printer_row["id"]) if printer_row else None
        printer_total_hours = _compute_printer_total_hours(printer_row)

        slots, assignments_by_spool = await _build_slots_view(conn, printer_row, default_cost_kg, settings)

        cur_q_res = await conn.execute(
            "SELECT spool_id, COALESCE(SUM(estimated_grams), 0) AS rg, COUNT(*) AS cnt FROM print_queue WHERE status = 'queued' AND spool_id IS NOT NULL GROUP BY spool_id"
        )
        reserved_by_spool = {int(r["spool_id"]): (float(r["rg"] or 0.0), int(r["cnt"] or 0)) for r in await cur_q_res.fetchall()}

        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        spools = []
        for r in await cur_s.fetchall():
            sd = _serialize_spool(r, default_cost_kg, assignments_by_spool, settings)
            res_g, q_cnt = reserved_by_spool.get(sd["id"], (0.0, 0))
            sd["reserved_queue_g"] = round(res_g, 1)
            sd["queue_jobs_count"] = q_cnt
            sd["free_after_queue_g"] = round(max(0.0, sd["remaining_g"] - res_g), 1)
            spools.append(sd)

        filament_shopping_list = await enrich_spools_with_burn_rate(conn, spools, settings)

        # Also enrich slot spool dicts with queue reservation & burn-rate forecast
        spools_by_id = {s["id"]: s for s in spools}
        for sl in slots:
            if sl["spool"] and sl["spool"]["id"] in spools_by_id:
                sl["spool"] = spools_by_id[sl["spool"]["id"]]

        cur_lib_cnt = await conn.execute("SELECT COUNT(*) AS cnt FROM model_library")
        library_count = int((await cur_lib_cnt.fetchone())["cnt"] or 0)
        cur_q_tot = await conn.execute("SELECT COUNT(*) AS cnt FROM print_queue WHERE status = 'queued'")
        queue_count = int((await cur_q_tot.fetchone())["cnt"] or 0)
        cur_bm_cnt = await conn.execute("SELECT COUNT(*) AS cnt FROM saved_models")
        bookmarks_count = int((await cur_bm_cnt.fetchone())["cnt"] or 0)

        drying_alerts = [s for s in spools if s["drying"]["needs_drying"]]
        drying_alerts.sort(key=lambda s: (0 if s["assigned_slots"] else 1, s["id"]))

        # Check due maintenance count
        due_maint_count = 0
        if printer_id:
            cur_m = await conn.execute("SELECT * FROM maintenance_items WHERE printer_id = ? AND enabled = 1", (printer_id,))
            for mr in await cur_m.fetchall():
                mi = _serialize_maintenance_item(mr, printer_total_hours, _float_set(settings, "maintenance_warn_before_hours", 5.0))
                if mi["status"] == "due":
                    due_maint_count += 1

        cur_st = await conn.execute(
            """
            SELECT
                COUNT(*) AS total_prints,
                SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_prints,
                SUM(CASE WHEN status != 'completed' THEN 1 ELSE 0 END) AS failed_prints,
                COALESCE(SUM(filament_grams), 0) AS total_grams,
                COALESCE(SUM(cost_pln), 0) AS total_cost_pln,
                COALESCE(SUM(energy_cost_pln), 0) AS total_energy_pln,
                COALESCE(SUM(energy_kwh), 0) AS total_energy_kwh,
                COALESCE(SUM(duration_seconds), 0) AS total_seconds,
                SUM(CASE WHEN source IN ('cloud', 'hybrid') THEN 1 ELSE 0 END) AS cloud_prints
            FROM prints
            WHERE status NOT IN ('printing', 'finalizing')
            """
        )
        st = await cur_st.fetchone()

        spools_lookup_dash = await _load_spools_lookup(conn)
        cur_recent = await conn.execute(
            "SELECT * FROM prints ORDER BY COALESCE(completed_at, started_at, created_at) DESC, id DESC LIMIT 12"
        )
        recent_prints = [_serialize_print(r, spools_lookup_dash) for r in await cur_recent.fetchall()]

        cur_taste_pr = await conn.execute(
            "SELECT id, title, status, filament_grams, filament_type, duration_seconds, slot_breakdown_json, is_favorite, started_at, completed_at, created_at FROM prints ORDER BY id DESC LIMIT 5000"
        )
        taste_prints = [dict(r) for r in await cur_taste_pr.fetchall()]
        cur_ord_dash = await conn.execute("SELECT profit_pln FROM client_orders")
        dash_orders = [dict(r) for r in await cur_ord_dash.fetchall()]
        cur_dis = await conn.execute("SELECT model_key FROM dismissed_recommendations")
        dis_keys = {str(r["model_key"]) for r in await cur_dis.fetchall()}
        gamif_on = _bool_set(settings, "gamification_enabled", True)
        ui_lang = (lang or settings.get("language") or "en").strip()
        off_rec = build_offline_curated_recommendations(
            spools=spools,
            prints=taste_prints,
            orders=dash_orders,
            motogodziny=printer_total_hours,
            preferred_themes_csv=settings.get("rec_preferred_themes") or "",
            dismissed_keys=dis_keys,
            default_cost_kg=default_cost_kg,
            gamification_enabled=gamif_on,
            lang=ui_lang,
            bookmarks_count=bookmarks_count,
            library_count=library_count,
        )

        cur_unread = await conn.execute("SELECT COUNT(*) AS cnt FROM notifications WHERE is_read = 0")
        unread_count = int((await cur_unread.fetchone())["cnt"] or 0)

        cur_ai_logs = await conn.execute("SELECT * FROM ai_guard_logs ORDER BY id DESC LIMIT 8")
        ai_guard_logs_recent = [
            {**dict(r), "photo_url": f"/photos/{r['photo_file']}" if r["photo_file"] else None}
            for r in await cur_ai_logs.fetchall()
        ]

        is_pair_auth = await _request_has_pair_auth(request)
        printers_list = await _load_all_printers_serialized(conn)
        active_printer_cfg = _serialize_printer_row(printer_row, due_maint_count=due_maint_count)
        if not is_pair_auth:
            if isinstance(active_printer_cfg, dict):
                active_printer_cfg["access_code"] = ""
            for pr_item in printers_list:
                if isinstance(pr_item, dict):
                    pr_item["access_code"] = ""
        active_print_filament = _compute_active_print_filament(hub.state, slots, spools, taste_prints, lang=ui_lang, settings=settings)
        mqtt_caps = hub.get_mqtt_capabilities()
        printer_live_out = {
            **hub.state,
            "active_print_filament": active_print_filament,
            "mqtt_write_restricted": bool(mqtt_caps.get("mqtt_write_restricted")),
            "auth_locked_fw_suspected": bool(mqtt_caps.get("auth_locked_fw_suspected")),
            "mqtt_capabilities": mqtt_caps,
        }

        sync_info = get_last_sync_info()
        fil_cost = round(float(st["total_cost_pln"] or 0.0), 2)
        en_cost = round(float(st["total_energy_pln"] or 0.0), 2)

        ai_en_dash = _bool_set(settings, "ai_guard_enabled", True)
        if ai_camera_guard._enabled != ai_en_dash:
            ai_camera_guard.set_enabled(ai_en_dash, ui_lang)

        ams_hum_history: dict[str, list[float]] = {}
        try:
            cur_hum = await conn.execute(
                "SELECT ams_id, humidity_pct FROM ams_humidity_history WHERE humidity_pct IS NOT NULL ORDER BY id DESC LIMIT 120"
            )
            tmp_hum: dict[str, list[float]] = {}
            for hr in await cur_hum.fetchall():
                ak = str(int(hr["ams_id"] or 0))
                lst = tmp_hum.setdefault(ak, [])
                if len(lst) < 24:
                    lst.append(round(float(hr["humidity_pct"]), 1))
            for ak, lst in tmp_hum.items():
                ams_hum_history[ak] = list(reversed(lst))
        except Exception:
            ams_hum_history = {}

        cur_arch_cnt = await conn.execute("SELECT COUNT(*) AS cnt FROM spools WHERE archived = 1")
        archived_spools_count = int((await cur_arch_cnt.fetchone())["cnt"] or 0)

        return {
            "has_configured_printer": printer_row is not None,
            "archived_spools_count": archived_spools_count,
            "printer": printer_live_out,
            "active_print_filament": active_print_filament,
            "printer_config": active_printer_cfg,
            "printers_list": printers_list,
            "hardware_catalog": _hardware_catalog_dict(),
            "slots": slots,
            "ams_humidity_history": ams_hum_history,
            "spools": spools,
            "filament_shopping_list": filament_shopping_list,
            "drying_alerts": drying_alerts,
            "unread_notifications": unread_count,
            "ai_guard": ai_camera_guard.last_result,
            "ai_guard_logs": ai_guard_logs_recent,
            "smart_plug": smart_plug_manager.state,
            "lan_base_url": f"http://{get_local_lan_ip()}:{_resolve_server_port(request)}",
            "library_count": library_count,
            "queue_count": queue_count,
            "bookmarks_count": bookmarks_count,
            "stats": {
                "total_prints": int(st["total_prints"] or 0),
                "completed_prints": int(st["completed_prints"] or 0),
                "failed_prints": int(st["failed_prints"] or 0),
                "total_grams": round(float(st["total_grams"] or 0.0), 1),
                "total_cost_pln": fil_cost,
                "total_energy_pln": en_cost,
                "total_energy_kwh": round(float(st["total_energy_kwh"] or 0.0), 2),
                "combined_cost_pln": round(fil_cost + en_cost, 2),
                "total_hours": round(float(st["total_seconds"] or 0.0) / 3600.0, 1),
                "motogodziny": printer_total_hours,
                "cloud_prints": int(st["cloud_prints"] or 0),
                "active_spools_count": len(spools),
                "total_remaining_grams": round(sum(s["remaining_g"] for s in spools), 1),
            },
            "cloud": {
                "authenticated": bool(settings.get("bambu_cloud_token")),
                "email": settings.get("bambu_cloud_email") or "",
                "uid": settings.get("bambu_cloud_uid") or "",
                "region": settings.get("bambu_cloud_region") or "global",
                "cloud_sync_enabled": _bool_set(settings, "cloud_sync_enabled", True),
                "cloud_sync_interval_sec": _int_set(settings, "cloud_sync_interval_sec", 60),
                "baseline_task_id": settings.get("cloud_baseline_task_id") or "",
                "last_sync_at": sync_info.get("last_sync_at") or settings.get("last_cloud_sync_at"),
                "last_ok": sync_info.get("last_ok"),
                "last_error": sync_info.get("error"),
            },
            "settings": {
                "language": settings.get("language") or "en",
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
                "auto_finish_photo": _bool_set(settings, "auto_finish_photo", True),
                "auto_clear_finished_after_cooldown": _bool_set(settings, "auto_clear_finished_after_cooldown", True),
                "blink_led_on_finish": _bool_set(settings, "blink_led_on_finish", False),
                "active_fan_until_bed_cooled": _bool_set(settings, "active_fan_until_bed_cooled", False),
                "disable_ams_auto_unload": _bool_set(settings, "disable_ams_auto_unload", False),
                "prints_since_pei_wash": _int_set(settings, "prints_since_pei_wash", 0),
                "low_spool_threshold_g": _float_set(settings, "low_spool_threshold_g", 100.0),
                "notify_low_spool": _bool_set(settings, "notify_low_spool", True),
                "per_print_overhead_g": _float_set(settings, "per_print_overhead_g", 1.5),
                "dynamic_gcode_overhead": _bool_set(settings, "dynamic_gcode_overhead", True),
                "m983_flow_cal_overhead_g": _float_set(settings, "m983_flow_cal_overhead_g", 0.95),
                "track_manual_load_purge": _bool_set(settings, "track_manual_load_purge", True),
                "manual_load_purge_g": _float_set(settings, "manual_load_purge_g", 1.0),
                "use_density_correction": _bool_set(settings, "use_density_correction", True),
                "per_material_calibration": _bool_set(settings, "per_material_calibration", True),
                "material_waste_factors": _parse_json_dict_setting(settings, "material_waste_factors_json"),
                "ams_change_waste_g": _float_set(settings, "ams_change_waste_g", 0.10),
                "waste_multiplier_pct": _float_set(settings, "waste_multiplier_pct", 2.0),
                "auto_calibrate_waste_factor": _bool_set(settings, "auto_calibrate_waste_factor", True),
                "waste_calibration_samples": _int_set(settings, "waste_calibration_samples", 0),
                "waste_last_calibrated_at": settings.get("waste_last_calibrated_at") or "",
                "waste_last_drift_g": _float_set(settings, "waste_last_drift_g", 0.0),
                "extra_reusable_spools": _int_set(settings, "extra_reusable_spools", 0),
                "watch_windows_downloads": _bool_set(settings, "watch_windows_downloads", True),
                "auto_open_caught_in_studio": _bool_set(settings, "auto_open_caught_in_studio", False),
                "studio_inject_ams_spools": _bool_set(settings, "studio_inject_ams_spools", True),
                "studio_auto_sync_spools": _bool_set(settings, "studio_auto_sync_spools", True),
                "studio_sync_interval_min": _int_set(settings, "studio_sync_interval_min", 15),
                "studio_weight_in_preset_name": False,
                "last_studio_sync_at": settings.get("last_studio_sync_at") or settings.get("last_studio_filament_sync_at") or "",
                "last_studio_filament_sync_at": settings.get("last_studio_filament_sync_at") or settings.get("last_studio_sync_at") or "",
                "last_studio_sync_count": _int_set(settings, "last_studio_sync_count", _int_set(settings, "last_studio_filament_sync_count", 0)),
                "last_studio_filament_sync_count": _int_set(settings, "last_studio_filament_sync_count", _int_set(settings, "last_studio_sync_count", 0)),
                "backup_auto_enabled": _bool_set(settings, "backup_auto_enabled", True),
                "backup_interval_hours": _int_set(settings, "backup_interval_hours", 24),
                "backup_after_print": _bool_set(settings, "backup_after_print", True),
                "backup_keep_count": _int_set(settings, "backup_keep_count", 10),
                "backup_include_thumbnails": _bool_set(settings, "backup_include_thumbnails", False),
                "backup_local_dir": "" if str(settings.get("backup_local_dir") or "").strip().lower() in ("true", "false", "1", "0") else (settings.get("backup_local_dir") or ""),
                "backup_sync_documents_local": _bool_set(settings, "backup_sync_documents_local", True),
                "backup_sync_gdrive_local": _bool_set(settings, "backup_sync_gdrive_local", True),
                "backup_sync_onedrive_local": _bool_set(settings, "backup_sync_onedrive_local", True),
                "backup_sync_dropbox_local": _bool_set(settings, "backup_sync_dropbox_local", False),
                "backup_sync_mega_local": _bool_set(settings, "backup_sync_mega_local", False),
                "dropbox_token_set": bool((settings.get("dropbox_access_token") or "").strip()),
                "webdav_url": settings.get("webdav_url") or "",
                "webdav_user": settings.get("webdav_user") or "",
                "webdav_password_set": bool((settings.get("webdav_password") or "").strip()),
                "last_backup_at": settings.get("last_backup_at") or "",
                "last_backup_path": settings.get("last_backup_path") or "",
                "csv_delimiter": settings.get("csv_delimiter") or ";",
                "search_bilingual_enabled": _bool_set(settings, "search_bilingual_enabled", True),
                "search_default_sort": settings.get("search_default_sort") or "smart",
                "rec_preferred_themes": settings.get("rec_preferred_themes") or "",
                "gamification_enabled": gamif_on,
                "reorder_lead_days": _int_set(settings, "reorder_lead_days", 5),
                "thingiverse_token_set": bool((settings.get("thingiverse_api_token") or "").strip()),
                "ai_guard_enabled": _bool_set(settings, "ai_guard_enabled", True),
                "ai_guard_interval_sec": _int_set(settings, "ai_guard_interval_sec", 150),
                "ai_guard_sensitivity": _float_set(settings, "ai_guard_sensitivity", 72.0),
                "ai_guard_auto_pause": _bool_set(settings, "ai_guard_auto_pause", False),
                "ai_guard_auto_light": _bool_set(settings, "ai_guard_auto_light", True),
                "gemini_api_key_set": bool((settings.get("gemini_api_key") or "").strip()),
                "smart_plug_enabled": _bool_set(settings, "smart_plug_enabled", False),
                "smart_plug_type": settings.get("smart_plug_type") or "shelly",
                "smart_plug_ip": settings.get("smart_plug_ip") or "",
                "smart_plug_user": settings.get("smart_plug_user") or "",
                "smart_plug_device_id": settings.get("smart_plug_device_id") or "",
                "smart_plug_auto_off_night": _bool_set(settings, "smart_plug_auto_off_night", False),
                "smart_plug_off_nozzle_c": _float_set(settings, "smart_plug_off_nozzle_c", 50.0),
                "currency": settings.get("currency") or "PLN",
                "fx_rates": dict(FX_RATES_FROM_PLN),
                "bambu_cloud_region": settings.get("bambu_cloud_region") or "global",
                "auto_create_rfid_spools": _bool_set(settings, "auto_create_rfid_spools", True),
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
                "bed_cooled_temp_c": _float_set(settings, "bed_cooled_temp_c", 35.0),
                "notify_drying_reminder": _bool_set(settings, "notify_drying_reminder", True),
                "notify_maintenance_due": _bool_set(settings, "notify_maintenance_due", True),
                "notify_printer_offline": _bool_set(settings, "notify_printer_offline", True),
                "notify_printer_online": _bool_set(settings, "notify_printer_online", True),
                "dry_days_pa_tpu": _int_set(settings, "dry_days_pa_tpu", 3),
                "dry_days_petg_abs": _int_set(settings, "dry_days_petg_abs", 7),
                "dry_days_pla": _int_set(settings, "dry_days_pla", 30),
                "dry_days_petg_tpu": _int_set(settings, "dry_days_petg_tpu", 14),
                "ntfy_topic": settings.get("ntfy_topic") or "",
                "discord_webhook_url": (settings.get("discord_webhook_url") or "") if is_pair_auth else "",
                "start_with_windows": _bool_set(settings, "start_with_windows", True),
                "close_to_tray": _bool_set(settings, "close_to_tray", True),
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
            "recent_prints": recent_prints,
            "gamification": off_rec["gamification"],
            "taste_profile": off_rec["taste_profile"],
            "recommendations_snapshot": {
                "top_picks_instant": off_rec["top_picks_instant"],
                "total_blueprints": len(off_rec["smart_blueprints"]),
            },
        }
    finally:
        await conn.close()


# --- Camera Stream & Snapshot Routes ---


async def _stream_hub_mjpeg(request: Request):
    misses = 0
    while not await request.is_disconnected():
        jpeg = await hub.get_camera_snapshot()
        if jpeg:
            misses = 0
            yield (
                b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                + str(len(jpeg)).encode("ascii")
                + b"\r\n\r\n"
                + jpeg
                + b"\r\n"
            )
            await asyncio.sleep(0.5)
        else:
            misses += 1
            if misses >= 3:
                break
            await asyncio.sleep(0.5)


@app.get("/api/camera/stream")
async def camera_mjpeg_stream(request: Request):
    ip, code, cam_proto, pid, drv, cam_url = await _get_active_printer_camera_info()
    if pid is None:
        raise HTTPException(status_code=400, detail="No active printer configured")
    if drv != "bambu" or (cam_url and not code):
        if not ip and not cam_url:
            raise HTTPException(status_code=400, detail="Printer IP or camera URL is not configured")
        return StreamingResponse(
            _stream_hub_mjpeg(request),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )
    if not ip or not code:
        raise HTTPException(status_code=400, detail="Printer IP address or Access Code is missing")
    return StreamingResponse(
        camera_broadcaster.stream_mjpeg(ip, code, protocol=cam_proto),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/api/camera/snapshot")
async def camera_snapshot():
    ip, code, cam_proto, pid, drv, cam_url = await _get_active_printer_camera_info()
    if pid is None:
        raise HTTPException(status_code=400, detail="No active printer configured")
    if drv != "bambu" or cam_url:
        if not ip and not cam_url:
            raise HTTPException(status_code=400, detail="Printer IP or camera URL is not configured")
        jpeg = await hub.get_camera_snapshot()
        if not jpeg and drv == "bambu" and ip and code:
            jpeg = await camera_broadcaster.get_snapshot(ip, code, timeout=10.0, protocol=cam_proto)
        if not jpeg:
            raise HTTPException(status_code=503, detail="Printer camera did not respond")
        return Response(
            content=jpeg,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store"},
        )
    if not ip or not code:
        raise HTTPException(status_code=400, detail="Printer IP address or Access Code is missing")
    jpeg = await camera_broadcaster.get_snapshot(ip, code, timeout=10.0, protocol=cam_proto)
    if not jpeg:
        raise HTTPException(status_code=503, detail="Printer camera did not respond")
    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


# --- Printer Live Controls ---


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


@app.get("/api/printer/mqtt-capabilities")
async def get_printer_mqtt_capabilities():
    """Return live Bambu Authorization Control capability matrix (ledctrl/telemetry/FTPS/camera vs MQTT writes)."""
    return {"ok": True, **hub.get_mqtt_capabilities()}


@app.post("/api/printer/mqtt-cloud-safe")
async def set_printer_mqtt_cloud_safe(payload: MqttCloudSafeRequest):
    """Switch Bambu MQTT write policy: auto (detect HMS 0500_0500_0001_0007), on (Cloud-Safe read-only + LED), or off (Developer Mode)."""
    caps = await hub.set_mqtt_cloud_safe_mode(payload.mode, clear_block=bool(payload.clear_block))
    return {"ok": True, **caps}


@app.post("/api/printer/bambu-connect-open")
async def open_file_in_bambu_connect(payload: BambuConnectOpenRequest, request: Request):
    """Validate a local SpoolPilot-managed .3mf/.gcode file and return official bambu-connect:// handoff URL
    (optionally launching Bambu Connect on the local Windows desktop via os.startfile)."""
    raw_in = str(payload.file_path or "").strip()
    if not raw_in or ".." in Path(raw_in).parts:
        raise HTTPException(status_code=400, detail="Invalid file path.")
    data_root = get_data_dir().resolve()
    cand = Path(raw_in)
    if not cand.is_absolute():
        cand = (data_root / cand).resolve()
    else:
        cand = cand.resolve()
    if not cand.is_relative_to(data_root) or not cand.is_file():
        raise HTTPException(status_code=404, detail="File not found inside SpoolPilot data directory.")
    if cand.suffix.lower() not in (".3mf", ".gcode"):
        raise HTTPException(status_code=400, detail="Only .3mf and .gcode files can be sent to Bambu Connect.")
    url = build_bambu_connect_url(cand, payload.name or cand.name)
    launched = False
    if payload.launch_local and _is_local_request(request) and hasattr(os, "startfile") and not _is_isolated_temp_runtime():
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            launched = True
        except OSError as exc:
            logger.warning("Bambu Connect local launch failed: %s", exc)
    is_local = _is_local_request(request)
    return {
        "ok": True,
        "bambu_connect_url": url if is_local else f"bambuconnect://import/{cand.name}",
        "local_file_path": str(cand) if is_local else cand.name,
        "filename": cand.name,
        "launched_local": launched,
    }


@app.post("/api/printer/light")
async def control_printer_light(payload: PrinterLightRequest):
    ok = await hub.set_chamber_light(payload.on)
    if not ok:
        raise HTTPException(status_code=503, detail="No MQTT connection to the printer")
    return {"ok": True, "chamber_light": payload.on}


@app.post("/api/printer/speed")
async def control_printer_speed(payload: PrinterSpeedRequest):
    if hub.is_mqtt_write_restricted():
        raise HTTPException(
            status_code=409,
            detail="Blocked by Bambu Authorization Control (Cloud-Safe mode active — change speed in Bambu Handy or enable LAN Developer Mode).",
        )
    ok = await hub.set_speed_level(payload.level)
    if not ok:
        raise HTTPException(status_code=400, detail="Failed to send the speed change")
    return {"ok": True, "speed_level": payload.level}


@app.post("/api/printer/action")
async def control_printer_action(payload: PrinterActionRequest):
    if hub.is_mqtt_write_restricted():
        raise HTTPException(
            status_code=409,
            detail="Blocked by Bambu Authorization Control (Cloud-Safe mode active — pause/resume/stop in Bambu Handy or enable LAN Developer Mode).",
        )
    ok = await hub.send_print_action(payload.action)
    if not ok:
        raise HTTPException(status_code=400, detail="Failed to send the control command")
    return {"ok": True}


@app.post("/api/printer/bed-cooldown-watch")
async def toggle_bed_cooldown_watch(payload: BedCooldownWatchRequest):
    return await hub.set_bed_cooldown_watch(payload.arm, active_fan=payload.active_fan)


class CoolBedNowRequest(BaseModel):
    arm: bool = True
    target_c: float | None = None

    @field_validator("target_c")
    @classmethod
    def _val_cool_target_c(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 15.0, 120.0, "target_c")


@app.post("/api/printer/cool-bed-now")
async def cool_bed_now_endpoint(payload: CoolBedNowRequest | None = None):
    arm = bool(payload.arm) if payload is not None else True
    target_c = payload.target_c if payload is not None else None
    return await hub.cool_bed_now(arm=arm, target_c=target_c)


class ClearPlateRequest(BaseModel):
    washed_pei: bool = False


@app.post("/api/printer/clear-plate")
async def clear_finished_build_plate(payload: ClearPlateRequest | None = None):
    washed = bool(payload.washed_pei) if payload is not None else False
    return await hub.acknowledge_plate_cleared(washed_pei=washed)


# --- Maintenance & Motogodziny Routes ---


@app.get("/api/maintenance")
async def get_maintenance(printer_id: int | None = None):
    conn = await get_db()
    try:
        if printer_id is not None:
            cur_p = await conn.execute("SELECT * FROM printers WHERE id = ? LIMIT 1", (int(printer_id),))
            pr = await cur_p.fetchone()
            if not pr:
                raise HTTPException(status_code=404, detail="Printer not found")
        else:
            cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 LIMIT 1")
            pr = await cur_p.fetchone()
            if not pr:
                return {"total_hours": 0.0, "offset_hours": 0.0, "runtime_hours": 0.0, "items": [], "logs": []}
        pid = int(pr["id"])
        total_h = _compute_printer_total_hours(pr)
        offset_h = round(float(pr["print_hours_offset"] or 0.0), 2)
        runtime_h = round(float(pr["runtime_seconds"] or 0.0) / 3600.0, 2)

        cur_items = await conn.execute(
            "SELECT * FROM maintenance_items WHERE printer_id = ? ORDER BY interval_hours ASC, id ASC",
            (pid,),
        )
        items = [_serialize_maintenance_item(r, total_h) for r in await cur_items.fetchall()]

        cur_logs = await conn.execute(
            "SELECT * FROM maintenance_logs WHERE printer_id = ? ORDER BY performed_at DESC, id DESC LIMIT 60",
            (pid,),
        )
        logs = [dict(r) for r in await cur_logs.fetchall()]
        return {
            "printer_id": pid,
            "total_hours": total_h,
            "offset_hours": offset_h,
            "runtime_hours": runtime_h,
            "items": items,
            "logs": logs,
        }
    finally:
        await conn.close()


@app.post("/api/maintenance/{item_id}/perform")
async def perform_maintenance_item(item_id: int, payload: MaintenancePerformRequest):
    conn = await get_db()
    try:
        cur_i = await conn.execute("SELECT * FROM maintenance_items WHERE id = ?", (item_id,))
        item = await cur_i.fetchone()
        if not item:
            raise HTTPException(status_code=404, detail="Maintenance task not found")

        cur_p = await conn.execute("SELECT * FROM printers WHERE id = ?", (item["printer_id"],))
        pr = await cur_p.fetchone()
        total_h = _compute_printer_total_hours(pr)
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        await conn.execute(
            """
            UPDATE maintenance_items
            SET last_performed_at = ?, last_performed_hours = ?
            WHERE id = ?
            """,
            (now_iso, total_h, item_id),
        )
        await conn.execute(
            """
            INSERT INTO maintenance_logs (maintenance_item_id, printer_id, item_name, performed_at, hours_at_maintenance, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (item_id, item["printer_id"], item["name"], now_iso, total_h, (payload.notes or "").strip() or None),
        )
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True, "hours_at_maintenance": total_h}
    finally:
        await conn.close()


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


@app.post("/api/maintenance")
async def create_maintenance_item(payload: MaintenanceCreateRequest):
    conn = await get_db()
    try:
        if payload.printer_id is not None:
            cur_p = await conn.execute("SELECT * FROM printers WHERE id = ? LIMIT 1", (int(payload.printer_id),))
        else:
            cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        if not pr:
            raise HTTPException(status_code=400, detail="No printer configured")
        total_h = _compute_printer_total_hours(pr)
        cur_ins = await conn.execute(
            """
            INSERT INTO maintenance_items (printer_id, name, description, interval_hours, icon, enabled, last_performed_hours)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (int(pr["id"]), payload.name.strip(), payload.description.strip(), max(1.0, payload.interval_hours), payload.icon or "🔧", total_h),
        )
        new_id = int(cur_ins.lastrowid or 0)
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "id": new_id}


@app.patch("/api/maintenance/{item_id}")
async def update_maintenance_item(item_id: int, payload: MaintenanceUpdateRequest):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM maintenance_items WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Maintenance item not found")
        new_name = payload.name.strip() if (payload.name and payload.name.strip()) else row["name"]
        new_desc = payload.description.strip() if payload.description is not None else row["description"]
        new_int = max(1.0, float(payload.interval_hours)) if payload.interval_hours is not None else float(row["interval_hours"])
        new_icon = payload.icon.strip() if (payload.icon and payload.icon.strip()) else row["icon"]
        new_en = (1 if payload.enabled else 0) if payload.enabled is not None else int(row["enabled"])
        await conn.execute(
            """
            UPDATE maintenance_items
            SET name = ?, description = ?, interval_hours = ?, icon = ?, enabled = ?
            WHERE id = ?
            """,
            (new_name, new_desc, new_int, new_icon, new_en, item_id),
        )
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "id": item_id, "interval_hours": new_int}


@app.delete("/api/maintenance/{item_id}")
async def delete_maintenance_item(item_id: int):
    conn = await get_db()
    try:
        await conn.execute("DELETE FROM maintenance_items WHERE id = ?", (item_id,))
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True}


@app.patch("/api/printer/hours-offset")
async def update_hours_offset(payload: PrinterHoursOffsetRequest):
    conn = await get_db()
    try:
        if payload.printer_id is not None:
            cur = await conn.execute(
                "UPDATE printers SET print_hours_offset = ?, updated_at = datetime('now') WHERE id = ?",
                (max(0.0, payload.print_hours_offset), int(payload.printer_id)),
            )
            if (cur.rowcount or 0) == 0:
                raise HTTPException(status_code=404, detail="Printer not found")
        else:
            await conn.execute(
                "UPDATE printers SET print_hours_offset = ?, updated_at = datetime('now') WHERE is_active = 1",
                (max(0.0, payload.print_hours_offset),),
            )
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True}
    finally:
        await conn.close()


# --- Analytics & Finance Charts Route ---


@app.get("/api/analytics")
async def get_analytics(days: int = Query(0, ge=0, le=3650)):
    conn = await get_db()
    try:
        spools_lookup = await _load_spools_lookup(conn)
        period_clause = ""
        period_params: tuple[Any, ...] = ()
        if days > 0:
            period_clause = " AND COALESCE(completed_at, started_at, created_at) >= datetime('now', ?)"
            period_params = (f"-{int(days)} days",)

        ul_join_clause = " AND ul.created_at >= datetime('now', ?)" if days > 0 else ""
        cur_sp = await conn.execute(
            f"""
            SELECT s.id, s.brand, s.material, s.subtype, s.color_name, s.rgba,
                   ROUND(COALESCE(s.weight_used, 0.0), 1) AS grams_used,
                   ROUND(COALESCE(SUM(ul.grams_used), 0.0), 1) AS logged_grams_used,
                   ROUND(COALESCE(SUM(ul.cost_pln), 0), 2) AS cost_pln,
                   COUNT(ul.id) AS prints_count
            FROM spools s
            LEFT JOIN spool_usage_logs ul ON ul.spool_id = s.id{ul_join_clause}
            GROUP BY s.id
            ORDER BY {"logged_grams_used DESC, grams_used DESC" if days > 0 else "grams_used DESC"}
            """,
            period_params,
        )
        by_spool = [
            {**dict(r), "hex": hex6(r["rgba"]), "filament_label": format_spool_filament_label(r)}
            for r in await cur_sp.fetchall()
        ]

        # Last 14 days daily grams & count. Timestamps are stored in UTC; group by the user's LOCAL calendar day/month,
        # otherwise a print finished at 00:30 local time is counted on the previous day (or month).
        daily_win = 13 if days == 0 else max(6, min(29, int(days) - 1))
        cur_daily = await conn.execute(
            """
            SELECT substr(COALESCE(datetime(COALESCE(completed_at, started_at, created_at), 'localtime'), COALESCE(completed_at, started_at, created_at)), 1, 10) AS day,
                   ROUND(COALESCE(SUM(COALESCE(filament_grams, 0)), 0), 1) AS grams,
                   ROUND(COALESCE(SUM(COALESCE(cost_pln, 0)), 0), 2) AS filament_pln,
                   ROUND(COALESCE(SUM(COALESCE(energy_cost_pln, 0)), 0), 2) AS energy_pln,
                   COUNT(*) AS prints_count
            FROM prints
            WHERE status NOT IN ('printing', 'finalizing')
              AND substr(COALESCE(datetime(COALESCE(completed_at, started_at, created_at), 'localtime'), COALESCE(completed_at, started_at, created_at)), 1, 10) >= date('now', 'localtime', ?)
            GROUP BY day
            ORDER BY day ASC
            """,
            (f"-{daily_win} days",),
        )
        daily_14d = [dict(r) for r in await cur_daily.fetchall()]

        # Monthly summary
        cur_mon = await conn.execute(
            """
            SELECT substr(COALESCE(datetime(COALESCE(completed_at, started_at, created_at), 'localtime'), COALESCE(completed_at, started_at, created_at)), 1, 7) AS month,
                   COUNT(*) AS prints_count,
                   ROUND(COALESCE(SUM(COALESCE(filament_grams, 0)), 0), 1) AS grams,
                   ROUND(COALESCE(SUM(COALESCE(cost_pln, 0)), 0), 2) AS filament_pln,
                   ROUND(COALESCE(SUM(COALESCE(energy_cost_pln, 0)), 0), 2) AS energy_pln,
                   ROUND(COALESCE(SUM(COALESCE(energy_kwh, 0)), 0), 2) AS energy_kwh,
                   ROUND(COALESCE(SUM(COALESCE(duration_seconds, 0)), 0) / 3600.0, 1) AS hours
            FROM prints
            WHERE status NOT IN ('printing', 'finalizing')
            GROUP BY month
            ORDER BY month DESC
            LIMIT 12
            """
        )
        monthly = [dict(r) for r in await cur_mon.fetchall()]

        cur_tot = await conn.execute(
            f"""
            SELECT COUNT(*) AS total_finished,
                   SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS ok_cnt,
                   SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS fail_cnt,
                   SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancel_cnt,
                   ROUND(SUM(COALESCE(filament_grams, 0)), 1) AS total_grams,
                   ROUND(SUM(COALESCE(duration_seconds, 0)) / 3600.0, 2) AS total_hours,
                   ROUND(AVG(CASE WHEN filament_grams > 0 THEN filament_grams END), 1) AS avg_grams,
                   ROUND(AVG(CASE WHEN duration_seconds > 0 THEN duration_seconds END) / 60.0, 0) AS avg_minutes,
                   ROUND(SUM(COALESCE(cost_pln, 0)), 2) AS fil_pln,
                   ROUND(SUM(COALESCE(energy_cost_pln, 0)), 2) AS en_pln,
                   ROUND(SUM(COALESCE(energy_kwh, 0)), 2) AS en_kwh
            FROM prints
            WHERE status NOT IN ('printing', 'finalizing')
              {period_clause}
            """,
            period_params,
        )
        tot = await cur_tot.fetchone()
        fin = int(tot["total_finished"] or 0)
        ok_cnt = int(tot["ok_cnt"] or 0)
        fail_cnt = int(tot["fail_cnt"] or 0)
        cancel_cnt = int(tot["cancel_cnt"] or 0)
        total_grams = float(tot["total_grams"] or 0.0)
        total_hours = float(tot["total_hours"] or 0.0)
        fil_pln = float(tot["fil_pln"] or 0.0)
        en_pln = float(tot["en_pln"] or 0.0)
        comb_pln = round(fil_pln + en_pln, 2)
        success_rate = round((ok_cnt / fin) * 100.0, 1) if fin > 0 else 100.0

        # Deep print analytics (by_color with full PLA Matte Ash Gray label, weekday/hour rhythm, streaks, records)
        cur_all_p = await conn.execute(
            """
            SELECT id, title, status, filament_grams, filament_type, filament_color,
                   cost_pln, energy_cost_pln, duration_seconds, slot_breakdown_json,
                   COALESCE(completed_at, started_at, created_at) AS ts
            FROM prints
            WHERE status NOT IN ('printing', 'finalizing')
            ORDER BY COALESCE(completed_at, started_at, created_at) DESC
            LIMIT 2000
            """
        )
        all_rows = await cur_all_p.fetchall()
        now_utc = datetime.now(timezone.utc)
        cutoff_dt = (now_utc - timedelta(days=days)) if days > 0 else None
        prev_cutoff_dt = (now_utc - timedelta(days=days * 2)) if days > 0 else None

        by_color_map: dict[str, dict[str, Any]] = {}
        by_material_map: dict[str, dict[str, Any]] = {}
        by_weekday = [0, 0, 0, 0, 0, 0, 0]
        by_weekday_grams = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        by_hour_blocks = [0, 0, 0, 0]  # 0-6, 6-12, 12-18, 18-24
        heatmap_7x4 = [[0, 0, 0, 0] for _ in range(7)]
        heatmap_7x4_grams = [[0.0, 0.0, 0.0, 0.0] for _ in range(7)]
        active_days_set: set[str] = set()
        all_days_ordinals: set[int] = set()
        longest_rec: dict[str, Any] | None = None
        heaviest_rec: dict[str, Any] | None = None
        costliest_rec: dict[str, Any] | None = None
        fastest_rec: dict[str, Any] | None = None
        economical_rec: dict[str, Any] | None = None
        title_counts: dict[str, dict[str, Any]] = {}
        prev_grams = 0.0
        earliest_in_period: datetime | None = None
        dt_30d = now_utc - timedelta(days=30)
        dt_60d = now_utc - timedelta(days=60)
        cur_30d_grams = 0.0
        prev_30d_grams = 0.0
        cur_30d_prints = 0
        prev_30d_prints = 0
        cur_30d_cost_pln = 0.0
        prev_30d_cost_pln = 0.0
        cur_30d_hours = 0.0
        prev_30d_hours = 0.0

        # Build canonical color-bucket matcher so bare/hex-only historical entries (e.g. "PETG", "PETG (#000000)",
        # "PLA (#000000)") automatically merge into the matching spool ("PETG Basic Black", "PLA Basic Black", etc.)
        # instead of fragmenting "Most Used Colors" into duplicate rows.
        def _norm_hex6(raw_hx: Any) -> str:
            s = str(raw_hx or "").strip().lstrip("#").upper()
            if len(s) == 8 and all(c in "0123456789ABCDEF" for c in s):
                s = s[:6]
            if len(s) == 3 and all(c in "0123456789ABCDEF" for c in s):
                s = "".join(c * 2 for c in s)
            if len(s) == 6 and all(c in "0123456789ABCDEF" for c in s):
                return f"#{s}"
            return ""

        def _hex_rgb(hx6: str) -> tuple[int, int, int] | None:
            if not hx6 or len(hx6) != 7 or not hx6.startswith("#"):
                return None
            try:
                return (int(hx6[1:3], 16), int(hx6[3:5], 16), int(hx6[5:7], 16))
            except ValueError:
                return None

        def _rgb_dist(h1: str, h2: str) -> float:
            c1, c2 = _hex_rgb(h1), _hex_rgb(h2)
            if c1 is None or c2 is None:
                return 999.0
            return ((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2) ** 0.5

        def _base_mat(raw_m: Any) -> str:
            s = re.sub(r"\s*\(#?[0-9A-Fa-f]{3,8}\)\s*", " ", str(raw_m or "")).strip()
            tok = re.split(r"[\s\-_/]+", s)[0].upper() if s else ""
            return tok or "PLA"

        _GENERIC_SUBTYPES = {"BASIC", "MATTE", "SILK", "HF", "CF", "GF", "PRO", "PLUS", "PLA+", "TOUGH", "SPARKLE", "METAL", "MARBLE", "WOOD", "GLOW", "AERO", "SUPPORT", "TRANSPARENT", "TRANSLUCENT"}

        def _is_generic_color_label(lbl_str: str, mat_base: str) -> bool:
            s = re.sub(r"\s*\(#?[0-9A-Fa-f]{3,8}\)\s*", " ", lbl_str or "").strip()
            s = re.sub(r"#?[0-9A-Fa-f]{6,8}\b", "", s).strip(" -–—:/()")
            if not s or s == "?":
                return True
            toks = [t.upper() for t in re.split(r"[\s\-_/]+", s) if t]
            if not toks:
                return True
            if len(toks) == 1 and (toks[0] == mat_base or toks[0] in ("PLA", "PETG", "ABS", "ASA", "TPU", "PC", "PA", "PA6", "PA12", "PVA", "HIPS", "PCTG", "PET")):
                return True
            if len(toks) == 2 and toks[0] == mat_base and toks[1] in _GENERIC_SUBTYPES:
                return True
            return False

        def _default_color_for_hex(hx6: str) -> str:
            rgb = _hex_rgb(hx6)
            if rgb is None:
                return ""
            r, g, b = rgb
            mx, mn = max(r, g, b), min(r, g, b)
            if mx <= 42:
                return "Basic Black"
            if mn >= 232:
                return "Basic White"
            if (mx - mn) <= 18 and 95 <= mx <= 195:
                return "Basic Gray"
            return ""

        # Collect inventory spool candidates for generic label resolution
        spool_color_cands: list[dict[str, Any]] = []
        for sp_row in spools_lookup.values():
            sp_lbl = format_spool_filament_label(sp_row)
            sp_mat = _base_mat(sp_row.get("material"))
            sp_hx = _norm_hex6(sp_row.get("hex") or sp_row.get("rgba"))
            if sp_lbl and sp_hx and not _is_generic_color_label(sp_lbl, sp_mat):
                spool_color_cands.append(
                    {
                        "name": sp_lbl,
                        "mat": sp_mat,
                        "hex": sp_hx,
                        "archived": bool(sp_row.get("archived")),
                        "is_basic": "basic" in str(sp_row.get("subtype") or sp_lbl).lower(),
                        "used_g": float(sp_row.get("weight_used") or 0.0),
                    }
                )

        raw_color_items: list[dict[str, Any]] = []
        named_history_cands: list[dict[str, Any]] = []
        ts_cache: dict[str, tuple[datetime, datetime] | None] = {}

        for pr_row in all_rows:
            ts_raw = pr_row["ts"]
            if ts_raw:
                ts_s = str(ts_raw)
                cached_ts = ts_cache.get(ts_s)
                if cached_ts is None and ts_s not in ts_cache:
                    dt_parsed = parse_iso(ts_s)
                    cached_ts = (dt_parsed, dt_parsed.astimezone()) if dt_parsed is not None else None
                    ts_cache[ts_s] = cached_ts
                if cached_ts is not None:
                    dt_p, local_dt = cached_ts
                    all_days_ordinals.add(local_dt.date().toordinal())
                else:
                    dt_p = None
                    local_dt = None
            else:
                dt_p = None
                local_dt = None

            g_val = float(pr_row["filament_grams"] or 0.0)
            dur_s_all = int(pr_row["duration_seconds"] or 0)
            tot_c_all = round(float(pr_row["cost_pln"] or 0.0) + float(pr_row["energy_cost_pln"] or 0.0), 2)
            if dt_p is not None:
                if dt_p >= dt_30d:
                    cur_30d_grams += g_val
                    cur_30d_prints += 1
                    cur_30d_cost_pln += tot_c_all
                    cur_30d_hours += dur_s_all / 3600.0
                elif dt_p >= dt_60d:
                    prev_30d_grams += g_val
                    prev_30d_prints += 1
                    prev_30d_cost_pln += tot_c_all
                    prev_30d_hours += dur_s_all / 3600.0

            if cutoff_dt is not None and (dt_p is None or dt_p < cutoff_dt):
                if dt_p is not None and prev_cutoff_dt is not None and dt_p >= prev_cutoff_dt:
                    prev_grams += g_val
                continue

            if dt_p is not None and (earliest_in_period is None or dt_p < earliest_in_period):
                earliest_in_period = dt_p

            if local_dt is not None:
                wd = local_dt.weekday()
                hb = min(3, local_dt.hour // 6)
                by_weekday[wd] += 1
                by_weekday_grams[wd] = round(by_weekday_grams[wd] + g_val, 1)
                by_hour_blocks[hb] += 1
                heatmap_7x4[wd][hb] += 1
                heatmap_7x4_grams[wd][hb] = round(heatmap_7x4_grams[wd][hb] + g_val, 1)
                active_days_set.add(local_dt.strftime("%Y-%m-%d"))

            dur_s = dur_s_all
            tot_c = tot_c_all
            p_title = str(pr_row["title"] or "").strip() or f"#{pr_row['id']}"
            if dur_s > 0 and (longest_rec is None or dur_s > longest_rec["duration_seconds"]):
                longest_rec = {"id": int(pr_row["id"]), "title": p_title, "duration_seconds": dur_s}
            if g_val > 0 and (heaviest_rec is None or g_val > heaviest_rec["grams"]):
                heaviest_rec = {"id": int(pr_row["id"]), "title": p_title, "grams": round(g_val, 1)}
            if tot_c > 0 and (costliest_rec is None or tot_c > costliest_rec["total_cost_pln"]):
                costliest_rec = {"id": int(pr_row["id"]), "title": p_title, "total_cost_pln": tot_c}
            if dur_s >= 600 and g_val >= 5.0 and str(pr_row["status"] or "").lower() == "completed":
                gph = round(g_val / (dur_s / 3600.0), 1)
                if fastest_rec is None or gph > fastest_rec["grams_per_hour"]:
                    fastest_rec = {
                        "id": int(pr_row["id"]),
                        "title": p_title,
                        "grams_per_hour": gph,
                        "grams": round(g_val, 1),
                        "duration_seconds": dur_s,
                    }
            if g_val >= 10.0 and tot_c > 0 and str(pr_row["status"] or "").lower() == "completed":
                cpg = round(tot_c / g_val, 4)
                if economical_rec is None or cpg < economical_rec["cost_per_gram_pln"]:
                    economical_rec = {
                        "id": int(pr_row["id"]),
                        "title": p_title,
                        "cost_per_gram_pln": round(cpg, 3),
                        "grams": round(g_val, 1),
                        "total_cost_pln": tot_c,
                    }

            norm_t = re.sub(r"\s+", " ", p_title).strip()
            tk = norm_t.lower()
            tc = title_counts.setdefault(tk, {"title": norm_t, "count": 0, "grams": 0.0})
            tc["count"] += 1
            tc["grams"] = round(tc["grams"] + g_val, 1)

            raw_bd_list = _json_or(pr_row["slot_breakdown_json"], [])
            if not isinstance(raw_bd_list, list):
                raw_bd_list = []
            bd_list = [
                _enrich_breakdown_entry(b, spools_lookup, infer_hex_color_names=False)
                for b in raw_bd_list
                if isinstance(b, dict) and float(b.get("grams") or 0) > 0
            ]
            is_ok_print = str(pr_row["status"] or "").lower() == "completed"
            mats_in_print: set[str] = set()
            if bd_list:
                for b in bd_list:
                    bg = float(b.get("grams") or 0.0)
                    bc = float(b.get("cost_pln") or 0.0)
                    lbl_raw = str(b.get("filament_label") or b.get("spool_name") or b.get("filament_type") or b.get("material") or pr_row["filament_type"] or "PLA").strip()
                    lbl_raw = re.sub(r"^Bambu Lab\s+", "", lbl_raw, flags=re.IGNORECASE).strip()
                    m_hx = re.search(r"#([0-9A-Fa-f]{6,8})\b", lbl_raw)
                    hx = _norm_hex6(b.get("color") or (m_hx.group(1) if m_hx else "") or pr_row["filament_color"]) or hex6(b.get("color") or pr_row["filament_color"] or "#00AE42")
                    m_name = _base_mat(b.get("filament_type") or b.get("material") or pr_row["filament_type"] or "PLA")
                    raw_color_items.append({"lbl": lbl_raw, "mat": m_name, "hex": hx, "grams": bg, "cost": bc, "has_spool": b.get("spool_id") is not None})
                    if not _is_generic_color_label(lbl_raw, m_name):
                        named_history_cands.append({"name": lbl_raw, "mat": m_name, "hex": hx, "is_basic": "basic" in lbl_raw.lower(), "grams": bg})

                    me = by_material_map.setdefault(
                        m_name,
                        {"material": m_name, "count": 0, "completed_count": 0, "grams": 0.0, "cost_pln": 0.0},
                    )
                    me["grams"] = round(me["grams"] + bg, 1)
                    me["cost_pln"] = round(me["cost_pln"] + bc, 2)
                    mats_in_print.add(m_name)
            elif g_val > 0:
                m_name = _base_mat(pr_row["filament_type"] or "PLA")
                hx = _norm_hex6(pr_row["filament_color"]) or hex6(pr_row["filament_color"] or "#00AE42")
                raw_color_items.append({"lbl": m_name, "mat": m_name, "hex": hx, "grams": g_val, "cost": float(pr_row["cost_pln"] or 0.0), "has_spool": False})

                me = by_material_map.setdefault(
                    m_name,
                    {"material": m_name, "count": 0, "completed_count": 0, "grams": 0.0, "cost_pln": 0.0},
                )
                me["grams"] = round(me["grams"] + g_val, 1)
                me["cost_pln"] = round(me["cost_pln"] + float(pr_row["cost_pln"] or 0.0), 2)
                mats_in_print.add(m_name)
            for m_seen in mats_in_print:
                by_material_map[m_seen]["count"] += 1
                if is_ok_print:
                    by_material_map[m_seen]["completed_count"] += 1

        # Aggregate named history candidates by canonical name
        hist_named_agg: dict[str, dict[str, Any]] = {}
        for nc in named_history_cands:
            nk = nc["name"].lower()
            cur_h = hist_named_agg.setdefault(nk, {**nc, "grams": 0.0})
            cur_h["grams"] += nc["grams"]
        hist_cands_list = list(hist_named_agg.values())

        color_res_cache: dict[tuple[str, str, str], tuple[str, str]] = {}

        def _resolve_color_label(item: dict[str, Any]) -> tuple[str, str]:
            lbl = item["lbl"]
            mat = item["mat"]
            hx = item["hex"]
            ck_res = (lbl, mat, hx)
            cached_res = color_res_cache.get(ck_res)
            if cached_res is not None:
                return cached_res
            if _is_generic_color_label(lbl, mat):
                # 1. Best matching spool in user's inventory (same base material, RGB dist <= 45; Basic preferred on tie)
                best_sp = None
                best_sp_score: tuple[float, int, int, float] | None = None
                for sc in spool_color_cands:
                    if sc["mat"] != mat:
                        continue
                    dist = _rgb_dist(hx, sc["hex"])
                    if dist > 45.0:
                        continue
                    score = (0.0 if dist <= 12.0 else dist, 1 if sc["archived"] else 0, 0 if sc["is_basic"] else 1, -sc["used_g"])
                    if best_sp_score is None or score < best_sp_score:
                        best_sp_score = score
                        best_sp = sc
                if best_sp is not None:
                    res_pair = (best_sp["name"], best_sp["hex"])
                    color_res_cache[ck_res] = res_pair
                    return res_pair
                # 2. Best matching named filament already present in print history
                best_h = None
                best_h_score: tuple[float, int, float] | None = None
                for hc in hist_cands_list:
                    if hc["mat"] != mat:
                        continue
                    dist = _rgb_dist(hx, hc["hex"])
                    if dist > 45.0:
                        continue
                    score_h = (0.0 if dist <= 12.0 else dist, 0 if hc["is_basic"] else 1, -hc["grams"])
                    if best_h_score is None or score_h < best_h_score:
                        best_h_score = score_h
                        best_h = hc
                if best_h is not None:
                    res_pair = (best_h["name"], best_h["hex"])
                    color_res_cache[ck_res] = res_pair
                    return res_pair
                # 3. Clean standard colour fallback (e.g. #000000 -> "PLA Basic Black", #FFFFFF -> "PLA Basic White")
                def_col = _default_color_for_hex(hx)
                if def_col:
                    res_pair = (f"{mat} {def_col}", hx)
                    color_res_cache[ck_res] = res_pair
                    return res_pair
                res_pair = (mat, hx)
                color_res_cache[ck_res] = res_pair
                return res_pair
            # Strip trailing raw hex tag if a real name is already present
            clean_lbl = re.sub(r"\s*\(#?[0-9A-Fa-f]{6,8}\)\s*$", "", lbl).strip() or mat
            res_pair = (clean_lbl, hx)
            color_res_cache[ck_res] = res_pair
            return res_pair

        for item in raw_color_items:
            canon_lbl, canon_hx = _resolve_color_label(item)
            ckey = canon_lbl.lower()
            ce = by_color_map.setdefault(
                ckey,
                {"name": canon_lbl, "hex": canon_hx, "grams": 0.0, "cost_pln": 0.0, "prints_count": 0},
            )
            ce["grams"] = round(ce["grams"] + item["grams"], 1)
            ce["cost_pln"] = round(ce["cost_pln"] + item["cost"], 2)
            ce["prints_count"] += 1

        by_material = []
        for me in sorted(by_material_map.values(), key=lambda x: -x["grams"]):
            cnt_m = int(me["count"] or 0)
            okc_m = int(me["completed_count"] or 0)
            me["success_rate_pct"] = round((okc_m / cnt_m) * 100.0, 1) if cnt_m > 0 else 100.0
            by_material.append(me)

        by_color = sorted(by_color_map.values(), key=lambda x: -x["grams"])[:12]
        top_repeated = sorted(
            [v for v in title_counts.values() if v["count"] >= 2],
            key=lambda x: (-x["count"], -x["grams"]),
        )[:5]

        # Streaks across all history
        sorted_ords = sorted(all_days_ordinals)
        best_streak = 0
        run_streak = 0
        prev_ord: int | None = None
        for od in sorted_ords:
            run_streak = (run_streak + 1) if (prev_ord is not None and od == prev_ord + 1) else 1
            if run_streak > best_streak:
                best_streak = run_streak
            prev_ord = od
        today_ord = datetime.now().date().toordinal()
        cur_ord = today_ord if today_ord in all_days_ordinals else ((today_ord - 1) if (today_ord - 1) in all_days_ordinals else None)
        cur_streak = 0
        while cur_ord is not None and cur_ord in all_days_ordinals:
            cur_streak += 1
            cur_ord -= 1

        span_days = float(days) if days > 0 else (
            max(1.0, (now_utc - earliest_in_period).total_seconds() / 86400.0) if earliest_in_period else 1.0
        )
        grams_per_week = round((total_grams / span_days) * 7.0, 1) if total_grams > 0 else 0.0
        trend_pct = (
            int(round(((total_grams - prev_grams) / prev_grams) * 100.0))
            if (days > 0 and prev_grams > 0.5)
            else None
        )

        all_spools_an, _, settings_an, shopping_list_an = await _load_serialized_spools(
            conn, include_archived=True, return_shopping_list=True
        )
        active_sp_an = [s for s in all_spools_an if not s.get("archived")]
        waste = await _compute_waste_summary(conn, days=days)
        low_thr_an = _float_set(settings_an, "low_spool_threshold_g", 100.0)
        def_cost_an = _float_set(settings_an, "default_cost_per_kg", 60.0)
        stock_g_tot = round(sum(float(s.get("remaining_g") or 0.0) for s in active_sp_an), 1)
        def _spool_unit_cost(sp_d: dict[str, Any]) -> float:
            if sp_d.get("effective_cost_per_kg") is not None:
                return float(sp_d["effective_cost_per_kg"])
            if sp_d.get("cost_per_kg") is not None:
                return float(sp_d["cost_per_kg"])
            return def_cost_an

        stock_val_tot = round(
            sum((float(s.get("remaining_g") or 0.0) / 1000.0) * _spool_unit_cost(s) for s in active_sp_an),
            2,
        )
        low_cnt_an = sum(1 for s in active_sp_an if float(s.get("remaining_g") or 0.0) < low_thr_an)
        wet_cnt_an = sum(1 for s in active_sp_an if (s.get("drying") or {}).get("needs_drying"))
        refill_cnt_an = sum(1 for s in active_sp_an if s.get("is_refill"))
        runway_weeks = round(stock_g_tot / grams_per_week, 1) if grams_per_week >= 1.0 else None

        dry_where = " WHERE dried_at >= datetime('now', ?)" if days > 0 else ""
        cur_dry_st = await conn.execute(
            f"SELECT COUNT(*) AS cnt, ROUND(COALESCE(SUM(duration_hours), 0), 1) AS hrs, MAX(dried_at) AS last_at FROM spool_drying_logs{dry_where}",
            period_params,
        )
        dry_st_row = await cur_dry_st.fetchone()

        # Brand leaderboard & Inventory valuation
        by_spool_period_map = {int(bs["id"]): bs for bs in by_spool}
        brand_map: dict[str, dict[str, Any]] = {}
        cheapest_sp: dict[str, Any] | None = None
        priciest_sp: dict[str, Any] | None = None
        for sp_d in all_spools_an:
            bname = (str(sp_d.get("brand") or "").strip() or "Generic")
            bk = bname.lower()
            uc = _spool_unit_cost(sp_d)
            is_arch = bool(sp_d.get("archived"))
            rem_g = float(sp_d.get("remaining_g") or 0.0) if not is_arch else 0.0
            sp_bs = by_spool_period_map.get(int(sp_d["id"])) or {}
            used_g_val = float(sp_bs.get("logged_grams_used") if days > 0 else (sp_d.get("weight_used") or 0.0))
            be = brand_map.setdefault(
                bk,
                {
                    "brand": bname,
                    "spools_count": 0,
                    "active_spools": 0,
                    "total_used_g": 0.0,
                    "remaining_g": 0.0,
                    "stock_value_pln": 0.0,
                    "_cost_sum": 0.0,
                },
            )
            be["spools_count"] += 1
            if not is_arch:
                be["active_spools"] += 1
                be["remaining_g"] = round(be["remaining_g"] + rem_g, 1)
                be["stock_value_pln"] = round(be["stock_value_pln"] + (rem_g / 1000.0) * uc, 2)
                sp_label = f"{bname} {format_spool_filament_label(sp_d)}".strip()
                if cheapest_sp is None or uc < cheapest_sp["cost_per_kg"]:
                    cheapest_sp = {"id": int(sp_d["id"]), "label": sp_label, "cost_per_kg": round(uc, 2)}
                if priciest_sp is None or uc > priciest_sp["cost_per_kg"]:
                    priciest_sp = {"id": int(sp_d["id"]), "label": sp_label, "cost_per_kg": round(uc, 2)}
            be["total_used_g"] = round(be["total_used_g"] + used_g_val, 1)
            be["_cost_sum"] += uc

        by_brand = []
        for be in sorted(brand_map.values(), key=lambda x: (-x["total_used_g"], -x["remaining_g"])):
            cnt_b = max(1, int(be["spools_count"]))
            by_brand.append(
                {
                    "brand": be["brand"],
                    "spools_count": be["spools_count"],
                    "active_spools": be["active_spools"],
                    "total_used_g": be["total_used_g"],
                    "remaining_g": be["remaining_g"],
                    "stock_value_pln": be["stock_value_pln"],
                    "avg_cost_per_kg": round(be["_cost_sum"] / cnt_b, 2),
                }
            )

        purchased_val_tot = round(
            sum((float(s.get("label_weight") or 1000.0) / 1000.0) * _spool_unit_cost(s) for s in all_spools_an),
            2,
        )
        consumed_val_tot = round(
            sum((float(s.get("weight_used") or 0.0) / 1000.0) * _spool_unit_cost(s) for s in all_spools_an),
            2,
        )
        archived_cnt_an = sum(1 for s in all_spools_an if s.get("archived"))
        reusable_empty_cnt = sum(
            1 for s in all_spools_an if s.get("archived") and not s.get("is_refill")
        ) + _int_set(settings_an, "extra_reusable_spools", 0)
        avg_price_kg_an = (
            round(sum(_spool_unit_cost(s) for s in active_sp_an) / len(active_sp_an), 2)
            if active_sp_an
            else round(def_cost_an, 2)
        )

        # Efficiency & Tariff savings
        day_rate_kwh = _float_set(settings_an, "energy_cost_per_kwh", 1.15)
        night_rate_kwh = _float_set(settings_an, "energy_night_rate_kwh", 0.75)
        en_kwh_tot = float(tot["en_kwh"] or 0.0)
        hb_tot = sum(by_hour_blocks)
        night_share_pct = round((by_hour_blocks[0] / hb_tot) * 100.0, 1) if hb_tot > 0 else 0.0
        day_share_ratio = max(0.0, 1.0 - (by_hour_blocks[0] / hb_tot)) if hb_tot > 0 else 0.75
        est_night_savings = round(max(0.0, en_kwh_tot * day_share_ratio * max(0.0, day_rate_kwh - night_rate_kwh)), 2)
        duty_cycle_pct = (
            round(min(100.0, (total_hours / max(24.0, span_days * 24.0)) * 100.0), 1)
            if total_hours > 0.01
            else 0.0
        )

        def _delta_pct(cur_v: float, prev_v: float) -> float | None:
            if prev_v <= 0.01:
                return None
            return round(((cur_v - prev_v) / prev_v) * 100.0, 1)

        # Business ROI summary
        printer_cost_an = _float_set(settings_an, "printer_purchase_price_pln", 899.0)
        cur_ord_an = await conn.execute(
            """
            SELECT COUNT(*) AS cnt,
                   COALESCE(SUM(price_charged_pln), 0) AS rev,
                   COALESCE(SUM(profit_pln), 0) AS prof,
                   COALESCE(SUM(CASE WHEN status IN ('rozliczone', 'oplacone') THEN profit_pln ELSE 0 END), 0) AS paid_prof
            FROM client_orders
            """
        )
        ord_st = await cur_ord_an.fetchone()
        ord_prof = round(float(ord_st["prof"] or 0.0), 2) if ord_st else 0.0
        payoff_pct = round(max(0.0, min(999.0, (ord_prof / max(1.0, printer_cost_an)) * 100.0)), 1)

        return {
            "period_days": days,
            "by_material": by_material,
            "by_color": by_color,
            "by_spool": by_spool,
            "by_brand": by_brand,
            "by_weekday": by_weekday,
            "by_weekday_grams": by_weekday_grams,
            "by_hour_blocks": by_hour_blocks,
            "heatmap_7x4": heatmap_7x4,
            "heatmap_7x4_grams": heatmap_7x4_grams,
            "streaks": {
                "current_days": cur_streak,
                "best_days": best_streak,
                "active_days": len(active_days_set),
                "grams_per_week": grams_per_week,
                "trend_pct": trend_pct,
            },
            "mom_comparison": {
                "cur_30d_grams": round(cur_30d_grams, 1),
                "prev_30d_grams": round(prev_30d_grams, 1),
                "grams_delta_pct": _delta_pct(cur_30d_grams, prev_30d_grams),
                "cur_30d_prints": cur_30d_prints,
                "prev_30d_prints": prev_30d_prints,
                "prints_delta_pct": _delta_pct(float(cur_30d_prints), float(prev_30d_prints)),
                "cur_30d_cost_pln": round(cur_30d_cost_pln, 2),
                "prev_30d_cost_pln": round(prev_30d_cost_pln, 2),
                "cost_delta_pct": _delta_pct(cur_30d_cost_pln, prev_30d_cost_pln),
                "cur_30d_hours": round(cur_30d_hours, 1),
                "prev_30d_hours": round(prev_30d_hours, 1),
                "hours_delta_pct": _delta_pct(cur_30d_hours, prev_30d_hours),
            },
            "efficiency": {
                "cost_per_gram_pln": round(comb_pln / total_grams, 3) if total_grams > 0.5 else 0.0,
                "cost_per_hour_pln": round(comb_pln / total_hours, 2) if total_hours > 0.05 else 0.0,
                "avg_cost_per_print_pln": round(comb_pln / fin, 2) if fin > 0 else 0.0,
                "grams_per_hour_avg": round(total_grams / total_hours, 1) if total_hours > 0.05 else 0.0,
                "duty_cycle_pct": duty_cycle_pct,
                "fil_share_pct": round((fil_pln / comb_pln) * 100.0, 1) if comb_pln > 0.01 else 100.0,
                "energy_share_pct": round((en_pln / comb_pln) * 100.0, 1) if comb_pln > 0.01 else 0.0,
                "night_prints_share_pct": night_share_pct,
                "est_night_tariff_savings_pln": est_night_savings,
            },
            "outcomes": {
                "total_cnt": fin,
                "ok_cnt": ok_cnt,
                "cancel_cnt": cancel_cnt,
                "fail_cnt": fail_cnt,
                "ok_pct": round((ok_cnt / fin) * 100.0, 1) if fin > 0 else 100.0,
                "cancel_pct": round((cancel_cnt / fin) * 100.0, 1) if fin > 0 else 0.0,
                "fail_pct": round((fail_cnt / fin) * 100.0, 1) if fin > 0 else 0.0,
                "wasted_grams": waste["total_waste_grams"],
                "wasted_pln": waste["total_waste_cost_pln"],
                "failed_scrap_grams": waste["failed_scrap_grams"],
                "completed_purge_grams": waste["completed_purge_grams"],
            },
            "records": {
                "longest": longest_rec,
                "heaviest": heaviest_rec,
                "most_expensive": costliest_rec,
                "fastest_throughput": fastest_rec,
                "most_economical": economical_rec,
                "top_repeated": top_repeated,
            },
            "inventory_health": {
                "active_spools": len(active_sp_an),
                "total_stock_g": stock_g_tot,
                "total_stock_value_pln": stock_val_tot,
                "runway_weeks": runway_weeks,
                "low_spools_count": low_cnt_an,
                "wet_spools_count": wet_cnt_an,
                "refill_spools_count": refill_cnt_an,
            },
            "inventory_valuation": {
                "total_remaining_value_pln": stock_val_tot,
                "total_purchased_value_pln": purchased_val_tot,
                "consumed_value_pln": consumed_val_tot,
                "active_spools_count": len(active_sp_an),
                "archived_spools_count": archived_cnt_an,
                "low_spools_count": low_cnt_an,
                "wet_spools_count": wet_cnt_an,
                "refill_spools_count": refill_cnt_an,
                "reusable_empty_spools": reusable_empty_cnt,
                "avg_price_per_kg": avg_price_kg_an,
                "cheapest_spool": cheapest_sp,
                "priciest_spool": priciest_sp,
            },
            "business_roi": {
                "orders_count": int(ord_st["cnt"] or 0) if ord_st else 0,
                "orders_revenue_pln": round(float(ord_st["rev"] or 0.0), 2) if ord_st else 0.0,
                "net_profit_pln": ord_prof,
                "paid_profit_pln": round(float(ord_st["paid_prof"] or 0.0), 2) if ord_st else 0.0,
                "printer_price_pln": printer_cost_an,
                "printer_payoff_pct": payoff_pct,
            },
            "drying_stats": {
                "total_sessions": int(dry_st_row["cnt"] or 0) if dry_st_row else 0,
                "total_hours": float(dry_st_row["hrs"] or 0.0) if dry_st_row else 0.0,
                "last_dried_at": dry_st_row["last_at"] if dry_st_row else None,
            },
            "spools_forecast": [
                {
                    "id": s["id"],
                    "brand": s["brand"],
                    "material": s["material"],
                    "subtype": s.get("subtype") or "",
                    "color_name": s["color_name"],
                    "filament_label": format_spool_filament_label(s),
                    "hex": s["hex"],
                    "remaining_g": s["remaining_g"],
                    "forecast": s.get("forecast"),
                }
                for s in all_spools_an
            ],
            "filament_shopping_list": shopping_list_an,
            "daily_14d": daily_14d,
            "monthly": monthly,
            "waste": waste,
            "summary": {
                "period_days": days,
                "total_finished": fin,
                "completed_count": ok_cnt,
                "failed_count": fail_cnt,
                "cancelled_count": cancel_cnt,
                "success_rate_pct": success_rate,
                "total_grams": total_grams,
                "total_hours": total_hours,
                "avg_grams_per_print": float(tot["avg_grams"] or 0.0),
                "avg_minutes_per_print": int(tot["avg_minutes"] or 0),
                "filament_cost_pln": fil_pln,
                "energy_cost_pln": en_pln,
                "energy_kwh": float(tot["en_kwh"] or 0.0),
                "combined_cost_pln": comb_pln,
                "cost_per_print_pln": round(comb_pln / fin, 2) if fin > 0 else 0.0,
                "cost_per_hour_pln": round(comb_pln / total_hours, 2) if total_hours > 0.05 else 0.0,
                "cost_per_gram_pln": round(comb_pln / total_grams, 3) if total_grams > 0.5 else 0.0,
                "total_waste_grams": waste["total_waste_grams"],
                "waste_pct": waste["waste_pct"],
                "total_waste_cost_pln": waste["total_waste_cost_pln"],
                "failed_scrap_grams": waste["failed_scrap_grams"],
                "completed_purge_grams": waste["completed_purge_grams"],
            },
        }
    finally:
        await conn.close()


# --- Catalogs (Colors & Empty Spool Tares) ---


class CatalogColorCreateIn(BaseModel):
    manufacturer: str
    material: str
    color_name: str
    hex_color: str = "#888888"


@app.get("/api/catalogs")
async def get_catalogs():
    from backend.filament_catalog import MATERIAL_CATEGORY_META, REFILL_BRANDS

    conn = await get_db()
    try:
        cur_c = await conn.execute(
            "SELECT manufacturer, material, color_name, hex_color FROM color_catalog ORDER BY manufacturer ASC, material ASC, color_name ASC"
        )
        colors = [dict(r) for r in await cur_c.fetchall()]
        cur_s = await conn.execute("SELECT name, core_weight FROM spool_catalog ORDER BY name ASC")
        tares = [dict(r) for r in await cur_s.fetchall()]
        return {
            "colors": colors,
            "spool_tares": tares,
            "material_meta": MATERIAL_CATEGORY_META,
            "brand_meta": REFILL_BRANDS,
        }
    finally:
        await conn.close()


@app.post("/api/catalogs/colors")
async def add_catalog_color(payload: CatalogColorCreateIn):
    """Add or update a custom color entry in the local color_catalog."""
    mfr = (payload.manufacturer or "").strip()[:80]
    mat = (payload.material or "").strip()[:80]
    cname = (payload.color_name or "").strip()[:80]
    if not mfr or not mat or not cname:
        raise HTTPException(status_code=422, detail="manufacturer, material, and color_name are required")
    raw_hex = (payload.hex_color or "").strip().lstrip("#")
    if len(raw_hex) == 3 and all(c in "0123456789abcdefABCDEF" for c in raw_hex):
        raw_hex = "".join(c * 2 for c in raw_hex)
    if len(raw_hex) < 6 or not all(c in "0123456789abcdefABCDEF" for c in raw_hex[:6]):
        raise HTTPException(status_code=422, detail="Invalid hex_color (expected #RRGGBB)")
    norm_hex = f"#{raw_hex[:6].upper()}"

    conn = await get_db()
    try:
        cur = await conn.execute(
            "SELECT id FROM color_catalog WHERE lower(manufacturer) = lower(?) AND lower(material) = lower(?) AND lower(color_name) = lower(?)",
            (mfr, mat, cname),
        )
        existing = await cur.fetchone()
        if existing:
            await conn.execute(
                "UPDATE color_catalog SET manufacturer = ?, material = ?, color_name = ?, hex_color = ? WHERE id = ?",
                (mfr, mat, cname, norm_hex, existing["id"]),
            )
        else:
            await conn.execute(
                "INSERT INTO color_catalog (manufacturer, material, color_name, hex_color) VALUES (?, ?, ?, ?)",
                (mfr, mat, cname, norm_hex),
            )
        await conn.commit()
        return {
            "ok": True,
            "color": {
                "manufacturer": mfr,
                "material": mat,
                "color_name": cname,
                "hex_color": norm_hex,
            },
        }
    finally:
        await conn.close()


# --- SD Card & Timelapse Browser + Backup ---


@app.get("/api/sdcard/files")
async def get_sdcard_files(folder: str = "all"):
    clean_folder = (folder or "all").strip()
    if clean_folder not in ALLOWED_LIST_FOLDERS:
        raise HTTPException(status_code=400, detail="Invalid SD card folder")
    ip, code, _ = await _get_active_printer_creds()
    if not ip or not code:
        raise HTTPException(status_code=400, detail="No printer configured")
    try:
        files = await list_sdcard_files(ip, code, folder=clean_folder)
    except SDCardUnreachableError as exc:
        raise HTTPException(
            status_code=503,
            detail="Printer SD card is unreachable (check the printer IP, LAN access code and that the printer is on).",
        ) from exc
    return {"files": files}


@app.get("/api/sdcard/download")
async def download_from_sdcard(path: str):
    import re as _re

    safe_remote = sanitize_sdcard_remote_path(path)
    if not safe_remote:
        raise HTTPException(status_code=400, detail="Invalid file path")
    safe_name = _re.sub(r"[^A-Za-z0-9._ -]", "_", Path(safe_remote).name).lstrip(".")
    if not safe_name or safe_name in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid file name")
    ensure_dirs()
    tmp_root = (get_data_dir() / "temp").resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    dest = (tmp_root / f"sd_{uuid.uuid4().hex[:8]}_{safe_name}").resolve()
    if tmp_root not in dest.parents:
        raise HTTPException(status_code=400, detail="Invalid destination path")
    ip, code, _ = await _get_active_printer_creds()
    if not ip or not code:
        raise HTTPException(status_code=400, detail="No printer configured")
    ok = await download_sdcard_file(ip, code, safe_remote, dest)
    if not ok or not dest.is_file():
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=404, detail="Failed to download the file from the printer SD card")
    from starlette.background import BackgroundTask
    return FileResponse(dest, filename=safe_name, background=BackgroundTask(lambda p=dest: p.unlink(missing_ok=True)))


@app.get("/api/backup/download")
async def download_sqlite_backup(request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="SQLite backup download is restricted to localhost or paired devices.")
    ensure_dirs()
    tmp_root = (get_data_dir() / "temp").resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = tmp_root / f"bambuspool_backup_{ts}_{uuid.uuid4().hex[:6]}.db"

    def _make_backup() -> None:
        src = sqlite3.connect(str(get_db_path()))
        dst = sqlite3.connect(str(backup_file))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

    await asyncio.get_running_loop().run_in_executor(None, _make_backup)
    from starlette.background import BackgroundTask
    return FileResponse(
        backup_file,
        filename=f"bambuspool_backup_{ts}.db",
        media_type="application/octet-stream",
        background=BackgroundTask(lambda p=backup_file: p.unlink(missing_ok=True)),
    )


class BackupRunPayload(BaseModel):
    include_thumbnails: bool | None = None
    custom_dir: str | None = None


class CsvExportDiskPayload(BaseModel):
    kind: str = "all"  # "all" | "prints" | "spools" | "orders"
    target_dir: str | None = None
    delimiter: str | None = None


class RevealPathPayload(BaseModel):
    path: str


@app.get("/api/backups/overview")
async def get_backups_overview(request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Backup overview requires local PC access or a paired mobile token.")
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
    finally:
        await conn.close()

    live_db = get_db_path()
    db_size_mb = round(live_db.stat().st_size / (1024 * 1024), 2) if live_db.is_file() else 0.0
    loop = asyncio.get_running_loop()
    cloud_targets = await loop.run_in_executor(None, detect_cloud_and_local_targets, settings)
    existing_backups = await loop.run_in_executor(None, list_existing_backups, settings)
    raw_local_dir = str(settings.get("backup_local_dir") or "").strip()
    clean_local_dir = "" if raw_local_dir.lower() in ("true", "false", "1", "0") else raw_local_dir

    return {
        "ok": True,
        "db_path": str(live_db.resolve()),
        "db_size_mb": db_size_mb,
        "targets": cloud_targets["targets"],
        "default_backup_dir": cloud_targets["default_backup_dir"],
        "default_export_dir": cloud_targets["default_export_dir"],
        "backups": existing_backups,
        "settings": {
            "backup_auto_enabled": _bool_set(settings, "backup_auto_enabled", True),
            "backup_interval_hours": _int_set(settings, "backup_interval_hours", 24),
            "backup_after_print": _bool_set(settings, "backup_after_print", True),
            "backup_keep_count": _int_set(settings, "backup_keep_count", 10),
            "backup_include_thumbnails": _bool_set(settings, "backup_include_thumbnails", False),
            "backup_local_dir": clean_local_dir,
            "backup_sync_documents_local": _bool_set(settings, "backup_sync_documents_local", True),
            "backup_sync_gdrive_local": _bool_set(settings, "backup_sync_gdrive_local", True),
            "backup_sync_onedrive_local": _bool_set(settings, "backup_sync_onedrive_local", True),
            "backup_sync_dropbox_local": _bool_set(settings, "backup_sync_dropbox_local", False),
            "backup_sync_mega_local": _bool_set(settings, "backup_sync_mega_local", False),
            "dropbox_token_set": bool((settings.get("dropbox_access_token") or "").strip()),
            "webdav_url": settings.get("webdav_url") or "",
            "webdav_user": settings.get("webdav_user") or "",
            "webdav_password_set": bool((settings.get("webdav_password") or "").strip()),
            "last_backup_at": settings.get("last_backup_at") or "",
            "last_backup_path": settings.get("last_backup_path") or "",
            "csv_delimiter": settings.get("csv_delimiter") or ";",
        },
    }


@app.post("/api/backups/run")
async def trigger_backup_now(payload: BackupRunPayload | None = None):
    inc = payload.include_thumbnails if payload is not None else None
    cdir = payload.custom_dir if payload is not None else None
    if cdir and str(cdir).strip():
        conn = await get_db()
        try:
            settings = await get_all_settings(conn)
        finally:
            await conn.close()
        allowed_roots = get_allowed_reveal_roots(settings)
        if not is_path_within_allowed_roots(Path(str(cdir).strip()), allowed_roots):
            raise HTTPException(
                status_code=403,
                detail="Custom backup directory is outside allowed SpoolPilot folders.",
            )
    res = await run_backup_now(include_thumbnails=inc, custom_dir=cdir)
    if not res.get("ok"):
        raise HTTPException(status_code=500, detail="Failed to save the backup to any location.")
    await hub.broadcast("refresh")
    return res


@app.post("/api/backups/export-csv")
async def trigger_export_csv_to_disk(payload: CsvExportDiskPayload | None = None):
    kind = (payload.kind if payload else "all") or "all"
    if kind not in ("all", "prints", "spools", "orders"):
        raise HTTPException(status_code=400, detail="Invalid CSV export type (allowed: all, prints, spools, orders).")
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
    finally:
        await conn.close()
    delim = (payload.delimiter if (payload and payload.delimiter) else settings.get("csv_delimiter")) or ";"
    tdir = payload.target_dir if payload else None
    if tdir and str(tdir).strip():
        allowed_roots = get_allowed_reveal_roots(settings)
        cand_p = Path(str(tdir).strip())
        if not is_path_within_allowed_roots(cand_p, allowed_roots):
            raise HTTPException(status_code=403, detail="The CSV target folder is outside the allowed SpoolPilot folders.")

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: export_csv_to_disk(get_db_path(), kind=kind, target_dir=tdir, delimiter=delim),
    )


@app.get("/api/backup/export-json")
async def export_portable_json_bundle(request: Request, lang: str = ""):
    """Exports a portable SpoolPilot `.json` bundle compatible with PC <-> Android Companion offline sync."""
    bundle = await _build_mobile_standalone_bundle(port=_resolve_server_port(request), lang=lang, full_export=True)
    if not await _request_has_pair_auth(request):
        _redact_bundle_account_secrets(bundle)
        for plist_key in ("printers_list", "printers"):
            for p_item in (bundle.get(plist_key) or []):
                if isinstance(p_item, dict):
                    p_item["access_code"] = ""
                    p_item["api_key"] = ""
        if isinstance(bundle.get("printer"), dict):
            bundle["printer"]["access_code"] = ""
            bundle["printer"]["api_key"] = ""
    bundle["backup_version"] = app.version
    bundle["app_name"] = "SpoolPilot"
    bundle["printers"] = bundle.get("printers_list") or []
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    content = json.dumps(bundle, ensure_ascii=False, indent=2)
    return Response(
        content=content.encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="SpoolPilot_Backup_{ts}.json"'},
    )


@app.post("/api/backup/import")
@app.post("/api/backups/restore")
async def restore_database_backup(request: Request, path: str | None = None, force: bool = False):
    if not await _request_has_pair_auth(request):
        raise HTTPException(
            status_code=403,
            detail="Backup import/restore requires local PC access or a paired mobile Authorization Bearer token.",
        )
    _max_backup_bytes = 256 * 1024 * 1024
    # Restoring swaps the whole database. During a print the live session still points at its own `prints` row id —
    # in the restored DB that id can be a different print, so the finish would write to (and deduct grams for) the
    # wrong record. Make the user wait until the print ends (or explicitly force it).
    gstate_now = str(hub.state.get("gcode_state") or "").upper()
    if not force and gstate_now in ("RUNNING", "PREPARE", "PAUSE", "SLICING"):
        raise HTTPException(
            status_code=409,
            detail="A print is in progress. Restore the backup after the print has finished, so its filament usage is not written to the wrong record.",
        )
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
    finally:
        await conn.close()

    ctype = (request.headers.get("content-type") or "").lower()
    raw_bytes: bytes | None = None
    filename = ""
    source_path: str | None = path

    if "application/json" in ctype:
        body_bytes = await request.body()
        if len(body_bytes) > _max_backup_bytes:
            raise HTTPException(status_code=413, detail="Backup payload exceeds 256 MB safety limit.")
        try:
            body = json.loads(body_bytes.decode("utf-8-sig"))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}")
        if isinstance(body, dict) and body.get("path") and not any(k in body for k in ("spools", "printers", "printers_list", "prints")):
            source_path = str(body.get("path") or source_path or "").strip() or None
        else:
            raw_bytes = body_bytes
            filename = "import.json"
    elif "multipart/form-data" in ctype or "application/x-www-form-urlencoded" in ctype:
        form = await request.form()
        up_file = form.get("file")
        if up_file is not None and hasattr(up_file, "read"):
            raw_bytes = await up_file.read(_max_backup_bytes + 1)
            if len(raw_bytes) > _max_backup_bytes:
                raise HTTPException(status_code=413, detail="Uploaded backup file exceeds 256 MB safety limit.")
            filename = getattr(up_file, "filename", "backup.zip") or "backup.zip"
        elif form.get("path"):
            source_path = str(form.get("path")).strip()

    if source_path and not raw_bytes:
        cand = Path(source_path)
        known_paths = {b["path"].lower() for b in list_existing_backups(settings)}
        allowed_roots = get_allowed_reveal_roots(settings)
        try:
            rp_str = str(cand.resolve()).lower()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid backup file path.")
        if rp_str not in known_paths and not is_path_within_allowed_roots(cand, allowed_roots):
            raise HTTPException(status_code=403, detail="Access denied: file is outside allowed SpoolPilot backup directories.")

    res = await restore_backup_from_bytes_or_path(raw_bytes=raw_bytes, filename=filename, source_path=source_path)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Database import/restore failed.")

    conn_post = await get_db()
    try:
        post_ai_en = (await get_setting(conn_post, "ai_guard_enabled", "true") or "true").strip().lower() == "true"
        post_lang = (await get_setting(conn_post, "language", "en") or "en").strip().lower()
    finally:
        await conn_post.close()
    ai_camera_guard.set_enabled(post_ai_en, post_lang)

    await hub.reload_active_printer_meta()
    await hub.refresh_prefs()
    await hub.force_reconnect()
    try:
        await smart_plug_manager.poll_status()
    except Exception:
        pass
    _trigger_studio_filament_autosync()
    await hub.broadcast("refresh")
    return res


@app.post("/api/system/reveal-path")
async def api_system_reveal_path(payload: RevealPathPayload, request: Request):
    if not _is_local_request(request):
        raise HTTPException(status_code=403, detail="Opening folders in Windows Explorer is only allowed from the local PC.")
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
    finally:
        await conn.close()
    res = reveal_path_in_windows_explorer(payload.path, settings=settings)
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("status_code") or 400), detail=res.get("error") or "Failed to open path")
    return res


# --- Spools Routes ---


@app.get("/api/spools")
async def list_spools(include_archived: bool = False):
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        _, assignments_by_spool = await _build_slots_view(
            conn, pr, default_cost_kg, settings
        )
        sql = (
            "SELECT * FROM spools ORDER BY archived ASC, id ASC"
            if include_archived
            else "SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC"
        )
        cur = await conn.execute(sql)
        out_spools = [_serialize_spool(r, default_cost_kg, assignments_by_spool, settings) for r in await cur.fetchall()]
        await enrich_spools_with_burn_rate(conn, out_spools, settings)
        return out_spools
    finally:
        await conn.close()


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
        if used_w < 500.0:
            skipped.append({**base_info, "reason": "used_under_500g"})
            continue
        if residual_g < 1.0 or residual_g > 80.0:
            skipped.append({**base_info, "reason": "residual_outside_1_80g"})
            continue

        # Double-count protection for density != 1.24 g/cm³ (e.g. PLA Matte 1.32) finished before density correction.
        eff_residual_g = residual_g
        if use_density_corr and abs(spool_density - 1.24) > 0.015:
            already_density_corrected = False
            try:
                cur_dc = await conn.execute(
                    """
                    SELECT p.slot_breakdown_json
                    FROM spool_usage_logs l
                    JOIN prints p ON p.id = l.print_id
                    WHERE l.spool_id = ? AND l.print_id IS NOT NULL
                    ORDER BY l.id DESC LIMIT 20
                    """,
                    (sid,),
                )
                for dc_r in await cur_dc.fetchall():
                    raw_bd = dc_r["slot_breakdown_json"]
                    if not raw_bd:
                        continue
                    try:
                        bd_list = json.loads(raw_bd)
                    except Exception:
                        continue
                    for bd_it in bd_list if isinstance(bd_list, list) else []:
                        if isinstance(bd_it, dict) and int(bd_it.get("spool_id") or 0) == sid:
                            dr_v = bd_it.get("density_ratio")
                            if dr_v is not None and abs(float(dr_v) - 1.0) > 0.005:
                                already_density_corrected = True
                                break
                    if already_density_corrected:
                        break
            except Exception:
                already_density_corrected = False
            if not already_density_corrected:
                dens_ratio = spool_density / 1.24
                density_explained_g = used_w * (dens_ratio - 1.0)
                eff_residual_g = round(residual_g - density_explained_g, 1)
                base_info["density_adjusted"] = True
                base_info["residual_g"] = eff_residual_g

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


@app.get("/api/spools/calibration-preview")
async def get_archived_spools_calibration_preview():
    """Read-only preview of safe waste calibration from archived spools (>=500 g used, 1..80 g residual, <=12% drift)."""
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        return await _build_archived_calibration_preview(conn, settings)
    finally:
        await conn.close()


@app.post("/api/spools/calibration-apply")
async def apply_archived_spools_calibration(payload: dict[str, Any] | None = None):
    """Apply vetted archived-spool calibration strictly to FUTURE prints (zero retroactive changes to past prints or weights)."""
    sel_raw = (payload or {}).get("spool_ids")
    selected_ids: set[int] | None = None
    if isinstance(sel_raw, list) and sel_raw:
        selected_ids = {int(x) for x in sel_raw if str(x).isdigit()}

    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        preview = await _build_archived_calibration_preview(conn, settings, selected_ids=selected_ids)
        if preview["qualified_count"] <= 0:
            return {**preview, "applied": False}
        cal_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        new_samples = _int_set(settings, "waste_calibration_samples", 0) + int(preview["qualified_count"])
        await set_setting(conn, "waste_multiplier_pct", f"{preview['proposed_global_waste_pct']:.2f}")
        await set_setting(conn, "material_waste_factors_json", json.dumps(preview["proposed_material_waste_factors"], ensure_ascii=False))
        await set_setting(conn, "waste_calibration_samples", str(new_samples))
        await set_setting(conn, "waste_last_calibrated_at", cal_ts)
        await conn.commit()
        await hub.broadcast("refresh")
        return {**preview, "applied": True, "waste_calibration_samples": new_samples}
    finally:
        await conn.close()


@app.post("/api/spools")
async def create_spool(payload: SpoolCreate):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        label_w = max(1.0, float(payload.label_weight))
        used_w = float(payload.weight_used)
        eff_rem = payload.remaining_grams if payload.remaining_grams is not None else payload.remaining_g
        if eff_rem is not None:
            rem = max(0.0, float(eff_rem))
            if rem > label_w:
                label_w = rem
            used_w = round(max(0.0, label_w - rem), 2)
        eff_core_w = max(0.0, float(payload.core_weight))
        if payload.new_full_gross_g is not None:
            calc_tare = round(float(payload.new_full_gross_g) - label_w, 1)
            if calc_tare < 0.0 or calc_tare > 1000.0:
                raise HTTPException(
                    status_code=400,
                    detail=f"Computed tare ({calc_tare:.1f} g) from new full spool gross weight ({payload.new_full_gross_g} g - {label_w} g) is outside realistic range (0–1000 g).",
                )
            eff_core_w = calc_tare
            used_w = 0.0
        eff_hex = payload.color_hex or payload.hex or payload.rgba or "#000000"
        rgba = normalize_rgba(eff_hex)
        clean_tray_uuid = (payload.tray_uuid or "").strip().upper() or None
        clean_tag_uid = (payload.tag_uid or "").strip().upper() or None
        eff_is_rfid = 1 if (payload.is_rfid or clean_tray_uuid or clean_tag_uid) else 0
        cur = await conn.execute(
            """
            INSERT INTO spools (
                brand, material, subtype, color_name, rgba,
                label_weight, core_weight, weight_used, cost_per_kg,
                dry_interval_days, is_rfid, tray_uuid, tag_uid, notes,
                cloud_spool_id, spoolman_id, client_uuid,
                ean_barcode, nozzle_temp_min, nozzle_temp_max, nozzle_temp,
                bed_temp, flow_ratio, pa_k, diameter_mm, density_g_cm3
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.brand.strip() or "Generic",
                payload.material.strip() or "PLA",
                payload.subtype.strip(),
                payload.color_name.strip(),
                rgba,
                label_w,
                eff_core_w,
                used_w,
                payload.cost_per_kg,
                payload.dry_interval_days,
                eff_is_rfid,
                clean_tray_uuid,
                clean_tag_uid,
                payload.notes,
                payload.cloud_spool_id,
                payload.spoolman_id,
                (payload.client_uuid or "").strip() or None,
                (payload.ean_barcode or "").strip() or None,
                payload.nozzle_temp_min,
                payload.nozzle_temp_max,
                payload.nozzle_temp,
                payload.bed_temp,
                payload.flow_ratio,
                payload.pa_k,
                float(payload.diameter_mm) if payload.diameter_mm is not None else 1.75,
                float(payload.density_g_cm3) if payload.density_g_cm3 is not None else None,
            ),
        )
        spool_id = cur.lastrowid
        if payload.is_refill is not None:
            await conn.execute("UPDATE spools SET is_refill = ? WHERE id = ?", (1 if payload.is_refill else 0, spool_id))
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur2.fetchone()
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        _trigger_studio_filament_autosync()
        await hub.broadcast("refresh")
        return _serialize_spool(row, default_cost_kg, None, settings)
    finally:
        await conn.close()


@app.patch("/api/spools/{spool_id}")
async def update_spool(spool_id: int, payload: SpoolUpdate):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Spool not found")
        if payload.expected_updated_at is not None and str(row["updated_at"] or "") != str(payload.expected_updated_at):
            raise HTTPException(status_code=409, detail="Spool was modified concurrently (updated_at mismatch).")

        old_label_w = float(row["label_weight"] or 1000.0)
        old_used_w = float(row["weight_used"] or 0.0)
        label_w = float(payload.label_weight) if payload.label_weight is not None else old_label_w
        used_w = float(payload.weight_used) if payload.weight_used is not None else old_used_w
        eff_rem = payload.remaining_grams if payload.remaining_grams is not None else payload.remaining_g
        if eff_rem is not None:
            rem = max(0.0, float(eff_rem))
            if rem > label_w:
                label_w = rem
            used_w = round(max(0.0, label_w - rem), 2)
        fset = payload.model_fields_set
        was_archived_pre = bool(int(row["archived"] or 0))
        empty_log_to_delete: int | None = None
        if (
            payload.archived is not None
            and not payload.archived
            and was_archived_pre
            and not ({"weight_used", "remaining_grams", "remaining_g"} & fset)
            and used_w >= label_w - 0.1
        ):
            cur_el = await conn.execute(
                "SELECT id, grams_used FROM spool_usage_logs WHERE spool_id = ? AND source = 'empty_spool' ORDER BY id DESC LIMIT 1",
                (spool_id,),
            )
            el_row = await cur_el.fetchone()
            if el_row:
                empty_log_to_delete = int(el_row["id"])
                used_w = round(max(0.0, used_w - float(el_row["grams_used"] or 0.0)), 2)
        weight_changed = abs((label_w - used_w) - (old_label_w - old_used_w)) >= 0.05

        cost_val = None if payload.clear_custom_cost else (
            payload.cost_per_kg if payload.cost_per_kg is not None else row["cost_per_kg"]
        )
        dry_int_val = None if payload.clear_custom_dry_interval else (
            int(payload.dry_interval_days) if payload.dry_interval_days is not None else row["dry_interval_days"]
        )
        eff_hex = payload.color_hex or payload.hex or payload.rgba
        rgba = normalize_rgba(eff_hex) if eff_hex is not None else row["rgba"]

        fset = payload.model_fields_set
        row_keys = set(row.keys())
        if payload.clear_calibration:
            flow_val = None
            pa_k_val = None
            nozzle_val = None
            bed_val = None
        else:
            flow_val = payload.flow_ratio if "flow_ratio" in fset else row["flow_ratio"]
            pa_k_val = payload.pa_k if "pa_k" in fset else row["pa_k"]
            nozzle_val = payload.nozzle_temp if "nozzle_temp" in fset else row["nozzle_temp"]
            bed_val = payload.bed_temp if "bed_temp" in fset else row["bed_temp"]

        ean_val = (
            ((payload.ean_barcode.strip() or None) if payload.ean_barcode is not None else None)
            if "ean_barcode" in fset
            else (row["ean_barcode"] if "ean_barcode" in row_keys else None)
        )
        nozzle_min_val = (
            payload.nozzle_temp_min
            if "nozzle_temp_min" in fset
            else (row["nozzle_temp_min"] if "nozzle_temp_min" in row_keys else None)
        )
        nozzle_max_val = (
            payload.nozzle_temp_max
            if "nozzle_temp_max" in fset
            else (row["nozzle_temp_max"] if "nozzle_temp_max" in row_keys else None)
        )
        diam_val = (
            float(payload.diameter_mm)
            if ("diameter_mm" in fset and payload.diameter_mm is not None)
            else (float(row["diameter_mm"]) if ("diameter_mm" in row_keys and row["diameter_mm"] is not None) else 1.75)
        )
        dens_val = (
            (float(payload.density_g_cm3) if payload.density_g_cm3 is not None else None)
            if "density_g_cm3" in fset
            else (float(row["density_g_cm3"]) if ("density_g_cm3" in row_keys and row["density_g_cm3"] is not None) else None)
        )

        await conn.execute(
            """
            UPDATE spools
            SET brand = ?,
                material = ?,
                subtype = ?,
                color_name = ?,
                rgba = ?,
                label_weight = ?,
                core_weight = ?,
                weight_used = ?,
                cost_per_kg = ?,
                dry_interval_days = ?,
                notes = ?,
                archived = ?,
                ean_barcode = ?,
                nozzle_temp_min = ?,
                nozzle_temp_max = ?,
                nozzle_temp = ?,
                bed_temp = ?,
                flow_ratio = ?,
                pa_k = ?,
                diameter_mm = ?,
                density_g_cm3 = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.brand.strip() if payload.brand is not None else row["brand"],
                (payload.material.strip() or row["material"]) if payload.material is not None else row["material"],
                payload.subtype.strip() if payload.subtype is not None else row["subtype"],
                payload.color_name.strip() if payload.color_name is not None else row["color_name"],
                rgba,
                label_w,
                float(payload.core_weight) if payload.core_weight is not None else _core_weight_or_default(row["core_weight"]),
                round(used_w, 2),
                cost_val,
                dry_int_val,
                payload.notes if payload.notes is not None else row["notes"],
                (1 if payload.archived else 0) if payload.archived is not None else row["archived"],
                ean_val,
                nozzle_min_val,
                nozzle_max_val,
                nozzle_val,
                bed_val,
                flow_val,
                pa_k_val,
                diam_val,
                dens_val,
                spool_id,
            ),
        )
        if "is_refill" in fset and payload.is_refill is not None:
            await conn.execute("UPDATE spools SET is_refill = ? WHERE id = ?", (1 if payload.is_refill else 0, spool_id))
        if weight_changed:
            await conn.execute(
                "UPDATE spools SET grams_used_since_last_weigh = 0.0, last_weighed_at = datetime('now') WHERE id = ?",
                (spool_id,),
            )
        released_from_slots = False
        was_archived = bool(int(row["archived"] or 0))
        cloud_sid = row["cloud_spool_id"] if "cloud_spool_id" in row_keys else None
        if payload.archived and not was_archived:
            # Archived (empty/retired) spool must not stay loaded in an AMS slot, external holder, dryer timer, or print queue,
            # and its cloud_spool_id must be tombstoned so Bambu Cloud sync doesn't silently resurrect it.
            await conn.execute(
                "UPDATE spools SET drying_started_at = NULL, drying_until = NULL, drying_target_temp = NULL WHERE id = ?",
                (spool_id,),
            )
            cur_rel = await conn.execute("DELETE FROM slot_assignments WHERE spool_id = ?", (spool_id,))
            cur_rel2 = await conn.execute(
                "UPDATE printers SET mounted_spool_id = NULL, updated_at = datetime('now') WHERE mounted_spool_id = ?",
                (spool_id,),
            )
            await conn.execute("UPDATE print_queue SET spool_id = NULL WHERE spool_id = ?", (spool_id,))
            if cloud_sid:
                await conn.execute(
                    "INSERT OR IGNORE INTO deleted_cloud_spools (cloud_spool_id) VALUES (?)",
                    (int(cloud_sid),),
                )
            released_from_slots = bool((cur_rel.rowcount or 0) > 0 or (cur_rel2.rowcount or 0) > 0)
        elif payload.archived is not None and not payload.archived and was_archived:
            if empty_log_to_delete is not None:
                await conn.execute(
                    "DELETE FROM spool_usage_logs WHERE id = ? AND spool_id = ? AND source = 'empty_spool'",
                    (empty_log_to_delete, spool_id),
                )
            if cloud_sid:
                await conn.execute(
                    "DELETE FROM deleted_cloud_spools WHERE cloud_spool_id = ?",
                    (int(cloud_sid),),
                )
        await conn.commit()
        if released_from_slots:
            await hub.reload_active_printer_meta()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        _trigger_studio_filament_autosync()
        await hub.broadcast("refresh")
        return _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
    finally:
        await conn.close()


def _is_spool_actively_printing(spool_id: int) -> bool:
    gstate = str(hub.state.get("gcode_state") or "").upper()
    if gstate not in ("RUNNING", "PAUSE", "PREPARE", "SLICING"):
        return False
    sessions: list[Any] = []
    act = getattr(hub, "_active_session", None)
    if act is not None:
        sessions.append(act)
    for attr in ("_sessions", "_printer_sessions"):
        mp = getattr(hub, attr, None)
        if isinstance(mp, dict):
            sessions.extend(mp.values())
    for sess in sessions:
        if sess is None or getattr(sess, "finalized", False):
            continue
        if int(getattr(sess, "mounted_spool_id", 0) or 0) == spool_id:
            return True
        snap = getattr(sess, "slot_snapshot", None) or {}
        if spool_id in snap.values():
            return True
    return False


@app.post("/api/spools/{spool_id}/weigh")
async def weigh_spool(spool_id: int, payload: SpoolWeighRequest):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Spool not found")

        core_w = float(payload.core_weight_g) if payload.core_weight_g is not None else _core_weight_or_default(row["core_weight"])
        label_w = float(row["label_weight"] or 1000.0)
        prev_used_w = float(row["weight_used"] or 0.0)
        expected_remaining_raw = label_w - prev_used_w
        row_keys = set(row.keys())
        raw_since_weigh = float(row["grams_used_since_last_weigh"] or 0.0) if "grams_used_since_last_weigh" in row_keys else 0.0
        has_last_weigh = bool(row["last_weighed_at"]) if "last_weighed_at" in row_keys else False
        since_weigh_g = raw_since_weigh if (has_last_weigh or raw_since_weigh > 0.0) else prev_used_w

        if payload.gross_weight_g is not None:
            remaining = max(0.0, float(payload.gross_weight_g) - core_w)
        elif payload.remaining_filament_g is not None:
            remaining = max(0.0, float(payload.remaining_filament_g))
        else:
            raise HTTPException(status_code=400, detail="Enter the gross weight or the net filament weight.")

        if remaining > label_w:
            label_w = round(remaining, 1)
        used_w = round(max(0.0, label_w - remaining), 2)

        waste_cal: dict[str, Any] | None = None
        mat_waste_cal: dict[str, Any] | None = None
        if _bool_set(settings, "auto_calibrate_waste_factor", True):
            cur_waste_pct = _float_set(settings, "waste_multiplier_pct", 2.0)
            cal_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            waste_cal = compute_self_calibrated_waste_pct(
                cur_waste_pct,
                expected_remaining_g=expected_remaining_raw,
                measured_remaining_g=remaining,
                grams_used_since_last_weigh=since_weigh_g,
            )
            if waste_cal.get("updated"):
                new_samples = _int_set(settings, "waste_calibration_samples", 0) + 1
                await set_setting(conn, "waste_multiplier_pct", f"{waste_cal['new_waste_pct']:.2f}")
                await set_setting(conn, "waste_calibration_samples", str(new_samples))
                await set_setting(conn, "waste_last_calibrated_at", cal_ts)
                await set_setting(conn, "waste_last_drift_g", f"{waste_cal['drift_g']:.1f}")
                settings["waste_multiplier_pct"] = f"{waste_cal['new_waste_pct']:.2f}"
                settings["waste_calibration_samples"] = str(new_samples)
                settings["waste_last_calibrated_at"] = cal_ts
                settings["waste_last_drift_g"] = f"{waste_cal['drift_g']:.1f}"
            if _bool_set(settings, "per_material_calibration", True):
                mat_factors = _parse_json_dict_setting(settings, "material_waste_factors_json")
                new_factors, mat_waste_cal = update_material_waste_factors(
                    mat_factors,
                    row["material"] or "PLA",
                    row["subtype"] or "",
                    cur_waste_pct,
                    expected_remaining_g=expected_remaining_raw,
                    measured_remaining_g=remaining,
                    grams_used_since_last_weigh=since_weigh_g,
                    timestamp_str=cal_ts,
                )
                if mat_waste_cal.get("updated"):
                    serialized_mf = json.dumps(new_factors, ensure_ascii=False)
                    await set_setting(conn, "material_waste_factors_json", serialized_mf)
                    settings["material_waste_factors_json"] = serialized_mf

        await conn.execute(
            """
            UPDATE spools
            SET core_weight = ?,
                label_weight = ?,
                weight_used = ?,
                grams_used_since_last_weigh = 0.0,
                last_weighed_at = datetime('now'),
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (core_w, label_w, used_w, spool_id),
        )
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        _trigger_studio_filament_autosync()
        await hub.broadcast("refresh")
        out_sp = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        if waste_cal is not None:
            out_sp["waste_calibration"] = waste_cal
        if mat_waste_cal is not None:
            out_sp["material_waste_calibration"] = mat_waste_cal
        return out_sp
    finally:
        await conn.close()


@app.post("/api/spools/{spool_id}/calibrate-tare")
async def calibrate_spool_tare_from_new_full(spool_id: int, payload: SpoolCalibrateTareRequest):
    """Weigh a brand-new full spool once (e.g. 1258 g for a 1000 g spool, or 0 g core) to save its exact empty tare."""
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Spool not found")
        eff_label_w = float(payload.label_weight_g) if payload.label_weight_g is not None else float(row["label_weight"] or 1000.0)
        exact_tare_g = round(float(payload.new_full_gross_g) - eff_label_w, 1)
        if exact_tare_g < 0.0 or exact_tare_g > 1000.0:
            await conn.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Calculated empty spool tare ({exact_tare_g:.1f} g = {payload.new_full_gross_g} g - {eff_label_w} g) is outside realistic range (0–1000 g).",
            )
        new_used_w = 0.0 if payload.reset_used_to_zero else float(row["weight_used"] or 0.0)
        await conn.execute(
            """
            UPDATE spools
            SET core_weight = ?,
                label_weight = ?,
                weight_used = ?,
                grams_used_since_last_weigh = 0.0,
                last_weighed_at = datetime('now'),
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (exact_tare_g, eff_label_w, new_used_w, spool_id),
        )
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        await hub.broadcast("refresh")
        out_sp = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        out_sp["calibrated_tare_g"] = exact_tare_g
        out_sp["new_full_gross_g"] = round(float(payload.new_full_gross_g), 1)
        return out_sp
    finally:
        await conn.close()


class SpoolUndoFinishRequest(BaseModel):
    previous_weight_used_g: float | None = None
    previous_grams_used_since_last_weigh: float | None = None
    previous_last_weighed_at: str | None = None
    usage_log_id: int | None = None
    revert_calibration: bool = False
    previous_waste_multiplier_pct: float | None = None
    previous_waste_calibration_samples: int | None = None
    previous_waste_last_calibrated_at: str | None = None
    previous_waste_last_drift_g: float | None = None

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


@app.post("/api/spools/{spool_id}/finish")
async def finish_spool(spool_id: int, skip_calibration: bool = False):
    """Mark a spool physically empty (0 g): runs EMA self-learning calibration, logs final delta, detaches & archives."""
    return await _finish_spool_impl(spool_id, skip_calibration=skip_calibration, allow_during_pause_swap=False)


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

        # Self-learning waste calibration using exact physical ground truth: measured_remaining_g = 0.0 g!
        waste_cal: dict[str, Any] | None = None
        mat_waste_cal: dict[str, Any] | None = None
        if not skip_calibration and _bool_set(settings, "auto_calibrate_waste_factor", True):
            cal_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            # Preserve signed drift even on over-counted spools (weight_used > label_weight -> negative expected_remaining_raw):
            # compute_self_calibrated_waste_pct requires non-negative inputs and computes drift_g = exp - meas.
            cal_exp_rem = max(0.0, expected_remaining_raw)
            cal_meas_rem = max(0.0, -expected_remaining_raw)
            waste_cal = compute_self_calibrated_waste_pct(
                prev_cal_waste_pct,
                expected_remaining_g=cal_exp_rem,
                measured_remaining_g=cal_meas_rem,
                grams_used_since_last_weigh=since_weigh_g,
            )
            if waste_cal.get("updated"):
                new_samples = prev_cal_samples + 1
                await set_setting(conn, "waste_multiplier_pct", f"{waste_cal['new_waste_pct']:.2f}")
                await set_setting(conn, "waste_calibration_samples", str(new_samples))
                await set_setting(conn, "waste_last_calibrated_at", cal_ts)
                await set_setting(conn, "waste_last_drift_g", f"{waste_cal['drift_g']:.1f}")
                settings["waste_multiplier_pct"] = f"{waste_cal['new_waste_pct']:.2f}"
                settings["waste_calibration_samples"] = str(new_samples)
                settings["waste_last_calibrated_at"] = cal_ts
                settings["waste_last_drift_g"] = f"{waste_cal['drift_g']:.1f}"
            if _bool_set(settings, "per_material_calibration", True):
                mat_factors = _parse_json_dict_setting(settings, "material_waste_factors_json")
                new_factors, mat_waste_cal = update_material_waste_factors(
                    mat_factors,
                    row["material"] or "PLA",
                    row["subtype"] or "",
                    prev_cal_waste_pct,
                    expected_remaining_g=cal_exp_rem,
                    measured_remaining_g=cal_meas_rem,
                    grams_used_since_last_weigh=since_weigh_g,
                    timestamp_str=cal_ts,
                )
                if mat_waste_cal.get("updated"):
                    serialized_mf = json.dumps(new_factors, ensure_ascii=False)
                    await set_setting(conn, "material_waste_factors_json", serialized_mf)
                    settings["material_waste_factors_json"] = serialized_mf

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
        await conn.execute("UPDATE print_queue SET spool_id = NULL WHERE spool_id = ?", (spool_id,))
        await conn.commit()

        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        out_sp = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        await hub.reload_active_printer_meta()
        _trigger_studio_filament_autosync()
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
                "revert_calibration": bool(waste_cal and waste_cal.get("updated")),
                "previous_waste_multiplier_pct": prev_cal_waste_pct,
                "previous_waste_calibration_samples": prev_cal_samples,
                "previous_waste_last_calibrated_at": prev_cal_at,
                "previous_waste_last_drift_g": prev_cal_drift,
            },
            "spool": out_sp,
        }
    finally:
        await conn.close()


@app.post("/api/spools/{spool_id}/undo-finish")
async def undo_finish_spool(spool_id: int, payload: SpoolUndoFinishRequest | None = None):
    """Atomically revert an accidental 1-click Finish Spool (weight, drift, usage log, tombstone & calibration)."""
    req = payload or SpoolUndoFinishRequest()
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Spool not found")

        cur_used = float(row["weight_used"] or 0.0)
        del_log_id = req.usage_log_id
        if req.previous_weight_used_g is not None:
            restore_used = float(req.previous_weight_used_g)
        else:
            # Empty `{}` body (Android undo-finish): look up the latest empty_spool calibration log to recover remaining grams
            cur_el = await conn.execute(
                "SELECT id, grams_used FROM spool_usage_logs WHERE spool_id = ? AND source = 'empty_spool' ORDER BY id DESC LIMIT 1",
                (spool_id,),
            )
            el_row = await cur_el.fetchone()
            if el_row:
                restore_used = max(0.0, cur_used - float(el_row["grams_used"] or 0.0))
                if not del_log_id:
                    del_log_id = int(el_row["id"])
            else:
                restore_used = cur_used
        restore_since = (
            max(0.0, float(req.previous_grams_used_since_last_weigh))
            if req.previous_grams_used_since_last_weigh is not None
            else 0.0
        )
        await conn.execute(
            """
            UPDATE spools
            SET archived = 0,
                weight_used = ?,
                grams_used_since_last_weigh = ?,
                last_weighed_at = COALESCE(?, last_weighed_at),
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (round(max(0.0, restore_used), 2), round(restore_since, 2), req.previous_last_weighed_at, spool_id),
        )
        if del_log_id:
            await conn.execute(
                "DELETE FROM spool_usage_logs WHERE id = ? AND spool_id = ? AND source = 'empty_spool'",
                (int(del_log_id), spool_id),
            )
        if "cloud_spool_id" in set(row.keys()) and row["cloud_spool_id"]:
            await conn.execute(
                "DELETE FROM deleted_cloud_spools WHERE cloud_spool_id = ?",
                (int(row["cloud_spool_id"]),),
            )
        if req.revert_calibration:
            if req.previous_waste_multiplier_pct is not None:
                await set_setting(conn, "waste_multiplier_pct", f"{float(req.previous_waste_multiplier_pct):.2f}")
            if req.previous_waste_calibration_samples is not None:
                await set_setting(conn, "waste_calibration_samples", str(max(0, int(req.previous_waste_calibration_samples))))
            if req.previous_waste_last_calibrated_at is not None:
                await set_setting(conn, "waste_last_calibrated_at", str(req.previous_waste_last_calibrated_at))
            if req.previous_waste_last_drift_g is not None:
                await set_setting(conn, "waste_last_drift_g", f"{float(req.previous_waste_last_drift_g):.1f}")
        await conn.commit()

        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        out_sp = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
    finally:
        await conn.close()
    await hub.reload_active_printer_meta()
    _trigger_studio_filament_autosync()
    await hub.broadcast("refresh")
    return {"ok": True, "spool_id": spool_id, "spool": out_sp}


@app.post("/api/spools/{spool_id}/dry")
async def record_spool_drying(spool_id: int, payload: SpoolDryRequest):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Spool not found")

        now_utc = datetime.now(timezone.utc)
        dried_raw = (payload.dried_at or "").strip()
        if dried_raw:
            try:
                dried_dt = datetime.fromisoformat(dried_raw.replace("Z", "+00:00"))
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="dried_at must be an ISO date/time (e.g. 2026-11-28T14:30).") from exc
            dried_dt = dried_dt.replace(tzinfo=timezone.utc) if dried_dt.tzinfo is None else dried_dt.astimezone(timezone.utc)
            dried_iso = min(dried_dt, now_utc).strftime("%Y-%m-%d %H:%M:%S")
        else:
            dried_iso = now_utc.strftime("%Y-%m-%d %H:%M:%S")

        hrs = round(max(0.1, float(payload.duration_hours)), 1)
        temp = int(payload.temp_c) if payload.temp_c is not None else None

        await conn.execute(
            """
            INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (spool_id, dried_iso, hrs, temp, (payload.notes or "").strip() or None),
        )

        # Recompute latest drying entry so logging an older/backdated drying session
        # never regresses last_dried_at/hours/temp to an earlier date.
        latest_cur = await conn.execute(
            """
            SELECT dried_at, duration_hours, temp_c
            FROM spool_drying_logs
            WHERE spool_id = ?
            ORDER BY dried_at DESC, id DESC
            LIMIT 1
            """,
            (spool_id,),
        )
        latest_row = await latest_cur.fetchone()
        eff_dried_at = str(latest_row["dried_at"]) if latest_row and latest_row["dried_at"] else dried_iso
        eff_hours = float(latest_row["duration_hours"]) if latest_row and latest_row["duration_hours"] is not None else hrs
        eff_temp = int(latest_row["temp_c"]) if latest_row and latest_row["temp_c"] is not None else temp

        dt_existing_last = _parse_drying_dt(row["last_dried_at"])
        dt_eff_last = _parse_drying_dt(eff_dried_at)
        if dt_existing_last is not None and (dt_eff_last is None or dt_existing_last > dt_eff_last):
            eff_dried_at = str(row["last_dried_at"])
            eff_hours = float(row["last_dried_hours"]) if row["last_dried_hours"] is not None else eff_hours
            eff_temp = int(row["last_dried_temp"]) if row["last_dried_temp"] is not None else eff_temp

        dt_dried_cur = _parse_drying_dt(dried_iso)
        dt_existing_started = _parse_drying_dt(row["drying_started_at"])
        is_backdated_before_active_dryer = bool(
            dt_dried_cur is not None and dt_existing_started is not None and dt_dried_cur < dt_existing_started
        )
        new_interval = payload.dry_interval_days if payload.dry_interval_days is not None else row["dry_interval_days"]
        if is_backdated_before_active_dryer:
            await conn.execute(
                """
                UPDATE spools
                SET last_dried_at = ?,
                    last_dried_hours = ?,
                    last_dried_temp = ?,
                    dry_interval_days = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (eff_dried_at, eff_hours, eff_temp, new_interval, spool_id),
            )
        else:
            await conn.execute(
                """
                UPDATE spools
                SET last_dried_at = ?,
                    last_dried_hours = ?,
                    last_dried_temp = ?,
                    dry_interval_days = ?,
                    drying_snoozed_until = NULL,
                    drying_started_at = NULL,
                    drying_until = NULL,
                    drying_target_temp = NULL,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (eff_dried_at, eff_hours, eff_temp, new_interval, spool_id),
            )
        await conn.commit()

        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        _trigger_studio_filament_autosync()
        await hub.broadcast("refresh")
        return _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
    finally:
        await conn.close()


@app.get("/api/dryers/active")
async def get_active_spool_dryers():
    """Lightweight canonical snapshot of all currently active filament dryer sessions for instant PC <-> Android sync."""
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        settings = await get_all_settings(conn)
        cur = await conn.execute(
            """
            SELECT id, brand, material, subtype, color_name, client_uuid, cloud_spool_id,
                   drying_started_at, drying_until, drying_target_temp, last_dried_at,
                   last_dried_hours, last_dried_temp, updated_at
            FROM spools
            WHERE archived = 0 AND drying_until IS NOT NULL
            ORDER BY drying_until ASC, id ASC
            """
        )
        rows = await cur.fetchall()
        now = datetime.now(timezone.utc)
        sessions: list[dict[str, Any]] = []
        for r in rows:
            dt_until = _parse_drying_dt(r["drying_until"])
            if dt_until is None or dt_until <= now:
                continue
            rem_sec = max(0, int((dt_until - now).total_seconds()))
            preset = get_material_drying_preset(r["material"], settings)
            sessions.append(
                {
                    "spool_id": int(r["id"]),
                    "client_uuid": r["client_uuid"],
                    "cloud_spool_id": int(r["cloud_spool_id"]) if r["cloud_spool_id"] is not None else None,
                    "brand": r["brand"] or "",
                    "material": r["material"] or "PLA",
                    "subtype": r["subtype"] or "",
                    "color_name": r["color_name"] or "",
                    "drying_started_at": r["drying_started_at"],
                    "drying_until": r["drying_until"],
                    "drying_target_temp": int(r["drying_target_temp"]) if r["drying_target_temp"] is not None else int(preset["temp_c"]),
                    "drying_remaining_sec": rem_sec,
                    "updated_at": r["updated_at"],
                }
            )
        return {
            "ok": True,
            "server_time_utc": now.strftime("%Y-%m-%d %H:%M:%S"),
            "active_dryers": sessions,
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


@app.post("/api/spools/{spool_id}/dryer/start")
async def start_spool_dryer(spool_id: int, payload: SpoolDryerStartRequest):
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        settings = await get_all_settings(conn)
        row = await _resolve_dryer_spool_row(conn, spool_id, payload.client_uuid, payload.cloud_spool_id)
        if not row:
            raise HTTPException(status_code=404, detail="Spool not found")
        real_spool_id = int(row["id"])

        preset = get_material_drying_preset(row["material"], settings)
        duration_h = float(payload.duration_hours) if payload.duration_hours is not None else float(preset["hours"])
        eff_temp = payload.temp_c if payload.temp_c is not None else payload.target_temp_c
        temp_c = int(eff_temp) if eff_temp is not None else int(preset["temp_c"])

        now = datetime.now(timezone.utc)
        req_start = _parse_drying_dt(payload.started_at) if payload.started_at else None
        if req_start is not None and req_start <= (now + timedelta(minutes=5)):
            start_dt = req_start
        else:
            start_dt = now
        req_until = _parse_drying_dt(payload.drying_until) if payload.drying_until else None
        if req_until is not None and start_dt < req_until <= (start_dt + timedelta(hours=72, minutes=5)):
            until_dt = req_until
        else:
            until_dt = start_dt + timedelta(hours=duration_h)

        # Idempotency guard: if this exact drying session is already active (e.g. duplicate sync/click),
        # keep the existing canonical timestamps without resetting or duplicating the drying timer!
        existing_until = _parse_drying_dt(row["drying_until"])
        existing_start = _parse_drying_dt(row["drying_started_at"])
        existing_temp = int(row["drying_target_temp"]) if row["drying_target_temp"] is not None else None
        is_duplicate_active = (
            existing_until is not None
            and existing_until > now
            and existing_temp == temp_c
            and (
                (existing_start is not None and abs((existing_start - start_dt).total_seconds()) <= 90.0)
                or abs((existing_until - until_dt).total_seconds()) <= 90.0
            )
        )

        if not is_duplicate_active:
            started_iso = start_dt.strftime("%Y-%m-%d %H:%M:%S")
            until_iso = until_dt.strftime("%Y-%m-%d %H:%M:%S")
            await conn.execute(
                """
                UPDATE spools
                SET drying_started_at = ?,
                    drying_until = ?,
                    drying_target_temp = ?,
                    drying_snoozed_until = NULL,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (started_iso, until_iso, temp_c, real_spool_id),
            )
            await conn.commit()

        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (real_spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        serialized = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        await hub.broadcast_raw({"type": "dryer_updated", "action": "start", "spool_id": real_spool_id, "spool": serialized})
        await hub.broadcast("refresh")
        return serialized
    finally:
        await conn.close()


@app.post("/api/spools/{spool_id}/dryer/stop")
async def stop_spool_dryer(spool_id: int, payload: SpoolDryerStopRequest):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        row = await _resolve_dryer_spool_row(conn, spool_id, payload.client_uuid, payload.cloud_spool_id)
        if not row:
            raise HTTPException(status_code=404, detail="Spool not found")
        spool_id = int(row["id"])

        now = datetime.now(timezone.utc)
        preset = get_material_drying_preset(row["material"], settings)

        if payload.complete:
            dt_started = _parse_drying_dt(row["drying_started_at"])
            dt_until = _parse_drying_dt(row["drying_until"])
            dt_comp = _parse_drying_dt(payload.completed_at) if payload.completed_at else None
            eff_now = min(now, dt_comp) if dt_comp is not None else now
            end_dt = min(eff_now, dt_until) if (dt_until is not None and dt_until <= eff_now) else eff_now
            if dt_started is not None:
                if end_dt < dt_started:
                    end_dt = dt_started
                hrs = round(max(0.1, min(72.0, (end_dt - dt_started).total_seconds() / 3600.0)), 1)
            else:
                hrs = round(float(preset["hours"]), 1)
            temp_c = int(row["drying_target_temp"]) if row["drying_target_temp"] is not None else int(preset["temp_c"])
            dried_iso = end_dt.strftime("%Y-%m-%d %H:%M:%S")
            dt_prev = _parse_drying_dt(row["last_dried_at"])
            if dt_prev is None or end_dt >= dt_prev:
                cur_upd = await conn.execute(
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
                    WHERE id = ? AND (drying_until IS NOT NULL OR drying_started_at IS NOT NULL)
                    """,
                    (dried_iso, hrs, temp_c, spool_id),
                )
            else:
                cur_upd = await conn.execute(
                    """
                    UPDATE spools
                    SET drying_started_at = NULL,
                        drying_until = NULL,
                        drying_target_temp = NULL,
                        drying_snoozed_until = NULL,
                        updated_at = datetime('now')
                    WHERE id = ? AND (drying_until IS NOT NULL OR drying_started_at IS NOT NULL)
                    """,
                    (spool_id,),
                )
            if cur_upd.rowcount == 1:
                await conn.execute(
                    """
                    INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c, notes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (spool_id, dried_iso, hrs, temp_c, (payload.notes or "").strip() or None),
                )
            elif dt_comp is not None:
                # Reconcile an earlier offline dryer_stop that arrived after the
                # background loop already auto-completed the expired dryer timer.
                cur_auto = await conn.execute(
                    """
                    SELECT id, dried_at, duration_hours, temp_c
                    FROM spool_drying_logs
                    WHERE spool_id = ? AND notes = 'Auto-completed dryer timer'
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (spool_id,),
                )
                auto_log = await cur_auto.fetchone()
                if auto_log is not None:
                    dt_auto_end = _parse_drying_dt(auto_log["dried_at"])
                    auto_hrs = float(auto_log["duration_hours"] or 0.0)
                    if dt_auto_end is not None and auto_hrs > 0.0:
                        dt_inferred_start = dt_auto_end - timedelta(hours=auto_hrs)
                        if (dt_inferred_start - timedelta(minutes=5)) <= eff_now <= dt_auto_end:
                            real_hrs = round(
                                max(0.1, min(72.0, (eff_now - dt_inferred_start).total_seconds() / 3600.0)),
                                1,
                            )
                            real_iso = eff_now.strftime("%Y-%m-%d %H:%M:%S")
                            await conn.execute(
                                """
                                UPDATE spool_drying_logs
                                SET dried_at = ?, duration_hours = ?, notes = ?
                                WHERE id = ?
                                """,
                                (
                                    real_iso,
                                    real_hrs,
                                    (payload.notes or "").strip() or None,
                                    int(auto_log["id"]),
                                ),
                            )
                            if str(row["last_dried_at"] or "") == str(auto_log["dried_at"] or ""):
                                await conn.execute(
                                    """
                                    UPDATE spools
                                    SET last_dried_at = ?,
                                        last_dried_hours = ?,
                                        updated_at = datetime('now')
                                    WHERE id = ?
                                    """,
                                    (real_iso, real_hrs, spool_id),
                                )
        else:
            await conn.execute(
                """
                UPDATE spools
                SET drying_started_at = NULL,
                    drying_until = NULL,
                    drying_target_temp = NULL,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (spool_id,),
            )

        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        serialized = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        await hub.broadcast_raw({"type": "dryer_updated", "action": "stop", "complete": bool(payload.complete), "spool_id": spool_id, "spool": serialized})
        await hub.broadcast("refresh")
        return serialized
    finally:
        await conn.close()


@app.get("/api/spools/{spool_id}/drying-logs")
async def get_spool_drying_logs(spool_id: int):
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        cur = await conn.execute(
            "SELECT * FROM spool_drying_logs WHERE spool_id = ? ORDER BY dried_at DESC, id DESC LIMIT 100",
            (spool_id,),
        )
        return [dict(r) for r in await cur.fetchall()]
    finally:
        await conn.close()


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


@app.get("/api/drying-logs")
async def get_all_drying_logs(
    spool_id: int | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
):
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        items = await _load_all_drying_logs(conn, spool_id=spool_id, limit=limit)
        total_hours = round(sum(float(x.get("duration_hours") or 0.0) for x in items), 1)
        return {"total": len(items), "total_hours": total_hours, "items": items}
    finally:
        await conn.close()


@app.delete("/api/drying-logs/{log_id}")
async def delete_drying_log(log_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT spool_id FROM spool_drying_logs WHERE id = ?", (log_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Drying entry not found")
        spool_id = int(row["spool_id"])
        await conn.execute("DELETE FROM spool_drying_logs WHERE id = ?", (log_id,))

        cur_latest = await conn.execute(
            "SELECT dried_at, duration_hours, temp_c FROM spool_drying_logs WHERE spool_id = ? ORDER BY dried_at DESC, id DESC LIMIT 1",
            (spool_id,),
        )
        latest = await cur_latest.fetchone()
        await conn.execute(
            """
            UPDATE spools
            SET last_dried_at = ?, last_dried_hours = ?, last_dried_temp = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                latest["dried_at"] if latest else None,
                latest["duration_hours"] if latest else None,
                latest["temp_c"] if latest else None,
                spool_id,
            ),
        )
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True, "spool_id": spool_id}
    finally:
        await conn.close()


class DryingLogsClearRequest(BaseModel):
    spool_id: int | None = None


@app.post("/api/drying-logs/clear")
async def clear_drying_logs(payload: DryingLogsClearRequest | None = None):
    target_sid = payload.spool_id if payload else None
    conn = await get_db()
    try:
        if target_sid is not None:
            cur = await conn.execute("DELETE FROM spool_drying_logs WHERE spool_id = ?", (int(target_sid),))
            deleted = int(cur.rowcount or 0)
            await conn.execute(
                "UPDATE spools SET last_dried_at = NULL, last_dried_hours = NULL, last_dried_temp = NULL, updated_at = datetime('now') WHERE id = ?",
                (int(target_sid),),
            )
        else:
            cur = await conn.execute("DELETE FROM spool_drying_logs")
            deleted = int(cur.rowcount or 0)
            await conn.execute(
                "UPDATE spools SET last_dried_at = NULL, last_dried_hours = NULL, last_dried_temp = NULL, updated_at = datetime('now') WHERE last_dried_at IS NOT NULL"
            )
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "deleted": deleted}


@app.post("/api/spools/{spool_id}/snooze-drying")
async def snooze_spool_drying(spool_id: int, payload: SpoolSnoozeDryingRequest):
    conn = await get_db()
    try:
        if payload.disable_permanently:
            await conn.execute(
                "UPDATE spools SET dry_interval_days = 0, updated_at = datetime('now') WHERE id = ?",
                (spool_id,),
            )
        else:
            until = (datetime.now(timezone.utc) + timedelta(days=max(1, payload.days))).strftime("%Y-%m-%d %H:%M:%S")
            await conn.execute(
                "UPDATE spools SET drying_snoozed_until = ?, updated_at = datetime('now') WHERE id = ?",
                (until, spool_id),
            )
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True}
    finally:
        await conn.close()


@app.delete("/api/spools/{spool_id}")
async def delete_spool(spool_id: int, permanent: bool = False):
    if _is_spool_actively_printing(spool_id):
        raise HTTPException(status_code=409, detail="Cannot delete or archive a spool currently loaded in an active print.")
    conn = await get_db()
    try:
        # Record deleted cloud_spool_id tombstone so Bambu Cloud Filament Manager NEVER resurrects deleted spools!
        cur_cid = await conn.execute("SELECT id, cloud_spool_id FROM spools WHERE id = ?", (spool_id,))
        row_cid = await cur_cid.fetchone()
        if not row_cid:
            raise HTTPException(status_code=404, detail="Spool not found")
        if row_cid["cloud_spool_id"]:
            await conn.execute(
                "INSERT OR IGNORE INTO deleted_cloud_spools (cloud_spool_id) VALUES (?)",
                (int(row_cid["cloud_spool_id"]),),
            )
        await conn.execute("DELETE FROM slot_assignments WHERE spool_id = ?", (spool_id,))
        await conn.execute("UPDATE printers SET mounted_spool_id = NULL, updated_at = datetime('now') WHERE mounted_spool_id = ?", (spool_id,))
        await conn.execute("UPDATE print_queue SET spool_id = NULL WHERE spool_id = ?", (spool_id,))
        if permanent:
            await conn.execute("DELETE FROM spools WHERE id = ?", (spool_id,))
        else:
            await conn.execute(
                """
                UPDATE spools
                SET archived = 1,
                    drying_started_at = NULL,
                    drying_until = NULL,
                    drying_target_temp = NULL,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (spool_id,),
            )
        await conn.commit()
    finally:
        await conn.close()
    await hub.reload_active_printer_meta()
    _trigger_studio_filament_autosync()
    await hub.broadcast("refresh")
    return {"ok": True, "archived": not bool(permanent), "deleted_permanently": bool(permanent)}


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


@app.get("/api/spools/{spool_id}/logs")
async def get_spool_logs(spool_id: int, limit: int = 200):
    conn = await get_db()
    try:
        return await _load_spool_usage_logs(conn, spool_id=spool_id, limit=limit)
    finally:
        await conn.close()


@app.post("/api/slots/assign")
async def assign_slot(payload: SlotAssignRequest):
    is_ext_slot = (int(payload.ams_id), int(payload.slot_id)) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
    conn = await get_db()
    try:
        cur_s = await conn.execute("SELECT id, archived FROM spools WHERE id = ? AND archived = 0", (int(payload.spool_id),))
        if await cur_s.fetchone() is None:
            raise HTTPException(status_code=404, detail="Spool not found")

        if payload.printer_id is not None:
            cur_p = await conn.execute("SELECT id FROM printers WHERE id = ? LIMIT 1", (int(payload.printer_id),))
        else:
            cur_p = await conn.execute("SELECT id FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        if not pr:
            raise HTTPException(status_code=400, detail="No printer configured")

        pr_id = int(pr["id"])
        await _release_spool_from_other_slots(conn, int(payload.spool_id), pr_id, int(payload.ams_id), int(payload.slot_id))
        await conn.execute(
            """
            INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
            VALUES (?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE
            SET spool_id = excluded.spool_id, manual_lock = excluded.manual_lock, updated_at = datetime('now')
            """,
            (pr_id, payload.ams_id, payload.slot_id, payload.spool_id, 1 if payload.manual_lock else 0),
        )
        if is_ext_slot:
            await conn.execute(
                "UPDATE printers SET mounted_spool_id = ?, updated_at = datetime('now') WHERE id = ?",
                (int(payload.spool_id), pr_id),
            )
        ov_all = await _load_ams_slot_overrides(conn)
        ov_k = f"{pr_id}:{int(payload.ams_id)}:{int(payload.slot_id)}"
        if ov_k in ov_all and isinstance(ov_all[ov_k], dict):
            ov_all[ov_k]["dryer_spool_id"] = int(payload.spool_id)
            await _save_ams_slot_overrides(conn, ov_all)
        await conn.commit()
    finally:
        await conn.close()
    # Reassigning a slot while it prints: remember from which layer, so the finished print charges the old spool
    # up to here and the new one after (the print-start snapshot alone would charge everything to the old one).
    sess_a = getattr(hub, "_active_session", None)
    if (
        sess_a is not None
        and not getattr(sess_a, "finalized", True)
        and int(getattr(sess_a, "printer_id", 0) or 0) == int(pr_id)
        and str(hub.state.get("gcode_state") or "").upper() in ("RUNNING", "PAUSE")
    ):
        try:
            pair_a = (int(payload.ams_id), int(payload.slot_id))
            new_sid_a = int(payload.spool_id)
            cur_layer_a = int(hub.state.get("current_layer") or getattr(sess_a, "max_layer", 0) or 0)
            last_sid_a = None
            for _lay_a, _tp_a, _sid_a in reversed(sess_a.assign_log):
                if _tp_a == pair_a:
                    last_sid_a = int(_sid_a)
                    break
            prev_sid_a = last_sid_a if last_sid_a is not None else sess_a.slot_snapshot.get(pair_a)
            if prev_sid_a is None or int(prev_sid_a) != new_sid_a:
                sess_a.assign_log.append((cur_layer_a, pair_a, new_sid_a))
        except (TypeError, ValueError, AttributeError):
            pass
    # Always reload: moving the spool OUT of the external holder (into an AMS slot) also clears
    # printers.mounted_spool_id, and the hub's cached mounted spool would otherwise keep pointing at it.
    await hub.reload_active_printer_meta()
    await hub.broadcast("refresh")
    return {"ok": True}


@app.post("/api/slots/unassign")
async def unassign_slot(payload: SlotUnassignRequest):
    is_ext_slot = (int(payload.ams_id), int(payload.slot_id)) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
    had_pr = False
    conn = await get_db()
    try:
        if payload.printer_id is not None:
            cur_p = await conn.execute("SELECT id FROM printers WHERE id = ? LIMIT 1", (int(payload.printer_id),))
        else:
            cur_p = await conn.execute("SELECT id FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        if pr:
            had_pr = True
            pr_id = int(pr["id"])
            await conn.execute(
                "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                (pr_id, payload.ams_id, payload.slot_id),
            )
            if is_ext_slot:
                await conn.execute(
                    "UPDATE printers SET mounted_spool_id = NULL, updated_at = datetime('now') WHERE id = ?",
                    (pr_id,),
                )
            ov_all = await _load_ams_slot_overrides(conn)
            ov_k = f"{pr_id}:{int(payload.ams_id)}:{int(payload.slot_id)}"
            if ov_k in ov_all:
                ov_all.pop(ov_k, None)
                await _save_ams_slot_overrides(conn, ov_all)
            await conn.commit()
    finally:
        await conn.close()
    if had_pr and is_ext_slot:
        await hub.reload_active_printer_meta()
    await hub.broadcast("refresh")
    return {"ok": True}


# --- Prints History, Favorites, .3mf Download & CSV Export ---


async def _http_csv_download(kind: str, download_filename: str) -> Response:
    conn = await get_db()
    try:
        delim = (await get_setting(conn, "csv_delimiter", ";")) or ";"
    finally:
        await conn.close()
    loop = asyncio.get_running_loop()
    _, raw_bytes, _ = await loop.run_in_executor(
        None, lambda: generate_csv_bytes(get_db_path(), kind=kind, delimiter=delim)
    )
    return Response(
        content=raw_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{download_filename}"'},
    )


@app.get("/api/prints/export/csv")
async def export_prints_csv():
    return await _http_csv_download("prints", "wydruki_historia.csv")


@app.get("/api/spools/export/csv")
async def export_spools_csv():
    return await _http_csv_download("spools", "magazyn_szpul.csv")


@app.get("/api/orders/export/csv")
async def export_orders_csv():
    return await _http_csv_download("orders", "zlecenia_i_roi.csv")


@app.get("/api/prints")
async def list_prints(
    search: str = "",
    status: str = "all",
    source: str = "all",
    favorites_only: bool = False,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    conn = await get_db()
    try:
        clauses = ["1=1"]
        params: list[Any] = []
        if search.strip():
            clauses.append(
                "(LOWER(title) LIKE ? OR LOWER(filename) LIKE ? OR LOWER(COALESCE(filament_type, '')) LIKE ? OR LOWER(COALESCE(notes, '')) LIKE ? OR LOWER(COALESCE(slot_breakdown_json, '')) LIKE ?)"
            )
            q = f"%{search.strip().lower()}%"
            params.extend([q, q, q, q, q])
        if status != "all":
            clauses.append("status = ?")
            params.append(status)
        if source != "all":
            if source == "cloud":
                clauses.append("source IN ('cloud', 'hybrid')")
            else:
                clauses.append("source = ?")
                params.append(source)
        if favorites_only:
            clauses.append("is_favorite = 1")

        where_sql = " AND ".join(clauses)
        cur_cnt = await conn.execute(f"SELECT COUNT(*) AS cnt FROM prints WHERE {where_sql}", params)
        total = int((await cur_cnt.fetchone())["cnt"])

        spools_lookup = await _load_spools_lookup(conn)
        cur = await conn.execute(
            f"""
            SELECT * FROM prints
            WHERE {where_sql}
            ORDER BY COALESCE(completed_at, started_at, created_at) DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
        items = [_serialize_print(r, spools_lookup) for r in await cur.fetchall()]
        return {"total": total, "items": items}
    finally:
        await conn.close()


@app.patch("/api/prints/{print_id}")
async def patch_print(print_id: int, payload: PrintPatchRequest):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Print not found")
        new_status = row["status"]
        if payload.status is not None:
            st_norm = payload.status.strip().lower()
            if st_norm not in ("completed", "failed", "cancelled", "printing"):
                raise HTTPException(status_code=422, detail="Invalid print status (allowed: completed, failed, cancelled, printing)")
            new_status = st_norm
        new_grams = (
            round(float(payload.filament_grams), 2)
            if payload.filament_grams is not None
            else float(row["filament_grams"] or 0.0)
        )
        new_photo_file = row["photo_file"]
        if payload.photo_base64:
            import base64
            raw_b64 = payload.photo_base64.strip()
            if raw_b64.startswith("data:") and "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            try:
                img_bytes = base64.b64decode(raw_b64, validate=True)
            except Exception as exc:
                raise HTTPException(status_code=422, detail=f"Invalid photo_base64 payload: {exc}") from exc
            if len(img_bytes) > 15 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Uploaded photo exceeds 15 MB limit.")
            ext = ".png" if img_bytes.startswith(b"\x89PNG") else (".webp" if img_bytes[:4] == b"RIFF" else ".jpg")
            photos_dir = get_data_dir() / "photos"
            photos_dir.mkdir(parents=True, exist_ok=True)
            fname = f"print_{print_id}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')}{ext}"
            (photos_dir / fname).write_bytes(img_bytes)
            new_photo_file = fname
        elif payload.photo_file is not None:
            leaf = Path(payload.photo_file.strip()).name if payload.photo_file.strip() else ""
            new_photo_file = leaf or None
        purge_val = (
            round(float(payload.purge_grams), 2)
            if payload.purge_grams is not None
            else (row["purge_grams"] if "purge_grams" in row.keys() else 0.0)
        )
        await conn.execute(
            """
            UPDATE prints
            SET is_favorite = ?,
                notes = ?,
                makerworld_url = ?,
                title = ?,
                purge_grams = ?,
                status = ?,
                filament_grams = ?,
                photo_file = ?
            WHERE id = ?
            """,
            (
                (1 if payload.is_favorite else 0) if payload.is_favorite is not None else row["is_favorite"],
                payload.notes if payload.notes is not None else row["notes"],
                payload.makerworld_url if payload.makerworld_url is not None else row["makerworld_url"],
                payload.title.strip() if (payload.title and payload.title.strip()) else row["title"],
                purge_val,
                new_status,
                new_grams,
                new_photo_file,
                print_id,
            ),
        )
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        spools_lookup = await _load_spools_lookup(conn)
        return _serialize_print(await cur2.fetchone(), spools_lookup)
    finally:
        await conn.close()


class ManualPrintCreateRequest(BaseModel):
    title: str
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
    cur_pr = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
    pr_row = await cur_pr.fetchone()
    printer_id = int(pr_row["id"]) if pr_row else None
    if pr_row and pr_row["avg_watts"]:
        watts = float(pr_row["avg_watts"])

    comp_dt = _parse_mobile_op_ts(payload.completed_at) if payload.completed_at else None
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
        unit_cost = float(sp_ser.get("effective_cost_per_kg") or sp_ser.get("cost_per_kg") or default_cost_kg)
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

    # Duplicate comp_dt removed safely below (kept in one place above)
    now_iso = (comp_dt or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S")
    should_deduct = bool(payload.deduct_spool and sp_row is not None and grams > 0.0)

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
            now_iso,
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


@app.post("/api/prints/manual")
async def create_manual_print(payload: ManualPrintCreateRequest):
    conn = await get_db()
    try:
        serialized = await _insert_manual_print_record(conn, payload)
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    if payload.deduct_spool and payload.spool_id and payload.filament_grams > 0:
        _trigger_studio_filament_autosync()
    return {"ok": True, "id": serialized["id"], "print": serialized}


@app.get("/api/prints/{print_id}/download-3mf")
async def download_archived_3mf(print_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT title, filename, archive_3mf_path FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
    finally:
        await conn.close()
    if not row or not row["archive_3mf_path"]:
        raise HTTPException(status_code=404, detail="No archived .3mf file for this print")
    fpath = Path(row["archive_3mf_path"])
    if not fpath.is_file():
        raise HTTPException(status_code=404, detail="The .3mf file no longer exists on disk")
    dl_name = row["filename"] if str(row["filename"] or "").endswith(".3mf") else f"{row['title']}.3mf"
    return FileResponse(fpath, filename=dl_name)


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


@app.post("/api/prints/{print_id}/quick-deduct")
async def quick_deduct_cancelled_print(print_id: int, payload: QuickDeductPrintRequest):
    """One-tap gram deduction for a cancelled/failed print (`[25%] [50%] [75%] [Custom g]`).

    Enforces strict single-deduction (`grams_deducted == 0 -> 1`) so a print can NEVER be deducted twice!
    """
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Print record not found.")
        if str(row["status"] or "") in ("printing", "finalizing"):
            raise HTTPException(
                status_code=409,
                detail="This print is still active. Wait until it finishes before applying quick-deduct.",
            )
        if int(row["grams_deducted"] or 0) == 1:
            spools_lookup = await _load_spools_lookup(conn)
            return {"ok": True, "already_deducted": True, "print": _serialize_print(row, spools_lookup)}

        planned_g = float(row["planned_grams"] or 0.0) if "planned_grams" in row.keys() else 0.0
        breakdown: list[dict[str, Any]] = []
        if row["slot_breakdown_json"]:
            try:
                raw_bd_qd = json.loads(row["slot_breakdown_json"])
                if isinstance(raw_bd_qd, list):
                    breakdown = [b for b in raw_bd_qd if isinstance(b, dict)]
            except Exception:
                breakdown = []
        if planned_g <= 0.0 and breakdown:
            planned_g = sum(float(b.get("planned_grams") or b.get("grams") or 0.0) for b in breakdown)

        if payload.grams is not None:
            target_total_g = round(max(0.0, float(payload.grams)), 2)
        elif payload.percent is not None:
            pct = max(0.0, min(100.0, float(payload.percent)))
            target_total_g = round(planned_g * (pct / 100.0), 2)
        else:
            raise HTTPException(status_code=400, detail="Provide either 'percent' (0-100) or 'grams'.")

        if target_total_g <= 0.0:
            raise HTTPException(
                status_code=400,
                detail="Deducted amount must be greater than 0g (specify custom grams if planned grams is unknown).",
            )

        selected_spool_row = None
        if payload.spool_id is not None:
            cur_chk_sp = await conn.execute("SELECT * FROM spools WHERE id = ? AND archived = 0", (int(payload.spool_id),))
            selected_spool_row = await cur_chk_sp.fetchone()
            if selected_spool_row is None:
                raise HTTPException(status_code=404, detail="Selected spool not found.")

        updated_breakdown: list[dict[str, Any]] = []
        total_cost = 0.0
        deducted_entries: list[tuple[int, float, float]] = []

        if breakdown and payload.spool_id is None:
            plan_sum = sum(float(b.get("planned_grams") or b.get("grams") or 0.0) for b in breakdown)
            for b in breakdown:
                b_copy = dict(b)
                b_plan = float(b.get("planned_grams") or b.get("grams") or 0.0)
                ratio = (b_plan / plan_sum) if plan_sum > 0 else (1.0 / len(breakdown))
                g_part = round(target_total_g * ratio, 2)
                sp_id = b.get("spool_id")
                sr = None
                if sp_id:
                    cur_s = await conn.execute("SELECT id, cost_per_kg FROM spools WHERE id = ? AND archived = 0", (int(sp_id),))
                    sr = await cur_s.fetchone()
                cost_kg = float(sr["cost_per_kg"]) if (sr and sr["cost_per_kg"] is not None) else default_cost_kg
                c_part = round((g_part / 1000.0) * cost_kg, 2)
                b_copy["grams"] = g_part
                b_copy["cost_pln"] = c_part
                updated_breakdown.append(b_copy)
                total_cost = round(total_cost + c_part, 2)
                if sr and g_part > 0:
                    deducted_entries.append((int(sr["id"]), g_part, c_part))

        if not deducted_entries:
            updated_breakdown = []
            total_cost = 0.0
            spool_row = selected_spool_row
            eff_printer_id = row["printer_id"]
            if not eff_printer_id:
                cur_act_p = await conn.execute("SELECT id, mounted_spool_id FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
                act_p = await cur_act_p.fetchone()
                if act_p:
                    eff_printer_id = int(act_p["id"])

            if spool_row is None and eff_printer_id:
                cur_p = await conn.execute("SELECT mounted_spool_id FROM printers WHERE id = ?", (eff_printer_id,))
                pr = await cur_p.fetchone()
                if pr and pr["mounted_spool_id"]:
                    cur_s = await conn.execute("SELECT * FROM spools WHERE id = ? AND archived = 0", (int(pr["mounted_spool_id"]),))
                    spool_row = await cur_s.fetchone()

            if spool_row is None and eff_printer_id:
                cur_sa = await conn.execute(
                    """
                    SELECT s.*, sa.ams_id, sa.slot_id
                    FROM slot_assignments sa
                    JOIN spools s ON s.id = sa.spool_id
                    WHERE sa.printer_id = ? AND s.archived = 0
                    ORDER BY sa.ams_id ASC, sa.slot_id ASC
                    """,
                    (eff_printer_id,),
                )
                sa_rows = await cur_sa.fetchall()
                want_mat = str(row["filament_type"] or "").strip().upper().strip().partition(" ")[0] if row["filament_type"] else ""
                if want_mat:
                    spool_row = next(
                        (
                            sr
                            for sr in sa_rows
                            if str(sr["material"] or "").strip().upper().strip().partition(" ")[0] == want_mat
                        ),
                        None,
                    )
                if spool_row is None and len(sa_rows) == 1:
                    spool_row = sa_rows[0]

            if spool_row is None:
                raise HTTPException(
                    status_code=400,
                    detail="No mounted or assigned spool found to deduct from — select a spool first.",
                )

            cost_kg = float(spool_row["cost_per_kg"]) if spool_row["cost_per_kg"] is not None else default_cost_kg
            total_cost = round((target_total_g / 1000.0) * cost_kg, 2)
            updated_breakdown = [
                {
                    "ams_id": EXTERNAL_AMS_ID,
                    "slot_id": EXTERNAL_SLOT_ID,
                    "slot_label": "Quick Deduct",
                    "grams": target_total_g,
                    "planned_grams": planned_g,
                    "filament_type": spool_row["material"] or (row["filament_type"] or "PLA"),
                    "color": hex6(spool_row["rgba"]),
                    "spool_id": int(spool_row["id"]),
                    "spool_name": format_spool_display_name(spool_row),
                    "filament_label": format_spool_filament_label(spool_row),
                    "cost_pln": total_cost,
                }
            ]
            if target_total_g > 0:
                deducted_entries.append((int(spool_row["id"]), target_total_g, total_cost))

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        cur_claim = await conn.execute(
            "UPDATE prints SET grams_deducted = 1 WHERE id = ? AND grams_deducted = 0",
            (print_id,),
        )
        if cur_claim.rowcount == 0:
            cur_ref = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
            spools_lookup = await _load_spools_lookup(conn)
            return {"ok": True, "already_deducted": True, "print": _serialize_print(await cur_ref.fetchone(), spools_lookup)}

        for sp_id_d, g_used_d, c_used_d in deducted_entries:
            await conn.execute(
                """
                UPDATE spools
                SET weight_used = ROUND(COALESCE(weight_used, 0.0) + ?, 2),
                    grams_used_since_last_weigh = ROUND(COALESCE(grams_used_since_last_weigh, 0.0) + ?, 2),
                    last_used_at = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (g_used_d, g_used_d, now_iso, sp_id_d),
            )
            await conn.execute(
                """
                INSERT INTO spool_usage_logs (
                    spool_id, print_id, printer_id, print_title,
                    grams_used, cost_pln, status, source, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'quick_deduct', ?)
                """,
                (sp_id_d, print_id, row["printer_id"], row["title"], g_used_d, c_used_d, row["status"], now_iso),
            )

        new_fil_type_qd = (updated_breakdown[0].get("filament_type") if updated_breakdown else None) or row["filament_type"]
        new_fil_col_qd = (updated_breakdown[0].get("color") if updated_breakdown else None) or row["filament_color"]
        await conn.execute(
            """
            UPDATE prints
            SET filament_grams = ?,
                cost_pln = ?,
                filament_type = ?,
                filament_color = ?,
                slot_breakdown_json = ?,
                grams_deducted = 1
            WHERE id = ?
            """,
            (target_total_g, total_cost, new_fil_type_qd, new_fil_col_qd, json.dumps(updated_breakdown, ensure_ascii=False), print_id),
        )
        await conn.commit()
        cur_final = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        final_row = await cur_final.fetchone()
        spools_lookup = await _load_spools_lookup(conn)
        actual_deducted_g = round(sum(float(g_d) for _, g_d, _ in deducted_entries), 2)
        _trigger_studio_filament_autosync()
        await hub.broadcast("refresh")
        return {
            "ok": True,
            "already_deducted": False,
            "deducted_grams": actual_deducted_g,
            "recorded_grams": target_total_g,
            "deducted_spool_ids": [int(sp_id_d) for sp_id_d, _, _ in deducted_entries],
            "print": _serialize_print(final_row, spools_lookup),
        }
    finally:
        await conn.close()


# ---------------------------------------------------------------------------------------------------------
# Filament shopping list: what to buy (refill or with spool, how many), from your spools or the colour catalog
# ---------------------------------------------------------------------------------------------------------
class ShoppingItemIn(BaseModel):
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


@app.get("/api/shopping-list")
async def get_shopping_list():
    """The list plus suggestions: spools running low (by the low-spool threshold) that are not on the list yet."""
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM shopping_list ORDER BY bought ASC, id DESC")
        items = [_serialize_shop_item(r) for r in await cur.fetchall()]
        open_items = [i for i in items if not i["bought"]]
        on_list = {_shop_key(i["brand"], i["material"], i["subtype"], i["color_name"]) for i in open_items}
        low_g = max(0.0, _float_set(settings, "low_spool_threshold_g", 100.0))
        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0")
        rows = await cur_s.fetchall()
        cur_arch = await conn.execute("SELECT COUNT(*) FROM spools WHERE archived = 1 AND COALESCE(is_refill, 0) = 0")
        arch_reusable = int((await cur_arch.fetchone())[0] or 0)
        # several spools of the same filament: only suggest when all of them together run low
        groups: dict[str, dict[str, Any]] = {}
        stock_refill_cnt = 0
        stock_spool_cnt = 0
        for r in rows:
            is_ref_r = bool(r["is_refill"]) if "is_refill" in r.keys() and r["is_refill"] is not None else False
            if is_ref_r:
                stock_refill_cnt += 1
            else:
                stock_spool_cnt += 1
            k = _shop_key(r["brand"], r["material"], r["subtype"], r["color_name"])
            rem = max(0.0, float(r["label_weight"] or 1000.0) - float(r["weight_used"] or 0.0))
            g = groups.setdefault(k, {"rem": 0.0, "row": r})
            g["rem"] += rem
        suggestions = []
        if low_g > 0.0:
            for k, g in groups.items():
                r = g["row"]
                if k in on_list or g["rem"] > max(low_g, 250.0):
                    continue
                suggestions.append(
                    {
                        "brand": r["brand"] or "",
                        "material": r["material"] or "",
                        "subtype": r["subtype"] or "",
                        "color_name": r["color_name"] or "",
                        "hex": hex6(r["rgba"]),
                        "is_refill": bool(r["is_refill"]) if "is_refill" in r.keys() and r["is_refill"] is not None else False,
                        "remaining_g": round(g["rem"], 1),
                        "source_spool_id": int(r["id"]),
                    }
                )
        suggestions.sort(key=lambda x: x["remaining_g"])
        summary = {
            "total_rolls": sum(int(i["qty"]) for i in open_items),
            "total_refills": sum(int(i["refill_qty"]) for i in open_items),
            "total_with_spool": sum(int(i["spool_qty"]) for i in open_items),
            "stock_total": len(rows),
            "stock_refills": stock_refill_cnt,
            "stock_with_spool": stock_spool_cnt,
            "archived_reusable_spools": arch_reusable,
        }
        return {"items": items, "suggestions": suggestions, "summary": summary}
    finally:
        await conn.close()


@app.post("/api/shopping-list")
async def add_shopping_item(payload: ShoppingItemIn, request: Request):
    """Adds to the list; merges same unbought filament by summing qty and refill_qty so mixed splits live in one row."""
    eff_qty = payload.quantity if ("quantity" in payload.model_fields_set and payload.quantity is not None and "qty" not in payload.model_fields_set) else payload.qty
    tot_qty, add_rq, add_sq, eff_is_refill = _resolve_shop_split(
        eff_qty, payload.is_refill, payload.refill_qty, payload.spool_qty
    )
    eff_op_id = (payload.op_id or request.headers.get("x-sync-op-id") or "").strip()
    conn = await get_db()
    try:
        bought_int = 1 if payload.bought else 0
        eff_brand = payload.brand.strip() or "Bambu Lab"
        eff_mat = payload.material.strip() or "PLA"
        eff_sub = payload.subtype.strip()
        eff_color = payload.color_name.strip()
        eff_note = (payload.note or payload.notes or "").strip()[:300]
        if eff_op_id:
            await conn.execute("BEGIN IMMEDIATE")
            cur_op = await conn.execute("SELECT op_id FROM processed_sync_ops WHERE op_id = ? LIMIT 1", (eff_op_id,))
            if await cur_op.fetchone():
                cur_dup = await conn.execute(
                    """SELECT * FROM shopping_list WHERE bought = ? AND LOWER(brand) = LOWER(?) AND LOWER(material) = LOWER(?)
                       AND LOWER(subtype) = LOWER(?) AND LOWER(color_name) = LOWER(?) ORDER BY id DESC LIMIT 1""",
                    (bought_int, eff_brand, eff_mat, eff_sub, eff_color),
                )
                dup_row = await cur_dup.fetchone()
                await conn.rollback()
                if dup_row:
                    res_dup = _serialize_shop_item(dup_row)
                    res_dup["deduplicated"] = True
                    return res_dup
                return {"ok": True, "deduplicated": True, "op_id": eff_op_id}
        cur = await conn.execute(
            """SELECT * FROM shopping_list WHERE bought = ? AND LOWER(brand) = LOWER(?) AND LOWER(material) = LOWER(?)
               AND LOWER(subtype) = LOWER(?) AND LOWER(color_name) = LOWER(?) ORDER BY id DESC LIMIT 1""",
            (bought_int, eff_brand, eff_mat, eff_sub, eff_color),
        )
        existing = await cur.fetchone()
        if existing:
            prev_qty = max(1, int(existing["qty"] or 1))
            prev_rq = _row_refill_qty(existing)
            new_qty = min(99, prev_qty + tot_qty)
            new_rq = min(new_qty, prev_rq + add_rq)
            new_is_ref = 1 if (new_rq > 0 and new_rq == new_qty) else 0
            await conn.execute(
                """UPDATE shopping_list
                   SET qty = ?, refill_qty = ?, is_refill = ?,
                       source_spool_id = COALESCE(source_spool_id, ?),
                       note = CASE WHEN COALESCE(note, '') = '' THEN ? ELSE note END,
                       updated_at = datetime('now')
                   WHERE id = ?""",
                (new_qty, new_rq, new_is_ref, payload.source_spool_id, eff_note, existing["id"]),
            )
            item_id = int(existing["id"])
        else:
            rgba = normalize_rgba(payload.color_hex or "#FFFFFF")
            cur_i = await conn.execute(
                """INSERT INTO shopping_list (brand, material, subtype, color_name, rgba, is_refill, qty, refill_qty, label_weight, note, source_spool_id, bought)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    eff_brand,
                    eff_mat,
                    eff_sub,
                    eff_color,
                    rgba,
                    1 if eff_is_refill else 0,
                    tot_qty,
                    add_rq,
                    payload.label_weight,
                    eff_note,
                    payload.source_spool_id,
                    bought_int,
                ),
            )
            item_id = int(cur_i.lastrowid)
        if eff_op_id:
            await conn.execute("INSERT OR IGNORE INTO processed_sync_ops (op_id) VALUES (?)", (eff_op_id,))
        await conn.commit()
        cur_r = await conn.execute("SELECT * FROM shopping_list WHERE id = ?", (item_id,))
        out = _serialize_shop_item(await cur_r.fetchone())
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return out


@app.patch("/api/shopping-list/{item_id}")
async def patch_shopping_item(item_id: int, payload: ShoppingItemPatch):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM shopping_list WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Item not found")
        old_qty = max(1, int(row["qty"] or 1))
        old_rq = _row_refill_qty(row)
        old_sq = max(0, old_qty - old_rq)

        if payload.refill_qty is not None and payload.spool_qty is not None:
            new_qty, new_rq, _, eff_ref = _resolve_shop_split(
                payload.qty or (payload.refill_qty + payload.spool_qty),
                bool(payload.is_refill) if payload.is_refill is not None else (old_rq == old_qty),
                payload.refill_qty,
                payload.spool_qty,
            )
        elif payload.refill_qty is not None:
            new_qty = max(1, min(99, int(payload.qty) if payload.qty is not None else max(old_qty, int(payload.refill_qty))))
            new_rq = max(0, min(new_qty, int(payload.refill_qty)))
            eff_ref = new_rq > 0 and new_rq == new_qty
        elif payload.spool_qty is not None:
            new_qty = max(1, min(99, int(payload.qty) if payload.qty is not None else max(old_qty, int(payload.spool_qty))))
            new_sq = max(0, min(new_qty, int(payload.spool_qty)))
            new_rq = max(0, new_qty - new_sq)
            eff_ref = new_rq > 0 and new_rq == new_qty
        elif payload.is_refill is not None:
            new_qty = max(1, min(99, int(payload.qty) if payload.qty is not None else old_qty))
            new_rq = new_qty if payload.is_refill else 0
            eff_ref = bool(payload.is_refill)
        elif payload.qty is not None:
            new_qty = max(1, min(99, int(payload.qty)))
            if old_rq == old_qty:
                new_rq = new_qty
            elif old_rq == 0:
                new_rq = 0
            else:
                new_rq = min(old_rq, new_qty)
            eff_ref = new_rq > 0 and new_rq == new_qty
        else:
            new_qty = old_qty
            new_rq = old_rq
            eff_ref = new_rq > 0 and old_sq == 0

        await conn.execute(
            "UPDATE shopping_list SET qty = ?, refill_qty = ?, is_refill = ?, bought = ?, note = ?, updated_at = datetime('now') WHERE id = ?",
            (
                new_qty,
                new_rq,
                1 if eff_ref else 0,
                (1 if payload.bought else 0) if payload.bought is not None else row["bought"],
                payload.note.strip()[:300] if payload.note is not None else row["note"],
                item_id,
            ),
        )
        await conn.commit()
        cur_r = await conn.execute("SELECT * FROM shopping_list WHERE id = ?", (item_id,))
        out = _serialize_shop_item(await cur_r.fetchone())
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return out


@app.delete("/api/shopping-list/{item_id}")
async def delete_shopping_item(item_id: int):
    conn = await get_db()
    try:
        await conn.execute("DELETE FROM shopping_list WHERE id = ?", (item_id,))
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True}


@app.post("/api/shopping-list/{item_id}/to-stock")
async def shopping_item_to_stock(item_id: int):
    """Bought: adds `refill_qty` refill spools + `spool_qty` with-spool rolls to inventory, drops the item."""
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur = await conn.execute("SELECT * FROM shopping_list WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Item not found")
        # Claim & delete the item atomically first so concurrent double-clicks never create duplicate spools
        cur_del = await conn.execute("DELETE FROM shopping_list WHERE id = ?", (item_id,))
        if cur_del.rowcount != 1:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Item not found")
        core_w = 250.0
        cost_kg = None
        if row["source_spool_id"]:
            cur_s = await conn.execute("SELECT core_weight, cost_per_kg FROM spools WHERE id = ?", (int(row["source_spool_id"]),))
            src = await cur_s.fetchone()
            if src:
                core_w = _core_weight_or_default(src["core_weight"])
                cost_kg = src["cost_per_kg"]
        tot_qty = max(1, int(row["qty"] or 1))
        rq = _row_refill_qty(row)
        sq = max(0, tot_qty - rq)
        new_ids = []
        # Create `spool_qty` with-spool rolls (is_refill=0) followed by `refill_qty` refills (is_refill=1)
        for is_ref_flag in ([0] * sq) + ([1] * rq):
            cur_i = await conn.execute(
                """INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used,
                                       cost_per_kg, is_rfid, is_refill)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, 0, ?)""",
                (row["brand"], row["material"], row["subtype"], row["color_name"], row["rgba"], float(row["label_weight"] or 1000.0), core_w, cost_kg, is_ref_flag),
            )
            new_ids.append(int(cur_i.lastrowid))
        await conn.commit()
    finally:
        await conn.close()
    _trigger_studio_filament_autosync()
    await hub.broadcast("refresh")
    return {"ok": True, "spool_ids": new_ids, "refill_added": rq, "with_spool_added": sq}


class UsageCorrectionEntry(BaseModel):
    spool_id: int
    grams: float

    @field_validator("grams")
    @classmethod
    def _val_grams(cls, v: float) -> float:
        return _check_finite_float(v, 0.0, 20000.0, "grams")


class UsageCorrectionRequest(BaseModel):
    entries: list[UsageCorrectionEntry]
    # False: the spools were already corrected by hand (weighing / editing) -> only fix the print record & ledger
    adjust_spools: bool = True


@app.get("/api/prints/{print_id}")
async def get_single_print(print_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Print record not found.")
        spools_lookup = await _load_spools_lookup(conn)
        return _serialize_print(row, spools_lookup)
    finally:
        await conn.close()


@app.post("/api/prints/{print_id}/resync-cloud")
async def resync_print_breakdown_from_cloud(print_id: int):
    """Fetch exact per-slot breakdown from Bambu Cloud using the fixed multi-material mapper so users can
    inspect exact PLA vs PETG grams and apply a 1-click correction to an archived print."""
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Print record not found.")
        return await fetch_cloud_breakdown_for_print(conn, row)
    finally:
        await conn.close()


@app.post("/api/prints/{print_id}/correct-usage")
async def correct_print_usage(print_id: int, payload: UsageCorrectionRequest):
    """Fix what a finished print used, per spool. Spools change only by the difference to what was deducted
    before (from the usage ledger), so nothing is ever counted twice; the print's breakdown and ledger are rewritten."""
    if len(payload.entries) > 16:
        raise HTTPException(status_code=400, detail="Too many spools.")
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Print record not found.")
        if str(row["status"] or "") in ("printing", "finalizing"):
            await conn.rollback()
            raise HTTPException(status_code=409, detail="The print is still running or finalizing.")

        new_by_spool: dict[int, float] = {}
        for e in payload.entries:
            new_by_spool[int(e.spool_id)] = round(new_by_spool.get(int(e.spool_id), 0.0) + float(e.grams), 2)
        new_by_spool = {k: v for k, v in new_by_spool.items() if v > 0}

        old_bd: list[dict[str, Any]] = []
        try:
            raw_old_bd = json.loads(row["slot_breakdown_json"] or "[]")
            if isinstance(raw_old_bd, list):
                old_bd = [b for b in raw_old_bd if isinstance(b, dict)]
        except (TypeError, ValueError):
            old_bd = []
        slot_of = {}
        for b in old_bd:
            if b.get("spool_id") is not None:
                try:
                    slot_of[int(b["spool_id"])] = b
                except (TypeError, ValueError):
                    pass

        cur_l = await conn.execute(
            "SELECT spool_id, SUM(grams_used) AS g FROM spool_usage_logs WHERE print_id = ? GROUP BY spool_id", (print_id,)
        )
        old_by_spool = {int(r["spool_id"]): round(float(r["g"] or 0.0), 2) for r in await cur_l.fetchall() if r["spool_id"] is not None}
        # Fallback for legacy / pre-ledger restored prints that had grams_deducted=1 without spool_usage_logs rows:
        if not old_by_spool and int(row["grams_deducted"] or 0) == 1:
            for b in old_bd:
                if b.get("spool_id") is not None and float(b.get("grams") or 0.0) > 0:
                    try:
                        bsid = int(b["spool_id"])
                        old_by_spool[bsid] = round(old_by_spool.get(bsid, 0.0) + float(b["grams"]), 2)
                    except (TypeError, ValueError):
                        pass

        spools: dict[int, Any] = {}
        for sid in set(new_by_spool) | set(old_by_spool):
            cur_s = await conn.execute("SELECT * FROM spools WHERE id = ?", (sid,))
            sr = await cur_s.fetchone()
            if sr is None and sid in new_by_spool:
                await conn.rollback()
                raise HTTPException(status_code=404, detail=f"Spool #{sid} not found.")
            if sr is not None:
                spools[sid] = sr

        # Look up current slot assignments for neutral/accurate slot labels when adding a spool not in old_bd
        cur_sa_map: dict[int, tuple[int, int, str]] = {}
        try:
            pr_id_for_lbl = row["printer_id"]
            ams_type_lbl = "ams_lite"
            if pr_id_for_lbl is not None:
                cur_pt = await conn.execute("SELECT ams_type FROM printers WHERE id = ?", (int(pr_id_for_lbl),))
                rpt = await cur_pt.fetchone()
                if rpt and rpt["ams_type"]:
                    ams_type_lbl = str(rpt["ams_type"])
                cur_sa = await conn.execute(
                    "SELECT spool_id, ams_id, slot_id FROM slot_assignments WHERE printer_id = ?",
                    (int(pr_id_for_lbl),),
                )
            else:
                cur_sa = await conn.execute("SELECT spool_id, ams_id, slot_id FROM slot_assignments")
            for sar in await cur_sa.fetchall():
                if sar["spool_id"] is not None:
                    a_i, s_i = int(sar["ams_id"]), int(sar["slot_id"])
                    cur_sa_map[int(sar["spool_id"])] = (a_i, s_i, format_slot_label(a_i, s_i, ams_type_lbl))
        except Exception:
            pass

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        log_ts = row["completed_at"] or row["started_at"] or now_iso
        new_bd: list[dict[str, Any]] = []
        total_g = 0.0
        total_cost = 0.0
        for sid, g in sorted(new_by_spool.items(), key=lambda kv: -kv[1]):
            sr = spools[sid]
            cost_kg = float(sr["cost_per_kg"]) if sr["cost_per_kg"] is not None else default_cost_kg
            c = round(g / 1000.0 * cost_kg, 2)
            prev = slot_of.get(sid, {})
            sa_info = cur_sa_map.get(sid)
            new_bd.append(
                {
                    "ams_id": prev.get("ams_id", sa_info[0] if sa_info else EXTERNAL_AMS_ID),
                    "slot_id": prev.get("slot_id", sa_info[1] if sa_info else EXTERNAL_SLOT_ID),
                    "slot_label": prev.get("slot_label") or (sa_info[2] if sa_info else "Manual"),
                    "grams": g,
                    "planned_grams": prev.get("planned_grams", g),
                    "filament_type": sr["material"] or "PLA",
                    "color": hex6(sr["rgba"]),
                    "spool_id": sid,
                    "spool_name": format_spool_display_name(sr),
                    "filament_label": format_spool_filament_label(sr),
                    "cost_pln": c,
                    "corrected": True,
                }
            )
            total_g = round(total_g + g, 2)
            total_cost = round(total_cost + c, 2)

        changed: dict[int, float] = {}
        if payload.adjust_spools:
            for sid in spools:
                delta = round(new_by_spool.get(sid, 0.0) - old_by_spool.get(sid, 0.0), 2)
                if abs(delta) < 0.005:
                    continue
                await conn.execute(
                    "UPDATE spools SET weight_used = MAX(0, ROUND(COALESCE(weight_used, 0.0) + ?, 2)), grams_used_since_last_weigh = MAX(0, ROUND(COALESCE(grams_used_since_last_weigh, 0.0) + ?, 2)), updated_at = datetime('now') WHERE id = ?",
                    (delta, delta, sid),
                )
                changed[sid] = delta
        await conn.execute("DELETE FROM spool_usage_logs WHERE print_id = ?", (print_id,))
        for b in new_bd:
            await conn.execute(
                """
                INSERT INTO spool_usage_logs (
                    spool_id, print_id, printer_id, print_title, grams_used, cost_pln, status, source, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'correction', ?)
                """,
                (b["spool_id"], print_id, row["printer_id"], row["title"], b["grams"], b["cost_pln"], row["status"], log_ts),
            )
        new_fil_type = new_bd[0]["filament_type"] if new_bd else row["filament_type"]
        new_fil_col = new_bd[0]["color"] if new_bd else row["filament_color"]
        new_deducted = 1 if (total_g > 0 or str(row["status"] or "").lower() == "completed") else 0
        await conn.execute(
            """
            UPDATE prints
            SET filament_grams = ?,
                cost_pln = ?,
                filament_type = ?,
                filament_color = ?,
                slot_breakdown_json = ?,
                grams_deducted = ?
            WHERE id = ?
            """,
            (total_g, total_cost, new_fil_type, new_fil_col, json.dumps(new_bd, ensure_ascii=False), new_deducted, print_id),
        )
        await conn.commit()
        cur_f = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        final_row = await cur_f.fetchone()
        spools_lookup = await _load_spools_lookup(conn)
    finally:
        await conn.close()
    if changed:
        _trigger_studio_filament_autosync()
    await hub.broadcast("refresh")
    return {"ok": True, "spool_changes": changed, "previous": old_by_spool, "print": _serialize_print(final_row, spools_lookup)}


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


@app.delete("/api/prints/{print_id}")
async def delete_print(print_id: int, restore_grams: bool = False):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur_ct = await conn.execute(
            "SELECT cloud_task_id, subtask_id, status, completed_at, created_at, archive_3mf_path, grams_deducted, slot_breakdown_json FROM prints WHERE id = ?",
            (print_id,),
        )
        row_ct = await cur_ct.fetchone()
        if not row_ct:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Print not found.")
        sess = getattr(hub, "_active_session", None)
        p_status = str(row_ct["status"] or "")
        is_owned_by_live_sess = (
            sess is not None
            and not getattr(sess, "finalized", True)
            and int(getattr(sess, "print_db_id", 0) or 0) == int(print_id)
        )
        is_fresh_finalizing = False
        if p_status == "finalizing":
            dt_fin = parse_iso(row_ct["completed_at"] or row_ct["created_at"])
            is_fresh_finalizing = is_owned_by_live_sess or dt_fin is None or (
                (datetime.now(timezone.utc) - dt_fin).total_seconds() <= 180
            )
        if is_fresh_finalizing or (p_status == "printing" and is_owned_by_live_sess):
            await conn.rollback()
            raise HTTPException(
                status_code=409,
                detail="This print is still running or finalizing. Delete it after it finishes, otherwise its filament usage is lost.",
            )
        # Tombstone every id the Bambu Cloud sync can match on. A LAN-recorded print carries the cloud task id in
        # subtask_id before it gets linked (cloud_task_id), so deleting it early let the next cloud sync re-import
        # the same job as a new print and deduct its grams a second time.
        for tomb in (row_ct["cloud_task_id"], row_ct["subtask_id"]):
            tomb_s = str(tomb or "").strip()
            if tomb_s and tomb_s != "0":
                await conn.execute("INSERT OR REPLACE INTO deleted_cloud_tasks (cloud_task_id) VALUES (?)", (tomb_s,))

        usage_rows = []
        if restore_grams:
            cur = await conn.execute("SELECT spool_id, grams_used FROM spool_usage_logs WHERE print_id = ?", (print_id,))
            usage_rows = await cur.fetchall()
            await conn.execute("DELETE FROM spool_usage_logs WHERE print_id = ?", (print_id,))

        cur_del = await conn.execute("DELETE FROM prints WHERE id = ?", (print_id,))
        if (cur_del.rowcount or 0) != 1:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Print not found.")

        restored_any = False
        if restore_grams:
            restore_pairs: list[tuple[int, float]] = []
            for r in usage_rows:
                g_val = float(r["grams_used"] or 0.0)
                if g_val > 0.0 and r["spool_id"] is not None:
                    restore_pairs.append((int(r["spool_id"]), g_val))
            if not restore_pairs and int(row_ct["grams_deducted"] or 0) == 1 and row_ct["slot_breakdown_json"]:
                try:
                    bd = json.loads(str(row_ct["slot_breakdown_json"]))
                    if isinstance(bd, list):
                        for item in bd:
                            if not isinstance(item, dict):
                                continue
                            sid_b = item.get("spool_id")
                            g_b = float(item.get("grams") or 0.0)
                            if sid_b is not None and math.isfinite(g_b) and g_b > 0.0:
                                restore_pairs.append((int(sid_b), round(g_b, 2)))
                except Exception:
                    pass
            for sid_r, g_val in restore_pairs:
                restored_any = True
                await conn.execute(
                    "UPDATE spools SET weight_used = MAX(0, ROUND(weight_used - ?, 2)), grams_used_since_last_weigh = MAX(0, ROUND(COALESCE(grams_used_since_last_weigh, 0.0) - ?, 2)), updated_at = datetime('now') WHERE id = ?",
                    (g_val, g_val, sid_r),
                )
        await conn.commit()
        _remove_print_owned_files(int(print_id), row_ct["archive_3mf_path"])
        if restored_any:
            _trigger_studio_filament_autosync()
        await hub.broadcast("refresh")
        return {"ok": True}
    except HTTPException:
        raise
    except Exception:
        try:
            await conn.rollback()
        except Exception:
            pass
        raise
    finally:
        await conn.close()


# --- Notifications Routes ---


@app.get("/api/notifications")
async def get_notifications():
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT 50")
        items = [dict(r) for r in await cur.fetchall()]
        cur_u = await conn.execute("SELECT COUNT(*) AS cnt FROM notifications WHERE is_read = 0")
        unread = int((await cur_u.fetchone())["cnt"] or 0)
        return {"unread": unread, "items": items}
    finally:
        await conn.close()


@app.post("/api/notifications/read-all")
async def mark_all_notifications_read():
    conn = await get_db()
    try:
        await conn.execute("UPDATE notifications SET is_read = 1 WHERE is_read = 0")
        await conn.commit()
        return {"ok": True}
    finally:
        await conn.close()


@app.delete("/api/notifications")
async def clear_notifications():
    conn = await get_db()
    try:
        await conn.execute("DELETE FROM notifications")
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True}
    finally:
        await conn.close()


@app.post("/api/notifications/test")
async def send_test_notification():
    bed_c = hub.state.get("bed_temp") or 0.0
    pct = hub.state.get("progress_pct") or 0
    conn = await get_db()
    try:
        lang_now = str(await get_setting(conn, "language", "en") or "en").lower()
    finally:
        await conn.close()
    is_pl = lang_now == "pl"
    state_lbl = hub.state.get("state_pl") or ("Gotowa" if is_pl else "Ready")
    p_name = hub.state.get("name") or hub.state.get("model") or "3D Printer"
    notif = await emit_notification(
        category="system",
        severity="success",
        title="🔔 Test powiadomień SpoolPilot" if is_pl else "🔔 SpoolPilot Notification Test",
        body=(
            f"Działa! {p_name}: {state_lbl} ({pct}%), stół {bed_c:.1f}°C."
            if is_pl
            else f"Notifications active! {p_name}: {state_lbl} ({pct}%), bed {bed_c:.1f}°C."
        ),
        broadcast_ws_cb=hub.broadcast_raw,
        force_deliver=True,
    )
    return {"ok": True, "notification": notif}


# --- Cloud & Settings Routes ---


@app.post("/api/cloud/sync")
async def trigger_cloud_sync():
    res = await sync_cloud_tasks(
        broadcast_cb=lambda: hub.broadcast("refresh"),
        full_history=False,
        on_spools_deducted_cb=lambda: _run_studio_filament_sync(force=False),
    )
    # Manual Cloud Sync ALWAYS also synchronizes Bambu Handy / Studio Cloud Filament Manager spools
    # (even when no new print was deducted during this sync!).
    if isinstance(res, dict) and res.get("ok") and not res.get("spools_deducted"):
        try:
            fm_res = await sync_cloud_filament_manager(force=False)
            res["cloud_filament_manager"] = fm_res
            if fm_res.get("imported", 0) > 0:
                await hub.broadcast("refresh")
        except Exception as exc:
            res["cloud_filament_manager"] = {"ok": False, "error": str(exc)}
    elif isinstance(res, dict) and "cloud_filament_manager" not in res:
        res["cloud_filament_manager"] = get_last_filament_manager_sync_info()
    return res


@app.post("/api/cloud/import-full-history")
async def trigger_full_cloud_history_import():
    """Paginate through ALL Bambu Cloud tasks (all pages), importing rich metadata & S3 covers."""
    return await sync_cloud_tasks(
        broadcast_cb=lambda: hub.broadcast("refresh"),
        full_history=True,
        on_spools_deducted_cb=lambda: _run_studio_filament_sync(force=False),
    )


@app.get("/api/cloud/slicer-settings")
async def cloud_slicer_presets():
    conn = await get_db()
    try:
        token = await get_setting(conn, "bambu_cloud_token")
        region = await get_setting(conn, "bambu_cloud_region", "global") or "global"
    finally:
        await conn.close()
    if not token:
        return {"filament": [], "print": [], "printer": []}
    return await get_cloud_slicer_settings(token, region)


# --- Bambu Studio Local Integration Routes ---


class StudioOpenRequest(BaseModel):
    project_path: str | None = None
    slicer_id: str | None = None


class SlicerExportRequest(BaseModel):
    slicers: list[str] | None = None


@app.get("/api/slicers/overview")
async def slicers_overview():
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur_p = await conn.execute("SELECT driver_type FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
    finally:
        await conn.close()
    drv = normalize_driver_type(pr["driver_type"] if (pr and "driver_type" in pr.keys()) else "bambu")
    pref = settings.get("preferred_slicer") or "auto"
    installed = detect_installed_slicers()
    resolved = resolve_preferred_slicer(pref, drv)
    return {
        "ok": True,
        "preferred_slicer": pref,
        "resolved_slicer": resolved,
        "active_driver_type": drv,
        "slicers": installed,
    }


@app.post("/api/slicers/open")
async def api_open_in_universal_slicer(payload: StudioOpenRequest):
    conn = await get_db()
    try:
        _, ams_spools, settings = await _load_serialized_spools(conn)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
    finally:
        await conn.close()
    p_ser = _serialize_printer_row(pr)
    chosen = payload.slicer_id or settings.get("preferred_slicer") or "auto"
    paths = [payload.project_path] if payload.project_path else []
    res = await asyncio.get_running_loop().run_in_executor(
        None,
        lambda: open_in_slicer(
            paths,
            slicer_id=chosen,
            active_driver_type=p_ser["driver_type"],
            active_spools=ams_spools,
            inject_spools=_bool_set(settings, "studio_inject_ams_spools", True),
            printer_spec=p_ser["spec"],
        ),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Failed to launch desktop slicer.")
    return res


@app.post("/api/slicers/export-spools")
async def api_export_spools_to_slicers(payload: SlicerExportRequest | None = None):
    conn = await get_db()
    try:
        all_spools, _, settings = await _load_serialized_spools(conn)
        uid = settings.get("bambu_cloud_uid")
        has_cloud_tok = bool((settings.get("bambu_cloud_token") or "").strip())
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        active_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
    finally:
        await conn.close()
    targets = payload.slicers if (payload and payload.slicers) else None
    res = await asyncio.get_running_loop().run_in_executor(
        None,
        lambda: export_spools_to_all_slicers(
            all_spools,
            bambu_uid=uid,
            include_remaining_in_name=False,
            target_slicers=targets,
            printer_spec=active_spec,
        ),
    )
    if has_cloud_tok and isinstance(res, dict):
        try:
            res["cloud_filament_manager"] = await sync_cloud_filament_manager(force=True)
            if (res["cloud_filament_manager"] or {}).get("imported", 0) > 0:
                await hub.broadcast("refresh")
        except Exception as exc:
            res["cloud_filament_manager"] = {"ok": False, "error": str(exc)}
    return res


@app.get("/api/studio/overview")
async def studio_overview():
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        energy_rate = _float_set(settings, "energy_cost_per_kwh", 1.15)
        avg_watts = _float_set(settings, "printer_avg_watts", 95.0)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        _, assignments_by_spool = await _build_slots_view(
            conn, pr, default_cost_kg, settings
        )
        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        spools = [_serialize_spool(r, default_cost_kg, assignments_by_spool, settings) for r in await cur_s.fetchall()]
    finally:
        await conn.close()

    return await asyncio.get_running_loop().run_in_executor(
        None,
        get_bambu_studio_overview,
        spools,
        default_cost_kg,
        energy_rate,
        avg_watts,
    )


@app.get("/api/studio/sync-status")
async def studio_filament_sync_status():
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
    finally:
        await conn.close()
    exe = find_bambu_studio_exe()
    uid = settings.get("bambu_cloud_uid")
    targets = detect_bambu_studio_user_targets(bambu_uid=uid)
    last_at = settings.get("last_studio_sync_at") or settings.get("last_studio_filament_sync_at") or ""
    last_cnt = _int_set(settings, "last_studio_sync_count", _int_set(settings, "last_studio_filament_sync_count", 0))
    return {
        "ok": True,
        "installed": exe is not None,
        "exe_path": str(exe) if exe else None,
        "studio_auto_sync_spools": _bool_set(settings, "studio_auto_sync_spools", True),
        "studio_sync_interval_min": _int_set(settings, "studio_sync_interval_min", 15),
        "studio_weight_in_preset_name": False,
        "last_studio_sync_at": last_at,
        "last_studio_filament_sync_at": last_at,
        "last_studio_sync_count": last_cnt,
        "last_studio_filament_sync_count": last_cnt,
        "target_folders": [str(f_dir) for _, f_dir, _ in targets],
        "cloud_filament_manager": get_last_filament_manager_sync_info(),
    }


@app.post("/api/studio/open")
async def studio_open(payload: StudioOpenRequest):
    return await api_open_in_universal_slicer(payload)


@app.post("/api/studio/analyze-3mf")
async def studio_analyze_3mf(file: UploadFile = File(...)):
    content = await _read_upload_capped(
        file,
        120 * 1024 * 1024,
        status_code=413,
        detail="The .3mf file exceeds the 120 MB limit",
    )
    if not content or len(content) < 64:
        raise HTTPException(status_code=400, detail="Empty or corrupted .3mf file")
    conn = await get_db()
    try:
        spools, _, settings = await _load_serialized_spools(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        energy_rate = _float_set(settings, "energy_cost_per_kwh", 1.15)
        avg_watts = _float_set(settings, "printer_avg_watts", 95.0)
    finally:
        await conn.close()

    try:
        return await asyncio.get_running_loop().run_in_executor(
            None,
            analyze_uploaded_3mf_bytes,
            content,
            file.filename or "projekt.3mf",
            spools,
            default_cost_kg,
            energy_rate,
            avg_watts,
        )
    except ValueError as vexc:
        raise HTTPException(status_code=400, detail=str(vexc)) from vexc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse the .3mf file: {exc}") from exc


# --- Standalone Mobile APK Sync & Installers Download Routes ---


class MobilePendingOp(BaseModel):
    op_id: str | None = None
    ts: str | int | float | None = None
    kind: str  # "dry" | "dryer_start" | "dryer_stop" | "delete_drying_log" | "weigh" | "slot" | "maint_done" | "spool_create" | "spool_update" | "spool_refill" | "spool_restore" | "spool_delete" | "dry_snooze" | "queue_del" | "bookmark_add" | "bookmark_del" | "print_quick_deduct" | "print_fav" | "mount_spool" | "clear_plate"
    spool_id: int | None = 0
    printer_id: int | None = None
    client_temp_id: int | None = None
    client_uuid: str | None = None
    cloud_spool_id: int | None = None
    print_id: int | None = None
    cloud_task_id: str | None = None
    is_favorite: bool | None = None
    is_refill: bool | None = None
    deduct_percent: float | None = None
    deduct_grams: float | None = None
    maint_id: int | None = None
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
    platform: str | None = None
    external_id: str | None = None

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


@app.post("/api/mobile/sync-ops")
async def apply_mobile_pending_ops(payload: MobileSyncOpsPayload):
    """Idempotent offline queue processor with `op_id` deduplication, `client_temp_id -> real_db_id` remapping,
    and `updated_at` stale-write guard so offline mobile ops NEVER duplicate or overwrite newer PC print deductions!"""
    async with _get_mobile_sync_ops_lock():
        return await _apply_mobile_pending_ops_locked(payload)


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


async def _apply_mobile_pending_ops_locked(payload: MobileSyncOpsPayload):
    applied = 0
    skipped_duplicates = 0
    skipped_stale = 0
    temp_id_map: dict[int, int] = {}
    batch_created_spools: set[int] = set()
    unapplied_op_ids: list[str] = []
    failed_op_ids: list[str] = []
    rejected_op_ids: list[str] = []

    pre_batch_updated: dict[int, datetime] = {}
    cloud_synced_before_batch = False
    needs_cloud_pre_sync = any(
        op.kind in ("weigh", "spool_weigh", "spool_update", "spool_finish", "print_quick_deduct") for op in payload.ops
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

    if needs_cloud_pre_sync and s_en and s_tok:
        try:
            await sync_cloud_tasks(
                broadcast_cb=lambda: hub.broadcast("refresh"),
                on_spools_deducted_cb=lambda: _run_studio_filament_sync(force=False),
            )
            cloud_synced_before_batch = True
        except Exception as exc:
            logger.debug("Pre-sync_ops cloud sync skipped: %s", exc)

    async def _is_op_processed(oid: str) -> bool:
        c = await get_db()
        try:
            cur = await c.execute("SELECT 1 FROM processed_sync_ops WHERE op_id = ? LIMIT 1", (oid,))
            return (await cur.fetchone()) is not None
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

    async def _resolve_existing_spool_id(
        c_uuid_in: str,
        c_cid_in: Any,
        tray_uuid_in: str = "",
        tag_uid_in: str = "",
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
        finally:
            await c_chk.close()
        return None

    for op in payload.ops:
        op_id = (op.op_id or "").strip()
        try:
            if op_id and await _is_op_processed(op_id):
                # On a retried batch where spool_create was already processed, still populate temp_id_map so
                # subsequent dependent ops (weigh/slot/dry) referencing the negative temp ID can resolve it!
                if op.kind == "spool_create" and isinstance(op.spool_data, dict):
                    dup_uuid = (op.client_uuid or op.spool_data.get("client_uuid") or "").strip()
                    dup_cid = op.cloud_spool_id or op.spool_data.get("cloud_spool_id")
                    dup_real_id = await _resolve_existing_spool_id(dup_uuid, dup_cid)
                    if dup_real_id is not None:
                        if op.client_temp_id is not None:
                            temp_id_map[int(op.client_temp_id)] = dup_real_id
                        if op.spool_id and op.spool_id != dup_real_id:
                            temp_id_map[int(op.spool_id)] = dup_real_id
                skipped_duplicates += 1
                continue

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
                        if dt_last_dried is not None and dt_last_dried > (op_dt + timedelta(seconds=30)):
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
                await snooze_spool_drying(int(eff_spool_id), SpoolSnoozeDryingRequest(days=max(1, min(3650, int(op.snooze_days or 3)))))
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
                    await weigh_spool(
                        int(eff_spool_id),
                        SpoolWeighRequest(
                            gross_weight_g=float(eff_gross) if eff_gross is not None else None,
                            remaining_filament_g=float(op.remaining_filament_g) if op.remaining_filament_g is not None else None,
                            core_weight_g=float(op.core_weight_g) if op.core_weight_g is not None else None,
                        ),
                    )
                    applied += 1
            elif op.kind == "slot" and op.ams_id is not None and op.slot_id is not None:
                target_pr_id = op.printer_id or active_printer_id
                is_ext_slot = (int(op.ams_id), int(op.slot_id)) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
                if eff_spool_id and eff_spool_id > 0:
                    if op.printer_id and op.printer_id != active_printer_id:
                        c_sl = await get_db()
                        try:
                            cur_p_chk = await c_sl.execute("SELECT id FROM printers WHERE id = ?", (int(op.printer_id),))
                            if await cur_p_chk.fetchone() is None:
                                raise HTTPException(status_code=404, detail="Printer not found")
                            cur_s_chk = await c_sl.execute("SELECT id FROM spools WHERE id = ? AND archived = 0", (int(eff_spool_id),))
                            if await cur_s_chk.fetchone() is None:
                                raise HTTPException(status_code=404, detail="Spool not found")
                            await _release_spool_from_other_slots(c_sl, int(eff_spool_id), int(op.printer_id), int(op.ams_id), int(op.slot_id))
                            await c_sl.execute(
                                """
                                INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
                                VALUES (?, ?, ?, ?, 1, datetime('now'))
                                ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE
                                SET spool_id = excluded.spool_id, manual_lock = 1, updated_at = datetime('now')
                                """,
                                (int(op.printer_id), int(op.ams_id), int(op.slot_id), int(eff_spool_id)),
                            )
                            if is_ext_slot:
                                await c_sl.execute(
                                    "UPDATE printers SET mounted_spool_id = ?, updated_at = datetime('now') WHERE id = ?",
                                    (int(eff_spool_id), int(op.printer_id)),
                                )
                            await c_sl.commit()
                            applied += 1
                        finally:
                            await c_sl.close()
                        await hub.reload_active_printer_meta()
                        await hub.broadcast("refresh")
                    else:
                        await assign_slot(
                            SlotAssignRequest(ams_id=op.ams_id, slot_id=op.slot_id, spool_id=int(eff_spool_id), manual_lock=True)
                        )
                        applied += 1
                elif target_pr_id is not None:
                    c_un = await get_db()
                    try:
                        await c_un.execute(
                            "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                            (int(target_pr_id), int(op.ams_id), int(op.slot_id)),
                        )
                        if is_ext_slot:
                            await c_un.execute(
                                "UPDATE printers SET mounted_spool_id = NULL, updated_at = datetime('now') WHERE id = ?",
                                (int(target_pr_id),),
                            )
                        await c_un.commit()
                    finally:
                        await c_un.close()
                    if is_ext_slot and target_pr_id == active_printer_id:
                        await hub.reload_active_printer_meta()
                    await hub.broadcast("refresh")
                    applied += 1
                else:
                    unapplied_op_ids.append(op_id)
                    continue
            elif op.kind == "mount_spool":
                target_pr_id = op.printer_id or active_printer_id
                mount_sid = int(eff_spool_id) if (eff_spool_id and eff_spool_id > 0) else None
                await _set_printer_mounted_spool(target_pr_id, mount_sid)
                applied += 1
            elif op.kind == "maint_done" and op.maint_id:
                await perform_maintenance_item(op.maint_id, MaintenancePerformRequest(notes=op.notes or "Completed on Android Companion"))
                applied += 1
            elif op.kind == "clear_plate":
                cp_kwargs: dict[str, Any] = {"washed_pei": bool(op.notes == "washed")}
                if op.printer_id is not None and "printer_id" in getattr(hub.acknowledge_plate_cleared, "__code__", type("_", (), {"co_varnames": ()})()).co_varnames:
                    cp_kwargs["printer_id"] = op.printer_id
                await hub.acknowledge_plate_cleared(**cp_kwargs)
                applied += 1
            elif op.kind == "spool_create" and isinstance(op.spool_data, dict):
                sdata = _sanitize_mobile_spool_dict(dict(op.spool_data))
                c_uuid = (op.client_uuid or sdata.get("client_uuid") or "").strip()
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
                )
                if existing_real_id is not None:
                    real_id = existing_real_id
                    skipped_duplicates += 1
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
                if (weight_keys & set(sdata.keys())) and await _is_stale_spool_write(int(eff_spool_id), op.ts):
                    skipped_stale += 1
                    for wk in weight_keys:
                        sdata.pop(wk, None)
                update_fields = {k: v for k, v in sdata.items() if k in SpoolUpdate.model_fields}
                if update_fields:
                    await update_spool(int(eff_spool_id), SpoolUpdate(**update_fields))
                    applied += 1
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
                    if await _is_stale_spool_write(int(fin_target_id), op.ts):
                        skipped_stale += 1
                    else:
                        c_chk = await get_db()
                        try:
                            ex = await (await c_chk.execute("SELECT id FROM spools WHERE id = ? LIMIT 1", (int(fin_target_id),))).fetchone()
                        finally:
                            await c_chk.close()
                        if ex:
                            await finish_spool(int(fin_target_id))
                            applied += 1
                        else:
                            if op_id:
                                unapplied_op_ids.append(op_id)
                            continue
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
                    if await _is_stale_spool_write(int(del_target_id), op.ts):
                        skipped_stale += 1
                    else:
                        c_chk = await get_db()
                        try:
                            ex = await (await c_chk.execute("SELECT id FROM spools WHERE id = ? LIMIT 1", (int(del_target_id),))).fetchone()
                        finally:
                            await c_chk.close()
                        if ex:
                            await delete_spool(int(del_target_id), permanent=bool(op.permanent))
                            applied += 1
                        else:
                            if op_id:
                                unapplied_op_ids.append(op_id)
                            continue
                else:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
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
            elif op.kind == "print_fav" and op.is_favorite is not None and (op.print_id or op.cloud_task_id):
                target_pid_fav: int | None = None
                c_pf = await get_db()
                try:
                    if op.print_id:
                        cur_pf = await c_pf.execute("SELECT id FROM prints WHERE id = ? LIMIT 1", (int(op.print_id),))
                        r_pf = await cur_pf.fetchone()
                        if r_pf:
                            target_pid_fav = int(r_pf["id"])
                    if target_pid_fav is None and op.cloud_task_id:
                        cur_pf2 = await c_pf.execute("SELECT id FROM prints WHERE cloud_task_id = ? LIMIT 1", (str(op.cloud_task_id),))
                        r_pf2 = await cur_pf2.fetchone()
                        if r_pf2:
                            target_pid_fav = int(r_pf2["id"])
                finally:
                    await c_pf.close()
                if target_pid_fav is None:
                    if op_id:
                        unapplied_op_ids.append(op_id)
                    continue
                await patch_print(int(target_pid_fav), PrintPatchRequest(is_favorite=bool(op.is_favorite)))
                applied += 1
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
            elif op.kind == "queue_del" and op.queue_id:
                await delete_from_print_queue(int(op.queue_id))
                applied += 1
            elif op.kind == "queue_add" and isinstance(op.queue_data, dict):
                qdata = dict(op.queue_data)
                if eff_spool_id and eff_spool_id > 0:
                    qdata["spool_id"] = int(eff_spool_id)
                elif qdata.get("spool_id") is not None:
                    try:
                        nested_sid = int(qdata["spool_id"])
                        mapped_sid = temp_id_map.get(nested_sid, nested_sid)
                        if mapped_sid < 0:
                            if op_id:
                                unapplied_op_ids.append(op_id)
                            continue
                        qdata["spool_id"] = int(mapped_sid)
                    except (TypeError, ValueError):
                        pass
                await add_to_print_queue(QueueAddPayload(**{k: v for k, v in qdata.items() if k in QueueAddPayload.model_fields}))
                applied += 1
            elif op.kind == "queue_patch" and op.queue_id and isinstance(op.queue_data, dict):
                qdata = dict(op.queue_data)
                if eff_spool_id and eff_spool_id > 0:
                    qdata["spool_id"] = int(eff_spool_id)
                elif qdata.get("spool_id") is not None:
                    try:
                        nested_sid = int(qdata["spool_id"])
                        mapped_sid = temp_id_map.get(nested_sid, nested_sid)
                        if mapped_sid < 0:
                            if op_id:
                                unapplied_op_ids.append(op_id)
                            continue
                        qdata["spool_id"] = int(mapped_sid)
                    except (TypeError, ValueError):
                        pass
                await patch_print_queue_item(int(op.queue_id), QueuePatchPayload(**{k: v for k, v in qdata.items() if k in QueuePatchPayload.model_fields}))
                applied += 1
            elif op.kind == "queue_move" and op.queue_id and op.direction:
                await move_print_queue_item(int(op.queue_id), QueueMovePayload(direction=str(op.direction)))
                applied += 1
            elif op.kind == "queue_complete" and op.queue_id:
                await complete_print_queue_item(
                    int(op.queue_id),
                    QueueCompletePayload(
                        deduct_spool=True if op.complete is None else bool(op.complete),
                        actual_grams=op.deduct_grams,
                    ),
                )
                applied += 1
            elif op.kind == "queue_clear":
                await clear_print_queue(QueueClearPayload(mode=str(op.mode or "all")))
                applied += 1
            elif op.kind == "drying_clear":
                await clear_drying_logs(DryingLogsClearRequest(spool_id=int(eff_spool_id) if (eff_spool_id and eff_spool_id > 0) else None))
                applied += 1
            elif op.kind == "maint_add" and isinstance(op.maint_data, dict):
                await create_maintenance_item(
                    MaintenanceCreateRequest(**{k: v for k, v in op.maint_data.items() if k in MaintenanceCreateRequest.model_fields})
                )
                applied += 1
            elif op.kind == "maint_patch" and op.maint_id and isinstance(op.maint_data, dict):
                await update_maintenance_item(
                    int(op.maint_id),
                    MaintenanceUpdateRequest(**{k: v for k, v in op.maint_data.items() if k in MaintenanceUpdateRequest.model_fields}),
                )
                applied += 1
            elif op.kind == "maint_del" and op.maint_id:
                await delete_maintenance_item(int(op.maint_id))
                applied += 1
            elif op.kind == "print_manual" and isinstance(op.print_data, dict):
                pdata = dict(op.print_data)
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
                await create_manual_print(
                    ManualPrintCreateRequest(**{k: v for k, v in pdata.items() if k in ManualPrintCreateRequest.model_fields})
                )
                applied += 1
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


async def _request_has_pair_auth(request: Request) -> bool:
    """Loopback clients, or a paired phone sending `Authorization: Bearer <mobile pair token>`."""
    if _is_local_request(request):
        return True
    auth = (request.headers.get("authorization") or "").strip()
    if not auth.lower().startswith("bearer "):
        return False
    supplied = auth[7:].strip()
    if not supplied:
        return False
    conn = await get_db()
    try:
        saved = (await get_setting(conn, "mobile_pair_token", "") or "").strip()
    finally:
        await conn.close()
    return bool(saved) and hmac.compare_digest(supplied.encode(), saved.encode())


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


@app.get("/api/mobile/bundle")
async def get_mobile_standalone_bundle(request: Request, lang: str = ""):
    bundle = await _build_mobile_standalone_bundle(port=_resolve_server_port(request), lang=lang)
    if not await _request_has_pair_auth(request):
        _redact_bundle_account_secrets(bundle)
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
            cur_q = await conn.execute("SELECT * FROM print_queue ORDER BY status DESC, priority DESC, id DESC")
            queue_items = [dict(r) for r in await cur_q.fetchall()]
            cur_lib = await conn.execute("SELECT * FROM model_library ORDER BY id DESC")
            lib_items = [dict(r) for r in await cur_lib.fetchall()]
            cur_ord = await conn.execute("SELECT * FROM client_orders ORDER BY id DESC")
            ord_items = [dict(r) for r in await cur_ord.fetchall()]
            cur_bm = await conn.execute("SELECT * FROM saved_models ORDER BY id DESC")
            bookmarks_items = [_serialize_saved_bookmark(r) for r in await cur_bm.fetchall()]
        else:
            cur_pr = await conn.execute(
                "SELECT * FROM prints ORDER BY COALESCE(completed_at, started_at, created_at) DESC, id DESC LIMIT 400"
            )
            prints = [_serialize_print(r, spools_lookup_mob) for r in await cur_pr.fetchall()]
            drying_logs = await _load_all_drying_logs(conn, limit=150)
            spool_usage_logs = await _load_spool_usage_logs(conn, spool_id=None, limit=600)
            cur_q = await conn.execute("SELECT * FROM print_queue ORDER BY status DESC, priority DESC, id DESC LIMIT 50")
            queue_items = [dict(r) for r in await cur_q.fetchall()]
            cur_lib = await conn.execute("SELECT * FROM model_library ORDER BY id DESC LIMIT 40")
            lib_items = [dict(r) for r in await cur_lib.fetchall()]
            cur_ord = await conn.execute("SELECT * FROM client_orders ORDER BY id DESC LIMIT 40")
            ord_items = [dict(r) for r in await cur_ord.fetchall()]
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
        maint_logs: list[dict[str, Any]] = []
        if full_export:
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
        lib_enriched = [_enrich_library_item(li, active_spools, settings, printer_spec=active_printer_cfg["spec"]) for li in lib_items]
        gamif_on = _bool_set(settings, "gamification_enabled", True)
        ui_lang = (lang or settings.get("language") or "en").strip()
        active_print_filament = _compute_active_print_filament(hub.state, slots, active_spools, prints, lang=ui_lang, settings=settings)
        cur_ai_logs = await conn.execute("SELECT * FROM ai_guard_logs ORDER BY id DESC LIMIT 6")
        ai_guard_logs_recent = [
            {**dict(r), "photo_url": f"/photos/{r['photo_file']}" if r["photo_file"] else None}
            for r in await cur_ai_logs.fetchall()
        ]
        cur_dis = await conn.execute("SELECT model_key FROM dismissed_recommendations")
        dis_keys = {str(r["model_key"]) for r in await cur_dis.fetchall()}
        cur_del_cs = await conn.execute("SELECT cloud_spool_id FROM deleted_cloud_spools")
        deleted_cloud_spool_ids = [int(r["cloud_spool_id"]) for r in await cur_del_cs.fetchall() if r["cloud_spool_id"]]
        cur_del_ct = await conn.execute("SELECT cloud_task_id FROM deleted_cloud_tasks")
        deleted_cloud_task_ids = [str(r["cloud_task_id"]) for r in await cur_del_ct.fetchall() if r["cloud_task_id"]]
        off_rec = build_offline_curated_recommendations(
            spools=active_spools,
            prints=prints,
            orders=ord_items,
            motogodziny=_compute_printer_total_hours(pr),
            preferred_themes_csv=settings.get("rec_preferred_themes") or "",
            dismissed_keys=dis_keys,
            default_cost_kg=default_cost_kg,
            gamification_enabled=gamif_on,
            lang=ui_lang,
        )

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
        return {
            "version": app.version,
            "app_name": "SpoolPilot",
            "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "lan_base_url": f"http://{get_local_lan_ip()}:{port}",
            "has_configured_printer": pr is not None,
            "deleted_cloud_spool_ids": deleted_cloud_spool_ids,
            "deleted_cloud_task_ids": deleted_cloud_task_ids,
            "printer": active_printer_cfg,
            "active_print_filament": active_print_filament,
            "ai_guard": ai_camera_guard.last_result,
            "ai_guard_logs": ai_guard_logs_recent,
            "printer_config": active_printer_cfg,
            "printers_list": printers_list,
            "hardware_catalog": _hardware_catalog_dict(),
            "catalog_colors": catalog_colors,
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
                "auto_finish_photo": _bool_set(settings, "auto_finish_photo", True),
                "auto_clear_finished_after_cooldown": _bool_set(settings, "auto_clear_finished_after_cooldown", True),
                "blink_led_on_finish": _bool_set(settings, "blink_led_on_finish", False),
                "active_fan_until_bed_cooled": _bool_set(settings, "active_fan_until_bed_cooled", False),
                "disable_ams_auto_unload": _bool_set(settings, "disable_ams_auto_unload", False),
                "prints_since_pei_wash": _int_set(settings, "prints_since_pei_wash", 0),
                "low_spool_threshold_g": _float_set(settings, "low_spool_threshold_g", 100.0),
                "notify_low_spool": _bool_set(settings, "notify_low_spool", True),
                "per_print_overhead_g": _float_set(settings, "per_print_overhead_g", 1.5),
                "dynamic_gcode_overhead": _bool_set(settings, "dynamic_gcode_overhead", True),
                "m983_flow_cal_overhead_g": _float_set(settings, "m983_flow_cal_overhead_g", 0.95),
                "track_manual_load_purge": _bool_set(settings, "track_manual_load_purge", True),
                "manual_load_purge_g": _float_set(settings, "manual_load_purge_g", 1.0),
                "use_density_correction": _bool_set(settings, "use_density_correction", True),
                "per_material_calibration": _bool_set(settings, "per_material_calibration", True),
                "material_waste_factors": _parse_json_dict_setting(settings, "material_waste_factors_json"),
                "ams_change_waste_g": _float_set(settings, "ams_change_waste_g", 0.10),
                "waste_multiplier_pct": _float_set(settings, "waste_multiplier_pct", 2.0),
                "auto_calibrate_waste_factor": _bool_set(settings, "auto_calibrate_waste_factor", True),
                "waste_calibration_samples": _int_set(settings, "waste_calibration_samples", 0),
                "waste_last_calibrated_at": settings.get("waste_last_calibrated_at") or "",
                "waste_last_drift_g": _float_set(settings, "waste_last_drift_g", 0.0),
                "extra_reusable_spools": _int_set(settings, "extra_reusable_spools", 0),
                "cloud_sync_enabled": _bool_set(settings, "cloud_sync_enabled", True),
                "cloud_sync_interval_sec": _int_set(settings, "cloud_sync_interval_sec", 60),
                "auto_create_rfid_spools": _bool_set(settings, "auto_create_rfid_spools", True),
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
                "gamification_enabled": gamif_on,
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
                    "manual_lock": bool(s.get("manual_lock")),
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
            "gamification": off_rec["gamification"],
            "taste_profile": off_rec["taste_profile"],
            "curated_ideas": off_rec["smart_blueprints"],
            "smart_blueprints": off_rec["smart_blueprints"],
            "departments": get_departments_localized(ui_lang),
            "trending_categories": get_categories_48_localized(ui_lang, include_hot=True),
            "categories_48": get_categories_48_localized(ui_lang, include_hot=False),
        }
    finally:
        await conn.close()


def _resolve_dist_artifact(*filenames: str) -> Path:
    import os

    candidates: list[Path] = []
    env_dist = (os.environ.get("SPOOLPILOT_DIST_DIR") or os.environ.get("BAMBUSPOOL_DIST_DIR") or "").strip()
    for fname in filenames:
        if env_dist:
            candidates.append(Path(env_dist) / fname)
        candidates.append(BASE_DIR / "dist" / fname)
    for c in candidates:
        if c.is_file():
            return c
    return candidates[0]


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
    if _is_local_request(request):
        return True
    import os

    flag = (os.environ.get("SPOOLPILOT_ALLOW_LAN_PAIRING") or os.environ.get("BAMBUSPOOL_ALLOW_LAN_PAIRING") or "").strip().lower()
    return flag in ("1", "true", "yes", "on")


@app.get("/api/mobile/pair-info")
async def get_mobile_pair_info(request: Request):
    """Generates a 1-scan QR Pairing payload connecting Android (Wi-Fi LAN + optional Tailscale) to this PC."""
    if not _pairing_allowed(request):
        raise HTTPException(status_code=403, detail=_PAIR_LOCAL_ONLY_DETAIL)
    conn = await get_db()
    try:
        token = await _ensure_mobile_pair_token(conn, rotate=False)
        cur_p = await conn.execute("SELECT name, model FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        cur_s = await conn.execute("SELECT COUNT(*) AS cnt FROM spools WHERE archived = 0")
        sp_cnt = int((await cur_s.fetchone())["cnt"] or 0)
    finally:
        await conn.close()

    port = _resolve_server_port(request)
    urls = _build_mobile_pair_urls(port, token)
    apk_path = _resolve_dist_artifact("SpoolPilot-v8.4.8.apk", "SpoolPilot-v8.4.7.apk", "SpoolPilot-v8.3.72.apk", "SpoolPilot-v8.3.71.apk", "SpoolPilot-v8.3.70.apk", "SpoolPilot-v8.3.69.apk", "SpoolPilot-v8.3.68.apk", "SpoolPilot-v8.3.67.apk", "SpoolPilot-v8.3.66.apk", "SpoolPilot-v8.3.65.apk", "SpoolPilot-v8.3.64.apk", "SpoolPilot-v8.3.63.apk", "SpoolPilot-v8.3.62.apk", "SpoolPilot-v8.3.61.apk", "SpoolPilot-v8.3.56.apk", "SpoolPilot-v8.3.55.apk", "SpoolPilot-v8.3.54.apk", "SpoolPilot-v8.3.53.apk", "SpoolPilot-v8.3.52.apk", "SpoolPilot-v8.3.51.apk", "SpoolPilot-v8.3.50.apk", "SpoolPilot-v8.3.49.apk", "SpoolPilot-v8.3.48.apk", "SpoolPilot-v8.3.47.apk", "SpoolPilot-v8.3.46.apk", "SpoolPilot-alpha.apk", "SpoolPilot-v8.3.45.apk", "SpoolPilot-v8.3.44.apk", "SpoolPilot-v8.3.43.apk", "SpoolPilot-v8.3.42.apk", "SpoolPilot-v8.3.41.apk", "SpoolPilot-v8.3.40.apk", "SpoolPilot-v8.3.39.apk", "SpoolPilot-v8.3.38.apk", "SpoolPilot-v8.3.37.apk", "SpoolPilot-v8.3.36.apk", "SpoolPilot-v8.3.35.apk", "SpoolPilot-v8.3.34.apk", "SpoolPilot-v8.3.33.apk", "SpoolPilot-v8.3.32.apk", "SpoolPilot-v8.3.31.apk", "SpoolPilot-v8.3.30.apk", "SpoolPilot-v8.3.29.apk", "SpoolPilot-v8.3.28.apk", "SpoolPilot-v8.3.26.apk", "SpoolPilot-v8.3.25.apk", "SpoolPilot-v8.3.24.apk", "SpoolPilot-v8.3.23.apk", "SpoolPilot-v8.3.22.apk", "SpoolPilot-v8.3.21.apk", "SpoolPilot-v8.3.20.apk", "SpoolPilot-v8.3.19.apk", "SpoolPilot-v8.3.18.apk", "SpoolPilot-v8.3.17.apk", "SpoolPilot-v8.3.16.apk", "SpoolPilot-v8.3.15.apk", "SpoolPilot-v8.3.14.apk", "SpoolPilot-v8.3.13.apk", "SpoolPilot-v8.3.12.apk", "SpoolPilot-v8.3.11.apk", "SpoolPilot-v8.3.10.apk", "SpoolPilot-v8.3.9.apk", "SpoolPilot-v8.3.8.apk", "SpoolPilot-v8.3.7.apk", "SpoolPilot-v8.3.6.apk", "SpoolPilot-v8.3.5.apk", "SpoolPilot-v8.3.4.apk", "SpoolPilot-v8.3.3.apk", "SpoolPilot-v8.3.2.apk", "SpoolPilot-v8.3.1.apk", "SpoolPilot-v8.3.0.apk", "SpoolPilot-v8.2.0.apk", "SpoolPilot-v8.1.1.apk", "SpoolPilot-v8.1.0.apk", "SpoolPilot-v8.0.0.apk", "BambuSpool-Android.apk")
    apk_url = f"{urls['lan_url']}/download/apk"
    p_name = (pr["name"] or pr["model"]) if pr else "SpoolPilot PC"
    return {
        "ok": True,
        "version": app.version,
        "printer_name": p_name,
        "spools_count": sp_cnt,
        **urls,
        "qr_data_uri": make_qr_data_uri(urls["pair_url"]),
        "apk_ready": apk_path.is_file(),
        "apk_url": apk_url,
        "apk_qr_data_uri": make_qr_data_uri(apk_url),
    }


@app.post("/api/mobile/pair-rotate")
async def rotate_mobile_pair_token(request: Request):
    if not _pairing_allowed(request):
        raise HTTPException(status_code=403, detail=_PAIR_LOCAL_ONLY_DETAIL)
    conn = await get_db()
    try:
        await _ensure_mobile_pair_token(conn, rotate=True)
    finally:
        await conn.close()
    return await get_mobile_pair_info(request)


@app.get("/pair", response_class=HTMLResponse)
async def mobile_pair_qr_landing_page(request: Request, lan: str = "", ts: str = "", t: str = ""):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        saved_tok = await _ensure_mobile_pair_token(conn, rotate=False)
        cur_p = await conn.execute("SELECT name, model FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        cur_s = await conn.execute("SELECT COUNT(*) AS cnt FROM spools WHERE archived = 0")
        sp_cnt = int((await cur_s.fetchone())["cnt"] or 0)
    finally:
        await conn.close()

    # Only embed the saved pairing secret when the page is opened on this PC; a phone arriving from the QR
    # code already carries its token in `t`. Anyone else on the LAN gets a page without a usable token.
    has_explicit_t = bool(t.strip())
    has_valid_t = bool(has_explicit_t and saved_tok and hmac.compare_digest(t.strip().encode(), saved_tok.encode()))
    page_tok = t.strip() if has_valid_t else (saved_tok if (not has_explicit_t and _pairing_allowed(request)) else "")
    port = _resolve_server_port(request)
    urls = _build_mobile_pair_urls(port, page_tok)
    # Never let untrusted query params redirect a pairing landing page to an attacker URL
    if not has_valid_t:
        eff_lan = urls["lan_url"]
        eff_ts = urls["tailscale_url"]
    else:
        eff_lan = lan.strip() or urls["lan_url"]
        eff_ts = ts.strip() or urls["tailscale_url"]
    p_name = (pr["name"] or pr["model"]) if pr else "SpoolPilot PC"
    ui_lang = (settings.get("language") or "en").strip()
    return HTMLResponse(
        render_mobile_pair_landing_page(
            lan_url=eff_lan,
            tailscale_url=eff_ts,
            pair_token=page_tok,
            printer_name=p_name,
            spools_count=sp_cnt,
            lang=ui_lang,
        )
    )


@app.get("/api/mobile/pair-claim")
async def claim_mobile_qr_pairing(request: Request, t: str = "", lang: str = ""):
    conn = await get_db()
    try:
        saved_tok = await _ensure_mobile_pair_token(conn, rotate=False)
        paired_gemini_key = (await get_setting(conn, "gemini_api_key", "") or "").strip()
    finally:
        await conn.close()

    if not t or not saved_tok or not hmac.compare_digest(t.strip().encode(), saved_tok.encode()):
        raise HTTPException(status_code=403, detail="Invalid or expired QR pairing token. Generate a fresh QR code on PC.")

    port = _resolve_server_port(request)
    urls = _build_mobile_pair_urls(port, saved_tok)
    bundle = await _build_mobile_standalone_bundle(port=port, lang=lang)
    bundle["lan_base_url"] = urls["lan_url"]
    if urls["tailscale_url"]:
        bundle["remote_base_url"] = urls["tailscale_url"]
    # Securely sync gemini_api_key ONLY during authenticated QR pairing (NEVER in seed_bundle.json or APK!)
    if paired_gemini_key:
        bundle["paired_gemini_api_key"] = paired_gemini_key
    return {
        "ok": True,
        "paired": True,
        "lan_base_url": urls["lan_url"],
        "remote_base_url": urls["tailscale_url"],
        "gemini_api_key": paired_gemini_key,
        "bundle": bundle,
    }


@app.get("/api/downloads/info")
async def get_downloads_info(request: Request):
    apk_path = _resolve_dist_artifact("SpoolPilot-v8.4.8.apk", "SpoolPilot-v8.4.7.apk", "SpoolPilot-v8.3.72.apk", "SpoolPilot-v8.3.71.apk", "SpoolPilot-v8.3.70.apk", "SpoolPilot-v8.3.69.apk", "SpoolPilot-v8.3.68.apk", "SpoolPilot-v8.3.67.apk", "SpoolPilot-v8.3.66.apk", "SpoolPilot-v8.3.65.apk", "SpoolPilot-v8.3.64.apk", "SpoolPilot-v8.3.63.apk", "SpoolPilot-v8.3.62.apk", "SpoolPilot-v8.3.61.apk", "SpoolPilot-v8.3.56.apk", "SpoolPilot-v8.3.55.apk", "SpoolPilot-v8.3.54.apk", "SpoolPilot-v8.3.53.apk", "SpoolPilot-v8.3.52.apk", "SpoolPilot-v8.3.51.apk", "SpoolPilot-v8.3.50.apk", "SpoolPilot-v8.3.49.apk", "SpoolPilot-v8.3.48.apk", "SpoolPilot-v8.3.47.apk", "SpoolPilot-v8.3.46.apk", "SpoolPilot-alpha.apk", "SpoolPilot-v8.3.45.apk", "SpoolPilot-v8.3.44.apk", "SpoolPilot-v8.3.43.apk", "SpoolPilot-v8.3.42.apk", "SpoolPilot-v8.3.41.apk", "SpoolPilot-v8.3.40.apk", "SpoolPilot-v8.3.39.apk", "SpoolPilot-v8.3.38.apk", "SpoolPilot-v8.3.37.apk", "SpoolPilot-v8.3.36.apk", "SpoolPilot-v8.3.35.apk", "SpoolPilot-v8.3.34.apk", "SpoolPilot-v8.3.33.apk", "SpoolPilot-v8.3.32.apk", "SpoolPilot-v8.3.31.apk", "SpoolPilot-v8.3.30.apk", "SpoolPilot-v8.3.29.apk", "SpoolPilot-v8.3.28.apk", "SpoolPilot-v8.3.26.apk", "SpoolPilot-v8.3.25.apk", "SpoolPilot-v8.3.24.apk", "SpoolPilot-v8.3.23.apk", "SpoolPilot-v8.3.22.apk", "SpoolPilot-v8.3.21.apk", "SpoolPilot-v8.3.20.apk", "SpoolPilot-v8.3.19.apk", "SpoolPilot-v8.3.18.apk", "SpoolPilot-v8.3.17.apk", "SpoolPilot-v8.3.16.apk", "SpoolPilot-v8.3.15.apk", "SpoolPilot-v8.3.14.apk", "SpoolPilot-v8.3.13.apk", "SpoolPilot-v8.3.12.apk", "SpoolPilot-v8.3.11.apk", "SpoolPilot-v8.3.10.apk", "SpoolPilot-v8.3.9.apk", "SpoolPilot-v8.3.8.apk", "SpoolPilot-v8.3.7.apk", "SpoolPilot-v8.3.6.apk", "SpoolPilot-v8.3.5.apk", "SpoolPilot-v8.3.4.apk", "SpoolPilot-v8.3.3.apk", "SpoolPilot-v8.3.2.apk", "SpoolPilot-v8.3.1.apk", "SpoolPilot-v8.3.0.apk", "SpoolPilot-v8.2.0.apk", "SpoolPilot-v8.1.1.apk", "SpoolPilot-v8.1.0.apk", "SpoolPilot-v8.0.0.apk", "BambuSpool-Android.apk")
    setup_path = _resolve_dist_artifact("SpoolPilot_Setup_v8.4.8.exe", "SpoolPilot_Setup_v8.4.7.exe", "SpoolPilot_Setup_v8.3.72.exe", "SpoolPilot_Setup_v8.3.71.exe", "SpoolPilot_Setup_v8.3.70.exe", "SpoolPilot_Setup_v8.3.69.exe", "SpoolPilot_Setup_v8.3.68.exe", "SpoolPilot_Setup_v8.3.67.exe", "SpoolPilot_Setup_v8.3.66.exe", "SpoolPilot_Setup_v8.3.65.exe", "SpoolPilot_Setup_v8.3.64.exe", "SpoolPilot_Setup_v8.3.63.exe", "SpoolPilot_Setup_v8.3.62.exe", "SpoolPilot_Setup_v8.3.61.exe", "SpoolPilot_Setup_v8.3.56.exe", "SpoolPilot_Setup_v8.3.55.exe", "SpoolPilot_Setup_v8.3.54.exe", "SpoolPilot_Setup_v8.3.53.exe", "SpoolPilot_Setup_v8.3.52.exe", "SpoolPilot_Setup_v8.3.51.exe", "SpoolPilot_Setup_v8.3.50.exe", "SpoolPilot_Setup_v8.3.49.exe", "SpoolPilot_Setup_v8.3.48.exe", "SpoolPilot_Setup_v8.3.47.exe", "SpoolPilot_Setup_v8.3.46.exe", "SpoolPilot_Setup_alpha.exe", "SpoolPilot_Setup_v8.3.45.exe", "SpoolPilot_Setup_v8.3.44.exe", "SpoolPilot_Setup_v8.3.43.exe", "SpoolPilot_Setup_v8.3.42.exe", "SpoolPilot_Setup_v8.3.41.exe", "SpoolPilot_Setup_v8.3.40.exe", "SpoolPilot_Setup_v8.3.39.exe", "SpoolPilot_Setup_v8.3.38.exe", "SpoolPilot_Setup_v8.3.37.exe", "SpoolPilot_Setup_v8.3.36.exe", "SpoolPilot_Setup_v8.3.35.exe", "SpoolPilot_Setup_v8.3.34.exe", "SpoolPilot_Setup_v8.3.33.exe", "SpoolPilot_Setup_v8.3.32.exe", "SpoolPilot_Setup_v8.3.31.exe", "SpoolPilot_Setup_v8.3.30.exe", "SpoolPilot_Setup_v8.3.29.exe", "SpoolPilot_Setup_v8.3.28.exe", "SpoolPilot_Setup_v8.3.26.exe", "SpoolPilot_Setup_v8.3.25.exe", "SpoolPilot_Setup_v8.3.24.exe", "SpoolPilot_Setup_v8.3.23.exe", "SpoolPilot_Setup_v8.3.22.exe", "SpoolPilot_Setup_v8.3.21.exe", "SpoolPilot_Setup_v8.3.20.exe", "SpoolPilot_Setup_v8.3.19.exe", "SpoolPilot_Setup_v8.3.18.exe", "SpoolPilot_Setup_v8.3.17.exe", "SpoolPilot_Setup_v8.3.16.exe", "SpoolPilot_Setup_v8.3.15.exe", "SpoolPilot_Setup_v8.3.14.exe", "SpoolPilot_Setup_v8.3.13.exe", "SpoolPilot_Setup_v8.3.12.exe", "SpoolPilot_Setup_v8.3.11.exe", "SpoolPilot_Setup_v8.3.10.exe", "SpoolPilot_Setup_v8.3.9.exe", "SpoolPilot_Setup_v8.3.8.exe", "SpoolPilot_Setup_v8.3.7.exe", "SpoolPilot_Setup_v8.3.6.exe", "SpoolPilot_Setup_v8.3.5.exe", "SpoolPilot_Setup_v8.3.4.exe", "SpoolPilot_Setup_v8.3.3.exe", "SpoolPilot_Setup_v8.3.2.exe", "SpoolPilot_Setup_v8.3.1.exe", "SpoolPilot_Setup_v8.3.0.exe", "SpoolPilot_Setup_v8.2.0.exe", "SpoolPilot_Setup_v8.1.1.exe", "SpoolPilot_Setup_v8.1.0.exe", "SpoolPilot_Setup_v8.0.0.exe", "BambuSpool-Setup.exe")
    exe_path = _resolve_dist_artifact("SpoolPilot/SpoolPilot.exe", "BambuSpool/BambuSpool.exe")
    sd_path = _resolve_dist_artifact("SpoolPilot-StreamDeck-v8.4.8.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.4.7.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.72.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.71.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.70.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.69.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.68.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.67.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.66.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.65.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.64.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.63.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.62.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.61.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.46.streamDeckPlugin", "SpoolPilot-StreamDeck-alpha.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.45.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.44.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.43.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.42.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.41.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.40.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.39.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.38.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.37.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.36.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.35.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.34.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.33.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.32.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.31.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.30.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.29.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.28.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.26.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.25.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.24.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.23.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.22.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.21.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.20.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.19.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.18.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.17.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.16.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.15.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.14.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.13.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.12.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.11.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.10.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.9.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.8.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.7.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.6.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.5.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.4.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.3.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.2.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.1.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.3.0.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.2.0.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.1.1.streamDeckPlugin", "SpoolPilot-StreamDeck-v8.1.0.streamDeckPlugin")

    conn = await get_db()
    try:
        pair_token = await _ensure_mobile_pair_token(conn, rotate=False) if _pairing_allowed(request) else ""
    finally:
        await conn.close()

    port = _resolve_server_port(request)
    pair_urls = _build_mobile_pair_urls(port, pair_token)
    apk_url = f"{pair_urls['lan_url']}/download/apk"
    return {
        "version": app.version,
        "apk_ready": apk_path.is_file(),
        "apk_size_mb": round(apk_path.stat().st_size / (1024 * 1024), 2) if apk_path.is_file() else 0,
        "apk_url": apk_url,
        "apk_qr_data_uri": make_qr_data_uri(apk_url),
        "pair_url": pair_urls["pair_url"],
        "pair_deep_link": pair_urls["pair_deep_link"],
        "pair_qr_data_uri": make_qr_data_uri(pair_urls["pair_url"]),
        "lan_url": pair_urls["lan_url"],
        "tailscale_url": pair_urls["tailscale_url"],
        "streamdeck_ready": sd_path.is_file(),
        "setup_ready": setup_path.is_file(),
        "setup_size_mb": round(setup_path.stat().st_size / (1024 * 1024), 2) if setup_path.is_file() else 0,
        "exe_ready": exe_path.is_file(),
        "exe_path": str(exe_path) if exe_path.is_file() else None,
        "setup_path": str(setup_path) if setup_path.is_file() else None,
        "apk_path": str(apk_path) if apk_path.is_file() else None,
    }


@app.get("/download/apk")
async def download_android_apk():
    apk_path = _resolve_dist_artifact("SpoolPilot-v8.4.8.apk", "SpoolPilot-v8.4.7.apk", "SpoolPilot-v8.3.72.apk", "SpoolPilot-v8.3.71.apk", "SpoolPilot-v8.3.70.apk", "SpoolPilot-v8.3.69.apk", "SpoolPilot-v8.3.68.apk", "SpoolPilot-v8.3.67.apk", "SpoolPilot-v8.3.66.apk", "SpoolPilot-v8.3.65.apk", "SpoolPilot-v8.3.64.apk", "SpoolPilot-v8.3.63.apk", "SpoolPilot-v8.3.62.apk", "SpoolPilot-v8.3.61.apk", "SpoolPilot-v8.3.56.apk", "SpoolPilot-v8.3.55.apk", "SpoolPilot-v8.3.54.apk", "SpoolPilot-v8.3.53.apk", "SpoolPilot-v8.3.52.apk", "SpoolPilot-v8.3.51.apk", "SpoolPilot-v8.3.50.apk", "SpoolPilot-v8.3.49.apk", "SpoolPilot-v8.3.48.apk", "SpoolPilot-v8.3.47.apk", "SpoolPilot-v8.3.46.apk", "SpoolPilot-alpha.apk", "SpoolPilot-v8.3.45.apk", "SpoolPilot-v8.3.44.apk", "SpoolPilot-v8.3.43.apk", "SpoolPilot-v8.3.42.apk", "SpoolPilot-v8.3.41.apk", "SpoolPilot-v8.3.40.apk", "SpoolPilot-v8.3.39.apk", "SpoolPilot-v8.3.38.apk", "SpoolPilot-v8.3.37.apk", "SpoolPilot-v8.3.36.apk", "SpoolPilot-v8.3.35.apk", "SpoolPilot-v8.3.34.apk", "SpoolPilot-v8.3.33.apk", "SpoolPilot-v8.3.32.apk", "SpoolPilot-v8.3.31.apk", "SpoolPilot-v8.3.30.apk", "SpoolPilot-v8.3.29.apk", "SpoolPilot-v8.3.28.apk", "SpoolPilot-v8.3.26.apk", "SpoolPilot-v8.3.25.apk", "SpoolPilot-v8.3.24.apk", "SpoolPilot-v8.3.23.apk", "SpoolPilot-v8.3.22.apk", "SpoolPilot-v8.3.21.apk", "SpoolPilot-v8.3.20.apk", "SpoolPilot-v8.3.19.apk", "SpoolPilot-v8.3.18.apk", "SpoolPilot-v8.3.17.apk", "SpoolPilot-v8.3.16.apk", "SpoolPilot-v8.3.15.apk", "SpoolPilot-v8.3.14.apk", "SpoolPilot-v8.3.13.apk", "SpoolPilot-v8.3.12.apk", "SpoolPilot-v8.3.11.apk", "SpoolPilot-v8.3.10.apk", "SpoolPilot-v8.3.9.apk", "SpoolPilot-v8.3.8.apk", "SpoolPilot-v8.3.7.apk", "SpoolPilot-v8.3.6.apk", "SpoolPilot-v8.3.5.apk", "SpoolPilot-v8.3.4.apk", "SpoolPilot-v8.3.3.apk", "SpoolPilot-v8.3.2.apk", "SpoolPilot-v8.3.1.apk", "SpoolPilot-v8.3.0.apk", "SpoolPilot-v8.2.0.apk", "SpoolPilot-v8.1.1.apk", "SpoolPilot-v8.1.0.apk", "SpoolPilot-v8.0.0.apk", "BambuSpool-Android.apk")
    if not apk_path.is_file():
        raise HTTPException(status_code=404, detail="Android APK has not been built yet.")
    return FileResponse(
        apk_path,
        filename="SpoolPilot-v8.4.8.apk",
        media_type="application/vnd.android.package-archive",
    )


@app.get("/download/setup")
async def download_windows_setup():
    setup_path = _resolve_dist_artifact("SpoolPilot_Setup_v8.4.8.exe", "SpoolPilot_Setup_v8.4.7.exe", "SpoolPilot_Setup_v8.3.72.exe", "SpoolPilot_Setup_v8.3.71.exe", "SpoolPilot_Setup_v8.3.70.exe", "SpoolPilot_Setup_v8.3.69.exe", "SpoolPilot_Setup_v8.3.68.exe", "SpoolPilot_Setup_v8.3.67.exe", "SpoolPilot_Setup_v8.3.66.exe", "SpoolPilot_Setup_v8.3.65.exe", "SpoolPilot_Setup_v8.3.64.exe", "SpoolPilot_Setup_v8.3.63.exe", "SpoolPilot_Setup_v8.3.62.exe", "SpoolPilot_Setup_v8.3.61.exe", "SpoolPilot_Setup_v8.3.56.exe", "SpoolPilot_Setup_v8.3.55.exe", "SpoolPilot_Setup_v8.3.54.exe", "SpoolPilot_Setup_v8.3.53.exe", "SpoolPilot_Setup_v8.3.52.exe", "SpoolPilot_Setup_v8.3.51.exe", "SpoolPilot_Setup_v8.3.50.exe", "SpoolPilot_Setup_v8.3.49.exe", "SpoolPilot_Setup_v8.3.48.exe", "SpoolPilot_Setup_v8.3.47.exe", "SpoolPilot_Setup_v8.3.46.exe", "SpoolPilot_Setup_alpha.exe", "SpoolPilot_Setup_v8.3.45.exe", "SpoolPilot_Setup_v8.3.44.exe", "SpoolPilot_Setup_v8.3.43.exe", "SpoolPilot_Setup_v8.3.42.exe", "SpoolPilot_Setup_v8.3.41.exe", "SpoolPilot_Setup_v8.3.40.exe", "SpoolPilot_Setup_v8.3.39.exe", "SpoolPilot_Setup_v8.3.38.exe", "SpoolPilot_Setup_v8.3.37.exe", "SpoolPilot_Setup_v8.3.36.exe", "SpoolPilot_Setup_v8.3.35.exe", "SpoolPilot_Setup_v8.3.34.exe", "SpoolPilot_Setup_v8.3.33.exe", "SpoolPilot_Setup_v8.3.32.exe", "SpoolPilot_Setup_v8.3.31.exe", "SpoolPilot_Setup_v8.3.30.exe", "SpoolPilot_Setup_v8.3.29.exe", "SpoolPilot_Setup_v8.3.28.exe", "SpoolPilot_Setup_v8.3.26.exe", "SpoolPilot_Setup_v8.3.25.exe", "SpoolPilot_Setup_v8.3.24.exe", "SpoolPilot_Setup_v8.3.23.exe", "SpoolPilot_Setup_v8.3.22.exe", "SpoolPilot_Setup_v8.3.21.exe", "SpoolPilot_Setup_v8.3.20.exe", "SpoolPilot_Setup_v8.3.19.exe", "SpoolPilot_Setup_v8.3.18.exe", "SpoolPilot_Setup_v8.3.17.exe", "SpoolPilot_Setup_v8.3.16.exe", "SpoolPilot_Setup_v8.3.15.exe", "SpoolPilot_Setup_v8.3.14.exe", "SpoolPilot_Setup_v8.3.13.exe", "SpoolPilot_Setup_v8.3.12.exe", "SpoolPilot_Setup_v8.3.11.exe", "SpoolPilot_Setup_v8.3.10.exe", "SpoolPilot_Setup_v8.3.9.exe", "SpoolPilot_Setup_v8.3.8.exe", "SpoolPilot_Setup_v8.3.7.exe", "SpoolPilot_Setup_v8.3.6.exe", "SpoolPilot_Setup_v8.3.5.exe", "SpoolPilot_Setup_v8.3.4.exe", "SpoolPilot_Setup_v8.3.3.exe", "SpoolPilot_Setup_v8.3.2.exe", "SpoolPilot_Setup_v8.3.1.exe", "SpoolPilot_Setup_v8.3.0.exe", "SpoolPilot_Setup_v8.2.0.exe", "SpoolPilot_Setup_v8.1.1.exe", "SpoolPilot_Setup_v8.1.0.exe", "SpoolPilot_Setup_v8.0.0.exe", "BambuSpool-Setup.exe")
    if not setup_path.is_file():
        raise HTTPException(status_code=404, detail="Windows Setup installer has not been built yet.")
    return FileResponse(
        setup_path,
        filename="SpoolPilot_Setup_v8.4.8.exe",
        media_type="application/octet-stream",
    )


@app.post("/api/cloud/refresh-access-code")
async def trigger_refresh_access_code(request: Request):
    is_authed = await _request_has_pair_auth(request)
    if not is_authed:
        raise HTTPException(status_code=403, detail="Refreshing printer access code requires local PC access or a paired mobile token.")
    res = await refresh_printer_access_code_from_cloud()
    if res.get("updated"):
        await hub.force_reconnect()
    return res


@app.get("/api/cloud/devices")
async def list_cloud_devices(request: Request):
    is_authed = await _request_has_pair_auth(request)
    conn = await get_db()
    try:
        token = await get_setting(conn, "bambu_cloud_token")
        region = await get_setting(conn, "bambu_cloud_region", "global") or "global"
    finally:
        await conn.close()
    if not token:
        return {"devices": []}
    devs = await get_bound_devices(token, region)
    if not is_authed:
        sanitized_devs = []
        for d in devs or []:
            if isinstance(d, dict):
                dc = dict(d)
                dc.pop("dev_access_code", None)
                dc.pop("access_code", None)
                sanitized_devs.append(dc)
            else:
                sanitized_devs.append(d)
        devs = sanitized_devs
    return {"devices": devs}


@app.post("/api/cloud/login")
async def cloud_login(payload: CloudLoginPayload, request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Bambu Cloud account changes require local PC access or a paired mobile token.")
    res = await login_request(payload.email, payload.password, payload.region)
    if res.get("status") == "ok" and res.get("access_token"):
        await _save_cloud_token(res["access_token"], payload.email, payload.region)
    return res


@app.post("/api/cloud/verify")
async def cloud_verify(payload: CloudVerifyPayload, request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Bambu Cloud account changes require local PC access or a paired mobile token.")
    if payload.mode == "tfa":
        res = await verify_totp_code(payload.tfa_key, payload.code, payload.region)
    else:
        res = await verify_email_code(payload.email, payload.code, payload.region)
    if res.get("status") == "ok" and res.get("access_token"):
        await _save_cloud_token(res["access_token"], payload.email, payload.region)
    return res


@app.post("/api/cloud/token")
async def cloud_save_manual_token(payload: CloudTokenPayload, request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Bambu Cloud account changes require local PC access or a paired mobile token.")
    v = await validate_and_get_uid(payload.token.strip(), payload.region)
    if not v.get("valid"):
        raise HTTPException(status_code=400, detail=v.get("error") or "Invalid Cloud token")
    await _save_cloud_token(payload.token.strip(), payload.email, payload.region, uid=v.get("uid"))
    return {"status": "ok", "uid": v.get("uid")}


async def _save_cloud_token(token: str, email: str, region: str, uid: str | None = None) -> None:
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
    await refresh_printer_access_code_from_cloud()
    await hub.force_reconnect()


@app.post("/api/cloud/logout")
async def cloud_logout(request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Bambu Cloud account changes require local PC access or a paired mobile token.")
    conn = await get_db()
    try:
        await set_setting(conn, "bambu_cloud_token", None)
        await set_setting(conn, "bambu_cloud_uid", None)
        await conn.commit()
    finally:
        await conn.close()
    await hub.force_reconnect()
    return {"ok": True}


@app.get("/api/hardware/catalog")
async def get_hardware_catalog():
    return _hardware_catalog_dict()


@app.get("/api/hardware/presets")
async def get_hardware_presets():
    return {"items": PRINTER_PRESETS, "presets": PRINTER_PRESETS, "drivers": _hardware_catalog_dict()["drivers"]}


class PrinterDiscoverPayload(BaseModel):
    timeout_sec: float = 2.6
    custom_targets: list[dict[str, Any]] | None = None

    @field_validator("timeout_sec")
    @classmethod
    def _val_discover_timeout(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.2, 15.0, "timeout_sec"))


@app.post("/api/printers/discover")
async def discover_local_printers(payload: PrinterDiscoverPayload | None = None):
    """Read-only LAN auto-discovery for Bambu Lab, Klipper/Moonraker, PrusaLink & OctoPrint."""
    t_sec = max(0.5, min(6.0, float(payload.timeout_sec))) if payload else 2.6
    c_targets = payload.custom_targets if payload else None
    return await discover_lan_printers(timeout_sec=t_sec, custom_targets=c_targets)


def _build_actionable_conn_hint(drv_type: str, err_msg: str, ip: str, port: int) -> str:
    low = (err_msg or "").lower()
    if drv_type == "bambu":
        if "access code" in low or "auth" in low or "rc=4" in low or "rc=5" in low or "bad" in low or "not authorized" in low:
            return "Check the 8-character LAN Access Code on your Bambu printer screen (Settings → WLAN / LAN Only Mode) — it is case-sensitive."
        if not ip:
            return "Enter your printer's local Wi-Fi IP from Settings → WLAN, or click 'Auto-Scan Local Wi-Fi' / 'Bambu Cloud'."
        return "Ensure your PC and Bambu printer are on the same Wi-Fi subnet, LAN access is enabled, and firewall allows TCP port 8883."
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


@app.post("/api/printers/test-connection")
async def test_printer_connection_endpoint(payload: PrinterTestConnectionPayload):
    drv_type = normalize_driver_type(payload.driver_type)
    ip = (payload.ip_address or "").strip()
    port = int(payload.port or 0)
    api_key = (payload.api_key or "").strip()
    code = (payload.access_code or "").strip()
    serial = (payload.serial_number or "").strip()
    cam_url = (payload.camera_url or "").strip()
    model = (payload.model or "").strip()

    if payload.printer_id is not None:
        conn = await get_db()
        try:
            cur = await conn.execute("SELECT * FROM printers WHERE id = ?", (payload.printer_id,))
            prow = await cur.fetchone()
        finally:
            await conn.close()
        if prow:
            p_keys = prow.keys()
            drv_type = normalize_driver_type(payload.driver_type or (prow["driver_type"] if "driver_type" in p_keys else "bambu"))
            ip = ip or str(prow["ip_address"] or "").strip()
            port = port or int((prow["port"] if "port" in p_keys else 0) or 0)
            api_key = api_key or str((prow["api_key"] if "api_key" in p_keys else "") or "").strip()
            code = code or str(prow["access_code"] or "").strip()
            serial = serial or str(prow["serial_number"] or "").strip()
            cam_url = cam_url or str((prow["camera_url"] if "camera_url" in p_keys else "") or "").strip()
            model = model or str(prow["model"] or "").strip()

    driver = create_printer_driver(
        driver_type=drv_type,
        ip_address=ip,
        port=port,
        api_key=api_key,
        access_code=code,
        serial_number=serial,
        camera_url=cam_url,
        model_code=model,
        timeout_sec=4.0,
    )
    res = await driver.test_connection()
    if not res.get("ok"):
        raw_err = str(res.get("error") or res.get("message") or "Connection failed")
        hint = _build_actionable_conn_hint(drv_type, raw_err, ip, port or driver.default_port)
        res["hint"] = hint
        if hint not in str(res.get("message") or ""):
            res["message"] = f"{raw_err} — 💡 {hint}"
    return res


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
    await hub.broadcast("refresh")
    return {"ok": True, "printer_id": printer_id, "mounted_spool_id": clean_sid}


@app.post("/api/printers/{printer_id}/mount-spool")
async def mount_printer_spool_by_id(printer_id: int, payload: MountSpoolPayload):
    return await _set_printer_mounted_spool(printer_id, payload.spool_id)


@app.post("/api/printer/mount-spool")
async def mount_active_printer_spool(payload: MountSpoolPayload):
    return await _set_printer_mounted_spool(payload.printer_id, payload.spool_id)


@app.get("/api/printers")
async def list_printers_fleet(request: Request):
    is_pair_auth = await _request_has_pair_auth(request)
    conn = await get_db()
    try:
        items = await _load_all_printers_serialized(conn)
        if not is_pair_auth:
            for item in items:
                if isinstance(item, dict):
                    item["access_code"] = ""
                    item["api_key"] = ""
        return {"items": items}
    finally:
        await conn.close()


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


@app.post("/api/printers")
async def create_or_upsert_printer(payload: PrinterCreatePayload, request: Request):
    is_pair_auth = await _request_has_pair_auth(request)
    preset = get_printer_preset_by_id(payload.preset_id) or get_printer_preset_by_model(payload.model)
    drv_type = normalize_driver_type(payload.driver_type or (preset["driver_type"] if preset else "bambu"))
    clean_ip = (payload.ip_address or "").strip()
    clean_code = (payload.access_code or "").strip()
    clean_api_key = (payload.api_key or "").strip()
    clean_cam = (payload.camera_url or (preset["default_camera_url"] if preset else "") or "").strip()
    eff_port = int(payload.port or _port_from_ip(clean_ip) or (preset["default_port"] if preset else (8883 if drv_type == "bambu" else (7125 if drv_type == "moonraker" else 80))))

    clean_serial = (payload.serial_number or "").strip()
    if drv_type == "bambu" and not clean_serial:
        raise HTTPException(status_code=400, detail="Please enter the Bambu Lab printer serial number.")
    if not clean_serial:
        host_slug = (clean_ip or "local").replace("http://", "").replace("https://", "").replace(".", "_").replace(":", "_").strip("/")
        clean_serial = f"{drv_type}_{host_slug}_{eff_port}"

    if drv_type == "bambu":
        spec = get_printer_spec(payload.model or (preset["model_code"] if preset else "A1 Mini"))
        clean_model = spec["model"]
        clean_brand = (payload.brand or "Bambu Lab").strip() or "Bambu Lab"
        raw_ams = (payload.ams_type or "").strip().lower()
        if raw_ams == "ams":
            raw_ams = "ams_std"
        ams_type = raw_ams or (preset["ams_type"] if preset else spec.get("default_ams_type", "ams_lite"))
        if ams_type not in AMS_TYPES:
            ams_type = spec.get("default_ams_type", "ams_lite")
        ams_count = max(0, min(4, int(payload.ams_count)))
        if ams_type in ("ams_lite", "ams_std", "ams_2_pro") and ams_count < 1:
            ams_count = 1
        ht_count = max(0, min(8, int(payload.ht_count)))
        bx = int(payload.bed_x or (preset["bed_x"] if preset else spec.get("bed_x", 180)))
        by = int(payload.bed_y or (preset["bed_y"] if preset else spec.get("bed_y", 180)))
        bz = int(payload.bed_z or (preset["bed_z"] if preset else spec.get("bed_z", 180)))
        watts = int(payload.avg_watts or (preset["avg_watts"] if preset else spec.get("avg_watts", 95)))
        default_name = f"Bambu Lab {clean_model}"
    else:
        clean_model = (preset["name"] if preset else payload.model or drv_type.title()).strip()
        clean_brand = (payload.brand or (preset["brand"] if preset else drv_type.title())).strip()
        ams_type = "none"
        ams_count = 0
        ht_count = 0
        bx = int(payload.bed_x or (preset["bed_x"] if preset else 220))
        by = int(payload.bed_y or (preset["bed_y"] if preset else 220))
        bz = int(payload.bed_z or (preset["bed_z"] if preset else 250))
        watts = int(payload.avg_watts or (preset["avg_watts"] if preset else 140))
        default_name = clean_model

    clean_name = (payload.name or "").strip() or default_name
    hours_offset = max(0.0, float(payload.print_hours_offset or 0.0))

    conn = await get_db()
    is_new = False
    try:
        cur_cnt = await conn.execute("SELECT COUNT(*) AS cnt FROM printers")
        total_printers = int((await cur_cnt.fetchone())["cnt"] or 0)
        want_active = payload.activate if payload.activate is not None else payload.set_active
        make_active = bool(want_active or total_printers == 0)

        cur_ex = await conn.execute("SELECT * FROM printers WHERE serial_number = ? LIMIT 1", (clean_serial,))
        existing = await cur_ex.fetchone()

        if existing:
            printer_id = int(existing["id"])
            if make_active:
                await conn.execute("UPDATE printers SET is_active = 0 WHERE id != ?", (printer_id,))
            await conn.execute(
                """
                UPDATE printers
                SET name = COALESCE(NULLIF(?, ''), name),
                    brand = ?,
                    driver_type = ?,
                    ip_address = CASE WHEN ? != '' THEN ? ELSE ip_address END,
                    port = ?,
                    api_key = CASE WHEN ? != '' THEN ? ELSE api_key END,
                    camera_url = CASE WHEN ? != '' THEN ? ELSE camera_url END,
                    access_code = CASE WHEN ? != '' THEN ? ELSE access_code END,
                    model = ?,
                    bed_x = ?,
                    bed_y = ?,
                    bed_z = ?,
                    avg_watts = ?,
                    mounted_spool_id = COALESCE(?, mounted_spool_id),
                    ams_type = ?,
                    ams_count = ?,
                    ht_count = ?,
                    is_active = CASE WHEN ? = 1 THEN 1 ELSE is_active END,
                    print_hours_offset = CASE WHEN ? > 0 THEN ? ELSE print_hours_offset END,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (
                    (payload.name or "").strip(),
                    clean_brand,
                    drv_type,
                    clean_ip,
                    clean_ip,
                    eff_port,
                    clean_api_key,
                    clean_api_key,
                    clean_cam,
                    clean_cam,
                    clean_code,
                    clean_code,
                    clean_model,
                    bx,
                    by,
                    bz,
                    watts,
                    payload.mounted_spool_id,
                    ams_type,
                    ams_count,
                    ht_count,
                    1 if make_active else 0,
                    hours_offset,
                    hours_offset,
                    printer_id,
                ),
            )
            await _seed_default_maintenance_if_empty(conn, printer_id, clean_model, hours_offset)
        else:
            is_new = True
            if make_active:
                await conn.execute("UPDATE printers SET is_active = 0")
            cur_ins = await conn.execute(
                """
                INSERT INTO printers (
                    name, brand, driver_type, serial_number, ip_address, port, api_key, camera_url, access_code,
                    model, bed_x, bed_y, bed_z, avg_watts, mounted_spool_id,
                    ams_type, ams_count, ht_count, is_active, print_hours_offset
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_name,
                    clean_brand,
                    drv_type,
                    clean_serial,
                    clean_ip,
                    eff_port,
                    clean_api_key,
                    clean_cam,
                    clean_code,
                    clean_model,
                    bx,
                    by,
                    bz,
                    watts,
                    payload.mounted_spool_id,
                    ams_type,
                    ams_count,
                    ht_count,
                    1 if make_active else 0,
                    hours_offset,
                ),
            )
            printer_id = int(cur_ins.lastrowid)
            await _seed_default_maintenance_if_empty(conn, printer_id, clean_model, hours_offset)

        if payload.mounted_spool_id is not None:
            mounted_val = await _require_existing_spool_id(conn, int(payload.mounted_spool_id))
            await _sync_external_slot_assignment(conn, printer_id, mounted_val)
        await conn.commit()
        cur_saved = await conn.execute("SELECT * FROM printers WHERE id = ?", (printer_id,))
        saved_row = await cur_saved.fetchone()
        serialized = _serialize_printer_row(saved_row)
        if not is_pair_auth and isinstance(serialized, dict):
            serialized["access_code"] = ""
            serialized["api_key"] = ""
    finally:
        await conn.close()

    if make_active or hub.state.get("printer_id") == printer_id:
        await hub.reload_active_printer_meta()
        await hub.force_reconnect()
    await hub.broadcast("refresh")
    return {"ok": True, "id": printer_id, "created": is_new, "printer": serialized}


@app.post("/api/printers/{printer_id}/activate")
async def activate_printer_in_fleet(printer_id: int, request: Request):
    is_pair_auth = await _request_has_pair_auth(request)
    await hub._flush_runtime_seconds()
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM printers WHERE id = ?", (printer_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Printer not found in the database.")
        await conn.execute(
            "UPDATE printers SET is_active = CASE WHEN id = ? THEN 1 ELSE 0 END, updated_at = CASE WHEN id = ? THEN datetime('now') ELSE updated_at END",
            (printer_id, printer_id),
        )
        await _seed_default_maintenance_if_empty(
            conn, printer_id, row["model"] or "A1 Mini", _compute_printer_total_hours(row)
        )
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM printers WHERE id = ?", (printer_id,))
        active_row = await cur2.fetchone()
        serialized = _serialize_printer_row(active_row)
        if not is_pair_auth and isinstance(serialized, dict):
            serialized["access_code"] = ""
            serialized["api_key"] = ""
    finally:
        await conn.close()

    await hub.reload_active_printer_meta()
    await hub.force_reconnect()
    await hub.broadcast("refresh")
    return {"ok": True, "active_printer_id": printer_id, "printer": serialized}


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


@app.patch("/api/printers/{printer_id}")
async def patch_printer_in_fleet(printer_id: int, payload: PrinterConfigUpdate, request: Request):
    is_pair_auth = await _request_has_pair_auth(request)
    if payload.port is None and payload.ip_address:
        payload.port = _port_from_ip(payload.ip_address) or None
    conn = await get_db()
    is_act = False
    try:
        cur = await conn.execute("SELECT * FROM printers WHERE id = ?", (printer_id,))
        pr = await cur.fetchone()
        if not pr:
            raise HTTPException(status_code=404, detail="Printer not found.")
        is_act = bool(pr["is_active"])
        p_keys = pr.keys()
        eff_drv = normalize_driver_type(payload.driver_type or (pr["driver_type"] if "driver_type" in p_keys else "bambu"))
        clean_model: str | None = None
        if payload.model is not None and payload.model.strip():
            clean_model = get_printer_spec(payload.model)["model"] if eff_drv == "bambu" else payload.model.strip()
        clean_ams_type: str | None = None
        if payload.ams_type is not None:
            cand = payload.ams_type.strip().lower()
            if cand == "ams":
                cand = "ams_std"
            if cand in AMS_TYPES:
                clean_ams_type = cand
        clean_ams_count: int | None = (
            max(0, min(4, int(payload.ams_count))) if payload.ams_count is not None else None
        )
        clean_ht_count: int | None = (
            max(0, min(8, int(payload.ht_count))) if payload.ht_count is not None else None
        )
        fset = payload.model_fields_set
        clear_mounted = 0
        mounted_val: int | None = None
        if "mounted_spool_id" in fset:
            if payload.mounted_spool_id is None or int(payload.mounted_spool_id) <= 0:
                clear_mounted = 1
            else:
                mounted_val = await _require_existing_spool_id(conn, int(payload.mounted_spool_id))
        try:
            await conn.execute(
                """
                UPDATE printers
                SET name = COALESCE(NULLIF(?, ''), name),
                    brand = COALESCE(NULLIF(?, ''), brand),
                    driver_type = COALESCE(NULLIF(?, ''), driver_type),
                    ip_address = COALESCE(NULLIF(?, ''), ip_address),
                    port = COALESCE(?, port),
                    api_key = COALESCE(?, api_key),
                    camera_url = COALESCE(?, camera_url),
                    access_code = COALESCE(NULLIF(?, ''), access_code),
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
                    payload.ip_address.strip() if payload.ip_address is not None else None,
                    int(payload.port) if payload.port is not None else None,
                    payload.api_key.strip() if payload.api_key is not None else None,
                    payload.camera_url.strip() if payload.camera_url is not None else None,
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
                    printer_id,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Another printer already uses this serial number.") from exc
        if "mounted_spool_id" in fset:
            await _sync_external_slot_assignment(conn, printer_id, mounted_val)
        if clean_model:
            await _seed_default_maintenance_if_empty(conn, printer_id, clean_model, _compute_printer_total_hours(pr))
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM printers WHERE id = ?", (printer_id,))
        serialized = _serialize_printer_row(await cur2.fetchone())
        if not is_pair_auth and isinstance(serialized, dict):
            serialized["access_code"] = ""
            serialized["api_key"] = ""
    finally:
        await conn.close()
    if is_act:
        await hub.reload_active_printer_meta()
        await hub.force_reconnect()
    await hub.broadcast("refresh")
    return {"ok": True, "printer": serialized}


@app.delete("/api/printers/{printer_id}")
async def delete_printer_from_fleet(printer_id: int):
    conn = await get_db()
    was_active = False
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur_cnt = await conn.execute("SELECT COUNT(*) AS cnt FROM printers")
        cnt = int((await cur_cnt.fetchone())["cnt"] or 0)
        if cnt <= 1:
            await conn.rollback()
            raise HTTPException(status_code=400, detail="Cannot delete the only printer in the database.")

        cur = await conn.execute("SELECT * FROM printers WHERE id = ?", (printer_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Printer not found.")
        was_active = bool(row["is_active"])
        sess = getattr(hub, "_active_session", None)
        has_unfinalized_sess = bool(
            sess is not None
            and not getattr(sess, "finalized", True)
            and int(getattr(sess, "printer_id", 0) or 0) == int(printer_id)
        )
        if was_active and (
            has_unfinalized_sess
            or str(hub.state.get("gcode_state") or "").upper() in ("RUNNING", "PREPARE", "PAUSE", "SLICING")
        ):
            # Its running/unfinalized print could never be finalized afterwards and would stay "printing" forever.
            await conn.rollback()
            raise HTTPException(status_code=409, detail="This printer is printing right now. Delete it after the print has finished.")

        await conn.execute("DELETE FROM slot_assignments WHERE printer_id = ?", (printer_id,))
        await conn.execute("DELETE FROM maintenance_items WHERE printer_id = ?", (printer_id,))
        await conn.execute("DELETE FROM printers WHERE id = ?", (printer_id,))

        if was_active:
            await conn.execute(
                "UPDATE printers SET is_active = 1, updated_at = datetime('now') WHERE id = (SELECT id FROM printers ORDER BY id ASC LIMIT 1)"
            )
        await conn.commit()
    except HTTPException:
        raise
    except Exception:
        try:
            await conn.rollback()
        except Exception:
            pass
        raise
    finally:
        await conn.close()

    if was_active:
        await hub.reload_active_printer_meta()
        await hub.force_reconnect()
    await hub.broadcast("refresh")
    return {"ok": True, "deleted_id": printer_id}


@app.post("/api/printers/sync-cloud")
async def sync_printers_fleet_from_cloud(request: Request):
    is_pair_auth = await _request_has_pair_auth(request)
    conn = await get_db()
    try:
        token = await get_setting(conn, "bambu_cloud_token")
        region = await get_setting(conn, "bambu_cloud_region", "global") or "global"
        if not token:
            raise HTTPException(status_code=400, detail="No Bambu Cloud account is logged in.")

        devices = await get_bound_devices(token, region)
        cur_act = await conn.execute("SELECT COUNT(*) AS cnt FROM printers WHERE is_active = 1")
        has_active = int((await cur_act.fetchone())["cnt"] or 0) > 0

        added = 0
        updated = 0
        active_code_refreshed = False

        for dev in devices:
            serial = str(dev.get("dev_id") or "").strip()
            if not serial:
                continue
            detected_model = detect_model_from_cloud_device(dev)
            spec = get_printer_spec(detected_model)
            dev_name = str(dev.get("name") or f"Bambu Lab {detected_model}").strip()
            dev_code = str(dev.get("dev_access_code") or "").strip()

            cur_ex = await conn.execute("SELECT * FROM printers WHERE serial_number = ? LIMIT 1", (serial,))
            ex = await cur_ex.fetchone()

            if ex:
                # Preserve existing user-configured LAN IP address on Cloud sync
                new_code = dev_code if dev_code else (ex["access_code"] or "")
                ex_model = ex["model"] if ex["model"] else detected_model
                if new_code != (ex["access_code"] or "") or not ex["model"]:
                    await conn.execute(
                        """
                        UPDATE printers
                        SET access_code = ?,
                            model = ?,
                            updated_at = datetime('now')
                        WHERE id = ?
                        """,
                        (new_code, ex_model, int(ex["id"])),
                    )
                    updated += 1
                    if ex["is_active"] and new_code != (ex["access_code"] or ""):
                        active_code_refreshed = True
            else:
                make_act = 0 if has_active else 1
                if make_act:
                    has_active = True
                default_ams = spec.get("default_ams_type", "ams_lite")
                cur_ins = await conn.execute(
                    """
                    INSERT INTO printers (
                        name, serial_number, ip_address, access_code,
                        model, ams_type, ams_count, ht_count, is_active
                    ) VALUES (?, ?, '', ?, ?, ?, 1, 0, ?)
                    """,
                    (dev_name, serial, dev_code, detected_model, default_ams, make_act),
                )
                new_pid = int(cur_ins.lastrowid)
                await _seed_default_maintenance_if_empty(conn, new_pid, detected_model, 0.0)
                added += 1

        await conn.commit()
        items = await _load_all_printers_serialized(conn)
        if not is_pair_auth:
            for item in items:
                if isinstance(item, dict):
                    item["access_code"] = ""
                    item["api_key"] = ""
    finally:
        await conn.close()

    await hub.reload_active_printer_meta()
    if active_code_refreshed:
        await hub.force_reconnect()
    await hub.broadcast("refresh")
    return {
        "ok": True,
        "added": added,
        "updated": updated,
        "devices_count": len(devices),
        "items": items,
    }


@app.put("/api/printer")
async def update_printer_config(payload: PrinterConfigUpdate):
    if payload.port is None and payload.ip_address:
        payload.port = _port_from_ip(payload.ip_address) or None
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur.fetchone()
        p_keys = pr.keys() if pr else ()
        eff_drv = normalize_driver_type(payload.driver_type or (pr["driver_type"] if (pr and "driver_type" in p_keys) else "bambu"))
        clean_model: str | None = None
        if payload.model is not None and payload.model.strip():
            clean_model = get_printer_spec(payload.model)["model"] if eff_drv == "bambu" else payload.model.strip()
        clean_ams_type: str | None = None
        if payload.ams_type is not None:
            cand_ams = payload.ams_type.strip().lower()
            if cand_ams == "ams":
                cand_ams = "ams_std"
            if cand_ams in AMS_TYPES:
                clean_ams_type = cand_ams
        clean_ams_count: int | None = (
            max(0, min(4, int(payload.ams_count))) if payload.ams_count is not None else None
        )
        clean_ht_count: int | None = (
            max(0, min(8, int(payload.ht_count))) if payload.ht_count is not None else None
        )

        fset = payload.model_fields_set
        clear_mounted = 0
        mounted_val: int | None = None
        if "mounted_spool_id" in fset:
            if payload.mounted_spool_id is None or int(payload.mounted_spool_id) <= 0:
                clear_mounted = 1
            else:
                mounted_val = await _require_existing_spool_id(conn, int(payload.mounted_spool_id))

        try:
            await _apply_active_printer_update(conn, pr, payload, fset, eff_drv, clean_model, clean_ams_type, clean_ams_count, clean_ht_count, clear_mounted, mounted_val)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Another printer already uses this serial number.") from exc
        await conn.commit()
    finally:
        await conn.close()
    await hub.reload_active_printer_meta()
    await hub.force_reconnect()
    await hub.broadcast("refresh")
    return {"ok": True}


async def _apply_active_printer_update(conn, pr, payload, fset, eff_drv, clean_model, clean_ams_type, clean_ams_count, clean_ht_count, clear_mounted, mounted_val) -> None:
    if pr:
        pr_id = int(pr["id"])
        await conn.execute(
            """
            UPDATE printers
            SET name = COALESCE(NULLIF(?, ''), name),
                brand = COALESCE(NULLIF(?, ''), brand),
                driver_type = COALESCE(NULLIF(?, ''), driver_type),
                ip_address = COALESCE(NULLIF(?, ''), ip_address),
                port = COALESCE(?, port),
                api_key = COALESCE(NULLIF(?, ''), api_key),
                camera_url = COALESCE(?, camera_url),
                access_code = COALESCE(NULLIF(?, ''), access_code),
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
                payload.ip_address.strip() if payload.ip_address is not None else None,
                int(payload.port) if payload.port is not None else None,
                payload.api_key.strip() if payload.api_key is not None else None,
                payload.camera_url.strip() if payload.camera_url is not None else None,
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
        if mounted_val is not None:
            await _sync_external_slot_assignment(conn, new_pr_id, mounted_val)
        await _seed_default_maintenance_if_empty(conn, new_pr_id, ins_model, 0.0)


@app.post("/api/printer/reconnect")
async def reconnect_printer():
    await hub.force_reconnect()
    return {"ok": True}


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


@app.patch("/api/settings")
async def patch_settings(payload: dict[str, Any], request: Request):
    is_pair_auth = await _request_has_pair_auth(request)
    pair_auth_only_keys = {
        "backup_local_dir",
        "webdav_url",
        "webdav_user",
        "webdav_password",
        "dropbox_access_token",
        "discord_webhook_url",
        "ntfy_topic",
        "smart_plug_enabled",
        "smart_plug_type",
        "smart_plug_ip",
        "smart_plug_user",
        "smart_plug_password",
        "smart_plug_device_id",
        "smart_plug_local_key",
        "gemini_api_key",
        "thingiverse_api_token",
        "start_with_windows",
        "close_to_tray",
    }
    allowed = {
        "language",
        "auto_check_updates",
        "update_channel",
        "preferred_slicer",
        "export_all_slicers",
        "default_cost_per_kg",
        "energy_cost_per_kwh",
        "energy_night_rate_kwh",
        "energy_night_tariff_enabled",
        "energy_night_start",
        "energy_night_end",
        "energy_g12_midday_enabled",
        "energy_g12_midday_start",
        "energy_g12_midday_end",
        "energy_g12_weekend_enabled",
        "bambu_cloud_region",
        "printer_avg_watts",
        "machine_depreciation_pln_h",
        "labor_rate_pln_h",
        "printer_purchase_price_pln",
        "voice_tts_enabled",
        "auto_finish_photo",
        "auto_clear_finished_after_cooldown",
        "blink_led_on_finish",
        "active_fan_until_bed_cooled",
        "disable_ams_auto_unload",
        "prints_since_pei_wash",
        "low_spool_threshold_g",
        "notify_low_spool",
        "per_print_overhead_g",
        "dynamic_gcode_overhead",
        "m983_flow_cal_overhead_g",
        "track_manual_load_purge",
        "manual_load_purge_g",
        "use_density_correction",
        "per_material_calibration",
        "ams_change_waste_g",
        "waste_multiplier_pct",
        "auto_calibrate_waste_factor",
        "extra_reusable_spools",
        "watch_windows_downloads",
        "auto_open_caught_in_studio",
        "studio_inject_ams_spools",
        "studio_auto_sync_spools",
        "studio_sync_interval_min",
        "studio_weight_in_preset_name",
        "backup_auto_enabled",
        "backup_interval_hours",
        "backup_after_print",
        "backup_keep_count",
        "backup_include_thumbnails",
        "backup_local_dir",
        "backup_sync_documents_local",
        "backup_sync_gdrive_local",
        "backup_sync_onedrive_local",
        "backup_sync_dropbox_local",
        "backup_sync_mega_local",
        "dropbox_access_token",
        "webdav_url",
        "webdav_user",
        "webdav_password",
        "csv_delimiter",
        "search_bilingual_enabled",
        "search_default_sort",
        "rec_preferred_themes",
        "gamification_enabled",
        "reorder_lead_days",
        "thingiverse_api_token",
        "currency",
        "cloud_sync_enabled",
        "cloud_sync_interval_sec",
        "auto_create_rfid_spools",
        "cloud_baseline_task_id",
        "ai_guard_enabled",
        "ai_guard_interval_sec",
        "ai_guard_sensitivity",
        "ai_guard_auto_pause",
        "ai_guard_auto_light",
        "gemini_api_key",
        "smart_plug_enabled",
        "smart_plug_type",
        "smart_plug_ip",
        "smart_plug_user",
        "smart_plug_password",
        "smart_plug_device_id",
        "smart_plug_local_key",
        "smart_plug_auto_off_night",
        "smart_plug_off_nozzle_c",
        "quiet_hours_enabled",
        "quiet_hours_start",
        "quiet_hours_end",
        "notify_windows_toast",
        "notify_browser",
        "notify_sound",
        "notify_print_finish",
        "notify_print_failed",
        "notify_stage_changes",
        "notify_progress_milestones",
        "notify_bed_cooled",
        "bed_cooled_temp_c",
        "notify_drying_reminder",
        "notify_maintenance_due",
        "notify_printer_offline",
        "notify_printer_online",
        "dry_days_pa_tpu",
        "dry_days_petg_abs",
        "dry_days_pla",
        "dry_days_petg_tpu",
        "ntfy_topic",
        "discord_webhook_url",
        "start_with_windows",
        "close_to_tray",
        "pei_wash_interval_prints",
        "maintenance_warn_before_hours",
        "ams_humidity_alert_pct",
        "notify_ams_humidity",
        "quote_default_margin_pct",
        "quote_default_vat_pct",
        "quote_default_waste_pct",
        "quote_default_risk_pct",
        "default_spool_tare_g",
        "default_filament_diameter_mm",
        "auto_archive_empty_g",
        "temp_unit",
        "ui_theme",
        "ui_density",
        "ui_experience_mode",
    }
    secret_non_empty_keys = {
        "gemini_api_key",
        "smart_plug_password",
        "smart_plug_local_key",
        "dropbox_access_token",
        "webdav_password",
        "thingiverse_api_token",
    }
    numeric_setting_bounds: dict[str, tuple[float, float, bool]] = {
        "default_cost_per_kg": (0.0, 100000.0, False),
        "energy_cost_per_kwh": (0.0, 1000.0, False),
        "energy_night_rate_kwh": (0.0, 1000.0, False),
        "printer_avg_watts": (0.0, 50000.0, False),
        "machine_depreciation_pln_h": (0.0, 10000.0, False),
        "labor_rate_pln_h": (0.0, 10000.0, False),
        "printer_purchase_price_pln": (0.0, 10000000.0, False),
        "low_spool_threshold_g": (0.0, 50000.0, False),
        "per_print_overhead_g": (0.0, 25.0, False),
        "m983_flow_cal_overhead_g": (0.0, 5.0, False),
        "manual_load_purge_g": (0.0, 10.0, False),
        "ams_change_waste_g": (0.0, 3.0, False),
        "waste_multiplier_pct": (0.0, 15.0, False),
        "smart_plug_off_nozzle_c": (0.0, 500.0, False),
        "bed_cooled_temp_c": (0.0, 200.0, False),
        "prints_since_pei_wash": (0.0, 100000.0, True),
        "extra_reusable_spools": (0.0, 99.0, True),
        "studio_sync_interval_min": (1.0, 10080.0, True),
        "backup_interval_hours": (1.0, 8760.0, True),
        "backup_keep_count": (1.0, 1000.0, True),
        "reorder_lead_days": (0.0, 365.0, True),
        "cloud_sync_interval_sec": (5.0, 86400.0, True),
        "ai_guard_interval_sec": (5.0, 3600.0, True),
        "ai_guard_sensitivity": (0.0, 100.0, False),
        "dry_days_pa_tpu": (0.0, 3650.0, True),
        "dry_days_petg_abs": (0.0, 3650.0, True),
        "dry_days_pla": (0.0, 3650.0, True),
        "dry_days_petg_tpu": (0.0, 3650.0, True),
        "pei_wash_interval_prints": (0.0, 1000.0, True),
        "maintenance_warn_before_hours": (0.0, 500.0, False),
        "ams_humidity_alert_pct": (10.0, 95.0, True),
        "quote_default_margin_pct": (0.0, 500.0, False),
        "quote_default_vat_pct": (0.0, 100.0, False),
        "quote_default_waste_pct": (0.0, 100.0, False),
        "quote_default_risk_pct": (0.0, 100.0, False),
        "default_spool_tare_g": (0.0, 2000.0, False),
        "default_filament_diameter_mm": (1.0, 3.5, False),
        "auto_archive_empty_g": (0.0, 100.0, False),
    }
    enum_setting_values: dict[str, set[str]] = {
        "language": {"en", "pl", "de", "es", "fr", "cs"},
        "temp_unit": {"C", "F"},
        "ui_theme": {"dark", "oled", "light"},
        "ui_density": {"comfortable", "compact"},
        "ui_experience_mode": {"clean", "expert"},
        "csv_delimiter": {";", ",", "\t"},
        "smart_plug_type": {"shelly", "tasmota", "tapo", "kasa", "tuya", "ha", "webhook"},
        "preferred_slicer": {"auto", "bambu", "orca", "prusa", "bambu_studio", "orcaslicer", "prusaslicer", "creality_print"},
        "update_channel": {"stable", "alpha"},
        "search_default_sort": {"smart", "popular", "newest"},
        "bambu_cloud_region": {"global", "cn"},
    }
    bool_setting_keys = {
        "auto_check_updates",
        "export_all_slicers",
        "energy_night_tariff_enabled",
        "energy_g12_midday_enabled",
        "energy_midday_cheap_enabled",
        "energy_g12_weekend_enabled",
        "energy_weekend_cheap_enabled",
        "voice_tts_enabled",
        "auto_finish_photo",
        "auto_clear_finished_after_cooldown",
        "blink_led_on_finish",
        "active_fan_until_bed_cooled",
        "disable_ams_auto_unload",
        "notify_low_spool",
        "dynamic_gcode_overhead",
        "track_manual_load_purge",
        "use_density_correction",
        "per_material_calibration",
        "auto_calibrate_waste_factor",
        "watch_windows_downloads",
        "auto_open_caught_in_studio",
        "studio_inject_ams_spools",
        "studio_auto_sync_spools",
        "studio_weight_in_preset_name",
        "backup_auto_enabled",
        "backup_after_print",
        "backup_include_thumbnails",
        "backup_sync_documents_local",
        "backup_sync_gdrive_local",
        "backup_sync_onedrive_local",
        "backup_sync_dropbox_local",
        "backup_sync_mega_local",
        "search_bilingual_enabled",
        "gamification_enabled",
        "cloud_sync_enabled",
        "auto_create_rfid_spools",
        "ai_guard_enabled",
        "ai_guard_auto_pause",
        "ai_guard_auto_light",
        "smart_plug_enabled",
        "smart_plug_auto_off_night",
        "quiet_hours_enabled",
        "notify_windows_toast",
        "notify_browser",
        "notify_sound",
        "notify_print_finish",
        "notify_print_failed",
        "notify_stage_changes",
        "notify_progress_milestones",
        "notify_bed_cooled",
        "notify_drying_reminder",
        "notify_maintenance_due",
        "notify_printer_offline",
        "notify_printer_online",
        "start_with_windows",
        "close_to_tray",
        "notify_ams_humidity",
    }
    hhmm_setting_keys = {
        "energy_night_start",
        "energy_night_end",
        "energy_midday_start",
        "energy_midday_end",
        "energy_g12_midday_start",
        "energy_g12_midday_end",
        "quiet_hours_start",
        "quiet_hours_end",
    }

    _setting_aliases = {
        "energy_midday_cheap_enabled": "energy_g12_midday_enabled",
        "energy_midday_start": "energy_g12_midday_start",
        "energy_midday_end": "energy_g12_midday_end",
        "energy_weekend_cheap_enabled": "energy_g12_weekend_enabled",
    }
    validated_updates: list[tuple[str, str]] = []
    studio_keys_touched = False
    ai_guard_toggled: bool | None = None
    for raw_k, v in payload.items():
        k = _setting_aliases.get(raw_k, raw_k)
        if k not in allowed or v is None:
            continue
        if k in pair_auth_only_keys and not is_pair_auth:
            raise HTTPException(
                status_code=403,
                detail=f"Setting '{k}' requires local PC access or a paired mobile token.",
            )
        if k in secret_non_empty_keys and str(v).strip() == "":
            continue
        if k == "cloud_baseline_task_id":
            if isinstance(v, bool):
                raise HTTPException(status_code=422, detail="Setting 'cloud_baseline_task_id' must be a non-negative integer.")
            if isinstance(v, float):
                if not math.isfinite(v) or not v.is_integer() or int(v) < 0:
                    raise HTTPException(status_code=422, detail="Setting 'cloud_baseline_task_id' must be a non-negative integer.")
                validated_updates.append((k, str(int(v))))
                continue
            raw_tid = str(v).strip()
            if raw_tid != "":
                try:
                    iv = int(raw_tid)
                except ValueError:
                    raise HTTPException(status_code=422, detail="Setting 'cloud_baseline_task_id' must be a non-negative integer.")
                if iv < 0:
                    raise HTTPException(status_code=422, detail="Setting 'cloud_baseline_task_id' must be a non-negative integer.")
                raw_tid = str(iv)
            validated_updates.append((k, raw_tid))
            continue
        if k == "backup_local_dir":
            if isinstance(v, bool) or isinstance(v, (int, float)):
                raise HTTPException(status_code=422, detail="Invalid backup_local_dir.")
            raw_bdir = str(v).strip()
            if raw_bdir != "":
                if "\x00" in raw_bdir or raw_bdir.rstrip("/\\") == "" or re.match(r"^[A-Za-z]:[/\\]*$", raw_bdir):
                    raise HTTPException(status_code=422, detail="Backup directory cannot be a bare filesystem root.")
                if raw_bdir.lower() in ("true", "false"):
                    raise HTTPException(status_code=422, detail="Invalid backup_local_dir.")
                try:
                    p_res = Path(raw_bdir).resolve()
                except Exception:
                    raise HTTPException(status_code=422, detail="Invalid backup directory path.")
                if p_res.parent == p_res:
                    raise HTTPException(status_code=422, detail="Backup directory cannot be a bare filesystem root.")
            validated_updates.append((k, raw_bdir))
            continue
        if k in numeric_setting_bounds:
            lo, hi, is_int = numeric_setting_bounds[k]
            if isinstance(v, bool):
                raise HTTPException(status_code=422, detail=f"Setting '{k}' must be a finite number.")
            try:
                fv = float(str(v).strip())
            except (ValueError, TypeError):
                raise HTTPException(status_code=422, detail=f"Setting '{k}' must be a finite number.")
            if not math.isfinite(fv) or fv < lo or fv > hi:
                raise HTTPException(status_code=422, detail=f"Setting '{k}' must be a finite number between {lo} and {hi}.")
            if is_int and not fv.is_integer():
                raise HTTPException(status_code=422, detail=f"Setting '{k}' must be an integer between {int(lo)} and {int(hi)}.")
            val_str = str(int(fv)) if is_int else str(fv)
            validated_updates.append((k, val_str))
            continue

        if k in bool_setting_keys:
            if isinstance(v, bool):
                b_val = v
            elif isinstance(v, str) and v.strip().lower() in ("true", "false", "1", "0", "yes", "no", "on", "off"):
                b_val = v.strip().lower() in ("true", "1", "yes", "on")
            elif isinstance(v, int) and v in (0, 1):
                b_val = bool(v)
            else:
                raise HTTPException(status_code=422, detail=f"Setting '{k}' must be a boolean.")
            val_str = "true" if b_val else "false"
            validated_updates.append((k, val_str))
            if k == "ai_guard_enabled":
                ai_guard_toggled = b_val
            if k == "studio_auto_sync_spools":
                studio_keys_touched = True
            continue

        if k in enum_setting_values:
            raw_ev = str(v).strip()
            norm_ev = raw_ev.upper() if k == "temp_unit" else (raw_ev if k == "csv_delimiter" else raw_ev.lower())
            if norm_ev not in enum_setting_values[k]:
                raise HTTPException(
                    status_code=422,
                    detail=f"Setting '{k}' must be one of {sorted(enum_setting_values[k])}.",
                )
            validated_updates.append((k, norm_ev))
            continue

        if k in hhmm_setting_keys:
            raw_t = str(v).strip()
            if not re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", raw_t):
                raise HTTPException(status_code=422, detail=f"Setting '{k}' must be HH:MM (00:00–23:59).")
            validated_updates.append((k, raw_t))
            continue

        if k == "discord_webhook_url":
            raw_wh = str(v).strip()
            if raw_wh and not raw_wh.lower().startswith(("https://", "http://")):
                raise HTTPException(status_code=422, detail="Setting 'discord_webhook_url' must start with https:// or http://.")
            validated_updates.append((k, raw_wh))
            continue

        if isinstance(v, bool):
            val_str = "true" if v else "false"
            validated_updates.append((k, val_str))
            if k == "ai_guard_enabled":
                ai_guard_toggled = v
        else:
            val_str = str(v).strip() if k == "gemini_api_key" else str(v)
            validated_updates.append((k, val_str))
            if k == "ai_guard_enabled":
                ai_guard_toggled = val_str.strip().lower() in ("true", "1", "yes", "on")
        if k == "studio_auto_sync_spools":
            studio_keys_touched = True

    if payload.get("clear_gemini_api_key") is True and not is_pair_auth:
        raise HTTPException(
            status_code=403,
            detail="Clearing 'gemini_api_key' requires local PC access or a paired mobile token.",
        )

    ui_lang = "en"
    conn = await get_db()
    try:
        if payload.get("clear_gemini_api_key") is True:
            await set_setting(conn, "gemini_api_key", "")
        for k, val_str in validated_updates:
            await set_setting(conn, k, val_str)
        ui_lang = (await get_setting(conn, "language", "en") or "en").strip().lower()
        await conn.commit()
    finally:
        await conn.close()
    if ai_guard_toggled is not None:
        ai_res = ai_camera_guard.set_enabled(ai_guard_toggled, ui_lang)
        try:
            await hub.broadcast_raw({"type": "ai_guard_update", "ai_guard": ai_res})
        except Exception:
            pass
    await hub.refresh_prefs()
    await smart_plug_manager.poll_status()
    if studio_keys_touched:
        _trigger_studio_filament_autosync()
    if "start_with_windows" in payload:
        _apply_windows_autostart_pref(str(payload.get("start_with_windows")).strip().lower() in ("true", "1", "yes", "on"))
    await hub.broadcast("refresh")
    return {"ok": True}


@app.post("/api/import/bambuddy")
async def trigger_bambuddy_import():
    res = await import_from_bambuddy()
    await hub.force_reconnect()
    return res


# --- v3.0: AI Guard, Smart Plug, QR/NFC Labels, Pricing Quote, 3D Model Hub & Print Queue ---


class GeminiKeyTestPayload(BaseModel):
    api_key: str | None = None


@app.post("/api/ai-guard/test-key")
async def test_gemini_vision_key(payload: GeminiKeyTestPayload | None = None):
    raw_key = (payload.api_key or "").strip() if payload and payload.api_key else ""
    if not raw_key:
        conn = await get_db()
        try:
            raw_key = (await get_setting(conn, "gemini_api_key", "") or "").strip()
        finally:
            await conn.close()
    return await ai_camera_guard.test_gemini_api_key(raw_key)


@app.post("/api/ai-guard/check-now")
@app.post("/api/ai-guard/inspect")
async def trigger_ai_guard_check():
    return await ai_camera_guard.inspect_now(hub, manual_trigger=True)


@app.get("/api/streamdeck/status")
async def get_streamdeck_status(request: Request):
    """Lightweight live snapshot for Elgato Stream Deck (Keypad + Stream Deck+ Encoders)."""
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        low_thr = _float_set(settings, "low_spool_threshold_g", 100.0)
        ui_lang = (settings.get("language") or "en").strip()

        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        printer_row = await cur_p.fetchone()
        slots, assignments_by_spool = await _build_slots_view(conn, printer_row, default_cost_kg, settings)

        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        spools = [_serialize_spool(r, default_cost_kg, assignments_by_spool, settings) for r in await cur_s.fetchall()]
    finally:
        await conn.close()

    spools_by_id = {int(s["id"]): s for s in spools}
    for sl in slots:
        if sl.get("spool") and int(sl["spool"]["id"]) in spools_by_id:
            sl["spool"] = spools_by_id[int(sl["spool"]["id"])]

    active_fil = _compute_active_print_filament(hub.state, slots, spools, None, lang=ui_lang, settings=settings)

    def _pack_spool(sp: dict[str, Any] | None, label_fallback: str = "Empty") -> dict[str, Any] | None:
        if not sp:
            return None
        rem_g = round(float(sp.get("remaining_g") or 0.0), 1)
        lbl_w = max(1.0, float(sp.get("label_weight") or 1000.0))
        return {
            "id": int(sp["id"]),
            "brand": sp.get("brand") or "",
            "material": sp.get("material") or "PLA",
            "subtype": sp.get("subtype") or "",
            "color_name": sp.get("color_name") or label_fallback,
            "hex": sp.get("hex") or "#00AE42",
            "remaining_g": rem_g,
            "label_weight": round(lbl_w, 1),
            "pct_remaining": max(0, min(100, int(round((rem_g / lbl_w) * 100.0)))),
            "low_spool": rem_g < low_thr,
        }

    mounted_id = hub.state.get("mounted_spool_id") or (printer_row["mounted_spool_id"] if (printer_row and "mounted_spool_id" in printer_row.keys()) else None)
    active_sp_dict = spools_by_id.get(int(active_fil["spool_id"])) if (active_fil and active_fil.get("spool_id")) else None
    if active_sp_dict is None and mounted_id:
        active_sp_dict = spools_by_id.get(int(mounted_id))
    if active_sp_dict is None:
        ext_sl = next((sl for sl in slots if sl.get("spool")), None)
        if ext_sl:
            active_sp_dict = ext_sl["spool"]

    ams_slots_out: list[dict[str, Any]] = []
    non_ext_slots = [sl for sl in slots if not sl.get("is_external")]
    for idx in range(4):
        sl = non_ext_slots[idx] if idx < len(non_ext_slots) else None
        hw = (sl or {}).get("hardware") or {}
        sp_packed = _pack_spool(sl.get("spool") if sl else None, f"AMS {idx + 1}")
        if sp_packed is None and hw.get("tray_type"):
            raw_rem = hw.get("remain") if hw.get("remain") is not None else hw.get("remain_pct")
            try:
                rem_pct = int(raw_rem) if (raw_rem is not None and int(raw_rem) >= 0) else 50
            except (TypeError, ValueError):
                rem_pct = 50
            rem_pct = max(0, min(100, rem_pct))
            try:
                tray_w = float(hw.get("tray_weight") or 1000.0)
                if not math.isfinite(tray_w) or tray_w <= 0:
                    tray_w = 1000.0
            except (TypeError, ValueError):
                tray_w = 1000.0
            est_rem_g = round((rem_pct / 100.0) * tray_w, 0)
            sp_packed = {
                "id": None,
                "brand": "AMS RFID",
                "material": str(hw.get("tray_type") or "PLA"),
                "subtype": "",
                "color_name": f"Slot {idx + 1}",
                "hex": str(hw.get("hex") or "#38BDF8"),
                "remaining_g": est_rem_g,
                "label_weight": round(tray_w, 1),
                "pct_remaining": rem_pct,
                "low_spool": est_rem_g < low_thr,
            }
        ams_slots_out.append(
            {
                "index": idx + 1,
                "slot_key": f"ams_{idx + 1}",
                "title": (sl.get("title") if sl else None) or f"AMS {idx + 1}",
                "is_active": bool(sl.get("is_active_extruder")) if sl else False,
                "spool": sp_packed,
            }
        )

    ai_enabled_now = _bool_set(settings, "ai_guard_enabled", True)
    ai_raw = ai_camera_guard.last_result or {}
    if not ai_enabled_now:
        ai_status_sd = "disabled"
        anom = 0.0
    else:
        ai_status_sd = str(ai_raw.get("status") or "idle").lower()
        anom = round(
            max(
                float(ai_raw.get("anomaly_score") or 0.0),
                float(ai_raw.get("spaghetti_score") or 0.0),
                float(ai_raw.get("blob_score") or 0.0),
            ),
            1,
        )
    base_url = str(request.base_url).rstrip("/")
    is_sd_online = bool(
        hub.state.get("printer_online")
        or hub.state.get("connected")
        or hub.state.get("lan_connected")
        or hub.state.get("cloud_mqtt_connected")
    )
    return {
        "ok": True,
        "version": app.version,
        "dashboard_url": base_url,
        "low_spool_threshold_g": low_thr,
        "printer": {
            "name": hub.state.get("name") or (printer_row["name"] if printer_row else "SpoolPilot"),
            "model": hub.state.get("model") or (printer_row["model"] if printer_row else "3D Printer"),
            "driver_type": hub.state.get("driver_type") or "bambu",
            "online": is_sd_online,
            "printer_online": is_sd_online,
            "broker_connected": bool(hub.state.get("broker_connected")),
            "connection_mode": str(hub.state.get("connection_mode") or "disconnected"),
            "last_seen": hub.state.get("last_seen") or hub.state.get("last_message_at"),
            "online_since": hub.state.get("online_since"),
            "offline_since": hub.state.get("offline_since"),
            "gcode_state": str(hub.state.get("gcode_state") or "OFFLINE").upper(),
            "progress_pct": int(hub.state.get("progress_pct") or 0),
            "remaining_minutes": int(hub.state.get("remaining_minutes") or 0),
            "current_layer": int(hub.state.get("current_layer") or 0),
            "total_layers": int(hub.state.get("total_layers") or 0),
            "job_name": hub.state.get("subtask_name") or hub.state.get("gcode_file") or "",
            "nozzle_temp": round(float(hub.state.get("nozzle_temp") or 0.0), 1),
            "nozzle_target": round(float(hub.state.get("nozzle_target") or 0.0), 1),
            "bed_temp": round(float(hub.state.get("bed_temp") or 0.0), 1),
            "bed_target": round(float(hub.state.get("bed_target") or 0.0), 1),
            "chamber_light": bool(hub.state.get("chamber_light")),
            "filament_used_g": round(float(hub.state.get("filament_used_g") or 0.0), 1),
        },
        "active_spool": {
            "slot_key": "active",
            "title": (active_fil.get("slot_label") if active_fil else None) or "Active Spool",
            "spool": _pack_spool(active_sp_dict, "Mounted"),
        },
        "ams_slots": ams_slots_out,
        "ai_guard": {
            "enabled": ai_enabled_now,
            "status": ai_status_sd,
            "anomaly_score": anom,
            "spaghetti_score": round(float(ai_raw.get("spaghetti_score") or 0.0), 1) if ai_enabled_now else 0.0,
            "blob_score": round(float(ai_raw.get("blob_score") or 0.0), 1) if ai_enabled_now else 0.0,
            "confidence": round(float(ai_raw.get("confidence") or 0.0), 1) if ai_enabled_now else 0.0,
            "engine": str(ai_raw.get("engine") or "cv_v2") if ai_enabled_now else "off",
            "checked_at": ai_raw.get("checked_at") if ai_enabled_now else None,
            "summary": (ai_raw.get("summary") or ai_raw.get("summary_pl") or "") if ai_enabled_now else "AI Spaghetti Guard is OFF.",
        },
    }


@app.get("/api/ai-guard/logs")
async def list_ai_guard_logs():
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM ai_guard_logs ORDER BY id DESC LIMIT 30")
        rows = [
            {**dict(r), "photo_url": f"/photos/{r['photo_file']}" if r["photo_file"] else None}
            for r in await cur.fetchall()
        ]
        return {"items": rows, "latest": ai_camera_guard.last_result}
    finally:
        await conn.close()


class SmartPlugPowerPayload(BaseModel):
    on: bool


class SmartPlugAutoOffPayload(BaseModel):
    armed: bool


@app.get("/api/smart-plug/status")
async def get_smart_plug_status():
    return await smart_plug_manager.poll_status()


@app.post("/api/smart-plug/power")
async def set_smart_plug_power(payload: SmartPlugPowerPayload):
    res = await smart_plug_manager.switch_power(payload.on)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Smart plug communication error")
    return res


@app.post("/api/smart-plug/auto-off")
async def set_smart_plug_auto_off(payload: SmartPlugAutoOffPayload):
    return await smart_plug_manager.set_auto_off_armed(payload.armed)


@app.get("/spools/labels", response_class=HTMLResponse)
async def printable_qr_labels_page(request: Request, lang: str = ""):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        spools = [_serialize_spool(r, default_cost_kg, None, settings) for r in await cur.fetchall()]
        ui_lang = (lang or settings.get("language") or "en").strip()
    finally:
        await conn.close()
    port = _resolve_server_port(request)
    host_url = f"http://{get_local_lan_ip()}:{port}"
    return HTMLResponse(render_printable_qr_labels_html(spools, host_url, lang=ui_lang))


@app.get("/s/{spool_id}", response_class=HTMLResponse)
async def quick_spool_nfc_qr_page(spool_id: int, lang: str = ""):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Spool not found")
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        slots, assignments_by_spool = await _build_slots_view(conn, pr, default_cost_kg, settings)
        spool = _serialize_spool(row, default_cost_kg, assignments_by_spool, settings)
        ui_lang = (lang or settings.get("language") or "en").strip()
    finally:
        await conn.close()
    return HTMLResponse(render_quick_spool_nfc_page(spool, slots=slots, lang=ui_lang))


@app.get("/api/spools/{spool_id}/qr")
async def get_spool_qr_info(spool_id: int, request: Request):
    port = _resolve_server_port(request)
    lan_url = f"http://{get_local_lan_ip()}:{port}/s/{spool_id}"
    return {
        "spool_id": spool_id,
        "quick_url": lan_url,
        "nfc_deep_link": f"spoolpilot://spool/{spool_id}",
        "qr_data_uri": make_qr_data_uri(lan_url),
    }


@app.get("/api/spools/{spool_id}/qr.png")
async def get_spool_qr_png(spool_id: int, request: Request):
    port = _resolve_server_port(request)
    lan_url = f"http://{get_local_lan_ip()}:{port}/s/{spool_id}"
    return Response(
        content=make_qr_png_bytes(lan_url),
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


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


@app.post("/api/pricing/calculate")
async def api_calculate_quote(payload: QuoteCalcRequest):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
    finally:
        await conn.close()
    active_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
    pr_watts = float(pr["avg_watts"]) if (pr and "avg_watts" in pr.keys() and pr["avg_watts"] and float(pr["avg_watts"]) > 0) else 0.0
    eff_watts = (
        float(payload.avg_watts)
        if payload.avg_watts is not None
        else (pr_watts or _float_set(settings, "printer_avg_watts", float(active_spec.get("avg_watts") or 95.0)))
    )
    fil_rate = (
        float(payload.filament_cost_per_kg)
        if payload.filament_cost_per_kg is not None
        else _float_set(settings, "default_cost_per_kg", 60.0)
    )
    eff_grams = payload.grams if payload.grams is not None else (payload.filament_grams if payload.filament_grams is not None else 25.0)
    eff_secs = payload.print_seconds if payload.print_seconds is not None else (payload.duration_seconds if payload.duration_seconds is not None else 3600)
    eff_rate = (
        float(payload.energy_rate_kwh)
        if payload.energy_rate_kwh is not None
        else (get_average_energy_rate(settings, eff_secs) if eff_secs > 0 else get_effective_energy_rate(settings))
    )
    eff_depr = (
        float(payload.depreciation_pln_h)
        if payload.depreciation_pln_h is not None
        else _float_set(settings, "machine_depreciation_pln_h", 1.50)
    )
    eff_labor = (
        float(payload.labor_rate_pln_h)
        if payload.labor_rate_pln_h is not None
        else _float_set(settings, "labor_rate_pln_h", 40.0)
    )
    return calculate_print_quote(
        title=payload.title,
        grams=eff_grams,
        print_seconds=eff_secs,
        filament_cost_per_kg=fil_rate,
        waste_pct=payload.waste_pct,
        energy_rate_kwh=eff_rate,
        avg_watts=eff_watts,
        depreciation_pln_h=eff_depr,
        prep_minutes=payload.prep_minutes,
        labor_rate_pln_h=eff_labor,
        failure_risk_pct=payload.failure_risk_pct,
        friend_markup_pct=payload.friend_markup_pct,
        client_markup_pct=payload.client_markup_pct,
        quantity=payload.quantity,
        vat_pct=payload.vat_pct,
        lang=settings.get("language") or "en",
        currency=settings.get("currency") or "PLN",
    )


@app.get("/api/models/search")
async def api_search_3d_models(
    q: str = "",
    platform: str = "all",
    page: int = Query(1, ge=1),
    sort: str = "smart",
    only_3mf: bool = False,
    only_my_spools: bool = False,
    match_ams_palette: bool = False,
    spool_killer_mode: bool = False,
    spool_id: int = 0,
    material: str = "",
    min_grams: float = 0.0,
    max_grams: float = 0.0,
    min_minutes: int = 0,
    max_minutes: int = 0,
    finish_by_hhmm: str = "",
    max_cost_pln: float = 0.0,
    no_supports: bool = False,
    no_hardware: bool = False,
    multicolor_only: bool = False,
    single_color_only: bool = False,
    vase_mode_only: bool = False,
    fits_active_bed: bool = False,
    hide_printed: bool = False,
    only_bookmarked: bool = False,
    can_inspect_only: bool = False,
    min_rating: float = 0.0,
    min_downloads: int = 0,
    min_likes: int = 0,
    open_license_only: bool = False,
    bilingual: bool | None = None,
):
    conn = await get_db()
    try:
        all_spools, _, settings = await _load_serialized_spools(conn)
        token = settings.get("bambu_cloud_token")
        tv_token = settings.get("thingiverse_api_token") or ""
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        energy_rate = _float_set(settings, "energy_cost_per_kwh", 1.15)
        avg_watts = _float_set(settings, "printer_avg_watts", 95.0)
        gamif_on = _bool_set(settings, "gamification_enabled", True)
        use_bilingual = bilingual if bilingual is not None else _bool_set(settings, "search_bilingual_enabled", True)

        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        active_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
        bed_mm = (
            int(active_spec.get("bed_x") or 180),
            int(active_spec.get("bed_y") or 180),
            int(active_spec.get("bed_z") or 180),
        )

        cur_bm = await conn.execute("SELECT platform, external_id FROM saved_models")
        bm_keys = {(str(r["platform"]), str(r["external_id"])) for r in await cur_bm.fetchall()}

        printed_norms: set[str] = set()
        dismissed_keys: set[str] = set()
        taste_kws: list[str] = []
        if hide_printed or sort == "taste":
            cur_pr = await conn.execute("SELECT title FROM prints WHERE status = 'completed' ORDER BY id DESC LIMIT 300")
            for r in await cur_pr.fetchall():
                t = str(r["title"] or "").lower()
                nt = re.sub(r"[^a-z0-9ąćęłńóśźż]+", " ", t).strip()
                if nt:
                    printed_norms.add(nt)
                    taste_kws.extend([w for w in nt.split() if len(w) >= 4][:2])
            cur_dis = await conn.execute("SELECT model_key FROM dismissed_recommendations")
            dismissed_keys = {str(r["model_key"]).lower() for r in await cur_dis.fetchall()}
    finally:
        await conn.close()
    return await search_all_3d_platforms(
        query=q,
        bambu_token=token,
        platform_filter=platform,
        page=page,
        per_source=28,
        sort=(sort or "smart").strip().lower(),
        only_3mf=only_3mf,
        only_my_spools=only_my_spools,
        match_ams_palette=match_ams_palette,
        spool_killer_mode=spool_killer_mode,
        spool_id=int(spool_id or 0),
        material=(material or "").strip(),
        min_grams=max(0.0, float(min_grams or 0.0)),
        max_grams=max(0.0, float(max_grams or 0.0)),
        min_minutes=max(0, int(min_minutes or 0)),
        max_minutes=max(0, int(max_minutes or 0)),
        finish_by_hhmm=(finish_by_hhmm or "").strip(),
        max_cost_pln=max(0.0, float(max_cost_pln or 0.0)),
        no_supports=no_supports,
        no_hardware=no_hardware,
        multicolor_only=multicolor_only,
        single_color_only=single_color_only,
        vase_mode_only=vase_mode_only,
        fits_active_bed=fits_active_bed,
        hide_printed=hide_printed,
        only_bookmarked=only_bookmarked,
        can_inspect_only=can_inspect_only,
        min_rating=max(0.0, float(min_rating or 0.0)),
        min_downloads=max(0, int(min_downloads or 0)),
        min_likes=max(0, int(min_likes or 0)),
        open_license_only=open_license_only,
        bilingual=use_bilingual,
        spools=all_spools,
        bookmarked_keys=bm_keys,
        printed_norms=printed_norms,
        dismissed_keys=dismissed_keys,
        taste_keywords=taste_kws[:24],
        printer_bed_mm=bed_mm,
        gamification_enabled=gamif_on,
        default_cost_kg=default_cost_kg,
        energy_rate_kwh=energy_rate,
        avg_watts=avg_watts,
        thingiverse_token=tv_token,
    )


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


@app.get("/api/models/thangs/{model_id}")
async def api_inspect_thangs(model_id: str):
    try:
        return await inspect_thangs_model(model_id)
    except HTTPException:
        raise
    except (httpx.HTTPStatusError, httpx.HTTPError, ValueError) as exc:
        raise _map_upstream_model_error(exc, "Thangs model") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Thangs lookup error: {exc}") from exc


class ModelBookmarkPayload(BaseModel):
    platform: str
    external_id: str = ""
    id: str = ""
    title: str
    author: str = ""
    thumbnail_url: str = ""
    web_url: str = ""
    weight_g: float = 0.0
    duration_sec: int = 0
    has_3mf: bool = False
    collection_name: str = "Ulubione"

    @field_validator("weight_g")
    @classmethod
    def _val_bm_weight(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 100000.0, "weight_g"))


@app.get("/api/models/bookmarks")
async def list_model_bookmarks(collection: str = "all"):
    conn = await get_db()
    try:
        if collection and collection != "all":
            cur = await conn.execute(
                "SELECT * FROM saved_models WHERE collection_name = ? ORDER BY id DESC LIMIT 300",
                (collection.strip(),),
            )
        else:
            cur = await conn.execute("SELECT * FROM saved_models ORDER BY id DESC LIMIT 300")
        items = [_serialize_saved_bookmark(r) for r in await cur.fetchall()]
        cur_cols = await conn.execute("SELECT DISTINCT collection_name FROM saved_models ORDER BY collection_name ASC")
        collections = [str(r["collection_name"]) for r in await cur_cols.fetchall() if r["collection_name"]]
        if "Ulubione" not in collections:
            collections.insert(0, "Ulubione")
        return {"items": items, "collections": collections}
    finally:
        await conn.close()


@app.post("/api/models/bookmarks")
async def save_model_bookmark(payload: ModelBookmarkPayload):
    ext_id = (payload.external_id or payload.id or "").strip()
    plat = (payload.platform or "web").strip().lower()
    if not ext_id:
        raise HTTPException(status_code=400, detail="Missing model identifier (external_id).")
    col_name = (payload.collection_name or "Ulubione").strip() or "Ulubione"

    conn = await get_db()
    try:
        await conn.execute(
            """
            INSERT INTO saved_models (
                platform, external_id, title, author, thumbnail_url, web_url,
                weight_g, duration_sec, has_3mf, collection_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(platform, external_id) DO UPDATE SET
                title = excluded.title,
                author = excluded.author,
                thumbnail_url = COALESCE(NULLIF(excluded.thumbnail_url, ''), saved_models.thumbnail_url),
                web_url = COALESCE(NULLIF(excluded.web_url, ''), saved_models.web_url),
                weight_g = CASE WHEN excluded.weight_g > 0 THEN excluded.weight_g ELSE saved_models.weight_g END,
                duration_sec = CASE WHEN excluded.duration_sec > 0 THEN excluded.duration_sec ELSE saved_models.duration_sec END,
                has_3mf = MAX(excluded.has_3mf, saved_models.has_3mf),
                collection_name = excluded.collection_name
            """,
            (
                plat,
                ext_id,
                payload.title.strip() or f"Model #{ext_id}",
                payload.author.strip(),
                payload.thumbnail_url.strip(),
                payload.web_url.strip(),
                max(0.0, float(payload.weight_g or 0.0)),
                max(0, int(payload.duration_sec or 0)),
                1 if payload.has_3mf else 0,
                col_name,
            ),
        )
        await conn.commit()
        cur = await conn.execute(
            "SELECT * FROM saved_models WHERE platform = ? AND external_id = ? LIMIT 1",
            (plat, ext_id),
        )
        saved_row = await cur.fetchone()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "bookmark": _serialize_saved_bookmark(saved_row) if saved_row else None}


@app.delete("/api/models/bookmarks/{bookmark_ref:path}")
async def delete_model_bookmark(bookmark_ref: str, platform: str = "", model_id: str = ""):
    ref = (bookmark_ref or "").strip()
    plat = (platform or "").strip().lower()
    ext_id = (model_id or "").strip()
    if ":" in ref and not plat:
        parts = ref.split(":", 1)
        if parts[0] in ("makerworld", "printables", "thangs", "myminifactory", "github", "smithsonian", "thingiverse", "web"):
            plat, ext_id = parts[0], parts[1]

    conn = await get_db()
    deleted_cnt = 0
    try:
        if plat and ext_id:
            cur = await conn.execute(
                "DELETE FROM saved_models WHERE lower(platform) = ? AND external_id = ?",
                (plat, ext_id),
            )
            deleted_cnt += cur.rowcount or 0
        if deleted_cnt == 0 and ref.isdigit():
            cur = await conn.execute("DELETE FROM saved_models WHERE id = ?", (int(ref),))
            deleted_cnt += cur.rowcount or 0
        if deleted_cnt == 0 and ref:
            if plat:
                cur = await conn.execute(
                    "DELETE FROM saved_models WHERE lower(platform) = ? AND external_id = ?",
                    (plat, ref),
                )
            else:
                cur = await conn.execute("DELETE FROM saved_models WHERE external_id = ?", (ref,))
            deleted_cnt += cur.rowcount or 0
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "deleted": deleted_cnt, "bookmark_ref": ref}


@app.get("/api/models/makerworld/{design_id}")
async def api_inspect_makerworld(design_id: str):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        token = settings.get("bambu_cloud_token")
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        energy_rate = _float_set(settings, "energy_cost_per_kwh", 1.15)
        avg_watts = _float_set(settings, "printer_avg_watts", 95.0)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        _, assignments_by_spool = await _build_slots_view(
            conn, pr, default_cost_kg, settings
        )
        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        spools = [_serialize_spool(r, default_cost_kg, assignments_by_spool, settings) for r in await cur_s.fetchall()]
    finally:
        await conn.close()
    try:
        return await inspect_makerworld_design(design_id, token, spools, default_cost_kg, energy_rate, avg_watts)
    except HTTPException:
        raise
    except (httpx.HTTPStatusError, httpx.HTTPError, ValueError) as exc:
        raise _map_upstream_model_error(exc, "MakerWorld design") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"MakerWorld lookup error: {exc}") from exc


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
    cur_q = await conn.execute(
        "SELECT spool_id, COALESCE(SUM(estimated_grams), 0) AS rg FROM print_queue WHERE status = 'queued' AND spool_id IS NOT NULL GROUP BY spool_id"
    )
    res_map = {int(r["spool_id"]): float(r["rg"] or 0.0) for r in await cur_q.fetchall()}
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


@app.post("/api/models/makerworld/open")
async def api_open_makerworld_in_studio(payload: MakerWorldOpenPayload):
    conn = await get_db()
    try:
        _, ams_spools, settings = await _load_serialized_spools(conn)
        token = settings.get("bambu_cloud_token")
    finally:
        await conn.close()
    res = await download_and_open_makerworld_instance(
        payload.instance_id, token, payload.open_studio, active_spools=ams_spools, design_title=payload.title
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "MakerWorld download failed")
    saved = await _upsert_ingested_to_library(res.get("ingested_items") or [])
    await hub.broadcast("refresh")
    return {**res, "library_items": saved}


@app.get("/api/models/printables/{model_id}")
async def api_inspect_printables(model_id: str):
    try:
        return await inspect_printables_model(model_id)
    except HTTPException:
        raise
    except (httpx.HTTPStatusError, httpx.HTTPError, ValueError) as exc:
        raise _map_upstream_model_error(exc, "Printables model") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Printables lookup error: {exc}") from exc


class PrintablesOpenPayload(BaseModel):
    model_id: str
    file_id: str
    filename: str = "model.stl"
    open_studio: bool = True
    inject_spools: bool | None = None


@app.post("/api/models/printables/open")
async def api_open_printables_in_studio(payload: PrintablesOpenPayload):
    conn = await get_db()
    try:
        _, ams_spools, settings = await _load_serialized_spools(conn)
        inj = payload.inject_spools if payload.inject_spools is not None else _bool_set(settings, "studio_inject_ams_spools", True)
    finally:
        await conn.close()
    res = await download_and_open_printables_file(
        payload.model_id, payload.file_id, payload.filename, payload.open_studio, inject_spools=inj, active_spools=ams_spools
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Printables download failed")
    saved = await _upsert_ingested_to_library(res.get("ingested_items") or [])
    await hub.broadcast("refresh")
    return {**res, "library_items": saved}


@app.get("/api/models/github/{owner}/{repo}")
async def api_inspect_github_repo(owner: str, repo: str):
    try:
        return await inspect_github_3d_repo(f"{owner}/{repo}")
    except HTTPException:
        raise
    except (httpx.HTTPStatusError, httpx.HTTPError, ValueError) as exc:
        raise _map_upstream_model_error(exc, "GitHub repo") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"GitHub lookup error: {exc}") from exc


class DirectDownloadOpenPayload(BaseModel):
    url: str
    filename: str = ""
    platform: str = "github"
    source_page: str = ""
    open_studio: bool = True
    inject_spools: bool | None = None


@app.post("/api/models/direct/open")
async def api_open_direct_3d_url(payload: DirectDownloadOpenPayload):
    conn = await get_db()
    try:
        _, ams_spools, settings = await _load_serialized_spools(conn)
        inj = payload.inject_spools if payload.inject_spools is not None else _bool_set(settings, "studio_inject_ams_spools", True)
    finally:
        await conn.close()
    res = await download_direct_3d_url(
        payload.url,
        filename_hint=payload.filename,
        platform=payload.platform,
        source_page=payload.source_page,
        open_studio=payload.open_studio,
        inject_spools=inj,
        active_spools=ams_spools,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Failed to download the 3D file")
    saved = await _upsert_ingested_to_library(res.get("ingested_items") or [])
    await hub.broadcast("refresh")
    return {**res, "library_items": saved}


class ImportAnyUrlPayload(BaseModel):
    url: str
    open_studio: bool = True
    inject_spools: bool | None = None


@app.post("/api/library/import-url")
async def api_import_any_3d_url(payload: ImportAnyUrlPayload):
    conn = await get_db()
    try:
        all_spools, ams_spools, settings = await _load_serialized_spools(conn)
        token = settings.get("bambu_cloud_token")
        inj = payload.inject_spools if payload.inject_spools is not None else _bool_set(settings, "studio_inject_ams_spools", True)
    finally:
        await conn.close()
    try:
        res = await import_from_any_3d_url(
            payload.url, token, all_spools, open_studio=payload.open_studio, inject_spools=inj
        )
    except HTTPException:
        raise
    except (httpx.HTTPStatusError, httpx.HTTPError, ValueError) as exc:
        raise _map_upstream_model_error(exc, "3D URL import") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"3D URL import error: {exc}") from exc
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Failed to import the 3D link")
    saved = await _upsert_ingested_to_library(res.get("ingested_items") or [])
    await hub.broadcast("refresh")
    return {**res, "library_items": saved}


@app.post("/api/library/upload")
async def api_upload_into_library(file: UploadFile = File(...), open_studio: bool = False):
    ensure_dirs()
    safe_name = Path(file.filename or "model.stl").name
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_3D_EXTS and ext != ".zip":
        raise HTTPException(status_code=400, detail="Supported formats: .stl, .3mf, .step, .stp, .obj and .zip packages")
    tmp_root = get_data_dir() / "temp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    tmp_dst = tmp_root / f"in_{uuid.uuid4().hex[:8]}_{safe_name}"
    max_upload_bytes = 150 * 1024 * 1024
    total_written = 0
    try:
        with tmp_dst.open("wb") as out_f:
            while True:
                chunk = await file.read(65536)
                if not chunk:
                    break
                total_written += len(chunk)
                if total_written > max_upload_bytes:
                    raise HTTPException(status_code=413, detail="Uploaded file exceeds the 150 MB limit.")
                out_f.write(chunk)
        if total_written == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        loop = asyncio.get_running_loop()
        ingested = await loop.run_in_executor(
            None,
            lambda: ingest_3d_file_or_zip(tmp_dst, platform="local", preferred_title=Path(safe_name).stem.replace("_", " ")),
        )
    finally:
        tmp_dst.unlink(missing_ok=True)
    if not ingested:
        raise HTTPException(status_code=400, detail="No 3D meshes found inside the uploaded file.")
    saved = await _upsert_ingested_to_library(ingested)

    if open_studio and saved:
        conn = await get_db()
        try:
            _, ams_spools, settings = await _load_serialized_spools(conn)
            inj = _bool_set(settings, "studio_inject_ams_spools", True)
            pref_slicer = (settings.get("preferred_slicer") or "auto").strip().lower()
        finally:
            await conn.close()
        if pref_slicer in ("auto", "bambu", "bambu_studio"):
            launch_bambu_studio_smart_plate([x["file_path"] for x in saved[:6]], ams_spools, inject_spools=inj)
        else:
            open_in_slicer(
                [x["file_path"] for x in saved[:6]],
                slicer_id=pref_slicer,
                active_spools=ams_spools,
                inject_spools=inj,
            )

    await hub.broadcast("refresh")
    return {"ok": True, "items": saved}


@app.post("/api/library/scan-downloads")
async def api_scan_windows_downloads():
    dl_dir = Path.home() / "Downloads"
    if not dl_dir.is_dir():
        return {"ok": False, "imported": 0}
    loop = asyncio.get_running_loop()
    found_files: list[Path] = []
    def _safe_dl_mtime(p: Path) -> float:
        try:
            return p.stat().st_mtime if p.is_file() else 0.0
        except OSError:
            return 0.0
    for f in sorted(dl_dir.iterdir(), key=_safe_dl_mtime, reverse=True):
        try:
            if not f.is_file():
                continue
        except OSError:
            continue
        ext = f.suffix.lower()
        if ext in SUPPORTED_3D_EXTS:
            found_files.append(f)
        elif ext == ".zip" and await loop.run_in_executor(None, zip_contains_3d_models, f):
            found_files.append(f)
        if len(found_files) >= 18:
            break

    all_ingested: list[dict[str, Any]] = []
    for f in found_files:
        items = await loop.run_in_executor(
            None,
            lambda p=f: ingest_3d_file_or_zip(p, platform="downloads", preferred_title=p.stem.replace("_", " ")),
        )
        all_ingested.extend(items)

    saved = await _upsert_ingested_to_library(all_ingested)
    await hub.broadcast("refresh")
    return {"ok": True, "imported": len(saved), "items": saved}


def _enrich_library_item(
    row: dict[str, Any],
    spools: list[dict[str, Any]],
    settings: dict[str, Any],
    printer_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = printer_spec or get_printer_spec("A1 Mini")
    model_name = str(spec.get("model") or "A1 Mini")
    bx = int(spec.get("bed_x") or 180)
    by = int(spec.get("bed_y") or 180)
    bz = int(spec.get("bed_z") or 180)
    vol_str = f"{bx}³ mm" if (bx == by == bz) else f"{bx}×{by}×{bz} mm"

    grams = float(row.get("estimated_grams") or 0.0)
    secs = int(row.get("estimated_seconds") or 0)
    mat = (row.get("filament_type") or "PLA").upper().strip().partition(" ")[0]
    best_sp = next(
        (s for s in spools if s["material"].upper() == mat and s.get("assigned_slots")),
        next((s for s in spools if s["material"].upper() == mat), spools[0] if spools else None),
    )
    fil_rate = float(best_sp["effective_cost_per_kg"]) if best_sp else _float_set(settings, "default_cost_per_kg", 60.0)
    avail_g = float(best_sp.get("free_after_queue_g", best_sp["remaining_g"])) if best_sp else 0.0
    enough = bool(best_sp and avail_g >= grams)
    dr = (best_sp.get("drying") or {}) if best_sp else {}
    wet = bool(dr.get("needs_drying") or dr.get("is_due"))

    quote = calculate_print_quote(
        title=row["title"],
        grams=max(1.0, grams),
        print_seconds=max(300, secs),
        filament_cost_per_kg=fil_rate,
        energy_rate_kwh=_float_set(settings, "energy_cost_per_kwh", 1.15),
        avg_watts=_float_set(settings, "printer_avg_watts", float(spec.get("avg_watts") or 95.0)),
        depreciation_pln_h=_float_set(settings, "machine_depreciation_pln_h", 1.50),
        labor_rate_pln_h=_float_set(settings, "labor_rate_pln_h", 40.0),
    )

    dx = float(row.get("dim_x_mm") or 0.0)
    dy = float(row.get("dim_y_mm") or 0.0)
    dz = float(row.get("dim_z_mm") or 0.0)
    if dx > 0.01 or dy > 0.01 or dz > 0.01:
        fit = evaluate_a1_mini_fit(dx, dy, dz, bed_x=float(bx), bed_y=float(by), bed_z=float(bz))
    else:
        fit = row.get("fits_a1_mini") or "ok"

    is_pl = str(settings.get("language") or "en").strip().lower().startswith("pl")
    if fit == "ok":
        fit_label = f"✅ Mieści się na {model_name} ({vol_str})" if is_pl else f"✅ Fits on {model_name} ({vol_str})"
    elif fit == "rotate45":
        fit_label = f"🔄 Mieści się na {model_name} po obrocie 45°" if is_pl else f"🔄 Fits on {model_name} rotated 45°"
    elif fit.startswith("scale:"):
        fit_label = (
            f"⚠️ Wymaga skalowania do {fit.split(':')[1]}% ({model_name})"
            if is_pl
            else f"⚠️ Needs scaling to {fit.split(':')[1]}% ({model_name})"
        )
    else:
        fit_label = "📐 Model CAD / 3MF" if is_pl else "📐 CAD / 3MF Model"

    if best_sp:
        matched_lbl = (
            f"{best_sp['material']} {best_sp['color_name']} ({avail_g:.0f}g wolne)"
            if is_pl
            else f"{best_sp['material']} {best_sp['color_name']} ({avail_g:.0f}g free)"
        )
    else:
        matched_lbl = "Brak szpuli" if is_pl else "No spool"

    return {
        **row,
        "fits_a1_mini": fit,
        "bed_dims_mm": [bx, by, bz],
        "size_mb": round(float(row.get("size_bytes") or 0) / (1024 * 1024), 2),
        "fit_label": fit_label,
        "fit_label_pl": fit_label,
        "matched_spool_id": best_sp["id"] if best_sp else None,
        "matched_spool_label": matched_lbl,
        "enough_filament": enough,
        "drying_warning": wet,
        "friend_price_pln": quote["friend_total_pln"],
        "client_price_pln": quote["client_total_pln"],
    }


@app.get("/api/library")
async def api_list_model_library(search: str = ""):
    conn = await get_db()
    try:
        all_spools, _, settings = await _load_serialized_spools(conn)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        active_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
        if search.strip():
            q = f"%{search.strip().lower()}%"
            cur = await conn.execute(
                "SELECT * FROM model_library WHERE LOWER(title) LIKE ? OR LOWER(filename) LIKE ? OR LOWER(platform) LIKE ? ORDER BY id DESC LIMIT 150",
                (q, q, q),
            )
        else:
            cur = await conn.execute("SELECT * FROM model_library ORDER BY id DESC LIMIT 150")
        rows = [dict(r) for r in await cur.fetchall()]
    finally:
        await conn.close()
    return {"items": [_enrich_library_item(r, all_spools, settings, printer_spec=active_spec) for r in rows]}


@app.get("/api/library/{model_id}/mesh")
async def api_get_library_mesh_preview(model_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT file_path, title FROM model_library WHERE id = ?", (model_id,))
        row = await cur.fetchone()
    finally:
        await conn.close()
    if not row or not Path(row["file_path"]).is_file():
        raise HTTPException(status_code=404, detail="The model file no longer exists on disk")
    loop = asyncio.get_running_loop()
    data = await loop.run_in_executor(None, extract_preview_triangles_json, Path(row["file_path"]))
    return {**data, "title": row["title"]}


class OpenPlatePayload(BaseModel):
    model_ids: list[int] = []
    file_paths: list[str] = []
    inject_spools: bool = True
    plate_name: str = "SpoolPilot_Combined_Plate.3mf"


class PlateFillerPayload(BaseModel):
    model_ids: list[int] = []
    filament_type: str = ""
    max_grams: float = 15.0

    @field_validator("max_grams")
    @classmethod
    def _val_max_grams(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.1, 10000.0, "max_grams"))


@app.post("/api/library/plate-filler-suggestions")
async def api_library_plate_filler_suggestions(payload: PlateFillerPayload):
    """🧩 Build-Plate Corner Filler: suggests lightweight (<15g) models of the same filament for free plate space!"""
    conn = await get_db()
    try:
        all_spools, _, settings = await _load_serialized_spools(conn)
        ui_lang = settings.get("language") or "en"
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        active_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
        bx = float(active_spec.get("bed_x") or 180.0)
        by = float(active_spec.get("bed_y") or 180.0)
        bed_area = bx * by

        selected_rows: list[dict[str, Any]] = []
        if payload.model_ids:
            ph = ",".join("?" for _ in payload.model_ids)
            cur_sel = await conn.execute(f"SELECT * FROM model_library WHERE id IN ({ph})", payload.model_ids)
            selected_rows = [dict(r) for r in await cur_sel.fetchall()]

        used_area = sum(max(25.0, float(r.get("dim_x_mm") or 45.0)) * max(25.0, float(r.get("dim_y_mm") or 45.0)) * 1.15 for r in selected_rows)
        free_area_mm2 = round(max(0.0, bed_area - used_area), 0)
        free_pct = int(round((free_area_mm2 / max(1.0, bed_area)) * 100))

        target_mat = (payload.filament_type or "").strip().upper()
        if not target_mat and selected_rows:
            target_mat = str(selected_rows[0].get("filament_type") or "PLA").upper().strip().partition(" ")[0]
        if not target_mat:
            mounted = [s for s in all_spools if s.get("assigned_slots")]
            target_mat = str((mounted[0] if mounted else (all_spools[0] if all_spools else {"material": "PLA"}))["material"]).upper().strip().partition(" ")[0]

        max_g = max(2.0, float(payload.max_grams or 15.0))
        cur_cand = await conn.execute("SELECT * FROM model_library ORDER BY id DESC LIMIT 200")
        excl = set(payload.model_ids or [])
        local_fillers: list[dict[str, Any]] = []
        for r in await cur_cand.fetchall():
            rd = dict(r)
            if int(rd["id"]) in excl:
                continue
            eg = float(rd.get("estimated_grams") or 0.0)
            dx = float(rd.get("dim_x_mm") or 0.0)
            dy = float(rd.get("dim_y_mm") or 0.0)
            is_small = (0 < eg <= max_g) or (eg == 0 and 0 < dx <= 70 and 0 < dy <= 70)
            if not is_small:
                continue
            if free_area_mm2 > 0 and dx > 0 and dy > 0 and (dx * dy) > free_area_mm2:
                continue
            enriched = _enrich_library_item(rd, all_spools, settings, printer_spec=active_spec)
            rmat = str(rd.get("filament_type") or "PLA").upper().strip().partition(" ")[0]
            enriched["same_material"] = rmat == target_mat
            local_fillers.append(enriched)

        local_fillers.sort(key=lambda x: (1 if x["same_material"] else 0, -float(x.get("estimated_grams") or 5.0)), reverse=True)

        # Also provide curated <15g blueprint ideas of matching material when library has spare space
        bps = get_blueprints_localized(ui_lang)
        quick_bps = [
            bp for bp in bps
            if bp["grams"] <= max_g and bp["mat"].upper().strip().partition(" ")[0] == target_mat
        ][:8]
        if len(quick_bps) < 6:
            quick_bps.extend([bp for bp in bps if bp["grams"] <= max_g and bp not in quick_bps][: 8 - len(quick_bps)])
    finally:
        await conn.close()

    return {
        "ok": True,
        "filament_type": target_mat,
        "max_grams": max_g,
        "bed_dims_mm": [int(bx), int(by)],
        "free_area_pct": free_pct,
        "library_fillers": local_fillers[:12],
        "curated_quick_fillers": quick_bps[:8],
    }


@app.post("/api/library/open-plate")
async def api_open_multi_model_plate(payload: OpenPlatePayload):
    conn = await get_db()
    try:
        _, ams_spools, settings = await _load_serialized_spools(conn)
        pref_slicer = (settings.get("preferred_slicer") or "auto").strip().lower()
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        active_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
        paths: list[str] = list(payload.file_paths)
        if payload.model_ids:
            placeholders = ",".join("?" for _ in payload.model_ids)
            cur = await conn.execute(f"SELECT id, file_path FROM model_library WHERE id IN ({placeholders})", payload.model_ids)
            for r in await cur.fetchall():
                paths.append(r["file_path"])
            await conn.execute(
                f"UPDATE model_library SET opened_in_studio_count = opened_in_studio_count + 1 WHERE id IN ({placeholders})",
                payload.model_ids,
            )
            await conn.commit()
    finally:
        await conn.close()

    if pref_slicer in ("auto", "bambu", "bambu_studio"):
        res = launch_bambu_studio_smart_plate(
            paths,
            ams_spools,
            inject_spools=payload.inject_spools,
            plate_name=payload.plate_name,
            printer_spec=active_spec,
        )
    else:
        valid_paths = [p for p in paths if p]
        if not valid_paths:
            raise HTTPException(status_code=400, detail="No model files provided to open")
        res = open_in_slicer(
            valid_paths,
            slicer_id=pref_slicer,
            active_spools=ams_spools,
            inject_spools=payload.inject_spools,
            printer_spec=active_spec,
        )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Failed to open the plate in Bambu Studio")
    return res


@app.delete("/api/library/{model_id}")
async def api_delete_library_model(model_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT file_path FROM model_library WHERE id = ?", (model_id,))
        row = await cur.fetchone()
        if row and row["file_path"]:
            p = Path(row["file_path"])
            lib_root = (get_data_dir() / "library").resolve()
            if p.is_file() and lib_root in p.resolve().parents:
                p.unlink(missing_ok=True)
        await conn.execute("DELETE FROM model_library WHERE id = ?", (model_id,))
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True}


@app.post("/api/studio/export-spools")
async def api_export_spools_to_studio():
    return await _run_studio_filament_sync(force=True)


@app.post("/api/studio/import-calibrations")
async def api_import_bambu_studio_calibrations():
    conn = await get_db()
    try:
        all_spools, _, _ = await _load_serialized_spools(conn)
    finally:
        await conn.close()

    scan_res = await asyncio.get_running_loop().run_in_executor(
        None,
        lambda: match_bambu_studio_calibrations_to_spools(all_spools),
    )
    matched = scan_res.get("matched") or []
    updated_spools: list[dict[str, Any]] = []
    if matched:
        conn2 = await get_db()
        try:
            for item in matched:
                sid = int(item["spool_id"])
                sets: list[str] = []
                vals: list[Any] = []
                if "flow_ratio" in item and item["flow_ratio"] is not None:
                    sets.append("flow_ratio = ?")
                    vals.append(float(item["flow_ratio"]))
                if "pa_k" in item and item["pa_k"] is not None:
                    sets.append("pa_k = ?")
                    vals.append(float(item["pa_k"]))
                if sets:
                    sets.append("updated_at = datetime('now')")
                    vals.append(sid)
                    await conn2.execute(f"UPDATE spools SET {', '.join(sets)} WHERE id = ?", tuple(vals))
                    updated_spools.append(item)
            await conn2.commit()
        finally:
            await conn2.close()
        _trigger_studio_filament_autosync()
        await hub.broadcast("refresh")

    return {
        "ok": True,
        "total_calibrations_scanned": int(scan_res.get("total_calibrations_scanned") or 0),
        "updated_count": len(updated_spools),
        "updated_spools": updated_spools,
    }


@app.post("/api/studio/cleanup-duplicates")
async def api_cleanup_duplicate_slicer_presets():
    conn = await get_db()
    try:
        uid = (await get_setting(conn, "bambu_cloud_uid", "") or "").strip() or None
    finally:
        await conn.close()
    return await asyncio.get_running_loop().run_in_executor(
        None,
        lambda: cleanup_duplicate_slicer_presets(bambu_uid=uid),
    )


@app.post("/api/prints/{print_id}/reopen-studio")
async def api_reopen_historical_print_in_studio(print_id: int):
    conn = await get_db()
    try:
        all_spools, ams_spools, settings = await _load_serialized_spools(conn)
        token = settings.get("bambu_cloud_token")
        cur = await conn.execute("SELECT title, archive_3mf_path, makerworld_url FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
    finally:
        await conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Print not found")
    if row["archive_3mf_path"] and Path(row["archive_3mf_path"]).is_file():
        pref_slicer = (settings.get("preferred_slicer") or "auto").strip().lower()
        if pref_slicer in ("auto", "bambu", "bambu_studio"):
            res = launch_bambu_studio_smart_plate([row["archive_3mf_path"]], ams_spools, inject_spools=False)
        else:
            res = open_in_slicer(
                [row["archive_3mf_path"]],
                slicer_id=pref_slicer,
                active_spools=ams_spools,
                inject_spools=False,
            )
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Failed to open archived print in slicer.")
        return res
    if row["makerworld_url"]:
        res = await import_from_any_3d_url(row["makerworld_url"], token, all_spools, open_studio=True, inject_spools=False)
        if res.get("ok"):
            await _upsert_ingested_to_library(res.get("ingested_items") or [])
            return res
    raise HTTPException(status_code=400, detail="This historical print has no local .3mf archive and no MakerWorld link.")


@app.get("/api/bookmarklet/add", response_class=HTMLResponse)
async def api_browser_bookmarklet_catch(url: str = "", title: str = "Model z przeglądarki"):
    conn = await get_db()
    try:
        all_spools, _, settings = await _load_serialized_spools(conn)
        token = settings.get("bambu_cloud_token")
    finally:
        await conn.close()

    safe_title = (title or "").strip()[:120] or "Model 3D"
    msg = html.escape("Dodano link do Kolejki SpoolPilot!", quote=True)
    try:
        res = await import_from_any_3d_url(url, token, all_spools, open_studio=True, inject_spools=True)
        if res.get("ok"):
            await _upsert_ingested_to_library(res.get("ingested_items") or [])
            esc_fn = html.escape(str(res.get("filename") or safe_title), quote=True)
            msg = f"🚀 Pobrano „{esc_fn}” i otwarto w Bambu Studio!"
        else:
            raise ValueError(str(res.get("error") or "Import failed"))
    except Exception as exc:
        conn2 = await get_db()
        try:
            await conn2.execute(
                "INSERT INTO print_queue (title, platform, external_url, status) VALUES (?, 'web', ?, 'queued')",
                (safe_title, url),
            )
            await conn2.commit()
        finally:
            await conn2.close()
        esc_title = html.escape(safe_title, quote=True)
        esc_err = html.escape(str(exc), quote=True)
        msg = f"📋 Dodano „{esc_title}” do Kolejki SpoolPilot ({esc_err})"
    await hub.broadcast("refresh")
    return HTMLResponse(
        f"""<!DOCTYPE html><html lang="pl"><body style="background:#0a0e13;color:#eef2f7;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;text-align:center">
        <div><h2>🟢 SpoolPilot</h2><p>{msg}</p><script>setTimeout(()=>window.close(),1800);</script></div></body></html>"""
    )


class QueueAddPayload(BaseModel):
    title: str
    platform: str = "makerworld"
    external_url: str = ""
    file_path: str = ""
    thumbnail_url: str = ""
    estimated_grams: float = 0.0
    estimated_seconds: int = 0
    filament_type: str = "PLA"
    spool_id: int | None = None
    library_model_id: int | None = None
    client_name: str = ""
    quoted_price_pln: float = 0.0
    night_auto_off: bool = False
    notes: str = ""

    @field_validator("estimated_grams")
    @classmethod
    def _val_est_grams(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 100000.0, "estimated_grams"))

    @field_validator("quoted_price_pln")
    @classmethod
    def _val_quoted_price(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 1000000.0, "quoted_price_pln"))


@app.get("/api/queue")
async def get_print_queue():
    conn = await get_db()
    try:
        all_spools, _, _ = await _load_serialized_spools(conn)
        sp_map = {s["id"]: s for s in all_spools}
        cur = await conn.execute("SELECT * FROM print_queue ORDER BY status DESC, priority DESC, id DESC")
        items = []
        for r in await cur.fetchall():
            d = dict(r)
            sp = sp_map.get(d.get("spool_id")) if d.get("spool_id") else None
            d["spool_label"] = f"#{sp['id']} {sp['material']} {sp['color_name']} ({sp['remaining_g']:.0f}g)" if sp else ""
            dr = (sp.get("drying") or {}) if sp else {}
            d["spool_drying_due"] = bool(dr.get("needs_drying") or dr.get("is_due"))
            items.append(d)
        return {"items": items}
    finally:
        await conn.close()


@app.post("/api/queue")
async def add_to_print_queue(payload: QueueAddPayload):
    conn = await get_db()
    try:
        if not (payload.title or "").strip():
            raise HTTPException(status_code=422, detail="Queue item title must not be empty")
        spool_id = payload.spool_id
        if spool_id is not None:
            cur_chk = await conn.execute("SELECT id FROM spools WHERE id = ? AND archived = 0", (spool_id,))
            if not await cur_chk.fetchone():
                spool_id = None  # unknown / archived spool: fall back to auto-match instead of reserving grams on a ghost
        if spool_id is None:
            all_spools, _, _ = await _load_serialized_spools(conn)
            want = ((payload.filament_type or "PLA").upper().split() or ["PLA"])[0]
            match = next((s for s in all_spools if s["material"].upper() == want and s.get("assigned_slots")), None)
            if match:
                spool_id = match["id"]
        cur = await conn.execute(
            """
            INSERT INTO print_queue (
                title, platform, external_url, file_path, thumbnail_url,
                estimated_grams, estimated_seconds, filament_type,
                spool_id, library_model_id, client_name, quoted_price_pln, night_auto_off, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.title.strip(),
                payload.platform,
                payload.external_url,
                payload.file_path,
                payload.thumbnail_url,
                payload.estimated_grams,
                payload.estimated_seconds,
                payload.filament_type,
                spool_id,
                payload.library_model_id,
                payload.client_name.strip(),
                payload.quoted_price_pln,
                1 if payload.night_auto_off else 0,
                payload.notes,
            ),
        )
        new_id = int(cur.lastrowid)
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "id": new_id}


@app.post("/api/queue/{item_id}/launch")
async def launch_queue_item_ecosystem(item_id: int):
    """Launches a queued job into Slicer / Bambu Studio AND automatically arms Night Auto-Off + AI Guard if requested!"""
    conn = await get_db()
    try:
        all_spools, ams_spools, settings = await _load_serialized_spools(conn)
        token = settings.get("bambu_cloud_token")
        inj = _bool_set(settings, "studio_inject_ams_spools", True)
        pref_slicer = settings.get("preferred_slicer") or "auto"
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        p_ser = _serialize_printer_row(pr)
        active_spec = p_ser["spec"]
        cur = await conn.execute("SELECT * FROM print_queue WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Queue item not found")
        item = dict(row)
    finally:
        await conn.close()

    use_bambu_direct = (pref_slicer == "bambu_studio") or (pref_slicer == "auto" and p_ser["driver_type"] == "bambu")
    if item.get("file_path") and Path(item["file_path"]).is_file():
        if use_bambu_direct:
            res = launch_bambu_studio_smart_plate([item["file_path"]], ams_spools, inject_spools=inj, printer_spec=active_spec)
        else:
            res = open_in_slicer(
                [item["file_path"]],
                slicer_id=pref_slicer,
                active_driver_type=p_ser["driver_type"],
                active_spools=ams_spools,
                inject_spools=inj,
                printer_spec=active_spec,
            )
    elif item.get("external_url"):
        try:
            res = await import_from_any_3d_url(item["external_url"], token, all_spools, open_studio=True, inject_spools=inj)
        except (httpx.HTTPStatusError, httpx.HTTPError, ValueError) as exc:
            raise _map_upstream_model_error(exc, "Queue URL launch") from exc
        if res.get("ok"):
            await _upsert_ingested_to_library(res.get("ingested_items") or [])
    else:
        if use_bambu_direct:
            res = launch_bambu_studio(None)
        else:
            res = open_in_slicer(
                [],
                slicer_id=pref_slicer,
                active_driver_type=p_ser["driver_type"],
                active_spools=ams_spools,
                inject_spools=inj,
                printer_spec=active_spec,
            )

    if not res or not res.get("ok"):
        raise HTTPException(status_code=400, detail=(res or {}).get("error") or "Failed to launch item in slicer")

    if item.get("night_auto_off"):
        await smart_plug_manager.set_auto_off_armed(True)

    conn2 = await get_db()
    try:
        await conn2.execute("UPDATE print_queue SET status = 'launched' WHERE id = ?", (item_id,))
        await conn2.commit()
    finally:
        await conn2.close()
    await hub.broadcast("refresh")
    return {"ok": True, "night_auto_off_armed": bool(item.get("night_auto_off")), "studio": res}


class QueuePatchPayload(BaseModel):
    title: str | None = None
    estimated_grams: float | None = None
    estimated_seconds: int | None = None
    filament_type: str | None = None
    spool_id: int | None = None
    clear_spool: bool = False
    client_name: str | None = None
    quoted_price_pln: float | None = None
    night_auto_off: bool | None = None
    notes: str | None = None
    priority: int | None = None
    status: str | None = None

    @field_validator("estimated_grams")
    @classmethod
    def _val_qp_grams(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100000.0, "estimated_grams")

    @field_validator("quoted_price_pln")
    @classmethod
    def _val_qp_price(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 1000000.0, "quoted_price_pln")


class QueueMovePayload(BaseModel):
    direction: str = "up"  # "up" | "down"


class QueueCompletePayload(BaseModel):
    deduct_spool: bool = True
    delete_from_queue: bool = True
    actual_grams: float | None = None
    actual_minutes: float | None = None

    @field_validator("actual_grams")
    @classmethod
    def _val_qc_grams(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100000.0, "actual_grams")

    @field_validator("actual_minutes")
    @classmethod
    def _val_qc_mins(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 100000.0, "actual_minutes")


class QueueClearPayload(BaseModel):
    mode: str = "all"  # "all" | "done"


@app.patch("/api/queue/{item_id}")
async def patch_print_queue_item(item_id: int, payload: QueuePatchPayload):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM print_queue WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Queue item not found")
        new_title = payload.title.strip() if (payload.title and payload.title.strip()) else row["title"]
        new_grams = float(payload.estimated_grams) if payload.estimated_grams is not None else float(row["estimated_grams"] or 0.0)
        new_secs = max(0, int(payload.estimated_seconds)) if payload.estimated_seconds is not None else int(row["estimated_seconds"] or 0)
        new_ftype = payload.filament_type.strip() if (payload.filament_type and payload.filament_type.strip()) else row["filament_type"]
        if payload.clear_spool:
            new_spool = None
        elif payload.spool_id is not None:
            new_spool = int(payload.spool_id) if int(payload.spool_id) > 0 else None
        else:
            new_spool = row["spool_id"]
        new_client = payload.client_name.strip() if payload.client_name is not None else (row["client_name"] or "")
        new_price = float(payload.quoted_price_pln) if payload.quoted_price_pln is not None else float(row["quoted_price_pln"] or 0.0)
        new_night = (1 if payload.night_auto_off else 0) if payload.night_auto_off is not None else int(row["night_auto_off"] or 0)
        new_notes = payload.notes if payload.notes is not None else (row["notes"] or "")
        new_prio = int(payload.priority) if payload.priority is not None else int(row["priority"] or 0)
        new_stat = payload.status.strip() if (payload.status and payload.status.strip()) else row["status"]
        await conn.execute(
            """
            UPDATE print_queue
            SET title = ?, estimated_grams = ?, estimated_seconds = ?, filament_type = ?,
                spool_id = ?, client_name = ?, quoted_price_pln = ?, night_auto_off = ?,
                notes = ?, priority = ?, status = ?
            WHERE id = ?
            """,
            (new_title, new_grams, new_secs, new_ftype, new_spool, new_client, new_price, new_night, new_notes, new_prio, new_stat, item_id),
        )
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "id": item_id}


@app.post("/api/queue/{item_id}/move")
async def move_print_queue_item(item_id: int, payload: QueueMovePayload):
    direction = (payload.direction or "up").strip().lower()
    if direction not in ("up", "down"):
        raise HTTPException(status_code=422, detail="direction must be 'up' or 'down'")
    conn = await get_db()
    try:
        cur_t = await conn.execute("SELECT id, status FROM print_queue WHERE id = ?", (item_id,))
        target = await cur_t.fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Queue item not found")
        st = target["status"] or "queued"
        cur_all = await conn.execute(
            "SELECT id FROM print_queue WHERE status = ? ORDER BY priority DESC, id DESC",
            (st,),
        )
        ordered_ids = [int(r["id"]) for r in await cur_all.fetchall()]
        if item_id in ordered_ids and len(ordered_ids) >= 2:
            idx = ordered_ids.index(item_id)
            swap_idx = idx - 1 if direction == "up" else idx + 1
            if 0 <= swap_idx < len(ordered_ids):
                ordered_ids[idx], ordered_ids[swap_idx] = ordered_ids[swap_idx], ordered_ids[idx]
                total_n = len(ordered_ids)
                for pos, qid in enumerate(ordered_ids):
                    await conn.execute("UPDATE print_queue SET priority = ? WHERE id = ?", ((total_n - pos) * 10, qid))
                await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "id": item_id, "direction": direction}


@app.post("/api/queue/{item_id}/complete")
async def complete_print_queue_item(item_id: int, payload: QueueCompletePayload | None = None):
    eff = payload or QueueCompletePayload()
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur = await conn.execute("SELECT * FROM print_queue WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Queue item not found")
        if str(row["status"] or "").lower() == "done":
            await conn.rollback()
            raise HTTPException(status_code=409, detail="Queue item already completed")
        item = dict(row)
        if eff.delete_from_queue:
            cur_claim = await conn.execute("DELETE FROM print_queue WHERE id = ? AND COALESCE(status, '') != 'done'", (item_id,))
        else:
            cur_claim = await conn.execute("UPDATE print_queue SET status = 'done' WHERE id = ? AND COALESCE(status, '') != 'done'", (item_id,))
        if (cur_claim.rowcount or 0) != 1:
            await conn.rollback()
            raise HTTPException(status_code=409, detail="Queue item already completed")
        grams = float(eff.actual_grams) if eff.actual_grams is not None else float(item.get("estimated_grams") or 0.0)
        mins = (
            float(eff.actual_minutes)
            if eff.actual_minutes is not None
            else round(float(item.get("estimated_seconds") or 0) / 60.0, 1)
        )
        created_print = await _insert_manual_print_record(
            conn,
            ManualPrintCreateRequest(
                title=str(item.get("title") or "Queued Print"),
                spool_id=int(item["spool_id"]) if item.get("spool_id") else None,
                filament_grams=grams,
                duration_minutes=mins,
                status="completed",
                filament_type=str(item.get("filament_type") or "PLA"),
                notes=str(item.get("notes") or ""),
                deduct_spool=bool(eff.deduct_spool),
            ),
            commit=False,
        )
        await conn.commit()
    except Exception:
        try:
            await conn.rollback()
        except Exception:
            pass
        raise
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    if eff.deduct_spool and item.get("spool_id") and grams > 0:
        _trigger_studio_filament_autosync()
    return {"ok": True, "print_id": created_print["id"], "print": created_print}


@app.post("/api/queue/clear")
async def clear_print_queue(payload: QueueClearPayload | None = None):
    mode = ((payload.mode if payload else "all") or "all").strip().lower()
    conn = await get_db()
    try:
        if mode == "done":
            cur = await conn.execute("DELETE FROM print_queue WHERE status IN ('done', 'launched')")
        else:
            cur = await conn.execute("DELETE FROM print_queue")
        deleted = int(cur.rowcount or 0)
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "deleted": deleted}


@app.delete("/api/queue/{item_id}")
async def delete_from_print_queue(item_id: int):
    conn = await get_db()
    try:
        await conn.execute("DELETE FROM print_queue WHERE id = ?", (item_id,))
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True}





# --- v5.0 Ultimate: Always-on-Top Mini-HUD, Workshop Presets, Client Orders & Printer ROI, PDF Quote Sheet ---


@app.get("/mini-hud", response_class=HTMLResponse)
async def desktop_mini_hud_page():
    return HTMLResponse(
        """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>SpoolPilot Mini-HUD</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; }
  body { background: #0b1017; color: #eef2f7; font-family: Segoe UI, sans-serif; padding: 11px 13px; font-variant-numeric: tabular-nums; overflow: hidden; }
  .top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .badge { font-size: 0.68rem; padding: 2px 8px; border-radius: 99px; font-weight: 700; background: rgba(0,174,66,0.2); color: #4ade80; border: 1px solid rgba(0,174,66,0.35); }
  .badge.warn { background: rgba(245,158,11,0.2); color: #fcd34d; border-color: rgba(245,158,11,0.4); }
  .badge.err { background: rgba(239,68,68,0.22); color: #fca5a5; border-color: rgba(239,68,68,0.5); }
  .job { font-size: 0.83rem; font-weight: 700; color: #e2e8f0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 6px; }
  .bar { height: 8px; background: #1a2433; border-radius: 99px; overflow: hidden; margin: 7px 0; }
  .bar > div { height: 100%; background: linear-gradient(90deg, #00ae42, #4ade80); transition: width .3s; }
  .row { display: flex; justify-content: space-between; align-items: center; font-size: 0.76rem; color: #cbd5e1; gap: 6px; }
  .spool-strip { margin-top: 7px; padding: 5px 8px; border-radius: 8px; background: #131b26; border: 1px solid #233043; font-size: 0.73rem; color: #cbd5e1; display: flex; align-items: center; gap: 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .dot { width: 9px; height: 9px; border-radius: 50%; border: 1.5px solid rgba(255,255,255,0.55); flex-shrink: 0; }
  .ai-row { margin-top: 6px; display: flex; justify-content: space-between; align-items: center; font-size: 0.72rem; color: #94a3b8; }
</style>
</head>
<body>
  <div class="top">
    <strong style="font-size:0.88rem" id="pname">🟢 SpoolPilot HUD</strong>
    <span class="badge" id="st">Connecting…</span>
  </div>
  <div class="job" id="job">Waiting for print job</div>
  <div class="bar"><div id="fill" style="width:0%"></div></div>
  <div class="row">
    <span><strong id="pct" style="color:#4ade80;font-size:0.98rem">0%</strong> • <span id="laylbl">Layer</span> <span id="lay">0/0</span></span>
    <span id="eta">ETA —</span>
  </div>
  <div class="spool-strip">
    <span class="dot" id="spdot" style="background:#00ae42"></span>
    <span id="sptxt" style="overflow:hidden;text-overflow:ellipsis">🧵 SpoolPilot Ready</span>
  </div>
  <div class="row" style="margin-top:6px">
    <span>🔥 <strong id="noz">0.0</strong>°C &nbsp;•&nbsp; 🛏️ <strong id="bed">0.0</strong>°C</span>
    <span id="ai" class="badge">🤖 AI Guard: OK</span>
  </div>
<script>
  let curLang = "en";
  const STAGE_EN_MAP = {
    "-1": "Idle", "0": "Printing", "1": "Auto bed leveling", "2": "Heating build plate",
    "3": "Vibration resonance check", "4": "Changing filament", "5": "Cleaning nozzle",
    "6": "Filament sensor alert", "7": "Heating nozzle", "8": "Flow calibration",
    "13": "Homing toolhead", "14": "Wiping nozzle tip", "17": "Paused",
    "22": "Unloading filament", "24": "Loading filament", "255": "Ready"
  };
  function apply(p, ai, fil, lang) {
    if (lang) curLang = String(lang);
    if (ai) {
      const aiEl = document.getElementById("ai");
      const stAi = String(ai.status || "").toLowerCase();
      if (ai.enabled === false || stAi === "disabled") {
        aiEl.textContent = "🤖 AI Guard: OFF";
        aiEl.className = "badge";
      } else {
        aiEl.textContent = stAi === "alert" ? "🚨 AI ALERT!" : (stAi === "warning" ? "⚠️ AI Watch" : "🤖 AI Guard: OK");
        aiEl.className = "badge" + (stAi === "alert" ? " err" : (stAi === "warning" ? " warn" : ""));
      }
    }
    if (!p) return;
    const isPl = String(curLang || "en").toLowerCase().startsWith("pl");
    document.getElementById("laylbl").textContent = isPl ? "Warstwa" : "Layer";
    const isOnline = Boolean(
      p.printer_online !== undefined ? p.printer_online : (p.connected || p.lan_connected || p.cloud_mqtt_connected)
    );
    const curState = isOnline ? (p.gcode_state || "IDLE").toUpperCase() : "OFFLINE";
    document.getElementById("pname").textContent = (isOnline ? "🟢 " : "🔴 ") + (p.model || "Printer") + (isOnline ? " Online" : " Offline");
    const stEl = document.getElementById("st");
    stEl.textContent = !isOnline ? (isPl ? "Offline" : "Offline") : (isPl ? (p.state_pl || curState) : curState);
    stEl.className = "badge" + (curState === "FAILED" || curState === "OFFLINE" ? " err" : (curState === "PAUSE" ? " warn" : ""));
    const lastSeenRaw = p.last_seen || p.last_message_at || "";
    const lastSeenHHMM = lastSeenRaw ? (() => {
      const d = new Date(String(lastSeenRaw).includes("T") ? lastSeenRaw : String(lastSeenRaw).replace(" ", "T") + "Z");
      return isNaN(d.getTime()) ? "" : d.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
    })() : "";
    const enStage = !isOnline
      ? (lastSeenHHMM ? ("Printer offline • last seen " + lastSeenHHMM) : "Printer offline (powered off or unreachable)")
      : ((p.stage_code !== undefined && p.stage_code !== null && STAGE_EN_MAP[String(p.stage_code)])
          ? STAGE_EN_MAP[String(p.stage_code)]
          : "Ready for next print");
    const plStage = !isOnline
      ? (lastSeenHHMM ? ("Drukarka offline • ostatnio " + lastSeenHHMM) : "Drukarka offline (wyłączona lub brak sieci)")
      : (p.stage_pl || "Gotowa na wydruk");
    document.getElementById("job").textContent = !isOnline ? (isPl ? plStage : enStage) : (p.subtask_name || (isPl ? plStage : enStage));
    document.getElementById("pct").textContent = isOnline ? ((p.progress_pct || 0) + "%") : "OFF";
    document.getElementById("fill").style.width = (isOnline ? (p.progress_pct || 0) : 0) + "%";
    document.getElementById("lay").textContent = isOnline ? ((p.current_layer || 0) + "/" + (p.total_layers || 0)) : "—";
    const fin0 = fil || p.active_print_filament || {};
    const finMs = isOnline ? (fin0.finish_epoch ? fin0.finish_epoch * 1000 : (p.remaining_minutes > 0 ? Date.now() + p.remaining_minutes * 60000 : 0)) : 0;
    const finTxt = finMs ? new Date(finMs).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}) : "";
    const bedCoolThr = Number((window.__spHudBedCoolThr || 35));
    document.getElementById("eta").textContent = !isOnline
      ? (isPl ? "🔴 Offline" : "🔴 Offline")
      : (p.remaining_minutes > 0 ? ("ETA ~" + p.remaining_minutes + " min" + (finTxt ? " → " + finTxt : "")) : (curState === "FINISH" && p.bed_temp > bedCoolThr ? (isPl ? "❄️ Studzenie stołu" : "❄️ Cooling Bed") : "ETA —"));
    document.getElementById("noz").textContent = isOnline ? Number(p.nozzle_temp || 0).toFixed(1) : "—";
    document.getElementById("bed").textContent = isOnline ? Number(p.bed_temp || 0).toFixed(1) : "—";
    const f = fil || p.active_print_filament;
    if (f) {
      document.getElementById("spdot").style.background = f.hex || "#00ae42";
      document.getElementById("sptxt").textContent = f.estimated_total_g > 0
        ? (f.slot_label + " • " + f.spool_label + " (" + Math.round(f.spool_before_g) + "g → now ~" + Math.round(f.spool_live_g) + "g → after " + Math.round(f.spool_after_g) + "g; " + Math.round(f.to_use_g) + "g to go)")
        : (f.slot_label + " • " + f.spool_label + " (" + f.remaining_now_g + "g)");
    }
  }
  function refreshHud() {
    fetch("/api/dashboard").then(r => r.json()).then(d => {
      if (d.settings && d.settings.language) curLang = d.settings.language;
      if (d.settings && d.settings.bed_cooled_temp_c != null) window.__spHudBedCoolThr = Number(d.settings.bed_cooled_temp_c) || 35;
      apply(d.printer, d.ai_guard, d.active_print_filament, curLang);
    }).catch(()=>{});
  }
  function connect() {
    refreshHud();
    const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
    ws.onmessage = e => {
      try {
        const m = JSON.parse(e.data);
        if (m.type === "refresh" || m.type === "slots_updated") {
          refreshHud();
        } else if (m.type === "ai_guard_update" || m.type === "ai_guard_alert") {
          apply(m.printer || null, m.ai_guard || m.alert || null, null, curLang);
        } else if (m.printer) {
          apply(m.printer, m.ai_guard || null, m.printer.active_print_filament, curLang);
        } else {
          refreshHud();
        }
      } catch(_){}
    };
    ws.onclose = () => setTimeout(connect, 3500);
  }
  connect();
  setInterval(refreshHud, 15000);
</script>
</body>
</html>"""
    )


class WorkshopPresetPayload(BaseModel):
    preset: str


@app.post("/api/printer/workshop")
async def run_workshop_preset(payload: WorkshopPresetPayload):
    res = await hub.send_workshop_preset(payload.preset)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Workshop command failed")
    return res


class ClientOrderCreatePayload(BaseModel):
    client_name: str = "Client"
    title: str
    quantity: int = 1
    grams_total: float = 0.0
    print_seconds: int = 0
    cost_self_pln: float = 0.0
    price_charged_pln: float
    spool_id: int | None = None
    status: str | None = None
    notes: str = ""
    op_id: str | None = None

    @field_validator("grams_total")
    @classmethod
    def _val_ord_grams(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 500000.0, "grams_total"))

    @field_validator("cost_self_pln", "price_charged_pln")
    @classmethod
    def _val_ord_money(cls, v: float) -> float:
        return float(_check_finite_float(v, 0.0, 10000000.0, "price"))


class ClientOrderPatchPayload(BaseModel):
    status: str


@app.get("/api/orders")
async def list_client_orders():
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        printer_cost = _float_set(settings, "printer_purchase_price_pln", 899.0)
        cur = await conn.execute("SELECT * FROM client_orders ORDER BY id DESC LIMIT 120")
        items = [dict(r) for r in await cur.fetchall()]

        cur_sum = await conn.execute(
            """
            SELECT
                COALESCE(SUM(price_charged_pln), 0) AS rev,
                COALESCE(SUM(profit_pln), 0) AS prof,
                COALESCE(SUM(CASE WHEN status IN ('rozliczone', 'oplacone') THEN profit_pln ELSE 0 END), 0) AS paid_prof
            FROM client_orders
            """
        )
        st = await cur_sum.fetchone()
        tot_prof = round(float(st["prof"] or 0.0), 2)
        paid_prof = round(float(st["paid_prof"] or 0.0), 2)
        roi_pct = round((paid_prof / printer_cost) * 100.0, 1) if printer_cost > 0.0 else 0.0
        return {
            "items": items,
            "roi": {
                "printer_price_pln": printer_cost,
                "total_revenue_pln": round(float(st["rev"] or 0.0), 2),
                "total_profit_pln": tot_prof,
                "paid_profit_pln": paid_prof,
                "roi_pct": roi_pct,
                "remaining_to_payoff_pln": round(max(0.0, printer_cost - paid_prof), 2),
            },
        }
    finally:
        await conn.close()


@app.post("/api/orders")
async def create_client_order(payload: ClientOrderCreatePayload, request: Request):
    profit = round(float(payload.price_charged_pln) - float(payload.cost_self_pln), 2)
    status_aliases = {
        "quoted": "wycenione",
        "printing": "w_druku",
        "ready": "gotowe",
        "paid": "rozliczone",
        "wycenione": "wycenione",
        "w_druku": "w_druku",
        "gotowe": "gotowe",
        "oplacone": "rozliczone",
        "rozliczone": "rozliczone",
    }
    norm_status = status_aliases.get(str(payload.status or "").strip().lower(), "wycenione")
    eff_op_id = (payload.op_id or request.headers.get("x-sync-op-id") or "").strip()
    conn = await get_db()
    try:
        if eff_op_id:
            await conn.execute("BEGIN IMMEDIATE")
            cur_op = await conn.execute("SELECT op_id FROM processed_sync_ops WHERE op_id = ? LIMIT 1", (eff_op_id,))
            if await cur_op.fetchone():
                await conn.rollback()
                return {"ok": True, "deduplicated": True, "op_id": eff_op_id, "status": norm_status, "profit_pln": profit}
        cur = await conn.execute(
            """
            INSERT INTO client_orders (
                client_name, title, quantity, grams_total, print_seconds,
                cost_self_pln, price_charged_pln, profit_pln, spool_id, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.client_name.strip() or "Client",
                payload.title.strip(),
                max(1, payload.quantity),
                payload.grams_total,
                payload.print_seconds,
                round(payload.cost_self_pln, 2),
                round(payload.price_charged_pln, 2),
                profit,
                payload.spool_id,
                norm_status,
                payload.notes,
            ),
        )
        new_id = int(cur.lastrowid)
        if eff_op_id:
            await conn.execute("INSERT OR IGNORE INTO processed_sync_ops (op_id) VALUES (?)", (eff_op_id,))
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "id": new_id, "status": norm_status, "profit_pln": profit}


@app.patch("/api/orders/{order_id}")
async def update_client_order_status(order_id: int, payload: ClientOrderPatchPayload):
    status_aliases = {
        "quoted": "wycenione",
        "printing": "w_druku",
        "ready": "gotowe",
        "paid": "rozliczone",
        "oplacone": "rozliczone",
    }
    norm_status = status_aliases.get((payload.status or "").strip().lower(), payload.status)
    if norm_status not in ("wycenione", "w_druku", "gotowe", "rozliczone"):
        raise HTTPException(status_code=400, detail="Invalid order status")
    conn = await get_db()
    try:
        cur = await conn.execute("UPDATE client_orders SET status = ? WHERE id = ?", (norm_status, order_id))
        if (cur.rowcount or 0) == 0:
            raise HTTPException(status_code=404, detail="Order not found")
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True}


@app.delete("/api/orders/{order_id}")
async def delete_client_order(order_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute("DELETE FROM client_orders WHERE id = ?", (order_id,))
        if (cur.rowcount or 0) == 0:
            raise HTTPException(status_code=404, detail="Order not found")
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True}


@app.get("/quote/sheet", response_class=HTMLResponse)
async def printable_quote_pdf_sheet(
    title: str = "",
    client: str = "",
    grams: float = 50.0,
    minutes: float = 90.0,
    qty: int = 1,
    mode: str = "client",
    margin: float = 120.0,
    vat: float = 0.0,
    fil_rate: float | None = None,
    waste: float | None = None,
    prep: float | None = None,
    risk: float | None = None,
    currency: str = "",
    lang: str = "",
):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
    finally:
        await conn.close()
    eff_lang = (lang or settings.get("language") or "en").strip()
    eff_cur = (currency or settings.get("currency") or "PLN").strip().upper() or "PLN"
    is_pl = eff_lang.lower().startswith("pl")
    eff_title = title.strip() or ("Wydruk 3D" if is_pl else "3D Print")
    eff_client = client.strip() or ("Klient" if is_pl else "Client")
    active_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
    printer_full_name = (pr["name"] if (pr and pr["name"]) else active_spec.get("full_name")) or "3D Printer"
    pr_watts = float(pr["avg_watts"]) if (pr and "avg_watts" in pr.keys() and pr["avg_watts"] and float(pr["avg_watts"]) > 0) else 0.0
    eff_watts = pr_watts or _float_set(settings, "printer_avg_watts", float(active_spec.get("avg_watts") or 95.0))
    is_friend_mode = str(mode or "client").strip().lower() == "friend"
    eff_minutes = float(minutes) if math.isfinite(float(minutes)) else 90.0
    eff_minutes = min(525_600.0, max(0.0, eff_minutes))
    eff_grams = float(grams) if math.isfinite(float(grams)) else 50.0
    eff_grams = min(1_000_000.0, max(0.0, eff_grams))
    q_secs = int(round(eff_minutes * 60.0))
    eff_en_rate = get_average_energy_rate(settings, q_secs) if q_secs > 0 else get_effective_energy_rate(settings)
    q = calculate_print_quote(
        title=eff_title,
        grams=eff_grams,
        print_seconds=q_secs,
        filament_cost_per_kg=float(fil_rate) if (fil_rate is not None and math.isfinite(float(fil_rate))) else _float_set(settings, "default_cost_per_kg", 60.0),
        waste_pct=float(waste) if (waste is not None and math.isfinite(float(waste))) else 8.0,
        energy_rate_kwh=eff_en_rate,
        avg_watts=eff_watts,
        depreciation_pln_h=_float_set(settings, "machine_depreciation_pln_h", 1.50),
        prep_minutes=float(prep) if prep is not None else 10.0,
        labor_rate_pln_h=_float_set(settings, "labor_rate_pln_h", 40.0),
        failure_risk_pct=float(risk) if risk is not None else 10.0,
        friend_markup_pct=margin if is_friend_mode else 15.0,
        client_markup_pct=margin,
        quantity=qty,
        vat_pct=vat,
        lang=eff_lang,
        currency=eff_cur,
    )
    return HTMLResponse(
        render_printable_quote_sheet_html(
            q,
            client_name=eff_client,
            mode=mode,
            printer_name=printer_full_name,
            lang=eff_lang,
            currency=eff_cur,
        )
    )



@app.get("/api/catalogs/categories")
async def api_get_categories_catalog(lang: str = ""):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        eff_lang = (lang or settings.get("language") or "en").strip()
    finally:
        await conn.close()
    return {
        "departments": get_departments_localized(eff_lang),
        "categories": get_categories_48_localized(eff_lang, include_hot=True),
        "categories_48": get_categories_48_localized(eff_lang, include_hot=False),
        "sort_modes_28": list(SORT_MODES_28),
    }


@app.get("/api/discover")
async def api_discover_trending_and_challenges(category: str = "hot", lang: str = ""):
    """Live Trending 3D Radar (48 Categories in 8 Departments + 264 Blueprints + RPG MAX)!"""
    conn = await get_db()
    try:
        all_spools, _, settings = await _load_serialized_spools(conn)
        token = settings.get("bambu_cloud_token")
        gamif_on = _bool_set(settings, "gamification_enabled", True)
        eff_lang = (lang or settings.get("language") or "en").strip()
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        motogodziny = _compute_printer_total_hours(pr)
        cur_prints = await conn.execute("SELECT * FROM prints ORDER BY id DESC LIMIT 400")
        prints = [_serialize_print(r) for r in await cur_prints.fetchall()]
        cur_ord = await conn.execute("SELECT * FROM client_orders ORDER BY id DESC LIMIT 120")
        orders = [dict(r) for r in await cur_ord.fetchall()]
    finally:
        await conn.close()
    return await get_trending_and_curated_feed(
        category_id=category,
        bambu_token=token,
        spools=all_spools,
        prints=prints,
        orders=orders,
        motogodziny=motogodziny,
        gamification_enabled=gamif_on,
        lang=eff_lang,
    )


class RecommendationDismissPayload(BaseModel):
    model_key: str = ""
    platform: str = ""
    external_id: str = ""
    title: str = ""
    reason: str = "dismissed"


class RecommendationPrefsPayload(BaseModel):
    preferred_themes: list[str] = []


@app.get("/api/recommendations/similar")
async def api_get_similar_recommendations(
    title: str = "",
    author: str = "",
    platform: str = "",
    exclude_id: str = "",
):
    """🔥 'More Like This / More From This Author' across 6 3D platforms!"""
    if not (title or "").strip() and not (author or "").strip():
        return {"ok": True, "items": [], "total": 0}
    conn = await get_db()
    try:
        all_spools, _, settings = await _load_serialized_spools(conn)
        token = settings.get("bambu_cloud_token")
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        energy_rate = _float_set(settings, "energy_cost_per_kwh", 1.15)
        avg_watts = _float_set(settings, "printer_avg_watts", 95.0)
        gamif_on = _bool_set(settings, "gamification_enabled", True)
        cur_bm = await conn.execute("SELECT platform, external_id FROM saved_models")
        bm_keys = {(str(r["platform"]), str(r["external_id"])) for r in await cur_bm.fetchall()}
    finally:
        await conn.close()
    return await search_similar_models(
        title=title,
        author=author,
        platform=platform,
        exclude_id=exclude_id,
        bambu_token=token,
        spools=all_spools,
        bookmarked_keys=bm_keys,
        default_cost_kg=default_cost_kg,
        energy_rate_kwh=energy_rate,
        avg_watts=avg_watts,
        gamification_enabled=gamif_on,
    )


@app.get("/api/recommendations")
async def api_get_personalized_recommendations(
    purpose: str = "all",
    time_mode: str = "auto",
    spool_id: int = 0,
    only_3mf: bool = False,
    sort: str = "smart",
    only_my_spools: bool = False,
    match_ams_palette: bool = False,
    spool_killer_mode: bool = False,
    material: str = "",
    min_grams: float = 0.0,
    max_grams: float = 0.0,
    min_minutes: int = 0,
    max_minutes: int = 0,
    finish_by_hhmm: str = "",
    max_cost_pln: float = 0.0,
    no_supports: bool = False,
    no_hardware: bool = False,
    multicolor_only: bool = False,
    single_color_only: bool = False,
    vase_mode_only: bool = False,
    fits_active_bed: bool = False,
    only_bookmarked: bool = False,
    can_inspect_only: bool = False,
    min_rating: float = 0.0,
    min_downloads: int = 0,
    min_likes: int = 0,
    open_license_only: bool = False,
    lang: str = "",
    page: int = Query(1, ge=1),
    seed: int = 0,
    prefetch: bool = False,
):
    """Mega-Scale Personalized Next-Print Recommendation Engine (200+ live models + 264 Blueprints + RPG MAX)."""
    conn = await get_db()
    try:
        all_spools, _, settings = await _load_serialized_spools(conn)
        token = settings.get("bambu_cloud_token")
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        energy_rate = _float_set(settings, "energy_cost_per_kwh", 1.15)
        avg_watts = _float_set(settings, "printer_avg_watts", 95.0)
        pref_themes = settings.get("rec_preferred_themes") or ""
        gamif_on = _bool_set(settings, "gamification_enabled", True)
        eff_lang = (lang or settings.get("language") or "en").strip()
        exp_mode = str(settings.get("ui_experience_mode") or "clean").strip().lower()

        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        motogodziny = _compute_printer_total_hours(pr)
        printer_model = str(pr["model"] if pr else "A1 Mini")
        active_spec = _serialize_printer_row(pr)["spec"] if pr else get_printer_spec("A1 Mini")
        bed_mm = (
            int(active_spec.get("bed_x") or 180),
            int(active_spec.get("bed_y") or 180),
            int(active_spec.get("bed_z") or 180),
        )

        cur_prints = await conn.execute("SELECT * FROM prints ORDER BY id DESC LIMIT 400")
        prints = [_serialize_print(r) for r in await cur_prints.fetchall()]
        cur_ord = await conn.execute("SELECT * FROM client_orders ORDER BY id DESC LIMIT 120")
        orders = [dict(r) for r in await cur_ord.fetchall()]
        cur_bm = await conn.execute("SELECT * FROM saved_models ORDER BY id DESC LIMIT 200")
        bookmarks = [_serialize_saved_bookmark(r) for r in await cur_bm.fetchall()]
        cur_lib = await conn.execute("SELECT id, title, platform, file_ext FROM model_library ORDER BY id DESC LIMIT 150")
        lib_items = [dict(r) for r in await cur_lib.fetchall()]
        cur_dis = await conn.execute("SELECT model_key FROM dismissed_recommendations")
        dismissed_keys = {str(r["model_key"]) for r in await cur_dis.fetchall()}
    finally:
        await conn.close()

    if prefetch and exp_mode == "clean":
        off = build_offline_curated_recommendations(
            spools=all_spools,
            prints=prints,
            orders=orders,
            motogodziny=motogodziny,
            preferred_themes_csv=pref_themes,
            dismissed_keys=dismissed_keys,
            default_cost_kg=default_cost_kg,
            gamification_enabled=gamif_on,
            lang=eff_lang,
            bookmarks_count=len(bookmarks),
            library_count=len(lib_items),
        )
        return {**off, "prefetch_skipped_clean_mode": True}

    return await get_personalized_recommendations(
        bambu_token=token,
        spools=all_spools,
        prints=prints,
        orders=orders,
        motogodziny=motogodziny,
        bookmarks=bookmarks,
        library_items=lib_items,
        dismissed_keys=dismissed_keys,
        preferred_themes_csv=pref_themes,
        purpose=purpose,
        time_mode=time_mode,
        spool_id=spool_id,
        only_3mf=only_3mf,
        sort=(sort or "smart").strip().lower(),
        only_my_spools=only_my_spools,
        match_ams_palette=match_ams_palette,
        spool_killer_mode=spool_killer_mode,
        material=(material or "").strip(),
        min_grams=max(0.0, float(min_grams or 0.0)),
        max_grams=max(0.0, float(max_grams or 0.0)),
        min_minutes=max(0, int(min_minutes or 0)),
        max_minutes=max(0, int(max_minutes or 0)),
        finish_by_hhmm=(finish_by_hhmm or "").strip(),
        max_cost_pln=max(0.0, float(max_cost_pln or 0.0)),
        no_supports=no_supports,
        no_hardware=no_hardware,
        multicolor_only=multicolor_only,
        single_color_only=single_color_only,
        vase_mode_only=vase_mode_only,
        fits_active_bed=fits_active_bed,
        only_bookmarked=only_bookmarked,
        can_inspect_only=can_inspect_only,
        min_rating=max(0.0, float(min_rating or 0.0)),
        min_downloads=max(0, int(min_downloads or 0)),
        min_likes=max(0, int(min_likes or 0)),
        open_license_only=open_license_only,
        gamification_enabled=gamif_on,
        lang=eff_lang,
        page=page,
        seed=seed,
        default_cost_kg=default_cost_kg,
        energy_rate_kwh=energy_rate,
        avg_watts=avg_watts,
        printer_model=printer_model,
        printer_bed_mm=bed_mm,
    )


@app.post("/api/recommendations/dismiss")
async def api_dismiss_recommendation(payload: RecommendationDismissPayload):
    plat = (payload.platform or "").strip().lower()
    eid = (payload.external_id or "").strip()
    mkey = (payload.model_key or (f"{plat}:{eid}" if (plat and eid) else "")).strip()
    if not mkey:
        raise HTTPException(status_code=400, detail="Missing model key to hide.")
    conn = await get_db()
    try:
        await conn.execute(
            """
            INSERT OR REPLACE INTO dismissed_recommendations (model_key, platform, external_id, title, reason, created_at)
            VALUES (?, ?, ?, ?, ?, datetime('now'))
            """,
            (mkey, plat, eid, (payload.title or "")[:180], (payload.reason or "dismissed")[:40]),
        )
        await conn.commit()
        cur = await conn.execute("SELECT COUNT(*) AS cnt FROM dismissed_recommendations")
        cnt = int((await cur.fetchone())["cnt"] or 0)
    finally:
        await conn.close()
    return {"ok": True, "model_key": mkey, "dismissed_count": cnt}


@app.delete("/api/recommendations/dismiss")
async def api_clear_dismissed_recommendations(model_key: str = ""):
    conn = await get_db()
    try:
        if model_key.strip():
            await conn.execute("DELETE FROM dismissed_recommendations WHERE model_key = ?", (model_key.strip(),))
        else:
            await conn.execute("DELETE FROM dismissed_recommendations")
        await conn.commit()
        cur = await conn.execute("SELECT COUNT(*) AS cnt FROM dismissed_recommendations")
        cnt = int((await cur.fetchone())["cnt"] or 0)
    finally:
        await conn.close()
    return {"ok": True, "dismissed_count": cnt}


@app.post("/api/recommendations/preferences")
async def api_save_recommendation_preferences(payload: RecommendationPrefsPayload):
    valid_ids = {t["id"] for t in TASTE_THEMES}
    chosen = [t.strip() for t in payload.preferred_themes if t.strip() in valid_ids]
    csv_val = ",".join(dict.fromkeys(chosen))
    conn = await get_db()
    try:
        await set_setting(conn, "rec_preferred_themes", csv_val)
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "rec_preferred_themes": csv_val, "pinned_themes": chosen}


# --- v8.2.0 Built-in 1-Click GitHub Auto-Updater Routes ---


class UpdaterInstallRequest(BaseModel):
    download_url: str | None = None
    dry_run: bool = False
    channel: str | None = None


@app.get("/api/updater/check")
async def api_updater_check(force: bool = False, channel: str | None = None):
    conn = await get_db()
    try:
        auto_chk = (await get_setting(conn, "auto_check_updates", "true") or "true").lower() == "true"
        db_channel = await get_setting(conn, "update_channel", "stable")
    finally:
        await conn.close()
    active_channel = normalize_channel(channel if channel is not None else db_channel)
    build_info = get_installed_build_info(app.version)
    if not force and not auto_chk:
        return {
            "ok": True,
            "current_version": app.version,
            "latest_version": app.version,
            "update_available": False,
            "update_channel": active_channel,
            "is_prerelease": False,
            "build_sha": "",
            "installed_sha": build_info["commit_sha"],
            "installed_channel": build_info["channel"],
            "switch_to_stable_available": False,
            "auto_check_updates": False,
            "skipped": True,
        }
    res = await check_for_updates(
        current_version=app.version,
        force=force,
        channel=active_channel,
        installed_sha=build_info["commit_sha"],
        installed_built_at=build_info["built_at"],
        installed_channel=build_info["channel"],
    )
    res["auto_check_updates"] = auto_chk
    return res


@app.get("/api/updater/status")
async def api_updater_status():
    conn = await get_db()
    try:
        db_channel = await get_setting(conn, "update_channel", "stable")
    finally:
        await conn.close()
    build_info = get_installed_build_info(app.version)
    data_dir_hash = hashlib.sha256(os.path.normcase(str(get_data_dir().resolve())).encode("utf-8")).hexdigest()[:16]
    return {
        "ok": True,
        "current_version": app.version,
        "update_channel": normalize_channel(db_channel),
        "installed_channel": build_info["channel"],
        "installed_sha": build_info["commit_sha"],
        "data_dir_hash": data_dir_hash,
        "build_info": build_info,
        **get_updater_status(),
    }


@app.post("/api/updater/install-windows")
async def api_updater_install_windows(request: Request, payload: UpdaterInstallRequest | None = None):
    if not _pairing_allowed(request):
        raise HTTPException(status_code=403, detail="Windows installer updates can only be triggered from the local PC.")
    req = payload or UpdaterInstallRequest()
    if req.channel is not None:
        active_channel = normalize_channel(req.channel)
    else:
        conn = await get_db()
        try:
            active_channel = normalize_channel(await get_setting(conn, "update_channel", "stable"))
        finally:
            await conn.close()
    p_state = str(hub.state.get("gcode_state") or "IDLE")
    # Never accept an arbitrary unverified HTTP download_url override that bypasses SHA-256 digest checks
    res = await install_windows_update(
        current_version=app.version,
        printer_gcode_state=p_state,
        force_download_url=None,
        dry_run=req.dry_run,
        channel=active_channel,
    )
    if not res.get("ok"):
        code = 400 if res.get("blocked") else 502
        raise HTTPException(status_code=code, detail=res.get("error") or "Update installation failed.")
    return res


@app.post("/api/updater/download-streamdeck")
async def api_updater_download_streamdeck(request: Request, payload: UpdaterInstallRequest | None = None):
    if not _pairing_allowed(request):
        raise HTTPException(status_code=403, detail="Stream Deck plugin downloads are restricted to local PC access.")
    req = payload or UpdaterInstallRequest()
    if req.channel is not None:
        active_channel = normalize_channel(req.channel)
    else:
        conn = await get_db()
        try:
            active_channel = normalize_channel(await get_setting(conn, "update_channel", "stable"))
        finally:
            await conn.close()
    res = await download_streamdeck_update(
        current_version=app.version,
        force_download_url=None,
        channel=active_channel,
    )
    if not res.get("ok"):
        err_s = str(res.get("error") or "").lower()
        code = 400 if res.get("blocked") else (429 if ("403" in err_s or "429" in err_s or "rate" in err_s) else 502)
        raise HTTPException(status_code=code, detail=res.get("error") or "Stream Deck plugin download failed.")
    return res


@app.get("/api/updater/downloads/{filename}")
async def api_updater_serve_download(filename: str):
    clean = Path(filename).name
    if not clean or not clean.lower().endswith((".streamdeckplugin", ".exe", ".apk")):
        raise HTTPException(status_code=400, detail="Unsupported update download filename.")
    dl_root = (get_data_dir() / "downloads").resolve()
    target = (dl_root / clean).resolve()
    if not target.is_relative_to(dl_root) or not target.is_file():
        raise HTTPException(status_code=404, detail="Downloaded update file not found.")
    return FileResponse(target, filename=clean)


# --- v8.2.0 AI Spool Label & Barcode Scanner Route ---


@app.post("/api/spools/scan-label")
async def api_scan_spool_label(
    file: UploadFile = File(...),
    barcode_hint: str = Form(""),
):
    content = await _read_upload_capped(
        file,
        15 * 1024 * 1024,
        status_code=400,
        detail="Image too large (max 15 MB).",
    )
    mime = (file.content_type or "image/jpeg").lower()
    if mime not in ("image/jpeg", "image/png", "image/webp"):
        ext = Path(file.filename or "").suffix.lower()
        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")

    conn = await get_db()
    try:
        api_key = (await get_setting(conn, "gemini_api_key", "") or "").strip()
        cur_c = await conn.execute("SELECT manufacturer, material, color_name, hex_color FROM color_catalog")
        color_cat = [dict(r) for r in await cur_c.fetchall()]
        cur_t = await conn.execute("SELECT name, core_weight FROM spool_catalog")
        tare_cat = [dict(r) for r in await cur_t.fetchall()]
    finally:
        await conn.close()

    res = await scan_spool_label_with_gemini(
        image_bytes=content,
        mime_type=mime,
        api_key=api_key,
        color_catalog=color_cat,
        spool_catalog=tare_cat,
        barcode_hint=barcode_hint,
    )
    return res


# --- v8.2.0 Multi-Color `.3mf` Pre-Flight Spool Check Route ---


@app.post("/api/preflight/check-3mf")
async def api_preflight_check_3mf(
    file: UploadFile | None = File(None),
    library_model_id: int | None = Form(None),
    plate_index: int | None = Form(None),
):
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        slots_view, assignments_by_spool = await _build_slots_view(conn, pr, default_cost_kg, settings)
        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        spools = [_serialize_spool(r, default_cost_kg, assignments_by_spool, settings) for r in await cur_s.fetchall()]
        mounted_id = int(pr["mounted_spool_id"]) if (pr and "mounted_spool_id" in pr.keys() and pr["mounted_spool_id"]) else None

        lib_path: Path | None = None
        lib_filename = "project.3mf"
        if library_model_id is not None:
            cur_m = await conn.execute("SELECT filename, file_path FROM model_library WHERE id = ?", (int(library_model_id),))
            mrow = await cur_m.fetchone()
            if not mrow or not mrow["file_path"]:
                raise HTTPException(status_code=404, detail="Library model not found.")
            lib_path = Path(mrow["file_path"])
            lib_filename = str(mrow["filename"] or lib_path.name)
            if not lib_path.is_file():
                raise HTTPException(status_code=404, detail="Library .3mf file missing on disk.")
    finally:
        await conn.close()

    preflight_overhead_g = max(0.0, _float_set(settings, "per_print_overhead_g", 1.5))
    preflight_waste_pct = max(0.0, _float_set(settings, "waste_multiplier_pct", 2.0))

    try:
        loop = asyncio.get_running_loop()
        if lib_path is not None:
            return await loop.run_in_executor(
                None,
                run_preflight_check_3mf,
                lib_path,
                lib_filename,
                slots_view,
                spools,
                mounted_id,
                plate_index,
                preflight_overhead_g,
                preflight_waste_pct,
            )
        if file is None:
            raise HTTPException(status_code=400, detail="Upload a sliced .3mf file or specify library_model_id.")
        content = await _read_upload_capped(
            file,
            120 * 1024 * 1024,
            status_code=400,
            detail=".3mf file too large (max 120 MB).",
        )
        return await loop.run_in_executor(
            None,
            run_preflight_check_3mf_bytes,
            content,
            file.filename or "project.3mf",
            slots_view,
            spools,
            mounted_id,
            plate_index,
            preflight_overhead_g,
            preflight_waste_pct,
        )
    except HTTPException:
        raise
    except ValueError as vexc:
        raise HTTPException(status_code=400, detail=str(vexc)) from vexc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to run .3mf pre-flight check: {exc}") from exc


# --- v8.2.0 1-Click Spoolman Importer Route (Live URL + JSON + CSV) ---


@app.post("/api/spools/import-spoolman")
async def api_import_spoolman(
    request: Request,
    file: UploadFile | None = File(None),
    spoolman_url: str = Form(""),
):
    """Import spools from a live Spoolman server (`http://<host>:7912`) OR an uploaded `.json`/`.csv` export.

    Uses hard `spoolman_id` deduplication — never merges two distinct physical rolls of the same color!
    """
    url_val = (spoolman_url or "").strip()
    raw_items: list[dict[str, Any]] = []
    parse_errors: list[str] = []

    # Support JSON body `{ "spoolman_url": "..." }` or `{ "spools": [...] }` in addition to multipart form!
    ct = (request.headers.get("content-type") or "").lower()
    if file is None and not url_val and "application/json" in ct:
        try:
            body_bytes = await request.body()
            body_obj = json.loads(body_bytes.decode("utf-8"))
            if isinstance(body_obj, dict) and body_obj.get("spoolman_url"):
                url_val = str(body_obj.get("spoolman_url")).strip()
            else:
                raw_items, parse_errors = parse_spoolman_json_bytes_with_errors(body_bytes)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid Spoolman JSON payload: {exc}") from exc

    try:
        if file is not None:
            content = await _read_upload_capped(
                file,
                20 * 1024 * 1024,
                status_code=413,
                detail="Spoolman import file too large (max 20 MB).",
            )
            fname = (file.filename or "").lower()
            stripped = content.lstrip(b"\xef\xbb\xbf \t\r\n")
            if fname.endswith(".csv") or (not fname.endswith(".json") and stripped[:1] not in (b"[", b"{")):
                raw_items, parse_errors = parse_spoolman_csv_bytes_with_errors(content)
            else:
                raw_items, parse_errors = parse_spoolman_json_bytes_with_errors(content)
        elif url_val:
            raw_items = await fetch_spoolman_live_spools(url_val)
        elif not raw_items and not parse_errors:
            raise HTTPException(status_code=400, detail="Provide either a Spoolman URL or upload a Spoolman .json / .csv file.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Spoolman import failed: {exc}") from exc

    def _no_id_key(it: dict[str, Any]) -> tuple[str, str, str, str, float, float]:
        return (
            str(it.get("brand") or "").strip().lower(),
            str(it.get("material") or "").strip().lower(),
            str(it.get("color_name") or "").strip().lower(),
            str(it.get("rgba") or "").strip().upper(),
            round(float(it.get("label_weight") or 1000.0), 1),
            round(float(it.get("weight_used") or 0.0), 1),
        )

    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur_existing = await conn.execute(
            "SELECT spoolman_id, brand, material, color_name, rgba, label_weight, weight_used FROM spools"
        )
        existing_sm_ids: set[int] = set()
        existing_sigs: set[tuple[str, str, str, str, float, float]] = set()
        for r in await cur_existing.fetchall():
            if r["spoolman_id"] is not None:
                existing_sm_ids.add(int(r["spoolman_id"]))
            existing_sigs.add(
                (
                    str(r["brand"] or "").strip().lower(),
                    str(r["material"] or "").strip().lower(),
                    str(r["color_name"] or "").strip().lower(),
                    str(r["rgba"] or "").strip().upper(),
                    round(float(r["label_weight"] or 1000.0), 1),
                    round(float(r["weight_used"] or 0.0), 1),
                )
            )

        imported_spools: list[dict[str, Any]] = []
        new_ids: list[int] = []
        skipped_duplicates = 0

        for item in raw_items:
            sm_id = item.get("spoolman_id")
            if sm_id is not None and int(sm_id) in existing_sm_ids:
                skipped_duplicates += 1
                continue
            sig = _no_id_key(item)
            if sm_id is None and sig in existing_sigs:
                skipped_duplicates += 1
                continue
            cur = await conn.execute(
                """
                INSERT INTO spools (
                    brand, material, subtype, color_name, rgba,
                    label_weight, core_weight, weight_used, cost_per_kg,
                    spoolman_id, is_rfid, notes, archived
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    item["brand"],
                    item["material"],
                    item["subtype"],
                    item["color_name"],
                    item["rgba"],
                    item["label_weight"],
                    item["core_weight"],
                    item["weight_used"],
                    item["cost_per_kg"],
                    sm_id,
                    item["notes"],
                    item["archived"],
                ),
            )
            if sm_id is not None:
                existing_sm_ids.add(int(sm_id))
            else:
                existing_sigs.add(sig)
            if cur.lastrowid:
                new_ids.append(int(cur.lastrowid))

        await conn.commit()
        if new_ids:
            placeholders = ",".join("?" for _ in new_ids)
            cur_new = await conn.execute(f"SELECT * FROM spools WHERE id IN ({placeholders}) ORDER BY id ASC", new_ids)
            imported_spools = [_serialize_spool(r, default_cost_kg, None, settings) for r in await cur_new.fetchall()]
    finally:
        await conn.close()

    if imported_spools:
        _trigger_studio_filament_autosync()
        await hub.broadcast("refresh")

    return {
        "ok": True,
        "imported": len(imported_spools),
        "skipped_duplicates": skipped_duplicates,
        "total_parsed": len(raw_items),
        "errors": parse_errors,
        "message": f"Imported {len(imported_spools)}, skipped {skipped_duplicates} duplicates",
        "spools": imported_spools,
    }


# ==============================================================================
# AMS MULTI-COLOR CONTINUATION SUITE (v8.3.80)
# 1. Spool-Finisher 3MF (works even with Bambu RFID & AMS Lite)
# 2. 1-Click MQTT Auto-Refill Any Color (Spoof + Restore)
# 3. Mid-Print Pause Spool Swap Assistant (proportional gram split + auto-archive)
# ==============================================================================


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


_SF_CANDIDATE_TOKENS: dict[str, tuple[Path, str]] = {}

_SF_SOURCE_LABELS: dict[str, tuple[str, str]] = {
    "active_print": ("🖨️ Aktywny wydruk (FTPS)", "🖨️ Active Print (FTPS)"),
    "printer_cache": ("📡 Cache drukarki (FTPS)", "📡 Printer Cache (FTPS)"),
    "library": ("📚 Biblioteka 3D", "📚 3D Library"),
    "downloads": ("📥 Folder Pobrane", "📥 Downloads Folder"),
    "slicer_cache": ("🧩 Bambu / Orca Slicer", "🧩 Bambu / Orca Slicer"),
}


def _register_sf_candidate_token(path: Path, source: str) -> str:
    resolved = path.resolve()
    tok = "sf_" + hashlib.sha256(str(resolved).encode("utf-8", errors="ignore")).hexdigest()[:16]
    if len(_SF_CANDIDATE_TOKENS) > 250:
        for old_k in list(_SF_CANDIDATE_TOKENS.keys())[:80]:
            _SF_CANDIDATE_TOKENS.pop(old_k, None)
    _SF_CANDIDATE_TOKENS[tok] = (resolved, source)
    return tok


def _iter_recent_3mf_in_dir(root: Path, *, max_depth: int = 1, max_scan: int = 40) -> list[Path]:
    if not root.is_dir():
        return []
    found: list[tuple[float, Path]] = []
    try:
        stack: list[tuple[Path, int]] = [(root, 0)]
        while stack:
            cur_dir, depth = stack.pop()
            try:
                for entry in cur_dir.iterdir():
                    try:
                        if entry.is_dir():
                            if depth < max_depth and not entry.name.startswith("."):
                                stack.append((entry, depth + 1))
                            continue
                        if not entry.is_file():
                            continue
                        nl = entry.name.lower()
                        if not nl.endswith(".3mf"):
                            continue
                        if nl.endswith("_spoolfinisher.gcode.3mf"):
                            continue
                        st = entry.stat()
                        if st.st_size < 64 or st.st_size > 250 * 1024 * 1024:
                            continue
                        found.append((float(st.st_mtime), entry))
                    except OSError:
                        continue
            except OSError:
                continue
    except OSError:
        return []
    found.sort(key=lambda pair: pair[0], reverse=True)
    return [p for _, p in found[:max_scan]]


def _discover_spool_finisher_candidates(limit: int = 24) -> list[dict[str, Any]]:
    """Scan active print FTPS cache, 3D Library, Downloads, and Bambu/OrcaSlicer folders for sliced `.gcode.3mf` files."""
    from .ams_swap import inspect_sliced_3mf_quick

    data_dir = get_data_dir()
    isolated = _is_isolated_temp_runtime()
    raw_entries: list[tuple[str, Path, bool]] = []

    # 1. Currently printing job cached via FTPS
    sess = getattr(hub, "_active_session", None)
    active_p = getattr(sess, "path_3mf", None) if sess is not None else None
    if isinstance(active_p, Path) and active_p.is_file():
        raw_entries.append(("active_print", active_p, True))

    # 2. Printer FTPS cache & temp downloads
    for sub in ("gcode_cache", "temp"):
        for p in _iter_recent_3mf_in_dir(data_dir / sub, max_depth=1, max_scan=16):
            raw_entries.append(("printer_cache", p, False))

    # 3. SpoolPilot 3D Library (includes Downloads Watcher captures & manual uploads)
    for p in _iter_recent_3mf_in_dir(data_dir / "library", max_depth=2, max_scan=30):
        raw_entries.append(("library", p, False))

    # 4. Windows/User Downloads folder (protected in isolated temp runtime unless Home is inside temp)
    dl_dir = Path.home() / "Downloads"
    if dl_dir.is_dir() and (not isolated or _is_temp_data_dir(dl_dir)):
        for p in _iter_recent_3mf_in_dir(dl_dir, max_depth=0, max_scan=20):
            raw_entries.append(("downloads", p, False))

    # 5. Bambu Studio / OrcaSlicer local cache folders (only on non-isolated runtime)
    if not isolated:
        slicer_roots: list[Path] = []
        appdata = os.environ.get("APPDATA")
        localapp = os.environ.get("LOCALAPPDATA")
        tmp_env = os.environ.get("TEMP") or os.environ.get("TMP")
        if tmp_env:
            slicer_roots.append(Path(tmp_env) / "bambustudio_model")
            slicer_roots.append(Path(tmp_env) / "orcaslicer_model")
        if appdata:
            slicer_roots.append(Path(appdata) / "BambuStudio" / "cam")
            slicer_roots.append(Path(appdata) / "BambuStudio" / "cache")
            slicer_roots.append(Path(appdata) / "OrcaSlicer" / "cache")
        if localapp:
            slicer_roots.append(Path(localapp) / "BambuStudio" / "cache")
        for sroot in slicer_roots:
            if sroot.is_dir():
                for p in _iter_recent_3mf_in_dir(sroot, max_depth=1, max_scan=12):
                    raw_entries.append(("slicer_cache", p, False))

    seen_dedup: set[tuple[int, str]] = set()
    seen_paths: set[str] = set()
    results: list[dict[str, Any]] = []

    for source, path_obj, is_active in raw_entries:
        try:
            resolved = path_obj.resolve()
        except OSError:
            continue
        rkey = str(resolved).lower()
        if rkey in seen_paths:
            continue
        seen_paths.add(rkey)
        meta = inspect_sliced_3mf_quick(resolved)
        if not meta:
            continue
        dedup_key = (int(meta["size_bytes"]), resolved.name.lower())
        if dedup_key in seen_dedup:
            continue
        seen_dedup.add(dedup_key)

        tok = _register_sf_candidate_token(resolved, source)
        lbl_pl, lbl_en = _SF_SOURCE_LABELS.get(source, ("📁 Lokalny", "📁 Local"))
        mtime_f = float(meta["mtime"])
        mtime_iso = datetime.fromtimestamp(mtime_f, tz=timezone.utc).isoformat()
        results.append({
            "token": tok,
            "filename": resolved.name,
            "source": source,
            "source_label_pl": lbl_pl,
            "source_label_en": lbl_en,
            "is_active_job": bool(is_active),
            "size_bytes": int(meta["size_bytes"]),
            "mtime": mtime_f,
            "mtime_iso": mtime_iso,
            "plate_member": meta["plate_member"],
            "plate_count": int(meta["plate_count"]),
            "total_grams": float(meta["total_grams"]),
            "slots": meta["slots"],
        })

    results.sort(key=lambda item: (not item["is_active_job"], -float(item["mtime"])))
    return results[:max(1, min(50, int(limit)))]


def _resolve_sf_candidate_token(token: str) -> tuple[Path, str] | None:
    clean_tok = str(token or "").strip()
    if not clean_tok or not re.fullmatch(r"sf_[0-9a-f]{16}", clean_tok):
        return None
    hit = _SF_CANDIDATE_TOKENS.get(clean_tok)
    if hit is None:
        _discover_spool_finisher_candidates(limit=40)
        hit = _SF_CANDIDATE_TOKENS.get(clean_tok)
    if hit is None:
        return None
    path_obj, source = hit
    if not path_obj.is_file() or path_obj.suffix.lower() != ".3mf":
        return None
    return path_obj, source


async def _load_spool_finisher_input(
    file: UploadFile | None,
    source_token: str | None,
    auto_latest: bool,
) -> tuple[bytes, str, str, str | None]:
    """Load `.gcode.3mf` bytes from uploaded file, auto-import token, or latest auto-discovered candidate."""
    if file is not None and (file.filename or ""):
        raw = await _read_upload_capped(
            file,
            250 * 1024 * 1024,
            status_code=400,
            detail="Empty or oversized .3mf file (max 250 MB).",
        )
        if not raw:
            raise HTTPException(status_code=400, detail="Empty or oversized .3mf file (max 250 MB).")
        return raw, file.filename or "plate.gcode.3mf", "uploaded", None

    tok = str(source_token or "").strip()
    if not tok and auto_latest:
        cands = await asyncio.to_thread(_discover_spool_finisher_candidates, 10)
        if not cands:
            raise HTTPException(
                status_code=404,
                detail="No sliced .gcode.3mf file found automatically in Printer Cache, 3D Library, or Downloads. Export a sliced .gcode.3mf or upload one manually.",
            )
        tok = str(cands[0]["token"])

    if not tok:
        raise HTTPException(
            status_code=400,
            detail="Provide a .gcode.3mf upload, choose an auto-detected source_token, or enable auto_latest.",
        )

    resolved_hit = await asyncio.to_thread(_resolve_sf_candidate_token, tok)
    if not resolved_hit:
        raise HTTPException(status_code=404, detail="Selected auto-import .gcode.3mf candidate is no longer available. Refresh candidates and try again.")
    cand_path, source_origin = resolved_hit
    try:
        st = cand_path.stat()
        if st.st_size < 64 or st.st_size > 250 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Empty or oversized .3mf file (max 250 MB).")
        raw = await asyncio.to_thread(cand_path.read_bytes)
    except HTTPException:
        raise
    except OSError as exc:
        raise HTTPException(status_code=404, detail=f"Could not read candidate file: {exc}") from exc
    return raw, cand_path.name, source_origin, tok


@app.get("/api/ams/spool-finisher/candidates")
async def api_ams_spool_finisher_candidates(limit: int = 24):
    cands = await asyncio.to_thread(_discover_spool_finisher_candidates, limit)
    ip, code, _ = await _get_active_printer_creds()
    return {
        "ok": True,
        "count": len(cands),
        "candidates": cands,
        "active_print_subtask": str(hub.state.get("subtask_name") or ""),
        "active_print_gcode_file": str(hub.state.get("gcode_file") or ""),
        "printer_ftps_available": bool(ip and code),
    }


@app.post("/api/ams/spool-finisher/import-from-printer")
async def api_ams_spool_finisher_import_from_printer(payload: dict[str, Any] | None = None):
    """Pull the active or newest sliced `.gcode.3mf` directly from the printer microSD card via FTPS."""
    from .ams_swap import inspect_sliced_3mf_quick

    ip, code, _ = await _get_active_printer_creds()
    if not ip or not code:
        raise HTTPException(status_code=400, detail="No printer IP or LAN access code configured.")

    ensure_dirs()
    cache_dir = get_data_dir() / "gcode_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    req_remote = str((payload or {}).get("remote_path") or "").strip()
    dl_path: Path | None = None

    if req_remote:
        safe_remote = sanitize_sdcard_remote_path(req_remote)
        if not safe_remote or not safe_remote.lower().endswith(".3mf"):
            raise HTTPException(status_code=400, detail="Invalid remote .3mf path on printer SD card.")
        safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(safe_remote).name).lstrip(".") or "printer_job.gcode.3mf"
        dest = (cache_dir / safe_name).resolve()
        if cache_dir.resolve() not in dest.parents:
            raise HTTPException(status_code=400, detail="Invalid destination filename.")
        ok = await download_sdcard_file(ip, code, safe_remote, dest)
        if ok and dest.is_file():
            dl_path = dest
    else:
        subtask = str(hub.state.get("subtask_name") or "").strip()
        gcode_file = str(hub.state.get("gcode_file") or "").strip()
        if subtask or gcode_file:
            dl_path = await download_print_3mf(
                ip_address=ip,
                access_code=code,
                subtask_name=subtask,
                gcode_file=gcode_file,
                dest_dir=cache_dir,
            )
        if dl_path is None or not dl_path.is_file():
            try:
                sd_files = await list_sdcard_files(ip, code, folder="all")
            except SDCardUnreachableError as exc:
                raise HTTPException(
                    status_code=503,
                    detail="Printer SD card is unreachable via FTPS (check printer power, IP and LAN access code).",
                ) from exc
            sliced_entries = [
                f for f in sd_files
                if str(f.get("name") or "").lower().endswith(".3mf")
                and not str(f.get("name") or "").lower().endswith("_spoolfinisher.gcode.3mf")
            ]
            if not sliced_entries:
                raise HTTPException(status_code=404, detail="No .gcode.3mf files found on printer SD card.")
            sliced_entries.sort(
                key=lambda f: (
                    not str(f.get("name") or "").lower().endswith(".gcode.3mf"),
                    -int(f.get("mtime_ts") or 0),
                    -int(f.get("size") or 0),
                )
            )
            chosen = sliced_entries[0]
            safe_remote = sanitize_sdcard_remote_path(str(chosen.get("path") or ""))
            if not safe_remote:
                raise HTTPException(status_code=404, detail="Could not resolve remote SD path.")
            safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(safe_remote).name).lstrip(".") or "printer_latest.gcode.3mf"
            dest = (cache_dir / safe_name).resolve()
            if cache_dir.resolve() in dest.parents:
                ok = await download_sdcard_file(ip, code, safe_remote, dest)
                if ok and dest.is_file():
                    dl_path = dest

    if dl_path is None or not dl_path.is_file():
        raise HTTPException(status_code=404, detail="Failed to download a sliced .gcode.3mf from the printer SD card.")

    meta = await asyncio.to_thread(inspect_sliced_3mf_quick, dl_path)
    if not meta:
        dl_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Downloaded .3mf from printer does not contain sliced plate G-code.")

    tok = _register_sf_candidate_token(dl_path, "printer_cache")
    lbl_pl, lbl_en = _SF_SOURCE_LABELS["printer_cache"]
    return {
        "ok": True,
        "candidate": {
            "token": tok,
            "filename": dl_path.name,
            "source": "printer_cache",
            "source_label_pl": lbl_pl,
            "source_label_en": lbl_en,
            "is_active_job": False,
            "size_bytes": int(meta["size_bytes"]),
            "mtime": float(meta["mtime"]),
            "mtime_iso": datetime.fromtimestamp(float(meta["mtime"]), tz=timezone.utc).isoformat(),
            "plate_member": meta["plate_member"],
            "plate_count": int(meta["plate_count"]),
            "total_grams": float(meta["total_grams"]),
            "slots": meta["slots"],
        },
    }


@app.post("/api/ams/spool-finisher/analyze")
async def api_ams_spool_finisher_analyze(
    file: UploadFile | None = File(None),
    source_token: str | None = Form(None),
    auto_latest: bool = Form(False),
    source_spool_id: int | None = Form(None),
    remaining_g: float | None = Form(None),
    source_slot_idx: str = Form("0"),
    safety_margin_g: float = Form(6.0),
):
    from .ams_swap import analyze_3mf_for_spool_finisher, parse_ams_tool_index

    raw, src_filename, source_origin, used_token = await _load_spool_finisher_input(file, source_token, auto_latest)
    parsed_src_slot = parse_ams_tool_index(source_slot_idx, 0)

    eff_rem_g = float(remaining_g) if remaining_g is not None else None
    source_spool_info: dict[str, Any] | None = None
    if source_spool_id is not None:
        conn = await get_db()
        try:
            cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (int(source_spool_id),))
            sp = await cur.fetchone()
            if not sp:
                raise HTTPException(status_code=404, detail="Source spool not found.")
            rem_calc = max(0.0, float(sp["label_weight"] or 1000.0) - float(sp["weight_used"] or 0.0))
            if eff_rem_g is None:
                eff_rem_g = rem_calc
            source_spool_info = {
                "id": int(sp["id"]),
                "brand": sp["brand"],
                "material": sp["material"],
                "color_name": sp["color_name"],
                "remaining_g": round(rem_calc, 1),
            }
        finally:
            await conn.close()

    if eff_rem_g is None:
        raise HTTPException(status_code=400, detail="Provide either source_spool_id or remaining_g.")

    res = await asyncio.to_thread(
        analyze_3mf_for_spool_finisher,
        raw,
        src_filename,
        eff_rem_g,
        float(safety_margin_g),
        parsed_src_slot,
    )
    res["source_origin"] = source_origin
    if used_token:
        res["source_token"] = used_token
    if source_spool_info:
        res["source_spool"] = source_spool_info
    return res


@app.post("/api/ams/spool-finisher/build")
async def api_ams_spool_finisher_build(
    request: Request,
    file: UploadFile | None = File(None),
    source_token: str | None = Form(None),
    auto_latest: bool = Form(False),
    source_spool_id: int | None = Form(None),
    target_spool_id: int | None = Form(None),
    remaining_g: float | None = Form(None),
    source_slot_idx: str = Form("0"),
    target_slot_idx: str = Form("1"),
    safety_margin_g: float = Form(6.0),
    flush_mm: float = Form(45.0),
    auto_import_library: bool = Form(True),
):
    from .ams_swap import build_3mf_spool_finisher, parse_ams_tool_index

    raw, src_filename, source_origin, used_token = await _load_spool_finisher_input(file, source_token, auto_latest)
    parsed_src_slot = parse_ams_tool_index(source_slot_idx, 0)
    parsed_tgt_slot = parse_ams_tool_index(target_slot_idx, 1)

    eff_rem_g = float(remaining_g) if remaining_g is not None else None
    target_color_hex = "#3B82F6"
    target_material = "PLA"
    target_nozzle_temp = 220
    printer_model = "A1"

    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        if pr:
            printer_model = str(pr["model"] or "A1")
        if source_spool_id is not None and eff_rem_g is None:
            cur = await conn.execute("SELECT label_weight, weight_used FROM spools WHERE id = ?", (int(source_spool_id),))
            sp = await cur.fetchone()
            if not sp:
                raise HTTPException(status_code=404, detail="Source spool not found.")
            eff_rem_g = max(0.0, float(sp["label_weight"] or 1000.0) - float(sp["weight_used"] or 0.0))
        if target_spool_id is not None:
            cur_t = await conn.execute(
                "SELECT material, rgba, nozzle_temp, nozzle_temp_min, nozzle_temp_max FROM spools WHERE id = ?",
                (int(target_spool_id),),
            )
            sp_t = await cur_t.fetchone()
            if sp_t:
                target_material = str(sp_t["material"] or "PLA")
                rgba = str(sp_t["rgba"] or "3B82F6FF").strip().lstrip("#")
                target_color_hex = "#" + rgba[:6].upper() if len(rgba) >= 6 else "#3B82F6"
                t_opt = sp_t["nozzle_temp"]
                if t_opt:
                    target_nozzle_temp = int(t_opt)
                elif sp_t["nozzle_temp_min"] and sp_t["nozzle_temp_max"]:
                    target_nozzle_temp = int((int(sp_t["nozzle_temp_min"]) + int(sp_t["nozzle_temp_max"])) / 2)
    finally:
        await conn.close()

    if eff_rem_g is None:
        raise HTTPException(status_code=400, detail="Provide either source_spool_id or remaining_g.")

    try:
        out_bytes, plan = await asyncio.to_thread(
            build_3mf_spool_finisher,
            raw,
            src_filename,
            parsed_tgt_slot,
            float(eff_rem_g),
            float(safety_margin_g),
            parsed_src_slot,
            target_color_hex,
            target_material,
            int(target_nozzle_temp),
            float(flush_mm),
            printer_model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(src_filename or "plate").name)
    stem = re.sub(r"(\.gcode)?\.3mf$", "", stem, flags=re.IGNORECASE).strip("_") or "plate"
    out_name = f"{stem}_SpoolFinisher.gcode.3mf"
    dl_dir = get_data_dir() / "downloads"
    dl_dir.mkdir(parents=True, exist_ok=True)
    out_path = dl_dir / out_name
    out_path.write_bytes(out_bytes)

    library_item_id: int | None = None
    library_imported = False
    if auto_import_library:
        try:
            ingested = await asyncio.to_thread(
                ingest_3d_file_or_zip,
                out_path,
                "spool_finisher",
                "",
                f"{stem.replace('_', ' ')} (Spool-Finisher)",
                True,
            )
            if ingested:
                saved = await _upsert_ingested_to_library(ingested)
                if saved:
                    library_imported = True
                    library_item_id = int(saved[0]["id"])
                    await hub.broadcast_raw({"type": "library_caught", "items": saved})
        except Exception as exc:
            logger.debug("Spool-Finisher auto-import to library skipped: %s", exc)

    is_local = _is_local_request(request)
    return {
        "ok": True,
        "output_filename": out_name,
        "source_filename": src_filename,
        "source_origin": source_origin,
        "source_token": used_token,
        "download_url": f"/api/ams/spool-finisher/download/{out_name}",
        "local_file_path": str(out_path.resolve()) if is_local else out_name,
        "bambu_connect_url": build_bambu_connect_url(out_path, out_name) if is_local else f"bambuconnect://import/{out_name}",
        "size_bytes": len(out_bytes),
        "library_imported": library_imported,
        "library_item_id": library_item_id,
        **plan,
    }


class SpoolFinisherAnalyzeAutoPayload(BaseModel):
    source_token: str | None = None
    auto_latest: bool = False
    source_spool_id: int | None = None
    remaining_g: float | None = None
    source_slot_idx: str | int = "0"
    safety_margin_g: float = 6.0

    @field_validator("remaining_g", "safety_margin_g")
    @classmethod
    def _val_sf_floats(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 50000.0, "grams")


class SpoolFinisherBuildAutoPayload(BaseModel):
    source_token: str | None = None
    auto_latest: bool = False
    source_spool_id: int | None = None
    target_spool_id: int | None = None
    remaining_g: float | None = None
    source_slot_idx: str | int = "0"
    target_slot_idx: str | int = "1"
    safety_margin_g: float = 6.0
    flush_mm: float = 45.0
    auto_import_library: bool = True

    @field_validator("remaining_g", "safety_margin_g", "flush_mm")
    @classmethod
    def _val_sf_build_floats(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 50000.0, "value")


@app.post("/api/ams/spool-finisher/analyze-auto")
async def api_ams_spool_finisher_analyze_auto(payload: SpoolFinisherAnalyzeAutoPayload):
    """JSON endpoint for Android Companion & automations to analyze an auto-discovered `.gcode.3mf` without multipart upload."""
    return await api_ams_spool_finisher_analyze(
        file=None,
        source_token=(payload.source_token or "") or None,
        auto_latest=bool(payload.auto_latest),
        source_spool_id=payload.source_spool_id,
        remaining_g=payload.remaining_g,
        source_slot_idx=str(payload.source_slot_idx),
        safety_margin_g=float(payload.safety_margin_g),
    )


@app.post("/api/ams/spool-finisher/build-auto")
async def api_ams_spool_finisher_build_auto(request: Request, payload: SpoolFinisherBuildAutoPayload):
    """JSON endpoint for Android Companion & automations to build Spool-Finisher `.gcode.3mf` from an auto-discovered candidate."""
    return await api_ams_spool_finisher_build(
        request=request,
        file=None,
        source_token=(payload.source_token or "") or None,
        auto_latest=bool(payload.auto_latest),
        source_spool_id=payload.source_spool_id,
        target_spool_id=payload.target_spool_id,
        remaining_g=payload.remaining_g,
        source_slot_idx=str(payload.source_slot_idx),
        target_slot_idx=str(payload.target_slot_idx),
        safety_margin_g=float(payload.safety_margin_g),
        flush_mm=float(payload.flush_mm),
        auto_import_library=bool(payload.auto_import_library),
    )


@app.get("/api/ams/spool-finisher/download/{filename}")
async def api_ams_spool_finisher_download(filename: str):
    clean = Path(filename).name
    if not clean.endswith("_SpoolFinisher.gcode.3mf"):
        raise HTTPException(status_code=400, detail="Invalid Spool-Finisher filename.")
    dl_root = (get_data_dir() / "downloads").resolve()
    target = (dl_root / clean).resolve()
    if not target.is_relative_to(dl_root) or not target.is_file():
        raise HTTPException(status_code=404, detail="Generated .gcode.3mf file not found.")
    return FileResponse(target, filename=clean, media_type="application/vnd.ms-package.3dmanufacturing-3dmodel+xml")


@app.get("/api/ams/auto-refill-status")
async def api_ams_auto_refill_status():
    conn = await get_db()
    try:
        raw = await get_setting(conn, "ams_refill_spoof_state", "")
    finally:
        await conn.close()
    state_obj = None
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("active"):
                state_obj = parsed
        except Exception:
            state_obj = None
    return {"ok": True, "active": bool(state_obj), "spoof": state_obj}


@app.post("/api/ams/auto-refill-bridge")
async def api_ams_auto_refill_bridge(payload: AmsAutoRefillBridgeRequest):
    if payload.source_ams_id == payload.backup_ams_id and payload.source_slot_id == payload.backup_slot_id:
        raise HTTPException(status_code=400, detail="Source slot and backup slot must be different.")

    src_tray = _find_live_ams_tray(payload.source_ams_id, payload.source_slot_id)
    bak_tray = _find_live_ams_tray(payload.backup_ams_id, payload.backup_slot_id)

    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else 1
        ams_type = str(pr["ams_type"] or "ams_lite").lower() if pr else "ams_lite"

        async def _slot_spool(aid: int, sid: int):
            c = await conn.execute(
                """
                SELECT s.* FROM slot_assignments sa
                JOIN spools s ON s.id = sa.spool_id
                WHERE sa.printer_id = ? AND sa.ams_id = ? AND sa.slot_id = ?
                LIMIT 1
                """,
                (pr_id, aid, sid),
            )
            return await c.fetchone()

        src_sp = await _slot_spool(payload.source_ams_id, payload.source_slot_id)
        bak_sp = await _slot_spool(payload.backup_ams_id, payload.backup_slot_id)

        # Resolve source properties (prefer live MQTT tray, fallback to assigned SpoolPilot spool)
        src_type = str((src_tray or {}).get("tray_type") or (src_sp["material"] if src_sp else "PLA")).upper()
        src_col = str((src_tray or {}).get("tray_color") or (src_tray or {}).get("rgba") or (src_sp["rgba"] if src_sp else "FFFFFFFF")).lstrip("#").upper()
        if len(src_col) == 6:
            src_col += "FF"
        src_idx = str((src_tray or {}).get("tray_info_idx") or "GFL99")
        src_tmin = int((src_tray or {}).get("nozzle_temp_min") or (src_sp["nozzle_temp_min"] if src_sp and src_sp["nozzle_temp_min"] else 190))
        src_tmax = int((src_tray or {}).get("nozzle_temp_max") or (src_sp["nozzle_temp_max"] if src_sp and src_sp["nozzle_temp_max"] else 230))

        # Preserve backup slot's REAL original properties so we can restore them 1-click!
        orig_type = str((bak_tray or {}).get("tray_type") or (bak_sp["material"] if bak_sp else "PLA")).upper()
        orig_col = str((bak_tray or {}).get("tray_color") or (bak_tray or {}).get("rgba") or (bak_sp["rgba"] if bak_sp else "3B82F6FF")).lstrip("#").upper()
        if len(orig_col) == 6:
            orig_col += "FF"
        orig_idx = str((bak_tray or {}).get("tray_info_idx") or "GFL99")
        orig_tmin = int((bak_tray or {}).get("nozzle_temp_min") or (bak_sp["nozzle_temp_min"] if bak_sp and bak_sp["nozzle_temp_min"] else 190))
        orig_tmax = int((bak_tray or {}).get("nozzle_temp_max") or (bak_sp["nozzle_temp_max"] if bak_sp and bak_sp["nozzle_temp_max"] else 230))

        has_rfid = bool(
            _tray_is_rfid_locked(bak_tray)
            or (bak_sp and bak_sp["is_rfid"])
        )

        rfid_toggled = False
        if payload.disable_rfid_read:
            rfid_toggled = await hub.send_ams_user_setting(
                payload.backup_ams_id,
                tray_read_option=False,
                startup_read_option=False,
            )

        sent = await hub.send_ams_filament_setting(
            ams_id=payload.backup_ams_id,
            tray_id=payload.backup_slot_id,
            tray_info_idx=src_idx,
            tray_color_rgba=src_col,
            nozzle_temp_min=src_tmin,
            nozzle_temp_max=src_tmax,
            tray_type=src_type,
        )

        spoof_record = {
            "active": True,
            "printer_id": pr_id,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "source_ams_id": payload.source_ams_id,
            "source_slot_id": payload.source_slot_id,
            "backup_ams_id": payload.backup_ams_id,
            "backup_slot_id": payload.backup_slot_id,
            "source_label": format_slot_label(int(payload.source_ams_id), int(payload.source_slot_id), ams_type),
            "backup_label": format_slot_label(int(payload.backup_ams_id), int(payload.backup_slot_id), ams_type),
            "spoofed_type": src_type,
            "spoofed_color": src_col,
            "spoofed_tray_info_idx": src_idx,
            "spoofed_nozzle_temp_min": src_tmin,
            "spoofed_nozzle_temp_max": src_tmax,
            "orig_type": orig_type,
            "orig_color": orig_col,
            "orig_tray_info_idx": orig_idx,
            "orig_nozzle_temp_min": orig_tmin,
            "orig_nozzle_temp_max": orig_tmax,
            "rfid_disabled": bool(rfid_toggled),
            "sent_to_printer": bool(sent),
        }
        await set_setting(conn, "ams_refill_spoof_state", json.dumps(spoof_record, ensure_ascii=False))
        await conn.commit()
    finally:
        await conn.close()

    warning = None
    if has_rfid:
        warning = (
            "Backup slot uses a Bambu RFID spool. On AMS Lite (and some locked firmwares), RFID may overwrite the spoofed color — "
            "if it reverts, use Spool-Finisher 3MF or shield the RFID tag."
            if "lite" in ams_type
            else "Backup slot uses a Bambu RFID spool. If the printer resets the color, disable RFID read on insertion or use Spool-Finisher 3MF."
        )
    elif not sent:
        warning = "Printer is currently offline on LAN MQTT — spoof state was saved, reconnect LAN MQTT and retry."

    await hub.broadcast("refresh")
    return {
        "ok": True,
        "sent_to_printer": bool(sent),
        "has_rfid_warning": has_rfid,
        "warning": warning,
        "spoof": spoof_record,
    }


@app.post("/api/ams/auto-refill-restore")
async def api_ams_auto_refill_restore():
    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else hub.state.get("printer_id")
        raw = await get_setting(conn, "ams_refill_spoof_state", "")
        if not raw:
            return {"ok": True, "restored": False, "message": "No active AMS Auto-Refill spoof to restore."}
        try:
            rec = json.loads(raw)
        except Exception:
            rec = None
        if not isinstance(rec, dict) or not rec.get("active"):
            await set_setting(conn, "ams_refill_spoof_state", "")
            await conn.commit()
            return {"ok": True, "restored": False, "message": "No active AMS Auto-Refill spoof to restore."}

        restore_ams = int(rec.get("spoofed_ams_id", rec.get("backup_ams_id", 0)))
        restore_slot = int(rec.get("spoofed_slot_id", rec.get("backup_slot_id", 1)))
        restore_label = str(
            rec.get("spoofed_label")
            or rec.get("backup_label")
            or f"{chr(ord('A') + restore_ams)}{restore_slot + 1}"
        )

        sent = await hub.send_ams_filament_setting(
            ams_id=restore_ams,
            tray_id=restore_slot,
            tray_info_idx=str(rec.get("orig_tray_info_idx") or "GFL99"),
            tray_color_rgba=str(rec.get("orig_color") or "FFFFFFFF"),
            nozzle_temp_min=int(rec.get("orig_nozzle_temp_min") or 190),
            nozzle_temp_max=int(rec.get("orig_nozzle_temp_max") or 230),
            tray_type=str(rec.get("orig_type") or "PLA"),
        )
        rfid_re_enabled = False
        if rec.get("rfid_disabled") and not hub.has_any_bypass_on_ams(pr_id, restore_ams):
            rfid_re_enabled = await hub.send_ams_user_setting(
                restore_ams,
                tray_read_option=True,
                startup_read_option=True,
            )
            await hub.send_ams_get_rfid(restore_ams, restore_slot)
        await set_setting(conn, "ams_refill_spoof_state", "")
        await conn.commit()
    finally:
        await conn.close()

    await hub.broadcast("refresh")
    return {
        "ok": True,
        "restored": True,
        "sent_to_printer": bool(sent),
        "rfid_re_enabled": bool(rfid_re_enabled),
        "restored_slot": restore_label,
        "restored_color": rec.get("orig_color") or "",
    }


@app.post("/api/printer/pause-spool-swap")
async def api_printer_pause_spool_swap(payload: PauseSpoolSwapRequest):
    if payload.old_spool_id is not None and int(payload.old_spool_id) == int(payload.new_spool_id):
        raise HTTPException(status_code=400, detail="New spool must be different from the depleted spool.")

    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else 1
        ams_type = str(pr["ams_type"] or "ams_lite").lower() if pr else "ams_lite"

        cur_new = await conn.execute(
            "SELECT * FROM spools WHERE id = ? AND archived = 0",
            (int(payload.new_spool_id),),
        )
        new_sp = await cur_new.fetchone()
        if not new_sp:
            raise HTTPException(status_code=404, detail="Replacement spool not found or archived.")

        old_sp_id = payload.old_spool_id
        if old_sp_id is None:
            cur_sa = await conn.execute(
                "SELECT spool_id FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                (pr_id, int(payload.ams_id), int(payload.slot_id)),
            )
            r_sa = await cur_sa.fetchone()
            if r_sa and r_sa["spool_id"]:
                old_sp_id = int(r_sa["spool_id"])
    finally:
        await conn.close()

    finish_res = None
    old_finished = False
    if payload.finish_old_spool and old_sp_id is not None and int(old_sp_id) != int(payload.new_spool_id):
        # Skip EMA waste-factor calibration here: the active print has not been deducted from old_sp yet,
        # so its remaining_g includes the unfinalized current-print consumption and would skew the EMA.
        finish_res = await _finish_spool_impl(int(old_sp_id), skip_calibration=True, allow_during_pause_swap=True)
        old_finished = True

    # Reassign the physical AMS/External slot to the replacement spool
    aid = int(payload.ams_id)
    sid = int(payload.slot_id)
    new_sid = int(payload.new_spool_id)
    conn2 = await get_db()
    try:
        await _release_spool_from_other_slots(conn2, new_sid, pr_id, aid, sid)
        await conn2.execute(
            """
            INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
            VALUES (?, ?, ?, ?, 1, datetime('now'))
            ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE SET
                spool_id = excluded.spool_id,
                manual_lock = 1,
                updated_at = datetime('now')
            """,
            (pr_id, aid, sid, new_sid),
        )
        if (aid, sid) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID):
            await conn2.execute(
                "UPDATE printers SET mounted_spool_id = ?, updated_at = datetime('now') WHERE id = ?",
                (new_sid, pr_id),
            )
        await conn2.commit()
    finally:
        await conn2.close()

    await hub.reload_active_printer_meta()

    swap_rec = hub.record_mid_print_spool_swap(
        ams_id=aid,
        slot_id=sid,
        old_spool_id=int(old_sp_id) if old_sp_id is not None else None,
        new_spool_id=new_sid,
        progress_pct=payload.progress_pct,
        old_spool_finished=old_finished,
    )

    # Calculate friendly estimate of remaining share for the user confirmation banner
    sess = hub._active_session
    planned_g = float(sess.parsed_3mf.total_grams if (sess and sess.parsed_3mf) else (sess.max_filament_g if sess else 0.0) or 0.0)
    pct = float(swap_rec["progress_pct"])
    est_old_g = round(planned_g * (pct / 100.0), 1) if planned_g > 0 else 0.0
    est_new_g = round(max(0.0, planned_g - est_old_g), 1) if planned_g > 0 else 0.0

    await hub.broadcast("refresh")
    return {
        "ok": True,
        "slot_label": format_slot_label(aid, sid, ams_type),
        "old_spool_id": int(old_sp_id) if old_sp_id is not None else None,
        "new_spool_id": new_sid,
        "old_spool_finished": old_finished,
        "waste_calibration": (finish_res or {}).get("waste_calibration") if isinstance(finish_res, dict) else None,
        "undo_snapshot": (finish_res or {}).get("undo_snapshot") if isinstance(finish_res, dict) else None,
        "swap_record": swap_rec,
        "estimated_split": {
            "progress_pct": pct,
            "planned_total_g": round(planned_g, 1),
            "old_spool_share_g": est_old_g,
            "new_spool_share_g": est_new_g,
        },
    }


# ==============================================================================
# VIRTUAL RFID (1-CLICK MQTT COLOR + TYPE + TEMPS + K-FACTOR) & AMS LITE UNLOCK
# ==============================================================================


class VirtualRfidWriteRequest(BaseModel):
    spool_id: int
    ams_id: int = Field(0, ge=0, le=255)
    slot_id: int = Field(0, ge=0, le=3)
    send_k_factor: bool = True
    k_value: float | None = Field(default=None, ge=0.0, le=0.3)
    assign_slot: bool = True
    ams_lite_unlock: bool = False

    @field_validator("k_value")
    @classmethod
    def _val_k_value(cls, v: float | None) -> float | None:
        return _check_finite_float(v, 0.0, 0.3, "k_value")


class AmsLiteUnlockRequest(BaseModel):
    source_ams_id: int = Field(0, ge=0, le=3)
    source_slot_id: int = Field(0, ge=0, le=3)
    backup_ams_id: int = Field(0, ge=0, le=3)
    backup_slot_id: int = Field(1, ge=0, le=3)
    spool_id: int | None = None
    mode: str = "auto_refill"  # "auto_refill" | "virtual_rfid"


class AmsLiteRestoreRequest(BaseModel):
    ams_id: int = Field(0, ge=0, le=3)
    slot_id: int | None = Field(default=None, ge=0, le=3)
    rescan_rfid: bool = True


def _tray_is_rfid_locked(tray: dict[str, Any] | None) -> bool:
    if not isinstance(tray, dict):
        return False
    if tray.get("is_rfid"):
        return True
    uid = str(tray.get("tag_uid") or tray.get("tray_uuid") or "").strip().strip("0")
    return bool(uid)


@app.post("/api/ams/virtual-rfid")
async def api_ams_virtual_rfid(payload: VirtualRfidWriteRequest):
    """1-click Virtual RFID: pushes spool's color, material type, Bambu profile ID (tray_info_idx),
    min/max nozzle temperatures (`ams_filament_setting`), AND Pressure Advance K-factor (`extrusion_cali_set`)
    from SpoolPilot inventory (or QR/NFC scan) straight into an AMS / External slot via Bambu LAN MQTT."""
    from .ams_swap import (
        default_nozzle_temps_for_material,
        normalize_bambu_tray_type,
        resolve_bambu_tray_info_idx,
    )

    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else 1
        ams_type = str(pr["ams_type"] or "ams_lite").lower() if pr else "ams_lite"

        cur = await conn.execute("SELECT * FROM spools WHERE id = ? AND archived = 0", (int(payload.spool_id),))
        sp = await cur.fetchone()
        if not sp:
            raise HTTPException(status_code=404, detail="Spool not found or archived.")

        aid = int(payload.ams_id)
        sid = int(payload.slot_id)
        sp_id = int(payload.spool_id)
        if payload.assign_slot:
            await _release_spool_from_other_slots(conn, sp_id, pr_id, aid, sid)
            await conn.execute(
                """
                INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
                VALUES (?, ?, ?, ?, 1, datetime('now'))
                ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE SET
                    spool_id = excluded.spool_id,
                    manual_lock = 1,
                    updated_at = datetime('now')
                """,
                (pr_id, aid, sid, sp_id),
            )
            if (aid, sid) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID):
                await conn.execute(
                    "UPDATE printers SET mounted_spool_id = ?, updated_at = datetime('now') WHERE id = ?",
                    (sp_id, pr_id),
                )
            await conn.commit()
    finally:
        await conn.close()

    if payload.assign_slot:
        sess_v = getattr(hub, "_active_session", None)
        if (
            sess_v is not None
            and not getattr(sess_v, "finalized", True)
            and int(getattr(sess_v, "printer_id", 0) or 0) == int(pr_id)
            and str(hub.state.get("gcode_state") or "").upper() in ("RUNNING", "PAUSE")
        ):
            try:
                sess_v.assign_log.append((int(hub.state.get("current_layer") or 0), (aid, sid), sp_id))
            except (TypeError, ValueError, AttributeError):
                pass
        await hub.reload_active_printer_meta()

    sp_brand = str(sp["brand"] or "")
    sp_mat = str(sp["material"] or "PLA")
    sp_sub = str(sp["subtype"] or "")
    tray_type = normalize_bambu_tray_type(sp_mat, sp_sub)
    tray_idx = resolve_bambu_tray_info_idx(
        brand=sp_brand,
        material=sp_mat,
        subtype=sp_sub,
        existing_idx=str(sp["tray_info_idx"] or "") if "tray_info_idx" in sp.keys() else "",
    )
    rgba = str(sp["rgba"] or "FFFFFFFF").strip().lstrip("#").upper()
    if len(rgba) == 6:
        rgba += "FF"
    elif len(rgba) != 8:
        rgba = "FFFFFFFF"

    t_min, t_max = default_nozzle_temps_for_material(
        sp_mat,
        t_min=sp["nozzle_temp_min"],
        t_max=sp["nozzle_temp_max"],
        t_opt=sp["nozzle_temp"],
    )
    k_val = payload.k_value if payload.k_value is not None else sp["pa_k"]
    bed_t = sp["bed_temp"] if "bed_temp" in sp.keys() else None
    noz_t = sp["nozzle_temp"] or int((t_min + t_max) / 2)
    mvs = sp["max_volumetric_speed"] if "max_volumetric_speed" in sp.keys() else None

    live_tray = _find_live_ams_tray(aid, sid)
    rfid_locked = _tray_is_rfid_locked(live_tray) and aid < 254
    slot_label = format_slot_label(aid, sid, ams_type)

    profile = {
        "spool_id": int(sp["id"]),
        "brand": sp_brand,
        "material": sp_mat,
        "subtype": sp_sub,
        "color_name": str(sp["color_name"] or ""),
        "tray_type": tray_type,
        "tray_info_idx": tray_idx,
        "tray_color": rgba,
        "nozzle_temp_min": t_min,
        "nozzle_temp_max": t_max,
        "nozzle_temp": int(noz_t),
        "bed_temp": int(bed_t) if bed_t else None,
        "k_value": round(float(k_val), 4) if (payload.send_k_factor and k_val is not None) else None,
    }

    cloud_safe = hub.is_mqtt_write_restricted()
    unlock_state = None
    if cloud_safe:
        sent_filament = False
        sent_k = False
    elif payload.ams_lite_unlock and rfid_locked and aid < 254:
        unlock_state = await hub.arm_ams_lite_unlock_watch(
            ams_id=aid,
            slot_id=sid,
            target_profile=profile,
            mode="virtual_rfid",
        )
        sent_filament = bool(unlock_state.get("sent"))
        sent_k = bool(unlock_state.get("k_sent"))
    else:
        sent_filament = await hub.send_ams_filament_setting(
            ams_id=aid,
            tray_id=sid,
            tray_info_idx=tray_idx,
            tray_color_rgba=rgba,
            nozzle_temp_min=t_min,
            nozzle_temp_max=t_max,
            tray_type=tray_type,
        )
        sent_k = False
        if payload.send_k_factor and k_val is not None:
            sent_k = await hub.send_extrusion_cali_set(
                ams_id=aid,
                slot_id=sid,
                k_value=float(k_val),
                bed_temp=int(bed_t) if bed_t else None,
                nozzle_temp=int(noz_t),
                max_volumetric_speed=float(mvs) if mvs else None,
            )

    warning = None
    if cloud_safe:
        warning = (
            f"Cloud-Safe mode: spool assigned to {slot_label} in SpoolPilot (manual lock). "
            f"Bambu firmware blocks unsigned MQTT Virtual RFID writes — set {tray_type} #{rgba[:6]} on the printer screen or Bambu Handy if needed (zero error popups)."
        )
    elif rfid_locked and not payload.ams_lite_unlock:
        warning = (
            f"Slot {slot_label} currently has a Bambu RFID tag locked in {'AMS Lite' if 'lite' in ams_type else 'AMS'}. "
            "Use 'AMS Lite Unlock' (pull filament 3 cm & reinsert while RFID read is OFF) to overwrite it."
        )
    elif not sent_filament:
        warning = "Printer is offline on LAN MQTT — spool was assigned in SpoolPilot; reconnect LAN MQTT to push Virtual RFID."

    await hub.broadcast("refresh")
    return {
        "ok": True,
        "slot_label": slot_label,
        "sent_filament": bool(sent_filament),
        "sent_k_factor": bool(sent_k),
        "rfid_locked": bool(rfid_locked),
        "mqtt_write_blocked": bool(cloud_safe),
        "cloud_safe_applied": bool(cloud_safe),
        "unlock_state": unlock_state,
        "warning": warning,
        "profile": profile,
    }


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


def _build_bambu_profile_from_tray_or_spool(
    tray: dict[str, Any] | None,
    spool_row: Any | None,
    fallback_color: str = "FFFFFFFF",
) -> dict[str, Any]:
    from .ams_swap import (
        default_nozzle_temps_for_material,
        normalize_bambu_tray_type,
        resolve_bambu_tray_info_idx,
    )

    raw_type = str(
        (tray or {}).get("tray_type")
        or (spool_row["material"] if spool_row is not None else "PLA")
        or "PLA"
    ).strip()
    sp_sub = str(spool_row["subtype"] or "") if spool_row is not None else ""
    t_type = normalize_bambu_tray_type(raw_type, sp_sub)
    t_col = str(
        (tray or {}).get("tray_color")
        or (tray or {}).get("rgba")
        or (spool_row["rgba"] if spool_row is not None else fallback_color)
        or fallback_color
    ).strip().lstrip("#").upper()
    if len(t_col) == 6:
        t_col += "FF"
    elif len(t_col) != 8:
        t_col = fallback_color
    t_idx = str((tray or {}).get("tray_info_idx") or "").strip()
    if not t_idx:
        t_idx = resolve_bambu_tray_info_idx(
            brand=str(spool_row["brand"] or "") if spool_row is not None else "",
            material=raw_type,
            subtype=sp_sub,
            existing_idx=(
                str(spool_row["tray_info_idx"] or "")
                if (spool_row is not None and "tray_info_idx" in spool_row.keys())
                else ""
            ),
        )
    t_min, t_max = default_nozzle_temps_for_material(
        raw_type,
        t_min=(tray or {}).get("nozzle_temp_min") or (spool_row["nozzle_temp_min"] if spool_row is not None else None),
        t_max=(tray or {}).get("nozzle_temp_max") or (spool_row["nozzle_temp_max"] if spool_row is not None else None),
        t_opt=(spool_row["nozzle_temp"] if spool_row is not None else None),
    )
    k_val = None
    if spool_row is not None and spool_row["pa_k"] is not None:
        k_val = round(float(spool_row["pa_k"]), 4)
    elif isinstance(tray, dict) and tray.get("k") is not None:
        try:
            k_val = round(float(tray["k"]), 4)
        except (TypeError, ValueError):
            k_val = None
    return {
        "tray_type": t_type,
        "tray_info_idx": t_idx,
        "tray_color": t_col,
        "nozzle_temp_min": int(t_min),
        "nozzle_temp_max": int(t_max),
        "nozzle_temp": int(spool_row["nozzle_temp"]) if (spool_row is not None and spool_row["nozzle_temp"]) else int((t_min + t_max) / 2),
        "bed_temp": int(spool_row["bed_temp"]) if (spool_row is not None and "bed_temp" in spool_row.keys() and spool_row["bed_temp"]) else None,
        "max_volumetric_speed": (
            float(spool_row["max_volumetric_speed"])
            if (spool_row is not None and "max_volumetric_speed" in spool_row.keys() and spool_row["max_volumetric_speed"])
            else None
        ),
        "k_value": k_val,
    }


@app.get("/api/ams/lite-status")
async def api_ams_lite_status():
    """Live per-slot RFID lock diagnostic for AMS / AMS Lite + backup groups + dryer feeds + unlock watcher & spoof state."""
    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else hub.state.get("printer_id")
        ams_type = str(pr["ams_type"] or "ams_lite").lower() if pr else "ams_lite"
        model = str(pr["model"] or "A1") if pr else "A1"
        ams_count = max(1, min(4, int(pr["ams_count"] or 1))) if pr else 1
        raw_spoof = await get_setting(conn, "ams_refill_spoof_state", "")
        ov_all = await _load_ams_slot_overrides(conn)
        hub.set_slot_overrides(ov_all)
    finally:
        await conn.close()

    spoof_obj = None
    if raw_spoof:
        try:
            parsed = json.loads(raw_spoof)
            if isinstance(parsed, dict) and parsed.get("active"):
                spoof_obj = parsed
        except Exception:
            spoof_obj = None

    slots: list[dict[str, Any]] = []
    dryer_feeds: list[dict[str, Any]] = []
    for aid in range(ams_count):
        for s_idx in range(4):
            tr = _find_live_ams_tray(aid, s_idx) or {}
            is_rfid = _tray_is_rfid_locked(tr)
            present = bool(tr.get("present"))
            lbl = f"{chr(ord('A') + aid)}{s_idx + 1}"
            ov_key = f"{int(pr_id)}:{aid}:{s_idx}" if pr_id is not None else ""
            raw_ov = ov_all.get(ov_key) if ov_key else None
            df_entry = None
            if isinstance(raw_ov, dict) and str(raw_ov.get("mode") or "").lower() == "dryer_feed":
                df_entry = {
                    **raw_ov,
                    "ams_id": aid,
                    "slot_id": s_idx,
                    "slot_label": lbl,
                    "rfid_drift": bool(is_rfid),
                }
                dryer_feeds.append(df_entry)
            slots.append(
                {
                    "ams_id": aid,
                    "slot_id": s_idx,
                    "label": lbl,
                    "present": present,
                    "is_rfid": is_rfid,
                    "editable_via_mqtt": (not is_rfid),
                    "tray_type": str(tr.get("tray_type") or ""),
                    "tray_info_idx": str(tr.get("tray_info_idx") or ""),
                    "hex": str(tr.get("hex") or "#1e293b"),
                    "k": tr.get("k"),
                    "nozzle_temp_min": tr.get("nozzle_temp_min"),
                    "nozzle_temp_max": tr.get("nozzle_temp_max"),
                    "dryer_feed": df_entry,
                }
            )

    return {
        "ok": True,
        "printer_model": model,
        "ams_type": ams_type,
        "ams_count": ams_count,
        "is_ams_lite": "lite" in ams_type,
        "online": bool(
            hub.state.get("printer_online")
            or hub.state.get("connected")
            or hub.state.get("lan_connected")
            or hub.state.get("cloud_mqtt_connected")
        ),
        "ams_backup_groups": hub.state.get("ams_backup_groups") or [],
        "ams_auto_switch": hub.state.get("ams_auto_switch"),
        "ams_rfid_insert_read": hub.state.get("ams_rfid_insert_read"),
        "ams_rfid_startup_read": hub.state.get("ams_rfid_startup_read"),
        "dryer_feeds": dryer_feeds,
        "slots": slots,
        "unlock_watch": hub.state.get("ams_lite_unlock"),
        "spoof": spoof_obj,
    }


class AmsFilamentBackupToggleRequest(BaseModel):
    enabled: bool = True


class SmartAutoRefillRequest(BaseModel):
    source_ams_id: int = Field(0, ge=0, le=3)
    source_slot_id: int = Field(0, ge=0, le=3)
    backup_ams_id: int = Field(0, ge=0, le=3)
    backup_slot_id: int = Field(1, ge=0, le=3)
    auto_restore_on_finish: bool = True


class DryerFeedEnableRequest(BaseModel):
    ams_id: int = Field(0, ge=0, le=3)
    slot_id: int = Field(0, ge=0, le=3)
    spool_id: int
    dryer_label: str = Field(default="", max_length=80)
    send_k_factor: bool = True
    suppress_rfid: bool = True
    cloud_safe_only: bool = False


class DryerFeedDisableRequest(BaseModel):
    ams_id: int = Field(0, ge=0, le=3)
    slot_id: int = Field(0, ge=0, le=3)
    restore_parked_spool: bool = True
    rescan_rfid: bool = True


@app.post("/api/ams/filament-backup-toggle")
async def api_ams_filament_backup_toggle(payload: AmsFilamentBackupToggleRequest):
    """Toggle Bambu firmware `print_option.auto_switch_filament` (AMS Filament Backup) via LAN MQTT."""
    cloud_safe = hub.is_mqtt_write_restricted()
    sent = False if cloud_safe else await hub.send_print_option(auto_switch_filament=bool(payload.enabled))
    await hub.broadcast("state")
    return {
        "ok": True,
        "enabled": bool(payload.enabled),
        "sent": bool(sent),
        "mqtt_write_blocked": bool(cloud_safe),
        "ams_auto_switch": hub.state.get("ams_auto_switch"),
    }


@app.post("/api/ams/smart-auto-refill")
async def api_ams_smart_auto_refill(payload: SmartAutoRefillRequest):
    """Easiest 1-Click 0 g AMS Auto-Refill Any-Color + RFID Solver (zero physical spool swapping!).
    Automatically picks the zero-touch direction:
      0. `cloud_safe_guided`: Bambu Authorization Control is active -> sends ZERO blocked MQTT packets
         (zero HMS_0500_0500_0001_0007 popups!), tracks live `filam_bak` + `tray_log` gram-splitting,
         and returns the exact 2-tap profile recipe for Bambu Handy / Printer Screen (or Spool-Finisher 3MF -> Bambu Connect).
      1. `instant_backup_clone`: Backup is editable (non-RFID) -> clones Source's exact profile onto Backup via MQTT.
      2. `instant_source_clone`: Backup is Bambu RFID, Source is editable -> clones Backup's exact RFID profile onto Source!
      3. `rfid_tip_unlock`: BOTH Source and Backup have Bambu RFID in RAM -> turns off `tray_read_option` and arms
         live re-insert watcher on Backup (pull filament tip 3 cm out & push back in — 2 seconds, zero spool swapping!).
    Always enables firmware `auto_switch_filament: true` (when writes allowed) and auto-restores the masked slot when the print finishes."""
    src_aid = int(payload.source_ams_id)
    src_sid = int(payload.source_slot_id)
    bak_aid = int(payload.backup_ams_id)
    bak_sid = int(payload.backup_slot_id)
    if src_aid == bak_aid and src_sid == bak_sid:
        raise HTTPException(status_code=400, detail="Source slot and backup slot must be different.")

    src_tray = _find_live_ams_tray(src_aid, src_sid)
    bak_tray = _find_live_ams_tray(bak_aid, bak_sid)
    src_rfid = _tray_is_rfid_locked(src_tray)
    bak_rfid = _tray_is_rfid_locked(bak_tray)

    src_lbl = f"{chr(ord('A') + src_aid)}{src_sid + 1}"
    bak_lbl = f"{chr(ord('A') + bak_aid)}{bak_sid + 1}"
    cloud_safe = hub.is_mqtt_write_restricted()

    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else (hub.state.get("printer_id") or 1)

        async def _slot_spool(aid: int, sid: int):
            c = await conn.execute(
                """
                SELECT s.* FROM slot_assignments sa
                JOIN spools s ON s.id = sa.spool_id
                WHERE sa.printer_id = ? AND sa.ams_id = ? AND sa.slot_id = ?
                LIMIT 1
                """,
                (pr_id, aid, sid),
            )
            return await c.fetchone()

        src_sp = await _slot_spool(src_aid, src_sid)
        bak_sp = await _slot_spool(bak_aid, bak_sid)

        src_prof = _build_bambu_profile_from_tray_or_spool(src_tray, src_sp, fallback_color="FFFFFFFF")
        bak_prof = _build_bambu_profile_from_tray_or_spool(bak_tray, bak_sp, fallback_color="3B82F6FF")

        sent_backup_toggle = False
        sent_filament = False
        unlock_state = None
        requires_tip_reinsert = False
        manual_steps_pl: list[str] = []
        manual_steps_en: list[str] = []

        if cloud_safe:
            strategy = "cloud_safe_guided"
            if not bak_rfid:
                spoofed_side = "backup"
                spoof_aid, spoof_sid, spoof_lbl = bak_aid, bak_sid, bak_lbl
                target_prof = src_prof
                orig_prof = bak_prof
            elif not src_rfid:
                spoofed_side = "source"
                spoof_aid, spoof_sid, spoof_lbl = src_aid, src_sid, src_lbl
                target_prof = bak_prof
                orig_prof = src_prof
            else:
                spoofed_side = "backup"
                spoof_aid, spoof_sid, spoof_lbl = bak_aid, bak_sid, bak_lbl
                target_prof = src_prof
                orig_prof = bak_prof
            rfid_disabled = False
            hex_c = "#" + str(target_prof["tray_color"])[:6]
            manual_steps_pl = [
                f"1) W Bambu Handy / na ekranie drukarki ustaw na slocie {spoof_lbl}: {target_prof['tray_type']} {hex_c} (identyczny z drugim slotem).",
                "2) Włącz 'AMS Filament Backup' w ustawieniach AMS w Bambu Handy — SpoolPilot automatycznie wykryje grupę filam_bak i precyzyjnie podzieli zużycie gramów między obie szpule.",
                "💡 Jeśli obie szpule mają chip RFID Bambu: użyj powyżej Spool-Finisher .gcode.3mf → 'Otwórz w Bambu Connect' (działa w 100% na zablokowanym firmware bez ruszania szpul!).",
            ]
            manual_steps_en = [
                f"1) In Bambu Handy / on the printer screen, set slot {spoof_lbl} to: {target_prof['tray_type']} {hex_c} (matching the paired slot).",
                "2) Turn ON 'AMS Filament Backup' in Bambu Handy — SpoolPilot automatically confirms the live filam_bak group and splits exact grams across both spools.",
                "💡 If both spools have Bambu RFID tags: use Spool-Finisher .gcode.3mf above → 'Open in Bambu Connect' (works 100% on locked firmware with zero spool swapping!).",
            ]
        else:
            sent_backup_toggle = await hub.send_print_option(auto_switch_filament=True)
            if not bak_rfid:
                # Strategy 1: Backup slot is editable -> clone Source profile straight onto Backup (0 physical touch!)
                strategy = "instant_backup_clone"
                spoofed_side = "backup"
                spoof_aid, spoof_sid, spoof_lbl = bak_aid, bak_sid, bak_lbl
                target_prof = src_prof
                orig_prof = bak_prof
                rfid_disabled = False
                sent_filament = await hub.send_ams_filament_setting(
                    ams_id=spoof_aid,
                    tray_id=spoof_sid,
                    tray_info_idx=target_prof["tray_info_idx"],
                    tray_color_rgba=target_prof["tray_color"],
                    nozzle_temp_min=target_prof["nozzle_temp_min"],
                    nozzle_temp_max=target_prof["nozzle_temp_max"],
                    tray_type=target_prof["tray_type"],
                )
            elif not src_rfid:
                # Strategy 2: Backup is Bambu RFID, Source is editable -> clone Backup's RFID profile onto Source (0 physical touch!)
                strategy = "instant_source_clone"
                spoofed_side = "source"
                spoof_aid, spoof_sid, spoof_lbl = src_aid, src_sid, src_lbl
                target_prof = bak_prof
                orig_prof = src_prof
                rfid_disabled = False
                sent_filament = await hub.send_ams_filament_setting(
                    ams_id=spoof_aid,
                    tray_id=spoof_sid,
                    tray_info_idx=target_prof["tray_info_idx"],
                    tray_color_rgba=target_prof["tray_color"],
                    nozzle_temp_min=target_prof["nozzle_temp_min"],
                    nozzle_temp_max=target_prof["nozzle_temp_max"],
                    tray_type=target_prof["tray_type"],
                )
            else:
                # Strategy 3: BOTH slots hold Bambu RFID tags in RAM -> disable RFID auto-read + live 3 cm tip reinsert watcher!
                strategy = "rfid_tip_unlock"
                spoofed_side = "backup"
                spoof_aid, spoof_sid, spoof_lbl = bak_aid, bak_sid, bak_lbl
                target_prof = src_prof
                orig_prof = bak_prof
                rfid_disabled = True
                requires_tip_reinsert = True
                unlock_state = await hub.arm_ams_lite_unlock_watch(
                    ams_id=spoof_aid,
                    slot_id=spoof_sid,
                    target_profile=target_prof,
                    mode="auto_refill",
                )
                sent_filament = bool(unlock_state.get("sent"))

        spoof_record = {
            "active": True,
            "printer_id": pr_id,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "strategy": strategy,
            "cloud_safe": bool(cloud_safe),
            "auto_restore_on_finish": bool(payload.auto_restore_on_finish),
            "source_ams_id": src_aid,
            "source_slot_id": src_sid,
            "backup_ams_id": bak_aid,
            "backup_slot_id": bak_sid,
            "source_label": src_lbl,
            "backup_label": bak_lbl,
            "spoofed_side": spoofed_side,
            "spoofed_ams_id": spoof_aid,
            "spoofed_slot_id": spoof_sid,
            "spoofed_label": spoof_lbl,
            "spoofed_type": target_prof["tray_type"],
            "spoofed_color": target_prof["tray_color"],
            "spoofed_tray_info_idx": target_prof["tray_info_idx"],
            "spoofed_nozzle_temp_min": target_prof["nozzle_temp_min"],
            "spoofed_nozzle_temp_max": target_prof["nozzle_temp_max"],
            "orig_type": orig_prof["tray_type"],
            "orig_color": orig_prof["tray_color"],
            "orig_tray_info_idx": orig_prof["tray_info_idx"],
            "orig_nozzle_temp_min": orig_prof["nozzle_temp_min"],
            "orig_nozzle_temp_max": orig_prof["nozzle_temp_max"],
            "rfid_disabled": rfid_disabled,
            "ams_lite_unlock": (strategy == "rfid_tip_unlock"),
        }
        await set_setting(conn, "ams_refill_spoof_state", json.dumps(spoof_record, ensure_ascii=False))
        await conn.commit()
    finally:
        await conn.close()

    await hub.broadcast("refresh")
    return {
        "ok": True,
        "strategy": strategy,
        "cloud_safe_applied": bool(cloud_safe),
        "mqtt_write_blocked": bool(cloud_safe),
        "spoofed_side": spoofed_side,
        "spoofed_label": spoof_lbl,
        "source_rfid": bool(src_rfid),
        "backup_rfid": bool(bak_rfid),
        "requires_tip_reinsert": bool(requires_tip_reinsert),
        "sent_backup_toggle": bool(sent_backup_toggle),
        "sent_filament": bool(sent_filament),
        "firmware_group_confirmed": hub.is_pair_in_backup_group(src_aid, src_sid, bak_aid, bak_sid),
        "manual_steps_pl": manual_steps_pl,
        "manual_steps_en": manual_steps_en,
        "unlock_state": unlock_state,
        "spoof": spoof_record,
    }


@app.get("/api/ams/dryer-feed")
async def api_ams_dryer_feed_status():
    """List active AMS Dryer Feed Bypass overrides for the active printer + eligible spools (dryer spools first)."""
    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else (hub.state.get("printer_id") or 1)
        ams_type = str(pr["ams_type"] or "ams_lite").lower() if pr else "ams_lite"
        ov_all = await _load_ams_slot_overrides(conn)
        hub.set_slot_overrides(ov_all)

        cur_sp = await conn.execute(
            """
            SELECT id, brand, material, subtype, color_name, rgba, label_weight, weight_used, pa_k, notes,
                   drying_until, drying_target_temp, nozzle_temp, nozzle_temp_min, nozzle_temp_max, bed_temp
            FROM spools
            WHERE archived = 0
            ORDER BY id DESC
            """
        )
        sp_rows = await cur_sp.fetchall()
    finally:
        await conn.close()

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    sp_by_id: dict[int, dict[str, Any]] = {}
    eligible: list[dict[str, Any]] = []
    for r in sp_rows:
        sid = int(r["id"])
        notes_txt = str(r["notes"] or "")
        notes_low = notes_txt.lower()
        dry_until = str(r["drying_until"] or "").strip()
        is_actively_drying = bool(dry_until and dry_until.replace("T", " ")[:19] >= now_iso)
        in_dryer = is_actively_drying or any(k in notes_low for k in ("dryer", "susz", "sunlu", "creality", "polydryer", "eibos", "fixdry", "space pi"))
        rem_g = max(0.0, float(r["label_weight"] or 1000.0) - float(r["weight_used"] or 0.0))
        item = {
            "id": sid,
            "brand": str(r["brand"] or ""),
            "material": str(r["material"] or "PLA"),
            "subtype": str(r["subtype"] or ""),
            "color_name": str(r["color_name"] or ""),
            "rgba": str(r["rgba"] or "FFFFFFFF"),
            "hex": "#" + str(r["rgba"] or "FFFFFFFF").lstrip("#")[:6],
            "remaining_g": round(rem_g, 1),
            "pa_k": float(r["pa_k"]) if r["pa_k"] is not None else None,
            "notes": notes_txt,
            "drying_target_temp": r["drying_target_temp"],
            "in_dryer": in_dryer,
        }
        sp_by_id[sid] = item
        eligible.append(item)

    eligible.sort(key=lambda x: (0 if x["in_dryer"] else 1, -x["remaining_g"], x["id"]))

    prefix = f"{pr_id}:"
    active_bypasses: list[dict[str, Any]] = []
    for k, rec in ov_all.items():
        if not k.startswith(prefix) or str(rec.get("mode") or "").lower() != "dryer_feed":
            continue
        parts = k.split(":")
        if len(parts) != 3:
            continue
        aid, slot_id = int(parts[1]), int(parts[2])
        tr = _find_live_ams_tray(aid, slot_id) or {}
        d_sid = rec.get("dryer_spool_id")
        p_sid = rec.get("parked_spool_id")
        active_bypasses.append(
            {
                **rec,
                "ams_id": aid,
                "slot_id": slot_id,
                "slot_label": format_slot_label(aid, slot_id, ams_type),
                "rfid_drift": _tray_is_rfid_locked(tr),
                "dryer_spool": sp_by_id.get(int(d_sid)) if d_sid is not None else None,
                "parked_spool": sp_by_id.get(int(p_sid)) if p_sid is not None else None,
            }
        )

    return {
        "ok": True,
        "printer_id": pr_id,
        "mqtt_capabilities": hub.get_mqtt_capabilities(),
        "active_bypasses": active_bypasses,
        "eligible_spools": eligible,
    }


@app.post("/api/ams/dryer-feed/enable")
async def api_ams_dryer_feed_enable(payload: DryerFeedEnableRequest):
    """Enable AMS Dryer Feed / External Feeder Bypass on an AMS / AMS Lite inlet slot.
    Allows feeding filament directly from an external dryer into an AMS inlet whose physical holder holds
    a completely different spool (even Bambu RFID!):
      - Remembers the parked hub spool so 1-click Restore brings it right back afterward.
      - Reassigns the slot in SpoolPilot to the dryer spool (`manual_lock=1`) so live gram tracking,
        print finalization deduction, Pre-Flight, Slicer Sync, Stream Deck, and Android all charge the dryer spool!
      - Blocks `_sync_rfid_slot` from letting the parked spool's RFID overwrite the slot.
      - On LAN Developer Mode / pre-lock firmware: suppresses AMS auto-RFID read and pushes the dryer spool's
        Virtual RFID + K-factor via MQTT (or arms the live 3 cm re-insert watcher if RFID is cached).
      - On locked Cloud-mode firmware (Cloud-Safe): performs 100% of SpoolPilot software accounting with
        ZERO blocked MQTT writes and ZERO HMS_0500_0500_0001_0007 popups!"""
    aid = int(payload.ams_id)
    sid = int(payload.slot_id)
    dryer_sp_id = int(payload.spool_id)

    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else (hub.state.get("printer_id") or 1)
        ams_type = str(pr["ams_type"] or "ams_lite").lower() if pr else "ams_lite"

        cur_sp = await conn.execute("SELECT * FROM spools WHERE id = ? AND archived = 0", (dryer_sp_id,))
        dryer_sp = await cur_sp.fetchone()
        if not dryer_sp:
            raise HTTPException(status_code=404, detail="Dryer spool not found or archived.")

        ov_all = await _load_ams_slot_overrides(conn)
        ov_key = f"{pr_id}:{aid}:{sid}"
        existing_ov = ov_all.get(ov_key) if isinstance(ov_all.get(ov_key), dict) else None

        live_tray = _find_live_ams_tray(aid, sid) or {}
        rfid_locked = _tray_is_rfid_locked(live_tray)

        # Preserve original parked spool if this slot wasn't already bypassed
        if existing_ov and str(existing_ov.get("mode") or "").lower() == "dryer_feed":
            parked_spool_id = existing_ov.get("parked_spool_id")
            parked_spool_label = str(existing_ov.get("parked_spool_label") or "")
            parked_was_rfid = bool(existing_ov.get("parked_was_rfid"))
            parked_orig_profile = existing_ov.get("parked_orig_profile")
        else:
            cur_sa = await conn.execute(
                """
                SELECT sa.spool_id, s.* FROM slot_assignments sa
                JOIN spools s ON s.id = sa.spool_id
                WHERE sa.printer_id = ? AND sa.ams_id = ? AND sa.slot_id = ?
                LIMIT 1
                """,
                (pr_id, aid, sid),
            )
            prev_row = await cur_sa.fetchone()
            if prev_row and int(prev_row["spool_id"]) != dryer_sp_id:
                parked_spool_id = int(prev_row["spool_id"])
                parked_spool_label = f"{prev_row['brand'] or ''} {prev_row['material'] or ''} {prev_row['color_name'] or ''}".strip()
                parked_was_rfid = bool(rfid_locked or prev_row["tray_uuid"] or prev_row["tag_uid"])
                parked_orig_profile = _build_bambu_profile_from_tray_or_spool(live_tray, prev_row)
            else:
                parked_spool_id = None
                parked_spool_label = ""
                parked_was_rfid = bool(rfid_locked)
                parked_orig_profile = _build_bambu_profile_from_tray_or_spool(live_tray, None) if live_tray.get("present") else None

        # Assign dryer spool to this AMS inlet with manual_lock=1
        await _release_spool_from_other_slots(conn, dryer_sp_id, pr_id, aid, sid)
        await conn.execute(
            """
            INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
            VALUES (?, ?, ?, ?, 1, datetime('now'))
            ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE SET
                spool_id = excluded.spool_id,
                manual_lock = 1,
                updated_at = datetime('now')
            """,
            (pr_id, aid, sid, dryer_sp_id),
        )

        dryer_profile = _build_bambu_profile_from_tray_or_spool(None, dryer_sp)
        dryer_spool_label = f"{dryer_sp['brand'] or ''} {dryer_sp['material'] or ''} {dryer_sp['color_name'] or ''}".strip()
        slot_label = format_slot_label(aid, sid, ams_type)

        cloud_safe = bool(payload.cloud_safe_only or hub.is_mqtt_write_restricted())
        dry_temp_hint = f"Dryer {int(dryer_sp['drying_target_temp'])}°C" if (dryer_sp["drying_target_temp"]) else ""
        override_rec = {
            "mode": "dryer_feed",
            "printer_id": pr_id,
            "ams_id": aid,
            "slot_id": sid,
            "slot_label": slot_label,
            "dryer_spool_id": dryer_sp_id,
            "dryer_spool_label": dryer_spool_label,
            "dryer_label": str(payload.dryer_label or dry_temp_hint or "External Dryer").strip()[:80],
            "parked_spool_id": parked_spool_id,
            "parked_spool_label": parked_spool_label,
            "parked_was_rfid": parked_was_rfid,
            "parked_orig_profile": parked_orig_profile,
            "rfid_suppressed": bool(payload.suppress_rfid and not cloud_safe),
            "cloud_safe": bool(cloud_safe),
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        }
        ov_all[ov_key] = override_rec
        await _save_ams_slot_overrides(conn, ov_all)
        await conn.commit()
    finally:
        await conn.close()

    # If a print is active, record slot switch on the active session so grams split cleanly
    sess_a = getattr(hub, "_active_session", None)
    if (
        sess_a is not None
        and not getattr(sess_a, "finalized", True)
        and int(getattr(sess_a, "printer_id", 0) or 0) == int(pr_id)
        and str(hub.state.get("gcode_state") or "").upper() in ("RUNNING", "PAUSE")
    ):
        try:
            sess_a.assign_log.append((int(hub.state.get("current_layer") or 0), (aid, sid), dryer_sp_id))
        except (TypeError, ValueError, AttributeError):
            pass
    await hub.reload_active_printer_meta()

    unlock_state = None
    sent_filament = False
    sent_k = False
    rfid_disabled = False
    manual_printer_hint_pl = ""
    manual_printer_hint_en = ""

    if cloud_safe:
        # Cloud-Safe software mode: 100% of SpoolPilot accounting, RFID overwrite protection, gram tracking,
        # Pre-Flight, Slicer Sync & 1-click Restore are active with ZERO blocked MQTT writes!
        hex_c = "#" + str(dryer_profile["tray_color"])[:6]
        manual_printer_hint_pl = (
            f"Tryb Cloud-Safe aktywny na {slot_label}: zaparkowana szpula zapamiętana, blokada RFID SpoolPilot włączona, "
            f"gramy liczone z suszarki ({dryer_spool_label}). Jeśli drukujesz inny materiał niż na uchwycie, "
            f"wybierz {dryer_profile['tray_type']} ({hex_c}) na slocie {slot_label} w Bambu Studio / Bambu Handy."
        )
        manual_printer_hint_en = (
            f"Cloud-Safe mode active on {slot_label}: parked hub spool remembered, SpoolPilot RFID overwrite lock ON, "
            f"grams deducted from dryer ({dryer_spool_label}). If material differs from the parked spool, "
            f"select {dryer_profile['tray_type']} ({hex_c}) for {slot_label} in Bambu Studio / Bambu Handy."
        )
    elif rfid_locked and payload.suppress_rfid:
        unlock_state = await hub.arm_ams_lite_unlock_watch(
            ams_id=aid,
            slot_id=sid,
            target_profile=dryer_profile,
            mode="dryer_feed",
        )
        rfid_disabled = bool(unlock_state.get("rfid_disabled"))
        sent_filament = bool(unlock_state.get("sent"))
        sent_k = bool(unlock_state.get("k_sent"))
    else:
        if payload.suppress_rfid:
            rfid_disabled = await hub.send_ams_user_setting(
                ams_id=aid,
                tray_read_option=False,
                startup_read_option=False,
            )
        sent_filament = await hub.send_ams_filament_setting(
            ams_id=aid,
            tray_id=sid,
            tray_info_idx=dryer_profile["tray_info_idx"],
            tray_color_rgba=dryer_profile["tray_color"],
            nozzle_temp_min=dryer_profile["nozzle_temp_min"],
            nozzle_temp_max=dryer_profile["nozzle_temp_max"],
            tray_type=dryer_profile["tray_type"],
        )
        if payload.send_k_factor and dryer_profile.get("k_value") is not None:
            sent_k = await hub.send_extrusion_cali_set(
                ams_id=aid,
                slot_id=sid,
                k_value=float(dryer_profile["k_value"]),
                bed_temp=dryer_profile.get("bed_temp"),
                nozzle_temp=dryer_profile.get("nozzle_temp"),
                max_volumetric_speed=dryer_profile.get("max_volumetric_speed"),
            )

    await hub.broadcast("refresh")
    return {
        "ok": True,
        "slot_label": slot_label,
        "rfid_locked": bool(rfid_locked),
        "cloud_safe_applied": bool(cloud_safe),
        "mqtt_write_blocked": bool(hub.is_mqtt_write_restricted()),
        "requires_tip_reinsert": bool((not cloud_safe) and rfid_locked and payload.suppress_rfid and unlock_state and unlock_state.get("status") != "completed"),
        "rfid_disabled": bool(rfid_disabled),
        "sent_filament": bool(sent_filament),
        "sent_k_factor": bool(sent_k),
        "manual_printer_hint_pl": manual_printer_hint_pl,
        "manual_printer_hint_en": manual_printer_hint_en,
        "unlock_state": unlock_state,
        "override": override_rec,
        "profile": dryer_profile,
    }


@app.post("/api/ams/dryer-feed/disable")
async def api_ams_dryer_feed_disable(payload: DryerFeedDisableRequest):
    """Disable AMS Dryer Feed Bypass on `(ams_id, slot_id)`, restore the parked hub spool in SpoolPilot
    and on the printer, and re-enable AMS automatic RFID reading (if no other bypass remains on that AMS unit)."""
    aid = int(payload.ams_id)
    sid = int(payload.slot_id)

    conn = await get_db()
    restored_spool_id: int | None = None
    removed_ov: dict[str, Any] | None = None
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else (hub.state.get("printer_id") or 1)
        ams_type = str(pr["ams_type"] or "ams_lite").lower() if pr else "ams_lite"
        slot_label = format_slot_label(aid, sid, ams_type)

        ov_all = await _load_ams_slot_overrides(conn)
        ov_key = f"{pr_id}:{aid}:{sid}"
        removed_ov = ov_all.pop(ov_key, None)
        await _save_ams_slot_overrides(conn, ov_all)

        parked_id = removed_ov.get("parked_spool_id") if isinstance(removed_ov, dict) else None
        parked_was_rfid = bool(removed_ov.get("parked_was_rfid")) if isinstance(removed_ov, dict) else False

        if payload.restore_parked_spool and parked_id is not None:
            cur_p = await conn.execute("SELECT id FROM spools WHERE id = ? AND archived = 0", (int(parked_id),))
            if await cur_p.fetchone() is not None:
                await _release_spool_from_other_slots(conn, int(parked_id), pr_id, aid, sid)
                await conn.execute(
                    """
                    INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
                    VALUES (?, ?, ?, ?, ?, datetime('now'))
                    ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE SET
                        spool_id = excluded.spool_id,
                        manual_lock = excluded.manual_lock,
                        updated_at = datetime('now')
                    """,
                    (pr_id, aid, sid, int(parked_id), 0 if parked_was_rfid else 1),
                )
                restored_spool_id = int(parked_id)
            else:
                await conn.execute(
                    "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                    (pr_id, aid, sid),
                )
        else:
            await conn.execute(
                "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                (pr_id, aid, sid),
            )
        await conn.commit()
    finally:
        await conn.close()
    await hub.reload_active_printer_meta()

    # Clear pending dryer_feed unlock watch if targeting this slot
    watch = getattr(hub, "_ams_lite_unlock_watch", None)
    if isinstance(watch, dict) and int(watch.get("ams_id", -1)) == aid and int(watch.get("slot_id", -1)) == sid:
        hub._ams_lite_unlock_watch = None
        hub.state["ams_lite_unlock"] = None

    cloud_safe = bool(
        hub.is_mqtt_write_restricted()
        or (isinstance(removed_ov, dict) and bool(removed_ov.get("cloud_safe")))
    )
    sent_restore = False
    rfid_re_enabled = False
    rfid_rescanned = False

    if not cloud_safe:
        # Restore original profile to printer if recorded
        orig_prof = removed_ov.get("parked_orig_profile") if isinstance(removed_ov, dict) else None
        if isinstance(orig_prof, dict) and orig_prof.get("tray_type"):
            sent_restore = await hub.send_ams_filament_setting(
                ams_id=aid,
                tray_id=sid,
                tray_info_idx=str(orig_prof.get("tray_info_idx") or "GFL99"),
                tray_color_rgba=str(orig_prof.get("tray_color") or "FFFFFFFF"),
                nozzle_temp_min=int(orig_prof.get("nozzle_temp_min") or 190),
                nozzle_temp_max=int(orig_prof.get("nozzle_temp_max") or 230),
                tray_type=str(orig_prof.get("tray_type") or "PLA"),
            )

        # Re-enable automatic RFID read ONLY if no other slot on this AMS unit is still in Dryer Feed Bypass
        if not hub.has_any_bypass_on_ams(pr_id, aid):
            rfid_re_enabled = await hub.send_ams_user_setting(
                ams_id=aid,
                tray_read_option=True,
                startup_read_option=True,
            )
            if payload.rescan_rfid:
                rfid_rescanned = await hub.send_ams_get_rfid(aid, sid)

    # Clear cached RFID signature so fresh scan can match cleanly
    hub._last_rfid_sig.pop((aid, sid), None)
    await hub.broadcast("refresh")
    return {
        "ok": True,
        "slot_label": slot_label,
        "was_active": removed_ov is not None,
        "restored_spool_id": restored_spool_id,
        "cloud_safe_applied": bool(cloud_safe),
        "mqtt_write_blocked": bool(hub.is_mqtt_write_restricted()),
        "sent_restore_profile": bool(sent_restore),
        "rfid_re_enabled": bool(rfid_re_enabled),
        "rfid_rescanned": bool(rfid_rescanned),
    }


@app.post("/api/ams/lite-unlock")
async def api_ams_lite_unlock(payload: AmsLiteUnlockRequest):
    """AMS Lite Unlock & Live Auto-Bridge:
    1. Disables automatic RFID reading on AMS Lite (`tray_read_option=false`, `startup_read_option=false`).
    2. Builds target profile (cloning source slot for 0 g Auto-Refill Any Color, OR spool profile for Virtual RFID).
    3. If backup slot is already non-RFID / unlocked -> writes immediately via MQTT!
    4. If backup slot currently holds a Bambu RFID chip in RAM -> arms live watcher so the instant the user
       pulls filament 3 cm out of the backup feeder and pushes it back in, SpoolPilot auto-injects the profile!"""
    from .ams_swap import (
        default_nozzle_temps_for_material,
        normalize_bambu_tray_type,
        resolve_bambu_tray_info_idx,
    )

    mode = str(payload.mode or "auto_refill").lower().strip()
    if mode not in ("auto_refill", "virtual_rfid"):
        raise HTTPException(status_code=400, detail=f"Invalid mode: {mode!r}. Expected 'auto_refill' or 'virtual_rfid'.")
    if mode == "virtual_rfid" and payload.spool_id is None:
        raise HTTPException(status_code=400, detail="spool_id is required when mode is 'virtual_rfid'.")
    if mode == "auto_refill" and payload.source_ams_id == payload.backup_ams_id and payload.source_slot_id == payload.backup_slot_id:
        raise HTTPException(status_code=400, detail="Source slot and backup slot must be different.")
    if hub.is_mqtt_write_restricted():
        raise HTTPException(
            status_code=409,
            detail="Cloud-Safe mode is active — Bambu firmware blocks unsigned MQTT AMS writes. Use Smart Auto-Refill (Cloud-Safe) or Spool-Finisher 3MF instead.",
        )

    src_tray = _find_live_ams_tray(payload.source_ams_id, payload.source_slot_id)
    bak_tray = _find_live_ams_tray(payload.backup_ams_id, payload.backup_slot_id)

    conn = await get_db()
    try:
        pr = await _get_active_printer_row(conn)
        pr_id = int(pr["id"]) if pr else 1

        async def _slot_spool(aid: int, sid: int):
            c = await conn.execute(
                """
                SELECT s.* FROM slot_assignments sa
                JOIN spools s ON s.id = sa.spool_id
                WHERE sa.printer_id = ? AND sa.ams_id = ? AND sa.slot_id = ?
                LIMIT 1
                """,
                (pr_id, aid, sid),
            )
            return await c.fetchone()

        src_sp = await _slot_spool(payload.source_ams_id, payload.source_slot_id)
        bak_sp = await _slot_spool(payload.backup_ams_id, payload.backup_slot_id)

        if mode == "virtual_rfid" and payload.spool_id is not None:
            c_sp = await conn.execute("SELECT * FROM spools WHERE id = ?", (int(payload.spool_id),))
            v_sp = await c_sp.fetchone()
            if not v_sp:
                raise HTTPException(status_code=404, detail="Spool not found.")
            t_type = normalize_bambu_tray_type(str(v_sp["material"] or "PLA"), str(v_sp["subtype"] or ""))
            t_idx = resolve_bambu_tray_info_idx(str(v_sp["brand"] or ""), str(v_sp["material"] or "PLA"), str(v_sp["subtype"] or ""))
            t_col = str(v_sp["rgba"] or "FFFFFFFF").strip().lstrip("#").upper()
            if len(t_col) == 6:
                t_col += "FF"
            t_min, t_max = default_nozzle_temps_for_material(
                str(v_sp["material"] or "PLA"), v_sp["nozzle_temp_min"], v_sp["nozzle_temp_max"], v_sp["nozzle_temp"]
            )
            target_profile = {
                "tray_type": t_type,
                "tray_info_idx": t_idx,
                "tray_color": t_col,
                "nozzle_temp_min": t_min,
                "nozzle_temp_max": t_max,
                "k_value": float(v_sp["pa_k"]) if v_sp["pa_k"] is not None else None,
                "bed_temp": int(v_sp["bed_temp"]) if ("bed_temp" in v_sp.keys() and v_sp["bed_temp"]) else None,
                "nozzle_temp": int(v_sp["nozzle_temp"]) if v_sp["nozzle_temp"] else int((t_min + t_max) / 2),
            }
        else:
            # Clone depleting source slot's exact Bambu profile so native 0 g Auto-Refill matches 100%!
            src_type = str((src_tray or {}).get("tray_type") or (src_sp["material"] if src_sp else "PLA")).upper()
            src_col = str((src_tray or {}).get("tray_color") or (src_tray or {}).get("rgba") or (src_sp["rgba"] if src_sp else "FFFFFFFF")).lstrip("#").upper()
            if len(src_col) == 6:
                src_col += "FF"
            src_idx = str((src_tray or {}).get("tray_info_idx") or "")
            if not src_idx:
                src_idx = resolve_bambu_tray_info_idx(
                    str(src_sp["brand"] if src_sp else ""),
                    src_type,
                    str(src_sp["subtype"] if src_sp else ""),
                )
            src_tmin, src_tmax = default_nozzle_temps_for_material(
                src_type,
                t_min=(src_tray or {}).get("nozzle_temp_min") or (src_sp["nozzle_temp_min"] if src_sp else None),
                t_max=(src_tray or {}).get("nozzle_temp_max") or (src_sp["nozzle_temp_max"] if src_sp else None),
                t_opt=(src_sp["nozzle_temp"] if src_sp else None),
            )
            target_profile = {
                "tray_type": normalize_bambu_tray_type(src_type),
                "tray_info_idx": src_idx,
                "tray_color": src_col,
                "nozzle_temp_min": src_tmin,
                "nozzle_temp_max": src_tmax,
                "k_value": float(bak_sp["pa_k"]) if (bak_sp and bak_sp["pa_k"] is not None) else None,
            }

            # Persist original backup slot profile so 1-click Restore works after print
            orig_type = str((bak_tray or {}).get("tray_type") or (bak_sp["material"] if bak_sp else "PLA")).upper()
            orig_col = str((bak_tray or {}).get("tray_color") or (bak_tray or {}).get("rgba") or (bak_sp["rgba"] if bak_sp else "3B82F6FF")).lstrip("#").upper()
            if len(orig_col) == 6:
                orig_col += "FF"
            orig_idx = str((bak_tray or {}).get("tray_info_idx") or "GFL99")
            orig_tmin, orig_tmax = default_nozzle_temps_for_material(
                orig_type,
                t_min=(bak_tray or {}).get("nozzle_temp_min") or (bak_sp["nozzle_temp_min"] if bak_sp else None),
                t_max=(bak_tray or {}).get("nozzle_temp_max") or (bak_sp["nozzle_temp_max"] if bak_sp else None),
            )
            spoof_record = {
                "active": True,
                "printer_id": pr_id,
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                "source_ams_id": payload.source_ams_id,
                "source_slot_id": payload.source_slot_id,
                "backup_ams_id": payload.backup_ams_id,
                "backup_slot_id": payload.backup_slot_id,
                "source_label": f"{chr(ord('A') + payload.source_ams_id)}{payload.source_slot_id + 1}",
                "backup_label": f"{chr(ord('A') + payload.backup_ams_id)}{payload.backup_slot_id + 1}",
                "spoofed_side": "backup",
                "spoofed_ams_id": payload.backup_ams_id,
                "spoofed_slot_id": payload.backup_slot_id,
                "spoofed_label": f"{chr(ord('A') + payload.backup_ams_id)}{payload.backup_slot_id + 1}",
                "auto_restore_on_finish": True,
                "spoofed_type": target_profile["tray_type"],
                "spoofed_color": target_profile["tray_color"],
                "spoofed_tray_info_idx": target_profile["tray_info_idx"],
                "spoofed_nozzle_temp_min": target_profile["nozzle_temp_min"],
                "spoofed_nozzle_temp_max": target_profile["nozzle_temp_max"],
                "orig_type": orig_type,
                "orig_color": orig_col,
                "orig_tray_info_idx": orig_idx,
                "orig_nozzle_temp_min": orig_tmin,
                "orig_nozzle_temp_max": orig_tmax,
                "rfid_disabled": True,
                "ams_lite_unlock": True,
            }
            await set_setting(conn, "ams_refill_spoof_state", json.dumps(spoof_record, ensure_ascii=False))
            await conn.commit()
    finally:
        await conn.close()

    res = await hub.arm_ams_lite_unlock_watch(
        ams_id=int(payload.backup_ams_id),
        slot_id=int(payload.backup_slot_id),
        target_profile=target_profile,
        mode=mode,
    )
    return {"ok": True, **res}


@app.post("/api/ams/lite-restore-rfid")
async def api_ams_lite_restore_rfid(payload: AmsLiteRestoreRequest):
    """Re-enable AMS Lite automatic RFID reading (`tray_read_option=true`, `startup_read_option=true`),
    clear any active unlock watch, and optionally trigger `ams_get_rfid` on the target slot."""
    res = await hub.cancel_ams_lite_unlock_watch(
        restore_rfid=True,
        ams_id=int(payload.ams_id),
        slot_id=int(payload.slot_id) if (payload.rescan_rfid and payload.slot_id is not None) else None,
    )
    return res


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


@app.get("/docs/manual.pdf")
async def api_docs_manual_pdf(lang: str | None = None):
    """Serve the comprehensive PC/Windows SpoolPilot PDF manual inline (EN or PL)."""
    eff_lang = (lang or "").strip().lower()
    if not eff_lang:
        try:
            conn = await get_db()
            try:
                settings = await get_all_settings(conn)
                eff_lang = str(settings.get("language") or "en").strip().lower()
            finally:
                await conn.close()
        except Exception:
            eff_lang = "en"
    manual_path, fname = _resolve_manual_pdf(eff_lang)
    return FileResponse(
        path=str(manual_path),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{fname}"'},
    )


@app.get("/docs/manual_pl.pdf")
async def api_docs_manual_pdf_pl():
    """Serve the complete Polish PC/Windows SpoolPilot PDF manual inline."""
    manual_path, fname = _resolve_manual_pdf("pl")
    return FileResponse(
        path=str(manual_path),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{fname}"'},
    )


@app.get("/docs/manual_en.pdf")
async def api_docs_manual_pdf_en():
    """Serve the complete English PC/Windows SpoolPilot PDF manual inline."""
    manual_path, fname = _resolve_manual_pdf("en")
    return FileResponse(
        path=str(manual_path),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{fname}"'},
    )



