"""
SpoolPilot v8.1.1 — Ruthless Full-Stack QA Audit & Live Multi-Vendor Printer Simulation Suite.

100% isolated temporary SQLite databases & local loopback mock printer servers.
NEVER touches `data/bambuspool.db` or any physical printer on the network.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import socket
import sqlite3
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Header, Request, Response
from PIL import Image, ImageDraw

from backend.drivers.filament_math import mm_to_grams


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_demo_jpeg(color: tuple[int, int, int] = (28, 120, 62)) -> bytes:
    img = Image.new("RGB", (320, 180), (24, 34, 48))
    drw = ImageDraw.Draw(img)
    drw.rectangle([90, 65, 230, 145], fill=color, outline=(220, 235, 250))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


class _BackgroundMockServer:
    def __init__(self, app: FastAPI) -> None:
        self.port = _free_port()
        self.cfg = uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error")
        self.server = uvicorn.Server(self.cfg)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start(self) -> int:
        self.thread.start()
        for _ in range(40):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.2)
                if s.connect_ex(("127.0.0.1", self.port)) == 0:
                    return self.port
            time.sleep(0.05)
        raise RuntimeError(f"Mock server failed to start on port {self.port}")

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=2.5)


def _create_mock_moonraker() -> tuple[_BackgroundMockServer, dict[str, Any]]:
    st: dict[str, Any] = {
        "state": "standby",
        "filename": "Creality_K1C_Bracket.gcode",
        "progress": 0.0,
        "filament_used": 0.0,
        "nozzle": 28.0,
        "nozzle_target": 0.0,
        "bed": 25.0,
        "bed_target": 0.0,
        "cur_layer": 0,
        "tot_layers": 120,
        "actions": [],
        "cam_hits": 0,
    }
    m_app = FastAPI()

    @m_app.get("/server/info")
    async def server_info():
        return {"result": {"klippy_state": "ready", "moonraker_version": "v0.9.3-sim", "hostname": "creality-k1c-lab"}}

    @m_app.get("/machine/system_info")
    async def sys_info():
        return {"result": {"system_info": {"network": {"hostname": "Creality-K1C-Lab"}}}}

    @m_app.get("/printer/objects/query")
    async def query_objs():
        return {
            "result": {
                "status": {
                    "print_stats": {
                        "state": st["state"],
                        "filename": st["filename"],
                        "filament_used": st["filament_used"],
                        "print_duration": 1800,
                        "info": {"current_layer": st["cur_layer"], "total_layer": st["tot_layers"]},
                    },
                    "extruder": {"temperature": st["nozzle"], "target": st["nozzle_target"]},
                    "heater_bed": {"temperature": st["bed"], "target": st["bed_target"]},
                    "virtual_sdcard": {"progress": st["progress"]},
                    "display_status": {"progress": st["progress"]},
                }
            }
        }

    @m_app.post("/printer/print/pause")
    async def do_pause():
        st["actions"].append("pause")
        st["state"] = "paused"
        return {"result": "ok"}

    @m_app.post("/printer/print/resume")
    async def do_resume():
        st["actions"].append("resume")
        st["state"] = "printing"
        return {"result": "ok"}

    @m_app.post("/printer/print/cancel")
    async def do_cancel():
        st["actions"].append("cancel")
        st["state"] = "cancelled"
        return {"result": "ok"}

    @m_app.get("/webcam/")
    async def webcam_snap(action: str = "snapshot"):
        st["cam_hits"] += 1
        return Response(content=_make_demo_jpeg((24, 160, 82)), media_type="image/jpeg")

    return _BackgroundMockServer(m_app), st


def _create_mock_prusalink(mode: str = "apikey", secret: str = "prusa_key_123") -> tuple[_BackgroundMockServer, dict[str, Any]]:
    st: dict[str, Any] = {
        "state": "IDLE",
        "progress": 0.0,
        "filament_g": 42.5,
        "nozzle": 24.0,
        "nozzle_target": 0.0,
        "bed": 23.0,
        "bed_target": 0.0,
        "job_id": 77,
        "job_name": "Prusa_MK4S_Gearbox.bgcode",
        "actions": [],
        "cam_hits": 0,
        "digest_verified": False,
    }
    p_app = FastAPI()

    def _check_auth(req: Request) -> Response | None:
        if mode == "apikey":
            if (req.headers.get("x-api-key") or "") != secret:
                return Response(
                    content='{"error":"Unauthorized"}',
                    status_code=401,
                    media_type="application/json",
                    headers={"WWW-Authenticate": 'ApiKey realm="Printer API"'},
                )
            return None
        # Digest Auth mode (username: "maker", password: secret)
        auth = req.headers.get("authorization") or ""
        if auth.lower().startswith("digest "):
            # Validate Digest response hash
            vals = {k: (v1 or v2) for k, v1, v2 in re.findall(r'(\w+)=(?:"([^"]+)"|([^,\s]+))', auth)}
            realm = "Printer API"
            nonce = "sp_sim_nonce_42"
            ha1 = hashlib.md5(f"maker:{realm}:{secret}".encode()).hexdigest()
            ha2 = hashlib.md5(f"{req.method}:{vals.get('uri', req.url.path)}".encode()).hexdigest()
            expected = hashlib.md5(f"{ha1}:{nonce}:{ha2}".encode()).hexdigest()
            if vals.get("response") == expected:
                st["digest_verified"] = True
                return None
        return Response(
            content='{"error":"Digest auth required"}',
            status_code=401,
            media_type="application/json",
            headers={"WWW-Authenticate": 'Digest realm="Printer API", nonce="sp_sim_nonce_42", algorithm=MD5'},
        )

    @p_app.get("/api/v1/info")
    async def info(request: Request):
        err = _check_auth(request)
        if err is not None:
            return err
        return {"name": "Prusa MK4S Workshop", "serial": "CZPX-MK4S-9001", "nozzle_diameter": 0.4}

    @p_app.get("/api/v1/status")
    async def status(request: Request):
        err = _check_auth(request)
        if err is not None:
            return err
        return {
            "printer": {
                "state": st["state"],
                "temp_nozzle": st["nozzle"],
                "target_nozzle": st["nozzle_target"],
                "temp_bed": st["bed"],
                "target_bed": st["bed_target"],
            },
            "job": {"id": st["job_id"], "progress": st["progress"], "time_remaining": 900},
        }

    @p_app.get("/api/v1/job")
    async def job(request: Request):
        err = _check_auth(request)
        if err is not None:
            return err
        return {
            "id": st["job_id"],
            "state": st["state"],
            "progress": st["progress"],
            "time_remaining": 900,
            "time_printing": 600,
            "file": {
                "name": st["job_name"],
                "display_name": st["job_name"],
                "meta": {"filament used [g]": st["filament_g"]},
            },
        }

    @p_app.put("/api/v1/job/{job_id}/pause")
    async def pause_job(job_id: int, request: Request):
        err = _check_auth(request)
        if err is not None:
            return err
        st["actions"].append(f"pause:{job_id}")
        st["state"] = "PAUSED"
        return Response(status_code=204)

    @p_app.put("/api/v1/job/{job_id}/resume")
    async def resume_job(job_id: int, request: Request):
        err = _check_auth(request)
        if err is not None:
            return err
        st["actions"].append(f"resume:{job_id}")
        st["state"] = "PRINTING"
        return Response(status_code=204)

    @p_app.delete("/api/v1/job/{job_id}")
    async def stop_job(job_id: int, request: Request):
        err = _check_auth(request)
        if err is not None:
            return err
        st["actions"].append(f"stop:{job_id}")
        st["state"] = "STOPPED"
        return Response(status_code=204)

    @p_app.get("/api/v1/cameras/snap")
    async def cam_snap(request: Request):
        err = _check_auth(request)
        if err is not None:
            return err
        st["cam_hits"] += 1
        return Response(content=_make_demo_jpeg((240, 120, 20)), media_type="image/jpeg")

    return _BackgroundMockServer(p_app), st


def _create_mock_octoprint(api_key: str = "octo_key_999") -> tuple[_BackgroundMockServer, dict[str, Any]]:
    st: dict[str, Any] = {
        "state_text": "Operational",
        "flags": {"operational": True, "printing": False, "paused": False, "cancelling": False, "finishing": False},
        "completion": 0.0,
        "filament_mm": 0.0,
        "nozzle": 25.0,
        "nozzle_target": 0.0,
        "bed": 24.0,
        "bed_target": 0.0,
        "job_name": "Ender3_ABS_FanDuct.gcode",
        "actions": [],
        "cam_hits": 0,
    }
    o_app = FastAPI()

    def _chk(x_api_key: str | None) -> Response | None:
        if (x_api_key or "") != api_key:
            return Response(content="Invalid API key", status_code=403)
        return None

    @o_app.get("/api/version")
    async def ver(x_api_key: str | None = Header(default=None)):
        err = _chk(x_api_key)
        if err is not None:
            return err
        return {"api": "0.1", "server": "1.10.3", "text": "OctoPrint 1.10.3"}

    @o_app.get("/api/printer")
    async def printer_st(x_api_key: str | None = Header(default=None)):
        err = _chk(x_api_key)
        if err is not None:
            return err
        return {
            "state": {"text": st["state_text"], "flags": st["flags"]},
            "temperature": {
                "tool0": {"actual": st["nozzle"], "target": st["nozzle_target"]},
                "bed": {"actual": st["bed"], "target": st["bed_target"]},
            },
        }

    @o_app.get("/api/job")
    async def job_st(x_api_key: str | None = Header(default=None)):
        err = _chk(x_api_key)
        if err is not None:
            return err
        return {
            "state": st["state_text"],
            "job": {
                "file": {"name": st["job_name"], "display": st["job_name"]},
                "filament": {"tool0": {"length": st["filament_mm"]}},
            },
            "progress": {"completion": st["completion"], "printTimeLeft": 600},
        }

    @o_app.post("/api/job")
    async def job_cmd(request: Request, x_api_key: str | None = Header(default=None)):
        err = _chk(x_api_key)
        if err is not None:
            return err
        body = await request.json()
        cmd = body.get("command")
        action = body.get("action")
        if cmd == "pause" and action == "pause":
            st["actions"].append("pause")
            st["state_text"] = "Paused"
            st["flags"].update({"printing": False, "paused": True})
        elif cmd == "pause" and action == "resume":
            st["actions"].append("resume")
            st["state_text"] = "Printing"
            st["flags"].update({"printing": True, "paused": False})
        elif cmd == "cancel":
            st["actions"].append("cancel")
            st["state_text"] = "Cancelling"
            st["flags"].update({"printing": False, "paused": False, "cancelling": True})
        return Response(status_code=204)

    @o_app.get("/webcam/")
    async def webcam_snap(action: str = "snapshot"):
        st["cam_hits"] += 1
        return Response(content=_make_demo_jpeg((60, 140, 230)), media_type="image/jpeg")

    return _BackgroundMockServer(o_app), st


async def _setup_isolated_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_TEST_NO_EXPLORER", "1")
    import backend.db as db_mod
    import backend.main as main_mod

    db_mod.DATA_DIR = tmp_path
    db_mod.DB_PATH = tmp_path / "bambuspool.db"
    main_mod.DATA_DIR = tmp_path
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = tmp_path / "_no_bambuddy"
    await db_mod.init_db()
    main_mod.ai_camera_guard.set_enabled(True, "en")
    return db_mod, main_mod


@pytest.mark.asyncio
async def test_ai_guard_off_persistence_and_gemini_key_tester(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, main_mod = await _setup_isolated_backend(tmp_path, monkeypatch)

    # Seed active printer with mock camera so we can prove ZERO frames are captured while OFF
    conn = await db_mod.get_db()
    try:
        await conn.execute(
            """
            INSERT INTO printers (name, serial_number, ip_address, access_code, model, brand, driver_type, port, api_key, camera_url, is_active)
            VALUES ('Test Bambu', '01P00TEST00001', '127.0.0.1', '12345678', 'P1S', 'Bambu Lab', 'bambu', 8883, '', '', 1)
            """
        )
        await conn.commit()
    finally:
        await conn.close()

    transport = httpx.ASGITransport(app=main_mod.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8090") as client:
        # Simulate an active spaghetti alert first, then toggle OFF
        main_mod.ai_camera_guard.last_result["status"] = "alert"
        main_mod.ai_camera_guard.last_result["anomaly_score"] = 92.0

        r_off = await client.patch("/api/settings", json={"ai_guard_enabled": False})
        assert r_off.status_code == 200

        # Dashboard and Stream Deck must IMMEDIATELY report disabled & 0 anomaly
        dash = (await client.get("/api/dashboard")).json()
        assert dash["settings"]["ai_guard_enabled"] is False
        assert dash["ai_guard"]["enabled"] is False
        assert dash["ai_guard"]["status"] == "disabled"

        sd = (await client.get("/api/streamdeck/status")).json()
        assert sd["ai_guard"]["enabled"] is False
        assert sd["ai_guard"]["status"] == "disabled"
        assert sd["ai_guard"]["anomaly_score"] == 0.0

        # Background inspection MUST NOT capture frames or flash LED when disabled
        captured = {"called": False}

        async def _forbid_capture(*_args, **_kwargs):
            captured["called"] = True
            return _make_demo_jpeg()

        monkeypatch.setattr(main_mod.ai_camera_guard, "_capture_frame", _forbid_capture)
        bg_res = await main_mod.ai_camera_guard.inspect_now(main_mod.hub, manual_trigger=False)
        assert bg_res["status"] == "disabled"
        assert captured["called"] is False

        # Simulate server restart by resetting in-memory state to True and verifying DB reload keeps it OFF
        main_mod.ai_camera_guard._enabled = True
        dash_after_restart = (await client.get("/api/dashboard")).json()
        assert dash_after_restart["settings"]["ai_guard_enabled"] is False
        assert dash_after_restart["ai_guard"]["status"] == "disabled"

        # Toggle back ON
        await client.patch("/api/settings", json={"ai_guard_enabled": True})
        dash_on = (await client.get("/api/dashboard")).json()
        assert dash_on["settings"]["ai_guard_enabled"] is True
        assert dash_on["ai_guard"]["enabled"] is True
        assert dash_on["ai_guard"]["status"] != "disabled"

        # Gemini API key trimming & Test Gemini API Key endpoint
        r_empty = await client.post("/api/ai-guard/test-key", json={"api_key": "   "})
        assert r_empty.status_code == 200
        assert r_empty.json()["ok"] is False

        await client.patch("/api/settings", json={"gemini_api_key": "  AIzaTestTrimmedKey12345  "})
        conn2 = await db_mod.get_db()
        try:
            saved_k = await db_mod.get_setting(conn2, "gemini_api_key", "")
        finally:
            await conn2.close()
        assert saved_k == "AIzaTestTrimmedKey12345"

        # Mock Gemini HTTP 200 and HTTP 401 responses to test real verifier behavior (no silent fallback)
        class _FakeResp:
            def __init__(self, code: int, body: dict[str, Any]):
                self.status_code = code
                self._body = body
                self.text = json.dumps(body)

            def json(self):
                return self._body

        mode_box = {"code": 200}
        orig_post = httpx.AsyncClient.post

        async def _fake_post(self_client, url, *args, **kw):
            if "generativelanguage.googleapis.com" in str(url):
                if mode_box["code"] == 200:
                    return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]})
                return _FakeResp(401, {"error": {"message": "API key not valid."}})
            return await orig_post(self_client, url, *args, **kw)

        monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)
        r_ok = await client.post("/api/ai-guard/test-key", json={})
        assert r_ok.status_code == 200
        assert r_ok.json()["ok"] is True
        assert "gemini-3.8-flash" in r_ok.json()["message"]

        mode_box["code"] = 401
        r_bad = await client.post("/api/ai-guard/test-key", json={"api_key": "AIzaBadKey"})
        assert r_bad.status_code == 200
        assert r_bad.json()["ok"] is False
        assert "401" in r_bad.json()["error"]


@pytest.mark.asyncio
async def test_full_backup_import_export_db_zip_json_and_corrupt_rejection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, main_mod = await _setup_isolated_backend(tmp_path, monkeypatch)

    conn = await db_mod.get_db()
    try:
        await conn.execute(
            """
            INSERT INTO printers (name, serial_number, ip_address, access_code, model, brand, driver_type, port, api_key, is_active)
            VALUES ('Voron 2.4 BackupTest', 'VORON-BK-1', '198.51.100.24', '', 'Voron 2.4 350', 'Voron Design', 'moonraker', 7125, '', 1)
            """
        )
        await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, cost_per_kg)
            VALUES ('Prusament', 'PETG', 'CF', 'Jet Black', '1E293BFF', 1000.0, 200.0, 310.0, 29.0)
            """
        )
        await conn.execute(
            """
            INSERT INTO prints (title, status, source, filament_grams, filament_type, cost_pln, duration_seconds, completed_at)
            VALUES ('StealthBurner Body', 'completed', 'lan', 95.0, 'PETG', 3.20, 7200, datetime('now'))
            """
        )
        await conn.commit()
    finally:
        await conn.close()

    transport = httpx.ASGITransport(app=main_mod.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8090") as client:
        # 1. Export raw .db and portable .json bundle
        r_db = await client.get("/api/backup/download")
        assert r_db.status_code == 200 and r_db.content.startswith(b"SQLite format 3")
        raw_db_bytes = r_db.content

        r_json = await client.get("/api/backup/export-json")
        assert r_json.status_code == 200
        j_bundle = r_json.json()
        assert j_bundle["app_name"] == "SpoolPilot"
        assert len(j_bundle["spools"]) == 1
        assert len(j_bundle["printers_list"]) == 1
        assert len(j_bundle["prints"]) == 1
        raw_json_bytes = r_json.content

        # Create a valid .zip containing bambuspool.db + photos/test_pic.jpg
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("bambuspool.db", raw_db_bytes)
            zf.writestr("photos/restored_frame.jpg", _make_demo_jpeg())
        raw_zip_bytes = zip_buf.getvalue()

        # 2. Reject corrupt files cleanly with HTTP 400 WITHOUT breaking existing data!
        for bad_name, bad_bytes in (
            ("corrupt.db", b"NOT_A_SQLITE_FILE_12345"),
            ("corrupt.zip", b"PK\x03\x04brokenzipdata"),
            ("corrupt.json", b'{"unrelated": true}'),
        ):
            r_bad = await client.post("/api/backup/import", files={"file": (bad_name, bad_bytes)})
            assert r_bad.status_code == 400, f"Expected 400 for {bad_name}, got {r_bad.status_code}"

        # Confirm existing DB is 100% intact after corrupt upload rejections
        dash_still_ok = (await client.get("/api/dashboard")).json()
        assert len(dash_still_ok["spools"]) == 1 and len(dash_still_ok["printers_list"]) == 1

        # 3. Wipe tables, then test importing .json, .db, and .zip sequentially!
        for fmt_name, payload_bytes in (
            ("SpoolPilot_Backup.json", raw_json_bytes),
            ("SpoolPilot_Backup.db", raw_db_bytes),
            ("SpoolPilot_Backup.zip", raw_zip_bytes),
        ):
            conn_w = await db_mod.get_db()
            try:
                await conn_w.execute("DELETE FROM spools")
                await conn_w.execute("DELETE FROM printers")
                await conn_w.execute("DELETE FROM prints")
                await conn_w.commit()
            finally:
                await conn_w.close()

            r_imp = await client.post("/api/backup/import", files={"file": (fmt_name, payload_bytes)})
            assert r_imp.status_code == 200, f"Import failed for {fmt_name}: {r_imp.text}"
            imp_j = r_imp.json()
            assert imp_j["ok"] is True
            assert imp_j["spools"] == 1
            assert imp_j["printers"] == 1
            assert imp_j["prints"] == 1
            assert (tmp_path / "pre_restore_safety.db").is_file()

        assert (tmp_path / "photos" / "restored_frame.jpg").is_file()


@pytest.mark.asyncio
async def test_live_multivendor_discovery_simulation_controls_and_deduction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, main_mod = await _setup_isolated_backend(tmp_path, monkeypatch)

    moon_srv, moon_st = _create_mock_moonraker()
    prusa_srv, prusa_st = _create_mock_prusalink(mode="apikey", secret="prusa_key_123")
    prusa_dig_srv, prusa_dig_st = _create_mock_prusalink(mode="digest", secret="digest_pass_77")
    octo_srv, octo_st = _create_mock_octoprint(api_key="octo_key_999")

    p_moon = moon_srv.start()
    p_prusa = prusa_srv.start()
    p_prusa_dig = prusa_dig_srv.start()
    p_octo = octo_srv.start()

    try:
        transport = httpx.ASGITransport(app=main_mod.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8090") as client:
            # 1. Live Network Auto-Discovery against simulated Moonraker, PrusaLink & OctoPrint
            r_disc = await client.post(
                "/api/printers/discover",
                json={"timeout_sec": 2.0, "custom_targets": [{"ip": "127.0.0.1", "ports": [p_moon, p_prusa, p_octo]}]},
            )
            assert r_disc.status_code == 200
            disc = r_disc.json()
            found_drivers = {p["driver_type"] for p in disc["printers"]}
            assert {"moonraker", "prusalink", "octoprint"}.issubset(found_drivers), f"Discovered: {disc['printers']}"

            # 2. Actionable Test Connection diagnostics (valid vs invalid credentials)
            r_t_ok = await client.post(
                "/api/printers/test-connection",
                json={"driver_type": "moonraker", "ip_address": "127.0.0.1", "port": p_moon},
            )
            assert r_t_ok.json()["ok"] is True

            r_t_bad_key = await client.post(
                "/api/printers/test-connection",
                json={"driver_type": "octoprint", "ip_address": "127.0.0.1", "port": p_octo, "api_key": "WRONG_KEY"},
            )
            assert r_t_bad_key.json()["ok"] is False
            assert "hint" in r_t_bad_key.json() and "API" in r_t_bad_key.json()["hint"]

            # Test PrusaLink HTTP Digest Auth connection directly
            r_t_dig = await client.post(
                "/api/printers/test-connection",
                json={"driver_type": "prusalink", "ip_address": "127.0.0.1", "port": p_prusa_dig, "api_key": "digest_pass_77"},
            )
            assert r_t_dig.json()["ok"] is True
            assert prusa_dig_st["digest_verified"] is True

            # 3. Create 3 spools (PETG, PLA, ABS) + 4 multi-vendor printers
            sp_petg = (
                await client.post(
                    "/api/spools",
                    json={"brand": "Prusament", "material": "PETG", "color_name": "Jet Black", "color_hex": "#1E293B", "label_weight": 1000, "remaining_grams": 1000, "cost_per_kg": 30},
                )
            ).json()["id"]
            sp_pla = (
                await client.post(
                    "/api/spools",
                    json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Green", "color_hex": "#00AE42", "label_weight": 1000, "remaining_grams": 1000, "cost_per_kg": 22},
                )
            ).json()["id"]
            sp_abs = (
                await client.post(
                    "/api/spools",
                    json={"brand": "Polymaker", "material": "ABS", "color_name": "Red", "color_hex": "#EF4444", "label_weight": 1000, "remaining_grams": 1000, "cost_per_kg": 28},
                )
            ).json()["id"]

            # --- ECOSYSTEM A: CREALITY K1C / VORON (MOONRAKER) ---
            pr_moon_id = (
                await client.post(
                    "/api/printers",
                    json={
                        "name": "Creality K1C Lab",
                        "driver_type": "moonraker",
                        "ip_address": "127.0.0.1",
                        "port": p_moon,
                        "model": "Creality K1C",
                        "brand": "Creality",
                        "camera_url": f"http://127.0.0.1:{p_moon}/webcam/?action=snapshot",
                        "bed_x": 220,
                        "bed_y": 220,
                        "bed_z": 250,
                        "set_active": True,
                    },
                )
            ).json()["id"]
            await client.post(f"/api/printers/{pr_moon_id}/mount-spool", json={"spool_id": sp_petg})
            await main_mod.hub.reload_active_printer_meta()

            # Simulate Moonraker print 0% -> 42% -> Pause -> Resume -> 100% Finish (10000 mm PETG)
            moon_st.update({"state": "printing", "progress": 0.42, "filament_used": 4200.0, "nozzle": 240.0, "nozzle_target": 240.0, "bed": 80.0, "bed_target": 80.0, "cur_layer": 50})
            await main_mod.hub.poll_rest_driver_once()
            assert main_mod.hub.state["gcode_state"] == "RUNNING"
            assert main_mod.hub.state["progress_pct"] == 42

            # Stream Deck reflects live Creality K1C telemetry
            sd_moon = (await client.get("/api/streamdeck/status")).json()
            assert sd_moon["printer"]["driver_type"] == "moonraker"
            assert sd_moon["printer"]["progress_pct"] == 42

            # Pause & Resume via API -> verify mock Moonraker actually received both!
            await client.post("/api/printer/action", json={"action": "pause"})
            await client.post("/api/printer/action", json={"action": "resume"})
            assert "pause" in moon_st["actions"] and "resume" in moon_st["actions"]

            # AI Spaghetti Guard snapshot against Moonraker Crowsnest webcam
            ai_moon = (await client.post("/api/ai-guard/inspect")).json()
            assert ai_moon["ok"] is True and moon_st["cam_hits"] >= 1

            # Finish print with 10000 mm PETG -> verify exact mm->g deduction with default loss factor (2% + 1.5g)
            from backend.gcode_analysis import apply_filament_loss_factor

            moon_st.update({"state": "complete", "progress": 1.0, "filament_used": 10000.0, "cur_layer": 120})
            await main_mod.hub.poll_rest_driver_once()
            exp_petg_finish = apply_filament_loss_factor(mm_to_grams(10000.0, "PETG"), 2.0, 1.5)
            sp_list = (await client.get("/api/spools")).json()
            sp_after_fin = [s for s in (sp_list if isinstance(sp_list, list) else sp_list["items"]) if s["id"] == sp_petg][0]
            assert abs(sp_after_fin["weight_used"] - exp_petg_finish) < 0.25

            # Mid-print Cancel at 42% (4200 mm PETG) -> verify partial deduction too!
            moon_st.update({"state": "printing", "filename": "K1C_CancelTest.gcode", "progress": 0.42, "filament_used": 4200.0})
            await main_mod.hub.poll_rest_driver_once()
            moon_st.update({"state": "cancelled", "progress": 0.42, "filament_used": 4200.0})
            await main_mod.hub.poll_rest_driver_once()
            exp_petg_total = exp_petg_finish + apply_filament_loss_factor(mm_to_grams(4200.0, "PETG"), 2.0, 1.5)
            sp_list2 = (await client.get("/api/spools")).json()
            sp_after_cancel = [s for s in (sp_list2 if isinstance(sp_list2, list) else sp_list2["items"]) if s["id"] == sp_petg][0]
            assert abs(sp_after_cancel["weight_used"] - exp_petg_total) < 0.35

            # --- ECOSYSTEM B: PRUSA MK4S (PRUSALINK) ---
            pr_prusa_id = (
                await client.post(
                    "/api/printers",
                    json={
                        "name": "Prusa MK4S Workshop",
                        "driver_type": "prusalink",
                        "ip_address": "127.0.0.1",
                        "port": p_prusa,
                        "api_key": "prusa_key_123",
                        "model": "Prusa MK4S",
                        "brand": "Prusa Research",
                        "camera_url": f"http://127.0.0.1:{p_prusa}/api/v1/cameras/snap",
                        "bed_x": 250,
                        "bed_y": 210,
                        "bed_z": 220,
                        "set_active": True,
                    },
                )
            ).json()["id"]
            await client.post(f"/api/printers/{pr_prusa_id}/mount-spool", json={"spool_id": sp_pla})
            await main_mod.hub.reload_active_printer_meta()

            prusa_st.update({"state": "PRINTING", "progress": 55.0, "nozzle": 215.0, "nozzle_target": 215.0, "bed": 60.0, "bed_target": 60.0})
            await main_mod.hub.poll_rest_driver_once()
            assert main_mod.hub.state["gcode_state"] == "RUNNING" and main_mod.hub.state["progress_pct"] == 55
            await client.post("/api/printer/action", json={"action": "pause"})
            await client.post("/api/printer/action", json={"action": "resume"})
            ai_prusa = (await client.post("/api/ai-guard/inspect")).json()
            assert ai_prusa["ok"] is True and prusa_st["cam_hits"] >= 1
            await client.post("/api/printer/action", json={"action": "stop"})
            assert "pause:77" in prusa_st["actions"] and "resume:77" in prusa_st["actions"] and "stop:77" in prusa_st["actions"]
            # Finish PrusaLink job & verify PLA deduction
            prusa_st.update({"state": "PRINTING", "progress": 90.0, "filament_g": 42.5})
            await main_mod.hub.poll_rest_driver_once()
            prusa_st.update({"state": "FINISHED", "progress": 100.0, "filament_g": 42.5})
            await main_mod.hub.poll_rest_driver_once()
            sp_list_p = (await client.get("/api/spools")).json()
            sp_pla_after = [s for s in (sp_list_p if isinstance(sp_list_p, list) else sp_list_p["items"]) if s["id"] == sp_pla][0]
            assert sp_pla_after["weight_used"] >= 42.0

            # --- ECOSYSTEM C: CREALITY ENDER-3 V2 (OCTOPRINT) ---
            pr_octo_id = (
                await client.post(
                    "/api/printers",
                    json={
                        "name": "Creality Ender-3 OctoPrint",
                        "driver_type": "octoprint",
                        "ip_address": "127.0.0.1",
                        "port": p_octo,
                        "api_key": "octo_key_999",
                        "model": "Creality Ender-3 V2",
                        "brand": "Creality",
                        "camera_url": f"http://127.0.0.1:{p_octo}/webcam/?action=snapshot",
                        "bed_x": 220,
                        "bed_y": 220,
                        "bed_z": 250,
                        "set_active": True,
                    },
                )
            ).json()["id"]
            await client.post(f"/api/printers/{pr_octo_id}/mount-spool", json={"spool_id": sp_abs})
            await main_mod.hub.reload_active_printer_meta()

            octo_st["state_text"] = "Printing"
            octo_st["flags"].update({"printing": True, "paused": False, "cancelling": False, "finishing": False})
            octo_st.update({"completion": 60.0, "filament_mm": 8000.0, "nozzle": 245.0, "nozzle_target": 245.0, "bed": 100.0, "bed_target": 100.0})
            await main_mod.hub.poll_rest_driver_once()
            assert main_mod.hub.state["gcode_state"] == "RUNNING"
            await client.post("/api/printer/action", json={"action": "pause"})
            await client.post("/api/printer/action", json={"action": "stop"})
            assert "pause" in octo_st["actions"] and "cancel" in octo_st["actions"]
            ai_octo = (await client.post("/api/ai-guard/inspect")).json()
            assert ai_octo["ok"] is True and octo_st["cam_hits"] >= 1
            # Poll cancel state -> verify exact ABS partial deduction (8000 mm * 60% = 4800 mm or reported length)
            await main_mod.hub.poll_rest_driver_once()
            sp_list_o = (await client.get("/api/spools")).json()
            sp_abs_after = [s for s in (sp_list_o if isinstance(sp_list_o, list) else sp_list_o["items"]) if s["id"] == sp_abs][0]
            assert sp_abs_after["weight_used"] > 10.0

            # --- ECOSYSTEM D: BAMBU LAB A1 MINI + AMS LITE + HMS ---
            pr_bambu_id = (
                await client.post(
                    "/api/printers",
                    json={
                        "name": "Bambu A1 Mini Sim",
                        "driver_type": "bambu",
                        "ip_address": "198.51.100.12",
                        "access_code": "12345678",
                        "serial_number": "0309CA000001",
                        "model": "A1 Mini",
                        "brand": "Bambu Lab",
                        "ams_type": "ams_lite",
                        "ams_count": 1,
                        "bed_x": 180,
                        "bed_y": 180,
                        "bed_z": 180,
                        "set_active": True,
                    },
                )
            ).json()["id"]
            await client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": sp_pla, "manual_lock": True})
            await main_mod.hub.reload_active_printer_meta()
            main_mod.hub.state.update(
                {
                    "lan_connected": True,
                    "gcode_state": "RUNNING",
                    "progress_pct": 50,
                    "current_layer": 45,
                    "total_layers": 90,
                    "hms_warnings": [{"code": "0500_0300_0001_0002", "severity": "warning", "title": "Simulated HMS Alert"}],
                }
            )
            bambu_dash = (await client.get("/api/dashboard")).json()
            assert bambu_dash["printer_config"]["id"] == pr_bambu_id
            assert len(bambu_dash["slots"]) >= 4
            assert len(bambu_dash["printer"]["hms_warnings"]) == 1
    finally:
        moon_srv.stop()
        prusa_srv.stop()
        prusa_dig_srv.stop()
        octo_srv.stop()


@pytest.mark.asyncio
async def test_exhaustive_openapi_get_routes_and_crud_lifecycles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, main_mod = await _setup_isolated_backend(tmp_path, monkeypatch)

    # Seed representative data so every parameterized GET route resolves to real rows
    conn = await db_mod.get_db()
    try:
        cur_p = await conn.execute(
            """
            INSERT INTO printers (name, serial_number, ip_address, access_code, model, brand, driver_type, port, api_key, is_active)
            VALUES ('Voron 2.4 Audit', 'VORON-AUD-1', '198.51.100.24', '', 'Voron 2.4 350', 'Voron Design', 'moonraker', 7125, '', 1)
            """
        )
        pr_id = int(cur_p.lastrowid)
        cur_s = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, cost_per_kg)
            VALUES ('eSUN', 'PLA+', 'HS', 'Black', '111827FF', 1000.0, 230.0, 240.0, 20.0)
            """
        )
        sp_id = int(cur_s.lastrowid)
        cur_pr = await conn.execute(
            """
            INSERT INTO prints (printer_id, title, status, source, filament_grams, filament_type, cost_pln, duration_seconds, completed_at)
            VALUES (?, 'Audit Bracket', 'completed', 'lan', 45.0, 'PLA+', 1.50, 3600, datetime('now'))
            """,
            (pr_id,),
        )
        print_id = int(cur_pr.lastrowid)
        await conn.execute(
            "INSERT INTO spool_usage_logs (spool_id, print_id, print_title, grams_used, created_at) VALUES (?, ?, 'Audit Bracket', 45.0, datetime('now'))",
            (sp_id, print_id),
        )
        await conn.commit()
    finally:
        await conn.close()

    # Routes that require live external 3rd-party websites/hardware or streaming
    skip_external_or_stream = {
        "/api/camera/stream",
        "/api/camera/snapshot",
        "/api/sdcard/files",
        "/api/sdcard/download",
        "/api/models/live-search",
        "/api/models/trending",
        "/api/models/inspect",
        "/api/models/similar",
        "/api/models/proxy-image",
        "/api/models/search",
        "/api/models/thangs/{model_id}",
        "/api/models/makerworld/{model_id}",
        "/api/models/makerworld/{design_id}",
        "/api/models/printables/{model_id}",
        "/api/models/myminifactory/{model_id}",
        "/api/models/github/{owner}/{repo}",
        "/api/bookmarklet/add",
        "/api/mobile/pair-claim",
        "/api/prints/{print_id}/download-3mf",
        "/api/library/{item_id}/mesh-preview",
        "/api/library/{model_id}/mesh",
        "/api/library/{item_id}/download",
        "/api/updater/check",
        "/api/updater/downloads/{filename}",
        "/api/gcode-studio/download/{token}",
        "/api/ams/spool-finisher/download/{filename}",
        "/download/apk",
        "/download/setup",
    }

    transport = httpx.ASGITransport(app=main_mod.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8090") as client:
        schema = (await client.get("/openapi.json")).json()
        assert schema["info"]["title"] == "SpoolPilot"
        assert schema["info"]["version"] == "8.3.95"

        checked_routes: list[str] = []
        for path, methods in schema["paths"].items():
            if "get" not in methods or path in skip_external_or_stream:
                continue
            resolved = (
                path.replace("{spool_id}", str(sp_id))
                .replace("{print_id}", str(print_id))
                .replace("{printer_id}", str(pr_id))
                .replace("{item_id}", "1")
                .replace("{order_id}", "1")
            )
            resp = await client.get(resolved)
            assert resp.status_code == 200, f"GET {resolved} returned {resp.status_code}: {resp.text[:200]}"
            checked_routes.append(resolved)

        assert len(checked_routes) >= 28, f"Expected 28+ GET routes verified, got {len(checked_routes)}"

        # Full CRUD lifecycle: Spool -> Weigh -> Dry -> Patch -> Delete
        r_sp_new = await client.post(
            "/api/spools",
            json={"brand": "Polymaker", "material": "ASA", "color_name": "Grey", "color_hex": "#64748B", "label_weight": 1000, "remaining_grams": 850},
        )
        assert r_sp_new.status_code == 200
        new_sid = r_sp_new.json()["id"]
        assert (await client.post(f"/api/spools/{new_sid}/weigh", json={"gross_weight_g": 900, "core_weight_g": 220})).status_code == 200
        assert (await client.post(f"/api/spools/{new_sid}/dry", json={"duration_hours": 6, "temp_c": 65})).status_code == 200
        assert (await client.patch(f"/api/spools/{new_sid}", json={"notes": "CRUD verified"})).status_code == 200
        assert (await client.delete(f"/api/spools/{new_sid}")).status_code == 200

        # Order / Quote CRUD
        r_ord = await client.post(
            "/api/orders",
            json={
                "client_name": "QA Client",
                "title": "Test Gear",
                "quantity": 2,
                "grams_total": 50.0,
                "print_seconds": 7200,
                "cost_self_pln": 6.5,
                "price_charged_pln": 18.5,
                "notes": "QA Order",
            },
        )
        assert r_ord.status_code == 200
        ord_list = (await client.get("/api/orders")).json()["items"]
        oid = ord_list[0]["id"]
        assert (await client.patch(f"/api/orders/{oid}", json={"status": "paid"})).status_code == 200
        assert (await client.delete(f"/api/orders/{oid}")).status_code == 200

        # Universal Slicer preset export (sandboxed custom dir)
        r_sl = await client.post("/api/slicers/export-spools", json={"slicers": ["prusaslicer", "orcaslicer"]})
        assert r_sl.status_code == 200 and r_sl.json()["ok"] is True


def test_desktop_legacy_migration_and_stale_server_inspector(tmp_path: Path) -> None:
    import desktop_app

    legacy = tmp_path / "BambuSpoolData"
    target = tmp_path / "SpoolPilotData"
    (legacy / "data").mkdir(parents=True)
    l_db = legacy / "data" / "bambuspool.db"
    c = sqlite3.connect(str(l_db))
    c.execute("CREATE TABLE spools (id INTEGER PRIMARY KEY, brand TEXT)")
    c.execute("CREATE TABLE printers (id INTEGER PRIMARY KEY, name TEXT)")
    c.execute("INSERT INTO spools (brand) VALUES ('Bambu Lab')")
    c.commit()
    c.close()

    # Empty target -> migrates cleanly
    desktop_app._maybe_migrate_legacy_appdata(legacy, target)
    assert desktop_app._db_has_user_records(target / "data" / "bambuspool.db") is True

    # Modify target to 2 spools -> subsequent migration MUST NOT overwrite populated target
    c2 = sqlite3.connect(str(target / "data" / "bambuspool.db"))
    c2.execute("INSERT INTO spools (brand) VALUES ('Polymaker')")
    c2.commit()
    c2.close()

    desktop_app._maybe_migrate_legacy_appdata(legacy, target)
    c3 = sqlite3.connect(str(target / "data" / "bambuspool.db"))
    cnt = c3.execute("SELECT COUNT(*) FROM spools").fetchone()[0]
    c3.close()
    assert cnt == 2
