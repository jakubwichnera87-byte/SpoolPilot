# 📖 SpoolPilot v8.4.1 — Dokumentacja Techniczna (PL)

**SpoolPilot** to działające w 100% lokalnie (**local-first**) centrum zarządzania drukarkami 3D, magazynem filamentów, kosztami i G-code dla **Windows 10/11**, **Web**, **Androida** oraz **Elgato Stream Deck**.

---

## 1. Architektura Systemu

| Warstwa | Pliki główne | Rola |
| :--- | :--- | :--- |
| **Backend API** | `backend/main.py`, `backend/db.py` | FastAPI + SQLite (WAL) w `%LOCALAPPDATA%\SpoolPilotData` (wersja zainstalowana) lub `SPOOLPILOT_DATA_DIR`. |
| **Sterowniki Drukarek (4)** | `backend/drivers/` (`bambu`, `moonraker`, `prusalink`, `octoprint`) + `backend/printer_hub.py` | 45 wbudowanych profili drukarek, telemetria LAN/Cloud, tryb Cloud-Safe, automatyczne odliczanie gramów z G-code. |
| **G-code Studio** | `backend/gcode_studio/` (`engine.py`, `wizard_engine.py`, `nozzle_profiles.py`, `official_bambu_specs.py`, `melodies.py`, `calibration_towers.py`, `gcode_inspector.py`, `layer_events.py`, `melody_composer.py`, `gcode_reference.py`) | 97 presetów, 124 profile dysz (0.2–0.8 mm), 27 profili filamentów, 12 melodii M1006, Kreator Start/End + Diff, Pakiet Wież Kalibracyjnych, Layer X-Ray, Multi-Layer Events, Kompozytor RTTTL i Ściągawka Bambu offline. |
| **AI Spaghetti Guard & Skaner** | `backend/ai_guard.py`, `backend/label_scanner.py` | Lokalny detektor krawędzi `cv_v2` + Google Gemini Vision (opcjonalny klucz API) + Auto-Pauza. |
| **Slicer Bridge & Cloud** | `backend/bambu_studio.py`, `backend/bambu_cloud.py` | Eksport profili do Bambu Studio, OrcaSlicer, PrusaSlicer i Creality Print + synchronizacja Bambu Cloud Filament Manager v2. |
| **Smart Plugi** | `backend/smart_plug.py` | Obsługa Shelly, Tasmota, TP-Link Tapo/Kasa, Tuya Local, Home Assistant i Webhooków (w tym nocne auto-wyłączanie po schłodzeniu dyszy). |
| **Aplikacja Desktop Windows** | `desktop_app.py`, `frontend/` | Natywne okno WebView + ikona zasobnika z dynamicznym statusem + okienko Mini-HUD + motywy Dark/OLED/Light. |
| **Aplikacja Android** | `android/` (`MainActivity.java`, `PrintProgressService.java`, `assets/www/`) | 120 Hz WebView offline-first, 4 widżety ekranu głównego, usługa tła z Ciszą Nocną, parowanie 1 skanem QR, NFC/QR. |
| **Elgato Stream Deck** | `integrations/streamdeck/` | Oficjalna wtyczka SDK v2 (6 akcji: `progress`, `temps`, `spool`, `led`, `pause`, `aiguard`, obsługa Stream Deck+ Encoders & Touch Strip). |

---

## 2. Bezpieczeństwo i Izolacja Danych

- **Lokalna baza SQLite:** domyślnie `%LOCALAPPDATA%\SpoolPilotData\bambuspool.db` (nieusuwana podczas aktualizacji).
- **Weryfikowane kopie `.zip` (SHA-256):** automatyczne kopie lokalne, po wydruku, przed aktualizacją oraz opcjonalna synchronizacja do folderów chmury / Dropbox / WebDAV.
- **Autoryzacja parowania QR:** wrażliwe ustawienia (klucze API, webhooki, dane Smart Plugów, autostart Windows) wymagają dostępu lokalnego lub sparowanego tokena mobilnego.
- **Kanały aktualizacji:** `Stable` (zalecany) oraz `Alpha` (`auto-alpha`), przełączane w **Ustawienia → Aktualizacje**.

---

## 3. Uruchomienie i Testy

```powershell
# Uruchomienie serwera webowego na porcie 8090:
.\.venv\Scripts\python.exe run_server.py

# Uruchomienie natywnej aplikacji Windows:
.\.venv\Scripts\python.exe desktop_app.py

# Pełny pakiet testów automatycznych (zawsze w odizolowanym katalogu tymczasowym):
.\.venv\Scripts\python.exe -m pytest tests/ -v
```
