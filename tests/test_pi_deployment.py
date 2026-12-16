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
        # A browser on the Pi must never download a Windows update.
        check = client.get("/api/updater/check?force=true").raise_for_status().json()
        assert check["manual_update"] and check["skipped"] and not check["update_available"]
        assert client.post("/api/updater/install-windows", json={"dry_run": True}).status_code == 409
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


@pytest.mark.parametrize("locale,labels", [("pl-PL", ["Połącz", "Connect"]), ("en-US", ["Connect", "Połącz"])])
def test_pi_sign_in_switches_language_without_exposing_key(locale, labels):
    from backend.pi_server import sign_in_page
    runtime = pytest.importorskip("playwright.sync_api")
    with runtime.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 650}, locale=locale)
        page.route("**/pi/session", lambda route: route.fulfill(status=401))
        page.route("http://server/", lambda route: route.fulfill(
            status=200, body=sign_in_page().body, content_type="text/html; charset=utf-8"))
        page.goto("http://server/")
        page.fill("#key", "local-test-key")
        for label in labels:
            page.get_by_role("button", name=label, exact=True).click()
            alert = page.get_by_role("alert")
            runtime.expect(alert).to_have_text("Check your pairing key." if label == "Connect" else "Sprawdź klucz parowania.")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert "local-test-key" not in page.content() + page.url
            page.locator("#lang").click()
        browser.close()


def test_paired_phone_loads_protected_thumbnail_without_url_key(tmp_path):
    """Android images have no browser session. Only the paired origin gets a header."""
    from tests._cdp_browser import AndroidStaticServer
    from urllib.parse import urlencode
    import io
    from PIL import Image
    runtime = pytest.importorskip("playwright.sync_api")
    with IsolatedSpoolPilotServer(tmp_path, extra_env={"SPOOLPILOT_PI":"1"}) as server, AndroidStaticServer() as mobile:
        with httpx.Client(base_url=server.base_url, trust_env=False) as api:
            token = parse_qs(urlsplit(api.get("/api/mobile/pair-info").json()["pair_url"]).query)["t"][0]
        with sqlite3.connect(server.db_path) as db:
            db.execute("INSERT INTO prints (title, status, source, filament_grams, thumbnail_file) VALUES ('Pi Image','completed','manual',3,'sample.png')")
        png = io.BytesIO()
        Image.new("RGB", (43, 21), "#00AE42").save(png, "PNG")
        with runtime.sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width":390, "height":800})
            seen = []

            def media(route):
                request = route.request
                valid = request.headers.get("authorization") == "Bearer " + token
                seen.append((valid, request.url == server.base_url + "/thumbnails/sample.png"))
                route.fulfill(status=200 if valid else 401, content_type="image/png",
                              headers={"Access-Control-Allow-Origin":"*"}, body=png.getvalue() if valid else b"")

            page.route("**/thumbnails/sample.png*", media)
            page.goto(mobile.index_url)
            page.wait_for_function("typeof window.onNativeQrScanned === 'function'")
            page.evaluate("uri=>window.onNativeQrScanned(uri)", "spoolpilot://pair?" + urlencode({"lan":server.base_url,"t":token}))
            page.wait_for_timeout(1700)
            page.get_by_test_id("mob-nav-history").click()
            row = page.get_by_test_id("history-print-row").filter(has_text="Pi Image")
            row.wait_for(timeout=10000)
            page.wait_for_function("document.querySelector('[data-testid=history-print-row] img')?.naturalWidth === 43", timeout=6000)
            assert seen and all(auth and clean for auth, clean in seen)
            page.get_by_test_id("mob-nav-dashboard").click()
            browser.close()


def test_pi_settings_offer_manual_server_update_in_both_languages(tmp_path):
    runtime = pytest.importorskip("playwright.sync_api")
    with IsolatedSpoolPilotServer(tmp_path, extra_env={"SPOOLPILOT_HEADLESS":"1", "SPOOLPILOT_PI":"1"}) as server, \
            runtime.sync_playwright() as pw, httpx.Client(base_url=server.base_url, trust_env=False) as api:
        browser = pw.chromium.launch()
        for language, guide in (("pl", "RASPBERRY_PI_3B.md"), ("en", "RASPBERRY_PI_EN.md")):
            api.patch("/api/settings", json={"language": language}).raise_for_status()
            page = browser.new_page(viewport={"width": 1240, "height": 800})
            page.set_default_timeout(7000)
            page.goto(server.base_url)
            tid = page.get_by_test_id
            tid("nav-settings").click()
            tid("pi-status").wait_for()
            if tid("test-updates").count():
                # On the isolated portable channel the TEST release panel is intentional.
                assert api.get("/api/updater/status").json()["installed_channel"] == "test"
            else:
                section = tid("pi-updates")
                assert section.locator("a").get_attribute("href").endswith("/docs/" + guide)
                assert "install_pi.sh" in section.inner_text()
                assert not tid("select-update-channel").count()
            assert not tid("chk-close-to-tray").count()
            page.close()
        browser.close()
