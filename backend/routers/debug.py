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



