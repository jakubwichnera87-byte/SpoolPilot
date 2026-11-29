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


# ---------------------------------------------------------------------------------------------------------------
# Part 2: HMS history, flow K, experimental AMS filament setting
# ---------------------------------------------------------------------------------------------------------------


def test_hms_wiki_segment_and_history_is_recorded_once_per_raise(env):
    _, db_mod, main_mod = env
    from backend.printer_hub import PrinterHub, hms_wiki_segment

    assert hms_wiki_segment("A1 Mini") == "a1-mini"
    assert hms_wiki_segment("A1") == "a1"
    assert hms_wiki_segment("H2D") == "h2"
    assert hms_wiki_segment("P1S") == "x1"

    async def scenario():
        pid = await _exec(db_mod, "INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active) VALUES ('A1M', 'H_840', '1.1.1.1', 'x', 'A1 Mini', 1)")
        hub = PrinterHub()
        hub.state.update(printer_id=pid, model="A1 Mini")
        hub._initial_state_seen = True
        hms = {"print": {"hms": [{"attr": 0x03001A00, "code": 0x00020002}]}}
        await hub._handle_mqtt_payload_locked(hms)
        await hub._handle_mqtt_payload_locked(hms)  # still active -> not a new occurrence
        alert = hub.state["hms_alerts"][0]
        assert alert["code"] == "HMS_0300-1A00-0002-0002"
        assert alert["severity"] == "warning"
        assert alert["wiki_url"].endswith("/en/a1-mini/troubleshooting/hmscode/0300_1A00_0002_0002")
        await hub._handle_mqtt_payload_locked({"print": {"hms": []}})
        await hub._handle_mqtt_payload_locked(hms)  # raised again -> second occurrence
        row = await _one(db_mod, "SELECT occurrences, severity FROM hms_events WHERE printer_id = ? AND code = ?", (pid, alert["code"]))
        assert int(row["occurrences"]) == 2 and row["severity"] == "warning"

    asyncio.run(scenario())
    with TestClient(main_mod.app) as client:
        items = client.get("/api/hms/history").json()["items"]
        assert items and items[0]["code"] == "HMS_0300-1A00-0002-0002"


def test_flow_k_from_tray_is_stored_on_assigned_spool(env):
    _, db_mod, _ = env
    from backend.printer_hub import PrinterHub

    async def scenario():
        pid = await _exec(db_mod, "INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active) VALUES ('A1M', 'K_840', '1.1.1.1', 'x', 'A1 Mini', 1)")
        sid = await _exec(db_mod, "INSERT INTO spools (brand, material, color_name, rgba, label_weight) VALUES ('E', 'PLA', 'Grey', '888888FF', 1000)")
        await _exec(db_mod, "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 1, ?)", (pid, sid))
        hub = PrinterHub()
        hub.state.update(printer_id=pid)
        tray = {"id": "1", "tray_type": "PLA", "tray_color": "888888FF", "k": "0.022", "cali_idx": 3}
        await hub._update_ams_and_trays({"ams": {"ams": [{"id": "0", "tray": [tray]}]}})
        row = await _one(db_mod, "SELECT flow_k, flow_k_cali_idx FROM spools WHERE id = ?", (sid,))
        assert abs(float(row["flow_k"]) - 0.022) < 1e-6 and int(row["flow_k_cali_idx"]) == 3

    asyncio.run(scenario())


