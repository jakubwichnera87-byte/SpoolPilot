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


@pytest.mark.asyncio
async def test_moonraker_driver_hub_deduction_finish_and_cancel_and_ai_guard(monkeypatch: pytest.MonkeyPatch):
    with tempfile.TemporaryDirectory() as tmp, _MockPrinterServer("moonraker") as mock_srv:
        monkeypatch.setenv("SPOOLPILOT_DATA_DIR", tmp)
        monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", tmp)
        import backend.db as db_mod
        import backend.main as main_mod
        from backend.ai_guard import ai_camera_guard

        hub = main_mod.hub
        await db_mod.init_db()
        await hub.reload_active_printer_meta()

        transport = httpx.ASGITransport(app=main_mod.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Verify presets endpoint
            pr_res = await client.get("/api/hardware/presets")
            assert pr_res.status_code == 200
            pr_json = pr_res.json()
            presets = pr_json.get("presets") or pr_json.get("items") or []
            assert len(presets) >= 35

            # 2. Live Test Connection against local mock Moonraker
            tc = await client.post(
                "/api/printers/test-connection",
                json={"driver_type": "moonraker", "ip_address": "127.0.0.1", "port": mock_srv.port},
            )
            assert tc.status_code == 200
            assert tc.json()["ok"] is True

            # 3. Add Voron 2.4 350 printer (350x350x330) via API & verify dynamic bed-fit
            add_pr = await client.post(
                "/api/printers",
                json={
                    "preset_id": "voron_24_350",
                    "driver_type": "moonraker",
                    "brand": "Voron Design",
                    "name": "Voron 2.4 Lab",
                    "model": "Voron 2.4 350",
                    "ip_address": "127.0.0.1",
                    "port": mock_srv.port,
                    "camera_url": f"http://127.0.0.1:{mock_srv.port}/webcam/?action=snapshot",
                    "bed_x": 350,
                    "bed_y": 350,
                    "bed_z": 330,
                    "set_active": True,
                },
            )
            assert add_pr.status_code == 200
            p_data = add_pr.json()["printer"]
            assert p_data["driver_type"] == "moonraker"
            assert p_data["spec"]["bed_x"] == 350

            # 4. Create a 1000g PETG spool & mount it via 1-click endpoint
            sp_res = await client.post(
                "/api/spools",
                json={
                    "brand": "Prusament",
                    "material": "PETG",
                    "subtype": "Jet Black",
                    "color_name": "Jet Black",
                    "color_hex": "#111111",
                    "label_weight": 1000.0,
                    "remaining_grams": 1000.0,
                    "core_weight": 200.0,
                },
            )
            assert sp_res.status_code == 200
            spool_id = sp_res.json()["id"]

            mnt = await client.post("/api/printer/mount-spool", json={"spool_id": spool_id})
            assert mnt.status_code == 200
            assert mnt.json()["mounted_spool_id"] == spool_id

            # 5. Poll Moonraker while printing (10,000 mm extruded)
            snap1 = await hub.poll_rest_driver_once()
            assert snap1["gcode_state"] == "RUNNING"
            assert snap1["progress_pct"] == 64
            assert snap1["current_layer"] == 128
            assert snap1["filament_used_mm"] == 10000.0
            assert snap1["filament_used_g"] > 29.0

            # 6. Universal AI Spaghetti Guard snapshot retrieval through Moonraker webcam (no chamber LED toggle!)
            assert hub.supports_chamber_light() is False
            ai_res = await ai_camera_guard.inspect_now(hub)
            assert ai_res["ok"] is True
            assert mock_srv.snapshot_hits >= 1
            assert not any(ch in ai_res["summary_pl"] for ch in "ąćęłńóśźż")

            # 7. Test Pause & Resume against mock Moonraker
            r_pause = await client.post("/api/printer/action", json={"action": "pause"})
            assert r_pause.status_code == 200
            r_resume = await client.post("/api/printer/action", json={"action": "resume"})
            assert r_resume.status_code == 200
            assert "pause" in mock_srv.received_actions
            assert "resume" in mock_srv.received_actions

            # 8. Transition mock Moonraker to "complete" -> verify PETG gram deduction with default loss factor (30.55*1.02 + 1.5 = ~32.66g)!
            mock_srv.state = "complete"
            mock_srv.progress = 1.0
            await hub.poll_rest_driver_once()

            dash = (await client.get("/api/dashboard")).json()
            sp_after_finish = next(s for s in dash["spools"] if s["id"] == spool_id)
            deducted_finish = round(1000.0 - sp_after_finish["remaining_g"], 2)
            assert 32.0 <= deducted_finish <= 33.4, f"Expected ~32.66g PETG deducted (with loss factor), got {deducted_finish}g"

            # 9. Start a second print (5,000 mm PETG ≈ 15.27g -> ~17.08g w/ loss factor) and CANCEL/ABORT mid-print -> verify partial deduction!
            mock_srv.job_name = "Aborted_Bracket_v2.gcode"
            mock_srv.filament_mm = 5000.0
            mock_srv.progress = 0.42
            mock_srv.state = "printing"
            await hub.poll_rest_driver_once()

            r_stop = await client.post("/api/printer/action", json={"action": "stop"})
            assert r_stop.status_code == 200
            mock_srv.filament_mm = 0.0
            await hub.poll_rest_driver_once()

            dash2 = (await client.get("/api/dashboard")).json()
            sp_after_cancel = next(s for s in dash2["spools"] if s["id"] == spool_id)
            total_deducted = round(1000.0 - sp_after_cancel["remaining_g"], 2)
            assert 49.0 <= total_deducted <= 50.6, f"Expected ~49.74g total after cancel deduction, got {total_deducted}g"


@pytest.mark.asyncio
async def test_prusalink_digest_auth_and_octoprint_drivers():
    from backend.drivers.octoprint_driver import OctoPrintDriver
    from backend.drivers.prusalink_driver import PrusaLinkDriver

    # 1. PrusaLink with HTTP Digest Auth 401 challenge
    with _MockPrinterServer("prusalink", require_digest=True) as prusa_srv:
        drv = PrusaLinkDriver(
            ip_address="127.0.0.1",
            port=prusa_srv.port,
            api_key="prusa-secret-pass",
            camera_url=f"http://127.0.0.1:{prusa_srv.port}/snapshot.jpg",
        )
        tc = await drv.test_connection()
        assert tc["ok"] is True
        assert "6.1.3" in tc.get("firmware_version", "")

        tel = await drv.get_status()
        assert tel.online is True
        assert tel.state == "RUNNING"
        assert tel.progress_pct == 64
        assert tel.support_badge == "Beta"

        assert (await drv.pause())[0] is True
        assert (await drv.resume())[0] is True
        assert (await drv.stop())[0] is True
        assert prusa_srv.received_actions == ["pause", "resume", "stop"]

        snap = await drv.get_camera_snapshot()
        assert snap is not None and snap.startswith(b"\xff\xd8")

    # 2. OctoPrint with X-Api-Key
    with _MockPrinterServer("octoprint") as octo_srv:
        octo = OctoPrintDriver(
            ip_address="127.0.0.1",
            port=octo_srv.port,
            api_key="octo-test-key",
        )
        tc2 = await octo.test_connection()
        assert tc2["ok"] is True
        tel2 = await octo.get_status()
        assert tel2.online is True
        assert tel2.state == "RUNNING"
        # OctoPrint reports total G-code length (10000mm) in job.filament; at 64% progress extruded is 6400mm!
        assert tel2.filament_used_mm == 6400.0
        assert (await octo.pause())[0] is True
        assert (await octo.stop())[0] is True
        assert "stop" in octo_srv.received_actions


def test_universal_slicer_preset_export_and_ai_guard_non_regression():
    from backend.ai_guard import GEMINI_VISION_MODELS
    from backend.slicer_bridge import export_spools_to_all_slicers

    assert GEMINI_VISION_MODELS[0] == "gemini-3.8-flash"
    assert "gemini-3.5-flash-lite" in GEMINI_VISION_MODELS
    assert "gemini-3.1-flash-lite" in GEMINI_VISION_MODELS
    assert "gemini-2.5-flash" not in GEMINI_VISION_MODELS

    demo_spools = [
        {
            "id": 1,
            "brand": "eSUN",
            "material": "PLA",
            "subtype": "Plus",
            "color_name": "Fire Engine Red",
            "hex": "#DC2626",
            "remaining_g": 845.0,
            "label_weight": 1000.0,
            "effective_cost_per_kg": 69.0,
        },
        {
            "id": 2,
            "brand": "Polymaker",
            "material": "ASA",
            "subtype": "Polylite",
            "color_name": "Galaxy Black",
            "hex": "#18181B",
            "remaining_g": 620.0,
            "label_weight": 1000.0,
            "effective_cost_per_kg": 115.0,
        },
    ]

    with tempfile.TemporaryDirectory() as tmp_appdata:
        res = export_spools_to_all_slicers(
            demo_spools,
            include_remaining_in_name=True,
            appdata_override=Path(tmp_appdata),
        )
        assert res["ok"] is True
        assert res["slicers"]["orcaslicer"]["written"] == 2
        assert res["slicers"]["prusaslicer"]["written"] == 2
        assert res["slicers"]["creality_print"]["written"] == 2

        orca_dir = Path(tmp_appdata) / "OrcaSlicer" / "user" / "default" / "filament"
        assert len(list(orca_dir.glob("*.json"))) == 2
        assert len(list(orca_dir.glob("*.info"))) == 2

        prusa_bundle = Path(res["slicers"]["prusaslicer"]["bundle_path"])
        assert prusa_bundle.is_file()
        ini_txt = prusa_bundle.read_text(encoding="utf-8")
        assert "[filament:" in ini_txt
        assert "1.07" in ini_txt
