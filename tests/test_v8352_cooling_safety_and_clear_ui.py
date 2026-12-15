"""Regression tests for v8.3.52 — 100% collision-proof post-print cooling (A1 / A1 mini / CoreXY / raw G-code) & unified clear cooling UI."""
from __future__ import annotations

import re
from pathlib import Path
import pytest

REPO = Path(__file__).resolve().parent.parent
ANDROID_HTML = REPO / "android" / "assets" / "www" / "index.html"
ANDROID_GS_JS = REPO / "android" / "assets" / "www" / "gcode_studio_mobile.js"
PC_GS_JS = REPO / "frontend" / "gcode_studio.js"

A1_MINI_END_SAMPLE = """
M140 S0
M620 S255
G1 X181 F12000
T255
G1 X-13.0 F3000
M621 S255
M104 S0
{if (max_layer_z + 100.0) < 180}
    G1 Z{max_layer_z + 100.0} F600
{else}
    G1 Z180 F600
{endif}
G90
G1 X-13 Y180 F3600
;=====printer finish  sound=========
M1006 W
M18 X Y Z
"""

A1_FULL_END_SAMPLE = """
M140 S0
M620 S255
G1 X267 F15000
T255
G1 X-48.2 F3000
M621 S255
M104 S0
{if (max_layer_z + 100.0) < 256}
    G1 Z{max_layer_z + 100.0} F600
{else}
    G1 Z256 F600
{endif}
G90
G1 X-48 Y180 F3600
;=====printer finish  sound=========
M1006 W
M18 X Y Z
"""


def test_a1_mini_cooling_collision_guards_and_z_first_ordering():
    """Verify A1 mini overhead sweep guards <= 175mm, lifts Z +15mm FIRST, hovers +10mm, and in {else} lifts Z180 BEFORE X-13."""
    from backend.gcode_studio.engine import _apply_unified_post_cooling

    out, _ = _apply_unified_post_cooling(A1_MINI_END_SAMPLE, wait_bed_temp=39, base_printer="Bambu Lab A1 mini 0.4 nozzle")
    cool_block = out.split("; (Preset) Unified Post-Print Cooling", 1)[1]
    assert '{if max_layer_z <= 175.0 && print_sequence != "by object"}' in cool_block
    assert not re.search(r"^\s*M190\s+R", out, flags=re.M)

    # In the overhead branch: Z+15 lift MUST precede any X/Y move over the bed
    if_part = cool_block.split('{if max_layer_z <= 175.0 && print_sequence != "by object"}', 1)[1].split("{else}", 1)[0]
    pos_z_lift = if_part.index("G1 Z{min(max_layer_z + 15.0, 180.0)}")
    pos_xy_in = if_part.index("first_layer_center_no_wipe_tower[0]")
    pos_z_hover = if_part.index("G1 Z{min(max_layer_z + 10.0, 180.0)}")
    pos_z_out = if_part.index("G1 Z{min(max_layer_z + 80.0, 180.0)}")
    pos_park_x = if_part.index("G1 X-13 F6000")
    assert pos_z_lift < pos_xy_in < pos_z_hover < pos_z_out < pos_park_x

    # In the {else} branch (ceiling-touching >175mm or by-object): Z180 lift MUST precede X-13!
    else_part = cool_block.split("{else}", 1)[1].split("{endif}", 1)[0]
    assert else_part.index("G1 Z180 F1200") < else_part.index("G1 X-13 F6000")


def test_a1_full_size_256mm_never_drives_down_to_z180_or_wrong_x():
    """Verify Bambu Lab A1 (256x256x256) uses 251mm guard, Z256 ceiling, and X-48 park — NEVER Z180 or X-13!"""
    from backend.gcode_studio.engine import _apply_unified_post_cooling, _apply_anti_ooze_clean_tip

    out, _ = _apply_unified_post_cooling(A1_FULL_END_SAMPLE, wait_bed_temp=39, base_printer="Bambu Lab A1 0.4 nozzle")
    cool_block = out.split("; (Preset) Unified Post-Print Cooling", 1)[1]
    assert '{if max_layer_z <= 251.0 && print_sequence != "by object"}' in cool_block
    assert "G1 Z{min(max_layer_z + 15.0, 256.0)}" in cool_block
    assert "G1 Z{min(max_layer_z + 10.0, 256.0)}" in cool_block
    else_part = cool_block.split("{else}", 1)[1].split("{endif}", 1)[0]
    assert "G1 Z256 F1200" in else_part
    assert "G1 Z180" not in else_part
    assert "G1 X-48 F6000" in else_part
    assert else_part.index("G1 Z256 F1200") < else_part.index("G1 X-48 F6000")

    ao, _ = _apply_anti_ooze_clean_tip(A1_FULL_END_SAMPLE)
    assert "G1 Z256 F1200" in ao
    assert "G1 Z180" not in ao
    assert ao.index("G1 Z256 F1200") < ao.index("G1 X-48.2 F3000 ; stay parked off-bed")


