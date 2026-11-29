"""Regression tests for the v8.3.6 stable fixes (energy tariff prorating, Tuya power units, CSV formula
injection, label-scanner sanity limits)."""

from __future__ import annotations

import csv
import io
import sys
import types
from datetime import datetime

from backend import backup_sync, label_scanner, notifier
from backend.smart_plug import SmartPlugManager

NIGHT = {
    "energy_cost_per_kwh": "1.00",
    "energy_night_rate_kwh": "0.50",
    "energy_night_tariff_enabled": "true",
    "energy_night_start": "22:00",
    "energy_night_end": "06:00",
}


def test_average_rate_prorates_across_tariff_boundary() -> None:
    # 4 h print 20:00 -> 24:00: two hours day (1.00) + two hours night (0.50) = 0.75 average.
    rate = notifier.get_average_energy_rate(
        NIGHT, 4 * 3600, datetime(2026, 11, 30, 0, 0)
    )
    assert abs(rate - 0.75) < 0.01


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


def test_tuya_dps19_is_always_deciwatts() -> None:
    assert _tuya_watts({"1": True, "19": 100}) == 10.0  # idle printer, not 100 W
    assert _tuya_watts({"1": True, "19": 1250}) == 125.0
    assert (
        _tuya_watts({"1": True, "5": 900}) == 90.0
    )  # legacy DPS 5 heuristic unchanged
    assert _tuya_watts({"1": True, "5": 95}) == 95.0


def test_csv_cells_are_formula_safe() -> None:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, delimiter=";")
    backup_sync._safe_writerow(
        w,
        [
            '=HYPERLINK("http://x")',
            "+1",
            "-cmd",
            "@SUM(A1)",
            "\tx",
            "Benchy",
            -5,
            3.5,
            None,
        ],
    )
    row = next(csv.reader(io.StringIO(buf.getvalue()), delimiter=";"))
    assert row[:6] == [
        '\'=HYPERLINK("http://x")',
        "'+1",
        "'-cmd",
        "'@SUM(A1)",
        "'\tx",
        "Benchy",
    ]
    assert row[6:] == ["-5", "3.5", ""]  # numbers untouched


def test_label_scanner_rejects_implausible_values() -> None:
    out = label_scanner.enrich_scanned_spool(
        {
            "brand": "Generic",
            "material": "PLA",
            "initial_grams": 1e9,
            "nozzle_temp_min": 2100,
            "nozzle_temp_max": 2300,
            "bed_temp": 600,
        }
    )
    assert out["initial_grams"] == 1000.0
    assert 150 <= out["nozzle_temp_min"] <= out["nozzle_temp_max"] <= 450
    assert 0 <= out["bed_temp"] <= 150
    ok = label_scanner.enrich_scanned_spool(
        {
            "brand": "Generic",
            "material": "PETG",
            "initial_grams": 750,
            "nozzle_temp_min": 230,
            "nozzle_temp_max": 250,
            "bed_temp": 80,
        }
    )
    assert (
        ok["initial_grams"],
        ok["nozzle_temp_min"],
        ok["nozzle_temp_max"],
        ok["bed_temp"],
    ) == (750.0, 230, 250, 80)
