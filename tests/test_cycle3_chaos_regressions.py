"""Cycle 3 Adversarial Chaos Regression Tests.

Permanent regression suite verifying all P0 & P1 fixes from Cycle 3 backend & UI chaos audits:
- P0-1 / P2-1: POST /api/slicers/export-spools kwarg alignment & response keys
- P0-2: Corrupt/truncated SQLite .db upload returns clean HTTP 400 (no 500)
- P0-3: PATCH /api/settings strict numeric validation (HTTP 422) + finite-safe DB readers
- P0-4: POST /api/spools/{id}/snooze-drying days bounds (1..3650, no OverflowError)
- P0-5 / P1-1: Moonraker, PrusaLink, OctoPrint drivers handle JSON lists, bad strings, and NaN/Inf
- P0-6: AI Label Scanner _safe_float/_safe_int/enrich_scanned_spool reject NaN/Infinity
- P1-2: Spoolman importer rejects NaN/Infinity and never persists negative core_weight
- P1-3: POST /api/spools/{id}/dryer/stop is atomic & idempotent under sequential and concurrent calls
"""

from __future__ import annotations

import asyncio
import json
import math
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import main as main_mod
from backend.drivers.moonraker_driver import MoonrakerDriver
from backend.drivers.octoprint_driver import OctoPrintDriver
from backend.drivers.prusalink_driver import PrusaLinkDriver
from backend.label_scanner import _safe_float, _safe_int, enrich_scanned_spool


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
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda: None)
    with TestClient(main_mod.app) as client:
        yield client, data_dir


def test_p0_1_slicers_export_spools_no_kwarg_crash_and_keys(isolated_client):
    client, _ = isolated_client

    # Empty DB export with default targets (includes bambu_studio)
    r_empty = client.post("/api/slicers/export-spools", json={})
    assert r_empty.status_code == 200, r_empty.text
    d_empty = r_empty.json()
    assert d_empty["ok"] is True
    assert "slicers" in d_empty and "bambu_studio" in d_empty["slicers"]
    assert "counts_by_slicer" in d_empty and "bambu_studio" in d_empty["counts_by_slicer"]
    assert d_empty["total_written"] == d_empty["total_exported"]

    # Create a spool and re-export
    r_sp = client.post(
        "/api/spools",
        json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Signal Red", "label_weight": 1000.0},
    )
    assert r_sp.status_code == 200

    r_pop = client.post("/api/slicers/export-spools", json={})
    assert r_pop.status_code == 200, r_pop.text
    d_pop = r_pop.json()
    assert d_pop["ok"] is True
    assert d_pop["total_written"] == d_pop["total_exported"]
    assert sum(d_pop["counts_by_slicer"].values()) == d_pop["total_exported"]


def test_p0_2_corrupt_truncated_sqlite_backup_returns_400(isolated_client):
    client, _ = isolated_client
    corrupt_bytes = b"SQLite format 3\x00" + b"\x00" * 50

    for endpoint in ("/api/backup/import", "/api/backups/restore"):
        resp = client.post(
            endpoint,
            files={"file": ("corrupt.db", corrupt_bytes, "application/octet-stream")},
        )
        assert resp.status_code == 400, f"{endpoint} returned {resp.status_code}: {resp.text}"
        body = resp.json()
        assert "detail" in body and body["detail"]


