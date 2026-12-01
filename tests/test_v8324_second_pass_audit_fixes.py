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

from backend import (
    ai_guard,
    bambu_ftp,
    bambu_studio,
    camera_stream,
    db,
    importer,
    inspiration_hub,
    label_scanner,
    lan_discovery,
    main,
    mesh_engine,
    notifier,
    preflight_and_spoolman,
    slicer_bridge,
    smart_plug,
    updater,
)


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
def test_ai_guard_threshold_downgrade_and_gemini_thought_parts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_isolated_env(tmp_path, monkeypatch)

    async def _run():
        await db.init_db()
        conn = await db.get_db()
        try:
            await db.set_setting(conn, "ai_guard_enabled", "true")
            await db.set_setting(conn, "ai_guard_sensitivity", "90")
            await db.set_setting(conn, "gemini_api_key", "")
            await conn.execute(
                "INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active) VALUES (?, ?, ?, ?, ?, 1)",
                ("A1 Mini", "030TEST12345678", "192.168.1.50", "12345678", "A1 Mini"),
            )
            await conn.commit()
        finally:
            await conn.close()

        guard = ai_guard.AICameraGuard()
        fake_hub = SimpleNamespace(
            state={"gcode_state": "RUNNING", "chamber_light": True, "current_layer": 10, "total_layers": 100},
            supports_chamber_light=lambda: False,
            get_camera_snapshot=lambda force_refresh=False: asyncio.sleep(0, result=b"\xff\xd8\xff\xe0" + b"0" * 128),
            broadcast_raw=lambda msg: asyncio.sleep(0),
        )
        # Simulate CV returning hardcoded alert at 78% confidence while user set threshold to 90%
        monkeypatch.setattr(
            guard,
            "_analyze_cv_sync",
            lambda frame, is_printing, lang: {
                "dark_frame": False,
                "status": "alert",
                "engine": "cv_v2",
                "spaghetti_score": 78.0,
                "blob_score": 10.0,
                "diagonal_chaos_pct": 40.0,
                "confidence": 78.0,
                "summary": "alert",
                "summary_pl": "alert",
            },
        )
        res = await guard.inspect_now(fake_hub, manual_trigger=True)
        assert res["status"] == "warning"

        # Verify Gemini thinking-part skipping & uppercase ```JSON stripping
        class FakeResp:
            status_code = 200

            def json(self):
                return {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"thought": True, "text": "Thinking about {braces}..."},
                                    {
                                        "text": '```JSON\n{"status":"ok","spaghetti_score":5,"blob_score":2,"anomaly_score":5,"summary":"Looks clean"}\n```'
                                    },
                                ]
                            }
                        }
                    ]
                }

        class FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, *args, **kwargs):
                return FakeResp()

        monkeypatch.setattr(ai_guard.httpx, "AsyncClient", lambda *a, **k: FakeClient())
        gem = await guard._analyze_gemini_vision(b"\xff\xd8\xff", "fake-key", lang="en")
        assert gem is not None
        assert gem["status"] == "ok"
        assert gem["anomaly_score"] == 5.0

    asyncio.run(_run())


# 4. Multi-filament G-code 0g slot alignment & Spoolman JSON primitive guard
def test_preflight_gcode_zero_gram_slot_alignment_and_spoolman_primitives(tmp_path: Path):
    f3mf = tmp_path / "multicolor.3mf"
    gcode = (
        "; header\n"
        "; filament_type = PLA;PETG;ABS;TPU\n"
        "; filament_colour = #FF0000;#00FF00;#0000FF;#FFFF00\n"
        "G1 X10 Y10 E1\n"
        "; filament used [g] = 0.00, 42.50, 0.00, 12.10\n"
    )
    with zipfile.ZipFile(f3mf, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode)

    empty_parsed = preflight_and_spoolman.Parsed3MF(slots=[], total_grams=0.0)
    res = preflight_and_spoolman._parse_gcode_multifilament_fallback(f3mf, empty_parsed)
    assert len(res.slots) == 2
    assert res.slots[0].slot_id == 2
    assert res.slots[0].filament_type == "PETG"
    assert res.slots[0].color_hex == "#00FF00"
    assert res.slots[0].used_g == 42.5
    assert res.slots[1].slot_id == 4
    assert res.slots[1].filament_type == "TPU"
    assert res.slots[1].color_hex == "#FFFF00"
    assert res.slots[1].used_g == 12.1

    with pytest.raises(ValueError):
        preflight_and_spoolman.parse_spoolman_json_bytes(b"null")
    with pytest.raises(ValueError):
        preflight_and_spoolman.parse_spoolman_json_bytes(b"123")


