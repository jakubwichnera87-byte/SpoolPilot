# 📖 Dokumentacja Techniczna i Przewodnik Systemu BambuSpool Ultimate v7.0

## 1. Wizja i Ostry Podział Ról („Bambu Handy = pilot maszyny, BambuSpool = mózg warsztatu”)
**BambuSpool Ultimate v7.0** został zaprojektowany według czystej zasady architektonicznej: **nie dublujemy ciężkiego pilota osi XYZ ani strumienia wideo z Bambu Handy** — zamiast tego dostarczamy kompletny **mózg warsztatu, magazynu szpul, finansów, ochrony AI i pomysłów do druku** dla wszystkich drukarek **Bambu Lab** (od `A1 Mini` po dwugłowicową `H2D`):
1. **Wąski pasek statusu NA ŻYWO (tylko do odczytu) + 1-Tap Bambu Handy:** na PC i Androidzie widzisz błyskawicznie aktualny wydruk, `%`, warstwę, `ETA`, **ile gramów i z której szpuli zejdzie** oraz alert ostygnięcia stołu PEI (`≤35°C`), a na telefonie jednym dotknięciem przycisku **`↗ Steruj / Kamera w Bambu Handy`** przechodzisz bezpośrednio do oficjalnej aplikacji Bambu Handy.
2. **Darmowy AI Spaghetti Guard dla `A1 Mini`, `A1` i `P1S`:** serie A1 oraz P1 w ogóle nie posiadają wykrywania spaghetti w Bambu Handy — BambuSpool realizuje tę ochronę lokalnie w tle na PC na pojedynczych klatkach LAN wraz z dziennikiem podejrzanych klatek i opcjonalnym bezpiecznikiem Auto-Pauzy.
3. **Precyzyjny magazyn szpul z automatycznym odejmowaniem gramów i synchronizacją Bambu Studio 2.07–2.09:** obsługuje zarówno szpule RFID Bambu, jak i zamienniki bez RFID (katalog tary pustych rolek, ważenie kuchenne, alerty suszenia, tagi NFC i etykiety QR), eksportując aktualną wagę `[g]` i koszt `zł/kg` prosto do listy filamentów w Bambu Studio.
4. **Silnik Rekomendacji 250+ i Grywalizacja RPG 2.0:** analizuje historię wydruków i stan szpul, proponując setki dopasowanych modeli z 6 platform 3D bez powtarzania już wydrukowanych projektów.
5. **3 Automatyczne Tryby Pilota Android (`Wi-Fi LAN` / `Opcjonalny Tailscale VPN` / `Samodzielny 4G/5G LTE`):** lekki mobilny pilot warsztatowy działa błyskawicznie w domu po Wi-Fi, zdalnie z PC przez Tailscale (`http://100.x.y.z:8090`) lub całkowicie bez PC na danych komórkowych 4G/5G z wbudowanym resolverem **DNS-over-HTTPS (DoH)**.

---

## 2. Silnik Rekomendacji Kolejnych Wydruków (`v7.0`) i Grywalizacja RPG 2.0

### 2.1. Profilowanie Gustu Użytkownika (`analyze_user_taste_profile`)
Moduł `backend/recommendation_engine.py` analizuje do 400 historycznych rekordów z tabeli `prints` (nadając najwyższą wagę najnowszym oraz ulubionym wydrukom), zakładki `saved_models`, lokalną bibliotekę `model_library` oraz ręcznie przypięte zainteresowania (`rec_preferred_themes`) w **10 domenach druku 3D**:
- 🚗 **Motoryzacja & Auto** (części wnętrza, spinki tapicerki, uchwyty, akcesoria garażowe)
- 🟢 **Tuning Drukarki & AMS** (odrzutniki Poop Chute, prowadnice PTFE, osuszacze silikagelu, skrobaki)
- ⚙️ **Mechanika & Przekładnie Print-in-Place** (przekładnie planetarne, grzechotki, imadła, mechanizmy podatne)
- ✈️ **Kit Cards, Samoloty & Makiety** (składane karty modelarskie, lotnictwo, kosmos NASA, retro PC)
- 🧰 **Warsztat, Gridfinity & Organizacja Kabli** (siatki bazowe, pojemniki z etykietą, uchwyty narzędziowe)
- 🎮 **EDC, Fidgety & Gaming** (klikacze magnetyczne, żyroskopy, stojaki na słuchawki i kontrolery)
- 🏠 **Dom, Kuchnia & Smart-Home** (klipsy z gwintem, obudowy ESP32/Home Assistant, akcesoria IKEA Skadis)
- 🐉 **Ruchome Flexi & DUMMY 13** (modele przegubowe bez podpór i figurki akcji)
- 💰 **Hity Sprzedażowe & Prezenty ROI** (abażury Spiral Vase, doniczki geometryczne, pudełka-łamigłówki)
- 🧪 **Kalibracja & Tolerancje 0.1 mm** (testy luzów, nawisów, mostów i wzorniki filamentów)

