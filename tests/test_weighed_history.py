"""Once a spool has been weighed, editing an older print only changes its history."""

import asyncio
import json
from pathlib import Path
import sqlite3
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import pytest

from backend import bambu_cloud, db
from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

DATA = json.loads((Path(__file__).parent / "fixtures/cloud_tasks_grams.json").read_text())


@pytest.mark.parametrize("sample", DATA["weigh_dates"])
@pytest.mark.parametrize("restore", ["original", "server", "mobile"])
def test_delayed_cloud_correction_and_refund(tmp_path, monkeypatch, sample, restore):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    task = DATA["delayed_two_color"]
    monkeypatch.setattr(bambu_cloud, "fetch_cloud_tasks", AsyncMock(return_value={"hits": [task], "total": 1}))

    async def sync():
        conn = await db.get_db()
        try:
            for key, value in {
                "bambu_cloud_token": "mock", "bambu_cloud_uid": "mock", "cloud_baseline_task_id": "800",
                "cloud_sync_enabled": "true", "waste_multiplier_pct": "0", "per_print_overhead_g": "0",
            }.items():
                await db.set_setting(conn, key, value)
            await conn.commit()
            assert (await bambu_cloud.sync_cloud_tasks(conn))["imported"] == 1
            await db.set_setting(conn, "bambu_cloud_token", "")
            await db.set_setting(conn, "cloud_sync_enabled", "false")
            await conn.commit()
        finally:
            await conn.close()

    def weights():
        with sqlite3.connect(path) as conn:
            return conn.execute("SELECT weight_used, grams_used_since_last_weigh FROM spools ORDER BY id").fetchall()

    since = [0 if t else 120 for t in (sample["first"], sample["second"])]

    def expected(deltas):
        return [(120 + delta, tracked + delta) for delta, tracked in zip(deltas, since)]

    with sqlite3.connect(path) as conn:
        pid = conn.execute("SELECT id FROM printers LIMIT 1").fetchone()[0]
        ids = []
        for slot, measured in enumerate((sample["first"], sample["second"])):
            sid = conn.execute(
                "INSERT INTO spools (material, weight_used, last_weighed_at, grams_used_since_last_weigh) "
                "VALUES ('PLA', 120, ?, ?)", (measured, since[slot])
            ).lastrowid
            ids.append(sid)
            conn.execute("INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, updated_at) VALUES (?, 0, ?, ?, '2025-12-31')",
                         (pid, slot, sid))
    asyncio.run(sync())
    assert weights() == expected(sample["debit"])
    with TestClient(app) as api:
        if restore != "original":
            bundle = api.get("/api/backup/export-json").raise_for_status().json()
            if restore == "mobile":
                # Standalone exports have a breakdown but no separate SQLite usage receipts.
                del bundle["spool_usage_logs"]
            preview = api.post("/api/backup/preview-json", json={"bundle": bundle}).raise_for_status().json()
            api.post("/api/backup/apply-json", json={"bundle": bundle, "revision": preview["revision"]}).raise_for_status()
            assert weights() == expected(sample["debit"])
        with sqlite3.connect(path) as conn:
            job = conn.execute("SELECT id FROM prints WHERE cloud_task_id = '801'").fetchone()[0]
            flags = conn.execute("SELECT source FROM spool_usage_logs WHERE print_id = ? ORDER BY spool_id", (job,))
            assert [src == "cloud_pre_weigh" for src, in flags] == [not d for d in sample["debit"]]
        new = [31.25, 12.75]
        for _ in range(2):
            body = {"entries": [{"spool_id": sid, "grams": g} for sid, g in zip(ids, new)]}
            result = api.post(f"/api/prints/{job}/correct-usage", json=body).raise_for_status().json()
            assert result["print"]["filament_grams"] == 44
            assert weights() == expected([g if debit else 0 for g, debit in zip(new, sample["debit"])])
        api.delete(f"/api/prints/{job}?restore_grams=true").raise_for_status()
        assert weights() == expected([0, 0])


def test_receipt_without_weigh_date_keeps_original_spool_link(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    bundle = {
        "spools": [{"id": -12, "material": "PLA", "weight_used": 80}, {"id": 55, "material": "PETG", "weight_used": 90}],
        "prints": [{"id": -100, "title": "Older backup", "grams_deducted": True, "filament_grams": 30,
                    "slot_breakdown": [{"spool_id": -12, "grams": 10}, {"spool_id": 55, "grams": 20}]}],
        "spool_usage_logs": [{"print_id": -100, "spool_id": -12, "source": "cloud_pre_weigh", "grams_used": 10}],
    }
    with TestClient(app) as api:
        for _ in range(2):
            plan = api.post("/api/backup/preview-json", json={"bundle": bundle}).raise_for_status().json()
            api.post("/api/backup/apply-json", json={"bundle": bundle, "revision": plan["revision"]}).raise_for_status()
            bundle = api.get("/api/backup/export-json").raise_for_status().json()
        job, = bundle["prints"]
        api.delete(f"/api/prints/{job['id']}?restore_grams=true").raise_for_status()
        with sqlite3.connect(path) as conn:
            assert dict(conn.execute("SELECT material,weight_used FROM spools")) == {"PLA": 80, "PETG": 70}
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
