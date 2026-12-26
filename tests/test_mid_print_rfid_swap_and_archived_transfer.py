"""Regression tests for AMS Lite mid-print RFID swaps, archived RFID transfer, and finish-after-swap."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend import core, db
from backend.gcode_analysis import GcodeAnalysis
from backend.main import app
from backend.printer_hub import ActivePrintSession, PrinterHub
from backend.threemf import FilamentSlotEstimate, Parsed3MF
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db


async def _seed_ams_lite_swap_scenario() -> tuple[int, int, int, int, int]:
    conn = await core.get_db()
    try:
        cur_p = await conn.execute(
            """
            INSERT INTO printers (name, driver_type, serial_number, ip_address, access_code, ams_type, is_active)
            VALUES ('A1 Mini', 'bambu', '0300DA62SWAP01', '192.168.1.90', '12345678', 'ams_lite', 1)
            """
        )
        pr_id = int(cur_p.lastrowid)
        # Old spool (#red) mounted in A4 (0:3)
        cur_red = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, is_rfid, tag_uid, tray_uuid)
            VALUES ('Bambu Lab', 'PLA', 'Matte', 'Scarlet Red', 'DE4343FF', 1000, 925.0, 1, 'BEB2C2BE00000100', '4A5A95F3926B4AC7A3CD59A488884B23')
            """
        )
        red_id = int(cur_red.lastrowid)
        # Existing unlinked active spool (#orange)
        cur_orange = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, is_rfid)
            VALUES ('Bambu Lab', 'PLA', 'Basic', 'Pumpkin Orange', 'FF9016FF', 1000, 0.0, 0)
            """
        )
        orange_id = int(cur_orange.lastrowid)
        # Accidental duplicate spool archived while still holding the Orange RFID tag
        cur_dup = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, is_rfid, tag_uid, tray_uuid, archived)
            VALUES ('Bambu Lab', 'PLA', 'Basic', 'Orange', 'FF9016FF', 1000, 0.0, 1, 'DAECEAA600000100', '933B9FA226C14A6C843F0670E5EA036E', 1)
            """
        )
        dup_id = int(cur_dup.lastrowid)
        # Another active spool holding its own RFID tag (must remain protected from stealing)
        cur_cyan = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, is_rfid, tag_uid, tray_uuid)
            VALUES ('Bambu Lab', 'PLA', 'Basic', 'Cyan', '0086D6FF', 1000, 100.0, 1, 'EE22A80400000100', '8774C18D302343E1A7BF7C96FAD80CD9')
            """
        )
        cyan_id = int(cur_cyan.lastrowid)
        await conn.execute(
            "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (?, 0, 3, ?, 0)",
            (pr_id, red_id),
        )
        await conn.commit()
        return pr_id, red_id, orange_id, dup_id, cyan_id
    finally:
        await conn.close()


def test_archived_rfid_transfer_and_ams_lite_stale_slot_clear(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    pr_id, red_id, orange_id, dup_id, cyan_id = asyncio.run(_seed_ams_lite_swap_scenario())
    monkeypatch.setattr(core.hub, "reload_active_printer_meta", AsyncMock())
    monkeypatch.setattr(core.hub, "broadcast", AsyncMock())
    monkeypatch.setitem(core.hub.state, "printer_id", pr_id)
    monkeypatch.setitem(core.hub.state, "ams_type", "ams_lite")
    monkeypatch.setitem(core.hub.state, "gcode_state", "RUNNING")
    monkeypatch.setitem(core.hub.state, "current_layer", 5)
    monkeypatch.setitem(
        core.hub.state,
        "ams_trays",
        {
            "0:3": {
                "ams_id": 0,
                "slot_id": 3,
                "present": True,
                "is_rfid": True,
                "tray_type": "PLA",
                "tray_sub_brands": "PLA Basic",
                "rgba": "FF9016FF",
                "tag_uid": "DAECEAA600000100",
                "tray_uuid": "933B9FA226C14A6C843F0670E5EA036E",
                "tray_weight": 1000.0,
            }
        },
    )
    core.hub._last_rfid_sig.clear()

    # Active session started with Red in A4, then an accidental duplicate (#dup_id) was recorded at layer 4
    sess = ActivePrintSession(
        print_db_id=101,
        printer_id=pr_id,
        ams_type="ams_lite",
        slot_snapshot={(0, 3): red_id},
        assign_log=[(4, (0, 3), dup_id)],
        feed_tags={(0, 3): {"changed": True}},
        feed_materials={(0, 3): "PLA"},
    )
    monkeypatch.setattr(core.hub, "_active_session", sess)

    # 1. AMS Lite exact_only sync sees Orange RFID while A4 still has stale auto-synced Red ->
    #    clears stale slot_assignments row (never auto-creates duplicate) and preserves Red in slot_snapshot.
    asyncio.run(core.hub._sync_rfid_slot(0, 3, core.hub.state["ams_trays"]["0:3"], exact_only=True))
    with sqlite3.connect(db.get_db_path()) as conn:
        assert conn.execute("SELECT spool_id FROM slot_assignments WHERE printer_id=? AND ams_id=0 AND slot_id=3", (pr_id,)).fetchone() is None
        assert conn.execute("SELECT COUNT(*) FROM spools").fetchone()[0] == 4
    assert sess.slot_snapshot[(0, 3)] == red_id

    client = TestClient(app)

    # 2. Trying to link an ACTIVE spool's RFID (#cyan) must still fail with 412
    core.hub.state["ams_trays"]["0:3"]["tag_uid"] = "EE22A80400000100"
    core.hub.state["ams_trays"]["0:3"]["tray_uuid"] = "8774C18D302343E1A7BF7C96FAD80CD9"
    r_active_conflict = client.post(
        "/api/slots/assign",
        json={
            "printer_id": pr_id,
            "ams_id": 0,
            "slot_id": 3,
            "spool_id": orange_id,
            "link_tag": "EE22A80400000100",
            "link_uuid": "8774C18D302343E1A7BF7C96FAD80CD9",
        },
    )
    assert r_active_conflict.status_code == 412

    # 3. Linking an RFID currently held ONLY by an ARCHIVED spool (#dup_id) transfers it cleanly to #orange_id
    #    AND replaces the dead assign_log entry in-place at layer 4 (preserving original swap layer!).
    core.hub.state["ams_trays"]["0:3"]["tag_uid"] = "DAECEAA600000100"
    core.hub.state["ams_trays"]["0:3"]["tray_uuid"] = "933B9FA226C14A6C843F0670E5EA036E"
    r_transfer = client.post(
        "/api/slots/assign",
        json={
            "printer_id": pr_id,
            "ams_id": 0,
            "slot_id": 3,
            "spool_id": orange_id,
            "link_tag": "DAECEAA600000100",
            "link_uuid": "933B9FA226C14A6C843F0670E5EA036E",
        },
    )
    assert r_transfer.status_code == 200
    assert sess.assign_log == [(4, (0, 3), orange_id)]

    with sqlite3.connect(db.get_db_path()) as conn:
        dup_row = conn.execute("SELECT tag_uid, tray_uuid, is_rfid FROM spools WHERE id=?", (dup_id,)).fetchone()
        assert dup_row == (None, None, 0)
        orange_row = conn.execute("SELECT tag_uid, tray_uuid, is_rfid FROM spools WHERE id=?", (orange_id,)).fetchone()
        assert orange_row == ("DAECEAA600000100", "933B9FA226C14A6C843F0670E5EA036E", 1)

    # 4. Now that Red (#red_id) was swapped out of A4, finishing Red succeeds (no 409!),
    #    skips EMA calibration, and registers Red in sess.finished_swap_spools.
    r_fin = client.post(f"/api/spools/{red_id}/finish")
    assert r_fin.status_code == 200
    assert red_id in sess.finished_swap_spools
    assert r_fin.json()["waste_calibration"] is None

    # 5. Finishing Orange (#orange_id, currently actively feeding!) must STILL be blocked with 409!
    r_fin_active = client.post(f"/api/spools/{orange_id}/finish")
    assert r_fin_active.status_code == 409


def test_mid_print_rfid_swap_finalization_splits_and_deducts_new_spool(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    pr_id, red_id, orange_id, _dup_id, _cyan_id = asyncio.run(_seed_ams_lite_swap_scenario())

    async def _run():
        hub = PrinterHub()
        hub._fetch_and_parse_active_3mf = AsyncMock()
        hub._delayed_cloud_sync = AsyncMock()
        hub.broadcast = AsyncMock()

        conn = await db.get_db()
        try:
            await conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('waste_multiplier_pct', '0'), ('per_print_overhead_g', '0'), ('dynamic_gcode_overhead', 'false')"
            )
            # Red finished empty during swap; Orange linked & assigned in A4
            await conn.execute("UPDATE spools SET weight_used = 1000.0, archived = 1 WHERE id = ?", (red_id,))
            await conn.execute(
                "UPDATE spools SET tag_uid = 'DAECEAA600000100', tray_uuid = '933B9FA226C14A6C843F0670E5EA036E', is_rfid = 1 WHERE id = ?",
                (orange_id,),
            )
            await conn.execute(
                "UPDATE slot_assignments SET spool_id = ? WHERE printer_id = ? AND ams_id = 0 AND slot_id = 3",
                (orange_id, pr_id),
            )
            started = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            cur_pr = await conn.execute(
                "INSERT INTO prints (printer_id, title, status, started_at, planned_grams) VALUES (?, 'MidSwap Plate', 'printing', ?, 100.0)",
                (pr_id, started),
            )
            print_id = int(cur_pr.lastrowid)
            await conn.commit()
        finally:
            await conn.close()

        # 40% of filament in layers 1..4 (Red), 60% in layers 5..10 (Orange)
        ga = GcodeAnalysis(
            total_layers=10,
            start_tool=0,
            mm_layer_tool={
                1: {0: 100.0},
                2: {0: 100.0},
                3: {0: 100.0},
                4: {0: 100.0},
                5: {0: 100.0},
                6: {0: 100.0},
                7: {0: 100.0},
                8: {0: 100.0},
                9: {0: 100.0},
                10: {0: 100.0},
            },
        )
        sess = ActivePrintSession(
            print_db_id=print_id,
            printer_id=pr_id,
            ams_type="ams_lite",
            subtask_name="MidSwap Plate",
            started_at_iso=started,
            started_monotonic=time.monotonic() - 600,
            total_layers=10,
            max_layer=10,
            ams_mapping=[3],
            slot_snapshot={(0, 3): red_id},
            assign_log=[(4, (0, 3), orange_id)],
            finished_swap_spools={red_id},
            feed_tags={(0, 3): {"changed": True}},
            feed_materials={(0, 3): "PLA"},
            parsed_3mf=Parsed3MF(
                title="MidSwap Plate",
                total_grams=100.0,
                slots=[FilamentSlotEstimate(slot_id=1, used_g=100.0, filament_type="PLA", color_hex="#DE4343")],
            ),
            gcode=ga,
        )
        hub.state.update(printer_id=pr_id, ams_type="ams_lite", gcode_state="FINISH", current_layer=10, total_layers=10)
        hub._active_session = sess
        await hub._finalize_print_session("completed")
        return print_id

    print_id = asyncio.run(_run())
    with sqlite3.connect(db.get_db_path()) as conn:
        raw_bd, deducted = conn.execute(
            "SELECT slot_breakdown_json, grams_deducted FROM prints WHERE id = ?", (print_id,)
        ).fetchone()
        assert deducted == 1
        bd = json.loads(raw_bd)
        by_spool = {int(e["spool_id"]): float(e["grams"]) for e in bd}
        assert by_spool[red_id] == 30.0
        assert by_spool[orange_id] == 70.0
        # Red was already finished at 1000g (must NOT double-deduct); Orange deducted only its 70g share!
        red_used = conn.execute("SELECT weight_used FROM spools WHERE id = ?", (red_id,)).fetchone()[0]
        orange_used = conn.execute("SELECT weight_used FROM spools WHERE id = ?", (orange_id,)).fetchone()[0]
        assert red_used == 1000.0
        assert orange_used == 70.0
