"""v8.3.65 regression tests covering the full E2E project audit & Bambu Studio 2026 G-code fixes."""

from __future__ import annotations

import json
import subprocess
import zipfile
from pathlib import Path

import pytest

from backend import bambu_studio
from backend.drivers.octoprint_driver import OctoPrintDriver
from backend.gcode_studio import engine as gs_engine
from backend.gcode_studio import wizard_engine

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 1. G-code Studio: Bambu Studio 2026 A1 mini & full-size A1 + CoreXY safety
# ---------------------------------------------------------------------------

SAMPLE_A1_MINI_2026 = """;===== machine: A1 mini =========================
;===== wait heatbed ====================
M1002 gcode_claim_action : 54
M104 S0
M190 S[bed_temperature_initial_layer_single]
;===== reset machine status =================
G28 X
;===== prepare print temperature and material ==========
M104 S140
M620 M
M620 S[initial_no_support_extruder]A
T[initial_no_support_extruder]
G1 X175 Y175 F12000
M621 S[initial_no_support_extruder]A
;===== home ====================
G28
;===== wipe nozzle ===============================
G1 X-13 Y10 F9000
;===== bed leveling ==================================
M1002 judge_flag g29_before_print_flag
M622 J1
G29 A1 X0 Y0 I180 J180
M623
;===== mech mode fast check============================
G1 X90 Y90 F20000
M970.3 Q1 A5 K0 O1
M974 Q1 S2 P0
M970.3 Q0 A5 K0 O1
M974 Q0 S2 P0
M975 S1
G1 F30000
;===== nozzle load line ===============================
M109 S[nozzle_temperature_initial_layer]
G1 X10 Y0 E5 F1000
;===== start print ===================================
M1002 gcode_claim_action : 0
"""

SAMPLE_A1_FULL_2026 = """;===== machine: A1 =========================
;===== build plate detect =================
M1002 judge_flag build_plate_detect_flag
M622 S1
G39.4
M623
;===== prepare print temperature and material ==========
M620 M
M620 S[initial_no_support_extruder]A
T[initial_no_support_extruder]
G1 X250 Y250 F12000
M621 S[initial_no_support_extruder]A
;===== wipe nozzle ===============================
G1 X-48.2 Y10 F9000
;===== bed leveling ==================================
M1002 judge_flag g29_before_print_flag
M622 J1
M190 S[bed_temperature_initial_layer_single]
M109 S140
G29 A1 X0 Y0 I256 J256
M623
;===== bed leveling end ==================================
;===== mech mode fast check============================
G1 X128 Y128 F20000
M970.3 Q1 A5 K0 O1
M974 Q1 S2 P0
M970.3 Q0 A5 K0 O1
M974 Q0 S2 P0
M970.2 Q2 K0 W38 Z0.01
M974 Q2 S2 P0
M975 S1
G1 F30000
;===== nozzle load line ===============================
M109 S[nozzle_temperature_initial_layer]
G90
G1 X10 Y2 E8 F1000
;===== start print ===================================
M1002 gcode_claim_action : 0
"""


def test_vibration_sweep_regex_never_eats_ams_or_homing_and_strips_a1_tail():
    for sample in (SAMPLE_A1_MINI_2026, SAMPLE_A1_FULL_2026):
        out, _ = gs_engine._apply_disable_vibration_sweep(sample)
        assert "M620 S[initial_no_support_extruder]A" in out
        assert "M621 S[initial_no_support_extruder]A" in out
        assert "M970.3" not in out
        assert "M970.2" not in out
        assert "M974 Q2" not in out
        assert "M975 S1" in out

        turbo, _ = gs_engine._apply_turbo_start_ams(sample)
        assert "M620 S[initial_no_support_extruder]A" in turbo
        assert "M970.3" not in turbo
        assert "M970.2" not in turbo


def test_detect_printer_envelope_corexy_first_and_a1m_vs_a1():
    env_p1s = gs_engine._detect_printer_envelope("G1 Z256 F1200\n", "Bambu Lab P1S 0.4 nozzle")
    assert env_p1s["is_corexy"] is True
    assert env_p1s["max_z"] == 250.0

    env_x1c = gs_engine._detect_printer_envelope("G1 X128 Y250\n", "Bambu Lab X1 Carbon 0.4 nozzle")
    assert env_x1c["is_corexy"] is True

    env_a1m = gs_engine._detect_printer_envelope("", "A1M 0.4 nozzle")
    assert env_a1m["is_corexy"] is False
    assert env_a1m["max_z"] == 180.0
    assert env_a1m["park_y"] == 180.0

    env_a1 = gs_engine._detect_printer_envelope("", "Bambu Lab A1 0.4 nozzle")
    assert env_a1["is_corexy"] is False
    assert env_a1["max_z"] == 256.0
    assert env_a1["park_y"] == 250.0


