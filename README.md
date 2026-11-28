# 🟢 BambuSpool Ultimate v7.1 MAX — Mózg Warsztatu, Magazynu Szpul, Finansów, AI Guard i Pomysłów 3D dla Bambu Lab

[![Version](https://img.shields.io/badge/version-7.1.0-00ae42?style=for-the-badge)](docs/DOKUMENTACJA_PL.md)
[![Platform](https://img.shields.io/badge/platform-Windows%2011%20%7C%20Android%20Pilot%20%7C%20Web-0ea5e9?style=for-the-badge)](#3-automatyczne-tryby-pilota-android-wi-fi--tailscale--4g-lte)
[![Printers](https://img.shields.io/badge/Bambu%20Lab-A1%20Mini%20%E2%80%A2%20A1%20%E2%80%A2%20P1S%20%E2%80%A2%20X1C%20%E2%80%A2%20H2D-22c55e?style=for-the-badge)](#obs%C5%82ugiwane-drukarki-i-systemy-ams)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b?style=for-the-badge)](LICENSE)

<p align="center">
  <img src="docs/screenshots/01_pc_dashboard.png" alt="BambuSpool v7.0 — Centrum Dowodzenia PC (Pasek NA ŻYWO, AMS & AI Spaghetti Guard)" width="100%" />
</p>
<p align="center">
  <img src="docs/screenshots/02_pc_recommendations.png" alt="Silnik Rekomendacji 250+ Modeli 3D, Boss Tygodnia i Grywalizacja RPG 2.0" width="49%" />
  <img src="docs/screenshots/03_pc_spools_qr.png" alt="Magazyn Szpul Filamentu, Suszenie, Ważenie i Kody QR / NFC" width="49%" />
</p>
<p align="center">
  <img src="docs/screenshots/04_android_pilot_showcase.png" alt="BambuSpool Android Pilot — Pasek Statusu + 1-Tap Bambu Handy, Rekomendacje 200+ i Szpule NFC" width="100%" />
</p>

*(Wszystkie powyższe zrzuty ekranu pochodzą z czystej, fikcyjnej bazy demonstracyjnej — zero danych prywatnych).*

---

## 🌍 International Community — English Overview

**BambuSpool Ultimate v7.1 MAX** is an open-source **Workshop Brain, Multi-Brand Spool Inventory (with 30-Day Burn-Rate & Smart Reorder), AI Spaghetti Guard, Print Cost/ROI Suite, and Mega-Search 3.0 + RPG MAX Idea Engine** built specifically to complement official **Bambu Handy** and **Bambu Studio 2.07–2.09** across **all Bambu Lab 3D printers** (`A1 Mini`, `A1`, `P1P`, `P1S`, `P2S`, `X1`, `X1C`, `X1E`, `H2D`, `H2S` + `AMS Lite`, `AMS`, `AMS 2 Pro`, `AMS HT`).

### Why BambuSpool instead of duplicating Bambu Handy?
We follow a strict, zero-bloat philosophy — **"Bambu Handy = Machine Remote & Live Video, BambuSpool = Workshop Brain"**:
- **Free Local AI Spaghetti Guard for `A1 Mini`, `A1`, and `P1S`:** Official Bambu Handy has **no** AI spaghetti detection on A1/P1 series printers. BambuSpool analyzes single LAN frames in the background on your PC (`Pillow` directional Sobel edge/orientation chaos + optional Gemini Vision judge + suspicious frame log + optional Auto-Pause safety fuse) with zero cloud subscription fees.
- **True Remaining Grams Sync for `AMS Lite` → Official Bambu Studio 2.09 Filament Manager & Bambu Handy (PC + Autonomous Android):** Unlike enclosed AMS units with odometer wheels, `AMS Lite` cannot write remaining filament weight back to RFID tags — leaving spools frozen at `1000 g / 1000 g` in Bambu Studio's Filament Manager! BambuSpool solves this automatically on both PC and standalone Android (`PUT` / `POST /v1/design-user-service/my/filament/v2` with zero duplicates + local `02.09.*` User Presets) after every print, kitchen-scale weigh-in, or edit, plus **30-day Burn-Rate velocity (`g/day`, runout date & Smart Shopping List)**.
- **Automatic Spool Gram Deduction & NFC/QR Spoolman:** Tracks exact remaining grams across both Bambu RFID and 3rd-party spools, kitchen-scale net weighing (`gross − tare` with built-in spool tare catalog), drying alerts, and bidirectional **Bambu Studio filament preset sync** (`GFUS*` with live `[g]` weight & PLN/EUR cost).
- **Sleek Read-Only Live Status Bar + 1-Tap Bambu Handy:** Shows active print `%`, layer, `ETA`, PEI bed cooldown (`≤35°C`), and **exact grams deducted from the active spool** — while Android provides a **1-tap `↗ Open in Bambu Handy` button** whenever you want live video or manual axis/speed controls.
- **Mega-Search 3.0 & 260+ Blueprints + Optional RPG MAX:** Searches MakerWorld, Printables, Thangs, MyMiniFactory, GitHub/NASA 3D & Smithsonian CC0 simultaneously (including Global All-Time TOP on empty query, 48 categories in 8 departments, 24 PRO filters, Finish-By clock, AMS Palette Match, `<15g` Plate Filler, and 28 Smart Sort modes), plus optional **RPG MAX** (50 Ranks in 10 Leagues, 16 Skill Trees × 6 Tiers = 96 Nodes, 60 Challenges, 16 Weekly Bosses — with a 1-click toggle to disable gamification completely).
- **3 Seamless Android Modes:** Works automatically over **Home Wi-Fi LAN**, **Optional Tailscale VPN** (`http://100.x.y.z:8090`), or **100% Standalone 4G/5G LTE** (via built-in Cloudflare/Google DNS-over-HTTPS).
- 🌐 **6 Built-in UI Languages:** Switch instantly between `PL`, `EN`, `DE`, `ES`, `FR`, and `CS` in the top bar.
- 📖 **Full Technical Documentation (Polish):** See **[docs/DOKUMENTACJA_PL.md](docs/DOKUMENTACJA_PL.md)** and **[docs/INSTRUKCJA_GITHUB.md](docs/INSTRUKCJA_GITHUB.md)**.

---

## 🎯 Bambu Handy vs BambuSpool — Ostry Podział Ról

Zamiast dublować ciężki strumień wideo i ręczne przyciski osi XYZ, **BambuSpool v7.0** robi perfekcyjnie wszystko to, czego nie ma w oficjalnej aplikacji:

| Obszar | 📱 Oficjalne Bambu Handy | 🟢 BambuSpool Ultimate v7.0 (PC + Android Pilot) |
| :--- | :--- | :--- |
| **Rola główna** | Pilot do maszyny i podgląd wideo na żywo | **Mózg warsztatu, magazynu szpul, finansów, AI i pomysłów 3D** |
| **Sterowanie głowicą / Kamera Live** | ✅ Pełny live-stream wideo, pauza, prędkość, ruch XYZ | ↗ **Wąski pasek statusu NA ŻYWO (tylko do odczytu)** + na Androidzie przycisk **1-tap `↗ Steruj / Kamera w Bambu Handy`** |
| **Wykrywanie Spaghetti AI na `A1 Mini` / `A1` / `P1S`** | ❌ **Brak** (dostępne wyłącznie w drogiej serii X1 / H2D) | ✅ **100% Darmowy AI Spaghetti Guard w tle na PC** (analiza klatek LAN CV Sobel + dziennik podejrzanych klatek + opcjonalny bezpiecznik Auto-Pauzy!) |
| **Śledzenie zużycia gramów na `AMS Lite` w Filament Managerze** | ❌ Zamrożone `1000 g / 1000 g` (AMS Lite nie zapisuje zużycia na tagach RFID!) | ✅ **Prawdziwa synchronizacja `netWeight` do Chmury Filament Managera Bambu Studio 2.09 i Bambu Handy** (automatyczny `PUT`/`POST` po każdym druku i ważeniu — zero duplikatów!) |
| **Magazyn szpul (zamienniki bez RFID)** | ❌ Tylko oryginalne tagi RFID Bambu | ✅ **Pełny Spoolman:** dowolne marki, katalog tary pustych rolek, ważenie kuchenne `brutto − tara`, alerty suszenia, tagi **NFC** i etykiety **QR** |
| **Podgląd zejścia filamentu w trakcie druku** | ❌ Brak informacji ile gramów zostanie na rolce | ✅ **Dokładny chip na pasku NA ŻYWO:** ile gramów i z której szpuli zejdzie oraz ile gramów zostanie po wydruku + alert ostygnięcia stołu PEI (`≤35°C`) |
| **Integracja z Bambu Studio 2.09 (PC)** | ❌ Jednostronna wysyłka z chmury | ✅ **Dwukierunkowy mostek 2.09:** chmurowy sync Filament Managera (`my/filament/v2`) + lokalne User Presets (`sync_info = create`) z ceną PLN/kg, wspólny stół `.3mf`/`.stl` i Kolejka Zleceń |
| **Wyszukiwanie i pomysły do druku** | 🔸 Tylko MakerWorld | ✅ **6 baz równolegle** (MakerWorld, Printables, Thangs, MMF, GitHub/NASA, Smithsonian) + **250+ spersonalizowanych rekomendacji** + **RPG 2.0** |
| **Finanse, Wycena PDF i ROI drukarki** | ❌ Brak | ✅ Kalkulator **„Po koleżeńsku vs Klient”** (filament + odpad AMS + prąd G11/G12 + amortyzacja), rejestr zleceń, pasek spłaty drukarki (**ROI**) i oferty A4/PDF |
| **Kopie zapasowe i własność danych** | ☁️ Tylko chmura producenta | ✅ **100% lokalna baza SQLite** + automatyczne kopie `.zip` (**SHA-256**) do **Google Drive / OneDrive / Dropbox / WebDAV** oraz arkusze **Excel CSV (UTF-8 BOM)** |

---

## 📱 3 Automatyczne Tryby Pilota Android (`Wi-Fi LAN` / `Tailscale` / `4G/5G LTE`)

Podczas gdy aplikacja **PC Windows** pełni rolę stacjonarnego **Centrum Dowodzenia** (mostek Bambu Studio, 6-silnikowa metawyszukiwarka, finanse PDF/ROI, AI Spaghetti Guard w tle, kopie chmurowe), lekka aplikacja **Android Pilot (`BambuSpool-Android.apk`)** przełącza się całkowicie automatycznie pomiędzy 3 trybami:

1. 🏠 **Tryb 1: Domowe Wi-Fi LAN (Pełna synchronizacja `<1 s` z PC)**
   - Telefon łączy się bezpośrednio z domowym serwerem PC (`http://192.168.x.x:8090`).
   - Natychmiastowa synchronizacja szpul, skanowanie naklejek **NFC / QR** przy półce z filamentami, ważenie szpul na wadze kuchennej, podgląd klatek **AI Spaghetti Guard** i wysyłanie modeli z rekomendacji 1 kliknięciem prosto do **Kolejki Bambu Studio** na PC.
2. 🛡️ **Tryb 2: Opcjonalny Tailscale VPN (Pełna moc PC z dowolnego miejsca na świecie)**
   - Wystarczy wpisać w ustawieniach Androida opcjonalny adres swojego komputera z darmowej sieci **Tailscale** (np. `http://100.x.y.z:8090`).
   - Natywny stos sieciowy aplikacji rozpoznaje podsieć CGNAT Tailscale (`100.64.0.0/10` oraz `*.ts.net`) i kieruje ruch przez interfejs VPN `tun0` nawet na danych komórkowych 4G/5G — bez otwierania żadnych portów na domowym routerze!
3. 🌍 **Tryb 3: Samodzielny 4G/5G LTE (100% bez włączonego PC)**
   - Gdy komputer PC jest wyłączony, aplikacja działa w pełni samodzielnie przez **Bambu Cloud + TLS MQTT (`:8883`)** z wbudowanym resolverem **DNS-over-HTTPS (`1.1.1.1` / `8.8.8.8`)** eliminującym błędy DNS operatorów komórkowych.
   - Masz dostęp do paska statusu NA ŻYWO na ekranie blokady, 1-tap przejścia do Bambu Handy, kalkulatora wyceny, **200+ spersonalizowanych rekomendacji LTE** oraz kolejki zmian offline (`pending_ops`), które zsynchronizują się z PC automatycznie po powrocie do domu.

---

## 🏗️ Architektura Systemu

```mermaid
flowchart TD
    subgraph Sprzet["🖨️ Ekosystem Sprzętowy Bambu Lab"]
        PR["Drukarki Bambu Lab (A1 Mini / A1 / P1 / X1 / H2D)\nTelemetria MQTT TLS :8883 • Pojedyncze klatki LAN :6000 / RTSPS :322"]
        HANDY["Oficjalne Bambu Handy\n(Pilot maszyny & Live Video — uruchamiane 1-tap z Androida)"]
        CLOUD["Bambu Lab Cloud API\n(Historia zadań, okładki 3MF, telemetria poza domem)"]
    end

    subgraph Core["🧠 BambuSpool Ultimate v7.0 — Centrum Dowodzenia PC (FastAPI + SQLite WAL)"]
        HUB["Pasek Statusu NA ŻYWO + Auto-Odejmowanie Gramów ze Szpul + Alert Stołu PEI ≤35°C"]
        AI["🛡️ AI Spaghetti Guard (Darmowa ochrona dla A1/A1 Mini/P1S)\nCV Sobel/Chaos + Gemini Vision + Dziennik Klatek + Opcjonalna Auto-Pauza"]
        REC["Silnik Rekomendacji 250+ & Grywalizacja RPG 2.0 + 6-Silnikowa Metawyszukiwarka"]
        STUDIO["Mostek Bambu Studio 2.07–2.09\nAuto-Sync szpul GFUS* + Wspólny Stół + Kolejka Zleceń"]
        FIN["Finanse, Kalkulator PLN/EUR, Oferty A4/PDF, ROI & Kopie Zapasowe (ZIP SHA-256 / CSV)"]
    end

    subgraph Mobile["📱 Lekki Pilot Warsztatowy Android (.apk)"]
        APK["Pasek Statusu + 1-Tap Bambu Handy • Szpule NFC/QR/Waga/Suszenie\n200+ Rekomendacji & RPG -> Wyślij do Kolejki na PC"]
    end

    PR -->|"Tylko odczyt telemetrii + klatki AI"| HUB
    HUB --> AI
    CLOUD <--> HUB
    Core <-->|"Tryb 1: Wi-Fi LAN / Tryb 2: Tailscale 100.x.y.z"| APK
    CLOUD <-->|"Tryb 3: Samodzielny 4G/5G LTE (DoH)"| APK
    APK -.->|"1-Tap Intent"| HANDY
    STUDIO <-->|"Profile szpul .json/.info + .3mf"| BS["Bambu Studio Desktop"]
```

---

## 🖨️ Obsługiwane Drukarki i Systemy AMS

- **Seria A:** `A1 Mini` (180×180×180 mm), `A1` (256×256×256 mm) — pełna obsługa `AMS Lite` + szpula zewnętrzna + **darmowy AI Spaghetti Guard na PC!**
- **Seria P:** `P1P`, `P1S`, `P2S` (256×256×256 mm) — kaskadowa obsługa do `4× AMS / AMS 2 Pro` (16 slotów) + **darmowy AI Spaghetti Guard na PC!**
- **Seria X:** `X1`, `X1 Carbon (X1C)`, `X1E` (komora grzana, klatki RTSPS) — do `4× AMS / AMS 2 Pro` + `AMS HT`
- **Seria H (Flagowce wielkoformatowe):** `H2D`, `H2D Pro`, `H2S` (do 350×320×325 mm, podwójna głowica, `4× AMS 2 Pro` + `8× AMS HT` — do **24 slotów filamentu**)

---

## 🚀 Szybki Start dla Nowego Użytkownika („Czysty Start”)

Po pierwszym uruchomieniu na pustej bazie danych aplikacja automatycznie wyświetla **Przewodnik Pierwszego Startu w 3 Krokach** (oraz ładuje wbudowany katalog 48 kolorów i 12 wag pustych szpul najpopularniejszych producentów):

```powershell
# 1. Utwórz wirtualne środowisko Python 3.11+ i zainstaluj zależności
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 2. Uruchom serwer w tle + otwórz panel w przeglądarce:
.\Otworz-BambuSpool.cmd

# LUB uruchom natywną aplikację okienkową Windows 11 z ikoną w zasobniku i pływającym Mini-HUD:
.\.venv\Scripts\python.exe desktop_app.py
```

Panel WWW działa lokalnie pod adresem `http://localhost:8090` (oraz w sieci domowej pod `http://<TWOJE_IP_LAN>:8090`).

---

## 📦 Samodzielna Kompilacja Pakietów (`APK` + `EXE` + `Setup.exe`)

1. **Czysta paczka Android Pilot (`dist\BambuSpool-Android.apk`):**
   ```powershell
   # Domyślnie buduje w 100% czystą paczkę z odizolowanej pustej bazy (0 prywatnych tokenów i kodów LAN):
   .\build_apk.ps1
   ```
   *(Do wygenerowania prywatnej instancji APK z własnymi tokenami służy opcjonalna flaga `.\build_apk.ps1 -EmbedPersonalCreds`).*
2. **Aplikacja przenośna Windows (`dist\BambuSpool\BambuSpool.exe`):**
   ```powershell
   .\.venv\Scripts\pyinstaller.exe --noconfirm .\build\BambuSpool.spec
   ```
3. **Instalator Windows Inno Setup (`dist\BambuSpool-Setup.exe`):**
   ```powershell
   iscc .\installer.iss
   ```

---

## 🔒 Bezpieczeństwo Danych i Publikacja na GitHubie

- Lokalna baza danych `data/bambuspool.db`, tokeny Bambu Cloud, kody dostępu LAN (`access_code`), zdjęcia z kamery oraz klucze podpisu `.keystore` są wykluczone w `.gitignore` i chronione testem CI (`.github/workflows/ci.yml`).
- Skrypt `.\Publikuj-Na-GitHub.ps1` przed publikacją wydania **GitHub Release** automatycznie otwiera archiwum `dist\BambuSpool-Android.apk` i weryfikuje, że wewnętrzny `seed_bundle.json` nie zawiera żadnego tokenu Cloud ani `access_code`.

---

## 📚 Pełna Dokumentacja Projektu

- 📖 **[Pełna Dokumentacja Techniczna i Przewodnik Użytkownika (PL)](docs/DOKUMENTACJA_PL.md)** — szczegółowy opis podziału ról, algorytmu AI Spaghetti Guard (Sobel + Gemini Vision), silnika rekomendacji 250+, grywalizacji RPG 2.0, synchronizacji Bambu Studio 2.09 oraz API.
- 🐙 **[Instrukcja Publikacji na GitHub i Wydań Releases (PL)](docs/INSTRUKCJA_GITHUB.md)** — instrukcja publikacji repozytorium i wydań `.exe` / `.apk` krok po kroku.
