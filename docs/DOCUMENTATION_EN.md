# SpoolPilot v9.0.0 — Complete User Manual (EN)

> **Release:** `v9.0.0` (Focused Bambu Lab Edition) • **Windows PC (x64)** + **Android Companion (`versionCode 189`)** • **Languages:** English (`EN`) + Polish (`PL`)
>
> 100% verified against production code — covers the streamlined **Bambu Lab** workshop ecosystem and all **85 active settings keys** (`84` in `DEFAULT_SETTINGS` + `cloud_baseline_task_id`).

---

## Key Release Highlights (v9.0.0)

| Component | Current State in v9.0.0 |
| --- | --- |
| **Printers (Bambu Lab)** | **8** presets (A1 mini, A1, P1P, P1S, X1C, X1E, H2D, H2D Laser) + Bambu LAN Auto-Discovery |
| **G-code Studio (PC + Android Offline)** | **81** clean G-code/3MF presets (no conflicting nozzle/filament profiles), **5** Start/End Wizard templates, Profile Manager, Calibration Towers, X-Ray Layer Inspector (10 rules), Multi-Layer Event Planner, **12** M1006 melodies + RTTTL, **4** maintenance macros, **25**-command reference |
| **Knowledge & Discovery** | **53** bilingual 3D guides (EN+PL), 6+1 Engine 3D Meta-Search (opens links in browser), Personalized Recommendations, 48 categories, 264 blueprints, RPG MAX |
| **Settings (PC ↔ Android)** | **85** active settings keys (`79` writable via `PATCH /api/settings` + `6` read-only status keys) |
| **Android Companion** | **4** network modes, Direct LAN MQTT, Lock-screen progress bar, **4** home-screen widgets, full offline G-code Studio |
| **SQLite Schema** | **20** active tables (100% backward-compatible with existing `v8.4.8` databases) |

---

## 1. Local-First Installation & Safe Upgrade from v8.x

- **Local-First Architecture:** FastAPI + SQLite backend runs locally on Windows (`port 8090`) inside the native `desktop_app.py` Edge WebView2 shell with Windows autostart (`start_with_windows`) and a live-progress System Tray icon (`close_to_tray`).
- **Data Directory:** `%LOCALAPPDATA%\SpoolPilotData\bambuspool.db` (overridable via `SPOOLPILOT_DATA_DIR`).
- **Safe Upgrade:** Existing `v8.4.8` user databases open seamlessly with zero destructive migrations — legacy tables and retired setting keys are harmlessly ignored.
- **Release Packages:** `SpoolPilot_Setup_v9.0.0.exe` (Windows x64) and `SpoolPilot-v9.0.0.apk` (Android 8.0+, `versionCode 189`).

---

## 2. QR Pairing (PC ↔ Android) & 4 Network Modes

- Pair PC and Android in one scan via **Tools ▾ → 📱 Pair Phone** (`pc_pair_token`).
- **4 Android Network Modes:** Wi-Fi LAN (PC), Tailscale VPN, 4G/5G Bambu Cloud, and Standalone Offline (Direct LAN MQTT via `MqttHelper.java` + idempotent `/api/mobile/sync-ops` and `/api/mobile/bundle`).
- **Native Android Features:** Persistent lock-screen progress bar (`PrintProgressService`), **4 home-screen widgets** (`MiniPrinterWidget`, `SlimStatusWidget`, `PrinterAppWidget`, `SpoolRackWidget`), 3 launcher shortcuts (`Live`, `Search`, `Spools`), 1-tap Bambu Handy launch, SAF backup picker, and in-app APK updates.

---

## 3. Bambu Lab Core, MQTT Modes, LIVE Dashboard & Bed Cooldown

- **MQTT Modes:** **Auto**, **🛡️ Cloud-Safe (LED + Read)** (zero `HMS 0500_0500_0001_0007` popups with Bambu Cloud), and **🔓 Full LAN (Developer Mode)**.
- **LIVE Dashboard:** Nozzle/dual-nozzle H2D/bed/chamber temperatures (`°C`/`°F`), layers, ETA, active spool with 3-state runout risk margin, live **AMS color-change timeline**, live camera (TLS port 6000 / RTSPS → MJPEG/snapshot), finish LED blink, auto-finish photo, and auto-clear plate.
- **Hybrid PEI Bed Cooldown:** Autonomous G-code cooldown + optional live LAN MQTT fan cooldown (`active_fan_until_bed_cooled`, `bed_cooled_temp_c`, *Cool Bed Now*, thermistor alert).

---

## 4. Spool Inventory, Precision Filament Accounting v2, Drying & Restock

- **Spools, Archive & Refills:** Full inventory management, brand/color catalog, individual tare calibration on new 1000 g spools, cloud tombstones, and reusable empty spool tracking.
- **Precision Filament Accounting v2:** `.gcode.3mf` FTPS analysis (`dynamic_gcode_overhead` + `M983`), idle manual Load/Purge (`stg_cur==24`), density correction, per-AMS-swap waste, EMA self-calibration (global & per-material), and archived spool calibration preview/apply.
- **Drying & Shopping List:** Per-material drying intervals, background dryer timers, 3-day snooze, drying logs, Burn-Rate depletion forecast (`reorder_lead_days`), and 1-tap Shopping List to Stock.
- **Importers:** Read-only **Bambuddy (SQLite)** importer and 1-click **Spoolman** importer.

