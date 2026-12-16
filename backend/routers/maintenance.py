"""SpoolPilot API router: maintenance."""

from __future__ import annotations

from fastapi import APIRouter

from ..core import *  # noqa: F401, F403

router = APIRouter()


@router.get("/api/maintenance")
async def get_maintenance(printer_id: int | None = None):
    conn = await get_db()
    try:
        if printer_id is not None:
            cur_p = await conn.execute("SELECT * FROM printers WHERE id = ? LIMIT 1", (int(printer_id),))
            pr = await cur_p.fetchone()
            if not pr:
                raise HTTPException(status_code=404, detail="Printer not found")
        else:
            cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 LIMIT 1")
            pr = await cur_p.fetchone()
            if not pr:
                return {"total_hours": 0.0, "offset_hours": 0.0, "runtime_hours": 0.0, "items": [], "logs": []}
        pid = int(pr["id"])
        total_h = _compute_printer_total_hours(pr)
        offset_h = round(float(pr["print_hours_offset"] or 0.0), 2)
        runtime_h = round(float(pr["runtime_seconds"] or 0.0) / 3600.0, 2)

        cur_items = await conn.execute(
            "SELECT * FROM maintenance_items WHERE printer_id = ? ORDER BY interval_hours ASC, id ASC",
            (pid,),
        )
        items = [_serialize_maintenance_item(r, total_h) for r in await cur_items.fetchall()]

        cur_logs = await conn.execute(
            "SELECT * FROM maintenance_logs WHERE printer_id = ? ORDER BY performed_at DESC, id DESC LIMIT 60",
            (pid,),
        )
        logs = [dict(r) for r in await cur_logs.fetchall()]
        return {
            "printer_id": pid,
            "total_hours": total_h,
            "offset_hours": offset_h,
            "runtime_hours": runtime_h,
            "items": items,
            "logs": logs,
        }
    finally:
        await conn.close()


async def _record_maintenance(
    item_id: int,
    payload: MaintenancePerformRequest,
    *,
    performed_at: datetime | None = None,
    observed_hours: float | None = None,
    printer_id: int | None = None,
):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        op_id = (payload.op_id or "").strip()
        if op_id:
            prior = await conn.execute("SELECT 1 FROM processed_sync_ops WHERE op_id = ?", (op_id,))
            if await prior.fetchone():
                return {"ok": True, "deduplicated": True}
        cur_i = await conn.execute("SELECT * FROM maintenance_items WHERE id = ?", (item_id,))
        item = await cur_i.fetchone()
        if not item or (printer_id is not None and int(item["printer_id"]) != printer_id):
            raise HTTPException(status_code=404, detail="Maintenance task not found")

        cur_p = await conn.execute("SELECT * FROM printers WHERE id = ?", (item["printer_id"],))
        pr = await cur_p.fetchone()
        total_h = _compute_printer_total_hours(pr)
        if observed_hours is not None:
            total_h = min(total_h, max(0.0, observed_hours))
        now = datetime.now(timezone.utc)
        event = min(now, performed_at) if performed_at else now
        stamp = event.strftime("%Y-%m-%d %H:%M:%S")

        # A late offline log belongs in the journal. Keep a newer service baseline intact.
        previous = _parse_drying_dt(item["last_performed_at"])
        if not previous or event >= previous:
            await conn.execute(
                "UPDATE maintenance_items SET last_performed_at = ?, last_performed_hours = ? WHERE id = ?",
                (stamp, total_h, item_id),
            )
        await conn.execute(
            """
            INSERT INTO maintenance_logs (maintenance_item_id, printer_id, item_name, performed_at, hours_at_maintenance, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (item_id, item["printer_id"], item["name"], stamp, total_h, (payload.notes or "").strip() or None),
        )
        if op_id:
            await conn.execute("INSERT INTO processed_sync_ops (op_id) VALUES (?)", (op_id,))
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True, "hours_at_maintenance": total_h}
    finally:
        await conn.close()


@router.post("/api/maintenance/{item_id}/perform")
async def perform_maintenance_item(item_id: int, payload: MaintenancePerformRequest):
    return await _record_maintenance(item_id, payload)


@router.post("/api/maintenance")
async def create_maintenance_item(payload: MaintenanceCreateRequest):
    if not payload.name.strip():
        raise HTTPException(status_code=422, detail="A task name is required")
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        op_id = (payload.op_id or "").strip()
        if op_id:
            prior = await (await conn.execute(
                "SELECT created_maintenance_id FROM processed_sync_ops WHERE op_id = ?", (op_id,)
            )).fetchone()
            if prior:
                return {"ok": True, "id": prior["created_maintenance_id"], "deduplicated": True}
        if payload.printer_id is not None:
            cur_p = await conn.execute("SELECT * FROM printers WHERE id = ? LIMIT 1", (int(payload.printer_id),))
        else:
            cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 LIMIT 1")
        pr = await cur_p.fetchone()
        if not pr:
            raise HTTPException(status_code=400, detail="No printer configured")
        total_h = _compute_printer_total_hours(pr)
        if payload.current_hours is not None:
            total_h = min(total_h, payload.current_hours)
        cur_ins = await conn.execute(
            """
            INSERT INTO maintenance_items (printer_id, name, description, interval_hours, icon, enabled, last_performed_hours)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (int(pr["id"]), payload.name.strip(), payload.description.strip(), max(1.0, payload.interval_hours), payload.icon or "🔧", total_h),
        )
        new_id = int(cur_ins.lastrowid or 0)
        if op_id:
            await conn.execute(
                "INSERT INTO processed_sync_ops (op_id,created_maintenance_id) VALUES (?,?)", (op_id, new_id)
            )
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "id": new_id}


