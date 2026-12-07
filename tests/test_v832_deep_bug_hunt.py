"""Deep Bug-Hunt Regression Suite for SpoolPilot v8.3.2.

Verifies root-cause fixes across:
1. PUT /api/printer multi-vendor field persistence & non-Bambu model preservation.
2. PATCH /api/spools/{id} ean_barcode, nozzle_temp_min/max & diameter_mm updates.
3. External Slot (255, 0) <-> mounted_spool_id bidirectional sync & spool archive cleanup.
4. POST /api/mobile/sync-ops: null unmount, intra-batch create->weigh, and 4G/5G cloud_task_id quick-deduct fallback + deferral.
5. Bambu Cloud deleted_cloud_tasks tombstone (zero double-deduction after print delete) & 0g amsDetailMapping fallback.
6. Smart Plug Night Auto-Off hardware safety guard (0C / disconnected printer never cuts AC power) & custom off_nozzle_c.
7. Bambu FTPS Windows-illegal filename sanitization & CRLF stripping.
8. Auto-Updater WAL-consistent SQLite backup via sqlite3.backup().
9. Pricing 60-minute rounding rollover (2h 0m, never 1h 60m) & EN/PL /quote/sheet + /mini-hud zero-leak localization.
10. Multi-color .3mf Pre-Flight cumulative spool gram tracking across multiple slots.
11. PrinterHub bed-cooldown persistence while bed_target > 40C on FINISH & workshop preset block during PAUSE.
12. Print Queue launch failure keeps item queued instead of marking 'done'.
"""

from __future__ import annotations

import asyncio
import io
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend import (
    bambu_cloud,
    bambu_ftp,
    db as db_mod,
    main as main_mod,
    qr_nfc_pricing,
    updater,
)
from backend.printer_hub import PrinterHub
from backend.smart_plug import SmartPlugManager


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("APPDATA", str(fake_home / "AppData" / "Roaming"))
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = tmp_path / "_no_bambuddy"
    with TestClient(main_mod.app) as client:
        yield client, data_dir


def _make_multicolor_3mf_bytes() -> bytes:
    buf = io.BytesIO()
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <plate>
    <metadata key="index" value="1"/>
    <metadata key="prediction" value="7200"/>
    <filament id="1" type="PLA" color="#111111" used_g="400.0" used_m="130.0"/>
    <filament id="2" type="PLA" color="#FFFFFF" used_g="400.0" used_m="130.0"/>
  </plate>
