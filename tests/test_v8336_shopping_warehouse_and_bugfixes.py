"""Regression tests for SpoolPilot v8.3.36:
- Filament Warehouse panel inside Shopping List (Android + PC) & offline `catalog_colors` in `/api/mobile/bundle`
- Lossless JSON backup restore for mixed `refill_qty`/`spool_qty` shopping splits, `source_spool_id`, and `archived_spools`
- `POST /api/shopping-list` blank brand/material dedupe and `source_spool_id`/`note` backfill on merge
- Malformed `spool_refill` sync-op reported in `unapplied_op_ids` instead of silently dropped
- Bambu Cloud healing of orphan-reconciled `failed / 0g` prints when Cloud confirms `completed`
- Android WebView & Native Java hardening contracts (cold-start widget preservation, `MqttHelper.optStr`, `clearUiListener`, QR `store.settings.preferred_conn_mode`, offline temp-spool sync guards).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend import bambu_cloud as bc_mod
from backend import db as db_mod
from backend import main as m

REPO_ROOT = Path(__file__).resolve().parent.parent
PC_APP_JS = REPO_ROOT / "frontend" / "app.js"
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"
JAVA_DIR = REPO_ROOT / "android" / "src" / "app" / "bambuspool"


def test_mobile_bundle_includes_catalog_colors_and_json_backup_preserves_refill_split_and_archived(tmp_path, monkeypatch):
    """/api/mobile/bundle must include catalog_colors for offline Android Shopping List,
    and JSON backup restore must preserve mixed refill_qty/spool_qty, source_spool_id, and archived_spools."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        sp_act = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 200, "is_refill": False,
        }).json()
        sp_arch = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PETG", "subtype": "Basic",
            "color_name": "White", "rgba": "FFFFFFFF", "label_weight": 1000, "weight_used": 980, "is_refill": True,
        }).json()
        assert client.delete(f"/api/spools/{sp_arch['id']}").status_code == 200

        sh = client.post("/api/shopping-list", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Black", "color_hex": "#000000",
            "qty": 4, "refill_qty": 2, "spool_qty": 2, "source_spool_id": sp_act["id"],
        }).json()
        assert sh["qty"] == 4 and sh["refill_qty"] == 2 and sh["spool_qty"] == 2

        bundle = client.get("/api/mobile/bundle").json()
        assert isinstance(bundle.get("catalog_colors"), list) and len(bundle["catalog_colors"]) >= 50
        assert any(c["manufacturer"] == "Bambu Lab" and c["material"] == "PETG Basic" for c in bundle["catalog_colors"])
        assert any(s["id"] == sp_arch["id"] for s in bundle["archived_spools"])

        # Restore that exact mobile bundle (separate spools + archived_spools + mixed shopping split)
        res = client.post(
            "/api/backup/import?force=true",
            files={"file": ("mobile_backup.json", json.dumps(bundle).encode("utf-8"), "application/json")},
        )
        assert res.status_code == 200 and res.json()["ok"] is True

        all_spools = client.get("/api/spools?include_archived=true").json()
        by_id = {s["id"]: s for s in all_spools}
        assert sp_act["id"] in by_id and by_id[sp_act["id"]]["archived"] is False
        assert sp_arch["id"] in by_id and by_id[sp_arch["id"]]["archived"] is True

        restored_shop = client.get("/api/shopping-list").json()["items"]
        assert len(restored_shop) == 1
        assert restored_shop[0]["qty"] == 4
        assert restored_shop[0]["refill_qty"] == 2
        assert restored_shop[0]["spool_qty"] == 2
        assert restored_shop[0]["source_spool_id"] == sp_act["id"]


