"""v8.3.11: G-code analysis driven accounting (skipped objects, spool splits, mapping encodings, partial trays)."""

from __future__ import annotations

import asyncio
import zipfile
from pathlib import Path

from backend.gcode_analysis import analyze_gcode_in_3mf, settings_summary, slot_grams_from_analysis
from backend.printer_hub import ActivePrintSession, PrinterHub, decode_tray_index, plan_slots_to_trays, snow_to_global_tray
from backend.threemf import FilamentSlotEstimate as S
from backend.threemf import Parsed3MF

GCODE = """; HEADER_BLOCK_START
; HEADER_BLOCK_END
; CONFIG_BLOCK_START
; layer_height = 0.2
; filament_ids = GFA01;GFA00
; filament_type = PLA;PLA
; sparse_infill_density = 15%
; enable_support = 0
; CONFIG_BLOCK_END
M83
M73 P0 R100
T0
G1 E5
; CHANGE_LAYER
M73 L1
M73 P10 R90
; start printing object, unique label id: 10
G1 X1 E10
; stop printing object, unique label id: 10
; start printing object, unique label id: 20
G1 X1 E10
; stop printing object, unique label id: 20
; CHANGE_LAYER
M73 L2
M73 P50 R50
; FilamentChangeGCodeStart
T1
; FLUSH_START
G1 E8
; FLUSH_END
; FilamentChangeGCodeEnd
; FEATURE: Prime tower
G1 X1 E2
; FEATURE: Outer wall
; start printing object, unique label id: 10
G1 X1 E10
; stop printing object, unique label id: 10
; start printing object, unique label id: 20
G1 X1 E10
; stop printing object, unique label id: 20
; CHANGE_LAYER
M73 L3
M73 P80 R20
T0
G1 X1 E20
"""


