"""Comprehensive read-only importer from Bambuddy SQLite database.

Safely imports & enriches (strictly read-only on bambuddy.db, idempotent on bambuspool.db):
- Printer config + print_hours_offset & runtime_seconds (motogodziny A1 Mini!)
- Bambu Cloud credentials & PLN / kWh cost settings
- Spools & AMS Lite slot assignments
- Print history + PNG thumbnails + finish camera photos + MakerWorld links + favorites + .3mf archive paths
- Printer Maintenance tasks & full maintenance history (translated to Polish for A1 Mini)
- 638 Filament Color Catalog entries & 91 Empty Spool Tare weights
"""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from .bambu_cloud import (
    fetch_cloud_tasks,
    hex6,
    normalize_rgba,
    validate_and_get_uid,
)
from .db import (
    ensure_dirs,
    get_data_dir,
    get_db,
    get_setting,
    set_setting,
)

logger = logging.getLogger(__name__)

DEFAULT_BAMBUDDY_DATA_DIR = Path(r"C:\ProgramData\Bambuddy\data")

MAINT_TRANSLATIONS_PL: dict[str, tuple[str, str, str]] = {
    "Lubricate Linear Rails": (
        "Smarowanie prowadnic liniowych (X/Y/Z)",
        "Nałóż cienką warstwę oleju/smaru na prowadnice liniowe dla cichej i płynnej pracy.",
        "💧",
    ),
    "Clean Linear Rails": (
        "Czyszczenie prowadnic liniowych",
        "Przetrzyj prowadnice czystą ściereczką z mikrofibry z kurzu i starego smaru.",
        "✨",
    ),
    "Clean Nozzle/Hotend": (
        "Czyszczenie dyszy i hotendu",
        "Oczyść dyszę oraz silikonową skarpetę z nagaru i resztek filamentu.",
        "🔥",
    ),
    "Check Belt Tension": (
        "Kontrola naciągu pasków X/Y",
        "Sprawdź naciąg pasków osi X i Y oraz wykonaj kalibrację tłumienia drgań.",
        "📏",
    ),
    "Clean Build Plate": (
        "Mycie płyty stołu PEI",
        "Umyj płytę stołu ciepłą wodą z płynem do naczyń (usuwa tłuszcz i poprawia adhezję).",
        "🧼",
    ),
    "Check PTFE Tube": (
        "Kontrola rurek PTFE (AMS Lite)",
        "Sprawdź rurki teflonowe PTFE i rozdzielacz nad głowicą pod kątem zużycia.",
        "🔌",
    ),
    "Clean Carbon Rods": (
        "Czyszczenie prętów węglowych",
        "Przetrzyj pręty suchą ściereczką bezpyłową (z IPA).",
        "✨",
    ),
    "Lubricate Steel Rods": (
        "Smarowanie wałków stalowych / śruby Z",
        "Nałóż smar na śrubę trapezową osi Z.",
        "💧",
    ),
    "Clean Steel Rods": (
        "Czyszczenie wałków stalowych",
        "Przetrzyj wałki suchą ściereczką z mikrofibry.",
        "✨",
    ),
}


def _is_nonzero_rfid(val: str | None) -> bool:
    if not val:
        return False
    s = val.strip().upper()
    return len(s) >= 8 and any(ch != "0" for ch in s)


def _find_bambuddy_photo(bambuddy_data_dir: Path, pa_row: sqlite3.Row) -> Path | None:
    raw_photos = pa_row["photos"]
    if not raw_photos:
        return None
    try:
        names = json.loads(raw_photos) if isinstance(raw_photos, str) else []
    except Exception:
        return None
    if not names or not isinstance(names, list):
        return None
    photo_name = str(names[0]).strip()
    if not photo_name:
        return None

    candidates: list[Path] = []
    if pa_row["file_path"]:
        arch_dir = (bambuddy_data_dir / str(pa_row["file_path"])).parent
        candidates.extend([arch_dir / photo_name, arch_dir / "photos" / photo_name])
    if pa_row["thumbnail_path"]:
        th_dir = (bambuddy_data_dir / str(pa_row["thumbnail_path"])).parent
        candidates.extend([th_dir / photo_name, th_dir / "photos" / photo_name])
    candidates.append(bambuddy_data_dir / "photos" / photo_name)

    for c in candidates:
        if c.is_file():
            return c
    return None


