"""Regression tests for v8.3.45: Per-Filament Usage History on Windows (PC) & Android (Online + Offline)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def test_spool_logs_api_enriched_with_print_printer_metadata_and_legacy_fallback(tmp_path, monkeypatch):
    """GET /api/spools/{id}/logs must join print/printer metadata, deduplicate print_ids, and include legacy prints."""
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setattr(db_mod, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "spoolpilot_v8345.db")

    async def _seed():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            cur_p = await conn.execute(
                "INSERT INTO printers (name, serial_number, ip_address, access_code, model, brand, driver_type, is_active) "
                "VALUES ('Bambu P1S Workshop', '01P00HIST01', '192.168.1.90', '12345678', 'P1S', 'Bambu Lab', 'bambu', 1)"
            )
            printer_id = int(cur_p.lastrowid)
            cur_s = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Matte', 'Ivory White', 'FFFFFFFF', 1000, 115.5)"
            )
            spool_id = int(cur_s.lastrowid)

            # Print 1: logged in spool_usage_logs with thumbnail & duration
            cur_pr1 = await conn.execute(
                """
                INSERT INTO prints (printer_id, title, filename, status, filament_grams, cost_pln, duration_seconds, thumbnail_file, completed_at)
                VALUES (?, 'Gridfinity Bin 4x2', 'bin.3mf', 'completed', 65.5, 5.80, 4200, 'bin_thumb.png', '2026-12-03 10:15:00')
                """,
                (printer_id,),
            )
            pr1_id = int(cur_pr1.lastrowid)
            await conn.execute(
                """
                INSERT INTO spool_usage_logs (spool_id, print_id, printer_id, print_title, grams_used, cost_pln, status, source, created_at)
                VALUES (?, ?, ?, 'Gridfinity Bin 4x2', 65.5, 5.80, 'completed', 'lan', '2026-12-03 10:15:00')
                """,
                (spool_id, pr1_id, printer_id),
            )

            # Print 2: failed print logged in spool_usage_logs
            cur_pr2 = await conn.execute(
                """
                INSERT INTO prints (printer_id, title, filename, status, filament_grams, cost_pln, duration_seconds, completed_at)
                VALUES (?, '3DBenchy Test', 'benchy.3mf', 'failed', 18.0, 1.60, 1100, '2026-12-03 11:30:00')
                """,
                (printer_id,),
            )
            pr2_id = int(cur_pr2.lastrowid)
            await conn.execute(
                """
                INSERT INTO spool_usage_logs (spool_id, print_id, printer_id, print_title, grams_used, cost_pln, status, source, created_at)
                VALUES (?, ?, ?, '3DBenchy Test', 18.0, 1.60, 'failed', 'cloud', '2026-12-03 11:30:00')
                """,
                (spool_id, pr2_id, printer_id),
            )

            # Print 3: legacy/pre-ledger print linked ONLY via prints.slot_breakdown_json (no spool_usage_logs row)
            import json as _json
            bd_json = _json.dumps([{"spool_id": spool_id, "grams": 32.0, "cost_pln": 2.85}])
            await conn.execute(
                """
                INSERT INTO prints (printer_id, title, filename, status, source, filament_grams, cost_pln, duration_seconds, slot_breakdown_json, completed_at)
                VALUES (?, 'Legacy Holder', 'holder.3mf', 'completed', 'legacy', 32.0, 2.85, 2400, ?, '2026-12-02 18:00:00')
                """,
                (printer_id, bd_json),
            )
            await conn.commit()
            return spool_id
        finally:
            await conn.close()

    spool_id = asyncio.run(_seed())

    with TestClient(main_mod.app) as client:
        r = client.get(f"/api/spools/{spool_id}/logs")
        assert r.status_code == 200
        logs = r.json()
        assert len(logs) == 3, f"Expected 3 logs (2 ledger + 1 legacy), got {len(logs)}"

        # Ordered newest first
        assert logs[0]["print_title"] == "3DBenchy Test"
        assert logs[0]["print_status"] == "failed"
        assert logs[0]["printer_name"] == "Bambu P1S Workshop"
        assert logs[0]["duration_seconds"] == 1100
        assert logs[0]["source"] == "cloud"

        assert logs[1]["print_title"] == "Gridfinity Bin 4x2"
        assert logs[1]["thumbnail_url"] == "/thumbnails/bin_thumb.png"
        assert logs[1]["grams_used"] == 65.5

        assert logs[2]["print_title"] == "Legacy Holder"
        assert logs[2]["source"] == "legacy"
        assert logs[2]["grams_used"] == 32.0

        # Mobile bundle MUST include spool_usage_logs for offline Android access
        mb = client.get("/api/mobile/bundle")
        assert mb.status_code == 200
        bundle = mb.json()
        assert "spool_usage_logs" in bundle
        b_logs = [x for x in bundle["spool_usage_logs"] if int(x["spool_id"]) == spool_id]
        assert len(b_logs) >= 2
        assert any(x["print_title"] == "Gridfinity Bin 4x2" and x["printer_name"] == "Bambu P1S Workshop" for x in b_logs)


def test_pc_and_android_spool_usage_history_ui_wiring():
    """Verify PC & Android expose per-filament usage history with filters, KPIs, and clean PL->EN reset."""
    app_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    assert "function renderSpoolLogsModalView()" in app_js
    assert "window.exportSpoolLogsCsv = () =>" in app_js
    assert "window.setSpoolLogsFilter = (flt) =>" in app_js
    assert 'onclick="openSpoolLogsModal(${sp.id})"' in app_js

    aw = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    assert 'id="sm-usage-logs-card"' in aw
    assert "function getMobSpoolUsageLogsLocal(spoolId)" in aw
    assert "async function renderSpoolModalUsageLogs(" in aw
    assert "spool_usage_logs:" in aw
    assert "openSpoolSheet(${idNum}, 'usage')" in aw
    assert 'const smUsageList = document.getElementById("sm-usage-logs-list");' in aw
