import asyncio
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest

from backend import core, db
from backend.main import app
from backend.printer_hub import ActivePrintSession
from backend.services import active_feed, slot_forecast, studio_plan
from backend.services.live_plan import read_plan
from backend.threemf import Parsed3MF, FilamentSlotEstimate
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

C = json.loads((Path(__file__).parent / "fixtures/slot_forecasts.json").read_text())


def setup():
    session = ActivePrintSession(print_db_id=2, printer_id=1, task_id=str(C["task"]),
        active_trays_seen=[(0,C["active"])], total_layers=60, subtask_name="Test holder",
        plate_idx=2, ams_mapping=C["mapping"], ftps_status="auth")
    state = dict(printer_id=1, serial_number=C["serial"], task_id=session.task_id, gcode_state="RUNNING",
                 plate_idx=2, total_layers=60, active_slot={"ams_id":0,"slot_id":1},
                 printer_info=dict(stable_nozzle_diameter=str(C["nozzle"])))
    slots = [dict(ams_id=0, slot_id=i, spool=dict(id=i+1, material="PLA", remaining_g=g))
             for i,g in enumerate(C["stock"])]
    session.slot_snapshot = {(0,i): i+1 for i in range(4)}
    return session,state,slots


@pytest.mark.parametrize("source", ["3mf", "cloud"])
def test_split_by_physical_feed_before_switch(source):
    session, state, slots = setup()
    if source == "3mf":
        session.parsed_3mf = Parsed3MF(slots=[FilamentSlotEstimate(i+1, g) for i,g in enumerate(C["grams"])])
    else:
        task = dict(deviceId=C["serial"], id=C["task"], status=1, weight=sum(C["grams"]),
                    amsDetailMapping=[dict(ams=a, weight=g) for a,g in zip(C["mapping"], C["grams"])])
        session.cloud_plan = read_plan(state, session, [task])
    plan = slot_forecast.forecasts(session, state, slots, {"waste_multiplier_pct":"0"})
    for key in ["planned","after","shortfall"]:
        assert [row[key+"_g"] for row in plan["rows"]] == C[key]
    assert plan["rows"][3]["risk"] == "shortage"
    slots[1]["hardware"] = dict(tag_uid="0123456789ABCDEF")
    assert slot_forecast.forecasts(session,state,slots,{})["rows"][1]["source"] == "conflict"
    assert slot_forecast.forecasts(session,dict(state,task_id="555"),slots,{}) is None


