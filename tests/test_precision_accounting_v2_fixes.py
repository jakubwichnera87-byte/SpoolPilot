"""Comprehensive regression tests for Precision Filament Accounting v2 over-deduction & EMA fixes:
1. No double density correction on PLA Matte sliced on Bambu PLA Matte profile (1.31-1.32 g/cm³) or in Cloud mode (no G-code metadata)
2. No double-counting of Dynamic startup overhead + M983 + static Per-print overhead, and no AMS swap waste double-count when slicer already includes flush/tower
3. Unclamped theoretical_remaining_g for EMA calibration: spool displaying 0.0 g (-20 g theoretical) weighed at 90 g net drives BOTH global & per-material EMA DOWN toward 0%
4. Clear outlier-guard reporting (±15%) on extreme drift samples
5. Bambu Cloud safe degradation (density=1.0, static overhead only, ams_waste=0, per-material waste %, cancelled=0g) + transparent Debug Breakdown saved in prints.slot_breakdown_json
6. Android standalone Cloud mode UI badges, accounting breakdown rendering, and offline downward EMA calibration
"""
from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend import bambu_cloud, db, main as main_mod
from backend.gcode_analysis import (
    analyze_gcode_in_3mf,
    build_filament_accounting_breakdown,
    compute_density_ratio,
    compute_density_ratio_with_meta,
    compute_self_calibrated_waste_pct,
)
from tests._cdp_browser import AndroidStaticServer, CdpBrowser


