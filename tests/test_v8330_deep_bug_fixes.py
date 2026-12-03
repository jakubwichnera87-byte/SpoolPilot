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


def test_bundle_redacts_printer_secrets_for_unpaired_lan_clients(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute(
            """
            INSERT INTO printers (name, serial_number, ip_address, access_code, api_key, is_active)
            VALUES ('A1', '03919A000001', '192.168.1.50', '12345678', 'SECRET_OCTO_KEY', 1)
            """
        )
        conn.commit()
        conn.close()

        r_pair = client.get("/api/mobile/pair-info")
        assert r_pair.status_code == 200
        pair_url = r_pair.json().get("pair_url") or ""
        pair_token = (parse_qs(urlparse(pair_url).query).get("t") or [""])[0]
        assert pair_token

        # 1. Direct helper test
        sample_bundle = {
            "cloud": {"token": "B_TOK"},
            "paired_gemini_api_key": "G_KEY",
            "printer": {"id": 1, "access_code": "12345678", "api_key": "SECRET_OCTO_KEY", "name": "A1"},
            "printer_config": {"id": 1, "access_code": "12345678", "api_key": "SECRET_OCTO_KEY"},
            "printers_list": [
                {"id": 1, "access_code": "12345678", "api_key": "SECRET_OCTO_KEY"},
                {"id": 2, "access_code": "87654321", "api_key": "SECRET_2"},
            ],
        }
        redacted = main_mod._redact_bundle_account_secrets(sample_bundle)
        assert "paired_gemini_api_key" not in redacted
        assert redacted["cloud"]["token"] == ""
        assert redacted["printer"]["access_code"] == ""
        assert redacted["printer"]["api_key"] == ""
        assert redacted["printer_config"]["access_code"] == ""
        assert redacted["printer_config"]["api_key"] == ""
        assert all(p["access_code"] == "" and p["api_key"] == "" for p in redacted["printers_list"])

        # 2. HTTP endpoint: unpaired remote LAN request gets redacted secrets; paired gets access_code
        monkeypatch.setattr(main_mod, "_is_local_request", lambda req: False)
        r_unpaired = client.get("/api/mobile/bundle")
        assert r_unpaired.status_code == 200
        b_unp = r_unpaired.json()
        assert b_unp.get("printer", {}).get("access_code") == ""
        assert b_unp.get("printer", {}).get("api_key") == ""
        for pr in b_unp.get("printers_list", []):
            assert pr.get("access_code", "") == ""
            assert pr.get("api_key", "") == ""

        r_paired = client.get("/api/mobile/bundle", headers={"Authorization": f"Bearer {pair_token}"})
        assert r_paired.status_code == 200
        b_ok = r_paired.json()
        assert b_ok.get("printer", {}).get("access_code") == "12345678"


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


def test_smart_plug_webhook_keeps_off_state_and_ai_guard_no_false_alert(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend.smart_plug import SmartPlugManager
    from backend.ai_guard import AICameraGuard
    from PIL import Image

    async def _run():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "smart_plug_enabled", "true")
            await db_mod.set_setting(conn, "smart_plug_type", "webhook")
            await db_mod.set_setting(conn, "smart_plug_ip", "192.168.1.99/off")
            await db_mod.set_setting(conn, "ai_guard_enabled", "true")
            await db_mod.set_setting(conn, "ai_guard_sensitivity", "40")
            await db_mod.set_setting(conn, "gemini_api_key", "FAKE_GEMINI_KEY")
            await conn.execute(
                "INSERT INTO printers (name, serial_number, ip_address, access_code, is_active) VALUES ('A1', 'SER001', '192.168.1.50', '12345678', 1)"
            )
            await conn.commit()
        finally:
            await conn.close()

        # 1. Webhook smart plug must NOT flip is_on back to True on poll_status()
        mgr = SmartPlugManager()
        mgr.state["is_on"] = False
        st = await mgr.poll_status()
        assert st["is_on"] is False
        assert st["reachable"] is True

        # 2. AI Guard must NOT promote a Gemini Vision "ok" frame to "alert"
        guard = AICameraGuard()
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), (120, 130, 140)).save(buf, format="JPEG")
        jpg = buf.getvalue()

        guard._capture_frame = AsyncMock(return_value=jpg)
        guard._analyze_gemini_vision = AsyncMock(
            return_value={
                "status": "ok",
                "confidence": 55.0,
                "spaghetti_score": 55.0,
                "blob_score": 0.0,
                "summary": "Print looks normal.",
                "summary_pl": "Wydruk wygląda poprawnie.",
                "engine": "gemini-3-flash-preview",
            }
        )

        class _FakeHub:
            state = {"gcode_state": "RUNNING", "layer_num": 12, "subtask_name": "Bench"}

            async def broadcast_raw(self, payload):
                pass

        res = await guard.inspect_now(_FakeHub(), manual_trigger=True)
        assert res["status"] == "ok"

    asyncio.run(_run())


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


