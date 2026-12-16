"""Build the separate, locally signed SpoolPilot TEST application without altering production sources."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist/SpoolPilot-test.apk"
    out.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["GITHUB_SHA"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    env["SPOOLPILOT_WEBVIEW_DEBUG"] = "0"
    with tempfile.TemporaryDirectory(prefix="sp-test-") as tmp:
        stage = Path(tmp)
        for folder in ("android", "assets", "backend"):
            shutil.copytree(ROOT / folder, stage / folder,
                            ignore=shutil.ignore_patterns("__pycache__", "seed_bundle.json", "*.db", "*.keystore", "*.jks"))
        builder = stage / "scripts/build_apk_linux.py"
        builder.parent.mkdir()
        shutil.copyfile(ROOT / "scripts" / builder.name, builder)
        # Keep the application ID, Java package, shortcuts, widgets and file provider consistent.
        for path in [builder, *stage.glob("android/**/*.xml"), *stage.glob("android/src/**/*.java")]:
            raw = path.read_text(encoding="utf-8")
            raw = raw.replace("app.bambuspool", "app.bambuspool.test")
            raw = raw.replace('name="app_name">SpoolPilot<', 'name="app_name">SpoolPilot TEST<')
            path.write_text(raw, encoding="utf-8")
        artifact = stage / "dist/SpoolPilot-test-alpha.apk"
        artifact.parent.mkdir()
        subprocess.run([sys.executable, str(builder), "--output", str(artifact)], cwd=stage, env=env, check=True)
        shutil.copyfile(artifact, out)


if __name__ == "__main__":
    main()
