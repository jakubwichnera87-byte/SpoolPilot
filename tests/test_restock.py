import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

SAMPLE = json.loads((Path(__file__).parent / "fixtures/restock.json").read_text())


@pytest.mark.asyncio
@pytest.mark.parametrize("price", [0.0, 0.50, 62.90])
async def test_user_price_including_free_stock(tmp_path, monkeypatch, price):
    from backend import burn_rate, db
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    await db.init_db()
    conn = await db.get_db()
    try:
        rows = [dict(SAMPLE["spools"][-1])]
        result = await burn_rate.enrich_spools_with_burn_rate(conn, rows, {"default_cost_per_kg": price})
        assert result["items"][0]["unit_roll_price_pln"] == price
    finally:
        await conn.close()


def test_offline_mixed_split_survives_replay_and_transfer(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        body = {"ops": [{"kind": "shop_add", "op_id": "mixed", "shop_data": SAMPLE["mixed_order"]}]}
        assert api.post("/api/mobile/sync-ops", json=body).json()["applied"] == 1
        assert api.post("/api/mobile/sync-ops", json=body).json()["skipped_duplicates"] == 1
        row, = api.get("/api/backup/export-json").json()["shopping_items"]
        assert row["refill_qty"] == 3 and row["qty"] == 5
        result = api.post(f"/api/shopping-list/{row['id']}/to-stock", json={}).raise_for_status().json()
        assert result["refill_added"] == 3 and result["with_spool_added"] == 2


def test_partial_deliveries_check_snapshot_and_replay_through_receipt(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        add = {"kind": "shop_add", "op_id": "original", "shop_data": SAMPLE["mixed_order"]}
        sync = "/api/mobile/sync-ops"
        api.post(sync, json={"ops": [add]}).raise_for_status()
        item, = api.get("/api/shopping-list").json()["items"]
        path = f"/api/shopping-list/{item['id']}/to-stock"
        invalid = dict(SAMPLE["delivery"], count=4, refill_count=1)
        assert api.post(path, json=invalid).status_code == 422
        take = {"kind": "shop_to_stock", "op_id": "first", "shop_item_id": -10, "shop_op_id": "original",
                "shop_data": SAMPLE["delivery"], "stock_temp_ids": [-11, -12]}
        result = api.post(sync, json={"ops": [add, take]}).raise_for_status().json()
        assert result["skipped_duplicates"] == result["applied"] == 1
        assert set(result["id_map"]) == {"-11", "-12"}
        replay = api.post(sync, json={"ops": [take]}).raise_for_status().json()
        assert replay["id_map"] == result["id_map"] and replay["skipped_duplicates"] == 1
        item, = api.get("/api/shopping-list").json()["items"]
        assert item["qty"] == 3 and item["refill_qty"] == 2 and not item["is_refill"]
        assert api.post(path, json=SAMPLE["delivery"]).status_code == 412
        delete = {"op_id": "stale", "kind": "shop_del", "shop_op_id": "original",
                  "shop_data": SAMPLE["delivery"]}
        assert api.post(sync, json={"ops": [delete]}).json()["rejected_op_ids"] == ["stale"]
        pc = dict(count=1, refill_count=0, expected_qty=3, expected_refill_qty=2, op_id="second")
        assert api.post(path, json=pc).json()["remaining_qty"] == 2
        assert api.post(path, json=pc).json()["deduplicated"]
        item, = api.get("/api/shopping-list").json()["items"]
        assert item["qty"] == 2 and item["is_refill"]
        assert api.post(path, json={}).json()["deleted"]
        rolls = api.get("/api/spools").json()
        assert len(rolls) == 5 and sum(bool(s["is_refill"]) for s in rolls) == 3
        assert api.post(sync, json={"ops": [take]}).json()["id_map"] == result["id_map"]


def test_limits_apply_to_combined_stock_and_survive_export_and_sync(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        review = api.post("/api/backup/preview-json", json={"bundle": SAMPLE}).json()
        api.post("/api/backup/apply-json", json={"bundle": SAMPLE, "revision": review["revision"]}).raise_for_status()
        items = api.get("/api/shopping-list").json()["suggestions"]
        assert [(x["remaining_g"], x["threshold_g"], x["color_name"]) for x in items] == [(300, 300, "Dune")]
        for endpoint in ["/api/dashboard", "/api/mobile/bundle", "/api/backup/export-json"]:
            assert api.get(endpoint).json()["settings"]["material_reserves_g"] == {"PLA": 300, "PETG": 0}
        api.patch("/api/settings", json={"material_reserves_g": {"pla ": 298, "PETG": 0}}).raise_for_status()
        assert api.get("/api/shopping-list").json()["suggestions"] == []
        op = {"kind": "settings_patch", "op_id": "limits", "settings_data": {"material_reserves_g": {"PETG": 30}}}
        assert api.post("/api/mobile/sync-ops", json={"ops": [op]}).json()["applied"] == 1
        assert [x["color_name"] for x in api.get("/api/shopping-list").json()["suggestions"]] == ["Blue"]


@pytest.mark.parametrize("bad", [{"PLA": -1}, {"PETG": 51000}, {"ABS": True}, {"": 100}, [], {"PLA": 1, "pla": 2}])
def test_bad_limit_rejected_at_all_entry_points(tmp_path, monkeypatch, bad):
    _setup_isolated_db(tmp_path, monkeypatch)
    payload = {"material_reserves_g": bad}
    with TestClient(app) as api:
        assert api.patch("/api/settings", json=payload).status_code == 422
        assert api.post("/api/backup/preview-json", json={"bundle": {"settings": payload, "spools": []}}).status_code == 400
        op = {"kind": "settings_patch", "op_id": "bad-limit", "settings_data": payload}
        assert api.post("/api/mobile/sync-ops", json={"ops": [op]}).json()["rejected_op_ids"] == ["bad-limit"]
        assert api.get("/api/dashboard").json()["settings"]["material_reserves_g"] == {}


def test_quick_restock_handles_lost_confirmation_and_mobile_ids(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    source = SAMPLE["spools"][0]
    with TestClient(app) as api:
        create = {"kind": "spool_create", "op_id": "roll1", "client_temp_id": -31, "spool_data": source}
        draft = {**source, "only_if_missing": True, "source_spool_id": -31, "qty": 1}
        buy = {"kind": "shop_add", "op_id": "order1", "shop_data": draft}
        def sync(*ops):
            return api.post("/api/mobile/sync-ops", json={"ops": list(ops)}).raise_for_status().json()
        ack = sync(create, buy)
        assert ack["applied"] == 2, ack
        assert sync(create, buy)["skipped_duplicates"] == 2
        item = api.get("/api/shopping-list").json()["items"][0]
        assert item["source_spool_id"] == ack["id_map"]["-31"]
        assert item["is_refill"] and item["label_weight"] == 750
        other = {**draft, "op_id": "order2", "source_spool_id": item["source_spool_id"]}
        assert api.post("/api/shopping-list", json=other).json()["deduplicated"]
        assert api.get("/api/shopping-list").json()["suggestions"] == []
        api.post(f"/api/shopping-list/{item['id']}/to-stock", json={}).raise_for_status()
        assert sync(buy)["skipped_duplicates"] == 1
        assert api.get("/api/shopping-list").json()["items"] == []
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT label_weight,core_weight,cost_per_kg,is_refill FROM spools ORDER BY id DESC LIMIT 1").fetchone() == (750, 170, 68, 1)
            assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_different_pack_sizes_are_separate(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        for weight in [750, 1000, 750]:
            api.post("/api/shopping-list", json={"label_weight": weight, "color_name": "Lime"}).raise_for_status()
        rows = api.get("/api/shopping-list").json()["items"]
        assert sorted((row["label_weight"], row["qty"]) for row in rows) == [(750, 2), (1000, 1)]