def test_slicer_bridge_engineering_materials_zero_cost_and_negative_grams(tmp_path: Path):
    from backend.slicer_bridge import (
        _resolve_slicer_material_defaults,
        export_spools_to_orcaslicer,
        export_spools_to_prusaslicer,
    )

    _, m_pa6, key_pa6 = _resolve_slicer_material_defaults("PA6-CF")
    assert key_pa6 == "PA-CF"
    assert m_pa6["nozzle"] >= 280
    _, m_ny, key_ny = _resolve_slicer_material_defaults("Nylon")
    assert key_ny == "PA"
    assert m_ny["nozzle"] >= 260

    spools = [
        {
            "id": 7,
            "brand": "Bambu Lab",
            "material": "PA6-CF",
            "color_name": "Black",
            "rgba": "111111FF",
            "remaining_g": -15.0,
            "cost_per_kg": 0.0,
        }
    ]
    res_o = export_spools_to_orcaslicer(spools, appdata_override=tmp_path)
    assert res_o["ok"] is True
    json_files = list((tmp_path / "OrcaSlicer").rglob("SpoolPilot #7*.json"))
    assert len(json_files) == 1
    data = json.loads(json_files[0].read_text(encoding="utf-8"))
    assert data["filament_type"] == ["PA-CF"]
    assert data["filament_cost"] == ["0.00"]
    assert "g)" not in data["name"] and "g]" not in data["name"]

    res_p = export_spools_to_prusaslicer(spools, appdata_override=tmp_path)
    assert res_p["ok"] is True
    ini_files = list((tmp_path / "PrusaSlicer" / "filament").glob("SpoolPilot #7*.ini"))
    assert len(ini_files) == 1
    ini_txt = ini_files[0].read_text(encoding="utf-8")
    assert "filament_type = PA-CF" in ini_txt
    assert "filament_cost = 0.00" in ini_txt
    assert "(0g remaining)" in ini_txt
    assert "g)" not in ini_files[0].name and "g]" not in ini_files[0].name


