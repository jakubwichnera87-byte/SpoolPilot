"""Red-Team #12 Mutation-Kill Regression Suite (`tests/test_audit_p3_mutation_kills.py`).

Kills all 15 mutants that survived the 30-mutant baseline run against the existing 607-test suite:
  M01, M03, M05, M07, M09, M11, M17, M18, M19, M22, M23, M25, M28, M29, M30.
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import shutil
import sqlite3
import subprocess
import time
import zipfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _setup_isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    import backend.db as db_mod
    return db_mod, data_dir


def _minimal_gcode_3mf_bytes(
    *,
    used_g: float = 20.0,
    layers: int = 8,
    e_per_layer: float = 50.0,
    extra_entries: dict[str, bytes] | None = None,
) -> bytes:
    gcode_lines = [
        "; HEADER_BLOCK_START",
        "; total layer number: " + str(layers),
        "; HEADER_BLOCK_END",
        "M83",
        "T0",
    ]
    for lay in range(1, layers + 1):
        gcode_lines.append("; CHANGE_LAYER")
        gcode_lines.append(f"; layer num/total_layer_count: {lay}/{layers}")
        gcode_lines.append(f"G1 X10 Y10 Z{lay * 0.2:.2f} F1200")
        gcode_lines.append(f"G1 X30 Y10 E{e_per_layer:.3f} F1800")
    gcode_bytes = ("\n".join(gcode_lines) + "\n").encode("utf-8")

    slice_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<config>\n"
        "  <plate>\n"
        '    <metadata key="index" value="1"/>\n'
        f'    <metadata key="prediction" value="{layers * 30}"/>\n'
        f'    <filament id="1" type="PLA" color="#00AE42" used_g="{used_g:.2f}" used_m="6.70"/>\n'
        "  </plate>\n"
        "</config>\n"
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/slice_info.config", slice_xml)
        zf.writestr("Metadata/plate_1.gcode", gcode_bytes)
        for name, content in (extra_entries or {}).items():
            zf.writestr(name, content)
    return buf.getvalue()


# --- M01: backend/drivers/filament_math.py:58 (longest token match first) ---
def test_kill_m01_filament_math_longest_token_first() -> None:
    from backend.drivers.filament_math import get_material_density, mm_to_grams

    # Branded labels are not exact dict keys, so regex must match PLA-CF / PLA-GF / PETG-CF BEFORE PLA / PETG
    assert get_material_density("Bambu PLA-CF") == pytest.approx(1.29, abs=1e-6)
    assert get_material_density("Sunlu PLA-GF") == pytest.approx(1.32, abs=1e-6)
    assert get_material_density("Prusament PETG-CF") == pytest.approx(1.30, abs=1e-6)
    assert get_material_density("Polymaker ASA-CF") == pytest.approx(1.10, abs=1e-6)

    expected_g = round((1000.0 * math.pi * ((1.75 / 2.0) ** 2) / 1000.0) * 1.29, 2)
    assert mm_to_grams(1000.0, "Bambu PLA-CF", 1.75) == pytest.approx(expected_g, abs=0.01)


# --- M03: backend/db.py:707 (PRAGMA foreign_keys = ON) ---
def test_kill_m03_db_foreign_keys_enforced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, _ = _setup_isolated_db(tmp_path, monkeypatch)

    async def _run() -> None:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            cur = await conn.execute("PRAGMA foreign_keys;")
            fk_row = await cur.fetchone()
            assert fk_row is not None and int(fk_row[0]) == 1

            with pytest.raises(sqlite3.IntegrityError):
                await conn.execute(
                    "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 0, 999999)"
                )
        finally:
            await conn.close()

    asyncio.run(_run())


# --- M05: backend/printer_hub.py:766 (Skip Object saved_grams = orig_total_g * (rem_mm / tot_mm)) ---
def test_kill_m05_skip_object_saved_grams_ratio() -> None:
    from backend.gcode_analysis import GcodeAnalysis
    from backend.printer_hub import ActivePrintSession, PrinterHub
    from backend.threemf import Parsed3MF

    ga = GcodeAnalysis(total_layers=10)
    for lay in range(1, 11):
        # Total per layer = 10mm (object 1 = 4mm, object 2 = 6mm) -> tot_mm = 100mm
        ga.mm_layer_tool[lay] = {0: 10.0}
        ga.obj_layer_tool.setdefault(1, {})[lay] = {0: 4.0}
        ga.obj_layer_tool.setdefault(2, {})[lay] = {0: 6.0}

    sess = ActivePrintSession(
        parsed_3mf=Parsed3MF(total_grams=100.0),
        gcode=ga,
    )
    hub = PrinterHub()
    hub.state["estimated_job_grams"] = 100.0
    hub.state["filament_used_g"] = 45.0

    added = hub._record_skipped_object(sess, oid=1, skip_layer=5, skip_progress=50.0)
    assert added is True
    assert len(sess.skipped_snapshots) == 1
    # Remaining layers for object 1 after layer 5 are layers 6..10 (5 * 4mm = 20mm out of 100mm -> 20.0g saved)
    assert sess.skipped_snapshots[0]["saved_grams"] == pytest.approx(20.0, abs=0.05)


# --- M07: backend/printer_hub.py:5865 (0% / layer-0 pre-extrusion cancel deducts 0.0 g) ---
def test_kill_m07_zero_pct_layer0_cancel_deducts_zero_grams(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, _ = _setup_isolated_db(tmp_path, monkeypatch)
    from backend.printer_hub import ActivePrintSession, PrinterHub
    from backend.threemf import FilamentSlotEstimate, Parsed3MF

    async def _run() -> None:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (id, name, serial_number, ip_address, access_code, model, is_active) "
                "VALUES (1, 'A1M', 'SN01', '10.0.0.5', '12345678', 'A1 Mini', 1)"
            )
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, label_weight, weight_used) "
                "VALUES (1, 'Bambu Lab', 'PLA', 'Green', 1000.0, 0.0)"
            )
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 0, 1)"
            )
            cur = await conn.execute(
                "INSERT INTO prints (printer_id, title, status, source, started_at) "
                "VALUES (1, 'ZeroCancel', 'printing', 'lan', datetime('now'))"
            )
            print_id = int(cur.lastrowid)
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        hub.state["printer_id"] = 1
        hub.state["model"] = "A1 Mini"
        hub.state["ams_type"] = "ams_lite"
        sess = ActivePrintSession(
            print_db_id=print_id,
            printer_id=1,
            subtask_name="ZeroCancel",
            max_layer=0,
            max_progress=0,
            slot_snapshot={(0, 0): 1},
            parsed_3mf=Parsed3MF(
                title="ZeroCancel",
                total_grams=45.0,
                slots=[FilamentSlotEstimate(slot_id=1, used_g=45.0, filament_type="PLA", color_hex="#00AE42")],
            ),
        )
        await hub._finalize_detached_session(sess, "cancelled")

        conn2 = await db_mod.get_db()
        try:
            pr = await (await conn2.execute("SELECT status, filament_grams FROM prints WHERE id = ?", (print_id,))).fetchone()
            sp = await (await conn2.execute("SELECT weight_used FROM spools WHERE id = 1")).fetchone()
            assert pr["status"] == "cancelled"
            assert float(pr["filament_grams"] or 0.0) == pytest.approx(0.0, abs=1e-6)
            assert float(sp["weight_used"] or 0.0) == pytest.approx(0.0, abs=1e-6)
        finally:
            await conn2.close()

    asyncio.run(_run())


# --- M09: backend/gcode_analysis.py:631 (EMA negative outlier guard abs()) ---
def test_kill_m09_ema_rejects_large_negative_outlier() -> None:
    from backend.gcode_analysis import compute_self_calibrated_waste_pct

    # Physical spool weighs 100g MORE than expected (e.g., wrong tare) over 200g tracked -> -50% outlier!
    res = compute_self_calibrated_waste_pct(
        current_waste_pct=2.5,
        expected_remaining_g=500.0,
        measured_remaining_g=600.0,
        grams_used_since_last_weigh=200.0,
        min_sample_g=150.0,
        max_outlier_pct=15.0,
    )
    assert res["updated"] is False
    assert res["reason"] == "outlier"
    assert res["new_waste_pct"] == pytest.approx(2.5, abs=1e-6)


# --- M11: backend/ams_swap.py:298 (exact equality total_source_g == target_cutover_g) ---
def test_kill_m11_ams_swap_exact_cutover_boundary() -> None:
    from backend.ams_swap import analyze_3mf_for_spool_finisher

    raw_3mf = _minimal_gcode_3mf_bytes(used_g=20.0, layers=6)
    # remaining_g=26.0, safety_margin_g=6.0 -> target_cutover_g == 20.0 == total_source_g
    res = analyze_3mf_for_spool_finisher(
        raw_3mf,
        "exact_fit.gcode.3mf",
        remaining_g=26.0,
        safety_margin_g=6.0,
        source_tool_idx=0,
    )
    assert res["ok"] is True
    assert res["status"] == "enough_filament"
    assert res["switch_needed"] is False


# --- M17: backend/qr_nfc_pricing.py:141 (VAT added, not subtracted) ---
def test_kill_m17_pricing_adds_vat_correctly() -> None:
    from backend.qr_nfc_pricing import calculate_print_quote

    q = calculate_print_quote("Commercial Part", grams=120.0, print_seconds=7200, quantity=1, vat_pct=23.0)
    assert q["client_unit_gross_pln"] > q["client_unit_net_pln"]
    assert q["client_unit_gross_pln"] == pytest.approx(round(q["client_unit_net_pln"] * 1.23, 2), abs=0.01)


# --- M18: backend/qr_nfc_pricing.py:139 (exact boundary volume discounts at qty 5 & 10) ---
def test_kill_m18_pricing_volume_discount_boundaries() -> None:
    from backend.qr_nfc_pricing import calculate_print_quote

    q1 = calculate_print_quote("Part", grams=200.0, print_seconds=10800, quantity=1, vat_pct=0.0)
    q5 = calculate_print_quote("Part", grams=200.0, print_seconds=10800, quantity=5, vat_pct=0.0)
    q10 = calculate_print_quote("Part", grams=200.0, print_seconds=10800, quantity=10, vat_pct=0.0)

    assert q5["client_unit_net_pln"] == pytest.approx(round(q1["client_unit_net_pln"] * 0.95, 2), abs=0.01)
    assert q10["client_unit_net_pln"] == pytest.approx(round(q1["client_unit_net_pln"] * 0.90, 2), abs=0.01)


# --- M19: backend/smart_plug.py:303 (single-sensor NaN while sibling sensor is finite) ---
def test_kill_m19_smart_plug_single_sensor_nan_blocks_cutoff() -> None:
    from backend.smart_plug import SmartPlugManager

    async def _run() -> None:
        mgr = SmartPlugManager()
        mgr.state["enabled"] = True
        mgr.state["off_nozzle_c"] = 50.0
        mgr._auto_off_armed = True
        mgr._awaiting_cooldown = True
        mgr._cooldown_reached_mono = time.monotonic() - 120.0
        mgr.switch_power = AsyncMock(return_value={"ok": True})  # type: ignore[method-assign]

        hub = SimpleNamespace(
            state={
                "printer_online": True,
                "gcode_state": "FINISH",
                "nozzle_temp": float("nan"),  # ONLY nozzle 1 is NaN; nozzle 2 & bed are finite!
                "nozzle_2_temp": 0.0,
                "bed_temp": 25.0,
                "bed_cooldown_target": 35.0,
            },
            _notif_prefs={"language": "en"},
            broadcast_raw=AsyncMock(),
        )
        await mgr._check_night_auto_off_locked(hub)
        mgr.switch_power.assert_not_called()
        assert mgr.state["countdown_sec"] is None

    asyncio.run(_run())


# --- M22: backend/notifier.py:612 (severity="error" bypasses quiet hours) ---
def test_kill_m22_notifier_error_bypasses_quiet_hours(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_mod, _ = _setup_isolated_db(tmp_path, monkeypatch)
    from backend import notifier

    async def _run() -> None:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "quiet_hours_enabled", "true")
            await db_mod.set_setting(conn, "quiet_hours_start", "22:00")
            await db_mod.set_setting(conn, "quiet_hours_end", "07:00")
            await db_mod.set_setting(conn, "notify_sound", "true")
            await db_mod.set_setting(conn, "notify_browser", "true")
            await db_mod.set_setting(conn, "notify_windows_toast", "false")
            await conn.commit()
        finally:
            await conn.close()

        monkeypatch.setattr(notifier, "is_quiet_hours_active", lambda _s: True)
        info_n = await notifier.emit_notification("system", "Info", "Muted during quiet", severity="info")
        err_n = await notifier.emit_notification("system", "Error", "Critical alert", severity="error")

        assert info_n["play_sound"] is False
        assert info_n["browser_push"] is False
        assert err_n["play_sound"] is True
        assert err_n["browser_push"] is True

    asyncio.run(_run())


# --- M23: backend/backup_sync.py:993 (Zip-Slip '..' traversal blocked) ---
def test_kill_m23_backup_restore_blocks_zip_slip_dotdot(tmp_path: Path) -> None:
    from backend.backup_sync import _restore_db_sync

    # Minimal valid SQLite DB bytes + malicious ../ traversal entry in ZIP
    db_file = tmp_path / "src.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE spools (id INTEGER);")
    conn.execute("CREATE TABLE prints (id INTEGER);")
    conn.execute("CREATE TABLE settings (key TEXT, value TEXT);")
    conn.commit()
    conn.close()

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bambuspool.db", db_file.read_bytes())
        zf.writestr("../../evil_escape.txt", b"pwned")

    live_db = tmp_path / "live.db"
    res = _restore_db_sync(zbuf.getvalue(), "malicious.zip", None, live_db)
    assert res["ok"] is False
    assert "Zip Slip" in res["error"] or "unsafe path" in res["error"].lower()


# --- M25: backend/preflight_and_spoolman.py:567 (asymmetric remaining_weight -> weight_used) ---
def test_kill_m25_spoolman_remaining_weight_to_weight_used() -> None:
    from backend.preflight_and_spoolman import parse_spoolman_json_bytes

    payload = json.dumps([
        {
            "id": 77,
            "initial_weight": 1000.0,
            "remaining_weight": 750.0,
            "spool_weight": 210.0,
            "filament": {
                "material": "PETG",
                "name": "Galaxy Black",
                "color_hex": "112233",
                "vendor": {"name": "Prusament"},
            },
        }
    ]).encode("utf-8")

    parsed = parse_spoolman_json_bytes(payload)
    assert len(parsed) == 1
    assert parsed[0]["label_weight"] == pytest.approx(1000.0, abs=0.1)
    assert parsed[0]["weight_used"] == pytest.approx(250.0, abs=0.1)


# --- M28: backend/updater.py:174 (semver multi-digit 8.10.0 > 8.2.0) ---
def test_kill_m28_updater_semver_multidigit_comparison() -> None:
    from backend.updater import is_newer_version

    assert is_newer_version("8.10.0", "8.2.0") is True
    assert is_newer_version("v8.10.1", "8.9.9") is True
    assert is_newer_version("8.2.0", "8.10.0") is False


# --- M29: frontend/app.js:1528 (live Skip Object post-skip segmented interpolation) ---
def test_kill_m29_frontend_js_skip_object_segmented_interpolation() -> None:
    node = shutil.which("node")
    assert node, "Node.js 20 must be available on PATH"

    src = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    # Extract the exact if-block starting at "// Recompute live used/remaining grams" up to "usedSoFar = Math.max"
    start = src.index("if (!pr.active_print_filament && estTotal > 0)")
    end = src.index("usedSoFar = Math.max(usedSoFar, state._liveUsedMono.maxUsed);", start)
    snippet = src[start:end]

    js_probe = (
        "const pr = { progress_pct: 67.5, filament_used_g: 0 };\n"
        "const estTotal = 100;\n"
        "const pctVal = 67.5;\n"
        "const usedSrc = 'segmented';\n"
        "const fil = { used_anchor_pct: 35, skipped_snapshots: [{ skip_progress: 35, used_at_skip: 40 }] };\n"
        "const state = { _liveUsedMono: { maxUsed: 40 } };\n"
        "let usedSoFar = 40;\n"
        + snippet
        + "\nconsole.log(JSON.stringify({ usedSoFar }));\n"
    )
    proc = subprocess.run([node, "-e", js_probe], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout.strip())
    # At 67.5% (halfway between 35% and 100%), remaining 60g should be half consumed -> 40 + 30 = 70.0g
    assert out["usedSoFar"] == pytest.approx(70.0, abs=0.01)


# --- M30: android/assets/www/gcode_studio_mobile.js:1468 (Auto-Eject by-object guard in offline JS) ---
def test_kill_m30_android_offline_js_auto_eject_by_object_guard() -> None:
    node = shutil.which("node")
    assert node, "Node.js 20 must be available on PATH"

    offline_js = (ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js").as_posix()
    mobile_js = (ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").as_posix()

    js_probe = f"""
