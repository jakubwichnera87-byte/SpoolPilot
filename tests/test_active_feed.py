"""Print identity, temporary recovery data and real LAN reconnects during a reel change."""
import asyncio
import json
import sqlite3
from pathlib import Path

import pytest

from backend import db
from backend.printer_hub import ActivePrintSession, PrinterHub
from backend.services import active_feed
from tests.test_printer_runtime import eventually, machine  # noqa: F401

CASE = json.loads((Path(__file__).parent / "fixtures/precision_accounting_v2.json").read_text())[
    "server_restart_after_swap"
]


def test_reel_change_during_other_colour_survives_server_restart(machine):
    api, printer, _, server = machine

    def post(route, **payload):
        return api.post("/api/" + route, json=payload).raise_for_status().json()

    def dashboard():
        return api.get("/api/dashboard").raise_for_status().json()["printer"]

    def read(sql):
        with sqlite3.connect(server.db_path) as conn:
            return conn.execute(sql).fetchall()

    def report(layer, slot):
        printer.simulate_print_progress(percent=layer * 10, layer=layer, remaining_min=11 - layer, tray_now=str(slot))
        eventually(lambda: dashboard()["current_layer"] == layer)

    def sliced():
        return len(api.get("/api/lan/objects").raise_for_status().json().get("objects", [])) == 2

    api.patch("/api/settings", json={"ignore_ams_rfid": True}).raise_for_status()
    ids = []
    for i, colour in enumerate(["#00AE42", "#161616", "#00AE42"]):
        spool = post("spools", brand="Lab", material="PLA", color_name=f"Reel {i}", color_hex=colour,
                     label_weight=CASE["label_g"], weight_used=CASE["used_before_g"])
        ids.append(spool["id"])
        if i < 2:
            post("slots/assign", ams_id=0, slot_id=i, spool_id=ids[-1], manual_lock=True)

    post("lan/sdcard/print", remote_path="/cache/" + printer.default_3mf_path.name, ams_mapping=[0, 1])
    eventually(sliced, timeout=25)
    report(3, 0)
    report(CASE["change_layer"], 1)
    op = dict(op_id="change-first-roll", kind="slot", printer_serial=printer.serial_number,
              printer_id=dashboard()["printer_id"], ams_id=0, slot_id=0, spool_id=ids[2], manual_lock=True)
    assert post("mobile/sync-ops", ops=[op])["applied"] == 1
    report(CASE["restart_layer"], 0)
    (job_id,), = read("SELECT id FROM prints WHERE status = 'printing'")
    server.stop()
    server.start(reuse_port=True)
    eventually(lambda: dashboard()["lan_connected"] and sliced(), timeout=25)
    assert post("mobile/sync-ops", ops=[op])["skipped_duplicates"] == 1
    report(8, 0)
    report(9, 1)
    printer.simulate_print_finish()
    eventually(lambda: read("SELECT status, grams_deducted FROM prints") == [("completed", 1)], timeout=25)
    printer.simulate_print_finish()
    assert read("SELECT id, filament_grams, active_feed_json FROM prints") == [(job_id, CASE["total_g"], None)]
    assert read("SELECT spool_id, grams_used FROM spool_usage_logs ORDER BY spool_id") == list(zip(ids, CASE["debits_g"]))
    stock = dict(read("SELECT id, weight_used FROM spools"))
    assert [stock[i] for i in ids] == [round(CASE["used_before_g"] + g, 2) for g in CASE["debits_g"]]
    assert read("PRAGMA foreign_key_check") == []


@pytest.mark.asyncio
async def test_open_print_isolation_and_terminal_cleanup(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    await db.init_db()
    with sqlite3.connect(db.get_db_path()) as conn:
        conn.executemany("INSERT INTO prints(id, printer_id, title, subtask_id, status) "
                         "VALUES (?, ?, 'Same job', ?, 'printing')", [(1, 55, "111"), (2, 56, "111")])
    session = ActivePrintSession(
        printer_id=55, print_db_id=1, slot_snapshot={(0, 0): 3, (0, 1): 6},
        tray_log=[(1, (0, 0)), (4, (0, 1))], assign_log=[(5, (0, 0), 8)],
        ams_mapping=[0, 1], mapping_from_command=True, finished_swap_spools={3},
        saw_flow_cali=True, live_ams_swaps=1,
    )
    await asyncio.gather(*(active_feed.save_feed(session) for _ in range(4)))
    with sqlite3.connect(db.get_db_path()) as conn:
        raw, = conn.execute("SELECT active_feed_json FROM prints WHERE id = 1").fetchone()
        assert conn.execute("SELECT active_feed_json FROM prints WHERE id = 2").fetchone() == (None,)
        conn.execute("UPDATE prints SET status='finalizing' WHERE id=1")
        assert conn.execute("SELECT active_feed_json FROM prints WHERE id=1").fetchone() == (raw,)
    resumed = ActivePrintSession(print_db_id=1, printer_id=55)
    active_feed.restore_feed(resumed, raw)
    for key in ("slot_snapshot", "assign_log", "tray_log", "ams_mapping", "mapping_from_command",
                "finished_swap_spools", "saw_flow_cali", "live_ams_swaps"):
        assert getattr(resumed, key) == getattr(session, key)
    assert resumed.active_trays_seen == [(0, 0), (0, 1)]
    hub = PrinterHub()
    hub.state.update(printer_id=55, subtask_name="Same job", subtask_id="222")
    assert not await hub._has_orphan_print_for_current_job()
    hub.state["subtask_id"] = "111"
    assert await hub._has_orphan_print_for_current_job()
    with sqlite3.connect(db.get_db_path()) as conn:
        conn.execute("UPDATE prints SET status='failed' WHERE id=1")
    session.tray_log.append((9, (0, 0)))
    await active_feed.save_feed(session)
    with sqlite3.connect(db.get_db_path()) as conn:
        assert conn.execute("SELECT active_feed_json FROM prints WHERE id=1").fetchone() == (None,)


@pytest.mark.parametrize("raw", [None, "{", '{"version":2}', '{"version":1,"slots":[[0,0,99]],"feed":[[]]}'])
def test_missing_or_incomplete_recovery_does_not_partially_replace_live_slots(raw):
    session = ActivePrintSession(slot_snapshot={(0, 0): 4})
    active_feed.restore_feed(session, raw)
    assert session.slot_snapshot == {(0, 0): 4}
    assert not session.tray_log and not session.assign_log
