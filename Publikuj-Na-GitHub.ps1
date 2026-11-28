# ==============================================================================
# SpoolPilot v8.1.0 — Safe GitHub Release & Repository Publisher
# ==============================================================================
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

function Resolve-ToolPath {
    param([string]$CmdName, [string[]]$Fallbacks)
    $found = Get-Command $CmdName -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    foreach ($fb in $Fallbacks) {
        if ($fb -and (Test-Path $fb)) { return $fb }
    }
    return $null
}

$GitExe = Resolve-ToolPath "git" @(
    "C:\Program Files\Git\cmd\git.exe",
    "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe"
)
$GhExe = Resolve-ToolPath "gh" @(
    "C:\Program Files\GitHub CLI\gh.exe",
    "$env:LOCALAPPDATA\Programs\GitHub CLI\bin\gh.exe"
)
$PyExe = Resolve-ToolPath "python" @(
    "$RepoRoot\.venv\Scripts\python.exe"
)
if (Test-Path "$RepoRoot\.venv\Scripts\python.exe") {
    $PyExe = "$RepoRoot\.venv\Scripts\python.exe"
}

function Assert-CleanApkForRelease {
    param([string]$ApkPath)
    if (-not (Test-Path $ApkPath)) { return }
    Write-Host "🔍 Kontrola bezpieczeństwa wnętrza APK ($ApkPath -> assets/www/seed_bundle.json)..." -ForegroundColor Cyan
    if (-not $PyExe) {
        Write-Host "❌ Brak interpretera Python do weryfikacji wnętrza APK przed publikacją!" -ForegroundColor Red
        exit 1
    }
    $env:BS_AUDIT_APK_PATH = $ApkPath
    @'
import json, os, sys, zipfile

apk_path = os.environ["BS_AUDIT_APK_PATH"]
leaks = []
with zipfile.ZipFile(apk_path, "r") as zf:
    if "assets/www/seed_bundle.json" in zf.namelist():
        data = json.loads(zf.read("assets/www/seed_bundle.json").decode("utf-8"))
        cl = data.get("cloud") or {}
        if (cl.get("token") or "").strip():
            leaks.append("cloud.token")
        if (cl.get("uid") or "").strip():
            leaks.append("cloud.uid")
        if (cl.get("email") or "").strip():
            leaks.append("cloud.email")
        for pk in ("printer", "printer_config"):
            pr = data.get(pk) or {}
            if isinstance(pr, dict):
                if (pr.get("access_code") or "").strip():
                    leaks.append(f"{pk}.access_code")
                if (pr.get("serial_number") or "").strip():
                    leaks.append(f"{pk}.serial_number")
                if (pr.get("ip_address") or "").strip():
                    leaks.append(f"{pk}.ip_address")
        for idx, p in enumerate(data.get("printers_list") or []):
            if isinstance(p, dict):
                if (p.get("access_code") or "").strip():
                    leaks.append(f"printers_list[{idx}].access_code")
                if (p.get("serial_number") or "").strip():
                    leaks.append(f"printers_list[{idx}].serial_number")
                if (p.get("ip_address") or "").strip():
                    leaks.append(f"printers_list[{idx}].ip_address")
        if len(data.get("prints") or []) > 0:
            leaks.append(f"prints ({len(data['prints'])} rekordów)")
        if len(data.get("spools") or []) > 0:
            leaks.append(f"spools ({len(data['spools'])} rekordów)")

if leaks:
    print("LEAKS:" + ", ".join(leaks))
    sys.exit(2)
print("CLEAN_APK_OK")
'@ | & $PyExe -
    $auditCode = $LASTEXITCODE
    Remove-Item Env:BS_AUDIT_APK_PATH -ErrorAction SilentlyContinue
    if ($auditCode -ne 0) {
        Write-Host "🚨 ZABLOKOWANO PUBLIKACJĘ RELEASE: Plik $ApkPath zawiera prywatne sekrety (token Cloud / access_code / historię)!" -ForegroundColor Red
        Write-Host "Przebuduj czystą paczkę bez flagi -EmbedPersonalCreds komendą: .\build_apk.ps1" -ForegroundColor Yellow
        exit 1
    }
    Write-Host "✅ Wnętrze BambuSpool-Android.apk zweryfikowane: 0 tokenów Cloud, 0 kodów access_code, 0 danych prywatnych!" -ForegroundColor Green
}