def _isolate(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db._DB_INITIALIZED = False


def _make_3mf(
    *,
    filament_density: str = "1.32",
    filament_settings_id: str = '"Bambu PLA Matte @BBL A1M"',
    filament_type: str = "PLA",
    pre_layer1_e_mm: float = 115.0,
    include_m983: bool = False,
    include_flush: bool = False,
    proj_densities: list[str] | None = None,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        g_lines = [
            "; HEADER_BLOCK_START",
            "M83",
            "T0",
        ]
        if pre_layer1_e_mm > 0:
            g_lines.append(f"G1 E{pre_layer1_e_mm:.2f} F300 ; startup prime")
        if include_m983:
            g_lines.append("M983 F1.0 A0.3 ; flow dynamics cal")
        g_lines += [
            "; CHANGE_LAYER",
            "; layer num/total_layer_count: 1/10",
            "G1 X10 Y10 E50.0 F1200",
        ]
        if include_flush:
            g_lines += [
                "; FLUSH_START",
                "G1 E120.0 F400",
                "; FLUSH_END",
                "T1",
                "G1 X20 Y20 E30.0 F1200",
            ]
        g_lines += [
            "; CONFIG_BLOCK_START",
            f"; filament_type = {filament_type}",
            f"; filament_settings_id = {filament_settings_id}",
        ]
        if filament_density:
            g_lines.append(f"; filament_density = {filament_density}")
        g_lines.append("; CONFIG_BLOCK_END")
        zf.writestr("Metadata/plate_1.gcode", "\n".join(g_lines) + "\n")
        if proj_densities is not None:
            zf.writestr("Metadata/project_settings.config", json.dumps({"filament_density": proj_densities}))
    return buf.getvalue()


def test_no_double_density_correction_pla_matte_and_cloud_fallback(tmp_path: Path) -> None:
    """PLA Matte 1000 g sliced on Bambu PLA Matte (1.31-1.32) or Cloud without metadata must get density_factor == 1.0."""
    # 1) Bambu Studio PLA Matte profile (1.32 g/cm³) -> exact 1.0 (no +6.45% inflation!)
    p_matte = tmp_path / "pla_matte_132.gcode.3mf"
    p_matte.write_bytes(_make_3mf(filament_density="1.32", filament_settings_id='"Bambu PLA Matte @BBL A1M"'))
    ga_matte = analyze_gcode_in_3mf(p_matte)
    assert ga_matte is not None
    sl_d, sl_src = ga_matte.resolve_slicer_density(0)
    assert sl_d == 1.32 and sl_src == "gcode_filament_density"
    ratio_132, meta_132 = compute_density_ratio_with_meta(
        None, "PLA", "Matte", slicer_density=sl_d, slicer_density_source=sl_src
    )
    assert ratio_132 == 1.0
    assert meta_132["applied"] is False

    # 2) Bambu PLA Matte at 1.31 g/cm³ (within 0.01 g/cm³ tolerance of 1.32) -> exact 1.0!
    ratio_131, meta_131 = compute_density_ratio_with_meta(
        None, "PLA", "Matte", slicer_density=1.31, slicer_density_source="gcode_filament_density"
    )
    assert ratio_131 == 1.0
    assert meta_131["applied"] is False

    # 3) Missing filament_density in G-code, but filament_settings_id says "Bambu PLA Matte" -> inferred 1.32 -> ratio 1.0!
    p_prof = tmp_path / "pla_matte_profile_only.gcode.3mf"
    p_prof.write_bytes(_make_3mf(filament_density="", filament_settings_id='"Bambu PLA Matte @BBL A1M"'))
    ga_prof = analyze_gcode_in_3mf(p_prof)
    assert ga_prof is not None
    sl_dp, sl_srcp = ga_prof.resolve_slicer_density(0)
    assert sl_dp == 1.32 and sl_srcp == "gcode_profile_name"
    assert compute_density_ratio(None, "PLA", "Matte", sl_dp, "PLA") == 1.0

    # 4) Cloud mode / no slicer metadata (slicer_density=None) -> NEVER blindly assume 1.24 -> ratio == 1.0!
    ratio_cloud, meta_cloud = compute_density_ratio_with_meta(
        None, "PLA", "Matte", slicer_density=None, slicer_material="PLA", slicer_density_source="unavailable"
    )
    assert ratio_cloud == 1.0
    assert meta_cloud["applied"] is False
    assert meta_cloud["slicer_density_g_cm3"] is None

    # 5) Genuine mismatch: PLA Matte (1.32) sliced on Generic PLA (real 1.24 parsed from G-code) -> applies 1.32/1.24!
    p_gen = tmp_path / "generic_pla_124.gcode.3mf"
    p_gen.write_bytes(_make_3mf(filament_density="1.24", filament_settings_id='"Generic PLA @BBL A1M"'))
    ga_gen = analyze_gcode_in_3mf(p_gen)
    assert ga_gen is not None
    sl_dg, sl_srcg = ga_gen.resolve_slicer_density(0)
    assert sl_dg == 1.24 and sl_srcg == "gcode_filament_density"
    ratio_mismatch, meta_mismatch = compute_density_ratio_with_meta(
        None, "PLA", "Matte", slicer_density=sl_dg, slicer_density_source=sl_srcg
    )
    assert abs(ratio_mismatch - (1.32 / 1.24)) < 0.001
    assert meta_mismatch["applied"] is True


def test_no_overhead_double_counting_and_transparent_breakdown(tmp_path: Path) -> None:
    """Dynamic startup overhead replaces flat overhead; static fallback never sums 1.5 + 0.95 = 2.45 g."""
    # 1) Dynamic pre-layer-1 + M983 replaces static 1.5 g (NOT pre_g + 0.95 + 1.5!)
    p_dyn = tmp_path / "dyn.gcode.3mf"
    p_dyn.write_bytes(_make_3mf(pre_layer1_e_mm=115.0, include_m983=True))
    ga_dyn = analyze_gcode_in_3mf(p_dyn)
    assert ga_dyn is not None
    ov_dyn, meta_dyn = ga_dyn.compute_dynamic_startup_overhead_g(
        fallback_overhead_g=1.5, m983_extra_g=0.95, density_g_cm3=1.32
    )
    assert meta_dyn["source"] == "gcode_dynamic"
    # 115 mm * pi * 0.875^2 / 1000 * 1.32 = ~0.365 g + 0.95 g = ~1.31 g (strictly < 1.5 + 0.95!)
    assert 1.20 <= ov_dyn <= 1.45

    # 2) Static fallback (no pre-layer-1 extrusion) even with saw_flow_cali=True must return 1.5 g ONLY (never 2.45 g!)
    p_min = tmp_path / "no_pre.gcode.3mf"
    p_min.write_bytes(_make_3mf(pre_layer1_e_mm=0.0, include_m983=True))
    ga_min = analyze_gcode_in_3mf(p_min)
    assert ga_min is not None
    ov_fb, meta_fb = ga_min.compute_dynamic_startup_overhead_g(
        fallback_overhead_g=1.5, m983_extra_g=0.95, saw_flow_cali=True
    )
    assert meta_fb["source"] == "static_fallback"
    assert ov_fb == 1.5
    assert meta_fb["flow_cali_g"] == 0.0

    # 3) Transparent accounting breakdown sums cleanly to total_deducted_g
    tot_g, bd = build_filament_accounting_breakdown(
        100.0,
        waste_multiplier_pct=2.0,
        waste_source="PLA MATTE",
        startup_overhead_g=1.31,
        add_overhead=True,
        overhead_source="gcode_dynamic",
        density_ratio=1.0,
        density_meta={"slicer_density_g_cm3": 1.32, "spool_density_g_cm3": 1.32, "density_source": "gcode_filament_density_matched"},
        ams_changes_count=10,
        ams_change_waste_g=0.0,
        ams_waste_skipped_reason="slicer_already_includes_flush",
    )
    assert bd["base_slicer_g"] == 100.0
    assert bd["density_factor"] == 1.0
    assert bd["startup_overhead_g"] == 1.31
    assert bd["ams_waste_g"] == 0.0
    assert bd["waste_factor_g"] == 2.0
    assert bd["total_deducted_g"] == 103.31
    assert tot_g == 103.31


def test_ema_downward_calibration_from_zero_display_and_90g_physical_surplus(tmp_path: Path, monkeypatch) -> None:
    """Exact production scenario:
    - Spool #4 Bambu Lab PLA Matte Ash Gray (1000 g label), over-deducted to weight_used = 1020 g
      (UI shows Remaining: 0.0 g, theoretical_remaining_g = -20.0 g)
    - Waste factor = 3.2% (global + PLA MATTE)
    - User weighs spool -> physical 90.0 g net remaining (340 g gross - 250 g core)
    - BOTH global waste_multiplier_pct AND per-material PLA MATTE must calibrate DOWNWARD (3.20% -> 2.24%)!
    """
    _isolate(tmp_path, monkeypatch)

    with TestClient(main_mod.app) as client:
        # Configure initial 3.2% waste factor + PLA MATTE per-material factor at 3.2%
        r_set = client.patch(
            "/api/settings",
            json={
                "waste_multiplier_pct": 3.2,
                "auto_calibrate_waste_factor": True,
                "per_material_calibration": True,
            },
        )
        assert r_set.status_code == 200

        async def _seed_mat_and_spool() -> int:
            conn = await db.get_db()
            try:
                await db.set_setting(
                    conn,
                    "material_waste_factors_json",
                    json.dumps({"PLA MATTE": {"waste_pct": 3.2, "samples": 1, "last_drift_g": 60.7, "updated_at": "2026-12-14 00:00:00"}}),
                )
                cur = await conn.execute(
                    """
                    INSERT INTO spools (
                        brand, material, subtype, color_name, rgba,
                        label_weight, core_weight, weight_used, grams_used_since_last_weigh
                    ) VALUES ('Bambu Lab', 'PLA', 'Matte', 'Ash Gray', '9B9EA0FF', 1000.0, 250.0, 1020.0, 1020.0)
                    """
                )
                await conn.commit()
                return int(cur.lastrowid)
            finally:
                await conn.close()

        spool_id = asyncio.run(_seed_mat_and_spool())

        # Before weigh-in: UI remaining_g is clamped to 0.0, theoretical_remaining_g preserves unclamped -20.0!
        dash_before = client.get("/api/dashboard").json()
        sp_before = next(s for s in dash_before["spools"] if s["id"] == spool_id)
        assert sp_before["remaining_g"] == 0.0
        assert sp_before["theoretical_remaining_g"] == -20.0

        # User weighs spool physically: 340 g gross - 250 g core = 90.0 g net remaining!
        r_weigh = client.post(
            f"/api/spools/{spool_id}/weigh",
            json={"gross_weight_g": 340.0, "core_weight_g": 250.0},
        )
        assert r_weigh.status_code == 200
        body = r_weigh.json()
        assert body["remaining_g"] == 90.0
        assert body["theoretical_remaining_g"] == 90.0

        # Global EMA must calibrate DOWNWARD using TRUE unclamped drift (-20 - 90 = -110.0 g)!
        wc = body["waste_calibration"]
        assert wc["updated"] is True
        assert wc["drift_g"] == -110.0
        assert wc["old_waste_pct"] == 3.2
        assert wc["new_waste_pct"] == 2.24  # 0.70 * 3.2 + 0.30 * 0.0

        # Per-material PLA MATTE EMA must ALSO calibrate DOWNWARD (was previously broken by exp_rem < 0 rejection!)
        mwc = body["material_waste_calibration"]
        assert mwc["updated"] is True
        assert mwc["material_key"] == "PLA MATTE"
        assert mwc["drift_g"] == -110.0
        assert mwc["old_waste_pct"] == 3.2
        assert mwc["new_waste_pct"] == 2.24

        # Verify outlier guard (>15%) cleanly reports reason="outlier" and outlier_limit_pct=15.0
        out_res = compute_self_calibrated_waste_pct(
            3.2,
            expected_remaining_g=-40.0,
            measured_remaining_g=160.0,
            grams_used_since_last_weigh=1000.0,  # drift = -200 g = -20% (>15% outlier guard)
        )
        assert out_res["updated"] is False
        assert out_res["reason"] == "outlier"
        assert out_res["drift_g"] == -200.0
        assert out_res["outlier_limit_pct"] == 15.0


def test_cloud_sync_safe_degradation_breakdown_and_cancelled_zero(tmp_path: Path, monkeypatch) -> None:
    """Cloud mode must NOT apply 1.32/1.24 density, must NOT add M983/AMS extra, must honor per-material %,
    must save transparent accounting breakdown, and must deduct 0g for cancelled tasks."""
    _isolate(tmp_path, monkeypatch)

    async def _run() -> None:
        await db.init_db()
        conn = await db.get_db()
        try:
            c_pr = await conn.execute(
                "INSERT INTO printers (name, model, serial_number, ams_type, ams_count, is_active) "
                "VALUES ('Bambu Lab A1 Mini', 'A1 Mini', '0309CA451000555', 'ams_lite', 1, 1)"
            )
            pid = int(c_pr.lastrowid)
            await db.set_setting(conn, "bambu_cloud_token", "mock_tok")
            await db.set_setting(conn, "bambu_cloud_uid", "u_555")
            await db.set_setting(conn, "cloud_baseline_task_id", "800")
            await db.set_setting(conn, "cloud_sync_enabled", "true")
            await db.set_setting(conn, "waste_multiplier_pct", "3.2")
            await db.set_setting(conn, "per_print_overhead_g", "1.5")
            await db.set_setting(conn, "use_density_correction", "true")
            await db.set_setting(conn, "dynamic_gcode_overhead", "true")
            await db.set_setting(conn, "m983_flow_cal_overhead_g", "0.95")
            await db.set_setting(conn, "ams_change_waste_g", "0.10")
            await db.set_setting(conn, "per_material_calibration", "true")
            await db.set_setting(
                conn,
                "material_waste_factors_json",
                json.dumps({"PLA MATTE": {"waste_pct": 1.0, "samples": 2, "last_drift_g": -5.0}}),
            )
            c_sp = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Matte', 'Ash Gray', '9B9EA0FF', 1000.0, 0.0)"
            )
            sid = int(c_sp.lastrowid)
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)",
                (pid, sid),
            )
            await conn.commit()
        finally:
            await conn.close()

        mock_tasks = [
            {
                "id": 801,
                "deviceId": "0309CA451000555",
                "status": 2,  # Completed
                "designTitle": "PLA_Matte_Box",
                "weight": 100.0,
                "costTime": 3600,
                "amsDetailMapping": [{"ams": 0, "amsId": 0, "slotId": 0, "weight": 100.0, "targetFilamentType": "PLA"}],
            },
            {
                "id": 802,
                "deviceId": "0309CA451000555",
                "status": 3,  # Cancelled / Failed -> MUST deduct 0.0 g (never 100%!)
                "designTitle": "Cancelled_Print",
                "weight": 150.0,
                "costTime": 600,
                "amsDetailMapping": [{"ams": 0, "amsId": 0, "slotId": 0, "weight": 150.0, "targetFilamentType": "PLA"}],
            },
        ]
        monkeypatch.setattr(
            bambu_cloud,
            "fetch_cloud_tasks",
            AsyncMock(return_value={"hits": mock_tasks, "total": len(mock_tasks)}),
        )
        res = await bambu_cloud.sync_cloud_tasks()
        assert res["imported"] == 2

        conn = await db.get_db()
        try:
            sp = await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sid,))).fetchone()
            p801 = await (await conn.execute("SELECT filament_grams, slot_breakdown_json FROM prints WHERE cloud_task_id = '801'")).fetchone()
            p802 = await (await conn.execute("SELECT filament_grams, grams_deducted FROM prints WHERE cloud_task_id = '802'")).fetchone()
            # 100.0 * 1.0 (NO 1.32/1.24!) * 1.01 (PLA MATTE 1.0%!) + 1.5 (NO M983 0.95!) + 0.0 (NO AMS extra!) = 102.50 g!
            assert abs(float(sp["weight_used"]) - 102.50) < 0.02
            assert abs(float(p801["filament_grams"]) - 102.50) < 0.02
            # Cancelled task deducted 0.0 g!
            assert float(p802["filament_grams"]) == 0.0
            assert int(p802["grams_deducted"]) == 0
            # Transparent debug breakdown saved!
            bd = json.loads(p801["slot_breakdown_json"])
            ac = bd[0]["accounting"]
            assert ac["base_slicer_g"] == 100.0
            assert ac["density_factor"] == 1.0
            assert ac["density_source"] == "skipped_cloud_no_gcode_meta"
            assert ac["startup_overhead_g"] == 1.5
            assert ac["ams_waste_g"] == 0.0
            assert ac["waste_pct"] == 1.0
            assert ac["waste_source"] == "PLA MATTE"
            assert ac["waste_factor_g"] == 1.0
            assert ac["total_deducted_g"] == 102.5
        finally:
            await conn.close()

    asyncio.run(_run())


