"""Launch the APK's actual static entry point without the development server."""
from pathlib import Path

import pytest


@pytest.mark.parametrize("width", [360, 412])
def test_cold_launch_and_reload_without_network(width):
    playwright = pytest.importorskip("playwright.sync_api")
    entry = Path(__file__).resolve().parents[1] / "android/assets/www/index.html"
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 800}, offline=True)
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(entry.as_uri())
        page.get_by_test_id("screen-dashboard").wait_for()
        page.evaluate("""window.onNativeMqttMessage(JSON.stringify({print: {
          gcode_state: 'RUNNING', mc_percent: 42, subtask_name: 'Offline_Job', layer_num: 4, total_layer_num: 10
        }}))""")
        page.get_by_text("Offline_Job", exact=False).first.wait_for()
        for tab in ("spools", "history", "gcode", "settings", "dashboard"):
            page.get_by_test_id("mob-nav-" + tab).click()
            page.get_by_test_id("gcode-offline-card" if tab == "gcode" else "screen-" + tab).wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), tab
        page.reload()
        page.get_by_test_id("screen-dashboard").wait_for()
        assert not errors
        browser.close()


@pytest.mark.parametrize("width", [360, 412, 1280])
def test_complete_offline_directory_and_calculator(width):
    playwright = pytest.importorskip("playwright.sync_api")
    entry = Path(__file__).resolve().parents[1] / "android/assets/www/index.html"
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 800}, offline=True)
        page.set_default_timeout(6000)
        page.goto(entry.as_uri())
        page.get_by_test_id("mob-nav-spools" if width < 1000 else "nav-spools").click()
        page.get_by_test_id("spools-sub-catalog").click()
        colors = page.get_by_test_id("catalog-color-swatch")
        colors.last.wait_for()
        assert colors.count() >= 593
        colors.last.click()
        page.get_by_test_id("catalog-add").wait_for()
        page.get_by_test_id("catalog-search-input").fill("#111827")
        assert 0 < colors.count() < 593
        page.get_by_test_id("catalog-tares").click()
        rows = page.get_by_test_id("catalog-tare-row")
        assert rows.count() >= 14
        rows.filter(has_text="Reusable ABS").click()
        for gross, expected in (("782.5", "532.5 g"), ("250", "0 g"), ("249", "Below tare weight")):
            page.get_by_test_id("tare-gross").fill(gross)
            assert page.get_by_test_id("tare-net").inner_text() == expected
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        browser.close()


def test_retain_ams_plan_for_same_job_only():
    playwright = pytest.importorskip("playwright.sync_api")
    entry = Path(__file__).resolve().parents[1] / "android/assets/www/index.html"
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844}, offline=True)
        page.set_default_timeout(5000)
        page.goto(entry.as_uri())
        page.get_by_test_id("screen-dashboard").wait_for()
        page.evaluate("""() => {
          const spool = {id: 1, brand: 'Lab', material: 'PLA', rgba: 'AABBCCFF', color_name: 'Gray',
            label_weight: 1000, weight_used: 100, remaining_g: 900};
          const printer = {gcode_state: 'RUNNING', subtask_name: 'Gears', current_layer: 3,
            total_layers: 10, remaining_minutes: 15, active_tray: 0};
          const plan = {total_min: 30, minutes: 2, layer: 4, slicer_rem_cur: 24,
            start: {filament: 1, ams_id: 0, slot_id: 0}, schedule: [
            {filament: 2, layer: 4, remaining_min: 21, ams_id: 0, slot_id: 1, slot_label: 'A2'},
            {filament: 1, layer: 6, remaining_min: 15, ams_id: 0, slot_id: 0, slot_label: 'A1'}]};
          localStorage.setItem("spoolpilot_v10_snapshot", JSON.stringify({snapshot_saved_ms: Date.now()+1000, spools: [spool],
            slots: [{title:'A1', ams_id: 0, slot_id: 0, spool_id: 1, spool}],
            dashboard:{printer, printer_config: {serial_number:'P1',name:'Lab'}},
            active_print_filament: {spool_id: 1, next_color_change: plan}}));
        }""")
        page.reload()
        bar = page.get_by_test_id("color-change-timeline")
        bar.wait_for()
        def send(serial, **frame):
            page.evaluate("([s, print]) => window.onNativeMqttMessage('device/'+s+'/report', JSON.stringify({print}))",
                          [serial, frame])
        send("P2", gcode_state="FAILED")
        send("P1", layer_num=5, mc_remaining_time=11, mc_percent=50)
        page.get_by_text("50%", exact=True).first.wait_for()
        assert bar.is_visible() and "A1" in bar.inner_text()
        page.evaluate("window.onNativeMqttStatus('printer_offline')")
        page.get_by_role("button", name="Pause", exact=True).wait_for()
        assert page.get_by_role("button", name="Pause", exact=True).is_disabled()
        assert not page.get_by_test_id("color-eta").is_visible()
        send("P1", gcode_state="FINISH")
        bar.wait_for(state="hidden")
        send("P1", gcode_state="RUNNING", subtask_name="New")
        page.get_by_text("New", exact=True).wait_for()
        assert not bar.is_visible()
        browser.close()


