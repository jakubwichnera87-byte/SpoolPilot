#!/usr/bin/env python3
"""Package the matching headless server and built PC UI. No credentials or runtime data."""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "SpoolPilot-Raspberry-Pi"


def build(output: Path, *, channel: str = "stable") -> None:
    if channel not in {"test", "stable"}:
        raise ValueError("Invalid channel")
    folder = FOLDER + ("-test" if channel == "test" else "")
    version = json.loads((ROOT / "ui/package.json").read_text())["version"]
    html = (ROOT / "frontend/dist/index.html").read_text()
    if f'MOB_BUILD_CHANNEL = "{channel}"' not in html or f'MOB_APP_VERSION = "{version}"' not in html:
        raise ValueError("Build the matching frontend before packaging")
    subprocess.run(["bash", "scripts/install_pi.sh", "--check"], cwd=ROOT, check=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    inputs = [ROOT / name for name in (
        "LICENSE", "requirements-pi.txt", "run_server.py", "docs/RASPBERRY_PI_3B.md", "docs/RASPBERRY_PI_EN.md",
        "scripts/install_pi.sh", "scripts/pi_control.py", "ui/Manrope-LICENSE.txt", "ui/fflate-LICENSE.txt",
        "ui/jsQR-LICENSE.txt", "ui/qrcode-generator-LICENSE.txt",
    )]
    inputs.extend(sorted((ROOT / "backend").rglob("*.py")))
    inputs.extend(sorted((ROOT / "assets").glob("bambuspool.*")))
    inputs.extend(sorted(f for f in (ROOT / "frontend/dist").rglob("*")
                         if f.is_file() and f.suffix in {".js", ".css", ".woff2", ".svg", ".html", ".png", ".ico"}))
    output.parent.mkdir(exist_ok=True,parents=True)
    with tarfile.open(output, "w:gz") as archive:
        for path in inputs:
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT) or not path.is_file():
                raise ValueError(f"Missing or unsafe package input {path.name}")
            info = archive.gettarinfo(str(path), arcname=f"{folder}/{path.relative_to(ROOT).as_posix()}")
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o755 if path.suffix == ".sh" else 0o644
            with path.open("rb") as src:
                archive.addfile(info, src)
        data = json.dumps({"commit_sha":revision, "channel":channel, "version": version, "variant":channel+"-pi"}).encode()
        info = tarfile.TarInfo(f"{folder}/build_info.json")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    print(output.name, output.stat().st_size, revision)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(FOLDER+".tar.gz"))
    build(parser.parse_args().output)
