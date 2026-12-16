"""Service history remains isolated by printer and each completion is recorded once."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "tests/fixtures/service_history.json").read_text())


def test_maintenance_receipts_and_printer_selection(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        with sqlite3.connect(path) as db:
            for n in [8, 12]:
                db.execute("INSERT INTO printers(id,name,model,serial_number,is_active,print_hours_offset) VALUES (?,?,?,?,?,?)",
                           (n, f"Workshop {n}", "A1", f"PR{n}", int(n == 8), 72.5))
            db.execute("INSERT INTO maintenance_items(id,name,printer_id,interval_hours) VALUES (31,'Prowadnice',8,50)")
        stamp = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=5)
        op = dict(kind="maint_done", maint_id=31, printer_serial="PR8", op_id="log-1",
                  ts=stamp.isoformat(), notes="Kontrola rolek", maint_data={"current_hours": 62.5})
        def send(**patch):
            return api.post("/api/mobile/sync-ops", json={"ops": [{**op, **patch}]}).raise_for_status().json()

        assert send(printer_serial="PR12", op_id="wrong")["rejected_op_ids"] == ["wrong"]
        assert send(printer_serial="unknown", op_id="absent")["unapplied_op_ids"] == ["absent"]
        assert send()["applied"] == 1
        assert send()["skipped_duplicates"] == 1
        assert send(op_id="older", ts=(stamp - timedelta(days=1)).isoformat(), maint_data={"current_hours": 57})["applied"] == 1
        data = api.get("/api/maintenance?printer_id=8").json()
        entry = next(i for i in data["items"] if i["id"] == 31)
        assert entry["hours_since"] == 10 and entry["pct_worn"] == 20
        assert data["logs"][0]["performed_at"] == stamp.strftime("%Y-%m-%d %H:%M:%S")
        assert data["logs"][0]["hours_at_maintenance"] == 62.5
        assert api.get("/api/maintenance?printer_id=12").json()["logs"] == []
        assert len(api.get("/api/mobile/bundle").json()["maintenance_logs"]) == 2
        for dup in (False, True):
            ack = api.post("/api/maintenance/31/perform", json={"op_id": "pc-r1", "notes": "Check"}).json()
            assert bool(ack.get("deduplicated")) == dup
        assert len(api.get("/api/backup/export-json").json()["maintenance_logs"]) == 3


def test_phone_service_journal_survives_reload():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 700}, offline=True)
        page.add_init_script('''window.NativeBridge = {
            loadState: () => window.name || JSON.stringify(''' + json.dumps(DATA) + '''),
            saveStateAsync: s => {window.name=s}, startMqtt: () => {}
        };''')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(7000)
        tid = page.get_by_test_id
        for attempt in range(2):
            tid("mob-nav-history").click()
            tid("history-sub-service").click()
            assert tid("service-card").count() == 2
            assert "Other machine" not in tid("screen-history").inner_text()
            assert "Kontrola rolek" in tid("service-history").inner_text()
            if not attempt:
                assert "85%" in tid("screen-history").inner_text()
                tid("service-card").filter(has_text="Prowadnice").get_by_test_id("service-done").click()
                tid("service-note").fill("Wymiana")
                tid("confirm-service").click()
                pw.expect(tid("service-entry")).to_have_count(2)
                op = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops).at(-1)")
                assert op["kind"] == "maint_done" and op["payload"]["printer_serial"] == "030000000000001"
                page.reload()
        tid("service-search").fill("wymiana")
        assert tid("service-entry").count() == 1
        tid("service-add").click()
        tid("service-name").fill(DATA["new_task"]["name"])
        tid("service-description").fill(DATA["new_task"]["description"])
        tid("service-hours").fill("25.5")
        tid("service-save").click()
        created = tid("service-card").filter(has_text=DATA["new_task"]["name"])
        created.get_by_test_id("service-edit").click()
        tid("service-hours").fill("12")
        tid("service-save").click()
        created.get_by_test_id("service-done").click()
        tid("confirm-service").click()
        pw.expect(tid("confirm-service")).to_have_count(0)
        ops = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops).slice(-3)")
        assert [o["kind"] for o in ops] == ["maint_add", "maint_patch", "maint_done"]
        assert ops[1]["payload"]["maint_op_id"] == ops[0]["id"] == ops[2]["payload"]["maint_op_id"]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        browser.close()


def test_offline_service_add_patch_complete_restart(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    owner = {"printer_serial": "PR12", "printer_id": 8}
    ops = [
        dict(**owner, kind="maint_add", op_id="new", maint_data={**DATA["new_task"], "current_hours": 62.5}),
        dict(**owner, kind="maint_patch", op_id="edit", maint_op_id="new", maint_data={"interval_hours": 12}),
        dict(**owner, kind="maint_done", op_id="done", maint_op_id="new", maint_data={"current_hours": 67}),
    ]
    def send(batch):
        return api.post("/api/mobile/sync-ops", json={"ops": batch}).raise_for_status().json()
    with TestClient(app) as api:
        with sqlite3.connect(path) as db:
            for n in [8, 12]:
                db.execute("INSERT INTO printers(id,name,model,serial_number,is_active,print_hours_offset) VALUES (?,?,?,?,?,?)",
                           (n, f"Workshop {n}", "A1", f"PR{n}", int(n == 8), 72.5))
        assert send(ops[1:])["unapplied_op_ids"] == ["edit", "done"]
        assert send(ops)["applied"] == 3
    with TestClient(app) as api:
        assert send(ops)["skipped_duplicates"] == 3
        records = api.get("/api/maintenance?printer_id=12").json()
        item, = [i for i in records["items"] if i["name"] == DATA["new_task"]["name"]]
        assert item["interval_hours"] == 12 and item["hours_since"] == 5.5
        assert len(records["logs"]) == 1 and records["logs"][0]["maintenance_item_id"] == item["id"]
        assert send([{**ops[1], "printer_serial": "PR8", "op_id": "wrong"}])["rejected_op_ids"] == ["wrong"]
        api.delete(f"/api/maintenance/{item['id']}").raise_for_status()
        assert send([{**ops[2], "op_id": "gone"}])["skipped_stale"] == 1
