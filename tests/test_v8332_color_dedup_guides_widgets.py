"""Regression tests for SpoolPilot v8.3.32:
1. Colour / spool stats deduplication & #000000 canonicalization (PC backend + Android computeMobStats).
2. 32 Bambu Studio / OrcaSlicer Guides on PC and Android (EN + PL), including all 11 new categories.
3. Upgraded Android Home Screen Widgets (4 layouts, 6 custom drawables, View IDs & XML integrity).
4. Print History _enrich_breakdown_entry hex-tag cleanup ("PETG (#000000)" -> "PETG Basic Black").
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from fastapi.testclient import TestClient

from backend import db as db_mod
from backend import main as m

REPO_ROOT = Path(__file__).resolve().parent.parent
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"
PC_APP_JS = REPO_ROOT / "frontend" / "app.js"
ANDROID_RES = REPO_ROOT / "android" / "res"
ANDROID_SRC = REPO_ROOT / "android" / "src" / "app" / "bambuspool"

EXPECTED_NEW_GUIDES = [
    "build_plates",
    "painting_ams",
    "modifiers_mesh",
    "threads_fasteners",
    "lithophane_hueforge",
    "clear_glass",
    "cooling_chambers",
    "drying_storage",
    "orca_vs_bambu",
    "batch_farm",
    "error_codes",
]


def _extract_mob_stats_js() -> str:
    txt = ANDROID_HTML.read_text(encoding="utf-8")
    match = re.search(r"// <mob-stats>[^\n]*\n([\s\S]*?)// </mob-stats>", txt)
    assert match, "Missing // <mob-stats> ... // </mob-stats> block in android index.html"
    return match.group(1)


def _run_mob_stats(prints: list, spools: list, period_days: int = 0) -> dict:
    src = _extract_mob_stats_js()
    script = (
        src
        + "\nconst res = computeMobStats("
        + json.dumps(prints)
        + ", "
        + json.dumps(spools)
        + ", "
        + json.dumps(period_days)
        + ", Date.now());\nconsole.log(JSON.stringify(res));\n"
    )
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


def test_color_dedup_user_screenshot_scenario_pc_and_android(tmp_path, monkeypatch):
    """Exact user screenshot scenario: fragmented PLA/PETG/#000000 rows collapse cleanly into 3 canonical rows."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))

    with TestClient(m.app) as client:
        db_file = db_mod.get_db_path()
        # Seed spools matching user's workshop
        r1 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PETG", "subtype": "Basic",
            "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 285,
        })
        r2 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 263,
        })
        r3 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Matte",
            "color_name": "Ivory White", "rgba": "FFFFF6FF", "label_weight": 1000, "weight_used": 217,
        })
        assert r1.status_code == 200 and r2.status_code == 200 and r3.status_code == 200
        sp_petg_blk = r1.json()["id"]
        sp_pla_blk = r2.json()["id"]
        sp_pla_ivory = r3.json()["id"]

        # Seed fragmented print history matching user's Android screenshot
        rows = [
            ("Print A", 865.0, "PLA", "#FFFFFF", None),
            ("Print B", 656.0, "PETG", "#000000", None),
            ("Print C", 392.0, "PETG", "#000000", json.dumps([{"filament_type": "PETG", "filament_label": "PETG (#000000)", "color": "#000000", "grams": 392.0}])),
            ("Print D", 303.0, "PLA", "#000000", json.dumps([{"filament_type": "PLA", "filament_label": "PLA (#000000)", "color": "#000000", "grams": 303.0}])),
            ("Print E", 285.0, "PETG", "#000000", json.dumps([{"spool_id": sp_petg_blk, "filament_type": "PETG", "color": "#000000", "grams": 285.0}])),
            ("Print F", 263.0, "PLA", "#000000", json.dumps([{"spool_id": sp_pla_blk, "filament_type": "PLA", "color": "#000000", "grams": 263.0}])),
            ("Print G", 249.0, "PLA", "#000000", None),
            ("Print H", 217.0, "PLA", "#FFFFF6", json.dumps([{"spool_id": sp_pla_ivory, "filament_type": "PLA", "color": "#FFFFF6", "grams": 217.0}])),
            ("Print I", 120.0, "PLA", "#D4AF37", json.dumps([{"filament_type": "PLA", "filament_label": "PLA Silk Gold", "color": "#D4AF37", "grams": 120.0}])),
        ]
        conn = sqlite3.connect(db_file)
        for title, g, ft, fc, bd in rows:
            conn.execute(
                """
                INSERT INTO prints (title, status, filament_grams, filament_type, filament_color, slot_breakdown_json, started_at, completed_at)
                VALUES (?, 'completed', ?, ?, ?, ?, datetime('now', '-2 days'), datetime('now', '-2 days'))
                """,
                (title, g, ft, fc, bd),
            )
        conn.commit()
        conn.close()

        # 1. Verify PC /api/analytics by_color deduplication
        an = client.get("/api/analytics?days=0").json()
        by_color = {c["name"]: round(c["grams"], 1) for c in an["by_color"]}
        assert by_color == {
            "PETG Basic Black": 1333.0,       # 656 + 392 + 285
            "PLA Matte Ivory White": 1082.0,  # 865 + 217
            "PLA Basic Black": 815.0,         # 303 + 263 + 249
            "PLA Silk Gold": 120.0,           # named color preserved untouched!
        }, f"Unexpected PC by_color: {by_color}"

        # 2. Verify Print History _enrich_breakdown_entry cleans "PETG (#000000)" -> "PETG Basic Black"
        prints_res = client.get("/api/prints?limit=50").json()["items"]
        print_c = next(p for p in prints_res if p["title"] == "Print C")
        assert print_c["slot_breakdown"][0]["filament_label"] == "PETG Basic Black"
        print_d = next(p for p in prints_res if p["title"] == "Print D")
        assert print_d["slot_breakdown"][0]["filament_label"] == "PLA Basic Black"

        # 3. Verify Android computeMobStats produces the EXACT same deduplicated rows
        bundle = client.get("/api/mobile/bundle?lang=en").json()
        mob = _run_mob_stats(bundle["prints"], bundle["spools"], 0)
        mob_by_color = {c["name"]: round(c["grams"], 1) for c in mob["by_color"]}
        assert mob_by_color == by_color, f"Android vs PC mismatch: {mob_by_color} != {by_color}"


