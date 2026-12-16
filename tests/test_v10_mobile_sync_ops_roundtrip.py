"""End-to-end round-trip verification of SpoolPilot v10 Android offline queue -> PC /api/mobile/sync-ops."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend import db as db_mod
from backend.main import app


def _setup_isolated_db(tmp_path: Path, monkeypatch) -> Path:
    data_dir = tmp_path / "sync_ops_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    db_mod._DB_INITIALIZED = False
    asyncio.run(db_mod.init_db())
    db_path = db_mod.get_db_path()
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            INSERT INTO printers (name, model, serial_number, ams_type, ams_count, is_active)
            VALUES ('A1 Mini Alpha', 'A1 mini', '0309BA123456789', 'AMS Lite', 1, 1)
            """
        )
        conn.commit()
    finally:
        conn.close()
    return db_path


def test_v10_mobile_sync_ops_flat_wire_format_full_chain(tmp_path: Path, monkeypatch):
    """Verify exact flat wire format from v10 flushPendingOpsToPc() applies cleanly end-to-end."""
    db_path = _setup_isolated_db(tmp_path, monkeypatch)
    temp_id = -424242

    ops = [
        {
            "op_id": "op_v10_create_1",
            "kind": "spool_create",
            "ts": "2026-12-15T08:00:00Z",
            "client_temp_id": temp_id,
            "spool_data": {
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "Ash Gray",
                "rgba": "9B9EA0FF",
                "label_weight": 1000,
                "core_weight": 250,
                "cost_per_kg": 99,
            },
        },
        {
            "op_id": "op_v10_slot_2",
            "kind": "slot",
            "ts": "2026-12-15T08:01:00Z",
            "ams_id": 0,
            "slot_id": 1,
            "spool_id": temp_id,
        },
        {
            "op_id": "op_v10_weigh_3",
            "kind": "spool_weigh",
            "ts": "2026-12-15T08:02:00Z",
            "spool_id": temp_id,
            "gross_weight_g": 950.0,
        },
        {
            "op_id": "op_v10_update_4",
            "kind": "spool_update",
            "ts": "2026-12-15T08:03:00Z",
            "spool_id": temp_id,
            "spool_data": {
                "notes": "Edited offline on Android",
                "flow_ratio": 0.98,
                "pa_k": 0.024,
            },
        },
        {
            "op_id": "op_v10_dryer_start_5",
            "kind": "dryer_start",
            "ts": "2026-12-15T08:04:00Z",
            "spool_id": temp_id,
            "duration_hours": 4.0,
            "target_temp_c": 55,
            "started_at": "2026-12-15T08:04:00Z",
        },
        {
            "op_id": "op_v10_dryer_stop_6",
            "kind": "dryer_stop",
            "ts": "2026-12-15T08:05:00Z",
            "spool_id": temp_id,
            "complete": True,
        },
        {
            "op_id": "op_v10_settings_7",
            "kind": "settings_patch",
            "ts": "2026-12-15T08:06:00Z",
            "settings_data": {
                "language": "pl",
                "filament_waste_pct": 2.5,
                "low_spool_threshold_g": 120,
                "bambu_cloud_token": "SHOULD_NEVER_OVERWRITE_SECRET",
            },
        },
        {
            "op_id": "op_v10_hint_8",
            "kind": "cloud_task_spool_map",
            "ts": "2026-12-15T08:07:00Z",
            "cloud_task_id": "99887766",
            "slot_spool_map": {"0:1": temp_id},
        },
        {
            "op_id": "op_v10_repair_9",
            "kind": "repair_accounting",
            "ts": "2026-12-15T08:08:00Z",
            "target_waste_pct": 2.0,
            "reset_ema": True,
        },
    ]

    with TestClient(app) as client:
        r = client.post("/api/mobile/sync-ops", json={"ops": ops})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["ok"] is True
        assert data["unapplied_op_ids"] == [], f"Unexpected unapplied ops: {data}"
        assert data["failed_op_ids"] == [], f"Unexpected failed ops: {data}"
        assert data["rejected_op_ids"] == [], f"Unexpected rejected ops: {data}"
        assert data["applied"] == len(ops)
        real_id = int(data["id_map"][str(temp_id)])
        assert real_id > 0

        # Verify idempotency: resending exact same batch must skip all as duplicates
        r_dup = client.post("/api/mobile/sync-ops", json={"ops": ops})
        assert r_dup.status_code == 200
        dup_data = r_dup.json()
        assert dup_data["applied"] == 0
        assert dup_data["skipped_duplicates"] == len(ops)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        sp = conn.execute("SELECT * FROM spools WHERE id = ?", (real_id,)).fetchone()
        assert sp is not None
        assert sp["color_name"] == "Ash Gray"
        # 950g gross - 250g core = 700g remaining => 300g used
        assert abs(float(sp["weight_used"]) - 300.0) < 0.5
        assert sp["notes"] == "Edited offline on Android"
        assert abs(float(sp["flow_ratio"]) - 0.98) < 0.001
        assert abs(float(sp["pa_k"]) - 0.024) < 0.001
        assert sp["last_dried_at"] is not None

        slot = conn.execute(
            "SELECT spool_id FROM slot_assignments WHERE ams_id = 0 AND slot_id = 1"
        ).fetchone()
        assert slot is not None and int(slot["spool_id"]) == real_id

        lang = conn.execute("SELECT value FROM settings WHERE key = 'language'").fetchone()
        assert lang is not None and lang["value"] == "pl"
        low_thr = conn.execute("SELECT value FROM settings WHERE key = 'low_spool_threshold_g'").fetchone()
        assert low_thr is not None and low_thr["value"] == "120"
        # Security: secret keys must NEVER be written via mobile settings_patch
        tok = conn.execute("SELECT value FROM settings WHERE key = 'bambu_cloud_token'").fetchone()
        assert tok is None or tok["value"] != "SHOULD_NEVER_OVERWRITE_SECRET"

        hints = conn.execute("SELECT value FROM settings WHERE key = 'cloud_task_spool_hints_json'").fetchone()
        assert hints is not None and f'"0:1":{real_id}' in hints["value"]
    finally:
        conn.close()


