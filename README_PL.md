# 🟢 SpoolPilot v8.2.0 (dawniej BambuSpool) — Uniwersalne Centrum Dowodzenia Drukiem 3D, Magazynem Szpul i Elgato Stream Deck

> 🌐 **Języki:** 🇬🇧 **[English README (Default)](README.md)** | 🇵🇱 **Polski Przewodnik** | 📖 **[Pełna Dokumentacja Techniczna (docs/DOKUMENTACJA_PL.md)](docs/DOKUMENTACJA_PL.md)**

**SpoolPilot v8.2.0** to otwartoźródłowe centrum dowodzenia warsztatem druku 3D dla systemu **Windows 11**, przeglądarki **Web**, kontrolerów **Elgato Stream Deck** oraz aplikacji mobilnej **Android**. Nowości w **v8.2.0**:
- **⚡ Przebudowa Androida pod 120 Hz (Zero Lagów):** 100% asynchroniczne zapytania sieciowe (`ExecutorService` + `httpAsync`, 0 synchronicznych blokad UI), debounced `saveStateAsync`, leniwe renderowanie zakładek, paginacja list (25 + „Załaduj więcej”), 5-ikonowy dolny pasek nawigacji, pływający przycisk `📷` FAB oraz Pull-to-Refresh!
- **🔒 Kuloodporna 4-Kierunkowa Synchronizacja Szpul (Zero Podwójnego Odliczania):** Jedna księga gramów (`grams_deducted = 1`), dopasowanie wyłącznie po twardych ID (`cloud_spool_id`, `RFID`, `spoolman_id`, `client_uuid`), dwukierunkowy import nowych szpul z **Bambu Handy**, tombstony usuniętych szpul, 1-klik `[25%][50%][75%][Własne g]` dla przerwanych wydruków oraz idempotentna kolejka offline (`op_id` + strażnik znaczników czasu).
- **🚀 Wbudowany 1-Klik Auto-Updater GitHub (PC + Android + Stream Deck):** Bezpieczna biała lista domen, blokada podczas aktywnego druku, automatyczny backup `.zip` bazy przed aktualizacją oraz cichy instalator Windows.
- **📷 Skaner Etykiet i Kodów Kreskowych AI (Gemini 3 Flash — PC i 4G/5G bez PC):** Zrób zdjęcie pudełka lub etykiety szpuli (nawet w sklepie na 4G/5G z wyłączonym PC!) — AI uzupełni producenta, materiał, kolor, wagę i tarę z katalogu!
- **✈️ Kontrola Przed Drukiem `.3mf` (Pre-Flight) i 1-Klik Importer Spoolman:** Sprawdzaj zapas gramów wszystkich kolorów w `.3mf` przed drukiem z podpowiedzią najbliższego zamiennika z półki, oraz migruj całą bazę ze **Spoolman** (URL lub `.json`/`.csv`) bez duplikatów!
- **📱 Galeria 4 Widżetów Ekranu Głównego Androida:** `4×2` Command Center Pro (kropki AMS + status AI Guard + skrót skanera), `2×2` Mini Print Tile, `4×1` Slim Status Bar oraz `4×2` AMS / Filament Rack!

## ⚡ 30-Sekundowy Przewodnik Podłączenia Drukarki

Otwórz **Ustawienia → + Dodaj drukarkę** i kliknij **🔍 Auto-Skanuj lokalne Wi-Fi** (2–3 sekundowy skan *tylko do odczytu* automatycznie wykrywa drukarki w sieci domowej — kliknij **Użyj tej drukarki**, aby uzupełnić IP, port i model):

1. **Bambu Lab (`A1 Mini / A1 / P1P / P1S / X1C / X1E / H2D`):** Na ekranie drukarki otwórz **Ustawienia → WLAN** (spisz IP i 8-znakowy Access Code) lub kliknij **☁️ Bambu Cloud**, następnie **🔌 Testuj połączenie**.
2. **Klipper / Moonraker (`Creality K1/K1C/K2 Plus/Ender-3 V3 KE`, `Voron`, `Elegoo Neptune 4`, `QIDI`, `Sovol SV08`):** Kliknij **🔍 Auto-Skanuj Wi-Fi** lub wpisz IP z Mainsail/Fluidd + port **`7125`** (w Creality K1/K2 włącz Moonraker przez Helper Script).
3. **PrusaLink (`Prusa MK4/MK4S/CORE One/XL/MINI+`):** Na ekranie Prusa otwórz **Ustawienia → Sieć → PrusaLink** i przepisz IP (port **`80`**) oraz Klucz API lub hasło Digest.
4. **OctoPrint (`Ender-3 / CR-10 / Anycubic / Marlin`):** W OctoPrint otwórz **Settings → API**, skopiuj **Application Key**, wpisz IP i port **`5000`** (lub **`80`** na OctoPi).

---

