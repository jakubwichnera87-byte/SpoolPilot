"""Regression tests for SpoolPilot v8.3.28 deep bug-hunt fixes."""

from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.backup_sync import _import_json_bundle_sync, restore_backup_from_bytes_or_path
from backend.burn_rate import _norm_mat, enrich_spools_with_burn_rate
from backend.drivers.base import normalize_host_and_base_url
from backend.notifier import get_material_drying_preset
from backend.preflight_and_spoolman import (
    _parse_spoolman_item,
    parse_spoolman_csv_bytes,
    run_preflight_check_3mf,
)
from backend.smart_plug import SmartPlugManager
from backend.threemf import parse_3mf_file


def test_material_drying_and_burn_rate_token_boundaries():
    # "PASTEL PLA" must NEVER match "PA" (80°C Nylon drying melts PLA!)
    pastel = get_material_drying_preset("PASTEL PLA")
    assert pastel["temp_c"] == 50
    assert pastel["hygroscopic"] is False

    # Engineering hygroscopic filaments must match their real high-temp presets
    ppa = get_material_drying_preset("PPA-CF")
    assert ppa["temp_c"] == 100 and ppa["hygroscopic"] is True
    pet_cf = get_material_drying_preset("PET-CF")
    assert pet_cf["temp_c"] == 80 and pet_cf["hygroscopic"] is True
    pa6 = get_material_drying_preset("PA6-CF")
    assert pa6["temp_c"] == 80 and pa6["hygroscopic"] is True

    # Burn-rate material family normalization must use token boundaries
    assert _norm_mat("PASTEL PLA") == "PLA"
    assert _norm_mat("SPACE GRAY PLA") == "PLA"
    assert _norm_mat("TRANSPARENT PLA") == "PLA"
    assert _norm_mat("PCTG") == "PCTG"
    assert _norm_mat("PET-G") == "PETG"
    assert _norm_mat("PA6-CF") == "PA"


def test_normalize_host_and_base_url_reverse_proxy_bad_port_and_ipv6():
    # Reverse-proxied Moonraker subpath keeps port 80 instead of injecting :7125
    h1, p1, b1 = normalize_host_and_base_url("http://192.168.1.50/moonraker", 0, 7125)
    assert (h1, p1, b1) == ("192.168.1.50", 80, "http://192.168.1.50/moonraker")

    # Invalid port string must not crash with ValueError
    h2, p2, b2 = normalize_host_and_base_url("http://192.168.1.50:abc", 0, 7125)
    assert h2 == "192.168.1.50"
    assert p2 == 7125
    assert b2 == "http://192.168.1.50:7125"

    # IPv6 hosts must stay bracketed in URLs
    h3, p3, b3 = normalize_host_and_base_url("http://[::1]:7125", 0, 7125)
    assert h3 == "::1"
    assert p3 == 7125
    assert b3 == "http://[::1]:7125"


def test_multifilament_3mf_gcode_fallback_parses_all_slots(tmp_path: Path):
    zpath = tmp_path / "multi_no_slice_info.3mf"
    gcode = (
        "; total layer number: 50\n"
        "; total filament weight [g] : 15.50,24.50\n"
        "; filament used [g] = 15.50, 24.50\n"
        "; filament_type = PLA;PETG\n"
        "; filament_colour = #FF0000;#00FF00\n"
        "G28\n"
    )
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode)

    parsed = parse_3mf_file(zpath)
    assert len(parsed.slots) == 2
    assert parsed.total_grams == pytest.approx(40.0, abs=0.05)

    # Pre-flight must see both PLA (slot 1) and PETG (slot 2) and flag shortage when slot 2 is empty
    slots_view = [
        {"spool": {"id": 1, "brand": "Bambu", "material": "PLA", "color_name": "Red", "hex": "#FF0000", "remaining_g": 500.0}},
        {"spool": None},
    ]
    spools = [slots_view[0]["spool"]]
    pf = run_preflight_check_3mf(zpath, "multi.3mf", slots_view=slots_view, spools=spools)
    assert pf["ready"] is False
    assert len(pf["filaments"]) == 2
    assert pf["filaments"][0]["material"] == "PLA"
    assert pf["filaments"][1]["material"] == "PETG"
    assert pf["filaments"][1]["required_grams"] == pytest.approx(24.5, abs=0.05)


def test_spoolman_csv_blank_rows_refill_tare_and_partial_price():
    csv_bytes = b"id,filament.material,filament.name\n1,PETG,Red\n,,\n   , , \n"
    parsed_csv = parse_spoolman_csv_bytes(csv_bytes)
    assert len(parsed_csv) == 1
    assert parsed_csv[0]["material"] == "PETG"

    # Partial spool (500g initial) inheriting full filament.price (100 PLN for 1000g) + 0g refill tare
    item = _parse_spoolman_item(
        {
            "id": 42,
            "initial_weight": 500,
            "remaining_weight": 400,
            "spool_weight": 0.0,
            "price": None,
            "filament": {"material": "PLA", "name": "Matte Black", "weight": 1000, "price": 100.0, "spool_weight": 0.0},
        }
    )
    assert item is not None
    assert item["core_weight"] == 0.0
    assert item["cost_per_kg"] == pytest.approx(100.0, abs=0.01)


