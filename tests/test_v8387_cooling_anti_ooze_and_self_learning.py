"""v8.3.87 Regression Tests:
1) Anti-Ooze Clean Tip: NO slow blocking M109 S140 over purge wiper — immediate M104 S0 + 6s M400 P6000
   tip-freeze blast + tall/by-object collision guard around inward wiper snaps.
2) Post-Print Cooling (Timed G-code & Live LAN MQTT): direct center airflow onto model (NO faulty -14 mm
   Y offset on wrap-around A1/A1 mini cooling ducts) + strict Z-first (+15 mm -> XY -> +10 mm) collision safety.
3) Filament Usage Self-Learning parity across ALL deduction paths:
   - Bambu Cloud sync (PC & Android standalone) applies waste_multiplier_pct + per_print_overhead_g once/print
   - Non-3MF / single-spool LAN fallback applies waste_multiplier_pct + per_print_overhead_g
   - Self-calibration ceiling respects manual settings > 6% (up to 15%) instead of truncating to 6% on 0g drift.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from backend.gcode_analysis import (
    apply_filament_loss_factor,
    compute_self_calibrated_waste_pct,
)
from backend.gcode_studio.engine import (
    _apply_anti_ooze_clean_tip,
    _apply_cool_park_center,
    _apply_unified_post_cooling,
    _detect_printer_envelope,
)

ROOT = Path(__file__).resolve().parents[1]
ANDROID_HTML = ROOT / "android" / "assets" / "www" / "index.html"

SAMPLE_A1M_END = (
    "M400\n"
    "G92 E0\n"
    "G1 E-0.8 F1800\n"
    "G1 Z{min(max_layer_z+2, 180)} F900\n"
    "G1 X-13.5 F3000\n"
    "M620 S255\n"
    "T255\n"
    "M621 S255\n"
    "M104 S0\n"
    "M140 S0\n"
    ";=====printer finish  sound=========\n"
    "M1006 S1\n"
    "M18 X Y Z\n"
)


def test_anti_ooze_fast_6s_freeze_no_m109_s140_and_tall_collision_guard():
    """Anti-Ooze MUST NOT emit blocking M109 S140 and MUST guard inward wiper snaps on tall/by-object prints."""
    out_m, notes_m = _apply_anti_ooze_clean_tip(SAMPLE_A1M_END, base_printer="Bambu Lab A1 mini 0.4 nozzle")
    assert "M109 S140" not in out_m
    assert "M104 S0 ; nozzle heater completely off immediately" in out_m
    assert "M106 P1 S255 ; brief 6s tip-freeze blast over purge chute" in out_m
    assert "M400 P6000" in out_m
    assert "M106 P1 S0 ; part fan off immediately" in out_m
    assert out_m.index("M621 S255") < out_m.index("M104 S0 ; nozzle heater completely off immediately")
    assert out_m.index("M106 P1 S255") < out_m.index("M400 P6000") < out_m.index("M106 P1 S0") < out_m.index("G1 X0 F18000")

    # Tall (>175mm) or by-object prints MUST lift to Z180 FIRST and SKIP inward X0 wiper snaps completely
    assert '{if print_sequence == "by object" || max_layer_z > 175.0}' in out_m
    assert '{if max_layer_z <= 175.0 && print_sequence != "by object"}' in out_m
    guard_block = out_m.split('{if max_layer_z <= 175.0 && print_sequence != "by object"}', 1)[1].split("{endif}", 1)[0]
    assert "G1 X0 F18000" in guard_block
    assert "G1 X-13.5 F3000" in guard_block
    assert notes_m

    # Full-size A1 (256mm) uses 251.0 safe ceiling and X-48.2 / X-28.5
    out_a1, _ = _apply_anti_ooze_clean_tip(SAMPLE_A1M_END, base_printer="Bambu Lab A1 0.4 nozzle")
    assert "M109 S140" not in out_a1
    assert '{if print_sequence == "by object" || max_layer_z > 251.0}' in out_a1
    assert '{if max_layer_z <= 251.0 && print_sequence != "by object"}' in out_a1
    assert "G1 Z256 F1200" in out_a1
    assert "G1 X-28.5 F18000" in out_a1


def test_post_print_cooling_direct_center_airflow_no_minus_14mm_offset():
    """Both Timed G-code Cooling and Live LAN MQTT Cooling MUST aim directly onto model center (zero -14 mm shift)."""
    env_a1m = _detect_printer_envelope("", "Bambu Lab A1 mini 0.4 nozzle")
    env_a1 = _detect_printer_envelope("", "Bambu Lab A1 0.4 nozzle")
    env_p1s = _detect_printer_envelope("", "Bambu Lab P1S 0.4 nozzle")
    env_h2d = _detect_printer_envelope("", "Bambu Lab H2D 0.4 nozzle")
    assert (env_a1m["center_x"], env_a1m["center_y"]) == (90.0, 90.0)
    assert (env_a1["center_x"], env_a1["center_y"]) == (128.0, 128.0)
    assert (env_p1s["center_x"], env_p1s["center_y"]) == (128.0, 128.0)
    assert (env_h2d["center_x"], env_h2d["center_y"]) == (175.0, 160.0)

    # 1) Timed cooling (Bambu template)
    timed_out, _ = _apply_unified_post_cooling(
        SAMPLE_A1M_END, explicit_cool_sec=300, is_raw_gcode=False, base_printer="Bambu Lab A1 mini 0.4 nozzle"
    )
    assert "- 14.0" not in timed_out
    assert "first_layer_center_no_wipe_tower[1]))} F6000" in timed_out
    assert "first_layer_print_size[1] * 0.15))}" in timed_out
    assert "first_layer_print_size[1] * 0.85))}" in timed_out
    assert timed_out.index("G1 Z{min(max_layer_z + 15.0, 180.0)} F1200") < timed_out.index("first_layer_center_no_wipe_tower[1]))} F6000") < timed_out.index("G1 Z{min(max_layer_z + 10.0, 180.0)} F1200")

    # 2) Live LAN MQTT cooling (Bambu template)
    mqtt_out, _ = _apply_cool_park_center(
        SAMPLE_A1M_END, is_raw_gcode=False, base_printer="Bambu Lab A1 mini 0.4 nozzle", target_temp=35
    )
    assert "- 14.0" not in mqtt_out
    assert "YMID={max(15.0, min(165.0, first_layer_center_no_wipe_tower[1]))}" in mqtt_out
    assert "YMIN={max(15.0, min(165.0, first_layer_print_min[1] + first_layer_print_size[1] * 0.15))}" in mqtt_out
    assert "YMAX={max(15.0, min(165.0, first_layer_print_min[1] + first_layer_print_size[1] * 0.85))}" in mqtt_out
    assert mqtt_out.index("G1 Z{min(max_layer_z + 15.0, 180.0)} F1200") < mqtt_out.index("first_layer_center_no_wipe_tower[1]))} F6000") < mqtt_out.index("G1 Z{min(max_layer_z + 10.0, 180.0)} F1200")

    # 3) Raw G-code mode aims straight at (90, 90) on A1 mini
    raw_mqtt, _ = _apply_cool_park_center(
        SAMPLE_A1M_END, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=40.0, target_temp=35
    )
    assert "G1 X90 Y90 F6000" in raw_mqtt
    assert "YMID=90.0" in raw_mqtt


def test_self_calibration_preserves_manual_above_6pct_while_capping_default_auto_learn():
    """Manual waste_multiplier_pct > 6% (up to 15%) MUST NOT be silently truncated to 6% on 0g drift."""
    # Manual 8.0%, 0g drift over 300g -> stays 8.0% (previously truncated down to 6.0%!)
    res_zero = compute_self_calibrated_waste_pct(8.0, 700.0, 700.0, 300.0)
    assert res_zero["updated"] is True
    assert res_zero["old_waste_pct"] == 8.0
    assert res_zero["new_waste_pct"] == 8.0

    # Manual 8.0%, negative drift (-6g over 300g = -2%) -> smoothly learns downward toward 6.0%
    res_down = compute_self_calibrated_waste_pct(8.0, 700.0, 706.0, 300.0)
    assert res_down["updated"] is True
    assert res_down["new_waste_pct"] == 7.4  # 0.7*8.0 + 0.3*6.0

    # Default auto-learning starting at 5.8% STILL caps at 6.0%
    res_cap = compute_self_calibrated_waste_pct(5.8, 700.0, 676.0, 200.0)
    assert res_cap["updated"] is True
    assert res_cap["new_waste_pct"] <= 6.0

    # Values above Settings ceiling (15.0%) still clamp safely at 15.0%
    res_hi = compute_self_calibrated_waste_pct(22.0, 700.0, 700.0, 200.0)
    assert res_hi["old_waste_pct"] == 15.0
    assert res_hi["new_waste_pct"] == 15.0


def test_bambu_cloud_sync_applies_learned_waste_multiplier_and_single_overhead(tmp_path: Path, monkeypatch):
    """Bambu Cloud sync MUST apply waste_multiplier_pct and add per_print_overhead_g ONCE per print (matching LAN .3mf)."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    import backend.bambu_cloud as bc
    import backend.db as db_mod

    async def _run():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok_v8387")
            await db_mod.set_setting(conn, "bambu_cloud_uid", "uid_v8387")
            await db_mod.set_setting(conn, "cloud_baseline_task_id", "100")
            await db_mod.set_setting(conn, "waste_multiplier_pct", "5.0")
            await db_mod.set_setting(conn, "per_print_overhead_g", "2.0")

            await conn.execute(
                "INSERT INTO printers (name, model, serial_number, ip_address, access_code, is_active, ams_type) "
                "VALUES ('A1 Mini', 'A1 Mini', 'SN_CLOUD_8387', '192.168.1.99', '12345678', 1, 'ams_lite')"
            )
            pid = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]

            await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Green', '00AE42FF', 1000.0, 0.0)"
            )
            sp1 = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]
            await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'White', 'FFFFFFFF', 1000.0, 0.0)"
            )
            sp2 = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]

            await conn.execute(
                "INSERT OR REPLACE INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)",
                (pid, sp1),
            )
            await conn.execute(
                "INSERT OR REPLACE INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 1, ?)",
                (pid, sp2),
            )
            await conn.commit()

            task_multi = {
                "id": 101,
                "title": "TwoColor_8387",
                "status": 2,
                "deviceId": "SN_CLOUD_8387",
                "costTime": 1800,
                "weight": 120.0,
                "startTime": "2026-12-07T10:00:00Z",
                "endTime": "2026-12-07T10:30:00Z",
                "amsDetailMapping": [
                    {"ams": 0, "slotId": 0, "filamentType": "PLA", "targetColor": "00AE42FF", "weight": 100.0},
                    {"ams": 0, "slotId": 1, "filamentType": "PLA", "targetColor": "FFFFFFFF", "weight": 20.0},
                ],
            }
            with patch.object(bc, "fetch_cloud_tasks", new=AsyncMock(return_value={"hits": [task_multi]})):
                res = await bc.sync_cloud_tasks(conn=conn)
                assert res["ok"] is True

            # Slot 0: 100 * 1.05 + 2.0 = 107.0g; Slot 1: 20 * 1.05 = 21.0g (overhead ONCE per print!)
            u1 = float((await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sp1,))).fetchone())["weight_used"])
            u2 = float((await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sp2,))).fetchone())["weight_used"])
            assert u1 == pytest.approx(107.0, abs=0.02)
            assert u2 == pytest.approx(21.0, abs=0.02)

            # Now test explicit 0% / 0g disables loss factor cleanly (no fallback to 2.0 / 1.5!)
            await db_mod.set_setting(conn, "waste_multiplier_pct", "0")
            await db_mod.set_setting(conn, "per_print_overhead_g", "0")
            await conn.commit()
            task_zero = {
                "id": 102,
                "title": "ZeroLoss_8387",
                "status": 2,
                "deviceId": "SN_CLOUD_8387",
                "costTime": 600,
                "weight": 50.0,
                "startTime": "2026-12-07T11:00:00Z",
                "endTime": "2026-12-07T11:10:00Z",
                "amsDetailMapping": [
                    {"ams": 0, "slotId": 0, "filamentType": "PLA", "targetColor": "00AE42FF", "weight": 50.0},
                ],
            }
            with patch.object(bc, "fetch_cloud_tasks", new=AsyncMock(return_value={"hits": [task_zero]})):
                res2 = await bc.sync_cloud_tasks(conn=conn)
                assert res2["ok"] is True
            u1_after = float((await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sp1,))).fetchone())["weight_used"])
            assert u1_after == pytest.approx(157.0, abs=0.02)  # 107.0 + exact 50.0
        finally:
            await conn.close()

    asyncio.run(_run())


