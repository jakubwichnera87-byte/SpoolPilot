"""Regression tests for v8.3.16+ deep audit fixes (security, accounting, drivers, backup restore, burn rate, AI Guard)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from backend import db as db_mod
from backend import main as main_mod
from backend.backup_sync import restore_backup_from_bytes_or_path
from backend.burn_rate import enrich_spools_with_burn_rate
from backend.drivers.filament_math import MATERIAL_DENSITY_G_CM3, get_material_density


def test_filament_math_token_boundaries_avoid_false_pp_pa_matches() -> None:
    assert get_material_density("Support for PLA") == 1.24
    assert get_material_density("PASTEL") == 1.24
    assert get_material_density("SPARKLE") == 1.24
    assert get_material_density("PA-CF") == MATERIAL_DENSITY_G_CM3["PA-CF"]
    assert get_material_density("PA6-CF") == MATERIAL_DENSITY_G_CM3["PA6-CF"]
    assert get_material_density("PP") == 0.90
    assert get_material_density("Bambu PETG-HF") == MATERIAL_DENSITY_G_CM3["PETG"]


@pytest.mark.asyncio
async def test_lan_backup_endpoints_redact_and_block_unauthenticated_clients(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    await db_mod.init_db()

    conn = await db_mod.get_db()
    try:
        await db_mod.set_setting(conn, "bambu_cloud_token", "super-secret-cloud-token")
        await db_mod.set_setting(conn, "mobile_pair_token", "valid-pair-token-xyz")
        await conn.execute(
            "INSERT INTO printers (name, serial_number, ip_address, access_code, api_key, driver_type, is_active) "
            "VALUES ('A1', 'SN123', '192.168.1.50', '87654321', 'secret-api-key', 'bambu', 1)"
        )
        await conn.commit()
    finally:
        await conn.close()

    # Simulate non-loopback LAN client
    monkeypatch.setattr(main_mod, "_is_local_request", lambda _req: False)
    transport = httpx.ASGITransport(app=main_mod.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://192.168.1.10:8090") as client:
        # 1. Unauthenticated LAN client blocked from raw SQLite DB download
        r_db = await client.get("/api/backup/download")
        assert r_db.status_code == 403

        # 2. Paired LAN client with Bearer token allowed & temp file cleaned up
        r_db_ok = await client.get("/api/backup/download", headers={"Authorization": "Bearer valid-pair-token-xyz"})
        assert r_db_ok.status_code == 200
        assert r_db_ok.content[:15] == b"SQLite format 3"

        # 3. Unauthenticated LAN client gets redacted JSON export
        r_json = await client.get("/api/backup/export-json")
        assert r_json.status_code == 200
        payload = r_json.json()
        assert payload.get("secrets_redacted") is True
        assert (payload.get("cloud") or {}).get("token", "") == ""
        for pr in payload.get("printers") or []:
            assert pr.get("access_code", "") == ""
            assert pr.get("api_key", "") == ""


@pytest.mark.asyncio
async def test_json_backup_restore_handles_multiple_non_bambu_printers_and_preserves_refill_and_shopping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    await db_mod.init_db()

    bundle = {
        "app_name": "SpoolPilot",
        "backup_version": "8.3.16",
        "printers": [
            {"name": "Voron 2.4", "driver_type": "moonraker", "ip_address": "192.168.1.60", "serial_number": "", "is_active": True},
            {"name": "Prusa MK4S", "driver_type": "prusalink", "ip_address": "192.168.1.61", "serial_number": "", "is_active": False},
        ],
        "spools": [
            {
                "id": 10,
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Basic",
                "color_name": "Black",
                "rgba": "111111FF",
                "label_weight": 1000.0,
                "weight_used": 250.0,
                "is_refill": True,
                "pa_k": 0.025,
                "flow_ratio": 0.98,
                "nozzle_temp": 220,
                "bed_temp": 60,
            }
        ],
        "shopping_items": [
            {"brand": "Bambu Lab", "material": "PETG", "subtype": "Basic", "color_name": "Red", "color_hex": "#e11d48", "is_refill": True, "qty": 2}
        ],
    }

    res = await restore_backup_from_bytes_or_path(raw_bytes=json.dumps(bundle).encode("utf-8"), filename="SpoolPilot_Backup.json")
    assert res["ok"] is True
    assert res["printers"] == 2
    assert res["spools"] == 1

    conn = await db_mod.get_db()
    try:
        sp = dict(await (await conn.execute("SELECT * FROM spools WHERE id = 10")).fetchone())
        assert sp["is_refill"] == 1
        assert abs(float(sp["pa_k"]) - 0.025) < 1e-6
        assert abs(float(sp["flow_ratio"]) - 0.98) < 1e-6
        assert int(sp["nozzle_temp"]) == 220
        sh_rows = await (await conn.execute("SELECT * FROM shopping_list")).fetchall()
        assert len(sh_rows) == 1
        assert sh_rows[0]["color_name"] == "Red"
        assert sh_rows[0]["is_refill"] == 1
        assert sh_rows[0]["qty"] == 2
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_burn_rate_respects_configured_low_spool_threshold(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    await db_mod.init_db()

    conn = await db_mod.get_db()
    try:
        spools = [{"id": 1, "brand": "Bambu", "material": "PLA", "color_name": "White", "remaining_g": 180.0, "label_weight": 1000.0, "weight_used": 820.0, "archived": 0}]
        # Threshold 200g -> 180g should be order_now; threshold 100g -> idle
        res_hi = await enrich_spools_with_burn_rate(conn, [dict(spools[0])], {"low_spool_threshold_g": "200"})
        res_lo = await enrich_spools_with_burn_rate(conn, [dict(spools[0])], {"low_spool_threshold_g": "100"})
        assert res_hi["order_now_count"] == 1
        assert res_lo["order_now_count"] == 0
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_shopping_list_mobile_bundle_sync_and_dedup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    await db_mod.init_db()

    transport = httpx.ASGITransport(app=main_mod.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8090") as client:
        r1 = await client.post("/api/shopping-list", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Bambu Green", "color_hex": "#00AE42", "is_refill": True, "qty": 2,
        })
        assert r1.status_code == 200
        id1 = r1.json()["id"]

        # Identical POST increments qty cleanly instead of duplicating
        r2 = await client.post("/api/shopping-list", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Bambu Green", "color_hex": "#00AE42", "is_refill": True, "qty": 1,
        })
        assert r2.status_code == 200
        assert r2.json()["id"] == id1
        assert r2.json()["qty"] == 3

        # In-place PATCH updates qty and keeps stable item ID
        rp = await client.patch(f"/api/shopping-list/{id1}", json={"qty": 4, "note": "Need for weekend"})
        assert rp.status_code == 200
        assert rp.json()["id"] == id1
        assert rp.json()["qty"] == 4

        # Verify mobile bundle exposes the exact shopping_items list with color hex
        rb = await client.get("/api/mobile/bundle?lang=en")
        assert rb.status_code == 200
        b_items = rb.json().get("shopping_items") or []
        assert len(b_items) == 1
        assert b_items[0]["id"] == id1
        assert b_items[0]["qty"] == 4
        assert b_items[0]["hex"].upper() == "#00AE42"
        assert b_items[0]["note"] == "Need for weekend"


@pytest.mark.asyncio
async def test_skip_object_persistence_and_live_forecast_adjustment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.gcode_analysis import GcodeAnalysis
    from backend.printer_hub import ActivePrintSession, PrinterHub
    from backend.threemf import FilamentSlotEstimate, Parsed3MF

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    await db_mod.init_db()

    # 1. Verify skipped_objects persists across restart and restores exact skip layer
    hub1 = PrinterHub()
    hub1.state["printer_id"] = 1
    sess1 = ActivePrintSession(
        print_db_id=77,
        subtask_name="TwoCubes",
        gcode_file="TwoCubes.gcode.3mf",
        skipped_objects={154: 20},
    )
    await hub1._save_skipped_objects(sess1)

    hub2 = PrinterHub()
    hub2.state["printer_id"] = 1
    restored = await hub2._load_skipped_objects(77, "TwoCubes")
    assert restored == {154: 20}

    # 2. Verify live forecast subtracts skipped object's remaining grams without double-scaling used_so_far_g
    ga = GcodeAnalysis(
        total_layers=100,
        mm_layer_tool={layer: {0: 10.0} for layer in range(1, 101)},  # 1000 mm total = 100.0 g
        obj_layer_tool={154: {layer: {0: 5.0} for layer in range(1, 101)}},  # obj 154 = 50% of every layer
        objects={154: "FailedPart"},
    )
    parsed = Parsed3MF(
        title="TwoCubes",
        total_grams=100.0,
        slots=[FilamentSlotEstimate(slot_id=1, filament_type="PLA", color_hex="#00AE42", used_g=100.0)],
    )
    sess_live = ActivePrintSession(
        print_db_id=77,
        subtask_name="TwoCubes",
        parsed_3mf=parsed,
        gcode=ga,
        skipped_objects={154: 20},  # layers 21..100 of obj 154 skipped -> 80 * 5 = 400 mm = 40.0 g saved!
    )
    monkeypatch.setattr(main_mod.hub, "_active_session", sess_live)
    pr_state = {
        "gcode_state": "RUNNING",
        "progress_pct": 50,
        "current_layer": 51,  # layers 1..50 finished: 20*10 + 30*5 = 350 mm + 0.5*5 (non-skipped on L51) = 352.5 mm -> 35.2 g
        "remaining_minutes": 25,
        "active_slot": {"ams_id": 0, "slot_id": 0},
        "skipped_objects_count": 1,
        "skipped_object_names": ["FailedPart"],
    }
    spools = [{"id": 1, "material": "PLA", "subtype": "Basic", "color_name": "Green", "hex": "#00AE42", "remaining_g": 500.0}]
    slots = [{"ams_id": 0, "slot_id": 0, "spool_id": 1, "spool": spools[0], "title": "A1"}]

    bar = main_mod._compute_active_print_filament(pr_state, slots, spools, lang="en")
    assert bar is not None
    assert bar["estimated_total_g"] == 60.0
    assert bar["skipped_saved_g"] == 40.0
    assert bar["spool_after_g"] == 440.0
    assert abs(bar["used_so_far_g"] - 35.25) <= 0.2
    assert abs(bar["to_use_g"] - 24.75) <= 0.2
    assert bar["skipped_objects_count"] == 1
    assert bar["skipped_object_names"] == ["FailedPart"]

    await hub2._clear_skipped_objects()
    assert await hub2._load_skipped_objects(77, "TwoCubes") == {}


