# SpoolPilot v9.0.0 — Instrukcja Obsługi (PL)

> **Wydanie:** `v9.0.0` (Focused Bambu Lab Edition) • **Windows PC (x64)** + **Android Companion (`versionCode 189`)** • **Języki:** Polski (`PL`) + Angielski (`EN`)
>
> Dokumentacja w 100% zgodna z kodem produkcyjnym `v9.0.0` — obejmuje cały odchudzony, skupiony ekosystem **Bambu Lab** oraz wszystkie **85 aktywnych kluczy ustawień** (`84` w `DEFAULT_SETTINGS` + `cloud_baseline_task_id`).

---

## Najważniejsze liczby wydania v9.0.0

| Element | Stan w v9.0.0 |
| --- | --- |
| **Drukarki (Bambu Lab)** | **8** presetów (A1 mini, A1, P1P, P1S, X1C, X1E, H2D, H2D Laser) + LAN Auto-Discovery |
| **G-code Studio (PC + Android Offline)** | **81** czystych presetów G-code/3MF (bez profili dysz i filamentów), **5** szablonów Kreatora Start/End, Menedżer profili, Wieże kalibracyjne, Inspektor X-Ray (10 reguł), Planer warstw, **12** melodii M1006 + RTTTL, **4** makra serwisowe, **25** komend ściągawki |
| **Baza wiedzy & Odkrywanie** | **53** dwujęzyczne poradniki 3D (PL+EN), Meta-wyszukiwarka 3D (6+1 silników → linki do przeglądarki), Rekomendacje „Dla Ciebie”, 48 kategorii, 264 pomysły, RPG MAX |
| **Ustawienia (PC ↔ Android)** | **85** aktywnych kluczy ustawień (`79` zapisywalnych w `PATCH /api/settings` + `6` statusowych read-only) |
| **Android Companion** | **4** tryby sieciowe, Direct LAN MQTT, Pasek ekranu blokady, **4** widżety ekranu głównego, pełne G-code Studio Offline |
| **Baza SQLite** | **20** aktywnych tabel (100% bezpieczna migracja wsteczna z baz `v8.4.8`) |

---

## 1. Instalacja, Architektura Lokalna i Pierwsze Uruchomienie

- **Architektura Local-First:** Backend FastAPI + SQLite uruchamia się lokalnie na Windows (`port 8090`) w natywnym oknie `desktop_app.py` (Edge WebView2) z obsługą autostartu (`start_with_windows`) i dynamicznej ikony zasobnika systemowego (`close_to_tray`).
- **Katalog danych:** `%LOCALAPPDATA%\SpoolPilotData\bambuspool.db` (można nadpisać zmienną `SPOOLPILOT_DATA_DIR`).
- **Bezpieczna aktualizacja z v8.x:** istniejące bazy `v8.4.8` otwierają się bez utraty danych — historyczne tabele usuniętych modułów pozostają nietknięte i są bezpiecznie ignorowane.
- **Pakiety wydania:** `SpoolPilot_Setup_v9.0.0.exe` (Windows x64) oraz `SpoolPilot-v9.0.0.apk` (Android 8.0+, `versionCode 189`).

---

## 2. Parowanie QR PC ↔ Android i 4 Tryby Sieciowe

1. Na PC kliknij **Narzędzia ▾ → 📱 Paruj telefon** i zeskanuj kod QR w aplikacji Android (**☰ Więcej → 📷 Paruj PC QR**).
2. **4 tryby sieciowe Androida:** Wi-Fi LAN (PC), Tailscale VPN, 4G/5G Bambu Cloud oraz tryb Samodzielny Offline (Direct LAN MQTT przez `MqttHelper.java` + idempotentny sync `/api/mobile/sync-ops` i `/api/mobile/bundle`).
3. **Cloud Catch-Up:** po druku wykonanym przy wyłączonym PC lub telefonie synchronizacja chmurowa wykrywa pominięte zadania i atomowo rozlicza zużyty filament dokładnie raz.
4. **Natywne funkcje Androida:** usługa tła + pasek ekranu blokady (`PrintProgressService`), **4 widżety** (`MiniPrinterWidget` 2×1, `SlimStatusWidget` 4×1, `PrinterAppWidget` 4×2, `SpoolRackWidget` AMS), 3 skróty launchera (`Live`, `Szukaj`, `Szpule`), przycisk 1-klik Bambu Handy, SAF Backup Picker oraz auto-aktualizacja APK.

---

