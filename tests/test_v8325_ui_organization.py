"""Regression tests for SpoolPilot v8.3.25 PC & Android UI organization (zero features removed)."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PC_HTML = REPO_ROOT / "frontend" / "index.html"
PC_CSS = REPO_ROOT / "frontend" / "styles.css"
PC_JS = REPO_ROOT / "frontend" / "app.js"
PC_I18N = REPO_ROOT / "frontend" / "i18n.js"
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"


def test_pc_sidebar_rail_and_single_row_topbar_preserve_all_nav_and_tools():
    html = PC_HTML.read_text(encoding="utf-8")
    css = PC_CSS.read_text(encoding="utf-8")

    assert 'id="sidebar-rail"' in html
    assert 'class="workspace-col"' in html
    assert 'class="topbar-printer-cluster"' in html
    for tab in ("dashboard", "spools", "prints", "studio", "models", "rpg", "maintenance", "settings"):
        assert f'data-tab="{tab}"' in html
    for el_id in (
        "sel-active-printer",
        "pill-printer",
        "btn-quick-sync",
        "sel-lang",
        "topbar-tools-menu",
        "btn-open-notifs",
    ):
        assert f'id="{el_id}"' in html
    assert ".sidebar-rail {" in css
    assert "var(--muted)" not in css
    assert "var(--elev," not in css


def test_pc_megapages_have_subtabs_and_controllers():
    html = PC_HTML.read_text(encoding="utf-8")
    js = PC_JS.read_text(encoding="utf-8")
    i18n = PC_I18N.read_text(encoding="utf-8")

    # Models sub-tabs (search, picks, radar — RPG separated into dedicated #tab-rpg!)
    assert 'id="models-subtabs"' in html
    for sub in ("search", "picks", "radar"):
        assert f'id="models-pane-{sub}"' in html
    assert 'id="tab-rpg"' in html
    assert "window.setPcModelsSub =" in js

    # Studio sub-tabs (preserve studio-cheatsheets-card and SD card)
    assert 'id="studio-subtabs"' in html
    for sub in ("library", "slicers", "cheatsheets", "sdcard"):
        assert f'id="studio-pane-{sub}"' in html
    assert 'id="studio-cheatsheets-card"' in html
    assert 'id="btn-studio-sub-sdcard"' in html
    assert "window.setPcStudioSub =" in js

    # Maintenance / Orders & Service sub-tabs (orders visible by default)
    assert 'id="maint-subtabs"' in html
    assert 'id="maint-pane-orders" class="subtab-pane-stack"' in html
    assert 'id="maint-pane-service" class="subtab-pane-stack hidden"' in html
    assert 'id="maint-pane-analytics" class="subtab-pane-stack hidden"' in html
    assert "window.setPcMaintSub =" in js

    # i18n keys present for both EN and PL
    assert '"models.sub_search"' in i18n
    assert '"studio.sub_library"' in i18n
    assert '"maint.sub_orders"' in i18n
    assert '"nav.grp_explore"' in i18n
    assert '"nav.rpg"' in i18n


def test_pc_dashboard_settings_and_modals_organization():
    html = PC_HTML.read_text(encoding="utf-8")
    js = PC_JS.read_text(encoding="utf-8")

    # Main Dashboard is strictly Workshop Operations — NO RPG, NO search, NO recommendations!
    dash_block = html[html.index('id="tab-dashboard"'):html.index('id="tab-models"')]
    assert 'id="recent-prints-grid"' in dash_block
    assert 'id="dash-recs-card"' not in dash_block
    assert 'id="rpg-hero-card"' not in dash_block

    # Dedicated RPG & Community tab holds both #rpg-hero-card and #dash-recs-card
    rpg_block = html[html.index('id="tab-rpg"'):html.index('id="tab-studio"')]
    assert 'id="rpg-hero-card"' in rpg_block
    assert 'id="dash-recs-card"' in rpg_block
    assert 'id="btn-dash-toggle-all-recs"' in rpg_block
    assert 'id="ai-logs-fold"' in html
    assert "window.toggleDashHeroExpand =" in js

    # Settings: explicit data-settings-cat + split Workshop Rates card
    for cat in ("workshop", "backups", "slicers", "ai", "printers"):
        assert f'data-settings-cat="{cat}"' in html
    assert "set.rates_card_title" in html
    assert "card.dataset.settingsCat" in js

    # Modals: #modal-spool refill checkbox outside 2-col row, #modal-quote results above folded params, #wiz-setup-guide folded
    assert 'id="wiz-setup-guide-fold"' in html
    quote_start = html.index('id="modal-quote"')
    quote_end = html.index('id="modal-similar-models"')
    quote_block = html[quote_start:quote_end]
    assert quote_block.index('id="quote-results-box"') < quote_block.index('id="qt-fil-rate"')


def test_bambu_3d_tips_expanded_to_15_categories_pc_and_android():
    pc_js = PC_JS.read_text(encoding="utf-8")
    mob_html = ANDROID_HTML.read_text(encoding="utf-8")

    pc_cs = pc_js[pc_js.index("function getStudioCheatSheetsData(pl)"):pc_js.index("window.setStudioCsCat")]
    mob_cs = mob_html[mob_html.index("function getMobCheatSheetsData(pl)"):mob_html.index("window.setMobCsCat")]

    expected_cats = (
        "lines",
        "walls",
        "infill",
        "supports",
        "purge",
        "adhesion",
        "speed",
        "seams",
        "calibration",
        "checkboxes",
        "materials",
        "tolerances",
        "mechanics",
        "troubleshoot",
        "shortcuts",
    )
    for cid in expected_cats:
        assert f'id: "{cid}"' in pc_cs, f"Missing PC Bambu 3D Tips category: {cid}"
        assert f'id: "{cid}"' in mob_cs, f"Missing Android Bambu 3D Tips category: {cid}"


def test_android_header_tabbed_settings_grouped_more_and_collapsible_sections():
    html = ANDROID_HTML.read_text(encoding="utf-8")

    # Single-row header with relocated #mob-lang and #btn-mob-tts inside #mob-more-modal
    hdr_block = html[html.index('<div class="hdr">'):html.index('id="mob-update-banner"')]
    assert 'id="net-pill"' in hdr_block
    assert 'id="mob-lang"' not in hdr_block
    assert 'id="btn-mob-tts"' not in hdr_block

    more_block = html[html.index('id="mob-more-modal"'):html.index('id="p-ai"')]
    assert 'id="mob-lang"' in more_block
    assert 'id="btn-mob-tts"' in more_block
    assert "more-sec-lbl" in more_block

    # Mobile Dashboard (#p-live) is pure Printer + AMS Slots — RPG & Next-Print moved to #msub-ch
    live_block = html[html.index('id="p-live"'):html.index('id="p-search"')]
    assert 'id="mob-slots"' in live_block
    assert 'id="mob-live-recs-fold"' not in live_block

    rpg_sub_block = html[html.index('id="msub-ch"'):html.index('id="msub-ideas"')]
    assert 'id="mob-rpg-top-card"' in rpg_sub_block
    assert 'id="mob-live-recs-fold"' in rpg_sub_block

    # Tabbed Settings modal: Fleet & Cloud default active, sticky Save footer, setMobSettingsTab controller
    assert 'id="mob-settings-tabs"' in html
    assert 'data-set-pane="fleet">' in html
    assert 'data-set-pane="backup" class="hidden"' in html
    assert 'class="modal-ftr-sticky"' in html
    assert "function setMobSettingsTab(tab)" in html

    # Discover duplicate search fix & collapsible Studio Cheat Sheets
    assert 'document.getElementById("mob-top-search")?.classList.toggle("hidden", sub === "search");' in html
    assert '<details class="mob-fold-card mob-cs-card"' in html
