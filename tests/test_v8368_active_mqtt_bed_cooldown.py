"""Tests for v8.3.68 / v8.3.69 closed-loop LAN MQTT active bed cooling, +10mm live XY sweep over model,
and collision-guarded post-cool park & plate presentation."""

from __future__ import annotations

import asyncio
import json
import time
import zipfile
from pathlib import Path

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
M18 X Y Z
"""


def test_cool_park_center_a1_mini_a1_and_corexy():
    out_a1m, notes_a1m = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=False, base_printer="Bambu Lab A1 mini 0.4 nozzle"
    )
    assert "; (Preset) Park Center Over Bed for Live MQTT Bed Cooling" in out_a1m
    assert 'max_layer_z <= 175.0 && print_sequence != "by object"' in out_a1m
    assert "; (Preset) MQTT_COOL_SWEEP_SAFE XMIN=" in out_a1m
    assert "PARKX=-13 PARKY=180" in out_a1m
    assert "G1 Z{min(max_layer_z + 15.0, 180.0)} F1200" in out_a1m
    assert "first_layer_center_no_wipe_tower[0]" in out_a1m
    assert "G1 Z{min(max_layer_z + 10.0, 180.0)} F1200" in out_a1m
    assert "M106 P1 S255" in out_a1m
    assert "M106 P2 S255" not in out_a1m
    # Z+15mm lift MUST happen BEFORE XY move, and XY move BEFORE Z+10mm hover!
    z15_idx = out_a1m.index("G1 Z{min(max_layer_z + 15.0, 180.0)}")
    xy_idx = out_a1m.index("first_layer_center_no_wipe_tower[1]))} F6000")
    assert "- 14.0" not in out_a1m
    z10_idx = out_a1m.index("G1 Z{min(max_layer_z + 10.0, 180.0)}")
    assert z15_idx < xy_idx < z10_idx < out_a1m.index(";=====printer finish")
    # Trailing M18 MUST be guarded inside {else} so steppers stay energized during live MQTT sweep!
    assert "{else}\nM18 X Y Z\n{endif}" in out_a1m
    assert notes_a1m

    out_a1, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=False, base_printer="Bambu Lab A1 0.4 nozzle"
    )
    assert 'max_layer_z <= 251.0 && print_sequence != "by object"' in out_a1
    assert "G1 Z{min(max_layer_z + 10.0, 256.0)} F1200" in out_a1
    assert "PARKX=-48 PARKY=250" in out_a1
    assert "M106 P2 S255" not in out_a1

    out_p1s, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=False, base_printer="Bambu Lab P1S 0.4 nozzle"
    )
    assert 'max_layer_z <= 245.0 && print_sequence != "by object"' in out_p1s
    assert "G1 Z{min(max_layer_z + 10.0, 250.0)} F1200" in out_p1s
    assert "PARKX=128 PARKY=250" in out_p1s
    assert "M106 P1 S255" in out_p1s
    assert "M106 P2 S255" in out_p1s
    assert "M106 P3 S255" in out_p1s
    assert "cool_park_center_mqtt" in PRESET_BY_ID


def test_cool_park_center_raw_gcode_guards():
    # Safe height (42 <= 175) -> lifts Z+15mm, centers XY, settles +10mm (52.00), emits sweep bounds, defers M18
    out_safe, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=42.0
    )
    assert "G1 Z57.00 F1200" in out_safe
    assert "G1 X90 Y90 F6000" in out_safe
    assert "G1 Z52.00 F1200" in out_safe
    assert "; (Preset) MQTT_COOL_SWEEP_SAFE XMIN=" in out_safe
    assert "; M18 X Y Z ; deferred to SpoolPilot LAN MQTT post-cool park" in out_safe
    assert "M106 P1 S255" in out_safe

    # Too tall (176 > 175) on A1 Mini -> v8.3.82 silent passive cooldown (P1 OFF over wiper, M18 intact!)
    out_tall, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=176.0
    )
    assert "G1 X90 Y90" not in out_tall
    assert "MQTT_COOL_SWEEP_SAFE" not in out_tall
    assert "\nM18 X Y Z\n" in out_tall
    assert "M106 P1 S0" in out_tall
    assert "MQTT_COOL_PASSIVE_TALL" in out_tall
    assert "M106 P1 S255" not in out_tall

    # Unknown / by-object (raw_max_z is None) on A1 Mini -> silent passive cooldown (no over-bed move, P1 OFF over wiper)
    out_byobj, _ = _apply_cool_park_center(
        SAMPLE_END_A1M, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=None
    )
    assert "G1 X90 Y90" not in out_byobj
    assert "MQTT_COOL_SWEEP_SAFE" not in out_byobj
    assert "\nM18 X Y Z\n" in out_byobj
    assert "M106 P1 S0" in out_byobj
    assert "MQTT_COOL_PASSIVE_TALL" in out_byobj
    assert "M106 P1 S255" not in out_byobj


def test_gcode_analysis_detects_mqtt_bed_cool_and_sweep_bounds(tmp_path: Path):
    f_yes = tmp_path / "with_sweep.gcode.3mf"
    with zipfile.ZipFile(f_yes, "w") as zf:
        zf.writestr(
            "Metadata/plate_1.gcode",
            "; CHANGE_LAYER\n"
            "G1 E1.0 F300\n"
            "; (Preset) Park Center Over Bed for Live MQTT Bed Cooling\n"
            "; (Preset) MQTT_COOL_SWEEP_SAFE XMIN=55.5 XMAX=124.5 XMID=90.0 YMIN=48.0 YMAX=104.0 YMID=76.0 ZUP=122.0 PARKX=-13 PARKY=180\n"
            "M106 P1 S255\n",
        )
    ga_yes = analyze_gcode_in_3mf(f_yes)
    assert ga_yes is not None
    assert ga_yes.wants_mqtt_bed_cool is True
    assert ga_yes.mqtt_cool_sweep == {
        "xmin": 55.5,
        "xmax": 124.5,
        "xmid": 90.0,
        "ymin": 48.0,
        "ymax": 104.0,
        "ymid": 76.0,
        "zup": 122.0,
        "parkx": -13.0,
        "parky": 180.0,
    }

    # Unevaluated template braces must NOT trigger sweep!
    f_tpl = tmp_path / "uneval_template.gcode.3mf"
    with zipfile.ZipFile(f_tpl, "w") as zf:
        zf.writestr(
            "Metadata/plate_1.gcode",
            "; CHANGE_LAYER\n"
            "; (Preset) MQTT_COOL_SWEEP_SAFE XMIN={max(15,1)} XMAX=120 XMID=90 YMIN=40 YMAX=100 YMID=70 ZUP=120 PARKX=-13 PARKY=180\n",
        )
    ga_tpl = analyze_gcode_in_3mf(f_tpl)
    assert ga_tpl is not None
    assert ga_tpl.mqtt_cool_sweep is None

    f_no = tmp_path / "plain.gcode.3mf"
    with zipfile.ZipFile(f_no, "w") as zf:
        zf.writestr("Metadata/plate_1.gcode", "; CHANGE_LAYER\nG1 E1.0 F300\nM104 S0\n")
    ga_no = analyze_gcode_in_3mf(f_no)
    assert ga_no is not None
    assert ga_no.wants_mqtt_bed_cool is False
    assert ga_no.mqtt_cool_sweep is None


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
        cool_target_temp=41,
        wait_bed_cool=False,
        wait_bed_cool_temp="39",
        present_print=True,
        end_showcase_pose=True,
        end_bed_mode="warm_55",
        auto_eject=False,
    )
    built = build_wizard_gcodes(cfg)
    eg = built["machine_end_gcode"]
    assert "; (Preset) Park Center Over Bed for Live MQTT Bed Cooling TARGET=41" in eg
    assert "; (Preset) MQTT_COOL_SWEEP_SAFE XMIN=" in eg
    assert "TARGET=41" in eg
    assert "G1 Z{min(max_layer_z + 10.0, 180.0)} F1200" in eg
    assert "Unified Post-Print Cooling" not in eg
    assert "G4 S" not in eg
    assert "(Preset) Present print" not in eg
    assert "Showcase Pose" not in eg
    assert "M140 S55" not in eg

    # Hybrid Dual-Mode (BOTH wait_bed_cool + cool_park_center ON): runs timed G-code + emits MQTT top-up & suppresses Showcase Pose!
    cfg_hyb = WizardConfig(
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        cool_park_center=True,
        cool_target_temp=41,
        wait_bed_cool=True,
        wait_bed_cool_temp="39",
        present_print=True,
        end_showcase_pose=True,
        end_bed_mode="warm_55",
        auto_eject=False,
    )
    eg_hyb = build_wizard_gcodes(cfg_hyb)["machine_end_gcode"]
    assert "Unified Post-Print Cooling" in eg_hyb
    assert "; (Preset) Hybrid Dual-Mode Bed Cooling (G-code Cloud-Safe + Live LAN MQTT) TARGET=41" in eg_hyb
    assert "ZHOVER=" in eg_hyb
    assert "(Preset) Present print" not in eg_hyb
    assert "Showcase Pose" not in eg_hyb
    assert "M140 S55" not in eg_hyb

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
    assert detected.cool_target_temp == 41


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


def test_closed_loop_bed_cooldown_sweep_park_timeout_and_guards(tmp_path: Path, monkeypatch):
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
        hub.SWEEP_STEP_INTERVAL_SEC = 0.01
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

        sweep_bounds = {
            "xmin": 50.0,
            "xmax": 130.0,
            "xmid": 90.0,
            "ymin": 46.0,
            "ymax": 106.0,
            "ymid": 76.0,
            "zup": 120.0,
            "parkx": -13.0,
            "parky": 180.0,
        }

        # 1) Finalize completed print with MQTT_COOL_SWEEP_SAFE -> fan ON + live XY sweep loop starts!
        sess = ActivePrintSession(
            printer_id=1,
            subtask_name="Benchy",
            gcode_file="Benchy.gcode.3mf",
            subtask_id="sub-cool-1",
            gcode=GcodeAnalysis(wants_mqtt_bed_cool=True, mqtt_cool_sweep=sweep_bounds),
        )
        hub._active_session = sess
        await hub._finalize_print_session("completed")
        await asyncio.sleep(0.05)  # allow multiple sweep steps

        assert hub._bed_cooldown_armed is True
        assert hub._active_cool_fan_on is True
        assert hub.state["active_bed_cooling"] is True
        assert hub.state["active_bed_sweep"] is True
        assert any(p.get("print", {}).get("param") == "M106 P1 S255\n" for p in sent)

        sweep_cmds = [p["print"]["param"] for p in sent if "F900" in p.get("print", {}).get("param", "")]
        assert len(sweep_cmds) >= 2
        # Sweep moves MUST NEVER touch Z!
        assert all("Z" not in cmd for cmd in sweep_cmds)

        hub._cancel_active_cool_reconfirm()

        # 2) Intermediate bed temp (42 C > 35 C) -> stays sweeping, no bed_cooled notif yet
        hub.state["bed_temp"] = 42.0
        await hub._check_bed_cooldown()
        assert hub._active_cool_fan_on is True
        assert hub.state["active_bed_sweep"] is True
        assert not any(n.get("category") == "bed_cooled" for n in notifs)

        # 3) Target reached (34.8 C <= 35 C) -> stops sweep, turns fan OFF, lifts Z FIRST, parks X-13 Y180, M18, blinks LED 3x!
        blinks.clear()
        hub.state["bed_temp"] = 34.8
        await hub._check_bed_cooldown()
        await asyncio.sleep(0.02)
        assert hub._bed_cooldown_armed is False
        assert hub._active_cool_fan_on is False
        assert hub.state["active_bed_cooling"] is False
        assert hub.state["active_bed_sweep"] is False
        park_gcode = sent[-1]["print"]["param"]
        assert "M106 P1 S0" in park_gcode
        assert "G1 Z120.0 F1200" in park_gcode
        assert "G1 X-13 F6000" in park_gcode
        assert "G1 X-13 Y180 F6000" in park_gcode
        assert "M18" in park_gcode
        assert park_gcode.index("G1 Z120.0") < park_gcode.index("G1 X-13 F6000") < park_gcode.index("G1 X-13 Y180")
        assert any(n.get("category") == "bed_cooled" and n.get("severity") == "success" for n in notifs)
        assert blinks == [3]

        # 4) Already-cooled bed at FINISH (e.g. Cool Plate 32 C <= 35 C) with sweep_bounds -> immediately parks & turns fan off!
        sent.clear()
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 32.0
        sess_cool = ActivePrintSession(
            printer_id=1,
            subtask_name="CoolPlatePart",
            gcode_file="CoolPlatePart.gcode.3mf",
            subtask_id="sub-cool-2",
            gcode=GcodeAnalysis(wants_mqtt_bed_cool=True, mqtt_cool_sweep=sweep_bounds),
        )
        hub._active_session = sess_cool
        await hub._finalize_print_session("completed")
        assert hub.state["active_bed_sweep"] is False
        assert hub.state["active_bed_cooling"] is False
        assert "M106 P1 S0" in sent[-1]["print"]["param"]
        assert "G1 X-13 Y180 F6000" in sent[-1]["print"]["param"]
        assert "M18" in sent[-1]["print"]["param"]

        # 5) Safety 25-minute timeout shuts fan OFF automatically if bed stays hot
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

        # 6) Starting a new print (RUNNING) clears sweep & cooling WITHOUT sending G1/M106/M18 mid-print!
        sent.clear()
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 55.0
        hub._bed_cooldown_armed = True
        await hub._engage_active_bed_cooling(35.0, 55.0, reconfirm=False, sweep=sweep_bounds)
        await asyncio.sleep(0.02)
        sent.clear()
        hub.state["gcode_state"] = "RUNNING"
        await hub._check_bed_cooldown()
        await asyncio.sleep(0.03)
        assert hub._active_cool_fan_on is False
        assert hub.state["active_bed_cooling"] is False
        assert hub.state["active_bed_sweep"] is False
        assert sent == []  # MUST NOT send any G-code during active print!

        # 7) Manual cancel via set_bed_cooldown_watch(False) stops sweep & safely parks head aside!
        sent.clear()
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 52.0
        hub._bed_cooldown_armed = True
        await hub._engage_active_bed_cooling(35.0, 52.0, reconfirm=False, sweep=sweep_bounds)
        await asyncio.sleep(0.02)
        res = await hub.set_bed_cooldown_watch(False)
        assert res["armed"] is False
        assert res["active_bed_cooling"] is False
        assert res["active_bed_sweep"] is False
        assert "M106 P1 S0" in sent[-1]["print"]["param"]
        assert "G1 X-13 Y180 F6000" in sent[-1]["print"]["param"]
        assert "M18" in sent[-1]["print"]["param"]

        # 8) Per-profile TARGET=41 in .3mf overrides global 35 C and stops/parks at 40.5 C!
        sent.clear()
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 55.0
        sess_t41 = ActivePrintSession(
            printer_id=1,
            subtask_name="PETG41",
            gcode_file="PETG41.gcode.3mf",
            subtask_id="sub-cool-41",
            gcode=GcodeAnalysis(
                wants_mqtt_bed_cool=True,
                mqtt_bed_cool_target_c=41.0,
                mqtt_cool_sweep=sweep_bounds,
            ),
        )
        hub._active_session = sess_t41
        await hub._finalize_print_session("completed")
        hub._cancel_active_cool_reconfirm()
        assert hub._bed_cooldown_target_c == 41.0
        assert hub.state["bed_cooldown_target"] == 41.0
        hub.state["bed_temp"] = 40.5
        await hub._check_bed_cooldown()
        assert hub._bed_cooldown_armed is False
        assert hub._bed_cooldown_target_override is None
        assert hub.state["active_bed_sweep"] is False
        assert "M106 P1 S0" in sent[-1]["print"]["param"]
        assert "G1 X-13 Y180 F6000" in sent[-1]["print"]["param"]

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
        assert rc.json()["active_bed_sweep"] is False
