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
        page.get_by_test_id("pair-from-forecast").click()
        page.get_by_test_id("qr-scanner-modal").wait_for()
        browser.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("with_gcode", [False, True])
async def test_booking_once_for_used_bays(tmp_path, monkeypatch, with_gcode):
    from backend.printer_hub import PrinterHub
    from datetime import datetime, timezone
    import time
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    await db.init_db()
    hub = PrinterHub()
    hub._fetch_and_parse_active_3mf = AsyncMock()
    hub._delayed_cloud_sync = AsyncMock()
    session, state, slots = precision_job() if with_gcode else setup()
    session.started_at_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    session.started_monotonic = time.monotonic() - 300
    session.max_layer = 60
    if not with_gcode:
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
        if with_gcode:
            conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('waste_multiplier_pct','0')")
            conn.execute("UPDATE spools SET density_g_cm3=1.21 WHERE id=2")
    if with_gcode:
        rows = slot_forecast.forecasts(session, state, slots, {"waste_multiplier_pct":"0"})["rows"]
        expected = [(i+1, row["planned_g"]) for i, row in enumerate(rows)]
        assert expected == [(1,0),(2,56.6),(3,0),(4,30)]
    else:
        expected = [(1,0),(2,50),(3,0),(4,30)]
    await hub._finalize_print_session("completed")
    await hub._finalize_print_session("completed")
    with sqlite3.connect(db.get_db_path()) as conn:
        if with_gcode:
            parts = json.loads(conn.execute("SELECT slot_breakdown_json FROM prints WHERE id=2").fetchone()[0])
            assert {part["nozzle_mm"] for part in parts} == {.8}
        assert conn.execute("SELECT id,weight_used FROM spools ORDER BY id").fetchall() == expected
        assert conn.execute("SELECT filament_grams,grams_deducted FROM prints").fetchall() == [(sum(g for _, g in expected),1)]
        assert conn.execute("SELECT count(*) FROM spool_usage_logs").fetchone()[0] == 2


def test_paired_plan_survives_pc_shutdown_but_not_next_task():
    pw = pytest.importorskip("playwright.sync_api")
    session, state, slots = setup()
    from backend.gcode_analysis import GcodeAnalysis
    session.parsed_3mf = Parsed3MF(nozzle_mm=0.8,slots=[FilamentSlotEstimate(i+1, g) for i,g in enumerate(C["grams"])])
    session.gcode = GcodeAnalysis(total_layers=60, start_tool=0,
        mm_layer_tool={1:{0:40},15:{2:20},60:{1:50}})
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
        monitor = page.get_by_test_id("print-monitor")
        assert "0.8 mm" in monitor.get_by_test_id("active-spool-card").inner_text()
        assert monitor.get_by_role("progressbar").get_attribute("aria-valuenow") == "23"
        assert monitor.locator(".material-amounts").inner_text().find("74 g") >= 0
        assert monitor.get_by_test_id("after-balance").is_visible()
        assert "Po wydruku" in monitor.get_by_test_id("after-balance").inner_text()
        assert monitor.get_by_test_id("time-left").is_visible()
        assert monitor.get_by_role("progressbar").locator("svg").last.bounding_box()["width"] <= 16
        assert monitor.bounding_box()["height"] < 550
        more = monitor.get_by_test_id("more-print-controls")
        assert more.get_attribute("aria-expanded") == "false"
        assert not monitor.locator(".speed-row").is_visible()
        more.click()
        assert monitor.locator(".speed-row").is_visible()
        assert more.get_attribute("aria-expanded") == "true"
        more.click()
        assert not monitor.locator(".speed-row").is_visible()
        assert "73.50 g" in bay.nth(1).get_by_test_id("layer-balance").inner_text()
        assert "30.00 g" in bay.nth(3).get_by_test_id("layer-balance").inner_text()
        assert monitor.locator(".print-controls").bounding_box()["y"] > monitor.locator(".material").bounding_box()["y"]
        report(C["task"])
        assert page.evaluate("window.alerts.filter(s=>s.includes('A4')).length") == 1
        report(855)
        bay.nth(3).get_by_text("Brak danych",exact=False).wait_for()
        assert "63.5 g" not in bay.nth(1).inner_text()
        assert page.get_by_test_id("layer-balance").count() == 0
        browser.close()


