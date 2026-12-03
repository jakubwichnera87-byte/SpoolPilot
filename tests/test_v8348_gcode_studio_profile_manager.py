"""v8.3.48 regression tests: full in-place Bambu Studio Profile Manager & Wizard editing without duplicates."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend import main as main_mod
from backend.gcode_studio import engine as gs_eng, wizard_engine as gs_wiz


def _setup_fake_bambu_appdata(tmp_path: Path, monkeypatch) -> Path:
    appdata = tmp_path / "AppData"
    bambu = appdata / "BambuStudio"
    user_acc = bambu / "user" / "123456789"
    for sub in ("machine", "filament", "process"):
        (user_acc / sub).mkdir(parents=True, exist_ok=True)
    sys_m = bambu / "system" / "BBL" / "machine"
    sys_m.mkdir(parents=True, exist_ok=True)
    (sys_m / "Bambu Lab A1 mini 0.4 nozzle.json").write_text(
        json.dumps(
            {
                "type": "machine",
                "name": "Bambu Lab A1 mini 0.4 nozzle",
                "setting_id": "GM001",
                "machine_start_gcode": "M104 S140\nM190 S60\nG28\nG29.2 S1\nM620 S0\nM621 S0\n",
                "machine_end_gcode": "G92 E0\nM620 S255\nT255\nM621 S255\nM104 S0\nM140 S0\nM18\n",
                "time_lapse_gcode": "; timelapse\n",
                "before_layer_change_gcode": "; layer\n",
            }
        ),
        encoding="utf-8",
    )
    # Write a minimal valid BambuStudio.conf
    conf_data = {
        "app": {"version": "02.09.02.62", "sync_user_preset": False, "user_bed_type": True},
        "presets": {"machine": "Bambu Lab A1 mini 0.4 nozzle - Moj Start"},
        "user_bed_type_list": {},
    }
    (bambu / "BambuStudio.conf").write_text(json.dumps(conf_data, indent=4), encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda: None)
    monkeypatch.setattr(gs_eng, "is_bambu_studio_running", lambda: False)
    return user_acc


def test_inplace_filament_and_process_edit_preserves_cloud_setting_id_without_duplicates(tmp_path: Path, monkeypatch):
    user_acc = _setup_fake_bambu_appdata(tmp_path, monkeypatch)

    fil_json = user_acc / "filament" / "My Tuned PLA.json"
    fil_info = user_acc / "filament" / "My Tuned PLA.info"
    fil_json.write_text(
        json.dumps({"type": "filament", "name": "My Tuned PLA", "inherits": "Bambu PLA Basic", "nozzle_temperature": ["220"]}),
        encoding="utf-8",
    )
    # Simulate an already cloud-synced preset: empty sync_info + existing cloud setting_id
    fil_info.write_text(
        "sync_info = \nuser_id = 123456789\nsetting_id = GFUS99887766\nbase_id = GFSA00\nupdated_time = 1700000000\n",
        encoding="utf-8",
    )

    proc_json = user_acc / "process" / "My Fast 0.20.json"
    proc_info = user_acc / "process" / "My Fast 0.20.info"
    proc_json.write_text(
        json.dumps({"type": "process", "name": "My Fast 0.20", "inherits": "0.20mm Standard @BBL A1M", "layer_height": "0.20"}),
        encoding="utf-8",
    )
    proc_info.write_text(
        "sync_info = \nuser_id = 123456789\nsetting_id = GPUS55443322\nbase_id = GP004\nupdated_time = 1700000000\n",
        encoding="utf-8",
    )

    with TestClient(main_mod.app) as client:
        # 1. Edit filament params in-place
        r_fil = client.post(
            "/api/gcode-studio/profiles/update-params",
            json={
                "json_path": str(fil_json),
                "kind": "filament",
                "updates": {"nozzle_temperature": "215", "filament_flow_ratio": "0.97", "filament_max_volumetric_speed": "22"},
            },
        )
        assert r_fil.status_code == 200 and r_fil.json()["ok"] is True
        assert len(list((user_acc / "filament").glob("*.json"))) == 1
        updated_fil = json.loads(fil_json.read_text(encoding="utf-8"))
        assert updated_fil["nozzle_temperature"] == ["215"]
        assert updated_fil["filament_flow_ratio"] == ["0.97"]
        info_txt = fil_info.read_text(encoding="utf-8")
        assert "setting_id = GFUS99887766" in info_txt
        assert "sync_info = update" in info_txt

        # 2. Edit process params in-place
        r_proc = client.post(
            "/api/gcode-studio/profiles/update-params",
            json={
                "json_path": str(proc_json),
                "kind": "process",
                "updates": {"layer_height": "0.16", "wall_loops": "4", "sparse_infill_density": "20", "outer_wall_speed": "140"},
            },
        )
        assert r_proc.status_code == 200 and r_proc.json()["ok"] is True
        assert len(list((user_acc / "process").glob("*.json"))) == 1
        updated_proc = json.loads(proc_json.read_text(encoding="utf-8"))
        assert updated_proc["layer_height"] == "0.16"
        assert updated_proc["wall_loops"] == "4"
        assert updated_proc["sparse_infill_density"] == "20%"
        assert updated_proc["outer_wall_speed"] == ["140"]
        pinfo_txt = proc_info.read_text(encoding="utf-8")
        assert "setting_id = GPUS55443322" in pinfo_txt
        assert "sync_info = update" in pinfo_txt

        # 3. Raw JSON edit in-place + path-traversal rejection
        r_raw = client.post(
            "/api/gcode-studio/profiles/raw-update",
            json={"json_path": str(fil_json), "raw_json": {**updated_fil, "filament_cost": ["79"]}},
        )
        assert r_raw.status_code == 200 and r_raw.json()["ok"] is True
        assert json.loads(fil_json.read_text(encoding="utf-8"))["filament_cost"] == ["79"]
        assert "setting_id = GFUS99887766" in fil_info.read_text(encoding="utf-8")

        r_evil = client.post(
            "/api/gcode-studio/profiles/raw-update",
            json={"json_path": str(tmp_path / "outside.json"), "raw_json": {"a": 1}},
        )
        assert r_evil.status_code == 403


def test_wizard_inplace_overwrite_rename_bed_type_and_batch_delete(tmp_path: Path, monkeypatch):
    user_acc = _setup_fake_bambu_appdata(tmp_path, monkeypatch)

    with TestClient(main_mod.app) as client:
        # 1. Create initial printer profile via Wizard
        cfg = gs_wiz.WizardConfig(profile_name="A1M Daily Fast", parallel_preheat=True, anti_ooze_tip=True)
        r1 = client.post("/api/gcode-studio/wizard/save", json={"config": cfg.__dict__})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["ok"] is True and d1["overwrote_existing"] is False
        mach_dir = user_acc / "machine"
        assert [p.stem for p in mach_dir.glob("*.json")] == ["A1M Daily Fast"]
        p1 = mach_dir / "A1M Daily Fast.json"
        # Simulate Bambu Cloud assigning a setting_id
        (mach_dir / "A1M Daily Fast.info").write_text(
            "sync_info = \nuser_id = 123456789\nsetting_id = GMUS11223344\nbase_id = GM001\nupdated_time = 1700000000\n",
            encoding="utf-8",
        )

        # Catalog must list the saved printer profile for the Wizard loader dropdown
        cat = client.get("/api/gcode-studio/catalog").json()
        assert any(up["name"] == "A1M Daily Fast" for up in cat["user_printer_profiles"])

        # 2. Overwrite in-place with same name + manual override -> preserves cloud setting_id, still 1 file!
        cfg.wait_bed_cool = True
        r2 = client.post(
            "/api/gcode-studio/wizard/save",
            json={
                "config": cfg.__dict__,
                "editing_path": str(p1),
                "override_gcodes": {"machine_start_gcode": "; CUSTOM MANUAL START\nG28\n"},
            },
        )
        assert r2.status_code == 200 and r2.json()["overwrote_existing"] is True
        assert [p.stem for p in mach_dir.glob("*.json")] == ["A1M Daily Fast"]
        saved_j = json.loads(p1.read_text(encoding="utf-8"))
        assert "; CUSTOM MANUAL START" in saved_j["machine_start_gcode"]
        info2 = (mach_dir / "A1M Daily Fast.info").read_text(encoding="utf-8")
        assert "setting_id = GMUS11223344" in info2 and "sync_info = update" in info2

        # 3. Rename in-place via editing_path -> old file removed, STILL only 1 printer profile!
        cfg.profile_name = "A1M Daily Pro"
        r3 = client.post(
            "/api/gcode-studio/wizard/save",
            json={"config": cfg.__dict__, "editing_path": str(p1)},
        )
        assert r3.status_code == 200 and r3.json()["overwrote_existing"] is True
        assert [p.stem for p in mach_dir.glob("*.json")] == ["A1M Daily Pro"]
        p2 = mach_dir / "A1M Daily Pro.json"

        # 4. Set build plate directly on printer profile
        r_bed = client.post(
            "/api/gcode-studio/profiles/set-bed-type",
            json={"json_path": str(p2), "bed_type": "Supertack Plate"},
        )
        assert r_bed.status_code == 200 and r_bed.json()["ok"] is True
        assert r_bed.json()["bed_type"] == "Supertack Plate"

        # 5. Batch delete removes profile cleanly
        r_del = client.post(
            "/api/gcode-studio/profiles/batch-delete",
            json={"json_paths": [str(p2)]},
        )
        assert r_del.status_code == 200 and r_del.json()["total_deleted"] == 1
        assert list(mach_dir.glob("*.json")) == []
