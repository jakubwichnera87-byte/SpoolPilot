import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.printer_hub import ActivePrintSession, _calc_bed_cooldown_progress, _is_completed_on_idle


def _isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_mod._DB_INITIALIZED = False
    asyncio.run(db_mod.init_db())
    return db_mod, main_mod


def test_bed_cooldown_progress_math():
    assert _calc_bed_cooldown_progress(0.0, 65.0, 35.0) == 0
    assert _calc_bed_cooldown_progress(65.0, 65.0, 35.0) == 0
    assert _calc_bed_cooldown_progress(50.0, 65.0, 35.0) == 50
    assert _calc_bed_cooldown_progress(36.0, 65.0, 35.0) == 97
    assert _calc_bed_cooldown_progress(35.0, 65.0, 35.0) == 100
    assert _calc_bed_cooldown_progress(30.0, 65.0, 35.0) == 100
    # PETG 75°C -> 35°C at 55°C = 50%
    assert _calc_bed_cooldown_progress(55.0, 75.0, 35.0) == 50


def test_is_completed_on_idle_handles_missed_finish_frames_safely():
    # Direct RUNNING -> IDLE at 98% (missed brief FINISH packet)
    assert _is_completed_on_idle(ActivePrintSession(max_progress=98, max_layer=24, total_layers=25), {}) is True
    # Last layer reached at 92%
    assert _is_completed_on_idle(ActivePrintSession(max_progress=92, max_layer=25, total_layers=25), {}) is True
    # 95% with both heaters turned off
    assert _is_completed_on_idle(
        ActivePrintSession(max_progress=95, max_layer=24, total_layers=25),
        {"nozzle_target": 0.0, "bed_target": 0.0},
    ) is True
    # Genuine mid-print cancel/abort must remain failed!
    assert _is_completed_on_idle(
        ActivePrintSession(max_progress=45, max_layer=10, total_layers=25),
        {"nozzle_target": 0.0, "bed_target": 0.0},
    ) is False
    # 95% while heaters are still actively heating -> NOT assumed finished
    assert _is_completed_on_idle(
        ActivePrintSession(max_progress=95, max_layer=24, total_layers=25),
        {"nozzle_target": 220.0, "bed_target": 65.0},
    ) is False


def test_bed_cooldown_watch_custom_target_progress_and_persist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _db, main_mod = _isolate(tmp_path, monkeypatch)
    import backend.core as core_mod

    with TestClient(main_mod.app) as client:
        hub = core_mod.hub
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 65.0
        hub._bed_cooldown_start_c = 65.0

        # Set custom cooldown target 45°C and arm watch
        res = client.post(
            "/api/printer/bed-cooldown-watch",
            json={"arm": True, "target_c": 45.0, "persist_default": True},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["armed"] is True
        assert body["target_c"] == 45.0
        assert body["start_c"] == 65.0
        assert body["progress_pct"] == 0

        # Bed cools halfway (55°C between 65°C and 45°C -> 50%)
        hub.state["bed_temp"] = 55.0
        asyncio.run(hub._check_bed_cooldown())
        assert hub.state["bed_cooldown_waiting"] is True
        assert hub.state["bed_cooldown_progress_pct"] == 50

        # Bed reaches target (44.8°C <= 45°C -> 100% and disarms)
        hub.state["bed_temp"] = 44.8
        asyncio.run(hub._check_bed_cooldown())
        assert hub.state["bed_cooldown_waiting"] is False
        assert hub.state["bed_cooldown_progress_pct"] == 100

        # Verify persisted default in dashboard settings
        dash = client.get("/api/dashboard").json()
        assert dash["settings"]["bed_cooled_temp_c"] == 45.0
