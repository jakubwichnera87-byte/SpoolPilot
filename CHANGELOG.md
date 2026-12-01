# Changelog (English)

> 🇵🇱 **[Polska wersja historii zmian (CHANGELOG_PL.md)](CHANGELOG_PL.md)** | 🏠 **[README (EN)](README.md)** | 🇵🇱 **[README (PL)](README_PL.md)**

All notable changes to **SpoolPilot** (Stable channel) are documented in this file.

---

## [v8.3.16] — 2026-12-01

### 📱 Android — Dedicated AI & Camera Tab (`#p-ai`) & Updater Fix
- **Real `🛡️ AI / Cam` tab:** Live printer camera snapshot viewer (PC `/api/camera/snapshot` or direct LAN webcam), **🔄 Refresh**, **🔁 Live 5s** auto-refresh, **💡 Chamber LED**, **📱 Bambu Handy** shortcut, inline **AI Spaghetti Guard** controls (Inspect, Guard ON/OFF, Auto-Pause ON/OFF, Recent AI Inspections log), **Smart Plug Auto-Off**, and 1-tap **AI Spool Label Scanner**.
- **Fixed false "Update available" after updating:** Evaluates updates strictly against the phone's own installed `MOB_APP_VERSION` / `MOB_BUILD_SHA` / `MOB_BUILD_CHANNEL` (never inheriting PC's `update_available`) and hides the banner cleanly when up to date.
- **Native Java & WebView stability:** Fixed lock-screen **✖ Dismiss** re-appearing mid-print, fixed fake `"Ready • 0.0°C"` boot notification, eliminated chunked HTTPS EOF 100% CPU loop in `MqttHelper.java`, fixed MQTT handshake socket race + `volatile` fields, unified `"china"`/`"cn"` region checks, stopped `pollDirectMultiVendorLan` from overwriting live Bambu MQTT telemetry, normalized AI label scanner materials, and protected offline pending ops in `pullBundleFromPc`.

### 🔒 Security, Filament Accounting, Drivers & Stream Deck
- **LAN backup hardening & temp cleanup:** Required localhost/pair auth on `/api/backup/download`, redacted secrets on `/api/backup/export-json` for unauthenticated LAN clients, and added `BackgroundTask` temp file cleanup.
- **Accounting & drivers:** Fixed `_update_active_session_metrics()` order before `sess.finalized = True`, enabled `ams_mapping` for single-colour and late-finalized prints, fixed **Clear Plate** on REST drivers, cleared stale `job_settings` on finish/switch, validated `mounted_spool_id` in `POST /api/printers`, fixed `filament_math` token boundaries, and added PrusaLink multi-extruder summing.
- **Backup restore, AI Guard & Stream Deck:** Fixed JSON backup restore crash with 2+ non-Bambu printers and preserved `is_refill`/UUID/calibration fields; preserved Gemini `anomaly_score` for warping/detachment; fixed Stream Deck AI Guard showing green `showOk` on inspection failure.

---

## [v8.3.15] — 2026-12-01

### ✨ Cleaner PC & Android UI (zero features removed)
- **PC single-row top bar:** Moved secondary tools (*Quote*, *Pair Phone*, *Mini HUD*, *TTS Voice*) into a compact **Tools ▾** menu while keeping printer selector, live status, sync, language, and notifications directly accessible.
- **Spools split into 2 sub-tabs (PC & Android):** Separated **Spool Inventory** and **Shopping List** (with a live item counter badge). On PC, secondary utilities (*Pre-Flight `.3mf`*, *Spoolman Import*, *CSV Export*, *QR Labels*) moved into **Tools ▾** and card actions (*QR/NFC*, *To shopping list*, *Same again*, *Logs*, *Archive*) moved into `⋯` while keeping **Weigh** and **Edit** directly visible. On Android, spool cards now appear immediately on the first screen.
- **Foldable alerts, filters & Settings categories:** Multiple PC drying alerts collapse into one expandable bar; Discover search engines/filters fold neatly; Settings gains a sticky category filter bar (**All**, **Printers & Cloud**, **Backups & Updates**, **Slicers & Phone**, **AI & Smart Plug**, **Alerts & RPG**).
- **Android polish:** Compact ~52 px header, smaller `46×46` FAB with bottom scroll clearance, 2-column Statistics KPIs (no more `…` truncation), and foldable taste profile in Discover.

