"""SpoolPilot API router: spools."""

from __future__ import annotations

from fastapi import APIRouter

from ..core import *  # noqa: F401, F403

router = APIRouter()


@router.get("/api/catalogs")
async def get_catalogs():
    from backend.filament_catalog import MATERIAL_CATEGORY_META, REFILL_BRANDS

    conn = await get_db()
    try:
        cur_c = await conn.execute(
            "SELECT manufacturer, material, color_name, hex_color FROM color_catalog ORDER BY manufacturer ASC, material ASC, color_name ASC"
        )
        colors = [dict(r) for r in await cur_c.fetchall()]
        cur_s = await conn.execute("SELECT name, core_weight FROM spool_catalog ORDER BY name ASC")
        tares = [dict(r) for r in await cur_s.fetchall()]
        return {
            "colors": colors,
            "spool_tares": tares,
            "material_meta": MATERIAL_CATEGORY_META,
            "brand_meta": REFILL_BRANDS,
        }
    finally:
        await conn.close()


@router.post("/api/catalogs/colors")
async def add_catalog_color(payload: CatalogColorCreateIn):
    """Add or update a custom color entry in the local color_catalog."""
    mfr = (payload.manufacturer or "").strip()[:80]
    mat = (payload.material or "").strip()[:80]
    cname = (payload.color_name or "").strip()[:80]
    if not mfr or not mat or not cname:
        raise HTTPException(status_code=422, detail="manufacturer, material, and color_name are required")
    raw_hex = (payload.hex_color or "").strip().lstrip("#")
    if len(raw_hex) == 3 and all(c in "0123456789abcdefABCDEF" for c in raw_hex):
        raw_hex = "".join(c * 2 for c in raw_hex)
    if len(raw_hex) < 6 or not all(c in "0123456789abcdefABCDEF" for c in raw_hex[:6]):
        raise HTTPException(status_code=422, detail="Invalid hex_color (expected #RRGGBB)")
    norm_hex = f"#{raw_hex[:6].upper()}"

    conn = await get_db()
    try:
        cur = await conn.execute(
            "SELECT id FROM color_catalog WHERE lower(manufacturer) = lower(?) AND lower(material) = lower(?) AND lower(color_name) = lower(?)",
            (mfr, mat, cname),
        )
        existing = await cur.fetchone()
        if existing:
            await conn.execute(
                "UPDATE color_catalog SET manufacturer = ?, material = ?, color_name = ?, hex_color = ? WHERE id = ?",
                (mfr, mat, cname, norm_hex, existing["id"]),
            )
        else:
            await conn.execute(
                "INSERT INTO color_catalog (manufacturer, material, color_name, hex_color) VALUES (?, ?, ?, ?)",
                (mfr, mat, cname, norm_hex),
            )
        await conn.commit()
        return {
            "ok": True,
            "color": {
                "manufacturer": mfr,
                "material": mat,
                "color_name": cname,
                "hex_color": norm_hex,
            },
        }
    finally:
        await conn.close()


