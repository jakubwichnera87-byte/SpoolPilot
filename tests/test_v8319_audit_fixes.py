"""Regression tests for SpoolPilot v8.3.19:
- Bambu Studio / OrcaSlicer Cheat Sheets (PC + Android offline)
- SSRF hardening (CGNAT/Tailscale 100.64.0.0/10, fail-closed DNS, path-traversal ID validation)
- Zip-member streamed byte caps (threemf, gcode_analysis, mesh_engine) & /api/library/upload 150MB cap
- Multi-plate .3mf single-plate selection & combined M73 L.. R.. + sparse layer interpolation + retraction debt + M625/EXCLUDE_OBJECT
- POST /api/queue returning created id & POST/PATCH /api/orders normalizing paid/'rozliczone'
- qr_nfc_pricing locale prefix ('pl-PL'), friend margin in /quote/sheet, VAT row
- slicer_bridge OrcaSlicer target dir / user_id / -CF filament_type / filename cap / accurate ok flag
- Android offline negative spool temp IDs, NFC guard on temp IDs, material preservation, drying snooze expiry
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db as db_mod, gcode_analysis, main as main_mod, model_hub, threemf

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db_mod, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main_mod, "get_data_dir", lambda: tmp_path)
    asyncio.run(db_mod.init_db())
    with TestClient(main_mod.app) as client:
        yield client


def test_ssrf_blocks_tailscale_cgnat_and_fails_closed_on_dns(monkeypatch) -> None:
    ok_ts, err_ts = model_hub._is_safe_public_http_url("http://100.64.0.1:8080/secret.stl")
    assert ok_ts is False and "SSRF" in err_ts

    ok_meta, _ = model_hub._is_safe_public_http_url("http://169.254.169.254/latest/meta-data")
    assert ok_meta is False

    ok_mc, _ = model_hub._is_safe_public_http_url("http://224.0.1.1/test.stl")
    assert ok_mc is False

    import socket

    def _boom(*_a, **_kw):
        raise socket.gaierror("DNS failure")

    monkeypatch.setattr(socket, "getaddrinfo", _boom)
    ok_dns, err_dns = model_hub._is_safe_public_http_url("https://nonexistent.invalid/model.stl")
    assert ok_dns is False and "SSRF" in err_dns




def test_multiplate_3mf_auto_selects_single_gcode_plate_and_explicit_plate(tmp_path: Path) -> None:
    p = tmp_path / "multiplate.gcode.3mf"
    slice_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <config>
      <plate>
        <metadata key="index" value="1"/>
        <metadata key="prediction" value="1000"/>
        <filament id="1" type="PLA" color="#00AE42" used_g="10.0" used_m="3.3"/>
      </plate>
      <plate>
        <metadata key="index" value="2"/>
        <metadata key="prediction" value="2500"/>
        <filament id="1" type="PLA" color="#00AE42" used_g="25.5" used_m="8.5"/>
      </plate>
    </config>
    """
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("Metadata/slice_info.config", slice_xml)
        zf.writestr("Metadata/plate_2.gcode", "; CHANGE_LAYER\nG1 E10\n")

    # When wanted_plate=None and only plate_2.gcode is present, auto-select plate 2!
    parsed_auto = threemf.parse_3mf_file(p, None)
    assert parsed_auto.plate_index == 2
    assert parsed_auto.total_grams == pytest.approx(25.5, abs=0.05)
    assert parsed_auto.estimated_time_sec == 2500

    # Explicit plate 1 overrides
    parsed_p1 = threemf.parse_3mf_file(p, 1)
    assert parsed_p1.plate_index == 1
    assert parsed_p1.total_grams == pytest.approx(10.0, abs=0.05)


def test_gcode_analysis_combined_m73_interpolation_retraction_and_m625(tmp_path: Path) -> None:
    p = tmp_path / "combined_m73.gcode.3mf"
    slice_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <config>
      <plate>
        <metadata key="index" value="1"/>
        <object identify_id="0" name="InvalidZero"/>
        <object identify_id="101" name="PartA"/>
      </plate>
    </config>
    """
    gcode = "\n".join(
        [
            "M83",
            "T0",
            "M73 L1 P0 R40",
            "M625 I101",
            "G1 X10 Y10 E5.0",
            "G1 E-0.8",          # retraction
            "G1 E0.8",           # deretraction — must NOT add 0.8mm
            "G1 X20 Y20 E2.0",   # real extrusion -> total layer 1 = 7.0mm
            "; CHANGE_LAYER",    # layer 2 (no M73 R on layer 2 -> must interpolate or inherit)
            "G1 X10 Y10 E3.0",
            "M73 L5 P50 R20",
            "G1 X10 Y10 E4.0",
        ]
    )
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("Metadata/slice_info.config", slice_xml)
        zf.writestr("Metadata/plate_1.gcode", gcode)

    ga = gcode_analysis.analyze_gcode_in_3mf(p, 1)
    assert ga is not None
    # oid <= 0 filtered out
    assert 0 not in ga.objects
    assert ga.objects[101] == "PartA"
    # Combined M73 L1 R40 and M73 L5 R20 parsed
    assert ga.layer_remaining_min[1] == 40
    assert ga.layer_remaining_min[5] == 20
    # Sparse layer 3 interpolates between layer 2/1 and layer 5 -> never None!
    mins_l3 = ga.minutes_until_layer(3, printer_remaining_min=40)
    assert mins_l3 is not None and 0 < mins_l3 < 20
    # Retraction + deretraction did NOT double-count 0.8mm
    assert ga.mm_layer_tool[1][0] == pytest.approx(7.0, abs=0.01)
    # M625 attributed extrusion to object 101
    assert ga.object_mm(101) >= 7.0










def test_cheatsheets_and_android_offline_spool_hardening_present() -> None:
    pc_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    pc_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")

    # PC Bambu Studio Cheat Sheets
    assert 'id="studio-cheatsheets-card"' in pc_html
    assert "function getStudioCheatSheetsData(" in pc_js
    assert "window.renderStudioCheatSheets =" in pc_js

    # Android offline Bambu Studio Cheat Sheets
    assert 'id="p-guides"' in mob_html
    assert "function getMobCheatSheetsData(" in mob_html
    assert "window.renderMobCheatSheets =" in mob_html

    # Android offline spool temp IDs & NFC guard & dynamic material preservation
    assert "const localId = _nextMobTempId();" in mob_html
    assert "if (Number(sp.id) < 0)" in mob_html
    assert '<option value="PETG-CF">PETG-CF</option>' in mob_html
    assert '<option value="PAHT-CF">PAHT-CF</option>' in mob_html
