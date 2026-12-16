"""The AMS picker reports assignments on other printers and guards against moving a roll twice."""
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

ROOT = Path(__file__).resolve().parents[1]
ROLL = json.loads((ROOT / "tests/fixtures/roll_shelf.json").read_text())
MOCK = json.loads((ROOT / "tests/fixtures/mqtt_ams_telemetry.json").read_text())["mount_review"]


def test_transfer_requires_current_owner_and_keeps_mounted_holder_in_sync(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        sid = api.post("/api/spools", json=ROLL).raise_for_status().json()["id"]
        with sqlite3.connect(path) as db:
            db.execute("UPDATE printers SET is_active=0")
            for n in [8, 12, 19]:
                db.execute("INSERT INTO printers(id,name,model,serial_number,is_active) VALUES (?,?,?,?,?)",
                           (n, "Garaż" if n == 12 else f"Studio {n}", "A1", f"PR{n}", int(n == 8)))
        dest = dict(ams_id=0, slot_id=0, spool_id=sid)
        assign = "/api/slots/assign"
        api.post(assign, json={**dest, "printer_id":12}).raise_for_status()
        row, = api.get("/api/spools").json()
        assert row["other_mount"]["printer_id"] == 12 and row["other_mount"]["name"] == "Garaż"
        assert api.get("/api/dashboard").json()["spools"][0]["other_mount"] == row["other_mount"]
        assert api.get("/api/mobile/bundle").json()["spools"][0]["other_mount"] == row["other_mount"]
        assert api.post(assign, json={**dest, "printer_id":8, "expected_owner_id":0}).status_code == 412
        api.post(assign, json={**dest, "printer_id":19, "ams_id":255}).raise_for_status()
        assert api.post(assign, json={**dest, "printer_id":8, "expected_owner_id":12}).status_code == 412
        assert api.get("/api/spools").json()[0]["other_mount"]["label"] == "EXT"
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT mounted_spool_id FROM printers WHERE id=19").fetchone()[0] == sid
        move = dict(**dest, kind="slot", printer_serial="PR8", expected_owner_id=19, manual_lock=True)
        for key, owner, outcome in [("wrong", 12, "rejected_op_ids"), ("right", 19, "applied")]:
            payload = {"ops": [{**move, "op_id":key, "expected_owner_id":owner}]}
            ack = api.post("/api/mobile/sync-ops", json=payload).raise_for_status().json()
            assert ack[outcome] == (["wrong"] if key == "wrong" else 1)
        assert not api.get("/api/spools").json()[0].get("other_mount")
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT mounted_spool_id FROM printers WHERE id=19").fetchone()[0] is None
            assert db.execute("SELECT printer_id,spool_id,manual_lock FROM slot_assignments").fetchall() == [(8,sid,1)]


def test_phone_search_shelf_review_cancel_then_mount():
    pw = pytest.importorskip("playwright.sync_api")
    bundle = {
        "settings":{"language":"pl"}, "spools":[
            {**ROLL, "id":13, "other_mount":MOCK["other_mount"], "weight_used":100, "remaining_g":650},
            {**ROLL, "id":14, "storage_location":"", "ean_barcode":"", "weight_used":50, "remaining_g":700},
        ],
        "slots":[{"ams_id":0, "slot_id":0, "title":"A1", "spool":None, "spool_id":None}],
        "printer_config":{"id":8, "name":"Test", "serial_number":"030000000000001", "model":"A1", "is_active":True},
    }
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width":320,"height":700}, offline=True)
        page.add_init_script('''window.NativeBridge = {
            loadState: () => JSON.stringify(''' + json.dumps(bundle) + '''),
            saveStateAsync: s => {window.name=s}, startMqtt: () => {}
        };''')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(7000)
        tid = page.get_by_test_id
        tid("choose-slot").first.click()
        tid("mount-free").check()
        assert tid("mount-roll").count() == 1
        assert "#14" in tid("mount-roll").inner_text()
        tid("mount-free").uncheck()
        tid("mount-search").fill(ROLL["ean_barcode"])
        assert "Garaż" in tid("mount-roll").inner_text()
        page.once("dialog", lambda dialog: dialog.dismiss())
        tid("mount-roll").click()
        assert not page.evaluate("localStorage.spoolpilot_v10_pending_ops")
        tid("mount-search").fill(ROLL["storage_location"])
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        page.once("dialog", lambda dialog: dialog.accept())
        tid("mount-roll").click()
        pw.expect(tid("mount-search")).to_have_count(0)
        op, = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops)")
        assert op["payload"]["expected_owner_id"] == 12 and op["payload"]["spool_id"] == 13
        assert not page.evaluate("JSON.parse(window.name).spools[0].other_mount")
        browser.close()
