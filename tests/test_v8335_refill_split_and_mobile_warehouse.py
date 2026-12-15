"""Regression tests for SpoolPilot v8.3.35:
- Mixed Refill / With-Spool shopping split (`refill_qty` + `spool_qty`)
- Merging same filament regardless of `is_refill`
- `POST /api/shopping-list/{id}/to-stock` creating exact `spool_qty` with-spool + `refill_qty` refill spools
- Offline mobile sync-ops for `spool_refill` and `spool_restore`
- `/api/mobile/bundle` returning `archived_spools` for Android Filament Warehouse
- PC (`frontend/app.js`) and Android (`android/assets/www/index.html`) refill & mobile warehouse UI contracts.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend import main as m

REPO_ROOT = Path(__file__).resolve().parent.parent
PC_APP_JS = REPO_ROOT / "frontend" / "app.js"
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"


def test_shopping_list_mixed_refill_and_with_spool_split_and_merge(tmp_path, monkeypatch):
    """POST/PATCH/GET /api/shopping-list must support buying N rolls split across Refill and With Spool,
    merge repeat additions of the same filament into one row, and expose accurate totals & stock summary."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        # Seed 2 active spools (1 with spool, 1 refill) + 1 archived reusable spool
        sp1 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 100, "is_refill": False,
        }).json()
        sp2 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Jade White", "rgba": "FFFFFFFF", "label_weight": 1000, "weight_used": 200, "is_refill": True,
        }).json()
        sp3 = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PETG", "subtype": "Basic",
            "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 1000, "is_refill": False,
        }).json()
        assert client.delete(f"/api/spools/{sp3['id']}").status_code == 200
        assert sp1["is_refill"] is False
        assert sp2["is_refill"] is True

        # Add 4 rolls: 2x Refill + 2x With Spool
        r1 = client.post("/api/shopping-list", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Black", "color_hex": "#000000",
            "qty": 4, "refill_qty": 2, "spool_qty": 2, "is_refill": False,
        })
        assert r1.status_code == 200
        it = r1.json()
        assert it["qty"] == 4
        assert it["refill_qty"] == 2
        assert it["spool_qty"] == 2
        assert it["is_refill"] is False

        # Adding 1 more Refill of the SAME filament must merge into the same row (qty=5, refill=3, spool=2)
        r2 = client.post("/api/shopping-list", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Black", "color_hex": "#000000",
            "qty": 1, "refill_qty": 1, "spool_qty": 0, "is_refill": True,
        })
        assert r2.status_code == 200
        merged = r2.json()
        assert merged["id"] == it["id"]
        assert merged["qty"] == 5
        assert merged["refill_qty"] == 3
        assert merged["spool_qty"] == 2

        # PATCH split directly -> 4x Refill + 1x With Spool
        rp = client.patch(f"/api/shopping-list/{it['id']}", json={"refill_qty": 4, "spool_qty": 1, "qty": 5})
        assert rp.status_code == 200
        patched = rp.json()
        assert patched["qty"] == 5
        assert patched["refill_qty"] == 4
        assert patched["spool_qty"] == 1
        assert patched["is_refill"] is False

        # GET /api/shopping-list must return full summary including stock counts + archived reusable spools
        g = client.get("/api/shopping-list").json()
        assert len(g["items"]) == 1
        summary = g["summary"]
        assert summary["total_rolls"] == 5
        assert summary["total_refills"] == 4
        assert summary["total_with_spool"] == 1
        assert summary["stock_total"] == 2
        assert summary["stock_refills"] == 1
        assert summary["stock_with_spool"] == 1
        assert summary["archived_reusable_spools"] == 1

        # Bought -> to-stock must create exact 1x With Spool (is_refill=False) + 4x Refill (is_refill=True)
        rt = client.post(f"/api/shopping-list/{it['id']}/to-stock")
        assert rt.status_code == 200
        body = rt.json()
        assert body["with_spool_added"] == 1
        assert body["refill_added"] == 4
        assert len(body["spool_ids"]) == 5

        created_spools = [
            s for s in client.get("/api/spools").json() if s["id"] in body["spool_ids"]
        ]
        assert len(created_spools) == 5
        assert sum(1 for s in created_spools if s["is_refill"]) == 4
        assert sum(1 for s in created_spools if not s["is_refill"]) == 1


def test_mobile_sync_ops_spool_refill_and_restore_and_bundle_archive(tmp_path, monkeypatch):
    """Offline Android ops `spool_refill` and `spool_restore` must apply cleanly via /api/mobile/sync-ops,
    and /api/mobile/bundle must include `archived_spools` for the mobile Filament Warehouse."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        sp_active = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Red", "rgba": "FF0000FF", "label_weight": 1000, "weight_used": 0, "is_refill": False,
        }).json()
        sp_arch = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PETG", "subtype": "HF",
            "color_name": "Gray", "rgba": "888888FF", "label_weight": 1000, "weight_used": 950, "is_refill": True,
        }).json()
        assert client.delete(f"/api/spools/{sp_arch['id']}").status_code == 200

        # Mobile bundle must separate active spools vs archived_spools
        bundle = client.get("/api/mobile/bundle").json()
        assert any(s["id"] == sp_active["id"] for s in bundle["spools"])
        assert not any(s["id"] == sp_arch["id"] for s in bundle["spools"])
        assert any(s["id"] == sp_arch["id"] for s in bundle["archived_spools"])

        # Replay offline spool_refill (False -> True) and spool_restore (archived -> active)
        sync_res = client.post("/api/mobile/sync-ops", json={
            "ops": [
                {"op_id": "op-refill-1", "kind": "spool_refill", "spool_id": sp_active["id"], "is_refill": True},
                {"op_id": "op-restore-1", "kind": "spool_restore", "spool_id": sp_arch["id"]},
            ]
        })
        assert sync_res.status_code == 200
        sbody = sync_res.json()
        assert sbody["applied"] == 2

        spools_after = {s["id"]: s for s in client.get("/api/spools").json()}
        assert spools_after[sp_active["id"]]["is_refill"] is True
        assert sp_arch["id"] in spools_after
        assert spools_after[sp_arch["id"]]["archived"] is False


def test_pc_and_android_refill_split_and_mobile_warehouse_ui_contracts():
    """Verify PC and Android templates/scripts contain all v8.3.35 Refill split & Mobile Warehouse hooks."""
    pc_js = PC_APP_JS.read_text(encoding="utf-8")
    mob_html = ANDROID_HTML.read_text(encoding="utf-8")

    # PC Shopping split & Spools refill toggle/filter
    for token in [
        "shopSplitOf(",
        "window.shopAdjustSplit",
        "shop-add-spool-qty",
        "shop-add-refill-qty",
        "window.toggleSpoolRefill",
        '"with_spool"',
        '"refill"',
    ]:
        assert token in pc_js, f"Missing PC token: {token}"

    # Android Filament Warehouse & Refill split
    for token in [
        'id="mob-warehouse-summary"',
        'id="mob-spool-sort"',
        'id="sf-spool-btn"',
        'id="sf-refill-btn"',
        'id="sf-arch-btn"',
        'id="se-is-refill"',
        'id="se-type-spool-btn"',
        'id="se-type-refill-btn"',
        "function setMobEditorRefill(",
        "function mobShopSplit(",
        "function mobShopAdjustSplit(",
        "function mobRestoreSpool(",
        'id="ms-spool-qty"',
        'id="ms-refill-qty"',
        '"spool_refill"',
        '"spool_restore"',
        "archived_spools",
    ]:
        assert token in mob_html, f"Missing Android token: {token}"
