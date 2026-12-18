"""Both branches: a real server process, SQLite and loopback TLS printer. No physical devices."""
import os
import time
from pathlib import Path

import httpx
import pytest

from tests._cdp_browser import IsolatedSpoolPilotServer
from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator

ALPHA = (Path(__file__).resolve().parents[1] / "backend/routers/lan.py").is_file()


def eventually(check, timeout=14):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if check():
            return
        time.sleep(0.15)
    assert check()


@pytest.fixture(scope="module")
def machine(tmp_path_factory):
    model = os.getenv("SPOOLPILOT_SIM_MODEL", "P1S")
    prefix = {"P1S": "01P", "A1 Mini": "030", "A1": "039"}[model]
    emu = BambuLanPrinterEmulator(model=model, serial_number=prefix + "00A123456789")
    emu.start()
    try:
        root = tmp_path_factory.mktemp("printer_lifecycle")
        env = {"SPOOLPILOT_FTPS_PORT": str(emu.ftps_port), "SPOOLPILOT_FAST_FTPS_FETCH": "1"}
        with IsolatedSpoolPilotServer(root, extra_env=env) as srv:
            with httpx.Client(base_url=srv.base_url, timeout=25, trust_env=False) as api:
                cfg = dict(name="Lab", model=model, driver_type="bambu", serial_number=emu.serial_number,
                           ip_address=emu.ip_with_mqtt_port if ALPHA else "127.0.0.1",
                           port=emu.mqtt_port, access_code=emu.access_code, ams_type="ams_lite" if model.startswith("A1") else "ams_std", ams_count=1)
                assert api.get("/").status_code == 200
                resp = api.post("/api/printers", json=cfg)
                assert resp.is_success, resp.text
                eventually(lambda: api.get("/api/dashboard").json()["printer"].get("lan_connected"))
                yield api, emu, cfg, srv
    finally:
        emu.stop()


def test_explicit_lan_probe_uses_entered_code_while_online(machine):
    api, emu, cfg, _ = machine
    path = "/api/printers/test-connection"
    assert api.post(path, json=cfg).json()["ok"]
    # A cached successful session must not validate an edited connection.
    bad = api.post(path, json={**cfg, "access_code": "00000000"})
    assert bad.json()["ok"] is False
    assert api.get("/api/dashboard").json()["printer"]["lan_connected"]


def test_controls_and_read_only_mode(machine):
    api, emu, _, _ = machine
    for on in (False, True):
        assert api.post("/api/printer/light", json={"on": on}).is_success
        eventually(lambda: emu.state["lights_report"][0]["mode"] == ("on" if on else "off"))
    for level in (1, 3, 4, 2):
        assert api.post("/api/printer/speed", json={"level": level}).is_success
        eventually(lambda: emu.state["spd_lvl"] == level)
    try:
        assert api.post("/api/printer/mqtt-cloud-safe", json={"mode": "on"}).is_success
        assert api.post("/api/printer/speed", json={"level": 4}).status_code == 409
        assert api.post("/api/printer/action", json={"action": "stop"}).status_code == 409
        assert emu.state["spd_lvl"] == 2
    finally:
        assert api.post("/api/printer/mqtt-cloud-safe", json={"mode": "auto"}).is_success
    assert api.post("/api/ams/rfid-settings", json={"tray_read_option": False}).json()["ok"]
    eventually(lambda: not emu.state["ams"]["tray_read_option"])
    assert api.post("/api/ams/rfid-settings", json={"tray_read_option": True}).json()["ok"]
    eventually(lambda: emu.state["ams"]["tray_read_option"])
    for startup in (False, True):
        assert api.post("/api/ams/rfid-settings", json={"startup_read_option": startup}).json()["ok"]
        eventually(lambda: emu.state["ams"].get("startup_read_option") is startup)
    for arm in (True, False):
        assert api.post("/api/printer/bed-cooldown-watch", json={"arm": arm, "active_fan": False}).is_success
    for auto in (False, True):
        opts = {"auto_switch_filament": auto, "auto_recovery": auto}
        assert api.post("/api/lan/ams/print-options", json=opts).raise_for_status().json()["ok"]
        eventually(lambda: emu.state["auto_switch_filament"] is auto)
    emu.state["print_error"] = 1
    assert api.post("/api/lan/control/clear-error").raise_for_status().json()["ok"]
    eventually(lambda: any(p.get("print", {}).get("command") == "clean_print_error" for p in emu.received_commands))
    eventually(lambda: emu.state["print_error"] == 0)


