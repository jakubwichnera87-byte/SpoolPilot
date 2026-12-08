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
from backend.ams_swap import parse_ams_tool_index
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

def test_parse_ams_tool_index_handles_int_and_colon_syntax():
    assert parse_ams_tool_index("0") == 0
    assert parse_ams_tool_index("3") == 3
    assert parse_ams_tool_index("0:0") == 0
    assert parse_ams_tool_index("0:1") == 1
    assert parse_ams_tool_index("1:2") == 6
    assert parse_ams_tool_index("3:3") == 15
    assert parse_ams_tool_index("99:99") == 15
    assert parse_ams_tool_index("", default=2) == 2


def test_spool_finisher_auto_import_discovery_analyze_build_and_library(isolated_env: Path):
    lib_dir = isolated_env / "library"
    cache_dir = isolated_env / "gcode_cache"
    lib_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    # 1. Place an unsliced .3mf (must be skipped!)
    unsliced_buf = io.BytesIO()
    with zipfile.ZipFile(unsliced_buf, "w") as zf:
        zf.writestr("3D/3dmodel.model", b"<model/>")
    (lib_dir / "unsliced_mesh.3mf").write_bytes(unsliced_buf.getvalue())

    # 2. Place an already-built *_SpoolFinisher.gcode.3mf (must be skipped!)
    sliced_bytes = _make_sliced_3mf_bytes(used_g_slots=[(1, "PLA", "#FF0000", 80.0)], layers=10)
    (lib_dir / "old_SpoolFinisher.gcode.3mf").write_bytes(sliced_bytes)

    # 3. Place valid sliced .gcode.3mf files in library and printer_cache
    (lib_dir / "benchy_plate.gcode.3mf").write_bytes(sliced_bytes)
    time.sleep(0.02)
    (cache_dir / "dragon_latest.gcode.3mf").write_bytes(sliced_bytes)

    with TestClient(main_mod.app) as client:
        # Create two spools (source with 35 g left, target with 900 g left)
        s1 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "color_name": "Red",
            "label_weight": 1000, "remaining_g": 35,
        }).json()
        s2 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "color_name": "Blue",
            "color_hex": "#2563EB", "label_weight": 1000, "remaining_g": 900,
        }).json()

        # List candidates
        r_cands = client.get("/api/ams/spool-finisher/candidates")
        assert r_cands.status_code == 200
        d_cands = r_cands.json()
        assert d_cands["ok"] is True
        fnames = [c["filename"] for c in d_cands["candidates"]]
        assert "dragon_latest.gcode.3mf" in fnames
        assert "benchy_plate.gcode.3mf" in fnames
        assert "unsliced_mesh.3mf" not in fnames
        assert "old_SpoolFinisher.gcode.3mf" not in fnames
        assert fnames[0] == "dragon_latest.gcode.3mf"  # freshest first
        tok = d_cands["candidates"][0]["token"]

        # Reject tampered / traversal token
        r_bad = client.post("/api/ams/spool-finisher/analyze-auto", json={
            "source_token": "../../etc/passwd",
            "remaining_g": 35,
        })
        assert r_bad.status_code == 404

        # Analyze via multipart form using "0:0" slot syntax (verifies v8.4.7 bug fix!) + source_token
        r_an = client.post("/api/ams/spool-finisher/analyze", data={
            "source_token": tok,
            "source_spool_id": str(s1["id"]),
            "source_slot_idx": "0:0",
            "safety_margin_g": "6",
        })
        assert r_an.status_code == 200, r_an.text
        d_an = r_an.json()
        assert d_an["ok"] is True
        assert d_an["switch_needed"] is True
        assert d_an["source_origin"] == "printer_cache"

        # Android JSON build-auto with auto_latest=True + "0:0" -> "0:1" + auto_import_library=True
        r_bld = client.post("/api/ams/spool-finisher/build-auto", json={
            "auto_latest": True,
            "source_spool_id": s1["id"],
            "target_spool_id": s2["id"],
            "source_slot_idx": "0:0",
            "target_slot_idx": "0:1",
            "safety_margin_g": 6.0,
            "auto_import_library": True,
        })
        assert r_bld.status_code == 200, r_bld.text
        d_bld = r_bld.json()
        assert d_bld["ok"] is True
        assert d_bld["output_filename"].endswith("_SpoolFinisher.gcode.3mf")
        assert d_bld["library_imported"] is True
        assert d_bld["library_item_id"] is not None

        # Verify built output downloads cleanly and has valid updated MD5
        r_dl = client.get(d_bld["download_url"])
        assert r_dl.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_dl.content), "r") as zf:
            gc = zf.read("Metadata/plate_1.gcode")
            md5_stored = zf.read("Metadata/plate_1.gcode.md5").decode("ascii").strip()
            assert md5_stored == hashlib.md5(gc).hexdigest().upper()
            assert b"M620 S1A" in gc
            assert b"T1" in gc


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

