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


def test_settings_summary_filters_unused_filament_slots(tmp_path: Path) -> None:
    """Only tools that actually extruded (>0.1 mm) should appear in filament_profiles and nozzle_temps."""
    gcode = """; CONFIG_BLOCK_START
; print_settings_id = 0.20mm Standard @BBL A1M
; filament_settings_id = "Bambu PETG Basic @BBL A1M 0.4 nozzle";"Bambu PLA Basic @BBL A1M 0.4 nozzle";"Bambu PLA Basic @BBL A1M 0.4 nozzle";"Bambu PLA Basic @BBL A1M 0.4 nozzle"
; nozzle_temperature = 245,220,220,220
; layer_height = 0.2
; wall_loops = 3
; sparse_infill_density = 25%
; sparse_infill_pattern = crosshatch
; enable_support = 1
; support_type = tree(auto)
; brim_type = auto_brim
; CONFIG_BLOCK_END
M83
T1
; CHANGE_LAYER
M73 L1
; start printing object, unique label id: 1
G1 X10 E25.0
; stop printing object, unique label id: 1
"""
    f = tmp_path / "single_pla.gcode.3mf"
    with zipfile.ZipFile(f, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode)

    ga = analyze_gcode_in_3mf(f, 1)
    assert ga is not None
    summary = settings_summary(ga)
    assert summary["filament_profiles"] == ["Bambu PLA Basic @BBL A1M 0.4 nozzle"]
    assert summary["nozzle_temps"] == "220"
    assert summary["walls"] == "3"
    assert summary["infill"] == "25%"


def test_settings_summary_keeps_multimaterial_and_empty_tool_fallback() -> None:
    """Multi-material prints keep all used tools; config-only G-code falls back to deduplicated list."""
    ga_multi = GcodeAnalysis(
        mm_layer_tool={1: {0: 12.0, 1: 30.0}},
        settings={
            "filament_settings_id": '"Bambu PETG Basic @BBL A1M";"Bambu PLA Basic @BBL A1M";"Bambu PLA Basic @BBL A1M"',
            "nozzle_temperature": "245,220,220",
        },
    )
    s_multi = settings_summary(ga_multi)
    assert s_multi["filament_profiles"] == ["Bambu PETG Basic @BBL A1M", "Bambu PLA Basic @BBL A1M"]
    assert s_multi["nozzle_temps"] == "245 / 220"

    ga_empty = GcodeAnalysis(
        settings={
            "filament_settings_id": '"Bambu PLA Basic";"Bambu PLA Basic"',
            "nozzle_temperature": "220,220",
        },
    )
    s_empty = settings_summary(ga_empty)
    assert s_empty["filament_profiles"] == ["Bambu PLA Basic"]
    assert s_empty["nozzle_temps"] == "220"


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


def test_android_print_detail_discrepancies_and_vpn_badge() -> None:
    """Verify all 5 screenshot discrepancies are resolved on Android 390px viewport."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    sample_print = {
        "id": 999,
        "title": "Mechanical Counter - all printed parts!",
        "status": "completed",
        "duration_seconds": 6660,
        "filament_grams": 61.9,
        "filament_type": "PLA",
        "filament_cost_pln": 4.95,
        "energy_cost_pln": 0.13,
        "total_cost_pln": 5.08,
        "completed_at": "2026-12-01 20:00:00",
        "notes": "Profil: 0.2mm layer, 2 walls, 15% infill • Źródło: slicer • Stół: textured plate",
        "slot_breakdown": [
            {
                "slot_label": "A1",
                "spool_name": "Bambu Lab PLA Basic Czarny (A1)",
                "filament_type": "PLA",
                "color": "#000000",
                "grams": 61.9,
                "cost_pln": 4.95,
            }
        ],
        "settings": {
            "print_profile": "0.20mm Standard @BBL A1M",
            "layer_height": "0.2",
            "walls": "3",
            "top_layers": "5",
            "bottom_layers": "3",
            "infill": "25%",
            "infill_pattern": "crosshatch",
            "supports": "tree(auto)",
            "brim": "auto_brim",
            "bed": "Textured PEI Plate",
            "nozzle": "0.4",
            "nozzle_temps": "245,220,220,220",
            "seam": "aligned",
            "filament_profiles": [
                "Bambu PETG Basic @BBL A1M 0.4 nozzle",
                "Bambu PLA Basic @BBL A1M 0.4 nozzle",
                "Bambu PLA Basic @BBL A1M 0.4 nozzle",
                "Bambu PLA Basic @BBL A1M 0.4 nozzle",
            ],
        },
        "objects": [
            {"id": 1, "name": "mechanical-counter-v2.stl", "grams": 23.4},
            {"id": 2, "name": "mechanical-counter-v2.stl", "grams": 21.9},
        ],
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.add_init_script("localStorage.setItem('mob_lang', 'en');")
        page.goto(f"file://{ANDROID_HTML}", wait_until="domcontentloaded")

        # 1) Print Detail modal with real .3mf settings + legacy Polish cloud note + legacy 4-slot settings
        res = page.evaluate(
            """(sample) => {
                lastFilteredPrints = [sample];
                openPrintDetailSheet(0);
                const modal = document.getElementById('print-detail-modal');
                const body = document.getElementById('pd-body');
                const cards = [...body.querySelectorAll('.card')];
                const overflowPx = cards.reduce((mx, c) => Math.max(mx, c.scrollWidth - c.clientWidth), 0);
                const text = body.innerText || '';

                // Also test note localization when settings are absent
                const fallbackNote = formatMobPrintNotes(sample.notes, false);

                // Also test VPN badge when on 5G + VPN with PC offline
                const origGetNet = Bridge.getNetworkMode;
                Bridge.getNetworkMode = () => 'vpn';
                lastActiveConnMode = 'standalone';
                store.conn_mode = 'auto';
                updateNetworkBadge();
                const vpnBadge = document.getElementById('net-pill')?.textContent || '';
                Bridge.getNetworkMode = origGetNet;

                return {
                    visible: !modal.classList.contains('hidden'),
                    overflowPx,
                    text,
                    fallbackNote,
                    vpnBadge,
                };
            }""",
            sample_print,
        )
        browser.close()

    assert res["visible"] is True
    assert res["overflowPx"] <= 1, f"Card overflowed horizontally by {res['overflowPx']}px"
    # Conflicting stale MakerWorld note hidden when real .3mf settings exist, and zero Polish leaks
    assert "2 walls, 15% infill" not in res["text"]
    assert "Źródło:" not in res["text"]
    assert "Stół:" not in res["text"]
    assert "Profil:" not in res["text"]
    # Unused PETG / 245°C filtered out; clean PLA profile + 220°C shown
    assert "PETG" not in res["text"]
    assert "245" not in res["text"]
    assert "@BBL A1M 0.4 nozzle" not in res["text"]
    assert "220°C" in res["text"]
    assert "Bambu PLA Basic" in res["text"]
    # Supports / brim / waste gram delta clearly accounts for 61.9 - (23.4 + 21.9) = +16.6 g
    assert "Supports / brim / waste • +16.6 g" in res["text"]
    # Legacy cloud note localized cleanly in EN when settings are absent
    assert res["fallbackNote"] == "MakerWorld: 0.2mm layer, 2 walls, 15% infill • Source: slicer • Plate: textured plate"
    # VPN Standalone pill shown instead of misleading Wi-Fi Standalone
    assert "VPN Standalone" in res["vpnBadge"]