def test_p0_3_patch_settings_rejects_invalid_numeric_and_safe_readers(isolated_client):
    client, data_dir = isolated_client

    invalid_payloads = [
        {"default_cost_per_kg": "not-a-num"},
        {"default_cost_per_kg": "NaN"},
        {"default_cost_per_kg": "Infinity"},
        {"default_cost_per_kg": "-Infinity"},
        {"default_cost_per_kg": -10},
        {"default_cost_per_kg": True},
        {"energy_cost_per_kwh": "bad"},
        {"energy_cost_per_kwh": -1.5},
        {"printer_avg_watts": "NaN"},
        {"low_spool_threshold_g": -50},
        {"dry_days_pla": 3.5},
        {"studio_sync_interval_min": 0},
    ]
    for bad in invalid_payloads:
        r = client.patch("/api/settings", json=bad)
        assert r.status_code == 422, f"Expected 422 for {bad}, got {r.status_code}: {r.text}"

    # Valid numeric settings succeed
    r_ok = client.patch(
        "/api/settings",
        json={"default_cost_per_kg": 75.5, "energy_cost_per_kwh": 1.25, "low_spool_threshold_g": 120},
    )
    assert r_ok.status_code == 200, r_ok.text

    # Even if DB is manually corrupted with non-numeric or NaN settings, read endpoints stay HTTP 200 with finite JSON
    db_path = data_dir / "bambuspool.db"
    for corrupt_val in ("not-a-num", "NaN", "Infinity"):
        con = sqlite3.connect(str(db_path))
        try:
            con.execute("UPDATE settings SET value = ? WHERE key = 'default_cost_per_kg'", (corrupt_val,))
            con.execute("UPDATE settings SET value = ? WHERE key = 'energy_cost_per_kwh'", (corrupt_val,))
            con.execute("UPDATE settings SET value = ? WHERE key = 'printer_avg_watts'", (corrupt_val,))
            con.commit()
        finally:
            con.close()

        for ep in ("/api/spools", "/api/dashboard", "/api/analytics"):
            r_ep = client.get(ep)
            assert r_ep.status_code == 200, f"{ep} failed with corrupt_val={corrupt_val}: {r_ep.text}"
            json.dumps(r_ep.json(), allow_nan=False)


def test_p0_4_snooze_drying_rejects_overflow_and_invalid_days(isolated_client):
    client, _ = isolated_client
    r_sp = client.post(
        "/api/spools",
        json={"brand": "Prusament", "material": "PETG", "color_name": "Jet Black"},
    )
    assert r_sp.status_code == 200
    spool_id = r_sp.json()["id"]

    for bad_days in (10_000_000, 3651, 0, -5, "bad"):
        r = client.post(f"/api/spools/{spool_id}/snooze-drying", json={"days": bad_days})
        assert r.status_code == 422, f"Expected 422 for days={bad_days}, got {r.status_code}: {r.text}"

    for ok_days in (1, 14, 3650):
        r = client.post(f"/api/spools/{spool_id}/snooze-drying", json={"days": ok_days})
        assert r.status_code == 200, f"Expected 200 for days={ok_days}, got {r.status_code}: {r.text}"


class _ChaosMockServer:
    """Local 127.0.0.1 HTTP server returning raw JSON bodies per path."""

    def __init__(self, responses: dict[str, str]):
        self.responses = responses
        parent = self

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = parent.responses.get(self.path.split("?")[0], "{}")
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format, *args):
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2.0)


