"""Regression tests for SpoolPilot v8.3.31 single-colour / same-tray colour-change timeline fixes."""

from __future__ import annotations

import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.gcode_analysis import GcodeAnalysis, analyze_gcode_in_3mf
from backend.threemf import extract_color_changes

SlotEstimate = SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent


def test_next_color_change_returns_none_when_all_filaments_map_to_same_physical_tray():
    from backend import main as main_mod

    # Exact user scenario: 2-filament 3MF sliced with 133 per-layer T0<->T1 switches,
    # both project filaments mapped to Slot A2 (global tray index 1 -> ams 0, slot 1).
    ga = GcodeAnalysis(
        total_layers=280,
        start_tool=0,
        layer_remaining_min={1: 323, 2: 320, 10: 300, 133: 100},
    )
    changes = [
        {"layer": lay, "tool": (lay % 2), "remaining_min": max(10, 323 - lay * 2)}
        for lay in range(1, 134)
    ]
    parsed = SimpleNamespace(
        slots=[
            SlotEstimate(slot_id=1, filament_type="PLA", color_hex="#9B9EA0", used_g=20.0),
            SlotEstimate(slot_id=2, filament_type="PLA", color_hex="#9B9EA0", used_g=18.5),
        ],
        total_grams=38.5,
    )
    sess = SimpleNamespace(
        color_changes=changes,
        parsed_3mf=parsed,
        gcode=ga,
        ams_mapping=[1, 1],
    )
    pr_state = {
        "current_layer": 0,
        "total_layers": 280,
        "ams_type": "ams_lite",
        "ams_mapping": [1, 1],
        "ams_trays": {
            "0:1": {"tray_type": "PLA", "hex": "#9B9EA0"},
        },
    }

    res = main_mod._next_color_change(sess, pr_state, rem_min=97, is_printing=True)
    assert res is None


def test_next_color_change_collapses_same_tray_switches_in_3_filament_print_and_scales_layer0_eta():
    from backend import main as main_mod

    # 3-filament 3MF: F1 -> A2 (1), F2 -> A1 (0), F3 -> A2 (1).
    # Switching F1(A2) -> F3(A2) on layer 2 is NOT a physical swap and must be dropped.
    # Switching F3(A2) -> F2(A1) on layer 5 IS a real physical swap.
    ga = GcodeAnalysis(
        total_layers=100,
        start_tool=0,  # F1 -> A2
        layer_remaining_min={1: 200, 2: 196, 5: 150, 20: 100},
    )
    changes = [
        {"layer": 2, "tool": 2, "remaining_min": 196},  # F3 -> A2 (same tray as F1 -> MUST DROP)
        {"layer": 5, "tool": 1, "remaining_min": 150},  # F2 -> A1 (real change -> KEEP)
        {"layer": 20, "tool": 0, "remaining_min": 100},  # F1 -> A2 (real change -> KEEP)
        {"layer": 25, "tool": 2, "remaining_min": 90},  # F3 -> A2 (same tray as F1 -> MUST DROP)
    ]
    parsed = SimpleNamespace(
        slots=[
            SlotEstimate(slot_id=1, filament_type="PLA", color_hex="#9B9EA0", used_g=20.0),
            SlotEstimate(slot_id=2, filament_type="PLA", color_hex="#111111", used_g=15.0),
            SlotEstimate(slot_id=3, filament_type="PLA", color_hex="#9B9EA0", used_g=10.0),
        ],
        total_grams=45.0,
    )
    sess = SimpleNamespace(
        color_changes=changes,
        parsed_3mf=parsed,
        gcode=ga,
        ams_mapping=[1, 0, 1],
    )
    pr_state = {
        "current_layer": 0,
        "total_layers": 100,
        "ams_type": "ams_lite",
        "ams_mapping": [1, 0, 1],
        "ams_trays": {
            "0:0": {"tray_type": "PLA", "hex": "#111111"},
            "0:1": {"tray_type": "PLA", "hex": "#9B9EA0"},
        },
    }

    # Printer reports 100 min remaining at Layer 0 while slicer total is 200 min.
    # Change on layer 5 is at slicer remaining_min=150 (25% into print) -> proportional ETA = 25 min (NOT 0 / "now"!).
    res = main_mod._next_color_change(sess, pr_state, rem_min=100, is_printing=True)
    assert res is not None
    assert len(res["schedule"]) == 2
    assert [c["layer"] for c in res["schedule"]] == [5, 20]
    assert [c["slot_label"] for c in res["schedule"]] == ["A1", "A2"]
    assert res["slicer_rem_cur"] == 200
    assert res["minutes"] == 25