</config>"""
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Metadata/slice_info.config", xml)
    return buf.getvalue()


def test_put_printer_preserves_multivendor_fields_and_model(isolated_client):
    client, _ = isolated_client
    r_add = client.post(
        "/api/printers",
        json={
            "name": "Voron 2.4",
            "brand": "Voron Design",
            "driver_type": "moonraker",
            "model": "Voron 2.4 350",
            "ip_address": "192.168.1.77",
            "port": 7125,
            "bed_x": 350,
            "bed_y": 350,
            "bed_z": 330,
            "avg_watts": 220,
            "set_active": True,
        },
    )
    assert r_add.status_code == 200

    r_put = client.put(
        "/api/printer",
        json={
            "name": "Voron 2.4 Pro",
            "brand": "Voron Design",
            "driver_type": "moonraker",
            "model": "Voron 2.4 350",
            "ip_address": "192.168.1.78",
            "port": 7126,
            "api_key": "moon-secret-key",
            "camera_url": "http://192.168.1.78/webcam/?action=snapshot",
            "bed_x": 355,
            "bed_y": 355,
            "bed_z": 340,
            "avg_watts": 240,
        },
    )
    assert r_put.status_code == 200
    dash = client.get("/api/dashboard").json()
    pr_list = dash["printers_list"]
    active = next(p for p in pr_list if p["is_active"])
    assert active["model"] == "Voron 2.4 350"
    assert active["driver_type"] == "moonraker"
    assert active["port"] == 7126
    assert active["camera_url"] == "http://192.168.1.78/webcam/?action=snapshot"
    assert active["bed_x"] == 355
    assert active["avg_watts"] == 240


def test_spool_patch_ean_temps_diameter_and_external_slot_sync(isolated_client):
    client, _ = isolated_client
    client.post(
        "/api/printers",
        json={
            "name": "Bambu A1",
            "brand": "Bambu Lab",
            "driver_type": "bambu",
            "model": "A1",
            "ip_address": "192.168.1.50",
            "access_code": "12345678",
            "serial_number": "03919A391800999",
            "set_active": True,
        },
    )
    sp1 = client.post("/api/spools", json={"brand": "Fiberlogy", "material": "PETG", "remaining_g": 900}).json()
    sp2 = client.post("/api/spools", json={"brand": "Prusament", "material": "PLA", "remaining_g": 800}).json()

    # PATCH spool with ean_barcode, nozzle_temp_min/max, and diameter_mm
    r_patch = client.patch(
        f"/api/spools/{sp1['id']}",
        json={
            "ean_barcode": "5901234567890",
            "nozzle_temp_min": 225,
            "nozzle_temp_max": 250,
            "diameter_mm": 2.85,
        },
    )
    assert r_patch.status_code == 200
    patched = r_patch.json()
    assert patched["ean_barcode"] == "5901234567890"
    assert patched["nozzle_temp_min"] == 225
    assert patched["nozzle_temp_max"] == 250
    assert patched["diameter_mm"] == 2.85

    # Invalid spool_id on /api/slots/assign -> 404 (not 500 IntegrityError)
    assert client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": 999999}).status_code == 404

    # Assign External Slot (255, 0) updates mounted_spool_id
    r_asg = client.post("/api/slots/assign", json={"ams_id": 255, "slot_id": 0, "spool_id": sp2["id"]})
    assert r_asg.status_code == 200
    dash = client.get("/api/dashboard").json()
    active_pr = next(p for p in dash["printers_list"] if p["is_active"])
    assert active_pr["mounted_spool_id"] == sp2["id"]

    # Unassign External Slot (255, 0) clears mounted_spool_id so it does not reappear
    r_un = client.post("/api/slots/unassign", json={"ams_id": 255, "slot_id": 0})
    assert r_un.status_code == 200
    dash2 = client.get("/api/dashboard").json()
    active_pr2 = next(p for p in dash2["printers_list"] if p["is_active"])
    assert active_pr2["mounted_spool_id"] is None

    # Mount sp1 then archive sp1 -> mounted_spool_id cleared automatically
    client.post("/api/printer/mount-spool", json={"spool_id": sp1["id"]})
    client.delete(f"/api/spools/{sp1['id']}")
    dash3 = client.get("/api/dashboard").json()
    active_pr3 = next(p for p in dash3["printers_list"] if p["is_active"])
    assert active_pr3["mounted_spool_id"] is None


def test_mobile_sync_ops_null_unmount_intrabatch_weigh_and_cloud_quick_deduct(isolated_client):
    client, data_dir = isolated_client
    pr_res = client.post(
        "/api/printers",
        json={
            "name": "Test Printer",
            "brand": "Bambu Lab",
            "driver_type": "bambu",
            "ip_address": "192.168.1.55",
            "access_code": "12345678",
            "serial_number": "01P00A000000777",
            "set_active": True,
        },
    ).json()
    pid = pr_res["printer"]["id"]

    # 1. Offline batch: create spool (-101), weigh it with older timestamp, then unmount printer (spool_id: None)
    r_ops = client.post(
        "/api/mobile/sync-ops",
        json={
            "ops": [
                {
                    "op_id": "op-create-1",
                    "ts": "2025-01-01T10:00:00Z",
                    "kind": "spool_create",
                    "client_temp_id": -101,
                    "spool_data": {
                        "brand": "Sunlu",
                        "material": "PLA+",
                        "color_name": "Black",
                        "label_weight": 1000.0,
                        "core_weight": 200.0,
                    },
                },
                {
                    "op_id": "op-weigh-1",
                    "ts": "2025-01-01T10:01:00Z",
                    "kind": "weigh",
                    "spool_id": -101,
                    "measured_gross_g": 650.0,
                    "core_weight_g": 200.0,
                },
                {
                    "op_id": "op-unmount-1",
                    "ts": "2025-01-01T10:02:00Z",
                    "kind": "mount_spool",
                    "spool_id": None,
                    "printer_id": pid,
                },
            ]
        },
    )
    assert r_ops.status_code == 200
    body = r_ops.json()
    assert body["ok"] is True
    real_sid = int(body["id_map"]["-101"])

    spools = client.get("/api/spools").json()
    created = next(s for s in spools if s["id"] == real_sid)
    assert created["remaining_g"] == 450.0  # 650g gross - 200g tare (not rejected as stale!)

    # 2. 4G/5G print_quick_deduct with synthetic print_id before & after cloud task arrives on PC
    client.post("/api/printer/mount-spool", json={"spool_id": real_sid})
    r_defer = client.post(
        "/api/mobile/sync-ops",
        json={
            "ops": [
                {
                    "op_id": "op-qd-cloud-999",
                    "kind": "print_quick_deduct",
                    "print_id": 1764379999123,
                    "cloud_task_id": "555001",
                    "deduct_grams": 50.0,
                }
            ]
        },
    )
    assert r_defer.status_code == 200
    assert "op-qd-cloud-999" in r_defer.json().get("unapplied_op_ids", [])

    # Now insert the cloud cancelled print on PC and replay the exact same op_id!
    con = sqlite3.connect(str(data_dir / "bambuspool.db"))
    con.execute(
        "INSERT INTO prints (printer_id, title, status, source, cloud_task_id, planned_grams, grams_deducted) "
        "VALUES (?, 'Cancelled Benchy', 'cancelled', 'cloud', '555001', 100.0, 0)",
        (pid,),
    )
    con.commit()
    con.close()

    r_apply = client.post(
        "/api/mobile/sync-ops",
        json={
            "ops": [
                {
                    "op_id": "op-qd-cloud-999",
                    "kind": "print_quick_deduct",
                    "print_id": 1764379999123,
                    "cloud_task_id": "555001",
                    "deduct_grams": 50.0,
                }
            ]
        },
    )
    assert r_apply.status_code == 200
    spools_after = client.get("/api/spools").json()
    updated_sp = next(s for s in spools_after if s["id"] == real_sid)
    assert updated_sp["remaining_g"] == 400.0


def test_cloud_delete_tombstone_prevents_double_deduction_and_zero_detail_fallback(isolated_client, monkeypatch):
    client, _ = isolated_client
    sp = client.post(
        "/api/spools",
        json={"brand": "Bambu Lab", "material": "PLA", "color_hex": "#00AE42", "remaining_g": 1000.0},
    ).json()
    pr = client.post(
        "/api/printers",
        json={
            "name": "Bambu P1S",
            "brand": "Bambu Lab",
            "driver_type": "bambu",
            "ip_address": "192.168.1.60",
            "access_code": "87654321",
            "serial_number": "01P00C123456789",
            "mounted_spool_id": sp["id"],
            "set_active": True,
        },
    ).json()["printer"]

    async def _seed_cloud():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "fake-token")
            await db_mod.set_setting(conn, "bambu_cloud_uid", "12345")
            await db_mod.set_setting(conn, "cloud_baseline_task_id", "100")
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed_cloud())

    async def _fake_fetch(token: str, region: str = "global", limit: int = 30, offset: int = 0) -> dict[str, Any]:
        return {
            "hits": [
                {
                    "id": 105,
                    "title": "Gearbox Housing",
                    "status": 2,
                    "deviceId": pr["serial_number"],
                    "weight": 120.0,
                    "costTime": 3600,
                    "startTime": "2026-11-28T12:00:00Z",
                    "endTime": "2026-11-28T13:00:00Z",
                    # amsDetailMapping has weight=0, must fall back to top-level weight=120.0!
                    "amsDetailMapping": [{"ams": 255, "slotId": 254, "filamentType": "PLA", "weight": 0}],
                }
            ]
        }

    monkeypatch.setattr(bambu_cloud, "fetch_cloud_tasks", _fake_fetch)

    asyncio.run(bambu_cloud.sync_cloud_tasks())
    sp_after_1 = next(s for s in client.get("/api/spools").json() if s["id"] == sp["id"])
    assert sp_after_1["remaining_g"] == 876.1  # 1000 - (120 * 1.02 + 1.5)

    prints = client.get("/api/prints").json()["items"]
    c_print = next(p for p in prints if str(p.get("cloud_task_id")) == "105")

    # Delete print without restoring grams -> next cloud sync MUST NOT resurrect & double-deduct!
    assert client.delete(f"/api/prints/{c_print['id']}").status_code == 200
    asyncio.run(bambu_cloud.sync_cloud_tasks())
    sp_after_2 = next(s for s in client.get("/api/spools").json() if s["id"] == sp["id"])
    assert sp_after_2["remaining_g"] == 876.1
    assert all(str(p.get("cloud_task_id")) != "105" for p in client.get("/api/prints").json()["items"])


def test_smart_plug_safety_guard_and_off_nozzle_setting(isolated_client, monkeypatch):
    _client, _ = isolated_client
    mgr = SmartPlugManager()
    mgr.state["enabled"] = True
    mgr.state["off_nozzle_c"] = 45.0
    mgr._auto_off_armed = True

    power_calls: list[bool] = []

    async def _fake_switch(turn_on: bool) -> dict[str, Any]:
        power_calls.append(turn_on)
        return {"ok": True, "is_on": turn_on}

    monkeypatch.setattr(mgr, "switch_power", _fake_switch)

    class DummyHub:
        def __init__(self, state: dict[str, Any]):
            self.state = state

        async def broadcast_raw(self, _msg: Any) -> None:
            pass

    # Offline / 0.0C sensor drop must NEVER start cooldown or cut power
    hub_offline = DummyHub({"connected": False, "gcode_state": "FINISH", "nozzle_temp": 0.0, "bed_temp": 0.0})
    asyncio.run(mgr.check_night_auto_off(hub_offline, print_just_finished=True))
    assert mgr._cooldown_reached_mono is None
    assert power_calls == []

    # Connected at 48C (> off_nozzle_c 45C) must wait
    hub_warm = DummyHub({"connected": True, "gcode_state": "FINISH", "nozzle_temp": 48.0, "bed_temp": 30.0})
    asyncio.run(mgr.check_night_auto_off(hub_warm, print_just_finished=True))
    assert mgr._cooldown_reached_mono is None

    # Connected at 38C (< 45C) and bed 30C (<= 35C) starts 60s grace timer
    hub_cool = DummyHub({"connected": True, "gcode_state": "FINISH", "nozzle_temp": 38.0, "bed_temp": 30.0})
    asyncio.run(mgr.check_night_auto_off(hub_cool, print_just_finished=True))
    assert mgr._cooldown_reached_mono is not None


def test_ftps_windows_filename_sanitization_and_wal_backup(isolated_client):
    client, data_dir = isolated_client
    # Colon/asterisk/CRLF in subtask_name
    cands = bambu_ftp.build_candidate_3mf_names("1:10 RC Car: Body\r\nDELE /x", None)
    assert all("\r" not in c and "\n" not in c for c in cands)
    safe = bambu_ftp._safe_local_filename("1:10 RC Car *FAST*? <v2>.gcode.3mf")
    for bad in (":", "*", "?", "<", ">", "|", '"', "/", "\\"):
        assert bad not in safe

    # Create a spool (written into SQLite WAL) and immediately create pre-update zip backup
    sp = client.post("/api/spools", json={"brand": "eSUN", "material": "ABS", "color_name": "Grey"}).json()
    zpath = updater.create_pre_update_zip_backup()
    extract_db = data_dir / "extracted_check.db"
    with zipfile.ZipFile(zpath, "r") as zf:
        extract_db.write_bytes(zf.read("bambuspool.db"))
    con = sqlite3.connect(str(extract_db))
    try:
        cnt = con.execute("SELECT COUNT(*) FROM spools WHERE id = ?", (sp["id"],)).fetchone()[0]
        assert cnt == 1
    finally:
        con.close()


def test_pricing_60min_rollover_quote_sheet_en_and_mini_hud_en(isolated_client):
    client, _ = isolated_client
    # 7185s = 1.9958h -> rounds to 120 minutes -> must be "2h 0m", never "1h 60m"
    q = qr_nfc_pricing.calculate_print_quote(title="Test", grams=50.0, print_seconds=7185)
    assert "60m" not in q["share_text"]
    assert "2h 0m" in q["share_text"]

    # /quote/sheet in English has zero Polish diacritics
    sheet_en = client.get("/quote/sheet?grams=60&minutes=90&lang=en").text
    assert "TOTAL DUE" in sheet_en
    assert "DO ZAPŁATY" not in sheet_en

    # /mini-hud has no static Polish leak and checks isPl before p.state_pl
    hud_html = client.get("/mini-hud").text
    assert "isPl ? (p.state_pl || curState)" in hud_html


def test_preflight_multicolor_no_single_spool_double_count_and_queue_launch_guard(isolated_client):
    client, _ = isolated_client
    # Only ONE 500g PLA spool in AMS slot 1; 2-color .3mf needs 400g + 400g = 800g!
    sp = client.post("/api/spools", json={"brand": "Bambu", "material": "PLA", "color_hex": "#111111", "remaining_g": 500.0}).json()
    client.post(
        "/api/printers",
        json={
            "name": "Bambu P1S",
            "brand": "Bambu Lab",
            "driver_type": "bambu",
            "ip_address": "192.168.1.61",
            "access_code": "12345678",
            "serial_number": "01P00C987654321",
            "set_active": True,
        },
    )
    client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": sp["id"]})

    res_pf = client.post(
        "/api/preflight/check-3mf",
        files={"file": ("two_color_800g.3mf", _make_multicolor_3mf_bytes(), "application/octet-stream")},
    )
    assert res_pf.status_code == 200
    pf_body = res_pf.json()
    assert pf_body["ready"] is False
    assert pf_body["shortage_count"] >= 1

    # Queue launch failure must keep status == 'queued'
    r_add_q = client.post(
        "/api/queue",
        json={"title": "Broken URL Job", "external_url": "http://127.0.0.1:9/nonexistent.stl", "estimated_grams": 45.0},
    )
    assert r_add_q.status_code == 200
    qid = next(it["id"] for it in client.get("/api/queue").json()["items"] if it["title"] == "Broken URL Job")
    r_launch = client.post(f"/api/queue/{qid}/launch")
    assert r_launch.status_code >= 400
    q_list = client.get("/api/queue").json()["items"]
    assert any(it["id"] == qid and it["status"] == "queued" for it in q_list)


def test_printer_hub_bed_cooldown_and_pause_workshop_block(isolated_client):
    _client, _ = isolated_client
    hub = PrinterHub()
    hub.state["connected"] = True
    hub.state["gcode_state"] = "FINISH"
    hub.state["bed_temp"] = 60.0
    hub.state["bed_target"] = 60.0  # Delta packet before bed_target_temper=0 arrives!
    hub.state["bed_cooldown_target"] = 35.0
    hub._bed_cooldown_armed = True

    asyncio.run(hub._check_bed_cooldown())
    assert hub._bed_cooldown_armed is True

    # Workshop preset (e.g. G28 home_xyz) must be blocked during PAUSE!
    hub.state["gcode_state"] = "PAUSE"
    res = asyncio.run(hub.send_workshop_preset("home_xyz"))
    assert res["ok"] is False
