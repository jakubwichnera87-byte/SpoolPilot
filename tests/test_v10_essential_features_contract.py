"""Contract tests for Alpha v10.0.3 newly wired essential features:
- Spool Tare Calibration (/api/spools/{id}/calibrate-tare)
- Drying Log Delete & Clear (/api/drying-logs/{id}, /api/drying-logs/clear)
- Failed Print Quick-Deduct idempotency (/api/prints/{id}/quick-deduct)
- Archived .3mf Download (/api/prints/{id}/download-3mf)
- Maintenance Task Delete (/api/maintenance/{id})
- Fleet Reconnect (/api/printer/reconnect)
- G-code Wizard Templates, X-Ray File Analyzer & RTTTL Melody Composer
"""
from __future__ import annotations

import asyncio
import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from backend import db as db_mod
from backend.main import app


def _seed_base(tmp_path: Path) -> tuple[int, int, int, int]:
    async def _run() -> tuple[int, int, int, int]:
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            cur_p = await conn.execute(
                """
                INSERT INTO printers (name, model, serial_number, ip_address, access_code, is_active)
                VALUES ('A1 Mini Test', 'A1 Mini', '0309DA4A0100099', '192.168.1.99', '12345678', 1)
                """
            )
            pid = int(cur_p.lastrowid)
            cur_s = await conn.execute(
                """
                INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used)
                VALUES ('Bambu Lab', 'PLA', 'Matte', 'Ash Gray', '9B9EA0FF', 1000.0, 250.0, 50.0)
                """
            )
            sid = int(cur_s.lastrowid)
            # Create a real archived .3mf inside data dir
            arch_dir = db_mod.get_data_dir() / "archives"
            arch_dir.mkdir(parents=True, exist_ok=True)
            arch_path = arch_dir / "failed_bracket.3mf"
            with zipfile.ZipFile(arch_path, "w") as zf:
                zf.writestr("Metadata/plate_1.gcode", "; total filament weight [g] : 40.0\nM104 S220\nM140 S65\nG28\n")
            cur_pr = await conn.execute(
                """
                INSERT INTO prints (
                    title, filename, status, source, filament_grams, planned_grams,
                    filament_type, filament_color, duration_seconds, grams_deducted,
                    archive_3mf_path, slot_breakdown_json
                )
                VALUES (
                    'Failed_Bracket_Test', 'failed_bracket.3mf', 'failed', 'lan',
                    0.0, 40.0, 'PLA', '#9B9EA0', 1200, 0, ?, ?
                )
                """,
                (
                    str(arch_path),
                    f'[{{"ams_id": 0, "slot_id": 0, "spool_id": {sid}, "planned_grams": 40.0, "grams": 0.0}}]',
                ),
            )
            print_id = int(cur_pr.lastrowid)
            cur_m = await conn.execute(
                """
                INSERT INTO maintenance_items (printer_id, name, description, interval_hours, enabled)
                VALUES (?, 'Clean Lead Screw', 'Test task', 100.0, 1)
                """,
                (pid,),
            )
            maint_id = int(cur_m.lastrowid)
            await conn.commit()
            return pid, sid, print_id, maint_id
        finally:
            await conn.close()

    return asyncio.run(_run())


