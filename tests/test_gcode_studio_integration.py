"""Comprehensive tests for integrated Bambu G-code & Profile Studio (PC API + Android Offline Bundle).

All filesystem mutations use isolated tmp_path for SPOOLPILOT_DATA_DIR and APPDATA
so real user Bambu Studio profiles and SpoolPilot DB are never touched.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_sample_3mf_bytes(layer_height: str = "0.2", nozzle_temp: str = "220") -> bytes:
    buf = io.BytesIO()
    start_gcode = (
        ";===== start printer sound =========\n"
        "M17\nM400 S1\nM1006 S1\nM1006 A45 B10 L100 C0 D0 M0 E0 F0 N0\nM1006 W\n"
        ";===== homing =========\n"
        "G28\n"
        ";===== bed leveling =========\n"
        "G29.2 S1\n"
        "M190 S60\nM109 S220\n"
        ";===== nozzle load line =========\n"
        "G1 X10 Y10 E5 F1200\n"
    )
    end_gcode = (
        ";===== end =========\n"
        "M400\n"
        ";=====printer finish  sound=========\n"
        "M17\nM400 S1\nM1006 S1\nM1006 A48 B10 L100 C0 D0 M0 E0 F0 N0\nM1006 W\n"
        "M104 S0\nM140 S0\nM18\n"
    )
    plate_gcode = (
        "; HEADER_BLOCK_START\n"
        "; estimated printing time (normal mode) = 45m 0s\n"
        "; filament used [g] = 18.50\n"
        "; total filament used [g] = 18.50\n"
        "; total layer number: 100\n"
        "; HEADER_BLOCK_END\n"
        + start_gcode
        + "\n".join(f"; CHANGE_LAYER\n; Z_HEIGHT: {i * 0.2:.2f}\nG1 X20 Y20 Z{i * 0.2:.2f} E0.5 F1200" for i in range(1, 101))
        + "\n"
        + end_gcode
    )
    proj_cfg = {
        "layer_height": layer_height,
        "nozzle_temperature": [nozzle_temp],
        "sparse_infill_density": "15%",
        "wall_loops": "2",
        "machine_start_gcode": start_gcode,
        "machine_end_gcode": end_gcode,
        "before_layer_change_gcode": ";BEFORE_LAYER_CHANGE\n;[layer_z]\n",
        "timelapse_gcode": ";TIMELAPSE\n",
        "printer_settings_id": "Bambu Lab A1 mini 0.4 nozzle",
    }
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/plate_1.gcode", plate_gcode)
        zf.writestr("Metadata/project_settings.config", json.dumps(proj_cfg))
        zf.writestr("Metadata/slice_info.config", '<config><plate><metadata key="weight" value="18.50"/></plate></config>')
    return buf.getvalue()


def _seed_fake_bambu_appdata(fake_appdata: Path) -> Path:
    sys_m = fake_appdata / "BambuStudio" / "system" / "BBL" / "machine"
    sys_f = fake_appdata / "BambuStudio" / "system" / "BBL" / "filament"
    sys_p = fake_appdata / "BambuStudio" / "system" / "BBL" / "process"
    usr_m = fake_appdata / "BambuStudio" / "user" / "123456" / "machine"
    usr_f = fake_appdata / "BambuStudio" / "user" / "123456" / "filament"
    usr_p = fake_appdata / "BambuStudio" / "user" / "123456" / "process"
    for d in (sys_m, sys_f, sys_p, usr_m, usr_f, usr_p):
        d.mkdir(parents=True, exist_ok=True)

    base_machine = {
        "type": "machine",
        "name": "Bambu Lab A1 mini 0.4 nozzle",
        "setting_id": "GM001",
        "from": "system",
        "instantiation": "true",
        "machine_start_gcode": ";===== start printer sound =========\nM1006 S1\nM1006 A45 B10 L100 C0 D0 M0 E0 F0 N0\nM1006 W\nG28\nG29.2 S1\n",
        "machine_end_gcode": ";=====printer finish  sound=========\nM1006 S1\nM1006 A48 B10 L100 C0 D0 M0 E0 F0 N0\nM1006 W\nM18\n",
        "before_layer_change_gcode": ";BEFORE_LAYER_CHANGE\n",
        "timelapse_gcode": ";TIMELAPSE\n",
    }
    (sys_m / "Bambu Lab A1 mini 0.4 nozzle.json").write_text(json.dumps(base_machine), encoding="utf-8")
    (fake_appdata / "BambuStudio" / "BambuStudio.conf").write_text(
        json.dumps({"app": {"sync_user_preset": False}}), encoding="utf-8"
    )
    return fake_appdata






def test_latest_hardware_safety_guards_present_print_auto_eject_anti_ooze_and_cooldown_sec(tmp_path: Path, monkeypatch):
    """Verify 100% of the latest safety & cooldown upgrades from bambu-gcode-presets are active."""
    fake_appdata = _seed_fake_bambu_appdata(tmp_path / "appdata")
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("APPDATA", str(fake_appdata))

    from backend.gcode_studio.engine import (
        _apply_anti_ooze_clean_tip,
        _apply_auto_eject,
        _apply_present_print,
    )
    from backend.gcode_studio.wizard_engine import WizardConfig, build_wizard_gcodes

    end_sample = "G92 E0\nM620 S255\nT255\nM621 S255\nM104 S0\nM140 S0\nM18\n"

    p_g, _ = _apply_present_print(end_sample)
    assert "G1 X-13 F6000" in p_g and "G1 X-13 Y180 F6000" in p_g

    ej_g, _ = _apply_auto_eject(end_sample, is_raw_gcode=False)
    assert "max_layer_z < 120.0" in ej_g and 'print_sequence != "by object"' in ej_g and "G4 S420" in ej_g

    ao_g, _ = _apply_anti_ooze_clean_tip(end_sample)
    assert "G1 E-3.0 F600" in ao_g and "E-12" not in ao_g and "M109 S140" not in ao_g and "M400 P6000" in ao_g and 'print_sequence == "by object"' in ao_g

    cfg = WizardConfig(wait_bed_cool=True, wait_bed_cool_temp="39", wait_bed_cool_sec=210)
    res = build_wizard_gcodes(cfg)
    eg = res.get("gcodes", res).get("machine_end_gcode", "")
    assert "210" in eg