def test_android_cloud_mode_badges_breakdown_and_downward_ema() -> None:
    """Verify Android standalone Cloud mode:
    1) Shows Cloud-inactive badges on PC-only v2 options and Active on Per-material EMA
    2) Deducts Cloud print using per-material waste %, density=1.0, transparent accounting breakdown, unclamped theoretical_remaining_g
    3) Offline weigh-in on a 0.0 g UI (-20 g theoretical) PLA Matte spool with 90 g actual drives BOTH global & PLA MATTE EMA DOWN!
    """
    with AndroidStaticServer() as and_srv, CdpBrowser() as browser:
        page = browser.new_page(width=390, height=844, mobile=True)
        page.goto(and_srv.index_url, settle_ms=450)
        page.wait_for("typeof refreshMobPrecisionModeBadges === 'function' && typeof computeSelfCalibratedWastePctMob === 'function'")
        page.clear_errors()

        out = page.eval(
            """(async () => {
              store.lan_base_url = "";
              store.tailscale_url = "";
              store.settings = Object.assign({}, store.settings || {}, {
                language: "en",
                waste_multiplier_pct: 3.2,
                per_print_overhead_g: 1.5,
                auto_calibrate_waste_factor: true,
                per_material_calibration: true,
                material_waste_factors: { "PLA MATTE": { waste_pct: 3.2, samples: 1, last_drift_g: 60.7 } },
              });
              store.cloud = { token: "mock-tok", region: "global", baseline_task_id: "900" };
              store.printer = {
                id: 1, name: "Bambu Lab A1 Mini", model: "A1 Mini",
                serial_number: "0309CA451000888", ams_type: "ams_lite", ams_count: 1
              };
              store.spools = [{
                id: 4, brand: "Bambu Lab", material: "PLA", subtype: "Matte",
                color_name: "Ash Gray", color_hex: "#9B9EA0", hex: "#9B9EA0",
                label_weight: 1000, core_weight: 250, weight_used: 920,
                remaining_g: 80, theoretical_remaining_g: 80,
                grams_used_since_last_weigh: 920, archived: 0
              }];
              store.slots = [{ ams_id: 0, slot_id: 0, spool_id: 4, slot_label: "Slot A1" }];

              // 1) Check Cloud-only mode status badges
              refreshMobPrecisionModeBadges();
              const bannerTxt = document.getElementById("mob-prec-mode-banner")?.textContent || "";
              const dynBadge = document.getElementById("mob-v2-badge-dyn")?.textContent || "";
              const densBadge = document.getElementById("mob-v2-badge-dens")?.textContent || "";
              const pmatBadge = document.getElementById("mob-v2-badge-pmat")?.textContent || "";

              // 2) Finished Cloud print pushes spool past 1000 g (920 + 104.7 = 1024.7 g -> UI 0.0 g, theoretical -24.7 g!)
              window.httpAsync = async (method, url) => {
                if (String(url).includes("/v1/user-service/my/tasks")) {
                  return {
                    ok: true,
                    status: 200,
                    body: JSON.stringify({
                      hits: [{
                        id: 901,
                        deviceId: "0309CA451000888",
                        status: 2,
                        designTitle: "Matte_Test_Print",
                        weight: 100.0,
                        costTime: 1800,
                        amsDetailMapping: [{ ams: 0, amsId: 0, slotId: 0, weight: 100.0, targetFilamentType: "PLA" }]
                      }]
                    })
                  };
                }
                return { ok: false, status: 0, error: "PC offline" };
              };
              await syncBambuCloudNow(false, false);
              const spAfterPrint = store.spools.find(s => s.id === 4);
              const printRec = (store.prints || []).find(p => String(p.cloud_task_id) === "901");
              const acct = printRec?.slot_breakdown?.[0]?.accounting || null;

              // 3) Offline EMA weigh-in at 90 g net remaining when UI shows 0.0 g (theoretical -24.7 g)
              const wc = computeSelfCalibratedWastePctMob(
                store.settings.waste_multiplier_pct,
                spAfterPrint.label_weight - spAfterPrint.weight_used,
                90.0,
                spAfterPrint.grams_used_since_last_weigh
              );
              const mwc = updateMaterialWasteFactorsMob(
                "PLA", "Matte",
                spAfterPrint.label_weight - spAfterPrint.weight_used,
                90.0,
                spAfterPrint.grams_used_since_last_weigh
              );

              return {
                bannerTxt, dynBadge, densBadge, pmatBadge,
                weight_used: spAfterPrint.weight_used,
                remaining_g: spAfterPrint.remaining_g,
                theoretical_remaining_g: spAfterPrint.theoretical_remaining_g,
                acct, wc, mwc,
              };
            })()"""
        )

        # 1) Cloud-mode badges
        assert "cloud" in out["bannerTxt"].lower()
        assert "inactive" in out["dynBadge"].lower()
        assert "inactive" in out["densBadge"].lower()
        assert "active" in out["pmatBadge"].lower()

        # 2) Cloud deduction math (100 * 1.0 * 1.032 + 1.5 = 104.70 g -> weight_used=1024.7, remaining=0.0, theoretical=-24.7!)
        assert out["acct"] is not None
        assert out["acct"]["base_slicer_g"] == 100.0
        assert out["acct"]["density_factor"] == 1.0
        assert out["acct"]["startup_overhead_g"] == 1.5
        assert out["acct"]["ams_waste_g"] == 0.0
        assert out["acct"]["waste_factor_g"] == 3.2
        assert out["acct"]["total_deducted_g"] == 104.7
        assert abs(out["weight_used"] - 1024.7) < 0.05
        assert out["remaining_g"] == 0.0
        assert abs(out["theoretical_remaining_g"] - (-24.7)) < 0.1

        # 3) Downward EMA calibration from 0.0 g UI (-24.7 g theoretical) when physically 90 g remains!
        assert out["wc"]["updated"] is True
        assert out["wc"]["drift_g"] == -114.7
        assert out["wc"]["new_waste_pct"] == 2.24
        assert out["mwc"]["updated"] is True
        assert out["mwc"]["material_key"] == "PLA MATTE"
        assert out["mwc"]["new_waste_pct"] == 2.24

        page.assert_clean()