def test_telemetry_reconnect_and_cancellation(machine):
    api, emu, _, _ = machine
    def live():
        return api.get("/api/dashboard").json()["printer"]

    emu.state.update(subtask_name="DualColor_Gears", gcode_file="Metadata/plate_1.gcode", total_layer_num=10)
    emu.simulate_print_progress(percent=24, layer=3, remaining_min=15, tray_now="0")
    eventually(lambda: live()["progress_pct"] == 24)
    assert live()["current_layer"] == 3 and live()["total_layers"] == 10
    assert live()["remaining_minutes"] == 15
    assert api.post("/api/printer/action", json={"action": "pause"}).is_success
    eventually(lambda: live()["gcode_state"] == "PAUSE")
    assert api.post("/api/printer/action", json={"action": "resume"}).is_success
    eventually(lambda: live()["gcode_state"] == "RUNNING")
    assert api.post("/api/printer/reconnect", json={}).is_success
    emu.simulate_print_progress(percent=59, layer=6, remaining_min=9, tray_now="1")
    eventually(lambda: live().get("lan_connected") and live()["progress_pct"] == 59, timeout=25)
    emu.disconnect_clients()
    emu.simulate_print_progress(percent=72, layer=7, remaining_min=5, tray_now="1")
    eventually(lambda: live().get("lan_connected") and live()["progress_pct"] == 72, timeout=40)
    assert api.post("/api/printer/action", json={"action": "stop"}).is_success
    eventually(lambda: emu.state["gcode_state"] == "FAILED" and live()["gcode_state"] == "FAILED")
    def history():
        data = api.get("/api/prints").json()
        return data if isinstance(data, list) else data.get("prints", data.get("items", []))
    eventually(lambda: any(p["status"] in ("failed", "cancelled") for p in history()), timeout=30)
    assert len(history()) == 1
    assert api.post("/api/printer/clear-plate", json={"washed_pei": True}).is_success


def test_restart_persists_fleet_and_reports(machine):
    api, emu, cfg, srv = machine
    srv.stop()
    emu.state.update(gcode_state="IDLE", mc_percent=0, layer_num=0)
    srv.start(reuse_port=True)
    eventually(lambda: api.get("/api/dashboard").json()["printer"].get("lan_connected"), timeout=24)
    dash = api.get("/api/dashboard").json()
    assert dash["printer_config"]["serial_number"] == cfg["serial_number"]
    assert len(dash["printers_list"]) == 1
    assert api.get("/api/mobile/bundle").is_success


def test_ams_controls_and_sdcard_job(machine):
    api, emu, _, _ = machine

    def send(path, **body):
        result = api.post("/api/lan/" + path, json=body)
        assert result.is_success, result.text
        assert result.json()["ok"]

    def received(cmd, **fields):
        return any(all(msg.get("print", {}).get(k) == v for k, v in dict(command=cmd, **fields).items())
                   for msg in emu.received_commands)

    send("ams/filament-action", action="load", ams_id=0, slot_id=1, target_temp_c=220)
    eventually(lambda: emu.state["ams"]["tray_now"] == "1")
    for action in ("pause", "resume", "reset"):
        send("ams/filament-action", action=action)
        eventually(lambda: received("ams_control", param=action))
    send("ams/filament-action", action="unload")
    eventually(lambda: emu.state["ams"]["tray_now"] == "255")
    for auto in (False, True):
        send("ams/print-options", auto_switch_filament=auto)
        eventually(lambda: received("print_option", auto_switch_filament=auto))
    send("control/clear-error")
    eventually(lambda: received("clean_print_error"))
    send("control/gcode", gcode="M105")
    eventually(lambda: received("gcode_line"))
    name = "lab_copy.gcode.3mf"
    content = emu.default_3mf_path.read_bytes()
    result = api.post("/api/lan/sdcard/upload-and-print", data={"start_print": "false"},
                      files={"file": (name, content, "application/octet-stream")})
    assert result.is_success, result.text
    assert result.json()["started"] is False
    copy = emu.sd_dir / "cache" / name
    assert copy.read_bytes() == content
    path = "/cache/" + name
    send("sdcard/print", remote_path=path)
    eventually(lambda: api.get("/api/dashboard").json()["printer"]["gcode_state"] == "RUNNING")
    assert api.post("/api/lan/sdcard/print", json={"remote_path": path}).status_code == 409
    assert api.post("/api/lan/ams/filament-action", json={"action": "load"}).status_code == 409
    emu.simulate_print_progress(percent=85, layer=9, remaining_min=2, tray_now="1")
    emu.simulate_print_finish(bed_temp_c=52.0)

    def completed():
        data = api.get("/api/prints").json()
        rows = data if isinstance(data, list) else data.get("prints") or data.get("items") or []
        return sum(p["status"] == "completed" for p in rows) == 1

    eventually(completed, timeout=30)
    assert api.delete("/api/lan/sdcard/files", params={"path": path}).is_success
    assert not copy.exists() and emu.default_3mf_path.read_bytes() == content