### 🛠️ Fixes
- **Android offline shopping list sync:** Editing quantity / refill or deleting items added offline now updates or removes the queued operation cleanly instead of resurrecting deleted items upon PC reconnect.
- **Direct LAN multi-vendor polling on Android:** Moonraker falls back to `display_status.progress` and computes ETA from `print_stats.print_duration`; PrusaLink reads `live.job` and resets ETA when idle.
- **Language parity & UI polish:** Added 5 missing English keys on Android (`ph_top_search`, `sub_stats`, `btn_to_shop`, `lbl_bg_watch`, `lbl_bg_watch_hint`), fixed PC PL→EN switching on the shopping list card, and eliminated the empty amber card flash before catalog load.
- **Windows desktop shutdown:** Cleanly joins the embedded uvicorn server thread during `quit_app()` so FastAPI `lifespan` flushes SQLite WAL and stops MQTT before exiting.

---

## [v8.3.14] — 2026-12-01

### ✨ Added
- **Pace-corrected colour-change times:** Measures actual print speed vs. slicer estimate (excluding pauses and prep) and adjusts all remaining colour-change times and ETA (`±N% pace`) across PC, Android, and lock-screen notifications (including over LTE).
- **Offline phone statistics (`History → 📊 Statistics`):** 7 / 30 / 90 / 365 day and all-time summaries with trends, print success rate, filament & energy costs, waste analytics, top colours/materials, printing streaks, records, and remaining stock weeks.
- **Filament shopping list (PC & Android):** Add from any spool, **💡 Running low** suggestions, or the 638-colour catalog; toggle **With spool / ♻️ Refill**, adjust quantities, open store links, share/copy as text, and mark **✅ Bought** to add full spools to inventory (with offline Android support).
- **Bambu Lab PETG Basic catalog:** Added 12 PETG Basic colours automatically for existing and new installs.
- **Refill flag per spool:** Mark any spool as **♻️ Refill** or with its own spool on PC and Android.
- **✏️ Correct usage in History:** Delta-based per-spool correction for any finished print without double counting, syncing updated weights back to Bambu Cloud.
- **Quick net-weight edit:** Enter remaining grams directly on PC (AMS slot / spool card) and Android without needing a scale.

### 🧹 Removed
- Removed duplicated HMS printer error codes (Bambu Handy already displays full step-by-step HMS guides).

---

## [v8.3.13] — 2026-11-30

- **Decoupled slicer preset export from cloud weight sync:** Turning off *"Auto-Sync spools to Bambu Studio"* no longer stops live spool weights from syncing to Bambu Cloud Filament Manager.
- **Model-aware HMS wiki links:** Printer wiki links now target your actual printer family (A1 mini, A1, P1, H2, X1).

---

## [v8.3.12] — 2026-11-30

- **Readable colour-change timeline (PC & Android):** Explicit next-change banner (clock time, countdown, target slot, spool name), colour-coded progress bar with "now" marker, and expandable list of all remaining swaps.
- **Full slicer settings everywhere:** Profile, layer height, walls, infill, supports, brim, prime tower, bed plate, nozzle, temperatures, filament profiles, waste breakdown, and per-object grams on both PC and Android.
- **Expanded printer telemetry:** Installed nozzle size/type with mismatch warning, file download %, speed %, missing SD card warning, timelapse, AI camera toggles, firmware update notification, MakerWorld model link, and per-tray pressure-advance (`K`).
- **Android permanent signing key & in-app APK updater:** Downloads, verifies signature, and installs updates inside the app while keeping all user data.
- **Always-visible model search on Android** at the top of the Models tab.

---

## [v8.3.11] — 2026-11-30

- **G-code-accurate filament accounting:** Per-layer deduction for cancelled/failed prints and skipped objects, AMS backup-spool splitting, mid-print spool reassignment splitting, purge/prime-tower waste tracking, and filament-code matching (`Matte` vs `Basic`).
- **Full print colour-change timeline + "When does layer N start?"** calculator on Dashboard.
- **Android Background Watch:** Keeps live progress bar and finish notifications running even when the app is closed, and auto-restarts after phone reboot or app update.
- **Last drying date** displayed on AMS slot pills and spool cards.

