#!/usr/bin/env python3
"""Pure-Python Linux APK builder for SpoolPilot (Android SDK 34 + JDK 17/21).

Ports all 8 steps of `build_apk.ps1` to Linux for GitHub Actions (`ubuntu-latest`)
and local cloud-VM verification:
  1. Generate sanitized `seed_bundle.json` in an isolated temp `SPOOLPILOT_DATA_DIR`
     (0 personal credentials, 0 tokens, 0 LAN IPs, 0 Gemini API keys, default `language == "en"`).
  2. `aapt2 compile` + `aapt2 link` against `platforms/android-34/android.jar`.
  3. `javac --release 11 -encoding UTF-8` on generated `R.java` + `android/src/**/*.java`.
  4. `d8 --lib android.jar --min-api 26` -> `classes.dex`.
  5. Append `classes.dex` into `unaligned.apk`.
  6. `zipalign -f -p 4`.
  7. `apksigner sign` (using provided `--keystore` or ephemeral RSA-2048 keystore in temp dir)
     + `apksigner verify --verbose`.
  8. Strict post-build integrity & zero-leak gate (`classes.dex > 10000B`, `language == "en"`,
     zero tokens/IPs/`gemini_api_key`/`AIza`).

Never leaves temporary files, keystores, or `android/assets/www/seed_bundle.json` in the repo.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent


def _find_android_sdk() -> Path:
    candidates = [
        os.environ.get("ANDROID_HOME"),
        os.environ.get("ANDROID_SDK_ROOT"),
        "/opt/android-sdk",
        "/usr/local/lib/android/sdk",
    ]
    for raw in candidates:
        if not raw:
            continue
        p = Path(raw)
        if p.is_dir() and (p / "platforms").is_dir() and (p / "build-tools").is_dir():
            return p
    raise FileNotFoundError(
        "Android SDK not found! Checked $ANDROID_HOME, $ANDROID_SDK_ROOT, "
        "/opt/android-sdk, and /usr/local/lib/android/sdk."
    )


def _build_tools_version_key(name: str) -> tuple[tuple[int, ...], int, str]:
    m = re.match(r"^(\d+(?:\.\d+)*)(.*)$", name.strip())
    if not m:
        return ((0,), 0, name)
    nums = tuple(int(x) for x in m.group(1).split("."))
    is_stable = 1 if not m.group(2) else 0
    return (nums, is_stable, name)


def _find_build_tools(sdk: Path) -> Path:
    bt_root = sdk / "build-tools"
    versions = sorted(
        [d for d in bt_root.iterdir() if d.is_dir()],
        key=lambda d: _build_tools_version_key(d.name),
        reverse=True,
    )
    for d in versions:
        ver_nums, _, _ = _build_tools_version_key(d.name)
        major = ver_nums[0] if ver_nums else 0
        if major >= 34 and (d / "d8").is_file() and (d / "aapt2").is_file():
            return d
    preferred = sdk / "build-tools" / "34.0.0"
    if preferred.is_dir():
        return preferred
    if versions:
        return versions[0]
    raise FileNotFoundError(f"No Android build-tools found under {bt_root}")


def _find_android_jar(sdk: Path) -> Path:
    jar = sdk / "platforms" / "android-34" / "android.jar"
    if jar.is_file():
        return jar
    raise FileNotFoundError(f"Android SDK 34 android.jar not found at {jar}")


def _run(cmd: list[str], *, desc: str) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(cmd, text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"{desc} failed (exit {res.returncode}):\n"
            f"Tool: {Path(cmd[0]).name}\n"
            f"STDOUT:\n{res.stdout}\n"
            f"STDERR:\n{res.stderr}"
        )
    return res


def _export_sanitized_seed_bundle(clean_data_dir: Path, seed_out_path: Path) -> None:
    """Run isolated backend DB init and export a 100% sanitized English seed_bundle.json."""
    script = r"""
import asyncio, json, os, sys
from pathlib import Path

repo_root = Path(os.environ["SPOOLPILOT_REPO_ROOT"]).resolve()
sys.path.insert(0, str(repo_root))

import backend.main as main_mod
from backend.db import init_db
from backend.main import _build_mobile_standalone_bundle

main_mod.DEFAULT_BAMBUDDY_DATA_DIR = Path(os.environ["SPOOLPILOT_DATA_DIR"]) / "_isolated_no_bambuddy"

