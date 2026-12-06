"""Unit & integration tests for filament loss factor, cancelled print deduction,
dynamic drift margin, 3-state runout risk warnings, and self-calibrating waste factor."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.db as db_mod
import backend.main as main_mod
from backend.gcode_analysis import (
    apply_filament_loss_factor,
    classify_runout_risk,
    compute_drift_margin_g,
    compute_self_calibrated_waste_pct,
)
from backend.printer_hub import ActivePrintSession, PrinterHub

ROOT = Path(__file__).resolve().parents[1]


def _make_3mf_bytes(slice_info_xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/slice_info.config", slice_info_xml)
    return buf.getvalue()


@pytest.fixture()
def isolated_api(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "spoolpilot_accuracy_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "bambuspool.db"
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.delenv("BAMBUSPOOL_DATA_DIR", raising=False)
    monkeypatch.setattr(db_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", db_path)
    with TestClient(main_mod.app) as client:
        yield client, data_dir


# ---------------------------------------------------------------------------
# 1. Pure formula helpers: loss factor, drift margin, 3-state risk, self-calibration
# ---------------------------------------------------------------------------


def test_apply_filament_loss_factor():
    # Default 2.0% + 1.5 g overhead
    assert apply_filament_loss_factor(100.0, 2.0, 1.5) == pytest.approx(103.5)
    assert apply_filament_loss_factor(25.0, 2.0, 1.5) == pytest.approx(27.0)
    # Multi-slot secondary slot without duplicate overhead
    assert apply_filament_loss_factor(50.0, 2.0, 1.5, add_overhead=False) == pytest.approx(51.0)
    # Zero settings = pass-through
    assert apply_filament_loss_factor(42.3, 0.0, 0.0) == pytest.approx(42.3)
    # Early cancel (0 g model extrusion) with add_overhead=True charges prime-line overhead; False yields 0.0
    assert apply_filament_loss_factor(0.0, 2.0, 1.5, add_overhead=True) == pytest.approx(1.5)
    assert apply_filament_loss_factor(0.0, 2.0, 1.5, add_overhead=False) == pytest.approx(0.0)


def test_compute_drift_margin_g_clamping():
    assert compute_drift_margin_g(0.0) == pytest.approx(5.0)
    assert compute_drift_margin_g(100.0) == pytest.approx(5.0)   # 2.5 clamped up to 5.0
    assert compute_drift_margin_g(400.0) == pytest.approx(10.0)  # 400 * 0.025 = 10.0
    assert compute_drift_margin_g(800.0) == pytest.approx(20.0)
    assert compute_drift_margin_g(2000.0) == pytest.approx(30.0)  # 50 clamped down to 30.0


def test_classify_runout_risk_three_states():
    # Safe: after_print >= drift_margin
    r_safe = classify_runout_risk(15.0, 10.0)
    assert r_safe["level"] == "safe"
    assert r_safe["shortfall_g"] == 0.0
    assert classify_runout_risk(10.0, 10.0)["level"] == "safe"

    # Risk (yellow): 0 <= after_print < drift_margin
    r_risk = classify_runout_risk(4.5, 10.0)
    assert r_risk["level"] == "risk"
    assert r_risk["shortfall_g"] == 0.0
    assert classify_runout_risk(0.0, 5.0)["level"] == "risk"

    # Shortage (red): after_print < 0
    r_short = classify_runout_risk(-3.2, 10.0)
    assert r_short["level"] == "shortage"
    assert r_short["shortfall_g"] == pytest.approx(3.2)


def test_self_calibrating_waste_factor_guards_and_ema():
    # Guard 1: min sample >= 150 g
    res_small = compute_self_calibrated_waste_pct(2.0, 900.0, 895.0, grams_used_since_last_weigh=100.0)
    assert res_small["updated"] is False
    assert res_small["reason"] == "sample_too_small"
    assert res_small["new_waste_pct"] == 2.0

    # Guard 2: outlier > ±15% (e.g., 100 g error on 300 g = 33.3% -> wrong tare / swapped spool)
    res_out = compute_self_calibrated_waste_pct(2.0, 700.0, 600.0, grams_used_since_last_weigh=300.0)
    assert res_out["updated"] is False
    assert res_out["reason"] == "outlier"
    assert res_out["new_waste_pct"] == 2.0

    # Guard 3: positive drift -> actual spool is 9 g lighter than expected after 300 g used (+3.0% extra drift)
    # implied_waste = 2.0 + 3.0 = 5.0%, EMA (alpha=0.30) = 0.7 * 2.0 + 0.3 * 5.0 = 2.9%
    res_pos = compute_self_calibrated_waste_pct(2.0, 700.0, 691.0, grams_used_since_last_weigh=300.0)
    assert res_pos["updated"] is True
    assert res_pos["drift_g"] == pytest.approx(9.0)
    assert res_pos["observed_extra_pct"] == pytest.approx(3.0)
    assert res_pos["new_waste_pct"] == pytest.approx(2.9)

    # Negative drift -> actual spool is 6 g heavier than expected after 300 g used (-2.0% drift)
    # implied_waste = 2.0 - 2.0 = 0.0%, EMA = 0.7 * 2.0 + 0.3 * 0.0 = 1.4%
    res_neg = compute_self_calibrated_waste_pct(2.0, 700.0, 706.0, grams_used_since_last_weigh=300.0)
    assert res_neg["updated"] is True
    assert res_neg["new_waste_pct"] == pytest.approx(1.4)

    # Clamped to [0.0%, 6.0%]
    res_hi = compute_self_calibrated_waste_pct(5.8, 700.0, 664.0, grams_used_since_last_weigh=300.0)  # +12% drift (under 15%)
    assert res_hi["updated"] is True
    assert res_hi["new_waste_pct"] <= 6.0

    res_lo = compute_self_calibrated_waste_pct(0.2, 700.0, 724.0, grams_used_since_last_weigh=300.0)  # -8% drift
    assert res_lo["updated"] is True
    assert res_lo["new_waste_pct"] >= 0.0


# ---------------------------------------------------------------------------
# 2. End-to-end API: drift tracking, 3-state live & preflight risk, weigh-in calibration
# ---------------------------------------------------------------------------


def test_api_drift_tracking_risk_and_weigh_calibration_flow(isolated_api):
    client, _ = isolated_api

    # 1. Create a brand new 1000 g spool
    sp = client.post(
        "/api/spools",
        json={
            "brand": "Bambu Lab",
            "material": "PLA",
            "color_name": "Matte Charcoal",
            "hex": "#222222",
            "label_weight": 1000.0,
            "remaining_g": 1000.0,
        },
    ).json()
    assert sp["grams_used_since_last_weigh"] == 0.0
    assert sp["drift_margin_g"] == 5.0

    # 2. Manual print deducting 300 g -> grams_used_since_last_weigh = 300 g, drift_margin = 7.5 g
    ded = client.post(
        "/api/prints/manual",
        json={"title": "Batch Prints", "spool_id": sp["id"], "filament_grams": 300.0, "deduct_spool": True},
    )
    assert ded.status_code == 200
    sp_after = client.get("/api/spools").json()[0]
    assert sp_after["remaining_g"] == pytest.approx(700.0)
    assert sp_after["grams_used_since_last_weigh"] == pytest.approx(300.0)
    assert sp_after["drift_margin_g"] == pytest.approx(7.5)

    # 3. Active print filament with 695 g estimated -> after = 5.0 g < 7.5 g drift margin -> YELLOW RISK!
    bar = main_mod._compute_active_print_filament(
        {
            "gcode_state": "RUNNING",
            "progress_pct": 10,
            "remaining_minutes": 120,
            "estimated_job_grams": 695.0,
            "mounted_spool_id": sp["id"],
        },
        [],
        [sp_after],
        lang="en",
    )
    assert bar is not None
    assert bar["runout_risk"] == "risk"
    assert bar["drift_margin_g"] == pytest.approx(7.5)
    assert bar["shortfall_g"] == 0.0

    # 4. Weigh spool on scale: actual net filament = 691.0 g (9 g lighter than expected 700 g after 300 g used)
    w_res = client.post(f"/api/spools/{sp['id']}/weigh", json={"remaining_filament_g": 691.0})
    assert w_res.status_code == 200
    w_body = w_res.json()
    assert w_body["remaining_g"] == pytest.approx(691.0)
    assert w_body["grams_used_since_last_weigh"] == pytest.approx(0.0)
    assert w_body["drift_margin_g"] == pytest.approx(5.0)
    assert w_body["last_weighed_at"] is not None
    assert w_body["waste_calibration"]["updated"] is True
    assert w_body["waste_calibration"]["new_waste_pct"] == pytest.approx(2.9)

    # 5. Verify dashboard settings persisted the newly calibrated waste_multiplier_pct = 2.9%
    dash = client.get("/api/dashboard").json()
    assert dash["settings"]["waste_multiplier_pct"] == pytest.approx(2.9)
    assert dash["settings"]["waste_calibration_samples"] == 1
    assert dash["settings"]["per_print_overhead_g"] == pytest.approx(1.5)
    assert dash["settings"]["auto_calibrate_waste_factor"] is True

    # 6. Disable auto-calibration and update overhead/waste via PATCH /api/settings
    p_set = client.patch(
        "/api/settings",
        json={"per_print_overhead_g": 2.0, "waste_multiplier_pct": 2.5, "auto_calibrate_waste_factor": False},
    )
    assert p_set.status_code == 200
    dash2 = client.get("/api/dashboard").json()
    assert dash2["settings"]["per_print_overhead_g"] == pytest.approx(2.0)
    assert dash2["settings"]["waste_multiplier_pct"] == pytest.approx(2.5)
    assert dash2["settings"]["auto_calibrate_waste_factor"] is False

    # Deduct 200 g and weigh with auto_calibrate_waste_factor=False -> must NOT change waste_multiplier_pct
    client.post(
        "/api/prints/manual",
        json={"title": "More Prints", "spool_id": sp["id"], "filament_grams": 200.0, "deduct_spool": True},
    )
    w2 = client.post(f"/api/spools/{sp['id']}/weigh", json={"remaining_filament_g": 480.0}).json()
    assert "waste_calibration" not in w2
    assert client.get("/api/dashboard").json()["settings"]["waste_multiplier_pct"] == pytest.approx(2.5)


def test_preflight_3mf_emits_yellow_risk_warning_within_drift_margin(isolated_api):
    client, _ = isolated_api
    # Create printer + spool with 600 g used already (400 g left -> drift_margin = 15.0 g)
    client.post(
        "/api/printers",
        json={"name": "A1M", "model": "A1 Mini", "ip_address": "127.0.0.1", "serial_number": "SN_RISK", "access_code": "12345678", "ams_type": "ams_lite"},
    )
    sp = client.post(
        "/api/spools",
        json={"brand": "Bambu Lab", "material": "PLA", "color_name": "White", "hex": "#FFFFFF", "label_weight": 1000.0, "remaining_g": 1000.0},
    ).json()
    client.post(
        "/api/prints/manual",
        json={"title": "Prior Prints", "spool_id": sp["id"], "filament_grams": 600.0, "deduct_spool": True},
    )
    client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": sp["id"]})

    # Remaining = 400 g, drift_margin = 15.0 g.
    # Print raw = 385 g -> effective = 385 * 1.02 + 1.5 = 394.2 g -> after_print = 5.8 g (< 15.0 g margin!)
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <plate>
    <metadata key="index" value="1"/>
    <filament id="1" type="PLA" color="#FFFFFF" used_g="385.0" used_m="128.0"/>
  </plate>
</config>
"""
    r = client.post("/api/preflight/check-3mf", files={"file": ("tight.3mf", _make_3mf_bytes(xml), "application/octet-stream")})
    assert r.status_code == 200
    body = r.json()
    assert body["ready"] is True  # enough on paper, non-blocking
    assert body["runout_risk"] == "risk"
    assert body["risk_warning_count"] == 1
    assert body["risk_warnings"][0]["level"] == "risk"
    assert body["risk_warnings"][0]["drift_margin_g"] == pytest.approx(15.0)
    assert body["risk_warnings"][0]["after_print_g"] == pytest.approx(5.8)


