"""Regression tests for v9.3.2:
Fixing stale PLA Basic Black display when printing PETG Basic after removing an RFID spool
from AMS Lite and feeding a PTFE tube straight into AMS Lite / External Spool (dryer setup).
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from backend import db as db_mod
from backend.main import _compute_active_print_filament
from backend.printer_hub import EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, PrinterHub

ROOT = Path(__file__).resolve().parents[1]


def _seed_db(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))

    async def _init():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                """
                INSERT INTO printers (id, name, serial_number, ip_address, access_code, model, is_active)
                VALUES (1, 'Bambu Lab A1 Mini', '0309CA451000999', '', '', 'A1 Mini', 1)
                """
            )
            cur1 = await conn.execute(
                """
                INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, tray_uuid, tag_uid, archived)
                VALUES ('Bambu Lab', 'PLA', 'Basic', 'Black', '000000FF', 1000, 1, 'A1B2C3D4E5F60718293A4B5C6D7E8F90', 'A1B2C3D4', 0)
                """
            )
            pla_id = int(cur1.lastrowid)
            cur2 = await conn.execute(
                """
                INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, archived)
                VALUES ('Bambu Lab', 'PETG', '', 'Black', '000000FF', 1000, 50, 0)
                """
            )
            petg_id = int(cur2.lastrowid)
            await conn.commit()
            return pla_id, petg_id
        finally:
            await conn.close()

    return asyncio.run(_init())


def test_v932_dryer_ptfe_into_ams_slot_a3_purges_stale_rfid_and_matches_petg(tmp_path: Path, monkeypatch):
    """Taking an RFID PLA Basic Black spool off AMS Lite Slot A3 and feeding PETG Basic Black
    via PTFE tube straight into Slot A3 (incremental MQTT delta omitting tray_uuid) MUST purge
    the stale PLA RFID tag and auto-sync Slot A3 to user's PETG Black spool."""
    pla_id, petg_id = _seed_db(tmp_path, monkeypatch)

    async def _run():
        hub = PrinterHub()
        hub.state["printer_id"] = 1
        hub.state["gcode_state"] = "IDLE"

        # 1. Initial Bambu RFID PLA Basic Black on Slot A3 (ams_id=0, slot_id=2)
        await hub._update_ams_and_trays({
            "ams": {
                "tray_exist_bits": "4",  # bit 2 = slot 2 present
                "tray_now": "2",
                "ams": [{
                    "id": "0",
                    "tray": [{
                        "id": "2",
                        "tray_type": "PLA",
                        "tray_sub_brands": "PLA Basic",
                        "tray_info_idx": "GFA00",
                        "tray_color": "000000FF",
                        "tray_uuid": "A1B2C3D4E5F60718293A4B5C6D7E8F90",
                        "tag_uid": "A1B2C3D4",
                        "remain": 99,
                    }],
                }],
            }
        })
        assert hub.state["ams_trays"]["0:2"]["is_rfid"] is True
        assert hub.state["ams_trays"]["0:2"]["tray_type"] == "PLA"

        conn = await db_mod.get_db()
        try:
            row = await (await conn.execute(
                "SELECT spool_id FROM slot_assignments WHERE printer_id=1 AND ams_id=0 AND slot_id=2"
            )).fetchone()
            assert row is not None and int(row["spool_id"]) == pla_id
        finally:
            await conn.close()

        # 2. User removes PLA RFID spool and feeds PETG Basic Black via dryer PTFE tube into Slot A3.
        # Incremental Bambu MQTT delta sets tray_type="PETG" & tray_sub_brands="PETG Basic" WITHOUT tray_uuid!
        await hub._update_ams_and_trays({
            "ams": {
                "tray_exist_bits": "4",
                "tray_now": "2",
                "ams": [{
                    "id": "0",
                    "tray": [{
                        "id": "2",
                        "tray_type": "PETG",
                        "tray_sub_brands": "PETG Basic",
                        "tray_info_idx": "GFG02",
                        "tray_color": "000000FF",
                    }],
                }],
            }
        })

        t_a3 = hub.state["ams_trays"]["0:2"]
        assert t_a3["is_rfid"] is False, "Stale PLA RFID tag must be purged when tray swaps to non-RFID PETG"
        assert t_a3["tray_uuid"] == ""
        assert t_a3["tag_uid"] == ""
        assert t_a3["tray_type"] == "PETG"
        assert t_a3["tray_sub_brands"] == "PETG Basic"

        conn2 = await db_mod.get_db()
        try:
            row2 = await (await conn2.execute(
                "SELECT spool_id, manual_lock FROM slot_assignments WHERE printer_id=1 AND ams_id=0 AND slot_id=2"
            )).fetchone()
            assert row2 is not None
            assert int(row2["spool_id"]) == petg_id, f"Expected PETG spool {petg_id}, got {row2['spool_id']}"
            assert int(row2["manual_lock"]) == 0
        finally:
            await conn2.close()

    asyncio.run(_run())


