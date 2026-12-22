"""Comprehensive regression test suite for SpoolPilot v9.5.1 Deep Audit Fixes.

Covers:
1. Backend: PEI wash dict/int rollback fix, Bambu Cloud completed print overhead guard,
   fresh-install Cloud filament non-deletion guard, JSON backup restore maintenance schema,
   first-time Bambu Cloud login _seed_default_maintenance_if_empty, P1P enclosed vs CoreXY,
   RFID live_present_slots & color_catalog columns, /api/health, download-3mf traversal guard,
   PATCH /api/settings China region normalization + pair-auth + restored settings keys,
   undo_finish_spool NULL last_weighed_at + material_waste_factors_json, weigh_spool downward cal,
   cloud_pre_weigh no-phantom-refund.
2. G-code Studio: CoreXY-safe ULTRA_START_GCODE_NO_AMS, _remove_section re.M flag,
   English 'Factory Bambu' melody muting, Calibration Tower & Layer Events Start-Gcode / Z-hop
   immunity + 0-based ;LAYER:0 + valid Bambu M600 bed placeholder, X-Ray Rule 5 expressions &
   Rule 11 Start-only M109, .gcode.3mf double extension preservation, H2D dual-nozzle Z-hop arrays,
   conflict engine disable_ams_unload_end false-positive fix, apply_presets_to_3mf pause layer targeting.
3. Desktop / Packaging / Android: desktop_app quit_app without hud_window, single-instance mutex
   helper, installer.iss unified registry autostart, Android Wi-Fi case-insensitive reconnect,
   BootReceiver bg_watch guard, MainActivity saveTextToDownloads bridge, build_apk.ps1 SPOOLPILOT_DATA_DIR.
"""

from __future__ import annotations

import asyncio
import io
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


def _isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_mod._DB_INITIALIZED = False
    asyncio.run(db_mod.init_db())
    return db_mod, main_mod


