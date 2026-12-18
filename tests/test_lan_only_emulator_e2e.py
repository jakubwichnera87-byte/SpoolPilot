"""End-to-end realistic simulation tests against the wire-level Bambu LAN/AMS/FTPS Hardware Emulator.

Zero `import *`. Exercises real TLS MQTT v3.1.1 + real Implicit TLS FTPS + real `PrinterHub` + FastAPI
across LAN-Only auto-detection, Authorization Control lock/unlock, AMS Virtual RFID + PA K push,
hardware RFID reader disable, cross-color Auto-Refill spoof, G-code Wizard -> FTPS direct LAN print,
automatic FTPS `.3mf` archival + ColorTimelineBar + mid-print Skip Objects, cold-extrusion & G-code
safety guards, Precision Accounting v2 completion, Deep Analytics, and offline Android -> PC sync-ops.
"""

from __future__ import annotations

import asyncio
import copy
import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from backend import core, db
from backend.main import app
from backend.services.lan_pro import parse_bambu_ssdp_packet
from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator, build_realistic_multicolor_3mf


async def _wait_until(predicate: Any, timeout_s: float = 8.0, step_s: float = 0.1) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        res = predicate()
        if asyncio.iscoroutine(res):
            res = await res
        if res:
            return True
        await asyncio.sleep(step_s)
    return False


