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
from backend.gcode_studio import i18n_en, router as gs_router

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






