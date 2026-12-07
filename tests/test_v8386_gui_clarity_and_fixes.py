"""Regression tests for v8.3.86 GUI Clarity & Readability Overhaul (Windows + Android) & Deep Audit Bugfixes."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_pc_gui_clarity_and_sidebar_overflow_fixes():
    html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    css = (REPO_ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

    # 1. Settings defaults to focused 'printers' category while preserving 'all' pill
    assert 'class="subtab-pill active" data-set-filter="printers"' in html
    assert 'data-set-filter="all"' in html
    assert 'window.setPcSettingsCat(state._settingsCat || "printers")' in js
    assert 'const target = String(cat || "printers");' in js

    # 2. Sidebar never wraps horizontally into a second column when sub-groups expand
    assert "flex-wrap: nowrap !important;" in css
    assert "overflow-x: hidden !important;" in css

    # 3. Duplicate OFFLINE badge hidden & calm slate OFF text in offline state
    assert ".live-status-strip.is-offline #live-state-badge" in css
    assert ".live-status-strip.is-offline .job-pct" in css

    # 4. Synchronous Quote Calculator re-render on language change (zero stale PL/EN leak)
    assert "function renderQuoteResultsBox(res)" in js
    assert "renderQuoteResultsBox(state.lastQuoteResult)" in js


def test_android_gui_clarity_onboarding_and_gcode_pagination_fixes():
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    mob_gs = (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")

    # 1. Collapsible Global Search (reclaims 48px on every pane, zero double search bars)
    assert 'id="btn-top-search"' in mob_html
    assert 'class="mob-gsearch-bar is-collapsed" id="mob-global-search-wrap"' in mob_html
    assert "window.toggleMobGlobalSearch = function" in mob_html

    # 2. Onboarding & live state immediately sync inside renderTabContent("live")
    idx_live_tab = mob_html.find('if (tabName === "live")')
    assert idx_live_tab > 0
    chunk = mob_html[idx_live_tab : idx_live_tab + 1200]
    assert "renderLive();" in chunk

    # 3. Guarded Bridge.startMqtt call prevents TypeError in preview / older bridges
    assert 'typeof Bridge.startMqtt === "function"' in mob_html

    # 4. Sleek 1-row warehouse strip & scannable spool cards with progress bar
    assert "mob-wh-bar" in mob_html
    assert "spool-bar-mini" in mob_html
    assert ".card.mob-live-offline #pr-state" in mob_html

    # 5. Android G-code Studio collapsible Apply fold + preset pagination (cuts 24 screens -> ~3 screens)
    assert 'id="mob-gs-apply-fold"' in mob_gs
    assert "presetLimit: 15" in mob_gs
    assert "window.mobGsShowMorePresets = function" in mob_gs


def test_gcode_studio_install_process_validation_guards():
    import backend.main as main_mod

    with TestClient(main_mod.app) as client:
        r_bad_mode = client.post(
            "/api/gcode-studio/install-process",
            json={"nozzle": "0.4", "mode": "invalid_mode"},
        )
        assert r_bad_mode.status_code == 400

        r_bad_nozzle = client.post(
            "/api/gcode-studio/install-process",
            json={"nozzle": "1.2"},
        )
        assert r_bad_nozzle.status_code == 400

        r_bad_preset = client.post(
            "/api/gcode-studio/install-process",
            json={"preset_ids": ["nonexistent_process_preset_xyz"]},
        )
        assert r_bad_preset.status_code == 400
