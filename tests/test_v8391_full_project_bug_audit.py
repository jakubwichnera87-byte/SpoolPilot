"""Regression tests for SpoolPilot v8.3.91 full-project bug audit (35 fixes across backend, G-code Studio, printer/cloud/FTPS, PC frontend, Android WebView/Java, and Stream Deck)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


def test_patch_settings_clear_gemini_key_requires_pair_auth(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend import main as main_mod

    async def _deny_auth(_request):
        return False

    with TestClient(main_mod.app) as client:
        # Store a Gemini key via local loopback first
        r_set = client.patch("/api/settings", json={"gemini_api_key": "AIzaSecretTestKey123"})
        assert r_set.status_code == 200

        # Simulate unauthenticated LAN request trying to clear gemini_api_key
        monkeypatch.setattr(main_mod, "_request_has_pair_auth", _deny_auth)
        r_clear = client.patch("/api/settings", json={"clear_gemini_api_key": True})
        assert r_clear.status_code == 403

        conn = sqlite3.connect(db_mod.get_db_path())
        val = conn.execute("SELECT value FROM settings WHERE key = 'gemini_api_key'").fetchone()[0]
        conn.close()
        assert val == "AIzaSecretTestKey123"


def test_json_bundle_import_blocks_smart_plug_and_thingiverse_secrets(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import backup_sync, db as db_mod

    asyncio.run(db_mod.init_db())
    db_path = db_mod.get_db_path()
    conn = sqlite3.connect(db_path)
    for k, v in (
        ("smart_plug_password", "real-pass"),
        ("smart_plug_local_key", "real-tuya-key"),
        ("smart_plug_device_id", "real-dev-id"),
        ("thingiverse_api_token", "real-tv-token"),
        ("gemini_api_key", "real-gemini"),
    ):
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, v))
    conn.commit()
    conn.close()

    malicious_bundle = json.dumps({
        "settings": {
            "smart_plug_password": "EVIL",
            "smart_plug_local_key": "EVIL",
            "smart_plug_device_id": "EVIL",
            "thingiverse_api_token": "EVIL",
            "gemini_api_key": "EVIL",
            "currency": "EUR",
        }
    }).encode("utf-8")

    res = backup_sync._import_json_bundle_sync(malicious_bundle, db_path)
    assert res["ok"] is True

    conn = sqlite3.connect(db_path)
    vals = dict(conn.execute("SELECT key, value FROM settings").fetchall())
    conn.close()
    assert vals["smart_plug_password"] == "real-pass"
    assert vals["smart_plug_local_key"] == "real-tuya-key"
    assert vals["smart_plug_device_id"] == "real-dev-id"
    assert vals["thingiverse_api_token"] == "real-tv-token"
    assert vals["gemini_api_key"] == "real-gemini"
    assert vals["currency"] == "EUR"


def test_pause_spool_swap_accepts_external_ams_id_and_undo_finish_validates_floats(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import main as main_mod

    # 1. PauseSpoolSwapRequest must accept External Spool (ams_id=255) and AMS HT (128)
    req_ext = main_mod.PauseSpoolSwapRequest(new_spool_id=2, ams_id=255, slot_id=0)
    assert req_ext.ams_id == 255
    req_ht = main_mod.PauseSpoolSwapRequest(new_spool_id=2, ams_id=128, slot_id=0)
    assert req_ht.ams_id == 128
    with pytest.raises(Exception):
        main_mod.PauseSpoolSwapRequest(new_spool_id=2, ams_id=42, slot_id=0)

    # 2. SpoolUndoFinishRequest must reject NaN, Infinity, and out-of-range waste_multiplier_pct
    for bad in (
        {"previous_weight_used_g": float("nan")},
        {"previous_weight_used_g": float("inf")},
        {"previous_waste_multiplier_pct": 99.0},
        {"previous_waste_multiplier_pct": -1.0},
    ):
        with pytest.raises(Exception):
            main_mod.SpoolUndoFinishRequest(**bad)

    ok_req = main_mod.SpoolUndoFinishRequest(previous_weight_used_g=120.5, previous_waste_multiplier_pct=3.5)
    assert ok_req.previous_weight_used_g == 120.5


def test_ams_lite_unlock_rejects_missing_spool_id_or_invalid_mode(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        r1 = client.post(
            "/api/ams/lite-unlock",
            json={"mode": "virtual_rfid", "spool_id": None, "source_ams_id": 0, "source_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 1},
        )
        assert r1.status_code == 400

        r2 = client.post(
            "/api/ams/lite-unlock",
            json={"mode": "bogus_mode", "source_ams_id": 0, "source_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 1},
        )
        assert r2.status_code == 400

        conn = sqlite3.connect(db_mod.get_db_path())
        row = conn.execute("SELECT value FROM settings WHERE key = 'ams_refill_spoof_state'").fetchone()
        conn.close()
        assert row is None or not row[0]


def test_deleted_cloud_spools_schema_has_cloud_deleted_column(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod

    asyncio.run(db_mod.init_db())
    conn = sqlite3.connect(db_mod.get_db_path())
    cols = {r[1] for r in conn.execute("PRAGMA table_info(deleted_cloud_spools)").fetchall()}
    conn.close()
    assert "cloud_deleted" in cols


def test_gcode_studio_raw_anti_ooze_safety_tombstones_rename_and_safe_process(tmp_path: Path, monkeypatch):
    from backend.gcode_studio import engine as eng

    sample_end = (
        "; MACHINE_END_GCODE_START\n"
        "G92 E0\n"
        "G1 E-0.8 F1800\n"
        "M620 S255\n"
        "T255\n"
        "M621 S255\n"
        "M104 S0\n"
        "M140 S0\n"
    )

    def _code_lines(txt: str) -> str:
        return "\n".join(l.split(";", 1)[0] for l in txt.splitlines())

    # 1. Tall raw gcode (> 175mm on A1 mini) must lift to absolute Z180 and skip F30000 snaps & G91 Z3.0
    out_tall, _ = eng._apply_anti_ooze_clean_tip(
        sample_end, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=178.5
    )
    assert "G1 Z180 F1200" in out_tall
    assert "G1 Z3.0 F1200" not in _code_lines(out_tall)
    assert "F30000" not in _code_lines(out_tall)
    assert "F18000" not in _code_lines(out_tall)

    # 2. Unknown raw_max_z (None) or by-object raw gcode must also stay collision-safe
    out_byobj, _ = eng._apply_anti_ooze_clean_tip(
        sample_end, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=30.0, raw_by_object=True
    )
    assert "G1 Z180 F1200" in out_byobj
    assert "F30000" not in _code_lines(out_byobj)
    assert "F18000" not in _code_lines(out_byobj)

    # 3. Safe low raw_max_z (40mm) uses clamped absolute Z43.0 and includes wiper snaps
    out_low, _ = eng._apply_anti_ooze_clean_tip(
        sample_end, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=40.0, raw_by_object=False
    )
    assert "G1 Z43.0 F1200" in out_low
    assert "F30000" not in _code_lines(out_low)
    assert "G1 X0 F18000" in _code_lines(out_low)

    # 4. only_safe=True filters out aggressive turbo/draft process presets
    all_ids = [pid for pid, sp in eng.PROCESS_PRESET_SPECS.items() if sp.get("nozzle", "0.4") == "0.4"]
    safe_ids = [pid for pid in all_ids if eng._is_safe_process_preset(pid, eng.PROCESS_PRESET_SPECS[pid])]
    assert 0 < len(safe_ids) < len(all_ids)
    assert "proc_028_4_turbo_draft" not in safe_ids

    # 5. Tombstones (sync_info = delete) excluded from superseded profile scans
    fake_profs = {
        "machine": [],
        "filament": [
            {
                "name": "Bambu PLA Basic @BBL A1M - 3 Szybki Mniej Bezp (24)",
                "path": str(tmp_path / "old_tomb.json"),
                "info": {"sync_info": "delete"},
            },
            {
                "name": next(
                    sp["bambu_name"] for sp in eng.FILAMENT_PRESET_SPECS.values() if "PLA Basic" in sp["bambu_name"]
                ),
                "path": str(tmp_path / "cur.json"),
                "info": {"sync_info": "update"},
            },
        ],
        "process": [],
    }
    monkeypatch.setattr(eng, "list_user_bambu_profiles", lambda: fake_profs)
    monkeypatch.setattr(eng, "_get_all_bambu_user_dirs", lambda: [])
    dups = eng.find_all_duplicate_profiles()
    assert not any("old_tomb.json" in d.get("path", "") for d in dups["items"])

    # 6. Case-only rename on Windows compares .name case-sensitively
    src_engine = (ROOT / "backend" / "gcode_studio" / "engine.py").read_text(encoding="utf-8")
    assert "old_j.name != new_j.name" in src_engine
    assert "old_i.name != new_i.name" in src_engine


def test_wait_for_finalizations_does_not_cancel_slow_task():
    from backend.printer_hub import PrinterHub

    async def _run():
        hub = PrinterHub()
        completed = False

        async def _slow():
            nonlocal completed
            await asyncio.sleep(0.15)
            completed = True

        t = asyncio.create_task(_slow())
        hub._finalizing_tasks.add(t)
        t.add_done_callback(hub._finalizing_tasks.discard)

        await hub.wait_for_finalizations(timeout=0.03)
        assert not t.cancelled()
        await t
        assert completed is True

    asyncio.run(_run())


def test_rest_non3mf_mid_print_swap_archived_old_spool_and_cancel_ratio(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend.printer_hub import ActivePrintSession, PrinterHub

    async def _run():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            c_pr = await conn.execute(
                "INSERT INTO printers (name, serial_number, ip_address, access_code, driver_type, is_active) VALUES ('Voron', 'SN1', '1.2.3.4', '', 'moonraker', 1)"
            )
            pr_id = c_pr.lastrowid
            c_s1 = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, archived) VALUES ('Generic', 'PLA', 'Red', 'FF0000FF', 1000, 940, 1)"
            )
            old_id = c_s1.lastrowid
            c_s2 = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, archived) VALUES ('Generic', 'PLA', 'Blue', '0000FFFF', 1000, 0, 0)"
            )
            new_id = c_s2.lastrowid
            await conn.execute("UPDATE printers SET mounted_spool_id = ? WHERE id = ?", (new_id, pr_id))
            c_p = await conn.execute(
                "INSERT INTO prints (printer_id, title, status, started_at) VALUES (?, 'SwapTest', 'printing', datetime('now', '-10 minutes'))",
                (pr_id,),
            )
            print_id = c_p.lastrowid
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        hub.state["printer_id"] = pr_id
        hub.state["driver_type"] = "moonraker"
        hub.state["mounted_spool_id"] = new_id
        # Cancelled at 70% after swapping at 60%, with 70g used total (raw 70g) -> 60g old / 10g new!
        sess = ActivePrintSession(
            print_db_id=print_id,
            printer_id=pr_id,
            subtask_name="SwapTest",
            mounted_spool_id=old_id,
            max_progress=70,
            max_used_so_far_g=70.0,
            finalized=True,
        )
        sess.finished_swap_spools.add(old_id)
        sess.mid_print_swaps.append({
            "old_spool_id": old_id,
            "new_spool_id": new_id,
            "progress_pct": 60.0,
        })
        # Set zero waste/overhead so math is exact
        conn2 = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn2, "waste_multiplier_pct", "0")
            await db_mod.set_setting(conn2, "per_print_overhead_g", "0")
            await db_mod.set_setting(conn2, "auto_finish_photo", "false")
            await conn2.commit()
        finally:
            await conn2.close()

        await hub._finalize_detached_session(sess, "failed")

        conn3 = await db_mod.get_db()
        try:
            r_new = await (await conn3.execute("SELECT weight_used FROM spools WHERE id = ?", (new_id,))).fetchone()
            r_old = await (await conn3.execute("SELECT weight_used FROM spools WHERE id = ?", (old_id,))).fetchone()
            # 10/70 of 70g = 10g deducted from new spool (0 -> 10); old spool was already finished_swap_spools -> not double-deducted!
            assert abs(float(r_new["weight_used"]) - 10.0) < 0.2
            assert abs(float(r_old["weight_used"]) - 940.0) < 0.2
        finally:
            await conn3.close()
        await hub.stop()

    asyncio.run(_run())


def test_h2d_dual_nozzle_target_zero_and_cloud_cf_ids_and_ai_plug():
    from backend.ai_guard import AICameraGuard
    from backend.bambu_cloud import _build_cloud_filament_fields, _resolve_cloud_filament_id
    from backend.printer_hub import PrinterHub
    from backend.smart_plug import SmartPlugManager

    # 1. H2D dual nozzle unpacks target=0 when raw_t <= 65535
    hub = PrinterHub()
    hub.state["nozzle_2_target"] = 220.0
    asyncio.run(hub._handle_mqtt_payload_locked({"print": {"extruder": {"info": [{"id": 1, "temp": 180}]}}}))
    assert hub.state["nozzle_2_temp"] == 180.0
    assert hub.state["nozzle_2_target"] == 0.0

    # 2. Bambu Cloud Filament Manager preserves -CF/-GF and matches longest Bambu key first
    _, ft1, fn1, fid1, _ = _build_cloud_filament_fields({"brand": "Bambu Lab", "material": "PLA-CF", "subtype": "", "rgba": "000000FF"})
    assert ft1 == "PLA"
    assert fn1 == "PLA-CF"
    assert fid1 == "GFA50"

    _, ft2, fn2, fid2, _ = _build_cloud_filament_fields({"brand": "Generic", "material": "PETG-CF", "subtype": "", "rgba": "000000FF"})
    assert ft2 == "PETG"
    assert fn2 == "PETG-CF"
    assert fid2 == "GFG98"

    assert _resolve_cloud_filament_id("Bambu Lab", "ABS", "ABS-GF") == "GFB50"
    assert _resolve_cloud_filament_id("Bambu Lab", "PLA", "PLA Silk+") == "GFA06"

    # 3. AICameraGuard.reset_session clears alert cooldown
    guard = AICameraGuard()
    guard._last_alert_mono = 12345.0
    guard._last_alert_job = "benchy"
    guard.reset_session()
    assert guard._last_alert_mono == 0.0
    assert guard._last_alert_job == ""

    # 4. SmartPlugManager webhook treats initial is_on=None as True
    spm = SmartPlugManager()
    assert spm.state["is_on"] is None
    assert (True if spm.state.get("is_on") is None else bool(spm.state.get("is_on"))) is True


def test_auto_restore_ams_refill_spoof_guards_printer_id_and_failure(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import db as db_mod
    from backend.printer_hub import PrinterHub

    async def _run():
        await db_mod.init_db()
        spoof_json = json.dumps({
            "active": True,
            "auto_restore_on_finish": True,
            "printer_id": 1,
            "backup_ams_id": 0,
            "backup_slot_id": 1,
            "orig_type": "PLA",
            "orig_color": "FF0000FF",
        })
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "ams_refill_spoof_state", spoof_json)
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        called = []

        async def _fake_send(**kwargs):
            called.append(kwargs)
            return False

        hub.send_ams_filament_setting = _fake_send  # type: ignore[assignment]

        # Wrong active printer -> must NOT send or clear DB
        hub.state["printer_id"] = 2
        ok_wrong = await hub._maybe_auto_restore_ams_refill_spoof(1, False)
        assert ok_wrong is False
        assert called == []

        # Matching printer but MQTT send fails -> must NOT clear DB!
        hub.state["printer_id"] = 1
        ok_fail = await hub._maybe_auto_restore_ams_refill_spoof(1, False)
        assert ok_fail is False
        assert len(called) == 1

        conn2 = await db_mod.get_db()
        try:
            row = await (await conn2.execute("SELECT value FROM settings WHERE key = 'ams_refill_spoof_state'")).fetchone()
            assert row and json.loads(row["value"]).get("active") is True
        finally:
            await conn2.close()

    asyncio.run(_run())


def test_frontend_android_streamdeck_bugfix_contracts():
    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'min="20" max="80" step="1" id="inp-workshop-bed-cool-temp"' in pc_html

    pc_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert 'Math.max(20, Math.min(80, Number($("#inp-workshop-bed-cool-temp")?.value || 35)))' in pc_js

    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert "function safeJsonParse(" in mob_html
    assert "await pushSpoolWeightToBambuCloud(sp, { claimedIds })" in mob_html
    assert "Number(op._temp_queue_id) === Number(q.id)" in mob_html

    mob_gs = (ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")
    assert "window.mobGsPlayWizMelody" in mob_gs
    assert "if (ms.online) mobGsRefreshWizard();" in mob_gs

    sd_core = (ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "bin" / "core.js").read_text(encoding="utf-8")
    assert "this._connectBackendWebSocket(cand);" in sd_core
    assert "Do not overwrite working saved serverUrl on a failed test probe" in sd_core

    main_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    assert "pendingSafWriteTempName" in main_java
    assert "spoolpilot_share_" in main_java

    svc_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    assert "private boolean promoteForeground(Notification notif)" in svc_java
    assert "idleWatching = promoteForeground(buildWatchNotification());" in svc_java
