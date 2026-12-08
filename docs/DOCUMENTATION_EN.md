# SpoolPilot v8.4.7 — Complete Documentation (English)

> **Offline Printable PDF Manuals:**
> - English PDF: [`docs/SpoolPilot_Manual_PC_Windows_EN.pdf`](SpoolPilot_Manual_PC_Windows_EN.pdf) (also served inside SpoolPilot at `/docs/manual_en.pdf`)
> - Polish PDF: [`docs/SpoolPilot_Instrukcja_PC_Windows.pdf`](SpoolPilot_Instrukcja_PC_Windows.pdf) (also served at `/docs/manual_pl.pdf`)
> - Polish Markdown: [`docs/DOKUMENTACJA_PL.md`](DOKUMENTACJA_PL.md)

---

## 1. Overview & Architecture
SpoolPilot is a **100% local, privacy-first** 3D Printer & Filament Command Center for Windows PC, Android, and Elgato Stream Deck. It tracks spools, deducts exact grams automatically, manages multi-vendor fleets, builds safe Bambu Studio G-code & nozzle profiles, protects prints with AI Spaghetti Guard, and integrates Wi-Fi Smart Plugs — with zero cloud lock-in and zero telemetry.

## 2. Multi-Vendor Printer Fleet
- **Bambu Lab (Verified):** A1 mini, A1, P1P, P1S, X1C, X1E, H2D (dual-nozzle aware) via LAN TLS MQTT (8883) + FTPS (990) + optional Bambu Cloud Token.
- **Klipper / Moonraker:** Voron, Creality K1/K2, Sovol, Elegoo via HTTP API (7125).
- **PrusaLink:** MK4/MK4S, XL, CORE One, MINI+ via Digest Auth / `X-Api-Key`.
- **OctoPrint:** Any Marlin/RepRap printer via REST API + Application Key.
- **Auto-Discovery:** 1-click LAN subnet scanner (SSRF-hardened).

## 3. Live Dashboard & AMS Color-Change Timeline
- Live temperatures for Nozzle 1, Nozzle 2, Bed, and Chamber with real-time `°C` / `°F` switching, Fan %, Progress %, Layer counter, ETA clock, Pause/Resume/Stop, Speed profiles (Silent/Normal/Sport/Ludicrous), Chamber Light, and LAN Camera viewer.
- **Live AMS Color-Change Timeline (`next_color_change`):** Parses `M73 R` + toolchanges (`T0–T15`) from the active `.3mf`, resolves `ams_mapping` to physical trays (`A1–D4`), collapses consecutive same-tray swaps, dynamically scales countdowns by live printer pace, and shows both a color-segmented progress bar and an expandable upcoming swap schedule (supporting >300-swap marathon prints without truncation) on **both PC and Android**.

## 4. AMS, Virtual RFID, Dryer Feed Bypass & Smart Auto-Refill
- **1-Click Virtual RFID + K-Factor Push:** Push filament type, nozzle temp range, color hex, and calibrated Pressure Advance K-Factor for any third-party spool.
- **Dryer Feed Bypass (`🔌`):** Print directly from an external filament dryer into an AMS inlet while maintaining accurate gram accounting and PC↔Android sync.
- **Smart 0 g Auto-Refill & Spool-Finisher 3MF:** Pair backup spools (`filam_bak`) for zero-pause depletion and burn down remnant rolls cleanly.
- **AMS High Humidity Alerts:** Monitors enclosed AMS / AMS 2 Pro / AMS HT units (excluding open AMS Lite) against `ams_humidity_alert_pct` with 6h cooldown & 5% hysteresis.

## 5. Spool Inventory, Scale, QR/NFC, AI Label Scanner, Drying & Spoolman
- Full spool inventory with custom defaults (`default_spool_tare_g`, `default_filament_diameter_mm`), **Kitchen Scale** gross-weight deduction, **Printable QR/NFC Labels**, **AI Spool Label Scanner** (Gemini Vision on PC & Android 4G/5G), **Active Filament Drying** timers with offline early-stop reconciliation, **Auto-Archive Empty Spools** (`auto_archive_empty_g`), **Burn-Rate Forecasting & Smart Shopping List**, and **1-Click Spoolman Import**.

## 6. Print History, 3D Model Library, Pre-Flight, Quotes, Orders & Maintenance
- Automatic & manual print history with filament + electricity cost tracking, finish-spool self-learning, and **4-way Zero-Double-Deduction sync**.
- **3D Model Library** (`.3mf`/`.gcode.3mf`/`.stl`/`.step`), **Multi-Color `.3mf` Pre-Flight Check**, and **Universal Slicer Bridge** (Bambu Studio / OrcaSlicer / PrusaSlicer).
- **Quote Calculator** (with saved margin/VAT/waste/risk defaults), **Client Orders**, **Print Queue**, and **Printer ROI %** tracker.
- **Maintenance Schedule** (`maintenance_warn_before_hours` + automated daily reminders), **PEI Wash Reminder** (`pei_wash_interval_prints`), 365-day activity heatmap, and optional **3D Printing RPG / Smart Blueprints**.

