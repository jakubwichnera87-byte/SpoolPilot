"""v8.3.10: colour-change countdown + attaching during PREPARE must not inherit the previous job's progress."""

from __future__ import annotations

import zipfile
from pathlib import Path
from types import SimpleNamespace

from backend.threemf import FilamentSlotEstimate as S
from backend.threemf import extract_color_changes

# Shape of a real A1 mini G-code (Bambu Studio): "; CHANGE_LAYER", "M73 L<n>", "M73 P.. R..", T<n>, T1000, M73.2
GCODE = """; HEADER
M73 P0 R176
M73.2   R1.0 ;Reset left time magnitude
T1000
T2
T0
; CHANGE_LAYER
M73 L1
G1 X1 E1
M73 P3 R170
; CHANGE_LAYER
M73 L2
M73 P5 R150
M620 S2A
T2
M621 S2A
G1 X2 E1
; CHANGE_LAYER
M73 L3
M73 P9 R143
T0
T255
M73 P50 R60
T1
"""


def _make_3mf(tmp_path: Path) -> Path:
    f = tmp_path / "job.gcode.3mf"
    with zipfile.ZipFile(f, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", GCODE)
    return f


def test_extract_color_changes_real_format(tmp_path) -> None:
    ch = extract_color_changes(_make_3mf(tmp_path), 1)
    # start-up T2/T0 (layer 0) are not changes; T1000 / T255 are not filaments; M73.2 R1.0 is ignored
    assert ch == [
        {"layer": 2, "tool": 2, "remaining_min": 150},
        {"layer": 3, "tool": 0, "remaining_min": 143},
        {"layer": 3, "tool": 1, "remaining_min": 60},
    ]


def test_extract_color_changes_without_gcode(tmp_path) -> None:
    f = tmp_path / "x.3mf"
    with zipfile.ZipFile(f, "w") as zf:
        zf.writestr("3D/3dmodel.model", "<model/>")
    assert extract_color_changes(f, 1) == []


def test_next_color_change_countdown() -> None:
    from backend.main import _next_color_change

    sess = SimpleNamespace(
        color_changes=[{"layer": 8, "tool": 1, "remaining_min": 143}, {"layer": 9, "tool": 0, "remaining_min": 140}],
        parsed_3mf=SimpleNamespace(slots=[S(1, 39.0, filament_type="PLA", color_hex="#9B9EA0"), S(2, 4.4, filament_type="PLA", color_hex="#000000")]),
        ams_mapping=[],
    )
    trays = {"0:0": {"tray_type": "PLA", "hex": "#000000"}, "0:1": {"tray_type": "PLA", "hex": "#9B9EA0"}}
    st = {"current_layer": 3, "ams_trays": trays}
    nxt = _next_color_change(sess, st, 170, True)
    assert nxt["minutes"] == 27 and nxt["layer"] == 8 and nxt["filament"] == 2
    assert nxt["slot_label"] == "A1" and nxt["color"] == "#000000" and nxt["remaining_changes"] == 2
    # after the first change: next one
    st["current_layer"] = 8
    assert _next_color_change(sess, st, 141, True)["minutes"] == 1
    # past all changes (schedule still preserved so timeline bar stays visible)
    st["current_layer"] = 20
    done = _next_color_change(sess, st, 90, True)
    assert done["minutes"] is None and done["remaining_changes"] == 0 and len(done["schedule"]) == 2
    # single-colour job / not printing
    assert _next_color_change(SimpleNamespace(color_changes=[], parsed_3mf=None), st, 90, True) is None
    assert _next_color_change(sess, {"current_layer": 3}, 170, False) is None


def _client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from backend import main as main_mod

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = tmp_path / "_no_bambuddy"
    return TestClient(main_mod.app), main_mod


def test_stale_full_progress_from_attach_is_dropped(tmp_path, monkeypatch) -> None:
    from backend.printer_hub import ActivePrintSession

    client, main_mod = _client(tmp_path, monkeypatch)
    with client:
        hub = main_mod.hub
        prev_sess, prev_state = hub._active_session, dict(hub.state)
        # session attached while the printer still reported the previous job (100 %, layer 70/70)
        sess = ActivePrintSession(max_progress=100, max_layer=70, notified_milestones={25, 50, 75})
        try:
            hub._active_session = sess
            hub.state.update(gcode_state="RUNNING", progress_pct=4, current_layer=1, total_layers=70, subtask_name="", gcode_file="")
            client.portal.call(hub._update_active_session_metrics)
            assert sess.max_progress == 4 and sess.max_layer == 1  # cancelling now charges ~4 %, not 100 %
            # a genuine late print is untouched
            hub.state.update(progress_pct=97, current_layer=69)
            client.portal.call(hub._update_active_session_metrics)
            hub.state.update(progress_pct=98, current_layer=70)
            client.portal.call(hub._update_active_session_metrics)
            assert sess.max_progress == 98 and sess.max_layer == 70
        finally:
            hub._active_session = prev_sess
            hub.state.clear()
            hub.state.update(prev_state)
