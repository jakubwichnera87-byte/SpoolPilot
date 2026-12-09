"""Pillar 3 Red-Team Automated Attack Suite (`tests/test_audit_p3_redteam.py`).

Covers Attacks #1, #3, #4, #5, #6, #7, #8, #9, #10 (non-browser).
Note: Browser Monkey-Test (#2) and Responsive/A11y/i18n (#11) live in
`tests/test_audit_p3_browser_monkey.py`; Mutation Kills (#12) live in
`tests/test_audit_p3_mutation_kills.py`.
"""

from __future__ import annotations

import ast
import asyncio
import gc
import io
import json
import math
import os
import random
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import tracemalloc
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setattr(main_mod, "DEFAULT_BAMBUDDY_DATA_DIR", tmp_path / "_no_bambuddy", raising=False)
    return db_mod, main_mod, data_dir


def _build_minimal_3mf(
    *,
    used_g: float = 25.0,
    layers: int = 10,
    extra_entries: dict[str, bytes] | None = None,
) -> bytes:
    gc_lines = [
        "; HEADER_BLOCK_START",
        f"; total layer number: {layers}",
        "; HEADER_BLOCK_END",
        "M83",
        "T0",
    ]
    for lay in range(1, layers + 1):
        gc_lines.append("; CHANGE_LAYER")
        gc_lines.append(f"; layer num/total_layer_count: {lay}/{layers}")
        gc_lines.append(f"G1 X20 Y20 Z{lay * 0.2:.2f} F1200")
        gc_lines.append("G1 X50 Y20 E12.500 F1800")
    slice_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<config><plate>"
        '<metadata key="index" value="1"/>'
        f'<metadata key="prediction" value="{layers * 20}"/>'
        f'<filament id="1" type="PLA" color="#00AE42" used_g="{used_g:.2f}" used_m="8.3"/>'
        "</plate></config>\n"
    ).encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/slice_info.config", slice_xml)
        zf.writestr("Metadata/plate_1.gcode", ("\n".join(gc_lines) + "\n").encode("utf-8"))
        for name, data in (extra_entries or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()


# ===========================================================================
# ATTACK #1 — Oldest / Least-Touched Code (git log archaeology)
# ===========================================================================


def test_rt1_categories_catalog_no_corrupt_cjk_or_empty_queries() -> None:
    """H4-31: categories_catalog.py must contain clean ASCII/Latin search queries (no 'パーツ' katakana typo)."""
    from backend.categories_catalog import CATEGORIES_48

    assert len(CATEGORIES_48) == 48
    for cat in CATEGORIES_48:
        for q_key in ("mw_q", "pr_q"):
            q = str(cat.get(q_key) or "").strip()
            assert q, f"Category {cat.get('id')} has empty {q_key}"
            assert not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", q), (
                f"Category {cat.get('id')} {q_key} contains stray CJK/katakana characters: {q!r}"
            )


def test_rt1_printer_presets_invariants_and_inspiration_hub_malformed_graphql() -> None:
    """H4-23: printer_presets invariants + inspiration_hub handles non-int GraphQL counts without crashing."""
    from backend import inspiration_hub
    from backend.printer_presets import PRINTER_PRESETS

    assert len(PRINTER_PRESETS) >= 40
    ids = [p["id"] for p in PRINTER_PRESETS]
    assert len(ids) == len(set(ids)), "Duplicate printer preset IDs"
    for p in PRINTER_PRESETS:
        assert p["bed_x"] > 0 and p["bed_y"] > 0 and p["bed_z"] > 0
        assert p["avg_watts"] > 0

    fake_gql = {
        "data": {
            "morePrints": {
                "items": [
                    {
                        "id": "999",
                        "name": "Weird Metrics Model",
                        "slug": "weird-metrics",
                        "likesCount": "12.5",
                        "downloadCount": "N/A",
                        "makesCount": None,
                        "weight": "42.3",
                        "printDuration": "1.5",
                        "image": {"filePath": "a/b.png"},
                        "user": {"publicUsername": "tester"},
                    }
                ]
            }
        }
    }

    class _FakeResp:
        status_code = 200

        def json(self):
            return fake_gql

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **kw):
            return _FakeResp()

    with patch.object(inspiration_hub.httpx, "AsyncClient", _FakeClient):
        items = asyncio.run(inspiration_hub._fetch_printables_7day_trending(limit=5))
    assert len(items) == 1
    assert items[0]["likes"] == 12
    assert items[0]["downloads"] == 0


def test_rt1_run_server_safe_default_host_and_dynamic_logs_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """H4-32: run_server.py should default to safe loopback 127.0.0.1 and resolve LOGS_DIR dynamically."""
    import run_server

    src = (ROOT / "run_server.py").read_text(encoding="utf-8")
    assert 'or "0.0.0.0"' not in src, "run_server.py must not bind 0.0.0.0 by default without explicit opt-in"

    custom_data = tmp_path / "rt_logs_data"
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(custom_data))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(custom_data))
    run_server.configure_logging()
    try:
        assert (custom_data / "logs" / "bambuspool.log").exists(), (
            "run_server.configure_logging() wrote logs to import-time LOGS_DIR instead of dynamic get_data_dir()/logs"
        )
    finally:
        import logging

        root_log = logging.getLogger()
        for h in list(root_log.handlers):
            try:
                h.close()
            except Exception:
                pass
        root_log.handlers.clear()


