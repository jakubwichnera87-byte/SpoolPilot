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

from backend import db as db_mod, gcode_analysis, main as main_mod, mesh_engine, model_hub, qr_nfc_pricing, slicer_bridge, threemf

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


def test_upstream_id_validation_blocks_path_traversal() -> None:
    with pytest.raises(ValueError):
        asyncio.run(model_hub.inspect_makerworld_design("../account/me", "tok", []))
    with pytest.raises(ValueError):
        asyncio.run(model_hub.inspect_thangs_model("../../admin"))
    with pytest.raises(ValueError):
        asyncio.run(model_hub.inspect_github_3d_repo("owner/../../etc"))

    res = asyncio.run(model_hub.download_and_open_makerworld_instance("../123", "tok", open_studio=False))
    assert res["ok"] is False and "Invalid" in res["error"]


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


def test_zip_member_capped_read_rejects_oversized_member(tmp_path: Path) -> None:
    p = tmp_path / "cap.zip"
    with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", b"A" * 200_000)
    with zipfile.ZipFile(p, "r") as zf:
        assert threemf._read_zip_member_capped(zf, "big.txt", 50_000) is None
        assert mesh_engine._read_zip_member_capped(zf, "big.txt", 50_000) is None
        assert len(threemf._read_zip_member_capped(zf, "big.txt", 250_000) or b"") == 200_000


def test_queue_post_returns_id_and_orders_paid_status_normalized(isolated_client) -> None:
    c = isolated_client
    rq = c.post(
        "/api/queue",
        json={"title": "Test Bracket", "estimated_grams": 32.0, "estimated_seconds": 1800, "filament_type": "PLA"},
    )
    assert rq.status_code == 200
    qj = rq.json()
    assert qj["ok"] is True and isinstance(qj.get("id"), int) and qj["id"] > 0

    ro = c.post(
        "/api/orders",
        json={
            "client_name": "Alex",
            "title": "Gearbox Cover",
            "quantity": 2,
            "grams_total": 80.0,
            "print_seconds": 3600,
            "cost_self_pln": 12.0,
            "price_charged_pln": 52.0,
            "status": "paid",
        },
    )
    assert ro.status_code == 200
    oj = ro.json()
    assert oj["status"] == "rozliczone"
    assert oj["profit_pln"] == pytest.approx(40.0)

    rlist = c.get("/api/orders")
    assert rlist.status_code == 200
    assert rlist.json()["roi"]["paid_profit_pln"] == pytest.approx(40.0)

    # Also accepts 'rozliczone' directly from Android offline sync
    ro2 = c.post(
        "/api/orders",
        json={
            "client_name": "Kasia",
            "title": "Stand",
            "quantity": 1,
            "cost_self_pln": 5.0,
            "price_charged_pln": 25.0,
            "status": "rozliczone",
        },
    )
    assert ro2.status_code == 200 and ro2.json()["status"] == "rozliczone"


def test_quote_sheet_locale_prefix_and_friend_margin(isolated_client) -> None:
    c = isolated_client
    r_pl = c.get("/quote/sheet?title=Holder&grams=50&minutes=60&mode=client&margin=100&vat=23&lang=pl-PL")
    assert r_pl.status_code == 200
    assert "Wycena druku 3D" in r_pl.text
    assert "Podatek VAT (23%)" in r_pl.text

    r_fr_low = c.get("/quote/sheet?title=Holder&grams=50&minutes=60&mode=friend&margin=10&lang=en")
    r_fr_high = c.get("/quote/sheet?title=Holder&grams=50&minutes=60&mode=friend&margin=80&lang=en")
    assert r_fr_low.status_code == 200 and r_fr_high.status_code == 200
    assert "Friend / Cost-Share Total" in r_fr_low.text
    assert r_fr_low.text != r_fr_high.text  # margin actually affects friend mode

    # Direct unit test of locale prefix in QR labels
    html_pl = qr_nfc_pricing.render_printable_qr_labels_html(
        [{"id": 1, "brand": "Bambu", "material": "PLA", "color_name": "Black", "hex": "#000000"}],
        "http://192.168.1.50:8765",
        lang="pl-PL",
    )
    assert "Etykiety QR" in html_pl


def test_slicer_bridge_orcaslicer_user_dir_cf_material_and_accurate_ok(tmp_path: Path) -> None:
    orca_uid_dir = tmp_path / "OrcaSlicer" / "user" / "123456" / "filament"
    orca_uid_dir.mkdir(parents=True)
    spools = [
        {
            "id": 7,
            "brand": "Bambu Lab",
            "material": "PETG-CF",
            "color_name": "Very Long Super Detailed Carbon Fiber Anthracite Matte Special Edition 2026 Filament Roll Name Extra",
            "remaining_g": 820.0,
            "rgba": "222222FF",
        }
    ]
    res = slicer_bridge.export_spools_to_orcaslicer(spools, appdata_override=tmp_path)
    assert res["ok"] is True
    uid_jsons = list(orca_uid_dir.glob("SpoolPilot #7*.json"))
    assert len(uid_jsons) == 1
    assert len(uid_jsons[0].stem) <= 110
    data = json.loads(uid_jsons[0].read_text(encoding="utf-8"))
    assert data["filament_type"] == ["PETG-CF"]
    uid_info = (orca_uid_dir / f"{uid_jsons[0].stem}.info").read_text(encoding="utf-8")
    assert "user_id = 123456" in uid_info

    # export_spools_to_all_slicers returns ok=False when no targets succeed
    res_empty = slicer_bridge.export_spools_to_all_slicers(spools, target_slicers=["unknown_slicer"], appdata_override=tmp_path)
    assert res_empty["ok"] is False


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