def _f(tmp_path: Path) -> Path:
    f = tmp_path / "j.gcode.3mf"
    with zipfile.ZipFile(f, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", GCODE)
        zf.writestr(
            "Metadata/slice_info.config",
            '<config><plate><metadata key="index" value="1"/><object identify_id="10" name="Gear" skipped="false"/>'
            '<object identify_id="20" name="Knob" skipped="false"/></plate></config>',
        )
    return f


def test_analysis_layers_waste_objects_settings(tmp_path) -> None:
    ga = analyze_gcode_in_3mf(_f(tmp_path), 1)
    assert ga is not None and ga.total_layers == 3
    assert ga.tool_total_mm(0) == 45.0 and ga.tool_total_mm(1) == 30.0
    assert ga.waste_mm(1) == 10.0  # flush 8 + prime tower 2
    assert ga.objects == {10: "Gear", 20: "Knob"} and ga.object_mm(20) == 20.0
    assert ga.layer_remaining_min == {1: 90, 2: 50, 3: 20}
    assert ga.minutes_until_layer(3, 60) == 40
    assert ga.color_changes == [{"layer": 2, "tool": 1, "remaining_min": 50}, {"layer": 3, "tool": 0, "remaining_min": 20}]
    assert ga.filament_ids == ["GFA01", "GFA00"] and settings_summary(ga)["infill"] == "15%"


def test_slot_grams_partial_and_skipped_objects(tmp_path) -> None:
    ga = analyze_gcode_in_3mf(_f(tmp_path), 1)
    used = {1: 45.0, 2: 30.0}
    assert slot_grams_from_analysis(ga, used) == {1: 45.0, 2: 30.0}
    assert slot_grams_from_analysis(ga, used, stop_layer=1) == {1: 25.0, 2: 0.0}
    # "Knob" (20) skipped during layer 1: its layer-2 part of filament 2 (10 mm of 30) is not charged
    assert slot_grams_from_analysis(ga, used, skipped={20: 1}) == {1: 45.0, 2: 20.0}


def test_mapping_encodings() -> None:
    assert snow_to_global_tray(0x0001) == 1 and snow_to_global_tray(0x0102) == 6
    assert snow_to_global_tray(0xFFFF) == -1 and snow_to_global_tray(0xFF00) == 254
    assert decode_tray_index(snow_to_global_tray(0xFF00)) == (255, 0)
    assert decode_tray_index(snow_to_global_tray(0x0102)) == (1, 2)


def test_filament_id_settles_similar_colours() -> None:
    slots = [S(1, 10.0, filament_type="PLA", color_hex="#9B9EA0")]
    trays = {
        "0:0": {"tray_type": "PLA", "hex": "#9A9DA0", "tray_info_idx": "GFA00"},  # Basic, almost the same grey
        "0:1": {"tray_type": "PLA", "hex": "#9B9EA0", "tray_info_idx": "GFA01"},  # Matte
    }
    assert plan_slots_to_trays(slots, [(0, 0), (0, 1)], None, trays, ["GFA01"]) == {1: (0, 1)}
    assert plan_slots_to_trays(slots, [(0, 0), (0, 1)], None, trays, ["GFA00"]) == {1: (0, 0)}


def test_partial_tray_report_keeps_material_and_colour() -> None:
    hub = PrinterHub()
    full = {"ams": {"ams": [{"id": "0", "tray": [{"id": "1", "tray_type": "PLA", "tray_color": "9B9EA0FF", "tray_info_idx": "GFA01"}]}]}}
    asyncio.run(hub._update_ams_and_trays(full))
    asyncio.run(hub._update_ams_and_trays({"ams": {"ams": [{"id": "0", "tray": [{"id": "1", "remain": 70}]}]}}))
    t = hub.state["ams_trays"]["0:1"]
    assert t["tray_type"] == "PLA" and t["hex"].upper() == "#9B9EA0" and t["present"] and t["tray_info_idx"] == "GFA01"
    asyncio.run(hub._update_ams_and_trays({"vt_tray": {"tray_type": "PETG", "tray_color": "000000FF"}}))
    asyncio.run(hub._update_ams_and_trays({"vt_tray": {"tray_color": "FF0000FF"}}))  # A1 sends only the colour
    ext = hub.state["ams_trays"]["255:0"]
    assert ext["tray_type"] == "PETG" and ext["present"] and ext["hex"].upper() == "#FF0000"


class _Conn:
    """Minimal async DB stand-in for the split helper: spools by id, no slot assignments."""

    def __init__(self, spools: dict[int, dict]) -> None:
        self.spools = spools

    async def execute(self, sql: str, params: tuple = ()):  # noqa: ANN201
        row = None
        if "FROM spools WHERE id" in sql:
            row = self.spools.get(int(params[0]))

        class _C:
            async def fetchone(self_inner):  # noqa: N805
                return row

        return _C()


def _sp(i: int, name: str) -> dict:
    return {"id": i, "brand": "B", "material": "PLA", "color_name": name, "cost_per_kg": 100.0}


def test_split_backup_switch_and_reassignment(tmp_path) -> None:
    hub = PrinterHub()
    ga = analyze_gcode_in_3mf(_f(tmp_path), 1)
    conn = _Conn({1: _sp(1, "Old"), 2: _sp(2, "New"), 3: _sp(3, "Backup")})
    # single filament (tool 0: 5+20 mm in layers 0-1, 0 in layer 2, 20 mm in layer 3)
    parsed1 = Parsed3MF(slots=[S(1, 45.0)])
    sess = ActivePrintSession(gcode=ga, slot_snapshot={(0, 0): 1, (0, 1): 3})
    sess.tray_log = [(0, (0, 3)), (0, (0, 0)), (3, (0, 1))]  # previous job's tray before layer 1 is ignored
    entry = {"_filament": 1, "ams_id": 0, "slot_id": 1, "grams": 45.0, "spool_id": 3, "cost_pln": 4.5}
    out = asyncio.run(hub._split_breakdown_by_layers(conn, [entry], sess, parsed1, None, None, 60.0, True))
    got = {e["spool_id"]: e["grams"] for e in out}
    assert got == {1: 25.0, 3: 20.0}  # by mm before / after the switch at layer 3, total exact

    # spool reassigned on A1 at layer 3 -> old spool up to layer 2, new one from layer 3
    sess2 = ActivePrintSession(gcode=ga, slot_snapshot={(0, 0): 1})
    sess2.assign_log = [(3, (0, 0), 2)]
    entry2 = {"_filament": 1, "ams_id": 0, "slot_id": 0, "grams": 45.0, "spool_id": 1, "cost_pln": 4.5}
    out2 = asyncio.run(hub._split_breakdown_by_layers(conn, [entry2], sess2, Parsed3MF(slots=[S(1, 45.0), S(2, 30.0)]), None, None, 60.0, True))
    assert {e["spool_id"]: e["grams"] for e in out2} == {1: 25.0, 2: 20.0}
    assert round(sum(e["cost_pln"] for e in out2), 2) == 4.5


def test_color_change_schedule_for_whole_print_timeline() -> None:
    from types import SimpleNamespace

    from backend.main import _next_color_change

    sess = SimpleNamespace(
        color_changes=[{"layer": 8, "tool": 1, "remaining_min": 143}, {"layer": 9, "tool": 0, "remaining_min": 140}],
        parsed_3mf=SimpleNamespace(slots=[S(1, 39.0, filament_type="PLA", color_hex="#9B9EA0"), S(2, 4.4, filament_type="PLA", color_hex="#000000")]),
        ams_mapping=[],
        gcode=SimpleNamespace(layer_remaining_min={1: 180, 8: 143, 9: 140}, total_layers=60, filament_ids=[]),
    )
    trays = {"0:0": {"tray_type": "PLA", "hex": "#000000"}, "0:1": {"tray_type": "PLA", "hex": "#9B9EA0"}}
    nxt = _next_color_change(sess, {"current_layer": 8, "ams_trays": trays}, 141, True)
    assert nxt["total_min"] == 180 and nxt["total_layers"] == 60
    # the whole job (also the change already done), with target slot and colour for every entry
    assert [(c["layer"], c["slot_label"], c["color"]) for c in nxt["schedule"]] == [(8, "A1", "#000000"), (9, "A2", "#9B9EA0")]
