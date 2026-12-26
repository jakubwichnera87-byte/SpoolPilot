import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.gcode_studio import engine, profile_editor, wizard_engine
from backend.main import app

BASE = "/api/gcode-studio/profiles/editor"
A1M_04 = "Bambu Lab A1 mini 0.4 nozzle"
A1M_08 = "Bambu Lab A1 mini 0.8 nozzle"


def _write_json(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def _setup_a1m_studio(root: Path) -> dict[str, Path]:
    _write_json(
        root / "BambuStudio.conf",
        {
            "presets": {
                "machine": f"{A1M_04} - Wlasny",
                "print": "0.20mm Standard @BBL A1M",
                "filament_01": "Bambu PLA Basic @BBL A1M - Tuned",
            }
        },
    )
    sys_m = root / "system/BBL/machine"
    _write_json(
        sys_m / f"{A1M_04}.json",
        {
            "name": A1M_04,
            "setting_id": "GM_A1M_04",
            "machine_start_gcode": (
                "M1002 gcode_claim_action : 2\n"
                "M190 S[bed_temperature_initial_layer_single]\n"
                "M109 S[nozzle_temperature_initial_layer]\n"
                "M620 M\nM620 S[initial_no_support_extruder]A\n"
                "G1 X10 Y10 Z0.2 F3000\n"
                "M621 S[initial_no_support_extruder]A\n"
                "G29.2 S1\n"
                "G29.1 Z-0.02\n"
            ),
            "machine_end_gcode": (
                "M400\nG1 Z10 F1200\n"
                "M104 S0\nM140 S0\n"
                "M620 S255\nM621 S255\n"
                "M1006 S1\nM1006 A50 B10 L50\nM1006 W\n"
            ),
            "time_lapse_gcode": "; timelapse\nG4 P100\n",
        },
    )
    _write_json(
        sys_m / f"{A1M_08}.json",
        {
            "name": A1M_08,
            "setting_id": "GM_A1M_08",
            "machine_start_gcode": "M190 S60\nM109 S220\nM620 S0A\nM621 S0A\nG29.2 S1\n",
            "machine_end_gcode": "M400\nM104 S0\nM140 S0\n",
        },
    )

    user = root / "user/3625213121"
    m04 = _write_json(
        user / f"machine/{A1M_04} - Wlasny.json",
        {
            "from": "User",
            "inherits": A1M_04,
            "name": f"{A1M_04} - Wlasny",
            "printer_settings_id": f"{A1M_04} - Wlasny",
            "nozzle_type": "hardened_steel",
            "retraction_length": ["0.8"],
            "machine_start_gcode": "M190 S60\nM109 S220\nM620 S0A\nM621 S0A\nG29.2 S1\n",
            "machine_end_gcode": "M400\nM104 S0\nM140 S0\n",
        },
    )
    m04.with_suffix(".info").write_text("sync_info = done\nuser_id = 3625213121\nsetting_id = PM04\n", encoding="utf-8")

    m08 = _write_json(
        user / f"machine/{A1M_08} - Wlasny.json",
        {
            "from": "User",
            "inherits": A1M_08,
            "name": f"{A1M_08} - Wlasny",
            "printer_settings_id": f"{A1M_08} - Wlasny",
            "machine_start_gcode": "M190 S60\nM109 S220\nM620 S0A\nM621 S0A\nG29.2 S1\n",
            "machine_end_gcode": "M400\nM104 S0\nM140 S0\n",
        },
    )
    m08.with_suffix(".info").write_text("sync_info = done\nuser_id = 3625213121\nsetting_id = PM08\n", encoding="utf-8")

    pla = _write_json(
        user / "filament/Bambu PLA Basic @BBL A1M - Tuned.json",
        {
            "from": "User",
            "inherits": "Bambu PLA Basic @BBL A1M",
            "name": "Bambu PLA Basic @BBL A1M - Tuned",
            "filament_settings_id": ["Bambu PLA Basic @BBL A1M - Tuned"],
            "filament_type": ["PLA"],
            "compatible_printers": [A1M_04],
            "filament_max_volumetric_speed": ["21"],
            "nozzle_temperature": ["220"],
            "nozzle_temperature_initial_layer": ["220"],
            "textured_plate_temp": ["65"],
            "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"],
            "pressure_advance": ["0.02"],
            "enable_pressure_advance": ["1"],
            "fan_min_speed": ["60"],
            "fan_max_speed": ["100"],
            "overhang_fan_speed": ["100"],
            "filament_retraction_length": ["0.8"],
            "filament_z_hop": ["0.4"],
            "filament_wipe": ["1"],
            "filament_wipe_distance": ["2"],
            "slow_down_layer_time": ["8"],
        },
    )
    pla.with_suffix(".info").write_text("sync_info = done\nuser_id = 3625213121\nsetting_id = PFPLA\n", encoding="utf-8")

    petg = _write_json(
        user / "filament/Bambu PETG Basic @BBL A1M - Tuned.json",
        {
            "from": "User",
            "inherits": "Bambu PETG Basic @BBL A1M",
            "name": "Bambu PETG Basic @BBL A1M - Tuned",
            "filament_settings_id": ["Bambu PETG Basic @BBL A1M - Tuned"],
            "filament_type": ["PETG"],
            "compatible_printers": [A1M_04],
            "filament_max_volumetric_speed": ["12"],
            "nozzle_temperature": ["255"],
            "textured_plate_temp": ["70"],
            "hot_plate_temp": ["70"],
            "filament_flow_ratio": ["0.95"],
            "fan_max_speed": ["40"],
        },
    )
    petg.with_suffix(".info").write_text("sync_info = done\nuser_id = 3625213121\nsetting_id = PFPETG\n", encoding="utf-8")

    return {"m04": m04, "m08": m08, "pla": pla, "petg": petg}


