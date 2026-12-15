"""v8.3.90 Regression Tests — Active Print Spool Resolution During Unload/Cooling, External & Color Mismatch:
Reproduces the exact screenshot bug where a Red print (205.6g) on Slot A4 / External unloaded filament
for End G-code cooling (`tray_now = 255` -> `active_slot = None`), causing `_compute_active_print_filament()`
to blindly fall back to `slots[0]` (Slot A1 • PLA Matte Ash Grey, 178g left) and fire a false shortage alert!
"""

from __future__ import annotations

import pytest

from backend import main as main_mod
from backend.printer_hub import ActivePrintSession, plan_slots_to_trays
from backend.threemf import FilamentSlotEstimate, Parsed3MF


def _make_slots_and_spools():
    sp_grey = {
        "id": 1,
        "material": "PLA",
        "subtype": "Matte",
        "color_name": "Ash Grey",
        "hex": "#9B9EA0",
        "remaining_g": 178.0,
        "weight_used": 822.0,
    }
    sp_red = {
        "id": 4,
        "material": "PLA",
        "subtype": "Basic",
        "color_name": "Red",
        "hex": "#C1272D",
        "remaining_g": 820.0,
        "weight_used": 180.0,
    }
    slots = [
        {"ams_id": 0, "slot_id": 0, "title": "Slot A1", "spool_id": 1, "spool": sp_grey, "is_active_extruder": False},
        {"ams_id": 0, "slot_id": 1, "title": "Slot A2", "spool_id": None, "spool": None, "is_active_extruder": False},
        {"ams_id": 0, "slot_id": 2, "title": "Slot A3", "spool_id": None, "spool": None, "is_active_extruder": False},
        {"ams_id": 0, "slot_id": 3, "title": "Slot A4", "spool_id": 4, "spool": sp_red, "is_active_extruder": False},
        {"ams_id": 255, "slot_id": 0, "title": "External Spool", "spool_id": None, "spool": None, "is_active_extruder": False},
    ]
    return slots, [sp_grey, sp_red]


def test_end_gcode_unload_cooling_keeps_last_printing_red_spool_never_slot_a1():
    """When M621 S255 unloads filament for post-print cooling (tray_now=255 -> active_slot=None),
    MUST keep showing Slot A4 Red via sess.active_trays_seen[-1], NEVER jump to Slot A1 Ash Grey!"""
    slots, spools = _make_slots_and_spools()
    pr_state = {
        "gcode_state": "RUNNING",
        "progress_pct": 97,
        "current_layer": 321,
        "remaining_minutes": 6,
        "active_slot": None,  # tray_now == 255 after M621 S255 unload
        "tray_now": 255,
        "estimated_job_grams": 205.6,
        "mounted_spool_id": None,
    }
    sess = ActivePrintSession(
        printer_id=1,
        ams_type="ams_lite",
        active_trays_seen=[(0, 3)],  # Slot A4 Red printed all 321 layers!
        parsed_3mf=Parsed3MF(
            title="mini-mega_Rack",
            total_grams=205.6,
            slots=[FilamentSlotEstimate(slot_id=1, filament_type="PLA", color_hex="#C1272D", used_g=205.6)],
        ),
    )
    orig = getattr(main_mod.hub, "_active_session", None)
    main_mod.hub._active_session = sess
    try:
        info = main_mod._compute_active_print_filament(pr_state, slots, spools, [], lang="en")
    finally:
        main_mod.hub._active_session = orig

    assert info is not None
    assert info["slot_label"] == "Slot A4"
    assert info["spool_id"] == 4
    assert "Red" in info["spool_label"]
    assert info["runout_risk"] == "safe"
    assert info["shortfall_g"] == 0.0