---

## 5. G-code Studio & 53 Bilingual Guides (PC + Android Offline)

The **G-code Studio & Guides** tab contains 2 clean subtabs:
1. **G-code Studio:** 81 G-code/3MF presets + Combos (applied directly to uploaded `.3mf`/`.gcode` files), Start/End G-code Wizard (5 templates + Diff vs Factory + CLI test), Bambu Studio/OrcaSlicer Profile Manager (CRUD, duplicates, JSON Diff, ZIP export/import, Cloud Sync toggle), Calibration Towers (Temp, PA K, Flow %, Speed %, Fan %), X-Ray Layer Inspector (4 SVG charts + 10 safety rules + 2× `.3mf` compare), Multi-Layer Event Planner, M1006 Melody Composer (12 melodies + RTTTL), 4 service macros, and 25-command G-code reference.
2. **53 Bilingual 3D Guides (EN + PL):** Searchable practical Bambu Lab workshop reference.

---

## 6. 3D Search, Recommendations, RPG, Service & Analytics

- **Models & Recommendations:** 6+1 engine meta-search (MakerWorld, Printables, Thangs, MyMiniFactory, GitHub/NASA, Smithsonian + Thingiverse API) with PL↔EN expansion, 24 PRO filters, bookmarks, personalized picks, 48 categories, and 264 blueprints — opening model pages directly in your browser.
- **RPG MAX (`gamification_enabled`):** 16 skill trees, 60 challenges, 50 ranks, 12 seasonal badges, and streaks.
- **Service & Stats:** Maintenance schedule with runtime hours (`maintenance_warn_before_hours`), PEI wash counter (`pei_wash_interval_prints`), usage analytics, 7×4 heatmap, and flat-rate electricity cost (`energy_cost_per_kwh` + `printer_avg_watts`).

---

## 7. Notifications, Backups & All 85 Active Settings Keys

- **Notifications:** Windows Toast, in-app notification center + sound, **ntfy.sh**, and **Quiet Hours**.
- **Backups:** Atomic SHA-256 `.zip` backups, restore, portable JSON export, and local cloud folder replication (Documents, Google Drive, OneDrive, local Dropbox, MEGA).
- **Auto-Updater:** GitHub Releases (**Stable** / **Alpha**) for Windows `.exe` and Android `.apk`.

| Group | All 85 Active Settings Keys (PC ↔ Android) |
| --- | --- |
| **UI, Language & Windows (7)** | `language` (`en`/`pl`), `ui_experience_mode`, `ui_theme`, `ui_density`, `temp_unit`, `start_with_windows`, `close_to_tray` |
| **Bambu Core, Cooldown & Cloud (10)** | `cloud_sync_enabled`, `cloud_sync_interval_sec`, `bambu_cloud_region`, `auto_create_rfid_spools`, `cloud_baseline_task_id`, `active_fan_until_bed_cooled`, `bed_cooled_temp_c`, `auto_clear_finished_after_cooldown`, `blink_led_on_finish`, `auto_finish_photo` |
| **Filament Accounting v2 & EMA (14)** | `dynamic_gcode_overhead`, `m983_flow_cal_overhead_g`, `per_print_overhead_g`, `waste_multiplier_pct`, `auto_calibrate_waste_factor`, `per_material_calibration`, `use_density_correction`, `ams_change_waste_g`, `track_manual_load_purge`, `manual_load_purge_g`, `material_waste_factors_json`, `waste_calibration_samples`, `waste_last_calibrated_at`, `waste_last_drift_g` |
| **Spools, Drying & Restock (10)** | `low_spool_threshold_g`, `auto_archive_empty_g`, `default_spool_tare_g`, `default_filament_diameter_mm`, `extra_reusable_spools`, `reorder_lead_days`, `dry_days_pa_tpu`, `dry_days_petg_abs`, `dry_days_petg_tpu`, `dry_days_pla` |
| **Costs, Service & PEI (7)** | `currency`, `default_cost_per_kg`, `energy_cost_per_kwh`, `printer_avg_watts`, `prints_since_pei_wash`, `pei_wash_interval_prints`, `maintenance_warn_before_hours` |
| **Notifications & Quiet Hours (17)** | `quiet_hours_enabled`, `quiet_hours_start`, `quiet_hours_end`, `notify_windows_toast`, `notify_browser`, `notify_sound`, `ntfy_topic`, `notify_print_finish`, `notify_print_failed`, `notify_stage_changes`, `notify_progress_milestones`, `notify_bed_cooled`, `notify_drying_reminder`, `notify_low_spool`, `notify_maintenance_due`, `notify_printer_offline`, `notify_printer_online` |
| **3D Search, Picks & RPG (5)** | `search_bilingual_enabled`, `search_default_sort`, `thingiverse_api_token`, `rec_preferred_themes`, `gamification_enabled` |
| **Backups & Updates (15)** | `backup_auto_enabled`, `backup_interval_hours`, `backup_after_print`, `backup_keep_count`, `backup_include_thumbnails`, `backup_local_dir`, `last_backup_at`, `last_backup_path`, `backup_sync_documents_local`, `backup_sync_gdrive_local`, `backup_sync_onedrive_local`, `backup_sync_dropbox_local`, `backup_sync_mega_local`, `auto_check_updates`, `update_channel` |
