"""Regression tests for v8.3.37:
1. Smart Filament Shopping List exact Refill vs With-Spool allocation + Order-by date.
2. Live editing of archived (finished) spools' `is_refill` flag updating free reusable spool pool & forecast split.
3. PC (`frontend/app.js`) and Android (`android/assets/www/index.html`) UI contracts.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend import db as db_mod
from backend import main as main_mod
from backend.burn_rate import build_filament_shopping_list


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_bambu_spool(
    spool_id: int,
    *,
    brand: str = "Bambu Lab",
    material: str = "PLA",
    remaining_g: float = 80.0,
    grams_per_day: float = 85.0,
    is_refill: bool = False,
) -> dict:
    days_left = round(remaining_g / grams_per_day, 1) if grams_per_day > 0 else None
    reorder_by = (datetime.now(timezone.utc) + timedelta(days=max(0, int((days_left or 1) - 5)))).strftime("%Y-%m-%d")
    return {
        "id": spool_id,
        "brand": brand,
        "material": material,
        "subtype": "Basic",
        "color_name": f"Color-{spool_id}",
        "hex": "#00AE42",
        "label_weight": 1000.0,
        "weight_used": 1000.0 - remaining_g,
        "remaining_g": remaining_g,
        "is_refill": is_refill,
        "archived": False,
        "cost_per_kg": 80.0,
        "forecast": {
            "grams_per_day": grams_per_day,
            "grams_per_week": round(grams_per_day * 7.0, 1),
            "days_remaining": days_left,
            "days_remaining_after_queue": days_left,
            "queued_reserved_g": 0.0,
            "free_after_queue_g": remaining_g,
            "reorder_by_date": reorder_by,
            "reorder_status": "order_now",
            "lead_days": 5,
            "source": "spool_history",
        },
    }


def test_build_filament_shopping_list_allocates_exact_refill_vs_with_spool_split():
    # 85 g/day * 30d = 2550 g; minus 80 g free = 2470 g -> 3 rolls recommended.
    sp1 = _make_bambu_spool(1, remaining_g=80.0, grams_per_day=85.0, is_refill=False)
    sp2 = _make_bambu_spool(2, remaining_g=90.0, grams_per_day=85.0, is_refill=False)
    sp3_non_bambu = _make_bambu_spool(3, brand="Sunlu", remaining_g=70.0, grams_per_day=60.0, is_refill=False)

    # With 1 free archived reusable Bambu spool:
    # - sp1 (3 rolls): own shell (1) + 1 archived shell = 2 Refills + 1 With Spool
    # - sp2 (3 rolls): own shell (1) + 0 archived left = 1 Refill + 2 With Spool
    # - sp3 (Sunlu, 2 rolls): not Bambu -> 0 Refills + 2 With Spool
    res = build_filament_shopping_list([sp1, sp2, sp3_non_bambu], archived_reusable_spools=1)
    by_id = {it["spool_id"]: it for it in res["items"]}

    assert res["free_reusable_spools"] == 1
    assert by_id[1]["recommended_rolls"] == 3
    assert by_id[1]["recommended_refills"] == 2
    assert by_id[1]["recommended_with_spool"] == 1
    assert by_id[1]["reorder_by_date"] is not None

    assert by_id[2]["recommended_rolls"] == 3
    assert by_id[2]["recommended_refills"] == 1
    assert by_id[2]["recommended_with_spool"] == 2

    assert by_id[3]["recommended_rolls"] == 2
    assert by_id[3]["recommended_refills"] == 0
    assert by_id[3]["recommended_with_spool"] == 2

    assert res["total_recommended_rolls"] == 8
    assert res["total_recommended_refills"] == 3
    assert res["total_recommended_with_spool"] == 5
    assert res["next_order_by_date"] is not None


def test_editing_archived_spool_refill_flag_updates_dashboard_forecast_split(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))

    with TestClient(main_mod.app) as client:
        # 1) Create an archived Bambu spool originally marked as With Spool (is_refill=False)
        r_arch = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Basic",
                "color_name": "Finished Red",
                "hex": "#C12E1F",
                "label_weight": 1000,
                "weight_used": 1000,
                "is_refill": False,
            },
        )
        assert r_arch.status_code == 200
        arch_id = int(r_arch.json()["id"])
        assert client.delete(f"/api/spools/{arch_id}").status_code == 200

        # 2) Create an active low-stock Bambu spool with heavy recent burn rate (needs >=2 rolls)
        r_act = client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "subtype": "Basic",
                "color_name": "Active Green",
                "hex": "#00AE42",
                "label_weight": 1000,
                "weight_used": 920,
                "is_refill": False,
            },
        )
        assert r_act.status_code == 200
        act_id = int(r_act.json()["id"])

        # Seed recent heavy consumption in spool_usage_logs so 30d burn rate recommends >=2 rolls
        import sqlite3
        with sqlite3.connect(db_mod.get_db_path()) as sq:
            for _ in range(3):
                sq.execute(
                    "INSERT INTO spool_usage_logs (spool_id, grams_used, source, created_at) VALUES (?, ?, ?, datetime('now'))",
                    (act_id, 800.0, "print_done"),
                )
            sq.commit()

        dash1 = client.get("/api/dashboard").json()
        fsl1 = dash1["filament_shopping_list"]
        assert fsl1["free_reusable_spools"] >= 1
        item1 = next(it for it in fsl1["items"] if it["spool_id"] == act_id)
        assert item1["recommended_rolls"] >= 2
        assert item1["recommended_refills"] >= 2
        assert item1["recommended_refills"] + item1["recommended_with_spool"] == item1["recommended_rolls"]

        # 3) Edit the ARCHIVED spool to mark it WAS a Refill (is_refill=True)
        r_patch = client.patch(f"/api/spools/{arch_id}", json={"is_refill": True})
        assert r_patch.status_code == 200
        patched = r_patch.json()
        assert patched["is_refill"] is True
        assert patched["archived"] is True

        # 4) Dashboard forecast immediately reflects 0 free archived reusable spools -> 1 fewer Refill recommended
        dash2 = client.get("/api/dashboard").json()
        fsl2 = dash2["filament_shopping_list"]
        assert fsl2["free_reusable_spools"] == fsl1["free_reusable_spools"] - 1
        item2 = next(it for it in fsl2["items"] if it["spool_id"] == act_id)
        assert item2["recommended_refills"] == item1["recommended_refills"] - 1
        assert item2["recommended_with_spool"] == item1["recommended_with_spool"] + 1


def test_pc_and_android_ui_contracts_for_forecast_split_and_archived_refill_toggle():
    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    for token in (
        "function _forecastSplitOf(",
        "function _fmtForecastSplitLabel(",
        "window.addForecastItemToShopping =",
        "total_recommended_refills",
        "total_recommended_with_spool",
        "free_reusable_spools",
        "state._archivedCache",
        "toggleSpoolRefill(${sp.id}, ${!isRef})",
    ):
        assert token in pc_js, f"Missing PC token: {token}"

    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    for token in (
        "function _mobFmtForecastSplit(",
        "function mobShopAddForecastItem(",
        "async function mobAddAllForecastToShopping(",
        "freeArchReusable",
        "x.recRefills",
        "x.recWithSpool",
        "(store.archived_spools || []).find(",
        "mobSetRefill(${idNum}, ${!isRef})",
    ):
        assert token in mob_html, f"Missing Android token: {token}"
