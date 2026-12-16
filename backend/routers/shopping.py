"""SpoolPilot API router: shopping."""

from __future__ import annotations

import json

from fastapi import APIRouter

from ..stock_rules import stored_reserves

from ..core import *  # noqa: F401, F403

router = APIRouter()


@router.get("/api/shopping-list")
async def get_shopping_list():
    """The list plus suggestions: spools running low (by the low-spool threshold) that are not on the list yet."""
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM shopping_list ORDER BY bought ASC, id DESC")
        items = [_serialize_shop_item(r) for r in await cur.fetchall()]
        open_items = [i for i in items if not i["bought"]]
        on_list = {_shop_key(i["brand"], i["material"], i["subtype"], i["color_name"]) for i in open_items}
        low_g = max(0.0, _float_set(settings, "low_spool_threshold_g", 100.0))
        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0")
        rows = await cur_s.fetchall()
        cur_arch = await conn.execute("SELECT COUNT(*) FROM spools WHERE archived = 1 AND COALESCE(is_refill, 0) = 0")
        arch_reusable = int((await cur_arch.fetchone())[0] or 0)
        # several spools of the same filament: only suggest when all of them together run low
        groups: dict[str, dict[str, Any]] = {}
        stock_refill_cnt = 0
        stock_spool_cnt = 0
        for r in rows:
            is_ref_r = bool(r["is_refill"]) if "is_refill" in r.keys() and r["is_refill"] is not None else False
            if is_ref_r:
                stock_refill_cnt += 1
            else:
                stock_spool_cnt += 1
            k = _shop_key(r["brand"] or "Bambu Lab", r["material"], r["subtype"], r["color_name"] or hex6(r["rgba"]))
            rem = max(0.0, float(r["label_weight"] or 1000.0) - float(r["weight_used"] or 0.0))
            g = groups.setdefault(k, {"rem": 0.0, "row": r})
            g["rem"] += rem
        suggestions = []
        limits = stored_reserves(settings)
        fallback = max(low_g, 250.0) if low_g > 0 else 0
        for k, g in groups.items():
            r = g["row"]
            threshold = limits.get(str(r["material"] or "").strip().upper(), fallback)
            if k in on_list or threshold == 0 or round(g["rem"], 2) > threshold:
                continue
            suggestions.append({
                "brand": r["brand"] or "",
                "material": r["material"] or "",
                "subtype": r["subtype"] or "",
                "color_name": r["color_name"] or hex6(r["rgba"]),
                "hex": hex6(r["rgba"]),
                "is_refill": bool(r["is_refill"]),
                "remaining_g": round(g["rem"], 2),
                "threshold_g": threshold,
                "label_weight": r["label_weight"],
                "source_spool_id": int(r["id"]),
            })
        suggestions.sort(key=lambda x: x["remaining_g"])
        summary = {
            "total_rolls": sum(int(i["qty"]) for i in open_items),
            "total_refills": sum(int(i["refill_qty"]) for i in open_items),
            "total_with_spool": sum(int(i["spool_qty"]) for i in open_items),
            "stock_total": len(rows),
            "stock_refills": stock_refill_cnt,
            "stock_with_spool": stock_spool_cnt,
            "archived_reusable_spools": arch_reusable,
        }
        return {"items": items, "suggestions": suggestions, "summary": summary}
    finally:
        await conn.close()


@router.post("/api/shopping-list")
async def add_shopping_item(payload: ShoppingItemIn, request: Request):
    """Adds to the list; merges same unbought filament by summing qty and refill_qty so mixed splits live in one row."""
    return await _add_shopping_item(payload, request.headers.get("x-sync-op-id"))


