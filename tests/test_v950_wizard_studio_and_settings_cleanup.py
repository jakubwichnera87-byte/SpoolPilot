"""Regression & feature tests for SpoolPilot v9.5.0:
- Wizard-first G-code Studio (Presets tab removed from PC & Android UI)
- Duplicated G-code settings removed from Android & PC Settings (with Wizard shortcut & backend compat)
- Zero silent override of Wizard ams_unload_end by legacy DB setting
- auto_eject vs present_print / end_showcase_pose conflict fix
- 7 built-in Wizard templates (incl. TPU External & Full Calibration) + synthetic fallback template
- Custom Wizard Templates CRUD API (/api/gcode-studio/wizard/templates)
- Direct Wizard Apply-to-File (.3mf & .gcode) with Dry-Run Diff & 11-rule X-Ray audit
- X-Ray Inspector Rule #11 (flow_cal_status)
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db as db_mod
from backend import main as main_mod
from backend.gcode_studio import gcode_inspector as gi
from backend.gcode_studio import wizard_engine as wiz

ROOT = Path(__file__).resolve().parents[1]


def _make_sample_3mf() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "Metadata/project_settings.config",
            json.dumps(
                {
                    "printer_model": "Bambu Lab A1 mini",
                    "machine_start_gcode": "; old start\nG28\nM109 S220\n",
                    "machine_end_gcode": "; old end\nM104 S0\nM140 S0\n",
                    "before_layer_change_gcode": "; old layer\nG92 E0\n",
                    "time_lapse_gcode": "; old tl\n",
                }
            ),
        )
        zf.writestr(
            "Metadata/plate_1.gcode",
            "; HEADER_BLOCK_START\n"
            "; BambuStudio 01.10.00.89\n"
            "; EXECUTABLE_BLOCK_START\n"
            "G90\nM83\nG28\nG29.2 S1\n"
            "M109 S220\nM140 S60\n"
            "; CHANGE_LAYER\n; Z:0.2\n; LAYER_CHANGE\n; layer num/total_layer_count: 1/2\n"
            "G1 X20 Y20 E2.0 F3000\n"
            "; CHANGE_LAYER\n; Z:0.4\n; LAYER_CHANGE\n; layer num/total_layer_count: 2/2\n"
            "G1 X30 Y30 E2.0 F3000\n"
            "; EXECUTABLE_BLOCK_END\n"
            "M104 S0\nM140 S0\nM84\n",
        )
    return buf.getvalue()


def _make_sample_gcode() -> bytes:
    return (
        "; HEADER_BLOCK_START\n"
        "; BambuStudio 01.10.00.89\n"
        "; MACHINE_START_GCODE_START\n"
        "G28\nG29.2 S1\nM109 S220\n"
        "; MACHINE_START_GCODE_END\n"
        "; CHANGE_LAYER\n; Z:0.2\n; LAYER_CHANGE\n; layer num/total_layer_count: 1/2\n"
        "G1 X20 Y20 E2.0 F3000\n"
        "; CHANGE_LAYER\n; Z:0.4\n; LAYER_CHANGE\n; layer num/total_layer_count: 2/2\n"
        "G1 X30 Y30 E2.0 F3000\n"
        "; MACHINE_END_GCODE_START\n"
        "M104 S0\nM140 S0\nM84\n"
        "; MACHINE_END_GCODE_END\n"
    ).encode("utf-8")


def test_v950_settings_cleanup_and_wizard_shortcuts():
    """Verify 3 duplicated G-code checkboxes are removed from PC & Android Settings and replaced with Wizard shortcuts."""
    and_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    pc_html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")

    # Removed from Android Settings UI
    assert 'id="st-blink-led"' not in and_html
    assert 'id="st-active-fan-cool"' not in and_html
    assert 'id="st-disable-ams-unload"' not in and_html
    assert 'id="btn-st-open-gcode-wiz"' in and_html

    # Removed from PC Settings UI & save payload
    assert 'id="chk-blink-led-finish"' not in pc_html
    assert 'id="chk-active-fan-bed-cool"' not in pc_html
    assert 'id="btn-pc-set-open-gcode-wiz"' in pc_html
    assert 'id="inp-workshop-bed-cool-temp"' in pc_html
    assert "blink_led_on_finish:" not in pc_js
    assert "active_fan_until_bed_cooled:" not in pc_js
    assert "disable_ams_auto_unload:" not in pc_js


def test_v950_presets_removed_and_wizard_default_on_pc_and_android():
    """Verify Wizard is default subView with Presets tab removed and new v9.5.0 Wizard UI wired on PC & Android."""
    pc_gs = (ROOT / "frontend/gcode_studio.js").read_text(encoding="utf-8")
    mob_gs = (ROOT / "android/assets/www/gcode_studio_mobile.js").read_text(encoding="utf-8")

    # PC G-code Studio: default wizard, no Presets tab, new features present
    assert 'subView: "wizard"' in pc_gs
    assert '{ id: "presets"' not in pc_gs
    assert "gsWizSyncFromActivePrinter" in pc_gs
    assert "gsWizSaveCustomTemplate" in pc_gs
    assert "gsWizCopyActiveCode" in pc_gs
    assert "gsWizApplyFile" in pc_gs
    assert "gs-wiz-apply-file" in pc_gs
    assert "gs-wiz-mqtt-target" not in pc_gs

    # Android G-code Studio: default wizard, 3 tabs (wizard, melodies, tools), new features present
    assert 'subView: "wizard"' in mob_gs
    assert '{ id: "presets"' not in mob_gs
    assert "repeat(3,minmax(0,1fr))" in mob_gs
    assert "mobGsWizSyncFromActivePrinter" in mob_gs
    assert "mobGsWizSaveCustomTemplate" in mob_gs
    assert "mobGsWizCopyActiveCode" in mob_gs
    assert "mobGsWizApplyFile" in mob_gs
    assert "mob-wiz-apply-file" in mob_gs
    assert "mob-wiz-mqtt-target" not in mob_gs


def test_v950_all_7_wizard_templates_and_auto_eject_conflict_fix():
    """All 7 built-in Wizard templates must pass safety checks, and auto_eject must suppress present_print/showcase."""
    assert len(wiz.WIZARD_TEMPLATES) >= 7
    assert "🫧 TPU / Szpula Zewnętrzna" in wiz.WIZARD_TEMPLATES
    assert "🧪 Nowa Płyta / Pełna Kalibracja" in wiz.WIZARD_TEMPLATES

    for name, tpl_cfg in wiz.WIZARD_TEMPLATES.items():
        res = wiz.build_wizard_gcodes(tpl_cfg)
        assert res["balance_ok"] is True, f"Unbalanced M622/M623 in template {name}"
        assert res["mesh_ok"] is True, f"Missing G29.2 S1 in template {name}"
        assert res["nozzle_heat_ok"] is True, f"Missing working M109 in template {name}"
        assert not __import__("re").search(r"^\s*M190\s+R\d+", res["machine_start_gcode"] + "\n" + res["machine_end_gcode"], flags=__import__("re").M)
        assert "flow_cal_status" in res
        assert isinstance(res["est_waste_saved_g"], (int, float))

    # Conflict fix: auto_eject + present_print + end_showcase_pose must NOT emit duplicate park/showcase before eject
    cfg_eject = wiz.WizardConfig(
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        auto_eject=True,
        present_print=True,
        end_showcase_pose=True,
    )
    res_eject = wiz.build_wizard_gcodes(cfg_eject)
    end_g = res_eject["machine_end_gcode"]
    assert "M17 Y0.3" in end_g
    assert "Photo / Camera Showcase Pose" not in end_g
    assert "Present print" not in end_g
    assert any("Auto-Eject" in w for w in res_eject["safety_warnings"])


def test_v950_xray_rule_11_flow_cal_status():
    """Rule #11 must accurately distinguish disabled, missing-M109 warn, checkbox+retry, and forced Flow Cal."""
    base_layers = (
        "; CHANGE_LAYER\n; Z:0.2\n; LAYER_CHANGE\n; layer num/total_layer_count: 1/1\n"
        "G1 X20 Y20 E2.0 F3000\nM104 S0\nM140 S0\n"
    )

    # 1. Disabled Flow Cal WITH working M109 -> ok
    g_ok = ("G90\nM83\nG28\nG29.2 S1\nM109 S220\n" + base_layers).encode()
    r_ok = gi.inspect_gcode_layers(g_ok, "ok.gcode", printer_profile="a1_mini")
    assert len(r_ok["checks"]) == 11
    c_ok = {c["id"]: c for c in r_ok["checks"]}["flow_cal_status"]
    assert c_ok["status"] == "ok"
    assert r_ok["summary"]["m983_count"] == 0

    # 2. Bambu start with stripped Flow Cal & NO M109 >= 175C -> warn
    g_warn = ("G90\nM83\nG28\nG29.2 S1\nM104 S220\n" + base_layers).encode()
    r_warn = gi.inspect_gcode_layers(g_warn, "warn.gcode", printer_profile="a1_mini")
    c_warn = {c["id"]: c for c in r_warn["checks"]}["flow_cal_status"]
    assert c_warn["status"] == "warn"
    assert r_warn["summary"]["safety_grade"] == "WARN"

    # 3. Checkbox mode with factory retry M622 J0 -> ok + retry detected
    g_cb = (
        "G90\nM83\nG28\nG29.2 S1\n"
        "M622.1 S0\nM622 J1\nM109 S220\nM983 F0.8 A0.3 H0.4\nM984 A0.1 E1 S1\nM623\n"
        "M1002 judge_last_extrude_cali_success\nM622 J0\nM983 F0.8 A0.3 H0.4\nM623\n"
        + base_layers
    ).encode()
    r_cb = gi.inspect_gcode_layers(g_cb, "cb.gcode", printer_profile="a1_mini")
    c_cb = {c["id"]: c for c in r_cb["checks"]}["flow_cal_status"]
    assert c_cb["status"] == "ok"
    assert r_cb["summary"]["m983_count"] == 2
    assert r_cb["summary"]["flow_cal_has_retry"] is True
    assert r_cb["summary"]["flow_cal_forced"] is False

    # 4. Forced mode via set_flag extrude_cali_flag=1 -> info + flow_cal_forced=True
    g_force = (
        "G90\nM83\nG28\nG29.2 S1\n"
        "M1002 set_flag extrude_cali_flag=1\n"
        "M622.1 S0\nM622 J1\nM109 S220\nM983 F0.8 A0.3 H0.4\nM984 A0.1 E1 S1\nM623\n"
        + base_layers
    ).encode()
    r_force = gi.inspect_gcode_layers(g_force, "force.gcode", printer_profile="a1_mini")
    c_force = {c["id"]: c for c in r_force["checks"]}["flow_cal_status"]
    assert c_force["status"] == "info"
    assert r_force["summary"]["flow_cal_forced"] is True


