import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend.core import hub
from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

PREVIEW = "/api/backup/preview-json"
APPLY = "/api/backup/apply-json"
BUNDLE = json.loads((Path(__file__).parent / "fixtures/backup_preview.json").read_text())


def test_preview_isolated_apply_exactly_reviewed_data(tmp_path, monkeypatch):
    db = _setup_isolated_db(tmp_path, monkeypatch)
    safety = db.parent / "pre_restore_safety.db"
    with sqlite3.connect(db) as conn, TestClient(app) as client:
        conn.execute("INSERT INTO spools (material, weight_used) VALUES ('ABS', 120)")
        conn.commit()
        preview = client.post(PREVIEW, json={"bundle": BUNDLE})
        assert preview.is_success, preview.text
        plan = preview.json()
        assert plan["before"]["remaining_g"] == 880
        assert plan["after"]["active"] == plan["after"]["archived"] == 1
        assert plan["after"]["remaining_g"] == 876.55
        assert plan["materials"] == json.loads((Path(__file__).parent / "fixtures/backup_materials.json").read_text())
        assert plan["after"]["favorites"] == plan["after"]["maintenance_logs"] == 0
        assert plan["after"]["prints"] == plan["after"]["shopping_list"] == plan["after"]["spool_drying_logs"] == 1
        assert "Jade" not in preview.text and "safety_backup_path" not in preview.text
        assert not safety.exists()
        assert conn.execute("SELECT material FROM spools").fetchall() == [("ABS",)]
        req = {"bundle": BUNDLE, "revision": plan["revision"]}
        assert client.post(APPLY, json={"bundle": BUNDLE}).status_code == 409
        assert client.post(APPLY, json={**req, "bundle": {**BUNDLE, "prints": []}}).status_code == 409
        monkeypatch.setitem(hub.state, "gcode_state", "PAUSE")
        assert client.post(APPLY, json=req).status_code == 409
        monkeypatch.setitem(hub.state, "gcode_state", "IDLE")
        conn.execute("UPDATE spools SET weight_used=121")
        conn.commit()
        assert client.post(APPLY, json=req).status_code == 409
        assert not safety.exists()
        req["revision"] = client.post(PREVIEW, json={"bundle": BUNDLE}).json()["revision"]
        applied = client.post(APPLY, json=req)
        assert applied.is_success, applied.text
        assert client.post(APPLY, json=req).status_code == 409
        assert conn.execute("SELECT material, weight_used, core_weight FROM spools WHERE archived=0").fetchone() == ("PLA", 123.45, 0)
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        with sqlite3.connect(safety) as copy:
            assert copy.execute("SELECT material, weight_used FROM spools").fetchall() == [("ABS", 121)]
        exported = client.get("/api/backup/export-json").json()
        again = client.post(PREVIEW, json={"bundle": exported})
        assert again.is_success, again.text
        assert again.json()["before"] == again.json()["after"]
        assert again.json()["materials"] == []
        assert client.post(PREVIEW, json={"bundle": {"path": str(safety)}}).status_code == 400


def test_malformed_backup_cannot_replace_rows_or_safety_copy(tmp_path, monkeypatch):
    db = _setup_isolated_db(tmp_path, monkeypatch)
    safety = db.parent / "pre_restore_safety.db"
    safety.write_bytes(b"untouched")
    with TestClient(app) as client:
        for data in ({"spools": [None]}, {"spools": [{}]}, {"spools": [1]}, {"spools": {}},
                     {"spools": [{"id": 2}, {"id": 2}]}, {"prints": ["oops"]},
                     {**BUNDLE, "archived_spools": [{"id": 9, "material": "different"}]}):
            assert client.post(PREVIEW, json={"bundle": data}).status_code == 400
            assert client.post("/api/backup/import", json=data).status_code == 400
        assert safety.read_bytes() == b"untouched"


def test_preview_does_not_run_migrations_and_preserves_printer_and_slicer_details(tmp_path, monkeypatch):
    db = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as client, sqlite3.connect(db) as conn:
        conn.execute("""INSERT INTO prints (printer_id, title, settings_json, objects_json, created_at)
                        VALUES (1, 'Mixed plate', '{"layer_height":0.2}', '[{"id":2}]', '2026-01-02')""")
        conn.commit()
        backup = client.get("/api/backup/export-json")
        assert "no-store" in backup.headers["cache-control"]
        bundle = backup.json()
        conn.execute("DELETE FROM prints")
        conn.execute("DELETE FROM color_catalog")
        conn.commit()
        review = client.post(PREVIEW, json={"bundle": bundle})
        assert review.is_success, review.text
        assert conn.execute("SELECT COUNT(*) FROM color_catalog").fetchone()[0] == 0
        result = client.post(APPLY, json={"bundle": bundle, "revision": review.json()["revision"]})
        assert result.is_success, result.text
        pid, settings, objects, created = conn.execute(
            "SELECT printer_id, settings_json, objects_json, created_at FROM prints").fetchone()
        assert (pid, json.loads(settings), json.loads(objects), created) == (1, {"layer_height": 0.2}, [{"id": 2}], "2026-01-02")


