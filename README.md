# SpoolPilot v9.0.0 — Focused Bambu Lab Command Center (PC Windows + Android)

> **Local-First Bambu Lab telemetry, precision filament accounting v2, AMS inventory, G-code Studio, 3D model discovery, and native Android Companion — zero subscriptions, zero bloat.**
>
> 📖 **Full Manuals:** [English Manual (DOCUMENTATION_EN.md)](docs/DOCUMENTATION_EN.md) • [Polska Instrukcja (DOKUMENTACJA_PL.md)](docs/DOKUMENTACJA_PL.md) • [Polski README](README_PL.md)

## What's Inside SpoolPilot v9.0.0
- **Bambu Lab Core (8 presets — A1 mini, A1, P1P, P1S, X1C, X1E, H2D, H2D Laser):** LAN MQTT with automatic **Cloud-Safe / Full LAN** detection, Bambu Cloud + Cloud Catch-Up, LAN Auto-Discovery, live camera (TLS 6000 / RTSPS), hybrid PEI bed cooldown, live AMS color-change timeline, LED blink, and post-print photo.
- **Precision Filament Accounting v2 & Inventory:** FTPS `.gcode.3mf` analysis (`dynamic_gcode_overhead` + `M983`), idle manual Load/Purge (`stg_cur==24`), density correction, per-material EMA self-calibration, new 1000 g spool tare calibration, drying timers/logs, Burn-Rate Shopping List, and **Bambuddy** + **Spoolman** importers.
- **G-code Studio (PC + Android Offline):** 81 G-code/3MF presets + Combos (applied cleanly to uploaded files, without conflicting slicer filament/nozzle profile packs), Start/End G-code Wizard + Diff, Profile Manager, Calibration Towers, X-Ray Layer Inspector (10 safety rules), Multi-Layer Event Planner, M1006 Melody Composer + RTTTL, 4 maintenance macros, 25-command cheat sheet, and **53 bilingual 3D guides (EN + PL)**.
- **3D Search, Picks, RPG, Service & Analytics:** 6+1 engine 3D meta-search (opens model links in browser), personalized recommendations, 48 categories, 264 blueprints, RPG MAX, maintenance/runtime hours, PEI wash counter, and 7×4 analytics heatmap.
- **Android Companion (`versionCode 189`):** 1-scan QR pairing, 4 network modes (LAN / Tailscale / 4G-5G Cloud / Offline Direct LAN MQTT), lock-screen progress bar, **4 native home-screen widgets**, 1-tap Bambu Handy launch, SAF backups, and offline G-code Studio.
- **Notifications, Backups & Auto-Updater:** Windows Toast, in-app notifications, `ntfy.sh`, Quiet Hours, SHA-256 atomic `.zip` backups + local cloud folder sync (Documents, Google Drive, OneDrive, Dropbox, MEGA), and GitHub Releases updater (Stable / Alpha).

## Quick Start (Development)
```bash
pip install -r requirements.txt
python run_server.py
```
Open `http://127.0.0.1:8090` (or run `python desktop_app.py` on Windows).
