"""v8.3.7 regressions: non-Bambu drivers must not open phantom print sessions or split one print in two."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _mock_printers import Mock  # noqa: E402

from backend.drivers import create_printer_driver  # noqa: E402


def _status(kind: str, state: dict) -> object:
    m = Mock(kind)
    try:
        m.state.update(state)
        drv = create_printer_driver(kind, f"127.0.0.1:{m.port}", timeout_sec=2.0)
        return asyncio.run(drv.get_status())
    finally:
        m.close()


def test_prusalink_busy_without_job_is_idle_not_a_print() -> None:
    st = {"printer": {"state": "BUSY", "temp_nozzle": 25, "temp_bed": 25}}
    assert _status("prusalink", {"status": st}).state == "IDLE"  # homing / calibration
    st_att = {"printer": {"state": "ATTENTION"}}
    assert _status("prusalink", {"status": st_att}).state == "IDLE"
    # with an active job BUSY keeps meaning "preparing the print"
    job = {"id": 7, "progress": 0, "state": "BUSY", "file": {"name": "benchy.bgcode"}}
    assert _status("prusalink", {"status": {"printer": {"state": "BUSY"}}, "job": job}).state == "PREPARE"


def test_octoprint_resuming_stays_in_the_same_print() -> None:
    printer = {"state": {"text": "Resuming", "flags": {"resuming": True, "operational": True}}, "temperature": {}}
    job = {"job": {"file": {"name": "part.gcode"}}, "progress": {"completion": 40.0}}
    assert _status("octoprint", {"printer": printer, "job": job}).state == "RUNNING"


def test_octoprint_starting_with_job_is_prepare_and_idle_stays_idle() -> None:
    printer = {"state": {"text": "Starting", "flags": {"operational": True}}, "temperature": {}}
    job = {"job": {"file": {"name": "part.gcode"}}, "progress": {"completion": 0.0}}
    assert _status("octoprint", {"printer": printer, "job": job}).state == "PREPARE"
    idle = {"state": {"text": "Operational", "flags": {"operational": True, "ready": True}}, "temperature": {}}
    assert _status("octoprint", {"printer": idle, "job": {}}).state == "IDLE"


def test_moonraker_startup_is_not_a_print() -> None:
    from backend.drivers.moonraker_driver import MOONRAKER_STATE_MAP

    assert MOONRAKER_STATE_MAP["startup"] == "IDLE"