async def _add_shopping_item(payload: ShoppingItemIn, header_op_id: str | None = None):
    eff_qty = payload.quantity if ("quantity" in payload.model_fields_set and payload.quantity is not None and "qty" not in payload.model_fields_set) else payload.qty
    tot_qty, add_rq, add_sq, eff_is_refill = _resolve_shop_split(
        eff_qty, payload.is_refill, payload.refill_qty, payload.spool_qty
    )
    eff_op_id = (payload.op_id or header_op_id or "").strip()
    conn = await get_db()
    try:
        bought_int = 1 if payload.bought else 0
        eff_brand = payload.brand.strip() or "Bambu Lab"
        eff_mat = payload.material.strip() or "PLA"
        eff_sub = payload.subtype.strip()
        eff_color = payload.color_name.strip()
        eff_note = (payload.note or payload.notes or "").strip()[:300]
        await conn.execute("BEGIN IMMEDIATE")
        if eff_op_id:
            cur_op = await conn.execute("SELECT op_id FROM processed_sync_ops WHERE op_id = ? LIMIT 1", (eff_op_id,))
            if await cur_op.fetchone():
                cur_dup = await conn.execute(
                    """SELECT * FROM shopping_list WHERE bought = ? AND LOWER(brand) = LOWER(?) AND LOWER(material) = LOWER(?)
                       AND LOWER(subtype) = LOWER(?) AND LOWER(color_name) = LOWER(?) AND label_weight = ? ORDER BY id DESC LIMIT 1""",
                    (bought_int, eff_brand, eff_mat, eff_sub, eff_color, payload.label_weight),
                )
                dup_row = await cur_dup.fetchone()
                await conn.rollback()
                if dup_row:
                    res_dup = _serialize_shop_item(dup_row)
                    res_dup["deduplicated"] = True
                    return res_dup
                return {"ok": True, "deduplicated": True, "op_id": eff_op_id}
        cur = await conn.execute(
            """SELECT * FROM shopping_list WHERE bought = ? AND LOWER(brand) = LOWER(?) AND LOWER(material) = LOWER(?)
               AND LOWER(subtype) = LOWER(?) AND LOWER(color_name) = LOWER(?) AND label_weight = ? ORDER BY id DESC LIMIT 1""",
            (bought_int, eff_brand, eff_mat, eff_sub, eff_color, payload.label_weight),
        )
        existing = await cur.fetchone()
        if existing and payload.only_if_missing:
            if eff_op_id:
                await conn.execute("INSERT INTO processed_sync_ops (op_id) VALUES (?)", (eff_op_id,))
            await conn.commit()
            return {**_serialize_shop_item(existing), "deduplicated": True}
        if existing:
            prev_qty = max(1, int(existing["qty"] or 1))
            prev_rq = _row_refill_qty(existing)
            new_qty = min(99, prev_qty + tot_qty)
            new_rq = min(new_qty, prev_rq + add_rq)
            new_is_ref = 1 if (new_rq > 0 and new_rq == new_qty) else 0
            await conn.execute(
                """UPDATE shopping_list
                   SET qty = ?, refill_qty = ?, is_refill = ?,
                       source_spool_id = COALESCE(source_spool_id, ?),
                       note = CASE WHEN COALESCE(note, '') = '' THEN ? ELSE note END,
                       updated_at = datetime('now')
                   WHERE id = ?""",
                (new_qty, new_rq, new_is_ref, payload.source_spool_id, eff_note, existing["id"]),
            )
            item_id = int(existing["id"])
        else:
            rgba = normalize_rgba(payload.color_hex or "#FFFFFF")
            cur_i = await conn.execute(
                """INSERT INTO shopping_list (brand, material, subtype, color_name, rgba, is_refill, qty, refill_qty, label_weight, note, source_spool_id, bought)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    eff_brand,
                    eff_mat,
                    eff_sub,
                    eff_color,
                    rgba,
                    1 if eff_is_refill else 0,
                    tot_qty,
                    add_rq,
                    payload.label_weight,
                    eff_note,
                    payload.source_spool_id,
                    bought_int,
                ),
            )
            item_id = int(cur_i.lastrowid)
        if eff_op_id:
            await conn.execute("INSERT INTO processed_sync_ops (op_id,created_shop_id) VALUES (?,?)",
                               (eff_op_id, item_id))
        await conn.commit()
        cur_r = await conn.execute("SELECT * FROM shopping_list WHERE id = ?", (item_id,))
        out = _serialize_shop_item(await cur_r.fetchone())
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return out


@router.patch("/api/shopping-list/{item_id}")
async def patch_shopping_item(item_id: int, payload: ShoppingItemPatch):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM shopping_list WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Item not found")
        old_qty = max(1, int(row["qty"] or 1))
        old_rq = _row_refill_qty(row)
        old_sq = max(0, old_qty - old_rq)

        if payload.refill_qty is not None and payload.spool_qty is not None:
            new_qty, new_rq, _, eff_ref = _resolve_shop_split(
                payload.qty or (payload.refill_qty + payload.spool_qty),
                bool(payload.is_refill) if payload.is_refill is not None else (old_rq == old_qty),
                payload.refill_qty,
                payload.spool_qty,
            )
        elif payload.refill_qty is not None:
            new_qty = max(1, min(99, int(payload.qty) if payload.qty is not None else max(old_qty, int(payload.refill_qty))))
            new_rq = max(0, min(new_qty, int(payload.refill_qty)))
            eff_ref = new_rq > 0 and new_rq == new_qty
        elif payload.spool_qty is not None:
            new_qty = max(1, min(99, int(payload.qty) if payload.qty is not None else max(old_qty, int(payload.spool_qty))))
            new_sq = max(0, min(new_qty, int(payload.spool_qty)))
            new_rq = max(0, new_qty - new_sq)
            eff_ref = new_rq > 0 and new_rq == new_qty
        elif payload.is_refill is not None:
            new_qty = max(1, min(99, int(payload.qty) if payload.qty is not None else old_qty))
            new_rq = new_qty if payload.is_refill else 0
            eff_ref = bool(payload.is_refill)
        elif payload.qty is not None:
            new_qty = max(1, min(99, int(payload.qty)))
            if old_rq == old_qty:
                new_rq = new_qty
            elif old_rq == 0:
                new_rq = 0
            else:
                new_rq = min(old_rq, new_qty)
            eff_ref = new_rq > 0 and new_rq == new_qty
        else:
            new_qty = old_qty
            new_rq = old_rq
            eff_ref = new_rq > 0 and old_sq == 0

        await conn.execute(
            "UPDATE shopping_list SET qty = ?, refill_qty = ?, is_refill = ?, bought = ?, note = ?, updated_at = datetime('now') WHERE id = ?",
            (
                new_qty,
                new_rq,
                1 if eff_ref else 0,
                (1 if payload.bought else 0) if payload.bought is not None else row["bought"],
                payload.note.strip()[:300] if payload.note is not None else row["note"],
                item_id,
            ),
        )
        await conn.commit()
        cur_r = await conn.execute("SELECT * FROM shopping_list WHERE id = ?", (item_id,))
        out = _serialize_shop_item(await cur_r.fetchone())
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return out


@router.delete("/api/shopping-list/{item_id}")
async def delete_shopping_item(item_id: int, expected_qty: int | None = None, expected_refill_qty: int | None = None):
    conn = await get_db()
    try:
        if expected_qty is not None:
            await conn.execute("BEGIN IMMEDIATE")
            row = await (await conn.execute("SELECT * FROM shopping_list WHERE id = ?", (item_id,))).fetchone()
            if row and (int(row["qty"]) != expected_qty or _row_refill_qty(row) != expected_refill_qty):
                raise HTTPException(status_code=412, detail="Shopping quantities changed, review before deleting")
        await conn.execute("DELETE FROM shopping_list WHERE id = ?", (item_id,))
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True}


@router.post("/api/shopping-list/{item_id}/to-stock")
async def shopping_item_to_stock(item_id: int, payload: ShoppingToStockRequest | None = None):
    return await _transfer_to_stock(item_id, payload, (payload.op_id or "").strip() if payload else "")


async def _transfer_to_stock(item_id: int, payload: ShoppingToStockRequest | None,
                             op_id: str = "", temp_ids: list[int] | None = None):
    """Bought: adds 1..qty spools (respecting refill/with-spool split & brand tare) to inventory.
    When `count < qty`, atomically decrements the shopping item instead of deleting it."""
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        if op_id:
            receipt = await (await conn.execute(
                "SELECT stock_map_json FROM processed_sync_ops WHERE op_id = ?", (op_id,)
            )).fetchone()
            if receipt:
                await conn.rollback()
                mapping = json.loads(receipt["stock_map_json"] or "{}")
                return {"ok": True, "deduplicated": True, "stock_map": {int(k): int(v) for k, v in mapping.items()}}
        cur = await conn.execute("SELECT * FROM shopping_list WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Item not found")

        tot_qty = max(1, int(row["qty"] or 1))
        rq = _row_refill_qty(row)
        sq = max(0, tot_qty - rq)
        if payload and ((payload.expected_qty is not None and payload.expected_qty != tot_qty) or
                        (payload.expected_refill_qty is not None and payload.expected_refill_qty != rq)):
            raise HTTPException(status_code=412, detail="Shopping quantities changed, review before receiving")
        req_count = tot_qty if (payload is None or payload.count is None) else min(tot_qty, max(1, int(payload.count)))
        if temp_ids is not None and (len(temp_ids) != req_count or len(set(temp_ids)) != req_count
                                     or any(sid >= 0 for sid in temp_ids)):
            await conn.rollback()
            raise HTTPException(status_code=409, detail="Offline purchase quantity or IDs changed")
        remaining_qty = tot_qty - req_count

        # Decide which rolls are fulfilled in this batch (with-spool vs refill)
        flags_to_create: list[int] = []
        if payload is not None and payload.refill_count is not None:
            take_rq = payload.refill_count
            take_sq = req_count - take_rq
            if take_rq > rq or not 0 <= take_sq <= sq or (payload.count and payload.count > tot_qty):
                raise HTTPException(status_code=422, detail="Delivery exceeds outstanding quantity")
            flags_to_create = [0] * take_sq + [1] * take_rq
            new_rq = rq - take_rq
        elif payload is not None and payload.is_refill is not None:
            flags_to_create = [1 if payload.is_refill else 0] * req_count
            new_rq = max(0, min(remaining_qty, rq - (req_count if payload.is_refill else 0)))
        else:
            pref_refill = payload.prefer_refill if payload is not None else None
            if pref_refill is True:
                take_rq = min(rq, req_count)
                take_sq = req_count - take_rq
            elif pref_refill is False:
                take_sq = min(sq, req_count)
                take_rq = req_count - take_sq
            else:
                take_sq = min(sq, req_count)
                take_rq = req_count - take_sq
            flags_to_create = ([0] * take_sq) + ([1] * take_rq)
            new_rq = max(0, min(remaining_qty, rq - take_rq))

        if remaining_qty <= 0:
            cur_del = await conn.execute("DELETE FROM shopping_list WHERE id = ?", (item_id,))
            if cur_del.rowcount != 1:
                await conn.rollback()
                raise HTTPException(status_code=404, detail="Item not found")
            item_deleted = True
        else:
            await conn.execute(
                "UPDATE shopping_list SET qty = ?, refill_qty = ?, is_refill = ?, updated_at = datetime('now') WHERE id = ?",
                (remaining_qty, new_rq, int(new_rq == remaining_qty), item_id),
            )
            item_deleted = False

        eff_brand = (payload.brand.strip() if (payload and payload.brand) else str(row["brand"] or "Bambu Lab"))
        eff_material = (payload.material.strip() if (payload and payload.material) else str(row["material"] or "PLA"))
        eff_subtype = (payload.subtype.strip() if (payload and payload.subtype is not None) else str(row["subtype"] or ""))
        eff_color = (payload.color_name.strip() if (payload and payload.color_name) else str(row["color_name"] or ""))
        eff_rgba = normalize_rgba(payload.rgba if (payload and payload.rgba) else row["rgba"])
        eff_label_w = float(payload.label_weight if (payload and payload.label_weight is not None) else (row["label_weight"] or 1000.0))
        eff_notes = (payload.notes.strip() if (payload and payload.notes is not None) else "")

        core_w = _brand_default_tare(eff_brand, 250.0)
        cost_kg = payload.cost_per_kg if (payload and payload.cost_per_kg is not None) else None
        if row["source_spool_id"]:
            cur_s = await conn.execute("SELECT core_weight, cost_per_kg FROM spools WHERE id = ?", (int(row["source_spool_id"]),))
            src = await cur_s.fetchone()
            if src:
                core_w = _core_weight_or_default(src["core_weight"])
                if cost_kg is None:
                    cost_kg = src["cost_per_kg"]
        if payload and payload.core_weight is not None:
            core_w = float(payload.core_weight)

        new_ids = []
        refill_added = 0
        with_spool_added = 0
        for is_ref_flag in flags_to_create:
            cur_i = await conn.execute(
                """INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used,
                                       cost_per_kg, is_rfid, is_refill, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, 0, ?, ?)""",
                (eff_brand, eff_material, eff_subtype, eff_color, eff_rgba, eff_label_w, core_w, cost_kg, is_ref_flag, eff_notes),
            )
            new_ids.append(int(cur_i.lastrowid))
            if is_ref_flag:
                refill_added += 1
            else:
                with_spool_added += 1
        if op_id:
            # Commit the receipt together with the stock. A timeout cannot lose the
            # IDs needed by pending weighing and assignment operations.
            await conn.execute(
                "INSERT INTO processed_sync_ops(op_id,stock_map_json) VALUES (?,?)",
                (op_id, json.dumps(dict(zip(temp_ids or [], new_ids)))),
            )
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {
        "ok": True,
        "spool_ids": new_ids,
        "refill_added": refill_added,
        "with_spool_added": with_spool_added,
        "remaining_qty": remaining_qty,
        "deleted": item_deleted,
    }


