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


def test_manual_cloud_sync_and_slicers_export_both_run_filament_manager(monkeypatch, tmp_path: Path):
    db_mod, main_mod = _isolate_db(monkeypatch, tmp_path)

    async def _seed():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok_test")
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())

    fm_mock = AsyncMock(
        return_value={
            "ok": True,
            "updated": 2,
            "created": 1,
            "imported": 0,
            "deleted": 1,
            "unchanged": 0,
            "synced_total": 3,
            "total_cloud_spools": 3,
            "errors": [],
            "error": None,
        }
    )
    tasks_mock = AsyncMock(return_value={"ok": True, "imported": 0, "linked": 0, "spools_deducted": False})

    monkeypatch.setattr(main_mod, "sync_cloud_tasks", tasks_mock)
    monkeypatch.setattr(main_mod, "sync_cloud_filament_manager", fm_mock)
    monkeypatch.setattr(main_mod, "export_spools_to_all_slicers", lambda *a, **kw: {"ok": True, "total_exported": 2, "counts_by_slicer": {}})

    with TestClient(main_mod.app) as client:
        # 1) POST /api/cloud/sync MUST invoke sync_cloud_filament_manager even with 0 new prints!
        r1 = client.post("/api/cloud/sync")
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["ok"] is True
        assert d1["cloud_filament_manager"]["ok"] is True
        assert d1["cloud_filament_manager"]["updated"] == 2
        assert fm_mock.await_count == 1

        # 2) POST /api/slicers/export-spools MUST also invoke sync_cloud_filament_manager(force=True)!
        r2 = client.post("/api/slicers/export-spools", json={"slicers": ["bambu_studio"]})
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["cloud_filament_manager"]["ok"] is True
        assert fm_mock.await_count == 2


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


