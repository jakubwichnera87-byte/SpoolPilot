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
from backend.bambu_studio import inspect_3mf_with_spools
from backend.burn_rate import enrich_spools_with_burn_rate
from backend.gcode_analysis import compute_segmented_used_g
from backend.gcode_studio.engine import (
    _detect_printer_envelope,
    _estimate_preset_cooling_seconds,
    _is_cloud_delete_tombstone,
    apply_presets_to_gcode,
)
from backend.notifier import get_material_drying_preset
from backend.preflight_and_spoolman import run_preflight_check_3mf
from backend.printer_hub import PrinterHub
from backend.slicer_bridge import _default_flow_for_spool
from backend.threemf import FilamentSlotEstimate, Parsed3MF, compute_partial_slot_grams, extract_color_changes

REPO_ROOT = Path(__file__).resolve().parent.parent


def _setup_isolated_db(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_path = tmp_path / "bambuspool.db"
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "DB_PATH", db_path, raising=False)
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda *a, **k: None)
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


def test_complete_queue_item_prevents_double_deduction(tmp_path: Path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(main_mod.app) as client:
        sp_id = int(
            client.post(
                "/api/spools",
                json={"brand": "Bambu Lab", "material": "PLA", "color_name": "Red", "label_weight": 1000.0, "weight_used": 0.0},
            ).json()["id"]
        )
        qid = int(
            client.post(
                "/api/queue",
                json={"title": "Bracket", "estimated_grams": 50.0, "estimated_seconds": 1800, "spool_id": sp_id},
            ).json()["id"]
        )
        r1 = client.post(f"/api/queue/{qid}/complete", json={"delete_from_queue": False, "deduct_spool": True})
        assert r1.status_code == 200
        # Completing the same done item again must return 409 and NOT deduct another 50 g
        r2 = client.post(f"/api/queue/{qid}/complete", json={"delete_from_queue": False, "deduct_spool": True})
        assert r2.status_code == 409
        sp = client.get("/api/spools").json()[0]
        assert float(sp["weight_used"]) == pytest.approx(50.0)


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


def test_preflight_external_spool_not_slot_n_plus_1_and_no_false_incompatible_warnings(tmp_path: Path):
    buf = io.BytesIO()
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<config><plate>
  <metadata key="index" value="1"/>
  <filament id="1" type="PLA" color="#FFFFFF" used_g="50.0" used_m="16.0"/>
  <filament id="2" type="PLA" color="#000000" used_g="50.0" used_m="16.0"/>
</plate></config>"""
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/slice_info.config", xml)
    f3mf = tmp_path / "dual.3mf"
    f3mf.write_bytes(buf.getvalue())

    petg_wet = {"id": 1, "brand": "Bambu", "material": "PETG", "color_name": "Clear", "hex": "#FFFFFF", "remaining_g": 5.0, "drying": {"state": "wet", "needs_drying": True, "label": "Wet"}}
    ext_pla = {"id": 2, "brand": "Bambu", "material": "PLA", "color_name": "Black", "hex": "#000000", "remaining_g": 800.0, "drying": {"state": "dry", "needs_drying": False}}
    shelf_pla = {"id": 3, "brand": "Bambu", "material": "PLA", "color_name": "White", "hex": "#FFFFFF", "remaining_g": 900.0, "drying": {"state": "dry", "needs_drying": False}}

    slots_view = [
        {"ams_id": 0, "slot_id": 0, "is_external": False, "spool": petg_wet},
        {"ams_id": 255, "slot_id": 0, "is_external": True, "spool": ext_pla},
    ]
    res = run_preflight_check_3mf(f3mf, "dual.3mf", slots_view, [petg_wet, ext_pla, shelf_pla])
    # Slot 2 must NOT auto-match external spool as AMS slot 2
    slot2 = next(s for s in res["filaments"] if s["slot_id"] == 2)
    assert slot2["loaded_spool"] is None
    # Slot 1 has incompatible wet 5g PETG -> must NOT emit false shortage/moisture warnings when swapping to shelf PLA
    assert res["risk_warning_count"] == 0
    assert res["moisture_warning_count"] == 0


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


def test_drivers_studio_backup_and_aux_fixes(tmp_path: Path):
    # H2D 325mm Z envelope
    env = _detect_printer_envelope("", "Bambu Lab H2D 0.4 nozzle")
    assert env["is_corexy"] is True
    assert env["max_z"] == pytest.approx(325.0)

    # slow_anneal_cooldown credits 180s (not 480s)
    assert _estimate_preset_cooling_seconds(["slow_anneal_cooldown"]) == 180
    assert _estimate_preset_cooling_seconds(["slow_anneal_cooldown", "wait_bed_cool_39"]) == 300

    # no_prime_line on raw gcode must NEVER emit unexpanded Bambu Studio placeholder
    raw_gc = "; HEADER_BLOCK_START\n; HEADER_BLOCK_END\n; EXECUTABLE_BLOCK_START\n;===== extrude cali test =====\nM109 S220\nG1 X10 Y10 E5\n;===== extrude cali test end =====\n; LAYER_CHANGE\nG1 X50 Y50 E10\n"
    gc_in = tmp_path / "in.gcode"
    gc_out = tmp_path / "out.gcode"
    gc_in.write_text(raw_gc, encoding="utf-8")
    apply_presets_to_gcode(str(gc_in), str(gc_out), ["no_prime_line"])
    out_gc = gc_out.read_text(encoding="utf-8")
    assert "{nozzle_temperature_initial_layer" not in out_gc

    # Cloud tombstone detection
    tomb_json = tmp_path / "dup.json"
    tomb_json.write_text('{"name": "Dup"}', encoding="utf-8")
    tomb_json.with_suffix(".info").write_text("sync_info = delete\nupdated_time = 123\n", encoding="utf-8")
    assert _is_cloud_delete_tombstone(tomb_json) is True

    # threemf ;LAYER_CHANGE (no space) + total_layer_count
    buf = io.BytesIO()
    gcode_txt = (
        "; total_layer_count: 4\n"
        "M83\nT0\n"
        ";LAYER_CHANGE\nG1 X10 Y10 E10.0\n"
        ";LAYER_CHANGE\nT1\nG1 X10 Y10 E10.0\n"
        ";LAYER_CHANGE\nG1 X10 Y10 E10.0\n"
        ";LAYER_CHANGE\nG1 X10 Y10 E10.0\n"
    )
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode_txt)
    p3mf = tmp_path / "nospace.3mf"
    p3mf.write_bytes(buf.getvalue())
    parsed_nospace = Parsed3MF(
        total_grams=40.0,
        slots=[
            FilamentSlotEstimate(slot_id=1, filament_type="PLA", color_hex="#FFFFFF", used_g=20.0),
            FilamentSlotEstimate(slot_id=2, filament_type="PLA", color_hex="#000000", used_g=20.0),
        ],
    )
    partials = compute_partial_slot_grams(p3mf, parsed_nospace, stopped_layer=1, progress_pct=25.0)
    assert partials is not None
    assert partials[1] == pytest.approx(20.0, abs=0.2)
    assert partials[2] == pytest.approx(0.0, abs=0.05)
    cc = extract_color_changes(p3mf)
    assert len(cc) == 1 and cc[0]["layer"] == 2

    # bambu_studio inspect_3mf_with_spools handles free_after_queue_g=None
    buf2 = io.BytesIO()
    xml2 = '<config><plate><metadata key="index" value="1"/><filament id="1" type="PLA" color="#FFFFFF" used_g="20.0" used_m="6.5"/></plate></config>'
    with zipfile.ZipFile(buf2, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/slice_info.config", xml2)
    p3mf2 = tmp_path / "none_free.3mf"
    p3mf2.write_bytes(buf2.getvalue())
    res_insp = inspect_3mf_with_spools(
        p3mf2,
        [{"id": 1, "brand": "Bambu", "material": "PLA", "color_name": "White", "hex": "#FFFFFF", "remaining_g": 500.0, "free_after_queue_g": None}],
        60.0,
    )
    assert res_insp["can_print_now"] is True

    # PETG-HF flow ratio = 0.94
    assert _default_flow_for_spool({"material": "PETG-HF", "subtype": ""}, "PETG-HF", {"flow": 0.95}) == pytest.approx(0.94)

    # TPU95A and TPE hygroscopic high tier
    assert get_material_drying_preset("TPU95A")["hygroscopic"] is True
    assert get_material_drying_preset("TPU95A")["tier"] == "high"
    assert get_material_drying_preset("TPE")["hygroscopic"] is True
    assert get_material_drying_preset("TPE")["tier"] == "high"

    # A1M substring -> A1 Mini
    assert get_printer_spec("Bambu Lab A1M 0.4 nozzle")["model"] == "A1 Mini"
    assert get_printer_spec("@BBL A1M")["model"] == "A1 Mini"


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


def test_pc_frontend_audit_fixes_present():
    gs_js = (REPO_ROOT / "frontend" / "gcode_studio.js").read_text(encoding="utf-8")
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

    # Critical ReferenceError fix in renderAllFilamentsCompareTable
    fn_start = gs_js.index("function renderAllFilamentsCompareTable(")
    fn_end = gs_js.index("\n  function ", fn_start + 10)
    fn_body = gs_js[fn_start:fn_end]
    assert "c.filament_profiles.length" not in fn_body
    assert "${items.length} Filaments vs Official Bambu Studio Specs" in fn_body

    # High & Medium PC frontend fixes
    assert "/undo-finish" in app_js
    assert "run: () => openNewSpoolModal()" in app_js
    assert "state.dashboard?.printers_list" in app_js
    assert "state.dashboard?.printer_config?.printers" not in app_js
    assert "state.dashboard?.printer_config?.active_printer_id" not in app_js
    assert "function toggleWizardDriverFields(drvRaw, preservePort = false)" in app_js
    assert "toggleWizardDriverFields(drv, true);" in app_js
    assert "dry_days_petg_abs: Number($(\"#inp-dry-days-petg\").value)" in app_js
    assert 'if (s.includes("śruby") || s.includes("Z"))' not in app_js
    assert 'const curCode = String(state.dashboard?.settings?.currency || "PLN").toUpperCase()' in app_js


def test_bambu_studio_calibration_import_matches_pla_basic_and_hyphenated_petg_hf(tmp_path):
    from backend.bambu_studio import match_bambu_studio_calibrations_to_spools

    studio_dir = tmp_path / "BambuStudio"
    studio_dir.mkdir(parents=True)
    conf = {
        "calis": [
            {"name": "Bambu PLA Basic", "k_value": 0.021, "flow_ratio": 0.98},
            {"name": "Bambu PETG HF", "k_value": 0.032, "flow_ratio": 0.94},
        ]
    }
    (studio_dir / "BambuStudio.conf").write_text(json.dumps(conf), encoding="utf-8")

    spools = [
        {"id": 1, "brand": "Bambu Lab", "material": "PLA", "subtype": "", "archived": False},
        {"id": 2, "brand": "Bambu Lab", "material": "PETG-HF", "subtype": "", "archived": False},
    ]
    res = match_bambu_studio_calibrations_to_spools(spools, appdata_override=studio_dir)
    by_id = {u["spool_id"]: u for u in res["matched"]}
    assert set(by_id.keys()) == {1, 2}
    assert by_id[1]["flow_ratio"] == 0.98 and by_id[1]["pa_k"] == 0.021
    assert by_id[2]["flow_ratio"] == 0.94 and by_id[2]["pa_k"] == 0.032

