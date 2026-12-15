"""Comprehensive regression tests for Bambu Authorization Control (HMS_0500_0500_0001_0007),
Cloud-Safe Mode (whitelisted ledctrl/telemetry vs suppressed restricted writes),
External Spool wire encoding (ams_id=255, tray_id=254), and Official Bambu Connect handoff."""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


class _FakeMqttClient:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict]] = []

    def publish(self, topic: str, payload: str, qos: int = 1):
        self.published.append((topic, json.loads(payload)))
        return SimpleNamespace(rc=0)


@pytest.fixture()
def cloud_safe_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))

    from backend import db, main as main_mod
    hub = main_mod.hub

    asyncio.run(db.init_db())
    fake_mqtt = _FakeMqttClient()
    monkeypatch.setattr(hub, "_mqtt_client", fake_mqtt)
    hub._slot_overrides = {}
    hub._ams_lite_unlock_watch = None
    hub._mqtt_auth_lock_notified = False
    hub._mqtt_cloud_safe_setting = "auto"
    hub._bed_cooldown_armed = False
    hub._active_cool_fan_on = False
    hub._active_cool_sweep_cfg = None
    hub.state.update(
        {
            "printer_id": 1,
            "driver_type": "bambu",
            "model": "A1 Mini",
            "serial_number": "0309AA99999",
            "connected": True,
            "printer_online": True,
            "lan_connected": True,
            "gcode_state": "IDLE",
            "bed_temp": 60.0,
            "supports_chamber_light": True,
            "chamber_light": False,
            "firmware_version": "01.05.00.00",
            "mqtt_write_blocked": False,
            "mqtt_write_blocked_source": "",
            "mqtt_write_blocked_cmd": "",
            "mqtt_write_blocked_at": None,
            "mqtt_cloud_safe_mode": "auto",
            "ams_trays": {},
            "ams_backup_groups": [],
            "ams_auto_switch": None,
            "ams_slot_overrides": {},
            "ams_lite_unlock": None,
        }
    )

    async def _seed():
        conn = await db.get_db()
        try:
            await conn.execute(
                """
                INSERT OR REPLACE INTO printers
                    (id, name, model, brand, driver_type, serial_number, ip_address, access_code,
                     ams_type, ams_count, ht_count, is_active)
                VALUES (1, 'Bambu A1 Mini', 'A1 Mini', 'Bambu Lab', 'bambu', '0309AA99999', '192.168.1.50',
                        '12345678', 'ams_lite', 1, 0, 1)
                """
            )
            await conn.execute(
                """
                INSERT INTO spools
                    (id, brand, material, subtype, color_name, rgba, label_weight, weight_used,
                     pa_k, nozzle_temp, nozzle_temp_min, nozzle_temp_max, bed_temp,
                     tray_uuid, tag_uid, archived)
                VALUES
                    (1, 'Bambu Lab', 'PLA', 'Basic', 'Red', 'FF0000FF', 1000, 950,
                     0.020, 220, 190, 230, 65, 'AAA111', 'TAG001', 0),
                    (2, 'Sunlu', 'PLA', 'Basic', 'Blue', '0044FFFF', 1000, 200,
                     0.022, 215, 190, 230, 60, NULL, NULL, 0),
                    (3, 'eSUN', 'PETG', 'HF', 'Orange', 'FF8800FF', 1000, 100,
                     0.032, 245, 230, 260, 75, NULL, NULL, 0)
                """
            )
            await conn.execute(
                """
                INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock)
                VALUES (1, 0, 0, 1, 0), (1, 0, 1, 2, 1)
                """
            )
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())
    client = TestClient(main_mod.app)
    yield SimpleNamespace(client=client, hub=hub, mqtt=fake_mqtt, data_dir=data_dir)
    # Reset hub flags after test so subsequent tests stay pristine
    hub._mqtt_cloud_safe_setting = "auto"
    hub._mqtt_auth_lock_notified = False
    hub.state["mqtt_write_blocked"] = False
    hub.state["mqtt_cloud_safe_mode"] = "auto"


def test_firmware_auth_lock_thresholds():
    from backend.printer_hub import is_bambu_auth_locked_firmware

    assert is_bambu_auth_locked_firmware("A1 Mini", "01.04.00.00") is False
    assert is_bambu_auth_locked_firmware("A1 Mini", "01.05.00.00") is True
    assert is_bambu_auth_locked_firmware("A1", "01.06.00.00") is True
    assert is_bambu_auth_locked_firmware("P1S", "01.07.00.00") is False
    assert is_bambu_auth_locked_firmware("P1S", "01.08.02.00") is True
    assert is_bambu_auth_locked_firmware("X1C", "01.08.02.00") is False
    assert is_bambu_auth_locked_firmware("X1C", "01.08.03.00") is True
    assert is_bambu_auth_locked_firmware("H2D", "01.01.00.00") is True
    assert is_bambu_auth_locked_firmware("A1 Mini", "") is False


