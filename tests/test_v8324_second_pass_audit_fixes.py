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

from backend import bambu_ftp, camera_stream, db, importer, inspiration_hub, lan_discovery, main, notifier, preflight_and_spoolman, updater


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    return data_dir


# 1. FTPS PROT P -> PROT C fallback & cache poisoning guard
def test_ftps_download_and_list_fallback_from_prot_p_to_prot_c(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    ip = "192.168.1.222"
    bambu_ftp._working_skip_ssl_cache.pop(ip, None)
    modes_tried: list[bool] = []

    class FakeFTPS:
        def __init__(self, skip_data_ssl: bool = False):
            self.skip_data_ssl = skip_data_ssl
            modes_tried.append(skip_data_ssl)

        def connect(self, host, port, timeout=15.0):
            return "220 ready"

        def login(self, user, passwd):
            return "230 ok"

        def prot_p(self):
            return "200 prot p"

        def prot_c(self):
            return "200 prot c"

        def set_pasv(self, val):
            return None

        def size(self, path):
            return 2048

        def retrbinary(self, cmd, cb, blocksize=65536):
            if not self.skip_data_ssl:
                raise ssl.SSLError("TLS session reuse required")
            cb(b"PK\x03\x04" + b"X" * 300)

        def retrlines(self, cmd, cb):
            if not self.skip_data_ssl:
                raise ssl.SSLError("TLS session reuse required")
            cb("-rw-r--r-- 1 root root 4096 Dec 01 12:00 benchy.gcode.3mf")

        def quit(self):
            return "221 bye"

        def close(self):
            return None

    monkeypatch.setattr(bambu_ftp, "ImplicitBambuFTPS", FakeFTPS)

    items = bambu_ftp._list_sdcard_sync(ip, "12345678", folder="/")
    assert len(items) == 1
    assert items[0]["name"] == "benchy.gcode.3mf"
    assert bambu_ftp._working_skip_ssl_cache[ip] is True
    assert modes_tried == [False, True]

    bambu_ftp._working_skip_ssl_cache.pop(ip, None)
    modes_tried.clear()
    dl = bambu_ftp._download_3mf_sync(ip, "12345678", ["benchy.gcode.3mf"], tmp_path)
    assert dl is not None and dl.is_file()
    assert bambu_ftp._working_skip_ssl_cache[ip] is True
    assert modes_tried == [False, True]


# 2. Camera broadcaster force_refresh & cross-printer isolation
def test_camera_broadcaster_force_refresh_and_ip_isolation(monkeypatch: pytest.MonkeyPatch):
    bc = camera_stream.CameraBroadcaster()
    calls: list[str] = []

    async def fake_capture(ip: str, code: str, timeout: float = 10.0):
        calls.append(ip)
        return f"FRAME-{ip}-{len(calls)}".encode("ascii")

    monkeypatch.setattr(bc, "_capture_single_frame", fake_capture)

    async def _run():
        f1 = await bc.get_snapshot("10.0.0.1", "11111111")
        f2 = await bc.get_snapshot("10.0.0.1", "11111111")
        f3 = await bc.get_snapshot("10.0.0.1", "11111111", force_refresh=True)
        f4 = await bc.get_snapshot("10.0.0.2", "22222222")
        return f1, f2, f3, f4

    f1, f2, f3, f4 = asyncio.run(_run())
    assert f1 == b"FRAME-10.0.0.1-1"
    assert f2 == f1  # cached
    assert f3 == b"FRAME-10.0.0.1-2"  # bypassed cache for Auto-LED!
    assert f4 == b"FRAME-10.0.0.2-3"  # never served printer A's frame to printer B


# 3. AI Guard sensitivity > 75% respected & Gemini thought parts filtered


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