def test_bambu_studio_2026_start_gcode_presets():
    # parallel_preheat matches gcode_claim_action : 54 on A1 mini 2026
    pp, _ = gs_engine._apply_parallel_preheat(SAMPLE_A1_MINI_2026)
    assert "M104 S140 ; (Preset) keep nozzle prewarmed at 140C while bed heats" in pp

    # disable_abl preserves M190 + M109 S140 on full A1
    no_abl, _ = gs_engine._apply_disable_abl(SAMPLE_A1_FULL_2026)
    assert "G29 A1" not in no_abl
    assert "M190 S[bed_temperature_initial_layer_single]" in no_abl
    assert "M109 S140" in no_abl

    # short_prime_line & no_prime_line preserve print temperature M109 on full A1
    short_p, _ = gs_engine._apply_short_prime_line(SAMPLE_A1_FULL_2026)
    assert "M109 S[nozzle_temperature_initial_layer]" in short_p
    no_p, _ = gs_engine._apply_no_prime_line(SAMPLE_A1_FULL_2026)
    assert "M109 S[nozzle_temperature_initial_layer]" in no_p

    # disable_plate_detect strips M1002 judge_flag build_plate_detect_flag ... G39.4 ... M623
    no_pd, _ = wizard_engine._apply_disable_plate_detect(SAMPLE_A1_FULL_2026)
    assert "G39.4" not in no_pd
    assert "plate detect" in no_pd.lower() or "skipped" in no_pd.lower()

    # ULTRA_START_GCODE_NO_AMS heats bed BEFORE G28 T145 and only nozzle after homing
    ultra = gs_engine.ULTRA_START_GCODE_NO_AMS
    idx_m190 = ultra.index("M190 S[bed_temperature_initial_layer_single]")
    idx_g28 = ultra.index("G28")
    idx_m109_print = ultra.index("M109 S{nozzle_temperature_initial_layer[initial_extruder]}")
    assert idx_m190 < idx_g28 < idx_m109_print
    assert "M190" not in ultra[idx_g28:]


def test_wizard_engine_detects_full_a1_nozzle_wipe(tmp_path: Path):
    prof_path = tmp_path / "a1_full.json"
    prof_path.write_text(
        json.dumps(
            {
                "name": "Bambu Lab A1 Custom",
                "inherits": "Bambu Lab A1 0.4 nozzle",
                "machine_start_gcode": SAMPLE_A1_FULL_2026,
                "machine_end_gcode": "M104 S0\nM140 S0\n",
            }
        ),
        encoding="utf-8",
    )
    cfg, _ = wizard_engine.load_wizard_config_from_profile(str(prof_path))
    assert cfg.nozzle_wipe is True


# ---------------------------------------------------------------------------
# 2. 3MF XML namespaces, multicolor header sums & Temp Tower 3MF/GCODE fixes
# ---------------------------------------------------------------------------

def test_strip_modifiers_preserves_3mf_xml_namespaces(tmp_path: Path):
    src = tmp_path / "mod.3mf"
    dst = tmp_path / "out.3mf"
    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06">\n'
        '  <resources>\n'
        '    <object id="1" type="model">\n'
        '      <components>\n'
        '        <component objectid="2" p:path="/3D/Objects/solid.model"/>\n'
        '        <component objectid="3" p:path="/3D/Objects/mod.model"/>\n'
        '      </components>\n'
        '    </object>\n'
        '  </resources>\n'
        '</model>\n'
    )
    model_settings = (
        '<config><object id="1">'
        '<part id="2" subtype="normal_part"></part>'
        '<part id="3" subtype="modifier_part"></part>'
        '</object></config>'
    )
    with zipfile.ZipFile(src, "w") as zf:
        zf.writestr("Metadata/project_settings.config", json.dumps({"machine_start_gcode": "G28\n"}))
        zf.writestr("Metadata/model_settings.config", model_settings)
        zf.writestr("3D/3dmodel.model", model_xml)

    gs_engine.apply_presets_to_3mf(str(src), str(dst), ["strip_slow_modifiers"])
    with zipfile.ZipFile(dst, "r") as zf:
        out_xml = zf.read("3D/3dmodel.model").decode("utf-8")
    assert "ns0:" not in out_xml
    assert "ns1:" not in out_xml
    assert 'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"' in out_xml
    assert 'p:path="/3D/Objects/solid.model"' in out_xml
    assert 'objectid="3"' not in out_xml