def test_shopping_blank_brand_dedupe_merge_backfill_and_malformed_spool_refill_op(tmp_path, monkeypatch):
    """Blank brand/material must dedupe against defaulted Bambu Lab/PLA, backfill source_spool_id/note on merge,
    and malformed spool_refill sync-op without is_refill must be reported in unapplied_op_ids."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        sp = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Red", "rgba": "FF0000FF", "label_weight": 1000, "weight_used": 100,
        }).json()

        r1 = client.post("/api/shopping-list", json={
            "brand": "", "material": "", "subtype": "Basic", "color_name": "Red", "qty": 1, "is_refill": False,
        }).json()
        r2 = client.post("/api/shopping-list", json={
            "brand": "", "material": "", "subtype": "Basic", "color_name": "Red",
            "qty": 2, "is_refill": True, "source_spool_id": sp["id"], "note": "Promo pack",
        }).json()
        assert r2["id"] == r1["id"]
        assert r2["qty"] == 3 and r2["refill_qty"] == 2 and r2["spool_qty"] == 1
        assert r2["source_spool_id"] == sp["id"]
        assert r2["note"] == "Promo pack"

        # Malformed spool_refill (missing is_refill) must NOT be silently marked processed
        sync = client.post("/api/mobile/sync-ops", json={
            "ops": [{"op_id": "op-bad-refill", "kind": "spool_refill", "spool_id": sp["id"]}]
        }).json()
        assert "op-bad-refill" in sync["unapplied_op_ids"]
        assert sync["applied"] == 0


def test_cloud_sync_heals_orphan_reconciled_failed_0g_when_cloud_confirms_completed(tmp_path, monkeypatch):
    """If PC reboot reconciled an open LAN print as failed/0g while printer was IDLE,
    subsequent Bambu Cloud completed task must heal it to completed and deduct filament."""
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    with TestClient(m.app) as client:
        sp = client.post("/api/spools", json={
            "brand": "Bambu Lab", "material": "PLA", "subtype": "Basic",
            "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 0,
        }).json()
        sp_id = sp["id"]

        now_utc = datetime.now(timezone.utc)
        started_sql = (now_utc - timedelta(hours=1, minutes=20)).strftime("%Y-%m-%d %H:%M:%S")
        ended_dt = now_utc - timedelta(minutes=25)

        conn = sqlite3.connect(db_mod.get_db_path())
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bambu_cloud_token', 'tok_test')")
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bambu_cloud_region', 'global')")
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('cloud_baseline_task_id', '100')")
        cur_p = conn.execute(
            "INSERT INTO printers (name, model, driver_type, ip_address, access_code, serial_number, ams_type, mounted_spool_id, is_active) VALUES ('A1 Test', 'A1', 'bambu', '192.168.1.50', '12345678', 'SN_ORPHAN_1', 'none', ?, 1)",
            (sp_id,),
        )
        pr_id = cur_p.lastrowid
        # Orphan-reconciled failed/0g LAN row with no cloud_task_id
        conn.execute(
            """
            INSERT INTO prints (printer_id, title, filename, status, source, filament_grams, cost_pln, duration_seconds, grams_deducted, started_at, completed_at)
            VALUES (?, 'Gridfinity Tray', 'Gridfinity_Tray.3mf', 'failed', 'lan', 0.0, 0.0, 0, 0, ?, ?)
            """,
            (pr_id, started_sql, ended_dt.strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
        conn.close()

        async def fake_fetch_tasks(token, region, limit=30, offset=0):
            return {
                "hits": [{
                    "id": 900200,
                    "title": "Gridfinity Tray",
                    "status": 2,
                    "weight": 42.5,
                    "costTime": 3300,
                    "startTime": (now_utc - timedelta(hours=1, minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "endTime": ended_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "deviceId": "SN_ORPHAN_1",
                    "amsDetailMapping": [{"filamentType": "PLA", "targetColor": "000000FF", "weight": 42.5}],
                }]
            }

        monkeypatch.setattr(bc_mod, "fetch_cloud_tasks", fake_fetch_tasks)
        res = client.post("/api/cloud/sync")
        assert res.status_code == 200

        prints = client.get("/api/prints").json()["items"]
        assert len(prints) == 1
        assert prints[0]["status"] == "completed"
        assert float(prints[0]["filament_grams"]) >= 42.0
        assert prints[0]["grams_deducted"] == 1

        sp_after = [s for s in client.get("/api/spools").json() if s["id"] == sp_id][0]
        assert sp_after["weight_used"] >= 42.0


def test_shopping_warehouse_panel_and_android_native_hardening_contracts():
    """Verify Shopping Warehouse panels on PC & Android and Native Java widget/lifecycle bugfixes."""
    pc_js = PC_APP_JS.read_text(encoding="utf-8")
    mob_html = ANDROID_HTML.read_text(encoding="utf-8")
    mqtt_java = (JAVA_DIR / "MqttHelper.java").read_text(encoding="utf-8")
    svc_java = (JAVA_DIR / "PrintProgressService.java").read_text(encoding="utf-8")
    wid_java = (JAVA_DIR / "PrinterAppWidget.java").read_text(encoding="utf-8")
    act_java = (JAVA_DIR / "MainActivity.java").read_text(encoding="utf-8")

    # PC & Android Shopping Warehouse panel + race guards
    assert "renderPcShopWarehouseRows" in pc_js
    assert 'id="pc-shop-wh-search"' in pc_js
    assert "state._shopReqSeq" in pc_js
    assert "renderMobShopWarehouseRows" in mob_html
    assert 'id="mob-shop-wh-search"' in mob_html
    assert "const shopIdMap = {};" in mob_html
    assert "const _mobShopBoughtBusy = new Set();" in mob_html
    assert 'if (store.settings?.preferred_conn_mode === "standalone")' in mob_html
    assert 'store.preferred_conn_mode === "standalone"' not in mob_html

    # Native Java fixes
    assert "public static String optStr(" in mqtt_java
    assert "public static void clearUiListener(" in svc_java
    assert "boolean hadPrevSerial = !serial.isEmpty();" in svc_java
    assert "MqttHelper.optStr(" in wid_java
    assert "PrintProgressService.clearUiListener(this" in act_java
    assert "PrintProgressService.hasPrinterSerial(this)" in act_java
    assert "writeStreamToPublicDownloads(nm, \"application/vnd.android.package-archive\", fis)" in act_java
