"""v8.3.15: phone statistics (computeMobStats, run in Node) and colour-change pace calibration."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _stats_js() -> str:
    html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    m = re.search(r"// <mob-stats>.*?\n(.*?)// </mob-stats>", html, re.S)
    assert m, "mob-stats block missing"
    return m.group(1)


def _run(prints, spools, period, now_iso):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    code = _stats_js() + f"\nconst r = computeMobStats({json.dumps(prints)}, {json.dumps(spools)}, {period}, Date.parse({json.dumps(now_iso)}));\nprocess.stdout.write(JSON.stringify(r));"
    out = subprocess.run([node, "-e", code], capture_output=True, text=True, timeout=20, env={"TZ": "Europe/Warsaw", "PATH": "/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


P = [
    # 2026-12-01 (Tue) 10:00 local = 09:00 UTC
    {"id": 1, "title": "A", "status": "completed", "completed_at": "2026-12-01 09:00:00", "filament_grams": 49.31, "cost_pln": 3.0,
     "energy_cost_pln": 0.5, "energy_kwh": 0.6, "duration_seconds": 7200, "purge_grams": 14.14,
     "slot_breakdown": [{"grams": 42.53, "filament_type": "PLA", "spool_name": "PLA Matte Ash Gray", "color": "#9B9EA0"},
                        {"grams": 5.15, "filament_type": "PLA", "spool_name": "PLA Basic Black", "color": "#000000"},
                        {"grams": 1.63, "filament_type": "PETG", "spool_name": "PETG Basic Black", "color": "#000000"}]},
    # 2026-11-30 (Mon) 21:00 local, failed
    {"id": 2, "title": "B", "status": "failed", "completed_at": "2026-11-30 20:00:00", "filament_grams": 7.1, "cost_pln": 0.4,
     "duration_seconds": 860, "slot_breakdown": [{"grams": 7.1, "filament_type": "PLA", "spool_name": "PLA Matte Ash Gray", "color": "#9B9EA0"}]},
    # 2026-11-29, no breakdown
    {"id": 3, "title": "C", "status": "cancelled", "completed_at": "2026-11-29 12:00:00", "filament_grams": 10.0, "filament_type": "PETG",
     "filament_color": "#000000", "duration_seconds": 600},
    # 2026-11-10: outside 7 / inside 30 days
    {"id": 4, "title": "D", "status": "completed", "completed_at": "2026-11-10 12:00:00", "filament_grams": 100.0, "cost_pln": 6.0, "duration_seconds": 3600},
    {"id": 5, "title": "running", "status": "printing", "started_at": "2026-12-01 10:00:00", "filament_grams": 999},
]
S = [
    {"id": 1, "remaining_g": 334.1, "cost_per_kg": 60, "is_refill": True},
    {"id": 2, "remaining_g": 650, "cost_per_kg": 80},
    {"id": 3, "remaining_g": 1000, "archived": True},
]


def test_period_totals_and_breakdowns() -> None:
    r = _run(P, S, 7, "2026-12-01T12:00:00Z")
    assert r["count"] == 3 and (r["completed"], r["failed"], r["cancelled"]) == (1, 1, 1)
    assert r["success_pct"] == 33.3
    assert round(r["grams"], 2) == 66.41 and round(r["failed_g"], 2) == 17.1
    assert round(r["waste_g"], 2) == 14.14 and round(r["waste_pct"], 1) == round(14.14 / 66.41 * 100, 1)
    assert round(r["hours"], 3) == round((7200 + 860 + 600) / 3600, 3)
    top = r["by_color"][0]
    assert top["name"] == "PLA Matte Ash Gray" and round(top["grams"], 2) == 49.63  # 42.53 + 7.1
    mats = {m["material"]: round(m["grams"], 2) for m in r["by_material"]}
    assert mats == {"PLA": 54.78, "PETG": 11.63}
    assert r["longest"]["id"] == 1 and r["heaviest"]["id"] == 1
    # local days: Tue 10:00, Mon 21:00, Sun 13:00 -> Monday-first weekday index 1, 0, 6
    assert r["by_weekday"][1] == 1 and r["by_weekday"][0] == 1 and r["by_weekday"][6] == 1
    assert r["by_hour"][10] == 1 and r["by_hour"][21] == 1 and r["by_hour"][13] == 1
    assert r["streak_now"] == 3 and r["streak_best"] == 3 and r["active_days"] == 3
    # inventory ignores archived spools
    assert r["spools_active"] == 2 and round(r["stock_g"], 1) == 984.1 and r["refill_spools"] == 1
    assert round(r["stock_value"], 2) == round(334.1 / 1000 * 60 + 650 / 1000 * 80, 2)


def test_previous_period_trend_and_all_time() -> None:
    r30 = _run(P, S, 30, "2026-12-01T12:00:00Z")
    assert r30["count"] == 4 and round(r30["grams"], 2) == 166.41
    r7 = _run(P, S, 7, "2026-12-08T12:00:00Z")  # next week: nothing printed, previous week had 66.41 g
    assert r7["count"] == 0 and r7["trend_pct"] == -100  # 0 g this week vs 66 g the week before
    r7b = _run(P, S, 7, "2026-12-02T12:00:00Z")
    assert r7b["trend_pct"] is None or isinstance(r7b["trend_pct"], int)
    rall = _run(P, S, 0, "2026-12-01T12:00:00Z")
    assert rall["count"] == 4 and rall["trend_pct"] is None
    assert rall["streak_now"] == 3  # still alive today


def test_colours_merge_by_spool_identity() -> None:
    prints = [
        {"id": 1, "status": "completed", "completed_at": "2026-12-01 09:00:00", "filament_grams": 30,
         "slot_breakdown": [{"grams": 10, "spool_id": 1, "color": "#000000"}, {"grams": 20, "spool_id": 2, "color": "#000000"}]},
        {"id": 2, "status": "completed", "completed_at": "2026-12-01 10:00:00", "filament_grams": 5,
         "slot_breakdown": [{"grams": 5, "spool_name": "Bambu Lab PLA Basic Black", "color": "#000000"}]},
    ]
    spools = [
        {"id": 1, "material": "PLA", "subtype": "Basic", "color_name": "Black", "hex": "#000000", "remaining_g": 10, "archived": True},
        {"id": 2, "material": "PLA", "subtype": "Basic", "color_name": "Black", "hex": "#000000", "remaining_g": 900},
    ]
    r = _run(prints, spools, 30, "2026-12-01T12:00:00Z")
    assert len(r["by_color"]) == 1 and r["by_color"][0]["name"] == "PLA Basic Black" and r["by_color"][0]["grams"] == 35


def test_empty_history() -> None:
    r = _run([], [], 30, "2026-12-01T12:00:00Z")
    assert r["count"] == 0 and r["success_pct"] is None and r["streak_best"] == 0 and r["per_week_g"] == 0


def test_pace_factor_counts_only_running_time() -> None:
    from backend.printer_hub import ActivePrintSession, PrinterHub

    hub = PrinterHub()
    sess = ActivePrintSession()
    hub._active_session = sess
    st = hub.state
    st.update(gcode_state="RUNNING", remaining_minutes=120, current_layer=5)
    hub._update_pace(sess, now_mono=1000.0)
    assert hub.pace_factor() == 1.0
    # 10 slicer minutes pass in 12 real minutes -> the print is 20 % slower than estimated
    st.update(remaining_minutes=110)
    hub._update_pace(sess, now_mono=1000.0 + 12 * 60)
    assert hub.pace_factor() == 1.2
    # a 30-minute pause does not count
    st.update(gcode_state="PAUSE")
    hub._update_pace(sess, now_mono=1000.0 + 42 * 60)
    st.update(gcode_state="RUNNING")
    hub._update_pace(sess, now_mono=1000.0 + 42 * 60 + 1)
    st.update(remaining_minutes=100)
    hub._update_pace(sess, now_mono=1000.0 + 42 * 60 + 12 * 60)
    assert abs(hub.pace_factor() - (24 * 60 + 1) / 60 / 20) < 0.01
    # the printer re-estimates upwards (e.g. speed changed): calibration restarts
    st.update(remaining_minutes=150)
    hub._update_pace(sess, now_mono=5000.0)
    assert hub.pace_factor() == 1.0
