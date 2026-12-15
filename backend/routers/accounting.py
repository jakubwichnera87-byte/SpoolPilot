"""SpoolPilot API router: accounting."""

from __future__ import annotations

from fastapi import APIRouter

from ..core import *  # noqa: F401, F403

router = APIRouter()


@router.get("/api/spools/calibration-preview")
async def get_archived_spools_calibration_preview():
    """Read-only preview of safe waste calibration from archived spools (>=500 g used, 1..80 g residual, <=12% drift)."""
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        return await _build_archived_calibration_preview(conn, settings)
    finally:
        await conn.close()


@router.post("/api/spools/calibration-apply")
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


@router.get("/api/accounting/repair-preview")
async def api_accounting_repair_preview(
    request: Request,
    target_waste_pct: float = 2.0,
    reset_ema: bool = True,
):
    """Read-only BEFORE / AFTER preview of over-deducted spools & EMA reset (no DB writes)."""
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Localhost or paired mobile token required.")
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        prev = await _build_accounting_repair_preview(
            conn, settings, target_waste_pct=target_waste_pct, reset_ema=reset_ema
        )
        prev.pop("_print_patches", None)
        return prev
    finally:
        await conn.close()


@router.post("/api/accounting/repair-apply")
async def api_accounting_repair_apply(request: Request, payload: dict[str, Any] | None = None):
    """Apply the BEFORE / AFTER over-deduction repair to active spools, print breakdowns, and EMA settings."""
    if not await _request_has_pair_auth(request):
        raise HTTPException(status_code=403, detail="Localhost or paired mobile token required.")
    body = payload or {}
    target_waste_pct = float(body.get("target_waste_pct", 2.0))
    reset_ema = bool(body.get("reset_ema", True))
    sel_raw = body.get("spool_ids")
    selected_ids: set[int] | None = None
    if isinstance(sel_raw, list) and sel_raw:
        selected_ids = {int(x) for x in sel_raw if str(x).isdigit()}

    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        res = await _apply_accounting_repair(
            conn,
            settings,
            target_waste_pct=target_waste_pct,
            reset_ema=reset_ema,
            selected_spool_ids=selected_ids,
        )
        await conn.commit()
        if res.get("applied"):
            await hub.broadcast("refresh")
        return res
    finally:
        await conn.close()


