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








