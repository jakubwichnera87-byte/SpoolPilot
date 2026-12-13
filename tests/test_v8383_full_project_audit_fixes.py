"""Comprehensive regression tests for the v8.3.83 full-project audit fixes across
backend core/security, ams_swap, printer_hub, gcode_analysis, gcode_studio,
backup_sync, notifier, ai_guard, PC frontend, Stream Deck plugin, and Android.
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def _make_mini_3mf(gcode: str, plate_idx: int = 1, extra_files: dict[str, str] | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"Metadata/plate_{plate_idx}.gcode", gcode)
        zf.writestr(
            "Metadata/slice_info.config",
            f"""<?xml version="1.0" encoding="UTF-8"?>
<config>
  <plate>
    <metadata key="index" value="{plate_idx}"/>
    <filament id="1" type="PLA" color="#FF0000" used_m="10.0" used_g="30.0"/>
  </plate>
</config>""",
        )
        for k, v in (extra_files or {}).items():
            zf.writestr(k, v)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. Backend Core, Security & SSRF
# ---------------------------------------------------------------------------








def test_updater_downloads_and_settings_auth_guards(tmp_path: Path, monkeypatch):
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_mod._DB_INITIALIZED = False

    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir(parents=True, exist_ok=True)
    (dl_dir / "secret.db").write_bytes(b"secret")
    (dl_dir / "SpoolPilot_test.apk").write_bytes(b"PK\x03\x04fakeapk")

    with TestClient(main_mod.app) as client:
        # Disallowed extension blocked
        r_bad = client.get("/api/updater/downloads/secret.db")
        assert r_bad.status_code == 400
        # Allowed extension works
        r_ok = client.get("/api/updater/downloads/SpoolPilot_test.apk")
        assert r_ok.status_code == 200

        # Unpaired LAN client rejected from modifying sensitive settings
        monkeypatch.setattr(main_mod, "_is_local_request", lambda _req: False)
        r_lan = client.patch("/api/settings", json={"backup_local_dir": "/tmp/evil"})
        assert r_lan.status_code == 403
        # Non-sensitive UI preference still allowed
        r_lang = client.patch("/api/settings", json={"language": "pl"})
        assert r_lang.status_code == 200




def test_analytics_includes_archived_spools(tmp_path: Path, monkeypatch):
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_mod._DB_INITIALIZED = False

    with TestClient(main_mod.app) as client:
        sid = client.post(
            "/api/spools",
            json={"brand": "Prusament", "material": "PETG", "color_name": "Orange", "rgba": "FF6600FF", "label_weight": 1000, "weight_used": 950},
        ).json()["id"]
        assert client.post(f"/api/spools/{sid}/finish").status_code == 200
        an = client.get("/api/analytics").json()
        assert isinstance(an, dict)
        # Archived spool should still appear in material/brand breakdown
        serialized = json.dumps(an)
        assert "Prusament" in serialized or "PETG" in serialized




# ---------------------------------------------------------------------------
# 2. AMS Swap, Printer Hub, G-code Analysis, G-code Studio, ThreeMF
# ---------------------------------------------------------------------------




def test_printer_hub_h2d_bounds_extrusion_cali_and_swap_state_keys():
    from backend.printer_hub import AMS_HT_BASE_ID, EXTERNAL_AMS_ID, EXTERNAL_AMS_ID_2, PrinterHub

    hub = PrinterHub()
    hub.state["model"] = "H2D"
    assert hub._bed_xy_bounds() == (15.0, 305.0, 325.0)
    hub.state["model"] = "P1S"
    assert hub._bed_xy_bounds() == (15.0, 241.0, 250.0)
    hub.state["model"] = "A1"
    assert hub._bed_xy_bounds() == (15.0, 241.0, 256.0)
    hub.state["model"] = "A1 Mini"
    assert hub._bed_xy_bounds() == (15.0, 165.0, 180.0)

    # record_mid_print_spool_swap reads current_layer & progress_pct
    hub.state["current_layer"] = 47
    hub.state["progress_pct"] = 63
    rec = hub.record_mid_print_spool_swap(0, 0, old_spool_id=1, new_spool_id=2)
    assert rec["layer"] == 47
    assert rec["progress_pct"] == 63.0

    # send_extrusion_cali_set maps External 1 -> 254, External 2 -> 253, AMS HT -> aid
    sent: list[dict[str, Any]] = []
    hub.state["driver_type"] = "bambu"
    hub._publish_command = lambda p: (sent.append(p) or True)  # type: ignore[method-assign]
    asyncio.run(hub.send_extrusion_cali_set(EXTERNAL_AMS_ID, 0, 0.02))
    asyncio.run(hub.send_extrusion_cali_set(EXTERNAL_AMS_ID_2, 0, 0.02))
    asyncio.run(hub.send_extrusion_cali_set(AMS_HT_BASE_ID, 0, 0.02))
    cali_trays = [m["print"]["tray_id"] for m in sent if m.get("print", {}).get("command") == "extrusion_cali_set"]
    assert cali_trays == [254, 253, AMS_HT_BASE_ID]


def test_gcode_analysis_ignores_end_gcode_and_relative_z_lifts(tmp_path: Path):
    from backend.gcode_analysis import analyze_gcode_in_3mf

    gcode = (
        "; CHANGE_LAYER\n"
        "G90\nG1 Z25.0 F1200\nG1 X50 Y50 E10.0\n"
        "G91\nG1 Z100.0 F1200\nG90\n"
        "; MACHINE_END_GCODE_START\n"
        "G1 Z180.0 F1200\n"
    )
    p = tmp_path / "ztest.gcode.3mf"
    p.write_bytes(_make_mini_3mf(gcode))
    ga = analyze_gcode_in_3mf(p)
    assert ga is not None
    assert ga.max_z_mm == pytest.approx(25.0, abs=0.1)


def test_raw_gcode_auto_eject_enforces_pei_pla_and_back_y_clearance(tmp_path: Path):
    from backend.gcode_studio.engine import apply_presets_to_gcode

    # PETG blocked even when short
    petg_src = tmp_path / "petg.gcode"
    petg_dst = tmp_path / "petg_out.gcode"
    petg_src.write_text(
        "; printer_model = Bambu Lab A1 mini\n"
        "; max_z_height: 30.0\n"
        "; curr_bed_type = Textured PEI Plate\n"
        "; filament_type = PETG\n"
        "; CHANGE_LAYER\nG1 X80 Y80 Z30.0 E10.0\n"
        "; MACHINE_END_GCODE_START\nM140 S0\nM18\n",
        encoding="utf-8",
    )
    apply_presets_to_gcode(petg_src, petg_dst, ["auto_eject_cool"])
    assert "Auto-Eject" not in petg_dst.read_text(encoding="utf-8")

    # Model extending to Y=160 (>135mm back_safe_y on A1 Mini) blocked
    back_src = tmp_path / "back.gcode"
    back_dst = tmp_path / "back_out.gcode"
    back_src.write_text(
        "; printer_model = Bambu Lab A1 mini\n"
        "; max_z_height: 30.0\n"
        "; curr_bed_type = Textured PEI Plate\n"
        "; filament_type = PLA\n"
        "; CHANGE_LAYER\nG1 X80 Y160 Z30.0 E10.0\n"
        "; MACHINE_END_GCODE_START\nM140 S0\nM18\n",
        encoding="utf-8",
    )
    apply_presets_to_gcode(back_src, back_dst, ["auto_eject_cool"])
    assert "Auto-Eject" not in back_dst.read_text(encoding="utf-8")

    # Safe PLA + Textured PEI + max_z=30 + max_y=110 <= 135 -> allowed!
    ok_src = tmp_path / "ok.gcode"
    ok_dst = tmp_path / "ok_out.gcode"
    ok_src.write_text(
        "; printer_model = Bambu Lab A1 mini\n"
        "; max_z_height: 30.0\n"
        "; curr_bed_type = Textured PEI Plate\n"
        "; filament_type = PLA\n"
        "; CHANGE_LAYER\nG1 X80 Y110 Z30.0 E10.0\n"
        "; MACHINE_END_GCODE_START\nM140 S0\nM18\n",
        encoding="utf-8",
    )
    apply_presets_to_gcode(ok_src, ok_dst, ["auto_eject_cool"])
    assert "Auto-Eject" in ok_dst.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 3. PC Frontend, Stream Deck & Android Static Regression Checks
# ---------------------------------------------------------------------------


