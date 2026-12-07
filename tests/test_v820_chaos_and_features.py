"""Exhaustive v8.2.0 Chaos, Sync, Performance, Auto-Updater, AI Scanner, Pre-Flight & Spoolman Pytest Suite.

Strictly isolated in temporary SPOOLPILOT_DATA_DIR — NEVER touches production data/bambuspool.db or physical printers!
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import socket
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "spoolpilot_v820_test_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))

    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setattr(db_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", data_dir / "bambuspool.db")
    monkeypatch.setattr(db_mod, "THUMBNAILS_DIR", data_dir / "thumbnails")
    monkeypatch.setattr(db_mod, "PHOTOS_DIR", data_dir / "photos")
    monkeypatch.setattr(db_mod, "ARCHIVES_DIR", data_dir / "archives")
    monkeypatch.setattr(db_mod, "DOWNLOADS_DIR", data_dir / "downloads")
    monkeypatch.setattr(db_mod, "LIBRARY_DIR", data_dir / "library")
    monkeypatch.setattr(db_mod, "TEMP_DIR", data_dir / "temp")
    monkeypatch.setattr(db_mod, "LOGS_DIR", data_dir / "logs")
    monkeypatch.setattr(db_mod, "BACKUPS_INTERNAL_DIR", data_dir / "backups")

    asyncio.run(db_mod.init_db())
    return data_dir, db_mod, main_mod


# ==============================================================================
# 1. ZERO-DOUBLE-DEDUCTION & 4-WAY SPOOL SYNC CHAOS SUITE
# ==============================================================================


def test_pc_off_android_lte_deduct_then_pc_wakeup_zero_double_deduction(isolated_env, monkeypatch):
    """Scenario:
    1) Spool #1 starts at 1000g (cloud_spool_id=501).
    2) PC is OFF. Print task #9001 finishes using 40g -> Android LTE deducts -40g locally and pushes netWeight=960 to Bambu Cloud.
    3) PC wakes up: runs 2-way Cloud Filament Manager sync (sees Cloud netWeight=960 — MUST NOT overwrite local spool weight!),
       then runs Cloud task sync (deducts -40g ONCE via print ledger -> remaining_g == 960.0!).
    4) Running Cloud Filament Manager sync + Cloud task sync a SECOND time keeps remaining_g == 960.0 (ZERO double deduction!).
    """
    _, db_mod, _ = isolated_env
    import backend.bambu_cloud as bc

    cloud_spools_store = [
        {
            "id": 501,
            "RFID": "AABBCCDD11223344",
            "filamentVendor": "Bambu Lab",
            "filamentType": "PLA",
            "filamentName": "PLA Matte",
            "color": "#1E293B",
            "netWeight": 960,  # Already updated by Android LTE while PC was OFF!
            "totalNetWeight": 1000,
            "note": "SpoolPilot #1",
        }
    ]
    cloud_tasks_store = [
        {
            "id": 9001,
            "status": 2,
            "deviceId": "DEV_SN_1",
            "designTitle": "Gridfinity Bin",
            "weight": 40.0,
            "costTime": 1800,
            "startTime": "2026-11-28T10:00:00Z",
            "endTime": "2026-11-28T10:30:00Z",
            "amsDetailMapping": [
                {"amsId": 0, "slotId": 0, "weight": 40.0, "filamentType": "PLA", "targetColor": "1E293BFF"}
            ],
        }
    ]

    async def fake_fetch_filaments(token, region="global", client=None):
        return list(cloud_spools_store)

    async def fake_fetch_tasks(token, region="global", limit=50, offset=0, device_id=None):
        return {"total": len(cloud_tasks_store), "hits": list(cloud_tasks_store)}

    class DummyResp:
        status_code = 200
        content = b'{"ok":true}'
        text = '{"ok":true}'
        def json(self):
            return {"ok": True}

    async def fake_put(self, url, headers=None, json=None):
        for s in cloud_spools_store:
            if s["id"] == json["id"]:
                s["netWeight"] = json["netWeight"]
        return DummyResp()

    monkeypatch.setattr(bc, "fetch_cloud_filament_v2", fake_fetch_filaments)
    monkeypatch.setattr(bc, "fetch_cloud_tasks", fake_fetch_tasks)
    monkeypatch.setattr(httpx.AsyncClient, "put", fake_put)

    async def scenario():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "fake_token")
            await db_mod.set_setting(conn, "bambu_cloud_uid", "12345")
            await db_mod.set_setting(conn, "cloud_baseline_task_id", "9000")
            await conn.execute(
                "INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active) VALUES ('A1M', 'DEV_SN_1', '127.0.0.1', '12345678', 'A1 Mini', 1)"
            )
            cur_p = await conn.execute("SELECT id FROM printers WHERE serial_number = 'DEV_SN_1'")
            pid = (await cur_p.fetchone())["id"]
            await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, cloud_spool_id, tray_uuid) VALUES ('Bambu Lab', 'PLA', 'Matte', 'Charcoal', '1E293BFF', 1000.0, 0.0, 501, 'AABBCCDD11223344')"
            )
            cur_s = await conn.execute("SELECT id FROM spools WHERE cloud_spool_id = 501")
            sid = (await cur_s.fetchone())["id"]
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)",
                (pid, sid),
            )
            await conn.commit()

            # Step A: PC wakes up, runs Cloud Filament Manager sync FIRST (sees netWeight=960 in Cloud)
            # CRITICAL: Local spool MUST stay at weight_used=0.0 until the print ledger processes task #9001!
            await bc.sync_cloud_filament_manager(conn=conn)
            cur_chk1 = await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sid,))
            assert float((await cur_chk1.fetchone())["weight_used"]) == 0.0, "Cloud Filament Manager MUST NOT overwrite tracked local weight!"

            # Step B: PC runs Cloud tasks sync -> deducts 40g * 1.02 + 1.5g = 42.3g ONCE via print ledger!
            res1 = await bc.sync_cloud_tasks(conn=conn)
            assert res1["ok"] is True
            assert res1["spools_deducted"] is True

            cur_chk2 = await conn.execute("SELECT label_weight, weight_used FROM spools WHERE id = ?", (sid,))
            r2 = await cur_chk2.fetchone()
            assert float(r2["weight_used"]) == 42.3
            assert round(float(r2["label_weight"]) - float(r2["weight_used"]), 2) == 957.7

            # Step C: Repeat BOTH syncs again -> STILL exactly 42.3g used (957.7g remaining), ZERO double deduction!
            await bc.sync_cloud_filament_manager(conn=conn)
            res2 = await bc.sync_cloud_tasks(conn=conn)
            assert res2["ok"] is True
            cur_chk3 = await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sid,))
            assert float((await cur_chk3.fetchone())["weight_used"]) == 42.3
        finally:
            await conn.close()

    asyncio.run(scenario())


def test_bambu_mqtt_finish_then_cloud_sync_deducted_once(isolated_env, monkeypatch):
    """Bambu LAN MQTT already recorded & deducted print (`grams_deducted = 1`), then Cloud sync sees same task -> deducted ONCE!"""
    _, db_mod, _ = isolated_env
    import backend.bambu_cloud as bc

    async def fake_fetch_tasks(token, region="global", limit=50, offset=0, device_id=None):
        return {
            "total": 1,
            "hits": [
                {
                    "id": 9105,
                    "status": 2,
                    "deviceId": "DEV_SN_2",
                    "designTitle": "Benchy Boat",
                    "weight": 18.5,
                    "costTime": 1200,
                    "startTime": "2026-11-28T11:00:00Z",
                    "endTime": "2026-11-28T11:20:00Z",
                    "amsDetailMapping": [
                        {"amsId": 0, "slotId": 0, "weight": 18.5, "filamentType": "PLA", "targetColor": "00AE42FF"}
                    ],
                }
            ],
        }

    monkeypatch.setattr(bc, "fetch_cloud_tasks", fake_fetch_tasks)

    async def scenario():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok")
            await db_mod.set_setting(conn, "bambu_cloud_uid", "u1")
            await db_mod.set_setting(conn, "cloud_baseline_task_id", "9100")
            await conn.execute(
                "INSERT INTO printers (name, serial_number, ip_address, access_code, model, is_active) VALUES ('A1', 'DEV_SN_2', '127.0.0.1', '12345678', 'A1', 1)"
            )
            pid = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]
            await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used) VALUES ('Bambu Lab', 'PLA', 'Green', '00AE42FF', 1000.0, 18.5)"
            )
            sid = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]
            await conn.execute("INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)", (pid, sid))
            # LAN MQTT already finalized & deducted this exact print
            await conn.execute(
                """
                INSERT INTO prints (printer_id, title, status, source, subtask_id, filament_grams, grams_deducted, started_at, completed_at)
                VALUES (?, 'Benchy Boat', 'completed', 'lan', '9105', 18.5, 1, '2026-11-28 11:00:05', '2026-11-28 11:20:05')
                """,
                (pid,),
            )
            await conn.commit()

            res = await bc.sync_cloud_tasks(conn=conn)
            assert res["ok"] is True
            assert res["spools_deducted"] is False
            used = float((await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sid,))).fetchone())["weight_used"])
            assert used == 18.5, f"Expected 18.5g (single deduction), got {used}g"
        finally:
            await conn.close()

    asyncio.run(scenario())


def test_hard_id_multi_roll_and_deleted_tombstone_and_handy_import(isolated_env, monkeypatch):
    """Two identical-color rolls with different cloud_spool_id stay 2 separate spools;
    unknown Cloud spool imports automatically; deleted spool tombstone NEVER resurrects!"""
    _, db_mod, main_mod = isolated_env
    import backend.bambu_cloud as bc

    cloud_hits = [
        {"id": 701, "RFID": "", "filamentVendor": "Bambu Lab", "filamentType": "PLA", "filamentName": "PLA Matte", "color": "#000000", "netWeight": 850, "totalNetWeight": 1000, "note": ""},
        {"id": 702, "RFID": "", "filamentVendor": "Bambu Lab", "filamentType": "PLA", "filamentName": "PLA Matte", "color": "#000000", "netWeight": 1000, "totalNetWeight": 1000, "note": ""},
        {"id": 703, "RFID": "", "filamentVendor": "Bambu Lab", "filamentType": "PETG", "filamentName": "PETG HF", "color": "#FF6A13", "netWeight": 920, "totalNetWeight": 1000, "note": "Scanned in Handy"},
    ]

    async def fake_fetch_v2(token, region="global", client=None):
        return list(cloud_hits)

    class DummyResp:
        status_code = 200
        content = b'{"ok":true}'
        text = '{"ok":true}'
        def json(self):
            return {"ok": True}

    monkeypatch.setattr(bc, "fetch_cloud_filament_v2", fake_fetch_v2)
    monkeypatch.setattr(httpx.AsyncClient, "put", AsyncMock(return_value=DummyResp()))
    monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(return_value=DummyResp()))

    async def scenario():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok_test")
            # Local already has roll #1 (cloud_spool_id=701) with exact same color as cloud 702!
            await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, cloud_spool_id) VALUES ('Bambu Lab', 'PLA', 'Matte', 'Black', '000000FF', 1000.0, 150.0, 701)"
            )
            await conn.commit()

            res = await bc.sync_cloud_filament_manager(conn=conn)
            assert res["ok"] is True
            assert res["imported"] == 2  # 702 (second Black roll!) AND 703 (PETG HF from Handy!)

            rows = await (await conn.execute("SELECT id, cloud_spool_id, material, rgba FROM spools WHERE archived = 0 ORDER BY cloud_spool_id")).fetchall()
            cids = [r["cloud_spool_id"] for r in rows]
            assert cids == [701, 702, 703], f"Two identical Black rolls MUST remain separate! Got {cids}"
        finally:
            await conn.close()

    asyncio.run(scenario())

    # Now delete spool with cloud_spool_id=702 via API -> records tombstone -> re-sync MUST NOT resurrect 702!
    with TestClient(main_mod.app) as client:
        spools_list = client.get("/api/spools").json()
        roll_702 = next(s for s in spools_list if s["cloud_spool_id"] == 702)
        del_r = client.delete(f"/api/spools/{roll_702['id']}?permanent=true")
        assert del_r.status_code == 200

    async def verify_no_resurrection():
        conn = await db_mod.get_db()
        try:
            res2 = await bc.sync_cloud_filament_manager(conn=conn)
            assert res2["ok"] is True
            assert res2["imported"] == 0
            rows = await (await conn.execute("SELECT cloud_spool_id FROM spools WHERE archived = 0")).fetchall()
            cids = sorted(r["cloud_spool_id"] for r in rows if r["cloud_spool_id"])
            assert 702 not in cids, "Deleted spool tombstone was violated — spool 702 resurrected!"
            assert cids == [701, 703]
        finally:
            await conn.close()

    asyncio.run(verify_no_resurrection())


def test_cancelled_cloud_print_quick_deduct_and_external_mounted_fallback(isolated_env, monkeypatch):
    """1) Bambu Cloud status==3 -> logged as cancelled with 0g deducted & grams_deducted=0, then quick-deduct [50%] deducts ONCE!
    2) Empty amsDetailMapping on completed Cloud task -> deducts from printer.mounted_spool_id!"""
    _, db_mod, main_mod = isolated_env
    import backend.bambu_cloud as bc

    async def fake_fetch_tasks(token, region="global", limit=50, offset=0, device_id=None):
        return {
            "total": 2,
            "hits": [
                {
                    "id": 9201,
                    "status": 3,  # Cancelled while PC was OFF!
                    "deviceId": "DEV_SN_EXT",
                    "designTitle": "Tall Vase Failed",
                    "weight": 80.0,
                    "costTime": 3600,
                    "startTime": "2026-11-28T12:00:00Z",
                    "endTime": "2026-11-28T12:25:00Z",
                    "amsDetailMapping": [],
                },
                {
                    "id": 9202,
                    "status": 2,  # Completed external spool (empty amsDetailMapping!)
                    "deviceId": "DEV_SN_EXT",
                    "designTitle": "TPU Gasket External",
                    "weight": 25.0,
                    "costTime": 900,
                    "startTime": "2026-11-28T13:00:00Z",
                    "endTime": "2026-11-28T13:15:00Z",
                    "amsDetailMapping": [],
                },
            ],
        }

    monkeypatch.setattr(bc, "fetch_cloud_tasks", fake_fetch_tasks)

    async def setup_and_sync():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok")
            await db_mod.set_setting(conn, "bambu_cloud_uid", "u2")
            await db_mod.set_setting(conn, "cloud_baseline_task_id", "9200")
            await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used) VALUES ('Bambu Lab', 'TPU', 'Black', '111111FF', 1000.0, 0.0)"
            )
            sid = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]
            await conn.execute(
                "INSERT INTO printers (name, serial_number, ip_address, access_code, model, mounted_spool_id, is_active) VALUES ('A1M', 'DEV_SN_EXT', '127.0.0.1', '12345678', 'A1 Mini', ?, 1)",
                (sid,),
            )
            await conn.commit()

            await bc.sync_cloud_tasks(conn=conn)
            sp = await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (sid,))).fetchone()
            # Only task 9202 (25g external mounted spool -> 25*1.02 + 1.5 = 27.0g) deducted; task 9201 (cancelled) deducted 0g!
            assert float(sp["weight_used"]) == 27.0

            p_cancel = await (await conn.execute("SELECT * FROM prints WHERE cloud_task_id = '9201'")).fetchone()
            assert p_cancel["status"] == "cancelled"
            assert float(p_cancel["filament_grams"]) == 0.0
            assert float(p_cancel["planned_grams"]) == 80.0
            assert int(p_cancel["grams_deducted"]) == 0
            return int(sid), int(p_cancel["id"])
        finally:
            await conn.close()

    sid, cancel_pid = asyncio.run(setup_and_sync())

    with TestClient(main_mod.app) as client:
        # 1-tap 50% quick-deduct on cancelled print (80g * 50% = 40g)
        qd1 = client.post(f"/api/prints/{cancel_pid}/quick-deduct", json={"percent": 50})
        assert qd1.status_code == 200
        d1 = qd1.json()
        assert d1["already_deducted"] is False
        assert d1["deducted_grams"] == 40.0
        assert d1["print"]["grams_deducted"] is True

        # Second call MUST be idempotent (already_deducted=True, NO extra grams!)
        qd2 = client.post(f"/api/prints/{cancel_pid}/quick-deduct", json={"percent": 50})
        assert qd2.status_code == 200
        assert qd2.json()["already_deducted"] is True

        sp_final = next(s for s in client.get("/api/spools").json() if s["id"] == sid)
        assert sp_final["weight_used"] == 67.0  # 27g external (w/ loss factor) + 40g quick-deduct!


def test_mobile_sync_ops_idempotency_temp_id_remap_and_stale_guard(isolated_env):
    """Tests:
    1) Duplicate op_id replay -> applied ONCE, skipped_duplicates=1!
    2) Offline client_temp_id create -> edit chain -> remapped cleanly with 0 404s!
    3) Stale weigh timestamp older than DB spool.updated_at -> rejected (skipped_stale=1), preserving newer PC print deduction!"""
    _, db_mod, main_mod = isolated_env

    with TestClient(main_mod.app) as client:
        # 1 + 2: Create spool offline with client_temp_id=-99 and immediately update it in same batch
        batch = {
            "ops": [
                {
                    "op_id": "op-create-001",
                    "kind": "spool_create",
                    "spool_id": -99,
                    "client_temp_id": -99,
                    "client_uuid": "uuid-spool-99",
                    "spool_data": {"brand": "Sunlu", "material": "PLA", "color_name": "Red", "hex": "#FF0000", "label_weight": 1000},
                },
                {
                    "op_id": "op-edit-002",
                    "kind": "spool_update",
                    "spool_id": -99,
                    "ts": "2030-01-01T00:00:00Z",
                    "spool_data": {"notes": "Edited offline before sync!"},
                },
            ]
        }
        r1 = client.post("/api/mobile/sync-ops", json=batch).json()
        assert r1["ok"] is True
        assert r1["applied"] == 2
        real_id = int(r1["id_map"]["-99"])
        assert real_id > 0

        # Replay EXACT SAME batch -> 0 applied, 2 skipped_duplicates, STILL only 1 Sunlu spool!
        r2 = client.post("/api/mobile/sync-ops", json=batch).json()
        assert r2["applied"] == 0
        assert r2["skipped_duplicates"] == 2
        spools = [s for s in client.get("/api/spools").json() if s["brand"] == "Sunlu"]
        assert len(spools) == 1
        assert spools[0]["notes"] == "Edited offline before sync!"

        # 3: PC deducts 120g now (updating spools.updated_at to current UTC), then stale mobile weigh from 2020 arrives!
        client.patch(f"/api/spools/{real_id}", json={"weight_used": 120.0})
        stale_res = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op-stale-weigh-003",
                        "kind": "weigh",
                        "spool_id": real_id,
                        "measured_gross_g": 1245.0,
                        "core_weight_g": 250.0,
                        "ts": "2020-01-01T00:00:00Z",
                    }
                ]
            },
        ).json()
        assert stale_res["skipped_stale"] == 1
        assert stale_res["applied"] == 0
        sp_after = next(s for s in client.get("/api/spools").json() if s["id"] == real_id)
        assert sp_after["weight_used"] == 120.0, "Stale mobile weigh clobbered newer PC deduction!"


def test_multivendor_finalize_deducts_exactly_once(isolated_env):
    """Moonraker / PrusaLink / OctoPrint print finish & mid-print cancel deducts EXACTLY ONCE even if finalized twice!"""
    _, db_mod, _ = isolated_env
    from backend.printer_hub import ActivePrintSession, PrinterHub

    async def scenario():
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used) VALUES ('Prusament', 'PLA', 'Orange', 'FA6831FF', 1000.0, 0.0)"
            )
            sid = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]
            await conn.execute(
                "INSERT INTO printers (name, serial_number, ip_address, access_code, model, driver_type, mounted_spool_id, is_active) VALUES ('Voron', 'MR_1', '127.0.0.1', '', 'Voron 2.4', 'moonraker', ?, 1)",
                (sid,),
            )
            pid = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]
            await conn.execute(
                "INSERT INTO prints (printer_id, title, status, source, grams_deducted, started_at) VALUES (?, 'Voron Cube', 'printing', 'moonraker', 0, datetime('now'))",
                (pid,),
            )
            pr_id = (await (await conn.execute("SELECT last_insert_rowid() AS id")).fetchone())["id"]
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        hub.state["printer_id"] = pid
        hub.state["driver_type"] = "moonraker"
        hub.state["mounted_spool_id"] = sid
        hub.state["filament_used_mm"] = 5000.0  # ~14.91 g PLA
        sess = ActivePrintSession(
            print_db_id=pr_id,
            subtask_name="Voron Cube",
            driver_type="moonraker",
            mounted_spool_id=sid,
            max_filament_mm=5000.0,
        )
        hub._active_session = sess
        await hub._finalize_print_session("completed")

        # Simulate duplicate finalize race condition by resetting in-memory flag and calling again!
        sess.finalized = False
        hub._active_session = sess
        await hub._finalize_print_session("completed")

        conn2 = await db_mod.get_db()
        try:
            used = float((await (await conn2.execute("SELECT weight_used FROM spools WHERE id = ?", (sid,))).fetchone())["weight_used"])
            logs_cnt = int((await (await conn2.execute("SELECT COUNT(*) AS c FROM spool_usage_logs WHERE print_id = ?", (pr_id,))).fetchone())["c"])
            assert logs_cnt == 1, f"Expected 1 usage log, got {logs_cnt}"
            assert 16.0 <= used <= 17.5, f"Expected single ~16.71g deduction (w/ loss factor), got {used}g"
        finally:
            await conn2.close()

    asyncio.run(scenario())


# ==============================================================================
# 2. BUILT-IN 1-CLICK GITHUB AUTO-UPDATER TESTS
# ==============================================================================


def test_updater_semver_allowlist_print_guard_and_backup(isolated_env, monkeypatch):
    from backend import updater

    assert updater.is_newer_version("8.2.0", "8.1.1") is True
    assert updater.is_newer_version("v8.10.0", "8.2.0") is True
    assert updater.is_newer_version("8.2.0", "8.2.0") is False
    assert updater.is_newer_version("8.1.9", "8.2.0") is False

    # Strict domain allowlist
    assert updater.is_allowed_download_url("https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v8.2.0/SpoolPilot_Setup_v8.2.0.exe") is True
    assert updater.is_allowed_download_url("https://objects.githubusercontent.com/github-production-release-asset-2e65be/12345") is True
    assert updater.is_allowed_download_url("https://evil.com/SpoolPilot_Setup_v8.2.0.exe") is False
    assert updater.is_allowed_download_url("https://github.com/otheruser/SpoolPilot/releases/download/v8.2.0/x.exe") is False
    assert updater.is_allowed_download_url("http://github.com/jakubwichnera87-byte/SpoolPilot/x.exe") is False

    # Untrusted URL blocked
    res_bad = asyncio.run(updater.install_windows_update("8.2.0", printer_gcode_state="IDLE", force_download_url="https://evil.com/bad.exe", dry_run=True))
    assert res_bad["ok"] is False
    assert res_bad["blocked"] is True

    # Mock verified download -> creates .zip safety backup & stages without launching real exe!
    async def fake_stream(url, dest_path, cur_ver, http_client=None):
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(b"MZ_FAKE_INNO_INSTALLER")
        return dest_path

    monkeypatch.setattr(updater, "_stream_verified_download", fake_stream)
    good_url = "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v8.3.0/SpoolPilot_Setup_v8.3.0.exe"

    # Updating during an active RUNNING print is allowed (print tracking re-attaches after restart)
    res_running = asyncio.run(updater.install_windows_update("8.2.0", printer_gcode_state="RUNNING", force_download_url=good_url, dry_run=True))
    assert res_running["ok"] is True
    assert res_running.get("printing_active") is not True
    assert Path(res_running["backup_path"]).is_file()

    res_ok = asyncio.run(updater.install_windows_update("8.2.0", printer_gcode_state="IDLE", force_download_url=good_url, dry_run=True))
    assert res_ok["ok"] is True
    assert res_ok["launched"] is False
    assert Path(res_ok["backup_path"]).is_file()
    with zipfile.ZipFile(res_ok["backup_path"], "r") as zf:
        assert zf.testzip() is None
        assert "bambuspool.db" in zf.namelist()


# ==============================================================================
# 3. AI SPOOL LABEL SCANNER & SECURE QR PAIRING GEMINI KEY TRANSFER
# ==============================================================================


def test_ai_spool_label_scanner_and_secure_pair_key(isolated_env, monkeypatch):
    _, db_mod, main_mod = isolated_env
    import backend.label_scanner as ls

    # Create tiny valid JPEG bytes via PIL
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (255, 106, 19)).save(buf, format="JPEG")
    jpg_bytes = buf.getvalue()

    with TestClient(main_mod.app) as client:
        # 1. Missing key graceful hint
        r_nokey = client.post(
            "/api/spools/scan-label",
            files={"file": ("label.jpg", jpg_bytes, "image/jpeg")},
            data={"barcode_hint": "5901234567890"},
        )
        assert r_nokey.status_code == 200
        d_nk = r_nokey.json()
        assert d_nk["ok"] is False
        assert d_nk["needs_api_key"] is True
        assert d_nk["spool"]["ean_barcode"] == "5901234567890"

        # 2. Save Gemini key in settings -> verify /api/mobile/bundle does NOT expose it,
        #    while authenticated /api/mobile/pair-claim DOES transfer it!
        client.patch("/api/settings", json={"gemini_api_key": "TEST_FAKE_GEMINI_KEY_123456"})
        bundle = client.get("/api/mobile/bundle").json()
        assert "gemini_api_key" not in json.dumps(bundle)
        assert "TEST_FAKE_GEMINI_KEY" not in json.dumps(bundle)

        pinfo = client.get("/api/mobile/pair-info").json()
        tok = re.search(r"[?&]t=([^&]+)", pinfo["pair_url"]).group(1)
        assert client.get("/api/mobile/pair-claim?t=WRONG_TOKEN").status_code == 403
        claim = client.get(f"/api/mobile/pair-claim?t={tok}").json()
        assert claim["ok"] is True
        assert claim["gemini_api_key"] == "TEST_FAKE_GEMINI_KEY_123456"

        # 3. Mock Gemini 3 Flash fallback -> Gemini 3.1 Flash Lite + catalog tare enrichment!
        call_models = []

        class FakeResp:
            def __init__(self, status_code, body):
                self.status_code = status_code
                self._body = body
                self.text = json.dumps(body)
            def json(self):
                return self._body

        async def fake_post(self, url, json=None, headers=None, **kwargs):
            assert "?key=" not in url
            assert (headers or {}).get("x-goog-api-key") == "TEST_FAKE_GEMINI_KEY_123456"
            call_models.append(url)
            if "gemini-3.5-flash-lite" in url:
                return FakeResp(503, {"error": {"message": "Overloaded"}})
            return FakeResp(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": '{"brand":"Prusament","material":"PETG","subtype":"","color_name":"Galaxy Black","color_hex":"#1E1E24","initial_grams":1000,"spool_tare_grams":null,"nozzle_temp_min":240,"nozzle_temp_max":260,"bed_temp":85,"diameter_mm":1.75,"ean_barcode":"8594173675018","confidence":0.95}'
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
        r_scan = client.post("/api/spools/scan-label", files={"file": ("label.jpg", jpg_bytes, "image/jpeg")})
        assert r_scan.status_code == 200
        d_sc = r_scan.json()
        assert d_sc["ok"] is True
        assert d_sc["model"] == "gemini-3.8-flash"
        assert d_sc["spool"]["brand"] == "Prusament"
        assert d_sc["spool"]["material"] == "PETG"
        assert d_sc["spool"]["spool_tare_grams"] == 200.0  # Enriched from spool_catalog!
        assert d_sc["spool"]["ean_barcode"] == "8594173675018"


# ==============================================================================
# 4. MULTI-COLOR .3MF PRE-FLIGHT SPOOL CHECK & 1-CLICK SPOOLMAN IMPORTER
# ==============================================================================


def _make_synthetic_3mf_bytes(slots_xml: str, gcode_fallback: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if slots_xml:
            xml = f"""<?xml version="1.0" encoding="UTF-8"?>
            <config>
              <plate>
                <metadata key="index" value="1"/>
                <metadata key="prediction" value="5400"/>
                {slots_xml}
              </plate>
            </config>"""
            zf.writestr("Metadata/slice_info.config", xml)
        if gcode_fallback:
            zf.writestr("Metadata/plate_1.gcode", gcode_fallback)
    return buf.getvalue()


def test_preflight_3mf_check_shortage_and_replacement_suggestion(isolated_env):
    _, _, main_mod = isolated_env

    with TestClient(main_mod.app) as client:
        # Create printer + 3 spools:
        # Slot 1 loaded: Bambu PLA Green (30g left — NOT enough for 120g print!)
        # Slot 2 loaded: Bambu PLA Black (800g left — ENOUGH for 45g!)
        # Shelf spool #3: Bambu PLA Green (900g left — closest replacement for Slot 1!)
        pr = client.post("/api/printers", json={"name": "A1M", "model": "A1 Mini", "ip_address": "127.0.0.1", "serial_number": "SN_PF", "access_code": "12345678", "ams_type": "ams_lite"}).json()
        s1 = client.post("/api/spools", json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Bambu Green", "hex": "#00AE42", "label_weight": 1000, "remaining_g": 30}).json()
        s2 = client.post("/api/spools", json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Black", "hex": "#000000", "label_weight": 1000, "remaining_g": 800}).json()
        s3 = client.post("/api/spools", json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Bambu Green Backup", "hex": "#00B245", "label_weight": 1000, "remaining_g": 900}).json()
        client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": s1["id"]})
        client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 1, "spool_id": s2["id"]})

        threemf_bytes = _make_synthetic_3mf_bytes(
            '<filament id="1" type="PLA" color="#00AE42" used_g="120.0" used_m="40.0"/>'
            '<filament id="2" type="PLA" color="#000000" used_g="45.0" used_m="15.0"/>'
            '<filament id="3" type="ASA" color="#FF0000" used_g="200.0" used_m="60.0"/>'
        )
        resp = client.post("/api/preflight/check-3mf", files={"file": ("multicolor.3mf", threemf_bytes, "application/octet-stream")})
        assert resp.status_code == 200
        d = resp.json()
        assert d["ok"] is True
        assert d["ready"] is False
        assert d["raw_total_required_grams"] == 365.0
        # Default loss factor: 2.0% waste multiplier + 1.5g per-print overhead -> 123.9 + 45.9 + 204.0 = 373.8g
        assert d["total_required_grams"] == 373.8
        f1, f2, f3 = d["filaments"]
        assert f1["status"] == "swap_needed"
        assert f1["suggested_replacement"]["spool_id"] == s3["id"]
        assert f2["status"] == "ok"
        assert f3["status"] == "shortage"
        assert f3["shortage_grams"] == 204.0

        # Also test G-code header fallback (.3mf without slice_info.config, e.g. PrusaSlicer/OrcaSlicer)
        gcode_3mf = _make_synthetic_3mf_bytes(
            "",
            gcode_fallback="; filament used [g] = 40.5\n; filament_type = PLA\n; filament_colour = #000000\nG28\n",
        )
        r_gc = client.post("/api/preflight/check-3mf", files={"file": ("orca.3mf", gcode_3mf, "application/octet-stream")})
        assert r_gc.status_code == 200
        assert r_gc.json()["raw_total_required_grams"] == 40.5
        assert r_gc.json()["total_required_grams"] == 42.81


def test_spoolman_importer_live_url_json_csv_and_dedup(isolated_env):
    """Tests 1-Click Spoolman Importer (Live Server URL + JSON + CSV) with strict spoolman_id dedup & multi-roll safety!"""
    _, _, main_mod = isolated_env

    # Start a local mock Spoolman HTTP server with 2 IDENTICAL-COLOR physical rolls (id=101, id=102)!
    mock_spools = [
        {"id": 101, "remaining_weight": 780.0, "initial_weight": 1000.0, "spool_weight": 250.0, "price": 89.0, "comment": "Roll A", "filament": {"name": "Matte Black", "material": "PLA", "color_hex": "111111", "vendor": {"name": "Bambu Lab"}}},
        {"id": 102, "remaining_weight": 990.0, "initial_weight": 1000.0, "spool_weight": 250.0, "price": 89.0, "comment": "Roll B", "filament": {"name": "Matte Black", "material": "PLA", "color_hex": "111111", "vendor": {"name": "Bambu Lab"}}},
    ]

    class SpoolmanHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/v1/spool":
                body = json.dumps(mock_spools).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()
        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), SpoolmanHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with TestClient(main_mod.app) as client:
            # 1. Live URL import -> imports BOTH identical-color rolls as 2 separate spools!
            r1 = client.post("/api/spools/import-spoolman", data={"spoolman_url": f"http://127.0.0.1:{port}"})
            assert r1.status_code == 200
            d1 = r1.json()
            assert d1["imported"] == 2
            assert d1["skipped_duplicates"] == 0

            # 2. Re-import same Live URL -> 0 imported, 2 skipped_duplicates!
            r2 = client.post("/api/spools/import-spoolman", data={"spoolman_url": f"http://127.0.0.1:{port}"})
            assert r2.status_code == 200
            assert r2.json()["imported"] == 0
            assert r2.json()["skipped_duplicates"] == 2

            # 3. CSV upload with 1 duplicate (id=101) + 1 new spool (id=103)
            csv_bytes = (
                "id,filament.vendor.name,filament.material,filament.name,filament.color_hex,remaining_weight,initial_weight,spool_weight\n"
                "101,Bambu Lab,PLA,Matte Black,111111,780,1000,250\n"
                "103,Polymaker,PETG,Teal,14B8A6,650,1000,140\n"
            ).encode("utf-8")
            r3 = client.post("/api/spools/import-spoolman", files={"file": ("spoolman.csv", csv_bytes, "text/csv")})
            assert r3.status_code == 200
            assert r3.json()["imported"] == 1
            assert r3.json()["skipped_duplicates"] == 1

            all_sp = client.get("/api/spools").json()
            sm_ids = sorted(s["spoolman_id"] for s in all_sp if s.get("spoolman_id"))
            assert sm_ids == [101, 102, 103]
    finally:
        srv.shutdown()


# ==============================================================================
# 5. ANDROID 120 HZ PERFORMANCE & 4-WIDGET GALLERY STATIC GATE
# ==============================================================================


def test_android_120hz_zero_sync_http_and_4_widgets_gate():
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")

    # ZERO synchronous Bridge.httpRequest( calls anywhere in Android WebView!
    assert "Bridge.httpRequest(" not in mob_html, "REGRESSION: Synchronous Bridge.httpRequest( found on Android UI path!"
    assert "Bridge.saveStateAsync" in mob_html, "Debounced async persistence missing!"
    assert "__dirtyTabs" in mob_html, "Lazy tab rendering missing!"
    assert "mobPrintsRenderLimit" in mob_html, "History pagination missing!"
    assert "__mobRecRenderLimit" in mob_html, "250+ Picks pagination missing!"
    assert "mob-scan-fab" in mob_html, "Floating AI Label Scanner FAB missing!"
    assert "initMobPullToRefresh" in mob_html, "Pull-to-refresh gesture missing!"
    assert "openMobileLabelScanner" in mob_html, "AI Spool Label Scanner missing on Android!"
    assert "checkMobileAppUpdates" in mob_html, "In-App APK updater missing on Android!"

    # All 4 Android Widget classes + layouts + Manifest registrations + English default XMLs
    manifest = (REPO_ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    for cls_name in ("PrinterAppWidget", "MiniPrinterWidget", "SlimStatusWidget", "SpoolRackWidget"):
        assert (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / f"{cls_name}.java").is_file()
        assert f".{cls_name}" in manifest

    for layout_name in ("widget_printer.xml", "widget_mini.xml", "widget_slim.xml", "widget_spool_rack.xml"):
        txt = (REPO_ROOT / "android" / "res" / "layout" / layout_name).read_text(encoding="utf-8")
        assert "GOTOWA" not in txt, f"Legacy Polish 'GOTOWA' found in {layout_name}!"
        assert "Bambu Lab A1 Mini" not in txt, f"Legacy hardcoded 'Bambu Lab A1 Mini' found in {layout_name}!"
