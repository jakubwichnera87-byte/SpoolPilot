# Changelog

[Polska wersja (CHANGELOG_PL.md)](CHANGELOG_PL.md) | [README (EN)](README.md) | [README (PL)](README_PL.md) | [Release archive](docs/releases/README.md)

## [20.0.18] Stable

- Added a live Bed Cooldown Progress Bar with configurable target temperature (`30° / 35° / 39° / 42° / 45°` presets + custom `20–65°C` input) directly on the Dashboard for both PC and Android (synced 1:1 to the Android lock-screen notification bar via `NativeBridge.syncBedCooldown` and tracking real peak bed start temperature), and improved print-finish detection across PC (`backend/printer_hub.py`) and Android (`PrintProgressService.java`, `nativeEventHandler.ts`) so direct `RUNNING/PAUSE → IDLE` completions after missed brief `FINISH` packets and post-Doze `FINISH` reconnects are detected reliably without misclassifying aborts. [PL / EN](docs/releases/v20.0.18.md)

## [20.0.17] Stable

- Upgraded G-code Studio Wizard & Bambu Studio Profile Editor (tailored for Bambu Lab A1 mini): real loading and atomic in-place saving of existing Bambu Studio printer profiles (preserving custom machine parameters and creating `.bak` backups), live Diff vs stock and manual G-code override, real-time safety & duplicate auditing (M620/M621, M622/M623, `{if}/{endif}`, `M190 R` HMS guard, A1 mini axis/thermal bounds, duplicate blocks/melodies), Nozzle-Specific Filament Tuner (0.2 / 0.4 / 0.6 / 0.8 mm with spool Flow/PA K import, unsafe 0.2 mm CF/TPU guards, and exact `compatible_printers` nozzle binding), 1-click `.bak` restore & Bambu Studio close button, bilingual descriptions for all Wizard options & 55+ preset fields, removed duplicate `post_fan_cool_90s` UI switch, and preserved active plate names instead of multi-plate `.3mf` project titles during live tracking. [PL / EN](docs/releases/v20.0.17.md)

## [20.0.16] Stable

- Fixed AMS Lite mid-print RFID spool swaps and archived-RFID slot deadlocks: immediately detach stale conflicting auto-synced AMS Lite slot assignments when a new RFID roll is inserted, allow manually transferring an RFID tag from an archived duplicate reel onto an active spool (PC, Pi, and offline Android), preserve layer-split accounting on same-bay mid-print RFID swaps (`feed_tags.changed`), replace dead duplicate entries in `assign_log` in place, and allow marking an already swapped-out empty spool as finished (`0 g`) during an active print without skewing EMA calibration. [PL / EN](docs/releases/v20.0.16.md)

## [20.0.15] Stable

- Fixed PC ↔ Android synchronization for archived and finished ("Empty · 0 g") spools: automatically sync `archivedSpools` in `refreshAll()`, stop Bambu Cloud timestamps from dropping offline `spool_finish`/`spool_delete` ops as stale, unify Archive vs Permanent Delete parity between PC and offline Android, and prevent archived Bambu RFID spools from respawning as new 1000 g rolls. [PL / EN](docs/releases/v20.0.15.md)

## [20.0.14] Stable

- 1-click External Dryer Feed (AMS PTFE Bypass) on AMS slots: unlocks selecting any dryer spool even while a physical Bambu RFID spool hangs on the AMS Lite spindle, automatically pauses/restores AMS RFID & pushes the dryer spool profile in LAN-Only + Developer Mode (PC, Raspberry Pi, and Standalone Android), stays 100% Cloud-Safe when MQTT writes are restricted, and excludes bypassed bays from AMS `%` drift learning. [PL / EN](docs/releases/v20.0.14.md)

## [20.0.13] Stable

- Per-slot AMS `%` drift learning from Wi-Fi MQTT (with mid-print run-dry & tangle retraction), PC-off Standalone Android live/post-print gram accounting fixes (`PREPARE`, monotonicity, external spool, `ignore_ams_rfid`), `ams_mapping2` + `ColorTimelineBar` fixes, and an Android launcher for PocketSlice / Plateful. [PL / EN](docs/releases/v20.0.13.md)

## [20.0.12] Stable

- Android closes a print on FINISH, restores matching background results after power loss and hides stale time estimates. Late usage reports update the same job once. [PL / EN](docs/releases/v20.0.12.md)

## [20.0.11] Stable

- Bambu Studio preset editor with backups and JSON exchange, separate calibration for four nozzle sizes, combined print and spool card, and per-layer estimates on Android after server disconnect. [PL / EN](docs/releases/v20.0.11.md)

## [20.0.9]

[Release notes](docs/releases/v20.0.9.md)

- Precision Filament Accounting V2 attributes startup to the starting G-code tool and handles density, skipped objects and AMS swaps per project filament. Switching tools on a shared feed adds no physical swap charge. Android retains the PC's 3MF forecast for the same job and reel.
- If Bambu Cloud omits per-slot weights, PC and Android can check the matching plate's G-code header in the cloud profile. This forecast needs an accessible file and a known mapping. The header alone never changes inventory.
- An A1 mini with AMS Lite shows starting stock, planned usage and expected balance for each of A1–A4. Android warns once per shortage, including feeds scheduled for later. Enable notifications and low-spool alerts.
- If FTPS fails, SpoolPilot checks job data, available Bambu Studio slices and previous prints on this printer. The archive estimate checks the title, layer count, plate and known nozzle diameter. Sliced grams already account for a 0.8 mm nozzle. Conflicting plans prevent reuse. Use “Enter grams from Bambu Studio” to enter the demand including waste for one reel. Manual forecasts and archive matches leave inventory unchanged.
- At completion without a plan or measured extrusion, the server can use a drop between two valid positive AMS percentages for the same reel. AMS Lite often omits these readings.
- Only a unique RFID match assigns a reel automatically. Link an unknown tag or add a new reel. Select a suggestion for untagged reels. To continue after PC shutdown, refresh during printing, select Auto and keep the phone connected to the printer or Bambu Cloud. Alerts require incoming data.

## [20.0.8 Stable] - 2026-12-17

[Downloads and upgrade notes](docs/releases/v20.0.8.md) · [Manual](docs/DOCUMENTATION_EN.md) · [Verification](docs/TESTING.md)

- On an A1 mini with AMS Lite, the server can use the plate file announced by Bambu Studio. If FTPS fails and the matching job provided a valid signed Bambu link and MD5, the server tries the cloud copy. The dashboard labels it “3MF (Bambu Cloud)”. Start the server before sending the print. LAN Only disables cloud downloads.
- If the G-code header specifies PETG and the feeder is linked to PLA, the dashboard warns about the mismatch. It keeps the plate mass and withholds the debit for the wrong reel. Tool positions are preserved even when the first tool uses zero grams.
- After the last layer, with both heaters off and the nozzle cooling down, the dashboard can show “Cooling”. It keeps the last reported percentage and shows the expected stock after printing. Cooling alone never closes a print or deducts material.
- When the PC goes offline, Android can retrieve print outcomes from Bambu Cloud. A matching printer and task close the open server entry on the phone, preserving its ID and notes and preventing a second charge.
- If the LAN code is missing or FTPS login fails during a print, the server can check that printer’s code on the linked Bambu account. It saves a replacement only after successful login. LAN Only disables this cloud lookup. “Read plan again” works without restarting. File access denied after login has a separate message.
- Refresh the phone while paired. Choose “Auto (PC → LAN or Cloud)”. After shutdown open the app with internet access and use “Sync Cloud Now” if needed. This requires a valid Bambu Cloud session, sync enabled and LAN Only off on the printer and in its profile.
- A forecast is an estimate. Check history if the reel is uncertain or the material differs. A cloud-only cancellation does not debit the whole plate. You can reopen the app to check recent tasks without keeping it running in the background.

## [20.0.7 Stable] - 2026-12-17

[Downloads and upgrade notes](docs/releases/v20.0.7.md) · [Manual](docs/DOCUMENTATION_EN.md) · [Verification](docs/TESTING.md)

- Windows and Raspberry Pi save the downloaded 3MF during the job. After restart, the server checks the job, printer, plate, layer count and SHA-256 before reusing the local copy, even if the printer has removed the file.
- If the outcome remains unknown, expand the History entry on the server or a paired phone. Confirm the outcome, physical reels and actual grams. Choose history only if you adjusted stock by hand. Submitting the same decision twice cannot deduct twice.
- Wait for this version to read the file before shutting down. A plan alone cannot confirm completion. Check swaps, skipped objects and interruptions during downtime. Keep the server running for continuous monitoring.

## [20.0.6 Stable] - 2026-12-17

[Downloads and upgrade notes](docs/releases/v20.0.6.md) · [Manual](docs/DOCUMENTATION_EN.md) · [Verification](docs/TESTING.md)

- Live FTPS retries retrieve a sliced 3MF during printing. Missing plans show the transfer stage. Cloud matching considers both task identifiers. Similar filenames alone no longer qualify.
- Set LAN Only in the printer profile to match the device. This selects the app connection route. Local file transfer remains available in Cloud mode when the printer allows it.
- Open **Bambu Studio plan** under the active reel. For a single feed, confirm the detected plan, select a sliced file or enter unadjusted plate grams. Attaching a plan leaves inventory unchanged.
- Android retains a received forecast for the same print and reel and detects a lost server connection. Use an always-on Raspberry Pi server for continuous tracking while the PC is off.
- Use **Empty · 0 g** to reconcile stock and train waste correction. Conflicting material history blocks training. Windows includes a Studio helper and local read-only MCP diagnostics.

## [20.0.5 Stable] - 2026-12-17

[Downloads and upgrade notes](docs/releases/v20.0.5.md) · [Manual](docs/DOCUMENTATION_EN.md) · [Verification](docs/TESTING.md)

- After a restart during printing, the Windows app resumes tracking the open job. It looks for the 3MF plan via FTPS or a running Bambu Cloud task with sync enabled. Both printer and task IDs must match the cloud report. Refreshing a forecast leaves stock unchanged.
- The dashboard separates plate mass, active tray share and adjusted estimates. Without a plan or consumption telemetry the app no longer converts minutes remaining into grams.
- Use the history review filter to check differences in grams and materials. Previous deductions and weighings stay unchanged.

## [20.0.4 Stable] - 2026-12-17

[Downloads and upgrade notes](docs/releases/v20.0.4.md) · [Manual](docs/DOCUMENTATION_EN.md) · [Verification](docs/TESTING.md)

- SpoolPilot checks the material before charging a reel. If a PETG job points to a slot assigned to PLA, usage stays available for review. History flags conflicting materials. This update leaves previous records and weigh-ins intact.
- Late Bambu Cloud reports check when the reel was assigned. Corrections after swapping two reels calculate each reel’s net usage separately and respect later weigh-ins.
- Android Stable detects an installed TEST app and shows transfer instructions in Settings, including a backup picker in standalone mode.

## [20.0.3 Stable] - 2026-12-17

[Downloads and upgrade notes](docs/releases/v20.0.3.md) · [Manual](docs/DOCUMENTATION_EN.md) · [Verification](docs/TESTING.md)

- If a printer disconnects during a job, the server still blocks a restore. Reconnect the printer and wait for the final job status to appear in history, then reopen the backup preview.
- After a server restart, SpoolPilot remembers which reels fed the printer and when their slot assignments changed. When it resumes the same job with layer data, it splits usage between the previous reel and its replacement.
- If you weigh a reel after a print, SpoolPilot preserves that measurement when the job arrives late from Bambu Cloud or you correct its history. The check runs per reel, including after a JSON restore.
- Start LAN monitoring on save, distinguish a fresh reading from an acknowledgement and recover from a silent connection. Show separate printer and file diagnostics.
- Filter by required length or mass, copies and reserve. Edit filament diameter, print QR labels for A4 or 50 × 25 mm, and scan them offline or from an Android widget.
- Keep concurrent edits to different fields, compare conflicts on shared servers and preserve zero-cost stock.
- Combine AMS backup switching with mid-job spool replacement, reset stale progress between jobs and compare history with an equal preceding date range.
- Prevent one print from being charged the total of several plates in a 3MF project when the active plate cannot be identified.
- Ship Polish and English Windows, Android and Raspberry Pi guides, interface and diagnostics. Verify the Android signing certificate and publish SHA-256 checksums for the three application packages and the offline guide.

## [10.0.5 TEST] - 2026-12-16

- The pairing page targets the matching TEST app and release. A selectable field lets you copy pairing details when browser clipboard access is unavailable.
- Start LAN connections on profile save, request missing status again and recover from short disconnects on PC, Raspberry Pi and Android. Reopen the live dashboard promptly on network return.
- Add a mobile sync center, check server capabilities and keep unconfirmed edits recoverable across lost responses and restarts. Add material, favorite and service comparisons to backup review.
- Search inventory and AMS assignments by shelf, EAN and material. Weigh filtered rolls in sequence, calibrate replacement cores, schedule drying reminders and receive partial deliveries with per-material stock thresholds.
- Filter and export history, inventory and purchases as CSV. Add notes, favorites, backdated print entries and per-printer service logs. Check how many repeat jobs fit available equivalent rolls and estimate material and electricity costs.
- Fall back to reported print progress when sliced layer information is missing. Test the native Windows and Android dashboards against an isolated TLS MQTT printer simulator.
- Update the shared server first. Export a private backup before uninstalling a previous TEST APK. [Release notes in Polish](docs/releases/v10.0.5.md).

## [10.0.4 TEST] - 2026-12-16

- Review the destination, inventory in grams and record counts before restoring JSON on Windows, Raspberry Pi or Android. Server previews run on a temporary SQLite copy. A changed backup, newer data or a busy printer stops confirmation.
- Preserve printer links, print dates, slicer settings and plate objects in portable server backups. Reject conflicting spools and protect unsynced Android changes.
- Restrict server JSON exports to authorized clients and mark exports as private and non-cacheable. TEST builds check for TEST releases manually.
- Keep existing printers when importing a backup from a PC that only has the sample A1 Mini.
- Build and verify the portable Windows ZIP, separate Android TEST package, Pi server and web client from one Git revision.

