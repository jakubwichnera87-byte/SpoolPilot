"""Exercise manual pairing and QR rotation against an isolated server."""
from urllib.parse import parse_qs, urlsplit

import pytest

from tests._cdp_browser import IsolatedSpoolPilotServer


def test_copy_pairing_token_and_rotate_with_and_without_clipboard(tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    with IsolatedSpoolPilotServer(tmp_path) as server, server.api_client() as api, pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1050, "height": 840})
        page.set_default_timeout(6000)
        page.add_init_script("""Object.defineProperty(navigator, "clipboard", {value: {
          writeText: async v => {
            if (window.deny) throw new Error("clipboard unavailable");
            window.copied = v;
          }
        }})""")
        page.goto(server.base_url)
        tid = page.get_by_test_id
        tid("nav-settings").click()
        tid("btn-copy-pair-link").click()
        link = page.evaluate("window.copied")
        expected = parse_qs(urlsplit(link).query)["t"][0]
        assert expected and expected not in page.locator("body").inner_text()
        tid("btn-copy-pair-token").click()
        assert page.evaluate("window.copied") == expected
        with page.expect_response("**/api/mobile/pair-rotate") as result:
            tid("btn-rotate-pair-qr").click()
        new = parse_qs(urlsplit(result.value.json()["pair_url"]).query)["t"][0]
        assert new and new != expected
        assert api.get("/api/mobile/pair-claim", params={"t": expected}).status_code == 403
        assert api.get("/api/mobile/pair-claim", params={"t": new}).is_success
        page.evaluate("window.deny = true")
        tid("btn-copy-pair-token").click()
        manual = tid("manual-pair-value")
        assert manual.input_value() == new
        manual.click()
        assert manual.evaluate("el => el.selectionStart === 0 && el.selectionEnd === el.value.length")
        page.keyboard.press("Escape")
        manual.wait_for(state="detached")
        assert new not in page.locator("body").inner_text()
        browser.close()
