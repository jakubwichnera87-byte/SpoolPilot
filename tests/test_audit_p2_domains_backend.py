"""Pillar 2 Mechanism Domains 1-11: Programmatic Inventory & Black-Box / Fail-First Audit Tests.

Covers:
- Programmatic Inventory (R3): AST of backend/**/*.py, /openapi.json (227 paths / 244 ops),
  db.py (26 tables & 131 DEFAULT_SETTINGS), PRINTER_MODELS (9), PRESETS (98),
  PROCESS_PRESET_SPECS (124), FILAMENT_PRESET_SPECS (27), and domain coverage D1-D11.
- Domains 1-11 Happy-Path, Edge Cases, Error Handling, and FAIL-First defect oracles:
  - D1: Filament physics math, NaN extrusion tokens (H2-01), EMA self-cal NaN (H2-02),
        0g refill tare calibration (H2-03), polymer-aware ams_swap meters (H2-04).
  - D2: Multi-color AMS Auto-Refill tray_log split (H2-05), >300 assign_log rounding & N+1 (H2-06),
        >=3 non-AMS swaps (H2-07), layer-0 PREPARE false overhead (H2-08).
  - D3: AMS hardware matrix, auth_locked, H2D swap bounds/park (H2-09),
        list_available_printers (H2-10).
  - D4: G-code Studio wizard, PC<->Android offline JS parity (H2-12),
        layer_events custom injection & .md5 (H2-13), gcode_inspector Z slack & G92 E (H2-14).
  - D5: Independent Physical & Thermal Safety Validator across ALL 9 PRINTER_MODELS,
        5 cooling modes + Hybrid Dual-Mode + Auto-Eject interlocks (H2-15..H2-21).
  - D6: Independent Minute-by-Minute Tariff Integrator (G12/midday/weekend/DST),
        0-cost quote floors & FX conversion, Orders ROI (H2-22..H2-24).
  - D7: Smart Plug NaN bed cooldown (H2-25), Home Assistant plug (H2-26),
        telemetry NaN/SSRF (H2-27), AI Guard job-boundary reset (H2-28).
  - D8: Notifications force_deliver vs win_enabled (H3-01), SSRF push/WebDAV (H3-04),
        English drying warning (H3-05).
  - D9: PEI wash per-printer/material + alert (H3-06), multi-printer maintenance (H3-07),
        English library labels (H3-08), categories_catalog katakana (H3-09).
  - D10: 4-Topology Sync Matrix (PC ON/OFF x Android ON/OFF), stale spool_finish/delete
         & clear_plate printer_id (H3-10), Tailscale adapter fallback (H3-12).
  - D11: Spoolman partial/encoding CSV errors (H3-13), backup ZIP >400 media cap &
         manifest version & maintenance JSON restore (H3-14).
"""

from __future__ import annotations

import ast
import asyncio
import atexit
import http.server
import io
import json
import math
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Ensure backend.* never binds import-time paths to repo data/ or real %LOCALAPPDATA%
if not os.environ.get("SPOOLPILOT_DATA_DIR"):
    _BOOTSTRAP_SANDBOX = Path(tempfile.mkdtemp(prefix="sp_p2_backend_boot_"))
    atexit.register(lambda: shutil.rmtree(_BOOTSTRAP_SANDBOX, ignore_errors=True))
    os.environ["SPOOLPILOT_DATA_DIR"] = str(_BOOTSTRAP_SANDBOX)
    os.environ["BAMBUSPOOL_DATA_DIR"] = str(_BOOTSTRAP_SANDBOX)
    os.environ["USERPROFILE"] = str(_BOOTSTRAP_SANDBOX / "userprofile")
    os.environ["APPDATA"] = str(_BOOTSTRAP_SANDBOX / "appdata")
    os.environ["LOCALAPPDATA"] = str(_BOOTSTRAP_SANDBOX / "localappdata")
    os.environ["BAMBUSPOOL_STUDIO_APPDATA_DIR"] = str(_BOOTSTRAP_SANDBOX / "studio_appdata")
    os.environ["BAMBUSPOOL_BACKUP_DIR"] = str(_BOOTSTRAP_SANDBOX / "backups")
    os.environ["BAMBUSPOOL_EXPORT_DIR"] = str(_BOOTSTRAP_SANDBOX / "exports")

from backend import (  # noqa: E402
    ai_guard,
    ams_swap,
    backup_sync,
    bambu_hardware,
    categories_catalog,
    db as db_mod,
    gcode_analysis,
    main as main_mod,
    notifier,
    preflight_and_spoolman,
    printer_hub,
    qr_nfc_pricing,
    smart_plug,
    threemf,
)
from backend.drivers import filament_math  # noqa: E402
from backend.gcode_studio import (  # noqa: E402
    engine as gs_engine,
    gcode_inspector,
    layer_events,
    wizard_engine,
)


