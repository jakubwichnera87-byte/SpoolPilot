"""Tests for v8.3.68 closed-loop LAN MQTT active bed cooling and collision-guarded center-park End G-code."""

from __future__ import annotations

import asyncio
import json
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db as db_mod
from backend.gcode_analysis import GcodeAnalysis, analyze_gcode_in_3mf
from backend.gcode_studio.engine import PRESET_BY_ID, _apply_cool_park_center
from backend.gcode_studio.wizard_engine import (
    WizardConfig,
    build_wizard_gcodes,
    load_wizard_config_from_profile,
)
from backend.printer_hub import ActivePrintSession, PrinterHub


SAMPLE_END_A1M = """M400
G1 E-0.8 F1800
G1 Z{min(max_layer_z+2, 180)} F900
G1 X-13 Y180 F6000
M104 S0
M140 S0
;=====printer finish  sound=========
M1006 S1
M18
"""


def test_cool_park_center_a1_mini_a1_and_corexy():
    out_a1m, notes_a1m = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=False, base_printer="Bambu Lab A1 mini 0.4 nozzle"
    )
    assert "; (Preset) Park Center Over Bed for Live MQTT Bed Cooling" in out_a1m
    assert 'print_sequence != "by object" && (max_layer_z + 15.0) <= 180.0' in out_a1m
    assert "G1 Z{min(max_layer_z + 15.0, 180.0)} F1200" in out_a1m
    assert "G1 X90 Y76 F6000" in out_a1m
    assert "M106 P1 S255" in out_a1m
    assert "M106 P2 S255" not in out_a1m
    # Z lift MUST occur strictly BEFORE XY center move, and block MUST precede finish sound & M18
    assert out_a1m.index("G1 Z{min(max_layer_z + 15.0, 180.0)}") < out_a1m.index("G1 X90 Y76")
    assert out_a1m.index("G1 X90 Y76") < out_a1m.index(";=====printer finish")
    assert notes_a1m

    out_a1, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=False, base_printer="Bambu Lab A1 0.4 nozzle"
    )
    assert "(max_layer_z + 15.0) <= 256.0" in out_a1
    assert "G1 X128 Y114 F6000" in out_a1
    assert "M106 P2 S255" not in out_a1

    out_p1s, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=False, base_printer="Bambu Lab P1S 0.4 nozzle"
    )
    assert "(max_layer_z + 15.0) <= 250.0" in out_p1s
    assert "G1 X128 Y114 F6000" in out_p1s
    assert "M106 P1 S255" in out_p1s
    assert "M106 P2 S255" in out_p1s
    assert "M106 P3 S255" in out_p1s
    assert "cool_park_center_mqtt" in PRESET_BY_ID


def test_cool_park_center_raw_gcode_guards():
    # Safe height -> moves Z+15mm then XY center
    out_safe, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=42.0
    )
    assert "G1 Z57.00 F1200" in out_safe
    assert "G1 X90 Y76 F6000" in out_safe
    assert "M106 P1 S255" in out_safe

    # Too tall (170 + 15 > 180) -> keeps fan ON but does NOT fly over bed
    out_tall, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=170.0
    )
    assert "G1 X90 Y76" not in out_tall
    assert "M106 P1 S255" in out_tall

    # Unknown / by-object (raw_max_z is None) -> no over-bed XY move
    out_byobj, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=None
    )
    assert "G1 X90 Y76" not in out_byobj
    assert "M106 P1 S255" in out_byobj


