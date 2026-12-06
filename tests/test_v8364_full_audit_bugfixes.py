"""Comprehensive regression tests for SpoolPilot v8.3.64 full-project audit bugfixes & purge-old-filament fixes."""

from __future__ import annotations

import asyncio
import json
import zipfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 1. Purge Old Filament (initial flush) — A1 mini, full A1, and raw .gcode
# ---------------------------------------------------------------------------


def test_purge_old_filament_a1_mini_a1_and_raw_gcode_safe_f200():
    from backend.gcode_studio.engine import (
        ULTRA_START_GCODE_NO_AMS,
        _apply_half_flush,
        _apply_turbo_start_ams,
        _replace_initial_flush,
    )
    from backend.gcode_studio.wizard_engine import _apply_custom_flush

    # Official Bambu Studio A1 mini template pattern (Step 1 F200 + Step 2 F{...})
    a1_mini_start = (
        ";===== flush old filament =====\n"
        "M620 M\n"
        "G1 E50 F200\n"
        "G1 E50 F{outer_wall_volumetric_speed/(2.4/2)*(60)}\n"
        "G1 E5 F200\n"
        "M621 S[initial_no_support_extruder]A\n"
    )
    out_mini, cnt_mini = _replace_initial_flush(a1_mini_start, 25, 25, "Half Flush")
    assert cnt_mini == 2
    assert "G1 E25 F200" in out_mini
    assert "G1 E25 F{outer_wall_volumetric_speed/(2.4/2)*(60)}" in out_mini
    # Must NEVER bump Step 1 feedrate to clog-prone F300 or F250!
    assert "F300" not in out_mini
    assert "F250" not in out_mini

    # Official Bambu Studio full-size A1 template pattern (TWO separate F200 lines!)
    a1_full_start = (
        ";===== flush old filament =====\n"
        "M620 M\n"
        "G1 E50 F200\n"
        "M621 S[initial_no_support_extruder]A\n"
        "G1 E50 F200 ; lower extrusion speed to avoid clog\n"
    )
    out_a1_light, _ = _apply_custom_flush(a1_full_start, "10 mm (minimal)")  # e1=6, e2=4
    assert "G1 E6 F200" in out_a1_light
    assert "G1 E4 F200" in out_a1_light
    assert "G1 E50 F200" not in out_a1_light
    assert "F300" not in out_a1_light and "F250" not in out_a1_light

    out_a1_half, _ = _apply_custom_flush(a1_full_start, "50 mm (half)")  # e1=25, e2=25
    assert out_a1_half.count("G1 E25 F200") == 2

    # Raw sliced .gcode pattern (F200 + numeric F456.8)
    raw_sliced = (
        "G1 E50 F200\n"
        "G1 E50 F456.8\n"
    )
    out_raw, _ = _apply_half_flush(raw_sliced)
    assert "G1 E15 F200" in out_raw
    assert "G1 E10 F456.8" in out_raw
    assert "G1 E50" not in out_raw

    # Turbo Start AMS keeps F200 (18+12 mm) and handles A1 full vibration sweep X128 too
    a1_turbo_src = (
        a1_full_start
        + ";===== mech mode fast check =====\n"
        "G1 X128 Y128 F12000\n"
        "M970.3 Q1 A7 B30 C80 H15 K0\n"
        "M974 Q1 S2 P0\n"
        "M970.3 Q0 A7 B30 C90 Q0 H15 K0\n"
        "M974 Q0 S2 P0\n"
        ";===== next =====\n"
    )
    out_turbo, _ = _apply_turbo_start_ams(a1_turbo_src)
    assert "G1 E18 F200" in out_turbo
    assert "G1 E12 F200" in out_turbo
    assert "F300" not in out_turbo
    assert "M970.3" not in out_turbo

    # ULTRA_START_GCODE_NO_AMS uses initial_extruder (not slot-1 scalar)
    assert "{nozzle_temperature_initial_layer[initial_extruder]}" in ULTRA_START_GCODE_NO_AMS
    assert "[nozzle_temperature_initial_layer]" not in ULTRA_START_GCODE_NO_AMS


