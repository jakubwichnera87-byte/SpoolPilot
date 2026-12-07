"""Comprehensive tests for integrated Bambu G-code & Profile Studio (PC API + Android Offline Bundle).

All filesystem mutations use isolated tmp_path for SPOOLPILOT_DATA_DIR and APPDATA
so real user Bambu Studio profiles and SpoolPilot DB are never touched.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_sample_3mf_bytes(layer_height: str = "0.2", nozzle_temp: str = "220") -> bytes:
    buf = io.BytesIO()
    start_gcode = (
        ";===== start printer sound =========\n"
        "M17\nM400 S1\nM1006 S1\nM1006 A45 B10 L100 C0 D0 M0 E0 F0 N0\nM1006 W\n"
        ";===== homing =========\n"
        "G28\n"
        ";===== bed leveling =========\n"
        "G29.2 S1\n"
        "M190 S60\nM109 S220\n"
        ";===== nozzle load line =========\n"
        "G1 X10 Y10 E5 F1200\n"
    )
    end_gcode = (
        ";===== end =========\n"
        "M400\n"
        ";=====printer finish  sound=========\n"
        "M17\nM400 S1\nM1006 S1\nM1006 A48 B10 L100 C0 D0 M0 E0 F0 N0\nM1006 W\n"
        "M104 S0\nM140 S0\nM18\n"
    )
    plate_gcode = (
        "; HEADER_BLOCK_START\n"
        "; estimated printing time (normal mode) = 45m 0s\n"
        "; filament used [g] = 18.50\n"
        "; total filament used [g] = 18.50\n"
        "; total layer number: 100\n"
        "; HEADER_BLOCK_END\n"
        + start_gcode
        + "\n".join(f"; CHANGE_LAYER\n; Z_HEIGHT: {i * 0.2:.2f}\nG1 X20 Y20 Z{i * 0.2:.2f} E0.5 F1200" for i in range(1, 101))
        + "\n"
        + end_gcode
    )
    proj_cfg = {
        "layer_height": layer_height,
        "nozzle_temperature": [nozzle_temp],
        "sparse_infill_density": "15%",
        "wall_loops": "2",
        "machine_start_gcode": start_gcode,
        "machine_end_gcode": end_gcode,
        "before_layer_change_gcode": ";BEFORE_LAYER_CHANGE\n;[layer_z]\n",
        "timelapse_gcode": ";TIMELAPSE\n",
        "printer_settings_id": "Bambu Lab A1 mini 0.4 nozzle",
    }
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/plate_1.gcode", plate_gcode)
        zf.writestr("Metadata/project_settings.config", json.dumps(proj_cfg))
        zf.writestr("Metadata/slice_info.config", '<config><plate><metadata key="weight" value="18.50"/></plate></config>')
    return buf.getvalue()


def _seed_fake_bambu_appdata(fake_appdata: Path) -> Path:
    sys_m = fake_appdata / "BambuStudio" / "system" / "BBL" / "machine"
    sys_f = fake_appdata / "BambuStudio" / "system" / "BBL" / "filament"
    sys_p = fake_appdata / "BambuStudio" / "system" / "BBL" / "process"
    usr_m = fake_appdata / "BambuStudio" / "user" / "123456" / "machine"
    usr_f = fake_appdata / "BambuStudio" / "user" / "123456" / "filament"
    usr_p = fake_appdata / "BambuStudio" / "user" / "123456" / "process"
    for d in (sys_m, sys_f, sys_p, usr_m, usr_f, usr_p):
        d.mkdir(parents=True, exist_ok=True)

    base_machine = {
        "type": "machine",
        "name": "Bambu Lab A1 mini 0.4 nozzle",
        "setting_id": "GM001",
        "from": "system",
        "instantiation": "true",
        "machine_start_gcode": ";===== start printer sound =========\nM1006 S1\nM1006 A45 B10 L100 C0 D0 M0 E0 F0 N0\nM1006 W\nG28\nG29.2 S1\n",
        "machine_end_gcode": ";=====printer finish  sound=========\nM1006 S1\nM1006 A48 B10 L100 C0 D0 M0 E0 F0 N0\nM1006 W\nM18\n",
        "before_layer_change_gcode": ";BEFORE_LAYER_CHANGE\n",
        "timelapse_gcode": ";TIMELAPSE\n",
    }
    (sys_m / "Bambu Lab A1 mini 0.4 nozzle.json").write_text(json.dumps(base_machine), encoding="utf-8")
    (fake_appdata / "BambuStudio" / "BambuStudio.conf").write_text(
        json.dumps({"app": {"sync_user_preset": False}}), encoding="utf-8"
    )
    return fake_appdata


def test_gcode_studio_catalog_combos_apply_melodies_wizard_profiles_and_tools(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "data"
    fake_appdata = _seed_fake_bambu_appdata(tmp_path / "appdata")
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("APPDATA", str(fake_appdata))

    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        # 1. Catalog completeness
        r_cat = client.get("/api/gcode-studio/catalog")
        assert r_cat.status_code == 200
        cat = r_cat.json()
        assert cat["ok"] is True
        assert len(cat["presets"]) == 97
        assert len(cat["process_profiles"]) == 124
        assert len(cat["filament_profiles"]) == 27
        assert len(cat["melodies"]) == 12
        for n in ("0.2", "0.4", "0.6", "0.8"):
            expected_n = 31 if n == "0.4" else (33 if n == "0.6" else 30)
            assert sum(1 for p in cat["process_profiles"] if p["nozzle"] == n) == expected_n

        # 2. Custom Combos CRUD (stored in isolated SPOOLPILOT_DATA_DIR)
        r_cs = client.post(
            "/api/gcode-studio/combos",
            json={"name": "Test Combo", "preset_ids": ["daily_driver_start", "mute_sounds"]},
        )
        assert r_cs.status_code == 200
        assert "Test Combo" in r_cs.json()["combos"]
        assert (data_dir / "gcode_studio_combos.json").is_file()

        r_cd = client.delete("/api/gcode-studio/combos/Test%20Combo")
        assert r_cd.status_code == 200
        assert "Test Combo" not in r_cd.json()["combos"]

        # 3. Apply presets to .3mf + download result
        sample_3mf = _make_sample_3mf_bytes()
        r_ap = client.post(
            "/api/gcode-studio/apply",
            data={
                "preset_ids_json": json.dumps(["daily_driver_start", "melody_mario"]),
                "params_json": "{}",
            },
            files={"file": ("benchy_test.3mf", sample_3mf, "application/octet-stream")},
        )
        assert r_ap.status_code == 200
        ap = r_ap.json()
        assert ap["ok"] is True
        assert len(ap["changes"]) >= 2
        r_dl = client.get(ap["download_url"])
        assert r_dl.status_code == 200
        assert len(r_dl.content) > 100
        with zipfile.ZipFile(io.BytesIO(r_dl.content), "r") as zf:
            mod_cfg = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
            assert "mario" in mod_cfg["machine_end_gcode"].lower()

        # 4. Apply presets to raw .gcode
        raw_gcode = b"; HEADER\nG28\nM1006 S1\nM1006 A45 B10 L100\nM1006 W\nG1 X10 Y10 E5\nM18\n"
        r_ap_g = client.post(
            "/api/gcode-studio/apply",
            data={"preset_ids_json": json.dumps(["mute_sounds"]), "params_json": "{}"},
            files={"file": ("part.gcode", raw_gcode, "text/plain")},
        )
        assert r_ap_g.status_code == 200
        r_dl_g = client.get(r_ap_g.json()["download_url"])
        assert r_dl_g.status_code == 200
        assert b"M1006 A45" not in r_dl_g.content

        # 5. Melody M1006 generator with volume scaling
        r_m100 = client.post("/api/gcode-studio/melodies/gcode", json={"melody_key": "zelda", "volume_pct": 100})
        r_m50 = client.post("/api/gcode-studio/melodies/gcode", json={"melody_key": "zelda", "volume_pct": 50})
        assert r_m100.status_code == 200 and r_m50.status_code == 200
        assert "M1006 S1" in r_m100.json()["gcode"]
        assert r_m100.json()["gcode"] != r_m50.json()["gcode"]

        # 6. Permanent G-code Wizard preview + save to mocked APPDATA
        cfg = dict(cat["wizard_default"])
        cfg["profile_name"] = "Bambu Lab A1 mini 0.4 nozzle - Pytest Wizard"
        r_wp = client.post("/api/gcode-studio/wizard/preview", json={"config": cfg})
        assert r_wp.status_code == 200
        assert r_wp.json()["ok"] is True
        r_ws = client.post("/api/gcode-studio/wizard/save", json={"config": cfg})
        assert r_ws.status_code == 200
        assert len(r_ws.json()["saved_paths"]) >= 1

        # 7. Install filament & process profiles into isolated mocked APPDATA + Profile Manager CRUD + ZIP
        r_if = client.post("/api/gcode-studio/install-filament", json={"mode": "single", "preset_id": "tuned_pla_matte"})
        assert r_if.status_code == 200 and r_if.json()["installed_count"] == 1

        first_proc_id = cat["process_profiles"][0]["id"]
        r_ip = client.post("/api/gcode-studio/install-process", json={"preset_ids": [first_proc_id]})
        assert r_ip.status_code == 200 and r_ip.json()["installed_count"] == 1

        r_pl = client.get("/api/gcode-studio/profiles")
        assert r_pl.status_code == 200
        profs = r_pl.json()["profiles"]
        assert len(profs["machine"]) >= 1
        assert len(profs["filament"]) >= 1
        assert len(profs["process"]) >= 1

        target_path = profs["process"][0]["path"]
        r_dup = client.post("/api/gcode-studio/profiles/duplicate", json={"json_path": target_path, "new_name": "Pytest Proc Copy"})
        assert r_dup.status_code == 200
        dup_path = r_dup.json()["new_path"]

        r_zip = client.post("/api/gcode-studio/profiles/export-zip", json={"json_paths": [dup_path]})
        assert r_zip.status_code == 200
        r_zip_dl = client.get(r_zip.json()["download_url"])
        assert r_zip_dl.status_code == 200 and len(r_zip_dl.content) > 50

        r_del = client.post("/api/gcode-studio/profiles/delete", json={"json_path": dup_path})
        assert r_del.status_code == 200

        # 8. Path traversal protection on Profile Manager
        r_bad = client.post("/api/gcode-studio/profiles/delete", json={"json_path": str(tmp_path / "evil.json")})
        assert r_bad.status_code == 403

        # 9. Tools: Analyze, Compare .3mf, Temp Tower
        r_an = client.post(
            "/api/gcode-studio/tools/analyze",
            data={"price_per_kg_pln": "65"},
            files={"file": ("benchy.3mf", sample_3mf, "application/octet-stream")},
        )
        assert r_an.status_code == 200 and r_an.json()["ok"] is True

        sample_3mf_b = _make_sample_3mf_bytes(layer_height="0.12", nozzle_temp="210")
        r_diff = client.post(
            "/api/gcode-studio/tools/compare-3mf",
            files={
                "file_a": ("a.3mf", sample_3mf, "application/octet-stream"),
                "file_b": ("b.3mf", sample_3mf_b, "application/octet-stream"),
            },
        )
        assert r_diff.status_code == 200
        diff_keys = {d["key"] for d in r_diff.json()["diffs"]}
        assert "layer_height" in diff_keys

        r_tt = client.post(
            "/api/gcode-studio/tools/temp-tower",
            data={"start_temp": "230", "end_temp": "200", "step_temp": "10", "step_mm": "5.0", "base_height_mm": "1.0"},
            files={"file": ("tower.3mf", sample_3mf, "application/octet-stream")},
        )
        assert r_tt.status_code == 200
        r_tt_dl = client.get(r_tt.json()["download_url"])
        assert r_tt_dl.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_tt_dl.content), "r") as zf:
            cfg_out = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
            blc = cfg_out["before_layer_change_gcode"]
            assert "M104 S230" in blc and "M104 S220" in blc and "M104 S200" in blc


def test_android_offline_bundle_parity():
    bundle_js = (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js").read_text(encoding="utf-8")
    assert bundle_js.startswith("window.GCODE_STUDIO_OFFLINE = ")
    raw_json = bundle_js[len("window.GCODE_STUDIO_OFFLINE = ") :].strip().rstrip(";")
    data = json.loads(raw_json)
    assert len(data["presets"]) == 97
    assert len(data["process_profiles"]) == 124
    assert len(data["filament_profiles"]) == 27
    assert len(data["melodies"]) == 12
    assert (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").is_file()
    android_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert 'id="p-gcode"' in android_html
    assert 'src="gcode_studio_offline.js"' in android_html
    assert 'src="gcode_studio_mobile.js"' in android_html


def test_latest_hardware_safety_guards_present_print_auto_eject_anti_ooze_and_cooldown_sec(tmp_path: Path, monkeypatch):
    """Verify 100% of the latest safety & cooldown upgrades from bambu-gcode-presets are active."""
    fake_appdata = _seed_fake_bambu_appdata(tmp_path / "appdata")
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("APPDATA", str(fake_appdata))

    from backend.gcode_studio.engine import (
        _apply_anti_ooze_clean_tip,
        _apply_auto_eject,
        _apply_present_print,
    )
    from backend.gcode_studio.wizard_engine import WizardConfig, build_wizard_gcodes

    end_sample = "G92 E0\nM620 S255\nT255\nM621 S255\nM104 S0\nM140 S0\nM18\n"

    p_g, _ = _apply_present_print(end_sample)
    assert "G1 X-13 F6000" in p_g and "G1 X-13 Y180 F6000" in p_g

    ej_g, _ = _apply_auto_eject(end_sample, is_raw_gcode=False)
    assert "max_layer_z < 120.0" in ej_g and 'print_sequence != "by object"' in ej_g and "G4 S420" in ej_g

    ao_g, _ = _apply_anti_ooze_clean_tip(end_sample)
    assert "G1 E-3.0 F600" in ao_g and "E-12" not in ao_g and "M109 S140" not in ao_g and "M400 P6000" in ao_g and 'print_sequence == "by object"' in ao_g

    cfg = WizardConfig(wait_bed_cool=True, wait_bed_cool_temp="39", wait_bed_cool_sec=210)
    res = build_wizard_gcodes(cfg)
    eg = res.get("gcodes", res).get("machine_end_gcode", "")
    assert "210" in eg


def test_universal_duplicate_profile_detector_and_cleaner_with_backup(tmp_path: Path, monkeypatch):
    """Verify exact-name, superseded Tuned filament, superseded legacy process, backup & path-traversal guard."""
    data_dir = tmp_path / "data"
    fake_appdata = _seed_fake_bambu_appdata(tmp_path / "appdata")
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("APPDATA", str(fake_appdata))

    from backend import main as main_mod
    from backend.gcode_studio import engine as eng

    usr_f = fake_appdata / "BambuStudio" / "user" / "123456" / "filament"
    usr_p = fake_appdata / "BambuStudio" / "user" / "123456" / "process"

    # Install current tuned filaments + 0.4 mm process suite into mocked APPDATA
    eng.install_all_tuned_filaments_to_bambu(False, False)
    eng.install_custom_process_profiles_to_bambu(None, "0.4")

    # Seed 4 types of real duplicates/legacy profiles + 1 custom user profile that MUST stay untouched
    (usr_f / "Bambu PLA Basic @BBL A1M - 3 Szybki Mniej Bezp (26).json").write_text(
        json.dumps({"type": "filament", "name": "Bambu PLA Basic @BBL A1M - 3 Szybki Mniej Bezp (26)"}), encoding="utf-8"
    )
    (usr_f / "Bambu PLA Basic @BBL A1M - Tuned.json").write_text(
        json.dumps({"type": "filament", "name": "Bambu PLA Basic @BBL A1M - Tuned"}), encoding="utf-8"
    )
    (usr_f / "My Custom Silk.json").write_text(
        json.dumps({"type": "filament", "name": "My Custom Silk"}), encoding="utf-8"
    )
    (usr_f / "My Custom Silk (dup).json").write_text(
        json.dumps({"type": "filament", "name": "My Custom Silk"}), encoding="utf-8"
    )
    (usr_f / "My Unique User Filament.json").write_text(
        json.dumps({"type": "filament", "name": "My Unique User Filament"}), encoding="utf-8"
    )
    (usr_p / "0.20mm [1_5] Ultra Jakosc i Cisza @BBL A1M.json").write_text(
        json.dumps({"type": "process", "name": "0.20mm [1_5] Ultra Jakosc i Cisza @BBL A1M"}), encoding="utf-8"
    )
    (usr_p / "1. 0.20mm Codzienny Zloty Srodek @BBL A1M.json").write_text(
        json.dumps({"type": "process", "name": "1. 0.20mm Codzienny Zloty Srodek @BBL A1M"}), encoding="utf-8"
    )

    with TestClient(main_mod.app) as client:
        r_d = client.get("/api/gcode-studio/profiles/duplicates")
        assert r_d.status_code == 200
        d = r_d.json()
        assert d["by_category"]["exact_name"] == 1
        assert d["by_category"]["superseded_filament"] == 2
        assert d["by_category"]["superseded_process"] == 2
        assert d["total_duplicates"] == 5
        dup_names = {x["name"] for x in d["items"]}
        assert "My Unique User Filament" not in dup_names

        # Path traversal guard on selective cleanup
        r_evil = client.post(
            "/api/gcode-studio/profiles/cleanup-duplicates",
            json={"paths": [str(tmp_path / "outside.json")], "scope": "all"},
        )
        assert r_evil.status_code == 403

        # Run full cleanup via API
        r_cl = client.post("/api/gcode-studio/profiles/cleanup-duplicates", json={"scope": "all"})
        assert r_cl.status_code == 200
        cl = r_cl.json()
        assert cl["removed_count"] == 5
        assert cl["backup_dir"] and Path(cl["backup_dir"]).is_dir()

        # Verify 0 duplicates remain AND unique custom filament was untouched
        r_d2 = client.get("/api/gcode-studio/profiles/duplicates")
        assert r_d2.status_code == 200
        assert r_d2.json()["total_duplicates"] == 0
        assert (usr_f / "My Unique User Filament.json").is_file()