def test_v950_api_templates_crud_apply_file_and_no_silent_ams_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """End-to-end API test for Custom Templates CRUD, Wizard Apply-to-File (.3mf + .gcode), and zero silent AMS override."""
    import asyncio

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db_mod, "DB_PATH", str(tmp_path / "test_v950.db"))
    asyncio.run(db_mod.init_db())

    with TestClient(main_mod.app) as client:
        # 1. Backward-compatible /api/settings accepts legacy keys, and Wizard preview ignores disable_ams_auto_unload
        r_set = client.patch("/api/settings", json={"disable_ams_auto_unload": 1, "blink_led_on_finish": 1})
        assert r_set.status_code == 200

        r_prev = client.post(
            "/api/gcode-studio/wizard/preview",
            json={"config": {"base_printer": "Bambu Lab A1 mini 0.4 nozzle", "ams_unload_end": True}},
        )
        assert r_prev.status_code == 200, r_prev.text
        d_prev = r_prev.json()
        assert d_prev["ok"] is True
        assert d_prev["config"]["ams_unload_end"] is True
        assert "M620 S255" in d_prev["machine_end_gcode"]

        # 2. Custom Wizard Templates CRUD
        r_save = client.post(
            "/api/gcode-studio/wizard/templates",
            json={
                "name": "Mój Nocny PETG",
                "config": {
                    "base_printer": "Bambu Lab A1 mini 0.4 nozzle",
                    "profile_name": "Moj Nocny PETG",
                    "start_sound": False,
                    "end_sound": False,
                    "slow_anneal_cooldown": True,
                },
            },
        )
        assert r_save.status_code == 200, r_save.text
        assert "Mój Nocny PETG" in r_save.json()["templates"]

        r_list = client.get("/api/gcode-studio/wizard/templates")
        assert r_list.status_code == 200
        assert "Mój Nocny PETG" in r_list.json()["templates"]

        r_cat = client.get("/api/gcode-studio/catalog")
        assert r_cat.status_code == 200
        assert "Mój Nocny PETG" in r_cat.json().get("custom_wizard_templates", {})

        # 3. Wizard Apply-to-File on .3mf (dry_run=True and dry_run=False)
        cfg_json = json.dumps(
            {
                "base_printer": "Bambu Lab A1 mini 0.4 nozzle",
                "flow_cal_mode": "skip",
                "end_lamp_blink": True,
            }
        )
        r_dry = client.post(
            "/api/gcode-studio/wizard/apply-file",
            data={"config_json": cfg_json, "dry_run": "true"},
            files={"file": ("benchy.3mf", _make_sample_3mf(), "application/octet-stream")},
        )
        assert r_dry.status_code == 200, r_dry.text
        d_dry = r_dry.json()
        assert d_dry["dry_run"] is True
        assert d_dry["file_kind"] == "3mf"
        assert len(d_dry["diff_lines"]) >= 2
        assert d_dry.get("download_url") is None
        assert d_dry["safety_after"]["grade"] in ("PASS", "WARN")

        r_real = client.post(
            "/api/gcode-studio/wizard/apply-file",
            data={"config_json": cfg_json, "dry_run": "false"},
            files={"file": ("benchy.3mf", _make_sample_3mf(), "application/octet-stream")},
        )
        assert r_real.status_code == 200, r_real.text
        d_real = r_real.json()
        assert d_real["dry_run"] is False
        assert d_real["download_url"]
        r_dl = client.get(d_real["download_url"])
        assert r_dl.status_code == 200
        assert len(r_dl.content) > 100

        # 4. Wizard Apply-to-File on .gcode
        r_gc = client.post(
            "/api/gcode-studio/wizard/apply-file",
            data={"config_json": cfg_json, "dry_run": "false"},
            files={"file": ("part.gcode", _make_sample_gcode(), "text/plain")},
        )
        assert r_gc.status_code == 200, r_gc.text
        d_gc = r_gc.json()
        assert d_gc["file_kind"] == "gcode"
        assert d_gc["download_url"]
        assert d_gc["safety_after"]["grade"] in ("PASS", "WARN")

        # 5. Delete custom template
        r_del = client.delete("/api/gcode-studio/wizard/templates/M%C3%B3j%20Nocny%20PETG")
        assert r_del.status_code == 200
        assert "Mój Nocny PETG" not in r_del.json()["templates"]
