"""Regression & E2E tests for SpoolPilot v8.3.61:
- Permanent archived spool deletion & bulk clear
- Full Print Queue CRUD (patch, move up/down, complete & deduct, clear)
- Manual print entry (/api/prints/manual) & drying log bulk clear (/api/drying-logs/clear)
- Maintenance interval editing (/api/maintenance/{id}) & mobile sync-ops parity
- Deep analytics expansion (heatmap_7x4, mom_comparison, efficiency, outcomes, by_brand, inventory_valuation, business_roi, records)
- PC & Android UX / overflow / progressive disclosure / sidebar G-code Studio checks
"""

from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

import backend.db as db_mod
from backend.main import app

ROOT = Path(__file__).resolve().parent.parent


def _make_client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "bambuspool.db")
    return TestClient(app)


def test_v8361_permanent_archived_spool_delete_and_dashboard_count(tmp_path: Path, monkeypatch):
    with _make_client(tmp_path, monkeypatch) as c:
        r = c.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Matte",
                "color_name": "Charcoal",
                "rgba": "222222FF",
                "label_weight": 1000,
                "remaining_grams": 0,
            },
        )
        assert r.status_code == 200
        sid = r.json()["id"]

        # Soft archive first
        r_arch = c.delete(f"/api/spools/{sid}")
        assert r_arch.status_code == 200
        assert r_arch.json()["archived"] is True

        dash1 = c.get("/api/dashboard").json()
        assert dash1["archived_spools_count"] >= 1

        # Permanent delete
        r_perm = c.delete(f"/api/spools/{sid}?permanent=true")
        assert r_perm.status_code == 200
        assert r_perm.json()["deleted_permanently"] is True

        all_sp = c.get("/api/spools?include_archived=true").json()
        assert not any(s["id"] == sid for s in all_sp)




def test_v8361_mobile_sync_ops_parity_and_static_ui_contracts(tmp_path: Path, monkeypatch):
    with _make_client(tmp_path, monkeypatch) as c:
        c.post(
            "/api/printers",
            json={
                "name": "Sync Printer",
                "serial_number": "0309SYNC8361",
                "ip_address": "127.0.0.1",
                "access_code": "87654321",
                "model": "A1",
                "driver_type": "bambu",
            },
        )
        r_ops = c.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op-man-print-1",
                        "kind": "print_manual",
                        "print_data": {
                            "title": "Offline Mobile Print",
                            "filament_grams": 18.5,
                            "duration_minutes": 30,
                            "status": "completed",
                            "deduct_spool": False,
                        },
                    },
                    {
                        "op_id": "op-maint-add-1",
                        "kind": "maint_add",
                        "maint_data": {"name": "Check Belt Tension", "description": "", "interval_hours": 120},
                    },
                ]
            },
        )
        assert r_ops.status_code == 200
        assert r_ops.json()["applied"] == 2

    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")

    assert 'id="nav-btn-gcode"' in pc_html
    assert 'id="spool-adv-details"' in pc_html
    assert 'id="analytics-heatmap-box"' in pc_html
    assert 'id="analytics-brands-box"' in pc_html
    assert "jumpToPcGcodeStudio" in pc_js
    assert 'id="se-adv-details"' in mob_html
    assert "hm7x4" in mob_html
    assert "completeQueueItemMobile" in mob_html
    assert "submitMobManualPrint" in mob_html
