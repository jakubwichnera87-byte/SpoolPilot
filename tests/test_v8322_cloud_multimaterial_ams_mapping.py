"""v8.3.22: Regression tests for Bambu Cloud multi-material AMS mapping (ams vs zero-default amsId/slotId) & prime_tower display guard."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from backend import bambu_cloud as bc
from backend import db as db_mod
from backend.db import get_db, init_db, set_setting

REPO_ROOT = Path(__file__).resolve().parents[1]
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"
PC_APP_JS = REPO_ROOT / "frontend" / "app.js"


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        # Real Bambu Cloud A1/P1/X1 format: global tray index in `ams`, Go zero-values in `amsId`/`slotId`
        ({"ams": 0, "amsId": 0, "slotId": 0}, (0, 0)),
        ({"ams": 1, "amsId": 0, "slotId": 0}, (0, 1)),
        ({"ams": 2, "amsId": 0, "slotId": 0}, (0, 2)),
        ({"ams": 3, "amsId": 0, "slotId": 0}, (0, 3)),
        ({"ams": 4, "amsId": 0, "slotId": 0}, (1, 0)),
        ({"ams": 5, "amsId": 0, "slotId": 0}, (1, 1)),
        ({"ams": 128, "amsId": 0, "slotId": 0}, (128, 0)),
        ({"ams": 255, "amsId": 0, "slotId": 0}, (255, 0)),
        ({"ams": 254, "amsId": 0, "slotId": 0}, (255, 0)),
        ({"ams": 253, "amsId": 0, "slotId": 0}, (254, 0)),
        ({"ams": 0, "amsId": 254, "slotId": 0}, (254, 0)),
        # Explicit amsId / slotId formats
        ({"amsId": 0, "slotId": 1}, (0, 1)),
        ({"amsId": 1, "slotId": 2}, (1, 2)),
        ({"ams": 0, "amsId": 1, "slotId": 0}, (1, 0)),
        ({"ams": 0, "amsId": 0, "slotId": 2}, (0, 2)),
        ({"ams": 6, "amsId": 1, "slotId": 2}, (1, 2)),
        ({"ams": 1, "amsId": 128, "slotId": 0}, (128, 0)),
        ({"ams": 0, "amsId": 255, "slotId": 0}, (255, 0)),
        # Legacy ams-only format
        ({"ams": 1}, (0, 1)),
        ({"ams": 4}, (1, 0)),
    ],
)
def test_map_cloud_ams_detail_all_formats(item: dict, expected: tuple[int, int]) -> None:
    assert bc.map_cloud_ams_detail(item) == expected


def test_sync_cloud_tasks_splits_pla_and_petg_supports_with_zero_default_amsid_slotid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bambu Cloud multi-material print (PLA on ams=0 + PETG supports on ams=1, both with amsId=0, slotId=0)
    must deduct PLA and PETG from their separate spools instead of merging both onto AMS A1."""
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "bambuspool.db")

    async def _run() -> None:
        await init_db()
        conn = await get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (name, model, ip_address, access_code, serial_number, ams_type, is_active) VALUES ('A1 mini', 'Bambu Lab A1 mini', '192.168.1.50', '12345678', '0309CA832201', 'ams_lite', 1)"
            )
            cur_p = await conn.execute("SELECT id FROM printers WHERE serial_number = '0309CA832201'")
            printer_id = int((await cur_p.fetchone())["id"])

            cur_s1 = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, cost_per_kg) VALUES ('Bambu Lab', 'PLA', 'Black', '#000000FF', 1000, 100, 60.0)"
            )
            pla_id = int(cur_s1.lastrowid)
            cur_s2 = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, cost_per_kg) VALUES ('Bambu Lab', 'PETG', 'White', '#FFFFFFFF', 1000, 50, 80.0)"
            )
            petg_id = int(cur_s2.lastrowid)

            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)",
                (printer_id, pla_id),
            )
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 1, ?)",
                (printer_id, petg_id),
            )
            await set_setting(conn, "bambu_cloud_token", "fake-token")
            await set_setting(conn, "cloud_baseline_task_id", "1000")
            await conn.commit()

            fake_task = {
                "id": 1001,
                "status": 2,
                "deviceId": "0309CA832201",
                "designTitle": "Mechanical Counter - all printed parts!",
                "weight": 61.9,
                "costTime": 10200,
                "startTime": "2026-12-01T17:00:00Z",
                "endTime": "2026-12-01T19:50:00Z",
                "amsDetailMapping": [
                    {
                        "ams": 0,
                        "amsId": 0,
                        "slotId": 0,
                        "filamentType": "PLA",
                        "targetFilamentType": "PLA",
                        "sourceColor": "000000FF",
                        "targetColor": "000000FF",
                        "weight": 45.3,
                    },
                    {
                        "ams": 1,
                        "amsId": 0,
                        "slotId": 0,
                        "filamentType": "PETG",
                        "targetFilamentType": "PETG",
                        "sourceColor": "FFFFFFFF",
                        "targetColor": "FFFFFFFF",
                        "weight": 16.6,
                    },
                ],
            }

            with patch.object(bc, "fetch_cloud_tasks", new=AsyncMock(return_value={"hits": [fake_task]})):
                res = await bc.sync_cloud_tasks(conn=conn)
                assert res["ok"] is True

            cur_pr = await conn.execute("SELECT * FROM prints WHERE cloud_task_id = '1001'")
            pr = await cur_pr.fetchone()
            assert pr is not None
            bd = json.loads(pr["slot_breakdown_json"])
            assert len(bd) == 2
            by_slot = {(int(e["ams_id"]), int(e["slot_id"])): e for e in bd}
            assert (0, 0) in by_slot and (0, 1) in by_slot
            assert by_slot[(0, 0)]["grams"] == pytest.approx(47.71, abs=0.05)  # 45.3 * 1.02 + 1.5g overhead once
            assert by_slot[(0, 0)]["planned_grams"] == pytest.approx(45.3, abs=0.05)
            assert by_slot[(0, 0)]["spool_id"] == pla_id
            assert by_slot[(0, 1)]["grams"] == pytest.approx(16.93, abs=0.05)  # 16.6 * 1.02 (overhead added once per print)
            assert by_slot[(0, 1)]["planned_grams"] == pytest.approx(16.6, abs=0.05)
            assert by_slot[(0, 1)]["spool_id"] == petg_id
            assert by_slot[(0, 1)]["filament_type"] == "PETG"

            cur_sp1 = await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (pla_id,))
            cur_sp2 = await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (petg_id,))
            assert float((await cur_sp1.fetchone())["weight_used"]) == pytest.approx(147.71, abs=0.05)
            assert float((await cur_sp2.fetchone())["weight_used"]) == pytest.approx(66.93, abs=0.05)
        finally:
            await conn.close()

    asyncio.run(_run())


def test_v8322_static_parity() -> None:
    mob = ANDROID_HTML.read_text(encoding="utf-8")
    pc = PC_APP_JS.read_text(encoding="utf-8")
    assert "function parseCloudAmsCoords(d)" in mob
    assert "!st.prime_tower && usedMats.length" in mob
    assert "!st.prime_tower && usedMats.length" in pc


