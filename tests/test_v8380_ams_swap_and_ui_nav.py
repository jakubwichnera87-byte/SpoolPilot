"""Regression tests for v8.3.80:
1. AMS Multi-Color Continuation Suite:
   - Spool-Finisher 3MF layer analysis, M620/T/M621 injection, MD5 update, and 2-slot slice_info.config XML
   - 1-Click MQTT Auto-Refill Any Color (Spoof + RFID warning + 1-Click Restore)
   - Mid-Print Pause Spool Swap Assistant (archive old spool + reassign slot + proportional split tracking)
2. PC & Android UI/UX Navigation Overhaul (zero features removed):
   - Contextual sidebar sub-links, sticky Settings inline filter, All Features Map modal
   - Android upgraded More drawer with instant filter + Settings inline filter + AMS Swap modal
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_sliced_3mf(layers: int = 10, e_per_layer_mm: float = 3350.0, total_g: float = 100.0) -> bytes:
    """Build a valid minimal sliced .gcode.3mf with `layers` layers on T0 (~10g/layer)."""
    gcode_lines = [
        "; HEADER_BLOCK_START",
        "; total layer number: " + str(layers),
        "M83",
        "M620 S0A",
        "T0",
        "M621 S0A",
        "M109 S220",
    ]
    for lay in range(1, layers + 1):
        gcode_lines.append(";CHANGE_LAYER")
        gcode_lines.append(f";Z:{lay * 0.2:.2f}")
        gcode_lines.append(f"G1 Z{lay * 0.2:.2f} F1200")
        # Extrude in 20 chunks (<500mm each)
        chunk = e_per_layer_mm / 20.0
        for _ in range(20):
            gcode_lines.append(f"G1 X50 Y50 E{chunk:.3f} F3000")
        if lay == layers - 1:
            # Explicit re-select T0 near end to verify post-switch remapping!
            gcode_lines.append("T0")
    gcode_lines.append("M400")
    gcode_bytes = ("\n".join(gcode_lines) + "\n").encode("utf-8")
    md5_bytes = hashlib.md5(gcode_bytes).hexdigest().upper().encode("ascii")

    slice_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<config>
  <plate>
    <metadata key="index" value="1"/>
    <metadata key="prediction" value="3600"/>
    <filament id="1" tray_info_idx="GFA00" type="PLA" color="#FF5500" used_m="33.5" used_g="{total_g:.2f}"/>
  </plate>
</config>
""".encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode_bytes)
        zf.writestr("Metadata/plate_1.gcode.md5", md5_bytes)
        zf.writestr("Metadata/slice_info.config", slice_xml)
    return buf.getvalue()


