"""SpoolPilot API router: settings."""

from __future__ import annotations

from fastapi import APIRouter

from ..core import *  # noqa: F401, F403
from ..stock_rules import material_reserves
from .. import pi_server

router = APIRouter()


@router.get("/api/backup/download")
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


@router.get("/api/backups/overview")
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


@router.post("/api/backups/run")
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


@router.get("/api/backup/export-json")
async def export_portable_json_bundle(request: Request, lang: str = ""):
    """Exports a portable SpoolPilot `.json` bundle compatible with PC <-> Android Companion offline sync."""
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Local or paired access required.")
    bundle = await _build_mobile_standalone_bundle(port=_resolve_server_port(request), lang=lang, full_export=True)
    bundle["backup_version"] = _get_app_version()
    bundle["app_name"] = "SpoolPilot"
    bundle["printers"] = bundle.get("printers_list") or []
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    content = json.dumps(bundle, ensure_ascii=False, indent=2)
    return Response(
        content=content.encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="SpoolPilot_Backup_{ts}.json"',
                 "Cache-Control": "private, no-store"},
    )


def _restore_idle() -> bool:
    state = str(hub.state.get("gcode_state") or "").upper()
    return state not in ("RUNNING", "PREPARE", "PAUSE", "SLICING") and not hub.has_unsettled_prints()


async def _restore_blocked() -> bool:
    if not _restore_idle():
        return True
    # After a restart, the first report may still be in flight. Only live, locally
    # recorded feed timelines for configured printers can be resumed from disk.
    conn = await get_db()
    try:
        row = await conn.execute(
            "SELECT 1 FROM prints p JOIN printers pr ON pr.id = p.printer_id "
            "WHERE p.status IN ('printing','finalizing') AND p.grams_deducted = 0 "
            "AND p.active_feed_json IS NOT NULL LIMIT 1"
        )
        return await row.fetchone() is not None or not _restore_idle()
    finally:
        await conn.close()


async def _check_restore_idle() -> None:
    if await _restore_blocked():
        raise HTTPException(
            status_code=409,
            detail="A print is in progress. Restore the backup after the print has finished, so its filament usage is not written to the wrong record.",
        )


async def _refresh_after_restore() -> None:
    await hub.reload_active_printer_meta()
    await hub.refresh_prefs()
    await hub.force_reconnect()
    await hub.broadcast("refresh")


@router.post("/api/backup/preview-json")
@router.post("/api/backup/apply-json")
async def checked_json_restore(request: Request):
    """Separate routes keep a preview from ever triggering an import on older servers."""
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Local or paired access required.")
    preview = request.url.path.endswith("/preview-json")
    if not preview:
        await _check_restore_idle()
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="Expected application/json.")
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 256 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Backup payload exceeds 256 MB safety limit.")
        payload.extend(chunk)
    # Native Android HTTP only supports Bearer authentication, not custom headers.
    try:
        body = json.loads(payload)
        if not isinstance(body, dict) or not isinstance(body.get("bundle"), dict):
            raise ValueError
        raw = json.dumps(body["bundle"], ensure_ascii=False, allow_nan=False, sort_keys=True).encode()
    except (ValueError, RecursionError):
        raise HTTPException(status_code=400, detail="Invalid JSON backup.")
    revision = body.get("revision") if not preview else None
    del body, payload
    if not preview:
        if not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{64}", revision):
            raise HTTPException(status_code=409, detail="Preview the backup before restoring.")
        await _check_restore_idle()
    result = await restore_backup_from_bytes_or_path(
        raw_bytes=raw, filename="import.json", preview=preview, revision=revision, can_apply=_restore_idle,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=409 if result.get("stale") else 400, detail=result.get("error"))
    if not preview:
        await _refresh_after_restore()
    else:
        result["print_pending"] = await _restore_blocked()
    return result


