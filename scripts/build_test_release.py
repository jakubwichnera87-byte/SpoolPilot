"""Assemble the TEST release from a clean checkout after the dual Vite build.

The portable Windows runtime is unchanged from the verified TEST 10.0.3 release.
Only the runtime, launch scripts and Windows instructions are reused from it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import zipfile

from build_pi_bundle import build as build_pi

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_SHA = "fc2345d92cafc6e8ebb91953e8d1866d4d2aec460085f0564d611d7344df98a8"
WINDOWS = "SpoolPilot-Windows-x64-test.zip"
PREFIX = "SpoolPilot-test/"
WEB = ROOT / "frontend/dist"


def digest(path: Path) -> str:
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def build_windows(runtime: Path, output: Path, version: str, revision: str) -> None:
    if digest(runtime) != RUNTIME_SHA:
        raise ValueError("Unexpected TEST 10.0.3 runtime checksum")
    files = git("ls-files", "backend", "assets", "LICENSE", "desktop_app.py", "run_server.py",
                "ui/Manrope-LICENSE.txt", "ui/fflate-LICENSE.txt").splitlines()
    with zipfile.ZipFile(runtime) as base, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as dst:
        for name in base.namelist():
            if name.startswith(PREFIX + "runtime/") or name in {
                PREFIX + "Start-SpoolPilot-test.cmd", PREFIX + "Start-Web.cmd", PREFIX + "README-PL.txt"
            }:
                dst.writestr(name, base.read(name))
        for name in files:
            if name == "LICENSE" or Path(name).suffix in {".py", ".png", ".ico", ".txt"}:
                dst.write(ROOT / name, PREFIX + name)
        for file in sorted(WEB.rglob("*")):
            if file.is_file():
                dst.write(file, PREFIX + file.relative_to(ROOT).as_posix())
        dst.writestr(PREFIX + "build_info.json", json.dumps({
            "version": version, "channel": "test", "commit_sha": revision,
        }))
    with zipfile.ZipFile(output) as package:
        if package.testzip() is not None or not package.read(PREFIX + "runtime/python.exe").startswith(b"MZ"):
            raise ValueError("Invalid portable Windows archive")


def assemble(runtime: Path, out: Path) -> None:
    version = json.loads((ROOT / "ui/package.json").read_text())["version"]
    revision = git("rev-parse", "HEAD")
    if git("status", "--porcelain", "--untracked-files=normal", "--", ".", ":(exclude)android/assets/www/index.html"):
        raise ValueError("Build from a clean checkout, with runtime and output outside the checkout")
    if out.exists() and any(out.iterdir()):
        raise ValueError("Choose an empty release directory")
    out.mkdir(exist_ok=True, parents=True)
    index = WEB / "index.html"
    raw = index.read_text(encoding="utf-8")
    if f'MOB_APP_VERSION = "{version}"' not in raw or 'MOB_BUILD_CHANNEL = "stable"' not in raw:
        raise ValueError("Rebuild the unmodified frontend first")
    if 'MOB_BUILD_SHA = "dev"' not in raw:
        raise ValueError("Expected a fresh Vite build")
    test_ui = raw.replace('MOB_BUILD_CHANNEL = "stable"', 'MOB_BUILD_CHANNEL = "test"')
    stamped = test_ui.replace('MOB_BUILD_SHA = "dev"', f'MOB_BUILD_SHA = "{revision[:7]}"')
    index.write_text(stamped, encoding="utf-8")
    try:
        build_windows(runtime, out / WINDOWS, version, revision)
        build_pi(out / "SpoolPilot-Raspberry-Pi-test.tar.gz", channel="test")
        with tarfile.open(out / "SpoolPilot-webui-test.tar.gz", "w:gz") as web:
            web.add(WEB, arcname=".")
    finally:
        index.write_text(raw, encoding="utf-8")
    subprocess.run([sys.executable, "scripts/build_test_apk.py", str(out / "SpoolPilot-test.apk")],
                   cwd=ROOT, check=True)
    git("archive", "--format=zip", "--prefix=" + PREFIX, "-o", str(out / "SpoolPilot-test-source.zip"), "HEAD")
    shutil.copyfile(ROOT / "docs/RASPBERRY_PI_3B.md", out / "Raspberry-Pi.md")
    shutil.copyfile(ROOT / f"docs/releases/v{version}.md", out / "Raport.md")
    sums = "".join(f"{digest(path)}  {path.name}\n" for path in sorted(out.iterdir()))
    (out / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
    print(f"TEST {version} {revision}\n{sums}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path, help="Original TEST 10.0.3 Windows ZIP")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    assemble(args.runtime.resolve(), args.output.resolve())
