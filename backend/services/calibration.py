"""Protect measured inventory from training on another reel's usage."""
import json

from ..bambu_cloud import material_conflict


async def mixed_history(db, spool):
    rows = await db.execute_fetchall("""
        SELECT DISTINCT p.id, p.slot_breakdown_json FROM spool_usage_logs u JOIN prints p ON p.id=u.print_id
        WHERE u.spool_id=? AND (? IS NULL OR datetime(u.created_at)>=datetime(?)) AND u.grams_used>0
    """, (spool["id"], spool["last_weighed_at"], spool["last_weighed_at"]))
    for _, raw in rows:
        try:
            for part in json.loads(raw or "[]"):
                if int(part.get("spool_id") or part.get("history_spool_id") or 0) == spool["id"] and material_conflict(
                        part.get("filament_type"), spool["material"]):
                    return True
        except (ValueError,TypeError,AttributeError):
            return True
    return False


async def sample_nozzle(conn, spool, sample):
    """Require the full measured interval to be explained by one print diameter."""
    from .nozzles import agreed

    rows = await conn.execute_fetchall("""
        SELECT p.settings_json, p.slot_breakdown_json, SUM(u.grams_used)
        FROM spool_usage_logs u LEFT JOIN prints p ON p.id=u.print_id
        WHERE u.spool_id=? AND (? IS NULL OR datetime(u.created_at)>=datetime(?))
          AND u.grams_used>0 AND COALESCE(u.source, '')!='empty_spool'
        GROUP BY u.print_id
    """, (spool["id"], spool["last_weighed_at"], spool["last_weighed_at"]))
    sizes = set()
    total = 0.
    for raw, breakdown, grams in rows:
        try:
            settings = json.loads(raw or "{}") or {}
            entries = [e for e in json.loads(breakdown or "[]") if e.get("spool_id") == spool["id"]]
            declared = settings.get("nozzle")
            values = [e["nozzle_mm"] for e in entries if "nozzle_mm" in e]
            # An explicit null records conflicting or unknown evidence, even
            # when the slicer alone has a nominal nozzle in its settings.
            mm = None if None in values else agreed(declared, *values)
            total += float(grams)
        except (ValueError, TypeError, AttributeError):
            return None, "unknown_nozzle"
        sizes.add(mm)
    if len(sizes - {None}) > 1:
        return None, "mixed_nozzles"
    if not sizes or None in sizes or abs(total - sample) > .05:
        return None, "unknown_nozzle"
    return sizes.pop(), None


async def calibrate(conn, settings, spool, expected, measured, sample, *, skip=False):
    """Shared by weighing and closing a spool. Never update a shared fallback from a nozzle sample."""
    from datetime import datetime, timezone
    from ..core import _bool_set, _float_set, _int_set, _parse_json_dict_setting
    from ..db import set_setting
    from ..gcode_analysis import (compute_self_calibrated_waste_pct, normalize_material_cal_key,
                                  resolve_effective_waste_pct, update_material_waste_factors)

    if await mixed_history(conn, spool):
        return {"updated": False, "reason": "material_conflict"}, None
    if skip or not _bool_set(settings, "auto_calibrate_waste_factor", True):
        return None, None
    baseline = _float_set(settings, "waste_multiplier_pct", 2.)
    factors = _parse_json_dict_setting(settings, "material_waste_factors_json")
    per_material = _bool_set(settings, "per_material_calibration", True)
    mat, sub = spool["material"] or "PLA", spool["subtype"] or ""
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    changes = {}
    local = None
    if _bool_set(settings, "per_nozzle_calibration", True):
        nozzle, reason = await sample_nozzle(conn, spool, sample)
        if reason:
            result = compute_self_calibrated_waste_pct(baseline, expected, measured, sample)
            if result["updated"]:
                result.update(updated=False, reason=reason, new_waste_pct=result["old_waste_pct"])
            return result, None
        key = f"{normalize_material_cal_key(mat, sub) if per_material else '*'} @{nozzle:.1f}"
        current, _ = resolve_effective_waste_pct(baseline, factors, mat, sub,
                                                  use_per_material=per_material, nozzle_mm=nozzle)
        result = compute_self_calibrated_waste_pct(current, expected, measured, sample)
        result.update(material_key=key, nozzle_mm=nozzle)
        if result["updated"]:
            samples = int((factors.get(key) or {}).get("samples") or 0) + 1
            factors[key] = dict(waste_pct=result["new_waste_pct"], samples=samples,
                                last_drift_g=result["drift_g"], updated_at=stamp)
            result["samples"] = samples
            changes["material_waste_factors_json"] = json.dumps(factors, ensure_ascii=False)
        if per_material:
            local = result
    else:
        result = compute_self_calibrated_waste_pct(baseline, expected, measured, sample)
        if result["updated"]:
            changes["waste_multiplier_pct"] = f"{result['new_waste_pct']:.2f}"
        if per_material:
            factors, local = update_material_waste_factors(
                factors, mat, sub, baseline, expected, measured, sample, timestamp_str=stamp)
            if local["updated"]:
                changes["material_waste_factors_json"] = json.dumps(factors, ensure_ascii=False)
    if result["updated"]:
        changes.update(waste_calibration_samples=str(_int_set(settings, "waste_calibration_samples", 0) + 1),
                       waste_last_calibrated_at=stamp, waste_last_drift_g=f"{result['drift_g']:.1f}")
    for key, value in changes.items():
        await set_setting(conn, key, value)
    settings.update(changes)
    return result, local