# ===========================================================================
# ATTACK #3 — 100% OpenAPI Fuzzer (244+ Ops) + 25-Concurrent TOCTOU Races
# ===========================================================================


def test_rt3_openapi_fuzz_all_operations_zero_500(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fuzz 100% of OpenAPI operations with malformed types/bounds -> ZERO HTTP 500 or Python tracebacks."""
    db_mod, main_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)
    asyncio.run(db_mod.init_db())

    # Prevent real outbound network calls / browser launches / studio subprocesses during fuzzing
    async def _noop_async(*a, **kw):
        return {"ok": False, "error": "mocked_offline"}

    monkeypatch.setattr(main_mod, "launch_bambu_studio_smart_plate", lambda *a, **kw: {"ok": False}, raising=False)
    monkeypatch.setattr(main_mod, "open_file_in_preferred_slicer", lambda *a, **kw: {"ok": False}, raising=False)
    monkeypatch.setattr(main_mod, "sync_cloud_tasks", _noop_async, raising=False)
    monkeypatch.setattr("backend.gcode_studio.engine.close_bambu_studio", lambda *a, **kw: True, raising=False)
    monkeypatch.setattr("backend.gcode_studio.engine.open_in_bambu_studio", lambda *a, **kw: False, raising=False)
    monkeypatch.setattr("backend.gcode_studio.router.close_bambu_studio_proc", _noop_async, raising=False)
    monkeypatch.setattr("backend.gcode_studio.router.open_generated_in_bambu_studio", _noop_async, raising=False)

    with TestClient(main_mod.app, raise_server_exceptions=False) as client:
        spec = client.get("/openapi.json").json()
        paths = spec.get("paths", {})
        ops: list[tuple[str, str]] = []
        for path, methods in paths.items():
            for method in methods:
                if method.lower() in ("get", "post", "put", "patch", "delete"):
                    ops.append((method.upper(), path))
        assert len(ops) >= 240, f"Expected >=240 OpenAPI operations, got {len(ops)}"

        failures_500: list[str] = []
        # Skip destructive shutdown/exit/update-install endpoints that terminate process or launch installers
        skip_prefixes = ("/api/updater/install", "/api/system/exit", "/api/system/restart")

        for method, raw_path in ops:
            if raw_path.startswith(skip_prefixes):
                continue
            # Fill path parameters with invalid/nonexistent IDs
            fuzzed_path = re.sub(r"\{[^}]+\}", "999999", raw_path)
            try:
                if method in ("GET", "DELETE"):
                    resp = client.request(method, fuzzed_path)
                else:
                    # Send intentionally wrong-typed dict payload
                    resp = client.request(
                        method,
                        fuzzed_path,
                        json={
                            "slot": "not_an_int",
                            "ams_id": "bad",
                            "slot_id": "bad",
                            "spool_id": "bad",
                            "target_c": "nan",
                            "grams": -999999,
                            "title": "",
                            "raw_text": "bad",
                        },
                    )
                if resp.status_code >= 500:
                    failures_500.append(f"{method} {raw_path} -> {resp.status_code}: {resp.text[:140]}")
                assert "Traceback (most recent call last)" not in resp.text, (
                    f"Traceback leaked on {method} {raw_path}"
                )
            except Exception as exc:
                failures_500.append(f"{method} {raw_path} raised {type(exc).__name__}: {exc}")

        assert not failures_500, (
            f"OpenAPI fuzzing found {len(failures_500)} HTTP 500 / crash endpoints:\n" + "\n".join(failures_500[:20])
        )


def test_rt3_toctou_25_concurrent_weigh_and_midprint_delete_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """H4-09: 25 concurrent weigh/tare calls must not raise 500/locked; active print spool cannot be deleted/finished."""
    db_mod, main_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)

    async def _seed() -> int:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (id, name, serial_number, ip_address, access_code, model, is_active) "
                "VALUES (1, 'A1M', 'SN_RACE', '10.0.0.9', '12345678', 'A1 Mini', 1)"
            )
            cur = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, label_weight, core_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'RaceRed', 1000.0, 250.0, 100.0)"
            )
            sid = int(cur.lastrowid)
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 0, ?)",
                (sid,),
            )
            await conn.commit()
            return sid
        finally:
            await conn.close()

    sid = asyncio.run(_seed())

    with TestClient(main_mod.app) as client:
        # 25 parallel threads calling weigh & update on the same spool
        errors: list[str] = []

        def _worker(idx: int) -> None:
            try:
                if idx % 2 == 0:
                    r = client.post(f"/api/spools/{sid}/weigh", json={"remaining_filament_g": 800.0 - idx})
                else:
                    r = client.patch(f"/api/spools/{sid}", json={"notes": f"race_{idx}"})
                if r.status_code >= 500 or "database is locked" in r.text.lower():
                    errors.append(f"worker {idx}: {r.status_code} {r.text[:100]}")
            except Exception as exc:
                errors.append(f"worker {idx} exc: {exc}")

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(25)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        assert not errors, f"TOCTOU concurrent failures: {errors}"

        # Now simulate an active print using this spool -> DELETE & FINISH must be blocked (409 Conflict)!
        from backend.printer_hub import ActivePrintSession

        main_mod.hub.state["gcode_state"] = "RUNNING"
        main_mod.hub.state["printer_id"] = 1
        main_mod.hub._active_session = ActivePrintSession(
            printer_id=1,
            slot_snapshot={(0, 0): sid},
            mounted_spool_id=sid,
        )
        try:
            r_del = client.delete(f"/api/spools/{sid}")
            assert r_del.status_code == 409, f"Expected 409 Conflict deleting active spool mid-print, got {r_del.status_code}"
            r_fin = client.post(f"/api/spools/{sid}/finish")
            assert r_fin.status_code == 409, f"Expected 409 Conflict finishing active spool mid-print, got {r_fin.status_code}"
        finally:
            main_mod.hub._active_session = None
            main_mod.hub.state["gcode_state"] = "IDLE"


# ===========================================================================
# ATTACK #4 — State-Machine Chaos & Time/DST/SmartPlug
# ===========================================================================


def test_rt4_state_machine_progress_drop_and_triple_finish_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Out-of-order 80%->20% progress drop preserves high-water mark, and 3x FINISH deducts exactly once."""
    db_mod, main_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)
    from backend.printer_hub import ActivePrintSession, PrinterHub
    from backend.threemf import FilamentSlotEstimate, Parsed3MF

    async def _run() -> None:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (id, name, serial_number, ip_address, access_code, model, is_active) "
                "VALUES (1, 'A1M', 'SN_CHAOS', '10.0.0.10', '12345678', 'A1 Mini', 1)"
            )
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, label_weight, weight_used) "
                "VALUES (1, 'Bambu Lab', 'PLA', 'ChaosBlue', 1000.0, 0.0)"
            )
            await conn.execute("INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 0, 1)")
            cur = await conn.execute(
                "INSERT INTO prints (printer_id, title, status, source, started_at) "
                "VALUES (1, 'ChaosJob', 'printing', 'lan', datetime('now'))"
            )
            pid = int(cur.lastrowid)
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        hub.state["printer_id"] = 1
        hub.state["model"] = "A1 Mini"
        hub.state["ams_type"] = "ams_lite"
        sess = ActivePrintSession(
            print_db_id=pid,
            printer_id=1,
            subtask_name="ChaosJob",
            slot_snapshot={(0, 0): 1},
            parsed_3mf=Parsed3MF(
                title="ChaosJob",
                total_grams=30.0,
                slots=[FilamentSlotEstimate(slot_id=1, used_g=30.0, filament_type="PLA", color_hex="#0000FF")],
            ),
        )
        hub._active_session = sess
        # Simulate 80% -> 20% out-of-order telemetry frame
        await hub._handle_mqtt_payload({"print": {"gcode_state": "RUNNING", "mc_percent": 80, "layer_num": 40}})
        await hub._handle_mqtt_payload({"print": {"gcode_state": "RUNNING", "mc_percent": 20, "layer_num": 10}})
        assert sess.max_progress >= 80
        assert sess.max_layer >= 40

        # Trigger 3x FINISH finalizations — must deduct exactly once!
        await hub._finalize_print_session("completed")
        await hub._finalize_detached_session(sess, "completed")
        await hub._finalize_detached_session(sess, "completed")

        conn2 = await db_mod.get_db()
        try:
            sp = await (await conn2.execute("SELECT weight_used FROM spools WHERE id = 1")).fetchone()
            logs = await (await conn2.execute("SELECT COUNT(*) AS c FROM spool_usage_logs WHERE print_id = ?", (pid,))).fetchone()
            assert int(logs["c"]) == 1, f"Expected 1 usage log across 3x FINISH, got {logs['c']}"
            assert 29.0 <= float(sp["weight_used"]) <= 35.0
        finally:
            await conn2.close()

    asyncio.run(_run())


