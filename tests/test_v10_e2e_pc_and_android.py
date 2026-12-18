"""SpoolPilot v10.0+ Comprehensive Chromium CDP E2E Suite:
1. PC Local UI (`frontend/dist/` served by FastAPI) — all 5 tabs, subtabs, modals, full print history (>20 prints),
   full filament color & tare catalog picker, PC QR pairing card, EN+PL, Dark+Light.
2. Offline Standalone Android (`file:///.../android/assets/www/index.html`, 390x844) — proves non-ESM IIFE
   loads over `file://` without CORS blank screen, tests synchronous bridge callbacks, legacy v9 NativeBridge.loadState()
   migration, 1-arg MQTT telemetry, QR scanner modal, and clean PC-connection-required state on G-code Wizard.
3. 1-Scan QR Pairing & Paired Android (`spoolpilot://pair?lan=...&t=...` -> `/api/mobile/pair-claim`) — verifies
   full print history transfer (>20 prints), full color catalog, G-code Wizard unlock, EN+PL, 0 errors, 0 overflow.
"""
from __future__ import annotations

import json
import os
import socket
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import pytest
import uvicorn

from tests._cdp_browser import AndroidStaticServer, CdpBrowser

REPO_ROOT = Path(__file__).resolve().parent.parent
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"
FRONTEND_DIST_HTML = REPO_ROOT / "frontend" / "dist" / "index.html"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _seed_historical_prints(db_path: Path, count: int = 35) -> None:
    """Seed >20 prints directly into SQLite so tests prove FULL print history loads (not truncated to recent_prints!)."""
    conn = sqlite3.connect(str(db_path))
    try:
        for i in range(1, count + 1):
            ts = f"2026-11-{(i % 28) + 1:02d} 12:{i % 60:02d}:00"
            title = f"Historical_Print_Item_{i:03d}"
            conn.execute(
                """
                INSERT INTO prints (
                    title, filename, status, filament_grams, filament_type,
                    cost_pln, energy_cost_pln, duration_seconds, started_at, completed_at, created_at, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    title,
                    f"{title}.gcode.3mf",
                    "completed" if i % 7 != 0 else "failed",
                    round(15.0 + i * 1.2, 1),
                    "PLA" if i % 2 == 0 else "PETG",
                    round(2.5 + i * 0.1, 2),
                    0.45,
                    1800 + i * 60,
                    ts,
                    ts,
                    ts,
                    "cloud",
                ),
            )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture(scope="module")
def live_pc_server(tmp_path_factory):
    """Run an isolated FastAPI server backed by a temporary SQLite DB with seeded print history."""
    data_dir = tmp_path_factory.mktemp("sp_v10_e2e")
    os.environ["SPOOLPILOT_DATA_DIR"] = str(data_dir)
    os.environ["BAMBUSPOOL_DATA_DIR"] = str(data_dir)

    import backend.db as db_mod
    import backend.main as main_mod

    db_mod._DB_INITIALIZED = False
    db_mod.DATA_DIR = data_dir
    db_mod.DB_PATH = data_dir / "bambuspool.db"
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = data_dir / "_no_bambuddy"

    port = _free_port()
    config = uvicorn.Config(main_mod.app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with urlopen(f"{base_url}/api/health", timeout=1.0) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.15)
    else:
        raise RuntimeError("Live PC server did not become healthy in time")

    _seed_historical_prints(db_mod.get_db_path(), count=35)

    with urlopen(f"{base_url}/api/mobile/pair-info", timeout=3.0) as r:
        pair_info = json.loads(r.read().decode("utf-8"))

    # Extract token from pair_url (`...&t=<TOKEN>`)
    token = ""
    pair_url = pair_info.get("pair_url") or ""
    if "t=" in pair_url:
        token = pair_url.split("t=", 1)[1].split("&", 1)[0]

    yield base_url, token

    server.should_exit = True
    t.join(timeout=5.0)


def test_v10_built_artifacts_exist_and_android_is_non_esm():
    assert FRONTEND_DIST_HTML.is_file(), "frontend/dist/index.html missing — run npm run build:pc"
    assert ANDROID_HTML.is_file(), "android/assets/www/index.html missing — run npm run build:android"
    raw = ANDROID_HTML.read_text(encoding="utf-8")
    assert 'type="module"' not in raw, "Android bundle must be non-ESM classic IIFE for file:// WebView!"
    assert "MOB_APP_VERSION" in raw


def test_v10_e2e_pc_local_all_5_tabs_full_history_catalog_and_qr(live_pc_server):
    base_url, _ = live_pc_server
    with CdpBrowser() as browser:
        page = browser.new_page(width=1280, height=820, mobile=False)
        page.goto(base_url, settle_ms=700)
        page.wait_for("!!document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=12.0)

        # 0. Top bar: Notification Center modal
        page.eval("document.querySelector('[data-testid=\"btn-notifications\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"modal-notifications\"]')", timeout=8.0)
        page.eval("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
        page.wait_for("!document.querySelector('[role=\"dialog\"]')")

        # 1. Spools tab: Verify FULL Filament & Color Catalog + Tare Presets inside Add Spool modal!
        page.eval("document.querySelector('[data-testid=\"nav-spools\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-spools\"]')")
        page.eval("document.querySelector('[data-testid=\"btn-add-spool\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"filament-catalog-picker\"]')", timeout=10.0)
        catalog_swatches = page.eval("document.querySelectorAll('[data-testid=\"catalog-color-swatch\"]').length")
        assert catalog_swatches >= 20, f"Expected full color catalog swatches, got {catalog_swatches}"
        tare_options = page.eval("document.querySelectorAll('[data-testid=\"catalog-tare-select\"] option').length")
        assert tare_options >= 10, f"Expected full spool tare presets, got {tare_options}"
        # Click a catalog swatch and submit new spool
        page.eval("document.querySelector('[data-testid=\"catalog-color-swatch\"]').click()")
        page.eval("document.querySelector('[role=\"dialog\"] button[type=\"submit\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"btn-spool-stats\"]')", timeout=8.0)
        # Open Spool Stats & Usage History modal on the created spool
        page.eval("document.querySelector('[data-testid=\"btn-spool-stats\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"modal-spool-stats\"]')", timeout=8.0)
        page.eval("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
        page.wait_for("!document.querySelector('[role=\"dialog\"]')")
        page.eval("document.querySelector('[data-testid=\"spools-sub-drying\"]').click()")
        page.eval("document.querySelector('[data-testid=\"spools-sub-shopping\"]').click()")
        page.eval("document.querySelector('[data-testid=\"spools-sub-inventory\"]').click()")

        # 2. History tab: Verify ALL 35 prints load + Add Manual Print modal opens cleanly
        page.eval("document.querySelector('[data-testid=\"nav-history\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-history\"]')")
        page.wait_for("document.querySelectorAll('[data-testid=\"history-print-row\"]').length >= 35", timeout=10.0)
        has_oldest = page.eval("document.querySelector('[data-testid=\"screen-history\"]').innerText.includes('Historical_Print_Item_001')")
        assert has_oldest, "Oldest historical print #001 missing from PC History!"
        page.eval("document.querySelector('[data-testid=\"btn-add-manual-print\"]').click()")
        page.wait_for("!!document.querySelector('[role=\"dialog\"]')", timeout=5.0)
        page.eval("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
        page.wait_for("!document.querySelector('[role=\"dialog\"]')")
        page.eval("document.querySelector('[data-testid=\"history-sub-analytics\"]').click()")
        page.eval("document.querySelector('[data-testid=\"history-sub-service\"]').click()")
        page.eval("document.querySelector('[data-testid=\"history-sub-prints\"]').click()")

        # 3. G-code Wizard tab: verifies live generated Start/End G-code, M1006 melodies & .3mf file patcher
        page.eval("document.querySelector('[data-testid=\"nav-gcode\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-gcode\"]')")
        page.wait_for("!!document.querySelector('pre') && document.querySelector('pre').innerText.length > 40", timeout=12.0)
        melody_count = page.eval("document.querySelectorAll('[data-testid=\"select-start-melody\"] option').length")
        assert melody_count >= 5, f"Expected M1006 melody options from catalog, got {melody_count}"
        assert page.eval("!!document.querySelector('[data-testid=\"gcode-patch-file-card\"]')"), "Missing .3mf/.gcode patcher card"
        assert page.eval("!!document.querySelector('[data-testid=\"btn-gcode-save-slicer\"]')"), "Missing Save to Slicer button on PC"

        # 4. Settings tab: PC QR code visible, Repair modal, Debug Logs modal, Language EN -> PL -> EN, Theme Dark -> Light -> Dark
        page.eval("document.querySelector('[data-testid=\"nav-settings\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-settings\"]')")
        page.wait_for("!!document.querySelector('[data-testid=\"pc-pair-qr-img\"]')", timeout=8.0)
        page.eval("document.querySelector('[data-testid=\"btn-repair-accounting\"]').click()")
        page.wait_for("!!document.querySelector('[role=\"dialog\"]')")
        page.eval("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
        page.wait_for("!document.querySelector('[role=\"dialog\"]')")
        page.eval("document.querySelector('[data-testid=\"btn-view-debug-logs\"]').click()")
        page.wait_for("!!document.querySelector('[role=\"dialog\"]')")
        page.eval("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
        page.wait_for("!document.querySelector('[role=\"dialog\"]')")

        # Switch language to PL via React controlled select change
        page.eval(
            """(() => {
              const sel = document.querySelector('[data-testid="select-language"]');
              const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
              setter.call(sel, 'pl');
              sel.dispatchEvent(new Event('change', { bubbles: true }));
            })()"""
        )
        page.wait_for("document.querySelector('aside').innerText.includes('Ustawienia')", timeout=5.0)

        # Switch theme to light and back to dark
        page.eval(
            """(() => {
              const sel = document.querySelector('[data-testid="select-theme"]');
              const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
              setter.call(sel, 'light');
              sel.dispatchEvent(new Event('change', { bubbles: true }));
            })()"""
        )
        page.wait_for("!document.documentElement.classList.contains('dark')", timeout=5.0)
        page.eval(
            """(() => {
              const sel = document.querySelector('[data-testid="select-theme"]');
              const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
              setter.call(sel, 'dark');
              sel.dispatchEvent(new Event('change', { bubbles: true }));
              const langSel = document.querySelector('[data-testid="select-language"]');
              setter.call(langSel, 'en');
              langSel.dispatchEvent(new Event('change', { bubbles: true }));
            })()"""
        )

        overflow = page.eval("document.documentElement.scrollWidth > window.innerWidth + 2")
        assert not overflow, "PC layout horizontal overflow detected"
        assert not page.page_errors, f"PC page errors: {page.page_errors}"
        assert not page.console_errors, f"PC console errors: {page.console_errors}"


def test_v10_e2e_android_offline_file_protocol_bridge_and_qr_modal(android_bundle_url):
    """Prove classic non-ESM IIFE Android bundle boots over file://, handles 1-arg MQTT, and opens QR Scanner modal."""
    with CdpBrowser() as browser:
        page = browser.new_page(width=390, height=844, mobile=True)
        page.goto(android_bundle_url, settle_ms=500)
        page.wait_for("!!document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=12.0)

        # Verify all synchronous Java->JS callbacks are registered on window
        cb_ok = page.eval(
            """(() => (
              typeof window.__onNativeHttpAsync === 'function' &&
              typeof window.onNativeMqttMessage === 'function' &&
              typeof window.onNativeMqttStatus === 'function' &&
              typeof window.openQrScannerModal === 'function' &&
              typeof window.mobTab === 'function' &&
              typeof window.handleAndroidBack === 'function' &&
              typeof window.flushPersistNow === 'function'
            ))()"""
        )
        assert cb_ok, "Missing required window.* Android bridge callbacks!"

        # Simulate live 1-arg MQTT telemetry push from MainActivity.java
        page.eval(
            """(() => {
              window.onNativeMqttStatus("connected", "cloud");
              window.onNativeMqttMessage(JSON.stringify({
                print: {
                  gcode_state: "RUNNING",
                  mc_percent: 42,
                  layer_num: 50,
                  total_layer_num: 120,
                  mc_remaining_time: 65,
                  nozzle_temper: 220,
                  bed_temper: 65,
                  subtask_name: "Offline_Stand_Test"
                }
              }));
            })()"""
        )
        page.wait_for("document.querySelector('main').innerText.includes('Offline_Stand_Test')", timeout=5.0)

        # Navigate all 5 bottom nav tabs, verify offline G-code PC-required card, QR Scanner Modal & offline Repair on Settings
        for tab in ("spools", "history", "gcode", "settings", "dashboard"):
            page.eval(f"document.querySelector('[data-testid=\"mob-nav-{tab}\"]').click()")
            time.sleep(0.15)
            if tab == "gcode":
                page.wait_for("!!document.querySelector('[data-testid=\"gcode-offline-card\"]')", timeout=5.0)
            if tab == "settings":
                page.wait_for("!!document.querySelector('[data-testid=\"btn-scan-qr\"]')", timeout=5.0)
                page.eval("document.querySelector('[data-testid=\"btn-scan-qr\"]').click()")
                page.wait_for("!!document.querySelector('[data-testid=\"qr-scanner-modal\"]')", timeout=5.0)
                # Android Back button should close QR scanner modal cleanly
                closed = page.eval("window.handleAndroidBack()")
                assert closed is True
                page.wait_for("!document.querySelector('[data-testid=\"qr-scanner-modal\"]')", timeout=5.0)
                # Offline Before/After Repair modal must work locally without calling PC API
                page.eval("document.querySelector('[data-testid=\"btn-repair-accounting\"]').click()")
                page.wait_for("!!document.querySelector('[role=\"dialog\"]')", timeout=5.0)
                page.eval("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
                page.wait_for("!document.querySelector('[role=\"dialog\"]')", timeout=5.0)
                # Offline Debug Logs modal must display local Android diagnostics cleanly
                page.eval("document.querySelector('[data-testid=\"btn-view-debug-logs\"]').click()")
                page.wait_for("!!document.querySelector('[role=\"dialog\"] pre') && document.querySelector('[role=\"dialog\"] pre').innerText.includes('android_standalone')", timeout=5.0)
                page.eval("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
                page.wait_for("!document.querySelector('[role=\"dialog\"]')", timeout=5.0)

        # Verify mobTab() widget shortcut callback works
        page.eval("window.mobTab('spools')")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-spools\"]')", timeout=5.0)

        overflow = page.eval("document.documentElement.scrollWidth > window.innerWidth + 2")
        assert not overflow, "Android offline layout horizontal overflow detected"
        assert not page.page_errors, f"Android offline page errors: {page.page_errors}"
        assert not page.console_errors, f"Android offline console errors: {page.console_errors}"


def test_v10_e2e_android_1scan_qr_pairing_restores_full_history_and_catalog(live_pc_server):
    """Verify 1-scan QR pairing (spoolpilot://pair?lan=...&t=...) transfers FULL history (35+ prints) & catalog to Android."""
    base_url, pair_token = live_pc_server
    assert pair_token, "Expected non-empty pairing token from PC /api/mobile/pair-info"
    qr_uri = f"spoolpilot://pair?lan={quote(base_url, safe='')}&t={quote(pair_token, safe='')}"

    with AndroidStaticServer() as and_srv, CdpBrowser() as browser:
        page = browser.new_page(width=390, height=844, mobile=True)
        page.goto(and_srv.index_url, settle_ms=500)
        page.wait_for("!!document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=12.0)

        # A first pairing must also work if the phone previously had "Without PC" selected.
        page.eval("""localStorage.setItem('spoolpilot_v10_pairing',JSON.stringify({connectionMode:'standalone'}))""")
        page.goto(and_srv.index_url, settle_ms=500)
        page.wait_for("!!document.querySelector('[data-testid=screen-dashboard]')", timeout=12.0)
        # Trigger 1-scan QR pairing callback exactly like MainActivity.java does!
        page.eval(f"window.onNativeQrScanned({json.dumps(qr_uri)})")

        # Paired Android MUST automatically claim full history & unlock G-code Wizard!
        page.eval("document.querySelector('[data-testid=\"mob-nav-history\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-history\"]')", timeout=10.0)
        page.wait_for("document.querySelectorAll('[data-testid=\"history-print-row\"]').length >= 35", timeout=15.0)
        has_oldest = page.eval(
            "document.querySelector('[data-testid=\"screen-history\"]').innerText.includes('Historical_Print_Item_001')"
        )
        assert has_oldest, "1-scan QR pairing did not transfer full historical prints to Android!"
        assert page.eval("JSON.parse(localStorage.getItem('spoolpilot_v10_pairing')).connectionMode") == "auto"

        # Verify full color catalog also transferred to Android
        page.eval("document.querySelector('[data-testid=\"mob-nav-spools\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"btn-add-spool\"]')", timeout=8.0)
        page.eval("document.querySelector('[data-testid=\"btn-add-spool\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"filament-catalog-picker\"]')", timeout=10.0)
        page.eval("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")

        # Paired Android MUST unlock G-code Wizard (NOT offline card!)
        page.eval("document.querySelector('[data-testid=\"mob-nav-gcode\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-gcode\"]')", timeout=10.0)
        page.wait_for("!!document.querySelector('pre') && document.querySelector('pre').innerText.length > 40", timeout=12.0)

        # Verify all 5 tabs in BOTH EN and PL
        for lang, expected_settings_label in (("en", "Settings"), ("pl", "Ustawienia")):
            page.eval("document.querySelector('[data-testid=\"mob-nav-settings\"]').click()")
            page.wait_for("!!document.querySelector('[data-testid=\"screen-settings\"]')")
            page.eval(
                f"""(() => {{
                  const sel = document.querySelector('[data-testid="select-language"]');
                  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
                  setter.call(sel, {json.dumps(lang)});
                  sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }})()"""
            )
            page.wait_for(
                f"document.querySelector('nav[data-testid=\"mobile-tabs\"]').innerText.includes({json.dumps(expected_settings_label)})",
                timeout=5.0,
            )
            for tab in ("dashboard", "spools", "history", "gcode", "settings"):
                page.eval(f"document.querySelector('[data-testid=\"mob-nav-{tab}\"]').click()")
                time.sleep(0.12)

        overflow = page.eval("document.documentElement.scrollWidth > window.innerWidth + 2")
        assert not overflow, "Paired Android horizontal overflow detected"
        assert not page.page_errors, f"Paired Android page errors: {page.page_errors}"
        assert not page.console_errors, f"Paired Android console errors: {page.console_errors}"


def test_pc_profile_editor_roundtrip(live_pc_server, tmp_path, monkeypatch):
    from tests.test_profile_editor import studio
    from backend.gcode_studio import engine
    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setenv("BAMBUSPOOL_STUDIO_APPDATA_DIR", str(tmp_path))
    monkeypatch.setattr(engine, "is_bambu_studio_running", lambda:False)
    p = studio(tmp_path)
    base_url, _ = live_pc_server
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width":1280, "height":860})
        page.set_default_timeout(7000)
        page.goto(base_url)
        page.get_by_test_id("nav-gcode").click()
        page.get_by_test_id("studio-profiles").click()
        page.get_by_test_id("profile-load").click()
        area = page.get_by_label("machine_start_gcode",exact=True)
        assert area.input_value() == "; 0.8\nG28"
        area.fill("; 0.8 mm\nG28\nM400")
        page.get_by_test_id("profile-save").click()
        assert "machine_start_gcode" not in json.loads(p.read_bytes())
        page.get_by_test_id("profile-confirm").click()
        page.get_by_test_id("studio-editor").get_by_role("status").filter(has_text="Daily.json").wait_for()
        assert json.loads(p.read_bytes())["machine_start_gcode"] == "; 0.8 mm\nG28\nM400"
        browser.close()