def test_accounting_repair_preview_apply_and_idempotency(tmp_path: Path, monkeypatch) -> None:
    """Verify Before/After repair preview, apply, spool/print/log/EMA recovery, and 100% idempotency."""
    _isolate(tmp_path, monkeypatch)

    with TestClient(main_mod.app) as client:
        async def _seed_overdeducted() -> int:
            conn = await db.get_db()
            try:
                await db.set_setting(conn, "waste_multiplier_pct", "3.20")
                await db.set_setting(conn, "per_print_overhead_g", "1.5")
                await db.set_setting(conn, "waste_calibration_samples", "1")
                await db.set_setting(conn, "waste_last_drift_g", "60.7")
                await db.set_setting(
                    conn,
                    "material_waste_factors_json",
                    json.dumps({"PLA MATTE": {"waste_pct": 3.2, "samples": 1, "last_drift_g": 60.7}}),
                )
                c_sp = await conn.execute(
                    """
                    INSERT INTO spools (
                        brand, material, subtype, color_name, rgba,
                        label_weight, core_weight, weight_used, grams_used_since_last_weigh
                    ) VALUES ('Bambu Lab', 'PLA', 'Matte', 'Ash Gray', '9B9EA0FF', 1000.0, 250.0, 1020.0, 1020.0)
                    """
                )
                sid = int(c_sp.lastrowid)

                # Print 1: old LAN 3MF print with blind 1.0645 density, 3.2% waste, 2.45g static_fallback overhead, and 1.2g AMS flush double-count
                bd1 = [{
                    "ams_id": 0, "slot_id": 0, "slot_label": "Slot A1",
                    "grams": 662.78, "filament_type": "PLA", "color": "#9B9EA0",
                    "spool_id": sid, "spool_name": "Bambu Lab PLA Matte Ash Gray", "cost_pln": 40.0,
                    "accounting": {
                        "raw_g": 600.0, "density_ratio": 1.0645, "waste_pct": 3.2,
                        "waste_source": "PLA MATTE", "overhead_g": 2.45,
                        "overhead_source": "static_fallback", "ams_swaps": 12, "ams_swap_waste_g": 1.2,
                    },
                }]
                c_p1 = await conn.execute(
                    """
                    INSERT INTO prints (title, source, status, filament_grams, planned_grams, purge_grams, grams_deducted, slot_breakdown_json)
                    VALUES ('Big_Matte_Print_1', 'lan', 'completed', 662.78, 600.0, 8.0, 1, ?)
                    """,
                    (json.dumps(bd1),),
                )
                await conn.execute(
                    "INSERT INTO spool_usage_logs (spool_id, print_id, print_title, grams_used, cost_pln, status, source) VALUES (?, ?, 'Big_Matte_Print_1', 662.78, 40.0, 'completed', 'lan')",
                    (sid, int(c_p1.lastrowid)),
                )

                # Print 2: older Cloud print without `accounting` dict, with `planned_grams=320.0` over-deducted to 357.22g
                bd2 = [{
                    "ams_id": 0, "slot_id": 0, "slot_label": "Slot A1",
                    "grams": 357.22, "planned_grams": 320.0, "filament_type": "PLA", "color": "#9B9EA0",
                    "spool_id": sid, "spool_name": "Bambu Lab PLA Matte Ash Gray", "cost_pln": 21.4,
                }]
                c_p2 = await conn.execute(
                    """
                    INSERT INTO prints (title, source, status, filament_grams, planned_grams, purge_grams, grams_deducted, slot_breakdown_json)
                    VALUES ('Cloud_Matte_Print_2', 'cloud', 'completed', 357.22, 320.0, 0.0, 1, ?)
                    """,
                    (json.dumps(bd2),),
                )
                await conn.execute(
                    "INSERT INTO spool_usage_logs (spool_id, print_id, print_title, grams_used, cost_pln, status, source) VALUES (?, ?, 'Cloud_Matte_Print_2', 357.22, 21.4, 'completed', 'cloud')",
                    (sid, int(c_p2.lastrowid)),
                )
                await conn.commit()
                return sid
            finally:
                await conn.close()

        sid = asyncio.run(_seed_overdeducted())

        # 1) Preview must be read-only and report exact Before -> After
        r_prev = client.get("/api/accounting/repair-preview?target_waste_pct=2.0&reset_ema=true")
        assert r_prev.status_code == 200
        prev = r_prev.json()
        assert prev["affected_spools_count"] == 1
        assert prev["affected_prints_count"] == 2
        assert prev["ema_needs_reset"] is True
        assert prev["ema_before"]["waste_multiplier_pct"] == 3.2
        assert prev["ema_after"]["waste_multiplier_pct"] == 2.0
        sp_p = prev["affected_spools"][0]
        assert sp_p["spool_id"] == sid
        assert sp_p["before_remaining_g"] == 0.0
        assert sp_p["before_theoretical_remaining_g"] == -20.0
        # Clean Print 1: 600 * 1.0 * 1.02 + 1.5 = 613.50 (saved 49.28 g)
        # Clean Print 2: 320 * 1.0 * 1.02 + 1.5 = 327.90 (saved 29.32 g)
        # Total recovered = 78.60 g -> after_weight_used = 941.40 g -> after_remaining = 58.6 g!
        assert abs(sp_p["recovered_g"] - 78.60) < 0.05
        assert abs(sp_p["after_weight_used_g"] - 941.40) < 0.05
        assert abs(sp_p["after_remaining_g"] - 58.6) < 0.1
        assert sp_p["density_saved_g"] > 38.0
        assert abs(sp_p["overhead_saved_g"] - 0.95) < 0.05
        assert abs(sp_p["ams_saved_g"] - 1.20) < 0.05

        # Verify preview did NOT mutate DB yet
        dash_pre = client.get("/api/dashboard").json()
        assert next(s for s in dash_pre["spools"] if s["id"] == sid)["remaining_g"] == 0.0
        assert dash_pre["settings"]["waste_multiplier_pct"] == 3.2

        # 2) Apply repair
        r_app = client.post("/api/accounting/repair-apply", json={"target_waste_pct": 2.0, "reset_ema": True})
        assert r_app.status_code == 200
        app_res = r_app.json()
        assert app_res["applied"] is True
        assert abs(app_res["total_recovered_g"] - 78.60) < 0.05

        dash_post = client.get("/api/dashboard").json()
        sp_post = next(s for s in dash_post["spools"] if s["id"] == sid)
        assert abs(sp_post["remaining_g"] - 58.6) < 0.1
        assert abs(sp_post["weight_used"] - 941.40) < 0.05
        assert dash_post["settings"]["waste_multiplier_pct"] == 2.0
        assert dash_post["settings"]["waste_calibration_samples"] == 0
        assert dash_post["settings"]["material_waste_factors"] == {}

        # 3) Idempotency: running preview & apply a second time changes NOTHING!
        r_prev2 = client.get("/api/accounting/repair-preview?target_waste_pct=2.0&reset_ema=true")
        assert r_prev2.json()["affected_spools_count"] == 0
        assert r_prev2.json()["total_recovered_g"] == 0.0
        assert r_prev2.json()["ema_needs_reset"] is False
        r_app2 = client.post("/api/accounting/repair-apply", json={"target_waste_pct": 2.0, "reset_ema": True})
        assert r_app2.json()["applied"] is False


