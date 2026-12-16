"""Public HTTP contracts. No live account, registry, installer or broadcast traffic."""
import sqlite3
import sys
from urllib.parse import parse_qs, urlsplit
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient
import pytest

from backend import core
from backend.main import app
from backend.routers import lan, settings, sync
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db


@pytest.fixture
def local(tmp_path, monkeypatch):
    db = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        yield api, db


def test_qr_rotate_and_sqlite_file(local, tmp_path):
    api, db = local
    base = "/api/mobile/"
    def token(response):
        return parse_qs(urlsplit(response.json()["pair_url"]).query)["t"][0]
    old = token(api.get(base+"pair-info"))
    current = token(api.post(base+"pair-rotate"))
    assert old != current
    assert api.get(base+"pair-claim",params={"t":old}).status_code == 403
    paired = api.get(base+"pair-claim",params={"t":current,"lang":"pl"}).json()
    assert paired["paired"] and paired["bundle"]
    backup = api.get("/api/backup/download")
    assert backup.status_code == 200 and backup.content.startswith(b"SQLite format 3")
    snapshot = tmp_path / "test-copy.sqlite"
    snapshot.write_bytes(backup.content)
    with sqlite3.connect(snapshot) as copy:
        assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert copy.execute("SELECT COUNT(*) FROM printers").fetchone()[0] == 1
    assert not list((db.parent/"temp").glob("bambuspool_backup_*.db"))


@pytest.mark.parametrize("channel,sha,suffix,package", [
    ("test", "b43f755e8f20", "/tag/test-{version}-b43f755", "app.bambuspool.test"),
    ("test", "", "", "app.bambuspool.test"),
    ("stable", "", "/latest", "app.bambuspool"),
])
def test_pairing_camera_targets_the_installed_channel(local, monkeypatch, channel, sha, suffix, package):
    api, _ = local
    monkeypatch.setattr(sync, "get_installed_build_info", lambda _v: {"channel": channel, "commit_sha": sha})
    info = api.get("/api/mobile/pair-info").raise_for_status().json()
    expected = "https://github.com/jakubwichnera87-byte/SpoolPilot/releases" + suffix.format(version=info["version"])
    assert info["apk_url"] == expected
    page = api.get("/pair?" + urlsplit(info["pair_url"]).query).raise_for_status().text
    assert f'href="{expected}"' in page
    assert f"package={package};end" in page
    if channel == "test":
        assert "package=app.bambuspool;end" not in page
        assert "/releases/latest" not in page


def test_remote_mode_and_bad_server_ports(local, monkeypatch):
    api, _ = local
    url = "/api/desktop/mode"
    for address in ("http://host:99999","host:abc","host:0","http://bad name:8090","ws://printer"):
        res = api.post(url,json={"mode":"remote","remote_url":address})
        assert res.status_code == 400
        assert api.post("/api/desktop/test-remote",json={"url":address}).json()["ok"] is False
    assert api.get(url).json()["mode"] == "local"
    addr = "http://[::1]:8091"
    saved = api.post(url,json={"mode":"remote","remote_url":addr+"/path","tailscale_url":"pc.lan:8091"})
    assert saved.json()["remote_url"] == addr
    assert api.get(url).json()["tailscale_url"] == "http://pc.lan:8091"
    assert api.post(url,json={"mode":"local"}).json()["mode"] == "local"
    probe = Mock(return_value={"ok":True,"version":"test"})
    monkeypatch.setattr("backend.services.desktop_mode.probe_remote_server",probe)
    assert api.post("/api/desktop/test-remote",json={"url":addr}).json()["ok"]
    probe.assert_called_once_with(addr,"",4.0)


