"""Regression cases for history-only assignment and A1 planning on both built clients."""
import json
from pathlib import Path
import sqlite3

import httpx
import pytest

from tests._cdp_browser import IsolatedSpoolPilotServer

ROOT = Path(__file__).resolve().parents[1]


def test_standalone_history_assignment_and_planner_survive_reload():
    pw = pytest.importorskip("playwright.sync_api")
    snapshot = {
        "settings": {"language": "pl"},
        "printer_config": {"name": "A1 Mini", "model": "N1", "serial_number": "030000000000001"},
        "slots": [dict(ams_id=0, slot_id=0, title="A1", spool_id=6, manual_lock=True)],
        "spools": [dict(id=6, brand="Bambu Lab", material="PLA", subtype="Basic", color_name="#FEC600",
                        rgba="FEC600FF", remaining_g=110, weight_used=890, label_weight=1000, core_weight=250)],
        "prints": [
            dict(id=45, title="Two slots", status="completed", filament_grams=50, planned_grams=90, duration_seconds=90,
                 slot_breakdown=[dict(spool_id=6, grams=20, filament_type="PETG"), dict(spool_id=6, grams=30, filament_type="PLA")]),
            dict(id=44, title="History", status="completed", filament_grams=13.7, duration_seconds=60,
                 slot_breakdown=[dict(spool_id=None, ams_id=0, slot_id=0, grams=13.7)]),
        ],
    }
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 360, "height": 800}, offline=True)
        page.add_init_script('''window.NativeBridge = { startMqtt: () => {}, saveStateAsync: data => { window.name = data }, loadState: () => window.name };
            localStorage.setItem("spoolpilot_v10_pairing", JSON.stringify({connectionMode:"standalone"}));''')
        page.set_default_timeout(6000)
        tid = page.get_by_test_id
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        tid("screen-dashboard").wait_for()
        page.evaluate("d => window.onNativeBackupRestored(JSON.stringify(d))", snapshot)
        tid("restore-apply").click()
        payload = json.loads((ROOT / "tests/fixtures/mqtt_ams_telemetry.json").read_text())["material_conflict"]
        page.evaluate("d => window.onNativeMqttMessage(JSON.stringify(d))", payload)
        tid("slot-warning").first.wait_for()
        assert "PETG" in tid("slot-warning").first.inner_text()
        assert "PLA" in tid("slot-warning").first.inner_text()
        assert "bez przypisanej" in tid("slot-warning").last.inner_text()
        assert tid("slot-warning").count() == 2
        tid("mob-nav-history").click()
        tid("filter-review").click()
        assert "90.00 g" in tid("review-reason").inner_text()
        assert tid("history-print-row").count() == 1
        tid("btn-expand-print").first.click()
        assert "PETG / PLA" in tid("material-conflict").inner_text()
        plan = tid("repeat-plan")
        plan.locator("summary").click()
        assert "2×" in tid("repeat-capacity").inner_text()
        plan.locator("input").first.fill("3")
        assert "50.00 g" in plan.inner_text() and "Brakuje" in plan.inner_text()
        page.get_by_role("button", name="Bez szpuli", exact=True).click()
        tid("btn-expand-print").click()
        assign = tid("history-assignment")
        assign.locator("summary").click()
        assign.locator("select").select_option("6")
        assign.get_by_role("button").click()
        tid("history-print-row").wait_for(state="detached")
        # A file: reload need not preserve Chromium's localStorage namespace.
        # Check both copies, then exercise a cold start with only the native file.
        assert page.evaluate("localStorage.spoolpilot_v10_snapshot === NativeBridge.loadState()")
        page.evaluate("localStorage.removeItem('spoolpilot_v10_snapshot')")
        page.reload()
        tid("screen-dashboard").wait_for()
        tid("mob-nav-spools").click()
        tid("btn-spool-stats").click()
        assert "Sunflower Yellow" in page.get_by_role("dialog").inner_text()
        assert tid("usage-row").count() == 2
        assert "63.70 g" in tid("usage-summary").inner_text()
        stored = page.evaluate("JSON.parse(NativeBridge.loadState())")
        assert stored["spools"][0]["remaining_g"] == 110
        item = stored["prints"][1]["slot_breakdown"][0]
        assert item["spool_id"] is None and item["history_spool_id"] == 6
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
        browser.close()


