"""Changing a favorite must target the right job and leave all accounting intact."""
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient

from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

JOBS = json.loads((Path(__file__).parent / "fixtures/repeat_batch.json").read_text())["jobs"]


def test_favorite_replay_and_changed_local_id(tmp_path, monkeypatch):
    path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        with sqlite3.connect(path) as db:
            for job in JOBS:
                db.execute("""INSERT INTO prints (id, title, status, filament_grams, cloud_task_id, is_favorite)
                              VALUES (?, ?, ?, ?, ?, ?)""",
                           (job["id"], job["title"], job["status"], job["filament_grams"],
                            job.get("cloud_task_id"), int(job.get("is_favorite", False))))
        def marked():
            return [p["id"] for p in api.get("/api/prints", params={"favorites_only": True}).json()["items"]]
        def sync(name, **kw):
            op = dict(kind="print_fav", op_id=name, **kw)
            return api.post("/api/mobile/sync-ops", json={"ops": [op]}).raise_for_status().json()

        assert marked() == [29]
        assert sync("remove", print_id=31, cloud_task_id="9923901", is_favorite=False)["applied"] == 1
        assert not marked()
        assert sync("reused", print_id=31, is_favorite=True, print_data={"title": "Different"})["skipped_stale"] == 1
        assert not marked()
        assert sync("pending", cloud_task_id="waiting", is_favorite=True)["unapplied_op_ids"] == ["pending"]
        assert sync("add", print_id=31, is_favorite=True, print_data={"title": "Coaster set"})["applied"] == 1
        assert marked() == [31]
        api.patch("/api/prints/31", json={"is_favorite": False}).raise_for_status()
        assert sync("add", print_id=31, is_favorite=True)["skipped_duplicates"] == 1
        assert not marked()
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT title, status, filament_grams FROM prints WHERE id=31").fetchone() == (
                "Coaster set", "completed", 62.5)
            assert db.execute("SELECT count(*) FROM spool_usage_logs").fetchone()[0] == 0
