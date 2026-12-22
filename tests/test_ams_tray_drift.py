"""Golden Fixture parity and regression tests for per-slot AMS % drift learning and mapping fixes."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.printer_hub import ActivePrintSession, PrinterHub
from backend.services.ams_tray_drift import (
    commit_tray_run_dry,
    effective_tray_drift_margin_g,
    tray_drift_key,
    update_tray_drift_from_print,
)

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "ams_tray_drift.json"
FIXTURE = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_ams_tray_drift_golden_fixture_keys():
    for case in FIXTURE["key_cases"]:
        assert (
            tray_drift_key(case["serial"], case["ams_id"], case["slot_id"], case["printer_id"])
            == case["expected"]
        )


def test_ams_tray_drift_golden_fixture_print_sequence():
    drift_map: dict = {}
    key = "03099A123456:0:2"
    for step in FIXTURE["print_sample_sequence"]["steps"]:
        drift_map, accepted = update_tray_drift_from_print(
            drift_map,
            serial_number="03099a123456",
            printer_id=1,
            ams_id=0,
            slot_id=2,
            start_pct=step["start_pct"],
            end_pct=step["end_pct"],
            actual_g=step["actual_g"],
            label_weight_g=step["label_weight_g"],
        )
        assert accepted is step["expected_accepted"], step["name"]
        rec = drift_map[key]
        assert rec["samples"] == step["expected_samples"], step["name"]
        assert rec["ema_error_g"] == pytest.approx(step["expected_ema_error_g"], abs=0.01), step["name"]
        assert rec["recommended_reserve_g"] == pytest.approx(step["expected_reserve_g"], abs=0.05), step["name"]


def test_ams_tray_drift_golden_fixture_run_dry():
    for case in FIXTURE["run_dry_cases"]:
        drift_map: dict = {}
        key = tray_drift_key("SER1", 0, 1, 1)
        drift_map, _ = commit_tray_run_dry(
            drift_map,
            serial_number="SER1",
            printer_id=1,
            ams_id=0,
            slot_id=1,
            last_pct=case["last_pct"],
            label_weight_g=case["label_weight_g"],
            retracted_by_tangle=case["retracted_by_tangle"],
        )
        rec = drift_map.get(key) or {}
        assert float(rec.get("run_dry_g", 0.0)) == pytest.approx(case["expected_run_dry_g"], abs=0.05), case["name"]
        eff, _ = effective_tray_drift_margin_g(5.0, drift_map, "SER1", 0, 1, 1, enabled=True)
        assert eff == pytest.approx(case["expected_effective_margin_when_base_5"], abs=0.05), case["name"]
        # Disabled toggle strictly falls back to base margin
        eff_off, learned_off = effective_tray_drift_margin_g(5.0, drift_map, "SER1", 0, 1, 1, enabled=False)
        assert eff_off == 5.0
        assert learned_off == 0.0


def test_printer_hub_run_dry_and_tangle_retraction_observer():
    hub = PrinterHub()
    hub.state["gcode_state"] = "RUNNING"
    hub.state["active_slot"] = {"ams_id": 0, "slot_id": 1}
    sess = ActivePrintSession(print_db_id=1, printer_id=1, ams_type="ams_lite")
    sess.active_trays_seen.append((0, 1))
    hub._active_session = sess

    # Active spool drops to 3%
    hub._observe_tray_drift_sample(0, 1, {"present": True, "remain": 3, "tray_uuid": "AABBCCDD11223344"})
    # 1 empty blip is not enough (debounce requires 2)
    hub._observe_tray_drift_sample(0, 1, {"present": False, "remain": -1})
    assert (0, 1) not in sess.pending_run_dries
    # 2nd consecutive empty triggers pending run-dry
    hub._observe_tray_drift_sample(0, 1, {"present": False, "remain": -1})
    assert sess.pending_run_dries[(0, 1)]["last_pct"] == 3
    assert sess.pending_run_dries[(0, 1)]["retracted"] is False

    # Same RFID spool returns and continues dropping to 2% -> tangle retraction!
    hub._observe_tray_drift_sample(0, 1, {"present": True, "remain": 2, "tray_uuid": "AABBCCDD11223344"})
    assert sess.pending_run_dries[(0, 1)]["retracted"] is True


@pytest.mark.asyncio
async def test_printer_hub_ams_mapping2_and_degenerate_zeros_rejected():
    hub = PrinterHub()
    hub.broadcast = AsyncMock()
    hub.state["printer_id"] = 1
    hub.state["printer_online"] = True
    hub.state["gcode_state"] = "RUNNING"
    sess = ActivePrintSession(print_db_id=1, printer_id=1, ams_type="ams")
    hub._active_session = sess

    # Degenerate all-zero dummy array must NOT overwrite mapping
    await hub._handle_mqtt_payload({"print": {"ams_mapping": [0, 0, 0, 0]}})
    assert hub.state.get("ams_mapping") != [0, 0, 0, 0]
    assert sess.ams_mapping == []

    # Structured ams_mapping2 (H2D/H2C) must decode into global tray indices
    await hub._handle_mqtt_payload(
        {
            "print": {
                "command": "project_file",
                "ams_mapping2": [
                    {"ams_id": 0, "slot_id": 2},
                    {"ams_id": 1, "slot_id": 1},
                    {"ams_id": 255, "slot_id": 0},
                ],
            }
        }
    )
    assert hub.state["ams_mapping"] == [2, 5, 254]
    assert sess.ams_mapping == [2, 5, 254]
