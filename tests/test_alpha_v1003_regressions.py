"""Regression tests for Alpha v10.0.3:
1. 1-click LAN print multicolor `.gcode.3mf` automatic AMS mapping (`_auto_resolve_ams_mapping_for_3mf`).
2. Spool drying UI contract (`dryer_active`, `drying_status`, `last_dried_at` in `_serialize_spool`).
3. Full G-code Studio Wizard parity (PEI Z-Offset, Layer-2 speed, Heat Soak, Sensors, Z-Hop, Slow Anneal, Auto-Eject).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend import core as core_mod
from backend.db import init_db
from backend.main import app
from backend.routers import lan as lan_router
from tests.simulators.bambu_lan_emulator import build_realistic_multicolor_3mf


def _setup_isolated_env(monkeypatch: Any, tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    asyncio.run(init_db())


def test_auto_resolve_ams_mapping_multicolor_3mf(monkeypatch: Any, tmp_path: Path) -> None:
    _setup_isolated_env(monkeypatch, tmp_path)
    sample_3mf = tmp_path / "dual_color.gcode.3mf"
    build_realistic_multicolor_3mf(
        sample_3mf,
        slot1_g=42.0,
        slot2_g=16.0,
    )

    monkeypatch.setitem(
        core_mod.hub.state,
        "ams_trays",
        {
            (0, 0): {
                "ams_id": 0,
                "slot_id": 0,
                "present": True,
                "tray_type": "PLA",
                "tray_color": "00AE42FF",
                "rgba": "00AE42FF",
            },
            (0, 1): {
                "ams_id": 0,
                "slot_id": 1,
                "present": True,
                "tray_type": "PLA",
                "tray_color": "161616FF",
                "rgba": "161616FF",
            },
            (0, 2): {
                "ams_id": 0,
                "slot_id": 2,
                "present": True,
                "tray_type": "PETG",
                "tray_color": "F99963FF",
                "rgba": "F99963FF",
            },
        },
    )

    mapping = lan_router._auto_resolve_ams_mapping_for_3mf(sample_3mf, plate_index=1)
    assert mapping == [0, 1], f"Expected multicolor mapping [0, 1], got {mapping}"


def test_dryer_start_stop_serializes_dryer_active_and_drying_status(monkeypatch: Any, tmp_path: Path) -> None:
    _setup_isolated_env(monkeypatch, tmp_path)
    with TestClient(app) as client:
        r_sp = client.post(
            "/api/spools",
            json={
                "brand": "Fiberlogy",
                "material": "PETG",
                "subtype": "Easy",
                "color_name": "Orange",
                "rgba": "F99963FF",
                "label_weight": 850,
                "core_weight": 250,
            },
        )
        assert r_sp.status_code == 200
        sp_id = int(r_sp.json()["id"])

        r_start = client.post(
            f"/api/spools/{sp_id}/dryer/start",
            json={"temp_c": 65, "duration_hours": 4.0},
        )
        assert r_start.status_code == 200
        started = r_start.json()
        assert isinstance(started.get("dryer_active"), dict)
        assert started["dryer_active"]["temp_c"] == 65
        assert started["dryer_active"]["target_minutes"] == 240
        assert started["dryer_active"]["remaining_minutes"] >= 238
        assert isinstance(started.get("drying_status"), dict)
        assert started["drying_status"]["level"] in ("ok", "soon", "due", "overdue")

        # Dashboard must also expose dryer_active so SpoolsScreen Drying tab renders active timer
        dash = client.get("/api/dashboard").json()
        dash_sp = next(s for s in dash["spools"] if int(s["id"]) == sp_id)
        assert isinstance(dash_sp.get("dryer_active"), dict)
        assert dash_sp["dryer_active"]["temp_c"] == 65

        r_stop = client.post(f"/api/spools/{sp_id}/dryer/stop", json={})
        assert r_stop.status_code == 200
        stopped = r_stop.json()
        assert stopped.get("dryer_active") is None
        assert stopped.get("last_dried_at") is not None
        assert stopped["drying_status"]["level"] == "ok"


def test_gcode_wizard_full_restored_options_preview(monkeypatch: Any, tmp_path: Path) -> None:
    _setup_isolated_env(monkeypatch, tmp_path)
    with TestClient(app) as client:
        cat = client.get("/api/gcode-studio/catalog").json()
        assert isinstance(cat.get("wizard_templates"), dict)
        assert len(cat["wizard_templates"]) >= 5

        cfg = {
            "base_printer": "Bambu Lab A1 mini 0.4 nozzle",
            "profile_name": "A1 Mini Full Options Test",
            "build_plate": "Textured PEI Plate (Teksturowana)",
            "ams_load": True,
            "flush_amount": "25 mm (Poop Saver)",
            "parallel_preheat": True,
            "bed_heat_soak": True,
            "abl_mode": "checkbox",
            "flow_cal_mode": "skip",
            "vibration_sweep": False,
            "nozzle_wipe": False,
            "prime_line": "short",
            "pei_z_offset": "-0.04",
            "tangle_detect": True,
            "plate_detect": False,
            "clump_detect": True,
            "spaghetti_detect": True,
            "motor_noise_cancel": True,
            "logo_lamp": False,
            "clear_timelapse": True,
            "start_sound": False,
            "start_melody": "Cisza (Mute)",
            "start_melody_volume": 65,
            "end_sound": True,
            "end_melody": "Fabryczna Bambu",
            "end_melody_volume": 75,
            "ams_unload_end": True,
            "anti_ooze_tip": True,
            "end_bed_mode": "off",
            "wait_bed_cool": True,
            "wait_bed_cool_temp": "39",
            "wait_bed_cool_sec": 120,
            "slow_anneal_cooldown": True,
            "end_lamp_blink": True,
            "end_showcase_pose": False,
            "present_print": False,
            "auto_eject": True,
            "layer2_speed": "124%",
            "z_hop_height": "0.4",
            "z_hop_type": "Spiral Lift",
            "z_hop_above": "0.2",
            "z_hop_below": "0",
        }
        r = client.post("/api/gcode-studio/wizard/preview", json={"config": cfg})
        assert r.status_code == 200
        body = r.json()
        assert body.get("ok") is True
        assert "-0.04" in body.get("machine_start_gcode", "")
        assert "M220" in body.get("before_layer_change_gcode", "")
        assert "124" in body.get("before_layer_change_gcode", "")
        assert body.get("machine_end_gcode", "").strip()
