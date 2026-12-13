"""Regression tests for v8.3.82:
1. Tall-model post-print cooling fix (silent passive on A1/A1 Mini; Aux P2 + Chamber P3 only on CoreXY; never P1 over wiper)
2. Virtual RFID 1-click MQTT writer (color + material + tray_info_idx + temps + K-factor via extrusion_cali_set)
3. AMS Lite Unlock & Live Re-Insert Auto-Bridge watcher + Restore & Re-read RFID
4. PC & Android UI integration parity
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_tall_model_gcode_cooling_a1_passive_vs_corexy_aux_only() -> None:
    from backend.gcode_studio.engine import _apply_cool_park_center, _apply_unified_post_cooling

    sample_end = "G1 Z10\nM18\n"

    # 1. A1 / A1 Mini unified post-cooling template: {else} branch must keep P1 OFF and emit MQTT_COOL_PASSIVE_TALL
    out_a1, _ = _apply_unified_post_cooling(sample_end, wait_bed_temp=35, base_printer="Bambu Lab A1 0.4 nozzle")
    assert "{else}" in out_a1
    else_part_a1 = out_a1.split("{else}", 1)[1]
    assert "M106 P1 S0" in else_part_a1
    assert "MQTT_COOL_PASSIVE_TALL" in else_part_a1
    assert "M106 P1 S255" not in else_part_a1
    assert "M106 P2 S255" not in else_part_a1

    # 2. CoreXY (P1S / X1C) unified post-cooling template: {else} branch must turn P1 OFF and run ONLY P2+P3
    out_p1s, _ = _apply_unified_post_cooling(sample_end, wait_bed_temp=35, base_printer="Bambu Lab P1S 0.4 nozzle")
    else_part_p1s = out_p1s.split("{else}", 1)[1]
    assert "M106 P1 S0" in else_part_p1s
    assert "M106 P2 S255" in else_part_p1s
    assert "M106 P3 S255" in else_part_p1s
    assert "MQTT_COOL_COREXY_AUX_ONLY" in else_part_p1s
    assert "M106 P1 S255" not in else_part_p1s

    # 3. Raw tall G-code (> 175 mm on A1 mini) -> silent passive cooldown (zero P1 fan over wiper)
    out_raw_a1m, _ = _apply_cool_park_center(
        sample_end, is_raw_gcode=True, base_printer="Bambu Lab A1 mini 0.4 nozzle", raw_max_z=178.0, target_temp=35
    )
    assert "MQTT_COOL_PASSIVE_TALL" in out_raw_a1m
    assert "M106 P1 S0" in out_raw_a1m
    assert "M106 P1 S255" not in out_raw_a1m

    # 4. Raw tall G-code (> 251 mm on X1C) -> CoreXY P2+P3 only (P1 stays OFF)
    out_raw_x1c, _ = _apply_cool_park_center(
        sample_end, is_raw_gcode=True, base_printer="Bambu Lab X1 Carbon 0.4 nozzle", raw_max_z=254.0, target_temp=35
    )
    assert "MQTT_COOL_COREXY_AUX_ONLY" in out_raw_x1c
    assert "M106 P1 S0" in out_raw_x1c
    assert "M106 P2 S255" in out_raw_x1c
    assert "M106 P3 S255" in out_raw_x1c
    assert "M106 P1 S255" not in out_raw_x1c


def test_printer_hub_set_cooling_fans_aux_chamber_only(monkeypatch: pytest.MonkeyPatch) -> None:
    import backend.main as main_mod

    published: list[dict[str, Any]] = []
    monkeypatch.setattr(main_mod.hub, "_publish_command", lambda p: (published.append(p) or True))
    monkeypatch.setitem(main_mod.hub.state, "driver_type", "bambu")
    monkeypatch.setitem(main_mod.hub.state, "gcode_state", "FINISH")

    # A1 Mini (bedslinger): aux_chamber_only=True must NOT publish M106 P1 S255!
    monkeypatch.setitem(main_mod.hub.state, "model", "A1 Mini")
    ok_a1m = asyncio.run(main_mod.hub.set_cooling_fans(True, aux_chamber_only=True))
    assert ok_a1m is False
    assert published == []

    # CoreXY (P1S): aux_chamber_only=True must publish M106 P1 S0 + P2 S255 + P3 S255
    monkeypatch.setitem(main_mod.hub.state, "model", "P1S")
    ok_p1s = asyncio.run(main_mod.hub.set_cooling_fans(True, aux_chamber_only=True))
    assert ok_p1s is True
    assert len(published) == 1
    param = published[0]["print"]["param"]
    assert "M106 P1 S0" in param
    assert "M106 P2 S255" in param
    assert "M106 P3 S255" in param
    assert "M106 P1 S255" not in param






