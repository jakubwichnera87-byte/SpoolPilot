"""Regression tests for v8.3.54 — Soft-Torque Auto-Eject (M17 Y0.3 fuse, back-of-bed guard, A1/A1 mini envelope, G28 Y recovery)."""
from __future__ import annotations

import re

A1_MINI_END = """
M140 S0
G1 Z180 F600
G1 X-13 Y180 F3600
;=====printer finish  sound=========
M1006 W
M18 X Y Z
"""

A1_FULL_END = """
M140 S0
G1 Z256 F600
G1 X-48 Y180 F3600
;=====printer finish  sound=========
M1006 W
M18 X Y Z
"""


def test_soft_torque_auto_eject_a1_mini_guards_and_order():
    """Verify A1 mini Auto-Eject enforces <=135mm back clearance, M17 Y0.3 fuse, Z+20 lift FIRST, M17 R, and G28 Y."""
    from backend.gcode_studio.engine import _apply_auto_eject

    out, _ = _apply_auto_eject(A1_MINI_END, is_raw_gcode=False, base_printer="Bambu Lab A1 mini 0.4 nozzle")
    assert "(first_layer_print_min[1] + first_layer_print_size[1]) <= 135.0" in out
    assert "max_layer_z < 120.0" in out
    assert 'print_sequence != "by object"' in out
    assert "first_layer_center_no_wipe_tower[0]" in out
    assert "M17 S" in out
    assert "M17 Y0.3" in out
    assert "G1 Z4 F600" in out
    assert "G1 Y5 F1200" in out
    assert "G1 Z{min(max_layer_z + 20.0, 180.0)} F1200" in out
    assert "M17 R" in out
    assert "G28 Y" in out
    assert "G1 Z40" not in out
    assert not re.search(r"^\s*M190\s+R", out, flags=re.M)

    # Strict safety sequence order: M17 Y0.3 -> G1 Z4 -> G1 Y5 -> Z+20 lift FIRST -> M17 R -> G28 Y -> park X-13
    p_m17y = out.index("\nM17 Y0.3")
    p_z4 = out.index("\nG1 Z4 F600")
    p_y5 = out.index("\nG1 Y5 F1200")
    p_zup = out.index("\nG1 Z{min(max_layer_z + 20.0, 180.0)} F1200")
    p_m17r = out.index("\nM17 R")
    p_g28y = out.index("\nG28 Y")
    assert p_m17y < p_z4 < p_y5 < p_zup < p_m17r < p_g28y


def test_soft_torque_auto_eject_a1_full_256mm_uses_211mm_back_guard_and_x48():
    """Verify Bambu Lab A1 (256mm) uses Y241 align, <=211mm back guard, Z256 ceiling, and X-48 park."""
    from backend.gcode_studio.engine import _apply_auto_eject

    out, _ = _apply_auto_eject(A1_FULL_END, is_raw_gcode=False, base_printer="Bambu Lab A1 0.4 nozzle")
    assert "(first_layer_print_min[1] + first_layer_print_size[1]) <= 211.0" in out
    assert "Y241 F6000" in out
    assert "G1 Z{min(max_layer_z + 20.0, 256.0)} F1200" in out
    assert "G1 X-48 Y250 F6000" in out
    assert "G1 Z180" not in out


def test_wizard_auto_eject_skips_duplicate_cooldown_when_wait_bed_cool_enabled(monkeypatch):
    """Verify combining Active Post-Print Cooling + Auto-Eject does NOT insert a duplicate 7-min G4 S420 wait."""
    from backend.gcode_studio import wizard_engine
    from backend.gcode_studio.wizard_engine import WizardConfig, build_wizard_gcodes

    monkeypatch.setattr(
        wizard_engine,
        "load_printer_templates",
        lambda _bp: {
            "setting_id": "GM020",
            "machine_start_gcode": "G28\nM109 S220\n",
            "machine_end_gcode": A1_MINI_END,
            "time_lapse_gcode": "",
        },
    )

    cfg = WizardConfig(
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        wait_bed_cool=True,
        wait_bed_cool_temp="39",
        auto_eject=True,
    )
    eg = build_wizard_gcodes(cfg)["machine_end_gcode"]
    assert "M17 Y0.3" in eg
    assert "G28 Y" in eg
    assert "G4 S420" not in eg  # skipped duplicate 7-min wait because wait_bed_cool already cools!
