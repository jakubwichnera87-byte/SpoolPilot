"""Layer-based accounting and colour timeline checks on sliced archives."""
import json
from pathlib import Path
import zipfile

import pytest

from backend.threemf import (
    FilamentSlotEstimate, Parsed3MF, compute_partial_slot_grams, extract_color_changes, parse_3mf_file,
)
from tests.simulators.bambu_lan_emulator import build_realistic_multicolor_3mf


def test_multicolour_timeline_and_every_stop_layer(tmp_path):
    file = build_realistic_multicolor_3mf(tmp_path / "gears.gcode.3mf")
    parsed = parse_3mf_file(file)
    assert [s.used_g for s in parsed.slots] == [24, 16]
    assert extract_color_changes(file) == [
        {"layer": 4, "tool": 1, "remaining_min": 21},
        {"layer": 6, "tool": 0, "remaining_min": 15},
        {"layer": 9, "tool": 1, "remaining_min": 6},
    ]
    previous = {1: 0.0, 2: 0.0}
    for stop in range(1, 11):
        current = compute_partial_slot_grams(file, parsed, stop, stop * 10)
        for slot in parsed.slots:
            i = slot.slot_id
            assert previous[i] <= current[i] <= slot.used_g
        if stop < 4:
            assert current[2] == 0.0
        if stop == 5:
            assert current[2] == 8.0
        previous = current
    assert previous == {1: 24.0, 2: 16.0}


@pytest.mark.parametrize("layer_marker", ["; CHANGE_LAYER", ";LAYER_CHANGE", "; layer num/total_layer_count: {n}/2", "M73 L{n}"])
@pytest.mark.parametrize("absolute", [True, False])
def test_plate_selection_retraction_and_pseudo_tools(tmp_path, layer_marker, absolute):
    file = tmp_path / "two.3mf"
    gcode = [
        "T0", "M82" if absolute else "M83", layer_marker.format(n=1), "G1 E10", "G1 E7" if absolute else "G1 E-3",
        "G1 E10" if absolute else "G1 E3", "T1000", "T255", "T254", "M73.2 R123", "G92 E0", "G1 Ebad",
        layer_marker.format(n=2), "G1 E30", "M73 P80 R11", "T1", "G92 E0", "G2 E4",
    ]
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("Metadata/plate_1.gcode", "; CHANGE_LAYER\nG1 E99\n")
        archive.writestr("Metadata/plate_2.gcode", "\n".join(gcode))
    parsed = Parsed3MF(plate_index=2, total_layers=2,
                       slots=[FilamentSlotEstimate(1, 20.0), FilamentSlotEstimate(2, 9.0)])
    assert extract_color_changes(file, 2) == [{"layer": 2, "tool": 1, "remaining_min": 11}]
    assert compute_partial_slot_grams(file, parsed, 1, 50.0) == {1: 5.0, 2: 0.0}
    assert compute_partial_slot_grams(file, parsed, 2, 100.0) == {1: 20.0, 2: 9.0}


@pytest.mark.parametrize("kind", ["missing", "corrupt", "no_layers", "wrong_plate", "wrong_single"])
def test_without_usable_layer_positions_use_progress(tmp_path, kind):
    fixture = json.loads((Path(__file__).parent / "fixtures/precision_accounting_v2.json").read_text())["partial_job"]
    file = tmp_path / "missing.3mf"
    if kind == "corrupt":
        file.write_bytes(b"partial upload")
    elif kind in ("no_layers", "wrong_plate", "wrong_single"):
        with zipfile.ZipFile(file, "w") as archive:
            if kind == "no_layers":
                archive.writestr("Metadata/plate_2.gcode", "T0\nG1 E50\nG1 E50\n")
            else:
                archive.writestr("Metadata/plate_1.gcode", "; CHANGE_LAYER\nT0\nG1 E50\nT1\n")
                if kind != "wrong_single":
                    archive.writestr("Metadata/plate_3.gcode", "; CHANGE_LAYER\nT0\nG1 E10\n")
    assert extract_color_changes(file, 2) == []
    parsed = Parsed3MF(total_layers=fixture["layers"], plate_index=2,
                       slots=[FilamentSlotEstimate(1, fixture["estimate_g"])])
    for case in fixture["stops"]:
        assert compute_partial_slot_grams(file, parsed, case["layer"], case["progress"]) == {1: case["grams"]}