def test_hms_0500_detection_suppresses_writes_but_preserves_ledctrl(cloud_safe_env):
    env = cloud_safe_env
    hub = env.hub
    mqtt_fake = env.mqtt

    # Simulate incoming HMS_0500_0500_0001_0007 from Bambu printer telemetry
    asyncio.run(
        hub._handle_mqtt_payload_locked(
            {
                "print": {
                    "gcode_state": "IDLE",
                    "hms": [{"attr": 0x05000500, "code": 0x00010007}],
                }
            }
        )
    )
    assert hub.state["mqtt_write_blocked"] is True
    assert hub.state["mqtt_write_blocked_source"] == "hms_0500_0500_0001_0007"
    assert hub.is_mqtt_write_restricted() is True

    # Whitelisted Chamber LED (ledctrl) MUST STILL PUBLISH AND SUCCEED!
    mqtt_fake.published.clear()
    r_led = env.client.post("/api/printer/light", json={"on": True})
    assert r_led.status_code == 200
    assert r_led.json()["chamber_light"] is True
    assert len(mqtt_fake.published) == 1
    assert mqtt_fake.published[0][1]["system"]["command"] == "ledctrl"
    assert mqtt_fake.published[0][1]["system"]["led_mode"] == "on"

    # Restricted write commands MUST BE SUPPRESSED (0 packets published -> 0 printer popups!)
    mqtt_fake.published.clear()
    assert asyncio.run(hub.send_ams_filament_setting(0, 1, "GFL99", "FF0000FF", 190, 230, "PLA")) is False
    assert asyncio.run(hub.send_print_option(auto_switch_filament=True)) is False
    assert asyncio.run(hub.send_ams_user_setting(0, tray_read_option=False)) is False
    assert asyncio.run(hub.set_cooling_fans(True)) is False
    assert len(mqtt_fake.published) == 0

    # /api/printer/action & /api/printer/speed return clean 409 Cloud-Safe guidance with 0 packets sent
    r_act = env.client.post("/api/printer/action", json={"action": "pause"})
    assert r_act.status_code == 409
    assert "Cloud-Safe" in r_act.json()["detail"]
    r_spd = env.client.post("/api/printer/speed", json={"level": 1})
    assert r_spd.status_code == 409
    assert len(mqtt_fake.published) == 0

    # Clearing block / setting Developer Mode re-enables full LAN MQTT writes
    r_clr = env.client.post("/api/printer/mqtt-cloud-safe", json={"mode": "auto", "clear_block": True})
    assert r_clr.status_code == 200
    assert r_clr.json()["mqtt_write_restricted"] is False
    assert asyncio.run(hub.send_print_option(auto_switch_filament=True)) is True
    assert any(p["print"].get("command") == "print_option" for _, p in mqtt_fake.published if "print" in p)


def test_mqtt_verify_failed_reply_triggers_cloud_safe(cloud_safe_env):
    hub = cloud_safe_env.hub
    asyncio.run(
        hub._handle_mqtt_payload_locked(
            {
                "print": {
                    "command": "ams_filament_setting",
                    "result": "fail",
                    "reason": "MQTT command verification failed",
                    "err_code": 84033547,
                }
            }
        )
    )
    assert hub.state["mqtt_write_blocked"] is True
    assert hub.state["mqtt_write_blocked_source"] == "mqtt_verify_failed"
    assert hub.state["mqtt_write_blocked_cmd"] == "ams_filament_setting"


def test_external_spool_wire_encoding_fix(cloud_safe_env):
    from backend.bambu_hardware import EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2

    hub = cloud_safe_env.hub
    mqtt_fake = cloud_safe_env.mqtt
    mqtt_fake.published.clear()

    # External Spool #1 (EXTERNAL_AMS_ID=255) -> Bambu wire format ams_id=255, tray_id=254
    ok1 = asyncio.run(hub.send_ams_filament_setting(EXTERNAL_AMS_ID, 0, "GFL99", "FF0000FF", 190, 230, "PLA"))
    assert ok1 is True
    fs1 = [p["print"] for _, p in mqtt_fake.published if p.get("print", {}).get("command") == "ams_filament_setting"][0]
    assert fs1["ams_id"] == 255
    assert fs1["tray_id"] == 254

    # External Spool #2 (EXTERNAL_AMS_ID_2=254) -> Bambu wire format ams_id=255, tray_id=253
    mqtt_fake.published.clear()
    ok2 = asyncio.run(hub.send_ams_filament_setting(EXTERNAL_AMS_ID_2, 0, "GFL99", "00FF00FF", 190, 230, "PLA"))
    assert ok2 is True
    fs2 = [p["print"] for _, p in mqtt_fake.published if p.get("print", {}).get("command") == "ams_filament_setting"][0]
    assert fs2["ams_id"] == 255
    assert fs2["tray_id"] == 253






def test_capabilities_api_and_ui_parity(cloud_safe_env):
    env = cloud_safe_env
    r_cap = env.client.get("/api/printer/mqtt-capabilities")
    assert r_cap.status_code == 200
    cap = r_cap.json()
    assert cap["ledctrl_allowed"] is True
    assert cap["telemetry_allowed"] is True
    assert cap["bambu_connect_supported"] is True
    assert cap["auth_locked_fw_suspected"] is True

    r_dash = env.client.get("/api/dashboard")
    assert r_dash.status_code == 200
    assert "mqtt_capabilities" in r_dash.json()["printer"]

    r_mob = env.client.get("/api/mobile/bundle")
    assert r_mob.status_code == 200
    assert "mqtt_capabilities" in r_mob.json()

    # Static UI & PDF checks
    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert 'id="mqtt-auth-lock-banner"' in pc_html
    assert 'id="sel-mqtt-cloud-safe-mode"' in pc_html
    assert "openInBambuConnect" in pc_js
    assert "mqtt_cloud_safe_mode" in pc_js
    assert 'id="mob-mqtt-auth-lock-banner"' in mob_html
    assert "MOB_MQTT_WHITELIST" in mob_html
    assert "isMobMqttWriteRestricted" in mob_html