def test_real_phone_ui_to_printer_and_pc(machine):
    """Two frontends, one backend, real MQTT transport, simulated printer."""
    from urllib.parse import parse_qs, urlencode, urlsplit
    from tests._cdp_browser import AndroidStaticServer, android_bridge_init_script

    playwright = pytest.importorskip("playwright.sync_api")
    api, emu, _, srv = machine
    pair = api.get("/api/mobile/pair-info").json()["pair_url"]
    token = parse_qs(urlsplit(pair).query)["t"][0]
    emu.state.update(subtask_name="Lab_Speed", spd_lvl=2, total_layer_num=10)
    emu.simulate_print_progress(percent=32, layer=3, remaining_min=12, tray_now="0")
    eventually(lambda: api.get("/api/dashboard").json()["printer"]["progress_pct"] == 32)
    try:
        with AndroidStaticServer() as mobile, playwright.sync_playwright() as pw:
            browser = pw.chromium.launch()
            pc = browser.new_page(viewport={"width": 1366, "height": 768})
            phone = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
            errors = []
            for page in [pc, phone]:
                page.set_default_timeout(12000)
                page.on("pageerror", lambda e: errors.append(str(e)))
            pc.goto(srv.base_url)
            if not ALPHA:
                phone.add_init_script(android_bridge_init_script("en", srv.base_url, mobile.base_url, pair_token=token))
            phone.goto(mobile.index_url)
            if ALPHA:
                phone.wait_for_function("typeof window.onNativeQrScanned === 'function'")
                phone.evaluate("uri => window.onNativeQrScanned(uri)",
                               "spoolpilot://pair?" + urlencode({"lan": srv.base_url, "t": token}))
                phone.get_by_text("Lab_Speed", exact=True).first.wait_for()
                phone.get_by_test_id("more-print-controls").click()
                phone.get_by_role("button", name="Sport", exact=True).click()
            else:
                phone.evaluate("""async () => {
                  store.lan_base_url = localStorage.getItem('bs_server_url');
                  await pullBundleFromPc();
                  await pollPcExtras();
                }""")
                phone.locator("#mob-live-speed").select_option("3")
                phone.locator("#mob-live-speed").blur()
            eventually(lambda: emu.state["spd_lvl"] == 3)
            eventually(lambda: api.get("/api/dashboard").json()["printer"]["speed_level"] == 3)

            def visible_speed(page, level):
                if ALPHA:
                    name = {3: "Sport", 1: "Silent"}[level]
                    page.wait_for_function("""name => Array.from(document.querySelectorAll('button'))
                        .some(b => b.innerText.trim() === name && b.classList.contains('bg-bambu-500'))""", arg=name)
                else:
                    selector = "#sel-live-speed" if page == pc else "#mob-live-speed"
                    page.wait_for_function("arg => document.querySelector(arg.sel)?.value === arg.value",
                                           arg={"sel": selector, "value": str(level)})

            visible_speed(pc, 3)
            emu.state["spd_lvl"] = 1
            emu.publish_report()
            visible_speed(pc, 1)
            if not ALPHA:
                phone.evaluate("pollPcExtras()")
            visible_speed(phone, 1)
            assert not errors
            browser.close()
    finally:
        emu.simulate_print_finish(bed_temp_c=45.0)


def test_clear_lan_refuses_stale_printer_id(machine):
    api, _, cfg, _ = machine
    active = api.get("/api/mobile/bundle").json()["printer"]
    path = f"/api/printers/{active['id']}"
    assert api.patch(path, json={"clear_lan": True, "expected_serial": "different"}).status_code == 409
    assert api.get("/api/mobile/bundle").json()["printer"]["ip_address"] == cfg["ip_address"]
