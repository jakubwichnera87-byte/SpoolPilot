"""Regression tests for v8.3.63 Android Wi-Fi Standalone (PC OFF) direct printer connection fixes."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MQTT_HELPER = ROOT / "android" / "src" / "app" / "bambuspool" / "MqttHelper.java"
SERVICE_JAVA = ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java"
ACTIVITY_JAVA = ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java"
MOBILE_HTML = ROOT / "android" / "assets" / "www" / "index.html"


def test_mqtt_helper_binds_wifi_network_for_private_lan_and_scans_all_networks():
    src = MQTT_HELPER.read_text(encoding="utf-8")
    assert "public static Network findWifiOrEthernetNetwork(Context ctx)" in src
    # isOnWifiOrVpn must inspect getAllNetworks() in addition to getActiveNetwork()
    assert "for (Network n : cm.getAllNetworks())" in src
    # Private LAN hosts prefer Wi-Fi socket binding with OS default fallback (Tailscale subnet router safe)
    assert "Network wifiNet = isPrivateLan ? findWifiOrEthernetNetwork(ctx) : null;" in src
    assert "raw = new Socket();" in src
    # saveStoreRaw must have a direct write fallback if renameTo fails
    assert "if (tmp.renameTo(dst))" in src


def test_print_progress_service_standalone_wifi_lan_timeout_extras_cloud_code_refresh_and_guards():
    src = SERVICE_JAVA.read_text(encoding="utf-8")
    # Longer LAN TCP connect timeout (4500ms instead of 1800ms) for ESP32 Wi-Fi wakeups
    assert '"Home Wi-Fi (LAN)", 4500' in src
    # Intent extras forwarded from MainActivity.startMqtt so stale disk JSON never blocks connection
    assert 'EXTRA_HOST = "app.bambuspool.EXTRA_HOST"' in src
    assert 'EXTRA_PASS = "app.bambuspool.EXTRA_PASS"' in src
    assert 'EXTRA_SERIAL = "app.bambuspool.EXTRA_SERIAL"' in src
    # Already-online session is preserved & replayed instead of killed on reconnect call
    assert "replayOnlineStateToUi();" in src
    # Automatic Bambu Cloud LAN access_code refresh when missing or rotated (auth_failed)
    assert "refreshAccessCodeFromCloudIfNeeded(" in src
    assert "/v1/iot-service/api/user/bind" in src
    # Cloud MQTT 25s Wi-Fi LAN retry is gated by canRetryLan so Cloud doesn't suicide-loop when LAN is unconfigured/auth_failed
    assert "if (canRetryLan && MqttHelper.isOnWifiOrVpn(PrintProgressService.this) && (now - sessionConnectMs) >= 25_000L)" in src
    assert "if (canRetryLan && MqttHelper.isOnWifiOrVpn(PrintProgressService.this) && (now - offlineSinceMs) >= 25_000L)" in src
    # Android 14/15 dataSync FGS timeout guard
    assert "public void onTimeout(int startId)" in src


def test_main_activity_fgs_fallback_extras_and_wifi_lan_http():
    src = ACTIVITY_JAVA.read_text(encoding="utf-8")
    assert "private void startProgressServiceIntent(Intent svc)" in src
    assert "startService(svc);" in src
    assert "svc.putExtra(PrintProgressService.EXTRA_HOST" in src
    assert "svc.putExtra(PrintProgressService.EXTRA_PASS" in src
    assert "svc.putExtra(PrintProgressService.EXTRA_SERIAL" in src
    assert "public String getMqttDiagnostic()" in src
    assert "public void onAccessCodeRefreshed(String serial, String newAccessCode)" in src
    assert "MqttHelper.findWifiOrEthernetNetwork(MainActivity.this)" in src


def test_mobile_ui_standalone_reconnect_flushes_persist_and_syncs_cloud_access_code():
    src = MOBILE_HTML.read_text(encoding="utf-8")
    assert "window.onNativeAccessCodeRefreshed = (sn, newCode) =>" in src
    assert "if (__persistDirty) flushPersistNow();" in src
    assert "/v1/iot-service/api/user/bind" in src
    assert "Bridge.getMqttDiagnostic" in src
    # forceReconnectMobileNow triggers connectMqttAuto() & pollDirectMultiVendorLan() in standalone mode
    idx = src.index("window.forceReconnectMobileNow = async function()")
    snippet = src[idx : idx + 1400]
    assert snippet.count("connectMqttAuto();") >= 2
    assert snippet.count("pollDirectMultiVendorLan();") >= 2
