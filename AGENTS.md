# SpoolPilot 20.0 — AI Agent & Developer Architecture Guide

This repository uses the **SpoolPilot 20.0 Clean Architecture** (focused Bambu Lab ecosystem: Windows desktop, Raspberry Pi server and paired or standalone Android). **Read this file completely before making any code changes.**

---

## 1. Architecture Map

### Backend (`backend/` — Python 3.12 + FastAPI + SQLite)
- `backend/main.py` — Thin FastAPI app factory mounts domain routers, CORS, remote Bearer-token middleware, media routes (`/thumbnails`, `/photos`), and serves unified `frontend/dist/`.
- `backend/core.py` — Shared state (`hub`, `APP_VERSION`, `_CORS_ORIGIN_REGEX`), lifespan, Pydantic request models, serializers, Precision Accounting v2 repair/calibration helpers, and mobile standalone sync/bundle helpers.
- `backend/routers/` — domain `APIRouter` files plus `backend/gcode_studio/router.py`:
  - `dashboard.py` (`/api/dashboard`, `/ws`, live printer controls, `/api/notifications*`)
  - `spools.py` (`/api/spools*`, drying timers/logs, color catalog, duplicates/merge)
  - `slots.py` (`/api/slots/*`, `/api/printer/mount-spool`, `/api/ams/sync-now`)
  - `prints.py` (`/api/prints*`, `/api/analytics`, `/api/import/bambuddy`)
  - `accounting.py` (`/api/spools/calibration-*`, `/api/accounting/repair-*`)
  - `maintenance.py` (`/api/maintenance*`, `/api/printer/hours-offset`)
  - `shopping.py` (`/api/shopping-list*`)
  - `sync.py` (`/api/cloud/*`, `/api/mobile/*`, `/pair`, `/api/printers*`, `/api/hardware/*`)
  - `settings.py` (`/api/settings`, `/api/backup/*`, `/api/backups/*`, `/api/updater/*`, `/api/desktop/autostart`)
  - `lan.py` (printer discovery and LAN diagnostics)
  - `debug.py` (`/api/debug/logs*`)
- Domain engines: `backend/bambu_cloud.py`, `backend/printer_hub.py`, `backend/gcode_analysis.py`, `backend/filament_catalog.py`, `backend/burn_rate.py`, `backend/notifier.py`, `backend/backup_sync.py`, `backend/debug_logger.py`, `backend/updater.py`, `backend/drivers/bambu_driver.py`, `backend/gcode_studio/`.

### Frontend (`ui/` — React 19 + TypeScript Strict + Vite 6 + Tailwind CSS v3.4 + Zustand)
- **Single codebase compiled to two targets (`ui/vite.config.ts`):**
  - `npm run build:pc` → outputs to unified **`frontend/dist/`** (served by FastAPI & bundled into Windows `SpoolPilot.exe`).
  - `npm run build:android` → outputs classic **non-ESM IIFE single-file** **`android/assets/www/index.html`** (loaded via `file:///android_asset/www/index.html` by `MainActivity.java`).
- **5 Clean Top-Level Tabs (ZERO hidden "More" drawer):**
  1. `ui/src/screens/DashboardScreen.tsx` — Live telemetry, fleet switcher, AMS/External slots, Active Spool (`Before → Now → After` + runout alert + color timeline), Cool Bed / Clear Plate.
  2. `ui/src/screens/SpoolsScreen.tsx` — Inventory, Weigh + EMA, Edit (`flow_ratio`, `pa_k`, density), Duplicates Merge, Drying (timers + logs), Shopping List + Smart Restock Forecast.
  3. `ui/src/screens/HistoryScreen.tsx` — Prints + Precision Accounting v2 Debug Breakdown, Analytics (G12 day/night electricity cost), Service/Maintenance.
  4. `ui/src/screens/GcodeWizardScreen.tsx` — Live G-code Studio Wizard on PC & Paired Android; clean "PC Connection Required (LAN / Tailscale)" card on Offline Android.
  5. `ui/src/screens/SettingsScreen.tsx` — Bambu Cloud + Fleet, QR Pairing (LAN/Tailscale), Precision Accounting v2 + Before/After Repair, G12 tariffs, Drying/Alerts/TTS, JSON Backup + Android SAF, Debug Logs, GitHub Updater, Language/Theme.
