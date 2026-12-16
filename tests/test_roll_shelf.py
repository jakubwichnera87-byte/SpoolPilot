"""Shelf labels and product codes stay attached to the same physical spool."""
from pathlib import Path
import json

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

ROOT = Path(__file__).resolve().parents[1]
ROLL = json.loads((ROOT / "tests/fixtures/roll_shelf.json").read_text())


def test_roll_storage_survives_sync_and_preview_restore(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        op = dict(kind="spool_create", op_id="make-roll", client_temp_id=-78, spool_data=ROLL)
        move = dict(kind="spool_update", op_id="relocate", spool_id=-78, spool_data={"storage_location": "  Regał B "})
        ack = api.post("/api/mobile/sync-ops", json={"ops": [op, move]}).raise_for_status().json()
        assert ack["applied"] == 2, ack
        sid = ack["id_map"]["-78"]
        saved = api.patch(f"/api/spools/{sid}", json={"notes": "Sprawdzone"}).raise_for_status().json()
        assert saved["storage_location"] == "Regał B" and saved["ean_barcode"] == ROLL["ean_barcode"]
        bundle = api.get("/api/backup/export-json").json()
        assert bundle["spools"][0]["storage_location"] == "Regał B"
        moved = api.patch(f"/api/spools/{sid}", json={"storage_location": " ", "ean_barcode": ""}).json()
        assert not moved["storage_location"] and not moved["ean_barcode"]
        preview = api.post("/api/backup/preview-json", json={"bundle": bundle}).raise_for_status().json()
        api.post("/api/backup/apply-json", json={"bundle": bundle, "revision": preview["revision"]}).raise_for_status()
        row, = api.get("/api/mobile/bundle").json()["spools"]
        assert row["storage_location"] == "Regał B" and row["ean_barcode"] == ROLL["ean_barcode"]
        assert row["notes"] == "Sprawdzone"
        assert api.patch(f"/api/spools/{sid}", json={"storage_location": "a" * 121}).status_code == 422


def test_scan_and_group_by_shelf_offline():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 700}, offline=True)
        other = {**ROLL, "id": 13, "weight_used": 0, "remaining_g": 750, "storage_location": "", "ean_barcode": "", "notes": ""}
        bundle = {"spools": [other], "prints": [], "settings": {"language": "pl"}}
        page.add_init_script('''window.NativeBridge = {
            loadState: () => window.name || JSON.stringify(''' + json.dumps(bundle) + '''),
            saveStateAsync: s => {window.name=s}, startMqtt: () => {}
        };''')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(7000)
        tid = page.get_by_test_id
        tid("mob-nav-spools").click()
        tid("btn-add-spool").click()
        tid("roll-location").fill(ROLL["storage_location"])
        tid("roll-barcode").fill(ROLL["ean_barcode"])
        tid("roll-notes").fill(ROLL["notes"])
        tid("roll-save").click()
        pw.expect(tid("inventory-roll")).to_have_count(2)
        page.reload()
        tid("mob-nav-spools").click()
        for value in [ROLL["ean_barcode"], ROLL["storage_location"].lower(), ROLL["notes"]]:
            tid("roll-search").fill(value)
            pw.expect(tid("inventory-roll")).to_have_count(1)
            assert ROLL["storage_location"] in tid("inventory-roll").inner_text()
        tid("roll-search").fill("")
        tid("shelf-name").click()
        pw.expect(tid("inventory-roll")).to_have_count(1)
        tid("roll-edit").click()
        assert tid("roll-barcode").input_value() == ROLL["ean_barcode"]
        tid("roll-location").fill("Regał C")
        tid("roll-save").click()
        pw.expect(tid("inventory-roll")).to_have_count(0)
        tid("inv-reset").click()
        tid("inv-options").click()
        tid("inv-location").select_option(label="Regał C")
        assert tid("inventory-roll").count() == 1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        queue = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops)")
        assert [o["kind"] for o in queue] == ["spool_create", "spool_update"]
        assert queue[1]["payload"]["spool_data"] == {"storage_location": "Regał C"}
        browser.close()
