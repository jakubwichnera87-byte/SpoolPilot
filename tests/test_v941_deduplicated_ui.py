"""Regression tests for v9.4.1 UI deduplication across PC and Android."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
PC_HTML = ROOT / "frontend" / "index.html"
PC_APP = ROOT / "frontend" / "app.js"
PC_GS = ROOT / "frontend" / "gcode_studio.js"
AND_HTML = ROOT / "android" / "assets" / "www" / "index.html"


def test_pc_sidebar_has_no_duplicate_subnav_or_mode_toggle():
    html = PC_HTML.read_text(encoding="utf-8")
    # Subtab pill bars already live on each page; sidebar should not duplicate them.
    assert 'class="nav-sub-group"' not in html
    assert 'class="nav-sub-btn' not in html
    # Interface Mode selector lives once in Settings -> Everyday Essentials.
    assert 'id="btn-pc-ui-mode-toggle"' not in html
    assert 'id="sel-ui-experience-mode"' in html


def test_pc_settings_has_no_duplicate_language_or_visible_theme_picker():
    html = PC_HTML.read_text(encoding="utf-8")
    # Language lives once in the always-visible sidebar footer (#sel-lang).
    assert 'id="sel-settings-lang-quick"' not in html
    assert 'id="sel-lang"' in html
    # Theme picker is visible once in Everyday Essentials (#sel-settings-theme-quick);
    # hidden mirror #sel-ui-theme remains synced for backward-compatible JS/tests.
    assert 'id="sel-settings-theme-quick"' in html
    assert '<select id="sel-ui-theme" class="hidden" aria-hidden="true">' in html


def test_pc_status_pill_and_gcode_studio_clean():
    app_js = PC_APP.read_text(encoding="utf-8")
    # Topbar status pill should show concise modeLabel without repeating printer model next to dropdown.
    assert '$("#pill-printer-text").textContent = modeLabel;' in app_js
    gs_js = PC_GS.read_text(encoding="utf-8")
    # Leftover disabled "Save as Permanent Printer Profile" button removed from Apply dock.
    assert 'onclick="gsSaveAsPrinterProfile()"' not in gs_js


def test_android_spools_history_and_settings_deduplicated():
    html = AND_HTML.read_text(encoding="utf-8")
    # QR scanner already sits in persistent topbar.
    assert 'id="btn-spools-scan-qr"' not in html
    # 14-day chart accordion removed from History (dedicated Stats subtab sits right beside it).
    assert 'id="mob-hist-chart-fold"' not in html
    # Theme picker visible once at top of Settings (#st-ui-theme-quick), hidden mirror kept synced.
    assert 'id="st-ui-theme-quick"' in html
    assert '<select id="st-ui-theme" class="hidden" aria-hidden="true">' in html


def test_android_more_drawer_has_no_duplicate_nav_or_topbar_tiles():
    html = AND_HTML.read_text(encoding="utf-8")
    m = re.search(r'id="mob-more-modal".*?id="more-check-upd-btn".*?</div>', html, re.S)
    assert m, "mob-more-modal block not found"
    more_block = m.group(0)
    # Removed duplicated entries that already live in Bottom Nav, Topbar, or Settings top.
    assert "setMobHistSub('prints')" not in more_block
    assert 'id="more-gcode-lbl"' not in more_block
    assert 'id="more-qr-lbl"' not in more_block
    assert 'id="more-settings-lbl"' not in more_block
    assert 'id="btn-mob-ui-mode-toggle"' not in more_block
    # Unique modules remain accessible.
    for keep_id in (
        'id="more-shop-lbl"',
        'id="more-dryer-lbl"',
        'id="more-maint-lbl"',
        'id="more-stats-lbl"',
        'id="more-cal-lbl"',
        'id="more-backup-lbl"',
        'id="more-guides-lbl"',
        'id="more-picks-lbl"',
        'id="mob-lang"',
    ):
        assert keep_id in more_block, f"Missing expected More Drawer control: {keep_id}"
