"""Read-only forecasts for the physical AMS Lite bays. Never feed these to finalization."""
from __future__ import annotations

import math
import time
from collections import defaultdict

from ..bambu_cloud import material_conflict
from ..gcode_analysis import (
    apply_filament_loss_factor, classify_runout_risk, compute_density_ratio_with_meta,
    compute_drift_margin_g, resolve_effective_waste_pct,
)
from .nozzles import job_nozzle
from .layer_forecast import LayerTool, attach_layers
from .plate_accounting import PlateAccounting
from .studio_plan import matches


def tags(row):
    values = (str(row.get(k) or "").strip().upper() for k in ("tag_uid", "tray_uuid"))
    return {v for v in values if len(v) >= 8 and v.strip("0")}


def tag_conflict(tray, spool):
    a, b = tags(tray), tags(spool)
    if not a:
        return False
    if not a.intersection(b):
        return True
    # Two sides of the same reel may report different tag UIDs.
    left, right = (str(r.get("tray_uuid") or "").strip().upper() for r in (tray, spool))
    return left in a and right in b and left != right


def active(session, state):
    if (not session or session.finalized or session.ams_type != "ams_lite"
            or session.printer_id != state.get("printer_id")
            or state.get("gcode_state") not in ("PREPARE", "RUNNING", "PAUSE")):
        return False
    for name in ("task_id", "subtask_id"):
        actual, expected = str(state.get(name) or "0"), str(getattr(session, name, "") or "0")
        if "0" not in (actual, expected) and actual != expected:
            return False
    return True


def _plan(session, state):
    """Require an explicit tool map, or one observed feed for a one-tool plate."""
    from ..printer_hub import decode_tray_index

    from .repeat_plate import compatible, fitted
    from .cloud_plate import current
    parsed = session.parsed_3mf
    cloud = session.cloud_plan
    if not cloud or state.get("lan_only") or not cloud.matches(state, session):
        cloud = None
    profile = session.profile_plate
    nozzle = fitted(state)
    if (not parsed and not session.studio_plan and profile and current(state, session, session.profile_key)
            and not session.skipped_objects and profile.total_layers == session.total_layers
            and (not nozzle or profile.nozzle_mm == nozzle) and not (cloud and cloud.trays)):
        parsed = profile
    if (not parsed and not session.studio_plan and session.repeat_plate and not session.skipped_objects
            and not (cloud and cloud.trays) and compatible(session.repeat_plate, session, state)):
        parsed = session.repeat_plate.parsed
    tools = [s for s in getattr(parsed, "slots", []) if s.used_g > 0]
    seen = set(session.active_trays_seen)
    mapping = session.ams_mapping or []
    parts = defaultdict(list)
    by_tool = {}
    if not mapping and len(seen) == len(tools) > 1:
        # Without a reported map require a unique match for every observed feed.
        trays = state.get("ams_trays") or {}
        for tool in tools:
            possible = []
            for pair in seen:
                hw = trays.get(f"{pair[0]}:{pair[1]}") or {}
                color = (hw.get("hex") or hw.get("rgba") or "").lstrip("#")[:6].upper()
                if not material_conflict(tool.filament_type, hw.get("tray_type")) and (
                        not color or not tool.color_hex or color == tool.color_hex.lstrip("#").upper()[:6]):
                    possible.append(pair)
            if len(possible) == 1:
                by_tool[tool.slot_id] = possible[0]
    for tool in tools:
        index = tool.slot_id - 1
        pair = decode_tray_index(mapping[index]) if 0 <= index < len(mapping) else by_tool.get(tool.slot_id)
        if pair is None and len(tools) == 1:
            candidates = {decode_tray_index(v) for v in mapping} - {None}
            candidates = candidates or seen
            if len(candidates) == 1:
                pair = next(iter(candidates))
        if pair is None:
            break
        parts[pair].append((index, tool.used_g, tool.filament_type))
    else:
        if tools and seen.issubset(parts) and (not parsed.total_grams or
                abs(sum(s.used_g for s in tools) - parsed.total_grams) <= .05):
            if session.parsed_3mf:
                return "3mf", parts
            return ("profile" if parsed is profile else session.repeat_plate.source), parts

    if cloud:
        if cloud.trays and seen.issubset(cloud.trays) and all(a == 0 and b in range(4) for a,b in cloud.trays):
            return "cloud", {pair: [(None, row["raw_grams"], "?" if row.get("conflict")
                                     else row.get("filament_type"))] for pair, row in cloud.trays.items()}
        if len(seen) == 1 and not cloud.trays and len(tools) <= 1:
            pair = next(iter(seen))
            if {decode_tray_index(v) for v in mapping} - {None} == seen:
                return "cloud", {pair: [(None, cloud.total, "")]}
    if len(seen) == 1 and not tools and not session.assign_log and not session.mid_print_swaps:
        pair = next(iter(seen))
        mapped = {decode_tray_index(v) for v in mapping} - {None}
        if (not mapped or mapped == seen) and state.get("gcode_state") != "PREPARE":
            grams = float(state.get("filament_used_g") or 0)
            progress = float(state.get("progress_pct") or 0)
            if grams > 0 and 0 < progress <= 100:
                return "telemetry", {pair: [(None, grams * 100 / progress, "")]}
    return "unknown", {}