def test_apply_spool_to_ams_is_off_by_default_and_sends_documented_payload_when_enabled(env, monkeypatch):
    _, db_mod, main_mod = env
    sent: list[dict] = []
    monkeypatch.setattr(main_mod.hub, "_publish_command", lambda payload: sent.append(payload) or True)
    sid = asyncio.run(
        _exec(db_mod, "INSERT INTO spools (brand, material, color_name, rgba, label_weight, is_rfid) VALUES ('E', 'PETG HF', 'Blue', '0000FFFF', 1000, 0)")
    )
    main_mod.hub.state["driver_type"] = "bambu"
    main_mod.hub.state["gcode_state"] = "IDLE"
    with TestClient(main_mod.app) as client:
        r_off = client.post("/api/printers/ams/apply-spool", json={"ams_id": 0, "slot_id": 2, "spool_id": sid})
        assert r_off.status_code == 403 and not sent
        assert client.patch("/api/settings", json={"experimental_bambu_commands": True}).status_code == 200
        main_mod.hub.state["driver_type"] = "bambu"
        main_mod.hub.state["gcode_state"] = "IDLE"
        r_on = client.post("/api/printers/ams/apply-spool", json={"ams_id": 0, "slot_id": 2, "spool_id": sid})
        assert r_on.status_code == 200, r_on.text
        cmd = sent[-1]["print"]
        assert cmd["command"] == "ams_filament_setting"
        assert (cmd["ams_id"], cmd["tray_id"], cmd["tray_info_idx"], cmd["tray_type"]) == (0, 2, "GFG99", "PETG")
        assert (cmd["nozzle_temp_min"], cmd["nozzle_temp_max"]) == (220, 260)
        r_ext = client.post("/api/printers/ams/apply-spool", json={"ams_id": 255, "slot_id": 0, "spool_id": sid})
        assert r_ext.status_code == 200 and sent[-1]["print"]["tray_id"] == 254
        main_mod.hub.state["gcode_state"] = "RUNNING"
        assert client.post("/api/printers/ams/apply-spool", json={"ams_id": 0, "slot_id": 2, "spool_id": sid}).status_code == 409


# ---------------------------------------------------------------------------------------------------------------
# Part 3: two-way Bambu Filament Manager — edits made in Bambu Handy/Studio are no longer silently overwritten
# ---------------------------------------------------------------------------------------------------------------


def test_filament_manager_edit_in_handy_becomes_a_conflict_instead_of_being_overwritten(env, monkeypatch):
    from unittest.mock import AsyncMock

    _, db_mod, main_mod = env
    import backend.bambu_cloud as bc

    cloud = {"net": 900}

    async def fake_fetch_v2(token, region="global", client=None):
        return [{"id": 801, "RFID": "", "filamentVendor": "Bambu Lab", "filamentType": "PLA", "filamentName": "PLA Basic",
                 "color": "#00AE42", "netWeight": cloud["net"], "totalNetWeight": 1000, "note": "SpoolPilot #1"}]

    class Ok:
        status_code = 200
        content = b"{}"
        text = "{}"

        def json(self):
            return {}

    put_mock = AsyncMock(return_value=Ok())
    monkeypatch.setattr(bc, "fetch_cloud_filament_v2", fake_fetch_v2)
    monkeypatch.setattr(httpx.AsyncClient, "put", put_mock)
    monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(return_value=Ok()))

    async def run_sync():
        conn = await db_mod.get_db()
        try:
            return await bc.sync_cloud_filament_manager(conn=conn)
        finally:
            await conn.close()

    async def scenario():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok")
            cur = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, cloud_spool_id) VALUES ('Bambu Lab', 'PLA', 'Green', '00AE42FF', 1000, 100, 801)"
            )
            await conn.commit()
            return int(cur.lastrowid)
        finally:
            await conn.close()

    sid = asyncio.run(scenario())

    r1 = asyncio.run(run_sync())  # in sync: remembers what the cloud holds
    assert r1["ok"] and r1["unchanged"] == 1 and put_mock.await_count == 0

    cloud["net"] = 600  # user weighed the roll in Bambu Handy
    r2 = asyncio.run(run_sync())
    assert r2["conflicts_pending"] == 1 and r2["new_conflicts"][0]["cloud_g"] == 600
    assert put_mock.await_count == 0, "The Handy edit must not be overwritten"
    r3 = asyncio.run(run_sync())  # still unresolved -> still not pushed, no duplicate alert
    assert r3["conflicts_pending"] == 1 and r3["new_conflicts"] == [] and put_mock.await_count == 0

    with TestClient(main_mod.app) as client:
        conflicts = client.get("/api/cloud/filament-conflicts").json()["items"]
        assert conflicts[0]["spool_id"] == sid and conflicts[0]["local_g"] == 900.0 and conflicts[0]["cloud_g"] == 600
        res = client.post(f"/api/spools/{sid}/cloud-conflict/resolve", json={"use": "cloud"}).json()
        assert res["spool"]["remaining_g"] == 600.0 and res["spool"]["cloud_conflict_net"] is None
        assert client.get("/api/cloud/filament-conflicts").json()["items"] == []

    r4 = asyncio.run(run_sync())
    assert r4["unchanged"] == 1 and put_mock.await_count == 0

    # Keep-local path: SpoolPilot value is pushed on the next sync.
    cloud["net"] = 300
    asyncio.run(run_sync())
    with TestClient(main_mod.app) as client:
        client.post(f"/api/spools/{sid}/cloud-conflict/resolve", json={"use": "local"})
    asyncio.run(run_sync())
    assert put_mock.await_count == 1 and put_mock.await_args.kwargs["json"]["netWeight"] == 600