def test_v10_essential_features_full_contracts(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    _pid, sid, print_id, maint_id = _seed_base(tmp_path)

    with TestClient(app) as client:
        # 1. Spool Tare Calibration (1258 g gross - 1000 g label = 258 g empty core)
        r_tare = client.post(
            f"/api/spools/{sid}/calibrate-tare",
            json={"new_full_gross_g": 1258.0, "label_weight_g": 1000.0, "reset_used_to_zero": True},
        )
        assert r_tare.status_code == 200, r_tare.text
        body_tare = r_tare.json()
        assert abs(float(body_tare["core_weight"]) - 258.0) < 0.01
        assert abs(float(body_tare["calibrated_tare_g"]) - 258.0) < 0.01
        assert abs(float(body_tare["remaining_g"]) - 1000.0) < 0.01

        # Reject unrealistic negative tare
        r_bad_tare = client.post(
            f"/api/spools/{sid}/calibrate-tare",
            json={"new_full_gross_g": 800.0, "label_weight_g": 1000.0},
        )
        assert r_bad_tare.status_code == 400

        # 2. Drying logs create -> delete single -> clear all
        r_d1 = client.post(f"/api/spools/{sid}/dry", json={"temp_c": 55, "duration_hours": 4.0})
        r_d2 = client.post(f"/api/spools/{sid}/dry", json={"temp_c": 60, "duration_hours": 6.0})
        assert r_d1.status_code == 200 and r_d2.status_code == 200
        d_before = client.get("/api/drying-logs").json()
        logs_before = d_before["items"] if isinstance(d_before, dict) and "items" in d_before else d_before
        assert len(logs_before) == 2
        r_del_one = client.delete(f"/api/drying-logs/{logs_before[0]['id']}")
        assert r_del_one.status_code == 200
        d_after_one = client.get("/api/drying-logs").json()
        assert len(d_after_one["items"] if isinstance(d_after_one, dict) and "items" in d_after_one else d_after_one) == 1
        r_clear = client.post("/api/drying-logs/clear", json={})
        assert r_clear.status_code == 200
        d_after_clr = client.get("/api/drying-logs").json()
        assert len(d_after_clr["items"] if isinstance(d_after_clr, dict) and "items" in d_after_clr else d_after_clr) == 0

        # 3. Quick-Deduct on failed print (50% of 40 g = 20 g) + single-deduction idempotency!
        r_qd = client.post(f"/api/prints/{print_id}/quick-deduct", json={"percent": 50})
        assert r_qd.status_code == 200, r_qd.text
        qd_data = r_qd.json()
        assert qd_data["ok"] is True
        assert abs(float(qd_data["print"]["filament_grams"]) - 20.0) < 0.1
        assert qd_data["print"]["grams_deducted"] is True

        # Second call must NOT deduct twice
        r_qd2 = client.post(f"/api/prints/{print_id}/quick-deduct", json={"percent": 50})
        assert r_qd2.status_code == 200
        assert r_qd2.json().get("already_deducted") is True

        # 4. Download archived .3mf
        r_dl = client.get(f"/api/prints/{print_id}/download-3mf")
        assert r_dl.status_code == 200
        assert zipfile.is_zipfile(io.BytesIO(r_dl.content))

        # 5. Delete Maintenance item
        r_md = client.delete(f"/api/maintenance/{maint_id}")
        assert r_md.status_code == 200
        remaining_maint = client.get("/api/maintenance").json()["items"]
        assert all(m["id"] != maint_id for m in remaining_maint)

        # 6. Fleet reconnect endpoint
        r_rec = client.post("/api/printer/reconnect", json={})
        assert r_rec.status_code == 200

        # 7. G-code Studio: Wizard Templates CRUD
        r_tsave = client.post(
            "/api/gcode-studio/wizard/templates",
            json={"name": "Night Quiet A1", "config": {"base_printer": "Bambu Lab A1 mini 0.4 nozzle", "start_sound": False}},
        )
        assert r_tsave.status_code == 200, r_tsave.text
        r_tlist = client.get("/api/gcode-studio/wizard/templates")
        assert r_tlist.status_code == 200
        assert "Night Quiet A1" in r_tlist.json()["templates"]
        r_tdel = client.delete("/api/gcode-studio/wizard/templates/Night%20Quiet%20A1")
        assert r_tdel.status_code == 200
        assert "Night Quiet A1" not in client.get("/api/gcode-studio/wizard/templates").json()["templates"]

        # 8. G-code Studio: X-Ray File Analyzer
        gcode_bytes = b"; total filament weight [g] : 42.5\n; total layer number: 120\nM104 S220\nM140 S65\nG28\n"
        r_xray = client.post(
            "/api/gcode-studio/tools/analyze",
            data={"price_per_kg_pln": "60"},
            files={"file": ("sample_part.gcode", gcode_bytes, "text/plain")},
        )
        assert r_xray.status_code == 200, r_xray.text
        an = r_xray.json()["analysis"]
        assert abs(float(an["weight_g"]) - 42.5) < 0.1
        assert int(an["layers"]) == 120
        assert an["m622_balanced"] is True

        # 9. G-code Studio: RTTTL -> M1006 Melody Composer
        r_rtttl = client.post(
            "/api/gcode-studio/melodies/parse-rtttl",
            json={"rtttl": "Mario:d=4,o=5,b=100:16e6,16e6,32p,8e6,16c6,8e6,8g6", "volume_pct": 70},
        )
        assert r_rtttl.status_code == 200, r_rtttl.text
        mel = r_rtttl.json()
        assert mel["ok"] is True
        assert int(mel["notes_count"]) >= 5
        assert "M1006" in mel["gcode"]

        # 10. Printer Binding CRUD (POST /api/printers, PATCH /api/printers/{id}) + Settings Quiet Hours / PEI / Close-to-Tray
        r_pr_add = client.post(
            "/api/printers",
            json={
                "driver_type": "bambu",
                "name": "Bambu P1S Workshop",
                "model": "P1S",
                "serial_number": "01P00A444555666",
                "ip_address": "192.168.1.77",
                "access_code": "87654321",
                "ams_type": "ams_std",
                "ams_count": 1,
                "set_active": True,
            },
        )
        assert r_pr_add.status_code == 200, r_pr_add.text
        pr_created = r_pr_add.json()
        new_pid = int(pr_created["id"])
        r_pr_patch = client.patch(
            f"/api/printers/{new_pid}",
            json={"name": "Bambu P1S Main", "ams_count": 2},
        )
        assert r_pr_patch.status_code == 200, r_pr_patch.text
        pr_list = client.get("/api/dashboard").json()["printers_list"]
        assert any(int(p["id"]) == new_pid and p["name"] == "Bambu P1S Main" for p in pr_list)

        # Settings: Quiet Hours, PEI Wash Interval + Reset, Close-to-Tray, Auto-Backup
        r_set = client.patch(
            "/api/settings",
            json={
                "quiet_hours_enabled": True,
                "quiet_hours_start": "22:30",
                "quiet_hours_end": "06:45",
                "pei_wash_interval_prints": 15,
                "prints_since_pei_wash": 0,
                "close_to_tray": True,
                "backup_auto_enabled": True,
            },
        )
        assert r_set.status_code == 200, r_set.text
        dash_after = client.get("/api/dashboard").json()
        assert dash_after["settings"]["quiet_hours_enabled"] is True
        assert dash_after["settings"]["quiet_hours_start"] == "22:30"
        assert int(dash_after["settings"]["pei_wash_interval_prints"]) == 15
        assert int(dash_after["settings"]["prints_since_pei_wash"]) == 0

        # 11. Analytics includes waste & daily_14d structures
        r_an = client.get("/api/analytics")
        assert r_an.status_code == 200, r_an.text
        an_data = r_an.json()
        assert "waste" in an_data and "failed_scrap_grams" in an_data["waste"]
        assert "daily_14d" in an_data and isinstance(an_data["daily_14d"], list)
        assert "by_material" in an_data

        # 12. WebSocket /ws sends valid state frame matching frontend listener
        with client.websocket_connect("/ws") as ws:
            frame = ws.receive_json()
            assert frame.get("type") == "state"
            assert isinstance(frame.get("printer"), dict)

        # 13. Raspberry Pi / Headless System Info endpoint
        r_sys = client.get("/api/system/info")
        assert r_sys.status_code == 200, r_sys.text
        sys_info = r_sys.json()
        assert sys_info["app"] == "SpoolPilot"
        assert sys_info["database"]["quick_check"] == "ok"
        assert int(sys_info["database"]["counts"]["printers"]) >= 1

        # 14. Step-by-Step Connection Diagnostic endpoint
        r_diag = client.post("/api/diagnostics/connection", json={})
        assert r_diag.status_code == 200, r_diag.text
        diag = r_diag.json()
        step_ids = [s["id"] for s in diag["steps"]]
        assert "printer_config" in step_ids
        assert "cloud_auth" in step_ids
        assert "hub_live" in step_ids

        # 15. Sanitized Support Package (.zip) redacts secrets (bambu_cloud_token & access_code)
        from backend.db import get_db, set_setting

        async def _seed_secret():
            c = await get_db()
            try:
                await set_setting(c, "bambu_cloud_token", "SUPER_SECRET_JWT_TOKEN_VALUE_999")
                await c.commit()
            finally:
                await c.close()

        asyncio.run(_seed_secret())

        r_zip = client.get("/api/debug/support-package")
        assert r_zip.status_code == 200, r_zip.text
        assert "application/zip" in r_zip.headers.get("content-type", "")
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = set(zf.namelist())
            assert {
                "system_info.json",
                "connection_diagnostic.json",
                "settings_redacted.json",
                "printers_redacted.json",
                "debug_logs.txt",
            }.issubset(names)
            for member in names:
                content = zf.read(member).decode("utf-8", errors="ignore")
                assert "SUPER_SECRET_JWT_TOKEN_VALUE_999" not in content, f"Secret leaked in {member}!"
                assert "87654321" not in content, f"Printer access code leaked in {member}!"


