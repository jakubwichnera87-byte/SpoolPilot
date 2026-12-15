"""Regression tests for SpoolPilot v8.3.91 full-project bug audit (35 fixes across backend, G-code Studio, printer/cloud/FTPS, PC frontend, Android WebView/Java, and Stream Deck)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent






def test_pause_spool_swap_accepts_external_ams_id_and_undo_finish_validates_floats(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import main as main_mod

    # 1. PauseSpoolSwapRequest must accept External Spool (ams_id=255) and AMS HT (128)
    req_ext = main_mod.PauseSpoolSwapRequest(new_spool_id=2, ams_id=255, slot_id=0)
    assert req_ext.ams_id == 255
    req_ht = main_mod.PauseSpoolSwapRequest(new_spool_id=2, ams_id=128, slot_id=0)
    assert req_ht.ams_id == 128
    with pytest.raises(Exception):
        main_mod.PauseSpoolSwapRequest(new_spool_id=2, ams_id=42, slot_id=0)

    # 2. SpoolUndoFinishRequest must reject NaN, Infinity, and out-of-range waste_multiplier_pct
    for bad in (
        {"previous_weight_used_g": float("nan")},
        {"previous_weight_used_g": float("inf")},
        {"previous_waste_multiplier_pct": 99.0},
        {"previous_waste_multiplier_pct": -1.0},
    ):
        with pytest.raises(Exception):
            main_mod.SpoolUndoFinishRequest(**bad)

    ok_req = main_mod.SpoolUndoFinishRequest(previous_weight_used_g=120.5, previous_waste_multiplier_pct=3.5)
    assert ok_req.previous_weight_used_g == 120.5




def test_deleted_cloud_spools_schema_has_cloud_deleted_column(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod

    asyncio.run(db_mod.init_db())
    conn = sqlite3.connect(db_mod.get_db_path())
    cols = {r[1] for r in conn.execute("PRAGMA table_info(deleted_cloud_spools)").fetchall()}
    conn.close()
    assert "cloud_deleted" in cols




def test_wait_for_finalizations_does_not_cancel_slow_task():
    from backend.printer_hub import PrinterHub

    async def _run():
        hub = PrinterHub()
        completed = False

        async def _slow():
            nonlocal completed
            await asyncio.sleep(0.15)
            completed = True

        t = asyncio.create_task(_slow())
        hub._finalizing_tasks.add(t)
        t.add_done_callback(hub._finalizing_tasks.discard)

        await hub.wait_for_finalizations(timeout=0.03)
        assert not t.cancelled()
        await t
        assert completed is True

    asyncio.run(_run())






def test_auto_restore_ams_refill_spoof_guards_printer_id_and_failure(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend.printer_hub import PrinterHub

    async def _run():
        await db_mod.init_db()
        spoof_json = json.dumps({
            "active": True,
            "auto_restore_on_finish": True,
            "printer_id": 1,
            "backup_ams_id": 0,
            "backup_slot_id": 1,
            "orig_type": "PLA",
            "orig_color": "FF0000FF",
        })
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "ams_refill_spoof_state", spoof_json)
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        called = []

        async def _fake_send(**kwargs):
            called.append(kwargs)
            return False

        hub.send_ams_filament_setting = _fake_send  # type: ignore[assignment]

        # Wrong active printer -> must NOT send or clear DB
        hub.state["printer_id"] = 2
        ok_wrong = await hub._maybe_auto_restore_ams_refill_spoof(1, False)
        assert ok_wrong is False
        assert called == []

        # Matching printer but MQTT send fails -> must NOT clear DB!
        hub.state["printer_id"] = 1
        ok_fail = await hub._maybe_auto_restore_ams_refill_spoof(1, False)
        assert ok_fail is False
        assert len(called) == 1

        conn2 = await db_mod.get_db()
        try:
            row = await (await conn2.execute("SELECT value FROM settings WHERE key = 'ams_refill_spoof_state'")).fetchone()
            assert row and json.loads(row["value"]).get("active") is True
        finally:
            await conn2.close()

    asyncio.run(_run())