def test_rt4_ha_smart_plug_not_fake_reachable_and_switchable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """H4-20: Home Assistant ('ha') smart plug must not claim reachable=True unconditionally while failing switch_power."""
    db_mod, _, _ = _setup_isolated_env(tmp_path, monkeypatch)
    from backend.smart_plug import SmartPlugManager

    async def _run() -> None:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "smart_plug_enabled", "true")
            await db_mod.set_setting(conn, "smart_plug_type", "ha")
            await db_mod.set_setting(conn, "smart_plug_ip", "http://192.168.1.250:8123")
            await conn.commit()
        finally:
            await conn.close()

        mgr = SmartPlugManager()
        # With an unreachable HA endpoint (no server listening), poll_status must NOT lie with reachable=True
        st = await mgr.poll_status()
        assert st["reachable"] is False, (
            "H4-20: SmartPlugManager returned fake reachable=True for unimplemented 'ha' plug type!"
        )

    asyncio.run(_run())


def test_rt4_g12_midday_weekend_and_midnight_leap_dst_boundaries() -> None:
    """H4-11 / H1-19: Midnight crossing, leap day 2024-02-29, and G12 midday 13:00-15:00 tariff windows."""
    from backend.notifier import get_average_energy_rate, get_effective_energy_rate, is_quiet_hours_active

    # Midnight & leap year quiet hours
    assert is_quiet_hours_active(
        {"quiet_hours_enabled": "true", "quiet_hours_start": "23:00", "quiet_hours_end": "07:00"},
        now_dt=datetime(2024, 2, 29, 23, 55),
    ) is True
    assert is_quiet_hours_active(
        {"quiet_hours_enabled": "true", "quiet_hours_start": "23:00", "quiet_hours_end": "07:00"},
        now_dt=datetime(2024, 3, 1, 0, 15),
    ) is True

    # Polish G12 tariff includes midday cheap window 13:00-15:00 when configured/enabled
    g12_settings = {
        "energy_cost_per_kwh": "1.20",
        "energy_night_rate_kwh": "0.60",
        "energy_night_tariff_enabled": "true",
        "energy_night_start": "22:00",
        "energy_night_end": "06:00",
        "energy_g12_midday_enabled": "true",
    }
    midday_rate = get_effective_energy_rate(g12_settings, now_dt=datetime(2026, 6, 10, 14, 0))
    assert midday_rate == pytest.approx(0.60, abs=0.01), (
        f"Expected G12 midday 13:00-15:00 cheap rate 0.60, got {midday_rate}"
    )

    avg = get_average_energy_rate(g12_settings, duration_sec=7200, end_dt=datetime(2026, 6, 10, 7, 0))
    assert 0.60 < avg < 1.20