## 3. Rdzeń Bambu Lab, Tryby MQTT, Ekran LIVE i Chłodzenie Stołu

- **Tryby MQTT:** **Auto**, **🛡️ Cloud-Safe (LED + Odczyt)** (zero błędów `HMS 0500_0500_0001_0007` przy aktywnej chmurze Bambu) oraz **🔓 Pełny LAN (Developer Mode)** (Pauza/Wznów/Stop, prędkość 50–166%, aktywne chłodzenie stołu MQTT).
- **Ekran LIVE:** temperatury dyszy/drugiej dyszy H2D/stołu/komory (`°C`/`°F`), warstwy, ETA, aktywna szpula z 3-stanowym marginesem ryzyka, **oś czasu zmian koloru AMS**, kamera na żywo (TLS port 6000 / RTSPS → MJPEG/snapshot), mruganie LED po druku, auto-zdjęcie po zakończeniu wydruku i auto-czyszczenie płyty.
- **Hybrydowe chłodzenie stołu PEI:** autonomiczne chłodzenie czasowe z Kreatora G-code + opcjonalne dogaszenie po LAN MQTT (`active_fan_until_bed_cooled`, `bed_cooled_temp_c`, przycisk *Schłódź stół teraz* i powiadomienie z termistora).

---

## 4. Magazyn Szpul, Precyzyjne Liczenie Filamentu v2, Suszenie i Zakupy

- **Magazyn szpul, Archiwum i Refille:** pełne zarządzanie szpulami (marka, materiał, podtyp, waga netto, indywidualna tara, gęstość, cena/kg, średnica, Flow/PA K, EAN, notatki, wolne puste szpule, nagrobki chmurowe, katalog kolorów).
- **Precyzyjne Liczenie Filamentu v2:** analiza `.gcode.3mf` z FTPS (`dynamic_gcode_overhead` + `M983`), ręczny Load/Purge (`stg_cur==24`), korekta gęstości, osobny odpad na każdą zmianę koloru AMS, kalibracja tary nowej pełnej szpuli (1000 g), samokalibracja strat EMA (globalna i per materiał) oraz podgląd/aplikowanie kalibracji ze szpul archiwalnych.
- **Suszenie filamentu:** osobne interwały wg materiału (`dry_days_pa_tpu`, `dry_days_petg_abs`, `dry_days_petg_tpu`, `dry_days_pla`), aktywny timer suszarki w tle, drzemka 3 dni i historia suszeń.
- **Lista Zakupów i Burn-Rate:** prognoza tempa zużycia (g/tydzień) i data „Zamów do” (`reorder_lead_days`) z 1-klik przenoszeniem na magazyn.
- **Importery:** read-only importer z **Bambuddy (SQLite)** oraz 1-klik importer ze **Spoolman**.

---

## 5. G-code Studio i 53 Poradniki 3D (PC + Android Offline)

Zakładka **G-code Studio i Poradniki** zawiera 2 podzakładki:
1. **G-code Studio:** 81 presetów G-code/3MF + Combos (wstrzykiwanie bezpośrednio do wgranego pliku `.3mf`/`.gcode`), Kreator stałego Start/End G-code (5 szablonów + Diff vs Fabryczny + Test CLI), Menedżer profili Bambu Studio/OrcaSlicer (CRUD, duplikaty, Diff JSON, ZIP, Cloud Sync), Pakiet Wież Kalibracyjnych (Temp, PA K, Flow %, Prędkość %, Wentylator %), Inspektor Warstw X-Ray (4 wykresy SVG + 10 reguł bezpieczeństwa + porównywarka 2× `.3mf`), Planer Zdarzeń Wielowarstwowych, Kompozytor Melodii M1006 (12 melodii + RTTTL), 4 Makra serwisowe oraz Ściągawka 25 komend G-code.
2. **53 dwujęzyczne Poradniki 3D (PL + EN):** przeszukiwalna baza praktycznych poradników dla drukarek Bambu Lab.

---

## 6. Wyszukiwarka 3D, Rekomendacje, RPG, Serwis i Statystyki

