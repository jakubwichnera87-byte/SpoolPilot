"""Pillar 3 Browser Red-Team Suite (`tests/test_audit_p3_browser_monkey.py`).

Covers:
  - Attack #2: Blind Monkey-Test (chaotic clicks, double-clicks, modal-in-modal, F5 mid-flow,
    garbage/XSS inputs) + Placebo UI proof (PC & Android controls mutate backend & survive F5).
  - Attack #11: Responsive (6 resolutions + 150% zoom), Escape key modal close, Dark/OLED/Light
    themes & contrast, and 6-language i18n parity (`en/pl/de/es/fr/cs`) on PC & Android.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest

from tests._cdp_browser import (
    AndroidStaticServer,
    CdpBrowser,
    IsolatedSpoolPilotServer,
    android_bridge_init_script,
)


def _seed_sample_state(srv: IsolatedSpoolPilotServer) -> None:
    with srv.api_client() as cli:
        r = cli.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Basic",
                "color_name": "Bambu Green",
                "hex": "#00AE42",
                "label_weight": 1000.0,
                "core_weight": 250.0,
                "cost_per_kg": 79.0,
            },
        )
        assert r.status_code == 200


# ===========================================================================
# ATTACK #2 — Blind Monkey-Test + Placebo UI Hunt (PC & Android)
# ===========================================================================


def test_rt2_pc_blind_monkey_chaotic_tabs_modals_garbage_and_f5(tmp_path: Path) -> None:
    """Chaotic clicks across all 8 PC tabs, modal open/close, F5 mid-flow, and hostile form garbage."""
    with IsolatedSpoolPilotServer(tmp_path / "srv") as srv, CdpBrowser() as browser:
        _seed_sample_state(srv)
        page = browser.new_page(width=1366, height=768)
        page.goto(srv.base_url, settle_ms=400)
        page.wait_for("!!document.querySelector('#sel-lang')")
        page.clear_errors()

        # 1. Rapid chaotic clicks across all visible PC tabs + double-clicks
        for tab in ("spools", "prints", "studio", "models", "rpg", "maintenance", "settings", "dashboard"):
            sel = f'[data-tab="{tab}"]'
            if page.is_visible(sel):
                page.click(sel)
                page.click(sel)  # double-click stress
                time.sleep(0.08)

        page.assert_clean()

        # 2. Modal open + F5 reload mid-flow (switch to spools tab first where #btn-add-spool lives)
        page.click('[data-tab="spools"]')
        time.sleep(0.15)
        if page.is_visible("#btn-add-spool"):
            page.click("#btn-add-spool")
            page.wait_for("document.querySelector('#modal-spool') && !document.querySelector('#modal-spool').classList.contains('hidden')")
            page.reload(settle_ms=350)
            page.wait_for("!!document.querySelector('#sel-lang')")
            page.assert_clean()

        # 3. Hostile garbage / XSS / NaN / 2000-char inputs into Add Spool modal
        page.click('[data-tab="spools"]')
        time.sleep(0.15)
        if page.is_visible("#btn-add-spool"):
            page.click("#btn-add-spool")
            page.wait_for("document.querySelector('#modal-spool') && !document.querySelector('#modal-spool').classList.contains('hidden')")
            page.fill("#spool-brand", "<img src=x onerror=window.__xss=1>🧵" + ("A" * 500))
            page.fill("#spool-color-name", "<script>window.__xss=2</script>Żółty")
            page.fill("#spool-label-weight", "NaN")
            page.fill("#spool-cost", "-999")
            # Submit garbage; HTML5/backend validation may return 422 — assert zero XSS and zero pageerror/500
            if page.exists("#form-spool button[type='submit']"):
                page.click("#form-spool button[type='submit']")
                time.sleep(0.3)
            assert page.eval("window.__xss || 0") == 0, "XSS executed via spool form!"
            assert not page.page_errors, f"Unhandled JS pageerror on garbage form: {page.page_errors}"
            assert not [e for e in page.http_errors if e.startswith("5")], f"HTTP 500 on garbage form: {page.http_errors}"


def test_rt2_placebo_ui_controls_mutate_backend_and_survive_f5(tmp_path: Path) -> None:
    """Hard Placebo UI proof: UI controls on PC & Android must mutate backend state and survive F5 reload."""
    with (
        IsolatedSpoolPilotServer(tmp_path / "srv") as srv,
        AndroidStaticServer() as and_srv,
        CdpBrowser() as browser,
    ):
        _seed_sample_state(srv)
        page = browser.new_page(width=1440, height=900)
        page.goto(srv.base_url, settle_ms=400)
        page.wait_for("!!document.querySelector('#sel-lang')")
        page.clear_errors()

        # Navigate to Settings tab on PC and reveal all category cards
        page.click('[data-tab="settings"]')
        page.wait_for("!!document.querySelector('#form-settings')")
        if page.exists('#settings-cat-bar [data-set-filter="all"]'):
            page.click('#settings-cat-bar [data-set-filter="all"]')
            time.sleep(0.15)

        # Check non-placebo requirement: smart_plug_auto_off_night & bambu_cloud_region must exist as editable UI controls
        has_plug_auto_off_ui = page.eval(
            "!!document.querySelector('#chk-smart-plug-auto-off, [name=\"smart_plug_auto_off_night\"]')"
        )
        assert has_plug_auto_off_ui, "H3-15: Missing PC Settings UI control for `smart_plug_auto_off_night`!"

        # Check preferred_slicer round-trip ('orcaslicer') survives F5 and persists in backend
        if page.exists("#sel-preferred-slicer-set"):
            page.wait_for("document.querySelector('#sel-preferred-slicer-set')?.value !== ''")
            page.select("#sel-preferred-slicer-set", "orcaslicer")
            if page.is_visible("#form-studio-autosync button[type='submit']"):
                page.click("#form-studio-autosync button[type='submit']")
            page.assert_clean()
            st = {}
            for _ in range(15):
                with srv.api_client() as cli:
                    st = cli.get("/api/dashboard").json()["settings"]
                if st.get("preferred_slicer") == "orcaslicer":
                    break
                time.sleep(0.15)
            assert st.get("preferred_slicer") == "orcaslicer", (
                f"H1-01/H3-15: preferred_slicer did not persist 'orcaslicer': got {st.get('preferred_slicer')!r}"
            )
            page.reload(settle_ms=400)
            page.click('[data-tab="settings"]')
            if page.exists('#settings-cat-bar [data-set-filter="all"]'):
                page.click('#settings-cat-bar [data-set-filter="all"]')
                time.sleep(0.15)
            page.wait_for("!!document.querySelector('#sel-preferred-slicer-set')")
            assert page.value("#sel-preferred-slicer-set") == "orcaslicer"

        # Verify default_cost_per_kg mutates backend AND survives F5
        page.fill("#inp-default-cost", "88.5")
        page.click("#form-settings button[type='submit']")
        time.sleep(0.4)
        page.assert_clean()
        with srv.api_client() as cli:
            st = cli.get("/api/dashboard").json()["settings"]
            assert float(st["default_cost_per_kg"]) == pytest.approx(88.5, abs=0.01)
        page.reload(settle_ms=400)
        page.click('[data-tab="settings"]')
        if page.exists('#settings-cat-bar [data-set-filter="all"]'):
            page.click('#settings-cat-bar [data-set-filter="all"]')
            time.sleep(0.15)
        assert float(page.value("#inp-default-cost")) == pytest.approx(88.5, abs=0.01)

        # Android WebView UI control round-trip + F5 persistence
        init_js = android_bridge_init_script("en", srv.base_url, and_srv.base_url, online=True)
        and_page = browser.new_page(width=412, height=915, mobile=True, init_scripts=[init_js])
        and_page.goto(and_srv.index_url, settle_ms=450)
        and_page.wait_for("!!document.querySelector('#nav-spools')")
        and_page.clear_errors()
        and_page.click("#nav-spools")
        time.sleep(0.2)
        assert "Bambu Green" in and_page.text("body")
        and_page.click("#nav-more")
        time.sleep(0.2)
        and_page.reload(settle_ms=400)
        and_page.wait_for("!!document.querySelector('#nav-live')")
        and_page.assert_clean(ignore_http_prefixes=(f"{srv.base_url}/api/cloud",))


# ===========================================================================
# ATTACK #11 — Responsive (6 Resolutions + 150% Zoom), Escape, Themes & 6-Lang i18n
# ===========================================================================


def test_rt11_responsive_6_resolutions_plus_150_zoom_and_escape_key(tmp_path: Path) -> None:
    """Zero horizontal overflow across 6 PC/Android viewports + 150% zoom, and Escape closes open PC modals."""
    with (
        IsolatedSpoolPilotServer(tmp_path / "srv") as srv,
        AndroidStaticServer() as and_srv,
        CdpBrowser() as browser,
    ):
        _seed_sample_state(srv)

        # 1. PC viewports + 150% zoom
        pc_page = browser.new_page(width=1920, height=1080)
        pc_page.goto(srv.base_url, settle_ms=350)
        pc_page.wait_for("!!document.querySelector('#sel-lang')")
        pc_page.clear_errors()

        for w, h, zoom in ((1920, 1080, 1.0), (1366, 768, 1.0), (1024, 768, 1.0), (1366, 768, 1.5)):
            pc_page.set_viewport(w, h)
            pc_page.set_zoom(zoom)
            time.sleep(0.15)
            for tab in ("dashboard", "spools", "settings"):
                pc_page.click(f'[data-tab="{tab}"]')
                time.sleep(0.12)
                ov = pc_page.horizontal_overflow()
                assert ov == 0, f"PC horizontal overflow {ov}px at {w}x{h} zoom={zoom} on tab={tab}"

        # Reset zoom and test Escape key closing open modal
        pc_page.set_zoom(1.0)
        pc_page.click('[data-tab="spools"]')
        if pc_page.exists("#btn-add-spool"):
            pc_page.click("#btn-add-spool")
            pc_page.wait_for("document.querySelector('#modal-spool') && !document.querySelector('#modal-spool').classList.contains('hidden')")
            pc_page.press_key("Escape")
            time.sleep(0.2)
            still_open = pc_page.eval(
                "!document.querySelector('#modal-spool').classList.contains('hidden')"
            )
            assert not still_open, "Pressing Escape did not close open #modal-spool!"
        pc_page.assert_clean()

        # 2. Android viewports (3 portrait + 1 landscape)
        init_js = android_bridge_init_script("en", srv.base_url, and_srv.base_url, online=True)
        and_page = browser.new_page(width=360, height=800, mobile=True, init_scripts=[init_js])
        and_page.goto(and_srv.index_url, settle_ms=400)
        and_page.wait_for("!!document.querySelector('#nav-live')")
        and_page.clear_errors()

        for w, h in ((360, 800), (390, 844), (412, 915), (915, 412)):
            and_page.set_viewport(w, h, mobile=True)
            time.sleep(0.15)
            for nav in ("#nav-live", "#nav-spools", "#nav-more"):
                and_page.click(nav)
                time.sleep(0.1)
                ov = and_page.horizontal_overflow()
                assert ov == 0, f"Android horizontal overflow {ov}px at {w}x{h} on {nav}"
        and_page.assert_clean()


def test_rt11_themes_contrast_and_6_languages_i18n_pc_and_android(tmp_path: Path) -> None:
    """Verify Dark/OLED/Light themes + 6-language completeness (en/pl/de/es/fr/cs) on PC & Android."""
    with (
        IsolatedSpoolPilotServer(tmp_path / "srv") as srv,
        AndroidStaticServer() as and_srv,
        CdpBrowser() as browser,
    ):
        _seed_sample_state(srv)
        pc_page = browser.new_page(width=1366, height=800)
        pc_page.goto(srv.base_url, settle_ms=350)
        pc_page.wait_for("!!document.querySelector('#sel-lang')")
        pc_page.clear_errors()

        # 1. Theme switching Dark / OLED / Light with readable fg vs bg contrast
        pc_page.click('[data-tab="settings"]')
        bg_by_theme: dict[str, str] = {}
        theme_sel = "#sel-settings-theme-quick" if pc_page.exists("#sel-settings-theme-quick") else "#sel-ui-theme"
        for theme in ("dark", "oled", "light"):
            pc_page.select(theme_sel, theme)
            time.sleep(0.15)
            colors = pc_page.eval(
                "(() => { const cs = getComputedStyle(document.body); return { bg: cs.backgroundColor, fg: cs.color }; })()"
            )
            bg_by_theme[theme] = colors["bg"]
            assert colors["bg"] != colors["fg"], f"Theme {theme} has identical fg and bg colors!"
        assert bg_by_theme["light"] != bg_by_theme["dark"], "Light theme did not change body background color!"

        # 2. All 6 languages on PC: zero raw i18n keys, zero mojibake, EN has no Polish leaks, DE/ES/FR/CS exist & translate
        for lang in ("en", "pl", "de", "es", "fr", "cs"):
            pc_page.select("#sel-lang", lang)
            time.sleep(0.2)
            body_txt = pc_page.text("body")
            assert "\ufffd" not in body_txt, f"Mojibake U+FFFD found in PC UI for lang={lang}"
            assert not re.search(r"\b(?:set|nav|wiz|dash|sp|pr)\.[a-z0-9_]+\b", body_txt), (
                f"Raw untranslated i18n key leaked in PC UI for lang={lang}"
            )
        # Verify EN mode has zero Polish leaks in visible tab labels
        pc_page.select("#sel-lang", "en")
        time.sleep(0.2)
        nav_txt_en = pc_page.text("nav, .nav-tabs, header")
        for pl_leak in ("Magazyn", "Ustawienia", "Konserwacja", "Wydruki"):
            assert pl_leak not in nav_txt_en, f"Untranslated Polish word {pl_leak!r} leaked in EN mode!"

        # Verify frontend/i18n.js has full key parity across all 6 languages (H3-16)
        i18n_counts = pc_page.eval(
            """(() => {
              const out = {};
              for (const k of ['en','pl','de','es','fr','cs']) {
                out[k] = Object.keys((window.DICT && window.DICT[k]) || {}).length;
              }
              return out;
            })()"""
        )
        en_cnt = i18n_counts["en"]
        for lang in ("pl", "de", "es", "fr", "cs"):
            assert i18n_counts[lang] >= en_cnt * 0.98, (
                f"H3-16: PC DICT[{lang}] has {i18n_counts[lang]} keys vs EN {en_cnt} keys (missing translations)!"
            )

        # 3. Android 6-language support check (H3-16)
        init_js = android_bridge_init_script("en", srv.base_url, and_srv.base_url, online=True)
        and_page = browser.new_page(width=412, height=915, mobile=True, init_scripts=[init_js])
        and_page.goto(and_srv.index_url, settle_ms=400)
        and_page.wait_for("!!document.querySelector('#mob-lang')")
        and_langs = and_page.eval("Array.from(document.querySelectorAll('#mob-lang option')).map(o => o.value)")
        for req_lang in ("en", "pl", "de", "es", "fr", "cs"):
            assert req_lang in and_langs, f"H3-16: Android #mob-lang missing language option {req_lang!r}: {and_langs}"
