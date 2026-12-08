"""SpoolPilot v8.4.1 regression tests:
- Notifier ntfy.sh push TypeError fix & daily maintenance reminders
- Maintenance warn_before_hours serialization
- Auto-archive SQL real columns (drying_until / drying_target_temp)
- G-code Studio v8.4.1 hardening (M622.1 / M620 M / layer dedup / sliced .gcode.3mf / RTTTL injection / non-dict profile diff)
- Driver IDLE zeroing & OctoPrint FAILED priority
- Smart Plug NaN temperature safety guard
"""
from __future__ import annotations

import io
import json
import math
import zipfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from backend import db
from backend import main as main_mod
from backend import notifier
from backend import smart_plug
from backend.drivers.moonraker_driver import MoonrakerDriver
from backend.drivers.octoprint_driver import OctoPrintDriver
from backend.gcode_studio.calibration_towers import inject_calibration_tower
from backend.gcode_studio.gcode_inspector import inspect_gcode_layers
from backend.gcode_studio.layer_events import inject_layer_events
from backend.gcode_studio.melody_composer import parse_rtttl_to_m1006


def _make_sliced_gcode_3mf(layers: int = 30) -> bytes:
    lines = [
        "; BambuStudio 01.10.00.89",
        "G90",
        "M83",
        "G28",
        "M104 S220",
        "M140 S60",
        "M620 M",
        "M622.1 S1",
        "M622 J1",
        "G1 X10 Y10 F3000",
        "M623",
    ]
    for lay in range(1, layers + 1):
        z = round(lay * 0.2, 2)
        lines += [
            "; CHANGE_LAYER",
            f"; Z:{z}",
            "; LAYER_CHANGE",
            f"; layer num/total_layer_count: {lay}/{layers}",
            f"G1 Z{z} F1200",
            f"M106 P1 S{0 if lay == 1 else 200}",
            f"G1 X{40 + lay} Y{40 + lay} E2.0 F4800",
            "G91",
            "G1 Z0.4 F1200",
            "G1 Z-0.4 F1200",
            "G90",
        ]
    lines += ["M104 S0", "M140 S0", "M84"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/plate_1.gcode", "\n".join(lines) + "\n")
    return buf.getvalue()


def test_gcode_inspector_no_false_positives_and_exact_layer_count():
    raw = _make_sliced_gcode_3mf(layers=30)
    res = inspect_gcode_layers(raw, "sample_plate.gcode.3mf", printer_profile="a1")
    sm = res["summary"]
    assert sm["safety_grade"] == "PASS", res["checks"]
    assert sm["total_layers"] == 30
    checks = {c["id"]: c for c in res["checks"]}
    assert checks["m622_balance"]["status"] == "ok"
    assert checks["m620_balance"]["status"] == "ok"
    assert checks["build_volume"]["status"] == "ok"


def test_gcode_inspector_rejects_empty_and_binary():
    with pytest.raises(ValueError):
        inspect_gcode_layers(b"", "empty.gcode")
    with pytest.raises(ValueError):
        inspect_gcode_layers(b"\x00\x01\x02\x03binary", "bad.gcode")


def test_sliced_gcode_3mf_supported_in_events_and_calibration_towers():
    raw = _make_sliced_gcode_3mf(layers=30)

    ev_bytes, ev_meta = inject_layer_events(
        raw,
        "sample_plate.gcode.3mf",
        [
            {"trigger": "layer", "value": 15, "action": "pause", "label": "Insert M3 Magnet"},
            {"trigger": "z_mm", "value": 4.0, "action": "beep", "label": "Halfway"},
        ],
    )
    assert ev_meta["file_type"] == "gcode.3mf"
    assert ev_meta["injected_events"] == 2
    with zipfile.ZipFile(io.BytesIO(ev_bytes), "r") as zf:
        gcode_out = zf.read("Metadata/plate_1.gcode").decode("utf-8")
        assert "M400 U1" in gcode_out
        assert "M1006 S1" in gcode_out

    tw_bytes, tw_meta = inject_calibration_tower(
        raw,
        "sample_plate.gcode.3mf",
        mode="pa_k",
        start_val=0.01,
        end_val=0.04,
        step_val=0.01,
        step_height_mm=1.0,
        base_height_mm=0.6,
    )
    assert tw_meta["file_type"] == "gcode.3mf"
    assert tw_meta["injected_transitions"] >= 3
    with zipfile.ZipFile(io.BytesIO(tw_bytes), "r") as zf:
        gcode_out = zf.read("Metadata/plate_1.gcode").decode("utf-8")
        assert "M900 K0.010" in gcode_out


def test_rtttl_sanitizes_newline_and_semicolon_injection():
    res = parse_rtttl_to_m1006("Evil\nM109 S300;boom:d=8,o=5,b=160:c,e,g")
    assert "\nM109" not in res["gcode"]
    assert res["gcode"].splitlines()[0].startswith(";")


def test_serialize_maintenance_item_honors_warn_before_hours():
    row = {
        "id": 1,
        "name": "Clean carbon rods",
        "description": "Wipe rods with IPA",
        "icon": "🔧",
        "enabled": 1,
        "interval_hours": 100.0,
        "last_performed_hours": 5.0,
        "last_performed_at": "",
    }
    # since_h = 70 - 5 = 65h (65% worn, 35h remaining)
    s_default = main_mod._serialize_maintenance_item(row, current_hours=70.0, warn_before_hours=5.0)
    assert s_default["status"] == "ok"
    s_custom = main_mod._serialize_maintenance_item(row, current_hours=70.0, warn_before_hours=40.0)
    assert s_custom["status"] == "soon"


@pytest.mark.asyncio
async def test_notifier_ntfy_push_no_typeerror():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post = AsyncMock(return_value=mock_resp)

    with (
        patch("backend.notifier.httpx.AsyncClient", return_value=mock_client),
        patch("backend.notifier._is_safe_external_push_url", wraps=notifier._is_safe_external_push_url),
        patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
    ):
        await notifier._send_external_pushes(
            "Test Title",
            "Test Body",
            "info",
            "spoolpilot_unit_test_topic",
            "",
        )

    assert mock_client.post.await_count == 1
    called_url = mock_client.post.await_args.args[0]
    assert called_url == "https://ntfy.sh/spoolpilot_unit_test_topic"


@pytest.mark.asyncio
async def test_auto_archive_sql_uses_valid_drying_columns(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bambuspool.db")
    await db.init_db()
    conn = await db.get_db()
    try:
        cur = await conn.execute(
            """INSERT INTO spools (brand, material, color_name, archived, drying_started_at, drying_until, drying_target_temp)
               VALUES ('Bambu Lab', 'PLA', 'Red', 0, datetime('now'), '2026-12-08T12:00:00Z', 55)"""
        )
        sid = cur.lastrowid
        await conn.commit()
        cur2 = await conn.execute(
            "UPDATE spools SET archived = 1, drying_started_at = NULL, drying_until = NULL, drying_target_temp = NULL, updated_at = datetime('now') WHERE id = ?",
            (sid,),
        )
        await conn.commit()
        assert cur2.rowcount == 1
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_smart_plug_nan_temp_cannot_bypass_cooldown(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bambuspool.db")
    await db.init_db()
    conn = await db.get_db()
    try:
        await db.set_setting(conn, "smart_plug_enabled", "1")
        await db.set_setting(conn, "smart_plug_ip", "192.168.1.50")
        await db.set_setting(conn, "smart_plug_auto_off_armed", "1")
        await db.set_setting(conn, "smart_plug_bed_cool_c", "38")
        await conn.commit()
    finally:
        await conn.close()

    mgr = smart_plug.SmartPlugManager()
    mgr.switch_power = AsyncMock(return_value={"ok": True})
    fake_hub = SimpleNamespace(
        state={
            "gcode_state": "FINISH",
            "nozzle_temp": math.nan,
            "nozzle_2_temp": 0.0,
            "bed_temp": 25.0,
        }
    )
    await mgr._check_night_auto_off_locked(fake_hub, print_just_finished=False)
    assert mgr.switch_power.await_count == 0


@pytest.mark.asyncio
async def test_drivers_zero_stale_fields_on_idle_and_octoprint_error_priority():
    m = MoonrakerDriver({"id": "m1", "name": "Voron", "ip_address": "127.0.0.1"})
    m_resp = MagicMock()
    m_resp.status_code = 200
    m_resp.json.return_value = {
        "result": {
            "status": {
                "webhooks": {"state": "ready"},
                "print_stats": {
                    "state": "standby",
                    "filename": "stale.gcode",
                    "filament_used": 9500.0,
                    "print_duration": 1200.0,
                    "info": {"current_layer": 85, "total_layer": 100},
                },
                "display_status": {"progress": 0.85},
                "virtual_sdcard": {"progress": 0.85},
                "extruder": {"temperature": 25.0, "target": 0.0},
                "heater_bed": {"temperature": 24.0, "target": 0.0},
            }
        }
    }
    m_client = AsyncMock()
    m_client.__aenter__.return_value = m_client
    m_client.get = AsyncMock(return_value=m_resp)
    with patch("backend.drivers.moonraker_driver.httpx.AsyncClient", return_value=m_client):
        tel = await m.get_status()
    assert tel.state == "IDLE"
    assert tel.progress_pct == 0
    assert tel.layer == 0
    assert tel.filament_used_g == 0.0

    o = OctoPrintDriver({"id": "o1", "name": "Prusa", "ip_address": "127.0.0.1"})
    o_pr_resp = MagicMock()
    o_pr_resp.status_code = 200
    o_pr_resp.json.return_value = {
        "state": {"text": "Offline after error", "flags": {"error": True, "operational": False}},
        "temperature": {"tool0": {"actual": 25.0, "target": 0.0}, "bed": {"actual": 24.0, "target": 0.0}},
    }
    o_job_resp = MagicMock()
    o_job_resp.status_code = 200
    o_job_resp.json.return_value = {"job": {}, "progress": {}}

    async def _octo_get(url, *args, **kwargs):
        return o_pr_resp if "/api/printer" in str(url) else o_job_resp

    o_client = AsyncMock()
    o_client.__aenter__.return_value = o_client
    o_client.get = AsyncMock(side_effect=_octo_get)
    with patch("backend.drivers.octoprint_driver.httpx.AsyncClient", return_value=o_client):
        otel = await o.get_status()
    assert otel.state == "FAILED"


@pytest.mark.asyncio
async def test_profile_diff_rejects_non_dict_json_with_400(tmp_path):
    p_a = tmp_path / "a.json"
    p_b = tmp_path / "b.json"
    p_a.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    p_b.write_text(json.dumps({"name": "ok"}), encoding="utf-8")

    with patch("backend.gcode_studio.router._validate_user_profile_path", side_effect=[p_a, p_b]):
        transport = ASGITransport(app=main_mod.app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/gcode-studio/profiles/diff",
                json={"path_a": str(p_a), "path_b": str(p_b)},
            )
    assert resp.status_code == 400