def test_update_and_explorer_adapters_never_install(local, monkeypatch):
    api, db = local
    installer = AsyncMock(return_value={"ok":True,"dry_run":True})
    monkeypatch.setattr(settings, "install_windows_update", installer)
    url = "/api/updater/install-windows"
    assert api.post(url,json={"dry_run":True,"download_url":"https://invalid.example/test.exe"}).is_success
    assert installer.await_args.kwargs["dry_run"] and installer.await_args.kwargs["force_download_url"] is None
    installer.return_value = {"ok":False,"blocked":True,"error":"Busy"}
    assert api.post(url,json={"dry_run":True}).status_code == 400
    dest = db.parent / "downloads"
    dest.mkdir(exist_ok=True)
    (dest/"qa.apk").write_bytes(b"fixture")
    for name,status in [("qa.apk",200),("missing.exe",404),("qa.txt",400)]:
        result = api.get("/api/updater/downloads/"+name)
        assert result.status_code == status
        if status == 200:
            assert result.content == b"fixture"
    reveal = Mock(return_value={"ok":True})
    monkeypatch.setattr(settings,"reveal_path_in_windows_explorer",reveal)
    assert api.post("/api/system/reveal-path",json={"path":str(dest)}).is_success
    reveal.assert_called_once()
    assert api.get("/api/desktop/autostart").json()["ok"]
    if sys.platform != "win32":
        assert not api.post("/api/desktop/autostart",json={"enabled":True}).json()["supported"]


def test_fleet_switch_remove_and_discovery(local, monkeypatch):
    api, db = local
    discovery = AsyncMock(return_value=[{"name":"Lab","model":"A1","serial_number":"QA2"}])
    monkeypatch.setattr(lan,"discover_bambu_lan_printers",discovery)
    assert api.post("/api/lan/discover?timeout_s=.4").json()["discovered"][0]["model"]=="A1"
    assert api.post("/api/lan/discover?timeout_s=.1").status_code == 422
    discovery.assert_awaited_once()
    for path in ("presets","catalog"):
        assert api.get("/api/hardware/"+path).json()
    url = "/api/printers"
    assert api.delete(url+"/1").status_code == 400
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO printers(name,model,serial_number,is_active) VALUES ('Second','A1','QA2',0)")
    for pid in (2,1):
        assert api.post(f"{url}/{pid}/activate").is_success
        assert [p["id"] for p in api.get(url).json()["items"] if p["is_active"]] == [pid]
    assert api.delete(url+"/2").is_success
    assert len(api.get(url).json()["items"])==1
    assert api.post(url+"/2/activate").status_code == 404
    assert api.post(url+"/sync-cloud").status_code==400


def test_cloud_fallback_and_account_lifecycle(local, monkeypatch):
    api, db = local
    base = "/api/cloud/"
    sess = "/api/mobile/cloud-session"
    assert not api.get(sess).json()["authenticated"]
    assert api.get(base+"devices").json() == {"devices":[]}
    assert api.get(base+"slicer-settings").json()["filament"] == []
    tasks = AsyncMock(return_value={"ok":True,"spools_deducted":0})
    fm = AsyncMock(return_value={"ok":True,"imported":0})
    monkeypatch.setattr(sync, "sync_cloud_tasks",tasks)
    monkeypatch.setattr(sync, "sync_cloud_filament_manager",fm)
    assert api.post(base+"sync").json()["cloud_filament_manager"]["ok"]
    fm.assert_awaited_once()
    assert api.post(base+"import-full-history").is_success
    assert tasks.await_count == 2
    monkeypatch.setattr(sync,"login_request",AsyncMock(return_value={"status":"verify"}))
    assert api.post(base+"login",json={"email":"qa@example.invalid","password":"demo"}).json()["status"] == "verify"
    for method,mode in [("verify_email_code","email"),("verify_totp_code","tfa")]:
        verifier = AsyncMock(return_value={"status":"error","error":"expired"})
        monkeypatch.setattr(sync,method,verifier)
        assert api.post(base+"verify",json={"code":"000000","mode":mode}).json()["error"] == "expired"
        verifier.assert_awaited_once()
    validate = AsyncMock(return_value={"valid":False})
    monkeypatch.setattr(sync,"validate_and_get_uid",validate)
    assert api.post(base+"token",json={"token":"bad"}).status_code == 400
    assert not api.get(sess).json()["authenticated"]
    monkeypatch.setattr(core,"_auto_import_bound_cloud_printers",AsyncMock(return_value=0))
    monkeypatch.setattr(sync.hub,"force_reconnect",AsyncMock())
    validate.return_value={"valid":True,"uid":"fixture"}
    try:
        assert api.post(base+"token",json={"token":"fixture"}).json()["status"] == "ok"
        assert api.get(sess).json()["authenticated"]
        monkeypatch.setattr(sync,"get_bound_devices",AsyncMock(return_value=[]))
        assert api.post("/api/printers/sync-cloud").is_success
    finally:
        assert api.post(base+"logout").is_success
    assert not api.get(sess).json()["authenticated"]