def test_v932_active_print_filament_guards_legacy_manual_lock_material_mismatch():
    """Even if a legacy manual_lock=1 left PLA Basic Black on Slot A3, when Bambu live tray reports
    PETG Basic Black during an active print, _compute_active_print_filament must NEVER show PLA Basic Black."""
    pla_sp = {
        "id": 10, "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
        "color_name": "Black", "hex": "#000000", "rgba": "000000FF",
        "label_weight": 1000.0, "weight_used": 1.0, "archived": 0,
    }
    petg_sp = {
        "id": 18, "brand": "Bambu Lab", "material": "PETG", "subtype": "",
        "color_name": "Black", "hex": "#000000", "rgba": "000000FF",
        "label_weight": 1000.0, "weight_used": 50.0, "archived": 0,
    }
    slots = [{
        "ams_id": 0, "slot_id": 2, "label": "Slot A3",
        "spool_id": 10, "spool": pla_sp, "manual_lock": 1,
    }]
    pr_state = {
        "gcode_state": "RUNNING",
        "current_layer": 5,
        "total_layers": 364,
        "progress": 4,
        "active_slot": {"ams_id": 0, "slot_id": 2},
        "ams_trays": {
            "0:2": {
                "ams_id": 0, "slot_id": 2, "present": True,
                "tray_type": "PETG", "tray_sub_brands": "PETG Basic",
                "hex": "#000000", "rgba": "000000FF", "is_rfid": False,
            }
        },
        "filament_used_g": 1.0,
        "filament_used_mm": 300.0,
    }
    from backend import main as main_mod
    old_sess = getattr(main_mod.hub, "_active_session", None)
    main_mod.hub._active_session = None
    try:
        # Case A: User has #18 PETG Black in inventory -> resolves #18 PETG Black
        res = _compute_active_print_filament(pr_state, slots, [pla_sp, petg_sp], lang="en")
        assert res is not None
        assert res["spool_id"] == 18
        assert "PETG" in res["spool_label"]
        assert "PLA" not in res["spool_label"]

        # Case B: Inventory has NO PETG spool -> falls back to Bambu live tray label "PETG Basic" (never "PLA Basic Black"!)
        res_no_petg = _compute_active_print_filament(pr_state, slots, [pla_sp], lang="en")
        assert res_no_petg is not None
        assert res_no_petg["spool_id"] is None
        assert res_no_petg["spool_label"] == "PETG Basic"
        assert "PLA" not in res_no_petg["spool_label"]
    finally:
        main_mod.hub._active_session = old_sess