def test_analyze_file_sums_multicolor_filament_weight_and_length(tmp_path: Path):
    gc = tmp_path / "multicolor.gcode"
    gc.write_text(
        "; model printing time: 1h 10m; total estimated time: 1h 15m\n"
        "; total layer number: 120\n"
        "; total filament weight [g] : 12.34, 5.66, 2.00\n"
        "; total filament length [mm] : 4000.0, 2000.0\n"
        "G28\n",
        encoding="utf-8",
    )
    info = gs_engine.analyze_file(str(gc))
    assert info["weight_g"] == pytest.approx(20.0, abs=0.01)
    assert info["length_m"] == pytest.approx(6.0, abs=0.01)


def test_inject_temp_tower_strips_slice_info_clears_plate_json_and_handles_float_z(tmp_path: Path):
    src_3mf = tmp_path / "tt.3mf"
    dst_3mf = tmp_path / "tt_out.3mf"
    with zipfile.ZipFile(src_3mf, "w") as zf:
        zf.writestr("Metadata/project_settings.config", json.dumps({"before_layer_change_gcode": ""}))
        zf.writestr("Metadata/plate_1.gcode", "G28\n")
        zf.writestr("Metadata/slice_info.config", "<config></config>")
        zf.writestr("Metadata/plate_1.json", json.dumps({"gcode_file": "Metadata/plate_1.gcode"}))

    gs_engine.inject_temp_tower(str(src_3mf), str(dst_3mf), 220, 200, 5, 10.0, 0.8)
    with zipfile.ZipFile(dst_3mf, "r") as zf:
        names = set(zf.namelist())
        assert "Metadata/plate_1.gcode" not in names
        assert "Metadata/slice_info.config" not in names
        pj = json.loads(zf.read("Metadata/plate_1.json").decode("utf-8"))
        assert pj["gcode_file"] == ""

    # Float boundary check: 1.4 - 0.8 = 0.5999999999999999 in IEEE 754; with step_mm=0.6 it MUST advance to step 1!
    src_gc = tmp_path / "tt.gcode"
    dst_gc = tmp_path / "tt_out.gcode"
    src_gc.write_text("; Z_HEIGHT: 0.8\nG1 X1\n; Z_HEIGHT: 1.4\nG1 X2\n", encoding="utf-8")
    gs_engine.inject_temp_tower(str(src_gc), str(dst_gc), 220, 210, 5, 0.6, 0.8)
    out_gc = dst_gc.read_text(encoding="utf-8")
    assert "M104 S220" in out_gc
    assert "M104 S215" in out_gc


# ---------------------------------------------------------------------------
# 3. Bambu Studio calibration merge & OctoPrintDriver offline flag
# ---------------------------------------------------------------------------

def test_bambu_studio_calibration_merge_fills_flow_from_user_json(tmp_path: Path):
    # BambuStudio.conf supplies pa_k; user filament JSON supplies flow_ratio — BOTH must be merged!
    (tmp_path / "BambuStudio.conf").write_text(
        json.dumps(
            {
                "calis": [
                    {"name": "SpoolPilot #1 Bambu PLA Basic Black", "k": 0.021, "filament_id": "GFA00"},
                ]
            }
        ),
        encoding="utf-8",
    )
    fil_dir = tmp_path / "user" / "default" / "filament"
    fil_dir.mkdir(parents=True)
    (fil_dir / "SpoolPilot #1 Bambu PLA Basic Black.json").write_text(
        json.dumps(
            {
                "name": "SpoolPilot #1 Bambu PLA Basic Black",
                "filament_flow_ratio": ["0.965"],
                "filament_id": ["GFA00"],
            }
        ),
        encoding="utf-8",
    )
    spools = [
        {"id": 1, "brand": "Bambu", "material": "PLA", "subtype": "Basic", "color_name": "Black", "flow_ratio": None, "pa_k": None},
    ]
    res = bambu_studio.match_bambu_studio_calibrations_to_spools(spools, appdata_override=tmp_path)
    assert len(res["matched"]) == 1
    m0 = res["matched"][0]
    assert m0["pa_k"] == pytest.approx(0.021)
    assert m0["flow_ratio"] == pytest.approx(0.965)


def test_octoprint_driver_marks_closed_printer_offline(monkeypatch):
    import asyncio
    from backend.drivers import octoprint_driver as od_mod

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url, headers=None):
            if url.endswith("/api/printer"):
                return _FakeResp(
                    200,
                    {
                        "state": {"text": "Offline", "flags": {"closedOrError": True, "printing": False, "paused": False}},
                        "temperature": {},
                    },
                )
            return _FakeResp(200, {})

    monkeypatch.setattr(od_mod.httpx, "AsyncClient", _FakeClient)
    drv = OctoPrintDriver(ip_address="127.0.0.1", port=80, api_key="key")
    tel = asyncio.run(drv.get_status())
    assert tel is not None
    assert tel.state == "OFFLINE"
    assert tel.online is False