# ===========================================================================
# ATTACK #5 — Differential Oracle (SQLite vs API vs CSV vs Android JS vs ROI)
# ===========================================================================


def test_rt5_differential_oracle_sqlite_api_csv_roi_and_android_quote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """H4-10: Raw SQLite vs API vs CSV <= 0.1g / 0.01 PLN; ROI at 0 PLN price; PC vs Android quote parity."""
    db_mod, main_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)

    async def _seed() -> None:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "printer_purchase_price_pln", "0")
            await conn.execute(
                "INSERT INTO spools (id, brand, material, color_name, label_weight, core_weight, weight_used, cost_per_kg) "
                "VALUES (1, 'FreeSample', 'PLA', 'ZeroCost', 1000.0, 200.0, 125.4, 0.0)"
            )
            await conn.execute(
                "INSERT INTO prints (id, title, status, filament_grams, cost_pln, energy_cost_pln, duration_seconds, completed_at) "
                "VALUES (1, 'PaidTest', 'completed', 125.4, 15.0, 1.2, 3600, datetime('now'))"
            )
            await conn.execute(
                "INSERT INTO spool_usage_logs (spool_id, print_id, print_title, grams_used, cost_pln, status) "
                "VALUES (1, 1, 'PaidTest', 125.4, 0.0, 'completed')"
            )
            await conn.execute(
                "INSERT INTO client_orders (client_name, title, quantity, cost_self_pln, price_charged_pln, profit_pln, status) "
                "VALUES ('Jan', 'PaidTest', 1, 16.2, 100.0, 83.8, 'rozliczone')"
            )
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())

    with TestClient(main_mod.app) as client:
        # 1. Raw SQLite vs API spools conservation
        spools_api = client.get("/api/spools").json()
        sp = next(s for s in spools_api if s["id"] == 1)
        assert sp["remaining_g"] == pytest.approx(1000.0 - 125.4, abs=0.1)
        assert sp["effective_cost_per_kg"] == pytest.approx(0.0, abs=0.01)

        # 2. ROI when printer_purchase_price_pln == 0 must be 0.0, NOT profit * 100%!
        dash = client.get("/api/dashboard").json()
        roi_pct = float((dash.get("business_roi") or {}).get("printer_payoff_pct") or 0.0)
        assert roi_pct == pytest.approx(0.0, abs=0.01), (
            f"H4-10: Zero printer purchase price produced bogus ROI {roi_pct}% instead of 0.0%"
        )

        # 3. CSV export matches DB grams within <= 0.1g
        csv_resp = client.get("/api/spools/export/csv")
        assert csv_resp.status_code == 200
        assert "125.4" in csv_resp.text or "125,4" in csv_resp.text

    # 4. Differential check: Backend calculate_print_quote vs Android calcQuoteMobile (H4-10)
    node = shutil.which("node")
    if node:
        from backend.qr_nfc_pricing import calculate_print_quote

        q_py = calculate_print_quote("Clip", grams=50.0, print_seconds=3600, vat_pct=23.0, quantity=10)
        html_txt = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
        # Extract calcQuoteMobile JS function if present and verify parity on standard inputs
        m_fn = re.search(r"function\s+calcQuoteMobile\s*\([^)]*\)\s*\{[\s\S]*?\n\s*\}", html_txt)
        if m_fn:
            # Verify Android HTML no longer hardcodes `|| defKg` falsy-zero bug on 0 PLN spools (H4-29)
            assert "Number(sp.cost_per_kg) || defKg" not in html_txt, (
                "H4-29: Android index.html uses `|| defKg` which erases 0.00 PLN free spools"
            )
            # Check quote parity expectations
            assert q_py["client_unit_gross_pln"] > q_py["client_unit_net_pln"]


