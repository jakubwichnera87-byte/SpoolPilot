"""Regression tests for SpoolPilot v8.3.34 — healing stuck 'printing' / 'finalizing' prints.

Reproduces and verifies the exact real-world scenario from user's screenshot:
- A print ('Benchy Bambu Pla Basic', 0m, 5.7 g, 0.00 PLN) left in status='printing'
  or 'finalizing' after PC restart / disconnect / crash / 4G Cloud sync.
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend import bambu_cloud as bc_mod
from backend import db as db_mod
from backend import main as m
from backend import printer_hub as ph_mod

REPO_ROOT = Path(__file__).resolve().parent.parent
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"


def test_cloud_sync_heals_stuck_printing_row_even_below_baseline(tmp_path, monkeypatch):
    """Bambu Cloud sync must NOT defer a stuck 'printing' row forever once endTime > 120s ago,
    and must reconcile it in-place even when tid <= cloud_baseline_task_id."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        sp = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 0,
        }).json()
        sp_id = sp["id"]

        db_file = db_mod.get_db_path()
        now_utc = datetime.now(timezone.utc)
        started_dt = now_utc - timedelta(hours=2, minutes=10)
        ended_dt = now_utc - timedelta(hours=1, minutes=55)
        started_sql = started_dt.strftime("%Y-%m-%d %H:%M:%S")

        conn = sqlite3.connect(db_file)
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bambu_cloud_token', 'tok_test')")
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bambu_cloud_region', 'global')")
        # Baseline is ALREADY higher than this stuck task's ID (900050 > 900040)!
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('cloud_baseline_task_id', '900050')")
        cur_p = conn.execute(
            "INSERT INTO printers (name, model, driver_type, ip_address, access_code, serial_number, ams_type, mounted_spool_id, is_active) VALUES ('A1 Test', 'A1', 'bambu', '192.168.1.50', '12345678', 'SN_BENCHY_1', 'none', ?, 1)",
            (sp_id,),
        )
        pr_id = cur_p.lastrowid
        # Seed exact stuck 'printing' row from user screenshot (no cloud_task_id, 0m, 5.7 g, 0 PLN)
        conn.execute(
            """
            INSERT INTO prints (printer_id, title, filename, status, source, subtask_id, filament_grams, cost_pln, duration_seconds, grams_deducted, started_at)
            VALUES (?, 'Benchy Bambu Pla Basic', 'Benchy.3mf', 'printing', 'lan', NULL, 5.7, 0.0, 0, 0, ?)
            """,
            (pr_id, started_sql),
        )
        conn.commit()
        conn.close()

        async def fake_fetch_tasks(token, region, limit=30, offset=0):
            return {
                "hits": [
                    {
                        "id": 900040,
                        "deviceId": "SN_BENCHY_1",
                        "designTitle": "Benchy Bambu Pla Basic",
                        "status": 2,  # Completed in Bambu Cloud!
                        "weight": 12.1,
                        "costTime": 900,
                        "startTime": started_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "endTime": ended_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "amsDetailMapping": [],
                    }
                ]
            }

        monkeypatch.setattr(bc_mod, "fetch_cloud_tasks", fake_fetch_tasks)

        res = asyncio.run(bc_mod.sync_cloud_tasks())
        assert res["ok"] is True

        conn = sqlite3.connect(db_file)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM prints").fetchall()
        sp_used = conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sp_id,)).fetchone()["weight_used"]
        conn.close()

        # Updated IN-PLACE (no duplicate!), status healed to completed, duration & grams filled!
        assert len(rows) == 1
        assert rows[0]["status"] == "completed"
        assert rows[0]["cloud_task_id"] == "900040"
        assert int(rows[0]["duration_seconds"]) == 900
        assert abs(float(rows[0]["filament_grams"]) - 13.84) < 0.2  # 12.1 * 1.02 + 1.5
        assert int(rows[0]["grams_deducted"]) == 1
        assert abs(float(sp_used) - 13.84) < 0.2