---

## [v8.3.10] — 2026-11-30

- **Next colour-change countdown** from sliced G-code remaining-time markers on PC and Android.
- **Cancelled-print accounting fix:** Restarting SpoolPilot during heating/prep no longer inherits the previous job's 100% progress.

---

## [v8.3.9] — 2026-11-30

- **Multi-colour AMS tray mapping fix:** Uses printer-reported mapping (with material + colour fallback) so swapped AMS slots are charged to the right spool.
- **Android notification auto-timeout:** Bed-cooling and printing notifications clear gracefully if the printer powers off or drops off Wi-Fi.
- **CI Android APK build gate** added on every pull request.

---

## [v8.3.8] — 2026-11-30

- **Windows in-app updater fix:** Installer now closes only SpoolPilot (not its own child installer process) and automatically relaunches SpoolPilot after a silent update.

---

## [v8.3.7] — 2026-11-30

- **Bambu Studio & MakerWorld fixes:** Eliminated double-opening of MakerWorld `.3mf` files and moved model search back to the top of the Models tab.
- **Accounting & lifecycle hardening:** Prevented deleted prints from re-importing via cloud, blocked deleting an active printer or running print, fixed early-cancel 100% false completions, and cleaned up orphaned print/AI Guard image files.
- **Multi-vendor driver fixes:** Prevented phantom failed prints on PrusaLink, preserved pause/resume continuity on OctoPrint, and fixed Moonraker startup state detection.
- **Windows startup safety:** Only replaces stale SpoolPilot/BambuSpool processes on port `8090`, never unrelated programs.

---

## [v8.3.6] — 2026-11-29

- **Spools search, quick filters, sorting & Archive Undo:** Instant search (`/`), filters (*Low*, *In AMS*, *Needs drying*, *Archived*), **"Same again"** 1-click spool cloning, **"Will this spool last?"** live warning, and print progress in browser tab title.
- **Fair day/night electricity tariff & Tuya DPS 19 power fix:** Proportional day/night billing and accurate watt readings on modern Tuya smart plugs.
- **Reliability & security fixes:** Serialized backups (blocked during prints), local-timezone statistics, Excel CSV formula-injection protection, TLS certificate verification for Bambu Cloud on Android, and sane bounds for AI label scanner readings.

---

## [v8.3.5] — 2026-11-29

- **Security hardening:** Restricted auto-updater strictly to this repository's releases with SHA-256 verification, tightened CORS to local/LAN/Tailscale/WebView origins, and kept pairing secrets local-only.
- **Filament accounting audit fixes:** Deducts prints finished while SpoolPilot was offline, stops guessing unassigned AMS slots, prevents LAN+Cloud double deductions, counts reprints properly, and adds 25/50/75/100%/custom quick-deduct buttons in History.

---

## [v8.3.0 – v8.3.4] — 2026-11-28 – 2026-11-29

- **Dryer countdown timer, per-spool calibration, waste analytics & Stable/Alpha channel switcher** (`v8.3.0`).
- **AMS humidity sparkline, live spool before/now/after bar & print end time** across PC, Mini-HUD, and Android (`v8.3.1`–`v8.3.4`).
- **65+ stability, API validation, and multi-platform bug fixes** plus automated regression & browser QA suites.

---

## [v8.2.0] — 2026-11-28

- **120 Hz lag-free Android overhaul:** 100% async networking, debounced persistence, lazy tab rendering, 25-item pagination, 5-icon bottom nav, and floating camera FAB.
- **4-way zero-double-deduction spool sync**, **1-click GitHub Auto-Updater**, **AI Spool Label Scanner (Gemini 3 Flash)**, **Multi-Color `.3mf` Pre-Flight Check**, **Spoolman Importer**, and **4 Android home-screen widgets**.

---

## [v8.1.0 – v8.1.1] — 2026-11-28

- **Multi-vendor printer architecture** (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint) with **30-second LAN auto-discovery** and **43+ printer presets**.
- **Official Elgato Stream Deck SDK v2 plugin (`com.spoolpilot.sdPlugin`)** with 6 live SVG/Touch-Strip actions.
- **1-scan QR phone pairing**, unified port `8090`, and full `.db`/`.zip`/`.json` backup import/export.