# ---------------------------------------------------------------------------
# 3. Cancelled/aborted print without .3mf deducts used_so_far + overhead
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cancelled_print_without_3mf_deducts_used_so_far_and_increments_drift(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("BAMBUSPOOL_DATA_DIR", raising=False)
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "cancel_deduct.db")
    await db_mod.init_db()

    conn = await db_mod.get_db()
    try:
        cur_p = await conn.execute(
            "INSERT INTO printers (name, ip_address, access_code, serial_number, model, is_active, ams_type) VALUES ('A1', '127.0.0.1', '12345678', 'SN_C', 'A1', 1, 'ams_lite')"
        )
        printer_id = cur_p.lastrowid
        cur_s = await conn.execute(
            "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, grams_used_since_last_weigh) VALUES ('Bambu Lab', 'PLA', 'Red', 'FF0000FF', 1000.0, 0.0, 0.0)"
        )
        spool_id = cur_s.lastrowid
        await conn.execute(
            "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)",
            (printer_id, spool_id),
        )
        cur_pr = await conn.execute(
            "INSERT INTO prints (printer_id, title, status, source, started_at) VALUES (?, 'Aborted Bracket', 'printing', 'lan', datetime('now', '-10 minutes'))",
            (printer_id,),
        )
        print_id = cur_pr.lastrowid
        await conn.commit()
    finally:
        await conn.close()

    hub = PrinterHub()
    hub.state["printer_id"] = printer_id
    hub.state["ams_type"] = "ams_lite"
    sess = ActivePrintSession(
        print_db_id=int(print_id),
        printer_id=int(printer_id),
        subtask_name="Aborted Bracket",
        parsed_3mf=None,
        gcode=None,
        max_layer=14,
        max_progress=28,
        max_used_so_far_g=16.4,
        active_trays_seen=[(0, 0)],
        ams_type="ams_lite",
    )
    hub._active_session = sess
    await hub._finalize_print_session("cancelled")

    conn = await db_mod.get_db()
    try:
        cur_s2 = await conn.execute("SELECT weight_used, grams_used_since_last_weigh FROM spools WHERE id = ?", (spool_id,))
        sr = await cur_s2.fetchone()
        # 16.4 g tracked live (already includes loss/overhead from live tracking) deducted from AMS slot (0,0)
        assert float(sr["weight_used"]) == pytest.approx(16.4, abs=0.1)
        assert float(sr["grams_used_since_last_weigh"]) == pytest.approx(16.4, abs=0.1)

        cur_pr2 = await conn.execute("SELECT status, filament_grams, grams_deducted FROM prints WHERE id = ?", (print_id,))
        pr = await cur_pr2.fetchone()
        assert pr["status"] == "cancelled"
        assert float(pr["filament_grams"]) == pytest.approx(16.4, abs=0.1)
        assert int(pr["grams_deducted"]) == 1

        # Second test: early cancel at layer 1 with max_used_so_far_g == 0 -> charges default 1.5 g overhead
        cur_pr3 = await conn.execute(
            "INSERT INTO prints (printer_id, title, status, source, started_at) VALUES (?, 'Early Abort', 'printing', 'lan', datetime('now', '-2 minutes'))",
            (printer_id,),
        )
        print_id_2 = cur_pr3.lastrowid
        await conn.commit()
    finally:
        await conn.close()

    sess2 = ActivePrintSession(
        print_db_id=int(print_id_2),
        printer_id=int(printer_id),
        subtask_name="Early Abort",
        parsed_3mf=None,
        gcode=None,
        max_layer=1,
        max_progress=1,
        max_used_so_far_g=0.0,
        active_trays_seen=[(0, 0)],
        ams_type="ams_lite",
    )
    hub._active_session = sess2
    await hub._finalize_print_session("cancelled")

    conn = await db_mod.get_db()
    try:
        cur_s3 = await conn.execute("SELECT weight_used, grams_used_since_last_weigh FROM spools WHERE id = ?", (spool_id,))
        sr3 = await cur_s3.fetchone()
        assert float(sr3["weight_used"]) == pytest.approx(17.9, abs=0.1)
        assert float(sr3["grams_used_since_last_weigh"]) == pytest.approx(17.9, abs=0.1)
    finally:
        await conn.close()


# ---------------------------------------------------------------------------
# 4. Static UI contracts (PC + Android)
# ---------------------------------------------------------------------------


def test_pc_and_android_ui_contracts_for_risk_and_calibration():
    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    pc_i18n = (ROOT / "frontend" / "i18n.js").read_text(encoding="utf-8")
    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")

    # Workshop Settings inputs
    for el_id in ("inp-per-print-overhead", "inp-waste-mult-pct", "chk-auto-cal-waste", "lbl-waste-cal-status"):
        assert el_id in pc_html
        assert el_id in pc_js

    # i18n keys present in both PL and EN
    for key in ("set.overhead_lbl", "set.waste_mult_lbl", "set.waste_cal_lbl", "set.chk_auto_cal_waste"):
        assert pc_i18n.count(f'"{key}":') >= 2

    # 3-state live badges + calibration feedback in both PC and Android
    assert "runout_risk" in pc_js and "waste_calibration" in pc_js
    assert "runout_risk" in mob_html and "waste_calibration" in mob_html
    assert "risk_warnings" in pc_js