@router.post("/api/backup/import")
@router.post("/api/backup/import-json")
@router.post("/api/backups/restore")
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
    if not force:
        await _check_restore_idle()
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
        known_paths = {b["path"].lower() for b in await asyncio.to_thread(list_existing_backups, settings)}
        allowed_roots = get_allowed_reveal_roots(settings)
        try:
            rp_str = str(cand.resolve()).lower()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid backup file path.")
        if rp_str not in known_paths and not is_path_within_allowed_roots(cand, allowed_roots):
            raise HTTPException(status_code=403, detail="Access denied: file is outside allowed SpoolPilot backup directories.")

    if not force:
        await _check_restore_idle()
    res = await restore_backup_from_bytes_or_path(
        raw_bytes=raw_bytes, filename=filename, source_path=source_path,
        can_apply=None if force else _restore_idle,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=409 if res.get("stale") else 400,
                            detail=res.get("error") or "Database import/restore failed.")

    await _refresh_after_restore()
    return res


@router.post("/api/system/reveal-path")
async def api_system_reveal_path(payload: RevealPathPayload, request: Request):
    _is_local_fn = getattr(sys.modules.get("backend.main"), "_is_local_request", _is_local_request)
    if not _is_local_fn(request):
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


@router.patch("/api/settings")
async def patch_settings(payload: dict[str, Any], request: Request):
    is_pair_auth = await _request_has_pair_auth(request)
    unpaired_ui_only_keys = {
        "language",
        "ui_theme",
        "ui_density",
        "ui_experience_mode",
        "temp_unit",
    }
    allowed = {
        "language",
        "auto_check_updates",
        "update_channel",
        "default_cost_per_kg",
        "energy_cost_per_kwh",
        "energy_night_tariff_enabled",
        "energy_night_rate_kwh",
        "energy_night_start",
        "energy_night_end",
        "machine_depreciation_pln_h",
        "printer_purchase_price_pln",
        "labor_rate_pln_h",
        "csv_delimiter",
        "bambu_cloud_region",
        "printer_avg_watts",
        "auto_finish_photo",
        "auto_clear_finished_after_cooldown",
        "blink_led_on_finish",
        "active_fan_until_bed_cooled",
        "prints_since_pei_wash",
        "low_spool_threshold_g",
        "material_reserves_g",
        "notify_low_spool",
        "notify_ams_humidity",
        "ams_humidity_alert_pct",
        "per_print_overhead_g",
        "dynamic_gcode_overhead",
        "m983_flow_cal_overhead_g",
        "track_manual_load_purge",
        "manual_load_purge_g",
        "use_density_correction",
        "per_material_calibration",
        "per_nozzle_calibration",
        "ams_change_waste_g",
        "waste_multiplier_pct",
        "auto_calibrate_waste_factor",
        "ams_tray_drift_enabled",
        "ams_tray_drift_json",
        "extra_reusable_spools",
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
        "ignore_ams_rfid",
        "cloud_baseline_task_id",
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
        "start_with_windows",
        "close_to_tray",
        "pei_wash_interval_prints",
        "maintenance_warn_before_hours",
        "default_spool_tare_g",
        "default_filament_diameter_mm",
        "auto_archive_empty_g",
        "temp_unit",
        "ui_theme",
        "ui_density",
        "ui_experience_mode",
        "debug_logging",
        "energy_g12_midday_enabled",
        "energy_g12_weekend_enabled",
        "voice_tts_enabled",
    }
    secret_non_empty_keys = {
        "thingiverse_api_token",
    }
    numeric_setting_bounds: dict[str, tuple[float, float, bool]] = {
        "default_cost_per_kg": (0.0, 100000.0, False),
        "energy_cost_per_kwh": (0.0, 1000.0, False),
        "energy_night_rate_kwh": (0.0, 1000.0, False),
        "machine_depreciation_pln_h": (0.0, 10000.0, False),
        "printer_purchase_price_pln": (0.0, 1000000.0, False),
        "labor_rate_pln_h": (0.0, 10000.0, False),
        "printer_avg_watts": (0.0, 50000.0, False),
        "low_spool_threshold_g": (0.0, 50000.0, False),
        "ams_humidity_alert_pct": (10.0, 95.0, True),
        "per_print_overhead_g": (0.0, 25.0, False),
        "m983_flow_cal_overhead_g": (0.0, 5.0, False),
        "manual_load_purge_g": (0.0, 10.0, False),
        "ams_change_waste_g": (0.0, 3.0, False),
        "waste_multiplier_pct": (0.0, 15.0, False),
        "bed_cooled_temp_c": (0.0, 200.0, False),
        "prints_since_pei_wash": (0.0, 100000.0, True),
        "extra_reusable_spools": (0.0, 99.0, True),
        "backup_interval_hours": (1.0, 8760.0, True),
        "backup_keep_count": (1.0, 1000.0, True),
        "reorder_lead_days": (0.0, 365.0, True),
        "cloud_sync_interval_sec": (5.0, 86400.0, True),
        "dry_days_pa_tpu": (0.0, 3650.0, True),
        "dry_days_petg_abs": (0.0, 3650.0, True),
        "dry_days_pla": (0.0, 3650.0, True),
        "dry_days_petg_tpu": (0.0, 3650.0, True),
        "pei_wash_interval_prints": (0.0, 1000.0, True),
        "maintenance_warn_before_hours": (0.0, 500.0, False),
        "default_spool_tare_g": (0.0, 2000.0, False),
        "default_filament_diameter_mm": (1.0, 3.5, False),
        "auto_archive_empty_g": (0.0, 100.0, False),
    }
    enum_setting_values: dict[str, set[str]] = {
        "language": {"en", "pl"},
        "temp_unit": {"C", "F"},
        "ui_theme": {"dark", "oled", "light"},
        "ui_density": {"comfortable", "compact"},
        "ui_experience_mode": {"clean", "expert"},
        "update_channel": {"stable", "alpha"},
        "search_default_sort": {"smart", "popular", "newest"},
        "bambu_cloud_region": {"global", "cn", "china"},
        "csv_delimiter": {";", ","},
    }
    bool_setting_keys = {
        "auto_check_updates",
        "debug_logging",
        "auto_finish_photo",
        "auto_clear_finished_after_cooldown",
        "blink_led_on_finish",
        "active_fan_until_bed_cooled",
        "energy_night_tariff_enabled",
        "energy_g12_midday_enabled",
        "energy_g12_weekend_enabled",
        "voice_tts_enabled",
        "notify_low_spool",
        "notify_ams_humidity",
        "dynamic_gcode_overhead",
        "track_manual_load_purge",
        "use_density_correction",
        "per_material_calibration",
        "per_nozzle_calibration",
        "auto_calibrate_waste_factor",
        "ams_tray_drift_enabled",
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
        "ignore_ams_rfid",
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
    }
    hhmm_setting_keys = {
        "quiet_hours_start",
        "quiet_hours_end",
        "energy_night_start",
        "energy_night_end",
    }

    validated_updates: list[tuple[str, str]] = []
    for k, v in payload.items():
        if k not in allowed or v is None:
            continue
        if k not in unpaired_ui_only_keys and not is_pair_auth:
            raise HTTPException(
                status_code=403,
                detail=f"Setting '{k}' requires local PC access or a paired mobile token.",
            )
        if k in secret_non_empty_keys and str(v).strip() == "":
            continue
        if k == "ams_tray_drift_json":
            if isinstance(v, dict):
                validated_updates.append((k, json.dumps(v, separators=(",", ":"))))
            elif isinstance(v, str):
                try:
                    parsed_d = json.loads(v.strip() or "{}")
                except Exception as exc:
                    raise HTTPException(status_code=422, detail="Setting 'ams_tray_drift_json' must be a JSON object.") from exc
                if not isinstance(parsed_d, dict):
                    raise HTTPException(status_code=422, detail="Setting 'ams_tray_drift_json' must be a JSON object.")
                validated_updates.append((k, json.dumps(parsed_d, separators=(",", ":"))))
            else:
                raise HTTPException(status_code=422, detail="Setting 'ams_tray_drift_json' must be a JSON object.")
            continue
        if k == "material_reserves_g":
            try:
                validated_updates.append((k, json.dumps(material_reserves(v), sort_keys=True)))
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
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
            validated_updates.append((k, "true" if b_val else "false"))
            continue

        if k in enum_setting_values:
            raw_ev = str(v).strip()
            norm_ev = raw_ev.upper() if k == "temp_unit" else raw_ev.lower()
            if norm_ev not in enum_setting_values[k]:
                raise HTTPException(
                    status_code=422,
                    detail=f"Setting '{k}' must be one of {sorted(enum_setting_values[k])}.",
                )
            if k == "bambu_cloud_region" and norm_ev == "china":
                norm_ev = "cn"
            validated_updates.append((k, norm_ev))
            continue

        if k in hhmm_setting_keys:
            raw_t = str(v).strip()
            if not re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", raw_t):
                raise HTTPException(status_code=422, detail=f"Setting '{k}' must be HH:MM (00:00–23:59).")
            validated_updates.append((k, raw_t))
            continue

        if isinstance(v, bool):
            validated_updates.append((k, "true" if v else "false"))
        else:
            validated_updates.append((k, str(v)))

    conn = await get_db()
    try:
        for k, val_str in validated_updates:
            await set_setting(conn, k, val_str)
            if k == "update_channel":
                await set_setting(conn, "update_channel_set_by_user", "true")
        await conn.commit()
    finally:
        await conn.close()
    await hub.refresh_prefs()
    if "debug_logging" in payload:
        from .. import debug_logger as _dbg_log
        dbg_on = str(payload.get("debug_logging")).strip().lower() in ("true", "1", "yes", "on")
        _dbg_log.set_debug_logging_enabled(dbg_on)
        logger.info("Debug logging %s by user", "ENABLED" if dbg_on else "DISABLED")
    if "start_with_windows" in payload:
        _apply_windows_autostart_pref(str(payload.get("start_with_windows")).strip().lower() in ("true", "1", "yes", "on"))
    await hub.broadcast("refresh")
    if "material_reserves_g" in dict(validated_updates):
        return {"ok": True, "material_reserves_g": json.loads(dict(validated_updates)["material_reserves_g"])}
    return {"ok": True}