def test_spool_finisher_3mf_analyze_and_build():
    from backend.ams_swap import analyze_3mf_for_spool_finisher, build_3mf_spool_finisher

    raw_3mf = _make_sliced_3mf(layers=10, total_g=100.0)

    # 1. Enough filament -> no switch needed
    plan_ok = analyze_3mf_for_spool_finisher(raw_3mf, "box.gcode.3mf", remaining_g=150.0, safety_margin_g=6.0)
    assert plan_ok["ok"] is True
    assert plan_ok["status"] == "enough_filament"
    assert plan_ok["switch_needed"] is False

    # 2. 42g remaining with 6g margin -> cutover <= 36g (~layer 4 of 10)
    plan_sw = analyze_3mf_for_spool_finisher(raw_3mf, "box.gcode.3mf", remaining_g=42.0, safety_margin_g=6.0)
    assert plan_sw["ok"] is True
    assert plan_sw["status"] == "switch_needed"
    assert plan_sw["switch_needed"] is True
    assert 2 <= plan_sw["switch_layer"] <= 5
    assert plan_sw["source_used_before_switch_g"] <= 36.01
    assert plan_sw["source_leftover_g"] >= 5.99
    assert round(plan_sw["source_used_before_switch_g"] + plan_sw["target_used_after_switch_g"], 1) == 100.0

    # 3. Build modified 3MF switching T0 -> T1
    out_bytes, build_meta = build_3mf_spool_finisher(
        raw_3mf,
        "box.gcode.3mf",
        target_tool_idx=1,
        remaining_g=42.0,
        safety_margin_g=6.0,
        source_tool_idx=0,
        target_color_hex="#00AAFF",
        target_material="PLA",
        target_nozzle_temp=215,
        flush_mm=50.0,
        printer_model="A1",
    )
    assert build_meta["source_slot_label"] == "A1"
    assert build_meta["target_slot_label"] == "A2"

    with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zf:
        gcode_out = zf.read("Metadata/plate_1.gcode").decode("utf-8")
        md5_out = zf.read("Metadata/plate_1.gcode.md5").decode("ascii").strip()
        assert md5_out == hashlib.md5(gcode_out.encode("utf-8")).hexdigest().upper()
        assert "M620 S1A" in gcode_out
        assert "T1 ; load target AMS slot 2" in gcode_out
        assert "M621 S1A" in gcode_out
        assert "M109 S215" in gcode_out
        assert "T1 ; remapped from empty T0 by SpoolPilot" in gcode_out

        # slice_info.config updated with both filament id=1 and id=2!
        root = ET.fromstring(zf.read("Metadata/slice_info.config").decode("utf-8"))
        fils = {f.get("id"): f for f in root.findall(".//plate/filament")}
        assert "1" in fils and "2" in fils
        assert fils["2"].get("color") == "#00AAFF"
        assert float(fils["1"].get("used_g")) < 40.0
        assert float(fils["2"].get("used_g")) > 60.0


def _setup_isolated_db(tmp_path: Path, monkeypatch):
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path, raising=False)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "bambuspool.db", raising=False)
    asyncio.run(db_mod.init_db())
    return db_mod, main_mod


