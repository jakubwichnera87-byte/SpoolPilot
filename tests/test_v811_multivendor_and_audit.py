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