- **🎛️ Oficjalna Wtyczka Elgato Stream Deck (`com.spoolpilot.sdPlugin`):**
  - Obsługuje **wszystkie modele Stream Deck** na Windows i macOS: **Mini**, **MK.2**, **XL**, **Neo**, **Stream Deck+ (pokrętła Encoder + ekran dotykowy Touch Strip)**, **Mobile** oraz **Pedal**.
  - **Instalacja 2-klikiem:** Pobierz lub zbuduj plik `dist/SpoolPilot-StreamDeck-v8.1.0.streamDeckPlugin` (`python integrations/streamdeck/build_plugin.py`) i kliknij go dwukrotnie, aby zainstalować w aplikacji Elgato Stream Deck.
  - **6 żywych akcji WebSocket (`144×144` dynamiczne SVG + pasek dotykowy Stream Deck+):**
    1. **Postęp i ETA (`com.spoolpilot.progress`):** Pierścień postępu `%`, czas do końca, warstwa oraz migający czerwony alarm `🚨 AI ALERT` przy wykryciu spaghetti (dotknięcie paska w Stream Deck+ uruchamia natychmiastowy skan AI Guard!).
    2. **Temperatury Dyszy i Stołu (`com.spoolpilot.temps`):** Żywy odczyt `°C` z kodowaniem kolorystycznym stanu grzania/chłodzenia; wciśnięcie pokrętła przełącza oświetlenie LED komory.
    3. **Monitor Szpuli / Slotu AMS (`com.spoolpilot.spool`):** Barwi klawisz i pasek dokładnym kolorem HEX załadowanego filamentu, pokazuje materiał, pozostałe gramy i ostrzeżenie `<100g`; **obrót pokrętła w Stream Deck+** płynnie przełącza `AMS Slot 1 → 2 → 3 → 4 → Aktywna Szpula`!
    4. **Oświetlenie Komory LED (`com.spoolpilot.led`):** Przełącznik 1-klik ON/OFF z grafiką żarówki.
    5. **Bezpieczna Pauza / Wznowienie (`com.spoolpilot.pause`):** Ochrona przed przypadkowym wciśnięciem — wymaga **przytrzymania ≥ 1.2 s** z animowanym pierścieniem potwierdzenia.
    6. **AI Spaghetti Guard (`com.spoolpilot.aiguard`):** Pokazuje status Gemini 3 Vision / CV (`OK`, `WARN`, `ALERT`) i wynik anomalii `%` oraz wyzwala natychmiastową inspekcję klatki (`POST /api/ai-guard/inspect`).
- **4 natywne sterowniki sprzętowe (`backend/drivers/`):**
  - **Bambu Lab (`✓ Zweryfikowany`):** `A1 Mini`, `A1`, `P1P`, `P1S`, `X1`, `X1C`, `X1E`, `H2D`, `H2D Laser` + `AMS Lite / Standard / 2 Pro / HT` + dwukierunkowy sync z Chmurą Filament Managera Bambu Studio 2.09.
  - **Klipper / Moonraker (`⚡ Beta`):** Creality `K1 / K1C / K1 Max / K2 Plus / Ender-3 V3 KE/Hi`, Voron `2.4 / Trident / V0.2`, Elegoo `Neptune 4 / Centauri Carbon`, QIDI `Plus4 / Q1 Pro`, Anycubic `Kobra 3 / Kobra S1`, Sovol `SV08`, RatRig `V-Core 4`.
  - **PrusaLink (`🟠 Beta`):** Prusa `MK4`, `MK4S`, `Core One`, `XL`, `MINI+` (obsługa `X-Api-Key` oraz `HTTP Digest Auth`).
  - **OctoPrint (`🐙 Beta`):** Creality `Ender-3 / CR-10`, Anycubic, Artillery oraz drukarki Marlin.
- **1-Klik „Aktywna / Zamontowana Szpula” + Fizyka Gęstości 1.75 mm:** Automatyczne odliczanie dokładnych gramów (`mm × gęstość g/cm³`) zarówno po ukończeniu, jak i po anulowaniu wydruku.
- **Kreator Dodawania Drukarki w 60 Sekund:** 43+ gotowych presetów automatycznie uzupełniających wymiary stołu `X×Y×Z mm`, moc `W`, port i sterownik + przycisk **Testuj połączenie** na żywo.
- **Uniwersalny Mostek Slicerów:** Automatyczne wykrywanie i eksport profili szpul z cenami do **Bambu Studio**, **OrcaSlicer**, **PrusaSlicer** (`.ini`) oraz **Creality Print**.
- **Uniwersalny AI Spaghetti Guard:** Darmowa analiza klatek kamery (`cv_v2` Sobel + **Gemini 3 Flash Vision**) dla kamer Bambu LAN oraz kamer HTTP/Crowsnest/MJPEG.
- **Prognoza Zużycia (Burn-Rate 30 dni), Mega-Wyszukiwarka 3.0 (6 baz, 48 kategorii, 24 filtry PRO, 28 sortowań) i opcjonalna Grywalizacja RPG MAX.**

## 🚀 Szybki Start

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python.exe desktop_app.py
```

Domyślnym językiem dla nowych instalacji międzynarodowych jest **angielski (`EN`)** — w prawym górnym rogu paska nawigacji możesz w każdej chwili przełączyć język jednym kliknięciem na **Polski (`🇵🇱 PL`)** (a dotychczasowi użytkownicy zachowują swoje zapisane ustawienia z `data/bambuspool.db`).

Pełna dokumentacja architektury, API oraz instrukcja budowania pakietów znajduje się w pliku **[docs/DOKUMENTACJA_PL.md](docs/DOKUMENTACJA_PL.md)**.
