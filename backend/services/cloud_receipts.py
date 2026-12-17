"""Reconcile a delayed in-print phone observation with untouched Cloud entries."""
from collections import defaultdict, deque
import json

from ..bambu_cloud import material_conflict, weighed_after_print, format_spool_display_name, format_spool_filament_label


async def apply_observation(conn, task_id, mapping, serial):
    job = await (await conn.execute(
        """SELECT j.*, p.serial_number FROM prints j LEFT JOIN printers p ON p.id=j.printer_id
           WHERE j.cloud_task_id=? AND j.source='cloud' AND j.status='completed'""", (task_id,))).fetchone()
    if not job or (serial and serial != str(job["serial_number"] or "").strip().upper()):
        return 0
    rows = json.loads(job["slot_breakdown_json"] or "[]")
    if not rows or any(not isinstance(r, dict) or r.get("history_spool_id") for r in rows):
        return 0
    # Match each original receipt once, before changing any ID. An A↔B
    # exchange must not pick up a receipt already moved from A to B.
    receipts = defaultdict(deque)
    for receipt in await conn.execute_fetchall(
            "SELECT * FROM spool_usage_logs WHERE print_id=? ORDER BY id", (job["id"],)):
        if receipt["source"] not in ("cloud", "cloud_pre_weigh"):
            return 0
        receipts[receipt["spool_id"], round(receipt["grams_used"] * 100)].append(receipt)
    changes = []
    deltas = defaultdict(int)
    fallback = await (await conn.execute("SELECT value FROM settings WHERE key='default_cost_per_kg'")).fetchone()
    for row in rows:
        grams = float(row.get("grams") or 0)
        if grams <= 0:
            continue
        old = row.get("spool_id")
        cents = round(grams * 100)
        receipt = None
        if old:
            queue = receipts[old, cents]
            if not queue:
                return 0
            receipt = queue.popleft()
        key = f'{row.get("ams_id")}:{row.get("slot_id")}'
        new = mapping.get(key)
        if not new or new == old or (not old and not row.get("awaiting_assignment")):
            continue
        target = await (await conn.execute("SELECT * FROM spools WHERE id=?", (new,))).fetchone()
        if not target or material_conflict(row.get("filament_type"), target["material"]):
            continue
        if old:
            prev = await (await conn.execute("SELECT last_weighed_at FROM spools WHERE id=?", (old,))).fetchone()
            if receipt["source"] != "cloud_pre_weigh" and not weighed_after_print(prev[0], job["completed_at"]):
                deltas[old] -= cents
        measured = weighed_after_print(target["last_weighed_at"], job["completed_at"])
        if not measured:
            deltas[new] += cents
        price = target["cost_per_kg"]
        if price is None:
            price = float(fallback[0] if fallback else 60)
        cost = round(grams / 1000 * price, 2)
        row.update(spool_id=new, spool_name=format_spool_display_name(target),
                   filament_label=format_spool_filament_label(target), cost_pln=cost)
        row.pop("awaiting_assignment", None)
        changes.append((receipt, new, cost, "cloud_pre_weigh" if measured else "cloud", grams))
    if not changes or any(receipts.values()):
        return 0
    for sid, delta in deltas.items():
        await conn.execute(
            """UPDATE spools SET weight_used=ROUND(MAX(0,COALESCE(weight_used,0)+?),2),
               grams_used_since_last_weigh=ROUND(MAX(0,COALESCE(grams_used_since_last_weigh,0)+?),2),
               updated_at=datetime('now') WHERE id=?""", (delta/100, delta/100, sid))
    for receipt, sid, cost, source, grams in changes:
        if receipt:
            await conn.execute("UPDATE spool_usage_logs SET spool_id=?,cost_pln=?,source=? WHERE id=?",
                               (sid, cost, source, receipt["id"]))
        else:
            await conn.execute(
                """INSERT INTO spool_usage_logs(spool_id,print_id,printer_id,print_title,grams_used,
                   cost_pln,status,source,created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                (sid, job["id"], job["printer_id"], job["title"], grams, cost,
                 job["status"], source, job["completed_at"]))
    await conn.execute("UPDATE prints SET slot_breakdown_json=?,cost_pln=?,grams_deducted=1 WHERE id=?",
                       (json.dumps(rows), round(sum(float(r.get("cost_pln") or 0) for r in rows), 2), job["id"]))
    return len(changes)
