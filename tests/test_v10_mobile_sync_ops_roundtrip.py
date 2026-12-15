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
