"""Comprehensive tests for SpoolPilot v9.5.8 features:
1. Software ignore_ams_rfid (PC + Android parity, immediate toggle without cache lag)
2. Hardware AMS RFID reader settings endpoint (/api/ams/rfid-settings) + Cloud-Safe guard
3. Explicit clear_lan=True on PUT /api/printer & PATCH /api/printers/{id} (while preserving empty-string backward compat)
4. Android per-slot manual_lock parity via /api/mobile/sync-ops + UI/Java contracts (async Test LAN & live transport badge)
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import backend.db as db_mod
import backend.main as main_mod

REPO_ROOT = Path(__file__).resolve().parent.parent


def _setup_printer_and_rfid_spool():
    """Create a Bambu printer, an already-known RFID spool, and a different manual spool in slot 0."""
    async def _run():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute("DELETE FROM slot_assignments")
            await conn.execute("DELETE FROM spools")
            await conn.execute("DELETE FROM printers")
            cur_p = await conn.execute(
                """INSERT INTO printers (name, model, driver_type, ip_address, serial_number, access_code, ams_type, ams_count, is_active)
                   VALUES ('P1S Test', 'P1S', 'bambu', '192.168.1.55', '01P00A123456789', '12345678', 'ams_std', 1, 1)"""
            )
            pid = cur_p.lastrowid
            cur_rfid = await conn.execute(
                """INSERT INTO spools (brand, material, subtype, color_name, color_hex, label_weight, weight_used, tray_uuid, tag_uid)
                   VALUES ('Bambu Lab', 'PLA', 'Basic', 'Jade White', '#FFFFFF', 1000, 100, 'AABBCCDDEEFF00112233445566778899', 'TAG00112233')"""
            )
            rfid_spool_id = cur_rfid.lastrowid
            cur_man = await conn.execute(
                """INSERT INTO spools (brand, material, subtype, color_name, color_hex, label_weight, weight_used)
                   VALUES ('Sunlu', 'PETG', 'Dryer', 'Black', '#111111', 1000, 50)"""
            )
            man_spool_id = cur_man.lastrowid
            await conn.execute(
                """INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock)
                   VALUES (?, 0, 0, ?, 0)""",
                (pid, man_spool_id),
            )
            await conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('ignore_ams_rfid', 'false')"
            )
            await conn.commit()
            return pid, rfid_spool_id, man_spool_id
        finally:
            await conn.close()

    return asyncio.run(_run())


def test_v958_ignore_ams_rfid_blocks_and_resumes_immediately():
    pid, rfid_spool_id, man_spool_id = _setup_printer_and_rfid_spool()
    assert db_mod.DEFAULT_SETTINGS["ignore_ams_rfid"] == "false"

    client = TestClient(main_mod.app)

    # Toggle ignore_ams_rfid ON via PATCH /api/settings and verify /api/dashboard + /api/mobile/bundle expose it
    res = client.patch("/api/settings", json={"ignore_ams_rfid": True})
    assert res.status_code == 200
    dash = client.get("/api/dashboard").json()
    assert dash["settings"]["ignore_ams_rfid"] is True
    bundle = client.get("/api/mobile/bundle").json()
    assert bundle["settings"]["ignore_ams_rfid"] is True

    # Simulate an incoming Bambu RFID tray matching rfid_spool_id on slot (0, 0)
    main_mod.hub.state["printer_id"] = pid
    main_mod.hub._last_rfid_sig.clear()
    tray_known = {
        "present": True,
        "is_rfid": True,
        "tray_uuid": "AABBCCDDEEFF00112233445566778899",
        "tag_uid": "TAG00112233",
        "tray_type": "PLA",
        "tray_sub_brands": "PLA Basic",
        "tray_info_idx": "GFA00",
        "tray_color": "FFFFFFFF",
        "tray_weight": 1000,
    }
    asyncio.run(main_mod.hub._sync_rfid_slot(0, 0, tray_known))

    # Slot 0 MUST remain on the manual dryer spool (NOT overwritten by RFID!)
    async def _read_slot_spool():
        conn = await db_mod.get_db()
        try:
            row = await conn.execute(
                "SELECT spool_id, manual_lock FROM slot_assignments WHERE printer_id = ? AND ams_id = 0 AND slot_id = 0",
                (pid,),
            )
            return await row.fetchone()
        finally:
            await conn.close()

    row = asyncio.run(_read_slot_spool())
    assert int(row["spool_id"]) == man_spool_id

    # Unknown brand-new RFID spool must also NOT be created when ignore_ams_rfid is True
    tray_brand_new = {
        "present": True,
        "is_rfid": True,
        "tray_uuid": "11223344556677889900AABBCCDDEEFF",
        "tag_uid": "NEW_TAG_99",
        "tray_type": "PLA",
        "tray_sub_brands": "PLA Matte",
        "tray_info_idx": "GFA01",
        "tray_color": "FF0000FF",
        "tray_weight": 1000,
    }
    asyncio.run(main_mod.hub._sync_rfid_slot(0, 1, tray_brand_new))

    async def _count_spools():
        conn = await db_mod.get_db()
        try:
            r = await conn.execute("SELECT COUNT(*) AS c FROM spools")
            return int((await r.fetchone())["c"])
        finally:
            await conn.close()

    assert asyncio.run(_count_spools()) == 2

    # Now toggle ignore_ams_rfid OFF -> must take effect immediately without 30s cache delay!
    res_off = client.patch("/api/settings", json={"ignore_ams_rfid": False})
    assert res_off.status_code == 200
    asyncio.run(main_mod.hub._sync_rfid_slot(0, 0, tray_known))
    row_after = asyncio.run(_read_slot_spool())
    assert int(row_after["spool_id"]) == rfid_spool_id


def test_v958_ams_rfid_hardware_endpoint_cloud_safe_and_allowed():
    _setup_printer_and_rfid_spool()
    client = TestClient(main_mod.app)
    main_mod.hub.state["driver_type"] = "bambu"

    # 1. Blocked cleanly when Cloud-Safe mode restricts MQTT writes
    with patch.object(main_mod.hub, "is_mqtt_write_restricted", return_value=True):
        r_blk = client.post(
            "/api/ams/rfid-settings",
            json={"ams_id": 0, "tray_read_option": False},
        )
        assert r_blk.status_code == 200
        body = r_blk.json()
        assert body["ok"] is False
        assert body["mqtt_write_restricted"] is True

    # 2. Allowed when LAN-Only / Developer Mode is active
    async def _fake_send(ams_id=0, tray_read_option=None, startup_read_option=None):
        if tray_read_option is not None:
            main_mod.hub.state["ams_rfid_insert_read"] = bool(tray_read_option)
        if startup_read_option is not None:
            main_mod.hub.state["ams_rfid_startup_read"] = bool(startup_read_option)
        return True

    with patch.object(main_mod.hub, "is_mqtt_write_restricted", return_value=False), patch.object(
        main_mod.hub, "send_ams_user_setting", new=AsyncMock(side_effect=_fake_send)
    ) as mock_send:
        r_ok = client.post(
            "/api/ams/rfid-settings",
            json={"ams_id": 0, "tray_read_option": False, "startup_read_option": False},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["ok"] is True
        assert body["ams_rfid_insert_read"] is False
        assert body["ams_rfid_startup_read"] is False
        mock_send.assert_awaited_once_with(
            ams_id=0,
            tray_read_option=False,
            startup_read_option=False,
        )


def test_v958_clear_lan_on_put_and_patch_preserves_empty_string_compat():
    pid, _, _ = _setup_printer_and_rfid_spool()
    client = TestClient(main_mod.app)

    async def _read_lan():
        conn = await db_mod.get_db()
        try:
            r = await conn.execute("SELECT ip_address, access_code FROM printers WHERE id = ?", (pid,))
            return await r.fetchone()
        finally:
            await conn.close()

    # Empty strings WITHOUT clear_lan must preserve existing LAN IP & Access Code
    r_keep = client.put("/api/printer", json={"ip_address": "", "access_code": ""})
    assert r_keep.status_code == 200
    row = asyncio.run(_read_lan())
    assert row["ip_address"] == "192.168.1.55"
    assert row["access_code"] == "12345678"

    # Explicit clear_lan=True on PUT /api/printer clears both fields
    r_clr1 = client.put("/api/printer", json={"clear_lan": True})
    assert r_clr1.status_code == 200
    row = asyncio.run(_read_lan())
    assert row["ip_address"] == ""
    assert row["access_code"] == ""

    # Restore values, then verify PATCH /api/printers/{id} with clear_lan=True clears both
    client.patch(f"/api/printers/{pid}", json={"ip_address": "192.168.1.77", "access_code": "87654321"})
    row = asyncio.run(_read_lan())
    assert row["ip_address"] == "192.168.1.77"
    assert row["access_code"] == "87654321"

    r_clr2 = client.patch(f"/api/printers/{pid}", json={"clear_lan": True})
    assert r_clr2.status_code == 200
    row = asyncio.run(_read_lan())
    assert row["ip_address"] == ""
    assert row["access_code"] == ""


def test_v958_mobile_sync_ops_persists_slot_manual_lock():
    pid, rfid_spool_id, man_spool_id = _setup_printer_and_rfid_spool()
    client = TestClient(main_mod.app)

    r_sync = client.post(
        "/api/mobile/sync-ops",
        json={
            "ops": [
                {
                    "op_id": "op-lock-1",
                    "kind": "slot",
                    "printer_id": pid,
                    "ams_id": 0,
                    "slot_id": 0,
                    "spool_id": man_spool_id,
                    "manual_lock": True,
                }
            ]
        },
    )
    assert r_sync.status_code == 200

    async def _read_slot():
        conn = await db_mod.get_db()
        try:
            r = await conn.execute(
                "SELECT spool_id, manual_lock FROM slot_assignments WHERE printer_id = ? AND ams_id = 0 AND slot_id = 0",
                (pid,),
            )
            return await r.fetchone()
        finally:
            await conn.close()

    row = asyncio.run(_read_slot())
    assert int(row["spool_id"]) == man_spool_id
    assert int(row["manual_lock"]) == 1

    # Even with ignore_ams_rfid=false, locked slot MUST NOT be overwritten by incoming RFID!
    main_mod.hub.state["printer_id"] = pid
    main_mod.hub._last_rfid_sig.clear()
    tray_known = {
        "present": True,
        "is_rfid": True,
        "tray_uuid": "AABBCCDDEEFF00112233445566778899",
        "tag_uid": "TAG00112233",
        "tray_type": "PLA",
        "tray_sub_brands": "PLA Basic",
        "tray_info_idx": "GFA00",
        "tray_color": "FFFFFFFF",
        "tray_weight": 1000,
    }
    asyncio.run(main_mod.hub._sync_rfid_slot(0, 0, tray_known))
    row_after = asyncio.run(_read_slot())
    assert int(row_after["spool_id"]) == man_spool_id
    assert int(row_after["manual_lock"]) == 1


def test_v958_ui_and_android_contracts():
    pc_html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    main_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")

    # PC UI contracts
    assert 'id="chk-ignore-ams-rfid"' in pc_html
    assert 'id="btn-clear-lan-printer"' in pc_html
    assert 'id="pc-ams-hw-rfid-row"' in pc_html
    assert 'id="btn-pc-rfid-insert"' in pc_html
    assert 'id="btn-pc-rfid-startup"' in pc_html
    assert "clearPcPrinterLan" in pc_js
    assert "togglePcHardwareAmsRfid" in pc_js
    assert "📡 LAN-Only" in pc_js

    # Android HTML/JS contracts
    assert 'id="sm-slot-lock"' in mob_html
    assert 'id="st-ignore-ams-rfid"' in mob_html
    assert 'id="btn-mob-test-lan"' in mob_html
    assert 'id="btn-mob-clear-lan"' in mob_html
    assert 'id="mob-hw-rfid-row"' in mob_html
    assert "testLanMqttAsync" in mob_html
    assert "__onNativeLanTestResult" in mob_html
    assert "clearMobilePrinterLan" in mob_html
    assert "toggleMobHardwareAmsRfid" in mob_html
    assert "ignore_ams_rfid" in mob_html
    assert "📡 LAN-Only" in mob_html

    # Android Java non-blocking LAN MQTT test contract
    assert "public void testLanMqttAsync" in main_java
    assert "__onNativeLanTestResult" in main_java
