"""Live Headless Chromium CDP E2E UI Test with Real Bambu LAN/AMS/FTPS Hardware Emulator.

Zero `import *`. Boots:
1. `BambuLanPrinterEmulator` (real TLS MQTT v3.1.1 + Implicit TLS FTPS + 4-slot AMS + multi-object `.gcode.3mf`)
2. Real SpoolPilot FastAPI + `uvicorn` server + `PrinterHub`
3. Real Headless Chromium via CDP testing:
   - PC / Paired UI (`http://127.0.0.1:<port>/`): LAN-Only auto-unlock (`[data-testid="lan-pro-panel"]`),
     all 4 Pro subtabs (`AMS Pro`, `Control`, `SD Card` FTPS browse + confirmed print start, `Skip Objects`
     live mid-print object skip), `ColorTimelineBar`, Deep Analytics (`[data-testid="analytics-deep-panel"]`),
     G-code Wizard, and `<RemoteClientCard />` (`[data-testid="remote-client-card"]`).
   - Standalone Offline Android Non-ESM Singlefile (`file:///.../android/assets/www/index.html`) with
     pre-mount `window.NativeBridge` + live `onNativeMqttMessage` telemetry + offline Deep Analytics.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import pytest

from scripts.e2e_native_cdp import NativeCdpSession, _discover_page_ws
from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator

REPO_ROOT = Path(__file__).resolve().parent.parent


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _find_chromium_binary() -> str | None:
    for cand in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(cand)
        if found:
            return found
    return None


def _http_post_json(url: str, body: dict[str, Any]) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8")
    req = Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(req, timeout=8.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _wait_http_ready(base_url: str, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urlopen(f"{base_url}/api/health", timeout=1.5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"SpoolPilot server at {base_url} did not become ready in {timeout_s}s")


async def _eval_js(cdp: NativeCdpSession, expr: str) -> Any:
    res = await cdp.send(
        "Runtime.evaluate",
        {"expression": expr, "returnByValue": True, "awaitPromise": True},
    )
    if "exceptionDetails" in res:
        raise AssertionError(f"JS evaluation threw exception: {res['exceptionDetails']}")
    return (res.get("result") or {}).get("value")


async def _wait_selector(cdp: NativeCdpSession, selector: str, timeout_s: float = 10.0) -> bool:
    js_sel = json.dumps(selector)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        found = await _eval_js(cdp, f"Boolean(document.querySelector({js_sel}))")
        if found:
            return True
        await asyncio.sleep(0.15)
    return False


async def _click_selector(cdp: NativeCdpSession, selector: str, timeout_s: float = 10.0) -> None:
    ok = await _wait_selector(cdp, selector, timeout_s=timeout_s)
    assert ok, f"Timed out waiting for selector {selector}"
    js_sel = json.dumps(selector)
    clicked = await _eval_js(
        cdp,
        f"""(() => {{
            const el = document.querySelector({js_sel});
            if (!el) return false;
            el.scrollIntoView({{ block: 'center', inline: 'center' }});
            el.click();
            return true;
        }})()""",
    )
    assert clicked is True, f"Failed to click selector {selector}"


@pytest.mark.asyncio
async def test_live_chromium_cdp_lan_pro_analytics_remote_and_offline_android(tmp_path: Path, android_bundle_url: str) -> None:
    chrome_bin = _find_chromium_binary()
    if not chrome_bin:
        pytest.skip("Chromium binary not installed on this runner")

    pc_dist = REPO_ROOT / "frontend" / "dist" / "index.html"
    android_html = REPO_ROOT / "android" / "assets" / "www" / "index.html"
    assert pc_dist.is_file(), "frontend/dist/index.html missing — run npm run build:all first"
    assert android_html.is_file(), "android/assets/www/index.html missing — run npm run build:all first"

    emu = BambuLanPrinterEmulator(
        serial_number="0309CA471800745",
        access_code="87654321",
        model="A1 Mini",
    )
    emu.start()

    srv_port = _find_free_port()
    cdp_port = _find_free_port()
    data_dir = tmp_path / "live_cdp_data"
    chrome_profile = tmp_path / "chrome_profile"
    data_dir.mkdir(parents=True, exist_ok=True)
    chrome_profile.mkdir(parents=True, exist_ok=True)

    srv_env = os.environ.copy()
    srv_env["PYTHONPATH"] = str(REPO_ROOT)
    srv_env["SPOOLPILOT_DATA_DIR"] = str(data_dir)
    srv_env["SPOOLPILOT_FTPS_PORT"] = str(emu.ftps_port)
    srv_env["SPOOLPILOT_FAST_FTPS_FETCH"] = "1"

    srv_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(srv_port),
            "--log-level",
            "warning",
        ],
        cwd=str(REPO_ROOT),
        env=srv_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    chrome_proc: subprocess.Popen[bytes] | None = None
    try:
        base_url = f"http://127.0.0.1:{srv_port}"
        _wait_http_ready(base_url, timeout_s=15.0)

        # Bind the live LAN-Only emulator and create 2 spools assigned to A1 & A2
        _http_post_json(
            f"{base_url}/api/printers",
            {
                "name": "A1 Mini LAN Pro",
                "model": "A1 Mini",
                "serial_number": emu.serial_number,
                "ip_address": emu.ip_with_mqtt_port,
                "access_code": emu.access_code,
                "ams_type": "ams_lite",
                "ams_count": 1,
            },
        )
        sp1 = _http_post_json(
            f"{base_url}/api/spools",
            {
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Basic",
                "color_name": "Bambu Green",
                "rgba": "00AE42FF",
                "label_weight": 1000,
                "core_weight": 250,
                "pa_k": 0.02,
            },
        )
        sp2 = _http_post_json(
            f"{base_url}/api/spools",
            {
                "brand": "eSUN",
                "material": "PLA",
                "subtype": "PLA+",
                "color_name": "Solid Black",
                "rgba": "161616FF",
                "label_weight": 1000,
                "core_weight": 230,
                "pa_k": 0.032,
            },
        )
        _http_post_json(f"{base_url}/api/slots/assign", {"ams_id": 0, "slot_id": 0, "spool_id": int(sp1["id"])})
        _http_post_json(f"{base_url}/api/slots/assign", {"ams_id": 0, "slot_id": 1, "spool_id": int(sp2["id"])})

        # Launch headless Chromium
        chrome_proc = subprocess.Popen(
            [
                chrome_bin,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                "--allow-file-access-from-files",
                "--window-size=1440,960",
                f"--user-data-dir={chrome_profile}",
                f"--remote-debugging-port={cdp_port}",
                base_url,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        ws_url = _discover_page_ws(f"http://127.0.0.1:{cdp_port}", timeout_s=20.0)
        async with NativeCdpSession(ws_url) as cdp:
            # Override window.confirm to auto-accept modal/print confirmations in headless mode
            await cdp.send(
                "Page.addScriptToEvaluateOnNewDocument",
                {"source": "window.confirm = () => true;"},
            )
            await cdp.send("Page.reload")

            # 1. Dashboard loads & auto-unlocks <LanProPanel />!
            assert await _wait_selector(cdp, '[data-testid="lan-pro-panel"]', timeout_s=12.0)
            assert await _wait_selector(cdp, '[data-testid="lan-section-ams"]', timeout_s=6.0)

            # Push Virtual RFID + PA K from UI button on slot A2!
            await _click_selector(cdp, '[data-testid="btn-lan-vrfid-0-1"]')
            await asyncio.sleep(0.35)

            # Switch to Hardware & Motion tab & set Part Fan 50%
            await _click_selector(cdp, '[data-testid="lan-tab-control"]')
            assert await _wait_selector(cdp, '[data-testid="lan-section-control"]', timeout_s=4.0)
            await _click_selector(cdp, '[data-testid="btn-lan-fan-part-50"]')
            await asyncio.sleep(0.25)

            # Switch to SD Card & Direct Print tab, browse Implicit FTPS /cache, and click 1-click Print!
            await _click_selector(cdp, '[data-testid="lan-tab-sdcard"]')
            assert await _wait_selector(cdp, '[data-testid="lan-section-sdcard"]', timeout_s=5.0)
            assert await _wait_selector(cdp, '[data-testid="lan-sdcard-file-row"]', timeout_s=8.0)
            await _click_selector(cdp, '[data-testid="btn-sdcard-print-DualColor_Gears.gcode.3mf"]')
            assert await _wait_selector(cdp, '[data-testid="btn-sd-confirm"]', timeout_s=3.0)
            await _click_selector(cdp, '[data-testid="btn-sd-cancel"]')
            await _click_selector(cdp, '[data-testid="btn-sdcard-print-DualColor_Gears.gcode.3mf"]')
            await _click_selector(cdp, '[data-testid="btn-sd-confirm"]')

            # Switch to Skip Objects tab & wait for FTPS 3MF analysis to populate objects #101 and #102!
            await _click_selector(cdp, '[data-testid="lan-tab-objects"]')
            assert await _wait_selector(cdp, '[data-testid="lan-object-101"]', timeout_s=10.0)
            assert await _wait_selector(cdp, '[data-testid="lan-object-102"]', timeout_s=4.0)

            # Advance print to layer 2 and click Skip Object #102 right in the UI!
            emu.simulate_print_progress(percent=22, layer=2, remaining_min=24, tray_now="0")
            await asyncio.sleep(0.4)
            await _click_selector(cdp, '[data-testid="btn-skip-object-102"]')
            await asyncio.sleep(0.4)
            assert 102 in (emu.state.get("s_obj") or [])

            # Complete the print so History & Deep Analytics have completed multicolor data!
            emu.simulate_print_finish(bed_temp_c=48.0)
            await asyncio.sleep(0.8)

            # 2. Navigate across Spools, History -> Deep Analytics, G-code Wizard, and Settings -> RemoteClientCard!
            await _click_selector(cdp, '[data-testid="nav-spools"]')
            assert await _wait_selector(cdp, '[data-testid="screen-spools"]', timeout_s=5.0)

            await _click_selector(cdp, '[data-testid="nav-history"]')
            await _click_selector(cdp, '[data-testid="history-sub-analytics"]')
            assert await _wait_selector(cdp, '[data-testid="analytics-deep-panel"]', timeout_s=6.0)
            assert await _wait_selector(cdp, '[data-testid="analytics-kpi-grid"]', timeout_s=4.0)
            assert await _wait_selector(cdp, '[data-testid="analytics-waste-strip"]', timeout_s=4.0)
            assert await _wait_selector(cdp, '[data-testid="analytics-daily-14d"]', timeout_s=4.0)
            assert await _wait_selector(cdp, '[data-testid="analytics-distributions"]', timeout_s=4.0)
            await _click_selector(cdp, '[data-testid="analytics-period-30"]')
            await asyncio.sleep(0.3)

            await _click_selector(cdp, '[data-testid="nav-gcode"]')
            assert await _wait_selector(cdp, '[data-testid="screen-gcode"]', timeout_s=5.0)

            await _click_selector(cdp, '[data-testid="nav-settings"]')
            assert await _wait_selector(cdp, '[data-testid="remote-client-card"]', timeout_s=5.0)

            await _click_selector(cdp, '[data-testid="btn-edit-printer"]')
            assert await _wait_selector(cdp, '[data-testid="clear-printer-lan"]')
            await _click_selector(cdp, '[data-testid="clear-printer-lan"]')
            assert await _eval_js(cdp, """["input-printer-ip", "input-printer-access-code", "btn-test-printer-connection"]
                .every(id => document.querySelector('[data-testid="' + id + '"]').disabled)""")
            await _click_selector(cdp, '[data-testid="clear-printer-lan"]')
            assert await _eval_js(cdp, """!document.querySelector('[data-testid="input-printer-ip"]').disabled""")
            await _click_selector(cdp, '[role="dialog"] button[data-testid="modal-close"]')

            assert cdp.page_errors == [], f"PC UI threw JS page errors: {cdp.page_errors}"
            assert cdp.console_errors == [], f"PC UI logged console errors: {cdp.console_errors}"
            assert cdp.http_errors == [], f"PC UI received HTTP >= 400 API errors: {cdp.http_errors}"

            # 3. Now test Offline Standalone Android Non-ESM Bundle (`file:///.../android/assets/www/index.html`)!
            android_mock_script = """
            window.confirm = () => true;
            window.__mqttSent = [];
            const initSnap = {
              settings: { language: "pl", ui_theme: "dark", default_cost_per_kg: 65 },
              printer_config: {
                id: 1,
                name: "A1 Mini Android LAN",
                model: "A1 Mini",
                serial_number: "0309CA471800745",
                ip_address: "192.168.1.88",
                access_code: "87654321",
                ams_type: "ams_lite",
                ams_count: 1,
                is_active: true
              },
              printers_list: [{
                id: 1,
                name: "A1 Mini Android LAN",
                model: "A1 Mini",
                serial_number: "0309CA471800745",
                ip_address: "192.168.1.88",
                access_code: "87654321",
                ams_type: "ams_lite",
                ams_count: 1,
                is_active: true
              }],
              spools: [{
                id: 1,
                brand: "Bambu Lab",
                material: "PLA",
                subtype: "Basic",
                color_name: "Bambu Green",
                rgba: "00AE42FF",
                label_weight: 1000,
                core_weight: 250,
                cost_per_kg: 65,
                weight_used: 180,
                remaining_g: 820,
                is_rfid: true,
                archived: false
              }],
              prints: [{
                id: 10,
                title: "Offline_Gear_Test",
                status: "completed",
                filament_grams: 42.5,
                duration_seconds: 3900,
                cost_pln: 2.8,
                energy_cost_pln: 0.45,
                completed_at: "2026-12-15 12:00:00"
              }]
            };
            window.NativeBridge = {
              getAppVersion: () => "20.0.8",
              loadState: () => JSON.stringify(initSnap),
              saveState: () => {},
              saveStateAsync: () => {},
              startMqtt: () => {},
              stopMqtt: () => {},
              isMqttConnected: () => true,
              publishMqtt: (topic, payload) => { window.__mqttSent.push({ topic, payload }); return true; }
            };
            """
            await cdp.send("Page.addScriptToEvaluateOnNewDocument", {"source": android_mock_script})
            await cdp.send("Page.navigate", {"url": android_bundle_url})

            assert await _wait_selector(cdp, '[data-testid="nav-dashboard"]', timeout_s=10.0)
            # Deliver live MQTT telemetry to Android pre-mount/post-mount callback -> online=true unlocks LanProPanel!
            await _eval_js(
                cdp,
                """(() => {
                    if (typeof window.onNativeMqttStatus === 'function') {
                        window.onNativeMqttStatus(true, 'lan');
                    }
                    if (typeof window.onNativeMqttMessage === 'function') {
                        window.onNativeMqttMessage(JSON.stringify({
                            print: {
                                gcode_state: 'IDLE',
                                nozzle_temper: 26.0,
                                bed_temper: 25.0,
                                ams: { ams: [{ id: '0', tray: [{ id: '0', tray_type: 'PLA', tray_color: '00AE42FF' }] }] }
                            }
                        }));
                    }
                })()""",
            )
            assert await _wait_selector(cdp, '[data-testid="lan-pro-panel"]', timeout_s=6.0)

            # Check offline Deep Analytics (`computeLocalRichAnalytics`) on `file://` Android bundle!
            await _click_selector(cdp, '[data-testid="nav-history"]')
            await _click_selector(cdp, '[data-testid="history-sub-analytics"]')
            assert await _wait_selector(cdp, '[data-testid="analytics-deep-panel"]', timeout_s=6.0)

            # Check offline Settings -> RemoteClientCard 3-mode selector (`remote_client | auto | standalone`)!
            await _click_selector(cdp, '[data-testid="nav-settings"]')
            assert await _wait_selector(cdp, '[data-testid="remote-client-card"]', timeout_s=5.0)
            assert await _wait_selector(cdp, '[data-testid="android-mode-remote_client"]', timeout_s=3.0)

            if cdp.extension_errors:
                print(f"[CDP] Browser extension errors: {cdp.extension_errors}")
            assert cdp.page_errors == [], f"Android UI threw JS page errors: {cdp.page_errors}"
            assert cdp.console_errors == [], f"Android UI logged console errors: {cdp.console_errors}"
    finally:
        if chrome_proc is not None:
            chrome_proc.terminate()
            try:
                chrome_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                chrome_proc.kill()
        srv_proc.terminate()
        try:
            srv_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            srv_proc.kill()
        emu.stop()
