"""A single live printer job refers to one plate, even in a multi-plate project."""
import json
from pathlib import Path
import zipfile

import pytest

from backend.gcode_analysis import analyze_gcode_in_3mf, slot_grams_from_analysis
from backend.threemf import compute_partial_slot_grams, extract_color_changes, parse_3mf_file

CASE = json.loads((Path(__file__).parent / "fixtures/precision_accounting_v2.json").read_text())["multiple_plates"]


def sliced_file(path, *, commands=(1, 2, 3), metadata=(1, 2, 3)):
    with zipfile.ZipFile(path, "w") as archive:
        xml = []
        for i in metadata:
            xml.append(
                f'<plate><metadata key="index" value="{i}"/><metadata key="prediction" value="{i * 60}"/>'
                f'<object identify_id="{i}" name="part-{i}"/>'
                f'<filament id="1" used_g="{CASE["used_g"]}"/><filament id="2" used_g="{CASE["support_g"]}"/></plate>'
            )
            archive.writestr(f"Metadata/plate_{i}.png", bytes([i]))
        archive.writestr("Metadata/slice_info.config", "<config>" + "".join(xml) + "</config>")
        for i in commands:
            count = CASE["layer_counts"][i - 1]
            code = [f"; total layer number: {count}", "T0", "M83"]
            for layer in range(count):
                code += ["; CHANGE_LAYER", "G1 X1 Y1 E1"]
                if layer == CASE["support_after_layer"]:
                    code += ["T1", "G1 E0.02", "T0"]
            archive.writestr(f"Metadata/plate_{i}.gcode", "\n".join(code))
    return path


@pytest.mark.parametrize("plate", [None, 4])
def test_unidentified_job_never_sums_all_plates_or_uses_first_plate(tmp_path, plate):
    path = sliced_file(tmp_path / "unknown.gcode.3mf")
    parsed = parse_3mf_file(path, plate)
    assert parsed.slots == [] and parsed.total_grams == 0
    assert parsed.estimated_time_sec is None and parsed.total_layers is None and not parsed.thumbnail_bytes
    assert analyze_gcode_in_3mf(path, plate) is None
    assert extract_color_changes(path, plate) == []


@pytest.mark.parametrize("plate", CASE["plates"])
@pytest.mark.parametrize("single", [True, False])
def test_only_the_printing_plate_and_no_early_support_charge(tmp_path, plate, single):
    path = sliced_file(tmp_path / "one.3mf", commands=(plate,) if single else CASE["plates"])
    requested = None if single else plate
    parsed = parse_3mf_file(path, requested)
    assert parsed.plate_index == plate and parsed.total_grams == CASE["used_g"] + CASE["support_g"]
    assert parsed.total_layers == CASE["layer_counts"][plate - 1] and parsed.estimated_time_sec == plate * 60
    assert parsed.thumbnail_bytes == bytes([plate])
    analysis = analyze_gcode_in_3mf(path, requested)
    assert analysis.objects == {plate: f"part-{plate}"}
    planned = {s.slot_id: s.used_g for s in parsed.slots}
    for stop in range(1, parsed.total_layers + 1):
        fallback = compute_partial_slot_grams(path, parsed, stop, 100.0)
        exact = slot_grams_from_analysis(analysis, planned, stop)
        assert exact == fallback
        assert all(0 <= exact[tool] <= grams for tool, grams in planned.items())
        if stop <= CASE["support_after_layer"]:
            assert exact[2] == 0
    assert exact == planned


def test_foreign_single_plate_and_partial_archive(tmp_path):
    path = sliced_file(tmp_path / "incomplete.3mf", commands=(1,), metadata=(1,))
    parsed = parse_3mf_file(path, 2)
    assert parsed.slots == [] and not parsed.total_layers and not parsed.thumbnail_bytes
    assert analyze_gcode_in_3mf(path, 2) is None
    path = sliced_file(tmp_path / "metadata.3mf", commands=(1,), metadata=(1, 2))
    parsed = parse_3mf_file(path, 2)
    assert parsed.total_grams == 40.01 and parsed.total_layers is None
    assert compute_partial_slot_grams(path, parsed, 4, 25)[1] == 10.0
