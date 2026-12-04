"""Regression tests for SpoolPilot v8.3.27 deep bug-hunt fixes (30 fixes across Backend, PC Frontend, and Android)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from backend import bambu_cloud as bc
from backend.gcode_analysis import GcodeAnalysis, analyze_gcode_in_3mf
from backend.main import _compute_active_print_filament, _next_color_change
from backend.printer_hub import ActivePrintSession
from backend.threemf import FilamentSlotEstimate, Parsed3MF

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_gcode_3mf(tmp_path: Path, gcode_text: str) -> Path:
    p = tmp_path / "test_color.gcode.3mf"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", gcode_text)
    return p


def test_gcode_analysis_implicit_t0_and_early_m73_backfill_and_speed_mode_eta(tmp_path: Path) -> None:
    gcode = "\n".join(
        [
            "M83",
            "M73 L1",
            "G1 X10 Y10 E5.0",
            "T1",
            "M73 R100",
            "G1 X20 Y10 E5.0",
            "M73 L10",
            "M73 R60",
            "G1 X30 Y10 E5.0",
            "T0",
            "M73 L20",
            "M73 R20",
            "G1 X40 Y10 E5.0",
        ]
    )
    ga = analyze_gcode_in_3mf(_make_gcode_3mf(tmp_path, gcode))
    assert ga is not None
    # Implicit T0 extrusion before T1 must not drop the first T1 color change
    assert ga.start_tool == 0
    assert len(ga.color_changes) == 2
    assert ga.color_changes[0]["tool"] == 1
    # Layer-1 change before first M73 R must be backfilled to total slicer remaining (100), not 0!
    assert ga.color_changes[0]["remaining_min"] == 100

    # Sport mode: printer says 40 min left at layer 10 (slicer says 60 min left at layer 10, 20 min at layer 20)
    # Proportional ETA to layer 20 = 40 * (60 - 20) / 60 = 27 min (old subtraction gave 40 - 20 = 20, or 0 in Ludicrous!)
    eta_sport = ga.minutes_until_layer(20, printer_remaining_min=40, cur_layer=10)
    assert eta_sport == 27


def test_next_color_change_preserves_ams_mapping_with_4_loaded_trays_and_ams_ht_label() -> None:
    # 2-color print using slots A2 (tray 1) and AMS HT #1 (tray 128) while all 4 AMS Lite slots are loaded!
    ga = GcodeAnalysis()
    ga.start_tool = 0
    ga.total_layers = 100
    ga.layer_remaining_min = {1: 120, 20: 90, 50: 45}
    parsed = Parsed3MF(
        title="Dual Color HT",
        slots=[
            FilamentSlotEstimate(slot_id=1, used_g=25.0, filament_type="PLA", color_hex="#FFFFFF"),
            FilamentSlotEstimate(slot_id=2, used_g=15.0, filament_type="PETG", color_hex="#FF0000"),
        ],
        total_grams=40.0,
    )
    sess = ActivePrintSession(
        printer_id=1,
        parsed_3mf=parsed,
        gcode=ga,
        ams_mapping=[1, 128],
        color_changes=[{"layer": 50, "tool": 1, "remaining_min": 45}],
    )
    pr_state = {
        "current_layer": 20,
        "total_layers": 100,
        "ams_type": "ams_lite",
        "ams_trays": {
            "0:0": {"tray_type": "PLA", "hex": "#FFFFFF"},
            "0:1": {"tray_type": "PLA", "hex": "#FFFFFF"},
            "0:2": {"tray_type": "PLA", "hex": "#000000"},
            "0:3": {"tray_type": "PETG", "hex": "#FF0000"},
            "128:0": {"tray_type": "PETG", "hex": "#FF0000"},
        },
    }
    ncc = _next_color_change(sess, pr_state, rem_min=60, is_printing=True)
    assert ncc is not None
    # Explicit ams_mapping [1, 128] must NOT be discarded by unused loaded trays!
    assert ncc["start"]["slot_label"] == "A2"
    assert ncc["slot_label"] != "Ext"
    assert "HT" in ncc["slot_label"]
    # Sport mode: rem_min=60 at layer 20 (slicer 90 -> target 45 = half remaining => 30 min)
    assert ncc["minutes"] == 30


def test_active_print_filament_unassigned_ams_slot_does_not_claim_other_slot() -> None:
    pr_state = {
        "gcode_state": "RUNNING",
        "progress_pct": 40,
        "remaining_minutes": 30,
        "current_layer": 20,
        "active_slot": {"ams_id": 0, "slot_id": 2, "label": "A3"},
        "mounted_spool_id": 10,
    }
    slots = [
        {"ams_id": 0, "slot_id": 0, "title": "Slot A1", "spool": {"id": 1, "material": "PLA", "color_name": "White", "remaining_g": 800, "hex": "#FFFFFF"}},
        {"ams_id": 0, "slot_id": 2, "title": "Slot A3", "spool": None},
    ]
    spools = [
        {"id": 1, "material": "PLA", "color_name": "White", "remaining_g": 800, "hex": "#FFFFFF"},
        {"id": 10, "material": "TPU", "color_name": "Black", "remaining_g": 450, "hex": "#111111"},
    ]
    info = _compute_active_print_filament(pr_state, slots, spools, [], lang="en")
    assert info is not None
    assert info["spool_id"] is None
    assert info["slot_label"] == "Slot A3"


def test_bambu_cloud_external_tray_254_vs_253_and_active_print_session_has_printer_id() -> None:
    assert bc.map_cloud_ams_detail({"ams": 254, "amsId": 0, "slotId": 0}) == (255, 0)
    assert bc.map_cloud_ams_detail({"ams": 253, "amsId": 0, "slotId": 0}) == (254, 0)
    sess = ActivePrintSession(printer_id=7, ams_type="ams_pro", avg_watts=120.0)
    assert sess.printer_id == 7
    assert sess.ams_type == "ams_pro"
    assert sess.avg_watts == 120.0


def test_pc_and_android_bugfix_guards_present() -> None:
    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    main_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    svc_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")

    # PC: timeline & job-info anchored outside flex .job-metrics-row, syncBambuCloudCardVisibility, seq guards
    assert 'anchor.closest(".job-metrics-row")' in pc_js
    assert "function syncBambuCloudCardVisibility()" in pc_js
    assert "state._modelSearchSeq" in pc_js
    assert "let layerEtaSeq = 0;" in pc_js
    assert "if (typeof window.setPcModelsSub === \"function\") window.setPcModelsSub(\"search\");" in pc_js

    # Android HTML: fixed openBambuHandyMobile, Tailscale remInp?.value, stopMqtt, customOps retry cap
    assert 'onclick="openBambuHandy()"' not in mob_html
    assert 'onclick="openBambuHandyMobile()"' in mob_html
    assert 'if (remInp?.value) store.remote_base_url = remInp.value.trim().replace(/\\/$/, "");' in mob_html
    assert "Bridge.stopMqtt" in mob_html
    assert "pendingTempCreates" in mob_html

    # Android Java: PUSHALL/wake on resume, stopMqtt(), ACTION_STOP unconditional, idleWatching guards
    assert (
        "PrintProgressService.wakeOrRetryIfOfflineStatic();" in main_java
        or "PrintProgressService.requestPushAllStatic();" in main_java
    )
    assert "public void stopMqtt()" in main_java
    assert "if (idleWatching && inForeground && running) return;" in svc_java
    assert "if (idleWatching) return;" in svc_java