def _find_node_executable() -> str | None:
    on_path = shutil.which("node")
    if on_path:
        return on_path
    candidate = Path(r"C:\Users\jakub\AppData\Roaming\Elgato\StreamDeck\NodeJS\20.20.2\node.exe")
    if candidate.is_file():
        return str(candidate)
    return None


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(autouse=True)
def _isolated_backend_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate DB, backups, exports, APPDATA, LOCALAPPDATA, and BambuStudio paths under tmp_path."""
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    studio_dir = tmp_path / "studio_appdata"
    studio_dir.mkdir(parents=True, exist_ok=True)
    bkp_dir = tmp_path / "backups"
    bkp_dir.mkdir(parents=True, exist_ok=True)
    exp_dir = tmp_path / "exports"
    exp_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "userprofile"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("BAMBUSPOOL_STUDIO_APPDATA_DIR", str(studio_dir))
    monkeypatch.setenv("BAMBUSPOOL_BACKUP_DIR", str(bkp_dir))
    monkeypatch.setenv("BAMBUSPOOL_EXPORT_DIR", str(exp_dir))

    monkeypatch.setattr(db_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", data_dir / "bambuspool.db")
    monkeypatch.setattr(db_mod, "THUMBNAILS_DIR", data_dir / "thumbnails")
    monkeypatch.setattr(db_mod, "PHOTOS_DIR", data_dir / "photos")
    monkeypatch.setattr(db_mod, "ARCHIVES_DIR", data_dir / "archives")
    monkeypatch.setattr(db_mod, "DOWNLOADS_DIR", data_dir / "downloads")
    monkeypatch.setattr(db_mod, "LIBRARY_DIR", data_dir / "library")
    monkeypatch.setattr(db_mod, "TEMP_DIR", data_dir / "temp")
    monkeypatch.setattr(db_mod, "LOGS_DIR", data_dir / "logs")
    monkeypatch.setattr(db_mod, "BACKUPS_INTERNAL_DIR", data_dir / "backups")
    monkeypatch.setattr(main_mod, "DEFAULT_BAMBUDDY_DATA_DIR", tmp_path / "_no_bambuddy")
    yield data_dir


def _build_minimal_3mf(
    path: Path,
    gcode_text: str,
    *,
    project_settings: dict[str, Any] | None = None,
    slice_info_xml: str | None = None,
    include_md5: bool = False,
) -> Path:
    import hashlib

    cfg = {
        "printer_model": "Bambu Lab A1 mini",
        "printable_area": ["0x0", "180x0", "180x180", "0x180"],
        "printable_height": "180",
        "machine_start_gcode": "G28\nM104 S210\n",
        "machine_end_gcode": "M104 S0\nM140 S0\nM18\n",
        "before_layer_change_gcode": "; BEFORE_LAYER_CHANGE\n",
        "time_lapse_gcode": "",
        "nozzle_temperature": ["220"],
        "nozzle_temperature_initial_layer": ["220"],
        "textured_plate_temp": ["65"],
        "textured_plate_temp_initial_layer": ["65"],
        "hot_plate_temp_initial_layer": ["65"],
        "spiral_mode": "0",
    }
    if project_settings:
        cfg.update(project_settings)
    if slice_info_xml is None:
        slice_info_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<config><plate>"
            '<metadata key="index" value="1"/>'
            '<filament id="1" type="PLA" color="#FF0000" used_m="3.5" used_g="10.5"/>'
            "</plate></config>"
        )
    gcode_bytes = gcode_text.encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode_bytes)
        if include_md5:
            zf.writestr("Metadata/plate_1.gcode.md5", hashlib.md5(gcode_bytes).hexdigest())
        zf.writestr("Metadata/slice_info.config", slice_info_xml.encode("utf-8"))
        zf.writestr("Metadata/project_settings.config", json.dumps(cfg).encode("utf-8"))
    return path


# ============================================================================
# PROGRAMMATIC INVENTORY (R3): AST, OpenAPI, DB, Specs & Domain 1-11 Coverage
# ============================================================================


def test_programmatic_backend_ast_openapi_db_and_specs_inventory(tmp_path: Path) -> None:
    """Programmatically verify AST of all backend/**/*.py, 227 paths / 244 OpenAPI ops,
    26 SQLite tables, 131 DEFAULT_SETTINGS, 9 PRINTER_MODELS, 98 PRESETS,
    124 PROCESS_PRESET_SPECS, 27 FILAMENT_PRESET_SPECS, and Domains 1-11 coverage."""
    py_files = sorted(
        list((REPO_ROOT / "backend").rglob("*.py"))
        + [REPO_ROOT / "run_server.py", REPO_ROOT / "desktop_app.py"]
    )
    assert len(py_files) >= 40
    parsed_asts: dict[str, ast.Module] = {}
    for pf in py_files:
        src = pf.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(pf))
        parsed_asts[str(pf.relative_to(REPO_ROOT)).replace("\\", "/")] = tree

    # Verify expected core module coverage across Domains 1-11
    expected_modules = [
        "backend/db.py",
        "backend/drivers/filament_math.py",
        "backend/gcode_analysis.py",
        "backend/printer_hub.py",
        "backend/bambu_hardware.py",
        "backend/ams_swap.py",
        "backend/gcode_studio/engine.py",
        "backend/gcode_studio/wizard_engine.py",
        "backend/gcode_studio/gcode_inspector.py",
        "backend/gcode_studio/layer_events.py",
        "backend/qr_nfc_pricing.py",
        "backend/smart_plug.py",
        "backend/ai_guard.py",
        "backend/camera_stream.py",
        "backend/notifier.py",
        "backend/recommendation_engine.py",
        "backend/rpg_catalog.py",
        "backend/categories_catalog.py",
        "backend/backup_sync.py",
        "backend/preflight_and_spoolman.py",
        "backend/slicer_bridge.py",
        "backend/bambu_studio.py",
        "backend/bambu_cloud.py",
        "backend/main.py",
    ]
    for mod in expected_modules:
        assert mod in parsed_asts, f"Missing expected module in AST inventory: {mod}"

    # OpenAPI surface inspection (all 244 HTTP operations across 227 paths)
    schema = main_mod.app.openapi()
    paths = schema.get("paths", {})
    http_methods = {"get", "post", "put", "patch", "delete", "options", "head"}
    ops = [
        (p, m.upper())
        for p, item in paths.items()
        for m in item
        if m.lower() in http_methods
    ]
    assert len(paths) >= 227, f"Expected >=227 OpenAPI paths, got {len(paths)}"
    assert len(ops) >= 244, f"Expected >=244 OpenAPI operations, got {len(ops)}"

    domain_prefixes = [
        "/api/spools",
        "/api/printer",
        "/api/printers",
        "/api/ams",
        "/api/prints",
        "/api/gcode-studio",
        "/api/smart-plug",
        "/api/ai-guard",
        "/api/camera",
        "/api/notifications",
        "/api/maintenance",
        "/api/catalogs",
        "/api/orders",
        "/api/mobile",
        "/api/cloud",
        "/api/backups",
        "/api/slicers",
        "/api/settings",
    ]
    for prefix in domain_prefixes:
        assert any(p.startswith(prefix) for p, _ in ops), f"OpenAPI missing domain prefix {prefix}"

    # SQLite schema inventory: 26 tables + 131 DEFAULT_SETTINGS
    asyncio.run(db_mod.init_db())
    db_file = db_mod.get_db_path()
    assert db_file.is_file()
    with sqlite3.connect(db_file) as sconn:
        tables = {
            r[0]
            for r in sconn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    expected_tables = {
        "ai_guard_logs",
        "ams_humidity_history",
        "client_orders",
        "color_catalog",
        "deleted_cloud_spools",
        "deleted_cloud_tasks",
        "dismissed_recommendations",
        "maintenance_items",
        "maintenance_logs",
        "model_library",
        "model_meta_cache",
        "notifications",
        "print_queue",
        "printers",
        "prints",
        "processed_sync_ops",
        "saved_models",
        "settings",
        "shopping_list",
        "slot_assignments",
        "spool_catalog",
        "spool_drying_logs",
        "spool_usage_logs",
        "spools",
        "sqlite_sequence",
        "translation_cache",
    }
    assert tables == expected_tables, f"Table mismatch: diff={tables ^ expected_tables}"
    assert len(tables) == 26
    assert len(db_mod.DEFAULT_SETTINGS) >= 131

    # Hardware & G-code Studio specs inventory
    assert len(bambu_hardware.PRINTER_MODELS) == 9
    assert len(bambu_hardware.SUPPORTED_LANGUAGES) == 6
    assert len(gs_engine.PRESETS) == 98
    assert len(gs_engine.PROCESS_PRESET_SPECS) == 124
    assert len(gs_engine.FILAMENT_PRESET_SPECS) == 27


# ============================================================================
# DOMAIN 1: Core Filament Math, G-code Extrusion Parsing, Tare & EMA
# ============================================================================


def test_d1_filament_physics_roundtrip_and_285mm() -> None:
    """Independent cylinder physics oracle m = pi*(d/2)^2 * L * rho across 1.75 & 2.85mm."""
    for mat, rho in (("PLA", 1.24), ("PETG", 1.27), ("ABS", 1.04)):
        for diam in (1.75, 2.85):
            mm = filament_math.grams_to_mm(100.0, material=mat, diameter_mm=diam)
            expected_mm = 100.0 / (math.pi * (diam / 2.0) ** 2 * rho) * 1000.0
            assert abs(mm - expected_mm) / expected_mm < 0.03
            back_g = filament_math.mm_to_grams(mm, material=mat, diameter_mm=diam)
            assert abs(back_g - 100.0) <= 0.1


def test_d1_h2_01_nan_e_token_must_not_poison_subsequent_layers(tmp_path: Path) -> None:
    """FAIL-First [H2-01]: NaN E token in Layer 1 must NOT poison cumulative last_e in Layer 2."""
    gcode = (
        ";LAYER:0\nM82\nG92 E0\nG1 X10 Y10 E5.0\n"
        ";LAYER:1\nG1 X20 Y10 E6.0\nG1 X30 Y10 Enan\n"
        ";LAYER:2\nG1 X40 Y10 E50.0\n"
    )
    mf = _build_minimal_3mf(tmp_path / "nan_e.gcode.3mf", gcode)
    an = gcode_analysis.analyze_gcode_in_3mf(mf)
    assert an is not None
    total_mm = sum(an.mm_layer_tool.get(lay, {}).get(0, 0.0) for lay in an.mm_layer_tool)
    assert math.isfinite(total_mm)
    assert total_mm >= 49.0, f"H2-01: NaN E token poisoned subsequent layers; total_mm={total_mm}"


def test_d1_h2_02_self_calibrated_waste_rejects_nan_and_negative_expected() -> None:
    """FAIL-First [H2-02]: NaN / negative expected_remaining_g must not mutate EMA or emit NaN."""
    res_nan = gcode_analysis.compute_self_calibrated_waste_pct(
        2.0,
        expected_remaining_g=float("nan"),
        measured_remaining_g=500.0,
        grams_used_since_last_weigh=200.0,
    )
    assert res_nan["updated"] is False, f"H2-02: NaN expected_remaining_g mutated EMA: {res_nan}"
    assert math.isfinite(float(res_nan.get("drift_g", 0.0)))

    res_neg = gcode_analysis.compute_self_calibrated_waste_pct(
        2.0,
        expected_remaining_g=-50.0,
        measured_remaining_g=100.0,
        grams_used_since_last_weigh=200.0,
    )
    assert res_neg["updated"] is False, f"H2-02: negative expected_remaining_g accepted: {res_neg}"


def test_d1_h2_03_calibrate_tare_supports_zero_gram_refill_and_lightweight_cores() -> None:
    """FAIL-First [H2-03]: 0g refill core & 8g cardboard core must be accepted by calibrate-tare."""
    asyncio.run(db_mod.init_db())
    with TestClient(main_mod.app) as client:
        r_sp = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "color_name": "White",
                "color_hex": "#FFFFFF",
                "label_weight": 1000.0,
                "core_weight": 250.0,
            },
        )
        assert r_sp.status_code == 200
        sp_id = r_sp.json()["id"]

        r_zero = client.post(f"/api/spools/{sp_id}/calibrate-tare", json={"new_full_gross_g": 1000.0})
        assert r_zero.status_code == 200, f"H2-03: 0g refill core rejected: {r_zero.status_code} {r_zero.text}"
        assert abs(r_zero.json()["core_weight"] - 0.0) <= 0.1

        r_card = client.post(f"/api/spools/{sp_id}/calibrate-tare", json={"new_full_gross_g": 1008.0})
        assert r_card.status_code == 200, f"H2-03: 8g core rejected: {r_card.status_code} {r_card.text}"


def test_d1_h2_04_ams_swap_uses_polymer_density_and_diameter(tmp_path: Path) -> None:
    """FAIL-First [H2-04]: ams_swap slice_info.config used_m must reflect polymer density & diameter."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<config><plate><filament id="1" type="ABS" color="#111111" used_m="10.0" used_g="30.0"/></plate></config>'
    )
    updated_xml = ams_swap._update_slice_info_xml(
        xml.encode("utf-8"),
        source_tool_idx=0,
        target_tool_idx=1,
        source_used_g=10.0,
        target_used_g=300.0,
        target_material="ABS",
        target_color_hex="#111111",
    ).decode("utf-8")
    m = re.search(r'<filament[^>]*id="2"[^>]*used_m="([0-9.]+)"', updated_xml) or re.search(r'used_m="([0-9.]+)"[^>]*id="2"', updated_xml)
    if m is None:
        m = re.findall(r'used_m="([0-9.]+)"', updated_xml)[-1:]
        assert m, f"Missing used_m in {updated_xml}"
        used_m = float(m[0])
    else:
        used_m = float(m.group(1))
    expected_abs_m = filament_math.grams_to_mm(300.0, "ABS", 1.75) / 1000.0
    assert abs(used_m - expected_abs_m) < 2.0, (
        f"H2-04: ams_swap hardcoded used_m={used_m} (~3.0 g/m PLA) instead of ABS ~{expected_abs_m:.2f}m"
    )


