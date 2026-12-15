"""Regression tests for SpoolPilot v8.3.29 features & deep bug-hunt fixes."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.db import format_spool_display_name, format_spool_filament_label


def test_format_spool_filament_label_and_display_name():
    sp = {
        "brand": "Bambu Lab",
        "material": "PLA",
        "subtype": "Matte",
        "color_name": "Ash Gray",
    }
    assert format_spool_filament_label(sp) == "PLA Matte Ash Gray"
    assert format_spool_display_name(sp) == "Bambu Lab PLA Matte Ash Gray"

    # Must deduplicate if material already contains subtype (e.g. material="PLA Matte", subtype="Matte")
    sp_dup = {
        "brand": "Bambu Lab",
        "material": "PLA Matte",
        "subtype": "Matte",
        "color_name": "Ash Gray",
    }
    assert format_spool_filament_label(sp_dup) == "PLA Matte Ash Gray"
    assert format_spool_display_name(sp_dup) == "Bambu Lab PLA Matte Ash Gray"

    # Must deduplicate if color_name already begins with subtype
    sp_dup2 = {
        "brand": "eSUN",
        "material": "PLA",
        "subtype": "Silk",
        "color_name": "Silk Gold",
    }
    assert format_spool_filament_label(sp_dup2) == "PLA Silk Gold"




def test_pc_and_android_ui_feature_parity_contracts():
    root = Path(__file__).resolve().parent.parent
    pc_html = (root / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (root / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (root / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")

    # Both PC and Android have Drying History pane + delete endpoint hook
    assert "spools-pane-drying" in pc_html
    assert "removeGlobalDryingLog" in pc_js
    assert "mob-spools-dry-pane" in mob_html
    assert "delete_drying_log" in mob_html
    assert "/api/drying-logs/" in mob_html

    # Both PC and Android include all 6 new Bambu Studio tip/guide categories (21 total)
    for key in ("presets_recipes", "nozzles", "filaments_pro", "printers_bambu", "seams_surface", "bambu_workflow"):
        assert f"id: '{key}'" in pc_js or f'id: "{key}"' in pc_js
        assert f'id: "{key}"' in mob_html or f"id: '{key}'" in mob_html

    # Both PC and Android format full filament labels (PLA Matte Ash Gray) in Print History
    assert "filament_label" in pc_js
    assert "formatMobBreakdownFilamentLabel" in mob_html
