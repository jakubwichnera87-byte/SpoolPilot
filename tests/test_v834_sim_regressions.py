"""v8.3.4 regressions found via simulated Moonraker/OctoPrint/PrusaLink servers and Bambu MQTT payloads.

1. OctoPrint / PrusaLink: JSON `[]` / `null` must be reported as malformed (not online+IDLE).
2. A printer saved as 'host:port' must keep that port (was overwritten by the driver default).
3. One malformed numeric MQTT field must not drop the whole Bambu payload.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from _mock_printers import Mock  # noqa: E402

from backend import main as main_mod  # noqa: E402
from backend.drivers import create_printer_driver  # noqa: E402


@pytest.mark.parametrize("kind", ["octoprint", "prusalink"])
@pytest.mark.parametrize("raw", ["[]", "null"])
def test_non_object_json_is_malformed_not_online(kind, raw):
    m = Mock(kind)
    try:
        m.scn["raw"] = raw
        drv = create_printer_driver(kind, f"127.0.0.1:{m.port}", timeout_sec=2.0)
        tel = asyncio.run(drv.get_status())
        assert tel.online is False
        assert "malformed" in tel.error_message.lower()
    finally:
        m.close()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(d))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(d))
    monkeypatch.setenv("HOME", str(tmp_path))
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = tmp_path / "_nb"
    with TestClient(main_mod.app, raise_server_exceptions=False) as cl:
        yield cl


def test_embedded_port_in_ip_is_kept_on_create_and_patch(client):
    r = client.post("/api/printers", json={"name": "k", "driver_type": "moonraker", "ip_address": "10.0.0.5:7126", "set_active": True})
    assert r.status_code < 300, r.text
    pid = r.json()["id"]
    printers = client.get("/api/printers").json()["items"]
    assert next(p for p in printers if p["id"] == pid)["port"] == 7126
    assert client.patch(f"/api/printers/{pid}", json={"ip_address": "10.0.0.6:9999"}).status_code == 200
    printers = client.get("/api/printers").json()["items"]
    assert next(p for p in printers if p["id"] == pid)["port"] == 9999


def test_malformed_mqtt_field_does_not_drop_payload(client):
    hub = main_mod.hub
    hub._last_gcode_state = "IDLE"
    hub.state["gcode_state"] = "IDLE"
    hub.state["plate_cleared"] = False
    client.portal.call(
        hub._handle_mqtt_payload,
        {"print": {"gcode_state": "RUNNING", "mc_percent": "abc", "layer_num": None, "nozzle_temper": "hot", "bed_temper": 55.5}},
    )
    assert hub.state["gcode_state"] == "RUNNING"
    assert hub.state["bed_temp"] == 55.5


# --- Live spool states + print end time (PC / mini-HUD / Android share this payload) ---------------------------


def _fil(pr_state, spools, slots=None):
    from backend.main import _compute_active_print_filament

    return _compute_active_print_filament(pr_state, slots or [], spools, None, lang="en")


def test_active_filament_exposes_before_now_after_and_finish_time():
    import time

    spool = {"id": 1, "remaining_g": 1000.0, "material": "PLA", "subtype": "", "color_name": "Red", "hex": "#ff0000"}
    st = {"gcode_state": "RUNNING", "progress_pct": 40, "remaining_minutes": 90, "estimated_job_grams": 30.0, "mounted_spool_id": 1}
    f = _fil(st, [spool])
    assert f["spool_before_g"] == 1000.0 and f["spool_after_g"] == 970.0
    assert f["used_source"] == "estimate" and abs(f["used_so_far_g"] - 12.0) < 0.05
    assert abs(f["spool_live_g"] - 988.0) < 0.05 and abs(f["to_use_g"] - 18.0) < 0.05
    assert f["remaining_minutes"] == 90 and abs(f["finish_epoch"] - (time.time() + 5400)) < 5


def test_active_filament_prefers_exact_printer_telemetry_and_clears_when_idle():
    spool = {"id": 1, "remaining_g": 500.0, "material": "PETG", "subtype": "", "color_name": "", "hex": "#00ff00"}
    st = {"gcode_state": "RUNNING", "progress_pct": 50, "remaining_minutes": 10, "filament_used_g": 7.5, "estimated_job_grams": 20.0, "mounted_spool_id": 1}
    f = _fil(st, [spool])
    assert f["used_source"] == "printer" and f["used_so_far_g"] == 7.5 and abs(f["to_use_g"] - 12.5) < 0.05
    st.update(gcode_state="FINISH", remaining_minutes=0)
    f2 = _fil(st, [spool])
    assert f2["finish_epoch"] is None and f2["to_use_g"] == 0.0 and f2["used_so_far_g"] == 0.0