def test_v10_mobile_sync_ops_legacy_nested_payload_backward_compat(tmp_path: Path, monkeypatch):
    """Verify MobilePendingOp normalizer also accepts legacy nested { id, kind, ts, payload } ops."""
    _setup_isolated_db(tmp_path, monkeypatch)
    legacy_ops = [
        {
            "id": "legacy_op_create_1",
            "kind": "spool_create",
            "ts": "2026-12-15T09:00:00Z",
            "payload": {
                "client_temp_id": -777,
                "brand": "Bambu Lab",
                "material": "PETG",
                "subtype": "Basic",
                "color_name": "Black",
                "rgba": "000000FF",
                "label_weight": 1000,
                "core_weight": 250,
            },
        },
        {
            "id": "legacy_op_settings_2",
            "kind": "settings_patch",
            "ts": "2026-12-15T09:01:00Z",
            "payload": {
                "low_spool_threshold_g": 150,
            },
        },
    ]

    with TestClient(app) as client:
        r = client.post("/api/mobile/sync-ops", json={"ops": legacy_ops})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["ok"] is True
        assert data["applied"] == 2
        assert data["unapplied_op_ids"] == []
        assert data["failed_op_ids"] == []
        assert int(data["id_map"]["-777"]) > 0


def test_v10_ui_backend_contracts_drying_duplicates_settings_backups_shopping(tmp_path: Path, monkeypatch):
    """Regression guard locking down all 1:1 UI <-> FastAPI contracts audited in v10 Alpha."""
    db_path = _setup_isolated_db(tmp_path, monkeypatch)

    with TestClient(app) as client:
        # 1. Create two identical Bambu PLA Basic Black spools -> verify /duplicates & /merge contract
        sp_payload = {
            "brand": "Bambu Lab",
            "material": "PLA",
            "subtype": "Basic",
            "color_name": "Black",
            "rgba": "000000FF",
            "label_weight": 1000,
            "core_weight": 250,
        }
        s1 = client.post("/api/spools", json=sp_payload)
        s2 = client.post("/api/spools", json=sp_payload)
        assert s1.status_code == 200 and s2.status_code == 200
        id1 = int(s1.json()["id"])

        dups = client.get("/api/spools/duplicates")
        assert dups.status_code == 200
        pairs = dups.json()["pairs"]
        assert len(pairs) >= 1
        pair0 = pairs[0]
        assert "recommended_keep_id" in pair0 and "recommended_merge_id" in pair0
        assert "keep" in pair0 and "duplicate" in pair0
        merge_r = client.post(
            "/api/spools/merge",
            json={
                "keep_spool_id": pair0["recommended_keep_id"],
                "merge_spool_id": pair0["recommended_merge_id"],
            },
        )
        assert merge_r.status_code == 200, merge_r.text
        kept_id = int(pair0["recommended_keep_id"])

        # 2. Drying start + record drying with duration_hours (UI contract)
        r_dry_start = client.post(
            f"/api/spools/{kept_id}/dryer/start",
            json={"temp_c": 55, "duration_hours": 6.0},
        )
        assert r_dry_start.status_code == 200, r_dry_start.text
        r_dry_stop = client.post(f"/api/spools/{kept_id}/dryer/stop", json={})
        assert r_dry_stop.status_code == 200, r_dry_stop.text
        r_dry_log = client.post(
            f"/api/spools/{kept_id}/dry",
            json={"temp_c": 55, "duration_hours": 4.0},
        )
        assert r_dry_log.status_code == 200, r_dry_log.text
        logs_r = client.get("/api/drying-logs")
        assert logs_r.status_code == 200
        items = logs_r.json()["items"]
        assert len(items) >= 1 and float(items[0]["duration_hours"]) > 0

        # 3. Settings PATCH for G12 midday, G12w weekends, voice TTS, and debug_logging
        r_set = client.patch(
            "/api/settings",
            json={
                "energy_g12_midday_enabled": True,
                "energy_g12_weekend_enabled": True,
                "voice_tts_enabled": True,
                "debug_logging": True,
            },
        )
        assert r_set.status_code == 200, r_set.text
        dash = client.get("/api/dashboard").json()
        assert dash["settings"]["energy_g12_midday_enabled"] is True
        assert dash["settings"]["energy_g12_weekend_enabled"] is True
        assert dash["settings"]["voice_tts_enabled"] is True
        assert dash["settings"]["debug_logging"] is True

        # 4. Shopping list add (qty + color_hex), read (qty + hex), and delete
        r_shop = client.post(
            "/api/shopping-list",
            json={
                "brand": "Bambu Lab",
                "material": "PETG",
                "subtype": "HF",
                "color_name": "Gray",
                "color_hex": "#888888",
                "qty": 2,
                "is_refill": True,
            },
        )
        assert r_shop.status_code == 200, r_shop.text
        shop_list = client.get("/api/shopping-list").json()["items"]
        assert len(shop_list) >= 1
        assert int(shop_list[0]["qty"]) == 2
        assert shop_list[0]["hex"].upper().startswith("#888888")
        r_shop_del = client.delete(f"/api/shopping-list/{shop_list[0]['id']}")
        assert r_shop_del.status_code == 200

        # 5. JSON Backup export -> import (/api/backup/import & /api/backup/import-json)
        exported = client.get("/api/backup/export-json").json()
        assert isinstance(exported, dict) and "spools" in exported
        r_imp = client.post("/api/backup/import", json=exported)
        assert r_imp.status_code == 200, r_imp.text
        r_imp_alias = client.post("/api/backup/import-json", json=exported)
        assert r_imp_alias.status_code == 200, r_imp_alias.text

        # 6. SQLite Backup run -> overview -> restore via JSON body { path }
        r_bk_run = client.post("/api/backups/run", json={})
        assert r_bk_run.status_code == 200, r_bk_run.text
        ov = client.get("/api/backups/overview").json()
        bks = ov.get("backups") or []
        assert len(bks) >= 1
        assert bks[0].get("filename") and bks[0].get("path") and bks[0].get("created_at")
        r_bk_rest = client.post("/api/backups/restore", json={"path": bks[0]["path"]})
        assert r_bk_rest.status_code == 200, r_bk_rest.text
        _ = (db_path, id1)