- **Standalone TypeScript Engines (`ui/src/standalone/`):** `bambuColors.ts`, `accountingLocal.ts`, `mqttEngine.ts`, `rfidAutoAdd.ts`, `cloudSync.ts`, `repairLocal.ts`.
- **Android Bridge & Transport (`ui/src/platform/`):** `androidBridge.ts` (synchronous pre-mount `window.*` callbacks + early FIFO queue), `transport.ts` (`pc_local`, `android_paired`, `android_standalone`).
- **Typed i18n (`ui/src/i18n/`):** `en.ts` defines `I18nKey`; `pl.ts` is typed `Record<I18nKey, string>` so missing Polish translations fail `tsc --noEmit`.

### Android Shell (`android/`) & Desktop Wrapper (`desktop_app.py`)
- `android/src/app/bambuspool/MainActivity.java` — Native Android WebView shell, `NativeBridge`, MQTT helper, QR scanner, SAF backup, Home Widgets, notifications.
- `desktop_app.py` — Native Windows WebView2 window (`pywebview`) + system tray (`pystray`) + `--smoke-test` CLI flag.
- `scripts/build_apk_linux.py` — Headless Linux APK compiler/signer/verifier (aapt2 + javac + d8 + apksigner).

---

## 2. Non-Negotiable Architecture Rules (NEVER BREAK THESE)

1. **Android WebView Non-ESM IIFE Safety:** `MainActivity.java` loads `file:///android_asset/www/index.html`. NEVER ship `<script type="module">` in `android/assets/www/index.html` (causes `file://` CORS blank screen). `ui/vite.config.ts` (`androidClassicIifePlugin`) and `scripts/build_apk_linux.py` enforce this automatically.
2. **Tailwind CSS v3.4 Compatibility:** Keep Tailwind CSS v3.4 (`postcss` + `autoprefixer`) — do NOT upgrade to Tailwind v4 without verifying `oklab`/`color-mix` support on Android `minSdkVersion=26` WebView.
3. **Synchronous Pre-Mount Java→JS Bridge:** `registerAndroidBridgeCallbacks()` MUST execute synchronously in `ui/src/main.tsx` BEFORE `createRoot(...)`. All new native callbacks MUST be registered there and buffered in the early event queue.
4. **Shared Golden Test Fixtures (`tests/fixtures/*.json`):** Any change to Bambu color matching, RFID dedupe, MQTT telemetry parsing, Precision Accounting v2, EMA calibration, Cloud task grams, or Before/After Repair MUST update the shared JSON fixture in `tests/fixtures/` and pass BOTH `pytest tests/test_golden_fixtures_parity.py` AND `cd ui && npm test` (`vitest`).
5. **No Duplicate `.3mf` Parser in TypeScript:** Heavy `.gcode.3mf` parsing/injection belongs ONLY in Python (`backend/gcode_studio/`). Offline Android shows the clean "PC Connection Required" state on the G-code tab.
6. **Production Security Guards:**
   - NEVER commit `*.db`, `*.keystore`, `*.jks`, `android/assets/www/seed_bundle.json`, `data/`, or `ui/node_modules/`.
   - `SPOOLPILOT_WEBVIEW_DEBUG=1` is STRICTLY CI-only for `e2e-native.yml`. `scripts/build_apk_linux.py` refuses to enable it when `--keystore` is passed.
7. **100% SQLite Backward Compatibility:** Never drop existing user tables/columns destructively in `backend/db.py`. Existing v9 databases MUST migrate seamlessly to v10+.

---

## 3. Scope Guard — DO NOT RE-ADD Removed Features