def test_raw_gcode_blocks_overhead_flight_on_by_object_or_tall_prints():
    """Verify raw .gcode patching NEVER flies over the bed if print_sequence is by-object or printed Z > max_z - 5."""
    from backend.gcode_studio.engine import _extract_safe_raw_max_z, _apply_unified_post_cooling

    by_obj_gcode = "; max_z_height: 40.0\n; print_sequence = by object\nG90\nG1 Z40.0 F1200\n; MACHINE_END_GCODE_START\nM18\n"
    assert _extract_safe_raw_max_z(by_obj_gcode) is None

    # Misleading header (30mm) vs actual ceiling-touching move (177.4mm) -> must detect 177.4mm and block A1 mini overhead flight!
    tall_gcode = "; max_z_height: 30.0\nG90\nG1 Z177.4 F1200\n; MACHINE_END_GCODE_START\nM18\n"
    true_z = _extract_safe_raw_max_z(tall_gcode)
    assert true_z == pytest.approx(177.4)
    out, _ = _apply_unified_post_cooling(A1_MINI_END_SAMPLE, wait_bed_temp=39, is_raw_gcode=True, raw_max_z=true_z)
    assert "center nozzle" not in out  # stayed parked, did NOT scrape 177.4mm ceiling-touching model!

    # Safe short print (45mm) on A1 mini -> lifts to 60mm FIRST (+15mm), hovers at 55mm (+10mm) directly over center
    short_gcode = "; max_z_height: 45.0\nG90\nG1 Z45.0 F1200\n; MACHINE_END_GCODE_START\nM18\n"
    assert _extract_safe_raw_max_z(short_gcode) == pytest.approx(45.0)
    out_s, _ = _apply_unified_post_cooling(A1_MINI_END_SAMPLE, turbo_fan_sec=90, is_raw_gcode=True, raw_max_z=45.0)
    assert "G1 Z60.00 F1200" in out_s
    assert "G1 Z55.00 F1200" in out_s
    assert out_s.index("G1 Z60.00 F1200") < out_s.index("G1 X90 Y90 F6000") < out_s.index("G1 Z55.00 F1200")


def test_unified_90s_mode_and_no_duplicate_pc_checkbox(monkeypatch):
    """Verify Wizard supports wait_bed_cool_temp='90s', overrides warm bed, and PC UI removed redundant post_fan_cool_90s checkbox."""
    from backend.gcode_studio import wizard_engine
    from backend.gcode_studio.wizard_engine import WizardConfig, build_wizard_gcodes

    monkeypatch.setattr(
        wizard_engine,
        "load_printer_templates",
        lambda _bp: {
            "setting_id": "GM020",
            "machine_start_gcode": "G28\nM109 S220\n",
            "machine_end_gcode": A1_MINI_END_SAMPLE,
            "time_lapse_gcode": "",
        },
    )

    cfg = WizardConfig(
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        wait_bed_cool=True,
        wait_bed_cool_temp="90s",
        wait_bed_cool_sec=0,
        end_bed_mode="warm_55",
    )
    res = build_wizard_gcodes(cfg)
    eg = res["machine_end_gcode"]
    assert "total 90s" in eg
    assert "M140 S55" not in eg
    assert '{if max_layer_z <= 175.0 && print_sequence != "by object"}' in eg

    pc_src = PC_GS_JS.read_text(encoding="utf-8")
    assert 'chk("post_fan_cool_90s"' not in pc_src
    assert '"90s"' in pc_src


def test_android_unified_cooling_ui_dependencies_offline():
    """Verify Android Wizard exposes 90s preset mode, disables mode/sec when unchecked, enables when checked, 0 leaks & 0 overflow."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    pl_re = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for lang in ("pl", "en"):
            ctx = browser.new_context(viewport={"width": 412, "height": 915})
            page = ctx.new_page()
            js_errors: list[str] = []
            page.on("pageerror", lambda err: js_errors.append(str(err)))
            page.add_init_script(f"localStorage.setItem('mob_lang', '{lang}'); localStorage.setItem('bs_conn_mode', 'standalone');")
            page.goto(f"file://{ANDROID_HTML}", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(400)
            page.evaluate("mobTab('gcode')")
            page.wait_for_selector("#mob-gcode-root .mob-gs-chip", timeout=10000)
            page.evaluate("mobGsSetView('wizard')")
            page.wait_for_selector("#mob-wiz-cool-temp", timeout=5000)

            # Initially wait_bed_cool is false -> cooling mode & seconds are disabled
            assert page.locator("#mob-wiz-cool-temp").is_disabled()
            assert page.locator("#mob-wiz-cool-sec").is_disabled()
            assert not page.locator("#mob-wiz-end-bed").is_disabled()

            # Enable Active Post-Print Cooling & pick 90s mode -> mode & sec enabled, end_bed_mode disabled
            page.evaluate("mobGsWizSet('wait_bed_cool', true, true)")
            page.wait_for_timeout(150)
            assert not page.locator("#mob-wiz-cool-temp").is_disabled()
            assert not page.locator("#mob-wiz-cool-sec").is_disabled()
            assert page.locator("#mob-wiz-end-bed").is_disabled()

            page.evaluate("mobGsWizSet('wait_bed_cool_temp', '90s', true)")
            page.evaluate("mobGsWizTab('machine_end_gcode')")
            page.wait_for_timeout(150)
            end_code = page.locator("#mob-wiz-code-ta").input_value()
            assert "G4 S90" in end_code
            assert "max_layer_z <= 175.0" in end_code

            if lang == "en":
                txt = page.locator("#mob-gcode-root").inner_text()
                assert not pl_re.findall(txt), f"Polish leak in EN Wizard: {pl_re.findall(txt)}"

            overflow = page.evaluate("Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
            assert overflow == 0, f"{lang} wizard overflow: {overflow}px"
            assert not js_errors, f"{lang} JS errors: {js_errors}"
            ctx.close()
        browser.close()