@pytest.fixture
def a1m_client(tmp_path, monkeypatch):
    monkeypatch.setenv("BAMBUSPOOL_STUDIO_APPDATA_DIR", str(tmp_path))
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(engine, "is_bambu_studio_running", lambda: False)
    paths = _setup_a1m_studio(tmp_path)
    with TestClient(app) as client:
        yield client, paths, tmp_path


def test_audit_machine_catches_a1m_hazards_and_duplicates():
    bad_start = (
        "; header\n"
        "M190 S95\n"
        "M104 S315\n"
        "M620 S0A\n"
        "M622 J1\n"
        "{if bed_type == 'Textured PEI Plate'}\n"
        "G1 Z195 F1200\n"
        "G1 X10 Y10 F3000\n"
        "; (Preset: Poop Saver)\n"
        "; (Preset: Poop Saver)\n"
        "M400\n"
    )
    bad_end = (
        "M190 R35\n"
        "M1006 S1\nM1006 W\n"
        "M1006 S1\nM1006 W\n"
        "; @WIZARD_STATE {\"ams_load\": true}\n"
    )
    doc = {
        "name": f"{A1M_04} - Broken",
        "inherits": A1M_04,
        "machine_start_gcode": bad_start,
        "machine_end_gcode": bad_end,
    }
    report = profile_editor.audit_profile("machine", doc, doc)
    codes = {i["code"] for i in report["issues"]}
    assert not report["ok"]
    assert report["severity"] == "error"
    assert "m620_unbalanced" in codes
    assert "m622_start_unbalanced" in codes
    assert "template_if_unbalanced" in codes
    assert "forbidden_m190_r" in codes
    assert "a1m_z_bounds" in codes
    assert "a1m_bed_temp_limit" in codes
    assert "a1m_nozzle_temp_limit" in codes
    assert "legacy_braces_comment" in codes
    assert "duplicate_preset_block" in codes
    assert "duplicate_melody" in codes
    assert "missing_m109" in codes


