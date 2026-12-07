"""End-to-end Playwright + static regression tests for SpoolPilot v8.3.20:
Standalone Android Bambu Cloud print sync without PC:
1. PC OFF + baseline_task_id=0 with prior synced print -> new finished cloud print IS imported & deducted (never swallowed!).
2. PC OFF + baseline_task_id=0 with only LAN timestamped print -> only prints newer than latestKnownPrintMs imported.
3. PC reconnect before PC cloud sync -> mobile cloud print preserved & _pcNeedsCloudNudge armed.
4. Direct Bambu Cloud login + 6-digit email verification code flow inside Android Settings (no PC required).
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ANDROID_HTML = ROOT / "android" / "assets" / "www" / "index.html"


def test_android_standalone_cloud_sync_e2e_playwright() -> None:
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        pytest.skip("Playwright not installed in this environment")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 412, "height": 915})
            js_errors: list[str] = []
            page.on("pageerror", lambda err: js_errors.append(str(err)))

            # Inject deterministic mock Android Bridge BEFORE page scripts run
            page.add_init_script(
                """
                window.__mockCloudHits = [];
                window.__mockNotifs = [];
                window.__mockHttpLog = [];
                window.__mockLoginStep = 0;
                const seedStore = {
                  lan_base_url: "http://192.168.1.99:8090",
                  remote_base_url: "",
                  has_configured_printer: true,
                  printer: { id: 1, name: "A1 Mini", model: "A1 Mini", serial_number: "0309CA000001", driver_type: "bambu", ams_type: "ams_lite", ams_count: 1 },
                  printers_list: [{ id: 1, name: "A1 Mini", model: "A1 Mini", serial_number: "0309CA000001", driver_type: "bambu", ams_type: "ams_lite", ams_count: 1 }],
                  cloud: { token: "test_cloud_tok_123", uid: "98765", email: "maker@example.com", region: "global", baseline_task_id: "0" },
                  spools: [{ id: 1, brand: "Bambu Lab", material: "PLA", subtype: "Basic", color_name: "Black", hex: "#111111", color_hex: "#111111", label_weight: 1000, core_weight: 250, weight_used: 100, remaining_g: 900, cost_per_kg: 60, archived: false }],
                  slots: [{ ams_id: 0, slot_id: 0, spool_id: 1 }],
                  prints: [{ id: 10, cloud_task_id: "5000", title: "Old Print", status: "completed", source: "cloud", filament_grams: 20, completed_at: "2026-11-30T10:00:00Z" }],
                  settings: { language: "en", currency: "PLN", default_cost_per_kg: 60, waste_multiplier_pct: 0, per_print_overhead_g: 0 }
                };
                let __memStore = JSON.stringify(seedStore);

                window.NativeBridge = {
                  getAppVersion: () => "8.3.20",
                  getBuildChannel: () => "stable",
                  getBuildSha: () => "deadbeef",
                  getNetworkMode: () => "cellular",
                  isNfcSupported: () => false,
                  loadState: () => __memStore,
                  saveState: (s) => { __memStore = s; return true; },
                  saveStateAsync: (s) => { __memStore = s; },
                  updateLiveWidgetSnapshot: () => {},
                  notifyUser: (t, b) => window.__mockNotifs.push({ t, b }),
                  vibrate: () => {},
                  speak: () => {},
                  connectMqtt: () => {},
                  disconnectMqtt: () => {},
                  startMqtt: () => {},
                  stopMqtt: () => {},
                  httpRequestAsync: (cbId, method, url, body, token) => {
                    window.__mockHttpLog.push({ method, url, body, token });
                    let res = { ok: false, status: 0, error: "PC offline" };
                    if (url.includes("/v1/user-service/my/tasks")) {
                      res = { ok: true, status: 200, body: JSON.stringify({ total: window.__mockCloudHits.length, hits: window.__mockCloudHits }) };
                    } else if (url.includes("/v1/design-user-service/my/filament/v2")) {
                      res = { ok: true, status: 200, body: JSON.stringify({ hits: [] }) };
                    } else if (url.includes("/v1/user-service/user/login")) {
                      const parsed = JSON.parse(body || "{}");
                      if (parsed.code === "654321") {
                        res = { ok: true, status: 200, body: JSON.stringify({ accessToken: "fresh_mobile_tok_999" }) };
                      } else {
                        res = { ok: true, status: 200, body: JSON.stringify({ loginType: "verifyCode" }) };
                      }
                    } else if (url.includes("/v1/user-service/user/sendemail/code")) {
                      res = { ok: true, status: 200, body: JSON.stringify({ ok: true }) };
                    } else if (url.includes("/v1/user-service/my/preference")) {
                      res = { ok: true, status: 200, body: JSON.stringify({ uid: "777888" }) };
                    }
                    setTimeout(() => {
                      if (typeof window.__onNativeHttpAsync === "function") {
                        window.__onNativeHttpAsync(cbId, JSON.stringify(res));
                      }
                    }, 5);
                  }
                };
                """
            )

            page.goto(ANDROID_HTML.as_uri(), wait_until="domcontentloaded")
            page.wait_for_timeout(400)

            # Scenario 1: PC is OFF, baseline_task_id was "0", existing print has cloud_task_id="5000",
            # and a new print #5005 finished in Bambu Cloud with string status "2"!
            res1 = page.evaluate(
                """async () => {
                  window.__mockCloudHits = [
                    {
                      id: 5005,
                      status: "2",
                      deviceId: "0309CA000001",
                      designTitle: "Away From Home Benchy",
                      weight: 42.5,
                      costTime: 1800,
                      endTime: "2026-12-01T14:00:00Z",
                      cover: "https://example.com/benchy.png",
                      amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 42.5 }]
                    },
                    {
                      id: 5000,
                      status: 2,
                      deviceId: "0309CA000001",
                      designTitle: "Old Print",
                      weight: 20.0,
                      costTime: 900,
                      endTime: "2026-11-30T10:00:00Z"
                    }
                  ];
                  await syncBambuCloudNow(false, true);
                  // Second sync right away must be 100% idempotent (zero double-deduction!)
                  await syncBambuCloudNow(false, false);
                  mobTab("cfg");
                  return {
                    printsCount: store.prints.length,
                    newestTitle: store.prints[0]?.title,
                    newestTaskId: store.prints[0]?.cloud_task_id,
                    newestGrams: store.prints[0]?.filament_grams,
                    spool1Rem: store.spools[0]?.remaining_g,
                    baseline: store.cloud.baseline_task_id,
                    histHtmlHasTitle: (document.getElementById("mob-prints")?.innerText || "").includes("Away From Home Benchy")
                  };
                }"""
            )
            assert res1["printsCount"] == 2
            assert res1["newestTitle"] == "Away From Home Benchy"
            assert res1["newestTaskId"] == "5005"
            assert res1["newestGrams"] == pytest.approx(42.5)
            assert res1["spool1Rem"] == pytest.approx(857.5)
            assert res1["baseline"] == "5005"
            assert res1["histHtmlHasTitle"] is True

            # Scenario 2: PC reconnects BEFORE PC ran its own cloud sync -> mobile print #5005 MUST NOT disappear!
            res2 = page.evaluate(
                """() => {
                  window._pcNeedsCloudNudge = false;
                  mergeBundleIntoStore({
                    prints: [{ id: 10, cloud_task_id: "5000", title: "Old Print", status: "completed", source: "cloud", filament_grams: 20 }],
                    spools: store.spools,
                    cloud: { token: "test_cloud_tok_123", baseline_task_id: "5000" },
                    deleted_cloud_task_ids: []
                  }, { fromPc: true });
                  return {
                    printsCount: store.prints.length,
                    topTaskId: store.prints[0]?.cloud_task_id,
                    nudgeArmed: Boolean(window._pcNeedsCloudNudge)
                  };
                }"""
            )
            assert res2["printsCount"] == 2
            assert res2["topTaskId"] == "5005"
            assert res2["nudgeArmed"] is True

            # Scenario 3: Direct timestamp anchor when baseline=0 and store.prints has only LAN print (no cloud_task_id)
            res3 = page.evaluate(
                """async () => {
                  store.cloud.baseline_task_id = "0";
                  store.prints = [{ id: 1, title: "Yesterday LAN", status: "completed", source: "lan", filament_grams: 15, completed_at: "2026-11-30T12:00:00Z" }];
                  store.spools[0].weight_used = 100;
                  store.spools[0].remaining_g = 900;
                  window.__mockCloudHits = [
                    { id: 6002, status: 2, deviceId: "0309CA000001", designTitle: "Brand New Today", weight: 30, costTime: 1200, endTime: "2026-12-01T15:00:00Z", amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 30 }] },
                    { id: 6001, status: 2, deviceId: "0309CA000001", designTitle: "Ancient Last Month", weight: 500, costTime: 9000, endTime: "2026-11-01T10:00:00Z", amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 500 }] }
                  ];
                  await syncBambuCloudNow(false, false);
                  return {
                    titles: store.prints.map(p => p.title),
                    spool1Rem: store.spools[0].remaining_g,
                    baseline: store.cloud.baseline_task_id
                  };
                }"""
            )
            assert "Brand New Today" in res3["titles"]
            assert "Ancient Last Month" not in res3["titles"]
            assert res3["spool1Rem"] == pytest.approx(870.0)
            assert res3["baseline"] == "6002"

            # Scenario 4: Direct Android Bambu Cloud Login (email+pass -> verifyCode -> 6-digit code -> token saved!)
            res4 = page.evaluate(
                """async () => {
                  mobBambuCloudLogout();
                  openSettingsModal();
                  document.getElementById("cfg-cloud-email").value = "maker@example.com";
                  document.getElementById("cfg-cloud-pass").value = "secret123";
                  await mobBambuCloudLoginStart();
                  const codeRowVisible = !document.getElementById("cfg-cloud-code-row").classList.contains("hidden");
                  document.getElementById("cfg-cloud-code").value = "654321";
                  await mobBambuCloudVerifyCode();
                  return {
                    codeRowVisible,
                    token: store.cloud.token,
                    uid: store.cloud.uid,
                    statusTxt: document.getElementById("cfg-cloud-status").textContent
                  };
                }"""
            )
            assert res4["codeRowVisible"] is True
            assert res4["token"] == "fresh_mobile_tok_999"
            assert res4["uid"] == "777888"
            assert "maker@example.com" in res4["statusTxt"]
            assert js_errors == []
        finally:
            browser.close()


def test_sync_ops_runs_cloud_sync_before_weighing_no_double_deduction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Offline print finishes at 14:00 (40g), user weighs spool at 14:30 (855g net) while PC is OFF.
    When PC turns ON at 18:00 and receives mobile sync-ops, cloud print MUST be imported FIRST (900->860g)
    and THEN physical weighing applied (860->855g), never subtracting 40g twice (815g)!
    Conversely, a stale weighing from 13:00 (BEFORE the 14:00 print) must be skipped so it never erases the 14:00 print!"""
    import asyncio
    from fastapi.testclient import TestClient
    from backend import db as db_mod, main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db_mod, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main_mod, "get_data_dir", lambda: tmp_path)
    asyncio.run(db_mod.init_db())

    async def _seed():
        conn = await db_mod.get_db()
        try:
            await conn.execute(
                "INSERT INTO spools (brand, material, color_name, rgba, label_weight, core_weight, weight_used, updated_at) "
                "VALUES ('Bambu Lab', 'PLA', 'Black', '111111FF', 1000.0, 250.0, 100.0, '2026-12-01 10:00:00')"
            )
            await db_mod.set_setting(conn, "bambu_cloud_token", "tok_test")
            await db_mod.set_setting(conn, "cloud_sync_enabled", "true")
            await conn.commit()
        finally:
            await conn.close()

    asyncio.run(_seed())

    cloud_ran = {"count": 0}

    async def _fake_cloud_sync(**_kw):
        cloud_ran["count"] += 1
        if cloud_ran["count"] > 1:
            return {"ok": True, "imported": 0}
        # Simulate PC importing the 14:00 cloud print at 18:00 (deducts 40g -> weight_used 140g, remaining 860g)
        conn = await db_mod.get_db()
        try:
            cur = await conn.execute(
                "INSERT INTO prints (title, status, source, cloud_task_id, filament_grams, grams_deducted, completed_at) "
                "VALUES ('Cloud Job 14:00', 'completed', 'cloud', '9001', 40.0, 1, '2026-12-01 14:00:00')"
            )
            pid = int(cur.lastrowid)
            await conn.execute(
                "INSERT INTO spool_usage_logs (spool_id, print_id, print_title, grams_used, created_at) "
                "VALUES (1, ?, 'Cloud Job 14:00', 40.0, '2026-12-01 18:00:00')",
                (pid,),
            )
            await conn.execute(
                "UPDATE spools SET weight_used = weight_used + 40.0, updated_at = '2026-12-01 14:00:00' WHERE id = 1"
            )
            await conn.commit()
        finally:
            await conn.close()
        return {"ok": True, "imported": 1}

    monkeypatch.setattr(main_mod, "sync_cloud_tasks", _fake_cloud_sync)

    with TestClient(main_mod.app) as client:
        # 1) Stale weighing recorded at 13:00 (BEFORE the 14:00 cloud print) must be skipped as stale!
        r_stale = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_weigh_1300",
                        "kind": "weigh",
                        "spool_id": 1,
                        "measured_gross_g": 1150.0,  # 900g net (stale pre-print weight)
                        "core_weight": 250.0,
                        "ts": "2026-12-01T13:00:00Z",
                    }
                ]
            },
        )
        assert r_stale.status_code == 200
        assert r_stale.json()["skipped_stale"] == 1
        sp_after_stale = next(s for s in client.get("/api/spools").json() if s["id"] == 1)
        assert sp_after_stale["remaining_g"] == pytest.approx(860.0)

        # 2) Fresh weighing recorded at 14:30 (AFTER the 14:00 cloud print) must apply cleanly -> 855g net!
        r_fresh = client.post(
            "/api/mobile/sync-ops",
            json={
                "ops": [
                    {
                        "op_id": "op_weigh_1430",
                        "kind": "weigh",
                        "spool_id": 1,
                        "measured_gross_g": 1105.0,  # 855g net
                        "core_weight": 250.0,
                        "ts": "2026-12-01T14:30:00Z",
                    }
                ]
            },
        )
        assert r_fresh.status_code == 200
        assert r_fresh.json()["applied"] == 1
        sp_after_fresh = next(s for s in client.get("/api/spools").json() if s["id"] == 1)
        assert sp_after_fresh["remaining_g"] == pytest.approx(855.0)

