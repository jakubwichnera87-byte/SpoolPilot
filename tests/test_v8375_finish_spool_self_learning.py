"""v8.3.75 regression tests for 1-click Finish Spool (0 g -> Archive) + Self-Learning Calibration."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

import backend.db as db_mod
import backend.main as main_mod
from backend.drivers.filament_math import get_material_density

REPO_ROOT = Path(__file__).resolve().parent.parent


def _setup_isolated_db(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_path = tmp_path / "spoolpilot_v8375.db"
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "DB_PATH", db_path, raising=False)
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda *a, **k: None)
    asyncio.run(db_mod.init_db())
    return db_path


def test_finish_spool_zeros_archives_reconciles_and_self_calibrates_petg(tmp_path: Path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    # Sanity-check PETG density matches Bambu PETG TDS
    assert get_material_density("Bambu PETG HF") == 1.27
    assert get_material_density("PETG Basic") == 1.27

    with TestClient(main_mod.app) as client:
        # Create a Bambu PETG spool with 975 g used (25 g expected remaining = +2.56% drift on 975 g)
        r_cr = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PETG",
                "subtype": "HF",
                "color_name": "Black",
                "color_hex": "#111827",
                "label_weight": 1000.0,
                "core_weight": 250.0,
                "weight_used": 975.0,
                "cost_per_kg": 80.0,
                "is_refill": False,
            },
        )
        assert r_cr.status_code == 200
        sp_id = int(r_cr.json()["id"])

        # Create an active printer and assign spool to AMS slot 1 to verify finish detaches it cleanly
        r_pr = client.post(
            "/api/printers",
            json={"name": "A1 mini Test", "brand": "Bambu Lab", "model": "A1 mini", "driver_type": "bambu", "serial_number": "0309CA000001", "set_active": True},
        )
        assert r_pr.status_code == 200
        r_as = client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 1, "spool_id": sp_id, "manual_lock": True})
        assert r_as.status_code == 200

        # Click 1-tap Finish Spool (0 g -> Archive & Self-Calibrate)
        r_fin = client.post(f"/api/spools/{sp_id}/finish")
        assert r_fin.status_code == 200
        body = r_fin.json()
        assert body["ok"] is True
        assert body["previous_remaining_g"] == 25.0
        assert body["previous_weight_used_g"] == 975.0
        assert body["final_weight_used_g"] == 1000.0
        assert body["reusable_spool_added"] is True
        assert body["spool"]["archived"] is True
        assert body["spool"]["remaining_g"] == 0.0

        # Verify self-learning EMA calibration updated global waste_multiplier_pct upward from 2.00%
        wc = body["waste_calibration"]
        assert wc["updated"] is True
        assert wc["reason"] == "calibrated"
        assert wc["old_waste_pct"] == 2.0
        assert wc["new_waste_pct"] > 2.0
        assert wc["drift_g"] == 25.0

        # Verify persisted settings & usage ledger reconciliation row
        dash = client.get("/api/dashboard").json()
        assert dash["settings"]["waste_calibration_samples"] == 1
        assert float(dash["settings"]["waste_multiplier_pct"]) == wc["new_waste_pct"]
        # Slot 1 must be unassigned now
        s1 = next(sl for sl in dash["slots"] if sl["slot_id"] == 1)
        assert s1["spool_id"] is None

        logs = client.get(f"/api/spools/{sp_id}/logs").json()
        assert any(l.get("source") == "empty_spool" and float(l.get("grams_used") or 0) == 25.0 for l in logs)


def test_finish_spool_outlier_guard_and_mobile_sync_op(tmp_path: Path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(main_mod.app) as client:
        # Half-full refill spool (only 200 g tracked, 800 g remaining -> 400% outlier must NOT corrupt waste_multiplier_pct)
        r_cr = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Basic",
                "color_name": "White",
                "label_weight": 1000.0,
                "weight_used": 200.0,
                "is_refill": True,
            },
        )
        sp_id = int(r_cr.json()["id"])

        r_fin = client.post(f"/api/spools/{sp_id}/finish")
        assert r_fin.status_code == 200
        body = r_fin.json()
        assert body["reusable_spool_added"] is False
        assert body["waste_calibration"]["updated"] is False
        assert body["waste_calibration"]["reason"] == "outlier"
        assert body["waste_calibration"]["new_waste_pct"] == 2.0

        # Test mobile sync spool_finish op on a second spool
        r_cr2 = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PETG",
                "subtype": "Basic",
                "color_name": "Gray",
                "label_weight": 1000.0,
                "weight_used": 985.0,
            },
        )
        sp2_id = int(r_cr2.json()["id"])
        r_sync = client.post(
            "/api/mobile/sync-ops",
            json={"ops": [{"op_id": "op_fin_1", "kind": "spool_finish", "spool_id": sp2_id}]},
        )
        assert r_sync.status_code == 200
        assert r_sync.json()["applied"] == 1
        spools_all = client.get("/api/spools?include_archived=true").json()
        sp2 = next(s for s in spools_all if s["id"] == sp2_id)
        assert sp2["archived"] is True
        assert sp2["remaining_g"] == 0.0


def test_finish_spool_ui_buttons_present_on_pc_and_android():
    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    pc_html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert "window.finishSpool = async" in pc_js
    assert "finishSpoolFromWeighModal()" in pc_html
    assert "async function mobFinishSpool(" in mob_html
    assert 'id="sm-btn-finish"' in mob_html