@router.get("/api/spools")
async def list_spools(include_archived: bool = False):
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur_p = await conn.execute("SELECT * FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
        pr = await cur_p.fetchone()
        _, assignments_by_spool = await _build_slots_view(
            conn, pr, default_cost_kg, settings
        )
        sql = (
            "SELECT * FROM spools ORDER BY archived ASC, id ASC"
            if include_archived
            else "SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC"
        )
        cur = await conn.execute(sql)
        out_spools = [_serialize_spool(r, default_cost_kg, assignments_by_spool, settings) for r in await cur.fetchall()]
        await _mark_other_mounts(conn, out_spools, int(pr["id"]) if pr else None)
        await enrich_spools_with_burn_rate(conn, out_spools, settings)
        return out_spools
    finally:
        await conn.close()


@router.post("/api/spools")
async def create_spool(payload: SpoolCreate):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        label_w = max(1.0, float(payload.label_weight))
        used_w = float(payload.weight_used)
        eff_rem = payload.remaining_grams if payload.remaining_grams is not None else payload.remaining_g
        if eff_rem is not None:
            rem = max(0.0, float(eff_rem))
            if rem > label_w:
                label_w = rem
            used_w = round(max(0.0, label_w - rem), 2)
        eff_core_w = max(0.0, float(payload.core_weight))
        if payload.new_full_gross_g is not None:
            calc_tare = round(float(payload.new_full_gross_g) - label_w, 1)
            if calc_tare < 0.0 or calc_tare > 1000.0:
                raise HTTPException(
                    status_code=400,
                    detail=f"Computed tare ({calc_tare:.1f} g) from new full spool gross weight ({payload.new_full_gross_g} g - {label_w} g) is outside realistic range (0–1000 g).",
                )
            eff_core_w = calc_tare
            used_w = 0.0
        eff_hex = payload.color_hex or payload.hex or payload.rgba or "#000000"
        rgba = normalize_rgba(eff_hex)
        clean_tray_uuid = (payload.tray_uuid or "").strip().upper() or None
        clean_tag_uid = (payload.tag_uid or "").strip().upper() or None
        eff_is_rfid = 1 if (payload.is_rfid or clean_tray_uuid or clean_tag_uid) else 0
        eff_brand = payload.brand.strip() or ("Bambu Lab" if eff_is_rfid else "Generic")
        eff_material = payload.material.strip() or "PLA"
        eff_subtype = payload.subtype.strip()
        eff_color_name = payload.color_name.strip()
        if ("bambu" in eff_brand.lower() or eff_is_rfid == 1) and (not eff_color_name or eff_color_name.startswith("#")):
            from ..filament_catalog import resolve_bambu_rfid_color_name

            cat_rows_cs: list[tuple[str, str, str, str]] = []
            try:
                cur_cc = await conn.execute(
                    "SELECT manufacturer, material, color_name, hex_color FROM color_catalog WHERE LOWER(manufacturer) LIKE '%bambu%'"
                )
                cat_rows_cs = [
                    (str(r["manufacturer"]), str(r["material"]), str(r["color_name"]), str(r["hex_color"]))
                    for r in await cur_cc.fetchall()
                ]
            except Exception:
                cat_rows_cs = []
            resolved_cn = resolve_bambu_rfid_color_name(
                rgba,
                material=eff_material,
                subtype=eff_subtype,
                extra_catalog=cat_rows_cs,
            )
            if resolved_cn:
                eff_color_name = resolved_cn

        # Hard RFID uniqueness guard: never create a duplicate active spool for the same physical Bambu RFID tag
        real_rfids_in = [
            rf for rf in (_clean_rfid_norm(clean_tray_uuid), _clean_rfid_norm(clean_tag_uid)) if rf
        ]
        if real_rfids_in:
            ex_rfid_row = None
            for rf in real_rfids_in:
                cur_ex = await conn.execute(
                    "SELECT * FROM spools WHERE (UPPER(tray_uuid) = ? OR UPPER(tag_uid) = ?) AND archived = 0 LIMIT 1",
                    (rf, rf),
                )
                ex_rfid_row = await cur_ex.fetchone()
                if ex_rfid_row is not None:
                    break
            if ex_rfid_row is not None:
                ex_sid = int(ex_rfid_row["id"])
                ex_cname = str(ex_rfid_row["color_name"] or "").strip()
                need_heal_col = bool((not ex_cname or ex_cname.startswith("#")) and eff_color_name and not eff_color_name.startswith("#"))
                need_cloud_id = bool(payload.cloud_spool_id and not ex_rfid_row["cloud_spool_id"])
                if need_heal_col or need_cloud_id:
                    await conn.execute(
                        """
                        UPDATE spools
                        SET color_name = CASE WHEN ? THEN ? ELSE color_name END,
                            cloud_spool_id = CASE WHEN ? THEN ? ELSE cloud_spool_id END,
                            updated_at = datetime('now')
                        WHERE id = ?
                        """,
                        (
                            1 if need_heal_col else 0,
                            eff_color_name,
                            1 if need_cloud_id else 0,
                            payload.cloud_spool_id,
                            ex_sid,
                        ),
                    )
                    await conn.commit()
                    cur_ex2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (ex_sid,))
                    ex_rfid_row = await cur_ex2.fetchone()
                default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
                return _serialize_spool(ex_rfid_row, default_cost_kg, None, settings)

        cur = await conn.execute(
            """
            INSERT INTO spools (
                brand, material, subtype, color_name, rgba,
                label_weight, core_weight, weight_used, cost_per_kg,
                dry_interval_days, is_rfid, tray_uuid, tag_uid, notes,
                cloud_spool_id, spoolman_id, client_uuid,
                ean_barcode, storage_location, nozzle_temp_min, nozzle_temp_max, nozzle_temp,
                bed_temp, flow_ratio, pa_k, diameter_mm, density_g_cm3
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                eff_brand,
                eff_material,
                eff_subtype,
                eff_color_name,
                rgba,
                label_w,
                eff_core_w,
                used_w,
                payload.cost_per_kg,
                payload.dry_interval_days,
                eff_is_rfid,
                clean_tray_uuid,
                clean_tag_uid,
                payload.notes,
                payload.cloud_spool_id,
                payload.spoolman_id,
                (payload.client_uuid or "").strip() or None,
                (payload.ean_barcode or "").strip() or None,
                (payload.storage_location or "").strip() or None,
                payload.nozzle_temp_min,
                payload.nozzle_temp_max,
                payload.nozzle_temp,
                payload.bed_temp,
                payload.flow_ratio,
                payload.pa_k,
                float(payload.diameter_mm) if payload.diameter_mm is not None else 1.75,
                float(payload.density_g_cm3) if payload.density_g_cm3 is not None else None,
            ),
        )
        spool_id = cur.lastrowid
        if payload.is_refill is not None:
            await conn.execute("UPDATE spools SET is_refill = ? WHERE id = ?", (1 if payload.is_refill else 0, spool_id))
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur2.fetchone()
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        out_sp = _serialize_spool(row, default_cost_kg, None, settings)
    finally:
        await conn.close()
    try:
        await hub.resync_slots_from_live_trays(unlock_slots=False, request_pushall=False)
    except Exception:
        pass
    await hub.broadcast("refresh")
    return out_sp


@router.patch("/api/spools/{spool_id}")
async def update_spool(spool_id: int, payload: SpoolUpdate):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Spool not found")
        if payload.expected_updated_at is not None and str(row["updated_at"] or "") != str(payload.expected_updated_at):
            raise HTTPException(status_code=409, detail="Spool was modified concurrently (updated_at mismatch).")
        # Compare only the values being edited, inside the write transaction.
        # A weigh-in must not block a note, and two edits can share a timestamp.
        if payload.expected_fields:
            current = _serialize_spool(row, _float_set(settings, "default_cost_per_kg", 60.0), None, settings)
            for name, old_value in payload.expected_fields.items():
                if name not in SpoolUpdate.model_fields or name not in current:
                    raise HTTPException(status_code=422, detail="Unknown spool field.")
                if current[name] != old_value:
                    raise HTTPException(status_code=409, detail="Spool field changed on another device.")

        old_label_w = float(row["label_weight"] or 1000.0)
        old_used_w = float(row["weight_used"] or 0.0)
        label_w = float(payload.label_weight) if payload.label_weight is not None else old_label_w
        used_w = float(payload.weight_used) if payload.weight_used is not None else old_used_w
        eff_rem = payload.remaining_grams if payload.remaining_grams is not None else payload.remaining_g
        if eff_rem is not None:
            rem = max(0.0, float(eff_rem))
            if rem > label_w:
                label_w = rem
            used_w = round(max(0.0, label_w - rem), 2)
        fset = payload.model_fields_set
        was_archived_pre = bool(int(row["archived"] or 0))
        empty_log_to_delete: int | None = None
        if (
            payload.archived is not None
            and not payload.archived
            and was_archived_pre
            and not ({"weight_used", "remaining_grams", "remaining_g"} & fset)
            and used_w >= label_w - 0.1
        ):
            cur_el = await conn.execute(
                "SELECT id, grams_used FROM spool_usage_logs WHERE spool_id = ? AND source = 'empty_spool' ORDER BY id DESC LIMIT 1",
                (spool_id,),
            )
            el_row = await cur_el.fetchone()
            if el_row:
                empty_log_to_delete = int(el_row["id"])
                used_w = round(max(0.0, used_w - float(el_row["grams_used"] or 0.0)), 2)
        weight_changed = abs((label_w - used_w) - (old_label_w - old_used_w)) >= 0.05

        cost_val = None if payload.clear_custom_cost else (
            payload.cost_per_kg if payload.cost_per_kg is not None else row["cost_per_kg"]
        )
        dry_int_val = None if payload.clear_custom_dry_interval else (
            int(payload.dry_interval_days) if payload.dry_interval_days is not None else row["dry_interval_days"]
        )
        eff_hex = payload.color_hex or payload.hex or payload.rgba
        rgba = normalize_rgba(eff_hex) if eff_hex is not None else row["rgba"]

        fset = payload.model_fields_set
        row_keys = set(row.keys())
        if payload.clear_calibration:
            flow_val = None
            pa_k_val = None
            nozzle_val = None
            bed_val = None
        else:
            flow_val = payload.flow_ratio if "flow_ratio" in fset else row["flow_ratio"]
            pa_k_val = payload.pa_k if "pa_k" in fset else row["pa_k"]
            nozzle_val = payload.nozzle_temp if "nozzle_temp" in fset else row["nozzle_temp"]
            bed_val = payload.bed_temp if "bed_temp" in fset else row["bed_temp"]

        ean_val = (
            ((payload.ean_barcode.strip() or None) if payload.ean_barcode is not None else None)
            if "ean_barcode" in fset
            else (row["ean_barcode"] if "ean_barcode" in row_keys else None)
        )
        nozzle_min_val = (
            payload.nozzle_temp_min
            if "nozzle_temp_min" in fset
            else (row["nozzle_temp_min"] if "nozzle_temp_min" in row_keys else None)
        )
        nozzle_max_val = (
            payload.nozzle_temp_max
            if "nozzle_temp_max" in fset
            else (row["nozzle_temp_max"] if "nozzle_temp_max" in row_keys else None)
        )
        diam_val = (
            float(payload.diameter_mm)
            if ("diameter_mm" in fset and payload.diameter_mm is not None)
            else (float(row["diameter_mm"]) if ("diameter_mm" in row_keys and row["diameter_mm"] is not None) else 1.75)
        )
        dens_val = (
            (float(payload.density_g_cm3) if payload.density_g_cm3 is not None else None)
            if "density_g_cm3" in fset
            else (float(row["density_g_cm3"]) if ("density_g_cm3" in row_keys and row["density_g_cm3"] is not None) else None)
        )

        await conn.execute(
            """
            UPDATE spools
            SET brand = ?,
                material = ?,
                subtype = ?,
                color_name = ?,
                rgba = ?,
                label_weight = ?,
                core_weight = ?,
                weight_used = ?,
                cost_per_kg = ?,
                dry_interval_days = ?,
                notes = ?,
                archived = ?,
                ean_barcode = ?,
                storage_location = ?,
                nozzle_temp_min = ?,
                nozzle_temp_max = ?,
                nozzle_temp = ?,
                bed_temp = ?,
                flow_ratio = ?,
                pa_k = ?,
                diameter_mm = ?,
                density_g_cm3 = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.brand.strip() if payload.brand is not None else row["brand"],
                (payload.material.strip() or row["material"]) if payload.material is not None else row["material"],
                payload.subtype.strip() if payload.subtype is not None else row["subtype"],
                payload.color_name.strip() if payload.color_name is not None else row["color_name"],
                rgba,
                label_w,
                float(payload.core_weight) if payload.core_weight is not None else _core_weight_or_default(row["core_weight"]),
                round(used_w, 2),
                cost_val,
                dry_int_val,
                payload.notes if payload.notes is not None else row["notes"],
                (1 if payload.archived else 0) if payload.archived is not None else row["archived"],
                ean_val,
                (payload.storage_location.strip() or None) if payload.storage_location is not None else row["storage_location"],
                nozzle_min_val,
                nozzle_max_val,
                nozzle_val,
                bed_val,
                flow_val,
                pa_k_val,
                diam_val,
                dens_val,
                spool_id,
            ),
        )
        if "is_refill" in fset and payload.is_refill is not None:
            await conn.execute("UPDATE spools SET is_refill = ? WHERE id = ?", (1 if payload.is_refill else 0, spool_id))
        if weight_changed:
            await conn.execute(
                "UPDATE spools SET grams_used_since_last_weigh = 0.0, last_weighed_at = datetime('now') WHERE id = ?",
                (spool_id,),
            )
        released_from_slots = False
        was_archived = bool(int(row["archived"] or 0))
        cloud_sid = row["cloud_spool_id"] if "cloud_spool_id" in row_keys else None
        if payload.archived and not was_archived:
            # Archived (empty/retired) spool must not stay loaded in an AMS slot, external holder, dryer timer, or print queue,
            # and its cloud_spool_id must be tombstoned so Bambu Cloud sync doesn't silently resurrect it.
            await conn.execute(
                "UPDATE spools SET drying_started_at = NULL, drying_until = NULL, drying_target_temp = NULL WHERE id = ?",
                (spool_id,),
            )
            cur_rel = await conn.execute("DELETE FROM slot_assignments WHERE spool_id = ?", (spool_id,))
            cur_rel2 = await conn.execute(
                "UPDATE printers SET mounted_spool_id = NULL, updated_at = datetime('now') WHERE mounted_spool_id = ?",
                (spool_id,),
            )
            if cloud_sid:
                await conn.execute(
                    "INSERT OR IGNORE INTO deleted_cloud_spools (cloud_spool_id) VALUES (?)",
                    (int(cloud_sid),),
                )
            released_from_slots = bool((cur_rel.rowcount or 0) > 0 or (cur_rel2.rowcount or 0) > 0)
        elif payload.archived is not None and not payload.archived and was_archived:
            if empty_log_to_delete is not None:
                await conn.execute(
                    "DELETE FROM spool_usage_logs WHERE id = ? AND spool_id = ? AND source = 'empty_spool'",
                    (empty_log_to_delete, spool_id),
                )
            if cloud_sid:
                await conn.execute(
                    "DELETE FROM deleted_cloud_spools WHERE cloud_spool_id = ?",
                    (int(cloud_sid),),
                )
        await conn.commit()
        if released_from_slots:
            await hub.reload_active_printer_meta()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        out_sp = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
    finally:
        await conn.close()
    try:
        await hub.resync_slots_from_live_trays(unlock_slots=False, request_pushall=False)
    except Exception:
        pass
    await hub.broadcast("refresh")
    return out_sp