def test_app_restarted_during_cooling_uses_ams_mapping_instead_of_slot_a1():
    """Even if SpoolPilot restarted mid-cooling (active_slot=None, active_trays_seen=[]),
    ams_mapping=[3, -1, -1, -1] MUST resolve Slot A4 Red, NEVER Slot A1 Ash Grey!"""
    slots, spools = _make_slots_and_spools()
    pr_state = {
        "gcode_state": "RUNNING",
        "progress_pct": 97,
        "current_layer": 321,
        "active_slot": None,
        "tray_now": 255,
        "ams_mapping": [-1, -1, -1, 3],  # Single valid tray = Slot A4 (index 3)!
        "estimated_job_grams": 205.6,
    }
    sess = ActivePrintSession(
        printer_id=1,
        ams_type="ams_lite",
        active_trays_seen=[],
        ams_mapping=[-1, -1, -1, 3],
        parsed_3mf=Parsed3MF(
            title="mini-mega_Rack",
            total_grams=205.6,
            slots=[FilamentSlotEstimate(slot_id=1, filament_type="PLA", color_hex="#C1272D", used_g=205.6)],
        ),
    )
    # Also verify plan_slots_to_trays handles single-slot offset ams_mapping cleanly
    assert plan_slots_to_trays(sess.parsed_3mf.slots, [], [-1, -1, -1, 3], {}) == {1: (0, 3)}

    orig = getattr(main_mod.hub, "_active_session", None)
    main_mod.hub._active_session = sess
    try:
        info = main_mod._compute_active_print_filament(pr_state, slots, spools, [], lang="en")
    finally:
        main_mod.hub._active_session = orig

    assert info is not None
    assert info["slot_label"] == "Slot A4"
    assert info["spool_id"] == 4
    assert info["runout_risk"] == "safe"


def test_unassigned_external_spool_never_blames_slot_a1():
    """When actively printing from External Spool (255:0) with no spool assigned,
    MUST report External Spool / No spool mounted — NEVER falsely claim Slot A1 Ash Grey!"""
    slots, spools = _make_slots_and_spools()
    pr_state = {
        "gcode_state": "RUNNING",
        "progress_pct": 50,
        "active_slot": {"ams_id": 255, "slot_id": 0},
        "tray_now": 254,
        "estimated_job_grams": 205.6,
        "mounted_spool_id": None,
    }
    orig = getattr(main_mod.hub, "_active_session", None)
    main_mod.hub._active_session = None
    try:
        info = main_mod._compute_active_print_filament(pr_state, slots, spools, [], lang="en")
    finally:
        main_mod.hub._active_session = orig

    assert info is not None
    assert info["slot_label"] == "External Spool"
    assert info["spool_id"] is None
    assert info["runout_risk"] == "safe"


def test_unknown_tray_red_3mf_refuses_to_blame_only_grey_slot_a1():
    """Even with NO active_slot, NO active_trays_seen, and NO ams_mapping: if the 3MF is RED (#C1272D)
    and the only occupied AMS slot is Ash Grey (#9B9EA0), MUST NOT blame Ash Grey or fire false shortage!"""
    slots_only_grey = [
        {
            "ams_id": 0,
            "slot_id": 0,
            "title": "Slot A1",
            "spool_id": 1,
            "spool": {
                "id": 1,
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "Ash Grey",
                "hex": "#9B9EA0",
                "remaining_g": 178.0,
            },
            "is_active_extruder": False,
        }
    ]
    pr_state = {
        "gcode_state": "RUNNING",
        "progress_pct": 97,
        "active_slot": None,
        "tray_now": 255,
        "estimated_job_grams": 205.6,
    }
    sess = ActivePrintSession(
        printer_id=1,
        ams_type="ams_lite",
        parsed_3mf=Parsed3MF(
            title="mini-mega_Rack",
            total_grams=205.6,
            slots=[FilamentSlotEstimate(slot_id=1, filament_type="PLA", color_hex="#C1272D", used_g=205.6)],
        ),
    )
    orig = getattr(main_mod.hub, "_active_session", None)
    main_mod.hub._active_session = sess
    try:
        info = main_mod._compute_active_print_filament(pr_state, slots_only_grey, [slots_only_grey[0]["spool"]], [], lang="en")
    finally:
        main_mod.hub._active_session = orig

    assert info is not None
    assert info["spool_id"] is None
    assert info["runout_risk"] == "safe"
    assert info["shortfall_g"] == 0.0