## 7. AI Spaghetti Guard & Wi-Fi Smart Plugs
- **AI Spaghetti Guard:** Local CV Sobel anomaly detection + optional Gemini Vision confirmation, auto-pause, and instant alerts.
- **Smart Plugs (Shelly, Tasmota, TP-Link Kasa/Tapo, Tuya):** Live Wattage/kWh metering + **Safe Night Auto-Off** (waits until nozzle & bed cool safely with `math.isfinite()` protection against corrupt/NaN telemetry).

## 8. G-code Studio v8.4.7 Power Suite (98 Presets • 124 Nozzle Profiles • 27 Filaments)
- **❄️⚡ Hybrid Dual-Mode Bed Cooling (G-code Wizard + Live LAN MQTT Together!) & A1/A1 mini Passive Cooldown:**
  - *G-code Wizard (`wait_bed_cool`):* Injects Cloud-Safe timed fan cooling (`M140 S0`, `M104 S0`, `M106 P1 S255`, `G4 S...`, `M106 P1 S0` — **zero `M190 R`!**) into `machine_end_gcode`. Runs **100% autonomously even in Cloud-Safe mode or when PC & phone are OFF**.
  - *Live LAN MQTT (Settings `Keep cooling fan ON until bed cools` / Wizard `cool_park_center`):* Closed-loop real thermistor monitoring via LAN MQTT until `bed_temp <= bed_cooled_temp_c`, auto-stopping fans, parking, `M18`, and alerting you.
  - *Hybrid Dual-Mode (Enable BOTH simultaneously in Wizard!):* In Cloud-Safe or PC OFF, the printer completes the autonomous G-code overhead timer and parks cleanly; in Full LAN Developer Mode + PC ON, if bed temp is still above target °C after the G-code timer, LAN MQTT smoothly re-enters +10 mm above the part, sweeps to the exact real thermistor °C, then parks and notifies you!
  - *Why A1 / A1 mini uses "silent passive cooldown":* A1 / A1 mini have only a single head-mounted fan (`P1`, no side Aux/Chamber fan). Passive watch (natural cooling + thermistor alert) is used only when a ceiling-tall model (`>175 mm` A1 mini / `>251 mm` A1) leaves no overhead room so `P1` isn't blown noisily over the side wiper, or when Cloud-Safe blocks MQTT `M106` writes (baked-in G-code cooling still runs normally!).
- **Mode Compatibility Matrix (Built Into Both PC & Android Apps) & 100% Android Settings Parity (`111 / 111`):**
  - Clickable live MQTT Mode Badge on PC & Android Live headers (`🛡️ Cloud-Safe`, `⚠️ Auto Auth FW`, `🔓 Full LAN Developer Mode`, `✅ Auto LAN`) opens an interactive feature matrix showing what works in every mode (`ledctrl` LED, telemetry, color timeline, camera, AI Guard alerts, full G-code Studio, Hybrid Cooling, Spool-Finisher `.3mf`, Smart Plugs, Backups & all `111 / 111` settings work in Cloud-Safe; remote Pause/Stop/Speed/manual MQTT fan/AI auto-pause require Full LAN Developer Mode).
- **Full-Speed Tree Support Anti-Knock (Built Into Every Profile, 0% Slowdown!):**
  - **All 124 Nozzle Process Profiles (119/119 non-vase across 0.2 / 0.4 / 0.6 / 0.8 mm)** ship with built-in `Tree Strong`, **2 wall loops**, nozzle-matched branch diameter (2 / 2.8–3 / 3.5 / 4 mm), 6° flare, 6–8 mm tree brim, non-crossing infill (`gyroid`/`crosshatch`), `reduce_crossing_wall=1`, 2 interface layers & clean top Z-distance — with **zero print/travel speed slowdown**!
  - **All 27 Filament Profiles** include built-in full-speed **Spiral Lift Z-Hop** (`0.5–0.6 mm`, `0.4 mm Slope Lift` on soft TPU).
  - **1-Click `.3mf` Preset** (`🌲 Tree Support Anti-Knock — Full Speed`) + **Guide #53** + **Print Doctor #13** (PC & Android, EN + PL).
- **Live MQTT Control Mode Badge & Zero-Conflict Bed Cooling:**
  - Clickable mode badge on both PC & Android Live headers (`🛡️ Cloud-Safe`, `🔓 Full LAN Developer Mode`, `✅ Auto LAN`) + automatic cooperation between G-code Studio timed cooling and Settings `Keep cooling fan ON until bed cools`.
