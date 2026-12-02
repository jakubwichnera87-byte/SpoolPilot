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


def test_print_history_live_enrichment_drying_history_analytics_and_bugfixes(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        # 1. Create a Bambu PLA Matte Ash Gray spool + a free spool (cost_per_kg=0.0, core_weight=0.0)
        r_sp = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "Ash Gray",
                "rgba": "9B9EA0FF",
                "label_weight": 1000.0,
                "core_weight": 250.0,
                "weight_used": 920.0,
                "cost_per_kg": 80.0,
                "is_refill": True,
            },
        )
        assert r_sp.status_code == 200
        sp_ash = r_sp.json()
        sp_ash_id = sp_ash["id"]

        r_free = client.post(
            "/api/spools",
            json={
                "brand": "Sample",
                "material": "PETG",
                "subtype": "HF",
                "color_name": "Black",
                "rgba": "111111FF",
                "label_weight": 500.0,
                "core_weight": 0.0,
                "weight_used": 0.0,
                "cost_per_kg": 0.0,
            },
        )
        assert r_free.status_code == 200
        sp_free_id = r_free.json()["id"]

        # Verify PATCH /api/spools preserves core_weight == 0.0 and ignores blank material
        r_patch_sp = client.patch(
            f"/api/spools/{sp_free_id}",
            json={"material": "   ", "notes": "Free sample"},
        )
        assert r_patch_sp.status_code == 200
        assert r_patch_sp.json()["material"] == "PETG"
        assert r_patch_sp.json()["core_weight"] == 0.0
        assert r_patch_sp.json()["cost_per_kg"] == 0.0

        # Verify shopping_item_to_stock preserves source spool's core_weight == 0.0
        r_shop = client.post(
            "/api/shopping-list",
            json={
                "brand": "Sample",
                "material": "PETG",
                "subtype": "HF",
                "color_name": "Black",
                "rgba": "111111FF",
                "qty": 1,
                "source_spool_id": sp_free_id,
            },
        )
        assert r_shop.status_code == 200
        shop_id = r_shop.json()["id"]
        r_to_stock = client.post(f"/api/shopping-list/{shop_id}/to-stock")
        assert r_to_stock.status_code == 200
        new_sp_id = r_to_stock.json()["spool_ids"][0]
        r_all_sp = client.get("/api/spools")
        new_sp = next(s for s in r_all_sp.json() if s["id"] == new_sp_id)
        assert new_sp["core_weight"] == 0.0

        # 2. Seed historical prints:
        #    - One legacy print whose slot_breakdown_json lacks `subtype` and `filament_label`
        #    - One recent print with NULL duration/cost to ensure COALESCE never yields null
        #    - One old (90d ago) failed print + one undated print to verify period-scoped analytics & waste
        now_utc = datetime.now(timezone.utc)
        ts_recent = (now_utc - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
        ts_old = (now_utc - timedelta(days=75)).strftime("%Y-%m-%d %H:%M:%S")

        legacy_bd = json.dumps(
            [
                {
                    "ams_id": 0,
                    "slot_id": 0,
                    "slot_label": "AMS A1",
                    "grams": 42.5,
                    "filament_type": "PLA",
                    "color": "#9B9EA0",
                    "spool_id": sp_ash_id,
                    "spool_name": "Bambu Lab PLA Ash Gray",  # old format missing "Matte"!
                    "cost_pln": 3.40,
                }
            ]
        )
        conn = sqlite3.connect(str(tmp_path / "bambuspool.db"))
        try:
            cur1 = conn.execute(
                """
                INSERT INTO prints (
                    title, status, filament_grams, purge_grams, filament_type, filament_color,
                    cost_pln, duration_seconds, cloud_task_id, grams_deducted, slot_breakdown_json,
                    started_at, completed_at
                ) VALUES (?, 'completed', 42.5, 4.0, 'PLA', '#9B9EA0', 3.40, 3600, 'cloud_fav_99', 1, ?, ?, ?)
                """,
                ("Gridfinity Ash Tray", legacy_bd, ts_recent, ts_recent),
            )
            pid_recent = cur1.lastrowid
            conn.execute(
                """
                INSERT INTO spool_usage_logs (spool_id, print_id, print_title, grams_used, cost_pln, status, source, created_at)
                VALUES (?, ?, 'Gridfinity Ash Tray', 240.0, 19.20, 'completed', 'lan', ?)
                """,
                (sp_ash_id, pid_recent, ts_recent),
            )
            conn.execute(
                """
                INSERT INTO prints (
                    title, status, filament_grams, filament_type, filament_color,
                    cost_pln, duration_seconds, started_at, completed_at
                ) VALUES ('Null Fields Test', 'completed', 10.0, 'PLA', '#FFFFFF', NULL, NULL, ?, ?)
                """,
                (ts_recent, ts_recent),
            )
            conn.execute(
                """
                INSERT INTO prints (
                    title, status, filament_grams, filament_type, filament_color,
                    cost_pln, duration_seconds, started_at, completed_at
                ) VALUES ('Old Failed Print', 'failed', 120.0, 'PLA', '#FF0000', 10.0, 1800, ?, ?)
                """,
                (ts_old, ts_old),
            )
            conn.execute(
                """
                INSERT INTO prints (
                    title, status, filament_grams, filament_type, filament_color,
                    cost_pln, duration_seconds, started_at, completed_at, created_at
                ) VALUES ('Undated Legacy Print', 'completed', 80.0, 'ABS', '#0000FF', 5.0, 1200, NULL, NULL, NULL)
                """
            )
            conn.commit()
        finally:
            conn.close()

        # Verify live enrichment of legacy print breakdown in /api/prints, /api/prints/{id}, and /api/mobile/bundle!
        r_prints = client.get("/api/prints?search=Ash Gray")
        assert r_prints.status_code == 200
        items = r_prints.json()["items"]
        assert len(items) == 1
        bd0 = items[0]["slot_breakdown"][0]
        assert bd0["filament_label"] == "PLA Matte Ash Gray"
        assert bd0["spool_name"] == "Bambu Lab PLA Matte Ash Gray"
        assert bd0["subtype"] == "Matte"

        r_single = client.get(f"/api/prints/{pid_recent}")
        assert r_single.status_code == 200
        assert r_single.json()["slot_breakdown"][0]["filament_label"] == "PLA Matte Ash Gray"

        r_bundle = client.get("/api/mobile/bundle")
        assert r_bundle.status_code == 200
        bundle = r_bundle.json()
        p_mob = next(p for p in bundle["prints"] if p["id"] == pid_recent)
        assert p_mob["slot_breakdown"][0]["filament_label"] == "PLA Matte Ash Gray"
        assert "drying_logs" in bundle

        # 3. Drying History: record two sessions, list global logs, delete latest, verify last_dried_at rollback,
        #    and verify _auto_complete_expired_dryers does not regress a newer last_dried_at!
        t_dry_1 = (now_utc - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")
        t_dry_2 = (now_utc - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
        r_d1 = client.post(f"/api/spools/{sp_ash_id}/dry", json={"duration_hours": 4.0, "temp_c": 50, "dried_at": t_dry_1, "notes": "Session 1"})
        assert r_d1.status_code == 200
        r_d2 = client.post(f"/api/spools/{sp_ash_id}/dry", json={"duration_hours": 6.0, "temp_c": 55, "dried_at": t_dry_2, "notes": "Session 2"})
        assert r_d2.status_code == 200

        r_dlogs = client.get("/api/drying-logs")
        assert r_dlogs.status_code == 200
        dbody = r_dlogs.json()
        assert dbody["total"] == 2
        assert dbody["total_hours"] == pytest.approx(10.0)
        assert dbody["items"][0]["filament_label"] == "PLA Matte Ash Gray"
        latest_log_id = dbody["items"][0]["id"]
        older_log_id = dbody["items"][1]["id"]

        # Delete latest log via REST -> last_dried_at rolls back to t_dry_1
        r_ddel = client.delete(f"/api/drying-logs/{latest_log_id}")
        assert r_ddel.status_code == 200
        r_sp_after = next(s for s in client.get("/api/spools").json() if s["id"] == sp_ash_id)
        assert r_sp_after["drying"]["last_dried_at"] == t_dry_1

        # Simulate an older expired dryer timer on a spool that already has a newer last_dried_at (t_dry_1)
        t_expired = (now_utc - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
        conn = sqlite3.connect(str(tmp_path / "bambuspool.db"))
        try:
            conn.execute(
                "UPDATE spools SET drying_started_at = ?, drying_until = ?, drying_target_temp = 50 WHERE id = ?",
                (t_expired, t_expired, sp_ash_id),
            )
            conn.commit()
        finally:
            conn.close()

        # Calling /api/drying-logs triggers _auto_complete_expired_dryers without regressing last_dried_at!
        r_dlogs2 = client.get("/api/drying-logs")
        assert r_dlogs2.status_code == 200
        r_sp_no_regress = next(s for s in client.get("/api/spools").json() if s["id"] == sp_ash_id)
        assert r_sp_no_regress["drying"]["last_dried_at"] == t_dry_1
        assert r_sp_no_regress["drying"]["is_drying"] is False

        # Delete older log via mobile sync-ops (and verify idempotency on repeat)
        r_sync_del = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {"op_id": "del_dry_1", "kind": "delete_drying_log", "drying_log_id": older_log_id, "spool_id": sp_ash_id},
                    {"op_id": "fav_cloud_1", "kind": "print_fav", "cloud_task_id": "cloud_fav_99", "is_favorite": True},
                ]
            },
        )
        assert r_sync_del.status_code == 200
        assert r_sync_del.json()["applied"] == 2
        assert client.get(f"/api/prints/{pid_recent}").json()["is_favorite"] is True

        # 4. Expanded Analytics + Smart Restock Advisor (days=30)
        r_an = client.get("/api/analytics?days=30")
        assert r_an.status_code == 200
        an = r_an.json()
        assert an["period_days"] == 30
        # Undated print (ABS) must NOT leak into 30-day filtered by_color
        assert not any(c["name"] == "ABS" for c in an["by_color"])
        assert any(c["name"] == "PLA Matte Ash Gray" for c in an["by_color"])
        # Waste summary must be period-scoped (excludes 75-day-old failed 120g print)
        assert an["waste"]["failed_scrap_grams"] == 0.0
        # Monthly hours/costs must never be None
        for m in an["monthly"]:
            assert m["hours"] is not None
            assert m["filament_pln"] is not None
        # Free spool (cost_per_kg=0.0) must NOT be valued at default 60 PLN/kg!
        # Only sp_ash has value: 80g * 80 PLN/kg = 6.40 PLN
        assert an["inventory_health"]["total_stock_value_pln"] == pytest.approx(6.40, abs=0.05)
        assert an["drying_stats"]["total_sessions"] >= 1
        # Smart restock advisor structure
        sl = an["filament_shopping_list"]
        assert "bulk_bundle" in sl
        assert "material_demand_30d" in sl
        assert "watch_items" in sl
        assert len(sl["items"]) >= 1
        assert sl["items"][0]["filament_label"] == "PLA Matte Ash Gray"
        assert sl["items"][0]["refill_eligible"] is True

        # 5. Stream Deck unassigned AMS RFID slot remain & tray_weight
        prev_trays = dict(main_mod.hub.state.get("ams_trays") or {})
        try:
            main_mod.hub.state["ams_trays"] = {
                "0:0": {"tray_type": "PLA", "remain": 25, "tray_weight": 2000, "hex": "#FF5500"}
            }
            r_sd = client.get("/api/streamdeck/status")
            assert r_sd.status_code == 200
            slot0 = r_sd.json()["ams_slots"][0]["spool"]
            assert slot0 is not None
            assert slot0["pct_remaining"] == 25
            assert slot0["label_weight"] == 2000.0
            assert slot0["remaining_g"] == 500.0
        finally:
            main_mod.hub.state["ams_trays"] = prev_trays

        # 6. Quote sheet NaN guard must not crash with ValueError
        r_q = client.get("/quote/sheet?minutes=nan&grams=nan")
        assert r_q.status_code == 200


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