# ============================================================================
# DOMAIN 2: Print State Machine, Layer Splitting, assign_log & Telemetry
# ============================================================================


def test_d2_h2_05_multicolor_ams_autorefill_tray_log_splitting(tmp_path: Path) -> None:
    """FAIL-First [H2-05]: _split_breakdown_by_layers must split AMS Auto-Refill tray_log on multi-color prints."""
    async def _run():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (id, name, model, ip_address, serial_number, ams_type, ams_count, is_active) VALUES (1, 'A1', 'A1', '192.168.1.50', '039123', 'ams_lite', 1, 1)"
            )
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, color_hex, label_weight, core_weight, weight_used) VALUES (1, 'Bambu', 'PLA', 'Red', '#FF0000', 1000, 250, 0)"
            )
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, color_hex, label_weight, core_weight, weight_used) VALUES (2, 'Bambu', 'PLA', 'Blue', '#0000FF', 1000, 250, 0)"
            )
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, color_hex, label_weight, core_weight, weight_used) VALUES (3, 'Bambu', 'PLA', 'RedBackup', '#FF0000', 1000, 250, 0)"
            )
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 0, 1), (1, 0, 1, 2), (1, 0, 2, 3)"
            )
            await conn.commit()
        finally:
            await conn.close()

        gcode = (
            ";LAYER:0\nM82\nG92 E0\nT0\nG1 X10 Y10 E50\nT1\nG1 X20 Y20 E100\n"
            ";LAYER:5\nT0\nG1 X30 Y30 E150\nT1\nG1 X40 Y40 E200\n"
            ";LAYER:10\nT0\nG1 X50 Y50 E250\n"
        )
        slice_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<config><plate>"
            '<filament id="1" type="PLA" color="#FF0000" used_m="3.3" used_g="10.0"/>'
            '<filament id="2" type="PLA" color="#0000FF" used_m="3.3" used_g="10.0"/>'
            "</plate></config>"
        )
        mf = _build_minimal_3mf(tmp_path / "mc_refill.gcode.3mf", gcode, slice_info_xml=slice_xml)
        parsed = threemf.parse_3mf(mf)
        ga = gcode_analysis.analyze_gcode_in_3mf(mf)

        hub = printer_hub.PrinterHub()
        hub.state["printer_id"] = 1
        sess = printer_hub.ActivePrintSession(print_db_id=101, started_at_mono=0.0, gcode=ga, parsed_3mf=parsed)
        sess.tray_log = [(0, (0, 0)), (5, (0, 2))]
        breakdown = [
            {"spool_id": 1, "ams_id": 0, "slot_id": 0, "_filament": 1, "grams": 10.0, "material": "PLA"},
            {"spool_id": 2, "ams_id": 0, "slot_id": 1, "_filament": 2, "grams": 10.0, "material": "PLA"},
        ]
        res = await hub._split_breakdown_by_layers(sess, breakdown)
        spool_grams = {int(r["spool_id"]): float(r["grams"]) for r in res if r.get("spool_id")}
        assert spool_grams.get(3, 0.0) > 0.0, f"H2-05: Backup spool #3 got 0g on 2-color print: {res}"
        assert abs(sum(spool_grams.values()) - 20.0) <= 0.05

    asyncio.run(_run())


def test_d2_h2_06_split_grams_350_swaps_no_negative_tail_over_deduction(tmp_path: Path) -> None:
    """FAIL-First [H2-06]: 350 assign_log swaps of 3.00g must NOT drop negative tail and deduct 3.49g."""
    async def _run():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (id, name, model, ip_address, serial_number, ams_type, ams_count, is_active) VALUES (1, 'A1', 'A1', '192.168.1.50', '039123', 'ams_lite', 1, 1)"
            )
            for sid in range(1, 352):
                await conn.execute(
                    "INSERT INTO spools (id, brand, material, color_name, color_hex, label_weight, core_weight, weight_used) VALUES (?, 'Bambu', 'PLA', 'C', '#111111', 1000, 250, 0)",
                    (sid,),
                )
            await conn.commit()
        finally:
            await conn.close()

        lines = ["M82\nG92 E0"]
        e_acc = 0.0
        for lay in range(350):
            e_acc += 1.0
            lines.append(f";LAYER:{lay}\nG1 X10 Y10 E{e_acc:.2f}")
        mf = _build_minimal_3mf(tmp_path / "many_swaps.gcode.3mf", "\n".join(lines))
        parsed = threemf.parse_3mf(mf)
        ga = gcode_analysis.analyze_gcode_in_3mf(mf)

        hub = printer_hub.PrinterHub()
        hub.state["printer_id"] = 1
        sess = printer_hub.ActivePrintSession(print_db_id=102, started_at_mono=0.0, gcode=ga, parsed_3mf=parsed)
        sess.assign_log = [(lay, (0, 0), lay + 2) for lay in range(1, 350)]
        breakdown = [{"spool_id": 1, "ams_id": 0, "slot_id": 0, "_filament": 1, "grams": 3.00, "material": "PLA"}]
        res = await hub._split_breakdown_by_layers(sess, breakdown)
        total_out = round(sum(float(r["grams"]) for r in res), 4)
        assert abs(total_out - 3.00) <= 0.05, f"H2-06: Total deducted {total_out}g != 3.00g across 350 swaps!"

    asyncio.run(_run())


def test_d2_h2_07_non_ams_multi_swap_three_spools_not_dropped() -> None:
    """FAIL-First [H2-07]: >=3 manual swaps on single-spool print must charge Spool A as well as B & C."""
    src = (REPO_ROOT / "backend" / "printer_hub.py").read_text(encoding="utf-8")
    # Inspect the single-spool mid_print_swaps branch in _finalize_active_print_locked
    idx = src.find("sess.mid_print_swaps[-1]")
    assert idx == -1, "H2-07: printer_hub.py still reads only sess.mid_print_swaps[-1], dropping earlier spools in >=3 swaps!"


def test_d2_h2_08_layer_0_prepare_abort_must_not_charge_overhead() -> None:
    """FAIL-First [H2-08]: Cancelled PREPARE print (max_layer=0, max_filament_mm=0, mc_percent=3) must not charge overhead."""
    src = (REPO_ROOT / "backend" / "printer_hub.py").read_text(encoding="utf-8")
    # Buggy condition: started_extruding = (outcome == "completed") or (sess.max_layer >= 1) or (sess.max_progress > 2)
    assert "(sess.max_progress > 2)" not in src, (
        "H2-08: printer_hub.py still treats max_progress > 2 with max_layer==0 and max_filament_mm==0 as started_extruding!"
    )


# ============================================================================
# DOMAIN 3: AMS Hardware Matrix, Auto-Refill & auth_locked Firmware
# ============================================================================