def test_android_repair_before_after_ui_and_offline_sync() -> None:
    """Verify Android standalone Before/After repair preview, local apply, pending_ops queueing, and idempotency."""
    with AndroidStaticServer() as and_srv, CdpBrowser() as browser:
        page = browser.new_page(width=390, height=844, mobile=True)
        page.goto(and_srv.index_url, settle_ms=450)
        page.wait_for("typeof previewMobAccountingRepair === 'function' && typeof applyMobAccountingRepair === 'function'")
        page.clear_errors()

        out = page.eval(
            """(async () => {
              store.lan_base_url = "";
              store.tailscale_url = "";
              store.pending_ops = [];
              store.settings = Object.assign({}, store.settings || {}, {
                language: "pl",
                waste_multiplier_pct: 3.2,
                per_print_overhead_g: 1.5,
                waste_calibration_samples: 1,
                waste_last_drift_g: 60.7,
                material_waste_factors: { "PLA MATTE": { waste_pct: 3.2, samples: 1, last_drift_g: 60.7 } },
              });
              store.spools = [{
                id: 4, brand: "Bambu Lab", material: "PLA", subtype: "Matte",
                color_name: "Ash Gray", hex: "#9B9EA0",
                label_weight: 1000, core_weight: 250, weight_used: 1020.0,
                remaining_g: 0.0, theoretical_remaining_g: -20.0,
                grams_used_since_last_weigh: 1020.0, archived: false
              }];
              store.prints = [{
                id: 101, title: "Overdeducted_Matte", source: "lan", status: "completed",
                filament_grams: 662.78, planned_grams: 600.0, purge_grams: 8.0, grams_deducted: 1,
                slot_breakdown: [{
                  ams_id: 0, slot_id: 0, slot_label: "Slot A1",
                  grams: 662.78, spool_id: 4, filament_type: "PLA", color: "#9B9EA0",
                  accounting: {
                    raw_g: 600.0, density_ratio: 1.0645, waste_pct: 3.2,
                    overhead_g: 2.45, overhead_source: "static_fallback",
                    ams_swaps: 12, ams_swap_waste_g: 1.2
                  }
                }]
              }];

              await previewMobAccountingRepair(2.0, true);
              const boxHtml = document.getElementById("mob-repair-acct-box")?.innerHTML || "";
              await applyMobAccountingRepair();
              const spAfter = store.spools.find(s => s.id === 4);
              const opQueued = (store.pending_ops || []).find(o => o.kind === "repair_accounting");
              const secondPrev = computeLocalMobAccountingRepairPreview(2.0, true);

              return {
                boxHtml,
                after_used: spAfter.weight_used,
                after_rem: spAfter.remaining_g,
                after_waste: store.settings.waste_multiplier_pct,
                after_samples: store.settings.waste_calibration_samples,
                after_mat_keys: Object.keys(store.settings.material_waste_factors || {}),
                opQueued,
                secondCount: secondPrev.affected_spools_count,
                secondEmaReset: secondPrev.ema_needs_reset,
              };
            })()"""
        )

        assert "Przed:" in out["boxHtml"] and "Po:" in out["boxHtml"]
        assert "+49.3 g" in out["boxHtml"]
        assert abs(out["after_used"] - 970.72) < 0.05
        assert abs(out["after_rem"] - 29.3) < 0.1
        assert out["after_waste"] == 2.0
        assert out["after_samples"] == 0
        assert out["after_mat_keys"] == []
        assert out["opQueued"] is not None
        assert out["opQueued"]["target_waste_pct"] == 2.0
        assert out["opQueued"]["reset_ema"] is True
        assert out["secondCount"] == 0
        assert out["secondEmaReset"] is False

        page.assert_clean()


