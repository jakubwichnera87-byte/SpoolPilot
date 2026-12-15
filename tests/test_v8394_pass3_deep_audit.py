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
