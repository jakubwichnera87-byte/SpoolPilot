from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.main import app
from backend.notifier import evaluate_spool_drying
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

ROOT = Path(__file__).resolve().parents[1]
CHECKS = json.loads((ROOT / "tests/fixtures/drying_checks.json").read_text())


def test_dryer_schedule_presets():
    for row in CHECKS["examples"]:
        result = evaluate_spool_drying({"material": row["material"]}, CHECKS["settings"])
        assert result["recommended_temp_c"] == row["temp"]
        assert result["recommended_hours"] == row["hours"]
        assert result["interval_days"] == row["days"]
        assert result["needs_drying"] == (row["state"] == "due")


def test_offline_snooze_uses_original_time_and_cannot_reopen_expired_reminder(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        sid = api.post("/api/spools", json=dict(material="PETG", color_name="Blue")).json()["id"]
        now = datetime.now(timezone.utc).replace(microsecond=0)
        def sync(name, days, start):
            payload = dict(op_id=name, kind="dry_snooze", spool_id=sid, snooze_days=days, ts=start.isoformat())
            return api.post("/api/mobile/sync-ops", json={"ops": [payload]}).raise_for_status().json()
        def snooze():
            with sqlite3.connect(path) as db:
                return db.execute("SELECT drying_snoozed_until FROM spools WHERE id=?", (sid,)).fetchone()[0]
        assert sync("elapsed", 1, now - timedelta(days=2))["skipped_stale"] == 1
        assert not snooze()
        assert sync("current", 3, now - timedelta(days=2))["applied"] == 1
        assert snooze() == (now + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        assert sync("current", 3, now)["skipped_duplicates"] == 1
        assert snooze() == (now + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")


def test_spool_interval_survives_sync_and_resets_to_material_default(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        spool = api.post("/api/spools", json=dict(material="PETG", color_name="Blue", dry_interval_days=0)).json()
        assert spool["drying"]["status"] == "disabled"
        sid = spool["id"]
        op = dict(kind="spool_update", op_id="reset", spool_id=sid, spool_data={"clear_custom_dry_interval": True})
        assert api.post("/api/mobile/sync-ops", json={"ops": [op]}).json()["applied"] == 1
        fresh = api.get("/api/mobile/bundle").json()["spools"][0]
        assert fresh["dry_interval_days"] is None and fresh["drying"]["interval_days"] == 7
        assert api.patch(f"/api/spools/{sid}", json={"dry_interval_days": 366}).status_code == 422
        edit = dict(kind="spool_update", op_id="older", spool_id=sid, ts="2024-01-01T10:00:00Z",
                    spool_data={"label_weight": 750, "dry_interval_days": 12})
        ack = api.post("/api/mobile/sync-ops", json={"ops": [edit]}).json()
        assert ack["applied"] == 0 and ack["skipped_stale"] == 1
        saved = api.get("/api/mobile/bundle").json()["spools"][0]
        assert saved["dry_interval_days"] == 12 and saved["label_weight"] == spool["label_weight"]


def test_material_preview_and_snooze_on_offline_phone():
    pw = pytest.importorskip("playwright.sync_api")
    sample = json.loads((ROOT / "tests/fixtures/restock.json").read_text())
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 700}, offline=True)
        page.add_init_script('localStorage.spoolpilot_v10_snapshot = JSON.stringify(' + json.dumps(sample) + ')')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        page.set_default_timeout(6000)
        tid = page.get_by_test_id
        tid("mob-nav-spools").click()
        tid("spools-sub-drying").click()
        row = tid("drying-plan-row")
        assert "Blue" in row.inner_text()
        row.click()
        fields = page.get_by_role("dialog").locator('input[type="number"]')
        assert fields.first.input_value() == "65"
        assert fields.last.input_value() == "480"
        tid("snooze-days").select_option("3")
        tid("snooze-button").click()
        assert "Odłożone" in row.inner_text()
        op = page.evaluate("JSON.parse(localStorage.spoolpilot_v10_pending_ops).at(-1)")
        assert op["kind"] == "dry_snooze" and op["payload"]["snooze_days"] == 3
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        browser.close()