@router.post("/api/spools/{spool_id}/weigh")
async def weigh_spool(spool_id: int, payload: SpoolWeighRequest):
    return await _weigh_spool(spool_id, payload)


def _check_measurement(row, payload: SpoolWeighRequest | SpoolCalibrateTareRequest, conflict: int = 409):
    expected = (
        (payload.expected_weight_used, float(row["weight_used"] or 0)),
        (payload.expected_label_weight, float(row["label_weight"] or 1000)),
        (payload.expected_core_weight, _core_weight_or_default(row["core_weight"])),
    )
    if any(value is not None for value, _ in expected):
        if row["archived"] or any(value is not None and abs(value - current) > 0.00001 for value, current in expected):
            raise HTTPException(status_code=conflict, detail="Inventory changed. Review the current weight before saving.")


async def _weigh_spool(spool_id: int, payload: SpoolWeighRequest, *, measured_at: datetime | None = None):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Spool not found")

        op_id = (payload.op_id or "").strip()
        if op_id:
            previous = await conn.execute("SELECT 1 FROM processed_sync_ops WHERE op_id = ?", (op_id,))
            if await previous.fetchone():
                default_cost = _float_set(settings, "default_cost_per_kg", 60.0)
                return {**_serialize_spool(row, default_cost, None, settings), "deduplicated": True}
        _check_measurement(row, payload)
        core_w = float(payload.core_weight_g) if payload.core_weight_g is not None else _core_weight_or_default(row["core_weight"])
        label_w = float(row["label_weight"] or 1000.0)
        prev_used_w = float(row["weight_used"] or 0.0)
        expected_remaining_raw = label_w - prev_used_w
        row_keys = set(row.keys())
        raw_since_weigh = float(row["grams_used_since_last_weigh"] or 0.0) if "grams_used_since_last_weigh" in row_keys else 0.0
        has_last_weigh = bool(row["last_weighed_at"]) if "last_weighed_at" in row_keys else False
        since_weigh_g = raw_since_weigh if (has_last_weigh or raw_since_weigh > 0.0) else prev_used_w

        if payload.gross_weight_g is not None:
            remaining = max(0.0, float(payload.gross_weight_g) - core_w)
        elif payload.remaining_filament_g is not None:
            remaining = max(0.0, float(payload.remaining_filament_g))
        else:
            raise HTTPException(status_code=400, detail="Enter the gross weight or the net filament weight.")

        if remaining > label_w:
            label_w = round(remaining, 2)
        used_w = round(max(0.0, label_w - remaining), 2)

        waste_cal: dict[str, Any] | None = None
        mat_waste_cal: dict[str, Any] | None = None
        from ..services.calibration import mixed_history
        if await mixed_history(conn, row):
            waste_cal = {"updated": False, "reason": "material_conflict"}
        elif _bool_set(settings, "auto_calibrate_waste_factor", True):
            cur_waste_pct = _float_set(settings, "waste_multiplier_pct", 2.0)
            cal_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            # Pass unclamped theoretical remaining (`label_weight - weight_used`) directly so
            # over-deducted spools displaying 0.0 g preserve full signed negative drift and drive EMA DOWN.
            waste_cal = compute_self_calibrated_waste_pct(
                cur_waste_pct,
                expected_remaining_g=expected_remaining_raw,
                measured_remaining_g=remaining,
                grams_used_since_last_weigh=since_weigh_g,
            )
            if waste_cal.get("updated"):
                new_samples = _int_set(settings, "waste_calibration_samples", 0) + 1
                await set_setting(conn, "waste_multiplier_pct", f"{waste_cal['new_waste_pct']:.2f}")
                await set_setting(conn, "waste_calibration_samples", str(new_samples))
                await set_setting(conn, "waste_last_calibrated_at", cal_ts)
                await set_setting(conn, "waste_last_drift_g", f"{waste_cal['drift_g']:.1f}")
                settings["waste_multiplier_pct"] = f"{waste_cal['new_waste_pct']:.2f}"
                settings["waste_calibration_samples"] = str(new_samples)
                settings["waste_last_calibrated_at"] = cal_ts
                settings["waste_last_drift_g"] = f"{waste_cal['drift_g']:.1f}"
            if _bool_set(settings, "per_material_calibration", True):
                mat_factors = _parse_json_dict_setting(settings, "material_waste_factors_json")
                new_factors, mat_waste_cal = update_material_waste_factors(
                    mat_factors,
                    row["material"] or "PLA",
                    row["subtype"] or "",
                    cur_waste_pct,
                    expected_remaining_g=expected_remaining_raw,
                    measured_remaining_g=remaining,
                    grams_used_since_last_weigh=since_weigh_g,
                    timestamp_str=cal_ts,
                )
                if mat_waste_cal.get("updated"):
                    serialized_mf = json.dumps(new_factors, ensure_ascii=False)
                    await set_setting(conn, "material_waste_factors_json", serialized_mf)
                    settings["material_waste_factors_json"] = serialized_mf

        # A print recorded after weighing but before reconnect must still consume filament.
        now = datetime.now(timezone.utc)
        stamp = min(now, measured_at) if measured_at is not None else now
        await conn.execute(
            """
            UPDATE spools
            SET core_weight = ?, label_weight = ?, weight_used = ?,
                grams_used_since_last_weigh = 0.0, last_weighed_at = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (core_w, label_w, used_w, stamp.strftime("%Y-%m-%d %H:%M:%S"), spool_id),
        )
        if op_id:
            await conn.execute("INSERT INTO processed_sync_ops (op_id) VALUES (?)", (op_id,))
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        await hub.broadcast("refresh")
        out_sp = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        if waste_cal is not None:
            out_sp["waste_calibration"] = waste_cal
        if mat_waste_cal is not None:
            out_sp["material_waste_calibration"] = mat_waste_cal
        return out_sp
    finally:
        await conn.close()


@router.post("/api/spools/{spool_id}/calibrate-tare")
async def calibrate_spool_tare_from_new_full(spool_id: int, payload: SpoolCalibrateTareRequest):
    """Weigh a brand-new full spool once (e.g. 1258 g for a 1000 g spool, or 0 g core) to save its exact empty tare."""
    return await _calibrate_tare(spool_id, payload)


async def _calibrate_tare(spool_id: int, payload: SpoolCalibrateTareRequest, *, measured_at: datetime | None = None):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Spool not found")
        op_id = (payload.op_id or "").strip()
        if op_id:
            previous = await conn.execute("SELECT 1 FROM processed_sync_ops WHERE op_id = ?", (op_id,))
            if await previous.fetchone():
                default_cost = _float_set(settings, "default_cost_per_kg", 60.0)
                return {**_serialize_spool(row, default_cost, None, settings), "deduplicated": True}
        _check_measurement(row, payload, conflict=412)
        eff_label_w = float(payload.label_weight_g) if payload.label_weight_g is not None else float(row["label_weight"] or 1000.0)
        exact_tare_g = round(float(payload.new_full_gross_g) - eff_label_w, 1)
        if exact_tare_g < 0.0 or exact_tare_g > 1000.0:
            await conn.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Calculated empty spool tare ({exact_tare_g:.1f} g = {payload.new_full_gross_g} g - {eff_label_w} g) is outside realistic range (0–1000 g).",
            )
        new_used_w = 0.0 if payload.reset_used_to_zero else float(row["weight_used"] or 0.0)
        now = datetime.now(timezone.utc)
        stamp = min(now, measured_at) if measured_at is not None else now
        await conn.execute(
            """
            UPDATE spools
            SET core_weight = ?,
                label_weight = ?,
                weight_used = ?,
                grams_used_since_last_weigh = 0.0,
                last_weighed_at = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (exact_tare_g, eff_label_w, new_used_w, stamp.strftime("%Y-%m-%d %H:%M:%S"), spool_id),
        )
        if op_id:
            await conn.execute("INSERT INTO processed_sync_ops (op_id) VALUES (?)", (op_id,))
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        await hub.broadcast("refresh")
        out_sp = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        out_sp["calibrated_tare_g"] = exact_tare_g
        out_sp["new_full_gross_g"] = round(float(payload.new_full_gross_g), 1)
        return out_sp
    finally:
        await conn.close()


