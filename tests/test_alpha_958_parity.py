"""Exercise the 9.5.8 contracts against the modular API and simulated AMS reports."""
import asyncio
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend import db
from backend.main import app, hub


@pytest.fixture
def printer(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    asyncio.run(db.init_db())
    conn = sqlite3.connect(db.get_db_path())
    with conn:
        for i in (1, 2):
            conn.execute(
                """INSERT INTO printers (id, name, model, serial_number, ip_address, access_code, is_active)
                   VALUES (?, 'Printer', 'P1S', ?, '192.0.2.1', '12345678', ?)""",
                (i, f"TEST{i}", i == 1),
            )
        conn.execute("""INSERT INTO spools (id, brand, material, color_name, color_hex, tray_uuid)
                        VALUES (1,'Bambu Lab','PLA','White','#FFFFFF','ABCDEF1234567890'),
                               (2,'Manual','PETG','Black','#000000',NULL)""")
        conn.execute("INSERT INTO slot_assignments (printer_id,ams_id,slot_id,spool_id,manual_lock) VALUES (1,0,0,2,0)")
    monkeypatch.setattr(hub, "state", {**hub.state, "printer_id": 1})
    monkeypatch.setattr(hub, "_last_rfid_sig", {})
    yield TestClient(app), conn
    conn.close()


def report_tag():
    asyncio.run(hub._sync_rfid_slot(0, 0, {
        "present": True, "is_rfid": True, "tray_uuid": "ABCDEF1234567890",
        "tag_uid": "TAG00112233", "tray_type": "PLA", "tray_sub_brands": "PLA Basic",
        "tray_info_idx": "GFA00", "tray_color": "FFFFFFFF", "tray_weight": 1000,
    }))


def test_ignore_rfid_dashboard_bundle_and_offline_settings(printer):
    client, conn = printer
    assert client.patch("/api/settings", json={"ignore_ams_rfid": True}).is_success
    for route in ("/api/dashboard", "/api/mobile/bundle"):
        assert client.get(route).json()["settings"]["ignore_ams_rfid"] is True
    report_tag()
    assert conn.execute("SELECT spool_id FROM slot_assignments").fetchone() == (2,)
    op = {"op_id": "enable", "kind": "settings_patch", "settings_data": {"ignore_ams_rfid": False}}
    assert client.post("/api/mobile/sync-ops", json={"ops": [op]}).json()["applied"] == 1
    report_tag()
    assert conn.execute("SELECT spool_id FROM slot_assignments").fetchone() == (1,)


@pytest.mark.parametrize("printer_id", [1, 2])
def test_slot_lock_sync_and_retry(printer, printer_id):
    client, conn = printer
    op = {"op_id": "lock", "kind": "slot", "printer_id": printer_id, "ams_id": 0,
          "slot_id": 0, "spool_id": 2, "manual_lock": True}
    for count in (1, 0):
        res = client.post("/api/mobile/sync-ops", json={"ops": [op]})
        assert res.json()["applied"] == count
    hub.state["printer_id"] = printer_id
    report_tag()
    sql = "SELECT spool_id,manual_lock FROM slot_assignments WHERE printer_id=? AND ams_id=0 AND slot_id=0"
    assert conn.execute(sql, (printer_id,)).fetchone() == (2, 1)
    op.update(op_id="unlock", manual_lock=False)
    assert client.post("/api/mobile/sync-ops", json={"ops": [op]}).json()["applied"] == 1
    assert conn.execute(sql, (printer_id,)).fetchone() == (2, 0)


@pytest.mark.parametrize("method,route", [("PUT","/api/printer"), ("PATCH","/api/printers/1"), ("sync","/api/mobile/sync-ops")])
def test_clear_lan_only_when_requested(printer, method, route):
    client, conn = printer
    for clear, expected in [(False, ("192.0.2.1", "12345678")), (True, ("", ""))]:
        data = {"ip_address": "", "access_code": ""}
        if clear:
            data["clear_lan"] = True
        if method == "sync":
            op = {"kind": "printer_save", "op_id": f"save-{clear}", "printer_data": {**data, "serial_number": "TEST1"}}
            assert client.post(route, json={"ops": [op]}).json()["applied"] == 1
        else:
            assert client.request(method, route, json=data).is_success
        assert conn.execute("SELECT ip_address,access_code FROM printers WHERE id=1").fetchone() == expected
        assert conn.execute("SELECT ip_address FROM printers WHERE id=2").fetchone() == ("192.0.2.1",)


def test_legacy_hardware_controls_use_lan_guards(printer, monkeypatch):
    from unittest.mock import AsyncMock

    client, _ = printer
    send = AsyncMock(return_value=True)
    monkeypatch.setattr(hub, "send_ams_user_setting", send)
    hub.state.update(lan_connected=True, driver_type="bambu")
    route = "/api/ams/rfid-settings"
    data = {"tray_read_option": False, "rescan_slot_id": 2}
    monkeypatch.setattr(hub, "is_mqtt_write_restricted", lambda: True)
    assert client.post(route, json=data).json()["sent"] is False
    send.assert_not_awaited()
    monkeypatch.setattr(hub, "is_mqtt_write_restricted", lambda: False)
    assert client.post(route, json=data).json()["sent"] is True
    send.assert_awaited_once_with(ams_id=0, tray_read_option=False, startup_read_option=None, calibrate_remain_flag=None)


def test_refresh_access_code_for_old_client(printer, monkeypatch):
    from unittest.mock import AsyncMock
    from backend.routers import sync

    client, _ = printer
    refresh = AsyncMock(return_value={"updated": True, "ok": True, "access_code": "stub"})
    monkeypatch.setattr(sync, "refresh_printer_access_code_from_cloud", refresh)
    reconnect = AsyncMock()
    monkeypatch.setattr(hub, "force_reconnect", reconnect)
    assert client.post("/api/cloud/refresh-access-code").json() == {"updated": True, "ok": True}
    reconnect.assert_awaited_once()


def test_offline_slot_follows_serial_after_switching_printers(printer):
    client, conn = printer
    op = {"op_id": "other", "kind": "slot", "printer_serial": "TEST2",
          "ams_id": 0, "slot_id": 0, "spool_id": 1, "manual_lock": True}
    route = "/api/mobile/sync-ops"
    sql = "SELECT printer_id, spool_id FROM slot_assignments ORDER BY printer_id"
    assert client.post(route, json={"ops": [op]}).json()["applied"] == 1
    assert conn.execute(sql).fetchall() == [(1, 2), (2, 1)]
    op.update(op_id="unknown", printer_serial="unpaired", spool_id=0)
    assert client.post(route, json={"ops": [op]}).json()["unapplied_op_ids"] == ["unknown"]
    assert conn.execute(sql).fetchall() == [(1, 2), (2, 1)]
    op.update(op_id="remove", printer_serial="TEST2")
    assert client.post(route, json={"ops": [op]}).json()["applied"] == 1
    assert conn.execute(sql).fetchall() == [(1, 2)]
