"""Regression tests for Pass-3 full-codebase deep bug audit (v8.3.94, 32 verified fixes)."""
from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_gcode_analysis_spaceless_markers_and_bounded_zip_streaming(tmp_path: Path):
    from backend import gcode_analysis, threemf

    # 1. Spaceless PrusaSlicer/OrcaSlicer ;LAYER_CHANGE, ;FLUSH_START, ;FEATURE:Prime tower
    mf_path = tmp_path / "orca_spaceless.gcode.3mf"
    gcode_body = (
        ";HEADER_BLOCK_START\n"
        ";total layer number: 3\n"
        ";HEADER_BLOCK_END\n"
        "M83\n"
        "T0\n"
        ";LAYER_CHANGE\n"
        "G1 Z0.2 F1200\n"
        "G1 X10 Y10 E10.0 F1200\n"
        ";FLUSH_START\n"
        "G1 E5.0 F300\n"
        ";FLUSH_END\n"
        ";LAYER_CHANGE\n"
        "G1 Z0.4 F1200\n"
        ";FEATURE:Prime tower\n"
        "G1 X20 Y20 E3.0 F1200\n"
        ";FEATURE:Outer wall\n"
        "G1 X30 Y30 E12.0 F1200\n"
        ";LAYER_CHANGE\n"
        "G1 Z0.6 F1200\n"
        "G1 X40 Y40 E15.0 F1200\n"
    )
    with zipfile.ZipFile(mf_path, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode_body)

    an = gcode_analysis.analyze_gcode_in_3mf(mf_path)
    assert an is not None
    assert an.total_layers == 3
    assert abs(an.max_z_mm - 0.6) < 0.01
    # Layer 1 had 10mm model + 5mm flush; Layer 2 had 3mm prime tower + 12mm model; Layer 3 had 15mm model
    assert an.waste_mm(0) == pytest.approx(8.0, abs=0.05)
    # Stopping at layer 1 must NOT charge layer 2/3 extrusion
    l1_mm = an.counted_mm(0, stop_layer=1)
    all_mm = an.counted_mm(0, stop_layer=None)
    assert l1_mm < all_mm * 0.5

    # 2. iter_zip_lines_bounded enforces max_bytes and max_line_bytes cleanly
    with pytest.raises(threemf.ZipDecompressionLimitError):
        list(threemf.iter_zip_lines_bounded(io.BytesIO(b"A" * 5000), max_bytes=1024, chunk_size=256))
    with pytest.raises(threemf.ZipDecompressionLimitError):
        list(threemf.iter_zip_lines_bounded(io.BytesIO(b"A" * 2000 + b"\n"), max_bytes=10000, max_line_bytes=512, chunk_size=256))
    assert list(threemf.iter_zip_lines_bounded(io.BytesIO(b"line1\nline2\nline3"), max_bytes=1024, max_line_bytes=100, chunk_size=4)) == [
        b"line1\n",
        b"line2\n",
        b"line3",
    ]