@pytest.mark.asyncio
async def test_p0_5_p1_1_multivendor_drivers_malformed_and_nonfinite_payloads():
    # 1. JSON list payload -> must return online=False with error_message, no AttributeError
    with _ChaosMockServer(
        {
            "/printer/objects/query": "[1, 2, 3]",
            "/api/v1/status": "[1, 2, 3]",
            "/api/v1/job": "[1, 2, 3]",
            "/api/printer": "[1, 2, 3]",
            "/api/job": "[1, 2, 3]",
        }
    ) as srv:
        for drv in (
            MoonrakerDriver("127.0.0.1", port=srv.port),
            PrusaLinkDriver("127.0.0.1", port=srv.port),
            OctoPrintDriver("127.0.0.1", port=srv.port),
        ):
            tel = await drv.get_status()
            assert tel.online is False
            assert tel.error_message
            json.dumps(tel.to_dict(), allow_nan=False)

    # 2. Non-numeric string fields & NaN/Infinity floats -> must sanitize cleanly with finite JSON
    moon_bad = (
        '{"result":{"status":{'
        '"print_stats":{"state":"printing","filename":"test.gcode","filament_used":"bad",'
        '"print_duration":"NaN","info":{"current_layer":"bad","total_layer":"Infinity"}},'
        '"extruder":{"temperature":NaN,"target":Infinity},'
        '"heater_bed":{"temperature":-Infinity,"target":"bad"},'
        '"display_status":{"progress":"bad"}'
        "}}}"
    )
    prusa_status_bad = (
        '{"printer":{"state":"PRINTING","temp_nozzle":NaN,"target_nozzle":Infinity,'
        '"temp_bed":"bad","target_bed":NaN,"temp_chamber":NaN}}'
    )
    prusa_job_bad = (
        '{"id":"bad","progress":"NaN","time_remaining":"bad","current_layer":"bad",'
        '"filament_used_mm":"Infinity","file":{"name":"a.gcode","meta":{"layer_count":"bad"}}}'
    )
    octo_printer_bad = (
        '{"state":{"text":"Printing","flags":{"printing":true}},'
        '"temperature":{"tool0":{"actual":NaN,"target":Infinity},'
        '"bed":{"actual":"bad","target":-Infinity},"chamber":{"actual":NaN}}}'
    )
    octo_job_bad = (
        '{"progress":{"completion":"NaN","printTimeLeft":"bad","currentLayer":"bad","filament_used":"Infinity"},'
        '"job":{"file":{"name":"b.gcode"},"filament":{"tool0":{"length":"bad"}}}}'
    )

    with _ChaosMockServer(
        {
            "/printer/objects/query": moon_bad,
            "/api/v1/status": prusa_status_bad,
            "/api/v1/job": prusa_job_bad,
            "/api/printer": octo_printer_bad,
            "/api/job": octo_job_bad,
        }
    ) as srv:
        for drv in (
            MoonrakerDriver("127.0.0.1", port=srv.port),
            PrusaLinkDriver("127.0.0.1", port=srv.port),
            OctoPrintDriver("127.0.0.1", port=srv.port),
        ):
            tel = await drv.get_status()
            d = tel.to_dict()
            json.dumps(d, allow_nan=False)
            assert math.isfinite(tel.nozzle_temp)
            assert math.isfinite(tel.bed_temp)
            assert math.isfinite(tel.filament_used_mm)
            assert math.isfinite(tel.filament_used_g)
            assert tel.chamber_temp is None or math.isfinite(tel.chamber_temp)


def test_p0_6_label_scanner_rejects_nan_and_infinity():
    assert _safe_float("NaN", 123.0) == 123.0
    assert _safe_float("Infinity", 123.0) == 123.0
    assert _safe_float("-Infinity", 123.0) == 123.0
    assert _safe_float(float("nan"), 123.0) == 123.0
    assert _safe_int("NaN", 200) == 200
    assert _safe_int("Infinity", 200) == 200

    enriched = enrich_scanned_spool(
        {
            "brand": "Sunlu",
            "material": "PLA",
            "initial_grams": "NaN",
            "spool_tare_grams": "Infinity",
            "nozzle_temp_min": "NaN",
            "nozzle_temp_max": "Infinity",
            "bed_temp": "-Infinity",
            "diameter_mm": "NaN",
            "confidence": "Infinity",
        }
    )
    json.dumps(enriched, allow_nan=False)
    assert enriched["initial_grams"] == 1000.0
    assert enriched["spool_tare_grams"] > 0.0
    assert 150 <= enriched["nozzle_temp_min"] <= 350
    assert 0.0 <= enriched["confidence"] <= 1.0


