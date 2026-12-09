# SpoolPilot v8.4.7 — Kompletna Instrukcja Obsługi (PL)

> **Wydanie stabilne:** `v8.4.7` • **Windows PC (x64)** + **Android Companion (`versionCode 187`)** + **Elgato Stream Deck SDK v2**
>
> Dokumentacja w 100% zweryfikowana z aktualnym kodem produkcyjnym — obejmuje każdą funkcję, zakładkę, topologię pracy, tryb MQTT oraz **wszystkie 131 ustawień** z 100% parytetem między wersją polską ([DOKUMENTACJA_PL.md](DOKUMENTACJA_PL.md)) i angielską ([DOCUMENTATION_EN.md](DOCUMENTATION_EN.md)).
>
> **Wersje PDF offline (wbudowane w aplikację PC):**
> - Polski PDF: [SpoolPilot_Instrukcja_PC_Windows.pdf](SpoolPilot_Instrukcja_PC_Windows.pdf) (`/docs/manual.pdf?lang=pl` lub `/docs/manual_pl.pdf`)
> - Angielski PDF: [SpoolPilot_Manual_PC_Windows_EN.pdf](SpoolPilot_Manual_PC_Windows_EN.pdf) (`/docs/manual.pdf?lang=en` lub `/docs/manual_en.pdf`)

---

## Najważniejsze liczby wydania v8.4.7

| Element | Aktualny stan w v8.4.7 |
| --- | --- |
| **Presety drukarek (Multi-Vendor)** | **45** (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint) |
| **G-code Studio — Profile dysz** | **124** (`0.2 mm`: 30, `0.4 mm`: 31, `0.6 mm`: 33, `0.8 mm`: 30; **119** nie-wazowych z pełnopredkościowym Anti-Knock) |
| **G-code Studio — Profile filamentów** | **27** (wszystkie ze Spiral Lift / Slope Lift Z-Hop, 0% zwalniania) |
| **G-code Studio — Presety & Narzędzia** | **98** presetów, **5** szablonów Kreatora, **12** melodii M1006 + RTTTL, **10** reguł X-Ray, **4** makra serwisowe, **25** komend ściągawki |
| **Baza wiedzy** | **53** dwujęzyczne poradniki 3D + **12** usterek Print Doctor |
| **Ustawienia (PC ↔ Android)** | **131** edytowalnych kluczy w `PATCH /api/settings` (100% parytetu PC ↔ Android) |
| **Widżety i Integracje** | **4** natywne widżety Androida + **6** kafelków Elgato Stream Deck SDK v2 + **7** typów Smart Plug |

---

## Spis treści