# ---------------------------------------------------------------------------
# 4. Stream Deck IPv6 bracket stripping & OFFLINE/IDLE ETA guards
# ---------------------------------------------------------------------------

def test_streamdeck_ipv6_brackets_and_offline_svg():
    script = """
    const svg = require('./integrations/streamdeck/com.spoolpilot.sdPlugin/bin/svg_renderer.js');
    const offlineUri = svg.renderProgressKeySvg({ online: false, state: 'RUNNING', percent: 50, eta_minutes: 12 });
    const decoded = Buffer.from(offlineUri.split('base64,')[1] || '', 'base64').toString('utf8');
    if (!decoded.includes('OFFLINE')) throw new Error('Expected OFFLINE in progress key SVG: ' + decoded.slice(0, 120));
    const idleEta = svg.formatEtaMinutes(45, 'IDLE');
    if (idleEta !== 'IDLE') throw new Error('Expected IDLE for IDLE ETA, got ' + idleEta);
    const offEta = svg.formatEtaMinutes(45, 'OFFLINE');
    if (offEta !== 'OFFLINE') throw new Error('Expected OFFLINE for OFFLINE ETA, got ' + offEta);
    const encOff = svg.renderProgressEncoderFeedback({ online: false, state: 'RUNNING', percent: 50 });
    if (!String(encOff.title || '').includes('Offline')) throw new Error('Expected Offline encoder feedback, got ' + JSON.stringify(encOff));
    console.log('STREAMDECK_OK');
    """
    proc = subprocess.run(["node", "-e", script], cwd=str(ROOT), capture_output=True, text=True, check=True)
    assert "STREAMDECK_OK" in proc.stdout

    core_js = (ROOT / "integrations/streamdeck/com.spoolpilot.sdPlugin/bin/core.js").read_text(encoding="utf-8")
    assert 'replace(/^\\[|\\]$/g, "")' in core_js


# ---------------------------------------------------------------------------
# 5. Frontend PC + Android WebView + Native Android contract checks
# ---------------------------------------------------------------------------

def test_pc_frontend_omnibox_and_clonespool_and_i18n_contracts():
    app_js = (ROOT / "frontend/app.js").read_text(encoding="utf-8")
    assert '$("#spool-adv-details")' in app_js
    assert '$("#spool-cal-details")' not in app_js
    assert "/api/export/spools.csv" not in app_js
    assert "/api/export/prints.csv" not in app_js
    assert "/api/spools/export/csv" in app_js
    assert "/api/prints/export/csv" in app_js
    assert "#gcode-studio-root" in app_js
    assert "#slots-container" in app_js
    assert "state._archivedCache || state.archivedSpools" in app_js
    assert "state.prints = res.items || [];" in app_js
    assert "state.orders = ord?.items || [];" in app_js
    assert "run3DModelSearch(1, false)" in app_js
    assert "window.togglePcManualPrintForm?.()" in app_js
    assert "qSpoolOpt0" in app_js
    assert "calImpBtn" in app_js


def test_android_webview_and_native_contracts():
    mob_html = (ROOT / "android/assets/www/index.html").read_text(encoding="utf-8")
    assert "closeMobGlobalSearch" not in mob_html
    assert "openMobManualPrintModal" not in mob_html
    assert 'getElementById("ams-slots-card")' not in mob_html
    assert 'getElementById("h-search")' not in mob_html
    assert 'getElementById("mob-slots")' in mob_html
    assert 'getElementById("hist-search-inp")' in mob_html
    assert '"print_del"' in mob_html
    assert '"mcs-flow-old-wall"' in mob_html
    assert mob_html.count('if (ev.key !== "Escape") return;') == 1

    pps_java = (ROOT / "android/src/app/bambuspool/PrintProgressService.java").read_text(encoding="utf-8")
    assert "lastCloudCodeFailMs" in pps_java
    assert 'overrideIp = ""' in pps_java

    manifest = (ROOT / "android/AndroidManifest.xml").read_text(encoding="utf-8")
    # Wildcard http/https /s/ must be scoped to NDEF_DISCOVERED, not VIEW
    assert 'android:pathPrefix="/s/"' in manifest
    ndef_idx = manifest.index("android.nfc.action.NDEF_DISCOVERED")
    assert manifest.index('android:pathPrefix="/s/"') > ndef_idx
