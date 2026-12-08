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
from backend.drivers.octoprint_driver import OctoPrintDriver
from backend.mesh_engine import load_mesh_triangles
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
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda: None)
    with TestClient(main_mod.app) as client:
        yield client, data_dir


def test_octoprint_idle_100pct_vs_finish_transition():
    drv = OctoPrintDriver("127.0.0.1", port=5000, api_key="k")
    idle_100_printer = {"state": {"text": "Operational", "flags": {"operational": True, "printing": False}}}
    idle_100_job = {"progress": {"completion": 100.0}, "job": {"file": {"name": "done.gcode"}}}

    async def _run():
        class _Resp:
            def __init__(self, status_code: int, payload: dict):
                self.status_code = status_code
                self._payload = payload
                self.content = json.dumps(payload).encode("utf-8")

            def json(self):
                return self._payload

        class _Client:
            def __init__(self, responses):
                self._responses = responses

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def get(self, url, headers=None):
                if url.endswith("/api/printer"):
                    return _Resp(200, self._responses["printer"])
                if url.endswith("/api/job"):
                    return _Resp(200, self._responses["job"])
                return _Resp(404, {})

        orig_client = httpx.AsyncClient
        try:
            # 1. Fresh poll at Operational + 100% must be IDLE, NOT FINISH
            httpx.AsyncClient = lambda **kw: _Client({"printer": idle_100_printer, "job": idle_100_job})
            snap1 = await drv.get_status()
            assert snap1.state == "IDLE"

            # 2. Printing state
            printing_printer = {"state": {"text": "Printing", "flags": {"printing": True}}}
            printing_job = {"progress": {"completion": 55.0}, "job": {"file": {"name": "part.gcode"}}}
            httpx.AsyncClient = lambda **kw: _Client({"printer": printing_printer, "job": printing_job})
            snap2 = await drv.get_status()
            assert snap2.state == "RUNNING"

            # 3. Transition back to Operational at 100% -> FINISH once
            httpx.AsyncClient = lambda **kw: _Client({"printer": idle_100_printer, "job": idle_100_job})
            snap3 = await drv.get_status()
            assert snap3.state == "FINISH"

            # 4. Subsequent Operational poll at 100% -> IDLE
            snap4 = await drv.get_status()
            assert snap4.state == "IDLE"
        finally:
            httpx.AsyncClient = orig_client

    asyncio.run(_run())


def test_mjpeg_stream_snapshot_extracts_first_frame():
    fake_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"

    class _MjpegHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            try:
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + fake_jpg + b"\r\n")
                self.wfile.flush()
                time.sleep(0.5)
            except Exception:
                pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _MjpegHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        drv = OctoPrintDriver("127.0.0.1", port=port, timeout_sec=2.0)
        got = asyncio.run(drv._fetch_http_snapshot([f"http://127.0.0.1:{port}/webcam/?action=stream"]))
        assert got == fake_jpg
    finally:
        srv.shutdown()
        srv.server_close()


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


def test_patch_printer_clears_api_key_with_empty_string(isolated_client):
    client, data_dir = isolated_client
    r_add = client.post("/api/printers", json={
        "name": "OctoTest",
        "driver_type": "octoprint",
        "ip_address": "192.168.1.99",
        "port": 5000,
        "api_key": "secret-token-123",
    })
    assert r_add.status_code == 200, r_add.text
    pid = r_add.json()["id"]

    r_patch = client.patch(f"/api/printers/{pid}", json={"api_key": ""})
    assert r_patch.status_code == 200, r_patch.text

    with sqlite3.connect(str(db_mod.get_db_path())) as conn:
        row = conn.execute("SELECT api_key FROM printers WHERE id = ?", (pid,)).fetchone()
        assert row is not None
        assert row[0] == ""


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


def test_mesh_engine_handles_malformed_obj_and_stl(tmp_path: Path):
    obj_p = tmp_path / "bad.obj"
    obj_p.write_text("v 0 0 0\nv 1 0 0\nv bad nan 1\nv 0 1 0\nf //1 2 3\nf 1 2 4\n", encoding="utf-8")
    tris_obj = load_mesh_triangles(obj_p)
    assert len(tris_obj) == 1

    ascii_stl = tmp_path / "bad_ascii.stl"
    ascii_stl.write_text(
        "solid x\nfacet normal 0 0 1\nouter loop\n"
        "vertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\n"
        "vertex nan 0 0\nendloop\nendfacet\nendsolid x\n",
        encoding="utf-8",
    )
    tris_ascii = load_mesh_triangles(ascii_stl)
    assert len(tris_ascii) == 1

    # Binary STL with 1 finite triangle + 1 NaN triangle
    bin_stl = tmp_path / "bad_bin.stl"
    header = b"\x00" * 80 + struct.pack("<I", 2)
    tri_good = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    tri_nan = struct.pack("<12fH", 0, 0, 1, float("nan"), 0, 0, 1, 0, 0, 0, 1, 0, 0)
    bin_stl.write_bytes(header + tri_good + tri_nan)
    tris_bin = load_mesh_triangles(bin_stl)
    assert len(tris_bin) == 1


def test_mm_to_grams_285mm_diameter_scaling():
    g_175 = mm_to_grams(1000.0, "PLA", diameter_mm=1.75)
    g_285 = mm_to_grams(1000.0, "PLA", diameter_mm=2.85)
    assert g_285 > g_175 * 2.5


def test_android_and_ui_static_regressions():
    repo = Path(__file__).resolve().parent.parent
    android_html = (repo / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    for tok in ("conn-mode-modal", "mob-more-modal", "qr-scan-modal", "btn && btn.classList", "previewLockScreenBar", "onNativeLockBarStatus", "net-pill", "sanitized_seed"):
        assert tok in android_html, f"Missing {tok} in android/assets/www/index.html"

    mqtt_java = (repo / "android" / "src" / "app" / "bambuspool" / "MqttHelper.java").read_text(encoding="utf-8")
    assert "STORE_LOCK" in mqtt_java

    main_java = (repo / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    for tok in ("onShowFileChooser", "captureSpoolLabelPhoto", "previewLockScreenBar", "onNativeLabelPhoto('', 'cancelled')"):
        assert tok in main_java, f"Missing {tok} in MainActivity.java"