# ---------------------------------------------------------------------------
# 2. Anti-Ooze, Auto-Eject, Disable Timelapse, PEI Z-offset & Tuned Filament
# ---------------------------------------------------------------------------


def test_anti_ooze_a1_and_corexy_safety():
    from backend.gcode_studio.engine import _apply_anti_ooze_clean_tip

    end_src = "G1 E-1.0 F1800\nM400\nM18\n"
    # Full A1: wiper_park X-48.2, by-object Z256 lift
    out_a1, _ = _apply_anti_ooze_clean_tip(end_src, base_printer="Bambu Lab A1 0.4 nozzle")
    assert "X-48.2" in out_a1
    assert "Z256" in out_a1

    # CoreXY (P1S/X1C): MUST NOT command negative X moves, uses safe retract instead!
    out_p1s, notes_p1s = _apply_anti_ooze_clean_tip(end_src, base_printer="Bambu Lab P1S 0.4 nozzle")
    assert "X-" not in out_p1s
    assert any("CoreXY" in n for n in notes_p1s)


def test_auto_eject_safety_guards_cooling_order_and_corexy_block(tmp_path, monkeypatch):
    from backend.gcode_studio import wizard_engine
    from backend.gcode_studio.engine import _apply_auto_eject, apply_presets_to_gcode
    from backend.gcode_studio.wizard_engine import WizardConfig, build_wizard_gcodes

    # 1. CoreXY blocked from Auto-Eject
    end_src = "M104 S0\nM140 S0\nM18\n"
    out_corexy, _ = _apply_auto_eject(end_src, base_printer="Bambu Lab P1S 0.4 nozzle")
    assert "Auto-Eject" not in out_corexy

    # 2. Short prior cooling (90 s) gets topped up with G4 S330 so total >= 420 s AND PLA+PEI guard present
    out_a1m, _ = _apply_auto_eject(
        end_src,
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        skip_cooldown=True,
        prior_cool_sec=90,
    )
    assert "G4 S330" in out_a1m
    assert 'curr_bed_type == "Textured PEI Plate"' in out_a1m
    assert 'filament_type[initial_no_support_extruder] == "PLA"' in out_a1m

    # 3. Wizard: Auto-Eject overrides keep_bed_warm and runs AFTER cooling even with custom melody
    monkeypatch.setattr(
        wizard_engine,
        "load_printer_templates",
        lambda base: {
            "setting_id": "GM001",
            "machine_start_gcode": "G28\nG1 E50 F200\n",
            "machine_end_gcode": "M104 S0\nM140 S0\nM1006 S1\nM1006 A53 B9 L100 C53 D9 M100 E53 F9 N100\nM1006 W\nM18\n",
            "before_layer_change_gcode": "; layer\n",
            "time_lapse_gcode": "; tl\n",
            "source_label": "Mock A1 mini",
        },
    )
    cfg = WizardConfig(
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        end_bed_mode="warm_45",
        wait_bed_cool=True,
        wait_bed_cool_temp="90s",  # 90s turbo cooling -> needs 330s top-up to reach >= 420s
        end_melody="mario",
        auto_eject=True,
    )
    prev = build_wizard_gcodes(cfg)
    eg = prev["machine_end_gcode"]
    assert "M140 S45" not in eg
    assert "Auto-Eject" in eg
    assert "G4 S330" in eg  # 420 - 90 = 330s top-up
    cool_idx = eg.find("Post-Print")
    eject_idx = eg.find("Auto-Eject")
    assert 0 <= cool_idx < eject_idx

    # 4. Raw .gcode: Auto-Eject refuses tall prints (>= 120 mm)
    tall_src = tmp_path / "tall.gcode"
    tall_dst = tmp_path / "tall_out.gcode"
    tall_src.write_text(
        "; printer_model = Bambu Lab A1 mini\n"
        "; total layer number: 100\n"
        "; max_z_height: 150.0\n"
        "G28\nG1 Z150.0 F600\nM140 S0\nM18\n",
        encoding="utf-8",
    )
    apply_presets_to_gcode(tall_src, tall_dst, ["auto_eject_cool"])
    assert "Auto-Eject" not in tall_dst.read_text(encoding="utf-8")

    # 5. Raw .gcode: disable_timelapse MUST NOT delete layer G1 Z moves!
    tl_src = tmp_path / "tl.gcode"
    tl_dst = tmp_path / "tl_out.gcode"
    tl_src.write_text(
        "; layer 1\n"
        ";========== date: 2026-01-01\n"
        "M622.1 S1\nM971 S11 C10 O0\nM623\n"
        "G1 Z0.40 F600\n"
        "G1 X50 Y50 E1.2\n",
        encoding="utf-8",
    )
    apply_presets_to_gcode(tl_src, tl_dst, ["disable_timelapse"])
    tl_out = tl_dst.read_text(encoding="utf-8")
    assert "M971" not in tl_out
    assert "G1 Z0.40 F600" in tl_out


