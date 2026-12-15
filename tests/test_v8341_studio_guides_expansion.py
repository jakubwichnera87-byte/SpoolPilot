"""Regression tests for SpoolPilot v8.3.41:
- Studio Guides expansion from 32 -> 52 bilingual categories (420+ practical tips) on BOTH PC & Android (100% offline).
- 8 organized topic groups (All, Saved, Slicer, Materials, AMS/Creative, CAD/Mechanics, Hardware/Farm, Calibration/Fixes).
- Guide bookmarking, 1-click copy/share, and 4 interactive offline 3D calculators (Flow Ratio, Volumetric Speed, Nozzle Advisor, Metric Bolts & Heat-Set Inserts).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_extra_studio_guides_js_has_20_bilingual_guides_zero_en_leaks_and_complete_group_coverage():
    script = r"""
const fs = require("fs");
global.window = {};
require("./frontend/studio_guides_extra.js");
const en = window.getExtraStudioCheatSheetsData(false);
const pl = window.getExtraStudioCheatSheetsData(true);
const groups = window.STUDIO_GUIDE_GROUPS;
console.log(JSON.stringify({
  enCount: en.length,
  plCount: pl.length,
  enTips: en.reduce((a, g) => a + g.rows.length, 0),
  plTips: pl.reduce((a, g) => a + g.rows.length, 0),
  enIds: en.map(g => g.id),
  plIds: pl.map(g => g.id),
  enHasDiacritics: /[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]/.test(JSON.stringify(en)),
  groupIds: groups.map(g => g.id),
  groupedGuideIds: groups.flatMap(g => g.ids || []),
}));
"""
    res = subprocess.run(["node", "-e", script], cwd=str(REPO_ROOT), capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)

    assert data["enCount"] == 21
    assert data["plCount"] == 21
    assert data["enTips"] >= 149
    assert data["plTips"] == data["enTips"]
    assert data["enIds"] == data["plIds"]
    assert data["enHasDiacritics"] is False, "Polish diacritic leaked into EN Studio Guides!"
    assert {"all", "saved", "slicer", "materials", "creative", "cad", "hardware", "fixes"} <= set(data["groupIds"])

    # Every one of the 53 PC guide IDs (32 base + 21 extra) must belong to a topic group
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    start = app_js.index("function getStudioCheatSheetsData")
    end = app_js.index("window.setStudioCsGroup")
    base_ids = re.findall(r'id:\s*"([^"]+)"', app_js[start:end])
    assert len(base_ids) == 32
    all_53 = set(base_ids) | set(data["enIds"])
    assert len(all_53) == 53
    grouped = set(data["groupedGuideIds"])
    assert all_53 == grouped, f"Ungrouped or extra guide IDs: diff={all_53 ^ grouped}"