def _reel_share(session, pair, sid, ga, tool):
    """Use only the layers assigned to this reel, including a return to a previous reel."""
    initial = session.slot_snapshot.get(pair)
    changes = [(layer, owner) for layer, bay, owner in session.assign_log if bay == pair]
    if not initial:
        initial = changes[0][1] if changes else sid
    if not changes and initial != sid:
        return None
    if ga and tool is not None and ga.tool_total_mm(tool) > 0:
        total = ga.tool_total_mm(tool)
        def fraction(layer):
            return ga.counted_mm(tool, layer, session.skipped_objects) / total
    else:
        layers = session.total_layers or getattr(session.parsed_3mf, "total_layers", 0)
        if changes and not layers and any(layer > 0 and owner != initial for layer, owner in changes):
            return None
        def fraction(layer):
            return 1 if layer is None else min(1, layer / max(1, layers or 0))
    start, share, owner = 0, 0, initial
    for layer, next_id in changes:
        end = fraction(layer)
        if owner == sid:
            share += max(0, end - start)
        owner, start = next_id, end
    if owner != sid:
        return None
    return min(1, share + max(0, fraction(None) - start))


def forecasts(session, state, slots, settings):
    from ..core import _bool_set, _float_set, _parse_json_dict_setting

    if not active(session, state):
        return None
    source, parts = _plan(session, state)
    parsed = session.repeat_plate.parsed if source in ("archive","cache") else session.parsed_3mf
    if source == "profile":
        parsed = session.profile_plate
    ga = session.gcode if source == "3mf" else None
    factors = (PlateAccounting(parsed, ga, session=session)
               if source in ("3mf", "archive", "cache") else None)
    first = next(iter(parts), None)
    overhead = max(0, _float_set(settings, "per_print_overhead_g", 1.5))
    if ga and _bool_set(settings, "dynamic_gcode_overhead", True):
        overhead, _ = ga.compute_dynamic_startup_overhead_g(
            fallback_overhead_g=overhead, m983_extra_g=_float_set(settings, "m983_flow_cal_overhead_g", .95),
            density_g_cm3=factors.startup_density(),
            saw_flow_cali=session.saw_flow_cali if session.saw_prepare_stages else None)
    rows = []
    layer_tools = []
    profile_mm = job_nozzle(session, parsed) if _bool_set(settings, "per_nozzle_calibration", True) else None
    for sl in slots:
        pair = sl["ams_id"], sl["slot_id"]
        if pair[0] != 0 or pair[1] not in range(4):
            continue
        sp = sl.get("spool") or {}
        sid, mat = sp.get("id"), sp.get("material")
        hw = {} if (sl.get("dryer_feed") or {}).get("active") else sl.get("hardware") or {}
        before = sp.get("remaining_g")
        row = dict(ams_id=0, slot_id=pair[1], spool_id=sid, material=mat, before_g=before,
                   raw_g=None, planned_g=None, after_g=None, shortfall_g=None, risk="unknown", source="unknown")
        rows.append(row)
        values = parts.get(pair, [])
        if (hw.get("present") is False or material_conflict(hw.get("tray_type"), mat)
                or (not _bool_set(settings, "ignore_ams_rfid", False) and tag_conflict(hw, sp)) or not session.accepts_material(pair, mat)
                or any(kind == "?" or material_conflict(kind, mat) for _, _, kind in values)):
            row["source"] = "conflict"
            continue
        if not sid or before is None:
            continue
        mode = source
        manual = session.forecast_grams.get(pair)
        if not parts or (manual and manual[0] == sid and mode in ("archive", "cache")):
            studio = session.studio_plan
            if matches(studio, session, pair, sid, mat):
                values, mode = [(None, studio["grams"], mat)], studio["source"]
                first = pair
            elif manual and manual[0] == sid:
                # The user gives the total needed for this reel, already including waste.
                values, mode = [(None, manual[1], mat)], "input"
            else:
                continue
        waste, _ = resolve_effective_waste_pct(
            _float_set(settings, "waste_multiplier_pct", 2), _parse_json_dict_setting(settings, "material_waste_factors_json"),
            mat or "PLA", sp.get("subtype") or "", use_per_material=_bool_set(settings, "per_material_calibration", True),
            nozzle_mm=profile_mm)
        raw = adjusted = 0.
        for index, (project, grams, _) in enumerate(values):
            project_sid = project + 1 if project is not None else None
            tool = factors.tool(project_sid) if factors and project_sid is not None else project
            if mode in ("input", "telemetry"):
                raw = adjusted = grams
                break
            share = _reel_share(session, pair, sid, ga, tool)
            if share is None or not math.isfinite(grams) or grams < 0:
                adjusted = None
                break
            raw += grams * share
            if not share or not grams:
                continue
            ratio = 1.
            if factors and _bool_set(settings, "use_density_correction", True):
                density, origin = factors.density(project_sid)
                ratio, _ = compute_density_ratio_with_meta(sp.get("density_g_cm3"), mat, sp.get("subtype") or "",
                    slicer_density=density, slicer_material=mat, slicer_density_source=origin)
            flushed = factors and factors.includes_flush(project_sid)
            starts = project_sid == factors.start_sid if factors else pair == first and index == 0
            changes = factors.changes.get(tool, 0) if factors else 0
            if changes and session.assign_log:
                # A skip removes model extrusion. Only a physical reel change splits AMS costs.
                full = ga.tool_total_mm(tool) if ga else 0
                counted = ga.counted_mm(tool, None, session.skipped_objects) if full else 0
                changes = round(changes * (share * full / counted if counted else share))
            start = overhead if starts and session.slot_snapshot.get(pair, sid) == sid else 0
            swap = 0 if flushed else _float_set(settings, "ams_change_waste_g", .1)
            adjusted += apply_filament_loss_factor(round(grams * share, 2), waste, start,
                density_ratio=ratio, ams_changes_count=changes, ams_change_waste_g=swap)
            if ga and mode == "3mf" and not any(bay == pair for _, bay, _ in session.assign_log):
                layer_tools.append(LayerTool(pair[1], tool, grams, waste, start, ratio, swap))
        if adjusted is None:
            continue
        delta = round(before - adjusted, 2)
        base_margin = compute_drift_margin_g(sp.get("grams_used_since_last_weigh", 0))
        from .ams_tray_drift import effective_tray_drift_margin_g
        margin, learned_reserve_g = effective_tray_drift_margin_g(
            base_margin,
            _parse_json_dict_setting(settings, "ams_tray_drift_json"),
            state.get("serial_number"),
            pair[0],
            pair[1],
            state.get("printer_id"),
            enabled=_bool_set(settings, "ams_tray_drift_enabled", True),
        )
        row.update(raw_g=round(raw, 2), planned_g=round(adjusted, 2), after_g=max(0, delta),
                   shortfall_g=max(0, -delta), risk=classify_runout_risk(delta, margin)["level"] if adjusted else "safe",
                   source=mode)
        if learned_reserve_g > 0:
            row["learned_reserve_g"] = learned_reserve_g
    if layer_tools and any(str(value or "").strip("0") for value in (session.task_id, session.subtask_id)):
        attach_layers(session, factors, layer_tools, rows)
    return dict(nozzle_mm=getattr(parsed, "nozzle_mm", None), job=session.print_db_id,
                plate=session.plate_idx, skipped=sorted(session.skipped_objects),
                title=session.subtask_name, layers=session.total_layers, state=state["gcode_state"], serial=state.get("serial_number") or "",
                task=str(session.task_id or state.get("task_id") or ""),
                subtask=str(session.subtask_id or state.get("subtask_id") or ""),
                captured=int(time.time()*1000), rows=rows)


