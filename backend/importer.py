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


def _col(row: Any, key: str, default: Any = None) -> Any:
    try:
        return row[key] if key in row.keys() else default
    except Exception:
        return default


_SAFE_IMPORT_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _safe_bambuddy_child(base_root: Path, candidate: Path) -> Path | None:
    try:
        resolved = candidate.resolve()
        if resolved.is_relative_to(base_root) and resolved.is_file():
            return resolved
    except (OSError, ValueError):
        return None
    return None


def _find_bambuddy_photo(bambuddy_data_dir: Path, pa_row: sqlite3.Row) -> Path | None:
    raw_photos = _col(pa_row, "photos")
    if not raw_photos:
        return None
    try:
        names = json.loads(raw_photos) if isinstance(raw_photos, str) else []
    except Exception:
        return None
    if not names or not isinstance(names, list):
        return None
    photo_name = str(names[0]).strip()
    if not photo_name or Path(photo_name).is_absolute():
        return None

    base_root = bambuddy_data_dir.resolve()
    candidates: list[Path] = []
    if _col(pa_row, "file_path"):
        rel_fp = str(_col(pa_row, "file_path")).strip()
        if rel_fp and not Path(rel_fp).is_absolute():
            arch_dir = (base_root / rel_fp).parent
            candidates.extend([arch_dir / photo_name, arch_dir / "photos" / photo_name])
    if _col(pa_row, "thumbnail_path"):
        rel_th = str(_col(pa_row, "thumbnail_path")).strip()
        if rel_th and not Path(rel_th).is_absolute():
            th_dir = (base_root / rel_th).parent
            candidates.extend([th_dir / photo_name, th_dir / "photos" / photo_name])
    candidates.append(base_root / "photos" / photo_name)

    for c in candidates:
        safe_c = _safe_bambuddy_child(base_root, c)
        if safe_c is not None and safe_c.suffix.lower() in _SAFE_IMPORT_IMAGE_EXTS:
            return safe_c
    return None