const fs = require('fs');
const vm = require('vm');
const noop = () => {{}};
const elStub = () => ({{
  innerHTML: '', value: '', textContent: '', style: {{}}, classList: {{ add: noop, remove: noop, toggle: noop }},
  addEventListener: noop, querySelectorAll: () => [], querySelector: () => null, disabled: false
}});
const store = {{}};
const ctx = {{
  console, Math, Number, String, Boolean, Array, Object, JSON, RegExp, Date, Promise, Set, Map,
  setTimeout: () => 0, clearTimeout: noop, URL: {{ createObjectURL: () => '', revokeObjectURL: noop }},
  Blob: function() {{}}, FormData: function() {{}},
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  document: {{ getElementById: () => elStub(), querySelectorAll: () => [], createElement: () => elStub(), body: {{ appendChild: noop }} }},
  navigator: {{}},
}};
ctx.window = ctx;
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync({json.dumps(offline_js)}, 'utf8'), ctx);
let mobileSrc = fs.readFileSync({json.dumps(mobile_js)}, 'utf8');
// Expose internal buildMobOfflineWizPreview onto window for direct unit invocation
mobileSrc = mobileSrc.replace('function buildMobOfflineWizPreview(', 'window.buildMobOfflineWizPreview = function buildMobOfflineWizPreview(');
vm.runInContext(mobileSrc, ctx);
const res = ctx.buildMobOfflineWizPreview({{
  base_printer: 'Bambu Lab A1 mini 0.4 nozzle',
  auto_eject: true,
  wait_bed_cool: false,
  present_print: false,
  end_melody: 'Cisza (Mute)',
}});
console.log(JSON.stringify({{ end: res.gcodes.machine_end_gcode }}));
"""
    proc = subprocess.run([node, "-e", js_probe], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout.strip())
    end_g = out["end"]
    assert '{if max_layer_z < 120.0 && print_sequence != "by object" &&' in end_g
    assert '|| print_sequence' not in end_g
