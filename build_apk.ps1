# Compiles & signs standalone SpoolPilot APK using JDK 17 + Android SDK 34 build-tools.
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

if (-not $jdkDir -or -not (Test-Path "$jdkDir\bin\javac.exe")) {
    throw "JDK 17 not found! Install Microsoft OpenJDK 17."
}
if (-not (Test-Path $androidJar)) {
    throw "Android SDK 34 android.jar not found at $androidJar"
}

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
    $env:SPOOLPILOT_DATA_DIR = "$work\clean_seed_db"
    $env:BAMBUSPOOL_DATA_DIR = "$work\clean_seed_db"
} else {
    Remove-Item Env:SPOOLPILOT_DATA_DIR -ErrorAction SilentlyContinue
    Remove-Item Env:BAMBUSPOOL_DATA_DIR -ErrorAction SilentlyContinue
}
@'
import asyncio, json, os
from pathlib import Path
from PIL import Image
import backend.main as main_mod
from backend.main import _build_mobile_standalone_bundle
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
    bundle = await _build_mobile_standalone_bundle(port=8090, lang="en")
    if not embed_creds:
        bundle["sanitized_seed"] = True
        bundle["has_configured_printer"] = False
        bundle["active_print_filament"] = None
        bundle.pop("paired_gemini_api_key", None)
        bundle.pop("gemini_api_key", None)
        if isinstance(bundle.get("settings"), dict):
            bundle["settings"].pop("gemini_api_key", None)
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
            lang="en",
        )
        if isinstance(bundle.get("settings"), dict):
            bundle["settings"]["language"] = "en"
        bundle["gamification"] = clean_off["gamification"]
        bundle["taste_profile"] = clean_off["taste_profile"]
        bundle["curated_ideas"] = clean_off["smart_blueprints"]
        bundle["smart_blueprints"] = clean_off["smart_blueprints"]
        bundle["filament_shopping_list"] = {
            "items": [],
            "order_now_count": 0,
            "order_soon_count": 0,
            "total_recommended_rolls": 0,
            "estimated_total_pln": 0.0,
            "lead_days": 5,
        }
    seed_path = app_dir / "android" / "assets" / "www" / "seed_bundle.json"
    seed_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    mode_lbl = "PERSONAL-CREDS" if embed_creds else "SANITIZED-DIST"
    print(f"Exported seed_bundle.json [{mode_lbl}] ({len(bundle.get('spools', []))} spools, {len(bundle.get('prints', []))} prints, {len(bundle.get('smart_blueprints', []))} blueprints)")

asyncio.run(export_seed())
'@ | & "$appDir\.venv\Scripts\python.exe" -
$step1Exit = $LASTEXITCODE
Remove-Item Env:SPOOLPILOT_DATA_DIR -ErrorAction SilentlyContinue
Remove-Item Env:BAMBUSPOOL_DATA_DIR -ErrorAction SilentlyContinue
if ($step1Exit -ne 0) { throw "Step 1 failed: seed_bundle.json export exited with code $step1Exit" }

# 2. Compile resources & link base APK + R.java via aapt2
& "$bt\aapt2.exe" compile --dir "$appDir\android\res" -o "$work\res.zip"
if ($LASTEXITCODE -ne 0) { throw "Step 2a failed: aapt2 compile exited with code $LASTEXITCODE" }