def test_audit_filament_a1m_nozzle_and_material_rules():
    # 0.2 mm + PLA-CF -> clog error + bed > 80°C error + high MVS warning
    cf_doc = {
        "name": "Bambu PLA-CF @BBL A1M 0.2",
        "filament_type": ["PLA-CF"],
        "filament_max_volumetric_speed": ["16"],
        "textured_plate_temp": ["85"],
        "nozzle_temperature": ["230"],
        "compatible_printers": ["Bambu Lab A1 mini 0.2 nozzle"],
    }
    r_cf = profile_editor.audit_profile("filament", cf_doc, cf_doc, target_nozzle="0.2")
    cf_codes = {i["code"] for i in r_cf["issues"]}
    assert not r_cf["ok"]
    assert "nozzle_02_abrasive_clog" in cf_codes
    assert "a1m_bed_temp_limit" in cf_codes

    # 0.4 mm PLA with excessive volumetric speed
    fast_pla = {
        "name": "Bambu PLA Basic @BBL A1M",
        "filament_type": ["PLA"],
        "filament_max_volumetric_speed": ["35"],
        "nozzle_temperature": ["220"],
        "textured_plate_temp": ["65"],
    }
    r_fast = profile_editor.audit_profile("filament", fast_pla, fast_pla, target_nozzle="0.4")
    assert "volumetric_too_high" in {i["code"] for i in r_fast["issues"]}

    # TPU with high retraction
    tpu_doc = {
        "name": "Generic TPU 95A @BBL A1M",
        "filament_type": ["TPU"],
        "filament_max_volumetric_speed": ["3.2"],
        "filament_retraction_length": ["2.0"],
        "nozzle_temperature": ["225"],
        "textured_plate_temp": ["35"],
    }
    r_tpu = profile_editor.audit_profile("filament", tpu_doc, tpu_doc, target_nozzle="0.4")
    tpu_codes = {i["code"] for i in r_tpu["issues"]}
    assert "tpu_no_ams_lite" in tpu_codes
    assert "tpu_retraction_high" in tpu_codes

    # PETG on Smooth PEI -> glue reminder + high min fan warning
    petg_doc = {
        "name": "Bambu PETG Basic @BBL A1M",
        "filament_type": ["PETG"],
        "hot_plate_temp": ["70"],
        "fan_min_speed": ["75"],
        "fan_max_speed": ["90"],
    }
    r_petg = profile_editor.audit_profile("filament", petg_doc, petg_doc, target_nozzle="0.4")
    petg_codes = {i["code"] for i in r_petg["issues"]}
    assert "petg_smooth_pei_glue" in petg_codes
    assert "petg_fan_too_high" in petg_codes

    # Multi-nozzle PLA preset (0.2/0.4/0.6/0.8) must NOT falsely lock onto 0.2 mm
    multi_pla = {
        "name": "Bambu PLA Basic @BBL A1M - 2 Codzienny Tuned (23)",
        "filament_type": ["PLA"],
        "filament_max_volumetric_speed": ["23"],
        "compatible_printers": [
            "Bambu Lab A1 mini 0.2 nozzle",
            "Bambu Lab A1 mini 0.4 nozzle",
            "Bambu Lab A1 mini 0.6 nozzle",
            "Bambu Lab A1 mini 0.8 nozzle",
        ],
    }
    assert profile_editor._detect_nozzle_mm(multi_pla, multi_pla) is None
    r_multi = profile_editor.audit_profile("filament", multi_pla, multi_pla)
    assert "volumetric_too_high" not in {i["code"] for i in r_multi["issues"]}

    # TPU labeled "(Bez AMS)" must NOT be misclassified as TPU_AMS
    tpu_bez = {
        "name": "Bambu TPU 95A @BBL A1M - Tuned (5, Bez AMS)",
        "filament_type": ["TPU"],
    }
    assert profile_editor._detect_material_family(tpu_bez, tpu_bez) == "TPU"
    tpu_for_ams = {
        "name": "Bambu TPU for AMS @BBL A1M - Tuned (12, AMS Safe)",
        "filament_type": ["TPU"],
    }
    assert profile_editor._detect_material_family(tpu_for_ams, tpu_for_ams) == "TPU_AMS"


