"""Only actual reports confirm a connection, even if a service responds over TLS."""
import asyncio
import json
from pathlib import Path

import pytest
import httpx

from backend import db
from backend.main import app
from backend.services import diagnostics
from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator
from tests.test_printer_startup import CASE, profile, start_hub, wait_for


@pytest.mark.asyncio
async def test_active_print_gets_read_only_probe_when_only_ping_survives(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "tests/fixtures/mqtt_ams_telemetry.json").read_text())
    hub = await start_hub(tmp_path, monkeypatch)
    emu = BambuLanPrinterEmulator(serial_number=CASE["serial"], model=CASE["model"])
    emu.start()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
            (await api.post("/api/printers", json=profile(emu))).raise_for_status()
            await wait_for(lambda: hub.state["printer_online"])
            emu.state.update(data["busy_partial_report"]["print"])
            emu.publish_report()
            await wait_for(lambda: hub.state["progress_pct"] == 72)
            assert hub.state["gcode_state"] == "RUNNING"
            baseline = len(emu.received_commands)
            # The broker still responds to PING, but no progress is published.
            emu.state.update(mc_percent=74)
            await wait_for(lambda: hub.state["progress_pct"] == 74, seconds=17)
            assert hub.state["gcode_state"] == "RUNNING"
            commands = emu.received_commands[baseline:]
            assert any(row.get("pushing", {}).get("command") == "pushall" for row in commands)
            assert not any("print" in row for row in commands)
    finally:
        await hub.stop()
        emu.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "pl"])
async def test_probes_use_saved_port_and_distinguish_mqtt_from_reports(tmp_path, monkeypatch, language):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    await db.init_db()
    conn = await db.get_db()
    try:
        await conn.execute("UPDATE printers SET is_active = 0")
        await conn.execute("INSERT INTO printers (name,ip_address,access_code,serial_number) "
                           "VALUES ('Lab','127.0.0.1:18883','local-secret','0123456789ABCDEF')")
        await db.set_setting(conn, "bambu_cloud_email", "private@example.invalid")
        await db.set_setting(conn, "bambu_cloud_token", "private-token")
        await conn.commit()
    finally:
        await conn.close()
    calls = []

    async def probe(host, port, **kwargs):
        calls.append((host, port))
        await asyncio.sleep(.01)
        assert len(calls) == 3 and kwargs["use_tls"]
        return port != 990, 37, "unexpected debug text"

    monkeypatch.setattr(diagnostics, "_probe_tcp", probe)
    status = {"awaiting_report": True, "broker_connected": True, "cloud_mqtt_connected": True,
              "lan_connected": True, "online": True, "printer_online": False}
    report = await diagnostics.run_connection_diagnostic(status, "20.0.7", language)
    assert ("127.0.0.1", 18883) in calls
    assert ("127.0.0.1", 990) in calls
    assert not any(term in json.dumps(report) for term in
                   ["local-secret", "private@", "private-token", "0123456789ABCDEF", "unexpected debug"])
    steps = {s["id"]: s for s in report["steps"]}
    assert steps["lan_mqtt"]["status"] == "ok" and steps["lan_ftps"]["status"] == "warn"
    assert steps["hub_live"]["status"] == "warn"
    assert ("Czekam" if language == "pl" else "Waiting") in steps["hub_live"]["detail"]
    assert not report["ok"]
    calls.clear()
    report = await diagnostics.run_connection_diagnostic({"printer_online": True}, "20.0.7", language)
    assert next(s for s in report["steps"] if s["id"] == "hub_live")["status"] == "ok"


@pytest.mark.parametrize("lang,waiting,reading", [("pl", "Czekam", "Dane drukarki"), ("en", "Waiting", "Receiving")])
def test_phone_recheck_in_standalone_without_server(tmp_path, lang, waiting, reading):
    pw = pytest.importorskip("playwright.sync_api")
    entry = Path(__file__).resolve().parents[1] / "android/assets/www/index.html"
    printer = dict(id=14, name="Lab", serial_number="TEST123456789", ip_address="192.0.2.1",
                   connection_mode="lan", access_code="test-only", model="P1S")
    snapshot = dict(printer_config=printer, printer=printer, printers_list=[printer], settings={"language": lang})
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 640}, offline=True)
        page.add_init_script('''window.tries = 0; window.NativeBridge = {
          loadState: () => JSON.stringify(''' + json.dumps(snapshot) + '''),
          saveStateAsync: () => {}, getNetworkMode: () => 'offline', startMqtt: () => {},
          refreshPrinterStatus: () => {window.tries++; return true;}
        };''')
        page.goto(entry.as_uri())
        page.set_default_timeout(5000)
        tid = page.get_by_test_id
        tid("mob-nav-settings").click()
        tid("btn-printer-retry").click()
        assert page.evaluate("window.tries") == 1
        page.evaluate("window.onNativeMqttStatus('broker_connected','LAN')")
        tid("btn-connection-diagnostic").click()
        pw.expect(tid("diag-step-mqtt")).to_contain_text(waiting)
        assert "test-only" not in tid("modal-connection-diagnostic").inner_text()
        page.evaluate("""window.onNativeMqttMessage('device/TEST123456789/report',
            JSON.stringify({print:{gcode_state:"RUNNING",mc_percent:23}}),Date.now())""")
        tid("diag-check-again").click()
        pw.expect(tid("diag-step-mqtt")).to_contain_text(reading)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()
