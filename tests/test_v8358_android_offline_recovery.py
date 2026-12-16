from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICE_JAVA = ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java"
ACTIVITY_JAVA = ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java"
MOBILE_HTML = ROOT / "android" / "assets" / "www" / "index.html"


def test_android_replays_online_state_and_wakes_offline_backoff_on_attach():
    src = SERVICE_JAVA.read_text(encoding="utf-8")
    assert "private void wakeOrRetryIfOffline()" in src
    assert "public static boolean wakeOrRetryIfOfflineStatic()" in src
    assert "svc.wakeOrRetryIfOffline();" in src
    # Replays connected status if printer already came online while UI was detached
    assert 'notifyUiStatus("connected", mode);' in src
    # Wakes sleeping backoff immediately and requests fresh Cloud pushall instead of tearing down active Cloud socket
    assert "publishRequestAsync(serial, PUSHALL_PAYLOAD);" in src
    assert "long maxBackoffMs = (uiListener != null) ? 10_000L : 60_000L;" in src
    # Faster Cloud->LAN retry & pushall while offline (25s / 15s instead of 75s / 45s)
    assert "(now - lastProbeSentMs) >= 15_000L" in src
    assert "(now - sessionConnectMs) >= 25_000L" in src
    assert "(now - offlineSinceMs) >= 25_000L" in src


def test_main_activity_wakes_service_on_start():
    src = ACTIVITY_JAVA.read_text(encoding="utf-8")
    assert "PrintProgressService.wakeOrRetryIfOfflineStatic();" in src


def test_mobile_webview_visibilitychange_triggers_mqtt_when_offline():
    src = MOBILE_HTML.read_text(encoding="utf-8")
    assert "!live.online && !live.brokerConnected" in src
    assert "connectMqttAuto();" in src
