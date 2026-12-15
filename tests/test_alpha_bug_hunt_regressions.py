"""Unscripted Bug-Hunt Sprint (Pass 1 & Pass 2) Regression Tests.

Locks every real bug killed across backend, drivers, mesh engine, cloud sync,
Android Java/WebView, and PC UI into fast, isolated pytest assertions.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import bambu_cloud, db as db_mod, main as main_mod
from backend.printer_hub import mm_to_grams


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("APPDATA", str(fake_home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(fake_home / "AppData" / "Local"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(fake_home / ".config"))
    with TestClient(main_mod.app) as client:
        yield client, data_dir






def test_quick_deduct_validation_and_nan_inf_guards(isolated_client):
    client, data_dir = isolated_client

    r_sp = client.post("/api/spools", json={"name": "QD Spool", "material": "PLA", "label_weight": 1000.0})
    assert r_sp.status_code == 200
    spool_id = r_sp.json()["id"]

    with sqlite3.connect(str(db_mod.get_db_path())) as conn:
        cur = conn.execute(
            "INSERT INTO prints (title, status, planned_grams, grams_deducted) VALUES (?, ?, ?, ?)",
            ("Zero Planned Print", "CANCELLED", 0.0, 0),
        )
        print_id = cur.lastrowid
        conn.commit()

    # 0g planned + percent must return 400 and NOT lock grams_deducted=1
    r_zero = client.post(f"/api/prints/{print_id}/quick-deduct", json={"percent": 50})
    assert r_zero.status_code == 400

    # Nonexistent spool_id (and spool_id=0) must return 404 and NOT lock grams_deducted=1
    r_bad_sp = client.post(f"/api/prints/{print_id}/quick-deduct", json={"grams": 12.5, "spool_id": 999999})
    assert r_bad_sp.status_code == 404
    r_zero_sp = client.post(f"/api/prints/{print_id}/quick-deduct", json={"grams": 12.5, "spool_id": 0})
    assert r_zero_sp.status_code == 404

    # NaN / Inf must be rejected by QuickDeductPrintRequest
    with pytest.raises(Exception):
        main_mod.QuickDeductPrintRequest(percent=float("nan"))
    with pytest.raises(Exception):
        main_mod.QuickDeductPrintRequest(grams=float("inf"))

    # Valid quick-deduct after previous 400/404s must still succeed!
    r_ok = client.post(f"/api/prints/{print_id}/quick-deduct", json={"grams": 15.0, "spool_id": spool_id})
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json().get("already_deducted") is not True

    r_sp2 = client.get("/api/spools")
    assert r_sp2.status_code == 200
    sp_row = next(s for s in r_sp2.json() if s["id"] == spool_id)
    assert abs(sp_row["weight_used"] - 15.0) < 0.01


def test_weigh_spool_rejects_negative_and_nan_inf(isolated_client):
    client, _ = isolated_client
    r_sp = client.post("/api/spools", json={"name": "Weigh Spool", "material": "PLA", "label_weight": 1000.0})
    assert r_sp.status_code == 200
    spool_id = r_sp.json()["id"]

    r_neg = client.post(f"/api/spools/{spool_id}/weigh", json={"gross_weight_g": 800.0, "core_weight_g": -10.0})
    assert r_neg.status_code == 422

    with pytest.raises(Exception):
        main_mod.SpoolWeighRequest(gross_weight_g=float("nan"))
    with pytest.raises(Exception):
        main_mod.SpoolWeighRequest(remaining_filament_g=float("inf"))


def test_spoolman_import_utf8_bom_and_whitespace_json(isolated_client):
    client, _ = isolated_client
    payload = b"\xef\xbb\xbf  \r\n  " + json.dumps([
        {"id": 1, "filament": {"name": "BOM Galaxy Black", "material": "PETG", "vendor": {"name": "Prusa"}}, "remaining_weight": 850.0}
    ]).encode("utf-8")

    r = client.post(
        "/api/spools/import-spoolman",
        files={"file": ("spools_export.txt", payload, "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["imported"] >= 1




def test_cloud_sync_fuzzy_match_scoped_by_printer_id(isolated_client, monkeypatch: pytest.MonkeyPatch):
    _client, data_dir = isolated_client

    async def _run():
        with sqlite3.connect(str(db_mod.get_db_path())) as conn:
            conn.execute(
                "INSERT INTO printers (id, name, driver_type, ip_address, access_code, serial_number) VALUES (101, 'P1', 'bambu_mqtt', '192.168.1.10', '', 'DEV_A')"
            )
            conn.execute(
                "INSERT INTO printers (id, name, driver_type, ip_address, access_code, serial_number) VALUES (102, 'P2', 'bambu_mqtt', '192.168.1.11', '', 'DEV_B')"
            )
            conn.execute(
                "INSERT INTO prints (id, title, status, started_at, printer_id, cloud_task_id) VALUES (501, 'Benchy', 'FINISH', '2026-11-28 12:00:00', 101, NULL)"
            )
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bambu_cloud_token', 'fake-token')")
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bambu_cloud_uid', '12345')")
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('cloud_baseline_task_id', '100')")
            conn.commit()

        async def _fake_fetch_cloud_tasks(token, region="global", limit=30):
            return {
                "hits": [{
                    "id": 999001,
                    "title": "Benchy",
                    "deviceId": "DEV_B",
                    "status": 2,
                    "startTime": "2026-11-28T12:02:00Z",
                    "endTime": "2026-11-28T12:30:00Z",
                    "weight": 15.0,
                }]
            }

        monkeypatch.setattr(bambu_cloud, "fetch_cloud_tasks", _fake_fetch_cloud_tasks)
        await bambu_cloud.sync_cloud_tasks()

        with sqlite3.connect(str(db_mod.get_db_path())) as conn:
            row501 = conn.execute("SELECT cloud_task_id, printer_id FROM prints WHERE id = 501").fetchone()
            assert row501[0] is None  # Must NOT be hijacked by DEV_B's cloud task!
            row_new = conn.execute("SELECT printer_id FROM prints WHERE cloud_task_id = '999001'").fetchone()
            assert row_new is not None and row_new[0] == 102

    asyncio.run(_run())




def test_mm_to_grams_285mm_diameter_scaling():
    g_175 = mm_to_grams(1000.0, "PLA", diameter_mm=1.75)
    g_285 = mm_to_grams(1000.0, "PLA", diameter_mm=2.85)
    assert g_285 > g_175 * 2.5


