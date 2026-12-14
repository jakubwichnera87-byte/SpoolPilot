"""Regression tests for SpoolPilot v9.3.0 Everyday UI/UX Overhaul (PC & Android)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PC_HTML = ROOT / "frontend" / "index.html"
PC_JS = ROOT / "frontend" / "app.js"
PC_CSS = ROOT / "frontend" / "styles.css"
PC_I18N = ROOT / "frontend" / "i18n.js"
ANDROID_HTML = ROOT / "android" / "assets" / "www" / "index.html"
MANIFEST = ROOT / "android" / "AndroidManifest.xml"


def test_v930_version_parity() -> None:
    from backend.main import app

    assert app.version == "9.5.3"
    assert 'APP_VERSION = "9.5.3"' in (ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert '#define AppVersion "9.5.3"' in (ROOT / "installer.iss").read_text(encoding="utf-8")
    man = MANIFEST.read_text(encoding="utf-8")
    assert 'android:versionName="9.5.3"' in man
    assert 'android:versionCode="204"' in man


def test_v930_pc_dashboard_live_first_compact_kpis_and_clean_copy() -> None:
    html = PC_HTML.read_text(encoding="utf-8")
    i18n = PC_I18N.read_text(encoding="utf-8")
    dash = html[html.index('id="tab-dashboard"') : html.index('id="tab-models"')]

    # Live printer strip & AMS slots MUST appear ABOVE the compact KPI bar
    idx_live = dash.index('id="live-status-strip"')
    idx_ams = dash.index('id="slots-container"')
    idx_kpi = dash.index('class="kpi-grid kpi-compact"')
    idx_recent = dash.index('id="recent-prints-grid"')
    assert idx_live < idx_ams < idx_kpi < idx_recent

    # Cool Bed button stays accessible inside the More Actions menu (not cluttering idle strip)
    more_panel = dash[dash.index('id="live-more-actions-menu"') : dash.index('id="live-action-pills"')]
    assert 'id="btn-cool-bed-now"' in more_panel

    # No stale quote / LAN / Polish-default leaks in PC Dashboard or Print History
    assert "Dostępny filament" not in dash
    assert "calculate pricing for a friend or client" not in dash
    assert "Complete Print History (LAN + Bambu Cloud)" not in html
    assert "Print History (Bambu Cloud &amp; Manual)" in html
    assert '"prints.title": "Print History (Bambu Cloud & Manual)"' in i18n
    assert '"nav.maintenance": "Service & Stats"' in i18n


def test_v930_pc_spools_and_history_table_view_switchers() -> None:
    html = PC_HTML.read_text(encoding="utf-8")
    js = PC_JS.read_text(encoding="utf-8")
    css = PC_CSS.read_text(encoding="utf-8")

    # Spools Cards/Table toggle & compact table renderer
    assert "window.setPcSpoolsViewMode = function" in js
    assert "SPOOLS_VIEW_MODE_KEY" in js
    assert 'id="btn-spools-view-cards"' in js
    assert 'id="btn-spools-view-table"' in js
    assert "pro-data-table spools-data-table" in js

    # Print History Cards/Table toggle & compact table renderer
    assert 'id="btn-prints-view-cards"' in html
    assert 'id="btn-prints-view-table"' in html
    assert "window.setPcPrintsViewMode = function" in js
    assert "pro-data-table prints-data-table" in js

    # Pro table & compact KPI CSS classes present
    assert ".kpi-grid.kpi-compact" in css
    assert ".view-mode-switch" in css
    assert ".pro-data-table" in css


def test_v930_pc_settings_cleaned_headers_and_expert_rpg_card() -> None:
    html = PC_HTML.read_text(encoding="utf-8")
    i18n = PC_I18N.read_text(encoding="utf-8")

    assert "Windows Desktop &amp; Tray (v9.0)" not in html
    assert "Android Companion v8.3" not in html
    assert "Backups, Cloud &amp; CSV Export" not in html
    assert 'class="card ui-expert-only" id="gamification-reorder-card"' in html
    assert '"set.win_title": "Windows Desktop & System Tray"' in i18n
    assert '"set.apk_title": "Android Companion App"' in i18n


def test_v930_android_five_tab_bottom_nav_and_cleaned_dashboard() -> None:
    mob = ANDROID_HTML.read_text(encoding="utf-8")

    # 5 primary bottom nav buttons: Dashboard, Spools, History, G-code, More
    bnav = mob[mob.index('<nav class="bnav">') : mob.index("</nav>")]
    for bid in ("nav-live", "nav-spools", "nav-cfg", "nav-gcode", "nav-more"):
        assert f'id="{bid}"' in bnav
    assert 'id="nav-search"' not in bnav

    # 3D Picks moved to More drawer as expert-only tile
    assert 'id="more-picks-lbl"' in mob
    assert '["live", "spools", "cfg", "gcode"].includes(cleanName)' in mob

    # Cleaned Android Live Dashboard & History strings
    assert "Print History (LAN + Bambu Cloud)" not in mob
    assert "AMS Swap, Bed Alert, Lock Bar" not in mob
    assert "Cool Bed, Bed Alert, Lock Bar" in mob
    assert 'id="btn-mob-cool-now"' in mob


def test_v931_no_cloud_safe_mode_or_bambu_studio_profiles_ui() -> None:
    pc_js = PC_JS.read_text(encoding="utf-8")
    pc_gs = (ROOT / "frontend" / "gcode_studio.js").read_text(encoding="utf-8")
    mob = ANDROID_HTML.read_text(encoding="utf-8")
    mob_gs = (ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")

    # Neither Android nor PC renders Cloud-Safe Mode banners or Full LAN Developer Mode pill labels
    assert "Cloud-Safe Mode Active" not in mob
    assert "Tryb Cloud-Safe aktywny" not in mob
    assert "Cloud-Safe (LED + Read)" not in mob
    assert "Auto LAN (Full MQTT)" not in mob
    assert "mobPcCloudAction('refresh-code')" not in mob

    assert "Cloud-Safe Mode Active" not in pc_js
    assert "Tryb Cloud-Safe aktywny" not in pc_js
    assert "Cloud-Safe (LED + Read)" not in pc_js
    assert "Auto LAN (Full MQTT)" not in pc_js

    # Neither Android nor PC renders the Bambu Studio Profiles / Profile Manager tab or card
    assert "Bambu Studio Profiles" not in mob_gs
    assert "Profile Bambu Studio" not in mob_gs
    assert 'id: "manager"' not in pc_gs