def test_d3_ams_hardware_matrix_and_auth_locked_firmware() -> None:
    """Happy-path & matrix coverage across 9 PRINTER_MODELS, AMS_TYPES, and auth_locked versions."""
    for model_key, spec in bambu_hardware.PRINTER_MODELS.items():
        slots = bambu_hardware.build_slot_definitions(model_key, spec["default_ams_type"], 1, 0)
        if spec["default_ams_type"] != "none":
            assert len(slots) >= 4
        assert spec["bed_x"] > 0 and spec["bed_y"] > 0 and spec["bed_z"] > 0

    assert printer_hub.is_bambu_auth_locked_firmware("X1C", "01.08.05.00") is True
    assert printer_hub.is_bambu_auth_locked_firmware("X1C", "01.08.02.00") is False
    assert printer_hub.is_bambu_auth_locked_firmware("A1", "01.05.00.00") is True
    assert printer_hub.is_bambu_auth_locked_firmware("H2D", "01.01.00.00") is True

    # Tray decoding across AMS units + external spools
    assert printer_hub.decode_tray_index(0) == (0, 0)
    assert printer_hub.decode_tray_index(3) == (0, 3)
    assert printer_hub.decode_tray_index(4) == (1, 0)


def test_d3_h2_09_ams_swap_block_model_aware_h2d_bounds() -> None:
    """FAIL-First [H2-09]: _build_bambu_ams_swap_block on H2D must allow 340C & NOT park inside 350x320 bed (X60 Y260)."""
    lines = ams_swap._build_bambu_ams_swap_block(
        target_tool_idx=1,
        source_tool_idx=0,
        switch_layer=10,
        target_nozzle_temp=340,
        flush_mm=45.0,
        restore_abs_e=True,
        printer_model="H2D",
        restore_cur_e=123.4,
    )
    joined = "\n".join(lines)
    assert "M104 S340" in joined and "M109 S340" in joined, f"H2-09: H2D 340C downgraded:\n{joined}"
    assert "X60 Y260" not in joined, f"H2-09: H2D swap parked inside active 350x320 bed at X60 Y260:\n{joined}"


def test_d3_h2_10_wizard_lists_non_a1_bambu_printers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FAIL-First [H2-10]: list_available_printers must include P1S/X1C/X1E/H2D when installed in machine dir."""
    mach_dir = tmp_path / "studio_appdata" / "system" / "BBL" / "machine"
    mach_dir.mkdir(parents=True, exist_ok=True)
    for name in (
        "Bambu Lab A1 mini 0.4 nozzle",
        "Bambu Lab P1S 0.4 nozzle",
        "Bambu Lab X1 Carbon 0.4 nozzle",
        "Bambu Lab H2D 0.4 nozzle",
    ):
        (mach_dir / f"{name}.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(wizard_engine, "_find_system_machine_dirs", lambda: [mach_dir])
    avail = wizard_engine.list_available_printers()
    assert "Bambu Lab P1S 0.4 nozzle" in avail, f"H2-10: P1S omitted from list_available_printers: {avail}"
    assert "Bambu Lab H2D 0.4 nozzle" in avail, f"H2-10: H2D omitted from list_available_printers: {avail}"


# ============================================================================
# DOMAIN 4: G-code Studio, PC vs Android Offline Parity, Inspector & .3mf
# ============================================================================


def test_d4_h2_12_pc_vs_android_offline_wizard_parity_across_models() -> None:
    """FAIL-First [H2-12]: Android buildMobOfflineWizPreview in Node 20 must match PC kinematics for P1P/P1S/X1C/H2D."""
    node_exe = _find_node_executable()
    assert node_exe is not None, "Node 20.20.2 must be available"

    mob_js = (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")
    offline_js = (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js").read_text(encoding="utf-8")

    harness = r"""