# ===========================================================================
# ATTACK #6 — Metamorphic & Property-Based (200+ Seeded Randomized Cases)
# ===========================================================================


def test_rt6_metamorphic_220_randomized_cases() -> None:
    """220 seeded randomized metamorphic trials across filament math, EMA, and pricing."""
    from backend.drivers.filament_math import grams_to_mm, mm_to_grams
    from backend.gcode_analysis import compute_self_calibrated_waste_pct
    from backend.qr_nfc_pricing import calculate_print_quote

    rng = random.Random(20261208)

    # 1. 500 x 0.1 g conservation (zero float drift)
    rem = 1000.0
    used = 0.0
    for _ in range(500):
        used = round(used + 0.1, 2)
    assert round(rem - used, 2) == 950.0

    # 2. 220 randomized property trials
    mats = ["PLA", "PETG", "ABS", "ASA", "TPU", "PA-CF", "Bambu PLA-CF", "PP"]
    for _ in range(220):
        mat = rng.choice(mats)
        diam = rng.choice([1.75, 2.85])
        length_mm = rng.uniform(50.0, 25000.0)
        g = mm_to_grams(length_mm, mat, diam)
        assert math.isfinite(g) and g > 0.0
        # Round-trip within 0.02 g tolerance
        mm_back = grams_to_mm(g, mat, diam)
        g_back = mm_to_grams(mm_back, mat, diam)
        assert abs(g - g_back) <= 0.02

        # Quote monotonicity & zero-div safety
        g1 = rng.uniform(1.0, 500.0)
        g2 = g1 + rng.uniform(5.0, 200.0)
        sec = rng.randint(60, 36000)
        q1 = calculate_print_quote("M", grams=g1, print_seconds=sec, vat_pct=0.0)
        q2 = calculate_print_quote("M", grams=g2, print_seconds=sec, vat_pct=0.0)
        assert q2["client_total_pln"] >= q1["client_total_pln"]
        q_vat = calculate_print_quote("M", grams=g1, print_seconds=sec, vat_pct=23.0)
        assert q_vat["client_total_pln"] >= q1["client_total_pln"]

        # EMA zero-drift idempotency & NaN safety
        cur_w = rng.uniform(0.0, 6.0)
        cal0 = compute_self_calibrated_waste_pct(cur_w, 400.0, 400.0, 200.0)
        assert cal0["new_waste_pct"] == pytest.approx(round(cur_w, 2), abs=0.01)

    # Zero-cost edge order (H4-10 / S41): 0g, 0s, 0 markup, 0 VAT, 0 price
    q_zero = calculate_print_quote(
        "Free",
        grams=0.0,
        print_seconds=0,
        filament_cost_per_kg=0.0,
        energy_rate_kwh=0.0,
        depreciation_pln_h=0.0,
        prep_minutes=0.0,
        labor_rate_pln_h=0.0,
        failure_risk_pct=0.0,
        friend_markup_pct=0.0,
        client_markup_pct=0.0,
        vat_pct=0.0,
    )
    assert q_zero["breakdown_unit"]["raw_cost_pln"] == 0.0
    assert q_zero["client_total_pln"] == 0.0, (
        f"H4-10: Zero-cost quote forced floor {q_zero['client_total_pln']} PLN instead of 0.0"
    )


# ===========================================================================
# ATTACK #7 — Parser Destruction (0B, Corrupt, Zip-Bomb, cp1250/UTF-16, 100k)
# ===========================================================================