See the [migration guide](docs/DOCUMENTATION_EN.md#install) before removing a previous TEST APK.

## [10.0.1] - 2026-12-15

### Fixed & Restored (Full History, 1-Scan QR Pairing, Full Filament Catalog & AMS Auto-Assign)
- **Restored Full Print History & Drying Logs (PC + Android):** Fixed `useAppStore.ts` reading `res.prints` / `res.logs` instead of `{ items, total }` from `/api/prints` and `/api/drying-logs`, raised `/api/prints` max limit to `10,000`, enabled `full_export=True` on `/api/mobile/bundle` & `/api/mobile/pair-claim`, fixed Analytics summary field names, and added History search, status filters, and **"Import Full Cloud History"** (`POST /api/cloud/import-full-history`).
- **Restored 1-Scan QR Code Pairing & Exact `MainActivity.java` `NativeBridge` Parity:** Added built-in WebView camera QR scanner modal (`getUserMedia` + `BarcodeDetector` + link paste fallback), `/api/mobile/pair-claim` full bundle transfer, automatic LAN → Tailscale fallback, PC QR copy/rotate controls, exact 5-arg `httpRequestAsync` + 2-arg JSON `__onNativeHttpAsync` + 1-arg `onNativeMqttMessage` + SAF backup + widget bridge alignment, and lossless v9 → v10 Android `NativeBridge.loadState()` migration.
- **Restored Full Multi-Brand Filament Catalog & Automatic AMS Spool Assignment:** Added `FilamentCatalogPicker` (600+ official colors across all brands/lines, live search, auto density & empty-spool tare presets from `/api/catalogs` and bundled Android catalog), **"Auto-Assign from AMS"** (`unlock_slots: true`), `AUTO` / `Locked` badges, optional `manual_lock` (default off), and complete offline Android RFID + non-RFID MQTT slot auto-assignment.

## [10.0.0] - 2026-12-15

### Changed (Complete Clean Architecture Rebuild — Focused Bambu Lab Ecosystem)
- **Unified Modern Frontend (`React 19 + TypeScript strict + Vite 6 + Tailwind CSS v3.4 + Zustand`):** Replaced ~2.0 MB of tangled legacy vanilla JS/HTML monoliths with a single strongly typed codebase compiled to **PC (`frontend/dist/`)** and **Android classic non-ESM IIFE single-file (`android/assets/www/index.html`)** — eliminating `file://` CORS blank screens and `ReferenceError` regressions permanently.
- **5 Clean Top-Level Tabs (Zero Hidden "More" Drawer):** **Dashboard**, **Spools** (Inventory / Drying / Shopping), **History** (Prints + Precision Accounting Breakdown / Analytics with G12 electricity cost / Service), **G-code** (clean conflict-checked G-code Wizard on PC & Paired Android; clean PC-connection-required state on Offline Android), and **Settings**.
- **Synchronous Pre-Mount Android Bridge:** Registered all Java→JS `window.*` callbacks synchronously before `createRoot(...)` with an early FIFO buffer queue drained by Zustand on startup.
- **Modular FastAPI Backend (`backend/core.py` + 10 `backend/routers/*.py`):** Split the 13,305-line monolith into focused domain routers while preserving 100% SQLite backward compatibility with v9 databases.
- **Shared Golden Test Fixtures (`tests/fixtures/*.json`):** Identical JSON test vectors verified in both `pytest` (Python) and `vitest` (TypeScript) across Bambu colors, zero-duplicate RFID auto-add, Precision Filament Accounting v2, EMA calibration, Cloud task grams, and Before/After Repair.
- **Real Native Runtime E2E Workflow (`.github/workflows/e2e-native.yml`):** Added automated GitHub Actions verification on real Windows `SpoolPilot.exe` WebView2 (CDP port `9222`) and real Android Emulator API 34 (CI-only `SPOOLPILOT_WEBVIEW_DEBUG=1` flag strictly blocked on release keystores, CDP port `9223`, hardware Back key & logcat crash checks).
- **Removed Bloat:** Permanently removed 3D Model Search/Picks/Library, RPG/XP, Smart Plugs, AI Label Scanner/Camera Guard, Spoolman/Google Drive/WebDAV sync, and external webhooks.
- **AI Developer Guide:** Embedded `AGENTS.md` and `docs/AI_DEV_PROMPT.md` directly into the repository.

## [9.5.6] - 2026-12-15

### Fixed (Critical Android Hotfix — Paired Boot, More Drawer, Settings & Spool Stats)
- **Fixed `ReferenceError: lastPcSyncOkMs is not defined` on Paired Android Devices:** Declared `lastPcSyncOkMs` and wired live updates in `callPcIfReachable()` (`wifi_lan` / `tailscale` success and offline fallback), plus fixed `store.remote_base_url` lookup inside `refreshMobPrecisionModeBadges()`. This resolves the v9.5.5 boot crash on paired phones that broke the **More** drawer, **Settings** modal, **Spool stats**, and tab navigation.
- **Expanded Automated Regression Coverage:** Added a permanent headless Chromium CDP test (`test_android_paired_full_navigation_more_settings_spools_stats_zero_errors`) running on a paired Android state (`lan_base_url` + `remote_base_url` + `NativeBridge`) in both EN and PL across More, Settings, Spools, Stats, History, G-code Studio, and MQTT telemetry.

## [9.5.5] - 2026-12-15

### Fixed (Precision Filament Accounting v2 & EMA Calibration Accuracy)
- **Eliminated Double Density Correction on PLA Matte / Cloud Mode:** `compute_density_ratio_with_meta()` now applies `spool_density / slicer_density` **only** when `slicer_density` was genuinely read from `.3mf` / G-code metadata and differs from the spool's density by `> 0.01 g/cm³` (never blindly defaulting to `1.24`, fixing `+6.45%` / ~65 g/kg over-deduction on Bambu PLA Matte and in Cloud mode).
- **Eliminated Double Startup Overhead & AMS Flush Waste Counting:** Dynamic startup overhead (`G-code` + `M983`) now strictly replaces static `per_print_overhead_g` instead of summing (`1.5 + 0.95 = 2.45 g`), and `ams_change_waste_g` is skipped whenever slicer `.3mf` (`purge_grams > 0`) or Bambu Cloud already includes flush & prime tower.
- **Fixed EMA Calibration Clamping at `0.0 g`:** Exposed unclamped `theoretical_remaining_g = label_weight - weight_used` and allowed negative `expected_remaining_g` in both PC and Android EMA calibrators so weighing an over-deducted spool (`0.0 g` shown vs e.g. `90 g` physical) cleanly pulls `waste_multiplier_pct` downward instead of being rejected, plus explicit `±15%` outlier-guard feedback in UI.
- **Cloud-Mode Degradation & Debug Breakdown:** Added live PC vs Cloud status indicators inside Precision Filament Accounting v2 settings and standardized per-print Debug Breakdown (`base_slicer_g`, `density_factor`, `startup_overhead_g`, `ams_waste_g`, `waste_factor_g`, `total_deducted_g`) displayed in PC History and Android Print Details.

### Added (1-Click Before / After Repair Tool, Android Offline Bambu RFID Auto-Add & Official Bambu Color Resolver)
- **Before / After Over-Deduction & EMA Repair Button (PC + Android):** Added `🔧 Repair Over-Deducted Spools & EMA (Before / After)` (`GET /api/accounting/repair-preview`, `POST /api/accounting/repair-apply`, plus offline Android local preview/apply with `repair_accounting` PC sync) to safely recover over-deducted grams, heal legacy `#HEX` Bambu color names, and reset poisoned EMA without needing a scale (100% read-only preview and idempotent apply).
- **Android Canonical Bambu Color Resolution & `#HEX` Healing:** Added `resolveMobBambuRfidLine()` / `resolveMobBambuRfidColorName()` mirroring the full Bambu Lab RFID color catalog on Android (fixing `#HEX` names on Bambu Cloud imports) and auto-healing legacy `#HEX` Bambu names across PC `create_spool`, `_sync_rfid_slot`, `bambu_cloud.py`, and the Repair tool.
- **Zero-Duplicate Android Offline Bambu RFID Auto-Add:** Unknown Bambu Lab RFID spools loaded into AMS while the PC is off are now automatically added (respecting `auto_create_rfid_spools`), matched to existing manual Bambu spools without creating duplicates, protected against resurrecting archived RFID tags, kept strictly separate from unknown non-RFID spools, and reconciled cleanly with PC SQLite (including `prints.slot_breakdown` temp-ID remapping and server-side manual-spool/RFID race deduplication).

## [9.5.4] - 2026-12-14

### Added (Diagnostic & Debug Logging — PC + Android)
- **PC Backend & Desktop UI (`Settings → Backups & Data`):**
  - Added `backend/debug_logger.py` with a thread-safe 600-entry sanitized ring buffer, automatic secret redaction (JWTs, `Bearer` tokens, `access_code`, `bambu_cloud_token`, `pc_pair_token`, passwords, API keys, webhooks), and optional rotating file log (`data/logs/spoolpilot_debug.log`, 2 MB × 3 backups) toggled live via `debug_logging`.
  - Added auth-guarded `/api/debug/logs`, `/api/debug/logs/clear`, and `/api/debug/logs/download` endpoints plus an in-app live viewer (level filter, search, Refresh, Copy, Download `.txt`, Clear) capturing both backend and frontend JS logs/errors.
- **Android Companion (`Settings → Backup`):**
  - Added `🐛 Diagnostic & Debug Logs` panel with live verbose logging toggle, 400-entry sanitized ring buffer (same automatic secret redaction), level/search filters, Copy, `.txt` export, and Clear, plus a shortcut in the Feature Directory.

### Fixed (PC-Off Multi-Print Spool Swaps & Android Startup Flash)
- **Historical `cloud_task_spool_map` Sync:**
  - Android now records `cloud_task_spool_map` (`cloud_task_id → { "ams:slot": spool_id }`) on each completed Cloud print so swapping spools in the same AMS slot across multiple prints while the PC is off attributes every task to its exact historical spool when the PC reconnects.
  - Added retroactive re-attribution in `_apply_mobile_pending_ops_locked()` when the PC imports a Cloud task before receiving the phone's hint (refunds the newer spool, deducts the exact historical spool, and updates `prints.spool_id` + `slot_breakdown_json`).
- **Android Mid-Print Startup Flash:**
  - Fixed `onNativeMqttMessage()` clearing pre-fetched `live.cover` and `live.jobGrams` on initial `OFFLINE → RUNNING` MQTT attach (eliminating the 6-second `"no usage estimate"` flash when opening the app mid-print), while preserving clean resets on genuine `IDLE/FINISH/FAILED → RUNNING` new print starts.

## [9.5.3] - 2026-12-14

### Fixed (Android Standalone Bambu Cloud Live Gram Estimation)
- **Android Companion (PC Off / Bambu Cloud Standalone Mode):**
  - Fixed active spool card showing `"before print, no usage estimate"` when the PC is powered off by extracting planned job grams (`weight`) and per-slot `amsDetailMapping` from Bambu Cloud `/v1/user-service/my/tasks` into `live.jobGrams` and `live.jobSlotGrams`.
  - Added accurate per-slot multi-color breakdown, monotonic live progress (`before → now → after print`), configured waste/overhead factor parity with PC, and 3-state runout risk alerts (`Safe` / `Tight` / `Short`) without requiring the PC to be running.
  - Added automatic Bambu Cloud job weight fetch 6 s after a print starts (with a 22 s retry) and on mid-print app open (throttled every 45 s) when PC sync is unavailable.

## [9.5.2] - 2026-12-14

### Fixed (Live Dual-App QA Polish — PC + Android)
- **PC Web / Desktop App:**
  - Fixed `Save Rates & Automation` (`#form-settings`) silently aborting submit when self-calibrated 2-decimal waste values (e.g. `3.82`) clashed with HTML5 `step="0.1"` inside the collapsed Advanced `<details>` accordion (`novalidate` + `step="any"` on all decimal inputs).
  - Fixed Light Theme contrast across topbar pills (`#sel-active-printer`, `Cloud`, `Tools ▾`), sidebar language selector, sub-tab strips, live temperature chips, cards, menus, and secondary buttons.
  - Fixed History `Failed / Cancelled` filter to include both `failed` and `cancelled` prints, enabled clicking any print title to expand slicer details / open Usage Correction, and styled Usage Correction inputs consistently with `.input`.
  - Fixed `PL → EN` language switch leaving Analytics time-range pills (`7d/30d/90d/365d/All time`) and the Monthly Cost & Print Success Balance card in Polish, plus added clean vertical gap/typography on `.waste-kpi` cards.
  - Fixed remaining EN/PL i18n leaks & UI polish: localized G-code Wizard default profile names, safety notices, and change logs in EN mode; localized `Thangs (all portals)` & replaced stale `BambuSpool` hints in `model_hub.py`; added `data-i18n` to Theme quick selector, G-code Wizard button, and Thingiverse token placeholder; removed duplicate `"Slots"` in AMS header; fixed PRO filter input width, Spools hex swatch spacing, bottom spool card dropdown room, Pair Phone QR GitHub Releases wording & URL wrapping, and Bambu 3D Tips scroll-to-top + count copy (`420+`).
- **Android Companion:**
  - Fixed G-code Studio opening as `📴 Offline` even when `🏠 PC Sync` is active by probing configured PC base URLs with `force: true` on initialization.
  - Guarded automatic daily backup (`SpoolPilot_AutoBackup_YYYY-MM-DD.json`) to run only inside Android `NativeBridge`, preventing unsolicited browser downloads on startup.
  - Added 1-tap inline **Undo / Cofnij** action button directly inside the toast after finishing a spool (`🏁`).
  - Fixed `PL → EN` switch leaving `#more-check-upd-btn` stuck in Polish inside the `☰ More` drawer, updated stale `v8.4` title & Calibration Towers heading, removed dead WebDAV/Dropbox API fields from Backup settings, localized G-code Tools / Fleet / Backup / Maintenance labels, and added PC-proxy fallback for MakerWorld previews to avoid browser CORS errors.
  - Polished `390px` mobile layout: prevented Chamber temperature (`— °C`) wrapping, stopped `"AMS Lite Slots + External"` clipping, aligned Settings → Alerts two-column inputs, and unified category/ideas count copy (`49` categories, curated ideas).

## [9.5.1] - 2026-12-14

### Fixed & Hardened
- **Backend, Bambu Cloud & Filament Accounting:**
  - Fixed PEI plate wash `TypeError` rollback crash in `printer_hub.py` when `pei_wash_by_printer_json` contains structured dict entries (previously rolled back spool deductions on subsequent completed prints).
  - Fixed live Bambu Cloud MQTT completed prints deducting `1.5 g` cancel-overhead and locking out real Bambu Cloud weight & `amsDetailMapping` sync.
  - Protected fresh / empty-DB installations from deleting existing `SpoolPilot #N` spools in Bambu Cloud Filament Manager (now safely imported instead).
  - Fixed first-time Bambu Cloud login `NameError: _seed_default_maintenance` and populated full printer specs (`bed_x/y/z`, `avg_watts`).
  - Fixed JSON backup restore SQLite `OperationalError` on `maintenance_items` and `maintenance_logs`.
  - Fixed RFID slot sync reading wrong key (`ams` vs `ams_trays`), wrong `color_catalog` column names, P1P enclosed vs CoreXY fan classification, and `resync_slots_from_live_trays` `_active_serial` crash + empty-first ordering.
  - Restored 10 active settings keys (`notify_ams_humidity`, `ams_humidity_alert_pct`, night tariff G12, depreciation/labor/CSV delimiter), normalized `bambu_cloud_region: "china" -> "cn"`, hardened remote LAN `PATCH /api/settings` & `GET /api/prints/{id}/download-3mf`, added `GET /api/health`, fixed `POST /api/printers/test-connection`, prevented phantom refunds on `weighed_after_print` (`cloud_pre_weigh`), credited Cloud print `runtime_seconds` & `auto_archive_empty_g`, fixed `weigh_spool` downward calibration on over-counted spools, and fixed `undo-finish` restoring `NULL` `last_weighed_at` & per-material calibration.
- **G-code Studio (Backend + PC + Android):**
  - Made `ULTRA_START_GCODE_NO_AMS` model-aware for CoreXY printers (avoids P1/X1 front-left cutter zone `X0..18, Y0..28` & A1-only opcodes); hardened offline Utility Macros with printer Z/bed thermal caps, homing before purge, `M18 E` cold-pull release, and hotend-off nozzle swap safety.
  - Eliminated premature Start G-code triggers and mid-layer Z-hop oscillation in Calibration Towers & Multi-Layer Events; fixed 0-based `;LAYER:0`, invalid `{bed_temperature[current_extruder]}` placeholder & double-pause on M600 swap, Fan Tower slicer override, `.gcode.3mf` double extension preservation, `_remove_section` missing `re.M`, English `"Factory Bambu"` melody muting, H2D dual-nozzle Z-hop arrays, and OrcaSlicer save/validation parity.
  - Fixed PC Wizard CLI test file picker, X-Ray 11-Rule title & 8-printer selector, Rule 5 expression detection & Rule 11 Start-only `M109`, Android Wizard safety warnings + Diff vs Factory + Dry-Run file preservation, Web Audio `AudioContext` leak, and native Android `saveTextToDownloads` macro saving.
- **Windows Desktop, Installer, PC Frontend & Android Companion:**
  - Eliminated duplicate `SpoolPilot.exe` & legacy `BambuSpool.exe` processes via Windows Named Mutex single-instance guard + window focus, fixed `quit_app()` `AttributeError: hud_window` & `on_closing()` premature quit guard, unified Windows autostart on `HKCU\...\Run\SpoolPilot`, cleaned legacy Startup `.lnk` & `BambuSpool` keys in `installer.iss`, removed `/RESTARTAPPLICATIONS` double-launch from updater, and made `SpoolPilot.spec` APK detection dynamic.
  - Removed broken legacy PC UI stubs (URL import bridge, AI label dropzone, blank Calculators/Print Doctor buttons, dead AMS spoof banner), added night-tariff toggle checkbox, fixed WebSocket backoff + `beforeunload` cleanup, auto-opened parent `<details>` in Global Search jump, and added `/static/*` `Cache-Control: no-cache` + `?v=9.5.1`.
  - Fixed Android Wi-Fi/VPN reconnect auto-sync (`"wifi".equalsIgnoreCase`), prevented missing DOM inputs from clobbering 27 settings or wiping IP/Access Code, cleared stuck Cloud session expired banner on re-login + JWT `uid` fallback, fixed `mobBambuCloudLogout()` restarting MQTT, respected `bg_watch` in `BootReceiver` & offline idle shutdown, moved SAF backup reads off the main thread, and fixed `build_apk.ps1` `SPOOLPILOT_DATA_DIR` isolation.

## [8.4.8] - 2026-12-09

### Added
- **Disable Automatic AMS Filament Unload Toggle (`disable_ams_auto_unload`, PC + Android + G-code Studio):**
  - Added an opt-in setting (default `false`, 100% PL/EN/DE/ES/FR/CS i18n parity) that blocks automatic AMS unload actions in the backend and integrates directly with End G-code generation.
- **Bidirectional PC ↔ Android Filament Drying Sync (`GET /api/dryers/active`, WS `dryer_updated`):**
  - Starting, updating, or stopping a filament dryer timer (e.g., TPU) on Android or PC immediately propagates to the other client idempotently without duplicate drying sessions.

### Fixed & Improved
- **Mid-Print RFID Same-Slot Auto-Split:** Swapping a Bambu RFID spool (or manually reassigning a slot) during pause automatically records the layer transition in `sess.assign_log` and splits G-code grams between the initial `slot_snapshot` spool and replacement spool.
- **No More False A1 / A1 mini Nozzle Mismatch Alarms:** Tracks `stable_nozzle_diameter` in `IDLE`/`RUNNING` and ignores transient `0.8 mm` firmware spikes during `PREPARE` / Filament Swap (`stg_cur in (4, 24)`).
- **Archived `0 g` (`empty_spool`) Calibration Preview & Density Guard:** Uses the latest `empty_spool` usage log entry for archived `0 g` spools and prevents double-counting density correction (e.g., PLA Matte `1.32` vs `1.24 g/cm³`).
- **A1 / A1 mini End G-code Generator Polish:** Removed redundant factory `M17 Z0.4` yo-yo parking before Unified Post-Print Cooling (retaining `M220`/`M201.2`/`M73.2`/`M1002`), skipped AMS cut/retract (`M620 S255`/`T255`/`G1 X181`) when `disable_ams_auto_unload` is enabled, reduced wiper speed from `F30000` to `F18000`, clamped initial Z lift (`min(max_layer_z + 0.4, 180.0)` / `256.0`), and deduplicated consecutive `M104 S0`/`M140 S0`.
- **Bambu Filament Manager Spool Deduplication:** Full idempotent deduplication across Bambu Studio, Bambu Cloud, and AMS RFID imports without losing usage history.
- **AI Spaghetti Guard & Background API Hardening:** Removed retired `gemini-2.5-flash-lite`, blacklisted `*-image`/`*-omni`/`*-live`, added per-model 404/429/503 cooldowns with `Retry-After` and explicit exception logging, gated Gemini Vision behind CV v2 anomalies + heartbeat, added 60-minute Circuit Breaker for external search engines on 403/429, blocked Clean Mode background Discover pre-fetches, added exponential backoff on Bambu Cloud 429, and localized `model_caught` notifications in PL & EN.

## [8.4.7] - 2026-12-08

### Added
- **Spool-Finisher `.gcode.3mf` Auto-Import (PC + Android + FTPS + 3D Library):**
  - Automatically discovers sliced `.gcode.3mf` files from active print FTPS cache, printer FTPS cache, 3D Library, Downloads, and Bambu/OrcaSlicer cache (secure opaque tokens, skips unsliced `.3mf` and already-built `*_SpoolFinisher.gcode.3mf`).
  - Added `GET /api/ams/spool-finisher/candidates`, `POST /api/ams/spool-finisher/import-from-printer`, `POST /api/ams/spool-finisher/analyze-auto`, and `POST /api/ams/spool-finisher/build-auto` (JSON endpoints for full interactive Android Spool-Finisher UI!), plus automatic saving of generated `*_SpoolFinisher.gcode.3mf` to the 3D Library with recalculated `.md5`.
  - Fixed PC Spool-Finisher multi-AMS slot syntax bug (`"0:0"` / `"0:1"` / `"1:2"` parsed cleanly instead of HTTP 422).
- **Precision Filament Accounting Engine v2 (Zero Double-Counting):**
  - **Dynamic G-code Startup Overhead + M983 Flow Dynamics Detection:** Replaces flat `per_print_overhead_g` (`1.5 g`) with real pre-layer-1 extrusion (~`0.35 g` on Turbo Start / Poop Saver vs ~`2.3–2.5 g` on stock start with `M983` / live `stg_cur == 8`). Mutually exclusive with flat fallback (never double-counted).
  - **Idle Manual Load / Purge Deduction (`stg_cur == 24`):** Automatically deducts configurable purge waste (default `1.0 g`, 12 s debounce) from the active AMS/External tray strictly outside active prints (`IDLE`), respecting Dryer Feed Bypass.
  - **Spool-vs-Slicer Density Correction & Per-Material EMA Self-Calibration:** Added per-spool `density_g_cm3` (with smart subtype defaults like PLA Matte `1.32` vs Generic PLA `1.24 g/cm³`) and independent per-material EMA calibration (`PLA`, `PLA MATTE`, `PETG`, `TPU`, clamped `0–6%`, `>12–15%` outlier rejection).
  - **Dedicated AMS Color-Change Micro-Waste (`ams_change_waste_g`, default `0.10 g/swap`):** Separates print `%` multiplier from per-swap micro-waste (layer-exact on cancelled prints).
  - **Individual Empty-Spool Tare from Weighing a New Full Spool (1000 g):** `POST /api/spools/{id}/calibrate-tare` + `new_full_gross_g` on spool create + 1-click PC & Android Weigh Modal UI (`1258 g − 1000 g = 258 g` for `±1 g` kitchen-scale accuracy).
  - **Safe On-Demand Archived-Spools Calibration Preview (`GET /api/spools/calibration-preview`, `POST /api/spools/calibration-apply`):** Non-destructive preview & opt-in apply for archived spools with `≥500 g` tracked usage, `1–80 g` realistic residual, and `≤12%` drift — applies strictly to future prints (zero retroactive changes).
- **Modern Calm UI Overhaul (PC Windows + Android Companion — 100% Features Preserved):**
  - **Synced Clean Mode vs Expert Mode (`ui_experience_mode`):** Calm everyday view by default (hides RPG / 6-engine clutter), 1-click switch to Expert Mode restoring every tool instantly.
  - **1-Glance Minimalist Live Screen:** Simplified printer header (Name + 1 primary status pill + 1 clickable MQTT mode pill; technical info on 1 subtle muted subtitle line), collapsed 0% progress bar on idle, compact 1-row AI Guard (auto-expands on alert), max 3 everyday actions + collapsible `⋯ More` menu.
  - **Clean Navigation & Settings:** Segmented AMS Swap tool tabs on PC & Android, Everyday Essentials card at the top of Settings, and smart Settings Search that auto-expands matching accordions and highlights matching controls.

## [8.4.6] - 2026-12-08

### Fixed & Verified (Exhaustive Cross-App QA Audit)
- **Fixed Android `search_default_sort` HTTP 422 Save Bug:** Aligned `#st-search-sort` options in `android/assets/www/index.html` (`smart`, `popular`, `newest`) strictly with backend `PATCH /api/settings` validation so changing the default 3D search sort on Android never fails with HTTP 422.
- **Added Missing `Home Assistant` Smart Plug Type to Android Settings:** `#st-plug-type` now matches all 7 backend-supported plug types (`shelly`, `tasmota`, `tapo`, `kasa`, `tuya`, `ha`, `webhook`).
- **Removed Misleading No-Op `studio_weight_in_preset_name` Checkbox on Android:** Matches PC behavior where backend intentionally keeps preset filenames stable so Bambu Studio references never break.
- **Exhaustive Cross-App E2E QA Verification (`tests/test_v845_exhaustive_ecosystem_qa.py` + Live Browser E2E):** Verified 0 duplicate DOM IDs (`863` PC + `800` Android), 0 missing JS handlers (`472` PC + `656` Android), 0 missing Java `@JavascriptInterface` Bridge methods (`28/28`), 0 live browser console/page errors on both PC & Android, 100% settings round-trip + pair-auth security, MQTT control modes & auth FW detection, Hybrid Dual-Mode Bed Cooling runtime sweep, idempotent Android offline sync, verified ZIP backups, full G-code Studio pipeline, and bilingual PDF manuals.

## [8.4.5] - 2026-12-08

### Added
- **❄️⚡ Hybrid Dual-Mode Bed Cooling (G-code Cloud-Safe + Live LAN MQTT Together!):**
  - You can now enable **BOTH** autonomous G-code timed fan cooling (`wait_bed_cool`) AND Live LAN MQTT exact-thermistor cooling (`cool_park_center`) simultaneously in G-code Studio Wizard (PC & Android, plus a 1-click **⚡ Enable Both (Hybrid)** button):
    - In **Cloud-Safe or PC OFF**, the printer runs the autonomous overhead G-code timer and parks cleanly (zero stranded head, zero HMS errors).
    - In **Full LAN Developer Mode + PC ON**, if the bed is still above your target °C after the G-code timer, LAN MQTT safely lifts to `ZUP`, re-centers to `+10 mm` (`ZHOVER`), sweeps until the exact real bed thermistor hits your target °C, then parks and runs `M18`.
- **📋 Interactive Mode Compatibility Matrix Inside Both PC & Android Apps:**
  - Added collapsible mode matrices (`#pc-mqtt-mode-matrix-details` on PC, `#mob-mqtt-mode-matrix-details` on Android) directly inside MQTT Control Mode settings showing clearly what works in **`🛡️ Cloud-Safe`**, **`🔓 Full LAN (Developer Mode)`**, and **`📴 PC Off / Offline`**, plus a clear explanation of A1 / A1 mini silent passive cooldown (used only on ceiling-tall models `>175/251 mm` or Cloud-Safe MQTT write blocks).
- **Updated Complete Bilingual Manuals (PL + EN PDF & Markdown):**
  - Documented Hybrid Dual-Mode Bed Cooling, Mode Compatibility Matrix, A1/A1 mini passive cooldown explanation, and 100% Android Settings parity (`111 / 111`) in both bundled PDFs and Markdown docs.

## [8.4.4] - 2026-12-08

### Added & Fixed
- **100% User Settings Parity on Android (`111 / 111` Backend Settings):**
  - Added all 26 previously PC-only settings to Android Settings (neatly organized in `Backup`, `Alerts/Advanced`, and `Fleet/Cloud`, synced with PC via `PATCH /api/settings`, localized PL + EN): full PC Auto-Backup schedule/count/thumbnails/folder, all 5 local cloud-folder mirrors (Documents / Google Drive / OneDrive / Dropbox / MEGA), WebDAV & Dropbox API sync, `export_all_slicers`, `studio_weight_in_preset_name`, `search_bilingual_enabled`, `search_default_sort`, `thingiverse_api_token`, `smart_plug_auto_off_night`, `cloud_sync_interval_sec`, and remote PC desktop toggles (`start_with_windows`, `close_to_tray`, `notify_windows_toast`, `notify_browser`).
- **Real-Time MQTT Control Mode & Firmware Auth Detection (PC & Android):**
  - Android now syncs `mqtt_write_restricted`, `mqtt_write_blocked`, `mqtt_cloud_safe_mode`, `auth_locked_fw_suspected`, and `firmware_version` on **every** live `/api/dashboard` poll (not only on full bundle refresh).
  - Both PC and Android now distinguish locked/auth Bambu firmware in `Auto` mode (`⚠️ Auto (Auth FW • Cloud-Safe advised)`) from confirmed `🛡️ Cloud-Safe`, `🔓 Full LAN (Developer Mode)`, and unlocked `✅ Auto LAN`, plus display live transport + firmware explanation right in Settings (`#cfg-mqtt-mode-explain`).

## [8.4.3] - 2026-12-08

### Added & Improved
- **Full-Speed Tree Support Anti-Knock Built Into EVERY Single SpoolPilot Profile (0% Speed Slowdown!):**
  - Instead of cluttering the list with separate slower profiles, removed the 4 standalone `*_tree_antiknock` profiles (`128 → 124`) and baked full-speed anti-tree-breakage engineering directly into **ALL 119 non-vase nozzle process profiles (0.2 / 0.4 / 0.6 / 0.8 mm)** without slowing down ANY print, support, or travel speed or acceleration: `support_type="tree(auto)"`, `support_style="tree_strong"`, `tree_support_wall_count="2"`, nozzle-matched branch diameter (`2 / 2.8–3 / 3.5 / 4 mm`), `6°` flare angle, `6–8 mm` tree brim, `reduce_crossing_wall="1"`, non-crossing infill (`gyroid`/`crosshatch`/`lightning`), 2 interface layers & clean top Z-distance.
  - Upgraded **ALL 27 filament profiles** with built-in full-speed **Spiral Lift Z-Hop** (`0.5 mm` PLA, `0.6 mm` PETG/composites, `0.4 mm Slope Lift` soft TPU).
  - Updated the 1-click `.3mf` preset `🌲 Tree Support Anti-Knock — Full Speed` (for MakerWorld `.3mf` files) to preserve 100% full print/travel speeds, and added `🌲 Anti-Knock` badges on upgraded profile cards on PC & Android.
- **Visible Live MQTT Control Mode Badge (PC & Android):**
  - Added clickable live MQTT mode pills right on the PC Dashboard header (`#live-mqtt-mode-pill`) and Android Live header (`#pr-mqtt-mode-badge`) + live badge in Android Settings (`#cfg-mqtt-cloud-safe-badge`) showing immediately whether the printer is in `🛡️ Cloud-Safe (LED + Read)`, `🔓 Full LAN (Developer Mode)`, or `✅ Auto LAN (Full MQTT)`.
  - Localized the Android Advanced cooling & MQTT Settings labels in Polish and English.
- **Zero-Conflict Bed Cooling Cooperation (G-code Studio vs Settings `Keep cooling fan ON until bed cools`):**
  - `backend/gcode_analysis.py` now detects G-code Studio timed post-print cooling (`has_gcode_timed_cool`); when both are enabled on an open bedslinger (A1 / A1 mini), `backend/printer_hub.py` gracefully yields to silent passive cooldown watch once G-code cooling finishes (never screaming P1 over the purge wiper), while enclosed CoreXY gently uses Aux P2 + Chamber P3 only.
- **Android G-code Studio Smart Catalog Merge:**
  - `android/assets/www/gcode_studio_mobile.js` now preserves newer APK offline profile/preset upgrades when connected to an older PC backend, and replaces hardcoded `30` / `24` counts with dynamic counts.

## [8.4.2] - 2026-12-08

### Added
- **Complete 19-Chapter Bilingual Manuals (English & Polish, Bundled Offline):**
  - Created full English PDF & Markdown manuals (`docs/SpoolPilot_Manual_PC_Windows_EN.pdf`, `docs/DOCUMENTATION_EN.md`, `scripts/generate_manual_pdf_en.py`) and expanded Polish PDF & Markdown manuals (`docs/SpoolPilot_Instrukcja_PC_Windows.pdf`, `docs/DOKUMENTACJA_PL.md`) to 19 chapters covering every feature, setting, G-code tool, and all 4 PC/Android ON/OFF topologies.
  - Added language-aware `GET /docs/manual.pdf?lang=en|pl`, `/docs/manual_en.pdf`, `/docs/manual_pl.pdf` and bundled both PDFs + all new `backend.gcode_studio.*` modules into `build/SpoolPilot.spec`.
- **Tree Support Anti-Knock Suite (PC & Android, EN + PL):**
  - Added **4 dedicated Tree Support Anti-Knock process profiles** (`124 → 128` nozzle profiles: `0.12mm`, `0.16mm`, `0.20mm` on 0.4 mm + `0.08mm` on 0.2 mm) and reinforced existing miniature `Tree Slim` profiles with 2 branch walls + 6 mm brim + `reduce_crossing_wall`.
  - Added 1-click **`.3mf` preset `🌲 Tree Support Anti-Knock`** (`97 → 98` presets) + **Interactive Guide #53** + **Print Doctor #13** on both PC and Android.
- **Comprehensive 4-Topology & Daily Scenario Verification (`tests/test_v842_full_scenarios_and_topologies.py`):** Covers PC/Android ON×OFF topologies, idempotent offline mobile sync, marathon >300-swap color-change timelines, Wizard cooling vs Live MQTT Cloud-Safe guards, Tree Support `.3mf` patching, and bilingual PDF delivery.

### Fixed
- **Deep Duplicate & Pipeline Audit Fixes:**
  - Fixed critical `_parse_dt()` bug in `backend/recommendation_engine.py` where `s[:len(fmt)]` truncated ISO timestamps to 17 chars (causing `prints_7d` and `streak_days` to always stay `0`).
  - Fixed Color-Change Timeline marathon truncation past swap #300 (`backend/main.py`), `PREPARE` fallback when `rem_min == 0`, and PC `Number(null) === 0` coercion bug (`frontend/app.js`).
  - Fixed `backend/gcode_studio/layer_events.py` 0-based `layer_num` off-by-one on `.3mf`, added `different_settings_to_system` updates and `.gcode.3mf` `.md5` recalculation in `layer_events.py` and `calibration_towers.py`.
  - Fixed `set_bed_cooldown_watch(active_fan=True)` missing Cloud-Safe & `M140 S0`/`M104 S0` guards (`backend/printer_hub.py`), aligned `cool_bed_now` clamp to `65°C`, fixed `slow_anneal_cooldown`-only reload in `wizard_engine.py`, removed 3 dead legacy cooling wrappers in `engine.py`, and deduplicated `present_print` + `end_showcase_pose`.
  - Deduplicated `_read_zip_member_capped` (`gcode_analysis.py` → `threemf.py`), aligned `threemf.extract_color_changes` backfill, removed duplicate `safeJsonParse` in `android/assets/www/index.html`, and fixed `120`/`124` → `128` profile count drift in `frontend/i18n.js`.

## [8.4.1] - 2026-12-08

### Added
- **G-code Studio v8.4.1 Additive Upgrades (PC & Android Parity):**
  - Added **2-Profile JSON Diff** (`⚖️ Compare 2`) button & side-by-side comparison panel in PC Profile Manager (`POST /api/gcode-studio/profiles/diff`).
  - Added **1-Click `🧙 Send to Wizard End G-code`** in Custom RTTTL Melody Composer on both PC and Android, and upgraded Android offline RTTTL compilation to authentic 3-voice `M17`/`M400 S1`/`M1006` parity.
  - Added **100% Offline Service Utility G-code Macro Generator** on both PC and Android (Cold-Pull Nozzle Clean with zero `M190 R`, Bed & Chamber Heat-Soak, Safe Nozzle Swap / Hot-Tighten, and chunked `<=25mm` Color-Flush Purge) with Copy & `.gcode` download.
  - Added Android **Wizard Live Factory Diff** (`🔍 Diff` + `saved_sec`), **Deep Layer X-Ray & 10-Rule Safety Audit** (with SVG sparklines), and **Multi-Layer Event Planner** cards.
  - Added native **sliced `.gcode.3mf`** (`Metadata/plate_*.gcode`) support to Calibration Tower Suite and Multi-Layer Event Planner.
- **Alerts & Live Workshop Telemetry:**
  - Wired daily maintenance reminders (`check_daily_maintenance_reminders`) and AMS High Humidity push alerts (`notify_ams_humidity`, `ams_humidity_alert_pct`, 6h cooldown + 5% hysteresis, excluding open AMS Lite).
  - Wired `maintenance_warn_before_hours` into maintenance status serialization and live `°C`/`°F` conversion across PC & Android temperatures, AMS, and Bed Cooldown UI.

### Fixed
- **Critical Backend & Driver Fixes:**
  - Fixed `TypeError` in `backend/notifier.py` (`discord_only=False` keyword-only arg) that broke `ntfy.sh` pushes and aborted Discord pushes.
  - Fixed `OperationalError` in `backend/printer_hub.py` `auto_archive_empty_g` SQL (replaced invalid drying column names with `drying_started_at`, `drying_until`, `drying_target_temp`).
  - Hardened `backend/smart_plug.py` (`math.isfinite` guard against `NaN` temp bypass + Kasa/Tuya cleanup), `MoonrakerDriver` / `OctoPrintDriver` (`IDLE` stale field zeroing & `FAILED` priority over `OFFLINE`), `PrusaLinkDriver` (DigestAuth cache + 401 fallback + job reset), and `base.py` snapshot stream wall-clock deadlines.
- **G-code Studio Edge-Case & Theme Polish:**
  - Fixed `gcode_inspector.py` `M622.1 S1` false `FAIL`, `M620 M` false `WARN`, consecutive `; CHANGE_LAYER` / `; LAYER_CHANGE` double-counting, `G90`/`G91` tracking, empty/binary upload rejection, RTTTL newline injection sanitization, and non-dict profile diff validation.
  - Polished Workshop Light & OLED Pure Black theme contrast across PC & Android (including G-code Studio cards, active pills, Quick Start headers, and status chips) and translated Android Add Printer modal into Polish.
  - Updated `build_apk.ps1`, `Publikuj-Na-GitHub.ps1`, and `scripts/generate_manual_pdf.py` to derive versions dynamically and check for Gemini key leaks.

## [8.4.0] - 2026-12-08

### Added
- **G-code Studio v8.4.0 Additive Power Suite (`backend/gcode_studio/`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `gcode_studio_offline.js`):**
  - Added **Calibration Tower Suite** (`calibration_towers.py` + `POST /api/gcode-studio/tools/calibration-tower`) supporting Pressure Advance K-Factor (`M900 K`), Flow Rate (`M221 S`), Print Speed (`M220 S`), and Part Cooling Fan (`M106 P1`) towers on `.3mf` and `.gcode` with Z-height ruler tables.
  - Added **Deep G-code Layer X-Ray & 10-Rule Hardware Safety Inspector** (`gcode_inspector.py` + `POST /api/gcode-studio/tools/inspect-layers`) with inline SVG Nozzle/Bed/Fan/Speed sparklines, pause/toolchange event logs, and 10 safety checks.
  - Added **Multi-Layer Event Planner** (`layer_events.py` + `POST /api/gcode-studio/tools/inject-layer-events`) to schedule multiple pauses, M600 swaps, beeps, temp/speed/fan changes, or safe custom commands at Layer `#` or `Z mm`.
  - Added **Custom M1006 Melody Composer & RTTTL Ringtone Importer** (`melody_composer.py` + `POST /api/gcode-studio/melodies/parse-rtttl` + 100% offline Android JS mirror) with live Web Audio preview.
  - Added **Live Factory-vs-Custom Diff View** + `saved_sec` badge in Wizard, **Profile Diff** (`POST /api/gcode-studio/profiles/diff`), and searchable 100% offline **Bambu Lab G-code Cheat Sheet** (`gcode_reference.py` + `GET /api/gcode-studio/reference`).
- **14 New Workshop Settings & Themes (Windows PC + Android Parity):**
  - Added Workshop Themes (`Dark Slate`, `OLED Pure Black`, `Workshop Light`), UI Density (`Comfortable` / `Compact`), Temperature Unit (`°C`/`°F`), PEI Wash Reminder interval (`pei_wash_interval_prints`), Maintenance Due alert toggle + lead warning (`maintenance_warn_before_hours`), AMS High Humidity alert (`ams_humidity_alert_pct` + `notify_ams_humidity`), Saved Quote Defaults (`margin`/`VAT`/`waste`/`risk`), New Spool Defaults (`tare`/`diameter`), Auto-Archive Empty Spools (`auto_archive_empty_g`), and Android Tapo/Tuya Smart Plug fields + Clear Gemini Key.
- **Repository & Documentation Completeness:** Added `CONTRIBUTING.md` and `SECURITY.md`, updated `README.md`, `README_PL.md`, `ROADMAP.md`, `docs/DOKUMENTACJA_PL.md`, and `docs/INSTRUKCJA_GITHUB.md` to v8.4.0.

### Fixed
- **CI, Teardown Warnings & Cross-Layer Bugs:**
  - Eliminated `aiosqlite` `RuntimeError: Event loop is closed` teardown thread warnings via cancellation-safe `get_db()` and tracked `PrinterHub` background tasks.
  - Upgraded all GitHub Actions workflows to Node 24-compatible actions (`checkout@v6`, `setup-python@v6`, `setup-node@v6` + Node 22, `setup-java@v5`, `upload-artifact@v6`, `download-artifact@v7`), added cross-file version parity & Static EN Gate to `ci.yml`, fixed `installer.iss` dynamic filename and Stream Deck `manifest.json`.
  - Fixed G-code Studio File Analyzer truncation (now displays all metrics + safety warnings), Wizard CLI test output formatting, Android `available_printers` loading, and dynamic catalog counts (`97`/`124`/`27`).
  - Fixed EN/PL i18n gaps on Windows & Android, fixed Android `#mob-lang` overwriting PC language, aligned Android defaults (`0.75`/`100 g`), and added strict enum/HH:MM/webhook validation in `PATCH /api/settings`.

## [8.3.95] - 2026-12-08

### Added
- **Full Windows PC Settings & Feature Parity (`frontend/index.html`, `frontend/app.js`, `frontend/i18n.js`, `desktop_app.py`):**
  - Added Dashboard Live Printer Camera viewer (`/api/camera/snapshot` + `/api/camera/stream`), `💡 LED` chamber light toggle, and Print Speed selector (`Silent`/`Standard`/`Sport`/`Ludicrous`).
  - Added Bambu Cloud Logout, Cloud Region (`global`/`cn`), Manual Printer Reconnect, Maintenance Hours Offset editor, Orders CSV export, `🧼 Washed PEI` button + counter badge, and Slicer Duplicate Preset Cleanup.
  - Exposed missing settings: `printer_purchase_price_pln`, `energy_night_start`/`end`, `dry_days_pa_tpu`, `notify_low_spool`, `smart_plug_off_nozzle_c`, `backup_include_thumbnails`, `export_all_slicers`, 3D Model Search preferences (`search_bilingual_enabled`, `search_default_sort`, `thingiverse_api_token`), `Clear Gemini API Key` + `✓ Saved` badges, and Windows Desktop toggles (`start_with_windows`, `close_to_tray`).
- **Full Android Companion Settings & Feature Parity (`android/assets/www/index.html`, `backend/main.py`):**
  - Expanded `/api/mobile/bundle` and Android Settings panes with Night Tariff toggle & hours, Print Automation toggles, Notification Event toggles + Quiet Hours start/end + paired webhooks/test alert, separate `dry_days_pa_tpu`, AI Guard advanced tuning + Test Gemini Key, Smart Plug enable + `kasa`/`webhook` + nozzle cutoff temp, Bambu MQTT Control Mode selector, Cloud/Slicer sync toggles, `csv_delimiter`, `auto_check_updates`, Orders CSV export, and remote PC `.zip` backup trigger.
  - Added Stop Print (double-confirm), Print Speed selector, `🧼 Washed PEI`, Delete inactive Fleet Printer, Cloud Detect Printers / Access Code / Full History actions, Runtime Hours Offset edit, Slicer Calibration Import & Duplicate Cleanup, Spool Undo-Finish, and Print Detail Edit/Grams / Cloud Resync / `.3mf` Download / Studio Reopen / Restore-Grams on Delete.

### Fixed
- **Pass-4 Cross-Layer & Platform Bugs (`backend/main.py`, `printer_hub.py`, `desktop_app.py`, `frontend/app.js`, `android/`):**
  - Fixed `POST /api/ams/auto-refill-bridge` missing `"rgba"` fallback and `"printer_id"` in `spoof_record`, fixed Cloud-Safe auto-clear in `PrinterHub._maybe_auto_restore_ams_refill_spoof`, fixed `PATCH /api/printers/{id}` empty `ip_address` wiping, and gated `POST /api/ams/lite-unlock` with HTTP 409 in Cloud-Safe mode.
  - Fixed multi-AMS slot dropdowns (B1–D4 & AMS HT) on both Windows and Android, fixed `low_spool_threshold_g = 0` clamp, synchronized dual `bed_cooled_temp_c` inputs, made Windows tray menu language switch dynamically, and replaced hardcoded `36°C`/`35°C` cooling thresholds in `desktop_app.py` and `/mini-hud`.
  - Fixed Android `#st-studio-sync` key (`studio_auto_sync_spools`), unpaired LAN HTTP 403 settings deadlock, `PrintProgressService` quiet hours + `notify_*` + live `bedTargetCooldownC` reload, `MainActivity.triggerShortVibration()` `haptic_enabled` check, offline settings queue coalescing, `armBedCooldown()` PC sync, and CSV delimiter support.

## [8.3.94] - 2026-12-08

### Fixed
- **Pass-3 Full-Codebase Deep Audit — 32 Verified G-code Safety, Android Offline/Java, Security, Multi-Printer & Parser Fixes:**
  - **G-code Studio Hardware Safety & Wizard (`backend/gcode_studio/engine.py`, `wizard_engine.py`, `android/assets/www/gcode_studio_offline.js`):**
    - Replaced non-greedy `M623` regexes in `disable_clump_detect` and `disable_timelapse` with balanced `M622/M623` block removal so Bambu Studio 2025/2026 nested blocks leave zero orphan `M623`/`SKIPPABLE_END` lines while remaining compatible with pre-2025 G-code.
    - Fixed `_apply_short_prime_line` on full-size Bambu Lab A1 (256×256) to clamp `prime_y` to `-0.5` (not `-2.5`) and lift `G0 Z5` before `M109` and `F30000` rapid travel.
    - Preserved `G4 S120` Heat Soak when `disable_bed_leveling` / `abl_mode="skip"` runs on full-size A1, made `force_full_calibration` / `abl_mode="force"` inject `M1002 set_flag` before `judge_flag` on A1, sanitized `build_plate` against G-code injection / `re.PatternError`, and added `"Engineering Plate"` to `_wizard_plate_to_bambu`.
  - **Android Java & WebView Offline Sync (`MainActivity.java`, `PrintProgressService.java`, `android/assets/www/index.html`):**
    - Fixed `ReferenceError: save is not defined` crash in offline `enableMobDryerFeed()`/`disableMobDryerFeed()`.
    - Fixed offline sync queue data loss on negative temp IDs in `queueOrPushOp()`, routed `saveSpoolFromEditor()` through `queueOrPushOp()`, preserved offline-restored temp spools, and fixed in-flight delete races for temp shopping/queue/order items.
    - Preserved saved `access_code` and `api_key` across redacted PC responses in `pollPcExtras()` and `mergeBundleIntoStore()`, and stopped active Cloud MQTT sessions immediately on `mobBambuCloudLogout()`.
    - Added `onPermissionRequestCanceled` + `try/catch (IllegalStateException)` for camera permission requests and detached UI listener in `onBackPressed()` for Android 12–15 Background Watch FGS promotion.
    - Fixed widget 🔄 Refresh (`ACTION_PUSHALL`) during offline/reconnect backoff via `wakeOrRetryIfOffline()` and bounded MQTT packet buffer allocations against OOM.
  - **Security, Multi-Printer, Parsers & Bambu Studio (`backend/main.py`, `gcode_analysis.py`, `threemf.py`, `bambu_studio.py`, `qr_nfc_pricing.py`, `frontend/app.js`):**
    - Redacted `dev_access_code` for unpaired LAN callers in `GET /api/cloud/devices`, enforced `_request_has_pair_auth` on Cloud login/verify/token/logout, and restricted `reveal-path` & local `bambu-connect://` launches to loopback.
    - Added multi-printer `printer_id` session guards and `hub.reload_active_printer_meta()` across `assign_slot`, pause swap, Virtual RFID, and Dryer Feed; remapped nested negative `spool_id` in `queue_add`/`queue_patch`/`print_manual` sync-ops; aligned `POST /api/pricing/calculate` with active printer `avg_watts`; and changed launched queue status to `'launched'` so `✅ Done` completes without HTTP 409.
    - Fixed spaceless `;LAYER_CHANGE`/`;FLUSH_START`/`;FEATURE:` parsing in `gcode_analysis.py`, added bounded ZIP line streaming (`iter_zip_lines_bounded`), fixed dotted spool stem cleanup, External Spool (`EXT`) calibration matching, and tombstoned preset skipping in `bambu_studio.py`, and rejected empty/non-numeric NFC weigh input before `Number(...)`.

## [8.3.93] - 2026-12-08

### Fixed
- **Pass-2 Deep Audit Across All Remaining Modules — 41 Verified Security, Driver, 3MF/Mesh, Updater, Camera, Desktop, Android & Stream Deck Fixes:**
  - **Offline Dryer Sync Reconciliation (`backend/main.py`):**
    - Reconciled backdated offline `dryer_stop` operations (`completed_at`) against dryer timers already auto-completed by `_auto_complete_expired_dryers` while the PC woke up first, updating the existing `spool_drying_logs` row and `spools.last_dried_at`/`last_dried_hours` in place instead of silently dropping the real earlier stop time.
  - **Security & SSRF Hardening (`backend/lan_discovery.py`, `backend/preflight_and_spoolman.py`, `backend/notifier.py`, `backend/slicer_bridge.py`, `backend/drivers/base.py`, `backend/updater.py`):**
    - Locked down `discover_lan_printers(custom_targets=...)` to bounded private/loopback IPs and valid ports with semaphore/timeout, validated SSDP `Location` IPs, and closed `_probe_bambu_tls` sockets in `finally:`.
    - Blocked query/fragment `/api/v1/spool` bypasses and metadata/link-local/multicast IPs in `fetch_spoolman_live_spools`.
    - Blocked trailing-dot metadata/localhost and shorthand IPv4 (`127.1`) SSRF bypasses in `notifier.py` and offloaded DNS checks to `asyncio.to_thread` so notifications never block the event loop.
    - Rejected Windows UNC/SMB paths (`\\host\share`) and handled invalid path `OSError` in `open_in_slicer`; guarded OrcaSlicer/PrusaSlicer `mkdir` errors so remaining slicers still export.
    - Stripped `X-Api-Key`/`Authorization` on cross-host HTTP redirects in camera snapshot fetching (`backend/drivers/base.py`), rejected empty-host URLs in `normalize_host_and_base_url`, and fixed `boundary=---` MJPEG frame truncation.
    - Enforced `Content-Length` truncation verification and redirect-limit errors (preventing stale `.part` promotion) in `_stream_verified_download`, and cleaned up partial `pre_update_backup_*.zip` on failure.
  - **Multi-Vendor Printer Drivers, Camera & Desktop App (`backend/drivers/bambu_driver.py`, `backend/drivers/octoprint_driver.py`, `backend/camera_stream.py`, `desktop_app.py`):**
    - Added `_hub_matches_printer()` guard to `BambuPrinterDriver.pause()`/`resume()`/`stop()`/`get_slots()` so multi-printer setups never control the wrong printer; fixed stale `RUNNING` state when offline and IPv6 host matching.
    - Fixed `OctoPrintDriver.get_status()` classifying `"Offline after error"` as `OFFLINE` (`online=False`) instead of `online=True, state="FAILED"`.
    - Prevented port 6000 single-socket contention during the 8s idle grace window in `CameraBroadcaster`, fixed `stream_mjpeg` missed-wakeup stalls during `yield`, and percent-encoded `access_code` / bracketed IPv6 in RTSPS URLs.
    - Made `DesktopController._shutdown_backend_gracefully()` idempotent/thread-safe with `logging.shutdown()` before tray exit, and closed leaked SQLite handle in `_maybe_migrate_legacy_appdata`.
  - **3MF/OBJ Mesh Engine, AMS Swap, Model Hub & Recommendations (`backend/mesh_engine.py`, `backend/ams_swap.py`, `backend/preflight_and_spoolman.py`, `backend/model_hub.py`, `backend/recommendation_engine.py`):**
    - Upgraded `_read_3mf_triangles()` to honor `<model unit>`, `<build>/<component>` 4×3 affine transforms, >8 object files, and per-model/vertex error isolation; fixed tab-delimited OBJ parsing & vertex index preservation on bad `v` lines; guarded infinite-coordinate `OverflowError`/`ValueError` crashes and `cost_per_kg=""`/`nan` in `build_smart_studio_3mf`.
    - Fixed multi-plate `.gcode.3mf` Plate 2+ gram calibration in `ams_swap.py` and `preflight_and_spoolman.py`, preserved `safety_margin_g=0.0`, handled corrupt/encrypted ZIP members cleanly, and fixed shadowed `PAHT` density (`1.18`).
    - Sanitized MakerWorld filenames on Windows (`:`, `?`, `*`, `<`, `>`), fixed `0g` per-slot filament cost/readiness fallback, added engineering materials (`PA`, `PC`, etc.) to `passes_pro_filters_24`, excluded archived spools in `enrich_model_pro_metadata`, forwarded `design_id` in `import_from_any_3d_url`, and fixed `KeyError`/`TypeError` & returned `taste_profile` in `recommendation_engine.py`.
  - **Android `MqttHelper.java`, Desktop `gcode_studio.js` & Stream Deck (`pi.js`, `pi.html`, `svg_renderer.js`):**
    - Included non-default `:port` in `Host` header and skipped body reads on `HEAD`/`204`/`304`/`1xx` responses in `MqttHelper.httpsViaDirectIpSni`.
    - Eliminated duplicate concurrent `/profiles` fetches with `mgrSeq` sequencing, cleared stale `mgrEditing`/`wizEditingPath` after cleanup, and fixed `gsSelectMelody()` vs `gsSetMelodyVol()` race in `frontend/gcode_studio.js`.
    - Fixed Stream Deck PI Server URL reset/leak, focused-input clobbering, disconnect AMS label reset, `min` alignment, and non-numeric `NaN%` guards in `svg_renderer.js`.

## [8.3.92] - 2026-12-08

### Fixed
- **Bulletproof Data-Directory Isolation & Updater / Sandbox Safety Guards (`desktop_app.py`, `backend/updater.py`, `backend/backup_sync.py`, `backend/main.py`):**
  - Added `_sanitize_frozen_temp_data_dir_env()` in `desktop_app.py` so an installed Windows `SpoolPilot.exe` can **never** inherit a temporary `%TEMP%` `SPOOLPILOT_DATA_DIR` / `BAMBUSPOOL_DATA_DIR` override and open an empty database instead of the user's real `SpoolPilotData`.
  - Exposed `data_dir_hash` on `GET /api/updater/status` and updated `DesktopController.ensure_backend_running()` to reject attaching the UI to any backend on port 8090 serving a different `data_dir`.
  - Hardened `backend/updater.py` with `_is_temp_data_dir()` and `_sanitized_installer_env()` so Windows installers are never launched from a temporary sandbox and temp env overrides are stripped before spawning Inno Setup.
  - Added `_is_isolated_temp_runtime()` in `backend/backup_sync.py` and `backend/main.py` so temporary sandboxes/tests never write to `Documents/BambuSpool_Backups`, `Documents/BambuSpool_Eksporty`, cloud sync folders, `Downloads` watcher, Bambu Studio preset cleanup, Explorer, or `os.startfile`.

## [8.3.91] - 2026-12-08

### Fixed
- **Full-Project Deep Bug Audit & 35 Hardening Fixes Across Backend, Printer Hub, Cloud, G-code Studio, PC UI, Android & Stream Deck:**
  - **Printer Hub & Accounting (`backend/printer_hub.py`, `backend/bambu_cloud.py`, `backend/bambu_ftp.py`, `backend/ai_guard.py`, `backend/smart_plug.py`):**
    - Fixed `wait_for_finalizations()` cancelling slow in-flight print finalization tasks on timeout (`asyncio.wait` instead of `asyncio.wait_for(gather)`), preventing silently dropped spool deductions on REST printers with slow/unreachable webcams.
    - Fixed mid-print spool swaps on REST/non-3MF single-spool prints deducting 0g when the finished old spool was archived, and fixed split ratio math on cancelled prints (`swap_pct / max_progress`).
    - Fixed Cloud MQTT 180s handover leaving the printer frozen as `ONLINE` on reconnect errors, and fixed Cloud-only MQTT watchdog stopping `pushall` probes after the first offline transition.
    - Fixed `_fetch_and_parse_active_3mf()` race dropping `settings_json`/`objects_json` or leaking temp `.3mf` files, guarded `_maybe_auto_restore_ams_refill_spoof()` by active `printer_id` and MQTT send success before clearing DB, fixed H2D dual-nozzle `nozzle_2_target` staying stuck when turned off (`0°C`), fixed AMS HT/External slot labels & empty-string fallback in `_check_filament_mismatch()`.
    - Preserved `-CF`/`-GF` material variants and longest-key-first matching in Bambu Cloud Filament Manager ID resolution, sent `TYPE I` and restored `PROT P`/`PROT C` fallback on `error_perm` in `bambu_ftp.py`, reset AI Guard alert cooldown in `reset_session()`, and fixed webhook smart-plug initial `is_on` status.
  - **Backend Security, Validation & Lifecycle (`backend/main.py`, `backend/db.py`, `backend/backup_sync.py`):**
    - Enforced `is_pair_auth` on `PATCH /api/settings` `clear_gemini_api_key`, fixed misspelled secret blocklist keys (`smart_plug_password`, `smart_plug_local_key`, `smart_plug_device_id`, `thingiverse_api_token`) in JSON bundle import, allowed `ams_id=255` (External) & `128..135` (AMS HT) in `PauseSpoolSwapRequest`, added finite/range validation to `SpoolUndoFinishRequest`, capped chunked upload reads across 6 endpoints (`_read_upload_capped`), rejected invalid/incomplete `virtual_rfid` requests in `/api/ams/lite-unlock`, added `cloud_deleted` to `db.py` schema/migrations, and tracked/cancelled all background `asyncio` tasks on shutdown.
  - **G-code Studio (`backend/gcode_studio/engine.py`, `backend/gcode_studio/router.py`, `android/assets/www/gcode_studio_offline.js`):**
    - Added full `raw_max_z` ceiling & `by object` collision guards to raw `.gcode` Anti-Ooze Clean Tip (no unchecked `G91; G1 Z3.0` or `F30000` snaps on tall/unknown/by-object raw files), excluded `sync_info = delete` tombstones from superseded profile scans, fixed case-only profile renames on Windows (`old_j.name != new_j.name`), and wired `mode="safe"` filtering in `POST /api/gcode-studio/install-process`.
  - **PC Frontend, Android WebView, Android Java & Stream Deck (`frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html`, `android/assets/www/gcode_studio_mobile.js`, `android/src/app/bambuspool/MainActivity.java`, `PrintProgressService.java`, `integrations/streamdeck/.../bin/core.js`):**
    - Aligned `#inp-workshop-bed-cool-temp` `max="80"` with Notifications so `#form-settings` is never silently blocked by collapsed HTML5 validation.
    - Made Android offline Bambu Cloud spool pushes sequential with shared `claimedIds` (preventing duplicate `cloud_spool_id` binding and `httpPool` storms), enforced FIFO flushing in `queueOrPushOp()`, preserved offline edits to temp-ID Print Queue jobs, guarded 10 HTTP `JSON.parse()` calls with `safeJsonParse()`, and updated mobile G-code Studio melody volume live preview & playback.
    - Persisted SAF export content to a cache temp file across Android Activity recreation, wrapped legacy `requestPermissions()` in `runOnUiThread()` with `CacheFileProvider` sharing fallback on Android 8–9, returned boolean FGS status from `PrintProgressService.promoteForeground()`, and fixed Stream Deck WebSocket reconnection + non-destructive `testConnection` when changing Server URL.

## [8.3.90] - 2026-12-08

### Fixed
- **Live Active Spool Display During Post-Print Unload/Cooling & External Spool Prints (`backend/main.py`, `backend/printer_hub.py`, `android/assets/www/index.html`):**
  - Fixed `_compute_active_print_filament()` falling back to `Slot A1` (and triggering false runout shortage alerts) when `tray_now = 255` (filament unloaded during End G-code cooling or mid-swap) or when printing from an unassigned External Spool.
  - Added strict priority resolution via live `active_slot` (AMS + External locked), `sess.active_trays_seen[-1]`, `ams_mapping` (with single-slot offset fallback in `plan_slots_to_trays`), and `.3mf` color-mismatch guard, plus `_lastPrintingTrayNow` tracking on Android standalone live MQTT.

## [8.3.89] - 2026-12-08

### Fixed
- **Bulletproof Offline-PC Android Persistence & Bambu Handy Sync (`android/assets/www/index.html`, `android/src/app/bambuspool/MainActivity.java`):**
  - Enforced immediate `persist(true)` on every offline queued operation (`queueOrPushOp`, spool save, weigh-in, quick-deduct) and added `flushPersistNow()` inside `MainActivity.onPause()` so swipe-killing the app immediately after an offline edit never drops queued changes.
  - Triggered Bambu Cloud `deleteSpoolInBambuCloud(..., { force: true })` and `pushSpoolWeightToBambuCloud(..., { force: true })` **after** `queueOrPushOp` confirms the PC is unreachable so a stale `wifi_lan` state right after turning off the PC never skips Bambu Handy sync.
  - Back-patched returned `cloud_spool_id` from Bambu Cloud `POST` directly into pending offline `spool_create` operations in `store.pending_ops` for deterministic PC wakeup reconciliation.

## [8.3.88] - 2026-12-07

### Fixed
- **Bambu Cloud Filament Manager & Bambu Handy Sync Overhaul (`backend/bambu_cloud.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Added automatic Bambu Cloud cleanup (`DELETE /my/filament/v2/{id}` with `?id=` and `PUT netWeight=0` fallback for OEM RFID spools) when spools are finished, archived, or deleted on PC or Android.
  - Added safe 1-to-1 non-RFID matching (Pass 6) on PC and Android to link pre-existing Bambu Handy & SpoolPilot spools without creating duplicates while keeping multiple identical rolls separate.
  - Upgraded `PUT` to sync color, vendor, filament name, and notes (with automatic weight-only fallback on HTTP 400/422 for OEM RFID spools) and expanded `GET` pagination to 2,000 spools on both PC and Android.
  - Wired `POST /api/cloud/sync` and `POST /api/slicers/export-spools` to always run Bambu Cloud Filament Manager sync, shortened background Handy sync cadence to 3 minutes, added Android `POST`/`DELETE` parity, surfaced Cloud API errors honestly in PC UI toasts, and fixed zero-value cost/energy setting traps in `bambu_cloud.py`.

## [8.3.87] - 2026-12-07

### Fixed
- **G-code Studio — Fast 6s Anti-Ooze Clean Tip & Tall-Model Wiper Guard (`backend/gcode_studio/engine.py`, `backend/gcode_studio/i18n_en.py`, `android/assets/www/gcode_studio_offline.js`):**
  - Eliminated the 45–110 s post-unload fan roar over the purge wiper by replacing blocking `M109 S140` with immediate `M104 S0` + crisp 6-second Bambu-native tip-freeze (`M106 P1 S255` → `M400 P6000` → `M106 P1 S0`).
  - Guarded inward wiper snaps (`G1 X0` / `G1 X-28.5`) behind `{if max_layer_z <= safe_ceiling && print_sequence != "by object"}` with full-ceiling Z-lift first so tall / `by object` prints stay parked safely off-bed.
- **G-code Studio — Direct-Center Airflow for Timed & Live LAN MQTT Post-Print Cooling (`backend/gcode_studio/engine.py`):**
  - Removed the faulty `-14 mm` Y-offset across `_detect_printer_envelope`, `_apply_unified_post_cooling`, and `_apply_cool_park_center` so Bambu Lab A1 / A1 mini wrap-around ducts blow dead-center onto both small and large prints in Timed G-code and Live LAN MQTT modes.
- **Filament Usage Self-Learning Parity (`backend/gcode_analysis.py`, `backend/bambu_cloud.py`, `backend/printer_hub.py`, `android/assets/www/index.html`):**
  - Applied `waste_multiplier_pct` + single `per_print_overhead_g` consistently in PC Bambu Cloud sync, Android standalone Cloud sync, and non-3MF / single-spool LAN fallback deductions.
  - Preserved manually configured `waste_multiplier_pct > 6%` (up to `15%`) during weigh-in / Finish Spool self-calibration instead of truncating down to `6.0%`.

## [8.3.86] - 2026-12-07

### Changed
- **Simpler, Cleaner Windows PC GUI (100% Features Preserved):**
  - Defaulted Settings to the focused **Printers & Cloud** category (keeping **All** and cross-category instant search), cutting initial view height by 69% and visible inputs by 84%.
  - Eliminated duplicate offline badges and bright-green `OFF` text on the Dashboard, kept cooldown watchers on a single aligned row, and compacted Spool cards into a cleaner 3-column layout with calmer elevation contrast and zero clipped placeholders.
- **Simpler, Cleaner Android Companion GUI (100% Features Preserved):**
  - Converted the always-visible sticky Global Search bar into a 1-tap `🔍` header toggle (reclaiming 48 px on every pane and removing double search bars).
  - Compacted the Spools warehouse summary into a single bar and redesigned spool cards with inline progress bars and horizontal action buttons.
  - Collapsed G-code Studio's `Apply to File` dock into an auto-expanding fold and paginated presets (15 per page + **Show more / Show all**), cutting G-code Studio scroll height from 20,622 px (24.4 screens) to ~2,590 px (~3 screens).

### Fixed
- Fixed PC sidebar `.nav-tabs` horizontal flex-wrap overflow bug when contextual sub-groups expand.
- Fixed Android Dashboard stuck Quick Start onboarding card by calling `renderLive()` inside `renderTabContent("live")` and guarded `Bridge.startMqtt(...)`.
- Fixed stale Polish/English text in PC Quote Calculator after `PL ↔ EN` language switch via synchronous `renderQuoteResultsBox()`.
- Enforced strict HTTP 400 validation on `POST /api/gcode-studio/install-process` and isolated Bambu Studio system profile directory lookup via `_get_bambu_exe()`.

## [8.3.73] - 2026-12-06

### Added
- **Android Mobile Wizard Parity — Z-Hop Settings & Live LAN MQTT Cooling (`android/assets/www/gcode_studio_mobile.js`, `android/assets/www/index.html`):**
  - Added the full **🔼 Z-Hop & Nozzle Clearance (Extruder)** section to Android G-code Studio → **Wizard** (`☰ More → G-code & Profile Studio → Wizard`) with 7 one-click situation chips, all 4 Bambu Studio controls (`z_hop`, `z_hop_types`, `retract_lift_above`, `retract_lift_below`), and an inline mode guide.
  - Added **❄️💨 Live Cooling to Exact °C (LAN MQTT)** + **🎯 Live LAN MQTT Target Bed Temp (°C)** (`cool_park_center`, `cool_target_temp`) with automatic mutual exclusion in Android's Wizard, plus updated Android Quick Search keywords (`Z-Hop`, `94 Presets`).

## [8.3.72] - 2026-12-06

### Added
- **Z-Hop Settings & Situation Presets in G-code Studio (`backend/gcode_studio/engine.py`, `backend/gcode_studio/wizard_engine.py`, `backend/gcode_studio/i18n_en.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_offline.js`):**
  - Added 7 situation-tailored Z-hop presets (`zhop_off`, `zhop_spiral_04`, `zhop_slope_04`, `zhop_overhang_06`, `zhop_safe_08`, `zhop_miniatures_02`, `zhop_custom`) in **G-code Studio → Presets** (both `.3mf` overrides including `filament_z_hop` / `reduce_crossing_wall` and Bambu Studio Printer Profile JSON export).
  - Added a dedicated **Z-Hop & Nozzle Clearance (Extruder)** section in **G-code Studio → Wizard** with 7 one-click situation pills, full Bambu Studio controls (`z_hop`, `z_hop_types`, `retract_lift_above`, `retract_lift_below`), an inline mode reference guide, and lossless/heuristic profile reload support.

## [8.3.71] - 2026-12-06

### Added
- **Direct Target Bed Temperature Controls for Live LAN MQTT Cooling (`frontend/gcode_studio.js`, `frontend/index.html`, `frontend/app.js`, `backend/gcode_studio/*`, `backend/gcode_analysis.py`, `backend/printer_hub.py`):**
  - Added per-profile **Live LAN MQTT Target Bed Temp (°C)** (`cool_target_temp`, `20–65 °C`) directly inside G-code Studio Wizard, emitted as `TARGET=<temp>` in the End G-code marker and honored by `PrinterHub` over the global default.
  - Added an inline `≤ [35] °C` input right next to the **Active Fan Bed Cooldown** checkbox in **Settings → Workshop** (synced 1:1 with `bed_cooled_temp_c`).

## [8.3.70] - 2026-12-06

### Fixed
- **Deduplicated Post-Print Cooling Options (`frontend/gcode_studio.js`, `backend/gcode_studio/wizard_engine.py`, `backend/gcode_studio/engine.py`):**
  - Clarified **Timed Cooling in G-code (Offline)** vs **Live Cooling to Exact °C (SpoolPilot LAN MQTT)** labels and enforced mutual exclusion in the Wizard UI (`cool_park_center` auto-unchecks `wait_bed_cool`, `present_print`, and `end_showcase_pose`, and vice versa).
  - Added hard backend deduplication in `wizard_engine.py` and all 3 `engine.py` preset appliers so combining Live LAN MQTT with timed cooling never emits two back-to-back overhead cooling sweeps.

## [8.3.69] - 2026-12-06

### Added & Improved
- **Live +10 mm Overhead Fan Sweep Over Model Until Exact Target Bed °C (`backend/gcode_studio/engine.py`, `backend/gcode_analysis.py`, `backend/printer_hub.py`, `frontend/*`, `android/assets/www/gcode_studio_offline.js`):**
  - Upgraded `_apply_cool_park_center()` (`cool_park_center_mqtt` / Wizard `cool_park_center`) to lift `Z + 15 mm`, center over the printed model (`first_layer_center_no_wipe_tower`, `-14 mm` Y duct offset), settle to `+10 mm` above the tallest layer, keep steppers energized (`M18` guarded inside `{else}`), and emit evaluated `MQTT_COOL_SWEEP_SAFE` footprint bounds strictly inside `{if max_layer_z <= max_z - 5 && print_sequence != "by object"}`.
  - Added `PrinterHub._run_active_cool_sweep_loop()` (smooth 9-point inset-ring X/Y-only sweep at `F900` clamped to `[bed_min..bed_max]`, never moving Z) and `_finish_active_cool_and_park()` (atomic `M106 S0` + Z-lift + park aside + present build plate forward + `M18`) triggered when `bed_temp <= bed_cooled_temp_c`, on 25-minute timeout, on manual Cancel/Clear Plate, or immediately on already-cooled plates; starting a new print cancels the loop without emitting G-code.

## [8.3.68] - 2026-12-06

### Added
- **Closed-Loop Active Bed Cooldown via LAN MQTT (`backend/printer_hub.py`, `backend/gcode_analysis.py`, `backend/db.py`, `backend/main.py`, `frontend/*`):**
  - Added `PrinterHub.set_cooling_fans(on)` (`M106 P1 S255`/`S0` on A1/A1 mini; `P1`/`P2`/`P3` on enclosed P1/X1/P2/H2) with a 3-second post-`FINISH` firmware-reset guard (`_reconfirm_active_cool_fan`), live `bed_temp <= bed_cooled_temp_c` shutoff, optional 3× LED flash on cooldown completion, 25-minute ambient safety timeout, new-print protection (never sends `M106 S0` mid-print), live cooldown banner indicator, and **Settings → Workshop** toggle `active_fan_until_bed_cooled`.
- **Collision-Guarded Center-Park End G-code (`backend/gcode_studio/engine.py`, `backend/gcode_studio/wizard_engine.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_offline.js`):**
  - Added G-code Studio preset `cool_park_center_mqtt` and Wizard toggle `cool_park_center` (`_apply_cool_park_center()`): lifts `Z + 15 mm` FIRST, centers the part-cooling fan duct directly over the print/bed (`X90 Y76` A1 mini, `X128 Y114` A1/CoreXY), blocks over-bed travel on `print_sequence == "by object"` or ceiling-height models, suppresses conflicting off-bed park / warm-bed moves, and automatically engages SpoolPilot LAN MQTT cooling via `GcodeAnalysis.wants_mqtt_bed_cool`.

## [8.3.67] - 2026-12-06

### Fixed
- **Real 3× LED Blink on Print Finish via LAN MQTT (`backend/printer_hub.py`, `backend/gcode_analysis.py`, `backend/gcode_studio/engine.py`, `backend/main.py`, `frontend/*`):**
  - Added `PrinterHub.blink_chamber_light()` to physically flash the Bambu camera/chamber LED 3× over LAN MQTT (`ledctrl`) on print completion (fixing A1 / A1 mini / P1S where firmware ignores G-code `M960 S5`), automatically triggered by either the G-code Studio LED Blink preset (`wants_led_blink`) or the new **Settings → Workshop** `blink_led_on_finish` toggle; upgraded G-code `_apply_end_lamp_blink()` to 3× with Bambu-native `M400 P450`.
- **Upgraded Anti-Ooze Clean Tip (`backend/gcode_studio/engine.py`, `android/assets/www/gcode_studio_offline.js`):**
  - Replaced shallow `-4.5 mm` pre-cut retract with controlled `-12.0 mm @ F600` meltzone evacuation before `M620 S255` (plus `-8.0 mm @ F600` hot pull when AMS unload is disabled), replaced fixed `G4 S20` with real nozzle solidification (`M106 P1 S255` + `M109 S140` + `M104 S0`) before the 3× wiper snap, and broadened Stage 1 retract regex (`G1 E-0.[4-9] F\d+`) for Bambu Studio 2024–2026 profiles.

## [8.3.66] - 2026-12-06

### Added & Fixed
- **Skip Object (`skipped_objects`) Live Filament & Spool Weight Tracking (`backend/gcode_analysis.py`, `backend/printer_hub.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Added `GcodeAnalysis.counted_mm_in_layer()` and `object_remaining_mm()` so only unprinted layers (`> skip_layer`) or `object_weight * (1 - skip_progress)` are subtracted—filament already extruded onto the build plate is never refunded.
  - Replaced naive `new_total * progress` with monotonic segmented tracking (`compute_segmented_used_g()`) and persistent skip snapshots (`active_skipped_objects_json`) across reconnects/restarts, PC live WebSocket ticks, and Android's `computeMobileActiveSpoolInfo()`.
- **Overhead, Waste Factor & Cancelled Print Deduction (`backend/gcode_analysis.py`, `backend/db.py`, `backend/printer_hub.py`, `backend/main.py`, `backend/preflight_and_spoolman.py`):**
  - Added configurable `per_print_overhead_g` (default `1.5 g`) and `waste_multiplier_pct` (default `2.0%`) applied via `raw_g * (1 + waste_multiplier_pct / 100) + per_print_overhead_g` across live tracking, `.3mf` Pre-Flight checks, and print finalization (editable under **Settings → Workshop**).
  - Updated non-3MF cancelled/aborted print finalization to resolve active AMS/external slots and deduct actual tracked `used_so_far` (or `per_print_overhead_g` on early layer-1 cancels).
- **Dynamic Drift Margin, 3-State Runout Risk & Self-Calibrating Weigh-In (`backend/db.py`, `backend/gcode_analysis.py`, `backend/main.py`, `backend/preflight_and_spoolman.py`, `frontend/*`, `android/assets/www/index.html`):**
  - Tracked per-spool `grams_used_since_last_weigh` (reset to `0` on weigh-in) with `drift_margin_g = clamp(grams_used_since_last_weigh * 0.025, 5, 30)` and 3-state UI risk indicators (`🟢 Safe`, `🟡 Tight / Risk`, `🔴 Shortage`) across PC live spool chip, Android live spool chip, and `.3mf` Pre-Flight modal.
  - Added outlier-protected EMA (`alpha = 0.30`, `≥150 g` min sample, `±15%` outlier rejection, clamped `0.0%–6.0%`) self-calibration of `waste_multiplier_pct` on `POST /api/spools/{spool_id}/weigh` with toggleable `auto_calibrate_waste_factor` setting and PC/Android calibration notifications.

## [8.3.65] - 2026-12-06

### Fixed & Hardened
- **G-code Studio & Bambu Studio 2026 Templates (`backend/gcode_studio/engine.py`, `wizard_engine.py`, `android/assets/www/gcode_studio_offline.js`):**
  - Tightly anchored `_VIBRATION_SWEEP_RE` directly above `M970` so earlier `G1 X Y F` moves never swallow AMS `M620`/`M621` loading or `G28` homing, and stripped full-size A1 `M970.2`/`M974 Q2 S2` tails cleanly.
  - Checked CoreXY printers (`P1S`/`X1C`/`P2`/`H2`) before bed-slingers in `_detect_printer_envelope`, distinguished `A1M` (180 mm) from full-size `A1` (`park_y = 250.0`), and detected full A1 nozzle wipes (`X-48.2`/`X-48`) in `wizard_engine`.
  - Fixed Bambu Studio 2026 compatibility for `parallel_preheat` (`gcode_claim_action : 54`), `disable_abl` (preserving `M190` + `M109 S140` on full A1), `short_prime_line`/`no_prime_line` (preserving print-temp `M109`), `disable_plate_detect` (`build_plate_detect_flag` / `G39.4`), and removed post-homing dual heating in `ULTRA_START_GCODE_NO_AMS`.
  - Fixed silent `ZipInfo.header_offset` `BadZipFile` bug and preserved 3MF XML namespaces (`xmlns` / `xmlns:p`) in `strip_slow_modifiers`, summed comma-separated multicolor filament weights & lengths in `analyze_file` and `slice_with_bambu_cli`, and stripped `Metadata/slice_info.config` + cleared `plate_*.json` `gcode_file` + added `+1e-6` Z-boundary tolerance in `inject_temp_tower`.
- **PC Web UI, Backend, Drivers & Stream Deck (`frontend/app.js`, `backend/printer_hub.py`, `backend/bambu_studio.py`, `backend/drivers/octoprint_driver.py`, `integrations/streamdeck/*`):**
  - Fixed PC Omnibox selectors & URLs (`#gcode-studio-root`, `#slots-container`, archived filter pill, `/api/spools/export/csv`, `/api/prints/export/csv`, `#pc-manual-print-card`, `run3DModelSearch`), cached `state.prints`/`state.orders`/`state._archivedCache`, fixed `cloneSpool()` expanding `#spool-adv-details`, and eliminated 0 ms PL→EN language-switch leaks.
  - Merged user `.json` `flow_ratio` onto `BambuStudio.conf` `pa_k` matches in `match_bambu_studio_calibrations_to_spools()`, set `tel.online = False` on OctoPrint `OFFLINE`/`closedOrError`, caught `RuntimeError` during `printer_hub` MQTT shutdown, stripped IPv6 brackets in Stream Deck `core.js`, and added `OFFLINE`/`IDLE` guards in `svg_renderer.js`.
- **Android Companion App (`android/assets/www/index.html`, `android/src/app/bambuspool/PrintProgressService.java`, `android/AndroidManifest.xml`):**
  - Fixed Mobile Omnibox targets (`#mob-slots`, `#mob-manual-print-card`, `#hist-search-inp` + `renderPrintsHistoryList`), fixed `Escape` search dismissal (`clearMobGlobalSearch`) and removed duplicate keydown listener, preserved Caliper `Old Flow` (`mcs-flow-old-wall`), and routed `print_del`/`print_manual`/`drying_clear`/`maint_*` through idempotent `/api/mobile/sync-ops`.
  - Cleared stale LAN override creds on printer switches, added 15 s transient Cloud Access Code failure retry vs 5 min success cooldown in `PrintProgressService.java`, and scoped wildcard `http(s)://*/s/` and `/pair` intent filters to NFC `NDEF_DISCOVERED` only.

## [8.3.64] - 2026-12-06

### Fixed & Hardened
- **Purge Old Filament & G-code Studio Safety (`backend/gcode_studio/engine.py`, `wizard_engine.py`, `router.py`, `official_bambu_specs.py`, `backend/threemf.py`, `backend/gcode_analysis.py`, `backend/bambu_studio.py`):**
  - Replaced initial flush handling with unified `_replace_initial_flush()` keeping Bambu's clog-safe `F200` feedrate (removing risky `F300`/`F250` bumps) across A1 mini (`F200` + `F{...}`), full-size A1 (two separate `F200` lines), and raw sliced `.gcode` (`F200` + numeric `F<num>`); fixed `ULTRA_START_GCODE_NO_AMS` to use `{nozzle_temperature_initial_layer[initial_extruder]}`.
  - Blocked Auto-Eject and negative-X Anti-Ooze moves on CoreXY (`P1S`/`X1C`/`H2D`), enforced ≥420 s total cooldown (`prior_cool_sec`) running strictly BEFORE Auto-Eject even with custom melodies, added `Textured PEI Plate` + `PLA` guard, refused Auto-Eject on tall raw `.gcode` (`>= 120 mm`), and disabled `keep_bed_warm` whenever Auto-Eject or cooling is active.
  - Fixed `disable_timelapse` regex to stop at `M623` (preserving layer `G1 Z` moves), added strict HTTP 400 validation on `pei_z_offset`, `preset_ids`, `mode`, `bed_type`, and prices, fixed `tuned_pla_silk` scalar `process_ov`, generalized full A1 vibration sweep (`X128`), fixed external spool `T254` & retraction tracking in `.3mf` parsing, and preserved `PLA-CF`/`PETG-CF` families while excluding `0.2 nozzle` for abrasives/TPU.
- **Drying Schedule, Security & Backend Stability (`backend/notifier.py`, `backend/main.py`, `backend/backup_sync.py`, `backend/ai_guard.py`, `backend/label_scanner.py`, `backend/printer_hub.py`, `backend/camera_stream.py`, `backend/drivers/*`, `desktop_app.py`):**
  - Fixed drying schedule precedence so `dry_days_pa_tpu` (3 d) and `dry_days_petg_abs` (7 d) override legacy `dry_days_petg_tpu` (14 d) on PC, and auto-completed expired dryer timers every 12 s in the background loop.
  - Redacted `access_code` and `discord_webhook_url` for unpaired LAN clients on `/api/dashboard` and `/api/printers`, required pair auth on backup import/restore and Stream Deck downloads, enforced a strict backup settings allowlist, and moved Gemini API keys from URL query strings to the `x-goog-api-key` header.
  - Fixed camera MJPEG clobbering on snapshots, multi-printer `mounted_spool_id` scoping, MQTT shutdown races, unresolved negative temp IDs in `/api/mobile/sync-ops`, OctoPrint offline detection, and graceful `desktop_app.py` backend shutdown.
- **PC Web UI, Stream Deck & Android Companion (`frontend/*`, `android/*`, `integrations/streamdeck/*`):**
  - Fixed Temp Tower `ReferenceError` (`gs`/`ms is not defined`) on PC and Android, fixed XSS escaping and print-history race guards, preserved server language on fresh boot, fixed Android offline drying/slot bundle merge guards, `assignSlotMobile(null)` routing to `/api/slots/unassign`, and EN localization leaks.
  - Hardened Android native updater (`AtomicBoolean` + manual cross-protocol redirect loop), added `Content-Length: 0` on empty direct-IP HTTP writes, fixed Android 12+ widget `BroadcastReceiver` FGS crash & EN weekday locale, used private `CacheFileProvider` + `ClipData` for temp camera captures, and reconnected MQTT after Cloud logout or JSON backup restore.

## [8.3.63] - 2026-12-05

### Fixed
- **Android Wi-Fi Standalone Direct Printer Connection with PC Off (`android/src/app/bambuspool/MqttHelper.java`, `PrintProgressService.java`, `MainActivity.java`, `android/assets/www/index.html`):**
  - Bound private LAN MQTT & HTTP sockets (`192.168.x.x` / `10.x.x.x` / `172.16–31.x.x`) to the active Wi-Fi/Ethernet `Network` first (with OS default fallback for Tailscale subnet routers), and scanned `getAllNetworks()` in `isOnWifiOrVpn()` so dual Wi-Fi + Mobile Data / VPN phones never route printer LAN packets out the wrong interface.
  - Raised direct LAN MQTT TCP connect timeout from `1.8 s` to `4.5 s` for Bambu A1 / A1 Mini ESP32 Wi-Fi wakeups, forwarded live `(ip, access_code, serial)` via `Intent` extras from `MainActivity.startMqtt()` so stale disk state never blocks connection, preserved already-online MQTT sessions instead of tearing them down on reconnect, and added `startService()` fallback if Android 12–15 FGS quota blocks `startForegroundService()`.
  - Added automatic Bambu Cloud LAN `access_code` refresh (`/v1/iot-service/api/user/bind`) when missing or rotated (`auth_failed`), prevented Cloud MQTT from dropping its socket every 25 s when LAN isn't configured or failed auth, wired `forceReconnectMobileNow()` / Standalone mode to trigger `connectMqttAuto()` & `pollDirectMultiVendorLan()`, and surfaced live MQTT connection diagnostics in the Connection Mode modal.

## [8.3.62] - 2026-12-04

### Added, Improved & Fixed
- **Universal Live Omnibox 2.0 & 3D Mega-Search 3.0 (`frontend/app.js`, `frontend/i18n.js`, `android/assets/www/index.html`, `backend/model_hub.py`):**
  - Upgraded the global top search bar on both **PC (`Ctrl+K`) and Android** to search 50+ app features/calculators/settings, all 52 Cheat Sheet guides (including parameter rows like `scarf`, `gyroid`), 12 Print Doctor defects, G-code Studio presets, **AND live user data** (active & archived spools by `#ID`, brand, material, color, EAN, Flow Ratio, AMS slot; print history, print queue, client orders, 3D library, bookmarks, and printer fleet) with Polish stemming, 75+ PL↔EN synonym groups, **Damerau-Levenshtein `<= 1` typo & transposition tolerance** (`kolejak`, `suszrka`), per-category diversity ranking, and a 1-click *"Search 3D model across 6 hubs"* action.
  - Added Polish suffix stemming (`_lookup_pl_word_stemmed`) and lexical title/tag relevance scoring (`_compute_smart_score`) to the 3D Model Mega-Search engine on both PC and Android so exact Polish queries beat unrelated high-download noise.
- **Unified End-to-End `Flow Ratio` & `PA K-Factor` Ecosystem (`backend/slicer_bridge.py`, `backend/threemf.py`, `backend/mesh_engine.py`, `backend/gcode_analysis.py`, `backend/preflight_and_spoolman.py`, `backend/bambu_studio.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Replaced hardcoded `0.98` fallback in OrcaSlicer/Creality/PrusaSlicer exports with material-accurate defaults (`PLA: 0.98`, `PETG: 0.95`, `PETG HF: 0.94`, `TPU: 1.00`, `ABS/ASA: 0.95`, `PLA-CF/PC/PA-CF: 0.96`).
  - Added `filament_flow_ratio` & `pressure_advance` injection to Smart Plate `.3mf` generation, extraction in `.3mf`/G-code analysis, **Pre-Flight `.3mf` Flow Ratio mismatch warnings** (`|Δ| >= 0.015`), and **1-click Bambu Studio `BambuStudio.conf` Flow/PA K import** (`POST /api/studio/import-calibrations`).
  - Upgraded the **Flow Ratio Calculator on both PC and Android** to 3 calibration modes (**Bambu/Orca Pass 1–2 `%`**, **OrcaSlicer YOLO `±0.0X`**, **Caliper Wall `mm`**) with spool picker, automatic Pass-2 modifier reset, 3-decimal spool badge formatting (`0.975`), and 1-click **`💾 Save to Spool`**.
- **G-code Studio Continuous Inset-Ring Post-Print Cooling Sweep (`backend/gcode_studio/engine.py`):**
  - Fixed uneven post-print cooling on large round models (such as printed spools) where the old 4-corner bounding-box waypoints hovered over empty PEI air and froze for 60 s per stop.
  - Replaced it with a **continuous 9-point `15%`-inset ring + cardinal + center sweep** gliding smoothly at whisper-quiet `F900` (`15 mm/s`) across 1–4 full passes with short `2–8 s` pauses, and enabled the same smooth ring sweep for raw `.gcode` files while keeping all A1 Mini / A1 Z-first & `by object` collision guards intact.
- **Offline Sync & Extreme Edge-Case Hardening (`backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Added percentage auto-normalization (`97.5` -> `0.975`), corrupt-field resilience, and `0.0 g` remaining boundary handling in `POST /api/mobile/sync-ops`.
  - Fixed Android `mergeBundleIntoStore()` overwriting working LAN/VPN endpoints on multi-NIC PCs, fixed rapid double language switch state latching on PC Analytics, and verified zero JS errors & zero horizontal overflow across all 26 Android views.

## [8.3.61] - 2026-12-04

### Added, Improved & Fixed
- **Massively Expanded Workshop Analytics (PC & Android) (`backend/main.py`, `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Expanded `GET /api/analytics` and both PC (`Analytics & Costs`) and Android (`Statistics`) views with a **12-KPI Executive Strip**, **Segmented Outcomes & Waste Bar** (`Completed / Cancelled / Failed` + purge vs scrap cost), **30-Day Month-over-Month (MoM) Comparison**, **6-Month Dual-Metric Trend Chart**, **7×4 Weekly × Time-of-Day Activity Heatmap**, **Filament Brand Leaderboard**, **Deep Inventory Valuation** (remaining vs purchased vs consumed value, cheapest/priciest spools, reusable empty shells), and **Throughput (`g/h`) & Economy (`PLN/g`) Records**.
- **Complete CRUD & PC ↔ Android Parity (`backend/main.py`, `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html`):**
  - **Archived Spools:** Added permanent deletion (`🗑️ Delete permanently`, `DELETE /api/spools/{id}?permanent=true`) and bulk archive clear (`🧹 Clear Archive`) on both PC and Android, plus live `(N)` archived count on PC's `📦 Archived` filter chip.
  - **Print Queue:** Added `PATCH /api/queue/{id}`, `POST /api/queue/{id}/move` (`⬆️`/`⬇️`), `POST /api/queue/{id}/complete` (`✅` logging to Print History & deducting filament), and `POST /api/queue/clear` (`🧹`) on both PC and Android.
  - **Print History, Maintenance, 3D Library & Drying Logs:** Added manual print logging (`POST /api/prints/manual`), `🔁 Re-queue` from history, top-level CSV export / quote / delete on Android history, full maintenance task CRUD (`➕` / `✏️` interval / `🗑️`) on Android & PC, URL import inside Android 3D Library, and bulk drying-log clear (`POST /api/drying-logs/clear`).
- **UI/UX Simplification, Localization & Mobile Overflow Fixes (`frontend/*`, `android/assets/www/index.html`):**
  - Fixed Android `390 px` horizontal overflow in modals/forms, reset scroll on tab switches, added `Escape` modal closing on Android, added FTPS microSD timeout + `🔄 Retry` card, styled `:disabled` buttons and dark file inputs, added top-level `⚙️ G-code Studio` sidebar navigation on PC, grouped secondary spool editor fields under `⚙️ Advanced`, made `Calculators` & `Print Doctor` mutually exclusive with a compact topic selector, and completed Polish translations & currency units (`zł/g`).

## [8.3.60] - 2026-12-04

### Added & Improved
- **Global 1-Click Feature Search Omnibox (`frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `android/assets/www/index.html`):**
  - Added a persistent top-of-window Global Feature Search Bar on **both Windows PC (`Ctrl+K`) and Android** indexing 40+ features, sub-tabs, calculators, G-code Studio tools, settings, and modals in Polish & English (diacritic- and inflection-insensitive, title-ranked) with instant 1-click navigation.
- **Dedicated PC Print Queue Navigation & Quick-Add Form (`frontend/index.html`, `frontend/app.js`, `frontend/i18n.js`):**
  - Added a dedicated **`📋 Print Queue`** sidebar shortcut with a live queued-job counter (`#nav-btn-queue`), a standalone `#studio-pane-queue` sub-tab, and an inline quick-add job bar (`#form-pc-queue-quick-add`) supporting grams, duration, spool reservation, client note, and Night Auto-Off.

## [8.3.59] - 2026-12-04

### Fixed
- **Android G-code Studio Native RPC & Binary Downloads (`android/assets/www/gcode_studio_mobile.js`):**
  - Routed JSON/GET/POST/DELETE calls in `apiPc()` through `callPcIfReachable` (`Bridge.httpRequestAsync`), adding Tailscale/DoH routing, pair-token auth, and instant (`~3 ms`) fallback when PC is off instead of raw `fetch()` TCP hangs.
  - Added `AbortController` timeouts + `Authorization: Bearer` pair auth on multipart `.3mf`/`.gcode` uploads, and replaced `<a target="_blank">` links with native **`⬇️ Download`** and **`📤 Share`** buttons using `Bridge.downloadBinaryToDownloads(...)`.
- **Android ↔ PC Two-Way Sync & Cloud Deduction Guards (`android/assets/www/index.html`):**
  - Added `hasPendingOrderOps`, `hasPendingQueueOps`, and `hasPendingBookmarkOps` guards in `mergeBundleIntoStore()` so unflushed offline client orders, queue items, and model bookmarks are never overwritten during transient sync retries.
  - Preserved mobile-ahead Bambu Cloud print gram deductions (`appliedMobileAheadPrints`) when merging bundles from a PC that has not imported that `cloud_task_id` yet, with zero double-deduction once PC catches up via Cloud or LAN MQTT.
- **PC G-code Studio WebSocket & Localization Polish (`frontend/gcode_studio.js`):**
  - Replaced `window.location.href = res.download_url` in ZIP export with a hidden `<a download>` click so `/ws` live telemetry never disconnects, and localized the duplicate-cleanup toast in Polish & English.

## [8.3.58] - 2026-12-04

### Fixed
- **Android Standalone Printer Online Detection with PC Off (`android/src/app/bambuspool/PrintProgressService.java`, `MainActivity.java`, `android/assets/www/index.html`):**
  - Replays the live `connected` state immediately in `PrintProgressService.onUiAttached()` so returning to the app never stays stuck on a stale `🔴 Offline` badge when the printer powered on in the background.
  - Wakes sleeping MQTT backoff immediately and drops offline Cloud MQTT sessions on Home Wi-Fi to retry direct LAN MQTT right away instead of waiting 60–75 s.
  - Capped foreground MQTT retry backoff at `10 s` (keeping `60 s` in background), shortened Home Wi-Fi Cloud-offline → LAN retry to `25 s` (from `75 s`) and offline `pushall` probes to `20 s` (from `45 s`), and added a `visibilitychange` fallback in mobile WebView.

## [8.3.57] - 2026-12-04

### Added & Improved
- **Universal Bambu Studio Duplicate & Superseded Profile Cleaner (`backend/gcode_studio/engine.py`, `backend/gcode_studio/router.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`):**
  - Added `find_all_duplicate_profiles()`, `cleanup_all_duplicate_profiles()`, `GET /api/gcode-studio/profiles/duplicates`, and upgraded `POST /api/gcode-studio/profiles/cleanup-duplicates` to detect and safely remove exact-name duplicates, legacy weight-suffixed `BambuSpool` files, superseded older MVS / un-numbered Tuned filaments, and pre-v8.3.55 legacy process profiles (with automatic `_backup_duplicates_*` backup, Bambu Cloud Sync tombstones, and path-traversal protection).
  - Added interactive **🧹 Duplicates (N)** review panel with checkboxes and per-item explanations in PC Profile Manager and 1-tap cleanup in Android Companion.
- **Instant Cloud Catch-Up on PC Boot (`backend/printer_hub.py`):**
  - Triggers immediate `sync_cloud_tasks()` when connecting on startup to a printer sitting in `FINISH`/`FAILED` state after a print completed while the PC was off.

## [8.3.56] - 2026-12-03

### Added & Improved
- **In-App Official Bambu Studio Comparison UI (PC + Android) & Renewed PETG Basic V3.0 Specs (`backend/gcode_studio/official_bambu_specs.py`, `backend/gcode_studio/engine.py`, `backend/gcode_studio/router.py`, `frontend/gcode_studio.js`, `frontend/styles.css`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8356_official_bambu_comparison_ui.py`):**
  - Resolved the full official `inherits` baseline trees directly from `bambulab/BambuStudio` (`master @ 0fb12db`, `2026-12-03`) for all **14 parent filaments** (all 24 tuned filaments) and **29 parent process profiles** (all 120 nozzle profiles), paired with official Bambu Lab TDS metadata — including the **renewed Bambu PETG Basic V3.0** formula (`75 MPa XY / 56 MPa Z`, `245°C`, `13 mm³/s`, `overhang fan 50%`, `Spiral Lift`).
  - Added interactive **`📊 vs Bambu`** side-by-side comparison tables directly inside both **PC** and **Android** (online & offline, PL & EN) on every filament card, expanded filament preset, and all 120 nozzle process profiles, plus a full **24-filament comparison matrix** at the top of the Filaments tab.
  - Aligned `supertack_plate_temp` and `cool_plate_temp` across all 24 filaments with official Bambu Studio plate rules (`cool_plate_temp: 0` on PETG, `supertack_plate_temp: 0` on PLA Silk & TPU 95A).

## [8.3.55] - 2026-12-03

### Improved & Calibrated
- **Tuned Filaments (24) & Nozzle Process Profiles (120) Hardware Calibration (`backend/gcode_studio/engine.py`, `backend/gcode_studio/nozzle_profiles.py`, `backend/gcode_studio/i18n_en.py`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8355_tuned_filaments_and_process_profiles_polish.py`):**
  - Enabled `0.2 mm` nozzle compatibility (`A1 mini 0.2 nozzle` & `A1 0.2 nozzle`) for all 19 clean PLA/PETG filaments while strictly blocking `0.2 mm` on the 5 clog-prone/abrasive/flexible filaments (`PLA Wood/Marble`, `PLA-CF`, `PLA Glow`, `PETG-CF`, `TPU 95A`).
  - Raised PLA `textured_plate_temp` from `58°C` → `62°C` (avoiding open-frame warp shock) and added explicit Smooth PEI (`hot_plate_temp*`) and SuperTack/Cool (`cool_plate_temp*`) plate temperatures across all 24 filaments.
  - Calibrated aggressive volumetric speed tiers (`PLA Basic Fast 26→24`, `PLA Basic Turbo 28→25`, `PLA Matte Fast 25→23`, `PETG HF Fast 23→21 mm³/s`), raised `PLA Wood/Marble` to `220°C`, added `close_fan_the_first_x_layers: ["3"]` to `PETG HF`, added explicit wipe to `PETG Translucent`, and fixed `PLA Silk` `process_ov` values to Bambu list schema.
  - Added `_normalize_tuned_catalog()` to clamp all 120 nozzle process profiles to real A1/A1 mini volumetric limits (`0.2≤7.5`, `0.4≤26`, `0.6≤30`, `0.8≤32 mm³/s`) and bed-slinger acceleration caps (`default≤7500`, `travel_short≤8000`, `outer_wall≤5000 mm/s²`), lowered `infill_wall_overlap` to `15%` on visual/daily/draft profiles (keeping `25%` on structural), raised `0.8mm Turbo Draft` to `3` top layers (`1.68 mm`), and preserved official Bambu Studio `ensure_vertical_shell_thickness: "enabled"`.

## [8.3.54] - 2026-12-03

### Improved & Hardened
- **Soft-Torque Auto-Eject (`M17 Y0.3` Safety Fuse + Back-of-Bed Guard + `G28 Y` Recovery) (`backend/gcode_studio/engine.py`, `backend/gcode_studio/wizard_engine.py`, `backend/gcode_studio/i18n_en.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8354_soft_safe_auto_eject.py`):**
  - Upgraded Auto-Eject with `M17 S` / `M17 Y0.3` soft-torque Y-axis limiting + gentle `F1200` push, back-of-bed clearance guard (`<= 135 mm` A1 mini / `<= 211 mm` A1), actual X-center alignment, full A1 (`256 mm` / `X-48`) & A1 mini (`180 mm` / `X-13`) envelope detection, Lift-Z-FIRST (`max_layer_z + 20 mm`), `M17 R` restore, `G28 Y` recovery, and automatic deduplication of cooldown waits when combined with Active Post-Print Cooling.

## [8.3.53] - 2026-12-03

### Improved
- **Stronger +10 mm Post-Print Cooling Sweep & Wider Ceiling Guard (`backend/gcode_studio/engine.py`, `backend/gcode_studio/i18n_en.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8352_cooling_safety_and_clear_ui.py`):**
  - Lowered overhead 5-point cooling sweep hover from `+20 mm` to **`+10 mm`** (`+15 mm` Z-first approach) for stronger directional airflow, and widened the overhead sweep threshold to `max_z - 5 mm` (`<= 175 mm` on A1 mini / `<= 251 mm` on A1) while preserving full `by object` and ceiling-touching safety guards.

## [8.3.52] - 2026-12-03

### Fixed & Improved
- **Collision-Proof Post-Print Cooling Across A1 / A1 mini / CoreXY / Raw G-code & Unified Cooldown UI (`backend/gcode_studio/engine.py`, `backend/gcode_studio/wizard_engine.py`, `backend/gcode_studio/i18n_en.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8352_cooling_safety_and_clear_ui.py`):**
  - Added automatic printer envelope detection (`_detect_printer_envelope`) for **Bambu Lab A1 (`256 mm`, park `X-48`, wiper `X-48.2↔X-28.5`)**, **A1 mini (`180 mm`, park `X-13`, wiper `X-13.5↔X0`)**, and **CoreXY (`250 mm`)**, tightened overhead sweep ceiling to `max_z - 25 mm` (`+25 mm` approach, `+20 mm` sweep clearance), enforced **Lift-Z-FIRST** in all fallback/`by object`/Anti-Ooze paths, and hardened raw `.gcode` height & `by object` scanning (`_extract_safe_raw_max_z`).
  - Removed the redundant `90s Post-Print Cooling Fan` checkbox from PC Wizard, merged **`90s — Quick Part Cooldown`** into the unified Cooling Mode dropdown on PC & Android, added live disabled/dimmed dependency cues for dependent cooling & end-bed fields, added Slow Anneal Anti-Warp to Android Wizard, and updated preset descriptions to match calibrated `+20 mm` / `5 min` vs `90s` behavior.

## [8.3.51] - 2026-12-03

### Added & Improved
- **Complete English G-code Studio Translations & Clear Wizard Option Descriptions (`backend/gcode_studio/i18n_en.py`, `backend/gcode_studio/router.py`, `scripts/export_gcode_studio_offline.py`, `frontend/gcode_studio.js`, `frontend/styles.css`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8351_gcode_studio_en_i18n_and_clear_options.py`):**
  - Translated 100% of the G-code Studio catalog into English — all **86 presets**, **120 nozzle process profiles**, **24 tuned filaments**, **12 M1006 melodies**, badges, Wizard templates, and Profile Manager sync/summary tokens — across both the live FastAPI catalog and the offline Android bundle, with zero Polish leaks in EN mode.
  - Replaced cryptic Wizard dropdown values (`checkbox`, `skip`, `force`, `factory`, `short`, `none`, `off`, `warm_55`, `warm_70`, `-0.04`..`+0.04`, `100%`..`166%`) with clear human-friendly **PL & EN** labels and upgraded all Permanent G-code Wizard checkboxes on both **PC** and **Android** into descriptive cards with 1-line plain-language explanations.

## [8.3.50] - 2026-12-03

### Added & Improved
- **100% Clickable Offline Android G-code & Profile Studio (`android/assets/www/gcode_studio_mobile.js`, `tests/test_v8350_android_offline_clickable_gcode_studio.py`):**
  - Unlocked full offline browsing & interaction across **Presets** (active selection bar & parameter inputs), **Permanent G-code Wizard** (all printer/plate/flush/ABL/flow/prime/Z-offset/melody/cooldown controls, offline Web Audio melody preview, client-side `Start/End/Layer/Timelapse` G-code preview, manual G-code editing, and automatic phone draft persistence), and **Profile Manager & Temp Tower** (cached real PC profiles + clearly-badged interactive offline preview profiles, full **In-Place Parameter Editor**, new **`{ } Raw JSON`** editor tab, and Temp Tower step/height fields) so every menu can be explored freely even away from home with no PC connection.

## [8.3.49] - 2026-12-03

### Fixed & Hardened
- **Deep Bug Hunt Across G-code Studio, Bambu Cloud Sync, Wizard, Slicer Bridge & PC/Android UI (`backend/gcode_studio/`, `backend/bambu_studio.py`, `backend/slicer_bridge.py`, `frontend/gcode_studio.js`, `frontend/styles.css`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/index.html`):**
  - **Security & API Hardening:** Replaced CWD fallback with dynamic `_get_bambu_studio_root()`/`_get_bambu_exe()`, enforced strict `<uid|default>/<kind>/<file>.json` depth & `allowed_kinds` in `_validate_user_profile_path`, added Zip-Slip & 5 MB zip-bomb defense, blocked `base_printer`/`include` path traversal in `load_printer_templates`, hardened `_sanitize_profile_filename` (Windows reserved names, control chars, `.`/`..`), fixed boolean parsing (`"false"`/`"0"`) in `_dict_to_wizard_config`, moved blocking OS checks to `asyncio.to_thread`, and capped `_DOWNLOAD_STORE` with disk TTL sweep + temp-file cleanup on errors.
  - **Bambu Cloud Sync & Slicer Bridge:** Wrote proper `sync_info = delete` tombstones (with bumped `updated_time`) for cloud-synced deletes/renames/orphan sweeps so Bambu Cloud cannot resurrect deleted presets; stopped in-place profile edits from cloning into other user folders; fixed `BambuStudio.conf` MD5 footer parsing & atomic writes; expanded duplicate cleanup to `BambuSpool #` & `SpoolPilot #` (`[XXXg]` & `(XXXg)`); fixed OrcaSlicer `sync_info != delete` guard, Creality Print UID scanning, and `_safe_num`/`OSError` guards.
  - **G-code Engine, Wizard & Melodies:** Fixed raw `.gcode` patching (`is_raw_gcode=True`, zero unresolved `{...}` templates), anchored `M18` regex, fixed `disable_timelapse` lookahead, made `.3mf`/`.gcode`/Temp Tower writes atomic, fixed 1–2 filament diff sync & `supertack`/`eng` initial-layer temps & Temp Tower re-injection, fixed Wizard start-melody mute & `post_fan_cool_90s` conflict & heuristic reload markers, added cross-platform process checks, and preserved `;` comments in `scale_m1006_volume` + atomic WAV cache.
  - **PC & Android UI:** Fixed live PL↔EN switching + EN catalog translations (`trLabel`), Android `isPl()`/`mobToast()`/`presetParams`/offline→online auto-load, non-destructive file-picker dock, in-place Android Profile Manager search focus retention, Wizard `base_printer` & live volume `%` labels, stale async guards (`wizSeq`/`melSeq`), Profile Manager draft persistence, Engineering Plate detection, async clipboard fallback, and 0px horizontal overflow on Android `412×915`.

## [8.3.48] - 2026-12-03

### Added & Fixed
- **Full In-Place Bambu Studio Profile Manager & G-code Studio Parity on PC & Android (`backend/gcode_studio/`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `scripts/export_gcode_studio_offline.py`):**
  - Added true **in-place editing without creating duplicate profiles** for Printer (`machine`), Filament (`filament`), and Process (`process`) Bambu Studio presets — including a full parameter editor, `{ } Raw JSON` editor (`POST /api/gcode-studio/profiles/raw-update`), direct build-plate sync (`POST /api/gcode-studio/profiles/set-bed-type`), bulk delete (`POST /api/gcode-studio/profiles/batch-delete`), rich `summary`/`sync_status`/`risk` badges, and a "Hide auto `BambuSpool #` spools" toggle on both PC and Android.
  - Added **"📂 Load Existing Printer Profile"** bar inside the Permanent G-code Wizard (PC & Android) with `💾 Overwrite Profile` (cleanly handles in-place renames via `editing_path`), `📋 Save as Copy`, `🗑️ Delete Profile`, and manual G-code override editing (`✏️ Edit G-code manually`).
  - Fixed Bambu Cloud Sync duplicate bug on in-place edits (`_write_updated_info_preserve_cloud` now preserves existing cloud `setting_id` and writes `sync_info = update` instead of resetting to `create`), fixed Timelapse preview key (`time_lapse_gcode`), fixed `build_plate` selector parity, switched Wizard version to dynamic `detect_bambu_studio_preset_version()`, added 1-click "Open in Studio" for patched files, and added `scripts/export_gcode_studio_offline.py`.

## [8.3.47] - 2026-12-03

### Added
- **Built-In Bambu G-code & Profile Studio on PC & Android — Online + 100% Offline (`backend/gcode_studio/`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`):**
  - Integrated all 86 G-code/`.3mf` presets, 120 curated nozzle process profiles (`0.2 / 0.4 / 0.6 / 0.8 mm` × 30 each), 24 tuned filament presets, Permanent G-code Wizard (with live safety audit, configurable bed cooldown target °C & fan seconds, and Bambu CLI test), Bambu Studio Profile Manager (CRUD, ZIP import/export, Cloud Sync toggle, path-traversal protection), Temperature Tower `.3mf` injector, `.3mf` parameter diff, and Web Audio API 3-voice `M1006` Melody Jukebox directly into `Library & Slicers → ⚙️ G-code & Profiles` (PC) and `☰ More → ⚙️ G-code & Profile Studio` (Android).
  - Synced latest hardware-safety G-code guards: collision-safe `X-13` off-bed clearance before `Present Print`, height/by-object guarded `Auto-Eject` (7-min active cooldown), and 3-stage `Anti-Ooze Clean Tip` (`-4.5 mm` pre-cut evacuation + `<150°C` freeze + factory `F3000/F30000` wiper snap + `by object` `Z180` clearance).

## [8.3.46] - 2026-12-03

### Fixed & Removed
- **Permanently Eliminated Duplicate Slicer `.json` Presets on Spool Weight Changes (`backend/bambu_studio.py`, `backend/slicer_bridge.py`, `backend/db.py`, `backend/main.py`, `frontend/index.html`, `frontend/app.js`, `frontend/i18n.js`):**
  - Permanently removed volatile gram suffixes (`[XXXg]` / `(XXXg)`) from filament preset names and filenames across Bambu Studio, OrcaSlicer, Creality Print, and PrusaSlicer so each active spool maps to **exactly 1 stable preset file** forever.
  - Added skip-if-unchanged file writes and in-place `sync_info = update` metadata updates so weight changes trigger 0 disk writes and 0 Bambu Studio Cloud Sync preset churn (while live remaining grams continue updating in Bambu Cloud Filament Manager & SpoolPilot PC/Android).
  - Added automatic startup & sync cleanup (`cleanup_duplicate_bambu_studio_presets`, `cleanup_duplicate_slicer_presets`, and `POST /api/studio/cleanup-duplicates`) that sweeps legacy weight-suffixed `BambuSpool #*` / `SpoolPilot #*` duplicates without touching custom user presets.
  - Removed the `Include remaining [g] in preset name` toggle from both the Studio and Settings UIs and added a SQLite migration resetting existing databases to `'false'`.

## [8.3.45] - 2026-12-03

### Added
- **Per-Filament Usage History on Windows (PC) & Android — Online + 100% Offline/4G (`backend/main.py`, `frontend/app.js`, `frontend/index.html`, `frontend/styles.css`, `android/assets/www/index.html`):**
  - Enriched `GET /api/spools/{spool_id}/logs` with joined print status, duration, thumbnail URL, printer name, and deduplicated legacy `prints.spool_id` fallback, and included `spool_usage_logs` inside `/api/mobile/bundle` for standalone offline Android viewing.
  - Added a direct 1-click **`📊 History`** button to every PC spool card and upgraded `#modal-logs` with 4 summary KPIs (total grams/%, prints count with ✅/❌ breakdown, total cost, avg grams & total print time), live search, status/correction filters, CSV export (`⬇️ CSV`), print thumbnails, and 1-click jump to Prints.
  - Added 1-tap **`📊`** history buttons on Android active & archived spool cards plus a built-in **📊 Filament Usage History** card inside `#spool-modal` with KPIs, `All`/`✅`/`❌` filters, local phone timestamps, offline `store.prints` fallback, and automatic live PC refresh.

## [8.3.44] - 2026-12-03

### Fixed & Improved
- **AI Spaghetti Guard — Accurate Bed Detachment, Tilted Print & 2-Frame Vision Inspection (`backend/ai_guard.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Promoted full multimodal **`gemini-3.8-flash`** above `gemini-3.5-flash-lite` as the primary AI Camera Guard vision model for stronger 3D spatial orientation and bed-contact analysis.
  - Added dedicated **`detachment_score`** and a strict, skeptical 4-point inspection prompt that explicitly verifies flat, upright PEI bed contact (catching tilted, knocked-over, lifted, dragged, or nozzle-wedged models instead of returning false `0% Clean`).
  - Added automatic dark-camera shadow-lift & contrast enhancement (`_enhance_frame_for_vision`), 2-frame temporal comparison (`[previous_frame, current_frame]` within the same job), rich live print context (`status`, `job`, `progress%`, `layer`), and `force_refresh=True` on manual **Inspect AI Frame** taps.
  - Fixed Android `Recent AI Inspections` showing UTC timestamps instead of local phone time, added the active model/engine tag (`gemini-3.8-flash` / `CV v2`) to PC & Android inspection history, and fixed `#mob-ai-pill` status badge line wrapping.

## [8.3.43] - 2026-12-03

### Fixed & Improved
- **Gemini Vision "Model no longer available" (HTTP 404) Fix & Dynamic Auto-Discovery (`backend/ai_guard.py`, `backend/label_scanner.py`, `android/assets/www/index.html`):**
  - Replaced retired `gemini-2.5-flash` with Google's active Flash lineup (`gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemini-2.5-flash-lite`), added live `/v1beta/models` auto-discovery (1h cache) + sticky working-model caching, and replaced noisy raw HTTP error dumps in AI Guard history with clean 1-line fallback notices.
- **Calmer, Cleaner & More Readable UI on PC & Android — 0 Features Removed (`frontend/styles.css`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Softened borders, improved card padding/whitespace and line-height readability across PC & Android, and made Shopping List secondary drawers calmer by default (Warehouse collapsed unless opened; Catalog auto-open when list is empty) while keeping every single feature intact.
- **Deep Backend Reliability Audit (`backend/printer_hub.py`, `backend/main.py`, `backend/qr_nfc_pricing.py`):**
  - Fixed `_emit_online_offline_notif()` `TypeError` so printer Online/Offline notifications are persisted reliably.
  - Added `_finalizing_print_ids` tracking, `finally:` deferred-finalization draining, graceful `stop()` flush, LAN >60s re-attach duration preservation, 45s Cloud probe cooldown, `[0, 100]` validation for `ai_guard_sensitivity`, and cold-plate `bed_temp = 0°C` preservation on printable QR labels.
- **Deep Android Native & WebView Audit (`PrintProgressService.java`, `MainActivity.java`, `android/assets/www/index.html`):**
  - Added `workerGen` generation fencing so background `pinger`/`staleWatchdog` threads reliably report `printer_offline` without clobbering newer sessions or breaking LAN→Cloud fallback, and added `MainActivity` lifecycle hardening (`onStop` `!launchingChildActivity`, `onSaveInstanceState`, `pendingJsCalls` queue, safe `MqttHelper.optStr`).
  - Fixed swapped `Bridge.shareText` args in Studio Guides, `#hdr-brand-dot` offline indicator, archived EAN 1-tap restock, offline `extra_reusable_spools` sync queue, and 3D Calculator input preservation + `0g` purge math.
- **Deep PC Frontend Audit (`frontend/app.js`, `frontend/studio_guides_extra.js`):**
  - Fixed offline `#live-chamber-target` & `renderLiveJobInfo()` stale data, Spool Editor catalog parsing (`parseCatalogMaterialLine` + `CR-Silk`/`FiberSilk`), `99`-roll guard on custom catalog colors, global catalog search selection retention, empty drawer spool counts in catalog badge, currency-aware Bulk Calculator labels, 14-field 3D Calculator input preservation + `0g` purge math, and Shopping List state preservation across PL↔EN switches.

## [8.3.42] - 2026-12-03

### Added
- **Interactive 3D Print Troubleshooter ("Print Doctor") on PC & Android (100% Offline, PL + EN)** (`frontend/studio_guides_extra.js`, `frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `android/assets/www/index.html`):
  - Added interactive **Print Doctor (`🩺`)** covering **12 visual 3D printing defects** with filament-specific fixes (`PLA`, `PETG`, `ABS/ASA`, `TPU`, `PA/CF`) and 1-click deep-links into Studio Guides.
- **AMS Batch & Purge Simulator + Material Quick Comparator (4 → 6 Offline 3D Calculators)** (`frontend/app.js`, `frontend/studio_guides_extra.js`, `android/assets/www/index.html`):
  - Added **AMS Batch & Purge (Poop) Simulator** (single vs N-copy plate waste & cost savings) and **Material Quick Comparator (A vs B)** across 8 popular filaments (`PLA Basic`, `PLA Matte`, `PETG HF`, `ABS`, `ASA`, `TPU 95A`, `PLA-CF`, `PA6-CF`).
- **Shopping Bulk 4+/6+/8+ Discount & Refill Savings Calculator + Reusable Empty Spools Pool** (`backend/db.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - Live Bambu Bulk tier calculation (`4+ -15%`, `6+ -20%`, `8+ -25%`, custom %), Refill savings vs all-spool orders, next-tier prompts, and a synced **Empty Reusable Spools Pool** (`archived spools + editable drawer stepper` via `extra_reusable_spools`) with deficit warnings & refill conversion hints.
- **Upgraded A4 Printable QR Label Sheet + Phone EAN/UPC/Code128/QR Barcode Scanner** (`backend/qr_nfc_pricing.py`, `android/assets/www/index.html`):
  - Added A4 portrait print sheet with 3 layouts (`Box 2-col`, `Shelf 3-col`, `Spool Rim 35mm 4-col`), material filter, per-card checkboxes, Refill/Spool badge, temps, and EAN display.
  - Expanded Android's `BarcodeDetector` to **QR + EAN-13/EAN-8/UPC-A/UPC-E/Code128/Code39**, added `#se-ean` (`ean_barcode`) to Android Spool Editor, and linked scanned filament barcodes to existing spools or the 580-color offline catalog filtered by matched manufacturer EAN prefix.

### Fixed & Improved
- **Non-Blocking Print Finalization (`backend/printer_hub.py`):** Moved heavy FTPS/camera/backup print-end I/O outside `_mqtt_payload_lock` into tracked background tasks so live MQTT telemetry never stalls when a print completes.
- **Android Camera/Gallery/SAF Telemetry Guard (`android/src/app/bambuspool/MainActivity.java`):** Guarded `onUserLeaveHint()` with `launchingChildActivity` across all 5 child activity pickers so live UI updates stay attached when opening the camera or file chooser.

## [8.3.41] - 2026-12-02

### Added
- **Studio Guides Mega-Expansion (32 → 52 Bilingual Categories · 420+ Practical Tips · 4 Offline 3D Calculators on PC & Android)** (`frontend/studio_guides_extra.js`, `frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - Added **20 new deep-dive categories (140+ tips)**: Multi-Material AMS (`PLA+PETG`, PVA/BVOH, HIPS), Tabletop Miniatures (`0.2 mm` FDM), Overhangs & Bridges, Print-in-Place & Flexi, Spiral Vase & Fuzzy Skin recipes, TPU & Flexibles (`85A–68D`), CF/GF & Engineering Polymers (`PA6-CF`, annealing), Post-Processing & Painting, CAD/DFM Design Rules, Watertight & Food-Safe, Gridfinity & Multiboard, Cosplay & Large Parts, Layer Pauses / Magnets / G-Code, Maintenance Schedule (`50h–1000h`), Noise & VFA Ringing, VOC/UFP Safety & Acid-Free Filtration, Klipper & Multi-Vendor, 3D Pricing & Micro-Farm, `.3MF`/`.STEP` Project Workflow, and Quick Decision Matrix.
  - Added **8 Topic Group Tabs** (`All`, `⭐ Saved`, `Slicer & Settings`, `Materials & Filaments`, `AMS, Minis & Creative`, `CAD, Mechanics & Pro`, `Hardware, Plates & Farm`, `Calibration & Fixes`), **Guide Bookmarking (`⭐`)**, **1-Click Copy/Share (`📋`/`📤`)**, live result counters, and **4 Built-in Offline 3D Calculators** (Flow Ratio, Volumetric Speed `mm³/s`, Nozzle → Layer Height Advisor, Metric `M2–M6` Bolt & Heat-Set Insert lookup) on both PC and Android.

## [8.3.40] - 2026-12-02

### Added
- **Advanced Multi-Brand & Material-Tailored Filament Catalog (580+ Colors · 15 Brands · 100% Local Offline on PC & Android)** (`backend/filament_catalog.py`, `backend/db.py`, `backend/main.py`, `frontend/app.js`, `frontend/styles.css`, `android/assets/www/index.html`):
  - Expanded the built-in catalog from 130 to **580 official colors across 15 manufacturers** (Bambu Lab, Polymaker, Sunlu, eSUN, Elegoo, Rosa3D, Spectrum Filaments, Prusament, Overture, Fiberlogy, Devil Design, Creality, Eryone, Anycubic, 3DJake) and **86 distinct material lines** — including dedicated **PLA Matte** palettes for every single brand plus Bambu Lab's full 20-line lineup (`PLA Matte`, `PLA Basic`, `PLA Silk`, `PLA Metal`, `PLA Marble`, `PLA Sparkle`, `PLA Galaxy`, `PLA Glow`, `PLA Wood`, `PLA-CF`, `PETG HF`, `PETG Basic`, `PETG Translucent`, `PETG-CF`, `ABS`, `ASA`, `TPU 95A HF`, `PAHT-CF`, `PC`, `Support for PLA`).
  - Redesigned the shopping-list catalog picker on BOTH PC and Android with **Material Category Pills** (`All`, `✨ PLA Matte`, `PLA / PLA+`, `PLA Silk`, `PLA Special`, `PETG`, `ABS / ASA`, `TPU`, `Engineering`), **All Manufacturers / Per-Brand Selector**, **Interactive Material-Line Chips**, **Hue Family Quick Filters**, **Live Warehouse (`📦` / `⚠️`) & Cart (`🛒`) Badges** on every swatch, **Material Specs & Refill Availability Strip** (temps, AMS, Refill & free archived spools), roll weight selector (`250g/500g/1000g/2000g`), tactile `−`/`+` steppers, and a **Custom Color Creator** backed by `POST /api/catalogs/colors`.
  - Upgraded both PC and Android Spool Editor catalog pickers with category/brand filtering and accurate multi-brand material/subtype parsing (`PolyTerra PLA Matte`, `ePLA-Matte`, `Easy PET-G`, etc.).

### Fixed
- **Legacy DB Catalog Upgrade & Material Line Parsing** (`backend/db.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - `init_db()` now merges all missing built-in colors in a single set-diff pass even on pre-existing non-empty databases (ensuring upgraded installs never miss `PLA Matte` or newly added manufacturers) with zero duplicates.
  - Replaced naive whitespace material splitting with `parseCatalogMaterialLine()` / `mobParseCatalogMaterialLine()` so prefixed lines like `PolyTerra PLA Matte` or `Easy PET-G` store canonical `PLA` / `PETG` base materials and clean subtypes.

## [8.3.39] - 2026-12-02

### Added
- **100% Local Offline Color Catalog on Android (Shopping List & Spool Editor) + Expanded 130-Color Palette** (`backend/db.py`, `android/assets/www/index.html`, `MqttHelper.java`, `MainActivity.java`):
  - Embedded the full 130-color built-in catalog (`MOB_BUILTIN_COLOR_CATALOG`) directly inside Android AND added `Bridge.loadBundledColorCatalog()` (`MqttHelper.loadBundledColorCatalogRaw()`) so picking spools to buy from the Color Catalog works **100% locally offline** on every phone (including upgraded installs, 4G/5G, and Airplane Mode without PC), while still silently merging any extra custom PC colors in the background when reachable.
  - Expanded `CATALOG_ADDITIONS` in `backend/db.py` to 130 built-in colors across full Bambu Lab **PLA Basic, PLA Matte, PLA Silk, PETG HF, PETG Basic, PETG Translucent, ABS, ASA, TPU 95A HF** + Polymaker, Prusament, Fiberlogy, Devil Design, Sunlu, and eSUN.

## [8.3.38] - 2026-12-02

### Added
- **Truthful Printer ONLINE vs OFFLINE Detection & Display (Backend, PC, Mini-HUD, Android App, Service & Home-Screen Widgets)** (`backend/printer_hub.py`, `backend/drivers/moonraker_driver.py`, `backend/main.py`, `frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `android/assets/www/index.html`, `PrintProgressService.java`, `PrinterAppWidget.java`, `MiniPrinterWidget.java`, `SlimStatusWidget.java`):
  - Separated MQTT broker connectivity (`broker_connected`) from real printer liveness (`printer_online`, `last_seen`, `online_since`, `offline_since`). Bambu Cloud MQTT no longer falsely reports a powered-off printer as Online/Ready; a 12s initial silence check + 45s/65s `pushall` watchdog detects power-off while keeping the Cloud subscription open for instant Online detection on power-on.
  - Added clear `🟢 Online` vs `🔴 Offline` badges (with `Last seen HH:MM` timestamps, red-bordered offline cards, `"OFF"` progress, and dimmed `"—"` temperatures) across PC Topbar, PC Dashboard, Desktop Mini-HUD, Android Header & Dashboard, Foreground/Watch Notifications, and all Android Home-Screen Widgets (`4×2`, `2×2`, `4×1`).
  - Added optional **Printer Offline / Printer Online** notification toggles in PC Settings (`notify_printer_offline`, `notify_printer_online`).

### Fixed
- **Backend & Multi-Vendor Drivers (8 fixes)** (`backend/printer_hub.py`, `backend/drivers/moonraker_driver.py`, `backend/drivers/bambu_driver.py`, `backend/smart_plug.py`, `backend/bambu_cloud.py`, `backend/notifier.py`, `backend/main.py`):
  - `_mark_disconnected()` now transitions `gcode_state` to `"OFFLINE"` and clears stale nozzle/bed/chamber temps & fans; randomized MQTT `client_id` prevents broker kick-off collisions; partial AMS unit MQTT delta packets now merge instead of blanking `humidity_pct`/`temp_c`.
  - Moonraker driver now queries `&webhooks` and detects Klippy `shutdown`/`error`/`disconnected` as `OFFLINE`; `BambuPrinterDriver` matches normalized host/serial; `smart_plug.py` replaces dead `cloud_connected` key with `printer_online`; AI Camera Guard skips offline printers; Bambu Cloud login/logout triggers `hub.force_reconnect()`; hardened `sync_cloud_tasks()` status parsing and `evaluate_spool_drying()` `drying_target_temp` parsing.
- **PC Frontend & Android Hardening (7 fixes)** (`frontend/i18n.js`, `frontend/app.js`, `android/assets/www/index.html`, `MainActivity.java`, `PrintProgressService.java`):
  - Fixed duplicated `"Mini-HUD Mini-HUD"` / `"Quote Quote"` labels destroying emoji icons in PC Tools menu; fixed `translatePrinterState()` returning stale Polish text on `OFFLINE`; added `_dashReqSeq` stale-response guard to `loadDashboard()` and WebSocket disconnect offline indicator.
  - Fixed Android `MainActivity` PendingIntent requestCode collision with `MiniPrinterWidget`, removed duplicate `clearFinishedPrintState()` notification flash, guarded Android HTTP JSON parsing with `safeJsonParse()`, preserved `lastSeenMs` across service cold starts, and triggered immediate widget/telemetry refresh on `switchMobilePrinter()`.

## [8.3.37] - 2026-12-02

### Added
- **Smart Restock Forecast: Exact `♻️ Refill` vs `🧵 With Spool` Split & "Order By" Dates (Backend, PC & Android)** (`backend/burn_rate.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - `enrich_spools_with_burn_rate()` and `build_filament_shopping_list()` now count free reusable empty Bambu Lab plastic spools from your archive (`archived = 1`, `is_refill = 0`) and compute exact `recommended_refills` vs `recommended_with_spool` per filament (using the spool's own emptying shell + free archived shells) along with `total_recommended_refills`, `total_recommended_with_spool`, `free_reusable_spools`, and `next_order_by_date`.
  - **PC & Android Smart Filament Shopping List cards** (plus PC Restock Planner Watch List) display the exact `♻️ Refill` / `🧵 With spool` breakdown, free archived reusable spool count, and `📆 Order by DD.MM` deadlines — and clicking **🛒 To list** or **🛒 Add all** carries the exact `refill_qty` / `spool_qty` split directly onto your shopping list!
- **Edit Which Finished (Archived) Spools Were Refill vs With-Spool (PC & Android)** (`frontend/app.js`, `android/assets/www/index.html`):
  - Added 1-click / 1-tap **`♻️ Refill` ↔ `🧵 With spool`** toggle buttons directly on archived spool cards on both PC (`renderArchivedSpools` + `toggleSpoolRefill`) and Android (`renderSpoolsInventory` Archived tab + `mobSetRefill`), updating both active & archived caches offline/online and immediately recalculating available empty spools and Refill recommendations.

## [8.3.36] - 2026-12-02

### Added
- **Filament Warehouse Panel Inside Shopping List (Android & PC) + Offline Color Catalog** (`backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - Added a searchable **📦 Filament Warehouse** section right inside the Shopping List tab on both Android and PC showing every active filament grouped by color/material with remaining grams, `🧵 With spool` vs `♻️ Refill` counts, archived reusable spools count, live `🛒 On list` badge, and 1-tap `+1 🧵 Spool` / `+1 ♻️ Refill` quick-add buttons.
  - Bundled `catalog_colors` into `/api/mobile/bundle` so Android's full Bambu Lab & multi-brand color catalog works 100% offline on 4G/5G.

### Fixed
- **Backend & Backup Integrity (7 fixes)** (`backend/backup_sync.py`, `backend/bambu_cloud.py`, `backend/main.py`):
  - Preserved mixed `refill_qty`/`spool_qty`, `source_spool_id`, and `archived_spools` in JSON backup restore; isolated `active_spools` and uncapped `shopping_list`/`drying_logs` in `full_export=True`; normalized blank `brand`/`material` and backfilled `source_spool_id`/`note` on shopping list merge; reported malformed `spool_refill` ops in `unapplied_op_ids`; fixed Bambu Cloud sync healing orphan-reconciled `failed / 0g` prints when Cloud confirms `completed`; guarded `h.get("id")` in Cloud filament sync Passes 2–5.
- **PC Shopping List Hardening** (`frontend/app.js`):
  - Added `_shopReqSeq` stale-response guard, optimistic split updates with per-item serialized `PATCH` chains, `_shopBusy` lock on `addAllUrgentToShoppingList`, and integer rounding on catalog quantity inputs.
- **Android WebView & Native Java Widgets/Service (13 fixes)** (`android/assets/www/index.html`, `MqttHelper.java`, `PrintProgressService.java`, `PrinterAppWidget.java`, `MainActivity.java`):
  - Prevented `PrintProgressService` cold-start/reboot from wiping persisted home-screen widgets to `IDLE / 0% / 0°C`; eliminated literal `"null"` strings across widgets and notifications via `MqttHelper.optStr()`; fixed stuck foreground notification on offline widget refresh / unconfigured printer; added identity-safe `clearUiListener()` for Activity recreation; streamed signature-mismatch APK copies and attached validated network + PC pair token.
  - Fixed offline temp-spool `mobSetRefill()`, added `shopIdMap` + `source_spool_id` remapping in `flushPendingOpsToPc()`, guarded `mobShopBought()` against double-tap & stale PC qty/split conversion, protected pending spool ops & cleared restore tombstones in `mergeBundleIntoStore()`, fixed temp-spool delete during in-flight flush, fixed tare empty-string parsing & preset reset, and fixed QR pairing resetting `store.settings.preferred_conn_mode`.

## [8.3.35] - 2026-12-02

### Added
- **Refill vs With-Spool Selection & Mixed Shopping Split (PC + Android)** (`backend/db.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - Added `refill_qty` column and migration to `shopping_list`, normalizing mixed `refill_qty` + `spool_qty` splits on `POST`/`PATCH`/`GET /api/shopping-list`, merging same-filament rows regardless of `is_refill`, returning warehouse summary counts (including archived reusable spools), and creating the exact split of `is_refill=0` and `is_refill=1` spools in `POST /api/shopping-list/{id}/to-stock` (plus offline Android 4G/5G parity).
  - Added inline `🧵 Spool [−/+]` and `♻️ Refill [−/+]` steppers, `All spool` / `All refill` quick toggles, dual With-Spool + Refill catalog inputs, summary totals, and split-aware Copy/Share exports on both PC and Android.
  - Added 1-click/1-tap `♻️ Refill` ↔ `🧵 With spool` toggle pills on every spool card, `🧵 With spool` & `♻️ Refill` inventory filters on PC and Android, and an explicit With-Spool/Refill selector inside the Android spool editor modal (synced offline via `/api/mobile/sync-ops` `spool_refill`).
- **Full Mobile Filament Warehouse on Android** (`backend/main.py`, `android/assets/www/index.html`):
  - Added a Warehouse KPI summary strip (total spools, remaining kg, stock value, tappable With-Spool/Refill/Low/Dry pills), spool sorting selector (`Newest`, `Least g`, `Most g`, `Lowest %`, `Material`, `Brand`), quick `🛒` shopping action on spool cards, and **`📦 Archive`** synced via `/api/mobile/bundle` (`archived_spools`) with 1-tap **`↩️ Restore`** (`spool_restore` offline sync).

## [8.3.34] - 2026-12-02

### Fixed
- **Auto-Healing Stuck "Printing" / "Finalizing" Print History Entries (PC + Android 4G/5G)** (`backend/bambu_cloud.py`, `backend/printer_hub.py`, `backend/main.py`, `android/assets/www/index.html`):
  - Fixed a deadlock in `sync_cloud_tasks()` where prints left in `status='printing'` after a PC restart/disconnect were deferred forever by Bambu Cloud sync; bounded the LAN-finalizer grace window to 120–180s from Cloud `endTime`/`completed_at`, bypassed `cloud_baseline_task_id` for terminal Cloud tasks matching open `printing`/`finalizing` rows, allowed fuzzy-matching and updating them in-place without duplicates, and fixed `effective_deduct` spool resolution for healed completed prints.
  - Extended `PrinterHub._reconcile_orphaned_printing_rows()` to also run after initial connect (throttled every 30s, `min_age_sec=60`) whenever the printer is `IDLE`/`FINISH`/`FAILED` with no active session, and added crash-recovery inside `_finalize_print_session()` so a print can never stay stuck in `'finalizing'`.
  - Allowed `DELETE /api/prints/{id}` to delete stale `'finalizing'` rows (>180s old) instead of returning `409 Conflict`.
  - Updated Android `syncBambuCloudNow()` to exclude open `printing`/`finalizing` rows from baseline seeding, update matched stuck entries in-place when Bambu Cloud reports them completed/cancelled, and auto-close remaining >15-minute offline `printing` ghosts when neither live telemetry nor Cloud shows an active print.

## [8.3.33] - 2026-12-02

### Fixed
- **Backend, Accounting, Analytics & Lossless Backup** (`backend/main.py`, `backend/backup_sync.py`, `backend/burn_rate.py`, `backend/notifier.py`, `backend/qr_nfc_pricing.py`):
  - Preferred matching user inventory spools (e.g. `PLA Matte Charcoal`) over generic `Basic Black` fallback for `PLA (#000000)` in Analytics; isolated live hardware slot telemetry to the active printer; prevented backdated `/dry` calls from regressing `last_dried_at`; kept `grams_deducted=1` when correcting completed prints to `0 g`; hardened `/pair` query overrides with valid token checks and clamped extreme `/quote/sheet` values.
  - Made JSON backup export/import lossless (archived spools, uncapped prints/orders/drying logs, multi-printer `slot_assignments` + `manual_lock`, full spool drying/calibration columns, `spool_drying_logs`, and `client_orders.spool_id`) and validated ZIP `manifest.json` structure.
  - Fixed `/api/mobile/sync-ops` stale-write tracking across batched ops (`pre_batch_updated` + `batch_created_spools`), duplicate `spool_create` `temp_id_map` resolution, `spool_weigh` alias, `spool_delete` by `cloud_spool_id`, and 404 guards on missing spools/printers.
  - Fixed `burn_rate.py` Fallback A double-counting on untouched spools, added `OverflowError`/`NaN` guards in `notifier.py` and `qr_nfc_pricing.py`, and added an explicit volume-discount reconciliation row in printable quotes.
- **Hardware, Drivers, Camera, Smart Plug, AI Guard & Cloud** (`backend/printer_hub.py`, `backend/camera_stream.py`, `backend/smart_plug.py`, `backend/ai_guard.py`, `backend/bambu_cloud.py`, `backend/bambu_ftp.py`, `backend/model_hub.py`, `backend/drivers/base.py`):
  - Gated `_apply_tray_now` logging on `RUNNING` or `layer >= 1`, scoped `subtask_id` lookups by `printer_id`, detected mid-disconnect new jobs, made MQTT disconnects non-blocking, and guarded stale reconnect callbacks and corrupt `.3mf` temp files.
  - Added Smart Plug SSRF validation, IPv6 bracketing, `_saw_active_print` protection against pre-existing cold `FINISH`, and dual-nozzle `max(nozzle_c, nozzle_2_c)` thermal safety.
  - Reset AI Spaghetti Guard state on printer switch, stopped idle frames from polluting `_prev_gray`, caught `DecompressionBombError`, re-verified active printer & `RUNNING` state before auto-pause, and unified PL/EN Gemini alert summaries.
  - Fixed MJPEG multipart snapshot parsing (boundary-framed + `Content-Length` + EOF fallback + 10 MB cap), non-blocking FTPS close, camera viewer wakeups on printer switch, Bambu Cloud dict/list guards + closest fuzzy match + Cloud MQTT terminal print preservation, and Model Hub SSRF port validation + GitHub `/blob/...?raw=true` query stripping.
- **Desktop Launcher & PC Frontend** (`desktop_app.py`, `frontend/index.html`, `frontend/app.js`):
  - Added locale-independent Windows `netstat` parser, percent-encoded SQLite read-only URIs, automatic free-port allocation when port 8090 is occupied by a third-party app, clean exit without `pystray`, and system-browser fallback without `pywebview`.
  - Fixed HTML5 `step` attributes, added double-submit guards and `try/catch` error handling across forms/actions, prevented unhandled network-error rejections, fixed stale printer-form flags on reset, guarded missing `Notification` API, and fixed `undefined`/`null` toast strings.
- **Android Native, Widgets, WebView & Stream Deck** (`android/`, `integrations/streamdeck/com.spoolpilot.sdPlugin/bin/core.js`):
  - Avoided `ForegroundServiceStartNotAllowedException`, marked `ccSched`/`ccLoadedMs` `volatile`, computed live offline colour-change countdowns, suppressed advancing finish clocks on stale widgets, gated widget refresh intents on configured serial, fixed EXIF APP1 bounds, foreground NFC `RTD_TEXT` tags, `/s/<id>` URI parsing, and stream `try-with-resources`.
  - Fixed WebView dryer timestamps (`mobParseTs`), offline temp-ID QR & quick-deduct guards, `Number.isFinite` quote/stats formatters, material success-rate base-material normalization, custom printer model preservation in Settings, live offline colour-change timeline, `plateClearedByUser` across PC/Moonraker/PrusaLink polls, offline `mount_spool` preservation, and resetting `"standalone"` mode on QR/NFC pairing.
  - Fixed Stream Deck IPv6 Host bracketing, 8 s WS handshake timeout, `willDisappear` cleanup, and Safe Pause/Resume hold completion.

## [8.3.32] - 2026-12-02

### Added
- **32 Bambu Studio / OrcaSlicer Guides (+11 New Categories, 280+ Tips — PC + Android, EN + PL)** (`frontend/app.js`, `frontend/index.html`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - Expanded Studio Guides from 21 to **32 offline categories** with **Build Plates**, **AMS Color Painting**, **Modifiers & Booleans**, **Threads & Fasteners**, **HueForge & Lithophanes**, **Glass-Clear PETG/PC**, **Cooling & Chamber**, **Drying & Storage**, **OrcaSlicer vs Bambu Studio**, **Batch Production & AMS Auto-Refill**, and **Bambu HMS Codes & Cold Pull**, plus an **Expand / Collapse All** toggle on Android.
- **Upgraded Android Home Screen Widgets (All 4 Widgets)** (`android/res/drawable/widget_*.xml`, `android/res/layout/widget_*.xml`, `android/res/xml/widget_info*.xml`, `android/src/app/bambuspool/PrinterAppWidget.java`, `MiniPrinterWidget.java`, `SlimStatusWidget.java`, `SpoolRackWidget.java`, `PrintProgressService.java`):
  - Sleek dark-slate gradient backgrounds, elevated slot/footer tiles, pill status & action controls, rounded gradient progress bars, live next multi-color change readout (`🎨 →A1 14m`), Command Center big `%` + Spools shortcut (`🧵`), Slim Bar live 4dp progress strip, Spool Rack slot labels (`A1–A4`) + rounded color swatch pills + fill-level bars + low-spool pill, and localized widget picker descriptions (`targetCellWidth`/`targetCellHeight`).

### Changed
- **Refined PC & Android UI Craft (100% Features Preserved)** (`frontend/styles.css`, `android/assets/www/index.html`):
  - Cleaner surface depth, crisp borders, subtle active indicators, refined Studio Guides cards & parameter pills, accessible focus rings, and sleek desktop scrollbars without removing any feature.

### Fixed
- **Colour / Spool Stats Deduplication & `#000000` Canonicalization (PC + Android)** (`backend/main.py`, `android/assets/www/index.html`):
  - Merged fragmented generic/hex-only entries (`PLA`, `PETG`, `PLA (#000000)`, `PETG (#000000)`) in **Most Used Colours / Spools** into matching user inventory spools or clean standard names (`PLA Basic Black`, `PETG Basic Black`, `PLA Basic White`, `PLA Basic Gray`) while preserving named spools untouched; also cleaned raw `(#000000)` tags in Print History `_enrich_breakdown_entry()`.
- **Live Playwright Browser QA Fixes** (`frontend/app.js`, `android/assets/www/index.html`):
  - Synchronously cleared/re-translated PC Analytics & Global Drying History containers and Android `#sm-dry-logs-hdr` on immediate PL→EN switches (0 leaks across 9,600+ PC and 5,200+ Android DOM elements), and guarded `refreshDryingLogsList` / `removeDryingLog` / `removeGlobalDryingLog` against transient fetch errors.

## [8.3.31] - 2026-12-02

### Fixed
- **Single-Colour / Same-Tray Colour-Change Timeline Fix (PC + Android + Lock-Screen Notifications)** (`backend/main.py`, `backend/gcode_analysis.py`, `backend/threemf.py`, `frontend/app.js`, `android/assets/www/index.html`, `android/src/app/bambuspool/PrintProgressService.java`):
  - Collapsed consecutive tool changes resolving to the same physical AMS tray `(ams_id, slot_id)` in `_next_color_change()` (returning `None` when only 1 physical tray is used), PC `renderColorTimeline()`, Android `mobColorSchedule()`/`renderMobColorTimeline()` (with stale `store.cc_sched` cleanup), and Android `PrintProgressService.nextColorChangeText()` — stopping single-colour prints sliced from multi-filament 3MF profiles from listing every layer as `→ A2`.
  - Ignored non-filament `T` codes (`>= 64`, e.g. `T254`/`T255`/`T1000`) in G-code analysis & 3MF extraction.
  - Summed `used_g` and G-code extrusion across all project filaments mapped to the same physical AMS tray in `_compute_active_print_filament()`.
  - Added `slicer_rem_cur` proportional progress & row-ETA scaling so Layer 0 never jumps to `70%` or clamps future colour changes to `now`.

## [8.3.30] - 2026-12-02

### Fixed
- **Deep Full-Stack Bug Hunt (46 Verified Fixes across Backend, Drivers, Parsers, PC Frontend, Android Native/WebView & Stream Deck)**:
  - **Security & Auth**: redacted cleartext printer `access_code` and `api_key` on `printer`, `printer_config`, `printers_list`, and `printers` for unpaired LAN clients in `GET /api/mobile/bundle`; restricted `POST /api/updater/install-windows` to local requests (`403` remote) and ignored untrusted `download_url` overrides so SHA-256 verification always runs; moved Gemini Label Scanner key from `?key=` query string to `x-goog-api-key` header; enforced `_safe_bambuddy_child` path-traversal & image-extension allowlist in `backend/importer.py`; sanitized Printables filenames & GitHub `clean_repo` in `backend/model_hub.py`.
  - **Sync, Drying History & Analytics**: tracked `deducted_spool_ids` (`print_quick_deduct`) and `spool_id` (`delete_drying_log`) in `batch_touched_spools` during `/api/mobile/sync-ops`; propagated `completed_at` on offline `dryer_stop` without regressing newer `last_dried_at`; scoped `drying_stats` and `by_spool` by `days` and split multi-material `slot_breakdown_json` accurately in `by_material` (PC & Android); fixed PC `addAllUrgentToShoppingList` sending `color_hex` instead of `rgba` (preventing white `#FFFFFF` shopping items) and live-refreshed PC Drying History & badge; routed Android `delete_drying_log` & `print_fav` via `/api/mobile/sync-ops`, linked offline drying logs via `client_log_id` to prevent resurrection on reconnect, recorded expired dryer timers in `store.drying_logs`, remapped `drying_logs.spool_id` on `id_map`, fixed `evalDrying(s).due` wet count, and passed `recommended_rolls` to `mobShopAddFromSpool`.
  - **Hardware, Camera, Smart Plug, AI Guard & Cloud**: avoided competing port-6000 TLS snapshot sockets when live A1/A1 Mini MJPEG viewers are active; preserved Webhook smart plug OFF state across `poll_status()` and normalized URL schemes; only disarmed Android local smart-plug auto-off after switch success (with 60s retry); stopped AI Guard from promoting Gemini `"ok"` frames to `"alert"` on low sensitivity; scaled cancelled/failed Bambu Cloud breakdowns proportionally to recorded grams; recognized Cloud-MQTT Bambu printers as online in `BambuPrinterDriver`; bracketed IPv6 hosts in `resolve_camera_candidates()`; fixed `_split_breakdown_by_layers` single-filament slot ≥ 2, finalization `persist_only` 3MF fetch, and `sess.ams_type` breakdown labels.
  - **Parsers, Slicers, Android Native & Stream Deck**: fixed `M73 P.. R.. L..`, quoted `EXCLUDE_OBJECT_START NAME="..."`, purged-weight regex, `NaN` density, and `effective_wanted_plate` thumbnail in `gcode_analysis.py`/`threemf.py`; rewrote ASCII STL fallback per facet and skipped degenerate 3MF triangles with unique `<part id>` in `mesh_engine.py`; mapped `PA6-CF`/`PA12-CF`/`PAHT-CF`/`Nylon`/`TPE`/`BVOH` properly, preserved `0.0` cost, and clamped negative grams in `slicer_bridge.py`; handled `#`/`?` paths in Bambuddy SQLite URI; fixed FTPS 0-byte `PROT C` fallback & exact stem match; added `NaN`/`Inf` guards & `PET-G`/`PA6`/`TPU95A` densities in `filament_math.py`; fixed `_safe_hex_color("#FF0000FF")`; closed Android `mqttSocket` off main thread and detached idle foreground notification when UI is open; fixed `MainActivity` `removeJavascriptInterface("NativeBridge")`; fixed `PrinterAppWidget` `isNull("hex")`; fixed Android AI Label Scanner composite materials, PrusaLink/OctoPrint resets, Full Cloud Import historical breakdowns, and Stream Deck manual AI Guard alert flashing.

## [8.3.29] - 2026-12-01

### Added
- **Full Filament Labels in Print History (PC + Android)** (`backend/db.py`, `backend/main.py`, `backend/printer_hub.py`, `backend/bambu_cloud.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - Added canonical `format_spool_filament_label()` / `format_spool_display_name()` with token deduplication and live spool lookup enrichment in `_serialize_print()`, so both new and pre-existing historical prints display full `material + subtype + color_name` (e.g. `PLA Matte Ash Gray`) across PC History, Android History cards, Android print detail sheets (with flex wrapping), and search.
- **Global & Per-Spool Drying History with Delete (PC + Android)** (`backend/main.py`, `frontend/index.html`, `frontend/app.js`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - Added `GET /api/drying-logs`, bundled `drying_logs` in `/api/mobile/bundle`, and added offline `delete_drying_log` op support in `/api/mobile/sync-ops`.
  - Added a dedicated **🔥 Drying History** sub-tab under **Spools** on both PC and Android (plus per-spool drying logs in the Android spool modal) with a **🗑️ Delete** button on every entry that cleanly recalculates `spools.last_dried_at`.
- **Expanded Analytics & Smart Spool Restock Advisor (PC + Android)** (`backend/burn_rate.py`, `backend/main.py`, `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html`):
  - Added period filters (`7d`/`30d`/`90d`/`All`), Smart Restock Advisor (burn rate, days remaining, order-by deadline, **4+ roll Bulk Bundle ~15% savings**, 30/60-day material demand forecast, 15–45d Watch List, ♻️ Refill tips, 1-click & bulk **"Add all urgent to shopping list"**), Top Colors/Filaments leaderboard with full labels, Cost/Print + Cost/Hour + Cost/g, Material Reliability (% OK), weekday & time-of-day rhythm, streaks, personal records, inventory health, and drying stats.
- **Expanded Bambu Studio Tips & Settings Guides (15 → 21 Categories on PC + Android)** (`frontend/app.js`, `frontend/index.html`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - Added 6 new guide categories (190+ practical tips): **Settings Recipes**, **Nozzles 0.2–0.8 mm**, **Pro Filaments**, **Bambu Models (A1/P1S/X1C/H2D)**, **Surface & Seams**, and **Pro Workflow**.

### Fixed
- **Deep Full-Stack Bug Audit (33 Verified Fixes — 12 Backend, 21 PC & Android Frontend)**:
  - **Backend**: fixed FTPS `.3mf` vs print finalization race, Stream Deck unassigned AMS RFID `remain` & `tray_weight`, period-scoped waste summary & `COALESCE` NULL aggregates, `_auto_complete_expired_dryers` non-regression of newer `last_dried_at`, `sync_cloud_tasks` exact `cloud_task_id` ordering, non-finite cloud weight guard, preservation of `core_weight == 0.0` & `cost_per_kg == 0.0` (free spools/refills), `COALESCE(weight_used, 0.0)` guards, `print_fav` sync op & active printer reload in `/api/mobile/sync-ops`, `printer_spec` forwarding to multi-slicer export, `_load_serialized_spools` in `/api/studio/analyze-3mf`, `skipped_objects` dict reset, and `NaN` protection in `/quote/sheet`.
  - **PC & Android Frontend**: fixed UTC timestamp parsing (`dryAgoText`/`fmtDate`), `<details open>` preservation in `renderDryingBanner`, `quickDeductPrintMobile` cost & stats sync, active `printing`/`finalizing` status badges, `mobSpoolPickCatColor` subtype reset, `completed_purge_grams` waste KPI alignment, offline relative `photo_url` guard, 30s dryer completion UI refresh, `launchQueueItemMobile` temp-ID flush, unchanged-weight PATCH omission, `print_fav` `cloud_task_id` sync, empty PC URL guard in `downloadPcSqliteDb`, PC `unit_telemetry` snake_case AMS badges, `renderMobColorTimeline` real clock, AI Guard boolean `false` fix, multi-vendor direct LAN IDLE clear, Chamber LED toggle preservation, and `?lang=` propagation on printer switch/reconnect.

## [8.3.28] - 2026-12-01

### Fixed
- **Backend Modules, Drivers, Backup/Restore, Drying & Desktop Wrapper (14 Fixes)** (`backend/backup_sync.py`, `backend/threemf.py`, `backend/preflight_and_spoolman.py`, `backend/bambu_ftp.py`, `backend/camera_stream.py`, `backend/ai_guard.py`, `backend/notifier.py`, `backend/burn_rate.py`, `backend/drivers/base.py`, `backend/drivers/prusalink_driver.py`, `backend/smart_plug.py`, `backend/importer.py`, `desktop_app.py`):
  - **Backup & Restore Hardening**: enabled `PRAGMA foreign_keys = ON` in JSON restore so `spool_drying_logs` cascades cleanly, cleared `spool_usage_logs` on prints-only restores (preventing duplicate burn-rate entries), added safe `_opt_int`/`_opt_float` coercion with `diameter_mm` default `1.75` and `NaN`/`Inf` protection, serialized restores with `_get_backup_lock()`, fixed SQLite connection leaks on connect errors, prevented failed backups from overwriting `last_backup_at` and silencing auto-backup for 24h, and enforced streaming decompression byte/count caps in ZIP restore and 3MF thumbnail extraction (`_read_zip_member_capped`).
  - **3MF Pre-Flight, Spoolman & Material Safety**: fixed multi-filament `.3mf` G-code fallback truncating `; total filament weight [g]` at the first comma (preserving all slots + enriching material/color metadata), fixed Spoolman blank CSV phantom rows, `0.0`g refill tare preservation, and partial-spool `cost_per_kg` denominator using `filament.weight`; switched `notifier.py` and `burn_rate.py` to token-boundary material matching so `"PASTEL PLA"` / `"SPACE GRAY PLA"` no longer match Nylon (`PA`, 80°C) and `"PCTG"` no longer matches `"PC"`, added `PPA-CF` / `PET-CF` / `PPS-CF` drying presets, guarded non-finite burn-rate config values, and fixed unreachable `order_soon` when `reorder_lead_days >= 14`.
  - **Hardware Drivers, Camera, AI Guard, Smart Plug, Importer & Desktop**: closed FTPS TCP sockets on TLS handshake errors, fixed `CameraBroadcaster.get_snapshot(force_refresh=True)` hanging/returning dark frames during the 8s zero-viewer cooldown, honored configured `ai_guard_sensitivity < 55%` in CV temporal persistence, fixed `normalize_host_and_base_url()` for reverse-proxied Moonraker subpaths / invalid ports / IPv6, added `/api/version` firmware lookup for PrusaLink, stripped `Accept: application/json` and restricted `X-Api-Key`/auth to same-host camera snapshots, fixed Tasmota multi-relay `POWER1` & `http://` URL prefix handling, deduplicated Bambuddy 638-color catalog import and enforced single `is_active = 1` printer, and loaded `backup_local_dir` + `preferred_slicer` from DB in `desktop_app.py`.
- **REST API & PC Frontend (13 Fixes)** (`backend/main.py`, `frontend/app.js`):
  - Protected saved printer `api_key` on `PUT /api/printer` and `#form-printer` submit, and passed `printer_id` in active printer **Test Connection** so saved API keys authenticate cleanly.
  - Hardened XSS/URL handling: switched `dismissRecommendationModel` buttons to `jsArg()`, validated print queue & model inspect external links with `safeUrl()` + `rel="noopener noreferrer"`, and fixed double-escaped `&` in shopping list store URLs.
  - Fixed Mini-HUD silently dropping live `ai_guard_update` / `ai_guard_alert` WebSocket events when `printer` is absent, delegated `toggleEditPrinterDriverFields()` `#card-bambu-cloud` visibility to `syncBambuCloudCardVisibility()`, fixed Quote PDF / Live / Order HTTP 422 errors on blank optional params or fractional minutes, included archived spools in Spoolman deduplication, classified Pydantic `ValidationError` in `/api/mobile/sync-ops` as permanent `rejected_op_ids`, reconnected printer + smart plug after backup restore, added `slot_breakdown_json` fallback to `DELETE /api/prints?restore_grams=true`, prevented Cloud breakdown resync from wiping usage-fix inputs on unmatched slots, returned HTTP 400 on failed Studio reopen, fixed double-scaled `end` clock on `renderColorTimeline`, honored Cancel / comma decimals on queue & maintenance prompts, and localized the AI Check toast.
- **Android Native, Widgets, Mobile WebView & Stream Deck (14 Fixes)** (`MainActivity.java`, `PrintProgressService.java`, `PrinterAppWidget.java`, `android/assets/www/index.html`, `integrations/streamdeck/`):
  - Fixed `flushPendingOpsToPc()` checking nonexistent `o.type`/`o.temp_id` (preventing loss of queued custom ops for offline-created spools) and normalized `slot.spool_id` across `printers_list` (fixing offline multi-printer switching and secondary-printer Cloud filament deduction).
  - Streamed `downloadBinaryToDownloads()` directly to MediaStore/FileOutputStream (preventing `OutOfMemoryError` on large SD-card timelapses), added `PrintProgressService.onUiAttached()` to clear stuck `idleWatching` latch on reopen, guarded `ioPool`/`httpPool` against `RejectedExecutionException` on `onDestroy()`, guarded superseded MQTT workers with `isCurrentWorker()`, woke sleeping MQTT backoff workers immediately on network handoff, and upgraded all 4 Android home widgets to 64-bit `long` non-zero spool IDs.
  - Read PC URLs strictly from `store` in `getReachablePcBase()` / `callPcIfReachable()`, stopped Bambu MQTT & reset `live` on non-Bambu printer add/save, persisted `#cfg-cloud-region` on Save, passed `X-Api-Key` on direct LAN Moonraker pause/resume, respected `plateClearedByUser` in `onNativeMqttMessage()`, routed Tailscale `*.ts.net` MagicDNS & QR hosts to `remote_base_url`, and stopped Stream Deck Progress key / Touch Strip from flashing red when AI Guard is disabled.

## [8.3.27] - 2026-12-01

### Fixed
- **Live Print Accounting, Color-Change Timeline, Multi-Printer Hub & Bambu Cloud (11 Backend Fixes)** (`backend/printer_hub.py`, `backend/main.py`, `backend/gcode_analysis.py`, `backend/bambu_cloud.py`):
  - **Color-Change Timeline & AMS Mapping**: stopped passing unused loaded AMS trays into `plan_slots_to_trays()` in `_next_color_change` so explicit `ams_mapping` is never discarded on 2- or 3-color prints in a 4-slot AMS; stopped recording stale previous-print trays during `PREPARE` / layer 0; fixed AMS HT (`128..135`) labels using `format_slot_label()`; fixed dropped first color change when G-code omits explicit `T0` before layer-1 extrusion; backfilled layer-1 color changes occurring before the first `M73 R`; and switched layer/color-change ETA to proportional slicer scaling so Sport/Ludicrous/Silent speed modes never clamp future changes to `0 min` or double-scale.
  - **Multi-Printer Isolation & Session Lifecycle**: added `printer_id`, `ams_type`, and `avg_watts` to `ActivePrintSession` (reviving mid-print external spool swap accounting and the `delete_printer_from_fleet` active-session guard, and preventing unmount `None` crashes); guarded MQTT `on_connect`/`on_disconnect`/`on_message` callbacks against stale client/serial and `poll_rest_driver_once` against stale drivers; reset `_ams_mapping_*`, `skipped_objects*`, `firmware_version`, and `wifi_signal` on printer switch; cleared stale `ams_mapping` on print finalization so Print #2 within 180 s is never blocked; stopped misclassifying explicit `FAILED` prints at `>= 99%` as `"completed"`; kept unassigned active AMS trays accurate instead of blaming Slot A1; added single-filament `tool = 0` live-gram & purge fallbacks for `slot_id >= 2`; filtered out finalized sessions in `_compute_active_print_filament` and `printer_layer_eta`; and cleared `_last_rfid_sig` on empty slots / slot moves so moving an RFID spool `A1 → A2 → A1` always re-assigns `A1`.
  - **Bambu Cloud Sync & Breakdown Resync**: fixed incremental `sync_cloud_tasks` pagination by checking the oldest task on each page rather than requiring every task on page 1 to be unknown; wrapped `fetch_cloud_breakdown_for_print` in error handling with `device_id` filtering and 600-task pagination (`limit=50`); and aligned external tray `254` to External #1 (`255:0`) vs `253` to External #2 (`254:0`).
- **PC Frontend & API Contract (12 Fixes)** (`frontend/app.js`, `frontend/index.html`, `frontend/styles.css`):
  - Anchored `#live-cc-timeline` and `#live-job-info` outside `.job-metrics-row` flex container so the color-change bar renders full-width below metrics, and decoupled `renderColorTimeline` from `estimated_total_g > 0`.
  - Fixed `quickSearchIdea()`, `activateZeroWasteBounty()`, `/` and `Ctrl+K` shortcuts, overdue maintenance banner, onboarding/empty-prints CTAs, quote-to-order jump, library upload/scan jumps, and AI Guard settings links so every cross-tab jump activates the exact target sub-tab/category.
  - Fixed `switchTab("rpg")` recommendation cache reuse (`hero_picks`/`all_items` → `state.dashHeroPicks`), coordinated `#card-bambu-cloud` visibility between WebSocket ticks and `setPcSettingsCat()`, guarded `applyGamificationVisibility(false)` against stranding users on a blank `#tab-rpg`, reset `#sel-active-printer` on `"add_new"`, fixed `sync-cloud` printer count when existing printers update, added monotonic sequence guards to `run3DModelSearch()` and `#inp-layer-eta` (with `max="100000"` and clean 422 message parsing), and routed all 4 FormData upload endpoints through `api()`.
- **Android Native Services & Mobile WebView (7 Fixes)** (`MainActivity.java`, `PrintProgressService.java`, `android/assets/www/index.html`):
  - Fixed dead `📱 Bambu Handy` button in AI/Cam tab (`openBambuHandy()` → `openBambuHandyMobile()`).
  - Stopped `pullBundleFromPc()` from wiping saved Tailscale `remote_base_url` when tapped before opening Settings.
  - Added `Bridge.stopMqtt()` and unconditional `ACTION_STOP` handling in `PrintProgressService` so switching to a non-Bambu printer immediately terminates the old Bambu MQTT loop.
  - Added `requestPushAllStatic()` in `MainActivity.onStart()` so resuming the app immediately refreshes the WebView Dashboard.
  - Fixed multi-printer state bleed (`bundleMerged` check + clearing `active_print_filament`/`cc_sched`/`job_settings`/`printer_info`) in `switchMobilePrinter()`.
  - Fixed `enterIdleWatch()` `inForeground` guard, active-print watch notification copy (never claiming `"idle"` mid-print), and `refreshLockScreenNotification()` `idleWatching` guard.
  - Capped `customOps` retries (`<= 20`), dropped orphaned unmapped temp-spool ops, and remapped server IDs for offline-created queue/order/shopping items in `flushPendingOpsToPc()`.

## [8.3.26] - 2026-12-01

### Added
- **Expanded Bambu 3D Tips (15 Categories, 135+ Practical Rules on PC & Android)** (`frontend/app.js`, `android/assets/www/index.html`, `frontend/i18n.js`): more than doubled the offline Bambu Studio / OrcaSlicer reference guide from 7 to **15 structured categories** in both Polish and English — *Layers & Nozzles (0.2–0.8 mm)*, *Walls & Shells*, *Infill Patterns*, *Supports & PLA↔PETG Interface*, *Purge (AMS / AMS Lite)*, *PEI Plates & First Layer*, *Speed, Max Volumetric Flow & Fans*, *Scarf Seams, Ironing & Bridges*, *Calibration (K-Factor, Flow, Retraction)*, *Key Checkboxes*, *Materials & Drying*, *Tolerances, Screws & Magnets*, *Functional FDM Design & Orientation*, *Troubleshooting (Symptom → Fix)*, and *Keyboard Shortcuts & Tricks* — keeping the exact same searchable table + pro-tip/warning layout.

### Improved
- **Clean Separation of Main Dashboard vs. Model Search vs. RPG & Community (PC & Android)** (`frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - **PC Main Dashboard (`#tab-dashboard`)** is now 100% pure Workshop Operations (KPIs, Live Telemetry & Camera, AMS Slots, AI Spaghetti Guard, and Recent Prints) with zero recommendations, search, or RPG clutter.
  - **PC Sidebar** adds a dedicated **Explore & Community** section with two completely separate top-level tabs: **Models & Picks** (*Search & Import*, *For You 200+*, *Categories & Contests*) and **RPG & Community** (new `#tab-rpg` housing the 50-rank RPG hero card, 16 Skill Trees, 60 Challenges, Weekly Boss, Idea Roulette, and personalized Next-Print recommendations).
  - **Android Live Home (`#p-live`)** is now 100% pure Printer Telemetry + AMS Slots, moving the RPG summary card and *What to Print Next? (+XP)* fold cleanly into the dedicated **RPG MAX** sub-tab (`#msub-ch`).

## [8.3.25] - 2026-12-01

### Improved
- **PC Web & Desktop UI Organization (Zero Features Removed)** (`frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, `frontend/i18n.js`): replaced the wrapping two-row topbar with a clean desktop **Left Sidebar Rail** (grouped under *Workshop*, *3D Workflow*, and *Business & System* with footer language selector) paired with a slim sticky single-row utility topbar (unified printer switcher + live status, Cloud sync, Tools popover, Notification Center); added segmented sub-tabs to the 3 longest views — **Models & Picks** (*Search & Import*, *For You 200+*, *Categories & Blueprints*, *RPG & Quests* with folded Quick Import Bridge), **Library & Slicers** (*Library & Queue*, *Slicers & Pre-Flight*, *Cheat Sheets*, *SD Card & Timelapse* with pinned Plate Basket), and **Orders & Service** (*Orders & ROI*, *Service & Maintenance*, *Analytics & Costs*); reordered Dashboard so **Recent Prints** appears above Next-Print Recommendations (capped to 4 picks by default with 1-click *Show all 12* expand) and folded AI Guard inspection logs when clean; split History into a clean header row + dedicated filter bar; de-boxed Spool cards and calmed excessive card gradient washes; split Settings' Fleet + Rates mega-card into two focused cards with explicit `data-settings-cat` routing and folded Recent Backups; fixed the 3-label `.two-col` grid bug in `#modal-spool`, elevated `#quote-results-box` above folded pricing/margin parameters in `#modal-quote`, and folded `#wiz-setup-guide` in `#modal-add-printer`.
- **Android Mobile Companion UI Organization (Zero Features Removed)** (`android/assets/www/index.html`): streamlined the mobile top header to a crisp single 44 px row (`SpoolPilot` + unclipped `#net-pill` + `📷 / ⚙️ / 🔄`) by relocating language & TTS controls into a structured **More Drawer** grouped into *Workshop Modules*, *Quick Tools & Preferences*, and *System*; converted the 2,640 px Settings bottom sheet into a **4-tab modal** (*Fleet*, *Alerts*, *Rates*, *Backup & Updates*) with Fleet & Cloud active by default, folded CSV/DB exports, and a sticky bottom *Save All Settings* button; reordered Dashboard so **AMS Slots** sit immediately below the live printer card and folded *What to Print Next* below; eliminated the duplicate search bar on *6-Engines*, folded secondary Paste-URL / Add-Queue / Quote-tuning / 14-day-chart / AI-logs blocks, de-nested the Spools list card, rendered Studio Cheat Sheets as collapsible accordions (fitting all 7 guides on one screen), and increased bottom pane clearance so the scanner FAB never overlaps cards.

## [8.3.24] - 2026-12-01

### Fixed
- Hardware, camera, FTPS, smart plug & slicer integrations (`backend/bambu_ftp.py`, `backend/camera_stream.py`, `backend/ai_guard.py`, `backend/smart_plug.py`, `backend/preflight_and_spoolman.py`, `backend/lan_discovery.py`, `backend/notifier.py`, `backend/label_scanner.py`, `backend/updater.py`, `backend/importer.py`, `backend/bambu_studio.py`, `backend/slicer_bridge.py`, `backend/mesh_engine.py`): fixed Bambu A1 / A1 Mini FTPS `PROT P` -> `PROT C` fallback and prevented `_working_skip_ssl_cache` poisoning on TLS data-channel errors; added `force_refresh` through `CameraBroadcaster` / `BambuDriver` / `PrinterHub` so AI Guard Auto-LED captures a fresh lit frame instead of the cached dark frame, prevented competing port 6000 sockets when MJPEG streaming is active, and isolated cached frames by printer IP; serialized `AICameraGuard.inspect_now` with a lock, enforced `ai_guard_sensitivity` thresholds above 75%, and filtered Gemini `thought` parts in both AI Guard and Label Scanner; preserved positional slot/material/color indices on `0 g` multi-filament G-code slots and switched `.3mf` G-code reading to bounded streaming; validated Tuya command/poll error dicts and unsupported plug types, and latched Night Auto-Off cooldown across `FINISH -> IDLE` transitions; bound/joined multicast SSDP (`239.255.255.250:2021/1990`), fixed A1 Mini `180×180×180 mm` fallback dimensions, and tightened PrusaLink/OctoPrint HTTP fingerprinting; deferred daily drying reminders during Quiet Hours and fixed `ntfy` URL scheme detection; preserved `PCTG` material, `0°C` bed temp, and `0.0` confidence in Label Scanner; enforced `/releases/download/` suffix validation and locking in `updater.py`; fixed Bambuddy multi-printer maintenance log `printer_id` and older DB schema compatibility; stopped clamping high-temp enclosed materials (`ABS`/`PC`/`PA`) to A1 Mini `80°C`, normalized `PA12-CF`/`PET-G`, fixed Creality `PLA+` inheritance, `hex` color fallback, and `appdata_override` Bambu Studio export; guarded `.3mf` mesh parsing against `NaN`/`Inf` vertices and Spoolman JSON against non-object primitives.
- Core backend API, Windows desktop & Stream Deck (`backend/main.py`, `desktop_app.py`, `backend/recommendation_engine.py`, `backend/inspiration_hub.py`, `integrations/streamdeck/`): made `DELETE /api/prints/{id}` atomic (`BEGIN IMMEDIATE`, `404` on missing, `409` on `finalizing`, single gram restoration, `spools.updated_at` bump); excluded `printing`/`finalizing` prints from dashboard totals, waste summary, and analytics, and preserved weighed `spools.weight_used` in analytics `by_spool`; tracked mid-print external `mounted_spool_id` swaps in `assign_log`, blocked mounting archived spools, synced external slot `(255, 0)` on `PUT /api/printer` insert, guarded `DELETE /api/printers/{id}` with `BEGIN IMMEDIATE` and active-session checks, and synchronized `print_queue` / `deleted_cloud_spools` tombstones on `PATCH /api/spools/{id}` archive/unarchive; fixed `wintypes` `NameError` in `WindowsTaskbarProgress.update()`; skipped `xp_quests` queries when gamification is disabled and fixed `inspiration_hub` unknown-category blueprint fallback; fixed Stream Deck `active_spool` precedence, Cloud MQTT `online` detection, AI Guard `disabled` SVG badge, Pause `keyUp` re-render after long hold, and `/mini-hud` WebSocket `refresh`/`ai_guard_update` handling.
- Android native, standalone WebView & PC frontend (`MainActivity.java`, `MqttHelper.java`, `android/assets/www/index.html`, `frontend/app.js`): eliminated out-of-order `saveState`/`saveStateAsync` races with a monotonic sequence guard, added SAF `"wt"` fallback and API 26–28 permission fallback, and trimmed/evicted stale `DNS_CACHE` entries on TLS/HTTPS failure; escaped material regex and enqueued `spool_create` ops in `importNewCloudSpoolsOnMobile`, deferred `customOps` on batch failure or unmapped temp IDs, added `spool_id` to `mobSetRefill`, guarded `saveSpoolFromEditor` against mutating in-flight creates, cleaned up multi-printer `mounted_spool_id`/`slots` and cloud tombstones on delete, flushed `pending_ops` before `refreshQueueMobile`, aborted `quickDeductPrintMobile` when no spool matches, fixed `togglePrintFavMobile` under `"fav"` filter, and reset stale MQTT live metrics on new print start; handled `ai_guard_update` WS events in PC `app.js`, recomputed live print spool grams on WS `"state"` ticks, fixed 0-printer `#sel-active-printer` & per-printer state reset, preserved `#shop-color-filter` across refreshes, and recognized `"paid"` alongside `"rozliczone"` in Client Orders.

## [8.3.23] - 2026-12-01

### Added
- 1-click Bambu Cloud breakdown resync inside `Correct usage` (`POST /api/prints/{id}/resync-cloud` and `GET /api/prints/{id}`): lets you fetch exact per-slot multi-material grams (e.g. PLA body vs PETG support interface) from Bambu Cloud for any archived print (including prints beyond the latest 300) and auto-fill the spool correction fields.

### Fixed
- Critical LAN `.3mf` parsing & finalization reliability (`backend/printer_hub.py`, `backend/bambu_cloud.py`, `backend/gcode_analysis.py`, `backend/threemf.py`): restored missing `import re` in `printer_hub.py` that caused FTPS `.3mf` parsing to raise `NameError` and leave prints stuck in `status='finalizing'`; wrapped finalization `.3mf` parsing in `try/except`; included `'finalizing'` in open-row reconciliation and guarded against hijacking terminal rows on reprints; stamped `completed_at` on entering `'finalizing'` with a 10-minute staleness guard in `bambu_cloud.py`; fixed `tray_exist_bits` empty-tray ghost spool cleanup, `ams_mapping` preservation across `project_file` -> print start, AMS HT `decode_tray_index` (`512..1023`), `plan_slots_to_trays` same-tray/live mapping, `s_obj` gating during `PREPARE`, and single-filament tool-0 fallback; initialized `cloud_baseline_task_id` only from terminal tasks (`status 2/3`), computed real elapsed duration for cancelled cloud prints, and stopped re-deducting already-imported unassigned cloud tasks.
- Backend API, backups, drivers, pricing & PC frontend (`backend/main.py`, `backend/backup_sync.py`, `backend/burn_rate.py`, `backend/drivers/`, `backend/qr_nfc_pricing.py`, `frontend/app.js`): hardened `correct-usage` (`BEGIN IMMEDIATE`, `finalizing` guard, empty ledger fallback, real slot labels, original print timestamp, `filament_type`/`filament_color` sync); preserved latest `last_dried_at` and active dryer timer when logging backdated drying sessions and converted `#dry-when` local timestamps to UTC ISO; fixed `sync-ops` expired-dryer ordering, partial stale `spool_update` preservation, and HTTP `409/429/5xx` retries; fixed JSON backup restore (`printers.id`/`runtime_seconds`, single `is_active`, nested `drying`, `slot_assignments`, `purge_grams`, rebuilt `spool_usage_logs`); fixed `burn_rate` `settings=None` crash, OctoPrint `error`/`paused`/`cancelling` precedence + `length` fallback, PrusaLink list metadata summing, active filament `"Mounted Spool"` label on AMS prints, future-layer color-change timeline filtering, `renderWasteStrip` purge double-counting, weigh modal `0.1 g` precision, `/quote/sheet` query params & currency, and VAT-excluded ROI order revenue.
- Android widgets, foreground service & standalone WebView (`PrinterAppWidget.java`, `PrintProgressService.java`, `MainActivity.java`, `android/assets/www/index.html`): fixed `NullPointerException` in `PrinterAppWidget` on empty AMS slots and isolated each widget update; added `plateCleared` and `inForeground` tracking in `PrintProgressService` (preventing `FINISH` resurrection after Clear, false cooling alerts on cancel-to-`IDLE`, mid-print foreground loss, and stale state leaks on printer switch); added `Authorization: Bearer` header for LAN/VPN binary downloads; included per-printer `slots` in `/api/mobile/bundle` and hardened standalone cloud sync (terminal-only baseline, 0g `amsDetailMapping` external fallback, slot aggregation, real cancelled duration, LAN fuzzy dedup, PC cloud nudge); fixed `tray_now` decoding (AMS HT/External/unloaded 255), negative temp ID remapping (`-?\d+`) & `mobShopBought` temp IDs, `calcQuoteMobile` zero rates, `assignSlotMobile` deduplication & `printer_id`, 50 g sample spool weighing, `renderSpoolsInventory` 30-second dryer tick, `persist(true)` before MQTT start, and direct Bambu MQTT `live.mode` priority.

## [8.3.22] - 2026-12-01

### Fixed
- Bambu Cloud multi-material / multi-color AMS slot mapping (PC & Android): fixed `map_cloud_ams_detail()` in `backend/bambu_cloud.py` and `parseCloudAmsCoords()` / `resolveCloudAmsSlot()` in Android so real Bambu Cloud `amsDetailMapping` payloads (which carry the global tray index in `ams`: `0=A1, 1=A2, 2=A3, 3=A4, 4=B1, 128=AMS HT, 255=External` while leaving `amsId: 0, slotId: 0` as zero-defaults) no longer collapse all filaments (e.g. PLA body + PETG support interface) into AMS A1; preferred `targetFilamentType` over `filamentType` and preserved unassigned cloud slots in Android `slot_breakdown`.
- Multi-material slicer settings & purge waste preservation: preserved `purge_grams` (flush + prime tower waste) from `.3mf` G-code analysis at print start in `printer_hub._after_gcode_analysis()` so prints finalized later by Bambu Cloud keep their waste grams; skipped the legacy single-material display filter in PC `slicerSettingsRows()` and Android `mobSlicerRows()` whenever `prime_tower` is enabled so multi-material prints never hide their secondary filament or nozzle temperature.

## [8.3.21] - 2026-12-01

### Fixed
- Slicer settings accuracy (backend, PC & Android): filtered `filament_profiles` and `nozzle_temps` in `gcode_analysis.settings_summary()` to tools that actually extruded (`>0.1 mm`) and deduplicated values so unused Bambu Studio slots (e.g. a configured PETG 245°C preset on a PLA-only print) no longer pollute print details; added display-layer filtering against `slot_breakdown` and `@BBL ...` suffix stripping so existing saved prints also render cleanly.
- Print detail metadata & English localization: switched Bambu Cloud auto-generated task notes in `bambu_cloud.py` to neutral `MakerWorld:` / `Source:` / `Plate:` labels, hid stale MakerWorld profile notes in Android Print Details whenever authoritative `.3mf` slicer settings are present (eliminating conflicting wall/infill counts and Polish label leaks in EN mode), and localized fallback cloud notes when `.3mf` settings are absent.
- Mobile layout & object weight transparency: removed `white-space:nowrap` overflow in Android `mobSlicerRows()` and constrained card wrapping so long filament/profile names never extend past the card border; appended a `Supports / brim / waste • +X.X g` chip next to per-object weights on both PC and Android whenever total filament exceeds the sum of object weights by at least `0.5 g`.
- Android network badge over VPN: added explicit `VPN Standalone` and `Offline` branches in `updateNetworkBadge()` so phones on 4G/5G with an active VPN no longer display `Wi-Fi Standalone`.

## [8.3.20] - 2026-12-01

### Added
- Android direct Bambu Cloud login (no PC required): added email/password sign-in, 6-digit email verification code flow, region selector (Global/China), connection status badge, and direct `Sync Cloud Now` / `Log out` actions inside Android Settings so prints and filament usage sync over 4G/5G even when the PC is powered off.

### Fixed
- Standalone Android Bambu Cloud print sync: seeded `baseline_task_id` from existing synced prints (and timestamp fallback for LAN-only history) so a print finished while the PC is off is never swallowed on first cloud sync; coerced numeric/string Bambu Cloud task `status` codes; triggered automatic Bambu Cloud sync on app resume (`visibilitychange`), on opening History/Stats/Spools tabs, every 45 seconds in the foreground, and at `+8s` / `+25s` after direct MQTT `FINISH` or `FAILED` transitions; surfaced clear HTTP 401/403 session-expiry notices; moved cloud filament inventory import to non-blocking execution after task processing with negative temp IDs.
- Zero double-deduction across PC <-> Android offline handoff: preserved standalone mobile cloud prints across PC reconnect until PC finishes importing them into SQLite (and automatically nudged `POST /api/cloud/sync` + re-fetched the bundle); ran `sync_cloud_tasks()` on PC before applying incoming mobile `weigh` / `spool_update` / `print_quick_deduct` ops in `/api/mobile/sync-ops`; set `spools.updated_at` and `last_used_at` in `bambu_cloud.py` to the real cloud print completion timestamp (`dt_end_iso`) instead of PC boot time so weighings recorded after an offline print are applied cleanly while stale pre-print weighings are rejected.

## [8.3.19] - 2026-12-01

### Added
- Bambu Studio / OrcaSlicer Cheat Sheets (PC & Android offline): practical bilingual (EN/PL) reference built into PC's Bambu Studio tab and Android's More -> Studio Guides view, covering 7 topics (Layers & Line Widths, AMS Purge Volume & Flush Multipliers, What to Enable & When, Materials & Temps/Drying, Tolerances & Hardware Fits, Quick Troubleshooting, and Keyboard Shortcuts) with category filters and instant search.

### Fixed
- Security, downloads & zip-bomb protection: tightened SSRF IP validation using `is_global` (blocking CGNAT/Tailscale `100.64.0.0/10`, link-local, and multicast) with fail-closed DNS checks; validated upstream MakerWorld, Thangs, and GitHub identifiers against path traversal; enforced streamed 150 MB download/upload caps (HTTP 413 on `/api/library/upload`) and streamed zip-member byte caps in `threemf.py`, `gcode_analysis.py`, and `mesh_engine.py`; stopped permanently caching transient NASA 3D search errors and isolated failures in `inspiration_hub.py` `asyncio.gather`.
- Multi-plate `.3mf` & G-code analysis: extracted the active `plate_N` index from `sess.gcode_file` (and auto-selected single-gcode plates in `parse_3mf_file`) so multi-plate projects no longer sum all plates' grams and print time; parsed combined `M73 L.. R..` lines and interpolated sparse layers in `minutes_until_layer()`; filtered invalid `identify_id <= 0` objects; added `M625` / `EXCLUDE_OBJECT_START` object tracking; tracked retraction debt so deretractions are not double-counted as extruded filament.
- Print queue, orders, quotes & slicer exports: returned the created `id` from `POST /api/queue` for Android temp-ID remapping; aligned paid order status to `"rozliczone"` across `GET`/`POST`/`PATCH /api/orders`; fixed locale prefix checks (`pl-PL`), friend-mode margin forwarding, and VAT breakdown rows in `/quote/sheet` and `qr_nfc_pricing.py`; aligned `hide_printed` normalization regex; prevented Windows Downloads watcher from skipping files 5+ and guarded `stat()` against `OSError`; hardened `bambu_studio.py` (`utf-8-sig`, malformed `conf` guards) and `slicer_bridge.py` (cross-platform config dir, OrcaSlicer `user/<uid>/filament` + `user_id`, composite `-CF` material preservation, 110-char filename cap, active `printer_spec` forwarding, and accurate `ok` result).
- Android offline spools, drying, stats & NFC: switched offline `spool_create` to negative temp IDs (`_nextMobTempId`) that fold edits/deletes locally without colliding with PC spools and block permanent NFC tag writes until synced; expanded `#se-mat` with engineering/composite materials and dynamic preservation of custom materials; fixed offline drying snooze expiration, cancel state reset, and added a 30-second active dryer countdown tick; hardened `mobParseTs` timezone parsing, color HEX sanitization in stats, 14-day chart date anchoring, `okRate` exclusion of active prints, async PC fallback on NFC spool scan, `core_weight ?? 250` tare handling, QR pairing URL scheme validation, and `RTD_TEXT` NDEF fallback in `MainActivity.java`.

## [8.3.18] - 2026-12-01

### Fixed
- Filament accounting & LAN/Cloud race conditions: marked active prints `finalizing` before FTPS download so Bambu Cloud sync defers instead of double-deducting or overwriting LAN Skip Object / AMS backup splits; seeded `sess.tray_log` on print start so AMS backup switch splits grams across primary and backup spools; processed `s_obj` after session creation and cleared persisted skipped objects only after DB commit; kept `grams_deducted = 0` for failed 0 g / unmapped prints; rejected `quick-deduct` on active prints with HTTP 409; preserved `grams_deducted`, `cloud_task_id`, `slot_breakdown_json`, and deleted cloud tombstones during JSON backup restore.
- Android PC-proxy & standalone reliability: fixed Smart Plug (`/api/smart-plug/power`), Pause/Resume (`/api/printer/action`), and AI Guard settings (`PATCH /api/settings`) endpoints; stopped treating HTTP 4xx responses as PC offline backoff; added baseline initialization guard and single-flight concurrency lock in `syncBambuCloudNow` (plus multi-printer `deviceId` matching, `deleted_cloud_task_ids` filtering, and external `amsId=255` fallback); cleared stale `active_print_filament` on new MQTT jobs; flushed `pending_ops` before printer switch and reconnect bundle pulls; preserved `preferred_slicer`, shopping `bought` flag, order `id`/`status`, and `is_refill` matching; fixed QR camera stream leak and HTTP spool QR await; hardened `PrintProgressService.java` (`lockBarSuppressed` FGS guard, MQTT backoff, `PAUSE` wake, `FAILED` cooldown clear) and Android 12+ widget Refresh (`PendingIntent.getForegroundService`, AMS slot alignment, telemetry timestamp).
- Updater reliability (PC & Android): ignored stale `build_info.json` from mismatched versions, added SHA comparison and 30-minute CI publish grace window, fixed `extractAlphaSha` Markdown parsing, re-enabled Android download button on cancelled install permission, prevented PC updater progress bar from stopping at 600 ms, hid banner on check error/skipped checks, fixed Stable rollback Alpha badge, and matched build channel/SHA in `desktop_app.py`.
- Backend stability, Smart Plug safety & drivers: moved SQLite WAL pragma to `init_db()` with connection leak guard and `busy_timeout` first; awaited cancelled lifespan tasks and `ffmpeg` cleanup; guarded `_connection_supervisor` and MQTT thread callbacks; required valid `nozzle_temp > 5°C` before Smart Plug Auto-Off and disarmed only after power-off succeeds; made `shopping-list/to-stock` atomic; serialized `/api/mobile/sync-ops`; prevented `/pair` query redirect of local tokens; preferred active AMS slot in live status bar; fixed OctoPrint `finishing` detection, multi-tool filament sum, and reverse-proxy subpath URLs.
- PC frontend, Desktop & Stream Deck: normalized 3/6/8-char RGBA hex in the spool editor, fixed tokenized visual catalog search and modal resets, synced `state.dashboard.printer` over WebSocket with reconnect reload, preserved archived spools in usage correction, added LAN HTTP clipboard fallback, multiplied quote `print_seconds` by quantity, clamped maintenance wear bars, fixed 64-bit `FindWindowW` and live cooling tray icon in `desktop_app.py`, and fixed Stream Deck Safe Pause hold ring, `dialDown`/`dialPress` debounce, default port `Host` header, and host disconnect cleanup.

## [8.3.17] - 2026-12-01

### Added
- Visual color pickers (PC & Android): replaced plain text dropdowns in the shopping list catalog and spool editor with scrollable visual color swatch grids, contrast rings for dark/light colors, live selected-color preview bars (`name + #HEX`), color search filtering, and `PLA Basic` / `PLA Matte` / `PETG` prioritized first.
- Android standalone mode (PC off): direct Bambu MQTT Chamber LED toggle and Pause/Resume controls (plus direct Moonraker LAN Pause/Resume), direct Wi-Fi HTTP Smart Plug control and cooldown Auto-Off for Shelly (Gen1/Gen2) and Tasmota, offline `Bought -> Add to inventory` conversion synced via idempotent `spool_create`, and a bundled 59-color catalog embedded in `seed_bundle.json`.
- Skip Object live tracking: persisted `skipped_objects` across PC restarts in SQLite, adjusted live `estimated_total_g` / `spool_after_g` / `to_use_g` forecasts during active prints without double-scaling `used_so_far_g`, and added a live skipped-object indicator on PC Dashboard and Android Live (including direct MQTT `s_obj` when PC is off).

### Fixed
- PC <-> Android shopping list sync: cleared the 20-second PC refresh throttle on WebSocket `refresh` events so changes from Android appear immediately on PC; flushed queued offline ops before pulling in `mobShopRefresh`, protected pending offline shopping items and settings in `mergeBundleIntoStore`, coalesced duplicate offline `shop_patch` and `settings_patch` ops, added a manual Sync button on both PC and Android, and added app-resume + periodic LAN/Tailscale sync.
- Android offline sync & cloud accounting: prevented offline print queue and client order items from resurrecting after deletion, synced real server IDs immediately when online, advanced `baseline_task_id` for cancelled cloud tasks, computed standalone cloud print `cost_pln` from per-spool breakdown prices, and nudged PC `/api/cloud/sync` when connected.
- Backend, Android Java, Desktop & Stream Deck: restored `shopping_list` in JSON backup imports, used per-event-loop `_backup_locks` in `backup_sync`, applied `pace_factor()` in `/api/printer/layer-eta`, honored configured `low_spool_threshold_g` in `burn_rate`, fixed Polish no-printer text in AI Guard, fixed MQTT 4-byte `readVarLen` off-by-one in `MqttHelper.java`, staged in-app APK downloads atomically via `.tmp` with cleanup, cached Windows tray icon rendering in `desktop_app.py`, and guarded Stream Deck pause/resume + stale `IDLE` job names.

## [8.3.16] - 2026-12-01

### Added
- Android: dedicated `AI / Cam` tab (`#p-ai`) with live camera snapshot viewer (via PC proxy or direct LAN camera), manual refresh, 5-second auto-refresh toggle, chamber LED toggle, Bambu Handy shortcut, AI Spaghetti Guard controls (inspect, enable/disable, auto-pause, recent inspections), Smart Plug auto-off, and AI label scanner shortcut.

### Fixed
- Android updater: stopped showing a false "Update available" banner after updating by comparing strictly against the phone's installed version, build SHA, and release channel instead of inheriting the PC update flag.
- Android notifications & networking: kept lock-screen Dismiss active until the next print, removed fake `Ready • 0.0°C` boot notifications, fixed an infinite loop on premature EOF in chunked HTTPS reads (`MqttHelper.java`), deferred MQTT socket publication until after `CONNECT`/`CONNACK`, and matched both `"china"` and `"cn"` cloud regions.
- Android telemetry & offline sync: prevented multi-vendor LAN polling from overwriting live Bambu MQTT telemetry, normalized material names in the AI label scanner, reset the QR photo input after selection, and preserved pending offline operations in `pullBundleFromPc`.
- Security & backups: required localhost or paired Bearer auth on `/api/backup/download`, redacted secrets in `/api/backup/export-json` for unauthenticated LAN clients, added temp-file cleanup after download, fixed JSON restore crashes with multiple non-Bambu printers, and preserved refill/UUID/calibration fields during JSON restore.
- Accounting, drivers & integrations: updated active session metrics before marking prints finalized, enabled `ams_mapping` for single-color and late-finalized prints, fixed Clear Plate on REST drivers, cleared stale `job_settings` on finish/printer switch, validated `mounted_spool_id` on printer creation, fixed token boundaries in `filament_math`, summed multi-extruder weights in PrusaLink, preserved Gemini `anomaly_score`, and fixed Stream Deck AI Guard status reporting on errors.

## [8.3.15] - 2026-12-01

### Changed
- PC top bar: moved secondary tools (Quote, Pair Phone, Mini HUD, TTS Voice) into a single Tools menu while keeping printer selection, status, sync, language, and notifications directly accessible.
- Spools layout (PC & Android): split Spool Inventory and Shopping List into separate sub-tabs with an item counter badge; moved secondary PC toolbar utilities into Tools and secondary spool card actions into an overflow menu while keeping Weigh and Edit directly visible.
- Navigation & layout: collapsed multiple PC drying alerts into an expandable summary bar, made Discover search filters collapsible, added category filters to Settings, compacted the Android header and FAB, and switched Android Statistics KPI cards to a 2-column grid.

### Fixed
- Android offline shopping list: editing or deleting items added offline now updates or cancels the queued operation so deleted items do not reappear after reconnecting to the PC.
- Android direct LAN polling: added `display_status.progress` fallback and duration-based ETA for Moonraker, and `live.job` parsing with idle ETA reset for PrusaLink.
- Translations & UI: added 5 missing English keys on Android, fixed PL-to-EN language switching on the PC shopping list card, and prevented an empty card flash before catalog load.
- Windows desktop shutdown: joined the embedded uvicorn thread in `quit_app()` so FastAPI lifespan cleanly closes MQTT and checkpoints SQLite WAL before exit.

## [8.3.14] - 2026-12-01

### Added
- Pace-corrected color-change times and ETA based on measured print speed vs. slicer estimate across PC, Android, and lock-screen notifications.
- Offline statistics tab in Android (`History -> Statistics`) with 7/30/90/365-day and all-time views, success rate, material/energy costs, purge waste, top colors/materials, streaks, and stock runway.
- Filament shopping list on PC and Android with low-spool suggestions, catalog picker, refill vs. full-spool toggle, quantities, store links, text export/share, and one-step conversion to inventory spools.
- Bambu Lab PETG Basic catalog (12 colors) added automatically for new and existing installs.
- Refill flag per spool on PC and Android.
- Delta-based filament usage correction in print history with Bambu Cloud weight sync.
- Quick net-weight editing without a scale on PC and Android.

### Removed
- Duplicated HMS printer error code reference (covered directly by Bambu Handy).

## [8.3.13] - 2026-11-30

### Changed
- Decoupled Bambu Studio slicer preset export from Bambu Cloud weight synchronization so disabling studio export no longer pauses cloud weight updates.
- Updated printer wiki help links to match the configured printer family (A1 mini, A1, P1, H2, X1).

## [8.3.12] - 2026-11-30

### Added
- Color-change timeline on PC and Android with next-swap countdown, target slot, spool name, progress bar, and full swap list.
- Slicer settings display (profile, layer height, walls, infill, supports, brim, prime tower, plate, nozzle, temperatures, filament profiles, waste breakdown, per-object weights) on PC and Android.
- Expanded printer telemetry: installed nozzle size/type with mismatch warning, file download progress, speed percentage, SD card warning, timelapse/AI camera status, firmware update indicator, MakerWorld link, and per-tray pressure advance (`K`).
- Permanent Android signing key and in-app APK updater with signature verification.
- Persistent model search bar at the top of the Android Models tab.

## [8.3.11] - 2026-11-30

### Added
- G-code-based filament accounting: per-layer deduction for cancelled/failed prints and skipped objects, AMS backup-spool splitting, mid-print spool swap splitting, purge/prime-tower waste tracking, and filament-code matching (`Matte` vs. `Basic`).
- Color-change timeline and "When does layer N start?" calculator on the Dashboard.
- Android Background Watch service for live progress and finish notifications when the app is closed, with automatic restart after reboot or update.
- Last drying date shown on AMS slot pills and spool cards.

## [8.3.10] - 2026-11-30

### Added
- Next color-change countdown derived from G-code remaining-time markers on PC and Android.

### Fixed
- Prevented restarting SpoolPilot during heating/preparation from inheriting 100% progress from the previous job.

## [8.3.9] - 2026-11-30

### Added
- CI workflow check that builds the Android APK on every pull request.

### Fixed
- Multi-color AMS tray mapping now uses printer-reported tray assignments (with material and color fallback) so swapped slots deduct from the correct spool.
- Android printing and bed-cooling notifications now auto-clear when the printer powers off or disconnects.

## [8.3.8] - 2026-11-30

### Fixed
- Windows in-app updater now terminates only SpoolPilot (not its own installer process) and relaunches the app after silent installation.

## [8.3.7] - 2026-11-30

### Fixed
- Prevented double-opening of MakerWorld `.3mf` files in Bambu Studio and kept model search at the top of the Models tab.
- Stopped deleted prints from re-importing from cloud, blocked deleting an active printer or running print, fixed false 100% completions on early cancel, and added cleanup for orphaned print/AI Guard images.
- Fixed phantom failed prints on PrusaLink, pause/resume continuity on OctoPrint, and startup state detection on Moonraker.
- Restricted Windows startup port-8090 cleanup to existing SpoolPilot/BambuSpool processes only.

## [8.3.6] - 2026-11-29

### Added
- Spools search (`/`), quick filters (Low, In AMS, Needs drying, Archived), sorting, archive undo, spool cloning ("Same again"), remaining-filament warning, and print progress in the browser tab title.
- Proportional day/night electricity tariff calculation.

### Fixed
- Tuya DPS 19 power readings on newer smart plugs.
- Serialized backups and blocked restore during active prints, switched statistics to local timezone, added CSV formula-injection escaping, enabled TLS certificate verification for Bambu Cloud on Android, and added bounds checks to AI label scanner output.

## [8.3.5] - 2026-11-29

### Fixed
- Security: restricted auto-updater to this repository's releases with SHA-256 verification, tightened CORS origins, and kept pairing secrets local-only.
- Filament accounting: deducted prints finished while offline, stopped guessing unassigned AMS slots, prevented LAN+Cloud double deductions, fixed reprint accounting, and added quick-deduct buttons (25/50/75/100%/custom) in History.

## [8.3.0 - 8.3.4] - 2026-11-28 to 2026-11-29

### Added
- Dryer countdown timer, per-spool calibration profiles, waste analytics, and Stable/Alpha update channel switcher (`8.3.0`).
- AMS humidity sparkline, live spool before/now/after bar, and estimated print end time across PC, Mini-HUD, and Android (`8.3.1` - `8.3.4`).
- Automated regression test suite and browser QA audit script.

### Fixed
- Stability, API validation, and multi-platform fixes across backend, frontend, and Android.

## [8.2.0] - 2026-11-28

### Added
- Async networking, debounced state persistence, lazy tab rendering, 25-item pagination, 5-icon bottom navigation, and floating camera button on Android.
- Multi-source spool synchronization, GitHub auto-updater, AI spool label scanner (Gemini), `.3mf` pre-flight check, Spoolman importer, and 4 Android home-screen widgets.

## [8.1.0 - 8.1.1] - 2026-11-28

### Added
- Multi-vendor printer support (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint) with LAN auto-discovery and 43+ printer presets.
- Elgato Stream Deck SDK v2 plugin (`com.spoolpilot.sdPlugin`) with 6 live actions.
- QR code phone pairing, unified port `8090`, and `.db`/`.zip`/`.json` backup import/export.