@pytest.mark.asyncio
async def test_cloud_profile_when_ftps_refuses_and_task_lacks_slot_grams(monkeypatch):
    from backend.services import cloud_plate
    from backend.printer_hub import PrinterHub
    session, state, slots = setup()
    session.ams_mapping = []
    session.ftps_failures = 1
    hub = PrinterHub()
    hub.state.update(state)
    hub._active_session = session
    hub._get_prefs = AsyncMock(return_value={"bambu_cloud_token":"test"})
    task = C["profileTask"]
    session.cloud_plan = read_plan(state,session,[task])
    key = session.profile_key = cloud_plate.identify(state,session,[task])
    assert key and slot_forecast.forecasts(session,state,slots,{})["rows"][1]["planned_g"] is None
    assert cloud_plate.identify(state,session,[dict(task,deviceId="other")]) is None
    assert cloud_plate.identify(state,session,[dict(task,amsDetailMapping=[{"ams":1,"weight":20}])]) is None
    assert cloud_plate.header_url(dict(C["profile"],profile_id=9),key) is None
    bad = {"index":2,"gcode":{"url":"https://model-file.bambulab.com.example.org/file"}}
    assert cloud_plate.header_url(dict(C["profile"],context={"plates":[bad]}),key) is None
    assert not cloud_plate.parse_header(C["header"],2,60,.4,72.25)
    assert not cloud_plate.parse_header(C["header"],2,61,.8,72.25)
    assert not cloud_plate.parse_header(C["header"],2,60,.8,100)
    calls = []
    def header(url):
        assert url.path == "/right"
        calls.append(url.path)
        return C["header"]
    monkeypatch.setattr(cloud_plate,"read_header",header)
    monkeypatch.setattr(cloud_plate.bambu_cloud,"is_cloud_rate_limited",lambda:(False,0))
    resp = SimpleNamespace(status_code=200,json=lambda: C["profile"])
    request = AsyncMock(return_value=resp)
    monkeypatch.setattr(cloud_plate.httpx.AsyncClient,"get",request)
    hub.state["lan_only"] = True
    await cloud_plate.recover(hub, session)
    request.assert_not_awaited()
    hub.state["lan_only"] = False
    await cloud_plate.recover(hub, session)
    request.assert_awaited_once()
    assert calls == ["/right"]
    row = slot_forecast.forecasts(session,state,slots,{"waste_multiplier_pct":"0"})["rows"][1]
    assert row["source"] == "profile" and row["after_g"] == 51.25
    assert not session.parsed_3mf and not session.studio_plan


