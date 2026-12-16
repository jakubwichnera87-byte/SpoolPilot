"""Raspberry Pi HTTP/WS sessions, CLI and restart on a disposable database."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import httpx
import pytest
from starlette.websockets import WebSocketDisconnect

from backend import main, core
from backend.routers import dashboard
from tests._cdp_browser import IsolatedSpoolPilotServer
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

ROOT = Path(__file__).resolve().parents[1]


def test_pi_browser_gate_qr_token_rotation_and_websocket(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    monkeypatch.setenv("SPOOLPILOT_PI", "1")
    monkeypatch.delenv("SPOOLPILOT_ALLOW_LAN_PAIRING", raising=False)
    on_device = True
    for target in [main, core, dashboard]:
        monkeypatch.setattr(target,"_is_local_request",lambda request:on_device)
    with TestClient(main.app, base_url="http://testserver") as client:
        pairs = "/api/mobile/pair-info"
        secret = parse_qs(urlsplit(client.get(pairs).json()["pair_url"]).query)["t"][0]
        on_device = False
        header = {"Authorization": "Bearer " + secret}
        assert client.get("/api/health").json()["pairing_required"]
        assert not client.get("/api/health", headers=header).json()["pairing_required"]
        login = client.get("/")
        assert "pi_control.py pair" in login.text and secret not in login.text
        for path in ["/api/spools","/api/dashboard","/api/settings","/api/backup/export-json",pairs,"/api/mobile/bundle"]:
            assert client.get(path).status_code == 401
        assert client.post("/pi/session", headers={"Authorization":"Bearer old"}).status_code == 401
        assert client.patch("/api/settings",json={"language":"pl"}).status_code == 401
        assert client.get("/api/mobile/pair-claim",params={"t":secret}).json()["paired"]
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws"):
                pass
        result = client.post("/pi/session",headers=header)
        assert result.is_success and "HttpOnly" in result.headers["set-cookie"]
        assert secret not in result.headers["set-cookie"]
        assert client.get("/api/dashboard").json()["pi_server"]["architecture"]
        assert client.get(pairs).is_success
        assert client.get("/api/backup/download",headers={"Origin":"http://192.168.11.3"}).status_code == 401
        with client.websocket_connect("/ws") as stream:
            assert stream.receive_json()["type"] == "state"
        assert client.delete("/pi/session").is_success
        assert client.get("/api/spools").status_code == 401
        assert client.post("/pi/session",headers=header).is_success
        on_device=True
        assert client.post("/api/mobile/pair-rotate").is_success
        on_device=False
        assert client.get("/api/mobile/bundle").status_code == 401
        assert client.get("/api/mobile/bundle",headers=header).status_code == 401


def test_pi_command_line_backup_recovery(tmp_path):
    with IsolatedSpoolPilotServer(tmp_path, extra_env={"SPOOLPILOT_HEADLESS":"1","SPOOLPILOT_PI":"1"}) as server:
        port = str(urlsplit(server.base_url).port)
        def run(*cmd,success=True):
            proc = subprocess.run([sys.executable,str(ROOT/"scripts/pi_control.py"),*cmd,"--port",port],
                                  capture_output=True,text=True,timeout=30)
            assert (proc.returncode==0)==success
            assert "Traceback" not in proc.stderr
            return proc.stdout
        assert "SQLite" in run("status")
        initial = run("pair")
        with httpx.Client(base_url=server.base_url,trust_env=False,timeout=18) as api:
            first = api.post("/api/spools",json={"material":"PLA","brand":"Lab","color_name":"Green",
                             "rgba":"00AE42FF","label_weight":1000,"weight_used":33.45})
            assert first.is_success
            backup = tmp_path / "wyjściowa kopia.db"
            run("backup","--out",str(backup))
            assert backup.is_file()
            if os.name!="nt":
                assert backup.stat().st_mode & 0o077 == 0
            raw=backup.read_bytes()
            run("backup","--out",str(backup),success=False)
            assert backup.read_bytes()==raw
            run("backup","--out",str(tmp_path / "missing" / "new.db"),success=False)
            with sqlite3.connect(backup) as db:
                assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
                assert db.execute("SELECT weight_used FROM spools").fetchone()[0]==33.45
            api.post("/api/spools/1/weigh",json={"gross_weight_g":300}).raise_for_status()
            changed = api.get("/api/spools").json()[0]["weight_used"]
            assert changed != 33.45
            for name,bad in [("bad.db",b"corrupt"),("bad.zip",b"PK"),("bad.json",b"{")]:
                assert api.post("/api/backup/import",files={"file":(name,bad)}).status_code == 400
                assert api.get("/api/spools").json()[0]["weight_used"] == changed
            assert api.post("/api/backup/import",files={"file":("copy.db",raw)}).is_success
            server.stop()
            server.start(reuse_port=True)
            assert run("pair")==initial
            assert api.get("/api/spools").json()[0]["weight_used"] == 33.45
            assert initial != run("rotate")


@pytest.mark.skipif(sys.platform!="linux",reason="Bash installer targets Raspberry Pi OS")
def test_pi_installer_preflight_and_service(tmp_path):
    def run(*args,port="8091",ok=True):
        proc = subprocess.run(["bash","scripts/install_pi.sh",*args],cwd=ROOT,text=True,capture_output=True,
                              env={**os.environ,"SPOOLPILOT_PORT":port,"SPOOLPILOT_DATA_DIR":str(tmp_path/"data")})
        assert (proc.returncode == 0)==ok,proc.stderr
        return proc.stdout
    run("--check")
    unit=run("--print-unit")
    for option in ["SPOOLPILOT_PI=1","SPOOLPILOT_PORT=8091","MemoryMax=512M","CPUQuota=85%","Restart=on-failure"]:
        assert option in unit
    assert "ALLOW_LAN_UI=1" not in unit and "ALLOW_LAN_PAIRING=1" not in unit
    assert not (tmp_path/"data").exists()
    for bad in ["0","65536","-1","bad"]:
        run("--check",port=bad,ok=False)
