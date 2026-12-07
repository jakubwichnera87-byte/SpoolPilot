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


def test_notifier_and_backup_ssrf_guards():
    from backend.backup_sync import _is_safe_webdav_url
    from backend.notifier import _is_safe_external_push_url

    # External pushes block loopback, link-local metadata, non-HTTP(S), and non-Discord webhooks
    assert _is_safe_external_push_url("http://127.0.0.1:8090/admin") is False
    assert _is_safe_external_push_url("http://169.254.169.254/latest/meta-data") is False
    assert _is_safe_external_push_url("file:///etc/passwd") is False
    assert _is_safe_external_push_url("https://evil.example.com/hook", discord_only=True) is False
    assert _is_safe_external_push_url("https://discord.com/api/webhooks/123/abc", discord_only=True) is True
    assert _is_safe_external_push_url("https://ntfy.sh/spoolpilot_test_topic") is True

    # WebDAV blocks loopback/metadata/non-HTTP(S)
    assert _is_safe_webdav_url("http://127.0.0.1:8080/dav") is False
    assert _is_safe_webdav_url("http://169.254.169.254/dav") is False
    assert _is_safe_webdav_url("ftp://nas.example.com/dav") is False
    assert _is_safe_webdav_url("https://cloud.example.com/remote.php/dav/files/u") is True


def test_ai_guard_imports_get_printer_spec_from_bambu_hardware():
    src = (ROOT / "backend" / "ai_guard.py").read_text(encoding="utf-8")
    assert "from .db import get_printer_spec" not in src
    assert "from .bambu_hardware import get_printer_spec" in src


