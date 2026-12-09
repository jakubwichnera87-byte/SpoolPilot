# SpoolPilot v8.4.8 — Complete User Manual (EN)

> **Stable Release:** `v8.4.8` • **Windows PC (x64)** + **Android Companion (`versionCode 188`)** + **Elgato Stream Deck SDK v2**
>
> 100% code-verified documentation — covering every single feature, tab, power topology, MQTT mode, and **all 131 settings** with 100% 1:1 parity between the English ([DOCUMENTATION_EN.md](DOCUMENTATION_EN.md)) and Polish ([DOKUMENTACJA_PL.md](DOKUMENTACJA_PL.md)) editions.
>
> **Offline PDF Editions (bundled directly inside the PC app):**
> - English PDF: [SpoolPilot_Manual_PC_Windows_EN.pdf](SpoolPilot_Manual_PC_Windows_EN.pdf) (`/docs/manual.pdf?lang=en` or `/docs/manual_en.pdf`)
> - Polish PDF: [SpoolPilot_Instrukcja_PC_Windows.pdf](SpoolPilot_Instrukcja_PC_Windows.pdf) (`/docs/manual.pdf?lang=pl` or `/docs/manual_pl.pdf`)

---

## Key Release v8.4.8 Numbers

| Component | Verified Count in v8.4.8 |
| --- | --- |
| **Printer Presets (Multi-Vendor)** | **45** (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint) |
| **G-code Studio — Nozzle Profiles** | **124** (`0.2 mm`: 30, `0.4 mm`: 31, `0.6 mm`: 33, `0.8 mm`: 30; **119** non-vase with full-speed Anti-Knock) |
| **G-code Studio — Filament Profiles** | **27** (all with Spiral Lift / Slope Lift Z-Hop, 0% slowdown) |
| **G-code Studio — Presets & Tools** | **98** presets, **5** Wizard templates, **12** M1006 melodies + RTTTL, **10** X-Ray rules, **4** service macros, **25** cheat-sheet commands |
| **Knowledge Base** | **53** bilingual 3D guides + **12** Print Doctor defects |
| **Settings (PC ↔ Android)** | **131** user-editable keys in `PATCH /api/settings` (100% PC ↔ Android parity) |
| **Widgets & Integrations** | **4** native Android widgets + **6** Elgato Stream Deck SDK v2 keys + **7** Smart Plug types |

---

## Table of Contents

