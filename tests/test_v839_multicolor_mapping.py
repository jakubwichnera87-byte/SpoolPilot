"""v8.3.9: multi-colour jobs must charge the tray the user actually mapped each project filament to."""

from __future__ import annotations

from backend.threemf import FilamentSlotEstimate as S

from backend.printer_hub import decode_tray_index, plan_slots_to_trays

TRAYS = {
    "0:0": {"tray_type": "PLA", "hex": "#000000"},  # A1 black
    "0:1": {"tray_type": "PLA", "hex": "#9B9EA0"},  # A2 ash gray
    "0:2": {"tray_type": "PETG", "hex": "#000000"},  # A3 black PETG
    "0:3": {"tray_type": "PLA", "hex": "#DE4343"},  # A4 red
}


def test_decode_tray_index() -> None:
    assert decode_tray_index(0) == (0, 0)
    assert decode_tray_index("5") == (1, 1)
    assert decode_tray_index(254) == (255, 0)
    assert decode_tray_index(255) is None and decode_tray_index("x") is None


def test_printer_mapping_wins_when_complete() -> None:
    slots = [S(1, 40.6, filament_type="PLA", color_hex="#9B9EA0"), S(2, 4.4, filament_type="PLA", color_hex="#000000")]
    plan = plan_slots_to_trays(slots, [(0, 1), (0, 0)], [1, 0], TRAYS)
    assert plan == {1: (0, 1), 2: (0, 0)}


def test_user_case_filament1_on_a2_without_printer_mapping() -> None:
    # filament 1 (gray, 40.6 g) mapped to A2, filament 2 (black, 4.4 g) to A1. The old default guess swapped them.
    slots = [S(1, 40.6, filament_type="PLA", color_hex="#9B9EA0"), S(2, 4.4, filament_type="PLA", color_hex="#000000")]
    plan = plan_slots_to_trays(slots, [(0, 1), (0, 0)], None, TRAYS)
    assert plan == {1: (0, 1), 2: (0, 0)}
    # live bar early in the print: only A2 seen so far -> A2 is filament 1
    assert plan_slots_to_trays(slots, [(0, 1)], None, TRAYS) == {1: (0, 1)}


def test_material_beats_colour() -> None:
    slots = [S(1, 10.0, filament_type="PETG", color_hex="#000000"), S(2, 5.0, filament_type="PLA", color_hex="#000000")]
    plan = plan_slots_to_trays(slots, [(0, 0), (0, 2)], None, TRAYS)
    assert plan == {1: (0, 2), 2: (0, 0)}


def test_identity_mapping_without_colours_keeps_old_behaviour() -> None:
    slots = [S(1, 10.0), S(2, 5.0)]
    assert plan_slots_to_trays(slots, [(0, 1), (0, 0)], None, {}) == {1: (0, 0), 2: (0, 1)}


def test_incomplete_or_inconsistent_printer_mapping_is_ignored() -> None:
    slots = [S(1, 40.6, filament_type="PLA", color_hex="#9B9EA0"), S(2, 4.4, filament_type="PLA", color_hex="#000000")]
    # names a tray that never fed -> fall back to matching
    assert plan_slots_to_trays(slots, [(0, 1), (0, 0)], [3, 0], TRAYS) == {1: (0, 1), 2: (0, 0)}
    # both filaments on the same tray -> no double assignment from the mapping
    assert plan_slots_to_trays(slots, [(0, 1), (0, 0)], [1, 1], TRAYS) == {1: (0, 1), 2: (0, 0)}