@pytest.mark.parametrize("result,expected", [("native","Wydruk zakończony"),(2,"Wydruk zakończony"),(3,"Wydruk przerwany"),(None,"Brak potwierdzenia")])
def test_power_lost_at_last_layer(result, expected):
    import json
    playwright = pytest.importorskip("playwright.sync_api")
    entry = Path(__file__).resolve().parents[1] / "android/assets/www/index.html"
    frame = json.loads((Path(__file__).parent / "fixtures/mqtt_ams_telemetry.json").read_text())["lost_finish"]
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width":360,"height":740}, offline=True)
        page.set_default_timeout(5000)
        page.add_init_script("""window.frame=""" + json.dumps(frame) + """;
            window.old = Date.now()-11*3600000;
            window.result=""" + json.dumps(result) + """;
            window.NativeBridge = {
              loadState:()=>window.name || JSON.stringify({settings:{language:"pl",cloud_sync_enabled:true},
                cloud:{token:"simulation",uid:"test",authenticated:true},
                printer_config:{id:1,serial_number:"A1",is_active:true,ams_type:"ams_lite"},
                dashboard:{printer:{online:true,gcode_state:"RUNNING",last_report_ms:window.old,task_id:"754",
                  subtask_name:window.frame.subtask_name,progress_pct:93,remaining_minutes:5,
                  current_layer:204,total_layers:204,nozzle_temp:57,bed_temp:48,nozzle_target:0,bed_target:0}},
                spools:[{id:1,material:"PLA",label_weight:1000,weight_used:100,remaining_g:900}]}),
              lastPrintResult:()=>window.result==="native"? JSON.stringify({
                serial:"A1",task:"754",state:"FINISH",received:Date.now()-3500}):"",
              saveState:s=>{window.name=s;return true},
              saveStateAsync:s=>{window.name=s},startMqtt:()=>{},
              httpRequestAsync:(id,method,url)=>{
                const task = {id:754,deviceId:"A1",status:window.result};
                setTimeout(()=>window.__onNativeHttpAsync(id,200,JSON.stringify({hits:typeof window.result==="number"?[task]:[]}),""),10);
              }
            };""")
        page.goto(entry.as_uri())
        card = page.get_by_test_id("offline-result")
        card.filter(has_text=expected).wait_for()
        page.evaluate("window.onNativeMqttMessage('device/A1/report',JSON.stringify({print:window.frame}),window.old)")
        card.filter(has_text=expected).wait_for()
        assert not page.get_by_test_id("time-left").is_visible()
        assert not page.get_by_role("progressbar").count()
        if result is None:
            assert "204/204" in card.inner_text()
        else:
            page.wait_for_function("window.name && JSON.parse(window.name).dashboard.printer.remaining_minutes===0")
            assert page.evaluate("JSON.parse(window.name).spools[0].weight_used") == 100
            page.reload()
            card.filter(has_text=expected).wait_for()
        page.evaluate("""window.onNativeMqttMessage('device/A1/report',JSON.stringify({print:{
          gcode_state:"RUNNING",task_id:"755",subtask_name:"Kolejny",mc_percent:2,mc_remaining_time:52
        }}),Date.now())""")
        page.get_by_text("Kolejny",exact=True).wait_for()
        assert not card.is_visible()
        assert "52 min" in page.get_by_test_id("time-left").inner_text()
        browser.close()
