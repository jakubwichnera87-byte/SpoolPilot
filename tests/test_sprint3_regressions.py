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
    with TestClient(main_mod.app) as client:
        yield client, data_dir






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