async def set_forecast(hub, printer_id, slot_id, spool_id, entry):
    from ..db import get_db
    from .active_feed import save_feed

    session = hub._active_session
    if not active(session, hub.state) or session.printer_id != printer_id or slot_id not in range(4):
        return False
    if entry.get("job") and entry["job"] != session.print_db_id:
        return False
    ids = [(entry.get(k), getattr(session, k+"_id") or hub.state.get(k+"_id")) for k in ("task", "subtask")]
    known = [(a, b) for a,b in ids if a and a != "0"]
    if (not known and not entry.get("job")) or any(str(a) != str(b) for a,b in known):
        return False
    grams = entry.get("grams")
    if grams is not None and (type(grams) not in (int, float) or not 0 <= grams <= 10000):
        return False
    conn = await get_db()
    try:
        row = await (await conn.execute("SELECT spool_id FROM slot_assignments WHERE printer_id=? AND ams_id=0 AND slot_id=?",
                                        (printer_id, slot_id))).fetchone()
    finally:
        await conn.close()
    if not row or row[0] != spool_id or session is not hub._active_session or session.finalized:
        return False
    if grams is None:
        session.forecast_grams.pop((0,slot_id), None)
    else:
        session.forecast_grams[0,slot_id] = (spool_id, round(grams,2))
    await save_feed(session)
    await hub.broadcast("refresh")
    return True