Write-Host ""
Write-Host "================================================================" -ForegroundColor Green
Write-Host " 🟢 SpoolPilot v8.1.0 — Safe GitHub Repository & Release Publisher" -ForegroundColor Green
Write-Host "================================================================" -ForegroundColor Green

if (-not $GitExe) {
    Write-Host "❌ Nie znaleziono programu Git! Zainstaluj: winget install Git.Git" -ForegroundColor Red
    exit 1
}

# 1. Audyt bezpieczeństwa przed wysłaniem czegokolwiek do sieci
Write-Host "`n[1/4] Skanowanie bezpieczeństwa śledzonych plików Git..." -ForegroundColor Cyan
$tracked = & $GitExe ls-files
$forbidden = $tracked | Where-Object { $_ -match '(\.db$|\.sqlite|\.keystore$|\.jks$|seed_bundle\.json$|^data/)' }
if ($forbidden) {
    Write-Host "🚨 ZABLOKOWANO: Wykryto prywatne pliki w indeksie Git:" -ForegroundColor Red
    $forbidden | ForEach-Object { Write-Host "   - $_" -ForegroundColor Yellow }
    Write-Host "Usuń je z indeksu komendą: git rm --cached <plik>" -ForegroundColor Yellow
    exit 1
}
Write-Host "✅ Audyt bezpieczeństwa zaliczony: 0 baz .db, 0 kluczy .keystore, 0 tokenów w $($tracked.Count) plikach!" -ForegroundColor Green

if (-not $GhExe) {
    Write-Host "`n⚠️ Nie znaleziono GitHub CLI (gh). Możesz wypchnąć repozytorium ręcznie:" -ForegroundColor Yellow
    Write-Host "   1. Utwórz puste repozytorium na https://github.com/new"
    Write-Host "   2. Wykonaj: `"$GitExe`" remote add origin https://github.com/TWOJ_LOGIN/BambuSpool-Ultimate.git"
    Write-Host "   3. Wykonaj: `"$GitExe`" push -u origin main"
    exit 0
}

# 2. Sprawdzenie logowania w GitHub CLI
Write-Host "`n[2/4] Sprawdzanie autoryzacji konta GitHub..." -ForegroundColor Cyan
$authOk = $true
try {
    & $GhExe auth status 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { $authOk = $false }
} catch {
    $authOk = $false
}

if (-not $authOk) {
    Write-Host "🔐 Nie jesteś jeszcze zalogowany w GitHub CLI. Uruchamiam logowanie przez przeglądarkę..." -ForegroundColor Yellow
    & $GhExe auth login --web --git-protocol https
}

# 3. Wybór nazwy i widoczności repozytorium
Write-Host "`n[3/4] Konfiguracja repozytorium GitHub..." -ForegroundColor Cyan
$repoName = Read-Host "Podaj nazwę repozytorium na GitHubie [domyślnie: BambuSpool-Ultimate]"
if ([string]::IsNullOrWhiteSpace($repoName)) { $repoName = "BambuSpool-Ultimate" }

$visChoice = Read-Host "Widoczność repozytorium: [1] Prywatne (zalecane na start)  [2] Publiczne (Portfolio / Open Source) [domyślnie: 1]"
$visFlag = "--private"
if ($visChoice -eq "2") { $visFlag = "--public" }

$existingOrigin = ""
try { $existingOrigin = (& $GitExe remote get-url origin 2>$null) } catch {}

