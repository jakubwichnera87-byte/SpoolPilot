"""WebView hardware Back and keyboard navigation operate on the foremost dialog."""
from pathlib import Path
import pytest


def test_nested_dialog_back_keeps_underlying_draft_and_returns_focus():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 700}, offline=True)
        page.add_init_script('''window.NativeBridge = {
          loadState: () => JSON.stringify({settings:{language:"pl"},spools:[],prints:[]}),
          saveStateAsync: () => {}, startMqtt: () => {}
        };''')
        page.goto((Path(__file__).resolve().parents[1] / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(6000)
        tid = page.get_by_test_id
        tid("mob-nav-history").click()
        tid("btn-add-manual-print").click()
        dialog = page.get_by_role("dialog")
        pw.expect(dialog).to_be_focused()
        page.keyboard.press("Tab")
        pw.expect(dialog.get_by_role("button", name="Zamknij", exact=True)).to_be_focused()
        page.keyboard.press("Shift+Tab")
        pw.expect(dialog.get_by_role("button", name="Anuluj", exact=True)).to_be_focused()
        tid("manual-title").fill("Próbny uchwyt")
        page.evaluate("window.onNativeBackupRestored(JSON.stringify({spools:[],prints:[]}))")
        pw.expect(dialog).to_have_count(2)
        assert page.evaluate("window.handleAndroidBack()") is True
        pw.expect(dialog).to_have_count(1)
        pw.expect(tid("manual-title")).to_be_focused()
        assert tid("manual-title").input_value() == "Próbny uchwyt"
        page.keyboard.press("Escape")
        pw.expect(dialog).to_have_count(0)
        pw.expect(tid("btn-add-manual-print")).to_be_focused()
        tid("btn-add-manual-print").click()
        assert page.evaluate("window.handleAndroidBack()") is True
        pw.expect(dialog).to_have_count(0)
        pw.expect(tid("screen-history")).to_be_visible()
        assert page.evaluate("window.handleAndroidBack()") is True
        tid("screen-dashboard").wait_for()
        assert page.evaluate("window.handleAndroidBack()") is False
        browser.close()
