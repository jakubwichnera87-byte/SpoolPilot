from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PC_HTML = ROOT / "frontend" / "index.html"
PC_JS = ROOT / "frontend" / "app.js"
MOBILE_HTML = ROOT / "android" / "assets" / "www" / "index.html"


def test_pc_global_feature_search_and_dedicated_print_queue():
    html = PC_HTML.read_text(encoding="utf-8")
    js = PC_JS.read_text(encoding="utf-8")
    assert 'id="pc-global-feature-search"' in html
    assert 'id="pc-global-search-results"' in html
    assert 'id="nav-btn-queue"' in html
    assert 'id="nav-queue-count"' in html
    assert 'id="studio-pane-queue"' in html
    assert 'id="form-pc-queue-quick-add"' in html
    assert "const PC_FEATURE_DIRECTORY =" in js
    assert "window.executePcFeatureJump =" in js
    assert "window.jumpToPcQueue =" in js
    assert "window.submitPcQuickQueueJob =" in js


def test_android_global_feature_search_bar():
    mob = MOBILE_HTML.read_text(encoding="utf-8")
    assert 'id="mob-global-feature-search"' in mob
    assert 'id="mob-global-search-results"' in mob
    assert "const MOB_FEATURE_DIRECTORY =" in mob
    assert "window.executeMobFeatureJump =" in mob
    assert "window.renderMobGlobalSearch =" in mob