# 5. Smart plug Tuya error handling + Night Auto-Off FINISH -> IDLE latch
def test_smart_plug_tuya_errors_and_finish_to_idle_auto_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_isolated_env(tmp_path, monkeypatch)

    class FakeTinyTuyaOutlet:
        def __init__(self, dev_id, ip, key):
            self.timeout = None

        def set_version(self, v):
            pass

        def set_socketTimeout(self, t):
            self.timeout = t

        def status(self):
            return {"Error": "Network Error: Device Unreachable", "Err": "901"}

        def turn_off(self):
            return {"Error": "Timeout", "Err": "901"}

        def turn_on(self):
            return {"Error": "Timeout", "Err": "901"}

    import sys

    monkeypatch.setitem(sys.modules, "tinytuya", SimpleNamespace(OutletDevice=FakeTinyTuyaOutlet))

    mgr = smart_plug.SmartPlugManager()
    with pytest.raises(RuntimeError):
        mgr._poll_tuya_sync("192.168.1.99", "dev1", "key1")

    async def _run():
        await db.init_db()
        conn = await db.get_db()
        try:
            await db.set_setting(conn, "smart_plug_enabled", "true")
            await db.set_setting(conn, "smart_plug_type", "tuya")
            await db.set_setting(conn, "smart_plug_ip", "192.168.1.99")
            await conn.commit()
        finally:
            await conn.close()

        sw_err = await mgr.switch_power(False)
        assert sw_err["ok"] is False

        conn2 = await db.get_db()
        try:
            await db.set_setting(conn2, "smart_plug_type", "unknown_vendor")
            await conn2.commit()
        finally:
            await conn2.close()
        sw_unk = await mgr.switch_power(False)
        assert sw_unk["ok"] is False

        # Night Auto-Off FINISH -> IDLE transition test
        mgr.state["enabled"] = True
        mgr.state["off_nozzle_c"] = 50.0
        mgr._auto_off_armed = True
        power_off_calls: list[bool] = []

        async def fake_switch(turn_on: bool):
            power_off_calls.append(turn_on)
            return {"ok": True, "is_on": turn_on}

        monkeypatch.setattr(mgr, "switch_power", fake_switch)

        fake_hub = SimpleNamespace(
            state={
                "gcode_state": "FINISH",
                "connected": True,
                "nozzle_temp": 205.0,
                "bed_temp": 60.0,
                "bed_cooldown_target": 35.0,
            },
            broadcast_raw=lambda msg: asyncio.sleep(0),
            _notif_prefs={"language": "en"},
        )
        # Print finishes while hot -> latches _awaiting_cooldown
        await mgr.check_night_auto_off(fake_hub, print_just_finished=True)
        assert mgr._awaiting_cooldown is True
        assert power_off_calls == []

        # Printer dismisses FINISH banner -> IDLE and cools down
        fake_hub.state["gcode_state"] = "IDLE"
        fake_hub.state["nozzle_temp"] = 38.0
        fake_hub.state["bed_temp"] = 30.0
        await mgr.check_night_auto_off(fake_hub, print_just_finished=False)
        assert mgr._cooldown_reached_mono is not None

        # Simulate 61s grace elapsed -> cuts power even though state is IDLE!
        mgr._cooldown_reached_mono = time.monotonic() - 65.0
        await mgr.check_night_auto_off(fake_hub, print_just_finished=False)
        assert power_off_calls == [False]
        assert mgr._auto_off_armed is False

    asyncio.run(_run())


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
def test_label_scanner_pctg_zero_values_and_thought_parts():
    res = label_scanner.enrich_scanned_spool(
        {
            "brand": "Fiberlogy",
            "material": "PCTG",
            "color_name": "Transparent",
            "color_hex": "#FFFFFF",
            "bed_temp": 0,
            "confidence": 0.0,
        }
    )
    assert res["material"] == "PCTG"
    assert res["subtype"] == ""
    assert res["bed_temp"] == 0
    assert res["confidence"] == 0.0

    # Compound material like "PLA+" still splits cleanly
    res_pla = label_scanner.enrich_scanned_spool({"brand": "eSUN", "material": "PLA+", "color_name": "Red"})
    assert res_pla["material"] == "PLA"
    assert res_pla["subtype"] == "+"


