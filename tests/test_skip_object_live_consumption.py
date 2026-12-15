"""Unit & integration tests for mid-print Bambu Lab Skip Object live filament & spool weight tracking."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import backend.db as db_mod
import backend.main as main_mod
from backend.gcode_analysis import (
    GcodeAnalysis,
    compute_segmented_used_g,
    compute_skipped_object_saved_g,
)
from backend.printer_hub import ActivePrintSession, PrinterHub
from backend.threemf import FilamentSlotEstimate, Parsed3MF

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 1. saved_grams verification: already-printed layers are NEVER refunded
# ---------------------------------------------------------------------------

def test_saved_grams_only_subtracts_unprinted_layers_gcode_and_fallback():
    # 100-layer print, 2 equal objects (5 mm/layer each => 500 mm per object, 1000 mm total = 100 g).
    # Object 10 skipped at layer 40: layers 1..40 (200 mm = 20 g) are ALREADY on the build plate!
    # Only layers 41..100 (300 mm = 30 g) may be saved.
    ga = GcodeAnalysis(
        total_layers=100,
        mm_layer_tool={layer: {0: 10.0} for layer in range(1, 101)},
        obj_layer_tool={
            10: {layer: {0: 5.0} for layer in range(1, 101)},
            20: {layer: {0: 5.0} for layer in range(1, 101)},
        },
        objects={10: "PartA", 20: "PartB"},
    )
    assert ga.object_mm(10, 0) == pytest.approx(500.0)
    assert ga.object_remaining_mm(10, skip_layer=40, tool=0) == pytest.approx(300.0)
    # Effective total counted mm across whole print = 1000 - 300 = 700 mm (NOT 500 mm!)
    assert ga.counted_mm(0, stop_layer=None, skipped={10: 40}) == pytest.approx(700.0)
    # On layer 41 (after skip), active layer extrusion only counts PartB (5 mm), not skipped PartA!
    assert ga.counted_mm_in_layer(0, 41, skipped={10: 40}) == pytest.approx(5.0)
    # On layer 40 (at skip), both objects are still counted for layer <= skip_layer.
    assert ga.counted_mm_in_layer(0, 40, skipped={10: 40}) == pytest.approx(10.0)

    # Percentage-based fallback: object_total_weight * (1 - skip_progress)
    assert compute_skipped_object_saved_g(12.86, 37.0) == pytest.approx(12.86 * 0.63, rel=1e-4)
    assert compute_skipped_object_saved_g(10.0, 0.0) == pytest.approx(10.0)
    assert compute_skipped_object_saved_g(10.0, 100.0) == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# 2. Single mid-print skip (real-world bug repro: 47.6 g - 8.1 g = 39.5 g)
# ---------------------------------------------------------------------------

def test_single_mid_print_skip_segmented_never_drops_or_freezes_and_reaches_total():
    before_weight = 59.6  # so at 17.6 g used -> now = 42.0 g (matches user's real print)
    orig_total = 47.6
    saved_g = 8.1
    eff_total = orig_total - saved_g  # 39.5 g

    # Before skip at 37%: used = 47.6 * 0.37 = 17.612 g -> now = 42.0 g
    used_37, src_37 = compute_segmented_used_g(orig_total, 37.0, skip_snapshots=[], prev_max_used_g=0.0)
    assert src_37 == "estimate"
    assert used_37 == pytest.approx(17.612, abs=0.01)

    snap = [
        {
            "object_id": 7,
            "skip_layer": 8,
            "skip_progress": 37.0,
            "used_at_skip": used_37,
            "saved_grams": saved_g,
        }
    ]

    # Exactly at skip boundary (37%): used_so_far MUST NOT drop (stays 17.612 g, now stays 42.0 g)
    used_at_boundary, src_b = compute_segmented_used_g(eff_total, 37.0, skip_snapshots=snap, prev_max_used_g=used_37)
    assert src_b == "segmented"
    assert used_at_boundary == pytest.approx(used_37, abs=0.001)
    assert (before_weight - used_at_boundary) <= (before_weight - used_37) + 1e-6

    # At 45% (4 layers later): MUST advance meaningfully (~20.4 g used, NOT frozen at 17.8 g!)
    used_45, _ = compute_segmented_used_g(eff_total, 45.0, skip_snapshots=snap, prev_max_used_g=used_at_boundary)
    expected_45 = used_37 + (eff_total - used_37) * ((45.0 - 37.0) / (100.0 - 37.0))
    assert used_45 == pytest.approx(expected_45, abs=0.01)
    assert used_45 > 20.0  # ~20.4 g used -> now drops from ~42 g to ~39 g!
    assert (eff_total - used_45) == pytest.approx(eff_total - expected_45, abs=0.01)

    # Monotonic across every integer percent from 37% to 100%, reaching exact eff_total at 100%
    prev = used_at_boundary
    for pct in range(38, 101):
        cur, _ = compute_segmented_used_g(eff_total, float(pct), skip_snapshots=snap, prev_max_used_g=prev)
        assert cur >= prev - 1e-9
        prev = cur
    assert prev == pytest.approx(eff_total, abs=0.001)


# ---------------------------------------------------------------------------
# 3. Multiple sequential skips at different layers/percentages
# ---------------------------------------------------------------------------

def test_multiple_sequential_skips_segmented_and_gcode(monkeypatch):
    # --- Part A: Segmented percentage mode with 2 sequential skips ---
    orig_total = 100.0
    # Skip #1 at 25%: used_at_skip = 25.0 g, saves 20.0 g -> effective total = 80.0 g
    u25, _ = compute_segmented_used_g(orig_total, 25.0)
    assert u25 == pytest.approx(25.0)
    snaps = [{"object_id": 1, "skip_layer": 25, "skip_progress": 25.0, "used_at_skip": u25, "saved_grams": 20.0}]

    # Advance to 55%: remaining_after_1 = 55.0, delta_frac = (55-25)/(100-25) = 0.4 -> used = 25 + 22 = 47.0 g
    u55, _ = compute_segmented_used_g(80.0, 55.0, skip_snapshots=snaps, prev_max_used_g=u25)
    assert u55 == pytest.approx(47.0, abs=0.01)

    # Skip #2 at 55%: saves another 15.0 g -> effective total = 65.0 g
    snaps.append({"object_id": 2, "skip_layer": 55, "skip_progress": 55.0, "used_at_skip": u55, "saved_grams": 15.0})

    # At 55% boundary: zero drop!
    u55_after, _ = compute_segmented_used_g(65.0, 55.0, skip_snapshots=snaps, prev_max_used_g=u55)
    assert u55_after == pytest.approx(47.0, abs=0.01)

    # At 77.5% (halfway between 55% and 100%): remaining_after_2 = 18.0 -> used = 47 + 9 = 56.0 g
    u775, _ = compute_segmented_used_g(65.0, 77.5, skip_snapshots=snaps, prev_max_used_g=u55_after)
    assert u775 == pytest.approx(56.0, abs=0.01)

    # At 100%: hits exact effective total 65.0 g
    u100, _ = compute_segmented_used_g(65.0, 100.0, skip_snapshots=snaps, prev_max_used_g=u775)
    assert u100 == pytest.approx(65.0, abs=0.01)

    # --- Part B: Live G-code mode in _compute_active_print_filament with 2 sequential skips ---
    # 3 objects: obj 1 (4 mm/layer), obj 2 (3 mm/layer), obj 3 (3 mm/layer) = 10 mm/layer * 100 = 1000 mm = 100 g
    ga = GcodeAnalysis(
        total_layers=100,
        mm_layer_tool={layer: {0: 10.0} for layer in range(1, 101)},
        obj_layer_tool={
            1: {layer: {0: 4.0} for layer in range(1, 101)},
            2: {layer: {0: 3.0} for layer in range(1, 101)},
            3: {layer: {0: 3.0} for layer in range(1, 101)},
        },
        objects={1: "A", 2: "B", 3: "C"},
    )
    parsed = Parsed3MF(
        title="ThreeParts",
        total_grams=100.0,
        slots=[FilamentSlotEstimate(slot_id=1, filament_type="PLA", color_hex="#00AE42", used_g=100.0)],
    )
    sess = ActivePrintSession(print_db_id=501, subtask_name="ThreeParts", parsed_3mf=parsed, gcode=ga)
    monkeypatch.setattr(main_mod.hub, "_active_session", sess)
    spools = [{"id": 1, "material": "PLA", "subtype": "Basic", "color_name": "Black", "hex": "#111111", "remaining_g": 200.0}]
    slots = [{"ams_id": 0, "slot_id": 0, "spool_id": 1, "spool": spools[0], "title": "A1"}]

    def _poll(layer: int, pct: int) -> dict:
        bar = main_mod._compute_active_print_filament(
            {
                "gcode_state": "RUNNING",
                "progress_pct": pct,
                "current_layer": layer,
                "remaining_minutes": 10,
                "active_slot": {"ams_id": 0, "slot_id": 0},
            },
            slots,
            spools,
            lang="en",
        )
        assert bar is not None
        return bar

    # Layer 20 before any skip: 19*10 + 0.5*10 = 195 mm = 19.5 g
    b20 = _poll(20, 20)
    assert b20["used_source"] == "gcode"
    assert b20["used_so_far_g"] == pytest.approx(19.5, abs=0.1)
    assert b20["estimated_total_g"] == pytest.approx(100.0, abs=0.1)

    # Skip obj 1 at layer 20 -> saves 80 * 4 = 320 mm = 32.0 g -> effective total = 68.0 g
    sess.skipped_objects[1] = 20
    b20_skip = _poll(20, 20)
    assert b20_skip["estimated_total_g"] == pytest.approx(68.0, abs=0.1)
    assert b20_skip["skipped_saved_g"] == pytest.approx(32.0, abs=0.1)
    assert b20_skip["used_so_far_g"] >= b20["used_so_far_g"]
    assert b20_skip["spool_live_g"] <= b20["spool_live_g"]
    assert b20_skip["spool_after_g"] == pytest.approx(132.0, abs=0.1)

    # Layer 50 (after 30 layers without obj 1): 20*10 + 29*6 + 0.5*6 = 377 mm = 37.7 g
    b50 = _poll(50, 50)
    assert b50["used_so_far_g"] == pytest.approx(37.7, abs=0.1)
    assert b50["to_use_g"] == pytest.approx(68.0 - 37.7, abs=0.1)

    # Skip obj 2 at layer 50 -> saves 50 * 3 = 150 mm = 15.0 g -> effective total = 53.0 g
    sess.skipped_objects[2] = 50
    b50_skip = _poll(50, 50)
    assert b50_skip["estimated_total_g"] == pytest.approx(53.0, abs=0.1)
    assert b50_skip["skipped_saved_g"] == pytest.approx(47.0, abs=0.1)
    assert b50_skip["used_so_far_g"] >= b50["used_so_far_g"]
    assert b50_skip["spool_live_g"] <= b50["spool_live_g"]

    # Layer 100: finished layers 1..99 = 20*10 + 30*6 + 49*3 = 527 mm + 0.5*3 = 528.5 mm = 52.8/52.9 g
    b100 = _poll(100, 100)
    assert b100["used_so_far_g"] == pytest.approx(52.8, abs=0.2)
    assert b100["to_use_g"] == pytest.approx(53.0 - b100["used_so_far_g"], abs=0.1)


# ---------------------------------------------------------------------------
# 4. Edge cases: skip at 0%, skip at 99%, skip at 100%, and empty active_tools_live
# ---------------------------------------------------------------------------

def test_skip_edge_cases_zero_and_99_100_percent():
    # Skip at 0%: full remaining weight interpolated linearly from 0% to 100%
    snaps_0 = [{"object_id": 1, "skip_layer": 0, "skip_progress": 0.0, "used_at_skip": 0.0, "saved_grams": 10.0}]
    u0, _ = compute_segmented_used_g(40.0, 0.0, skip_snapshots=snaps_0)
    u50, _ = compute_segmented_used_g(40.0, 50.0, skip_snapshots=snaps_0, prev_max_used_g=u0)
    u100, _ = compute_segmented_used_g(40.0, 100.0, skip_snapshots=snaps_0, prev_max_used_g=u50)
    assert u0 == pytest.approx(0.0)
    assert u50 == pytest.approx(20.0)
    assert u100 == pytest.approx(40.0)

    # Skip at 99%: no div-by-zero, advances smoothly to effective_total at 100%
    snaps_99 = [{"object_id": 2, "skip_layer": 99, "skip_progress": 99.0, "used_at_skip": 49.5, "saved_grams": 0.2}]
    u99, _ = compute_segmented_used_g(49.8, 99.0, skip_snapshots=snaps_99, prev_max_used_g=49.5)
    u99_end, _ = compute_segmented_used_g(49.8, 100.0, skip_snapshots=snaps_99, prev_max_used_g=u99)
    assert u99 == pytest.approx(49.5)
    assert u99_end == pytest.approx(49.8)

    # Skip at 100%: guard against division by zero when (100 - progress_at_skip) == 0
    snaps_100 = [{"object_id": 3, "skip_layer": 100, "skip_progress": 100.0, "used_at_skip": 50.0, "saved_grams": 0.0}]
    u_full, src = compute_segmented_used_g(50.0, 100.0, skip_snapshots=snaps_100, prev_max_used_g=50.0)
    assert src == "segmented"
    assert u_full == pytest.approx(50.0)

    # Monotonic guard even if estimated effective_total dips slightly below prev_max_used
    u_mono, _ = compute_segmented_used_g(17.0, 40.0, skip_snapshots=[{"object_id": 4, "skip_layer": 10, "skip_progress": 37.0, "used_at_skip": 17.6, "saved_grams": 10.0}], prev_max_used_g=17.6)
    assert u_mono == pytest.approx(17.6)


# ---------------------------------------------------------------------------
# 5. State persistence across reconnects / app restarts
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_skip_snapshots_persist_and_restore_across_restart(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("BAMBUSPOOL_DATA_DIR", raising=False)
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "skip_persist.db")
    await db_mod.init_db()

    ga = GcodeAnalysis(
        total_layers=151,
        mm_layer_tool={layer: {0: 10.0} for layer in range(1, 152)},
        obj_layer_tool={99: {layer: {0: 2.0} for layer in range(1, 152)}},
        objects={99: "SpoolSide"},
    )
    parsed = Parsed3MF(
        title="SkipPersistJob",
        total_grams=47.6,
        slots=[FilamentSlotEstimate(slot_id=1, filament_type="PLA", color_hex="#00AE42", used_g=47.6)],
    )
    hub1 = PrinterHub()
    hub1.state["printer_id"] = 1
    hub1.state["estimated_job_grams"] = 47.6
    sess1 = ActivePrintSession(
        print_db_id=88,
        subtask_name="SkipPersistJob",
        gcode_file="SkipPersistJob.gcode.3mf",
        parsed_3mf=parsed,
        gcode=ga,
    )
    sess1.max_used_so_far_g = 17.6
    sess1.max_used_by_spool["spool:1"] = 17.6

    assert hub1._record_skipped_object(sess1, 99, skip_layer=8, skip_progress=37.0) is True
    await hub1._save_skipped_objects(sess1)

    hub2 = PrinterHub()
    hub2.state["printer_id"] = 1
    sk_map, snaps, max_u, by_sp = await hub2._load_skipped_state(88, "SkipPersistJob")
    assert sk_map == {99: 8}
    assert len(snaps) == 1
    assert snaps[0]["object_id"] == 99
    assert snaps[0]["skip_layer"] == 8
    assert snaps[0]["skip_progress"] == pytest.approx(37.0)
    assert snaps[0]["used_at_skip"] >= 17.6
    assert snaps[0]["saved_grams"] > 0.0
    assert max_u >= 17.6
    assert by_sp.get("spool:1", 0.0) >= 17.6


# ---------------------------------------------------------------------------
# 6. Frontend PC & Android JS contract + behavioral simulation
# ---------------------------------------------------------------------------

def test_pc_and_android_frontends_preserve_gcode_and_segmented_anchors():
    app_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    mob_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")

    # Both PC and Android must honor used_source === "gcode" / "segmented" and skipped_snapshots
    assert 'usedSrc === "gcode" || usedSrc === "segmented" || hasSkipSnaps' in app_js
    assert "state._liveUsedMono" in app_js
    assert 'src === "gcode" || src === "segmented" || hasSkipSnaps' in mob_html
    assert "live._mobUsedMono" in mob_html
    # Old buggy Android line that ignored "gcode" must be gone
    assert 'out.used_source === "printer" ? Number(out.used_so_far_g || 0) : Math.min(est, est * pct / 100)' not in mob_html

    # Execute the exact Android computeMobileActiveSpoolInfo function in Node.js with the real-world bug numbers
    start_marker = "function computeMobileActiveSpoolInfo(isPrinting) {"
    end_marker = "// --- Read-Only Live Status Bar Renderer ---"
    s_idx = mob_html.index(start_marker)
    e_idx = mob_html.index(end_marker, s_idx)
    fn_src = mob_html[s_idx:e_idx]

    node_test = f"""
    const store = {{ active_print_filament: null, spools: [] }};
    const live = {{ job: "RealPrint", pct: 37, layer: 8 }};
    const getEffectiveSlots = () => [];
    const formatSlotDisplayTitle = () => "A1";
    const formatMobSpoolFilamentLabel = () => "PLA";
    const isMobPl = () => false;
    {fn_src}

    // Before skip at 37%: 47.6 g total, 17.6 g used, 59.6 g before -> ~42 g now
    store.active_print_filament = {{
      spool_id: 1, spool_before_g: 59.6, estimated_total_g: 47.6,
      used_so_far_g: 17.6, used_source: "gcode", used_anchor_pct: 37,
      skipped_snapshots: [],
    }};
    const r37 = computeMobileActiveSpoolInfo(true);
    if (Math.abs(r37.used_so_far_g - 17.6) > 0.05) throw new Error("r37 used=" + r37.used_so_far_g);

    // After skip (-8.1 g -> 39.5 g total) at 45% before next PC bundle refresh:
    store.active_print_filament = {{
      spool_id: 1, spool_before_g: 59.6, estimated_total_g: 39.5,
      used_so_far_g: 17.6, used_source: "segmented", used_anchor_pct: 37,
      skipped_snapshots: [{{ object_id: 1, skip_layer: 8, skip_progress: 37, used_at_skip: 17.6, saved_grams: 8.1 }}],
    }};
    live.pct = 45;
    live.layer = 12;
    const r45 = computeMobileActiveSpoolInfo(true);
    // Must advance to ~20.38 g (NOT 39.5 * 0.45 = 17.775 g!)
    if (r45.used_so_far_g < 20.0) throw new Error("r45 froze at " + r45.used_so_far_g);
    if (r45.spool_live_g > 39.6) throw new Error("r45 now froze at " + r45.spool_live_g);

    // At 100%: converges smoothly to effective total 39.5 g
    live.pct = 100;
    const r100 = computeMobileActiveSpoolInfo(true);
    if (Math.abs(r100.used_so_far_g - 39.5) > 0.05) throw new Error("r100 used=" + r100.used_so_far_g);
    if (Math.abs(r100.to_use_g) > 0.05) throw new Error("r100 to_use=" + r100.to_use_g);
    console.log("ANDROID_SKIP_MATH_OK");
    """
    proc = subprocess.run(["node", "-e", node_test], capture_output=True, text=True, check=True)
    assert "ANDROID_SKIP_MATH_OK" in proc.stdout
