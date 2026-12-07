"""v8.3.74 regression tests:
1) Safe meltzone-only Anti-Ooze retraction (-1.8 mm + -3.0 mm = -4.8 mm total; never -12/-8 mm heatbreak bulb clog).
2) Full Bambu Lab TPU Suite:
   - 4 tuned Bambu TPU filament profiles under dedicated 'TPU' subgroup:
     * tuned_tpu_for_ams (68D, AMS Safe, 12 mm3/s)
     * tuned_tpu_95a_hf (95A HF, 9 mm3/s, No AMS)
     * tuned_tpu_95a (95A Classic, 5 mm3/s, No AMS)
     * tuned_tpu_90a_soft (90A/85A Ultra Soft, 225C, 2.2 mm3/s, No AMS)
   - Dedicated 0.4 mm TPU process profile: proc_020_8_tpu_flex
   - Official Bambu comparison specs, 0.2 mm nozzle exclusion, SuperTack=0C, fallback_parent_name writer,
     filament_catalog swatches, EN i18n, and Android offline bundle parity.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from backend.filament_catalog import get_full_builtin_color_catalog
from backend.gcode_studio import engine as gs_engine
from backend.gcode_studio import i18n_en, official_bambu_specs as obs, router as gs_router

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_anti_ooze_total_retraction_stays_safely_inside_meltzone():
    a1m_ams = "G92 E0\nG1 E-0.8 F2400\nM620 S255\nG1 X181 F12000\nT255\nM621 S255\nM104 S0\nM140 S0\nM18\n"
    a1m_no_ams = "G92 E0\nG1 E-0.8 F1800\nM104 S0\nM140 S0\nM18\n"

    for sample in (a1m_ams, a1m_no_ams):
        out, _ = gs_engine._apply_anti_ooze_clean_tip(sample, base_printer="Bambu Lab A1 mini 0.4 nozzle")
        retracts = [abs(float(m)) for m in re.findall(r"G1\s+E(-\d+(?:\.\d+)?)", out)]
        assert retracts == [1.8, 3.0], f"Expected safe [-1.8, -3.0] retracts, got {retracts}"
        assert sum(retracts) <= 5.0
        assert "E-12" not in out and "E-8" not in out
        assert "M109 S140" not in out
        assert "M400 P6000" in out


def test_anti_ooze_ui_subtitles_reflect_safe_3mm_retract():
    pc_js = (REPO_ROOT / "frontend" / "gcode_studio.js").read_text(encoding="utf-8")
    mob_js = (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")
    assert "-12 mm" not in pc_js
    assert "-12 mm" not in mob_js
    assert "-3 mm" in pc_js and "-4.8 mm" in pc_js
    assert "-3 mm" in mob_js and "-4.8 mm" in mob_js


def test_bambu_tpu_suite_filaments_process_and_official_comparisons():
    assert "TPU" in gs_router.FILAMENT_SUBGROUPS

    tpu_ids = ("tuned_tpu_for_ams", "tuned_tpu_95a_hf", "tuned_tpu_95a", "tuned_tpu_90a_soft")
    for pid in tpu_ids:
        assert pid in gs_engine.PRESET_BY_ID
        assert pid in gs_engine.FILAMENT_PRESET_SPECS
        assert pid in gs_engine._NO_02_NOZZLE_FILAMENTS
        assert pid in i18n_en.PRESET_EN
        assert gs_engine.PRESET_BY_ID[pid].sub_group == "TPU"
        spec = gs_engine.FILAMENT_PRESET_SPECS[pid]
        ov = spec["filament_ov"]
        assert ov["supertack_plate_temp"] == ["0"]
        assert ov["hot_plate_temp"] == ["30"]
        assert spec["parent_name"] in obs.OFFICIAL_BAMBU_FILAMENT_SPECS
        assert spec["parent_name"] in obs.OFFICIAL_BAMBU_FILAMENT_TDS
        cmp = obs.build_filament_official_comparison(pid, spec)
        assert cmp is not None and cmp["rows"]

    # Check exact tuned values per TPU hardness
    assert gs_engine.FILAMENT_PRESET_SPECS["tuned_tpu_for_ams"]["filament_ov"]["filament_max_volumetric_speed"] == ["12"]
    assert gs_engine.FILAMENT_PRESET_SPECS["tuned_tpu_95a_hf"]["filament_ov"]["filament_max_volumetric_speed"] == ["9"]
    assert gs_engine.FILAMENT_PRESET_SPECS["tuned_tpu_95a"]["filament_ov"]["filament_max_volumetric_speed"] == ["5"]
    assert gs_engine.FILAMENT_PRESET_SPECS["tuned_tpu_90a_soft"]["filament_ov"]["nozzle_temperature"] == ["225"]
    assert gs_engine.FILAMENT_PRESET_SPECS["tuned_tpu_90a_soft"]["filament_ov"]["filament_max_volumetric_speed"] == ["2.2"]
    assert gs_engine.FILAMENT_PRESET_SPECS["tuned_tpu_90a_soft"]["filament_ov"]["filament_retraction_length"] == ["0.2"]

    # Dedicated 0.4 mm TPU process profile
    assert "proc_020_8_tpu_flex" in gs_engine.PROCESS_PRESET_SPECS
    assert "proc_020_8_tpu_flex" in i18n_en.PROCESS_EN
    proc = gs_engine.PROCESS_PRESET_SPECS["proc_020_8_tpu_flex"]
    assert proc["process_ov"]["reduce_crossing_wall"] == "1"
    assert proc["process_ov"]["sparse_infill_pattern"] == "gyroid"
    assert proc["process_ov"]["outer_wall_speed"] == ["50"]

    # Filament catalog swatches include Bambu TPU for AMS, 95A HF, 90A, 85A
    bambu_tpu_mats = {m for b, m, _, _ in get_full_builtin_color_catalog() if b == "Bambu Lab" and "TPU" in m}
    assert {"TPU for AMS", "TPU 95A HF", "TPU 90A", "TPU 85A"}.issubset(bambu_tpu_mats)


def test_bambu_tpu_writer_falls_back_to_95a_parent_on_older_bambu_studio(tmp_path: Path, monkeypatch):
    user_dir = tmp_path / "user" / "999"
    sys_fdir = tmp_path / "system" / "BBL" / "filament"
    user_dir.mkdir(parents=True)
    sys_fdir.mkdir(parents=True)
    # Simulate older Bambu Studio having ONLY Bambu TPU 95A @BBL A1M.json
    (sys_fdir / "Bambu TPU 95A @BBL A1M.json").write_text(json.dumps({"setting_id": "GFSU01_OLD"}), encoding="utf-8")

    monkeypatch.setattr(gs_engine, "_get_all_bambu_user_dirs", lambda: [(user_dir, "999")])
    monkeypatch.setattr(gs_engine, "_get_bambu_studio_root", lambda: tmp_path)
    monkeypatch.setattr(gs_engine, "_get_bambu_exe", lambda: None)

    gs_engine._write_filament_profiles_to_bambu(["tuned_tpu_for_ams", "tuned_tpu_90a_soft"])
    fdir = user_dir / "filament"
    for pid in ("tuned_tpu_for_ams", "tuned_tpu_90a_soft"):
        spec = gs_engine.FILAMENT_PRESET_SPECS[pid]
        fname = gs_engine._sanitize_profile_filename(spec["bambu_name"]) + ".json"
        written = json.loads((fdir / fname).read_text(encoding="utf-8"))
        assert written["inherits"] == "Bambu TPU 95A @BBL A1M"
        assert "Bambu Lab A1 mini 0.2 nozzle" not in written["compatible_printers"]


def test_android_offline_bundle_has_tpu_subgroup_and_profiles():
    bundle_js = (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js").read_text(encoding="utf-8")
    data = json.loads(bundle_js[len("window.GCODE_STUDIO_OFFLINE = ") :].strip().rstrip(";"))
    assert "TPU" in data["filament_subgroups"]
    fil_ids = {f["id"] for f in data["filament_profiles"]}
    assert {"tuned_tpu_for_ams", "tuned_tpu_95a_hf", "tuned_tpu_95a", "tuned_tpu_90a_soft"}.issubset(fil_ids)
    proc_ids = {p["id"] for p in data["process_profiles"]}
    assert "proc_020_8_tpu_flex" in proc_ids