**Inteligentna deduplikacja i odfiltrowanie historii:**
Każdy kandydat przechodzi przez filtr podobieństwa tokenów (`_already_printed_or_dismissed`), dzięki czemu system **nie proponuje w kółko modeli, które już wydrukowałeś** lub ukryłeś przyciskiem `🙈`.

### 2.2. 8 Równoległych Torów + Mega-Strumień 200+ Modeli na Stronę
Pojedyncze wywołanie `GET /api/recommendations` uruchamia współbieżnie **12 wielosilnikowych strumieni zapytań** obejmujących **MakerWorld**, **Printables**, **Thangs 3D**, **MyMiniFactory**, **GitHub 3D** oraz **Smithsonian CC0**, zwracając **180–280+ unikalnych modeli na jednej stronie** podzielonych na 8 torów:
1. `for_you` — **W Twoim Stylu** (główne dopasowanie do wykrytego profilu gustu)
2. `recent_inspired` — **Kontynuuj Ostatnie Serie** (bezpośrednie rozwinięcie ostatnich wydruków)
3. `xp_quests` — **Misje Szybkiego Awansu & Boss Tygodnia (`+XP`)**
4. `spool_match` — **Idealne pod Załadowane Szpule i Końcówki Filamentu**
5. `time_fit` — **Dopasowane do Pory Dnia i Budżetu Czasu** (*Sprint <45m*, *Wieczór*, *Popołudnie*, *Nocny Maraton*)
6. `mechanical_pip` — **Ruchoma Mechanika Print-in-Place**
7. `high_roi` — **Hity Sprzedażowe ROI & Prezenty Efektu WOW**
8. `explore_new` — **Nowe Horyzonty** (niedrukowane wcześniej domeny rozwijające drzewka RPG)

Dodatkowo parametr `page=2, 3, 4...` oraz `seed` pozwalają doładowywać kolejne setki propozycji bez końca, a wbudowany katalog **85 sprawdzonych Blueprintów** działa natychmiast nawet przy całkowitym braku internetu.

### 2.3. System Grywalizacji RPG 2.0 (`evaluate_rpg_gamification`)
- **10 Poziomów Rang:** od *Poziomu 1 (0 XP — Nowicjusz Pierwszej Warstwy)* aż po *Poziom 10 (8500+ XP — Bóg Ekstruzji 360°)*.
- **Punkty XP naliczane z realnej bazy SQLite:** za każdy ukończony wydruk (`+12 XP`), przepracowane motogodziny głowicy (`+2.5 XP/h`), aktywną serię dni (`+15 XP/dzień`), ukończone wyzwania (`+120..260 XP`) oraz odblokowane węzły drzewek umiejętności (`+90..400 XP`).
- **4 Drzewka Umiejętności × 4 Tiery (16 Węzłów):** *Ścieżka Inżyniera & Mechaniki*, *Ścieżka Kreatora & AMS*, *Ścieżka Architekta Przestrzeni*, *Ścieżka Produkcji & ROI*.
- **Cotygodniowy Boss Print (`+350 XP`):** rotujące co tydzień wyzwanie specjalne (np. mechaniczny zegar, wielokolorowy stojak AMS, zestaw DUMMY 13, stacja narzędziowa Gridfinity).

---

## 3. Zaawansowane Wykrywanie Błędów Druku — Strażnik AI („Spaghetti” i „Blob”)

Moduł `backend/ai_guard.py` realizuje **dwustopniową inspekcję wizyjną** klatek JPEG pobieranych ze strumienia kamery drukarki (`TLS :6000` lub `RTSPS :322`):

1. **Warstwa 1 — Lokalny Silnik Computer Vision (`NumPy`, 0 zł kosztów, <80 ms):**
   - Konwersja klatki do luminancji i wycięcie aktywnego regionu stołu roboczego (ROI).
   - **Detekcja „Spaghetti” (splątanych nitek w powietrzu):** wyznacza gradienty krawędziowe **Sobela** (`Gx`, `Gy`), gęstość cienkich wysokokontrastowych krawędzi wielokierunkowych oraz entropię orientacji kątowej gradientów — odróżniając uporządkowane poziome warstwy druku FDM od chaotycznej chmury luźnych włókien.
   - **Detekcja „Bloba” (narostu stopionego plastiku na dyszy):** analizuje skupiska o wysokiej jednorodności barwnej i nienaturalnej wypukłości w górnej strefie wokół karetki głowicy.
   - Automatyczna ochrona przed fałszywym alarmem w ciemności: jeśli średnia jasność klatki jest zbyt niska, a włączono opcję `ai_guard_auto_light`, Strażnik sam zapala oświetlenie komory LED przez MQTT przed wykonaniem pomiaru!
