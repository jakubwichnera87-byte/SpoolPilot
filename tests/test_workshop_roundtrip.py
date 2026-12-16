"""One real backend, two independent browsers and a networked printer emulator."""
import sqlite3
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from tests._cdp_browser import AndroidStaticServer
from tests.test_printer_runtime import eventually, machine  # noqa: F401


def test_two_screens_outage_and_single_debit(machine):
    playwright = pytest.importorskip("playwright.sync_api")
    api, emu, cfg, server = machine

    def post(path, **data):
        result = api.post("/api/" + path, json=data)
        assert result.is_success, result.text
        return result.json()

    def dashboard():
        return api.get("/api/dashboard").json()["printer"]

    assert api.patch("/api/settings", json={"ignore_ams_rfid": True}).is_success
    ids = []
    for i, color in enumerate(("#00AE42", "#161616")):
        spool = post("spools", brand="Lab", material="PLA", color_name=f"Reference {i}",
                     color_hex=color, label_weight=1000, weight_used=100)
        ids.append(spool["id"])
        post("slots/assign", ams_id=0, slot_id=i, spool_id=spool["id"], manual_lock=True)

    def totals():
        with sqlite3.connect(server.data_dir / "bambuspool.db") as conn:
            used = conn.execute("SELECT weight_used FROM spools WHERE id IN (?,?) ORDER BY id", ids).fetchall()
            history = conn.execute("SELECT status, filament_grams, grams_deducted FROM prints").fetchall()
            assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            return [row[0] for row in used], history

    assert totals() == ([100, 100], [])
    pair_url = api.get("/api/mobile/pair-info").json()["pair_url"]
    qr = "spoolpilot://pair?" + urlencode({"lan": server.base_url, "t": parse_qs(urlsplit(pair_url).query)["t"][0]})
    with AndroidStaticServer() as mobile, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        pc = browser.new_page(viewport={"width": 1366, "height": 768})
        phone = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        exceptions = []
        for page in [pc, phone]:
            page.set_default_timeout(18000)
            page.on("pageerror", lambda exc: exceptions.append(str(exc)))
        pc.goto(server.base_url)
        phone.goto(mobile.index_url)
        phone.wait_for_function("typeof window.onNativeQrScanned === 'function'")
        phone.evaluate("value => window.onNativeQrScanned(value)", qr)
        phone.get_by_text(cfg["name"], exact=True).first.wait_for()
        post("lan/sdcard/print", remote_path="/cache/" + emu.default_3mf_path.name, ams_mapping=[0, 1])
        eventually(lambda: len(api.get("/api/lan/objects").json().get("objects", [])) == 2, timeout=25)
        emu.simulate_print_progress(percent=30, layer=3, remaining_min=15)
        for page in [pc, phone]:
            page.get_by_text("30%", exact=True).first.wait_for()
            page.get_by_test_id("color-timeline-bar").wait_for()
            assert "A2" in page.get_by_test_id("color-change-timeline").inner_text()
            page.get_by_test_id("color-timeline-details").locator("summary").click()
            assert page.locator(".change-row").count() == 3
            page.get_by_test_id("color-eta").wait_for()
        phone.get_by_role("button", name="Pause", exact=True).click()
        eventually(lambda: emu.state["gcode_state"] == "PAUSE")
        pc.get_by_role("button", name="Resume", exact=True).wait_for()
        assert not pc.get_by_test_id("color-eta").is_visible()
        pc.get_by_role("button", name="Resume", exact=True).click()
        eventually(lambda: emu.state["gcode_state"] == "RUNNING")
        phone.context.set_offline(True)
        emu.disconnect_clients()
        emu.simulate_print_progress(percent=70, layer=7, remaining_min=6, tray_now="1")
        eventually(lambda: dashboard().get("lan_connected") and dashboard()["progress_pct"] == 70, timeout=40)
        pc.get_by_text("70%", exact=True).first.wait_for()
        phone.context.set_offline(False)
        # A paired phone should update on network return, before the 10 s poll
        # and without reloading the WebView or touching the pending queue.
        phone.get_by_text("70%", exact=True).first.wait_for(timeout=4500)
        emu.simulate_print_progress(percent=90, layer=9, remaining_min=2, tray_now="1")
        eventually(lambda: dashboard()["progress_pct"] == 90)
        emu.simulate_print_finish()
        eventually(lambda: any(r[0] == "completed" and r[2] for r in totals()[1]), timeout=25)
        used, history = totals()
        print("Consumption", used, history)
        assert len(history) == 1 and all(g > 100 for g in used)
        assert sum(used) - 200 == pytest.approx(history[0][1], abs=0.02)
        for _ in range(3):
            emu.simulate_print_finish()
            time.sleep(.25)
        assert totals() == (used, history)
        server.stop()
        server.start(reuse_port=True)
        eventually(lambda: dashboard().get("lan_connected"), timeout=25)
        for page, btn in [(pc, "nav-history"), (phone, "mob-nav-history")]:
            page.reload()
            page.get_by_test_id(btn).click()
            page.get_by_test_id("history-print-row").first.wait_for()
            assert page.get_by_test_id("history-print-row").count() == 1
        assert totals() == (used, history)
        assert not exceptions
        browser.close()
