from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PC_HTML = ROOT / "frontend" / "index.html"
PC_JS = ROOT / "frontend" / "app.js"
MOBILE_HTML = ROOT / "android" / "assets" / "www" / "index.html"




def test_android_global_feature_search_bar():
    mob = MOBILE_HTML.read_text(encoding="utf-8")
    assert 'id="mob-global-feature-search"' in mob
    assert 'id="mob-global-search-results"' in mob
    assert "const MOB_FEATURE_DIRECTORY =" in mob
    assert "window.executeMobFeatureJump =" in mob
    assert "window.renderMobGlobalSearch =" in mob
