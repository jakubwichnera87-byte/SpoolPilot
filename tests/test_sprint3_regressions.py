"""Sprint #3 Regression Tests — Backend, Stream Deck, Android & AMS Humidity Sparkline.

Covers:
1. backend/ai_guard.py: invalid/truncated JPEG handling & non-finite sensitivity clamping.
2. backend/notifier.py: _is_hhmm_in_window strict bounds, get_effective_energy_rate NaN/Inf guard,
   and evaluate_spool_drying float/empty dry_interval_days parsing.
3. backend/threemf.py: malformed Metadata/slice_info.config resilience (preserves title/thumbnail).
4. backend/backup_sync.py: corrupt manifest.json rejection & spool-only import FK cleanup + non-finite weights.
5. backend/recommendation_engine.py: _REC_LIVE_CACHE 128-entry cap & EN localization of fallback quest title.
6. AMS / Dry-Box Humidity History Sparkline: ams_humidity_history DB logging, throttling,
   GET /api/ams/humidity-history, and /api/dashboard ams_humidity_history payload.
7. Stream Deck svg_renderer.js % fallback with non-1000g label_weight & Android v8.3.0/Sprint #3 invariants.
"""

from __future__ import annotations

import asyncio
import io
import json
import sqlite3
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import backup_sync, db as db_mod, main as main_mod, notifier, recommendation_engine, threemf
from backend.ai_guard import AICameraGuard
from backend.printer_hub import PrinterHub

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("APPDATA", str(fake_home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(fake_home / "AppData" / "Local"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(fake_home / ".config"))
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda: None)
    with TestClient(main_mod.app) as client:
        yield client, data_dir


def test_ai_guard_invalid_jpeg_and_nonfinite_sensitivity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "ai_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    asyncio.run(db_mod.init_db())

    guard = AICameraGuard()
    res = guard._analyze_cv_sync(b"not-a-valid-jpeg-at-all", is_printing=True, lang="en")
    assert res["invalid_frame"] is True
    assert res["status"] == "ok"

    # Non-finite sensitivity in inspect_now must clamp cleanly instead of crashing
    class _StubHub:
        state = {"gcode_state": "IDLE", "current_layer": 1, "total_layers": 10, "chamber_light_on": True}

        async def set_chamber_light(self, on: bool) -> bool:
            return False

    monkeypatch.setattr(guard, "_capture_frame", lambda hub, prow: asyncio.sleep(0, result=b"corrupt"))
    out = asyncio.run(guard.inspect_now(_StubHub(), manual_trigger=True))
    assert out["ok"] is False
    assert "error" in out


def test_notifier_window_energy_nan_and_drying_interval():
    # Invalid HH:MM must return False instead of wrapping via % 24 / % 60
    assert notifier._is_hhmm_in_window(120, "25:00", "06:00") is False
    assert notifier._is_hhmm_in_window(120, "22:75", "06:00") is False
    assert notifier._is_hhmm_in_window(120, "22:00", "06:00") is True

    # Non-finite energy rates fall back safely to default / day rate
    assert notifier.get_effective_energy_rate({"energy_cost_per_kwh": "nan"}) == 1.15
    assert notifier.get_effective_energy_rate(
        {
            "energy_cost_per_kwh": "1.50",
            "energy_night_tariff_enabled": "true",
            "energy_night_rate_kwh": "inf",
            "energy_night_start": "22:00",
            "energy_night_end": "06:00",
        },
        now_dt=datetime(2026, 11, 28, 23, 0, tzinfo=timezone.utc),
    ) == 1.50

    # Float-like or invalid dry_interval_days must not raise ValueError
    row_float = {"material": "PETG", "dry_interval_days": "14.0", "last_dried_at": None}
    ev1 = notifier.evaluate_spool_drying(row_float, {})
    assert ev1["interval_days"] == 14
    assert ev1["custom_interval_days"] == 14

    row_bad = {"material": "PETG", "dry_interval_days": "abc", "last_dried_at": None}
    ev2 = notifier.evaluate_spool_drying(row_bad, {})
    assert ev2["interval_days"] >= 1
    assert ev2["custom_interval_days"] is None


def test_threemf_malformed_slice_info_preserves_metadata(tmp_path: Path):
    arc = tmp_path / "broken_slice.3mf"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Metadata/slice_info.config", "<config><plate><unclosed>")
        zf.writestr("Metadata/plate_1.gcode", "; model_name: Calibration Cube\n")
        zf.writestr("Metadata/plate_1.png", b"\x89PNG\r\n\x1a\nfake")
    arc.write_bytes(buf.getvalue())

    parsed = threemf.parse_3mf_file(arc)
    assert parsed.thumbnail_bytes is not None
    assert parsed.thumbnail_bytes.startswith(b"\x89PNG")


def test_backup_sync_corrupt_manifest_and_spool_only_fk_cleanup(isolated_client):
    client, data_dir = isolated_client
    db_path = data_dir / "bambuspool.db"

    # 1. Corrupt manifest.json in backup ZIP returns explicit error
    bad_zip = io.BytesIO()
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("bambuspool.db", b"SQLite format 3\x00")
        zf.writestr("manifest.json", "{corrupt json!!!")
    res_bad = backup_sync._restore_db_sync(bad_zip.getvalue(), "bad_backup.zip", None, db_path)
    assert res_bad["ok"] is False
    assert "manifest.json" in res_bad["error"].lower() or "corrupt" in res_bad["error"].lower()

    # 2. Spool-only JSON import clears slot_assignments / mounted_spool_id and guards NaN weights
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """INSERT INTO spools (id, brand, material, color_name, rgba, label_weight, weight_used)
           VALUES (1, 'Bambu', 'PLA', 'Red', 'FF0000FF', 1000, 100)"""
    )
    conn.execute(
        """INSERT INTO printers (id, name, model, driver_type, ip_address, serial_number, access_code, mounted_spool_id, is_active)
           VALUES (1, 'X1C', 'X1C', 'bambu_mqtt', '127.0.0.1', 'SN01', '12345678', 1, 1)"""
    )
    conn.execute("INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) VALUES (1, 0, 0, 1)")
    conn.commit()
    conn.close()

    bundle = {
        "spools": [
            {"id": 10, "brand": "Prusa", "material": "PETG", "color_name": "Orange", "rgba": "FF6600", "label_weight": float("nan"), "remaining_g": float("inf")}
        ]
    }
    res_imp = backup_sync._import_json_bundle_sync(json.dumps(bundle).encode("utf-8"), db_path)
    assert res_imp["ok"] is True, res_imp

    conn = sqlite3.connect(str(db_path))
    assert conn.execute("SELECT COUNT(*) FROM slot_assignments").fetchone()[0] == 0
    assert conn.execute("SELECT mounted_spool_id FROM printers WHERE id = 1").fetchone()[0] is None
    lw, wu = conn.execute("SELECT label_weight, weight_used FROM spools WHERE id = 10").fetchone()
    assert lw == 1000.0 and wu == 0.0
    conn.close()


