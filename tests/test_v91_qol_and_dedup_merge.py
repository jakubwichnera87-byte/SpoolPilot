"""Regression tests for SpoolPilot v9.1.2 — Shopping +1/Edit, Atomic Spool Merge,
Android offline legacy-op pruning, dead v8 UI removal, and Java Wi-Fi/LTE handoff."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _make_client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    import backend.db as db_mod
    import backend.main as main_mod

    asyncio.run(db_mod.init_db())
    return TestClient(main_mod.app), db_mod


def test_v91_shopping_to_stock_count1_decrement_brand_tare_and_overrides(tmp_path, monkeypatch):
    client, _ = _make_client(tmp_path, monkeypatch)
    with client:
        # Add 3 rolls of Sunlu PLA+ Black (1 with-spool + 2 refills) -> Sunlu default tare is 195g!
        r_add = client.post(
            "/api/shopping-list",
            json={
                "brand": "Sunlu",
                "material": "PLA+",
                "subtype": "",
                "color_name": "Black",
                "rgba": "111111FF",
                "label_weight": 1000.0,
                "qty": 3,
                "refill_qty": 2,
                "spool_qty": 1,
                "is_refill": True,
            },
        )
        assert r_add.status_code == 200, r_add.text
        item_id = r_add.json()["id"]

        # 1. 1-click "+1 spool": decrements qty 3 -> 2 (takes with-spool roll first), applies Sunlu 195g tare!
        r1 = client.post(f"/api/shopping-list/{item_id}/to-stock", json={"count": 1})
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        assert d1["ok"] is True
        assert d1["remaining_qty"] == 2
        assert d1["deleted"] is False
        assert len(d1["spool_ids"]) == 1
        assert d1["with_spool_added"] == 1
        assert d1["refill_added"] == 0

        spools = client.get("/api/spools").json()
        sp1 = next(s for s in spools if s["id"] == d1["spool_ids"][0])
        assert sp1["brand"] == "Sunlu"
        assert sp1["core_weight"] == pytest.approx(195.0)
        assert sp1["is_refill"] is False

        # 2. "Edit before adding" with custom overrides (count=1, custom notes/cost/core_weight) -> qty 2 -> 1
        r2 = client.post(
            f"/api/shopping-list/{item_id}/to-stock",
            json={
                "count": 1,
                "is_refill": True,
                "core_weight": 210.0,
                "cost_per_kg": 49.5,
                "notes": "Promo pack",
            },
        )
        assert r2.status_code == 200, r2.text
        d2 = r2.json()
        assert d2["remaining_qty"] == 1
        assert d2["deleted"] is False
        assert d2["refill_added"] == 1

        spools2 = client.get("/api/spools").json()
        sp2 = next(s for s in spools2 if s["id"] == d2["spool_ids"][0])
        assert sp2["core_weight"] == pytest.approx(210.0)
        assert sp2["cost_per_kg"] == pytest.approx(49.5)
        assert sp2["notes"] == "Promo pack"
        assert sp2["is_refill"] is True

        # 3. Empty-body call (backward-compatible) moves final roll and deletes item
        r3 = client.post(f"/api/shopping-list/{item_id}/to-stock")
        assert r3.status_code == 200, r3.text
        d3 = r3.json()
        assert d3["remaining_qty"] == 0
        assert d3["deleted"] is True
        assert len(client.get("/api/shopping-list").json()["items"]) == 0


def test_v91_spool_duplicate_detection_atomic_merge_and_orphan_cleanup(tmp_path, monkeypatch):
    client, db_mod = _make_client(tmp_path, monkeypatch)

    async def seed():
        conn = await db_mod.get_db()
        try:
            cp = await conn.execute(
                "INSERT INTO printers (name, model, ip_address, serial_number, access_code, is_active) "
                "VALUES ('A1 Mini', 'A1 Mini', '192.168.1.90', '0309CA9999', '12345678', 1)"
            )
            pid = cp.lastrowid

            # Legacy manual Bambu PLA Matte Charcoal (#1E293B from catalog) with print history & notes
            c_man = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, cloud_spool_id, notes) "
                "VALUES ('Bambu Lab', 'PLA', 'Matte', 'Czarny mat', '1E293BFF', 1000.0, 240.0, 501, 'Moja rolka')"
            )
            man_id = c_man.lastrowid

            # Legacy pre-v9 auto-created RFID duplicate of the SAME roll (#000000 from RFID)
            c_rfid = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used, tray_uuid, tag_uid, is_rfid, cloud_spool_id) "
                "VALUES ('Bambu Lab', 'PLA', 'Matte', 'Charcoal', '000000FF', 1000.0, 120.0, 'AABBCCDD11223344556677889900AABB', 'AA11BB22', 1, 502)"
            )
            rfid_id = c_rfid.lastrowid

            # Attach usage log, drying log, and print breakdown to rfid_id (which will be merged into man_id!)
            await conn.execute(
                "INSERT INTO spool_usage_logs (spool_id, grams_used, source, print_title) VALUES (?, 85.0, 'print', 'Bench')",
                (rfid_id,),
            )
            await conn.execute(
                "INSERT INTO spool_drying_logs (spool_id, dried_at, temp_c, duration_hours, notes) VALUES (?, datetime('now'), 55, 4.0, 'Dry 1')",
                (rfid_id,),
            )
            await conn.execute(
                "INSERT INTO prints (printer_id, title, status, filament_grams, slot_breakdown_json) "
                "VALUES (?, 'Test Part', 'completed', 85.0, ?)",
                (pid, json.dumps([{"ams_id": 0, "slot_id": 0, "spool_id": rfid_id, "grams": 85.0}])),
            )
            # Also create an archived spool still stuck in slot_assignments (orphan slot!)
            c_arch = await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, weight_used, archived) "
                "VALUES ('Bambu Lab', 'PLA', 'Old', 'FFFFFFFF', 1000.0, 1000.0, 1)"
            )
            arch_id = c_arch.lastrowid
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (?, 0, 2, ?, 0)",
                (pid, arch_id),
            )
            await conn.commit()
            return man_id, rfid_id
        finally:
            await conn.close()

    man_id, rfid_id = asyncio.run(seed())

    with client:
        r_dup = client.get("/api/spools/duplicates")
        assert r_dup.status_code == 200
        dup_data = r_dup.json()
        assert dup_data["duplicate_count"] == 1
        assert dup_data["orphan_slot_assignments"] == 1
        pair = dup_data["pairs"][0]
        assert pair["reason"] == "rfid_manual_pair"
        assert {pair["keep"]["id"], pair["duplicate"]["id"]} == {man_id, rfid_id}

        # Merge rfid_id -> man_id (keeping user's manual spool & Polish name, pulling RFID tag!)
        r_m = client.post(
            "/api/spools/merge",
            json={"keep_spool_id": man_id, "merge_spool_id": rfid_id, "weight_mode": "max"},
        )
        assert r_m.status_code == 200, r_m.text
        md = r_m.json()
        assert md["keep_spool_id"] == man_id
        assert md["deleted_spool_id"] == rfid_id
        assert md["weight_used"] == pytest.approx(240.0)

        # Verify kept spool now has RFID + preserved notes + 0 duplicates left!
        spools_after = client.get("/api/spools").json()
        assert len(spools_after) == 1
        kept = spools_after[0]
        assert kept["id"] == man_id
        assert kept["is_rfid"] is True
        assert kept["tray_uuid"] == "AABBCCDD11223344556677889900AABB"
        assert kept["color_name"] == "Czarny mat"
        assert kept["notes"] == "Moja rolka"

        # Verify secondary cloud_spool_id (502) received tombstone so Cloud won't resurrect it!
        async def check_db():
            conn = await db_mod.get_db()
            try:
                tomb = await (await conn.execute("SELECT cloud_spool_id FROM deleted_cloud_spools WHERE cloud_spool_id = 502")).fetchone()
                assert tomb is not None
                logs_cnt = (await (await conn.execute("SELECT COUNT(*) AS c FROM spool_usage_logs WHERE spool_id = ?", (man_id,))).fetchone())["c"]
                assert logs_cnt == 1
                dry_cnt = (await (await conn.execute("SELECT COUNT(*) AS c FROM spool_drying_logs WHERE spool_id = ?", (man_id,))).fetchone())["c"]
                assert dry_cnt == 1
                pr_row = await (await conn.execute("SELECT slot_breakdown_json FROM prints WHERE title = 'Test Part'")).fetchone()
                bd = json.loads(pr_row["slot_breakdown_json"])
                assert bd[0]["spool_id"] == man_id
            finally:
                await conn.close()

        asyncio.run(check_db())

        # Cleanup orphan slot assignment
        r_cl = client.post("/api/spools/cleanup-orphans")
        assert r_cl.status_code == 200
        assert r_cl.json()["removed_slot_assignments"] == 1
        assert client.get("/api/spools/duplicates").json()["orphan_slot_assignments"] == 0


def test_v91_mobile_sync_ops_shop_to_stock_and_legacy_v8_op_retirement(tmp_path, monkeypatch):
    client, _ = _make_client(tmp_path, monkeypatch)
    with client:
        r_add = client.post(
            "/api/shopping-list",
            json={"brand": "Bambu Lab", "material": "PLA", "subtype": "Basic", "color_name": "Jade White", "rgba": "FFFFFFFF", "qty": 2},
        )
        item_id = r_add.json()["id"]

        r_sync = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {"op_id": "op_shop_1", "kind": "shop_to_stock", "shop_item_id": item_id, "shop_count": 1},
                    {"op_id": "op_old_q", "kind": "queue_add", "queue_data": {"title": "Legacy"}},
                    {"op_id": "op_old_o", "kind": "order_create"},
                    {"op_id": "op_old_p", "kind": "smart_plug_power"},
                ]
            },
        )
        assert r_sync.status_code == 200, r_sync.text
        sd = r_sync.json()
        assert sd["applied"] == 1
        assert sd["skipped_duplicates"] == 3
        assert sd["unapplied_op_ids"] == []
        assert sd["failed_op_ids"] == []
        # Shopping item decremented 2 -> 1 and 1 spool added!
        assert client.get("/api/shopping-list").json()["items"][0]["qty"] == 1
        assert len(client.get("/api/spools").json()) == 1


def test_v91_zero_dead_v8_urls_and_java_handoff_and_version_parity():
    dead_re = re.compile(r"/api/(?:smart-plug|orders|queue|library|sdcard|preflight|spools/scan-label|streamdeck)\b")
    for rel in ("frontend/app.js", "frontend/gcode_studio.js", "android/assets/www/index.html"):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        hits = dead_re.findall(txt)
        assert not hits, f"{rel} still contains dead v8 API URLs: {hits[:5]}"
    assert "/install-filament" not in (ROOT / "frontend/gcode_studio.js").read_text(encoding="utf-8")

    # Android MOB_I18N has ONLY pl & en (no de/es/fr/cs blocks!)
    and_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    m_i18n = re.search(r"const MOB_I18N\s*=\s*\{.*?\n\s*\};", and_html, flags=re.S)
    assert m_i18n is not None
    for removed_lang in ("de:", "es:", "fr:", "cs:"):
        assert f"\n    {removed_lang}" not in m_i18n.group(0)

    # Android Java Wi-Fi/LTE handoff & smart widget refresh + transport badge
    pps = (ROOT / "android/src/app/bambuspool/PrintProgressService.java").read_text(encoding="utf-8")
    assert "onCapabilitiesChanged" in pps
    assert "onLost" in pps
    assert "15000L" in pps and "300000L" in pps
    widget_java = (ROOT / "android/src/app/bambuspool/PrinterAppWidget.java").read_text(encoding="utf-8")
    assert 'store.optJSONObject("ai_guard")' not in widget_java
    assert "LAN" in widget_java and "Cloud" in widget_java

    # Version parity 9.3.2 / versionCode 196
    from backend.main import app

    assert app.version == "9.3.2"
    assert 'APP_VERSION = "9.3.2"' in (ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert '#define AppVersion "9.3.2"' in (ROOT / "installer.iss").read_text(encoding="utf-8")
    manifest = (ROOT / "android/AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:versionCode="197"' in manifest
    assert 'android:versionName="9.3.2"' in manifest

    # Virtual RFID & dead /api/ams/virtual-rfid / lite-unlock / dryer-feed completely removed from UI & API callers
    for rel in ("frontend/app.js", "android/assets/www/index.html", "android/assets/www/gcode_studio_mobile.js"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "/api/ams/virtual-rfid" not in src, f"{rel} still calls /api/ams/virtual-rfid"
        assert "/api/ams/lite-unlock" not in src, f"{rel} still calls /api/ams/lite-unlock"
        assert "/api/ams/dryer-feed" not in src, f"{rel} still calls /api/ams/dryer-feed"
        assert "/install-filament" not in src, f"{rel} still calls /install-filament"
    assert "sm-auto-vrfid" not in and_html
    assert "pushMobVirtualRfid(" not in and_html
    assert "writeVirtualRfidToSlot(" not in (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    app_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    assert "openPcDryerFeedForSlot(" not in app_js
    assert "openQrModal(" not in app_js
    assert '<div class="card hidden" id="mob-ai-guard-card">' in and_html
    mob_gs = (ROOT / "android/assets/www/gcode_studio_mobile.js").read_text(encoding="utf-8")
    assert "${nCnt}" not in mob_gs, "gcode_studio_mobile.js must not reference undefined nCnt!"


def test_v91_android_gcode_studio_renders_all_views_without_errors():
    """Live headless Chromium CDP regression test: Android G-code Studio renders cleanly with 0 JS exceptions."""
    import http.server
    import shutil
    import socket
    import socketserver
    import subprocess
    import tempfile
    import threading
    import time
    import urllib.request
    import websockets

    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not chrome:
        pytest.skip("No Chromium/Chrome binary available for live CDP test")

    class _Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(ROOT / "android/assets/www"), **kw)

        def log_message(self, *a):
            pass

    srv = socketserver.TCPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        dbg_port = s.getsockname()[1]

    udir = tempfile.mkdtemp(prefix="sp_v91_gs_cdp_")
    proc = subprocess.Popen(
        [
            chrome,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            f"--remote-debugging-port={dbg_port}",
            f"--user-data-dir={udir}",
            f"http://127.0.0.1:{port}/index.html",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ws_url = None
        target_prefix = f"http://127.0.0.1:{port}/"
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{dbg_port}/json", timeout=1) as r:
                    for pg in json.loads(r.read().decode()):
                        if (
                            pg.get("type") == "page"
                            and pg.get("webSocketDebuggerUrl")
                            and str(pg.get("url") or "").startswith(target_prefix)
                        ):
                            ws_url = pg["webSocketDebuggerUrl"]
                            break
                if ws_url:
                    break
            except Exception:
                pass
            time.sleep(0.2)
        assert ws_url, "Chromium CDP websocket failed to start"

        async def _verify():
            errs = []
            async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
                seq = 0

                async def call(method, params=None):
                    nonlocal seq
                    seq += 1
                    cid = seq
                    await ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
                    while True:
                        msg = json.loads(await ws.recv())
                        if msg.get("method") == "Runtime.exceptionThrown":
                            det = msg["params"]["exceptionDetails"]
                            errs.append(det.get("exception", {}).get("description") or det.get("text"))
                        if msg.get("id") == cid:
                            return msg

                await call("Runtime.enable")
                await call("Page.enable")
                js = """
                (async () => {
                  const deadline = Date.now() + 12000;
                  while (Date.now() < deadline) {
                    if (
                      document.readyState === "complete" &&
                      document.getElementById("p-gcode") &&
                      typeof mobTab === "function" &&
                      typeof window.initMobGcodeStudio === "function" &&
                      typeof window.mobGsSetView === "function"
                    ) break;
                    await new Promise(r => setTimeout(r, 100));
                  }
                  const out = {};
                  mobTab("gcode");
                  await new Promise(r => setTimeout(r, 300));
                  const root = document.getElementById("mob-gcode-root");
                  out.paneActive = Boolean(document.getElementById("p-gcode")?.classList.contains("act"));
                  out.rootTextLen = (root?.innerText || "").trim().length;
                  for (const v of ["presets", "melodies", "wizard", "tools", "nozzles"]) {
                    window.mobGsSetView(v);
                    await new Promise(r => setTimeout(r, 120));
                    const body = document.getElementById("mob-gs-body");
                    out["view_" + v] = (body?.innerText || "").trim().length;
                  }
                  out.hasVrfidCheckbox = Boolean(document.getElementById("sm-auto-vrfid"));
                  return out;
                })()
                """
                res = {}
                for _attempt in range(5):
                    raw = await call("Runtime.evaluate", {"expression": js, "awaitPromise": True, "returnByValue": True})
                    if "error" not in raw:
                        res = raw.get("result", {})
                        break
                    await asyncio.sleep(0.3)
                assert not res.get("exceptionDetails"), f"Runtime.evaluate exception: {res.get('exceptionDetails')}"
                assert not errs, f"JS exceptions while rendering Android G-code Studio: {errs}"
                val = res.get("result", {}).get("value") or {}
                assert val.get("paneActive") is True
                assert val.get("rootTextLen", 0) > 100
                for v in ("presets", "melodies", "wizard", "tools", "nozzles"):
                    assert val.get(f"view_{v}", 0) > 50, f"Subview {v} rendered blank: {val}"
                assert val.get("hasVrfidCheckbox") is False

        asyncio.run(_verify())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        srv.shutdown()
        shutil.rmtree(udir, ignore_errors=True)


def test_v91_bambu_cloud_and_lan_universal_slot_sync_nonrfid_external_and_unload(tmp_path, monkeypatch):
    """Works over Bambu Cloud MQTT (no LAN-Only needed) & LAN MQTT:
    matches non-RFID spools in AMS + External vt_tray, clears unloaded slots, respects manual_lock."""
    _, db_mod = _make_client(tmp_path, monkeypatch)
    from backend.printer_hub import EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID, PrinterHub

    async def scenario():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            cp = await conn.execute(
                "INSERT INTO printers (name, model, ip_address, serial_number, access_code, is_active) "
                "VALUES ('A1 Mini', 'A1 Mini', '', '0309CA7777', '', 1)"
            )
            pid = int(cp.lastrowid)
            c1 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('eSUN', 'PETG', '', 'Ocean Blue', '0055FFFF', 1000.0, 100.0)"
            )
            sp_esun = int(c1.lastrowid)
            c2 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Sunlu', 'PLA', 'Matte', 'Sakura Pink', 'FF88AAFF', 1000.0, 50.0)"
            )
            sp_ext = int(c2.lastrowid)
            c3 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, rgba, label_weight, weight_used) "
                "VALUES ('Rosa3D', 'PLA', '', 'Locked Green', '00AA44FF', 1000.0, 0.0)"
            )
            sp_locked = int(c3.lastrowid)
            # Explicitly locked slot (0, 2) must never be cleared or overwritten
            await conn.execute(
                "INSERT INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (?, 0, 2, ?, 1)",
                (pid, sp_locked),
            )
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        hub.state["printer_id"] = pid
        hub.state["gcode_state"] = "IDLE"
        hub.state["cloud_mqtt_connected"] = True  # Cloud MQTT mode, NO LAN-Only!

        # 1. Bambu Cloud MQTT reports non-RFID eSUN PETG Blue in AMS slot A2 (0, 1) + External Sunlu PLA Pink
        await hub._update_ams_and_trays({
            "gcode_state": "IDLE",
            "ams": {
                "ams": [{
                    "id": "0",
                    "tray": [
                        {"id": "1", "tray_type": "PETG", "tray_sub_brands": "eSUN PETG", "tray_color": "0055FFFF", "remain": -1},
                        {"id": "2"},  # empty report on manually locked slot -> must keep manual_lock=1
                    ],
                }],
            },
            "vt_tray": {
                "tray_type": "PLA",
                "tray_sub_brands": "Sunlu PLA Matte",
                "tray_color": "FF88AAFF",
            },
        })

        conn = await db_mod.get_db()
        try:
            rows = {
                (int(r["ams_id"]), int(r["slot_id"])): int(r["spool_id"])
                for r in await (await conn.execute("SELECT ams_id, slot_id, spool_id FROM slot_assignments WHERE printer_id = ?", (pid,))).fetchall()
            }
        finally:
            await conn.close()

        assert rows.get((0, 1)) == sp_esun
        assert rows.get((EXTERNAL_AMS_ID, EXTERNAL_SLOT_ID)) == sp_ext
        assert rows.get((0, 2)) == sp_locked

        # 2. User physically removes eSUN PETG from A2 (0, 1) and puts it into A4 (0, 3)
        await hub._update_ams_and_trays({
            "gcode_state": "IDLE",
            "ams": {
                "ams": [{
                    "id": "0",
                    "tray": [
                        {"id": "1"},
                        {"id": "3", "tray_type": "PETG", "tray_sub_brands": "eSUN PETG", "tray_color": "0055FFFF", "remain": -1},
                    ],
                }],
            },
        })

        conn = await db_mod.get_db()
        try:
            rows2 = {
                (int(r["ams_id"]), int(r["slot_id"])): int(r["spool_id"])
                for r in await (await conn.execute("SELECT ams_id, slot_id, spool_id FROM slot_assignments WHERE printer_id = ?", (pid,))).fetchall()
            }
        finally:
            await conn.close()

        assert (0, 1) not in rows2, "Unloaded unlocked AMS slot should auto-clear!"
        assert rows2.get((0, 3)) == sp_esun, "Moved spool should auto-assign to new slot A4!"
        assert rows2.get((0, 2)) == sp_locked, "Manually locked slot must remain untouched!"

    asyncio.run(scenario())


def test_v912_ams_sync_bitmask_int_stale_tag_clear_post_spool_resync_and_sync_now(tmp_path, monkeypatch):
    """Covers integer tray_exist_bits (15 vs 13), stale tag_uid clearing across RFID->non-RFID swaps,
    instant auto-snap when adding a spool after AMS telemetry, and POST /api/ams/sync-now unlock."""
    client, db_mod = _make_client(tmp_path, monkeypatch)
    import backend.main as main_mod

    with client:
        r_pr = client.post(
            "/api/printers",
            json={"name": "A1 Mini", "model": "A1 Mini", "ip_address": "", "serial_number": "0309AMS912", "access_code": ""},
        )
        assert r_pr.status_code == 200
        pid = int(r_pr.json()["id"])
        hub = main_mod.hub
        hub.state["printer_id"] = pid
        hub.state["gcode_state"] = "IDLE"
        hub.state["cloud_mqtt_connected"] = True

        # 1. Integer tray_exist_bits=15 (all 4 slots present; previously int("15", 16)==21 broke slot 1!)
        # Slot 0 has Bambu RFID with tag_uid; Slot 1 has non-RFID Sunlu PETG Red (not yet in inventory!)
        asyncio.run(hub._update_ams_and_trays({
            "gcode_state": "IDLE",
            "ams": {
                "tray_exist_bits": 15,
                "ams": [{
                    "id": "0",
                    "tray": [
                        {"id": "0", "tray_type": "PLA", "tray_sub_brands": "PLA Basic", "tray_color": "000000FF", "tray_uuid": "RFID99887766554433221100AABBCCDD", "tag_uid": "OLDTAG99", "remain": 90},
                        {"id": "1", "tray_type": "PETG", "tray_sub_brands": "Sunlu PETG", "tray_color": "FF0000FF", "remain": -1},
                    ],
                }],
            },
        }))
        assert hub.state["ams_trays"]["0:1"]["present"] is True, "Integer tray_exist_bits=15 must keep slot 1 present!"

        # 2. User now adds Sunlu PETG Red to inventory -> POST /api/spools must immediately auto-snap it into slot A2 (0:1)!
        r_sp = client.post(
            "/api/spools",
            json={"brand": "Sunlu", "material": "PETG", "subtype": "", "color_name": "Red", "rgba": "FF0000FF", "label_weight": 1000},
        )
        assert r_sp.status_code == 200
        sunlu_id = int(r_sp.json()["id"])
        dash = client.get("/api/dashboard").json()
        slot_a2 = next(sl for sl in dash["slots"] if sl["ams_id"] == 0 and sl["slot_id"] == 1)
        assert slot_a2["spool"] is not None and int(slot_a2["spool"]["id"]) == sunlu_id

        # 3. Swap slot A1 (0:0) from Bambu RFID to non-RFID (tray_uuid zeroed, tag_uid omitted!) -> must NOT bleed OLDTAG99!
        asyncio.run(hub._update_ams_and_trays({
            "gcode_state": "IDLE",
            "ams": {
                "tray_exist_bits": 13,  # binary 1101 -> slot 1 unloaded!
                "ams": [{
                    "id": "0",
                    "tray": [
                        {"id": "0", "tray_type": "PETG", "tray_sub_brands": "Sunlu PETG", "tray_color": "FF0000FF", "tray_uuid": "00000000000000000000000000000000"},
                    ],
                }],
            },
        }))
        assert hub.state["ams_trays"]["0:0"]["is_rfid"] is False, "Stale tag_uid must not bleed after RFID->non-RFID swap!"
        assert hub.state["ams_trays"]["0:0"]["tag_uid"] == ""
        assert hub.state["ams_trays"]["0:1"]["present"] is False, "tray_exist_bits=13 must clear slot 1!"

        # 4. Manually lock slot A1 with a different spool, then call POST /api/ams/sync-now (unlock_slots=True) -> restores Bambu AMS truth!
        r_other = client.post(
            "/api/spools",
            json={"brand": "Rosa3D", "material": "PLA", "subtype": "", "color_name": "Yellow", "rgba": "FFFF00FF", "label_weight": 1000},
        )
        other_id = int(r_other.json()["id"])
        client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": other_id, "manual_lock": True})
        r_sync = client.post("/api/ams/sync-now", json={"unlock_slots": True, "request_pushall": True})
        assert r_sync.status_code == 200
        sd = r_sync.json()
        assert sd["ok"] is True
        assert sd["unlocked_slots"] >= 1
        dash2 = client.get("/api/dashboard").json()
        slot_a1 = next(sl for sl in dash2["slots"] if sl["ams_id"] == 0 and sl["slot_id"] == 0)
        assert slot_a1["spool"] is not None and int(slot_a1["spool"]["id"]) == sunlu_id
        slot_a2_after = next(sl for sl in dash2["slots"] if sl["ams_id"] == 0 and sl["slot_id"] == 1)
        assert slot_a2_after["spool"] is None



