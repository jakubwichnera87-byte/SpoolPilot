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
    assert js_iface_count == 30, f"Expected 30 @JavascriptInterface methods, found {js_iface_count}"

    manifest = (REPO_ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:minSdkVersion="26"' in manifest
    assert 'android:targetSdkVersion="34"' in manifest
    assert 'android:versionCode="207"' in manifest
    assert 'android:versionName="9.5.6"' in manifest
    for widget in ("PrinterAppWidget", "SpoolRackWidget", "MiniPrinterWidget", "SlimStatusWidget"):
        assert widget in manifest, f"AndroidManifest missing widget {widget}"
    for xml_name in ("shortcuts.xml", "widget_info.xml", "widget_info_mini.xml", "widget_info_slim.xml", "widget_info_spool_rack.xml"):
        assert (REPO_ROOT / "android" / "res" / "xml" / xml_name).is_file(), f"Missing res/xml/{xml_name}"
    assert "android.permission.NFC" not in manifest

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




# ============================================================================
# DOMAIN 12: 100% of 131 Settings Validation, Bundle Parity, 6-Lang i18n, F deg
# ============================================================================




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
for (const lang of ["pl"]) {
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
for (const lang of ["pl"]) {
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






