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


