"""SpoolPilot v10.0 Comprehensive Chromium CDP E2E Suite:
1. PC Local UI (`frontend/dist/` served by FastAPI) — all 5 tabs, subtabs, modals, EN+PL, Dark+Light.
2. Offline Standalone Android (`file:///.../android/assets/www/index.html`, 390x844) — proves non-ESM IIFE
   loads over `file://` without CORS blank screen, tests synchronous bridge callbacks, all 5 tabs,
   and clean PC-connection-required state on G-code Wizard.
3. Paired Android (`file:///.../android/assets/www/index.html` paired to live FastAPI PC server)
   in BOTH EN and PL with 0 console errors, 0 page errors, and 0 horizontal overflow.
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path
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


@pytest.fixture(scope="module")
def live_pc_server(tmp_path_factory):
    """Run an isolated FastAPI server backed by a temporary SQLite DB."""
    data_dir = tmp_path_factory.mktemp("sp_v10_e2e")
    os.environ["SPOOLPILOT_DATA_DIR"] = str(data_dir)
    os.environ["BAMBUSPOOL_DATA_DIR"] = str(data_dir)

    import backend.db as db_mod
    import backend.main as main_mod

    db_mod.DATA_DIR = data_dir
    db_mod.DB_PATH = data_dir / "spoolpilot.db"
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

    with urlopen(f"{base_url}/api/mobile/pair-info", timeout=3.0) as r:
        pair_info = json.loads(r.read().decode("utf-8"))

    yield base_url, pair_info.get("token", "")

    server.should_exit = True
    t.join(timeout=5.0)


def test_v10_built_artifacts_exist_and_android_is_non_esm():
    assert FRONTEND_DIST_HTML.is_file(), "frontend/dist/index.html missing — run npm run build:pc"
    assert ANDROID_HTML.is_file(), "android/assets/www/index.html missing — run npm run build:android"
    raw = ANDROID_HTML.read_text(encoding="utf-8")
    assert 'type="module"' not in raw, "Android bundle must be non-ESM classic IIFE for file:// WebView!"
    assert "MOB_APP_VERSION" in raw


def test_v10_e2e_pc_local_all_5_tabs_modals_and_i18n(live_pc_server):
    base_url, _ = live_pc_server
    with CdpBrowser() as browser:
        page = browser.new_page(width=1280, height=820, mobile=False)
        page.goto(base_url, settle_ms=600)
        page.wait_for("!!document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=12.0)

        # 1. Spools tab: Inventory, Add Spool modal, Drying, Shopping
        page.eval("document.querySelector('[data-testid=\"nav-spools\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-spools\"]')")
        page.eval("document.querySelector('[data-testid=\"btn-add-spool\"]').click()")
        page.wait_for("!!document.querySelector('[role=\"dialog\"]')")
        page.eval("document.querySelector('[role=\"dialog\"] button[type=\"submit\"]').click()")
        time.sleep(0.4)
        page.eval("document.querySelector('[data-testid=\"spools-sub-drying\"]').click()")
        page.eval("document.querySelector('[data-testid=\"spools-sub-shopping\"]').click()")
        page.eval("document.querySelector('[data-testid=\"spools-sub-inventory\"]').click()")

        # 2. History tab: Prints, Analytics, Service
        page.eval("document.querySelector('[data-testid=\"nav-history\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-history\"]')")
        page.eval("document.querySelector('[data-testid=\"history-sub-analytics\"]').click()")
        page.eval("document.querySelector('[data-testid=\"history-sub-service\"]').click()")
        page.eval("document.querySelector('[data-testid=\"history-sub-prints\"]').click()")

        # 3. G-code Wizard tab: verifies live generated Start/End G-code
        page.eval("document.querySelector('[data-testid=\"nav-gcode\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-gcode\"]')")
        page.wait_for("!!document.querySelector('pre') && document.querySelector('pre').innerText.length > 40", timeout=12.0)

        # 4. Settings tab: Repair modal, Debug Logs modal, Language EN -> PL -> EN, Theme Dark -> Light -> Dark
        page.eval("document.querySelector('[data-testid=\"nav-settings\"]').click()")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-settings\"]')")
        page.eval("document.querySelector('[data-testid=\"btn-repair-accounting\"]').click()")
        page.wait_for("!!document.querySelector('[role=\"dialog\"]')")
        page.eval("document.querySelector('[role=\"dialog\"] button[aria-label=\"Close\"]').click()")
        page.wait_for("!document.querySelector('[role=\"dialog\"]')")
        page.eval("document.querySelector('[data-testid=\"btn-view-debug-logs\"]').click()")
        page.wait_for("!!document.querySelector('[role=\"dialog\"]')")
        page.eval("document.querySelector('[role=\"dialog\"] button[aria-label=\"Close\"]').click()")
        page.wait_for("!document.querySelector('[role=\"dialog\"]')")
        page.wait_for("!!document.querySelector('[data-testid=\"select-language\"]')")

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


def test_v10_e2e_android_offline_file_protocol_and_bridge():
    """Prove classic non-ESM IIFE Android bundle boots cleanly directly via file:// protocol!"""
    with CdpBrowser() as browser:
        page = browser.new_page(width=390, height=844, mobile=True)
        page.goto(f"file://{ANDROID_HTML.resolve()}", settle_ms=500)
        page.wait_for("!!document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=12.0)

        # Verify all synchronous Java->JS callbacks are registered on window
        cb_ok = page.eval(
            """(() => (
              typeof window.__onNativeHttpAsync === 'function' &&
              typeof window.onNativeMqttMessage === 'function' &&
              typeof window.onNativeMqttStatus === 'function' &&
              typeof window.mobTab === 'function' &&
              typeof window.handleAndroidBack === 'function' &&
              typeof window.flushPersistNow === 'function'
            ))()"""
        )
        assert cb_ok, "Missing required window.* Android bridge callbacks!"

        # Simulate live MQTT telemetry push from MainActivity.java
        page.eval(
            """(() => {
              window.onNativeMqttStatus(true, "connected");
              window.onNativeMqttMessage("device/SN1/report", JSON.stringify({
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

        # Navigate all 5 bottom nav tabs and verify offline G-code PC-required state (Hardening #6)
        for tab in ("spools", "history", "gcode", "settings", "dashboard"):
            page.eval(f"document.querySelector('[data-testid=\"mob-nav-{tab}\"]').click()")
            time.sleep(0.15)
            if tab == "gcode":
                page.wait_for("!!document.querySelector('[data-testid=\"gcode-offline-card\"]')", timeout=5.0)

        # Verify mobTab() widget shortcut callback works
        page.eval("window.mobTab('spools')")
        page.wait_for("!!document.querySelector('[data-testid=\"screen-spools\"]')", timeout=5.0)

        overflow = page.eval("document.documentElement.scrollWidth > window.innerWidth + 2")
        assert not overflow, "Android offline layout horizontal overflow detected"
        assert not page.page_errors, f"Android offline page errors: {page.page_errors}"
        assert not page.console_errors, f"Android offline console errors: {page.console_errors}"


def test_v10_e2e_android_paired_en_and_pl_zero_errors(live_pc_server):
    """Verify paired Android unlocks G-code Wizard & runs zero-error in EN+PL against live PC."""
    base_url, pair_token = live_pc_server
    with AndroidStaticServer() as and_srv, CdpBrowser() as browser:
        page = browser.new_page(width=390, height=844, mobile=True)
        page.goto(and_srv.index_url, settle_ms=400)
        page.wait_for("!!document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=12.0)

        # Pair phone to live PC server
        page.eval(
            f"""(() => {{
              localStorage.setItem("spoolpilot_v10_pairing", JSON.stringify({{
                pcBaseUrl: {json.dumps(base_url)},
                pairToken: {json.dumps(pair_token)}
              }}));
            }})()"""
        )
        page.goto(and_srv.index_url, settle_ms=800)
        page.wait_for("!!document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=12.0)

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
                f"document.querySelector('nav[aria-label=\"Mobile navigation\"]').innerText.includes({json.dumps(expected_settings_label)})",
                timeout=5.0,
            )
            for tab in ("dashboard", "spools", "history", "gcode", "settings"):
                page.eval(f"document.querySelector('[data-testid=\"mob-nav-{tab}\"]').click()")
                time.sleep(0.12)

        overflow = page.eval("document.documentElement.scrollWidth > window.innerWidth + 2")
        assert not overflow, "Paired Android horizontal overflow detected"
        assert not page.page_errors, f"Paired Android page errors: {page.page_errors}"
        assert not page.console_errors, f"Paired Android console errors: {page.console_errors}"