def test_android_js_loss_factor_and_self_calibration_parity():
    """Verify Android's applyFilamentLossFactorMob & computeSelfCalibratedWastePctMob match Python 1:1."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not on PATH")

    html = ANDROID_HTML.read_text(encoding="utf-8")
    m_loss = re.search(r"function applyFilamentLossFactorMob\([^)]*\)\s*\{[\s\S]*?\n    \}", html)
    m_cal = re.search(r"function computeSelfCalibratedWastePctMob\([^)]*\)\s*\{[\s\S]*?\n    \}", html)
    assert m_loss is not None, "applyFilamentLossFactorMob missing in Android index.html"
    assert m_cal is not None, "computeSelfCalibratedWastePctMob missing in Android index.html"
    assert "buildMobCloudAccountingBreakdown(w, resolvedW.pct, resolvedW.source, perPrintOverheadG, !overheadAdded)" in html
    assert "buildMobCloudAccountingBreakdown(grams, resolvedExtW.pct, resolvedExtW.source, perPrintOverheadG, true)" in html

    js_probe = (
        m_loss.group(0)
        + "\n"
        + m_cal.group(0)
        + "\nconsole.log(JSON.stringify({"
        "loss1: applyFilamentLossFactorMob(100, 5, 2, true),"
        "loss2: applyFilamentLossFactorMob(20, 5, 2, false),"
        "loss0: applyFilamentLossFactorMob(50, 0, 0, true),"
        "cal8Zero: computeSelfCalibratedWastePctMob(8.0, 700, 700, 300),"
        "cal8Down: computeSelfCalibratedWastePctMob(8.0, 700, 706, 300),"
        "calCap: computeSelfCalibratedWastePctMob(5.8, 700, 676, 200)"
        "}));\n"
    )
    proc = subprocess.run([node, "-e", js_probe], capture_output=True, text=True, check=True)
    data = json.loads(proc.stdout.strip())
    assert data["loss1"] == apply_filament_loss_factor(100.0, 5.0, 2.0, add_overhead=True)
    assert data["loss2"] == apply_filament_loss_factor(20.0, 5.0, 2.0, add_overhead=False)
    assert data["loss0"] == apply_filament_loss_factor(50.0, 0.0, 0.0, add_overhead=True)
    assert data["cal8Zero"]["new_waste_pct"] == compute_self_calibrated_waste_pct(8.0, 700.0, 700.0, 300.0)["new_waste_pct"]
    assert data["cal8Down"]["new_waste_pct"] == compute_self_calibrated_waste_pct(8.0, 700.0, 706.0, 300.0)["new_waste_pct"]
    assert data["calCap"]["new_waste_pct"] == compute_self_calibrated_waste_pct(5.8, 700.0, 676.0, 200.0)["new_waste_pct"]
