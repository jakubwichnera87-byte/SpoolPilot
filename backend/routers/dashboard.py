"""SpoolPilot API router: dashboard."""

from __future__ import annotations

from fastapi import APIRouter

from .. import pi_server
from ..stock_rules import stored_reserves
from ..core import *  # noqa: F401, F403

router = APIRouter()


@router.get("/api/printer/layer-eta")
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


@router.websocket("/ws")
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
        allow_lan_ui = (os.environ.get("SPOOLPILOT_ALLOW_LAN_UI") or "").strip().lower() in ("1", "true", "yes", "on")
        lan_allowed = not pi_server.enabled() and allow_lan_ui and _is_private_lan_request(ws)  # type: ignore[arg-type]
        if not lan_allowed:
            tok_q = (ws.query_params.get("token") or "").strip()
            auth_h = (ws.headers.get("authorization") or "").strip()
            bearer = auth_h[7:].strip() if auth_h.lower().startswith("bearer ") else ""
            supplied = bearer or tok_q
            conn_ws = await get_db()
            try:
                saved_tok = (await get_setting(conn_ws, "mobile_pair_token", "") or "").strip()
            finally:
                await conn_ws.close()
            paired = bool(supplied and saved_tok) and hmac.compare_digest(supplied.encode(), saved_tok.encode())
            if not paired and not pi_server.valid_cookie(ws, saved_tok):
                await ws.close(code=1008)
                return
    await ws.accept()
    hub.register_ws(ws)
    try:
        await ws.send_text(
            json.dumps(
                {"type": "state", "printer": hub.state},
                ensure_ascii=False,
            )
        )
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister_ws(ws)


@router.get("/api/dashboard")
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

        reserved_by_spool: dict[int, tuple[float, int]] = {}

        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        spools = []
        for r in await cur_s.fetchall():
            sd = _serialize_spool(r, default_cost_kg, assignments_by_spool, settings)
            res_g, q_cnt = reserved_by_spool.get(sd["id"], (0.0, 0))
            sd["reserved_queue_g"] = round(res_g, 1)
            sd["queue_jobs_count"] = q_cnt
            sd["free_after_queue_g"] = round(max(0.0, sd["remaining_g"] - res_g), 1)
            spools.append(sd)

        await _mark_other_mounts(conn, spools, printer_id)
        filament_shopping_list = await enrich_spools_with_burn_rate(conn, spools, settings)

        # Also enrich slot spool dicts with queue reservation & burn-rate forecast
        spools_by_id = {s["id"]: s for s in spools}
        for sl in slots:
            if sl["spool"] and sl["spool"]["id"] in spools_by_id:
                sl["spool"] = spools_by_id[sl["spool"]["id"]]

        library_count = 0
        queue_count = 0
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
        ui_lang = (lang or settings.get("language") or "en").strip()

        cur_unread = await conn.execute("SELECT COUNT(*) AS cnt FROM notifications WHERE is_read = 0")
        unread_count = int((await cur_unread.fetchone())["cnt"] or 0)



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
        import time
        session=hub._active_session
        from ..services.slot_forecast import forecasts
        slot_forecasts = forecasts(session, hub.state, slots, settings)
        if session and not session.finalized and session.printer_id==printer_id and active_print_filament:
            active_print_filament["ftps_status"] = session.ftps_status
            session.dashboard_mass=active_print_filament
            if _is_local_request(request) or (request.headers.get("authorization") and await _request_has_pair_auth(request)):
                active_print_filament["studio_offers"]=[
                    {k:o.get(k) for k in ("name","grams","material","layers","plate")}
                    for o in getattr(hub,"studio_offers",[]) if 0<=time.time()-o["received"]<=6*3600
                ][-5:]
                if session.ftps_hint and not active_print_filament.get("plate_grams"):
                    active_print_filament["studio_offers"].insert(0, session.ftps_hint)
        from ..services.lan_pro import evaluate_lan_mode_status

        mqtt_caps = hub.get_mqtt_capabilities()
        lan_mode_out = {
            **evaluate_lan_mode_status(
                hub_state=hub.state,
                printer_cfg=dict(printer_row) if printer_row is not None else None,
                cloud_authenticated=bool((settings.get("bambu_cloud_token") or "").strip()),
                mqtt_write_restricted=bool(mqtt_caps.get("mqtt_write_restricted")),
            ),
            "objects": hub.get_active_print_objects(),
        }
        printer_live_out = {
            **hub.state,
            "active_print_filament": active_print_filament,
            "mqtt_write_restricted": bool(mqtt_caps.get("mqtt_write_restricted")),
            "auth_locked_fw_suspected": bool(mqtt_caps.get("auth_locked_fw_suspected")),
            "mqtt_capabilities": mqtt_caps,
            "lan_mode": lan_mode_out,
        }

        sync_info = get_last_sync_info()
        fil_cost = round(float(st["total_cost_pln"] or 0.0), 2)
        en_cost = round(float(st["total_energy_pln"] or 0.0), 2)


        cur_arch_cnt = await conn.execute("SELECT COUNT(*) AS cnt FROM spools WHERE archived = 1")
        archived_spools_count = int((await cur_arch_cnt.fetchone())["cnt"] or 0)

        return {
            "has_configured_printer": printer_row is not None,
            **({"pi_server": pi_server.status()} if pi_server.enabled() else {}),
            "archived_spools_count": archived_spools_count,
            "printer": printer_live_out,
            "lan_mode": lan_mode_out,
            "active_print_filament": active_print_filament,
            "slot_forecasts": slot_forecasts,
            "printer_config": active_printer_cfg,
            "printers_list": printers_list,
            "hardware_catalog": _hardware_catalog_dict(),
            "slots": slots,
            "spools": spools,
            "filament_shopping_list": filament_shopping_list,
            "drying_alerts": drying_alerts,
            "unread_notifications": unread_count,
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
                "session_expired": bool(
                    settings.get("bambu_cloud_token")
                    and (hub.state.get("cloud_session_expired") or sync_info.get("session_expired"))
                ),
                "session_error": (
                    hub.state.get("cloud_session_error")
                    or sync_info.get("session_error")
                    or ""
                ),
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
        }
    finally:
        await conn.close()