async def export_seed():
    await init_db()
    bundle = await _build_mobile_standalone_bundle(port=8090, lang="en")
    bundle["sanitized_seed"] = True
    bundle["has_configured_printer"] = False
    bundle["active_print_filament"] = None
    bundle.pop("paired_gemini_api_key", None)
    bundle.pop("gemini_api_key", None)
    if isinstance(bundle.get("settings"), dict):
        bundle["settings"].pop("gemini_api_key", None)
        bundle["settings"]["language"] = "en"
    bundle["cloud"] = {
        "token": "",
        "email": "",
        "uid": "",
        "region": "global",
        "baseline_task_id": "0",
    }
    for pk in ("printer", "printer_config"):
        if isinstance(bundle.get(pk), dict):
            bundle[pk]["access_code"] = ""
            bundle[pk]["serial_number"] = ""
            bundle[pk]["ip_address"] = ""
    if isinstance(bundle.get("printers_list"), list):
        for p in bundle["printers_list"]:
            if isinstance(p, dict):
                p["access_code"] = ""
                p["serial_number"] = ""
                p["ip_address"] = ""
    bundle["prints"] = []
    bundle["spools"] = []
    bundle["slots"] = []
    bundle["maintenance"] = []
    bundle["lan_base_url"] = ""
    bundle["filament_shopping_list"] = {
        "items": [],
        "order_now_count": 0,
        "order_soon_count": 0,
        "total_recommended_rolls": 0,
        "estimated_total_pln": 0.0,
        "lead_days": 5,
    }
    from backend.db import get_db
    conn_c = await get_db()
    try:
        cur_c = await conn_c.execute(
            "SELECT manufacturer, material, color_name, hex_color FROM color_catalog ORDER BY manufacturer ASC, material ASC, color_name ASC"
        )
        bundle["catalog_colors"] = [
            {
                "manufacturer": r["manufacturer"],
                "material": r["material"],
                "color_name": r["color_name"],
                "hex_color": r["hex_color"],
            }
            for r in await cur_c.fetchall()
        ]
        cur_t = await conn_c.execute("SELECT name, core_weight FROM spool_catalog ORDER BY name ASC")
        bundle["spool_tares"] = [
            {"name": r["name"], "core_weight": float(r["core_weight"] or 250.0)}
            for r in await cur_t.fetchall()
        ]
    finally:
        await conn_c.close()
    out_path = Path(os.environ["SPOOLPILOT_SEED_OUT"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    print(
        f"Exported sanitized seed_bundle.json "
        f"({len(bundle['spools'])} spools, {len(bundle['prints'])} prints, "
        f"{len(bundle['catalog_colors'])} colors)"
    )

asyncio.run(export_seed())
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT)
    env["SPOOLPILOT_REPO_ROOT"] = str(REPO_ROOT)
    env["SPOOLPILOT_DATA_DIR"] = str(clean_data_dir)
    env["BAMBUSPOOL_DATA_DIR"] = str(clean_data_dir)
    env["SPOOLPILOT_SEED_OUT"] = str(seed_out_path)
    res = subprocess.run([sys.executable, "-c", script], env=env, text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"Step 1 (seed_bundle.json export) failed (exit {res.returncode}):\n"
            f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    if res.stdout.strip():
        print(res.stdout.strip())


def _read_manifest_version_name() -> str:
    manifest_path = REPO_ROOT / "android" / "AndroidManifest.xml"
    raw = manifest_path.read_text(encoding="utf-8")
    m = re.search(r'android:versionName="([^"]+)"', raw)
    return m.group(1).strip() if m else "8.4.8"


def _resolve_git_short_sha() -> str:
    env_sha = (os.environ.get("GITHUB_SHA") or "").strip()
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", env_sha):
        return env_sha[:7].lower()
    try:
        res = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--short=7", "HEAD"],
            text=True,
            capture_output=True,
            timeout=5,
        )
        cand = res.stdout.strip()
        if res.returncode == 0 and re.fullmatch(r"[0-9a-fA-F]{7,40}", cand):
            return cand[:7].lower()
    except Exception:
        pass
    return ""


def _inject_build_meta_into_staged_html(staged_html_path: Path, channel: str = "stable") -> tuple[str, str]:
    manifest_ver = _read_manifest_version_name()
    short_sha = _resolve_git_short_sha()
    norm_ch = str(channel or "").strip().lower()
    if norm_ch not in {"test", "alpha", "stable"}:
        norm_ch = "stable"
    html_src = staged_html_path.read_text(encoding="utf-8")
    updated, n_ver = re.subn(
        r'(const\s+MOB_APP_VERSION\s*=\s*[^;\n]*?)"[0-9]+\.[0-9]+\.[0-9]+[^"]*"',
        lambda m: f'{m.group(1)}"{manifest_ver}"',
        html_src,
        count=1,
    )
    updated, n_sha = re.subn(
        r'const\s+MOB_BUILD_SHA\s*=\s*"[^"]*";',
        f'const MOB_BUILD_SHA = "{short_sha}";',
        updated,
        count=1,
    )
    updated, n_ch = re.subn(
        r'const\s+MOB_BUILD_CHANNEL\s*=\s*"[^"]*";',
        f'const MOB_BUILD_CHANNEL = "{norm_ch}";',
        updated,
        count=1,
    )
    assert n_ver == 1, "Failed to inject MOB_APP_VERSION into staged assets/www/index.html!"
    assert n_sha == 1, "Failed to inject MOB_BUILD_SHA into staged assets/www/index.html!"
    assert n_ch == 1, "Failed to inject MOB_BUILD_CHANNEL into staged assets/www/index.html!"
    staged_html_path.write_text(updated, encoding="utf-8")
    return manifest_ver, short_sha


def _verify_apk_integrity_and_privacy(apk_path: Path) -> None:
    expected_ver = _read_manifest_version_name()
    with zipfile.ZipFile(apk_path, "r") as zf:
        names = set(zf.namelist())
        assert "classes.dex" in names, "CRITICAL: classes.dex missing from signed APK!"
        dex_size = zf.getinfo("classes.dex").file_size
        assert dex_size > 10000, f"CRITICAL: classes.dex unexpectedly small ({dex_size}B)!"
        assert "AndroidManifest.xml" in names, "AndroidManifest.xml missing!"
        assert "assets/www/index.html" in names, "assets/www/index.html missing!"
        assert "assets/www/seed_bundle.json" in names, "assets/www/seed_bundle.json missing!"

        raw_html = zf.read("assets/www/index.html").decode("utf-8")
        assert 'type="module"' not in raw_html, (
            "CRITICAL: ESM <script type=\"module\"> found in packaged Android assets/www/index.html (causes file:// CORS blank screen)!"
        )
        assert f'"{expected_ver}"' in raw_html, (
            f"Expected MOB_APP_VERSION '{expected_ver}' in packaged assets/www/index.html!"
        )

        raw_seed = zf.read("assets/www/seed_bundle.json").decode("utf-8")
        seed = json.loads(raw_seed)
        assert (seed.get("settings") or {}).get("language") == "en", (
            f"Expected default language 'en' in dist APK, got {(seed.get('settings') or {}).get('language')!r}"
        )
        assert not (seed.get("cloud") or {}).get("token"), "LEAK: cloud.token present in dist APK!"
        for _pk in ("printer", "printer_config"):
            _po = seed.get(_pk) or {}
            if isinstance(_po, dict):
                assert not _po.get("access_code"), f"LEAK: {_pk}.access_code present in dist APK!"
                assert not _po.get("ip_address"), f"LEAK: {_pk}.ip_address present in dist APK!"
                assert not _po.get("serial_number"), f"LEAK: {_pk}.serial_number present in dist APK!"
        for _idx, _pl in enumerate(seed.get("printers_list") or []):
            if isinstance(_pl, dict):
                assert not _pl.get("access_code"), f"LEAK: printers_list[{_idx}].access_code present in dist APK!"
                assert not _pl.get("serial_number"), f"LEAK: printers_list[{_idx}].serial_number present in dist APK!"
        assert not (seed.get("settings") or {}).get("thingiverse_api_token"), "LEAK: thingiverse_api_token in dist APK!"
        assert not (seed.get("settings") or {}).get("ntfy_topic"), "LEAK: ntfy_topic in dist APK!"
        assert not seed.get("paired_gemini_api_key") and not seed.get("gemini_api_key"), (
            "LEAK: gemini_api_key present in dist APK!"
        )
        assert not (seed.get("settings") or {}).get("gemini_api_key"), (
            "LEAK: settings.gemini_api_key present in dist APK!"
        )
        assert "AIza" not in raw_seed, "LEAK: Google API key pattern (AIza...) detected in seed_bundle.json!"
        print(f"APK_INTEGRITY_VERIFIED: classes.dex={dex_size}B, entries={len(names)}, ver={expected_ver}, leaks=0")


def build_apk_linux(
    output_apk: Path,
    *,
    keystore: Path | None = None,
    ks_pass: str | None = None,
    key_alias: str | None = None,
) -> Path:
    sdk = _find_android_sdk()
    bt = _find_build_tools(sdk)
    android_jar = _find_android_jar(sdk)

    aapt2 = str(bt / "aapt2")
    d8 = str(bt / "d8")
    zipalign = str(bt / "zipalign")
    apksigner = str(bt / "apksigner")
    javac = shutil.which("javac")
    keytool = shutil.which("keytool")
    if not javac or not keytool:
        raise FileNotFoundError("JDK tools (javac / keytool) not found on PATH!")

    print(f"Using Android SDK: {sdk} | build-tools: {bt.name} | javac: {javac}")

    repo_seed_path = REPO_ROOT / "android" / "assets" / "www" / "seed_bundle.json"
    seed_existed_before = repo_seed_path.is_file()

    with tempfile.TemporaryDirectory(prefix="spoolpilot_apk_build_") as tmp_str:
        work = Path(tmp_str)
        gen_dir = work / "gen"
        classes_dir = work / "classes"
        dex_dir = work / "dex"
        clean_db_dir = work / "clean_seed_db"
        staged_res = work / "res"
        staged_assets = work / "assets"

        for d in (gen_dir, classes_dir, dex_dir, clean_db_dir):
            d.mkdir(parents=True, exist_ok=True)

        shutil.copytree(REPO_ROOT / "android" / "res", staged_res)
        shutil.copytree(REPO_ROOT / "android" / "assets", staged_assets)

        try:
            # Step 1: Ensure 192x192 ic_launcher.png (in staged res), inject version/SHA, & export sanitized seed_bundle.json
            launcher_dst = staged_res / "drawable" / "ic_launcher.png"
            brand_src = REPO_ROOT / "assets" / "bambuspool.png"
            if brand_src.is_file():
                launcher_dst.parent.mkdir(parents=True, exist_ok=True)
                Image.open(brand_src).resize((192, 192), Image.Resampling.LANCZOS).save(launcher_dst, format="PNG")

            staged_html = staged_assets / "www" / "index.html"
            apk_channel = "alpha" if "alpha" in output_apk.name.lower() else "stable"
            if output_apk.name.lower() == "spoolpilot-test.apk":
                apk_channel = "test"
            inj_ver, inj_sha = _inject_build_meta_into_staged_html(staged_html, channel=apk_channel)
            print(f"Injected build metadata into staged index.html: MOB_APP_VERSION={inj_ver!r}, MOB_BUILD_SHA={inj_sha!r}, MOB_BUILD_CHANNEL={apk_channel!r}")

            staged_seed = staged_assets / "www" / "seed_bundle.json"
            _export_sanitized_seed_bundle(clean_db_dir, staged_seed)

            # Step 2: aapt2 compile + link
            res_zip = work / "res.zip"
            unaligned_apk = work / "unaligned.apk"
            _run([aapt2, "compile", "--dir", str(staged_res), "-o", str(res_zip)], desc="Step 2a (aapt2 compile)")
            _run(
                [
                    aapt2,
                    "link",
                    "-o",
                    str(unaligned_apk),
                    "-I",
                    str(android_jar),
                    "--manifest",
                    str(REPO_ROOT / "android" / "AndroidManifest.xml"),
                    "-A",
                    str(staged_assets),
                    "--java",
                    str(gen_dir),
                    "--auto-add-overlay",
                    str(res_zip),
                ],
                desc="Step 2b (aapt2 link)",
            )

            # Step 3: Generate CI-only BuildFlags.java (WebView debugging is STRICTLY forbidden on release-signed APKs)
            webview_debug_flag = str(os.environ.get("SPOOLPILOT_WEBVIEW_DEBUG", "")).strip().lower() in (
                "1",
                "true",
                "yes",
                "on",
            )
            if webview_debug_flag and keystore is not None:
                raise RuntimeError(
                    "SECURITY GUARD: SPOOLPILOT_WEBVIEW_DEBUG=1 is forbidden when signing with a production keystore!"
                )
            bf_dir = gen_dir / "app" / "bambuspool"
            bf_dir.mkdir(parents=True, exist_ok=True)
            (bf_dir / "BuildFlags.java").write_text(
                "package app.bambuspool;\n"
                "public final class BuildFlags {\n"
                f"    public static final boolean WEBVIEW_DEBUG = {'true' if webview_debug_flag else 'false'};\n"
                "}\n",
                encoding="utf-8",
            )
            print(f"Generated BuildFlags.java: WEBVIEW_DEBUG={webview_debug_flag}")

            # Step 3b: javac --release 11
            java_files = sorted(
                [str(p) for p in gen_dir.rglob("*.java")]
                + [str(p) for p in (REPO_ROOT / "android" / "src").rglob("*.java")]
            )
            assert java_files, "No Java source files found to compile!"
            _run(
                [
                    javac,
                    "--release",
                    "11",
                    "-encoding",
                    "UTF-8",
                    "-cp",
                    str(android_jar),
                    "-d",
                    str(classes_dir),
                    *java_files,
                ],
                desc="Step 3 (javac)",
            )

            # Step 4: d8 -> classes.dex
            class_files = sorted(str(p) for p in classes_dir.rglob("*.class"))
            assert class_files, "No compiled .class files found!"
            _run(
                [d8, "--lib", str(android_jar), "--min-api", "26", "--output", str(dex_dir), *class_files],
                desc="Step 4 (d8)",
            )
            dex_file = dex_dir / "classes.dex"
            assert dex_file.is_file() and dex_file.stat().st_size > 4096, "classes.dex missing or too small!"

            # Step 5: Append classes.dex to unaligned.apk
            with zipfile.ZipFile(unaligned_apk, "a", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(dex_file, arcname="classes.dex")

            # Step 6: zipalign -f -p 4
            aligned_apk = work / "aligned.apk"
            _run([zipalign, "-f", "-p", "4", str(unaligned_apk), str(aligned_apk)], desc="Step 6 (zipalign)")

            # Step 7: apksigner sign + verify (ephemeral keystore in temp dir if none supplied)
            if keystore is not None:
                ks_path = keystore
                if not ks_path.is_file():
                    raise FileNotFoundError(f"Provided keystore does not exist: {ks_path}")
                effective_pass = ks_pass or "spoolpilot-alpha"
                effective_alias = key_alias or "spoolpilot"
            else:
                ks_path = work / "ephemeral-alpha.keystore"
                effective_pass = "spoolpilot-alpha-ephemeral"
                effective_alias = "spoolpilot-alpha"
                _run(
                    [
                        keytool,
                        "-genkeypair",
                        "-keystore",
                        str(ks_path),
                        "-storepass",
                        effective_pass,
                        "-keypass",
                        effective_pass,
                        "-alias",
                        effective_alias,
                        "-keyalg",
                        "RSA",
                        "-keysize",
                        "2048",
                        "-validity",
                        "365",
                        "-dname",
                        "CN=SpoolPilot Alpha, OU=CI, O=SpoolPilot, L=Cloud, S=Cloud, C=US",
                    ],
                    desc="Step 7a (keytool ephemeral alpha keystore)",
                )

            output_apk = output_apk.resolve()
            output_apk.parent.mkdir(parents=True, exist_ok=True)
            sign_cmd = [
                apksigner,
                "sign",
                "--ks",
                str(ks_path),
                "--ks-pass",
                f"pass:{effective_pass}",
                "--key-pass",
                f"pass:{effective_pass}",
                "--out",
                str(output_apk),
            ]
            if effective_alias:
                sign_cmd.extend(["--ks-key-alias", effective_alias])
            sign_cmd.append(str(aligned_apk))
            _run(sign_cmd, desc="Step 7b (apksigner sign)")

            verify_res = _run([apksigner, "verify", "--verbose", str(output_apk)], desc="Step 7c (apksigner verify)")
            for line in verify_res.stdout.splitlines()[:6]:
                print(f"  {line}")

            # Step 8: Post-build integrity & zero-leak gate
            _verify_apk_integrity_and_privacy(output_apk)
            size_mb = round(output_apk.stat().st_size / (1024 * 1024), 2)
            print(f"Built & verified signed APK: {output_apk} ({size_mb} MB)")
            return output_apk
        finally:
            if not seed_existed_before and repo_seed_path.is_file():
                repo_seed_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & sign SpoolPilot Android APK on Linux (SDK 34).")
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "dist" / "SpoolPilot-alpha.apk",
        help="Output APK path (default: dist/SpoolPilot-alpha.apk)",
    )
    parser.add_argument("--keystore", type=Path, default=None, help="Optional path to JKS/PKCS12 keystore")
    parser.add_argument("--ks-pass", type=str, default=None, help="Keystore password (when --keystore is provided)")
    parser.add_argument("--key-alias", type=str, default=None, help="Key alias (when --keystore is provided)")
    args = parser.parse_args()

    build_apk_linux(
        output_apk=args.output,
        keystore=args.keystore,
        ks_pass=args.ks_pass,
        key_alias=args.key_alias,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
