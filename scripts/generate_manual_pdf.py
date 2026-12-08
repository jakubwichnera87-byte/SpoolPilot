#!/usr/bin/env python3
"""Generate the exhaustive Polish PC & Windows PDF Manual for SpoolPilot.

Output: docs/SpoolPilot_Instrukcja_PC_Windows.pdf
Uses Playwright + headless Chromium (/usr/bin/google-chrome) for razor-sharp
UTF-8 Polish typography, CSS Grid tables, inline SVG technical diagrams, and
native A4 pagination with running headers/footers.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_PDF = ROOT / "docs" / "SpoolPilot_Instrukcja_PC_Windows.pdf"
VERSION = "8.4.7"


def build_manual_html() -> str:
    return rf"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8" />
<title>SpoolPilot v{VERSION} — Pełna Instrukcja Obsługi PC &amp; Windows</title>
<style>
  @page {{
    size: A4;
    margin: 15mm 13mm 15mm 13mm;
  }}
  * {{
    box-sizing: border-box;
  }}
  body {{
    font-family: "DejaVu Sans", "Liberation Sans", "Noto Sans", Arial, sans-serif;
    color: #0f172a;
    background: #ffffff;
    font-size: 9.1pt;
    line-height: 1.44;
    margin: 0;
    padding: 0;
  }}

  /* Cover Page */
  .cover {{
    min-height: 262mm;
    background: linear-gradient(150deg, #07121c 0%, #0f1f2e 55%, #072619 100%);
    color: #f8fafc;
    padding: 18mm 14mm 14mm 14mm;
    border-radius: 12px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    page-break-after: always;
    position: relative;
    overflow: hidden;
  }}
  .cover code {{
    background: rgba(74, 222, 128, 0.14);
    color: #86efac;
    border: 1px solid rgba(74, 222, 128, 0.35);
    font-size: 8pt;
  }}
  .cover-badge {{
    display: inline-block;
    padding: 6px 14px;
    border-radius: 999px;
    background: rgba(0, 174, 66, 0.22);
    border: 1px solid rgba(0, 174, 66, 0.6);
    color: #4ade80;
    font-weight: 700;
    font-size: 9pt;
    letter-spacing: 0.5px;
    margin-bottom: 12px;
  }}
  .cover h1 {{
    font-size: 30pt;
    line-height: 1.12;
    margin: 0 0 10px 0;
    color: #ffffff;
    letter-spacing: -0.6px;
  }}
  .cover h1 span {{
    color: #00d25b;
  }}
  .cover-sub {{
    font-size: 11.4pt;
    color: #cbd5e1;
    line-height: 1.48;
    margin-bottom: 16px;
  }}
  .cover-stats {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 9px;
    margin: 14px 0 18px 0;
  }}
  .cover-stat {{
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 10px;
    padding: 10px 9px;
  }}
  .cover-stat strong {{
    display: block;
    font-size: 15pt;
    color: #4ade80;
    line-height: 1.15;
  }}
  .cover-stat span {{
    font-size: 7.8pt;
    color: #cbd5e1;
  }}
  .cover-highlights {{
    background: rgba(0, 0, 0, 0.28);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-left: 4px solid #00d25b;
    border-radius: 10px;
    padding: 13px 15px;
  }}
  .cover-highlights h3 {{
    margin: 0 0 8px 0;
    font-size: 10.2pt;
    color: #86efac;
  }}
  .cover-highlights ul {{
    margin: 0;
    padding-left: 16px;
    color: #e2e8f0;
    font-size: 8.6pt;
  }}
  .cover-highlights li {{
    margin-bottom: 5px;
  }}
  .cover-footer {{
    border-top: 1px solid rgba(255, 255, 255, 0.16);
    padding-top: 10px;
    display: flex;
    justify-content: space-between;
    font-size: 8pt;
    color: #94a3b8;
  }}

  /* Typography & Structure */
  .chapter {{
    page-break-before: always;
  }}
  .chapter.first-flow {{
    page-break-before: auto;
  }}
  .ch-kicker {{
    font-size: 7.8pt;
    text-transform: uppercase;
    letter-spacing: 1.1px;
    font-weight: 700;
    color: #008a35;
    margin-bottom: 2px;
  }}
  h2 {{
    font-size: 15pt;
    color: #0f172a;
    margin: 0 0 8px 0;
    padding-bottom: 5px;
    border-bottom: 2.5px solid #00ae42;
    break-after: avoid;
  }}
  h3 {{
    font-size: 10.8pt;
    color: #0f172a;
    margin: 11px 0 5px 0;
    break-after: avoid;
  }}
  h4 {{
    font-size: 9.5pt;
    color: #1e293b;
    margin: 8px 0 4px 0;
    break-after: avoid;
  }}
  p {{
    margin: 0 0 6px 0;
    text-align: left;
  }}
  ul, ol {{
    margin: 3px 0 7px 0;
    padding-left: 17px;
  }}
  li {{
    margin-bottom: 2.8px;
  }}
  code {{
    font-family: "DejaVu Sans Mono", "Liberation Mono", monospace;
    font-size: 8pt;
    background: #f1f5f9;
    color: #0f172a;
    padding: 1px 4px;
    border-radius: 4px;
    border: 1px solid #e2e8f0;
  }}

  /* Callouts, Cards & Tables */
  .callout {{
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-left: 4px solid #00ae42;
    border-radius: 7px;
    padding: 8px 11px;
    margin: 8px 0;
    break-inside: avoid;
  }}
  .callout.warn {{
    background: #fffbeb;
    border-color: #fde68a;
    border-left-color: #f59e0b;
  }}
  .callout.orange {{
    background: #fff7ed;
    border-color: #fed7aa;
    border-left-color: #f97316;
  }}
  .callout.blue {{
    background: #f0f9ff;
    border-color: #bae6fd;
    border-left-color: #0284c7;
  }}
  .callout-title {{
    font-weight: 700;
    font-size: 9.1pt;
    margin-bottom: 3px;
    color: #0f172a;
  }}
  .formula {{
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 8.2pt;
    background: #0f172a;
    color: #e2e8f0;
    padding: 7px 10px;
    border-radius: 7px;
    margin: 6px 0 8px 0;
    line-height: 1.48;
    break-inside: avoid;
  }}
  .formula span.hl {{
    color: #4ade80;
    font-weight: 700;
  }}

  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 7px 0 10px 0;
    font-size: 8.2pt;
    break-inside: avoid;
  }}
  th {{
    background: #0f172a;
    color: #ffffff;
    text-align: left;
    padding: 5.5px 7px;
    font-weight: 700;
  }}
  td {{
    border: 1px solid #cbd5e1;
    padding: 5px 7px;
    vertical-align: top;
  }}
  tr:nth-child(even) td {{
    background: #f8fafc;
  }}

  .two-col {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
    margin: 7px 0;
  }}
  .mini-card {{
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 8px 10px;
    background: #ffffff;
    break-inside: avoid;
  }}
  .mini-card strong {{
    display: block;
    font-size: 9pt;
    margin-bottom: 3px;
    color: #0f172a;
  }}

  .toc-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 5.5px;
    margin-top: 8px;
  }}
  .toc-item {{
    border: 1px solid #e2e8f0;
    border-left: 3.5px solid #00ae42;
    border-radius: 6px;
    padding: 5px 8px;
    background: #f8fafc;
    break-inside: avoid;
  }}
  .toc-item .t-num {{
    font-size: 7.2pt;
    font-weight: 700;
    color: #008a35;
    text-transform: uppercase;
  }}
  .toc-item .t-title {{
    font-weight: 700;
    font-size: 8.5pt;
    color: #0f172a;
    margin: 1px 0;
    line-height: 1.25;
  }}
  .toc-item .t-desc {{
    font-size: 7.2pt;
    color: #475569;
    line-height: 1.28;
  }}

  .diagram-box {{
    border: 1px solid #cbd5e1;
    border-radius: 9px;
    padding: 8px;
    background: #f8fafc;
    margin: 7px 0;
    text-align: center;
    break-inside: avoid;
  }}
  .diagram-cap {{
    font-size: 7.7pt;
    color: #475569;
    margin-top: 4px;
    font-style: italic;
  }}
  .pill {{
    display: inline-block;
    padding: 1.5px 6px;
    border-radius: 999px;
    font-size: 7.6pt;
    font-weight: 700;
    background: #dcfce7;
    color: #166534;
    border: 1px solid #86efac;
  }}
  .pill.orange {{
    background: #ffedd5;
    color: #9a3412;
    border-color: #fdba74;
  }}
  .pill.blue {{
    background: #e0f2fe;
    color: #075985;
    border-color: #7dd3fc;
  }}
</style>
</head>
<body>

<!-- ==================== OKŁADKA ==================== -->
<section class="cover">
  <div>
    <div class="cover-badge">DOKUMENTACJA TECHNICZNA I INSTRUKCJA OBSŁUGI • WERSJA v{VERSION}</div>
    <h1>Spool<span>Pilot</span><br/>PC &amp; Windows</h1>
    <div class="cover-sub">
      Kompletny podręcznik każdej mechaniki, algorytmu, protokołu LAN MQTT/FTPS oraz funkcji
      aplikacji SpoolPilot dla systemu Windows / PC — od inteligentnego 0 g AMS Auto-Refill
      dowolnym kolorem i podawania z zewnętrznej suszarki na wlot AMS, przez G-code Studio,
      samokalibrację EMA i AI Spaghetti Guard, aż po synchronizację ze slicerami i Androidem.
    </div>

    <div class="cover-stats">
      <div class="cover-stat"><strong>196</strong><span>Endpointów HTTP &amp; WebSocket API</span></div>
      <div class="cover-stat"><strong>97 / 151</strong><span>Presetów G-code &amp; Profili Dysz/Filamentów</span></div>
      <div class="cover-stat"><strong>45 / 6</strong><span>Drukarek 3D &amp; Sterowników Multi-Vendor</span></div>
      <div class="cover-stat"><strong>63</strong><span>Szybkich funkcji w Omnibox (Ctrl+K)</span></div>
    </div>

    <div class="cover-highlights">
      <h3>Nowości i kluczowe przełomy w wersji v{VERSION}</h3>
      <ul>
        <li><strong>1-Klik Smart 0 g Auto-Refill Dowolnym Kolorem + Auto-RFID Solver:</strong> automatyczne omijanie blokady Bambu RFID bez przekładania szpul, natychmiastowe włączanie <code>auto_switch_filament</code>, odczyt grup firmware <code>filam_bak</code> i samoczynne przywracanie koloru po druku.</li>
        <li><strong>AMS Dryer Feed Bypass (Suszarka → Wlot AMS):</strong> druk bezpośrednio z zewnętrznej suszarki wpiętej w wlot AMS / AMS Lite z inną szpulą na uchwycie — z blokadą nadpisania RFID, pamięcią zaparkowanej szpuli, pełnym rozliczaniem gramów i przywracaniem uchwytu 1 klikiem.</li>
        <li><strong>Ochrona Wentylatora P1 dla Wysokich Modeli:</strong> ciche chłodzenie pasywne na A1/A1 Mini gdy brak miejsca nad modelem oraz samo Aux P2 + Komora P3 (bez P1 nad wiperem) na drukarkach CoreXY.</li>
        <li><strong>Wirtualny RFID (1-Klik MQTT):</strong> zapis koloru, typu, kodu <code>tray_info_idx</code>, temperatur dyszy oraz współczynnika Pressure Advance <code>K-factor</code> prosto z bazy lub skanu QR/NFC do slotu AMS.</li>
        <li><strong>Aktualizacje Bez Przerywania Druku:</strong> pełna możliwość aktualizacji SpoolPilot na Windows bez czekania na zakończenie wydruku i bez utraty danych sesji.</li>
      </ul>
    </div>
  </div>

  <div class="cover-footer">
    <div><strong>SpoolPilot v{VERSION}</strong> • Windows 10/11 (x64) • Python FastAPI + SQLite + LAN MQTT/FTPS</div>
    <div>github.com/jakubwichnera87-byte/SpoolPilot</div>
  </div>
</section>

<!-- ==================== SPIS TREŚCI ==================== -->
<section class="chapter first-flow">
  <div class="ch-kicker">Mapa całego systemu</div>
  <h2>Spis Treści — Wszystkie 16 Rozdziałów (100% Funkcji)</h2>
  <p>
    Niniejsza instrukcja opisuje <strong>każdą pojedynczą mechanikę i funkcję</strong> obecną w aplikacji
    SpoolPilot na PC/Windows — bez jakichkolwiek skrótów czy pominięć. Każdy rozdział wyjaśnia zarówno
    sposób obsługi w interfejsie użytkownika, jak i dokładną logikę techniczną działającą pod spodem.
  </p>

  <div class="toc-grid">
    <div class="toc-item"><div class="t-num">Rozdział 01</div><div class="t-title">Architektura Windows, Instalacja, Tray i Aktualizacje</div><div class="t-desc">Instalator Inno Setup, launcher.py, zasobnik systemowy, baza SQLite, aktualizacje podczas druku, Mini-HUD Always-on-Top.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 02</div><div class="t-title">Łączność z Drukarkami i Flota Multi-Vendor (45)</div><div class="t-desc">Bambu LAN MQTT TLS 8883, Bambu Cloud 2FA, skaner LAN, Klipper/Moonraker, PrusaLink, OctoPrint, Elegoo, FlashForge, motogodziny.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 03</div><div class="t-title">Pulpit na Żywo, Chłodzenie Stołu i Wysokie Modele</div><div class="t-desc">Telemetria live, Skip Objects, aktywne chłodzenie i Sweep stołu, naprawa wentylatora P1 nad wiperem, alerty HMS, mycie PEI.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 04</div><div class="t-title">AMS 0 g Auto-Refill Dowolnym Kolorem &amp; RFID Solver</div><div class="t-desc">3 strategie Auto-RFID, print_option, filam_bak, auto-przywracanie po druku, Spool-Finisher .gcode.3mf, podmiana w pauzie.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 05</div><div class="t-title">AMS Dryer Feed Bypass (Suszarka → Wlot AMS)</div><div class="t-desc">Druk z zewnętrznej suszarki wpiętej w wlot z inną szpulą na uchwycie, blokada _sync_rfid_slot, RFID drift, rozliczanie gramów, 1-klik Uchwyt.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 06</div><div class="t-title">Wirtualny RFID (1-Klik Kolor + Temp. + K-Factor)</div><div class="t-desc">Zapis ams_filament_setting + extrusion_cali_set przez LAN MQTT, mapowanie kodów Bambu/Generic, integracja z QR/NFC.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 07</div><div class="t-title">Magazyn Szpul, QR/NFC, Skaner AI, Zakupy i Suszenie</div><div class="t-desc">Wagi brutto/netto, tary szpul, arkusz etykiet A4, Spoolman import, CSV, Lista Zakupów + burn-rate, timery i progi suszenia.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 08</div><div class="t-title">Rozliczanie Gramów, Samokalibracja EMA i Historia</div><div class="t-desc">Wzory mm→g, narzut i mnożnik strat, samouczenie EMA przy 0 g, podział wielokolorowy tray_log/assign_log, LAN+Cloud sync.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 09</div><div class="t-title">Strefa 3D: Biblioteka, Plate Filler, Pre-Flight, Kolejka, SD</div><div class="t-desc">Skarbiec .3mf/.stl/.zip, Dopełniacz stołu &lt;15 g, Analizator Pre-Flight, Kolejka z rezerwacją gramów, Karta microSD i Timelapse FTPS.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 10</div><div class="t-title">Integracja ze Slicerami i Import Kalibracji</div><div class="t-desc">Bambu Studio, OrcaSlicer, PrusaSlicer, Creality Print — eksport szpul, auto-sync, 1-klik import Flow/PA K, usuwanie duplikatów profili.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 11</div><div class="t-title">G-code Studio (97 Presetów, 151 Profili, Melodie)</div><div class="t-desc">Modyfikator .3mf/.gcode, Soft-Torque Auto-Eject, 124 dysze (0.20@0.6, TPU), 27 filamentów, Kreator drukarki, Wieża Temp., X-Ray, Diff, M1006.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 12</div><div class="t-title">6 Kalkulatorów, 52 Ściągawki i Print Doctor (12 Wad)</div><div class="t-desc">Flow Ratio (Pass 1/2/YOLO/Suwmiarka), MVS mm³/s, Dobór warstwy, Śruby/Inserty M2–M6, Symulator Poop AMS, Porównywarka materiałów.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 13</div><div class="t-title">6-Silnikowa Wyszukiwarka Modeli, Dla Ciebie i Radar</div><div class="t-desc">MakerWorld, Printables, Thangs, Thingiverse, MMF, Cults3D, tłumaczenie PL↔EN, import URL, zakładki, 200+ propozycji, 260 blueprintów.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 14</div><div class="t-title">Kamera Live, AI Spaghetti Guard i Smart-Gniazdko Wi-Fi</div><div class="t-desc">TLS 6000 / RTSPS / MJPEG, detekcja spaghetti i bloba (CV v2 + Gemini Vision), auto-pauza, Shelly/Tasmota/HA, nocny Auto-Off.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 15</div><div class="t-title">Finanse, Wycena, Zlecenia (ROI), Serwis, Analityka, RPG</div><div class="t-desc">Taryfa nocna G12, amortyzacja, robocizna, marża, zwrot kosztu drukarki ROI %, harmonogram serwisowy, heatmapa, system XP/Questy/Odznaki.</div></div>
    <div class="toc-item"><div class="t-num">Rozdział 16</div><div class="t-title">Omnibox (Ctrl+K), Parowanie Android QR, Stream Deck, Backup</div><div class="t-desc">63 skróty globalne, synchronizacja z APK, Elgato Stream Deck, powiadomienia + cisza nocna, auto-backup, 6 języków, bezpieczeństwo.</div></div>
  </div>
</section>

<!-- ==================== ROZDZIAŁ 1 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 01 • Fundamenty PC &amp; Windows</div>
  <h2>Architektura Windows / PC, Instalacja, Zasobnik i Aktualizacje</h2>

  <h3>1.1 Instalacja i uruchomienie na Windows 10/11</h3>
  <p>
    SpoolPilot na PC dystrybuowany jest jako kompletny, samowystarczalny instalator Windows
    <code>SpoolPilot_Setup_v{VERSION}.exe</code> (Inno Setup x64) oraz przenośny pakiet <code>SpoolPilot.exe</code>
    (PyInstaller). Nie wymaga ręcznej instalacji Pythona, bibliotek ani zewnętrznego serwera bazy danych.
  </p>
  <ul>
    <li><strong>Lokalny silnik serwerowy:</strong> po uruchomieniu <code>launcher.py</code> podnosi asynchroniczny serwer FastAPI + Uvicorn na porcie <code>8090</code> (nasłuchujący w sieci LAN na <code>0.0.0.0:8090</code>, aby aplikacja Android i Elgato Stream Deck mogły łączyć się natychmiast).</li>
    <li><strong>Zasobnik systemowy (System Tray):</strong> aplikacja działa lekko w tle przy zegarze Windows. Menu prawego przycisku myszy daje 1-klik dostęp do: <em>Otwórz Pulpit</em>, <em>Otwórz Mini-HUD</em>, <em>Sprawdź aktualizacje</em>, <em>Autostart z Windows</em> (klucz rejestru HKCU) oraz <em>Zakończ</em>.</li>
    <li><strong>Dane i baza SQLite:</strong> wszystkie dane przechowywane są w <code>%LOCALAPPDATA%\SpoolPilot\</code> (baza <code>bambuspool.db</code> w trybie WAL dla wysokiej odporności na nagłe odcięcie zasilania, katalog <code>library/</code> na modele 3D, <code>backups/</code> na kopie zapasowe oraz <code>logs/</code>).</li>
  </ul>

  <h3>1.2 Aktualizacje Bez Przerywania Druku (v8.3.78+)</h3>
  <div class="callout">
    <div class="callout-title">✅ Koniec z blokadą aktualizacji podczas drukowania!</div>
    <p style="margin:0">
      SpoolPilot pozwala pobierać i instalować nowe wersje <strong>nawet wtedy, gdy drukarka aktywnie drukuje</strong>.
      Przed restartem procesu instalator i backend zapisują stan sesji druku (<code>active_print_recovery</code>) do SQLite.
      Po restarcie nowej wersji (trwającym ~3 sekundy) <code>PrinterHub</code> automatycznie odtwarza aktywną sesję
      (<code>_pending_offline_reattach</code>), przejmuje trwający wydruk z MQTT bez utraty ani jednego grama, warstwy
      ani wpisu w historii. Sama drukarka nie ma nawet pojęcia o restarcie PC — druk leci nieprzerwanie!
    </p>
  </div>
  <ul>
    <li><strong>Kanały aktualizacji:</strong> w <em>Ustawienia → Kopie i Aktualizacje</em> możesz wybrać kanał <strong>Stable</strong> (zalecany) lub <strong>Beta</strong> (wczesny dostęp).</li>
    <li><strong>Weryfikacja i instalacja 1-klikiem:</strong> <code>updater.py</code> pobiera metadane z GitHub Releases, weryfikuje wersję, pobiera instalator w tle (z paskiem postępu) i uruchamia cichą aktualizację z automatycznym ponownym otwarciem aplikacji.</li>
  </ul>

  <h3>1.3 Pływające Okienko Mini-HUD (Always-on-Top)</h3>
  <p>
    Przycisk <strong>🪟 Mini-HUD</strong> w górnym pasku otwiera kompaktowy, bezramkowy widget (<code>/mini-hud</code>),
    który można przypiąć zawsze na wierzchu (podczas grania, modelowania w Fusion 360 / Blenderze czy pracy).
    Wyświetla na żywo przez WebSocket: nazwę druku, postęp %, pozostały czas, aktualną warstwę, temperatury dyszy/stołu,
    aktywną szpulę z wagą na żywo, status chłodzenia stołu oraz szybkie przyciski <em>Pauza / Wznów / Światło</em>.
  </p>
</section>

<!-- ==================== ROZDZIAŁ 2 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 02 • Komunikacja i Flota</div>
  <h2>Łączność z Drukarkami i Flota Multi-Vendor (45 Drukarek)</h2>

  <h3>2.1 Sześć Sterowników Sprzętowych (Zero Ograniczeń do Jednej Marki)</h3>
  <p>
    SpoolPilot posiada natywną warstwę sterowników (<code>backend/drivers/</code>) oraz katalog
    <strong>45 gotowych presetów drukarek</strong> (<code>printer_presets.py</code>) z dokładnymi wymiarami stołu
    (<code>bed_x / bed_y / bed_z</code>), średnim poborem mocy (<code>avg_watts</code>), protokołem kamery i profilem AMS.
  </p>
  <table>
    <thead>
      <tr><th>Sterownik</th><th>Protokół / Port</th><th>Obsługiwane Marki i Modele</th><th>Zakres Funkcji</th></tr>
    </thead>
    <tbody>
      <tr><td><code>bambu</code></td><td>LAN MQTT TLS (8883) + FTPS (990) + Cloud MQTT</td><td>Bambu Lab A1 Mini, A1, P1P, P1S, X1C, X1E, H2D, H2C, H2S</td><td>Pełny AMS/AMS Lite/AMS 2 Pro/HT, RFID, Wirtualny RFID, Skip Objects, FTPS SD, Kamera TLS/RTSPS, Chłodzenie Sweep</td></tr>
      <tr><td><code>moonraker</code></td><td>REST HTTP + WebSocket (7125)</td><td>Voron, Creality K1/K1C/K1 Max/K2 Plus/Ender 3 V3, Sovol, QIDI, RatRig, FLSUN</td><td>Telemetria live, pauza/wznowienie/stop, G-code console, sterowanie wentylatorami, kamera MJPEG, 1-szpulowy uchwyt</td></tr>
      <tr><td><code>prusalink</code></td><td>PrusaLink HTTP API (80)</td><td>Prusa MK4, MK4S, MINI+, XL, CORE One</td><td>Status druku, temperatury, postęp %, czas do końca, pauza/stop, kamera HTTP, rozliczanie gramów</td></tr>
      <tr><td><code>octoprint</code></td><td>OctoPrint REST API (80/5000)</td><td>Dowolna drukarka Marlin/RepRap z OctoPrint</td><td>Pełna telemetria, kontrola druku, G-code, kamera MJPEG, automatyczne odejmowanie szpuli</td></tr>
      <tr><td><code>elegoo_centauri</code></td><td>SDCP WebSocket / HTTP (3030)</td><td>Elegoo Centauri Carbon, Neptune 4 / Pro / Plus / Max</td><td>Telemetria live, kontrola druku, kamera strumieniowa, rozliczanie gramów</td></tr>
      <tr><td><code>flashforge</code></td><td>TCP / HTTP API (8899 / 8898)</td><td>FlashForge Adventurer 5M / 5M Pro, AD5X</td><td>Status, temperatury, postęp, kontrola druku, kamera</td></tr>
    </tbody>
  </table>

  <h3>2.2 Bambu Lab: Hybrydowe Połączenie LAN + Cloud + Skaner Sieci</h3>
  <ul>
    <li><strong>Skaner LAN (<code>lan_discovery.py</code>):</strong> automatycznie wykrywa drukarki Bambu Lab (SSDP port 2021), Moonraker/Klipper i PrusaLink/OctoPrint w sieci lokalnej i wypełnia adres IP oraz numer seryjny 1 klikiem.</li>
    <li><strong>Tryb LAN-First z Fallbackiem Chmurowym:</strong> SpoolPilot zawsze preferuje bezpośrednie, ultraszybkie (0 ms) połączenie LAN MQTT TLS (<code>bblp</code> + Access Code). Gdy drukarka jest chwilowo niedostępna w LAN (np. wyłączony tryb LAN lub zmiana IP), płynnie przechodzi na Bambu Cloud MQTT bez przerywania monitoringu.</li>
    <li><strong>Bambu Cloud Login (Email + Kod 2FA):</strong> bezpieczne logowanie w <em>Ustawienia → Drukarki → Bambu Cloud</em>. Umożliwia pobieranie historii zadań z chmury (także tych puszczonych z Bambu Handy gdy PC był wyłączony!), z mechanizmem <code>cloud_baseline_task_id</code> chroniącym przed podwójnym odliczeniem starych wydruków sprzed instalacji SpoolPilot.</li>
    <li><strong>Flota i Motogodziny:</strong> przełącznik w górnym pasku pozwala jednym kliknięciem zmieniać aktywną drukarkę. Dla każdej drukarki osobno liczone są realne motogodziny (<code>runtime_seconds</code>) narastające wyłącznie podczas aktywnego drukowania (<code>RUNNING</code>), zasilając harmonogram serwisowy.</li>
  </ul>

  <h3>2.3 Bambu Authorization Control (HMS 0500_0500_0001_0007), Tryb Cloud-Safe i Bambu Connect</h3>
  <p>
    Nowe wersje firmware Bambu Lab w trybie Chmury (A1/A1 Mini &ge; 01.05, P1 &ge; 01.08.02, X1C &ge; 01.08.03, H2D/H2C/H2S)
    wprowadzają mechanizm <em>Authorization Control</em>: drukarka zezwala zewnętrznym aplikacjom na pełny odczyt telemetrii
    oraz sterowanie światłem komory (<code>system/ledctrl</code>), lecz odrzuca niepodpisane komendy zapisu MQTT
    komunikatem <code>HMS_0500_0500_0001_0007</code> (<em>MQTT command verification failed</em>) — o ile nie włączono trybu
    <em>LAN-Only + Developer Mode</em>.
  </p>
  <div class="callout blue">
    <div class="callout-title">🛡️ Automatyczny Tryb Cloud-Safe (Zero błędów na drukarce!)</div>
    Gdy SpoolPilot wykryje z telemetrii kod <code>HMS_0500_0500_0001_0007</code> (lub gdy użytkownik ustawi <em>Cloud-Safe</em>
    w <em>Ustawienia → Drukarki → Tryb sterowania Bambu MQTT</em>), aplikacja automatycznie wycisza blokowane komendy zapisu,
    dzięki czemu na ekranie drukarki nie pojawiają się żadne komunikaty błędu:
    <ul>
      <li><strong>Działają w 100% natywnie (bez Developer Mode):</strong> 💡 <strong>Światło LED komory i miganie po wydruku (<code>ledctrl</code>)</strong>, pełna telemetria na żywo (temperatury, warstwy, ETA, wilgotność AMS, grupy <code>filam_bak</code>), kamera TLS/RTSPS, pobieranie <code>.3mf</code> z karty SD (FTPS 990), dokładny licznik gramów i kosztów, AI Spaghetti Guard (alerty + gniazdko Smart Plug Auto-Off), <strong>Spool-Finisher <code>.gcode.3mf</code></strong> (z 1-klikiem <strong>🚀 Otwórz w Bambu Connect</strong> przez oficjalny protokół <code>bambu-connect://import-file</code>), <strong>Podajnik z Suszarki (Dryer Feed Bypass — pełna księgowość gramów i pamięć szpuli z uchwytu)</strong> oraz pasywne chłodzenie stołu z alertem 35&deg;C i mrugnięciem LED.</li>
      <li><strong>Wymagają Bambu Handy / ekranu drukarki (lub LAN Developer Mode):</strong> zdalne Pauza/Stop/Prędkość, aktywny nadmuch wentylatora <code>gcode_line</code>, bezpośredni zapis koloru/K-factor przez MQTT (Wirtualny RFID) i przełącznik <code>ams_user_setting</code>.</li>
    </ul>
  </div>
</section>

<!-- ==================== ROZDZIAŁ 3 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 03 • Centrum Sterowania Drukiem</div>
  <h2>Pulpit na Żywo, Chłodzenie Stołu i Ochrona Wysokich Modeli</h2>

  <h3>3.1 Telemetria Live i Sterowanie Drukarką</h3>
  <p>
    Pulpit (<strong>Dashboard</strong>) odświeża się w czasie rzeczywistym przez WebSocket (<code>/ws</code>) przy każdym
    pakiecie MQTT z drukarki. Wyświetla: aktualny stan (<code>PREPARE</code>, <code>RUNNING</code>, <code>PAUSE</code>,
    <code>FINISH</code>, <code>FAILED</code>), numer etapu (stage), dokładną warstwę <code>current_layer / total_layers</code>,
    procent ukończenia, ETA (godzinę zakończenia), zużycie filamentu na żywo (g i mm), temperatury dyszy (także dyszy #2 w H2D/H2C),
    stołu i komory, prędkości wszystkich wentylatorów (Part P1, Aux P2, Chamber P3, Heatbreak) oraz aktywne kody błędów <strong>HMS</strong>
    z przetłumaczonymi opisami po polsku.
  </p>
  <ul>
    <li><strong>Sterowanie w locie:</strong> Pauza, Wznów, Stop, zmiana prędkości (<code>Silent 50%</code>, <code>Standard 100%</code>, <code>Sport 124%</code>, <code>Ludicrous 166%</code>), przełącznik światła komory LED, oraz przycisk <strong>⏭️ Pomiń Obiekty (Skip Objects)</strong>.</li>
    <li><strong>Inteligentne Pomijanie Obiektów:</strong> gdy na stole drukuje się 8 elementów i jeden odklei się w 40% druku, klikasz jego ID i pomijasz go z poziomu SpoolPilot. Silnik zapisuje dokładną kotwicę <code>used_at_skip</code> (ile gramów element już zużył przed pominięciem) i po zakończeniu wydruku <strong>automatycznie odejmuje zaoszczędzone gramy</strong>, aby bilans szpuli zgadzał się co do 0.1 g!</li>
  </ul>

  <h3>3.2 Aktywne Chłodzenie Stołu, Sweep i Naprawa Wentylatora P1 dla Wysokich Modeli</h3>
  <p>
    Po zakończeniu wydruku (<code>FINISH</code>) lub po ręcznym kliknięciu <strong>❄️ Schłodź stół teraz</strong>,
    SpoolPilot uruchamia moduł szybkiego studzenia stołu PEI do zdefiniowanej temperatury docelowej (domyślnie <code>35°C</code>),
    aby wydruk sam odskoczył bez wyginania płyty.
  </p>
  <div class="callout blue">
    <div class="callout-title">🛡️ Inteligentna Ochrona Wysokich Modeli (Naprawa dmuchania P1 w wiper!)</div>
    <p>
      Standardowe chłodzenie głowicą nad stołem ma istotną wadę: jeśli wydruk jest wysoki i brakuje bezpiecznego luzu
      w osi Z (poniżej wymaganego marginesu nad modelem lub w okolicach <code>bed_z</code>), głowica nie może wjechać nad stół
      i wentylator wydruku <code>P1</code> dmuchałby bezsensownie i głośno w pusty wiper (czyścik dyszy)!
    </p>
    <ul style="margin-bottom:0">
      <li><strong>Drukarki otwarte (A1 / A1 Mini — brak wentylatorów Aux/Komory):</strong> gdy wysokość modelu przekracza bezpieczny próg dla ruchu sweep nad wydrukiem, SpoolPilot <strong>całkowicie wyłącza głośny wentylator P1</strong> i przełącza się na <strong>ciche chłodzenie pasywne</strong>, powiadamiając Cię natychmiast gdy stół osiągnie 35°C.</li>
      <li><strong>Drukarki CoreXY (X1C / X1E / P1S / H2D / H2C):</strong> przy wysokich modelach SpoolPilot <strong>wyłącza P1 (zero dmuchania w wiper!)</strong> i uruchamia wyłącznie wentylator boczny <strong>Aux P2 (100%) + wyciąg komory P3 (100%)</strong>, które chłodzą cały stół bez ruszania głowicy!</li>
      <li><strong>Modele niskie / średnie:</strong> włącza bezpieczny <strong>Active Cool Sweep</strong> (delikatny ruch nad stołem na bezpiecznym Z = <code>model_z + margines</code> z P1=100%), a po osiągnięciu temperatury docelowej gasi wentylatory, parkuje głowicę z boku i wysuwa stół do przodu gotowy do zdjęcia wydruku.</li>
    </ul>
  </div>
  <ul>
    <li><strong>Dodatkowe automaty po wydruku:</strong> opcjonalne mignięcie lampką LED po ostygnięciu stołu (<code>blink_led_on_finish</code>), automatyczne czyszczenie statusu po ostygnięciu (<code>auto_clear_finished_after_cooldown</code>) oraz <strong>licznik wydruków od ostatniego mycia płyty PEI</strong> z przypomnieniem o odtłuszczeniu.</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 4 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 04 • Przełomowa Mechanika AMS</div>
  <h2>AMS 0 g Auto-Refill Dowolnym Kolorem &amp; Rozwiązanie Blokady RFID</h2>

  <h3>4.1 Dlaczego firmware Bambu Lab blokuje zmianę koloru na Auto-Refill?</h3>
  <p>
    Natywna funkcja Bambu Lab <em>AMS Filament Backup (Auto-Refill)</em> potrafi zjechać szpulę A1 do absolutnego
    <strong>0 g</strong> (aż do czujnika końca filamentu w ekstruderze) i płynnie pobrać filament ze slotu zapasowego A2.
    Jednak firmware zezwala na to <strong>wyłącznie wtedy</strong>, gdy spełnione są jednocześnie dwa warunki:
  </p>
  <ol>
    <li>W drukarce włączona jest opcja <code>print_option.auto_switch_filament = true</code>.</li>
    <li>Oba sloty zgłaszają w pamięci AMS <strong>identyczną trójkę parametrów</strong>: <code>tray_type</code> (np. PLA), <code>tray_info_idx</code> (kod profilu, np. <code>GFA00</code>) oraz <code>tray_color</code> (kod RGBA, np. <code>FF0000FF</code>). Jeśli slot ma oryginalny chip Bambu RFID w pamięci RAM, firmware odrzuca ręczne komendy zmiany koloru na tym slocie!</li>
  </ol>

  <h3>4.2 1-Klik Smart 0 g Auto-Refill — Trzystopniowy Auto-RFID Solver</h3>
  <p>
    W zakładce <strong>Strefa 3D → Zmiana koloru AMS</strong> (karta <em>1-Klik MQTT Auto-Refill</em>, przycisk
    <strong>⚡ 1-Klik: Kontynuuj z innego koloru (0 g, Auto-RFID)</strong>, endpoint <code>POST /api/ams/smart-auto-refill</code>)
    oraz w aplikacji Android, SpoolPilot całkowicie automatyzuje ominięcie tej blokady <strong>bez fizycznego przekładania szpul</strong>:
  </p>

  <div class="diagram-box">
    <svg width="100%" height="145" viewBox="0 0 740 145" xmlns="http://www.w3.org/2000/svg">
      <rect x="6" y="10" width="170" height="122" rx="10" fill="#0f172a" stroke="#00ae42" stroke-width="2"/>
      <text x="91" y="34" fill="#4ade80" font-size="11" font-weight="bold" text-anchor="middle">1-KLIK SMART SOLVER</text>
      <text x="91" y="54" fill="#e2e8f0" font-size="9.5" text-anchor="middle">Wybierz sloty: A1 → A2</text>
      <text x="91" y="72" fill="#94a3b8" font-size="8.5" text-anchor="middle">Włącza firmware:</text>
      <text x="91" y="87" fill="#38bdf8" font-size="8.5" font-weight="bold" text-anchor="middle">auto_switch_filament: true</text>
      <text x="91" y="108" fill="#cbd5e1" font-size="8.5" text-anchor="middle">Sprawdza blokadę RFID</text>
      <text x="91" y="121" fill="#cbd5e1" font-size="8.5" text-anchor="middle">na obu slotach w RAM</text>

      <line x1="176" y1="36" x2="218" y2="30" stroke="#00ae42" stroke-width="2"/>
      <line x1="176" y1="71" x2="218" y2="71" stroke="#0284c7" stroke-width="2"/>
      <line x1="176" y1="106" x2="218" y2="114" stroke="#f59e0b" stroke-width="2"/>

      <rect x="218" y="8" width="320" height="36" rx="7" fill="#dcfce7" stroke="#16a34a" stroke-width="1.5"/>
      <text x="228" y="23" fill="#166534" font-size="9.5" font-weight="bold">Strategia 1: instant_backup_clone (A2 bez RFID)</text>
      <text x="228" y="37" fill="#14532d" font-size="8.5">0 dotykania! Klonuje profil A1 (nawet RFID!) → A2 przez MQTT.</text>

      <rect x="218" y="53" width="320" height="36" rx="7" fill="#e0f2fe" stroke="#0284c7" stroke-width="1.5"/>
      <text x="228" y="68" fill="#075985" font-size="9.5" font-weight="bold">Strategia 2: instant_source_clone (A2=RFID, A1=wolny)</text>
      <text x="228" y="82" fill="#0c4a6e" font-size="8.5">0 dotykania! Klonuje profil RFID z A2 wstecz na edytowalny A1!</text>

      <rect x="218" y="98" width="320" height="38" rx="7" fill="#fef3c7" stroke="#d97706" stroke-width="1.5"/>
      <text x="228" y="113" fill="#92400e" font-size="9.5" font-weight="bold">Strategia 3: rfid_tip_unlock (Oba sloty = Bambu RFID)</text>
      <text x="228" y="127" fill="#78350f" font-size="8.5">Wyłącza auto-odczyt RFID. Wysuń końcówkę A2 o 3 cm i wsuń (2 s)!</text>

      <line x1="538" y1="26" x2="574" y2="66" stroke="#00ae42" stroke-width="2"/>
      <line x1="538" y1="71" x2="574" y2="71" stroke="#0284c7" stroke-width="2"/>
      <line x1="538" y1="116" x2="574" y2="76" stroke="#f59e0b" stroke-width="2"/>

      <rect x="574" y="22" width="158" height="100" rx="10" fill="#064e3b" stroke="#10b981" stroke-width="2"/>
      <text x="653" y="44" fill="#6ee7b7" font-size="10.5" font-weight="bold" text-anchor="middle">EFEKT KOŃCOWY</text>
      <text x="653" y="62" fill="#ffffff" font-size="8.7" text-anchor="middle">✓ Grupa filam_bak: A1↔A2</text>
      <text x="653" y="77" fill="#ffffff" font-size="8.7" text-anchor="middle">✓ A1 schodzi do 0.0 g</text>
      <text x="653" y="92" fill="#ffffff" font-size="8.7" text-anchor="middle">✓ Auto-podział gramów</text>
      <text x="653" y="107" fill="#a7f3d0" font-size="8.5" text-anchor="middle">✓ Auto-powrót koloru po druku</text>
    </svg>
    <div class="diagram-cap">Rys. 1. Automatyczny dobór strategii 0 g Auto-Refill przez SpoolPilot Smart RFID Solver.</div>
  </div>

  <ul>
    <li><strong>Weryfikacja live w firmware (<code>filam_bak</code>):</strong> SpoolPilot dekoduje maskę bitową <code>print.filam_bak</code> z drukarki i wyświetla zieloną odznakę <code>🔗 Auto-Refill → A2</code> bezpośrednio na kafelku slotu na Pulpicie oraz w panelu AMS!</li>
    <li><strong>Zero przekłamań w magazynie szpul:</strong> SpoolPilot maskuje kolor <em>wyłącznie na magistrali MQTT drukarki</em>. W Twojej bazie szpule zachowują prawdziwy kolor i materiał, a silnik sesji (<code>tray_log</code>) rejestruje dokładną warstwę przełączenia A1→A2 i na końcu wydruku precyzyjnie dzieli gramy pomiędzy obie szpule!</li>
    <li><strong>Automatyczne przywracanie po zakończeniu wydruku:</strong> domyślnie zaznaczona opcja <code>auto_restore_on_finish</code> sprawia, że gdy druk osiągnie <code>FINISH</code>/<code>FAILED</code>, funkcja <code>_maybe_auto_restore_ams_refill_spoof()</code> sama wysyła prawdziwy kolor/profil z powrotem na zamaskowany slot, włącza auto-odczyt RFID (o ile żaden inny slot tego AMS nie pracuje w trybie Suszarki) i wyzwala <code>ams_get_rfid</code>!</li>
  </ul>

  <h3>4.3 Pozostałe Dwie Metody Kontynuacji Wydruku w Pakiecie AMS Color Swap</h3>
  <div class="two-col">
    <div class="mini-card">
      <strong>🥇 Spool-Finisher .gcode.3mf (Planowanie przed drukiem)</strong>
      Wrzuć pocięty plik <code>.gcode.3mf</code>, wskaż resztkę (np. 18 g na A1) i docelowy slot A2 (inny kolor) z marginesem bezpieczeństwa (np. 6 g). Silnik <code>ams_swap.py</code> analizuje zużycie warstwa po warstwie, wylicza dokładną warstwę przełączenia, wstrzykuje natywną sekwencję zmiany narzędzia AMS (z pełnym retractem i purge) i generuje gotowy plik <code>_spoolfinisher.gcode.3mf</code>. Zero pauzy, 100% kompatybilności z każdym RFID.
    </div>
    <div class="mini-card">
      <strong>🥉 Asystent Podmiany w Pauzie (Runout Mid-Print)</strong>
      Jeśli wydruk już zapauzował się na końcu szpuli i ręcznie włożyłeś nową szpulę w ten sam slot: wybierz slot, starą i nową szpulę oraz aktualny % postępu. 1-klikiem SpoolPilot zarchiwizuje pustą szpulę (0 g bez psującego przekłamania EMA), przypisze nową szpulę do slotu i podzieli gramy z wydruku proporcjonalnie na dwie szpule.
    </div>
  </div>
</section>

<!-- ==================== ROZDZIAŁ 5 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 05 • Nowość v8.3.85 — Zewnętrzna Suszarka</div>
  <h2>Podawanie z Zewnętrznej Suszarki na Wlot AMS (Dryer Feed Bypass)</h2>

  <h3>5.1 Problem, który rozwiązuje AMS Dryer Feed Bypass</h3>
  <p>
    Wielu użytkowników drukuje materiały higroskopijne (TPU, PETG, PA-CF, ASA, wilgotne PLA) prosto z zewnętrznej
    suszarki (Sunlu S2/S4, Creality Space Pi, PolyDryer, Eibos, FixDry), wpinając rurkę PTFE bezpośrednio w jeden z
    czterech wlotów podajnika <strong>AMS lub AMS Lite</strong> (np. wlot A3), <strong>podczas gdy na fizycznym
    uchwycie A3 nadal wisi zupełnie inna szpula</strong> (często z oryginalnym chipem Bambu RFID!).
  </p>
  <p>
    Bez trybu Bypass powstawały 3 poważne konflikty: (1) drukarka odczytywała RFID z nieużywanej szpuli wiszącej na
    uchwycie i narzucała złe temperatury/K-factor, (2) SpoolPilot odejmował zużyte gramy od szpuli na uchwycie zamiast
    od szpuli w suszarce, (3) Pre-Flight i Slicer Sync pokazywały zły materiał na wlocie A3.
  </p>

  <div class="diagram-box">
    <svg width="100%" height="130" viewBox="0 0 740 130" xmlns="http://www.w3.org/2000/svg">
      <rect x="8" y="14" width="180" height="98" rx="10" fill="#fff7ed" stroke="#f97316" stroke-width="2"/>
      <text x="98" y="34" fill="#c2410c" font-size="10.5" font-weight="bold" text-anchor="middle">🔥 ZEWNĘTRZNA SUSZARKA</text>
      <text x="98" y="52" fill="#0f172a" font-size="9" text-anchor="middle">np. Sunlu S2 / Space Pi (55°C)</text>
      <text x="98" y="68" fill="#9a3412" font-size="9" font-weight="bold" text-anchor="middle">Szpula #14: PETG Czarny</text>
      <text x="98" y="84" fill="#475569" font-size="8.2" text-anchor="middle">PTFE prosto do wlotu A3</text>
      <text x="98" y="100" fill="#166534" font-size="8.2" font-weight="bold" text-anchor="middle">✓ Tu schodzą gramy druku!</text>

      <line x1="188" y1="63" x2="256" y2="63" stroke="#f97316" stroke-width="3"/>
      <polygon points="256,57 268,63 256,69" fill="#f97316"/>
      <text x="224" y="52" fill="#c2410c" font-size="8" font-weight="bold" text-anchor="middle">Filament PTFE</text>

      <rect x="268" y="10" width="225" height="106" rx="10" fill="#0f172a" stroke="#f97316" stroke-width="2"/>
      <text x="380" y="31" fill="#fb923c" font-size="10.5" font-weight="bold" text-anchor="middle">WLOT AMS / AMS LITE (A3)</text>
      <text x="380" y="48" fill="#e2e8f0" font-size="8.5" text-anchor="middle">1. tray_read_option = false</text>
      <text x="380" y="63" fill="#4ade80" font-size="8.5" text-anchor="middle">2. Wirtualny RFID + K-factor (PETG)</text>
      <text x="380" y="78" fill="#38bdf8" font-size="8.5" text-anchor="middle">3. _sync_rfid_slot ZABLOKOWANY</text>
      <text x="380" y="93" fill="#fde68a" font-size="8.5" text-anchor="middle">4. manual_lock=1 → Szpula #14</text>
      <text x="380" y="108" fill="#94a3b8" font-size="8" text-anchor="middle">Pamięć uchwytu: parked_spool_id=#7</text>

      <rect x="526" y="14" width="204" height="98" rx="10" fill="#f1f5f9" stroke="#94a3b8" stroke-width="1.8" stroke-dasharray="5,3"/>
      <text x="628" y="34" fill="#475569" font-size="10" font-weight="bold" text-anchor="middle">💤 ZAPARKOWANA NA UCHWYCIE</text>
      <text x="628" y="52" fill="#0f172a" font-size="9" text-anchor="middle">Szpula #7: Bambu PLA Biały</text>
      <text x="628" y="68" fill="#64748b" font-size="8.3" text-anchor="middle">(Nadal fizycznie wisi na A3)</text>
      <text x="628" y="85" fill="#166534" font-size="8.3" font-weight="bold" text-anchor="middle">✓ 0 g odjętych! RFID zignorowany!</text>
      <text x="628" y="101" fill="#0284c7" font-size="8.3" font-weight="bold" text-anchor="middle">↩️ 1-klik przywraca ją po druku</text>

      <line x1="493" y1="63" x2="526" y2="63" stroke="#94a3b8" stroke-width="1.8" stroke-dasharray="4,3"/>
    </svg>
    <div class="diagram-cap">Rys. 2. Architektura AMS Dryer Feed Bypass — pełna separacja filamentu w podajniku od szpuli wiszącej na uchwycie.</div>
  </div>

  <h3>5.2 Jak uruchomić i jak działa pod spodem (Pełna Integracja)</h3>
  <ol>
    <li><strong>Uruchomienie 1-klikiem:</strong> kliknij ikonę wtyczki <strong>🔌</strong> bezpośrednio na kafelku slotu A1–A4 na Pulpicie (albo wejdź w <em>Strefa 3D → Zmiana koloru AMS → 🔥 Podawanie z Suszarki na wlot AMS</em>). Wybierz wlot (np. A3) oraz szpulę z suszarki (szpule z aktywnym suszeniem lub lokalizacją „Suszarka/Sunlu/Space Pi” automatycznie pojawiają się na samej górze listy z ikoną 🔥).</li>
    <li><strong>Zapamiętanie szpuli z uchwytu:</strong> endpoint <code>POST /api/ams/dryer-feed/enable</code> zapisuje trwały rekord w ustawieniu <code>ams_slot_overrides</code> (klucz <code>printer_id:ams_id:slot_id</code>) z dokładnym <code>parked_spool_id</code>, jej nazwą i oryginalnym profilem <code>parked_orig_profile</code>. Nawet jeśli zmienisz szpulę w suszarce na drugą, SpoolPilot nadal pamięta oryginalną szpulę na uchwycie!</li>
    <li><strong>Blokada nadpisania RFID:</strong> metoda <code>_sync_rfid_slot()</code> w <code>PrinterHub</code> sprawdza <code>is_slot_bypassed()</code> i natychmiast ignoruje wszelkie pakiety RFID z zaparkowanej szpuli — nie nadpisze slotu i nie utworzy duplikatu szpuli.</li>
    <li><strong>Wirtualny RFID + K-Factor dla suszarki:</strong> SpoolPilot wyłącza <code>tray_read_option=false</code> na tym module AMS i wysyła profil szpuli z suszarki (kolor, typ, <code>tray_info_idx</code>, temperatury dyszy + Pressure Advance <code>K-factor</code>). Jeśli na wlocie był wczytany chip RFID zaparkowanej szpuli, automatycznie uzbraja live watcher: gdy wyjmiesz stary filament z wlotu i wsuniesz filament z suszarki, SpoolPilot sam wykrywa zmianę i wstrzykuje profil suszarki bez skanowania RFID!</li>
    <li><strong>Detekcja dryfu RFID (<code>rfid_drift</code>):</strong> jeśli po restarcie drukarki chip z uchwytu zdołał się ponownie odczytać, kafelek slotu wyświetla czytelne ostrzeżenie <code>⚠️ Wykryto RFID szpuli z uchwytu</code>.</li>
    <li><strong>Pełna współpraca z całą aplikacją:</strong> ponieważ <code>slot_assignments</code> wskazuje na <code>dryer_spool_id</code> (z <code>manual_lock=1</code>), <strong>każdy moduł SpoolPilot współpracuje w 100% automatycznie</strong>: rozliczanie gramów i kosztów, <code>spool_usage_logs</code>, burn-rate, EMA kalibracja, Pre-Flight <code>.3mf</code>, eksport do Bambu Studio/OrcaSlicer, Stream Deck oraz aplikacja Android!</li>
    <li><strong>1-klik Przywrócenie uchwytu:</strong> po zakończeniu drukowania z suszarki klikasz <strong>↩️ Uchwyt</strong> bezpośrednio na kafelku slotu na Pulpicie (<code>POST /api/ams/dryer-feed/disable</code>). SpoolPilot usuwa bypass, przywraca zaparkowaną szpulę na slot, wysyła jej oryginalny profil, a jeśli na tym samym module AMS nie ma już innych aktywnych suszarek — ponownie włącza <code>tray_read_option=true</code> i wyzwala <code>ams_get_rfid</code>!</li>
  </ol>
</section>

<!-- ==================== ROZDZIAŁ 6 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 06 • Zapis Profilu Przez MQTT</div>
  <h2>Wirtualny RFID (1-Klik Kolor + Typ + Temperatury + K-Factor)</h2>
  <p>
    Filamenty firm trzecich (eSUN, Sunlu, Devil Design, Rosa3D, Fiberlogy, Spectrum, Prusament, Polymaker) nie posiadają
    oryginalnych tagów RFID Bambu Lab. Funkcja <strong>📡 Wirtualny RFID</strong> (<code>POST /api/ams/virtual-rfid</code>)
    zastępuje ręczne wyklikiwanie koloru i materiału na małym ekranie drukarki: jednym kliknięciem wysyła kompletny
    pakiet danych z bazy SpoolPilot (lub po zeskanowaniu etykiety QR/NFC) prosto do slotu AMS / Zewnętrznego przez LAN MQTT.
  </p>
  <table>
    <thead>
      <tr><th>Komenda MQTT</th><th>Wysyłane Parametry</th><th>Skąd pochodzą dane</th></tr>
    </thead>
    <tbody>
      <tr><td><code>ams_filament_setting</code></td><td><code>ams_id</code>, <code>tray_id</code>, <code>tray_type</code>, <code>tray_info_idx</code>, <code>tray_color</code> (RGBA8), <code>nozzle_temp_min</code>, <code>nozzle_temp_max</code></td><td>Automatyczny resolver <code>resolve_bambu_tray_info_idx()</code> (np. <code>GFA00</code> Bambu PLA, <code>GFA01</code> PLA Matte, <code>GFG02</code> PETG HF, <code>GFL99</code> Generic PLA, <code>GFG99</code> Generic PETG, <code>GFU99</code> TPU, <code>GFN98</code> PA-CF) + zakres temperatur szpuli.</td></tr>
      <tr><td><code>extrusion_cali_set</code></td><td><code>tray_id</code> (indeks globalny 0–15 / 128+ / 254), <code>k_value</code> (0.000–0.300), <code>n_coef</code> (1.4), <code>bed_temp</code>, <code>nozzle_temp</code>, <code>max_volumetric_speed</code></td><td>Zapisany na szpuli współczynnik Pressure Advance <code>pa_k</code> (lub ręczne nadpisanie w formularzu) + opcjonalny limit przepływu hotendu.</td></tr>
    </tbody>
  </table>
  <ul>
    <li><strong>Gdzie wywołać:</strong> ikona <strong>📡</strong> na każdym kafelku slotu na Pulpicie, karta <em>Wirtualny RFID</em> w <em>Strefa 3D → Zmiana koloru AMS</em>, w oknie przypisywania slotu, po zeskanowaniu kodu QR/NFC oraz na Androidzie (z fallbackiem Direct LAN MQTT!).</li>
    <li><strong>Auto-Unlock dla AMS / AMS Lite:</strong> zaznaczona opcja <em>Auto-arm AMS Lite Unlock</em> sprawia, że jeśli docelowy slot trzyma jeszcze w RAM stary chip RFID, SpoolPilot sam wyłączy auto-odczyt i po 2-sekundowym wysunięciu/wsunięciu końcówki zapisze Wirtualny RFID.</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 7 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 07 • Zarządzanie Filamentem</div>
  <h2>Magazyn Szpul, QR/NFC, Skaner Etykiet AI, Lista Zakupów i Suszenie</h2>

  <h3>7.1 Kompletny Cykl Życia Szpuli i Tary</h3>
  <ul>
    <li><strong>Karta szpuli:</strong> marka, materiał (PLA, PETG, TPU, ABS, ASA, PA/Nylon, PC, PVA, HIPS, PET-CF itp.), podtyp (Matte, Silk, HF, CF, GF, Rapid, Galaxy), nazwa koloru + podgląd RGBA, waga etykietowa (np. 1000 g, 500 g, 250 g), <strong>waga pustej szpuli (tara)</strong> dobierana automatycznie z katalogu marek (<code>filament_catalog.py</code>), cena za rolkę/kg, lokalizacja (np. Półka A, Suszarka Sunlu), temperatury dyszy/stołu, <code>flow_ratio</code>, <code>pa_k</code>, <code>max_volumetric_speed</code>, data zakupu, kod EAN/SKU i notatki.</li>
    <li><strong>Szybkie ważenie (⚖️ Weigh Modal):</strong> wpisz wagę brutto z wagi kuchennej — SpoolPilot sam odejmie tarę pustej szpuli i skoryguje <code>remaining_g</code>. Kliknięcie bezpośrednio na wagę na kafelku slotu pozwala też natychmiast poprawić ilość gramów.</li>
    <li><strong>Archiwum Pustych Szpul:</strong> zakończenie szpuli (0 g) przenosi ją do zakładki <em>Archiwum</em>, gdzie można ją podejrzeć, <strong>przywrócić</strong> (np. po pomyłce) lub <strong>usunąć trwale</strong>.</li>
    <li><strong>Import ze Spoolman &amp; Eksport CSV:</strong> wbudowany importer (<code>preflight_and_spoolman.py</code>) migruje całą bazę z serwera Spoolman lub pliku JSON/CSV; 1-klik eksportuje cały magazyn do Excela/CSV (<code>/api/spools/export/csv</code> z konfigurowalnym separatorem <code>;</code> lub <code>,</code>).</li>
  </ul>

  <h3>7.2 Etykiety QR / NFC i Skaner Etykiet AI</h3>
  <ul>
    <li><strong>Arkusz Etykiet A4 do Druku (<code>/spools/labels</code>):</strong> generuje gotowy do druku arkusz naklejek na boki szpul zawierający kod QR (URL <code>spoolpilot://spool/ID</code> + JSON), markę, materiał, kolor, temperatury i K-factor. Obsługuje również zapis/odczyt tagów NFC NDEF (przez towarzyszącą aplikację Android).</li>
    <li><strong>Skaner Etykiet i Kodów EAN (<code>label_scanner.py</code>):</strong> rozpoznaje etykiety na pudełkach i szpulach (z aparatu lub zdjęcia) oraz automatycznie wypełnia markę, typ, kolor i wagę nowej szpuli.</li>
  </ul>

  <h3>7.3 Lista Zakupów (Restock) i Prognoza Wyczerpania (Burn-Rate)</h3>
  <p>
    Moduł <code>burn_rate.py</code> analizuje historyczne tempo zużycia każdego materiału i koloru (g/dzień),
    wylicza szacowaną liczbę dni do wyczerpania szpuli i z wyprzedzeniem (konfigurowalny <code>reorder_lead_days</code>,
    domyślnie 5 dni) oraz poniżej progu <code>low_spool_threshold_g</code> (domyślnie 100 g) automatycznie podpowiada
    braki na <strong>Liście Zakupów</strong>. Możesz tam też ręcznie dopisywać planowane zakupy i 1 klikiem konwertować
    kupioną pozycję prosto w nową szpulę w magazynie.
  </p>

  <h3>7.4 Rejestr Suszenia Filamentów i Alerty Wilgotności</h3>
  <ul>
    <li><strong>Konfigurowalne progi wysychania per grupa materiałów:</strong> domyślnie PA/Nylon i TPU = <code>3 dni</code>, PETG/ABS/ASA = <code>7 dni</code> (lub 14 dni dla mieszanych), PLA = <code>30 dni</code>.</li>
    <li><strong>Live Timer Suszenia:</strong> klikając <strong>🔥 Susz</strong> ustawiasz temperaturę (np. 55°C), czas (np. 6 h) i urządzenie. Na kafelkach slotów i szpul pojawia się odliczający na żywo pasek stanu (<em>Suszy się 04:12…</em> → <em>Świeżo wysuszony</em> → <em>Wymaga suszenia 💧</em>). Wszystkie sesje zapisują się w <em>Szpule → Historia suszenia</em>.</li>
    <li><strong>Telemetria AMS 2 Pro / AMS HT / AMS:</strong> dla zamkniętych modułów AMS SpoolPilot loguje wykres wilgotności (sparkline % + indeks 1–5), temperaturę wnętrza oraz pozostały czas suszenia wbudowanej suszarki AMS. Dla otwartego AMS Lite ukrywa fałszywy higrometr!</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 8 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 08 • Matematyka i Dokładność</div>
  <h2>Silnik Rozliczania Gramów, Samokalibracja EMA i Historia Wydruków</h2>

  <h3>8.1 Dokładny Model Obliczeniowy Zużycia Filamentu</h3>
  <p>
    SpoolPilot korzysta z wielopoziomowej hierarchii źródeł danych dla każdego wydruku, wybierając zawsze najdokładniejsze:
    (1) metadane pociętego <code>.gcode.3mf</code> (<code>plate_X.json</code> / <code>slice_info.config</code> — dokładne zużycie
    dla każdej szpuli/narzędzia), (2) analiza linii ekstrudera G-code (<code>gcode_analysis.py</code>), (3) telemetria live
    <code>filament_used_mm</code> / <code>filament_used_g</code>.
  </p>
  <div class="formula">
    <span class="hl">1) Konwersja mm → g (dla drutu 1.75 mm):</span><br/>
    masa_g = długość_mm × π × (0.875 mm)² × gęstość_g_cm3 / 1000<br/>
    <span class="hl">2) Realny koszt zużycia z narzutem purge/prime:</span><br/>
    zużycie_końcowe_g = (masa_netto_g × (1 + waste_multiplier_pct / 100)) + per_print_overhead_g<br/>
    <span class="hl">3) Przerwany wydruk (FAILED / CANCELLED):</span><br/>
    skalowane proporcjonalnie do dokładnego postępu warstw / zużycia do momentu zatrzymania + korekta Skip Objects.
  </div>

  <h3>8.2 Samouczenie i Samokalibracja Odpadów (EMA — Exponential Moving Average)</h3>
  <p>
    Każda drukarka ma nieco inne straty na linię rozbiegową, obcinak filamentu i poop. Gdy szpula dobiega do zera i klikasz
    <strong>🏁 Zakończ szpulę (0 g)</strong> (lub ważysz szpulę po serii wydruków), SpoolPilot porównuje teoretycznie
    pozostałe gramy (<code>remaining_g</code>) z rzeczywistym stanem (0 g) i wylicza dryf <code>drift_g</code>.
  </p>
  <div class="formula">
    <span class="hl">Korekta EMA (auto_calibrate_waste_factor = true):</span><br/>
    obserwowany_mnożnik = (rzeczywiste_zużycie_szpuli / zsumowane_zużycie_netto - 1) × 100%<br/>
    nowy_waste_pct = clamp(0.0, 25.0, (1 - α) × stary_waste_pct + α × obserwowany_mnożnik)
  </div>
  <ul>
    <li><strong>Ochrona przed przekłamaniem EMA:</strong> przy podmianie szpuli w połowie trwającego wydruku (<code>pause-spool-swap</code>) kalibracja jest świadomie pomijana (<code>skip_calibration=True</code>), ponieważ bieżący wydruk nie został jeszcze sfinalizowany. Każda kalibracja zapisuje <code>undo_snapshot</code> (możliwość cofnięcia!) oraz licznik próbek <code>waste_calibration_samples</code> widoczny w Ustawieniach.</li>
    <li><strong>Podział wielokolorowy i zmiany w trakcie druku:</strong> <code>tray_log</code> rejestruje każde przełączenie fizycznego slotu (w tym Auto-Refill A1→A2), a <code>assign_log</code> rejestruje każdą ręczną zmianę przypisania lub włączenie Dryer Feed w trakcie druku — funkcja <code>_split_breakdown_by_layers()</code> dzieli gramy dokładnie między wszystkie użyte szpule.</li>
  </ul>

  <h3>8.3 Historia Wydruków (LAN + Bambu Cloud)</h3>
  <p>
    Zakładka <strong>📜 Historia</strong> łączy wydruki zarejestrowane lokalnie z LAN oraz zsynchronizowane z Bambu Cloud
    (z pełną deduplikacją po <code>task_id</code> i <code>subtask_id</code>). Dla każdego wpisu możesz: dodać ocenę/ulubione,
    dopisać notatkę, skorygować zużyte gramy (z automatycznym zwrotem lub dopłatą różnicy na szpuli!), pobrać oryginalny
    plik <code>.3mf</code> z drukarki, przejść do kalkulatora wyceny dla klienta, dodać <strong>ręczny wydruk</strong>
    (np. z innej drukarki offline) lub wyeksportować całą historię do pliku CSV.
  </p>
</section>

<!-- ==================== ROZDZIAŁ 9 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 09 • Przygotowanie i Kolejkowanie Produkcji</div>
  <h2>Strefa 3D: Biblioteka Modeli, Plate Filler, Pre-Flight, Kolejka i Karta SD</h2>

  <h3>9.1 Lokalna Biblioteka Modeli 3D (Vault) i Dopełniacz Stołu (&lt;15 g)</h3>
  <ul>
    <li><strong>Biblioteka (<code>model_hub.py</code>, <code>threemf.py</code>):</strong> przechowuje Twoje pliki <code>.3mf</code>, <code>.gcode.3mf</code>, <code>.stl</code>, <code>.step</code> i <code>.zip</code> z automatycznym wyciąganiem miniaturek, wymiarów XYZ, szacowanego czasu, zużycia filamentu i liczby warstw. Wbudowany podgląd 3D pozwala obracać modele bezpośrednio w przeglądarce.</li>
    <li><strong>Multi-Model Plate Builder &amp; Filler (&lt;15 g) (<code>mesh_engine.py</code>):</strong> gdy na stole zostaje puste miejsce albo chcesz dobić końcówkę szpuli (&lt;15 g), dodajesz drobne modele do koszyka, a silnik automatycznie układa je obok siebie bez kolizji (bin-packing 2D z odstępem bezpieczeństwa) i eksportuje jeden gotowy plik <code>.3mf</code> do otwarcia w Bambu Studio / OrcaSlicer!</li>
  </ul>

  <h3>9.2 Analizator Pre-Flight <code>.3mf</code> (Sprawdzenie Przed Drukiem)</h3>
  <p>
    Przeciągnij dowolny pocięty plik <code>.gcode.3mf</code> do okna <strong>✈️ Pre-Flight</strong>. SpoolPilot w ułamku sekundy:
  </p>
  <ol>
    <li>Odczytuje wszystkie użyte filamenty, ich wagi, warstwy, temperatury oraz zapisane w pliku <code>filament_flow_ratio</code>.</li>
    <li>Mapuje każdy kolor na aktywne sloty AMS (uwzględniając również aktywne wloty <strong>AMS Dryer Feed Bypass</strong>!).</li>
    <li>Sprawdza <strong>4 krytyczne kryteria bezpieczeństwa</strong>: (a) czy na szpuli wystarczy gramów (z marginesem waste), (b) czy filament nie jest wilgotny / przeterminowany do suszenia, (c) czy Flow Ratio pociętego pliku zgadza się z zapisaną kalibracją szpuli, (d) jaki będzie dokładny koszt wydruku (filament + prąd).</li>
    <li>Jeśli na którymś slocie brakuje filamentu — wyświetla bezpośredni przycisk skoku do <strong>🔀 Zmiany koloru AMS</strong> (Spool-Finisher 3MF lub 1-Klik Smart 0 g Auto-Refill)!</li>
  </ol>

  <h3>9.3 Kolejka Wydruków z Rezerwacją Gramów i Karta microSD (FTPS)</h3>
  <ul>
    <li><strong>Kolejka Wydruków (Print Queue):</strong> planuj kolejne zlecenia w kolejności priorytetu. SpoolPilot <strong>rezerwuje wymagane gramy</strong> na przypisanych szpulach i ostrzega, jeśli łączna suma w kolejce przekracza stan magazynowy. Pozwala też włączyć opcję <em>Auto-Off po opróżnieniu kolejki</em> we współpracy ze Smart-Gniazdkiem.</li>
    <li><strong>Karta microSD i Nagrania Timelapse (<code>bambu_ftp.py</code>):</strong> bezpieczne połączenie FTPS TLS (port 990) z kartą SD drukarki. Pozwala przeglądać foldery (<code>/</code>, <code>/cache</code>, <code>/timelapse</code>, <code>/ipcam</code>), pobierać filmy Timelapse (<code>.mp4</code>/<code>.avi</code>) i pliki <code>.3mf</code> prosto na dysk PC, usuwać stare pliki z karty oraz uruchamiać wydruk z karty.</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 10 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 10 • Dwukierunkowy Most ze Slicerem</div>
  <h2>Integracja ze Slicerami (Bambu / Orca / Prusa / Creality) i Kalibracje</h2>

  <h3>10.1 Automatyczna Synchronizacja Szpul (Slicer Bridge)</h3>
  <p>
    Moduły <code>bambu_studio.py</code> i <code>slicer_bridge.py</code> wykrywają automatycznie katalogi konfiguracyjne
    zainstalowanych slicerów na Windows: <strong>Bambu Studio</strong> (<code>%APPDATA%\BambuStudio\user\...</code>),
    <strong>OrcaSlicer</strong>, <strong>PrusaSlicer</strong> oraz <strong>Creality Print</strong>.
  </p>
  <ul>
    <li><strong>Eksport szpul jako presety filamentów:</strong> każda aktywna szpula (lub wybrane szpule w AMS) jest eksportowana jako czysty, gotowy preset JSON/INI zawierający dokładny kolor HEX, gęstość, koszt za kg (do wycen w slicerze), zapisany <code>flow_ratio</code>, <code>pa_k</code>, <code>nozzle_temperature</code>, <code>bed_temperature</code> i <code>max_volumetric_speed</code>. Nazwy presetów są celowo <strong>czyste bez dynamicznej wagi w nazwie</strong>, aby nigdy nie tworzyć duplikatów profili po każdym wydruku!</li>
    <li><strong>Auto-Sync po wydruku i cykliczny:</strong> po każdym zakończonym wydruku oraz co <code>studio_sync_interval_min</code> minut (domyślnie 15 min) SpoolPilot odświeża bazę profili w slicerze.</li>
  </ul>

  <h3>10.2 1-Klik Import Kalibracji Flow Ratio &amp; PA K z Bambu Studio</h3>
  <p>
    Wykonałeś kalibrację dynamiki przepływu (Pressure Advance <code>K</code>) lub Flow Rate w Bambu Studio? Kliknij
    <strong>🎯 Importuj kalibracje z Bambu Studio</strong> w zakładce <em>Strefa 3D → Slicery</em>. SpoolPilot skanuje
    pliki kalibracji użytkownika (<code>calis</code> oraz custom filament JSON), dopasowuje wyniki do szpul w magazynie
    i zapisuje wartości <code>pa_k</code> oraz <code>flow_ratio</code> — gotowe od razu do wysłania przez <strong>Wirtualny RFID</strong>!
  </p>

  <h3>10.3 Menedżer Profili Bambu Studio i Usuwanie Duplikatów</h3>
  <p>
    Wieloletnie korzystanie z Bambu Studio i pobieranie projektów z MakerWorld często zaśmieca folder użytkownika dziesiątkami
    kopii profili (<code>- Copy</code>, zduplikowane preset-y). Wbudowany menedżer pozwala przeglądać wszystkie profile
    maszyn, procesów i filamentów, wyszukiwać duplikaty, tworzyć <strong>automatyczną kopię bezpieczeństwa ZIP</strong>
    całego katalogu Bambu Studio przed zmianami oraz bezpiecznie usuwać zbędne kopie jednym kliknięciem.
  </p>
</section>

<!-- ==================== ROZDZIAŁ 11 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 11 • Zaawansowana Inżynieria G-code</div>
  <h2>G-code Studio: 97 Presetów, 124 Profile Dysz, 27 Filamentów i Narzędzia</h2>

  <h3>11.1 Modyfikator <code>.gcode.3mf</code> / <code>.gcode</code> — 97 Presetów</h3>
  <p>
    Silnik <code>gcode_studio.py</code> otwiera dowolny plik <code>.gcode</code> lub <code>.gcode.3mf</code> (rozpakowuje
    wewnętrzny G-code płyty, modyfikuje go, przelicza MD5 i pakuje z powrotem w 100% poprawny plik dla drukarek Bambu Lab)
    i pozwala łączyć dowolne zestawy spośród <strong>97 gotowych presetów</strong> podzielonych na kategorie:
  </p>
  <table>
    <thead>
      <tr><th>Kategoria Presetów</th><th>Przykłady Działania i Mechanik</th></tr>
    </thead>
    <tbody>
      <tr><td><strong>Szybkość &amp; Start</strong></td><td>Turbo Start (pomijanie zbędnych cyklów rozgrzewania), Szybkie poziomowanie, Zmiana prędkości warstwa-po-warstwie, Tryb Cichy Nocny.</td></tr>
      <tr><td><strong>Oszczędność AMS (Poop Saver)</strong></td><td>Redukcja objętości płukania (Flush Volume), skrócony retract przed cięciem filamentu, oszczędzanie materiału na wieży czyszczącej.</td></tr>
      <tr><td><strong>Z-Offset &amp; Pierwsza Warstwa</strong></td><td>Precyzyjne przesunięcie Z-Offset (<code>G29.1 Z...</code>) dla płyt teksturowanych PEI / Smooth / Cool Plate, wolniejszy kontur 1. warstwy.</td></tr>
      <tr><td><strong>Pauzy i Wstawki (M400 U1 / M600)</strong></td><td>Wstrzyknięcie pauzy na wybranej warstwie pod magnesy neodymowe, nakrętki M3/M4 lub ręczną zmianę koloru bez AMS.</td></tr>
      <tr><td><strong>Soft-Torque Auto-Eject (Farma)</strong></td><td>Automatyczne zsuwanie ostygniętego wydruku ze stołu (seria A1 / CoreXY) z <strong>wbudowanymi blokadami bezpieczeństwa</strong>: obowiązkowe czekanie na ostygnięcie stołu (<code>M190 R30</code>), kontrola wysokości i delikatny moment docisku chroniący głowicę.</td></tr>
      <tr><td><strong>Chłodzenie, Komora i Filtry</strong></td><td>Wstępne nagrzewanie komory (ABS/ASA/PA), wyciszenie wentylatora Aux/Chamber, aktywne dopalanie filtra po wydruku.</td></tr>
      <tr><td><strong>Dźwięki i Melodie (M1006)</strong></td><td><strong>12 gotowych melodii</strong> (Super Mario, Star Wars Imperial March, Tetris, Nokia, Zelda, Pac-Man, Beep cichy itp.) uruchamianych na starcie lub po zakończeniu wydruku przez buzzer drukarki Bambu!</td></tr>
    </tbody>
  </table>

  <h3>11.2 Katalog 124 Profili Dysz i 27 Zestrojonych Filamentów</h3>
  <ul>
    <li><strong>124 Profile Procesów / Dysz (<code>PROCESS_PRESET_SPECS</code>):</strong> obejmują pełny zakres dysz <code>0.2 mm</code>, <code>0.4 mm</code>, <code>0.6 mm</code> i <code>0.8 mm</code> dla wszystkich serii Bambu Lab — w tym niezwykle poszukiwane profile <strong>0.20 mm jakościowe na dyszy 0.6 mm</strong> (szybkość 0.6 mm z estetyką 0.4 mm), profile zoptymalizowane pod wytrzymałość mechaniczną, figurki, litofany oraz tryb wazy.</li>
    <li><strong>27 Zestrojonych Profili Filamentów (<code>FILAMENT_PRESET_SPECS</code>):</strong> gotowe do 1-klik instalacji w Bambu Studio / OrcaSlicer — w tym kompletna rodzina <strong>Bambu TPU 95A HF / 90A / TPU for AMS</strong>, szybkie PLA/PETG, ABS/ASA, PA-CF i PET-CF, z podglądem różnic (porównanie temperatur, retrakcji, chłodzenia i MVS).</li>
  </ul>

  <h3>11.3 Kreator Własnego Profilu Drukarki i Pakiet Narzędzi</h3>
  <ul>
    <li><strong>Kreator Profilu Drukarki (Wizard):</strong> buduje stały profil maszyny z wybranym zestawem modyfikacji Start/End G-code, melodią końcową i Z-offsetem, gotowy do jednorazowego zainstalowania w Bambu Studio.</li>
    <li><strong>Generator Wieży Temperatur (Temp Tower):</strong> tworzy gotowy test temperaturowy dla PLA / PETG / ABS / ASA / TPU / PA z automatycznymi zmianami temperatury co segment.</li>
    <li><strong>Rentgen <code>.3mf</code> (X-Ray) i G-code Diff:</strong> prześwietla strukturę dowolnego <code>.3mf</code> (wszystkie obiekty, płyty, czasy, gramy, użyte komendy G-code, potencjalne pułapki) oraz porównuje linia-po-linii plik oryginalny ze zmodyfikowanym (Diff).</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 12 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 12 • Wiedza i Inżynieria Warsztatu</div>
  <h2>6 Kalkulatorów Warsztatowych, 52 Ściągawki i Print Doctor (12 Wad)</h2>

  <h3>12.1 Sześć Wbudowanych Kalkulatorów Inżynierskich</h3>
  <table>
    <thead>
      <tr><th>Kalkulator</th><th>Zastosowanie i Metody Obliczeniowe</th></tr>
    </thead>
    <tbody>
      <tr><td><strong>1. Kalkulator Flow Ratio</strong></td><td>Obsługuje wszystkie 3 metody kalibracji: <strong>Płytki Bambu/Orca Pass 1 &amp; Pass 2</strong> (<code>Nowy = Stary × (100 + korekta) / 100</code>), metodę <strong>YOLO</strong> (<code>Nowy = Stary + korekta</code>) oraz pomiar ścianki <strong>suwmiarką</strong> (<code>Nowy = Stary × oczekiwana / zmierzona</code>). Posiada przycisk <strong>💾 Zapisz bezpośrednio na wybranej szpuli</strong>!</td></tr>
      <tr><td><strong>2. Max Volumetric Speed</strong></td><td>Wylicza bezpieczny przepływ hotendu <code>MVS (mm³/s) = szerokość_linii × wysokość_warstwy × prędkość</code> oraz maksymalną prędkość druku dla danego limitu MVS filamentu.</td></tr>
      <tr><td><strong>3. Dobór Warstwy pod Dyszę</strong></td><td>Dla dysz <code>0.2 / 0.4 / 0.6 / 0.8 mm</code> wylicza minimalną, optymalną i maksymalną wysokość warstwy (20%–75% średnicy dyszy) oraz rekomendowane szerokości linii ścian i wypełnienia.</td></tr>
      <tr><td><strong>4. Śruby &amp; Inserty (M2–M6)</strong></td><td>Gotowa tabela wymiarów otworów przelotowych, gwintowanych bezpośrednio w plastiku oraz otworów pod mosiężne inserty wtapiane na gorąco (Heat-Set Inserts M2, M2.5, M3, M4, M5, M6) z uwzględnieniem skurczu materiału.</td></tr>
      <tr><td><strong>5. Symulator Odpadu AMS</strong></td><td>Wylicza realny koszt odpadu (Poop / Purge) na pojedynczym modelu vs zapełnieniu całego stołu kopiami (pokazuje jak bardzo spada koszt odpadu na 1 sztukę przy druku seryjnym!).</td></tr>
      <tr><td><strong>6. Porównywarka Materiałów</strong></td><td>Zestawienie „obok siebie” dla PLA, PLA+, PETG, ABS, ASA, TPU, PA-CF, PC: wytrzymałość mechaniczna, odporność termiczna (HDT), odporność UV, łatwość druku, wymóg komory/suszenia i zalecane płyty PEI.</td></tr>
    </tbody>
  </table>

  <h3>12.2 52 Ściągawki Bambu Studio / OrcaSlicer i Print Doctor (12 Wad)</h3>
  <ul>
    <li><strong>52 Praktyczne Ściągawki (Cheat Sheets):</strong> natychmiastowa wyszukiwarka sprawdzonych ustawień w slicerze: podpory drzewiaste (Tree Supports), szwy (Scarf Seam), mosty, nawisy, wydruki wodoodporne, sztywne części mechaniczne, giętkie TPU, przezroczysty PETG, prasowanie górnej warstwy (Ironing), precyzja wymiarowa (XY Hole Compensation), redukcja nitkowania i wiele innych.</li>
    <li><strong>Print Doctor — Diagnostyka 12 Wad Wydruku:</strong> interaktywny przewodnik dla najczęstszych problemów (nitkowanie/stringing, odklejanie/warping, zła pierwsza warstwa, dziury/under-extrusion, nadlewki/over-extrusion, prążki Z-wobble, przesunięcie warstw, pękające warstwy, słabe mosty, brzydki szew, zatykanie dyszy, efekt słoniowej stopy) z dokładnymi krokami naprawy i konkretnymi parametrami w Bambu Studio / OrcaSlicer.</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 13 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 13 • Inspiracje i Wyszukiwanie</div>
  <h2>6-Silnikowa Mega-Wyszukiwarka Modeli 3D, Dla Ciebie i Radar Trendów</h2>

  <ul>
    <li><strong>Równoległa Mega-Wyszukiwarka (6 platform w 1 oknie):</strong> przeszukuje jednocześnie <strong>MakerWorld</strong>, <strong>Printables</strong>, <strong>Thangs</strong>, <strong>Thingiverse</strong>, <strong>MyMiniFactory</strong> oraz <strong>Cults3D</strong> z inteligentnym sortowaniem (<code>smart</code>, popularność, nowości).</li>
    <li><strong>Dwujęzyczne Wyszukiwanie PL ↔ EN:</strong> wpisz po polsku np. <em>„uchwyt na słuchawki”</em> lub <em>„organizer na biurko”</em> — gdy opcja <code>search_bilingual_enabled</code> jest włączona, SpoolPilot automatycznie tłumaczy frazę na angielski w tle, dzięki czemu znajdujesz 10× więcej trafnych modeli na MakerWorld i Printables!</li>
    <li><strong>Import Bezpośredni z URL i Zakładki:</strong> wklej link do dowolnego modelu z internetu, aby zapisać go jako zakładkę (<strong>⭐ Zapisane modele</strong>) albo od razu pobrać pliki <code>.3mf</code>/<code>.stl</code> do lokalnej Biblioteki.</li>
    <li><strong>Spersonalizowane Propozycje Dla Ciebie (200+ pomysłów):</strong> silnik rekomendacji (<code>recommendation_engine.py</code>) analizuje Twoją historię wydruków, ulubione kategorie oraz <strong>posiadane w magazynie materiały i kolory</strong> (np. jeśli masz zielony PETG lub resztkę 30 g PLA, podpowiada pasujące projekty!).</li>
    <li><strong>Radar Trendów 3D &amp; 260 Blueprintów (<code>inspiration_hub.py</code>, <code>categories_catalog.py</code>):</strong> uporządkowany katalog aktualnych trendów, konkursów i 260 sprawdzonych pomysłów na praktyczne i sprzedażowe wydruki 3D (organizacja domu, Gridfinity, Multiboard, akcesoria do drukarek, gadżety biurowe, prezenty, warsztat).</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 14 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 14 • Wizja AI i Automatyka Zasilania</div>
  <h2>Kamera na Żywo, AI Spaghetti Guard i Smart-Gniazdko Wi-Fi</h2>

  <h3>14.1 Podgląd Kamery na Żywo (<code>camera_stream.py</code>)</h3>
  <p>
    SpoolPilot posiada natywny dekoder strumieni wideo dla wszystkich obsługiwanych drukarek: protokół <strong>Bambu TLS 6000</strong>
    (A1 Mini, A1, P1P, P1S), <strong>RTSPS</strong> (X1C, X1E, H2D, H2C) oraz standardowy <strong>HTTP MJPEG / Snapshot</strong>
    (Klipper/Crowsnest, PrusaLink, OctoPrint, Elegoo). Klatki udostępniane są na Pulpicie PC oraz przesyłane płynnie do aplikacji Android.
  </p>

  <h3>14.2 Dwustopniowy AI Spaghetti &amp; Blob Guard (<code>ai_guard.py</code>)</h3>
  <ol>
    <li><strong>Lokalny Detektor CV v2 (0 zł, bez chmury):</strong> cyklicznie analizuje klatki z kamery pod kątem nagłych anomalii krawędzi, chaotycznych nitek (spaghetti), oderwania wydruku od stołu oraz narastającego bloba na dyszy.</li>
    <li><strong>Weryfikacja Gemini Vision AI (opcjonalny klucz API):</strong> gdy podasz klucz Gemini API w <em>Ustawienia → AI i Smart Plug</em>, podejrzana klatka jest natychmiast weryfikowana przez model wizyjny z oceną pewności (confidence %) i czytelnym uzasadnieniem po polsku.</li>
    <li><strong>Reakcja i Auto-Pauza:</strong> w przypadku wykrycia awarii SpoolPilot zapisuje zrzut dowodowy w dzienniku AI, wysyła pilny alert (Windows + Android + Discord/Telegram), a przy włączonym <code>ai_guard_auto_pause</code> <strong>samoczynnie pauzuje drukarkę</strong>, ratując hotend i setki gramów filamentu!</li>
  </ol>

  <h3>14.3 Smart-Gniazdko Wi-Fi i Bezpieczny Nocny Auto-Off (<code>smart_plug.py</code>)</h3>
  <ul>
    <li><strong>Obsługiwane gniazdka:</strong> <strong>Shelly</strong> (Gen 1/2/3 lokalny HTTP), <strong>Tasmota</strong>, <strong>Home Assistant</strong> (REST Webhook/Token) oraz ogólne gniazdka HTTP. Wyświetla bieżący pobór mocy (W) i stan przekaźnika.</li>
    <li><strong>Bezpieczny Nocny Auto-Off (Ochrona przed heat-creep!):</strong> SpoolPilot <strong>NIGDY</strong> nie odcina zasilania na gorącej dyszy! Po zakończeniu wydruku (lub całej kolejki) czeka cierpliwie, aż temperatura dyszy spadnie poniżej progu bezpieczeństwa (domyślnie <code>smart_plug_off_nozzle_c = 50°C</code>), a stół ostygnie (np. <code>&lt;35°C</code>), dopiero potem wyłącza gniazdko i wysyła potwierdzenie.</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 15 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 15 • Biznes, Serwis i Motywacja</div>
  <h2>Finanse, Wycena, Zlecenia (ROI), Serwis, Analityka i Grywalizacja RPG</h2>

  <h3>15.1 Kalkulator Wyceny Wydruku 3D i Taryfa Nocna G12</h3>
  <p>
    Dostępny z dowolnego wydruku, pliku <code>.3mf</code> lub Omniboxa (<code>Ctrl+K → Wycena</code>). Oblicza kompletny koszt
    własny i sugerowaną cenę sprzedaży dla klienta z dokładnością do grosza (obsługa walut PLN, EUR, USD, GBP, CZK):
  </p>
  <div class="formula">
    <span class="hl">Koszt całkowity =</span> (gramy / 1000 × cena_za_kg) + (kWh × stawka_prądu_dzienna_lub_nocna_G12)<br/>
    &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;+ (czas_h × amortyzacja_maszyny_zł_h) + (czas_pracy_h × stawka_robocizny_zł_h) + dodatki<br/>
    <span class="hl">Cena dla klienta =</span> Koszt całkowity × (1 + marża_%)
  </div>

  <h3>15.2 Zlecenia Klientów &amp; Zwrot Kosztu Drukarki (ROI %)</h3>
  <p>
    W zakładce <strong>🛠️ Serwis i Finanse → 💼 Zlecenia</strong> prowadzisz pełną ewidencję zamówień (klient, status:
    <em>Wycena / W druku / Gotowe / Wysłane / Opłacone</em>, koszt produkcji, przychód i czysty zysk). Pasek <strong>ROI %</strong>
    na żywo porównuje skumulowany czysty zysk z ceną zakupu drukarki (<code>printer_purchase_price_pln</code>), pokazując
    dokładnie, w ilu procentach drukarka już na siebie zarobiła!
  </p>

  <h3>15.3 Harmonogram Serwisowy, Zaawansowana Analityka i System RPG</h3>
  <ul>
    <li><strong>Harmonogram Serwisowy (Maintenance):</strong> śledzi interwały przeglądów w oparciu o realne motogodziny każdej drukarki (smarowanie prowadnic i śruby osi Z, czyszczenie prętów karbonowych, naciąg pasków, przegląd rurek PTFE, czyszczenie ekstrudera i wymiana dyszy). 1-klik <em>Wykonano serwis</em> zeruje licznik i zapisuje datę w dzienniku.</li>
    <li><strong>Zaawansowana Analityka:</strong> interaktywne wykresy miesięcznego zużycia (g i zł), <strong>Heatmapa aktywności drukowania</strong> (kalendarz 365 dni), ranking najpopularniejszych marek, materiałów i kolorów, pełna wycena bieżącego magazynu szpul, rekordy życiowe (najdłuższy/najcięższy wydruk) oraz prognoza zużycia.</li>
    <li><strong>Grywalizacja 3D Printing RPG (<code>rpg_catalog.py</code>):</strong> za każdy zakończony wydruk, suszenie, kalibrację i serwis zdobywasz punkty <strong>XP</strong>, awansujesz na kolejne poziomy, wykonujesz cotygodniowe <strong>Questy i Bossy</strong>, rozwijasz drzewka umiejętności (Inżynier, Alchemik Materiałów, Mistrz Produkcji) i odblokowujesz kolekcjonerskie odznaki. Moduł można w każdej chwili włączyć lub wyłączyć w Ustawieniach (<code>gamification_enabled</code>).</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 16 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 16 • Ekosystem, Automatyzacja i Bezpieczeństwo</div>
  <h2>Omnibox (Ctrl+K), Parowanie Android, Stream Deck, Backup i Bezpieczeństwo</h2>

  <h3>16.1 Globalna Wyszukiwarka Omnibox (<code>Ctrl+K</code>) i Mapa Funkcji</h3>
  <p>
    Naciśnij <code>Ctrl+K</code> w dowolnym miejscu aplikacji (lub kliknij pasek wyszukiwania w nagłówku), aby natychmiast
    przeszukiwać <strong>63 wbudowane funkcje</strong> (np. wpisz <em>„suszarka”</em>, <em>„0g”</em>, <em>„flow”</em>,
    <em>„duplikaty”</em>, <em>„pdf”</em>, <em>„wycena”</em>), a jednocześnie wszystkie Twoje <strong>szpule, wydruki
    i modele 3D</strong>. Przycisk <strong>🗺️ Wszystkie funkcje</strong> w dolnej części paska bocznego wyświetla pełną
    katalogową mapę modułów, a przycisk <strong>📘 Instrukcja PDF</strong> otwiera niniejszy podręcznik prosto w przeglądarce
    (<code>/docs/manual.pdf</code>).
  </p>

  <h3>16.2 Parowanie Aplikacji Android przez Kod QR i Synchronizacja</h3>
  <ul>
    <li><strong>Parowanie 1 skanem:</strong> w <em>Ustawienia → Slicery i Telefon</em> kliknij <strong>📱 Sparuj telefon (QR)</strong>. SpoolPilot wyświetla kod QR zawierający adres IP serwera PC w LAN oraz bezpieczny token synchronizacji.</li>
    <li><strong>Pełny Bundle Synchronizacyjny (<code>/api/mobile/bundle</code>):</strong> telefon pobiera całą flotę drukarek, magazyn szpul, sloty AMS (wraz z aktywnymi <strong>Dryer Feed Bypass</strong> i grupami <code>filam_bak</code>!), historię wydruków, kolejkę, bibliotekę modeli, zakupy, suszenie, serwis i statystyki.</li>
    <li><strong>Tryb Podwójny na Androidzie:</strong> w zasięgu PC steruje wszystkim przez serwer PC; poza domem lub przy wyłączonym komputerze płynnie przełącza się na <strong>Direct LAN MQTT / Tailscale VPN / Bambu Cloud</strong> — w tym obsługuje Wirtualny RFID, Smart Auto-Refill i Dryer Feed Bypass bezpośrednio!</li>
  </ul>

  <h3>16.3 Elgato Stream Deck, Powiadomienia, Kopie Zapasowe i Bezpieczeństwo</h3>
  <div class="two-col">
    <div class="mini-card">
      <strong>🎛️ Wtyczka Elgato Stream Deck</strong>
      Gotowy plugin <code>com.spoolpilot.sdPlugin</code> z fizycznymi przyciskami statusu na żywo (postęp %, temperatury, światło komory, pauza/wznów, szybkie chłodzenie stołu, podgląd aktywnego slotu AMS).
    </div>
    <div class="mini-card">
      <strong>🔔 Powiadomienia i Cisza Nocna</strong>
      Powiadomienia Windows Toast, centrum powiadomień w aplikacji oraz webhooki <strong>Discord / Telegram / Pushover / Ntfy</strong> (start/koniec druku, błąd HMS, niski stan szpuli, ostygnięty stół, alert AI). <strong>Cisza nocna</strong> (np. 22:00–07:00) wycisza niekrytyczne powiadomienia.
    </div>
  </div>
  <ul>
    <li><strong>Automatyczne Kopie Zapasowe (<code>backup_sync.py</code>):</strong> automatyczny backup bazy SQLite i ustawień po każdym zakończonym wydruku (<code>backup_after_print</code>), eksport pełnego archiwum JSON/DB oraz 1-klik <em>Przywróć z kopii</em>.</li>
    <li><strong>6 Języków Interfejsu:</strong> pełne tłumaczenie dynamiczne na <strong>Polski (PL)</strong>, <strong>Angielski (EN)</strong>, <strong>Niemiecki (DE)</strong>, <strong>Hiszpański (ES)</strong>, <strong>Francuski (FR)</strong> oraz <strong>Czeski (CS)</strong>.</li>
    <li><strong>Prywatność i Bezpieczeństwo Lokalne:</strong> 100% Twojej bazy szpul, historii wydruków, kodów dostępu drukarek (Access Code), kluczy API i nagrań kamery pozostaje <strong>wyłącznie lokalnie na Twoim komputerze</strong> — bez żadnej telemetrii i bez wysyłania danych na obce serwery.</li>
  </ul>

  <div class="callout orange" style="margin-top:12px">
    <div class="callout-title">⚡ Skróty Klawiszowe i Szybki Start (Ściąga na Biurko)</div>
    <p style="margin:0">
      <code>Ctrl + K</code> — Globalny Omnibox (wszystkie funkcje + szpule + wydruki + modele) &nbsp;•&nbsp;
      <code>🔌 na kafelku slotu</code> — Podawanie z Suszarki na wlot AMS (Bypass) &nbsp;•&nbsp;
      <code>📡 na kafelku slotu</code> — 1-Klik Wirtualny RFID + K-factor &nbsp;•&nbsp;
      <code>⚖️ / klik na gramy</code> — Szybka korekta wagi szpuli &nbsp;•&nbsp;
      <code>🔀 Zmiana koloru AMS</code> — 1-Klik Smart 0 g Auto-Refill + Spool-Finisher 3MF &nbsp;•&nbsp;
      <code>📘 Instrukcja PDF</code> — Dostępna zawsze offline po polsku (<code>/docs/manual_pl.pdf</code>) i angielsku (<code>/docs/manual_en.pdf</code>).
    </p>
  </div>
</section>

<!-- ==================== ROZDZIAŁ 17 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 17 • G-code Studio v8.4.7 Power Suite &amp; Chłodzenie</div>
  <h2>G-code Studio v8.4.7: Wieże, X-Ray, Zdarzenia, RTTTL, Makra i Chłodzenie Stołu</h2>

  <h3>17.1 Jak działa „Keep Cooling Fan ON Until Bed Cools” (Ustawienia LAN MQTT), Chłodzenie w G-code Studio, Tryb Hybrydowy i Chłodzenie Pasywne na A1/A1 mini?</h3>
  <p>
    W SpoolPilot istnieją <strong>dwa uzupełniające się tryby chłodzenia stołu — i w v8.4.7 możesz włączyć OBA JEDNOCZEŚNIE (❄️⚡ Tryb Hybrydowy)</strong>! Żaden z nich nigdy nie używa niebezpiecznej komendy <code>M190 R</code> (która w firmware Bambu Lab wywołuje błąd HMS):
  </p>
  <div class="two-col">
    <div class="mini-card">
      <strong>1) Tryb G-code (Autonomiczny / Cloud-Safe / Offline)</strong>
      W <em>G-code Studio → Kreator</em> zaznaczenie <code>wait_bed_cool</code> wstrzykuje do <code>machine_end_gcode</code> bezpieczną sekwencję czasową: <code>M140 S0</code>, <code>M104 S0</code>, podniesienie Z +15 mm, najazd nad środek modelu (+10 mm), nadmuch <code>M106 P1 S255</code> przez dobrany czas <code>G4 S...</code> (90 s – 420 s lub własny), a na końcu <code>M106 P1 S0</code> i bezpieczne parkowanie. <strong>Działa w 100% autonomicznie nawet w Cloud-Safe i gdy PC oraz telefon są wyłączone!</strong>
    </div>
    <div class="mini-card">
      <strong>2) Tryb Na Żywo LAN MQTT (Ustawienia „Keep cooling fan ON until bed cools” / Kreator <code>cool_park_center</code>)</strong>
      Działa po sieci <strong>LAN MQTT (Developer Mode)</strong> z prawdziwym termistorem stołu: SpoolPilot odczytuje realną temperaturę płyty co sekundę i gasi wentylatory, parkuje głowicę, wyłącza silniki (<code>M18</code>) oraz wysyła alert dokładnie przy progu <code>bed_cooled_temp_c</code> (np. 35°C).
    </div>
  </div>
  <div class="mini-card" style="margin-top:8px">
    <strong>3) ❄️⚡ Tryb Hybrydowy (Oba włączone jednocześnie w Kreatorze!) &amp; Wyjaśnienie „Cichego chłodzenia pasywnego” na A1 / A1 mini</strong><br/>
    • <strong>Włącz oba naraz (<code>⚡ Włącz oba (Hybryda)</code>):</strong> gdy drukarka działa w <strong>Cloud-Safe lub PC jest wyłączony</strong>, wykonuje pełną czasówkę G-code nad wydrukiem i parkuje bezpiecznie (zero błędów HMS!). Gdy działa w <strong>Pełnym LAN (Developer Mode) + PC ON</strong> i po czasówce G-code stół ma jeszcze np. 41°C &gt; 35°C, SpoolPilot LAN MQTT płynnie wraca nad środek stołu (+10 mm), dogasza omiataniem do <strong>dokładnych 35°C z termistora</strong>, parkuje i powiadamia!<br/>
    • <strong>Skąd „ciche chłodzenie pasywne” na A1 / A1 mini?</strong> A1 i A1 mini nie mają bocznego wentylatora Aux (<code>P2</code>) ani komory (<code>P3</code>) — mają tylko wentylator <code>P1</code> na samej głowicy. Dlatego przechodzą na ciche chłodzenie pasywne (naturalne stygnięcie + powiadomienie z termistora) <strong>wyłącznie</strong> w dwóch sytuacjach: (a) gdy bardzo wysoki model dotyka sufitu (<code>&gt;175 mm</code> A1 mini / <code>&gt;251 mm</code> A1) i głowica musi zaparkować nad czyścikiem z boku (włączony P1 wyłby bez sensu w pusty czyścik!), albo (b) gdy w trybie Cloud-Safe firmware blokuje komendę MQTT <code>M106</code> (ale chłodzenie zaszyte w G-code działa wtedy normalnie nad wydrukiem!).
  </div>

  <h3>17.2 Co działa w jakim trybie? (🛡️ Cloud-Safe vs 🔓 Pełny LAN Developer Mode vs 📴 Offline)</h3>
  <p>Na pasku Live na PC i Androidzie widnieje klikalna odznaka aktualnego trybu (<code>🛡️ Cloud-Safe</code> / <code>⚠️ Auto Nowy FW</code> / <code>🔓 Pełny LAN Developer Mode</code> / <code>✅ Auto LAN</code>) wraz z pełną tabelą funkcji w Ustawieniach:</p>
  <ul>
    <li><strong>Działa ZAWSZE (Cloud-Safe + LAN Dev + 100% bez błędów):</strong> Telemetria Live, temperatury, warstwy, Oś zmian koloru AMS, Licznik gramów, Historia, Magazyn, <strong>💡 Światło LED komory/głowicy (<code>ledctrl</code>)</strong>, Kamera + alerty AI Guard, <strong>całe G-code Studio (124 profile Anti-Knock + 27 filamentów + Kreator + Chłodzenie G-code)</strong>, Spool-Finisher <code>.3mf</code>, Podajnik Suszarki, Smart Plug, 111/111 ustawień na PC i Androidzie, Kopie zapasowe, Wycena i Powiadomienia.</li>
    <li><strong>Wymaga 🔓 Pełnego LAN (Developer Mode na ekranie drukarki):</strong> zdalne Pauza/Stop/Prędkość, ręczny ruch osi, ręczny nawiew MQTT (<code>M106</code>), dogaszanie stołu MQTT do dokładnej °C, auto-pauza AI Guard oraz 1-klikowe komendy MQTT AMS Auto-Refill (w Cloud-Safe zastępowane przez 1-tap Bambu Handy oraz Spool-Finisher <code>.3mf</code>).</li>
  </ul>

  <h3>17.3 Kompletny Pakiet Narzędzi G-code Studio v8.4.7 (98 Presetów • 124 Profile Dyszy • 27 Filamentów)</h3>
  <ul>
    <li><strong>Pakiet Wież Kalibracyjnych (PA K / Flow / Prędkość / Wentylator + Temp):</strong> generuje gotowe wieże kalibracyjne z tabelą linijki Z (mm → wartość komendy) bezpośrednio dla projektów <code>.3mf</code>, pociętych <code>.gcode.3mf</code> oraz surowych <code>.gcode</code> (<code>M900 K</code>, <code>M221 S</code>, <code>M220 S</code>, <code>M106 P1</code>, <code>M104 S</code>).</li>
    <li><strong>Inspektor Warstw X-Ray &amp; Audyt 10 Reguł Bezpieczeństwa:</strong> analizuje pocięty plik warstwa po warstwie, rysuje 4 wykresy SVG (temperatura dyszy, stołu, wentylator %, prędkość %), wypisuje listę pauz/zmian narzędzi i weryfikuje 10 reguł sprzętowych (brak <code>M190 R</code>, parzystość bloków <code>M622</code>/<code>M623</code> i <code>M620</code>/<code>M621</code>, włączenie siatki stołu, brak nierozwiniętych zmiennych slicera, granice pola roboczego, zimna ekstruzja, ekstremalna retrakcja, limity temperatur i prędkości).</li>
    <li><strong>Planer Zdarzeń Wielowarstwowych:</strong> pozwala zaplanować wiele niezależnych zdarzeń na konkretnych numerach warstw (<code>Layer #</code>, automatycznie przeliczane na 0-indeksowane <code>layer_num</code> w Bambu Studio) lub wysokościach <code>Z mm</code>: pauza na magnes/nakrętkę (<code>M400 U1</code>), zmiana koloru (<code>M600</code>), sygnał (<code>M1006</code>), zmiana temperatury dyszy/stołu, prędkości lub wentylatora — dla <code>.3mf</code>, <code>.gcode.3mf</code> oraz <code>.gcode</code>.</li>
    <li><strong>Kompozytor Melodii M1006 &amp; Importer RTTTL + Wyślij do Kreatora:</strong> zamienia dowolny dzwonek RTTTL na autentyczny 3-głosowy kod Bambu Lab (<code>M17</code> / <code>M400 S1</code> / <code>M1006</code>) z odsłuchem Web Audio (100% offline również na Androidzie) oraz 1-klik <strong>🧙 Wyślij do Kreatora (End G-code)</strong>.</li>
    <li><strong>Generator Makr Serwisowych G-code (100% Offline, PC + Android):</strong> gotowe bezpieczne makra z kopiowaniem i pobieraniem <code>.gcode</code>: <strong>🧊 Cold-Pull</strong> (czyszczenie dyszy bez <code>M190 R</code>), <strong>🔥 Heat-Soak</strong> (wygrzewanie stołu i komory), <strong>🔧 Wymiana/dokręcanie dyszy</strong> oraz <strong>🎨 Płukanie koloru</strong> (bezpieczne segmenty <code>≤25 mm</code> w <code>M83</code>).</li>
    <li><strong>Menedżer Profili &amp; Porównywarka 2 Profili JSON (<code>⚖️ Porównaj 2</code>):</strong> zaznacz dowolne 2 profile w Menedżerze na PC, aby zobaczyć obok siebie wszystkie różniące się parametry JSON, plus Live Diff vs fabryczny Bambu w Kreatorze (PC i Android) oraz przeszukiwalną <strong>Ściągawkę G-code Bambu Lab offline</strong>.</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 18 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 18 • Oś Czasu Kolorów, Podpory Drzewiaste i 53 Poradniki</div>
  <h2>Oś Czasu Zmian Koloru AMS, 53 Poradniki i Naprawa Łamania Podpór Drzewiastych</h2>

  <h3>18.1 Oś Czasu Zmiany Koloru AMS (<code>next_color_change</code>) — PC &amp; Android</h3>
  <p>
    Podczas każdego druku wielokolorowego z AMS SpoolPilot analizuje pocięty plik <code>.3mf</code> (znaczniki <code>M73 R</code> i komendy narzędzi <code>T0–T15</code>), mapuje sloty projektu na fizyczne gniazda AMS (<code>A1–D4</code>), automatycznie scala kolejne zamiany zmapowane na tę samą fizyczną szpulę i na żywo wyświetla na pasku wydruku:
  </p>
  <ul>
    <li><strong>Kolorowy pasek segmentów:</strong> wizualna oś całego wydruku z zaznaczonym bieżącym postępem oraz dokładnym zegarem następnej zmiany (np. <em>Następna zmiana: 14:22 (za 18 min) → Slot A3 • warstwa 48 • zostało 6/12</em>).</li>
    <li><strong>Skalowanie tempa na żywo:</strong> jeśli włączysz tryb <em>Silent (50%)</em>, <em>Sport (124%)</em> lub <em>Ludicrous (166%)</em>, zegar odliczania dynamicznie koryguje się o rzeczywisty współczynnik tempa drukarki, a długie wydruki (&gt;300 zmian koloru) stosują przesuwne okno, dzięki czemu kolejne zmiany są zawsze widoczne aż do ostatniej warstwy.</li>
    <li><strong>Rozwijana lista wszystkich nadchodzących zmian:</strong> po kliknięciu rozwiniesz harmonogram kolejnych zmian z godziną, czasem „za ile”, numerem warstwy, nazwą i kolorem docelowej szpuli — działa zarówno na PC, jak i na Androidzie (wraz z pamięcią podręczną offline).</li>
  </ul>

  <h3>18.2 Profile „🌲 Tree Support Anti-Knock” i Poradnik Naprawy Łamania Podpór Drzewiastych</h3>
  <p>
    Łamanie i przewracanie podpór drzewiastych (szczególnie na drukarkach z ruchomym stołem Y, jak Bambu Lab A1 / A1 mini) w 95% przypadków wynika z kombinacji: kolizyjnego wypełnienia (<em>Grid/Cubic</em>), 1 cienkiej ścianki podpory, braku szerokiego kołnierza Brim oraz zbyt szybkich ruchów jałowych bez Z-Hop. SpoolPilot v8.4.7 rozwiązuje ten problem na trzech poziomach:
  </p>
  <ul>
    <li><strong>Pełnopredkościowa ochrona „🌲 Anti-Knock” wbudowana we WSZYSTKIE 124 profile dysz (0% zwalniania!) + 27 profili filamentów:</strong> Zamiast tworzyć osobne wolne profile, absolutnie każdy z 119 niewazowych profili procesowych (dysze 0.2 / 0.4 / 0.6 / 0.8 mm) ma teraz fabrycznie wbudowany pakiet <strong>Tree Strong</strong>, <strong>2 ścianki gałęzi</strong> (<code>tree_support_wall_count=2</code>), średnicę gałęzi dopasowaną do dyszy (2 / 2.8–3 / 3.5 / 4 mm), kąt rozszerzania 6°, szeroki <strong>Tree Brim 6–8 mm</strong>, bezkolizyjne wypełnienie (<strong>Gyroid / Cross Hatch</strong>), omijanie ścian (<code>reduce_crossing_wall=1</code>) oraz czyste odrywanie (2 warstwy interfejsu + <code>Top Z-dist</code>) — przy zachowaniu <strong>100% pełnej prędkości i przyspieszeń</strong>! Dodatkowo wszystkie 27 profili filamentów mają wbudowany <code>Spiral Lift Z-Hop 0.5–0.6 mm</code> (lub <code>Slope Lift 0.4 mm</code> dla miękkiego TPU).</li>
    <li><strong>Preset 1-Klik <code>🌲 Podpory Drzewiaste Anty-Łamanie (Pełna Prędkość)</code>:</strong> dostępny w zakładce <em>G-code Studio → Presety</em> — jednym kliknięciem nakłada pełnopredkościowy pakiet Anti-Knock + <code>Spiral Lift Z-Hop 0.6 mm</code> na dowolny pobrany plik <code>.3mf</code> (np. z MakerWorld), bez spowalniania druku.</li>
    <li><strong>Widoczny na żywo Tryb Połączenia MQTT (PC &amp; Android):</strong> na głównym pasku Live obu aplikacji widnieje klikalna odznaka aktualnego trybu (<code>🛡️ Cloud-Safe (LED + Odczyt)</code> / <code>🔓 Pełny LAN (Developer Mode)</code> / <code>✅ Auto LAN</code>). Ponadto gdy włączysz jednocześnie chłodzenie czasowe w G-code Studio i opcję <code>Keep cooling fan ON until bed cools</code> w Ustawieniach, SpoolPilot automatycznie wykrywa zakończone chłodzenie z G-code i nie uruchamia zbędnie wentylatora P1 nad czyścikiem.</li>
    <li><strong>Poradnik #53 + Print Doctor #13 (PC &amp; Android, PL + EN):</strong> w zakładce <em>Strefa 3D → Poradniki (53 kategorie)</em> oraz w interaktywnym <em>Print Doctorze</em> znajdziesz kompletną 9-punktową listę kontrolną dla PLA, PETG, ABS/ASA, TPU i CF/GF (mycie PEI płynem, orientacja wzdłuż osi Y, wyłączenie AUX, suszenie szpuli).</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 19 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 19 • Ustawienia v8.4, Motywy i 4 Scenariusze Pracy PC/Android</div>
  <h2>Pełne Ustawienia Warsztatowe, Motywy i Synchronizacja PC ↔ Android (ON/OFF)</h2>

  <h3>19.1 Jak działa SpoolPilot we wszystkich 4 konfiguracjach zasilania (Zero Podwójnego Odejmowania!)</h3>
  <table>
    <thead><tr><th>Konfiguracja</th><th>Jak przebiega wydruk i zapis danych</th><th>Gwarancja spójności</th></tr></thead>
    <tbody>
      <tr><td><strong>PC WŁĄCZONY + Android WŁĄCZONY</strong></td><td>PC zbiera telemetrię LAN MQTT + FTPS <code>.3mf</code>, liczy dokładne gramy i oś zmian koloru, a Android pobiera aktualny stan i historię po LAN.</td><td>Jednorazowe odjęcie ze szpuli, pełna synchronizacja 2-stronna.</td></tr>
      <tr><td><strong>PC WYŁĄCZONY + Android WŁĄCZONY</strong></td><td>Android łączy się bezpośrednio z drukarką (Direct LAN MQTT) lub Bambu Cloud, pokazuje postęp, widżety i obsługuje suszarkę/RFID offline.</td><td>Po włączeniu PC synchronizacja Cloud + telefonu scala historię bez duplikatów (Zero-Double-Deduction).</td></tr>
      <tr><td><strong>PC WŁĄCZONY + Android WYŁĄCZONY</strong></td><td>PC działa w zasobniku Windows: odejmuje filament, archiwizuje pustą szpulę, wyłącza Smart Plug (Night Auto-Off), wysyła push <code>ntfy.sh</code>/Discord, zlicza mycie PEI i godziny serwisu.</td><td>Gdy otworzysz Androida później, pobiera gotowy spójny stan z <code>/api/mobile/bundle</code>.</td></tr>
      <tr><td><strong>PC WYŁĄCZONY + Android WYŁĄCZONY</strong></td><td>Drukarka drukuje samodzielnie z karty SD / Bambu Handy / Cloud.</td><td>Po uruchomieniu PC lub Androida mechanizm <strong>Cloud Catch-Up</strong> wykrywa przegapione zadania po <code>task_id</code>, dopisuje je do historii, odejmuje filament raz i aktualizuje motogodziny!</td></tr>
    </tbody>
  </table>

  <h3>19.2 Komplet Ustawień Warsztatowych v8.4.7 (Windows PC + Android)</h3>
  <ul>
    <li><strong>Motywy i Gęstość Interfejsu:</strong> <em>Ciemny Grafit (Dark Slate)</em>, <em>OLED Czysta Czerń (Pure Black)</em> oraz wysokokontrastowy <em>Jasny Warsztat (Workshop Light)</em> + tryb gęstości <em>Komfortowy / Kompaktowy</em> i przełącznik jednostek <strong>°C / °F</strong> działający na żywo na temperaturach dyszy, stołu, komory, AMS i chłodzenia PEI.</li>
    <li><strong>Inteligentne Alerty i Automatyka:</strong> alert wysokiej wilgotności AMS (<code>notify_ams_humidity</code> + próg <code>ams_humidity_alert_pct</code> z 6h cooldownem i 5% histerezy, z pominięciem otwartego AMS Lite), przypomnienie o myciu płyty PEI co N wydruków (<code>pei_wash_interval_prints</code>), przypomnienia konserwacyjne z wyprzedzeniem godzinowym (<code>maintenance_warn_before_hours</code> + dzienne powiadomienie), auto-archiwizacja pustych szpul (<code>auto_archive_empty_g</code>), zapisane domyślne stawki Kalkulatora Wycen i nowej szpuli (tara/średnica).</li>
    <li><strong>Skaner Etykiet AI (Gemini), Spoolman, Smart Plugi &amp; Auto-Updater:</strong> fotografowanie etykiety szpuli (Gemini Vision na PC i 4G/5G), 1-klik import z serwera Spoolman, pełna obsługa gniazdek <strong>Shelly / Tasmota / TP-Link Kasa &amp; Tapo / Tuya / Home Assistant</strong> z ochroną przed błędnymi odczytami <code>NaN</code>, 4 widżety ekranu głównego Androida oraz 1-klik <strong>GitHub Auto-Updater</strong>.</li>
    <li><strong>Precyzyjne Liczenie Filamentu v2 (Zero Podwójnego Liczenia):</strong> dynamiczny narzut startowy z G-code przed 1. warstwą + detekcja <code>M983</code> / <code>stg_cur == 8</code> (zamiast stałego 1,5 g — nigdy oba naraz), automatyczne odejmowanie ręcznego <em>Load / Purge</em> poza drukiem (<code>stg_cur == 24</code>), korekta gęstości szpuli vs slicer (np. PLA Matte 1,32 vs 1,24 g/cm³), osobna samokalibracja EMA per materiał (limit 0–6%, odrzucanie anomalii &gt;12–15%), osobny licznik mikro-odpadu zmian koloru AMS (<code>0,10 g/zmiana</code>), indywidualna tara z ważenia nowej pełnej szpuli (<code>1258 g → 258 g</code>) oraz bezpieczny podgląd kalibracji z archiwalnych szpul (≥500 g, resztka 1–80 g, zero zmian wstecz).</li>
    <li><strong>Spool-Finisher <code>.gcode.3mf</code> Auto-Import &amp; Nowoczesny Czysty Interfejs (PC + Android):</strong> automatyczne wykrywanie pociętych <code>.gcode.3mf</code> z FTPS drukarki, Biblioteki 3D, Pobranych i Slicera (1-klik analiza, budowanie z nowym <code>.md5</code> i auto-zapis do Biblioteki), przełącznik <strong>Tryb Czysty (Codzienny) vs Tryb Ekspert</strong> synchronizowany PC ↔ Android, minimalistyczny ekran LIVE (zwinięty pasek 0% w IDLE, 1-wierszowy AI Guard, max 3 przyciski + <code>⋯ Więcej akcji</code>), zakładki narzędzi AMS oraz inteligentna wyszukiwarka Ustawień auto-rozwijająca akordeony.</li>
  </ul>
</section>

</body>
</html>
"""


