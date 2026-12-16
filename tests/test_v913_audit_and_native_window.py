"""Regression tests for SpoolPilot v9.1.3:
- Native Windows WebView2 PyInstaller bundling & CI smoke-test gates
- Live Bambu AMS MQTT humidity packet no longer crashing `_update_ams_and_trays`
- Two-pass AMS slot sync when moving a spool between slots in one MQTT packet
- PC & Android dead v8 UI removal, Shopping Edit RGBA conversion, Android slot unlock
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_v913_ams_mqtt_humidity_does_not_crash_and_two_pass_slot_move_works(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))

    import backend.db as db_mod
    from backend.printer_hub import PrinterHub

    async def scenario():
        monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "spoolpilot.db")
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            cur = await conn.execute(
                "INSERT INTO printers (name, model, ip_address, serial_number, access_code, is_active, ams_count) "
                "VALUES ('X1C', 'X1C', '', '00M09A999999999', '', 1, 1)"
            )
            pid = cur.lastrowid
            c_red = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Matte', 'Red', 'DE4343FF', 1000.0, 120.0)"
            )
            red_id = c_red.lastrowid
            c_blk = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Sunlu', 'PETG', '', 'Black', '111111FF', 1000.0, 50.0)"
            )
            blk_id = c_blk.lastrowid
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        hub.state.update({
            "printer_id": pid,
            "name": "X1C",
            "model": "X1C",
            "driver_type": "bambu",
            "serial_number": "00M09A999999999",
            "ams_type": "ams",
            "ams_count": 1,
            "state": "IDLE",
        })

        # 1) MQTT packet WITH humidity_raw/humidity/temp (previously crashed on deleted _maybe_record_ams_humidity!)
        #    Slot 0 = Bambu RFID Matte Scarlet Red (merges manual red_id); Slot 1 = Sunlu PETG Black (non-RFID)
        pkt1 = {
            "gcode_state": "IDLE",
            "ams": {
                "ams": [
                    {
                        "id": "0",
                        "humidity": "2",
                        "humidity_raw": "37",
                        "temp": "24.8",
                        "tray": [
                            {
                                "id": "0",
                                "tray_type": "PLA",
                                "tray_sub_brands": "PLA Matte",
                                "tray_color": "DE4343FF",
                                "tag_uid": "A1B2C3D4E5F60001",
                                "tray_uuid": "AABBCCDDEEFF00112233445566778899",
                                "tray_weight": "1000",
                                "remain": 88,
                            },
                            {
                                "id": "1",
                                "tray_type": "PETG",
                                "tray_sub_brands": "PETG",
                                "tray_color": "111111FF",
                                "tag_uid": "0000000000000000",
                                "tray_uuid": "00000000000000000000000000000000",
                                "tray_weight": "1000",
                                "remain": 95,
                            },
                        ],
                    }
                ],
                "tray_exist_bits": "3",
                "tray_now": "255",
            },
        }
        await hub._update_ams_and_trays(pkt1)

        conn = await db_mod.get_db()
        try:
            rows = await (await conn.execute("SELECT ams_id, slot_id, spool_id FROM slot_assignments WHERE printer_id=?", (pid,))).fetchall()
            slots1 = {(r["ams_id"], r["slot_id"]): r["spool_id"] for r in rows if r["spool_id"] is not None}
            sp_count1 = (await (await conn.execute("SELECT COUNT(*) FROM spools")).fetchone())[0]
        finally:
            await conn.close()

        assert sp_count1 == 2, f"Expected RFID merge with no duplicate spool, got {sp_count1}"
        assert slots1.get((0, 0)) == red_id, f"Expected slot (0,0)={red_id}, got {slots1}"
        assert slots1.get((0, 1)) == blk_id, f"Expected slot (0,1)={blk_id}, got {slots1}"

        # 2) Move non-RFID Sunlu PETG Black from Slot 1 -> Slot 0 in ONE MQTT packet (tray_exist_bits=1 -> Slot 1 empty!)
        pkt2 = {
            "gcode_state": "IDLE",
            "ams": {
                "ams": [
                    {
                        "id": "0",
                        "humidity": "2",
                        "humidity_raw": "38",
                        "temp": "25.0",
                        "tray": [
                            {
                                "id": "0",
                                "tray_type": "PETG",
                                "tray_sub_brands": "PETG",
                                "tray_color": "111111FF",
                                "tag_uid": "",
                                "tray_uuid": "",
                                "tray_weight": "1000",
                                "remain": 95,
                            },
                            {"id": "1"},
                        ],
                    }
                ],
                "tray_exist_bits": 1,  # integer bitmask: ONLY slot 0 present, slot 1 empty
                "tray_now": "255",
            },
        }
        await hub._update_ams_and_trays(pkt2)

        conn = await db_mod.get_db()
        try:
            rows2 = await (await conn.execute("SELECT ams_id, slot_id, spool_id FROM slot_assignments WHERE printer_id=?", (pid,))).fetchall()
            slots2 = {(r["ams_id"], r["slot_id"]): r["spool_id"] for r in rows2 if r["spool_id"] is not None}
            blk_row = await (await conn.execute("SELECT is_rfid, tag_uid, tray_uuid FROM spools WHERE id=?", (blk_id,))).fetchone()
        finally:
            await conn.close()

        assert slots2.get((0, 0)) == blk_id, f"Two-pass slot move failed: expected (0,0)={blk_id}, got {slots2}"
        assert (0, 1) not in slots2, f"Expected unloaded slot (0,1) cleared, got {slots2}"
        assert blk_row["is_rfid"] == 0 and not blk_row["tag_uid"], f"RFID metadata leaked onto non-RFID spool: {dict(blk_row)}"

    asyncio.run(scenario())


def test_v913_pyinstaller_spec_bundles_webview_pythonnet_without_upx():
    spec_text = (ROOT / "build" / "SpoolPilot.spec").read_text(encoding="utf-8")
    assert "collect_all" in spec_text
    for pkg in ("webview", "pythonnet", "clr_loader", "pystray"):
        assert f'"{pkg}"' in spec_text or f"'{pkg}'" in spec_text, f"Missing collect_all for {pkg}"
    for imp in ("webview.platforms.winforms", "webview.platforms.edgechromium", "clr"):
        assert imp in spec_text, f"Missing hiddenimport {imp}"
    assert "upx=True" not in spec_text, "UPX must be disabled so .NET/WebView2 DLLs are not corrupted"
    assert "upx=False" in spec_text


def test_v913_desktop_app_has_no_dead_mini_hud_and_has_app_mode_fallback():
    src = (ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert "/mini-hud" not in src, "Removed v9.0 /mini-hud route must not be spawned as a hidden WebView2 window"
    assert "/api/studio/sync-status" not in src, "Smoke test must not hit removed /api/studio/sync-status"
    assert "/api/gcode-studio/catalog" in src
    assert "_launch_standalone_app_window" in src
    assert "--app=" in src
    assert "native_webview_ready" in src


def test_v913_ci_workflows_verify_native_webview2_dlls_on_windows():
    for wf in ("stable-release.yml", "alpha-release.yml"):
        txt = (ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8")
        assert "Microsoft.Web.WebView2.Core.dll" in txt, f"{wf} must verify WebView2 Core DLL in dist"
        assert "Python.Runtime.dll" in txt, f"{wf} must verify Python.Runtime.dll in dist"
        assert "--smoke-test" in txt, f"{wf} must run SpoolPilot.exe --smoke-test"


def test_v913_pc_and_android_ui_have_zero_dead_v8_controls():
    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")

    # PC dead v8 controls removed
    for dead_pc in (
        "btn-export-spools-studio",
        "btn-open-bambu-studio",
        "btn-backup-export-csv",
        "btn-open-pdf-manual",
        "inp-quote-def-margin",
        "nav-btn-queue",
        "Spool-Finisher 3MF",
    ):
        assert dead_pc not in pc_html, f"Dead v8 control {dead_pc!r} still in frontend/index.html"

    # PC Shopping Edit -> Add converts color_hex -> rgba
    assert "payload.color_hex" in pc_js and "effRgba" in pc_js

    # Android dead v8 controls & non-Bambu printer presets removed
    for dead_mob in (
        'id="btn-mob-tts"',
        'id="btn-mob-slicer-export"',
        'onclick="importSlicerCalibrationsFromMobile()"',
        'onclick="cleanupStudioDuplicatesFromMobile()"',
        'id="st-ai-on"',
        'id="st-plug-enabled"',
        'id="st-quote-margin"',
        "Creality K1C",
        "Prusa MK4S",
        "Voron 2.4",
    ):
        assert dead_mob not in mob_html, f"Dead v8 control {dead_mob!r} still in android/assets/www/index.html"

    # Android slot assign controls local manual_lock via #sm-slot-lock (defaults false) & MQTT sorts empty slots first
    assert "target.manual_lock = isLocked;" in mob_html
    assert "Number(Boolean(a.tray.present)) - Number(Boolean(b.tray.present))" in mob_html