def test_color_dedup_fallback_without_inventory_spools():
    """Even with zero spools in inventory, #000000 / #FFFFFF generic entries default to '<MAT> Basic Black/White'."""
    prints = [
        {"id": 1, "status": "completed", "filament_grams": 200, "filament_type": "PLA", "filament_color": "#000000", "completed_at": "2026-12-01T10:00:00Z"},
        {"id": 2, "status": "completed", "filament_grams": 150, "filament_type": "PLA", "filament_color": "#000000", "completed_at": "2026-12-01T11:00:00Z",
         "slot_breakdown": [{"filament_type": "PLA", "filament_label": "PLA (#000000)", "color": "#000000", "grams": 150}]},
        {"id": 3, "status": "completed", "filament_grams": 180, "filament_type": "PETG", "filament_color": "#000000", "completed_at": "2026-12-01T12:00:00Z",
         "slot_breakdown": [{"filament_type": "PETG", "filament_label": "PETG (#000000)", "color": "#000000", "grams": 180}]},
        {"id": 4, "status": "completed", "filament_grams": 100, "filament_type": "PLA", "filament_color": "#FFFFFF", "completed_at": "2026-12-01T13:00:00Z"},
    ]
    mob = _run_mob_stats(prints, [], 0)
    got = {c["name"]: round(c["grams"], 1) for c in mob["by_color"]}
    assert got == {
        "PLA Basic Black": 350.0,
        "PETG Basic Black": 180.0,
        "PLA Basic White": 100.0,
    }, f"Unexpected fallback buckets: {got}"


