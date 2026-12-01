"""Regression tests for v8.3.18 deep multi-subsystem audit fixes."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import httpx
import pytest


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setattr(main_mod, "DEFAULT_BAMBUDDY_DATA_DIR", tmp_path / "_no_bambuddy")
    return db_mod, main_mod


@pytest.mark.asyncio
async def test_cloud_sync_defers_while_lan_print_is_finalizing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)
    await db_mod.init_db()
    import backend.bambu_cloud as cloud_mod

    conn = await db_mod.get_db()
    try:
        cur_p = await conn.execute(
            """
            INSERT INTO printers (name, serial_number, ip_address, access_code, model, brand, driver_type, is_active)
            VALUES ('A1 Test', 'SNFINAL001', '192.168.1.40', '12345678', 'A1', 'Bambu Lab', 'bambu', 1)
            """
        )
        pr_id = int(cur_p.lastrowid)
        cur_s = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used)
            VALUES ('Bambu Lab', 'PLA', 'Basic', 'White', 'FFFFFFFF', 1000.0, 250.0, 0.0)
            """
        )
        sp_id = int(cur_s.lastrowid)
        await conn.execute(
            "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)",
            (pr_id, sp_id),
        )
        await conn.execute(
            """
            INSERT INTO prints (printer_id, subtask_id, title, status, source, filament_grams, grams_deducted, started_at)
            VALUES (?, '9001', 'Test Benchy', 'finalizing', 'lan', 0.0, 0, '2026-12-01 10:00:00')
            """,
            (pr_id,),
        )
        await db_mod.set_setting(conn, "bambu_cloud_token", "fake-token")
        await db_mod.set_setting(conn, "cloud_baseline_task_id", "9000")
        await conn.commit()
    finally:
        await conn.close()

    async def _fake_fetch(_token: str, _region: str, limit: int = 30, offset: int = 0):
        return {
            "hits": [
                {
                    "id": 9001,
                    "deviceId": "SNFINAL001",
                    "status": 2,
                    "designTitle": "Test Benchy",
                    "weight": 50.0,
                    "startTime": "2026-12-01T10:00:00Z",
                    "endTime": "2026-12-01T10:40:00Z",
                    "amsDetailMapping": [{"amsId": 0, "slotId": 0, "weight": 50.0}],
                }
            ]
        }

    monkeypatch.setattr(cloud_mod, "fetch_cloud_tasks", _fake_fetch)
    res = await cloud_mod.sync_cloud_tasks()
    assert res["ok"] is True
    assert res["imported"] == 0

    conn = await db_mod.get_db()
    try:
        cur = await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sp_id,))
        assert float((await cur.fetchone())["weight_used"]) == 0.0
        cur_cnt = await conn.execute("SELECT COUNT(*) AS cnt FROM prints")
        assert int((await cur_cnt.fetchone())["cnt"]) == 1
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_ams_backup_switch_seeds_tray_log_and_s_obj_on_attach(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)
    await db_mod.init_db()
    from backend.printer_hub import PrinterHub

    hub = PrinterHub()
    conn = await db_mod.get_db()
    try:
        cur_p = await conn.execute(
            """
            INSERT INTO printers (name, serial_number, ip_address, access_code, model, brand, driver_type, is_active)
            VALUES ('A1 AMS', 'SNAMS001', '192.168.1.41', '12345678', 'A1', 'Bambu Lab', 'bambu', 1)
            """
        )
        pr_id = int(cur_p.lastrowid)
        await conn.commit()
    finally:
        await conn.close()

    hub.state["printer_id"] = pr_id
    hub.state["driver_type"] = "bambu"
    hub.state["active_slot"] = {"ams_id": 0, "slot_id": 0}
    hub.state["current_layer"] = 5
    hub.state["total_layers"] = 100
    hub.state["subtask_name"] = "BackupSplitTest"

    # Initial attach payload containing both gcode_state RUNNING and s_obj=[12]
    await hub._handle_mqtt_payload_locked(
        {
            "print": {
                "gcode_state": "RUNNING",
                "subtask_name": "BackupSplitTest",
                "layer_num": 5,
                "total_layer_num": 100,
                "mc_percent": 5,
                "s_obj": [12],
            }
        }
    )
    sess = hub._active_session
    assert sess is not None
    assert (0, 0) in sess.active_trays_seen
    assert any(tp == (0, 0) for _lay, tp in sess.tray_log), "Initial active slot must be seeded in sess.tray_log"
    assert 12 in sess.skipped_objects, "s_obj must be captured on mid-print attach after _active_session is created"


