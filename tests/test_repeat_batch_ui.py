"""One shared stock sample and one price basis for PC and both Android modes."""
from contextlib import ExitStack
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from tests._cdp_browser import AndroidStaticServer, IsolatedSpoolPilotServer

ROOT = Path(__file__).resolve().parents[1]
ROLLS = json.loads((ROOT / "tests/fixtures/restock.json").read_text())
BATCH = json.loads((ROOT / "tests/fixtures/repeat_batch.json").read_text())


@pytest.mark.parametrize("mode", ["offline", "paired", "pc"])
def test_repeat_from_current_inventory(tmp_path, mode):
    pw = pytest.importorskip("playwright.sync_api")
    offline = mode == "offline"
    mobile = mode != "pc"
    sample = {**ROLLS, "settings": {**ROLLS["settings"], **BATCH["settings"]}, "prints": BATCH["jobs"]}
    with ExitStack() as stack:
        runtime = stack.enter_context(pw.sync_playwright())
        browser = runtime.chromium.launch()
        stack.callback(browser.close)
        page = browser.new_page(viewport={"width": 320 if mobile else 1280, "height": 720}, offline=offline)
        page.set_default_timeout(10000)
        tid = page.get_by_test_id
        if offline:
            page.add_init_script('localStorage.spoolpilot_v10_snapshot = JSON.stringify(' + json.dumps(sample) + ')')
            page.add_init_script('window.NativeBridge = {saveExportViaSafPicker: (...args) => {window.saved = args}}')
            url = (ROOT / "android/assets/www/index.html").as_uri()
        else:
            srv = stack.enter_context(IsolatedSpoolPilotServer(tmp_path))
            api = stack.enter_context(httpx.Client(base_url=srv.base_url, trust_env=False))
            api.post("/api/backup/import", json=sample).raise_for_status()
            before = api.get("/api/spools").json()
            url = srv.base_url
            if mobile:
                url = stack.enter_context(AndroidStaticServer()).index_url
                key = parse_qs(urlsplit(api.get("/api/mobile/pair-info").json()["pair_url"]).query)["t"][0]
                pairing = {"pcBaseUrl": srv.base_url, "pairToken": key, "connectionMode": "auto"}
                page.add_init_script('localStorage.spoolpilot_v10_pairing = JSON.stringify(' + json.dumps(pairing) + ')')
        page.goto(url)
        tid("mob-nav-history" if mobile else "nav-history").click()
        tid("filter-ready").click()
        tid("history-print-row").get_by_text("Coaster set", exact=False).first.wait_for()
        assert tid("history-print-row").count() == 1
        if offline:
            tid("csv-history").click()
            name, mime, report = page.evaluate("window.saved")
            assert name.startswith("SpoolPilot_history_") and mime == "text/csv"
            assert "Coaster set" in report and "Out of stock" not in report and "#13 / #14" in report
        tid("btn-expand-print").click()
        plan = tid("repeat-plan")
        plan.locator("summary").click()
        assert "3×" in tid("repeat-capacity").inner_text()
        plan.locator("input").first.fill("3")
        assert "13,20 PLN" in tid("batch-total").inner_text()
        assert "4,40 PLN" in tid("batch-summary").inner_text()
        assert "4 h 30 min" in tid("batch-summary").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        plan.locator("input").first.fill("4")
        assert "Brakuje" in plan.inner_text()
        plan.locator("input").first.fill("0")
        assert tid("batch-total").count() == 0
        if offline:
            assert not page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops || '[]').length")
        # Favorites are an independent switch, combinable with status and free text.
        star = tid("print-favorite")
        star.click()
        pw.expect(star).to_have_attribute("aria-pressed", "true")
        tid("filter-favorites").click()
        assert tid("history-print-row").count() == 1
        tid("filter-all").click()
        assert tid("history-print-row").count() == 2
        tid("input-history-search").fill("coaster")
        assert tid("history-print-row").count() == 1
        star.click()
        tid("history-print-row").wait_for(state="detached")
        if offline:
            ops = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops)")
            assert [(op["kind"], op["payload"]["is_favorite"]) for op in ops] == [("print_fav", True), ("print_fav", False)]
        else:
            assert api.get("/api/spools").json() == before


def test_equivalent_rolls_are_only_a_preview():
    pw = pytest.importorskip("playwright.sync_api")
    sample = json.loads((ROOT / "tests/fixtures/substitutions.json").read_text())
    snapshot = {
        "settings": {"language": "pl"},
        "prints": [sample["job"]],
        "spools": [{**sample["base"], **row} for row in sample["rolls"]],
    }
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 690}, offline=True)
        page.add_init_script('localStorage.spoolpilot_v10_snapshot = JSON.stringify(' + json.dumps(snapshot) + ')')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(6500)
        tid = page.get_by_test_id
        tid("mob-nav-history").click()
        tid("filter-ready").click()
        assert not tid("history-print-row").count()
        tid("include-equivalent").check()
        tid("btn-expand-print").click()
        plan = tid("repeat-plan")
        plan.locator("summary").click()
        assert "1×" in tid("repeat-capacity").inner_text()
        assert "#13 → #16" in tid("preview-swaps").inner_text()
        assert "#14 → #15" in tid("preview-swaps").inner_text()
        assert "15,10 PLN" in tid("batch-summary").inner_text()
        tid("use-equivalent").uncheck()
        assert tid("batch-total").count() == 0
        tid("use-equivalent").check()
        plan.locator("input").first.fill("2")
        assert tid("batch-total").count() == 0
        assert tid("preview-swaps").count() == 0
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        assert not page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops || '[]').length")
        original = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_snapshot).prints[0]")
        assert original["slot_breakdown"] == sample["job"]["slot_breakdown"]
        browser.close()
