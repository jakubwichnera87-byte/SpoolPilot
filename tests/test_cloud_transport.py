"""Exercise Cloud responses via HTTPX without any access to a user's account."""
import httpx
import pytest

from backend import bambu_cloud as cloud, db
from backend.main import app
from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator
from tests.test_printer_startup import CASE, start_hub, profile, wait_for


@pytest.fixture
def cloud_calls(monkeypatch):
    calls = []
    replies = []
    original = httpx.AsyncClient

    def serve(request):
        calls.append(request)
        return replies.pop(0)

    transport = httpx.MockTransport(serve)
    monkeypatch.setattr(cloud, "_last_sync_info", dict(cloud._last_sync_info))
    monkeypatch.setattr(cloud, "_CLOUD_429_BACKOFF", {"streak": 0, "until": 0.0})
    monkeypatch.setattr(cloud.httpx, "AsyncClient",
                        lambda **opts: original(**{"transport": transport, **opts}))
    return calls, replies


@pytest.mark.asyncio
async def test_profile_devices_and_slicer_regions(cloud_calls):
    calls, replies = cloud_calls
    assert not (await cloud.validate_and_get_uid(""))["valid"]
    assert await cloud.get_bound_devices("") == []
    assert not calls
    replies.extend([
        httpx.Response(200, json={"uid": 110, "name": "Fixture"}),
        httpx.Response(200, json={"devices": [None, {"dev_id": "sim"}]}),
        httpx.Response(200, json={"settings": {
            "filament": {"user": [None, {"setting_id": "sim-pla"}]},
            "printer": [{"name": "sim-printer"}], "print": "invalid",
        }}),
        httpx.Response(200, json=[]),
        httpx.Response(403),
    ])
    assert (await cloud.validate_and_get_uid("fixture", "cn"))["uid"] == "110"
    assert await cloud.get_bound_devices("fixture", "china") == [{"dev_id": "sim"}]
    presets = await cloud.get_cloud_slicer_settings("fixture")
    assert presets["filament"] == [{"name": "sim-pla", "setting_id": "sim-pla"}]
    assert presets["printer"] == [{"name": "sim-printer", "setting_id": ""}]
    assert presets["print"] == []
    assert not (await cloud.validate_and_get_uid("fixture"))["valid"]
    assert "403" in (await cloud.validate_and_get_uid("fixture"))["error"]
    assert [r.url.host for r in calls] == ["api.bambulab.cn"] * 2 + ["api.bambulab.com"] * 3
    assert all(r.headers["Authorization"] == "Bearer fixture" for r in calls)


@pytest.mark.asyncio
async def test_history_limits_missing_total_and_duplicate_pages(cloud_calls):
    calls, replies = cloud_calls
    page = [{"id": n} for n in range(1, 51)]
    replies.extend([
        httpx.Response(200, json={"hits": page}),
        httpx.Response(200, json={"hits": [{"id": 50}, {"id": 51}, {"id": 52}, {"id": 53}]}),
        httpx.Response(200, json={"total": 140, "hits": page}),
        httpx.Response(200, json={"total": 140, "hits": page}),
    ])
    assert await cloud.fetch_all_cloud_tasks_paginated("fixture", max_tasks=53) == page + [{"id": 51}, {"id": 52}]
    assert calls[1].url.params["limit"] == "3" and calls[1].url.params["offset"] == "50"
    assert await cloud.fetch_all_cloud_tasks_paginated("fixture") == page
    assert len(calls) == 4


@pytest.mark.asyncio
async def test_rate_limit_and_expired_session(cloud_calls):
    calls, replies = cloud_calls
    replies.extend([httpx.Response(429, headers={"Retry-After": "410"}),
                    httpx.Response(401), httpx.Response(200, json={"hits": [None, {"id": "job"}]})])
    with pytest.raises(httpx.HTTPStatusError):
        await cloud.fetch_cloud_tasks("fixture", device_id="sim")
    assert calls[0].url.params["deviceId"] == "sim"
    assert 400 < cloud.is_cloud_rate_limited()[1] <= 410
    with pytest.raises(RuntimeError, match="backoff"):
        await cloud.fetch_cloud_tasks("fixture")
    assert len(calls) == 1
    cloud.reset_cloud_rate_limit_backoff()
    with pytest.raises(httpx.HTTPStatusError):
        await cloud.fetch_cloud_tasks("fixture")
    assert cloud.get_last_sync_info()["session_expired"]
    assert (await cloud.fetch_cloud_tasks("fixture"))["hits"] == [{"id": "job"}]
    assert not cloud.get_last_sync_info()["session_expired"]


@pytest.mark.asyncio
async def test_correct_access_code_reconnects_only_matching_printer(tmp_path, monkeypatch, cloud_calls):
    calls, replies = cloud_calls
    hub = await start_hub(tmp_path, monkeypatch)
    direct = BambuLanPrinterEmulator(serial_number=CASE["serial"], model=CASE["model"])
    direct.start()
    direct.state.update(nozzle_temper=184.0)
    conn = await db.get_db()
    try:
        await db.set_setting(conn, "bambu_cloud_token", "fixture")
        await db.set_setting(conn, "bambu_connection_preference", "lan_only")
        await conn.commit()
        other = {"dev_id": "another", "dev_access_code": "otherkey"}
        active = {"dev_id": direct.serial_number.lower(), "dev_access_code": direct.access_code}
        for devices in ([other], [other, active], [active]):
            replies.append(httpx.Response(200, json={"devices": devices}))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
            config = {**profile(direct), "access_code": "outdated"}
            (await api.post("/api/printers", json=config)).raise_for_status()
            await wait_for(lambda: "rejected" in str(hub.state.get("lan_error")))
            path = "/api/cloud/refresh-access-code"
            unmatched = (await api.post(path)).raise_for_status().json()
            assert not unmatched["ok"] and not unmatched["updated"]
            assert not hub.state["lan_connected"]
            updated = (await api.post(path)).raise_for_status()
            assert updated.json()["updated"] and direct.access_code not in updated.text
            await wait_for(lambda: hub.state["lan_connected"] and hub.state["nozzle_temp"] == 184.0)
            assert not hub.state["lan_error"]
            unchanged = (await api.post(path)).raise_for_status().json()
            assert unchanged["ok"] and not unchanged["updated"]
            assert len(calls) == 3
    finally:
        await conn.close()
        await hub.stop()
        direct.stop()
