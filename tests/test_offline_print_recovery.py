"""Synthetic server-side recovery, including repeat confirmations from a paired phone."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend import core, db
from backend.routers.prints import correct_print_usage
from backend.services import print_recovery


def test_cached_file_requires_identity_and_integrity(tmp_path):
    session = SimpleNamespace(print_db_id=15, printer_id=3, task_id="task", subtask_id="sub",
                              total_layers=107, finalized=False)
    source = tmp_path / "temp" / "served.3mf"
    source.parent.mkdir()
    source.write_bytes(b"test plate")
    parsed = SimpleNamespace(plate_index=2, total_layers=107)
    dest, session.resume_file_json = print_recovery.preserve(tmp_path, session, source, parsed)
    assert not source.exists()
    assert print_recovery.recover(tmp_path, session, 2) == (dest, 2)
    assert print_recovery.recover(tmp_path, session, 1) is None
    for change in (dict(printer_id=4), dict(print_db_id=5), dict(task_id="other"),
                   dict(subtask_id="other"), dict(task_id="0", subtask_id=""),
                   dict(total_layers=100), dict(resume_file_json="{}")):
        other = SimpleNamespace(**(vars(session) | change))
        assert print_recovery.recover(tmp_path, other, 2) is None
    dest.write_bytes(b"different")
    assert print_recovery.recover(tmp_path, session, 2) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["full", "partial", "weighed", "history", "empty", "legacy"])
async def test_confirm_once(tmp_path, monkeypatch, mode):
    for key in ("SPOOLPILOT_DATA_DIR", "BAMBUSPOOL_DATA_DIR"):
        monkeypatch.setenv(key, str(tmp_path))
    await db.init_db()
    c = await db.get_db()
    try:
        await c.execute("INSERT INTO printers(id,name,model,serial_number,ams_type,is_active) "
                        "VALUES(1,'P','A1','SYNTHETIC','ams_lite',1)")
        await c.execute("INSERT INTO spools(id,material,rgba,weight_used,last_weighed_at) "
                        "VALUES(2,'PLA','008844FF',70,?)",
                        ("2026-03-20 12:00:00" if mode == "weighed" else None,))
        status = "completed" if mode == "legacy" else "needs_review"
        before = 120 if mode == "legacy" else 0
        await c.execute("INSERT INTO prints(id,printer_id,title,status,source,started_at,completed_at,"
                        "planned_grams,filament_grams,grams_deducted) "
                        "VALUES(41,1,'Example',?,'lan','2026-03-20 10:00:00','2026-03-20 13:00:00',120,?,0)",
                        (status, before))
        await c.commit()
        outcome = {"partial": "failed", "empty": "cancelled"}.get(mode, "completed")
        grams = {"partial": 23.45, "empty": 0}.get(mode, 120)
        request = core.UsageCorrectionRequest(offline_outcome=outcome, expected_status=status,
                    expected_grams=before, adjust_spools=mode != "history",
                    entries=[{"spool_id": 2, "grams": grams}] if grams else [])
        for change, code in ((dict(expected_status="printing"), 409), (dict(expected_grams=9), 409),
                             (dict(offline_outcome="completed", entries=[]), 422)):
            with pytest.raises(HTTPException) as error:
                await correct_print_usage(41, request.model_copy(update=change))
            assert error.value.status_code == code
        await correct_print_usage(41, request)
        with pytest.raises(HTTPException) as error:
            await correct_print_usage(41, request)
        assert error.value.status_code == 409
        row = await (await c.execute("SELECT status,filament_grams,grams_deducted FROM prints WHERE id=41")).fetchone()
        assert tuple(row) == (outcome, grams, 1)
        stock = await (await c.execute("SELECT weight_used FROM spools WHERE id=2")).fetchone()
        assert stock[0] == pytest.approx(70 if mode in ("history","weighed") else 70 + grams)
        logs = await (await c.execute("SELECT grams_used FROM spool_usage_logs WHERE print_id=41")).fetchall()
        assert [r[0] for r in logs] == ([grams] if grams else [])
    finally:
        await c.close()


@pytest.mark.asyncio
async def test_idle_on_last_layer_is_not_proof(tmp_path, monkeypatch):
    from backend.printer_hub import PrinterHub
    from unittest.mock import AsyncMock

    for key in ("SPOOLPILOT_DATA_DIR", "BAMBUSPOOL_DATA_DIR"):
        monkeypatch.setenv(key, str(tmp_path))
    await db.init_db()
    hub = PrinterHub()
    hub._get_prefs = AsyncMock(return_value={})
    monkeypatch.setattr("backend.printer_hub.sync_cloud_tasks", AsyncMock())
    c = await db.get_db()
    try:
        await c.execute("INSERT INTO printers(id,name,model,serial_number,ams_type,is_active) "
                        "VALUES(1,'P','A1','SYNTHETIC','ams_lite',1)")
        await c.execute("INSERT INTO prints(id,printer_id,title,status,source,subtask_id,reported_task_id,"
                        "started_at,planned_grams,filament_grams,grams_deducted) "
                        "VALUES(41,1,'Example','printing','lan','33','456',datetime('now'),120,120,0)")
        await c.commit()
        hub.state.update(printer_id=1, subtask_name="Example", task_id="0", subtask_id="0",
                         progress_pct=99, current_layer=107, total_layers=107, gcode_state="IDLE")
        assert not await hub._has_orphan_print_for_current_job()
        hub.state.update(task_id="789", subtask_id="33")
        assert not await hub._has_orphan_print_for_current_job()
        hub.state.update(task_id="456")
        assert await hub._has_orphan_print_for_current_job()
        await hub._on_gcode_state_update("", "IDLE")
        row = await (await c.execute("SELECT status,planned_grams,filament_grams,grams_deducted FROM prints")).fetchone()
        assert tuple(row) == ("needs_review", 120, 0, 0)
    finally:
        await c.close()
