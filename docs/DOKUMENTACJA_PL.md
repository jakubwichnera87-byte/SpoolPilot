# 📖 SpoolPilot v8.4.7 — Pełna Dokumentacja Techniczna i Funkcjonalna (PL)

> **Pełne Instrukcje PDF (Offline — wbudowane w aplikację):**
> - Instrukcja PDF (Polski): [`docs/SpoolPilot_Instrukcja_PC_Windows.pdf`](SpoolPilot_Instrukcja_PC_Windows.pdf) (w aplikacji: `/docs/manual_pl.pdf`)
> - Full PDF Manual (English): [`docs/SpoolPilot_Manual_PC_Windows_EN.pdf`](SpoolPilot_Manual_PC_Windows_EN.pdf) (w aplikacji: `/docs/manual_en.pdf`)
> - Dokumentacja Markdown (English): [`docs/DOCUMENTATION_EN.md`](DOCUMENTATION_EN.md)

**SpoolPilot** to działające w 100% lokalnie (**local-first**) centrum zarządzania drukarkami 3D, magazynem filamentów, kosztami i G-code dla **Windows 10/11**, **Web**, **Androida** oraz **Elgato Stream Deck**.

---

## 1. Architektura Systemu

| Warstwa | Pliki główne | Rola |
| :--- | :--- | :--- |
| **Backend API** | `backend/main.py`, `backend/db.py` | FastAPI + SQLite (WAL) w `%LOCALAPPDATA%\SpoolPilotData` (wersja zainstalowana) lub `SPOOLPILOT_DATA_DIR`. |
| **Sterowniki Drukarek (4)** | `backend/drivers/` (`bambu`, `moonraker`, `prusalink`, `octoprint`) + `backend/printer_hub.py` | 45 wbudowanych profili drukarek, telemetria LAN/Cloud, tryb Cloud-Safe, oś czasu zmian koloru AMS (`next_color_change`), automatyczne odliczanie gramów z G-code. |
| **G-code Studio v8.4.7** | `backend/gcode_studio/` (`engine.py`, `wizard_engine.py`, `nozzle_profiles.py`, `official_bambu_specs.py`, `melodies.py`, `calibration_towers.py`, `gcode_inspector.py`, `layer_events.py`, `melody_composer.py`, `gcode_reference.py`) | **98 presetów** (w tym `🌲 Tree Support Anti-Knock — Pełna Prędkość`), **124 profili dysz** (0.2–0.8 mm — wszystkie 119 profili niewazowych z wbudowaną pełnopredkościową ochroną przeciw łamaniu podpór drzewiastych bez zwalniania!), **27 profili filamentów** (z pełnopredkościowym Spiral Lift Z-Hop), Kreator Start/End + Diff + bezpieczne chłodzenie czasowe bez `M190 R` (w 100% bezkonfliktowe z chłodzeniem LAN MQTT), Pakiet Wież Kalibracyjnych (`.3mf`/`.gcode.3mf`/`.gcode`), Layer X-Ray, Multi-Layer Events, Kompozytor RTTTL + Wyślij do Kreatora, Makra Serwisowe Offline, Porównywarka 2 Profili JSON i Ściągawka Bambu offline. |
| **Poradniki i Print Doctor** | `frontend/studio_guides_extra.js`, `android/assets/www/index.html` | **53 interaktywne poradniki** (w tym #53 Łamanie Podpór Drzewiastych) + **Print Doctor (13 usterek)** na PC i Androidzie (PL/EN). |
| **AI Spaghetti Guard & Skaner** | `backend/ai_guard.py`, `backend/label_scanner.py` | Lokalny detektor krawędzi `cv_v2` + Google Gemini Vision (opcjonalny klucz API) + Auto-Pauza + skaner etykiet szpul. |
| **Slicer Bridge & Cloud** | `backend/bambu_studio.py`, `backend/bambu_cloud.py`, `backend/slicer_bridge.py` | Eksport profili do Bambu Studio, OrcaSlicer, PrusaSlicer i Creality Print + 4-stronna synchronizacja Zero-Double-Deduction (PC/Android ON/OFF). |
| **Smart Plugi** | `backend/smart_plug.py` | Shelly, Tasmota, TP-Link Tapo/Kasa, Tuya Local, Home Assistant i Webhooki (nocne auto-wyłączanie z ochroną `math.isfinite()` przeciw błędnym odczytom `NaN`). |
| **Aplikacja Desktop Windows** | `desktop_app.py`, `frontend/` | Natywne okno WebView + ikona zasobnika + Mini-HUD + motywy Dark/OLED/Light + Compact + live `°C`/`°F` + 6 języków (`EN/PL/DE/ES/FR/CS`). |
| **Aplikacja Android** | `android/` (`MainActivity.java`, `PrintProgressService.java`, `assets/www/`) | 120 Hz WebView offline-first, 4 widżety ekranu głównego, usługa tła z Ciszą Nocną, parowanie 1 skanem QR, NFC/QR, pełny G-code Studio offline. |
| **Elgato Stream Deck** | `integrations/streamdeck/` | Oficjalna wtyczka SDK v2 (6 akcji: `progress`, `temps`, `spool`, `led`, `pause`, `aiguard`, Stream Deck+ Encoders & Touch Strip). |

---

## 2. Hybrydowe Chłodzenie Stołu (G-code + LAN MQTT), Tryby Pracy i A1/A1 mini
- **W Kreatorze G-code (`wait_bed_cool`):** wstrzykuje do `machine_end_gcode` bezpieczną sekwencję czasową (`M140 S0`, `M104 S0`, `M106 P1 S255`, `G4 S...`, `M106 P1 S0` — **zero `M190 R`**!). Działa **w 100% autonomicznie na drukarce nawet w trybie Cloud-Safe oraz przy wyłączonym PC i telefonie**.
- **Na żywo przez LAN MQTT (Ustawienia `Keep cooling fan ON until bed cools` / Kreator `cool_park_center`):** steruje wentylatorem w zamkniętej pętli z prawdziwym termistorem stołu aż `bed_temp <= bed_cooled_temp_c`, po czym zatrzymuje wentylatory, parkuje głowicę, wyłącza silniki (`M18`) i wysyła powiadomienie.
- **❄️⚡ Tryb Hybrydowy (Oba włączone naraz w Kreatorze G-code!):** w `Cloud-Safe` lub przy wyłączonym PC działa autonomiczna czasówka G-code + bezpieczne parkowanie; w `Pełnym LAN (Developer Mode) + PC ON`, jeśli stół po czasówce ma jeszcze powyżej zadanej °C, LAN MQTT płynnie dogasza go omiataniem +10 mm do **dokładnej temperatury z termistora**, po czym parkuje i wysyła powiadomienie!
- **Dlaczego na A1 / A1 mini pojawia się „ciche chłodzenie pasywne”?** A1 i A1 mini nie mają bocznego wentylatora Aux (`P2`) ani komory (`P3`) — mają tylko `P1` na głowicy. Ciche chłodzenie pasywne (naturalne stygnięcie + powiadomienie z termistora) włącza się wyłącznie wtedy, gdy: (1) model sięga sufitu (`>175 mm` A1 mini / `>251 mm` A1) i głowica parkuje nad czyścikiem z boku (włączenie `P1` poza stołem robiłoby tylko hałas bez chłodzenia płyty), albo (2) aktywny jest tryb Cloud-Safe blokujący komendę MQTT `M106` (ale chłodzenie w G-code działa wtedy normalnie nad wydrukiem!).

### Tabela zgodności: Co działa w jakim trybie? (dostępna też na żywo w PC i Androidzie)
| Funkcja | 🛡️ Cloud-Safe (Nowy FW) | 🔓 Pełny LAN (Developer Mode) | 📴 PC Wyłączony / Offline |
| :--- | :---: | :---: | :---: |
| Telemetria Live, Temp., Warstwy, Oś zmian koloru, Gramy | ✅ 100% | ✅ 100% | ✅ (Cloud / Cache) |
| 💡 Światło LED komory / głowicy (`ledctrl`) | ✅ 100% (bez błędów!) | ✅ 100% | — |
| 📷 Kamera + AI Spaghetti Guard | ✅ Alerty | ✅ Alerty + Auto-Pauza | — |
| 🌲 G-code Studio (124 profile Anti-Knock + 27 filamentów + `.3mf`) | ✅ 100% | ✅ 100% | ✅ 100% Offline |
| ❄️⚡ Hybrydowe Chłodzenie Stołu (G-code + LAN MQTT) | ✅ Czasówka G-code + alert | ✅ G-code + dogaszenie MQTT °C | ✅ Czasówka G-code |
| ⏸️ Pauza / Stop / Prędkość / Ruch osi / Ręczny nawiew MQTT | 🔒 (1-tap Bambu Handy) | ✅ 100% | — |
| 🔀 Końcówka szpuli (AMS), Smart Plug, 111/111 Ustawień Android, Kopie | ✅ 100% (Spool-Finisher 3MF) | ✅ 100% (+ 1-klik MQTT) | ✅ 100% |

---

## 3. Wszystkie 4 Konfiguracje Pracy (PC / Android ON & OFF)
| Konfiguracja | Przebieg | Spójność danych |
| :--- | :--- | :--- |
| **PC ON + Android ON** | PC monitoruje LAN MQTT + FTPS `.3mf` (oś zmian koloru, gramy), Android synchronizuje na żywo. | Jednorazowe odjęcie ze szpuli, pełna synchronizacja 2-stronna. |
| **PC OFF + Android ON** | Android działa bezpośrednio przez LAN MQTT / Bambu Cloud, widżety, suszarka i RFID offline. | Po włączeniu PC synchronizacja scala historię bez duplikatów. |
| **PC ON + Android OFF** | PC w zasobniku odejmuje filament, archiwizuje puste szpule, wyłącza Smart Plug i wysyła alerty `ntfy.sh`/Discord. | Android pobiera pełny aktualny stan po otwarciu. |
| **PC OFF + Android OFF** | Drukarka drukuje solo z karty SD / Bambu Handy / Cloud. | **Cloud Catch-Up** po włączeniu PC/Androida dopisuje przegapione wydruki po `task_id` dokładnie raz! |

---

## 4. Nowości v8.4.7 — Precyzyjne Liczenie Filamentu v2, Auto-Import Spool-Finisher i Czysty Interfejs

- **Auto-Import `.gcode.3mf` w Spool-Finisher (PC + Android):** automatycznie skanuje aktywny wydruk FTPS, cache drukarki, Bibliotekę 3D, Pobrane oraz cache Bambu/OrcaSlicer (pomija niepocięte `.3mf` oraz gotowe `*_SpoolFinisher.gcode.3mf`). Obsługuje 1-klik **⚡ Auto-Import i Analizuj**, pobieranie z karty SD drukarki (**📡 FTPS**), składnię wielo-AMS (`0:0`, `1:2`) oraz automatyczny zapis gotowego pliku z przeliczonym `.md5` do Biblioteki 3D.
- **Precyzyjne Liczenie Filamentu v2 (Zero podwójnego liczenia!):**
  1. **Dynamiczny narzut startowy z G-code + M983 Flow Dynamics:** zamiast stałego ryczałtu 1,5 g liczy realną ekstruzję przed 1. warstwą (~0,35 g przy Turbo Start / Poop Saver vs ~2,3–2,5 g przy fabrycznym starcie z M983 / `stg_cur == 8`). Stały ryczałt wchodzi **wyłącznie** przy braku `.gcode.3mf` — nigdy oba naraz.
  2. **Ręczne Load / Purge poza wydrukiem (`stg_cur == 24`):** automatycznie odejmuje konfigurowalny odpad (domyślnie `1,0 g`) z aktywnego slotu AMS/zewnętrznego (z poszanowaniem Dryer Feed Bypass i debouncem 12 s) — **wyłącznie** gdy drukarka jest w IDLE (zero dublowania w trakcie druku).
  3. **Korekta gęstości szpuli vs slicer + auto-kalibracja per materiał:** uwzględnia realną gęstość szpuli (np. PLA Matte `1,32` vs Generic PLA `1,24` = +6,45%) oraz osobną samokalibrację EMA (`α=0,28`, limit `0–6%`, odrzucanie outlierów `>12–15%`) dla `PLA`, `PLA MATTE`, `PETG`, `TPU` itd.
  4. **Osobny licznik zmian koloru AMS (`ams_change_waste_g`, domyślnie `0,10 g/zmiana`):** rozdziela procentowy mnożnik druku od mikro-odpadu na zmianę koloru (zliczany dokładnie do warstwy przerwania przy anulowaniu).
  5. **Indywidualna tara pustej szpuli z ważenia „Nowa pełna (1000 g)”:** 1-klik zapis dokładnej tary danej rolki (`1258 g − 1000 g = 258 g`) w oknie ważenia na PC i Androidzie (±1 g precyzji wagi kuchennej).
  6. **Opcjonalny podgląd kalibracji z archiwalnych szpul (`≥500 g`, resztka `1–80 g`, dryft `≤12%`):** bezpieczny podgląd na życzenie i zastosowanie wyłącznie na przyszłe wydruki (zero zmian wstecz w historii i wagach).
- **Nowoczesny Czysty Interfejs (PC + Android, Tryb Czysty vs Ekspert):** uproszczony nagłówek LIVE (1 pigułka statusu + 1 klikalna pigułka trybu MQTT + dyskretna linia techniczna), zwinięty pasek 0% w IDLE, 1-wierszowy AI Guard, maksymalnie 3 główne przyciski + rozwijane `⋯ Więcej akcji`, podział narzędzi AMS na czyste zakładki, inteligentna wyszukiwarka Ustawień z auto-rozwijaniem akordeonów i synchronizowany przełącznik **✨ Tryb Czysty / 🛠️ Tryb Ekspert** (100% funkcji zachowane).

---

## 5. Bezpieczeństwo, Kopie Zapasowe i Uruchomienie

- **Lokalna baza SQLite:** domyślnie `%LOCALAPPDATA%\SpoolPilotData\bambuspool.db` (100% chroniona podczas aktualizacji).
- **Weryfikowane kopie `.zip` (SHA-256):** automatyczne kopie lokalne, po wydruku, przed aktualizacją oraz opcjonalna synchronizacja chmurowa.

```powershell
# Uruchomienie serwera webowego na porcie 8090:
.\.venv\Scripts\python.exe run_server.py

# Uruchomienie natywnej aplikacji Windows:
.\.venv\Scripts\python.exe desktop_app.py

# Pełny pakiet testów automatycznych (zawsze w odizolowanym katalogu tymczasowym):
.\.venv\Scripts\python.exe -m pytest tests/ -v
```