- **Power Tools (PC + Android Parity):**
  - **Calibration Tower Suite** (PA K / Flow / Speed / Fan + Temp on `.3mf`, `.gcode.3mf`, `.gcode`) with Z-ruler table.
  - **Deep Layer X-Ray & 10-Rule Hardware Safety Inspector** with 4 inline SVG sparklines.
  - **Multi-Layer Event Planner** (Layer `#` / `Z mm` pauses, M600 swaps, beeps, temp/speed/fan on `.3mf`, `.gcode.3mf`, `.gcode`).
  - **Custom M1006 Melody Composer & RTTTL Importer** (100% offline on Android too) + **🧙 Send to Wizard End G-code**.
  - **100% Offline Service Utility Macros** (Cold-Pull, Heat-Soak, Safe Nozzle Swap, Color-Flush Purge).
  - **Profile Manager** with **⚖️ Compare 2** JSON Diff, Live Wizard Factory Diff, Duplicate Cleaner, ZIP Import/Export, and **Searchable Bambu Lab G-code Cheat Sheet**.

## 9. All 4 Power & Connectivity Topologies (PC/Android ON & OFF)
| Topology | Behavior | Consistency |
|---|---|---|
| **PC ON + Android ON** | PC polls LAN MQTT + FTPS `.3mf`; Android syncs live state & history over LAN. | Atomic single spool deduction; full 2-way sync. |
| **PC OFF + Android ON** | Android runs Direct LAN MQTT / Cloud, widgets, drying & RFID standalone. | PC merges history on boot with Zero Double-Deduction. |
| **PC ON + Android OFF** | PC tray daemon logs prints, auto-archives, runs Night Auto-Off & push alerts. | Android pulls full bundle when reopened. |
| **PC OFF + Android OFF** | Printer runs solo from SD / Bambu Handy / Cloud. | **Cloud Catch-Up** reconciles missed `task_id` prints once on next launch! |

## 10. What's New in v8.4.7 — Precision Filament Accounting v2, Spool-Finisher Auto-Import & Clean Calm UI
- **Spool-Finisher `.gcode.3mf` Auto-Import (PC + Android):** Automatically discovers sliced `.gcode.3mf` files from active FTPS print cache, 3D Library, Downloads, and Bambu/OrcaSlicer cache (skipping unsliced `.3mf` and already-built `*_SpoolFinisher.gcode.3mf`). Includes 1-click **⚡ Auto-Import & Analyze**, **📡 Pull from Printer (FTPS)**, multi-AMS slot syntax (`0:0`, `1:2`), recalculated `.md5`, and automatic saving of the output to the 3D Library.
- **Precision Filament Accounting Engine v2 (Zero Double-Counting):**
  1. **Dynamic G-code Startup Overhead + M983 Flow Cal Detection:** Replaces flat `1.5 g` with real pre-layer-1 extrusion (~`0.35 g` on Turbo Start / Poop Saver vs ~`2.3–2.5 g` on stock start with `M983` / `stg_cur == 8`). Flat fallback applies ONLY when `.gcode.3mf` is unavailable — never both.
  2. **Idle Manual Load / Purge (`stg_cur == 24`):** Deducts configurable purge waste (default `1.0 g`) from the active AMS/External tray strictly outside active prints (12 s debounce, Dryer Feed aware).
  3. **Spool-vs-Slicer Density Correction & Per-Material EMA Calibration:** Corrects density mismatch (e.g. PLA Matte `1.32` vs Generic PLA `1.24 g/cm³` = `+6.45%`) and calibrates waste `%` independently per material family (`PLA`, `PLA MATTE`, `PETG`, `TPU`, clamped `0–6%`, `>12–15%` outlier rejection).
  4. **Dedicated AMS Color-Change Micro-Waste (`ams_change_waste_g`, default `0.10 g/swap`):** Separates print `%` multiplier from per-swap micro-waste (layer-exact on cancelled prints).
  5. **Individual Spool Tare from Weighing a New Full Spool (1000 g):** 1-click exact tare calibration (`1258 g − 1000 g = 258 g`) on PC & Android for `±1 g` kitchen-scale accuracy.
  6. **On-Demand Archived-Spools Calibration Preview (`≥500 g` used, `1–80 g` residual, `≤12%` drift):** Read-only preview + opt-in apply for future prints only (zero retroactive mutations).
- **Modern Calm UI Overhaul (PC + Android):** Synced **✨ Clean Mode** vs **🛠️ Expert Mode**, 1-glance Live header, hidden 0% progress bar on idle, compact 1-row AI Guard, max 3 primary actions + collapsible `⋯ More`, segmented AMS Swap tool tabs, and Settings smart search that auto-expands & highlights matching accordions (100% of features preserved).

## 11. Themes, Languages, Alerts, Stream Deck & Auto-Updater
- **Themes & Density:** Dark Slate, OLED Pure Black, Workshop Light + Comfortable/Compact density + live `°C`/`°F` + 6 languages (`EN/PL/DE/ES/FR/CS`).
- **Notifications:** Windows Toast, `ntfy.sh`, Discord webhooks, Quiet Hours (`HH:MM–HH:MM`).
- **Ecosystem:** Android app with 4 Home-Screen Widgets + QR Pairing, Elgato Stream Deck SDK v2 plugin, automatic post-print SQLite backups, and 1-click GitHub Auto-Updater.
