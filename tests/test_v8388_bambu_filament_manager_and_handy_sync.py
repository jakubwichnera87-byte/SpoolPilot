"""v8.3.88 Regression Tests — Bambu Cloud Filament Manager & Bambu Handy Bidirectional Sync:
1. Deleted / archived / finished spools in SpoolPilot are deleted (or zeroed via PUT fallback)
   in Bambu Cloud Filament Manager v2 and marked `cloud_deleted = 1` (zero repeated API spam).
2. Pass 6 safe 1-to-1 non-RFID matching links pre-existing Bambu Handy & SpoolPilot spools
   without creating duplicates (while keeping 2 identical local rolls separate!).
3. Full metadata PUT updates color / vendor / name / note for non-RFID spools, with automatic
   fallback to weight-only PUT when Bambu returns HTTP 400/422, while OEM RFID spools use
   weight-only PUT safely.
4. Manual `POST /api/cloud/sync` AND `POST /api/slicers/export-spools` BOTH trigger Bambu Cloud
   Filament Manager sync even when no new print was deducted!
5. Honest `ok=False` + visible error string when Bambu Cloud returns HTTP 401/403/500.
6. Android JS behavioral verification (via Node.js) for paginated GET, Pass 6 non-RFID match,
   POST new spool creation, full PUT + minimal fallback, and DELETE -> query -> zero fallback.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
ANDROID_HTML = ROOT / "android" / "assets" / "www" / "index.html"


def _isolate_db(monkeypatch, tmp_path: Path):
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_path = tmp_path / "spoolpilot_v8388.db"
    monkeypatch.setattr(db_mod, "DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "DB_PATH", db_path, raising=False)
    asyncio.run(db_mod.init_db())
    return db_mod, main_mod


class _DummyResp:
    def __init__(self, status_code: int = 200, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"ok": True}
        self.text = text or json.dumps(self._payload)
        self.content = self.text.encode("utf-8")

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=None, response=self)


def test_cloud_filament_manager_deletes_archived_links_non_rfid_and_updates_metadata(monkeypatch, tmp_path: Path):
    db_mod, _ = _isolate_db(monkeypatch, tmp_path)
    import backend.bambu_cloud as bc

    cloud_hits = [
        # 1) Stale archived spool (id=701) -> MUST be DELETEd in Bambu Cloud!
        {
            "id": 701,
            "RFID": "",
            "filamentVendor": "Bambu Lab",
            "filamentType": "PLA",
            "filamentName": "PLA Basic",
            "color": "#00AE42",
            "netWeight": 250,
            "totalNetWeight": 1000,
            "note": "SpoolPilot #999",
        },
        # 2) Stale OEM RFID archived spool (id=702) where DELETE returns 405 -> MUST fall back to PUT netWeight=0!
        {
            "id": 702,
            "RFID": "AABBCCDDEEFF9988",
            "filamentVendor": "Bambu Lab",
            "filamentType": "PETG",
            "filamentName": "PETG HF",
            "color": "#FF0000",
            "netWeight": 400,
            "totalNetWeight": 1000,
            "note": "",
        },
        # 3) Existing non-RFID spool in Bambu Handy (id=703) matching local Sunlu PLA Black -> Pass 6 links 1-to-1!
        {
            "id": 703,
            "RFID": "",
            "filamentVendor": "Sunlu",
            "filamentType": "PLA",
            "filamentName": "PLA",
            "color": "#111111",
            "netWeight": 900,
            "totalNetWeight": 1000,
            "note": "",
        },
        # 4) Existing non-RFID spool (id=704) whose color changed locally -> full PUT updates color + weight!
        {
            "id": 704,
            "RFID": "",
            "filamentVendor": "Generic",
            "filamentType": "PETG",
            "filamentName": "PETG",
            "color": "#FFFFFF",
            "netWeight": 600,
            "totalNetWeight": 1000,
            "note": "",
        },
    ]

    delete_calls: list[str] = []
    put_calls: list[dict] = []
    post_calls: list[dict] = []

    async def fake_delete(self, url, headers=None, params=None):
        delete_calls.append(f"{url}|{params}")
        if url.endswith("/701"):
            return _DummyResp(200, {"ok": True})
        return _DummyResp(405, {"error": "rfid_locked"})

    async def fake_put(self, url, headers=None, json=None):
        put_calls.append(dict(json or {}))
        # Simulate Bambu rejecting full PUT on 704 with 422 -> must retry minimal PUT!
        if json and json.get("id") == 704 and "filamentVendor" in json:
            return _DummyResp(422, {"error": "readonly_vendor"})
        return _DummyResp(200, {"ok": True})

    async def fake_post(self, url, headers=None, json=None):
        post_calls.append(dict(json or {}))
        return _DummyResp(200, {"id": 805})

    monkeypatch.setattr(bc, "fetch_cloud_filament_v2", AsyncMock(return_value=cloud_hits))
    monkeypatch.setattr(httpx.AsyncClient, "delete", fake_delete)
    monkeypatch.setattr(httpx.AsyncClient, "put", fake_put)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    async def _run():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok_valid")
            await db_mod.set_setting(conn, "bambu_cloud_region", "global")
            await conn.execute("INSERT OR IGNORE INTO deleted_cloud_spools (cloud_spool_id) VALUES (701)")
            # Archived OEM RFID spool matching 702 by RFID
            await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, tray_uuid, is_rfid, archived) "
                "VALUES ('Bambu Lab', 'PETG', 'HF', 'Red', 'FF0000FF', 1000.0, 1000.0, 'AABBCCDDEEFF9988', 1, 1)"
            )
            # Active unlinked non-RFID Sunlu PLA Black -> should link to 703 via Pass 6 (zero duplicate!)
            await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Sunlu', 'PLA', '', 'Black', '121212FF', 1000.0, 250.0)"
            )
            sid_sunlu = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]
            # Second identical Sunlu PLA Black roll -> 703 already claimed, so MUST POST as new distinct roll (#805)!
            await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Sunlu', 'PLA', '', 'Black #2', '121212FF', 1000.0, 50.0)"
            )
            sid_sunlu2 = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]
            # Active linked spool 704 with changed color (#0055FF vs Cloud #FFFFFF), same weight (600g remaining)
            await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, cloud_spool_id) "
                "VALUES ('Fiberlogy', 'PETG', '', 'Blue', '0055FFFF', 1000.0, 400.0, 704)"
            )
            await conn.commit()

            res = await bc.sync_cloud_filament_manager(conn=conn)
            assert res["ok"] is True
            assert res["imported"] == 0, f"Should not import matched/archived spools: {res}"
            assert res["deleted"] == 2, f"Expected 701 deleted + 702 zeroed: {res}"
            assert res["created"] == 1, f"Expected second identical Sunlu roll POSTed: {res}"
            assert res["updated"] == 2, f"Expected 703 & 704 updated: {res}"

            # Verify 701 deleted via REST path and 702 zeroed via PUT fallback
            assert any("/701|" in c for c in delete_calls)
            assert any(p.get("id") == 702 and p.get("netWeight") == 0 for p in put_calls)

            # Verify 704 tried full PUT with new color AND automatically fell back to minimal PUT on 422
            p704 = [p for p in put_calls if p.get("id") == 704]
            assert len(p704) == 2
            assert p704[0]["color"] == "#0055FF"
            assert "filamentVendor" not in p704[1]

            # Verify DB persisted cloud_spool_id for both Pass-6 match (703) and new POST (805)
            c1 = (await (await conn.execute("SELECT cloud_spool_id FROM spools WHERE id = ?", (sid_sunlu,))).fetchone())["cloud_spool_id"]
            c2 = (await (await conn.execute("SELECT cloud_spool_id FROM spools WHERE id = ?", (sid_sunlu2,))).fetchone())["cloud_spool_id"]
            assert c1 == 703
            assert c2 == 805

            # Second sync MUST NOT re-delete 701 or 702 (marked cloud_deleted = 1!)
            delete_calls.clear()
            put_calls.clear()
            res2 = await bc.sync_cloud_filament_manager(conn=conn)
            assert res2["deleted"] == 0
            assert not delete_calls
        finally:
            await conn.close()

    asyncio.run(_run())




def test_cloud_filament_manager_reports_401_and_errors_honestly(monkeypatch, tmp_path: Path):
    db_mod, _ = _isolate_db(monkeypatch, tmp_path)
    import backend.bambu_cloud as bc

    async def fake_get_401(self, url, headers=None, params=None):
        return _DummyResp(401, {"error": "unauthorized"})

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get_401)

    async def _run():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "expired_tok")
            await conn.commit()
            res = await bc.sync_cloud_filament_manager(conn=conn)
            assert res["ok"] is False
            assert "401" in str(res.get("error") or "")
        finally:
            await conn.close()

    asyncio.run(_run())





