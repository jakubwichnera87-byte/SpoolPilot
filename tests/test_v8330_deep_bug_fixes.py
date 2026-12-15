"""Regression tests for SpoolPilot v8.3.30 deep bug-hunt fixes across all subsystems."""

from __future__ import annotations

import asyncio
import io
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent




def test_updater_install_windows_local_only_and_ignores_download_url(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import main as main_mod
    from backend import updater as updater_mod

    with TestClient(main_mod.app) as client:
        # Remote client must get 403
        monkeypatch.setattr(main_mod, "_is_local_request", lambda req: False)
        r_remote = client.post(
            "/api/updater/install-windows",
            json={"download_url": "https://evil.example/payload.exe"},
        )
        assert r_remote.status_code == 403

        # Local client must NOT forward untrusted download_url to install_windows_update
        captured: dict = {}

        async def fake_install(
            current_version: str,
            printer_gcode_state: str = "IDLE",
            force_download_url: str | None = None,
            dry_run: bool = False,
            channel: str = "stable",
        ):
            captured["current_version"] = current_version
            captured["printer_gcode_state"] = printer_gcode_state
            captured["channel"] = channel
            captured["force_download_url"] = force_download_url
            return {"ok": True, "stub": True}

        monkeypatch.setattr(main_mod, "_is_local_request", lambda req: True)
        monkeypatch.setitem(main_mod.hub.state, "gcode_state", "IDLE")
        monkeypatch.setattr(main_mod, "install_windows_update", fake_install)
        r_local = client.post(
            "/api/updater/install-windows",
            json={"download_url": "https://evil.example/payload.exe"},
        )
        assert r_local.status_code == 200
        assert captured.get("current_version") == main_mod.app.version
        assert captured.get("force_download_url") is None


def test_mobile_sync_batch_quick_deduct_plus_weigh_and_backdated_dryer_stop(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        r_sp = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Basic",
                "color_name": "Black",
                "rgba": "111111FF",
                "label_weight": 1000.0,
                "core_weight": 250.0,
                "weight_used": 100.0,
            },
        )
        assert r_sp.status_code == 200
        sp_id = r_sp.json()["id"]

        # Seed a cancelled print linked via slot_breakdown_json
        conn = sqlite3.connect(db_mod.get_db_path())
        bd = json.dumps([{"slot_id": 1, "spool_id": sp_id, "material": "PLA", "grams": 100.0}])
        cur = conn.execute(
            """
            INSERT INTO prints (title, status, filament_grams, filament_type, slot_breakdown_json, started_at, completed_at)
            VALUES ('Cancelled Part', 'cancelled', 100.0, 'PLA', ?, datetime('now', '-20 minutes'), datetime('now', '-10 minutes'))
            """,
            (bd,),
        )
        pid = cur.lastrowid
        old_ts = (datetime.now(timezone.utc) - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("UPDATE spools SET updated_at = ? WHERE id = ?", (old_ts, sp_id))
        conn.commit()
        conn.close()

        # Batch: print_quick_deduct (spool_id=None!) followed by weigh on same spool
        t1 = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        t2 = (datetime.now(timezone.utc) - timedelta(minutes=4)).isoformat()
        r_sync = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_qd_1",
                        "kind": "print_quick_deduct",
                        "print_id": pid,
                        "deduct_grams": 40.0,
                        "ts": t1,
                    },
                    {
                        "op_id": "op_w_2",
                        "kind": "weigh",
                        "spool_id": sp_id,
                        "measured_gross_g": 850.0,  # 850 - 250 core = 600g remaining
                        "ts": t2,
                    },
                ]
            },
        )
        assert r_sync.status_code == 200
        data = r_sync.json()
        assert data["applied"] == 2
        assert data["skipped_stale"] == 0

        sp_after = next(s for s in client.get("/api/spools").json() if s["id"] == sp_id)
        assert abs(float(sp_after["remaining_g"]) - 600.0) < 0.2

        # Backdated dryer_stop logs accurate elapsed duration & dried_at instead of server clock
        started_at = (datetime.now(timezone.utc) - timedelta(hours=10)).strftime("%Y-%m-%d %H:%M:%S")
        until_at = (datetime.now(timezone.utc) - timedelta(hours=4)).strftime("%Y-%m-%d %H:%M:%S")
        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute(
            "UPDATE spools SET drying_started_at = ?, drying_until = ?, drying_target_temp = 55 WHERE id = ?",
            (started_at, until_at, sp_id),
        )
        conn.commit()
        conn.close()

        stop_ts = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()  # 4h after started_at
        r_dry = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_dry_stop_1",
                        "kind": "dryer_stop",
                        "spool_id": sp_id,
                        "complete": True,
                        "ts": stop_ts,
                    }
                ]
            },
        )
        assert r_dry.status_code == 200
        assert r_dry.json()["applied"] == 1
        logs = client.get(f"/api/drying-logs?spool_id={sp_id}").json()["items"]
        assert len(logs) >= 1
        assert abs(float(logs[0]["duration_hours"]) - 4.0) < 0.2
        assert logs[0]["dried_at"].startswith(stop_ts[:13].replace("T", " "))


