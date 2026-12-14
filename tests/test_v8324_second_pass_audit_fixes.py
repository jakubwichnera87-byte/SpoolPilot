"""Regression tests for SpoolPilot v8.3.24 second-pass deep audit fixes."""

from __future__ import annotations

import asyncio
import ftplib
import io
import json
import sqlite3
import ssl
import subprocess
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import db, importer, inspiration_hub, main, notifier, preflight_and_spoolman, updater


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    return data_dir


# FTPS & Camera Broadcaster modules were removed in v9.2.0 (100% Bambu Cloud edition)


# 4. Multi-filament G-code 0g slot alignment & Spoolman JSON primitive guard


# 5. Smart plug Tuya error handling + Night Auto-Off FINISH -> IDLE latch


# 6. Quiet Hours drying reminder deferral & ntfy topic prefix
def test_notifier_quiet_hours_defers_drying_reminder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_isolated_env(tmp_path, monkeypatch)

    async def _run():
        await db.init_db()
        conn = await db.get_db()
        try:
            await db.set_setting(conn, "notify_drying_reminder", "true")
            await db.set_setting(conn, "quiet_hours_enabled", "true")
            await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, core_weight, weight_used, last_dried_at) VALUES (?, ?, ?, ?, 1000, 200, 0, '2020-01-01 00:00:00')",
                ("Bambu Lab", "PETG", "Black", "000000FF"),
            )
            await conn.commit()
        finally:
            await conn.close()

        monkeypatch.setattr(notifier, "is_quiet_hours_active", lambda settings, now_dt=None: True)
        cnt_quiet = await notifier.check_daily_drying_reminders()
        assert cnt_quiet == 0

        conn2 = await db.get_db()
        try:
            assert await db.get_setting(conn2, "last_drying_reminder_date") is None
        finally:
            await conn2.close()

    asyncio.run(_run())


# 7. Label Scanner PCTG, 0C bed, 0.0 confidence, and Gemini thought parts


# 8. Updater force_download_url asset validation


# 9. Bambu Studio & Slicer Bridge fixes


# 10. Mesh engine NaN/Inf guard in 3MF & LAN discovery fingerprinting / A1 Mini 180mm


# 11. Bambuddy multi-printer maintenance log attribution & older schema compatibility
def test_importer_multi_printer_maintenance_and_minimal_schema(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_isolated_env(tmp_path, monkeypatch)
    bb_dir = tmp_path / "bambuddy"
    bb_dir.mkdir()
    src_db = bb_dir / "bambuddy.db"
    sconn = sqlite3.connect(src_db)
    sconn.executescript(
        """
        CREATE TABLE settings (key TEXT, value TEXT);
        CREATE TABLE printers (id INTEGER PRIMARY KEY, name TEXT, serial_number TEXT, ip_address TEXT, access_code TEXT, model TEXT, is_active INTEGER);
        CREATE TABLE spool (id INTEGER PRIMARY KEY, brand TEXT, material TEXT, color_name TEXT, rgba TEXT, label_weight REAL, weight_used REAL);
        CREATE TABLE print_archives (id INTEGER PRIMARY KEY, printer_id INTEGER, filename TEXT, status TEXT, filament_used_grams REAL, print_time_seconds INTEGER);
        CREATE TABLE maintenance_types (id INTEGER PRIMARY KEY, name TEXT, description TEXT, default_interval_hours REAL);
        CREATE TABLE printer_maintenance (id INTEGER PRIMARY KEY, printer_id INTEGER, maintenance_type_id INTEGER, enabled INTEGER);
        CREATE TABLE maintenance_history (id INTEGER PRIMARY KEY, printer_maintenance_id INTEGER, performed_at TEXT, hours_at_maintenance REAL, notes TEXT);
        INSERT INTO printers VALUES (1, 'P1', 'SN0000000000001', '10.0.0.1', '11111111', 'A1 Mini', 1);
        INSERT INTO printers VALUES (2, 'P2', 'SN0000000000002', '10.0.0.2', '22222222', 'P1S', 0);
        INSERT INTO spool VALUES (1, 'Bambu', 'PLA', 'White', 'FFFFFFFF', 1000, 100);
        INSERT INTO print_archives VALUES (1, 2, 'cube.3mf', 'completed', 20.0, 600);
        INSERT INTO maintenance_types VALUES (1, 'Lubricate Rails', 'Oil rails', 50.0);
        INSERT INTO printer_maintenance VALUES (10, 2, 1, 1);
        INSERT INTO maintenance_history VALUES (100, 10, '2026-01-01 10:00:00', 12.5, 'Done on P2');
        """
    )
    sconn.commit()
    sconn.close()

    async def _run():
        await db.init_db()
        stats = await importer.import_from_bambuddy(bb_dir)
        assert stats["ok"] is True
        assert stats["printers"] == 2
        assert stats["prints"] == 1
        assert stats["maintenance_logs"] == 1

        dconn = await db.get_db()
        try:
            cur_p2 = await dconn.execute("SELECT id FROM printers WHERE serial_number = 'SN0000000000002'")
            p2_id = int((await cur_p2.fetchone())["id"])
            cur_ml = await dconn.execute("SELECT printer_id FROM maintenance_logs LIMIT 1")
            assert int((await cur_ml.fetchone())["printer_id"]) == p2_id
        finally:
            await dconn.close()

    asyncio.run(_run())


# 12. Core API routes: DELETE /api/prints atomic restore/404/409, Analytics by_spool & finalizing filter,
# PATCH /api/spools archive/unarchive tombstone, archived spool mount rejection, Stream Deck snapshot


# 13. Inspiration Hub fallback enrichment & Stream Deck SVG disabled badge + Android structural checks