def test_unconfigured_pc_export_does_not_replace_destination_printers(tmp_path, monkeypatch):
    db = _setup_isolated_db(tmp_path, monkeypatch)
    sample = json.loads((Path(__file__).parent / "fixtures/backup_unconfigured.json").read_text())
    with sqlite3.connect(db) as conn, TestClient(app) as client:
        conn.execute("INSERT INTO printers (name, serial_number) VALUES ('Second printer', 'QA2')")
        conn.commit()
        printers = conn.execute("SELECT id, name, serial_number FROM printers ORDER BY id").fetchall()
        assert len(printers) == 2
        review = client.post(PREVIEW, json={"bundle": sample}).json()
        assert review["before"]["printers"] == review["after"]["printers"] == 2
        assert review["after"]["remaining_g"] == 730
        result = client.post(APPLY, json={"bundle": sample, "revision": review["revision"]})
        assert result.is_success, result.text
        assert conn.execute("SELECT id, name, serial_number FROM printers ORDER BY id").fetchall() == printers


def test_print_start_during_import_rolls_back_the_transaction(tmp_path, monkeypatch):
    from backend.backup_sync import _import_json_bundle_sync

    db = _setup_isolated_db(tmp_path, monkeypatch)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO spools (material, weight_used) VALUES ('ABS', 120)")
        conn.commit()
        payload = json.dumps(BUNDLE).encode()
        plan = _import_json_bundle_sync(payload, db, preview=True)
        idle = iter([True, False])
        result = _import_json_bundle_sync(payload, db, revision=plan["revision"], can_apply=lambda: next(idle))
        assert result["stale"] and not result["ok"]
        assert conn.execute("SELECT material FROM spools").fetchall() == [("ABS",)]
        assert conn.execute("SELECT COUNT(*) FROM prints").fetchone()[0] == 0


def test_unpaired_lan_has_no_backup_access(tmp_path, monkeypatch):
    import backend.main as main
    _setup_isolated_db(tmp_path, monkeypatch)
    monkeypatch.delenv("SPOOLPILOT_ALLOW_LAN_UI", raising=False)
    monkeypatch.setattr(main, "_is_local_request", lambda request: False)
    with TestClient(app) as client:
        assert client.get("/api/backup/export-json").status_code == 403
        for path in (PREVIEW, APPLY):
            assert client.post(path, json={"bundle": BUNDLE}).status_code == 403


def test_offline_or_background_print_keeps_restore_locked(tmp_path, monkeypatch):
    from types import SimpleNamespace

    db = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as client:
        monkeypatch.setitem(hub.state, "gcode_state", "OFFLINE")
        monkeypatch.setattr(hub, "_printer_sessions", {41: SimpleNamespace(finalized=False)})
        plan = client.post(PREVIEW, json={"bundle": BUNDLE}).raise_for_status().json()
        assert plan["print_pending"]
        assert client.post(APPLY, json={"bundle": BUNDLE, "revision": plan["revision"]}).status_code == 409
        monkeypatch.setitem(hub.state, "gcode_state", "IDLE")
        assert client.post("/api/backup/import", json=BUNDLE).status_code == 409
        hub._printer_sessions[41].finalized = True
        monkeypatch.setattr(hub, "_finalizing_print_ids", {59})
        assert client.post("/api/backup/import-json", json=BUNDLE).status_code == 409
        hub._finalizing_print_ids.clear()
        assert not (db.parent / "pre_restore_safety.db").exists()
        assert not client.post(PREVIEW, json={"bundle": BUNDLE}).json()["print_pending"]
        assert client.post(APPLY, json={"bundle": BUNDLE, "revision": plan["revision"]}).is_success


def test_restore_after_reboot_waits_for_recorded_feed_to_close(tmp_path, monkeypatch):
    db = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as client, sqlite3.connect(db) as conn:
        monkeypatch.setitem(hub.state, "gcode_state", "OFFLINE")
        conn.execute("INSERT INTO prints (printer_id,title,status,active_feed_json) "
                     "SELECT id,'Interrupted job','printing','{}' FROM printers LIMIT 1")
        conn.commit()
        plan = client.post(PREVIEW, json={"bundle": BUNDLE}).raise_for_status().json()
        assert plan["print_pending"]
        image = client.get("/api/backup/download").raise_for_status().content
        assert client.post("/api/backups/restore", files={"file": ("old.db", image)}).status_code == 409
        conn.execute("UPDATE prints SET status='finalizing'")
        conn.commit()
        assert client.post("/api/backup/import-json", json=BUNDLE).status_code == 409
        assert not (db.parent / "pre_restore_safety.db").exists()
        conn.execute("UPDATE prints SET status='completed', grams_deducted=1")
        conn.commit()
        assert not client.post(PREVIEW, json={"bundle": BUNDLE}).json()["print_pending"]
        assert client.post(APPLY, json={"bundle": BUNDLE, "revision": plan["revision"]}).status_code == 409


def test_sqlite_restore_rechecks_idle_after_staging(tmp_path, monkeypatch):
    from backend.backup_sync import _restore_db_sync

    db = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as client, sqlite3.connect(db) as conn:
        image = client.get("/api/backup/download").raise_for_status().content
        conn.execute("INSERT INTO spools (material, weight_used) VALUES ('PLA', 77)")
        conn.commit()
        idle = iter([True, False])
        result = _restore_db_sync(image, "snapshot.db", None, db, can_apply=lambda: next(idle))
        assert not result["ok"] and result["stale"]
        assert conn.execute("SELECT weight_used FROM spools").fetchall() == [(77,)]
