"""Portable Android backups can contain negative IDs until the phone connects to a PC."""
import json
import sqlite3

from backend.backup_sync import _import_json_bundle_sync
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db


def test_remap_temporary_spools_across_history_drying_ams_and_shopping(tmp_path, monkeypatch):
    db_path = _setup_isolated_db(tmp_path, monkeypatch)
    temp = -1700000000000
    data = {
        "spools": [{"id": temp, "brand": "QA", "material": "PLA", "weight_used": 17.9, "rgba": "ABCDDFFF"},
                   {"id": 8, "brand": "QA", "material": "PETG", "weight_used": 0}],
        "slots": [{"ams_id": 0, "slot_id": 2, "spool_id": temp, "manual_lock": True}],
        "prints": [
            {"id": -1, "title": "Trial", "status": "completed", "filament_grams": 17.9,
             "slot_breakdown": [{"spool_id": temp, "grams": 17.9}]},
            {"id": -2, "title": "Note", "status": "completed", "filament_grams": 5,
             "slot_breakdown": [{"spool_id": None, "history_spool_id": temp, "grams": 5}]},
        ],
        "drying_logs": [{"spool_id": temp, "duration_minutes": 90, "dried_at": "2025-11-02 12:45:00", "temp_c": 50}],
        "shopping_items": [{"id": -3, "material": "PLA", "source_spool_id": temp, "quantity": 3}],
    }
    for _ in range(2):
        result = _import_json_bundle_sync(json.dumps(data).encode(), db_path)
        assert result["ok"], result
        with sqlite3.connect(db_path) as db:
            sid, used = db.execute("SELECT id, weight_used FROM spools WHERE material='PLA'").fetchone()
            assert sid > 0 and used == 17.9
            assert db.execute("SELECT spool_id,manual_lock FROM slot_assignments WHERE slot_id=2").fetchall() == [(sid, 1)]
            for title, field in [("Trial", "spool_id"), ("Note", "history_spool_id")]:
                raw = db.execute("SELECT slot_breakdown_json FROM prints WHERE title=?", (title,)).fetchone()[0]
                assert json.loads(raw)[0][field] == sid
            assert db.execute("SELECT spool_id,grams_used FROM spool_usage_logs").fetchall() == [(sid, 17.9)]
            assert db.execute("SELECT spool_id,duration_hours FROM spool_drying_logs").fetchall() == [(sid, 1.5)]
            assert db.execute("SELECT source_spool_id,qty FROM shopping_list").fetchall() == [(sid, 3)]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_ambiguous_backup_is_rolled_back_and_safety_copy_survives(tmp_path, monkeypatch):
    db_path = _setup_isolated_db(tmp_path, monkeypatch)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO spools(id,brand,material,weight_used) VALUES(8,'Original','PLA',432.1)")
    for payload in [b'{"spools":', b'[]', b'{"a":1}', b'{"spools":[{"id":-5},{"id":-5}]}']:
        assert not _import_json_bundle_sync(payload, db_path)["ok"]
    for path in [db_path, db_path.parent / "pre_restore_safety.db"]:
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT id,brand,weight_used FROM spools").fetchall() == [(8,"Original",432.1)]
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_preserve_density_custom_drying_and_cleared_timer(tmp_path, monkeypatch):
    db_path = _setup_isolated_db(tmp_path, monkeypatch)
    spools = [
        {"id": 1, "material": "PLA", "density_g_cm3": 1.218, "core_weight": 0, "weight_used": 10.36,
         "drying_started_at": None, "drying_until": None, "drying_target_temp": None,
         "drying": {"custom_interval_days": 0, "drying_started_at":"2026-01-01 09:00:00",
                    "drying_until": "2026-01-01 12:00:00", "drying_target_temp": 48}},
        {"id": 2, "material": "PETG", "density_g_cm3": 1.312,
         "dryer_active": {"started_at":"2026-01-02T09:00:00Z","target_minutes":90,"temp_c":55}},
    ]
    assert _import_json_bundle_sync(json.dumps({"spools":spools}).encode(), db_path)["ok"]
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT density_g_cm3,core_weight,weight_used,dry_interval_days,drying_until FROM spools WHERE id=1").fetchone() == (1.218,0,10.36,0,None)
        assert db.execute("SELECT density_g_cm3,datetime(drying_until),drying_target_temp FROM spools WHERE id=2").fetchone() == (1.312,"2026-01-02 10:30:00",55)