2. **Warstwa 2 — Opcjonalny Sędzia Multimodalny Google Gemini Vision (`gemini-2.0-flash`):**
   - Gdy wynik lokalnego CV przekroczy próg ostrożności (lub użytkownik poda klucz `gemini_api_key`), klatka trafia do modelu wizyjnego Gemini z kontekstem numeru warstwy i nazwy zadania, zwracając precyzyjną diagnozę po polsku oraz pewność detekcji (`confidence`).
   - Po przekroczeniu ustalonego progu alarmu (`ai_guard_sensitivity`) system wysyła powiadomienie push (`ntfy.sh` / Discord / Windows Toast) i opcjonalnie wstrzymuje druk komendą MQTT `pause`.

---

## 4. Synchronizacja z Bambu Studio 2.07–2.09 i Chmurowym Filament Managerem (`backend/bambu_cloud.py`, `backend/bambu_studio.py`)

### 4.1. Prawdziwe Śledzenie Gramów dla AMS Lite w Bambu Studio 2.09 & Bambu Handy (`my/filament/v2`)
Na drukarkach `A1` oraz `A1 Mini` z **AMS Lite** sprzęt czyta z tagu RFID wyłącznie typ i kolor szpuli, ale **nie zapisuje zużycia z powrotem na chip RFID** — przez co w zakładce **Filament Manager** w Bambu Studio 2.09 oraz w Bambu Handy pasek `Remain` stoi zamrożony na `1000 g / 1000 g`. BambuSpool rozwiązuje ten problem automatycznie i w 100% Plug & Play:
- **`GET /v1/design-user-service/my/filament/v2?offset=0&limit=100`:** pobiera listę szpul z chmurowego Filament Managera użytkownika.
- **3-etapowe dopasowanie bez duplikatów (`sync_cloud_filament_manager`):** łączy aktywne szpule po `RFID` (`tag_uid`/`tray_uuid` — szpule załadowane przez *Sync from AMS*), po zapamiętanym `cloud_spool_id` / znaczniku `note: "BambuSpool #<id>"`, a w trzecim kroku po `(filamentVendor, filamentType, filamentName, zbliżony kolor HEX)` bez scalania różnych fizycznych szpul RFID.
- **Aktualizacja `Remain` (`PUT`) i dodawanie szpul z półki / zamienników (`POST`):** dla istniejących szpul wysyła `PUT` z dokładną wagą `netWeight = round(remaining_g)` i `totalNetWeight`, a brakujące szpule spoza AMS lub marek trzecich rejestruje przez `POST` (`createType: "manual"`, oficjalny katalog `filamentId` BBL/Generic) i zapisuje ich `cloud_spool_id` w bazie SQLite.
- **Automatyczne wyzwalanie:** synchronizacja uruchamia się po każdym ukończonym wydruku (LAN i Cloud), po ważeniu kuchennym, po edycji szpuli, cyklicznie co 15 minut oraz na przycisk *„Synchronizuj teraz”* (całkowicie bezpiecznie przy braku tokenu lub trybie offline).

### 4.2. Lokalne Profile Użytkownika (`User Presets` w `%APPDATA%\BambuStudio\user\<UID>\filament\`)
Bambu Studio 2.09 w bibliotece natywnej `BambuStudio.dll` (`PresetBundle::load_user_presets`) wymaga ścisłej pary plików `.json` + `.info`:
- **Dynamiczna wersja silnika (`02.09.*`) i `sync_info = create`:** BambuSpool odczytuje zainstalowaną wersję z `BBL.json` / `BambuStudio.conf` (np. `"02.09.02.62"` zamiast sztywnego `"2.0.0.0"`, które `BambuStudio.dll` odrzuca komunikatem *version mismatch with app version*) oraz ustawia `sync_info = create` w pliku `.info`.
- **Prawidłowy `base_id` i stabilny `setting_id` (`GFUS<hash_id_szpuli>`):** skanuje profile systemowe BBL (`GFSA00_02`, `GFSG02_06`, `GFSU01_00` itd.), zachowując fabryczne temperatury stołu PEI i `filament_flow_ratio`, a aktualizując wagę `[g]`, kolor HEX oraz koszt `zł/kg` bez psucia zapisanych projektów `.3mf`.

---

## 5. Architektura Pilota Warsztatowego Android (3 Tryby: Wi-Fi LAN / Tailscale VPN / 4G LTE)

