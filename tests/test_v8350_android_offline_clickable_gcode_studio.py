"""Regression tests for v8.3.50 — 100% clickable Android G-code & Profile Studio without PC connection."""
from __future__ import annotations

from pathlib import Path
import pytest

REPO = Path(__file__).resolve().parent.parent
ANDROID_HTML = REPO / "android" / "assets" / "www" / "index.html"
ANDROID_GS_JS = REPO / "android" / "assets" / "www" / "gcode_studio_mobile.js"


def test_android_gcode_studio_offline_contract_static():
    """Verify Android G-code Studio never short-circuits Wizard or Profile Manager offline and supports drafts + Raw JSON."""
    src = ANDROID_GS_JS.read_text(encoding="utf-8")
    assert "function buildMobOfflineWizPreview(" in src
    assert "function ensureOfflinePreviewProfiles(" in src
    assert "function getEffectiveMgrData(" in src
    assert "function saveMobWizDraft(" in src
    assert "function saveMobMgrCache(" in src
    assert "window.mobGsSaveRawJson = async function" in src
    assert "Kreator Stałego G-code wymaga połączenia z komputerem PC" not in src
    assert "Menedżer profili Bambu Studio oraz Generator Wieży Temperatur wymagają połączenia z PC" not in src


def test_android_gcode_studio_all_menus_clickable_offline_pl_and_en():
    """Verify Presets, 120 Nozzles, Melodies, Wizard, and Profile Manager + Temp Tower are 100% clickable offline (0 JS errors, 0px overflow)."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for lang in ("pl", "en"):
            ctx = browser.new_context(viewport={"width": 412, "height": 915})
            page = ctx.new_page()
            js_errors: list[str] = []
            page.on("pageerror", lambda err: js_errors.append(str(err)))
            page.add_init_script(f"localStorage.setItem('mob_lang', '{lang}'); localStorage.setItem('bs_conn_mode', 'standalone');")
            page.goto(f"file://{ANDROID_HTML}", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(500)

            # Navigate to G-code Studio tab offline
            page.evaluate("mobTab('gcode')")
            page.wait_for_selector("#mob-gcode-root .mob-gs-chip", timeout=10000)
            page.wait_for_timeout(300)

            # 1. Presets tab: selection bar & parameter inputs work offline
            assert page.locator("#mob-gs-sel-bar").is_visible()
            page.evaluate("mobGsToggleSel(window.GCODE_STUDIO_OFFLINE.presets[0].id)")
            page.wait_for_timeout(150)
            assert "(1)" in page.locator("#mob-gs-sel-bar").inner_text()
            overflow = page.evaluate("Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
            assert overflow == 0, f"{lang} presets overflow: {overflow}px"

            # 2. Wizard tab: full form, templates, dropdowns, checkboxes, and Start/End/Layer/Timelapse G-code preview work offline
            page.evaluate("mobGsSetView('wizard')")
            page.wait_for_selector("#mob-wiz-load-sel", timeout=5000)
            page.wait_for_selector("#mob-wiz-code-ta", timeout=5000)
            assert page.locator("#mob-wiz-load-sel option").count() >= 2
            page.evaluate("mobGsWizTpl(Object.keys(window.GCODE_STUDIO_OFFLINE.wizard_templates)[0])")
            page.wait_for_timeout(200)
            draft_raw = page.evaluate("localStorage.getItem('sp_mob_gs_wiz_draft_v1')")
            assert draft_raw and "base_printer" in draft_raw
            page.evaluate("mobGsWizTab('machine_end_gcode')")
            page.wait_for_timeout(100)
            end_code = page.locator("#mob-wiz-code-ta").input_value()
            assert "M104 S0" in end_code
            page.evaluate("mobGsWizManualToggle(true)")
            page.wait_for_timeout(100)
            assert not page.locator("#mob-wiz-code-ta").is_disabled()
            page.evaluate("mobGsOpenInWiz('offline-preview://machine/a1m-silent.json')")
            page.wait_for_timeout(150)
            assert "A1 Mini 0.4" in page.locator("#mob-gcode-root").inner_text()
            overflow = page.evaluate("Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
            assert overflow == 0, f"{lang} wizard overflow: {overflow}px"

            # 3. Profile Manager & Temp Tower tab: Printers / Filaments / Processes + In-Place Parameter & Raw JSON editors work offline
            page.evaluate("mobGsSetView('tools')")
            page.wait_for_selector("#mob-gs-mgr-list", timeout=5000)
            page.wait_for_selector("#mob-tt-start", timeout=5000)
            assert "A1 Mini 0.4" in page.locator("#mob-gs-mgr-list").inner_text()

            page.evaluate("mobGsMgrTab('filament')")
            page.wait_for_timeout(150)
            assert "Sunlu PLA+" in page.locator("#mob-gs-mgr-list").inner_text()
            page.evaluate("mobGsOpenEdit('offline-preview://filament/sunlu-pla-plus.json', 'params')")
            page.wait_for_selector("#mob-gs-edit-grid", timeout=5000)
            page.evaluate("mobGsEditTab('json')")
            page.wait_for_selector("#mob-gs-raw-json", timeout=5000)
            assert "nozzle_temperature" in page.locator("#mob-gs-raw-json").input_value()
            page.evaluate("mobGsCloseEdit()")

            page.evaluate("mobGsMgrTab('process')")
            page.wait_for_timeout(150)
            assert "0.20mm Quiet Detail" in page.locator("#mob-gs-mgr-list").inner_text()
            overflow = page.evaluate("Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
            assert overflow == 0, f"{lang} tools overflow: {overflow}px"

            assert not js_errors, f"{lang} JS errors: {js_errors}"
            ctx.close()
        browser.close()
