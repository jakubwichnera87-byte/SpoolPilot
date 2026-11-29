#!/usr/bin/env python3
"""Bump the SpoolPilot version everywhere in one go.

Usage:  python scripts/bump_version.py 8.4.0

`VERSION` (repo root) is the single source of truth. This script rewrites every place that embeds the version
(backend, desktop app, PC UI, translations, installer, Android, Stream Deck plugin, CI workflows, README, tests),
increments the Android versionCode, and prepends the new artifact names to the download fallback lists.
`tests/test_version_consistency.py` fails CI if any of these places disagree with `VERSION`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Files whose every occurrence of the old version string must become the new one.
VERSION_FILES = [
    ".github/workflows/alpha-release.yml",
    ".github/workflows/ci.yml",
    ".github/workflows/stable-release.yml",
    "Publikuj-Na-GitHub.ps1",
    "README.md",
    "android/AndroidManifest.xml",
    "android/assets/www/index.html",
    "android/src/app/bambuspool/MainActivity.java",
    "android/src/app/bambuspool/MqttHelper.java",
    "desktop_app.py",
    "frontend/app.js",
    "frontend/i18n.js",
    "frontend/index.html",
    "installer.iss",
    "integrations/streamdeck/build_plugin.py",
    "integrations/streamdeck/com.spoolpilot.sdPlugin/manifest.json",
    "scripts/build_apk_linux.py",
    "tests/test_qr_pairing_and_rebrand.py",
    "tests/test_v811_multivendor_and_audit.py",
    "tests/test_v81_streamdeck_plugin.py",
]
VERSION_CODE_FILES = ["android/AndroidManifest.xml", "tests/test_qr_pairing_and_rebrand.py"]
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not SEMVER.match(argv[1]):
        print(__doc__)
        return 2
    new = argv[1]
    old = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if old == new:
        print(f"Already at {new}")
        return 0
    old_re = re.escape(old)

    for rel in VERSION_FILES:
        p = ROOT / rel
        txt = p.read_text(encoding="utf-8")
        if old not in txt:
            print(f"!! {rel}: old version {old} not found (check tests/test_version_consistency.py)")
            return 1
        p.write_text(re.sub(rf"(?<![\d.]){old_re}(?![\d])", new, txt), encoding="utf-8")

    # backend/main.py: app version + keep the previous artifact as a download fallback.
    main_py = ROOT / "backend/main.py"
    txt = main_py.read_text(encoding="utf-8")
    txt = txt.replace(f'version="{old}"', f'version="{new}"')
    txt = re.sub(
        rf'_resolve_dist_artifact\("([^"]*?)v{old_re}([^"]*)"',
        lambda m: f'_resolve_dist_artifact("{m.group(1)}v{new}{m.group(2)}", "{m.group(1)}v{old}{m.group(2)}"',
        txt,
    )
    txt = re.sub(rf'filename="([^"]*?)v{old_re}([^"]*)"', rf'filename="\g<1>v{new}\g<2>"', txt)
    main_py.write_text(txt, encoding="utf-8")

    # Android versionCode +1 (manifest and the test that pins it).
    manifest = (ROOT / "android/AndroidManifest.xml").read_text(encoding="utf-8")
    code = int(re.search(r'android:versionCode="(\d+)"', manifest).group(1))
    for rel in VERSION_CODE_FILES:
        p = ROOT / rel
        p.write_text(p.read_text(encoding="utf-8").replace(f'android:versionCode="{code}"', f'android:versionCode="{code + 1}"'), encoding="utf-8")

    (ROOT / "VERSION").write_text(new + "\n", encoding="utf-8")
    print(f"Bumped {old} -> {new} (Android versionCode {code} -> {code + 1}). Add docs/releases/v{new}.md for release notes.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