@pytest.mark.asyncio
async def test_full_lan_only_printer_and_ams_emulator_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Start wire-level Bambu Printer + 4-Slot AMS + Implicit FTPS emulator (with A1 PROT P rejection quirk enabled
    # so we simultaneously prove automatic PROT P -> PROT C fallback over TLS!)
    emu = BambuLanPrinterEmulator(
        serial_number="0309CA471800745",
        access_code="87654321",
        model="A1 Mini",
        reject_ftps_prot_p=True,
    )
    emu.start()

    test_data_dir = tmp_path / "sp_data"
    test_data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(test_data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(test_data_dir))
    monkeypatch.setenv("SPOOLPILOT_FTPS_PORT", str(emu.ftps_port))
    monkeypatch.setenv("SPOOLPILOT_FAST_FTPS_FETCH", "1")
    db._DB_INITIALIZED = False
    orig_hub_state = copy.deepcopy(core.hub.state)

    try:
        # 1. Verify SSDP LAN-Only packet parser
        ssdp_info = parse_bambu_ssdp_packet(emu.build_ssdp_packet(lan_only=True), sender_ip="127.0.0.1")
        assert ssdp_info is not None
        assert ssdp_info["serial_number"] == "0309CA471800745"
        assert ssdp_info["model"] == "A1 Mini"
        assert ssdp_info["lan_only"] is True
        assert ssdp_info["connect_mode"] == "lan"

        await db.init_db()
        await core.hub.start()
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8090") as client:
                # 2. Test connection with WRONG access code -> clear auth rejection
                bad_probe = await client.post(
                    "/api/printers/test-connection",
                    json={
                        "driver_type": "bambu",
                        "ip_address": emu.ip_with_mqtt_port,
                        "access_code": "00000000",
                        "serial_number": emu.serial_number,
                    },
                )
                assert bad_probe.status_code == 200
                bad_j = bad_probe.json()
                assert bad_j["ok"] is False
                assert "LAN access code" in bad_j["hint"] and "Cloud" not in bad_j["message"]

                args = dict(driver_type="bambu", ip_address=emu.ip_with_mqtt_port,
                            access_code=emu.access_code, serial_number=emu.serial_number)
                with monkeypatch.context() as mp:
                    def ack_only(*_args):
                        emu.publish_frame({"print": {"command": "pushall", "result": "success"}})
                        emu.publish_frame({"print": {"gcode_state": "IDLE"}}, serial="WRONG-SERIAL")
                    mp.setattr(emu, "publish_report", ack_only)
                    pending = (await client.post("/api/printers/test-connection", json=args)).json()
                    assert pending["lan_mqtt_ok"] and not pending["telemetry_received"]
                    assert not pending["ok"] and "serial number" in pending["hint"]

                # 3. Test connection with VALID access code -> Direct LAN TLS MQTT + Implicit FTPS (PROT C fallback) OK!
                good_probe = await client.post(
                    "/api/printers/test-connection",
                    json={
                        "driver_type": "bambu",
                        "ip_address": emu.ip_with_mqtt_port,
                        "access_code": emu.access_code,
                        "serial_number": emu.serial_number,
                    },
                )
                assert good_probe.status_code == 200
                good_j = good_probe.json()
                assert good_j["ok"] is True
                assert good_j.get("lan_mqtt_ok") is True
                assert good_j["telemetry_received"] and "Dev ready" not in good_j["message"]
                assert good_j.get("lan_ftps_ok") is True

                # 4. Bind LAN-Only printer WITHOUT any Bambu Cloud account!
                add_pr = await client.post(
                    "/api/printers",
                    json={
                        "name": "Warsztat A1 Mini LAN",
                        "model": "A1 Mini",
                        "serial_number": emu.serial_number,
                        "ip_address": emu.ip_with_mqtt_port,
                        "access_code": emu.access_code,
                        "ams_type": "ams_lite",
                        "ams_count": 1,
                    },
                )
                assert add_pr.status_code == 200

                # Wait for PrinterHub to auto-connect over Direct LAN TLS MQTT and unlock Pro tier
                connected = await _wait_until(
                    lambda: bool(core.hub.state.get("lan_connected") and core.hub.state.get("printer_online")),
                    timeout_s=8.0,
                )
                assert connected, f"PrinterHub failed to connect via Direct LAN MQTT: {core.hub.state}"

                dash_r = await client.get("/api/dashboard")
                assert dash_r.status_code == 200
                dash = dash_r.json()
                assert dash["lan_mode"]["tier"] == "lan_unlocked"
                assert dash["lan_mode"]["lan_mqtt_connected"] is True
                assert "virtual_rfid" in dash["lan_mode"]["unlocked_features"]
                assert "skip_objects" in dash["lan_mode"]["unlocked_features"]

                # 5. Dynamic Unknown RFID Spool Insertion into A4 -> Official Bambu Color Match + Zero Duplicates
                emu.insert_unknown_rfid_spool(
                    slot_id=3,
                    tray_type="PLA",
                    sub_brand="PLA Matte",
                    color_rgba="9B9EA0FF",
                    tray_uuid="1234567890ABCDEF1234567890ABCDEF",
                    tag_uid="E0040100AABBCCDD",
                )
                # Unknown Lite RFID waits for explicit user choice, even with an exact Bambu colour.
                async def _has_ash_gray_rfid() -> bool:
                    r = await client.get("/api/spools")
                    items = r.json()
                    if isinstance(items, dict):
                        items = items.get("spools") or items.get("items") or []
                    matches = [
                        s for s in items if str(s.get("tray_uuid") or "").upper() == "1234567890ABCDEF1234567890ABCDEF"
                    ]
                    return len(matches) == 1

                assert await _wait_until(lambda: (core.hub.state.get("ams_trays", {}).get("0:3", {})
                    .get("tag_uid") == "E0040100AABBCCDD"), timeout_s=6.0)
                assert not await _has_ash_gray_rfid()
                created = await client.post("/api/spools", json=dict(brand="Bambu Lab", material="PLA",
                    subtype="Matte", color_name="Ash Gray", rgba="9B9EA0FF", label_weight=1000))
                link = await client.post("/api/slots/assign", json=dict(ams_id=0, slot_id=3,
                    spool_id=created.json()["id"], link_tag="E0040100AABBCCDD",
                    link_uuid="1234567890ABCDEF1234567890ABCDEF"))
                assert link.status_code == 200 and await _has_ash_gray_rfid()
                # Re-broadcasting same RFID telemetry must NOT duplicate the spool
                emu.publish_report()
                await asyncio.sleep(0.25)
                spools_list = (await client.get("/api/spools")).json()
                if isinstance(spools_list, dict):
                    spools_list = spools_list.get("spools") or []
                rfid_matches = [
                    s for s in spools_list if str(s.get("tray_uuid") or "").upper() == "1234567890ABCDEF1234567890ABCDEF"
                ]
                assert len(rfid_matches) == 1
                assert not str(rfid_matches[0]["color_name"]).startswith("#")

                # 6. Create 3rd-party spool with custom PA K=0.036, assign to A2, and push Virtual RFID + PA K to AMS!
                esun_r = await client.post(
                    "/api/spools",
                    json={
                        "brand": "eSUN",
                        "material": "PLA",
                        "subtype": "PLA+",
                        "color_name": "Pitch Black",
                        "rgba": "161616FF",
                        "label_weight": 1000,
                        "core_weight": 230,
                        "density_g_cm3": 1.32,
                        "flow_ratio": 0.98,
                        "pa_k": 0.036,
                    },
                )
                assert esun_r.status_code == 200
                esun_id = int(esun_r.json()["id"])

                # Also ensure slot A1 has an assigned Bambu Green spool so multicolor print deducts both A1 & A2
                a1_spools = [
                    s for s in spools_list if "00AE42" in str(s.get("rgba") or "").upper()
                ]
                if a1_spools:
                    a1_id = int(a1_spools[0]["id"])
                else:
                    g_r = await client.post(
                        "/api/spools",
                        json={
                            "brand": "Bambu Lab",
                            "material": "PLA",
                            "subtype": "Basic",
                            "color_name": "Bambu Green",
                            "rgba": "00AE42FF",
                            "label_weight": 1000,
                            "core_weight": 250,
                            "density_g_cm3": 1.24,
                        },
                    )
                    a1_id = int(g_r.json()["id"])

                await client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": a1_id})
                await client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 1, "spool_id": esun_id})

                # Omit spool_id deliberately so push-spool resolves it directly from slot_assignments!
                push_r = await client.post(
                    "/api/lan/ams/push-spool",
                    json={"ams_id": 0, "slot_id": 1},
                )
                assert push_r.status_code == 200
                push_j = push_r.json()
                assert push_j["ok"] is True
                assert push_j["spool_id"] == esun_id
                assert push_j["pushed_pa_k"] is True

                assert await _wait_until(
                    lambda: abs(float(emu.state["ams"]["ams"][0]["tray"][1].get("k") or 0) - 0.036) < 1e-4,
                    timeout_s=4.0,
                )

                # 7. Hardware RFID Reader OFF + Auto-Refill ON + Cross-Color Backup Spoof (A1 -> A3)
                rfid_off_r = await client.post(
                    "/api/lan/ams/rfid-settings",
                    json={"ams_id": 0, "tray_read_option": False, "calibrate_remain_flag": False},
                )
                assert rfid_off_r.status_code == 200
                assert await _wait_until(
                    lambda: emu.state["ams"]["tray_read_option"] is False,
                    timeout_s=4.0,
                )

                spoof_r = await client.post(
                    "/api/lan/ams/spoof-backup",
                    json={"primary_ams_id": 0, "primary_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 2},
                )
                assert spoof_r.status_code == 200
                assert await _wait_until(
                    lambda: emu.state["ams"]["ams"][0]["tray"][2]["tray_color"]
                    == emu.state["ams"]["ams"][0]["tray"][0]["tray_color"],
                    timeout_s=4.0,
                )

                # 8. Firmware 01.08+ Authorization Control Lock (`HMS_0500_0500_0001_0007`) & Dev Mode Unlock Recovery
                emu.set_authorization_lock(True)
                assert await _wait_until(
                    lambda: bool(core.hub.state.get("mqtt_write_blocked")),
                    timeout_s=4.0,
                )
                locked_st = (await client.get("/api/lan/status")).json()
                assert locked_st["tier"] == "lan_locked"
                assert locked_st["mqtt_write_restricted"] is True

                # SD card FTPS read STILL works even when MQTT writes are locked!
                sd_list_r = await client.get("/api/lan/sdcard/files", params={"directory": "/cache"})
                assert sd_list_r.status_code == 200
                assert any("DualColor_Gears" in f["name"] for f in sd_list_r.json()["files"])

                # Unlock Developer Mode on printer & call retest-unlock
                emu.set_authorization_lock(False)
                unlock_r = await client.post("/api/lan/retest-unlock")
                assert unlock_r.status_code == 200
                assert unlock_r.json()["tier"] == "lan_unlocked"

                # 9. Safety Guards: Cold-extrusion guard at 25°C & dangerous M997 macro block
                cold_jog = await client.post(
                    "/api/lan/control/jog",
                    json={"axis": "E", "step_mm": 10.0, "feedrate": 300},
                )
                assert cold_jog.status_code == 400

                bad_macro = await client.post(
                    "/api/lan/control/gcode",
                    json={"gcode": "M997"},
                )
                assert bad_macro.status_code == 400

                # Heat nozzle to 215°C via LAN Pro control, then verify E+5mm extrude succeeds while IDLE!
                heat_r = await client.post(
                    "/api/lan/control/temperature",
                    json={"target": "nozzle", "temp_c": 215},
                )
                assert heat_r.status_code == 200
                assert await _wait_until(lambda: float(core.hub.state.get("nozzle_temp") or 0) >= 200.0, timeout_s=4.0)

                hot_jog = await client.post(
                    "/api/lan/control/jog",
                    json={"axis": "E", "step_mm": 5.0, "feedrate": 300},
                )
                assert hot_jog.status_code == 200

                fan_r = await client.post(
                    "/api/lan/control/fan",
                    json={"fan": "part", "pct": 80},
                )
                assert fan_r.status_code == 200

                # 10. G-code Studio Wizard -> 1-Click FTPS Upload & Direct LAN Print Start!
                local_3mf = build_realistic_multicolor_3mf(
                    tmp_path / "Wizard_DualColor_Gears.gcode.3mf",
                    title="DualColor_Gears",
                    slot1_g=24.0,
                    slot2_g=16.0,
                )
                with local_3mf.open("rb") as fh:
                    wiz_r = await client.post(
                        "/api/gcode-studio/wizard/apply-file",
                        files={"file": ("DualColor_Gears.gcode.3mf", fh, "application/octet-stream")},
                        data={
                            "config_json": json.dumps(
                                {
                                    "printer_model": "A1 Mini",
                                    "bed_cooldown_enabled": True,
                                    "bed_cooldown_temp_c": 38,
                                    "led_blink_enabled": True,
                                }
                            )
                        },
                    )
                assert wiz_r.status_code == 200, wiz_r.text
                dl_token = wiz_r.json()["download_token"]

                dispatch_r = await client.post(
                    "/api/lan/sdcard/print-wizard-token",
                    json={
                        "download_token": dl_token,
                        "start_print": True,
                        "plate_index": 1,
                        "ams_mapping": [0, 1],
                        "bed_leveling": True,
                        "flow_cali": False,
                        "use_ams": True,
                    },
                )
                assert dispatch_r.status_code == 200
                assert dispatch_r.json()["ok"] is True
                assert len(emu.ftps.uploaded_files) >= 1

                # Wait for PrinterHub to see RUNNING + fetch & analyze active .3mf over Implicit FTPS!
                async def _ftps_3mf_analyzed() -> bool:
                    if str(core.hub.state.get("gcode_state") or "").upper() != "RUNNING":
                        return False
                    objs_resp = (await client.get("/api/lan/objects")).json()
                    return len(objs_resp.get("objects") or []) == 2

                assert await _wait_until(_ftps_3mf_analyzed, timeout_s=8.0)

                # Verify ColorTimelineBar upcoming_color_changes & plate objects are live on Dashboard!
                emu.simulate_print_progress(percent=20, layer=2, remaining_min=24, tray_now="0")
                await asyncio.sleep(0.3)
                live_dash = (await client.get("/api/dashboard")).json()
                apf = live_dash.get("active_print_filament") or (live_dash.get("printer") or {}).get("active_print_filament")
                assert apf is not None
                ncc = apf.get("next_color_change")
                assert ncc is not None and len(ncc.get("schedule") or []) >= 1
                assert len(live_dash["lan_mode"]["objects"]) == 2

                # Motion G28 macro MUST be blocked while print is RUNNING!
                homing_during_print = await client.post(
                    "/api/lan/control/gcode",
                    json={"gcode": "G28"},
                )
                assert homing_during_print.status_code in (400, 409)

                # 11. Mid-Print Skip Object #102 (`Idler_Gear.stl`) -> real MQTT skip_objects + gram refund!
                skip_r = await client.post(
                    "/api/lan/skip-objects",
                    json={"object_ids": [102]},
                )
                assert skip_r.status_code == 200
                skip_j = skip_r.json()
                assert skip_j["ok"] is True
                skipped_obj_102 = next((o for o in skip_j["objects"] if int(o["id"]) == 102), None)
                assert skipped_obj_102 is not None and skipped_obj_102["skipped"] is True
                assert await _wait_until(lambda: 102 in (emu.state.get("s_obj") or []), timeout_s=4.0)

                # 12. Complete Print -> Verify Precision Accounting v2 Deduction + Cool Bed + Clear Plate + Deep Analytics!
                emu.simulate_print_finish(bed_temp_c=52.0)

                async def _print_completed_in_db() -> bool:
                    pr_r = await client.get("/api/prints")
                    pdata = pr_r.json()
                    items = pdata.get("prints") or pdata.get("items") or pdata if isinstance(pdata, dict) else pdata
                    return any(str(p.get("status") or "").lower() == "completed" for p in items)

                assert await _wait_until(_print_completed_in_db, timeout_s=8.0)

                prints_resp = (await client.get("/api/prints")).json()
                p_items = prints_resp.get("prints") or prints_resp.get("items") or []
                done_print = next(p for p in p_items if str(p.get("status") or "").lower() == "completed")
                assert float(done_print["filament_grams"]) > 0.0
                # Skipped 40% object from layer 2/10 onward -> total deducted must be meaningfully below unskipped 40g+waste
                assert float(done_print["filament_grams"]) < 38.0

                cool_r = await client.post("/api/printer/cool-bed-now", json={"arm": True})
                assert cool_r.status_code == 200
                clear_r = await client.post("/api/printer/clear-plate", json={"washed_pei": True})
                assert clear_r.status_code == 200

                analytics_r = await client.get("/api/analytics", params={"days": 30})
                assert analytics_r.status_code == 200
                an = analytics_r.json()
                assert an["summary"]["completed_count"] >= 1
                assert an["summary"]["estimated_meters"] > 0
                assert "streaks" in an and an["streaks"]["current_ok_prints"] >= 1
                assert "multicolor" in an
                assert "size_buckets" in an

                # 13. Offline Android -> PC Turn-On Sync-Ops Reconciliation (temp spool ID + slot + weigh + shop + clear_plate)
                sync_r = await client.post(
                    "/api/mobile/sync-ops",
                    json={
                        "ops": [
                            {
                                "op_id": "emu_op_create_1",
                                "kind": "spool_create",
                                "ts": "2026-12-15T15:00:00Z",
                                "client_temp_id": -777,
                                "spool_data": {
                                    "brand": "Fiberlogy",
                                    "material": "PETG",
                                    "subtype": "Easy PETG",
                                    "color_name": "Orange",
                                    "rgba": "FF6A13FF",
                                    "label_weight": 850,
                                    "core_weight": 240,
                                },
                            },
                            {
                                "op_id": "emu_op_slot_1",
                                "kind": "slot",
                                "ts": "2026-12-15T15:00:02Z",
                                "ams_id": 255,
                                "slot_id": 0,
                                "spool_id": -777,
                            },
                            {
                                "op_id": "emu_op_shop_1",
                                "kind": "shop_add",
                                "ts": "2026-12-15T15:00:05Z",
                                "shop_data": {
                                    "brand": "Bambu Lab",
                                    "material": "PLA",
                                    "subtype": "Matte",
                                    "color_name": "Ash Gray",
                                    "rgba": "9B9EA0FF",
                                    "qty": 2,
                                    "is_refill": True,
                                },
                            },
                            {
                                "op_id": "emu_op_plate_1",
                                "kind": "clear_plate",
                                "ts": "2026-12-15T15:00:07Z",
                                "notes": "washed",
                            },
                        ]
                    },
                )
                assert sync_r.status_code == 200
                sync_j = sync_r.json()
                assert sync_j["ok"] is True
                assert sync_j["applied"] == 4
                assert "-777" in {str(k) for k in sync_j["id_map"].keys()}

                shop_list = (await client.get("/api/shopping-list")).json()["items"]
                assert any(it["color_name"] == "Ash Gray" and int(it["qty"]) == 2 for it in shop_list)
        finally:
            await core.hub.stop()
            core.hub.state.clear()
            core.hub.state.update(orig_hub_state)
            core.hub._active_session = None
            core.hub._printer_sessions.clear()
            db._DB_INITIALIZED = False
    finally:
        emu.stop()