@router.post("/api/spools/{spool_id}/finish")
async def finish_spool(spool_id: int, skip_calibration: bool = False):
    """Mark a spool physically empty (0 g): runs EMA self-learning calibration, logs final delta, detaches & archives."""
    return await _finish_spool_impl(spool_id, skip_calibration=skip_calibration, allow_during_pause_swap=False)


@router.post("/api/spools/{spool_id}/undo-finish")
async def undo_finish_spool(spool_id: int, payload: SpoolUndoFinishRequest | None = None):
    """Atomically revert an accidental 1-click Finish Spool (weight, drift, usage log, tombstone & calibration)."""
    req = payload or SpoolUndoFinishRequest()
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Spool not found")

        if req.usage_log_id and not await (await conn.execute(
                "SELECT 1 FROM spool_usage_logs WHERE id=? AND spool_id=? AND source='empty_spool'",
                (req.usage_log_id, spool_id))).fetchone():
            raise HTTPException(409, "Spool history changed")
        cur_used = float(row["weight_used"] or 0.0)
        del_log_id = req.usage_log_id
        if req.previous_weight_used_g is not None:
            restore_used = float(req.previous_weight_used_g)
        else:
            # Empty `{}` body (Android undo-finish): look up the latest empty_spool calibration log to recover remaining grams
            cur_el = await conn.execute(
                "SELECT id, grams_used FROM spool_usage_logs WHERE spool_id = ? AND source = 'empty_spool' ORDER BY id DESC LIMIT 1",
                (spool_id,),
            )
            el_row = await cur_el.fetchone()
            if el_row:
                restore_used = max(0.0, cur_used - float(el_row["grams_used"] or 0.0))
                if not del_log_id:
                    del_log_id = int(el_row["id"])
            else:
                restore_used = cur_used
        restore_since = (
            max(0.0, float(req.previous_grams_used_since_last_weigh))
            if req.previous_grams_used_since_last_weigh is not None
            else 0.0
        )
        if "previous_last_weighed_at" in req.model_fields_set:
            await conn.execute(
                """
                UPDATE spools
                SET archived = 0,
                    weight_used = ?,
                    grams_used_since_last_weigh = ?,
                    last_weighed_at = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (round(max(0.0, restore_used), 2), round(restore_since, 2), req.previous_last_weighed_at, spool_id),
            )
        else:
            await conn.execute(
                """
                UPDATE spools
                SET archived = 0,
                    weight_used = ?,
                    grams_used_since_last_weigh = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (round(max(0.0, restore_used), 2), round(restore_since, 2), spool_id),
            )
        if del_log_id:
            await conn.execute(
                "DELETE FROM spool_usage_logs WHERE id = ? AND spool_id = ? AND source = 'empty_spool'",
                (int(del_log_id), spool_id),
            )
        if "cloud_spool_id" in set(row.keys()) and row["cloud_spool_id"]:
            await conn.execute(
                "DELETE FROM deleted_cloud_spools WHERE cloud_spool_id = ?",
                (int(row["cloud_spool_id"]),),
            )
        current = await get_all_settings(conn)
        revision = json.dumps([current.get(k) for k in (
            "waste_calibration_samples", "waste_last_calibrated_at", "waste_multiplier_pct", "material_waste_factors_json")])
        if req.revert_calibration and req.calibration_revision in (None, revision):
            if req.previous_waste_multiplier_pct is not None:
                await set_setting(conn, "waste_multiplier_pct", f"{float(req.previous_waste_multiplier_pct):.2f}")
            if req.previous_waste_calibration_samples is not None:
                await set_setting(conn, "waste_calibration_samples", str(max(0, int(req.previous_waste_calibration_samples))))
            if req.previous_waste_last_calibrated_at is not None:
                await set_setting(conn, "waste_last_calibrated_at", str(req.previous_waste_last_calibrated_at))
            if req.previous_waste_last_drift_g is not None:
                await set_setting(conn, "waste_last_drift_g", f"{float(req.previous_waste_last_drift_g):.1f}")
            if req.previous_material_waste_factors_json is not None:
                await set_setting(conn, "material_waste_factors_json", str(req.previous_material_waste_factors_json))
        await conn.commit()

        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        out_sp = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
    finally:
        await conn.close()
    await hub.reload_active_printer_meta()
    await hub.broadcast("refresh")
    return {"ok": True, "spool_id": spool_id, "spool": out_sp}