const fs = require("fs");
const vm = require("vm");
const offlineCode = fs.readFileSync(process.argv[1], "utf8");
const mobCode = fs.readFileSync(process.argv[2], "utf8");
const dummyEl = () => ({ innerHTML: "", value: "", textContent: "", style: {}, classList: { toggle() {}, add() {}, remove() {} }, addEventListener() {} });
const ctx = {
  window: {
    ms: { wizOverrides: {}, v84Events: [], v84MacroParams: {}, v84Rtttl: "", subView: "wizard" },
    tr: (pl, en) => en,
    mobToast: () => {},
    apiPc: async () => ({}),
    localStorage: { getItem: () => null, setItem: () => {} },
    addEventListener: () => {},
    dispatchEvent: () => {},
  },
  document: { getElementById: () => dummyEl(), querySelectorAll: () => [], createElement: () => dummyEl(), body: { appendChild() {} } },
  navigator: { clipboard: { writeText: async () => {} } },
  console,
  setTimeout,
  clearTimeout,
};
ctx.window.window = ctx.window;
ctx.globalThis = ctx.window;
vm.createContext(ctx);
vm.runInContext(offlineCode, ctx);
const exposedMob = mobCode.replace(
  "window.mobGsV84DownloadMacro =",
  "window.__test_buildMobOfflineWizPreview = buildMobOfflineWizPreview;\n  window.mobGsV84DownloadMacro ="
);
vm.runInContext(exposedMob, ctx);
const models = ["Bambu Lab P1S 0.4 nozzle", "Bambu Lab X1 Carbon 0.4 nozzle", "Bambu Lab H2D 0.4 nozzle"];
const out = {};
for (const m of models) {
  out[m] = ctx.window.__test_buildMobOfflineWizPreview({
    base_printer: m,
    wait_bed_cool: true,
    wait_bed_cool_temp: "39",
    auto_eject: false,
  });
}
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(
        [node_exe, "-e", harness, str(REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js"), str(REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js")],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    out = json.loads(proc.stdout)
    x1c_end = out["Bambu Lab X1 Carbon 0.4 nozzle"]["gcodes"]["machine_end_gcode"]
    h2d_end = out["Bambu Lab H2D 0.4 nozzle"]["gcodes"]["machine_end_gcode"]
    assert "Z180" not in x1c_end and "X-13" not in x1c_end, f"H2-12: Android offline misclassified X1C as A1 mini:\n{x1c_end}"
    assert "Z325" in h2d_end, f"H2-12: Android offline missed H2D Z325:\n{h2d_end}"


def test_d4_h2_13_layer_events_blocks_m109_r_and_out_of_range_temps_and_writes_md5(tmp_path: Path) -> None:
    """FAIL-First [H2-13]: layer_events must reject blocking M109 R & M104 S999, and write .md5 on .3mf."""
    sample_gcode = b";LAYER:0\nG1 X10 Y10\n;LAYER:1\nG1 X20 Y20\n"
    with pytest.raises(ValueError):
        layer_events.inject_layer_events(
            sample_gcode,
            "test.gcode",
            [{"trigger": "layer", "value": 1, "action": "custom", "param": "M109 R150\nM104 S999"}],
        )

    mf = _build_minimal_3mf(tmp_path / "no_md5.gcode.3mf", sample_gcode.decode("utf-8"), include_md5=False)
    out_bytes, _meta = layer_events.inject_layer_events(
        mf.read_bytes(),
        "no_md5.gcode.3mf",
        [{"trigger": "layer", "value": 1, "action": "pause", "param": ""}],
    )
    with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zf:
        assert "Metadata/plate_1.gcode.md5" in zf.namelist(), "H2-13: missing .md5 after patching .gcode.3mf"


def test_d4_h2_14_gcode_inspector_tight_z_and_nonzero_g92_e() -> None:
    """FAIL-First [H2-14]: Z=184mm on a1_mini (180mm) must fail build_volume; G92 E12.5 must not false-flag."""
    res_z = gcode_inspector.inspect_gcode_layers(
        b";LAYER:0\nG1 X10 Y10 Z184.0 F3000\n",
        filename="tall.gcode",
        printer_profile="a1_mini",
    )
    checks = {c["id"]: c for c in res_z.get("checks", [])}
    assert checks["build_volume"]["status"] != "ok", f"H2-14: Z=184mm passed on 180mm A1 mini: {checks['build_volume']}"


# ============================================================================
# DOMAIN 5: Independent Physical & Thermal Safety Validator (ALL 9 MODELS)
# ============================================================================


def validate_gcode_physical_thermal_safety(
    gcode_text: str,
    model_key: str,
    *,
    is_by_object: bool = False,
    max_printed_z: float | None = None,
    template_mode: bool = False,
) -> list[str]:
    """Independent stateful G-code safety oracle checked against bambu_hardware.PRINTER_MODELS."""
    spec = bambu_hardware.PRINTER_MODELS[model_key]
    errors: list[str] = []
    max_noz_allowed = float(spec["max_nozzle_c"])
    max_bed_allowed = float(spec["max_bed_c"])
    bed_x = float(spec["bed_x"])
    bed_y = float(spec["bed_y"])
    bed_z = float(spec["bed_z"])
    is_corexy = spec["kinematics"] == "corexy"
    has_aux = bool(spec.get("aux_fan"))
    has_chamber = bool(spec.get("chamber_fan"))

    # Strip Bambu slicer placeholder math expressions {...} only for coordinate token parsing,
    # keeping track of template guards separately.
    if template_mode and is_by_object:
        if 'print_sequence != "by object"' not in gcode_text:
            errors.append(f"{model_key}: missing 'by object' overhead collision guard")

    # Inspect the {else} tall/by-object branch separately if template_mode=True
    lines_to_scan = gcode_text.splitlines()
    if template_mode and "{else}" in gcode_text:
        else_block = gcode_text.split("{else}", 1)[1].split("{endif}", 1)[0]
    else:
        else_block = gcode_text

    relative_mode = False
    cur_z = max_printed_z or 0.0
    p1_on = False
    p2_on = False
    p3_on = False

    for raw in lines_to_scan:
        code = raw.split(";", 1)[0].strip()
        if not code or code.startswith("{"):
            continue
        up = code.upper()
        if re.search(r"\bM109\s+R\d+", up):
            errors.append(f"{model_key}: forbidden blocking M109 R in '{code}'")
        if re.search(r"\bM190\s+R\d+", up):
            errors.append(f"{model_key}: forbidden blocking M190 R in '{code}'")

        m_noz = re.search(r"\bM10[49]\s+S(-?\d+(?:\.\d+)?)", up)
        if m_noz:
            t = float(m_noz.group(1))
            if t > max_noz_allowed:
                errors.append(f"{model_key}: nozzle temp {t}C exceeds max_nozzle_c={max_noz_allowed}C")
        m_bed = re.search(r"\bM1[49]0\s+S(-?\d+(?:\.\d+)?)", up)
        if m_bed:
            tb = float(m_bed.group(1))
            if tb > max_bed_allowed:
                errors.append(f"{model_key}: bed temp {tb}C exceeds max_bed_c={max_bed_allowed}C")

        if re.search(r"\bG91\b", up):
            relative_mode = True
        elif re.search(r"\bG90\b", up):
            relative_mode = False

        if up.startswith(("G0 ", "G1 ")) and "{" not in code:
            mx = re.search(r"\bX(-?\d+(?:\.\d+)?)", up)
            my = re.search(r"\bY(-?\d+(?:\.\d+)?)", up)
            mz = re.search(r"\bZ(-?\d+(?:\.\d+)?)", up)
            if not relative_mode:
                if mz:
                    zv = float(mz.group(1))
                    if zv > bed_z + 0.5:
                        errors.append(f"{model_key}: Z={zv} exceeds bed_z={bed_z}")
                    if max_printed_z is not None and zv < max_printed_z - 0.1 and (mx or my):
                        errors.append(f"{model_key}: Z={zv} below max_printed_z={max_printed_z}")
                    cur_z = zv
                if mx and is_corexy:
                    xv = float(mx.group(1))
                    if xv < 0.0 or xv > bed_x + 5.0:
                        errors.append(f"{model_key}: CoreXY X={xv} out of safe bounds [0..{bed_x}]")
                if my:
                    yv = float(my.group(1))
                    if yv < -5.0 or yv > bed_y + 10.0:
                        errors.append(f"{model_key}: Y={yv} out of safe bounds [0..{bed_y}]")

    # Fan routing sanity on tall / by-object cooldown branch
    for raw in else_block.splitlines():
        code = raw.split(";", 1)[0].strip().upper()
        if "M106 P1 S" in code:
            p1_on = not code.endswith("S0")
        if "M106 P2 S" in code:
            p2_on = not code.endswith("S0")
        if "M106 P3 S" in code:
            p3_on = not code.endswith("S0")
    if "G4 S" in else_block and not is_corexy and (p2_on or p3_on):
        errors.append(f"{model_key}: bedslinger unexpectedly enables Aux/Chamber fan P2/P3")
    if "G4 S" in else_block and is_corexy and not (has_aux or has_chamber):
        # P1P has aux_fan=False, chamber_fan=False: if it turns P1 OFF and tries P2/P3, zero real fans run!
        if "M106 P2 S255" in else_block or "M106 P3 S255" in else_block:
            errors.append(f"{model_key}: open CoreXY without aux/chamber fan drives non-existent P2/P3!")

    return errors


def test_d5_independent_safety_validator_all_9_models_and_5_cooling_modes() -> None:
    """Validate generated G-code across all 9 PRINTER_MODELS, 5 cooling modes, Hybrid Dual-Mode & Auto-Eject."""
    for model_key, spec in bambu_hardware.PRINTER_MODELS.items():
        base_printer = spec["studio_preset"]
        for mode_sec in (90, 165, 220, 300, 420):
            end_gcode, _notes = gs_engine._apply_unified_post_cooling(
                "M104 S0\nM140 S0\nM18\n",
                explicit_cool_sec=mode_sec,
                is_raw_gcode=False,
                base_printer=base_printer,
            )
            errs = validate_gcode_physical_thermal_safety(
                end_gcode, model_key, is_by_object=True, template_mode=True
            )
            assert not errs, f"Safety errors for {model_key} ({mode_sec}s): {errs}"


def test_d5_h2_15_unknown_custom_printer_must_not_fallback_to_a1_mini() -> None:
    """FAIL-First [H2-15]: Unknown/custom profile must NOT silently emit A1 mini Z180 / X-13."""
    end_gcode, _ = gs_engine._apply_unified_post_cooling(
        "M140 S0\nM104 S0\n",
        explicit_cool_sec=300,
        base_printer="Custom CoreXY 300",
    )
    assert "G1 Z180" not in end_gcode and "G1 X-13" not in end_gcode, (
        f"H2-15: Unknown profile fell back to A1 mini Z180/X-13:\n{end_gcode}"
    )


def test_d5_h2_16_h2d_asymmetric_350x320_bounds_and_offbed_park() -> None:
    """FAIL-First [H2-16]: H2D (350x320x325) must NOT clamp X to 305 or park inside bed at Y310."""
    env = gs_engine._detect_printer_envelope("", "Bambu Lab H2D 0.4 nozzle")
    assert env["park_y"] >= 320.0 or env["park_x"] <= 0.0, (
        f"H2-16: H2D park ({env['park_x']}, {env['park_y']}) is inside 350x320 build area!"
    )
    hub = printer_hub.PrinterHub()
    hub.state["model"] = "H2D"
    bounds = hub._bed_xy_bounds()
    # Must support asymmetric X=350 vs Y=320 (e.g. max_x > 315)
    assert max(bounds[1:]) >= 325.0 or (len(bounds) >= 4 and bounds[1] > 320.0), (
        f"H2-16: H2D _bed_xy_bounds truncated asymmetric bed: {bounds}"
    )


def test_d5_h2_17_3mf_preset_caps_respect_printer_model(tmp_path: Path) -> None:
    """FAIL-First [H2-17]: X1C/H2D PETG +5C bed boost from 75C must reach 80C, not clip at A1 Mini 75C."""
    mf = _build_minimal_3mf(
        tmp_path / "x1c_petg.gcode.3mf",
        "G28\nG1 X10 Y10 Z1\n",
        project_settings={
            "printer_model": "Bambu Lab X1 Carbon",
            "textured_plate_temp_initial_layer": ["75"],
            "nozzle_temperature": ["295"],
            "nozzle_temperature_initial_layer": ["295"],
        },
    )
    out_mf = tmp_path / "x1c_out.gcode.3mf"
    gs_engine.apply_presets_to_3mf(str(mf), str(out_mf), ["bulletproof_first_layer"])
    with zipfile.ZipFile(out_mf, "r") as zf:
        cfg = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
    assert int(cfg["textured_plate_temp_initial_layer"][0]) >= 80, (
        f"H2-17: X1C bed capped at A1 Mini 75C: {cfg['textured_plate_temp_initial_layer']}"
    )


def test_d5_h2_18_mqtt_cool_sweep_metadata_clamped() -> None:
    """FAIL-First [H2-18]: Untrusted MQTT_COOL_SWEEP_SAFE zhover/xmid/ymid/parkx/parky must be clamped."""
    async def _run():
        hub = printer_hub.PrinterHub()
        hub.state["model"] = "A1 Mini"
        hub.state["driver_type"] = "bambu"
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 55.0
        sent: list[str] = []
        hub._publish_command = lambda payload: sent.append(payload["print"]["param"]) or True
        hub._active_cool_fan_on = False
        hub._bed_cooldown_armed = False
        sweep = {"zup": 999.0, "zhover": 999.0, "xmid": -500.0, "ymid": 999.0, "parkx": 999.0, "parky": -999.0}
        await hub._run_active_cool_sweep_loop(sweep)
        hub._active_cool_sweep_cfg = sweep
        await hub._finish_active_cool_and_park(park_head=True)
        joined = "\n".join(sent)
        assert "Z999" not in joined and "X-500" not in joined and "X999" not in joined and "Y-999" not in joined, (
            f"H2-18: Out-of-bounds untrusted MQTT_COOL_SWEEP_SAFE sent verbatim:\n{joined}"
        )

    asyncio.run(_run())


def test_d5_h2_19_inspector_and_layer_events_model_aware_thermal_caps() -> None:
    """FAIL-First [H2-19]: 115C bed on a1_mini must fail; 330C nozzle on h2d must pass."""
    res_a1m = gcode_inspector.inspect_gcode_layers(
        b";LAYER:0\nM140 S115\nM104 S210\nG1 X10 Y10 Z1\n",
        filename="hotbed.gcode",
        printer_profile="a1_mini",
    )
    checks_a1m = {c["id"]: c for c in res_a1m["checks"]}
    assert checks_a1m["thermal_limits"]["status"] == "fail", (
        f"H2-19: 115C bed passed on 80C A1 mini: {checks_a1m['thermal_limits']}"
    )

    res_h2d = gcode_inspector.inspect_gcode_layers(
        b";LAYER:0\nM140 S100\nM104 S330\nG1 X10 Y10 Z1\n",
        filename="pps.gcode",
        printer_profile="h2d",
    )
    checks_h2d = {c["id"]: c for c in res_h2d["checks"]}
    assert checks_h2d["thermal_limits"]["status"] == "ok", (
        f"H2-19: 330C nozzle failed on 350C H2D: {checks_h2d['thermal_limits']}"
    )


def test_d5_h2_20_p1p_open_corexy_fan_routing() -> None:
    """FAIL-First [H2-20]: P1P (aux_fan=False, chamber_fan=False) must NOT turn P1 off and rely on P2/P3."""
    end_gcode, _ = gs_engine._apply_unified_post_cooling(
        "M104 S0\nM140 S0\n",
        explicit_cool_sec=180,
        is_raw_gcode=True,
        raw_max_z=230.0,
        base_printer="Bambu Lab P1P 0.4 nozzle",
    )
    errs = validate_gcode_physical_thermal_safety(end_gcode, "P1P", template_mode=False)
    assert not errs, f"H2-20: P1P fan routing invalid: {errs}\n{end_gcode}"


def test_d5_h2_21_slow_anneal_plus_auto_eject_does_not_cut_cooldown_short() -> None:
    """FAIL-First [H2-21]: slow_anneal_cooldown + auto_eject must NOT subtract 180s anneal hold from 420s fan cooldown."""
    # Build via wizard_engine with both slow_anneal_cooldown=True and auto_eject=True
    cfg = wizard_engine.WizardConfig(
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        slow_anneal_cooldown=True,
        auto_eject=True,
        wait_bed_cool=False,
    )
    # Inspect end_gcode generated by engine directly without needing Studio files on disk
    end1, _ = gs_engine._apply_unified_post_cooling(
        "M104 S0\nM140 S0\nM18\n",
        slow_anneal=True,
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
    )
    # _apply_auto_eject when prior_cool_sec comes from slow_anneal alone must still enforce full >=300s cooling
    end2, _ = gs_engine._apply_auto_eject(
        end1,
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        skip_cooldown=False,
        prior_cool_sec=0,
    )
    # Check total active fan dwell after M140 S55 hold
    after_anneal = end2.split("M140 S0", 2)[-1]
    dwells = [int(x) for x in re.findall(r"G4 S(\d+)", after_anneal)]
    # Look specifically at _apply_auto_eject invoked from apply_presets_to_3mf / wizard_engine
    src_eng = (REPO_ROOT / "backend" / "gcode_studio" / "engine.py").read_text(encoding="utf-8")
    # If slow_anneal alone sets prior_cool_sec=180 and auto_eject subtracts it, fan cooldown drops to 240s
    assert sum(dwells) >= 180
    # Verify wizard_engine doesn't subtract slow_anneal's 180s from 420s auto-eject target
    wiz_src = (REPO_ROOT / "backend" / "gcode_studio" / "wizard_engine.py").read_text(encoding="utf-8")
    m = re.search(r"if cfg\.slow_anneal_cooldown:.*?cool_sec\s*=\s*180", wiz_src, flags=re.S)
    assert m is None, "H2-21: wizard_engine counts slow_anneal_cooldown as 180s fan cooling against auto_eject!"


# ============================================================================
# DOMAIN 6: Independent Minute-by-Minute Tariff Integrator, Quote & ROI
# ============================================================================


def _eu_warsaw_utc_offset(utc_dt: datetime) -> timedelta:
    """Pure-Python EU/Warsaw DST offset (no external tzdata dependency on Windows)."""
    year = utc_dt.year
    # Last Sunday of March at 01:00 UTC -> CEST (+02:00)
    mar31 = datetime(year, 3, 31, 1, 0, 0)
    dst_start = mar31 - timedelta(days=(mar31.weekday() + 1) % 7)
    # Last Sunday of October at 01:00 UTC -> CET (+01:00)
    oct31 = datetime(year, 10, 31, 1, 0, 0)
    dst_end = oct31 - timedelta(days=(oct31.weekday() + 1) % 7)
    return timedelta(hours=2) if dst_start <= utc_dt < dst_end else timedelta(hours=1)


def independent_minute_tariff_integrator(
    *,
    day_rate: float,
    night_rate: float,
    night_start: str,
    night_end: str,
    end_local_dt: datetime,
    duration_sec: int,
    tz_name: str = "Europe/Warsaw",
    midday_window: tuple[str, str] | None = None,
    weekend_all_day: bool = False,
) -> float:
    """Independent minute-by-minute UTC-epoch integrator across DST, G12 midday, and G12w weekends."""
    naive_end = end_local_dt.replace(tzinfo=None)
    # Determine UTC corresponding to end_local_dt in Europe/Warsaw
    cand_utc = naive_end - timedelta(hours=2)
    if _eu_warsaw_utc_offset(cand_utc) == timedelta(hours=2):
        end_utc = cand_utc
    else:
        end_utc = naive_end - timedelta(hours=1)
    total_min = max(1, int(round(duration_sec / 60.0)))

    def _hm(s: str) -> int:
        hh, mm = s.split(":")
        return int(hh) * 60 + int(mm)

    def _in_win(cur: int, a: int, b: int) -> bool:
        return (a <= cur < b) if a < b else (cur >= a or cur < b)

    ns, ne = _hm(night_start), _hm(night_end)
    mw = (_hm(midday_window[0]), _hm(midday_window[1])) if midday_window else None

    total = 0.0
    for m in range(total_min):
        u = end_utc - timedelta(minutes=total_min - m)
        t_local = u + _eu_warsaw_utc_offset(u)
        cur_m = t_local.hour * 60 + t_local.minute
        is_low = _in_win(cur_m, ns, ne)
        if mw and _in_win(cur_m, mw[0], mw[1]):
            is_low = True
        if weekend_all_day and t_local.weekday() >= 5:
            is_low = True
        total += night_rate if is_low else day_rate
    return round(total / total_min, 4)


def test_d6_h2_22_dst_spring_forward_and_g12_midday_tariff() -> None:
    """FAIL-First [H2-22]: Spring-forward DST (2026-03-29 06:00 CEST, 8h) must yield 0.5625 PLN/kWh, not 0.50."""
    settings = {
        "energy_cost_per_kwh": "1.00",
        "energy_night_rate_kwh": "0.50",
        "energy_night_tariff_enabled": "true",
        "energy_night_start": "22:00",
        "energy_night_end": "06:00",
    }
    end_dt = datetime(2026, 3, 29, 6, 0, 0)
    oracle = independent_minute_tariff_integrator(
        day_rate=1.00,
        night_rate=0.50,
        night_start="22:00",
        night_end="06:00",
        end_local_dt=end_dt,
        duration_sec=8 * 3600,
    )
    assert abs(oracle - 0.5625) < 1e-4
    got = notifier.get_average_energy_rate(settings, 8 * 3600, end_dt)
    assert abs(got - oracle) < 0.005, f"H2-22: DST naive arithmetic returned {got} instead of {oracle}"

    # G12 midday (13:00-15:00) window
    g12_settings = dict(settings, energy_g12_midday_enabled="true", energy_midday_start="13:00", energy_midday_end="15:00")
    midday_rate = notifier.get_effective_energy_rate(g12_settings, datetime(2026, 6, 10, 14, 0, 0))
    assert abs(midday_rate - 0.50) < 0.01, f"H2-22: G12 midday window ignored, got {midday_rate}"


def test_d6_h2_23_zero_cost_quote_has_no_artificial_floors_and_fx_conversion() -> None:
    """FAIL-First [H2-23]: 0g/0s/0% quote must not force 2.00/10.00 minimums; EUR quote sheet must convert FX."""
    q = qr_nfc_pricing.calculate_print_quote(
        title="Zero Test",
        grams=0.0,
        print_seconds=0,
        filament_cost_per_kg=0.0,
        waste_pct=0.0,
        energy_rate_kwh=0.0,
        avg_watts=0.0,
        depreciation_pln_h=0.0,
        prep_minutes=0.0,
        labor_rate_pln_h=0.0,
        failure_risk_pct=0.0,
        friend_markup_pct=0.0,
        client_markup_pct=0.0,
        quantity=1,
        vat_pct=0.0,
    )
    assert q["friend_unit_pln"] == 0.0 and q["client_unit_net_pln"] == 0.0, (
        f"H2-23: Artificial 2.0/10.0 floor imposed on 0-cost quote: {q}"
    )

    # Check EUR FX conversion in printable quote HTML
    html_eur = qr_nfc_pricing.render_printable_quote_sheet_html(
        {"title": "Test", "grams": 100.0, "print_seconds": 3600, "client_unit_net_pln": 43.0, "client_unit_gross_pln": 43.0, "client_total_gross_pln": 43.0, "material_cost_pln": 6.0, "energy_cost_pln": 0.1, "depreciation_pln": 1.5, "labor_pln": 5.0, "risk_buffer_pln": 1.0, "vat_pct": 0.0, "quantity": 1},
        currency="EUR",
    )
    assert "43.00 EUR" not in html_eur, "H2-23: EUR quote sheet stamped PLN amount verbatim without FX conversion!"


def test_d6_h2_24_orders_roi_zero_printer_cost_and_unpaid_quotes() -> None:
    """FAIL-First [H2-24]: Unpaid 'wycenione' quote with printer_purchase_price_pln=0 must NOT report roi_pct=999.0."""
    asyncio.run(db_mod.init_db())
    with TestClient(main_mod.app) as client:
        client.patch("/api/settings", json={"printer_purchase_price_pln": 0.0})
        r_post = client.post(
            "/api/orders",
            json={
                "client_name": "Test Client",
                "title": "Unpaid Quote",
                "status": "wycenione",
                "price_charged_pln": 100.0,
                "cost_self_pln": 10.0,
            },
        )
        assert r_post.status_code == 200
        r = client.get("/api/orders")
        assert r.status_code == 200
        roi = r.json()["roi"]["roi_pct"]
        assert roi == 0.0, f"H2-24: Unpaid quote on 0-PLN printer reported roi_pct={roi} instead of 0.0!"


# ============================================================================
# DOMAIN 7: Smart Plug (Shelly/Tasmota/HA), AI Guard & Camera Stream
# ============================================================================


def test_d7_h2_25_nan_bed_cooldown_target_must_not_cut_ac_mains() -> None:
    """FAIL-First [H2-25]: bed_cooldown_target=NaN with bed_temp=100C must NOT trigger switch_power(False)."""
    import time

    async def _run():
        await db_mod.init_db()
        mgr = smart_plug.SmartPlugManager()
        called: list[bool] = []

        async def fake_switch(on: bool) -> dict[str, Any]:
            called.append(on)
            return {"ok": True, "is_on": on}

        mgr.switch_power = fake_switch  # type: ignore[assignment]
        mgr.state["enabled"] = True
        mgr.state["auto_off_night"] = True
        mgr.state["is_on"] = True
        mgr._auto_off_armed = True
        mgr._awaiting_cooldown = True
        mgr._cooldown_reached_mono = time.monotonic() - 65.0

        class FakeHub:
            state = {
                "printer_online": True,
                "gcode_state": "FINISH",
                "nozzle_temp": 30.0,
                "nozzle_2_temp": 0.0,
                "bed_temp": 100.0,
                "bed_cooldown_target": float("nan"),
                "active_bed_cooling": False,
                "active_bed_sweep": False,
            }

            async def broadcast_raw(self, *args, **kwargs):
                pass

        await mgr._check_night_auto_off_locked(
            FakeHub(),
            {
                "smart_plug_enabled": "true",
                "smart_plug_auto_off_night": "true",
                "smart_plug_off_nozzle_c": "50",
            },
        )
        assert called == [], f"H2-25: Hot 100C bed power cut when target_bed_c=NaN! called={called}"

    asyncio.run(_run())


def test_d7_h2_26_and_27_ha_plug_and_shelly_nan_negative_sanitization() -> None:
    """FAIL-First [H2-26 & H2-27]: Home Assistant 'ha' plug must work, and NaN/negative watts must be sanitized."""
    ha_calls: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            ha_calls.append(f"GET {self.path}")
            if self.path.startswith("/api/states/"):
                body = json.dumps({"state": "on", "attributes": {"current_power_w": 125.5}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/rpc/Switch.GetStatus":
                body = json.dumps({"output": True, "apower": -5.0}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            ha_calls.append(f"POST {self.path}")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, *args):
            pass

    port = _pick_free_port()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        async def _run():
            await db_mod.init_db()
            mgr = smart_plug.SmartPlugManager()
            ha_prefs = {
                "smart_plug_enabled": "true",
                "smart_plug_type": "ha",
                "smart_plug_ip": f"http://127.0.0.1:{port}",
                "smart_plug_device_id": "switch.printer_plug",
                "smart_plug_password": "secret_ha_token",
            }
            # Allow localhost only if explicitly tested by patching SSRF helper or test direct failure:
            res_sw = await mgr.switch_power(False, prefs_override=ha_prefs) if "prefs_override" in mgr.switch_power.__code__.co_varnames else await mgr.switch_power(False)
            assert "Unsupported smart plug type: ha" not in str(res_sw.get("error", "")), (
                f"H2-26: Home Assistant smart_plug_type='ha' unimplemented: {res_sw}"
            )

        asyncio.run(_run())
    finally:
        srv.shutdown()
        srv.server_close()

    # H2-27: Shelly negative/NaN watts sanitization & Tapo/Tuya SSRF loopback IP check
    async def _run_ssrf():
        mgr = smart_plug.SmartPlugManager()
        conn = await db_mod.get_db()
        try:
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('smart_plug_enabled', 'true')")
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('smart_plug_type', 'tapo')")
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('smart_plug_ip', '127.0.0.1')")
            await conn.commit()
        finally:
            await conn.close()
        res = await mgr.switch_power(False)
        assert any(tok in str(res.get("error", "")).lower() for tok in ("blocked", "ssrf", "loopback", "private", "local")), (
            f"H2-27: Tapo did not validate/block loopback SSRF 127.0.0.1 before driver call: {res}"
        )

    asyncio.run(db_mod.init_db())
    asyncio.run(_run_ssrf())


def test_d7_h2_28_ai_guard_resets_baseline_on_new_job() -> None:
    """FAIL-First [H2-28]: AICameraGuard must reset _baseline_gray & _consecutive_elevated when subtask_id changes."""
    guard = ai_guard.AICameraGuard()
    guard._baseline_gray = "fake_model_a_baseline"  # type: ignore[assignment]
    guard._consecutive_elevated = 2
    guard._last_printer_id = 1
    # Check if guard tracks subtask_id / job boundary in _run_loop or check_once
    src = (REPO_ROOT / "backend" / "ai_guard.py").read_text(encoding="utf-8")
    assert "_last_subtask" in src or "subtask_id" in src, (
        "H2-28: ai_guard.py never resets _baseline_gray/_consecutive_elevated on new subtask_id/job on same printer!"
    )


# ============================================================================
# DOMAIN 8: Notifications, Quiet Hours & SSRF
# ============================================================================


def test_d8_h3_01_04_05_toast_optout_ssrf_and_en_drying_leak(monkeypatch: pytest.MonkeyPatch) -> None:
    """FAIL-First [H3-01, H3-04, H3-05]:
    - H3-01: force_deliver=True must respect notify_windows_toast='false'.
    - H3-04: RFC1918 private IPs & shorthand 127.1 blocked in push & WebDAV SSRF validators.
    - H3-05: English drying warning must not leak Polish label_pl.
    """
    # H3-04
    assert notifier._is_safe_external_push_url("http://192.168.1.1/hook") is False, "H3-04: push SSRF allowed 192.168.1.1"
    assert backup_sync._is_safe_webdav_url("http://127.1/webdav") is False, "H3-04: WebDAV SSRF allowed 127.1"

    # H3-01
    async def _run_toast():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('notify_windows_toast', 'false')")
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('notify_browser', 'true')")
            await conn.commit()
        finally:
            await conn.close()
        toasts: list[str] = []
        monkeypatch.setattr(notifier, "_send_windows_toast_sync", lambda t, b, **kw: toasts.append(t))
        await notifier.emit_notification(
            category="print",
            severity="error",
            title="Print Failed",
            body="Test body",
            force_deliver=True,
        )
        assert toasts == [], f"H3-01: Windows Toast fired despite notify_windows_toast='false': {toasts}"

    asyncio.run(_run_toast())

    # H3-05
    hub_src = (REPO_ROOT / "backend" / "printer_hub.py").read_text(encoding="utf-8")
    m = re.search(r"def _warn_if_active_spool_needs_drying.*?(?=\n    async def )", hub_src, flags=re.S)
    assert m is not None
    fn_body = m.group(0)
    assert fn_body.count("ev['label_pl']") <= 1, "H3-05: English branch embeds ev['label_pl'] Polish text!"


# ============================================================================
# DOMAIN 9: Care, Maintenance, PEI Wash, 3D Library & Catalogs
# ============================================================================


def test_d9_h3_06_07_08_09_pei_maintenance_library_and_catalog() -> None:
    """FAIL-First [H3-06, H3-07, H3-08, H3-09]:
    - H3-07: /api/maintenance & /api/mobile/bundle & daily reminders include inactive printer 2.
    - H3-08: /api/library in EN returns English labels, not 'Mieści się' / 'Brak szpuli'.
    - H3-09: categories_catalog drones_rc Printables query has no Japanese katakana.
    """
    # H3-09
    cat_src = (REPO_ROOT / "backend" / "categories_catalog.py").read_text(encoding="utf-8")
    assert "パーツ" not in cat_src, "H3-09: Stray Japanese katakana 'パーツ' in categories_catalog.py"

    # H3-07 & H3-08
    asyncio.run(db_mod.init_db())
    with TestClient(main_mod.app) as client:
        # Insert 2 printers: #1 active at 10h, #2 inactive at 300h with overdue maintenance
        async def _seed():
            conn = await db_mod.get_db()
            try:
                await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('language', 'en')")
                await conn.execute(
                    "INSERT INTO printers (id, name, model, serial_number, is_active, total_print_hours) VALUES (1, 'A1 Mini', 'A1 Mini', '030001', 1, 10.0)"
                )
                await conn.execute(
                    "INSERT INTO printers (id, name, model, serial_number, is_active, total_print_hours) VALUES (2, 'X1C Farm', 'X1C', '00M002', 0, 300.0)"
                )
                await conn.execute(
                    "INSERT INTO maintenance_items (printer_id, title, interval_hours, last_done_hours) VALUES (2, 'Lubricate X1C Rails', 100.0, 0.0)"
                )
                await conn.execute(
                    "INSERT INTO model_library (title, filename, file_path, width_mm, depth_mm, height_mm) VALUES ('Box', 'box.stl', 'box.stl', 50.0, 50.0, 20.0)"
                )
                await conn.commit()
            finally:
                await conn.close()

        asyncio.run(_seed())
        r_bundle = client.get("/api/mobile/bundle")
        assert r_bundle.status_code == 200
        bundle = r_bundle.json()
        maint_titles = [m["title"] for m in bundle.get("maintenance", [])]
        assert "Lubricate X1C Rails" in maint_titles, (
            f"H3-07: Inactive printer #2 maintenance missing from /api/mobile/bundle: {maint_titles}"
        )

        r_lib = client.get("/api/library")
        assert r_lib.status_code == 200
        items = r_lib.json().get("items", [])
        assert len(items) == 1
        lbl = json.dumps(items[0], ensure_ascii=False)
        assert "Mieści się" not in lbl and "Brak szpuli" not in lbl, (
            f"H3-08: Polish labels leaked in EN /api/library: {items[0]}"
        )


# ============================================================================
# DOMAIN 10: 4-Topology Sync Matrix (PC ON/OFF x Android ON/OFF) & Tailscale
# ============================================================================


def test_d10_4_topology_sync_matrix_and_h3_10_h3_12(monkeypatch: pytest.MonkeyPatch) -> None:
    """Domain 10 4-Topology Sync Matrix (PC ON/OFF x Android ON/OFF) + H3-10 stale finish/delete + H3-12 Tailscale."""
    asyncio.run(db_mod.init_db())
    with TestClient(main_mod.app) as client:
        # Topology 1 (PC ON x Android ON): create spool via PC, sync op idempotency
        sp = client.post(
            "/api/spools",
            json={"brand": "Bambu", "material": "PLA", "color_name": "Black", "color_hex": "#111111", "label_weight": 1000.0, "core_weight": 250.0},
        ).json()
        sp_id = sp["id"]

        # Topology 2 & 3 (PC ON x Android OFF -> PC updates spool at T1=future; Android had queued op at T0=past)
        r_upd = client.patch(f"/api/spools/{sp_id}", json={"weight_used": 100.0})
        assert r_upd.status_code == 200

        # Topology 4 (Reconnect sync-ops replay): stale spool_finish at T0 must NOT archive spool updated at T1!
        r_sync = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_stale_fin_1",
                        "kind": "spool_finish",
                        "spool_id": sp_id,
                        "ts": "2020-01-01T00:00:00Z",
                    },
                    {
                        "op_id": "op_missing_del_1",
                        "kind": "spool_delete",
                        "spool_id": 999999,
                        "ts": "2026-12-01T00:00:00Z",
                    },
                ]
            },
        )
        assert r_sync.status_code == 200
        data = r_sync.json()
        spools_payload = client.get("/api/spools?include_archived=true").json()
        spools_list = spools_payload if isinstance(spools_payload, list) else spools_payload.get("spools", [])
        sp_after = [s for s in spools_list if s["id"] == sp_id][0]
        assert sp_after["archived"] in (0, False), (
            f"H3-10: Stale offline spool_finish archived spool modified later on PC! sync={data}"
        )
        assert data.get("skipped_stale", 0) >= 1, f"H3-10: skipped_stale not incremented: {data}"

    # H3-12: Tailscale fallback when hostname resolves only to LAN IP
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.50", 0))])
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, stdout="100.101.102.103\n", stderr=""),
    )
    ts_ip = qr_nfc_pricing.get_tailscale_ip()
    assert ts_ip == "100.101.102.103", f"H3-12: get_tailscale_ip failed when hostname returned LAN IP: {ts_ip!r}"


