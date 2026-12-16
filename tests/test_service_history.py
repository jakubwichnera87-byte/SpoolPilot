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
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        browser.close()
