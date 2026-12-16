"""Restock a nonstandard roll from combined stock on a phone and on the server."""
from contextlib import ExitStack
import csv
import io
import json
from pathlib import Path

import httpx
import pytest

from tests._cdp_browser import IsolatedSpoolPilotServer

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = json.loads((ROOT / "tests/fixtures/restock.json").read_text())


def test_phone_build_mixed_order_and_search_notes():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width":320,"height":700}, offline=True)
        bundle = {**SAMPLE, "shopping_items": [{"id":9, "brand":"Lab", "color_name":"Blue", "material":"PETG", "qty":1}]}
        page.add_init_script('''window.NativeBridge = {
            loadState: () => JSON.stringify(''' + json.dumps(bundle) + '''),
            saveStateAsync: s => {window.name=s}, startMqtt: () => {}
        };''')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(7000)
        tid = page.get_by_test_id
        tid("mob-nav-spools").click()
        tid("spools-sub-shopping").click()
        tid("order-add").click()
        tid("order-color").fill("Sunrise")
        tid("order-spool_qty").fill("99")
        assert tid("order-save").is_disabled()
        tid("order-spool_qty").fill("2")
        tid("order-refill_qty").fill("3")
        tid("order-notes").fill("Sklep 24")
        assert "5000 g" in tid("order-total").inner_text().replace("\u00a0","")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        tid("order-save").click()
        tid("order-search").fill("sklep")
        assert tid("shopping-item").count() == 1
        assert "Sunrise" in tid("shopping-item").inner_text()
        saved = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops).at(-1).payload.shop_data")
        assert all(saved[k] == v for k, v in SAMPLE["mixed_order"].items())
        tid("delivery-open").click()
        tid("delivery-spools").fill("3")
        assert tid("delivery-save").is_disabled()
        tid("delivery-spools").fill("1")
        tid("delivery-refills").fill("1")
        assert "2000 g" in tid("delivery-preview").inner_text()
        assert page.get_by_role("dialog").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        tid("delivery-save").click()
        assert "×3" in tid("shopping-item").inner_text()
        ops = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops)")
        assert [o["kind"] for o in ops] == ["shop_add", "spool_create", "spool_create"]
        assert ops[0]["payload"]["shop_data"]["refill_qty"] == 2
        assert [o["payload"]["spool_data"]["is_refill"] for o in ops[1:]] == [False, True]
        browser.close()