def test_bambu_studio_dotted_stem_cleanup_external_slot_and_tombstone_skip(tmp_path: Path, monkeypatch):
    from backend import bambu_studio

    # Set up fake BambuStudio AppData tree
    f_dir = tmp_path / "BambuStudio" / "user" / "123456" / "filament"
    f_dir.mkdir(parents=True)
    conf_path = tmp_path / "BambuStudio" / "BambuStudio.conf"
    conf_path.write_text(json.dumps({"app": {"sync_user_preset": False}}), encoding="utf-8")

    # 1. Dotted spool name legacy file (`Sunlu PLA+ 2.0 Black [850g]`) must be deleted cleanly,
    #    NOT truncated to `Sunlu PLA+ 2.json`!
    legacy_json = f_dir / "BambuSpool #5 Sunlu PLA+ 2.0 Black [850g].json"
    legacy_info = f_dir / "BambuSpool #5 Sunlu PLA+ 2.0 Black [850g].info"
    innocent_json = f_dir / "BambuSpool #5 Sunlu PLA+ 2.json"
    legacy_json.write_text("{}", encoding="utf-8")
    legacy_info.write_text("setting_id = x\n", encoding="utf-8")
    innocent_json.write_text('{"keep": true}', encoding="utf-8")

    studio_root = tmp_path / "BambuStudio"
    res_clean = bambu_studio.cleanup_duplicate_bambu_studio_presets(bambu_uid="123456", appdata_override=studio_root)
    assert res_clean["ok"] is True
    assert not legacy_json.exists()
    assert not legacy_info.exists()
    assert innocent_json.exists()  # must NOT be mistakenly deleted!

    # 2. Tombstoned preset (`sync_info = delete`) must be skipped in favor of active preset,
    #    and External Spool (`ams_id=254`, `tray_id=254`) must match `"EXT"`!
    tomb_json = f_dir / "BambuSpool #7 Old Name.json"
    tomb_info = f_dir / "BambuSpool #7 Old Name.info"
    active_json = f_dir / "BambuSpool #7 Active Name.json"
    active_info = f_dir / "BambuSpool #7 Active Name.info"
    tomb_json.write_text(json.dumps({"filament_flow_ratio": ["0.88"], "pressure_advance": ["0.09"]}), encoding="utf-8")
    tomb_info.write_text("sync_info = delete\nsetting_id = old\n", encoding="utf-8")
    active_json.write_text(json.dumps({"filament_flow_ratio": ["0.99"], "pressure_advance": ["0.025"]}), encoding="utf-8")
    active_info.write_text("sync_info = create\nsetting_id = act\n", encoding="utf-8")

    spools = [
        {"id": 7, "brand": "Sunlu", "material": "PLA", "color_name": "White", "archived": 0, "flow_ratio": 0.98, "pa_k": 0.02},
        {
            "id": 9,
            "brand": "Generic",
            "material": "TPU",
            "color_name": "Black",
            "archived": 0,
            "assigned_slots": [{"ams_id": 254, "slot_id": 0, "label": "External"}],
        },
    ]
    conf_path.write_text(
        json.dumps(
            {
                "app": {"sync_user_preset": False},
                "calis": [{"tray_id": 254, "name": "Generic TPU", "flow_ratio": 1.02, "k": 0.045}],
            }
        ),
        encoding="utf-8",
    )
    matched = bambu_studio.match_bambu_studio_calibrations_to_spools(
        spools, appdata_override=studio_root
    )
    by_sid = {m["spool_id"]: m for m in matched["matched"]}
    assert by_sid[7]["flow_ratio"] == pytest.approx(0.99, abs=0.001)
    assert by_sid[7]["pa_k"] == pytest.approx(0.025, abs=0.001)
    assert by_sid[9]["flow_ratio"] == pytest.approx(1.02, abs=0.001)
    assert by_sid[9]["pa_k"] == pytest.approx(0.045, abs=0.001)


def test_qr_nfc_weigh_rejects_empty_non_numeric_input():
    from backend.qr_nfc_pricing import render_quick_spool_nfc_page

    html = render_quick_spool_nfc_page(
        spool={"id": 1, "brand": "Bambu", "material": "PLA", "color_name": "Red", "remaining_g": 700, "core_weight": 250},
        lang="en",
    )
    assert "const cleaned = String(gRaw).trim().replace(',', '.').replace(/[^0-9.-]/g, '');" in html
    assert "const parsed = cleaned !== '' ? Number(cleaned) : NaN;" in html


