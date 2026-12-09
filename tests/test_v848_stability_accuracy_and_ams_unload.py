"""Regression & stability test suite for SpoolPilot bugfix, accuracy, stability & AMS unload package (Items 1-11).

All tests run strictly inside isolated `tmp_path` (plus global APPDATA/LOCALAPPDATA isolation in conftest.py).
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient


def _isolate_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    data_dir = tmp_path / "spoolpilot_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    return data_dir


def _run(coro):
    return asyncio.run(coro)


# =============================================================================
# 1. Auto-split grams after mid-print RFID swap in the SAME AMS slot
# =============================================================================


def test_1_rfid_midprint_pause_swap_same_slot_auto_splits_grams(monkeypatch, tmp_path):
    _isolate_db(monkeypatch, tmp_path)
    from backend import db
    from backend.gcode_analysis import GcodeAnalysis
    from backend.printer_hub import ActivePrintSession, PrinterHub
    from backend.threemf import FilamentSlotEstimate, Parsed3MF

    async def scenario():
        await db.init_db()
        conn = await db.get_db()
        try:
            await conn.execute(
                "INSERT INTO printers (name, model, serial_number, ip_address, ams_type, is_active) VALUES ('A1M', 'A1 Mini', '03099A0001', '127.0.0.1', 'ams_lite', 1)"
            )
            cur_p = await conn.execute("SELECT id FROM printers LIMIT 1")
            pid = int((await cur_p.fetchone())["id"])

            cur_s1 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, is_rfid, tag_uid, tray_uuid) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'Black Old', '000000FF', 1000, 250, 900, 1, 'OLDTAG000001', 'OLDUUID00000001')"
            )
            sp1_id = int(cur_s1.lastrowid)
            cur_s2 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, is_rfid, tag_uid, tray_uuid) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'Black New', '000000FF', 1000, 250, 0, 1, 'NEWTAG000002', 'NEWUUID00000002')"
            )
            sp2_id = int(cur_s2.lastrowid)
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (?, 0, 0, ?, 0)",
                (pid, sp1_id),
            )
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        hub.state["printer_id"] = pid
        hub.state["gcode_state"] = "PAUSE"
        hub.state["current_layer"] = 6
        hub.state["ams_type"] = "ams_lite"

        # 10 equal layers (10 mm each -> 100 mm total). Swap happens at layer 6 (after layers 1..5 = 50%!).
        ga = GcodeAnalysis(total_layers=10)
        ga.layer_tool_mm = {lay: {0: 10.0} for lay in range(1, 11)}
        parsed = Parsed3MF(slots=[FilamentSlotEstimate(slot_id=1, used_g=40.0, filament_type="PLA")])
        sess = ActivePrintSession(
            print_db_id=77,
            printer_id=pid,
            slot_snapshot={(0, 0): sp1_id},
            gcode=ga,
            parsed_3mf=parsed,
            max_layer=10,
            total_layers=10,
        )
        hub._active_session = sess

        # Simulate inserting new Bambu RFID spool into the SAME slot (0, 0) during PAUSE.
        await hub._sync_rfid_slot(
            0,
            0,
            {
                "is_rfid": True,
                "present": True,
                "tray_uuid": "NEWUUID00000002",
                "tag_uid": "NEWTAG000002",
                "tray_type": "PLA",
                "tray_sub_brands": "PLA Basic",
                "rgba": "000000FF",
                "tray_weight": 1000,
                "remain": 100,
            },
        )

        assert len(sess.assign_log) == 1
        assert sess.assign_log[0] == (6, (0, 0), sp2_id)

        breakdown = [{"ams_id": 0, "slot_id": 0, "_filament": 1, "grams": 40.0, "spool_id": sp1_id}]
        split = await hub._split_breakdown_by_layers(sess, breakdown)
        by_spool = {int(e["spool_id"]): float(e["grams"]) for e in split}
        assert sp1_id in by_spool and sp2_id in by_spool
        assert by_spool[sp1_id] == pytest.approx(20.0, abs=0.1)
        assert by_spool[sp2_id] == pytest.approx(20.0, abs=0.1)

    _run(scenario())


# =============================================================================
# 2. No false nozzle alarm on A1/A1 mini PREPARE / stg_cur in (4, 24) glitch
# =============================================================================


def test_2_nozzle_glitch_suppressed_in_prepare_swap_vs_real_alarm_in_idle(monkeypatch, tmp_path):
    _isolate_db(monkeypatch, tmp_path)
    from backend.printer_hub import PrinterHub

    async def scenario():
        hub = PrinterHub()
        emitted: list[dict[str, Any]] = []

        async def fake_emit(**kwargs):
            emitted.append(kwargs)
            return kwargs

        with patch("backend.printer_hub.emit_notification", side_effect=fake_emit):
            # 1) Confirmed stable 0.4 mm nozzle in IDLE
            hub.state["gcode_state"] = "IDLE"
            hub.state["stage_code"] = 0
            await hub._parse_printer_info({"nozzle_diameter": "0.4", "gcode_state": "IDLE", "stg_cur": 0})
            assert hub.state["printer_info"]["stable_nozzle_diameter"] == "0.4"

            # 2) Firmware glitch reports "0.8" during stg_cur == 4 (Filament Change) & PREPARE
            hub.state["gcode_state"] = "PREPARE"
            hub.state["stage_code"] = 4
            await hub._parse_printer_info({"nozzle_diameter": "0.8", "gcode_state": "PREPARE", "stg_cur": 4})
            assert hub.state["printer_info"]["nozzle_diameter"] == "0.4"
            assert hub.state["printer_info"]["stable_nozzle_diameter"] == "0.4"

            await hub._check_nozzle_mismatch({"nozzle": "0.4"})
            assert len(emitted) == 0

            # 3) Also no false alarm if NO stable nozzle was ever seen yet and glitch occurs during stg_cur == 4
            hub2 = PrinterHub()
            hub2.state["gcode_state"] = "PREPARE"
            hub2.state["stage_code"] = 4
            await hub2._parse_printer_info({"nozzle_diameter": "0.8", "gcode_state": "PREPARE", "stg_cur": 4})
            await hub2._check_nozzle_mismatch({"nozzle": "0.4"})
            assert len(emitted) == 0

            # 4) REAL mismatch: stable 0.8 mm nozzle confirmed in RUNNING / IDLE vs 0.4 mm sliced file -> MUST warn!
            hub.state["gcode_state"] = "RUNNING"
            hub.state["stage_code"] = 0
            await hub._parse_printer_info({"nozzle_diameter": "0.8", "gcode_state": "RUNNING", "stg_cur": 0})
            assert hub.state["printer_info"]["stable_nozzle_diameter"] == "0.8"
            await hub._check_nozzle_mismatch({"nozzle": "0.4"})
            assert len(emitted) == 1
            assert emitted[0]["category"] == "filament_mismatch"

    _run(scenario())


# =============================================================================
# 3. Archived calibration preview reads empty_spool (0 g) + density double-count guard
# =============================================================================


def test_3_archived_calibration_preview_empty_spool_and_pla_matte_density_guard(monkeypatch, tmp_path):
    _isolate_db(monkeypatch, tmp_path)
    from backend import db
    from backend.main import _build_archived_calibration_preview

    async def scenario():
        await db.init_db()
        conn = await db.get_db()
        try:
            # Spool A: Standard PLA (1.24 g/cm³) finished to 0 g via empty_spool (35 g residual before finish -> 965 g used)
            c1 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, archived) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'White', 'FFFFFFFF', 1000.0, 250.0, 1000.0, 1)"
            )
            sp_pla = int(c1.lastrowid)
            await conn.execute(
                "INSERT INTO spool_usage_logs (spool_id, grams_used, status, source) VALUES (?, 35.0, 'completed', 'empty_spool')",
                (sp_pla,),
            )

            # Spool B: PLA Matte (1.32 g/cm³) finished before density correction with 65 g empty_spool residual (935 g pre-finish used).
            # Density gap alone is 935 * (1.32/1.24 - 1) = ~60.3 g -> adjusted drift should be ~4.7 g (~+0.5%), NOT +6.95%!
            c2 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, density_g_cm3, archived) "
                "VALUES ('Bambu Lab', 'PLA', 'Matte', 'Charcoal', '222222FF', 1000.0, 250.0, 1000.0, 1.32, 1)"
            )
            sp_matte = int(c2.lastrowid)
            await conn.execute(
                "INSERT INTO spool_usage_logs (spool_id, grams_used, status, source) VALUES (?, 65.0, 'completed', 'empty_spool')",
                (sp_matte,),
            )
            await conn.commit()

            settings_on = {"waste_multiplier_pct": "2.0", "use_density_correction": "true"}
            prev_on = await _build_archived_calibration_preview(conn, settings_on)
            assert prev_on["qualified_count"] == 2
            by_id = {int(s["id"]): s for s in prev_on["qualified_spools"]}

            assert by_id[sp_pla]["residual_source"] == "empty_spool"
            assert "empty_spool" in by_id[sp_pla]["source_label_pl"]
            assert "empty_spool" in by_id[sp_pla]["source_label_en"]
            assert by_id[sp_pla]["weight_used"] == pytest.approx(965.0, abs=0.1)
            assert by_id[sp_pla]["density_adjusted"] is False

            assert by_id[sp_matte]["residual_source"] == "empty_spool"
            assert by_id[sp_matte]["density_adjusted"] is True
            # Without density guard raw obs_pct would be +6.95%; with guard it is ~+0.50%
            assert abs(by_id[sp_matte]["observed_extra_pct"]) < 1.5

            # When use_density_correction == false, PLA Matte keeps raw unadjusted drift (~+6.95%)
            settings_off = {"waste_multiplier_pct": "2.0", "use_density_correction": "false"}
            prev_off = await _build_archived_calibration_preview(conn, settings_off)
            by_id_off = {int(s["id"]): s for s in prev_off["qualified_spools"]}
            assert by_id_off[sp_matte]["density_adjusted"] is False
            assert by_id_off[sp_matte]["observed_extra_pct"] > 6.0
        finally:
            await conn.close()

    _run(scenario())


# =============================================================================
# 4. model_caught notification localized in EN (0 Polish words) and PL
# =============================================================================


def test_4_model_caught_notification_i18n_en_and_pl(monkeypatch, tmp_path):
    _isolate_db(monkeypatch, tmp_path)
    from backend import db, main

    fake_dl = tmp_path / "Downloads"
    fake_dl.mkdir(parents=True, exist_ok=True)
    stl = fake_dl / "demo_bracket.stl"
    stl.write_bytes(b"solid demo\nendsolid demo\n")
    old_t = time.time() - 10.0
    os.utime(stl, (old_t, old_t))

    async def run_for_lang(lang: str) -> dict[str, Any]:
        await db.init_db()
        conn = await db.get_db()
        try:
            await db.set_setting(conn, "language", lang)
            await db.set_setting(conn, "watch_windows_downloads", "true")
            await db.set_setting(conn, "auto_open_caught_in_studio", "false")
            await conn.commit()
        finally:
            await conn.close()

        captured: list[dict[str, Any]] = []

        async def fake_emit(**kwargs):
            captured.append(kwargs)
            return kwargs

        fake_saved = [{"id": 1, "title": "Demo Bracket", "file_path": str(stl), "dim_x_mm": 50, "dim_y_mm": 40, "dim_z_mm": 20, "estimated_grams": 14.5}]
        main._win_downloads_primed = True
        main._seen_win_downloads.clear()
        with (
            patch.object(Path, "home", return_value=tmp_path),
            patch.object(main, "ingest_3d_file_or_zip", return_value=[{"dummy": True}]),
            patch.object(main, "_upsert_ingested_to_library", AsyncMock(return_value=fake_saved)),
            patch.object(main, "emit_notification", side_effect=fake_emit),
            patch.object(main.hub, "broadcast_raw", AsyncMock()),
        ):
            await main._poll_windows_downloads_watcher()
        assert len(captured) == 1
        return captured[0]

    en_n = _run(run_for_lang("en"))
    assert en_n["category"] == "model_caught"
    assert "3D Model Captured:" in en_n["title"]
    assert "Added 1 file(s) from Downloads" in en_n["body"]
    for pl_word in ("Przechwycono", "Dodano", "Pobrane", "plik(i)"):
        assert pl_word not in en_n["title"] and pl_word not in en_n["body"]

    pl_n = _run(run_for_lang("pl"))
    assert "Przechwycono model 3D:" in pl_n["title"]
    assert "Dodano 1 plik(i) z folderu Pobrane" in pl_n["body"]


# =============================================================================
# 5. AI Guard model filter, per-model cooldown (404/429/503), timeout log, heartbeat
# =============================================================================


def test_5_ai_guard_model_filter_cooldowns_timeout_log_and_heartbeat(monkeypatch, tmp_path, caplog):
    _isolate_db(monkeypatch, tmp_path)
    from backend import ai_guard

    assert "gemini-2.5-flash-lite" not in ai_guard.GEMINI_VISION_MODELS

    # 5a) discover_gemini_vision_models filters *-image, *-omni, *-live, gemini-2.5-flash-lite
    ai_guard._DISCOVERED_MODELS_CACHE.clear()
    fake_models_resp = SimpleNamespace(
        status_code=200,
        json=lambda: {
            "models": [
                {"name": "models/gemini-3-flash-image-generation", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3-omni-preview", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3-live-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
            ]
        },
    )
    fake_client = AsyncMock()
    fake_client.get = AsyncMock(return_value=fake_models_resp)
    discovered = _run(ai_guard.discover_gemini_vision_models(fake_client, "AIzaTestKey12345678"))
    assert discovered == ["gemini-3.8-flash"]

    # 5b) Per-model cooldown cache (404 session disable, 429 Retry-After / 20-30m, 503 5m)
    ai_guard.clear_gemini_model_cooldowns()
    t0 = 10000.0
    ai_guard.record_gemini_model_http_error("m-404", 404, now_mono=t0)
    assert ai_guard.is_gemini_model_on_cooldown("m-404", now_mono=t0 + 999999.0) is True

    ai_guard.record_gemini_model_http_error("m-429-default", 429, now_mono=t0)
    assert ai_guard.is_gemini_model_on_cooldown("m-429-default", now_mono=t0 + 1200.0) is True
    assert ai_guard.is_gemini_model_on_cooldown("m-429-default", now_mono=t0 + 1850.0) is False

    ai_guard.record_gemini_model_http_error("m-429-ra", 429, retry_after_header="180", now_mono=t0)
    assert ai_guard.is_gemini_model_on_cooldown("m-429-ra", now_mono=t0 + 170.0) is True
    assert ai_guard.is_gemini_model_on_cooldown("m-429-ra", now_mono=t0 + 190.0) is False

    ai_guard.record_gemini_model_http_error("m-503", 503, now_mono=t0)
    assert ai_guard.is_gemini_model_on_cooldown("m-503", now_mono=t0 + 290.0) is True
    assert ai_guard.is_gemini_model_on_cooldown("m-503", now_mono=t0 + 310.0) is False

    # 5c) Empty ReadTimeout message logs exception class name (never empty "error: ")
    detail = ai_guard._format_exc_detail(httpx.ReadTimeout(""))
    assert "ReadTimeout" in detail
    ai_guard.clear_gemini_model_cooldowns()


# =============================================================================
# 6. Circuit Breaker (2x 403/429 -> 60 min), Clean Mode prefetch block, Bambu Cloud 429 backoff
# =============================================================================


def test_6_circuit_breaker_and_bambu_cloud_429_backoff(monkeypatch, tmp_path):
    _isolate_db(monkeypatch, tmp_path)
    from backend import bambu_cloud, model_hub

    model_hub.reset_engine_circuit_breakers()
    t0 = 5000.0
    assert model_hub.is_engine_circuit_open("thangs.com", now_mono=t0) is False
    assert model_hub.record_engine_http_status("thangs.com", 403, now_mono=t0) is False
    assert model_hub.is_engine_circuit_open("thangs.com", now_mono=t0 + 1.0) is False
    # Second consecutive 403/429 opens the circuit for 60 min!
    assert model_hub.record_engine_http_status("thangs.com", 429, now_mono=t0 + 2.0) is True
    assert model_hub.is_engine_circuit_open("thangs.com", now_mono=t0 + 3500.0) is True
    assert model_hub.is_engine_circuit_open("thangs.com", now_mono=t0 + 3605.0) is False

    # Verify search_thangs makes 0 HTTP requests while circuit is open
    model_hub.record_engine_http_status("thangs.com", 403)
    model_hub.record_engine_http_status("thangs.com", 403)
    with patch("backend.model_hub.httpx.AsyncClient") as mock_cli:
        res = _run(model_hub.search_thangs("benchy"))
        assert res == []
        mock_cli.assert_not_called()
    model_hub.reset_engine_circuit_breakers()

    # Bambu Cloud 429 exponential backoff (2 -> 4 -> 5 min)
    bambu_cloud.reset_cloud_rate_limit_backoff()
    d1 = bambu_cloud.record_cloud_http_status(429, now_mono=t0)
    d2 = bambu_cloud.record_cloud_http_status(429, now_mono=t0 + 1.0)
    d3 = bambu_cloud.record_cloud_http_status(429, now_mono=t0 + 2.0)
    assert d1 == pytest.approx(120.0)
    assert d2 == pytest.approx(240.0)
    assert d3 == pytest.approx(300.0)
    limited, rem = bambu_cloud.is_cloud_rate_limited(now_mono=t0 + 10.0)
    assert limited is True and rem > 250.0
    bambu_cloud.reset_cloud_rate_limit_backoff()


# =============================================================================
# 8. Option to disable automatic AMS filament unloading (config + backend + UIs)
# =============================================================================


def test_8_disable_ams_auto_unload_setting_and_hub_enforcement(monkeypatch, tmp_path):
    _isolate_db(monkeypatch, tmp_path)
    from backend import db
    from backend.main import app
    from backend.printer_hub import PrinterHub

    with TestClient(app) as client:
        # Default is false
        dash0 = client.get("/api/dashboard").json()
        assert dash0["settings"]["disable_ams_auto_unload"] is False

        # Enable via PATCH /api/settings
        r = client.patch("/api/settings", json={"disable_ams_auto_unload": True})
        assert r.status_code == 200
        dash1 = client.get("/api/dashboard").json()
        assert dash1["settings"]["disable_ams_auto_unload"] is True
        bundle1 = client.get("/api/mobile/bundle").json()
        assert bundle1["settings"]["disable_ams_auto_unload"] is True

        # Backend hub respects disabled flag for automatic unload, allows when turned back off
        hub = PrinterHub()
        fake_mqtt = MagicMock()
        fake_mqtt.publish.return_value = SimpleNamespace(rc=0)
        hub._mqtt_client = fake_mqtt
        hub.state["serial_number"] = "03099A0001"

        res_blocked = _run(hub.unload_ams_filament(manual=False))
        assert res_blocked["skipped"] is True and res_blocked["reason"] == "ams_auto_unload_disabled"
        fake_mqtt.publish.assert_not_called()

        # Disable the option -> automatic unload is allowed again
        r2 = client.patch("/api/settings", json={"disable_ams_auto_unload": False})
        assert r2.status_code == 200
        hub._notif_prefs.clear()
        hub._notif_prefs_ts = 0.0
        res_ok = _run(hub.unload_ams_filament(manual=False))
        assert res_ok["ok"] is True and res_ok["skipped"] is False
        assert fake_mqtt.publish.call_count == 1

    # Verify PL + EN UI presence on both PC and Android
    pc_html = Path("frontend/index.html").read_text(encoding="utf-8")
    i18n_js = Path("frontend/i18n.js").read_text(encoding="utf-8")
    mob_html = Path("android/assets/www/index.html").read_text(encoding="utf-8")
    assert "chk-disable-ams-auto-unload" in pc_html
    assert "set.chk_disable_ams_auto_unload" in i18n_js
    assert "st-disable-ams-unload" in mob_html
    assert "lbl-st-disable-ams-unload" in mob_html


# =============================================================================
# 9. Bambu Filament Manager deduplication & multi-sync idempotency
# =============================================================================


def test_9_bambu_filament_manager_idempotent_no_duplicates(monkeypatch, tmp_path):
    _isolate_db(monkeypatch, tmp_path)
    from backend import bambu_cloud, db

    bambu_cloud.reset_cloud_rate_limit_backoff()

    async def scenario():
        await db.init_db()
        conn = await db.get_db()
        try:
            await db.set_setting(conn, "bambu_cloud_token", "tok_test_123")
            # Local RFID spool + non-RFID spool with stale cloud_spool_id (9999)
            await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, is_rfid, tag_uid, tray_uuid) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'Black', '111111FF', 1000, 250, 200, 1, 'AABBCCDDEEFF0011', 'AABBCCDDEEFF0011')"
            )
            await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used, cloud_spool_id) "
                "VALUES ('Sunlu', 'PETG', '', 'Blue', '0044FFFF', 1000, 195, 100, 9999)"
            )
            await conn.commit()
        finally:
            await conn.close()

        # Simulate Bambu Cloud containing:
        # - Primary RFID hit (#501) AND a duplicate Cloud RFID hit (#502) with same RFID!
        # - Unclaimed non-RFID Sunlu PETG Blue (#503) matching the stale-id local spool!
        cloud_store: list[dict[str, Any]] = [
            {
                "id": 501,
                "RFID": "AABBCCDDEEFF0011",
                "filamentVendor": "Bambu Lab",
                "filamentType": "PLA",
                "filamentName": "PLA Basic",
                "color": "111111",
                "netWeight": 800,
                "totalNetWeight": 1000,
                "note": "",
            },
            {
                "id": 502,
                "rfid": "AABB-CCDD-EEFF-0011",
                "filamentVendor": "Bambu Lab",
                "filamentType": "PLA",
                "filamentName": "PLA Basic",
                "color": "111111",
                "netWeight": 800,
                "totalNetWeight": 1000,
                "note": "duplicate rfid clone",
            },
            {
                "id": 503,
                "RFID": "",
                "filamentVendor": "Generic",
                "filamentType": "PETG",
                "filamentName": "Generic PETG",
                "color": "0044FF",
                "netWeight": 900,
                "totalNetWeight": 1000,
                "note": "",
            },
        ]
        deleted_ids: list[int] = []
        post_calls: list[dict[str, Any]] = []

        async def fake_fetch(token, region="global", client=None):
            return [dict(h) for h in cloud_store if h["id"] not in deleted_ids]

        async def fake_delete(token, cid, region="global", client=None, **kwargs):
            deleted_ids.append(int(cid))
            return True, "deleted_path"

        fake_put_resp = SimpleNamespace(status_code=200, content=b"{}", text="{}", json=lambda: {})

        async def fake_post(url, headers=None, json=None):
            post_calls.append(json)
            new_id = 600 + len(post_calls)
            # Simulate Bambu stripping `note` on POST response!
            cloud_store.append({
                "id": new_id,
                "RFID": json.get("RFID", ""),
                "filamentVendor": json.get("filamentVendor", "Generic"),
                "filamentType": json.get("filamentType", "PLA"),
                "filamentName": json.get("filamentName", "PLA"),
                "color": json.get("color", "FFFFFF"),
                "netWeight": json.get("netWeight", 1000),
                "totalNetWeight": json.get("totalNetWeight", 1000),
                "note": "",
            })
            return SimpleNamespace(status_code=200, content=b'{"message":"ok"}', text='{"message":"ok"}', json=lambda: {"message": "ok"})

        fake_client = AsyncMock()
        fake_client.put = AsyncMock(return_value=fake_put_resp)
        fake_client.post = AsyncMock(side_effect=fake_post)
        fake_client.__aenter__ = AsyncMock(return_value=fake_client)
        fake_client.__aexit__ = AsyncMock(return_value=None)

        with (
            patch.object(bambu_cloud, "fetch_cloud_filament_v2", side_effect=fake_fetch),
            patch.object(bambu_cloud, "delete_cloud_filament_v2", side_effect=fake_delete),
            patch("backend.bambu_cloud.httpx.AsyncClient", return_value=fake_client),
        ):
            r1 = await bambu_cloud.sync_cloud_filament_manager(force=True)
            assert r1["ok"] is True
            assert r1["imported"] == 0  # Neither duplicate #502 nor relinked #503 created duplicates!
            assert 502 in deleted_ids  # Duplicate cloud RFID entry was cleaned up!
            assert len(post_calls) == 0  # No duplicate POSTs!

            # Run a second and third sync -> completely idempotent
            r2 = await bambu_cloud.sync_cloud_filament_manager(force=False)
            r3 = await bambu_cloud.sync_cloud_filament_manager(force=False)
            assert r2["imported"] == 0 and r3["imported"] == 0
            assert len(post_calls) == 0

            # Now add a brand new local spool and verify POST -> stripped-note follow-up GET links cloud_spool_id cleanly
            conn2 = await db.get_db()
            try:
                await conn2.execute(
                    "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used) "
                    "VALUES ('Polymaker', 'TPU', '95A', 'Red', 'FF1111FF', 1000, 195, 50)"
                )
                await conn2.commit()
            finally:
                await conn2.close()

            r4 = await bambu_cloud.sync_cloud_filament_manager(force=False)
            assert r4["ok"] is True and r4["created"] == 1
            r5 = await bambu_cloud.sync_cloud_filament_manager(force=False)
            assert r5["ok"] is True and r5["created"] == 0 and r5["imported"] == 0

            conn3 = await db.get_db()
            try:
                cur_cnt = await conn3.execute("SELECT COUNT(*) AS c FROM spools WHERE archived = 0")
                assert int((await cur_cnt.fetchone())["c"]) == 3
                cur_tpu = await conn3.execute("SELECT cloud_spool_id FROM spools WHERE material = 'TPU'")
                assert int((await cur_tpu.fetchone())["cloud_spool_id"]) == 601
            finally:
                await conn3.close()

    _run(scenario())


# =============================================================================
# 10. Bidirectional PC <-> Android filament drying state sync (e.g. TPU)
# =============================================================================


def test_10_tpu_dryer_sync_between_android_and_pc_idempotent(monkeypatch, tmp_path):
    _isolate_db(monkeypatch, tmp_path)
    from backend import db
    from backend.main import app, hub

    with TestClient(app) as client:
        # Create a TPU spool with client_uuid
        r_sp = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "TPU",
                "subtype": "95A HF",
                "color_name": "Black",
                "rgba": "111111FF",
                "label_weight": 1000,
                "core_weight": 250,
                "client_uuid": "uuid-tpu-sync-001",
            },
        )
        assert r_sp.status_code == 200
        sp_id = int(r_sp.json()["id"])

        ws_events: list[dict[str, Any]] = []
        orig_raw = hub.broadcast_raw

        async def cap_raw(msg):
            ws_events.append(msg)
            return await orig_raw(msg)

        monkeypatch.setattr(hub, "broadcast_raw", cap_raw)

        # 1) Android starts drying TPU via /api/mobile/sync-ops (even if spool_id=0, resolved via client_uuid!)
        now_dt = datetime.now(timezone.utc)
        started_iso = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        until_iso = (now_dt + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")
        r_ops = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "mob-dry-tpu-1",
                        "ts": now_dt.isoformat(),
                        "kind": "dryer_start",
                        "spool_id": 0,
                        "client_uuid": "uuid-tpu-sync-001",
                        "duration_hours": 8,
                        "target_temp_c": 55,
                        "started_at": started_iso,
                        "drying_until": until_iso,
                    }
                ]
            },
        )
        assert r_ops.status_code == 200
        assert r_ops.json()["applied"] == 1

        # Verify PC dashboard, /api/dryers/active, mobile bundle, and WS event all reflect TPU drying immediately!
        assert any(e.get("type") == "dryer_updated" and e.get("spool_id") == sp_id and e.get("action") == "start" for e in ws_events)

        act = client.get("/api/dryers/active").json()
        assert len(act["active_dryers"]) == 1
        assert act["active_dryers"][0]["spool_id"] == sp_id
        assert act["active_dryers"][0]["material"] == "TPU"
        assert act["active_dryers"][0]["drying_target_temp"] == 55
        assert act["active_dryers"][0]["drying_until"] == until_iso

        dash_sp = next(s for s in client.get("/api/dashboard").json()["spools"] if s["id"] == sp_id)
        assert dash_sp["drying_until"] == until_iso
        assert dash_sp["drying"]["is_drying"] is True

        # 2) Duplicate start call (e.g. second tap / retry) is idempotent — keeps canonical timer without resetting!
        r_dup = client.post(
            f"/api/spools/{sp_id}/dryer/start",
            json={"duration_hours": 8, "target_temp_c": 55, "started_at": started_iso, "drying_until": until_iso},
        )
        assert r_dup.status_code == 200
        assert r_dup.json()["drying_until"] == until_iso

        # 3) Stop & complete from PC propagates cleanly to /api/dryers/active & /api/mobile/bundle
        r_stop = client.post(f"/api/spools/{sp_id}/dryer/stop", json={"complete": True})
        assert r_stop.status_code == 200
        assert r_stop.json()["drying_until"] is None
        assert client.get("/api/dryers/active").json()["active_dryers"] == []
        assert any(e.get("type") == "dryer_updated" and e.get("spool_id") == sp_id and e.get("action") == "stop" for e in ws_events)


# =============================================================================
# 11. End G-code generator fixes (A1 / A1 mini: no yo-yo, AMS unload opt, F18000, Z clamp, dedup M104/M140)
# =============================================================================


FACTORY_A1M_END_GCODE = """;===== date: 20260513 =====================
G392 S0
M400 ; wait for buffer to clear
G92 E0 ; zero the extruder
G90
G1 Z{max_layer_z + 0.4} F900 ; lower z a little
G1 X0 Y{first_layer_center_no_wipe_tower[1]} F18000 ; move to safe pos
G1 X-13.0 F3000 ; move to safe pos