@router.get("/api/updater/check")
async def api_updater_check(force: bool = False, channel: str | None = None):
    conn = await get_db()
    try:
        auto_chk = (await get_setting(conn, "auto_check_updates", "true") or "true").lower() == "true"
        db_channel = await get_setting(conn, "update_channel", "stable")
        user_explicit_ch = (await get_setting(conn, "update_channel_set_by_user", "false") or "false").lower() == "true"
    finally:
        await conn.close()
    build_info = get_installed_build_info(_get_app_version())
    if build_info["channel"] == "test" or pi_server.enabled():
        # Portable TEST releases and Pi archives are updated by the operator.
        return {
            "ok": True, "skipped": True, "auto_check_updates": False, "update_available": False,
            "current_version": _get_app_version(), "installed_channel": build_info["channel"], "update_channel": build_info["channel"],
            "installed_sha": build_info["commit_sha"], "manual_update": True,
        }
    if channel is not None:
        active_channel = normalize_channel(channel)
    elif build_info["channel"] == "alpha" and not user_explicit_ch:
        active_channel = "alpha"
    else:
        active_channel = normalize_channel(db_channel)
    if not force and not auto_chk:
        return {
            "ok": True,
            "current_version": _get_app_version(),
            "latest_version": _get_app_version(),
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
        current_version=_get_app_version(),
        force=force,
        channel=active_channel,
        installed_sha=build_info["commit_sha"],
        installed_built_at=build_info["built_at"],
        installed_channel=build_info["channel"],
    )
    res["auto_check_updates"] = auto_chk
    return res


