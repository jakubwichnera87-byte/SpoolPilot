"""v8.3.78 regression tests: Android Self-Calibration Panel + Full-Stack Logic Audit Fixes."""
from __future__ import annotations

import asyncio
import io
import json
import sqlite3
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

import backend.bambu_cloud as bc_mod
import backend.backup_sync as bak_mod
import backend.db as db_mod
import backend.main as main_mod
from backend.bambu_hardware import get_printer_spec
from backend.burn_rate import enrich_spools_with_burn_rate
from backend.gcode_analysis import compute_segmented_used_g
from backend.gcode_studio.engine import (
    _detect_printer_envelope,
    _estimate_preset_cooling_seconds,
    _is_cloud_delete_tombstone,
    apply_presets_to_gcode,
)
from backend.notifier import get_material_drying_preset
from backend.printer_hub import PrinterHub
from backend.threemf import FilamentSlotEstimate, Parsed3MF, compute_partial_slot_grams, extract_color_changes

REPO_ROOT = Path(__file__).resolve().parent.parent


def _setup_isolated_db(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_path = tmp_path / "bambuspool.db"
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "DB_PATH", db_path, raising=False)
    asyncio.run(db_mod.init_db())
    return db_path


# ---------------------------------------------------------------------------
# 1. Android Self-Calibration Panel & Android Audit Fixes
# ---------------------------------------------------------------------------


