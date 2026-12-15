"""Regression tests for SpoolPilot v9.4.2:
- Balanced M622/M623 Flow Dynamics Calibration (M983/M984) removal on 2025/2026 Bambu A1/A1 mini templates
- Preservation of working-temperature M109 wait when removing M983 blocks
- Preservation of active M983 flow calibration when only shortening/removing prime line
- Central G-code preset conflict detection & deterministic execution ordering (PC, Android & Backend)
- Removal of the 10 empty Filamenty (Tuned) catalog cards
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

from backend.gcode_studio import engine as eng
from backend.gcode_studio import router as gs_router
from backend.gcode_studio.gcode_inspector import inspect_gcode_layers

ROOT = Path(__file__).resolve().parent.parent

SAMPLE_A1_2026_FLOW_CAL = """; MACHINE_START_GCODE_START
;===== machine: A1 =========================
M1002 gcode_claim_action : 2
M140 S60
M104 S140
;===== bed leveling ==================================
M1002 judge_flag g29_before_print_flag
M622 J1
    M190 S60
    M109 S140
    G29 A1 X0 Y0 I256 J256
M623
;===== bed leveling end ==================================
;===== extrude cali test ===============================
M104 S220
M1002 judge_flag extrude_cali_flag
M622 J1
    M1002 gcode_claim_action : 8
    M109 S220
    M983 F1.2 A0.3 H0.4
    M1002 judge_last_extrude_cali_success
    M622 J0
        M983 F1.2 A0.3 H0.4
    M623
    M984 A0.1 E1 S1 F1.2 H0.4