def test_ams_mqtt_auto_refill_spoof_restore_and_pause_swap_api(tmp_path, monkeypatch):
    db_mod, main_mod = _setup_isolated_db(tmp_path, monkeypatch)

    published_cmds: list[dict] = []

    def fake_publish(payload: dict) -> bool:
        published_cmds.append(payload)
        return True

    monkeypatch.setattr(main_mod.hub, "_publish_command", fake_publish)
    monkeypatch.setitem(main_mod.hub.state, "driver_type", "bambu")
    monkeypatch.setitem(main_mod.hub.state, "progress", 60)
    monkeypatch.setitem(main_mod.hub.state, "layer_num", 45)
    monkeypatch.setitem(
        main_mod.hub.state,
        "ams_units",
        [
            {
                "id": 0,
                "trays": [
                    {"id": 0, "tray_type": "PLA", "tray_color": "FF0000FF", "tray_info_idx": "GFA00", "nozzle_temp_min": 190, "nozzle_temp_max": 230},
                    {"id": 1, "tray_type": "PLA", "tray_color": "0000FFFF", "tray_info_idx": "GFA00", "nozzle_temp_min": 190, "nozzle_temp_max": 230, "tray_uuid": "RFID123456"},
                ],
            }
        ],
    )

    async def scenario():
        transport = httpx.ASGITransport(app=main_mod.app, client=("127.0.0.1", 5000))
        async with httpx.AsyncClient(transport=transport, base_url="http://pc") as client:
            # Create 2 spools
            r1 = await client.post("/api/spools", json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Red", "color_hex": "#FF0000", "weight_total": 1000, "weight_used": 970})
            r2 = await client.post("/api/spools", json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Blue", "color_hex": "#0000FF", "weight_total": 1000, "weight_used": 100})
            sp1_id = r1.json()["id"]
            sp2_id = r2.json()["id"]

            # 1. Activate MQTT Auto-Refill Any Color Bridge (A2 mirrors A1)
            rb = await client.post(
                "/api/ams/auto-refill-bridge",
                json={"source_ams_id": 0, "source_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 1, "disable_rfid_read": True},
            )
            assert rb.status_code == 200
            bd = rb.json()
            assert bd["ok"] is True
            assert bd["sent_to_printer"] is True
            assert bd["has_rfid_warning"] is True
            assert bd["spoof"]["spoofed_color"] == "FF0000FF"
            assert bd["spoof"]["orig_color"] == "0000FFFF"
            assert any(c.get("print", {}).get("command") == "ams_user_setting" for c in published_cmds)
            assert any(c.get("print", {}).get("command") == "ams_filament_setting" and c["print"]["tray_color"] == "FF0000FF" for c in published_cmds)

            # Status reports active spoof
            rs = await client.get("/api/ams/auto-refill-status")
            assert rs.status_code == 200 and rs.json()["active"] is True

            # 2. Restore original color via 1-click restore
            published_cmds.clear()
            rr = await client.post("/api/ams/auto-refill-restore")
            assert rr.status_code == 200 and rr.json()["restored"] is True
            assert any(c.get("print", {}).get("command") == "ams_filament_setting" and c["print"]["tray_color"] == "0000FFFF" for c in published_cmds)
            rs2 = await client.get("/api/ams/auto-refill-status")
            assert rs2.json()["active"] is False

            # 3. Mid-Print Pause Spool Swap (archives old spool #1, assigns #2 to slot A1, records split at 60%)
            from backend.printer_hub import ActivePrintSession

            sess = ActivePrintSession(print_db_id=99, max_filament_g=100.0, max_progress=60, max_layer=45)
            monkeypatch.setattr(main_mod.hub, "_active_session", sess)
            rp = await client.post(
                "/api/printer/pause-spool-swap",
                json={"old_spool_id": sp1_id, "new_spool_id": sp2_id, "ams_id": 0, "slot_id": 0, "finish_old_spool": True, "progress_pct": 60.0},
            )
            assert rp.status_code == 200
            pd = rp.json()
            assert pd["ok"] is True
            assert pd["old_spool_finished"] is True
            assert pd["estimated_split"]["old_spool_share_g"] == 60.0
            assert pd["estimated_split"]["new_spool_share_g"] == 40.0
            assert sp1_id in sess.finished_swap_spools
            assert any(x[2] == sp2_id for x in sess.assign_log)

            # Verify old spool #1 is archived and slot A1 now points to spool #2
            sp_list = (await client.get("/api/spools?include_archived=true")).json()
            by_id = {s["id"]: s for s in sp_list}
            assert by_id[sp1_id]["archived"] is True
            assert by_id[sp2_id]["archived"] is False

    asyncio.run(scenario())


def test_pc_and_android_ui_navigation_overhaul_and_ams_swap_controls():
    pc_html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")

    # PC: Contextual sidebar sub-groups + All Features Map + Settings inline filter + AMS Color Swap Hub
    assert 'class="nav-sub-group" data-parent-tab="spools"' in pc_html
    assert 'class="nav-sub-group" data-parent-tab="studio"' in pc_html
    assert 'class="nav-sub-group" data-parent-tab="maintenance"' in pc_html
    assert 'class="nav-sub-group" data-parent-tab="settings"' in pc_html
    assert 'id="btn-open-feature-map"' in pc_html
    assert 'id="modal-feature-map"' in pc_html
    assert 'id="settings-inline-filter"' in pc_html
    assert 'id="studio-pane-ams_swap"' in pc_html
    assert 'id="btn-dash-ams-swap"' in pc_html
    assert 'id="dash-ams-spoof-banner"' in pc_html
    assert "window.syncPcSidebarSubGroups =" in pc_js
    assert "window.filterPcSettingsCards =" in pc_js
    assert "window.openPcFeatureMapModal =" in pc_js
    assert 'id: "set_self_cal"' in pc_js
    assert 'id: "ams_color_swap"' in pc_js

    # Android: Upgraded More drawer + instant filters + AMS Color Swap modal + expanded search
    assert 'id="st-settings-filter"' in mob_html
    assert 'id="mob-more-filter"' in mob_html
    assert 'id="mob-ams-swap-modal"' in mob_html
    assert "function filterMobSettingsCards(" in mob_html
    assert "function filterMobMoreDrawer(" in mob_html
    assert "async function openMobAmsSwapModal(" in mob_html
    assert 'id: "m_self_cal"' in mob_html
    assert 'id: "m_ams_swap"' in mob_html