def test_parsers_gcode_3mf_mesh_filament_math_qr_and_drivers(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path / "mesh_data"))
    from backend.gcode_analysis import analyze_gcode_in_3mf
    from backend.threemf import parse_3mf_file
    from backend.mesh_engine import _read_stl_triangles, build_smart_studio_3mf
    from backend.drivers.filament_math import mm_to_grams, grams_to_mm, get_material_density
    from backend.drivers.bambu_driver import BambuPrinterDriver
    from backend.drivers.base import BasePrinterDriver
    from backend.qr_nfc_pricing import _safe_hex_color

    # 1. G-code analysis: quoted object name with spaces + combined M73 P.. R.. L..
    slice_info = """<?xml version="1.0" encoding="UTF-8"?>
    <config>
      <plate>
        <metadata key="index" value="1"/>
        <object identify_id="42" name="Phone Stand" skipped="false"/>
      </plate>
    </config>
    """
    gcode_text = (
        "; total layer number: 5\n"
        "; purged weight [g] : 12.5\n"
        "M83\n"
        "M73 P20 R40 L1\n"
        'EXCLUDE_OBJECT_START NAME="Phone Stand"\n'
        "G1 X10 Y10 E5.0\n"
        'EXCLUDE_OBJECT_END NAME="Phone Stand"\n'
        "M73 P60 R20 L3\n"
        "G1 X20 Y20 E10.0\n"
    )
    z3mf = tmp_path / "sample.3mf"
    with zipfile.ZipFile(z3mf, "w") as zf:
        zf.writestr("Metadata/slice_info.config", slice_info)
        zf.writestr("Metadata/plate_1.gcode", gcode_text)
    ga = analyze_gcode_in_3mf(z3mf)
    assert ga is not None
    assert ga.total_layers >= 3
    assert 42 in ga.objects
    assert ga.objects[42] == "Phone Stand"
    # Verify extrusion was attributed to object 42!
    assert ga.object_mm(42) >= 4.9

    parsed = parse_3mf_file(z3mf)
    assert abs(float(parsed.purge_grams) - 12.5) < 0.05

    # 2. ASCII STL fallback with "10.", ".5", uppercase VERTEX, and a broken facet doesn't shift vertices
    stl_text = (
        "solid test\n"
        "  facet normal 0 0 1\n"
        "    outer loop\n"
        "      VERTEX 0. 0. 0.\n"
        "      VERTEX 10. .5 0.\n"
        "    endloop\n"  # broken facet with only 2 vertices -> must be skipped without shifting next facet
        "  endfacet\n"
        "  facet normal 0 0 1\n"
        "    outer loop\n"
        "      VERTEX 0. 0. 0.\n"
        "      VERTEX 10. 0. 0.\n"
        "      VERTEX 0. 10. 0.\n"
        "    endloop\n"
        "  endfacet\n"
        "endsolid test\n"
    )
    stl_file = tmp_path / "broken_plus_good.stl"
    stl_file.write_text(stl_text, encoding="utf-8")
    tris = _read_stl_triangles(stl_file)
    assert len(tris) == 1
    assert tris[0][1][0] == pytest.approx(10.0)

    # 3. 3MF export preserves 0.0 cost and skips degenerate triangles
    out_3mf = build_smart_studio_3mf(
        [stl_file],
        active_spools=[{"material": "PLA", "rgba": "FF0000FF", "cost_per_kg": 0.0}],
        output_name="smart_out.3mf",
    )
    assert out_3mf is not None and out_3mf.exists()
    with zipfile.ZipFile(out_3mf, "r") as zf:
        model_xml = zf.read("3D/3dmodel.model").decode("utf-8")
        assert "<triangles>" in model_xml

    # 4. Filament math NaN guards & material densities
    assert mm_to_grams(float("nan")) == 0.0
    assert mm_to_grams(float("inf")) == 0.0
    assert grams_to_mm(float("nan")) == 0.0
    assert get_material_density("PET-G") == pytest.approx(1.27)
    assert get_material_density("PA6") == pytest.approx(1.14)
    assert get_material_density("TPU95A") == pytest.approx(1.21)

    # 5. QR/NFC _safe_hex_color supports 8-char RGBA with leading '#'
    assert _safe_hex_color("#FF0000FF") == "#FF0000"
    assert _safe_hex_color("#0F0") == "#00FF00"

    # 6. BambuPrinterDriver recognizes cloud_mqtt_connected as online
    class _FakeHub:
        state = {
            "ip_address": "192.168.1.50",
            "connected": False,
            "lan_connected": False,
            "cloud_mqtt_connected": True,
            "gcode_state": "IDLE",
        }

    drv = BambuPrinterDriver("192.168.1.50", hub=_FakeHub())
    tel = asyncio.run(drv.get_status())
    assert tel.online is True

    # 7. IPv6 camera host bracketing in BasePrinterDriver
    d_v6 = BambuPrinterDriver("2001:db8::1")
    cands = d_v6.resolve_camera_candidates(["http://{host}/webcam/?action=snapshot"])
    assert any("http://[2001:db8::1]/webcam/?action=snapshot" == c for c in cands)


def test_frontend_android_and_streamdeck_static_fixes():
    app_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "color_hex: it.hex" in app_js

    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert "evalDrying(s).due" in mob_html
    assert '"delete_drying_log"' in mob_html
    assert '"print_fav"' in mob_html
    assert "function mobShopAddFromSpool(spoolId, qty = 1" in mob_html
    assert "client_log_id" in mob_html

    pps_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    assert "mqtt-close" in pps_java or "new Thread(" in pps_java

    main_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    assert 'removeJavascriptInterface("NativeBridge")' in main_java

    widget_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrinterAppWidget.java").read_text(encoding="utf-8")
    assert '!sp.isNull("hex")' in widget_java

    sd_core = (ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "bin" / "core.js").read_text(encoding="utf-8")
    assert "isManual" in sd_core