def test_history_link_never_debits_or_refunds_and_retries_safely(tmp_path, monkeypatch):
    import json
    db_path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as client:
        spool = client.post("/api/spools", json=dict(brand="Bambu Lab", material="PLA", subtype="Basic",
                            color_name="Red", rgba="C12E1FFF", weight_used=200)).json()
        sid = spool["id"]
        slot = dict(ams_id=0, slot_id=2, grams=37.42, spool_id=None)
        with sqlite3.connect(db_path) as db:
            pid = db.execute("""INSERT INTO prints (title, status, source, cloud_task_id, filament_grams,
                              grams_deducted, slot_breakdown_json) VALUES ('History QA','completed','cloud','512',37.42,1,?)""",
                             (json.dumps([slot]),)).lastrowid

        def sync(operation):
            return client.post("/api/mobile/sync-ops", json={"ops": [operation]}).json()

        op = dict(kind="history_link", op_id="link1", print_id=pid+5, cloud_task_id="512", spool_id=sid,
                  print_data={**slot, "index": 0, "title": "History QA", "material": "PLA", "rgba": "C12E1FFF"})
        assert sync(op)["applied"] == 1
        assert sync(op)["skipped_duplicates"] == 1
        row = client.get(f"/api/prints/{pid}").json()["slot_breakdown"][0]
        assert row["history_spool_id"] == sid and row["spool_id"] is None
        assert sync({**op, "op_id": "wrong", "print_data": {**op["print_data"], "grams": 99}})["rejected_op_ids"] == ["wrong"]
        assert sync({**op, "op_id": "unlink", "spool_id": None})["applied"] == 1
        assert "history_spool_id" not in client.get(f"/api/prints/{pid}").json()["slot_breakdown"][0]
        assert sync({**op, "op_id": "again"})["applied"] == 1
        with sqlite3.connect(db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM spool_usage_logs WHERE print_id=?", (pid,)).fetchone()[0] == 0
            assert db.execute("SELECT weight_used FROM spools WHERE id=?", (sid,)).fetchone()[0] == 200
        assert client.delete(f"/api/prints/{pid}?restore_grams=true").is_success
        with sqlite3.connect(db_path) as db:
            assert db.execute("SELECT weight_used FROM spools WHERE id=?", (sid,)).fetchone()[0] == 200


def test_correction_multicolor_uses_only_delta_and_rejects_stale_total(tmp_path, monkeypatch):
    db_path = _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as client:
        ids = [client.post("/api/spools", json={"color_name": name, "rgba": color}).json()["id"]
               for name, color in [("Red", "C12E1FFF"), ("Green", "00AE42FF")]]
        with sqlite3.connect(db_path) as db:
            pid = db.execute("INSERT INTO prints (title, status, source, filament_grams) VALUES ('QA','completed','manual',0)").lastrowid

        def adjust(before, g1, g2):
            return client.post(f"/api/prints/{pid}/correct-usage", json={
                "expected_grams": before, "entries": [{"spool_id": sid, "grams": g} for sid, g in zip(ids, [g1, g2])]})

        assert adjust(0, 27, 8).is_success
        assert adjust(35, 29, 7).is_success
        assert adjust(35, 31, 0).status_code == 409
        with sqlite3.connect(db_path) as db:
            assert [db.execute("SELECT weight_used FROM spools WHERE id=?", (i,)).fetchone()[0] for i in ids] == [29, 7]
            assert db.execute("SELECT SUM(grams_used) FROM spool_usage_logs WHERE print_id=?", (pid,)).fetchone()[0] == 36