async def measured_entries(conn, session, trays, default_cost, started):
    """The percentage drop already includes purge and startup. Never calibrate it twice."""
    from ..bambu_hardware import format_slot_label
    from ..bambu_cloud import hex6
    from ..db import format_spool_display_name, format_spool_filament_label

    entries = []
    for pair in set(session.active_trays_seen):
        initial = session.start_remaining.get(pair)
        tray = trays.get(f"{pair[0]}:{pair[1]}") or {}
        end = tray.get("remain")
        sid = session.slot_snapshot.get(pair)
        if (not sid or not initial or type(end) is not int or not 0 < end < initial <= 100
                or tray.get("present") is False or sid in session.finished_swap_spools
                or any(bay == pair and other != sid for _, bay, other in session.assign_log)):
            continue
        spool = await (await conn.execute("""
            SELECT s.* FROM spools s JOIN slot_assignments a ON a.spool_id=s.id
            WHERE s.id=? AND s.archived=0 AND a.printer_id=? AND a.ams_id=? AND a.slot_id=?
            AND (s.last_weighed_at IS NULL OR datetime(s.last_weighed_at)<datetime(?))
        """, (sid, session.printer_id, *pair, started))).fetchone()
        if (not spool or not session.accepts_spool(pair, spool, tray.get("tray_type"))
                or (not session.ignore_tags and tag_conflict(tray, dict(spool))) or not spool["label_weight"]):
            continue
        grams = round((initial-end) * spool["label_weight"] / 100, 2)
        price = spool["cost_per_kg"] if spool["cost_per_kg"] is not None else default_cost
        entries.append(dict(ams_id=pair[0], slot_id=pair[1], spool_id=sid, grams=grams,
            slot_label=format_slot_label(*pair, session.ams_type), filament_type=spool["material"],
            color=hex6(spool["rgba"]), spool_name=format_spool_display_name(spool),
            filament_label=format_spool_filament_label(spool), cost_pln=round(grams * price / 1000, 2),
            accounting=dict(source="ams_remain", start_pct=initial, end_pct=end, total_deducted_g=grams)))
    return entries
