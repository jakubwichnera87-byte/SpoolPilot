"""Comprehensive v8.3.84 regression tests for:
1. 1-Click Smart 0g AMS Auto-Refill Any-Color + 3-Strategy Auto-RFID Solver
   (instant_backup_clone, instant_source_clone, rfid_tip_unlock), firmware
   print_option.auto_switch_filament, filam_bak backup-group decoding, and
   automatic post-print color/RFID restore.
2. AMS Dryer Feed Bypass (External Dryer Spool routed into an AMS/AMS Lite
   inlet while a completely different spool stays parked on the physical holder):
   - parked spool memory & 1-click restore,
   - _sync_rfid_slot bypass protection (zero RFID overwrite!),
   - rfid_drift warning detection,
   - accurate gram deduction strictly on dryer_spool_id (parked spool untouched!),
   - multi-bypass safety (RFID auto-read stays OFF until last bypass ends),
   - _build_slots_view & mobile standalone bundle exposure.
3. Exhaustive Polish PC & Windows PDF Manual (`docs/SpoolPilot_Instrukcja_PC_Windows.pdf`)
   and `GET /docs/manual.pdf` route + PC & Android UI parity.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))

    from backend import db, main as main_mod
    hub = main_mod.hub

    asyncio.run(db.init_db())
    hub._slot_overrides = {}
    hub._ams_lite_unlock_watch = None
    hub.state["ams_lite_unlock"] = None
    hub.state["ams_backup_groups"] = []
    hub.state["ams_auto_switch"] = None
    hub.state["ams_slot_overrides"] = {}
    hub.state["ams_trays"] = {}
    hub.state["driver_type"] = "bambu"
    hub.state["printer_id"] = 1
    hub.state["connected"] = True
    hub.state["printer_online"] = True
    hub.state["lan_connected"] = True

    sent_commands: list[dict] = []

    def _fake_publish(payload: dict) -> bool:
        sent_commands.append(payload)
        return True

    monkeypatch.setattr(hub, "_publish_command", _fake_publish)

    async def _seed():
        conn = await db.get_db()
        try:
            await conn.execute(
                """
                INSERT OR REPLACE INTO printers
                    (id, name, model, brand, driver_type, serial_number, ip_address, access_code,
                     ams_type, ams_count, ht_count, is_active)
                VALUES (1, 'Bambu A1 Mini', 'A1 Mini', 'Bambu Lab', 'bambu', '0309AA12345', '192.168.1.50',
                        '12345678', 'ams_lite', 1, 0, 1)
                """
            )
            # Spool 1: Bambu PLA Red (source / parked hub spool)
            await conn.execute(
                """
                INSERT INTO spools
                    (id, brand, material, subtype, color_name, rgba, label_weight, weight_used,
                     pa_k, nozzle_temp, nozzle_temp_min, nozzle_temp_max, bed_temp,
                     tray_uuid, tag_uid, archived)
                VALUES
                    (1, 'Bambu Lab', 'PLA', 'Basic', 'Red', 'FF0000FF', 1000, 950,
                     0.020, 220, 190, 230, 65, 'AAA111222333', 'TAGRED001', 0)
                """
            )
            # Spool 2: Sunlu PLA Blue (editable backup spool)
            await conn.execute(
                """
                INSERT INTO spools
                    (id, brand, material, subtype, color_name, rgba, label_weight, weight_used,
                     pa_k, nozzle_temp, nozzle_temp_min, nozzle_temp_max, bed_temp,
                     archived)
                VALUES
                    (2, 'Sunlu', 'PLA', 'Basic', 'Blue', '0044FFFF', 1000, 200,
                     0.024, 215, 190, 225, 60, 0)
                """
            )
            # Spool 3: eSUN PETG Black inside External Dryer
            await conn.execute(
                """
                INSERT INTO spools
                    (id, brand, material, subtype, color_name, rgba, label_weight, weight_used,
                     pa_k, nozzle_temp, nozzle_temp_min, nozzle_temp_max, bed_temp,
                     notes, archived)
                VALUES
                    (3, 'eSUN', 'PETG', 'Basic', 'Black', '111111FF', 1000, 100,
                     0.042, 245, 230, 260, 75, 'Sunlu S2 Dryer', 0)
                """
            )
            await conn.execute(
                "INSERT OR REPLACE INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (1, 0, 0, 1, 0)"
            )
            await conn.execute(
                "INSERT OR REPLACE INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (1, 0, 1, 2, 1)"
            )
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())
    client = TestClient(main_mod.app)
    return {"client": client, "hub": hub, "sent": sent_commands, "db": db}


def test_decode_filam_bak_groups_and_print_option(isolated_env):
    hub = isolated_env["hub"]
    sent = isolated_env["sent"]

    # Bitmask 3 = bits 0 & 1 -> 0:0 (A1) and 0:1 (A2); bitmask 24 = bits 3 & 4 -> 0:3 (A4) & 1:0 (B1)
    groups = hub.decode_filam_bak_groups([3, 1, 24])
    assert groups == [["0:0", "0:1"], ["0:3", "1:0"]]

    asyncio.run(hub._update_ams_and_trays({"filam_bak": [3], "auto_switch_filament": True, "ams": {"insert_flag": True, "power_on_flag": False}}))
    assert hub.state["ams_backup_groups"] == [["0:0", "0:1"]]
    assert hub.is_pair_in_backup_group(0, 0, 0, 1) is True
    assert hub.is_pair_in_backup_group(0, 0, 0, 2) is False
    assert hub.state["ams_auto_switch"] is True
    assert hub.state["ams_rfid_insert_read"] is True
    assert hub.state["ams_rfid_startup_read"] is False

    ok = asyncio.run(hub.send_print_option(auto_switch_filament=False))
    assert ok is True
    assert hub.state["ams_auto_switch"] is False
    po_cmds = [c["print"] for c in sent if c.get("print", {}).get("command") == "print_option"]
    assert po_cmds and po_cmds[-1]["auto_switch_filament"] is False


def test_smart_auto_refill_all_three_rfid_strategies_and_auto_restore(isolated_env):
    client = isolated_env["client"]
    hub = isolated_env["hub"]
    sent = isolated_env["sent"]

    # --- Strategy 1: instant_backup_clone (A1 = Bambu RFID, A2 = editable non-RFID) ---
    hub.state["ams_trays"] = {
        "0:0": {"present": True, "is_rfid": True, "tag_uid": "TAGRED001", "tray_type": "PLA", "tray_info_idx": "GFA00", "rgba": "FF0000FF", "hex": "#FF0000", "nozzle_temp_min": 190, "nozzle_temp_max": 230},
        "0:1": {"present": True, "is_rfid": False, "tag_uid": "", "tray_type": "PLA", "tray_info_idx": "GFL99", "rgba": "0044FFFF", "hex": "#0044FF", "nozzle_temp_min": 190, "nozzle_temp_max": 225},
    }
    r1 = client.post("/api/ams/smart-auto-refill", json={"source_ams_id": 0, "source_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 1, "auto_restore_on_finish": True})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["strategy"] == "instant_backup_clone"
    assert d1["spoofed_side"] == "backup"
    assert d1["requires_tip_reinsert"] is False
    assert d1["sent_backup_toggle"] is True
    assert d1["sent_filament"] is True
    # Verify MQTT cloned A1's GFA00 + FF0000FF onto A2 (tray_id=1)
    fs_cmds = [c["print"] for c in sent if c.get("print", {}).get("command") == "ams_filament_setting"]
    assert fs_cmds[-1]["tray_id"] == 1
    assert fs_cmds[-1]["tray_info_idx"] == "GFA00"
    assert fs_cmds[-1]["tray_color"] == "FF0000FF"

    # --- Strategy 2: instant_source_clone (A1 = non-RFID, A2 = Bambu RFID!) ---
    sent.clear()
    hub.state["ams_trays"] = {
        "0:0": {"present": True, "is_rfid": False, "tag_uid": "", "tray_type": "PLA", "tray_info_idx": "GFL99", "rgba": "00FF00FF", "hex": "#00FF00", "nozzle_temp_min": 190, "nozzle_temp_max": 225},
        "0:1": {"present": True, "is_rfid": True, "tag_uid": "TAGBLUE99", "tray_type": "PLA", "tray_info_idx": "GFA01", "rgba": "0044FFFF", "hex": "#0044FF", "nozzle_temp_min": 195, "nozzle_temp_max": 230},
    }
    r2 = client.post("/api/ams/smart-auto-refill", json={"source_ams_id": 0, "source_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 1, "auto_restore_on_finish": True})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["strategy"] == "instant_source_clone"
    assert d2["spoofed_side"] == "source"
    assert d2["spoofed_label"] == "A1"
    assert d2["requires_tip_reinsert"] is False
    fs_cmds = [c["print"] for c in sent if c.get("print", {}).get("command") == "ams_filament_setting"]
    assert fs_cmds[-1]["tray_id"] == 0
    assert fs_cmds[-1]["tray_info_idx"] == "GFA01"
    assert fs_cmds[-1]["tray_color"] == "0044FFFF"

    # Auto-restore on print finish must restore A1 (the spoofed_side="source" slot!) to GFL99 + 00FF00FF
    sent.clear()
    restored = asyncio.run(hub._maybe_auto_restore_ams_refill_spoof(1, True))
    assert restored is True
    fs_rest = [c["print"] for c in sent if c.get("print", {}).get("command") == "ams_filament_setting"]
    assert fs_rest[-1]["tray_id"] == 0
    assert fs_rest[-1]["tray_info_idx"] == "GFL99"
    assert fs_rest[-1]["tray_color"] == "00FF00FF"

    # --- Strategy 3: rfid_tip_unlock (BOTH A1 & A2 have Bambu RFID!) ---
    sent.clear()
    hub.state["ams_trays"] = {
        "0:0": {"present": True, "is_rfid": True, "tag_uid": "TAGRED001", "tray_type": "PLA", "tray_info_idx": "GFA00", "rgba": "FF0000FF", "hex": "#FF0000", "nozzle_temp_min": 190, "nozzle_temp_max": 230},
        "0:1": {"present": True, "is_rfid": True, "tag_uid": "TAGBLUE99", "tray_type": "PLA", "tray_info_idx": "GFA01", "rgba": "0044FFFF", "hex": "#0044FF", "nozzle_temp_min": 195, "nozzle_temp_max": 230},
    }
    r3 = client.post("/api/ams/smart-auto-refill", json={"source_ams_id": 0, "source_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 1, "auto_restore_on_finish": True})
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["strategy"] == "rfid_tip_unlock"
    assert d3["requires_tip_reinsert"] is True
    assert d3["unlock_state"]["status"] == "waiting_remove"
    # Simulate user pulling tip out 3 cm -> then pushing back in (no RFID tag!)
    hub.state["ams_trays"]["0:1"]["present"] = False
    hub.state["ams_trays"]["0:1"]["is_rfid"] = False
    hub.state["ams_trays"]["0:1"]["tag_uid"] = ""
    asyncio.run(hub._check_ams_lite_unlock_watch())
    assert hub.state["ams_lite_unlock"]["status"] == "waiting_reinsert"
    hub.state["ams_trays"]["0:1"]["present"] = True
    asyncio.run(hub._check_ams_lite_unlock_watch())
    assert hub.state["ams_lite_unlock"]["status"] == "completed"
    fs_cmds = [c["print"] for c in sent if c.get("print", {}).get("command") == "ams_filament_setting"]
    assert fs_cmds[-1]["tray_id"] == 1
    assert fs_cmds[-1]["tray_info_idx"] == "GFA00"


def test_dryer_feed_bypass_full_lifecycle_rfid_protection_and_restore(isolated_env):
    client = isolated_env["client"]
    hub = isolated_env["hub"]
    sent = isolated_env["sent"]
    db = isolated_env["db"]

    # Physical slot A1 currently holds Bambu RFID Red (spool #1), A2 holds Sunlu Blue (spool #2)
    hub.state["ams_trays"] = {
        "0:0": {"present": True, "is_rfid": True, "tag_uid": "TAGRED001", "tray_uuid": "AAA111222333", "tray_type": "PLA", "tray_info_idx": "GFA00", "rgba": "FF0000FF", "hex": "#FF0000", "nozzle_temp_min": 190, "nozzle_temp_max": 230},
        "0:1": {"present": True, "is_rfid": False, "tag_uid": "", "tray_type": "PLA", "tray_info_idx": "GFL99", "rgba": "0044FFFF", "hex": "#0044FF", "nozzle_temp_min": 190, "nozzle_temp_max": 225},
    }

    # 1. Enable Dryer Feed Bypass on A1 (0:0) with eSUN PETG Black (#3) from Sunlu S2
    r_en = client.post("/api/ams/dryer-feed/enable", json={
        "ams_id": 0,
        "slot_id": 0,
        "spool_id": 3,
        "dryer_label": "Sunlu S2 65°C",
        "suppress_rfid": True,
        "send_k_factor": True,
    })
    assert r_en.status_code == 200
    d_en = r_en.json()
    assert d_en["ok"] is True
    assert d_en["override"]["dryer_spool_id"] == 3
    assert d_en["override"]["parked_spool_id"] == 1
    assert d_en["requires_tip_reinsert"] is True
    assert hub.is_slot_bypassed(1, 0, 0) is True

    # 2. Verify _sync_rfid_slot MUST NOT overwrite bypassed slot A1 even if parked Bambu RFID broadcasts again!
    hub._last_rfid_sig.clear()
    asyncio.run(hub._sync_rfid_slot(0, 0, hub.state["ams_trays"]["0:0"]))

    async def _check_assigned(ams_id: int, slot_id: int):
        conn = await db.get_db()
        try:
            c = await conn.execute("SELECT spool_id, manual_lock FROM slot_assignments WHERE printer_id=1 AND ams_id=? AND slot_id=?", (ams_id, slot_id))
            return await c.fetchone()
        finally:
            await conn.close()

    row_a1 = asyncio.run(_check_assigned(0, 0))
    assert row_a1 is not None and int(row_a1["spool_id"]) == 3 and int(row_a1["manual_lock"]) == 1

    # 3. Verify GET /api/ams/dryer-feed, Dashboard & Mobile Bundle expose dryer_feed + rfid_drift=True
    r_df = client.get("/api/ams/dryer-feed")
    assert r_df.status_code == 200
    d_df = r_df.json()
    assert d_df["eligible_spools"][0]["id"] == 3
    assert d_df["eligible_spools"][0]["in_dryer"] is True
    assert d_df["eligible_spools"][0]["remaining_g"] == 900.0
    assert len(d_df["active_bypasses"]) == 1
    assert d_df["active_bypasses"][0]["rfid_drift"] is True

    r_dash = client.get("/api/dashboard")
    assert r_dash.status_code == 200
    slot_a1 = next(s for s in r_dash.json()["slots"] if s["ams_id"] == 0 and s["slot_id"] == 0)
    assert slot_a1["spool_id"] == 3
    assert slot_a1["dryer_feed"]["active"] is True
    assert slot_a1["dryer_feed"]["parked_spool_id"] == 1
    assert slot_a1["dryer_feed"]["rfid_drift"] is True

    # 4. Simulate pulling old tip out & inserting dryer filament -> watcher auto-pushes PETG + K=0.042!
    sent.clear()
    hub.state["ams_trays"]["0:0"]["present"] = False
    hub.state["ams_trays"]["0:0"]["is_rfid"] = False
    hub.state["ams_trays"]["0:0"]["tag_uid"] = ""
    hub.state["ams_trays"]["0:0"]["tray_uuid"] = ""
    asyncio.run(hub._check_ams_lite_unlock_watch())
    hub.state["ams_trays"]["0:0"]["present"] = True
    asyncio.run(hub._check_ams_lite_unlock_watch())
    assert hub.state["ams_lite_unlock"]["status"] == "completed"
    fs_cmds = [c["print"] for c in sent if c.get("print", {}).get("command") == "ams_filament_setting"]
    k_cmds = [c["print"] for c in sent if c.get("print", {}).get("command") == "extrusion_cali_set"]
    assert fs_cmds[-1]["tray_type"] == "PETG"
    assert fs_cmds[-1]["tray_color"] == "111111FF"
    assert k_cmds and abs(k_cmds[-1]["k_value"] - 0.042) < 1e-4

    # 5. Also enable a second Dryer Feed on A2 (0:1) to test multi-bypass RFID safety!
    r_en2 = client.post("/api/ams/dryer-feed/enable", json={"ams_id": 0, "slot_id": 1, "spool_id": 2, "dryer_label": "Space Pi"})
    assert r_en2.status_code == 200
    assert hub.has_any_bypass_on_ams(1, 0) is True

    # Disable A1 -> A2 is STILL bypassed, so RFID auto-read MUST remain OFF (rfid_re_enabled=False)!
    sent.clear()
    r_dis1 = client.post("/api/ams/dryer-feed/disable", json={"ams_id": 0, "slot_id": 0, "restore_parked_spool": True, "rescan_rfid": True})
    assert r_dis1.status_code == 200
    d_dis1 = r_dis1.json()
    assert d_dis1["restored_spool_id"] == 1
    assert d_dis1["rfid_re_enabled"] is False  # A2 still bypassed!
    row_a1_restored = asyncio.run(_check_assigned(0, 0))
    assert row_a1_restored is not None and int(row_a1_restored["spool_id"]) == 1

    # Now disable A2 (last bypass on AMS 0) -> RFID auto-read MUST be re-enabled + ams_get_rfid sent!
    sent.clear()
    r_dis2 = client.post("/api/ams/dryer-feed/disable", json={"ams_id": 0, "slot_id": 1, "restore_parked_spool": True, "rescan_rfid": True})
    assert r_dis2.status_code == 200
    d_dis2 = r_dis2.json()
    assert d_dis2["rfid_re_enabled"] is True
    assert d_dis2["rfid_rescanned"] is True
    assert hub.has_any_bypass_on_ams(1, 0) is False


def test_polish_pdf_manual_exists_and_served_via_api(isolated_env):
    pdf_path = ROOT / "docs" / "SpoolPilot_Instrukcja_PC_Windows.pdf"
    assert pdf_path.is_file(), "Comprehensive Polish PDF manual must exist in docs/"
    raw = pdf_path.read_bytes()
    assert raw.startswith(b"%PDF-1."), "Manual file must be a valid PDF"
    assert len(raw) > 100_000, "Manual PDF must contain full multi-chapter content"

    client = isolated_env["client"]
    resp = client.get("/docs/manual.pdf")
    assert resp.status_code == 200
    assert resp.headers.get("content-type", "").startswith("application/pdf")
    assert resp.content.startswith(b"%PDF-1.")


def test_pc_and_android_ui_parity_for_v8384():
    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")

    # PC UI checks
    for token in ("btn-refill-smart", "card-ams-dryer-feed", "btn-df-enable", "btn-open-pdf-manual", "ams-backup-fw-badge"):
        assert token in pc_html, f"Missing PC HTML token: {token}"
    for fn in ("activatePcSmartAutoRefill", "enablePcDryerFeed", "disablePcDryerFeed", "togglePcAmsFilamentBackup", "ams_dryer_feed", "pdf_manual"):
        assert fn in pc_js, f"Missing PC JS symbol: {fn}"

    # Android UI checks
    for token in ("mob-refill-btn-smart", "mob-dryer-feed-card", "mob-df-btn-enable", "activateMobSmartAutoRefill", "enableMobDryerFeed", "disableMobDryerFeed", "m_ams_dryer_feed"):
        assert token in mob_html, f"Missing Android token: {token}"