@router.patch("/api/maintenance/{item_id}")
async def update_maintenance_item(item_id: int, payload: MaintenanceUpdateRequest):
    return await _update_maintenance_item(item_id, payload)


async def _update_maintenance_item(
    item_id: int, payload: MaintenanceUpdateRequest, *, printer_id: int | None = None, op_id: str | None = None,
):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        if op_id:
            prior = await conn.execute("SELECT 1 FROM processed_sync_ops WHERE op_id = ?", (op_id,))
            if await prior.fetchone():
                return {"ok": True, "deduplicated": True}
        cur = await conn.execute("SELECT * FROM maintenance_items WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row or (printer_id is not None and int(row["printer_id"]) != printer_id):
            raise HTTPException(status_code=404, detail="Maintenance item not found")
        new_name = payload.name.strip() if (payload.name and payload.name.strip()) else row["name"]
        new_desc = payload.description.strip() if payload.description is not None else row["description"]
        new_int = max(1.0, float(payload.interval_hours)) if payload.interval_hours is not None else float(row["interval_hours"])
        new_icon = payload.icon.strip() if (payload.icon and payload.icon.strip()) else row["icon"]
        new_en = (1 if payload.enabled else 0) if payload.enabled is not None else int(row["enabled"])
        await conn.execute(
            """
            UPDATE maintenance_items
            SET name = ?, description = ?, interval_hours = ?, icon = ?, enabled = ?
            WHERE id = ?
            """,
            (new_name, new_desc, new_int, new_icon, new_en, item_id),
        )
        if op_id:
            await conn.execute("INSERT INTO processed_sync_ops (op_id) VALUES (?)", (op_id,))
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "id": item_id, "interval_hours": new_int}


@router.delete("/api/maintenance/{item_id}")
async def delete_maintenance_item(item_id: int):
    conn = await get_db()
    try:
        await conn.execute("DELETE FROM maintenance_items WHERE id = ?", (item_id,))
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True}


@router.patch("/api/printer/hours-offset")
async def update_hours_offset(payload: PrinterHoursOffsetRequest):
    conn = await get_db()
    try:
        if payload.printer_id is not None:
            cur = await conn.execute(
                "UPDATE printers SET print_hours_offset = ?, updated_at = datetime('now') WHERE id = ?",
                (max(0.0, payload.print_hours_offset), int(payload.printer_id)),
            )
            if (cur.rowcount or 0) == 0:
                raise HTTPException(status_code=404, detail="Printer not found")
        else:
            await conn.execute(
                "UPDATE printers SET print_hours_offset = ?, updated_at = datetime('now') WHERE is_active = 1",
                (max(0.0, payload.print_hours_offset),),
            )
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True}
    finally:
        await conn.close()