def test_finalize_print_precision_turbo_matte_multicolor_and_partial_skip(isolated_env: Path, tmp_path: Path):
    async def _run():
        conn = await db_mod.get_db()
        try:
            cur_p = await conn.execute(
                "INSERT INTO printers (name, model, ip_address, access_code, serial_number, ams_type, is_active) "
                "VALUES ('A1 Mini', 'A1 Mini', '127.0.0.1', '12345678', 'SN1', 'ams_lite', 1)"
            )
            pid = cur_p.lastrowid
            # Slot A1 (0:0): PLA Matte (1.32 g/cm³)
            cur_s1 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Matte', 'Charcoal', '222222FF', 1000.0, 250.0, 0.0)"
            )
            s1_id = cur_s1.lastrowid
            # Slot A2 (0:1): PLA Basic (1.24 g/cm³)
            cur_s2 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'White', 'FFFFFFFF', 1000.0, 250.0, 0.0)"
            )
            s2_id = cur_s2.lastrowid
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (?, 0, 0, ?, 1)",
                (pid, s1_id),
            )
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (?, 0, 1, ?, 1)",
                (pid, s2_id),
            )
            await conn.commit()
        finally:
            await conn.close()

        # Scenario A: 2-color AMS print with Turbo Start (~0.34 g overhead, NO M983), 40 color changes (20 per slot -> 2.0 g each!),
        # sliced with Generic PLA 1.24 on BOTH slots while Slot A1 physically holds PLA Matte (1.32)!
        p_multi = tmp_path / "multi_turbo.gcode.3mf"
        p_multi.write_bytes(_make_sliced_3mf_bytes(
            used_g_slots=[(1, "PLA", "#222222", 50.0), (2, "PLA", "#FFFFFF", 50.0)],
            pre_layer1_e_mm=115.0,
            include_m983=False,
            turbo_comment=True,
            slicer_densities="1.24,1.24",
            layers=10,
            color_swaps=40,
        ))
        parsed = parse_3mf_file(p_multi)
        ga = analyze_gcode_in_3mf(p_multi)
        assert parsed is not None and ga is not None

        conn_pr = await db_mod.get_db()
        try:
            cur_job = await conn_pr.execute(
                "INSERT INTO prints (printer_id, title, status, grams_deducted) VALUES (?, 'MultiTurbo', 'printing', 0)",
                (pid,),
            )
            print_id = cur_job.lastrowid
            await conn_pr.commit()
        finally:
            await conn_pr.close()

        hub = PrinterHub()
        hub.state["printer_id"] = pid
        hub.state["ams_type"] = "ams_lite"
        sess = ActivePrintSession(
            printer_id=pid,
            print_db_id=print_id,
            subtask_name="MultiTurbo",
            ams_type="ams_lite",
            parsed_3mf=parsed,
            gcode=ga,
            path_3mf=p_multi,
            max_layer=10,
            max_progress=100,
            slot_snapshot={(0, 0): s1_id, (0, 1): s2_id},
            active_trays_seen=[(0, 0), (0, 1)],
        )
        await hub._finalize_detached_session(sess, "completed")

        conn_chk = await db_mod.get_db()
        try:
            pr_row = await (await conn_chk.execute("SELECT filament_grams, grams_deducted, slot_breakdown_json FROM prints WHERE id = ?", (print_id,))).fetchone()
            sp1_after = await (await conn_chk.execute("SELECT weight_used FROM spools WHERE id = ?", (s1_id,))).fetchone()
            sp2_after = await (await conn_chk.execute("SELECT weight_used FROM spools WHERE id = ?", (s2_id,))).fetchone()
        finally:
            await conn_chk.close()

        assert pr_row["grams_deducted"] == 1
        bd = json.loads(pr_row["slot_breakdown_json"])
        assert len(bd) == 2
        # Slot 1 (PLA Matte 1.32/1.24): 50 * 1.0645 * 1.02 + ~0.34 dynamic overhead + 20 * 0.10 = ~56.63 g!
        assert bd[0]["accounting"]["overhead_source"] == "gcode_dynamic"
        assert bd[0]["accounting"]["overhead_g"] < 0.45  # Turbo Start dynamic overhead (NOT 1.5 g!)
        assert bd[0]["accounting"]["density_ratio"] > 1.06
        assert bd[0]["accounting"]["ams_swaps"] == 20
        assert bd[0]["accounting"]["ams_swap_waste_g"] == 2.0
        # Slot 2 (PLA Basic 1.24/1.24): 50 * 1.0 * 1.02 + 0.0 overhead + 20 * 0.10 = 53.0 g!
        assert bd[1]["accounting"]["overhead_g"] == 0.0
        assert bd[1]["accounting"]["density_ratio"] == 1.0
        assert bd[1]["accounting"]["ams_swaps"] == 20
        assert bd[1]["grams"] == pytest.approx(53.0, abs=0.05)
        assert float(sp1_after["weight_used"]) == pytest.approx(bd[0]["grams"], abs=0.02)
        assert float(sp2_after["weight_used"]) == pytest.approx(bd[1]["grams"], abs=0.02)

        # Re-finalizing same session MUST be idempotent (ZERO double-deduction!)
        await hub._finalize_detached_session(sess, "completed")
        conn_chk2 = await db_mod.get_db()
        try:
            sp1_again = await (await conn_chk2.execute("SELECT weight_used FROM spools WHERE id = ?", (s1_id,))).fetchone()
        finally:
            await conn_chk2.close()
        assert float(sp1_again["weight_used"]) == float(sp1_after["weight_used"])

        # Scenario B: Cancelled at layer 4/10 with Stock Start + M983 + skipped Object #2 from layer 2!
        p_cancel = tmp_path / "cancel_skip_m983.gcode.3mf"
        p_cancel.write_bytes(_make_sliced_3mf_bytes(
            used_g_slots=[(1, "PLA", "#FFFFFF", 100.0)],
            pre_layer1_e_mm=480.0,
            include_m983=True,
            turbo_comment=False,
            slicer_densities="1.24",
            layers=10,
            e_per_layer_mm=200.0,
            include_object_2=True,
        ))
        parsed_c = parse_3mf_file(p_cancel)
        ga_c = analyze_gcode_in_3mf(p_cancel)
        conn_c = await db_mod.get_db()
        try:
            cur_jc = await conn_c.execute(
                "INSERT INTO prints (printer_id, title, status, grams_deducted) VALUES (?, 'CancelSkipM983', 'printing', 0)",
                (pid,),
            )
            cancel_pid = cur_jc.lastrowid
            await conn_c.commit()
        finally:
            await conn_c.close()

        sess_c = ActivePrintSession(
            printer_id=pid,
            print_db_id=cancel_pid,
            subtask_name="CancelSkipM983",
            ams_type="ams_lite",
            parsed_3mf=parsed_c,
            gcode=ga_c,
            path_3mf=p_cancel,
            max_layer=4,
            max_progress=40,
            saw_prepare_stages=True,
            saw_flow_cali=True,
            skipped_objects={2: 2},
            slot_snapshot={(0, 1): s2_id},
            active_trays_seen=[(0, 1)],
        )
        await hub._finalize_detached_session(sess_c, "failed")
        conn_c2 = await db_mod.get_db()
        try:
            pr_c = await (await conn_c2.execute("SELECT filament_grams, slot_breakdown_json FROM prints WHERE id = ?", (cancel_pid,))).fetchone()
        finally:
            await conn_c2.close()
        bd_c = json.loads(pr_c["slot_breakdown_json"])
        assert bd_c[0]["accounting"]["overhead_source"] == "gcode_dynamic"
        assert bd_c[0]["accounting"]["flow_cali_active"] is True
        assert 2.20 <= bd_c[0]["accounting"]["overhead_g"] <= 2.60
        # 4 layers of PartA + 2 layers of PartB out of 20 total object-layers (~30% of 100g, NOT 40%!)
        assert 25.0 <= bd_c[0]["accounting"]["raw_g"] <= 42.0
        assert bd_c[0]["grams"] < 46.0

    asyncio.run(_run())


