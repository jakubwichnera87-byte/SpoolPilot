# Compiles & signs standalone BambuSpool-Android.apk using JDK 17 + Android SDK 34 build-tools.
param(
    [switch]$EmbedPersonalCreds = $false
)

$ErrorActionPreference = 'Stop'
$appDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$sdk = "$appDir\build_tools\android-sdk"
$androidJar = "$sdk\platforms\android-34\android.jar"
$bt = "$sdk\build-tools\34.0.0"

$jdkDir = @(
    Get-ChildItem "C:\Program Files\Microsoft\jdk-17*" -ErrorAction SilentlyContinue
    Get-ChildItem "$env:LOCALAPPDATA\Programs\Microsoft\jdk-17*" -ErrorAction SilentlyContinue
) | Select-Object -First 1 -ExpandProperty FullName

$env:JAVA_HOME = $jdkDir
$env:PATH = "$jdkDir\bin;$bt;$env:PATH"

$work = "$appDir\build\apk"
if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory -Force -Path "$work\gen", "$work\classes", "$work\dex", "$appDir\android\res\drawable", "$appDir\dist" | Out-Null

# 1. Prepare launcher icon (192x192 PNG) + seed_bundle.json (isolated clean DB by default!)
$env:PYTHONPATH = $appDir
$env:BS_EMBED_PERSONAL_CREDS = if ($EmbedPersonalCreds) { "1" } else { "0" }
if (-not $EmbedPersonalCreds) {
    New-Item -ItemType Directory -Force -Path "$work\clean_seed_db" | Out-Null
    $env:BAMBUSPOOL_DATA_DIR = "$work\clean_seed_db"
} else {
    Remove-Item Env:BAMBUSPOOL_DATA_DIR -ErrorAction SilentlyContinue
}
@'
import asyncio, json, os
from pathlib import Path
from PIL import Image
import backend.main as main_mod
from backend.main import get_mobile_standalone_bundle
from backend.recommendation_engine import build_offline_curated_recommendations
from backend.db import init_db

app_dir = Path(os.environ["PYTHONPATH"]).resolve()
im = Image.open(app_dir / "assets" / "bambuspool.png").resize((192, 192), Image.Resampling.LANCZOS)
im.save(app_dir / "android" / "res" / "drawable" / "ic_launcher.png", format="PNG")

embed_creds = os.environ.get("BS_EMBED_PERSONAL_CREDS", "0") == "1"
if not embed_creds:
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = Path(os.environ["BAMBUSPOOL_DATA_DIR"]) / "_isolated_no_bambuddy"

async def export_seed():
    await init_db()
    bundle = await get_mobile_standalone_bundle()
    if not embed_creds:
        bundle["sanitized_seed"] = True
        bundle["has_configured_printer"] = False
        bundle["active_print_filament"] = None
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
        bundle["orders"] = []
        bundle["queue"] = []
        bundle["library"] = []
        bundle["maintenance"] = []
        bundle["bookmarks"] = []
        bundle["saved_models"] = []
        bundle["lan_base_url"] = ""
        def_cost = float((bundle.get("settings") or {}).get("default_cost_per_kg") or 60.0)
        clean_off = build_offline_curated_recommendations(
            spools=[],
            prints=[],
            orders=[],
            motogodziny=0.0,
            preferred_themes_csv="",
            dismissed_keys=set(),
            default_cost_kg=def_cost,
        )
        bundle["gamification"] = clean_off["gamification"]
        bundle["taste_profile"] = clean_off["taste_profile"]
        bundle["curated_ideas"] = clean_off["smart_blueprints"]
        bundle["smart_blueprints"] = clean_off["smart_blueprints"]
    seed_path = app_dir / "android" / "assets" / "www" / "seed_bundle.json"
    seed_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    mode_lbl = "PERSONAL-CREDS" if embed_creds else "SANITIZED-DIST"
    print(f"Exported seed_bundle.json [{mode_lbl}] ({len(bundle.get('spools', []))} spools, {len(bundle.get('prints', []))} prints, {len(bundle.get('smart_blueprints', []))} blueprints)")

asyncio.run(export_seed())
'@ | & "$appDir\.venv\Scripts\python.exe" -
Remove-Item Env:BAMBUSPOOL_DATA_DIR -ErrorAction SilentlyContinue

# 2. Compile resources & link base APK + R.java via aapt2
& "$bt\aapt2.exe" compile --dir "$appDir\android\res" -o "$work\res.zip"
& "$bt\aapt2.exe" link `
    -o "$work\unaligned.apk" `
    -I "$androidJar" `
    --manifest "$appDir\android\AndroidManifest.xml" `
    -A "$appDir\android\assets" `
    --java "$work\gen" `
    --auto-add-overlay `
    "$work\res.zip"

# 3. Compile Java sources against android-34
$javaFiles = @(
    Get-ChildItem "$work\gen" -Recurse -Filter "*.java" | Select-Object -ExpandProperty FullName
    Get-ChildItem "$appDir\android\src" -Recurse -Filter "*.java" | Select-Object -ExpandProperty FullName
)
& "$jdkDir\bin\javac.exe" --release 11 -encoding UTF-8 -cp "$androidJar" -d "$work\classes" $javaFiles

# 4. Dex all compiled classes via d8
$classFiles = Get-ChildItem "$work\classes" -Recurse -Filter "*.class" | Select-Object -ExpandProperty FullName
& "$bt\d8.bat" --lib "$androidJar" --min-api 26 --output "$work\dex" $classFiles

# 5. Add classes.dex to root of unaligned.apk
@'
import os, zipfile
from pathlib import Path
work = Path(os.environ["PYTHONPATH"]).resolve() / "build" / "apk"
with zipfile.ZipFile(work / "unaligned.apk", "a", compression=zipfile.ZIP_DEFLATED) as zf:
    zf.write(work / "dex" / "classes.dex", arcname="classes.dex")
'@ | & "$appDir\.venv\Scripts\python.exe" -
if ($LASTEXITCODE -ne 0) { throw "Failed to append classes.dex to unaligned.apk" }

# 6. Align on 4-byte boundary via zipalign
& "$bt\zipalign.exe" -f -p 4 "$work\unaligned.apk" "$work\aligned.apk"

# 7. Sign APK (Scheme v1 + v2 + v3) via apksigner
$keystore = "$appDir\build_tools\bambuspool-release.keystore"
if (-not (Test-Path $keystore)) {
    & "$jdkDir\bin\keytool.exe" -genkeypair -v `
        -keystore "$keystore" `
        -storepass "bambuspool123" `
        -keypass "bambuspool123" `
        -alias "bambuspool" `
        -keyalg RSA -keysize 2048 -validity 10000 `
        -dname "CN=BambuSpool, OU=Hybrid, O=BambuSpool, L=PL, S=PL, C=PL"
}

$outApk = "$appDir\dist\BambuSpool-Android.apk"
& "$bt\apksigner.bat" sign `
    --ks "$keystore" `
    --ks-pass "pass:bambuspool123" `
    --key-pass "pass:bambuspool123" `
    --out "$outApk" `
    "$work\aligned.apk"

$verifyLines = & "$bt\apksigner.bat" verify --verbose "$outApk"
$verifyLines | Select-Object -First 8
Get-Item "$outApk" | Select-Object FullName, @{N="SizeMB";E={[math]::Round($_.Length/1MB, 2)}}