def test_spool_finisher_build_no_longer_crashes_on_nozzle_temp_opt(tmp_path: Path, monkeypatch):
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_mod._DB_INITIALIZED = False

    gcode = (
        "; HEADER_BLOCK_START\n"
        "; total layer number: 4\n"
        "; filament used [g] = 40.0\n"
        "; HEADER_BLOCK_END\n"
        "M83\n"
        "; CHANGE_LAYER\n; Z_HEIGHT: 0.2\nG1 Z0.2 F1200\nG1 X50 Y50 E100.0\n"
        "; CHANGE_LAYER\n; Z_HEIGHT: 0.4\nG1 Z0.4 F1200\nG1 X50 Y50 E100.0\n"
        "; CHANGE_LAYER\n; Z_HEIGHT: 0.6\nG1 Z0.6 F1200\nG1 X50 Y50 E100.0\n"
        "; CHANGE_LAYER\n; Z_HEIGHT: 0.8\nG1 Z0.8 F1200\nG1 X50 Y50 E100.0\n"
    )
    raw_3mf = _make_mini_3mf(gcode)

    with TestClient(main_mod.app) as client:
        s1 = client.post(
            "/api/spools",
            json={"brand": "Bambu", "material": "PLA", "color_name": "Red", "rgba": "FF0000FF", "label_weight": 1000, "weight_used": 980},
        ).json()["id"]
        s2 = client.post(
            "/api/spools",
            json={"brand": "Bambu", "material": "PLA", "color_name": "Blue", "rgba": "0000FFFF", "nozzle_temp": 225, "label_weight": 1000, "weight_used": 100},
        ).json()["id"]

        resp = client.post(
            "/api/ams/spool-finisher/build",
            files={"file": ("benchy.gcode.3mf", raw_3mf, "application/octet-stream")},
            data={
                "source_spool_id": str(s1),
                "target_spool_id": str(s2),
                "source_slot_idx": "0",
                "target_slot_idx": "1",
                "safety_margin_g": "6.0",
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["ok"] is True
        assert data["output_filename"].endswith("_SpoolFinisher.gcode.3mf")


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


def test_json_backup_import_blocks_sensitive_settings_and_preserves_usage_logs(tmp_path: Path, monkeypatch):
    import backend.backup_sync as bs_mod
    import backend.db as db_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_mod._DB_INITIALIZED = False
    asyncio.run(db_mod.init_db())

    bundle = {
        "schema_version": 8,
        "settings": {
            "currency": "EUR",
            "backup_local_dir": "/tmp/attacker",
            "discord_webhook_url": "https://evil.example/hook",
            "gemini_api_key": "AIza-injected",
            "mobile_pair_token": "stolen-token",
        },
        "spools": [
            {"id": 10, "brand": "Sunlu", "material": "PLA", "color_name": "Black", "rgba": "000000FF", "label_weight": 1000, "weight_used": 100},
        ],
        "prints": [
            {"id": 50, "title": "Bench", "status": "completed", "filament_grams": 25.0, "created_at": "2026-10-01 10:00:00"},
        ],
        "spool_usage_logs": [
            {"spool_id": 10, "print_id": 50, "print_title": "Bench", "grams_used": 25.0, "cost_pln": 1.5, "status": "completed", "created_at": "2026-10-01 10:00:00"},
        ],
    }
    res = bs_mod._import_json_bundle_sync(json.dumps(bundle).encode("utf-8"), db_mod.get_db_path())
    assert res["ok"] is True

    async def _check():
        conn = await db_mod.get_db()
        try:
            st = await db_mod.get_all_settings(conn)
            assert st.get("currency") == "EUR"
            assert st.get("backup_local_dir", "") != "/tmp/attacker"
            assert st.get("discord_webhook_url", "") != "https://evil.example/hook"
            assert st.get("gemini_api_key", "") != "AIza-injected"
            cur = await conn.execute("SELECT COUNT(*) AS c FROM spool_usage_logs WHERE print_title = 'Bench'")
            assert int((await cur.fetchone())["c"]) == 1
        finally:
            await conn.close()

    asyncio.run(_check())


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


def test_ams_lite_status_online_and_pause_swap_skips_ema_calibration(tmp_path: Path, monkeypatch):
    import backend.db as db_mod
    import backend.main as main_mod

    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(tmp_path))
    db_mod._DB_INITIALIZED = False

    with TestClient(main_mod.app) as client:
        main_mod.hub.state["printer_online"] = True
        main_mod.hub.state["connected"] = True
        st = client.get("/api/ams/lite-status").json()
        assert st["online"] is True

        s_old = client.post(
            "/api/spools",
            json={"brand": "Bambu", "material": "PLA", "color_name": "White", "rgba": "FFFFFFFF", "label_weight": 1000, "weight_used": 950},
        ).json()["id"]
        s_new = client.post(
            "/api/spools",
            json={"brand": "Bambu", "material": "PLA", "color_name": "Black", "rgba": "111111FF", "label_weight": 1000, "weight_used": 50},
        ).json()["id"]
        client.post("/api/slots/assign", json={"ams_id": 0, "slot_id": 0, "spool_id": s_old})
        swap = client.post(
            "/api/printer/pause-spool-swap",
            json={"ams_id": 0, "slot_id": 0, "old_spool_id": s_old, "new_spool_id": s_new, "finish_old_spool": True, "progress_pct": 60},
        )
        assert swap.status_code == 200, swap.text
        assert swap.json()["waste_calibration"] is None


# ---------------------------------------------------------------------------
# 2. AMS Swap, Printer Hub, G-code Analysis, G-code Studio, ThreeMF
# ---------------------------------------------------------------------------


def test_ams_swap_preserves_m83_and_restores_m82_cumulative_e():
    from backend.ams_swap import build_3mf_spool_finisher

    # M83 relative extrusion: must NOT emit M82 when switching early
    gcode_m83 = (
        "; total layer number: 4\n; filament used [g] = 40.0\nM83\n"
        "; CHANGE_LAYER\nG1 Z0.2 F1200\nG1 X10 Y10 E100.0\n"
        "; CHANGE_LAYER\nG1 Z0.4 F1200\nG1 X10 Y10 E100.0\n"
        "; CHANGE_LAYER\nG1 Z0.6 F1200\nG1 X10 Y10 E100.0\n"
        "; CHANGE_LAYER\nG1 Z0.8 F1200\nG1 X10 Y10 E100.0\n"
    )
    out_bytes, _ = build_3mf_spool_finisher(_make_mini_3mf(gcode_m83), "m83.gcode.3mf", target_tool_idx=1, remaining_g=4.0, safety_margin_g=6.0)
    with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zf:
        g_out = zf.read("Metadata/plate_1.gcode").decode("utf-8")
    assert "M82" not in g_out
    assert "M83" in g_out

    # M82 absolute extrusion: must restore exact cumulative E value (not E0!)
    gcode_m82 = (
        "; total layer number: 4\n; filament used [g] = 30.0\nM82\n"
        "; CHANGE_LAYER\nG1 Z0.2 F1200\nG1 X10 Y10 E100.0\n"
        "; CHANGE_LAYER\nG1 Z0.4 F1200\nG1 X10 Y10 E200.0\n"
        "; CHANGE_LAYER\nG1 Z0.6 F1200\nG1 X10 Y10 E300.0\n"
        "; CHANGE_LAYER\nG1 Z0.8 F1200\nG1 X10 Y10 E400.0\n"
    )
    out_bytes2, plan2 = build_3mf_spool_finisher(_make_mini_3mf(gcode_m82), "m82.gcode.3mf", target_tool_idx=1, remaining_g=21.0, safety_margin_g=6.0)
    with zipfile.ZipFile(io.BytesIO(out_bytes2), "r") as zf:
        g_out2 = zf.read("Metadata/plate_1.gcode").decode("utf-8")
    assert plan2["switch_layer"] in (2, 3)
    assert "G92 E200.00000" in g_out2 or "G92 E100.00000" in g_out2
    assert "G92 E0\nM82" not in g_out2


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


def test_pc_streamdeck_and_android_audit_fixes_present():
    app_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    sd_core = (ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "bin" / "core.js").read_text(encoding="utf-8")
    mob_html = (ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    mob_gs = (ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")
    svc_java = (ROOT / "android" / "src" / "app" / "bambuspool" / "PrintProgressService.java").read_text(encoding="utf-8")

    # PC Frontend
    assert 'state._studioSub === "queue" || state._studioSub === "gcode"' in app_js
    assert "state.dashboard?.printer?.progress_pct ?? state.dashboard?.printer?.progress" in app_js
    assert 'safeUrl(webUrl)' in app_js and '"noopener,noreferrer"' in app_js
    assert '.camera-panel' not in app_js
    assert '#waste-calibration-status-box' not in app_js
    assert '#lbl-waste-cal-status' in app_js
    assert "--topbar-h:" in css
    assert "top: var(--topbar-h);" in css
    assert "top: calc(var(--topbar-h) + 14px);" in css

    # Stream Deck
    assert "this._pollLoopStarted = false;" in sd_core
    assert "clearTimeout(this.pollTimer);" in sd_core
    assert "clearInterval(this.pollTimer);" not in sd_core

    # Android WebView & Java
    assert '"/api/models/import-url"' not in mob_html
    assert '"/api/library/import-url"' in mob_html
    assert "stopMqtt: () => {}," in mob_html
    assert "shareText:" in mob_html
    assert "live?.pct ?? live?.progress" in mob_html
    assert 'onmousedown="event.preventDefault()" onclick="executeMobFeatureJump' in mob_html
    assert 'raw_json: parsed' in mob_gs
    assert 'lastActiveConnMode === "lte") return ""' not in mob_gs
    assert "stopSelf(startId);" in svc_java
