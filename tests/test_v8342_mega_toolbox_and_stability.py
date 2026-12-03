"""Regression tests for v8.3.42 Mega Toolbox & Deep Stability."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
PL_DIACRITICS_RE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")


def test_printer_hub_non_blocking_finalization_releases_mqtt_lock():
    """Slow print finalization must run outside _mqtt_payload_lock so telemetry never stalls."""
    from backend.printer_hub import PrinterHub

    async def _run():
        hub = PrinterHub.__new__(PrinterHub)
        hub._mqtt_payload_locks = {}
        hub._deferred_finalizations = []
        hub._finalizing_tasks = set()
        hub.state = {"job_settings": {"layer_height": 0.2}, "ams_mapping": [0]}
        hub._ams_mapping_from_command = True
        hub._ams_mapping_mono = 123.0
        hub._active_session = SimpleNamespace(task_id="job-42", subtask_name="benchy.3mf", finalized=False, print_db_id=None)
        hub._seen_packets = []

        finalize_started = asyncio.Event()
        release_finalize = asyncio.Event()
        finalized = []

        async def _noop():
            return None

        async def _fake_finalize_detached(sess, outcome):
            finalize_started.set()
            await release_finalize.wait()
            finalized.append((sess.task_id, outcome))

        async def _fake_handle_locked(payload):
            hub._seen_packets.append(payload.get("seq"))
            if payload.get("trigger_finish"):
                await hub._queue_finalize_print_session("success")

        hub._update_active_session_metrics = _noop
        hub._flush_runtime_seconds = _noop
        hub._finalize_detached_session = _fake_finalize_detached
        hub._handle_mqtt_payload_locked = _fake_handle_locked

        # First payload triggers a slow print finalization
        await hub._handle_mqtt_payload({"seq": 1, "trigger_finish": True})
        await asyncio.wait_for(finalize_started.wait(), timeout=2.0)

        # Lock MUST already be free while finalization is still running!
        assert not hub._mqtt_payload_lock.locked()
        assert hub._active_session is None
        assert "ams_mapping" not in hub.state
        await asyncio.wait_for(hub._handle_mqtt_payload({"seq": 2}), timeout=1.0)
        assert hub._seen_packets == [1, 2]
        assert finalized == []

        # Allow background finalization to complete and await it cleanly
        release_finalize.set()
        await hub.wait_for_finalizations(timeout=3.0)
        assert finalized == [("job-42", "success")]
        assert len(hub._finalizing_tasks) == 0

    asyncio.run(_run())


def test_android_main_activity_guards_child_activities_in_on_user_leave_hint():
    """Launching Camera/Gallery/SAF pickers must set launchingChildActivity so telemetry stays attached."""
    java_src = (ROOT / "android/src/app/bambuspool/MainActivity.java").read_text(encoding="utf-8")
    assert "private volatile boolean launchingChildActivity = false;" in java_src
    assert "private void launchChildForResult(Intent intent, int requestCode)" in java_src
    assert re.search(r"onUserLeaveHint\(\)[\s\S]{0,160}if\s*\(launchingChildActivity\)\s*\{[\s\S]{0,160}return;", java_src)
    assert "launchingChildActivity = false;" in java_src

    # Every startActivityForResult call outside launchChildForResult helper must go through launchChildForResult
    raw_calls = re.findall(r"\bstartActivityForResult\s*\(", java_src)
    assert len(raw_calls) == 1, f"Expected exactly 1 raw startActivityForResult inside helper, found {len(raw_calls)}"
    helper_calls = re.findall(r"\blaunchChildForResult\s*\(", java_src)
    assert len(helper_calls) >= 5, f"Expected >=5 guarded launchChildForResult calls, found {len(helper_calls)}"


def test_a4_printable_qr_labels_has_three_layouts_filters_and_metadata():
    """Printable QR sheet must include A4 portrait print rules, 3 layouts, material filter, Refill badge & EAN."""
    from backend.qr_nfc_pricing import render_printable_qr_labels_html

    spools = [
        {
            "id": 101,
            "brand": "Bambu Lab",
            "material": "PLA",
            "subtype": "Matte",
            "color_name": "Sakura Pink",
            "color_hex": "#E8AFCF",
            "remaining_g": 820,
            "label_weight": 1000,
            "core_weight": 250,
            "is_refill": True,
            "nozzle_temp": 215,
            "bed_temp": 55,
            "ean_barcode": "6975337030010",
            "location": "Drybox A2",
        },
        {
            "id": 102,
            "brand": "Polymaker",
            "material": "PETG",
            "subtype": "HF",
            "color_name": "Jet Black",
            "color_hex": "#111111",
            "remaining_g": 640,
            "label_weight": 1000,
            "core_weight": 200,
            "is_refill": False,
            "nozzle_temp": 245,
            "bed_temp": 75,
            "ean_barcode": "",
            "location": "Shelf B1",
        },
    ]
    html = render_printable_qr_labels_html(spools, "http://192.168.1.50:8090")
    assert "@page { size: A4 portrait;" in html
    assert "mode-shelf" in html
    assert "mode-spool35" in html
    assert "setMode(" in html
    assert "applyMatFilter(" in html
    assert "Sakura Pink" in html
    assert "6975337030010" in html
    assert "Refill" in html
    assert "215" in html and "55" in html
    assert 'data-mat="PLA"' in html and 'data-mat="PETG"' in html


def test_print_doctor_and_material_comparator_data_bilingual_no_en_leaks():
    """Verify Print Doctor (12 defects) & Material Comparator (8 materials) in Node with zero Polish leaks in EN."""
    probe = r"""
    global.window = {};
    require('./frontend/studio_guides_extra.js');
    console.log(JSON.stringify({
      mats: global.window.STUDIO_MATERIAL_COMPARE,
      en: global.window.getStudioPrintDoctorData(false),
      pl: global.window.getStudioPrintDoctorData(true),
    }));
    """
    proc = subprocess.run(
        ["node", "-"],
        input=probe,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert len(data["mats"]) == 8
    for mat_name, spec in data["mats"].items():
        for field in ("hdt", "uv", "tough", "ease", "ams", "dry", "cost"):
            assert spec.get(field), f"Missing {field} for {mat_name}"

    assert len(data["en"]) == 12
    assert len(data["pl"]) == 12
    assert [x["id"] for x in data["en"]] == [x["id"] for x in data["pl"]]
    for item in data["en"]:
        assert len(item["base"]) == 3
        for mk in ("PLA", "PETG", "ABS", "TPU", "CF"):
            assert item["byMat"].get(mk), f"Missing EN byMat[{mk}] for {item['id']}"
        blob = json.dumps(item, ensure_ascii=False)
        assert not PL_DIACRITICS_RE.search(blob), f"Polish diacritic leaked into EN Print Doctor item {item['id']}: {blob}"


def test_pc_android_parity_for_v8342_features_and_settings():
    """Ensure Print Doctor, AMS Batch Simulator, Bulk/Refill Calculator, Empty Spools & EAN Scanner exist on PC & Android."""
    db_src = (ROOT / "backend/db.py").read_text(encoding="utf-8")
    main_src = (ROOT / "backend/main.py").read_text(encoding="utf-8")
    pc_html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    and_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")

    assert '"extra_reusable_spools": "0"' in db_src
    assert '"extra_reusable_spools"' in main_src

    # PC hooks
    for sym in (
        'id="btn-studio-cs-diag"',
        'id="studio-cs-diag"',
    ):
        assert sym in pc_html
    for sym in (
        "toggleStudioPrintDoctor",
        "renderStudioPrintDoctor",
        "cs-ams-model",
        "cs-cmp-a",
        "updatePcShopBulkCalc",
        "stepPcExtraEmptySpools",
    ):
        assert sym in pc_js

    # Android hooks
    for sym in (
        'id="mob-cs-diag-btn"',
        'id="mob-cs-diag"',
        'id="se-ean"',
        "MOB_STUDIO_MATERIAL_COMPARE",
        "MOB_PRINT_DOCTOR_PL",
        "MOB_PRINT_DOCTOR_EN",
        "toggleMobPrintDoctor",
        "renderMobPrintDoctor",
        "mcs-ams-model",
        "mcs-cmp-a",
        "updateMobShopBulkCalc",
        "stepMobExtraEmptySpools",
        "_createMobBarcodeDetector",
        "_matchFilamentBrandFromEan",
        '"ean_13"',
        '"code_128"',
    ):
        assert sym in and_html
