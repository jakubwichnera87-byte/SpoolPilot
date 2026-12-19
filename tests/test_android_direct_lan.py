"""No PC server or Cloud. WebView UI <-> JVM MQTT helper <-> loopback TLS printer."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator

ROOT = Path(__file__).resolve().parents[1]


def test_android_direct_lan_no_pc(tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    sdk = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or "/missing")
    jars = sorted(sdk.glob("platforms/android-*/android.jar"))
    if not jars or not shutil.which("javac"):
        pytest.skip("Set ANDROID_HOME and install a JDK to run the JVM MQTT integration test")
    src = ROOT / "android/src/app/bambuspool"
    subprocess.run(["javac", "--release", "11", "-encoding", "UTF-8", "-cp", str(jars[-1]), "-d", str(tmp_path),
                    src / "MqttHelper.java", src / "PrinterMqtt.java", ROOT / "tests/simulators/StandaloneMqttProbe.java"],
                   check=True, timeout=30)
    printer = BambuLanPrinterEmulator(serial_number="01P00A123456789", model="P1S")
    printer.start()
    processes = []

    def connect(code):
        proc = subprocess.Popen(["java", "-cp", os.pathsep.join([str(tmp_path), str(jars[-1])]),
                                 "app.bambuspool.StandaloneMqttProbe", printer.ip_with_mqtt_port, printer.serial_number],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        processes.append(proc)
        proc.stdin.write(code + "\n")
        proc.stdin.flush()
        return proc, proc.stdout.readline().strip()

    try:
        assert connect("invalid")[1] == "5"
        printer.state.update(subtask_name="NoPC", total_layer_num=20)
        printer.simulate_print_progress(percent=30, layer=6, remaining_min=15)
        with pw.sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, offline=True)
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            cfg = dict(id=1, name="LAN", serial_number=printer.serial_number, ip_address=printer.ip_with_mqtt_port,
                       access_code=printer.access_code, is_active=True, model="P1S")
            snapshot = dict(printer_config=cfg, printer=cfg, printers_list=[cfg], spools=[], prints=[])
            page.add_init_script("""
                localStorage.setItem("spoolpilot_v10_pairing", JSON.stringify({connectionMode:"standalone"}));
                window.NativeBridge = {
                    loadState: () => JSON.stringify(%s),
                    startMqtt: (...args) => {window.startArgs = args;},
                    sendMqttCommand: (sn,payload) => { window.sent = [sn,payload]; return true; }
                };
            """ % json.dumps(snapshot))
            page.goto((ROOT / "android/assets/www/index.html").as_uri())

            def attach():
                page.wait_for_function("!!window.startArgs")
                host, port, user, code, serial, mode = page.evaluate("window.startArgs")
                assert (host, port, user, serial, mode) == ("127.0.0.1", printer.mqtt_port, "bblp", printer.serial_number, "lan")
                proc, rc = connect(code)
                assert rc == "0"
                page.evaluate("window.onNativeMqttStatus('connected', 'Home Wi-Fi (LAN)')")
                return proc

            def receive(state, pct, button=None):
                outbound = ""
                if button:
                    page.get_by_role("button", name=button, exact=True).click()
                    serial, outbound = page.evaluate("window.sent")
                    assert serial == printer.serial_number
                for _ in range(8):
                    client.stdin.write(outbound + "\n")
                    client.stdin.flush()
                    outbound = ""
                    topic, payload = client.stdout.readline().strip().split("\t", 1)
                    page.evaluate("args => window.onNativeMqttMessage(...args)", [topic, payload])
                    pr = json.loads(payload)["print"]
                    if pr["gcode_state"] == state and pr["mc_percent"] == pct:
                        return
                pytest.fail("No matching printer state")

            client = attach()
            receive("RUNNING", 30)
            page.get_by_text("30%", exact=True).first.wait_for()
            page.locator("header").get_by_text("Direct LAN", exact=True).wait_for()
            receive("PAUSE", 30, "Pause")
            receive("RUNNING", 30, "Resume")
            printer.disconnect_clients()
            page.evaluate("window.onNativeMqttStatus('disconnected')")
            assert page.get_by_role("button", name="Pause", exact=True).is_disabled()
            printer.simulate_print_progress(percent=75, layer=15, remaining_min=5, tray_now="1")
            page.reload()
            client = attach()
            receive("RUNNING", 75)
            page.get_by_text("75%", exact=True).first.wait_for()
            printer.simulate_print_finish()
            receive("FINISH", 100)
            page.get_by_text("100%", exact=True).first.wait_for()
            assert not page.get_by_role("button", name="Pause", exact=True).is_visible()
            page.locator(".job-state").filter(has_text="Print Finished").wait_for()
            page.evaluate("window.onNativeMqttStatus('disconnected')")
            card = page.get_by_test_id("offline-result")
            card.filter(has_text="Print Finished").wait_for()
            assert "100%" in card.inner_text()
            assert not page.get_by_test_id("time-left").is_visible()
            assert not errors
            browser.close()
    finally:
        for proc in processes:
            proc.stdin.close()
            proc.wait(timeout=8)
        printer.stop()
