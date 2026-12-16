"""Regression tests for SpoolPilot v9.5.7:
1. Diagnostic & Debug Logging (PC backend + secret redaction + live toggle + API + download + Android UI)
2. Historical cloud_task_spool_map sync (multi-print AMS slot swaps while PC is OFF: pre-import AND retroactive re-attribution)
3. Android startup OFFLINE->RUNNING flash fix (preserve pre-fetched cover & jobGrams, still reset on FINISH->RUNNING)
4. Version parity 9.5.7 (versionCode="208")
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend import bambu_cloud, db, debug_logger, main as main_mod
from tests._cdp_browser import AndroidStaticServer, CdpBrowser

ROOT = Path(__file__).resolve().parents[1]


def _run(coro):
    return asyncio.run(coro)


def _isolate(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db._DB_INITIALIZED = False


def test_v954_version_parity() -> None:
    assert main_mod.app.version == "9.5.7"
    assert 'APP_VERSION = "9.5.7"' in (ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert '#define AppVersion "9.5.7"' in (ROOT / "installer.iss").read_text(encoding="utf-8")
    man = (ROOT / "android/AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:versionName="9.5.7"' in man
    assert 'android:versionCode="208"' in man
    assert 'return "9.5.7";' in (ROOT / "android/src/app/bambuspool/MainActivity.java").read_text(encoding="utf-8")
    assert "SpoolPilot-Android/9.5.7" in (ROOT / "android/src/app/bambuspool/MqttHelper.java").read_text(encoding="utf-8")
    mob_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    assert "<title>SpoolPilot v9.5.7" in mob_html


def test_v954_debug_logger_redaction_and_endpoints(tmp_path: Path, monkeypatch) -> None:
    """Verify secret redaction, live toggle via PATCH /api/settings, ring buffer, clear, and .txt download."""
    _isolate(tmp_path, monkeypatch)

    # Unit check on redact_secrets
    fake_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    raw = (
        f"Authorization: Bearer super_secret_token_9999 "
        f"jwt={fake_jwt} access_code=87654321 bambu_cloud_token=tok_secret_abc password=MyPass123"
    )
    redacted = debug_logger.redact_secrets(raw)
    assert fake_jwt not in redacted
    assert "super_secret_token_9999" not in redacted
    assert "87654321" not in redacted
    assert "tok_secret_abc" not in redacted
    assert "MyPass123" not in redacted
    assert "[REDACTED_JWT]" in redacted
    assert "[REDACTED_TOKEN]" in redacted
    assert "[REDACTED]" in redacted

    with TestClient(main_mod.app) as client:
        # Enable debug logging live via PATCH /api/settings
        r_on = client.patch("/api/settings", json={"debug_logging": "true"})
        assert r_on.status_code == 200
        assert debug_logger.is_debug_logging_enabled() is True

        # Emit a DEBUG record with secrets and verify it is captured AND redacted
        logging.getLogger("spoolpilot.test").debug(
            "Sync probe Authorization: Bearer leak_me_12345678 access_code=99887766 %s",
            fake_jwt,
        )

        r_logs = client.get("/api/debug/logs?level=DEBUG&q=Sync+probe")
        assert r_logs.status_code == 200
        body = r_logs.json()
        assert body["ok"] is True
        assert body["debug_logging"] is True
        assert body["count"] >= 1
        joined = "\n".join(e["message"] for e in body["entries"])
        assert "Sync probe" in joined
        assert "leak_me_12345678" not in joined
        assert "99887766" not in joined
        assert fake_jwt not in joined
        assert "[REDACTED_JWT]" in joined

        # Download sanitized .txt report
        r_dl = client.get("/api/debug/logs/download")
        assert r_dl.status_code == 200
        assert "SpoolPilot Diagnostic Debug Log" in r_dl.text
        assert "leak_me_12345678" not in r_dl.text
        assert fake_jwt not in r_dl.text
        assert "attachment; filename=" in r_dl.headers.get("content-disposition", "")

        # Clear buffer
        r_clr = client.post("/api/debug/logs/clear")
        assert r_clr.status_code == 200
        r_after = client.get("/api/debug/logs?q=Sync+probe")
        assert r_after.status_code == 200
        assert r_after.json()["count"] == 0

        # Disable debug logging cleanly
        r_off = client.patch("/api/settings", json={"debug_logging": "false"})
        assert r_off.status_code == 200
        assert debug_logger.is_debug_logging_enabled() is False


def test_v954_cloud_task_spool_hints_pre_sync_and_retroactive(tmp_path: Path, monkeypatch) -> None:
    """Verify multi-print AMS slot swaps while PC is OFF attribute each task to its exact historical spool."""
    _isolate(tmp_path, monkeypatch)

    async def _seed_and_verify() -> None:
        await db.init_db()
        conn = await db.get_db()
        try:
            # Configure active printer + zero overhead/waste for exact gram assertions
            cur_p = await conn.execute("SELECT id FROM printers ORDER BY is_active DESC, id ASC LIMIT 1")
            p_row = await cur_p.fetchone()
            if p_row is None:
                c_pr = await conn.execute(
                    "INSERT INTO printers (name, model, serial_number, ams_type, ams_count, is_active) "
                    "VALUES ('Bambu Lab A1 Mini', 'A1 Mini', '0309CA451000777', 'ams_lite', 1, 1)"
                )
                pid = int(c_pr.lastrowid)
            else:
                pid = int(p_row["id"])
                await conn.execute(
                    "UPDATE printers SET serial_number = ?, ams_type = 'ams_lite', ams_count = 1 WHERE id = ?",
                    ("0309CA451000777", pid),
                )
            await db.set_setting(conn, "bambu_cloud_token", "mock_token_xyz")
            await db.set_setting(conn, "bambu_cloud_uid", "u_mock_999")
            await db.set_setting(conn, "cloud_baseline_task_id", "500")
            await db.set_setting(conn, "cloud_sync_enabled", "true")
            await db.set_setting(conn, "waste_multiplier_pct", "0")
            await db.set_setting(conn, "per_print_overhead_g", "0")
            await db.set_setting(conn, "dynamic_gcode_overhead", "false")
            await db.set_setting(conn, "use_density_correction", "false")
            await db.set_setting(conn, "auto_calibrate_waste_factor", "false")
            await db.set_setting(conn, "per_material_calibration", "false")
            await db.set_setting(conn, "ams_change_waste_g", "0")

            # Seed Spool X (Red) and Spool Y (Blue)
            c1 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, color_hex, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'Red', '#FF0000', 1000, 0)"
            )
            spool_x = int(c1.lastrowid)
            c2 = await conn.execute(
                "INSERT INTO spools (brand, material, subtype, color_name, color_hex, label_weight, weight_used) "
                "VALUES ('Bambu Lab', 'PLA', 'Basic', 'Blue', '#0000FF', 1000, 0)"
            )
            spool_y = int(c2.lastrowid)

            # Slot A1 currently holds Spool Y (user swapped X -> Y after Task 1 while PC was OFF!)
            await conn.execute(
                "INSERT OR REPLACE INTO slot_assignments (printer_id, ams_id, slot_id, spool_id) "
                "VALUES (?, 0, 0, ?)",
                (pid, spool_y),
            )
            await conn.commit()
        finally:
            await conn.close()

        # --- ORDER A: Hints arrive from Android BEFORE sync_cloud_tasks imports Task 501 & Task 502 ---
        payload_a = main_mod.MobileSyncOpsPayload(
            ops=[
                main_mod.MobilePendingOp(
                    op_id="csm_501",
                    kind="cloud_task_spool_map",
                    cloud_task_id="501",
                    slot_spool_map={"0:0": spool_x},
                ),
                main_mod.MobilePendingOp(
                    op_id="csm_502",
                    kind="cloud_task_spool_map",
                    cloud_task_id="502",
                    slot_spool_map={"0:0": spool_y},
                ),
            ]
        )
        res_a = await main_mod._apply_mobile_pending_ops_locked(payload_a)
        assert res_a["applied"] == 2

        mock_tasks = [
            {
                "id": 501,
                "deviceId": "0309CA451000777",
                "status": 2,
                "designTitle": "Part_With_Spool_X",
                "weight": 30.0,
                "costTime": 1800,
                "amsDetailMapping": [{"ams": 0, "amsId": 0, "slotId": 0, "weight": 30.0}],
            },
            {
                "id": 502,
                "deviceId": "0309CA451000777",
                "status": 2,
                "designTitle": "Part_With_Spool_Y",
                "weight": 45.0,
                "costTime": 2400,
                "amsDetailMapping": [{"ams": 0, "amsId": 0, "slotId": 0, "weight": 45.0}],
            },
            {
                # Task 503 has NO hint yet — PC will import it onto current slot A1 (Spool Y),
                # then Order B will retroactively re-attribute it to Spool X!
                "id": 503,
                "deviceId": "0309CA451000777",
                "status": 2,
                "designTitle": "Retroactive_Reattr_Part",
                "weight": 20.0,
                "costTime": 1200,
                "amsDetailMapping": [{"ams": 0, "amsId": 0, "slotId": 0, "weight": 20.0}],
            },
        ]
        monkeypatch.setattr(
            bambu_cloud,
            "fetch_cloud_tasks",
            AsyncMock(return_value={"hits": mock_tasks, "total": len(mock_tasks)}),
        )

        sync_res = await bambu_cloud.sync_cloud_tasks()
        assert sync_res["imported"] == 3

        conn = await db.get_db()
        try:
            rx = await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (spool_x,))).fetchone()
            ry = await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (spool_y,))).fetchone()
            p501 = await (await conn.execute("SELECT slot_breakdown_json FROM prints WHERE cloud_task_id = '501'")).fetchone()
            p502 = await (await conn.execute("SELECT slot_breakdown_json FROM prints WHERE cloud_task_id = '502'")).fetchone()
            p503 = await (await conn.execute("SELECT slot_breakdown_json FROM prints WHERE cloud_task_id = '503'")).fetchone()
            # Task 501 -> Spool X (30g); Task 502 -> Spool Y (45g); Task 503 -> Spool Y (20g) => Y = 65g
            assert int(json.loads(p501["slot_breakdown_json"])[0]["spool_id"]) == spool_x
            assert int(json.loads(p502["slot_breakdown_json"])[0]["spool_id"]) == spool_y
            assert int(json.loads(p503["slot_breakdown_json"])[0]["spool_id"]) == spool_y
            assert abs(float(rx["weight_used"]) - 30.0) < 0.05
            assert abs(float(ry["weight_used"]) - 65.0) < 0.05
        finally:
            await conn.close()

        # --- ORDER B: Retroactive re-attribution when phone connects AFTER PC imported Task 503 ---
        payload_b = main_mod.MobileSyncOpsPayload(
            ops=[
                main_mod.MobilePendingOp(
                    op_id="csm_503",
                    kind="cloud_task_spool_map",
                    cloud_task_id="503",
                    slot_spool_map={"0:0": spool_x},
                )
            ]
        )
        res_b = await main_mod._apply_mobile_pending_ops_locked(payload_b)
        assert res_b["applied"] == 1

        conn = await db.get_db()
        try:
            rx2 = await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (spool_x,))).fetchone()
            ry2 = await (await conn.execute("SELECT weight_used FROM spools WHERE id = ?", (spool_y,))).fetchone()
            p503_after = await (
                await conn.execute("SELECT slot_breakdown_json FROM prints WHERE cloud_task_id = '503'")
            ).fetchone()
            # Spool Y refunded 20g (65 -> 45), Spool X deducted 20g (30 -> 50)!
            bd_after = json.loads(p503_after["slot_breakdown_json"])
            assert int(bd_after[0]["spool_id"]) == spool_x
            assert abs(float(rx2["weight_used"]) - 50.0) < 0.05
            assert abs(float(ry2["weight_used"]) - 45.0) < 0.05
        finally:
            await conn.close()

    _run(_seed_and_verify())


def test_v954_android_no_startup_flash_spool_map_op_and_debug_ui() -> None:
    """Verify Android:
    1) OFFLINE -> RUNNING initial MQTT attach preserves pre-fetched cover & jobGrams (no 6s blank flash)
    2) FINISH -> RUNNING real new-print start DOES clear stale previous jobGrams
    3) Finished Cloud print enqueues cloud_task_spool_map op into store.pending_ops
    4) Debug Logs UI toggles, redacts secrets, filters, and clears cleanly
    """
    with AndroidStaticServer() as and_srv, CdpBrowser() as browser:
        page = browser.new_page(width=390, height=844, mobile=True)
        page.goto(and_srv.index_url, settle_ms=450)
        page.wait_for("typeof window.onNativeMqttMessage === 'function' && typeof window.mobLog === 'function'")
        page.clear_errors()

        out = page.eval(
            """(async () => {
              store.lan_base_url = "";
              store.tailscale_url = "";
              store.active_print_filament = null;
              store.pending_ops = [];
              store.settings = Object.assign({}, store.settings || {}, {
                language: "en",
                waste_multiplier_pct: 2.0,
                per_print_overhead_g: 1.5,
                debug_logging: false,
              });
              store.cloud = { token: "mock-cloud-token", region: "global", baseline_task_id: "700" };
              store.printer = {
                id: 1, name: "Bambu Lab A1 Mini", model: "A1 Mini",
                serial_number: "0309CA451000888", ams_type: "ams_lite", ams_count: 1
              };
              store.spools = [{
                id: 42, brand: "Bambu Lab", material: "PLA", subtype: "Matte",
                color_name: "Ash Gray", color_hex: "#9B9EA0", hex: "#9B9EA0",
                label_weight: 1000, weight_used: 965, remaining_g: 35,
                grams_used_since_last_weigh: 120, archived: 0
              }];
              store.slots = [{ ams_id: 0, slot_id: 0, spool_id: 42, slot_label: "Slot A1" }];

              const TINY_PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
              let mockCloudPayload = {
                hits: [{
                  id: 701,
                  deviceId: "0309CA451000888",
                  status: 4,
                  designTitle: "Ultimate_Arc_Gyro_Spinner",
                  cover: TINY_PNG,
                  weight: 42.0,
                  amsDetailMapping: [{ ams: 0, amsId: 0, slotId: 0, weight: 42.0 }]
                }]
              };
              window.httpAsync = async (method, url) => {
                if (String(url).includes("/v1/user-service/my/tasks")) {
                  return { ok: true, status: 200, body: JSON.stringify(mockCloudPayload) };
                }
                return { ok: false, status: 0, error: "PC offline" };
              };

              // 1) Startup sequence: Cloud sync resolves active task BEFORE first MQTT frame arrives
              live.state = "OFFLINE";
              await syncBambuCloudNow(false, false);
              const beforeMqttGrams = live.jobGrams;
              const beforeMqttCover = live.cover;

              // First MQTT message arrives (OFFLINE -> RUNNING): must NOT wipe cover or jobGrams!
              window.onNativeMqttMessage(JSON.stringify({
                print: {
                  gcode_state: "RUNNING",
                  mc_percent: 25,
                  mc_remaining_time: 60,
                  layer_num: 30,
                  total_layer_num: 400,
                  subtask_name: "Ultimate_Arc_Gyro_Spinner.3mf",
                  ams: {
                    tray_now: "0",
                    ams: [{
                      id: "0",
                      tray_exist_bits: "1",
                      tray: [{ id: "0", tray_type: "PLA", tray_sub_brands: "PLA Matte", tray_color: "9B9EA0FF", remain: 10 }]
                    }]
                  }
                }
              }));
              const afterInitialMqttGrams = live.jobGrams;
              const afterInitialMqttCover = live.cover;
              const chipAfterInitial = document.getElementById("mob-active-spool-chip")?.textContent || "";

              // 2) Real new print start (FINISH -> RUNNING via real MQTT frames) MUST reset stale jobGrams
              window.onNativeMqttMessage(JSON.stringify({
                print: { gcode_state: "FINISH", mc_percent: 100 }
              }));
              window.onNativeMqttMessage(JSON.stringify({
                print: { gcode_state: "RUNNING", mc_percent: 1, subtask_name: "Brand_New_Print.3mf" }
              }));
              const gramsAfterRealNewStart = live.jobGrams;

              // 3) Finished Cloud task enqueues cloud_task_spool_map op for PC historical sync
              mockCloudPayload = {
                hits: [{
                  id: 702,
                  deviceId: "0309CA451000888",
                  status: 2,
                  designTitle: "Finished_While_PC_Off",
                  weight: 18.0,
                  costTime: 900,
                  amsDetailMapping: [{ ams: 0, amsId: 0, slotId: 0, weight: 18.0 }]
                }]
              };
              await syncBambuCloudNow(false, false);
              const spoolMapOp = (store.pending_ops || []).find(o => o.kind === "cloud_task_spool_map" && o.cloud_task_id === "702");

              // 4) Android Debug Logs UI: toggle ON, log sensitive payload, verify redaction + filter + clear
              toggleMobDebugLogging(true);
              const fakeJwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c";
              mobLog("DEBUG", "TestProbe", "Authorization: Bearer secret_mob_tok_999 access_code=11223344 " + fakeJwt);
              renderMobDebugLogs();
              const logBoxText = document.getElementById("mob-debug-log-box")?.textContent || "";
              const chkChecked = document.getElementById("st-debug-logging")?.checked === true;
              clearMobDebugLogs();
              const afterClearCount = (window._mobDebugLogs || []).length;

              return {
                beforeMqttGrams,
                beforeMqttCover,
                afterInitialMqttGrams,
                afterInitialMqttCover,
                chipAfterInitial,
                gramsAfterRealNewStart,
                spoolMapOp,
                logBoxText,
                chkChecked,
                afterClearCount,
              };
            })()"""
        )

        # 1) No startup flash (42g * 1.02 + 1.5g overhead = 44.34g preserved across OFFLINE -> RUNNING!)
        assert abs(out["beforeMqttGrams"] - 44.34) < 0.05
        assert out["afterInitialMqttGrams"] == out["beforeMqttGrams"]
        assert out["afterInitialMqttCover"].startswith("data:image/png;base64,")
        assert "no usage estimate" not in out["chipAfterInitial"].lower()
        assert "short ~" in out["chipAfterInitial"].lower()

        # 2) Real new print clears stale jobGrams
        assert out["gramsAfterRealNewStart"] == 0

        # 3) Historical cloud_task_spool_map op queued
        assert out["spoolMapOp"] is not None
        assert out["spoolMapOp"]["slot_spool_map"] == {"0:0": 42}

        # 4) Android Debug Logs UI redaction + clear
        assert out["chkChecked"] is True
        assert "TestProbe" in out["logBoxText"]
        assert "[REDACTED_JWT]" in out["logBoxText"]
        assert "[REDACTED_TOKEN]" in out["logBoxText"]
        assert "[REDACTED]" in out["logBoxText"]
        assert "secret_mob_tok_999" not in out["logBoxText"]
        assert "11223344" not in out["logBoxText"]
        assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in out["logBoxText"]
        assert out["afterClearCount"] == 1  # single "Debug log cleared by user." INFO line

        page.assert_clean()
