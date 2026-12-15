"""Regression tests for v8.3.77: Spool archive / finish persistence & zero-resurrection."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
ANDROID_HTML = ROOT / "android" / "assets" / "www" / "index.html"
FRONTEND_JS = ROOT / "frontend" / "app.js"
BACKEND_MAIN = ROOT / "backend" / "main.py"
BACKEND_CLOUD = ROOT / "backend" / "bambu_cloud.py"


def _isolate_db(monkeypatch, tmp_path: Path):
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_path = tmp_path / "spoolpilot_v8377.db"
    monkeypatch.setattr(db_mod, "DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "DB_PATH", db_path, raising=False)
    asyncio.run(db_mod.init_db())
    return db_mod, main_mod


def test_backend_archive_and_finish_persist_across_dashboard_spools_and_bundle(monkeypatch, tmp_path):
    _, main_mod = _isolate_db(monkeypatch, tmp_path)

    with TestClient(main_mod.app) as client:
        # 1. Create Bambu PLA Matte Ivory White with RFID & cloud_spool_id
        r1 = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "Ivory White",
                "color_hex": "#FFFFFF",
                "label_weight": 1000,
                "core_weight": 250,
                "weight_used": 910,
                "tray_uuid": "AABBCCDDEEFF1122",
                "tag_uid": "AABBCCDDEEFF1122",
                "is_rfid": True,
                "cloud_spool_id": 77101,
                "client_uuid": "uuid-ivory-white-1",
            },
        )
        assert r1.status_code == 200, r1.text
        sid1 = r1.json()["id"]

        # Archive via DELETE
        rd = client.delete(f"/api/spools/{sid1}")
        assert rd.status_code == 200, rd.text
        assert rd.json()["archived"] is True

        # Must NOT appear in active /api/spools, /api/dashboard, or /api/mobile/bundle active spools
        active_spools = client.get("/api/spools").json()
        assert all(s["id"] != sid1 for s in active_spools)
        all_spools = client.get("/api/spools?include_archived=true").json()
        assert any(s["id"] == sid1 and s["archived"] for s in all_spools)

        dash = client.get("/api/dashboard").json()
        assert all(s["id"] != sid1 for s in dash["spools"])
        assert dash["archived_spools_count"] >= 1

        bundle = client.get("/api/mobile/bundle").json()
        assert all(s["id"] != sid1 for s in bundle["spools"])
        assert any(s["id"] == sid1 and s["archived"] for s in bundle["archived_spools"])
        assert 77101 in bundle["deleted_cloud_spool_ids"]

        # 2. Create a second Ivory White and finish via /api/mobile/sync-ops (`spool_finish`)
        r2 = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "Ivory White #2",
                "color_hex": "#F8F8F2",
                "label_weight": 1000,
                "core_weight": 250,
                "weight_used": 950,
                "cloud_spool_id": 77102,
            },
        )
        assert r2.status_code == 200
        sid2 = r2.json()["id"]

        rs = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op-finish-ivory-2",
                        "kind": "spool_finish",
                        "spool_id": sid2,
                        "cloud_spool_id": 77102,
                    }
                ]
            },
        )
        assert rs.status_code == 200, rs.text
        assert rs.json()["applied"] >= 1

        bundle2 = client.get("/api/mobile/bundle").json()
        assert all(s["id"] != sid2 for s in bundle2["spools"])
        assert any(s["id"] == sid2 and s["archived"] and s["remaining_g"] == 0.0 for s in bundle2["archived_spools"])
        assert 77102 in bundle2["deleted_cloud_spool_ids"]


def test_backend_bambu_cloud_sync_never_resurrects_archived_ivory_white(monkeypatch, tmp_path):
    db_mod, main_mod = _isolate_db(monkeypatch, tmp_path)
    import backend.bambu_cloud as bc_mod

    with TestClient(main_mod.app) as client:
        # Spool archived WITHOUT cloud_spool_id saved locally, only RFID + client_uuid + id
        r = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "Ivory White",
                "color_hex": "#FFFFFF",
                "label_weight": 1000,
                "core_weight": 250,
                "weight_used": 990,
                "tray_uuid": "1122334455667788",
                "tag_uid": "1122334455667788",
                "is_rfid": True,
                "client_uuid": "mob-uuid-ivory-999",
            },
        )
        assert r.status_code == 200
        sid = r.json()["id"]
        assert client.delete(f"/api/spools/{sid}").status_code == 200

        async def _seed_cloud_and_sync():
            conn = await db_mod.get_db()
            try:
                await db_mod.set_setting(conn, "bambu_cloud_token", "dummy-token")
                await db_mod.set_setting(conn, "bambu_cloud_region", "global")
                await conn.commit()
            finally:
                await conn.close()

            fake_cloud_hits = [
                # Hit 1: matches archived spool by RFID (no cloud_spool_id on local spool!)
                {
                    "id": 99001,
                    "RFID": "1122334455667788",
                    "filamentVendor": "Bambu Lab",
                    "filamentType": "PLA",
                    "filamentName": "PLA Matte",
                    "colorName": "Ivory White",
                    "color": "FFFFFF",
                    "totalNetWeight": 1000,
                    "netWeight": 200,
                    "note": "",
                },
                # Hit 2: matches archived spool by client_uuid in note
                {
                    "id": 99002,
                    "RFID": "",
                    "filamentVendor": "Bambu Lab",
                    "filamentType": "PLA",
                    "filamentName": "PLA Matte",
                    "colorName": "Ivory White",
                    "color": "FFFFFF",
                    "totalNetWeight": 1000,
                    "netWeight": 200,
                    "note": "UUID:mob-uuid-ivory-999",
                },
                # Hit 3: matches archived spool by SpoolPilot #<id> note tag
                {
                    "id": 99003,
                    "RFID": "",
                    "filamentVendor": "Bambu Lab",
                    "filamentType": "PLA",
                    "filamentName": "PLA Matte",
                    "colorName": "Ivory White",
                    "color": "FFFFFF",
                    "totalNetWeight": 1000,
                    "netWeight": 200,
                    "note": f"SpoolPilot #{sid} synced",
                },
            ]
            with patch.object(bc_mod, "fetch_cloud_filament_v2", AsyncMock(return_value=fake_cloud_hits)):
                res = await bc_mod.sync_cloud_filament_manager()
                return res

        sync_res = asyncio.run(_seed_cloud_and_sync())
        assert sync_res["ok"] is True
        assert sync_res.get("imported_from_cloud", 0) == 0

        # Active spools must remain empty — zero resurrection!
        assert client.get("/api/spools").json() == []


def test_android_mobile_cloud_import_and_sync_guards_behavioral():
    """Run real Node.js checks against extracted Android functions to verify zero resurrection."""
    html = ANDROID_HTML.read_text(encoding="utf-8")

    # Verify static presence of key v8.3.77 fixes
    assert "const _SPOOL_OP_KINDS = new Set([" in html
    assert '"spool_finish"' in html
    assert "_inFlightSpoolOpsCount" in html
    assert "_inFlightSpoolDelCount" in html
    assert "_resolveCloudIdForArchive" in html
    assert "archivedRfids" in html
    assert "archivedUuids" in html
    assert "archivedIds" in html
    assert "saveStore();" not in html

    # Verify PC frontend hardening
    pc_js = FRONTEND_JS.read_text(encoding="utf-8")
    assert "window.archiveSpool = async (spoolId) => {" in pc_js
    arch_slice = pc_js[pc_js.index("window.archiveSpool = async (spoolId) => {"):pc_js.index("window.restoreSpool = async")]
    assert "try {" in arch_slice
    assert "state._archivedCache = null;" in arch_slice
    assert "await loadDashboard();" in arch_slice

    # Verify backend finish_spool reloads active printer meta
    b_main = BACKEND_MAIN.read_text(encoding="utf-8")
    fin_idx = b_main.index("async def finish_spool(")
    fin_end = b_main.index("async def record_spool_drying(", fin_idx)
    fin_slice = b_main[fin_idx:fin_end]
    assert "await hub.reload_active_printer_meta()" in fin_slice

    # Behavioral Node.js check for importNewCloudSpoolsOnMobile()
    fn_start = html.index("async function importNewCloudSpoolsOnMobile(")
    fn_end = html.index("async function pushSpoolWeightToBambuCloud(", fn_start)
    fn_code = html[fn_start:fn_end]

    js_harness = f"""
    const store = {{
      spools: [],
      archived_spools: [
        {{
          id: 42,
          brand: "Bambu Lab",
          material: "PLA",
          subtype: "Matte",
          color_name: "Ivory White",
          tray_uuid: "DEADBEEF12345678",
          tag_uid: "DEADBEEF12345678",
          client_uuid: "cu-ivory-42",
          cloud_spool_id: null,
          archived: true
        }}
      ],
      deleted_cloud_spool_ids: [],
      pending_ops: []
    }};
    let _tmp = -100;
    const _nextMobTempId = () => --_tmp;
    const makeMobOpId = () => "op_" + Math.random().toString(36).slice(2);
    const persist = () => {{}};
    async function fetchCloudFilamentInventoryHits() {{
      return [
        {{ id: 8801, RFID: "DEADBEEF12345678", filamentVendor: "Bambu Lab", filamentType: "PLA", filamentName: "PLA Matte", colorName: "Ivory White", color: "FFFFFF", totalNetWeight: 1000, netWeight: 120, note: "" }},
        {{ id: 8802, RFID: "", filamentVendor: "Bambu Lab", filamentType: "PLA", filamentName: "PLA Matte", colorName: "Ivory White", color: "FFFFFF", totalNetWeight: 1000, netWeight: 120, note: "UUID:cu-ivory-42" }},
        {{ id: 8803, RFID: "", filamentVendor: "Bambu Lab", filamentType: "PLA", filamentName: "PLA Matte", colorName: "Ivory White", color: "FFFFFF", totalNetWeight: 1000, netWeight: 120, note: "SpoolPilot #42" }},
        {{ id: 8804, RFID: "AAAABBBBCCCCDDDD", filamentVendor: "Bambu Lab", filamentType: "PETG", filamentName: "PETG HF", colorName: "Black", color: "111111", totalNetWeight: 1000, netWeight: 900, note: "" }}
      ];
    }}
    {fn_code}
    (async () => {{
      const imported = await importNewCloudSpoolsOnMobile("https://api.bambulab.com", "tok");
      console.log(JSON.stringify({{
        imported,
        active_colors: store.spools.map(s => s.color_name),
        deleted_cloud_ids: store.deleted_cloud_spool_ids.sort((a,b) => a-b)
      }}));
    }})();
    """
    proc = subprocess.run(["node", "-e", js_harness], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout.strip())
    assert out["imported"] == 1, f"Expected only genuinely new PETG spool imported, got: {out}"
    assert out["active_colors"] == ["Black"], f"Ivory White resurrected! {out}"
    assert out["deleted_cloud_ids"] == [8801, 8802, 8803]