@router.get("/api/printer/mqtt-capabilities")
async def get_printer_mqtt_capabilities():
    """Return live Bambu Authorization Control capability matrix (ledctrl/telemetry/FTPS/camera vs MQTT writes)."""
    return {"ok": True, **hub.get_mqtt_capabilities()}


@router.post("/api/printer/mqtt-cloud-safe")
async def set_printer_mqtt_cloud_safe(payload: MqttCloudSafeRequest):
    """Switch Bambu MQTT write policy: auto (detect HMS 0500_0500_0001_0007), on (Cloud-Safe read-only + LED), or off (Developer Mode)."""
    caps = await hub.set_mqtt_cloud_safe_mode(payload.mode, clear_block=bool(payload.clear_block))
    return {"ok": True, **caps}


@router.post("/api/printer/light")
async def control_printer_light(payload: PrinterLightRequest):
    ok = await hub.set_chamber_light(payload.on)
    if not ok:
        raise HTTPException(status_code=503, detail="No MQTT connection to the printer")
    return {"ok": True, "chamber_light": payload.on}


@router.post("/api/printer/speed")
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


@router.post("/api/printer/action")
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


@router.post("/api/printer/bed-cooldown-watch")
async def toggle_bed_cooldown_watch(payload: BedCooldownWatchRequest):
    return await hub.set_bed_cooldown_watch(
        payload.arm,
        active_fan=payload.active_fan,
        target_c=payload.target_c,
        persist_default=payload.persist_default,
    )


@router.post("/api/printer/cool-bed-now")
async def cool_bed_now_endpoint(payload: CoolBedNowRequest | None = None):
    arm = bool(payload.arm) if payload is not None else True
    target_c = payload.target_c if payload is not None else None
    return await hub.cool_bed_now(arm=arm, target_c=target_c)


@router.post("/api/printer/clear-plate")
async def clear_finished_build_plate(payload: ClearPlateRequest | None = None):
    if _plate_busy():
        raise HTTPException(status_code=409, detail="A print is in progress.")
    washed = bool(payload.washed_pei) if payload is not None else False
    return await hub.acknowledge_plate_cleared(washed_pei=washed)


@router.get("/api/notifications")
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


@router.post("/api/notifications/read-all")
async def mark_all_notifications_read():
    conn = await get_db()
    try:
        await conn.execute("UPDATE notifications SET is_read = 1 WHERE is_read = 0")
        await conn.commit()
        return {"ok": True}
    finally:
        await conn.close()


@router.delete("/api/notifications")
async def clear_notifications():
    conn = await get_db()
    try:
        await conn.execute("DELETE FROM notifications")
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True}
    finally:
        await conn.close()


@router.post("/api/notifications/test")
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


