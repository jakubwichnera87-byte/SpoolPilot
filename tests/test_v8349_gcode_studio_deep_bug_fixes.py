"""Regression tests for v8.3.49 deep bug hunt across G-code Studio, Wizard, Cloud Sync, and Slicer Bridge."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend.gcode_studio import engine as eng
from backend.gcode_studio import melodies as mel
from backend.gcode_studio import router as gs_router
from backend.gcode_studio import wizard_engine as wiz


def _seed_bambu_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, cloud_sync: bool = False) -> Path:
    appdata = tmp_path / "AppData"
    bs_root = appdata / "BambuStudio"
    (bs_root / "user" / "123456" / "machine").mkdir(parents=True)
    (bs_root / "user" / "123456" / "filament").mkdir(parents=True)
    (bs_root / "user" / "123456" / "process").mkdir(parents=True)
    (bs_root / "user" / "default" / "machine").mkdir(parents=True)
    (bs_root / "user" / "default" / "filament").mkdir(parents=True)
    (bs_root / "user" / "default" / "process").mkdir(parents=True)
    sys_m = bs_root / "system" / "BBL" / "machine"
    sys_m.mkdir(parents=True)

    start_tpl = (
        ";===== start printer sound =========\n"
        "M17\nM1006 S1\nM1006 A10 B10 L100 C10 D10 M100 E10 F10 N100\nM1006 W\n"
        "M620 S[initial_no_support_extruder]A\n"
        "G1 E50 F200\nG1 E50 F{outer_wall_volumetric_speed/(1.75*1.75/4*3.14)*60}\n"
        "M621 S[initial_no_support_extruder]A\n"
        ";===== wipe nozzle =====\nG1 X-13.5 F3000\n;===== wipe nozzle end =====\n"
        ";===== bed leveling =====\nG29 A1\n;===== home after wipe mouth end =====\n"
        ";===== extrude cali test =====\nG1 X50 E10 F1200\n;========turn off light========\n"
        "G29.2 S1\n"
        "G29.1 Z{-0.02}\n"
    )
    end_tpl = (
        ";===== end =====\n"
        "G92 E0\nG1 E-0.8 F1800\n"
        "M620 S255\nM621 S255\n"
        "M140 S0\n"
        ";=====printer finish  sound=========\n"
        "M17\nM1006 S1\nM1006 A20 B10 L100 C20 D10 M100 E20 F10 N100\nM1006 W\n"
        "M18\n"
    )
    (sys_m / "Bambu Lab A1 mini 0.4 nozzle.json").write_text(
        json.dumps(
            {
                "name": "Bambu Lab A1 mini 0.4 nozzle",
                "setting_id": "GM020",
                "machine_start_gcode": start_tpl,
                "machine_end_gcode": end_tpl,
                "time_lapse_gcode": "; timelapse_record_flag\nG39.3\n",
            }
        ),
        encoding="utf-8",
    )
    conf_data = {
        "app": {"sync_user_preset": cloud_sync},
        "presets": {"machine": ""},
        "user_bed_type_list": {},
    }
    body = json.dumps(conf_data, indent=4)
    (bs_root / "BambuStudio.conf").write_text(body + "\n# MD5 checksum 00000000000000000000000000000000\n", encoding="utf-8")

    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.delenv("BAMBUSPOOL_STUDIO_APPDATA_DIR", raising=False)
    monkeypatch.setattr(eng, "is_bambu_studio_running", lambda: False)
    monkeypatch.setattr(wiz, "_get_bambu_exe", lambda: None)
    return bs_root


def test_zip_slip_and_nondict_rejected_in_profile_import(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bs_root = _seed_bambu_env(tmp_path, monkeypatch)
    zpath = tmp_path / "evil.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        z.writestr("machine/../../escaped.json", '{"name": "Evil"}')
        z.writestr("machine/subdir/nested.json", '{"name": "Nested"}')
        z.writestr("machine/not_a_dict.json", '["bad", "list"]')
        z.writestr("machine/Good Profile.json", '{"name": "Good Profile", "inherits": "Bambu Lab A1 mini 0.4 nozzle"}')

    imported = eng.import_user_profiles_zip(str(zpath))
    assert imported == ["Good Profile"]
    assert not (bs_root / "user" / "escaped.json").exists()
    assert not (bs_root / "escaped.json").exists()
    assert (bs_root / "user" / "123456" / "machine" / "Good Profile.json").is_file()
    assert not (bs_root / "user" / "123456" / "machine" / "not_a_dict.json").exists()


def test_base_printer_path_traversal_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_bambu_env(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        wiz.load_printer_templates("../../BambuStudio")
    with pytest.raises(ValueError):
        wiz.load_printer_templates("..\\evil")
    with pytest.raises(FileNotFoundError):
        wiz.load_printer_templates("Bambu Lab A1 0.4 nozzle")


def test_validate_user_profile_path_enforces_kind_and_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bs_root = _seed_bambu_env(tmp_path, monkeypatch)
    fil_p = bs_root / "user" / "123456" / "filament" / "MyPLA.json"
    fil_p.write_text('{"name": "MyPLA"}', encoding="utf-8")
    mach_p = bs_root / "user" / "123456" / "machine" / "MyA1.json"
    mach_p.write_text('{"name": "MyA1"}', encoding="utf-8")
    top_p = bs_root / "user" / "root_level.json"
    top_p.write_text("{}", encoding="utf-8")

    # Machine-only endpoints must reject filament paths
    with pytest.raises(HTTPException) as ei:
        gs_router._validate_user_profile_path(str(fil_p), allowed_kinds=("machine",))
    assert ei.value.status_code == 403

    # Root-level json outside <uid>/<kind>/ must be rejected
    with pytest.raises(HTTPException) as ei2:
        gs_router._validate_user_profile_path(str(top_p))
    assert ei2.value.status_code == 403

    # Valid machine path passes
    assert gs_router._validate_user_profile_path(str(mach_p), allowed_kinds=("machine",)) == mach_p.resolve()


def test_dict_to_wizard_config_parses_string_booleans_strictly() -> None:
    cfg = gs_router._dict_to_wizard_config({"ams_load": "false", "parallel_preheat": "0", "anti_ooze_tip": "true", "start_melody_volume": True})
    assert cfg.ams_load is False
    assert cfg.parallel_preheat is False
    assert cfg.anti_ooze_tip is True
    # Bool passed to int field falls back to default (100) rather than becoming 1
    assert cfg.start_melody_volume == 100


def test_edit_in_place_does_not_clone_to_other_user_dirs_and_revives_from_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bs_root = _seed_bambu_env(tmp_path, monkeypatch, cloud_sync=True)
    fil_j = bs_root / "user" / "123456" / "filament" / "CustomPLA.json"
    fil_i = bs_root / "user" / "123456" / "filament" / "CustomPLA.info"
    fil_j.write_text(json.dumps({"name": "CustomPLA", "nozzle_temperature": ["215"]}), encoding="utf-8")
    fil_i.write_text("sync_info = delete\nuser_id = 123456\nsetting_id = PFUS12345\nbase_id = GFL99\nupdated_time = 9999999999\n", encoding="utf-8")

    eng.update_filament_profile_params(str(fil_j), {"nozzle_temperature": "225", "name": "HackedName"})

    # Must NOT have cloned into user/default/filament!
    assert not (bs_root / "user" / "default" / "filament" / "CustomPLA.json").exists()
    # Must preserve protected name and update nozzle temp
    saved = json.loads(fil_j.read_text(encoding="utf-8"))
    assert saved["name"] == "CustomPLA"
    assert saved["nozzle_temperature"] == ["225"]
    # Must revive sync_info from delete -> update, preserve setting_id, and bump updated_time
    info = eng._parse_info_file(fil_i)
    assert info["sync_info"] == "update"
    assert info["setting_id"] == "PFUS12345"
    assert int(info["updated_time"]) > 9999999999


def test_rename_cloud_synced_profile_leaves_delete_tombstone_and_migrates_bed_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bs_root = _seed_bambu_env(tmp_path, monkeypatch, cloud_sync=True)
    old_j = bs_root / "user" / "123456" / "machine" / "OldPrinter.json"
    old_i = bs_root / "user" / "123456" / "machine" / "OldPrinter.info"
    old_j.write_text(json.dumps({"name": "OldPrinter", "printer_settings_id": "OldPrinter"}), encoding="utf-8")
    old_i.write_text("sync_info = synced\nuser_id = 123456\nsetting_id = MPUS999\nbase_id = GM020\nupdated_time = 1000\n", encoding="utf-8")
    eng.set_bambu_profile_bed_type("OldPrinter", "Supertack Plate")

    new_path = eng.rename_user_bambu_profile(str(old_j), "NewPrinter")
    assert Path(new_path).is_file()
    # Old cloud profile must have sync_info = delete tombstone so Cloud Sync won't resurrect it
    old_info = eng._parse_info_file(old_i)
    assert old_info["sync_info"] == "delete"
    assert old_info["setting_id"] == "MPUS999"
    # Bed type migrated to NewPrinter and removed from OldPrinter
    assert eng.get_bambu_profile_bed_type("NewPrinter") == "Supertack Plate"
    assert eng.get_bambu_profile_bed_type("OldPrinter") is None


def test_apply_presets_to_3mf_single_filament_diffs_and_atomic_overwrite(tmp_path: Path) -> None:
    p3 = tmp_path / "single.3mf"
    proj_cfg = {
        "nozzle_temperature": ["220", "250"],
        "nozzle_temperature_initial_layer": ["220", "250"],
        "textured_plate_temp_initial_layer": ["60", "70"],
        "different_settings_to_system": ["", "", ""],  # 3-element (1-filament) project
        "machine_start_gcode": "G28\n",
        "machine_end_gcode": "M140 S0\nM18\n",
    }
    with zipfile.ZipFile(p3, "w") as z:
        z.writestr("Metadata/project_settings.config", json.dumps(proj_cfg))
        z.writestr("Metadata/filament_settings_1.config", json.dumps({"nozzle_temperature": ["220"]}))
        z.writestr("Metadata/filament_settings_2.config", json.dumps({"nozzle_temperature": ["250"]}))
        z.writestr("Metadata/plate_1.gcode", "; stale\n")

    # Apply in-place (input_path == output_path) must NOT truncate!
    eng.apply_presets_to_3mf(str(p3), str(p3), ["temp_boost_10", "keep_bed_warm"])

    with zipfile.ZipFile(p3, "r") as z:
        assert "Metadata/plate_1.gcode" not in z.namelist()
        cfg = json.loads(z.read("Metadata/project_settings.config").decode("utf-8"))
        assert cfg["nozzle_temperature"] == ["230", "260"]
        assert "nozzle_temperature" in cfg["different_settings_to_system"][1]
        assert "machine_end_gcode" in cfg["different_settings_to_system"][-1]
        f1 = json.loads(z.read("Metadata/filament_settings_1.config").decode("utf-8"))
        f2 = json.loads(z.read("Metadata/filament_settings_2.config").decode("utf-8"))
        assert f1["nozzle_temperature"] == ["230"]
        assert f2["nozzle_temperature"] == ["260"]


def test_apply_presets_to_gcode_no_raw_templates_and_preserves_end_gcode(tmp_path: Path) -> None:
    raw = (
        "; EXECUTABLE_BLOCK_START\n"
        "M109 S220\n"
        ";===== extrude cali test =====\nG1 X50 E10 F1200\n;========turn off light========\n"
        "; MACHINE_START_GCODE_END\n"
        "; CHANGE_LAYER\nG1 X10 Y10 E1\n"
        ";========== date: 2026-01-01 ==========\nM400 P100 ; timelapse\n"
        "; MACHINE_END_GCODE_START\n"
        "; note: M18 comes later\n"
        "G92 E0\nG1 E-0.8 F1800\nM620 S255\nM621 S255\nM140 S0\nM18\n"
        "; EXECUTABLE_BLOCK_END\n"
        "; CONFIG_BLOCK_START\n; timelapse_record_flag = 1\n; G39.3\n"
    )
    in_g = tmp_path / "test.gcode"
    out_g = tmp_path / "out.gcode"
    in_g.write_text(raw, encoding="utf-8")

    eng.apply_presets_to_gcode(
        str(in_g),
        str(out_g),
        ["short_prime_line", "disable_timelapse", "anti_ooze_clean_tip", "present_print"],
    )
    out = out_g.read_text(encoding="utf-8")
    # Zero unresolved Bambu template placeholders
    assert "{nozzle_temperature_initial_layer" not in out
    assert "{if print_sequence" not in out
    assert "{min(max_layer_z" not in out
    # MACHINE_END_GCODE preserved after disable_timelapse
    assert "; MACHINE_END_GCODE_START" in out
    # Comment mentioning M18 was NOT split
    assert "; note: M18 comes later\n" in out
    # Analyzer ignores CONFIG_BLOCK_START for timelapse/clump flags
    an = eng.analyze_file(str(out_g))
    assert an["ok"] is True
    assert an["has_timelapse"] is False
    assert an["has_clump_check"] is False


def test_wizard_mute_start_melody_and_heuristic_reload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bs_root = _seed_bambu_env(tmp_path, monkeypatch)
    # Mute start melody even if start_sound is still True
    cfg = wiz.WizardConfig(
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        profile_name="Silent Flush Test",
        start_sound=True,
        start_melody="Cisza (Mute)",
        flush_amount="25 mm (Poop Saver)",
        nozzle_wipe=False,
        prime_line="none",
        end_bed_mode="warm_55",
        post_fan_cool_90s=True,
    )
    built = wiz.build_wizard_gcodes(cfg)
    assert "M1006" not in built["machine_start_gcode"]
    # post_fan_cool_90s should suppress contradictory warm_55
    assert "M140 S55" not in built["machine_end_gcode"]

    # Heuristic reload without @WIZARD_STATE_B64 comment must detect flush 25mm, nozzle_wipe=False, prime_line="none"
    prof_p = bs_root / "user" / "123456" / "machine" / "HeuristicTest.json"
    prof_p.write_text(
        json.dumps(
            {
                "name": "HeuristicTest",
                "inherits": "Bambu Lab A1 mini 0.4 nozzle",
                "machine_start_gcode": built["machine_start_gcode"],
                "machine_end_gcode": built["machine_end_gcode"],
            }
        ),
        encoding="utf-8",
    )
    loaded, _ = wiz.load_wizard_config_from_profile(str(prof_p))
    assert loaded.flush_amount == "25 mm (Poop Saver)"
    assert loaded.nozzle_wipe is False
    assert loaded.prime_line == "none"
    assert loaded.start_melody == "Cisza (Mute)"


def test_scale_m1006_volume_preserves_inline_comments() -> None:
    line = "M1006 A50 B10 L100 C50 D10 M100 E50 F10 N100 ; L100 M100 N100 comment"
    scaled = mel.scale_m1006_volume(line, 50)
    cmd, comment = scaled.split(";", 1)
    assert "L50" in cmd and "M50" in cmd and "N50" in cmd
    assert "L100 M100 N100 comment" in comment
