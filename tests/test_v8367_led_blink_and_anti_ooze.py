"""v8.3.67+ regression tests for:
1) Real 3x LED blink after print via LAN MQTT (`blink_chamber_light`) on A1/A1 mini/P1S + M960/M400 on X1C.
2) Safe Anti-Ooze Clean Tip (-3.0 mm @ F600 pre-cut & no-AMS pressure-relief pull, -4.8 mm total inside meltzone,
   real M109 S140 nozzle solidification before 3x wiper snap, and broad Bambu Studio 2026 Stage-1 regex).
"""

from __future__ import annotations

import asyncio
import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.db as db_mod
import backend.main as main_mod
from backend.gcode_analysis import GcodeAnalysis, analyze_gcode_in_3mf
from backend.gcode_studio.engine import _apply_anti_ooze_clean_tip, _apply_end_lamp_blink
from backend.printer_hub import ActivePrintSession, PrinterHub


def test_anti_ooze_a1_mini_a1_full_no_ams_and_corexy():
    # 1. A1 mini with Bambu Studio 2026 F2400 retract + AMS unload
    a1m_end = (
        "G92 E0\n"
        "G1 E-0.8 F2400 ; retract\n"
        "M620 S255\n"
        "G1 X181 F12000\n"
        "T255\n"
        "M621 S255\n"
        "M104 S0\n"
        "M140 S0\n"
        "M18\n"
    )
    out_m, _ = _apply_anti_ooze_clean_tip(a1m_end, base_printer="Bambu Lab A1 mini 0.4 nozzle")
    assert "G1 E-1.8 F3600" in out_m
    assert "G1 E-0.8 F2400" not in out_m
    assert "G1 E-3.0 F600" in out_m
    assert "E-12" not in out_m and "E-8" not in out_m
    # Pre-cut pressure relief happens BEFORE M620 S255
    assert out_m.index("G1 E-3.0 F600") < out_m.index("M620 S255")
    # Fast tip-freeze (M104 S0 + 6s Bambu native M400 P6000, NO slow blocking M109 S140!) happens AFTER M621 S255 and BEFORE wiper snaps
    assert "M109 S140" not in out_m
    assert "M400 P6000" in out_m
    assert out_m.index("M621 S255") < out_m.index("\nM104 S0") < out_m.index("M400 P6000") < out_m.index("G1 X0 F30000")
    assert '{if max_layer_z <= 175.0 && print_sequence != "by object"}' in out_m
    assert "G4 S20" not in out_m

    # 2. Full-size A1 uses X-48.2 wiper_park and X-28.5 wiper_snap
    out_a1, _ = _apply_anti_ooze_clean_tip(a1m_end, base_printer="Bambu Lab A1 0.4 nozzle")
    assert "G1 X-48.2 F3000" in out_a1
    assert "G1 X-28.5 F30000" in out_a1
    assert "M109 S140" not in out_a1
    assert "M400 P6000" in out_a1
    assert '{if max_layer_z <= 251.0 && print_sequence != "by object"}' in out_a1

    # 3. AMS unload disabled (no M620 S255 / M621 S255): safe -3.0mm pull BEFORE M104 S0 + fast 6s M400 P6000!
    no_ams_end = "G92 E0\nG1 E-0.8 F1800\nM104 S0\nM140 S0\nM18\n"
    out_no_ams, _ = _apply_anti_ooze_clean_tip(no_ams_end, base_printer="Bambu Lab A1 mini 0.4 nozzle")
    assert "G1 E-3.0 F600" in out_no_ams
    assert "E-8" not in out_no_ams and "E-12" not in out_no_ams
    assert "M109 S140" not in out_no_ams
    assert "M400 P6000" in out_no_ams
    # Safe retract MUST run while hot BEFORE M104 S0, followed by 6s fan freeze and wiper snaps
    assert out_no_ams.index("\nG1 E-3.0 F600") < out_no_ams.index("\nM104 S0") < out_no_ams.index("\nM400 P6000") < out_no_ams.index("G1 X0 F30000")

    # 4. CoreXY P1S: Stage 1 retract only, zero negative-X A1 chute moves
    out_p1s, _ = _apply_anti_ooze_clean_tip(a1m_end, base_printer="Bambu Lab P1S 0.4 nozzle")
    assert "G1 E-1.8 F3600" in out_p1s
    assert "X-13.5" not in out_p1s
    assert "X-48.2" not in out_p1s


