"""A successful login or a command receipt is not a printer reading."""
import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest

from backend.main import app
from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator
from tests.test_printer_startup import CASE, profile, start_hub, wait_for

FRAMES = json.loads((Path(__file__).parent / "fixtures/mqtt_ams_telemetry.json").read_text())["report_recognition"]


@pytest.mark.asyncio
async def test_lan_waits_for_data_and_retains_time_across_failed_reconnect(tmp_path, monkeypatch):
    hub = await start_hub(tmp_path, monkeypatch)
    emu = BambuLanPrinterEmulator(serial_number=CASE["serial"], model=CASE["model"])
    emu.start()
    send = emu.publish_report
    try:
        monkeypatch.setattr(emu, "publish_report", lambda *args: emu.publish_frame(CASE["ack_only"]))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
            (await api.post("/api/printers", json=profile(emu))).raise_for_status()
            await wait_for(lambda: hub.state["broker_connected"])
            emu.publish_frame(CASE["version_only"])
            await wait_for(lambda: hub.state.get("firmware_version") == "01.00.00.00")
            assert not hub.state["printer_online"] and not hub.state["lan_connected"]
            assert hub.state["awaiting_report"] and not hub.state.get("last_report_ms")
            # Missing/invalid telemetry cannot cancel the request for a complete state.
            for frame in FRAMES["ignore"]:
                emu.publish_frame(frame)
            await wait_for(lambda: sum("pushing" in p for p in emu.received_commands) >= 2)
            assert not hub.state["printer_online"]
            start = int(time.time() * 1000)
            send({"nozzle_temper": 191.0})
            await wait_for(lambda: hub.state["nozzle_temp"] == 191.0)
            stamp = hub.state["last_report_ms"]
            assert stamp >= start and not hub.state["awaiting_report"]
            assert hub.state["printer_online"] and hub.state["lan_connected"]
            emu.disconnect_clients()
            await wait_for(lambda: not hub.state["broker_connected"])
            await wait_for(lambda: hub.state["broker_connected"])
            assert hub.state["awaiting_report"] and not hub.state["printer_online"]
            assert hub.state["last_report_ms"] == stamp
            emu.publish_frame(FRAMES["accept"][-1])
            await wait_for(lambda: hub.state["bed_temp"] == 24.5)
            assert hub.state["last_report_ms"] > stamp
            assert hub.state["printer_online"]
            await asyncio.sleep(.08)
            assert all(set(m) <= {"info", "pushing"} for m in emu.received_commands)
    finally:
        await hub.stop()
        emu.stop()


@pytest.mark.parametrize(("language", "waiting", "label"), [
    ("pl", "Czekam na dane", "Wiek odczytu"), ("en", "Waiting for data", "Report age"),
])
def test_offline_age_and_ack_only_after_wake(language, waiting, label):
    pw = pytest.importorskip("playwright.sync_api")
    entry = Path(__file__).resolve().parents[1] / "android/assets/www/index.html"
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 640}, offline=True)
        page.set_default_timeout(4500)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script('localStorage.spoolpilot_v10_snapshot = JSON.stringify({settings:{language:"'
                             + language + '"}})')
        page.goto(entry.as_uri())
        page.get_by_test_id("screen-dashboard").wait_for()
        page.evaluate("window.onNativeMqttStatus('broker_connected', 'LAN')")
        page.locator("main").get_by_text(waiting, exact=True).first.wait_for()
        clock = page.get_by_test_id("last-printer-report")

        def frame(data, ms):
            page.evaluate("([value,ms]) => window.onNativeMqttMessage('device/A/report', JSON.stringify(value),ms)",
                          [data, ms])

        now = page.evaluate("Date.now()")
        for data in FRAMES["ignore"]:
            frame(data, now)
        assert not clock.is_visible()
        frame({"print": {"gcode_state": "RUNNING", "mc_percent": 37}}, now - 135000)
        clock.wait_for()
        assert label in clock.inner_text() and "2 min" in clock.inner_text()
        assert not page.locator("main").get_by_text(waiting, exact=True).count()
        received = clock.get_attribute("datetime")
        page.evaluate("window.onNativeMqttStatus('disconnected')")
        page.evaluate("window.onNativeMqttStatus('broker_connected', 'LAN')")
        frame(CASE["ack_only"], now)
        page.locator("main").get_by_text(waiting, exact=True).first.wait_for()
        assert clock.get_attribute("datetime") == received
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        frame({"print": {"gcode_state": "IDLE", "bed_temper": 0}}, now)
        page.wait_for_function("previous => document.querySelector('[data-testid=last-printer-report]').dateTime !== previous",
                               arg=received)
        assert not errors
        browser.close()
