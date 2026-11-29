"""Every place that embeds the app version must agree with the single source of truth: the repo-root VERSION file.

A release tag that does not match would build artifacts with the wrong names (that broke the v8.3.4 release twice),
and a stale in-app version makes the auto-updater offer the same update forever. Use scripts/bump_version.py.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_version_file_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION), VERSION


def test_backend_and_desktop_versions_match():
    assert f'FastAPI(title="SpoolPilot", version="{VERSION}"' in _read("backend/main.py")
    assert f'APP_VERSION = "{VERSION}"' in _read("desktop_app.py")
    assert f'_resolve_dist_artifact("SpoolPilot-v{VERSION}.apk"' in _read("backend/main.py")


def test_installer_android_and_streamdeck_versions_match():
    iss = _read("installer.iss")
    assert f'#define AppVersion "{VERSION}"' in iss
    assert f'#define OutputBaseFilename "SpoolPilot_Setup_v{VERSION}"' in iss
    assert f'android:versionName="{VERSION}"' in _read("android/AndroidManifest.xml")
    assert f'return "{VERSION}";' in _read("android/src/app/bambuspool/MainActivity.java")
    assert f"SpoolPilot-Android/{VERSION}" in _read("android/src/app/bambuspool/MqttHelper.java")
    assert f'getAppVersion: () => "{VERSION}"' in _read("android/assets/www/index.html")
    manifest = json.loads(_read("integrations/streamdeck/com.spoolpilot.sdPlugin/manifest.json"))
    assert manifest["Version"] == f"{VERSION}.0"
    assert f"SpoolPilot-StreamDeck-v{VERSION}.streamDeckPlugin" in _read("integrations/streamdeck/build_plugin.py")


def test_ui_and_ci_versions_match():
    assert f"v{VERSION} Universal" in _read("frontend/index.html")
    assert f'current_version || "{VERSION}"' in _read("frontend/app.js")
    assert f'app.version == "{VERSION}"' in _read(".github/workflows/ci.yml")
    assert f'version = "{VERSION}"' in _read(".github/workflows/alpha-release.yml")


def test_no_stray_previous_versions_in_versioned_files():
    """After a bump nothing in the versioned files may still name an older x.y.z of the same major.minor line,
    except the deliberate download fallbacks in backend/main.py."""
    major_minor = ".".join(VERSION.split(".")[:2])
    pat = re.compile(rf"(?<![\d.]){re.escape(major_minor)}\.(\d+)(?![\d])")
    cur_patch = int(VERSION.split(".")[2])
    for rel in ("installer.iss", "desktop_app.py", "frontend/index.html", "android/AndroidManifest.xml"):
        for m in pat.finditer(_read(rel)):
            assert int(m.group(1)) == cur_patch, f"{rel} still mentions {major_minor}.{m.group(1)}"
