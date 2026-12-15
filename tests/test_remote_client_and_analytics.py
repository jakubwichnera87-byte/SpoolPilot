"""Tests for Remote Client Mode (desktop_mode.py + API) and Deep 3D Printing Analytics."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from backend.services.analytics_extra import compute_extra_analytics, estimate_filament_meters
from backend.services.desktop_mode import (
    load_desktop_mode_config,
    normalize_remote_url,
    resolve_reachable_remote_url,
    save_desktop_mode_config,
)


def test_desktop_mode_normalize_and_roundtrip(tmp_path: Path):
    assert normalize_remote_url("192.168.1.50:8090/") == "http://192.168.1.50:8090"
    assert normalize_remote_url("https://pi.tailnet.ts.net:8090///") == "https://pi.tailnet.ts.net:8090"
    assert normalize_remote_url("") == ""

    default_cfg = load_desktop_mode_config(tmp_path)
    assert default_cfg["mode"] == "local"
    assert default_cfg["remote_url"] == ""

    saved = save_desktop_mode_config(
        tmp_path,
        mode="remote",
        remote_url="192.168.1.55:8090",
        tailscale_url="http://100.64.1.2:8090/",
        pair_token="secret123",
    )
    assert saved["mode"] == "remote"
    assert saved["remote_url"] == "http://192.168.1.55:8090"
    assert saved["tailscale_url"] == "http://100.64.1.2:8090"
    assert saved["pair_token"] == "secret123"

    loaded = load_desktop_mode_config(tmp_path)
    assert loaded == saved


def test_resolve_reachable_remote_url_failover(monkeypatch):
    def fake_probe(url: str, pair_token: str = "", timeout_s: float = 2.0):
        if "100.64." in url:
            return {"ok": True, "url": url, "version": "10.0.0"}
        return {"ok": False, "url": url, "error": "timeout"}

    monkeypatch.setattr("backend.services.desktop_mode.probe_remote_server", fake_probe)
    url, route = resolve_reachable_remote_url(
        remote_url="http://192.168.1.50:8090",
        tailscale_url="http://100.64.1.9:8090",
        pair_token="",
    )
    assert url == "http://100.64.1.9:8090"
    assert route == "tailscale"


def test_estimate_filament_meters_and_extra_analytics():
    # 100g of PLA (1.24 g/cm3, 1.75mm) is ~33.5 m
    pla_m = estimate_filament_meters(100.0, "PLA")
    assert 32.5 <= pla_m <= 34.5
    # ABS is less dense (1.04) -> longer per 100g (~40 m)
    abs_m = estimate_filament_meters(100.0, "ABS")
    assert abs_m > pla_m

    # Newest first (matching prints.py ordering)
    rows = [
        {
            "status": "completed",
            "filament_grams": 350.0,
            "filament_type": "PLA",
            "duration_seconds": 12 * 3600,
            "slot_breakdown_json": '[{"ams_id":0,"slot_id":0,"grams":200},{"ams_id":0,"slot_id":1,"grams":150}]',
            "local_day": "2026-12-15",
        },
        {
            "status": "completed",
            "filament_grams": 45.0,
            "filament_type": "PETG",
            "duration_seconds": 2 * 3600,
            "slot_breakdown_json": '[{"ams_id":0,"slot_id":0,"grams":45}]',
            "local_day": "2026-12-15",
        },
        {
            "status": "failed",
            "filament_grams": 12.0,
            "filament_type": "PLA",
            "duration_seconds": 1800,
            "slot_breakdown_json": "[]",
            "local_day": "2026-12-14",
        },
        {
            "status": "completed",
            "filament_grams": 150.0,
            "filament_type": "PLA",
            "duration_seconds": 5 * 3600,
            "slot_breakdown_json": '[{"ams_id":0,"slot_id":0,"grams":150}]',
            "local_day": "2026-12-13",
        },
        {
            "status": "completed",
            "filament_grams": 120.0,
            "filament_type": "PLA",
            "duration_seconds": 4 * 3600,
            "slot_breakdown_json": '[{"ams_id":0,"slot_id":0,"grams":120}]',
            "local_day": "2026-12-12",
        },
        {
            "status": "completed",
            "filament_grams": 15.0,
            "filament_type": "PLA",
            "duration_seconds": 1200,
            "slot_breakdown_json": "[]",
            "local_day": "2026-12-11",
        },
    ]
    spools = [
        {"label_weight": 1000.0, "remaining_g": 800.0},
        {"label_weight": 1000.0, "remaining_g": 400.0},
    ]
    extra = compute_extra_analytics(rows, spools)

    assert extra["spool_equivalents_1kg"] == 0.69
    assert extra["estimated_meters"] > 200.0
    assert extra["busiest_day"]["day"] == "2026-12-15"
    assert extra["busiest_day"]["grams"] == 395.0
    assert extra["busiest_day"]["prints_count"] == 2
    # Chronological: ok, ok, ok, fail, ok, ok -> best=3, current=2
    assert extra["success_streaks"] == {"current_ok": 2, "best_ok": 3}
    assert extra["multicolor"]["multi_count"] == 1
    assert extra["multicolor"]["single_count"] == 5
    assert extra["multicolor"]["max_colors"] == 2
    assert extra["avg_spool_fill_pct"] == 60.0

    size_map = {b["key"]: b["count"] for b in extra["size_buckets"]}
    assert size_map == {"tiny": 2, "small": 1, "medium": 2, "large": 1}

    dur_map = {b["key"]: b["count"] for b in extra["duration_buckets"]}
    assert dur_map == {"quick": 2, "short": 1, "long": 2, "marathon": 1}


def test_api_analytics_and_desktop_mode_endpoints(tmp_path: Path, monkeypatch):
    from backend import db as db_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_mod._DB_INITIALIZED = False
    with TestClient(app) as client:
        r_mode = client.get("/api/desktop/mode")
        assert r_mode.status_code == 200
        j_mode = r_mode.json()
        assert j_mode["mode"] in ("local", "remote")
        assert "remote_url" in j_mode

        r_an = client.get("/api/analytics")
        assert r_an.status_code == 200
        an = r_an.json()
        for key in (
            "summary",
            "waste",
            "daily_14d",
            "monthly",
            "by_material",
            "by_color",
            "by_weekday",
            "by_hour_blocks",
            "size_buckets",
            "duration_buckets",
            "multicolor",
            "streaks",
            "mom_comparison",
            "efficiency",
            "records",
            "inventory_health",
            "inventory_valuation",
        ):
            assert key in an, f"Missing key in /api/analytics: {key}"

        assert "estimated_meters" in an["summary"]
        assert "spool_equivalents_1kg" in an["summary"]
        assert "current_ok_prints" in an["streaks"]
        assert "best_ok_prints" in an["streaks"]
        assert "busiest_day" in an["records"]
        assert "avg_spool_fill_pct" in an["inventory_health"]

        r_an30 = client.get("/api/analytics?days=30")
        assert r_an30.status_code == 200
        assert r_an30.json()["period_days"] == 30