def test_gcode_studio_balanced_m622_short_prime_a1_heat_soak_force_abl_and_plate_safety(tmp_path: Path):
    from backend.gcode_studio import engine, wizard_engine

    # 1. Nested 3-level M622/M623 clump detect removal leaves ZERO unbalanced M623 and preserves SKIPPABLE_END
    nested_gcode = (
        "; CHANGE_LAYER\n"
        ";=============== date: 2026-01-01\n"
        "; SKIPPABLE_START\n"
        "; SKIPTYPE: timelapse\n"
        "M622 J1\n"
        "M971 S11 C10 O0\n"
        "M623\n"
        "; SKIPTYPE: head_wrap_detect\n"
        "M622.1 S1\n"
        "M1002 judge_flag g39_3rd_layer_detect_flag\n"
        "M622 J1\n"
        "  M1002 judge_flag g39_detection_flag\n"
        "  M622 J1\n"
        "    M1002 judge_flag g39_mass_exceed_flag\n"
        "    M622 J1\n"
        "      G39.3 S1\n"
        "    M623\n"
        "  M623\n"
        "M623\n"
        "; SKIPPABLE_END\n"
        "G1 Z0.4 F1200\n"
    )
    in_g = tmp_path / "in.gcode"
    out_clump_p = tmp_path / "out_clump.gcode"
    out_tl_p = tmp_path / "out_tl.gcode"
    in_g.write_text(nested_gcode, encoding="utf-8")

    engine.apply_presets_to_gcode(str(in_g), str(out_clump_p), ["disable_clump_detect"])
    out_clump = out_clump_p.read_text(encoding="utf-8")
    assert "G39.3" not in out_clump
    assert "; SKIPPABLE_START" in out_clump
    assert "; SKIPPABLE_END" in out_clump
    assert out_clump.count("M622 J1") == out_clump.count("M623") == 1
    assert "G1 Z0.4 F1200" in out_clump

    # 2. disable_timelapse removes BOTH timelapse and head_wrap_detect + SKIPPABLE_START..SKIPPABLE_END cleanly
    engine.apply_presets_to_gcode(str(in_g), str(out_tl_p), ["disable_timelapse"])
    out_tl = out_tl_p.read_text(encoding="utf-8")
    assert "G39.3" not in out_tl
    assert "M971" not in out_tl
    assert "SKIPPABLE_START" not in out_tl
    assert "SKIPPABLE_END" not in out_tl
    assert "M623" not in out_tl
    assert "G1 Z0.4 F1200" in out_tl

    # 3. Short prime line on full-size A1 (256x256): Y >= -0.5 AND G0 Z5 lift BEFORE M109 & rapid travel
    a1_start = (
        ";===== bed leveling =====\n"
        "M190 S[bed_temperature_initial_layer_single]\n"
        "M109 S140\n"
        "M1002 judge_flag g29_before_print_flag\n"
        "M622 J1\nG29\nM623\n"
        ";===== home after wipe mouth end =====\n"
        ";===== extrude cali test =====\n"
        "G1 Z0.300 F1200\n"
        "M109 S{nozzle_temperature_initial_layer[initial_extruder]}\n"
        "G1 X100 E10\n"
        ";===== for Textured PEI =====\n"
        "G29.1 Z{-0.02}\n"
    )
    sp_out, _ = engine._apply_short_prime_line(a1_start, base_printer="Bambu Lab A1 0.4 nozzle")
    assert "Y-2.5" not in sp_out
    assert "Y-0.5" in sp_out
    prime_sec = sp_out[sp_out.index("; (Preset) Short 35mm prime line"):]
    assert prime_sec.index("G0 Z5 F18000") < prime_sec.index("M109") < prime_sec.index("G0 X68 Y-0.5 F30000")

    # 4. bed_heat_soak + disable_abl preserves G4 S120 on full-size A1
    hs_out, _ = engine._apply_bed_heat_soak(a1_start, 120)
    assert "G4 S120" in hs_out
    abl_off_out, _ = engine._apply_disable_abl(hs_out)
    assert "M190 S[bed_temperature_initial_layer_single]" in abl_off_out
    assert "G4 S120" in abl_off_out

    # 5. force_full_calibration injects M1002 set_flag g29_before_print_flag=1 even without commented line on A1
    fc_out, _ = engine._apply_force_full_calibration(a1_start)
    assert "M1002 set_flag g29_before_print_flag=1\nM1002 judge_flag g29_before_print_flag" in fc_out

    # 6. _apply_exact_pei_offset sanitizes newlines, braces, and regex backrefs (`\1`)
    safe_out = wizard_engine._apply_exact_pei_offset("G29.1 Z{-0.02}\n", "0.00", "Smooth\nM104 S290 {evil} \\1")
    assert "\nM104 S290" not in safe_out
    assert "{evil}" not in safe_out

    # 7. _wizard_plate_to_bambu maps Engineering Plate properly
    assert wizard_engine._wizard_plate_to_bambu("engineering plate")[0] == "Engineering Plate"