1. [Installation, Local-First Architecture & First Launch](#1-installation-local-first-architecture--first-launch)
2. [QR Pairing PC ↔ Android, Network Modes & All 4 Power Topologies](#2-qr-pairing-pc--android-network-modes--all-4-power-topologies)
3. [Bambu MQTT Modes: Cloud-Safe vs Full LAN Developer Mode](#3-bambu-mqtt-modes-cloud-safe-vs-full-lan-developer-mode)
4. [LIVE Screen, Clean vs Expert Mode, AI Spaghetti Guard & 4 Android Widgets](#4-live-screen-clean-vs-expert-mode-ai-spaghetti-guard--4-android-widgets)
5. [Spool Inventory, Archive, Shopping List, Drying & Scanners (NFC / QR / EAN / AI)](#5-spool-inventory-archive-shopping-list-drying--scanners-nfc--qr--ean--ai)
6. [Precision Filament Accounting Engine v2, Weighing & 4 Hard Safeguards](#6-precision-filament-accounting-engine-v2-weighing--4-hard-safeguards)
7. [Complete AMS Toolkit & Running Spool Ends Down to Zero](#7-complete-ams-toolkit--running-spool-ends-down-to-zero)
8. [Hybrid PEI Bed Cooling (Zero M190 R Errors) & A1 / A1 mini](#8-hybrid-pei-bed-cooling-zero-m190-r-errors--a1--a1-mini)
9. [G-code Studio: 98 Presets, 124 Nozzle Profiles & 27 Filaments (Anti-Knock)](#9-g-code-studio-98-presets-124-nozzle-profiles--27-filaments-anti-knock)
10. [G-code Studio Power Tools (PC + Android Offline)](#10-g-code-studio-power-tools-pc--android-offline)
11. [53 3D Guides, Print Doctor (12 Defects), 3D Library & Slicer Bridge](#11-53-3d-guides-print-doctor-12-defects-3d-library--slicer-bridge)
12. [3D Search, Queue, Orders, Quoting, Statistics, PEI Maintenance & RPG](#12-3d-search-queue-orders-quoting-statistics-pei-maintenance--rpg)
13. [Smart Plugs, Notifications, Quiet Hours & Multi-Vendor Fleet](#13-smart-plugs-notifications-quiet-hours--multi-vendor-fleet)
14. [Elgato Stream Deck SDK v2 Plugin (6 Live Hardware Keys)](#14-elgato-stream-deck-sdk-v2-plugin-6-live-hardware-keys)
15. [Complete Reference of All 131 Settings, Backups & Auto-Updater](#15-complete-reference-of-all-131-settings-backups--auto-updater)
16. [FAQ, Troubleshooting & Keyboard Shortcuts](#16-faq-troubleshooting--keyboard-shortcuts)

---

## 1. Installation, Local-First Architecture & First Launch

SpoolPilot uses a **Local-First** architecture: its backend server (FastAPI + Python + SQLite) runs locally on your Windows PC on port `8090`, while the native desktop window (`desktop_app.py`), Android Companion app, and Stream Deck plugin communicate directly with it or with your printer over LAN — with zero subscription cloud servers.

### 1.1 Release v8.4.8 Installer Packages

| Package | Platform | Description & Installation |
| --- | --- | --- |
| `SpoolPilot_Setup_v8.4.8.exe` | Windows 10 / 11 (x64) | Complete Inno Setup installer with bundled backend, web UI, both PDF manuals (EN + PL), and Windows system tray integration. Upgrading overwrites only program binaries — **never touches your database**. |
| `SpoolPilot-v8.4.8.apk` | Android 8.0+ (`versionCode 188`) | Signed with a permanent release keystore (updates install cleanly in place without data loss). Includes foreground service, lock-screen status bar, 4 widgets, and full offline G-code Studio. |
| `SpoolPilot-StreamDeck-v8.4.8.streamDeckPlugin` | Elgato Stream Deck (Win/macOS) | SDK v2 plugin — double-click to install; provides 6 live keys talking directly to the PC server over LAN. |

### 1.2 Data Directory & SQLite Database Safety

- **Database & user files:** stored by default at `%LOCALAPPDATA%\SpoolPilotData\bambuspool.db` (overridable via the `SPOOLPILOT_DATA_DIR` environment variable for 100% isolated testing or portable installs).
- **Data subdirectories:** `library/` (3D Library & Downloads Watcher imports), `gcode_cache/` and `temp/` (FTPS `.gcode.3mf` cache), `downloads/` (generated Spool-Finisher files), `thumbnails/`, `photos/` (post-print photos & AI Guard snapshots), and `backups/` (SHA-256 verified `.zip` archives).
- **First Launch & Fleet Wizard (45 presets):** opening SpoolPilot on a fresh database launches the printer setup wizard (*Settings → Printers & Cloud → + Add Printer*) with **45 ready-made presets**: full Bambu Lab lineup (A1 mini, A1, P1P, P1S, X1C, X1E, dual-nozzle H2D), Klipper/Moonraker (Voron, Creality K1/K1C/K2, Elegoo, QIDI, Sovol), PrusaLink (MK4/MK4S, Core One, XL, Mini+), and OctoPrint.
- **Windows Autostart & System Tray:** under *Settings → Workshop*, enable `start_with_windows` (boots minimized to tray) and `close_to_tray` (clicking "X" minimizes to tray so background print monitoring never stops).

---

## 2. QR Pairing PC ↔ Android, Network Modes & All 4 Power Topologies

### 2.1 One-Second QR Pairing (PC ↔ Android)

1. On PC, click **Tools ▾ → 📱 Pair Phone** in the top bar (or *Settings → Slicers & Phone*). SpoolPilot generates a QR code containing your PC LAN URL (`http://192.168.x.x:8090`), optional Tailscale VPN address, and a secure pairing token (`pc_pair_token`) protecting sensitive endpoints (SQLite backups, API keys, settings writes).
2. On Android, open **☰ More → 📷 Pair PC QR** (or the QR scanner icon) and scan the PC screen (gallery photo import and manual IP/URL entry are also supported).
3. Your phone immediately downloads the full sync bundle (`GET /api/mobile/bundle`): printer fleet, spools, AMS slots, print history, customer orders, print queue, maintenance tasks, and all 131 settings.

### 2.2 Four Android Network Modes

| Network Mode | When Active | Available Capabilities |
| --- | --- | --- |
| **Wi-Fi LAN (PC)** | Phone & PC on the same home Wi-Fi network | Fastest 2-way sync with PC server, live camera, AI Guard, Spool-Finisher Auto-Import, SQLite backups, and printer control. |
| **Tailscale VPN** | Away from home (LTE/5G/remote Wi-Fi) with Tailscale active on PC & phone | Full remote access to your PC server at `100.x.y.z:8090` (identical features to home LAN). |
| **4G/5G Bambu Cloud** | Away from home without VPN, or while PC is powered OFF | Direct live telemetry and history sync via Bambu Cloud API + local spool inventory, drying timers, quoting, and notifications. |
| **Standalone / Offline** | No internet or intentionally working without a PC | Direct LAN MQTT (phone ↔ printer directly on local Wi-Fi), full **Offline G-code Studio** (124 nozzle profiles, 27 filaments, M1006), quote calculator, spool inventory, and weighing. |

### 2.3 All 4 Power Topologies (PC ON/OFF × Android ON/OFF) & Cloud Catch-Up

| Power Topology | Behavior During a Print | Data Integrity & Zero Duplicates |
| --- | --- | --- |
| **PC ON + Android ON** | PC collects LAN MQTT, pulls `.gcode.3mf` via FTPS, calculates grams with Engine v2, snaps post-print photo, and runs AI Guard. Android stays live-synced with PC. | Atomic single filament deduction (`grams_deducted` guard); full 2-way sync. |
| **PC OFF + Android ON** | Android operates autonomously via Direct LAN MQTT or Bambu Cloud, updating all 4 widgets, lock-screen bar, drying timers, and local offline queue. | When PC powers back on, offline edits merge idempotently (`client_uuid` / `task_id`) — zero double-deduction. |
| **PC ON + Android OFF** | PC in Windows tray settles the finished print, archives empty spools, cuts Smart Plug (Night Auto-Off), pushes `ntfy.sh` / Discord alerts, and creates backups. | Next time Android opens, it pulls the clean, up-to-date state from `/api/mobile/bundle`. |
| **PC OFF + Android OFF** | Printer runs autonomously from SD card / Bambu Studio / Bambu Handy (and timed G-code bed cooling runs inside the printer itself!). | When PC or Android starts up later, **Cloud Catch-Up** detects missed jobs by `task_id`, logs them to history, deducts filament once, and adds runtime hours! |

---

## 3. Bambu MQTT Modes: Cloud-Safe vs Full LAN Developer Mode

Recent Bambu Lab firmware introduced **Bambu Authorization Control** — when a printer stays connected to Bambu Cloud (without *LAN Only + Developer Mode*), it rejects third-party MQTT write packets with `HMS 0500_0500_0001_0007` on the touchscreen. SpoolPilot handles this via firmware auto-detection and 3 explicit modes on the clickable MQTT pill in the LIVE header (PC and Android):

- **Auto (Recommended):** automatically detects Authorization Control firmware and responds to the very first `HMS 0500_0500_0001_0007` signal by switching cleanly to Cloud-Safe. When LAN Developer Mode is active, full MQTT write control is used automatically.
- **🛡️ Cloud-Safe (LED + Read):** mutes all blocked MQTT write packets (zero annoying screen popups!). **Chamber/toolhead LED (`ledctrl`)**, full live telemetry, camera, FTPS, gram accounting, Spool-Finisher 3MF, software Dryer Feed Bypass, and Smart Plugs all continue working 100% error-free!
- **🔓 Full LAN (Developer Mode):** full two-way MQTT control (Pause, Resume, Stop, speed 50–166%, live bed cooling fan, Virtual RFID writes, 1-click MQTT Auto-Refill, AI Guard auto-pause). Requires enabling *LAN Only Mode → Developer Mode* on the printer touchscreen.

### 3.1 Complete Matrix: What Works in Which Mode? (Also Built Into the App)

| SpoolPilot Feature | 🛡️ Cloud-Safe (Cloud / New FW) | 🔓 Full LAN (Developer Mode) | 📴 PC Off / Offline |
| --- | --- | --- | --- |
| **Live Telemetry, Temps, Layers, ETA, Color Timeline, Engine v2 Accounting** | ✅ 100% (LAN MQTT read + FTPS) | ✅ 100% (LAN MQTT + FTPS) | ✅ Android Direct LAN / Cloud Catch-Up |
| **💡 Chamber / Toolhead LED (`ledctrl`)** | ✅ 100% (zero screen errors!) | ✅ 100% | ✅ Android Direct LAN |
| **📷 Live Camera + AI Spaghetti Guard** | ✅ 100% (scanning + push/Toast alerts) | ✅ 100% (+ automatic print pause) | — (requires PC server or Bambu Handy) |
| **🌲 G-code Studio (98 presets, 124 nozzle profiles, 27 filaments, Towers, X-Ray, Melodies)** | ✅ 100% | ✅ 100% | ✅ 100% (including Android Offline!) |
| **❄️ Hybrid PEI Bed Cooling (G-code + LAN MQTT)** | ✅ Autonomous G-code timer + thermistor alert | ✅ G-code timer + live MQTT finish to exact °C | ✅ Autonomous G-code timer inside printer |
| **🥇 Spool-Finisher `.gcode.3mf` (Auto-Import + FTPS)** | ✅ 100% (send via Bambu Connect / Studio) | ✅ 100% | ✅ 100% (local file) |
| **🔥 Dryer Feed Bypass (External Dryer)** | ✅ 100% (software accounting, zero popups) | ✅ 100% (+ Virtual RFID profile write) | ✅ Local Android state sync |
| **⏸️ Pause / Stop / Speed / Manual Fan / Virtual RFID / 1-Click MQTT Auto-Refill** | 🔒 Blocked by FW (use 1-click Bambu Handy or Spool-Finisher `.3mf`) | ✅ 100% | — |
| **🔌 Smart Plugs, Backups, Notifications, Quoting, Stats, Maintenance** | ✅ 100% | ✅ 100% | ✅ 100% |

> **Key Advice for Bambu Lab A1 / A1 mini + AMS Lite Owners:** If you keep Bambu Handy cloud access on the latest firmware, pick **Auto** or **Cloud-Safe** — you keep 100% of Bambu Handy, full telemetry, FTPS `.gcode.3mf` fetching, precision gram accounting, LED control, **Spool-Finisher .3mf** (finish RFID spools on AMS Lite!), and autonomous G-code bed cooling, without a single HMS popup on your printer screen.

---

## 4. LIVE Screen, Clean vs Expert Mode, AI Spaghetti Guard & 4 Android Widgets

### 4.1 Modern 1-Glance LIVE Layout (PC Windows & Android)

- **Streamlined Printer Header:** active printer name + **1 primary status pill** (`Printing %` / `Cooling PEI` / `Ready` / `Offline`) + **1 clickable MQTT mode pill** (jumps straight to mode switcher & compatibility matrix). Model, build volume, driver, IP address, firmware version, and Wi-Fi signal sit cleanly in a single understated subtitle line below.
- **Calm IDLE View:** whenever the printer is idle (`IDLE` / `OFFLINE` at `0%`), the redundant `0%` progress bar and `0/0` layer counter collapse automatically for visual clarity. The moment a print starts, progress, layers, ETA, fan speeds, and active spool risk unfold smoothly.
- **Max 3 Everyday Actions + `⋯ More Actions`:** directly below temperatures (Nozzle, Secondary Nozzle on H2D, PEI Bed, Chamber with live `°C / °F` toggle) sit only core daily buttons (PC: *Bed Cooling*, *Camera*, *⋯ More*; Android: *Bambu Handy*, *Bed Cooling*, *⋯ More Actions*). Infrequent actions (LED, AMS Color Swap, Bed Alert, Night Auto-Off, Lock-Screen Bar) live neatly inside the expandable menu.
- **Active Spool & 3-State Runout Risk Margin:** during printing, SpoolPilot forecasts real consumption using Engine v2 and computes a dynamic *drift margin* (`clamp(grams_since_weigh × 2.5%, 5 g, 30 g)`), displaying: **Safe (Green)**, **Risk (Amber — reserve below margin)**, or **Insufficient Filament (Red)**.
- **AMS Color-Change Timeline & G-code Job Details:** displays exact minutes and clock time until the next filament swap plus complete slicer metadata (layer height, walls, infill, Flow Ratio, PA K, temps, and objects skipped via *Skip Object*).

### 4.2 Clean Mode (Everyday) vs Expert Mode (Synced PC ↔ Android)

The `ui_experience_mode` setting (`clean` / `expert`) sits at the top of Settings and as a 1-click pill in the bottom-left PC sidebar (`✨ Mode: Clean`) and inside Android's *☰ More* drawer. **Clean Mode** (default) hides non-everyday modules (RPG/Gamification, 6-engine 3D search, feature map) while preserving 100% of your core workshop. Switching to **Expert Mode** instantly restores every single power module with zero data loss.

### 4.3 AI Spaghetti Guard (Compact 1-Row Status)

On the PC dashboard, **AI Spaghetti Guard** collapses by default to a single clean status row (status badge, ON/OFF toggle, *Scan Frame* button). Clicking the header or receiving a warning/alert automatically expands the live frame preview, *Sobel Chaos / Blob* metrics (local CV v2 + optional Google Gemini Vision API), Auto-Pause safeguard (≥85%, Full LAN), and inspection log.

### 4.4 Lock-Screen Bar & 4 Native Android Home-Screen Widgets

- **Background Service (`SpoolPilotForegroundService`):** persistent silent notification displaying live %, layer, ETA, and temperatures — keeps updating even when the app is closed (including prints started from PC or Bambu Studio).
- **4 Native Android Widgets:**
  1. `MiniPrinterWidget` — compact 2×1 tile;
  2. `SlimStatusWidget` — sleek 4×1 progress bar;
  3. `PrinterAppWidget` — full 4×2 card with temps, layers, and ETA;
  4. `SpoolRackWidget` — 4-slot AMS view with colors and remaining grams.

---

## 5. Spool Inventory, Archive, Shopping List, Drying & Scanners (NFC / QR / EAN / AI)

### 5.1 Managing Spools, Refills & "Physically Empty (0 g)" vs "Archive"

- **Adding & Editing a Spool:** brand (built-in color catalog with automatic HEX matching), material, subtype (Basic, Matte, Silk, HF, CF, Marble…), label net weight (1000 g / 500 g / 250 g), individual empty spool tare (`core_weight`), material density `density_g_cm3` (auto-filled from material/subtype), price/kg, diameter (1.75 / 2.85 mm), calibration profile (Flow Ratio, PA K, nozzle & bed temps), EAN barcode, notes, and the **♻️ Refill** flag (tracks reusable empty cores).
- **Critical Distinction When Finishing a Spool:**
  - **🏁 Physically Empty (0 g → Archive + Calibrate)** (`POST /api/spools/{id}/finish`) — use *only* when the spool actually ran all the way down to the bare core! Records exact 0 g, triggers global & per-material EMA calibration, unlinks AMS/queue slots, writes a cloud tombstone (so Bambu Cloud never resurrects an empty spool!), and provides instant *Undo* (`undo-finish`).
  - **📦 Archive (No Calibration)** — use when storing away, selling, or discarding a partially used spool. Moves it cleanly to Archive without touching calibration factors.
- **Shopping List & Burn-Rate Forecast:** calculates your average consumption rate (g/week) and suggests an "Order By" date factoring in `reorder_lead_days`. Add low spools (or Refills) to your Shopping List with store links in 1 click.

### 5.2 Filament Drying, Timers & AMS Hygrometer

- Dedicated drying interval per material family (`dry_days_pa_tpu` = 3 days, `dry_days_petg_abs` = 7 days, `dry_days_pla` = 30 days — or overridden per spool).
- Starting a dryer timer (e.g., 4h / 55°C) runs a synced countdown on PC and Android, alerts on completion, and logs full drying history. Includes a 1-click **Snooze 3 Days** button.
- On enclosed AMS units (AMS / AMS 2 Pro / AMS HT), exceeding `ams_humidity_alert_pct` fires a humidity alert (with 6-hour cooldown and 5% hysteresis; open AMS Lite units are intelligently skipped).

### 5.3 Scanners: QR, NFC, EAN/UPC Barcodes & AI Label Scanner (Gemini Vision)

- **Printable QR/NFC Labels (`/spools/labels`):** generate print-ready QR stickers; on Android, write NTAG213/215 NFC tags with a single tap — later tapping a spool immediately opens its card or assigns it to an AMS slot.
- **EAN/UPC Barcodes + AI Label Scanner:** scan box barcodes or snap a photo of any spool label (Google Gemini Vision API works on PC and Android over both Wi-Fi and 4G/5G) to auto-fill brand, material, color, weight, and recommended temperatures.

---

## 6. Precision Filament Accounting Engine v2, Weighing & 4 Hard Safeguards

Version v8.4.8 upgrades gram tracking to kitchen-scale accuracy through 5 cooperating engines protected by **4 ironclad safeguards guaranteeing ZERO double-counting of the same waste**:

| Engine v2 Mechanism | How It Works in Practice | Settings / Endpoint |
| --- | --- | --- |
| **1. Dynamic G-code Startup Overhead + M983** | Instead of a blind flat 1.5 g fee, parses actual extrusion before Layer 1 from `.gcode.3mf` (e.g., ~0.34 g with Turbo Start / Poop Saver vs ~2.3–2.5 g with stock flush + `M983` Flow Cal). Also verifies live stage `stg_cur == 8` (unchecking Flow Dynamics in Bambu Studio never adds phantom 0.95 g!). | `dynamic_gcode_overhead` (ON), `m983_flow_cal_overhead_g` (0.95 g), fallback `per_print_overhead_g` (1.5 g) |
| **2. Idle Manual Load / Purge Deduction (`stg_cur==24`)** | When the printer is `IDLE` and you trigger a manual Load or Purge from the touchscreen or Handy, SpoolPilot automatically deducts the small purge waste (default 1.0 g) from the active AMS/external slot after completion (respecting Dryer Feed Bypass + 12 s debounce). **Never fires mid-print!** | `track_manual_load_purge` (ON), `manual_load_purge_g` (1.0 g), logged as `manual_purge` |
| **3. Density Correction + Per-Material EMA** | Applies `spool_density / slicer_density` (e.g., PLA Matte 1.32 vs Generic PLA 1.24 = +6.45% accuracy!). Dedicated EMA self-calibration (`α=0.30`) learns separate waste factors for `PLA`, `PLA MATTE`, `PLA-CF`, `PETG`, `TPU`, etc. — weighing PETG never skews PLA! | `use_density_correction` (ON), `per_material_calibration` (ON), spool field `density_g_cm3` |
| **4. Dedicated AMS Color-Change Counter** | Separates percentage print loss from mechanical cut/tip micro-waste per AMS tool swap (default 0.10 g/swap — never duplicates slicer flush volume!). Cancelled prints count only swaps executed up to the cancellation layer. | `ams_change_waste_g` (0.10 g/swap) |
| **5. Individual Tare from New Full Spool (1000 g)** | Weigh a brand-new full spool once on a kitchen scale (e.g., 1258 g for a 1000 g net spool) inside the Weigh modal (PC & Android) → SpoolPilot calculates and locks the exact empty core tare of **that specific spool** (`258.0 g`). Every future check weighs within ±1 g! | `POST /api/spools/{id}/calibrate-tare` & *Weighing a NEW full spool?* box |

### 4 Ironclad Safeguards (Zero Double-Counting & Zero Calibration Drift)

1. **Either exact G-code measurement OR flat fallback — NEVER both:** flat `per_print_overhead_g` (1.5 g) applies strictly when `.gcode.3mf` was unavailable (e.g., Cloud without FTPS) or contained no pre-layer-1 extrusion moves.
2. **Outlier Rejection (>12–15% delta):** a single unlogged offline print or discarded tail end will never corrupt your waste factor.
3. **EMA Smoothing (`α = 0.28–0.30`) + Hard `0% – 6%` Clamp:** calibration adapts gently spool by spool and can never run away.
4. **Zero Retroactive Mutation:** calibration (including the optional on-demand *Archived Spools Calibration Preview ≥500 g consumed & 1–80 g residual* at `GET /api/spools/calibration-preview`) applies strictly to **future** prints — never altering history or current spool weights.

---

## 7. Complete AMS Toolkit & Running Spool Ends Down to Zero

Every AMS tool is organized inside one clean segmented panel: on PC under **Library & Slicers → AMS Color Swap** (5 tabs), and on Android under **⋯ More Actions → AMS Color Swap** (4 tabs):

| AMS Tool | Mode Compatibility | Purpose & Workflow |
| --- | --- | --- |
| **🥇 Spool-Finisher `.gcode.3mf` (With Auto-Import!)** | ✅ Cloud-Safe, ✅ Full LAN, ✅ Offline, ✅ Bambu RFID + AMS Lite | Solves the RFID/AMS Lite lock when continuing with a *different color* without pausing! Click **⚡ Auto-Import & Analyze** (auto-discovers your latest sliced `.gcode.3mf` from active FTPS print, 3D Library, Downloads, or Slicer cache — or **📡 Pull from Printer**). SpoolPilot computes the exact safe layer before runout, injects a clean `M620/T/M621` swap, recalculates `.md5`, updates `slice_info.config`, and auto-saves the ready file to 3D Library (1 click → Bambu Connect). |
| **⚡ 1-Click Smart 0 g Auto-Refill** | 🔓 Full LAN (automatic) or 🛡️ Cloud-Safe (guided) | Enables firmware *AMS Filament Backup* and temporarily clones the finishing slot's color/profile onto any backup slot color, running the old spool all the way to 0 g. After printing, **automatically restores the true backup color & RFID reading**! |
| **🔥 Dryer Feed Bypass (External Dryer)** | ✅ Cloud-Safe (software) & 🔓 Full LAN (+ RFID) | Have a Bambu RFID spool mounted on an AMS Lite holder, yet want to feed filament straight from an external dryer (Sunlu S2 / Space Pi) into that same feeder without removing the mounted spool? Enable Dryer Feed Bypass: SpoolPilot parks the holder spool, tracks 100% of grams and Pre-Flight checks against the dryer spool (zero screen popups in Cloud-Safe!), and restores the holder spool in 1 click afterwards. |
| **🔄 Pause Swap (Mid-Print Refill)** | ✅ Cloud-Safe & 🔓 Full LAN | When a print paused on runout and you physically load a fresh spool into the same slot: enter the current progress %, and SpoolPilot archives the empty spool (0 g + self-calibration) while splitting the ongoing job's grams proportionally between old and new spools. |
| **📡 Virtual RFID & 🔓 AMS Lite Unlock** | 🔓 Full LAN (Developer Mode) | Writes color, filament profile (`tray_info_idx`), min/max temperatures, and K-Factor (Pressure Advance) directly from your SpoolPilot inventory to any AMS slot in 1 click. *AMS Lite Unlock* disables `tray_read_option` so even genuine RFID slots can be cloned after retracting/re-inserting the tip by 3 cm. |

---

## 8. Hybrid PEI Bed Cooling (Zero M190 R Errors) & A1 / A1 mini

SpoolPilot never uses the hazardous `M190 R` command (which triggers HMS errors on Bambu Lab firmware). Instead, it provides **two complementary cooling engines — and you can enable BOTH AT ONCE (Hybrid Mode)!**

| Cooling Engine | Where to Enable | How It Works & When It Excels |
| --- | --- | --- |
| **1. G-code Timed Cooling (`machine_end_gcode`)** | G-code Studio → Wizard → *Bed Cooling (G-code)* | Bakes a safe hover sequence + `G4 S...` timer at 100% part-fan straight into your printer profile / `.3mf` file. **Works 100% in Cloud-Safe AND even when both PC and phone are turned OFF!** |
| **2. Live LAN MQTT Cooling** | Settings (PC & Android) → *Keep cooling fan ON until bed cools* + target °C (e.g., 35°C) | Monitors the real bed thermistor over LAN MQTT after print finish, keeping cooling fan at 100% (with a 25 min safety cap) until the bed physically reaches your exact °C threshold, then shuts off the fan and parks. Requires PC ON + Full LAN Developer Mode. |
| **3. Hybrid Mode (BOTH AT ONCE!)** | G-code Studio Wizard → **⚡ Enable Both (Hybrid)** button | In Cloud-Safe or with PC OFF, the autonomous G-code timer runs completely and parks cleanly. In Full LAN + PC ON, if the bed is still above your target °C after the G-code timer finishes, LAN MQTT safely raises Z (`ZUP`), sweeps back over the print (`ZHOVER +10 mm`), finishes cooling to exact thermistor °C, parks, and sends `M18`! **Zero conflicts and zero trapped toolhead!** |

### Why Does "Quiet Passive Cooling" Appear on A1 / A1 mini?

On open-frame printers (A1 / A1 mini), hovering the part-cooling fan (`P1`) above the print cools the PEI plate rapidly. There are **two specific exceptions**:

1. **Very tall prints near the Z ceiling** (>175 mm on A1 mini or >251 mm on A1): there is no vertical clearance to hover safely over the model, and blasting `P1` at 100% over the side rubber wiper does not cool the bed and only whines loudly — so SpoolPilot automatically switches to quiet passive cooldown + exact thermistor alert.
2. **Cloud-Safe Mode (MQTT writes blocked):** if G-code timed cooling is not baked into the file, SpoolPilot never sends blocked MQTT fan commands (zero HMS errors); instead, it silently watches the live thermistor and notifies you the moment the bed hits ≤35°C.

---

## 9. G-code Studio: 98 Presets, 124 Nozzle Profiles & 27 Filaments (Anti-Knock)

**G-code Studio** runs 100% on PC and **100% OFFLINE on Android** (identical catalog synced via `export_gcode_studio_offline.py`). Every preset and profile installs in 1 click directly into Bambu Studio / OrcaSlicer or injects straight into any `.3mf` / `.gcode` file.

### 9.1 Breakdown of All 124 Nozzle Process Profiles

| Nozzle Size | Profile Count | Use Cases & Built-In Tree Support Protection |
| --- | --- | --- |
| **0.2 mm** | 30 profiles | Miniatures, figurines, micro-text, jewelry, lithophanes (0.06–0.14 mm layers) with reinforced slim tree branches. |
| **0.4 mm** | 31 profiles | All-purpose quality, speed, structural strength, mechanical parts, vase mode, and multi-color AMS prints. |
| **0.6 mm** | 33 profiles | Fast functional parts, Gridfinity, enclosures, and fiber-filled composites (PLA-CF, PETG-CF, PA6-CF). |
| **0.8 mm** | 30 profiles | Heavy structural parts, rapid drafts, planters, thick walls, and maximum volumetric flow. |

### 9.2 Full-Speed Tree Support Anti-Knock (0% Print Slowdown!)

Snapping or knocking over tree supports (especially on A1 / A1 mini bed-slingers) is eliminated **without slowing print speed** — SpoolPilot ships this protection baked into **all 119 non-vase process profiles** (out of 124 total) and **all 27 filament profiles**:

- **Non-crossing infill:** strictly `gyroid` or `crosshatch` (zero self-intersecting *Grid/Cubic* ridges catching the nozzle).
- **Reinforced tree geometry:** `tree_support_wall_count = 2`, wide `tree_support_brim_width = 7–8 mm`, 40° branch angle, sturdy trunk diameter, and clean `0.20–0.22 mm` top Z-distance.
- **`reduce_crossing_wall = 1` + `reduce_infill_retraction = 0`:** travel moves detour around outer walls and execute a clean Z-Hop on every jump.
- **All 27 filament profiles feature Spiral / Slope Lift Z-Hop:** `0.5 mm Spiral Lift` for PLA, `0.6 mm Spiral Lift` for PETG & composites (CF/ABS/ASA/PA), `0.4 mm Slope Lift` for soft TPU — the nozzle glides cleanly over curled tips at full speed!
- **1-Click Repair Preset:** `tree_support_antiknock` (preset #98) upgrades any existing MakerWorld `.3mf` project in a single click!

---

## 10. G-code Studio Power Tools (PC + Android Offline)

Every advanced Power Tool works both on PC and 100% offline on Android (exporting ready-to-print `.gcode` / `.3mf` / profile templates):

| G-code Studio Tool | Capabilities & Practical Use |
| --- | --- |
| **🧙 Start/End G-code Wizard + Diff vs Stock** | 5 curated templates (including *Turbo Start + Poop Saver* saving time and ~1.1 g on every print, *Silent Start*, and *Hybrid Cooling*). Live **Diff vs Stock** highlights every added/removed G-code line in green/red before saving. |
| **🗼 Calibration Towers Suite** | Injects exact calibration steps directly into any `.3mf`, `.gcode.3mf`, or `.gcode` file: **PA K-Factor** (`M900`), **Flow %** (`M221`), **Speed %** (`M220`), **Fan %** (`M106`), and **Temperature** (`M104`) — complete with a printable **Z-height ruler table (mm → value)** for caliper inspection. |
| **🔬 Layer X-Ray Inspector & Safety Audit** | Parses any sliced file to render 4 SVG charts (nozzle temp, bed temp, fan %, speed/Z) and runs **10 hardware safety rules** (catching forbidden `M190 R`, printer X/Y/Z axis bounds overflow, PTFE/material over-temp, missing cooling, excessive retractions, missing `G90` reset). |
| **🎯 Multi-Layer Event Planner** | Schedules unlimited actions by layer index or `Z mm` height: magnet/nut insertion pauses (`M400 U1`), color changes (`M600`), buzzer cues (`M1006`), and dynamic temperature, speed, or fan overrides. |
| **🎵 M1006 Melody Composer & RTTTL Importer** | 12 built-in end-of-print melodies + visual note sequencer (with volume control and 100% offline Web Audio preview!) + classic RTTTL ringtone importer and **🧙 Send to End G-code Wizard** button. |
| **🔧 4 Offline Service Macros** | Generates printer-specific `.gcode` files: **Cold-Pull** (nylon/PLA nozzle declogging), **Heat-Soak** (bed/chamber pre-warming), **Safe Nozzle Swap** (front-center parking), and **Color-Flush Purge** (clearing dark pigments). |
| **📂 Profile Manager + JSON Comparator + Cheat Sheet** | Browse and deduplicate Bambu/Orca profiles, **⚖️ Compare 2 Profiles** (color-coded JSON parameter Diff), export/import `.zip` bundles, plus a searchable offline **25-Command Bambu G-code Cheat Sheet**. |

---

## 11. 53 3D Guides, Print Doctor (12 Defects), 3D Library & Slicer Bridge

### 11.1 53 Bilingual 3D Guides + Print Doctor + Reference Tables

- **53 practical guides (EN + PL):** grouped by topic (calibration, PLA/PETG/TPU/ABS/PA-CF materials, 0.2–0.8 mm nozzles, tree supports, AMS, drying, PEI adhesion, threads & hardware, safety). Includes dedicated **Guide #53** on eliminating snapped tree supports without slowing down.
- **Print Doctor (12 common defects):** interactive symptom → root cause → exact fix parameters (snapped tree supports, stringing, corner warping, Z-seam, weak first layer, nozzle clogs, and more).
- **Workshop Reference Tools:** metric M2–M8 bolt & heat-set insert clearance table plus an interactive **Material Comparator** (strength, HDT heat resistance, flexibility, drying intervals).

### 11.2 3D Library, Downloads Watcher, Pre-Flight Check & Slicer Bridge

- **Windows Downloads Watcher (`watch_windows_downloads`):** automatically captures downloaded `.stl`, `.3mf`, `.gcode.3mf`, `.step`, `.obj`, and `.zip` archives (e.g., Thingiverse/Cults3D), renders an isometric 3D thumbnail, calculates X×Y×Z dimensions, volume cm³, A1 mini plate fit, and estimated grams. Inspects `Zone.Identifier` streams so files opened directly from MakerWorld into Bambu Studio are never duplicated.
- **`.3mf` Pre-Flight Check:** drop any sliced `.gcode.3mf` before printing to verify every color's gram demand against live AMS spool balances (including drift margin) and catch nozzle diameter mismatches or runout risks early.
- **Slicer Bridge (Bambu Studio, OrcaSlicer, PrusaSlicer, Creality Print):** auto-syncs active spools, HEX colors, prices/kg, and calibration profiles (Flow / PA K) directly into slicer filament presets (`studio_auto_sync_spools`, `export_all_slicers`) and opens models with live AMS slots pre-injected (`studio_inject_ams_spools`).

---

## 12. 3D Search, Queue, Orders, Quoting, Statistics, PEI Maintenance & RPG

- **🔍 3D Search & Discovery (Expert Mode):** bilingual EN+PL search (`search_bilingual_enabled`) querying **6 engines simultaneously** (MakerWorld, Printables, Thingiverse with optional API token, Thangs, Cults3D, GrabCAD), personalized *For You (200+ models)* matched to your spools and history, 48 categories, and 260 Blueprint ideas.
- **📋 Print Queue & Customer Orders:** schedule print batches with assigned spool, 3D Library model, priority, customer name, quoted price, and *Night Auto-Off* toggle. The **Orders & ROI** tracker calculates revenue, filament + power cost, net margin, and printer payback progress (`printer_purchase_price_pln`).
- **💰 Quote Calculator (1 Click from History or Manual):** computes accurate pricing factoring in actual grams, spool cost, electricity (including **dual-zone night tariff**), machine depreciation (/h), manual labor, waste %, failure risk %, profit margin %, and VAT %.
- **📊 Statistics, 7×4 Heatmap & PEI Maintenance:** complete print log with per-AMS-slot breakdown, finish photo, kWh cost, and archived `.3mf`; 7×4 activity heatmap, inventory valuation, runtime hours, maintenance schedule with `maintenance_warn_before_hours` lead alerts, and PEI plate wash counter (`pei_wash_interval_prints`).
- **🏆 RPG & Gamification (optional, hidden in Clean Mode):** 156 workshop goals and challenges, ranks, printing streaks, and XP badges — completely toggleable via `gamification_enabled`.

---

## 13. Smart Plugs, Notifications, Quiet Hours & Multi-Vendor Fleet

### 13.1 Smart Plugs & Safe Night Auto-Off

- **7 Supported Integrations (100% PC + Android Parity):** `Shelly` (Gen1/Gen2/Gen3), `Tasmota`, `TP-Link Tapo`, `TP-Link Kasa`, `Tuya` (Local Key + Device ID), `Home Assistant`, and custom `Webhook` (SSRF-hardened).
- **Night Auto-Off (`smart_plug_auto_off_night`):** after a print completes, SpoolPilot **never cuts power while the hotend is hot** — it waits until nozzle temperature drops safely below `smart_plug_off_nozzle_c` (default 50°C), with `NaN` sensor protection, before cleanly cutting mains power.

### 13.2 Notification Channels & Quiet Hours

- **4 Parallel Channels:** native Windows Toast notifications, browser notification center (+ optional chime & TTS voice announcements), **ntfy.sh** (account-free mobile push), and **Discord Webhook**.
- **Quiet Hours (`quiet_hours_enabled`, default 22:00–07:00):** mutes non-critical alerts (progress milestones, stage transitions) overnight while always letting safety-critical alarms (AI Spaghetti Guard) through.

### 13.3 Multi-Vendor Fleet (45 Presets, 1-Click Switching)

| Driver | Protocol | Capabilities |
| --- | --- | --- |
| **Bambu Lab (Verified)** | LAN MQTT (8883) + FTPS (990) + Cloud API | Full telemetry, AMS/AMS Lite/AMS 2 Pro/AMS HT, H2D dual-nozzle, `.gcode.3mf`, camera, LED, Cloud-Safe & Developer Mode. |
| **Klipper / Moonraker** | HTTP REST (default port 7125) | Live telemetry, exact `filament_used_mm → g` using spool density, pause/resume/stop, MJPEG/snapshot camera for AI Guard. |
| **PrusaLink** | REST API v1 (API Key) | Supports Prusa MK4/MK4S, Core One, XL, Mini+ — status, temps, progress, print control, and active spool deduction. |
| **OctoPrint / Marlin** | OctoPrint REST API (API Key) | Universal support for Marlin/Ender/Anycubic/Artillery printers with camera streaming and gram tracking. |

---

## 14. Elgato Stream Deck SDK v2 Plugin (6 Live Hardware Keys)

Download `SpoolPilot-StreamDeck-v8.4.8.streamDeckPlugin` from GitHub Releases and double-click to install into the Elgato Stream Deck app. In the Property Inspector, enter your PC server URL (default `http://127.0.0.1:8090` or LAN IPv4 / bracketed IPv6) and optional pairing token.

| Key Action (UUID) | Live Display (SVG) | Button Press Action |
| --- | --- | --- |
| **Print Progress & ETA** (`com.spoolpilot.progress`) | Progress ring %, current layer, remaining ETA, or Ready/Offline badge. | Forces an instant telemetry refresh and opens the SpoolPilot LIVE dashboard. |
| **Nozzle & Bed Temps** (`com.spoolpilot.temps`) | Live nozzle and PEI bed temperatures (°C or °F) with color heat state. | Quick temperature check / arms PEI bed cooling assist. |
| **Spool / AMS Slot** (`com.spoolpilot.spool`) | Color swatch, material, and remaining grams of the selected AMS slot (A1–D4 or external). | Cycles view or opens quick weighing for that slot. |
| **Chamber LED** (`com.spoolpilot.led`) | Live chamber/toolhead light state (ON/OFF). | Toggles LED lighting (`ledctrl`) — **works even in Cloud-Safe mode!** |
| **Safe Pause / Resume** (`com.spoolpilot.pause`) | Current print state (Printing / Paused). | **Double-tap Safe Pause** (prevents accidental elbow bumps from pausing prints!). |
| **AI Spaghetti Guard** (`com.spoolpilot.aiguard`) | AI Guard armed state and latest inspection verdict. | Triggers an immediate on-demand camera frame AI inspection. |

---

## 15. Complete Reference of All 131 Settings, Backups & Auto-Updater

The top of Settings (both PC and Android) surfaces your **Everyday Essentials** (Clean/Expert Mode, Theme, Language, Printer + MQTT Mode), while advanced options sit neatly in collapsible accordions. Typing any keyword (e.g., `m983`, `tuya`, `webdav`, `tare`) into the Settings search bar **automatically expands matching accordions and highlights the target control**.

| Category | All 131 User-Editable Settings Keys (100% Synced PC Windows ↔ Android) |
| --- | --- |
| **Appearance, Language & Mode (7)** | `language` (EN/PL/DE/ES/FR/CS), `ui_experience_mode` (`clean`/`expert`), `ui_theme` (`dark`/`oled`/`light`), `ui_density` (`comfortable`/`compact`), `temp_unit` (`C`/`F`), `gamification_enabled`, `voice_tts_enabled` |
| **Precision Filament Accounting v2 (14)** | `dynamic_gcode_overhead`, `m983_flow_cal_overhead_g`, `per_print_overhead_g`, `waste_multiplier_pct`, `auto_calibrate_waste_factor`, `per_material_calibration`, `use_density_correction`, `ams_change_waste_g`, `track_manual_load_purge`, `manual_load_purge_g`, `material_waste_factors_json`, `waste_calibration_samples`, `waste_last_calibrated_at`, `waste_last_drift_g` |
| **Spools, Drying & Maintenance (13)** | `low_spool_threshold_g`, `auto_archive_empty_g`, `default_spool_tare_g`, `default_filament_diameter_mm`, `extra_reusable_spools`, `reorder_lead_days`, `dry_days_pa_tpu`, `dry_days_petg_abs`, `dry_days_petg_tpu`, `dry_days_pla`, `prints_since_pei_wash`, `pei_wash_interval_prints`, `maintenance_warn_before_hours` |
| **Rates, Power & Quoting (15)** | `currency` (PLN/EUR/USD/GBP/CZK), `default_cost_per_kg`, `energy_cost_per_kwh`, `energy_night_tariff_enabled`, `energy_night_rate_kwh`, `energy_night_start`, `energy_night_end`, `printer_avg_watts`, `machine_depreciation_pln_h`, `labor_rate_pln_h`, `printer_purchase_price_pln`, `quote_default_margin_pct`, `quote_default_vat_pct`, `quote_default_waste_pct`, `quote_default_risk_pct` |
| **Printer Automation & Cloud (11)** | `active_fan_until_bed_cooled`, `bed_cooled_temp_c`, `auto_clear_finished_after_cooldown`, `blink_led_on_finish`, `auto_finish_photo`, `cloud_sync_enabled`, `cloud_sync_interval_sec`, `bambu_cloud_region`, `auto_create_rfid_spools`, `start_with_windows`, `close_to_tray` |
| **AI Spaghetti Guard & Smart Plug (15)** | `ai_guard_enabled`, `ai_guard_interval_sec`, `ai_guard_sensitivity`, `ai_guard_auto_pause`, `ai_guard_auto_light`, `gemini_api_key`, `smart_plug_enabled`, `smart_plug_type` (7 types), `smart_plug_ip`, `smart_plug_user`, `smart_plug_password`, `smart_plug_device_id`, `smart_plug_local_key`, `smart_plug_auto_off_night`, `smart_plug_off_nozzle_c` |
| **Notifications & Quiet Hours (20)** | `quiet_hours_enabled`, `quiet_hours_start`, `quiet_hours_end`, `notify_windows_toast`, `notify_browser`, `notify_sound`, `notify_print_finish`, `notify_print_failed`, `notify_stage_changes`, `notify_progress_milestones`, `notify_bed_cooled`, `notify_drying_reminder`, `notify_low_spool`, `notify_maintenance_due`, `notify_ams_humidity`, `ams_humidity_alert_pct`, `notify_printer_offline`, `notify_printer_online`, `ntfy_topic`, `discord_webhook_url` |
| **Slicers, Downloads & 3D Search (16)** | `preferred_slicer`, `export_all_slicers`, `watch_windows_downloads`, `auto_open_caught_in_studio`, `studio_inject_ams_spools`, `studio_auto_sync_spools`, `studio_sync_interval_min`, `studio_weight_in_preset_name`, `last_studio_sync_at`, `last_studio_filament_sync_at`, `last_studio_sync_count`, `last_studio_filament_sync_count`, `search_bilingual_enabled`, `search_default_sort` (`smart`/`popular`/`newest`), `rec_preferred_themes`, `thingiverse_api_token` |
| **Backups, CSV & Updates (20)** | `backup_auto_enabled`, `backup_interval_hours`, `backup_after_print`, `backup_keep_count`, `backup_include_thumbnails`, `backup_local_dir`, `backup_sync_documents_local`, `backup_sync_gdrive_local`, `backup_sync_onedrive_local`, `backup_sync_dropbox_local`, `backup_sync_mega_local`, `dropbox_access_token`, `webdav_url`, `webdav_user`, `webdav_password`, `last_backup_at`, `last_backup_path`, `csv_delimiter` (`;`/`,`), `auto_check_updates`, `update_channel` (`stable`/`alpha`) |

### 15.1 Verified `.zip` SHA-256 Backups & Auto-Updater (Stable vs Alpha)

- **SHA-256 Verified `.zip` Backups:** created automatically after every print (`backup_after_print`), on a schedule, and on demand — mirrored in parallel to Documents, local Google Drive / OneDrive / Dropbox / MEGA folders, plus remote **WebDAV** (Nextcloud/Synology) or Dropbox API. CSV exports (history, spools, orders) support both comma `,` and semicolon `;` Excel delimiters.
- **1-Click Auto-Updater (PC & Android):** checks GitHub Releases on your chosen channel — **Stable** (recommended) or **Alpha** — verifies integrity, takes an automatic safety backup of your SQLite DB, and downloads the `.exe` or `.apk` in 1 click.

---

## 16. FAQ, Troubleshooting & Keyboard Shortcuts

| Issue / Question | Verified Solution in SpoolPilot v8.4.8 |
| --- | --- |
| **Ending a genuine Bambu RFID spool on A1 mini + AMS Lite — how to continue with another color?** | Use **🥇 Spool-Finisher `.gcode.3mf`** (PC or Android → *AMS Color Swap*). Click **⚡ Auto-Import & Analyze** (pulls your latest sliced file from Printer FTPS / 3D Library / Downloads) and click **✨ Build**. Works 100% with RFID, AMS Lite, and Cloud-Safe — zero pauses and zero spool swapping! |
| **Error `HMS 0500_0500_0001_0007` on the Bambu Lab screen** | Caused by active *Bambu Authorization Control* on recent firmware while cloud-connected. Click the MQTT mode pill in the LIVE header and pick **🛡️ Cloud-Safe** (or **Auto**). Popups vanish immediately while LED, telemetry, camera, FTPS, gram accounting, Spool-Finisher, and Dryer Feed all keep working 100%! Full MQTT writes require enabling *LAN Only + Developer Mode* on the printer. |
| **Printer snaps or knocks over tree supports (especially A1 / A1 mini)** | Use any of SpoolPilot's **119 non-vase nozzle profiles** + any of the **27 Spiral Lift Z-Hop filament profiles** in G-code Studio (0% print slowdown!). For an existing MakerWorld `.3mf`, apply the 1-click preset `tree_support_antiknock`. See also *Guide #53* and *Print Doctor*. |
| **Android cannot reach the PC server over Wi-Fi or LTE** | On home Wi-Fi, make sure port `8090` is allowed in Windows Firewall (added automatically by the installer) and re-scan **📱 Pair Phone** (your router may have assigned a new LAN IP). Away from home, install free **Tailscale** on PC and phone and enter `http://100.x.y.z:8090` in Android Settings — or use the built-in 4G/5G Bambu Cloud mode. |
| **How do I get ±1 g kitchen-scale spool accuracy?** | When opening a brand-new full spool (1000 g), weigh it once on a kitchen scale, open the Weigh modal, and click **⚖️ Weighing a NEW full spool? → Save Exact Tare** (e.g., 1258 g → 258 g tare). Keep *Precision Accounting v2* enabled (dynamic G-code overhead, density correction, `stg_cur==24`, per-material EMA). Always finish empty spools with **🏁 Physically Empty (0 g)** rather than plain "Archive". |
| **Can I calibrate waste factors from previously finished spools in my Archive?** | Yes — go to *Settings → Alerts, Rates & Calibration → 🔬 Preview Calibration from Archived Spools*. SpoolPilot shows a read-only preview strictly for eligible spools (≥500 g consumed & realistic 1–80 g residual, rejecting >12% outliers) and applies it strictly to future prints only after you confirm. |

### Quick Shortcuts & Power-User Clicks

- `Ctrl + K` — Global Omnibox Search (all features, spools, prints, 3D models)
- `Click spool grams` — Quick Weigh / 1000 g Tare Calibration
- `Header MQTT Pill` — Instant Cloud-Safe / Full LAN switch & mode compatibility matrix
- `✨ Mode: Clean / Expert` — 1-click toggle between everyday & full UI
- `📘 PDF Manual` — Always built in offline (EN: `/docs/manual_en.pdf`, PL: `/docs/manual_pl.pdf`)
