"""End-to-end Playwright + static regression tests for SpoolPilot v8.3.20:
Standalone Android Bambu Cloud print sync without PC:
1. PC OFF + baseline_task_id=0 with prior synced print -> new finished cloud print IS imported & deducted (never swallowed!).
2. PC OFF + baseline_task_id=0 with only LAN timestamped print -> only prints newer than latestKnownPrintMs imported.
3. PC reconnect before PC cloud sync -> mobile cloud print preserved & _pcNeedsCloudNudge armed.
4. Direct Bambu Cloud login + 6-digit email verification code flow inside Android Settings (no PC required).
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ANDROID_HTML = ROOT / "android" / "assets" / "www" / "index.html"




def test_sync_ops_runs_cloud_sync_before_weighing_no_double_deduction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Offline print finishes at 14:00 (40g), user weighs spool at 14:30 (855g net) while PC is OFF.
    When PC turns ON at 18:00 and receives mobile sync-ops, cloud print MUST be imported FIRST (900->860g)
    and THEN physical weighing applied (860->855g), never subtracting 40g twice (815g)!
    Conversely, a stale weighing from 13:00 (BEFORE the 14:00 print) must be skipped so it never erases the 14:00 print!"""
    import asyncio
    from fastapi.testclient import TestClient
    from backend import db as db_mod, main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db_mod, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main_mod, "get_data_dir", lambda: tmp_path)
    asyncio.run(db_mod.init_db())

    async def _seed():
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, core_weight, weight_used, updated_at) "
                "VALUES ('Bambu Lab', 'PLA', 'Black', '111111FF', 1000.0, 250.0, 100.0, '2026-12-01 10:00:00')"
            )
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok_test")
            await db_mod.set_setting(conn, "cloud_sync_enabled", "true")
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())

    cloud_ran = {"count": 0}

    async def _fake_cloud_sync(**_kw):
        cloud_ran["count"] += 1
        if cloud_ran["count"] > 1:
            return {"ok": True, "imported": 0}
        # Simulate PC importing the 14:00 cloud print at 18:00 (deducts 40g -> weight_used 140g, remaining 860g)
        conn = await db_mod.get_db()
        try:
            cur = await conn.execute(
                "INSERT INTO prints (title, status, source, cloud_task_id, filament_grams, grams_deducted, completed_at) "
                "VALUES ('Cloud Job 14:00', 'completed', 'cloud', '9001', 40.0, 1, '2026-12-01 14:00:00')"
            )
            pid = int(cur.lastrowid)
            await conn.execute(
                "INSERT INTO spool_usage_logs (spool_id, print_id, print_title, grams_used, created_at) "
                "VALUES (1, ?, 'Cloud Job 14:00', 40.0, '2026-12-01 18:00:00')",
                (pid,),
            )
            await conn.execute(
                "UPDATE spools SET weight_used = weight_used + 40.0, updated_at = '2026-12-01 14:00:00' WHERE id = 1"
            )
            await conn.commit()
        finally:
            await conn.close()
        return {"ok": True, "imported": 1}

    monkeypatch.setattr(main_mod, "sync_cloud_tasks", _fake_cloud_sync)

    with TestClient(main_mod.app) as client:
        # 1) Stale weighing recorded at 13:00 (BEFORE the 14:00 cloud print) must be skipped as stale!
        r_stale = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_weigh_1300",
                        "kind": "weigh",
                        "spool_id": 1,
                        "measured_gross_g": 1150.0,  # 900g net (stale pre-print weight)
                        "core_weight": 250.0,
                        "ts": "2026-12-01T13:00:00Z",
                    }
                ]
            },
        )
        assert r_stale.status_code == 200
        assert r_stale.json()["skipped_stale"] == 1
        sp_after_stale = next(s for s in client.get("/api/spools").json() if s["id"] == 1)
        assert sp_after_stale["remaining_g"] == pytest.approx(860.0)

        # 2) Fresh weighing recorded at 14:30 (AFTER the 14:00 cloud print) must apply cleanly -> 855g net!
        r_fresh = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_weigh_1430",
                        "kind": "weigh",
                        "spool_id": 1,
                        "measured_gross_g": 1105.0,  # 855g net
                        "core_weight": 250.0,
                        "ts": "2026-12-01T14:30:00Z",
                    }
                ]
            },
        )
        assert r_fresh.status_code == 200
        assert r_fresh.json()["applied"] == 1
        sp_after_fresh = next(s for s in client.get("/api/spools").json() if s["id"] == 1)
        assert sp_after_fresh["remaining_g"] == pytest.approx(855.0)

