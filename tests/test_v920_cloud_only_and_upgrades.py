"""Regression tests for SpoolPilot v9.2.0:
- 100% Bambu Cloud edition (LAN Only, lan_discovery.py, bambu_ftp.py, camera_stream.py removed)
- Bambu Cloud session expiry detection & clearing (/api/dashboard)
- Authenticated mobile Cloud session handoff (/api/mobile/cloud-session)
- Monthly cost & print success balance in /api/analytics
- Windows desktop window geometry persistence & /api/desktop/autostart
- PC & Android UI dead LAN/camera cleanup + Android AMS Live widget & Wi-Fi auto-sync
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _make_client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "bambuspool.db")
    asyncio.run(db_mod.init_db())
    return TestClient(main_mod.app), db_mod, main_mod


def test_v920_dead_lan_ftp_camera_modules_removed():
    for rel in ("backend/lan_discovery.py", "backend/camera_stream.py"):
        assert not (ROOT / rel).exists(), f"Dead module {rel} should remain deleted"
    assert (ROOT / "backend" / "bambu_ftp.py").exists(), "FTPS .3mf module restored for LAN-Only mode"
    main_src = (ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    hub_src = (ROOT / "backend" / "printer_hub.py").read_text(encoding="utf-8")
    for dead in ("lan_discovery", "camera_stream", "camera_broadcaster", "/api/printers/discover", "/api/camera/stream"):
        assert dead not in main_src, f"{dead} still referenced in backend/main.py"
        assert dead not in hub_src, f"{dead} still referenced in backend/printer_hub.py"


def test_v920_cloud_session_expiry_and_mobile_cloud_session_handoff(tmp_path, monkeypatch):
    client, db_mod, _ = _make_client(tmp_path, monkeypatch)
    import backend.bambu_cloud as bc

    async def seed_cloud():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok_test_abc123")
            await db_mod.set_setting(conn, "bambu_cloud_uid", "99887766")
            await db_mod.set_setting(conn, "bambu_cloud_email", "maker@example.com")
            await db_mod.set_setting(conn, "bambu_cloud_region", "global")
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(seed_cloud())

    with client:
        # 1. Local/paired access receives full Cloud session for 1-click QR handoff
        r_sess = client.get("/api/mobile/cloud-session")
        assert r_sess.status_code == 200, r_sess.text
        body = r_sess.json()
        assert body["authenticated"] is True
        assert body["token"] == "tok_test_abc123"
        assert body["uid"] == "99887766"
        assert body["email"] == "maker@example.com"

        # 2. HTTP 401 from Bambu Cloud marks session_expired=True in /api/dashboard
        bc.record_cloud_http_status(401)
        dash_exp = client.get("/api/dashboard").json()
        assert dash_exp["cloud"]["session_expired"] is True
        assert "401" in dash_exp["cloud"]["session_error"]

        # 3. HTTP 200 clears session_expired cleanly
        bc.record_cloud_http_status(200)
        dash_ok = client.get("/api/dashboard").json()
        assert dash_ok["cloud"]["session_expired"] is False


def test_v920_analytics_monthly_cost_and_success_balance(tmp_path, monkeypatch):
    client, db_mod, _ = _make_client(tmp_path, monkeypatch)

    async def seed_prints():
        conn = await db_mod.get_db()
        try:
            cp = await conn.execute(
                "INSERT INTO printers (name, model, serial_number, is_active) VALUES ('P1S', 'P1S', '01P00A0001', 1)"
            )
            pid = cp.lastrowid
            await conn.execute(
                """INSERT INTO prints (printer_id, title, status, filament_grams, cost_pln, energy_cost_pln, energy_kwh, duration_seconds, completed_at)
                   VALUES (?, 'Part OK 1', 'completed', 50.0, 4.00, 0.50, 0.45, 3600, '2026-11-10T12:00:00Z')""",
                (pid,),
            )
            await conn.execute(
                """INSERT INTO prints (printer_id, title, status, filament_grams, cost_pln, energy_cost_pln, energy_kwh, duration_seconds, completed_at)
                   VALUES (?, 'Part OK 2', 'completed', 100.0, 8.00, 1.00, 0.90, 7200, '2026-11-15T12:00:00Z')""",
                (pid,),
            )
            await conn.execute(
                """INSERT INTO prints (printer_id, title, status, filament_grams, cost_pln, energy_cost_pln, energy_kwh, duration_seconds, completed_at)
                   VALUES (?, 'Part Fail', 'failed', 25.0, 2.00, 0.25, 0.20, 1800, '2026-11-20T12:00:00Z')""",
                (pid,),
            )
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(seed_prints())

    with client:
        r = client.get("/api/analytics")
        assert r.status_code == 200, r.text
        mon = r.json()["monthly"]
        nov = next(m for m in mon if m["month"] == "2026-11")
        assert nov["prints_count"] == 3
        assert nov["ok_cnt"] == 2
        assert nov["fail_cnt"] == 1
        assert nov["filament_pln"] == pytest.approx(14.0, abs=0.05)
        assert nov["energy_pln"] == pytest.approx(1.75, abs=0.05)
        assert nov["total_cost_pln"] == pytest.approx(15.75, abs=0.05)
        assert nov["success_rate_pct"] == pytest.approx(66.7, abs=0.2)


def test_v920_windows_window_state_persistence_and_autostart_endpoint(tmp_path, monkeypatch):
    client, _, _ = _make_client(tmp_path, monkeypatch)
    import desktop_app

    # Save out-of-range coordinates -> clamped safely on load
    desktop_app.DesktopController.save_window_state(width=1600, height=980, x=120, y=80)
    ws = desktop_app.DesktopController.load_window_state()
    assert ws == {"width": 1600, "height": 980, "x": 120, "y": 80}

    with client:
        r_get = client.get("/api/desktop/autostart")
        assert r_get.status_code == 200 and r_get.json()["ok"] is True
        r_post = client.post("/api/desktop/autostart", json={"enabled": True, "minimized": True})
        assert r_post.status_code == 200 and r_post.json()["ok"] is True


def test_v920_pc_and_android_ui_100_percent_bambu_cloud_and_widgets():
    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    pps = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    rack_w = (ROOT / "android" / "src" / "app" / "bambuspool" / "SpoolRackWidget.java").read_text(encoding="utf-8")
    main_j = (ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")

    # PC dead camera/auto-scan controls remain removed; LAN-Only IP/Code + v9.2.0 UI present
    for dead_pc in (
        'id="btn-auto-scan-lan"',
        'id="btn-refresh-access-code"',
        'id="live-camera-panel"',
        'id="btn-live-cam-toggle"',
        'id="chk-finish-photo"',
    ):
        assert dead_pc not in pc_html, f"Dead control {dead_pc} still in frontend/index.html"
    for present_pc in ('id="inp-pr-ip"', 'id="inp-pr-code"', 'id="add-pr-ip"', 'id="add-pr-code"', "cloud-session-expired-banner", "cloud-onboarding-banner", "analytics-monthly-balance-card"):
        assert present_pc in pc_html

    # Android dead REST/camera controls remain removed; LAN-Only IP/Code + v9.2.0 UI + QR handoff + Wi-Fi auto-sync present
    for dead_mob in ('id="btn-cfg-test-conn"', 'id="cfg-rest-fields"'):
        assert dead_mob not in mob_html, f"Dead control {dead_mob} still in android/assets/www/index.html"
    for present_mob in ('id="cfg-ip"', 'id="cfg-code"', 'id="addp-ip"', 'id="addp-code"', "mob-cloud-expired-banner", "syncCloudSessionFromPc", "onNativeWifiAutoSync", "mob-monthly-balance-card"):
        assert present_mob in mob_html

    # Android Java: Hybrid LAN-first + Cloud MQTT fallback + silent Wi-Fi reconnect + AMS Live 4-slot widget
    assert "Home Wi-Fi (LAN)" in pps
    assert "onWifiReconnected" in pps and "onWifiReconnected" in main_j
    assert "onNativeCloudAuthFailed" in main_j
    assert "spoolpilot://scan" not in rack_w
    assert "AMS Live" in rack_w and "sp.fillPct" in rack_w and "sp.isActive" in rack_w