def test_filament_manager_change_during_print_activity_is_not_a_conflict(env, monkeypatch):
    """Bambu's own Filament Manager may deduct the same print: right after a print, local wins as before."""
    from unittest.mock import AsyncMock

    _, db_mod, _ = env
    import backend.bambu_cloud as bc

    cloud = {"net": 900}

    async def fake_fetch_v2(token, region="global", client=None):
        return [{"id": 802, "RFID": "", "filamentVendor": "Bambu Lab", "filamentType": "PLA", "filamentName": "PLA Basic",
                 "color": "#FFFFFF", "netWeight": cloud["net"], "totalNetWeight": 1000, "note": ""}]

    class Ok:
        status_code = 200
        content = b"{}"
        text = "{}"

        def json(self):
            return {}

    put_mock = AsyncMock(return_value=Ok())
    monkeypatch.setattr(bc, "fetch_cloud_filament_v2", fake_fetch_v2)
    monkeypatch.setattr(httpx.AsyncClient, "put", put_mock)

    async def scenario():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok")
            await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, cloud_spool_id) VALUES ('Bambu Lab', 'PLA', 'White', 'FFFFFFFF', 1000, 100, 802)"
            )
            await conn.commit()
            await bc.sync_cloud_filament_manager(conn=conn)
            await conn.execute("INSERT INTO prints (title, status, completed_at) VALUES ('just now', 'completed', datetime('now'))")
            await conn.commit()
            cloud["net"] = 700
            res = await bc.sync_cloud_filament_manager(conn=conn)
            assert res["conflicts_pending"] == 0
            assert put_mock.await_count == 1 and put_mock.await_args.kwargs["json"]["netWeight"] == 900
        finally:
            await conn.close()

    asyncio.run(scenario())


def test_integrations_summary_contract(env):
    _, db_mod, main_mod = env
    asyncio.run(_exec(db_mod, "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used) VALUES ('B', 'PLA', 'Black', '000000FF', 1000, 950)"))
    with TestClient(main_mod.app) as client:
        res = client.get("/api/integrations/summary")
        assert res.status_code == 200, res.text
        data = res.json()
        for key in ("app_version", "printer", "active_spool", "slots", "spools_total", "spools_low", "prints_needing_review"):
            assert key in data
        for key in ("name", "model", "connected", "state", "printing", "job", "progress_pct", "remaining_minutes", "finish_at",
                    "current_layer", "total_layers", "nozzle_temp", "bed_temp", "hms_alerts"):
            assert key in data["printer"]
        assert data["spools_total"] == 1 and data["spools_low"] == 1


def test_generic_webhook_receives_json(monkeypatch):
    from unittest.mock import AsyncMock

    import backend.notifier as notifier

    post = AsyncMock()
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    asyncio.run(notifier._send_external_pushes("T", "B", "warning", "", "", generic_webhook="http://ha.local:8123/api/webhook/x", category="print_finish"))
    assert post.await_count == 1
    args, kwargs = post.await_args
    assert args[0] == "http://ha.local:8123/api/webhook/x"
    assert kwargs["json"]["source"] == "SpoolPilot" and kwargs["json"]["category"] == "print_finish" and kwargs["json"]["severity"] == "warning"


# ---------------------------------------------------------------------------------------------------------------
# Part 3: track all printers (opt-in background watchers)
# ---------------------------------------------------------------------------------------------------------------


