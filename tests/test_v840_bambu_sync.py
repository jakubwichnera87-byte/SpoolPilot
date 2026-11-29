"""v8.4.0 "Bambu Sync" — part 1 (read-only, no printer commands).

1. Printer-reported AMS `mapping` (project filament -> tray) is used for multi-colour deduction, but only as a
   complete, verified plan (every used filament -> a distinct tray seen feeding during the print). Otherwise the
   previous heuristics run unchanged.
2. Raw MQTT capture for diagnostics is redacted and only downloadable on the PC itself.
3. History "needs review" filter lists finished prints without deducted grams.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))

from test_v835_audit_regressions import _exec, _one, env  # noqa: E402,F401  (fixture re-use)


def test_decode_tray_index():
    from backend.bambu_cloud import EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID
    from backend.printer_hub import decode_tray_index

    assert decode_tray_index(0) == (0, 0)
    assert decode_tray_index("6") == (1, 2)
    assert decode_tray_index(254) == (EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)
    assert decode_tray_index(255) is None
    assert decode_tray_index(65535) is None
    assert decode_tray_index("x") is None


async def _two_colour_setup(db_mod):
    pid = await _exec(
        db_mod,
        "INSERT INTO printers (name, serial_number, ip_address, access_code, model, driver_type, ams_type, is_active) "
        "VALUES ('A1M', 'A1_840', '127.0.0.1', 'x', 'A1 Mini', 'bambu', 'ams_lite', 1)",
    )
    await _exec(db_mod, "INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_finish_photo', 'false')")
    await _exec(db_mod, "INSERT OR REPLACE INTO settings (key, value) VALUES ('backup_after_print', 'false')")
    white = await _exec(db_mod, "INSERT INTO spools (brand, material, color_name, rgba, label_weight) VALUES ('W', 'PLA', 'White', 'FFFFFFFF', 1000)")
    black = await _exec(db_mod, "INSERT INTO spools (brand, material, color_name, rgba, label_weight) VALUES ('B', 'PLA', 'Black', '000000FF', 1000)")
    # White sits in slot 1 (0,0), black in slot 3 (0,2).
    await _exec(db_mod, "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)", (pid, white))
    await _exec(db_mod, "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 2, ?)", (pid, black))
    pr_id = await _exec(
        db_mod,
        "INSERT INTO prints (printer_id, title, status, source, grams_deducted, started_at) VALUES (?, 'Panda', 'printing', 'lan', 0, datetime('now'))",
        (pid,),
    )
    return pid, white, black, pr_id


def _finalize(pid, pr_id, mapping, seen):
    from backend.printer_hub import ActivePrintSession, PrinterHub
    from backend.threemf import FilamentSlotEstimate, Parsed3MF

    hub = PrinterHub()
    hub.state.update(printer_id=pid, driver_type="bambu", ams_type="ams_lite")
    sess = ActivePrintSession(print_db_id=pr_id, subtask_name="Panda", driver_type="bambu", max_progress=100)
    # Project filament 1 = black (30 g), filament 2 = white (10 g) - NOT in slot order.
    sess.parsed_3mf = Parsed3MF(
        title="Panda",
        total_grams=40.0,
        slots=[
            FilamentSlotEstimate(slot_id=1, used_g=30.0, filament_type="PLA", color_hex="#000000"),
            FilamentSlotEstimate(slot_id=2, used_g=10.0, filament_type="PLA", color_hex="#FFFFFF"),
        ],
    )
    sess.active_trays_seen = list(seen)
    sess.ams_mapping = list(mapping)
    hub._active_session = sess
    return hub


def test_printer_mapping_routes_grams_to_the_right_spools(env):
    _, db_mod, _ = env

    async def scenario():
        pid, white, black, pr_id = await _two_colour_setup(db_mod)
        hub = _finalize(pid, pr_id, mapping=[2, 0], seen=[(0, 2), (0, 0)])
        await hub._finalize_print_session("completed")
        w = float((await _one(db_mod, "SELECT weight_used FROM spools WHERE id = ?", (white,)))["weight_used"])
        b = float((await _one(db_mod, "SELECT weight_used FROM spools WHERE id = ?", (black,)))["weight_used"])
        assert (w, b) == (10.0, 30.0)

    asyncio.run(scenario())


def test_incomplete_mapping_falls_back_to_previous_heuristics(env):
    """Mapping points at a tray never seen during the print -> ignored entirely (previous behaviour)."""
    _, db_mod, _ = env

    async def scenario():
        pid, white, black, pr_id = await _two_colour_setup(db_mod)
        hub = _finalize(pid, pr_id, mapping=[3, 0], seen=[(0, 2), (0, 0)])
        await hub._finalize_print_session("completed")
        w = float((await _one(db_mod, "SELECT weight_used FROM spools WHERE id = ?", (white,)))["weight_used"])
        b = float((await _one(db_mod, "SELECT weight_used FROM spools WHERE id = ?", (black,)))["weight_used"])
        # Heuristic: filament 1 -> its default slot (0,0) = white; filament 2 -> (0,1) unseen -> remaining seen (0,2).
        assert w + b == 40.0
        assert (w, b) == (30.0, 10.0)

    asyncio.run(scenario())


def test_mapping_is_parsed_from_push_status(env):
    from backend.printer_hub import ActivePrintSession, PrinterHub

    hub = PrinterHub()
    hub._active_session = ActivePrintSession(print_db_id=1, subtask_name="x")
    hub._initial_state_seen = True
    hub._last_gcode_state = "RUNNING"

    async def run():
        await hub._handle_mqtt_payload_locked({"print": {"mapping": [2, "0", "bad"], "command": "push_status"}})

    asyncio.run(run())
    assert hub.state["ams_mapping"] == [2, 0, -1]
    assert hub._active_session.ams_mapping == [2, 0, -1]


def test_mqtt_capture_is_redacted_and_pc_only(env):
    _, _, main_mod = env
    main_mod.hub._mqtt_capture.clear()
    main_mod.hub._mqtt_capture.append(
        {"at": "2026-11-29 05:00:00", "payload": {"print": {"ipcam": {"rtsp_url": "rtsps://bblp:SECRET@1.2.3.4"}, "mc_percent": 5, "access_code": "12345678"}}}
    )

    async def scenario():
        lan = httpx.AsyncClient(transport=httpx.ASGITransport(app=main_mod.app, client=("192.168.1.77", 5000)), base_url="http://pc")
        local = httpx.AsyncClient(transport=httpx.ASGITransport(app=main_mod.app, client=("127.0.0.1", 5000)), base_url="http://pc")
        async with lan, local:
            assert (await lan.get("/api/diagnostics/mqtt-capture")).status_code == 403
            r = await local.get("/api/diagnostics/mqtt-capture")
            assert r.status_code == 200
            assert "attachment" in r.headers.get("content-disposition", "")
            assert "SECRET" not in r.text and "12345678" not in r.text
            data = r.json()
            assert data["count"] == 1
            assert data["messages"][0]["payload"]["print"]["mc_percent"] == 5

    asyncio.run(scenario())


def test_history_needs_review_filter(env):
    _, db_mod, main_mod = env

    async def seed():
        await _exec(db_mod, "INSERT INTO prints (title, status, grams_deducted) VALUES ('ok', 'completed', 1)")
        await _exec(db_mod, "INSERT INTO prints (title, status, grams_deducted) VALUES ('todo-done', 'completed', 0)")
        await _exec(db_mod, "INSERT INTO prints (title, status, grams_deducted) VALUES ('todo-cancel', 'cancelled', 0)")
        await _exec(db_mod, "INSERT INTO prints (title, status, grams_deducted) VALUES ('running', 'printing', 0)")

    asyncio.run(seed())
    with TestClient(main_mod.app) as client:
        res = client.get("/api/prints?status=needs_review").json()
        items = res["items"] if isinstance(res, dict) else res
        titles = sorted(p["title"] for p in items)
        assert titles == ["todo-cancel", "todo-done"]