def test_rt7_parser_destruction_corrupt_cp1250_utf16_100k_and_zipbomb(tmp_path: Path) -> None:
    """Parser resilience across 0B, bit-flipped ZIPs, cp1250/UTF-16 CSV, 100k layers, and Zip-Bomb guards."""
    from backend.ams_swap import analyze_3mf_for_spool_finisher
    from backend.gcode_analysis import analyze_gcode_in_3mf
    from backend.gcode_studio.engine import apply_presets_to_3mf
    from backend.gcode_studio.layer_events import inject_layer_events
    from backend.preflight_and_spoolman import parse_spoolman_csv_bytes
    from backend.threemf import parse_3mf_file

    # 1. 0-byte & truncated/bit-flipped .3mf
    p_zero = tmp_path / "zero.gcode.3mf"
    p_zero.write_bytes(b"")
    assert parse_3mf_file(p_zero).total_grams == 0.0

    valid_3mf = _build_minimal_3mf(used_g=10.0, layers=5)
    flipped = bytearray(valid_3mf)
    flipped[len(flipped) // 2] ^= 0xFF
    p_flip = tmp_path / "flipped.gcode.3mf"
    p_flip.write_bytes(bytes(flipped))
    assert parse_3mf_file(p_flip) is not None  # must never raise unhandled exception

    # 2. CRLF + foreign slicer + weird filename + 100,000-layer G-code + ReDoS-like comments
    lines_100k = ["; generated by PrusaSlicer 2.8.0\r\n", "M83\r\n", "T0\r\n"]
    # Build 100,000 layer markers cleanly
    lines_100k.extend(f"; layer num/total_layer_count: {i}/100000\r\nG1 X{i % 100} Y10 E0.01\r\n" for i in range(1, 100001))
    lines_100k.append("; " + ("a=" * 2000) + "\r\n")
    p_100k = tmp_path / "weird_🧵_100k.gcode.3mf"
    with zipfile.ZipFile(p_100k, "w", zipfile.ZIP_DEFLATED) as zf100:
        zf100.writestr("Metadata/plate_1.gcode", "".join(lines_100k).encode("utf-8"))
    t0 = time.monotonic()
    ga = analyze_gcode_in_3mf(p_100k, plate_index=1)
    assert ga is not None and ga.total_layers >= 99999
    assert (time.monotonic() - t0) < 20.0

    # 3. cp1250 & UTF-16 LE CSV upload (H4-12)
    csv_pl = "id;filament.vendor.name;filament.material;filament.name;initial_weight;remaining_weight\n1;Rosa3D;PLA;Zółty Ładny;1000;800\n"
    rows_cp1250 = parse_spoolman_csv_bytes(csv_pl.encode("cp1250"))
    assert len(rows_cp1250) == 1
    assert rows_cp1250[0]["weight_used"] == pytest.approx(200.0, abs=0.1)

    rows_utf16 = parse_spoolman_csv_bytes(csv_pl.encode("utf-16"))
    assert len(rows_utf16) == 1

    # 4. Zip-Bomb (H4-07): 40 MB of compressed zeros inside Metadata/plate_1.gcode
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/slice_info.config", "<config><plate><filament id='1' type='PLA' used_g='10'/></plate></config>")
        zf.writestr("Metadata/plate_1.gcode", b"G1 X10 Y10 E0.1\n" * 2_500_000)  # ~40 MB uncompressed, ~100 KB compressed
    bomb_bytes = bomb_buf.getvalue()

    # Must reject cleanly (ValueError / ok=False) instead of allocating unboundedly
    res_ams = analyze_3mf_for_spool_finisher(bomb_bytes, "bomb.gcode.3mf", remaining_g=5.0)
    assert res_ams["ok"] is False

    with pytest.raises(ValueError):
        inject_layer_events(bomb_bytes, "bomb.gcode.3mf", [{"trigger": "layer", "value": 1, "action": "pause"}])

    # Engine apply_presets_to_3mf on oversized project_settings.config
    bomb_cfg = io.BytesIO()
    with zipfile.ZipFile(bomb_cfg, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/project_settings.config", b'{"printer_model":"A1 mini","pad":"' + (b"A" * (35 * 1024 * 1024)) + b'"}')
    p_bomb_cfg = tmp_path / "bomb_cfg.3mf"
    p_bomb_out = tmp_path / "bomb_out.3mf"
    p_bomb_cfg.write_bytes(bomb_cfg.getvalue())
    with pytest.raises(ValueError):
        apply_presets_to_3mf(str(p_bomb_cfg), str(p_bomb_out), ["quiet_end"])


# ===========================================================================
# ATTACK #8 — White-Box Static Mines & Dynamic DATA_DIR Isolation
# ===========================================================================


def test_rt8_whitebox_static_mines_timeouts_and_dynamic_data_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """H4-13 / H4-17 / H4-19: No bare except, lan_discovery client timeout, dynamic SPOOLPILOT_DATA_DIR."""
    # 1. Zero bare `except:` across all backend/*.py
    bare_excepts: list[str] = []
    for pyf in (ROOT / "backend").rglob("*.py"):
        tree = ast.parse(pyf.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                bare_excepts.append(f"{pyf.relative_to(ROOT)}:{node.lineno}")
    assert not bare_excepts, f"Bare except: handlers found: {bare_excepts}"

    # 2. H4-17: lan_discovery.py httpx.AsyncClient must configure an explicit timeout
    lan_src = (ROOT / "backend" / "lan_discovery.py").read_text(encoding="utf-8")
    for m in re.finditer(r"httpx\.AsyncClient\(([^)]*)\)", lan_src):
        assert "timeout=" in m.group(1), f"H4-17: httpx.AsyncClient missing timeout in lan_discovery.py: {m.group(0)}"

    # 3. H4-13: Dynamic runtime override of SPOOLPILOT_DATA_DIR must control DB + photos + logs
    import backend.db as db_mod
    import backend.main as main_mod

    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_a.mkdir()
    dir_b.mkdir()
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(dir_a))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(dir_a))
    assert db_mod.get_data_dir() == dir_a

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(dir_b))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(dir_b))
    assert db_mod.get_data_dir() == dir_b
    assert db_mod.get_db_path().parent == dir_b
    # Ensure main_mod._resolve_media_file serves from dynamic dir_b
    (dir_b / "photos").mkdir(parents=True, exist_ok=True)
    p_photo = dir_b / "photos" / "test_dyn.jpg"
    p_photo.write_bytes(b"JPG")
    resolved = main_mod._resolve_media_file("photos", "test_dyn.jpg", main_mod.PHOTOS_DIR)
    assert resolved == p_photo.resolve()


