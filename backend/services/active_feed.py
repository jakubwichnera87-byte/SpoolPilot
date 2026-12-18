"""Recover physical reel use for one open print, independently of current slot assignments."""
from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from ..db import get_db

if TYPE_CHECKING:
    from ..printer_hub import ActivePrintSession

logger = logging.getLogger(__name__)


def _revision(session: ActivePrintSession) -> tuple:
    # Histories are append-only. A temperature or progress frame must not
    # serialize an entire multi-colour job, let alone write it to the SD card.
    return (
        tuple((k, tuple(v.items())) for k, v in session.feed_tags.items()),
        session.subtask_id, session.task_id, tuple(session.feed_materials.items()), len(session.tray_log), len(session.assign_log), tuple(session.slot_snapshot.items()), tuple(session.forecast_grams.items()),
        tuple(session.ams_mapping), session.mapping_from_command, session.live_ams_swaps,
        tuple(sorted(session.observed_nozzles)), session.saw_flow_cali, session.saw_prepare_stages, len(session.mid_print_swaps),
    )


def _encode(session: ActivePrintSession) -> str:
    return json.dumps({
        "version": 1,
        "tags": [[*key, value] for key, value in session.feed_tags.items()],
        "remain": [[*key, value] for key, value in session.start_remaining.items()],
        "materials": [[*key, value] for key, value in session.feed_materials.items()],
        "slots": [[*key, sid] for key, sid in session.slot_snapshot.items()],
        "feed": [[layer, *key] for layer, key in session.tray_log],
        "changes": [[layer, *key, sid] for layer, key, sid in session.assign_log],
        "forecasts": [[*pair, sid, g] for pair, (sid, g) in session.forecast_grams.items()],
        "mapping": session.ams_mapping,
        "from_command": session.mapping_from_command,
        "switches": session.live_ams_swaps,
        "nozzles": sorted(session.observed_nozzles),
        "flow": session.saw_flow_cali,
        "prepared": session.saw_prepare_stages,
        "swaps": session.mid_print_swaps,
        "finished": sorted(session.finished_swap_spools),
    }, separators=(",", ":"))


async def save_feed(session: ActivePrintSession) -> None:
    """Serialize concurrent slot edits and telemetry. Retry failed writes on the next report."""
    if not session.print_db_id or not session.printer_id or session.finalized:
        return
    if session.feed_revision == _revision(session):
        return
    async with session.feed_lock:
        revision = _revision(session)
        if session.finalized or session.feed_revision == revision:
            return
        try:
            payload = _encode(session)
            conn = await get_db()
            try:
                await conn.execute(
                    "UPDATE prints SET active_feed_json = ?, reported_task_id = COALESCE(reported_task_id, ?), "
                    "subtask_id = CASE WHEN COALESCE(subtask_id,'') IN ('','0') THEN COALESCE(?,subtask_id) "
                    "ELSE subtask_id END WHERE id = ? AND printer_id = ? "
                    "AND status IN ('printing', 'finalizing') AND grams_deducted = 0",
                    (payload, session.task_id if session.task_id not in ("0", "") else None,
                     session.subtask_id if session.subtask_id not in ("0", "") else None,
                     session.print_db_id, session.printer_id),
                )
                await conn.commit()
                session.feed_revision = revision
            finally:
                await conn.close()
        except Exception:
            logger.warning("Could not save reel changes for print %s", session.print_db_id, exc_info=True)


def restore_feed(session: ActivePrintSession, raw: str | None) -> None:
    """Load all or nothing. Older databases have no saved timeline."""
    if not raw:
        return
    try:
        data = json.loads(raw)
        if data["version"] != 1:
            return
        session.feed_tags = {(int(a), int(b)): dict(v) for a,b,v in data.get("tags", [])}
        session.start_remaining = {(int(a), int(b)): int(v) for a,b,v in data.get("remain", [])}
        materials = {(int(a), int(b)): str(value) for a, b, value in data.get("materials", [])}
        slots = {(int(a), int(b)): int(sid) for a, b, sid in data["slots"]}
        feed = [(int(layer), (int(a), int(b))) for layer, a, b in data["feed"]]
        changes = [(int(layer), (int(a), int(b)), int(sid)) for layer, a, b, sid in data["changes"]]
        mapping = [int(item) for item in data["mapping"]]
        finished = {int(sid) for sid in data["finished"]}
        swaps = [dict(item) for item in data["swaps"]]
        nozzles = {float(mm) for mm in data.get("nozzles", [])}
        switches = int(data["switches"])
        from_command, flow, prepared = data["from_command"], data["flow"], data["prepared"]
    except (KeyError, TypeError, ValueError, OverflowError):
        logger.warning("Ignoring invalid reel history for print %s", session.print_db_id)
        return

    try:
        session.forecast_grams = {(0, b): (sid, g) for a,b,sid,g in data.get("forecasts", [])
                                  if a == 0 and b in range(4) and type(sid) is int and 0 <= g <= 10000}
    except (ValueError, TypeError):
        session.forecast_grams = {}
    session.feed_materials = materials
    session.slot_snapshot = slots
    session.tray_log = feed
    session.active_trays_seen = list(dict.fromkeys(key for _, key in feed))
    session.assign_log = changes
    session.mid_print_swaps = swaps
    session.finished_swap_spools = finished
    session.observed_nozzles = nozzles
    session.live_ams_swaps = switches
    session.saw_flow_cali = bool(flow)
    session.saw_prepare_stages = bool(prepared)
    if mapping:
        session.ams_mapping = mapping
        session.mapping_from_command = bool(from_command)
    session.feed_revision = _revision(session)


def mobile_feed(raw):
    """Share only reel numbers and materials, never a path or the raw session log."""
    if not raw:
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("version") != 1 or data.get("swaps"):
            return {}
        materials = {(int(a), int(b)): str(m)[:80] for a, b, m in data.get("materials", [])}
        slots = {(int(a), int(b)): int(sid) for a, b, sid in data["slots"]}
        ambiguous = {(int(a), int(b)) for a,b,v in data.get("tags", []) if dict(v).get("changed")}
        changed = ambiguous | {(int(a), int(b)) for _, a, b, sid in data["changes"]
                   if slots.get((int(a), int(b))) != int(sid)}
        return {f"{a}:{b}": {"id": sid, "material": materials.get((a, b), "")}
                for (a, b), sid in slots.items() if sid > 0 and (a, b) not in changed}
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return {}
