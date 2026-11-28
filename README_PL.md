# 🟢 SpoolPilot v8.0 (dawniej BambuSpool) — Uniwersalne Centrum Dowodzenia Drukiem 3D i Magazynem Szpul

> 🌐 **Języki:** 🇬🇧 **[English README (Default)](README.md)** | 🇵🇱 **Polski Przewodnik** | 📖 **[Pełna Dokumentacja Techniczna (docs/DOKUMENTACJA_PL.md)](docs/DOKUMENTACJA_PL.md)**

**SpoolPilot v8.0** to otwartoźródłowe centrum dowodzenia warsztatem druku 3D dla systemu **Windows 11**, przeglądarki **Web** oraz aplikacji mobilnej **Android (`SpoolPilot-v8.0.0.apk`)**. Wydanie **v8.0** rozszerza wszystkie funkcje z `BambuSpool v7.1 MAX` na **cały ekosystem drukarek 3D** przy zachowaniu **100% kompatybilności wstecznej** z istniejącą bazą `data/bambuspool.db`:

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
