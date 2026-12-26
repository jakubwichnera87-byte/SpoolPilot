"""SpoolPilot API router: slots."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field
from ..services.slot_forecast import set_forecast, tags, tag_conflict
from ..bambu_cloud import material_conflict

from ..services.lan_pro import build_virtual_rfid_from_spool
from ..services.active_feed import save_feed
from ..core import *  # noqa: F401, F403

router = APIRouter()


@router.post("/api/slots/assign")
async def assign_slot(payload: SlotAssignRequest):
    is_ext_slot = (int(payload.ams_id), int(payload.slot_id)) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
    dryer_mode = payload.dryer_feed if not is_ext_slot else None
    eff_manual_lock = True if dryer_mode is True else bool(payload.manual_lock)
    pr_id = 0
    spool_dict_for_rfid: dict[str, Any] = {}
    was_bypassed = False
    is_bypassed_now = False
    ov_k = ""

    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur_s = await conn.execute("SELECT * FROM spools WHERE id = ? AND archived = 0", (int(payload.spool_id),))
        reel = await cur_s.fetchone()
        if reel is None:
            raise HTTPException(status_code=404, detail="Spool not found")
        spool_dict_for_rfid = dict(reel)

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
        # Never link the physical spindle's RFID tag to a dryer-fed spool when Dryer Bypass is being enabled.
        if (payload.link_tag or payload.link_uuid) and dryer_mode is not True:
            link = {"tag_uid": payload.link_tag, "tray_uuid": payload.link_uuid}
            ids = tags(link)
            live = (hub.state.get("ams_trays") or {}).get(f"{payload.ams_id}:{payload.slot_id}", {}) if hub.state.get("printer_id") == pr_id else {}
            if (not ids or not set(filter(None, link.values())).issubset(ids)
                    or (tags(spool_dict_for_rfid) and tag_conflict(link, spool_dict_for_rfid))
                    or (tags(live) and tag_conflict(live, link))
                    or material_conflict(live.get("tray_type"), reel["material"])):
                raise HTTPException(412, "RFID or material changed")
            archived_owners: set[int] = set()
            for identifier in ids:
                rows_taken = await (await conn.execute(
                    "SELECT id, archived FROM spools WHERE id!=? AND (UPPER(tag_uid)=? OR UPPER(tray_uuid)=?)",
                    (payload.spool_id, identifier, identifier))).fetchall()
                for taken in rows_taken:
                    if int(taken["archived"] or 0) == 0:
                        raise HTTPException(412, "RFID already linked")
                    archived_owners.add(int(taken["id"]))
            for arch_id in archived_owners:
                await conn.execute(
                    "UPDATE spools SET tag_uid=NULL, tray_uuid=NULL, is_rfid=0, updated_at=datetime('now') WHERE id=? AND archived=1",
                    (arch_id,),
                )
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
            (pr_id, payload.ams_id, payload.slot_id, payload.spool_id, 1 if eff_manual_lock else 0),
        )
        if is_ext_slot:
            await conn.execute(
                "UPDATE printers SET mounted_spool_id = ?, updated_at = datetime('now') WHERE id = ?",
                (int(payload.spool_id), pr_id),
            )
        ov_all = await _load_ams_slot_overrides(conn)
        ov_k = f"{pr_id}:{int(payload.ams_id)}:{int(payload.slot_id)}"
        ov_dirty = False
        # Clean up any stale dryer_feed entry on another slot that used to point at this moved spool.
        for stale_k in [
            k for k, v in ov_all.items()
            if k != ov_k and isinstance(v, dict)
            and str(v.get("mode") or "").lower() == "dryer_feed"
            and int(v.get("dryer_spool_id") or 0) == int(payload.spool_id)
        ]:
            ov_all.pop(stale_k, None)
            ov_dirty = True

        prev_ov = ov_all.get(ov_k) if isinstance(ov_all.get(ov_k), dict) else None
        was_bypassed = bool(prev_ov and str(prev_ov.get("mode") or "").lower() == "dryer_feed")

        if dryer_mode is True:
            ov_all[ov_k] = {
                "mode": "dryer_feed",
                "dryer_spool_id": int(payload.spool_id),
                "printer_id": pr_id,
                "ams_id": int(payload.ams_id),
                "slot_id": int(payload.slot_id),
                "lan_rfid_disabled": bool((prev_ov or {}).get("lan_rfid_disabled", False)),
                "lan_profile_pushed": bool((prev_ov or {}).get("lan_profile_pushed", False)),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            ov_dirty = True
            is_bypassed_now = True
        elif dryer_mode is False:
            if ov_k in ov_all:
                ov_all.pop(ov_k, None)
                ov_dirty = True
            is_bypassed_now = False
        else:
            if ov_k in ov_all and isinstance(ov_all[ov_k], dict):
                ov_all[ov_k]["dryer_spool_id"] = int(payload.spool_id)
                ov_dirty = True
                is_bypassed_now = str(ov_all[ov_k].get("mode") or "").lower() == "dryer_feed"

        if ov_dirty:
            await _save_ams_slot_overrides(conn, ov_all)
        await conn.commit()
    finally:
        await conn.close()

    # Automatic LAN-Only hardware RFID unlock & Virtual RFID push (zero writes in Cloud-Safe mode).
    same_pr = (
        int(hub.state.get("printer_id") or 0) == pr_id
        and str(hub.state.get("driver_type") or "bambu").lower() == "bambu"
    )
    can_lan_write = bool(same_pr and not hub.is_mqtt_write_restricted())
    lan_hardware_override = False
    lan_rfid_restored = False

    if not is_ext_slot and dryer_mode is True and can_lan_write:
        ok_rfid = await hub.send_ams_user_setting(
            ams_id=int(payload.ams_id),
            tray_read_option=False,
            startup_read_option=False,
        )
        vrfid = build_virtual_rfid_from_spool(spool_dict_for_rfid)
        ok_fil = await hub.send_ams_filament_setting(
            ams_id=int(payload.ams_id),
            tray_id=int(payload.slot_id),
            tray_info_idx=vrfid["tray_info_idx"],
            tray_color_rgba=vrfid["tray_color"],
            nozzle_temp_min=vrfid["nozzle_temp_min"],
            nozzle_temp_max=vrfid["nozzle_temp_max"],
            tray_type=vrfid["tray_type"],
        )
        lan_hardware_override = bool(ok_rfid or ok_fil)
        if lan_hardware_override:
            conn_ov = await get_db()
            try:
                ov_now = await _load_ams_slot_overrides(conn_ov)
                if isinstance(ov_now.get(ov_k), dict):
                    ov_now[ov_k]["lan_rfid_disabled"] = bool(ok_rfid)
                    ov_now[ov_k]["lan_profile_pushed"] = bool(ok_fil)
                    await _save_ams_slot_overrides(conn_ov, ov_now)
                    await conn_ov.commit()
            finally:
                await conn_ov.close()
    elif not is_ext_slot and dryer_mode is False and was_bypassed and can_lan_write:
        if not hub.has_any_bypass_on_ams(pr_id, int(payload.ams_id)):
            lan_rfid_restored = await hub.send_ams_user_setting(
                ams_id=int(payload.ams_id),
                tray_read_option=True,
                startup_read_option=True,
            )
        await hub.send_ams_get_rfid(int(payload.ams_id), int(payload.slot_id))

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
            last_idx_a: int | None = None
            last_sid_a: int | None = None
            for idx_a in range(len(sess_a.assign_log) - 1, -1, -1):
                _lay_a, _tp_a, _sid_a = sess_a.assign_log[idx_a]
                if _tp_a == pair_a:
                    last_idx_a = idx_a
                    last_sid_a = int(_sid_a)
                    break
            prev_sid_a = last_sid_a if last_sid_a is not None else sess_a.slot_snapshot.get(pair_a)
            if prev_sid_a is None or int(prev_sid_a) != new_sid_a:
                # If the latest mid-print assignment for this slot pointed to an accidental duplicate
                # that was deleted/archived (not a legitimately finished mid-print swap spool), replace
                # that dead entry in place to preserve the original swap layer with zero uncharged gap.
                replaced_dead = False
                if last_idx_a is not None and last_sid_a is not None and last_sid_a not in sess_a.finished_swap_spools:
                    conn_chk = await get_db()
                    try:
                        r_prev = await (await conn_chk.execute(
                            "SELECT archived FROM spools WHERE id = ?", (last_sid_a,)
                        )).fetchone()
                    finally:
                        await conn_chk.close()
                    if r_prev is None or int(r_prev["archived"] or 0) != 0:
                        orig_lay_a = int(sess_a.assign_log[last_idx_a][0])
                        sess_a.assign_log[last_idx_a] = (orig_lay_a, pair_a, new_sid_a)
                        replaced_dead = True
                if not replaced_dead:
                    sess_a.assign_log.append((cur_layer_a, pair_a, new_sid_a))
                await save_feed(sess_a)
        except (TypeError, ValueError, AttributeError):
            pass
    # Always reload: moving the spool OUT of the external holder (into an AMS slot) also clears
    # printers.mounted_spool_id, and the hub's cached mounted spool would otherwise keep pointing at it.
    await hub.reload_active_printer_meta()
    await hub.broadcast("refresh")
    return {
        "ok": True,
        "dryer_feed": is_bypassed_now,
        "lan_hardware_override": lan_hardware_override,
        "lan_rfid_restored": lan_rfid_restored,
        "cloud_safe": not can_lan_write,
    }


@router.post("/api/slots/unassign")
async def unassign_slot(payload: SlotUnassignRequest):
    is_ext_slot = (int(payload.ams_id), int(payload.slot_id)) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
    had_pr = False
    pr_id = 0
    was_bypassed = False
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
                prev_ov = ov_all.pop(ov_k, None)
                was_bypassed = bool(isinstance(prev_ov, dict) and str(prev_ov.get("mode") or "").lower() == "dryer_feed")
                await _save_ams_slot_overrides(conn, ov_all)
            await conn.commit()
    finally:
        await conn.close()

    lan_rfid_restored = False
    if (
        had_pr
        and was_bypassed
        and not is_ext_slot
        and int(hub.state.get("printer_id") or 0) == pr_id
        and str(hub.state.get("driver_type") or "bambu").lower() == "bambu"
        and not hub.is_mqtt_write_restricted()
    ):
        if not hub.has_any_bypass_on_ams(pr_id, int(payload.ams_id)):
            lan_rfid_restored = await hub.send_ams_user_setting(
                ams_id=int(payload.ams_id),
                tray_read_option=True,
                startup_read_option=True,
            )
        await hub.send_ams_get_rfid(int(payload.ams_id), int(payload.slot_id))

    if had_pr and is_ext_slot:
        await hub.reload_active_printer_meta()
    await hub.broadcast("refresh")
    return {"ok": True, "lan_rfid_restored": lan_rfid_restored}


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
