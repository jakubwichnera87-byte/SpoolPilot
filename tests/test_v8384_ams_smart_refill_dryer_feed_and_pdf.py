"""Comprehensive v8.3.84 regression tests for:
1. 1-Click Smart 0g AMS Auto-Refill Any-Color + 3-Strategy Auto-RFID Solver
   (instant_backup_clone, instant_source_clone, rfid_tip_unlock), firmware
   print_option.auto_switch_filament, filam_bak backup-group decoding, and
   automatic post-print color/RFID restore.
2. AMS Dryer Feed Bypass (External Dryer Spool routed into an AMS/AMS Lite
   inlet while a completely different spool stays parked on the physical holder):
   - parked spool memory & 1-click restore,
   - _sync_rfid_slot bypass protection (zero RFID overwrite!),
   - rfid_drift warning detection,
   - accurate gram deduction strictly on dryer_spool_id (parked spool untouched!),
   - multi-bypass safety (RFID auto-read stays OFF until last bypass ends),
   - _build_slots_view & mobile standalone bundle exposure.
3. Exhaustive Polish PC & Windows PDF Manual (`docs/SpoolPilot_Instrukcja_PC_Windows.pdf`)
   and `GET /docs/manual.pdf` route + PC & Android UI parity.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))

    from backend import db, main as main_mod
    hub = main_mod.hub

    asyncio.run(db.init_db())
    hub._slot_overrides = {}
    hub._ams_lite_unlock_watch = None
    hub.state["ams_lite_unlock"] = None
    hub.state["ams_backup_groups"] = []
    hub.state["ams_auto_switch"] = None
    hub.state["ams_slot_overrides"] = {}
    hub.state["ams_trays"] = {}
    hub.state["driver_type"] = "bambu"
    hub.state["printer_id"] = 1
    hub.state["connected"] = True
    hub.state["printer_online"] = True
    hub.state["lan_connected"] = True

    sent_commands: list[dict] = []

    def _fake_publish(payload: dict) -> bool:
        sent_commands.append(payload)
        return True

    monkeypatch.setattr(hub, "_publish_command", _fake_publish)

    async def _seed():
        conn = await db.get_db()
        try:
            await conn.execute(
                """
                INSERT OR REPLACE INTO printers
                    (id, name, model, brand, driver_type, serial_number, ip_address, access_code,
                     ams_type, ams_count, ht_count, is_active)
                VALUES (1, 'Bambu A1 Mini', 'A1 Mini', 'Bambu Lab', 'bambu', '0309AA12345', '192.168.1.50',
                        '12345678', 'ams_lite', 1, 0, 1)
                """
            )
            # Spool 1: Bambu PLA Red (source / parked hub spool)
            await conn.execute(
                """
                INSERT INTO spools
                    (id, brand, material, subtype, color_name, rgba, label_weight, weight_used,
                     pa_k, nozzle_temp, nozzle_temp_min, nozzle_temp_max, bed_temp,
                     tray_uuid, tag_uid, archived)
                VALUES
                    (1, 'Bambu Lab', 'PLA', 'Basic', 'Red', 'FF0000FF', 1000, 950,
                     0.020, 220, 190, 230, 65, 'AAA111222333', 'TAGRED001', 0)
                """
            )
            # Spool 2: Sunlu PLA Blue (editable backup spool)
            await conn.execute(
                """
                INSERT INTO spools
                    (id, brand, material, subtype, color_name, rgba, label_weight, weight_used,
                     pa_k, nozzle_temp, nozzle_temp_min, nozzle_temp_max, bed_temp,
                     archived)
                VALUES
                    (2, 'Sunlu', 'PLA', 'Basic', 'Blue', '0044FFFF', 1000, 200,
                     0.024, 215, 190, 225, 60, 0)
                """
            )
            # Spool 3: eSUN PETG Black inside External Dryer
            await conn.execute(
                """
                INSERT INTO spools
                    (id, brand, material, subtype, color_name, rgba, label_weight, weight_used,
                     pa_k, nozzle_temp, nozzle_temp_min, nozzle_temp_max, bed_temp,
                     notes, archived)
                VALUES
                    (3, 'eSUN', 'PETG', 'Basic', 'Black', '111111FF', 1000, 100,
                     0.042, 245, 230, 260, 75, 'Sunlu S2 Dryer', 0)
                """
            )
            await conn.execute(
                "INSERT OR REPLACE INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (1, 0, 0, 1, 0)"
            )
            await conn.execute(
                "INSERT OR REPLACE INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (1, 0, 1, 2, 1)"
            )
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())
    client = TestClient(main_mod.app)
    return {"client": client, "hub": hub, "sent": sent_commands, "db": db}


def test_decode_filam_bak_groups_and_print_option(isolated_env):
    hub = isolated_env["hub"]
    sent = isolated_env["sent"]

    # Bitmask 3 = bits 0 & 1 -> 0:0 (A1) and 0:1 (A2); bitmask 24 = bits 3 & 4 -> 0:3 (A4) & 1:0 (B1)
    groups = hub.decode_filam_bak_groups([3, 1, 24])
    assert groups == [["0:0", "0:1"], ["0:3", "1:0"]]

    asyncio.run(hub._update_ams_and_trays({"filam_bak": [3], "auto_switch_filament": True, "ams": {"insert_flag": True, "power_on_flag": False}}))
    assert hub.state["ams_backup_groups"] == [["0:0", "0:1"]]
    assert hub.is_pair_in_backup_group(0, 0, 0, 1) is True
    assert hub.is_pair_in_backup_group(0, 0, 0, 2) is False
    assert hub.state["ams_auto_switch"] is True
    assert hub.state["ams_rfid_insert_read"] is True
    assert hub.state["ams_rfid_startup_read"] is False

    ok = asyncio.run(hub.send_print_option(auto_switch_filament=False))
    assert ok is True
    assert hub.state["ams_auto_switch"] is False
    po_cmds = [c["print"] for c in sent if c.get("print", {}).get("command") == "print_option"]
    assert po_cmds and po_cmds[-1]["auto_switch_filament"] is False