Aplikacja w katalogu `android/` (`package app.bambuspool`) kompilowana jest skryptem `build_apk.ps1` przy użyciu oficjalnych narzędzi `aapt2`, `javac`, `d8` i `apksigner` z odizolowanej, czystej bazy danych (zero zaszytych sekretów w dystrybucyjnym APK):
- **3 Automatyczne Tryby Łączności:**
  1. **Domowe Wi-Fi LAN (`http://192.168.x.x:8090`):** bezpośrednia synchronizacja z Centrum Dowodzenia PC, podgląd pojedynczych klatek AI Spaghetti Guard, skanowanie NFC/QR i wysyłka modeli 1-tap do Kolejki Bambu Studio.
  2. **Opcjonalny Tailscale VPN (`http://100.x.y.z:8090` / `*.ts.net`):** `MqttHelper.isTailscaleOrVpnHost()` rozpoznaje adresację CGNAT `100.64.0.0/10` i kieruje połączenia przez systemowy interfejs VPN `tun0` nawet podczas korzystania z sieci komórkowej 4G/5G.
  3. **Samodzielny 4G/5G LTE (PC wyłączony):** bezpośrednia komunikacja z Bambu Cloud i TLS MQTT `:8883` z wbudowanym resolverem **DNS-over-HTTPS (`1.1.1.1` Cloudflare oraz `8.8.8.8` Google)**, 200+ rekomendacjami LTE oraz kolejką `pending_ops`.
- **1-Tap Integracja z Bambu Handy (`MainActivity.openBambuHandy`):** natywny mostek uruchamia pakiet `bbl.intl.bambulab.com` jednym dotknięciem zarówno z głównego paska statusu, jak i bezpośrednio z powiadomienia na ekranie blokady Androida.

---

## 6. Struktura Bazy Danych SQLite (`data/bambuspool.db`)

| Tabela | Przeznaczenie |
| :--- | :--- |
| `printers` | Flota drukarek użytkownika (SN, IP, kod LAN, model z 16 wspieranych, konfiguracja AMS / AMS 2 Pro / AMS HT, offset motogodzin). |
| `spools` | Magazyn szpul (marka, materiał, kolor RGBA, waga nominalna, tara pustej rolki, zużyte gramy, koszt/kg, dane suszenia, UID RFID/NFC, `cloud_spool_id` z Filament Managera Bambu). |
| `slot_assignments` | Przypisanie szpul do fizycznych slotów AMS oraz uchwytów zewnętrznych (`ams_id`, `slot_id`, blokada ręczna). |
| `prints` | Pełna historia wydruków z LAN i Bambu Cloud (status, gramy, czas, koszt PLN filamentu i prądu, rozbicie wielokolorowe `slot_breakdown_json`, ścieżka `.3mf` i zdjęcia). |
| `spool_usage_logs` / `spool_drying_logs` | Dzienniki rozchodu gramów na konkretne wydruki oraz historia cykli suszenia szpul. |
| `model_library` / `saved_models` / `print_queue` | Lokalna biblioteka pobranych plików 3D z wymiarami siatki (`X×Y×Z mm`), zakładki z 6 wyszukiwarek oraz kolejka wydruków z rezerwacją gramów. |
| `dismissed_recommendations` | Rejestr ukrytych lub oznaczonych jako wydrukowane propozycji w silniku rekomendacji `v7.0`. |
| `client_orders` | Rejestr wycenionych zleceń komercyjnych/koleżeńskich i postępu spłaty zakupu drukarki (ROI). |
| `maintenance_items` / `maintenance_logs` | Harmonogram przeglądów okresowych (smarowanie osi, czyszczenie dyszy, wymiana rurek PTFE) liczony wg realnych motogodzin. |

---

## 7. Najważniejsze Endpointy REST & WebSocket API

- `GET /ws` — strumień WebSocket stanu drukarki, temperatur, postępu i powiadomień na żywo.
- `GET /api/dashboard` — kompletny stan panelu głównego + natychmiastowy snapshot RPG 2.0 i rekomendacji.
- `GET /api/recommendations` — spersonalizowany silnik proponujący **180–280+ modeli na stronę** w 8 torach (`purpose`, `time_mode`, `spool_id`, `only_3mf`, `page`, `seed`).
- `POST /api/recommendations/dismiss` / `POST /api/recommendations/preferences` — ukrywanie modeli i zapisywanie ulubionych tematów.
- `GET /api/discover` — 100+ modeli Gorących Trendów (MakerWorld + Printables + Thangs), aktywne konkursy 3D i 85 Blueprintów.
- `GET /api/models/search` — 6-silnikowa metawyszukiwarka 3D z tłumaczeniem PL→EN i dopasowaniem szpul.
- `POST /api/studio/export-spools` — natychmiastowa synchronizacja szpul do profili Bambu Studio.
- `GET /api/backups/overview`, `POST /api/backups/run`, `POST /api/backups/export-csv`, `POST /api/backups/restore` — zarządzanie kopiami `.zip` (lokalnie + chmury) oraz eksportem `.csv`.
- `GET /api/mobile/bundle` & `POST /api/mobile/sync-ops` — synchronizacja z aplikacją mobilną Android Pro.