def test_bambu_hex_color_resolution_and_rfid_sync_ops_zero_duplicates(tmp_path: Path, monkeypatch) -> None:
    """Verify PC backend resolves #HEX Bambu names and guarantees zero duplicates across all RFID sync-ops races."""
    _isolate(tmp_path, monkeypatch)

    with TestClient(main_mod.app) as client:
        # 1) POST /api/spools with raw #HEX on Bambu Lab auto-resolves official Bambu color name
        r1 = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "#9B9EA0",
                "color_hex": "#9B9EA0",
                "label_weight": 1000.0,
                "remaining_grams": 1000.0,
                "tray_uuid": "RFIDEXIST11112222",
                "tag_uid": "RFIDEXIST11112222",
                "is_rfid": True,
            },
        )
        assert r1.status_code == 200
        sp1 = r1.json()
        assert sp1["color_name"] == "Ash Gray"
        sp1_id = int(sp1["id"])

        # 2) Duplicate POST /api/spools with same active RFID reuses sp1 (0 duplicates)
        r1_dup = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "#9B9EA0",
                "color_hex": "#9B9EA0",
                "tray_uuid": "RFIDEXIST11112222",
                "is_rfid": True,
            },
        )
        assert r1_dup.status_code == 200
        assert int(r1_dup.json()["id"]) == sp1_id

        # Seed: (a) an unlinked manual Bambu spool with legacy #HEX name, (b) an archived RFID spool, (c) a #HEX spool for repair healing
        async def _seed_extra():
            conn = await db.get_db()
            try:
                c_man = await conn.execute(
                    """
                    INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, is_rfid)
                    VALUES ('Bambu Lab', 'PLA', 'Basic', '#00AE42', '00AE42FF', 1000.0, 250.0, 120.0, 0)
                    """
                )
                man_id = int(c_man.lastrowid)
                c_arch = await conn.execute(
                    """
                    INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, tray_uuid, tag_uid, is_rfid, archived)
                    VALUES ('Bambu Lab', 'PLA', 'Matte', 'Charcoal', '000000FF', 1000.0, 250.0, 1000.0, 'RFIDARCHIVED9999', 'RFIDARCHIVED9999', 1, 1)
                    """
                )
                arch_id = int(c_arch.lastrowid)
                c_hex = await conn.execute(
                    """
                    INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, is_rfid)
                    VALUES ('Bambu Lab', 'PLA', 'Matte', '#DE4343', 'DE4343FF', 1000.0, 250.0, 50.0, 0)
                    """
                )
                hex_id = int(c_hex.lastrowid)
                await conn.commit()
                return man_id, arch_id, hex_id
            finally:
                await conn.close()

        man_id, arch_id, hex_id = asyncio.run(_seed_extra())

        # 3) POST /api/mobile/sync-ops batch testing all 4 mobile->PC races simultaneously:
        #    - temp -10: races with already-created sp1_id (same RFIDEXIST11112222) -> maps to sp1_id, 0 dup
        #    - temp -11: RFID for existing unlinked manual Bambu spool man_id -> links RFID & heals #00AE42 -> Bambu Green, 0 dup
        #    - temp -12: _auto_rfid for archived RFID spool arch_id -> does NOT resurrect or duplicate
        #    - temp -13: genuinely brand-new unknown RFID spool -> creates 1 spool with official Bambu name ("Ice Blue")
        r_sync = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op-race-1",
                        "kind": "spool_create",
                        "spool_id": -10,
                        "client_temp_id": -10,
                        "client_uuid": "rfid-rfidexist11112222",
                        "spool_data": {
                            "brand": "Bambu Lab", "material": "PLA", "subtype": "Matte",
                            "color_name": "Ash Gray", "color_hex": "#9B9EA0",
                            "tray_uuid": "RFIDEXIST11112222", "tag_uid": "RFIDEXIST11112222",
                            "is_rfid": True, "_auto_rfid": True,
                        },
                    },
                    {
                        "op_id": "op-manual-link-2",
                        "kind": "spool_create",
                        "spool_id": -11,
                        "client_temp_id": -11,
                        "client_uuid": "rfid-rfidgreen123456",
                        "spool_data": {
                            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
                            "color_name": "Bambu Green", "color_hex": "#00AE42",
                            "tray_uuid": "RFIDGREEN123456", "tag_uid": "RFIDGREEN123456",
                            "is_rfid": True, "_auto_rfid": True,
                        },
                    },
                    {
                        "op_id": "op-arch-guard-3",
                        "kind": "spool_create",
                        "spool_id": -12,
                        "client_temp_id": -12,
                        "client_uuid": "rfid-rfidarchived9999",
                        "spool_data": {
                            "brand": "Bambu Lab", "material": "PLA", "subtype": "Matte",
                            "color_name": "Charcoal", "color_hex": "#000000",
                            "tray_uuid": "RFIDARCHIVED9999", "tag_uid": "RFIDARCHIVED9999",
                            "is_rfid": True, "_auto_rfid": True,
                        },
                    },
                    {
                        "op_id": "op-brand-new-4",
                        "kind": "spool_create",
                        "spool_id": -13,
                        "client_temp_id": -13,
                        "client_uuid": "rfid-rfidiceblue7788",
                        "spool_data": {
                            "brand": "Bambu Lab", "material": "PLA", "subtype": "Matte",
                            "color_name": "#A3D8E1", "color_hex": "#A3D8E1",
                            "tray_uuid": "RFIDICEBLUE7788", "tag_uid": "RFIDICEBLUE7788",
                            "is_rfid": True, "_auto_rfid": True,
                        },
                    },
                ]
            },
        )
        assert r_sync.status_code == 200
        sres = r_sync.json()
        id_map = {str(k): int(v) for k, v in (sres.get("id_map") or {}).items()}
        assert id_map["-10"] == sp1_id
        assert id_map["-11"] == man_id
        assert id_map["-12"] == arch_id
        new_ice_id = id_map["-13"]
        assert new_ice_id not in (sp1_id, man_id, arch_id)

        dash = client.get("/api/dashboard").json()
        active_spools = dash["spools"]
        # Exact count: sp1 + man_id (linked!) + hex_id + new_ice_id = 4 active spools (archived spool stayed archived!)
        assert len(active_spools) == 4
        by_id = {int(s["id"]): s for s in active_spools}
        assert by_id[man_id]["tray_uuid"] == "RFIDGREEN123456"
        assert by_id[man_id]["is_rfid"] in (True, 1)
        assert by_id[man_id]["color_name"] == "Bambu Green"
        assert by_id[man_id]["weight_used"] == 120.0  # preserved existing usage!
        assert by_id[new_ice_id]["color_name"] == "Ice Blue"
        assert arch_id not in by_id

        # 4) Repair preview & apply heals legacy #DE4343 Bambu spool -> Scarlet Red and is idempotent
        r_p = client.get("/api/accounting/repair-preview?target_waste_pct=2.0&reset_ema=false")
        assert r_p.status_code == 200
        pj = r_p.json()
        hex_fix = next((x for x in pj["affected_spools"] if int(x["spool_id"]) == hex_id), None)
        assert hex_fix is not None
        assert hex_fix["color_before"] == "#DE4343"
        assert hex_fix["color_after"] == "Scarlet Red"

        r_a = client.post("/api/accounting/repair-apply", json={"target_waste_pct": 2.0, "reset_ema": False})
        assert r_a.status_code == 200 and r_a.json()["applied"] is True
        dash2 = client.get("/api/dashboard").json()
        assert next(s for s in dash2["spools"] if int(s["id"]) == hex_id)["color_name"] == "Scarlet Red"
        r_a2 = client.post("/api/accounting/repair-apply", json={"target_waste_pct": 2.0, "reset_ema": False})
        assert r_a2.json()["applied"] is False