def test_nozzle_tuner_recommend_save_copy_and_restore(a1m_client):
    client, paths, _ = a1m_client
    cat = client.get(BASE).json()
    pla_item = next(i for i in cat["items"] if i["name"] == "Bambu PLA Basic @BBL A1M - Tuned")

    # 1. Read returns enriched metadata (audit, backups, detected_nozzle, detected_material)
    doc = client.post(BASE + "/read", json={"key": pla_item["key"]}).json()
    assert doc["kind"] == "filament"
    assert doc["detected_nozzle"] == "0.4"
    assert doc["detected_material"] == "PLA"
    assert isinstance(doc["audit"], dict)

    # 2. Recommend for 0.8 mm balanced with spool calibration override
    rec = client.post(
        BASE + "/recommend-nozzle",
        json={
            "key": pla_item["key"],
            "nozzle_mm": "0.8",
            "style": "balanced",
            "spool_flow_ratio": 0.965,
            "spool_pa_k": 0.015,
        },
    )
    assert rec.is_success, rec.text
    rj = rec.json()
    assert rj["nozzle_mm"] == "0.8"
    assert rj["patch"]["filament_flow_ratio"] == ["0.965"]
    assert rj["patch"]["pressure_advance"] == ["0.015"]
    assert float(rj["patch"]["filament_max_volumetric_speed"][0]) <= 29.0
    assert int(rj["patch"]["nozzle_temperature"][0]) >= 225

    # 3. Unsafe 0.2 mm + PLA-CF is blocked with 422
    bad_cf = client.post(
        BASE + "/recommend-nozzle",
        json={"key": pla_item["key"], "nozzle_mm": "0.2", "style": "quality", "material_override": "PLA_CF"},
    )
    assert bad_cf.status_code == 422

    # 4. Unsafe 0.2 mm + TPU is blocked with 422
    bad_tpu = client.post(
        BASE + "/recommend-nozzle",
        json={"key": pla_item["key"], "nozzle_mm": "0.2", "style": "quality", "material_override": "TPU"},
    )
    assert bad_tpu.status_code == 422

    # 5. Live audit endpoint checks pending changes
    aud = client.post(
        BASE + "/audit",
        json={"key": pla_item["key"], "changes": {"textured_plate_temp": ["95"]}, "target_nozzle": "0.8"},
    )
    assert aud.is_success, aud.text
    assert not aud.json()["ok"]
    assert any(i["code"] == "a1m_bed_temp_limit" for i in aud.json()["issues"])

    # 6. Save copy bound to 0.8 mm nozzle — includes BOTH stock 0.8 AND user custom 0.8 machine profile, NOT 0.4!
    copy_res = client.post(
        BASE + "/save-copy",
        json={
            "key": pla_item["key"],
            "revision": doc["revision"],
            "new_name": "Bambu PLA Basic @BBL A1M - 0.8 Tuned",
            "changes": rj["patch"],
            "target_nozzle": "0.8",
        },
    )
    assert copy_res.is_success, copy_res.text
    cj = copy_res.json()
    assert A1M_08 in cj["compatible_printers"]
    assert f"{A1M_08} - Wlasny" in cj["compatible_printers"]
    assert A1M_04 not in cj["compatible_printers"]
    saved_copy = json.loads((paths["pla"].parent / cj["saved"]).read_text(encoding="utf-8"))
    assert saved_copy["filament_flow_ratio"] == ["0.965"]
    assert saved_copy["name"] == "Bambu PLA Basic @BBL A1M - 0.8 Tuned"

    # 7. Save in-place creates .bak, then restore endpoint restores exact original bytes
    orig_bytes = paths["pla"].read_bytes()
    s_res = client.post(
        BASE + "/save",
        json={"key": pla_item["key"], "revision": doc["revision"], "changes": {"nozzle_temperature": ["232"]}},
    )
    assert s_res.is_success, s_res.text
    bak_name = s_res.json()["backup"]
    assert json.loads(paths["pla"].read_text(encoding="utf-8"))["nozzle_temperature"] == ["232"]

    doc2 = client.post(BASE + "/read", json={"key": pla_item["key"]}).json()
    assert any(b["filename"] == bak_name for b in doc2["backups"])
    rest = client.post(
        BASE + "/restore",
        json={"key": pla_item["key"], "revision": doc2["revision"], "backup_name": bak_name},
    )
    assert rest.is_success, rest.text
    assert paths["pla"].read_bytes() == orig_bytes


