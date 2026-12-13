"""
SpoolPilot v8.0.0 — Automated Multi-Vendor Driver, Filament Physics, Slicer Bridge & Non-Regression Test Suite.
All printer communication tests run strictly against ephemeral local mock HTTP servers on 127.0.0.1:0.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import sqlite3
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image, ImageDraw


def _make_demo_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (320, 240), (24, 30, 38))
    draw = ImageDraw.Draw(img)
    draw.rectangle([70, 80, 250, 200], fill=(40, 165, 85), outline=(120, 230, 150), width=3)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


DEMO_JPEG = _make_demo_jpeg_bytes()


class _MockPrinterServer:
    def __init__(self, mode: str = "moonraker", require_digest: bool = False):
        self.mode = mode
        self.require_digest = require_digest
        self.state = "printing"
        self.filament_mm = 10000.0  # 10m
        self.progress = 0.64
        self.layer = 128
        self.total_layers = 200
        self.nozzle_temp = 245.2
        self.bed_temp = 80.1
        self.job_name = "Voron_Stealthburner_Mount.gcode"
        self.received_actions: list[str] = []
        self.snapshot_hits = 0

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_json(self, code: int, data: dict[str, Any], extra_headers: dict[str, str] | None = None) -> None:
                raw = json.dumps(data).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for hk, hv in (extra_headers or {}).items():
                    self.send_header(hk, hv)
                self.end_headers()
                self.wfile.write(raw)

            def _check_prusa_auth(self) -> bool:
                if not outer.require_digest:
                    return True
                auth = self.headers.get("Authorization", "")
                if auth.startswith("Digest ") and 'username="maker"' in auth:
                    return True
                self.send_response(401)
                self.send_header(
                    "WWW-Authenticate",
                    'Digest realm="Printer API", nonce="dcd98b7102dd2f0e8b11d0f600bfb0c093", qop="auth"',
                )
                self.send_header("Content-Length", "0")
                self.end_headers()
                return False

            def do_GET(self) -> None:
                p = self.path.split("?", 1)[0]
                if "snapshot" in self.path or p.endswith("/webcam") or p.endswith(".jpg"):
                    outer.snapshot_hits += 1
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(DEMO_JPEG)))
                    self.end_headers()
                    self.wfile.write(DEMO_JPEG)
                    return

                if outer.mode == "moonraker":
                    if p == "/server/info":
                        self._send_json(200, {"result": {"klippy_state": "ready", "klippy_connected": True, "moonraker_version": "v0.9.3"}})
                    elif p == "/printer/info":
                        self._send_json(200, {"result": {"state": "ready", "software_version": "v0.12.0-klipper"}})
                    elif p == "/printer/objects/query":
                        self._send_json(
                            200,
                            {
                                "result": {
                                    "status": {
                                        "print_stats": {
                                            "state": outer.state,
                                            "filename": outer.job_name,
                                            "filament_used": outer.filament_mm,
                                            "print_duration": 1800.0,
                                            "info": {"current_layer": outer.layer, "total_layer": outer.total_layers},
                                        },
                                        "virtual_sdcard": {"progress": outer.progress},
                                        "extruder": {"temperature": outer.nozzle_temp, "target": 245.0},
                                        "heater_bed": {"temperature": outer.bed_temp, "target": 80.0},
                                        "fan": {"speed": 0.75},
                                        "display_status": {"progress": outer.progress, "message": "Printing perimeter"},
                                    }
                                }
                            },
                        )
                    else:
                        self._send_json(404, {"error": "not found"})

                elif outer.mode == "prusalink":
                    if not self._check_prusa_auth():
                        return
                    if p in ("/api/version", "/api/v1/info"):
                        self._send_json(200, {"text": "PrusaLink", "firmware": "6.1.3+7898", "hostname": "prusa-mk4s"})
                    elif p == "/api/v1/status":
                        self._send_json(
                            200,
                            {
                                "printer": {
                                    "state": outer.state.upper(),
                                    "temp_nozzle": outer.nozzle_temp,
                                    "target_nozzle": 230.0,
                                    "temp_bed": outer.bed_temp,
                                    "target_bed": 70.0,
                                    "fan_print": 200,
                                },
                                "job": {"id": 42, "progress": outer.progress * 100.0, "time_remaining": 900, "time_printing": 1200},
                            },
                        )
                    elif p == "/api/v1/job":
                        self._send_json(
                            200,
                            {
                                "id": 42,
                                "state": outer.state.upper(),
                                "progress": outer.progress * 100.0,
                                "time_remaining": 900,
                                "file": {"display_name": outer.job_name, "name": outer.job_name},
                            },
                        )
                    else:
                        self._send_json(404, {"error": "not found"})

                elif outer.mode == "octoprint":
                    if self.headers.get("X-Api-Key") != "octo-test-key":
                        self._send_json(403, {"error": "Invalid API key"})
                        return
                    if p == "/api/version":
                        self._send_json(200, {"api": "0.1", "server": "1.10.2", "text": "OctoPrint 1.10.2"})
                    elif p == "/api/printer":
                        is_printing = outer.state == "printing"
                        is_paused = outer.state == "paused"
                        self._send_json(
                            200,
                            {
                                "state": {
                                    "text": "Printing" if is_printing else ("Paused" if is_paused else "Operational"),
                                    "flags": {
                                        "operational": True,
                                        "printing": is_printing,
                                        "paused": is_paused,
                                        "error": False,
                                        "ready": not is_printing,
                                    },
                                },
                                "temperature": {
                                    "tool0": {"actual": outer.nozzle_temp, "target": 215.0},
                                    "bed": {"actual": outer.bed_temp, "target": 60.0},
                                },
                            },
                        )
                    elif p == "/api/job":
                        self._send_json(
                            200,
                            {
                                "state": "Printing" if outer.state == "printing" else ("Paused" if outer.state == "paused" else "Operational"),
                                "job": {
                                    "file": {"name": outer.job_name, "display": outer.job_name},
                                    "filament": {"tool0": {"length": outer.filament_mm, "volume": 12.0}},
                                },
                                "progress": {
                                    "completion": outer.progress * 100.0,
                                    "printTime": 900,
                                    "printTimeLeft": 600,
                                },
                            },
                        )
                    else:
                        self._send_json(404, {"error": "not found"})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body_raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                p = self.path.split("?", 1)[0]

                if outer.mode == "moonraker":
                    if p == "/printer/print/pause":
                        outer.received_actions.append("pause")
                        outer.state = "paused"
                        self._send_json(200, {"result": "ok"})
                    elif p == "/printer/print/resume":
                        outer.received_actions.append("resume")
                        outer.state = "printing"
                        self._send_json(200, {"result": "ok"})
                    elif p == "/printer/print/cancel":
                        outer.received_actions.append("stop")
                        outer.state = "cancelled"
                        self._send_json(200, {"result": "ok"})
                    else:
                        self._send_json(404, {"error": "unknown"})
                elif outer.mode == "octoprint":
                    if self.headers.get("X-Api-Key") != "octo-test-key":
                        self._send_json(403, {"error": "Invalid API key"})
                        return
                    data = json.loads(body_raw or "{}")
                    cmd = data.get("command", "")
                    act = data.get("action", "")
                    if cmd == "pause":
                        outer.received_actions.append(act or "pause")
                        outer.state = "paused" if act == "pause" else "printing"
                    elif cmd == "cancel":
                        outer.received_actions.append("stop")
                        outer.state = "cancelled"
                    self.send_response(204)
                    self.end_headers()

            def do_PUT(self) -> None:
                if outer.mode == "prusalink":
                    if not self._check_prusa_auth():
                        return
                    length = int(self.headers.get("Content-Length") or 0)
                    raw_b = self.rfile.read(length).decode("utf-8") if length else "{}"
                    data = json.loads(raw_b) if raw_b.strip() else {}
                    p_low = self.path.lower()
                    if p_low.endswith("/pause"):
                        cmd = "PAUSE"
                    elif p_low.endswith("/resume"):
                        cmd = "RESUME"
                    else:
                        cmd = str(data.get("command") or "").upper()
                    outer.received_actions.append(cmd.lower())
                    if cmd == "PAUSE":
                        outer.state = "paused"
                    elif cmd == "RESUME":
                        outer.state = "printing"
                    self.send_response(204)
                    self.end_headers()

            def do_DELETE(self) -> None:
                if outer.mode == "prusalink":
                    if not self._check_prusa_auth():
                        return
                    outer.received_actions.append("stop")
                    outer.state = "stopped"
                    self.send_response(204)
                    self.end_headers()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> "_MockPrinterServer":
        self.thread.start()
        return self

    def __exit__(self, *args: Any) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def test_filament_density_math():
    from backend.drivers.filament_math import mm_to_grams, get_material_density

    assert get_material_density("PLA") == 1.24
    assert get_material_density("PETG HF") == 1.27
    assert get_material_density("ABS") == 1.04
    assert get_material_density("ASA") == 1.07
    assert get_material_density("TPU 95A") == 1.21
    assert get_material_density("PA") == 1.14
    assert get_material_density("PC") == 1.20

    # 10,000 mm (10 m) of 1.75 mm PETG (r = 0.875 mm -> area = 2.40528 mm2 -> vol = 24.0528 cm3 * 1.27 = 30.55 g)
    expected_petg = (math.pi * (0.875 ** 2) * 10000.0 / 1000.0) * 1.27
    assert abs(mm_to_grams(10000.0, "PETG") - round(expected_petg, 2)) < 0.05
    assert mm_to_grams(0.0, "PLA") == 0.0


@pytest.mark.asyncio
async def test_legacy_db_migration_and_english_default(monkeypatch: pytest.MonkeyPatch):
    with tempfile.TemporaryDirectory() as tmp:
        legacy_db = Path(tmp) / "bambuspool.db"
        # Build a realistic pre-v8.0 SQLite database (no driver_type/port/mounted_spool_id columns)
        conn0 = sqlite3.connect(legacy_db)
        conn0.executescript(
            """
            CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO settings (key, value) VALUES ('default_cost_per_kg', '72.5');
            CREATE TABLE printers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                serial_number TEXT UNIQUE,
                name TEXT NOT NULL,
                model TEXT NOT NULL DEFAULT 'A1 Mini',
                ip_address TEXT DEFAULT '',
                access_code TEXT DEFAULT '',
                ams_type TEXT DEFAULT 'ams_lite',
                ams_count INTEGER DEFAULT 1,
                is_active INTEGER DEFAULT 1
            );
            INSERT INTO printers (serial_number, name, model, ip_address, access_code, is_active)
            VALUES ('0309TEST999', 'My Legacy A1 Mini', 'A1 Mini', '198.51.100.10', '12345678', 1);
            CREATE TABLE spools (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT NOT NULL DEFAULT 'Bambu Lab',
                material TEXT NOT NULL DEFAULT 'PLA',
                subtype TEXT DEFAULT 'Basic',
                color_name TEXT DEFAULT 'Jade White',
                color_hex TEXT DEFAULT '#FFFFFF',
                label_weight REAL DEFAULT 1000.0,
                weight_used REAL DEFAULT 145.5,
                core_weight REAL DEFAULT 250.0,
                archived INTEGER DEFAULT 0,
                cloud_spool_id INTEGER
            );
            INSERT INTO spools (brand, material, subtype, color_name, label_weight, weight_used, cloud_spool_id)
            VALUES ('Bambu Lab', 'PETG', 'HF', 'Black', 1000.0, 210.0, 987654);
            """
        )
        conn0.commit()
        conn0.close()

        monkeypatch.setenv("SPOOLPILOT_DATA_DIR", tmp)
        monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", tmp)
        import backend.db as db_mod
        await db_mod.init_db()

        conn = await db_mod.get_db()
        try:
            st = await db_mod.get_all_settings(conn)
            # Fresh language key defaults to English 'en' while preserving user's 72.5 cost!
            assert st["language"] == "en"
            assert st["default_cost_per_kg"] == "72.5"

            cur_s = await conn.execute("SELECT brand, material, weight_used, cloud_spool_id FROM spools")
            sp = await cur_s.fetchone()
            assert sp["material"] == "PETG"
            assert float(sp["weight_used"]) == 210.0
            assert int(sp["cloud_spool_id"]) == 987654

            cur_p = await conn.execute("SELECT name, driver_type, port, mounted_spool_id FROM printers")
            pr = await cur_p.fetchone()
            assert pr["name"] == "My Legacy A1 Mini"
            assert pr["driver_type"] == "bambu"
        finally:
            await conn.close()