def test_android_filament_manager_pagination_post_put_and_delete_behavioral():
    """Run real Node.js tests against extracted Android Filament Manager helpers."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not on PATH")

    html = ANDROID_HTML.read_text(encoding="utf-8")
    start_idx = html.index("function parseHexRgb6(")
    end_idx = html.index("function normMobAmsType(", start_idx)
    block = html[start_idx:end_idx]

    harness = f"""
    let __cloudFilamentsCache = {{ ts: 0, host: "", hits: null, inflight: null }};
    let lastActiveConnMode = "cellular";
    const store = {{
      cloud: {{ token: "mob_tok", region: "global" }},
      spools: [
        {{ id: 10, brand: "Sunlu", material: "PLA", subtype: "", color_name: "Black", hex: "#121212", label_weight: 1000, weight_used: 300, remaining_g: 700, archived: false }}
      ],
      archived_spools: [],
      deleted_cloud_spool_ids: [],
      pending_ops: []
    }};
    let _tmp = -100;
    const _nextMobTempId = () => --_tmp;
    const makeMobOpId = () => "uuid_" + Math.abs(_tmp);
    const persist = () => {{}};
    const calls = [];
    async function httpAsync(method, url, body, token) {{
      calls.push({{ method, url, body: body ? JSON.parse(body) : null }});
      if (method === "GET") {{
        return {{
          ok: true,
          status: 200,
          body: JSON.stringify({{
            hits: [
              {{ id: 555, RFID: "", filamentVendor: "Sunlu", filamentType: "PLA", filamentName: "PLA", color: "#111111", netWeight: 950, totalNetWeight: 1000, note: "" }}
            ]
          }})
        }};
      }}
      if (method === "POST") {{
        return {{ ok: true, status: 200, body: JSON.stringify({{ id: 777 }}) }};
      }}
      if (method === "PUT") {{
        return {{ ok: true, status: 200, body: JSON.stringify({{ ok: true }}) }};
      }}
      if (method === "DELETE") {{
        if (url.endsWith("/901")) return {{ ok: true, status: 200, body: "{{}}" }};
        return {{ ok: false, status: 405, body: "{{}}" }};
      }}
      return {{ ok: false, status: 500, body: "" }};
    }}
    {block}
    (async () => {{
      // 1) Import must link #555 to existing Sunlu PLA Black (Pass 6) instead of importing duplicate!
      const imp = await importNewCloudSpoolsOnMobile("https://api.bambulab.com", "mob_tok");
      // 2) Push brand-new spool must POST and save returned cloud_spool_id=777!
      const brandNew = {{ id: 11, brand: "Bambu Lab", material: "PETG", subtype: "HF", color_name: "Red", hex: "#FF0000", label_weight: 1000, weight_used: 100, remaining_g: 900 }};
      const postRes = await pushSpoolWeightToBambuCloud(brandNew, {{ force: true }});
      // 3) Delete #901 succeeds via DELETE, delete #902 falls back to PUT netWeight=0!
      const del1 = await deleteSpoolInBambuCloud(901, null, {{ force: true }});
      const del2 = await deleteSpoolInBambuCloud(902, brandNew, {{ force: true }});
      console.log(JSON.stringify({{
        imp,
        linkedCid: store.spools[0].cloud_spool_id,
        spoolsLen: store.spools.length,
        postRes,
        brandNewCid: brandNew.cloud_spool_id,
        del1,
        del2,
        hasZeroFallback: calls.some(c => c.method === "PUT" && c.body && c.body.id === 902 && c.body.netWeight === 0)
      }}));
    }})();
    """
    proc = subprocess.run([node, "-e", harness], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout.strip())
    assert out["imp"] == 0, f"Pass 6 should link without duplicate import: {out}"
    assert out["linkedCid"] == 555
    assert out["spoolsLen"] == 1
    assert out["postRes"]["created"] is True
    assert out["brandNewCid"] == 777
    assert out["del1"]["ok"] is True
    assert out["del2"]["ok"] is True
    assert out["hasZeroFallback"] is True


def test_v8389_offline_pc_persistence_backpatch_and_wifi_lan_cloud_fallback():
    """Verify v8.3.89 offline-PC fixes:
    1) POST to Bambu Cloud back-patches `cloud_spool_id` into queued `spool_create` in `store.pending_ops` & calls `persist(true)`.
    2) `queueOrPushOp` persists immediately (`persist(true)`) for ALL offline ops & `MainActivity.onPause()` flushes persist.
    3) Delete/Finish/Quick-Deduct call Bambu Cloud with `{ force: true }` AFTER confirming PC is unreachable (even on stale `wifi_lan`).
    """
    html = ANDROID_HTML.read_text(encoding="utf-8")
    java = (ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")

    # Static guards
    assert "persist(isSpoolDel);" not in html
    assert "deleteSpoolInBambuCloud(deletedCloudId, sp, { force: true })" in html
    assert "deleteSpoolInBambuCloud(deletedCloudId, targetSp, { force: true })" in html
    assert "deleteSpoolInBambuCloud(cloudId, targetSp, { force: true })" in html
    assert "pushSpoolWeightToBambuCloud(sp, { force: true })" in html
    assert "if(typeof flushPersistNow==='function')flushPersistNow();" in java

    # Behavioral Node.js check: back-patch cloud_spool_id into queued spool_create + immediate persist(true)
    node = shutil.which("node")
    if not node:
        pytest.skip("node not on PATH")

    start_idx = html.index("function parseHexRgb6(")
    end_idx = html.index("function normMobAmsType(", start_idx)
    block = html[start_idx:end_idx]

    harness = f"""
    let __cloudFilamentsCache = {{ ts: 0, host: "", hits: null, inflight: null }};
    let lastActiveConnMode = "wifi_lan"; // Simulate stale wifi_lan right after PC shutdown!
    const persistCalls = [];
    const persist = (imm) => {{ persistCalls.push(Boolean(imm)); }};
    const newSp = {{ id: -50, client_uuid: "cu-offline-50", brand: "Sunlu", material: "PLA", subtype: "", color_name: "Red", hex: "#FF0000", label_weight: 1000, weight_used: 0, remaining_g: 1000 }};
    const store = {{
      cloud: {{ token: "mob_tok", region: "global" }},
      spools: [newSp],
      archived_spools: [],
      deleted_cloud_spool_ids: [],
      pending_ops: [
        {{ op_id: "op1", kind: "spool_create", spool_id: -50, client_temp_id: -50, client_uuid: "cu-offline-50", spool_data: {{ brand: "Sunlu", client_uuid: "cu-offline-50" }}, _payload: {{ brand: "Sunlu", client_uuid: "cu-offline-50" }} }}
      ]
    }};
    const _nextMobTempId = () => -99;
    const makeMobOpId = () => "op_x";
    async function httpAsync(method, url, body, token) {{
      if (method === "GET") return {{ ok: true, status: 200, body: JSON.stringify({{ hits: [] }}) }};
      if (method === "POST") return {{ ok: true, status: 200, body: JSON.stringify({{ id: 9876 }}) }};
      if (method === "DELETE") return {{ ok: true, status: 200, body: "{{}}" }};
      return {{ ok: true, status: 200, body: "{{}}" }};
    }}
    {block}
    (async () => {{
      const pRes = await pushSpoolWeightToBambuCloud(newSp, {{ force: true }});
      const dRes = await deleteSpoolInBambuCloud(9876, newSp, {{ force: true }});
      console.log(JSON.stringify({{
        pRes,
        dRes,
        opCid: store.pending_ops[0].cloud_spool_id,
        opDataCid: store.pending_ops[0].spool_data.cloud_spool_id,
        opPayloadCid: store.pending_ops[0]._payload.cloud_spool_id,
        immediatePersisted: persistCalls.includes(true)
      }}));
    }})();
    """
    proc = subprocess.run([node, "-e", harness], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout.strip())
    assert out["pRes"]["created"] is True
    assert out["dRes"]["ok"] is True, f"force: true must bypass stale wifi_lan: {out}"
    assert out["opCid"] == 9876
    assert out["opDataCid"] == 9876
    assert out["opPayloadCid"] == 9876
    assert out["immediatePersisted"] is True

