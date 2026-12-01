# 🟢 SpoolPilot v8.3.14 — Universal Multi-Vendor 3D Printer & Filament Command Center

> 🌐 **Languages:** **English (Default)** | 🇵🇱 **[Polski Przewodnik (README_PL.md)](README_PL.md)** | 📖 **[Pełna Dokumentacja Techniczna PL](docs/DOKUMENTACJA_PL.md)**

[![Version](https://img.shields.io/badge/version-8.3.14-00ae42?style=for-the-badge)](#supported-printers--protocols-compatibility-matrix)
[![Platform](https://img.shields.io/badge/platform-Windows%2011%20%7C%20Android%20%7C%20Stream%20Deck%20%7C%20Web-0ea5e9?style=for-the-badge)](#elgato-stream-deck-plugin)
[![Drivers](https://img.shields.io/badge/Drivers-Bambu%20Lab%20%E2%80%A2%20Moonraker%20%E2%80%A2%20PrusaLink%20%E2%80%A2%20OctoPrint-22c55e?style=for-the-badge)](#supported-printers--protocols-compatibility-matrix)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b?style=for-the-badge)](LICENSE)

**SpoolPilot v8.3.14** (formerly *BambuSpool*) is an open-source, local-first **Universal 3D Printing & Filament Command Center** for Windows 11, Web, Android, and **Elgato Stream Deck**. New in **v8.3.14**: **120 Hz Lag-Free Android Overhaul** (zero sync HTTP on UI thread, debounced async persistence, lazy tab rendering, 25-item pagination, 5-icon one-handed bottom nav & floating `📷` FAB), **Bulletproof 4-Way Zero-Double-Deduction Spool Sync** (hard-ID multi-roll safety, Bambu Handy bidirectional spool import, tombstones, cancelled print 1-tap quick-deduct & idempotent `op_id` queue), **1-Click GitHub Auto-Updater** (PC, Android & Stream Deck with pre-update `.zip` safety backup & strict domain allowlist), **AI Spool Label & Barcode Scanner (Gemini 3 Flash — PC & 4G/5G Standalone)**, **Multi-Color `.3mf` Pre-Flight Spool Check**, **1-Click Spoolman Importer** (Live URL, `.json`, `.csv`), and a **4-Widget Android Home Screen Gallery** (`4×2` Command Center, `2×2` Mini Print Tile, `4×1` Slim Status Bar, `4×2` AMS/Filament Rack).

<p align="center">
  <img src="docs/screenshots/01_pc_dashboard.png" alt="SpoolPilot v8.0 — Universal PC Command Center (Live Multi-Vendor Telemetry, Active Spool & AI Spaghetti Guard)" width="100%" />
</p>
<p align="center">
  <img src="docs/screenshots/02_pc_recommendations.png" alt="SpoolPilot v8.0 — 250+ Personalized 3D Recommendations, Mega-Search 3.0 & Optional RPG MAX" width="49%" />
  <img src="docs/screenshots/03_pc_spools_qr.png" alt="SpoolPilot v8.0 — Spool Inventory, 30-Day Burn-Rate Forecast, Kitchen-Scale Weighing & QR/NFC Labels" width="49%" />
</p>
<p align="center">
  <img src="docs/screenshots/04_android_pilot_showcase.png" alt="SpoolPilot v8.0 Android Companion — Live Telemetry, Mounted Spool Selector, 200+ Ideas & NFC Spools" width="100%" />
</p>

*(All screenshots above are captured from an isolated, sanitized English demo database — zero personal credentials or LAN IPs).*

---

## ⚡ 30-Second Printer Setup Guide

Open **Settings → + Add Printer** and click **🔍 Auto-Scan Local Wi-Fi** (a 2–3 second read-only scan finds Bambu Lab, Klipper/Moonraker, PrusaLink, and OctoPrint printers automatically — click **Use this printer** to autofill IP, port, and model!):

1. **Bambu Lab (`A1 Mini / A1 / P1P / P1S / X1C / X1E / H2D`):**
   - On the printer touchscreen open **Settings → WLAN** to note the **IP** and **8-character Access Code** (or simply click **☁️ Bambu Cloud** for 1-click import).
   - Click **🔌 Test Connection** → **+ Add & Activate Printer**.
2. **Klipper / Moonraker (`Creality K1 / K1C / K2 Plus / Ender-3 V3 KE`, `Voron 2.4 / Trident / V0.2`, `Elegoo Neptune 4`, `QIDI`, `Sovol SV08`):**
   - Click **🔍 Auto-Scan Local Wi-Fi** (or enter your Mainsail/Fluidd IP + port **`7125`**; on Creality K1/K2 enable Fluidd/Moonraker via Helper Script).
   - Keep `/webcam/?action=snapshot` for AI Spaghetti Guard → **🔌 Test Connection**.
3. **PrusaLink (`Prusa MK4 / MK4S / CORE One / XL / MINI+`):**
   - On the Prusa LCD open **Settings → Network → PrusaLink** and copy your IP (port **`80`**) and **API Key** or **Digest Password** (SpoolPilot auto-detects both).
4. **OctoPrint (`Ender-3 / CR-10 / Anycubic / Marlin`):**
   - Open OctoPrint **Settings → API**, copy your **Application Key**, enter IP + port **`5000`** (or **`80`** on OctoPi), and click **🔌 Test Connection**.

---

## 🖨️ Supported Printers & Protocols Compatibility Matrix

SpoolPilot v8.0 ships with **43+ built-in printer presets** in a **60-Second Add-Printer Wizard** with a live **Test Connection** verifier:

| Ecosystem / Protocol | Driver Badge | Supported Printer Families | Live Telemetry | Pause / Resume / Stop | Spool Tracking & Deduction | AI Spaghetti Guard |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **Bambu Lab** *(LAN TLS MQTT `:8883` + Bambu Cloud)* | `✓ Verified` | `A1 Mini`, `A1`, `P1P`, `P1S`, `X1`, `X1C`, `X1E`, `H2D`, `H2D Laser` | Layers, `%`, ETA, Nozzle/Bed/Chamber °C, Fans, HMS Wiki | ✅ MQTT + 1-Tap Bambu Handy | `AMS Lite`, `AMS`, `AMS 2 Pro`, `AMS HT` (up to 24 slots) + **Cloud Filament Manager v2 Sync** | ✅ Port `6000` JPEG TLS / `322` RTSPS + Auto-LED |
| **Klipper / Moonraker** *(HTTP REST `:7125`)* | `⚡ Beta` | **Creality** (`K1`, `K1C`, `K1 Max`, `K2 Plus`, `Ender-3 V3 KE/Plus/Hi`), **Voron** (`2.4`, `Trident`, `V0.2`), **Elegoo** (`Neptune 4/Pro/Plus/Max`, `Centauri Carbon`), **QIDI** (`Plus4`, `Q1 Pro`, `X-Max 3`), **Anycubic** (`Kobra 3`, `Kobra S1`), **Sovol** (`SV08`), **RatRig** (`V-Core 4`) | `print_stats`, `virtual_sdcard`, `extruder`, `heater_bed`, Layers, ETA, `filament_used` (mm) | ✅ `/printer/print/pause`, `resume`, `cancel` | **1-Click Mounted Spool** + exact `mm → grams` deduction on finish *or* cancel | ✅ Crowsnest / MJPEG `/webcam/?action=snapshot` |
| **PrusaLink** *(HTTP REST `:80` • `X-Api-Key` & Digest Auth)* | `🟠 Beta` | **Prusa Research** (`MK4`, `MK4S`, `Core One`, `XL`, `MINI+`, `MK3.5`) | `/api/v1/status` & `/api/v1/job` (`%`, ETA, Nozzle/Bed °C, Job Name) | ✅ `/api/v1/job` (`PAUSE`, `RESUME`, `STOP`) | **1-Click Mounted Spool** + automatic gram deduction | ✅ Custom HTTP snapshot URL |
| **OctoPrint** *(HTTP REST `:80` / `:5000` • `X-Api-Key`)* | `🐙 Beta` | **Creality** (`Ender-3`, `Ender-3 V2/S1`, `CR-10`), **Anycubic** (`Kobra`, `Vyper`), **Artillery** (`Sidewinder`), Generic **Marlin** | `/api/job` & `/api/printer` (`%`, ETA, Tool0/Bed °C, `filament.tool0.length`) | ✅ `/api/job` (`pause`, `resume`, `cancel`) | **1-Click Mounted Spool** + exact `mm → grams` deduction on finish *or* cancel | ✅ OctoPrint `/webcam/?action=snapshot` |

---

## ✨ Key Highlights in SpoolPilot v8.0

### 1. Accurate Multi-Vendor Spool Inventory, Physics Math & Burn-Rate Forecast
- **1-Click Mounted Spool for Non-AMS Printers:** Select the active spool loaded on any Klipper, Prusa, OctoPrint, or external-holder printer directly from the Dashboard or Android Companion.
- **Exact `1.75 mm` Volume × Density Deduction:** Converts extruded filament length (`mm`) into exact net grams (`π × 0.875² × length_mm / 1000 × density_g_cm3` — `PLA 1.24`, `PETG 1.27`, `ABS 1.04`, `ASA 1.07`, `TPU 1.21`, `PA/Nylon 1.14`, `PC 1.20 g/cm³`), deducting real usage on **both completed and cancelled/aborted prints** so mid-print failures never corrupt your inventory.
- **True `AMS Lite` Cloud Sync for Bambu Studio 2.09:** Automatically updates `netWeight` in Bambu Lab's Cloud Filament Manager (`/v1/design-user-service/my/filament/v2`) with zero duplicate entries.
- **30-Day Burn-Rate & Smart Reorder List:** Computes daily consumption (`g/day`), estimated runout date, courier lead-time cutoff (`Order by DD.MM`), and a consolidated **Smart Filament Shopping List**.
- **Kitchen-Scale Weighing, Drying Tracker & QR/NFC Labels:** Built-in catalog of **638 filament colors** and **91 empty spool tare weights**, plus printable QR sheets and NTAG213/215 NFC deep-links.

### 2. Universal Slicer Bridge (`Bambu Studio` • `OrcaSlicer` • `PrusaSlicer` • `Creality Print`)
- **Auto-Detection & 1-Click Launch:** Detects installed slicers on Windows and opens `.3mf`, `.stl`, `.step`, or multi-model plates in your preferred slicer.
- **Universal Spool Preset Export:** Exports your active spool inventory (brand, material, color hex, temperatures, live `[g]` remaining weight, and cost per kg) into **Bambu Studio** (`filament_inventory/spools.json` + user presets), **OrcaSlicer** (`user/default/filament/*.json` + `.info`), **Creality Print**, and **PrusaSlicer** (`filament/*.ini` + `SpoolPilot_Config_Bundle.ini`).

### 3. Universal AI Spaghetti Guard (Gemini 3 Flash Vision + Local CV v2)
- Pulls snapshots seamlessly through `active_driver.get_camera_snapshot()` — supporting Bambu TLS `:6000` / RTSPS `:322` (with automatic chamber LED toggle) as well as Moonraker Crowsnest, PrusaLink, and OctoPrint HTTP webcams.
- Combines **zero-cost local directional Sobel/edge-chaos computer vision (`cv_v2`)** with **Google Gemini Vision (`gemini-3-flash-preview` + `gemini-3.1-flash-lite` fallback)** and an optional **Auto-Pause Safety Fuse (`≥85%` confidence)**.

### 4. Mega-Search 3.0, Dynamic Bed-Fit & Optional RPG MAX
- **6 Live 3D Engines Simultaneously:** Searches **MakerWorld**, **Printables**, **Thangs 3D**, **MyMiniFactory**, **GitHub / NASA 3D**, and **Smithsonian CC0** in parallel — with **48 categories**, **24 PRO filters**, **28 Smart Sort modes**, and **260+ curated Blueprints**.
- **Dynamic Printer Bed-Fit:** Automatically checks model dimensions against your active printer's real build volume (`180³` A1 Mini, `220×220×250` K1C, `250×210×220` Prusa MK4S, `350³` Voron 2.4 / K2 Plus, etc.).
- **Optional RPG Gamification MAX:** 50 Ranks across 10 Leagues, 16 Skill Trees (96 nodes), 60 Challenges, and Weekly Bosses — with a **1-click master switch** in Settings for a pure pro-workshop interface.

### 5. Print Pricing Calculator, Client Quote PDF, Printer ROI & Encrypted/Verified Backups
- **Friend vs. Commercial Pricing:** Calculates material + purge waste + day/night electricity (`kWh`) + machine wear + labor + failure buffer, generates printable **A4/PDF Client Quotes**, and tracks **Printer Payoff ROI**.
- **100% Local SQLite Ownership:** Automatic `.zip` backups (with `SHA-256` manifest verification) to local folders, **Google Drive**, **OneDrive**, **Dropbox**, **MEGA**, or **WebDAV**, plus UTF-8 BOM **Excel CSV** exports.
- **6 Instant UI Languages:** **English (`EN` — Default)**, Polish (`PL`), German (`DE`), Spanish (`ES`), French (`FR`), and Czech (`CS`), with automatic zero-data-loss migration from legacy `data/bambuspool.db`.

---

## 🎛️ Elgato Stream Deck Plugin

SpoolPilot v8.1 includes an official, zero-bloat **Elgato Stream Deck SDK v2 plugin (`com.spoolpilot.sdPlugin`)** supporting **Windows & macOS** and **all Elgato Stream Deck hardware**:
- **Supported Models:** Stream Deck **Mini**, **MK.2**, **XL**, **Neo**, **Stream Deck+ (Rotary Encoders & LCD Touch Strip)**, **Stream Deck Mobile**, and **Stream Deck Pedal**.
- **1-Second Double-Click Installation:** Download `SpoolPilot-StreamDeck-v8.3.14.streamDeckPlugin` from GitHub Releases (or build it locally via `python integrations/streamdeck/build_plugin.py`) and **double-click** the file to install it directly into the Elgato Stream Deck app.
- **Live WebSocket + LAN Support:** Connects to `http://127.0.0.1:8090` by default (with automatic localhost fallback on `:8765` and user-configurable LAN URLs in the dark-themed Property Inspector).

<p align="center">
  <img src="docs/screenshots/05_streamdeck_showcase.png" alt="SpoolPilot v8.1 — Official Elgato Stream Deck & Stream Deck+ Plugin (Live 144x144 SVG Keys, Touch Strip & Property Inspector)" width="100%" />
</p>

| Action | Controllers | Keypad Behavior (`144×144` Dynamic SVG) | Stream Deck+ Encoder & Touch Strip |
| :--- | :---: | :--- | :--- |
| **1. Print Progress & ETA** (`com.spoolpilot.progress`) | `Keypad` + `Encoder` | Circular progress ring, `%`, remaining ETA, layer (`L 142/210`), and **flashing red `🚨 AI ALERT`** if Spaghetti Guard triggers. Press opens SpoolPilot Dashboard. | Wide `$B1` progress bar with job name, `%`, and ETA; **tap Touch Strip** for an instant AI Spaghetti Guard check; **push dial** opens Dashboard. |
| **2. Nozzle & Bed Temps** (`com.spoolpilot.temps`) | `Keypad` + `Encoder` | Live Nozzle & Bed actual/target `°C` with thermal state colors (gray idle, amber heating, green printing, blue cooling). | Dual `200×100` LCD thermal card + LED pill; **dial press** toggles Chamber LED ON/OFF. |
| **3. Spool / AMS Slot** (`com.spoolpilot.spool`) | `Keypad` + `Encoder` | Tints ring & header with the **exact filament hex color**, material (`PLA`, `PETG`, `ASA`), remaining grams, and **`⚠️ LOW <100g`** alert badge. | **Rotate dial** to cycle smoothly through `AMS Slot 1 → 2 → 3 → 4 → Active Spool` live on the Touch Strip! |
| **4. Chamber LED** (`com.spoolpilot.led`) | `Keypad` | 1-click ON/OFF toggle with live lit/unlit bulb SVG indicator. | — |
| **5. Safe Pause / Resume** (`com.spoolpilot.pause`) | `Keypad` | Accidental-press protection: **hold `≥ 1.2 s`** (configurable `0.6–3.0 s` in Property Inspector) with a live visual confirmation ring before Pause/Resume is sent. | — |
| **6. AI Spaghetti Guard** (`com.spoolpilot.aiguard`) | `Keypad` | Shows latest Gemini 3 Vision / CV status (`OK`, `WARN`, `ALERT`) & anomaly `%`. 1-click triggers `POST /api/ai-guard/inspect`. | — |

---

## 📱 3 Seamless Android Companion Modes & 1-Scan QR Pairing

`SpoolPilot-v8.1.1.apk` pairs in 1 scan from the PC topbar (`📱 Pair Phone QR`), supports offline `.json` backup export/import (`PC ↔ Android`), and switches automatically between three network modes:
1. 🏠 **Home Wi-Fi LAN (`http://192.168.x.x:8090`)** — Sub-second sync with your PC Command Center, live Moonraker/PrusaLink/OctoPrint/Bambu telemetry, NFC/QR spool scanning, kitchen-scale weighing, and 1-tap send to PC Slicer Queue.
2. 🛡️ **Optional Tailscale VPN (`http://100.x.y.z:8090`)** — Full remote access to your home PC and AI Spaghetti Guard snapshots over 4G/5G without opening router ports.
3. 🌍 **Standalone 4G/5G LTE** — Direct Bambu Cloud & TLS MQTT telemetry via built-in Cloudflare/Google DNS-over-HTTPS (`1.1.1.1` / `8.8.8.8`), offline operation queue (`pending_ops`), and 200+ personalized model recommendations on the go.

---

## 🚀 Quick Start (From Source)

```powershell
# 1. Create a Python 3.11+ virtual environment and install dependencies
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 2. Start the local Web Command Center (http://localhost:8090)
.\.venv\Scripts\python.exe run_server.py

# OR launch the native Windows 11 Desktop App (System Tray + Always-on-Top Mini-HUD):
.\.venv\Scripts\python.exe desktop_app.py
```

> **Upgrading from BambuSpool v7.x?** SpoolPilot v8.0 automatically detects and migrates your existing `data/bambuspool.db` (preserving all spools, print history, Bambu Cloud Filament Manager links, API keys, and saved language preference).

---

## 📦 Building Release Binaries (`Stream Deck` + `APK` + `Portable EXE` + `Windows Setup`)

```powershell
# 1. Build & validate Elgato Stream Deck Plugin -> dist\SpoolPilot-StreamDeck-v8.1.0.streamDeckPlugin
.\.venv\Scripts\python.exe .\integrations\streamdeck\build_plugin.py

# 2. Build & sign clean Android Companion APK -> dist\SpoolPilot-v8.0.0.apk
.\build_apk.ps1

# 3. Build Windows 11 Portable App -> dist\SpoolPilot\SpoolPilot.exe
.\.venv\Scripts\pyinstaller.exe --noconfirm .\build\SpoolPilot.spec

# 4. Build Windows Installer (Inno Setup 6) -> dist\SpoolPilot_Setup_v8.1.0.exe
iscc .\installer.iss
```

Run the automated multi-vendor mock server & regression test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 🔒 Privacy & Security Architecture

- **100% Local-First:** All databases (`*.db`), cloud tokens, LAN access codes, API keys, camera snapshots, and signing keystores (`*.keystore`) are gitignored and enforced by CI security gates (`.github/workflows/ci.yml`).
- **Sanitized APK Verification:** `build_apk.ps1` and `Publikuj-Na-GitHub.ps1` inspect `assets/www/seed_bundle.json` inside `dist/SpoolPilot-v8.0.0.apk` to guarantee zero private credentials or IPs are ever bundled in release builds.

---

## 📚 Documentation

- 🇵🇱 **[Polish Overview — README_PL.md](README_PL.md)**
- 📖 **[Comprehensive Technical & User Documentation (PL)](docs/DOKUMENTACJA_PL.md)**
- 🐙 **[GitHub Release & Publishing Guide (PL)](docs/INSTRUKCJA_GITHUB.md)**
