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


def test_v8361_queue_crud_manual_print_drying_clear_and_deep_analytics(tmp_path: Path, monkeypatch):
    with _make_client(tmp_path, monkeypatch) as c:
        # Configure a printer so maintenance & wattage exist
        c.post(
            "/api/printers",
            json={
                "name": "Test A1 Mini",
                "serial_number": "0309TEST8361",
                "ip_address": "127.0.0.1",
                "access_code": "12345678",
                "model": "A1 Mini",
                "driver_type": "bambu",
            },
        )

        # Create two spools of different brands
        sp1 = c.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Basic",
                "color_name": "Bambu Green",
                "rgba": "00AE42FF",
                "label_weight": 1000,
                "remaining_grams": 900,
                "cost_per_kg": 89.0,
            },
        ).json()
        sp2 = c.post(
            "/api/spools",
            json={
                "brand": "Fiberlogy",
                "material": "PETG",
                "subtype": "Easy",
                "color_name": "Black",
                "rgba": "111111FF",
                "label_weight": 850,
                "remaining_grams": 800,
                "cost_per_kg": 109.0,
            },
        ).json()

        # 1. Queue CRUD: add two items, edit, move up/down, complete & deduct, clear
        q1 = c.post(
            "/api/queue",
            json={
                "title": "Job Alpha",
                "estimated_grams": 40.0,
                "estimated_seconds": 3600,
                "spool_id": sp1["id"],
                "client_name": "Adam",
            },
        ).json()
        q2 = c.post(
            "/api/queue",
            json={
                "title": "Job Beta",
                "estimated_grams": 25.0,
                "estimated_seconds": 1800,
                "spool_id": sp2["id"],
            },
        ).json()

        # Initially q2 is before q1 (DESC id)
        items0 = c.get("/api/queue").json()["items"]
        assert [x["id"] for x in items0[:2]] == [q2["id"], q1["id"]]

        # Move q1 UP so it precedes q2
        r_mv = c.post(f"/api/queue/{q1['id']}/move", json={"direction": "up"})
        assert r_mv.status_code == 200
        items1 = c.get("/api/queue").json()["items"]
        assert [x["id"] for x in items1[:2]] == [q1["id"], q2["id"]]

        # Patch q1
        r_pt = c.patch(
            f"/api/queue/{q1['id']}",
            json={"title": "Job Alpha v2", "estimated_grams": 50.0, "client_name": "Adam K."},
        )
        assert r_pt.status_code == 200

        # Complete q1 -> creates completed print & deducts 50g from sp1 (900g -> 850g)
        r_cmp = c.post(f"/api/queue/{q1['id']}/complete", json={"deduct_spool": True, "delete_from_queue": True})
        assert r_cmp.status_code == 200
        sp1_after = [s for s in c.get("/api/spools").json() if s["id"] == sp1["id"]][0]
        assert abs(sp1_after["remaining_g"] - 850.0) < 0.2

        # Clear remaining queue
        r_clr_q = c.post("/api/queue/clear", json={"mode": "all"})
        assert r_clr_q.status_code == 200
        assert c.get("/api/queue").json()["items"] == []

        # 2. Manual print entry -> deducts 30g from sp2 (800g -> 770g)
        r_mp = c.post(
            "/api/prints/manual",
            json={
                "title": "Manual Bracket PETG",
                "spool_id": sp2["id"],
                "filament_grams": 30.0,
                "duration_minutes": 45.0,
                "status": "completed",
                "deduct_spool": True,
            },
        )
        assert r_mp.status_code == 200
        sp2_after = [s for s in c.get("/api/spools").json() if s["id"] == sp2["id"]][0]
        assert abs(sp2_after["remaining_g"] - 770.0) < 0.2

        # 3. Drying log & bulk clear
        c.post(f"/api/spools/{sp2['id']}/dry", json={"duration_hours": 6.0, "temp_c": 65})
        assert c.get("/api/drying-logs").json()["total"] == 1
        r_dclr = c.post("/api/drying-logs/clear", json={})
        assert r_dclr.status_code == 200
        assert c.get("/api/drying-logs").json()["total"] == 0

        # 4. Maintenance create + interval patch
        r_mc = c.post("/api/maintenance", json={"name": "Clean Carbon Rods (IPA)", "description": "", "interval_hours": 60})
        assert r_mc.status_code == 200
        mid = r_mc.json()["id"]
        r_mpatch = c.patch(f"/api/maintenance/{mid}", json={"interval_hours": 90})
        assert r_mpatch.status_code == 200
        assert r_mpatch.json()["interval_hours"] == 90.0

        # 5. Deep Analytics verification
        an = c.get("/api/analytics?days=0").json()
        assert "heatmap_7x4" in an and len(an["heatmap_7x4"]) == 7 and len(an["heatmap_7x4"][0]) == 4
        assert "mom_comparison" in an and an["mom_comparison"]["cur_30d_prints"] >= 2
        assert "efficiency" in an and an["efficiency"]["grams_per_hour_avg"] > 0
        assert "outcomes" in an and an["outcomes"]["ok_cnt"] >= 2
        assert "by_brand" in an and len(an["by_brand"]) >= 2
        assert "inventory_valuation" in an
        iv = an["inventory_valuation"]
        assert iv["total_remaining_value_pln"] > 0
        assert iv["cheapest_spool"]["cost_per_kg"] == 89.0
        assert iv["priciest_spool"]["cost_per_kg"] == 109.0
        assert "business_roi" in an
        assert an["records"]["fastest_throughput"] is not None
        assert an["records"]["most_economical"] is not None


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
