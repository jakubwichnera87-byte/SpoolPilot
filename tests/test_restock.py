import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

SAMPLE = json.loads((Path(__file__).parent / "fixtures/restock.json").read_text())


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