def test_android_offline_rfid_auto_add_dedupe_and_bambu_hex_colors() -> None:
    """Headless Chromium CDP test for Android offline Bambu RFID auto-add, dedupe, archived guard, non-RFID guard, and #HEX resolution."""
    with AndroidStaticServer() as and_srv, CdpBrowser() as browser:
        page = browser.new_page(width=390, height=844, mobile=True)
        page.goto(and_srv.index_url, settle_ms=450)
        page.wait_for("typeof onNativeMqttMessage === 'function' && typeof resolveMobBambuRfidColorName === 'function'")
        page.clear_errors()
        res = page.eval(
            """(async () => {
              // Ensure PC is offline
              lastActiveConnMode = "cloud";
              window._pcSyncOnline = false;
              lastPcSyncOkMs = 0;
              store.lan_base_url = "";
              store.remote_base_url = "";
              store.settings = { ...(store.settings || {}), language: "pl", auto_create_rfid_spools: true };
              store.pending_ops = [];
              store.slots = [];
              store.spools = [
                {
                  id: 5, brand: "Bambu Lab", material: "PLA", subtype: "Basic",
                  color_name: "#00AE42", hex: "#00AE42", color_hex: "#00AE42", rgba: "00AE42FF",
                  label_weight: 1000, core_weight: 250, weight_used: 150, remaining_g: 850,
                  tray_uuid: null, tag_uid: null, is_rfid: false, archived: false
                }
              ];
              store.archived_spools = [
                {
                  id: 99, brand: "Bambu Lab", material: "PLA", subtype: "Matte",
                  color_name: "Charcoal", hex: "#1E293B", rgba: "000000FF",
                  tray_uuid: "RFIDARCHIVED9999", tag_uid: "RFIDARCHIVED9999", is_rfid: true, archived: true
                }
              ];

              const mqttPayload = JSON.stringify({
                print: {
                  gcode_state: "IDLE",
                  ams: {
                    ams: [{
                      id: "0",
                      tray_exist_bits: "F",
                      tray: [
                        // Slot A1: Brand-new unknown Bambu RFID PLA Matte Ash Gray (GFA01, #9B9EA0)
                        { id: "0", tray_type: "PLA", tray_sub_brands: "PLA Matte", tray_info_idx: "GFA01", tray_color: "9B9EA0FF", tray_weight: "1000", remain: 80, tray_uuid: "RFIDASH11112222" },
                        // Slot A2: 2nd physical Bambu RFID spool of SAME color (#9B9EA0) with DIFFERENT tray_uuid -> must NOT hijack Slot A1!
                        { id: "1", tray_type: "PLA", tray_sub_brands: "PLA Matte", tray_info_idx: "GFA01", tray_color: "9B9EA0FF", tray_weight: "1000", remain: -1, tray_uuid: "RFIDASH33334444" },
                        // Slot A3: Physical Bambu RFID matching existing manual spool #5 (#00AE42 -> links & heals to Bambu Green!)
                        { id: "2", tray_type: "PLA", tray_sub_brands: "PLA Basic", tray_info_idx: "GFA00", tray_color: "00AE42FF", tray_weight: "1000", remain: -1, tray_uuid: "RFIDGREEN55556666" },
                        // Slot A4: Archived RFID spool -> MUST NOT resurrect or create duplicate!
                        { id: "3", tray_type: "PLA", tray_sub_brands: "PLA Matte", tray_info_idx: "GFA01", tray_color: "000000FF", tray_weight: "1000", remain: -1, tray_uuid: "RFIDARCHIVED9999" }
                      ]
                    }]
                  },
                  // External spool: unknown non-RFID generic PETG -> MUST NOT auto-create fake spool!
                  vt_tray: { tray_type: "PETG", tray_sub_brands: "Generic PETG", tray_color: "FF5500FF", tray_uuid: "0000000000000000" }
                }
              });

              // Fire the exact same MQTT packet 3 times to verify 100% idempotency (zero duplicates!)
              onNativeMqttMessage(mqttPayload);
              onNativeMqttMessage(mqttPayload);
              onNativeMqttMessage(mqttPayload);

              const ash1 = store.spools.find(s => s.tray_uuid === "RFIDASH11112222");
              const ash2 = store.spools.find(s => s.tray_uuid === "RFIDASH33334444");
              const man5 = store.spools.find(s => Number(s.id) === 5);
              const archHit = store.spools.find(s => s.tray_uuid === "RFIDARCHIVED9999");
              const extHit = store.spools.find(s => String(s.material || "").toUpperCase() === "PETG");
              const slotA1 = store.slots.find(x => Number(x.ams_id) === 0 && Number(x.slot_id) === 0);
              const slotA2 = store.slots.find(x => Number(x.ams_id) === 0 && Number(x.slot_id) === 1);
              const slotA3 = store.slots.find(x => Number(x.ams_id) === 0 && Number(x.slot_id) === 2);
              const slotA4 = store.slots.find(x => Number(x.ams_id) === 0 && Number(x.slot_id) === 3);

              // Also test canonical Bambu color resolver directly (mirrors Cloud import without colorName)
              const resolvedScarlet = resolveMobBambuRfidColorName("#DE4343", "PLA", "Matte", "");
              const resolvedCharcoal = resolveMobBambuRfidColorName("#000000", "PLA", "Matte", "GFA01");
              const resolvedJade = resolveMobBambuRfidColorName("#FFFFFF", "PLA", "Basic", "GFA00");
              const resolvedRedPetg = resolveMobBambuRfidColorName("#BC0900", "PETG", "HF", "GFG02");

              return {
                totalSpools: store.spools.length,
                createOps: store.pending_ops.filter(o => o.kind === "spool_create").length,
                updateOps: store.pending_ops.filter(o => o.kind === "spool_update").length,
                ash1,
                ash2,
                man5,
                archHit: Boolean(archHit),
                extHit: Boolean(extHit),
                slotA1Sid: slotA1 ? slotA1.spool_id : null,
                slotA2Sid: slotA2 ? slotA2.spool_id : null,
                slotA3Sid: slotA3 ? slotA3.spool_id : null,
                slotA4Sid: slotA4 ? slotA4.spool_id : null,
                resolvedScarlet,
                resolvedCharcoal,
                resolvedJade,
                resolvedRedPetg,
              };
            })()"""
        )

        # Total active spools: manual #5 (linked!) + ash1 + ash2 = 3 (zero duplicates, zero archived resurrection, zero fake generic PETG!)
        assert res["totalSpools"] == 3
        assert res["createOps"] == 2
        assert res["updateOps"] == 1
        assert res["ash1"]["color_name"] == "Ash Gray"
        assert res["ash1"]["material"] == "PLA"
        assert res["ash1"]["subtype"] == "Matte"
        assert abs(res["ash1"]["weight_used"] - 200.0) < 0.2  # remain=80% -> 200g used
        assert res["ash2"]["color_name"] == "Ash Gray"
        assert res["ash2"]["weight_used"] == 0.0  # remain=-1 -> 0g used (fresh AMS Lite roll!)
        assert res["ash1"]["id"] != res["ash2"]["id"]
        assert res["man5"]["tray_uuid"] == "RFIDGREEN55556666"
        assert res["man5"]["is_rfid"] is True
        assert res["man5"]["color_name"] == "Bambu Green"  # healed from #00AE42!
        assert res["man5"]["weight_used"] == 150
        assert res["archHit"] is False
        assert res["extHit"] is False
        assert res["slotA1Sid"] == res["ash1"]["id"]
        assert res["slotA2Sid"] == res["ash2"]["id"]
        assert res["slotA3Sid"] == 5
        assert res["slotA4Sid"] is None
        assert res["resolvedScarlet"] == "Scarlet Red"
        assert res["resolvedCharcoal"] == "Charcoal"
        assert res["resolvedJade"] == "Jade White"
        assert res["resolvedRedPetg"] == "Red"

        page.assert_clean()