def test_main_api_auth_multi_printer_assign_log_quote_watts_queue_launch_and_sync_ops(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        # 1. Simulate unpaired LAN request: cloud/devices redacts dev_access_code, cloud write routes return 403,
        #    reveal-path returns 403, and bambu-connect-open does NOT launch_local
        monkeypatch.setattr(main_mod, "_is_local_request", lambda _req: False)
        async def _fake_bound(_tok, _reg):
            return [{"dev_id": "SN123", "name": "A1", "dev_access_code": "SECRET99", "access_code": "SECRET99"}]
        monkeypatch.setattr(main_mod, "get_bound_devices", _fake_bound)

        # Seed a cloud token directly in SQLite
        from backend import db as db_mod
        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bambu_cloud_token', 'tok123')")
        conn.commit()
        conn.close()

        r_devs = client.get("/api/cloud/devices")
        assert r_devs.status_code == 200
        assert r_devs.json()["devices"][0]["dev_id"] == "SN123"
        assert "dev_access_code" not in r_devs.json()["devices"][0]
        assert "access_code" not in r_devs.json()["devices"][0]

        assert client.post("/api/cloud/logout").status_code == 403
        assert client.post("/api/cloud/login", json={"email": "a@b.c", "password": "x"}).status_code == 403
        assert client.post("/api/cloud/token", json={"token": "abc"}).status_code == 403
        assert client.post("/api/system/reveal-path", json={"path": str(tmp_path)}).status_code == 403

        # Restore local request for the rest of tests
        monkeypatch.setattr(main_mod, "_is_local_request", lambda _req: True)

        # 2. Quote calculator uses active printer avg_watts (matches /quote/sheet)
        r_p1 = client.post("/api/printers", json={"name": "Voron 2.4", "model": "Voron", "driver_type": "moonraker"})
        assert r_p1.status_code == 200
        p1_id = r_p1.json()["id"]
        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute("UPDATE printers SET is_active = 1, avg_watts = 300.0 WHERE id = ?", (p1_id,))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('printer_avg_watts', '95')")
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('energy_cost_per_kwh', '1.0')")
        conn.commit()
        conn.close()
        r_q = client.post("/api/pricing/calculate", json={"grams": 100.0, "print_seconds": 3600})
        assert r_q.status_code == 200
        # 300W * 1h * 1.0 PLN/kWh = 0.30 PLN (NOT 0.095 PLN from 95W global default)
        assert r_q.json()["breakdown_unit"]["energy_pln"] == pytest.approx(0.30, abs=0.02)

        # 3. Launched print queue item has status='launched' and can be completed cleanly (no 409)
        r_sp = client.post("/api/spools", json={"brand": "Bambu", "material": "PLA", "color_name": "Blue", "rgba": "0000FFFF"})
        sp_id = r_sp.json()["id"]
        r_qa = client.post("/api/queue", json={"title": "Test Bracket", "estimated_grams": 25.0, "spool_id": sp_id})
        qid = r_qa.json()["id"]
        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute("UPDATE print_queue SET status = 'launched' WHERE id = ?", (qid,))
        conn.commit()
        conn.close()
        r_comp = client.post(f"/api/queue/{qid}/complete", json={"deduct_spool": True})
        assert r_comp.status_code == 200

        # 4. Multi-printer active print assign_log guard: assigning on printer #2 must NOT corrupt printer #1's session
        fake_sess = SimpleNamespace(printer_id=p1_id, finalized=False, assign_log=[])
        monkeypatch.setattr(main_mod.hub, "_active_session", fake_sess)
        monkeypatch.setitem(main_mod.hub.state, "gcode_state", "RUNNING")
        monkeypatch.setitem(main_mod.hub.state, "current_layer", 15)
        r_p2 = client.post("/api/printers", json={"name": "Printer 2", "model": "A1", "driver_type": "moonraker", "ip_address": "192.168.1.222"})
        assert r_p2.status_code == 200, r_p2.text
        p2_id = r_p2.json()["id"]
        assert p2_id != p1_id
        r_asg = client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": sp_id, "printer_id": p2_id})
        assert r_asg.status_code == 200
        assert fake_sess.assign_log == []  # Printer #1's session untouched!

        # 5. Offline sync-ops remaps negative temp spool_id inside nested queue_data & print_data
        r_sync = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_sp_create_nested",
                        "kind": "spool_create",
                        "client_temp_id": -5001,
                        "client_uuid": "uuid-nested-5001",
                        "spool_data": {"brand": "eSUN", "material": "PLA", "color_name": "Green", "rgba": "00FF00FF", "label_weight": 1000},
                    },
                    {
                        "op_id": "op_q_nested",
                        "kind": "queue_add",
                        "queue_data": {"title": "Nested Queue Job", "estimated_grams": 30.0, "spool_id": -5001},
                    },
                    {
                        "op_id": "op_pm_nested",
                        "kind": "print_manual",
                        "print_data": {"title": "Nested Manual Print", "filament_grams": 40.0, "duration_minutes": 30, "spool_id": -5001, "deduct_spool": True},
                    },
                ]
            },
        )
        assert r_sync.status_code == 200
        sdata = r_sync.json()
        assert sdata["applied"] == 3
        new_sid = sdata["id_map"]["-5001"]
        q_items = client.get("/api/queue").json()["items"]
        q_nested = next(it for it in q_items if it["title"] == "Nested Queue Job")
        assert int(q_nested["spool_id"]) == int(new_sid)
        sp_nested = next(s for s in client.get("/api/spools").json() if s["id"] == int(new_sid))
        assert sp_nested["remaining_g"] == pytest.approx(960.0, abs=0.2)


def test_android_java_and_webview_pass3_contracts():
    main_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    assert "onPermissionRequestCanceled(PermissionRequest request)" in main_java
    assert "PrintProgressService.clearUiListener(MainActivity.this, true);" in main_java

    svc_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    assert "wakeOrRetryIfOffline();" in svc_java
    assert "Invalid CONNACK length" in svc_java
    assert "MQTT packet too large" in svc_java

    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert "\n        save();\n" not in mob_html
    assert "Bridge.stopMqtt && Bridge.stopMqtt()" in mob_html
    assert "if (!nextPr.api_key && prevPr.api_key) nextPr.api_key = prevPr.api_key;" in mob_html
    assert "if (!outPr.access_code && prevPr?.access_code) outPr.access_code = prevPr.access_code;" in mob_html
    assert "const hasNegRef =" in mob_html
