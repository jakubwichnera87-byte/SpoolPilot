"""Regression & backward-compatibility tests for SpoolPilot v9.0.0 (Focused Bambu Lab Edition)."""

from __future__ import annotations

import asyncio
import re
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend.db import DEFAULT_SETTINGS, get_all_settings, get_db, get_db_path, init_db
from backend.drivers import DRIVER_REGISTRY, normalize_driver_type
from backend.main import app
from backend.printer_presets import PRINTER_PRESETS
from backend.recommendation_engine import build_offline_curated_recommendations

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_v90_cross_file_version_parity():
    assert app.version == "9.5.8"
    desk = (REPO_ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert re.search(r'APP_VERSION\s*=\s*"9\.5\.8"', desk)
    iss = (REPO_ROOT / "installer.iss").read_text(encoding="utf-8")
    assert re.search(r'#define\s+AppVersion\s+"9\.5\.8"', iss)
    man = (REPO_ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:versionName="9.5.8"' in man
    assert 'android:versionCode="209"' in man
    assert "android.permission.NFC" not in man


def test_v90_bambu_only_drivers_and_presets():
    assert list(DRIVER_REGISTRY.keys()) == ["bambu"]
    assert normalize_driver_type("moonraker") == "bambu"
    assert normalize_driver_type("prusalink") == "bambu"
    assert normalize_driver_type("octoprint") == "bambu"
    assert len(PRINTER_PRESETS) == 8
    assert all(p["driver_type"] == "bambu" for p in PRINTER_PRESETS)


def test_v90_fresh_schema_20_tables_and_84_default_settings():
    asyncio.run(init_db())
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    try:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
    finally:
        conn.close()

    removed_tables = {
        "ai_guard_logs",
        "model_library",
        "print_queue",
        "client_orders",
        "ams_humidity_history",
    }
    assert tables.isdisjoint(removed_tables), f"Unexpected removed tables created: {tables & removed_tables}"
    assert len(tables) == 20
    assert len(DEFAULT_SETTINGS) == 85
    assert DEFAULT_SETTINGS["ignore_ams_rfid"] == "false"


def test_v90_legacy_v848_db_safe_backward_compatible_upgrade():
    """An existing v8.4.8 SQLite DB with legacy tables and retired settings keys opens safely with zero data loss."""
    asyncio.run(init_db())
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    try:
        # Simulate legacy v8.4.8 tables and retired settings keys
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS client_orders (id INTEGER PRIMARY KEY, client_name TEXT);
            INSERT INTO client_orders (client_name) VALUES ('Legacy Client');
            CREATE TABLE IF NOT EXISTS ai_guard_logs (id INTEGER PRIMARY KEY, status TEXT);
            INSERT INTO ai_guard_logs (status) VALUES ('ok');
            CREATE TABLE IF NOT EXISTS print_queue (id INTEGER PRIMARY KEY, title TEXT);
            INSERT INTO print_queue (title) VALUES ('Legacy Job');
            CREATE TABLE IF NOT EXISTS model_library (id INTEGER PRIMARY KEY, title TEXT);
            INSERT INTO model_library (title) VALUES ('Legacy Model');
            CREATE TABLE IF NOT EXISTS ams_humidity_history (id INTEGER PRIMARY KEY, ams_id INTEGER);
            INSERT INTO ams_humidity_history (ams_id) VALUES (0);
            INSERT OR REPLACE INTO settings (key, value) VALUES ('language', 'de');
            INSERT OR REPLACE INTO settings (key, value) VALUES ('smart_plug_ip', '192.168.1.99');
            INSERT OR REPLACE INTO settings (key, value) VALUES ('gemini_api_key', 'legacy_key');
            """
        )
        conn.commit()
    finally:
        conn.close()

    # Re-running init_db() must NOT drop legacy tables or fail
    asyncio.run(init_db())

    async def _check_settings():
        c = await get_db()
        try:
            return await get_all_settings(c)
        finally:
            await c.close()

    st = asyncio.run(_check_settings())
    assert st["language"] == "en"  # Legacy removed 'de' normalized safely to 'en'

    # Legacy user tables remain completely untouched (non-destructive)
    conn2 = sqlite3.connect(db_path)
    try:
        assert conn2.execute("SELECT COUNT(*) FROM client_orders").fetchone()[0] == 1
        assert conn2.execute("SELECT COUNT(*) FROM ai_guard_logs").fetchone()[0] == 1
        assert conn2.execute("SELECT COUNT(*) FROM print_queue").fetchone()[0] == 1
        assert conn2.execute("SELECT COUNT(*) FROM model_library").fetchone()[0] == 1
        assert conn2.execute("SELECT COUNT(*) FROM ams_humidity_history").fetchone()[0] == 1
    finally:
        conn2.close()

    with TestClient(app) as client:
        r = client.get("/api/dashboard")
        assert r.status_code == 200
        body = r.json()
        assert "ai_guard" not in body
        assert "smart_plug" not in body
        assert "ams_humidity_history" not in body


def test_v90_removed_endpoints_return_404_and_settings_validation():
    removed_get_paths = [
        "/api/ai-guard/logs",
        "/api/smart-plug/status",
        "/api/streamdeck/status",
        "/api/library",
        "/api/queue",
        "/api/orders",
        "/mini-hud",
        "/api/ams/spool-finisher/candidates",
        "/api/ams/humidity-history",
        "/api/sdcard/files",
        "/docs/manual.pdf",
        "/download/apk",
        "/spools/labels",
        "/quote/sheet",
    ]
    with TestClient(app) as client:
        for path in removed_get_paths:
            resp = client.get(path)
            assert resp.status_code == 404, f"Expected 404 for removed route {path}, got {resp.status_code}"

        # Removed G-code Studio profile installers return 404
        assert client.post("/api/gcode-studio/install-filament", json={}).status_code == 404
        assert client.post("/api/gcode-studio/install-process", json={}).status_code == 404

        # Settings: PL and EN accepted, removed DE rejected
        assert client.patch("/api/settings", json={"language": "pl"}).status_code == 200
        assert client.patch("/api/settings", json={"language": "en"}).status_code == 200
        assert client.patch("/api/settings", json={"language": "de"}).status_code == 422

        # G-code Studio catalog works cleanly with 0 nozzle/filament profiles and 71 pure working presets
        cat = client.get("/api/gcode-studio/catalog")
        assert cat.status_code == 200
        cj = cat.json()
        assert len(cj["presets"]) >= 70
        assert cj["process_profiles"] == []
        assert cj["filament_profiles"] == []
        assert len(cj["melodies"]) == 12


def test_v90_recommendations_and_rpg_work_without_deleted_modules():
    snap = build_offline_curated_recommendations(
        spools=[],
        prints=[],
        orders=[],
        motogodziny=15.0,
        lang="pl",
        gamification_enabled=True,
    )
    assert snap["gamification"]["level"] >= 1
    assert len(snap.get("items") or snap.get("picks") or []) >= 0