- **Modele & Rekomendacje:** meta-wyszukiwarka 6+1 silników (MakerWorld, Printables, Thangs, MyMiniFactory, GitHub/NASA, Smithsonian + Thingiverse API) z dwujęzycznym wyszukiwaniem PL↔EN, 24 filtrami PRO, zakładkami ulubionych, rekomendacjami „Dla Ciebie”, 48 kategoriami i 264 pomysłami — kliknięcie modelu otwiera stronę bezpośrednio w przeglądarce.
- **RPG MAX (opcjonalne, `gamification_enabled`):** 16 drzewek umiejętności, 60 wyzwań, 50 rang, 12 odznak i serie drukowania.
- **Serwis i Statystyki:** harmonogram konserwacji z licznikiem motogodzin (`maintenance_warn_before_hours`), licznik mycia płyty PEI (`pei_wash_interval_prints`), analityka zużycia, heatmapa 7×4 oraz proste koszty wydruku z jednej stawki kWh (`energy_cost_per_kwh` + `printer_avg_watts`).

---

## 7. Powiadomienia, Kopie Zapasowe i Wszystkie 85 Kluczy Ustawień

- **Powiadomienia:** Windows Toast, Centrum powiadomień w aplikacji + dźwięki, **ntfy.sh** oraz **Cisza Nocna** (`quiet_hours_*`).
- **Kopie zapasowe:** atomowe archiwa `.zip` z weryfikacją SHA-256 (po druku, cyklicznie, ręcznie), przywracanie bazy, eksport przenośny JSON oraz replikacja do lokalnych folderów chmur (Dokumenty, Google Drive, OneDrive, Dropbox lokalny, MEGA).
- **Auto-Aktualizator:** GitHub Releases (kanały **Stable** / **Alpha**) dla Windows `.exe` i Android `.apk`.

| Grupa | Wszystkie 85 aktywnych kluczy ustawień (PC ↔ Android) |
| --- | --- |
| **Wygląd, Język i Windows (7)** | `language` (`en`/`pl`), `ui_experience_mode`, `ui_theme`, `ui_density`, `temp_unit`, `start_with_windows`, `close_to_tray` |
| **Rdzeń Bambu, Chłodzenie i Chmura (10)** | `cloud_sync_enabled`, `cloud_sync_interval_sec`, `bambu_cloud_region`, `auto_create_rfid_spools`, `cloud_baseline_task_id`, `active_fan_until_bed_cooled`, `bed_cooled_temp_c`, `auto_clear_finished_after_cooldown`, `blink_led_on_finish`, `auto_finish_photo` |
| **Liczenie Filamentu v2 i EMA (14)** | `dynamic_gcode_overhead`, `m983_flow_cal_overhead_g`, `per_print_overhead_g`, `waste_multiplier_pct`, `auto_calibrate_waste_factor`, `per_material_calibration`, `use_density_correction`, `ams_change_waste_g`, `track_manual_load_purge`, `manual_load_purge_g`, `material_waste_factors_json`, `waste_calibration_samples`, `waste_last_calibrated_at`, `waste_last_drift_g` |
| **Szpule, Suszenie i Zakupy (10)** | `low_spool_threshold_g`, `auto_archive_empty_g`, `default_spool_tare_g`, `default_filament_diameter_mm`, `extra_reusable_spools`, `reorder_lead_days`, `dry_days_pa_tpu`, `dry_days_petg_abs`, `dry_days_petg_tpu`, `dry_days_pla` |
| **Koszty, Serwis i PEI (7)** | `currency`, `default_cost_per_kg`, `energy_cost_per_kwh`, `printer_avg_watts`, `prints_since_pei_wash`, `pei_wash_interval_prints`, `maintenance_warn_before_hours` |
| **Powiadomienia i Cisza Nocna (17)** | `quiet_hours_enabled`, `quiet_hours_start`, `quiet_hours_end`, `notify_windows_toast`, `notify_browser`, `notify_sound`, `ntfy_topic`, `notify_print_finish`, `notify_print_failed`, `notify_stage_changes`, `notify_progress_milestones`, `notify_bed_cooled`, `notify_drying_reminder`, `notify_low_spool`, `notify_maintenance_due`, `notify_printer_offline`, `notify_printer_online` |
| **Wyszukiwarka 3D, Rekomendacje i RPG (5)** | `search_bilingual_enabled`, `search_default_sort`, `thingiverse_api_token`, `rec_preferred_themes`, `gamification_enabled` |
| **Kopie Zapasowe i Aktualizacje (15)** | `backup_auto_enabled`, `backup_interval_hours`, `backup_after_print`, `backup_keep_count`, `backup_include_thumbnails`, `backup_local_dir`, `last_backup_at`, `last_backup_path`, `backup_sync_documents_local`, `backup_sync_gdrive_local`, `backup_sync_onedrive_local`, `backup_sync_dropbox_local`, `backup_sync_mega_local`, `auto_check_updates`, `update_channel` |
