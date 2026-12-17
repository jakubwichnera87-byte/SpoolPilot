"""SpoolPilot API router: debug, system info, diagnostics & support package."""

from __future__ import annotations

from datetime import datetime
import platform

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response

from ..core import _get_app_version, _request_has_pair_auth, get_db, get_setting, hub, logger
from ..services.diagnostics import (
    build_support_package_zip,
    collect_system_info,
    run_connection_diagnostic,
)

router = APIRouter()


@router.get("/api/debug/logs")
async def api_get_debug_logs(
    request: Request,
    limit: int = 250,
    level: str = "ALL",
    q: str = "",
):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Localhost or paired mobile token required.")
    from .. import debug_logger as _dbg_log
    entries = _dbg_log.get_recent_logs(limit=limit, level=level, query=q)
    return {
        "ok": True,
        "version": _get_app_version(),
        "debug_logging": _dbg_log.is_debug_logging_enabled(),
        "log_file": _dbg_log.get_log_file_path(),
        "count": len(entries),
        "entries": entries,
    }


@router.post("/api/debug/logs/clear")
async def api_clear_debug_logs(request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Localhost or paired mobile token required.")
    from .. import debug_logger as _dbg_log
    _dbg_log.clear_logs()
    logger.info("Debug log buffer cleared by user.")
    return {"ok": True, "debug_logging": _dbg_log.is_debug_logging_enabled()}


@router.get("/api/debug/logs/download")
async def api_download_debug_logs(request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Localhost or paired mobile token required.")
    from .. import debug_logger as _dbg_log

    conn = await get_db()
    try:
        cur_p = await conn.execute("SELECT name, model, ams_type, ams_count, is_active FROM printers ORDER BY is_active DESC, id ASC")
        printers_meta = [f"{r['name']} ({r['model']}, {r['ams_type']}×{r['ams_count']})" for r in await cur_p.fetchall()]
        cloud_en = await get_setting(conn, "cloud_sync_enabled", "true")
        cloud_reg = await get_setting(conn, "bambu_cloud_region", "global")
        has_tok = bool(await get_setting(conn, "bambu_cloud_token", ""))
    finally:
        await conn.close()

    snap = dict(hub.state or {})
    meta = {
        "App Version": f"SpoolPilot v{_get_app_version()}",
        "Platform": f"{platform.system()} {platform.release()} (Python {platform.python_version()})",
        "Printers": ", ".join(printers_meta) if printers_meta else "none",
        "Live State": f"online={snap.get('online')} state={snap.get('gcode_state')} layer={snap.get('current_layer', 0)}/{snap.get('total_layers', 0)} pct={snap.get('progress_pct', 0)}%",
        "Bambu Cloud": f"enabled={cloud_en} region={cloud_reg} logged_in={has_tok}",
    }
    txt = _dbg_log.export_debug_bundle(meta=meta, limit=600)
    fname = f"SpoolPilot_Debug_v{_get_app_version()}_{datetime.now().strftime('%Y%m%d_%H%M')}.txt"
    return PlainTextResponse(
        content=txt,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/api/system/info")
async def api_system_info(request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Localhost or paired mobile token required.")
    return await collect_system_info(_get_app_version())


@router.post("/api/diagnostics/connection")
async def api_diagnostics_connection(request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Localhost or paired mobile token required.")
    return await run_connection_diagnostic(dict(hub.state or {}), _get_app_version(), request.query_params.get("lang"))


@router.get("/api/debug/support-package")
async def api_debug_support_package(request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Localhost or paired mobile token required.")
    zip_bytes = await build_support_package_zip(dict(hub.state or {}), _get_app_version())
    fname = f"SpoolPilot_Support_v{_get_app_version()}_{datetime.now().strftime('%Y%m%d_%H%M')}.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )





@router.get("/api/system/local-diagnostics", include_in_schema=False)
async def local_diagnostics(request: Request):
    """Fixed numeric and enum fields. No raw job names, identity, paths, codes or logs."""
    import time
    import aiosqlite
    from ..db import get_db_path
    from ..core import _is_local_request
    if not _is_local_request(request) or request.headers.get("origin") or request.headers.get("x-spoolpilot-local") != "1":
        raise HTTPException(403,"Local diagnostic client only")
    state = hub.state
    session = hub._active_session
    mass = (session.dashboard_mass or {}) if session and not session.finalized else {}
    active = state.get("active_slot") or {}
    if (mass.get("active_ams_id"), mass.get("active_slot_id")) != (active.get("ams_id"), active.get("slot_id")):
        mass = {}
    last = (state.get("last_report_ms") or 0) / 1000
    async with aiosqlite.connect(get_db_path().resolve().as_uri()+"?mode=ro", uri=True) as db:
        await db.execute("PRAGMA query_only=ON")
        rows = await db.execute_fetchall("""
            WITH recent AS (SELECT id,status,planned_grams,filament_grams FROM prints
              WHERE status IN ('completed','cancelled','failed') ORDER BY id DESC LIMIT 100),
            logged AS (SELECT print_id,SUM(grams_used) g FROM spool_usage_logs
              WHERE print_id IN (SELECT id FROM recent) GROUP BY print_id)
            SELECT COUNT(*),COUNT(CASE WHEN planned_grams>0 THEN 1 END),
              COUNT(CASE WHEN status='completed' AND planned_grams-filament_grams>0.02001 THEN 1 END),
              COUNT(CASE WHEN ABS(g-filament_grams)>0.10001 THEN 1 END)
            FROM recent LEFT JOIN logged ON recent.id=logged.print_id""")
        settings = dict(await db.execute_fetchall(
            "SELECT key,value FROM settings WHERE key IN ('waste_multiplier_pct','waste_calibration_samples')"))
    jobs, planned, below, mismatch = rows[0]
    route = state.get("connection_mode")
    status = state.get("gcode_state")
    return dict(
        printer_status=dict(state=status if status in ("RUNNING","PREPARE","FINISH","PAUSE","FAILED","IDLE","OFFLINE") else "UNKNOWN",
                            route=route if route in ("lan","cloud_mqtt","cloud_standby","lan_standby") else "disconnected",
                            lan_only=state.get("lan_only"), layer=state.get("current_layer"), layers=state.get("total_layers"),
                            percent=state.get("progress_pct"), report_age_s=round(max(0,time.time()-last),1) if isinstance(last,(float,int)) and last>0 else None),
        print_mass=dict(ftps=session.ftps_status if session and not session.finalized else None,
                        source=mass.get("plan_source","unknown"),plate_g=mass.get("plate_grams") or None,
                        tray_g=mass.get("raw_estimated_total_g") or None, adjusted_g=mass.get("estimated_total_g") or None,
                        before_g=mass.get("spool_before_g"),forecast_after_g=mass.get("spool_after_g") if mass.get("has_usage_estimate") else None,
                        has_task=state.get("task_id") not in ("0","",None),has_subtask=state.get("subtask_id") not in ("0","",None)),
        usage_summary=dict(jobs=jobs,with_plan=planned,below_plan=below,receipt_mismatch=mismatch,
                           waste_percent=float(settings.get("waste_multiplier_pct") or 2),samples=int(settings.get("waste_calibration_samples") or 0)))
