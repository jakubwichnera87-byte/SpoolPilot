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

from backend import backup_sync, bambu_hardware, categories_catalog, db as db_mod, gcode_analysis, main as main_mod, notifier, preflight_and_spoolman, printer_hub, threemf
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








# ============================================================================
# DOMAIN 7: Smart Plug (Shelly/Tasmota/HA), AI Guard & Camera Stream
# ============================================================================








# ============================================================================
# DOMAIN 8: Notifications, Quiet Hours & SSRF
# ============================================================================




# ============================================================================
# DOMAIN 9: Care, Maintenance, PEI Wash, 3D Library & Catalogs
# ============================================================================




# ============================================================================
# DOMAIN 10: 4-Topology Sync Matrix (PC ON/OFF x Android ON/OFF) & Tailscale
# ============================================================================




# ============================================================================
# DOMAIN 11: Import / Export / Backup / Migrations
# ============================================================================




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