1. [Instalacja, Architektura Lokalna i Pierwsze Uruchomienie](#1-instalacja-architektura-lokalna-i-pierwsze-uruchomienie)
2. [Parowanie QR PC ↔ Android, Tryby Sieciowe i 4 Topologie Pracy](#2-parowanie-qr-pc--android-tryby-sieciowe-i-4-topologie-pracy)
3. [Tryby Sterowania Bambu MQTT: Cloud-Safe vs Pełny LAN Developer Mode](#3-tryby-sterowania-bambu-mqtt-cloud-safe-vs-pełny-lan-developer-mode)
4. [Ekran LIVE, Tryb Czysty vs Ekspert, AI Spaghetti Guard i 4 Widżety Androida](#4-ekran-live-tryb-czysty-vs-ekspert-ai-spaghetti-guard-i-4-widżety-androida)
5. [Magazyn Szpul, Archiwum, Lista Zakupów, Suszenie i Skanery (NFC / QR / EAN / AI)](#5-magazyn-szpul-archiwum-lista-zakupów-suszenie-i-skanery-nfc--qr--ean--ai)
6. [Precyzyjne Liczenie Filamentu v2, Ważenie i 4 Twarde Bezpieczniki](#6-precyzyjne-liczenie-filamentu-v2-ważenie-i-4-twarde-bezpieczniki)
7. [Komplet Narzędzi AMS i Wykorzystanie Końcówki Szpuli do Zera](#7-komplet-narzędzi-ams-i-wykorzystanie-końcówki-szpuli-do-zera)
8. [Hybrydowe Chłodzenie Stołu PEI (bez błędów M190 R) i A1 / A1 mini](#8-hybrydowe-chłodzenie-stołu-pei-bez-błędów-m190-r-i-a1--a1-mini)
9. [G-code Studio: 98 Presetów, 124 Profile Dysz i 27 Filamentów (Anti-Knock)](#9-g-code-studio-98-presetów-124-profile-dysz-i-27-filamentów-anti-knock)
10. [G-code Studio Power Tools (PC + Android Offline)](#10-g-code-studio-power-tools-pc--android-offline)
11. [53 Poradniki 3D, Print Doctor (12 Usterek), Biblioteka 3D i Most Slicerów](#11-53-poradniki-3d-print-doctor-12-usterek-biblioteka-3d-i-most-slicerów)
12. [Wyszukiwarka 3D, Kolejka, Zlecenia, Wycena, Statystyki, Serwis PEI i RPG](#12-wyszukiwarka-3d-kolejka-zlecenia-wycena-statystyki-serwis-pei-i-rpg)
13. [Gniazdka Smart Plug, Powiadomienia, Cisza Nocna i Flota Multi-Vendor](#13-gniazdka-smart-plug-powiadomienia-cisza-nocna-i-flota-multi-vendor)
14. [Wtyczka Elgato Stream Deck SDK v2 (6 Kafelków Na Żywo)](#14-wtyczka-elgato-stream-deck-sdk-v2-6-kafelków-na-żywo)
15. [Kompletny Wykaz Wszystkich 131 Ustawień, Kopie Zapasowe i Auto-Updater](#15-kompletny-wykaz-wszystkich-131-ustawień-kopie-zapasowe-i-auto-updater)
16. [FAQ, Rozwiązywanie Problemów i Skróty Klawiszowe](#16-faq-rozwiązywanie-problemów-i-skróty-klawiszowe)

---

## 1. Instalacja, Architektura Lokalna i Pierwsze Uruchomienie

SpoolPilot działa w architekturze **Local-First**: backend (FastAPI + Python + SQLite) uruchamia się lokalnie na Twoim komputerze Windows na porcie `8090`, a natywne okno desktopowe (`desktop_app.py`), aplikacja Android Companion oraz wtyczka Stream Deck komunikują się bezpośrednio z nim lub z drukarką w sieci LAN — bez zewnętrznych serwerów abonamentowych.

### 1.1 Pliki instalacyjne wydania v8.4.7

| Pakiet | Platforma | Opis i instalacja |
| --- | --- | --- |
| `SpoolPilot_Setup_v8.4.7.exe` | Windows 10 / 11 (x64) | Kompletny instalator Inno Setup z wbudowanym backendem, panelem webowym, obiema instrukcjami PDF (PL + EN) i obsługą zasobnika systemowego Windows. Aktualizacja nadpisuje wyłącznie program — **nigdy nie usuwa bazy danych**. |
| `SpoolPilot-v8.4.7.apk` | Android 8.0+ (`versionCode 187`) | Podpisany stałym kluczem release pakiet APK (aktualizacje nadpisują aplikację bez utraty danych). Zawiera usługę tła, pasek ekranu blokady, 4 widżety i pełne G-code Studio offline. |
| `SpoolPilot-StreamDeck-v8.4.7.streamDeckPlugin` | Elgato Stream Deck (Win/macOS) | Wtyczka SDK v2 — instalacja podwójnym kliknięciem; 6 kafelków na żywo komunikujących się z serwerem PC po LAN. |

### 1.2 Katalog danych i ochrona bazy SQLite

- **Baza danych i pliki użytkownika:** domyślnie `%LOCALAPPDATA%\SpoolPilotData\bambuspool.db` (można nadpisać zmienną środowiskową `SPOOLPILOT_DATA_DIR`, co zapewnia 100% izolacji dla testów i środowisk przenośnych).
- **Podkatalogi danych:** `library/` (Biblioteka 3D i obserwator Pobranych), `gcode_cache/` i `temp/` (cache `.gcode.3mf` z FTPS drukarki), `downloads/` (wygenerowane pliki Spool-Finisher), `thumbnails/`, `photos/` (zdjęcia po wydruku i klatki AI Guard) oraz `backups/` (zweryfikowane archiwa `.zip` z sumą SHA-256).
- **Pierwsze uruchomienie i Kreator Floty (45 presetów):** po otwarciu SpoolPilot na pustej bazie pojawia się kreator dodania drukarki (*Ustawienia → Drukarki i Chmura → + Dodaj Drukarkę*) z **45 gotowymi presetami**: pełna rodzina Bambu Lab (A1 mini, A1, P1P, P1S, X1C, X1E, H2D dual-nozzle), Klipper/Moonraker (Voron, Creality K1/K1C/K2, Elegoo, QIDI, Sovol), PrusaLink (MK4/MK4S, Core One, XL, Mini+) oraz OctoPrint.
- **Autostart i zasobnik Windows:** w *Ustawienia → Warsztat* włącz `start_with_windows` (start zminimalizowany w zasobniku) oraz `close_to_tray` (kliknięcie „X” minimalizuje do zasobnika bez przerywania nadzoru druku).

---

## 2. Parowanie QR PC ↔ Android, Tryby Sieciowe i 4 Topologie Pracy

### 2.1 Jednosekundowe Parowanie QR (PC ↔ Android)

1. Na PC kliknij **Narzędzia ▾ → 📱 Paruj telefon** w górnym pasku (lub *Ustawienia → Slicery i Telefon*). SpoolPilot wygeneruje kod QR zawierający adres LAN PC (`http://192.168.x.x:8090`), opcjonalny adres Tailscale VPN oraz bezpieczny token parowania (`pc_pair_token`) chroniący wrażliwe endpointy (kopie SQLite, klucze API, zapis ustawień).
2. Na Androidzie otwórz **☰ Więcej → 📷 Paruj PC QR** (lub ikonę skanera QR) i zeskanuj ekran PC (dostępny też import z galerii oraz wpisanie IP/URL ręcznie).
3. Telefon natychmiast pobierze pełny pakiet synchronizacji (`GET /api/mobile/bundle`): flotę drukarek, szpule, sloty AMS, historię wydruków, zlecenia, kolejkę, konserwację i wszystkie 131 ustawień.

### 2.2 Cztery tryby sieciowe aplikacji Android

| Tryb sieciowy | Kiedy działa | Co jest aktywne |
| --- | --- | --- |
| **Wi-Fi LAN (PC)** | Telefon i PC w tej samej sieci domowej Wi-Fi | Najszybsza 2-kierunkowa synchronizacja z serwerem PC, kamera, AI Guard, Spool-Finisher Auto-Import, kopie SQLite i sterowanie drukarką. |
| **Tailscale VPN** | Poza domem (LTE/5G/obce Wi-Fi) z włączonym Tailscale na PC i telefonie | Pełen zdalny dostęp do serwera PC pod adresem `100.x.y.z:8090` (identyczne funkcje jak w domowym LAN). |
| **4G/5G Bambu Cloud** | Poza domem bez VPN lub przy wyłączonym PC | Bezpośredni odczyt telemetrii i historii z Bambu Cloud API + lokalny magazyn szpul, suszenie, wycena i powiadomienia. |
| **Samodzielny / Offline** | Brak internetu lub świadoma praca bez PC | Direct LAN MQTT (bezpośrednio telefon ↔ drukarka w sieci lokalnej), pełne **G-code Studio Offline** (124 profile, 27 filamentów, M1006), kalkulator wyceny, magazyn i ważenie szpul. |

### 2.3 Wszystkie 4 topologie pracy (PC ON/OFF × Android ON/OFF) i Cloud Catch-Up

| Topologia zasilania | Zachowanie w trakcie wydruku | Spójność danych i zero dublowania |
| --- | --- | --- |
| **PC ON + Android ON** | PC zbiera LAN MQTT, pobiera `.gcode.3mf` po FTPS, liczy gramy silnikiem v2, robi zdjęcie po wydruku i uruchamia AI Guard. Android synchronizuje się na żywo z PC. | Atomowe odjęcie filamentu dokładnie raz (klucz `grams_deducted`); pełny 2-kierunkowy sync. |
| **PC OFF + Android ON** | Android pracuje samodzielnie przez Direct LAN MQTT lub Bambu Cloud, aktualizuje 4 widżety, pasek ekranu blokady, timery suszenia i kolejkuje zmiany lokalne. | Po włączeniu PC zmiany offline są idempotentnie scalane (`client_uuid` / `task_id`) — zero podwójnego odjęcia. |
| **PC ON + Android OFF** | PC w zasobniku Windows rozlicza wydruk, archiwizuje puste szpule, wyłącza Smart Plug (Nocne Auto-Off), wysyła push (`ntfy.sh` / Discord) i tworzy kopię zapasową. | Po późniejszym otwarciu Androida pobiera on gotowy, spójny stan z `/api/mobile/bundle`. |
| **PC OFF + Android OFF** | Drukarka drukuje autonomicznie z karty SD / Bambu Studio / Bambu Handy (a chłodzenie czasowe z Kreatora G-code działa samo w drukarce!). | Po uruchomieniu PC lub Androida mechanizm **Cloud Catch-Up** wykrywa przegapione zadania po `task_id`, dopisuje je do historii, odejmuje filament raz i aktualizuje motogodziny! |

---

## 3. Tryby Sterowania Bambu MQTT: Cloud-Safe vs Pełny LAN Developer Mode

Nowsze wersje firmware Bambu Lab wprowadziły **Bambu Authorization Control** — gdy drukarka jest połączona z chmurą Bambu (bez włączonego trybu *LAN Only + Developer Mode*), odrzuca zewnętrzne pakiety zapisu MQTT komunikatem `HMS 0500_0500_0001_0007` na ekranie drukarki. SpoolPilot rozwiązuje to poprzez auto-detekcję firmware i 3 jawne tryby dostępne 1 klikiem na pigułce MQTT w nagłówku LIVE (PC i Android):

- **Auto (Zalecany):** automatycznie wykrywa firmware z Authorization Control oraz reaguje na pierwszy sygnał `HMS 0500_0500_0001_0007`, przełączając się bezbłędnie na Cloud-Safe. Przy włączonym LAN Developer Mode korzysta z pełnego zapisu MQTT.
- **🛡️ Cloud-Safe (LED + Odczyt):** wycisza wszystkie zablokowane pakiety zapisu MQTT (zero irytujących komunikatów na ekranie drukarki!). **Światło LED komory/głowicy (`ledctrl`)**, pełna telemetria, kamera, FTPS, liczenie gramów, Spool-Finisher 3MF, programowy Podajnik z suszarki i Smart Plug działają w 100% bez błędów!
- **🔓 Pełny LAN (Developer Mode):** pełne dwukierunkowe sterowanie MQTT (Pauza, Wznów, Stop, prędkość 50–166%, wentylator chłodzenia stołu na żywo, Wirtualny RFID, 1-klik MQTT Auto-Refill, auto-pauza AI Guard). Wymaga włączenia *LAN Only Mode → Developer Mode* w menu drukarki.

### 3.1 Pełna tabela: Co działa w jakim trybie? (dostępna też wewnątrz aplikacji)

| Funkcja SpoolPilot | 🛡️ Cloud-Safe (Chmura / Nowy FW) | 🔓 Pełny LAN (Developer Mode) | 📴 PC Wyłączony / Offline |
| --- | --- | --- | --- |
| **Telemetria Live, Temperatury, Warstwy, ETA, Oś zmian koloru, Liczenie gramów v2** | ✅ 100% (LAN MQTT odczyt + FTPS) | ✅ 100% (LAN MQTT + FTPS) | ✅ Android Direct LAN / Cloud Catch-Up |
| **💡 Światło LED komory / głowicy (`ledctrl`)** | ✅ 100% (zero błędów na ekranie!) | ✅ 100% | ✅ Android Direct LAN |
| **📷 Kamera na żywo + AI Spaghetti Guard** | ✅ 100% (skan + alerty push/Toast) | ✅ 100% (+ automatyczna pauza druku) | — (wymaga serwera PC lub Bambu Handy) |
| **🌲 G-code Studio (98 presetów, 124 profile dysz, 27 filamentów, Wieże, X-Ray, Melodie)** | ✅ 100% | ✅ 100% | ✅ 100% (również Android Offline!) |
| **❄️ Hybrydowe Chłodzenie Stołu PEI (G-code + LAN MQTT)** | ✅ Autonomiczna czasówka G-code + alert termistora | ✅ Czasówka G-code + dogaszenie MQTT do dokładnej °C | ✅ Autonomiczna czasówka G-code w drukarce |
| **🥇 Spool-Finisher `.gcode.3mf` (Auto-Import + FTPS)** | ✅ 100% (wysyłka przez Bambu Connect / Studio) | ✅ 100% | ✅ 100% (plik lokalny) |
| **🔥 Podajnik z Suszarki (Dryer Feed Bypass)** | ✅ 100% (programowy + dokładne gramy, zero popupów) | ✅ 100% (+ zapis profilu Wirtualnego RFID) | ✅ Lokalny zapis stanu na Androidzie |
| **⏸️ Pauza / Stop / Prędkość / Ręczny nawiew / Wirtualny RFID / 1-klik MQTT Auto-Refill** | 🔒 Zablokowane przez FW (użyj 1-klik Bambu Handy lub Spool-Finisher `.3mf`) | ✅ 100% | — |
| **🔌 Smart Plug, Kopie zapasowe, Powiadomienia, Wycena, Statystyki, Serwis** | ✅ 100% | ✅ 100% | ✅ 100% |

> **Ważne dla Bambu Lab A1 / A1 mini + AMS Lite:** Jeśli korzystasz z Bambu Handy w chmurze na najnowszym firmware, wybierz **Auto** lub **Cloud-Safe** — zachowasz 100% działania Bambu Handy, pełną telemetrię, pobieranie `.gcode.3mf` po FTPS, precyzyjne liczenie gramów, LED, **Spool-Finisher .3mf** (końcówka szpuli RFID na AMS Lite!) oraz autonomiczne chłodzenie stołu w G-code, bez ani jednego błędu HMS na ekranie drukarki.

---

## 4. Ekran LIVE, Tryb Czysty vs Ekspert, AI Spaghetti Guard i 4 Widżety Androida

### 4.1 Nowoczesny układ LIVE (1 rzut oka — PC Windows i Android)

- **Uproszczony nagłówek drukarki:** nazwa aktywnej drukarki + **1 główna pigułka statusu** (`Drukuje %` / `Studzenie PEI` / `Gotowa` / `Offline`) + **1 klikalna pigułka trybu MQTT** (przenosi prosto do wyboru trybu i tabeli zgodności). Model, pole robocze, sterownik, IP, firmware i sygnał Wi-Fi widnieją w jednej dyskretnej linii technicznej pod spodem.
- **Czysty widok w IDLE:** gdy drukarka nie drukuje (`IDLE` / `OFFLINE` przy `0%`), zbędny pasek postępu `0%` i licznik `0/0` automatycznie się zwijają. Po starcie wydruku pasek postępu, warstwy, ETA, prędkość wentylatorów i wskaźnik aktywnej szpuli rozwijają się automatycznie.
- **Maksymalnie 3 przyciski codzienne + `⋯ Więcej akcji`:** pod temperaturami (Dysza, Druga Dysza na H2D, Stół PEI, Komora z żywym przełącznikiem `°C / °F`) znajdują się wyłącznie główne akcje (PC: *Chłodzenie stołu*, *Kamera*, *⋯ Więcej*; Android: *Bambu Handy*, *Chłodzenie stołu*, *⋯ Więcej akcji*). Akcje rzadsze (LED, AMS Color Swap, Alert stołu, Nocne Auto-Off, Pasek blokady) schowano w rozwijanym panelu.
- **Aktywna szpula i 3-stanowy margines ryzyka braku filamentu:** w trakcie druku SpoolPilot na żywo prognozuje zużycie silnikiem v2 oraz oblicza dynamiczny *margines dryfu* (`clamp(gramy_od_ważenia × 2,5%, 5 g, 30 g)`), oznaczając stan: **Bezpiecznie (Zielony)**, **Ryzyko (Żółty — zapas poniżej marginesu)** lub **Brak filamentu (Czerwony)**.
- **Oś czasu zmian koloru AMS i szczegóły zadania z G-code:** pokazuje dokładnie za ile minut i o której godzinie nastąpi kolejna zmiana koloru oraz pełne parametry pocięcia (wysokość warstwy, ściany, wypełnienie, Flow Ratio, PA K, temperatury, obiekty pominięte przez *Skip Object*).

### 4.2 Tryb Czysty (Codzienny) vs Tryb Ekspert (synchronizowany PC ↔ Android)

Ustawienie `ui_experience_mode` (`clean` / `expert`) dostępne jest na górze Ustawień oraz 1 klikiem w lewym dolnym rogu PC (`✨ Tryb: Czysty`) i w szufladzie *☰ Więcej* na Androidzie. **Tryb Czysty** (domyślny) ukrywa zbędne na co dzień moduły (RPG/Gamifikację, 6-silnikowe szukajki modeli i mapę funkcji), zachowując 100% podstawowego warsztatu. Przełączenie na **Tryb Ekspert** natychmiast przywraca absolutnie wszystkie narzędzia bez utraty żadnych danych.

### 4.3 AI Spaghetti Guard (1-wierszowy kompaktowy status)

Na pulpicie PC karta **AI Spaghetti Guard** jest domyślnie zwinięta do 1 czystego wiersza (status, przełącznik WŁ/WYŁ, przycisk *Skanuj klatkę*). Kliknięcie nagłówka lub wykrycie ostrzeżenia/alarmu automatycznie rozwija podgląd klatki, metryki *Sobel Chaos / Blob* (lokalny CV v2 + opcjonalnie Google Gemini Vision API), bezpiecznik Auto-Pauzy (≥85%, w Pełnym LAN) i historię inspekcji.

### 4.4 Pasek Ekranu Blokady i 4 Widżety Ekranu Głównego Androida

- **Usługa tła (`SpoolPilotForegroundService`):** ciche powiadomienie stałe z żywym postępem, warstwą, ETA i temperaturami — działa nawet po zamknięciu aplikacji (również dla wydruków startowanych z PC lub Bambu Studio).
- **4 natywne widżety pulpitu Android:**
  1. `MiniPrinterWidget` — kompaktowy kafelek 2×1;
  2. `SlimStatusWidget` — smukły pasek 4×1 z postępem;
  3. `PrinterAppWidget` — pełna karta 4×2 z temperaturami, warstwami i ETA;
  4. `SpoolRackWidget` — podgląd 4 slotów AMS z kolorami i pozostałymi gramami.

---

## 5. Magazyn Szpul, Archiwum, Lista Zakupów, Suszenie i Skanery (NFC / QR / EAN / AI)

### 5.1 Zarządzanie szpulami, Refille i „Skończyła się (0 g)” vs „Archiwizuj”

- **Dodawanie i edycja szpuli:** marka (wbudowany katalog kolorów z automatycznym dopasowaniem HEX), materiał, podtyp (Basic, Matte, Silk, HF, CF, Marble…), waga netto etykiety (1000 g / 500 g / 250 g), indywidualna tara pustej rolki (`core_weight`), gęstość `density_g_cm3` (dobierana automatycznie z materiału/podtypu), cena/kg, średnica (1,75 / 2,85 mm), profil kalibracji (Flow Ratio, PA K, temp. dyszy i stołu), kod EAN, notatki oraz znacznik **♻️ Refill** (zlicza wolne puste szpule wielokrotnego użytku).
- **Krytyczne rozróżnienie przy kończeniu szpuli:**
  - **🏁 Skończyła się fizycznie (0 g → Archiwum + Kalibracja)** (`POST /api/spools/{id}/finish`) — używaj *wyłącznie*, gdy szpula fizycznie dojechała do pustej tulei! Zapisuje 0 g, uruchamia samokalibrację EMA (globalną i per materiał), odpina sloty AMS/kolejkę, zapisuje nagrobek chmurowy (Bambu Cloud nie wskrzesi pustej szpuli!) i oferuje natychmiastowe *Cofnij* (`undo-finish`).
  - **📦 Archiwizuj (bez kalibracji)** — używaj, gdy odkładasz, sprzedajesz lub wyrzucasz napoczętą szpulę. Chowa szpulę do Archiwum bez żadnego wpływu na współczynniki kalibracji.
- **Lista Zakupów i Prognoza Wykorzystania (Burn-Rate):** wylicza średnie tempo zużycia (g/tydzień) i podpowiada datę „Zamów do” z uwzględnieniem `reorder_lead_days`. Jednym kliknięciem dodasz kończącą się szpulę (lub Refill) na Listę Zakupów z linkami do sklepów.

### 5.2 Suszenie filamentu, timery i higrometr AMS

- Osobny interwał suszenia na rodzinę materiałów (`dry_days_pa_tpu` = 3 dni, `dry_days_petg_abs` = 7 dni, `dry_days_pla` = 30 dni — albo indywidualnie na szpuli).
- Timer suszarki (np. 4h / 55°C) odlicza czas w tle na PC i Androidzie, wysyła powiadomienie po zakończeniu i zapisuje pełną historię suszeń. Dostępny przycisk **Drzemka 3 dni**.
- Na zamkniętych AMS (AMS / AMS 2 Pro / AMS HT) przekroczenie progu `ams_humidity_alert_pct` wyzwala alert wilgotności (z 6-godzinnym cooldownem i 5% histerezy; otwarty AMS Lite jest inteligentnie pomijany).

### 5.3 Skanery: QR, NFC, kody kreskowe EAN/UPC i AI Skaner Etykiet (Gemini Vision)

- **Etykiety QR/NFC do wydruku (`/spools/labels`):** generuj gotowe do druku naklejki QR; na Androidzie zapisuj tagi NFC NTAG213/215 jednym zbliżeniem telefonu — późniejsze przyłożenie natychmiast otwiera kartę szpuli lub przypisuje ją do slotu AMS.
- **Kody kreskowe EAN/UPC + AI Skaner Etykiet:** zeskanuj kod z pudełka filamentu lub zrób zdjęcie etykiety (Google Gemini Vision API działa na PC oraz na Androidzie w Wi-Fi i 4G/5G), aby automatycznie uzupełnić markę, materiał, kolor, wagę i temperatury.

---

## 6. Precyzyjne Liczenie Filamentu v2, Ważenie i 4 Twarde Bezpieczniki

W wersji v8.4.7 rozliczanie gramów zostało podniesione do precyzji wagi kuchennej dzięki 5 współpracującym mechanizmom oraz **4 żelaznym bezpiecznikom gwarantującym ZERO podwójnego liczenia tego samego odpadu**:

| Mechanizm v2 | Jak działa w praktyce | Ustawienia / Endpoint |
| --- | --- | --- |
| **1. Dynamiczny narzut startowy z G-code + M983** | Zamiast stałego ryczałtu 1,5 g analizuje realną ekstruzję przed 1. warstwą w `.gcode.3mf` (np. ~0,34 g przy Turbo Start / Poop Saver vs ~2,3–2,5 g przy starcie fabrycznym z kalibracją `M983`). Na żywo weryfikuje też etap `stg_cur == 8` (odznaczenie Flow Dynamics w Bambu Studio nie doliczy niepotrzebnych 0,95 g!). | `dynamic_gcode_overhead` (WŁ.), `m983_flow_cal_overhead_g` (0,95 g), fallback `per_print_overhead_g` (1,5 g) |
| **2. Ręczne Load / Purge poza drukiem (`stg_cur==24`)** | Gdy drukarka jest w stanie `IDLE` i wykonasz ręczne załadowanie/przepłukanie z menu drukarki lub Handy, SpoolPilot po zakończeniu cyklu automatycznie odejmie mały odpad (domyślnie 1,0 g) z aktywnego slotu AMS/zewnętrznego (z poszanowaniem Dryer Feed Bypass i 12-sekundowym debouncem). **Nigdy nie uruchamia się w trakcie druku!** | `track_manual_load_purge` (WŁ.), `manual_load_purge_g` (1,0 g), wpis `manual_purge` w historii szpuli |
| **3. Korekta gęstości + Auto-kalibracja per materiał** | Uwzględnia stosunek `gęstość_szpuli / gęstość_slicera` (np. PLA Matte 1,32 vs Generic PLA 1,24 = +6,45% dokładności!). Osobna samokalibracja EMA (`α=0,30`) uczy się strat oddzielnie dla `PLA`, `PLA MATTE`, `PLA-CF`, `PETG`, `TPU` itd. — ważenie PETG nie psuje współczynnika PLA. | `use_density_correction` (WŁ.), `per_material_calibration` (WŁ.), pole `density_g_cm3` na szpuli |
| **4. Osobny licznik zmian koloru AMS** | Oddziela procentowy mnożnik druku od mikro-odpadu mechanicznego (cięcie/końcówka) na każdą zmianę koloru AMS (domyślnie 0,10 g/zmiana — nie dubluje objętości płukania już policzonej przez slicer!). Przy anulowanym wydruku zlicza wyłącznie zmiany wykonane do warstwy przerwania. | `ams_change_waste_g` (0,10 g/zmiana) |
| **5. Indywidualna tara nowej pełnej szpuli (1000 g)** | Połóż fabrycznie nową szpulę raz na wadze kuchennej (np. 1258 g dla 1000 g netto) w oknie Ważenia (PC i Android) → SpoolPilot wylicza i zapisuje dokładną tarę **tej konkretnej rolki** (`258,0 g`). Każde kolejne ważenie ma dokładność ±1 g! | `POST /api/spools/{id}/calibrate-tare` oraz sekcja *Ważysz NOWĄ pełną szpulę?* |

### 4 Twarde Bezpieczniki (Zero Podwójnego Liczenia i Zero Rozjechania Kalibracji)

1. **Albo pomiar z G-code, albo stały ryczałt — NIGDY oba naraz:** stałe `per_print_overhead_g` (1,5 g) wchodzi wyłącznie wtedy, gdy brakło pliku `.gcode.3mf` (np. tryb Cloud bez FTPS) lub G-code nie zawiera ruchów startowych przed 1. warstwą.
2. **Odrzucanie outlierów (>12–15% różnicy):** jeden pominięty wydruk offline albo wyrzucona końcówka nigdy nie zepsują współczynnika strat.
3. **Wygładzanie EMA (`α = 0,28–0,30`) + twardy limit `0% – 6%`:** kalibracja zmienia się łagodnie i nigdy nie „odleci”.
4. **Zero grzebania wstecz:** kalibracja (w tym opcjonalny *Podgląd kalibracji z archiwalnych szpul ≥500 g i resztką 1–80 g* pod `GET /api/spools/calibration-preview`) działa wyłącznie na **przyszłe** wydruki — nigdy nie modyfikuje historii ani obecnych wag szpul.

---

## 7. Komplet Narzędzi AMS i Wykorzystanie Końcówki Szpuli do Zera

Wszystkie narzędzia AMS zebrano w jednej przejrzystej sekcji z zakładkami: na PC **Biblioteka i Slicery → Zmiana koloru AMS** (5 zakładek), a na Androidzie **⋯ Więcej akcji → Zmiana koloru AMS** (4 zakładki):

| Narzędzie AMS | Zgodność z trybem | Zastosowanie i sposób działania |
| --- | --- | --- |
| **🥇 Spool-Finisher `.gcode.3mf` (z Auto-Importem!)** | ✅ Cloud-Safe, ✅ Pełny LAN, ✅ Offline, ✅ Bambu RFID + AMS Lite | Rozwiązuje blokadę RFID/AMS Lite przy kontynuacji *innym kolorem* bez pauzy! Kliknij **⚡ Auto-Import i Analizuj** (automatycznie pobiera najnowszy pocięty `.gcode.3mf` z aktywnego wydruku FTPS, Biblioteki 3D, Pobranych lub Slicera — albo **📡 Pobierz z drukarki**). Aplikacja wylicza dokładną warstwę przed końcem szpuli (z zapasem bezp.), wstrzykuje czystą zmianę `M620/T/M621`, przelicza `.md5`, aktualizuje `slice_info.config` i automatycznie zapisuje plik do Biblioteki 3D (1 klik → Bambu Connect). |
| **⚡ 1-Klik Smart 0 g Auto-Refill** | 🔓 Pełny LAN (automat) lub 🛡️ Cloud-Safe (prowadzony) | Włącza firmware *AMS Filament Backup* i tymczasowo klonuje kolor/profil kończącego się slotu na slot zapasowy dowolnego koloru, zjeżdżając starą szpulę do 0 g. Po wydruku **automatycznie przywraca prawdziwy kolor i odczyt RFID**! |
| **🔥 Podajnik z Suszarki (Dryer Feed Bypass)** | ✅ Cloud-Safe (programowy) i 🔓 Pełny LAN (+ RFID) | Masz na uchwycie AMS Lite szpulę Bambu RFID, a chcesz puścić filament wprost z zewnętrznej suszarki (Sunlu S2 / Space Pi) do tego samego wlotu bez zdejmowania szpuli z uchwytu? Włącz Dryer Feed Bypass: SpoolPilot parkuje szpulę z uchwytu, rozlicza 100% gramów i Pre-Flight na szpuli z suszarki (w Cloud-Safe zero błędów na drukarce!), a po druku 1 klikiem przywraca szpulę z uchwytu. |
| **🔄 Podmiana w Pauzie (Pause Swap)** | ✅ Cloud-Safe i 🔓 Pełny LAN | Gdy wydruk zatrzymał się na braku filamentu i fizycznie zakładasz nową szpulę w ten sam slot: wpisujesz aktualny % postępu, a SpoolPilot archiwizuje pustą szpulę (0 g + samokalibracja) i dzieli gramy trwającego wydruku proporcjonalnie między starą a nową szpulę. |
| **📡 Wirtualny RFID & 🔓 AMS Lite Unlock** | 🔓 Pełny LAN (Developer Mode) | Jednym kliknięciem zapisuje do dowolnego slotu AMS kolor, profil (`tray_info_idx`), temperatury min/max oraz K-Factor (Pressure Advance) z magazynu SpoolPilot. *AMS Lite Unlock* wyłącza `tray_read_option`, pozwalając na klonowanie slotu nawet przy oryginalnych szpulach RFID po wysunięciu/wsunięciu końcówki na 3 cm. |

---

## 8. Hybrydowe Chłodzenie Stołu PEI (bez błędów M190 R) i A1 / A1 mini

SpoolPilot nigdy nie używa niebezpiecznej komendy `M190 R` (która w firmware Bambu Lab wywołuje błąd HMS). Zamiast tego oferuje **dwa uzupełniające się systemy chłodzenia — i możesz włączyć OBA JEDNOCZEŚNIE (Tryb Hybrydowy)!**

| System chłodzenia | Gdzie włączyć | Jak działa i kiedy się sprawdza |
| --- | --- | --- |
| **1. Chłodzenie w G-code (`machine_end_gcode`)** | G-code Studio → Kreator → *Chłodzenie stołu (G-code)* | Wypala bezpieczną sekwencję nad wydrukiem + czasówkę `G4 S...` z nawiewem 100% w samym profilu drukarki / pliku `.3mf`. **Działa w 100% w trybie Cloud-Safe oraz przy WYŁĄCZONYM PC i telefonie!** |
| **2. Chłodzenie na żywo LAN MQTT** | Ustawienia (PC i Android) → *Keep cooling fan ON until bed cools* + próg °C (np. 35°C) | Po zakończeniu wydruku monitoruje realny termistor stołu po LAN MQTT, utrzymując nawiew 100% (z bezpiecznikiem 25 min) aż stół fizycznie spadnie do zadanej temperatury, po czym wyłącza wentylator i parkuje. Wymaga włączonego PC + Pełnego LAN Developer Mode. |
| **3. Tryb Hybrydowy (OBA NARAZ!)** | Kreator G-code Studio → przycisk **⚡ Włącz oba (Hybryda)** | W Cloud-Safe lub przy wyłączonym PC wykonuje się pełna autonomiczna czasówka G-code i głowica czysto parkuje. W Pełnym LAN + PC ON, jeśli po czasówce G-code stół nadal ma powyżej zadanej °C, LAN MQTT bezpiecznie podnosi Z (`ZUP`), wraca nad wydruk (`ZHOVER +10 mm`), dogasza omiataniem do dokładnej temperatury termistora, parkuje i wykonuje `M18`! **Zero konfliktów i zero uwięzionej głowicy!** |

### Dlaczego w opisach A1 / A1 mini pojawia się „ciche chłodzenie pasywne”?

Na drukarkach z otwartą ramą (A1 / A1 mini) nadmuch części (`P1`) nad samym wydrukiem świetnie chłodzi stół PEI. Wyjątkiem są **dwie konkretne sytuacje**:

1. **Model bardzo wysoki sięgający sufitu osi Z** (>175 mm na A1 mini lub >251 mm na A1): brak miejsca na bezpieczne uniesienie dyszy nad wydruk, a włączanie `P1` na 100% nad gumowym czyścikiem na krawędzi stołu nie chłodzi płyty i tylko głośno wyje — dlatego SpoolPilot automatycznie wybiera ciche pasywne stygnięcie + powiadomienie z termistora.
2. **Tryb Cloud-Safe (zablokowany zapis MQTT):** jeśli nie masz chłodzenia w G-code, SpoolPilot nie wysyła zablokowanych komend wentylatora MQTT (zero błędów HMS), tylko czeka na realny termistor stołu i powiadamia Cię, gdy płyta osiągnie ≤35°C.

---

## 9. G-code Studio: 98 Presetów, 124 Profile Dysz i 27 Filamentów (Anti-Knock)

**G-code Studio** działa w 100% na PC oraz **w 100% OFFLINE na Androidzie** (identyczny katalog zsynchronizowany przez `export_gcode_studio_offline.py`). Wszystkie presety i profile można wgrywać jednym kliknięciem prosto do Bambu Studio / OrcaSlicer albo wstrzykiwać bezpośrednio w plik `.3mf` / `.gcode`.

### 9.1 Rozkład wszystkich 124 profili procesu (dysz)

| Średnica dyszy | Liczba profili | Zakres zastosowań i wbudowana ochrona podpór drzewiastych |
| --- | --- | --- |
| **0.2 mm** | 30 profili | Figurki, miniatury, mikrotekst, biżuteria, litofany (warstwy 0.06–0.14 mm) z pełną stabilizacją cienkich gałęzi drzew. |
| **0.4 mm** | 31 profili | Uniwersalne profile jakościowe, szybkie, wytrzymałościowe, mechaniczne, tryb wazy i wielokolorowe AMS. |
| **0.6 mm** | 33 profile | Szybkie części użytkowe, Gridfinity, obudowy, materiały z włóknem (PLA-CF, PETG-CF, PA6-CF). |
| **0.8 mm** | 30 profili | Masywne elementy konstrukcyjne, szybkie prototypy, donice, grube ścianki i wysoki przepływ. |

### 9.2 Pełnopredkościowy Tree Support Anti-Knock (0% zwalniania wydruku!)

Łamanie podpór drzewiastych (szczególnie na A1 / A1 mini z ruchomym stołem Y) eliminuje się **bez zwalniania prędkości druku** — SpoolPilot ma tę ochronę wbudowaną fabrycznie we **wszystkich 119 profilach nie-wazowych** (ze 124 łącznie) oraz we **wszystkich 27 profilach filamentów**:

- **Niekolizyjne wypełnienie:** wyłącznie `gyroid` lub `crosshatch` (zero krzyżującego się *Grid/Cubic* zahaczającego o dyszę).
- **Wzmocniona geometria drzew:** `tree_support_wall_count = 2`, kołnierz `tree_support_brim_width = 7–8 mm`, kąt 40°, bezpieczna średnica pnia i dystans Z `0.20–0.22 mm`.
- **`reduce_crossing_wall = 1` + `reduce_infill_retraction = 0`:** dysza omija ściany i wykonuje czysty Z-Hop przy każdym przelocie.
- **27 profili filamentów ze Spiral / Slope Lift Z-Hop:** `0.5 mm Spiral Lift` dla PLA, `0.6 mm Spiral Lift` dla PETG i kompozytów (CF/ABS/ASA/PA), `0.4 mm Slope Lift` dla miękkiego TPU — głowica przelatuje nad podwiniętymi czubkami bez zmniejszania prędkości druku!
- **Dodatkowy preset 1-klik:** `tree_support_antiknock` (98. preset) naprawia dowolny istniejący projekt `.3mf` z MakerWorld jednym kliknięciem!

---

## 10. G-code Studio Power Tools (PC + Android Offline)

Wszystkie zaawansowane narzędzia Power Tools działają zarówno na PC, jak i offline na Androidzie (eksport gotowego `.gcode` / `.3mf` / szablonu):

| Narzędzie G-code Studio | Możliwości i praktyczne zastosowanie |
| --- | --- |
| **🧙 Kreator Start/End G-code + Diff vs Fabryczny** | 5 gotowych szablonów (w tym *Turbo Start + Poop Saver* oszczędzający czas i ~1,1 g na każdym wydruku, *Cichy Start*, *Hybrydowe Chłodzenie*). Podgląd **Diff vs Fabryczny** podświetla na zielono/czerwono każdą zmienioną linię G-code przed zapisem profilu. |
| **🗼 Pakiet Wież Kalibracyjnych** | Wstrzykuje dokładne kroki kalibracji bezpośrednio w dowolny plik `.3mf`, `.gcode.3mf` lub `.gcode`: **PA K-Factor** (`M900`), **Flow %** (`M221`), **Prędkość %** (`M220`), **Wentylator %** (`M106`) oraz **Temperaturę** (`M104`) — wraz z gotową **tabelą linijki Z (mm → wartość)** do odczytu suwmiarką. |
| **🔬 Inspektor Warstw X-Ray & Audyt Bezpieczeństwa** | Analizuje pocięty plik, rysuje 4 wykresy SVG (temperatura dyszy, stół, wentylator, prędkość/Z) oraz sprawdza **10 sprzętowych reguł bezpieczeństwa** (m.in. zakazane `M190 R`, przekroczenie limitu X/Y/Z drukarki, za wysoka temp. dyszy dla PTFE/materiału, brak chłodzenia, podejrzane retrakcje, brak powrotu `G90`). |
| **🎯 Planer Zdarzeń Wielowarstwowych** | Dodaje dowolną liczbę zdarzeń po numerze warstwy lub wysokości `Z mm`: pauzy na włożenie magnesów/nakrętek (`M400 U1`), zmiany koloru `M600`, sygnały dźwiękowe `M1006` oraz dynamiczne zmiany temperatury, prędkości i nadmuchu. |
| **🎵 Kompozytor Melodii M1006 & Importer RTTTL** | 12 wbudowanych melodii zakończenia wydruku + wizualny edytor nut (z regulacją głośności i podglądem Web Audio 100% offline!) + importer dzwonków RTTTL oraz przycisk **🧙 Wyślij do Kreatora End G-code**. |
| **🔧 4 Makra Serwisowe Offline** | Generuje gotowe pliki `.gcode` pod wybrany model drukarki: **Cold-Pull** (czyszczenie dyszy nylonem/PLA), **Heat-Soak** (wygrzewanie stołu/komory), **Bezpieczna Wymiana Dyszy** (parkowanie z przodu) oraz **Color-Flush Purge** (przepłukanie po ciemnym filamencie). |
| **📂 Menedżer Profili + Porównywarka JSON + Ściągawka** | Podgląd i usuwanie duplikatów profili Bambu/Orca, **⚖️ Porównaj 2 Profile** (kolorowy Diff parametrów JSON), eksport/import paczek `.zip` oraz przeszukiwalna **Ściągawka 25 komend G-code Bambu Lab offline**. |

---

## 11. 53 Poradniki 3D, Print Doctor (12 Usterek), Biblioteka 3D i Most Slicerów

### 11.1 53 Dwujęzyczne Poradniki 3D + Print Doctor + Tabele

- **53 poradniki praktyczne (PL + EN):** podzielone na grupy tematyczne (kalibracja, materiały PLA/PETG/TPU/ABS/PA-CF, dysze 0.2–0.8 mm, podpory drzewiaste, AMS, suszenie, adhezja PEI, mechanika i gwinty, bezpieczeństwo). Zawierają dedykowany **Poradnik #53** o eliminacji łamania podpór drzewiastych bez zwalniania.
- **Print Doctor (12 najczęstszych usterek druku):** interaktywna diagnostyka objaw → przyczyna → gotowe parametry naprawy (m.in. łamanie podpór drzewiastych, nitkowanie, podwijanie narożników, szew Z, słaba pierwsza warstwa, zatykanie dyszy).
- **Narzędzia pomocnicze:** tabela luzów pod śruby metryczne M2–M8 i wkładki termoplastyczne oraz interaktywna **Porównywarka Materiałów** (wytrzymałość, HDT, elastyczność, wymagania suszenia).

### 11.2 Biblioteka 3D, Obserwator Pobranych, Pre-Flight Check i Most Slicerów

- **Obserwator folderu Pobrane (`watch_windows_downloads`):** automatycznie przechwytuje pobrane pliki `.stl`, `.3mf`, `.gcode.3mf`, `.step`, `.obj` i archiwa `.zip` (np. Thingiverse/Cults3D), renderuje izometryczną miniaturę 3D, oblicza wymiary X×Y×Z mm, objętość cm³, dopasowanie do stołu A1 mini oraz szacowane gramy. Sprawdza strumień `Zone.Identifier`, dzięki czemu nie dubluje plików otwieranych bezpośrednio przez MakerWorld → Bambu Studio.
- **Pre-Flight Check `.3mf`:** wrzuć pocięty `.gcode.3mf` przed kliknięciem „Drukuj”, aby porównać zapotrzebowanie każdego koloru z realnym stanem szpul w AMS (z uwzględnieniem marginesu dryfu) i wykryć niezgodność średnicy dyszy lub brak filamentu.
- **Most Slicerów (Bambu Studio, OrcaSlicer, PrusaSlicer, Creality Print):** automatyczna synchronizacja aktywnych szpul, kolorów, cen/kg i profili kalibracji (Flow / PA K) wprost do presetów filamentów slicera (`studio_auto_sync_spools`, `export_all_slicers`) oraz inteligentne otwieranie modelu z wstrzyknięciem aktywnych slotów AMS (`studio_inject_ams_spools`).

---

## 12. Wyszukiwarka 3D, Kolejka, Zlecenia, Wycena, Statystyki, Serwis PEI i RPG

- **🔍 Wyszukiwarka 3D i Odkrywanie (Tryb Ekspert):** dwujęzyczna wyszukiwarka PL+EN (`search_bilingual_enabled`) przeszukująca jednocześnie **6 silników** (MakerWorld, Printables, Thingiverse z opcjonalnym tokenem API, Thangs, Cults3D, GrabCAD), spersonalizowane *Dla Ciebie (200+ modeli)* na bazie Twoich szpul i wydruków, 48 kategorii oraz 260 pomysłów (Blueprints).
- **📋 Kolejka Wydruków i Zlecenia Klientów:** planuj serię wydruków z przypisaniem szpuli, modelu z Biblioteki 3D, priorytetu, klienta, wycenionej kwoty i flagi *Nocne Auto-Off*. Moduł **Zleceń i ROI** liczy przychód, koszt filamentu + prądu, czystą marżę i zwrot inwestycji zakupu drukarki (`printer_purchase_price_pln`).
- **💰 Kalkulator Wyceny (1 klik z historii lub ręcznie):** oblicza cenę z uwzględnieniem realnych gramów filamentu, ceny szpuli, prądu (w tym **dwustrefowej taryfy nocnej**), amortyzacji maszyny (zł/h), robocizny, odpadu %, ryzyka %, marży % i VAT %.
- **📊 Statystyki, Heatmapa 7×4 i Serwis PEI:** pełna historia wydruków z podziałem na sloty AMS, zdjęciem po wydruku, kosztem kWh i archiwum `.3mf`; heatmapa aktywności 7×4, wycena magazynu, licznik motogodzin, harmonogram konserwacji z wyprzedzeniem `maintenance_warn_before_hours` oraz licznik wydruków od mycia płyty PEI (`pei_wash_interval_prints`).
- **🏆 RPG i Gamifikacja (opcjonalna, ukrywana w Trybie Czystym):** 156 celów i wyzwań warsztatowych, rangi, serie drukowania (streaks) oraz odznaki XP — w pełni wyłączalne przez `gamification_enabled`.

---

## 13. Gniazdka Smart Plug, Powiadomienia, Cisza Nocna i Flota Multi-Vendor

### 13.1 Gniazdka Smart Plug i Bezpieczne Nocne Auto-Off

- **7 obsługiwanych integracji (PC + Android 100% parytetu):** `Shelly` (Gen1/Gen2/Gen3), `Tasmota`, `TP-Link Tapo`, `TP-Link Kasa`, `Tuya` (Local Key + Device ID), `Home Assistant` oraz własny `Webhook` (zabezpieczony przed SSRF).
- **Nocne Auto-Off (`smart_plug_auto_off_night`):** po zakończeniu wydruku SpoolPilot **nigdy nie odcina prądu na gorącej głowicy** — czeka aż temperatura dyszy spadnie poniżej `smart_plug_off_nozzle_c` (domyślnie 50°C), z ochroną przed błędnymi odczytami `NaN`, po czym bezpiecznie wyłącza zasilanie drukarki.

### 13.2 Kanały powiadomień i Cisza Nocna

- **4 kanały równolegle:** natywne powiadomienia Windows Toast, centrum powiadomień w przeglądarce (+ opcjonalny dźwięk i lektor głosowy TTS), **ntfy.sh** (push na telefon bez konta) oraz **Discord Webhook**.
- **Cisza Nocna (`quiet_hours_enabled`, domyślnie 22:00–07:00):** wycisza niekrytyczne powiadomienia (kamienie milowe, etapy) w nocy, przepuszczając zawsze alarmy bezpieczeństwa (AI Spaghetti Guard).

### 13.3 Flota Multi-Vendor (45 presetów, przełączanie 1 klikiem)

| Sterownik | Protokół | Zakres obsługi |
| --- | --- | --- |
| **Bambu Lab (Verified)** | LAN MQTT (8883) + FTPS (990) + Cloud API | Pełna telemetria, AMS/AMS Lite/AMS 2 Pro/AMS HT, H2D dual-nozzle, `.gcode.3mf`, kamera, LED, Cloud-Safe i Developer Mode. |
| **Klipper / Moonraker** | HTTP REST (domyślny port 7125) | Telemetria, dokładne `filament_used_mm → g` z gęstością szpuli, pauza/wznów/stop, kamera MJPEG/snapshot dla AI Guard. |
| **PrusaLink** | REST API v1 (klucz API) | Obsługa Prusa MK4/MK4S, Core One, XL, Mini+ — status, temperatury, postęp, sterowanie i rozliczanie zamontowanej szpuli. |
| **OctoPrint / Marlin** | OctoPrint REST API (klucz API) | Uniwersalne wsparcie dla drukarek Marlin/Ender/Anycubic/Artillery z kamerą i rozliczaniem gramów. |

---

## 14. Wtyczka Elgato Stream Deck SDK v2 (6 Kafelków Na Żywo)

Pobierz `SpoolPilot-StreamDeck-v8.4.7.streamDeckPlugin` z GitHub Releases i kliknij dwukrotnie — wtyczka zainstaluje się automatycznie w aplikacji Elgato Stream Deck. W inspektorze kafelka podaj adres serwera PC (domyślnie `http://127.0.0.1:8090` lub adres LAN IPv4/IPv6 w nawiasach) i opcjonalny token parowania.

| Kafelek (UUID) | Wyświetlanie na żywo (SVG) | Akcja po naciśnięciu przycisku |
| --- | --- | --- |
| **Print Progress & ETA** (`com.spoolpilot.progress`) | Pierścień postępu %, aktualna warstwa, pozostały czas ETA lub status Offline/Gotowa. | Odświeża natychmiast telemetrię i otwiera panel LIVE SpoolPilot. |
| **Nozzle & Bed Temps** (`com.spoolpilot.temps`) | Na żywo temperatury dyszy i stołu PEI (°C lub °F) z kolorowym wskaźnikiem nagrzewania. | Szybki podgląd / uzbrojenie chłodzenia stołu PEI. |
| **Spool / AMS Slot** (`com.spoolpilot.spool`) | Kolor, materiał i pozostałe gramy wybranego slotu AMS (A1–D4 lub szpula zewnętrzna). | Przełącza widok lub otwiera szybkie ważenie wybranego slotu. |
| **Chamber LED** (`com.spoolpilot.led`) | Stan oświetlenia komory/głowicy (WŁ./WYŁ.). | Przełącza światło LED (`ledctrl`) — **działa nawet w trybie Cloud-Safe!** |
| **Safe Pause / Resume** (`com.spoolpilot.pause`) | Aktualny stan druku (Drukuje / Pauza). | **Bezpieczna pauza z podwójnym kliknięciem** (chroni przed przypadkowym wciśnięciem łokciem!). |
| **AI Spaghetti Guard** (`com.spoolpilot.aiguard`) | Status strażnika AI i wynik ostatniej inspekcji. | Wyzwala natychmiastowy skan pojedynczej klatki kamery AI Guard. |

---

## 15. Kompletny Wykaz Wszystkich 131 Ustawień, Kopie Zapasowe i Auto-Updater

Na górze Ustawień (PC i Android) znajdują się **Podstawowe ustawienia codzienne** (Tryb Czysty/Ekspert, Motyw, Język, Drukarka + Tryb MQTT), a pozostałe opcje zgrupowano w zwijanych akordeonach. Wpisanie dowolnego słowa (np. `m983`, `tuya`, `webdav`, `tara`) w wyszukiwarce Ustawień **automatycznie rozwija pasujące akordeony i podświetla szukane pole**.

| Kategoria | Wszystkie 131 edytowalnych kluczy ustawień (synchronizowane PC Windows ↔ Android) |
| --- | --- |
| **Wygląd, Język i Tryb (7)** | `language` (EN/PL/DE/ES/FR/CS), `ui_experience_mode` (`clean`/`expert`), `ui_theme` (`dark`/`oled`/`light`), `ui_density` (`comfortable`/`compact`), `temp_unit` (`C`/`F`), `gamification_enabled`, `voice_tts_enabled` |
| **Precyzyjne Liczenie Filamentu v2 (14)** | `dynamic_gcode_overhead`, `m983_flow_cal_overhead_g`, `per_print_overhead_g`, `waste_multiplier_pct`, `auto_calibrate_waste_factor`, `per_material_calibration`, `use_density_correction`, `ams_change_waste_g`, `track_manual_load_purge`, `manual_load_purge_g`, `material_waste_factors_json`, `waste_calibration_samples`, `waste_last_calibrated_at`, `waste_last_drift_g` |
| **Szpule, Suszenie i Serwis (13)** | `low_spool_threshold_g`, `auto_archive_empty_g`, `default_spool_tare_g`, `default_filament_diameter_mm`, `extra_reusable_spools`, `reorder_lead_days`, `dry_days_pa_tpu`, `dry_days_petg_abs`, `dry_days_petg_tpu`, `dry_days_pla`, `prints_since_pei_wash`, `pei_wash_interval_prints`, `maintenance_warn_before_hours` |
| **Stawki, Prąd i Wycena (15)** | `currency` (PLN/EUR/USD/GBP/CZK), `default_cost_per_kg`, `energy_cost_per_kwh`, `energy_night_tariff_enabled`, `energy_night_rate_kwh`, `energy_night_start`, `energy_night_end`, `printer_avg_watts`, `machine_depreciation_pln_h`, `labor_rate_pln_h`, `printer_purchase_price_pln`, `quote_default_margin_pct`, `quote_default_vat_pct`, `quote_default_waste_pct`, `quote_default_risk_pct` |
| **Automatyka Drukarki i Chmura (11)** | `active_fan_until_bed_cooled`, `bed_cooled_temp_c`, `auto_clear_finished_after_cooldown`, `blink_led_on_finish`, `auto_finish_photo`, `cloud_sync_enabled`, `cloud_sync_interval_sec`, `bambu_cloud_region`, `auto_create_rfid_spools`, `start_with_windows`, `close_to_tray` |
| **AI Spaghetti Guard i Smart Plug (15)** | `ai_guard_enabled`, `ai_guard_interval_sec`, `ai_guard_sensitivity`, `ai_guard_auto_pause`, `ai_guard_auto_light`, `gemini_api_key`, `smart_plug_enabled`, `smart_plug_type` (7 typów), `smart_plug_ip`, `smart_plug_user`, `smart_plug_password`, `smart_plug_device_id`, `smart_plug_local_key`, `smart_plug_auto_off_night`, `smart_plug_off_nozzle_c` |
| **Powiadomienia i Cisza Nocna (20)** | `quiet_hours_enabled`, `quiet_hours_start`, `quiet_hours_end`, `notify_windows_toast`, `notify_browser`, `notify_sound`, `notify_print_finish`, `notify_print_failed`, `notify_stage_changes`, `notify_progress_milestones`, `notify_bed_cooled`, `notify_drying_reminder`, `notify_low_spool`, `notify_maintenance_due`, `notify_ams_humidity`, `ams_humidity_alert_pct`, `notify_printer_offline`, `notify_printer_online`, `ntfy_topic`, `discord_webhook_url` |
| **Slicery, Pobrane i Wyszukiwarka (16)** | `preferred_slicer`, `export_all_slicers`, `watch_windows_downloads`, `auto_open_caught_in_studio`, `studio_inject_ams_spools`, `studio_auto_sync_spools`, `studio_sync_interval_min`, `studio_weight_in_preset_name`, `last_studio_sync_at`, `last_studio_filament_sync_at`, `last_studio_sync_count`, `last_studio_filament_sync_count`, `search_bilingual_enabled`, `search_default_sort` (`smart`/`popular`/`newest`), `rec_preferred_themes`, `thingiverse_api_token` |
| **Kopie Zapasowe, CSV i Aktualizacje (20)** | `backup_auto_enabled`, `backup_interval_hours`, `backup_after_print`, `backup_keep_count`, `backup_include_thumbnails`, `backup_local_dir`, `backup_sync_documents_local`, `backup_sync_gdrive_local`, `backup_sync_onedrive_local`, `backup_sync_dropbox_local`, `backup_sync_mega_local`, `dropbox_access_token`, `webdav_url`, `webdav_user`, `webdav_password`, `last_backup_at`, `last_backup_path`, `csv_delimiter` (`;`/`,`), `auto_check_updates`, `update_channel` (`stable`/`alpha`) |

### 15.1 Kopie zapasowe (`.zip` SHA-256) i Auto-Aktualizator (Stable vs Alpha)

- **Kopie `.zip` z weryfikacją SHA-256:** tworzone automatycznie po każdym wydruku (`backup_after_print`), cyklicznie i na żądanie — replikowane równolegle do folderu Dokumenty, lokalnych dysków Google Drive / OneDrive / Dropbox / MEGA oraz na zdalny **WebDAV** (Nextcloud/Synology) lub Dropbox API. Eksport CSV (historia, szpule, zlecenia) obsługuje separator średnika `;` dla polskiego Excela.
- **Auto-Aktualizator 1-klik (PC i Android):** sprawdza GitHub Releases na kanale **Stable** (zalecany) lub **Alpha**, weryfikuje integralność, wykonuje automatyczną kopię bazy SQLite i pobiera instalator `.exe` lub `.apk` jednym kliknięciem.

---

## 16. FAQ, Rozwiązywanie Problemów i Skróty Klawiszowe

| Problem / Pytanie | Pewne rozwiązanie w SpoolPilot v8.4.7 |
| --- | --- |
| **Końcówka szpuli z oryginalnym Bambu RFID na A1 mini + AMS Lite — jak dokończyć innym kolorem?** | Użyj **🥇 Spool-Finisher `.gcode.3mf`** (PC lub Android → *Zmiana koloru AMS*). Kliknij **⚡ Auto-Import i Analizuj** (pobiera ostatni pocięty plik z drukarki / Biblioteki / Pobranych) i **✨ Zbuduj**. Działa w 100% z RFID, AMS Lite i trybem Cloud-Safe — zero pauz i zero przekładania rolek! |
| **Błąd `HMS 0500_0500_0001_0007` na ekranie drukarki Bambu Lab** | Oznacza aktywne *Bambu Authorization Control* w nowym firmware przy połączeniu z chmurą. Kliknij pigułkę trybu MQTT w nagłówku LIVE i wybierz **🛡️ Cloud-Safe** (lub **Auto**). Błędy znikną natychmiast, a LED, telemetria, kamera, FTPS, liczenie gramów, Spool-Finisher i Dryer Feed będą działać dalej w 100%! Pełny zapis MQTT wymaga włączenia *LAN Only + Developer Mode* w menu drukarki. |
| **Drukarka łamie lub przewraca podpory drzewiaste (szczególnie A1 / A1 mini)** | Użyj dowolnego ze **119 nie-wazowych profili dysz SpoolPilot** + jednego z **27 profili filamentów ze Spiral Lift Z-Hop** w G-code Studio (0% zwalniania wydruku!). Na gotowy projekt `.3mf` z MakerWorld użyj 1-klik presetu `tree_support_antiknock`. Szczegóły także w *Poradniku #53* i *Print Doctor*. |
| **Android nie łączy się z serwerem PC po Wi-Fi lub LTE** | W sieci domowej sprawdź, czy PC ma otwarty port `8090` w Zaporze Windows (instalator dodaje regułę automatycznie) i zeskanuj ponownie **📱 Paruj telefon** (adres IP mógł się zmienić w routerze). Poza domem zainstaluj darmowy **Tailscale** na PC i telefonie i wpisz `http://100.x.y.z:8090` w Ustawieniach Androida — albo korzystaj z wbudowanego trybu 4G/5G Bambu Cloud. |
| **Jak uzyskać dokładność wagi szpuli do ±1 g?** | Po zakupie nowej pełnej szpuli (1000 g) połóż ją raz na wadze kuchennej, otwórz okno Ważenia i użyj **⚖️ Ważysz NOWĄ pełną szpulę? → Zapisz dokładną tarę** (np. 1258 g → tara 258 g). Upewnij się też, że masz włączone *Precyzyjne liczenie v2* (dynamiczny narzut G-code, korekta gęstości, `stg_cur==24`, EMA per materiał). Przy końcu szpuli zawsze klikaj **🏁 Skończyła się (0 g)**, a nie zwykłe „Archiwizuj”. |
| **Czy mogę skalibrować straty na podstawie wcześniej zużytych szpul z Archiwum?** | Tak — wejdź w *Ustawienia → Alerty, Stawki i Kalibracja → 🔬 Podgląd kalibracji z archiwalnych szpul*. SpoolPilot pokaże bezpieczny podgląd wyłącznie dla szpul z ≥500 g zużycia i realistyczną resztką 1–80 g (odrzucając anomalie >12%), a po Twoim zatwierdzeniu zastosuje kalibrację wyłącznie na przyszłe wydruki. |

### Szybka ściągawka skrótów i najważniejszych kliknięć

- `Ctrl + K` — Globalna wyszukiwarka (wszystkie funkcje, szpule, wydruki, modele 3D)
- `Klik w gramy szpuli` — Szybkie ważenie / kalibracja tary 1000 g
- `Pigułka MQTT w nagłówku` — Szybka zmiana Cloud-Safe / Pełny LAN + tabela zgodności
- `✨ Tryb: Czysty / Ekspert` — 1-klik przełączanie widoku codziennego i pełnego
- `📘 Instrukcja PDF` — Zawsze dostępna offline (PL: `/docs/manual_pl.pdf`, EN: `/docs/manual_en.pdf`)