def test_studio_guides_expanded_to_32_categories_pc_and_android():
    """Verify PC and Android both expose all 52 bilingual Bambu Studio Guides including all legacy and v8.3.41 categories."""
    pc_js = PC_APP_JS.read_text(encoding="utf-8")
    and_html = ANDROID_HTML.read_text(encoding="utf-8")

    # Extract getStudioCheatSheetsData from PC app.js (plus studio_guides_extra.js) and run in Node for EN and PL
    m_pc = re.search(r"(function getStudioCheatSheetsData\(pl\) \{[\s\S]*?\n\})\n\n(?:function _getSavedStudioGuideIds|window\.setStudioCsCat)", pc_js)
    assert m_pc, "Could not locate getStudioCheatSheetsData in frontend/app.js"
    extra_js_path = (REPO_ROOT / "frontend" / "studio_guides_extra.js").as_posix()
    pc_probe = (
        f"global.window = {{}}; require({json.dumps(extra_js_path)});\n"
        + m_pc.group(1)
        + "\nconsole.log(JSON.stringify({en: getStudioCheatSheetsData(false), pl: getStudioCheatSheetsData(true)}));"
    )
    pc_data = json.loads(subprocess.run(["node"], input=pc_probe, capture_output=True, text=True, check=True).stdout)

    assert len(pc_data["en"]) >= 52
    assert len(pc_data["pl"]) == len(pc_data["en"])
    pc_ids = [s["id"] for s in pc_data["en"]]
    for gid in EXPECTED_NEW_GUIDES:
        assert gid in pc_ids, f"Missing PC guide: {gid}"
    assert sum(len(s["rows"]) for s in pc_data["en"]) >= 400

    # Extract getMobCheatSheetsData + MOB_EXTRA_GUIDES_* from Android index.html and run in Node for EN and PL
    m_and = re.search(r"(function getMobCheatSheetsData\(pl\) \{[\s\S]*?const MOB_EXTRA_GUIDES_EN = \[[\s\S]*?\];)\n\n    let mobCsExpandAll", and_html)
    assert m_and, "Could not locate getMobCheatSheetsData in android/assets/www/index.html"
    and_probe = m_and.group(1) + "\nconsole.log(JSON.stringify({en: getMobCheatSheetsData(false), pl: getMobCheatSheetsData(true)}));"
    and_data = json.loads(subprocess.run(["node"], input=and_probe, capture_output=True, text=True, check=True).stdout)

    assert len(and_data["en"]) == len(pc_data["en"])
    assert len(and_data["pl"]) == len(pc_data["pl"])
    and_ids = [s["id"] for s in and_data["en"]]
    assert and_ids == pc_ids, f"PC and Android guide IDs drifted: {set(pc_ids) ^ set(and_ids)}"
    assert "toggleAllMobGuides" in and_html


def test_android_widgets_xml_drawables_and_java_ids_consistent():
    """Verify all 4 upgraded Android widgets, custom drawables, picker strings, and Java R.id references align."""
    required_drawables = [
        "widget_bg.xml",
        "widget_tile_bg.xml",
        "widget_pill_bg.xml",
        "widget_progress_green.xml",
        "widget_progress_slot.xml",
        "widget_swatch_pill.xml",
    ]
    for dr in required_drawables:
        p = ANDROID_RES / "drawable" / dr
        assert p.is_file(), f"Missing widget drawable: {p}"
        ET.parse(p)

    # Collect all defined @+id/... across the 4 widget layouts
    layout_ids: dict[str, set[str]] = {}
    for lay_name in ("widget_printer.xml", "widget_mini.xml", "widget_slim.xml", "widget_spool_rack.xml"):
        p = ANDROID_RES / "layout" / lay_name
        raw = p.read_text(encoding="utf-8")
        ET.parse(p)
        layout_ids[lay_name] = set(re.findall(r'android:id="@\+id/([A-Za-z0-9_]+)"', raw))

    java_map = {
        "PrinterAppWidget.java": "widget_printer.xml",
        "MiniPrinterWidget.java": "widget_mini.xml",
        "SlimStatusWidget.java": "widget_slim.xml",
        "SpoolRackWidget.java": "widget_spool_rack.xml",
    }
    for jfile, lfile in java_map.items():
        jtxt = (ANDROID_SRC / jfile).read_text(encoding="utf-8")
        refs = set(re.findall(r"R\.id\.([A-Za-z0-9_]+)", jtxt))
        assert refs, f"No R.id references found in {jfile}"
        missing = refs - layout_ids[lfile]
        assert not missing, f"{jfile} references R.id not in {lfile}: {missing}"

    # Verify targetCellWidth/Height & description exist in all 4 widget_info XMLs and strings exist in EN + PL
    en_strings = (ANDROID_RES / "values" / "strings.xml").read_text(encoding="utf-8")
    pl_strings = (ANDROID_RES / "values-pl" / "strings.xml").read_text(encoding="utf-8")
    for info_xml in ("widget_info.xml", "widget_info_mini.xml", "widget_info_slim.xml", "widget_info_spool_rack.xml"):
        txt = (ANDROID_RES / "xml" / info_xml).read_text(encoding="utf-8")
        ET.parse(ANDROID_RES / "xml" / info_xml)
        assert "android:targetCellWidth=" in txt
        assert "android:targetCellHeight=" in txt
        m_desc = re.search(r'android:description="@string/([a-z0-9_]+)"', txt)
        assert m_desc, f"Missing description string in {info_xml}"
        sname = m_desc.group(1)
        assert f'name="{sname}"' in en_strings
        assert f'name="{sname}"' in pl_strings