def test_analytics_days_scoping_and_multimaterial_breakdown(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        r_sp1 = client.post(
            "/api/spools",
            json={"brand": "Bambu Lab", "material": "PLA", "color_name": "White", "rgba": "FFFFFFFF"},
        )
        sp1_id = r_sp1.json()["id"]

        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute(
            "INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c, notes) VALUES (?, datetime('now', '-2 days'), 4.0, 55, 'recent')",
            (sp1_id,),
        )
        conn.execute(
            "INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c, notes) VALUES (?, datetime('now', '-60 days'), 8.0, 55, 'old')",
            (sp1_id,),
        )
        conn.execute(
            "INSERT INTO spool_usage_logs (spool_id, grams_used, print_title, created_at) VALUES (?, 30.0, 'recent', datetime('now', '-2 days'))",
            (sp1_id,),
        )
        conn.execute(
            "INSERT INTO spool_usage_logs (spool_id, grams_used, print_title, created_at) VALUES (?, 200.0, 'old', datetime('now', '-60 days'))",
            (sp1_id,),
        )
        breakdown = json.dumps(
            [
                {"slot": 1, "material": "PLA", "grams": 60.0},
                {"slot": 2, "material": "PETG", "grams": 40.0},
            ]
        )
        conn.execute(
            """
            INSERT INTO prints (title, status, filament_grams, filament_type, slot_breakdown_json, started_at, completed_at)
            VALUES ('MultiMat', 'completed', 100.0, 'PLA', ?, datetime('now', '-1 days'), datetime('now', '-1 days'))
            """,
            (breakdown,),
        )
        conn.commit()
        conn.close()

        r7 = client.get("/api/analytics?days=7")
        assert r7.status_code == 200
        a7 = r7.json()
        assert a7["drying_stats"]["total_sessions"] == 1
        assert abs(float(a7["drying_stats"]["total_hours"]) - 4.0) < 0.05
        sp1_row = next(x for x in a7["by_spool"] if x.get("id") == sp1_id)
        assert abs(float(sp1_row["logged_grams_used"]) - 30.0) < 0.05
        by_mat = {m["material"]: m["grams"] for m in a7["by_material"]}
        assert abs(by_mat.get("PLA", 0.0) - 60.0) < 0.1
        assert abs(by_mat.get("PETG", 0.0) - 40.0) < 0.1




def test_model_hub_sanitization_and_cloud_cancelled_scaling(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod, model_hub, bambu_cloud
    import httpx

    # 1. inspect_github_3d_repo uses sanitized clean_repo in URLs and fields (trims leading/trailing slashes/spaces)
    class _FakeResp:
        def __init__(self, status_code: int, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self):
            return self._payload

    async def _fake_get_gh(self, url, **kwargs):
        if "/git/trees" in url:
            return _FakeResp(200, {"tree": []})
        if "/contents" in url or "/releases" in url:
            return _FakeResp(200, [])
        return _FakeResp(200, {"full_name": "owner/repo", "default_branch": "main", "description": "ok"})

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get_gh)
    gh_out = asyncio.run(model_hub.inspect_github_3d_repo("  /owner/repo/  "))
    assert gh_out["platform"] == "github"
    assert gh_out["id"] == "owner/repo"
    assert gh_out["web_url"] == "https://github.com/owner/repo"

    with pytest.raises(ValueError):
        asyncio.run(model_hub.inspect_github_3d_repo("owner/repo?evil=1"))

    # 2. Bambu Cloud breakdown scales cancelled print proportionally
    async def _fake_get_cloud(self, url, **kwargs):
        return _FakeResp(
            200,
            {
                "hits": [
                    {
                        "id": 999111,
                        "status": 3,  # cancelled
                        "weight": 100.0,
                        "amsDetailMapping": [
                            {"ams": 0, "targetColor": "FFFFFFFF", "filamentType": "PLA", "weight": 60.0},
                            {"ams": 1, "targetColor": "000000FF", "filamentType": "PLA", "weight": 40.0},
                        ],
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get_cloud)

    async def _run_cloud():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "FAKE_TOKEN")
            await conn.execute(
                """
                INSERT INTO prints (title, status, filament_grams, filament_type, cloud_task_id, started_at, completed_at)
                VALUES ('Part', 'cancelled', 25.0, 'PLA', '999111', datetime('now', '-10 minutes'), datetime('now', '-5 minutes'))
                """
            )
            await conn.commit()
            cur = await conn.execute("SELECT * FROM prints WHERE cloud_task_id = '999111' LIMIT 1")
            prow = await cur.fetchone()
            return await bambu_cloud.fetch_cloud_breakdown_for_print(conn, prow)
        finally:
            await conn.close()

    out = asyncio.run(_run_cloud())
    assert out["ok"] is True
    assert out["is_incomplete"] is True
    assert abs(sum(b["grams"] for b in out["breakdown"]) - 25.0) < 0.2
    assert abs(out["breakdown"][0]["grams"] - 15.0) < 0.2
    assert abs(out["breakdown"][0]["planned_grams"] - 60.0) < 0.2


def test_importer_hash_path_and_traversal_guard(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path / "app_data"))
    from backend import db as db_mod
    from backend.importer import _safe_bambuddy_child, _SAFE_IMPORT_IMAGE_EXTS, import_from_bambuddy

    # 1. Path traversal guard & extension allowlist
    base = tmp_path / "bambuddy_root"
    base.mkdir()
    inside = base / "thumb.png"
    inside.write_bytes(b"png")
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"secret")
    assert _safe_bambuddy_child(base, inside) == inside.resolve()
    assert _safe_bambuddy_child(base, base / ".." / "secret.png") is None
    assert ".html" not in _SAFE_IMPORT_IMAGE_EXTS
    assert ".png" in _SAFE_IMPORT_IMAGE_EXTS

    # 2. Directory containing '#' in path opens read-only SQLite cleanly via as_uri()
    hash_dir = tmp_path / "folder#1"
    hash_dir.mkdir()
    db_file = hash_dir / "bambuddy.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        """
        CREATE TABLE print_archives (
            id INTEGER PRIMARY KEY,
            print_name TEXT,
            status TEXT,
            filament_used_grams REAL,
            filament_type TEXT,
            print_time_seconds INTEGER
        )
        """
    )
    conn.execute(
        "INSERT INTO print_archives (id, print_name, status, filament_used_grams, filament_type, print_time_seconds) VALUES (1, 'HashTest', 'completed', 12.5, 'PLA', 600)"
    )
    conn.commit()
    conn.close()

    async def _run():
        await db_mod.init_db()
        return await import_from_bambuddy(hash_dir)

    res = asyncio.run(_run())
    assert res["ok"] is True
    assert res["prints"] == 1






