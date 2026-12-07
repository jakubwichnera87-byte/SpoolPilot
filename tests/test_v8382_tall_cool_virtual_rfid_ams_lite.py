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


def test_virtual_rfid_mapping_and_api(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from backend.ams_swap import resolve_bambu_tray_info_idx

    assert resolve_bambu_tray_info_idx("Bambu Lab", "PLA", "Matte") == "GFA01"
    assert resolve_bambu_tray_info_idx("Bambu Lab", "PETG", "HF") == "GFG02"
    assert resolve_bambu_tray_info_idx("Sunlu", "PLA+", "") == "GFL99"
    assert resolve_bambu_tray_info_idx("eSUN", "PETG", "") == "GFG99"
    assert resolve_bambu_tray_info_idx("Fiberlogy", "ASA", "") == "GFB98"

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path / "data"))
    import backend.main as main_mod

    published: list[dict[str, Any]] = []
    monkeypatch.setattr(main_mod.hub, "_publish_command", lambda p: (published.append(p) or True))
    monkeypatch.setitem(main_mod.hub.state, "driver_type", "bambu")
    monkeypatch.setitem(main_mod.hub.state, "ams_trays", {
        "0:0": {
            "ams_id": 0, "slot_id": 0, "present": True, "is_rfid": True,
            "tag_uid": "AABBCCDDEEFF0011", "tray_type": "PLA", "tray_info_idx": "GFA00",
            "rgba": "FF8000FF", "hex": "#FF8000", "nozzle_temp_min": 190, "nozzle_temp_max": 230,
        },
        "0:1": {
            "ams_id": 0, "slot_id": 1, "present": True, "is_rfid": False,
            "tag_uid": "", "tray_type": "PLA", "tray_info_idx": "GFL99",
            "rgba": "1D4ED8FF", "hex": "#1D4ED8", "nozzle_temp_min": 190, "nozzle_temp_max": 230,
        },
    })

    with TestClient(main_mod.app) as client:
        sp_resp = client.post(
            "/api/spools",
            json={
                "brand": "Sunlu",
                "material": "PETG",
                "subtype": "High Speed",
                "color_name": "Ocean Blue",
                "rgba": "0EA5E9FF",
                "label_weight": 1000,
                "nozzle_temp_min": 230,
                "nozzle_temp_max": 255,
                "nozzle_temp": 245,
                "pa_k": 0.032,
            },
        )
        assert sp_resp.status_code == 200
        sp_id = sp_resp.json()["id"]

        # Push Virtual RFID to unlocked slot A2 (0:1) -> sends both ams_filament_setting AND extrusion_cali_set!
        vr = client.post(
            "/api/ams/virtual-rfid",
            json={"spool_id": sp_id, "ams_id": 0, "slot_id": 1, "send_k_factor": True},
        )
        assert vr.status_code == 200
        vd = vr.json()
        assert vd["ok"] is True
        assert vd["sent_filament"] is True
        assert vd["sent_k_factor"] is True
        assert vd["rfid_locked"] is False
        assert vd["profile"]["tray_type"] == "PETG"
        assert vd["profile"]["tray_info_idx"] == "GFG99"
        assert vd["profile"]["k_value"] == pytest.approx(0.032, abs=1e-4)

        cmds = [p.get("print", {}).get("command") for p in published if "print" in p]
        assert "ams_filament_setting" in cmds
        assert "extrusion_cali_set" in cmds
        cali_cmd = next(p["print"] for p in published if p.get("print", {}).get("command") == "extrusion_cali_set")
        assert cali_cmd["tray_id"] == 1
        assert cali_cmd["k_value"] == pytest.approx(0.032, abs=1e-4)


