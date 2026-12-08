"""Regression tests for SpoolPilot v8.3.95 — Windows/Android Settings & Feature Parity + Pass-4 Deep Audit."""
from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


def test_pass4_backend_bugs_and_settings_bundle_parity(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        # 1. PATCH /api/printers/{id} preserves ip_address on empty string and preserves api_key when omitted
        r_p = client.post(
            "/api/printers",
            json={
                "name": "Voron Test",
                "model": "Voron",
                "driver_type": "moonraker",
                "ip_address": "192.168.1.77",
                "api_key": "secret-moon-key",
            },
        )
        assert r_p.status_code == 200
        pid = r_p.json()["id"]
        r_upd = client.patch(f"/api/printers/{pid}", json={"name": "Voron Renamed", "ip_address": ""})
        assert r_upd.status_code == 200
        conn = sqlite3.connect(db_mod.get_db_path())
        ip_db, key_db = conn.execute("SELECT ip_address, api_key FROM printers WHERE id = ?", (pid,)).fetchone()
        conn.close()
        assert ip_db == "192.168.1.77"
        assert key_db == "secret-moon-key"

        # 2. New desktop settings (`start_with_windows`, `close_to_tray`) + expanded /api/mobile/bundle settings parity
        r_set = client.patch(
            "/api/settings",
            json={
                "start_with_windows": False,
                "close_to_tray": False,
                "energy_night_start": "23:00",
                "energy_night_end": "05:30",
                "auto_finish_photo": False,
                "voice_tts_enabled": True,
                "notify_print_finish": False,
                "notify_low_spool": False,
                "ai_guard_auto_light": False,
                "ai_guard_interval_sec": 180,
                "ai_guard_sensitivity": 80,
                "backup_include_thumbnails": True,
                "export_all_slicers": False,
            },
        )
        assert r_set.status_code == 200
        dash_s = client.get("/api/dashboard").json()["settings"]
        assert dash_s["start_with_windows"] is False
        assert dash_s["close_to_tray"] is False
        assert dash_s["energy_night_start"] == "23:00"

        bun_s = client.get("/api/mobile/bundle").json()["settings"]
        assert bun_s["energy_night_start"] == "23:00"
        assert bun_s["energy_night_end"] == "05:30"
        assert bun_s["auto_finish_photo"] is False
        assert bun_s["voice_tts_enabled"] is True
        assert bun_s["notify_print_finish"] is False
        assert bun_s["notify_low_spool"] is False
        assert bun_s["ai_guard_auto_light"] is False
        assert bun_s["ai_guard_interval_sec"] == 180
        assert bun_s["ai_guard_sensitivity"] == 80.0
        assert bun_s["backup_include_thumbnails"] is True
        assert bun_s["export_all_slicers"] is False

        # 3. POST /api/ams/auto-refill-bridge reads live tray `rgba` AND saves `printer_id` in spoof_record
        monkeypatch.setattr(
            main_mod,
            "_find_live_ams_tray",
            lambda aid, sid: (
                {"tray_type": "PLA", "rgba": "FF0000FF", "tray_info_idx": "GFA00"}
                if sid == 0
                else {"tray_type": "PLA", "rgba": "00FF00FF", "tray_info_idx": "GFA00"}
            ),
        )
        async def _ok_mqtt(*_a, **_kw):
            return True
        monkeypatch.setattr(main_mod.hub, "send_ams_user_setting", _ok_mqtt)
        monkeypatch.setattr(main_mod.hub, "send_ams_filament_setting", _ok_mqtt)
        r_br = client.post(
            "/api/ams/auto-refill-bridge",
            json={"source_ams_id": 0, "source_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 1},
        )
        assert r_br.status_code == 200
        spoof = r_br.json()["spoof"]
        assert spoof["spoofed_color"] == "FF0000FF"
        assert spoof["orig_color"] == "00FF00FF"
        assert "printer_id" in spoof and int(spoof["printer_id"]) > 0

        # 4. POST /api/ams/lite-unlock returns 409 when Cloud-Safe / MQTT writes are restricted
        monkeypatch.setattr(main_mod.hub, "is_mqtt_write_restricted", lambda: True)
        r_ul = client.post(
            "/api/ams/lite-unlock",
            json={"source_ams_id": 0, "source_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 1, "mode": "auto_refill"},
        )
        assert r_ul.status_code == 409

        # 5. PrinterHub._maybe_auto_restore_ams_refill_spoof clears Cloud-Safe spoof state on print finish
        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES ('ams_refill_spoof_state', ?)",
            (json.dumps({"active": True, "cloud_safe": True, "auto_restore_on_finish": True, "printer_id": pid}),),
        )
        conn.commit()
        conn.close()
        monkeypatch.setitem(main_mod.hub.state, "printer_id", pid)
        cleared = asyncio.run(main_mod.hub._maybe_auto_restore_ams_refill_spoof(is_pl=False, printer_id=pid))
        assert cleared is True
        conn = sqlite3.connect(db_mod.get_db_path())
        rem_val = conn.execute("SELECT value FROM settings WHERE key = 'ams_refill_spoof_state'").fetchone()[0]
        conn.close()
        assert rem_val == ""


def test_windows_and_android_parity_and_bugfix_contracts():
    # Windows PC HTML + JS + i18n + desktop_app contracts
    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    desk_py = (ROOT / "desktop_app.py").read_text(encoding="utf-8")

    for dom_id in (
        'id="btn-live-led"',
        'id="live-camera-panel"',
        'id="sel-live-speed"',
        'id="btn-cloud-logout"',
        'id="cloud-region"',
        'id="inp-printer-price"',
        'id="inp-energy-night-start"',
        'id="inp-energy-night-end"',
        'id="chk-start-with-windows"',
        'id="chk-close-to-tray"',
        'id="chk-notif-low-spool"',
        'id="inp-dry-days-pa-tpu"',
        'id="inp-plug-off-nozzle"',
        'id="btn-clear-gemini-key"',
        'id="chk-export-all-slicers"',
        'id="btn-cleanup-studio-dups"',
        'id="chk-backup-include-thumbs"',
        'id="btn-edit-hours-offset"',
        'id="btn-reconnect-active-printer"',
        'href="/api/orders/export/csv"',
    ):
        assert dom_id in pc_html, f"Missing Windows DOM element: {dom_id}"

    assert "Math.max(0, $(\"#inp-low-spool-threshold\")" in pc_js
    assert "const amsOnlySlots = allSlots.filter" in pc_js
    assert "def _build_tray_menu(self, is_pl: bool):" in desk_py
    assert "self._close_to_tray" in desk_py
    assert "cool_thr = float(st_cfg.get(\"bed_cooled_temp_c\") or 35.0)" in desk_py

    # Android HTML + Java contracts
    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    main_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    svc_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")

    for mob_id in (
        'id="btn-mob-stop"',
        'id="mob-live-speed"',
        'id="st-csv-delim"',
        'id="st-night-enabled"',
        'id="st-night-start"',
        'id="st-night-end"',
        'id="st-auto-clear-plate"',
        'id="st-blink-led"',
        'id="st-active-fan-cool"',
        'id="st-finish-photo"',
        'id="st-studio-inject"',
        'id="st-watch-dl"',
        'id="st-auto-open-studio"',
        'id="st-studio-interval"',
        'id="st-notif-finish"',
        'id="st-notif-failed"',
        'id="st-notif-bed"',
        'id="st-notif-drying"',
        'id="st-notif-low-spool"',
        'id="st-notif-sound"',
        'id="st-quiet-start"',
        'id="st-quiet-end"',
        'id="st-dry-pa-tpu"',
        'id="st-ai-autolight"',
        'id="st-ai-interval"',
        'id="st-ai-sens"',
        'id="st-gemini-key"',
        'id="st-plug-enabled"',
        'id="st-plug-off-noz"',
        'id="cfg-mqtt-cloud-safe"',
        'id="st-cloud-sync-on"',
        'id="st-auto-rfid"',
        'id="st-auto-check-upd"',
    ):
        assert mob_id in mob_html, f"Missing Android DOM element: {mob_id}"

    # Android Bug 1: st-studio-sync wired to studio_auto_sync_spools (not studio_inject_ams_spools)
    assert 'setChk("st-studio-sync", asMobBool(st.studio_auto_sync_spools, true));' in mob_html
    assert 's.studio_auto_sync_spools = getChk("st-studio-sync", true);' in mob_html
    # Android Bug 2: pair_auth_only_keys sent separately ONLY when pc_pair_token is set
    assert 'if (String(store.pc_pair_token || "").trim()) {' in mob_html
    # Android Bug 4: MainActivity respects haptic_enabled
    assert 'st.optBoolean("haptic_enabled", true)' in main_java
    # Android Bug 3 & 5: PrintProgressService reloads prefs & honors quiet hours + notify_* flags
    assert "reloadUserPrefsFromStore();" in svc_java
    assert "private boolean isQuietHoursNow()" in svc_java
    assert "if (notifyPrintFinish)" in svc_java
    assert "if (notifyPrintFailed)" in svc_java
    assert "if (notifyBedCooled)" in svc_java