@pytest.mark.asyncio
async def test_tasmota_power1_and_http_prefix_normalization():
    mgr = SmartPlugManager()
    assert mgr._http_base("192.168.1.50") == "http://192.168.1.50"
    assert mgr._http_base("http://192.168.1.50/") == "http://192.168.1.50"

    class _FakeResp:
        status_code = 200
        def raise_for_status(self): pass
        def json(self):
            return {
                "StatusSTS": {"POWER1": "OFF"},
                "StatusSNS": {"ENERGY": {"Power": 0.0, "Voltage": 231.0, "Today": 0.12}},
            }

    fake_client = AsyncMock()
    fake_client.__aenter__.return_value.get = AsyncMock(return_value=_FakeResp())
    with patch("backend.smart_plug.httpx.AsyncClient", return_value=fake_client):
        res = await mgr._poll_tasmota("http://192.168.1.50")
    assert res["is_on"] is False
    called_url = fake_client.__aenter__.return_value.get.call_args[0][0]
    assert called_url == "http://192.168.1.50/cm"


def test_printer_api_key_preserved_and_delete_print_restores_json_breakdown_and_mobile_validation(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        # 1. Create PrusaLink printer with an api_key, then update name with blank api_key -> api_key must stay!
        r_add = client.post(
            "/api/printers",
            json={
                "name": "Prusa MK4S",
                "driver_type": "prusalink",
                "ip_address": "192.168.1.77",
                "port": 80,
                "api_key": "secret-prusa-key-123",
                "model": "Prusa MK4S",
                "set_active": True,
            },
        )
        assert r_add.status_code == 200
        pid = r_add.json()["id"]

        r_upd = client.put("/api/printer", json={"name": "Prusa MK4S Renamed", "api_key": ""})
        assert r_upd.status_code == 200

        conn = sqlite3.connect(str(tmp_path / "bambuspool.db"))
        try:
            saved_key = conn.execute("SELECT api_key FROM printers WHERE id = ?", (pid,)).fetchone()[0]
        finally:
            conn.close()
        assert saved_key == "secret-prusa-key-123"

        # 2. JSON backup restore with empty string optional fields + prints-only restore does not duplicate usage logs
        bundle = {
            "spools": [
                {
                    "id": 10,
                    "brand": "Bambu Lab",
                    "material": "PLA",
                    "color_name": "White",
                    "rgba": "FFFFFFFF",
                    "label_weight": 1000,
                    "weight_used": 100.0,
                    "nozzle_temp": "",
                    "bed_temp": "60.0",
                    "dry_interval_days": "30.0",
                }
            ],
            "prints": [
                {
                    "title": "Bench Restored",
                    "status": "completed",
                    "filament_grams": 25.0,
                    "grams_deducted": 1,
                    "slot_breakdown": [{"spool_id": 10, "grams": 25.0}],
                }
            ],
        }
        res_imp = _import_json_bundle_sync(json.dumps(bundle).encode("utf-8"), tmp_path / "bambuspool.db")
        assert res_imp["ok"] is True

        # Verify diameter_mm defaulted to 1.75 & delete_print restores grams even if spool_usage_logs is cleared
        conn = sqlite3.connect(str(tmp_path / "bambuspool.db"))
        try:
            diam = conn.execute("SELECT diameter_mm FROM spools WHERE id = 10").fetchone()[0]
            assert diam == pytest.approx(1.75)
            pr_id = conn.execute("SELECT id FROM prints WHERE title = 'Bench Restored'").fetchone()[0]
            conn.execute("DELETE FROM spool_usage_logs")
            conn.commit()
        finally:
            conn.close()

        r_del = client.delete(f"/api/prints/{pr_id}?restore_grams=true")
        assert r_del.status_code == 200
        conn = sqlite3.connect(str(tmp_path / "bambuspool.db"))
        try:
            wu_after = conn.execute("SELECT weight_used FROM spools WHERE id = 10").fetchone()[0]
        finally:
            conn.close()
        assert wu_after == pytest.approx(75.0, abs=0.05)

        # 3. Mobile sync-ops ValidationError must be classified as rejected_op_ids (not failed_op_ids retry loop)
        r_sync = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "bad_op_val_1",
                        "kind": "spool_create",
                        "spool_data": {"brand": "Test", "material": "PLA", "nozzle_temp": 99999},
                    }
                ]
            },
        )
        assert r_sync.status_code == 200
        body = r_sync.json()
        assert "bad_op_val_1" in body["rejected_op_ids"]
        assert "bad_op_val_1" not in body["failed_op_ids"]
