# 🟢 SpoolPilot v8.4.5 — Universal Multi-Vendor 3D Printer & Filament Command Center

> 🌐 **Languages & Docs:** **🇬🇧 English (Default)** | 🇵🇱 **[Polski Przewodnik (README_PL.md)](README_PL.md)** | 📋 **[Changelog (EN)](CHANGELOG.md)** | 📋 **[Historia zmian (PL)](CHANGELOG_PL.md)** | 🗺️ **[Roadmap](ROADMAP.md)** | 📖 **[Pełna Dokumentacja PL](docs/DOKUMENTACJA_PL.md)**

[![Stable Release](https://img.shields.io/badge/stable-v8.4.5-00ae42?style=for-the-badge)](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest)
[![Alpha Channel](https://img.shields.io/badge/alpha-rolling-f59e0b?style=for-the-badge)](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/alpha-latest)
[![Platform](https://img.shields.io/badge/platform-Windows%2011%20%7C%20Android%20%7C%20Stream%20Deck%20%7C%20Web-0ea5e9?style=for-the-badge)](#elgato-stream-deck-plugin)
[![Drivers](https://img.shields.io/badge/Drivers-Bambu%20Lab%20%E2%80%A2%20Moonraker%20%E2%80%A2%20PrusaLink%20%E2%80%A2%20OctoPrint-22c55e?style=for-the-badge)](#supported-printers--protocols-compatibility-matrix)
[![License: MIT](https://img.shields.io/badge/License-MIT-64748b?style=for-the-badge)](LICENSE)

**SpoolPilot** (formerly *BambuSpool*) is an open-source, local-first **Universal 3D Printing & Filament Command Center** for **Windows 11**, **Web**, **Android**, and **Elgato Stream Deck**.

### 📥 Downloads (Stable & Alpha)
- **Stable (`v8.4.5` — recommended):** [Download latest release](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest) — `SpoolPilot_Setup_v8.4.5.exe` (Windows), `SpoolPilot-v8.4.5.apk` (Android), `SpoolPilot-StreamDeck-v8.4.5.streamDeckPlugin` (Stream Deck).
- **Alpha (rolling pre-release):** [Download `alpha-latest`](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/alpha-latest) — experimental builds from `auto-alpha`. Switch between Stable and Alpha anytime inside **Settings → Updates**.

### ✨ Highlights in v8.4.5
- **G-code Studio v8.4.5 Power Suite (PC + Offline Android):** Adds 6 major additive tools alongside the 97 presets, 124 nozzle profiles (0.2–0.8 mm), 27 tuned filaments, 12 M1006 melodies, and 5 Wizard templates: **Calibration Tower Suite** (PA K-Factor, Flow %, Speed %, Fan % with Z-height ruler tables), **Deep G-code Layer X-Ray & Safety Inspector** (SVG thermal/fan/speed charts + 10 hardware safety checks), **Multi-Layer Event Planner** (multiple pauses, M600 swaps, beeps, temp/speed/fan triggers), **Custom M1006 Melody Composer & RTTTL Importer** (100% offline Web Audio preview), **Live Factory-vs-Custom Diff View** in Wizard + **Profile Diff**, and a searchable offline **Bambu Lab G-code Cheat Sheet**.
- **Full Windows PC & Android Settings / Feature Parity + Workshop Themes:** Live Dashboard camera viewer, Chamber LED toggle, 4-speed selector, `🧼 Washed PEI` reminder threshold, Maintenance lead-time alerts, AMS Humidity alert threshold, saved Quote Calculator defaults (Margin/VAT/Waste/Risk), New Spool tare & diameter defaults, Auto-Archive empty spools, °C/°F temperature unit, and **Workshop Themes (`Dark` / `OLED Pure Black` / `Light`) + Compact Density** on both Windows and Android.
- **1-Click Smart 0g Auto-Refill, AMS Dryer Feed Bypass, Virtual RFID & Cloud-Safe Mode:** Seamless automatic spool-change continuity even on Cloud-locked Bambu firmware (`HMS 0500_0500_0001_0007`), reliable Bambu Cloud Filament Manager v2 sync, and bulletproof offline-PC Android persistence.
- **Zero-Double-Deduction G-Code Accounting & Skip-Object Live Tracking:** Reads Bambu/slicer G-code directly to deduct exact extruded grams per spool (including cancelled prints, skipped objects, AMS backup switches, and mid-print swaps), tracks purge/prime-tower waste, and self-calibrates weigh-in drift with outlier-protected EMA smoothing.

<p align="center">
  <img src="docs/screenshots/01_pc_dashboard.png" alt="SpoolPilot — Universal PC Command Center (Live Multi-Vendor Telemetry, Active Spool & AI Spaghetti Guard)" width="100%" />
</p>
<p align="center">
  <img src="docs/screenshots/02_pc_recommendations.png" alt="SpoolPilot — 250+ Personalized 3D Recommendations, Mega-Search 3.0 & Optional RPG MAX" width="49%" />
  <img src="docs/screenshots/03_pc_spools_qr.png" alt="SpoolPilot — Spool Inventory, 30-Day Burn-Rate Forecast, Kitchen-Scale Weighing & QR/NFC Labels" width="49%" />
</p>
<p align="center">
  <img src="docs/screenshots/04_android_pilot_showcase.png" alt="SpoolPilot Android Companion — Live Telemetry, Mounted Spool Selector, 200+ Ideas & NFC Spools" width="100%" />
</p>

*(All screenshots above are captured from an isolated, sanitized English demo database — zero personal credentials or LAN IPs.)*

---

## ⚡ 30-Second Printer Setup Guide

Open **Settings → + Add Printer** and click **🔍 Auto-Scan Local Wi-Fi** (a 2–3 second read-only scan finds Bambu Lab, Klipper/Moonraker, PrusaLink, and OctoPrint printers automatically — click **Use this printer** to autofill IP, port, and model):

1. **Bambu Lab (`A1 Mini / A1 / P1P / P1S / X1C / X1E / H2D`):**
   - On the printer touchscreen open **Settings → WLAN** to note the **IP** and **8-character Access Code** (or click **☁️ Bambu Cloud** for 1-click import).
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

SpoolPilot ships with **45 built-in printer presets** in a **60-Second Add-Printer Wizard** with a live **Test Connection** verifier:

| Ecosystem / Protocol | Driver Badge | Supported Printer Families | Live Telemetry | Pause / Resume / Stop | Spool Tracking & Deduction | AI Spaghetti Guard |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **Bambu Lab** *(LAN TLS MQTT `:8883` + Bambu Cloud)* | `✓ Verified` | `A1 Mini`, `A1`, `P1P`, `P1S`, `X1`, `X1C`, `X1E`, `H2D`, `H2D Laser` | Layers, `%`, Pace-Corrected ETA, Colour Timeline, Nozzle/Bed/Chamber °C, Fans, K-factor, Firmware | ✅ MQTT + 1-Tap Bambu Handy | `AMS Lite`, `AMS`, `AMS 2 Pro`, `AMS HT` (up to 24 slots) + **Cloud Filament Manager v2 Sync** | ✅ Port `6000` JPEG TLS / `322` RTSPS + Auto-LED |
| **Klipper / Moonraker** *(HTTP REST `:7125`)* | `⚡ Beta` | **Creality** (`K1`, `K1C`, `K1 Max`, `K2 Plus`, `Ender-3 V3 KE/Plus/Hi`), **Voron** (`2.4`, `Trident`, `V0.2`), **Elegoo** (`Neptune 4/Pro/Plus/Max`, `Centauri Carbon`), **QIDI** (`Plus4`, `Q1 Pro`, `X-Max 3`), **Anycubic** (`Kobra 3`, `Kobra S1`), **Sovol** (`SV08`), **RatRig** (`V-Core 4`) | `print_stats`, `virtual_sdcard`, `display_status`, `extruder`, `heater_bed`, Layers, ETA, `filament_used` (mm) | ✅ `/printer/print/pause`, `resume`, `cancel` | **1-Click Mounted Spool** + exact `mm → grams` deduction on finish *or* cancel | ✅ Crowsnest / MJPEG `/webcam/?action=snapshot` |
| **PrusaLink** *(HTTP REST `:80` • `X-Api-Key` & Digest Auth)* | `🟠 Beta` | **Prusa Research** (`MK4`, `MK4S`, `Core One`, `XL`, `MINI+`, `MK3.5`) | `/api/v1/status` & `/api/v1/job` (`%`, ETA, Nozzle/Bed °C, Job Name) | ✅ `/api/v1/job` (`PAUSE`, `RESUME`, `STOP`) | **1-Click Mounted Spool** + automatic gram deduction | ✅ Custom HTTP snapshot URL |
| **OctoPrint** *(HTTP REST `:80` / `:5000` • `X-Api-Key`)* | `🐙 Beta` | **Creality** (`Ender-3`, `Ender-3 V2/S1`, `CR-10`), **Anycubic** (`Kobra`, `Vyper`), **Artillery** (`Sidewinder`), Generic **Marlin** | `/api/job` & `/api/printer` (`%`, ETA, Tool0/Bed °C, `filament.tool0.length`) | ✅ `/api/job` (`pause`, `resume`, `cancel`) | **1-Click Mounted Spool** + exact `mm → grams` deduction on finish *or* cancel | ✅ OctoPrint `/webcam/?action=snapshot` |

---

## ✨ Core Features

### 1. Bulletproof Multi-Vendor Spool Inventory & Filament Accounting
- **Zero-Double-Deduction Sync & G-Code Parsing:** Single gram ledger, hard-ID matching (`cloud_spool_id`, `RFID`, `spoolman_id`, `client_uuid`), real AMS tray-mapping detection, per-layer deduction on cancelled prints & skipped objects, AMS backup-spool splitting, and **✏️ Correct usage** delta editing in History.
- **Exact `1.75 mm` Volume × Density Deduction:** Converts extruded length (`mm`) to net grams (`PLA 1.24`, `PETG 1.27`, `ABS 1.04`, `ASA 1.07`, `TPU 1.21`, `PA/Nylon 1.14`, `PC 1.20 g/cm³`) for Klipper, PrusaLink, and OctoPrint printers.
- **Kitchen-Scale Weighing, Quick Net-Weight Edit, Dryer Timer & QR/NFC:** Built-in catalog of **638 filament colours** and **91 empty-spool tare weights**, AI Spool Label Scanner (Gemini 3 Flash — works on PC and standalone Android 4G/5G), filament drying countdown timer, per-spool calibration (`K`, flow, temps), and printable QR / NTAG213–215 NFC tags.
- **`.3mf` Pre-Flight Check & Spoolman Importer:** Verify multi-colour `.3mf` filament stock before slicing and import existing inventories from **Spoolman** (Live URL, `.json`, `.csv`).

### 2. Universal Slicer Bridge (`Bambu Studio` • `OrcaSlicer` • `PrusaSlicer` • `Creality Print`)
- **Auto-Detection & 1-Click Launch:** Detects installed slicers on Windows and opens `.3mf`, `.stl`, `.step`, or multi-model plates directly.
- **Independent Preset Export & Cloud Weight Sync:** Exports spool presets (material, colour hex, temperatures, flow/K calibration, cost/kg) to **Bambu Studio**, **OrcaSlicer**, **Creality Print**, and **PrusaSlicer** independently from Bambu Cloud Filament Manager weight sync.

### 3. Universal AI Spaghetti Guard (Gemini 3 Flash Vision + Local CV v2)
- Pulls live camera snapshots across Bambu TLS `:6000` / RTSPS `:322` (with automatic chamber LED toggle) as well as Moonraker Crowsnest, PrusaLink, and OctoPrint webcams.
- Combines **zero-cost local edge-chaos computer vision (`cv_v2`)** with **Google Gemini Vision** and an optional **Auto-Pause Safety Fuse (`≥85%` confidence)**.

### 4. Mega-Search 3.0, Dynamic Bed-Fit & Optional RPG MAX
- **6 Live 3D Model Engines in Parallel:** Searches **MakerWorld**, **Printables**, **Thangs 3D**, **MyMiniFactory**, **GitHub / NASA 3D**, and **Smithsonian CC0** — with **48 categories**, **24 PRO filters**, **28 Smart Sort modes**, and **260+ curated Blueprints**.
- **Dynamic Printer Bed-Fit:** Checks model dimensions against your active printer's build volume (`180³` A1 Mini, `220×220×250` K1C, `250×210×220` Prusa MK4S, `350³` Voron 2.4 / K2 Plus, etc.).
- **Optional RPG Gamification MAX:** Ranks, Skill Trees, Challenges, and Weekly Bosses — toggleable with 1 click in Settings for a pure pro-workshop interface.

### 5. Print Pricing, Waste Analytics, Smart Plugs & Verified Backups
- **Fair Day/Night Energy & Commercial Quotes:** Calculates material + purge waste + proportional day/night electricity (`kWh`) + machine wear + labor + failure buffer, exports printable **A4/PDF Client Quotes**, tracks **Printer ROI**, and supports **Tuya / Shelly / Tapo** smart plugs with night auto-off.
- **100% Local SQLite Ownership:** Automatic `.zip` backups (`SHA-256` verified) to local folders, **Google Drive**, **OneDrive**, **Dropbox**, **MEGA**, or **WebDAV**, plus formula-safe UTF-8 BOM **Excel CSV** exports.
- **6 Instant UI Languages:** **English (`EN` — Default)**, Polish (`PL`), German (`DE`), Spanish (`ES`), French (`FR`), and Czech (`CS`).

---

## 🎛️ Elgato Stream Deck Plugin

SpoolPilot includes an official **Elgato Stream Deck SDK v2 plugin (`com.spoolpilot.sdPlugin`)** for **Windows & macOS** supporting Stream Deck **Mini**, **MK.2**, **XL**, **Neo**, **Stream Deck+ (Encoders & Touch Strip)**, **Mobile**, and **Pedal**:
- **1-Second Installation:** Download `SpoolPilot-StreamDeck-v8.4.5.streamDeckPlugin` from [GitHub Releases](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest) (or run `python integrations/streamdeck/build_plugin.py`) and double-click it.
- **Live WebSocket + LAN Support:** Connects to `http://127.0.0.1:8090` by default (with configurable LAN URLs in Property Inspector).

<p align="center">
  <img src="docs/screenshots/05_streamdeck_showcase.png" alt="SpoolPilot — Official Elgato Stream Deck & Stream Deck+ Plugin (Live 144x144 SVG Keys, Touch Strip & Property Inspector)" width="100%" />
</p>

| Action | Controllers | Keypad Behavior (`144×144` Dynamic SVG) | Stream Deck+ Encoder & Touch Strip |
| :--- | :---: | :--- | :--- |
| **1. Print Progress & ETA** (`com.spoolpilot.progress`) | `Keypad` + `Encoder` | Circular progress ring, `%`, ETA, layer (`L 142/210`), and flashing `🚨 AI ALERT` on Spaghetti Guard trigger. | Wide `$B1` progress bar; **tap Touch Strip** for instant AI Guard scan; **push dial** opens Dashboard. |
| **2. Nozzle & Bed Temps** (`com.spoolpilot.temps`) | `Keypad` + `Encoder` | Live Nozzle & Bed actual/target `°C` with thermal state colours. | Dual `200×100` LCD thermal card + LED pill; **dial press** toggles Chamber LED. |
| **3. Spool / AMS Slot** (`com.spoolpilot.spool`) | `Keypad` + `Encoder` | Exact filament hex colour, material, remaining grams, and `⚠️ LOW <100g` badge. | **Rotate dial** to cycle `AMS Slot 1 → 2 → 3 → 4 → Active Spool` live. |
| **4. Chamber LED** (`com.spoolpilot.led`) | `Keypad` | 1-click ON/OFF toggle with live bulb SVG indicator. | — |
| **5. Safe Pause / Resume** (`com.spoolpilot.pause`) | `Keypad` | Accidental-press protection: **hold `≥ 1.2 s`** (configurable `0.6–3.0 s`). | — |
| **6. AI Spaghetti Guard** (`com.spoolpilot.aiguard`) | `Keypad` | Shows latest Vision / CV status (`OK`, `WARN`, `ALERT`) and triggers `POST /api/ai-guard/inspect`. | — |

---

## 📱 Android Companion App (`120 Hz` • 4 Home-Screen Widgets • 1-Scan QR Pairing)

`SpoolPilot-v8.4.5.apk` pairs in 1 scan from the PC topbar (`Tools → 📱 Pair Phone`), updates directly inside the app (permanent release signing key), includes **4 home-screen widgets**, and switches seamlessly between three network modes:
1. 🏠 **Home Wi-Fi LAN (`http://192.168.x.x:8090`)** — Sub-second PC sync, live telemetry across Bambu / Klipper / PrusaLink / OctoPrint, NFC/QR spool scanning, kitchen-scale weighing, shopping list, and offline statistics.
2. 🛡️ **Optional Tailscale VPN (`http://100.x.y.z:8090`)** — Full remote access to your home PC and camera snapshots over 4G/5G without opening router ports.
3. 🌍 **Standalone 4G/5G LTE** — Direct Bambu Cloud & TLS MQTT telemetry with Background Watch, lock-screen progress & colour-change notifications, offline operation queue, and AI label scanning on the go.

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

---

## 📦 Building Release Binaries (`Stream Deck` + `APK` + `Windows Setup`)

```powershell
# 1. Build & validate Elgato Stream Deck Plugin -> dist\SpoolPilot-StreamDeck-v8.4.5.streamDeckPlugin
.\.venv\Scripts\python.exe .\integrations\streamdeck\build_plugin.py

# 2. Build & sign clean Android Companion APK -> dist\SpoolPilot-v8.4.5.apk
.\build_apk.ps1

# 3. Build Windows 11 Portable App -> dist\SpoolPilot\SpoolPilot.exe
.\.venv\Scripts\pyinstaller.exe --noconfirm .\build\SpoolPilot.spec

# 4. Build Windows Installer (Inno Setup 6) -> dist\SpoolPilot_Setup_v8.4.5.exe
iscc .\installer.iss
```

Run the automated test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 🔒 Privacy & Security Architecture

- **100% Local-First:** All databases (`*.db`), cloud tokens, LAN access codes, API keys, camera snapshots, and signing keystores (`*.keystore`) are gitignored and enforced by CI security gates (`.github/workflows/ci.yml`).
- **Hardened Auto-Updater & CORS:** Accepts release installers exclusively from this repository with SHA-256 verification, restricts cross-origin API access to localhost / LAN / Tailscale / Android WebView, and verifies TLS certificates on Bambu Cloud requests.
- **Sanitized APK Verification:** Cloud and local APK builds strip all private credentials and IPs before packaging.

---

## 📚 Documentation

- 🇵🇱 **[Polski Przewodnik — README_PL.md](README_PL.md)**
- 📋 **[Full Changelog (English) — CHANGELOG.md](CHANGELOG.md)**
- 📋 **[Pełna Historia Zmian (Polski) — CHANGELOG_PL.md](CHANGELOG_PL.md)**
- 🗺️ **[Roadmap — ROADMAP.md](ROADMAP.md)**
- 🤝 **[Contributing Guide — CONTRIBUTING.md](CONTRIBUTING.md)**
- 🔒 **[Security Policy — SECURITY.md](SECURITY.md)**
- 📖 **[Comprehensive Technical Documentation (PL)](docs/DOKUMENTACJA_PL.md)**
- 🐙 **[GitHub Release & Publishing Guide (PL)](docs/INSTRUKCJA_GITHUB.md)**