async def import_from_bambuddy(bambuddy_data_dir: Path = DEFAULT_BAMBUDDY_DATA_DIR) -> dict[str, Any]:
    db_file = bambuddy_data_dir / "bambuddy.db"
    if not db_file.is_file():
        return {"ok": False, "error": f"Bambuddy database not found at {db_file}"}

    ensure_dirs()
    uri = f"file:{db_file.as_posix()}?mode=ro"
    src = sqlite3.connect(uri, uri=True)
    src.row_factory = sqlite3.Row

    dst = await get_db()
    stats = {
        "ok": True,
        "printers": 0,
        "spools": 0,
        "assignments": 0,
        "prints": 0,
        "prints_enriched": 0,
        "usage_logs": 0,
        "thumbnails_copied": 0,
        "photos_copied": 0,
        "maintenance_items": 0,
        "maintenance_logs": 0,
        "colors_imported": 0,
        "spool_tares_imported": 0,
        "cloud_configured": False,
        "cloud_uid": None,
        "cloud_baseline_task_id": None,
    }

    try:
        src_tables = {r["name"] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        # 1. Settings
        src_settings = {r["key"]: r["value"] for r in src.execute("SELECT key, value FROM settings")}
        default_cost_kg = 60.0
        if src_settings.get("default_filament_cost"):
            try:
                default_cost_kg = float(src_settings["default_filament_cost"])
                await set_setting(dst, "default_cost_per_kg", str(default_cost_kg))
            except ValueError:
                pass
        if src_settings.get("currency"):
            await set_setting(dst, "currency", src_settings["currency"])
        if src_settings.get("bambu_cloud_token"):
            existing_tok = await get_setting(dst, "bambu_cloud_token")
            if not existing_tok:
                await set_setting(dst, "bambu_cloud_token", src_settings["bambu_cloud_token"])
            stats["cloud_configured"] = True
        if src_settings.get("bambu_cloud_email"):
            await set_setting(dst, "bambu_cloud_email", src_settings["bambu_cloud_email"])
        if src_settings.get("bambu_cloud_region"):
            await set_setting(dst, "bambu_cloud_region", src_settings["bambu_cloud_region"])

        energy_rate = float(await get_setting(dst, "energy_cost_per_kwh", "1.15") or 1.15)
        avg_watts = float(await get_setting(dst, "printer_avg_watts", "95") or 95.0)

        # 2. Printers (including print_hours_offset & runtime_seconds!)
        printer_id_map: dict[int, int] = {}
        for pr in src.execute("SELECT * FROM printers"):
            raw_name = (pr["name"] or "").strip()
            clean_name = (
                f"Bambu Lab {pr['model'] or 'A1 Mini'}"
                if (not raw_name or raw_name.lower().startswith("printer at "))
                else raw_name
            )
            hours_offset = float(pr["print_hours_offset"] or 0.0)
            runtime_sec = int(pr["runtime_seconds"] or 0)

            await dst.execute(
                """
                INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active, print_hours_offset, runtime_seconds)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(serial_number) DO UPDATE SET
                    ip_address = excluded.ip_address,
                    access_code = CASE WHEN printers.access_code = '' THEN excluded.access_code ELSE printers.access_code END,
                    model = excluded.model,
                    print_hours_offset = CASE WHEN printers.print_hours_offset = 0 THEN excluded.print_hours_offset ELSE printers.print_hours_offset END,
                    runtime_seconds = MAX(printers.runtime_seconds, excluded.runtime_seconds)
                """,
                (
                    clean_name,
                    pr["serial_number"],
                    pr["ip_address"],
                    pr["access_code"],
                    pr["model"] or "A1 Mini",
                    int(pr["is_active"] if pr["is_active"] is not None else 1),
                    hours_offset,
                    runtime_sec,
                ),
            )
            cur = await dst.execute("SELECT id FROM printers WHERE serial_number = ?", (pr["serial_number"],))
            dst_pr = await cur.fetchone()
            if dst_pr:
                printer_id_map[int(pr["id"])] = int(dst_pr["id"])
                stats["printers"] += 1

        default_dst_printer_id = next(iter(printer_id_map.values()), None)

        # 3. Spools
        spool_id_map: dict[int, int] = {}
        spool_cost_map: dict[int, float] = {}
        for sp in src.execute("SELECT * FROM spool ORDER BY id ASC"):
            bb_spool_id = int(sp["id"])
            cur = await dst.execute("SELECT id FROM spools WHERE bambuddy_spool_id = ?", (bb_spool_id,))
            existing_sp = await cur.fetchone()

            brand_raw = (sp["brand"] or "Bambu Lab").strip()
            if brand_raw.lower() == "bambu":
                brand_raw = "Bambu Lab"

            tag_uid = (sp["tag_uid"] or "").strip().upper()
            tray_uuid = (sp["tray_uuid"] or "").strip().upper()
            is_rfid = 1 if (sp["tag_type"] == "bambulab" or _is_nonzero_rfid(tray_uuid) or _is_nonzero_rfid(tag_uid)) else 0
            archived = 1 if sp["archived_at"] else 0
            weight_used = round(float(sp["weight_used"] or 0.0), 2)
            label_weight = float(sp["label_weight"] or 1000.0)
            core_weight = (float(sp["core_weight"]) if sp["core_weight"] is not None else 250.0)
            cost_per_kg = float(sp["cost_per_kg"]) if sp["cost_per_kg"] is not None else None
            rgba = normalize_rgba(sp["rgba"])

            if existing_sp:
                dst_sp_id = int(existing_sp["id"])
            else:
                cur_ins = await dst.execute(
                    """
                    INSERT INTO spools (
                        brand, material, subtype, color_name, rgba,
                        label_weight, core_weight, weight_used, cost_per_kg,
                        tag_uid, tray_uuid, is_rfid, notes, archived,
                        bambuddy_spool_id, last_used_at, last_dried_at, last_dried_temp, last_dried_hours, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, datetime('now')))
                    """,
                    (
                        brand_raw,
                        (sp["material"] or "PLA").strip(),
                        (sp["subtype"] or "").strip(),
                        (sp["color_name"] or "").strip(),
                        rgba,
                        label_weight,
                        core_weight,
                        weight_used,
                        cost_per_kg,
                        tag_uid if _is_nonzero_rfid(tag_uid) else None,
                        tray_uuid if _is_nonzero_rfid(tray_uuid) else None,
                        is_rfid,
                        sp["note"],
                        archived,
                        bb_spool_id,
                        sp["last_used"],
                        sp["last_dried_at"],
                        sp["last_dried_temp"],
                        sp["last_dried_hours"],
                        sp["created_at"],
                    ),
                )
                dst_sp_id = int(cur_ins.lastrowid)
                stats["spools"] += 1

            spool_id_map[bb_spool_id] = dst_sp_id
            spool_cost_map[dst_sp_id] = cost_per_kg if cost_per_kg is not None else default_cost_kg

        # 4. Slot Assignments
        for sa in src.execute("SELECT * FROM spool_assignment"):
            dst_pr_id = printer_id_map.get(int(sa["printer_id"]), default_dst_printer_id)
            dst_sp_id = spool_id_map.get(int(sa["spool_id"]))
            if not dst_pr_id or not dst_sp_id:
                continue
            ams_id = int(sa["ams_id"] or 0)
            slot_id = int(sa["tray_id"] or 0)
            if ams_id in (254, 255) or slot_id in (254, 255):
                ams_id, slot_id = 255, 0

            cur_sp = await dst.execute("SELECT is_rfid FROM spools WHERE id = ?", (dst_sp_id,))
            sp_row = await cur_sp.fetchone()
            manual_lock = 0 if (sp_row and int(sp_row["is_rfid"]) == 1) else 1

            await dst.execute(
                """
                INSERT OR IGNORE INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock)
                VALUES (?, ?, ?, ?, ?)
                """,
                (dst_pr_id, ams_id, slot_id, dst_sp_id, manual_lock),
            )
            stats["assignments"] += 1

        # 5. Print Archives + Thumbnails + Photos + Rich Metadata
        archive_id_map: dict[int, int] = {}
        for pa in src.execute("SELECT * FROM print_archives WHERE deleted_at IS NULL ORDER BY id ASC"):
            bb_arch_id = int(pa["id"])

            # Copy finish photo if present
            photo_filename = None
            src_photo = _find_bambuddy_photo(bambuddy_data_dir, pa)
            if src_photo is not None:
                photo_filename = f"bb_photo_{bb_arch_id}{src_photo.suffix.lower() or '.jpg'}"
                dst_photo = (get_data_dir() / "photos") / photo_filename
                if not dst_photo.is_file():
                    shutil.copy2(src_photo, dst_photo)
                    stats["photos_copied"] += 1

            # Locate archived .3mf file on disk
            arch_3mf_str = None
            if pa["file_path"]:
                cand_3mf = bambuddy_data_dir / str(pa["file_path"])
                if cand_3mf.is_file():
                    arch_3mf_str = str(cand_3mf)

            dur_sec = int(pa["print_time_seconds"] or 0)
            e_kwh = round((dur_sec / 3600.0) * (avg_watts / 1000.0), 3) if dur_sec > 0 else 0.0
            e_pln = round(e_kwh * energy_rate, 2) if e_kwh > 0 else 0.0

            cur = await dst.execute("SELECT id FROM prints WHERE bambuddy_archive_id = ?", (bb_arch_id,))
            existing_pr = await cur.fetchone()
            if existing_pr:
                dst_pid = int(existing_pr["id"])
                archive_id_map[bb_arch_id] = dst_pid
                # Enrich existing print record with newly supported Bambuddy metadata!
                await dst.execute(
                    """
                    UPDATE prints
                    SET photo_file = COALESCE(photo_file, ?),
                        archive_3mf_path = COALESCE(archive_3mf_path, ?),
                        makerworld_url = COALESCE(makerworld_url, ?),
                        designer = COALESCE(designer, ?),
                        is_favorite = MAX(COALESCE(is_favorite, 0), ?),
                        notes = COALESCE(notes, ?),
                        layer_height = COALESCE(layer_height, ?),
                        total_layers = COALESCE(total_layers, ?),
                        energy_kwh = COALESCE(energy_kwh, ?),
                        energy_cost_pln = COALESCE(energy_cost_pln, ?)
                    WHERE id = ?
                    """,
                    (
                        photo_filename,
                        arch_3mf_str,
                        pa["makerworld_url"],
                        pa["designer"],
                        int(pa["is_favorite"] or 0),
                        pa["notes"],
                        pa["layer_height"],
                        pa["total_layers"],
                        e_kwh,
                        e_pln,
                        dst_pid,
                    ),
                )
                stats["prints_enriched"] += 1
                continue

            thumb_filename = None
            rel_thumb = (pa["thumbnail_path"] or "").strip()
            if rel_thumb:
                cand1 = bambuddy_data_dir / rel_thumb
                cand2 = bambuddy_data_dir / "archive" / rel_thumb
                src_thumb = cand1 if cand1.is_file() else (cand2 if cand2.is_file() else None)
                if src_thumb is not None:
                    thumb_filename = f"bb_{bb_arch_id}.png"
                    dst_thumb = (get_data_dir() / "thumbnails") / thumb_filename
                    if not dst_thumb.is_file():
                        shutil.copy2(src_thumb, dst_thumb)
                        stats["thumbnails_copied"] += 1

            grams = round(float(pa["filament_used_grams"] or 0.0), 2)
            cost_pln = round((grams / 1000.0) * default_cost_kg, 2)
            title = (pa["print_name"] or pa["filename"] or f"Wydruk #{bb_arch_id}").strip()
            for ext in (".gcode.3mf", ".3mf", ".gcode"):
                if title.lower().endswith(ext):
                    title = title[: -len(ext)]

            fcol = hex6(pa["filament_color"]) if pa["filament_color"] else None
            subtask_id = str(pa["subtask_id"]).strip() if pa["subtask_id"] and str(pa["subtask_id"]) != "0" else None
            dst_pr_id = printer_id_map.get(int(pa["printer_id"] or 0), default_dst_printer_id)
            pr_status = pa["status"] or "completed"
            already_deducted = 0 if pr_status == "printing" else 1

            cur_ins = await dst.execute(
                """
                INSERT INTO prints (
                    printer_id, title, filename, status, source, subtask_id,
                    bambuddy_archive_id, plate_index, filament_grams, filament_type,
                    filament_color, cost_pln, duration_seconds, thumbnail_file,
                    photo_file, archive_3mf_path, is_favorite, makerworld_url, designer,
                    notes, layer_height, total_layers, energy_kwh, energy_cost_pln,
                    grams_deducted, started_at, completed_at, created_at
                ) VALUES (?, ?, ?, ?, 'lan', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, datetime('now')))
                """,
                (
                    dst_pr_id,
                    title,
                    pa["filename"] or "",
                    pr_status,
                    subtask_id,
                    bb_arch_id,
                    pa["plate_id"],
                    grams,
                    pa["filament_type"],
                    fcol,
                    cost_pln,
                    dur_sec,
                    thumb_filename,
                    photo_filename,
                    arch_3mf_str,
                    int(pa["is_favorite"] or 0),
                    pa["makerworld_url"],
                    pa["designer"],
                    pa["notes"],
                    pa["layer_height"],
                    pa["total_layers"],
                    e_kwh,
                    e_pln,
                    already_deducted,
                    pa["started_at"],
                    pa["completed_at"],
                    pa["created_at"],
                ),
            )
            archive_id_map[bb_arch_id] = int(cur_ins.lastrowid)
            stats["prints"] += 1

        # 6. Spool Usage History
        for uh in src.execute("SELECT * FROM spool_usage_history ORDER BY id ASC"):
            bb_log_id = int(uh["id"])
            dst_sp_id = spool_id_map.get(int(uh["spool_id"] or 0))
            if not dst_sp_id:
                continue
            dst_print_id = archive_id_map.get(int(uh["archive_id"])) if uh["archive_id"] is not None else None
            dst_pr_id = printer_id_map.get(int(uh["printer_id"] or 0), default_dst_printer_id)
            grams = round(float(uh["weight_used"] or 0.0), 2)
            cost_pln = round((grams / 1000.0) * spool_cost_map.get(dst_sp_id, default_cost_kg), 2)

            cur_log = await dst.execute(
                """
                INSERT OR IGNORE INTO spool_usage_logs (
                    spool_id, print_id, printer_id, print_title,
                    grams_used, cost_pln, status, source, bambuddy_log_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'lan', ?, COALESCE(?, datetime('now')))
                """,
                (
                    dst_sp_id,
                    dst_print_id,
                    dst_pr_id,
                    uh["print_name"] or "Wydruk",
                    grams,
                    cost_pln,
                    uh["status"] or "completed",
                    bb_log_id,
                    uh["created_at"],
                ),
            )
            if cur_log.rowcount and cur_log.rowcount > 0:
                stats["usage_logs"] += 1

        # 7. Printer Maintenance Tasks & History
        if "printer_maintenance" in src_tables and "maintenance_types" in src_tables and default_dst_printer_id:
            mtypes = {
                int(r["id"]): dict(r)
                for r in src.execute("SELECT * FROM maintenance_types")
            }
            maint_id_map: dict[int, tuple[int, str]] = {}
            for pm in src.execute("SELECT * FROM printer_maintenance ORDER BY id ASC"):
                bb_pm_id = int(pm["id"])
                mt = mtypes.get(int(pm["maintenance_type_id"]), {})
                en_name = str(mt.get("name") or f"Zadanie #{bb_pm_id}")
                pl_name, pl_desc, icon = MAINT_TRANSLATIONS_PL.get(
                    en_name,
                    (en_name, str(mt.get("description") or ""), "🔧"),
                )
                interval_h = float(
                    pm["custom_interval_hours"]
                    if pm["custom_interval_hours"] is not None
                    else (mt.get("default_interval_hours") or 50.0)
                )
                dst_pr_id = printer_id_map.get(int(pm["printer_id"] or 0), default_dst_printer_id)

                await dst.execute(
                    """
                    INSERT OR IGNORE INTO maintenance_items (
                        printer_id, key_code, name, description, interval_hours,
                        icon, enabled, last_performed_at, last_performed_hours, bambuddy_maint_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        dst_pr_id,
                        en_name,
                        pl_name,
                        pl_desc,
                        interval_h,
                        icon,
                        int(pm["enabled"] if pm["enabled"] is not None else 1),
                        pm["last_performed_at"],
                        round(float(pm["last_performed_hours"] or 0.0), 2),
                        bb_pm_id,
                    ),
                )
                cur_mi = await dst.execute(
                    "SELECT id, name FROM maintenance_items WHERE bambuddy_maint_id = ?",
                    (bb_pm_id,),
                )
                mi_row = await cur_mi.fetchone()
                if mi_row:
                    maint_id_map[bb_pm_id] = (int(mi_row["id"]), str(mi_row["name"]))
                    stats["maintenance_items"] += 1

            if "maintenance_history" in src_tables:
                for mh in src.execute("SELECT * FROM maintenance_history ORDER BY id ASC"):
                    bb_hist_id = int(mh["id"])
                    mapped = maint_id_map.get(int(mh["printer_maintenance_id"] or 0))
                    if not mapped:
                        continue
                    dst_mi_id, dst_mi_name = mapped
                    cur_mh = await dst.execute(
                        """
                        INSERT OR IGNORE INTO maintenance_logs (
                            maintenance_item_id, printer_id, item_name,
                            performed_at, hours_at_maintenance, notes, bambuddy_hist_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            dst_mi_id,
                            default_dst_printer_id,
                            dst_mi_name,
                            mh["performed_at"],
                            round(float(mh["hours_at_maintenance"] or 0.0), 2),
                            mh["notes"],
                            bb_hist_id,
                        ),
                    )
                    if cur_mh.rowcount and cur_mh.rowcount > 0:
                        stats["maintenance_logs"] += 1

        # 8. Color Catalog (638 colors) & Spool Tare Catalog (91 empty spool weights)
        if "color_catalog" in src_tables:
            cur_cc = await dst.execute("SELECT COUNT(*) AS cnt FROM color_catalog")
            if int((await cur_cc.fetchone())["cnt"] or 0) == 0:
                rows_cc = [
                    (
                        str(r["manufacturer"] or "Bambu Lab").strip(),
                        str(r["material"] or "").strip(),
                        str(r["color_name"] or "").strip(),
                        hex6(r["hex_color"]),
                    )
                    for r in src.execute("SELECT manufacturer, material, color_name, hex_color FROM color_catalog")
                    if r["color_name"] and r["hex_color"]
                ]
                await dst.executemany(
                    "INSERT INTO color_catalog (manufacturer, material, color_name, hex_color) VALUES (?, ?, ?, ?)",
                    rows_cc,
                )
                stats["colors_imported"] = len(rows_cc)

        if "spool_catalog" in src_tables:
            for sc in src.execute("SELECT name, weight FROM spool_catalog WHERE name IS NOT NULL AND weight > 0"):
                cur_sc = await dst.execute(
                    "INSERT OR IGNORE INTO spool_catalog (name, core_weight) VALUES (?, ?)",
                    (str(sc["name"]).strip(), float(sc["weight"])),
                )
                if cur_sc.rowcount and cur_sc.rowcount > 0:
                    stats["spool_tares_imported"] += 1

        await dst.commit()

        # 9. Validate Cloud token & initialize cloud_baseline_task_id
        token = await get_setting(dst, "bambu_cloud_token")
        region = await get_setting(dst, "bambu_cloud_region", "global") or "global"
        if token:
            v = await validate_and_get_uid(token, region)
            if v.get("valid") and v.get("uid"):
                await set_setting(dst, "bambu_cloud_uid", v["uid"])
                stats["cloud_uid"] = v["uid"]
            existing_baseline = await get_setting(dst, "cloud_baseline_task_id")
            if existing_baseline is None:
                try:
                    tasks_data = await fetch_cloud_tasks(token, region, limit=25)
                    hits = tasks_data.get("hits") or []
                    max_tid = max((int(h.get("id") or 0) for h in hits), default=0)
                    await set_setting(dst, "cloud_baseline_task_id", str(max_tid))
                    stats["cloud_baseline_task_id"] = str(max_tid)
                except Exception as exc:
                    logger.warning("Could not fetch initial Cloud baseline during import: %s", exc)
            else:
                stats["cloud_baseline_task_id"] = existing_baseline
            await dst.commit()

        return stats
    finally:
        src.close()
        await dst.close()