def test_recommendation_engine_cache_cap_and_en_localization(monkeypatch: pytest.MonkeyPatch):
    recommendation_engine._REC_LIVE_CACHE.clear()
    for i in range(140):
        recommendation_engine._REC_LIVE_CACHE[f"old_{i}"] = (float(i), [{"title": f"Item {i}"}])

    async def _fake_mw(*args, **kwargs):
        return [{"title": "LiveItem", "url": "https://example.com"}]

    async def _fake_empty(*args, **kwargs):
        return []

    monkeypatch.setattr(recommendation_engine, "search_makerworld", _fake_mw)
    monkeypatch.setattr(recommendation_engine, "search_printables", _fake_empty)
    monkeypatch.setattr(recommendation_engine, "search_thangs", _fake_empty)
    monkeypatch.setattr(recommendation_engine, "_enrich_makerworld_items_meta", _fake_empty)
    res = asyncio.run(recommendation_engine._cached_multi_engine_stream("benchy", None, page=1, per_engine=2, include_extra_engines=False))
    assert res
    assert len(recommendation_engine._REC_LIVE_CACHE) <= 128

    # EN mode must not leak Polish fallback quest title
    off_en = recommendation_engine.build_offline_curated_recommendations(
        spools=[], prints=[], orders=[], motogodziny=0.0, lang="en"
    )
    serialized = json.dumps(off_en, ensure_ascii=False)
    assert "Mistrz Wielokoloru AMS" not in serialized


def test_ams_humidity_history_logging_and_endpoints(isolated_client):
    client, data_dir = isolated_client

    async def _log_samples():
        hub = PrinterHub()
        await hub._maybe_record_ams_humidity(ams_id=0, hum_pct=34.0, hum_idx=2, temp_c=24.1)
        # Throttled (same value within 10 min) -> skipped
        await hub._maybe_record_ams_humidity(ams_id=0, hum_pct=34.5, hum_idx=2, temp_c=24.2)
        # Delta >= 2% -> logged immediately
        await hub._maybe_record_ams_humidity(ams_id=0, hum_pct=38.0, hum_idx=3, temp_c=24.6)

    asyncio.run(_log_samples())

    r_hist = client.get("/api/ams/humidity-history?ams_id=0&limit=10")
    assert r_hist.status_code == 200
    d_hist = r_hist.json()
    assert d_hist["ok"] is True
    pts = d_hist["units"]["0"]
    assert len(pts) == 2
    assert [p["humidity_pct"] for p in pts] == [34.0, 38.0]

    r_dash = client.get("/api/dashboard")
    assert r_dash.status_code == 200
    d_dash = r_dash.json()
    assert d_dash["ams_humidity_history"]["0"] == [34.0, 38.0]