def test_cloud_sync_still_defers_brand_new_printing_row_within_grace_window(tmp_path, monkeypatch):
    """A genuinely active/just-finished (<120s) LAN printing row must still defer Cloud sync briefly."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app):
        db_file = db_mod.get_db_path()
        now_utc = datetime.now(timezone.utc)
        started_dt = now_utc - timedelta(minutes=10)
        ended_dt = now_utc - timedelta(seconds=20)

        conn = sqlite3.connect(db_file)
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bambu_cloud_token', 'tok_test')")
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('cloud_baseline_task_id', '900000')")
        cur_p = conn.execute(
            "INSERT INTO printers (name, model, driver_type, ip_address, access_code, serial_number, ams_type, is_active) VALUES ('A1 Live', 'A1', 'bambu', '192.168.1.51', '12345678', 'SN_LIVE_1', 'ams_lite', 1)"
        )
        pr_id = cur_p.lastrowid
        conn.execute(
            """
            INSERT INTO prints (printer_id, title, status, source, subtask_id, filament_grams, grams_deducted, started_at)
            VALUES (?, 'Active Print', 'printing', 'lan', '900099', 10.0, 0, ?)
            """,
            (pr_id, started_dt.strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
        conn.close()

        async def fake_fetch_tasks(token, region, limit=30, offset=0):
            return {
                "hits": [
                    {
                        "id": 900099,
                        "deviceId": "SN_LIVE_1",
                        "designTitle": "Active Print",
                        "status": 2,
                        "weight": 10.0,
                        "costTime": 600,
                        "startTime": started_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "endTime": ended_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }
                ]
            }

        monkeypatch.setattr(bc_mod, "fetch_cloud_tasks", fake_fetch_tasks)
        asyncio.run(bc_mod.sync_cloud_tasks())

        conn = sqlite3.connect(db_file)
        st = conn.execute("SELECT status FROM prints WHERE subtask_id = '900099'").fetchone()[0]
        conn.close()
        assert st == "printing"


def test_printer_hub_reconciles_orphan_printing_row_after_initial_state_seen(tmp_path, monkeypatch):
    """Even when _initial_state_seen is True, terminal state IDLE with no active session must close stale orphans."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app):
        db_file = db_mod.get_db_path()
        old_ts = (datetime.now(timezone.utc) - timedelta(minutes=25)).strftime("%Y-%m-%d %H:%M:%S")
        conn = sqlite3.connect(db_file)
        cur_p = conn.execute(
            "INSERT INTO printers (name, model, driver_type, ip_address, access_code, serial_number, ams_type, is_active) VALUES ('A1 Orphan', 'A1', 'bambu', '192.168.1.52', '12345678', 'SN_ORPH_1', 'ams_lite', 1)"
        )
        pr_id = cur_p.lastrowid
        conn.execute(
            """
            INSERT INTO prints (printer_id, title, status, source, filament_grams, grams_deducted, started_at)
            VALUES (?, 'Orphan Benchy', 'printing', 'lan', 5.7, 0, ?)
            """,
            (pr_id, old_ts),
        )
        conn.commit()
        conn.close()

        hub = ph_mod.PrinterHub()
        hub.state["printer_id"] = pr_id
        hub.state["progress_pct"] = 0
        hub._initial_state_seen = True
        hub._active_session = None
        hub._last_orphan_reconcile_mono = 0.0

        async def _run():
            try:
                await hub._on_gcode_state_update("RUNNING", "IDLE")
            finally:
                await hub.stop()

        asyncio.run(_run())

        conn = sqlite3.connect(db_file)
        st = conn.execute("SELECT status FROM prints WHERE title = 'Orphan Benchy'").fetchone()[0]
        conn.close()
        assert st == "failed"


def test_delete_print_allows_deleting_stale_finalizing_but_protects_fresh(tmp_path, monkeypatch):
    """Stale finalizing rows (>180s old) must be deletable (200), while fresh finalizing rows stay protected (409)."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        db_file = db_mod.get_db_path()
        now_utc = datetime.now(timezone.utc)
        fresh_ts = (now_utc - timedelta(seconds=30)).strftime("%Y-%m-%d %H:%M:%S")
        stale_ts = (now_utc - timedelta(minutes=20)).strftime("%Y-%m-%d %H:%M:%S")

        conn = sqlite3.connect(db_file)
        cur1 = conn.execute(
            "INSERT INTO prints (title, status, started_at, completed_at) VALUES ('Fresh Fin', 'finalizing', ?, ?)",
            (fresh_ts, fresh_ts),
        )
        fresh_id = cur1.lastrowid
        cur2 = conn.execute(
            "INSERT INTO prints (title, status, started_at, completed_at) VALUES ('Stale Fin', 'finalizing', ?, ?)",
            (stale_ts, stale_ts),
        )
        stale_id = cur2.lastrowid
        conn.commit()
        conn.close()

        assert client.delete(f"/api/prints/{fresh_id}").status_code == 409
        assert client.delete(f"/api/prints/{stale_id}").status_code == 200


def test_android_webview_stuck_printing_self_heal_present():
    html = ANDROID_HTML.read_text(encoding="utf-8")
    assert "const isOpenPrintStatus = (st) =>" in html
    assert "const findMatchingOpenPrint = (tid, h) =>" in html
    assert "if (openMatch) {" in html
    assert "(nowMsGhost - pMs) > 15 * 60 * 1000" in html