async def import_from_bambuddy(bambuddy_data_dir: Path = DEFAULT_BAMBUDDY_DATA_DIR) -> dict[str, Any]:
    base_root = bambuddy_data_dir.resolve()
    db_file = base_root / "bambuddy.db"
    if not db_file.is_file():
        return {"ok": False, "error": f"Bambuddy database not found at {db_file}"}

    ensure_dirs()
    uri = f"{db_file.as_uri()}?mode=ro"
    src = sqlite3.connect(uri, uri=True)
    src.row_factory = sqlite3.Row

    dst = None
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
        dst = await get_db()
        src_tables = {r["name"] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        # 1. Settings
        src_settings = (
            {r["key"]: r["value"] for r in src.execute("SELECT key, value FROM settings")}
            if "settings" in src_tables
            else {}
        )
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
        for pr in (src.execute("SELECT * FROM printers") if "printers" in src_tables else []):
            raw_name = (_col(pr, "name") or "").strip()
            clean_name = (
                f"Bambu Lab {_col(pr, 'model') or 'A1 Mini'}"
                if (not raw_name or raw_name.lower().startswith("printer at "))
                else raw_name
            )
            hours_offset = float(_col(pr, "print_hours_offset") or 0.0)
            runtime_sec = int(_col(pr, "runtime_seconds") or 0)

            cur_act = await dst.execute("SELECT 1 FROM printers WHERE is_active = 1 LIMIT 1")
            has_active = (await cur_act.fetchone()) is not None
            raw_act = int(_col(pr, "is_active") if _col(pr, "is_active") is not None else 1)
            eff_is_active = 0 if has_active else (1 if raw_act else 0)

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
                    _col(pr, "ip_address") or "",
                    _col(pr, "access_code") or "",
                    _col(pr, "model") or "A1 Mini",
                    eff_is_active,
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
        for sp in (src.execute("SELECT * FROM spool ORDER BY id ASC") if "spool" in src_tables else []):
            bb_spool_id = int(sp["id"])
            cur = await dst.execute("SELECT id FROM spools WHERE bambuddy_spool_id = ?", (bb_spool_id,))
            existing_sp = await cur.fetchone()

            brand_raw = (_col(sp, "brand") or "Bambu Lab").strip()
            if brand_raw.lower() == "bambu":
                brand_raw = "Bambu Lab"

            tag_uid = (_col(sp, "tag_uid") or "").strip().upper()
            tray_uuid = (_col(sp, "tray_uuid") or "").strip().upper()
            is_rfid = 1 if (_col(sp, "tag_type") == "bambulab" or _is_nonzero_rfid(tray_uuid) or _is_nonzero_rfid(tag_uid)) else 0
            archived = 1 if _col(sp, "archived_at") else 0
            weight_used = round(float(_col(sp, "weight_used") or 0.0), 2)
            label_weight = float(_col(sp, "label_weight") or 1000.0)
            raw_core = _col(sp, "core_weight")
            core_weight = float(raw_core) if raw_core is not None else 250.0
            raw_cost = _col(sp, "cost_per_kg")
            cost_per_kg = float(raw_cost) if raw_cost is not None else None
            rgba = normalize_rgba(_col(sp, "rgba"))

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
                        (_col(sp, "material") or "PLA").strip(),
                        (_col(sp, "subtype") or "").strip(),
                        (_col(sp, "color_name") or "").strip(),
                        rgba,
                        label_weight,
                        core_weight,
                        weight_used,
                        cost_per_kg,
                        tag_uid if _is_nonzero_rfid(tag_uid) else None,
                        tray_uuid if _is_nonzero_rfid(tray_uuid) else None,
                        is_rfid,
                        _col(sp, "note"),
                        archived,
                        bb_spool_id,
                        _col(sp, "last_used"),
                        _col(sp, "last_dried_at"),
                        _col(sp, "last_dried_temp"),
                        _col(sp, "last_dried_hours"),
                        _col(sp, "created_at"),
                    ),
                )
                dst_sp_id = int(cur_ins.lastrowid)
                stats["spools"] += 1

            spool_id_map[bb_spool_id] = dst_sp_id
            spool_cost_map[dst_sp_id] = cost_per_kg if cost_per_kg is not None else default_cost_kg

        # 4. Slot Assignments
        for sa in (src.execute("SELECT * FROM spool_assignment") if "spool_assignment" in src_tables else []):
            dst_pr_id = printer_id_map.get(int(_col(sa, "printer_id") or 0), default_dst_printer_id)
            dst_sp_id = spool_id_map.get(int(_col(sa, "spool_id") or 0))
            if not dst_pr_id or not dst_sp_id:
                continue
            ams_id = int(_col(sa, "ams_id") or 0)
            slot_id = int(_col(sa, "tray_id") or 0)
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
        pa_rows = []
        if "print_archives" in src_tables:
            pa_cols = {r["name"] for r in src.execute("PRAGMA table_info(print_archives)")}
            pa_sql = (
                "SELECT * FROM print_archives WHERE deleted_at IS NULL ORDER BY id ASC"
                if "deleted_at" in pa_cols
                else "SELECT * FROM print_archives ORDER BY id ASC"
            )
            pa_rows = list(src.execute(pa_sql))
        for pa in pa_rows:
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
            if _col(pa, "file_path"):
                rel_3mf = str(_col(pa, "file_path")).strip()
                if rel_3mf and not Path(rel_3mf).is_absolute():
                    safe_3mf = _safe_bambuddy_child(base_root, base_root / rel_3mf)
                    if safe_3mf is not None:
                        arch_3mf_str = str(safe_3mf)

            dur_sec = int(_col(pa, "print_time_seconds") or 0)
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
                        _col(pa, "makerworld_url"),
                        _col(pa, "designer"),
                        int(_col(pa, "is_favorite") or 0),
                        _col(pa, "notes"),
                        _col(pa, "layer_height"),
                        _col(pa, "total_layers"),
                        e_kwh,
                        e_pln,
                        dst_pid,
                    ),
                )
                stats["prints_enriched"] += 1
                continue

            thumb_filename = None
            rel_thumb = (_col(pa, "thumbnail_path") or "").strip()
            if rel_thumb and not Path(rel_thumb).is_absolute():
                src_thumb = (
                    _safe_bambuddy_child(base_root, base_root / rel_thumb)
                    or _safe_bambuddy_child(base_root, base_root / "archive" / rel_thumb)
                )
                if src_thumb is not None and src_thumb.suffix.lower() in _SAFE_IMPORT_IMAGE_EXTS:
                    thumb_filename = f"bb_{bb_arch_id}{src_thumb.suffix.lower()}"
                    dst_thumb = (get_data_dir() / "thumbnails") / thumb_filename
                    if not dst_thumb.is_file():
                        shutil.copy2(src_thumb, dst_thumb)
                        stats["thumbnails_copied"] += 1

            grams = round(float(_col(pa, "filament_used_grams") or 0.0), 2)
            cost_pln = round((grams / 1000.0) * default_cost_kg, 2)
            title = (_col(pa, "print_name") or _col(pa, "filename") or f"Wydruk #{bb_arch_id}").strip()
            for ext in (".gcode.3mf", ".3mf", ".gcode"):
                if title.lower().endswith(ext):
                    title = title[: -len(ext)]

            fcol_raw = _col(pa, "filament_color")
            fcol = hex6(fcol_raw) if fcol_raw else None
            raw_sub = _col(pa, "subtask_id")
            subtask_id = str(raw_sub).strip() if raw_sub and str(raw_sub) != "0" else None
            dst_pr_id = printer_id_map.get(int(_col(pa, "printer_id") or 0), default_dst_printer_id)
            pr_status = _col(pa, "status") or "completed"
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
                    _col(pa, "filename") or "",
                    pr_status,
                    subtask_id,
                    bb_arch_id,
                    _col(pa, "plate_id"),
                    grams,
                    _col(pa, "filament_type"),
                    fcol,
                    cost_pln,
                    dur_sec,
                    thumb_filename,
                    photo_filename,
                    arch_3mf_str,
                    int(_col(pa, "is_favorite") or 0),
                    _col(pa, "makerworld_url"),
                    _col(pa, "designer"),
                    _col(pa, "notes"),
                    _col(pa, "layer_height"),
                    _col(pa, "total_layers"),
                    e_kwh,
                    e_pln,
                    already_deducted,
                    _col(pa, "started_at"),
                    _col(pa, "completed_at"),
                    _col(pa, "created_at"),
                ),
            )
            archive_id_map[bb_arch_id] = int(cur_ins.lastrowid)
            stats["prints"] += 1

        # 6. Spool Usage History
        for uh in (src.execute("SELECT * FROM spool_usage_history ORDER BY id ASC") if "spool_usage_history" in src_tables else []):
            bb_log_id = int(uh["id"])
            dst_sp_id = spool_id_map.get(int(_col(uh, "spool_id") or 0))
            if not dst_sp_id:
                continue
            raw_aid = _col(uh, "archive_id")
            dst_print_id = archive_id_map.get(int(raw_aid)) if raw_aid is not None else None
            dst_pr_id = printer_id_map.get(int(_col(uh, "printer_id") or 0), default_dst_printer_id)
            grams = round(float(_col(uh, "weight_used") or 0.0), 2)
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
                    _col(uh, "print_name") or "Wydruk",
                    grams,
                    cost_pln,
                    _col(uh, "status") or "completed",
                    bb_log_id,
                    _col(uh, "created_at"),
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
            maint_id_map: dict[int, tuple[int, str, int | None]] = {}
            for pm in src.execute("SELECT * FROM printer_maintenance ORDER BY id ASC"):
                bb_pm_id = int(pm["id"])
                mt = mtypes.get(int(_col(pm, "maintenance_type_id") or 0), {})
                en_name = str(mt.get("name") or f"Zadanie #{bb_pm_id}")
                pl_name, pl_desc, icon = MAINT_TRANSLATIONS_PL.get(
                    en_name,
                    (en_name, str(mt.get("description") or ""), "🔧"),
                )
                custom_int = _col(pm, "custom_interval_hours")
                interval_h = float(
                    custom_int
                    if custom_int is not None
                    else (mt.get("default_interval_hours") or 50.0)
                )
                dst_pr_id = printer_id_map.get(int(_col(pm, "printer_id") or 0), default_dst_printer_id)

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
                        int(_col(pm, "enabled") if _col(pm, "enabled") is not None else 1),
                        _col(pm, "last_performed_at"),
                        round(float(_col(pm, "last_performed_hours") or 0.0), 2),
                        bb_pm_id,
                    ),
                )
                cur_mi = await dst.execute(
                    "SELECT id, name, printer_id FROM maintenance_items WHERE bambuddy_maint_id = ?",
                    (bb_pm_id,),
                )
                mi_row = await cur_mi.fetchone()
                if mi_row:
                    maint_id_map[bb_pm_id] = (int(mi_row["id"]), str(mi_row["name"]), mi_row["printer_id"])
                    stats["maintenance_items"] += 1

            if "maintenance_history" in src_tables:
                for mh in src.execute("SELECT * FROM maintenance_history ORDER BY id ASC"):
                    bb_hist_id = int(mh["id"])
                    mapped = maint_id_map.get(int(_col(mh, "printer_maintenance_id") or 0))
                    if not mapped:
                        continue
                    dst_mi_id, dst_mi_name, dst_mi_pr_id = mapped
                    cur_mh = await dst.execute(
                        """
                        INSERT OR IGNORE INTO maintenance_logs (
                            maintenance_item_id, printer_id, item_name,
                            performed_at, hours_at_maintenance, notes, bambuddy_hist_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            dst_mi_id,
                            dst_mi_pr_id if dst_mi_pr_id is not None else default_dst_printer_id,
                            dst_mi_name,
                            _col(mh, "performed_at"),
                            round(float(_col(mh, "hours_at_maintenance") or 0.0), 2),
                            _col(mh, "notes"),
                            bb_hist_id,
                        ),
                    )
                    if cur_mh.rowcount and cur_mh.rowcount > 0:
                        stats["maintenance_logs"] += 1

        # 8. Color Catalog (638 colors) & Spool Tare Catalog (91 empty spool weights)
        if "color_catalog" in src_tables:
            cur_existing = await dst.execute("SELECT manufacturer, material, color_name FROM color_catalog")
            existing_cc = {
                (
                    str(r["manufacturer"] or "").strip().lower(),
                    str(r["material"] or "").strip().lower(),
                    str(r["color_name"] or "").strip().lower(),
                )
                for r in await cur_existing.fetchall()
            }
            rows_cc: list[tuple[str, str, str, str]] = []
            for r in src.execute("SELECT manufacturer, material, color_name, hex_color FROM color_catalog"):
                if not (r["color_name"] and r["hex_color"]):
                    continue
                mfr = str(r["manufacturer"] or "Bambu Lab").strip()
                mat = str(r["material"] or "").strip()
                cname = str(r["color_name"] or "").strip()
                key = (mfr.lower(), mat.lower(), cname.lower())
                if key in existing_cc:
                    continue
                existing_cc.add(key)
                rows_cc.append((mfr, mat, cname, hex6(r["hex_color"])))
            if rows_cc:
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
        if dst is not None:
            await dst.close()