@router.post("/api/spools/{spool_id}/dry")
async def record_spool_drying(spool_id: int, payload: SpoolDryRequest):
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        cur = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Spool not found")

        now_utc = datetime.now(timezone.utc)
        dried_raw = (payload.dried_at or "").strip()
        if dried_raw:
            try:
                dried_dt = datetime.fromisoformat(dried_raw.replace("Z", "+00:00"))
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="dried_at must be an ISO date/time (e.g. 2026-11-28T14:30).") from exc
            dried_dt = dried_dt.replace(tzinfo=timezone.utc) if dried_dt.tzinfo is None else dried_dt.astimezone(timezone.utc)
            dried_iso = min(dried_dt, now_utc).strftime("%Y-%m-%d %H:%M:%S")
        else:
            dried_iso = now_utc.strftime("%Y-%m-%d %H:%M:%S")

        hrs = round(max(0.1, float(payload.duration_hours)), 5)
        temp = int(payload.temp_c) if payload.temp_c is not None else None

        await conn.execute(
            """
            INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (spool_id, dried_iso, hrs, temp, (payload.notes or "").strip() or None),
        )

        # Recompute latest drying entry so logging an older/backdated drying session
        # never regresses last_dried_at/hours/temp to an earlier date.
        latest_cur = await conn.execute(
            """
            SELECT dried_at, duration_hours, temp_c
            FROM spool_drying_logs
            WHERE spool_id = ?
            ORDER BY dried_at DESC, id DESC
            LIMIT 1
            """,
            (spool_id,),
        )
        latest_row = await latest_cur.fetchone()
        eff_dried_at = str(latest_row["dried_at"]) if latest_row and latest_row["dried_at"] else dried_iso
        eff_hours = float(latest_row["duration_hours"]) if latest_row and latest_row["duration_hours"] is not None else hrs
        eff_temp = int(latest_row["temp_c"]) if latest_row and latest_row["temp_c"] is not None else temp

        dt_existing_last = _parse_drying_dt(row["last_dried_at"])
        dt_eff_last = _parse_drying_dt(eff_dried_at)
        if dt_existing_last is not None and (dt_eff_last is None or dt_existing_last > dt_eff_last):
            eff_dried_at = str(row["last_dried_at"])
            eff_hours = float(row["last_dried_hours"]) if row["last_dried_hours"] is not None else eff_hours
            eff_temp = int(row["last_dried_temp"]) if row["last_dried_temp"] is not None else eff_temp

        dt_dried_cur = _parse_drying_dt(dried_iso)
        dt_existing_started = _parse_drying_dt(row["drying_started_at"])
        is_backdated_before_active_dryer = bool(
            dt_dried_cur is not None and dt_existing_started is not None and dt_dried_cur < dt_existing_started
        )
        new_interval = payload.dry_interval_days if payload.dry_interval_days is not None else row["dry_interval_days"]
        if is_backdated_before_active_dryer:
            await conn.execute(
                """
                UPDATE spools
                SET last_dried_at = ?,
                    last_dried_hours = ?,
                    last_dried_temp = ?,
                    dry_interval_days = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (eff_dried_at, eff_hours, eff_temp, new_interval, spool_id),
            )
        else:
            await conn.execute(
                """
                UPDATE spools
                SET last_dried_at = ?,
                    last_dried_hours = ?,
                    last_dried_temp = ?,
                    dry_interval_days = ?,
                    drying_snoozed_until = NULL,
                    drying_started_at = NULL,
                    drying_until = NULL,
                    drying_target_temp = NULL,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (eff_dried_at, eff_hours, eff_temp, new_interval, spool_id),
            )
        await conn.commit()

        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        await hub.broadcast("refresh")
        return _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
    finally:
        await conn.close()


@router.get("/api/dryers/active")
async def get_active_spool_dryers():
    """Lightweight canonical snapshot of all currently active filament dryer sessions for instant PC <-> Android sync."""
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        settings = await get_all_settings(conn)
        cur = await conn.execute(
            """
            SELECT id, brand, material, subtype, color_name, client_uuid, cloud_spool_id,
                   drying_started_at, drying_until, drying_target_temp, last_dried_at,
                   last_dried_hours, last_dried_temp, updated_at
            FROM spools
            WHERE archived = 0 AND drying_until IS NOT NULL
            ORDER BY drying_until ASC, id ASC
            """
        )
        rows = await cur.fetchall()
        now = datetime.now(timezone.utc)
        sessions: list[dict[str, Any]] = []
        for r in rows:
            dt_until = _parse_drying_dt(r["drying_until"])
            if dt_until is None or dt_until <= now:
                continue
            rem_sec = max(0, int((dt_until - now).total_seconds()))
            preset = get_material_drying_preset(r["material"], settings)
            sessions.append(
                {
                    "spool_id": int(r["id"]),
                    "client_uuid": r["client_uuid"],
                    "cloud_spool_id": int(r["cloud_spool_id"]) if r["cloud_spool_id"] is not None else None,
                    "brand": r["brand"] or "",
                    "material": r["material"] or "PLA",
                    "subtype": r["subtype"] or "",
                    "color_name": r["color_name"] or "",
                    "drying_started_at": r["drying_started_at"],
                    "drying_until": r["drying_until"],
                    "drying_target_temp": int(r["drying_target_temp"]) if r["drying_target_temp"] is not None else int(preset["temp_c"]),
                    "drying_remaining_sec": rem_sec,
                    "updated_at": r["updated_at"],
                }
            )
        return {
            "ok": True,
            "server_time_utc": now.strftime("%Y-%m-%d %H:%M:%S"),
            "active_dryers": sessions,
        }
    finally:
        await conn.close()


@router.post("/api/spools/{spool_id}/dryer/start")
async def start_spool_dryer(spool_id: int, payload: SpoolDryerStartRequest):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        await _auto_complete_expired_dryers(conn)
        settings = await get_all_settings(conn)
        row = await _resolve_dryer_spool_row(conn, spool_id, payload.client_uuid, payload.cloud_spool_id)
        if not row:
            raise HTTPException(status_code=404, detail="Spool not found")
        real_spool_id = int(row["id"])

        preset = get_material_drying_preset(row["material"], settings)
        duration_h = float(payload.duration_hours) if payload.duration_hours is not None else float(preset["hours"])
        eff_temp = payload.temp_c if payload.temp_c is not None else payload.target_temp_c
        temp_c = int(eff_temp) if eff_temp is not None else int(preset["temp_c"])

        now = datetime.now(timezone.utc)
        req_start = _parse_drying_dt(payload.started_at) if payload.started_at else None
        if req_start is not None and req_start <= (now + timedelta(minutes=5)):
            start_dt = req_start
        else:
            start_dt = now
        req_until = _parse_drying_dt(payload.drying_until) if payload.drying_until else None
        if req_until is not None and start_dt < req_until <= (start_dt + timedelta(hours=72, minutes=5)):
            until_dt = req_until
        else:
            until_dt = start_dt + timedelta(hours=duration_h)

        # Idempotency guard: if this exact drying session is already active (e.g. duplicate sync/click),
        # keep the existing canonical timestamps without resetting or duplicating the drying timer!
        existing_until = _parse_drying_dt(row["drying_until"])
        existing_start = _parse_drying_dt(row["drying_started_at"])
        existing_temp = int(row["drying_target_temp"]) if row["drying_target_temp"] is not None else None
        is_duplicate_active = (
            existing_until is not None
            and existing_until > now
            and existing_temp == temp_c
            and existing_start is not None
            and abs((existing_start - start_dt).total_seconds()) <= 90.0
            and abs(((existing_until - existing_start) - (until_dt - start_dt)).total_seconds()) <= 1.0
        )

        if not is_duplicate_active:
            started_iso = start_dt.strftime("%Y-%m-%d %H:%M:%S")
            until_iso = until_dt.strftime("%Y-%m-%d %H:%M:%S")
            await conn.execute(
                """
                UPDATE spools
                SET drying_started_at = ?,
                    drying_until = ?,
                    drying_target_temp = ?,
                    drying_snoozed_until = NULL,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (started_iso, until_iso, temp_c, real_spool_id),
            )
            await conn.commit()

        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (real_spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        serialized = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        await hub.broadcast_raw({"type": "dryer_updated", "action": "start", "spool_id": real_spool_id, "spool": serialized})
        await hub.broadcast("refresh")
        return serialized
    finally:
        await conn.close()


@router.post("/api/spools/{spool_id}/dryer/stop")
async def stop_spool_dryer(spool_id: int, payload: SpoolDryerStopRequest):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        row = await _resolve_dryer_spool_row(conn, spool_id, payload.client_uuid, payload.cloud_spool_id)
        if not row:
            raise HTTPException(status_code=404, detail="Spool not found")
        spool_id = int(row["id"])

        now = datetime.now(timezone.utc)
        preset = get_material_drying_preset(row["material"], settings)

        dt_started = _parse_drying_dt(row["drying_started_at"])
        dt_comp = _parse_drying_dt(payload.completed_at) if payload.completed_at else None
        if dt_started and dt_comp and dt_comp < dt_started:
            # A delayed phone operation must never cancel or finish a newer PC timer.
            return _serialize_spool(row, _float_set(settings, "default_cost_per_kg", 60.0), None, settings)
        if payload.complete:
            dt_until = _parse_drying_dt(row["drying_until"])
            eff_now = min(now, dt_comp) if dt_comp is not None else now
            end_dt = min(eff_now, dt_until) if (dt_until is not None and dt_until <= eff_now) else eff_now
            if dt_started is not None:
                if end_dt < dt_started:
                    end_dt = dt_started
                hrs = dryer_elapsed_hours(dt_started, end_dt)
            else:
                hrs = round(float(preset["hours"]), 1)
            temp_c = int(row["drying_target_temp"]) if row["drying_target_temp"] is not None else int(preset["temp_c"])
            dried_iso = end_dt.strftime("%Y-%m-%d %H:%M:%S")
            dt_prev = _parse_drying_dt(row["last_dried_at"])
            if dt_prev is None or end_dt >= dt_prev:
                cur_upd = await conn.execute(
                    """
                    UPDATE spools
                    SET last_dried_at = ?,
                        last_dried_hours = ?,
                        last_dried_temp = ?,
                        drying_started_at = NULL,
                        drying_until = NULL,
                        drying_target_temp = NULL,
                        drying_snoozed_until = NULL,
                        updated_at = datetime('now')
                    WHERE id = ? AND (drying_until IS NOT NULL OR drying_started_at IS NOT NULL)
                    """,
                    (dried_iso, hrs, temp_c, spool_id),
                )
            else:
                cur_upd = await conn.execute(
                    """
                    UPDATE spools
                    SET drying_started_at = NULL,
                        drying_until = NULL,
                        drying_target_temp = NULL,
                        drying_snoozed_until = NULL,
                        updated_at = datetime('now')
                    WHERE id = ? AND (drying_until IS NOT NULL OR drying_started_at IS NOT NULL)
                    """,
                    (spool_id,),
                )
            if cur_upd.rowcount == 1:
                await conn.execute(
                    """
                    INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c, notes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (spool_id, dried_iso, hrs, temp_c, (payload.notes or "").strip() or None),
                )
            elif dt_comp is not None:
                # Reconcile an earlier offline dryer_stop that arrived after the
                # background loop already auto-completed the expired dryer timer.
                cur_auto = await conn.execute(
                    """
                    SELECT id, dried_at, duration_hours, temp_c
                    FROM spool_drying_logs
                    WHERE spool_id = ? AND notes = 'Auto-completed dryer timer'
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (spool_id,),
                )
                auto_log = await cur_auto.fetchone()
                if auto_log is not None:
                    dt_auto_end = _parse_drying_dt(auto_log["dried_at"])
                    auto_hrs = float(auto_log["duration_hours"] or 0.0)
                    if dt_auto_end is not None and auto_hrs > 0.0:
                        dt_inferred_start = dt_auto_end - timedelta(hours=auto_hrs)
                        if (dt_inferred_start - timedelta(minutes=5)) <= eff_now <= dt_auto_end:
                            real_hrs = dryer_elapsed_hours(dt_inferred_start, eff_now)
                            real_iso = eff_now.strftime("%Y-%m-%d %H:%M:%S")
                            await conn.execute(
                                """
                                UPDATE spool_drying_logs
                                SET dried_at = ?, duration_hours = ?, notes = ?
                                WHERE id = ?
                                """,
                                (
                                    real_iso,
                                    real_hrs,
                                    (payload.notes or "").strip() or None,
                                    int(auto_log["id"]),
                                ),
                            )
                            if str(row["last_dried_at"] or "") == str(auto_log["dried_at"] or ""):
                                await conn.execute(
                                    """
                                    UPDATE spools
                                    SET last_dried_at = ?,
                                        last_dried_hours = ?,
                                        updated_at = datetime('now')
                                    WHERE id = ?
                                    """,
                                    (real_iso, real_hrs, spool_id),
                                )
        else:
            await conn.execute(
                """
                UPDATE spools
                SET drying_started_at = NULL,
                    drying_until = NULL,
                    drying_target_temp = NULL,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (spool_id,),
            )

        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM spools WHERE id = ?", (spool_id,))
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        serialized = _serialize_spool(await cur2.fetchone(), default_cost_kg, None, settings)
        await hub.broadcast_raw({"type": "dryer_updated", "action": "stop", "complete": bool(payload.complete), "spool_id": spool_id, "spool": serialized})
        await hub.broadcast("refresh")
        return serialized
    finally:
        await conn.close()


@router.get("/api/spools/{spool_id}/drying-logs")
async def get_spool_drying_logs(spool_id: int):
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        cur = await conn.execute(
            "SELECT * FROM spool_drying_logs WHERE spool_id = ? ORDER BY dried_at DESC, id DESC LIMIT 100",
            (spool_id,),
        )
        return [dict(r) for r in await cur.fetchall()]
    finally:
        await conn.close()


@router.get("/api/drying-logs")
async def get_all_drying_logs(
    spool_id: int | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
):
    conn = await get_db()
    try:
        await _auto_complete_expired_dryers(conn)
        items = await _load_all_drying_logs(conn, spool_id=spool_id, limit=limit)
        total_hours = round(sum(float(x.get("duration_hours") or 0.0) for x in items), 4)
        return {"total": len(items), "total_hours": total_hours, "items": items}
    finally:
        await conn.close()


@router.delete("/api/drying-logs/{log_id}")
async def delete_drying_log(log_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT spool_id FROM spool_drying_logs WHERE id = ?", (log_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Drying entry not found")
        spool_id = int(row["spool_id"])
        await conn.execute("DELETE FROM spool_drying_logs WHERE id = ?", (log_id,))

        cur_latest = await conn.execute(
            "SELECT dried_at, duration_hours, temp_c FROM spool_drying_logs WHERE spool_id = ? ORDER BY dried_at DESC, id DESC LIMIT 1",
            (spool_id,),
        )
        latest = await cur_latest.fetchone()
        await conn.execute(
            """
            UPDATE spools
            SET last_dried_at = ?, last_dried_hours = ?, last_dried_temp = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                latest["dried_at"] if latest else None,
                latest["duration_hours"] if latest else None,
                latest["temp_c"] if latest else None,
                spool_id,
            ),
        )
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True, "spool_id": spool_id}
    finally:
        await conn.close()