@pytest.mark.asyncio
async def test_json_backup_restore_preserves_print_accounting_and_tombstones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)
    await db_mod.init_db()
    import backend.backup_sync as backup_mod

    bundle = {
        "backup_version": "8.3.18",
        "spools": [
            {"id": 1, "brand": "Bambu Lab", "material": "PLA", "color_name": "Black", "rgba": "111111FF", "label_weight": 1000.0, "weight_used": 250.0}
        ],
        "prints": [
            {
                "title": "Restored Print",
                "status": "completed",
                "source": "cloud",
                "cloud_task_id": "5555",
                "subtask_id": "5555",
                "filament_grams": 42.5,
                "planned_grams": 45.0,
                "energy_kwh": 0.25,
                "energy_cost_pln": 0.30,
                "slot_breakdown": [{"ams_id": 0, "slot_id": 0, "grams": 42.5, "spool_id": 1}],
            }
        ],
        "deleted_cloud_task_ids": ["7777"],
        "deleted_cloud_spool_ids": [8888],
    }
    res = backup_mod._import_json_bundle_sync(json.dumps(bundle).encode("utf-8"), db_mod.get_db_path())
    assert res["ok"] is True

    con = sqlite3.connect(str(db_mod.get_db_path()))
    con.row_factory = sqlite3.Row
    try:
        pr = con.execute("SELECT * FROM prints WHERE cloud_task_id = '5555'").fetchone()
        assert pr is not None
        assert int(pr["grams_deducted"]) == 1
        assert float(pr["planned_grams"]) == 45.0
        assert float(pr["energy_kwh"]) == 0.25
        assert "42.5" in str(pr["slot_breakdown_json"] or "")
        assert con.execute("SELECT 1 FROM deleted_cloud_tasks WHERE cloud_task_id = '7777'").fetchone() is not None
        assert con.execute("SELECT 1 FROM deleted_cloud_spools WHERE cloud_spool_id = 8888").fetchone() is not None
    finally:
        con.close()


def test_updater_ignores_stale_build_info_and_handles_ci_publish_grace(tmp_path: Path) -> None:
    import backend.updater as updater

    # Stale build_info.json from an older version must be ignored
    stale_dir = tmp_path / "stale_bi"
    stale_dir.mkdir()
    (stale_dir / "build_info.json").write_text(
        json.dumps({"version": "8.3.10", "channel": "alpha", "commit_sha": "1111111"}),
        encoding="utf-8",
    )
    bi = updater.get_installed_build_info("8.3.18", base_dir=stale_dir)
    assert bi["channel"] == "stable"
    assert bi["commit_sha"] == ""

    # Same build SHA should never prompt an update even across channel switch
    upd, rb = updater._compute_channel_update_flags(
        channel="alpha",
        latest_ver="alpha-latest",
        current_version="8.3.18",
        build_sha="abc1234",
        published_at="2026-12-01T14:20:00Z",
        installed_sha="abc1234",
        installed_built_at="2026-12-01T14:15:00Z",
        installed_channel="stable",
    )
    assert upd is False and rb is False

    # 5-minute CI build-to-publish delay must NOT trigger timestamp-fallback false positive
    upd2, _ = updater._compute_channel_update_flags(
        channel="alpha",
        latest_ver="alpha-latest",
        current_version="8.3.18",
        build_sha="",
        published_at="2026-12-01T14:20:00Z",
        installed_sha="",
        installed_built_at="2026-12-01T14:15:00Z",
        installed_channel="alpha",
    )
    assert upd2 is False


@pytest.mark.asyncio
async def test_smart_plug_thermal_safety_and_disarm_after_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)
    await db_mod.init_db()
    from backend.smart_plug import SmartPlugManager

    ctrl = SmartPlugManager()
    ctrl._auto_off_armed = True
    ctrl.state["enabled"] = True
    ctrl.state["off_nozzle_c"] = 50.0

    class _DummyHub:
        def __init__(self, noz: float, bed: float):
            self.state = {
                "gcode_state": "FINISH",
                "connected": True,
                "nozzle_temp": noz,
                "bed_temp": bed,
                "bed_cooldown_target": 35.0,
            }
            self._notif_prefs = {"language": "en"}

        async def broadcast_raw(self, _msg):
            pass

    calls = []

    async def _fail_switch(turn_on: bool):
        calls.append(turn_on)
        return {"ok": False, "error": "timeout"}

    monkeypatch.setattr(ctrl, "switch_power", _fail_switch)

    import time

    # 1. Uninitialized/failed nozzle thermistor (0°C) with warm ambient bed (24°C) MUST NOT cut power!
    ctrl._cooldown_reached_mono = time.monotonic() - 70.0
    await ctrl.check_night_auto_off(_DummyHub(noz=0.0, bed=24.0))
    assert calls == []
    assert ctrl._auto_off_armed is True

    # 2. Valid cool temps (30°C / 28°C), but switch_power fails -> MUST remain armed for retry!
    ctrl._cooldown_reached_mono = time.monotonic() - 70.0
    await ctrl.check_night_auto_off(_DummyHub(noz=30.0, bed=28.0))
    assert calls == [False]
    assert ctrl._auto_off_armed is True


