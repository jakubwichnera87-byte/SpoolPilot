"""Regression tests for v8.3.56 — Official Bambu Studio comparison specs & in-app UI (PC + Android)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from backend.gcode_studio import engine as eng
from backend.gcode_studio import official_bambu_specs as obs
from scripts.export_gcode_studio_offline import build_offline_payload

REPO_ROOT = Path(__file__).resolve().parent.parent
_PL_DIACRITIC_RE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")


def test_all_24_filaments_and_120_processes_have_official_bambu_comparisons() -> None:
    assert obs.OFFICIAL_BAMBU_SOURCE["repo"] == "bambulab/BambuStudio"
    assert len(obs.OFFICIAL_BAMBU_FILAMENT_SPECS) == 14
    assert len(obs.OFFICIAL_BAMBU_FILAMENT_TDS) == 14
    assert len(obs.OFFICIAL_BAMBU_PROCESS_SPECS) == 29

    payload = build_offline_payload()
    assert payload["official_bambu_source"]["commit"] == obs.OFFICIAL_BAMBU_SOURCE["commit"]
    assert len(payload["filament_profiles"]) == 24
    assert len(payload["process_profiles"]) == 120

    # Verify renewed PETG Basic V3.0 official data is accurate
    petg_basic = next(f for f in payload["filament_profiles"] if f["id"] == "tuned_petg_basic")
    cmp = petg_basic["official_compare"]
    assert cmp["parent_name"] == "Bambu PETG Basic @BBL A1M 0.4 nozzle"
    assert "V3.0" in cmp["tds_version"]
    assert "75 MPa" in cmp["note_pl"] and "75 MPa" in cmp["note_en"]
    rows = {r["key"]: r for r in cmp["rows"]}
    assert rows["nozzle"]["stock"] == "245°C / 245°C"
    assert rows["nozzle"]["tuned"] == "250°C / 245°C"
    assert rows["volumetric"]["stock"] == "13 mm³/s"
    assert rows["volumetric"]["tuned"] == "14 mm³/s"
    assert rows["overhang"]["stock"] == "50% (10%)"
    assert rows["overhang"]["tuned"] == "80% (25%)"
    assert rows["slow_down"]["stock"] == "12s / 10 mm/s"
    assert rows["slow_down"]["tuned"] == "6s / 25 mm/s"
    assert "SuperTack 70°C" in rows["other_plates"]["stock"]
    assert "Cool wył. (0°C)" in rows["other_plates"]["stock"]
    assert "Cool off (0°C)" in rows["other_plates"]["stock_en"]

    # Zero Polish diacritics in any EN comparison strings across all 24 filaments & 120 processes
    for f in payload["filament_profiles"]:
        c = f["official_compare"]
        assert c["rows"] and c["changed_count"] >= 1, f"{f['id']} missing comparison rows"
        for field in ("tds_version_en", "drying_en", "nozzles_en", "ams_en", "note_en"):
            assert not _PL_DIACRITIC_RE.search(c.get(field, "")), f"PL leak in {f['id']}.{field}: {c.get(field)}"
        for r in c["rows"]:
            assert not _PL_DIACRITIC_RE.search(r["label_en"]), f"PL leak in label_en: {r['label_en']}"
            assert not _PL_DIACRITIC_RE.search(r.get("stock_en", r["stock"])), f"PL leak in stock_en: {r}"
            assert not _PL_DIACRITIC_RE.search(r.get("tuned_en", r["tuned"])), f"PL leak in tuned_en: {r}"

    for p in payload["process_profiles"]:
        c = p["official_compare"]
        assert c["parent_name"] in obs.OFFICIAL_BAMBU_PROCESS_SPECS
        assert len(c["rows"]) >= 8
        for r in c["rows"]:
            assert not _PL_DIACRITIC_RE.search(r["label_en"]), f"PL leak in process label_en: {r}"


def test_android_offline_official_comparison_renders_zero_overflow_pl_and_en() -> None:
    pw = pytest.importorskip("playwright.sync_api")

    index_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").resolve()
    with pw.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 412, "height": 915})
            js_errors: list[str] = []
            page.on("pageerror", lambda err: js_errors.append(str(err)))

            page.goto(index_html.as_uri(), wait_until="load")
            page.evaluate("() => { localStorage.setItem('spoolpilot_lang', 'en'); if (typeof applyMobLang === 'function') applyMobLang(); mobTab('gcode'); }")
            page.wait_for_selector("#mob-gcode-root .mob-gs-chip", timeout=10000)

            # Switch to Nozzles & Filaments -> Filaments (24)
            page.evaluate("() => { mobGsSetView('nozzles'); mobGsSetNozzle('filaments'); }")
            page.wait_for_selector("#mob-gs-profs-wrap", timeout=10000)

            # Toggle full 24-filament comparison matrix
            page.evaluate("() => mobGsToggleAllFilCmp()")
            page.wait_for_timeout(200)
            txt_matrix = page.locator("#mob-gs-profs-wrap").inner_text()
            assert "All 24 Filaments vs Official Bambu Studio" in txt_matrix
            assert "PETG Basic V3.0" in txt_matrix
            assert not _PL_DIACRITIC_RE.search(txt_matrix), f"PL diacritic leak in Android EN matrix: {txt_matrix[:200]}"

            # Toggle individual PETG Basic card comparison
            page.evaluate("() => mobGsToggleCmp('tuned_petg_basic')")
            page.wait_for_timeout(200)
            txt_card = page.locator("#mob-gs-profs-wrap").inner_text()
            assert "Bambu PETG Basic @BBL A1M 0.4 nozzle" in txt_card
            assert "245°C / 245°C" in txt_card
            assert "13 mm³/s" in txt_card

            # Verify 0px horizontal overflow on Android 412px viewport
            overflow = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
            assert overflow == 0, f"Android comparison UI caused {overflow}px horizontal overflow!"
            assert not js_errors, f"JS errors: {js_errors}"
        finally:
            browser.close()
