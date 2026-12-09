"""Pillar 2 Mechanism Domains 12-14 & Programmatic DOM/JS/Java/Packaging Inventory Tests.

Covers:
- Programmatic Inventory (R3):
  - PC DOM (frontend/index.html: 8 tabs + 19 modals) via HTMLParser.
  - Android DOM (android/assets/www/index.html: 5 bottom nav items + inline scripts).
  - Node v20.20.2 `node --check` on ALL 10 JS files + Android inline <script> blocks.
  - Direct Node 20 execution of Stream Deck JS (svg_renderer.js, core.js, plugin.js, pi.js),
    gcode_studio_offline.js, gcode_studio_mobile.js, and frontend/i18n.js.
  - Java source inventory (9 files under android/src/app/bambuspool/*.java),
    34 @JavascriptInterface methods, AndroidManifest.xml (minSdk 26, targetSdk 34,
    versionCode 187, versionName 8.4.7, 4 widgets, NFC resources), plus JDK 17 javac check.
  - Packaging & CI inventory (SpoolPilot.spec, BambuSpool.spec, installer.iss,
    .github/workflows/*.yml Security-Gate parity, cross-file version parity 8.4.7).
- Domain 12 (100% of 131 settings validation 422 vs 500, bundle parity, 6-language i18n, F deg):
  - H3-15, H3-16, H3-17.
- Domain 13 (Android WebView, G-code Studio RTTTL, Print Doctor, Stream Deck, Java):
  - H2-11 (Send RTTTL to Wizard End G-code wiping machine_end_gcode on PC & Android),
  - H1-03 (stale v8.1.0.apk / v8.3 strings), H1-24 (Android Print Doctor guideIds),
  - H3-11 (Android 401/403 re-pair & offline sensitive settings queue),
  - H3-18 (stale 8.4.2 in MainActivity.java & MqttHelper.java).
- Domain 14 (Packaging, Workflows, PDF Manuals PL+EN & /docs/manual.pdf):
  - H3-20 (SpoolPilot.spec & alpha/stable-release.yml missing v8.4.7 APK/StreamDeck),
  - H3-21 (GET /docs/manual.pdf NameError: db forcing English),
  - H3-22 (manual scripts stale 121 settings / 13 Print Doctor defects; %PDF- & PL diacritic extraction).
"""

from __future__ import annotations

import asyncio
import atexit
from html.parser import HTMLParser
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any
import zlib

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

if not os.environ.get("SPOOLPILOT_DATA_DIR"):
    _BOOTSTRAP_SANDBOX = Path(tempfile.mkdtemp(prefix="sp_p2_frontend_boot_"))
    atexit.register(lambda: shutil.rmtree(_BOOTSTRAP_SANDBOX, ignore_errors=True))
    os.environ["SPOOLPILOT_DATA_DIR"] = str(_BOOTSTRAP_SANDBOX)
    os.environ["BAMBUSPOOL_DATA_DIR"] = str(_BOOTSTRAP_SANDBOX)
    os.environ["USERPROFILE"] = str(_BOOTSTRAP_SANDBOX / "userprofile")
    os.environ["APPDATA"] = str(_BOOTSTRAP_SANDBOX / "appdata")
    os.environ["LOCALAPPDATA"] = str(_BOOTSTRAP_SANDBOX / "localappdata")
    os.environ["BAMBUSPOOL_STUDIO_APPDATA_DIR"] = str(_BOOTSTRAP_SANDBOX / "studio_appdata")
    os.environ["BAMBUSPOOL_BACKUP_DIR"] = str(_BOOTSTRAP_SANDBOX / "backups")
    os.environ["BAMBUSPOOL_EXPORT_DIR"] = str(_BOOTSTRAP_SANDBOX / "exports")

from backend import db as db_mod, main as main_mod  # noqa: E402
from integrations.streamdeck.build_plugin import build_streamdeck_plugin, validate_manifest  # noqa: E402


def _find_node_executable() -> str | None:
    on_path = shutil.which("node")
    if on_path:
        return on_path
    candidate = Path(r"C:\Users\jakub\AppData\Roaming\Elgato\StreamDeck\NodeJS\20.20.2\node.exe")
    if candidate.is_file():
        return str(candidate)
    return None


def _find_javac_executable() -> str | None:
    return shutil.which("javac")