@pytest.mark.parametrize("mode", ["ams_mapping", "use_ams_false", "empty_ams_with_ext"])
def test_v932_layer0_external_spool_overrides_stale_ams_tray_now(mode: str):
    """At Layer 0 / PREPARE (140°C nozzle, 70°C bed), stale tray_now=2 (Slot A3 PLA) must NOT
    override External Spool PETG Basic Black when ams_mapping=[254], use_ams=False, or Slot A3 is empty."""
    pla_sp = {
        "id": 10, "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
        "color_name": "Black", "hex": "#000000", "rgba": "000000FF",
        "label_weight": 1000.0, "weight_used": 1.0, "archived": 0,
    }
    petg_sp = {
        "id": 18, "brand": "Bambu Lab", "material": "PETG", "subtype": "Basic",
        "color_name": "Black", "hex": "#000000", "rgba": "000000FF",
        "label_weight": 1000.0, "weight_used": 20.0, "archived": 0,
    }
    slots = [
        {"ams_id": 0, "slot_id": 2, "label": "Slot A3", "spool_id": 10, "spool": pla_sp, "manual_lock": 0},
        {"ams_id": EXTERNAL_AMS_ID, "slot_id": EXTERNAL_SLOT_ID, "label": "External Spool", "spool_id": 18, "spool": petg_sp, "manual_lock": 0},
    ]
    pr_state = {
        "gcode_state": "PREPARE",
        "current_layer": 0,
        "total_layers": 364,
        "progress": 4,
        "active_slot": {"ams_id": 0, "slot_id": 2},  # stale tray_now from previous print
        "ams_trays": {
            "0:2": {
                "ams_id": 0, "slot_id": 2, "present": (mode != "empty_ams_with_ext"),
                "tray_type": "" if mode == "empty_ams_with_ext" else "PLA",
                "tray_sub_brands": "" if mode == "empty_ams_with_ext" else "PLA Basic",
                "hex": "#000000", "rgba": "000000FF", "is_rfid": False,
            },
            f"{EXTERNAL_AMS_ID}:{EXTERNAL_SLOT_ID}": {
                "ams_id": EXTERNAL_AMS_ID, "slot_id": EXTERNAL_SLOT_ID, "present": True,
                "tray_type": "PETG", "tray_sub_brands": "PETG Basic",
                "hex": "#000000", "rgba": "000000FF", "is_rfid": False,
            },
        },
        "filament_used_g": 0.0,
        "filament_used_mm": 0.0,
    }
    if mode == "ams_mapping":
        pr_state["ams_mapping"] = [254]
    elif mode == "use_ams_false":
        pr_state["use_ams"] = False

    from backend import main as main_mod
    old_sess = getattr(main_mod.hub, "_active_session", None)
    main_mod.hub._active_session = None
    try:
        res = _compute_active_print_filament(pr_state, slots, [pla_sp, petg_sp], lang="en")
    finally:
        main_mod.hub._active_session = old_sess
    assert res is not None
    assert res["spool_id"] == 18, f"mode={mode}: expected PETG spool 18, got {res}"
    assert "PETG" in res["spool_label"]
    assert "PLA" not in res["spool_label"]


def test_v932_unlocked_mismatched_material_slot_cleared_during_prepare(tmp_path: Path, monkeypatch):
    """When inventory has no PETG spool and Slot A3 changes from PLA to PETG during PREPARE,
    _sync_bambu_slot immediately clears the stale unlocked PLA assignment instead of keeping PLA."""
    pla_id, petg_id = _seed_db(tmp_path, monkeypatch)

    async def _run():
        conn = await db_mod.get_db()
        try:
            # Archive the PETG spool so inventory has only PLA
            await conn.execute("UPDATE spools SET archived = 1 WHERE id = ?", (petg_id,))
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (1, 0, 2, ?, 0)",
                (pla_id,),
            )
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        hub.state["printer_id"] = 1
        hub.state["gcode_state"] = "PREPARE"
        await hub._update_ams_and_trays({
            "ams": {
                "tray_exist_bits": "4",
                "ams": [{
                    "id": "0",
                    "tray": [{
                        "id": "2",
                        "tray_type": "PETG",
                        "tray_sub_brands": "PETG Basic",
                        "tray_color": "000000FF",
                    }],
                }],
            }
        })
        conn2 = await db_mod.get_db()
        try:
            row = await (await conn2.execute(
                "SELECT spool_id FROM slot_assignments WHERE printer_id=1 AND ams_id=0 AND slot_id=2"
            )).fetchone()
            assert row is None, "Stale unlocked PLA slot assignment must be cleared on PETG tray mismatch during PREPARE"
        finally:
            await conn2.close()

    asyncio.run(_run())


def test_v932_android_webview_has_petg_guard_and_compact_network_badge():
    """Android index.html must include live MQTT material mismatch guard, use_ams/ams_mapping
    Layer-0 handling, stale RFID purge on material change, and compact non-clipping network badge."""
    html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert "function _mobDecodeTrayIndex(" in html
    assert "function _mobFindSpoolForLiveTray(" in html
    assert "live.useAms === false" in html
    assert "live.amsMapping" in html
    assert "matOrSubChanged" in html
    assert "🏠 PC Sync ▾" in html
    assert "☁️ Cloud ▾" in html
    assert "🏠 Wi-Fi LAN ▾" not in html
