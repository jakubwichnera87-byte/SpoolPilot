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
        tid("filter-favorites").click()
        assert rows.count() == int(1 in expected)
        tid("range-clear").click()
        assert rows.count() == 1
        tid("filter-favorites").click()
        assert rows.count() == len(DATA["prints"])
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        browser.close()
