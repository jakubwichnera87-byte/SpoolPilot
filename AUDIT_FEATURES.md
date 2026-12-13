# SpoolPilot v8.4.8 — Kompletny Inwentarz Funkcjonalności i Modułów (Audyt Redukcji)

> **Status audytu:** ✅ **Zatwierdzono wszystkie decyzje w wywiadzie (`/grill-me`)** — gotowe do ostatecznego przeglądu przed edycją kodu.
> **Kierunek docelowy:** **Skupiony warsztat Bambu Lab** na **PC Windows + Android Companion** (bez Stream Decka, bez Multi-Vendor, bez Smart Plugów, bez AI Guard, bez Mostu Slicerów/Biblioteki 3D/Kolejki i bez profili dysz/filamentów w G-code Studio).
> **Strategia bazy SQLite:** **Bezpieczna migracja wsteczna** — nowe bazy nie tworzą usuniętych tabel, a istniejące bazy użytkowników zostają nietknięte (stare tabele i klucze są bezpiecznie ignorowane, zero utraty danych).

---

## 1. Rdzeń Bambu Lab, Telemetria LIVE i Sterowanie Drukarką

- [x] ZOSTAW | [ ] WYWAL | **Połączenie LAN MQTT Bambu Lab i tryby Cloud-Safe / Pełny LAN / Auto** — Łączy się z drukarką Bambu po LAN TLS (port 8883), automatycznie wykrywa blokadę Authorization Control (`HMS 0500_0500_0001_0007`) i przełącza zapis MQTT między trybem bezpiecznym a Developer Mode.
  - Pliki/moduły: `backend/printer_hub.py`, `backend/drivers/bambu_driver.py`, `backend/main.py` (`/api/printer/mqtt-capabilities`, `/api/printer/mqtt-cloud-safe`, `/ws`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html`, `android/src/app/bambuspool/MqttHelper.java` *(Dotyka: PC, Android, DB: `printers`)*
  - Zależności: Absolutny rdzeń całej aplikacji; wiszą na tym ekran LIVE, liczenie filamentu, chłodzenie stołu i sloty AMS (**Wysokie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Integracja z Bambu Cloud (logowanie, Cloud Catch-Up, import historii i szpul RFID)** — Loguje użytkownika do chmury Bambu (hasło + 2FA/kod lub ręczny token), pobiera listę drukarek/Access Code, nadrabia wydruki z czasu offline (Cloud Catch-Up), importuje pełną historię oraz automatycznie zakłada szpule z RFID.
  - Pliki/moduły: `backend/bambu_cloud.py`, `backend/printer_hub.py`, `backend/main.py` (`/api/cloud/*`, `/api/printers/sync-cloud`, `/api/prints/{id}/resync-cloud`), `frontend/index.html` (`modal-cloud`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `printers`, `prints`, `spools`, `deleted_cloud_spools`, `deleted_cloud_tasks`)*
  - Zależności: Wymagane dla trybu 4G/5G Androida oraz rozliczania wydruków przy wyłączonym PC (**Wysokie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Ekran LIVE i telemetria druku w czasie rzeczywistym** — Wyświetla status drukarki, temperatury dyszy/drugiej dyszy (H2D)/stołu/komory (`°C`/`°F`), postęp %, warstwy, ETA, wentylatory, aktywną szpulę z 3-stanowym marginesem ryzyka braku filamentu, parametry cięcia z G-code i pominięte obiekty (Skip Object).
  - Pliki/moduły: `backend/main.py` (`/api/dashboard`, `/ws`), `backend/printer_hub.py`, `backend/gcode_analysis.py`, `frontend/index.html` (`tab-dashboard`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `printers`, `spools`, `slot_assignments`)*
  - Zależności: Główny ekran startowy aplikacji i źródło danych dla widżetów Androida oraz Traya (**Wysokie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Oś czasu zmian koloru AMS na żywo** — Pokazuje w trakcie wielokolorowego druku dokładny czas (za ile minut i o której godzinie) do kolejnych zmian filamentu na podstawie sparsowanego G-code.
  - Pliki/moduły: `backend/gcode_analysis.py`, `backend/printer_hub.py`, `frontend/app.js`, `android/assets/www/index.html` (`renderMobColorTimeline`) *(Dotyka: PC, Android)*
  - Zależności: Zależy od analizy `.gcode.3mf` przez FTPS (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Zdalne sterowanie drukiem (Pauza, Wznów, Stop, Prędkość, Światło LED, Clear Plate)** — Pozwala zatrzymać/wznowić/anulować wydruk, zmieniać prędkość (50–166%), przełączać LED komory/głowicy (`ledctrl`, działa również w Cloud-Safe) oraz czyścić stan zakończonej płyty roboczej.
  - Pliki/moduły: `backend/printer_hub.py`, `backend/main.py` (`/api/printer/light`, `/api/printer/speed`, `/api/printer/action`, `/api/printer/clear-plate`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Podstawowe sterowanie na ekranie LIVE (**Średnie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Hybrydowe chłodzenie stołu PEI (LAN MQTT + Cool Bed Now + alert termistora)** — Monitoruje temperaturę stołu po zakończeniu druku, utrzymuje aktywny nawiew po LAN MQTT (z bezpiecznikiem 25 min i ochroną wysokich modeli), obsługuje ręczne „Schłódź stół teraz” oraz powiadamia o ostygnięciu płyty PEI.
  - Pliki/moduły: `backend/printer_hub.py`, `backend/main.py` (`/api/printer/bed-cooldown-watch`, `/api/printer/cool-bed-now`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Współpracuje z trybem hybrydowym Kreatora G-code Studio i powiadomieniem `notify_bed_cooled` (**Średnie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Presety warsztatowe 1-klik (Rozgrzewanie / Bazowanie / Test wentylatora)** — Wysyła bezpieczne (blokowane w trakcie druku) komendy G-code MQTT: rozgrzanie pod PLA/PETG/Cold-Pull/stół 60°C, wyłączenie grzałek, test nadmuchu 100% oraz bazowanie `G28`.
  - Pliki/moduły: `backend/printer_hub.py` (`send_workshop_preset`), `backend/main.py` (`/api/printer/workshop`), `frontend/index.html`, `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Samodzielny endpoint i kilka przycisków; działa wyłącznie w Pełnym LAN Developer Mode (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Automatyka po zakończeniu wydruku (Mruganie LED + Auto-zdjęcie + Auto-czyszczenie płyty)** — Po skończonym wydruku opcjonalnie mruga światłem LED, wykonuje pamiątkowe zdjęcie z kamery zapisywane w historii wydruku oraz automatycznie resetuje status „Gotowy do zdjęcia” po ostygnięciu stołu.
  - Pliki/moduły: `backend/printer_hub.py`, `backend/camera_stream.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `prints`)*
  - Zależności: Auto-zdjęcie korzysta z pozostawionego modułu `camera_stream.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Zakładka UI: Przeglądarka i pobieranie plików z karty SD drukarki (FTPS port 990)** — Umożliwia ręczne przeglądanie i pobieranie plików z karty SD w interfejsie PC *(sam klient backendowy `backend/bambu_ftp.py` ZOSTAJE pod liczenie filamentu v2)*.
  - Pliki/moduły: `backend/main.py` (`/api/sdcard/files`, `/api/sdcard/download`), `frontend/index.html` (`studio-pane-sdcard`), `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Samą zakładkę UI i 2 endpointy usuwa się czysto bez ruszania `backend/bambu_ftp.py` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Katalog sprzętu Bambu Lab i topologii Multi-AMS (w tym H2D dual-nozzle)** — Rozpoznaje model drukarki po serialu/telemetrii (A1 mini, A1, P1P, P1S, X1C, X1E, H2D), pole robocze oraz konfigurację slotów AMS / AMS Lite / AMS 2 Pro / AMS HT.
  - Pliki/moduły: `backend/bambu_hardware.py`, `backend/main.py` (`/api/hardware/catalog`), `backend/printer_hub.py`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Używane przez rdzeń telemetrii, mapowanie slotów AMS i G-code Studio (**Wysokie ryzyko**).

---

## 2. Narzędzia AMS i Wykorzystanie Końcówki Szpuli

- [x] ZOSTAW | [ ] WYWAL | **Podstawowe zarządzanie slotami AMS / szpulą zewnętrzną** — Pozwala przypisywać i odpinać szpule do slotów AMS (A1–D4 + External) na PC i Androidzie.
  - Pliki/moduły: `backend/printer_hub.py`, `backend/main.py` (`/api/slots/assign`, `/api/slots/unassign`), `frontend/index.html` (`modal-assign`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `slot_assignments`)*
  - Zależności: Krytyczne dla liczenia filamentu v2 i wyświetlania aktywnych szpul na LIVE oraz widżecie `SpoolRackWidget` (**Wysokie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Higrometr wilgotności AMS (wykres historii i alert wilgotności)** — Rejestruje historię wilgotności z zamkniętych AMS i wysyła alert po przekroczeniu progu %.
  - Pliki/moduły: `backend/printer_hub.py`, `backend/main.py` (`/api/ams/humidity-history`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `ams_humidity_history`)*
  - Zależności: Niezależny moduł powiązany tylko z 2 ustawieniami i tabelą `ams_humidity_history` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Spool-Finisher `.gcode.3mf` (kontynuacja końcówki szpuli innym kolorem bez pauzy)** — Wylicza warstwę przed końcem szpuli, wstrzykuje zmianę `M620/T/M621` w `.gcode.3mf`, obsługuje Auto-Import z FTPS/Biblioteki/Pobranych oraz otwieranie w Bambu Connect.
  - Pliki/moduły: `backend/ams_swap.py`, `backend/main.py` (`/api/ams/spool-finisher/*`, `/api/printer/bambu-connect-open`), `frontend/index.html` (`studio-pane-ams_swap`), `frontend/app.js`, `android/assets/www/index.html` (`mob-ams-swap-modal`) *(Dotyka: PC, Android)*
  - Zależności: Cały plik `backend/ams_swap.py` i podzakładka AMS Swap wylatują czysto (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **1-Klik Smart 0 g Auto-Refill & Manual Bridge (klonowanie slotów AMS)** — Włącza firmware `AMS Filament Backup`, tymczasowo klonuje kolor/profil kończącego się slotu na dowolny slot zapasowy i przywraca kolor po druku.
  - Pliki/moduły: `backend/ams_swap.py`, `backend/printer_hub.py`, `backend/main.py` (`/api/ams/auto-refill-*`, `/api/ams/filament-backup-toggle`, `/api/ams/smart-auto-refill`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Luźno podpięte pod zakończenie druku w `printer_hub.py`; wylatuje z `ams_swap.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Podajnik z Suszarki (Dryer Feed Bypass)** — Parkuje szpulę z uchwytu AMS Lite i przekierowuje rozliczanie gramów na szpulę karmioną z zewnętrznej suszarki przez ten sam wlot.
  - Pliki/moduły: `backend/ams_swap.py`, `backend/printer_hub.py`, `backend/main.py` (`/api/ams/dryer-feed*`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `slot_assignments`)*
  - Zależności: Wymaga ostrożnego odpięcia haków bypassu z mapowania slotu i `stg_cur==24` w `printer_hub.py` (**Średnie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Podmiana w Pauzie (Pause Spool Swap)** — Podczas pauzy na brak filamentu archiwizuje pustą szpulę i dzieli zużycie trwającego wydruku proporcjonalnie między starą a nowo założoną szpulę.
  - Pliki/moduły: `backend/printer_hub.py`, `backend/main.py` (`/api/printer/pause-spool-swap`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Samodzielny endpoint i zakładka w AMS Swap (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Wirtualny RFID (zapis profilu filamentu i K-Factor do slotu AMS)** — Zapisuje z magazynu SpoolPilot do wybranego slotu AMS kolor HEX, `tray_info_idx`, temperatury min/max oraz K-Factor po LAN MQTT.
  - Pliki/moduły: `backend/printer_hub.py`, `backend/main.py` (`/api/ams/virtual-rfid`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Samodzielny endpoint w AMS Swap (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **AMS Lite Unlock & Restore RFID + blokada auto-wyładunku AMS** — Wyłącza `tray_read_option` na AMS Lite (by umożliwić klonowanie oryginalnych szpul RFID) z przyciskiem przywracania oraz opcjonalnie blokuje automatyczny wyładunek AMS po wydruku (`disable_ams_auto_unload`).
  - Pliki/moduły: `backend/printer_hub.py`, `backend/main.py` (`/api/ams/lite-status`, `/api/ams/lite-unlock`, `/api/ams/lite-restore-rfid`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: W pełni wyizolowane dla AMS Lite (**Niskie ryzyko**).

---

## 3. Magazyn Szpul, Liczenie Filamentu v2, Suszenie i Skanery

- [x] ZOSTAW | [ ] WYWAL | **Magazyn szpul, Archiwum i Refille** — Pełne zarządzanie szpulami (marka, materiał, podtyp, waga netto, indywidualna tara, gęstość, cena/kg, średnica, Flow/PA K, EAN, notatki), znacznik Refill, zliczanie wolnych pustych szpul wielokrotnego użytku i archiwizacja z nagrobkami chmurowymi.
  - Pliki/moduły: `backend/db.py`, `backend/main.py` (`/api/spools*`), `frontend/index.html` (`tab-spools`, `modal-spool`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `spools`, `spool_catalog`, `deleted_cloud_spools`)*
  - Zależności: Główny filar aplikacji (**Wysokie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Katalog marek, materiałów i kolorów filamentów** — Wbudowana baza wielomarkowych palet kolorów HEX i właściwości materiałów (gęstości, temperatury) z możliwością dodawania własnych kolorów.
  - Pliki/moduły: `backend/filament_catalog.py`, `backend/main.py` (`/api/catalogs`, `/api/catalogs/colors`), `frontend/app.js`, `android/assets/www/index.html`, `android/src/app/bambuspool/MainActivity.java` (`loadBundledColorCatalog`) *(Dotyka: PC, Android, DB: `color_catalog`)*
  - Zależności: Używane przy dodawaniu szpul i dopasowaniu gęstości (**Średnie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Silnik Precyzyjnego Liczenia Filamentu v2 (Analiza G-code + M983 + Gęstość + Purge)** — Parsuje `.gcode.3mf` z FTPS, liczy realny narzut startowy przed 1. warstwą i `M983` (`stg_cur==8`), stosuje korektę gęstości, osobny odpad na każdą zmianę koloru AMS, ręczny Load/Purge poza drukiem (`stg_cur==24`) oraz 4 bezpieczniki anty-dublowania.
  - Pliki/moduły: `backend/gcode_analysis.py`, `backend/threemf.py`, `backend/bambu_ftp.py`, `backend/printer_hub.py`, `backend/drivers/filament_math.py`, `backend/main.py` *(Dotyka: PC, Android, DB: `spools`, `prints`, `spool_usage_logs`)*
  - Zależności: Kluczowy wyróżnik SpoolPilot (**Wysokie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Ważenie szpul, kalibracja tary 1000 g i samokalibracja strat EMA (per materiał + z archiwum)** — Pozwala ważyć szpule na wadze kuchennej, wyliczać dokładną tarę nowej pełnej rolki, automatycznie uczyć współczynnik strat EMA (globalnie i per materiał) przy ważeniu/kończeniu szpuli oraz podglądać/aplikować kalibrację ze starych szpul z Archiwum.
  - Pliki/moduły: `backend/main.py` (`/api/spools/{id}/weigh`, `/api/spools/{id}/calibrate-tare`, `/api/spools/{id}/finish`, `/api/spools/{id}/undo-finish`, `/api/spools/calibration-preview`, `/api/spools/calibration-apply`), `frontend/index.html` (`modal-weigh`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `spools`, `spool_usage_logs`, `settings`)*
  - Zależności: Ściśle powiązane z magazynem i liczeniem v2 (**Średnie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Historia wydruków i logi zużycia szpul** — Przechowuje listę wydruków ze zdjęciami, podziałem gramów na sloty AMS, kosztem i zarchiwizowanym `.3mf`; umożliwia ręczne logowanie wydruku, korektę zużycia, szybkie odjęcie dla anulowanych oraz podgląd logów pojedynczej szpuli *(bez usuniętego przycisku „Otwórz ponownie w slicerze”)*.
  - Pliki/moduły: `backend/main.py` (`/api/prints*`, `/api/spools/{id}/logs`), `frontend/index.html` (`tab-prints`, `modal-logs`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `prints`, `spool_usage_logs`)*
  - Zależności: Podstawa dla Statystyk, Burn-Rate, Motogodzin serwisu i RPG (**Wysokie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Moduł suszenia filamentu (timery suszarki, interwały materiałowe, drzemka i logi)** — Śledzi świeżość filamentów wg grup materiałowych (PA/TPU, PETG/ABS, PLA), uruchamia odliczanie aktywnej suszarki w tle z powiadomieniem, oferuje drzemkę 3 dni i pełną historię suszeń.
  - Pliki/moduły: `backend/main.py` (`/api/spools/{id}/dry`, `/api/dryers/active`, `/api/spools/{id}/dryer/*`, `/api/drying-logs*`, `/api/spools/{id}/snooze-drying`), `frontend/index.html` (`modal-dry`, subtab `drying`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `spool_drying_logs`, `spools`)*
  - Zależności: Powiązane z `last_dried_at` na szpuli i przypomnieniami w `notifier.py` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Lista Zakupów i silnik Burn-Rate (prognoza wyczerpania filamentu)** — Oblicza tempo zużycia (g/tydzień), prognozuje datę „Zamów do” z uwzględnieniem `reorder_lead_days` i zarządza listą zakupów z 1-klik przenoszeniem kupionej szpuli na magazyn.
  - Pliki/moduły: `backend/burn_rate.py`, `backend/main.py` (`/api/shopping-list*`), `frontend/index.html` (subtab `shopping`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `shopping_list`)*
  - Zależności: Odseparowany moduł (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Etykiety QR do druku i strony szybkich akcji QR / NFC (`/spools/labels`, `/s/{id}`)** — Generuje arkusze naklejek QR do wydruku na szpule, obrazy PNG kodów QR oraz stronę mobilną szybkiej akcji otwieraną po zeskanowaniu QR/NFC szpuli.
  - Pliki/moduły: `backend/qr_nfc_pricing.py`, `backend/main.py` (`/spools/labels`, `/s/{spool_id}`, `/api/spools/{id}/qr*`), `frontend/index.html` (`modal-qr`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Wylatuje w całości wraz z całym plikiem `backend/qr_nfc_pricing.py` (bo Wycena również wyleciała) (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **AI Skaner etykiet i kodów kreskowych EAN/UPC (Gemini Vision)** — Pozwala zeskanować kod kreskowy z pudełka lub zrobić zdjęcie etykiety szpuli, aby Google Gemini Vision API automatycznie wypełniło dane szpuli.
  - Pliki/moduły: `backend/label_scanner.py`, `backend/main.py` (`/api/spools/scan-label`), `frontend/app.js`, `android/assets/www/index.html`, `android/src/app/bambuspool/MainActivity.java` (`captureSpoolLabelPhoto`) *(Dotyka: PC, Android)*
  - Zależności: Cały plik `backend/label_scanner.py` wylatuje (a wraz z AI Guard znika także zależność od `gemini_api_key`) (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Importer z Bambuddy (SQLite)** — Jednorazowy, bezpieczny (read-only) importer szpul, historii wydruków i konfiguracji z bazy SQLite programu Bambuddy.
  - Pliki/moduły: `backend/importer.py`, `backend/main.py` (`/api/import/bambuddy`), `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Niezależny plik migracyjny (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Importer ze Spoolman (1-klik)** — Pobiera i importuje szpule, filamenty oraz producentów bezpośrednio ze wskazanej instancji serwera Spoolman *(część Pre-Flight Check z `preflight_and_spoolman.py` wylatuje w Sekcji 8)*.
  - Pliki/moduły: `backend/preflight_and_spoolman.py` (tylko Spoolman), `backend/main.py` (`/api/spools/import-spoolman`), `frontend/index.html` (`modal-spoolman-import`), `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Po wycięciu Pre-Flight zostaje lekki importer Spoolman (**Niskie ryzyko**).

---

## 4. G-code Studio (Presety, Kreator i Power Tools — bez profili druku/filamentów)

- [x] ZOSTAW | [ ] WYWAL | **Silnik 98 presetów G-code / 3MF i własne zestawy (Combos)** — Pozwala wybierać, łączyć w zapisane zestawy (Combos) i wstrzykiwać 98 gotowych modyfikacji G-code/3MF do wgrywanych plików użytkownika *(bez usuniętego selektora Biblioteki 3D)*.
  - Pliki/moduły: `backend/gcode_studio/engine.py`, `backend/gcode_studio/preset_docs.py`, `backend/gcode_studio/i18n_en.py`, `backend/gcode_studio/router.py` (`/catalog`, `/combos*`, `/apply`, `/download/{token}`), `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js` *(Dotyka: PC, Android)*
  - Zależności: Działa w 100% na wgranych plikach `.3mf`/`.gcode` bez potrzeby Biblioteki 3D (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **124 profile dysz (0.2–0.8 mm Anti-Knock), 27 profili filamentów i porównanie z oficjalnym Bambu** — Katalog profili procesu i filamentów z instalacją do slicera oraz tabelą porównawczą z oficjalnymi specyfikacjami Bambu Lab *(usunięte, żeby nie gryzły się z Bambu Studio)*.
  - Pliki/moduły: `backend/gcode_studio/nozzle_profiles.py`, `backend/gcode_studio/official_bambu_specs.py`, `backend/gcode_studio/engine.py` (sekcje profili filamentów/procesu), `backend/gcode_studio/router.py` (`/install-filament`, `/install-process`), `frontend/gcode_studio.js` (`renderNozzleProfilesView`, `renderOfficialCompareBox`), `android/assets/www/gcode_studio_offline.js` *(Dotyka: PC, Android)*
  - Zależności: Całe pliki `nozzle_profiles.py` (1 798 L) i `official_bambu_specs.py` (1 933 L) wylatują czysto (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Kreator stałego Start/End G-code (5 szablonów, Diff vs Fabryczny, Test CLI)** — Buduje spersonalizowany Start/End G-code (Turbo Start + Poop Saver, Cichy Start, Hybrydowe Chłodzenie PEI, Z-Hop) z podglądem Diff linia po linii oraz opcjonalnym testem cięcia przez CLI Bambu Studio.
  - Pliki/moduły: `backend/gcode_studio/wizard_engine.py`, `backend/gcode_studio/router.py` (`/wizard/*`, `/save-printer-profile`), `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js` *(Dotyka: PC, Android)*
  - Zależności: Zostaje w pełnym zakresie (test CLI z wgranego pliku zamiast Biblioteki 3D) (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Menedżer profili Bambu Studio / OrcaSlicer (CRUD, Duplikaty, Diff JSON, ZIP, Cloud Sync)** — Zarządza plikami JSON profili w katalogu użytkownika slicera: edycja parametrów i raw JSON, zmiana typu stołu, zmiana nazwy, duplikowanie, porównywarka 2 profili JSON, usuwanie duplikatów, eksport/import `.zip`, przełącznik Cloud Sync oraz zamykanie procesu Bambu Studio.
  - Pliki/moduły: `backend/gcode_studio/router.py` (`/profiles*`), `backend/gcode_studio/engine.py`, `frontend/gcode_studio.js` *(Dotyka: PC)*
  - Zależności: Działa lokalnie na PC niezależnie od usuniętego Mostu Slicerów (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Pakiet Wież Kalibracyjnych (Temp, PA K, Flow %, Prędkość %, Wentylator %)** — Wstrzykuje kroki kalibracji (`M104`, `M900`, `M221`, `M220`, `M106`) w dowolny wgrany plik `.3mf`/`.gcode` i generuje tabelę linijki Z (mm → wartość).
  - Pliki/moduły: `backend/gcode_studio/calibration_towers.py`, `backend/gcode_studio/router.py` (`/tools/temp-tower`, `/tools/calibration-tower`), `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js` *(Dotyka: PC, Android)*
  - Zależności: Niezależne narzędzie Power Tools (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Inspektor Warstw X-Ray, Audyt Bezpieczeństwa (10 reguł) i Porównywarka 2× `.3mf`** — Rysuje 4 wykresy SVG warstw (dysza, stół, wentylator, prędkość/Z), weryfikuje 10 reguł bezpieczeństwa oraz porównuje dwa wgrane pliki `.3mf`/G-code.
  - Pliki/moduły: `backend/gcode_studio/gcode_inspector.py`, `backend/gcode_studio/router.py` (`/tools/inspect-layers`, `/tools/analyze`, `/tools/compare-3mf`), `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js` *(Dotyka: PC, Android)*
  - Zależności: Niezależny moduł analizy plików (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Planer Zdarzeń Wielowarstwowych (Multi-Layer Events)** — Wstrzykuje do pociętego pliku zdarzenia po numerze warstwy lub wysokości Z mm (pauzy `M400 U1`, zmiany koloru `M600`, sygnały `M1006`, zmiany temp/prędkości/nawiewu).
  - Pliki/moduły: `backend/gcode_studio/layer_events.py`, `backend/gcode_studio/router.py` (`/tools/inject-layer-events`), `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js` *(Dotyka: PC, Android)*
  - Zależności: Niezależny moduł w G-code Studio (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Kompozytor Melodii M1006, Jukebox (12 melodii) i Importer RTTTL** — Oferuje 12 wbudowanych melodii na brzęczyk A1/A1 mini, wizualny edytor nut z odsłuchem Web Audio / `winsound` oraz konwerter dzwonków RTTTL do G-code `M1006`.
  - Pliki/moduły: `backend/gcode_studio/melodies.py`, `backend/gcode_studio/melody_composer.py`, `backend/gcode_studio/router.py` (`/melodies/gcode`, `/melodies/parse-rtttl`), `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js` *(Dotyka: PC, Android)*
  - Zależności: Współpracuje z Kreatorem End G-code (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **4 Makra Serwisowe G-code (Cold-Pull, Heat-Soak, Wymiana Dyszy, Color-Flush)** — Generuje gotowe, pobieralne pliki `.gcode` dla wybranego modelu drukarki do czyszczenia dyszy, wygrzewania stołu/komory, bezpiecznej wymiany dyszy i przepłukania koloru.
  - Pliki/moduły: `frontend/gcode_studio.js` (`gsBuildUtilityMacroGcode`), `android/assets/www/gcode_studio_mobile.js` *(Dotyka: PC, Android)*
  - Zależności: Czysty kod frontendowy (PC + Android) (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Ściągawka 25 komend G-code Bambu Lab (PL + EN)** — Przeszukiwalna biblioteka referencyjna komend i snippetów G-code specyficznych dla drukarek Bambu Lab działająca offline.
  - Pliki/moduły: `backend/gcode_studio/gcode_reference.py`, `backend/gcode_studio/router.py` (`/reference`), `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js` *(Dotyka: PC, Android)*
  - Zależności: Samodzielny moduł danych statycznych (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Generator paczki Offline G-code Studio dla Androida** — Skrypt budujący plik JS z katalogiem G-code Studio na Androida *(odchudzony bez 124 profili druku i 27 profili filamentów)*.
  - Pliki/moduły: `scripts/export_gcode_studio_offline.py`, `android/assets/www/gcode_studio_offline.js`, `android/assets/www/gcode_studio_mobile.js` *(Dotyka: Android)*
  - Zależności: Zaktualizować eksport tak, aby pomijał usunięte profile druku i filamentów (**Niskie ryzyko**).

---

## 5. Flota Drukarek (Wyłącznie Bambu Lab; Multi-Vendor do usunięcia)

- [x] ZOSTAW | [ ] WYWAL | **Zarządzanie flotą drukarek Bambu Lab (1 lub wiele drukarek Bambu)** — Obsługuje dodawanie, edycję, test połączenia i przełączanie aktywnej drukarki z rodziny Bambu Lab (A1 mini, A1, P1P, P1S, X1C, X1E, H2D).
  - Pliki/moduły: `backend/printer_presets.py` (tylko presety Bambu), `backend/drivers/__init__.py`, `backend/drivers/base.py`, `backend/drivers/bambu_driver.py`, `backend/main.py` (`/api/printers*`, `/api/hardware/presets`), `frontend/index.html` (`modal-add-printer`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `printers`)*
  - Zależności: Rdzeń zarządzania drukarką/drukarkami Bambu (**Średnie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **35+ presetów sprzętowych non-Bambu i montowanie pojedynczej szpuli non-AMS** — Presety drukarek Creality, Voron, Elegoo, QIDI, Sovol, Prusa, Ender/Anycubic oraz endpointy montowania szpuli poza AMS.
  - Pliki/moduły: `backend/printer_presets.py` (sekcje non-Bambu), `backend/main.py` (`/api/printers/{id}/mount-spool`, `/api/printer/mount-spool`), `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Usuwane razem ze sterownikami non-Bambu (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Automatyczne skanowanie sieci LAN (LAN Auto-Discovery — uproszczone do Bambu Lab)** — Skanuje sieć lokalną w trybie read-only w poszukiwaniu drukarek Bambu Lab (SSDP / porty Bambu), aby ułatwić konfigurację bez ręcznego wpisywania IP.
  - Pliki/moduły: `backend/lan_discovery.py`, `backend/main.py` (`/api/printers/discover`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Usunąć z `lan_discovery.py` sondy Moonraker/PrusaLink/OctoPrint, zostawić wykrywanie Bambu (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Sterownik Klipper / Moonraker** — Łączy się po HTTP REST (port 7125) z drukarkami na Klipperze.
  - Pliki/moduły: `backend/drivers/moonraker_driver.py`, `backend/drivers/__init__.py`, `backend/printer_presets.py` *(Dotyka: PC, Android)*
  - Zależności: W pełni izolowany plik sterownika (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Sterownik PrusaLink (REST API v1)** — Obsługuje drukarki Prusa MK4/MK4S, Core One, XL i Mini+.
  - Pliki/moduły: `backend/drivers/prusalink_driver.py`, `backend/drivers/__init__.py`, `backend/printer_presets.py` *(Dotyka: PC, Android)*
  - Zależności: W pełni izolowany plik sterownika (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Sterownik OctoPrint / Marlin** — Uniwersalny sterownik REST API dla drukarek Marlin/Ender/Anycubic/Artillery.
  - Pliki/moduły: `backend/drivers/octoprint_driver.py`, `backend/drivers/__init__.py`, `backend/printer_presets.py` *(Dotyka: PC, Android)*
  - Zależności: W pełni izolowany plik sterownika (**Niskie ryzyko**).

---

## 6. Kamera na Żywo i AI Spaghetti Guard

- [x] ZOSTAW | [ ] WYWAL | **Kamera na żywo Bambu Lab (TLS port 6000 / RTSPS + MJPEG stream + snapshoty)** — Pobiera strumień wideo/klatki z kamery drukarki Bambu Lab i serwuje podgląd MJPEG oraz pojedyncze snapshoty dla PC, Androida i auto-zdjęcia po wydruku.
  - Pliki/moduły: `backend/camera_stream.py`, `backend/main.py` (`/api/camera/stream`, `/api/camera/snapshot`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Używane przez podgląd kamery na LIVE oraz `auto_finish_photo` (**Średnie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **AI Spaghetti Guard — Lokalny detektor CV v2 (Spaghetti / Blob / Oderwanie)** — Analizuje okresowo klatki z kamery lokalnymi algorytmami CV, zapisuje historię inspekcji i wysyła alerty.
  - Pliki/moduły: `backend/ai_guard.py`, `backend/main.py` (`/api/ai-guard/inspect`, `/api/ai-guard/logs`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `ai_guard_logs`)*
  - Zależności: Cały plik `backend/ai_guard.py` (1 145 L) i karta AI Guard wylatują czysto (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **AI Spaghetti Guard — Analiza w chmurze Google Gemini Vision API** — Wysyła podejrzane klatki z kamery do modelu Google Gemini Vision API (wraz z testem klucza `gemini_api_key`).
  - Pliki/moduły: `backend/ai_guard.py`, `backend/main.py` (`/api/ai-guard/test-key`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Wylatuje razem z `ai_guard.py` i `label_scanner.py` — całkowity brak zależności od Gemini API (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **AI Spaghetti Guard — Bezpiecznik Auto-Pauza** — Automatycznie wstrzymuje druk po wykryciu krytycznego błędu w trybie Pełnego LAN Developer Mode.
  - Pliki/moduły: `backend/ai_guard.py`, `backend/printer_hub.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Wylatuje razem z `ai_guard.py` (**Niskie ryzyko**).

---

## 7. Smart Home (Smart Plug) i System Powiadomień

- [ ] ZOSTAW | [x] WYWAL | **Smart Plug — Shelly (Gen1 / Gen2 / Gen3)** — Włącza/wyłącza gniazdko Shelly po LAN HTTP i odczytuje pobór mocy.
  - Pliki/moduły: `backend/smart_plug.py`, `backend/main.py` (`/api/smart-plug/*`), `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Wylatuje wraz z całym `backend/smart_plug.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Smart Plug — Tasmota / Nous** — Steruje gniazdkami Tasmota po LAN HTTP.
  - Pliki/moduły: `backend/smart_plug.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Wylatuje wraz z całym `backend/smart_plug.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Smart Plug — TP-Link Tapo i TP-Link Kasa** — Obsługuje gniazdka TP-Link Tapo i Kasa z uwierzytelnianiem.
  - Pliki/moduły: `backend/smart_plug.py`, `requirements.txt`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Zdejmuje zbędne biblioteki Tapo/Kasa z `requirements.txt` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Smart Plug — Tuya (Local Key + Device ID)** — Lokalnie steruje gniazdkami Tuya w sieci LAN.
  - Pliki/moduły: `backend/smart_plug.py`, `requirements.txt`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Zdejmuje `tinytuya` z `requirements.txt` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Smart Plug — Home Assistant** — Steruje encją przełącznika w Home Assistant przez REST API.
  - Pliki/moduły: `backend/smart_plug.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Wylatuje wraz z całym `backend/smart_plug.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Smart Plug — Własny Webhook HTTP** — Wywołuje zdefiniowany URL do włączania/wyłączania zasilania drukarki.
  - Pliki/moduły: `backend/smart_plug.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Wylatuje wraz z całym `backend/smart_plug.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Bezpieczne Nocne Auto-Off gniazdka Smart Plug** — Po ukończeniu druku czeka aż dysza ostygnie poniżej progu i odcina zasilanie.
  - Pliki/moduły: `backend/smart_plug.py`, `backend/printer_hub.py`, `backend/main.py` (`/api/smart-plug/auto-off`), `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Wylatuje razem z `backend/smart_plug.py` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Natywne powiadomienia Windows Toast** — Wyświetla systemowe dymki Windows 10/11 o zakończeniu/błędzie druku, niskiej szpuli, ostygnięciu stołu, suszeniu, serwisie i statusie offline/online.
  - Pliki/moduły: `backend/notifier.py`, `desktop_app.py`, `backend/main.py` (`/api/notifications/test`) *(Dotyka: PC)*
  - Zależności: Jeden z głównych kanałów `notifier.py` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Centrum powiadomień w przeglądarce i sygnały dźwiękowe** — Przechowuje historię zdarzeń w bazie, wyświetla dzwoneczek/modal powiadomień, powiadomienia Web Notifications oraz odtwarza dźwięki alarmowe.
  - Pliki/moduły: `backend/notifier.py`, `backend/main.py` (`/api/notifications*`), `frontend/index.html` (`modal-notifs`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `notifications`)*
  - Zależności: Zasila wszystkie zdarzenia z `printer_hub.py` i serwisu (**Średnie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Asystent głosowy powiadomień (TTS)** — Odczytuje na głos komunikaty przez Web Speech API (PC) oraz Android `TextToSpeech` (`speakText`/`speakPolish`).
  - Pliki/moduły: `frontend/app.js`, `frontend/i18n.js`, `frontend/index.html`, `android/assets/www/index.html`, `android/src/app/bambuspool/MainActivity.java` *(Dotyka: PC, Android)*
  - Zależności: Czysty dodatek w warstwie UI; zero powiązań z backendem (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Powiadomienia Push `ntfy.sh`** — Wysyła powiadomienia push na telefon lub przeglądarkę przez wybrany temat `ntfy.sh` bez zakładania konta.
  - Pliki/moduły: `backend/notifier.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Lekki kanał HTTP w `notifier.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Powiadomienia Discord Webhook** — Wysyła embedy ze statusem wydruków na kanał Discord.
  - Pliki/moduły: `backend/notifier.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Izolowany kanał w `notifier.py` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Cisza Nocna (Quiet Hours)** — Wycisza w zadanych godzinach (domyślnie 22:00–07:00) niekrytyczne powiadomienia (etapy, kamienie milowe %).
  - Pliki/moduły: `backend/notifier.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Prosty filtr czasowy wewnątrz `notifier.py` (**Niskie ryzyko**).

---

## 8. Biblioteka 3D, Most Slicerów i Kolejka Wydruków *(CAŁA SEKCJA DO USUNIĘCIA)*

- [ ] ZOSTAW | [x] WYWAL | **Biblioteka Modeli 3D i silnik geometrii (izometryczne miniatury 3D)** — Przechowuje lokalnie pliki `.stl`/`.3mf`/`.step`/`.obj`/`.zip`, renderuje izometryczne miniatury 3D i wylicza wymiary/objętość.
  - Pliki/moduły: `backend/mesh_engine.py`, `backend/main.py` (`/api/library*`), `frontend/index.html` (`studio-pane-library`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `model_library`)*
  - Zależności: Usunąć odwołania selektora biblioteki w G-code Studio (zostaje bezpośredni upload pliku) (**Średnie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Interaktywny Podgląd 3D (3D Mesh Viewer)** — Pozwala obracać siatkę 3D modelu w oknie modalnym na PC i Androidzie.
  - Pliki/moduły: `backend/mesh_engine.py`, `backend/main.py` (`/api/library/{id}/mesh`), `frontend/index.html` (`modal-3d-viewer`), `frontend/app.js`, `android/assets/www/index.html` (`mob-3d-modal`) *(Dotyka: PC, Android)*
  - Zależności: Wylatuje razem z `mesh_engine.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Obserwator folderu Pobrane Windows (`Downloads Watcher`)** — Automatycznie przechwytuje nowo pobrane modele 3D z folderu Pobrane do Biblioteki.
  - Pliki/moduły: `backend/mesh_engine.py`, `backend/main.py` (`/api/library/scan-downloads`), `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Wylatuje razem z `mesh_engine.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Multi-Model Plate Filler & Packager** — Proponuje mniejsze modele z Biblioteki do dopakowania płyty i otwiera zestaw modeli w slicerze.
  - Pliki/moduły: `backend/mesh_engine.py`, `backend/bambu_studio.py`, `backend/main.py` (`/api/library/plate-filler-suggestions`, `/api/library/open-plate`), `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Wylatuje razem z `mesh_engine.py` i `bambu_studio.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Pre-Flight Check `.3mf`** — Porównuje zapotrzebowanie kolorów z `.gcode.3mf` ze stanem szpul w AMS i sprawdza dyszę przed drukiem.
  - Pliki/moduły: `backend/preflight_and_spoolman.py` (część Pre-Flight), `backend/main.py` (`/api/preflight/check-3mf`, `/api/studio/analyze-3mf`), `frontend/index.html` (`modal-preflight`), `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Zostawić w `preflight_and_spoolman.py` wyłącznie importer Spoolman (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Most Slicerów (Bambu Studio, OrcaSlicer, PrusaSlicer, Creality Print)** — Eksportuje i synchronizuje szpule do presetów slicerów, wstrzykuje sloty AMS, importuje kalibracje i otwiera projekty w slicerach.
  - Pliki/moduły: `backend/bambu_studio.py`, `backend/slicer_bridge.py`, `backend/main.py` (`/api/slicers/*`, `/api/studio/*`, `/api/prints/{id}/reopen-studio`), `frontend/index.html` (`studio-pane-slicers`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Całe pliki `bambu_studio.py` (1 600 L) i `slicer_bridge.py` (981 L) wylatują; w Sekcji 9 przyciski modeli otwierają link w przeglądarce (**Średnie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Kolejka Wydruków (Print Queue)** — Planuje listę przyszłych wydruków z przypisaniem szpuli, modelu i priorytetu.
  - Pliki/moduły: `backend/main.py` (`/api/queue*`), `frontend/index.html` (`studio-pane-queue`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `print_queue`)*
  - Zależności: Odpiąć czyszczenie kolejki w `finish_spool` i sekcję kolejki w `/api/mobile/bundle` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Bookmarklet przeglądarki (łapanie modeli ze stron WWW)** — Zakładka JS wysyłająca link modelu 3D ze stron WWW do Biblioteki.
  - Pliki/moduły: `backend/main.py` (`/api/bookmarklet/add`), `frontend/index.html`, `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Wylatuje razem z Biblioteką 3D (**Niskie ryzyko**).

---

## 9. Wyszukiwarka 3D, Odkrywanie i Rekomendacje *(ZOSTAJE — linki otwierane w przeglądarce)*

- [x] ZOSTAW | [ ] WYWAL | **Meta-wyszukiwarka 3D (6+1 silników: MakerWorld, Printables, Thangs, MyMiniFactory, GitHub/NASA, Smithsonian + Thingiverse API)** — Jednocześnie przeszukuje portale z modelami 3D z dwujęzycznym rozszerzaniem zapytań PL↔EN, 24 filtrami PRO, dopasowaniem do posiadanych szpul/końcówek, inspektorem szczegółów i zakładkami ulubionych modeli *(przyciski otwierają stronę modelu w przeglądarce zamiast w Slicerze/Bibliotece)*.
  - Pliki/moduły: `backend/model_hub.py`, `backend/main.py` (`/api/models/*` bez `/open`), `frontend/index.html` (`tab-models`, `models-pane-search`, `modal-model-inspect`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `saved_models`, `translation_cache`, `model_meta_cache`)*
  - Zależności: Odpiąć akcje „Otwórz w Bambu Studio / Dodaj do Biblioteki / Dodaj do Kolejki” i zastąpić otwieraniem zewnętrznego URL (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Silnik spersonalizowanych rekomendacji „Dla Ciebie” i „Podobne modele”** — Generuje 200+ propozycji modeli dopasowanych do posiadanych szpul, kolorów i historii druku z obsługą preferencji tematycznych, kart na pulpicie i odrzucania propozycji.
  - Pliki/moduły: `backend/recommendation_engine.py`, `backend/main.py` (`/api/recommendations*`), `frontend/index.html` (`models-pane-picks`, `modal-similar-models`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `dismissed_recommendations`)*
  - Zależności: Linki rekomendacji otwierają się w przeglądarce (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Radar Trendów, 48 Kategorii (8 Działów) i 264 Pomysły / Blueprints** — Prezentuje kuratorowany katalog 48 kategorii tematycznych, 264 gotowych pomysłów na wydruki oraz radar trendów i wyzwań społeczności.
  - Pliki/moduły: `backend/categories_catalog.py`, `backend/inspiration_hub.py`, `backend/main.py` (`/api/catalogs/categories`, `/api/discover`), `frontend/index.html` (`models-pane-radar`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Współdzieli część danych z pozostawionym modułem RPG (**Niskie ryzyko**).

---

## 10. Wycena, Zlecenia Klientów, Statystyki i Serwis

- [ ] ZOSTAW | [x] WYWAL | **Kalkulator wyceny wydruku i Karta Wyceny PDF/Druk (`/quote/sheet`) + Taryfa nocna / G12** — Liczy komercyjną wycenę wydruku (amortyzacja, robocizna, marża, VAT, taryfa nocna/G12) oraz generuje arkusz do druku/PDF.
  - Pliki/moduły: `backend/qr_nfc_pricing.py`, `backend/main.py` (`/api/pricing/calculate`, `/quote/sheet`), `frontend/index.html` (`modal-quote`), `frontend/app.js`, `android/assets/www/index.html`, `android/res/xml/shortcuts.xml` (`sc_quote`) *(Dotyka: PC, Android)*
  - Zależności: Cały plik `backend/qr_nfc_pricing.py` (834 L) wylatuje; w historii/statystykach zostają proste koszty z 1 stawki kWh i mocy drukarki W (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Moduł Zleceń Klientów i kalkulator ROI drukarki** — Rejestruje zamówienia od klientów/znajomych ze statusami oraz liczy zwrot inwestycji zakupu drukarki.
  - Pliki/moduły: `backend/main.py` (`/api/orders*`), `frontend/index.html` (`maint-pane-orders`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `client_orders`)*
  - Zależności: W pełni izolowany moduł i podzakładka w Serwisie (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Statystyki, Analityka i Heatmapa 7×4** — Przedstawia wykresy zużycia filamentu, prostych kosztów prądu (1 stawka kWh + moc W) i materiału w okresach (7/30/90/365/All), heatmapę aktywności druku 7×4 oraz wartość magazynu.
  - Pliki/moduły: `backend/main.py` (`/api/analytics`), `frontend/index.html` (`maint-pane-analytics`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `prints`, `spools`)*
  - Zależności: Czyta wyłącznie tabele `prints` i `spools` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Harmonogram Konserwacji (Maintenance) i Licznik Motogodzin** — Śledzi okresowe czynności serwisowe wg godzin pracy drukarki, zapisuje logi wykonań, ostrzega przed terminem i pozwala ustawić ręczny offset motogodzin.
  - Pliki/moduły: `backend/main.py` (`/api/maintenance*`, `/api/printer/hours-offset`), `frontend/index.html` (`tab-maintenance`, `maint-pane-service`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `maintenance_items`, `maintenance_logs`, `printers`)*
  - Zależności: Własne tabele + powiadomienie `notify_maintenance_due` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Licznik mycia płyty PEI** — Zlicza wydruki od ostatniego umycia płyty PEI i przypomina o myciu po przekroczeniu `pei_wash_interval_prints`.
  - Pliki/moduły: `backend/printer_hub.py`, `backend/main.py`, `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB: `settings`)*
  - Zależności: Lekki licznik inkrementowany po druku (**Niskie ryzyko**).

---

## 11. RPG / Gamifikacja, Poradniki 3D, Print Doctor i Kalkulatory

- [x] ZOSTAW | [ ] WYWAL | **System RPG i Gamifikacji MAX (16 drzewek, 60 wyzwań, 50 rang, 12 odznak, Weekly Boss)** — Zamienia historię druku i oszczędność filamentu w grę z punktami XP, drzewkami umiejętności, wyzwaniami, rangami, odznakami i seriami (streaks).
  - Pliki/moduły: `backend/rpg_catalog.py`, `backend/recommendation_engine.py`, `backend/inspiration_hub.py`, `frontend/index.html` (`tab-rpg`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Zostaje w pełnym zakresie z przełącznikiem `gamification_enabled` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **53 dwujęzyczne Poradniki 3D (Baza Wiedzy PL + EN)** — Zbiór 53 praktycznych poradników podzielonych tematycznie z wbudowaną wyszukiwarką.
  - Pliki/moduły: `frontend/studio_guides_extra.js` (treści poradników), `frontend/index.html` (`studio-pane-cheatsheets`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Zostaje; po wycięciu Print Doctora usunąć z `studio_guides_extra.js` tylko dane `getStudioPrintDoctorData` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Print Doctor (Interaktywna diagnostyka 12 usterek druku)** — Interaktywna diagnostyka objaw → materiał → parametry naprawy w zakładce Poradników.
  - Pliki/moduły: `frontend/studio_guides_extra.js` (`getStudioPrintDoctorData`), `frontend/app.js` (`renderStudioPrintDoctor`, `toggleStudioPrintDoctor`), `frontend/index.html` (`studio-cs-diag`) *(Dotyka: PC)*
  - Zależności: Czysty komponent UI wewnątrz Poradników (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **6 Szybkich Kalkulatorów 3D (Flow, Volumetric Flow, Dysza/Warstwa, Śruby M2–M6, Symulator Poop AMS, Porównywarka Materiałów)** — Zestaw 6 kalkulatorów warsztatowych w zakładce Poradników.
  - Pliki/moduły: `frontend/app.js` (`renderStudioGuideCalcs`, `toggleStudioGuideCalcs`), `frontend/index.html` (`studio-cs-calcs`) *(Dotyka: PC)*
  - Zależności: Czysty komponent UI wewnątrz Poradników (**Niskie ryzyko**).

---

## 12. Aplikacja Desktopowa Windows (PC Shell & UX)

- [x] ZOSTAW | [ ] WYWAL | **Natywne okno desktopowe Windows (Edge WebView2), Autostart i Zasobnik systemowy (Tray)** — Uruchamia SpoolPilot jako natywną aplikację Windows (`pywebview`), obsługuje autostart przy logowaniu, minimalizację do zasobnika oraz dynamiczną ikonę Tray z pierścieniem postępu %.
  - Pliki/moduły: `desktop_app.py`, `run_server.py`, `installer.iss`, `Otworz-BambuSpool.cmd`, `start-background.vbs`, `restart-server.ps1`, `stop-server.ps1` *(Dotyka: PC)*
  - Zależności: Główna powłoka uruchomieniowa na Windows (**Średnie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Pływające okienko Mini-HUD (`Always-on-Top`)** — Kompaktowe okienko zawsze na wierzchu pulpitu pokazujące postęp druku, temperatury i podgląd kamery.
  - Pliki/moduły: `desktop_app.py` (okno Mini-HUD + akcja w Trayu), `backend/main.py` (`/mini-hud`), `frontend/index.html`, `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Samodzielny endpoint HTML + okienko potomne w `desktop_app.py` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Globalna wyszukiwarka (`Ctrl+K`) i Mapa Wszystkich Funkcji (`modal-feature-map`)** — Omnibox wyszukujący wszystkie pozostałe funkcje, szpule, wydruki i modele oraz interaktywna mapa modułów aplikacji.
  - Pliki/moduły: `frontend/index.html` (`modal-feature-map`), `frontend/app.js`, `android/assets/www/index.html` (`toggleMobGlobalSearch`) *(Dotyka: PC, Android)*
  - Zależności: Zaktualizować indeks wyszukiwarki i mapę funkcji o usunięte moduły (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Tryb Czysty vs Ekspert, Motywy (Dark/OLED/Light), Gęstość UI oraz Wielojęzyczność PL + EN** — Przełącza widok uproszczony vs pełny, 3 motywy, gęstość interfejsu oraz obsługuje 2 języki (`PL` + `EN`).
  - Pliki/moduły: `frontend/i18n.js` (`en`, `pl`), `frontend/styles.css`, `frontend/app.js`, `android/assets/www/index.html`, `backend/gcode_studio/i18n_en.py` *(Dotyka: PC, Android)*
  - Zależności: Główna warstwa prezentacji (**Średnie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Dodatkowe 4 języki i18n (`DE`, `ES`, `FR`, `CS`)** — Tłumaczenia interfejsu na niemiecki, hiszpański, francuski i czeski.
  - Pliki/moduły: `frontend/i18n.js` (słowniki `de`, `es`, `fr`, `cs`), `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Ograniczenie `SUPPORTED_LANGS` do `["en", "pl"]` z bezpiecznym fallbackiem do `en` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Wbudowane instrukcje PDF offline (PL + EN) i generatory PDF** — Serwuje wbudowane podręczniki PDF (`/docs/manual*.pdf`) oraz zawiera skrypty ich generowania.
  - Pliki/moduły: `backend/main.py` (`/docs/manual*.pdf`), `docs/SpoolPilot_Instrukcja_PC_Windows.pdf`, `docs/SpoolPilot_Manual_PC_Windows_EN.pdf`, `scripts/generate_manual_pdf.py`, `scripts/generate_manual_pdf_en.py`, `installer.iss` *(Dotyka: PC)*
  - Zależności: Całkowicie niezależne pliki statyczne i skrypty (1 355 L + 2 pliki PDF) (**Niskie ryzyko**).

---

## 13. Aplikacja Android Companion (Natywna + WebView)

- [x] ZOSTAW | [ ] WYWAL | **Parowanie QR PC ↔ Android (`pc_pair_token`, `/pair`, skaner QR)** — Generuje na PC kod QR z adresem LAN, Tailscale i tokenem `pc_pair_token` (z rotacją tokenu) oraz obsługuje skanowanie QR/galerię na telefonie.
  - Pliki/moduły: `backend/main.py` (`/api/mobile/pair-*`, `/pair`), `frontend/index.html` (`modal-pair-phone`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Krytyczne dla połączenia i autoryzacji Android ↔ PC (**Wysokie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Samo-hostowanie instalatorów na serwerze PC (`/download/apk`, `/download/setup`)** — Serwowanie plików instalacyjnych APK/EXE wprost z serwera PC (zakładka „Download APK” w modalu parowania).
  - Pliki/moduły: `backend/main.py` (`/api/downloads/info`, `/download/apk`, `/download/setup`), `frontend/index.html` (druga zakładka `modal-pair-phone`), `frontend/app.js` *(Dotyka: PC)*
  - Zależności: Niezależne 3 endpointy w `main.py` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **4 tryby sieciowe Androida i 2-kierunkowa synchronizacja Offline (`bundle` + `sync-ops`)** — Zapewnia pracę telefonu przez Wi-Fi LAN PC, Tailscale VPN, 4G/5G Bambu Cloud oraz tryb Samodzielny Offline z idempotentnym scalaniem kolejki zmian offline.
  - Pliki/moduły: `backend/main.py` (`/api/mobile/bundle`, `/api/mobile/sync-ops`), `android/assets/www/index.html`, `android/src/app/bambuspool/MainActivity.java` *(Dotyka: PC, Android, DB: `processed_sync_ops`)*
  - Zależności: Rdzeń architektury Android Companion (odchudzić payload `bundle` o usunięte moduły) (**Wysokie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Natywny klient Direct LAN MQTT na Androidzie (`MqttHelper.java`)** — Pozwala telefonowi łączyć się bezpośrednio z drukarką Bambu po LAN TLS (port 8883) przy wyłączonym komputerze PC.
  - Pliki/moduły: `android/src/app/bambuspool/MqttHelper.java`, `android/src/app/bambuspool/MainActivity.java`, `android/assets/www/index.html` *(Dotyka: Android)*
  - Zależności: Używane w trybie „PC OFF + Android ON” (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Usługa tła Androida i Pasek Ekranu Blokady (`PrintProgressService`)** — Działająca w tle usługa Foreground Service (z `BootReceiver` i `NotificationActionReceiver`) utrzymująca stałe powiadomienie z postępem, warstwą, ETA i temperaturami.
  - Pliki/moduły: `android/src/app/bambuspool/PrintProgressService.java`, `android/src/app/bambuspool/BootReceiver.java`, `android/src/app/bambuspool/NotificationActionReceiver.java`, `android/AndroidManifest.xml` *(Dotyka: Android)*
  - Zależności: Zasila danymi w tle także 4 widżety pulpitu Androida (**Średnie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Widżet Android: `MiniPrinterWidget` (2×1)** — Kompaktowy kafelek ekranu głównego pokazujący status i postęp % drukarki.
  - Pliki/moduły: `android/src/app/bambuspool/MiniPrinterWidget.java`, `android/res/layout/widget_mini.xml`, `android/res/xml/widget_info_mini.xml`, `android/AndroidManifest.xml` *(Dotyka: Android)*
  - Zależności: Niezależny provider widżetu (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Widżet Android: `SlimStatusWidget` (4×1)** — Smukły pasek poziomy na ekran główny z paskiem postępu i ETA.
  - Pliki/moduły: `android/src/app/bambuspool/SlimStatusWidget.java`, `android/res/layout/widget_slim.xml`, `android/res/xml/widget_info_slim.xml`, `android/AndroidManifest.xml` *(Dotyka: Android)*
  - Zależności: Niezależny provider widżetu (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Widżet Android: `PrinterAppWidget` (4×2)** — Pełna karta pulpitu z temperaturami dyszy/stołu, warstwami, ETA i statusem drukarki.
  - Pliki/moduły: `android/src/app/bambuspool/PrinterAppWidget.java`, `android/res/layout/widget_printer.xml`, `android/res/xml/widget_info.xml`, `android/AndroidManifest.xml` *(Dotyka: Android)*
  - Zależności: Zawiera bazowe helpery aktualizacji dla pozostałych widżetów (**Średnie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Widżet Android: `SpoolRackWidget`** — Widżet ekranu głównego wyświetlający 4 sloty AMS z kolorami i pozostałą liczbą gramów.
  - Pliki/moduły: `android/src/app/bambuspool/SpoolRackWidget.java`, `android/res/layout/widget_spool_rack.xml`, `android/res/xml/widget_info_spool_rack.xml`, `android/AndroidManifest.xml` *(Dotyka: Android)*
  - Zależności: Niezależny provider widżetu (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Natywna obsługa tagów NFC (NTAG213/215) na Androidzie** — Programowanie i odczyt naklejek NFC z ID szpuli jednym zbliżeniem telefonu.
  - Pliki/moduły: `android/src/app/bambuspool/MainActivity.java` (`isNfcSupported`, `armNfcWrite`, `cancelNfcWrite`), `android/AndroidManifest.xml`, `android/assets/www/index.html` *(Dotyka: Android)*
  - Zależności: Samodzielny mostek NFC w `MainActivity.java` (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Natywne integracje Androida (Bambu Handy, skróty Live/Szukaj/Szpule, SAF Backup, Udostępnianie, Auto-update APK)** — Przycisk 1-klik otwarcia Bambu Handy, 3 skróty launchera *(bez usuniętego `sc_quote`)*, systemowy SAF picker do backupów JSON, udostępnianie, wibracje i samoaktualizacja APK *(bez usuniętych `speakText`/`speakPolish` i `captureSpoolLabelPhoto`)*.
  - Pliki/moduły: `android/res/xml/shortcuts.xml`, `android/src/app/bambuspool/MainActivity.java`, `android/assets/www/index.html`, `build_apk.ps1`, `scripts/build_apk_linux.py` *(Dotyka: Android)*
  - Zależności: Usunąć w `MainActivity.java` i `shortcuts.xml` wyłącznie usunięte mostki (NFC, TTS, kamera AI etykiet, `sc_quote`) (**Niskie ryzyko**).

---

## 14. Wtyczka Elgato Stream Deck SDK v2 *(CAŁA SEKCJA DO USUNIĘCIA)*

- [ ] ZOSTAW | [x] WYWAL | **Rdzeń wtyczki Elgato Stream Deck SDK v2 + Property Inspector + Stream Deck+ (Dial/Strip)** — Cały katalog wtyczki, skrypt budowania `.streamDeckPlugin`, endpoint statusowy i obsługa w Auto-Updaterze / CI.
  - Pliki/moduły: `backend/main.py` (`/api/streamdeck/status`, `/api/updater/download-streamdeck`), `backend/updater.py`, `integrations/streamdeck/` *(cały katalog)*, `.github/workflows/*.yml` *(Dotyka: PC, Stream Deck)*
  - Zależności: W 100% odseparowany katalog (~2 600 L) + 2 endpointy (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Stream Deck: Kafelek `Print Progress & ETA` (`com.spoolpilot.progress`)** — Kafelek postępu, warstwy i ETA.
  - Pliki/moduły: `integrations/streamdeck/com.spoolpilot.sdPlugin/` *(Dotyka: Stream Deck)*
  - Zależności: Wylatuje z całym katalogiem `integrations/streamdeck/` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Stream Deck: Kafelek `Nozzle & Bed Temps` (`com.spoolpilot.temps`)** — Kafelek temperatur dyszy i stołu PEI.
  - Pliki/moduły: `integrations/streamdeck/com.spoolpilot.sdPlugin/` *(Dotyka: Stream Deck)*
  - Zależności: Wylatuje z całym katalogiem `integrations/streamdeck/` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Stream Deck: Kafelek `Spool / AMS Slot` (`com.spoolpilot.spool`)** — Kafelek wybranego slotu AMS.
  - Pliki/moduły: `integrations/streamdeck/com.spoolpilot.sdPlugin/` *(Dotyka: Stream Deck)*
  - Zależności: Wylatuje z całym katalogiem `integrations/streamdeck/` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Stream Deck: Kafelek `Chamber LED` (`com.spoolpilot.led`)** — Kafelek przełączania LED komory.
  - Pliki/moduły: `integrations/streamdeck/com.spoolpilot.sdPlugin/` *(Dotyka: Stream Deck)*
  - Zależności: Wylatuje z całym katalogiem `integrations/streamdeck/` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Stream Deck: Kafelek `Safe Pause / Resume` (`com.spoolpilot.pause`)** — Kafelek bezpiecznej pauzy z przytrzymaniem.
  - Pliki/moduły: `integrations/streamdeck/com.spoolpilot.sdPlugin/` *(Dotyka: Stream Deck)*
  - Zależności: Wylatuje z całym katalogiem `integrations/streamdeck/` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Stream Deck: Kafelek `AI Spaghetti Guard` (`com.spoolpilot.aiguard`)** — Kafelek statusu i skanu AI Spaghetti Guard.
  - Pliki/moduły: `integrations/streamdeck/com.spoolpilot.sdPlugin/` *(Dotyka: Stream Deck)*
  - Zależności: Wylatuje z całym katalogiem `integrations/streamdeck/` (**Niskie ryzyko**).

---

## 15. Kopie Zapasowe, Eksporty i Auto-Aktualizator

- [x] ZOSTAW | [ ] WYWAL | **Lokalne atomowe kopie zapasowe SQLite `.zip` (SHA-256), przywracanie bazy i eksport przenośny JSON** — Tworzy zweryfikowane sumą SHA-256 archiwa `.zip` (automatycznie po druku, cyklicznie i na żądanie z rotacją), pozwala pobierać SQLite, przywracać bazę i eksportować przenośny JSON dla Androida.
  - Pliki/moduły: `backend/backup_sync.py`, `backend/main.py` (`/api/backup/download`, `/api/backup/export-json`, `/api/backups/overview`, `/api/backups/run`, `/api/backups/restore`, `/api/system/reveal-path`), `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android, DB)*
  - Zależności: Używane też przez Auto-Updater przed aktualizacją (**Średnie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Replikacja kopii do lokalnych folderów chmur (Dokumenty, Google Drive, OneDrive, Dropbox lokalny, MEGA)** — Automatycznie wykrywa lokalne foldery chmurowe na Windows i kopiuje tam najnowsze archiwa `.zip`.
  - Pliki/moduły: `backend/backup_sync.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Część `backup_sync.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Zdalny backup przez Dropbox API** — Wysyła kopie zapasowe przez REST API z użyciem `dropbox_access_token`.
  - Pliki/moduły: `backend/backup_sync.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Izolowany target w `backup_sync.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Zdalny backup przez WebDAV (Nextcloud / Synology / własny NAS)** — Wysyła kopie zapasowe na serwer WebDAV z loginem i hasłem.
  - Pliki/moduły: `backend/backup_sync.py`, `frontend/index.html`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Izolowany target w `backup_sync.py` (**Niskie ryzyko**).

- [ ] ZOSTAW | [x] WYWAL | **Eksporty CSV dla Excela (wydruki, szpule, zlecenia)** — Generuje arkusze CSV z konfigurowalnym separatorem (`;` / `,`).
  - Pliki/moduły: `backend/backup_sync.py`, `backend/main.py` (`/api/backups/export-csv`, `/api/prints/export/csv`, `/api/spools/export/csv`, `/api/orders/export/csv`), `frontend/app.js`, `android/assets/www/index.html` *(Dotyka: PC, Android)*
  - Zależności: Zostaje eksport przenośny JSON; wszystkie 4 endpointy CSV wylatują (**Niskie ryzyko**).

- [x] ZOSTAW | [ ] WYWAL | **Auto-Aktualizator GitHub Releases (kanały Stable vs Alpha dla PC `.exe` i Android `.apk`)** — Sprawdza nowe wydania na GitHubie, wyświetla Release Notes, robi automatyczny backup SQLite i pobiera/instaluje aktualizację PC lub Android *(bez usuniętego `.streamDeckPlugin`)*.
  - Pliki/moduły: `backend/updater.py`, `backend/main.py` (`/api/updater/check`, `/api/updater/status`, `/api/updater/install-windows`, `/api/updater/downloads/{filename}`), `frontend/index.html` (`modal-updater-notes`), `frontend/app.js`, `android/assets/www/index.html`, `android/src/app/bambuspool/MainActivity.java` (`downloadAndInstallUpdate`) *(Dotyka: PC, Android)*
  - Zależności: Samodzielny moduł `updater.py` (**Niskie ryzyko**).

---

## Podsumowanie: Wszystkie 131 (+6 z kodu) Kluczy Ustawień — ZOSTAW vs WYWAL

> **Legenda:** `✅ ZOSTAW` = klucz zostaje w `DEFAULT_SETTINGS` i UI • `❌ WYWAL` = klucz znika z `DEFAULT_SETTINGS`, `PATCH /api/settings` i UI (w istniejących bazach użytkowników stary wiersz w `settings` jest bezpiecznie ignorowany).
> Klucze oznaczone `*[kod]*` występowały w kodzie (`db.py` / `patch_settings`) poza tabelą 131 kluczy z dokumentacji. Klucze `*(read-only)*` są w `DEFAULT_SETTINGS`, ale zapisywane wyłącznie przez backend.

### 1. Rdzeń Bambu Lab, Telemetria LIVE i Sterowanie Drukarką — **10 ZOSTAW / 0 WYWAL**
- ✅ **ZOSTAW (9 + 1 *[kod]*):** `cloud_sync_enabled`, `cloud_sync_interval_sec`, `bambu_cloud_region`, `auto_create_rfid_spools`, `cloud_baseline_task_id` *[kod]*, `active_fan_until_bed_cooled`, `bed_cooled_temp_c`, `auto_clear_finished_after_cooldown`, `blink_led_on_finish`, `auto_finish_photo`

### 2. Narzędzia AMS i Wykorzystanie Końcówki Szpuli — **0 ZOSTAW / 3 WYWAL**
- ❌ **WYWAL (2 + 1 *[kod]*):** `notify_ams_humidity`, `ams_humidity_alert_pct`, `disable_ams_auto_unload` *[kod]*

### 3. Magazyn Szpul, Liczenie Filamentu v2, Suszenie i Skanery — **24 ZOSTAW / 0 WYWAL**
- ✅ **ZOSTAW (24):**
  - Liczenie v2 & Kalibracja EMA (14): `dynamic_gcode_overhead`, `m983_flow_cal_overhead_g`, `per_print_overhead_g`, `waste_multiplier_pct`, `auto_calibrate_waste_factor`, `per_material_calibration`, `use_density_correction`, `ams_change_waste_g`, `track_manual_load_purge`, `manual_load_purge_g`, `material_waste_factors_json` *(read-only)*, `waste_calibration_samples` *(read-only)*, `waste_last_calibrated_at` *(read-only)*, `waste_last_drift_g` *(read-only)*
  - Magazyn szpul i Refille (5): `low_spool_threshold_g`, `auto_archive_empty_g`, `default_spool_tare_g`, `default_filament_diameter_mm`, `extra_reusable_spools`
  - Lista zakupów i Burn-Rate (1): `reorder_lead_days`
  - Suszenie filamentu (4): `dry_days_pa_tpu`, `dry_days_petg_abs`, `dry_days_petg_tpu`, `dry_days_pla`

### 4. G-code Studio — **0 kluczy**
- *(Brak kluczy w tabeli `settings`).*

### 5. Flota Drukarek — **0 kluczy**
- *(Konfiguracja floty Bambu przechowywana w tabeli `printers`).*

### 6. Kamera na Żywo i AI Spaghetti Guard — **0 ZOSTAW / 6 WYWAL**
- ❌ **WYWAL (6):** `ai_guard_enabled`, `ai_guard_interval_sec`, `ai_guard_sensitivity`, `ai_guard_auto_pause`, `ai_guard_auto_light`, `gemini_api_key`

### 7. Smart Home (Smart Plug) i System Powiadomień — **17 ZOSTAW / 11 WYWAL**
- ✅ **ZOSTAW (17):** `quiet_hours_enabled`, `quiet_hours_start`, `quiet_hours_end`, `notify_windows_toast`, `notify_browser`, `notify_sound`, `ntfy_topic`, `notify_print_finish`, `notify_print_failed`, `notify_stage_changes`, `notify_progress_milestones`, `notify_bed_cooled`, `notify_drying_reminder`, `notify_low_spool`, `notify_maintenance_due`, `notify_printer_offline`, `notify_printer_online`
- ❌ **WYWAL (11):** `smart_plug_enabled`, `smart_plug_type`, `smart_plug_ip`, `smart_plug_user`, `smart_plug_password`, `smart_plug_device_id`, `smart_plug_local_key`, `smart_plug_auto_off_night`, `smart_plug_off_nozzle_c`, `voice_tts_enabled`, `discord_webhook_url`

### 8. Biblioteka 3D, Most Slicerów i Kolejka Wydruków — **0 ZOSTAW / 12 WYWAL**
- ❌ **WYWAL (12):** `watch_windows_downloads`, `auto_open_caught_in_studio`, `preferred_slicer`, `export_all_slicers`, `studio_inject_ams_spools`, `studio_auto_sync_spools`, `studio_sync_interval_min`, `studio_weight_in_preset_name`, `last_studio_sync_at` *(read-only)*, `last_studio_filament_sync_at` *(read-only)*, `last_studio_sync_count` *(read-only)*, `last_studio_filament_sync_count` *(read-only)*

### 9. Wyszukiwarka 3D, Odkrywanie i Rekomendacje — **4 ZOSTAW / 0 WYWAL**
- ✅ **ZOSTAW (4):** `search_bilingual_enabled`, `search_default_sort`, `thingiverse_api_token`, `rec_preferred_themes`

### 10. Wycena, Zlecenia Klientów, Statystyki i Serwis — **7 ZOSTAW / 15 WYWAL**
- ✅ **ZOSTAW (7):** `currency`, `default_cost_per_kg`, `energy_cost_per_kwh`, `printer_avg_watts`, `prints_since_pei_wash`, `pei_wash_interval_prints`, `maintenance_warn_before_hours`
- ❌ **WYWAL (11 + 4 *[kod]*):** `energy_night_tariff_enabled`, `energy_night_rate_kwh`, `energy_night_start`, `energy_night_end`, `energy_g12_midday_enabled` *[kod]*, `energy_g12_midday_start` *[kod]*, `energy_g12_midday_end` *[kod]*, `energy_g12_weekend_enabled` *[kod]*, `machine_depreciation_pln_h`, `labor_rate_pln_h`, `printer_purchase_price_pln`, `quote_default_margin_pct`, `quote_default_vat_pct`, `quote_default_waste_pct`, `quote_default_risk_pct`

### 11. RPG / Gamifikacja, Poradniki 3D, Print Doctor i Kalkulatory — **1 ZOSTAW / 0 WYWAL**
- ✅ **ZOSTAW (1):** `gamification_enabled`

### 12. Aplikacja Desktopowa Windows (PC Shell & UX) — **7 ZOSTAW / 0 WYWAL**
- ✅ **ZOSTAW (7):** `language` *(tylko `en`/`pl`)*, `ui_experience_mode`, `ui_theme`, `ui_density`, `temp_unit`, `start_with_windows`, `close_to_tray`

### 13. Aplikacja Android Companion — **0 dedykowanych kluczy**
- *(Synchronizuje powyższe ustawienia z serwera PC; usuwane elementy znikają automatycznie również z ekranu Ustawień Androida).*

### 14. Wtyczka Elgato Stream Deck SDK v2 — **0 kluczy**

### 15. Kopie Zapasowe, Eksporty i Auto-Aktualizator — **15 ZOSTAW / 5 WYWAL**
- ✅ **ZOSTAW (15):** `backup_auto_enabled`, `backup_interval_hours`, `backup_after_print`, `backup_keep_count`, `backup_include_thumbnails`, `backup_local_dir`, `last_backup_at` *(read-only)*, `last_backup_path` *(read-only)*, `backup_sync_documents_local`, `backup_sync_gdrive_local`, `backup_sync_onedrive_local`, `backup_sync_dropbox_local`, `backup_sync_mega_local`, `auto_check_updates`, `update_channel`
- ❌ **WYWAL (5):** `dropbox_access_token`, `webdav_url`, `webdav_user`, `webdav_password`, `csv_delimiter`

---

## Bilans Redukcji (Gotowe do Zatwierdzenia Przed Edycją Kodu)

| Wymiar | Stan przed | Do usunięcia (`WYWAL`) | Po odchudzeniu (`ZOSTAW`) |
| --- | --- | --- | --- |
| **Funkcjonalności / podmoduły na liście** | 113 | **55** (-49%) | **58** |
| **Klucze ustawień (131 dok. + 6 kod = 137)** | 137 | **52** (47 dok. + 5 kod, -38%) | **85** (84 dok. + 1 kod) |
| **Całe pliki do usunięcia** | — | **15 plików kodu + cały `integrations/streamdeck/` + 2 PDF** (**15 972 linii** w samych usuniętych plikach) | — |
| **Tabele SQLite (nowe bazy; stare zachowane wstecznie)** | 25 | **5** (`ams_humidity_history`, `ai_guard_logs`, `model_library`, `print_queue`, `client_orders`) | **20** |
| **Języki interfejsu** | 6 | **4** (`DE`, `ES`, `FR`, `CS`) | **2** (`PL`, `EN`) |

### Lista całych plików i katalogów do usunięcia
1. `backend/ams_swap.py` (962 L)
2. `backend/ai_guard.py` (1 145 L)
3. `backend/smart_plug.py` (572 L)
4. `backend/label_scanner.py` (360 L)
5. `backend/qr_nfc_pricing.py` (834 L)
6. `backend/mesh_engine.py` (1 075 L)
7. `backend/bambu_studio.py` (1 600 L)
8. `backend/slicer_bridge.py` (981 L)
9. `backend/gcode_studio/nozzle_profiles.py` (1 798 L)
10. `backend/gcode_studio/official_bambu_specs.py` (1 933 L)
11. `backend/drivers/moonraker_driver.py` (204 L)
12. `backend/drivers/prusalink_driver.py` (301 L)
13. `backend/drivers/octoprint_driver.py` (242 L)
14. `scripts/generate_manual_pdf.py` (811 L) + `scripts/generate_manual_pdf_en.py` (544 L) + `docs/SpoolPilot_Instrukcja_PC_Windows.pdf` + `docs/SpoolPilot_Manual_PC_Windows_EN.pdf`
15. `integrations/streamdeck/` *(cały katalog — ~2 610 L kodu + zasoby)*

### Główne pliki do odchudzenia (częściowe cięcie)
- **Backend:** `backend/main.py`, `backend/printer_hub.py`, `backend/db.py`, `backend/backup_sync.py`, `backend/notifier.py`, `backend/updater.py`, `backend/printer_presets.py`, `backend/lan_discovery.py`, `backend/preflight_and_spoolman.py` (zostaje tylko Spoolman), `backend/drivers/__init__.py`, `backend/gcode_studio/engine.py`, `backend/gcode_studio/router.py`, `backend/gcode_studio/i18n_en.py`, `requirements.txt`, `desktop_app.py`, `installer.iss`.
- **Frontend PC:** `frontend/index.html`, `frontend/app.js`, `frontend/gcode_studio.js`, `frontend/studio_guides_extra.js`, `frontend/i18n.js` (tylko `PL` + `EN`).
- **Android:** `android/assets/www/index.html`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `scripts/export_gcode_studio_offline.py`, `android/src/app/bambuspool/MainActivity.java` (usunąć NFC, TTS, `captureSpoolLabelPhoto`), `android/res/xml/shortcuts.xml` (usunąć `sc_quote`), `android/AndroidManifest.xml`.
- **Testy & CI:** usunięcie/dostosowanie testów dotykających wyciętych modułów oraz `.github/workflows/*.yml` (bez budowania Stream Decka i PDF).