M623
G1 X10 Y2 Z0.3 F18000
G1 X120 E12 F1200
;===== for Textured PEI Plate ==
G29.1 Z-0.02
; MACHINE_START_GCODE_END
; layer num/total_layer_count: 1/50
G1 X50 Y50 Z0.2 E1 F1500
; layer num/total_layer_count: 2/50
G1 X60 Y60 Z0.4 E2 F1500
; MACHINE_END_GCODE_START
M104 S0
M140 S0
M1006 S1
M1006 A53 B10 L100 C53 D10 M100 E53 F10 N100
M1006 W
M18
; MACHINE_END_GCODE_END
"""


def test_empty_filament_tuned_cards_removed_from_catalog_and_offline_js():
    assert "Filamenty (Tuned)" not in gs_router.CATEGORIES_ORDER
    assert all(p.category != "Filamenty (Tuned)" for p in eng.PRESETS)
    assert len(eng.PRESETS) == 71
    assert set(eng.PRESET_BY_ID.keys()) == {p.id for p in eng.PRESETS}

    offline = (ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js").read_text(encoding="utf-8")
    assert '"Filamenty (Tuned)"' not in offline
    assert '"exclusive_groups"' in offline
    assert '"conflict_rules"' in offline


def test_disable_flow_cal_2026_nested_m622_preserves_m109_and_balance(tmp_path: Path):
    src = tmp_path / "a1_2026.gcode"
    dst = tmp_path / "a1_2026_out.gcode"
    src.write_text(SAMPLE_A1_2026_FLOW_CAL, encoding="utf-8")

    logs = eng.apply_presets_to_gcode(str(src), str(dst), ["disable_flow_calibration"])
    out = dst.read_text(encoding="utf-8")

    assert "M983 F1.2" not in out
    assert "M984 A0.1" not in out
    assert "M109 S220" in out, "Working-temperature M109 must be preserved when removing M983 block!"
    insp = inspect_gcode_layers(out.encode("utf-8"), "out.gcode", "a1")
    m622_chk = next(c for c in insp["checks"] if c["id"] == "m622_balance")
    assert m622_chk["status"] == "ok", f"Unbalanced M622/M623: {m622_chk}"
    assert any("Wyłączono dynamiczną kalibrację przepływu" in ln for ln in logs)


def test_short_prime_line_alone_preserves_active_flow_cal_but_daily_driver_removes_it(tmp_path: Path):
    src = tmp_path / "a1_prime.gcode"
    dst_prime = tmp_path / "a1_short_prime.gcode"
    dst_daily = tmp_path / "a1_daily.gcode"
    src.write_text(SAMPLE_A1_2026_FLOW_CAL, encoding="utf-8")

    eng.apply_presets_to_gcode(str(src), str(dst_prime), ["short_prime_line"])
    out_prime = dst_prime.read_text(encoding="utf-8")
    assert "M983 F1.2" in out_prime, "Shortening prime line alone must NOT silently delete active Flow Cal!"
    assert "Short 35mm prime line" in out_prime

    eng.apply_presets_to_gcode(str(src), str(dst_daily), ["daily_driver_start"])
    out_daily = dst_daily.read_text(encoding="utf-8")
    assert "M983 F1.2" not in out_daily
    assert "Short 35mm prime line" in out_daily
    assert "M109 S220" in out_daily


def test_conflict_detector_and_deterministic_gcode_resolution(tmp_path: Path):
    # Detector catches mutex + cross-preset conflicts
    issues = eng.detect_preset_conflicts(["sport_mode_124", "ludicrous_166", "temp_boost_10", "melody_mario", "mute_sounds"])
    ids = {i["id"] for i in issues}
    assert "mutex_speed_mode" in ids
    assert "ludicrous_plus_temp_boost" in ids
    assert "melody_vs_mute_end" in ids

    src = tmp_path / "in.gcode"
    src.write_text(SAMPLE_A1_2026_FLOW_CAL, encoding="utf-8")

    # 1. Triple speed mode collapses to single M220 (last wins: night_silent_mode -> S50)
    dst_spd = tmp_path / "spd.gcode"
    logs_spd = eng.apply_presets_to_gcode(str(src), str(dst_spd), ["sport_mode_124", "ludicrous_166", "night_silent_mode"])
    out_spd = dst_spd.read_text(encoding="utf-8")
    m220s = [ln.strip() for ln in out_spd.splitlines() if ln.strip().startswith("M220")]
    assert len(m220s) == 1 and "S50" in m220s[0]
    assert any("[Konflikt:" in ln for ln in logs_spd)

    # 2. Ludicrous + Temp Boost never double-boosts +20C (220 -> 230, NOT 240)
    dst_tmp = tmp_path / "tmp.gcode"
    eng.apply_presets_to_gcode(str(src), str(dst_tmp), ["ludicrous_166", "temp_boost_10"])
    out_tmp = dst_tmp.read_text(encoding="utf-8")
    assert "M109 S230" in out_tmp and "M109 S240" not in out_tmp

    # 3. Melody + Mute is order-independent (Mute always wins cleanly)
    dst_m1, dst_m2 = tmp_path / "m1.gcode", tmp_path / "m2.gcode"
    eng.apply_presets_to_gcode(str(src), str(dst_m1), ["melody_mario", "mute_end_sound_only"])
    eng.apply_presets_to_gcode(str(src), str(dst_m2), ["mute_end_sound_only", "melody_mario"])
    assert "M1006" not in dst_m1.read_text(encoding="utf-8")
    assert "M1006" not in dst_m2.read_text(encoding="utf-8")

    # 4. Force calibration + Disable flow calibration is order-independent (zero orphaned extrude_cali_flag=1)
    dst_f1, dst_f2 = tmp_path / "f1.gcode", tmp_path / "f2.gcode"
    eng.apply_presets_to_gcode(str(src), str(dst_f1), ["force_full_calibration", "disable_flow_calibration"])
    eng.apply_presets_to_gcode(str(src), str(dst_f2), ["disable_flow_calibration", "force_full_calibration"])
    for p in (dst_f1, dst_f2):
        txt = p.read_text(encoding="utf-8")
        assert "M1002 set_flag extrude_cali_flag=1" not in txt
        assert "M1002 set_flag g29_before_print_flag=1" in txt


def test_3mf_ultra_start_order_and_auto_eject_blocks_present_print(tmp_path: Path):
    src = tmp_path / "proj.3mf"
    dst = tmp_path / "proj_out.3mf"
    cfg = {
        "printer_model": "Bambu Lab A1 mini",
        "printer_settings_id": "Bambu Lab A1 mini 0.4 nozzle",
        "machine_start_gcode": SAMPLE_A1_2026_FLOW_CAL,
        "machine_end_gcode": "M104 S0\nM140 S0\nM18\n",
        "before_layer_change_gcode": "",
        "nozzle_temperature": ["220"],
        "nozzle_temperature_initial_layer": ["220"],
        "filament_type": ["PLA"],
    }
    with zipfile.ZipFile(src, "w") as zf:
        zf.writestr("Metadata/project_settings.config", json.dumps(cfg))

    # Even if bed_heat_soak_2min is clicked BEFORE ultra_start_no_ams, canonical ordering preserves Heat Soak!
    logs = eng.apply_presets_to_3mf(
        str(src),
        str(dst),
        ["bed_heat_soak_2min", "ultra_start_no_ams", "present_print", "auto_eject_cool"],
    )
    with zipfile.ZipFile(dst, "r") as zf:
        out_cfg = json.loads(zf.read("Metadata/project_settings.config"))
    assert "G4 S120" in out_cfg["machine_start_gcode"]
    assert any("Prezentacja] Pominięto — konflikt z Auto-Eject" in ln for ln in logs)


def test_pc_and_android_ui_have_live_conflict_banners_and_mutex_toggle():
    pc_js = (ROOT / "frontend" / "gcode_studio.js").read_text(encoding="utf-8")
    mob_js = (ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")
    assert "detectPcPresetConflicts" in pc_js
    assert 'id="gs-conflict-banner"' in pc_js
    assert "exclusive_groups" in pc_js
    assert 'id="mob-gs-conflict-banner"' in mob_js
    assert "exclusive_groups" in mob_js