def test_tuned_pla_silk_scalar_process_ov_and_petg_desc():
    from backend.gcode_studio.engine import FILAMENT_PRESET_SPECS, PRESET_BY_ID

    silk = FILAMENT_PRESET_SPECS["tuned_pla_silk"]
    for k, v in silk["process_ov"].items():
        assert isinstance(v, str), f"process_ov[{k}] must be scalar string, got {type(v)}"
    petg = PRESET_BY_ID["petg_basic_strong"]
    assert "74" in petg.details and "78" not in petg.details


def test_gcode_studio_router_validation_guards():
    from backend.main import app

    with TestClient(app) as client:
        # Invalid extreme pei_z_offset -> 400
        r_bad_z = client.post(
            "/api/gcode-studio/wizard/preview",
            json={"config": {"base_printer": "Bambu Lab A1 mini 0.4 nozzle", "pei_z_offset": "-5.0"}},
        )
        assert r_bad_z.status_code == 400

        # Invalid NaN pei_z_offset -> 400
        r_nan_z = client.post(
            "/api/gcode-studio/wizard/preview",
            json={"config": {"base_printer": "Bambu Lab A1 mini 0.4 nozzle", "pei_z_offset": "nan"}},
        )
        assert r_nan_z.status_code == 400

        # Unknown preset_id in save-printer-profile -> 400
        r_bad_preset = client.post(
            "/api/gcode-studio/save-printer-profile",
            json={
                "profile_name": "Bad Test",
                "base_printer": "Bambu Lab A1 mini 0.4 nozzle",
                "preset_ids": ["nonexistent_preset_xyz"],
            },
        )
        assert r_bad_preset.status_code == 400

        # Invalid install-process mode -> 400
        r_bad_mode = client.post(
            "/api/gcode-studio/install-process",
            json={"nozzle_mm": "0.4", "mode": "bogus_mode"},
        )
        assert r_bad_mode.status_code == 400


# ---------------------------------------------------------------------------
# 3. Drying Schedule Precedence (TPU = 3d, PETG = 7d with full DEFAULT_SETTINGS)
# ---------------------------------------------------------------------------


def test_drying_preset_new_keys_take_precedence_over_legacy():
    from backend.db import DEFAULT_SETTINGS
    from backend.notifier import get_material_drying_preset

    tpu = get_material_drying_preset("TPU", settings=DEFAULT_SETTINGS)
    petg = get_material_drying_preset("PETG", settings=DEFAULT_SETTINGS)
    pa = get_material_drying_preset("PA-CF", settings=DEFAULT_SETTINGS)
    assert tpu["default_days"] == 3, f"Expected TPU 3 days, got {tpu['default_days']}"
    assert petg["default_days"] == 7, f"Expected PETG 7 days, got {petg['default_days']}"
    assert pa["default_days"] == 3


# ---------------------------------------------------------------------------
# 4. Security: Backup Auth & Allowlist, LAN Secret Redaction, Gemini Header
# ---------------------------------------------------------------------------


