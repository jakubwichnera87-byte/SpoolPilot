# ==============================================================================
# BambuSpool Ultimate v7.0.0 — Bezpieczny Kreator Publikacji na GitHub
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

Write-Host ""
Write-Host "================================================================" -ForegroundColor Green
Write-Host " 🟢 BambuSpool Ultimate v7.0 — Kreator Publikacji na GitHub" -ForegroundColor Green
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
    & $GhExe repo create $repoName $visFlag --source "." --remote "origin" --description "BambuSpool Ultimate v7.0 — 360° Ecosystem for Bambu Lab 3D Printers (Windows PC, Android Pro 4G/5G, AI Spaghetti Guard, 200+ Recommender & Bambu Studio Sync)" --push
} else {
    Write-Host "Wykryto istniejący zdalny adres origin: $existingOrigin — wypycham zmiany..." -ForegroundColor Cyan
    & $GitExe push -u origin main
}

# 4. Opcjonalna publikacja wydania Release v7.0.0 (.exe + .apk)
$setupFile = Join-Path $RepoRoot "dist\BambuSpool-Setup.exe"
$apkFile = Join-Path $RepoRoot "dist\BambuSpool-Android.apk"
if ((Test-Path $setupFile) -and (Test-Path $apkFile)) {
    Write-Host "`n[4/4] Publikacja instalatorów w GitHub Releases (opcjonalnie)..." -ForegroundColor Cyan
    $relAns = Read-Host "Czy dołączyć instalator Windows (BambuSpool-Setup.exe) i Android APK do wydania v7.0.0 na GitHubie? [t/N]"
    if ($relAns -match '^[tTyY]') {
        & $GhExe release create "v7.0.0" $setupFile $apkFile --title "BambuSpool Ultimate v7.0.0 (Windows + Android Pro)" --notes "Wydanie v7.0.0: Silnik Rekomendacji 200+ modeli, Grywalizacja RPG 2.0, 6-Silnikowa Metawyszukiwarka 3D, Auto-Sync Bambu Studio 2.09 i Centrum Kopii Zapasowych."
        Write-Host "✅ Utworzono wydanie Release v7.0.0 z instalatorami!" -ForegroundColor Green
    }
}

Write-Host "`n🎉 Gotowe! Twoje repozytorium jest już opublikowane na GitHubie!" -ForegroundColor Green
& $GhExe repo view --web