@router.post("/api/drying-logs/clear")
async def clear_drying_logs(payload: DryingLogsClearRequest | None = None):
    target_sid = payload.spool_id if payload else None
    conn = await get_db()
    try:
        if target_sid is not None:
            cur = await conn.execute("DELETE FROM spool_drying_logs WHERE spool_id = ?", (int(target_sid),))
            deleted = int(cur.rowcount or 0)
            await conn.execute(
                "UPDATE spools SET last_dried_at = NULL, last_dried_hours = NULL, last_dried_temp = NULL, updated_at = datetime('now') WHERE id = ?",
                (int(target_sid),),
            )
        else:
            cur = await conn.execute("DELETE FROM spool_drying_logs")
            deleted = int(cur.rowcount or 0)
            await conn.execute(
                "UPDATE spools SET last_dried_at = NULL, last_dried_hours = NULL, last_dried_temp = NULL, updated_at = datetime('now') WHERE last_dried_at IS NOT NULL"
            )
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "deleted": deleted}


@router.post("/api/spools/{spool_id}/snooze-drying")
async def snooze_spool_drying(spool_id: int, payload: SpoolSnoozeDryingRequest):
    conn = await get_db()
    try:
        if payload.disable_permanently:
            await conn.execute(
                "UPDATE spools SET dry_interval_days = 0, updated_at = datetime('now') WHERE id = ?",
                (spool_id,),
            )
        else:
            now = datetime.now(timezone.utc)
            requested = payload.requested_at or now
            start = requested.astimezone(timezone.utc) if requested.tzinfo else requested.replace(tzinfo=timezone.utc)
            until = (min(start, now) + timedelta(days=payload.days)).strftime("%Y-%m-%d %H:%M:%S")
            await conn.execute(
                "UPDATE spools SET drying_snoozed_until = ?, updated_at = datetime('now') WHERE id = ?",
                (until, spool_id),
            )
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True}
    finally:
        await conn.close()


