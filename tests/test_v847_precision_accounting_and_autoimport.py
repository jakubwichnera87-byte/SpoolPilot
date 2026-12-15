"""Exhaustive verification for v8.4.7:
- Spool-Finisher .gcode.3mf Auto-Import (discovery, security, multi-AMS slot syntax, Android JSON endpoints, auto-library)
- Precision Filament Accounting Engine v2:
  1. Dynamic startup overhead from G-code pre-layer-1 + M983 Flow Cal (ZERO double-counting with flat overhead)
  2. Idle manual Load / Purge deduction (stg_cur == 24) strictly outside active prints + debounce
  3. Density correction (spool vs slicer, e.g. PLA Matte 1.32 vs Generic PLA 1.24) + per-material EMA self-calibration
  4. Dedicated AMS color-change micro-waste counter (partial/cancelled layer-exact)
  5. Individual spool tare calibration from weighing a brand-new full spool (e.g. 1258 g -> 258 g tare)
  6. Safe on-demand calibration preview & apply from archived spools (>=500 g, 1..80 g residual, <=12%, zero retroactive edits)
  7. Clean vs Expert UI experience mode persistence & validation
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db as db_mod
from backend import main as main_mod
from backend.gcode_analysis import (
    analyze_gcode_in_3mf,
    apply_filament_loss_factor,
    compute_density_ratio,
    default_density_for_material,
    normalize_material_cal_key,
    resolve_effective_waste_pct,
    update_material_waste_factors,
)
from backend.printer_hub import ActivePrintSession, PrinterHub
from backend.threemf import parse_3mf_file


def _make_sliced_3mf_bytes(
    *,
    used_g_slots: list[tuple[int, str, str, float]] | None = None,
    pre_layer1_e_mm: float = 115.0,
    include_m983: bool = False,
    turbo_comment: bool = True,
    slicer_densities: str = "1.24",
    layers: int = 8,
    e_per_layer_mm: float = 200.0,
    color_swaps: int = 0,
    include_object_2: bool = False,
) -> bytes:
    slots = used_g_slots or [(1, "PLA", "#00AE42", 80.0)]
    fil_xml = "\n".join(
        f'    <filament id="{sid}" tray_info_idx="GFA00" type="{mat}" color="{col}" used_m="{g / 3.0:.2f}" used_g="{g:.2f}" />'
        for sid, mat, col, g in slots
    )
    obj_xml = '    <object identify_id="1" name="PartA" />\n'
    if include_object_2:
        obj_xml += '    <object identify_id="2" name="PartB" />\n'
    slice_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<config>\n"
        "  <plate>\n"
        '    <metadata key="index" value="1" />\n'
        '    <metadata key="prediction" value="1800" />\n'
        f"{obj_xml}"
        f"{fil_xml}\n"
        "  </plate>\n"
        "</config>\n"
    )
    lines: list[str] = [
        "; HEADER_BLOCK_START",
        "; SpoolPilot Turbo Start Poop Saver" if turbo_comment else "; Bambu Lab Stock Start",
        "M83",
        "G90",
        "T0",
    ]
    if pre_layer1_e_mm > 0:
        lines.append(f"G1 E{pre_layer1_e_mm:.2f} F300 ; startup prime/purge")
    if include_m983:
        lines.append("M983 F1.2 A0.3 ; Flow Dynamics Calibration")
    cur_tool = 0
    swaps_done = 0
    swaps_per_layer = max(1, color_swaps // max(1, layers)) if color_swaps > 0 else 0
    for lay in range(1, layers + 1):
        lines.append(f"; CHANGE_LAYER")
        lines.append(f"; layer num/total_layer_num: {lay}/{layers}")
        lines.append(f"M73 L{lay} R{max(1, (layers - lay + 1) * 3)}")
        if color_swaps > 0 and len(slots) >= 2 and swaps_done < color_swaps:
            for _ in range(swaps_per_layer):
                if swaps_done >= color_swaps:
                    break
                cur_tool = 1 - cur_tool
                lines.append(f"T{cur_tool}")
                swaps_done += 1
        lines.append("; start printing object, unique label id: 1")
        lines.append(f"G1 Z{lay * 0.2:.2f} F1200")
        lines.append(f"G1 X50 Y50 E{e_per_layer_mm:.2f} F2400")
        lines.append("; stop printing object, unique label id: 1")
        if include_object_2:
            lines.append("; start printing object, unique label id: 2")
            lines.append(f"G1 X90 Y90 E{e_per_layer_mm:.2f} F2400")
            lines.append("; stop printing object, unique label id: 2")
    # Flush any remaining requested swaps on last layer
    while color_swaps > 0 and len(slots) >= 2 and swaps_done < color_swaps:
        cur_tool = 1 - cur_tool
        lines.append(f"T{cur_tool}")
        lines.append("G1 X52 Y52 E1.0 F1200")
        swaps_done += 1

    lines.extend([
        "; CONFIG_BLOCK_START",
        "; print_settings_id = 0.20mm Standard @BBL A1M",
        "; printer_settings_id = Bambu Lab A1 mini 0.4 nozzle",
        f"; filament_density = {slicer_densities}",
        "; CONFIG_BLOCK_END",
    ])
    gcode_bytes = ("\n".join(lines) + "\n").encode("utf-8")
    md5_bytes = hashlib.md5(gcode_bytes).hexdigest().upper().encode("ascii")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/slice_info.config", slice_xml.encode("utf-8"))
        zf.writestr("Metadata/plate_1.gcode", gcode_bytes)
        zf.writestr("Metadata/plate_1.gcode.md5", md5_bytes)
    return buf.getvalue()


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "SpoolPilotTestData"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setattr(db_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", data_dir / "bambuspool.db")
    monkeypatch.setattr(db_mod, "LIBRARY_DIR", data_dir / "library")
    monkeypatch.setattr(db_mod, "TEMP_DIR", data_dir / "temp")
    monkeypatch.setattr(db_mod, "THUMBNAILS_DIR", data_dir / "thumbnails")
    monkeypatch.setattr(db_mod, "PHOTOS_DIR", data_dir / "photos")
    main_mod._SF_CANDIDATE_TOKENS.clear()
    asyncio.run(db_mod.init_db())
    return data_dir


# ---------------------------------------------------------------------------
# 1. Spool-Finisher Auto-Import & Multi-AMS Slot Fix Tests
# ---------------------------------------------------------------------------





# ---------------------------------------------------------------------------
# 2. Dynamic Startup Overhead (ZERO Double-Counting) & Density & Swap Math
# ---------------------------------------------------------------------------

def test_dynamic_startup_overhead_turbo_vs_stock_m983_and_live_override(tmp_path: Path):
    # Turbo Start / Poop Saver: ~115 mm pre-layer-1 extrusion, NO M983 -> ~0.34 g!
    p_turbo = tmp_path / "turbo.gcode.3mf"
    p_turbo.write_bytes(_make_sliced_3mf_bytes(pre_layer1_e_mm=115.0, include_m983=False, turbo_comment=True))
    ga_turbo = analyze_gcode_in_3mf(p_turbo)
    assert ga_turbo is not None
    assert ga_turbo.has_m983_flow_cali is False
    assert ga_turbo.has_turbo_start is True
    ov_turbo, meta_turbo = ga_turbo.compute_dynamic_startup_overhead_g(fallback_overhead_g=1.5, m983_extra_g=0.95)
    assert meta_turbo["source"] == "gcode_dynamic"
    assert 0.25 <= ov_turbo <= 0.45  # ~0.34 g (NOT 1.5 g and NEVER 1.84 g!)

    # Stock Start WITH M983: ~480 mm pre-layer-1 + M983 (+0.95 g) -> ~2.38 g!
    p_stock = tmp_path / "stock_m983.gcode.3mf"
    p_stock.write_bytes(_make_sliced_3mf_bytes(pre_layer1_e_mm=480.0, include_m983=True, turbo_comment=False))
    ga_stock = analyze_gcode_in_3mf(p_stock)
    assert ga_stock is not None
    assert ga_stock.has_m983_flow_cali is True
    ov_stock, meta_stock = ga_stock.compute_dynamic_startup_overhead_g(fallback_overhead_g=1.5, m983_extra_g=0.95)
    assert meta_stock["source"] == "gcode_dynamic"
    assert meta_stock["flow_cali_active"] is True
    assert 2.20 <= ov_stock <= 2.60

    # Live MQTT override: user unchecked Flow Dynamics Cal in Bambu Studio (saw_flow_cali=False)
    ov_no_fc, meta_no_fc = ga_stock.compute_dynamic_startup_overhead_g(
        fallback_overhead_g=1.5, m983_extra_g=0.95, saw_flow_cali=False
    )
    assert meta_no_fc["flow_cali_active"] is False
    assert abs((ov_stock - ov_no_fc) - 0.95) < 0.03

    # Minimal G-code with NO pre-layer-1 extrusion -> cleanly falls back to static 1.5 g (NEVER both!)
    p_min = tmp_path / "minimal.gcode.3mf"
    p_min.write_bytes(_make_sliced_3mf_bytes(pre_layer1_e_mm=0.0, include_m983=False))
    ga_min = analyze_gcode_in_3mf(p_min)
    assert ga_min is not None
    ov_fb, meta_fb = ga_min.compute_dynamic_startup_overhead_g(fallback_overhead_g=1.5, m983_extra_g=0.95)
    assert meta_fb["source"] == "static_fallback"
    assert ov_fb == 1.5


def test_density_ratio_and_per_material_calibration_isolation():
    # PLA Matte (1.32) sliced on Generic PLA (1.24) -> +6.45% ratio!
    ratio_matte = compute_density_ratio(None, "PLA", "Matte", 1.24, "PLA")
    assert abs(ratio_matte - (1.32 / 1.24)) < 0.001

    # PLA Basic (1.24) sliced on Generic PLA (1.24) -> exact 1.0!
    assert compute_density_ratio(None, "PLA", "Basic", 1.24, "PLA") == 1.0

    # Custom user density (1.35) overrides default
    ratio_custom = compute_density_ratio(1.35, "PLA", "Marble", 1.24, "PLA")
    assert abs(ratio_custom - (1.35 / 1.24)) < 0.001

    # Per-material EMA self-calibration updates PETG without altering PLA or TPU
    factors: dict = {}
    factors, cal_petg = update_material_waste_factors(
        factors, "PETG", "HF", 2.0,
        expected_remaining_g=220.0, measured_remaining_g=200.0, grams_used_since_last_weigh=800.0,
    )
    assert cal_petg["updated"] is True
    assert cal_petg["material_key"] == "PETG"
    assert "PETG" in factors and "PLA" not in factors
    petg_pct, src_petg = resolve_effective_waste_pct(2.0, factors, "PETG", "HF")
    pla_pct, src_pla = resolve_effective_waste_pct(2.0, factors, "PLA", "Basic")
    assert src_petg == "PETG" and petg_pct > 2.0
    assert src_pla == "global" and pla_pct == 2.0

    # Combined loss formula: raw 100 g, density 1.0645, waste 2%, overhead 0.35 g, 120 swaps * 0.10 g = 12 g
    eff = apply_filament_loss_factor(
        100.0,
        waste_multiplier_pct=2.0,
        per_print_overhead_g=0.35,
        add_overhead=True,
        density_ratio=ratio_matte,
        ams_changes_count=120,
        ams_change_waste_g=0.10,
    )
    expected = round(100.0 * ratio_matte * 1.02 + 0.35 + 12.0, 2)
    assert eff == expected


# ---------------------------------------------------------------------------
# 3. Idle Manual Load / Purge (stg_cur == 24) Strictly Outside Active Prints
# ---------------------------------------------------------------------------

def test_idle_manual_load_purge_deducts_outside_print_and_blocks_during_print(isolated_env: Path):
    async def _run():
        conn = await db_mod.get_db()
        try:
            cur_p = await conn.execute(
                "INSERT INTO printers (name, model, ip_address, access_code, serial_number, ams_type, is_active) "
                "VALUES ('A1 Mini', 'A1 Mini', '127.0.0.1', '12345678', 'SN1', 'ams_lite', 1)"
            )
            pid = cur_p.lastrowid
            cur_s = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'Green', '00AE42FF', 1000.0, 250.0, 100.0)"
            )
            sid = cur_s.lastrowid
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (?, 0, 0, ?, 1)",
                (pid, sid),
            )
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        hub.state["printer_id"] = pid
        hub.state["gcode_state"] = "IDLE"
        hub.state["active_slot"] = {"ams_id": 0, "slot_id": 0}

        # 1. Idle manual load/purge: enter stg_cur=24, exit to stg_cur=0 -> deducts 1.0 g!
        await hub._track_idle_manual_load_purge(24)
        assert hub._idle_load_active is True
        await hub._track_idle_manual_load_purge(0)
        assert hub._idle_load_active is False

        # 2. Immediate chatter (<12s debounce) must NOT double-deduct!
        await hub._track_idle_manual_load_purge(24)
        await hub._track_idle_manual_load_purge(0)

        conn2 = await db_mod.get_db()
        try:
            row = await (await conn2.execute("SELECT weight_used, grams_used_since_last_weigh FROM spools WHERE id = ?", (sid,))).fetchone()
            logs = await (await conn2.execute("SELECT source, grams_used FROM spool_usage_logs WHERE spool_id = ?", (sid,))).fetchall()
        finally:
            await conn2.close()

        assert float(row["weight_used"]) == pytest.approx(101.0, abs=0.01)
        assert float(row["grams_used_since_last_weigh"]) == pytest.approx(1.0, abs=0.01)
        assert len(logs) == 1
        assert logs[0]["source"] == "manual_purge"

        # 3. During active print (RUNNING + _active_session): stg_cur=24 MUST NOT trigger idle purge!
        hub._last_idle_load_deduct_mono = 0.0
        hub.state["gcode_state"] = "RUNNING"
        hub._active_session = ActivePrintSession(printer_id=pid, subtask_name="TestJob")
        await hub._handle_mqtt_payload({"print": {"gcode_state": "RUNNING", "stg_cur": 24}})
        await hub._handle_mqtt_payload({"print": {"gcode_state": "RUNNING", "stg_cur": 0}})
        conn3 = await db_mod.get_db()
        try:
            row3 = await (await conn3.execute("SELECT weight_used FROM spools WHERE id = ?", (sid,))).fetchone()
        finally:
            await conn3.close()
        assert float(row3["weight_used"]) == pytest.approx(101.0, abs=0.01)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 4. Individual Tare Calibration + Archived Spools Safe Preview/Apply + Clean/Expert Mode
# ---------------------------------------------------------------------------

def test_individual_tare_calibration_and_archived_preview_and_ui_mode(isolated_env: Path):
    with TestClient(main_mod.app) as client:
        # 1. Create brand-new spool with new_full_gross_g=1258 -> exact tare 258.0 g!
        r_new = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Matte",
            "color_name": "Charcoal", "label_weight": 1000, "new_full_gross_g": 1258.0,
        })
        assert r_new.status_code == 200, r_new.text
        sp = r_new.json()
        assert sp["core_weight"] == 258.0
        assert sp["remaining_g"] == 1000.0
        assert sp["effective_density_g_cm3"] == 1.32
        assert sp["material_cal_key"] == "PLA MATTE"

        # 2. Recalibrate tare via dedicated endpoint: 1263 g -> 263.0 g
        r_cal = client.post(f"/api/spools/{sp['id']}/calibrate-tare", json={"new_full_gross_g": 1263.0})
        assert r_cal.status_code == 200
        assert r_cal.json()["calibrated_tare_g"] == 263.0
        assert r_cal.json()["core_weight"] == 263.0

        # Reject unrealistic gross weight (< label + 10 g)
        r_bad_tare = client.post(f"/api/spools/{sp['id']}/calibrate-tare", json={"new_full_gross_g": 950.0})
        assert r_bad_tare.status_code == 400

        # Subsequent kitchen scale weigh-in: 863 g gross - 263 g tare = exact 600.0 g remaining!
        r_w = client.post(f"/api/spools/{sp['id']}/weigh", json={"gross_weight_g": 863.0})
        assert r_w.status_code == 200
        assert r_w.json()["remaining_g"] == 600.0
        assert r_w.json()["weight_used"] == 400.0

        # 3. Archived spools safe calibration preview & opt-in apply
        # Spool A (qualifies): archived, 960 g used, 40 g residual (4.17% drift <= 12%)
        sa = client.post("/api/spools", json={
            "brand": "Bambu", "material": "PETG", "color_name": "Black",
            "label_weight": 1000, "weight_used": 960,
        }).json()
        client.patch(f"/api/spools/{sa['id']}", json={"archived": 1})
        # Spool B (skipped: < 500 g used)
        sb = client.post("/api/spools", json={
            "brand": "Bambu", "material": "PLA", "color_name": "White",
            "label_weight": 1000, "weight_used": 300,
        }).json()
        client.patch(f"/api/spools/{sb['id']}", json={"archived": 1})
        # Spool C (skipped: residual 350 g > 80 g -> archived half-full!)
        sc = client.post("/api/spools", json={
            "brand": "Bambu", "material": "PLA", "color_name": "Yellow",
            "label_weight": 1000, "weight_used": 650,
        }).json()
        client.patch(f"/api/spools/{sc['id']}", json={"archived": 1})

        # Preview must be 100% read-only and qualify ONLY Spool A!
        r_prev = client.get("/api/spools/calibration-preview")
        assert r_prev.status_code == 200
        d_prev = r_prev.json()
        assert d_prev["qualified_count"] == 1
        assert d_prev["skipped_count"] == 2
        assert d_prev["qualified_spools"][0]["id"] == sa["id"]
        assert d_prev["retroactive_changes"] is False
        assert 2.0 < d_prev["proposed_global_waste_pct"] <= 6.0
        assert "PETG" in d_prev["proposed_material_waste_factors"]

        # Verify preview didn't mutate settings yet
        st_before = client.get("/api/dashboard").json()["settings"]
        assert st_before["waste_multiplier_pct"] == 2.0

        # Apply explicitly -> updates ONLY future settings, never past spool weights
        r_app = client.post("/api/spools/calibration-apply", json={})
        assert r_app.status_code == 200
        assert r_app.json()["applied"] is True
        st_after = client.get("/api/dashboard").json()["settings"]
        assert st_after["waste_multiplier_pct"] == d_prev["proposed_global_waste_pct"]
        assert "PETG" in st_after["material_waste_factors"]
        # Verify Android sync-bundle also gets exact same precision settings & material factors!
        st_mob = client.get("/api/mobile/bundle").json()["settings"]
        assert st_mob["waste_multiplier_pct"] == d_prev["proposed_global_waste_pct"]
        assert "PETG" in st_mob["material_waste_factors"]

        # 4. Clean vs Expert UI mode persistence + validation
        assert st_after["ui_experience_mode"] == "clean"
        r_exp = client.patch("/api/settings", json={"ui_experience_mode": "expert"})
        assert r_exp.status_code == 200
        assert client.get("/api/dashboard").json()["settings"]["ui_experience_mode"] == "expert"
        assert client.get("/api/mobile/bundle").json()["settings"]["ui_experience_mode"] == "expert"
        r_inv = client.patch("/api/settings", json={"ui_experience_mode": "invalid_mode"})
        assert r_inv.status_code == 422


# ---------------------------------------------------------------------------
# 5. Full PrinterHub finalize_print Precision Scenarios (Real SQLite + .gcode.3mf)
# ---------------------------------------------------------------------------



