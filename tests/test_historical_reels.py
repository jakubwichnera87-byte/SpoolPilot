"""Simulate delayed reports against a disposable inventory with two identical PLA reels."""
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend import bambu_cloud, core, db

CASE = json.loads((Path(__file__).parent / "fixtures/cloud_tasks_grams.json").read_text())["historical_swap"]


async def seed(tmp_path, monkeypatch, task, updated="2026-01-01 10:00:00"):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(bambu_cloud, "fetch_cloud_tasks", AsyncMock(return_value={"hits": [task], "total": 1}))
    await db.init_db()
    c = await db.get_db()
    for key, value in {
        "bambu_cloud_token": "simulated", "bambu_cloud_uid": "mock", "cloud_baseline_task_id": "800",
        "cloud_sync_enabled": "true", "waste_multiplier_pct": "0", "per_print_overhead_g": "0"
    }.items():
        await db.set_setting(c, key, value)
    await c.execute("INSERT INTO printers(id,name,model,serial_number,ams_type,is_active) VALUES(1,'P','A1',?,'ams_lite',1)",
                    (CASE["deviceId"],))
    for sid in (1, 2):
        await c.execute("INSERT INTO spools(id,material,rgba,cost_per_kg) VALUES (?,'PLA','008844FF',?)", (sid, sid*100))
        await c.execute("INSERT INTO slot_assignments(printer_id,ams_id,slot_id,spool_id,updated_at) VALUES (1,0,?,?,?)",
                        (sid-1, sid, updated))
    await c.commit()
    assert (await bambu_cloud.sync_cloud_tasks(c))["imported"] == 1
    await db.set_setting(c, "cloud_sync_enabled", "false")
    await c.commit()
    return c


async def hint(mapping, observed=True, op_id="swap"):
    op = core.MobilePendingOp(kind="cloud_task_spool_map", op_id=op_id, printer_serial=CASE["deviceId"],
                              cloud_task_id=str(CASE["id"]), slot_spool_map=mapping, observed_running=observed)
    return await core._apply_mobile_pending_ops_locked(core.MobileSyncOpsPayload(ops=[op]))


async def balances(c):
    return [r[0] for r in await c.execute_fetchall("SELECT weight_used FROM spools ORDER BY id")]


@pytest.mark.asyncio
async def test_two_reel_swap_keeps_each_receipt_with_its_grams(tmp_path, monkeypatch):
    c = await seed(tmp_path, monkeypatch, CASE)
    try:
        assert await balances(c) == [31, 14]
        for op_id in ("swap", "replay"):
            await hint(CASE["during"], op_id=op_id)
            assert await balances(c) == CASE["debit"]
            receipts = await c.execute_fetchall("SELECT spool_id,grams_used,cost_pln FROM spool_usage_logs ORDER BY id")
            assert list(map(tuple, receipts)) == [(2, 31, 6.2), (1, 14, 1.4)]
            job, = await c.execute_fetchall("SELECT slot_breakdown_json,cost_pln FROM prints")
            assert [r["spool_id"] for r in json.loads(job[0])] == [2, 1]
            assert job[1] == 7.6
        await hint(CASE["after"], observed=False, op_id="post-print")
        assert await balances(c) == CASE["debit"]
    finally:
        await c.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("sid", [1, 2])
async def test_hint_after_weighing_keeps_that_measurement(tmp_path, monkeypatch, sid):
    c = await seed(tmp_path, monkeypatch, CASE)
    try:
        await c.execute("UPDATE spools SET weight_used=100, grams_used_since_last_weigh=0, last_weighed_at='2026-01-03' WHERE id=?", (sid,))
        await c.commit()
        await hint(CASE["during"])
        expected = CASE["debit"].copy()
        expected[sid-1] = 100
        assert await balances(c) == expected
        log, = await c.execute_fetchall("SELECT source FROM spool_usage_logs WHERE spool_id=?", (sid,))
        assert log[0] == "cloud_pre_weigh"
    finally:
        await c.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("mapping", [[], [{"ams": 2, "filamentType": "PLA", "weight": 45}],
                                    [{"ams": 1, "filamentType": "PLA", "targetFilamentType": "PETG", "weight": 45}],
                                    [{"ams": 0, "filamentType": "PLA", "weight": 12},
                                     {"ams": 0, "filamentType": "PETG", "weight": 33}],
                                    [{"ams": 1, "targetFilamentType": "PETG", "weight": 45}]])
async def test_never_guess_a1_or_a_similar_reel(tmp_path, monkeypatch, mapping):
    c = await seed(tmp_path, monkeypatch, dict(CASE, amsDetailMapping=mapping))
    try:
        assert await balances(c) == [0, 0]
        job, = await c.execute_fetchall("SELECT grams_deducted,filament_grams,slot_breakdown_json FROM prints")
        assert tuple(job[:2]) == (0, 45)
        assert not json.loads(job[2])[0]["spool_id"]
    finally:
        await c.close()


@pytest.mark.asyncio
async def test_new_mount_cannot_own_an_older_print(tmp_path, monkeypatch):
    c = await seed(tmp_path, monkeypatch, CASE, updated="2026-01-03 10:00:00")
    try:
        assert await balances(c) == [0, 0]
        await hint(CASE["during"])
        assert await balances(c) == CASE["debit"]
    finally:
        await c.close()
