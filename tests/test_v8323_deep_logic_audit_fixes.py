"""v8.3.23 regression tests for the deep 3-subsystem logic audit fixes."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiosqlite
import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setattr(main_mod, "DEFAULT_BAMBUDDY_DATA_DIR", tmp_path / "_no_bambuddy")
    return db_mod, main_mod


# ---------------------------------------------------------------------------
# 1. printer_hub.py fixes
# ---------------------------------------------------------------------------


def test_printer_hub_imports_re_and_decodes_ams_ht() -> None:
    from backend import printer_hub as ph

    assert hasattr(ph, "re"), "backend/printer_hub.py must import re"
    assert ph.decode_tray_index(0) == (0, 0)
    assert ph.decode_tray_index(1) == (0, 1)
    assert ph.decode_tray_index(15) == (3, 3)
    assert ph.decode_tray_index(254) == (255, 0)
    assert ph.decode_tray_index(253) == (254, 0)
    assert ph.decode_tray_index(255) is None
    assert ph.decode_tray_index(128) == (128, 0)
    assert ph.decode_tray_index(512) == (128, 0)
    assert ph.decode_tray_index(516) == (129, 0)


def test_plan_slots_to_trays_supports_same_tray_and_live_explicit_mapping() -> None:
    from backend.printer_hub import plan_slots_to_trays
    from backend.threemf import FilamentSlotEstimate

    slots = [
        FilamentSlotEstimate(slot_id=1, filament_type="PLA", color_hex="#FFFFFF", used_g=40.0),
        FilamentSlotEstimate(slot_id=2, filament_type="PLA", color_hex="#FFFFFF", used_g=10.0),
    ]
    plan_same = plan_slots_to_trays(slots, [(0, 0)], [0, 0], {})
    assert plan_same == {1: (0, 0), 2: (0, 0)}

    plan_live = plan_slots_to_trays(slots, [(0, 2)], [2, 3], {})
    assert plan_live == {1: (0, 2), 2: (0, 3)}


def test_tray_exist_bits_clears_ghost_spool_on_empty_tray() -> None:
    from backend.printer_hub import PrinterHub

    async def _run() -> None:
        hub = PrinterHub()
        await hub._handle_mqtt_payload(
            {
                "print": {
                    "ams": {
                        "tray_exist_bits": "3",  # bits 0 and 1 set
                        "ams": [
                            {
                                "id": "0",
                                "tray": [
                                    {"id": "0", "tray_type": "PLA", "tray_color": "FFFFFFFF"},
                                    {"id": "1", "tray_type": "PETG", "tray_color": "000000FF"},
                                ],
                            }
                        ],
                    }
                }
            }
        )
        assert hub.state["ams_trays"]["0:0"]["present"] is True
        assert hub.state["ams_trays"]["0:1"]["present"] is True
        assert hub.state["ams_trays"]["0:1"]["tray_type"] == "PETG"

        # User removes spool from slot 0:1 -> tray_exist_bits becomes "1" and tray 1 is {"id": "1"}
        await hub._handle_mqtt_payload(
            {
                "print": {
                    "ams": {
                        "tray_exist_bits": "1",
                        "ams": [
                            {
                                "id": "0",
                                "tray": [
                                    {"id": "0", "tray_type": "PLA", "tray_color": "FFFFFFFF"},
                                    {"id": "1"},
                                ],
                            }
                        ],
                    }
                }
            }
        )
        assert hub.state["ams_trays"]["0:0"]["present"] is True
        assert hub.state["ams_trays"]["0:1"]["present"] is False
        assert hub.state["ams_trays"]["0:1"]["tray_type"] == ""

    asyncio.run(_run())


def test_s_obj_ignored_during_prepare_before_layer_1() -> None:
    from backend.printer_hub import ActivePrintSession, PrinterHub

    async def _run() -> None:
        hub = PrinterHub()
        sess = ActivePrintSession()
        hub._active_session = sess
        hub.state["gcode_state"] = "PREPARE"
        hub.state["current_layer"] = 0

        await hub._handle_mqtt_payload({"print": {"gcode_state": "PREPARE", "layer_num": 0, "s_obj": [42]}})
        assert sess.skipped_objects == {}, "Stale s_obj from previous print must be ignored during PREPARE/layer 0"

        await hub._handle_mqtt_payload({"print": {"gcode_state": "RUNNING", "layer_num": 5, "s_obj": [42]}})
        assert 42 in sess.skipped_objects
        assert sess.skipped_objects[42] == 5

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 2. bambu_cloud.py fixes
# ---------------------------------------------------------------------------


def test_cloud_baseline_ignores_in_progress_tasks_and_cancelled_uses_elapsed_time(tmp_path: Path, monkeypatch) -> None:
    db, _ = _setup_isolated_env(tmp_path, monkeypatch)
    from backend import bambu_cloud

    async def _run() -> None:
        await db.init_db()
        conn = await db.get_db()
        try:
            await db.set_setting(conn, "bambu_cloud_token", "tok_test")
            await db.set_setting(conn, "bambu_cloud_region", "global")
            await conn.execute(
                "INSERT INTO printers (name, model, ip_address, access_code, serial_number, is_active) VALUES ('A1', 'A1', '10.0.0.2', '12345678', 'SN123', 1)"
            )
            await conn.commit()
        finally:
            await conn.close()

        # First sync: task 200 is RUNNING (status=1), task 100 is completed (status=2)
        first_payload = {
            "hits": [
                {"id": 200, "status": 1, "deviceId": "SN123", "title": "In Progress", "costTime": 3600},
                {"id": 100, "status": 2, "deviceId": "SN123", "title": "Old Done", "costTime": 1800, "weight": 20.0},
            ]
        }
        with patch.object(bambu_cloud, "fetch_cloud_tasks", new=AsyncMock(return_value=first_payload)):
            await bambu_cloud.sync_cloud_tasks()

        conn = await db.get_db()
        try:
            baseline = await db.get_setting(conn, "cloud_baseline_task_id")
            assert baseline == "100", f"Baseline must ignore in-progress task 200, got {baseline}"
        finally:
            await conn.close()

        # Second sync: task 200 was cancelled after 5 min (costTime predicted 3600s, actual elapsed 300s)
        second_payload = {
            "hits": [
                {
                    "id": 200,
                    "status": 3,
                    "deviceId": "SN123",
                    "title": "Aborted Job",
                    "costTime": 3600,
                    "startTime": "2026-12-01T10:00:00Z",
                    "endTime": "2026-12-01T10:05:00Z",
                    "weight": 50.0,
                },
                {"id": 100, "status": 2, "deviceId": "SN123", "title": "Old Done", "costTime": 1800, "weight": 20.0},
            ]
        }
        with patch.object(bambu_cloud, "fetch_cloud_tasks", new=AsyncMock(return_value=second_payload)):
            await bambu_cloud.sync_cloud_tasks()

        conn = await db.get_db()
        try:
            cur = await conn.execute("SELECT status, duration_seconds, filament_grams FROM prints WHERE cloud_task_id = '200'")
            row = await cur.fetchone()
            assert row is not None, "Task 200 must be imported once it finishes/cancels"
            assert row["status"] == "cancelled"
            assert row["duration_seconds"] == 300, f"Cancelled print should use elapsed 300s, got {row['duration_seconds']}"
            assert float(row["filament_grams"] or 0) == 0.0
        finally:
            await conn.close()

    asyncio.run(_run())


def test_fetch_cloud_breakdown_for_print_separates_pla_and_petg(tmp_path: Path, monkeypatch) -> None:
    db, _ = _setup_isolated_env(tmp_path, monkeypatch)
    from backend import bambu_cloud

    async def _run() -> None:
        await db.init_db()
        conn = await db.get_db()
        try:
            await db.set_setting(conn, "bambu_cloud_token", "tok_test")
            await conn.execute(
                "INSERT INTO printers (id, name, model, ip_address, access_code, serial_number, ams_type, is_active) VALUES (1, 'A1', 'A1', '10.0.0.2', '12345678', 'SN1', 'ams_lite', 1)"
            )
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, rgba, label_weight, weight_used) VALUES (10, 'Bambu Lab', 'PLA', 'White', 'FFFFFFFF', 1000, 100)"
            )
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, rgba, label_weight, weight_used) VALUES (11, 'Bambu Lab', 'PETG', 'Black', '000000FF', 1000, 50)"
            )
            await conn.execute("INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 0, 10)")
            await conn.execute("INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 1, 11)")
            await conn.execute(
                "INSERT INTO prints (id, printer_id, cloud_task_id, title, status, filament_grams, grams_deducted) VALUES (1, 1, '555', 'Mechanical Counter', 'completed', 61.9, 1)"
            )
            await conn.commit()

            cur = await conn.execute("SELECT * FROM prints WHERE id = 1")
            row = await cur.fetchone()
            cloud_hits = {
                "hits": [
                    {
                        "id": 555,
                        "status": 2,
                        "amsDetailMapping": [
                            {"ams": 0, "amsId": 0, "slotId": 0, "weight": 54.2, "targetFilamentType": "PLA", "targetColor": "FFFFFFFF"},
                            {"ams": 1, "amsId": 0, "slotId": 0, "weight": 7.7, "targetFilamentType": "PETG", "targetColor": "000000FF"},
                        ],
                    }
                ]
            }
            with patch.object(bambu_cloud, "fetch_cloud_tasks", new=AsyncMock(return_value=cloud_hits)):
                res = await bambu_cloud.fetch_cloud_breakdown_for_print(conn, row)
            assert res["ok"] is True
            assert res["total_grams"] == 61.9
            assert len(res["breakdown"]) == 2
            by_mat = {b["filament_type"]: b for b in res["breakdown"]}
            assert by_mat["PLA"]["grams"] == 54.2 and by_mat["PLA"]["spool_id"] == 10
            assert by_mat["PETG"]["grams"] == 7.7 and by_mat["PETG"]["spool_id"] == 11
        finally:
            await conn.close()

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 3. API, backup, drying, burn_rate, drivers, pricing, color-change fixes
# ---------------------------------------------------------------------------


def test_api_print_detail_correct_usage_and_backdated_drying(tmp_path: Path, monkeypatch) -> None:
    db, main = _setup_isolated_env(tmp_path, monkeypatch)

    from datetime import datetime, timedelta, timezone

    now_utc = datetime.now(timezone.utc)
    recent_dried = (now_utc - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
    active_start = (now_utc - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
    active_until = (now_utc + timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S")

    async def _seed() -> None:
        await db.init_db()
        conn = await db.get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (id, name, model, ip_address, access_code, serial_number, ams_type, is_active) VALUES (1, 'A1', 'A1', '10.0.0.2', '12345678', 'SN1', 'ams_lite', 1)"
            )
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, rgba, label_weight, weight_used, last_dried_at, drying_started_at, drying_until) "
                "VALUES (1, 'Bambu Lab', 'PLA', 'White', 'FFFFFFFF', 1000, 100, ?, ?, ?)",
                (recent_dried, active_start, active_until),
            )
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, rgba, label_weight, weight_used) "
                "VALUES (2, 'Bambu Lab', 'PETG', 'Black', '000000FF', 1000, 50)"
            )
            await conn.execute(
                "INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c) VALUES (1, ?, 6.0, 55)",
                (recent_dried,),
            )
            await conn.execute("INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 0, 1)")
            await conn.execute("INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 1, 2)")
            bd = json.dumps([{"ams_id": 0, "slot_id": 0, "slot_label": "AMS A1", "grams": 61.9, "spool_id": 1, "filament_type": "PLA", "color": "#FFFFFF"}])
            await conn.execute(
                "INSERT INTO prints (id, printer_id, cloud_task_id, title, status, filament_grams, grams_deducted, slot_breakdown_json, completed_at) "
                "VALUES (1, 1, '555', 'Counter', 'completed', 61.9, 1, ?, '2026-11-20 10:00:00')",
                (bd,),
            )
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())
    with TestClient(main.app) as client:
        # Direct print detail endpoint works
        r_get = client.get("/api/prints/1")
        assert r_get.status_code == 200
        assert r_get.json()["title"] == "Counter"

        # Correct usage splits 61.9g into 54.2g PLA + 7.7g PETG even when spool_usage_logs was empty
        r_fix = client.post(
            "/api/prints/1/correct-usage",
            json={"entries": [{"spool_id": 1, "grams": 54.2}, {"spool_id": 2, "grams": 7.7}], "adjust_spools": True},
        )
        assert r_fix.status_code == 200
        data = r_fix.json()
        assert data["ok"] is True
        assert round(data["print"]["filament_grams"], 1) == 61.9
        labels = {b["spool_id"]: b["slot_label"] for b in data["print"]["slot_breakdown"]}
        assert labels[1] != "Korekta" and labels[2] != "Korekta"

        async def _verify_db() -> None:
            conn = await db.get_db()
            try:
                cur1 = await conn.execute("SELECT weight_used FROM spools WHERE id = 1")
                cur2 = await conn.execute("SELECT weight_used FROM spools WHERE id = 2")
                assert round(float((await cur1.fetchone())["weight_used"]), 2) == 92.3  # 100 - 7.7 returned
                assert round(float((await cur2.fetchone())["weight_used"]), 2) == 57.7  # 50 + 7.7 added
                cur_l = await conn.execute("SELECT created_at FROM spool_usage_logs WHERE print_id = 1 LIMIT 1")
                assert (await cur_l.fetchone())["created_at"] == "2026-11-20 10:00:00"
            finally:
                await conn.close()

        asyncio.run(_verify_db())

        # Backdated drying log must NOT overwrite newer last_dried_at or clear active dryer timer
        r_dry = client.post(
            "/api/spools/1/dry",
            json={"dried_at": "2026-11-15T10:00:00Z", "duration_hours": 4.0, "temp_c": 50},
        )
        assert r_dry.status_code == 200
        sp_out = r_dry.json()
        assert sp_out["drying"]["last_dried_at"] == recent_dried
        assert sp_out["drying"]["drying_started_at"] == active_start


def test_next_color_change_keeps_schedule_and_future_layers() -> None:
    from backend.main import _next_color_change

    sess = SimpleNamespace(
        color_changes=[
            {"layer": 10, "remaining_min": 50, "tool": 1},
            {"layer": 40, "remaining_min": 25, "tool": 0},
        ],
        parsed_3mf=None,
        gcode=SimpleNamespace(layer_remaining_min={1: 60}, start_tool=0, total_layers=100),
        ams_mapping=[],
    )
    # Slow print: printer reports rem_min=20, but we are only at layer 30 (before layer 40 change!)
    out = _next_color_change(sess, {"current_layer": 30, "total_layers": 100}, rem_min=20, is_printing=True)
    assert out is not None
    assert out["remaining_changes"] == 1
    assert out["layer"] == 40
    assert out["minutes"] == 0
    assert len(out["schedule"]) == 2

    # Past all changes: schedule must still be returned for the timeline bar
    out_done = _next_color_change(sess, {"current_layer": 80, "total_layers": 100}, rem_min=5, is_printing=True)
    assert out_done is not None
    assert out_done["remaining_changes"] == 0
    assert out_done["minutes"] is None
    assert len(out_done["schedule"]) == 2


def test_burn_rate_settings_none_and_drivers_and_pricing(tmp_path: Path, monkeypatch) -> None:
    db, _ = _setup_isolated_env(tmp_path, monkeypatch)
    from backend import burn_rate, qr_nfc_pricing
    from backend.drivers.octoprint_driver import OctoPrintDriver
    from backend.drivers.prusalink_driver import PrusaLinkDriver

    async def _run_burn() -> None:
        await db.init_db()
        conn = await db.get_db()
        try:
            spools = [{"id": 1, "remaining_g": 100.0, "label_weight": 1000.0, "archived": False}]
            res = await burn_rate.enrich_spools_with_burn_rate(conn, spools, settings=None)
            assert isinstance(res, dict) and "items" in res
        finally:
            await conn.close()

    asyncio.run(_run_burn())

    # PrusaLink list metadata summing in get_status
    real_async_client = httpx.AsyncClient

    def _prusa_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/api/v1/status"):
            return httpx.Response(200, json={"printer": {"state": "PRINTING"}, "job": {"id": 1, "progress": 50.0}})
        if req.url.path.endswith("/api/v1/job"):
            return httpx.Response(
                200,
                json={
                    "state": "PRINTING",
                    "progress": 50.0,
                    "file": {"display_name": "MMU.bgcode", "meta": {"filament used [g]": [12.5, "7.5"]}},
                },
            )
        return httpx.Response(404)

    async def _run_prusa() -> None:
        monkeypatch.setattr(
            httpx,
            "AsyncClient",
            lambda *a, **kw: real_async_client(transport=httpx.MockTransport(_prusa_handler)),
        )
        drv = PrusaLinkDriver(ip_address="192.168.1.60", port=80, api_key="k")
        tel = await drv.get_status()
        assert tel.filament_used_g == pytest.approx(10.0, rel=1e-3)

    asyncio.run(_run_prusa())

    # OctoPrint flags: error/paused/cancelling beat printing
    async def _run_octo() -> None:
        for flags, expected in [
            ({"printing": True, "error": True}, "FAILED"),
            ({"printing": True, "paused": True}, "PAUSE"),
            ({"printing": True, "cancelling": True}, "FAILED"),
        ]:
            def _octo_h(req: httpx.Request, _f=flags) -> httpx.Response:
                if req.url.path.endswith("/api/printer"):
                    return httpx.Response(200, json={"state": {"text": "Operational", "flags": _f}, "temperature": {}})
                if req.url.path.endswith("/api/job"):
                    return httpx.Response(200, json={"state": "Printing", "job": {"file": {"name": "a.gcode"}}, "progress": {"completion": 10.0}})
                return httpx.Response(404)

            monkeypatch.setattr(
                httpx,
                "AsyncClient",
                lambda *a, _h=_octo_h, **kw: real_async_client(transport=httpx.MockTransport(_h)),
            )
            drv = OctoPrintDriver(ip_address="192.168.1.50", port=80, api_key="k")
            tel = await drv.get_status()
            assert tel.state == expected

    asyncio.run(_run_octo())

    # Pricing: clamped vat_pct and custom currency on printable sheet
    q = qr_nfc_pricing.calculate_print_quote(title="Test", grams=50, print_seconds=3600, vat_pct=150.0)
    assert q["vat_pct"] == 100.0
    assert qr_nfc_pricing.calculate_print_quote(title="Test", grams=50, print_seconds=3600, vat_pct=-5.0)["vat_pct"] == 0.0
    html_out = qr_nfc_pricing.render_printable_quote_sheet_html(q, currency="EUR")
    assert "EUR" in html_out
    assert "PLN" not in html_out


def test_json_backup_restore_rebuilds_usage_logs_and_single_active_printer(tmp_path: Path, monkeypatch) -> None:
    db, _ = _setup_isolated_env(tmp_path, monkeypatch)
    from backend import backup_sync

    asyncio.run(db.init_db())
    db_file = db.get_db_path()

    bundle = {
        "printers_list": [
            {"id": 5, "name": "A1", "model": "A1", "ip_address": "10.0.0.1", "access_code": "11111111", "is_active": True, "runtime_seconds": 3600},
            {"id": 6, "name": "P1S", "model": "P1S", "ip_address": "10.0.0.2", "access_code": "22222222", "is_active": True, "runtime_seconds": 7200},
        ],
        "spools": [
            {
                "id": 20,
                "brand": "Bambu Lab",
                "material": "PLA",
                "color_name": "White",
                "hex": "#FFFFFF",
                "label_weight": 1000,
                "weight_used": 60,
                "drying": {"last_dried_at": "2026-11-30 09:00:00", "last_dried_hours": 6.0, "last_dried_temp": 55, "dry_interval_days": 14},
            }
        ],
        "slots": [{"ams_id": 0, "slot_id": 0, "spool_id": 20, "manual_lock": True}],
        "prints": [
            {
                "id": 100,
                "printer_id": 5,
                "title": "Test Model",
                "status": "completed",
                "filament_grams": 60.0,
                "purge_grams": 5.5,
                "grams_deducted": True,
                "slot_breakdown": [{"ams_id": 0, "slot_id": 0, "slot_label": "AMS A1", "grams": 60.0, "spool_id": 20}],
            }
        ],
    }
    res = backup_sync._import_json_bundle_sync(json.dumps(bundle).encode("utf-8"), db_file)
    assert res["ok"] is True, res

    async def _check() -> None:
        conn = await aiosqlite.connect(str(db_file))
        conn.row_factory = aiosqlite.Row
        try:
            cur_p = await conn.execute("SELECT id, is_active, runtime_seconds FROM printers ORDER BY id")
            printers = [dict(r) for r in await cur_p.fetchall()]
            assert [p["id"] for p in printers] == [5, 6]
            assert sum(int(p["is_active"]) for p in printers) == 1
            assert printers[0]["runtime_seconds"] == 3600

            cur_s = await conn.execute("SELECT last_dried_at, last_dried_hours, last_dried_temp FROM spools WHERE id = 20")
            sp = await cur_s.fetchone()
            assert sp["last_dried_at"] == "2026-11-30 09:00:00"
            assert sp["last_dried_temp"] == 55

            cur_sa = await conn.execute("SELECT spool_id FROM slot_assignments WHERE printer_id = 5 AND ams_id = 0 AND slot_id = 0")
            assert (await cur_sa.fetchone())["spool_id"] == 20

            cur_pr = await conn.execute("SELECT id, purge_grams FROM prints WHERE title = 'Test Model'")
            pr_row = await cur_pr.fetchone()
            assert pr_row is not None and float(pr_row["purge_grams"]) == 5.5

            cur_ul = await conn.execute("SELECT spool_id, grams_used FROM spool_usage_logs WHERE print_id = ?", (int(pr_row["id"]),))
            ul = await cur_ul.fetchone()
            assert ul is not None and ul["spool_id"] == 20 and float(ul["grams_used"]) == 60.0
        finally:
            await conn.close()

    asyncio.run(_check())


# ---------------------------------------------------------------------------
# 4. Android native & WebView static regression checks
# ---------------------------------------------------------------------------


def test_android_java_and_webview_audit_guards() -> None:
    widget_src = (ROOT / "android/src/app/bambuspool/PrinterAppWidget.java").read_text(encoding="utf-8")
    assert "slotInfo != null" in widget_src
    assert "try { MiniPrinterWidget.updateWidgets(context, d); }" in widget_src

    svc_src = (ROOT / "android/src/app/bambuspool/PrintProgressService.java").read_text(encoding="utf-8")
    assert "private volatile boolean plateCleared = false;" in svc_src
    assert "private volatile boolean inForeground = false;" in svc_src
    assert "private void detachForeground(" in svc_src
    assert 'else if (wasActivePrint && "IDLE".equals(ns))' in svc_src

    main_java = (ROOT / "android/src/app/bambuspool/MainActivity.java").read_text(encoding="utf-8")
    assert '"Authorization", "Bearer " + pairTok' in main_java

    mob_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    assert r"(\/api\/spools\/)(-?\d+)(?=\/|\?|$)" in mob_html
    assert "const terminalHits = rawHits.filter" in mob_html
    assert "const detailSum = details.reduce" in mob_html
    assert 'if (typeof renderSpoolsInventory === "function") renderSpoolsInventory();' in mob_html
    assert "store.settings?.machine_depreciation_pln_h ?? 1.5" in mob_html
    assert "tn >= 128 && tn <= 252" in mob_html
    assert "Number(c.layer) === layer && Number(c.remaining_min) >= slicerCur" in mob_html

    pc_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    assert "/resync-cloud" in pc_js
    assert "usage-fix-cloud-resync" in pc_js
    assert "w.completed_purge_grams ?? w.total_purge_grams" in pc_js
    assert "Number(c.layer) === layer && Number(c.remaining_min) >= slicerCur" in pc_js
