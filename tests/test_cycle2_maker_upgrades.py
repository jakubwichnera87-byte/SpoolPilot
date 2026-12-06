"""Cycle 2 Maker Upgrades test suite:
1. Dryness decay (3d/7d/30d), active dryer timer start/stop/auto-expire, 4-state moisture_state, Pre-Flight moisture warnings
2. Per-spool calibration profiles (flow_ratio, pa_k, nozzle_temp, bed_temp) + OrcaSlicer/Creality/PrusaSlicer/Bambu Studio injection
3. Purge/flush & failed-print scrap waste analytics (non-double-counting, empty-DB safety, .3mf purge parsing, mobile bundle)
4. Strict HTTP 422 boundary/fuzz validation (NaN/Inf/negative/OOB) + idempotent DB migrations
"""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db as db_mod
from backend import main as main_mod
from backend.bambu_studio import export_spools_to_bambu_studio_presets
from backend.notifier import evaluate_spool_drying, get_material_drying_preset
from backend.slicer_bridge import (
    export_spools_to_creality_print,
    export_spools_to_orcaslicer,
    export_spools_to_prusaslicer,
)
from backend.threemf import parse_3mf_file


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    # Prevent background slicer auto-sync from writing outside tmp_path during tests
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda: None)
    with TestClient(main_mod.app) as client:
        yield client, data_dir


