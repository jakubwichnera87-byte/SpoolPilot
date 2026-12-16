"""Regression tests for Cloud-default + automatic LAN-Only (MQTT + FTPS .3mf) detection and Cloud recovery fixes."""

from __future__ import annotations

import asyncio
import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _make_fake_jwt(payload: dict) -> str:
    hdr = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"{hdr}.{body}.sig"


def test_extract_uid_from_jwt_and_invalid_tokens():
    from backend.bambu_cloud import extract_uid_from_jwt

    assert extract_uid_from_jwt(_make_fake_jwt({"username": "u_1234567890"})) == "1234567890"
    assert extract_uid_from_jwt(_make_fake_jwt({"uid": "987654321"})) == "987654321"
    assert extract_uid_from_jwt(_make_fake_jwt({"sub": "44556677"})) == "44556677"
    assert extract_uid_from_jwt("not-a-jwt") == ""
    assert extract_uid_from_jwt("") == ""
    assert extract_uid_from_jwt(None) == ""


def test_printer_hub_uses_real_bambu_ftp_download():
    import backend.bambu_ftp as ftp_mod
    import backend.printer_hub as hub_mod

    assert hub_mod.download_print_3mf is ftp_mod.download_print_3mf
    assert ftp_mod.sanitize_sdcard_remote_path("/cache/test.3mf") == "/cache/test.3mf"
    assert ftp_mod.sanitize_sdcard_remote_path("/../etc/passwd") is None


def test_connection_supervisor_cloud_default_and_auto_lan_only_detection(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    import backend.db as db_mod
    import backend.printer_hub as hub_mod

    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "bambuspool.db")
    asyncio.run(db_mod.init_db())

    async def _run():
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                """INSERT INTO printers (name, brand, driver_type, model, serial_number, ip_address, access_code, is_active)
                   VALUES ('LAN A1', 'Bambu Lab', 'bambu', 'A1', '0309LAN0001', '192.168.1.77', '87654321', 1)"""
            )
            await conn.commit()
        finally:
            await conn.close()

        # Case 1: Pure LAN-Only (no Bambu Cloud login) -> connects directly to LAN MQTT
        hub = hub_mod.PrinterHub()
        calls: list[dict] = []

        async def _fake_pure_lan(
            *, host, port, username, password, serial, mode, max_duration_sec=None, lan_probe_host="", lan_probe_port=8883
        ):
            calls.append({"host": host, "port": port, "username": username, "password": password, "serial": serial, "mode": mode})
            hub._stop_event.set()
            return "disconnected"

        monkeypatch.setattr(hub, "_run_single_mqtt_session", _fake_pure_lan)
        await hub._connection_supervisor()
        assert len(calls) == 1
        assert calls[0]["mode"] == "lan"
        assert calls[0]["host"] == "192.168.1.77"
        assert calls[0]["username"] == "bblp"
        assert calls[0]["password"] == "87654321"

        # Case 2: Bambu Cloud signed in (even with IP + Access Code configured) -> Cloud MQTT is DEFAULT
        # Also verifies JWT UID self-heal when bambu_cloud_uid is missing!
        fake_jwt = _make_fake_jwt({"username": "u_55667788"})
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", fake_jwt)
            await db_mod.set_setting(conn, "bambu_cloud_uid", "")
            await conn.commit()
        finally:
            await conn.close()

        hub2 = hub_mod.PrinterHub()
        calls2: list[dict] = []

        async def _fake_cloud_default(
            *, host, port, username, password, serial, mode, max_duration_sec=None, lan_probe_host="", lan_probe_port=8883
        ):
            calls2.append({"host": host, "username": username, "mode": mode, "lan_probe_host": lan_probe_host})
            hub2._stop_event.set()
            return "disconnected"

        monkeypatch.setattr(hub2, "_run_single_mqtt_session", _fake_cloud_default)
        await hub2._connection_supervisor()
        assert [c["mode"] for c in calls2] == ["cloud_mqtt"]
        assert calls2[0]["username"] == "u_55667788"
        assert calls2[0]["lan_probe_host"] == "192.168.1.77"

        # Verify recovered UID was persisted to DB
        conn = await db_mod.get_db()
        try:
            saved_uid = await db_mod.get_setting(conn, "bambu_cloud_uid")
            assert saved_uid == "55667788"
        finally:
            await conn.close()

        # Case 3: Cloud detects printer is in LAN-Only mode ("lan_only_detected") -> automatically switches to LAN MQTT!
        hub3 = hub_mod.PrinterHub()
        calls3: list[dict] = []

        async def _fake_auto_lan_only(
            *, host, port, username, password, serial, mode, max_duration_sec=None, lan_probe_host="", lan_probe_port=8883
        ):
            calls3.append({"host": host, "username": username, "mode": mode, "lan_probe_host": lan_probe_host})
            if mode == "cloud_mqtt":
                return "lan_only_detected"
            hub3._stop_event.set()
            return "disconnected"

        monkeypatch.setattr(hub3, "_run_single_mqtt_session", _fake_auto_lan_only)
        await hub3._connection_supervisor()
        assert [c["mode"] for c in calls3] == ["cloud_mqtt", "lan"]
        assert calls3[1]["host"] == "192.168.1.77"
        assert calls3[1]["username"] == "bblp"

    asyncio.run(_run())


def test_suback_pushall_and_cloud_recovery_contracts():
    hub_src = (ROOT / "backend" / "printer_hub.py").read_text(encoding="utf-8")
    assert "client.on_subscribe = on_subscribe" in hub_src
    assert "Cloud API reports %s online while MQTT silent" in hub_src
    assert 'exit_reason["reason"] = "lan_only_detected"' in hub_src

    pps_src = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    assert "MqttHelper.extractUidFromJwt(token)" in pps_src
    assert "if (packetType == 9)" in pps_src
    assert "lastSessionLanOnlyDetected = true;" in pps_src
    assert "MqttHelper.isTcpReachable(" in pps_src
    assert "Home Wi-Fi (LAN)" in pps_src

    mqtt_helper_src = (ROOT / "android" / "src" / "app" / "bambuspool" / "MqttHelper.java").read_text(encoding="utf-8")
    assert "public static String extractUidFromJwt(String token)" in mqtt_helper_src
    assert "public static boolean isTcpReachable(" in mqtt_helper_src

    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert 'store.printer?.ip_address || ""' in mob_html
    assert 'store.printer?.access_code || ""' in mob_html
    assert 'id="cfg-ip"' in mob_html and 'id="cfg-code"' in mob_html
    assert 'id="addp-ip"' in mob_html and 'id="addp-code"' in mob_html

    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="inp-pr-ip"' in pc_html and 'id="inp-pr-code"' in pc_html
    assert 'id="add-pr-ip"' in pc_html and 'id="add-pr-code"' in pc_html
    assert 'id="btn-test-active-printer"' in pc_html and 'id="btn-test-add-printer"' in pc_html