def test_android_self_calibration_panel_and_fixes_present():
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    mob_gs = (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")
    svc_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")
    act_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")

    # Self-Calibration Panel UI & JS engine on Android
    for marker in (
        'id="st-waste-cal-card"',
        'id="st-waste-cal-status"',
        'id="st-waste-cal-meta"',
        'id="st-waste-cal-badge"',
        'id="st-waste-mult-pct"',
        'id="st-per-print-overhead"',
        'id="st-auto-cal-waste"',
        'id="sm-waste-cal-pill"',
        "function computeSelfCalibratedWastePctMob(",
        "function applyWasteCalibrationToStore(",
        "function refreshMobWasteCalibrationUi(",
        "hdr_waste_cal:",
        "lbl_waste_mult:",
        "lbl_print_overhead:",
        "lbl_auto_cal_waste:",
    ):
        assert marker in mob_html, f"Missing Android self-calibration marker: {marker}"

    # C1: mobCoolBedNow must never reference undeclared getActiveLiveState or nonexistent store.live
    assert "getActiveLiveState" not in mob_html
    assert "store.live.active_bed_cooling" not in mob_html
    assert "live.active_bed_cooling = nextPcCooling" in mob_html

    # C2 & H1: offline customOps retry preservation & 422 batch isolation
    assert "batchNetworkOffline" in mob_html
    assert "queueIdMap" in mob_html and "orderIdMap" in mob_html
    assert "rsStatus === 400 || rsStatus === 422" in mob_html

    # H2: mobRestoreSpool cancels pending spool_finish too
    assert 'op.kind === "spool_delete" || op.kind === "spool_finish"' in mob_html

    # H5: deletePrintMobile tombstones cloud_task_id and cancels offline print_manual
    assert "_temp_print_id: tempId" in mob_html
    assert "store.deleted_cloud_task_ids.push(ctid)" in mob_html

    # Mobile G-code Studio fixes
    assert "ms.wizOverrides = Object.assign({}, parsed.overrides)" in mob_gs
    assert "if (rawVp <= 0) return;" in mob_gs
    assert "c.cool_park_center" in mob_gs

    # Native Java fixes (H3, M2, M4)
    assert "lastNonOfflineState" in svc_java
    assert 'camIntent.setClipData(ClipData.newRawUri("camera_capture", camUri))' in act_java


# ---------------------------------------------------------------------------
# 2. Backend Core Logic Fixes
# ---------------------------------------------------------------------------


def test_skip_object_segmented_used_g_does_not_ratchet_on_repeated_polls():
    snaps = [{"skip_progress": 50.0, "used_at_skip": 50.0, "saved_grams": 20.0}]
    # Poll 1 at 60%: 50 + (80 - 50) * ((60 - 50) / 50) = 56.0 g
    u1, src1 = compute_segmented_used_g(80.0, 60.0, skip_snapshots=snaps, prev_max_used_g=50.0)
    assert src1 == "segmented"
    assert u1 == pytest.approx(56.0)
    # Poll 2..10 still at 60% passing previous max_used_g=56.0 MUST stay at 56.0 g (never ratchet toward 80 g!)
    u2, _ = compute_segmented_used_g(80.0, 60.0, skip_snapshots=snaps, prev_max_used_g=u1)
    u3, _ = compute_segmented_used_g(80.0, 60.0, skip_snapshots=snaps, prev_max_used_g=u2)
    assert u2 == pytest.approx(56.0)
    assert u3 == pytest.approx(56.0)


def test_finish_spool_idempotent_overcount_calibration_and_atomic_undo(tmp_path: Path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(main_mod.app) as client:
        # Set high waste_multiplier_pct = 5.0%
        client.patch("/api/settings", json={"waste_multiplier_pct": 5.0, "auto_calibrate_waste_factor": True})
        # Spool over-counted to 1040 g used on 1000 g spool (-40 g drift on 1040 g -> -3.85% -> must lower waste_pct!)
        sp_id = int(
            client.post(
                "/api/spools",
                json={
                    "brand": "Bambu Lab",
                    "material": "PLA",
                    "color_name": "Black",
                    "label_weight": 1000.0,
                    "weight_used": 1040.0,
                },
            ).json()["id"]
        )
        # Start a dryer timer to ensure finish_spool clears it
        client.post(f"/api/spools/{sp_id}/dryer/start", json={"hours": 4, "temp_c": 50})

        r1 = client.post(f"/api/spools/{sp_id}/finish")
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["waste_calibration"]["updated"] is True
        assert b1["waste_calibration"]["new_waste_pct"] < 5.0
        assert b1["spool"]["drying"]["is_drying"] is False
        assert "undo_snapshot" in b1

        # Second finish call must be idempotent (no second calibration)
        r2 = client.post(f"/api/spools/{sp_id}/finish")
        assert r2.status_code == 200
        assert r2.json().get("already_archived") is True
        assert client.get("/api/dashboard").json()["settings"]["waste_calibration_samples"] == 1

        # Undo finish must cleanly restore weight, unarchive, and revert calibration back to 5.0% & 0 samples
        ru = client.post(f"/api/spools/{sp_id}/undo-finish", json=b1["undo_snapshot"])
        assert ru.status_code == 200
        dash = client.get("/api/dashboard").json()
        assert dash["settings"]["waste_calibration_samples"] == 0
        assert float(dash["settings"]["waste_multiplier_pct"]) == pytest.approx(5.0)
        sp_restored = next(s for s in dash["spools"] if s["id"] == sp_id)
        assert sp_restored["archived"] is False
        assert float(sp_restored["weight_used"]) == pytest.approx(1040.0)




def test_update_spool_manual_weight_edit_resets_drift_and_backdated_manual_print(tmp_path: Path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(main_mod.app) as client:
        sp_id = int(
            client.post(
                "/api/spools",
                json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Blue", "label_weight": 1000.0, "weight_used": 0.0},
            ).json()["id"]
        )
        # Recent print yesterday
        client.post(
            "/api/prints/manual",
            json={"title": "Recent Print", "spool_id": sp_id, "filament_grams": 100.0, "deduct_spool": True, "completed_at": "2026-12-05 12:00:00"},
        )
        # Backdated print 60 days ago must NOT regress last_used_at and must stamp created_at = backdated ts
        client.post(
            "/api/prints/manual",
            json={"title": "Old Print", "spool_id": sp_id, "filament_grams": 50.0, "deduct_spool": True, "completed_at": "2026-10-01 10:00:00"},
        )
        sp_mid = client.get("/api/spools").json()[0]
        assert str(sp_mid["last_used_at"]).startswith("2026-12-05")
        logs = client.get(f"/api/spools/{sp_id}/logs").json()
        old_log = next(l for l in logs if l["print_title"] == "Old Print")
        assert str(old_log["created_at"]).startswith("2026-10-01")

        # Manual weight edit must reset grams_used_since_last_weigh to 0
        assert float(sp_mid["grams_used_since_last_weigh"]) == pytest.approx(150.0)
        client.patch(f"/api/spools/{sp_id}", json={"remaining_g": 700.0})
        sp_after = client.get("/api/spools").json()[0]
        assert float(sp_after["grams_used_since_last_weigh"]) == pytest.approx(0.0)
        assert sp_after["last_weighed_at"] is not None


def test_burn_rate_does_not_dump_archived_spool_usage_onto_new_spool(tmp_path: Path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)

    async def _run():
        conn = await db_mod.get_db()
        try:
            cur1 = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, archived) VALUES ('Bambu Lab', 'PLA', 'Old', 'FFFFFFFF', 1000, 1000, 1)"
            )
            old_sid = cur1.lastrowid
            cur2 = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, archived) VALUES ('Bambu Lab', 'PLA', 'New', '000000FF', 1000, 0, 0)"
            )
            new_sid = cur2.lastrowid
            await conn.execute(
                "INSERT INTO prints (title, status, filament_grams, filament_type, completed_at) VALUES ('Big Job', 'completed', 900.0, 'PLA', datetime('now', '-2 days'))"
            )
            await conn.execute(
                "INSERT INTO spool_usage_logs (spool_id, print_title, grams_used, status, source, created_at) VALUES (?, 'Big Job', 900.0, 'completed', 'lan', datetime('now', '-2 days'))",
                (old_sid,),
            )
            await conn.commit()
            active = [
                {
                    "id": new_sid,
                    "brand": "Bambu Lab",
                    "material": "PLA",
                    "color_name": "New",
                    "label_weight": 1000.0,
                    "weight_used": 0.0,
                    "remaining_g": 1000.0,
                    "archived": False,
                    "assigned_slots": [{"label": "AMS A1"}],
                }
            ]
            await enrich_spools_with_burn_rate(conn, active, {})
            # New spool must NOT inherit the 900 g burned by the archived spool!
            assert float(active[0].get("burn_rate_g_per_day") or 0.0) == pytest.approx(0.0)
        finally:
            await conn.close()

    asyncio.run(_run())