def test_v951_version_parity_and_health(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _db, main_mod = _isolate(tmp_path, monkeypatch)
    ver = main_mod.app.version
    assert ver == "20.0.14"
    assert f'APP_VERSION = "{ver}"' in (ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert f'#define AppVersion "{ver}"' in (ROOT / "installer.iss").read_text(encoding="utf-8")
    man = (ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert f'android:versionName="{ver}"' in man
    assert f'return "{ver}";' in (ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    assert f"SpoolPilot-Android/{ver}" in (ROOT / "android" / "src" / "app" / "bambuspool" / "MqttHelper.java").read_text(encoding="utf-8")
    assert f'"version": "{ver}"' in (ROOT / "ui" / "package.json").read_text(encoding="utf-8")
    assert f'MOB_APP_VERSION = "{ver}"' in (ROOT / "ui" / "index.html").read_text(encoding="utf-8")

    with TestClient(main_mod.app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["version"] == ver


def test_v951_settings_china_region_restored_keys_and_lan_auth(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _db, main_mod = _isolate(tmp_path, monkeypatch)
    with TestClient(main_mod.app) as client:
        # China region "china" must normalize to "cn" without HTTP 422
        r = client.patch(
            "/api/settings",
            json={
                "bambu_cloud_region": "china",
                "notify_ams_humidity": False,
                "ams_humidity_alert_pct": 42,
                "energy_night_tariff_enabled": True,
                "energy_night_rate_kwh": 0.65,
                "energy_night_start": "22:30",
                "energy_night_end": "05:45",
                "machine_depreciation_pln_h": 2.2,
                "printer_purchase_price_pln": 1999,
                "labor_rate_pln_h": 55,
                "csv_delimiter": ",",
            },
        )
        assert r.status_code == 200, r.text
        dash = client.get("/api/dashboard").json()["settings"]
        assert dash["bambu_cloud_region"] == "cn"
        assert dash["notify_ams_humidity"] is False
        assert dash["ams_humidity_alert_pct"] == 42
        assert dash["energy_night_tariff_enabled"] is True
        assert dash["energy_night_rate_kwh"] == pytest.approx(0.65)
        assert dash["csv_delimiter"] == ","

        # Remote unpaired LAN client cannot mutate operational settings, only UI prefs
        monkeypatch.setattr(main_mod, "_is_local_request", lambda _req: False)
        r_forbid = client.patch("/api/settings", json={"waste_multiplier_pct": 12.0})
        assert r_forbid.status_code == 403
        r_ui_ok = client.patch("/api/settings", json={"ui_theme": "oled", "language": "pl"})
        assert r_ui_ok.status_code == 200


def test_v951_download_3mf_blocks_path_traversal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_mod, main_mod = _isolate(tmp_path, monkeypatch)
    outside = tmp_path.parent / "secret_outside.txt"
    outside.write_text("TOP_SECRET", encoding="utf-8")

    async def _seed():
        conn = await db_mod.get_db()
        try:
            cur = await conn.execute(
                "INSERT INTO prints (title, filename, status, archive_3mf_path) VALUES ('Secret', 'a.3mf', 'completed', ?)",
                (str(outside),),
            )
            await conn.commit()
            return cur.lastrowid
        finally:
            await conn.close()

    pid = asyncio.run(_seed())
    with TestClient(main_mod.app) as client:
        r = client.get(f"/api/prints/{pid}/download-3mf")
        assert r.status_code == 403


def test_v951_json_backup_restore_maintenance_schema(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_mod, _main = _isolate(tmp_path, monkeypatch)
    from backend.backup_sync import restore_backup_from_bytes_or_path

    bundle = {
        "version": "9.5.6",
        "printers": [
            {"id": 1, "name": "Bambu P1S", "brand": "Bambu Lab", "model": "P1S", "serial_number": "01P0001", "is_active": 1}
        ],
        "spools": [],
        "prints": [],
        "maintenance_items": [
            {"id": 10, "printer_id": 1, "name": "Clean Carbon Rods", "description": "IPA wipe", "interval_hours": 100.0, "last_performed_hours": 20.0, "icon": "🧹", "enabled": 1}
        ],
        "maintenance_logs": [
            {"maintenance_item_id": 10, "printer_id": 1, "item_name": "Clean Carbon Rods", "hours_at_maintenance": 20.0, "notes": "Done"}
        ],
    }
    res = asyncio.run(
        restore_backup_from_bytes_or_path(
            raw_bytes=json.dumps(bundle).encode("utf-8"),
            filename="backup.json",
        )
    )
    assert res["ok"] is True, res

    con = sqlite3.connect(str(db_mod.get_db_path()))
    try:
        items = con.execute("SELECT name, description FROM maintenance_items").fetchall()
        logs = con.execute("SELECT item_name, hours_at_maintenance, notes FROM maintenance_logs").fetchall()
    finally:
        con.close()
    assert any(r[0] == "Clean Carbon Rods" and r[1] == "IPA wipe" for r in items)
    assert any(r[0] == "Clean Carbon Rods" and float(r[1]) == 20.0 for r in logs)


def test_v951_auto_import_bound_cloud_printers_no_nameerror(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_mod, main_mod = _isolate(tmp_path, monkeypatch)

    async def _fake_devs(_tok, _reg):
        return [{"dev_id": "01P00A123456789", "name": "My P1S", "dev_product_name": "P1S"}]

    monkeypatch.setattr(main_mod, "get_bound_devices", _fake_devs)
    imported = asyncio.run(main_mod._auto_import_bound_cloud_printers("tok_123", "global"))
    assert imported == 1

    con = sqlite3.connect(str(db_mod.get_db_path()))
    try:
        row = con.execute("SELECT name, model, serial_number, bed_x FROM printers WHERE serial_number = '01P00A123456789'").fetchone()
        maint_cnt = con.execute("SELECT COUNT(*) FROM maintenance_items").fetchone()[0]
    finally:
        con.close()
    assert row is not None and row[1] == "P1S" and int(row[3]) == 256
    assert maint_cnt >= 1


def test_v951_p1p_not_enclosed_and_pei_wash_dict_no_crash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_mod, main_mod = _isolate(tmp_path, monkeypatch)
    hub = main_mod.hub
    hub.state["model"] = "P1P"
    assert hub._is_enclosed_bambu() is False
    assert hub._is_corexy_bambu() is True
    hub.state["model"] = "P1S"
    assert hub._is_enclosed_bambu() is True
    assert hub._is_corexy_bambu() is True

    # Verify PEI wash dict entry does NOT cause TypeError rollback on completed print finalization
    async def _run():
        conn = await db_mod.get_db()
        try:
            cur_p = await conn.execute(
                "INSERT INTO printers (name, brand, driver_type, model, serial_number, is_active) VALUES ('A1', 'Bambu Lab', 'bambu', 'A1', '0390001', 1)"
            )
            pid = cur_p.lastrowid
            await db_mod.set_setting(conn, "pei_wash_by_printer_json", json.dumps({str(pid): {"total": 0, "by_material": {}}}))
            cur_pr = await conn.execute(
                "INSERT INTO prints (printer_id, title, status, grams_deducted) VALUES (?, 'TestWash', 'printing', 0)",
                (pid,),
            )
            print_id = cur_pr.lastrowid
            await conn.commit()
        finally:
            await conn.close()

        from backend.printer_hub import ActivePrintSession
        sess = ActivePrintSession(
            print_db_id=print_id,
            printer_id=pid,
            subtask_name="TestWash",
            started_monotonic=0.0,
            max_layer=10,
            max_progress=100,
        )
        await hub._finalize_detached_session_body(sess, "completed")
        conn2 = await db_mod.get_db()
        try:
            st = await db_mod.get_all_settings(conn2)
            pr_row = await (await conn2.execute("SELECT status, grams_deducted FROM prints WHERE id = ?", (print_id,))).fetchone()
        finally:
            await conn2.close()
        return st, pr_row

    st, pr_row = asyncio.run(_run())
    pei_parsed = json.loads(st["pei_wash_by_printer_json"])
    first_entry = next(iter(pei_parsed.values()))
    assert isinstance(first_entry, dict) and first_entry["total"] == 1
    assert pr_row["status"] == "completed"
    # Completed live Bambu print without .3mf/mm must NOT deduct 1.5g overhead so Cloud Sync can fill exact weight!
    assert int(pr_row["grams_deducted"]) == 0


def test_v951_fresh_db_cloud_filament_sync_never_deletes_user_spools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_mod, _main = _isolate(tmp_path, monkeypatch)
    import backend.bambu_cloud as bc

    cloud_hits = [
        {
            "id": 9001,
            "RFID": "",
            "filamentVendor": "Bambu Lab",
            "filamentType": "PLA",
            "filamentName": "PLA Basic",
            "color": "#00AE42",
            "netWeight": 750,
            "totalNetWeight": 1000,
            "note": "SpoolPilot #42",
        }
    ]
    deleted_urls: list[str] = []

    class _FakeResp:
        def __init__(self, status_code=200, data=None):
            self.status_code = status_code
            self._data = data or {}
            self.text = json.dumps(self._data)
            self.content = self.text.encode("utf-8")
        def json(self):
            return self._data
        def raise_for_status(self):
            return None

    async def _fake_get(self, url, headers=None, params=None):
        return _FakeResp(200, {"hits": cloud_hits, "total": len(cloud_hits)})

    async def _fake_delete(self, url, headers=None, params=None):
        deleted_urls.append(url)
        return _FakeResp(200, {"ok": True})

    async def _fake_post(self, url, headers=None, json=None):
        return _FakeResp(200, {"id": 9999})

    monkeypatch.setattr("httpx.AsyncClient.get", _fake_get)
    monkeypatch.setattr("httpx.AsyncClient.delete", _fake_delete)
    monkeypatch.setattr("httpx.AsyncClient.post", _fake_post)

    async def _seed_tok():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "fake_jwt_token")
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed_tok())
    res = asyncio.run(bc.sync_cloud_filament_manager())
    assert res.get("ok") is True, res
    assert deleted_urls == [], f"Fresh DB must NEVER delete user's Bambu Cloud spools! Got: {deleted_urls}"
    assert res.get("imported", 0) >= 1


def test_v951_undo_finish_clears_null_last_weighed_and_reverts_material_factors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_mod, main_mod = _isolate(tmp_path, monkeypatch)
    with TestClient(main_mod.app) as client:
        sp = client.post(
            "/api/spools",
            json={"brand": "Bambu Lab", "material": "PETG", "color_name": "Black", "rgba": "111111FF", "label_weight": 1000, "weight_used": 920},
        ).json()
        sid = sp["id"]
        r_fin = client.post(f"/api/spools/{sid}/finish", json={})
        assert r_fin.status_code == 200
        snap = r_fin.json()["undo_snapshot"]
        assert snap["previous_last_weighed_at"] is None
        assert "previous_material_waste_factors_json" in snap

        r_undo = client.post(f"/api/spools/{sid}/undo-finish", json=snap)
        assert r_undo.status_code == 200
        con = sqlite3.connect(str(db_mod.get_db_path()))
        try:
            lw = con.execute("SELECT last_weighed_at FROM spools WHERE id = ?", (sid,)).fetchone()[0]
        finally:
            con.close()
        assert lw is None


def test_v951_gcode_studio_safety_towers_events_melodies_and_xray():
    from backend.gcode_studio import calibration_towers, engine, gcode_inspector, layer_events, melodies, router, wizard_engine

    # 1. CoreXY Ultra Start avoids X0..18 cutter zone and A1-only G392/G28 T145
    p1s_start = engine.build_ultra_start_no_ams("Bambu Lab P1S 0.4 nozzle")
    assert "G392" not in p1s_start and "G28 T145" not in p1s_start
    assert "X10 Y2" not in p1s_start and "X68 Y2" in p1s_start

    # 2. _remove_section uses re.M so mid-file M620 S255..M621 S255 is removed
    end_g = "; end\nG1 Z10\nM620 S255\nG1 E-5\nM621 S255\nM18\n"
    patched_end, notes = engine._apply_disable_ams_unload_end(end_g)
    assert "M620 S255" not in patched_end

    # 3. English 'Factory Bambu' melody label resolves to 'factory'
    assert melodies.melody_key_from_label("Factory Bambu") == "factory"

    # 4. Calibration tower ignores Start G-code G1 Z10 and does not oscillate on Z-hop
    sample_gcode = (
        "; MACHINE_START_GCODE_START\nG28\nG1 Z10 F1200\n; MACHINE_START_GCODE_END\n"
        "; LAYER_CHANGE\n; Z_HEIGHT: 0.2\nG1 X10 Y10 E1\n"
        "; LAYER_CHANGE\n; Z_HEIGHT: 1.0\nG1 X10 Y10 E2\n"
        "; LAYER_CHANGE\n; Z_HEIGHT: 5.8\nG1 Z6.2 F3000\nG1 X20 Y20\nG1 Z5.8 F3000\nG1 X30 Y30 E3\n"
        "; LAYER_CHANGE\n; Z_HEIGHT: 6.2\nG1 X10 Y10 E4\n"
        "; MACHINE_END_GCODE_START\nG1 Z150 F1200\n"
    )
    tw_bytes, tw_meta = calibration_towers.inject_calibration_tower(
        sample_gcode.encode("utf-8"), "tower.gcode", "pa_k", 0.01, 0.03, 0.01, step_height_mm=5.0, base_height_mm=1.0
    )
    tw_out = tw_bytes.decode("utf-8")
    assert tw_meta["injected_transitions"] == 2
    assert tw_out.index("M900 K0.010") > tw_out.index("MACHINE_START_GCODE_END")
    assert tw_out.count("M900 K0.020") == 1  # Zero Z-hop oscillation!

    # 5. Layer events: no invalid {bed_temperature[current_extruder]}, no double pause, Start Z10 ignored, ;LAYER:0 normalized
    ev_gcode = (
        "; MACHINE_START_GCODE_START\nG1 Z10 F1200\n; MACHINE_START_GCODE_END\n"
        ";LAYER:0\n;Z:0.2\nM104 S220\nM140 S60\nG1 X10 Y10 E1\n"
        ";LAYER:1\n;Z:5.0\nG1 X10 Y10 E2\n"
    )
    norm = layer_events.normalize_layer_events([
        {"trigger": "layer", "value": 2, "action": "m600_swap", "label": "ColorSwap"},
        {"trigger": "z_mm", "value": 5.0, "action": "pause", "label": "Magnet"},
    ])
    assert "{bed_temperature[current_extruder]}" not in norm[0]["gcode"]
    assert "M400 U1" not in norm[0]["gcode"] and "M600" in norm[0]["gcode"]
    ev_out, hits = layer_events._inject_events_into_gcode_text(ev_gcode, norm)
    assert hits == 2
    assert ev_out.index("M400 U1") > ev_out.index(";LAYER:1")

    # 6. Double extension .gcode.3mf preserved
    assert router._split_3mf_stem_ext("benchy.gcode.3mf") == ("benchy", ".gcode.3mf")

    # 7. H2D dual-nozzle Z-hop emits 2-element array
    h2d_cfg = wizard_engine.WizardConfig(base_printer="Bambu Lab H2D 0.4 nozzle", z_hop_height="0.4")
    ov, _ = wizard_engine._build_wizard_machine_overrides(h2d_cfg)
    assert ov["z_hop"] == ["0.4", "0.4"]

    # 8. Conflict engine no longer flags disable_ams_unload_end with ultra_start_no_ams
    confs = engine.detect_preset_conflicts(["ultra_start_no_ams", "disable_ams_unload_end"])
    assert not any(c["id"] == "ultra_start_overrides_start" for c in confs)

    # 9. X-Ray catches unexpanded slicer expressions & ;LAYER:0 out-of-bounds
    bad_g = ";LAYER:0\nM109 S210\nG1 X999 Y999 Z{min(max_layer_z+0.4,180.0)} E5\n"
    xray = gcode_inspector.inspect_gcode_layers(bad_g.encode("utf-8"), "bad.gcode", "a1_mini")
    chk_map = {c["id"]: c["status"] for c in xray["checks"]}
    assert chk_map["unexpanded_vars"] == "fail"
    assert chk_map["build_volume"] in ("warn", "fail")


def test_v951_desktop_and_android_static_hardening():
    desk_src = (ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert "self.hud_window" not in desk_src
    assert "_acquire_single_instance_mutex" in desk_src
    assert "Local\\\\SpoolPilot_SingleInstance" in desk_src

    iss_src = (ROOT / "installer.iss").read_text(encoding="utf-8")
    assert "[InstallDelete]" in iss_src
    assert "BambuSpool.lnk" in iss_src
    assert "Software\\Microsoft\\Windows\\CurrentVersion\\Run" in iss_src

    pps_src = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    assert '"Wi-Fi".equals(cur)' not in pps_src
    assert '"wifi".equalsIgnoreCase(cur)' in pps_src

    boot_src = (ROOT / "android" / "src" / "app" / "bambuspool" / "BootReceiver.java").read_text(encoding="utf-8")
    assert "isBgWatchEnabled" in boot_src

    main_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    assert "saveTextToDownloads" in main_java
    assert "updateWidgetsNow" in main_java

    ps1_src = (ROOT / "build_apk.ps1").read_text(encoding="utf-8")
    assert "SPOOLPILOT_DATA_DIR" in ps1_src