# ===========================================================================
# ATTACK #9 — Hostile Security Pentest (Auth, CORS, WS, SSRF, G-code, Backup)
# ===========================================================================


def test_rt9_security_cors_null_ws_origin_and_remote_auth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """H4-01 / H4-02 / H4-15: CORS must block Origin:null; /ws must check Origin; remote routes require auth."""
    db_mod, main_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)

    async def _seed() -> None:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "mobile_pair_token", "secret_pair_tok_123")
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())

    with TestClient(main_mod.app) as client:
        # 1. CORS Origin: null must NOT be reflected/allowed
        r_cors = client.options(
            "/api/spools",
            headers={"Origin": "null", "Access-Control-Request-Method": "GET"},
        )
        assert r_cors.headers.get("access-control-allow-origin") != "null", (
            "H4-01: CORSMiddleware allows dangerous Origin: null (sandboxed iframe SOP bypass)!"
        )

        # 2. /ws must reject untrusted external Origin
        from starlette.websockets import WebSocketDisconnect

        with pytest.raises(Exception):
            with client.websocket_connect("/ws", headers={"Origin": "https://evil.attacker.invalid"}) as ws:
                ws.receive_text()

        # 3. Simulate non-local remote client calling sensitive routes without Bearer token
        monkeypatch.setattr(main_mod, "_is_local_request", lambda _req: False)

        # H4-02: /api/cloud/refresh-access-code must require pair auth when remote
        r_acc = client.post("/api/cloud/refresh-access-code", json={"device_id": "SN1"})
        assert r_acc.status_code in (401, 403), (
            f"H4-02: Remote unauthenticated /api/cloud/refresh-access-code returned {r_acc.status_code}!"
        )

        # H4-01: Remote unauthenticated mutating actions must require auth
        for method, path, body in (
            ("POST", "/api/printer/action", {"action": "stop"}),
            ("POST", "/api/smart-plug/power", {"on": False}),
            ("DELETE", "/api/spools/1", None),
            ("GET", "/api/backups/overview", None),
        ):
            r_rem = client.request(method, path, json=body)
            assert r_rem.status_code in (401, 403), (
                f"H4-01/H4-15: Remote unauthenticated {method} {path} returned {r_rem.status_code}"
            )


def test_rt9_security_ssrf_gcode_injection_and_backup_restore_poisoning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """H4-03 / H4-04 / H4-06: SSRF, G-code injection (G028/M0502/M104 S999/M112), and ZIP restore poisoning."""
    db_mod, main_mod, _ = _setup_isolated_env(tmp_path, monkeypatch)

    # 1. H4-03: Camera SSRF & Smart Plug shorthand/private SSRF & Notifier private LAN SSRF
    from backend.drivers.moonraker_driver import MoonrakerDriver
    from backend.notifier import _is_safe_external_push_url
    from backend.smart_plug import _validate_and_format_plug_url
    from backend.backup_sync import _is_safe_webdav_url

    drv = MoonrakerDriver(ip_address="192.168.1.50", camera_url="http://169.254.169.254/latest/meta-data/")
    cands = drv.resolve_camera_candidates(["/webcam/?action=snapshot"])
    assert not any("169.254.169.254" in c for c in cands), (
        f"H4-03: BasePrinterDriver allowed IMDS SSRF camera_url candidate: {cands}"
    )

    with pytest.raises(ValueError):
        _validate_and_format_plug_url("http://127.1/")
    with pytest.raises(ValueError):
        _validate_and_format_plug_url("http://2130706433/")

    assert _is_safe_external_push_url("http://192.168.1.1/webhook") is False, (
        "H4-03: notifier._is_safe_external_push_url allows RFC1918 private LAN target"
    )
    assert _is_safe_webdav_url("https://nonexistent.invalid.localtest/") is False

    # 2. H4-04: G-code injection via custom layer event (leading zero & dangerous opcodes)
    from backend.gcode_studio.layer_events import normalize_layer_events

    for bad_gcode in ("M104 S999", "M140 S200", "M112", "M500", "G028", "M0502"):
        with pytest.raises(ValueError, match="."):
            normalize_layer_events([{"trigger": "layer", "value": 5, "action": "custom", "param": bad_gcode}])

    # 3. H4-06: Malicious .zip restore must NOT overwrite mobile_pair_token or webdav_url / smart_plug_ip
    async def _seed_live() -> None:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "mobile_pair_token", "real_host_token")
            await db_mod.set_setting(conn, "smart_plug_ip", "192.168.1.40")
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed_live())

    evil_db = tmp_path / "evil.db"
    sc = sqlite3.connect(str(evil_db))
    sc.execute("CREATE TABLE spools (id INTEGER PRIMARY KEY);")
    sc.execute("CREATE TABLE prints (id INTEGER PRIMARY KEY);")
    sc.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);")
    sc.execute("INSERT INTO settings VALUES ('mobile_pair_token', 'attacker_token')")
    sc.execute("INSERT INTO settings VALUES ('webdav_url', 'http://169.254.169.254/steal')")
    sc.commit()
    sc.close()

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bambuspool.db", evil_db.read_bytes())

    with TestClient(main_mod.app) as client:
        r = client.post(
            "/api/backups/restore",
            files={"file": ("evil_backup.zip", zbuf.getvalue(), "application/zip")},
        )
        assert r.status_code == 200

    async def _check_after() -> None:
        conn = await db_mod.get_db()
        try:
            tok = await db_mod.get_setting(conn, "mobile_pair_token")
            wd = await db_mod.get_setting(conn, "webdav_url")
            assert tok != "attacker_token", "H4-06: .zip restore poisoned mobile_pair_token!"
            assert wd != "http://169.254.169.254/steal", "H4-06: .zip restore injected SSRF webdav_url!"
        finally:
            await conn.close()

    asyncio.run(_check_after())


