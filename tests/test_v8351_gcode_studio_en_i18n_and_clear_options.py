"""Regression tests for v8.3.51 — 100% EN translations & clear Wizard option descriptions (PC + Android)."""
from __future__ import annotations

import json
import re
from pathlib import Path
import pytest

REPO = Path(__file__).resolve().parent.parent
ANDROID_HTML = REPO / "android" / "assets" / "www" / "index.html"
ANDROID_GS_JS = REPO / "android" / "assets" / "www" / "gcode_studio_mobile.js"
ANDROID_OFFLINE_JS = REPO / "android" / "assets" / "www" / "gcode_studio_offline.js"
PC_GS_JS = REPO / "frontend" / "gcode_studio.js"

PL_DIACRITIC_RE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")






def test_android_gcode_studio_en_zero_polish_leaks_and_clear_wizard():
    """Verify Android G-code Studio in EN has 0 Polish diacritics across all 5 sub-tabs and renders clear Wizard descriptions."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
        ctx = browser.new_context(viewport={"width": 412, "height": 915})
        page = ctx.new_page()
        js_errors: list[str] = []
        page.on("pageerror", lambda err: js_errors.append(str(err)))
        page.add_init_script("localStorage.setItem('mob_lang', 'en'); localStorage.setItem('bs_conn_mode', 'standalone');")
        page.goto(f"file://{ANDROID_HTML}", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(450)

        page.evaluate("mobTab('gcode')")
        page.wait_for_selector("#mob-gcode-root .mob-gs-chip", timeout=10000)
        page.wait_for_timeout(250)

        for view in ("presets", "nozzles", "melodies", "wizard", "tools"):
            page.evaluate(f"mobGsSetView('{view}')")
            page.wait_for_timeout(250)
            txt = page.locator("#mob-gcode-root").inner_text()
            bad = PL_DIACRITIC_RE.findall(txt)
            assert not bad, f"EN view '{view}' leaked Polish diacritics {set(bad)} in text sample: {txt[:400]}"
            overflow = page.evaluate("Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
            assert overflow == 0, f"EN view '{view}' overflow: {overflow}px"

            if view == "wizard":
                # Verify human-friendly dropdown option labels & checkbox descriptions
                opt_texts = page.evaluate(
                    "Array.from(document.querySelectorAll('#mob-gcode-root select option')).map(o => o.textContent)"
                )
                assert any("Follow Print Dialog" in t for t in opt_texts), f"Missing clear ABL option in {opt_texts}"
                assert any("Skip Bed Leveling" in t for t in opt_texts), f"Missing clear Skip ABL option in {opt_texts}"
                assert any("Factory long prime line" in t for t in opt_texts), f"Missing clear prime_line option in {opt_texts}"
                chk_descs = page.locator("#mob-gcode-root .mob-gs-chk-desc").count()
                assert chk_descs >= 10, f"Expected >= 10 Wizard checkbox descriptions, got {chk_descs}"

        assert not js_errors, f"EN JS errors: {js_errors}"
        ctx.close()
        browser.close()
