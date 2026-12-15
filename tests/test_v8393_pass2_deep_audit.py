"""Regression tests for SpoolPilot v8.3.93 Pass-2 deep audit (40 fixes across drivers, model_hub, mesh_engine, recommendation_engine, lan_discovery, preflight_and_spoolman, ams_swap, updater, notifier, slicer_bridge, camera_stream, desktop_app, MqttHelper, gcode_studio.js, Stream Deck PI/SVG)."""

from __future__ import annotations

import asyncio
import io
import subprocess
import zipfile
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent








def test_updater_rejects_truncated_download_and_redirect_exhaustion(tmp_path: Path):
    from backend import updater

    # Truncated download (Content-Length: 1000, body only 10 bytes)
    def _trunc_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-length": "1000"}, content=b"shortbytes")

    async def _run_trunc():
        async with httpx.AsyncClient(transport=httpx.MockTransport(_trunc_handler)) as cli:
            await updater._stream_verified_download(
                f"https://github.com/{updater.GITHUB_REPO}/releases/download/v8.3.93/SpoolPilot_Setup_v8.3.93.exe",
                tmp_path / "setup.exe",
                "8.3.93",
                http_client=cli,
            )

    with pytest.raises(RuntimeError, match="Incomplete"):
        asyncio.run(_run_trunc())
    assert not (tmp_path / "setup.exe").exists()

    # Redirect loop exhaustion must NOT promote a pre-existing stale .part file
    stale_part = tmp_path / "setup2.exe.part"
    stale_part.write_bytes(b"STALE_EVIL_PAYLOAD")

    def _redir_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": str(req.url)})

    async def _run_redir():
        async with httpx.AsyncClient(transport=httpx.MockTransport(_redir_handler)) as cli:
            await updater._stream_verified_download(
                f"https://github.com/{updater.GITHUB_REPO}/releases/download/v8.3.93/SpoolPilot_Setup_v8.3.93.exe",
                tmp_path / "setup2.exe",
                "8.3.93",
                http_client=cli,
            )

    with pytest.raises(RuntimeError, match="Too many redirects"):
        asyncio.run(_run_redir())
    assert not (tmp_path / "setup2.exe").exists()










def test_offline_early_dryer_stop_reconciles_auto_completed_timer(tmp_path: Path, monkeypatch):
    import sqlite3
    from datetime import datetime, timedelta, timezone
    from fastapi.testclient import TestClient

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        r_sp = client.post(
            "/api/spools",
            json={"brand": "Bambu Lab", "material": "PETG", "color_name": "Black", "rgba": "000000FF"},
        )
        assert r_sp.status_code == 200
        sp_id = r_sp.json()["id"]

        now = datetime.now(timezone.utc)
        started_at = (now - timedelta(hours=10)).strftime("%Y-%m-%d %H:%M:%S")
        until_at = (now - timedelta(hours=4)).strftime("%Y-%m-%d %H:%M:%S")
        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute(
            "UPDATE spools SET drying_started_at = ?, drying_until = ?, drying_target_temp = 65 WHERE id = ?",
            (started_at, until_at, sp_id),
        )
        conn.commit()
        conn.close()

        # Deterministically run the background auto-completer FIRST (simulating PC waking up before phone syncs)
        async def _run_auto():
            c = await db_mod.get_db()
            try:
                return await main_mod._auto_complete_expired_dryers(c)
            finally:
                await c.close()

        asyncio.run(_run_auto())
        logs_before = client.get(f"/api/drying-logs?spool_id={sp_id}").json()["items"]
        assert len(logs_before) == 1
        assert abs(float(logs_before[0]["duration_hours"]) - 6.0) < 0.2

        # Phone now syncs an earlier stop (4h after start)
        stop_dt = now - timedelta(hours=6)
        r_sync = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_reconcile_dry_1",
                        "kind": "dryer_stop",
                        "spool_id": sp_id,
                        "complete": True,
                        "ts": stop_dt.isoformat(),
                    }
                ]
            },
        )
        assert r_sync.status_code == 200
        assert r_sync.json()["applied"] == 1

        logs_after = client.get(f"/api/drying-logs?spool_id={sp_id}").json()["items"]
        assert len(logs_after) == 1  # reconciled in place, no duplicate log row
        assert abs(float(logs_after[0]["duration_hours"]) - 4.0) < 0.2
        assert logs_after[0]["dried_at"].startswith(stop_dt.strftime("%Y-%m-%d %H:"))

        conn2 = sqlite3.connect(db_mod.get_db_path())
        db_last_at, db_last_hrs = conn2.execute(
            "SELECT last_dried_at, last_dried_hours FROM spools WHERE id = ?",
            (sp_id,),
        ).fetchone()
        conn2.close()
        assert abs(float(db_last_hrs) - 4.0) < 0.2
        assert str(db_last_at).startswith(stop_dt.strftime("%Y-%m-%d %H:"))

