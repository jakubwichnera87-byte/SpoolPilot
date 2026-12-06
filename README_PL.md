# 🟢 SpoolPilot v8.3.69 — Uniwersalne Centrum Dowodzenia Drukiem 3D i Filamentami

> 🌐 **Języki i historia zmian:** 🇬🇧 **[English README (Default)](README.md)** | **🇵🇱 Polski Przewodnik** | 📋 **[Historia zmian (PL)](CHANGELOG_PL.md)** | 📋 **[Changelog (EN)](CHANGELOG.md)** | 📖 **[Pełna Dokumentacja Techniczna PL](docs/DOKUMENTACJA_PL.md)**

[![Wydanie Stable](https://img.shields.io/badge/stable-v8.3.69-00ae42?style=for-the-badge)](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest)
[![Kanał Alpha](https://img.shields.io/badge/alpha-rolling-f59e0b?style=for-the-badge)](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/alpha-latest)
[![Platformy](https://img.shields.io/badge/platforma-Windows%2011%20%7C%20Android%20%7C%20Stream%20Deck%20%7C%20Web-0ea5e9?style=for-the-badge)](#wtyczka-elgato-stream-deck)
[![Sterowniki](https://img.shields.io/badge/Sterowniki-Bambu%20Lab%20%E2%80%A2%20Moonraker%20%E2%80%A2%20PrusaLink%20%E2%80%A2%20OctoPrint-22c55e?style=for-the-badge)](#obsługiwane-drukarki-i-protokoły)
[![Licencja: MIT](https://img.shields.io/badge/Licencja-MIT-64748b?style=for-the-badge)](LICENSE)

**SpoolPilot** (dawniej *BambuSpool*) to otwartoźródłowe, działające lokalnie **Uniwersalne Centrum Dowodzenia Drukiem 3D i Magazynem Szpul** dla systemu **Windows 11**, przeglądarki **Web**, aplikacji mobilnej **Android** oraz kontrolerów **Elgato Stream Deck**.

### 📥 Pobieranie (Stable i Alpha)
- **Stable (`v8.3.69` — zalecane):** [Pobierz najnowsze stabilne wydanie](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest) — `SpoolPilot_Setup_v8.3.69.exe` (Windows), `SpoolPilot-v8.3.69.apk` (Android), `SpoolPilot-StreamDeck-v8.3.69.streamDeckPlugin` (Stream Deck).
- **Alpha (wersja testowa rolling):** [Pobierz `alpha-latest`](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/alpha-latest) — eksperymentalne buildy z gałęzi `auto-alpha`. Kanał Stable/Alpha możesz przełączyć w każdej chwili w **Ustawienia → Aktualizacje**.

### ✨ Najważniejsze nowości w linii v8.3.x (do v8.3.69)
- **Prawdziwe 3× mrugnięcie LED-em po LAN MQTT i ulepszony Anti-Ooze Clean Tip (v8.3.69):** Fizyczne 3× mrugnięcie diodą kamery/komory Bambu A1 / A1 mini / P1S / X1C po zakończeniu wydruku przez LAN MQTT (`ledctrl` — automatycznie z presetu G-code Studio lub przełącznika w Ustawieniach Warsztatu); Anti-Ooze opróżnia strefę topnienia `-12 mm @ F600` przed cięciem `M620 S255` (lub `-8 mm` bez cofania AMS) i realnie schładza dyszę do `140 °C` (`M109 S140`) przed 3× strzałem wycieraczki.
- **Śledzenie Skip Object na żywo, model strat, 3-stanowe ryzyko braku filamentu i samokalibracja z wagi (v8.3.66):** Pominięcie obiektu w trakcie druku (`skipped_objects`) odejmuje wyłącznie niewydrukowane warstwy i monotonicznie śledzi zużycie na żywo z trwałymi snapshotami; konfigurowalne `per_print_overhead_g` (`1,5 g`) + `waste_multiplier_pct` (`2,0%`) uwzględniają linię rozruchową, purge i anulowane wydruki; dynamiczny margines dryfu wagi (`5–30 g`) zasila znaczniki 🟢 Bezpiecznie / 🟡 Na styk / 🔴 Braknie na PC, Androidzie i w Pre-Flight `.3mf`, a ważenie szpuli automatycznie dostraja współczynnik strat (EMA z odrzucaniem błędów).
- **Uniwersalna Wyszukiwarka Omnibox 2.0, pełny ekosystem Flow Ratio i płynne chłodzenie po pierścieniu (v8.3.65):** Górna wyszukiwarka (`Ctrl+K` na PC i Androidzie) przeszukuje 50+ funkcji, 52 poradniki, Print Doctor, presety G-code Studio **oraz żywe szpule/historię/kolejkę/zlecenia/bibliotekę** z tolerancją literówek i synonimami PL↔EN; pełna współpraca `Flow Ratio` i `PA K` obejmuje 3-trybowy kalkulator, 1-klikowy import z `BambuStudio.conf`, alerty rozbieżności Pre-Flight `.3mf` oraz domyślne Flow per materiał; chłodzenie po wydruku w G-code Studio płynnie krąży po pierścieniu odsuniętym o 15% nad realnym modelem.
- **Czystszy, bardziej czytelny interfejs PC i Android (bez usuwania funkcji):** Jednowierszowy pasek górny na PC z kompaktowym menu **Narzędzia ▾**, rozdzielone podzakładki **Magazyn | Lista zakupów** na PC i Androidzie, uporządkowane karty szpul z menu `⋯`, filtr kategorii w Ustawieniach, kompaktowy nagłówek Androida oraz czytelne 2-kolumnowe kafelki KPI w Statystykach.
- **Dokładne rozliczanie filamentu z G-code i korekta zużycia:** Bezpośredni odczyt G-code rozlicza faktycznie wytłoczone gramy dla każdej szpuli (także przy przerwanych wydrukach, pominiętych obiektach, przełączeniu zapasowej szpuli AMS i zmianie szpuli w trakcie druku), osobno zlicza odpady (*purge / prime tower*), a w Historii pozwala jednym kliknięciem poprawić zużycie (**✏️ Popraw zużycie**) lub wpisać pozostałe gramy bez wagi.
- **Oś czasu zmian kolorów korygowana realnym tempem druku:** Harmonogram wszystkich zmian filamentu z dynamiczną korektą tempa (`±N% tempa`), odliczaniem do kolejnej zmiany, docelowym slotem AMS i godziną — na PC, w aplikacji Android i na ekranie blokady (także po LTE).
- **Lista zakupów filamentu i znacznik Refill (PC + Android offline):** Dodawanie kończących się szpul lub kolorów z katalogu (638 pozycji, w tym Bambu Lab PETG Basic), przełącznik **Ze szpulą / ♻️ Refill**, udostępnianie listy tekstem (np. na Messenger), przycisk **✅ Kupione** dodający nowe szpule do magazynu oraz pełna obsługa offline na telefonie.
- **Statystyki offline na telefonie (`Historia → 📊 Statystyki`):** Okresy 7 / 30 / 90 / 365 dni i od początku z trendem, skuteczność druków, koszty filamentu i prądu, analiza odpadów, najpopularniejsze kolory/materiały, seria dni drukowania oraz prognoza na ile tygodni wystarczy zapas szpul.
- **Czuwanie w tle na Androidzie i aktualizacje w aplikacji:** Pasek postępu i powiadomienia działają nawet przy zamkniętej aplikacji, a aktualizacje Windows i Android instalują się z poziomu aplikacji z weryfikacją SHA-256 i stałym kluczem podpisującym APK.

<p align="center">
  <img src="docs/screenshots/01_pc_dashboard.png" alt="SpoolPilot — Centrum Dowodzenia PC (telemetria, aktywna szpula, AI Spaghetti Guard)" width="100%" />
</p>
<p align="center">
  <img src="docs/screenshots/02_pc_recommendations.png" alt="SpoolPilot — Ponad 250 rekomendacji 3D, Mega-Wyszukiwarka 3.0 i opcjonalne RPG MAX" width="49%" />
  <img src="docs/screenshots/03_pc_spools_qr.png" alt="SpoolPilot — Magazyn szpul, prognoza zużycia 30 dni, ważenie na wadze kuchennej i etykiety QR/NFC" width="49%" />
</p>
<p align="center">
  <img src="docs/screenshots/04_android_pilot_showcase.png" alt="SpoolPilot Android — Telemetria na żywo, wybór szpuli, pomysły na wydruki i skanowanie NFC" width="100%" />
</p>

*(Wszystkie zrzuty ekranu pochodzą z odizolowanej, zanonimizowanej bazy demo — bez prywatnych danych ani adresów LAN.)*

---

## ⚡ 30-Sekundowy Przewodnik Podłączenia Drukarki

Otwórz **Ustawienia → + Dodaj drukarkę** i kliknij **🔍 Auto-Skanuj lokalne Wi-Fi** (2–3 sekundowy skan *tylko do odczytu* automatycznie znajduje drukarki Bambu Lab, Klipper/Moonraker, PrusaLink i OctoPrint w sieci lokalnej — kliknij **Użyj tej drukarki**, aby uzupełnić IP, port i model):

1. **Bambu Lab (`A1 Mini / A1 / P1P / P1S / X1C / X1E / H2D`):**
   - Na ekranie drukarki otwórz **Ustawienia → WLAN** i spisz **IP** oraz **8-znakowy Access Code** (lub kliknij **☁️ Bambu Cloud**, aby zaimportować dane 1 kliknięciem).
   - Kliknij **🔌 Testuj połączenie** → **+ Dodaj i aktywuj drukarkę**.
2. **Klipper / Moonraker (`Creality K1 / K1C / K2 Plus / Ender-3 V3 KE`, `Voron 2.4 / Trident / V0.2`, `Elegoo Neptune 4`, `QIDI`, `Sovol SV08`):**
   - Kliknij **🔍 Auto-Skanuj lokalne Wi-Fi** lub wpisz adres IP z Mainsail/Fluidd + port **`7125`** (na Creality K1/K2 włącz Moonraker przez Helper Script).
   - Pozostaw `/webcam/?action=snapshot` dla AI Spaghetti Guard → **🔌 Testuj połączenie**.
3. **PrusaLink (`Prusa MK4 / MK4S / CORE One / XL / MINI+`):**
   - Na ekranie Prusa otwórz **Ustawienia → Sieć → PrusaLink** i przepisz IP (port **`80`**) oraz **Klucz API** lub **hasło Digest** (SpoolPilot wykrywa oba tryby).
4. **OctoPrint (`Ender-3 / CR-10 / Anycubic / Marlin`):**
   - W OctoPrint otwórz **Settings → API**, skopiuj **Application Key**, wpisz IP oraz port **`5000`** (lub **`80`** na OctoPi) i kliknij **🔌 Testuj połączenie**.

---

## 🖨️ Obsługiwane drukarki i protokoły

SpoolPilot zawiera **ponad 43 gotowe profile drukarek** w 60-sekundowym kreatorze z weryfikacją połączenia na żywo:

| Ekosystem / Protokół | Status | Obsługiwane modele | Telemetria na żywo | Pauza / Wznów / Stop | Śledzenie i odliczanie szpul | AI Spaghetti Guard |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **Bambu Lab** *(LAN TLS MQTT `:8883` + Bambu Cloud)* | `✓ Zweryfikowany` | `A1 Mini`, `A1`, `P1P`, `P1S`, `X1`, `X1C`, `X1E`, `H2D`, `H2D Laser` | Warstwy, `%`, ETA z korektą tempa, oś zmian kolorów, temperatury, wentylatory, K-factor, firmware | ✅ MQTT + 1-klik Bambu Handy | `AMS Lite`, `AMS`, `AMS 2 Pro`, `AMS HT` (do 24 slotów) + **Sync Chmury Filament Manager v2** | ✅ Port `6000` JPEG TLS / `322` RTSPS + Auto-LED |
| **Klipper / Moonraker** *(HTTP REST `:7125`)* | `⚡ Beta` | **Creality** (`K1`, `K1C`, `K1 Max`, `K2 Plus`, `Ender-3 V3 KE/Plus/Hi`), **Voron** (`2.4`, `Trident`, `V0.2`), **Elegoo** (`Neptune 4/Pro/Plus/Max`, `Centauri Carbon`), **QIDI** (`Plus4`, `Q1 Pro`, `X-Max 3`), **Anycubic** (`Kobra 3`, `Kobra S1`), **Sovol** (`SV08`), **RatRig** (`V-Core 4`) | `print_stats`, `virtual_sdcard`, `display_status`, `extruder`, `heater_bed`, warstwy, ETA, `filament_used` (mm) | ✅ `/printer/print/pause`, `resume`, `cancel` | **1-klik Zamontowana Szpula** + dokładne `mm → gramy` po ukończeniu *i* anulowaniu | ✅ Crowsnest / MJPEG `/webcam/?action=snapshot` |
| **PrusaLink** *(HTTP REST `:80` • `X-Api-Key` i Digest Auth)* | `🟠 Beta` | **Prusa Research** (`MK4`, `MK4S`, `Core One`, `XL`, `MINI+`, `MK3.5`) | `/api/v1/status` i `/api/v1/job` (`%`, ETA, dysza/stół `°C`, nazwa pliku) | ✅ `/api/v1/job` (`PAUSE`, `RESUME`, `STOP`) | **1-klik Zamontowana Szpula** + automatyczne odliczanie gramów | ✅ Własny URL snapshotu HTTP |
| **OctoPrint** *(HTTP REST `:80` / `:5000` • `X-Api-Key`)* | `🐙 Beta` | **Creality** (`Ender-3`, `Ender-3 V2/S1`, `CR-10`), **Anycubic** (`Kobra`, `Vyper`), **Artillery** (`Sidewinder`), drukarki **Marlin** | `/api/job` i `/api/printer` (`%`, ETA, dysza/stół `°C`, `filament.tool0.length`) | ✅ `/api/job` (`pause`, `resume`, `cancel`) | **1-klik Zamontowana Szpula** + dokładne `mm → gramy` po ukończeniu *i* anulowaniu | ✅ OctoPrint `/webcam/?action=snapshot` |

---

## ✨ Główne możliwości

### 1. Precyzyjny magazyn szpul i rozliczanie filamentu
- **Zero podwójnego odliczania i analiza G-code:** Jedna księga zużycia, dopasowanie po twardych ID (`cloud_spool_id`, `RFID`, `spoolman_id`, `client_uuid`), realne mapowanie slotów AMS, rozliczanie po warstwach dla anulowanych wydruków i pominiętych obiektów, podział przy przełączeniu zapasowej szpuli AMS oraz korekta zużycia w Historii (**✏️ Popraw zużycie**).
- **Fizyka gęstości 1.75 mm:** Przeliczanie zużytych milimetrów filamentu na dokładne gramy netto (`PLA 1.24`, `PETG 1.27`, `ABS 1.04`, `ASA 1.07`, `TPU 1.21`, `PA/Nylon 1.14`, `PC 1.20 g/cm³`) dla drukarek Klipper, PrusaLink i OctoPrint.
- **Ważenie na wadze kuchennej, szybka edycja gramów, timer suszarki i QR/NFC:** Wbudowany katalog **638 kolorów** i **91 tar pustych szpul**, **Skaner Etykiet AI** (Gemini 3 Flash — na PC oraz telefonie na 4G/5G), licznik suszenia filamentu, kalibracja na szpulę (`K`, przepływ, temperatury) oraz drukowalne etykiety QR i tagi NFC (NTAG213/215).
- **Kontrola przed drukiem `.3mf` (Pre-Flight) i importer Spoolman:** Sprawdzanie zapasu wszystkich kolorów z pliku `.3mf` przed drukiem oraz bezduplikatowy import bazy ze **Spoolman** (URL, `.json`, `.csv`).

### 2. Uniwersalny mostek slicerów (`Bambu Studio` • `OrcaSlicer` • `PrusaSlicer` • `Creality Print`)
- **Automatyczne wykrywanie i otwieranie 1 kliknięciem:** Wykrywa zainstalowane slicery w Windows i otwiera pliki `.3mf`, `.stl` oraz `.step`.
- **Niezależny eksport presetów i synchronizacja wag w chmurze:** Eksportuje profile szpul (materiał, kolor HEX, temperatury, kalibracja, cena/kg) niezależnie od synchronizacji wag z Chmurą Filament Managera Bambu.

### 3. Uniwersalny AI Spaghetti Guard (Gemini 3 Flash Vision + lokalny CV v2)
- Pobiera klatki z kamer Bambu TLS `:6000` / RTSPS `:322` (z automatycznym doświetleniem LED komory) oraz z kamer HTTP (Moonraker Crowsnest, PrusaLink, OctoPrint).
- Łączy darmową lokalną analizę krawędzi (`cv_v2`) z **Google Gemini Vision** oraz opcjonalnym **bezpiecznikiem Auto-Pauzy (`≥85%` pewności)**.

### 4. Mega-Wyszukiwarka 3.0, dopasowanie do stołu i opcjonalne RPG MAX
- **6 wyszukiwarek modeli 3D naraz:** Przeszukuje równolegle **MakerWorld**, **Printables**, **Thangs 3D**, **MyMiniFactory**, **GitHub / NASA 3D** i **Smithsonian CC0** — z **48 kategoriami**, **24 filtrami PRO**, **28 trybami sortowania** i ponad **260 gotowymi pomysłami**.
- **Dopasowanie do pola roboczego drukarki:** Automatycznie porównuje wymiary modelu z aktywną drukarką.
- **Opcjonalna grywalizacja RPG MAX:** Rangi, drzewka umiejętności, wyzwania i bossowie tygodnia — z możliwością wyłączenia jednym kliknięciem w Ustawieniach.

### 5. Wycena wydruków, analiza odpadów, inteligentne gniazdka i kopie zapasowe
- **Taryfa dzienna/nocna i wyceny PDF dla klientów:** Liczy koszt filamentu, odpadów (*purge*), proporcjonalnej energii dziennej/nocnej (`kWh`), zużycia maszyny i marży; generuje drukowalne wyceny **A4/PDF**, liczy zwrot z drukarki (**ROI**) i obsługuje gniazdka **Tuya / Shelly / Tapo** z nocnym auto-wyłączaniem.
- **100% lokalna baza SQLite:** Automatyczne kopie `.zip` (weryfikowane `SHA-256`) lokalnie lub do **Google Drive**, **OneDrive**, **Dropbox**, **MEGA** i **WebDAV**, oraz bezpieczny eksport **CSV do Excela**.
- **6 języków interfejsu:** **Angielski (`EN` — domyślny)**, **Polski (`PL`)**, Niemiecki (`DE`), Hiszpański (`ES`), Francuski (`FR`) i Czeski (`CS`).

---

## 🎛️ Wtyczka Elgato Stream Deck

SpoolPilot posiada oficjalną wtyczkę **Elgato Stream Deck SDK v2 (`com.spoolpilot.sdPlugin`)** dla **Windows i macOS**, obsługującą modele **Mini**, **MK.2**, **XL**, **Neo**, **Stream Deck+ (pokrętła + ekran dotykowy Touch Strip)**, **Mobile** i **Pedal**:
- **Instalacja w sekundę:** Pobierz `SpoolPilot-StreamDeck-v8.3.69.streamDeckPlugin` z [GitHub Releases](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest) (lub zbuduj przez `python integrations/streamdeck/build_plugin.py`) i kliknij dwukrotnie.

<p align="center">
  <img src="docs/screenshots/05_streamdeck_showcase.png" alt="SpoolPilot — Oficjalna wtyczka Elgato Stream Deck i Stream Deck+" width="100%" />
</p>

| Akcja | Kontrolery | Zachowanie klawisza (`144×144` SVG) | Pokrętło i pasek Stream Deck+ |
| :--- | :---: | :--- | :--- |
| **1. Postęp i ETA** (`com.spoolpilot.progress`) | `Keypad` + `Encoder` | Pierścień postępu `%`, ETA, warstwa (`L 142/210`) i migający alarm `🚨 AI ALERT`. | Szeroki pasek postępu; **dotknięcie paska** uruchamia skan AI Guard; **klik pokrętła** otwiera Dashboard. |
| **2. Temperatury dyszy i stołu** (`com.spoolpilot.temps`) | `Keypad` + `Encoder` | Żywe temperatury aktualne/docelowe `°C` z kolorami stanu grzania. | Podwójna karta termiczna LCD; **klik pokrętła** przełącza LED komory. |
| **3. Monitor szpuli / AMS** (`com.spoolpilot.spool`) | `Keypad` + `Encoder` | Dokładny kolor HEX filamentu, materiał, pozostałe gramy i alert `⚠️ LOW <100g`. | **Obrót pokrętła** przełącza `AMS Slot 1 → 2 → 3 → 4 → Aktywna szpula`. |
| **4. Oświetlenie LED komory** (`com.spoolpilot.led`) | `Keypad` | Przełącznik 1-klik ON/OFF z ikoną żarówki. | — |
| **5. Bezpieczna Pauza / Wznów** (`com.spoolpilot.pause`) | `Keypad` | Ochrona przed przypadkowym kliknięciem: **przytrzymaj `≥ 1.2 s`** (konfigurowalne `0.6–3.0 s`). | — |
| **6. AI Spaghetti Guard** (`com.spoolpilot.aiguard`) | `Keypad` | Status analizy (`OK`, `WARN`, `ALERT`) i ręczne wywołanie skanu. | — |

---

## 📱 Aplikacja Android (`120 Hz` • 4 widżety • parowanie 1 skanem QR)

`SpoolPilot-v8.3.69.apk` paruje się jednym skanem QR z paska PC (`Narzędzia → 📱 Paruj telefon`), aktualizuje bezpośrednio wewnątrz aplikacji (stały klucz podpisujący), oferuje **4 widżety ekranu głównego** i działa w 3 trybach sieciowych:
1. 🏠 **Domowe Wi-Fi LAN (`http://192.168.x.x:8090`)** — Błyskawiczna synchronizacja z PC, telemetria Bambu / Klipper / PrusaLink / OctoPrint, skanowanie QR/NFC, waga kuchenna, lista zakupów i statystyki offline.
2. 🛡️ **Opcjonalny VPN Tailscale (`http://100.x.y.z:8090`)** — Pełny zdalny dostęp do domowego PC i kamery po 4G/5G bez otwierania portów na routerze.
3. 🌍 **Samodzielne 4G/5G LTE** — Bezpośrednia telemetria Bambu Cloud + TLS MQTT, czuwanie w tle, powiadomienia na ekranie blokady z odliczaniem zmian kolorów, kolejka zmian offline i skaner etykiet AI w terenie.

---

## 🚀 Szybki Start (ze źródeł)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# Uruchomienie aplikacji desktopowej Windows 11 (ikona w zasobniku + Mini-HUD):
.\.venv\Scripts\python.exe desktop_app.py

# LUB sam serwer webowy (http://localhost:8090):
.\.venv\Scripts\python.exe run_server.py
```

Domyślnym językiem przy czystej instalacji jest **angielski (`EN`)** — w prawym górnym rogu paska górnego możesz jednym kliknięciem przełączyć interfejs na **Polski (`🇵🇱 PL`)**.

---

## 📚 Dokumentacja i historia zmian

- 🇬🇧 **[English README — README.md](README.md)**
- 📋 **[Pełna Historia Zmian (PL) — CHANGELOG_PL.md](CHANGELOG_PL.md)**
- 📋 **[Full Changelog (EN) — CHANGELOG.md](CHANGELOG.md)**
- 📖 **[Pełna Dokumentacja Techniczna (PL)](docs/DOKUMENTACJA_PL.md)**
- 🐙 **[Instrukcja Publikacji na GitHub (PL)](docs/INSTRUKCJA_GITHUB.md)**
