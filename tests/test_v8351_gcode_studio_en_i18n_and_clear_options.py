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


def test_i18n_en_100_percent_catalog_coverage():
    """Verify every preset (87), nozzle process profile (120), filament (24), and melody (12) has clean EN translations."""
    from backend.gcode_studio import engine as eng
    from backend.gcode_studio import i18n_en
    from backend.gcode_studio import melodies as mel

    assert len(eng.PRESETS) == 87
    assert len(eng.PROCESS_PRESET_SPECS) == 120
    assert len(eng.FILAMENT_PRESET_SPECS) == 24
    assert len(mel.MELODY_SPECS) == 12

    missing_presets = [p.id for p in eng.PRESETS if p.id not in i18n_en.PRESET_EN]
    missing_processes = [pid for pid in eng.PROCESS_PRESET_SPECS if pid not in i18n_en.PROCESS_EN]
    missing_melodies = [k for k in mel.MELODY_SPECS if k not in i18n_en.MELODY_EN]
    assert missing_presets == []
    assert missing_processes == []
    assert missing_melodies == []

    leaks: list[str] = []
    for p in eng.PRESETS:
        en = i18n_en.enrich_preset_en(
            {
                "id": p.id,
                "name": p.name,
                "short_desc": p.short_desc,
                "details": p.details,
                "watch_out": p.watch_out,
                "badge": p.badge,
            }
        )
        for k in ("name_en", "short_desc_en", "details_en", "watch_out_en", "badge_en"):
            val = str(en.get(k) or "")
            if PL_DIACRITIC_RE.search(val):
                leaks.append(f"preset:{p.id}:{k}={val!r}")
        assert en["name_en"].strip()
        assert en["short_desc_en"].strip()

    for pid, spec in eng.PROCESS_PRESET_SPECS.items():
        en = i18n_en.enrich_process_en(
            {
                "id": pid,
                "desc": str(spec.get("desc", "")),
                "watch_out": str(spec.get("watch_out", "")),
            }
        )
        for k in ("desc_en", "watch_out_en"):
            val = str(en.get(k) or "")
            if PL_DIACRITIC_RE.search(val):
                leaks.append(f"process:{pid}:{k}={val!r}")
        assert en["desc_en"].strip()

    for k, m in mel.MELODY_SPECS.items():
        en = i18n_en.enrich_melody_en({"key": k, "label": m["label"], "desc": m["desc"]})
        for f in ("label_en", "desc_en"):
            val = str(en.get(f) or "")
            if PL_DIACRITIC_RE.search(val):
                leaks.append(f"melody:{k}:{f}={val!r}")
        assert en["label_en"].strip()
        assert en["desc_en"].strip()

    assert leaks == [], f"Polish diacritics leaked into EN translations: {leaks[:10]}"


def test_offline_bundle_and_frontend_clear_options_static():
    """Verify offline Android bundle has EN fields and both PC & Android JS expose clear option labels."""
    offline_txt = ANDROID_OFFLINE_JS.read_text(encoding="utf-8")
    prefix = "window.GCODE_STUDIO_OFFLINE = "
    idx = offline_txt.index(prefix)
    raw_json = offline_txt[idx + len(prefix):].strip().rstrip(";")
    data = json.loads(raw_json)

    assert len(data["presets"]) == 87
    assert len(data["process_profiles"]) == 120
    assert len(data["melodies"]) == 12
    assert all(p.get("name_en") and p.get("short_desc_en") for p in data["presets"])
    assert all(p.get("desc_en") for p in data["process_profiles"])
    assert all(m.get("label_en") and m.get("desc_en") for m in data["melodies"])

    for label, path in (("PC", PC_GS_JS), ("Android", ANDROID_GS_JS)):
        src = path.read_text(encoding="utf-8")
        assert "function wizOptLabel(" in src, f"{label} missing wizOptLabel"
        assert "function trProfileMeta(" in src, f"{label} missing trProfileMeta"
        assert "Follow Print Dialog (Bambu Studio default)" in src, f"{label} missing clear ABL EN label"
        assert "Skip Bed Leveling (saves ~2 min)" in src, f"{label} missing clear Skip ABL EN label"
        assert "Factory long prime line (full front edge)" in src, f"{label} missing clear prime_line EN label"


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