& "$bt\aapt2.exe" link `
    -o "$work\unaligned.apk" `
    -I "$androidJar" `
    --manifest "$appDir\android\AndroidManifest.xml" `
    -A "$appDir\android\assets" `
    --java "$work\gen" `
    --auto-add-overlay `
    "$work\res.zip"
if ($LASTEXITCODE -ne 0) { throw "Step 2b failed: aapt2 link exited with code $LASTEXITCODE" }

# 3. Compile Java sources against android-34
$javaFiles = @(
    Get-ChildItem "$work\gen" -Recurse -Filter "*.java" | Select-Object -ExpandProperty FullName
    Get-ChildItem "$appDir\android\src" -Recurse -Filter "*.java" | Select-Object -ExpandProperty FullName
)
& "$jdkDir\bin\javac.exe" --release 11 -encoding UTF-8 -cp "$androidJar" -d "$work\classes" $javaFiles
if ($LASTEXITCODE -ne 0) { throw "Step 3 failed: javac exited with code $LASTEXITCODE" }

# 4. Dex all compiled classes via d8
$classFiles = Get-ChildItem "$work\classes" -Recurse -Filter "*.class" | Select-Object -ExpandProperty FullName
& "$bt\d8.bat" --lib "$androidJar" --min-api 26 --output "$work\dex" $classFiles
if ($LASTEXITCODE -ne 0) { throw "Step 4 failed: d8 exited with code $LASTEXITCODE" }
if (-not (Test-Path "$work\dex\classes.dex")) { throw "Step 4 failed: classes.dex was not generated!" }

# 5. Add classes.dex to root of unaligned.apk
@'
import os, zipfile
from pathlib import Path
work = Path(os.environ["PYTHONPATH"]).resolve() / "build" / "apk"
dex_file = work / "dex" / "classes.dex"
assert dex_file.is_file() and dex_file.stat().st_size > 4096, "classes.dex missing or too small"
with zipfile.ZipFile(work / "unaligned.apk", "a", compression=zipfile.ZIP_DEFLATED) as zf:
    zf.write(dex_file, arcname="classes.dex")
'@ | & "$appDir\.venv\Scripts\python.exe" -
if ($LASTEXITCODE -ne 0) { throw "Step 5 failed: appending classes.dex to unaligned.apk exited with code $LASTEXITCODE" }

# 6. Align on 4-byte boundary via zipalign
& "$bt\zipalign.exe" -f -p 4 "$work\unaligned.apk" "$work\aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "Step 6 failed: zipalign exited with code $LASTEXITCODE" }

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
    if ($LASTEXITCODE -ne 0) { throw "Step 7a failed: keytool exited with code $LASTEXITCODE" }
}

$manifestText = Get-Content "$appDir\android\AndroidManifest.xml" -Raw
$appVersion = if ($manifestText -match 'android:versionName="([^"]+)"') { $Matches[1] } else { "8.4.1" }
$outApk = "$appDir\dist\SpoolPilot-v$appVersion.apk"
& "$bt\apksigner.bat" sign `
    --ks "$keystore" `
    --ks-pass "pass:bambuspool123" `
    --key-pass "pass:bambuspool123" `
    --out "$outApk" `
    "$work\aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "Step 7b failed: apksigner sign exited with code $LASTEXITCODE" }
Copy-Item -Path "$outApk" -Destination "$appDir\dist\BambuSpool-Android.apk" -Force

$verifyLines = & "$bt\apksigner.bat" verify --verbose "$outApk"
if ($LASTEXITCODE -ne 0) { throw "Step 7c failed: apksigner verify failed with code $LASTEXITCODE" }
$verifyLines | Select-Object -First 8

# 8. Final structural & privacy assertion on signed APK (classes.dex + sanitized seed_bundle.json + ZERO gemini_api_key!)
$env:BS_VERIFY_APK_PATH = $outApk
@'
import json, os, zipfile
from pathlib import Path
apk_path = Path(os.environ["BS_VERIFY_APK_PATH"]).resolve()
embed_creds = os.environ.get("BS_EMBED_PERSONAL_CREDS", "0") == "1"
with zipfile.ZipFile(apk_path, "r") as zf:
    names = set(zf.namelist())
    assert "classes.dex" in names, "CRITICAL: classes.dex missing from signed APK!"
    dex_sz = zf.getinfo("classes.dex").file_size
    assert dex_sz > 10000, "CRITICAL: classes.dex unexpectedly small!"
    assert "AndroidManifest.xml" in names, "AndroidManifest.xml missing!"
    assert "assets/www/index.html" in names, "assets/www/index.html missing!"
    assert "assets/www/seed_bundle.json" in names, "assets/www/seed_bundle.json missing!"
    if not embed_creds:
        raw_seed = zf.read("assets/www/seed_bundle.json").decode("utf-8")
        seed = json.loads(raw_seed)
        assert (seed.get("settings") or {}).get("language") == "en", "Expected default language 'en' in dist APK!"
        assert not (seed.get("cloud") or {}).get("token"), "LEAK: cloud.token present in dist APK!"
        assert not (seed.get("printer") or {}).get("access_code"), "LEAK: printer.access_code present in dist APK!"
        assert not (seed.get("printer") or {}).get("ip_address"), "LEAK: printer.ip_address present in dist APK!"
        assert not (seed.get("printer") or {}).get("serial_number"), "LEAK: printer.serial_number present in dist APK!"
        assert not seed.get("paired_gemini_api_key") and not seed.get("gemini_api_key"), "LEAK: gemini_api_key present in dist APK!"
        assert not (seed.get("settings") or {}).get("gemini_api_key"), "LEAK: settings.gemini_api_key present in dist APK!"
        assert "AIza" not in raw_seed, "LEAK: Google API key pattern (AIza...) detected in dist APK seed_bundle.json!"
print(f"APK_INTEGRITY_VERIFIED: classes.dex={dex_sz}B, entries={len(names)}")
'@ | & "$appDir\.venv\Scripts\python.exe" -
$step8Exit = $LASTEXITCODE
Remove-Item Env:BS_VERIFY_APK_PATH -ErrorAction SilentlyContinue
Remove-Item "$appDir\android\assets\www\seed_bundle.json" -Force -ErrorAction SilentlyContinue
if ($step8Exit -ne 0) { throw "Step 8 failed: final APK integrity/privacy assertion failed!" }

Get-Item "$outApk" | Select-Object FullName, @{N="SizeMB";E={[math]::Round($_.Length/1MB, 2)}}