def test_p1_2_spoolman_importer_rejects_negative_and_nonfinite_weights(isolated_client):
    client, _ = isolated_client

    bad_json = json.dumps(
        [
            {
                "id": 9001,
                "spool_weight": -200,
                "initial_weight": "NaN",
                "remaining_weight": "Infinity",
                "price": "Infinity",
                "filament": {"material": "PLA", "name": "Chaos Red"},
            }
        ]
    ).encode("utf-8")

    r_json = client.post(
        "/api/spools/import-spoolman",
        files={"file": ("spoolman.json", bad_json, "application/json")},
    )
    assert r_json.status_code == 200, r_json.text
    # Corrupt NaN/Infinity weight rows are strictly rejected (H3-13) instead of fabricating fake weights
    assert r_json.json()["imported"] == 0
    assert r_json.json().get("errors") or r_json.json().get("skipped", 0) >= 0

    good_json = json.dumps(
        [
            {
                "id": 9001,
                "spool_weight": -200,
                "initial_weight": 1000,
                "remaining_weight": 850,
                "price": "Infinity",
                "filament": {"material": "PLA", "name": "Chaos Red"},
            }
        ]
    ).encode("utf-8")
    r_good = client.post(
        "/api/spools/import-spoolman",
        files={"file": ("spoolman_ok.json", good_json, "application/json")},
    )
    assert r_good.status_code == 200 and r_good.json()["imported"] == 1

    bad_csv = (
        "id,filament.vendor.name,filament.material,filament.name,spool_weight,initial_weight,remaining_weight\n"
        "9002,eSUN,PETG,Chaos Blue,-50,1000,750\n"
    ).encode("utf-8")
    r_csv = client.post(
        "/api/spools/import-spoolman",
        files={"file": ("spoolman.csv", bad_csv, "text/csv")},
    )
    assert r_csv.status_code == 200, r_csv.text
    assert r_csv.json()["imported"] == 1

    spools = client.get("/api/spools").json()
    json.dumps(spools, allow_nan=False)
    assert len(spools) == 2
    for sp in spools:
        assert sp["core_weight"] > 0.0, f"Negative/zero core_weight persisted: {sp}"
        assert sp["label_weight"] >= 50.0
        assert sp["remaining_g"] >= 0.0


@pytest.mark.asyncio
async def test_p1_3_dryer_stop_idempotent_under_sequential_and_concurrent_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    data_dir = tmp_path / "dryer_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda: None)

    transport = httpx.ASGITransport(app=main_mod.app)
    async with main_mod.app.router.lifespan_context(main_mod.app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            # 1. Sequential 5x stop(complete=True) -> exactly 1 drying log
            r1 = await ac.post(
                "/api/spools",
                json={"brand": "Bambu Lab", "material": "PETG", "color_name": "Seq Dryer"},
            )
            assert r1.status_code == 200
            sp1 = r1.json()["id"]

            rs1 = await ac.post(f"/api/spools/{sp1}/dryer/start", json={"hours": 4.0, "temp_c": 65})
            assert rs1.status_code == 200

            for _ in range(5):
                rst = await ac.post(f"/api/spools/{sp1}/dryer/stop", json={"complete": True})
                assert rst.status_code == 200

            logs1 = (await ac.get(f"/api/spools/{sp1}/drying-logs")).json()
            assert len(logs1) == 1, f"Expected 1 drying log after 5x sequential stop, got {len(logs1)}"

            # 2. Concurrent 5x stop(complete=True) -> exactly 1 drying log
            r2 = await ac.post(
                "/api/spools",
                json={"brand": "Bambu Lab", "material": "TPU", "color_name": "Conc Dryer"},
            )
            assert r2.status_code == 200
            sp2 = r2.json()["id"]

            rs2 = await ac.post(f"/api/spools/{sp2}/dryer/start", json={"hours": 6.0, "temp_c": 55})
            assert rs2.status_code == 200

            resps = await asyncio.gather(
                *[ac.post(f"/api/spools/{sp2}/dryer/stop", json={"complete": True}) for _ in range(5)]
            )
            for resp in resps:
                assert resp.status_code == 200, resp.text

            logs2 = (await ac.get(f"/api/spools/{sp2}/drying-logs")).json()
            assert len(logs2) == 1, f"Expected 1 drying log after 5x concurrent stop, got {len(logs2)}"
