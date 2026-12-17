"""Verify the confirmation boundary in the built PC, paired and file:// clients."""
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from tests._cdp_browser import AndroidStaticServer, IsolatedSpoolPilotServer

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "tests/fixtures/backup_preview.json"
MOBILE = ROOT / "android/assets/www/index.html"


def test_phone_review_cancel_pending_changes_and_persistence():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 640}, offline=True)
        page.add_init_script("""window.NativeBridge = {
          hasTestInstallation: () => true, openBackupViaSafPicker: () => { window.picked = true },
          saveStateAsync: data => { window.name = data }, loadState: () => window.name,
          loadPendingOps: () => window.pending || "[]",
          savePendingOps: data => { window.pending = data; return true } };
          localStorage.setItem("spoolpilot_v10_pairing", JSON.stringify({connectionMode:"standalone"}));""")
        page.set_default_timeout(8000)
        tid = page.get_by_test_id
        page.goto(MOBILE.as_uri())
        tid("screen-dashboard").wait_for()

        tid("mob-nav-settings").click()
        tid("test-transfer").wait_for()
        tid("test-backup-picker").click()
        assert page.evaluate("window.picked === true")
        assert not page.evaluate("JSON.parse(window.name || '{}').spools?.length")

        def choose(raw=FILE.read_text()):
            page.evaluate("d => window.onNativeBackupRestored(d)", raw)
            tid("restore-review").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        choose('{"spools": [null]}')
        assert tid("restore-apply").count() == 0
        tid("restore-cancel").click()
        choose()
        assert "876.55" in tid("restore-plan").inner_text()
        tid("restore-materials").locator("summary").click()
        assert "PLA" in tid("restore-materials").inner_text()
        assert "PETG" not in tid("restore-materials").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        tid("restore-cancel").click()
        assert not page.evaluate("JSON.parse(window.name || '{}').spools?.length")
        choose()
        page.evaluate("""window.pending = JSON.stringify([{kind: "spool_create"}])""")
        tid("restore-apply").click()
        page.get_by_role("alert").wait_for()
        assert not page.evaluate("JSON.parse(window.name || '{}').spools?.length")
        tid("restore-cancel").click()
        choose()
        assert tid("restore-apply").is_disabled()
        tid("restore-cancel").click()
        assert page.evaluate("JSON.parse(window.pending).length") == 1
        choose()
        tid("restore-review").get_by_role("checkbox").check()
        tid("restore-apply").click()
        tid("restore-review").wait_for(state="detached")
        assert page.evaluate("window.pending") == "[]"
        page.reload()
        tid("screen-dashboard").wait_for()
        tid("mob-nav-spools").click()
        page.get_by_text("Jade", exact=False).first.wait_for()
        saved = page.evaluate("JSON.parse(window.name)")
        assert saved["archived_spools"][0]["id"] == 9
        assert saved["spools"][0]["weight_used"] == 123.45
        assert saved["slots"][0]["spool"]["id"] == -44
        browser.close()


def test_phone_preserves_existing_printer_list_when_import_has_only_sample_printer():
    playwright = pytest.importorskip("playwright.sync_api")
    printers = [{"id": n, "name": f"Workshop {n}", "serial_number": f"QA{n}"} for n in (1, 2)]
    initial = json.dumps({"printer_config": printers[0], "printers_list": printers})
    sample = FILE.with_name("backup_unconfigured.json").read_text()
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 360, "height": 780}, offline=True)
        page.set_default_timeout(6500)
        page.add_init_script(f'localStorage.setItem("spoolpilot_v10_snapshot", JSON.stringify({initial}));')
        tid = page.get_by_test_id
        page.goto(MOBILE.as_uri())
        tid("screen-dashboard").wait_for()
        page.evaluate("d => window.onNativeBackupRestored(d)", sample)
        tid("restore-apply").click()
        tid("restore-review").wait_for(state="detached")
        restored = page.evaluate('JSON.parse(localStorage.getItem("spoolpilot_v10_snapshot"))')
        assert restored["printer_config"]["serial_number"] == "QA1"
        assert [p["serial_number"] for p in restored["printers_list"]] == ["QA1", "QA2"]
        assert restored["spools"][0]["remaining_g"] == 730
        browser.close()


