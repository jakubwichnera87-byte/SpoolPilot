"""Upgrade an older open print in a disposable database, with simulated Cloud only."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend import bambu_cloud, core, db
from backend.printer_hub import PrinterHub

CASE = json.loads((Path(__file__).parent / "fixtures/cloud_tasks_grams.json").read_text())["single_feed_live"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["immediate", "late_id", "no_plan", "two_ids", "studio", "manual"])
async def test_resume_previous_open_record_and_repeated_finish(tmp_path, monkeypatch, mode):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=6)
    task = dict(CASE, startTime=start.strftime("%Y-%m-%dT%H:%M:%SZ"))
    if mode in ("no_plan", "studio", "manual"):
        task["deviceId"] = "ANOTHER_PRINTER"
    fetch = AsyncMock(return_value={"hits": [task], "total": 1})
    monkeypatch.setattr(bambu_cloud, "fetch_cloud_tasks", fetch)
    monkeypatch.setattr(bambu_cloud, "is_cloud_rate_limited", lambda: (False, 0))
    hub = PrinterHub()
    monkeypatch.setattr(core, "hub", hub)
    hub._fetch_and_parse_active_3mf = AsyncMock()
    hub._delayed_cloud_sync = AsyncMock()
    await db.init_db()
    c = await db.get_db()

    async def rows(sql):
        return [tuple(row) for row in await (await c.execute(sql)).fetchall()]

    try:
        for key, value in {
            "bambu_cloud_token": "simulated", "bambu_cloud_uid": "mock", "cloud_baseline_task_id": "70000",
            "cloud_sync_enabled": "true", "waste_multiplier_pct": "0", "per_print_overhead_g": "0",
            "active_skipped_objects_json": json.dumps({"print_db_id": 41, "printer_id": 1,
                                                       "max_used_so_far_g": 67.8, "max_used_by_spool": {"spool:2": 67.8}}),
        }.items():
            await db.set_setting(c, key, value)
        await c.execute("INSERT INTO printers(id,name,model,serial_number,ams_type,is_active) "
                        "VALUES(1,'P','A1',?,'ams_lite',1)", (CASE["deviceId"],))
        await c.execute("INSERT INTO spools(id,material,rgba,weight_used) VALUES(2,'PLA','008844FF',76)")
        await c.execute("INSERT INTO slot_assignments(printer_id,ams_id,slot_id,spool_id,manual_lock,updated_at) "
                        "VALUES (1,0,1,2,1,?)", ((start-timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),))
        await c.execute("INSERT INTO prints(id,printer_id,title,status,source,subtask_id,started_at,filament_grams) "
                        "VALUES(41,1,?,'printing','cloud',?,?,67.8)",
                        (task["title"], None if mode == "late_id" else str(task["id"]), start.strftime("%Y-%m-%d %H:%M:%S")))
        await c.commit()
        hub.state.update(printer_id=1, serial_number=CASE["deviceId"],
                         subtask_id="0" if mode == "late_id" else str(task["id"]),
                         subtask_name=task["title"], gcode_state="RUNNING", total_layers=225, current_layer=1,
                         progress_pct=4, remaining_minutes=148, active_slot={"ams_id": 0, "slot_id": 1})
        if mode == "two_ids":
            await c.execute("UPDATE prints SET subtask_id='81001' WHERE id=41")
            await c.commit()
            hub.state.update(subtask_id="81001", task_id=str(task["id"]))
        await hub._on_gcode_state_update("OFFLINE", "RUNNING")
        if mode == "late_id":
            hub.state.update(subtask_id=str(task["id"]))
            await hub._update_active_session_metrics()
            assert await rows("SELECT subtask_id FROM prints") == [(str(task["id"]),)]
        session = hub._active_session
        assert session.print_db_id == 41 and session.slot_snapshot == {(0, 1): 2}
        assert session.max_used_so_far_g == 0 and not session.max_used_by_spool
        for _ in range(100):
            if session.cloud_plan or (mode in ('no_plan','studio','manual') and fetch.await_count):
                break
            await asyncio.sleep(.05)
        fetch.assert_awaited_once()
        hub._fetch_and_parse_active_3mf.assert_awaited_once()
        if mode in ("manual","studio"):
            import time
            from backend.services.studio_plan import attach, discover
            offer = dict(name="calibration plate", material="PLA", layers=225, grams=195.87, received=time.time())
            assert not await attach(hub, session, dict(offer, material="PETG"), 2, mode, True)
            assert not await attach(hub, session, dict(offer, layers=9), 2, mode, True)
            assert not await attach(hub, session, offer, 8, mode, True)
            hub.studio_offers = [offer,offer]
            await discover(hub,session)
            assert session.studio_plan is None
            if mode=="studio":
                hub.studio_offers = [offer]
                await discover(hub,session)
                assert session.studio_plan["confirmed"] is False
            assert await attach(hub,session,offer,2,mode,True)
            hub.state["lan_only"] = True
            await hub._start_print_session(attaching_mid_print=True)
            assert hub._active_session.studio_plan["confirmed"] is True
        reel = dict(id=2, material="PLA", remaining_g=924, brand="Sim", rgba="008844FF", label_weight=1000)
        info = core._compute_active_print_filament(
            hub.state, [dict(ams_id=0, slot_id=1, title="A2", spool=reel)], [reel], [],
            settings=await hub._get_prefs())
        if mode == "no_plan":
            assert info["runout_risk"] == "unknown" and not info["has_usage_estimate"]
            await hub._finalize_print_session("cancelled")
            assert await rows("SELECT grams_deducted FROM prints") == [(0,)]
            assert await rows("SELECT weight_used FROM spools") == [(76,)]
            assert not await rows("SELECT grams_used FROM spool_usage_logs")
            return
        assert info["plan_source"] == (mode if mode in ("studio","manual") else "cloud") and info["spool_id"] == 2
        assert info["plate_grams"] == info["estimated_total_g"] == task["weight"]
        assert info["spool_after_g"] == round(task["remaining"], 1)
        assert await rows("SELECT weight_used FROM spools") == [(76,)]
        assert await rows("SELECT id,status,grams_deducted FROM prints") == [(41, "printing", 0)]
        hub.state.update(gcode_state="FINISH", progress_pct=100, current_layer=225)
        await hub._finalize_print_session("completed")
        if mode in ("studio","manual"):
            assert await rows("SELECT weight_used FROM spools") == [(271.87,)]
        task.update(deviceId=CASE["deviceId"],status=2, endTime=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        for _ in range(2):
            await bambu_cloud.sync_cloud_tasks(c)
        assert await rows("SELECT id,status,filament_grams,grams_deducted FROM prints") == [
            (41, "completed", task["weight"], 1)]
        assert await rows("SELECT spool_id,grams_used FROM spool_usage_logs") == [(2, task["weight"])]
        assert await rows("SELECT weight_used FROM spools") == [(271.87,)]
    finally:
        await c.close()