def test_repeated_plate_auth_refused_a2(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    root = db.get_data_dir()
    (root/"archives").mkdir(exist_ok=True)
    file = root/"archives/print_1.gcode.3mf"
    with ZipFile(file, "w") as archive:
        archive.writestr("Metadata/plate_2.gcode","; total layer number = 60\n; nozzle_diameter = 0.8\nG1 X1")
        archive.writestr("Metadata/slice_info.config", """<config><plate><metadata key="index" value="2"/>
          <filament id="1" type="PLA" used_g="72.25"/></plate></config>""")
    with sqlite3.connect(path) as conn:
        conn.execute("""INSERT INTO prints(id,printer_id,title,status,plate_index,total_layers,archive_3mf_path)
                     VALUES(1,1,'Test holder.gcode.3mf','completed',2,60,?)""",(str(file),))
    session,state,slots = setup()
    session.ams_mapping = []
    hub = SimpleNamespace(state=state, _active_session=session, broadcast=AsyncMock())
    asyncio.run(studio_plan.discover(hub, session))
    def row():
        return slot_forecast.forecasts(session,state,slots,{"waste_multiplier_pct":0})["rows"][1]
    assert row()["source"] == "archive" and row()["raw_g"] == 72.25
    assert row()["after_g"] == 51.25
    assert session.parsed_3mf is None and session.path_3mf is None and session.ftps_status == "auth"
    state["printer_info"]["stable_nozzle_diameter"] = "0.4"
    assert row()["source"] == "unknown"
    state["printer_info"]["stable_nozzle_diameter"] = "0.8"
    session.total_layers += 1
    assert row()["planned_g"] is None
    session.total_layers -= 1
    state["plate_idx"] = 1
    assert row()["planned_g"] is None


def test_mobile_manual_plan_only_for_current_job(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        reel = api.post("/api/spools", json=dict(brand="Lab",material="PLA",color_name="Gray",
            rgba="888888FF",label_weight=1000)).raise_for_status().json()
        with sqlite3.connect(path) as conn:
            conn.execute("UPDATE printers SET ams_type='ams_lite', serial_number=?", (C["serial"],))
            conn.execute("INSERT INTO prints(id,printer_id,title,status) VALUES(2,1,'Test holder','printing')")
        session, state, slots = setup()
        session.slot_snapshot[0,1] = reel["id"]
        slots[1]["spool"]["id"] = reel["id"]
        api.post("/api/slots/assign",json=dict(ams_id=0,slot_id=1,spool_id=reel["id"])).raise_for_status()
        monkeypatch.setattr(core.hub,"state",{**core.hub.state,**state})
        monkeypatch.setattr(core.hub,"_active_session",session)
        payload = dict(printer_id=1,job=2,slot_id=1,spool_id=reel["id"],grams=135)
        api.post("/api/slots/forecast",json=payload).raise_for_status()
        result = slot_forecast.forecasts(session,state,slots,{})
        assert result["rows"][1]["shortfall_g"] == 10 and result["rows"][3]["after_g"] is None
        assert api.post("/api/slots/forecast",json=dict(payload,job=3)).is_error
        op = dict(kind="slot_forecast", op_id="from-phone", printer_serial=C["serial"], slot_id=1,
                  spool_id=reel["id"], print_data=dict(job=2,task=session.task_id,grams=38))
        api.post("/api/mobile/sync-ops",json={"ops":[op]}).raise_for_status()
        with sqlite3.connect(path) as conn:
            raw, = conn.execute("SELECT active_feed_json FROM prints WHERE id=2").fetchone()
            assert conn.execute("SELECT weight_used FROM spools WHERE id=?", (reel["id"],)).fetchone()[0] == 0
        restored = ActivePrintSession()
        active_feed.restore_feed(restored,raw)
        assert restored.forecast_grams == {(0,1):(reel["id"],38)}
        assert session.parsed_3mf is None and session.studio_plan is None
        session.start_remaining[0,1] = 81
        async def measured(end):
            conn = await db.get_db()
            try:
                return await slot_forecast.measured_entries(conn,session,{"0:1":{"remain":end}},60,"2025-01-01")
            finally:
                await conn.close()
        assert asyncio.run(measured(76))[0]["grams"] == 50
        for invalid in [0,-1,81,99]:
            assert not asyncio.run(measured(invalid))
        session.assign_log.append((10,(0,1),2))
        assert not asyncio.run(measured(76))


def test_offline_phone_a2_print_a4_manual_alert():
    pw = pytest.importorskip("playwright.sync_api")
    _, _, slots = setup()
    for sl in slots:
        sl.update(ams_type="ams_lite", spool_id=sl["spool"]["id"], title="A"+str(sl["slot_id"]+1))
        sl["spool"].update(brand="Lab",color_name="Blue Gray",rgba="8899AAFF",label_weight=1000)
    bundle = dict(settings=dict(language="pl",notify_low_spool=True),slots=slots,spools=[s["spool"] for s in slots],
        printer_config=dict(id=1, name="Test",serial_number=C["serial"],model="A1 mini",is_active=True,ams_type="ams_lite"))
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width":320,"height":700}, offline=True)
        page.add_init_script('''window.alerts=[]; window.NativeBridge = {
            loadState: () => JSON.stringify(''' + json.dumps(bundle) + '''),
            saveStateAsync: s => {window.name=s}, notifyUser: (title,body)=>window.alerts.push(body), startMqtt: () => {}
        };''')
        page.goto((Path(__file__).parents[1] / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(6000)
        page.get_by_test_id("choose-slot").first.wait_for()
        def report():
            page.evaluate("""() => window.onNativeMqttMessage(JSON.stringify({ print: {
                  gcode_state:'RUNNING',task_id:'754',mc_percent:23,layer_num:15,total_layer_num:60,
                  ams:{tray_now:'1'} }}))""")
        report()
        bay = page.get_by_test_id("bay-forecast").nth(3)
        bay.get_by_role("button").click()
        bay.locator("input").fill("50,5")
        bay.locator("form button").first.click()
        bay.get_by_text("Zabraknie",exact=False).wait_for()
        report()
        assert "20.5 g" in bay.inner_text()
        assert page.evaluate("window.alerts.filter(s=>s.includes('A4')).length") == 1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        browser.close()


@pytest.mark.asyncio
async def test_remaining_percent_booking_once_for_used_bays(tmp_path, monkeypatch):
    from backend.printer_hub import PrinterHub
    from datetime import datetime, timezone
    import time
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    await db.init_db()
    hub = PrinterHub()
    hub._fetch_and_parse_active_3mf = AsyncMock()
    hub._delayed_cloud_sync = AsyncMock()
    session, state, _ = setup()
    session.started_at_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    session.started_monotonic = time.monotonic() - 300
    session.max_layer = 60
    session.active_trays_seen.append((0,3))
    session.start_remaining = {(0,0):91, (0,1):85, (0,3):50}
    session.forecast_grams = {(0,1):(2,152.34)}
    hub.state.update(**state, ams_trays={"0:0":{"remain":70},"0:1":{"remain":80},"0:3":{"remain":47}})
    hub.state["gcode_state"] = "FINISH"
    hub._active_session = session
    with sqlite3.connect(db.get_db_path()) as conn:
        conn.execute("INSERT INTO printers(id,name,model,serial_number,ams_type,is_active) "
                     "VALUES(1,'P','A1 mini',?,'ams_lite',1)", (C["serial"],))
        conn.execute("INSERT INTO prints(id,printer_id,title,status,started_at) "
                     "VALUES(2,1,'Test holder','printing',?)", (session.started_at_iso,))
        for i in range(4):
            conn.execute("INSERT INTO spools(id,material,rgba,label_weight,weight_used) "
                         "VALUES(?,'PLA','008844FF',1000,0)",(i+1,))
            conn.execute("INSERT INTO slot_assignments(printer_id,ams_id,slot_id,spool_id) VALUES (1,0,?,?)",(i,i+1))
    await hub._finalize_print_session("completed")
    await hub._finalize_print_session("completed")
    with sqlite3.connect(db.get_db_path()) as conn:
        assert conn.execute("SELECT id,weight_used FROM spools ORDER BY id").fetchall() == [(1,0),(2,50),(3,0),(4,30)]
        assert conn.execute("SELECT filament_grams,grams_deducted FROM prints").fetchall() == [(80,1)]
        assert conn.execute("SELECT count(*) FROM spool_usage_logs").fetchone()[0] == 2


def test_paired_plan_survives_pc_shutdown_but_not_next_task():
    pw = pytest.importorskip("playwright.sync_api")
    session, state, slots = setup()
    session.parsed_3mf = Parsed3MF(nozzle_mm=0.8,slots=[FilamentSlotEstimate(i+1, g) for i,g in enumerate(C["grams"])])
    plan = slot_forecast.forecasts(session,state,slots,{"waste_multiplier_pct":"0"})
    for sl in slots:
        sl.update(ams_type="ams_lite", spool_id=sl["spool"]["id"], title="A"+str(sl["slot_id"]+1))
        sl["spool"].update(brand="Lab",color_name="Blue Gray",rgba="8899AAFF",label_weight=1000)
    bundle = dict(settings=dict(language="pl",notify_low_spool=True),slots=slots,spools=[s["spool"] for s in slots],
        slot_forecasts=plan, printer_config=dict(id=1, name="Test",serial_number=C["serial"],model="A1 mini",
                                                 is_active=True,ams_type="ams_lite"))
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width":360,"height":700}, offline=True)
        page.add_init_script('''window.alerts=[]; window.NativeBridge = {
            loadState: () => JSON.stringify(''' + json.dumps(bundle) + '''),
            saveStateAsync: s => {window.name=s}, notifyUser: (title,body)=>window.alerts.push(body), startMqtt: () => {}
        };''')
        page.goto((Path(__file__).parents[1] / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(6000)
        page.get_by_test_id("choose-slot").first.wait_for()
        def report(task):
            page.evaluate("""task_id => window.onNativeMqttMessage(JSON.stringify({ print: {
                  gcode_state:'RUNNING',task_id,mc_percent:23,layer_num:15,total_layer_num:60,
                  ams:{tray_now:'1'} }}))""",str(task))
        report(C["task"])
        bay = page.get_by_test_id("bay-forecast")
        bay.nth(3).get_by_text("Zabraknie",exact=False).wait_for()
        assert "63.5 g" in bay.nth(1).inner_text()
        assert "0.8 mm" in page.get_by_test_id("active-spool-card").inner_text()
        report(C["task"])
        assert page.evaluate("window.alerts.filter(s=>s.includes('A4')).length") == 1
        report(855)
        bay.nth(3).get_by_text("Brak danych",exact=False).wait_for()
        assert "63.5 g" not in bay.nth(1).inner_text()
        browser.close()