def test_android_paired_full_navigation_more_settings_spools_stats_zero_errors() -> None:
    """Regression guard: paired Android (with lan_base_url + remote_base_url + NativeBridge) must boot and open More, Settings, Spools, Stats, History, G-code & MQTT with zero JS errors in EN and PL."""
    with AndroidStaticServer() as and_srv, CdpBrowser() as browser:
        for lang in ("en", "pl"):
            page = browser.new_page(width=390, height=844, mobile=True)
            page.add_init_script(
                f"""
                window.NativeBridge = {{
                  getAppVersion: () => "9.5.8",
                  loadState: () => JSON.stringify({{
                    lan_base_url: "http://192.168.1.50:8090",
                    remote_base_url: "http://100.64.0.1:8090",
                    settings: {{
                      language: "{lang}",
                      ui_experience_mode: "clean",
                      waste_multiplier_pct: 3.2,
                      per_print_overhead_g: 1.5,
                      waste_calibration_samples: 1,
                      waste_last_drift_g: 60.7,
                      material_waste_factors: {{ "PLA MATTE": {{ waste_pct: 3.2, samples: 1, last_drift_g: 60.7 }} }}
                    }},
                    spools: [
                      {{ id: 4, brand: "Bambu Lab", material: "PLA", subtype: "Matte", color_name: "Ash Gray", hex: "#9B9EA0", label_weight: 1000, core_weight: 250, weight_used: 1020, remaining_g: 0, theoretical_remaining_g: -20, archived: false }},
                      {{ id: 5, brand: "Bambu Lab", material: "PLA", subtype: "Basic", color_name: "#00AE42", hex: "#00AE42", label_weight: 1000, core_weight: 250, weight_used: 200, remaining_g: 800, archived: false }}
                    ],
                    prints: [
                      {{ id: 1, title: "Spinner", source: "cloud", status: "completed", filament_grams: 662.78, grams_deducted: 1, completed_at: "2026-12-14T12:00:00Z", slot_breakdown: [{{ spool_id: 4, grams: 662.78, accounting: {{ raw_g: 600, density_ratio: 1.0645, waste_pct: 3.2, overhead_g: 2.45, overhead_source: "static_fallback", ams_swaps: 12, ams_swap_waste_g: 1.2 }} }}] }}
                    ],
                    slots: [{{ ams_id: 0, slot_id: 0, spool_id: 4, manual_lock: false }}],
                    cloud: {{ token: "tok123", uid: "12345", region: "global" }},
                    printer: {{ name: "A1 Mini", model: "A1 Mini", serial_number: "0309CA12345" }}
                  }}),
                  saveState: () => {{}},
                  loadBundledSeed: () => "{{}}",
                  loadBundledColorCatalog: () => "[]",
                  startMqtt: () => {{}},
                  stopMqtt: () => {{}},
                  isOnMobileData: () => false,
                  httpRequestAsync: (id) => setTimeout(() => window.__onNativeHttpAsync && window.__onNativeHttpAsync(id, JSON.stringify({{ ok: false, status: 0, body: "" }})), 5),
                  notifyUser: () => {{}},
                  vibrate: () => {{}},
                  speak: () => {{}},
                  updateWidgets: () => {{}},
                  setBgWatch: () => {{}},
                  getDebugLogs: () => "[]",
                }};
                """
            )
            page.goto(and_srv.index_url, settle_ms=800)
            page.assert_clean()

            res = page.eval(
                """(async () => {
                  const out = {};
                  // 1. Bottom nav -> More drawer MUST open cleanly
                  document.getElementById("nav-more").click();
                  out.moreOpened = !document.getElementById("mob-more-modal").classList.contains("hidden");
                  // Click non-modal-prompt tiles inside More drawer to verify each route works
                  const tileRoutes = [];
                  for (const btn of Array.from(document.querySelectorAll("#mob-more-modal .more-tile"))) {
                    const oc = btn.getAttribute("onclick") || "";
                    if (oc.includes("scan") || oc.includes("Scan") || oc.includes("Qr") || oc.includes("Update")) continue;
                    openMoreDrawer();
                    btn.click();
                    tileRoutes.push(currentMobTab);
                  }
                  out.tileRoutesCount = tileRoutes.length;

                  // 2. Settings modal -> all 4 tabs + Before/After Repair preview
                  openSettingsModal("rates");
                  out.settingsOpened = !document.getElementById("settings-modal").classList.contains("hidden");
                  for (const st of ["fleet", "alerts", "rates", "backup"]) {
                    setMobSettingsTab(st);
                  }
                  await previewMobAccountingRepair();
                  out.repairVisible = !document.getElementById("mob-repair-acct-box").classList.contains("hidden");
                  out.repairHasColorFix = document.getElementById("mob-repair-acct-box").innerText.includes("Bambu Green");
                  closeSettingsModal();

                  // 3. Spools tab + all subtabs + Spool Sheet + Edit modal
                  document.getElementById("nav-spools").click();
                  out.spoolsTabActive = currentMobTab === "spools";
                  out.spoolsRendered = document.querySelectorAll("#mob-spools .spool").length;
                  for (const sub of ["inv", "shop", "dry", "inv"]) {
                    setMobSpoolsSub(sub);
                  }
                  openSpoolSheet(4);
                  out.spoolSheetOpen = !document.getElementById("spool-modal").classList.contains("hidden");
                  closeSpoolSheet();
                  openSpoolEditorModal(4);
                  out.editModalOpen = !document.getElementById("spool-edit-modal").classList.contains("hidden");
                  closeSpoolEditorModal();

                  // 4. History tab + prints/stats/maint subtabs + print detail modal
                  document.getElementById("nav-cfg").click();
                  for (const hsub of ["prints", "stats", "maint", "prints"]) {
                    setMobHistSub(hsub);
                  }
                  out.statsRendered = (document.getElementById("pane-hist-stats")?.innerHTML.length || 0) > 500;
                  const pCard = document.querySelector("#mob-prints-list .print-card, #mob-prints-list .spool, #mob-prints-list [onclick]");
                  if (pCard) pCard.click();
                  out.printModalOpen = !document.getElementById("print-modal")?.classList.contains("hidden");
                  if (typeof closePrintModal === "function") closePrintModal();

                  // 5. G-code Studio, Guides, Dashboard
                  document.getElementById("nav-gcode").click();
                  out.gcodeTabActive = currentMobTab === "gcode";
                  mobTab("guides");
                  document.getElementById("nav-live").click();
                  out.liveTabActive = currentMobTab === "live";

                  // 6. MQTT telemetry in both wifi_lan and cloud modes
                  lastActiveConnMode = "wifi_lan";
                  onNativeMqttMessage(JSON.stringify({ print: { gcode_state: "IDLE", ams: { ams: [{ id: "0", tray_exist_bits: "1", tray: [{ id: "0", tray_type: "PLA", tray_sub_brands: "PLA Matte", tray_color: "9B9EA0FF", tray_uuid: "RFIDPAIRTEST9988" }] }] } } }));
                  lastActiveConnMode = "cloud";
                  onNativeMqttMessage(JSON.stringify({ print: { gcode_state: "IDLE", ams: { ams: [{ id: "0", tray_exist_bits: "1", tray: [{ id: "0", tray_type: "PLA", tray_sub_brands: "PLA Matte", tray_color: "9B9EA0FF", tray_uuid: "RFIDPAIRTEST9988" }] }] } } }));
                  return out;
                })()"""
            )
            page.assert_clean()
            assert res["moreOpened"] is True
            assert res["tileRoutesCount"] >= 4
            assert res["settingsOpened"] is True
            assert res["repairVisible"] is True
            assert res["repairHasColorFix"] is True
            assert res["spoolsTabActive"] is True
            assert res["spoolsRendered"] == 2
            assert res["spoolSheetOpen"] is True
            assert res["editModalOpen"] is True
            assert res["statsRendered"] is True
            assert res["printModalOpen"] is True
            assert res["gcodeTabActive"] is True
            assert res["liveTabActive"] is True
            page.close()