@router.get("/api/updater/status")
async def api_updater_status():
    conn = await get_db()
    try:
        db_channel = await get_setting(conn, "update_channel", "stable")
        user_explicit_ch = (await get_setting(conn, "update_channel_set_by_user", "false") or "false").lower() == "true"
    finally:
        await conn.close()
    build_info = get_installed_build_info(_get_app_version())
    eff_channel = "alpha" if (build_info["channel"] == "alpha" and not user_explicit_ch) else normalize_channel(db_channel)
    data_dir_hash = hashlib.sha256(os.path.normcase(str(get_data_dir().resolve())).encode("utf-8")).hexdigest()[:16]
    return {
        "ok": True,
        "current_version": _get_app_version(),
        "update_channel": "test" if build_info["channel"] == "test" else eff_channel,
        "installed_channel": build_info["channel"],
        "installed_sha": build_info["commit_sha"],
        "data_dir_hash": data_dir_hash,
        "build_info": build_info,
        **get_updater_status(),
    }


@router.get("/api/desktop/autostart")
async def api_get_desktop_autostart():
    return {"ok": True, **_read_windows_autostart()}


@router.post("/api/desktop/autostart")
async def api_set_desktop_autostart(payload: DesktopAutostartPayload, request: Request):
    import sys

    if not _pairing_allowed(request):
        raise HTTPException(status_code=403, detail="Windows autostart can only be changed from the local PC.")
    if sys.platform != "win32":
        return {"ok": True, "supported": False, "enabled": False, "minimized": bool(payload.minimized)}
    try:
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
            if payload.enabled:
                cmd = _windows_autostart_command(minimized=bool(payload.minimized))
                winreg.SetValueEx(k, "SpoolPilot", 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(k, "SpoolPilot")
                except FileNotFoundError:
                    pass
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed updating Windows autostart: {exc}")
    return {"ok": True, **_read_windows_autostart()}


@router.get("/api/desktop/mode")
async def api_get_desktop_mode(request: Request):
    if not _pairing_allowed(request):
        raise HTTPException(status_code=403, detail="Desktop mode settings require local PC access.")
    from ..services.desktop_mode import load_desktop_mode_config

    return {"ok": True, **load_desktop_mode_config(get_data_dir())}


@router.post("/api/desktop/mode")
async def api_set_desktop_mode(payload: dict[str, Any], request: Request):
    if not _pairing_allowed(request):
        raise HTTPException(status_code=403, detail="Desktop mode settings require local PC access.")
    from ..services.desktop_mode import save_desktop_mode_config

    try:
        cfg = save_desktop_mode_config(
            get_data_dir(),
            mode=str(payload.get("mode") or "local"),
            remote_url=str(payload.get("remote_url") or ""),
            tailscale_url=str(payload.get("tailscale_url") or ""),
            pair_token=str(payload.get("pair_token") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, **cfg}


@router.post("/api/desktop/test-remote")
async def api_test_remote_server(payload: dict[str, Any], request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Remote server probe requires local or paired access.")
    from ..services.desktop_mode import probe_remote_server

    url = str(payload.get("url") or "").strip()
    token = str(payload.get("pair_token") or "").strip()
    return await asyncio.to_thread(probe_remote_server, url, token, 4.0)


@router.post("/api/updater/install-windows")
async def api_updater_install_windows(request: Request, payload: UpdaterInstallRequest | None = None):
    if not _pairing_allowed(request):
        raise HTTPException(status_code=403, detail="Windows installer updates can only be triggered from the local PC.")
    if pi_server.enabled():
        raise HTTPException(status_code=409, detail="Use a Raspberry Pi release to update this server.")
    if get_installed_build_info(_get_app_version())["channel"] == "test":
        raise HTTPException(status_code=409, detail="Use a portable TEST release for this installation.")
    req = payload or UpdaterInstallRequest()
    if req.channel is not None:
        active_channel = normalize_channel(req.channel)
    else:
        conn = await get_db()
        try:
            db_ch = await get_setting(conn, "update_channel", "stable")
            user_explicit_ch = (await get_setting(conn, "update_channel_set_by_user", "false") or "false").lower() == "true"
        finally:
            await conn.close()
        build_info = get_installed_build_info(_get_app_version())
        active_channel = "alpha" if (build_info["channel"] == "alpha" and not user_explicit_ch) else normalize_channel(db_ch)
    p_state = str(hub.state.get("gcode_state") or "IDLE")
    # Never accept an arbitrary unverified HTTP download_url override that bypasses SHA-256 digest checks
    res = await install_windows_update(
        current_version=_get_app_version(),
        printer_gcode_state=p_state,
        force_download_url=None,
        dry_run=req.dry_run,
        channel=active_channel,
    )
    if not res.get("ok"):
        code = 400 if res.get("blocked") else 502
        raise HTTPException(status_code=code, detail=res.get("error") or "Update installation failed.")
    return res


@router.get("/api/updater/downloads/{filename}")
async def api_updater_serve_download(filename: str):
    clean = Path(filename).name
    if not clean or not clean.lower().endswith((".streamdeckplugin", ".exe", ".apk")):
        raise HTTPException(status_code=400, detail="Unsupported update download filename.")
    dl_root = (get_data_dir() / "downloads").resolve()
    target = (dl_root / clean).resolve()
    if not target.is_relative_to(dl_root) or not target.is_file():
        raise HTTPException(status_code=404, detail="Downloaded update file not found.")
    return FileResponse(target, filename=clean)