def test_ams_lite_unlock_live_reinsert_watcher_and_restore(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path / "data"))
    import backend.main as main_mod

    published: list[dict[str, Any]] = []
    monkeypatch.setattr(main_mod.hub, "_publish_command", lambda p: (published.append(p) or True))
    monkeypatch.setitem(main_mod.hub.state, "driver_type", "bambu")
    monkeypatch.setitem(main_mod.hub.state, "ams_trays", {
        "0:0": {
            "ams_id": 0, "slot_id": 0, "present": True, "is_rfid": True,
            "tag_uid": "1111222233334444", "tray_type": "PLA", "tray_info_idx": "GFA00",
            "rgba": "FF8000FF", "hex": "#FF8000", "nozzle_temp_min": 190, "nozzle_temp_max": 230,
        },
        "0:1": {
            "ams_id": 0, "slot_id": 1, "present": True, "is_rfid": True,
            "tag_uid": "5555666677778888", "tray_type": "PLA", "tray_info_idx": "GFA00",
            "rgba": "0055FFFF", "hex": "#0055FF", "nozzle_temp_min": 190, "nozzle_temp_max": 230,
        },
    })

    with TestClient(main_mod.app) as client:
        # 1. Status shows both A1 & A2 RFID-locked
        st = client.get("/api/ams/lite-status").json()
        assert st["ok"] is True
        assert st["slots"][0]["is_rfid"] is True
        assert st["slots"][1]["is_rfid"] is True

        # 2. Arm AMS Lite Unlock for A1 -> A2 (0 g Auto-Refill with 2 Bambu RFID spools!)
        ul = client.post(
            "/api/ams/lite-unlock",
            json={"source_ams_id": 0, "source_slot_id": 0, "backup_ams_id": 0, "backup_slot_id": 1, "mode": "auto_refill"},
        ).json()
        assert ul["ok"] is True
        assert ul["status"] == "waiting_remove"
        assert any(
            p.get("print", {}).get("command") == "ams_user_setting"
            and p["print"].get("tray_read_option") is False
            and p["print"].get("startup_read_option") is False
            for p in published
        )

        # 3. User pulls filament 3 cm out of A2 feeder -> watcher transitions to waiting_reinsert
        main_mod.hub.state["ams_trays"]["0:1"] = {
            "ams_id": 0, "slot_id": 1, "present": False, "is_rfid": False, "tag_uid": "", "tray_uuid": "",
        }
        asyncio.run(main_mod.hub._check_ams_lite_unlock_watch())
        assert main_mod.hub.state["ams_lite_unlock"]["status"] == "waiting_reinsert"

        # 4. User pushes filament back into A2 (no RFID scan since tray_read_option=false!)
        #    -> watcher AUTOMATICALLY pushes A1's exact orange Bambu PLA Basic (GFA00, FF8000FF) onto A2!
        published.clear()
        main_mod.hub.state["ams_trays"]["0:1"] = {
            "ams_id": 0, "slot_id": 1, "present": True, "is_rfid": False, "tag_uid": "", "tray_uuid": "",
        }
        asyncio.run(main_mod.hub._check_ams_lite_unlock_watch())
        assert main_mod.hub.state["ams_lite_unlock"]["status"] == "completed"
        fil_cmds = [p["print"] for p in published if p.get("print", {}).get("command") == "ams_filament_setting"]
        assert len(fil_cmds) == 1
        assert fil_cmds[0]["tray_id"] == 1
        assert fil_cmds[0]["tray_info_idx"] == "GFA00"
        assert fil_cmds[0]["tray_color"] == "FF8000FF"

        # 5. Restore RFID re-enables tray_read_option + startup_read_option and sends ams_get_rfid!
        published.clear()
        rst = client.post("/api/ams/lite-restore-rfid", json={"ams_id": 0, "slot_id": 1, "rescan_rfid": True}).json()
        assert rst["ok"] is True
        assert rst["restored_rfid_read"] is True
        assert rst["rescanned_slot"] is True
        assert any(p.get("print", {}).get("command") == "ams_get_rfid" for p in published)


def test_pc_and_android_virtual_rfid_and_ams_lite_ui_parity() -> None:
    pc_html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")

    # PC
    assert 'id="card-virtual-rfid-hub"' in pc_html
    assert 'id="btn-vrfid-push"' in pc_html
    assert 'id="btn-amslite-unlock"' in pc_html
    assert "writeVirtualRfidToSlot(" in pc_js
    assert "/api/ams/virtual-rfid" in pc_js
    assert "/api/ams/lite-unlock" in pc_js

    # Android
    assert 'id="sm-auto-vrfid"' in mob_html
    assert 'id="mob-amslite-btn-unlock"' in mob_html
    assert "pushMobVirtualRfid(" in mob_html
    assert "extrusion_cali_set" in mob_html
    assert "ams_get_rfid" in mob_html
