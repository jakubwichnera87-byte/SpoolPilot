"""Each supervised weighing is committed once, including across a lost response."""
from contextlib import ExitStack
from pathlib import Path
import json
import sqlite3

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.main import app
from tests._cdp_browser import IsolatedSpoolPilotServer
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "tests/fixtures/restock.json").read_text())
CASE = json.loads((ROOT / "tests/fixtures/precision_accounting_v2.json").read_text())["weigh_replay"]


def test_weigh_then_print_offline_and_replay(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        new = dict(kind="spool_create", client_temp_id=-40, op_id="new", spool_data=DATA["spools"][0])
        weigh = dict(kind="spool_weigh", spool_id=-40, ts=CASE["measured_at"], op_id="weigh", gross_weight_g=CASE["gross"])
        job = dict(kind="print_manual", op_id="print", ts=CASE["printed_at"],
                   print_data={"title": "After measurement", "spool_id": -40, "filament_grams": CASE["print_grams"]})
        batch = {"ops": [new, weigh, job]}
        ack = api.post("/api/mobile/sync-ops", json=batch).raise_for_status().json()
        assert ack["applied"] == 3, ack
        assert api.post("/api/mobile/sync-ops", json=batch).json()["skipped_duplicates"] == 3
        sid = ack["id_map"]["-40"]
        with sqlite3.connect(path) as db:
            label, used, stamp, since = db.execute(
                "SELECT label_weight, weight_used, last_weighed_at, grams_used_since_last_weigh FROM spools WHERE id=?", (sid,)
            ).fetchone()
            assert stamp == "2025-03-16 13:03:00" and since == CASE["print_grams"]
            assert round(label - used, 2) == CASE["after_print"]
        url = f"/api/spools/{sid}/weigh"
        assert api.post(url, json={"op_id": "weigh", "gross_weight_g": CASE["gross"]}).json()["deduplicated"]
        wrong = {"expected_weight_used": 1, "gross_weight_g": 380}
        assert api.post(url, json=wrong).status_code == 409
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT weight_used FROM spools WHERE id=?", (sid,)).fetchone()[0] == used


@pytest.mark.parametrize("offline", [True, False])
def test_series_confirms_large_changes_and_retains_filtered_order(offline, tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    with ExitStack() as stack:
        runtime = stack.enter_context(pw.sync_playwright())
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320 if offline else 1300, "height": 720}, offline=offline)
        page.set_default_timeout(7000)
        tid = page.get_by_test_id
        if offline:
            page.add_init_script('''window.NativeBridge = {
                loadState: () => JSON.stringify(''' + json.dumps(DATA) + '''),
                saveStateAsync: s => {window.name=s}, startMqtt: () => {}
            };''')
            page.goto((ROOT / "android/assets/www/index.html").as_uri())
        else:
            srv = stack.enter_context(IsolatedSpoolPilotServer(tmp_path))
            api = stack.enter_context(httpx.Client(base_url=srv.base_url, trust_env=False))
            api.post("/api/backup/import", json=DATA).raise_for_status()
            page.goto(srv.base_url)
        tid("mob-nav-spools" if offline else "nav-spools").click()
        tid("inv-options").click()
        tid("inv-order").select_option("most")
        tid("series-start").click()
        pw.expect(tid("series-current")).to_contain_text("#14")
        tid("series-gross").fill("169.99")
        assert tid("series-save").is_disabled()
        tid("series-gross").fill("770")
        assert tid("series-save").is_disabled()
        tid("series-review").check()
        assert tid("series-save").is_enabled()
        tid("series-gross").fill("765")
        assert tid("series-save").is_disabled()
        tid("series-skip").click()
        pw.expect(tid("series-current")).to_contain_text("#13")
        assert tid("series-gross").input_value() == ""
        tid("series-gross").fill("310,01")
        assert "140,01" in tid("series-preview").inner_text()
        tid("series-save").click()
        pw.expect(tid("series-current")).to_contain_text("#16")
        tid("series-skip").click()
        pw.expect(tid("series-result")).to_contain_text("#13")
        assert "#14" not in tid("series-result").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        tid("series-close").click()
        if offline:
            ops = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops)")
            assert [o["kind"] for o in ops] == ["spool_weigh"]
            assert ops[0]["payload"]["spool_id"] == 13
            rows = page.evaluate("JSON.parse(window.name).spools")
        else:
            rows = api.get("/api/backup/export-json").json()["spools"]
        spool = next(r for r in rows if r["id"] == 13)
        assert round(spool["label_weight"] - spool["weight_used"], 2) == CASE["remaining"]
        browser.close()
