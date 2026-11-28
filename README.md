# 🟢 BambuSpool Ultimate v7.0 — Ekosystem 360° dla Drukarek Bambu Lab (Windows PC + Android Pro 4G/5G + AI + Bambu Studio)

[![Version](https://img.shields.io/badge/version-7.0.0-00ae42?style=for-the-badge)](docs/DOKUMENTACJA_PL.md)
[![Platform](https://img.shields.io/badge/platform-Windows%2011%20%7C%20Android%20APK%20%7C%20Web-0ea5e9?style=for-the-badge)](#architektura-systemu)
[![Printers](https://img.shields.io/badge/Bambu%20Lab-A1%20%E2%80%A2%20P1%20%E2%80%A2%20X1%20%E2%80%A2%20H2D-22c55e?style=for-the-badge)](#obs%C5%82ugiwane-drukarki-i-systemy-ams)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b?style=for-the-badge)](LICENSE)

> **EN Summary:** **BambuSpool Ultimate v7.0** is a full-stack local-first + hybrid cloud management suite for **all Bambu Lab 3D printers** (`A1 Mini`, `A1`, `P1P`, `P1S`, `P2S`, `X1`, `X1C`, `X1E`, `H2D`, `H2S` + `AMS Lite`, `AMS`, `AMS 2 Pro`, `AMS HT`). It combines real-time **LAN MQTT + Bambu Cloud telemetry**, automatic **spool gram deduction**, bidirectional **Bambu Studio 2.07–2.09 filament preset synchronization**, a **6-Engine 3D Model Meta-Search**, a **Mega-Scale Personalized Next-Print Recommendation Engine (200+ live models per page)** with **RPG Gamification 2.0**, **Computer-Vision + Gemini AI Spaghetti/Blob Guard**, **Cloud/CSV Backups**, a native **Windows 11 Desktop App (`BambuSpool.exe` + Always-on-Top Mini-HUD)**, and a **100% Standalone Android Pro APK** working both on home Wi-Fi and remotely over **4G/5G LTE** via DNS-over-HTTPS.

---

## ✨ Kluczowe Możliwości (`v7.0.0`)

| Moduł | Co potrafi BambuSpool Ultimate v7.0? |
| :--- | :--- |
| 🎯 **Silnik Rekomendacji 200+ & Kreator Wydruków (`NOWOŚĆ v7.0`)** | Analizuje historię Twoich wydruków, ulubione kategorie i stan szpul w AMS, proponując **180–280+ żywych, spersonalizowanych modeli na stronę** w **8 torach tematycznych** (z nieskończonym przyciskiem *„Doładuj kolejne ~180+ propozycji”*), odfiltrowując już wydrukowane projekty i podając powód rekomendacji po polsku + koszt w PLN + nagrodę `+XP` + **85 sprawdzonych Blueprintów**. |
| 🏆 **Grywalizacja RPG 2.0 (`NOWOŚĆ v7.0`)** | **10 poziomów rang** (od *Nowicjusza Pierwszej Warstwy* do *Boga Ekstruzji 360°*), licznik serii dni (`🔥 Streak`), **Cotygodniowy Boss Print (`+350 XP`)**, **4 Drzewka Umiejętności × 4 Tiery (16 węzłów)** oraz **12 Wyzwań Drukarskich** — każde z doborem modeli 1 kliknięciem. |
| 🔍 **6-Silnikowa Metawyszukiwarka 3D** | Przeszukuje równolegle **MakerWorld**, **Printables**, **Thangs 3D**, **MyMiniFactory**, **GitHub / NASA 3D** oraz **Smithsonian Open Access CC0** (z automatycznym tłumaczeniem zapytań **PL → EN**, paginacją setek wyników, dopasowaniem posiadanych szpul i wyceną kosztu druku). |
| 🧩 **Głęboka Integracja z Bambu Studio 2.07–2.09** | Automatycznie eksportuje Twoje szpule z aktualną wagą `[g]`, kolorem HEX i kosztem `zł/kg` wprost do profili użytkownika Bambu Studio (`GFUS*` z pełną zgodnością `base_id` `BambuStudio.dll`), przechwytuje pobrane pliki `.3mf`/`.stl`/`.step` z folderu `Pobrane` i układa wiele części na wspólnym stole. |
| 📡 **Hybryda LAN MQTT + Bambu Cloud + Auto-Zakończenie** | Telemetria na żywo z opóźnieniem `<1 s` przez lokalny MQTT TLS (`:8883`), kamera na żywo (`TLS :6000` dla A1/P1 oraz `RTSPS :322` dla X1/H2D), 5 niezależnych ścieżek detekcji końca wydruku, automatyczne odejmowanie gramów ze szpul AMS i przypomnienie o zdjęciu wydruku po ostygnięciu stołu PEI (`≤ 35°C`). |
| 📱 **Android Pro APK (Wi-Fi + 4G/5G LTE poza domem)** | Natywna aplikacja Android z wbudowanym klientem **DNS-over-HTTPS (Cloudflare + Google)** — działa z pracą w tle poza domem na danych komórkowych LTE/5G (podgląd postępu z Bambu Cloud, rekomendacje 150+ modeli, metawyszukiwarka, kalkulator PLN, tagi **NFC NTAG213/215** i skanowanie **QR**). |
| 🤖 **Strażnik AI Kamery („Spaghetti” i „Blob”)** | Dwuwarstwowy system wizyjny: lokalny potok **Computer Vision (NumPy + Sobel + analiza chaotycznych pętli i brył pod dyszą)** działający w 100% za darmo offline + opcjonalna weryfikacja **Google Gemini 2.0 Flash Vision** z automatycznym włączeniem LED i pauzą druku. |
| 💾 **Centrum Kopii Zapasowych & Eksport CSV (UTF-8 BOM)** | Automatyczne i ręczne paczki `.zip` z sumą kontrolną **SHA-256** (`PRAGMA integrity_check`), auto-wykrywanie folderów **Google Drive, OneDrive, Dropbox i MEGA**, bezpośredni upload przez **Dropbox API / WebDAV (Nextcloud)** oraz eksport arkuszy `.csv` otwierających się z polskimi znakami w Excelu. |
| 💰 **Kalkulator Wyceny PLN, Zlecenia & Zwrot Inwestycji (ROI)** | Rozlicza realny koszt filamentu (z naddatkiem na podpory/poop), prąd wg taryfy dziennej/nocnej (`zł/kWh`), amortyzację maszyny i robociznę w dwóch wariantach (*Po koleżeńsku* vs *Komercyjnie z marżą*) + generuje gotową kartę wyceny A4/PDF. |

---

## 🏗️ Architektura Systemu

```mermaid
flowchart TD
    subgraph Sprzet["🖨️ Ekosystem Sprzętowy Bambu Lab"]
        PR["Drukarki Bambu Lab (A1 / P1 / X1 / H2D)\nMQTT TLS :8883 • Kamera :6000 / RTSPS :322 • FTPS :990"]
        CLOUD["Bambu Lab Cloud API\n(Zadania, okładki 3MF, synchronizacja poza domem)"]
        PLUG["Smart Gniazdko Wi-Fi\n(Shelly / Tasmota / Tuya — Auto-Off po schłodzeniu dyszy)"]
    end

    subgraph Core["🧠 BambuSpool Ultimate v7.0 Backend (FastAPI + SQLite WAL)"]
        HUB["PrinterHub + Spool Auto-Deduction + Bed Cooldown"]
        REC["Silnik Rekomendacji 200+ & Grywalizacja RPG 2.0\n(Profil Gustu z 10 domen • 8 Torów • 85 Blueprintów)"]
        META["6-Silnikowa Metawyszukiwarka 3D (PL→EN)\nMakerWorld • Printables • Thangs • MMF • GitHub • Smithsonian"]
        STUDIO["Mostek Bambu Studio 2.07–2.09\nAuto-Sync profili filamentów GFUS* + Strażnik Pobranych"]
        AI["Strażnik AI Kamery (CV Sobel/Laplacian + Gemini Vision)"]
        BKP["Backup & Cloud Sync (ZIP SHA-256 • GDrive/OneDrive/Dropbox/WebDAV • CSV)"]
    end

    subgraph Clients["💻 Klienci Użytkownika (6 Języków: PL • EN • DE • ES • FR • CS)"]
        WIN["Aplikacja Natywna Windows 11 (BambuSpool.exe)\nEdge WebView2 + Pasek Zadań Win11 + Mini-HUD Always-on-Top"]
        APK["Aplikacja Mobilna Android Pro (.apk)\nTryb LAN Wi-Fi + Tryb 100% Standalone 4G/5G LTE (DoH) + NFC/QR"]
    end

    PR <--> HUB
    CLOUD <--> HUB
    HUB --> PLUG
    HUB --> AI
    REC <--> META
    Core <--> WIN
    Core <--> APK
    CLOUD <-->|"Bezpośrednio poza domem (4G/5G + DoH)"| APK
    STUDIO <-->|"Profile szpul .json/.info + .3mf"| BS["Bambu Studio Desktop"]
```

---

## 🖨️ Obsługiwane Drukarki i Systemy AMS

- **Seria A:** `A1 Mini` (180×180×180 mm), `A1` (256×256×256 mm) — obsługa `AMS Lite` + szpula zewnętrzna
- **Seria P:** `P1P`, `P1S`, `P2S` (256×256×256 mm) — kaskadowa obsługa do `4× AMS / AMS 2 Pro` (16 slotów)
- **Seria X:** `X1`, `X1 Carbon (X1C)`, `X1E` (komora grzana, kamera RTSPS) — do `4× AMS / AMS 2 Pro` + `AMS HT`
- **Seria H (Flagowce wielkoformatowe):** `H2D`, `H2D Pro`, `H2S` (do 350×320×325 mm, podwójna głowica, `4× AMS 2 Pro` + `8× AMS HT` — do **24 slotów filamentu**!)

---

## 🚀 Szybki Start (Uruchomienie z kodu źródłowego)

### Wymagania
- **Windows 10 / 11** (lub Linux/macOS dla samego serwera Web)
- **Python 3.11+**

### Instalacja i uruchomienie w 3 krokach (PowerShell)
```powershell
# 1. Utwórz wirtualne środowisko i zainstaluj zależności
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 2. Uruchom serwer w tle + otwórz panel w przeglądarce:
.\Otworz-BambuSpool.cmd

# LUB uruchom natywne okno aplikacji Windows 11 z ikoną w zasobniku i Mini-HUD:
.\.venv\Scripts\python.exe desktop_app.py
```
Panel WWW jest dostępny lokalnie pod adresem `http://localhost:8090` (oraz w domowej sieci Wi-Fi pod `http://<TWOJE_IP_LAN>:8090`).

---

## 📦 Samodzielna Kompilacja Pakietów Dystrybucyjnych (`APK` + `EXE` + `Setup.exe`)

1. **Aplikacja Android (`dist\BambuSpool-Android.apk`):**
   ```powershell
   # Domyślnie buduje czystą paczkę APK BEZ prywatnych tokenów (bezpieczną do udostępnienia / GitHub Releases):
   .\build_apk.ps1
   ```
   *(Jeśli chcesz wbudować swoje lokalne tokeny bezpośrednio do prywatnej instancji APK, użyj flagi `.\build_apk.ps1 -EmbedPersonalCreds`).*
2. **Wersja przenośna Windows (`dist\BambuSpool\BambuSpool.exe`):**
   ```powershell
   .\.venv\Scripts\pyinstaller.exe --noconfirm .\build\BambuSpool.spec
   ```
3. **Instalator Windows Inno Setup (`dist\BambuSpool-Setup.exe`):**
   ```powershell
   iscc .\installer.iss
   ```

---

## 🔒 Bezpieczeństwo Danych i Publikacja na GitHubie

Projekt posiada skonfigurowaną zaporę `.gitignore` oraz automatyczną kontrolę bezpieczeństwa w GitHub Actions (`.github/workflows/ci.yml`):
- Twoja lokalna baza danych `data/bambuspool.db`, tokeny konta Bambu Cloud, kody dostępu LAN drukarek (`access_code`), zdjęcia z kamery, klucze podpisu Android (`.keystore`) oraz binaria instalatorów **nigdy nie trafiają do repozytorium Git**.
- Aby opublikować projekt na swoim koncie GitHub w 60 sekund, uruchom interaktywnego kreatora:
  ```powershell
  .\Publikuj-Na-GitHub.ps1
  ```

---

## 📚 Pełna Dokumentacja Projektu

- 📖 **[Pełna Dokumentacja Techniczna i Przewodnik Użytkownika (PL)](docs/DOKUMENTACJA_PL.md)** — szczegółowy opis architektury, silnika rekomendacji 200+, grywalizacji RPG 2.0, matematyki Strażnika AI Spaghetti, synchronizacji Bambu Studio i API.
- 🐙 **[Instrukcja Publikacji na GitHub i Wydań Releases (PL)](docs/INSTRUKCJA_GITHUB.md)** — krok po kroku jak opublikować i aktualizować repozytorium oraz wydania `.exe` / `.apk`.
