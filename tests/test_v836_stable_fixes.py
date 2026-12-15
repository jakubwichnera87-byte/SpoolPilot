"""Regression tests for the v8.3.6 stable fixes (energy tariff prorating, Tuya power units, CSV formula
injection, label-scanner sanity limits)."""

from __future__ import annotations

import csv
import io
import sys
import types
from datetime import datetime

import pytest

from backend import backup_sync, notifier

NIGHT = {
    "energy_cost_per_kwh": "1.00",
    "energy_night_rate_kwh": "0.50",
    "energy_night_tariff_enabled": "true",
    "energy_night_start": "22:00",
    "energy_night_end": "06:00",
}




def test_average_rate_single_window_matches_effective_rate() -> None:
    end = datetime(2026, 11, 29, 14, 0)
    assert notifier.get_average_energy_rate(
        NIGHT, 3600, end
    ) == notifier.get_effective_energy_rate(NIGHT, end)
    end_n = datetime(2026, 11, 29, 3, 0)
    assert notifier.get_average_energy_rate(
        NIGHT, 3600, end_n
    ) == notifier.get_effective_energy_rate(NIGHT, end_n)


def test_average_rate_handles_bad_durations_and_disabled_tariff() -> None:
    end = datetime(2026, 11, 29, 23, 0)
    for bad in (0, None, -50, float("nan"), float("inf"), "x"):
        assert notifier.get_average_energy_rate(
            NIGHT, bad, end
        ) == notifier.get_effective_energy_rate(NIGHT, end)
    flat = {"energy_cost_per_kwh": "1.20"}
    assert notifier.get_average_energy_rate(flat, 10 * 3600, end) == 1.2


def _tuya_watts(dps: dict) -> float:
    fake = types.ModuleType("tinytuya")

    class _Dev:
        def __init__(self, *_a, **_k) -> None:
            pass

        def set_version(self, *_a) -> None:
            pass

        def set_socketTimeout(self, *_a) -> None:
            pass

        def status(self) -> dict:
            return {"dps": dps}

    fake.OutletDevice = _Dev
    old = sys.modules.get("tinytuya")
    sys.modules["tinytuya"] = fake
    try:
        return SmartPlugManager()._poll_tuya_sync("192.168.1.5", "dev", "key")[
            "power_watts"
        ]
    finally:
        if old is None:
            sys.modules.pop("tinytuya", None)
        else:
            sys.modules["tinytuya"] = old








# --- QoL: "will this spool last?" warning + localized smart-plug notification ---------------------------------


def _fil(pr_state, spools):
    from backend.main import _compute_active_print_filament

    return _compute_active_print_filament(pr_state, [], spools, None, lang="en")


def test_active_filament_reports_shortfall_only_when_spool_is_too_light() -> None:
    spool = {"id": 1, "remaining_g": 40.0, "material": "PLA", "subtype": "", "color_name": "Red", "hex": "#ff0000"}
    st = {"gcode_state": "RUNNING", "progress_pct": 10, "remaining_minutes": 60, "estimated_job_grams": 100.0, "mounted_spool_id": 1}
    assert _fil(st, [spool])["shortfall_g"] == 60.0
    assert _fil(st, [spool])["runout_risk"] == "shortage"
    # 43g needed on 40g spool -> real shortage (after_print = -3g < 0)
    st["estimated_job_grams"] = 43.0
    r43 = _fil(st, [spool])
    assert r43["shortfall_g"] == 3.0
    assert r43["runout_risk"] == "shortage"
    # 38g needed on 40g spool -> after_print = 2g < 5g drift margin -> yellow risk (no shortfall)
    st["estimated_job_grams"] = 38.0
    r38 = _fil(st, [spool])
    assert r38["shortfall_g"] == 0.0
    assert r38["runout_risk"] == "risk"
    # enough filament / not printing -> safe, no warning
    st["estimated_job_grams"] = 30.0
    r30 = _fil(st, [spool])
    assert r30["shortfall_g"] == 0.0
    assert r30["runout_risk"] == "safe"
    st.update(gcode_state="FINISH", estimated_job_grams=100.0)
    assert _fil(st, [spool])["shortfall_g"] == 0.0




# --- Bug hunt round 2 -------------------------------------------------------------------------------------------


@pytest.fixture()
def isolated_client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from backend import main as main_mod

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("APPDATA", str(fake_home / "AppData" / "Roaming"))
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = tmp_path / "_no_bambuddy"
    with TestClient(main_mod.app) as client:
        yield client, main_mod


def test_restore_is_refused_while_printing(isolated_client) -> None:
    client, main_mod = isolated_client
    prev = main_mod.hub.state.get("gcode_state")
    main_mod.hub.state["gcode_state"] = "RUNNING"
    try:
        r = client.post("/api/backups/restore", files={"file": ("b.db", b"SQLite format 3\x00garbage")})
        assert r.status_code == 409
        assert "print is in progress" in r.json()["detail"]
    finally:
        main_mod.hub.state["gcode_state"] = prev






def test_backups_are_serialized(monkeypatch) -> None:
    import asyncio

    from backend import backup_sync

    active = {"n": 0, "max": 0}

    async def fake_locked(_inc, _cdir):
        active["n"] += 1
        active["max"] = max(active["max"], active["n"])
        await asyncio.sleep(0.02)
        active["n"] -= 1
        return {"ok": True}

    monkeypatch.setattr(backup_sync, "_run_backup_now_locked", fake_locked)
    monkeypatch.setattr(backup_sync, "_backup_lock", None)

    async def _go():
        await asyncio.gather(*(backup_sync.run_backup_now() for _ in range(4)))

    asyncio.run(_go())
    assert active["max"] == 1
