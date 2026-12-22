"""Regression tests for PC <-> Android archive, finish, and archived RFID tombstone sync."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend import core
from backend.main import app
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db


async def _seed_spools_for_archive_sync() -> tuple[int, int, int, int]:
    conn = await core.get_db()
    try:
        cur_p = await conn.execute(
            """
            INSERT INTO printers (name, driver_type, serial_number, ip_address, access_code, ams_type, is_active)
            VALUES ('P1S', 'bambu', '01P00ARCHIVE01', '192.168.1.60', '12345678', 'ams', 1)
            """
        )
        pr_id = int(cur_p.lastrowid)
        # Spool 1: active spool updated recently by PC/Cloud sync
        cur_s1 = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, is_rfid, tag_uid, updated_at)
            VALUES ('Bambu Lab', 'PLA', 'Basic', 'Cyan', '0086D6FF', 1000, 920, 1, 'AA11BB22CC33EE44', datetime('now', '+5 minutes'))
            """
        )
        sp1_id = int(cur_s1.lastrowid)
        # Spool 2: active spool for archive -> permanent delete lifecycle
        cur_s2 = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, updated_at)
            VALUES ('Sunlu', 'PETG', 'Basic', 'Black', '111111FF', 1000, 400, datetime('now', '+5 minutes'))
            """
        )
        sp2_id = int(cur_s2.lastrowid)
        # Spool 3: active spool explicitly re-weighed on PC AFTER phone op
        cur_s3 = await conn.execute(
            """
            INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, last_weighed_at, updated_at)
            VALUES ('Bambu Lab', 'PLA', 'Matte', 'Ivory White', 'F5F5F0FF', 1000, 200, datetime('now', '+10 minutes'), datetime('now', '+10 minutes'))
            """
        )
        sp3_id = int(cur_s3.lastrowid)
        await conn.commit()
        return pr_id, sp1_id, sp2_id, sp3_id
    finally:
        await conn.close()


def test_offline_spool_finish_and_archive_not_dropped_by_updated_at(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    _pr_id, sp1_id, sp2_id, sp3_id = asyncio.run(_seed_spools_for_archive_sync())
    monkeypatch.setattr(core.hub, "reload_active_printer_meta", AsyncMock())
    monkeypatch.setattr(core.hub, "broadcast", AsyncMock())

    client = TestClient(app)
    op_ts = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()

    # 1. Offline spool_finish MUST apply even when PC updated_at is newer (e.g. Cloud print deduction / clock skew)
    r1 = client.post(
        "/api/mobile/sync-ops",
        json={"ops": [{"op_id": "fin-1", "kind": "spool_finish", "spool_id": sp1_id, "ts": op_ts}]},
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["applied"] == 1
    assert body1["skipped_stale"] == 0

    # Verify spool 1 is archived & 0g remaining
    spools_all = client.get("/api/spools?include_archived=true").json()
    sp1 = next(s for s in spools_all if s["id"] == sp1_id)
    assert sp1["archived"] is True
    assert sp1["remaining_g"] == 0.0

    # 2. Re-sending spool_finish on an already-archived spool is idempotent (skipped_duplicates, never stuck)
    r2 = client.post(
        "/api/mobile/sync-ops",
        json={"ops": [{"op_id": "fin-2", "kind": "spool_finish", "spool_id": sp1_id, "ts": op_ts}]},
    )
    assert r2.status_code == 200
    assert r2.json()["skipped_duplicates"] == 1
    assert r2.json()["unapplied_op_ids"] == []

    # 3. Offline archive (spool_delete permanent=False) archives spool 2 despite newer updated_at
    r3 = client.post(
        "/api/mobile/sync-ops",
        json={"ops": [{"op_id": "arch-2", "kind": "spool_delete", "spool_id": sp2_id, "permanent": False, "ts": op_ts}]},
    )
    assert r3.status_code == 200
    assert r3.json()["applied"] == 1
    spools_all = client.get("/api/spools?include_archived=true").json()
    sp2 = next(s for s in spools_all if s["id"] == sp2_id)
    assert sp2["archived"] is True

    # 4. Permanent delete removes spool 2, and a duplicate delete clears cleanly as skipped_duplicates
    r4 = client.post(
        "/api/mobile/sync-ops",
        json={"ops": [{"op_id": "del-2", "kind": "spool_delete", "spool_id": sp2_id, "permanent": True, "ts": op_ts}]},
    )
    assert r4.status_code == 200
    assert r4.json()["applied"] == 1
    r5 = client.post(
        "/api/mobile/sync-ops",
        json={"ops": [{"op_id": "del-2-again", "kind": "spool_delete", "spool_id": sp2_id, "permanent": True, "ts": op_ts}]},
    )
    assert r5.status_code == 200
    assert r5.json()["skipped_duplicates"] == 1
    assert r5.json()["unapplied_op_ids"] == []

    # 5. Explicitly re-weighed spool on PC (>60s after phone op) IS still protected as stale
    r6 = client.post(
        "/api/mobile/sync-ops",
        json={"ops": [{"op_id": "fin-stale-3", "kind": "spool_finish", "spool_id": sp3_id, "ts": op_ts}]},
    )
    assert r6.status_code == 200
    assert r6.json()["skipped_stale"] == 1
    spools_all = client.get("/api/spools?include_archived=true").json()
    sp3 = next(s for s in spools_all if s["id"] == sp3_id)
    assert sp3["archived"] is False


def test_archived_cyan_rfid_never_respawns_on_swapped_uuid_or_offline_auto_rfid(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    pr_id, sp1_id, _sp2_id, _sp3_id = asyncio.run(_seed_spools_for_archive_sync())
    monkeypatch.setattr(core.hub, "reload_active_printer_meta", AsyncMock())
    monkeypatch.setattr(core.hub, "broadcast", AsyncMock())
    monkeypatch.setitem(core.hub.state, "printer_id", pr_id)
    monkeypatch.setitem(core.hub.state, "ams_type", "ams")
    core.hub._last_rfid_sig.clear()

    client = TestClient(app)
    # Archive the Cyan RFID spool (tag_uid='AA11BB22CC33EE44', tray_uuid=None)
    assert client.post(f"/api/spools/{sp1_id}/finish", json={}).status_code == 200

    # 1. Printer reports the same hex in tray_uuid (swapped column + lowercase) -> must NOT create a 1000g Cyan duplicate!
    asyncio.run(
        core.hub._sync_rfid_slot(
            0,
            0,
            {
                "present": True,
                "is_rfid": True,
                "tray_uuid": "aa11bb22cc33ee44",
                "tag_uid": "",
                "tray_type": "PLA",
                "tray_sub_brands": "PLA Basic",
                "rgba": "0086D6FF",
                "tray_weight": 1000,
                "remain": -1,
            },
        )
    )
    active_spools = client.get("/api/spools").json()
    assert not any(s["color_name"] == "Cyan" for s in active_spools)

    # 2. Offline Android with stale cache sends auto-RFID spool_create + slot for that archived Cyan tag -> both cleanly deduplicated, zero new Cyan 1000g spool and zero rejected_op_ids!
    r = client.post(
        "/api/mobile/sync-ops",
        json={
            "ops": [
                {
                    "op_id": "auto-rfid-cyan",
                    "kind": "spool_create",
                    "client_temp_id": -9,
                    "spool_data": {
                        "_auto_rfid": True,
                        "brand": "Bambu Lab",
                        "material": "PLA",
                        "subtype": "Basic",
                        "color_name": "Cyan",
                        "rgba": "0086D6FF",
                        "label_weight": 1000,
                        "weight_used": 0,
                        "is_rfid": True,
                        "tray_uuid": "AA11BB22CC33EE44",
                    },
                },
                {
                    "op_id": "auto-rfid-cyan-slot",
                    "kind": "slot",
                    "printer_serial": "01P00ARCHIVE01",
                    "ams_id": 0,
                    "slot_id": 0,
                    "spool_id": -9,
                },
            ]
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["skipped_duplicates"] == 2
    assert body["rejected_op_ids"] == []
    assert body["unapplied_op_ids"] == []
    active_after = client.get("/api/spools").json()
    assert not any(s["color_name"] == "Cyan" for s in active_after)