# 8. Updater force_download_url asset validation
def test_updater_blocks_non_asset_forced_urls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_isolated_env(tmp_path, monkeypatch)

    async def _run():
        r1 = await updater.install_windows_update(
            "8.3.24",
            force_download_url="https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest",
            dry_run=True,
        )
        assert r1["ok"] is False and r1.get("blocked") is True

        r2 = await updater.download_streamdeck_update(
            "8.3.24",
            force_download_url="https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v8.3.24/SpoolPilot_Setup_v8.3.24.exe",
        )
        assert r2["ok"] is False and r2.get("blocked") is True

    asyncio.run(_run())


# 9. Bambu Studio & Slicer Bridge fixes
def test_bambu_studio_and_slicer_bridge_fixes(tmp_path: Path):
    assert bambu_studio._normalize_studio_material("PA12-CF") == "PA"
    assert bambu_studio._normalize_studio_material("PA-GF") == "PA"

    # High-temp ABS bed temp must NOT be clamped to 80C on A1 Mini
    studio_root = tmp_path / "BambuStudio"
    res = bambu_studio.export_spools_to_bambu_studio_presets(
        [
            {
                "id": 7,
                "brand": "Bambu Lab",
                "material": "ABS",
                "color_name": "Black",
                "hex": "#111111",
                "remaining_g": 800,
                "bed_temp": 100,
                "nozzle_temp": 265,
            }
        ],
        appdata_override=studio_root,
        printer_spec={"model": "A1 Mini", "max_bed_c": 80},
    )
    assert res["ok"] is True
    json_files = list((studio_root / "user" / "default" / "filament").glob("*.json"))
    assert len(json_files) == 1
    preset = json.loads(json_files[0].read_text(encoding="utf-8"))
    assert preset["hot_plate_temp"] == ["100"]

    # Path traversal in bambu_uid rejected
    targets = bambu_studio.detect_bambu_studio_user_targets(bambu_uid="../../evil", appdata_override=studio_root)
    assert all("evil" not in t[0] for t in targets)

    # Slicer bridge: Creality PLA+ inherits, PET-G normalization, hex fallback, bambu_studio with appdata_override
    slicer_root = tmp_path / "Slicers"
    all_res = slicer_bridge.export_spools_to_all_slicers(
        [
            {"id": 1, "brand": "eSUN", "material": "PLA+", "color_name": "Blue", "hex": "#123456", "remaining_g": 500},
            {"id": 2, "brand": "Prusament", "material": "PET-G", "color_name": "Orange", "hex": "#FF6600", "remaining_g": 700},
        ],
        appdata_override=slicer_root,
    )
    assert "bambu_studio" in all_res["slicers"]
    assert all_res["counts_by_slicer"]["bambu_studio"] == 2

    creality_files = list((slicer_root / "Creality" / "Creality Print").rglob("*.json"))
    by_name = {f.name: json.loads(f.read_text(encoding="utf-8")) for f in creality_files}
    pla_plus = next(v for k, v in by_name.items() if "PLA+" in k)
    petg = next(v for k, v in by_name.items() if "PETG" in k)
    assert pla_plus["inherits"] == "Generic PLA"
    assert pla_plus["filament_colour"] == ["#123456"]
    assert petg["filament_type"] == ["PETG"]
    assert petg["filament_colour"] == ["#FF6600"]
    assert petg["nozzle_temperature"] == ["245"]