def test_pc_multi_spool_correction_ui_preserves_second_color(tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    with IsolatedSpoolPilotServer(tmp_path) as server, httpx.Client(base_url=server.base_url, trust_env=False) as api:
        api.patch("/api/settings", json={"language": "pl"}).raise_for_status()
        ids = [api.post("/api/spools", json=dict(color_name=name, rgba=rgba)).json()["id"]
               for name, rgba in [("Red", "C12E1FFF"), ("Green", "00AE42FF")]]
        with sqlite3.connect(server.db_path) as db:
            pid = db.execute("""INSERT INTO prints (title, status, source, filament_grams, slot_breakdown_json)
                VALUES ('Color QA','completed','manual',0,?)""", (json.dumps([]),)).lastrowid
        api.post(f"/api/prints/{pid}/correct-usage", json={
            "entries": [dict(spool_id=i, grams=g) for i, g in zip(ids, [20, 33])]}).raise_for_status()
        with pw.sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            page = browser.new_page()
            page.set_default_timeout(8000)
            page.goto(server.base_url)
            page.get_by_test_id("nav-history").click()
            page.get_by_test_id("btn-expand-print").click()
            page.get_by_role("button", name="Popraw gramy").click()
            dialog = page.get_by_role("dialog")
            assert dialog.locator("input").count() == 2
            dialog.get_by_label("Red", exact=False).fill("22.15")
            dialog.get_by_role("button", name="Zapisz").click()
            dialog.wait_for(state="detached")
            browser.close()
        saved = api.get(f"/api/prints/{pid}").json()
        assert {row["spool_id"]: row["grams"] for row in saved["slot_breakdown"]} == {ids[0]: 22.15, ids[1]: 33}


def test_standalone_dryer_after_sleep_and_cancellation():
    """A long name must not hide the timer, actions or the timestamp at 320px."""
    from datetime import datetime, timezone

    pw = pytest.importorskip("playwright.sync_api")
    snapshot = {
        "settings": {"language": "pl"},
        "spools": [dict(id=6, brand="Bambu Lab", material="PLA", subtype="Basic", color_name="Żółty_" * 24,
                        rgba="FEC600FF", remaining_g=110, weight_used=890, label_weight=1000, core_weight=250)],
    }
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width":320,"height":700}, offline=True, timezone_id="Europe/Warsaw")
        page.clock.install(time=datetime(2026, 3, 29, 0, 50, tzinfo=timezone.utc))
        page.add_init_script('''window.NativeBridge = { startMqtt: () => {}, saveStateAsync: s => { window.name=s }, loadState: () => window.name };
            localStorage.setItem("spoolpilot_v10_pairing", JSON.stringify({connectionMode:"standalone"}));''')
        page.set_default_timeout(5000)
        tid = page.get_by_test_id
        button = lambda name: page.get_by_role("button", name=name, exact=True)
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        tid("screen-dashboard").wait_for()
        page.evaluate("d => window.onNativeBackupRestored(JSON.stringify(d))", snapshot)
        tid("restore-apply").click()
        tid("mob-nav-spools").click()
        for attempt in range(2):
            tid("spools-sub-inventory").click()
            button("Susz").click()
            modal = page.get_by_role("dialog")
            mins = modal.locator('input[type="number"]').last
            mins.fill("0")
            button("Włącz minutnik").click()
            assert modal.is_visible()
            mins.fill("15")
            button("Włącz minutnik").click()
            tid("spools-sub-drying").click()
            row = tid("dryer-session")
            assert "15 min" in row.inner_text() and "03:05" in row.inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
            if attempt == 0:
                button("Anuluj bez zapisu").click()
                assert tid("drying-row").count() == 0
            else:
                page.clock.fast_forward(17 * 60 * 1000)
                tid("drying-row").wait_for()
                assert tid("drying-row").count() == 1 and "15 min" in tid("drying-row").inner_text()
                assert tid("dryer-session").count() == 0
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
        browser.close()
