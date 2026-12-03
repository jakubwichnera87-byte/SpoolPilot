"""Regression tests for SpoolPilot v8.3.38:
- Truthful Printer ONLINE vs OFFLINE detection across Backend (LAN MQTT, Cloud MQTT, Moonraker webhooks, REST),
  PC Web UI, Desktop Mini-HUD, Android WebView, Android Foreground Service, and Home-Screen Widgets.
- Bugfixes: `_mark_disconnected` stale telemetry reset, partial AMS unit delta merge, `notifier.evaluate_spool_drying`
  empty/float temp safety, `i18n.js` duplicate SELECTOR_MAP & `translatePrinterState`, `loadDashboard` race guard,
  and Android Java hardening (`PendingIntent` collision, `clearFinishedPrintState`, `lastSeenMs` persistence).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main as main_mod
from backend.drivers.moonraker_driver import MoonrakerDriver
from backend.notifier import evaluate_spool_drying
from backend.printer_hub import PrinterHub


REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.asyncio
async def test_printer_hub_cloud_broker_connect_is_not_false_online_and_offline_clears_stale_temps():
    hub = PrinterHub()
    hub.state["serial_number"] = "0309DA4A0100001"
    hub._active_mqtt_mode = "cloud_mqtt"

    # 1. Cloud MQTT broker accepts TCP/CONNACK even if the printer is powered off -> must stay OFFLINE!
    hub._mark_broker_connected("cloud_mqtt")
    assert hub.state["broker_connected"] is True
    assert hub.state["printer_online"] is False
    assert hub.state["connected"] is False
    assert hub.state["gcode_state"] == "OFFLINE"

    # 2. First real report from the printer proves it is ONLINE!
    await hub._handle_mqtt_payload(
        {
            "print": {
                "gcode_state": "RUNNING",
                "nozzle_temper": 220.5,
                "bed_temper": 65.0,
                "mc_percent": 35,
                "wifi_signal": "-48dBm",
                "ams": {
                    "ams": [
                        {"id": "0", "humidity": "2", "humidity_raw": "28", "temp": "29.4", "dry_time": "0"}
                    ]
                },
            }
        }
    )
    assert hub.state["printer_online"] is True
    assert hub.state["connected"] is True
    assert hub.state["cloud_mqtt_connected"] is True
    assert hub.state["gcode_state"] == "RUNNING"
    assert hub.state["last_seen"] is not None
    assert hub.state["online_since"] is not None
    assert hub.state["nozzle_temp"] == 220.5
    assert hub.state["ams_units_info"]["0"]["humidity_pct"] == 28
    assert hub.state["ams_units_info"]["0"]["temp_c"] == 29.4

    # 3. Delta AMS packet omitting humidity must preserve previous humidity_pct & humidity_idx!
    await hub._handle_mqtt_payload(
        {
            "print": {
                "ams": {
                    "ams": [
                        {"id": "0", "temp": "30.1"}
                    ]
                }
            }
        }
    )
    assert hub.state["ams_units_info"]["0"]["humidity_pct"] == 28
    assert hub.state["ams_units_info"]["0"]["humidity_idx"] == 2
    assert hub.state["ams_units_info"]["0"]["temp_c"] == 30.1

    # 4. Printer goes offline while Cloud broker stays listening -> OFFLINE, stale temps cleared, last_seen preserved!
    prev_seen = hub.state["last_seen"]
    hub._set_printer_offline(reason="Printer powered off", keep_broker=True, broadcast=False)
    assert hub.state["printer_online"] is False
    assert hub.state["connected"] is False
    assert hub.state["broker_connected"] is True
    assert hub.state["gcode_state"] == "OFFLINE"
    assert hub.state["nozzle_temp"] == 0.0
    assert hub.state["bed_temp"] == 0.0
    assert hub.state["wifi_signal"] is None
    assert hub.state["last_seen"] == prev_seen
    assert hub.state["offline_since"] is not None

    # 5. Full disconnect also forces OFFLINE and broker_connected=False
    hub._mark_connected("lan")
    assert hub.state["printer_online"] is True
    hub._mark_disconnected()
    assert hub.state["printer_online"] is False
    assert hub.state["broker_connected"] is False
    assert hub.state["gcode_state"] == "OFFLINE"


@pytest.mark.asyncio
async def test_moonraker_driver_detects_klippy_webhooks_shutdown_as_offline(monkeypatch):
    class _FakeResp:
        status_code = 200

        def json(self):
            return {
                "result": {
                    "status": {
                        "print_stats": {"state": "standby"},
                        "extruder": {"temperature": 24.0, "target": 0.0},
                        "heater_bed": {"temperature": 23.0, "target": 0.0},
                        "virtual_sdcard": {"progress": 0.0},
                        "display_status": {"progress": 0.0},
                        "webhooks": {"state": "shutdown", "state_message": "MCU 'mcu' shutdown: Lost communication"},
                    }
                }
            }

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            assert "webhooks" in url
            return _FakeResp()

    import backend.drivers.moonraker_driver as mdrv
    monkeypatch.setattr(mdrv.httpx, "AsyncClient", _FakeClient)

    drv = MoonrakerDriver(ip_address="192.168.1.99", port=7125)
    tel = await drv.get_status()
    assert tel.online is False
    assert tel.state == "OFFLINE"
    assert "shutdown" in tel.error_message.lower()


def test_evaluate_spool_drying_handles_empty_and_float_drying_target_temp():
    future_iso = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
    res_empty = evaluate_spool_drying(
        {
            "material": "PETG",
            "last_dried_at": None,
            "created_at": None,
            "drying_until": future_iso,
            "drying_target_temp": "",
        }
    )
    assert res_empty["is_drying"] is True
    assert res_empty["drying_target_temp"] is None

    res_float = evaluate_spool_drying(
        {
            "material": "PETG",
            "last_dried_at": None,
            "created_at": None,
            "drying_until": future_iso,
            "drying_target_temp": "55.5",
        }
    )
    assert res_float["is_drying"] is True
    assert res_float["drying_target_temp"] == 55


def test_streamdeck_status_and_settings_expose_online_offline_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(main_mod.app) as client:
        sd = client.get("/api/streamdeck/status").json()
        pr = sd["printer"]
        for key in ("online", "printer_online", "broker_connected", "connection_mode", "last_seen", "online_since", "offline_since"):
            assert key in pr, f"Missing {key} in /api/streamdeck/status"

        r_patch = client.patch(
            "/api/settings",
            json={"notify_printer_offline": False, "notify_printer_online": True},
        )
        assert r_patch.status_code == 200
        dash = client.get("/api/dashboard").json()
        assert dash["settings"]["notify_printer_offline"] is False
        assert dash["settings"]["notify_printer_online"] is True


def test_pc_android_and_java_online_offline_ui_contracts():
    pc_html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="live-online-pill"' in pc_html
    assert 'id="chk-notif-printer-offline"' in pc_html
    assert 'id="chk-notif-printer-online"' in pc_html

    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    for token in (
        "function isPrinterOnline(",
        "function fmtPrinterLastSeen(",
        "state._dashReqSeq",
        "_wsOfflineTimer",
        "notify_printer_offline",
        "notify_printer_online",
    ):
        assert token in pc_js, f"Missing PC JS token: {token}"

    i18n_js = (REPO_ROOT / "frontend" / "i18n.js").read_text(encoding="utf-8")
    assert '["#btn-open-minihud span", "topbar.minihud"]' not in i18n_js
    assert '["#btn-open-quote-top span", "topbar.quote"]' not in i18n_js
    assert "if (dict[key]) return dict[key];" in i18n_js

    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    for token in (
        'id="pr-online-badge"',
        'id="hdr-brand-dot"',
        "function safeJsonParse(",
        "function mobFmtLastSeen(",
        'st === "broker_connected"',
        'st === "printer_offline"',
        "&webhooks",
    ):
        assert token in mob_html, f"Missing Android HTML token: {token}"
    assert mob_html.count("st_OFFLINE:") == 6

    svc_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    for token in (
        "markPrinterOfflineInternal(",
        '"broker_connected"',
        '"printer_offline"',
        'snap.put("online", printerOnline)',
        'snap.put("lastSeenMs", lastPrinterDataMs)',
    ):
        assert token in svc_java, f"Missing PrintProgressService.java token: {token}"

    widget_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "PrinterAppWidget.java").read_text(encoding="utf-8")
    assert 'if ("OFFLINE".equals(state)) return "🔴";' in widget_java
    assert 'd.stateLabel = "OFFLINE";' in widget_java

    main_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    assert "startProgressServiceInternal(PrintProgressService.ACTION_CLEAR_FINISHED);" not in main_java