def _render_html_to_pdf(html: str, out_pdf: Path, header_tpl: str, footer_tpl: str) -> Path:
    import subprocess
    import tempfile

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    chrome_candidates = [
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    chrome_exe = next((c for c in chrome_candidates if os.path.exists(c)), None)

    try:
        from playwright.sync_api import sync_playwright

        launch_kwargs = {"headless": True, "args": ["--no-sandbox", "--disable-gpu"]}
        if chrome_exe:
            launch_kwargs["executable_path"] = chrome_exe
        with sync_playwright() as p:
            browser = p.chromium.launch(**launch_kwargs)
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            page.pdf(
                path=str(out_pdf),
                format="A4",
                print_background=True,
                display_header_footer=True,
                header_template=header_tpl,
                footer_template=footer_tpl,
                margin={"top": "15mm", "bottom": "15mm", "left": "13mm", "right": "13mm"},
                prefer_css_page_size=True,
            )
            browser.close()
    except ImportError:
        if not chrome_exe:
            raise RuntimeError("Neither Playwright nor Chrome/Edge was found to render PDF.")
        with tempfile.TemporaryDirectory(prefix="sp_manual_pdf_") as td:
            html_file = Path(td) / "manual.html"
            html_file.write_text(html, encoding="utf-8")
            cmd = [
                chrome_exe,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--no-pdf-header-footer",
                f"--print-to-pdf={out_pdf}",
                html_file.as_uri(),
            ]
            subprocess.run(cmd, check=True, timeout=60)

    size_kb = out_pdf.stat().st_size / 1024.0
    print(f"Generated {out_pdf} ({size_kb:.1f} KB)")
    return out_pdf


def generate_pdf() -> Path:
    html = build_manual_html()
    header_tpl = (
        '<div style="width:100%;font-family:DejaVu Sans,Arial,sans-serif;font-size:7.5pt;'
        'color:#64748b;padding:0 14mm;display:flex;justify-content:space-between;'
        'border-bottom:0.5px solid #e2e8f0;padding-bottom:3px;">'
        f'<span>SpoolPilot v{VERSION} — Pełna Instrukcja Obsługi PC &amp; Windows</span>'
        '<span>Kompletna Dokumentacja Funkcji</span>'
        '</div>'
    )
    footer_tpl = (
        '<div style="width:100%;font-family:DejaVu Sans,Arial,sans-serif;font-size:7.5pt;'
        'color:#64748b;padding:0 14mm;display:flex;justify-content:space-between;'
        'border-top:0.5px solid #e2e8f0;padding-top:3px;">'
        '<span>github.com/jakubwichnera87-byte/SpoolPilot</span>'
        '<span>Strona <span class="pageNumber"></span> z <span class="totalPages"></span></span>'
        '</div>'
    )
    return _render_html_to_pdf(html, OUT_PDF, header_tpl, footer_tpl)


if __name__ == "__main__":
    generate_pdf()
