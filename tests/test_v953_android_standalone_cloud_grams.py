"""Regression tests for SpoolPilot v9.5.3:
- Android standalone (PC-off) live filament gram estimation from Bambu Cloud /v1/user-service/my/tasks
- Per-slot amsDetailMapping breakdown, top-level weight fallback, monotonic progress, and 3-state runout risk alert
- Auto-fetch trigger on print start and mid-print open when PC is unreachable
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from backend import main as main_mod
from tests._cdp_browser import AndroidStaticServer, CdpBrowser

ROOT = Path(__file__).resolve().parents[1]


def test_v953_version_parity() -> None:
    assert main_mod.app.version == "9.5.6"
    assert 'APP_VERSION = "9.5.6"' in (ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert '#define AppVersion "9.5.6"' in (ROOT / "installer.iss").read_text(encoding="utf-8")
    man = (ROOT / "android/AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:versionName="9.5.6"' in man
    assert 'android:versionCode="207"' in man
    assert 'return "9.5.6";' in (ROOT / "android/src/app/bambuspool/MainActivity.java").read_text(encoding="utf-8")
    assert "SpoolPilot-Android/9.5.6" in (ROOT / "android/src/app/bambuspool/MqttHelper.java").read_text(encoding="utf-8")
    mob_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    assert "<title>SpoolPilot v9.5.6" in mob_html


def test_v953_android_standalone_pc_off_cloud_grams_and_runout_warning() -> None:
    """Verify Android with PC OFF fetches planned grams from Bambu Cloud (single-color, multi-color per-slot, shortage)."""
    with AndroidStaticServer() as and_srv, CdpBrowser() as browser:
        page = browser.new_page(width=390, height=844, mobile=True)
        page.goto(and_srv.index_url, settle_ms=450)
        page.wait_for("typeof window.onNativeMqttMessage === 'function' && typeof syncBambuCloudNow === 'function'")
        page.clear_errors()

        # Seed standalone Android state (PC OFF: lan_base_url="", active_print_filament=null)
        # Slot A1 has PLA Matte Ash Gray with 35g remaining (exact user screenshot scenario!)
        res = page.eval(
            """(async () => {
              store.lan_base_url = "";
              store.tailscale_url = "";
              store.active_print_filament = null;
              store.settings = Object.assign({}, store.settings || {}, {
                language: "en",
                waste_multiplier_pct: 2.0,
                per_print_overhead_g: 1.5,
              });
              store.cloud = { token: "mock-cloud-token", region: "global", baseline_task_id: "100" };
              store.printer = {
                id: 1, name: "Bambu Lab A1 Mini", model: "A1 Mini",
                serial_number: "0309CA451000888", ams_type: "ams_lite", ams_count: 1
              };
              store.spools = [
                {
                  id: 42, brand: "Bambu Lab", material: "PLA", subtype: "Matte",
                  color_name: "Ash Gray", color_hex: "#9B9EA0", hex: "#9B9EA0",
                  label_weight: 1000, weight_used: 965, remaining_g: 35,
                  grams_used_since_last_weigh: 120, archived: 0
                },
                {
                  id: 43, brand: "Bambu Lab", material: "PLA", subtype: "Basic",
                  color_name: "Black", color_hex: "#000000", hex: "#000000",
                  label_weight: 1000, weight_used: 200, remaining_g: 800,
                  grams_used_since_last_weigh: 50, archived: 0
                }
              ];
              store.slots = [
                { ams_id: 0, slot_id: 0, spool_id: 42, slot_label: "Slot A1" },
                { ams_id: 0, slot_id: 1, spool_id: 43, slot_label: "Slot A2" },
              ];

              // Intercept NativeBridge / httpAsync Bambu Cloud tasks API
              let mockCloudPayload = null;
              window.httpAsync = async (method, url) => {
                if (String(url).includes("/v1/user-service/my/tasks")) {
                  return { ok: true, status: 200, body: JSON.stringify(mockCloudPayload) };
                }
                return { ok: false, status: 0, error: "PC offline" };
              };

              const sendPrintingMqtt = (trayNow, pct) => {
                window.onNativeMqttMessage(JSON.stringify({
                  print: {
                    gcode_state: "RUNNING",
                    mc_percent: pct,
                    mc_remaining_time: 68,
                    layer_num: 23,
                    total_layer_num: 416,
                    nozzle_temper: 220.0,
                    nozzle_target_temper: 220,
                    bed_temper: 65.1,
                    bed_target_temper: 65,
                    subtask_name: "Ultimate_Arc_Gyro_Spinner.3mf",
                    ams: {
                      tray_now: String(trayNow),
                      ams: [{
                        id: "0",
                        tray_exist_bits: "3",
                        tray: [
                          { id: "0", tray_type: "PLA", tray_sub_brands: "PLA Matte", tray_color: "9B9EA0FF", remain: 10 },
                          { id: "1", tray_type: "PLA", tray_sub_brands: "PLA Basic", tray_color: "000000FF", remain: 80 }
                        ]
                      }]
                    }
                  }
                }));
              };

              // Case 1: 42g planned on Slot A1 while spool only has 35g -> Shortage warning, NO "no usage estimate"
              sendPrintingMqtt(0, 21);
              mockCloudPayload = {
                hits: [{
                  id: 201,
                  deviceId: "0309CA451000888",
                  status: 4,
                  designTitle: "Ultimate_Arc_Gyro_Spinner",
                  cover: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
                  weight: 42.0,
                  amsDetailMapping: [{ ams: 0, amsId: 0, slotId: 0, weight: 42.0 }]
                }]
              };
              await syncBambuCloudNow(false, false);
              const chip1 = document.getElementById("mob-active-spool-chip")?.textContent || "";
              const af1 = computeMobileActiveSpoolInfo(true);

              // Case 2: Multi-color print (Slot A1 = 14g, Slot A2 = 26g) -> Slot A1 uses ONLY ~15.8g -> Safe!
              live._mobUsedMono = null;
              mockCloudPayload = {
                hits: [{
                  id: 202,
                  deviceId: "0309CA451000888",
                  status: 1,
                  designTitle: "MultiColor_Spinner",
                  weight: 40.0,
                  amsDetailMapping: [
                    { ams: 0, amsId: 0, slotId: 0, weight: 14.0 },
                    { ams: 1, amsId: 0, slotId: 1, weight: 26.0 }
                  ]
                }]
              };
              await syncBambuCloudNow(false, false);
              const chip2 = document.getElementById("mob-active-spool-chip")?.textContent || "";
              const af2 = computeMobileActiveSpoolInfo(true);

              // Case 3: Single-color fallback with top-level weight only (no amsDetailMapping) -> uses ~21.9g
              live._mobUsedMono = null;
              mockCloudPayload = {
                hits: [{
                  id: 203,
                  deviceId: "0309CA451000888",
                  status: 4,
                  designTitle: "SingleColor_NoDetail",
                  weight: 20.0
                }]
              };
              await syncBambuCloudNow(false, false);
              const chip3 = document.getElementById("mob-active-spool-chip")?.textContent || "";
              const af3 = computeMobileActiveSpoolInfo(true);

              return { chip1, af1, chip2, af2, chip3, af3 };
            })()"""
        )

        # Case 1 assertions (42g planned * 1.02 + 1.5 = 44.3g on 35g spool -> shortage!)
        assert "no usage estimate" not in res["chip1"].lower()
        assert "before 35 g" in res["chip1"].lower()
        assert "short ~" in res["chip1"].lower()
        assert res["af1"]["estimated_total_g"] >= 44.0
        assert res["af1"]["runout_risk"] == "shortage"
        assert res["af1"]["used_source"] == "cloud"

        # Case 2 assertions (Multi-color: Slot A1 = 14g * 1.02 + 1.5 = 15.8g -> Safe!)
        assert "no usage estimate" not in res["chip2"].lower()
        assert 15.0 <= res["af2"]["estimated_total_g"] <= 16.5
        assert res["af2"]["runout_risk"] == "safe"
        assert "safe" in res["chip2"].lower()

        # Case 3 assertions (Top-level weight fallback: 20g * 1.02 + 1.5 = 21.9g -> Safe!)
        assert "no usage estimate" not in res["chip3"].lower()
        assert 21.0 <= res["af3"]["estimated_total_g"] <= 22.5
        assert res["af3"]["runout_risk"] == "safe"

        page.assert_clean()
