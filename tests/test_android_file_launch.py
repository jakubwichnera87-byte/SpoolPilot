"""Launch the APK's actual static entry point without the development server."""
from pathlib import Path

import pytest


@pytest.mark.parametrize("width", [360, 412])
def test_cold_launch_and_reload_without_network(width):
    playwright = pytest.importorskip("playwright.sync_api")
    entry = Path(__file__).resolve().parents[1] / "android/assets/www/index.html"
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 800}, offline=True)
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(entry.as_uri())
        page.get_by_test_id("screen-dashboard").wait_for()
        page.evaluate("""window.onNativeMqttMessage(JSON.stringify({print: {
          gcode_state: 'RUNNING', mc_percent: 42, subtask_name: 'Offline_Job', layer_num: 4, total_layer_num: 10
        }}))""")
        page.get_by_text("Offline_Job", exact=False).first.wait_for()
        for tab in ("spools", "history", "gcode", "settings", "dashboard"):
            page.get_by_test_id("mob-nav-" + tab).click()
            page.get_by_test_id("gcode-offline-card" if tab == "gcode" else "screen-" + tab).wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), tab
        page.reload()
        page.get_by_test_id("screen-dashboard").wait_for()
        assert not errors
        browser.close()