M140 S0 ; turn off bed
M106 S0 ; turn off fan

; pull back filament to AMS
M620 S255
G1 X181 F12000
T255
G1 X0 F18000
G1 X-13.0 F3000
G1 X0 F18000 ; wipe
M621 S255

M104 S0 ; turn off hotend

M400 ; wait all motion done
M17 S
M17 Z0.4 ; lower z motor current to reduce impact if there is something in the bottom
{if (max_layer_z + 100.0) < 180}
    G1 Z{max_layer_z + 100.0} F600
    G1 Z{max_layer_z +98.0}
{else}
    G1 Z180 F600
    G1 Z180
{endif}
M400 P100
M17 R ; restore z current

G90
G1 X-13 Y180 F3600

G91
G1 Z-1 F600
G90
M83

M220 S100  ; Reset feedrate magnitude
M201.2 K1.0 ; Reset acc magnitude
M73.2   R1.0 ;Reset left time magnitude
M1002 set_gcode_claim_speed_level : 0

;=====printer finish  sound=========
M17
M400 S1
M1006 W
;=====printer finish  sound=========
M400 S1
M18 X Y Z
"""


def test_11_end_gcode_no_yoyo_ams_unload_skip_wiper_f18000_z_clamp_and_dedup(monkeypatch, tmp_path):
    _isolate_db(monkeypatch, tmp_path)
    from backend.gcode_studio import wizard_engine as wiz
    from backend.main import app

    fake_tpl = {
        "setting_id": "GM_A1M",
        "machine_start_gcode": "G28\nG29.2 S1\nM620 S0\nM621 S0\n",
        "machine_end_gcode": FACTORY_A1M_END_GCODE,
        "time_lapse_gcode": "",
    }

    with patch.object(wiz, "load_printer_templates", return_value=fake_tpl):
        # 1) With Unified Post-Print Cooling + Anti-Ooze + disable_ams_auto_unload=True
        cfg = wiz.WizardConfig(
            base_printer="Bambu Lab A1 mini 0.4 nozzle",
            ams_unload_end=True,  # overridden by disable_ams_auto_unload=True
            anti_ooze_tip=True,
            wait_bed_cool=True,
            wait_bed_cool_temp="39",
            present_print=False,
        )
        res = wiz.build_wizard_gcodes(cfg, disable_ams_auto_unload=True)
        eg = res["machine_end_gcode"]

        # No factory yo-yo parking block before Unified Post-Print Cooling
        assert "M17 Z0.4" not in eg
        assert "G1 Z{max_layer_z + 100.0} F600" not in eg
        assert "G1 X-13 Y180 F3600" not in eg
        assert "G1 Z-1 F600" not in eg
        assert "; (Preset) Unified Post-Print Cooling" in eg

        # Parameter resets MUST be preserved!
        assert "M220 S100" in eg
        assert "M201.2 K1.0" in eg
        assert "M73.2   R1.0" in eg
        assert "M1002 set_gcode_claim_speed_level : 0" in eg

        # AMS cut & retract skipped when disable_ams_auto_unload is ON, keeping Anti-Ooze + chute wipe + M104 S0
        assert "M620 S255" not in eg
        assert "G1 X181 F12000" not in eg
        assert "T255" not in eg
        assert "M621 S255" not in eg
        assert "G1 E-3.0 F600" in eg
        assert "M104 S0" in eg

        # Anti-Ooze 3/3 wiper speed reduced from F30000 to F18000
        assert "F30000" not in eg
        assert "G1 X0 F18000" in eg

        # Initial Z move clamped to min(max_layer_z + 0.4, 180.0)
        assert "G1 Z{min(max_layer_z + 0.4, 180.0)} F900" in eg
        assert "G1 Z{max_layer_z + 0.4} F900" not in eg

        # No consecutive duplicate M104 S0 or M140 S0 lines
        non_empty_cmds = [
            ln.split(";", 1)[0].strip().upper()
            for ln in eg.splitlines()
            if ln.strip() and not ln.strip().startswith(";")
        ]
        for prev_c, cur_c in zip(non_empty_cmds, non_empty_cmds[1:]):
            assert not (prev_c == cur_c and cur_c in ("M104 S0", "M140 S0")), f"Consecutive duplicate {cur_c}"

        # 2) Verify /api/gcode-studio/wizard/preview automatically links to global setting `disable_ams_auto_unload`!
        with TestClient(app) as client:
            client.patch("/api/settings", json={"disable_ams_auto_unload": True})
            r_prev = client.post(
                "/api/gcode-studio/wizard/preview",
                json={
                    "config": {
                        "base_printer": "Bambu Lab A1 mini 0.4 nozzle",
                        "ams_unload_end": True,
                        "anti_ooze_tip": True,
                        "wait_bed_cool": True,
                    }
                },
            )
            assert r_prev.status_code == 200
            prev_eg = r_prev.json()["machine_end_gcode"]
            assert "M620 S255" not in prev_eg
            assert "T255" not in prev_eg
            assert "M17 Z0.4" not in prev_eg
            assert "F30000" not in prev_eg
            assert "G1 Z{min(max_layer_z + 0.4, 180.0)} F900" in prev_eg
