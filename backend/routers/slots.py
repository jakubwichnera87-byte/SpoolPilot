"""SpoolPilot API router: slots."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field
from ..services.slot_forecast import set_forecast, tags, tag_conflict
from ..bambu_cloud import material_conflict

from ..services.active_feed import save_feed
from ..core import *  # noqa: F401, F403

router = APIRouter()


@router.post("/api/slots/assign")
async def assign_slot(payload: SlotAssignRequest):
    is_ext_slot = (int(payload.ams_id), int(payload.slot_id)) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur_s = await conn.execute("SELECT id, archived, tag_uid, tray_uuid, material FROM spools WHERE id = ? AND archived = 0", (int(payload.spool_id),))
        reel = await cur_s.fetchone()
        if reel is None:
            raise HTTPException(status_code=404, detail="Spool not found")

        if payload.printer_id is not None:
            cur_p = await conn.execute("SELECT id FROM printers WHERE id = ? LIMIT 1", (int(payload.printer_id),))
        else:
            cur_p = await conn.execute("SELECT id FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        if not pr:
            raise HTTPException(status_code=400, detail="No printer configured")

        pr_id = int(pr["id"])
        if payload.expected_owner_id is not None:
            owner = (await _other_mounts(conn, pr_id)).get(int(payload.spool_id))
            if (owner["printer_id"] if owner else 0) != payload.expected_owner_id:
                raise HTTPException(status_code=412, detail="Spool moved to another printer. Review the current mounts.")
        if payload.link_tag or payload.link_uuid:
            link = {"tag_uid": payload.link_tag, "tray_uuid": payload.link_uuid}
            ids = tags(link)
            live = (hub.state.get("ams_trays") or {}).get(f"{payload.ams_id}:{payload.slot_id}", {}) if hub.state.get("printer_id") == pr_id else {}
            if (not ids or not set(filter(None, link.values())).issubset(ids)
                    or (tags(dict(reel)) and tag_conflict(link, dict(reel)))
                    or (tags(live) and tag_conflict(live, link))
                    or material_conflict(live.get("tray_type"), reel["material"])):
                raise HTTPException(412, "RFID or material changed")
            for identifier in ids:
                taken = await (await conn.execute(
                    "SELECT id FROM spools WHERE id!=? AND (UPPER(tag_uid)=? OR UPPER(tray_uuid)=?)",
                    (payload.spool_id, identifier, identifier))).fetchone()
                if taken:
                    raise HTTPException(412, "RFID already linked")
            await conn.execute("UPDATE spools SET tag_uid=?, tray_uuid=?, is_rfid=1, updated_at=datetime('now') WHERE id=?",
                               (payload.link_tag or None, payload.link_uuid or None, payload.spool_id))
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
                await save_feed(sess_a)
        except (TypeError, ValueError, AttributeError):
            pass
    # Always reload: moving the spool OUT of the external holder (into an AMS slot) also clears
    # printers.mounted_spool_id, and the hub's cached mounted spool would otherwise keep pointing at it.
    await hub.reload_active_printer_meta()
    await hub.broadcast("refresh")
    return {"ok": True}


@router.post("/api/slots/unassign")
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


@router.post("/api/printer/mount-spool")
async def mount_spool_on_printer(payload: MountSpoolRequest):
    """Mount or unmount a spool on the active printer's External Spool holder (used by non-AMS PC & Android UI)."""
    sid = int(payload.spool_id) if payload.spool_id and int(payload.spool_id) > 0 else None
    conn = await get_db()
    try:
        if payload.printer_id is not None:
            cur_p = await conn.execute("SELECT id FROM printers WHERE id = ? LIMIT 1", (int(payload.printer_id),))
        else:
            cur_p = await conn.execute("SELECT id FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        if not pr:
            raise HTTPException(status_code=400, detail="No active printer configured")
        pr_id = int(pr["id"])
        if sid is not None:
            cur_s = await conn.execute("SELECT id FROM spools WHERE id = ? AND archived = 0 LIMIT 1", (sid,))
            if not await cur_s.fetchone():
                raise HTTPException(status_code=404, detail="Spool not found")
            await _release_spool_from_other_slots(conn, sid, pr_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
            await conn.execute(
                "UPDATE printers SET mounted_spool_id = ?, updated_at = datetime('now') WHERE id = ?",
                (sid, pr_id),
            )
            await conn.execute(
                """
                INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock, updated_at)
                VALUES (?, ?, ?, ?, 0, datetime('now'))
                ON CONFLICT(printer_id, ams_id, slot_id) DO UPDATE
                SET spool_id = excluded.spool_id, manual_lock = 0, updated_at = datetime('now')
                """,
                (pr_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, sid),
            )
        else:
            await conn.execute(
                "UPDATE printers SET mounted_spool_id = NULL, updated_at = datetime('now') WHERE id = ?",
                (pr_id,),
            )
            await conn.execute(
                "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                (pr_id, EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID),
            )
        await conn.commit()
    finally:
        await conn.close()
    await hub.reload_active_printer_meta()
    await hub.broadcast("refresh")
    return {"ok": True, "mounted_spool_id": sid}


@router.post("/api/ams/sync-now")
async def sync_ams_now(payload: AmsSyncNowRequest | None = None):
    """Force an immediate Bambu AMS / External slot sync (works over Bambu Cloud MQTT without LAN-Only AND LAN MQTT)."""
    req = payload or AmsSyncNowRequest()
    res = await hub.resync_slots_from_live_trays(
        unlock_slots=bool(req.unlock_slots),
        request_pushall=bool(req.request_pushall),
    )
    await hub.broadcast("refresh")
    return res


class ForecastInput(BaseModel):
    printer_id: int
    job: int
    spool_id: int
    slot_id: int = Field(ge=0, le=3)
    grams: float | None = Field(ge=0, le=10000)


@router.post("/api/slots/forecast")
async def update_forecast(payload: ForecastInput):
    if not await set_forecast(hub, payload.printer_id, payload.slot_id, payload.spool_id, payload.model_dump()):
        raise HTTPException(412, "Job or reel has changed")
    return {"ok": True}
