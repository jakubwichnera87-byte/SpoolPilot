"""Regression & integration tests for 1-click Dryer Feed Bypass (LAN-Only RFID unlock & Cloud-Safe mode)."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend import core
from backend.main import app
from backend.printer_hub import ActivePrintSession, PrinterHub
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db


async def _seed_printer_and_spools() -> tuple[int, int, int]:
    conn = await core.get_db()
    try:
        cur_p = await conn.execute(
            """
            INSERT INTO printers (name, driver_type, serial_number, ip_address, access_code, ams_type, is_active)
            VALUES ('A1 Mini', 'bambu', '03099DRYER001', '192.168.1.50', '12345678', 'ams_lite', 1)
            """
        )
        pr_id = int(cur_p.lastrowid)
        cur_s1 = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, is_rfid, tag_uid)
            VALUES ('Bambu Lab', 'PLA', 'Basic', 'Jade White', 'FFFFFFFF', 1000, 100, 1, 'AA11BB22CC33DD44')
            """
        )
        sp1_id = int(cur_s1.lastrowid)
        cur_s2 = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, is_rfid)
            VALUES ('Sunlu', 'PETG', 'Basic', 'Transparent Blue', '0066CCFF', 1000, 50, 0)
            """
        )
        sp2_id = int(cur_s2.lastrowid)
        await conn.commit()
        return pr_id, sp1_id, sp2_id
    finally:
        await conn.close()


def test_dryer_bypass_lan_unlocked_disables_rfid_pushes_profile_and_restores(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    pr_id, sp1_id, sp2_id = asyncio.run(_seed_printer_and_spools())

    monkeypatch.setitem(core.hub.state, "printer_id", pr_id)
    monkeypatch.setitem(core.hub.state, "driver_type", "bambu")
    monkeypatch.setattr(core.hub, "is_mqtt_write_restricted", lambda: False)
    mock_user = AsyncMock(return_value=True)
    mock_fil = AsyncMock(return_value=True)
    mock_get_rfid = AsyncMock(return_value=True)
    monkeypatch.setattr(core.hub, "send_ams_user_setting", mock_user)
    monkeypatch.setattr(core.hub, "send_ams_filament_setting", mock_fil)
    monkeypatch.setattr(core.hub, "send_ams_get_rfid", mock_get_rfid)
    monkeypatch.setattr(core.hub, "reload_active_printer_meta", AsyncMock())
    monkeypatch.setattr(core.hub, "broadcast", AsyncMock())
    core.hub.set_slot_overrides({})

    client = TestClient(app)

    # 1. Enable Dryer Bypass on AMS 0 slot 0 with PETG dryer spool
    res = client.post(
        "/api/slots/assign",
        json={
            "printer_id": pr_id,
            "ams_id": 0,
            "slot_id": 0,
            "spool_id": sp2_id,
            "manual_lock": False,  # must be forced to True by dryer_feed=True
            "dryer_feed": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["dryer_feed"] is True
    assert body["lan_hardware_override"] is True
    assert body["cloud_safe"] is False
    assert core.hub.is_slot_bypassed(pr_id, 0, 0) is True

    mock_user.assert_awaited_once_with(ams_id=0, tray_read_option=False, startup_read_option=False)
    mock_fil.assert_awaited_once()
    fil_kwargs = mock_fil.await_args.kwargs
    assert fil_kwargs["ams_id"] == 0
    assert fil_kwargs["tray_id"] == 0
    assert fil_kwargs["tray_type"] == "PETG"
    assert fil_kwargs["tray_color_rgba"] == "0066CCFF"

    # 2. Enable Dryer Bypass on a second slot (0, 1) on the same AMS
    mock_user.reset_mock()
    mock_fil.reset_mock()
    res2 = client.post(
        "/api/slots/assign",
        json={
            "printer_id": pr_id,
            "ams_id": 0,
            "slot_id": 1,
            "spool_id": sp1_id,
            "dryer_feed": True,
        },
    )
    assert res2.status_code == 200
    assert core.hub.is_slot_bypassed(pr_id, 0, 1) is True

    # 3. Disable Dryer Bypass on (0, 0) while (0, 1) is still bypassed -> do NOT re-enable AMS RFID yet
    mock_user.reset_mock()
    mock_get_rfid.reset_mock()
    res3 = client.post(
        "/api/slots/assign",
        json={
            "printer_id": pr_id,
            "ams_id": 0,
            "slot_id": 0,
            "spool_id": sp2_id,
            "dryer_feed": False,
        },
    )
    assert res3.status_code == 200
    body3 = res3.json()
    assert body3["dryer_feed"] is False
    assert body3["lan_rfid_restored"] is False
    assert core.hub.is_slot_bypassed(pr_id, 0, 0) is False
    mock_user.assert_not_awaited()
    mock_get_rfid.assert_awaited_once_with(0, 0)

    # 4. Unassign the last bypassed slot (0, 1) -> restores AMS RFID + triggers ams_get_rfid
    mock_user.reset_mock()
    mock_get_rfid.reset_mock()
    res4 = client.post(
        "/api/slots/unassign",
        json={"printer_id": pr_id, "ams_id": 0, "slot_id": 1},
    )
    assert res4.status_code == 200
    assert res4.json()["lan_rfid_restored"] is True
    assert core.hub.has_any_bypass_on_ams(pr_id, 0) is False
    mock_user.assert_awaited_once_with(ams_id=0, tray_read_option=True, startup_read_option=True)
    mock_get_rfid.assert_awaited_once_with(0, 1)


def test_dryer_bypass_cloud_safe_sends_zero_mqtt_writes(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    pr_id, _sp1_id, sp2_id = asyncio.run(_seed_printer_and_spools())

    monkeypatch.setitem(core.hub.state, "printer_id", pr_id)
    monkeypatch.setitem(core.hub.state, "driver_type", "bambu")
    monkeypatch.setattr(core.hub, "is_mqtt_write_restricted", lambda: True)
    mock_user = AsyncMock(return_value=True)
    mock_fil = AsyncMock(return_value=True)
    mock_get_rfid = AsyncMock(return_value=True)
    monkeypatch.setattr(core.hub, "send_ams_user_setting", mock_user)
    monkeypatch.setattr(core.hub, "send_ams_filament_setting", mock_fil)
    monkeypatch.setattr(core.hub, "send_ams_get_rfid", mock_get_rfid)
    monkeypatch.setattr(core.hub, "reload_active_printer_meta", AsyncMock())
    monkeypatch.setattr(core.hub, "broadcast", AsyncMock())
    core.hub.set_slot_overrides({})

    client = TestClient(app)
    res = client.post(
        "/api/slots/assign",
        json={
            "printer_id": pr_id,
            "ams_id": 0,
            "slot_id": 0,
            "spool_id": sp2_id,
            "dryer_feed": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["dryer_feed"] is True
    assert body["lan_hardware_override"] is False
    assert body["cloud_safe"] is True
    assert core.hub.is_slot_bypassed(pr_id, 0, 0) is True

    mock_user.assert_not_awaited()
    mock_fil.assert_not_awaited()
    mock_get_rfid.assert_not_awaited()


def test_dryer_bypass_skips_active_filament_sanity_overwrite_and_drift_learning():
    petg_spool = {
        "id": 99,
        "brand": "Sunlu",
        "material": "PETG",
        "subtype": "Basic",
        "color_name": "Transparent Blue",
        "rgba": "0066CCFF",
        "label_weight": 1000.0,
        "remaining_g": 820.0,
        "theoretical_remaining_g": 820.0,
    }
    pr_state = {
        "gcode_state": "RUNNING",
        "ams_type": "ams_lite",
        "active_slot": {"ams_id": 0, "slot_id": 0},
        "ams_trays": {
            "0:0": {
                "present": True,
                "tray_type": "PLA",
                "tray_sub_brands": "PLA Basic",
                "rgba": "FFFFFFFF",
                "is_rfid": True,
                "tag_uid": "AA11BB22CC33DD44",
            }
        },
        "estimated_job_grams": 45.0,
        "filament_used_g": 12.0,
    }
    bypassed_slots = [
        {
            "ams_id": 0,
            "slot_id": 0,
            "title": "A1",
            "is_external": False,
            "manual_lock": True,
            "spool_id": 99,
            "spool": petg_spool,
            "dryer_feed": {"active": True, "mode": "dryer_feed", "dryer_spool_id": 99},
        }
    ]
    info = core._compute_active_print_filament(pr_state, bypassed_slots, [petg_spool])
    assert info is not None
    assert info["spool_id"] == 99
    assert "PETG" in info["spool_label"]

    # Without dryer_feed bypass, live PLA tray guard rejects mismatched PETG spool
    normal_slots = [{**bypassed_slots[0], "dryer_feed": None}]
    info_no_bypass = core._compute_active_print_filament(pr_state, normal_slots, [petg_spool])
    assert info_no_bypass is not None
    assert info_no_bypass.get("spool_id") is None

    # Per-slot AMS % drift observer must completely ignore bypassed slots
    hub = PrinterHub()
    hub.state["printer_id"] = 7
    hub.state["gcode_state"] = "RUNNING"
    hub.state["active_slot"] = {"ams_id": 0, "slot_id": 0}
    hub.set_slot_overrides({"7:0:0": {"mode": "dryer_feed", "dryer_spool_id": 99}})
    sess = ActivePrintSession(print_db_id=1, printer_id=7, ams_type="ams_lite")
    sess.active_trays_seen.append((0, 0))
    hub._active_session = sess

    hub._observe_tray_drift_sample(0, 0, {"present": True, "remain": 4, "tray_uuid": "AA11BB22CC33DD44"})
    hub._observe_tray_drift_sample(0, 0, {"present": False, "remain": -1})
    hub._observe_tray_drift_sample(0, 0, {"present": False, "remain": -1})
    assert (0, 0) not in sess.drift_start_remaining
    assert (0, 0) not in sess.tray_last_remain
    assert (0, 0) not in sess.pending_run_dries
