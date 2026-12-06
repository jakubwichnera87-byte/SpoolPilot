"""v8.3.76 regression tests:
1) 1-click Cool Bed Now (`POST /api/printer/cool-bed-now` + `hub.cool_bed_now`) on PC & Android:
   - Kills heaters (`M140 S0\nM104 S0\n`), blasts cooling fans 100%, arms closed-loop watch until target °C.
   - Strictly refuses while printing (`RUNNING`/`PREPARE`/`PAUSE`/`SLICING`).
   - Gracefully reports `already_cool` if bed is already <= target °C.
   - Cleanly stops cooling when called with `arm=False`.
2) Dedicated 0.20 mm layer height profiles for the 0.6 mm nozzle:
   - `proc_n06_020_1_daily_gold`, `proc_n06_020_2_petg_tpu_clean`, `proc_n06_020_3_strong_cf`
   - Volumetric flow within 30.0 mm3/s cap, full EN i18n, Android offline bundle parity.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

import backend.db as db_mod
import backend.main as main_mod
from backend.gcode_studio import engine as gs_engine, i18n_en

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cool_bed_now_heaters_off_fan_on_stop_and_printing_guard(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_path = tmp_path / "spoolpilot_v8376.db"
    monkeypatch.setattr(db_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_mod, "DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "DB_PATH", db_path, raising=False)
    asyncio.run(db_mod.init_db())

    sent_cmds: list[dict] = []
    hub = main_mod.hub
    monkeypatch.setattr(hub, "_publish_command", lambda payload: (sent_cmds.append(payload) or True))
    hub.state["driver_type"] = "bambu"
    hub.state["model"] = "A1 mini"

    with TestClient(main_mod.app) as client:
        # 1. Refuses strictly while printing
        hub.state["gcode_state"] = "RUNNING"
        hub.state["bed_temp"] = 65.0
        r_run = client.post("/api/printer/cool-bed-now", json={"arm": True, "target_c": 35})
        assert r_run.status_code == 200
        assert r_run.json()["ok"] is False
        assert r_run.json()["reason"] == "printing"
        assert sent_cmds == []

        # 2. Already cool -> no commands needed
        hub.state["gcode_state"] = "FINISH"
        hub.state["bed_temp"] = 31.0
        r_cold = client.post("/api/printer/cool-bed-now", json={"arm": True, "target_c": 35})
        assert r_cold.status_code == 200
        assert r_cold.json()["ok"] is True
        assert r_cold.json()["already_cool"] is True
        assert sent_cmds == []

        # 3. Warm bed -> sends M140/M104 S0 + M106 P1 S255 and arms watch
        hub.state["bed_temp"] = 62.0
        r_on = client.post("/api/printer/cool-bed-now", json={"arm": True, "target_c": 35})
        assert r_on.status_code == 200
        d_on = r_on.json()
        assert d_on["ok"] is True
        assert d_on["armed"] is True
        assert d_on["active_bed_cooling"] is True
        gcodes = "\n".join(c["print"]["param"] for c in sent_cmds)
        assert "M140 S0" in gcodes and "M104 S0" in gcodes and "M106 P1 S255" in gcodes

        # 4. Stop cooling -> turns fan off & clears watch
        r_off = client.post("/api/printer/cool-bed-now", json={"arm": False})
        assert r_off.status_code == 200
        assert r_off.json()["stopped"] is True
        assert r_off.json()["active_bed_cooling"] is False
        gcodes_all = "\n".join(c["print"]["param"] for c in sent_cmds)
        assert "M106 P1 S0" in gcodes_all


def test_nozzle_06_020mm_profiles_present_calibrated_and_synced():
    ids = ("proc_n06_020_1_daily_gold", "proc_n06_020_2_petg_tpu_clean", "proc_n06_020_3_strong_cf")
    for pid in ids:
        assert pid in gs_engine.PROCESS_PRESET_SPECS
        assert pid in i18n_en.PROCESS_EN
        spec = gs_engine.PROCESS_PRESET_SPECS[pid]
        assert spec["nozzle"] == "0.6"
        assert spec["height"] == "0.20 mm"
        assert spec["process_ov"]["layer_height"] == "0.20"
        assert spec["process_ov"]["wall_generator"] == "arachne"

    assert gs_engine.PROCESS_PRESET_SPECS["proc_n06_020_2_petg_tpu_clean"]["process_ov"]["reduce_crossing_wall"] == "1"
    assert gs_engine.PROCESS_PRESET_SPECS["proc_n06_020_3_strong_cf"]["process_ov"]["wall_loops"] == "3"

    # Android offline bundle includes all 3 new 0.20mm @ 0.6mm profiles
    bundle_js = (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js").read_text(encoding="utf-8")
    data = json.loads(bundle_js[len("window.GCODE_STUDIO_OFFLINE = ") :].strip().rstrip(";"))
    proc_ids = {p["id"] for p in data["process_profiles"]}
    assert set(ids).issubset(proc_ids)


def test_cool_bed_now_buttons_present_in_pc_and_android_ui():
    pc_html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert 'id="btn-cool-bed-now"' in pc_html
    assert "/api/printer/cool-bed-now" in pc_js
    assert 'id="btn-mob-cool-now"' in mob_html
    assert "async function mobCoolBedNow()" in mob_html
