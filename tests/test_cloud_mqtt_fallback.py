"""Run the Cloud transport against a loopback-only broker with a test certificate."""
import asyncio
import socket
import ssl

import httpx
import pytest

from backend import db, printer_hub
from backend.main import app
from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator
from tests.test_printer_startup import CASE, start_hub, profile, wait_for


@pytest.mark.asyncio
async def test_cloud_fallback_standby_wake_and_return_to_lan(tmp_path, monkeypatch):
    hub = await start_hub(tmp_path, monkeypatch)
    direct = BambuLanPrinterEmulator(serial_number=CASE["serial"], model=CASE["model"])
    broker = BambuLanPrinterEmulator(serial_number=CASE["serial"], model=CASE["model"],
                                    access_code="fixture-session", mqtt_username="u_fixture")
    direct.start()
    broker.start()
    host = "bambu-printer.local"  # CN of the temporary certificate
    make_context = ssl.create_default_context
    monkeypatch.setattr(printer_hub, "get_cloud_mqtt_host", lambda region: host)
    monkeypatch.setattr(ssl, "create_default_context", lambda: make_context(cafile=str(broker.cert_path)))
    destinations = []

    def loopback(client):
        destinations.append(client.host)
        assert client.host in (host, "127.0.0.1")
        port = broker.mqtt_port if client.host == host else direct.mqtt_port
        return socket.create_connection(("127.0.0.1", port), timeout=2)

    monkeypatch.setattr(printer_hub.mqtt.Client, "_create_socket_connection", loopback)
    publish = broker.publish_report
    monkeypatch.setattr(broker, "publish_report", lambda *args: None)
    conn = await db.get_db()
    try:
        await db.set_setting(conn, "bambu_cloud_uid", "fixture")
        await db.set_setting(conn, "bambu_cloud_token", broker.access_code)
        await conn.commit()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
            # Distinct credentials and only the initial LAN profile is outdated.
            config = {**profile(direct), "access_code": "outdated"}
            saved = (await api.post("/api/printers", json=config)).raise_for_status().json()
            await wait_for(lambda: hub.state.get("broker_connected") and hub._active_mqtt_mode == "cloud_mqtt")
            assert not hub.state["printer_online"]
            assert not hub.state.get("cloud_session_expired")
            assert destinations == ["127.0.0.1", host]
            publish({"nozzle_temper": 205.0})
            await wait_for(lambda: hub.state["nozzle_temp"] == 205.0)
            assert hub.state["cloud_mqtt_connected"] and not hub.state["lan_connected"]
            direct.state.update(nozzle_temper=197.0)
            url = f"/api/printers/{saved['id']}"
            (await api.patch(url, json={"access_code": direct.access_code})).raise_for_status()
            await wait_for(lambda: hub.state["lan_connected"] and hub.state["nozzle_temp"] == 197.0)
            publish({"nozzle_temper": 255.0})
            await asyncio.sleep(.2)
            assert not hub.state["cloud_mqtt_connected"] and hub.state["nozzle_temp"] == 197.0
            assert destinations == ["127.0.0.1", host, "127.0.0.1"]
            cloud_mode = (await api.patch(url, json={"lan_only": False})).raise_for_status().json()
            assert cloud_mode["printer"]["lan_only"] is False
            await wait_for(lambda: hub._active_mqtt_mode == "cloud_mqtt")
            publish({"nozzle_temper": 202.0})
            await wait_for(lambda: hub.state["nozzle_temp"] == 202.0)
            lan_mode = (await api.patch(url, json={"lan_only": True})).raise_for_status().json()
            assert lan_mode["printer"]["lan_only"] is True
            await wait_for(lambda: hub.state["lan_connected"] and hub.state["nozzle_temp"] == 197.0)
            assert destinations[-2:] == [host, "127.0.0.1"]
            # Even a failed LAN handshake cannot silently fall back to Cloud.
            await api.patch(url, json={"access_code":"invalid"})
            await wait_for(lambda: len(destinations) >= 6)
            await asyncio.sleep(.35)
            assert set(destinations[5:]) == {"127.0.0.1"}
    finally:
        await conn.close()
        await hub.stop()
        broker.stop()
        direct.stop()
