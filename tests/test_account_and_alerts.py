"""Exercise Cloud UI contracts with local responses and no external account or printer."""
import asyncio
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient
import pytest

from backend import core, db, notifier
from backend.main import app
from backend.routers import sync


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    asyncio.run(db.init_db())
    monkeypatch.setattr(core.hub, "state", {**core.hub.state, "name": "Test LAN", "bed_temp": 40.1, "progress_pct": 35})
    monkeypatch.setattr(core.hub, "force_reconnect", AsyncMock())
    monkeypatch.setattr(core.hub, "broadcast_raw", AsyncMock())
    monkeypatch.setattr(notifier, "_send_windows_toast_sync", Mock(return_value=True))
    monkeypatch.setattr(notifier, "_send_external_pushes", AsyncMock())
    client = TestClient(app, base_url="http://127.0.0.1")
    yield client
    client.close()


def test_catalogs_match_driver_preferences(local):
    catalog = local.get("/api/hardware/catalog").raise_for_status().json()
    presets = local.get("/api/hardware/presets").raise_for_status().json()
    assert catalog["presets"] and catalog["presets"] == presets["presets"] == presets["items"]
    assert catalog["drivers"] == presets["drivers"]
    assert {row["id"]: row["default_port"] for row in catalog["drivers"]} == {
        "bambu": 8883, "moonraker": 7125, "prusalink": 80, "octoprint": 80,
    }


@pytest.mark.parametrize("language,term", [("pl", "Test powiadomień"), ("en", "Notification Test")])
def test_local_alert_lifecycle(local, language, term):
    local.patch("/api/settings", json={"language": language}).raise_for_status()
    route = "/api/notifications"
    row = local.post(route + "/test").raise_for_status().json()["notification"]
    assert term in row["title"] and "Test LAN" in row["body"] and "35%" in row["body"]
    assert not row["is_read"]
    assert local.get(route).json()["unread"] == 1
    assert local.post(route + "/read-all").json()["ok"]
    stored = local.get(route).json()
    assert stored["unread"] == 0 and stored["items"][0]["id"] == row["id"]
    assert local.delete(route).json()["ok"]
    assert not local.get(route).json()["items"]
    notifier._send_external_pushes.assert_not_awaited()


def test_mock_cloud_lifecycle_and_saved_session(local, monkeypatch):
    login = AsyncMock(return_value={"status": "needs_code"})
    email = AsyncMock(return_value={"status": "ok", "access_token": "fixture-session"})
    totp = AsyncMock(return_value={"status": "ok", "access_token": "fixture-session-2"})
    lookup = AsyncMock(return_value={"valid": True, "uid": "fixture-user"})
    imported = AsyncMock(return_value=1)
    devices = AsyncMock(return_value=[{"dev_id": "TEST1", "name": "Lab"}])
    presets = AsyncMock(return_value={"filament": ["local"], "print": [], "printer": []})
    history = AsyncMock(return_value={"ok": True, "imported": 4})
    for module, name, stub in [
        (sync, "login_request", login), (sync, "verify_email_code", email), (sync, "verify_totp_code", totp),
        (sync, "validate_and_get_uid", lookup), (core, "validate_and_get_uid", lookup),
        (core, "_auto_import_bound_cloud_printers", imported), (sync, "get_bound_devices", devices),
        (sync, "get_cloud_slicer_settings", presets), (sync, "sync_cloud_tasks", history),
    ]:
        monkeypatch.setattr(module, name, stub)
    route = "/api/cloud/"
    state = "/api/mobile/cloud-session"
    assert local.get(route + "devices").json() == {"devices": []}
    assert not local.get(route + "slicer-settings").json()["filament"]
    body = dict(email="fixture@example.invalid", region="global", password="fixture")
    assert local.post(route + "login", json=body).raise_for_status().json()["status"] == "needs_code"
    assert not local.get(state).json()["authenticated"]
    verify = dict(email=body["email"], region="global", code="fixture")
    assert local.post(route + "verify", json=verify).json()["imported_printers"] == 1
    email.assert_awaited_once_with(body["email"], "fixture", "global")
    assert local.get(state).json()["authenticated"]
    assert local.get(route+"devices").json()["devices"][0]["name"] == "Lab"
    assert local.get(route+"slicer-settings").json()["filament"] == ["local"]
    assert local.post(route+"import-full-history").json()["imported"] == 4
    assert history.await_args.kwargs["full_history"] is True
    assert local.post(route+"verify", json={**verify, "mode":"tfa", "tfa_key":"fixture-id"}).json()["status"] == "ok"
    totp.assert_awaited_once_with("fixture-id", "fixture", "global")
    lookup.return_value = {"valid": False, "error": "expired"}
    assert local.post(route+"token", json={"token":"unavailable"}).status_code == 400
    assert local.get(state).json()["token"] == "fixture-session-2"
    lookup.return_value = {"valid": True, "uid": "fixture-user"}
    assert local.post(route+"token", json={"token":"  fixture-manual  "}).json()["imported_printers"] == 1
    assert local.get(state).json()["token"] == "fixture-manual"
    assert local.post(route+"logout").json()["ok"]
    current = local.get(state).json()
    assert not current["authenticated"] and not current["token"] and not current["uid"]
    assert core.hub.force_reconnect.await_count == 4