def test_security_backup_auth_settings_allowlist_and_lan_secret_redaction(tmp_path, monkeypatch):
    import backend.backup_sync as bs_mod
    import backend.db as db_mod
    import backend.main as main_mod

    db_file = tmp_path / "sec_test.db"
    monkeypatch.setenv("BAMBUSPOOL_DB_PATH", str(db_file))
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)

    async def _run():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('mobile_pair_token', 'GOOD-TOKEN-123')")
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('discord_webhook_url', 'https://discord.com/api/webhooks/123/secret')")
            await conn.execute(
                "INSERT OR REPLACE INTO printers (name, model, driver_type, ip_address, serial_number, access_code) VALUES ('A1M', 'Bambu Lab A1 mini', 'bambu', '192.168.1.50', '0309CA998877', '12345678')"
            )
            await conn.commit()
        finally:
            await conn.close()

        # Backup import MUST NOT overwrite mobile_pair_token or set backup_local_dir='/'
        payload = json.dumps(
            {
                "settings": {
                    "language": "pl",
                    "mobile_pair_token": "EVIL-TOKEN",
                    "backup_local_dir": "/",
                    "unknown_evil_key": "injected",
                }
            }
        ).encode("utf-8")
        await bs_mod.restore_backup_from_bytes_or_path(raw_bytes=payload, filename="test_backup.json")

        conn = await db_mod.get_db()
        try:
            cur = await conn.execute(
                "SELECT key, value FROM settings WHERE key IN ('mobile_pair_token', 'backup_local_dir', 'unknown_evil_key', 'language')"
            )
            got = {r["key"]: r["value"] for r in await cur.fetchall()}
            assert got["mobile_pair_token"] == "GOOD-TOKEN-123"
            assert got.get("backup_local_dir", "") != "/"
            assert "unknown_evil_key" not in got
            assert got["language"] == "pl"
        finally:
            await conn.close()

        # Unpaired LAN client MUST NOT see printer access_code or discord_webhook_url, and CANNOT import backup!
        lan = httpx.AsyncClient(transport=httpx.ASGITransport(app=main_mod.app, client=("192.168.1.99", 5000)), base_url="http://pc")
        paired = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main_mod.app, client=("192.168.1.99", 5000)),
            base_url="http://pc",
            headers={"Authorization": "Bearer GOOD-TOKEN-123"},
        )
        async with lan, paired:
            r_pr = await lan.get("/api/printers")
            assert r_pr.status_code == 200
            for pr in r_pr.json().get("items", []):
                assert pr.get("access_code", "") == ""

            r_dash = await lan.get("/api/dashboard")
            assert r_dash.status_code == 200
            dash = r_dash.json()
            assert dash.get("settings", {}).get("discord_webhook_url", "") == ""
            assert dash.get("printer", {}).get("access_code", "") == ""

            r_imp = await lan.post("/api/backup/import", json={"settings": {"language": "en"}})
            assert r_imp.status_code == 403

            r_sd = await lan.post("/api/updater/download-streamdeck")
            assert r_sd.status_code == 403

            # Paired LAN client DOES get access
            r_pr_ok = await paired.get("/api/printers")
            assert r_pr_ok.status_code == 200
            assert any(pr.get("access_code") == "12345678" for pr in r_pr_ok.json().get("items", []))

    asyncio.run(_run())


def test_mobile_sync_ops_rejects_unresolved_negative_temp_id(tmp_path, monkeypatch):
    import backend.db as db_mod
    import backend.main as main_mod

    db_file = tmp_path / "sync_ops_test.db"
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)

    async def _run():
        await db_mod.init_db()
        local = httpx.AsyncClient(transport=httpx.ASGITransport(app=main_mod.app, client=("127.0.0.1", 5000)), base_url="http://pc")
        async with local:
            r = await local.post(
                "/api/mobile/sync-ops",
                json={"ops": [{"op_id": "op_orphan_1", "kind": "slot", "spool_id": -999, "ams_id": 0, "slot_id": 0}]},
            )
            assert r.status_code == 200
            body = r.json()
            assert "op_orphan_1" in body.get("unapplied_op_ids", [])

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 5. 3MF External Spool T254 + Retraction Tracking & Bambu Studio CF Families
# ---------------------------------------------------------------------------


