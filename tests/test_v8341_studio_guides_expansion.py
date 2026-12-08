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
const bolts = window.STUDIO_BOLT_TABLE;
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
  boltKeys: Object.keys(bolts),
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
    assert {"M2", "M2.5", "M3", "M4", "M5", "M6"} <= set(data["boltKeys"])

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


def test_pc_and_android_studio_guides_52_categories_and_calculators_parity():
    pc_html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert '/static/studio_guides_extra.js' in pc_html
    assert 'id="studio-cs-groups"' in pc_html
    assert 'id="studio-cs-calcs"' in pc_html

    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    for token in (
        "window.getExtraStudioCheatSheetsData",
        "window.toggleSaveStudioGuide =",
        "window.copyStudioGuideCard =",
        "window.setStudioCsGroup =",
        "window.toggleStudioGuideCalcs =",
        "window.renderStudioGuideCalcs =",
        "window.updateStudioGuideCalcs =",
    ):
        assert token in pc_js, f"Missing PC Studio Guides token: {token}"

    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    for token in (
        'id="mob-cs-groups"',
        'id="mob-cs-calcs"',
        'id="mob-cs-meta"',
        "const MOB_STUDIO_GUIDE_GROUPS =",
        "const MOB_STUDIO_BOLT_TABLE =",
        "const MOB_EXTRA_GUIDES_PL =",
        "const MOB_EXTRA_GUIDES_EN =",
        "window.toggleSaveMobGuide =",
        "window.copyMobGuide =",
        "window.setMobCsGroup =",
        "window.toggleMobGuideCalcs =",
        "window.renderMobGuideCalcs =",
        "window.updateMobGuideCalcs =",
    ):
        assert token in mob_html, f"Missing Android Studio Guides token: {token}"

    m_en = re.search(r"const MOB_EXTRA_GUIDES_EN = (\[[\s\S]*?\]);", mob_html)
    m_pl = re.search(r"const MOB_EXTRA_GUIDES_PL = (\[[\s\S]*?\]);", mob_html)
    assert m_en and m_pl
    mob_en = json.loads(m_en.group(1))
    mob_pl = json.loads(m_pl.group(1))
    assert len(mob_en) == 21
    assert len(mob_pl) == 21
    assert not re.search(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", json.dumps(mob_en, ensure_ascii=False))
