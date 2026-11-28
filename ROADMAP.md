# SpoolPilot Roadmap

Concrete engineering roadmap for SpoolPilot (Desktop, Android Companion, and Stream Deck plugin).

## Shipped — `v8.2.0` (`main`)

- **Multi-Vendor Printer Drivers**: Bambu Lab (LAN MQTT/FTPS + Cloud), Klipper/Moonraker, PrusaLink, and OctoPrint.
- **Spool Inventory & Gram Ledger**: Automatic gram deduction across LAN, Cloud, Android offline queue, and manual weigh-in.
- **`.3mf` Pre-Flight & Slicer Bridge**: Per-slot gram check against loaded AMS/mounted spools with shelf replacement matching; filament preset export to Bambu Studio, OrcaSlicer, Creality Print, and PrusaSlicer.
- **Spoolman Import & AI Tools**: CSV/JSON/live Spoolman import, Gemini label scanner, and AI camera guard.
- **Android Companion & Widgets**: 120 Hz offline-capable mobile app with 4 home-screen widgets and `pending_ops` sync.
- **Stream Deck SDK v2 Plugin**: Live printer/slot controls and status tiles.
- **6-Language Localization**: English, Polish, German, Spanish, French, and Czech.

## Shipped — `auto-alpha` (Cycle 1)

- **Cloud Release Pipeline (`.github/workflows/alpha-release.yml`)**: Automated verification + cloud builds of `SpoolPilot_Setup_alpha.exe`, `SpoolPilot-alpha.apk`, and `SpoolPilot-StreamDeck-alpha.streamDeckPlugin` published to the rolling `alpha-latest` pre-release.
- **In-App Update Channel Switch**: Opt-in `Stable` vs `Alpha` channel selector on PC and Android with strict GitHub release URL allowlisting.
- **Zero-Polish-Leak EN Gate**: Automated headless Chromium DOM audit enforcing zero untranslated Polish strings in English mode across PC and Android.

## Active — `auto-alpha` (Cycle 2: Maker Upgrades)

1. **Dryness Decay & Active Dryer Timer**
   - 3-tier hygroscopic decay defaults: `PA`/`Nylon`/`TPU`/`PVA` (3 days), `PETG`/`ABS`/`ASA`/`PC` (7 days), `PLA` (30 days), with per-spool override.
   - 4-state moisture model (`dry`, `drying`, `soon`, `wet`) with active dryer start/stop endpoints and automatic completion when `drying_until` expires.
   - Non-blocking moisture warnings in `.3mf` Pre-Flight checks.
2. **Per-Spool Calibration Profiles & Slicer Injection**
   - Per-spool `flow_ratio`, `pa_k` (Pressure Advance K-factor), `nozzle_temp`, and `bed_temp` with strict bounds validation (HTTP `422` on invalid/non-finite inputs).
   - Automatic injection into OrcaSlicer, Bambu Studio, Creality Print JSON presets and PrusaSlicer `.ini` bundles.
3. **Purge/Flush & Failed-Print Scrap Waste Analytics**
   - Automatic flush/purge/wipe-tower gram extraction from sliced `.3mf` files.
   - Non-overlapping waste math (`completed_purge_grams + failed_scrap_grams <= total_filament_grams`) and scrap cost tracking in `/api/analytics` and `/api/mobile/bundle`.

## Planned — `v8.4+`

- **Multi-Printer Fleet Matrix**: Compact side-by-side live view for workshops running 2+ networked printers.
- **Android Share Sheet `.3mf` Pre-Flight**: Share `.3mf` files directly from mobile browsers into the SpoolPilot Pre-Flight checker.
- **AMS / Dry-Box Humidity History**: Time-series humidity logging from AMS/HT telemetry to refine moisture decay estimates.
- **Batch Barcode Spool Intake**: Continuous EAN/QR scan mode for rapid shelf stocking.
