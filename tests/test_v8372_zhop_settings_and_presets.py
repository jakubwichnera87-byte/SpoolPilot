"""Tests for v8.3.72 Z-Hop settings in Wizard and 7 situation-based Z-Hop presets."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from backend.gcode_studio import engine as eng
from backend.gcode_studio import i18n_en
from backend.gcode_studio import wizard_engine as wiz


def _make_sample_3mf(path: Path, n_extruders: int = 1, n_filaments: int = 2) -> None:
    cfg = {
        "printer_settings_id": "Bambu Lab A1 mini 0.4 nozzle",
        "machine_start_gcode": "G28\nG29.2 S1\n",
        "machine_end_gcode": "M104 S0\nM140 S0\nM18\n",
        "nozzle_temperature": ["220"] * n_filaments,
        "nozzle_temperature_initial_layer": ["220"] * n_filaments,
        "z_hop": ["0.4"] * n_extruders,
        "z_hop_types": ["Auto Lift"] * n_extruders,
        "filament_z_hop": ["nil"] * n_filaments,
        "filament_z_hop_types": ["nil"] * n_filaments,
        "different_settings_to_system": ["", "", "", ""],
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/project_settings.config", json.dumps(cfg))
        zf.writestr("Metadata/machine_settings_1.config", json.dumps({"z_hop": ["0.4"] * n_extruders}))
        zf.writestr("Metadata/filament_settings_1.config", json.dumps({"filament_z_hop": ["nil"]}))
        zf.writestr("Metadata/plate_1.gcode", "; stale gcode\nG1 X10 Y10\n")


def test_all_7_zhop_presets_exist_and_have_en_translations():
    expected = {
        "zhop_off",
        "zhop_spiral_04",
        "zhop_slope_04",
        "zhop_overhang_06",
        "zhop_safe_08",
        "zhop_miniatures_02",
        "zhop_custom",
        "tree_support_antiknock",
    }
    assert expected == eng.ZHOP_PRESET_IDS
    for pid in expected:
        assert pid in eng.PRESET_BY_ID
        p = eng.PRESET_BY_ID[pid]
        assert p.category == "Jakość & Cisza"
        assert p.supports_3mf is True
        assert p.supports_gcode is False
        assert pid in i18n_en.PRESET_EN
        en = i18n_en.PRESET_EN[pid]
        assert en["name"] and en["short_desc"] and en["watch_out"]


@pytest.mark.parametrize(
    "pid,params,exp_zhop,exp_type,exp_above,exp_cross",
    [
        ("zhop_off", {}, "0", None, "0", None),
        ("zhop_spiral_04", {}, "0.4", "Spiral Lift", "0.2", None),
        ("zhop_slope_04", {}, "0.4", "Slope Lift", "0.2", None),
        ("zhop_overhang_06", {}, "0.6", "Spiral Lift", "0.2", "1"),
        ("zhop_safe_08", {}, "0.8", "Normal Lift", "0.2", "1"),
        ("zhop_miniatures_02", {}, "0.2", "Spiral Lift", "0.16", None),
        ("zhop_custom", {"zhop_mm": "0,75"}, "0.75", "Spiral Lift", "0.2", None),
        ("zhop_custom", {"zhop_mm": "5.0"}, "2", "Spiral Lift", "0.2", None),
        ("zhop_custom", {"zhop_mm": "0"}, "0", None, "0", None),
    ],
)
def test_zhop_presets_apply_to_3mf(tmp_path, pid, params, exp_zhop, exp_type, exp_above, exp_cross):
    src = tmp_path / "in.3mf"
    dst = tmp_path / "out.3mf"
    _make_sample_3mf(src, n_extruders=2, n_filaments=2)

    logs = eng.apply_presets_to_3mf(str(src), str(dst), [pid], params=params)
    assert any("Z-Hop" in l for l in logs)

    with zipfile.ZipFile(dst, "r") as zf:
        cfg = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
        mcfg = json.loads(zf.read("Metadata/machine_settings_1.config").decode("utf-8"))
        fcfg = json.loads(zf.read("Metadata/filament_settings_1.config").decode("utf-8"))

    # Expanded to match 2 extruders & 2 filaments
    assert cfg["z_hop"] == [exp_zhop, exp_zhop]
    assert mcfg["z_hop"] == [exp_zhop, exp_zhop]
    assert cfg["filament_z_hop"] == [exp_zhop, exp_zhop]
    assert fcfg["filament_z_hop"] == [exp_zhop]
    assert cfg["retract_lift_above"] == [exp_above, exp_above]
    if exp_type:
        assert cfg["z_hop_types"] == [exp_type, exp_type]
        assert cfg["filament_z_hop_types"] == [exp_type, exp_type]
    if exp_cross is not None:
        assert cfg["reduce_crossing_wall"] == exp_cross


def test_wizard_zhop_save_and_reload_roundtrip(tmp_path, monkeypatch):
    bs_root = tmp_path / "BambuStudio"
    user_m = bs_root / "user" / "12345" / "machine"
    user_m.mkdir(parents=True)

    mock_tpl = {
        "setting_id": "GM020",
        "machine_start_gcode": "G28\nM620 S0A\nM621 S0A\nG29.2 S1\n",
        "machine_end_gcode": "M104 S0\nM140 S0\nM18\n",
        "time_lapse_gcode": "",
        "before_layer_change_gcode": "",
        "source_label": "Mock A1 mini",
    }
    monkeypatch.setattr(wiz, "load_printer_templates", lambda base: mock_tpl)
    monkeypatch.setattr(wiz, "_get_all_bambu_user_dirs", lambda: [(bs_root / "user" / "12345", "12345")])
    monkeypatch.setattr(wiz, "_detect_bambu_preset_version", lambda: "2.1.0.0")
    monkeypatch.setattr(wiz, "set_bambu_profile_bed_type", lambda name, bed: (True, "ok"))
    monkeypatch.setattr(wiz, "get_bambu_profile_bed_type", lambda name: None)

    cfg = wiz.WizardConfig(
        profile_name="A1 mini ZHop Test",
        z_hop_height="0.8",
        z_hop_type="Normal Lift",
        z_hop_above="0.2",
        z_hop_below="150",
    )
    saved_paths, built = wiz.save_wizard_profile_to_bambu(cfg)
    assert len(saved_paths) == 1
    assert built["machine_overrides"] == {
        "z_hop": ["0.8"],
        "z_hop_types": ["Normal Lift"],
        "retract_lift_above": ["0.2"],
        "retract_lift_below": ["150"],
    }
    assert any("Z-Hop: 0.8 mm, Normal Lift" in c for c in built["changes"])

    raw_json = json.loads(Path(saved_paths[0]).read_text(encoding="utf-8"))
    assert raw_json["z_hop"] == ["0.8"]
    assert raw_json["z_hop_types"] == ["Normal Lift"]
    assert raw_json["retract_lift_above"] == ["0.2"]
    assert raw_json["retract_lift_below"] == ["150"]

    # 1) Exact lossless reload via @WIZARD_STATE_B64
    reloaded, _ = wiz.load_wizard_config_from_profile(saved_paths[0])
    assert reloaded.z_hop_height == "0.8"
    assert reloaded.z_hop_type == "Normal Lift"
    assert reloaded.z_hop_above == "0.2"
    assert reloaded.z_hop_below == "150"

    # 2) Heuristic reload on plain Bambu Studio profile JSON (without @WIZARD_STATE_B64)
    plain_path = user_m / "PlainBambuZHop.json"
    plain_path.write_text(
        json.dumps(
            {
                "name": "PlainBambuZHop",
                "inherits": "Bambu Lab A1 mini 0.4 nozzle",
                "z_hop": ["0.6"],
                "z_hop_types": ["Spiral Lift"],
                "retract_lift_above": ["0.4"],
                "retract_lift_below": ["120"],
                "machine_end_gcode": "M104 S0\nM140 S0\nM18\n",
            }
        ),
        encoding="utf-8",
    )
    heur_cfg, _ = wiz.load_wizard_config_from_profile(str(plain_path))
    assert heur_cfg.z_hop_height == "0.6"
    assert heur_cfg.z_hop_type == "Spiral Lift"
    assert heur_cfg.z_hop_above == "0.4"
    assert heur_cfg.z_hop_below == "120"

    # 3) Factory defaults emit NO Z-hop JSON keys (pure inheritance)
    fac_built = wiz.build_wizard_gcodes(wiz.WizardConfig())
    assert fac_built["machine_overrides"] == {}


def test_save_as_bambu_printer_profile_writes_zhop_keys(tmp_path, monkeypatch):
    user_m = tmp_path / "user" / "default" / "machine"
    user_m.mkdir(parents=True)
    monkeypatch.setattr(eng, "_load_system_a1m_templates", lambda: ("G28\n", "M104 S0\nM18\n", "", ""))
    monkeypatch.setattr(eng, "_get_all_bambu_user_dirs", lambda: [(tmp_path / "user" / "default", "default")])
    monkeypatch.setattr(eng, "_detect_bambu_preset_version", lambda: "2.1.0.0")

    saved, logs = eng.save_as_bambu_printer_profile(
        "A1 mini Custom ZHop",
        ["zhop_custom"],
        params={"zhop_mm": "0.7"},
    )
    assert len(saved) == 1
    assert any("z_hop=0.7 mm" in l for l in logs)
    data = json.loads(Path(saved[0]).read_text(encoding="utf-8"))
    assert data["z_hop"] == ["0.7"]
    assert data["z_hop_types"] == ["Spiral Lift"]
    assert data["retract_lift_above"] == ["0.2"]
