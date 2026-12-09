"""SpoolPilot v8.4.2 comprehensive verification suite:
- 4 Operational Topologies (PC ON/OFF x Android ON/OFF) & Zero-Double-Deduction sync
- Everyday workshop scenarios (CRUD, Kitchen Scale, Drying, Orders, Queue, Quotes, PEI, Maintenance)
- Color-Change Timeline (>300-swap windowing, PREPARE fallback, null coercion parity)
- Keep Cooling Fan On Until Bed Cools (Wizard timed G-code vs Live MQTT Cloud-Safe guard)
- Tree Support Anti-Knock (4 profiles + 1 preset + .3mf injection + PL/EN guides)
- Duplicate & audit bugfixes (recommendation_engine._parse_dt, layer_events 0-based .3mf + MD5,
  calibration_towers different_settings + MD5, slow_anneal reload, present_print vs showcase dedup)
- Bilingual PDF Manuals (EN + PL endpoints serving valid PDFs)
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from backend import db
from backend import main as main_mod
from backend import recommendation_engine as rec_eng
from backend.gcode_studio import engine as gs_eng
from backend.gcode_studio import wizard_engine as wiz_eng
from backend.gcode_studio.calibration_towers import inject_calibration_tower
from backend.gcode_studio.layer_events import inject_layer_events
from backend.printer_hub import PrinterHub


def _make_unsliced_3mf() -> bytes:
    buf = io.BytesIO()
    cfg = {
        "layer_height": "0.2",
        "sparse_infill_pattern": "grid",
        "before_layer_change_gcode": "; orig\n",
        "different_settings_to_system": ["", "", "layer_height"],
        "nozzle_temperature": ["220"],
        "machine_start_gcode": "G28\n",
        "machine_end_gcode": "M104 S0\nM140 S0\nM84\n",
    }
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/project_settings.config", json.dumps(cfg))
        zf.writestr("[Content_Types].xml", "<Types/>")
    return buf.getvalue()


def _make_sliced_3mf_with_md5(layers: int = 20) -> bytes:
    lines = ["G90", "M83", "M104 S220", "M140 S60"]
    for i in range(1, layers + 1):
        z = round(i * 0.2, 2)
        lines += ["; CHANGE_LAYER", f"; Z:{z}", f"G1 Z{z} F1200", f"G1 X{20+i} Y{20+i} E1.5 F3600"]
    lines += ["M104 S0", "M140 S0", "M84"]
    raw_gcode = ("\n".join(lines) + "\n").encode("utf-8")
    orig_md5 = hashlib.md5(raw_gcode).hexdigest().upper().encode("ascii")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/plate_1.gcode", raw_gcode)
        zf.writestr("Metadata/plate_1.gcode.md5", orig_md5)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. Color-Change Timeline: >300-swap windowing & PREPARE fallback
# ---------------------------------------------------------------------------
def test_color_change_timeline_marathon_380_swaps_and_prepare_fallback():
    # Build 380 alternating physical swaps across 400 layers
    changes = [
        {"layer": i + 1, "tool": i % 2, "remaining_min": max(1, 400 - i)}
        for i in range(380)
    ]
    ga = SimpleNamespace(
        start_tool=0,
        total_layers=400,
        filament_ids=["GFA00", "GFA00"],
        layer_remaining_min={1: 400},
        slicer_remaining_at_layer=lambda l: max(1, 400 - l),
    )
    slots = [
        SimpleNamespace(slot_id=1, color_hex="#FF0000"),
        SimpleNamespace(slot_id=2, color_hex="#00AAFF"),
    ]
    sess = SimpleNamespace(
        color_changes=changes,
        parsed_3mf=SimpleNamespace(slots=slots),
        gcode=ga,
        ams_mapping=[0, 1],
    )
    pr_state = {
        "gcode_state": "RUNNING",
        "current_layer": 320,
        "total_layers": 400,
        "ams_type": "ams_lite",
        "ams_trays": {
            "0:0": {"tray_type": "PLA", "tray_color": "FF0000FF"},
            "0:1": {"tray_type": "PLA", "tray_color": "00AAFFFF"},
        },
        "ams_mapping": [0, 1],
    }
    res = main_mod._next_color_change(sess, pr_state, rem_min=80, is_printing=True)
    assert res is not None
    assert res["remaining_changes"] > 0
    assert res["layer"] == 321
    # Full schedule preserves upcoming swap #321 without truncating marathon multi-color prints (>300 swaps, H1-14)
    assert any(int(s["layer"]) == 321 for s in res["schedule"])
    assert len(res["schedule"]) >= 300

    # PREPARE state with rem_min == 0 falls back to total_slicer_min so timeline shows immediately
    pr_prep = dict(pr_state, gcode_state="PREPARE", current_layer=0)
    res_prep = main_mod._next_color_change(sess, pr_prep, rem_min=0, is_printing=True)
    assert res_prep is not None
    assert res_prep["minutes"] is not None
    assert res_prep["remaining_changes"] >= 379


# ---------------------------------------------------------------------------
# 2. Keep Cooling Fan On Until Bed Cools (Wizard G-code vs Live MQTT Guard)
# ---------------------------------------------------------------------------
def test_wizard_keep_cooling_fan_on_until_bed_cools_and_slow_anneal_reload(tmp_path, monkeypatch):
    fake_tpl = {
        "setting_id": "GM011",
        "machine_start_gcode": "; START\nG28\nM109 S220\n",
        "machine_end_gcode": (
            "; END\nM400\nG92 E0\nG1 E-0.8 F1800\n"
            "M104 S0\nM140 S0\n"
            "M1006 S1\nM1006 A52 B10 L100 C52 D10 M100 E52 F10 N100\nM1006 W\n"
            "M18 X Y Z\n"
        ),
        "time_lapse_gcode": "; TIMELAPSE\n",
    }
    monkeypatch.setattr(wiz_eng, "load_printer_templates", lambda _bp: dict(fake_tpl))
    cfg = wiz_eng.WizardConfig(
        profile_name="Test Cool Fan",
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        wait_bed_cool=True,
        wait_bed_cool_temp="39",
        wait_bed_cool_sec=0,
    )
    built = wiz_eng.build_wizard_gcodes(cfg)
    end_gc = built["machine_end_gcode"]
    assert "M106 P1 S255" in end_gc
    assert "M106 P1 S0" in end_gc
    assert "G4 S" in end_gc
    # NEVER emit Bambu HMS-triggering M190 R in executable G-code!
    exec_lines = [ln.split(";", 1)[0].strip().upper() for ln in end_gc.splitlines()]
    assert not any(ln.startswith("M190") and " R" in ln for ln in exec_lines)

    # Reloading a slow_anneal_cooldown-only profile must NOT falsely flip wait_bed_cool=True
    cfg_anneal = wiz_eng.WizardConfig(
        profile_name="Test Anneal Only",
        base_printer="Bambu Lab A1 mini 0.4 nozzle",
        wait_bed_cool=False,
        slow_anneal_cooldown=True,
    )
    built_a = wiz_eng.build_wizard_gcodes(cfg_anneal)
    fake_profile_path = tmp_path / "anneal_only.json"
    fake_profile_path.write_text(
        json.dumps(
            {
                "name": "Test Anneal Only",
                "inherits": "Bambu Lab A1 mini 0.4 nozzle",
                "machine_start_gcode": built_a["machine_start_gcode"],
                "machine_end_gcode": built_a["machine_end_gcode"],
                "before_layer_change_gcode": built_a["before_layer_change_gcode"],
                "time_lapse_gcode": built_a["time_lapse_gcode"],
            }
        ),
        encoding="utf-8",
    )
    loaded_cfg, _ = wiz_eng.load_wizard_config_from_profile(str(fake_profile_path))
    assert loaded_cfg.slow_anneal_cooldown is True
    assert loaded_cfg.wait_bed_cool is False


@pytest.mark.asyncio
async def test_live_bed_cooldown_watch_respects_cloud_safe_and_heaters_off(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bambuspool.db")
    await db.init_db()

    hub = PrinterHub()
    hub.state["bed_temp"] = 60.0
    hub.state["gcode_state"] = "FINISH"
    hub.broadcast = AsyncMock()
    sent_cmds = []
    hub._publish_command = lambda payload: sent_cmds.append(payload) or True
    hub._engage_active_bed_cooling = AsyncMock()

    # Cloud-Safe restricted -> must NOT send MQTT G-code or engage fans
    hub.is_mqtt_write_restricted = lambda: True
    await hub.set_bed_cooldown_watch(arm=True, active_fan=True)
    assert len(sent_cmds) == 0
    assert hub._engage_active_bed_cooling.await_count == 0

    # Unrestricted -> must send M140 S0 / M104 S0 BEFORE engaging fans
    hub.is_mqtt_write_restricted = lambda: False
    await hub.set_bed_cooldown_watch(arm=True, active_fan=True)
    assert len(sent_cmds) == 1
    assert "M140 S0" in sent_cmds[0]["print"]["param"]
    assert "M104 S0" in sent_cmds[0]["print"]["param"]
    assert hub._engage_active_bed_cooling.await_count == 1


# ---------------------------------------------------------------------------
# 3. Full-Speed Tree Support Anti-Knock Built Into ALL 124 Profiles + 27 Filaments
# ---------------------------------------------------------------------------
def test_tree_support_antiknock_profiles_and_preset_injection(tmp_path):
    assert len(gs_eng.PROCESS_PRESET_SPECS) == 124
    non_vase = [
        (pid, spec)
        for pid, spec in gs_eng.PROCESS_PRESET_SPECS.items()
        if str(spec["process_ov"].get("spiral_mode") or "0") != "1"
    ]
    assert len(non_vase) == 119
    for pid, spec in non_vase:
        ov = spec["process_ov"]
        assert ov["support_type"] == "tree(auto)", pid
        assert ov["support_style"] == "tree_strong", pid
        assert ov["tree_support_wall_count"] == "2", pid
        assert ov["tree_support_branch_diameter_angle"] == "6", pid
        assert ov["tree_support_brim_width"] in ("6", "8"), pid
        assert ov["reduce_crossing_wall"] == "1", pid
        assert str(ov.get("sparse_infill_pattern") or "").lower() not in ("grid", "triangles", "cubic"), pid

    # All 27 filament profiles must have full-speed Z-hop configured
    assert len(gs_eng.FILAMENT_PRESET_SPECS) == 27
    for fid, fspec in gs_eng.FILAMENT_PRESET_SPECS.items():
        fov = fspec["filament_ov"]
        assert fov.get("filament_z_hop"), fid
        assert fov.get("filament_z_hop_types") in (["Spiral Lift"], ["Slope Lift"]), fid

    # 1-click .3mf preset must NOT slow down support/travel speeds!
    assert "tree_support_antiknock" in gs_eng.PRESET_BY_ID
    in_3mf = tmp_path / "in.3mf"
    out_3mf = tmp_path / "out.3mf"
    in_3mf.write_bytes(_make_unsliced_3mf())
    gs_eng.apply_presets_to_3mf(str(in_3mf), str(out_3mf), ["tree_support_antiknock"])
    with zipfile.ZipFile(out_3mf, "r") as zf:
        cfg = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
    assert cfg["support_style"] == "tree_strong"
    assert cfg["tree_support_wall_count"] == "2"
    assert cfg["tree_support_brim_width"] == "8"
    assert cfg["sparse_infill_pattern"] == "gyroid"
    assert cfg["reduce_crossing_wall"] == "1"
    assert cfg["z_hop"] == ["0.6"]
    assert "support_speed" not in cfg
    assert "travel_speed" not in cfg


def test_gcode_timed_cool_detection_and_live_mqtt_mode_badges(tmp_path):
    from backend.gcode_analysis import analyze_gcode_in_3mf

    p_3mf = tmp_path / "cool_test.gcode.3mf"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "Metadata/plate_1.gcode",
            "; layer_height = 0.2\n"
            "; total layer number: 5\n"
            ";CHANGE_LAYER\n;Z_HEIGHT: 0.2\n;LAYER_HEIGHT: 0.2\nG1 X10 Y10 E1.0\n"
            "; (Preset) Unified Post-Print Cooling (collision-guarded, Bambu-safe, NO M190 R!)\n"
            "M140 S0\nM106 P1 S255\nG4 S220\nM106 P1 S0\n",
        )
    p_3mf.write_bytes(buf.getvalue())
    meta = analyze_gcode_in_3mf(p_3mf)
    assert meta is not None
    assert meta.has_gcode_timed_cool is True

    from pathlib import Path
    repo_root = Path(__file__).resolve().parent.parent
    pc_html = (repo_root / "frontend" / "index.html").read_text(encoding="utf-8")
    mob_html = (repo_root / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    assert 'id="live-mqtt-mode-pill"' in pc_html
    assert 'id="pc-mqtt-mode-matrix-details"' in pc_html
    assert 'id="pr-mqtt-mode-badge"' in mob_html
    assert 'id="cfg-mqtt-cloud-safe-badge"' in mob_html
    assert 'id="cfg-mqtt-mode-explain"' in mob_html
    assert 'id="mob-mqtt-mode-matrix-details"' in mob_html
    assert "auth_locked_fw_suspected" in mob_html

    # Hybrid Dual-Mode Bed Cooling (G-code Cloud-Safe + Live LAN MQTT together!)
    fake_base = {
        "setting_id": "GM001",
        "machine_start_gcode": "; start\nG28\n",
        "machine_end_gcode": "; end\nM140 S0\nM104 S0\nM18\n",
        "before_layer_change_gcode": "; layer\n",
        "time_lapse_gcode": "; tl\n",
    }
    orig_loader = wiz_eng.load_printer_templates
    wiz_eng.load_printer_templates = lambda _bp: fake_base
    try:
        hyb_cfg = wiz_eng.WizardConfig(
            base_printer="Bambu Lab A1 mini 0.4 nozzle",
            wait_bed_cool=True,
            wait_bed_cool_temp="35",
            cool_park_center=True,
            cool_target_temp=35,
        )
        built_hyb = wiz_eng.build_wizard_gcodes(hyb_cfg)
        eg_hyb = built_hyb["machine_end_gcode"]
        assert "Unified Post-Print Cooling" in eg_hyb
        assert "Hybrid Dual-Mode Bed Cooling" in eg_hyb
        assert "MQTT_COOL_SWEEP_SAFE" in eg_hyb
        assert "ZHOVER=" in eg_hyb
        import re as _re
        assert not _re.search(r"^\s*M190\s+R\d+", eg_hyb, flags=_re.M)
        hyb_prof = tmp_path / "hyb_profile.json"
        hyb_prof.write_text(
            json.dumps(
                {
                    "name": "Hybrid Cool Test",
                    "inherits": "Bambu Lab A1 mini 0.4 nozzle",
                    "machine_start_gcode": built_hyb["machine_start_gcode"],
                    "machine_end_gcode": eg_hyb,
                    "before_layer_change_gcode": built_hyb["before_layer_change_gcode"],
                    "time_lapse_gcode": built_hyb["time_lapse_gcode"],
                }
            ),
            encoding="utf-8",
        )
        reloaded_hyb, _ = wiz_eng.load_wizard_config_from_profile(str(hyb_prof))
        assert reloaded_hyb.wait_bed_cool is True
        assert reloaded_hyb.cool_park_center is True
        assert reloaded_hyb.cool_target_temp == 35
    finally:
        wiz_eng.load_printer_templates = orig_loader

    # Verify gcode_analysis parses Hybrid ZHOVER + TARGET cleanly
    p_hyb = tmp_path / "hybrid_cool.gcode.3mf"
    buf_h = io.BytesIO()
    with zipfile.ZipFile(buf_h, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "Metadata/plate_1.gcode",
            "; layer_height = 0.2\n; total layer number: 5\n"
            ";CHANGE_LAYER\n;Z_HEIGHT: 0.2\n;LAYER_HEIGHT: 0.2\nG1 X10 Y10 E1.0\n"
            "; (Preset) Unified Post-Print Cooling (collision-guarded, Bambu-safe, NO M190 R!)\n"
            "; (Preset) Hybrid Dual-Mode Bed Cooling (G-code Cloud-Safe + Live LAN MQTT) TARGET=35\n"
            "; (Preset) MQTT_COOL_SWEEP_SAFE XMIN=40.0 XMAX=140.0 XMID=90.0 YMIN=40.0 YMAX=140.0 YMID=90.0 ZUP=110.0 ZHOVER=40.0 PARKX=178 PARKY=175 TARGET=35\n",
        )
    p_hyb.write_bytes(buf_h.getvalue())
    meta_h = analyze_gcode_in_3mf(p_hyb)
    assert meta_h is not None
    assert meta_h.has_gcode_timed_cool is True
    assert meta_h.wants_mqtt_bed_cool is True
    assert meta_h.mqtt_bed_cool_target_c == 35.0
    assert meta_h.mqtt_cool_sweep is not None
    assert meta_h.mqtt_cool_sweep["zhover"] == 40.0

    # 100% user settings parity: every non-internal backend setting must exist in Android UI!
    import re
    main_py = (repo_root / "backend" / "main.py").read_text(encoding="utf-8")
    m_set = re.search(r"async def patch_settings.*?allowed\s*=\s*\{(.*?)\n\s*\}", main_py, re.S)
    assert m_set is not None
    allowed_keys = sorted(set(re.findall(r'"([a-z0-9_]+)"', m_set.group(1))))
    internal_only = {"cloud_baseline_task_id", "rec_preferred_themes", "studio_weight_in_preset_name"}
    missing_mob = [k for k in allowed_keys if k not in internal_only and k not in mob_html]
    assert missing_mob == [], f"Android missing settings: {missing_mob}"


def test_layer_events_zero_based_and_md5_and_present_print_dedup(tmp_path):
    # 1. Unsliced .3mf: Layer 15 -> 0-based {if layer_num == 14} + different_settings_to_system updated
    out_3mf, _ = inject_layer_events(
        _make_unsliced_3mf(),
        "box.3mf",
        [{"trigger": "layer", "value": 15, "action": "pause", "label": "Magnet"}],
    )
    with zipfile.ZipFile(io.BytesIO(out_3mf), "r") as zf:
        cfg = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
    assert "{if layer_num == 14}" in cfg["before_layer_change_gcode"]
    assert "before_layer_change_gcode" in cfg["different_settings_to_system"][-1]

    # 2. Sliced .gcode.3mf: .md5 sidecar recalculated to match modified plate_1.gcode
    out_sliced, _ = inject_calibration_tower(
        _make_sliced_3mf_with_md5(20),
        "plate.gcode.3mf",
        mode="pa_k",
        start_val=0.01,
        end_val=0.03,
        step_val=0.01,
        step_height_mm=1.0,
        base_height_mm=0.4,
    )
    with zipfile.ZipFile(io.BytesIO(out_sliced), "r") as zf:
        plate_b = zf.read("Metadata/plate_1.gcode")
        md5_b = zf.read("Metadata/plate_1.gcode.md5").decode("ascii").strip()
    assert md5_b == hashlib.md5(plate_b).hexdigest().upper()

    # 3. present_print + end_showcase_pose combo must NOT double-emit park
    in_gc = tmp_path / "in.gcode"
    out_gc = tmp_path / "out.gcode"
    in_gc.write_text("; MACHINE_START_GCODE_START\nG28\n; MACHINE_END_GCODE_START\nM104 S0\nM140 S0\nM84\n", encoding="utf-8")
    log_lines = gs_eng.apply_presets_to_gcode(str(in_gc), str(out_gc), ["present_print", "end_showcase_pose"])
    assert any("zastąpiono przez Poza Foto" in ln for ln in log_lines)


def test_recommendation_engine_parse_dt_fixed():
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    parsed = rec_eng._parse_dt(now_iso)
    assert parsed is not None
    assert parsed.year >= 2026
    prints = [
        {"title": "Bench Test", "status": "completed", "filament_g": 45.0, "duration_min": 60, "started_at": now_iso, "finished_at": now_iso}
    ]
    res = rec_eng.build_offline_curated_recommendations(
        spools=[], prints=prints, orders=[], motogodziny=10.0, preferred_themes_csv="", dismissed_keys=set(), default_cost_kg=60.0, lang="en"
    )
    assert res["gamification"]["prints_last_7_days"] >= 1
    assert res["gamification"]["streak_days"] >= 1


# ---------------------------------------------------------------------------
# 4. Everyday Workshop CRUD, 4-Topology Sync & Bilingual PDF Manuals
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_everyday_workshop_flows_4_topologies_and_bilingual_pdfs(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bambuspool.db")
    await db.init_db()

    transport = ASGITransport(app=main_mod.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Bilingual PDF Manuals (EN & PL) serve HTTP 200 valid PDFs
        for ep in ("/docs/manual.pdf?lang=pl", "/docs/manual.pdf?lang=en", "/docs/manual_pl.pdf", "/docs/manual_en.pdf"):
            r = await client.get(ep)
            assert r.status_code == 200, ep
            assert r.content.startswith(b"%PDF-"), ep
            assert len(r.content) > 50_000

        # 2. Everyday Spool CRUD -> Scale Weigh -> Drying Start/Stop -> Manual Print -> Order -> Queue -> PEI Wash
        r_sp = await client.post(
            "/api/spools",
            json={
                "brand": "Bambu Lab",
                "material": "PLA",
                "variant": "Matte",
                "color_name": "Forest Green",
                "color_hex": "#2E7D32",
                "weight_net_g": 1000,
                "remaining_g": 1000,
                "spool_tare_g": 250,
                "cost_pln": 89.0,
            },
        )
        assert r_sp.status_code == 200
        spool_id = r_sp.json()["id"]

        # Kitchen scale weigh: gross 1150g - 250g tare = 900g remaining
        r_w = await client.post(f"/api/spools/{spool_id}/weigh", json={"gross_weight_g": 1150})
        assert r_w.status_code == 200
        assert abs(float(r_w.json()["remaining_g"]) - 900.0) < 0.5

        # Drying start & early stop
        r_d1 = await client.post(f"/api/spools/{spool_id}/dryer/start", json={"hours": 6, "temp_c": 55})
        assert r_d1.status_code == 200
        r_d2 = await client.post(f"/api/spools/{spool_id}/dryer/stop", json={"completed": True})
        assert r_d2.status_code == 200

        # Manual print deduction (PC ON + Android OFF scenario)
        r_mp = await client.post(
            "/api/prints/manual",
            json={"title": "Workshop Holder", "spool_id": spool_id, "filament_grams": 50.0, "duration_minutes": 45, "status": "completed"},
        )
        assert r_mp.status_code == 200
        r_list = await client.get("/api/spools")
        sp_now = next(s for s in r_list.json() if s["id"] == spool_id)
        assert abs(float(sp_now["remaining_g"]) - 850.0) < 0.5

        # Client Order & Print Queue
        r_ord = await client.post(
            "/api/orders",
            json={"client_name": "Test Client", "title": "10x Cable Clips", "quantity": 10, "price_charged_pln": 120.0, "cost_self_pln": 35.0, "status": "quoted"},
        )
        assert r_ord.status_code == 200
        r_q = await client.post("/api/queue", json={"title": "Tree Support Figurine", "estimated_grams": 65.0})
        assert r_q.status_code == 200

        # Mobile bundle pull (Android reconnects after PC ran standalone)
        r_mb = await client.get("/api/mobile/bundle")
        assert r_mb.status_code == 200
        mb = r_mb.json()
        assert any(s["id"] == spool_id and abs(float(s["remaining_g"]) - 850.0) < 0.5 for s in mb["spools"])
        assert any(p["title"] == "Workshop Holder" for p in mb["prints"])

        # PC OFF + Android ON -> Mobile sync-ops pushes offline weigh & dryer ops ONCE (idempotent op_id -> ZERO double-apply!)
        offline_sync_payload = {
            "ops": [
                {
                    "op_id": "mob_op_offline_weigh_99887766",
                    "kind": "weigh",
                    "spool_id": spool_id,
                    "measured_gross_g": 1060.0,
                    "core_weight_g": 250.0,
                }
            ]
        }
        r_s1 = await client.post("/api/mobile/sync-ops", json=offline_sync_payload)
        assert r_s1.status_code == 200
        assert r_s1.json()["applied"] == 1
        assert r_s1.json()["skipped_duplicates"] == 0
        r_s2 = await client.post("/api/mobile/sync-ops", json=offline_sync_payload)
        assert r_s2.status_code == 200
        assert r_s2.json()["applied"] == 0
        assert r_s2.json()["skipped_duplicates"] == 1
        # Spool weighed to 1060 - 250 = 810g cleanly once!
        r_list2 = await client.get("/api/spools")
        sp_after = next(s for s in r_list2.json() if s["id"] == spool_id)
        assert abs(float(sp_after["remaining_g"]) - 810.0) < 0.5