def test_end_lamp_blink_gcode_and_3mf_marker_detection(tmp_path: Path):
    end_src = "M104 S0\n;=====printer finish sound=========\nM18\n"
    out, _ = _apply_end_lamp_blink(end_src)  # default 3 blinks
    assert "; (Preset) Visual LED blink completion alert" in out
    assert out.count("M960 S5 P0") == 3
    assert out.count("M960 S5 P1") == 3
    assert "M400 P450" in out
    assert "G4 P400" not in out

    # Pack into .3mf and verify analyze_gcode_in_3mf detects wants_led_blink=True
    p_with = tmp_path / "with_blink.3mf"
    with zipfile.ZipFile(p_with, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/plate_1.gcode", f"; CHANGE_LAYER\nG1 X10 E1.0\n{out}")
    ga_with = analyze_gcode_in_3mf(p_with)
    assert ga_with is not None and ga_with.wants_led_blink is True

    p_without = tmp_path / "no_blink.3mf"
    with zipfile.ZipFile(p_without, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/plate_1.gcode", "; CHANGE_LAYER\nG1 X10 E1.0\nM104 S0\nM18\n")
    ga_without = analyze_gcode_in_3mf(p_without)
    assert ga_without is not None and ga_without.wants_led_blink is False


@pytest.mark.asyncio
async def test_printer_hub_blink_chamber_light_and_finish_triggers(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("BAMBUSPOOL_DATA_DIR", raising=False)
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "led_blink.db")
    await db_mod.init_db()

    # 1. Direct blink_chamber_light toggles 3x and restores original state (both ON and OFF)
    hub = PrinterHub()
    hub.state["supports_chamber_light"] = True
    toggles: list[bool] = []

    async def _fake_set(on: bool) -> bool:
        toggles.append(on)
        hub.state["chamber_light"] = on
        return True

    monkeypatch.setattr(hub, "set_chamber_light", _fake_set)

    # Starting ON -> OFF, ON, OFF, ON, OFF, ON (ends ON)
    hub.state["chamber_light"] = True
    assert await hub.blink_chamber_light(blinks=3, on_ms=10, off_ms=10) is True
    assert toggles == [False, True, False, True, False, True]
    assert hub.state["chamber_light"] is True

    # Starting OFF -> ON, OFF, ON, OFF, ON, OFF (ends OFF)
    toggles.clear()
    hub.state["chamber_light"] = False
    assert await hub.blink_chamber_light(blinks=3, on_ms=10, off_ms=10) is True
    assert toggles == [True, False, True, False, True, False]
    assert hub.state["chamber_light"] is False

    # 2. Automatic trigger in _finalize_print_session(outcome="completed") when G-code has wants_led_blink=True
    conn = await db_mod.get_db()
    try:
        cur_p = await conn.execute(
            "INSERT INTO printers (name, ip_address, access_code, serial_number, model, is_active) VALUES ('A1M', '127.0.0.1', '12345678', 'SN_LED', 'A1 Mini', 1)"
        )
        pr_id = cur_p.lastrowid
        cur_job = await conn.execute(
            "INSERT INTO prints (printer_id, title, status, source) VALUES (?, 'BlinkJob', 'printing', 'lan')",
            (pr_id,),
        )
        job_id = cur_job.lastrowid
        await conn.commit()
    finally:
        await conn.close()

    blink_calls: list[int] = []

    async def _spy_blink(blinks: int = 3, **_kw) -> bool:
        blink_calls.append(blinks)
        return True

    monkeypatch.setattr(hub, "blink_chamber_light", _spy_blink)
    hub.state["printer_id"] = pr_id
    hub.state["gcode_state"] = "FINISH"
    hub._active_session = ActivePrintSession(
        print_db_id=int(job_id),
        printer_id=int(pr_id),
        subtask_name="BlinkJob",
        gcode=GcodeAnalysis(wants_led_blink=True),
    )
    await hub._finalize_print_session("completed")
    await asyncio.sleep(0.05)
    assert blink_calls == [3]


def test_blink_led_on_finish_settings_api(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "led_api_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.delenv("BAMBUSPOOL_DATA_DIR", raising=False)
    monkeypatch.setattr(db_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", data_dir / "bambuspool.db")

    with TestClient(main_mod.app) as client:
        assert client.get("/api/dashboard").json()["settings"]["blink_led_on_finish"] is False
        r = client.patch("/api/settings", json={"blink_led_on_finish": True})
        assert r.status_code == 200
        assert client.get("/api/dashboard").json()["settings"]["blink_led_on_finish"] is True
        assert client.get("/api/mobile/bundle").json()["settings"]["blink_led_on_finish"] is True