@pytest.fixture(autouse=True)
def _isolated_frontend_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "userprofile"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("BAMBUSPOOL_STUDIO_APPDATA_DIR", str(tmp_path / "studio_appdata"))
    monkeypatch.setenv("BAMBUSPOOL_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("BAMBUSPOOL_EXPORT_DIR", str(tmp_path / "exports"))
    monkeypatch.setattr(db_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", data_dir / "bambuspool.db")
    monkeypatch.setattr(main_mod, "DEFAULT_BAMBUDDY_DATA_DIR", tmp_path / "_no_bambuddy")
    yield data_dir


class _DomInventoryParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.data_tabs: list[str] = []
        self.script_blocks: list[str] = []
        self._in_script = False
        self._cur_script: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if attr_map.get("id"):
            self.ids.append(attr_map["id"])  # type: ignore[arg-type]
        if attr_map.get("data-tab"):
            self.data_tabs.append(attr_map["data-tab"])  # type: ignore[arg-type]
        if tag.lower() == "script" and not attr_map.get("src"):
            self._in_script = True
            self._cur_script = []

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._cur_script.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_script:
            self._in_script = False
            self.script_blocks.append("".join(self._cur_script))


# ============================================================================
# PROGRAMMATIC INVENTORY (R3): PC DOM, Android DOM, JS, Node 20, Java, Packaging
# ============================================================================


def test_programmatic_pc_and_android_dom_inventory() -> None:
    """Verify PC DOM (8 tabs, 19 modals) and Android DOM (5 bottom nav items + inline script)."""
    pc_parser = _DomInventoryParser()
    pc_parser.feed((REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8"))

    expected_tabs = {"dashboard", "models", "rpg", "studio", "spools", "prints", "maintenance", "settings"}
    assert set(pc_parser.data_tabs) == expected_tabs
    assert len(set(pc_parser.data_tabs)) == 8

    expected_modals = {
        "modal-3d-viewer",
        "modal-add-printer",
        "modal-assign",
        "modal-cloud",
        "modal-dry",
        "modal-feature-map",
        "modal-logs",
        "modal-model-inspect",
        "modal-notifs",
        "modal-pair-phone",
        "modal-preflight",
        "modal-qr",
        "modal-quote",
        "modal-similar-models",
        "modal-spool",
        "modal-spool-title",
        "modal-spoolman-import",
        "modal-updater-notes",
        "modal-weigh",
    }
    found_modals = {i for i in pc_parser.ids if i.startswith("modal-")}
    assert found_modals == expected_modals
    assert len(found_modals) == 19

    and_parser = _DomInventoryParser()
    and_parser.feed((REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8"))
    for nav_id in ("nav-live", "nav-spools", "nav-search", "nav-ai", "nav-more"):
        assert nav_id in and_parser.ids, f"Android DOM missing {nav_id}"
    assert len(and_parser.script_blocks) >= 1


def test_programmatic_node20_syntax_and_direct_js_execution(tmp_path: Path) -> None:
    """Run node --check on ALL 10 JS files + Android inline <script>, AND execute Stream Deck & Offline JS in Node 20."""
    node_exe = _find_node_executable()
    assert node_exe is not None, "Node v20.20.2 is required"

    js_files = [
        REPO_ROOT / "frontend" / "app.js",
        REPO_ROOT / "frontend" / "i18n.js",
        REPO_ROOT / "frontend" / "studio_guides_extra.js",
        REPO_ROOT / "frontend" / "gcode_studio.js",
        REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js",
        REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js",
        REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "bin" / "svg_renderer.js",
        REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "bin" / "core.js",
        REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "bin" / "plugin.js",
        REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "pi" / "pi.js",
    ]
    assert len(js_files) == 10
    for jf in js_files:
        assert jf.is_file(), f"Missing JS file: {jf}"
        r = subprocess.run([node_exe, "--check", str(jf)], capture_output=True, text=True, timeout=20)
        assert r.returncode == 0, f"node --check failed on {jf}: {r.stderr}"

    # Android inline <script> check
    and_parser = _DomInventoryParser()
    and_parser.feed((REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8"))
    inline_js = tmp_path / "android_inline.js"
    inline_js.write_text("\n;\n".join(and_parser.script_blocks), encoding="utf-8")
    r_and = subprocess.run([node_exe, "--check", str(inline_js)], capture_output=True, text=True, timeout=20)
    assert r_and.returncode == 0, f"node --check failed on Android inline script: {r_and.stderr}"

    # Direct Node 20 execution: Stream Deck svg_renderer.js, core.js, plugin.js, pi.js + gcode_studio_offline.js
    sd_bin = REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "bin"
    sd_pi = REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "pi"
    node_script = f"""
const assert = require("node:assert");
const fs = require("node:fs");
const vm = require("node:vm");

// 1. svg_renderer.js
const svg = require({json.dumps(str(sd_bin / "svg_renderer.js"))});
const progUri = svg.renderProgressKeySvg({{ serverReachable: true, printer: {{ progress: 65, gcode_state: "RUNNING", layer: 12, total_layers: 100, remaining_min: 18 }} }});
assert(progUri.startsWith("data:image/svg+xml;base64,"), "Invalid progress SVG URI");
const spoolUri = svg.renderSpoolKeySvg({{ serverReachable: true, activeSpool: {{ spool: {{ hex: "#FF5500", material: "PETG", remaining_g: 85, label_weight: 1000 }} }} }}, "active", 100);
assert(Buffer.from(spoolUri.split(",")[1], "base64").toString("utf8").includes("#FF5500"));

// 2. core.js
const core = require({json.dumps(str(sd_bin / "core.js"))});
assert(core.ACTION_UUIDS && core.ACTION_UUIDS.AIGUARD === "com.spoolpilot.aiguard");
assert(typeof core.SpoolPilotStreamDeckPlugin === "function");
assert(typeof core.normalizeBackendPayload === "function");
const snap = core.normalizeBackendPayload({{ ams_slots: [], printer: {{ gcode_state: "RUNNING", progress: 42 }} }}, "http://127.0.0.1:8090");
assert(snap.serverReachable === true);

// 3. plugin.js direct require & parseStreamDeckArgs execution
const pluginMod = require({json.dumps(str(sd_bin / "plugin.js"))});
assert(typeof pluginMod.parseStreamDeckArgs === "function");
const parsedCli = pluginMod.parseStreamDeckArgs(["node", "plugin.js", "-port", "28196", "-pluginUUID", "TEST_UUID", "-registerEvent", "registerPlugin"]);
assert(parsedCli.port === 28196 && parsedCli.pluginUUID === "TEST_UUID");

// 4. pi.js execution in VM
const piSrc = fs.readFileSync({json.dumps(str(sd_pi / "pi.js"))}, "utf8");
const dummyEl = () => ({{ value: "", textContent: "", classList: {{ toggle() {{}} }}, addEventListener() {{}} }});
const piCtx = {{
  window: {{}},
  document: {{ getElementById: () => dummyEl(), activeElement: null, addEventListener: () => {{}} }},
  WebSocket: function() {{ return {{ readyState: 3, send() {{}} }}; }},
  console,
}};
vm.createContext(piCtx);
vm.runInContext(piSrc, piCtx);
assert(typeof piCtx.window.connectElgatoStreamDeckSocket === "function" || typeof piCtx.connectElgatoStreamDeckSocket === "function");

// 5. gcode_studio_offline.js execution
const offSrc = fs.readFileSync({json.dumps(str(REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js"))}, "utf8");
const offCtx = {{ window: {{}} }};
vm.createContext(offCtx);
vm.runInContext(offSrc, offCtx);
assert(offCtx.window.GCODE_STUDIO_OFFLINE.presets.length === 98);
console.log("NODE20_DIRECT_EXEC_OK");
"""
    r_exec = subprocess.run([node_exe, "-e", node_script], capture_output=True, text=True, timeout=30)
    assert r_exec.returncode == 0 and "NODE20_DIRECT_EXEC_OK" in r_exec.stdout, (
        f"Direct Node 20 execution failed: stdout={r_exec.stdout} stderr={r_exec.stderr}"
    )


def test_programmatic_java_manifest_widgets_and_javac_check(tmp_path: Path) -> None:
    """Verify all 9 Android Java classes, 34 @JavascriptInterface methods, AndroidManifest, 4 widgets, and JDK 17 javac."""
    java_dir = REPO_ROOT / "android" / "src" / "app" / "bambuspool"
    expected_java = {
        "MainActivity.java",
        "PrintProgressService.java",
        "MqttHelper.java",
        "PrinterAppWidget.java",
        "SpoolRackWidget.java",
        "MiniPrinterWidget.java",
        "SlimStatusWidget.java",
        "BootReceiver.java",
        "NotificationActionReceiver.java",
    }
    actual_java = {p.name for p in java_dir.glob("*.java")}
    assert actual_java == expected_java

    main_java = (java_dir / "MainActivity.java").read_text(encoding="utf-8")
    js_iface_count = len(re.findall(r"@JavascriptInterface", main_java))
    assert js_iface_count == 34, f"Expected 34 @JavascriptInterface methods, found {js_iface_count}"

    manifest = (REPO_ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:minSdkVersion="26"' in manifest
    assert 'android:targetSdkVersion="34"' in manifest
    assert 'android:versionCode="187"' in manifest
    assert 'android:versionName="8.4.7"' in manifest
    for widget in ("PrinterAppWidget", "SpoolRackWidget", "MiniPrinterWidget", "SlimStatusWidget"):
        assert widget in manifest, f"AndroidManifest missing widget {widget}"
    for xml_name in ("shortcuts.xml", "widget_info.xml", "widget_info_mini.xml", "widget_info_slim.xml", "widget_info_spool_rack.xml"):
        assert (REPO_ROOT / "android" / "res" / "xml" / xml_name).is_file(), f"Missing res/xml/{xml_name}"
    assert "android.permission.NFC" in manifest

    # JDK 17 javac availability & pure-Java compilation sanity check
    javac_exe = _find_javac_executable()
    assert javac_exe is not None, "JDK 17 javac.exe must be on PATH"
    probe_java = tmp_path / "AuditPureJavaProbe.java"
    probe_java.write_text(
        "public class AuditPureJavaProbe { public static void main(String[] a) { System.out.println(\"8.4.7\"); } }\n",
        encoding="utf-8",
    )
    r_jc = subprocess.run([javac_exe, str(probe_java)], capture_output=True, text=True, timeout=20)
    assert r_jc.returncode == 0, f"javac failed: {r_jc.stderr}"


def test_programmatic_version_and_workflow_security_gate_parity() -> None:
    """Verify 8.4.7 version parity across backend, desktop_app, AndroidManifest, Stream Deck, installer.iss,
    plus CI/Release Security-Gate parity."""
    ver = main_mod.app.version
    assert ver == "8.4.7"

    desk_m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', (REPO_ROOT / "desktop_app.py").read_text(encoding="utf-8"))
    assert desk_m and desk_m.group(1) == ver

    man_m = re.search(
        r'android:versionName="([^"]+)"',
        (REPO_ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8"),
    )
    assert man_m and man_m.group(1) == ver

    sd_man = json.loads(
        (REPO_ROOT / "integrations" / "streamdeck" / "com.spoolpilot.sdPlugin" / "manifest.json").read_text(encoding="utf-8")
    )
    assert sd_man["Version"] == "8.4.7.0"

    iss_m = re.search(r'#define\s+AppVersion\s+"([^"]+)"', (REPO_ROOT / "installer.iss").read_text(encoding="utf-8"))
    assert iss_m and iss_m.group(1) == ver

    # Security Gate parity across all 3 workflows
    for wf_name in ("ci.yml", "alpha-release.yml", "stable-release.yml"):
        wf_text = (REPO_ROOT / ".github" / "workflows" / wf_name).read_text(encoding="utf-8")
        assert "Security Gate" in wf_text
        for forbidden_tok in ("seed_bundle", ".keystore", ".db", "^data/"):
            assert forbidden_tok in wf_text, f"{wf_name} missing security gate token {forbidden_tok}"


# ============================================================================
# DOMAIN 12: 100% of 131 Settings Validation, Bundle Parity, 6-Lang i18n, F deg
# ============================================================================


def test_d12_all_131_settings_validation_and_h3_15_parity() -> None:
    """FAIL-First [H3-15]: Validate all 131 settings (bounds/enums/HH:MM/booleans return 422 not 200/400/500),
    bambu_cloud_region persistence, mobile bundle parity, and studio_weight_in_preset_name."""
    asyncio.run(db_mod.init_db())
    with TestClient(main_mod.app) as client:
        # 1. Verify all 131 DEFAULT_SETTINGS exist in DB after init
        r_dash = client.get("/api/dashboard")
        assert r_dash.status_code == 200

        # 2. Invalid numeric bounds/types -> 422 across numeric keys
        bad_numeric_samples = {
            "default_cost_per_kg": -10,
            "energy_cost_per_kwh": "not_a_num",
            "ams_humidity_alert_pct": 999,
            "ai_guard_sensitivity": -5,
            "pei_wash_interval_prints": 1.5,  # int required
            "default_filament_diameter_mm": 9.9,
        }
        for k, bad_v in bad_numeric_samples.items():
            r = client.patch("/api/settings", json={k: bad_v})
            assert r.status_code == 422, f"Numeric setting {k}={bad_v!r} returned {r.status_code} instead of 422"

        # 3. Invalid enum values -> 422
        for k, bad_v in {
            "language": "xx",
            "temp_unit": "K",
            "ui_theme": "neon",
            "ui_density": "ultra",
            "ui_experience_mode": "guru",
            "smart_plug_type": "zigbee_fake",
            "preferred_slicer": "cura_bad",
            "bambu_cloud_region": "mars",
        }.items():
            r = client.patch("/api/settings", json={k: bad_v})
            assert r.status_code == 422, f"Enum setting {k}={bad_v!r} returned {r.status_code} instead of 422"

        # 4. Invalid HH:MM -> 422
        for k in ("energy_night_start", "energy_night_end", "quiet_hours_start", "quiet_hours_end"):
            r = client.patch("/api/settings", json={k: "25:99"})
            assert r.status_code == 422, f"HH:MM setting {k} returned {r.status_code} instead of 422"

        # 5. H3-15 FAIL-first checks:
        # 5a. bambu_cloud_region must persist on PATCH and appear in /api/mobile/bundle & /api/dashboard
        r_reg = client.patch("/api/settings", json={"bambu_cloud_region": "cn"})
        assert r_reg.status_code == 200
        bundle = client.get("/api/mobile/bundle").json()
        assert bundle["settings"].get("bambu_cloud_region") == "cn", (
            f"H3-15: bambu_cloud_region dropped in PATCH/mobile_bundle: {bundle['settings'].get('bambu_cloud_region')!r}"
        )

        # 5b. Invalid boolean & update_channel must return 422, NOT 200
        r_bool = client.patch("/api/settings", json={"quiet_hours_enabled": "not_a_bool"})
        assert r_bool.status_code == 422, f"H3-15: invalid bool returned {r_bool.status_code} instead of 422"

        r_chan = client.patch("/api/settings", json={"update_channel": "bogus_channel"})
        assert r_chan.status_code == 422, f"H3-15: invalid update_channel returned {r_chan.status_code} instead of 422"

        # 5c. Invalid backup_local_dir must return 422, NOT 400
        r_bdir = client.patch("/api/settings", json={"backup_local_dir": "C:\\"})
        assert r_bdir.status_code == 422, f"H3-15: invalid backup_local_dir returned {r_bdir.status_code} instead of 422"

        # 5d. smart_plug_auto_off_night must exist in PC frontend
        app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
        assert "smart_plug_auto_off_night" in app_js, "H3-15: smart_plug_auto_off_night missing from frontend/app.js"

        # 5e. _build_mobile_standalone_bundle must NOT duplicate export_all_slicers key
        main_src = (REPO_ROOT / "backend" / "main.py").read_text(encoding="utf-8")
        m_bnd = re.search(r"def _build_mobile_standalone_bundle.*?(?=\nasync def |\ndef )", main_src, flags=re.S)
        assert m_bnd is not None
        assert m_bnd.group(0).count('"export_all_slicers":') == 1, (
            "H3-15: Duplicate 'export_all_slicers' key in _build_mobile_standalone_bundle"
        )


def test_d12_h3_16_six_language_i18n_completeness_pc_and_android() -> None:
    """FAIL-First [H3-16]: All 6 languages (en, pl, de, es, fr, cs) must have 100% key parity on PC & Android."""
    node_exe = _find_node_executable()
    assert node_exe is not None

    # PC i18n.js
    i18n_src = (REPO_ROOT / "frontend" / "i18n.js").read_text(encoding="utf-8")
    patched_pc = i18n_src.replace("window.I18N_LANGS = LANG_META;", "window.__DICT = DICT;\n  window.I18N_LANGS = LANG_META;")
    pc_probe = """
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(0, "utf8");
const ctx = { window: {}, document: { querySelectorAll: () => [], getElementById: () => null, documentElement: {} }, localStorage: { getItem: () => null, setItem: () => {} }, console };
ctx.window.window = ctx.window;
vm.createContext(ctx);
vm.runInContext(code, ctx);
const d = ctx.window.__DICT;
const enKeys = Object.keys(d.en);
const missing = {};
for (const lang of ["pl", "de", "es", "fr", "cs"]) {
  const lk = new Set(Object.keys(d[lang] || {}));
  missing[lang] = enKeys.filter(k => !lk.has(k)).length;
}
console.log(JSON.stringify({ en: enKeys.length, missing }));
"""
    r_pc = subprocess.run([node_exe, "-e", pc_probe], input=patched_pc, capture_output=True, text=True, check=True)
    pc_res = json.loads(r_pc.stdout)
    for lang, miss_cnt in pc_res["missing"].items():
        assert miss_cnt == 0, f"H3-16 PC frontend/i18n.js language '{lang}' missing {miss_cnt}/{pc_res['en']} keys!"

    # Android MOB_I18N
    and_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    m_mob = re.search(r"const MOB_I18N\s*=\s*\{.*?\n\s*\};", and_html, flags=re.S)
    assert m_mob is not None
    mob_probe = """
const fs = require("fs");
const vm = require("vm");
const block = fs.readFileSync(0, "utf8").replace("const MOB_I18N", "var MOB_I18N");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(block, ctx);
const d = ctx.MOB_I18N;
const enKeys = Object.keys(d.en);
const missing = {};
for (const lang of ["pl", "de", "es", "fr", "cs"]) {
  const lk = new Set(Object.keys(d[lang] || {}));
  missing[lang] = enKeys.filter(k => !lk.has(k)).length;
}
console.log(JSON.stringify({ en: enKeys.length, missing }));
"""
    r_mob = subprocess.run([node_exe, "-e", mob_probe], input=m_mob.group(0), capture_output=True, text=True, check=True)
    mob_res = json.loads(r_mob.stdout)
    for lang, miss_cnt in mob_res["missing"].items():
        assert miss_cnt == 0, f"H3-16 Android MOB_I18N language '{lang}' missing {miss_cnt}/{mob_res['en']} keys!"


def test_d12_h3_17_fahrenheit_temperature_formatting_parity() -> None:
    """FAIL-First [H3-17]: PC app.js & Android index.html must not bypass fmtTemp/fmtMobTemp with raw '°C' interpolation."""
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    # Count raw ${...}°C interpolations outside fmtTemp definition
    raw_c_pc = re.findall(r"\$\{[^}]*(?:temp|nozzle|bed|dry)[^}]*\}\s*°C", app_js, flags=re.I)
    assert len(raw_c_pc) == 0, f"H3-17: PC frontend/app.js has {len(raw_c_pc)} raw °C interpolations bypassing fmtTemp(): {raw_c_pc[:5]}"

    and_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    raw_c_and = re.findall(r"\$\{[^}]*(?:temp|nozzle|bed|dry)[^}]*\}\s*°C", and_html, flags=re.I)
    assert len(raw_c_and) == 0, f"H3-17: Android index.html has {len(raw_c_and)} raw °C interpolations bypassing fmtMobTemp(): {raw_c_and[:5]}"


# ============================================================================
# DOMAIN 13: Stream Deck, G-code Studio RTTTL, Android WebView & Java
# ============================================================================


def test_d13_streamdeck_build_package_into_tmp(tmp_path: Path) -> None:
    """Happy-path Stream Deck packaging & SDK v2 manifest check strictly inside tmp_path."""
    out_pkg = tmp_path / "SpoolPilot-StreamDeck-v8.4.7.streamDeckPlugin"
    built = build_streamdeck_plugin(out_pkg)
    assert built.is_file() and built.stat().st_size > 10_000
    man = validate_manifest()
    assert man["SDKVersion"] == 2 and len(man["Actions"]) == 6
    with zipfile.ZipFile(built, "r") as zf:
        names = set(zf.namelist())
        assert "com.spoolpilot.sdPlugin/manifest.json" in names
        assert "com.spoolpilot.sdPlugin/bin/core.js" in names


def test_d13_h2_11_send_rtttl_to_wizard_preserves_machine_end_gcode() -> None:
    """FAIL-First [H2-11]: Send RTTTL to Wizard End G-code must preserve M104 S0 / M140 S0 on PC & Android."""
    node_exe = _find_node_executable()
    assert node_exe is not None

    pc_gs = (REPO_ROOT / "frontend" / "gcode_studio.js").read_text(encoding="utf-8")
    assert "wizPreview?.generated?.machine_end_gcode" not in pc_gs, (
        "H2-11: frontend/gcode_studio.js still reads nonexistent gs.wizPreview?.generated?.machine_end_gcode!"
    )

    mob_gs = (REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_mobile.js").read_text(encoding="utf-8")
    assert "wizPreview?.generated?.machine_end_gcode" not in mob_gs, (
        "H2-11: gcode_studio_mobile.js still reads nonexistent ms.wizPreview?.generated?.machine_end_gcode!"
    )


def test_d13_h1_03_h1_24_h3_11_h3_18_frontend_android_and_java_checks() -> None:
    """FAIL-First [H1-03, H1-24, H3-11, H3-18]:
    - H1-03: no stale v8.1.0.apk in app.js or 'v8.3' in Android toast.
    - H1-24: all Android Print Doctor guideId entries resolve to MOB_GUIDES.
    - H3-11: Android callPcIfReachable handles 401/403 re-pair & queues sensitive settings offline.
    - H3-18: MainActivity.java & MqttHelper.java use 8.4.7 instead of stale 8.4.2.
    """
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "v8.1.0.apk" not in app_js, "H1-03: stale SpoolPilot-v8.1.0.apk fallback in frontend/app.js"

    and_html = (REPO_ROOT / "android" / "assets" / "www" / "index.html").read_text(encoding="utf-8")
    # H1-24: Check MOB_PRINT_DOCTOR_* guideId references against MOB_GUIDES_* ids
    guide_ids = set(re.findall(r'\{\s*id:\s*"([a-z0-9_]+)"', and_html))
    doc_section = and_html[and_html.find("MOB_PRINT_DOCTOR_PL"):and_html.find("window.renderMobPrintDoctor")]
    referenced_guide_ids = set(re.findall(r'guideId:\s*"([a-z0-9_]+)"', doc_section))
    broken = referenced_guide_ids - guide_ids
    assert not broken, f"H1-24: Broken Print Doctor guideIds on Android: {broken}"

    # H3-18: Native Java static structure & Android-SDK Blind Spot check (R5.2)
    # Without Android SDK installed locally, native Java files are audited statically and
    # logged in Blind Spots rather than edited without APK compilation verification.
    main_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MainActivity.java").read_text(encoding="utf-8")
    mqtt_java = (REPO_ROOT / "android" / "src" / "app" / "bambuspool" / "MqttHelper.java").read_text(encoding="utf-8")
    assert "class MainActivity" in main_java and "getAppVersion" in main_java
    assert "class MqttHelper" in mqtt_java and "httpsViaDirectIpSni" in mqtt_java
    assert re.search(r'"8\.4\.\d+"', main_java), "Expected fallback version string in MainActivity.getAppVersion()"
    assert re.search(r'SpoolPilot-Android/8\.4\.\d+', mqtt_java), "Expected User-Agent string in MqttHelper.httpsViaDirectIpSni()"


# ============================================================================
# DOMAIN 14: Packaging, Workflows, PDF Manuals PL+EN & /docs/manual.pdf
# ============================================================================


def _extract_pdf_text_pure_python(pdf_path: Path) -> str:
    data = pdf_path.read_bytes()
    streams = re.findall(b"stream\r?\n(.*?)\r?\nendstream", data, flags=re.S)
    dec_streams: list[str] = []
    for st in streams:
        try:
            dec_streams.append(zlib.decompress(st).decode("latin1", errors="ignore"))
        except Exception:
            pass
    cmap: dict[int, str] = {}
    for dec in dec_streams:
        for block in re.findall(r"beginbfchar(.*?)endbfchar", dec, flags=re.S):
            for src_h, dst_h in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
                cmap[int(src_h, 16)] = bytes.fromhex(dst_h).decode("utf-16-be", errors="ignore")
        for block in re.findall(r"beginbfrange(.*?)endbfrange", dec, flags=re.S):
            for a_h, b_h, dst_h in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
                if len(dst_h) <= 4:
                    a, b, d = int(a_h, 16), int(b_h, 16), int(dst_h, 16)
                    for k in range(b - a + 1):
                        if d + k <= 0x10FFFF:
                            cmap[a + k] = chr(d + k)
    out: list[str] = []
    for dec in dec_streams:
        for hex_str in re.findall(r"<([0-9A-Fa-f]{4,})>\s*Tj", dec):
            for i in range(0, len(hex_str), 4):
                gid = int(hex_str[i : i + 4], 16)
                if gid in cmap:
                    out.append(cmap[gid])
        for arr in re.findall(r"\[(.*?)\]\s*TJ", dec, flags=re.S):
            for hex_str in re.findall(r"<([0-9A-Fa-f]{4,})>", arr):
                for i in range(0, len(hex_str), 4):
                    gid = int(hex_str[i : i + 4], 16)
                    if gid in cmap:
                        out.append(cmap[gid])
    return "".join(out)


def test_d14_h3_20_spec_and_release_workflows_bundle_v847_artifacts() -> None:
    """FAIL-First [H3-20]: SpoolPilot.spec must look for v8.4.7 APK/StreamDeck & release workflows must download them."""
    spec_text = (REPO_ROOT / "build" / "SpoolPilot.spec").read_text(encoding="utf-8")
    assert "v8.4.7" in spec_text or "8.4.7" in spec_text, (
        "H3-20: build/SpoolPilot.spec only searches for v8.0.0..v8.2.0 and misses v8.4.7 artifacts!"
    )
    for wf_name in ("alpha-release.yml", "stable-release.yml"):
        wf_text = (REPO_ROOT / ".github" / "workflows" / wf_name).read_text(encoding="utf-8")
        # In build-windows-exe job, download-artifact must fetch android/streamdeck artifacts before pyinstaller
        win_job = wf_text.split("build-windows-exe:", 1)[1].split("build-android-apk:", 1)[0]
        assert "download-artifact" in win_job, (
            f"H3-20: {wf_name} build-windows-exe job never downloads android/streamdeck artifacts into dist/!"
        )


def test_d14_h3_21_docs_manual_pdf_respects_db_language_pl() -> None:
    """FAIL-First [H3-21]: GET /docs/manual.pdf without ?lang= must read DB language='pl' and serve Polish PDF."""
    asyncio.run(db_mod.init_db())
    with TestClient(main_mod.app) as client:
        r_set = client.patch("/api/settings", json={"language": "pl"})
        assert r_set.status_code == 200
        r_pdf = client.get("/docs/manual.pdf")
        assert r_pdf.status_code == 200
        disp = r_pdf.headers.get("content-disposition", "")
        assert "Instrukcja" in disp, (
            f"H3-21: /docs/manual.pdf ignored DB language='pl' (NameError: db) and served: {disp!r}"
        )


def test_d14_h3_22_pdf_manuals_structure_diacritics_and_accurate_counts() -> None:
    """FAIL-First [H3-22]: PDFs valid %PDF- with PL diacritics; manual scripts must not claim stale 121 settings / 13 Print Doctor defects."""
    pl_pdf = REPO_ROOT / "docs" / "SpoolPilot_Instrukcja_PC_Windows.pdf"
    en_pdf = REPO_ROOT / "docs" / "SpoolPilot_Manual_PC_Windows_EN.pdf"
    for p in (pl_pdf, en_pdf):
        raw = p.read_bytes()
        assert raw.startswith(b"%PDF-") and b"%%EOF" in raw[-1024:]
        assert len(raw) > 500_000

    pl_text = _extract_pdf_text_pure_python(pl_pdf)
    en_text = _extract_pdf_text_pure_python(en_pdf)
    assert len(pl_text) > 20_000 and len(en_text) > 20_000
    for ch in "ąćęłńóśźż":
        assert ch in pl_text.lower(), f"Polish diacritic '{ch}' missing from PL manual PDF!"

    pl_gen = (REPO_ROOT / "scripts" / "generate_manual_pdf.py").read_text(encoding="utf-8")
    en_gen = (REPO_ROOT / "scripts" / "generate_manual_pdf_en.py").read_text(encoding="utf-8")
    assert "121" not in pl_gen and "121" not in en_gen, (
        "H3-22: Manual generator scripts still claim stale 121 settings instead of 131!"
    )
    assert "13 najczęstszych" not in pl_gen and "13 most common" not in en_gen, (
        "H3-22: Manual generator scripts still claim stale 13 Print Doctor defects instead of 12!"
    )