def test_fleet_watchers_follow_non_active_printers_only_when_enabled(env, monkeypatch):
    _, db_mod, main_mod = env
    from backend.printer_hub import PrinterHub

    started: list[int] = []
    stopped: list[int] = []

    async def fake_start(self):
        started.append(self.fixed_printer_id)

    async def fake_stop(self):
        stopped.append(self.fixed_printer_id)

    monkeypatch.setattr(PrinterHub, "start", fake_start)
    monkeypatch.setattr(PrinterHub, "stop", fake_stop)

    async def scenario():
        a = await _exec(db_mod, "INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active) VALUES ('A', 'FA', '1.1.1.1', 'x', 'A1 Mini', 1)")
        b = await _exec(db_mod, "INSERT INTO printers (name, serial_number, ip_address, access_code, model, driver_type, is_active) VALUES ('B', 'FB', '1.1.1.2', '', 'Voron', 'moonraker', 0)")
        fleet = main_mod.FleetWatcher()
        assert (await fleet.rebalance())["watching"] == []  # off by default
        await _exec(db_mod, "INSERT OR REPLACE INTO settings (key, value) VALUES ('track_all_printers', 'true')")
        assert (await fleet.rebalance())["watching"] == [b]
        assert fleet.watchers[b].fixed_printer_id == b and fleet.watchers[b]._own_rows_sql() == "(printer_id = ?)"
        # Switching the active printer to B: B's watcher stops first, then A gets one.
        assert (await fleet.rebalance(exclude_printer_id=b))["watching"] == []
        await _exec(db_mod, "UPDATE printers SET is_active = CASE WHEN id = ? THEN 1 ELSE 0 END", (b,))
        assert (await fleet.rebalance())["watching"] == [a]
        await fleet.stop_all()
        return a, b

    a, b = asyncio.run(scenario())
    assert started == [b, a] and stopped == [b, a]


def test_background_watcher_reads_its_own_printer(env):
    _, db_mod, _ = env
    from backend.printer_hub import PrinterHub

    async def scenario():
        await _exec(db_mod, "INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active) VALUES ('A', 'WA', '1.1.1.1', 'x', 'A1 Mini', 1)")
        b = await _exec(db_mod, "INSERT INTO printers (name, serial_number, ip_address, access_code, model, driver_type, is_active) VALUES ('Bee', 'WB', '1.1.1.2', '', 'Voron', 'moonraker', 0)")
        w = PrinterHub(fixed_printer_id=b)
        await w.reload_active_printer_meta()
        assert w.state["printer_id"] == b and w.state["name"] == "Bee" and w.state["driver_type"] == "moonraker"
        main = PrinterHub()
        await main.reload_active_printer_meta()
        assert main.state["name"] == "A"

    asyncio.run(scenario())


def test_upload_to_printer_storage_is_opt_in_and_requires_sliced_file(env, monkeypatch, tmp_path):
    import io
    import zipfile

    _, db_mod, main_mod = env
    sliced = tmp_path / "cube.gcode.3mf"
    unsliced = tmp_path / "raw.3mf"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("3D/3dmodel.model", "<model/>")
    unsliced.write_bytes(buf.getvalue())
    buf2 = io.BytesIO()
    with zipfile.ZipFile(buf2, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", "G28")
    sliced.write_bytes(buf2.getvalue())

    uploaded: list[str] = []

    async def fake_upload(ip, code, local, remote_name=None):
        uploaded.append(local.name)
        return local.name

    monkeypatch.setattr(main_mod, "upload_file_to_sdcard", fake_upload)

    async def seed():
        await _exec(db_mod, "INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active) VALUES ('A1M', 'U_840', '1.1.1.1', 'code', 'A1 Mini', 1)")
        a = await _exec(db_mod, "INSERT INTO model_library (title, file_path, filename, file_ext) VALUES ('Cube', ?, 'cube.gcode.3mf', '.3mf')", (str(sliced),))
        b = await _exec(db_mod, "INSERT INTO model_library (title, file_path, filename, file_ext) VALUES ('Raw', ?, 'raw.3mf', '.3mf')", (str(unsliced),))
        return a, b

    lib_ok, lib_raw = asyncio.run(seed())
    with TestClient(main_mod.app) as client:
        assert client.post("/api/printers/sdcard/upload", json={"source": "library", "item_id": lib_ok}).status_code == 403
        client.patch("/api/settings", json={"experimental_bambu_commands": True})
        r = client.post("/api/printers/sdcard/upload", json={"source": "library", "item_id": lib_ok})
        assert r.status_code == 200 and r.json()["remote_name"] == "cube.gcode.3mf"
        r2 = client.post("/api/printers/sdcard/upload", json={"source": "library", "item_id": lib_raw})
        assert r2.status_code == 400 and "not sliced" in r2.json()["detail"]
    assert uploaded == ["cube.gcode.3mf"]
