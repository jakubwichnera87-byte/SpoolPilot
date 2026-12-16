"""Print and read local QR labels using the actual Android single-file bundle."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

ROOT = Path(__file__).resolve().parents[1]
LABELS = json.loads((ROOT / "tests/fixtures/spool_labels.json").read_text())


def test_label_survives_server_replay_and_backup(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    first = LABELS["first"]
    with TestClient(app) as api:
        op = dict(kind="spool_create", op_id="identity1", client_temp_id=first["id"], spool_data=first)
        payload = {"ops": [op]}
        assert api.post("/api/mobile/sync-ops", json=payload).json()["applied"] == 1
        assert api.post("/api/mobile/sync-ops", json=payload).json()["skipped_duplicates"] == 1
        for rows in [api.get("/api/spools").json(), api.get("/api/backup/export-json").json()["spools"]]:
            spool, = rows
            assert spool["id"] > 0 and spool["client_uuid"] == first["client_uuid"]
            assert spool["cost_per_kg"] == 0


@pytest.mark.parametrize("language,width,paper", [("pl", 320, "roll"), ("en", 780, "a4")])
def test_export_to_offline_photo_lookup(tmp_path, language, width, paper):
    runtime = pytest.importorskip("playwright.sync_api")
    with runtime.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 720}, offline=True)
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        snapshot = {"settings": {"language": language}, "spools": list(LABELS.values())}
        page.add_init_script('localStorage.spoolpilot_v10_snapshot = JSON.stringify(' + json.dumps(snapshot) + ')')
        page.add_init_script('window.NativeBridge = {saveExportViaSafPicker: (n,m,text) => {window.saved=text}}')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        tid = page.get_by_test_id
        tid(("mob-" if width < 768 else "") + "nav-spools").click()
        tid("labels-open").click()
        tid("label-paper").select_option(paper)
        tid("label-select-29").uncheck()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        tid("label-save").click()
        html = page.evaluate("window.saved")
        assert "private-" not in html and "b56521" not in html and "<script" not in html
        output = browser.new_page(offline=True)
        output.set_content(html)
        assert output.locator("article").count() == 1
        code = output.locator("code").inner_text()
        assert code.startswith("SP-")
        image = tmp_path / "scan.png"
        output.locator("img").screenshot(path=image)
        page.keyboard.press("Escape")
        page.evaluate("window.onNativeSpoolScanned(29)")
        runtime.expect(tid("roll-search")).to_have_value("#29")
        assert tid("inventory-roll").count() == 1
        page.evaluate("window.mobTab('history')")
        tid("screen-history").wait_for()
        page.evaluate("window.openQrScannerModal('spool')")
        tid("input-qr-manual-link").fill("spoolpilot://pair?lan=http://192.0.2.1&t=invalid")
        tid("btn-qr-claim-manual").click()
        assert tid("qr-scanner-modal").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        tid("qr-photo").set_input_files(image)
        runtime.expect(tid("roll-search")).to_have_value(code)
        assert tid("roll-metres").count() == 1
        tid("scan-label").click()
        tid("qr-scanner-modal").wait_for()
        page.evaluate("window.handleAndroidBack()")
        tid("qr-scanner-modal").wait_for(state="detached")
        assert not errors
        assert not page.evaluate("localStorage.spoolpilot_v10_pending_ops && JSON.parse(localStorage.spoolpilot_v10_pending_ops).length")
        browser.close()
