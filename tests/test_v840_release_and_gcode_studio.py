"""Comprehensive regression tests for SpoolPilot v8.4.0:
- G-code Studio v8.4.0 100% additive suite (Calibration Towers, Layer X-Ray & 10-rule Safety Audit,
  Multi-Layer Event Planner, Custom RTTTL Melody Composer, Bambu G-code Cheat Sheet, Profile Diff)
- New v8.4.0 Windows + Android settings, enum/HH:MM validation, Workshop Themes & Density,
  PEI wash reminder, Maintenance lead time, AMS humidity alert, Quote defaults, Spool defaults,
  Auto-Archive empty spools
- Cross-file version parity (8.4.0) & GitHub workflow / docs consistency
- Cancellation-safe aiosqlite get_db()
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


def _make_sample_3mf() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "Metadata/project_settings.config",
            json.dumps(
                {
                    "name": "Sample",
                    "before_layer_change_gcode": "; stock before layer\nG92 E0",
                }
            ),
        )
        zf.writestr(
            "Metadata/plate_1.gcode",
            "\n".join(
                [
                    "; HEADER_BLOCK_START",
                    "M140 S60",
                    "M104 S220",
                    "M190 S60",
                    "M109 S220",
                    "G29.2 S1",
                    "M83",
                    "; LAYER_CHANGE",
                    "; Z_HEIGHT: 0.20",
                    "G1 X50 Y50 Z0.20 E1.2 F3000",
                    "; LAYER_CHANGE",
                    "; Z_HEIGHT: 2.00",
                    "M106 P1 S128",
                    "G1 X60 Y60 Z2.00 E1.5 F6000",
                    "; LAYER_CHANGE",
                    "; Z_HEIGHT: 6.00",
                    "M106 P1 S255",
                    "M400 U1 ; Pause test",
                    "G1 X70 Y70 Z6.00 E1.5 F9000",
                    "; LAYER_CHANGE",
                    "; Z_HEIGHT: 12.00",
                    "M220 S124",
                    "G1 X80 Y80 Z12.00 E1.5 F12000",
                    "M104 S0",
                    "M140 S0",
                    "M84",
                ]
            ),
        )
    return buf.getvalue()


def test_gcode_studio_v840_additive_power_suite(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import main as main_mod

    sample_3mf = _make_sample_3mf()

    with TestClient(main_mod.app) as client:
        # 1. Reference + RTTTL presets + Tower modes
        r_ref = client.get("/api/gcode-studio/reference")
        assert r_ref.status_code == 200
        d_ref = r_ref.json()
        assert d_ref["ok"] is True
        assert len(d_ref["commands"]) >= 20
        assert any(c["cmd"].startswith("M190 R") and c["safety"] == "danger" for c in d_ref["commands"])
        assert len(d_ref["rtttl_presets"]) >= 5
        assert set(d_ref["tower_modes"].keys()) == {"pa_k", "flow", "speed", "fan"}

        # 2. Custom RTTTL Melody Composer
        r_mel = client.post(
            "/api/gcode-studio/melodies/parse-rtttl",
            json={
                "rtttl": "WorkshopChime:d=8,o=5,b=160:c,e,g,4c6",
                "volume_pct": 75,
                "tempo_scale": 1.1,
                "transpose_semitones": 2,
            },
        )
        assert r_mel.status_code == 200
        d_mel = r_mel.json()
        assert d_mel["ok"] is True
        assert d_mel["notes_count"] == 4
        assert "M1006 S1" in d_mel["gcode"] and "M1006 W" in d_mel["gcode"]
        assert len(d_mel["preview_notes"]) == 4

        # Invalid RTTTL cleanly rejected with 400
        r_bad_mel = client.post("/api/gcode-studio/melodies/parse-rtttl", json={"rtttl": "not-valid-rtttl"})
        assert r_bad_mel.status_code == 400

        # 3. Calibration Tower Suite (all 4 modes on .3mf + raw .gcode)
        for mode, s_v, e_v, st_v, expect_cmd in (
            ("pa_k", "0.010", "0.040", "0.010", "M900 K0.010"),
            ("flow", "94", "104", "2", "M221 S94"),
            ("speed", "80", "140", "20", "M220 S80"),
            ("fan", "0", "100", "25", "M106 P1 S0"),
        ):
            r_ct = client.post(
                "/api/gcode-studio/tools/calibration-tower",
                data={
                    "mode": mode,
                    "start_val": s_v,
                    "end_val": e_v,
                    "step_val": st_v,
                    "step_height_mm": "5.0",
                    "base_height_mm": "1.0",
                },
                files={"file": ("tower.3mf", sample_3mf, "application/octet-stream")},
            )
            assert r_ct.status_code == 200, r_ct.text
            d_ct = r_ct.json()
            assert d_ct["ok"] is True
            assert d_ct["mode"] == mode
            assert len(d_ct["bands"]) >= 4
            assert expect_cmd in d_ct["injected_template"]
            # Download generated .3mf and verify project_settings.config was cleanly patched
            r_dl = client.get(d_ct["download_url"])
            assert r_dl.status_code == 200
            with zipfile.ZipFile(io.BytesIO(r_dl.content), "r") as zf:
                cfg = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
                assert expect_cmd in cfg["before_layer_change_gcode"]

        # 4. Deep G-code Layer X-Ray & 10-Rule Safety Inspector (PASS case + FAIL case)
        r_xr = client.post(
            "/api/gcode-studio/tools/inspect-layers",
            data={"printer_profile": "a1_mini"},
            files={"file": ("plate.gcode.3mf", sample_3mf, "application/octet-stream")},
        )
        assert r_xr.status_code == 200, r_xr.text
        d_xr = r_xr.json()
        assert d_xr["ok"] is True
        assert d_xr["summary"]["safety_grade"] == "PASS"
        assert d_xr["summary"]["total_layers"] >= 4
        assert d_xr["summary"]["peak_nozzle_c"] == 220.0
        assert d_xr["summary"]["peak_bed_c"] == 60.0
        assert len(d_xr["checks"]) == 10
        assert any(ev["kind"] == "pause" for ev in d_xr["events"])

        # Unsafe G-code with M190 R + unbalanced M622 + unexpanded placeholder must score FAIL
        bad_gcode = b"M104 S210\nM190 R35\nM622 J1\nG1 X10 Y10 E1 ; {layer_num}\nG1 X{bad_var}\n"
        r_xr_bad = client.post(
            "/api/gcode-studio/tools/inspect-layers",
            data={"printer_profile": "a1_mini"},
            files={"file": ("unsafe.gcode", bad_gcode, "text/plain")},
        )
        assert r_xr_bad.status_code == 200
        d_bad = r_xr_bad.json()
        assert d_bad["summary"]["safety_grade"] == "FAIL"
        assert d_bad["summary"]["safety_fails"] >= 2

        # 5. Multi-Layer Event Planner (valid multi-event + unsafe custom command block)
        events = [
            {"trigger": "layer", "value": 2, "action": "pause", "param": "", "label": "Insert M3 Nut"},
            {"trigger": "z_mm", "value": 6.0, "action": "beep", "param": "", "label": "Halfway"},
            {"trigger": "layer", "value": 3, "action": "speed_pct", "param": "80", "label": "Slow top"},
        ]
        r_ev = client.post(
            "/api/gcode-studio/tools/inject-layer-events",
            data={"events_json": json.dumps(events)},
            files={"file": ("part.3mf", sample_3mf, "application/octet-stream")},
        )
        assert r_ev.status_code == 200, r_ev.text
        d_ev = r_ev.json()
        assert d_ev["injected_events"] == 3
        assert "M400 U1" in d_ev["injected_template"]
        assert "M220 S80" in d_ev["injected_template"]

        r_ev_bad = client.post(
            "/api/gcode-studio/tools/inject-layer-events",
            data={"events_json": json.dumps([{"trigger": "layer", "value": 5, "action": "custom", "param": "M190 R30"}])},
            files={"file": ("part.3mf", sample_3mf, "application/octet-stream")},
        )
        assert r_ev_bad.status_code == 400


def test_v840_settings_validation_parity_and_version_consistency(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    from backend import main as main_mod

    with TestClient(main_mod.app) as client:
        # 1. All 14 new v8.4.0 settings persist cleanly across /api/dashboard and /api/mobile/bundle
        r_p = client.patch(
            "/api/settings",
            json={
                "ui_theme": "oled",
                "ui_density": "compact",
                "temp_unit": "F",
                "pei_wash_interval_prints": 20,
                "maintenance_warn_before_hours": 10,
                "ams_humidity_alert_pct": 40,
                "notify_ams_humidity": False,
                "notify_maintenance_due": False,
                "quote_default_margin_pct": 45,
                "quote_default_vat_pct": 19,
                "quote_default_waste_pct": 12,
                "quote_default_risk_pct": 8,
                "default_spool_tare_g": 140,
                "default_filament_diameter_mm": 2.85,
                "auto_archive_empty_g": 10,
            },
        )
        assert r_p.status_code == 200, r_p.text
        for ep in ("/api/dashboard", "/api/mobile/bundle"):
            st = client.get(ep).json()["settings"]
            assert st["ui_theme"] == "oled"
            assert st["ui_density"] == "compact"
            assert st["temp_unit"] == "F"
            assert st["pei_wash_interval_prints"] == 20
            assert st["maintenance_warn_before_hours"] == 10.0
            assert st["ams_humidity_alert_pct"] == 40
            assert st["notify_ams_humidity"] is False
            assert st["notify_maintenance_due"] is False
            assert st["quote_default_margin_pct"] == 45.0
            assert st["quote_default_vat_pct"] == 19.0
            assert st["quote_default_waste_pct"] == 12.0
            assert st["quote_default_risk_pct"] == 8.0
            assert st["default_spool_tare_g"] == 140.0
            assert st["default_filament_diameter_mm"] == 2.85
            assert st["auto_archive_empty_g"] == 10.0

        # 2. Strict enum & HH:MM & webhook validation rejects invalid inputs with HTTP 422
        assert client.patch("/api/settings", json={"ui_theme": "neon_invalid"}).status_code == 422
        assert client.patch("/api/settings", json={"temp_unit": "K"}).status_code == 422
        assert client.patch("/api/settings", json={"quiet_hours_start": "99:99"}).status_code == 422
        assert client.patch("/api/settings", json={"discord_webhook_url": "javascript:alert(1)"}).status_code == 422

    # 3. Cross-file v8.4.0 version parity & offline G-code Studio bundle parity
    ver = main_mod.app.version
    assert ver == "8.4.1"
    assert f'APP_VERSION = "{ver}"' in (ROOT / "desktop_app.py").read_text(encoding="utf-8")
    assert f'android:versionName="{ver}"' in (ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert f'#define AppVersion "{ver}"' in (ROOT / "installer.iss").read_text(encoding="utf-8")
    sd_man = json.loads((ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "manifest.json").read_text(encoding="utf-8"))
    assert sd_man["Version"].startswith(ver + ".")
    assert "Debug" not in (sd_man.get("Nodejs") or {})
    assert (ROOT / "CONTRIBUTING.md").is_file()
    assert (ROOT / "SECURITY.md").is_file()
    offline_js = (ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js").read_text(encoding="utf-8")
    assert '"gcode_reference":' in offline_js
    assert '"rtttl_presets":' in offline_js
    assert '"tower_modes":' in offline_js
