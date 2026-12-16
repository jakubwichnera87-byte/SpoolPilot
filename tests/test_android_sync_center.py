"""Paired WebView, lost acknowledgement, deduplication and user-initiated retry."""
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from tests._cdp_browser import AndroidStaticServer, IsolatedSpoolPilotServer


def test_pending_changes_survive_lost_reply_and_retry(tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    with IsolatedSpoolPilotServer(tmp_path) as server, AndroidStaticServer() as mobile, \
            httpx.Client(base_url=server.base_url, trust_env=False) as api, pw.sync_playwright() as runtime:
        # A successful refresh immediately adopts the host language. Keep it
        # consistent with the phone so a quick dashboard reply cannot race the assertion.
        api.patch("/api/settings", json={"language": "pl"}).raise_for_status()
        key = parse_qs(urlsplit(api.get("/api/mobile/pair-info").json()["pair_url"]).query)["t"][0]
        pairing = {"pcBaseUrl": server.base_url, "pairToken": key, "connectionMode": "auto"}
        spool = {"id": -27, "material": "PLA", "brand": "Workshop", "color_name": "Test Roll",
                 "rgba": "00AE42FF", "label_weight": 750, "weight_used": 0, "remaining_g": 750}
        snapshot = {"settings": {"language": "pl"}, "spools": [spool], "prints": []}
        queue = [{"id": "test-outage", "kind": "spool_create", "ts": "2026-12-01T10:00:00Z",
                  "payload": {"client_temp_id": -27, "spool_data": spool}}]
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 685})
        page.set_default_timeout(6500)
        for k, v in [("pairing", pairing), ("snapshot", snapshot), ("pending_ops", queue)]:
            page.add_init_script(f'localStorage.setItem("spoolpilot_v10_{k}", JSON.stringify({json.dumps(v)}))')
        posts = []

        def intercept(route):
            if route.request.method != "POST":
                route.continue_()
                return
            posts.append(route.request.post_data_json)
            if len(posts) == 1:
                # The server commits the request but its response never reaches the phone.
                result = api.post("/api/mobile/sync-ops", json=posts[0]).raise_for_status().json()
                assert result["applied"] == 1
                route.abort()
            else:
                route.continue_()

        page.route("**/api/mobile/sync-ops", intercept)
        tid = page.get_by_test_id
        page.goto(mobile.index_url)
        tid("screen-dashboard").wait_for()
        tid("mobile-pending-ops-badge").click()
        center = tid("sync-center")
        center.get_by_text("Brak potwierdzenia", exact=False).wait_for()
        assert "Dodanie szpuli" in center.inner_text()
        assert key not in center.inner_text()
        assert page.evaluate("JSON.parse(localStorage.spoolpilot_v10_snapshot).spools[0].id") == -27
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        tid("sync-retry").click()
        tid("sync-receipt").get_by_text("Już obsłużone").wait_for()
        assert tid("sync-receipt").locator("dd").all_text_contents() == ["1"]
        tid("mobile-pending-ops-badge").wait_for(state="detached")
        page.wait_for_function("() => JSON.parse(localStorage.spoolpilot_v10_snapshot).spools[0]?.id > 0")
        assert len(posts) == 2 and posts[0] == posts[1]
        assert page.evaluate("localStorage.spoolpilot_v10_pending_ops") == "[]"
        saved = api.get("/api/backup/export-json").json()
        assert [(sp["brand"], sp["label_weight"]) for sp in saved["spools"]] == [("Workshop", 750)]
        browser.close()


def test_legacy_server_upgrade_keeps_partial_delivery_on_phone(tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    root = Path(__file__).resolve().parents[1]
    sample = json.loads((root / "tests/fixtures/restock.json").read_text())
    old = json.loads((root / "tests/fixtures/phone_storage.json").read_text())["legacy"]
    with IsolatedSpoolPilotServer(tmp_path) as server, AndroidStaticServer() as mobile, \
            httpx.Client(base_url=server.base_url, trust_env=False) as api, pw.sync_playwright() as runtime:
        key = parse_qs(urlsplit(api.get("/api/mobile/pair-info").json()["pair_url"]).query)["t"][0]
        pairing = {"pcBaseUrl": server.base_url, "pairToken": key, "connectionMode": "auto"}
        item = api.post("/api/shopping-list", json=sample["mixed_order"]).raise_for_status().json()
        queue = [{"id": "delivery", "kind": "shop_to_stock", "ts": "2026-03-26T14:00:00Z",
                  "payload": {"shop_item_id": item["id"], "shop_data": sample["delivery"], "stock_temp_ids": [-31, -32]}}]
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 685})
        page.set_default_timeout(6500)
        snapshot = {"settings": {"language": "pl"}, "spools": [], "prints": []}
        for k, v in [("pairing", pairing), ("snapshot", snapshot), ("pending_ops", queue)]:
            page.add_init_script(f'localStorage.setItem("spoolpilot_v10_{k}", JSON.stringify({json.dumps(v)}))')
        page.route("**/api/health", lambda route: route.fulfill(json=old, headers={"access-control-allow-origin": "*"}))
        page.goto(mobile.index_url)
        tid = page.get_by_test_id
        tid("mobile-pending-ops-badge").click()
        tid("sync-upgrade").wait_for()
        assert "10.0.5" in tid("sync-center").inner_text()
        assert page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops)") == queue
        assert api.get("/api/spools").json() == []
        page.unroute("**/api/health")
        tid("sync-retry").click()
        tid("sync-receipt").wait_for()
        assert page.evaluate("localStorage.spoolpilot_v10_pending_ops") == "[]"
        assert len(api.get("/api/spools").json()) == 2
        row, = api.get("/api/shopping-list").json()["items"]
        assert row["qty"] == 3 and row["refill_qty"] == 2
        browser.close()


def test_unreadable_storage_blocks_replace_and_recovers_without_restart():
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "tests/fixtures/phone_storage.json").read_text())
    snapshot = {"settings": {"language": "pl"}, "spools": [], "prints": []}
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 640}, offline=True)
        page.set_default_timeout(7000)
        page.add_init_script('''window.pending = "[";
            window.NativeBridge = {
              loadState: () => JSON.stringify(''' + json.dumps(snapshot) + '''),
              saveStateAsync: () => {}, loadPendingOps: () => window.pending,
              savePendingOps: raw => {window.pending = raw; return true}
            };''')
        tid = page.get_by_test_id
        page.goto((root / "android/assets/www/index.html").as_uri())
        tid("mobile-pending-ops-badge").click()
        tid("queue-unreadable").wait_for()
        for raw in data["damaged"]:
            page.evaluate("raw => window.pending = raw", raw)
            tid("queue-reread").click()
            assert page.evaluate("window.pending") == raw
            assert tid("queue-unreadable").is_visible()
        page.evaluate("raw => window.pending = raw", json.dumps(data["valid"]))
        tid("queue-reread").click()
        tid("sync-operation").wait_for()
        assert page.evaluate("JSON.parse(window.pending)") == data["valid"]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        browser.close()
