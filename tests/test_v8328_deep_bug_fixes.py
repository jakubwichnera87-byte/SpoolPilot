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
from backend.preflight_and_spoolman import _parse_spoolman_item, parse_spoolman_csv_bytes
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




