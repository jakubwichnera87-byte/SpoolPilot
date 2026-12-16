"""History summaries use the local day of completion including daylight-saving changes."""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "tests/fixtures/history_range.json").read_text())


@pytest.mark.parametrize("zone,expected", [("Europe/Warsaw", [1, 2]), ("America/New_York", [2, 3])])
def test_range_on_phone(zone, expected):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 700}, timezone_id=zone, offline=True)
        page.add_init_script('''window.NativeBridge = {
            loadState: () => JSON.stringify(''' + json.dumps(DATA) + '''),
            saveStateAsync: () => {}, startMqtt: () => {},
            saveExportViaSafPicker: (_name, _type, text) => {window.report=text}
        };''')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(7000)
        tid = page.get_by_test_id
        tid("mob-nav-history").click()
        tid("history-range").click()
        tid("range-from").fill("2026-03-29")
        tid("range-to").fill("2026-03-28")
        assert tid("history-print-row").count() == 0
        assert tid("csv-history").is_disabled()
        tid("range-to").fill("2026-03-29")
        tid("range-printer").select_option("8")
        rows = tid("history-print-row")
        assert rows.count() == 2
        tid("csv-history").click()
        report = page.evaluate("window.report")
        for job in DATA["prints"]:
            assert (job["title"] in report) == (job["id"] in expected)
        if zone == "Europe/Warsaw":
            assert "30,03 g" in tid("range-summary").inner_text()
            assert "1,29 PLN" in tid("range-summary").inner_text()
        tid("range-comparison").locator("summary").click()
        assert "2026-03-28" in tid("range-comparison").inner_text()
        if zone == "Europe/Warsaw":
            assert not tid("range-previous").count()
        else:
            assert "30,01 g" in tid("range-previous").inner_text()
            assert "+7,01 g" in tid("range-previous").inner_text()
            assert "PLN" not in tid("range-previous").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        tid("filter-favorites").click()
        assert rows.count() == int(1 in expected)
        if zone == "America/New_York":
            assert "-30,01 g" in tid("range-previous").inner_text()
        tid("range-clear").click()
        assert rows.count() == 1
        tid("filter-favorites").click()
        assert rows.count() == len(DATA["prints"])
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        browser.close()


def test_historical_manual_entry_in_phone_time():
    pw = pytest.importorskip("playwright.sync_api")
    manual = json.loads((ROOT / "tests/fixtures/manual_print.json").read_text())
    bundle = {**DATA, "spools": [{**manual["spool"], "last_weighed_at": manual["historical"]["last_weighed_at"]}]}
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 700}, timezone_id="Europe/Warsaw", offline=True)
        page.add_init_script('''window.NativeBridge = {
            loadState: () => JSON.stringify(''' + json.dumps(bundle) + '''),
            saveStateAsync: () => {}, startMqtt: () => {}
        };''')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(7000)
        tid = page.get_by_test_id
        tid("mob-nav-history").click()
        tid("btn-add-manual-print").click()
        tid("manual-title").fill("Backfill")
        tid("manual-spool").select_option("13")
        tid("manual-printer").select_option("12")
        tid("manual-advanced").locator("summary").click()
        tid("manual-date").fill("2025-03-30T02:30")
        assert tid("save-manual-print").is_disabled()
        tid("manual-date").fill("2025-03-30T00:15")
        assert tid("manual-log-only").is_checked() and tid("manual-history-only").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        tid("save-manual-print").click()
        pw.expect(tid("manual-title")).to_have_count(0)
        payload = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops).at(-1).payload")
        assert payload["printer_serial"] == "030000000000002"
        assert payload["print_data"]["completed_at"] == manual["historical"]["completed_at"].replace("Z", ".000Z")
        assert payload["print_data"]["deduct_spool"] is False
        browser.close()
