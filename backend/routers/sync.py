"""SpoolPilot API router: sync."""

from __future__ import annotations

import re

from fastapi import APIRouter

from ..bambu_cloud import refresh_printer_access_code_from_cloud
from .. import pi_server
from ..core import *  # noqa: F401, F403

router = APIRouter()


@router.post("/api/cloud/refresh-access-code")
async def trigger_refresh_access_code(request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Local PC access or paired mobile token required.")
    res = await refresh_printer_access_code_from_cloud()
    if res.get("updated"):
        await hub.reload_active_printer_meta()
        await hub.force_reconnect()
    return {k: v for k, v in res.items() if k != "access_code"}


@router.post("/api/cloud/sync")
async def trigger_cloud_sync():
    res = await sync_cloud_tasks(
        broadcast_cb=lambda: hub.broadcast("refresh"),
        running_cb=hub.accept_cloud_tasks,
        full_history=False,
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


@router.post("/api/cloud/import-full-history")
async def trigger_full_cloud_history_import():
    """Paginate through ALL Bambu Cloud tasks (all pages), importing rich metadata & S3 covers."""
    return await sync_cloud_tasks(
        broadcast_cb=lambda: hub.broadcast("refresh"),
        running_cb=hub.accept_cloud_tasks,
        full_history=True,
    )


@router.get("/api/cloud/slicer-settings")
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


@router.post("/api/mobile/sync-ops")
async def apply_mobile_pending_ops(payload: MobileSyncOpsPayload):
    """Idempotent offline queue processor with `op_id` deduplication, `client_temp_id -> real_db_id` remapping,
    and `updated_at` stale-write guard so offline mobile ops NEVER duplicate or overwrite newer PC print deductions!"""
    async with _get_mobile_sync_ops_lock():
        return await _apply_mobile_pending_ops_locked(payload)


@router.get("/api/mobile/bundle")
async def get_mobile_standalone_bundle(request: Request, lang: str = "", full_export: bool = True):
    bundle = await _build_mobile_standalone_bundle(
        port=_resolve_server_port(request),
        lang=lang,
        full_export=full_export,
    )
    if not await _request_has_pair_auth(request):
        _redact_bundle_account_secrets(bundle)
    return bundle


def _mobile_release() -> tuple[str, bool]:
    """Keep the phone on the same release channel as its packaged server."""
    version = _get_app_version()
    build = get_installed_build_info(version)
    releases = "https://github.com/jakubwichnera87-byte/SpoolPilot/releases"
    if build.get("channel") == "test":
        revision = (build.get("commit_sha") or "")[:7]
        if re.fullmatch(r"[a-f0-9]{7}", revision) and re.fullmatch(r"\d+\.\d+\.\d+", version):
            return f"{releases}/tag/test-{version}-{revision}", True
        return releases, True
    return f"{releases}/latest", False


@router.get("/api/mobile/pair-info")
async def get_mobile_pair_info(request: Request):
    """Generates a 1-scan QR Pairing payload connecting Android (Wi-Fi LAN + optional Tailscale) to this PC."""
    if not _pairing_allowed(request) and not (pi_server.enabled() and await _request_has_pair_auth(request)):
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
    apk_url, _ = _mobile_release()
    p_name = (pr["name"] or pr["model"]) if pr else "SpoolPilot PC"
    return {
        "ok": True,
        "version": _get_app_version(),
        "printer_name": p_name,
        "spools_count": sp_cnt,
        **urls,
        "qr_data_uri": make_qr_data_uri(urls["pair_url"]),
        "apk_ready": False,
        "apk_url": apk_url,
        "apk_qr_data_uri": make_qr_data_uri(apk_url),
    }


@router.post("/api/mobile/pair-rotate")
async def rotate_mobile_pair_token(request: Request):
    if not _pairing_allowed(request):
        raise HTTPException(status_code=403, detail=_PAIR_LOCAL_ONLY_DETAIL)
    conn = await get_db()
    try:
        await _ensure_mobile_pair_token(conn, rotate=True)
    finally:
        await conn.close()
    return await get_mobile_pair_info(request)


@router.get("/pair", response_class=HTMLResponse)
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
    apk_url, test_build = _mobile_release()
    return HTMLResponse(
        render_mobile_pair_landing_page(
            lan_url=eff_lan,
            tailscale_url=eff_ts,
            pair_token=page_tok,
            printer_name=p_name,
            spools_count=sp_cnt,
            lang=ui_lang,
            apk_url=apk_url,
            test_build=test_build,
        )
    )


@router.get("/api/mobile/pair-claim")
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
    bundle = await _build_mobile_standalone_bundle(port=port, lang=lang, full_export=True)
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


@router.get("/api/mobile/cloud-session")
async def get_mobile_cloud_session(request: Request):
    """Securely hand off the PC's Bambu Cloud session to a QR-paired Android app over Wi-Fi."""
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Paired mobile token or local PC access is required.")
    conn = await get_db()
    try:
        token = await get_setting(conn, "bambu_cloud_token") or ""
        uid = await get_setting(conn, "bambu_cloud_uid") or ""
        email = await get_setting(conn, "bambu_cloud_email") or ""
        region = await get_setting(conn, "bambu_cloud_region", "global") or "global"
    finally:
        await conn.close()
    return {
        "authenticated": bool(token and uid),
        "token": token,
        "uid": uid,
        "email": email,
        "region": region,
    }


@router.get("/api/cloud/devices")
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


@router.post("/api/cloud/login")
async def cloud_login(payload: CloudLoginPayload, request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Bambu Cloud account changes require local PC access or a paired mobile token.")
    res = await login_request(payload.email, payload.password, payload.region)
    if res.get("status") == "ok" and res.get("access_token"):
        imported = await _save_cloud_token(res["access_token"], payload.email, payload.region)
        res["imported_printers"] = imported
    return res


@router.post("/api/cloud/verify")
async def cloud_verify(payload: CloudVerifyPayload, request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Bambu Cloud account changes require local PC access or a paired mobile token.")
    if payload.mode == "tfa":
        res = await verify_totp_code(payload.tfa_key, payload.code, payload.region)
    else:
        res = await verify_email_code(payload.email, payload.code, payload.region)
    if res.get("status") == "ok" and res.get("access_token"):
        imported = await _save_cloud_token(res["access_token"], payload.email, payload.region)
        res["imported_printers"] = imported
    return res


@router.post("/api/cloud/token")
async def cloud_save_manual_token(payload: CloudTokenPayload, request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Bambu Cloud account changes require local PC access or a paired mobile token.")
    v = await validate_and_get_uid(payload.token.strip(), payload.region)
    if not v.get("valid"):
        raise HTTPException(status_code=400, detail=v.get("error") or "Invalid Cloud token")
    imported = await _save_cloud_token(payload.token.strip(), payload.email, payload.region, uid=v.get("uid"))
    return {"status": "ok", "uid": v.get("uid"), "imported_printers": imported}


@router.post("/api/cloud/logout")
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
    hub.state["cloud_session_expired"] = False
    hub.state["cloud_session_error"] = ""
    clear_cloud_session_expired()
    await hub.force_reconnect()
    return {"ok": True}


@router.get("/api/hardware/catalog")
async def get_hardware_catalog():
    return _hardware_catalog_dict()


@router.get("/api/hardware/presets")
async def get_hardware_presets():
    return {"items": PRINTER_PRESETS, "presets": PRINTER_PRESETS, "drivers": _hardware_catalog_dict()["drivers"]}


@router.post("/api/printers/test-connection")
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
        hub=hub,
    )
    res = await driver.test_connection()
    if not res.get("ok"):
        raw_err = str(res.get("error") or res.get("message") or "Connection failed")
        if "lan_mqtt_ok" in res:
            if res["lan_mqtt_ok"]:
                hint = "Check the serial number and wake the printer, then retry."
            elif "authoriz" in raw_err.lower():
                hint = "Check the LAN access code on the printer and try again."
            else:
                hint = "Check the printer IP, MQTT port and local network."
        else:
            hint = _build_actionable_conn_hint(drv_type, raw_err, ip, port or driver.default_port)
        res["hint"] = hint
        if hint not in str(res.get("message") or ""):
            res["message"] = f"{raw_err} — 💡 {hint}"
    return res


@router.get("/api/printers")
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


@router.post("/api/printers")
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

        if payload.lan_only is not None:
            await conn.execute("UPDATE printers SET lan_only = ? WHERE id = ?", (payload.lan_only, printer_id))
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


@router.post("/api/printers/{printer_id}/activate")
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


@router.patch("/api/printers/{printer_id}")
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
        if payload.clear_lan and payload.expected_serial is not None:
            if payload.expected_serial.strip() != str(pr["serial_number"] or "").strip():
                raise HTTPException(status_code=409, detail="Printer changed. Refresh the fleet first.")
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
                    ip_address = CASE WHEN ? THEN '' ELSE COALESCE(NULLIF(?, ''), ip_address) END,
                    port = COALESCE(?, port),
                    api_key = COALESCE(?, api_key),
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
                    printer_id,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Another printer already uses this serial number.") from exc
        if payload.lan_only is not None:
            await conn.execute("UPDATE printers SET lan_only = ? WHERE id = ?", (payload.lan_only, printer_id))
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


@router.delete("/api/printers/{printer_id}")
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


@router.post("/api/printers/sync-cloud")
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


@router.put("/api/printer")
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


@router.post("/api/printer/reconnect")
async def reconnect_printer():
    await hub.force_reconnect()
    return {"ok": True}