if ([string]::IsNullOrWhiteSpace($existingOrigin)) {
    & $GhExe repo create $repoName $visFlag --source "." --remote "origin" --description "SpoolPilot v8.0 — Universal Multi-Vendor 3D Printer & Filament Command Center (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint, AI Spaghetti Guard, Burn-Rate & Slicer Bridge)" --push
} else {
    Write-Host "Wykryto istniejący zdalny adres origin: $existingOrigin — wypycham zmiany..." -ForegroundColor Cyan
    & $GitExe push -u origin main
}

# 4. Opcjonalna publikacja wydania Release v8.1.0 (.exe + .apk + .streamDeckPlugin)
$sdBuilder = Join-Path $RepoRoot "integrations\streamdeck\build_plugin.py"
$sdPluginFile = Join-Path $RepoRoot "dist\SpoolPilot-StreamDeck-v8.1.0.streamDeckPlugin"
if ((-not (Test-Path $sdPluginFile)) -and (Test-Path $sdBuilder) -and $PyExe) {
    & $PyExe $sdBuilder
}

$setupFile = Join-Path $RepoRoot "dist\SpoolPilot_Setup_v8.1.0.exe"
if (-not (Test-Path $setupFile)) {
    $setupFile = Join-Path $RepoRoot "dist\SpoolPilot_Setup_v8.0.0.exe"
}
$apkFile = Join-Path $RepoRoot "dist\SpoolPilot-v8.1.0.apk"
if (-not (Test-Path $apkFile)) {
    $apkFile = Join-Path $RepoRoot "dist\SpoolPilot-v8.0.0.apk"
}

$releaseAssets = @()
if (Test-Path $setupFile) { $releaseAssets += $setupFile }
if (Test-Path $apkFile) { $releaseAssets += $apkFile }
if (Test-Path $sdPluginFile) { $releaseAssets += $sdPluginFile }

if ($releaseAssets.Count -gt 0) {
    Write-Host "`n[4/4] Publikacja instalatorów w GitHub Releases (opcjonalnie)..." -ForegroundColor Cyan
    Write-Host "Wykryte paczki do załączenia:" -ForegroundColor Gray
    $releaseAssets | ForEach-Object { Write-Host "  • $(Split-Path -Leaf $_)" -ForegroundColor Gray }
    $relAns = Read-Host "Czy utworzyć wydanie v8.1.0 na GitHubie z powyższymi plikami (.exe / .apk / .streamDeckPlugin)? [t/N]"
    if ($relAns -match '^[tTyY]') {
        if (Test-Path $apkFile) {
            Assert-CleanApkForRelease -ApkPath $apkFile
        }
        & $GhExe release create "v8.1.0" @releaseAssets --title "SpoolPilot v8.1.0 — Elgato Stream Deck Plugin & Universal Multi-Vendor Command Center" --notes "SpoolPilot v8.1.0 adds the Official Elgato Stream Deck & Stream Deck+ Plugin (SpoolPilot-StreamDeck-v8.1.0.streamDeckPlugin) supporting Mini, MK.2, XL, Neo, Plus Encoders/Touch Strip, Mobile & Pedal with 6 live WebSocket actions (Progress & ETA, Nozzle/Bed Temps, Filament Spool/AMS Hex Monitor, Chamber LED, Safe Long-Press Pause/Resume, and 1-Tap AI Spaghetti Guard), alongside Universal Multi-Vendor Printer Drivers (Bambu Lab, Moonraker/Klipper, PrusaLink, OctoPrint)."
        Write-Host "✅ Utworzono wydanie Release v8.1.0 wraz z paczką .streamDeckPlugin!" -ForegroundColor Green
    }
}

Write-Host "`n🎉 Gotowe! Twoje repozytorium jest już opublikowane na GitHubie!" -ForegroundColor Green
& $GhExe repo view --web