@router.delete("/api/spools/{spool_id}")
async def delete_spool(spool_id: int, permanent: bool = False):
    if _is_spool_actively_printing(spool_id):
        raise HTTPException(status_code=409, detail="Cannot delete or archive a spool currently loaded in an active print.")
    conn = await get_db()
    try:
        # Record deleted cloud_spool_id tombstone so Bambu Cloud Filament Manager NEVER resurrects deleted spools!
        cur_cid = await conn.execute("SELECT id, cloud_spool_id FROM spools WHERE id = ?", (spool_id,))
        row_cid = await cur_cid.fetchone()
        if not row_cid:
            raise HTTPException(status_code=404, detail="Spool not found")
        if row_cid["cloud_spool_id"]:
            await conn.execute(
                "INSERT OR IGNORE INTO deleted_cloud_spools (cloud_spool_id) VALUES (?)",
                (int(row_cid["cloud_spool_id"]),),
            )
        await conn.execute("DELETE FROM slot_assignments WHERE spool_id = ?", (spool_id,))
        await conn.execute("UPDATE printers SET mounted_spool_id = NULL, updated_at = datetime('now') WHERE mounted_spool_id = ?", (spool_id,))
        if permanent:
            await conn.execute("DELETE FROM spools WHERE id = ?", (spool_id,))
        else:
            await conn.execute(
                """
                UPDATE spools
                SET archived = 1,
                    drying_started_at = NULL,
                    drying_until = NULL,
                    drying_target_temp = NULL,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (spool_id,),
            )
        await conn.commit()
    finally:
        await conn.close()
    await hub.reload_active_printer_meta()
    await hub.broadcast("refresh")
    return {"ok": True, "archived": not bool(permanent), "deleted_permanently": bool(permanent)}


@router.get("/api/spools/{spool_id}/logs")
async def get_spool_logs(spool_id: int, limit: int = 200):
    conn = await get_db()
    try:
        return await _load_spool_usage_logs(conn, spool_id=spool_id, limit=limit)
    finally:
        await conn.close()


@router.get("/api/spools/duplicates")
async def detect_spool_duplicates():
    """Detect likely duplicate active spools (e.g. legacy manual + RFID pairs) and orphaned DB references.
    Read-only preview — merging ALWAYS requires explicit user confirmation via POST /api/spools/merge."""
    from ..filament_catalog import resolve_bambu_rfid_color_name, resolve_bambu_rfid_line

    conn = await get_db()
    try:
        cur_s = await conn.execute("SELECT * FROM spools WHERE archived = 0 ORDER BY id ASC")
        rows = [dict(r) for r in await cur_s.fetchall()]

        cur_logs = await conn.execute(
            "SELECT spool_id, COUNT(*) AS cnt FROM spool_usage_logs WHERE spool_id IS NOT NULL GROUP BY spool_id"
        )
        log_counts = {int(r["spool_id"]): int(r["cnt"]) for r in await cur_logs.fetchall()}

        cur_asgn = await conn.execute("SELECT spool_id, COUNT(*) AS cnt FROM slot_assignments WHERE spool_id IS NOT NULL GROUP BY spool_id")
        slot_counts = {int(r["spool_id"]): int(r["cnt"]) for r in await cur_asgn.fetchall()}

        cur_orph_slots = await conn.execute(
            """SELECT COUNT(*) AS c FROM slot_assignments sa
               LEFT JOIN spools s ON s.id = sa.spool_id
               WHERE sa.spool_id IS NOT NULL AND (s.id IS NULL OR s.archived = 1)"""
        )
        orphan_slots = int((await cur_orph_slots.fetchone())["c"] or 0)

        cur_orph_logs = await conn.execute(
            """SELECT COUNT(*) AS c FROM spool_usage_logs ul
               LEFT JOIN spools s ON s.id = ul.spool_id
               WHERE ul.spool_id IS NOT NULL AND s.id IS NULL"""
        )
        orphan_logs = int((await cur_orph_logs.fetchone())["c"] or 0)

        def _spool_summary(sp: dict[str, Any]) -> dict[str, Any]:
            sid = int(sp["id"])
            lw = float(sp.get("label_weight") or 1000.0)
            wu = float(sp.get("weight_used") or 0.0)
            return {
                "id": sid,
                "brand": sp.get("brand") or "",
                "material": sp.get("material") or "",
                "subtype": sp.get("subtype") or "",
                "color_name": sp.get("color_name") or "",
                "rgba": normalize_rgba(sp.get("rgba")),
                "label_weight": lw,
                "weight_used": round(wu, 1),
                "remaining_g": round(max(0.0, lw - wu), 1),
                "is_rfid": bool(sp.get("is_rfid") or _clean_rfid_norm(sp.get("tray_uuid")) or _clean_rfid_norm(sp.get("tag_uid"))),
                "tray_uuid": _clean_rfid_norm(sp.get("tray_uuid")),
                "cloud_spool_id": sp.get("cloud_spool_id"),
                "usage_logs_count": log_counts.get(sid, 0),
                "assigned_slots_count": slot_counts.get(sid, 0),
                "notes": sp.get("notes") or "",
            }

        def _keep_rank(sp: dict[str, Any]) -> tuple[int, int, int, float, int]:
            sid = int(sp["id"])
            has_rfid = 1 if (sp.get("is_rfid") or _clean_rfid_norm(sp.get("tray_uuid")) or _clean_rfid_norm(sp.get("tag_uid"))) else 0
            return (
                has_rfid,
                1 if slot_counts.get(sid, 0) > 0 else 0,
                log_counts.get(sid, 0),
                float(sp.get("weight_used") or 0.0),
                -sid,
            )

        pairs: list[dict[str, Any]] = []
        seen_pairs: set[tuple[int, int]] = set()
        n = len(rows)
        for i in range(n):
            a = rows[i]
            aid = int(a["id"])
            a_rfid = _clean_rfid_norm(a.get("tray_uuid")) or _clean_rfid_norm(a.get("tag_uid"))
            a_cid = a.get("cloud_spool_id")
            a_brand = str(a.get("brand") or "").strip().lower()
            a_mat, a_sub, _ = resolve_bambu_rfid_line(str(a.get("material") or ""), str(a.get("subtype") or ""))
            a_lw = float(a.get("label_weight") or 1000.0)
            a_rgba = normalize_rgba(a.get("rgba"))
            a_cname = str(a.get("color_name") or "").strip().lower()

            for j in range(i + 1, n):
                b = rows[j]
                bid = int(b["id"])
                if (aid, bid) in seen_pairs:
                    continue
                b_rfid = _clean_rfid_norm(b.get("tray_uuid")) or _clean_rfid_norm(b.get("tag_uid"))
                b_cid = b.get("cloud_spool_id")
                reason = ""

                if a_rfid and b_rfid and a_rfid == b_rfid:
                    reason = "same_rfid"
                elif a_cid is not None and b_cid is not None and int(a_cid) == int(b_cid):
                    reason = "same_cloud_id"
                else:
                    # Check material/subtype/brand/weight/color compatibility
                    b_brand = str(b.get("brand") or "").strip().lower()
                    b_mat, b_sub, _ = resolve_bambu_rfid_line(str(b.get("material") or ""), str(b.get("subtype") or ""))
                    b_lw = float(b.get("label_weight") or 1000.0)
                    if a_mat.upper() != b_mat.upper() or abs(a_lw - b_lw) > 150.0:
                        continue
                    a_sub_n = a_sub.strip().lower().rstrip("+")
                    b_sub_n = b_sub.strip().lower().rstrip("+")
                    if a_sub_n and b_sub_n and a_sub_n != b_sub_n:
                        continue

                    b_rgba = normalize_rgba(b.get("rgba"))
                    b_cname = str(b.get("color_name") or "").strip().lower()
                    cdist = color_distance(a_rgba, b_rgba)
                    a_canon = resolve_bambu_rfid_color_name(a_rgba, material=a_mat, subtype=a_sub or b_sub).strip().lower()
                    b_canon = resolve_bambu_rfid_color_name(b_rgba, material=b_mat, subtype=b_sub or a_sub).strip().lower()
                    color_match = (
                        cdist <= 28.0
                        or (bool(a_cname) and a_cname == b_cname and not a_cname.startswith("#"))
                        or (bool(a_canon) and a_canon == b_canon and not a_canon.startswith("#"))
                    )
                    if not color_match:
                        continue

                    # Case 1: One is RFID Bambu spool and the other is an unlinked manual Bambu spool (classic pre-v9 duplicate!)
                    if bool(a_rfid) != bool(b_rfid):
                        brands_ok = (not a_brand or "bambu" in a_brand) and (not b_brand or "bambu" in b_brand)
                        if brands_ok:
                            reason = "rfid_manual_pair"
                    # Case 2: Both non-RFID identical brand+spec where at least one is untouched (0g used & unassigned)
                    elif not a_rfid and not b_rfid:
                        if a_brand == b_brand and (
                            (float(a.get("weight_used") or 0.0) <= 0.1 and slot_counts.get(aid, 0) == 0)
                            or (float(b.get("weight_used") or 0.0) <= 0.1 and slot_counts.get(bid, 0) == 0)
                        ):
                            reason = "identical_spec"

                if reason:
                    seen_pairs.add((aid, bid))
                    keep_row = a if _keep_rank(a) >= _keep_rank(b) else b
                    merge_row = b if keep_row is a else a
                    pairs.append(
                        {
                            "reason": reason,
                            "recommended_keep_id": int(keep_row["id"]),
                            "recommended_merge_id": int(merge_row["id"]),
                            "keep": _spool_summary(keep_row),
                            "duplicate": _spool_summary(merge_row),
                        }
                    )
        return {
            "ok": True,
            "pairs": pairs,
            "duplicate_count": len(pairs),
            "orphan_slot_assignments": orphan_slots,
            "orphan_usage_logs": orphan_logs,
        }
    finally:
        await conn.close()


@router.post("/api/spools/merge")
async def merge_duplicate_spools(payload: SpoolMergeRequest):
    """Atomically merge `merge_spool_id` into `keep_spool_id`, preserving all print/usage/drying history,
    slot assignments, RFID tags & Cloud tombstones, then permanently removing `merge_spool_id`."""
    keep_id = int(payload.keep_spool_id)
    merge_id = int(payload.merge_spool_id)
    if keep_id == merge_id:
        raise HTTPException(status_code=400, detail="keep_spool_id and merge_spool_id must be different.")
    wmode = str(payload.weight_mode or "max").strip().lower()
    if wmode not in ("max", "sum", "keep"):
        raise HTTPException(status_code=422, detail="weight_mode must be 'max', 'sum', or 'keep'.")

    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur_k = await conn.execute("SELECT * FROM spools WHERE id = ?", (keep_id,))
        keep_row = await cur_k.fetchone()
        cur_m = await conn.execute("SELECT * FROM spools WHERE id = ?", (merge_id,))
        merge_row = await cur_m.fetchone()
        if not keep_row or not merge_row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="One or both spools were not found.")

        if _is_spool_actively_printing(merge_id) or _is_spool_actively_printing(keep_id):
            raise HTTPException(status_code=409, detail="Finish the current print before merging its spools.")
        if keep_row["drying_until"] and merge_row["drying_until"]:
            raise HTTPException(status_code=409, detail="Stop one of the two dryer timers before merging.")

        # 1. Reassign usage logs, drying logs, and shopping_list references
        c_ul = await conn.execute("UPDATE spool_usage_logs SET spool_id = ? WHERE spool_id = ?", (keep_id, merge_id))
        moved_usage_logs = c_ul.rowcount
        c_dl = await conn.execute("UPDATE spool_drying_logs SET spool_id = ? WHERE spool_id = ?", (keep_id, merge_id))
        moved_drying_logs = c_dl.rowcount
        await conn.execute("UPDATE shopping_list SET source_spool_id = ? WHERE source_spool_id = ?", (keep_id, merge_id))

        # 2. Rewrite prints.slot_breakdown_json references so print history always links to keep_id
        updated_prints = 0
        cur_pr = await conn.execute("SELECT id, slot_breakdown_json FROM prints WHERE slot_breakdown_json LIKE ?", (f"%{merge_id}%",))
        for pr_row in await cur_pr.fetchall():
            try:
                bd = json.loads(pr_row["slot_breakdown_json"] or "[]")
            except (TypeError, ValueError):
                continue
            if not isinstance(bd, list):
                continue
            changed = False
            for item in bd:
                if not isinstance(item, dict):
                    continue
                for key in ("spool_id", "history_spool_id"):
                    if str(item.get(key)) == str(merge_id):
                        item[key] = keep_id
                        changed = True
            if changed:
                await conn.execute(
                    "UPDATE prints SET slot_breakdown_json = ? WHERE id = ?",
                    (json.dumps(bd, ensure_ascii=False), int(pr_row["id"])),
                )
                updated_prints += 1

        # 3. Safely move slot assignments from merge_id -> keep_id
        cur_sa = await conn.execute(
            "SELECT printer_id, ams_id, slot_id, manual_lock FROM slot_assignments WHERE spool_id = ?",
            (merge_id,),
        )
        merge_slots = await cur_sa.fetchall()
        cur_keep_sa = await conn.execute("SELECT printer_id, ams_id, slot_id FROM slot_assignments WHERE spool_id = ?", (keep_id,))
        keep_has_slot = (await cur_keep_sa.fetchone()) is not None
        if not keep_has_slot:
            mounted = await conn.execute("SELECT id FROM printers WHERE mounted_spool_id = ?", (keep_id,))
            keep_has_slot = (await mounted.fetchone()) is not None
        mounted_pid = None
        if not keep_has_slot and not merge_slots:
            # Older backups can contain only a holder, without a corresponding slot row.
            mounted = await conn.execute("SELECT id FROM printers WHERE mounted_spool_id = ? LIMIT 1", (merge_id,))
            holder = await mounted.fetchone()
            mounted_pid = holder["id"] if holder else None
        for sa in merge_slots:
            if not keep_has_slot:
                await conn.execute(
                    "UPDATE slot_assignments SET spool_id = ?, updated_at = datetime('now') WHERE printer_id = ? AND ams_id = ? AND slot_id = ?",
                    (keep_id, int(sa["printer_id"]), int(sa["ams_id"]), int(sa["slot_id"])),
                )
                keep_has_slot = True
                if (sa["ams_id"], sa["slot_id"]) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID):
                    mounted_pid = sa["printer_id"]
            else:
                await conn.execute(
                    "DELETE FROM slot_assignments WHERE printer_id = ? AND ams_id = ? AND slot_id = ? AND spool_id = ?",
                    (int(sa["printer_id"]), int(sa["ams_id"]), int(sa["slot_id"]), merge_id),
                )

        await conn.execute("UPDATE printers SET mounted_spool_id = NULL WHERE mounted_spool_id = ?", (merge_id,))
        if mounted_pid is not None:
            await conn.execute("UPDATE printers SET mounted_spool_id = ? WHERE id = ?", (keep_id, mounted_pid))

        # Carry over the most recent drying record and any single running timer.
        if str(merge_row["last_dried_at"] or "") > str(keep_row["last_dried_at"] or ""):
            await conn.execute(
                "UPDATE spools SET last_dried_at=?, last_dried_hours=?, last_dried_temp=? WHERE id=?",
                (merge_row["last_dried_at"], merge_row["last_dried_hours"], merge_row["last_dried_temp"], keep_id),
            )
        if merge_row["drying_until"]:
            await conn.execute(
                "UPDATE spools SET drying_started_at=?, drying_until=?, drying_target_temp=? WHERE id=?",
                (merge_row["drying_started_at"], merge_row["drying_until"], merge_row["drying_target_temp"], keep_id),
            )

        # 4. Merge metadata (RFID, Cloud ID, weight_used, subtype, brand, color_name, notes, location, cost_per_kg)
        keep_tu = _clean_rfid_norm(keep_row["tray_uuid"])
        merge_tu = _clean_rfid_norm(merge_row["tray_uuid"])
        eff_tu = keep_tu or merge_tu or None

        keep_tag = _clean_rfid_norm(keep_row["tag_uid"])
        merge_tag = _clean_rfid_norm(merge_row["tag_uid"])
        eff_tag = keep_tag or merge_tag or None
        eff_is_rfid = 1 if (keep_row["is_rfid"] or merge_row["is_rfid"] or eff_tu or eff_tag) else 0

        keep_cid = keep_row["cloud_spool_id"]
        merge_cid = merge_row["cloud_spool_id"]
        eff_cid = keep_cid if keep_cid is not None else merge_cid
        if keep_cid is not None and merge_cid is not None and int(keep_cid) != int(merge_cid):
            await conn.execute(
                "INSERT INTO deleted_cloud_spools (cloud_spool_id, cloud_deleted) VALUES (?, 0) "
                "ON CONFLICT(cloud_spool_id) DO NOTHING",
                (int(merge_cid),),
            )

        keep_lw = float(keep_row["label_weight"] or 1000.0)
        keep_wu = float(keep_row["weight_used"] or 0.0)
        merge_wu = float(merge_row["weight_used"] or 0.0)
        if wmode == "sum":
            eff_wu = round(min(keep_lw, max(0.0, keep_wu + merge_wu)), 2)
        elif wmode == "keep":
            eff_wu = round(min(keep_lw, max(0.0, keep_wu)), 2)
        else:
            eff_wu = round(min(keep_lw, max(0.0, keep_wu, merge_wu)), 2)

        keep_brand = str(keep_row["brand"] or "").strip() or str(merge_row["brand"] or "").strip() or "Bambu Lab"
        keep_sub = str(keep_row["subtype"] or "").strip() or str(merge_row["subtype"] or "").strip()
        keep_cname = str(keep_row["color_name"] or "").strip()
        merge_cname = str(merge_row["color_name"] or "").strip()
        eff_cname = keep_cname if (keep_cname and not keep_cname.startswith("#")) else (merge_cname or keep_cname)
        eff_cost = keep_row["cost_per_kg"] if keep_row["cost_per_kg"] is not None else merge_row["cost_per_kg"]
        keep_notes = str(keep_row["notes"] or "").strip()
        merge_notes = str(merge_row["notes"] or "").strip()
        if keep_notes and merge_notes and merge_notes.lower() not in keep_notes.lower():
            eff_notes = f"{keep_notes} | {merge_notes}"[:500]
        else:
            eff_notes = keep_notes or merge_notes

        # Delete duplicate FIRST if it holds a unique cloud_spool_id/RFID index, then update keep_row
        await conn.execute("DELETE FROM spools WHERE id = ?", (merge_id,))
        await conn.execute(
            """UPDATE spools
               SET brand = ?, subtype = ?, color_name = ?, weight_used = ?,
                   tray_uuid = ?, tag_uid = ?, is_rfid = ?, cloud_spool_id = ?,
                   cost_per_kg = ?, notes = ?, storage_location = ?, ean_barcode = ?, updated_at = datetime('now')
               WHERE id = ?""",
            (
                keep_brand,
                keep_sub,
                eff_cname,
                eff_wu,
                eff_tu,
                eff_tag,
                eff_is_rfid,
                eff_cid,
                eff_cost,
                eff_notes,
                keep_row["storage_location"] or merge_row["storage_location"],
                keep_row["ean_barcode"] or merge_row["ean_barcode"],
                keep_id,
            ),
        )
        await conn.commit()
    finally:
        await conn.close()
    await hub.reload_active_printer_meta()
    await hub.broadcast("refresh")
    return {
        "ok": True,
        "keep_spool_id": keep_id,
        "deleted_spool_id": merge_id,
        "moved_usage_logs": moved_usage_logs,
        "moved_drying_logs": moved_drying_logs,
        "updated_prints": updated_prints,
        "weight_used": eff_wu,
    }


@router.post("/api/spools/cleanup-orphans")
async def cleanup_orphan_spool_refs():
    """Remove stale slot_assignments pointing to missing or archived spools."""
    conn = await get_db()
    try:
        cur = await conn.execute(
            """DELETE FROM slot_assignments
               WHERE spool_id IS NOT NULL AND spool_id NOT IN (SELECT id FROM spools WHERE archived = 0)"""
        )
        removed = cur.rowcount
        await conn.commit()
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "removed_slot_assignments": removed}


