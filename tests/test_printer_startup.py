"""End-to-end launch, interrupted handshake and first-report recovery on loopback."""
import asyncio
import json
from pathlib import Path
import threading
import time

import httpx
import pytest

from backend import db
from backend.main import app
from backend.printer_hub import PrinterHub
from backend.routers import sync
from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator

CASE = json.loads((Path(__file__).parent / "fixtures/mqtt_ams_telemetry.json").read_text())["initial_link"]


async def wait_for(predicate, seconds=2.5):
    deadline = time.monotonic() + seconds
    while not predicate():
        assert time.monotonic() < deadline, "Expected printer telemetry did not arrive"
        await asyncio.sleep(0.01)


async def start_hub(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    await db.init_db()
    hub = PrinterHub()
    monkeypatch.setattr(sync, "hub", hub)
    await hub.start()
    await asyncio.sleep(0.1)  # allow the supervisor to enter its no-printer wait
    return hub


def profile(printer):
    return dict(name=CASE["name"], model=CASE["model"], serial_number=printer.serial_number,
                access_code=printer.access_code, ip_address=printer.ip_with_mqtt_port, set_active=True)


@pytest.mark.asyncio
async def test_first_bind_missing_reports_connection_loss_and_profile_switch(tmp_path, monkeypatch):
    hub = await start_hub(tmp_path, monkeypatch)
    first = BambuLanPrinterEmulator(serial_number=CASE["serial"], model=CASE["model"])
    second = BambuLanPrinterEmulator(serial_number="0309LINK0000456", model=CASE["model"])
    first.start()
    second.start()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
            first.state.update(nozzle_temper=182.0)
            bind = (await api.post("/api/printers", json=profile(first))).raise_for_status().json()
            await wait_for(lambda: hub.state["lan_connected"] and hub.state["nozzle_temp"] == 182.0)
            first.state.update(nozzle_temper=191.0)
            first.disconnect_clients()
            await wait_for(lambda: hub.state["lan_connected"] and hub.state["nozzle_temp"] == 191.0)

            # The unsolicited update and first pushall response are both lost.
            real_report = second.publish_report
            calls = []

            def lose_two(extra_print=None):
                calls.append(time.monotonic())
                if len(calls) == 1:
                    second.publish_frame(CASE["version_only"])
                    second.publish_frame({"print": {"nozzle_temper": 300.0}}, serial=first.serial_number)
                elif len(calls) == 2:
                    second.publish_frame(CASE["ack_only"])
                else:
                    real_report(extra_print)

            second.state.update(nozzle_temper=207.0)
            monkeypatch.setattr(second, "publish_report", lose_two)
            (await api.post("/api/printers", json=profile(second))).raise_for_status()
            await wait_for(lambda: hub.state["serial_number"] == second.serial_number and hub.state["nozzle_temp"] == 207.0, 3.5)
            requests = [r for r in second.received_commands if r.get("pushing", {}).get("command") == "pushall"]
            assert len(requests) == 2
            assert len([r for r in second.received_commands if "info" in r]) == 1
            (await api.post(f"/api/printers/{bind['id']}/activate")).raise_for_status()
            await wait_for(lambda: hub.state["serial_number"] == first.serial_number and hub.state["nozzle_temp"] == 191.0)
            second.publish_report({"nozzle_temper": 300.0})
            await asyncio.sleep(0.1)
            assert hub.state["nozzle_temp"] == 191.0
    finally:
        await hub.stop()
        first.stop()
        second.stop()


@pytest.mark.asyncio
async def test_multiple_working_sessions_do_not_accumulate_connection_failures(tmp_path, monkeypatch):
    hub = await start_hub(tmp_path, monkeypatch)
    waits = []
    real_wait = hub._wait_for_reconnect

    async def record_wait(seconds):
        waits.append(seconds)
        await real_wait(min(seconds, 0.06))

    monkeypatch.setattr(hub, "_wait_for_reconnect", record_wait)
    printer = BambuLanPrinterEmulator(serial_number=CASE["serial"], model=CASE["model"])
    printer.start()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
            printer.state.update(nozzle_temper=180.0)
            (await api.post("/api/printers", json=profile(printer))).raise_for_status()
            await wait_for(lambda: hub.state["nozzle_temp"] == 180.0)
            waits.clear()
            for value in range(181, 187):
                printer.state.update(nozzle_temper=float(value))
                printer.disconnect_clients()
                await wait_for(lambda: hub.state["lan_connected"] and hub.state["nozzle_temp"] == value)
            assert waits == [0.25] + [0.75] * 5
    finally:
        await hub.stop()
        printer.stop()


@pytest.mark.asyncio
async def test_switch_while_old_tls_connect_is_blocked(tmp_path, monkeypatch):
    """A slow DNS or TLS handshake must not delay the newly selected printer."""
    from backend.printer_hub import mqtt

    hub = await start_hub(tmp_path, monkeypatch)
    first = BambuLanPrinterEmulator(serial_number=CASE["serial"])
    second = BambuLanPrinterEmulator(serial_number="0309LINK0000789")
    first.start()
    second.start()
    entered, finish = threading.Event(), threading.Event()
    real_connect = mqtt.Client.connect

    def held_connect(client, host, port, **kwargs):
        if port == first.mqtt_port:
            entered.set()
            finish.wait(7)
        return real_connect(client, host, port, **kwargs)

    monkeypatch.setattr(mqtt.Client, "connect", held_connect)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
            (await api.post("/api/printers", json=profile(first))).raise_for_status()
            await wait_for(entered.is_set)
            second.state.update(nozzle_temper=193.0)
            (await api.post("/api/printers", json=profile(second))).raise_for_status()
            await wait_for(lambda: hub.state["nozzle_temp"] == 193.0)
            finish.set()
            await asyncio.sleep(0.3)
            assert not first.received_commands
            assert hub.state["serial_number"] == second.serial_number and hub.state["printer_online"]
    finally:
        finish.set()
        await hub.stop()
        first.stop()
        second.stop()


@pytest.mark.asyncio
async def test_missing_connack_expires_and_new_connection_recovers(tmp_path, monkeypatch):
    hub = await start_hub(tmp_path, monkeypatch)
    printer = BambuLanPrinterEmulator(serial_number=CASE["serial"])
    printer.start()
    try:
        attempts = []
        real_client = printer._handle_mqtt_client

        def silent_once(sock):
            attempts.append(time.monotonic())
            if len(attempts) != 1:
                return real_client(sock)
            with printer.ssl_ctx.wrap_socket(sock, server_side=True) as tls:
                tls.settimeout(7)
                tls.recv(4096)
                try:
                    tls.recv(4096)
                except OSError:
                    pass

        monkeypatch.setattr(printer, "_handle_mqtt_client", silent_once)
        printer.state.update(nozzle_temper=174.0)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
            (await api.post("/api/printers", json=profile(printer))).raise_for_status()
            await wait_for(lambda: hub.state["nozzle_temp"] == 174.0, 6.5)
            assert len(attempts) == 2 and hub.state["printer_online"]
    finally:
        await hub.stop()
        printer.stop()