@pytest.mark.asyncio
async def test_orders_id_shopping_bought_atomic_to_stock_and_quick_deduct_409(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, main_mod = _setup_isolated_env(tmp_path, monkeypatch)
    await db_mod.init_db()

    transport = httpx.ASGITransport(app=main_mod.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8090") as client:
        # 1. POST /api/orders returns real id and preserves status
        r_ord = await client.post(
            "/api/orders",
            json={"client_name": "Jan", "title": "Vase", "quantity": 2, "grams_total": 80, "print_seconds": 3600, "cost_self_pln": 10, "price_charged_pln": 30, "status": "printing"},
        )
        assert r_ord.status_code == 200
        ord_j = r_ord.json()
        assert int(ord_j["id"]) > 0
        assert ord_j["status"] == "w_druku"

        # 2. POST /api/shopping-list honors bought=True
        r_sh = await client.post(
            "/api/shopping-list",
            json={"brand": "Bambu Lab", "material": "PLA", "subtype": "Basic", "color_name": "Red", "color_hex": "#FF0000", "qty": 2, "bought": True},
        )
        assert r_sh.status_code == 200
        sh_j = r_sh.json()
        assert sh_j["bought"] is True

        # 3. Atomic to-stock: first succeeds with 2 spools, second returns 404
        r_ts1 = await client.post(f"/api/shopping-list/{sh_j['id']}/to-stock")
        assert r_ts1.status_code == 200
        assert len(r_ts1.json()["spool_ids"]) == 2
        r_ts2 = await client.post(f"/api/shopping-list/{sh_j['id']}/to-stock")
        assert r_ts2.status_code == 404

        # 4. quick-deduct rejects active 'printing' rows with HTTP 409
        conn = await db_mod.get_db()
        try:
            cur = await conn.execute(
                "INSERT INTO prints (title, status, source, filament_grams, grams_deducted) VALUES ('Running Job', 'printing', 'lan', 0, 0)"
            )
            pid = int(cur.lastrowid)
            await conn.commit()
        finally:
            await conn.close()
        r_qd = await client.post(f"/api/prints/{pid}/quick-deduct", json={"grams": 20.0})
        assert r_qd.status_code == 409


@pytest.mark.asyncio
async def test_octoprint_finishing_multi_tool_and_subpath_url(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.drivers.base import normalize_host_and_base_url
    from backend.drivers.octoprint_driver import OctoPrintDriver

    _, _, base1 = normalize_host_and_base_url("http://192.168.1.50/octoprint", 0, 80)
    assert base1 == "http://192.168.1.50/octoprint"
    _, _, base2 = normalize_host_and_base_url("192.168.1.50:5000/octoprint", 0, 80)
    assert base2 == "http://192.168.1.50:5000/octoprint"

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/printer"):
            return httpx.Response(
                200,
                json={
                    "state": {"text": "Printing", "flags": {"printing": True, "finishing": True}},
                    "temperature": {"tool0": {"actual": 210, "target": 210}, "bed": {"actual": 60, "target": 60}},
                },
            )
        return httpx.Response(
            200,
            json={
                "job": {
                    "file": {"name": "dual.gcode", "display": "dual.gcode"},
                    "filament": {"tool0": {"length": 1000.0}, "tool1": {"length": 500.0}},
                },
                "progress": {"completion": 99.4, "printTimeLeft": 0},
            },
        )

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(transport=httpx.MockTransport(_handler)),
    )
    drv = OctoPrintDriver(ip_address="http://192.168.1.50/octoprint", port=80, api_key="k")
    tel = await drv.get_status()
    assert tel.state == "FINISH"
    assert tel.filament_used_mm == pytest.approx(1500.0, rel=1e-3)


def test_android_v8318_contracts_and_baseline_guard() -> None:
    mob_html = (Path(__file__).resolve().parent.parent / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert '"/api/smart-plug/power"' in mob_html
    assert '"/api/smart-plug/switch"' not in mob_html
    assert '"/api/printer/action"' in mob_html
    assert 'callPcIfReachable("PUT", "/api/settings"' not in mob_html
    assert "let _cloudSyncPromise = null;" in mob_html
    assert "const isBaselineInit = baseline <= 0 && !hasExistingHistoryTimeAnchor && terminalHits.length > 0;" in mob_html
    assert r"Build\s+SHA[*:\s`]+" in mob_html