def test_zero_duplicate_dom_ids_and_v847_ui_presence():
    import re
    for rel in ("frontend/index.html", "android/assets/www/index.html"):
        html = Path(rel).read_text(encoding="utf-8")
        ids = re.findall(r'\bid="([^"]+)"', html)
        seen: set[str] = set()
        dupes = [x for x in ids if x in seen or seen.add(x)]
        assert not dupes, f"Duplicate DOM IDs in {rel}: {dupes}"
    pc_html = Path("frontend/index.html").read_text(encoding="utf-8")
    for req_id in (
        "sel-sf-auto-source", "btn-sf-auto-latest", "btn-sf-fetch-printer", "chk-sf-auto-library",
        "chk-dynamic-gcode-overhead", "inp-m983-overhead", "chk-track-manual-purge", "inp-manual-purge-g",
        "chk-use-density-corr", "chk-per-mat-cal", "inp-ams-change-waste-g", "btn-preview-archived-cal",
        "weigh-new-full-gross", "btn-weigh-calibrate-tare", "spool-density",
        "sel-ui-experience-mode", "btn-pc-ui-mode-toggle", "live-more-actions-menu",
        "ai-guard-expand-details", "pc-ams-swap-subtabs",
    ):
        assert f'id="{req_id}"' in pc_html, f"Missing PC DOM ID: {req_id}"
    mob_html = Path("android/assets/www/index.html").read_text(encoding="utf-8")
    for req_id in (
        "mob-sf-auto-source", "mob-sf-btn-auto", "mob-sf-btn-ftps", "mob-sf-btn-build",
        "st-dyn-gcode-overhead", "st-m983-overhead", "st-track-manual-purge", "st-manual-purge-g",
        "st-use-density-corr", "st-per-mat-cal", "st-ams-change-waste", "btn-mob-arch-cal-prev",
        "sm-new-full-gross", "sm-new-full-tare-btn",
        "st-ui-exp-mode", "btn-mob-ui-mode-toggle", "mob-live-more-actions", "mob-ams-swap-subtabs",
    ):
        assert f'id="{req_id}"' in mob_html, f"Missing Android DOM ID: {req_id}"