def test_wizard_real_load_save_preserves_custom_keys_creates_backup_and_avoids_duplicates(a1m_client):
    client, paths, _ = a1m_client
    m04 = paths["m04"]

    # 1. Load existing user profile into Wizard
    lr = client.post("/api/gcode-studio/wizard/load-profile", json={"json_path": str(m04)})
    assert lr.is_success, lr.text
    lj = lr.json()
    assert lj["editing_path"] == str(m04.resolve())
    assert lj["config"]["profile_name"] == f"{A1M_04} - Wlasny"
    assert lj["config"]["base_printer"] == A1M_04
    assert isinstance(lj["audit"], dict)

    # 2. Tweak settings (including legacy post_fan_cool_90s -> wait_bed_cool) and save in-place
    cfg = dict(lj["config"])
    cfg["parallel_preheat"] = True
    cfg["wait_bed_cool"] = True
    cfg["wait_bed_cool_temp"] = "90s"
    cfg["post_fan_cool_90s"] = False
    cfg["start_melody"] = "Cisza (Mute)"
    cfg["end_melody"] = "Fabryczna Bambu"

    sr1 = client.post("/api/gcode-studio/wizard/save", json={"config": cfg, "editing_path": str(m04)})
    assert sr1.is_success, sr1.text
    s1 = sr1.json()
    assert s1["overwrote_existing"] is True
    assert len(s1["backup_names"]) >= 1
    assert (m04.parent / s1["backup_names"][0]).is_file()

    # Non-wizard machine keys from the user's original profile are preserved!
    saved_doc = json.loads(m04.read_text(encoding="utf-8"))
    assert saved_doc["nozzle_type"] == "hardened_steel"
    assert saved_doc["retraction_length"] == ["0.8"]
    assert "@WIZARD_STATE_B64" in saved_doc["machine_end_gcode"]

    # 3. Roundtrip: reload -> save again -> verify ZERO duplicate blocks or duplicate melodies!
    lr2 = client.post("/api/gcode-studio/wizard/load-profile", json={"json_path": str(m04)})
    assert lr2.is_success, lr2.text
    cfg2 = lr2.json()["config"]
    assert cfg2["parallel_preheat"] is True
    assert cfg2["wait_bed_cool"] is True
    assert cfg2["wait_bed_cool_temp"] == "90s"
    assert cfg2["post_fan_cool_90s"] is False

    sr2 = client.post("/api/gcode-studio/wizard/save", json={"config": cfg2, "editing_path": str(m04)})
    assert sr2.is_success, sr2.text
    audit2 = sr2.json()["audit"]
    dup_codes = [i["code"] for i in audit2["issues"] if "dup" in i["code"]]
    assert dup_codes == [], f"Unexpected duplicate audit issues after roundtrip: {dup_codes}"


def test_preferred_print_title_keeps_plate_name_over_project_title():
    from backend.printer_hub import _preferred_print_title

    # Multi-plate project: keep descriptive active plate name over generic project title
    assert (
        _preferred_print_title(
            "Poziom4_Mini Brace (drukuj 4x).3mf",
            "Stojak A1 Mini - Dol 2 Szuflady",
        )
        == "Poziom4_Mini Brace (drukuj 4x)"
    )
    # Generic plate_1 subtask: fall back to .3mf title
    assert _preferred_print_title("Metadata/plate_1.gcode", "My Nice Model") == "My Nice Model"
    assert _preferred_print_title("plate_2", "My Nice Model") == "My Nice Model"
    assert _preferred_print_title("", "Fallback Title") == "Fallback Title"

