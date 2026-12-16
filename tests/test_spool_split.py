"""A change of AMS tray and a replacement in that same tray are independent events."""
import json
import random
from pathlib import Path

import pytest

from backend import db
from backend.gcode_analysis import GcodeAnalysis, build_filament_accounting_breakdown
from backend.printer_hub import ActivePrintSession, PrinterHub
from backend.services.spool_split import allocate_reels, feeding_weights
from backend.threemf import FilamentSlotEstimate, Parsed3MF

CASE = json.loads((Path(__file__).parent / "fixtures/precision_accounting_v2.json").read_text())["refill_then_swap"]


@pytest.mark.asyncio
async def test_backup_then_reassignment_at_uneven_layers(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    await db.init_db()
    conn = await db.get_db()
    try:
        for reel in CASE["reels"]:
            await conn.execute("INSERT INTO spools(id, material, cost_per_kg) VALUES (?,'PLA',?)",
                               (reel["id"], reel["cost_per_kg"]))
        await conn.commit()
        session = ActivePrintSession(
            slot_snapshot={(0, 0): 21, (0, 1): 22},
            tray_log=[(1, (0, 0)), (2, (0, 1)), (2, (0, 1))],
            assign_log=[(3, (0, 1), 23), (3, (0, 1), 23)],
            gcode=GcodeAnalysis(total_layers=4, mm_layer_tool={i: {0: n} for i, n in enumerate(CASE["layer_mm"], 1)}),
        )
        parsed = Parsed3MF(slots=[FilamentSlotEstimate(1, CASE["slicer_g"])])
        grams, details = build_filament_accounting_breakdown(
            CASE["slicer_g"], startup_overhead_g=CASE["startup_g"], waste_multiplier_pct=CASE["waste_pct"],
        )
        entry = dict(ams_id=0, slot_id=0, spool_id=21, grams=grams, accounting=details)
        rows = await PrinterHub()._split_breakdown_by_layers(conn, [entry], session, parsed)
        assert len(rows) == 3
        assert details["total_deducted_g"] == grams
        for row, expected in zip(rows, CASE["reels"]):
            assert row["spool_id"] == expected["id"] and row["slot_id"] == expected["tray"]
            assert row["grams"] == row["accounting"]["total_deducted_g"] == expected["grams"]
            assert row["cost_pln"] == expected["cost"]
            assert row["accounting"]["startup_overhead_g"] == expected["startup"]
            assert row["accounting"]["base_slicer_g"] == row["accounting"]["raw_g"] == expected["base"]
        assert sum(r["grams"] for r in rows) == pytest.approx(grams)
        # Later switches must not influence the data for a print stopped on layer 1.
        stopped = await PrinterHub()._split_breakdown_by_layers(conn, [entry], session, parsed, stop_layer=1)
        assert len(stopped) == 1 and stopped[0]["spool_id"] == 21
    finally:
        await conn.close()


def test_reloading_an_inactive_tray_and_returning_to_it():
    a, b = (0, 0), (0, 1)
    weights = feeding_weights(a, [(1, a), (3, b), (7, a)], {a: 1, b: 2},
                              [(4, a, 3), (9, b, 4)], 10, lambda left, right: right - max(0, left))
    assert weights == {(a, 1): 2, (b, 2): 4, (a, 3): 4}


def test_conservation_of_signed_corrections_and_small_debits():
    rng = random.Random(20531)
    for _ in range(1200):
        weights = [rng.random() ** 3 for _ in range(rng.randint(1, 21))]
        grams, detail = build_filament_accounting_breakdown(
            rng.randint(1, 40000) / 100, density_ratio=rng.uniform(0.82, 1.2),
            startup_overhead_g=rng.randint(0, 300) / 100, waste_multiplier_pct=rng.uniform(0, 7),
            ams_changes_count=rng.randint(0, 80), ams_change_waste_g=0.1,
        )
        parts = [(g, row) for g, row in allocate_reels(grams, detail, weights) if g > 0]
        assert sum(round(g * 100) for g, _ in parts) == round(grams * 100)
        for key in ("base_slicer_g", "density_delta_g", "ams_waste_g", "ams_swaps", "waste_factor_g",
                    "startup_overhead_g", "total_deducted_g"):
            assert sum(round(row[key] * 100) for _, row in parts) == round(detail[key] * 100), key
        assert all(g == row["total_deducted_g"] for g, row in parts)
        assert all(row["startup_overhead_g"] == 0 for _, row in parts[1:])