def test_streamdeck_svg_renderer_and_android_invariants():
    # Stream Deck svg_renderer.js must compute % from label_weight (125/250 -> 50%, not 12%)
    svg_path = REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "bin" / "svg_renderer.js"
    node_code = (
        f"const r = require({json.dumps(str(svg_path))});"
        "const uri = r.renderSpoolKeySvg({ serverReachable: true, activeSpool: { spool: { brand: 'Bambu', material: 'PLA', color_name: 'Red', hex: '#FF0000', label_weight: 250, remaining_g: 125 } } });"
        "const svg = Buffer.from(uri.split(',')[1], 'base64').toString('utf8');"
        "if (!svg.includes('width=\"56\"')) { console.error(svg); process.exit(1); }"
    )
    proc = subprocess.run(["node", "-e", node_code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Stream Deck svg_renderer failed: {proc.stderr}"

    # Preserve v8.3.0 + 829b20e + Sprint #3 Android invariants
    main_act = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    for token in ("onShowFileChooser", "captureSpoolLabelPhoto", "previewLockScreenBar", "onNativeLockBarStatus", "finally"):
        assert token in main_act, f"Missing {token} in MainActivity.java"

    and_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    for token in ("net-pill", "store.sanitized_seed = false", "_flushPendingOpsPromise"):
        assert token in and_html, f"Missing {token} in android/assets/www/index.html"

    mqtt_helper = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MqttHelper.java").read_text(encoding="utf-8")
    assert "STORE_LOCK" in mqtt_helper, "Missing STORE_LOCK in MqttHelper.java"


def test_nan_inf_float_payloads_rejected_cleanly_422(isolated_client):
    client, _ = isolated_client
    cases = [
        ("POST", "/api/maintenance", {"name": "Test", "interval_hours": float("nan")}),
        ("PATCH", "/api/printer/hours-offset", {"print_hours_offset": float("inf")}),
        ("POST", "/api/orders", {"title": "Test", "price_charged_pln": float("nan"), "cost_self_pln": 10.0}),
        ("POST", "/api/queue", {"title": "Test", "estimated_grams": float("nan")}),
        ("POST", "/api/pricing/calculate", {"title": "Test", "grams": float("nan"), "print_seconds": 3600}),
        ("POST", "/api/models/bookmarks", {"platform": "makerworld", "external_id": "1", "title": "T", "weight_g": float("inf")}),
        ("POST", "/api/library/plate-filler-suggestions", {"max_grams": float("nan")}),
        ("POST", "/api/mobile/sync-ops", {"ops": [{"kind": "weigh", "spool_id": 1, "measured_gross_g": float("nan")}]}),
    ]
    for method, path, body in cases:
        raw = json.dumps(body, allow_nan=True)
        r = client.request(method, path, content=raw, headers={"Content-Type": "application/json"})
        assert r.status_code == 422, f"{method} {path} returned {r.status_code} instead of 422: {r.text}"


def test_corrupt_settings_never_crash_endpoints(isolated_client):
    client, _ = isolated_client

    async def _seed_bad_settings():
        conn = await db_mod.get_db()
        try:
            for k, v in (
                ("printer_purchase_price_pln", "not-a-number"),
                ("machine_depreciation_pln_h", "NaN"),
                ("labor_rate_pln_h", "Infinity"),
                ("backup_interval_hours", "bad"),
                ("reorder_lead_days", ""),
                ("bed_cooled_temp_c", "xyz"),
                ("dry_days_pla", "NaN"),
            ):
                await db_mod.set_setting(conn, k, v)
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed_bad_settings())

    for method, path, body in [
        ("GET", "/api/dashboard", None),
        ("GET", "/api/orders", None),
        ("GET", "/api/mobile/bundle", None),
        ("POST", "/api/pricing/calculate", {"title": "Test", "grams": 50.0, "print_seconds": 3600}),
        ("GET", "/quote/sheet?grams=50&minutes=60", None),
    ]:
        r = client.request(method, path, json=body)
        assert r.status_code == 200, f"{method} {path} crashed with {r.status_code}: {r.text[:200]}"


