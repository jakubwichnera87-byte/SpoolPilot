"""Regression tests for v8.3.55 tuned filament (24) & nozzle process (120) profile polish."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from backend.gcode_studio import engine as gs_engine
from backend.gcode_studio.engine import (
    FILAMENT_PRESET_SPECS,
    PRESET_BY_ID,
    PROCESS_PRESET_SPECS,
    _NO_02_NOZZLE_FILAMENTS,
    _write_filament_profiles_to_bambu,
)
from backend.gcode_studio.i18n_en import PRESET_EN, PROCESS_EN


def _num(val: Any) -> float:
    raw = val[0] if isinstance(val, list) and val else val
    return float(str(raw).replace("%", "").strip())


def test_all_24_filaments_have_calibrated_plate_temps_and_volumetric_caps() -> None:
    assert len(FILAMENT_PRESET_SPECS) == 27

    for pid, spec in FILAMENT_PRESET_SPECS.items():
        ov = spec["filament_ov"]
        # Smooth PEI + SuperTack + Cool Plate explicit temps present on all 27 filaments
        for key in (
            "hot_plate_temp",
            "hot_plate_temp_initial_layer",
            "supertack_plate_temp",
            "supertack_plate_temp_initial_layer",
            "cool_plate_temp",
            "cool_plate_temp_initial_layer",
        ):
            assert key in ov and isinstance(ov[key], list) and ov[key], f"{pid} missing {key}"

        if "petg" not in pid and "tpu" not in pid:
            # No PLA should drop below 60°C on Textured PEI (prevents open-frame warp shock)
            assert _num(ov["textured_plate_temp"]) >= 60.0, f"{pid} textured_plate_temp too low"
            assert ov["hot_plate_temp"] == (["65"] if "glow" in pid else ["60"])
            if "silk" in pid:
                assert ov["supertack_plate_temp"] == ["0"]
                assert ov["cool_plate_temp"] == ["35"]
            elif "pla_cf" in pid:
                assert ov["supertack_plate_temp"] == ["50"]
                assert ov["cool_plate_temp"] == ["45"]
            else:
                assert ov["supertack_plate_temp"] == ["45"]
                assert ov["cool_plate_temp"] == ["35"]
        elif "petg" in pid:
            assert ov["hot_plate_temp"] == ["70"]
            assert ov["supertack_plate_temp"] == ["70"]
            assert ov["cool_plate_temp"] == ["0"]
        else:
            assert ov["hot_plate_temp"] == ["30"]
            assert ov["supertack_plate_temp"] == ["0"]
            assert ov["cool_plate_temp"] == ["30"]

    # Calibrated volumetric speeds (real A1/A1 mini hotend ceiling)
    assert _num(FILAMENT_PRESET_SPECS["pla_basic_fast_sport"]["filament_ov"]["filament_max_volumetric_speed"]) == 24.0
    assert _num(FILAMENT_PRESET_SPECS["pla_basic_turbo_limit"]["filament_ov"]["filament_max_volumetric_speed"]) == 25.0
    assert _num(FILAMENT_PRESET_SPECS["pla_matte_fast_risk"]["filament_ov"]["filament_max_volumetric_speed"]) == 23.0
    assert _num(FILAMENT_PRESET_SPECS["petg_hf_fast_risk"]["filament_ov"]["filament_max_volumetric_speed"]) == 21.0

    # PETG HF has first-3-layers fan off
    assert FILAMENT_PRESET_SPECS["tuned_petg_hf"]["filament_ov"]["close_fan_the_first_x_layers"] == ["3"]
    assert FILAMENT_PRESET_SPECS["petg_hf_fast_risk"]["filament_ov"]["close_fan_the_first_x_layers"] == ["3"]

    # PLA Wood/Marble at 220°C (better flow through fibers)
    assert FILAMENT_PRESET_SPECS["tuned_pla_wood_marble"]["filament_ov"]["nozzle_temperature"] == ["220"]

    # PETG Translucent has explicit wipe settings
    assert FILAMENT_PRESET_SPECS["tuned_petg_translucent"]["filament_ov"]["filament_wipe"] == ["1"]
    assert FILAMENT_PRESET_SPECS["tuned_petg_translucent"]["filament_ov"]["filament_wipe_distance"] == ["1.2"]

    # PLA Silk process_ov uses Bambu Studio project_settings.config scalar string schema
    silk_pov = FILAMENT_PRESET_SPECS["tuned_pla_silk"]["process_ov"]
    assert silk_pov["outer_wall_speed"] == "55"
    assert silk_pov["top_surface_speed"] == "75"
    assert silk_pov["outer_wall_acceleration"] == "3000"


def test_filament_writer_enables_02mm_nozzle_only_for_19_clean_filaments(tmp_path: Path, monkeypatch) -> None:
    user_dir = tmp_path / "user" / "12345"
    user_dir.mkdir(parents=True)
    monkeypatch.setattr(gs_engine, "_get_all_bambu_user_dirs", lambda: [(user_dir, "12345")])
    monkeypatch.setattr(gs_engine, "_get_bambu_studio_root", lambda: None)
    monkeypatch.setattr(gs_engine, "_get_bambu_exe", lambda: None)

    all_ids = list(FILAMENT_PRESET_SPECS.keys())
    installed = _write_filament_profiles_to_bambu(all_ids)
    assert len(installed) == 27

    fdir = user_dir / "filament"
    clean_with_02 = 0
    excluded_without_02 = 0

    for pid, spec in FILAMENT_PRESET_SPECS.items():
        fname = gs_engine._sanitize_profile_filename(spec["bambu_name"]) + ".json"
        data = json.loads((fdir / fname).read_text(encoding="utf-8"))
        compat = data["compatible_printers"]
        if pid in _NO_02_NOZZLE_FILAMENTS:
            assert "Bambu Lab A1 mini 0.2 nozzle" not in compat, f"{pid} must NOT allow 0.2 nozzle"
            assert "Bambu Lab A1 0.2 nozzle" not in compat, f"{pid} must NOT allow 0.2 nozzle"
            assert "Bambu Lab A1 mini 0.4 nozzle" in compat
            excluded_without_02 += 1
        else:
            assert "Bambu Lab A1 mini 0.2 nozzle" in compat, f"{pid} should support 0.2 nozzle"
            assert "Bambu Lab A1 0.2 nozzle" in compat, f"{pid} should support 0.2 nozzle"
            clean_with_02 += 1

    assert excluded_without_02 == 8
    assert clean_with_02 == 19


def test_all_120_process_profiles_respect_flow_accel_overlap_and_official_evst() -> None:
    assert len(PROCESS_PRESET_SPECS) == 128

    caps = {"0.2": 7.5, "0.4": 26.0, "0.6": 30.0, "0.8": 32.0}
    defw = {"0.2": 0.22, "0.4": 0.44, "0.6": 0.65, "0.8": 0.85}

    for pid, spec in PROCESS_PRESET_SPECS.items():
        pov = spec["process_ov"]
        nozzle = str(spec.get("nozzle", "0.4"))
        lh = _num(pov.get("layer_height", "0.20"))
        wo = _num(pov.get("outer_wall_line_width", pov.get("line_width", defw[nozzle])))
        wi = _num(pov.get("inner_wall_line_width", pov.get("line_width", defw[nozzle])))
        winf = _num(pov.get("sparse_infill_line_width", wi))

        for skey, width in (
            ("outer_wall_speed", wo),
            ("inner_wall_speed", wi),
            ("sparse_infill_speed", winf),
            ("internal_solid_infill_speed", wi),
            ("top_surface_speed", wo),
        ):
            if skey in pov:
                flow = lh * width * _num(pov[skey])
                assert flow <= caps[nozzle] + 0.05, f"{pid}.{skey} flow={flow:.2f} exceeds {caps[nozzle]}"

        if "default_acceleration" in pov:
            assert _num(pov["default_acceleration"]) <= 7500.0, f"{pid} default_acceleration > 7500"
        if "travel_short_distance_acceleration" in pov:
            assert _num(pov["travel_short_distance_acceleration"]) <= 8000.0
        if "outer_wall_acceleration" in pov:
            assert _num(pov["outer_wall_acceleration"]) <= 5000.0

        # Official Bambu Studio enum (EnsureVerticalThicknessLevel::evtEnabled) MUST be preserved
        if "ensure_vertical_shell_thickness" in pov:
            assert pov["ensure_vertical_shell_thickness"] == "enabled"

    # 0.8 mm Turbo Draft has 3 top layers (1.68 mm) instead of 2 (1.12 mm)
    n08_turbo = PROCESS_PRESET_SPECS["proc_n08_056_4_turbo_draft"]["process_ov"]
    assert n08_turbo["top_shell_layers"] == "3"
    assert n08_turbo["top_shell_thickness"] == "1.68"

    # Quality/daily/draft profiles use 15% overlap (no bleed-through), structural keep 25%
    assert PROCESS_PRESET_SPECS["proc_020_2_daily_gold"]["process_ov"]["infill_wall_overlap"] == "15%"
    assert PROCESS_PRESET_SPECS["proc_028_4_turbo_draft"]["process_ov"]["infill_wall_overlap"] == "15%"
    assert PROCESS_PRESET_SPECS["proc_020_5_strong_tech"]["process_ov"]["infill_wall_overlap"] == "25%"
    assert PROCESS_PRESET_SPECS["proc_028_2_strong_brackets"]["process_ov"]["infill_wall_overlap"] == "25%"


def test_pl_and_en_descriptions_match_calibrated_numbers() -> None:
    assert "24 mm³/s" in PRESET_BY_ID["pla_basic_fast_sport"].name
    assert "25 mm³/s" in PRESET_BY_ID["pla_basic_turbo_limit"].name
    assert "23 mm³/s" in PRESET_BY_ID["pla_matte_fast_risk"].name
    assert "21 mm³/s" in PRESET_BY_ID["petg_hf_fast_risk"].name
    assert "220°C" in PRESET_BY_ID["tuned_pla_wood_marble"].short_desc
    assert "65→62°C" in PRESET_BY_ID["tuned_pla_basic"].short_desc

    assert "24 mm³/s" in PRESET_EN["pla_basic_fast_sport"]["name"]
    assert "25 mm³/s" in PRESET_EN["pla_basic_turbo_limit"]["name"]
    assert "23 mm³/s" in PRESET_EN["pla_matte_fast_risk"]["name"]
    assert "21 mm³/s" in PRESET_EN["petg_hf_fast_risk"]["name"]
    assert "220°C" in PRESET_EN["tuned_pla_wood_marble"]["short_desc"]
    assert "65→62°C" in PRESET_EN["tuned_pla_basic"]["short_desc"]
    assert "7500" in PROCESS_EN["proc_028_4_turbo_draft"]["desc"]
    assert "1.68 mm" in PROCESS_EN["proc_n08_056_4_turbo_draft"]["desc"]