def test_gcode_analysis_detects_mqtt_bed_cool_marker(tmp_path: Path):
    f_yes = tmp_path / "with_cool_park.gcode.3mf"
    with zipfile.ZipFile(f_yes, "w") as zf:
        zf.writestr(
            "Metadata/plate_1.gcode",
            "; CHANGE_LAYER\nG1 E1.0 F300\n; (Preset) Park Center Over Bed for Live MQTT Bed Cooling\nM106 P1 S255\n",
        )
    ga_yes = analyze_gcode_in_3mf(f_yes)
    assert ga_yes is not None
    assert ga_yes.wants_mqtt_bed_cool is True

    f_no = tmp_path / "plain.gcode.3mf"
    with zipfile.ZipFile(f_no, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", "; CHANGE_LAYER\nG1 E1.0 F300\nM104 S0\n")
    ga_no = analyze_gcode_in_3mf(f_no)
    assert ga_no is not None
    assert ga_no.wants_mqtt_bed_cool is False


def test_wizard_cool_park_center_overrides_side_park_and_roundtrips(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "backend.gcode_studio.wizard_engine.load_printer_templates",
        lambda _bp: {
            "setting_id": "GM002",
            "machine_start_gcode": "G28\nG29.2 S1\nM620 S[initial_no_support_extruder]A\nM621 S[initial_no_support_extruder]A\n",
            "machine_end_gcode": SAMPLE_END_A1M,
            "time_lapse_gcode": "",
            "before_layer_change_gcode": "",
        },
    )
    cfg = WizardConfig(
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        cool_park_center=True,
        present_print=True,
        end_showcase_pose=True,
        end_bed_mode="warm_55",
        auto_eject=False,
    )
    built = build_wizard_gcodes(cfg)
    eg = built["machine_end_gcode"]
    assert "; (Preset) Park Center Over Bed for Live MQTT Bed Cooling" in eg
    assert "G1 X90 Y76 F6000" in eg
    assert "(Preset) Present print" not in eg
    assert "Showcase Pose" not in eg
    assert "M140 S55" not in eg

    prof = tmp_path / "Test Cool Center.json"
    prof.write_text(
        json.dumps(
            {
                "name": "Test Cool Center",
                "inherits": cfg.base_printer,
                "machine_start_gcode": built["machine_start_gcode"],
                "machine_end_gcode": eg,
                "time_lapse_gcode": built["time_lapse_gcode"],
                "before_layer_change_gcode": built["before_layer_change_gcode"],
            }
        ),
        encoding="utf-8",
    )
    detected, _notes = load_wizard_config_from_profile(str(prof))
    assert detected.cool_park_center is True


def test_printer_hub_set_cooling_fans_a1m_corexy_and_running_guard():
    async def _run():
        hub = PrinterHub()
        sent: list[dict] = []
        hub._publish_command = lambda payload: (sent.append(payload) or True)

        # Blocked while RUNNING
        hub.state["driver_type"] = "bambu"
        hub.state["model"] = "A1 Mini"
        hub.state["gcode_state"] = "RUNNING"
        assert await hub.set_cooling_fans(True) is False
        assert not sent

        # Allowed on FINISH (A1 mini -> P1 only)
        hub.state["gcode_state"] = "FINISH"
        assert await hub.set_cooling_fans(True) is True
        assert sent[-1]["print"]["command"] == "gcode_line"
        assert sent[-1]["print"]["param"] == "M106 P1 S255\n"
        assert hub.state["active_bed_cooling"] is True
        assert hub.state["cooling_fan_pct"] == 100

        assert await hub.set_cooling_fans(False) is True
        assert sent[-1]["print"]["param"] == "M106 P1 S0\n"
        assert hub.state["active_bed_cooling"] is False
        assert hub.state["cooling_fan_pct"] == 0

        # CoreXY (P1S -> P1 + P2 + P3)
        hub.state["model"] = "P1S"
        assert await hub.set_cooling_fans(True) is True
        assert sent[-1]["print"]["param"] == "M106 P1 S255\nM106 P2 S255\nM106 P3 S255\n"
        assert await hub.set_cooling_fans(False) is True
        assert sent[-1]["print"]["param"] == "M106 P1 S0\nM106 P2 S0\nM106 P3 S0\n"

    asyncio.run(_run())


def test_closed_loop_bed_cooldown_lifecycle_timeout_and_guards(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("BAMBUSPOOL_DATA_DIR", raising=False)

    async def _run():
        await db_mod.init_db()
        conn = await db_mod.get_db()
        try:
            await db_mod.set_setting(conn, "bed_cooled_temp_c", "35")
            await db_mod.set_setting(conn, "active_fan_until_bed_cooled", "false")
            await db_mod.set_setting(conn, "blink_led_on_finish", "true")
            await db_mod.set_setting(conn, "notify_bed_cooled", "true")
            await db_mod.set_setting(conn, "notify_print_finish", "false")
            await db_mod.set_setting(conn, "backup_after_print", "false")
            await conn.commit()
        finally:
            await conn.close()

        hub = PrinterHub()
        sent: list[dict] = []
        notifs: list[dict] = []
        blinks: list[int] = []

        hub._publish_command = lambda payload: (sent.append(payload) or True)

        async def _fake_blink(n: int = 3, **_kw):
            blinks.append(n)
            return True

        hub.blink_chamber_light = _fake_blink
        hub.supports_chamber_light = lambda: True

        async def _fake_emit(**kwargs):
            notifs.append(kwargs)

        monkeypatch.setattr("backend.printer_hub.emit_notification", _fake_emit)

        hub.state["printer_id"] = 1
        hub.state["driver_type"] = "bambu"
        hub.state["model"] = "A1 Mini"
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 62.0

        # 1) Finalize completed print whose G-code has wants_mqtt_bed_cool=True (even with global pref false)
        sess = ActivePrintSession(
            printer_id=1,
            subtask_name="Benchy",
            gcode_file="Benchy.gcode.3mf",
            subtask_id="sub-cool-1",
            gcode=GcodeAnalysis(wants_mqtt_bed_cool=True),
        )
        hub._active_session = sess
        await hub._finalize_print_session("completed")
        await asyncio.sleep(0)  # let any created tasks start

        assert hub._bed_cooldown_armed is True
        assert hub._active_cool_fan_on is True
        assert hub.state["active_bed_cooling"] is True
        assert any(p.get("print", {}).get("param") == "M106 P1 S255\n" for p in sent)

        # Cancel background reconfirm so test stays deterministic
        hub._cancel_active_cool_reconfirm()

        # 2) Intermediate bed temp (42 C > 35 C) -> stays ON, no bed_cooled notif yet
        hub.state["bed_temp"] = 42.0
        await hub._check_bed_cooldown()
        assert hub._active_cool_fan_on is True
        assert hub.state["active_bed_cooling"] is True
        assert not any(n.get("category") == "bed_cooled" for n in notifs)

        # 3) Target reached (34.8 C <= 35 C) -> turns fan OFF, emits bed_cooled, blinks LED 3x
        blinks.clear()
        hub.state["bed_temp"] = 34.8
        await hub._check_bed_cooldown()
        await asyncio.sleep(0)
        assert hub._bed_cooldown_armed is False
        assert hub._active_cool_fan_on is False
        assert hub.state["active_bed_cooling"] is False
        assert sent[-1]["print"]["param"] == "M106 P1 S0\n"
        assert any(n.get("category") == "bed_cooled" and n.get("severity") == "success" for n in notifs)
        assert blinks == [3]

        # 4) Safety 25-minute timeout shuts fan OFF automatically if bed stays hot
        sent.clear()
        notifs.clear()
        hub.state["bed_temp"] = 48.0
        await hub.set_bed_cooldown_watch(True, title="HotPlate", active_fan=True)
        assert hub._active_cool_fan_on is True
        assert sent[-1]["print"]["param"] == "M106 P1 S255\n"
        hub._active_cool_started_mono = time.monotonic() - 1505.0
        await hub._check_bed_cooldown()
        assert hub._active_cool_fan_on is False
        assert hub._bed_cooldown_armed is False
        assert sent[-1]["print"]["param"] == "M106 P1 S0\n"
        assert any(n.get("category") == "bed_cooled" and n.get("severity") == "info" for n in notifs)

        # 5) Starting a new print (RUNNING) clears state WITHOUT sending M106 S0 mid-print!
        sent.clear()
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 55.0
        await hub.set_bed_cooldown_watch(True, title="NextPrint", active_fan=True)
        assert hub._active_cool_fan_on is True
        sent.clear()
        hub.state["gcode_state"] = "RUNNING"
        await hub._check_bed_cooldown()
        assert hub._active_cool_fan_on is False
        assert hub.state["active_bed_cooling"] is False
        assert sent == []  # MUST NOT send M106 S0 during active print!

        # 6) Manual cancel via set_bed_cooldown_watch(False) turns fan OFF cleanly
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 52.0
        await hub.set_bed_cooldown_watch(True, title="CancelTest", active_fan=True)
        assert hub._active_cool_fan_on is True
        res = await hub.set_bed_cooldown_watch(False)
        assert res["armed"] is False
        assert res["active_bed_cooling"] is False
        assert sent[-1]["print"]["param"] == "M106 P1 S0\n"

    asyncio.run(_run())


def test_api_active_fan_setting_and_cooldown_endpoint(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("BAMBUSPOOL_DATA_DIR", raising=False)

    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        r0 = client.get("/api/dashboard")
        assert r0.status_code == 200
        assert r0.json()["settings"]["active_fan_until_bed_cooled"] is False

        rp = client.patch("/api/settings", json={"active_fan_until_bed_cooled": True})
        assert rp.status_code == 200

        r1 = client.get("/api/dashboard")
        assert r1.status_code == 200
        assert r1.json()["settings"]["active_fan_until_bed_cooled"] is True

        rm = client.get("/api/mobile/bundle")
        assert rm.status_code == 200
        assert rm.json()["settings"]["active_fan_until_bed_cooled"] is True

        rc = client.post("/api/printer/bed-cooldown-watch", json={"arm": False, "active_fan": False})
        assert rc.status_code == 200
        assert rc.json()["armed"] is False
        assert rc.json()["active_bed_cooling"] is False
