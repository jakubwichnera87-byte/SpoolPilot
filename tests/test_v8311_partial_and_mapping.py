"""v8.3.11: partial (failed/cancelled) grams with Bambu Studio G-code; ams_mapping from the project_file command."""

from __future__ import annotations

import zipfile
from pathlib import Path

from backend.threemf import FilamentSlotEstimate, Parsed3MF, compute_partial_slot_grams

# Bambu Studio layer markers: "; CHANGE_LAYER" + "M73 L<n>" (no "; LAYER_CHANGE", no "layer num/total_layer_num")
GCODE = "\n".join(
    [
        "M83",
        "T0",
        "G1 X0 E10",  # start-up purge, before layer 1
        "; CHANGE_LAYER",
        "M73 L1",
        "G1 X1 E10",
        "; CHANGE_LAYER",
        "M73 L2",
        "G1 X2 E10",
        "; CHANGE_LAYER",
        "M73 L3",
        "T1",
        "G1 X3 E10",
        "; CHANGE_LAYER",
        "M73 L4",
        "G1 X4 E10",
        "T0",
        "G1 X5 E10",
    ]
)


def _parsed() -> Parsed3MF:
    return Parsed3MF(plate_index=1, total_layers=4, slots=[FilamentSlotEstimate(1, 40.0), FilamentSlotEstimate(2, 20.0)])


def _file(tmp_path: Path) -> Path:
    f = tmp_path / "p.gcode.3mf"
    with zipfile.ZipFile(f, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", GCODE)
    return f


def test_cancelled_print_is_charged_only_up_to_the_stop_layer(tmp_path) -> None:
    f = _file(tmp_path)
    # tool 0 extrudes 40 mm in total (purge + L1 + L2 + L4), tool 1 extrudes 20 mm (L3 + L4)
    assert compute_partial_slot_grams(f, _parsed(), 2, 40.0) == {1: 30.0, 2: 0.0}
    assert compute_partial_slot_grams(f, _parsed(), 3, 60.0) == {1: 30.0, 2: 10.0}
    full = compute_partial_slot_grams(f, _parsed(), 4, 99.0)
    assert full == {1: 40.0, 2: 20.0}  # never more than the slicer estimate


def test_project_file_command_mapping_is_captured(tmp_path, monkeypatch) -> None:
    import asyncio

    from backend.printer_hub import ActivePrintSession, PrinterHub

    hub = PrinterHub()
    hub._active_session = ActivePrintSession()
    asyncio.run(hub._update_ams_and_trays({"command": "project_file", "ams_mapping": [1, 0, 2, -1]}))
    assert hub.state["ams_mapping"] == [1, 0, 2, -1]
    assert hub._active_session.ams_mapping == [1, 0, 2, -1]