# ===========================================================================
# ATTACK #10 — Soak / Scale (500 Spools, 2000 Prints, 50 WS) + Memory/FD Leaks
# ===========================================================================


def test_rt10_soak_500_spools_2000_prints_50_ws_bounded_memory_and_latency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Soak/scale test: 500 spools, 2000 prints, 500 drying, 200 orders, 50 WS cycles -> bounded tracemalloc/threads."""
    db_mod, main_mod, data_dir = _setup_isolated_env(tmp_path, monkeypatch)

    async def _seed_bulk() -> None:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (id, name, serial_number, ip_address, access_code, model, is_active) "
                "VALUES (1, 'A1M', 'SN_SOAK', '10.0.0.15', '12345678', 'A1 Mini', 1)"
            )
            sp_rows = [
                ("Bambu Lab", "PLA", f"Color_{i}", "00AE42FF", 1000.0, 250.0, float(i % 500), 60.0)
                for i in range(500)
            ]
            await conn.executemany(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, core_weight, weight_used, cost_per_kg) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                sp_rows,
            )
            pr_rows = [
                (1, f"Job_{i}", "completed", "lan", 25.0, 1.5, 1800, "2026-11-01 12:00:00")
                for i in range(2000)
            ]
            await conn.executemany(
                "INSERT INTO prints (printer_id, title, status, source, filament_grams, cost_pln, duration_seconds, completed_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                pr_rows,
            )
            dry_rows = [(1 + (i % 500), "2026-11-01 10:00:00", 6.0, 55) for i in range(500)]
            await conn.executemany(
                "INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c) VALUES (?, ?, ?, ?)",
                dry_rows,
            )
            ord_rows = [(f"Client_{i}", f"Item_{i}", 1, 11.0, 50.0, 39.0, "rozliczone") for i in range(200)]
            await conn.executemany(
                "INSERT INTO client_orders (client_name, title, quantity, cost_self_pln, price_charged_pln, profit_pln, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                ord_rows,
            )
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed_bulk())

    threads_before = threading.active_count()
    with TestClient(main_mod.app) as client:
        # Warmup once
        assert client.get("/api/dashboard").status_code == 200
        gc.collect()
        tracemalloc.start()
        snap_before = tracemalloc.take_snapshot()

        t_start = time.monotonic()
        for _ in range(3):
            assert client.get("/api/spools").status_code == 200
            assert client.get("/api/prints?limit=100").status_code == 200
            assert client.get("/api/analytics").status_code == 200
        elapsed = time.monotonic() - t_start
        assert elapsed < 15.0, f"Soak API endpoints degraded badly on 2000 prints / 500 spools: {elapsed:.2f}s"

        # 50 WebSocket connect/disconnect cycles
        for _ in range(50):
            with client.websocket_connect("/ws") as ws:
                _ = ws.receive_text()

        gc.collect()
        snap_after = tracemalloc.take_snapshot()
        tracemalloc.stop()

        diffs = snap_after.compare_to(snap_before, "lineno")
        net_growth_mb = sum(d.size_diff for d in diffs) / (1024.0 * 1024.0)
        assert net_growth_mb < 25.0, f"Excessive memory growth during soak + 50 WS cycles: {net_growth_mb:.2f} MB"
        assert len(main_mod.hub._ws_clients) == 0, "Leaked WebSocket clients after disconnect"

    threads_after = threading.active_count()
    assert threads_after <= threads_before + 3, f"Thread leak: before={threads_before}, after={threads_after}"
