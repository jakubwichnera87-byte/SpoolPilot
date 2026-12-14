"""Regression tests for SpoolPilot v9.4.0:
- Fix P0 Android crashes: removed Bridge.isNfcSupported() on Spools tab & unguarded st-plug-type on Save Settings
- Restore POST /api/printer/mount-spool for non-AMS External Spool users (PC & Android)
- Guard null DOM dereferences on PC & Android
- Clean stale Multi-Vendor / NFC / CSV / camera-snapshot / LAN copy
- Windows 11 native dark titlebar helper + PC & Android v9.4.0 UI refresh
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def test_v940_mount_spool_endpoint_works_end_to_end(tmp_path: Path, monkeypatch):
    """POST /api/printer/mount-spool must mount & unmount spools cleanly without HTTP 404."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    import backend.db as db_mod
    import backend.main as main_mod

    asyncio.run(db_mod.init_db())
    client = TestClient(main_mod.app)

    r_pr = client.post("/api/printers", json={
        "name": "A1 Mini External",
        "model": "A1 Mini",
        "serial_number": "0309CA451000777",
        "ams_type": "none",
        "ams_count": 0,
        "driver_type": "bambu",
        "is_active": True,
    })
    assert r_pr.status_code == 200

    r_sp = client.post("/api/spools", json={
        "brand": "Bambu Lab",
        "material": "PETG",
        "subtype": "Basic",
        "color_name": "Black",
        "rgba": "000000FF",
        "label_weight": 1000,
    })
    assert r_sp.status_code == 200
    sp_id = int(r_sp.json()["id"])

    # Mount spool
    r_m = client.post("/api/printer/mount-spool", json={"spool_id": sp_id})
    assert r_m.status_code == 200
    assert r_m.json()["ok"] is True
    assert r_m.json()["mounted_spool_id"] == sp_id

    # Verify invalid spool returns 404
    r_bad = client.post("/api/printer/mount-spool", json={"spool_id": 999999})
    assert r_bad.status_code == 404

    # Unmount spool
    r_u = client.post("/api/printer/mount-spool", json={"spool_id": None})
    assert r_u.status_code == 200
    assert r_u.json()["mounted_spool_id"] is None


def test_v940_android_zero_crash_guards_and_clean_ui():
    """Verify Android index.html & gcode_studio_mobile.js have zero removed NFC crashes,
    zero saveSettingsMobile null crashes, zero clipped tabs, and v9.4.0 UI polish."""
    mob_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    mob_gs = (ROOT / "android/assets/www/gcode_studio_mobile.js").read_text(encoding="utf-8")

    # P0 Spools tab crash & dead NFC badge removed
    assert 'id="nfc-badge"' not in mob_html
    assert "if (nfcEl) nfcEl.textContent = Bridge.isNfcSupported()" not in mob_html
    # Every Bridge.isNfcSupported() / armNfcWrite() call must be guarded by typeof check
    for m in re.finditer(r"Bridge\.(isNfcSupported|armNfcWrite)\(", mob_html):
        window_ctx = mob_html[max(0, m.start() - 1000): m.start()]
        assert "typeof Bridge?." in window_ctx or "typeof Bridge." in window_ctx

    # P0 saveSettingsMobile crash fixed (st-plug-type & q-kg guarded)
    assert 'document.getElementById("st-plug-type").value' not in mob_html
    assert 'document.getElementById("st-plug-type")?.value' in mob_html
    assert 'document.getElementById("q-kg").value =' not in mob_html

    # Null guards on removed multi-vendor & TTS IDs
    assert '        document.getElementById("cfg-port").value =' not in mob_html
    assert 'document.getElementById("btn-mob-tts").textContent =' not in mob_html

    # Clipped History & CSV / Multi-Vendor labels cleaned
    assert 'sub_hist_csv: "History & CSV"' not in mob_html
    assert 'sub_hist_csv: "Historia i CSV"' not in mob_html
    assert "Multi-Vendor 3D Printer Fleet" not in mob_html
    assert "Universal Printer Fleet" not in mob_html

    # G-code Studio 3-tab bar (Wizard, Melodies, Tools) uses 3-column grid (zero clipping on 360-390px screens)
    assert "mob-gs-main-tabs" in mob_gs
    assert "repeat(3,minmax(0,1fr))" in mob_gs

    # v9.4.0 Mobile UI refresh block present
    assert "SpoolPilot v9.4.0 — Android Mobile UI Refresh" in mob_html


def test_v940_pc_frontend_bugfixes_clean_copy_and_ui_refresh():
    """Verify PC frontend null guards, cleaned stale copy, and v9.4.0 Windows Desktop CSS refresh."""
    pc_html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    pc_i18n = (ROOT / "frontend/i18n.js").read_text(encoding="utf-8")
    pc_css = (ROOT / "frontend/styles.css").read_text(encoding="utf-8")

    # Null guards fixed
    assert 'if ($("#roi-progress-bar")) $("#roi-progress-bar").style.width' in pc_js
    assert 'if (!canvas || !$("#modal-3d-viewer")' in pc_js

    # Maintenance card badge alignment fixed
    assert "align-items:flex-start" in pc_js

    # Stale Multi-Vendor / QR/NFC / camera-snapshots / Profiles copy removed
    assert "Multi-Vendor Printer Fleet & Connection" not in pc_i18n
    assert "camera snapshots, .3mf downloads & quote calculator" not in pc_i18n
    assert '"studio.sub_gcode": "G-code Studio"' in pc_i18n
    assert '"slots.sub": "RFID • Drying • Kitchen Scale • QR"' in pc_i18n

    # Cloud onboarding banner moved out of dark inline style to theme-aware CSS class
    assert 'class="card cloud-onboarding-banner hidden"' in pc_html

    # v9.4.0 Windows Desktop Cockpit CSS refresh present
    assert "SpoolPilot v9.4.0 — Windows Desktop Cockpit UI Refresh" in pc_css
    assert "html[data-theme=\"light\"] .workspace-col > .topbar" in pc_css
    assert "button.live-mqtt-pill" in pc_css


def test_v940_desktop_windows_dark_titlebar_helper():
    """desktop_app.py exposes _apply_windows_dark_titlebar and updated Bambu Lab window title."""
    import desktop_app

    assert "Bambu Lab" in desktop_app.WINDOW_TITLE
    assert callable(desktop_app._apply_windows_dark_titlebar)
    # Safe no-op on Linux / hwnd=0
    desktop_app._apply_windows_dark_titlebar(0, True)