def test_cloud_sync_skips_double_deduct_when_spool_weighed_after_print(tmp_path: Path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)

    async def _run():
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok_test")
            await db_mod.set_setting(conn, "cloud_baseline_task_id", "100")
            cur_p = await conn.execute(
                "INSERT INTO printers (name, ip_address, access_code, serial_number, model, is_active, ams_type) VALUES ('A1M', '127.0.0.1', '12345678', 'SN_W1', 'A1 Mini', 1, 'ams_lite')"
            )
            pid = cur_p.lastrowid
            # Spool was physically weighed at 2026-12-06 12:00:00 (after print finished at 10:00:00)
            cur_s = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, grams_used_since_last_weigh, last_weighed_at) VALUES ('Bambu Lab', 'PLA', 'White', 'FFFFFFFF', 1000.0, 200.0, 0.0, '2026-12-06 12:00:00')"
            )
            sid = cur_s.lastrowid
            await conn.execute("INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (?, 0, 0, ?)", (pid, sid))
            await conn.commit()

            fake_task = {
                "id": 200,
                "deviceId": "SN_W1",
                "title": "Old Cloud Print",
                "status": 2,
                "weight": 150.0,
                "costTime": 3600,
                "startTime": "2026-12-06T09:00:00Z",
                "endTime": "2026-12-06T10:00:00Z",
                "amsDetailMapping": [{"ams": 0, "amsId": 0, "slotId": 0, "filamentType": "PLA", "targetColor": "FFFFFFFF", "weight": 150.0}],
            }
            with patch.object(bc_mod, "fetch_cloud_tasks", new=AsyncMock(return_value={"hits": [fake_task]})):
                await bc_mod.sync_cloud_tasks(conn=conn)

            cur_s2 = await conn.execute("SELECT weight_used, grams_used_since_last_weigh FROM spools WHERE id = ?", (sid,))
            sr = await cur_s2.fetchone()
            assert float(sr["weight_used"]) == pytest.approx(200.0)
            assert float(sr["grams_used_since_last_weigh"]) == pytest.approx(0.0)
        finally:
            await conn.close()

    asyncio.run(_run())


def test_active_bed_cooling_preserves_target_override_across_refresh_prefs(tmp_path: Path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)

    async def _run():
        hub = PrinterHub()
        hub._bed_cooldown_target_override = 28.0
        hub._bed_cooldown_target_c = 28.0
        await hub.refresh_prefs()
        assert hub._bed_cooldown_target_c == pytest.approx(28.0)
        assert hub.state["bed_cooldown_target"] == pytest.approx(28.0)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 3. Drivers, G-code Studio, Backup & Aux Logic Fixes
# ---------------------------------------------------------------------------




def test_json_backup_restore_id_none_before_explicit_id_and_preserves_calibration_and_logs(tmp_path: Path, monkeypatch):
    db_path = _setup_isolated_db(tmp_path, monkeypatch)
    bundle = {
        "printers_list": [
            {"id": None, "name": "Offline Printer", "serial_number": "SN_NONE", "model": "A1 Mini"},
            {"id": 1, "name": "Main Printer", "serial_number": "SN_ONE", "model": "A1", "is_active": True},
        ],
        "spools": [
            {"id": None, "brand": "Generic", "material": "PLA", "color_name": "Auto", "label_weight": 1000, "weight_used": 10},
            {
                "id": 1,
                "brand": "Bambu Lab",
                "material": "PETG",
                "color_name": "Black",
                "label_weight": 1000,
                "weight_used": 320,
                "grams_used_since_last_weigh": 180.5,
                "last_weighed_at": "2026-12-01 10:00:00",
            },
        ],
        "prints": [
            {"id": 99, "printer_id": 1, "title": "Bambuddy Import", "status": "completed", "filament_grams": 45.0, "grams_deducted": 1}
        ],
        "spool_usage_logs": [
            {"spool_id": 1, "print_id": 99, "printer_id": 1, "print_title": "Bambuddy Import", "grams_used": 45.0, "status": "completed", "source": "import"}
        ],
    }
    res = bak_mod._import_json_bundle_sync(json.dumps(bundle).encode("utf-8"), db_path)
    assert res["ok"] is True
    assert res["spools"] == 2
    assert res["prints"] == 1

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        sp1 = conn.execute("SELECT grams_used_since_last_weigh, last_weighed_at FROM spools WHERE id = 1").fetchone()
        assert float(sp1["grams_used_since_last_weigh"]) == pytest.approx(180.5)
        assert sp1["last_weighed_at"] == "2026-12-01 10:00:00"
        ul = conn.execute("SELECT spool_id, print_id, grams_used FROM spool_usage_logs WHERE spool_id = 1").fetchall()
        assert len(ul) == 1
        assert ul[0]["print_id"] is not None
        assert float(ul[0]["grams_used"]) == pytest.approx(45.0)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 4. PC Frontend Audit Fixes
# ---------------------------------------------------------------------------