Unless the user explicitly reverses a decision, DO NOT re-introduce:
- 3D Model Search (MakerWorld / Printables / Thangs), 3D Picks, Blueprints, 3D Library, RPG / XP / Achievements
- Studio Guides & Calculators (Flow Ratio / PA K / Print Doctor calculators — keep `flow_ratio` and `pa_k` editable fields on spools)
- Quote Calculator, Client Orders, Print Queue, ROI
- AI Label Scanner (Gemini), Camera MJPEG / AI Guard
- Smart Plugs (Shelly / Tapo / Tuya / Home Assistant)
- External Webhooks (Discord / Telegram / ntfy / Gotify)
- Spoolman / Google Drive / WebDAV / S3 sync (Local JSON Backup + Android SAF stays)
- Hidden Android "More" drawer (keep the 5 top-level tabs clean!)

---

## 4. Playbook: Adding a Feature or Fixing a Bug

1. **Backend:** Add/edit endpoint in the matching `backend/routers/<domain>.py` module (shared helpers/schemas go in `backend/core.py`).
2. **Frontend:** Add strict types in `ui/src/types/domain.ts`, add EN + PL strings in `ui/src/i18n/en.ts` and `ui/src/i18n/pl.ts`, update Zustand store (`ui/src/store/useAppStore.ts`) or screen in `ui/src/screens/`.
3. **Standalone Parity (if touching offline Android domain logic):** Update `ui/src/standalone/*` AND `tests/fixtures/*.json`.
4. **Verify Locally BEFORE Committing:**
   ```bash
   # 1. Frontend strict typecheck, lint, Vitest golden fixtures & dual Vite builds
   cd ui && npm run typecheck && npm run lint && npm test && npm run build:all && cd ..

   # 2. Backend syntax + full Pytest + Chromium CDP E2E (PC, Offline Android file://, Paired Android EN+PL)
   python -m py_compile run_server.py desktop_app.py backend/*.py backend/routers/*.py backend/drivers/*.py backend/gcode_studio/*.py scripts/build_apk_linux.py scripts/e2e_native_cdp.py
   PYTHONPATH=. pytest tests/ -v

   # 3. Desktop smoke test & signed APK integrity check
   python desktop_app.py --smoke-test
   python scripts/build_apk_linux.py --output /tmp/spoolpilot-test.apk
   ```
5. **Version Bump Checklist (for Releases `vX.Y.Z`):**
   Synchronize these version markers AND the lockfile:
   - `backend/core.py` (`APP_VERSION = "X.Y.Z"`)
   - `desktop_app.py` (`APP_VERSION = "X.Y.Z"`)
   - `installer.iss` (`#define AppVersion "X.Y.Z"`)
   - `android/AndroidManifest.xml` (`android:versionName="X.Y.Z"` + increment `android:versionCode`)
   - `android/src/app/bambuspool/MainActivity.java` (`getAppVersion()`)
   - `android/src/app/bambuspool/MqttHelper.java` (`SpoolPilot-Android/X.Y.Z`)
   - `ui/package.json` and `ui/package-lock.json` (`"version": "X.Y.Z"`) & `ui/index.html` (`MOB_APP_VERSION = "X.Y.Z"`)
   Plus add release notes in `docs/releases/vX.Y.Z.md` and update `CHANGELOG.md` / `CHANGELOG_PL.md`.

---

## 5. CI & Native Runtime Verification Workflows

- `.github/workflows/ci.yml` — Main branch and pull requests: Security Gate, TypeScript + ESLint + Vitest + Dual Vite Build, Non-ESM check, Pytest + Chromium CDP E2E, APK compile.
- `.github/workflows/e2e-native.yml` — Full native runtime gate (`workflow_dispatch`, PRs to `main`, release branches):
  - `e2e-windows-exe` (`windows-latest`): real `SpoolPilot.exe` WebView2 CDP E2E on port `9222`.
  - `e2e-android-emulator` (`ubuntu-latest`): real Android Emulator API 34 + CI-debuggable APK (`SPOOLPILOT_WEBVIEW_DEBUG=1`) + `adb forward` WebView CDP E2E on port `9223` + hardware Back button test + zero `FATAL EXCEPTION` logcat check.
- `.github/workflows/stable-release.yml` — A manual run tests all builds. A `v*` tag pushed for a commit on `main` stages the Windows installer, signed APK, Raspberry Pi archive, offline guide and SHA-256 manifest in a draft. Verify the downloads and native checks before publishing that draft as stable.