# 10. Mesh engine NaN/Inf guard in 3MF & LAN discovery fingerprinting / A1 Mini 180mm
def test_mesh_3mf_nan_guard_and_lan_discovery(tmp_path: Path):
    bad_3mf = tmp_path / "nan.3mf"
    model_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
      <resources><object id="1"><mesh>
        <vertices>
          <vertex x="0" y="0" z="0"/>
          <vertex x="10" y="0" z="0"/>
          <vertex x="0" y="10" z="0"/>
          <vertex x="NaN" y="0" z="0"/>
        </vertices>
        <triangles>
          <triangle v1="0" v2="1" v3="2"/>
          <triangle v1="0" v2="1" v3="3"/>
        </triangles>
      </mesh></object></resources>
    </model>"""
    with zipfile.ZipFile(bad_3mf, "w") as zf:
        zf.writestr("3D/3dmodel.model", model_xml)

    tris = mesh_engine._read_3mf_triangles(bad_3mf)
    assert len(tris) == 1
    stats = mesh_engine.compute_mesh_stats(bad_3mf)
    assert stats is not None and stats.dim_x_mm == 10.0

    # A1 Mini serial prefix -> 180x180x180
    model, preset_id, bx, by, bz, _ = lan_discovery._bambu_model_from_serial("0309CA000000001")
    assert (model, preset_id, bx, by, bz) == ("A1 Mini", "bambu_a1_mini", 180, 180, 180)
    assert lan_discovery._bambu_model_from_serial("")[:5] == ("A1 Mini", "bambu_a1_mini", 180, 180, 180)

    # HTTP fingerprinting rejects non-printer apps
    async def _probe_checks():
        class MockTransport(httpx.AsyncBaseTransport):
            async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
                if request.url.path == "/api/v1/info":
                    return httpx.Response(200, json={"name": "HomeRouter", "version": "1.0"})
                if request.url.path == "/api/version":
                    return httpx.Response(401, text="Unauthorized: missing API key")
                return httpx.Response(404)

        async with httpx.AsyncClient(transport=MockTransport()) as cli:
            assert await lan_discovery._probe_prusalink(cli, "192.168.1.1", 80) is None
            assert await lan_discovery._probe_octoprint(cli, "192.168.1.1", 80) is None

    asyncio.run(_probe_checks())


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
def test_core_api_accounting_and_streamdeck_fixes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_isolated_env(tmp_path, monkeypatch)

    with TestClient(main.app) as client:
        # Create active printer + spool with 450g pre-weighed usage
        pr_res = client.put(
            "/api/printer",
            json={
                "name": "Bambu A1 Mini",
                "serial_number": "030API000000001",
                "ip_address": "192.168.1.55",
                "access_code": "12345678",
                "model": "A1 Mini",
            },
        )
        assert pr_res.status_code == 200

        sp1 = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "color_name": "Green",
                "color_hex": "#00AE42",
                "label_weight": 1000,
                "weight_used": 450,
            },
        ).json()
        sp2 = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PETG",
                "color_name": "Blue",
                "color_hex": "#0055FF",
                "label_weight": 1000,
                "weight_used": 100,
            },
        ).json()

        async def _seed_db():
            conn = await db.get_db()
            try:
                await conn.execute("UPDATE spools SET cloud_spool_id = 7777 WHERE id = ?", (sp2["id"],))
                await conn.execute(
                    "INSERT INTO prints (title, status, filament_grams, filament_type, cost_pln, duration_seconds, grams_deducted) VALUES ('Done Print', 'completed', 20.0, 'PLA', 1.2, 600, 1)"
                )
                cur_done = await conn.execute("SELECT last_insert_rowid() AS id")
                done_id = int((await cur_done.fetchone())["id"])
                await conn.execute(
                    "INSERT INTO spool_usage_logs (spool_id, print_id, grams_used, cost_pln) VALUES (?, ?, 20.0, 1.2)",
                    (sp1["id"], done_id),
                )
                await conn.execute(
                    "INSERT INTO prints (title, status, filament_grams, filament_type, cost_pln, duration_seconds, grams_deducted) VALUES ('In Flight', 'finalizing', 80.0, 'PLA', 4.8, 1200, 0)"
                )
                cur_fin = await conn.execute("SELECT last_insert_rowid() AS id")
                fin_id = int((await cur_fin.fetchone())["id"])
                await conn.execute(
                    "INSERT INTO print_queue (title, spool_id, status) VALUES ('Queued job', ?, 'queued')",
                    (sp2["id"],),
                )
                await conn.commit()
                return done_id, fin_id
            finally:
                await conn.close()

        done_id, fin_id = asyncio.run(_seed_db())

        # Analytics excludes 'finalizing' and preserves 450g weight_used in by_spool
        an = client.get("/api/analytics").json()
        assert an["by_material"][0]["grams"] == 20.0
        sp1_an = next(s for s in an["by_spool"] if s["id"] == sp1["id"])
        assert sp1_an["grams_used"] == 450.0
        assert sp1_an["logged_grams_used"] == 20.0

        # Dashboard excludes 'finalizing' from total_prints and failed_prints
        dash = client.get("/api/dashboard").json()
        assert dash["stats"]["total_prints"] == 1
        assert dash["stats"]["failed_prints"] == 0

        # DELETE /api/prints: 409 on finalizing, 404 on missing, exact once restore on completed
        assert client.delete(f"/api/prints/{fin_id}").status_code == 409
        assert client.delete("/api/prints/999999").status_code == 404
        assert client.delete(f"/api/prints/{done_id}?restore_grams=true").status_code == 200
        assert client.delete(f"/api/prints/{done_id}?restore_grams=true").status_code == 404
        spools_list = client.get("/api/spools").json()
        sp1_after = next(s for s in spools_list if s["id"] == sp1["id"])
        assert sp1_after["weight_used"] == 430.0

        # PATCH /api/spools archive clears print_queue & tombstones deleted_cloud_spools; unarchive clears tombstone
        assert client.patch(f"/api/spools/{sp2['id']}", json={"archived": 1}).status_code == 200
        assert client.put("/api/printer", json={"mounted_spool_id": sp2["id"]}).status_code == 404

        async def _check_tombstone(expected_present: bool):
            conn = await db.get_db()
            try:
                cur_t = await conn.execute("SELECT 1 FROM deleted_cloud_spools WHERE cloud_spool_id = 7777")
                assert (await cur_t.fetchone() is not None) is expected_present
                if expected_present:
                    cur_q = await conn.execute("SELECT spool_id FROM print_queue WHERE title = 'Queued job'")
                    assert (await cur_q.fetchone())["spool_id"] is None
            finally:
                await conn.close()

        asyncio.run(_check_tombstone(True))
        assert client.patch(f"/api/spools/{sp2['id']}", json={"archived": 0}).status_code == 200
        asyncio.run(_check_tombstone(False))

        # Stream Deck snapshot reports online=True on Cloud MQTT and prioritizes active_print_filament over mounted_spool_id
        main.hub.state["lan_connected"] = False
        main.hub.state["cloud_mqtt_connected"] = True
        main.hub.state["mounted_spool_id"] = sp1["id"]
        monkeypatch.setattr(
            main,
            "_compute_active_print_filament",
            lambda *a, **k: {"spool_id": sp2["id"], "slot_label": "AMS A2"},
        )
        sd = client.get("/api/streamdeck/status").json()
        assert sd["printer"]["online"] is True
        assert sd["active_spool"]["spool"]["id"] == sp2["id"]
        assert sd["active_spool"]["title"] == "AMS A2"


# 13. Inspiration Hub fallback enrichment & Stream Deck SVG disabled badge + Android structural checks
def test_inspiration_hub_streamdeck_svg_and_android_guards():
    # Stream Deck SVG disabled state via Node
    node_code = r"""
    const svg = require('./integrations/streamdeck/com.spoolpilot.sdPlugin/bin/svg_renderer.js');
    const core = require('./integrations/streamdeck/com.spoolpilot.sdPlugin/bin/core.js');
    const uri = svg.renderAiGuardKeySvg({ serverReachable: true, aiGuard: { enabled: false, status: 'disabled', anomaly_score: 0 } });
    const decoded = Buffer.from(uri.split(',')[1], 'base64').toString('utf8');
    if (!decoded.includes('>OFF<')) { console.error('Expected OFF badge, got:', decoded); process.exit(1); }
    const norm = core.normalizeBackendPayload({
      printer: { lan_connected: false, cloud_mqtt_connected: true, gcode_state: 'RUNNING', mounted_spool_id: 1 },
      active_print_filament: { spool_id: 2, slot_label: 'AMS A2' },
      spools: [
        { id: 1, brand: 'Bambu', material: 'PLA', color_name: 'Red', hex: '#FF0000', remaining_g: 500, label_weight: 1000 },
        { id: 2, brand: 'Bambu', material: 'PETG', color_name: 'Blue', hex: '#0000FF', remaining_g: 800, label_weight: 1000 }
      ],
      slots: [],
      settings: {}
    }, 'http://127.0.0.1:8787');
    if (norm.printer.online !== true) { console.error('Expected online true on cloud_mqtt'); process.exit(1); }
    if (norm.activeSpool.spool.id !== 2) { console.error('Expected activeSpool id 2, got', norm.activeSpool.spool.id); process.exit(1); }
    """
    proc = subprocess.run(["node", "-e", node_code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr

    # Verify desktop_app.py imports wintypes inside update()
    desktop_src = Path("desktop_app.py").read_text(encoding="utf-8")
    upd_idx = desktop_src.index("def update(self, state: str, pct: int)")
    assert "from ctypes import wintypes" in desktop_src[upd_idx : upd_idx + 250]

    # Verify Android Java & WebView structural guards
    java_main = Path("android/src/app/bambuspool/MainActivity.java").read_text(encoding="utf-8")
    assert "saveStateSeq" in java_main and "lastSavedStateSeq" in java_main
    java_mqtt = Path("android/src/app/bambuspool/MqttHelper.java").read_text(encoding="utf-8")
    assert "DNS_CACHE.remove(" in java_mqtt
    android_html = Path("android/assets/www/index.html").read_text(encoding="utf-8")
    assert "const escapedMat = mat.replace(" in android_html
    assert 'kind: "spool_refill", spool_id: Number(sp.id)' in android_html