def test_threemf_t254_external_spool_and_retract_debt(tmp_path):
    from backend.threemf import FilamentSlotEstimate, Parsed3MF, compute_partial_slot_grams

    # Single-tool external spool print starting with T254 + retraction + prime inside a .3mf archive
    gcode = "\n".join(
        [
            "M83",
            "T254",
            "; CHANGE_LAYER",
            "; LAYER_HEIGHT: 0.2",
            "G1 X10 Y10 E5.0 F1200",
            "G1 E-0.8 F2400",
            "G0 X20 Y20",
            "G1 E0.8 F2400",
            "G1 X30 Y30 E5.0 F1200",
            "; CHANGE_LAYER",
            "G1 X40 Y40 E10.0 F1200",
        ]
    )
    zf_path = tmp_path / "ext_t254.gcode.3mf"
    with zipfile.ZipFile(zf_path, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode)
    parsed = Parsed3MF(
        title="ext_t254",
        total_grams=20.0,
        total_layers=2,
        slots=[FilamentSlotEstimate(slot_id=1, used_g=20.0, filament_type="PLA", color_hex="#FFFFFF")],
    )
    partial = compute_partial_slot_grams(zf_path, parsed, stopped_layer=1, progress_pct=50.0)
    # T254 must NOT be treated as tool 254 (stays tool 0 -> 1-based slot 1), and retract/unretract cancels out
    assert 255 not in partial and 254 not in partial
    assert partial.get(1, 0.0) > 0.0
    assert abs(partial[1] - 10.0) < 0.5


def test_bambu_studio_preserves_cf_family_and_excludes_02_nozzle_for_abrasive():
    from backend.bambu_studio import _is_no_02_nozzle_material, _normalize_studio_material

    assert _normalize_studio_material("PLA-CF") == "PLA-CF"
    assert _normalize_studio_material("PETG-CF") == "PETG-CF"
    assert _is_no_02_nozzle_material("PLA-CF", "") is True
    assert _is_no_02_nozzle_material("PA6-GF", "") is True
    assert _is_no_02_nozzle_material("TPU", "") is True
    assert _is_no_02_nozzle_material("PLA", "Basic") is False


# ---------------------------------------------------------------------------
# 6. Static Contracts: PC & Android Temp Tower Handlers, Gemini Headers, Java
# ---------------------------------------------------------------------------


def test_static_contracts_v8364_pc_android_and_ai_guard():
    # AI Guard & Label Scanner never pass Gemini key in URL query params
    ag_src = (REPO / "backend" / "ai_guard.py").read_text(encoding="utf-8")
    ls_src = (REPO / "backend" / "label_scanner.py").read_text(encoding="utf-8")
    assert "?key=" not in ag_src
    assert "?key=" not in ls_src
    assert "x-goog-api-key" in ag_src
    assert "x-goog-api-key" in ls_src

    # PC & Android Temp Tower inputs use exported window helpers (no ReferenceError on ms/gs)
    pc_gs = (REPO / "frontend" / "gcode_studio.js").read_text(encoding="utf-8")
    mob_gs = (REPO / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")
    assert "window.gsSetTtField" in pc_gs
    assert 'oninput="gs.tt' not in pc_gs
    assert "window.mobGsSetTt" in mob_gs
    assert 'oninput="ms.tt' not in mob_gs

    # Android Java fixes
    mqtt_java = (REPO / "android" / "src" / "app" / "bambuspool" / "MqttHelper.java").read_text(encoding="utf-8")
    assert "Content-Length: 0" in mqtt_java

    widget_java = (REPO / "android" / "src" / "app" / "bambuspool" / "PrinterAppWidget.java").read_text(encoding="utf-8")
    assert "Locale.getDefault()" not in widget_java
    assert "Build.VERSION.SDK_INT < Build.VERSION_CODES.S" in widget_java

    main_java = (REPO / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    assert "updateDownloadInFlight" in main_java
    assert "setInstanceFollowRedirects(false)" in main_java
    assert "ClipData.newRawUri" in main_java

    svc_java = (REPO / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    assert "Czuwanie w tle" not in svc_java
    assert "alertSeq.getAndIncrement()" in svc_java