@pytest.mark.parametrize("detail", [True, False])
def test_android_direct_cloud_without_pc(detail):
    pw = pytest.importorskip("playwright.sync_api")
    _, _, slots = setup()
    for sl in slots:
        sl.update(ams_type="ams_lite", spool_id=sl["spool"]["id"], title="A"+str(sl["slot_id"]+1))
        sl["spool"].update(brand="Lab",color_name="Blue Gray",rgba="8899AAFF",label_weight=1000)
    task = dict(C["profileTask"])
    if detail:
        task.update(weight=110, amsDetailMapping=[dict(ams=a,weight=g) for a,g in zip(C["mapping"],C["grams"])])
    bundle = dict(settings=dict(language="pl",notify_low_spool=True,waste_multiplier_pct=0,per_print_overhead_g=1.5),
        cloud=dict(token="simulation",uid="test",authenticated=True,region="global"),
        slots=slots,spools=[s["spool"] for s in slots],
        printer_config=dict(id=1,name="Test",serial_number=C["serial"],model="A1 mini",is_active=True,ams_type="ams_lite"))
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width":360,"height":700}, offline=True)
        page.add_init_script('''window.requests=[]; window.alerts=[];
          const task='''+json.dumps(task)+''', profile='''+json.dumps(C["profile"])+''', header='''+json.dumps(C["header"])+''';
          window.NativeBridge = {
            loadState: () => JSON.stringify('''+json.dumps(bundle)+'''),
            saveStateAsync: s => {window.name=s}, notifyUser: (title,body)=>window.alerts.push(body), startMqtt: () => {},
            httpRequestAsync: (id,method,url,body,auth)=>{
              window.requests.push({method,url,auth});
              const value = url.includes("/my/tasks") ? JSON.stringify({hits:[task]}) :
                url.includes("/profile/") ? JSON.stringify(profile) : method==="PLATE_HEADER" ? header : "{}";
              setTimeout(()=>window.__onNativeHttpAsync(id,200,value,""),0);
            }
          };''')
        page.goto((Path(__file__).parents[1] / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(6000)
        tid = page.get_by_test_id
        tid("choose-slot").first.wait_for()
        page.evaluate("""() => window.onNativeMqttMessage(JSON.stringify({print:{
            gcode_state:'RUNNING',task_id:'754',mc_percent:23,layer_num:15,total_layer_num:60,
            nozzle_diameter:"0.8",plate_idx:2,ams:{tray_now:'1'}}}))""")
        tid("mob-nav-settings").click()
        page.get_by_role("button",name="Synchronizuj chmurę",exact=True).click()
        tid("mob-nav-dashboard").click()
        bay = tid("bay-forecast")
        bay.nth(1).get_by_text("Bambu Cloud",exact=False).wait_for()
        assert ("63.5 g" if detail else "51.25 g") in bay.nth(1).inner_text()
        if detail:
            assert "20 g" in bay.nth(3).inner_text()
            assert not page.evaluate('window.requests.some(r=>r.method==="PLATE_HEADER")')
        else:
            assert page.evaluate('window.requests.filter(r=>r.method==="PLATE_HEADER")') == [
                dict(url="https://model-file.bambulab.com/right",method="PLATE_HEADER",auth="")]
        browser.close()


def precision_job():
    from backend.gcode_analysis import GcodeAnalysis

    session, state, slots = setup()
    session.ams_mapping = [3, 1]
    session.active_trays_seen.append((0, 3))
    session.parsed_3mf = Parsed3MF(nozzle_mm=.8, total_grams=90, total_layers=60, slots=[
        FilamentSlotEstimate(1, 40, filament_type="PLA"), FilamentSlotEstimate(2, 50, filament_type="PLA")])
    session.gcode = GcodeAnalysis(
        start_tool=1, total_layers=60, slicer_densities=[1.24, 1.10],
        mm_layer_tool={1: {1: 50}, 2: {0: 100}, 3: {1: 50}},
        obj_layer_tool={5: {2: {0: 25}}}, waste_layer_tool={2: {0: 10}},
        color_changes=[{"tool": 0, "layer": 2}, {"tool": 1, "layer": 3}])
    session.skipped_objects = {5: 1}
    slots[1]["spool"]["density_g_cm3"] = 1.21
    state.update(current_layer=3, progress_pct=45)
    return session, state, slots


def test_v2_tool_density_start_skip_flush_and_current_layer(monkeypatch):
    session, state, slots = precision_job()
    monkeypatch.setattr(core.hub, "_active_session", session)
    settings = {"waste_multiplier_pct":"0"}
    rows = slot_forecast.forecasts(session, state, slots, settings)["rows"]
    # T1 starts in A2, 50 x 1.10 + 1.50 startup + one 0.10 change.
    # T0 in A4 has 25% skipped and its one change already includes flush.
    assert [r["planned_g"] for r in rows] == [0, 56.6, 0, 30]
    for slot, used in [(1, 42.9), (3, 30)]:
        state["active_slot"]["slot_id"] = slot
        card = core._compute_active_print_filament(state, slots, [], settings=settings)
        assert card["estimated_total_g"] == rows[slot]["planned_g"]
        assert card["used_so_far_g"] == used


def test_v2_nonzero_project_slot_keeps_its_density_when_gcode_uses_t0():
    from backend.gcode_analysis import GcodeAnalysis

    session, state, slots = setup()
    session.ams_mapping = [-1, 1]
    session.parsed_3mf = Parsed3MF(nozzle_mm=.8, slots=[FilamentSlotEstimate(2, 50)], slot_density={2: 1.10})
    session.gcode = GcodeAnalysis(mm_layer_tool={1: {0: 100}})
    slots[1]["spool"]["density_g_cm3"] = 1.21
    rows = slot_forecast.forecasts(session, state, slots, {"waste_multiplier_pct":"0"})["rows"]
    assert rows[1]["planned_g"] == 56.5


def test_v2_same_tray_does_not_create_physical_ams_change(monkeypatch):
    session, state, slots = precision_job()
    session.ams_mapping = [1, 1]
    session.active_trays_seen = [(0, 1)]
    session.gcode.slicer_densities = [1.21, 1.10]
    session.gcode.waste_layer_tool.clear()
    monkeypatch.setattr(core.hub, "_active_session", session)
    settings = {"waste_multiplier_pct":"0"}
    rows = slot_forecast.forecasts(session, state, slots, settings)["rows"]
    assert rows[1]["planned_g"] == 86.5  # 30 + 55 + 1.5, no physical reel changes
    card = core._compute_active_print_filament(state, slots, [], settings=settings)
    assert card["estimated_total_g"] == 86.5


@pytest.mark.parametrize("nozzle", [.4, .8])
def test_v2_sliced_header_density_indices_and_starting_tool(tmp_path, nozzle):
    from backend.gcode_analysis import analyze_gcode_in_3mf
    from backend.services.plate_accounting import PlateAccounting

    path = tmp_path / "test.gcode.3mf"
    with ZipFile(path, "w") as archive:
        archive.writestr("Metadata/plate_1.gcode", f"""; HEADER_BLOCK_START
M83
T1
G1 E200 F300
M983 F1.0 A0.3
; CHANGE_LAYER
G1 X10 Y10 E50 F1200
T0
G1 X12 Y12 E40 F1200
; CONFIG_BLOCK_START
; nozzle_diameter = {nozzle}
; filament_density = ;1.1
; CONFIG_BLOCK_END
""")
    ga = analyze_gcode_in_3mf(path)
    assert ga and ga.start_tool == 1
    assert ga.resolve_slicer_density(0, fallback_slot_density=1.24) == (1.24, "3mf_project_settings")
    assert ga.resolve_slicer_density(1) == (1.1, "gcode_filament_density")
    session, state, slots = precision_job()
    session.gcode = ga
    session.parsed_3mf.nozzle_mm = nozzle
    session.parsed_3mf.slot_density = {1: 1.24}
    session.skipped_objects.clear()
    assert PlateAccounting(session.parsed_3mf, ga).startup_density() == 1.10
    rows = slot_forecast.forecasts(session, state, slots, {"waste_multiplier_pct":"0"})["rows"]
    # 200 mm of 1.75 mm filament at 1.10 g/cm³ = 0.529 g. Add M983 once.
    assert rows[1]["planned_g"] == 56.48
    assert rows[3]["planned_g"] == 40.1


def test_v2_without_gcode_counts_one_observed_swap_on_its_destination():
    session, state, slots = precision_job()
    session.gcode = None
    session.live_ams_swaps = 1
    session.tray_log = [(1, (0, 3)), (3, (0, 1))]
    session.skipped_objects.clear()
    rows = slot_forecast.forecasts(session, state, slots, {"waste_multiplier_pct":"0"})["rows"]
    assert rows[1]["planned_g"] == 50.1
    assert rows[3]["planned_g"] == 41.5


def test_layer_plan_keeps_start_and_swap_once_and_updates_after_skip():
    session, state, slots = precision_job()
    settings = {"waste_multiplier_pct":"0"}
    def rows():
        return slot_forecast.forecasts(session, state, slots, settings)["rows"]

    first = rows()
    assert first[1]["layer_usage"] == [[1, 1525, 2900], [3, 4285, 5660]]
    assert first[3]["layer_usage"] == [[2, 1500, 3000]]
    assert rows()[1]["layer_usage"] is first[1]["layer_usage"]
    session.skipped_objects.clear()
    assert rows()[3]["layer_usage"] == [[2, 2000, 4000]]
    session.assign_log.append((2, (0,1), 2))
    assert "layer_usage" not in rows()[1]
    session.total_layers += 1
    assert "layer_usage" not in rows()[3]


def test_pi_layer_plan_is_bounded_and_never_uses_cloud_or_manual_estimates():
    from backend.services.layer_forecast import MAX_POINTS
    session, state, slots = precision_job()
    session.total_layers = session.gcode.total_layers = MAX_POINTS + 2
    session.gcode.mm_layer_tool = {i: {1:1,0:1} for i in range(1,session.total_layers+1)}
    session.skipped_objects.clear()
    def check():
        rows = slot_forecast.forecasts(session,state,slots,{})["rows"]
        assert rows[1]["planned_g"] > 0
        assert all("layer_usage" not in row for row in rows)
    check()
    session.parsed_3mf = session.gcode = None
    session.forecast_grams = {(0,1):(2,123.45)}
    check()
    session.cloud_plan = read_plan(state,session,[dict(deviceId=C["serial"], id=C["task"], status=1, weight=90,
        amsDetailMapping=[dict(ams=1,weight=40),dict(ams=3,weight=50)])])
    check()