def test_non_filament_t_codes_like_t254_t255_t1000_ignored_in_gcode_and_threemf(tmp_path: Path):
    gcode_text = (
        "; total layer number: 5\n"
        "M83\n"
        "T1\n"
        "M73 P0 R60 L1\n"
        "G1 X10 Y10 E5.0\n"
        "T254\n"  # External spool / non-project code -> MUST NOT trigger colour change
        "T1\n"
        "M73 P25 R45 L2\n"
        "G1 X15 Y15 E5.0\n"
        "T255\n"  # Unload -> ignored
        "T1000\n"  # Cutter -> ignored
        "T1\n"
    )
    z3mf = tmp_path / "single_with_t254.3mf"
    with zipfile.ZipFile(z3mf, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode_text)

    ga = analyze_gcode_in_3mf(z3mf)
    assert ga is not None
    assert ga.color_changes == []
    assert extract_color_changes(z3mf) == []


def test_active_print_filament_sums_multiple_project_filaments_mapped_to_same_tray():
    from backend import main as main_mod

    parsed = SimpleNamespace(
        slots=[
            SlotEstimate(slot_id=1, filament_type="PLA", color_hex="#9B9EA0", used_g=20.0),
            SlotEstimate(slot_id=2, filament_type="PLA", color_hex="#9B9EA0", used_g=18.5),
        ],
        total_grams=38.5,
        estimated_time_sec=5820,
    )
    ga = GcodeAnalysis(total_layers=280, start_tool=0, layer_remaining_min={1: 323})
    sess = SimpleNamespace(
        finalized=False,
        parsed_3mf=parsed,
        gcode=ga,
        color_changes=[{"layer": 1, "tool": 1, "remaining_min": 320}],
        ams_mapping=[1, 1],
        active_trays_seen=[(0, 1)],
        skipped_objects={},
    )
    pr_state = {
        "gcode_state": "RUNNING",
        "current_layer": 0,
        "total_layers": 280,
        "progress_pct": 0,
        "remaining_minutes": 97,
        "ams_type": "ams_lite",
        "ams_mapping": [1, 1],
        "ams_trays": {"0:1": {"tray_type": "PLA", "hex": "#9B9EA0"}},
        "active_slot": {"ams_id": 0, "slot_id": 1, "label": "Slot A2"},
    }
    slots = [
        {
            "ams_id": 0,
            "slot_id": 1,
            "title": "Slot A2",
            "spool_id": 10,
            "spool": {
                "id": 10,
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "Ash Gray",
                "hex": "#9B9EA0",
                "remaining_g": 649.0,
            },
        }
    ]

    spools = [slots[0]["spool"]]
    orig_sess = getattr(main_mod.hub, "_active_session", None)
    main_mod.hub._active_session = sess
    try:
        out = main_mod._compute_active_print_filament(pr_state, slots, spools, [], lang="en")
    finally:
        main_mod.hub._active_session = orig_sess

    assert out["estimated_total_g"] == pytest.approx(38.5)
    assert out["next_color_change"] is None


def test_pc_android_and_java_same_tray_collapse_guards_present():
    app_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "function collapseSameTraySchedule(" in app_js
    assert "ncc.slicer_rem_cur" in app_js

    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert "function mobCollapseSameTraySchedule(" in mob_html
    assert "if (apf && apf.is_printing && !ncc)" in mob_html

    pps_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    assert "ccPhysicalTrayKey(" in pps_java
    assert "seenKeys.size() <= 1" in pps_java