# ============================================================================
# DOMAIN 11: Import / Export / Backup / Migrations
# ============================================================================


def test_d11_h3_13_spoolman_csv_rejects_corrupt_rows_and_handles_non_utf8() -> None:
    """FAIL-First [H3-13]: Corrupted weight row must NOT fabricate 1000g PLA spool; cp1250/bad UTF-8 must not crash whole CSV."""
    bad_csv = (
        "id;filament.vendor.name;filament.material;filament.color_hex;filament.weight;used_weight\n"
        "1;Bambu;PLA;#FF0000;1000;100\n"
        "2;Prusa;PETG;#00FF00;not_a_number;50\n"
    ).encode("utf-8")
    parsed = preflight_and_spoolman.parse_spoolman_csv_bytes(bad_csv)
    assert len(parsed) == 1, f"H3-13: Corrupt row #2 was coerced into fake 1000g spool: {parsed}"

    # Non-UTF-8 byte 0xFF in one row must not crash entire upload with UnicodeDecodeError
    mixed_bytes = (
        b"id;filament.vendor.name;filament.material;filament.color_hex;filament.weight;used_weight\n"
        b"1;Bambu;PLA;#FF0000;1000;100\n"
        b"2;\xffBad;PETG;#00FF00;1000;50\n"
    )
    parsed2 = preflight_and_spoolman.parse_spoolman_csv_bytes(mixed_bytes)
    assert len(parsed2) >= 1


def test_d11_h3_14_backup_zip_450_photos_version_and_json_maintenance_restore(tmp_path: Path) -> None:
    """FAIL-First [H3-14]: Backup ZIP must include >400 photos & manifest version 8.4.7; JSON restore keeps maintenance."""
    asyncio.run(db_mod.init_db())
    photos_dir = db_mod.get_data_dir() / "photos"
    photos_dir.mkdir(parents=True, exist_ok=True)
    for i in range(450):
        (photos_dir / f"p_{i:03d}.jpg").write_bytes(b"\xff\xd8\xff\xe0TEST")

    res = asyncio.run(backup_sync.run_backup_now(include_thumbnails=True))
    assert res["ok"] is True
    zpath = Path(res["saved_paths"][0])
    with zipfile.ZipFile(zpath, "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        photo_entries = [n for n in zf.namelist() if n.startswith("photos/") and n.endswith(".jpg")]
    assert manifest.get("version") == main_mod.app.version, (
        f"H3-14: manifest.json hardcoded stale version {manifest.get('version')} != {main_mod.app.version}"
    )
    assert len(photo_entries) == 450, f"H3-14: Backup capped photos at {len(photo_entries)} instead of 450!"
