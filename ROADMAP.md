# SpoolPilot Roadmap

Concrete engineering roadmap for **SpoolPilot** (Windows Desktop, Web UI, Android Companion, G-code Studio, and Elgato Stream Deck SDK v2 plugin).

## Shipped — `v8.4.5` (`main`)

- **Full Windows & Android Settings / Feature Parity:** Complete feature & settings alignment across Windows PC (`desktop_app.py` + Web UI) and Android Companion (including Live Camera, LED, Speed, Stop, PEI Wash reminders, Maintenance lead-time alerts, AMS Humidity alert threshold, Saved Quote Calculator defaults, Spool creation presets, Auto-Archive empty spools, Temperature °C/°F unit, Workshop Themes Dark/OLED/Light & Comfortable/Compact UI density).
- **G-code Studio v8.4.5 Suite (PC + Offline Android):**
  - **97 Presets**, **124 Nozzle Process Profiles (0.2–0.8 mm)**, **27 Tuned Filament Profiles**, **12 M1006 Melodies**, and **5 Wizard Templates**.
  - **Calibration Tower Suite:** Pressure Advance K-Factor (`M900 K`), Flow Rate (`M221 S`), Speed (`M220 S`), and Part Cooling Fan (`M106 P1`) towers with Z-height ruler tables.
  - **Deep G-code Layer X-Ray & Safety Inspector:** Per-layer Nozzle/Bed/Fan/Speed SVG profile charts, 10 hardware safety checks, and toolchange/pause event log.
  - **Multi-Layer Event Planner:** Schedule multiple pauses (`M400 U1`), filament swaps (`M600`), acoustic beeps, or temp/speed/fan changes at arbitrary Layer # or Z mm heights.
  - **Custom M1006 Melody Composer & RTTTL Importer:** Parse classic RTTTL ringtones with live Web Audio preview & instant M1006 export (works 100% offline on Android).
  - **Live Factory-vs-Custom Diff View** in Wizard + **Profile Diff** in Manager + searchable **Bambu Lab G-code Cheat Sheet** (100% offline).
- **Hardened Multi-Vendor Core & Cloud Release Pipeline:**
  - Bambu Lab (LAN TLS MQTT + FTPS + Cloud Filament Manager v2 + Cloud-Safe Mode), Klipper/Moonraker, PrusaLink, and OctoPrint (45 built-in printer presets).
  - Zero-double-deduction G-code gram accounting, Skip Object live tracking, 1-Click Smart 0g Auto-Refill + Dryer Feed Bypass, Virtual RFID, and AI Spaghetti Guard (Gemini Vision + local CV v2).
  - Automated GitHub Actions CI & Cloud Release Factory (Windows `.exe`, signed Android `.apk`, Stream Deck `.streamDeckPlugin`) with cross-file version parity & Zero-Polish-Leak EN Gate.

## Planned — `v8.5+`

- **Multi-Printer Fleet Matrix:** Compact side-by-side live telemetry grid for workshops running 2+ networked printers simultaneously.
- **Android Share Sheet `.3mf` Pre-Flight:** Share `.3mf` files directly from mobile browsers into the SpoolPilot Pre-Flight checker.
- **Batch Barcode Spool Intake:** Continuous EAN/QR scan mode for rapid shelf stocking and inventory audits.
- **Multi-User / Print-Farm Role Profiles:** Optional operator profiles for shared makerspaces and small print farms.