@pytest.mark.parametrize("offline", [True, False])
def test_threshold_and_one_click_purchase(tmp_path, offline):
    pw = pytest.importorskip("playwright.sync_api")
    with ExitStack() as stack:
        runtime = stack.enter_context(pw.sync_playwright())
        browser = runtime.chromium.launch()
        stack.callback(browser.close)
        page = browser.new_page(viewport={"width": 320 if offline else 1260, "height": 720}, offline=offline)
        page.set_default_timeout(6500)
        tid = page.get_by_test_id
        if offline:
            # A file: reload may get a fresh localStorage namespace. Simulate the
            # two independent NativeBridge files even if the WebView cache is lost.
            page.add_init_script("""
                localStorage.clear();
                const files = JSON.parse(window.name || "{}");
                function save(key, text) {
                    files[key] = text;
                    window.name = JSON.stringify(files);
                    return true;
                }
                window.NativeBridge = {
                    loadState: () => files.state || JSON.stringify(""" + json.dumps(SAMPLE) + """),
                    saveStateAsync: data => save("state", data),
                    loadPendingOps: () => files.ops || "[]",
                    savePendingOps: data => save("ops", data)
                };
            """)
            page.goto((ROOT / "android/assets/www/index.html").as_uri())
        else:
            srv = stack.enter_context(IsolatedSpoolPilotServer(tmp_path))
            api = stack.enter_context(httpx.Client(base_url=srv.base_url, trust_env=False))
            api.post("/api/backup/import", json=SAMPLE).raise_for_status()
            page.goto(srv.base_url)

        def shopping():
            tid("mob-nav-spools" if offline else "nav-spools").click()
            tid("spools-sub-shopping").click()
            tid("restock").wait_for()

        shopping()
        assert "Dune" in tid("restock-item").inner_text()
        assert "Blue" not in tid("restock").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        for value in ("299", "300"):
            tid("edit-thresholds").click()
            page.get_by_label("PLA", exact=True).fill(value)
            tid("save-thresholds").click()
            tid("save-thresholds").wait_for(state="detached")
            tid("restock-item").wait_for(state="visible" if value == "300" else "detached")
        tid("restock-add").click()
        tid("shopping-item").wait_for()
        assert "750 g" in tid("shopping-summary").inner_text()
        if not offline:
            with page.expect_download() as downloading:
                tid("csv-shopping").click()
            download = downloading.value
            assert download.suggested_filename.endswith(".csv")
            data = download.path().read_bytes()
            assert data.startswith(b"\xef\xbb\xbf")
            lines = list(csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"))
            assert len(lines) == 2 and lines[1][-4:] == ["1", "1", "750", "750"]
        assert "Dune" not in tid("restock").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        page.reload()
        shopping()
        if offline:
            page.evaluate("() => { window.writeOps = NativeBridge.savePendingOps; NativeBridge.savePendingOps = () => false; }")
            tid("shopping-to-stock").click()
            assert tid("shopping-item").count() == 1
            assert page.evaluate("JSON.parse(NativeBridge.loadPendingOps()).at(-1).kind") == "shop_add"
            page.evaluate("() => { NativeBridge.savePendingOps = window.writeOps; }")
        tid("shopping-to-stock").click()
        tid("shopping-item").wait_for(state="detached")
        tid("restock-item").wait_for(state="detached")
        if offline:
            saved = page.evaluate("JSON.parse(NativeBridge.loadState())")
            assert saved["settings"]["material_reserves_g"] == {"PLA": 300, "PETG": 0}
            ops = page.evaluate("JSON.parse(NativeBridge.loadPendingOps())")
            assert [o["kind"] for o in ops] == ["settings_patch", "settings_patch", "spool_create"]
        else:
            saved = api.get("/api/backup/export-json").json()
        new = [sp for sp in saved["spools"] if not sp.get("archived") and sp["weight_used"] == 0]
        assert len(new) == 1
        assert new[0]["label_weight"] == new[0]["remaining_g"] == 750
        assert new[0]["core_weight"] == 170 and new[0]["cost_per_kg"] == 68 and new[0]["is_refill"]


def test_inventory_filters_and_active_totals():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 720}, offline=True)
        page.add_init_script('localStorage.spoolpilot_v10_snapshot = JSON.stringify(' + json.dumps(SAMPLE) + ')')
        page.add_init_script('window.NativeBridge = {saveExportViaSafPicker: (...args) => {window.saved = args}}')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(6500)
        tid = page.get_by_test_id
        tid("mob-nav-spools").click()
        summary = tid("stock-summary")
        assert "309 g" in summary.inner_text()
        tid("inv-options").click()
        tid("inv-material").select_option("PLA")
        assert "300 g" in summary.inner_text()
        tid("inv-order").select_option("most")
        assert tid("inventory-roll").first.get_attribute("data-roll-id") == "14"
        tid("inv-min").fill("149,52")
        assert tid("inventory-roll").count() == 1
        assert "150,49 g" in summary.inner_text()
        tid("csv-inventory").click()
        name, mime, content = page.evaluate("window.saved")
        assert name.startswith("SpoolPilot_inventory_") and name.endswith(".csv") and mime == "text/csv"
        lines = list(csv.reader(io.StringIO(content), delimiter=";"))
        assert len(lines) == 2 and lines[1][0] == "14" and "150,49" in lines[1]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        tid("inv-reset").click()
        tid("inv-status").select_option("low")
        assert tid("inventory-roll").count() == 1
        assert "Blue" in tid("inventory-roll").inner_text()
        tid("inv-reset").click()
        assert tid("inventory-roll").count() == 3
        browser.close()
