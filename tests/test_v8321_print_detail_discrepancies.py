"""v8.3.21: Regression tests for Print Detail discrepancies (unused slicer slots, stale cloud notes, overflow, supports/brim gram delta, VPN badge)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from backend.bambu_cloud import _extract_cloud_task_rich_fields
from backend.gcode_analysis import GcodeAnalysis, analyze_gcode_in_3mf, settings_summary

REPO_ROOT = Path(__file__).resolve().parents[1]
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"
PC_APP_JS = REPO_ROOT / "frontend" / "app.js"






def test_cloud_task_rich_fields_use_neutral_labels() -> None:
    """Cloud task notes must use neutral MakerWorld/Source/Plate labels instead of misleading Polish Profil/Źródło/Stół."""
    title, url, notes = _extract_cloud_task_rich_fields(
        {
            "designTitle": "Mechanical Counter - all printed parts!",
            "instanceTitle": "0.2mm layer, 2 walls, 15% infill",
            "designId": 12345,
            "createClientType": "slicer",
            "bedType": "textured_plate",
        }
    )
    assert title == "Mechanical Counter - all printed parts!"
    assert url == "https://makerworld.com/en/models/12345"
    assert notes == "MakerWorld: 0.2mm layer, 2 walls, 15% infill • Source: slicer • Plate: textured plate"


def test_v8321_static_parity() -> None:
    """Static verification of v8.3.21 fixes across Android and PC frontend (always runs in CI)."""
    mob = ANDROID_HTML.read_text(encoding="utf-8")
    pc = PC_APP_JS.read_text(encoding="utf-8")
    assert "function formatMobPrintNotes(notes, hasSettings)" in mob
    assert "function mobSlicerRows(st, slotBreakdown)" in mob
    assert "function mobObjectsChips(objs, totalGrams)" in mob
    assert 'else if (m === "vpn")' in mob
    assert "🛡️ VPN Standalone ▾" in mob
    assert "Supports / brim / waste" in mob
    assert "function slicerSettingsRows(st, slotBreakdown)" in pc
    assert "Supports / brim / waste" in pc


