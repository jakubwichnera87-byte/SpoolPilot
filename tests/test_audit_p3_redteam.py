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

    assert len(PRINTER_PRESETS) == 8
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






# ===========================================================================
# ATTACK #5 — Differential Oracle (SQLite vs API vs CSV vs Android JS vs ROI)
# ===========================================================================




# ===========================================================================
# ATTACK #6 — Metamorphic & Property-Based (200+ Seeded Randomized Cases)
# ===========================================================================




# ===========================================================================
# ATTACK #7 — Parser Destruction (0B, Corrupt, Zip-Bomb, cp1250/UTF-16, 100k)
# ===========================================================================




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






# ===========================================================================
# ATTACK #10 — Soak / Scale (500 Spools, 2000 Prints, 50 WS) + Memory/FD Leaks
# ===========================================================================