@pytest.mark.parametrize("paired", [False, True])
def test_review_targets_server_and_requires_two_actions(tmp_path, paired):
    playwright = pytest.importorskip("playwright.sync_api")
    with IsolatedSpoolPilotServer(tmp_path) as server, AndroidStaticServer() as mobile, \
            httpx.Client(base_url=server.base_url, trust_env=False) as api, playwright.sync_playwright() as pw:
        api.patch("/api/settings", json={"language": "pl"}).raise_for_status()
        api.post("/api/spools", json={"material": "ABS"}).raise_for_status()
        token = parse_qs(urlsplit(api.get("/api/mobile/pair-info").json()["pair_url"]).query)["t"][0]
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 360 if paired else 1120, "height": 780})
        page.set_default_timeout(8000)
        tid = page.get_by_test_id
        calls = []
        page.on("request", lambda r: calls.append(r.url) if "/api/backup/" in r.url else None)
        if paired:
            cfg = json.dumps({"pcBaseUrl": server.base_url, "pairToken": token})
            page.add_init_script(f'localStorage.setItem("spoolpilot_v10_pairing", JSON.stringify({cfg}));')
            page.goto(mobile.index_url)
            tid("mob-nav-settings").click()
            page.get_by_text("Importuj kopię JSON").wait_for()
            page.evaluate("d => window.onNativeBackupRestored(d)", FILE.read_text())
        else:
            page.goto(server.base_url)
            tid("nav-settings").click()
            tid("backup-file").set_input_files(FILE)
        tid("restore-preview").wait_for()
        assert not calls
        assert "serwera" in tid("restore-target").inner_text()
        tid("restore-preview").click()
        tid("restore-plan").wait_for()
        assert "876,55" in tid("restore-plan").inner_text()
        tid("restore-materials").locator("summary").click()
        for material in ("ABS", "PLA"):
            assert material in tid("restore-materials").inner_text()
        assert len(calls) == 1 and calls[0].endswith("/preview-json")
        assert api.get("/api/backup/export-json").json()["spools"][0]["material"] == "ABS"
        tid("restore-apply").click()
        tid("restore-review").wait_for(state="detached")
        assert len(calls) == 2 and calls[1].endswith("/apply-json")
        assert any(sp["weight_used"] == 123.45 for sp in api.get("/api/backup/export-json").json()["spools"])
        tid("mob-nav-history" if paired else "nav-history").click()
        page.get_by_text("Sample", exact=True).first.wait_for()
        browser.close()


def test_manual_update_check_uses_public_test_releases_only(tmp_path):
    from scripts.build_apk_linux import _inject_build_meta_into_staged_html
    test_apk = tmp_path / "test.html"
    test_apk.write_bytes(MOBILE.read_bytes())
    _inject_build_meta_into_staged_html(test_apk, "test")
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 700})
        page.set_default_timeout(6500)
        requests = []

        def fake_github(route):
            requests.append(route.request)
            route.fulfill(json=[
                {"tag_name": "v99.0.0", "published_at": "2026-12-20"},
                {"tag_name": "test-98.0.0-abcdef1", "prerelease": True, "published_at": "2026-12-16"},
            ], headers={"Access-Control-Allow-Origin": "*"})

        page.route("https://api.github.com/**", fake_github)
        page.goto(test_apk.as_uri())
        page.get_by_test_id("mob-nav-settings").click()
        assert not requests
        page.get_by_test_id("btn-check-updates").click()
        panel = page.get_by_test_id("test-updates")
        panel.get_by_text("TEST 98.0.0", exact=False).wait_for()
        assert len(requests) == 1 and "authorization" not in requests[0].headers
        assert "v99" not in panel.inner_text()
        assert not page.get_by_test_id("select-update-channel").count()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


def test_production_android_uses_stable_release_by_default():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 320, "height": 700})
        page.set_default_timeout(6500)
        requests = []

        def fake_github(route):
            requests.append(route.request)
            route.fulfill(json={"tag_name": "v99.0.0", "prerelease": False, "assets": []},
                          headers={"Access-Control-Allow-Origin": "*"})

        page.route("https://api.github.com/**", fake_github)
        page.goto(MOBILE.as_uri())
        page.get_by_test_id("mob-nav-settings").click()
        assert page.get_by_test_id("select-update-channel").input_value() == "stable"
        assert not requests
        page.get_by_test_id("btn-check-updates").click()
        page.get_by_text("v99.0.0", exact=False).first.wait_for()
        assert len(requests) == 1 and requests[0].url.endswith("/releases/latest")
        assert "authorization" not in requests[0].headers
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


@pytest.mark.parametrize("lang,notice", [
    ("pl", "Drukarka ma nierozliczony wydruk"),
    ("en", "A printer still has an unfinished job"),
])
def test_pending_print_explains_restore_block_after_offline_restart(tmp_path, lang, notice):
    import sqlite3

    playwright = pytest.importorskip("playwright.sync_api")
    with IsolatedSpoolPilotServer(tmp_path) as server, playwright.sync_playwright() as pw:
        httpx.patch(server.base_url + "/api/settings", json={"language": lang}, trust_env=False).raise_for_status()
        with sqlite3.connect(server.db_path) as db:
            pid = db.execute("INSERT INTO printers (name,serial_number) VALUES ('Saved','QA-OFFLINE')").lastrowid
            db.execute("INSERT INTO prints (printer_id,title,status,active_feed_json) "
                       "VALUES (?,'Offline','printing','{}')", (pid,))
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 360, "height": 720})
        page.set_default_timeout(8000)
        page.goto(server.base_url)
        tid = page.get_by_test_id
        tid("mob-nav-settings").click()
        tid("backup-file").set_input_files(FILE)
        tid("restore-preview").click()
        tid("restore-review").get_by_text(notice).wait_for()
        assert tid("restore-plan").count() == 1 and tid("restore-apply").count() == 0
        tid("restore-cancel").click()
        assert not (server.data_dir / "pre_restore_safety.db").exists()
        browser.close()