def _make_3mf_bytes(
    *,
    slice_info_xml: str | None = None,
    gcode_text: str | None = None,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if slice_info_xml is not None:
            zf.writestr("Metadata/slice_info.config", slice_info_xml)
        if gcode_text is not None:
            zf.writestr("Metadata/plate_1.gcode", gcode_text)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_cycle2_db_migration_idempotency(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "legacy_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))

    # Create a minimal legacy DB lacking Cycle 2 columns
    db_path = data_dir / "bambuspool.db"
    con = sqlite3.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE spools (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand TEXT DEFAULT 'Bambu Lab',
            material TEXT NOT NULL,
            subtype TEXT DEFAULT '',
            color_name TEXT DEFAULT '',
            rgba TEXT DEFAULT 'FFFFFFFF',
            label_weight REAL DEFAULT 1000.0,
            core_weight REAL DEFAULT 250.0,
            weight_used REAL DEFAULT 0.0,
            cost_per_kg REAL,
            archived INTEGER DEFAULT 0
        )
        """
    )
    con.execute(
        """
        CREATE TABLE prints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            printer_id INTEGER,
            title TEXT NOT NULL,
            status TEXT DEFAULT 'completed',
            subtask_id TEXT,
            started_at TEXT,
            completed_at TEXT,
            duration_seconds INTEGER,
            filament_grams REAL DEFAULT 0.0
        )
        """
    )
    con.commit()
    con.close()

    # Run init_db twice to verify idempotency
    await db_mod.init_db()
    await db_mod.init_db()

    con2 = sqlite3.connect(str(db_path))
    spool_cols = {r[1] for r in con2.execute("PRAGMA table_info(spools)").fetchall()}
    print_cols = {r[1] for r in con2.execute("PRAGMA table_info(prints)").fetchall()}
    settings_map = dict(con2.execute("SELECT key, value FROM settings").fetchall())
    con2.close()

    for col in ("drying_started_at", "drying_until", "drying_target_temp", "flow_ratio", "pa_k", "nozzle_temp", "bed_temp"):
        assert col in spool_cols
    assert "purge_grams" in print_cols
    assert settings_map["dry_days_pa_tpu"] == "3"
    assert settings_map["dry_days_petg_abs"] == "7"
    assert settings_map["dry_days_pla"] == "30"


def test_3tier_hygroscopic_decay_and_4state_moisture():
    now = datetime.now(timezone.utc)

    # Tier defaults: PA/TPU/PVA = 3d, PETG/ABS/ASA/PC/PCTG = 7d, PLA = 30d
    assert get_material_drying_preset("PA-CF")["default_days"] == 3
    assert get_material_drying_preset("TPU 95A")["default_days"] == 3
    assert get_material_drying_preset("PVA")["default_days"] == 3
    assert get_material_drying_preset("PETG HF")["default_days"] == 7
    assert get_material_drying_preset("ABS")["default_days"] == 7
    assert get_material_drying_preset("PCTG")["default_days"] == 7
    assert get_material_drying_preset("PLA Basic")["default_days"] == 30

    # State 1: drying
    d_active = evaluate_spool_drying(
        {
            "material": "PA-CF",
            "drying_started_at": (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),
            "drying_until": (now + timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S"),
            "drying_target_temp": 80,
        }
    )
    assert d_active["moisture_state"] == "drying"
    assert d_active["is_drying"] is True
    assert d_active["needs_drying"] is False
    assert d_active["drying_remaining_sec"] > 0

    # State 2: dry (dried 1 day ago on 7d PETG)
    d_dry = evaluate_spool_drying(
        {
            "material": "PETG",
            "last_dried_at": (now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S"),
        }
    )
    assert d_dry["moisture_state"] == "dry"
    assert d_dry["interval_days"] == 7

    # State 3: soon (dried 5.5 days ago on 7d PETG -> >= 75% of 7d)
    d_soon = evaluate_spool_drying(
        {
            "material": "PETG",
            "last_dried_at": (now - timedelta(days=5, hours=12)).strftime("%Y-%m-%d %H:%M:%S"),
        }
    )
    assert d_soon["moisture_state"] == "soon"
    assert d_soon["status"] == "soon"

    # State 4: wet (dried 4 days ago on 3d TPU)
    d_wet = evaluate_spool_drying(
        {
            "material": "TPU",
            "last_dried_at": (now - timedelta(days=4)).strftime("%Y-%m-%d %H:%M:%S"),
        }
    )
    assert d_wet["moisture_state"] == "wet"
    assert d_wet["needs_drying"] is True

    # Custom per-spool override (0 = disabled) always wins
    d_disabled = evaluate_spool_drying({"material": "PA-CF", "dry_interval_days": 0})
    assert d_disabled["status"] == "disabled"
    assert d_disabled["moisture_state"] == "dry"
    assert d_disabled["needs_drying"] is False


def test_dryer_start_stop_and_auto_expire_on_read(isolated_client):
    client, data_dir = isolated_client

    # Create a hygroscopic PETG spool (starts wet because never dried)
    sp = client.post("/api/spools", json={"brand": "Prusament", "material": "PETG", "color_name": "Orange"}).json()
    sid = sp["id"]
    assert sp["drying"]["moisture_state"] == "wet"

    # Start dryer (4h @ 65°C)
    r_start = client.post(f"/api/spools/{sid}/dryer/start", json={"duration_hours": 4.0, "temp_c": 65})
    assert r_start.status_code == 200
    d1 = r_start.json()["drying"]
    assert d1["moisture_state"] == "drying"
    assert d1["is_drying"] is True
    assert d1["drying_target_temp"] == 65
    assert d1["drying_remaining_sec"] > 10000

    # Cancel dryer (complete=False) -> no log written, returns to wet
    r_cancel = client.post(f"/api/spools/{sid}/dryer/stop", json={"complete": False})
    assert r_cancel.status_code == 200
    assert r_cancel.json()["drying"]["moisture_state"] == "wet"
    assert len(client.get(f"/api/spools/{sid}/drying-logs").json()) == 0

    # Start dryer again and complete it -> log written, moisture_state becomes dry
    client.post(f"/api/spools/{sid}/dryer/start", json={"duration_hours": 6.0, "temp_c": 65})
    r_done = client.post(f"/api/spools/{sid}/dryer/stop", json={"complete": True, "notes": "Dryer box"})
    assert r_done.status_code == 200
    assert r_done.json()["drying"]["moisture_state"] == "dry"
    assert r_done.json()["drying"]["is_drying"] is False
    logs = client.get(f"/api/spools/{sid}/drying-logs").json()
    assert len(logs) == 1
    assert logs[0]["temp_c"] == 65

    # Expired timer auto-completion on read (simulate closed browser / 8h later)
    sp2 = client.post("/api/spools", json={"brand": "Bambu Lab", "material": "PA-CF", "color_name": "Black"}).json()
    sid2 = sp2["id"]
    assert sp2["drying"]["moisture_state"] == "wet"

    past_start = (datetime.now(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")
    past_until = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
    con = sqlite3.connect(str(data_dir / "bambuspool.db"))
    con.execute(
        "UPDATE spools SET drying_started_at = ?, drying_until = ?, drying_target_temp = 80 WHERE id = ?",
        (past_start, past_until, sid2),
    )
    con.commit()
    con.close()

    spools_after = client.get("/api/spools").json()
    s2_after = next(x for x in spools_after if x["id"] == sid2)
    assert s2_after["drying"]["is_drying"] is False
    assert s2_after["drying"]["moisture_state"] == "dry"
    assert s2_after["drying"]["last_dried_temp"] == 80
    assert s2_after["drying"]["last_dried_hours"] == 6.0
    logs2 = client.get(f"/api/spools/{sid2}/drying-logs").json()
    assert len(logs2) == 1


def test_boundary_fuzz_validation_returns_422(isolated_client):
    client, _ = isolated_client
    sp = client.post("/api/spools", json={"brand": "Sunlu", "material": "PLA", "color_name": "White"}).json()
    sid = sp["id"]

    # Bad spool create payloads (negative, OOB, NaN/Inf via raw JSON)
    bad_creates = [
        '{"material":"PLA","flow_ratio":0.2}',
        '{"material":"PLA","flow_ratio":2.5}',
        '{"material":"PLA","pa_k":-0.05}',
        '{"material":"PLA","pa_k":3.0}',
        '{"material":"PLA","nozzle_temp":100}',
        '{"material":"PLA","nozzle_temp":600}',
        '{"material":"PLA","bed_temp":-1}',
        '{"material":"PLA","bed_temp":250}',
        '{"material":"PLA","label_weight":0}',
        '{"material":"PLA","core_weight":-10}',
        '{"material":"PLA","flow_ratio":NaN}',
        '{"material":"PLA","pa_k":Infinity}',
    ]
    for raw in bad_creates:
        r = client.post("/api/spools", content=raw, headers={"Content-Type": "application/json"})
        assert r.status_code == 422, f"Expected 422 for {raw}, got {r.status_code}"

    # Bad spool patch payloads
    for raw in (
        '{"flow_ratio":1.8}',
        '{"pa_k":-0.1}',
        '{"nozzle_temp":999}',
        '{"bed_temp":300}',
        '{"dry_interval_days":500}',
        '{"flow_ratio":NaN}',
    ):
        r = client.patch(f"/api/spools/{sid}", content=raw, headers={"Content-Type": "application/json"})
        assert r.status_code == 422, f"Expected 422 for PATCH {raw}, got {r.status_code}"

    # Bad dryer start payloads
    for raw in (
        '{"duration_hours":0}',
        '{"duration_hours":-5}',
        '{"duration_hours":999}',
        '{"duration_hours":NaN}',
        '{"temp_c":10}',
        '{"temp_c":900}',
    ):
        r = client.post(f"/api/spools/{sid}/dryer/start", content=raw, headers={"Content-Type": "application/json"})
        assert r.status_code == 422, f"Expected 422 for dryer start {raw}, got {r.status_code}"


def test_calibration_crud_and_slicer_preset_injection(isolated_client, tmp_path: Path):
    client, _ = isolated_client

    # Create calibrated spool
    cal_sp = client.post(
        "/api/spools",
        json={
            "brand": "Polymaker",
            "material": "PETG",
            "color_name": "Teal",
            "flow_ratio": 0.96,
            "pa_k": 0.035,
            "nozzle_temp": 240,
            "bed_temp": 75,
        },
    ).json()
    assert cal_sp["flow_ratio"] == 0.96
    assert cal_sp["pa_k"] == 0.035
    assert cal_sp["nozzle_temp"] == 240
    assert cal_sp["nozzle_temp_opt"] == 240
    assert cal_sp["bed_temp"] == 75
    assert cal_sp["bed_temp_opt"] == 75

    # Create uncalibrated spool
    uncal_sp = client.post(
        "/api/spools",
        json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Green"},
    ).json()
    assert uncal_sp["flow_ratio"] is None
    assert uncal_sp["pa_k"] is None
    assert uncal_sp["nozzle_temp"] is None
    assert uncal_sp["bed_temp"] is None

    # Export to OrcaSlicer, Creality Print, PrusaSlicer, and Bambu Studio in isolated tmp_path
    appdata = tmp_path / "appdata"
    spools = [cal_sp, uncal_sp]

    orca_res = export_spools_to_orcaslicer(spools, appdata_override=appdata)
    assert orca_res["ok"] is True and orca_res["written"] == 2
    orca_dir = appdata / "OrcaSlicer" / "user" / "default" / "filament"
    orca_cal = json.loads(next(orca_dir.glob(f"SpoolPilot #{cal_sp['id']}*.json")).read_text(encoding="utf-8"))
    orca_uncal = json.loads(next(orca_dir.glob(f"SpoolPilot #{uncal_sp['id']}*.json")).read_text(encoding="utf-8"))
    assert orca_cal["filament_flow_ratio"] == ["0.960"]
    assert orca_cal["enable_pressure_advance"] == ["1"]
    assert orca_cal["pressure_advance"] == ["0.0350"]
    assert orca_cal["nozzle_temperature"] == ["240"]
    assert orca_cal["hot_plate_temp"] == ["75"]
    assert "pressure_advance" not in orca_uncal
    assert "enable_pressure_advance" not in orca_uncal

    creality_res = export_spools_to_creality_print(spools, appdata_override=appdata)
    assert creality_res["ok"] is True and creality_res["written"] == 2

    prusa_res = export_spools_to_prusaslicer(spools, appdata_override=appdata)
    assert prusa_res["ok"] is True and prusa_res["written"] == 2
    prusa_dir = appdata / "PrusaSlicer" / "filament"
    prusa_cal_txt = next(prusa_dir.glob(f"SpoolPilot #{cal_sp['id']}*.ini")).read_text(encoding="utf-8")
    prusa_uncal_txt = next(prusa_dir.glob(f"SpoolPilot #{uncal_sp['id']}*.ini")).read_text(encoding="utf-8")
    assert "extrusion_multiplier = 0.960" in prusa_cal_txt
    assert "temperature = 240" in prusa_cal_txt
    assert "bed_temperature = 75" in prusa_cal_txt
    assert 'start_filament_gcode = "M900 K0.0350 ; SpoolPilot PA K-factor"' in prusa_cal_txt
    assert "start_filament_gcode" not in prusa_uncal_txt

    bs_res = export_spools_to_bambu_studio_presets(spools, appdata_override=appdata)
    assert bs_res["exported_count"] == 2
    bs_dir = Path(bs_res["target_folders"][0])
    bs_cal = json.loads(next(bs_dir.glob(f"BambuSpool #{cal_sp['id']}*.json")).read_text(encoding="utf-8"))
    bs_uncal = json.loads(next(bs_dir.glob(f"BambuSpool #{uncal_sp['id']}*.json")).read_text(encoding="utf-8"))
    assert bs_cal["filament_flow_ratio"] == ["0.960"]
    assert bs_cal["enable_pressure_advance"] == ["1"]
    assert bs_cal["pressure_advance"] == ["0.0350"]
    assert bs_cal["nozzle_temperature"] == ["240"]
    assert bs_cal["textured_plate_temp"] == ["75"]
    assert "pressure_advance" not in bs_uncal
    assert "nozzle_temperature" not in bs_uncal

    # Explicit null clears only targeted field; clear_calibration clears all 4
    p1 = client.patch(f"/api/spools/{cal_sp['id']}", json={"flow_ratio": None}).json()
    assert p1["flow_ratio"] is None
    assert p1["pa_k"] == 0.035
    assert p1["nozzle_temp"] == 240
    assert p1["bed_temp"] == 75

    p2 = client.patch(f"/api/spools/{cal_sp['id']}", json={"clear_calibration": True}).json()
    assert p2["flow_ratio"] is None
    assert p2["pa_k"] is None
    assert p2["nozzle_temp"] is None
    assert p2["bed_temp"] is None


def test_3mf_purge_parsing_and_preflight_moisture_warnings(isolated_client, tmp_path: Path):
    client, data_dir = isolated_client

    # 1. Test G-code fallback purge parser directly
    gcode_3mf = tmp_path / "gcode_only.3mf"
    gcode_3mf.write_bytes(
        _make_3mf_bytes(
            gcode_text=(
                "; total layer number: 120\n"
                "; total filament weight [g] : 80.0\n"
                "; flushed filament weight [g] : 12.0\n"
                "; wipe tower filament weight [g] = 3.0\n"
            )
        )
    )
    parsed_gc = parse_3mf_file(gcode_3mf)
    assert parsed_gc.total_grams == 80.0
    assert parsed_gc.purge_grams == 15.0

    # 2. Setup printer + loaded wet PETG spool with plenty of filament (800g)
    sp = client.post(
        "/api/spools",
        json={"brand": "Bambu Lab", "material": "PETG", "color_name": "Blue", "color_hex": "#0056B8", "remaining_g": 800.0},
    ).json()
    con = sqlite3.connect(str(data_dir / "bambuspool.db"))
    con.execute(
        """
        INSERT INTO printers (name, ip_address, access_code, serial_number, model, is_active, mounted_spool_id)
        VALUES ('Test A1', '127.0.0.1', '12345678', '01P00A000000001', 'A1', 1, ?)
        """,
        (sp["id"],),
    )
    con.commit()
    con.close()

    xml = """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <plate>
    <metadata key="index" value="1"/>
    <metadata key="prediction" value="3600"/>
    <metadata key="flush_weight" value="18.5"/>
    <metadata key="wipe_tower_weight" value="6.5"/>
    <filament id="1" type="PETG" color="#0056B8" used_g="100.0" used_m="33.0"/>
  </plate>
</config>
"""
    raw_3mf = _make_3mf_bytes(slice_info_xml=xml)
    res = client.post(
        "/api/preflight/check-3mf",
        files={"file": ("multicolor_test.3mf", raw_3mf, "application/octet-stream")},
    )
    assert res.status_code == 200
    body = res.json()
    # Non-blocking: ready stays True when grams are sufficient!
    assert body["ready"] is True
    assert body["estimated_purge_grams"] == 25.0
    assert body["estimated_waste_pct"] == 25.0
    assert body["moisture_warning_count"] == 1
    assert body["moisture_warnings"][0]["spool_id"] == sp["id"]
    assert body["moisture_warnings"][0]["moisture_state"] == "wet"
    assert body["filaments"][0]["loaded_spool"]["moisture_state"] == "wet"
    assert body["filaments"][0]["loaded_spool"]["needs_drying"] is True


def test_waste_analytics_empty_db_and_non_double_counting(isolated_client):
    client, data_dir = isolated_client

    # Empty DB: zero-division safe
    an_empty = client.get("/api/analytics").json()
    assert an_empty["waste"]["total_filament_grams"] == 0.0
    assert an_empty["waste"]["total_waste_grams"] == 0.0
    assert an_empty["waste"]["waste_pct"] == 0.0
    assert an_empty["waste"]["total_waste_cost_pln"] == 0.0

    mb_empty = client.get("/api/mobile/bundle").json()
    assert mb_empty["waste_summary"]["waste_pct"] == 0.0

    # Insert 1 completed print (100g, 20g purge, 10 PLN fil + 2 PLN energy),
    # 1 failed print (50g, 12g purge -> MUST NOT double-count as 62g!, 5 PLN fil + 1 PLN energy),
    # and 1 active printing job (must be excluded from finished totals)
    con = sqlite3.connect(str(data_dir / "bambuspool.db"))
    cur1 = con.execute(
        """
        INSERT INTO prints (title, status, filament_grams, purge_grams, cost_pln, energy_cost_pln, duration_seconds)
        VALUES ('Multicolor Vase', 'completed', 100.0, 20.0, 10.0, 2.0, 3600)
        """
    )
    completed_id = cur1.lastrowid
    con.execute(
        """
        INSERT INTO prints (title, status, filament_grams, purge_grams, cost_pln, energy_cost_pln, duration_seconds)
        VALUES ('Failed Bracket', 'failed', 50.0, 12.0, 5.0, 1.0, 1800)
        """
    )
    con.execute(
        """
        INSERT INTO prints (title, status, filament_grams, purge_grams, cost_pln, energy_cost_pln, duration_seconds)
        VALUES ('Live Job', 'printing', 90.0, 10.0, 9.0, 1.0, 600)
        """
    )
    con.commit()
    con.close()

    an = client.get("/api/analytics").json()
    w = an["waste"]
    assert w["total_filament_grams"] == 150.0
    assert w["total_purge_grams"] == 32.0
    assert w["completed_purge_grams"] == 20.0
    assert w["failed_scrap_grams"] == 50.0
    assert w["failed_prints_count"] == 1
    assert w["total_waste_grams"] == 70.0  # 20 + 50, NOT 82!
    assert w["total_waste_grams"] <= w["total_filament_grams"]
    assert w["waste_pct"] == 46.7
    assert w["purge_cost_pln"] == 2.0
    assert w["failed_scrap_cost_pln"] == 6.0
    assert w["total_waste_cost_pln"] == 8.0
    assert an["summary"]["total_waste_grams"] == 70.0
    assert an["summary"]["waste_pct"] == 46.7

    # PATCH purge_grams + validation
    r_bad = client.patch(f"/api/prints/{completed_id}", json={"purge_grams": -5.0})
    assert r_bad.status_code == 422
    r_bad_nan = client.patch(
        f"/api/prints/{completed_id}",
        content='{"purge_grams":NaN}',
        headers={"Content-Type": "application/json"},
    )
    assert r_bad_nan.status_code == 422

    r_ok = client.patch(f"/api/prints/{completed_id}", json={"purge_grams": 30.0})
    assert r_ok.status_code == 200
    assert r_ok.json()["purge_grams"] == 30.0

    mb = client.get("/api/mobile/bundle").json()
    assert mb["waste_summary"]["completed_purge_grams"] == 30.0
    assert mb["waste_summary"]["total_waste_grams"] == 80.0


def test_3mf_nan_infinity_no_500(isolated_client, tmp_path: Path):
    import math

    client, _ = isolated_client

    # Case A: .3mf containing ONLY NaN / Infinity filament usage -> parse_3mf_file yields finite 0.0, preflight returns 400 (never 500)
    xml_only_bad = """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <plate>
    <metadata key="index" value="1"/>
    <metadata key="prediction" value="Infinity"/>
    <metadata key="flush_weight" value="NaN"/>
    <metadata key="wipe_tower_weight" value="Infinity"/>
    <filament id="1" type="PLA" color="#FFFFFF" used_g="NaN" used_m="NaN"/>
    <filament id="2" type="PETG" color="#000000" used_g="Infinity" used_m="Infinity"/>
  </plate>
</config>
"""
    raw_only_bad = _make_3mf_bytes(slice_info_xml=xml_only_bad)
    p_bad = tmp_path / "only_nan_inf.3mf"
    p_bad.write_bytes(raw_only_bad)
    parsed_bad = parse_3mf_file(p_bad)
    assert math.isfinite(parsed_bad.total_grams) and parsed_bad.total_grams == 0.0
    assert math.isfinite(parsed_bad.purge_grams) and parsed_bad.purge_grams == 0.0
    assert parsed_bad.slots == []

    r_bad = client.post(
        "/api/preflight/check-3mf",
        files={"file": ("only_nan_inf.3mf", raw_only_bad, "application/octet-stream")},
    )
    assert r_bad.status_code == 400

    # Case B: .3mf mixing a valid slot with used_g="NaN", used_g="Infinity", used_m="NaN", flush_weight="NaN" -> HTTP 200 with finite numbers
    xml_mixed = """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <plate>
    <metadata key="index" value="1"/>
    <metadata key="prediction" value="NaN"/>
    <metadata key="flush_weight" value="NaN"/>
    <metadata key="wipe_tower_weight" value="Infinity"/>
    <filament id="1" type="PLA" color="#FFFFFF" used_g="25.0" used_m="NaN" flush_g="NaN"/>
    <filament id="2" type="PETG" color="#000000" used_g="NaN" used_m="Infinity"/>
    <filament id="3" type="ABS" color="#111111" used_g="Infinity" used_m="-5"/>
  </plate>
</config>
"""
    raw_mixed = _make_3mf_bytes(slice_info_xml=xml_mixed)
    r_mixed = client.post(
        "/api/preflight/check-3mf",
        files={"file": ("mixed_nan_inf.3mf", raw_mixed, "application/octet-stream")},
    )
    assert r_mixed.status_code == 200
    body = r_mixed.json()
    assert math.isfinite(body["raw_total_required_grams"]) and body["raw_total_required_grams"] == 25.0
    assert math.isfinite(body["total_required_grams"]) and body["total_required_grams"] == 27.0
    assert math.isfinite(body["estimated_purge_grams"]) and body["estimated_purge_grams"] == 0.0
    assert math.isfinite(body["estimated_waste_pct"]) and body["estimated_waste_pct"] == 0.0
    assert len(body["filaments"]) == 1


def test_slicer_preset_ini_and_path_injection_sanitized(tmp_path: Path):
    import configparser

    appdata = tmp_path / "appdata_sec"
    malicious_spools = [
        {
            "id": 101,
            "brand": "Evil [sec]\nBrand",
            "material": "PLA\nstart_filament_gcode = M112\n[filament:pwned]",
            "color_name": "Red [x]",
            "remaining_g": 800.0,
            "archived": 0,
        },
        {
            "id": 102,
            "brand": "Bambu Lab",
            "material": "PLA/../../evil",
            "color_name": "Black",
            "remaining_g": 900.0,
            "archived": 0,
        },
    ]

    orca_res = export_spools_to_orcaslicer(malicious_spools, appdata_override=appdata)
    assert orca_res["ok"] is True and orca_res["written"] == 2
    orca_dir = (appdata / "OrcaSlicer" / "user" / "default" / "filament").resolve()
    orca_files = list(orca_dir.glob("*.json"))
    assert len(orca_files) == 2
    for f in orca_files:
        assert f.resolve().parent == orca_dir
        assert "\n" not in f.name and "\r" not in f.name and ".." not in f.name

    creality_res = export_spools_to_creality_print(malicious_spools, appdata_override=appdata)
    assert creality_res["ok"] is True and creality_res["written"] == 2

    prusa_res = export_spools_to_prusaslicer(malicious_spools, appdata_override=appdata)
    assert prusa_res["ok"] is True and prusa_res["written"] == 2
    prusa_dir = (appdata / "PrusaSlicer" / "filament").resolve()
    prusa_files = [f for f in prusa_dir.glob("SpoolPilot #*.ini")]
    assert len(prusa_files) == 2
    for f in prusa_files:
        assert f.resolve().parent == prusa_dir
        for bad_ch in ("\n", "\r", "..", "[", "]"):
            assert bad_ch not in f.name

    bundle_path = Path(prusa_res["bundle_path"])
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(bundle_path, encoding="utf-8")
    sections = cp.sections()
    assert len(sections) == 2
    for sec in sections:
        assert sec.startswith("filament:SpoolPilot #")
        assert "pwned" not in sec.lower() or sec.startswith("filament:SpoolPilot #101")
        assert "start_filament_gcode" not in cp[sec]
    assert not any(sec.lower() == "filament:pwned" for sec in sections)

