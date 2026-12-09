#!/usr/bin/env python3
"""Generate the exhaustive Polish PDF User Manual for SpoolPilot (PC Windows + Android + Stream Deck).

Output: docs/SpoolPilot_Instrukcja_PC_Windows.pdf
100% code-verified against SpoolPilot v8.4.7 and 1:1 parity with scripts/generate_manual_pdf_en.py.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_PDF = ROOT / "docs" / "SpoolPilot_Instrukcja_PC_Windows.pdf"
VERSION = "8.4.7"

MANUAL_CSS = r"""
  @page {
    size: A4;
    margin: 14mm 12mm 14mm 12mm;
  }
  * { box-sizing: border-box; }
  body {
    font-family: "Segoe UI", "DejaVu Sans", "Liberation Sans", Arial, sans-serif;
    color: #0f172a;
    background: #ffffff;
    font-size: 8.7pt;
    line-height: 1.42;
    margin: 0;
    padding: 0;
  }
  .cover {
    min-height: 264mm;
    background: linear-gradient(150deg, #07131c 0%, #0f1f2e 55%, #072619 100%);
    color: #f8fafc;
    padding: 16mm 14mm 14mm 14mm;
    border-radius: 12px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    page-break-after: always;
  }
  .cover code {
    background: rgba(74, 222, 128, 0.14);
    color: #86efac;
    border: 1px solid rgba(74, 222, 128, 0.35);
    font-size: 7.8pt;
  }
  .cover-badge {
    display: inline-block;
    padding: 5px 13px;
    border-radius: 999px;
    background: rgba(0, 174, 66, 0.22);
    border: 1px solid rgba(0, 174, 66, 0.6);
    color: #4ade80;
    font-weight: 700;
    font-size: 8.5pt;
    letter-spacing: 0.4px;
    margin-bottom: 10px;
  }
  .cover h1 {
    font-size: 27pt;
    line-height: 1.12;
    margin: 0 0 8px 0;
    color: #ffffff;
    letter-spacing: -0.5px;
  }
  .cover h1 span { color: #00d25b; }
  .cover-sub {
    font-size: 10.6pt;
    color: #cbd5e1;
    line-height: 1.46;
    margin-bottom: 14px;
  }
  .cover-stats {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    margin: 10px 0 14px 0;
  }
  .cover-stat {
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 9px;
    padding: 9px 8px;
  }
  .cover-stat strong {
    display: block;
    font-size: 14pt;
    color: #4ade80;
    line-height: 1.15;
  }
  .cover-stat span { font-size: 7.5pt; color: #cbd5e1; }
  .cover-highlights {
    background: rgba(0, 0, 0, 0.28);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-left: 4px solid #00d25b;
    border-radius: 9px;
    padding: 11px 14px;
  }
  .cover-highlights h3 { margin: 0 0 6px 0; font-size: 9.8pt; color: #86efac; }
  .cover-highlights ul { margin: 0; padding-left: 16px; color: #e2e8f0; font-size: 8.3pt; }
  .cover-highlights li { margin-bottom: 4px; }
  .cover-footer {
    border-top: 1px solid rgba(255, 255, 255, 0.15);
    padding-top: 9px;
    font-size: 7.8pt;
    color: #94a3b8;
    display: flex;
    justify-content: space-between;
  }
  .toc-page { page-break-after: always; }
  .toc-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 7px 14px;
    margin-top: 10px;
  }
  .toc-item {
    border: 1px solid #e2e8f0;
    border-left: 3.5px solid #00ae42;
    border-radius: 7px;
    padding: 7px 10px;
    background: #f8fafc;
    break-inside: avoid;
  }
  .toc-item strong { display: block; font-size: 8.5pt; color: #0f172a; }
  .toc-item span { font-size: 7.4pt; color: #475569; }
  .chapter { page-break-before: always; }
  .chapter.first-inline { page-break-before: auto; }
  .ch-kicker {
    font-size: 7.6pt;
    text-transform: uppercase;
    letter-spacing: 0.9px;
    color: #008a34;
    font-weight: 700;
    margin-bottom: 2px;
  }
  h2 {
    font-size: 14.5pt;
    color: #0f172a;
    margin: 0 0 8px 0;
    padding-bottom: 5px;
    border-bottom: 2px solid #00ae42;
    line-height: 1.22;
  }
  h3 {
    font-size: 10.2pt;
    color: #0f172a;
    margin: 11px 0 5px 0;
    page-break-after: avoid;
  }
  p { margin: 0 0 6px 0; }
  ul, ol { margin: 3px 0 8px 0; padding-left: 17px; }
  li { margin-bottom: 3px; }
  code {
    font-family: Consolas, "DejaVu Sans Mono", monospace;
    background: #f1f5f9;
    color: #0f172a;
    padding: 1px 4px;
    border-radius: 4px;
    font-size: 7.8pt;
    word-break: break-word;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
    margin: 6px 0 10px 0;
    font-size: 7.7pt;
  }
  th, td {
    border: 1px solid #cbd5e1;
    padding: 4.5px 6px;
    text-align: left;
    vertical-align: top;
    word-wrap: break-word;
    overflow-wrap: break-word;
  }
  th {
    background: #0f172a;
    color: #ffffff;
    font-weight: 700;
    font-size: 7.6pt;
  }
  tr:nth-child(even) td { background: #f8fafc; }
  tr { break-inside: avoid; }
  .callout {
    border-radius: 8px;
    padding: 8px 11px;
    margin: 8px 0;
    font-size: 8.1pt;
    break-inside: avoid;
  }
  .callout-title { font-weight: 700; margin-bottom: 3px; font-size: 8.4pt; }
  .callout.green { background: #f0fdf4; border: 1px solid #86efac; border-left: 4px solid #00ae42; }
  .callout.blue { background: #f0f9ff; border: 1px solid #7dd3fc; border-left: 4px solid #0284c7; }
  .callout.amber { background: #fffbeb; border: 1px solid #fcd34d; border-left: 4px solid #d97706; }
  .callout.red { background: #fef2f2; border: 1px solid #fca5a5; border-left: 4px solid #dc2626; }
  .two-col {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin: 6px 0;
  }
  .box {
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 8px 10px;
    background: #f8fafc;
    break-inside: avoid;
  }
  .box h4 { margin: 0 0 4px 0; font-size: 8.8pt; color: #0f172a; }
  .pill {
    display: inline-block;
    padding: 1px 6px;
    border-radius: 999px;
    font-size: 7.2pt;
    font-weight: 700;
    background: #dcfce7;
    color: #166534;
    border: 1px solid #86efac;
  }
  .pill.warn { background: #fef3c7; color: #92400e; border-color: #fcd34d; }
  .pill.info { background: #e0f2fe; color: #075985; border-color: #7dd3fc; }
  .small-table td, .small-table th { font-size: 7.1pt; padding: 3.5px 5px; }
"""


def build_manual_html() -> str:
    return rf"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8" />
<title>SpoolPilot v{VERSION} — Kompletna Instrukcja Obsługi (PC Windows, Android, Stream Deck)</title>
<style>{MANUAL_CSS}</style>
</head>
<body>

<!-- ==================== OKŁADKA ==================== -->
<section class="cover">
  <div>
    <div class="cover-badge">WYDANIE STABILNE v{VERSION} • WINDOWS PC + ANDROID (versionCode 187) + STREAM DECK</div>
    <h1><span>SpoolPilot</span> v{VERSION}<br>Kompletna Instrukcja Obsługi</h1>
    <div class="cover-sub">
      Uniwersalne Centrum Dowodzenia Drukiem 3D, Magazynem Filamentów, AMS, AI Spaghetti Guard i G-code Studio.
      Dokumentacja w 100% zweryfikowana z kodem produkcyjnym — obejmuje każdą funkcję, zakładkę, tryb połączenia i wszystkie 131 ustawień.
    </div>

    <div class="cover-stats">
      <div class="cover-stat"><strong>45</strong><span>Presetów drukarek (Bambu, Klipper, Prusa, OctoPrint)</span></div>
      <div class="cover-stat"><strong>124 + 27</strong><span>Profile dysz (0.2–0.8 mm) + profile filamentów</span></div>
      <div class="cover-stat"><strong>98 + 53</strong><span>Presetów G-code Studio + poradników 3D</span></div>
      <div class="cover-stat"><strong>131 / 131</strong><span>Ustawień (100% parytetu PC Windows ↔ Android)</span></div>
    </div>

    <div class="cover-highlights">
      <h3>Co wyróżnia SpoolPilot v{VERSION}?</h3>
      <ul>
        <li><strong>Precyzyjne Liczenie Filamentu v2 (Zero podwójnego liczenia):</strong> dynamiczny narzut startowy z G-code przed 1. warstwą + detekcja <code>M983</code> / <code>stg_cur==8</code>, odejmowanie ręcznego Load/Purge (<code>stg_cur==24</code>) poza drukiem, korekta gęstości (np. PLA Matte 1,32 vs 1,24), osobna samokalibracja EMA per materiał (0–6%), osobny licznik zmian koloru AMS (0,10 g/zmiana) oraz indywidualna tara z ważenia nowej pełnej szpuli (1000 g).</li>
        <li><strong>Spool-Finisher <code>.gcode.3mf</code> Auto-Import (PC + Android + FTPS):</strong> automatyczne wykrywanie pociętych plików z drukarki, Biblioteki 3D, Pobranych i Slicera, wstrzyknięcie bezpauzowej zmiany koloru dla szpul Bambu RFID + AMS Lite, przeliczenie <code>.md5</code> i auto-zapis do Biblioteki 3D.</li>
        <li><strong>Hybrydowe Chłodzenie Stołu PEI (bez błędów <code>M190 R</code>):</strong> jednoczesne chłodzenie czasowe G-code (działa w Cloud-Safe i przy wyłączonym PC) + dogaszanie na żywo po LAN MQTT do dokładnej °C termistora.</li>
        <li><strong>Pełne G-code Studio (PC + Android Offline):</strong> 124 profile dysz z pełnopredkościowym <em>Tree Support Anti-Knock</em> (0% zwalniania), 27 filamentów ze Spiral/Slope Lift Z-Hop, Wieże Kalibracyjne, Inspektor X-Ray (10 reguł), Planer Zdarzeń, Kompozytor M1006/RTTTL, Makra Serwisowe i Porównywarka JSON.</li>
        <li><strong>Nowoczesny Czysty Interfejs (Tryb Czysty vs Ekspert):</strong> minimalistyczny ekran LIVE, 1-wierszowy AI Guard, zakładki narzędzi AMS, inteligentna wyszukiwarka ustawień oraz 4 widżety Androida + 6 kafelków Elgato Stream Deck SDK v2.</li>
      </ul>
    </div>
  </div>

  <div class="cover-footer">
    <span>SpoolPilot v{VERSION} • Lokalna baza SQLite: <code>%LOCALAPPDATA%\SpoolPilotData\bambuspool.db</code></span>
    <span>Dokumentacja PL (100% parytetu z EN) • github.com/jakubwichnera87-byte/SpoolPilot</span>
  </div>
</section>

<!-- ==================== SPIS TREŚCI ==================== -->
<section class="toc-page">
  <div class="ch-kicker">Spis treści • SpoolPilot v{VERSION}</div>
  <h2>Przewodnik po rozdziałach (16 rozdziałów • PC + Android + Stream Deck)</h2>
  <p>Instrukcja opisuje kompletną architekturę i wszystkie narzędzia aplikacji Windows (<code>SpoolPilot_Setup_v{VERSION}.exe</code>), aplikacji Android Companion (<code>SpoolPilot-v{VERSION}.apk</code>) oraz wtyczki Elgato Stream Deck (<code>SpoolPilot-StreamDeck-v{VERSION}.streamDeckPlugin</code>).</p>
  <div class="toc-grid">
    <div class="toc-item"><strong>1. Instalacja, Architektura i Pierwsze Uruchomienie</strong><span>Instalator Windows, APK Android, lokalna baza SQLite, port 8090, 45 presetów drukarek.</span></div>
    <div class="toc-item"><strong>2. Parowanie QR, Sieć i 4 Topologie Pracy</strong><span>LAN Wi-Fi, Tailscale VPN, 4G/5G Cloud, Offline, macierz PC/Android ON/OFF i Cloud Catch-Up.</span></div>
    <div class="toc-item"><strong>3. Tryby Bambu MQTT: Cloud-Safe vs Pełny LAN</strong><span>Authorization Control (HMS 0500_0500_0001_0007), tabela zgodności, A1 / A1 mini + AMS Lite.</span></div>
    <div class="toc-item"><strong>4. Ekran LIVE, Tryb Czysty/Ekspert i Widżety</strong><span>Telemetria, °C/°F, 3-stanowy margines ryzyka, Oś kolorów, Kamera, AI Guard, 4 widżety Androida.</span></div>
    <div class="toc-item"><strong>5. Magazyn Szpul, Archiwum, Zakupy i Suszenie</strong><span>Dodawanie, edycja, archiwizacja vs 0 g, suszarka + timery, NFC, QR, EAN i skaner Gemini AI.</span></div>
    <div class="toc-item"><strong>6. Precyzyjne Liczenie Filamentu v2 i Ważenie</strong><span>Dynamiczny narzut G-code + M983, stg_cur=24, gęstość, EMA per materiał, zmiany AMS, tara 1000 g.</span></div>
    <div class="toc-item"><strong>7. Komplet Narzędzi AMS i Końcówka Szpuli</strong><span>Spool-Finisher .3mf Auto-Import, Smart 0 g Auto-Refill, Dryer Feed Bypass, Virtual RFID, Pause Swap.</span></div>
    <div class="toc-item"><strong>8. Hybrydowe Chłodzenie Stołu PEI (bez M190 R)</strong><span>G-code timer vs Live LAN MQTT, Tryb Hybrydowy, pasywne chłodzenie na A1 / A1 mini.</span></div>
    <div class="toc-item"><strong>9. G-code Studio: 98 Presetów, 124 Dysz i 27 Filamentów</strong><span>Pełnopredkościowy Tree Support Anti-Knock (0% zwalniania), Spiral/Slope Lift Z-Hop, dysze 0.2–0.8 mm.</span></div>
    <div class="toc-item"><strong>10. G-code Studio Power Tools (PC + Android Offline)</strong><span>Kreator + Diff, Wieże Kalibracyjne, X-Ray (10 reguł), Planer Zdarzeń, M1006/RTTTL, Makra, Ściągawka.</span></div>
    <div class="toc-item"><strong>11. 53 Poradniki 3D, Print Doctor, Biblioteka i Slicery</strong><span>12 usterek Print Doctor, Biblioteka 3D, obserwator Pobranych, Pre-Flight .3mf, Most Slicerów.</span></div>
    <div class="toc-item"><strong>12. Wyszukiwarka 3D, Kolejka, Wycena, ROI, Serwis i RPG</strong><span>6 silników 3D, zlecenia klientów, kalkulator wyceny, statystyki, mycie PEI, konserwacja, RPG.</span></div>
    <div class="toc-item"><strong>13. Smart Plugi, Powiadomienia i Flota Multi-Vendor</strong><span>Shelly/Tasmota/Tapo/Kasa/Tuya/HA, Nocne Auto-Off, Toast/ntfy/Discord, Klipper/Prusa/OctoPrint.</span></div>
    <div class="toc-item"><strong>14. Wtyczka Elgato Stream Deck SDK v2</strong><span>Instalacja 1 klikiem i opis wszystkich 6 kafelków na żywo z bezpieczną pauzą i AI Guard.</span></div>
    <div class="toc-item"><strong>15. Kompletny Wykaz 131 Ustawień, Kopie i Aktualizator</strong><span>Wszystkie 131 ustawień PC ↔ Android, motywy Dark/OLED/Light, kopie .zip SHA-256, Stable vs Alpha.</span></div>
    <div class="toc-item"><strong>16. FAQ, Rozwiązywanie Problemów i Skróty</strong><span>RFID na A1 mini + AMS Lite, HMS 0500_0500_0001_0007, łamanie drzew, sieć i skróty klawiszowe.</span></div>
  </div>
  <div class="callout green" style="margin-top:14px">
    <div class="callout-title">Offline zawsze pod ręką w obu językach</div>
    Oba kompletne podręczniki PDF są wbudowane bezpośrednio w instalator Windows i dostępne lokalnie bez internetu pod adresami:
    <code>/docs/manual.pdf?lang=pl</code> (lub <code>/docs/manual_pl.pdf</code>) oraz <code>/docs/manual.pdf?lang=en</code> (lub <code>/docs/manual_en.pdf</code>), a także pod przyciskiem <strong>📘 Instrukcja PDF</strong> w lewym panelu bocznym aplikacji PC.
  </div>
</section>

<!-- ==================== ROZDZIAŁ 1 ==================== -->
<section class="chapter first-inline">
  <div class="ch-kicker">Rozdział 1 • Architektura i Start</div>
  <h2>Instalacja, Architektura Lokalna i Pierwsze Uruchomienie</h2>
  <p>SpoolPilot działa w architekturze <strong>Local-First</strong>: serwer backendu (FastAPI + Python + SQLite) uruchamia się lokalnie na Twoim komputerze Windows na porcie <code>8090</code>, a natywne okno desktopowe (<code>desktop_app.py</code>) oraz aplikacja Android Companion i wtyczka Stream Deck łączą się bezpośrednio z nim lub z drukarką w sieci LAN — bez zewnętrznych serwerów abonamentowych.</p>

  <h3>1.1 Pliki instalacyjne wydania v{VERSION}</h3>
  <table>
    <thead><tr><th style="width:28%">Pakiet</th><th style="width:20%">Platforma</th><th style="width:52%">Opis i sposób instalacji</th></tr></thead>
    <tbody>
      <tr><td><code>SpoolPilot_Setup_v{VERSION}.exe</code></td><td>Windows 10 / 11 (x64)</td><td>Kompletny instalator Inno Setup z wbudowanym backendem, panelem webowym, obiema instrukcjami PDF (PL+EN) i obsługą zasobnika systemowego Windows. Aktualizacja nadpisuje wyłącznie program — <strong>nigdy nie usuwa bazy danych</strong>.</td></tr>
      <tr><td><code>SpoolPilot-v{VERSION}.apk</code></td><td>Android 8.0+ (<code>versionCode 187</code>)</td><td>Podpisany stałym kluczem release pakiet APK (aktualizacje nadpisują aplikację bez utraty danych). Zawiera usługę tła, pasek ekranu blokady, 4 widżety i pełne G-code Studio offline.</td></tr>
      <tr><td><code>SpoolPilot-StreamDeck-v{VERSION}.streamDeckPlugin</code></td><td>Elgato Stream Deck (Win/macOS)</td><td>Wtyczka SDK v2 — instalacja podwójnym kliknięciem; 6 kafelków na żywo komunikujących się z serwerem PC po LAN.</td></tr>
    </tbody>
  </table>

  <h3>1.2 Katalog danych i ochrona bazy SQLite</h3>
  <ul>
    <li><strong>Baza danych i pliki użytkownika:</strong> domyślnie <code>%LOCALAPPDATA%\SpoolPilotData\bambuspool.db</code> (możliwość nadpisania zmienną środowiskową <code>SPOOLPILOT_DATA_DIR</code>, co gwarantuje 100% izolacji przy testach i przenoszeniu).</li>
    <li><strong>Podkatalogi danych:</strong> <code>library/</code> (Biblioteka 3D i pliki z obserwatora Pobranych), <code>gcode_cache/</code> i <code>temp/</code> (cache <code>.gcode.3mf</code> z FTPS drukarki), <code>downloads/</code> (wygenerowane pliki Spool-Finisher), <code>thumbnails/</code>, <code>photos/</code> (zdjęcia po wydruku i klatki AI Guard) oraz <code>backups/</code> (zweryfikowane archiwa <code>.zip</code> z sumą SHA-256).</li>
    <li><strong>Pierwsze uruchomienie i Kreator Floty (45 presetów):</strong> po otwarciu SpoolPilot na pustej bazie pojawia się kreator dodania drukarki (<em>Ustawienia → Drukarki i Chmura → + Dodaj Drukarkę</em>). Do wyboru są <strong>45 gotowe presety</strong> obejmujące pełną rodzinę Bambu Lab (A1 mini, A1, P1P, P1S, X1C, X1E, H2D z dwiema dyszami), Klipper/Moonraker (Voron, Creality K1/K1C/K2, Elegoo, QIDI, Sovol), PrusaLink (MK4/MK4S, Core One, XL, Mini+) oraz OctoPrint.</li>
    <li><strong>Autostart i zasobnik Windows:</strong> w <em>Ustawienia → Warsztat</em> włącz <code>start_with_windows</code> (start zminimalizowany w zasobniku) oraz <code>close_to_tray</code> (kliknięcie „X” minimalizuje do zasobnika zamiast wyłączać nadzór druku).</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 2 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 2 • Sieć, Parowanie i Topologie</div>
  <h2>Parowanie QR PC ↔ Android, Tryby Sieciowe i Wszystkie 4 Topologie Pracy</h2>

  <h3>2.1 Jednosekundowe Parowanie QR (PC ↔ Android)</h3>
  <ol>
    <li>Na PC kliknij <strong>Narzędzia ▾ → 📱 Paruj telefon</strong> w górnym pasku (lub <em>Ustawienia → Slicery i Telefon</em>). SpoolPilot wygeneruje kod QR zawierający adres LAN PC (<code>http://192.168.x.x:8090</code>), opcjonalny adres Tailscale VPN oraz bezpieczny token parowania (<code>pc_pair_token</code>) chroniący wrażliwe endpointy (kopie SQLite, klucze API, zapis ustawień).</li>
    <li>Na Androidzie otwórz <strong>☰ Więcej → 📷 Paruj PC QR</strong> (lub ikonę skanera QR) i nakieruj aparat na ekran PC (dostępny jest też tryb zdjęcia z galerii lub ręczne wpisanie linku/IP).</li>
    <li>Telefon natychmiast pobierze pełny pakiet synchronizacji (<code>GET /api/mobile/bundle</code>): flotę drukarek, szpule, sloty AMS, historię wydruków, zlecenia, kolejkę, konserwację i wszystkie 131 ustawień.</li>
  </ol>

  <h3>2.2 Cztery tryby sieciowe aplikacji Android</h3>
  <table>
    <thead><tr><th style="width:22%">Tryb sieciowy</th><th style="width:30%">Kiedy działa</th><th style="width:48%">Co jest aktywne</th></tr></thead>
    <tbody>
      <tr><td><strong>Wi-Fi LAN (PC)</strong></td><td>Telefon i PC w tej samej sieci domowej Wi-Fi</td><td>Najszybsza 2-kierunkowa synchronizacja z serwerem PC, kamera, AI Guard, Spool-Finisher Auto-Import, kopie SQLite i sterowanie drukarką.</td></tr>
      <tr><td><strong>Tailscale VPN</strong></td><td>Poza domem (LTE/5G/obce Wi-Fi) z włączonym Tailscale na PC i telefonie</td><td>Pełen zdalny dostęp do serwera PC pod adresem <code>100.x.y.z:8090</code> (identyczne funkcje jak w domowym LAN).</td></tr>
      <tr><td><strong>4G/5G Bambu Cloud</strong></td><td>Poza domem bez VPN lub przy wyłączonym PC</td><td>Bezpośredni odczyt telemetrii i historii z Bambu Cloud API + lokalny magazyn szpul, suszenie, wycena i powiadomienia.</td></tr>
      <tr><td><strong>Samodzielny / Offline</strong></td><td>Brak internetu lub świadoma praca bez PC</td><td>Direct LAN MQTT (bezpośrednio telefon ↔ drukarka w sieci lokalnej), pełne <strong>G-code Studio Offline</strong> (124 profile, 27 filamentów, M1006), kalkulator wyceny, magazyn i ważenie szpul.</td></tr>
    </tbody>
  </table>

  <h3>2.3 Wszystkie 4 topologie pracy (PC ON/OFF × Android ON/OFF) i Cloud Catch-Up</h3>
  <table>
    <thead><tr><th style="width:24%">Topologia zasilania</th><th style="width:42%">Zachowanie w trakcie wydruku</th><th style="width:34%">Spójność danych i zero dublowania</th></tr></thead>
    <tbody>
      <tr><td><strong>PC ON + Android ON</strong></td><td>PC zbiera LAN MQTT, pobiera <code>.gcode.3mf</code> po FTPS, liczy gramy silnikiem v2, robi zdjęcie po wydruku i uruchamia AI Guard. Android synchronizuje się na żywo z PC.</td><td>Atomowe odjęcie filamentu dokładnie raz (klucz <code>grams_deducted</code>); pełny 2-kierunkowy sync.</td></tr>
      <tr><td><strong>PC OFF + Android ON</strong></td><td>Android pracuje samodzielnie przez Direct LAN MQTT lub Bambu Cloud, aktualizuje 4 widżety, pasek ekranu blokady, timery suszenia i kolejkuje zmiany lokalne.</td><td>Po włączeniu PC zmiany offline są idempotentnie scalane (<code>client_uuid</code> / <code>task_id</code>) — zero podwójnego odjęcia.</td></tr>
      <tr><td><strong>PC ON + Android OFF</strong></td><td>PC w zasobniku Windows rozlicza wydruk, archiwizuje puste szpule, wyłącza Smart Plug (Nocne Auto-Off), wysyła push (<code>ntfy.sh</code> / Discord) i robi kopię zapasową.</td><td>Po późniejszym otwarciu Androida pobiera on gotowy, spójny stan z <code>/api/mobile/bundle</code>.</td></tr>
      <tr><td><strong>PC OFF + Android OFF</strong></td><td>Drukarka drukuje autonomicznie z karty SD / Bambu Studio / Bambu Handy (a chłodzenie czasowe z Kreatora G-code działa samo w drukarce!).</td><td>Po uruchomieniu PC lub Androida mechanizm <strong>Cloud Catch-Up</strong> wykrywa przegapione zadania po <code>task_id</code>, dopisuje je do historii, odejmuje filament raz i aktualizuje motogodziny!</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== ROZDZIAŁ 3 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 3 • Bezpieczeństwo Firmware i Tryby MQTT</div>
  <h2>Tryby Sterowania Bambu MQTT: Cloud-Safe vs Pełny LAN Developer Mode</h2>
  <p>Nowsze wersje firmware Bambu Lab wprowadziły <strong>Bambu Authorization Control</strong> — gdy drukarka jest połączona z chmurą Bambu (bez włączonego trybu <em>LAN Only + Developer Mode</em>), odrzuca zewnętrzne pakiety zapisu MQTT komunikatem na ekranie <code>HMS 0500_0500_0001_0007</code>. SpoolPilot w pełni rozwiązuje ten problem, wykrywając firmware z blokadą i oferując 3 jawne tryby pracy widoczne zawsze na klikalnej pigułce w nagłówku LIVE (PC i Android):</p>
  <ul>
    <li><span class="pill info">Auto (Zalecany)</span> — automatycznie wykrywa firmware z Authorization Control oraz reaguje na pierwszy sygnał <code>HMS 0500_0500_0001_0007</code>, przełączając się bezbłędnie w tryb Cloud-Safe. Przy włączonym LAN Developer Mode korzysta z pełnego zapisu MQTT.</li>
    <li><span class="pill warn">🛡️ Cloud-Safe (LED + Odczyt)</span> — wycisza wszystkie zablokowane pakiety zapisu MQTT (zero irytujących komunikatów na ekranie drukarki!). <strong>Światło LED komory/głowicy (<code>ledctrl</code>)</strong>, pełna telemetria, kamera, FTPS, liczenie gramów, Spool-Finisher 3MF, programowy Podajnik z suszarki i Smart Plug działają w 100% bez błędów!</li>
    <li><span class="pill">🔓 Pełny LAN (Developer Mode)</span> — pełne dwukierunkowe sterowanie MQTT (Pauza, Wznów, Stop, prędkość 50–166%, wentylator chłodzenia stołu na żywo, Wirtualny RFID, 1-klik MQTT Auto-Refill, auto-pauza AI Guard). Wymaga włączenia <em>LAN Only Mode → Developer Mode</em> w menu drukarki.</li>
  </ul>

  <h3>3.1 Pełna tabela: Co działa w jakim trybie? (dostępna też w aplikacji!)</h3>
  <table class="small-table">
    <thead><tr><th style="width:31%">Funkcja SpoolPilot</th><th style="width:23%">🛡️ Cloud-Safe (Chmura / Nowy FW)</th><th style="width:24%">🔓 Pełny LAN (Developer Mode)</th><th style="width:22%">📴 PC Wyłączony / Offline</th></tr></thead>
    <tbody>
      <tr><td><strong>Telemetria Live, Temperatury, Warstwy, ETA, Oś zmian koloru, Liczenie gramów v2</strong></td><td>✅ 100% (LAN MQTT odczyt + FTPS)</td><td>✅ 100% (LAN MQTT + FTPS)</td><td>✅ Android Direct LAN / Cloud Catch-Up</td></tr>
      <tr><td><strong>💡 Światło LED komory / głowicy (<code>ledctrl</code>)</strong></td><td>✅ 100% (zero błędów na ekranie!)</td><td>✅ 100%</td><td>✅ Android Direct LAN</td></tr>
      <tr><td><strong>📷 Kamera na żywo + AI Spaghetti Guard</strong></td><td>✅ 100% (skan + alerty push/Toast)</td><td>✅ 100% (+ automatyczna pauza druku)</td><td>— (wymaga serwera PC lub Bambu Handy)</td></tr>
      <tr><td><strong>🌲 G-code Studio (98 presetów, 124 profile dysz, 27 filamentów, Wieże, X-Ray, Melodie)</strong></td><td>✅ 100%</td><td>✅ 100%</td><td>✅ 100% (również Android Offline!)</td></tr>
      <tr><td><strong>❄️ Hybrydowe Chłodzenie Stołu PEI (G-code + LAN MQTT)</strong></td><td>✅ Autonomiczna czasówka G-code + alert termistora</td><td>✅ Czasówka G-code + dogaszenie MQTT do dokładnej °C</td><td>✅ Autonomiczna czasówka G-code w drukarce</td></tr>
      <tr><td><strong>🥇 Spool-Finisher <code>.gcode.3mf</code> (Auto-Import + FTPS)</strong></td><td>✅ 100% (wysyłka przez Bambu Connect / Studio)</td><td>✅ 100%</td><td>✅ 100% (plik lokalny)</td></tr>
      <tr><td><strong>🔥 Podajnik z Suszarki (Dryer Feed Bypass)</strong></td><td>✅ 100% (programowy + dokładne gramy, zero popupów)</td><td>✅ 100% (+ zapis profilu Wirtualnego RFID)</td><td>✅ Lokalny zapis stanu na Androidzie</td></tr>
      <tr><td><strong>⏸️ Pauza / Stop / Prędkość / Ręczny nawiew / Wirtualny RFID / 1-klik MQTT Auto-Refill</strong></td><td>🔒 Zablokowane przez FW (użyj 1-klik Bambu Handy lub Spool-Finisher .3mf)</td><td>✅ 100%</td><td>—</td></tr>
      <tr><td><strong>🔌 Smart Plug, Kopie zapasowe, Powiadomienia, Wycena, Statystyki, Serwis</strong></td><td>✅ 100%</td><td>✅ 100%</td><td>✅ 100%</td></tr>
    </tbody>
  </table>

  <div class="callout blue">
    <div class="callout-title">Ważne dla posiadaczy Bambu Lab A1 / A1 mini + AMS Lite</div>
    Jeśli korzystasz z Bambu Handy w chmurze na najnowszym firmware, wybierz <strong>Auto</strong> lub <strong>Cloud-Safe</strong> — zachowasz 100% działania Bambu Handy, pełną telemetrię, pobieranie <code>.gcode.3mf</code> po FTPS, precyzyjne liczenie gramów, LED, <strong>Spool-Finisher .3mf</strong> (końcówka szpuli RFID na AMS Lite!) oraz autonomiczne chłodzenie stołu w G-code, bez ani jednego błędu na ekranie drukarki.
  </div>
</section>

<!-- ==================== ROZDZIAŁ 4 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 4 • Pulpit LIVE i Nowoczesny Interfejs</div>
  <h2>Ekran LIVE, Tryb Czysty vs Ekspert, AI Spaghetti Guard i 4 Widżety Androida</h2>

  <h3>4.1 Nowoczesny układ LIVE (1 rzut oka — PC Windows i Android)</h3>
  <ul>
    <li><strong>Uproszczony nagłówek drukarki:</strong> nazwa aktywnej drukarki + <strong>1 główna pigułka statusu</strong> (<code>Drukuje %</code> / <code>Studzenie PEI</code> / <code>Gotowa</code> / <code>Offline</code>) + <strong>1 klikalna pigułka trybu MQTT</strong> (przenosi prosto do wyboru trybu i tabeli zgodności). Model, pole robocze, sterownik, adres IP, wersja firmware i sygnał Wi-Fi widnieją w jednej dyskretnej linii technicznej pod spodem.</li>
    <li><strong>Czysty widok w IDLE:</strong> gdy drukarka nie drukuje (<code>IDLE</code> / <code>OFFLINE</code> przy <code>0%</code>), zbędny pasek postępu <code>0%</code> i licznik <code>0/0</code> automatycznie się zwijają, dając wizualny oddech. Natychmiast po starcie wydruku pasek postępu, warstwy, ETA, prędkość wentylatorów i wskaźnik aktywnej szpuli rozwijają się same.</li>
    <li><strong>Maksymalnie 3 przyciski codzienne + <code>⋯ Więcej akcji</code>:</strong> pod temperaturami (Dysza, Druga Dysza na H2D, Stół PEI, Komora z żywym przełącznikiem <code>°C / °F</code>) znajdują się wyłącznie kluczowe akcje (PC: <em>Chłodzenie stołu</em>, <em>Kamera</em>, <em>⋯ Więcej</em>; Android: <em>Bambu Handy</em>, <em>Chłodzenie stołu</em>, <em>⋯ Więcej akcji</em>). Akcje rzadsze (LED, AMS Color Swap, Alert stołu, Nocne Auto-Off, Pasek blokady) ukryte są w rozwijanym menu.</li>
    <li><strong>Aktywna szpula i 3-stanowy margines ryzyka braku filamentu:</strong> w trakcie druku SpoolPilot na żywo prognozuje zużycie z uwzględnieniem silnika v2 oraz oblicza dynamiczny <em>margines dryfu</em> (<code>clamp(gramy_od_ważenia × 2,5%, 5 g, 30 g)</code>), oznaczając stan: <span class="pill">Bezpiecznie (Zielony)</span>, <span class="pill warn">Ryzyko (Żółty — zapas poniżej marginesu)</span> lub <strong>Brak filamentu (Czerwony)</strong>.</li>
    <li><strong>Oś czasu zmian koloru AMS i szczegóły zadania z G-code:</strong> pokazuje dokładnie za ile minut i o której godzinie nastąpi kolejna zmiana koloru oraz pełne parametry pocięcia (wysokość warstwy, ściany, wypełnienie, Flow Ratio, PA K, temperatury, obiekt pominięty przez <em>Skip Object</em>).</li>
  </ul>

  <h3>4.2 Tryb Czysty (Codzienny) vs Tryb Ekspert (synchronizowany PC ↔ Android)</h3>
  <p>Ustawienie <code>ui_experience_mode</code> (<code>clean</code> / <code>expert</code>) dostępne jest na górze Ustawień oraz 1 klikiem w lewym dolnym rogu PC (<code>✨ Tryb: Czysty</code>) i w szufladzie <em>☰ Więcej</em> na Androidzie. <strong>Tryb Czysty</strong> (domyślny) ukrywa zbędne na co dzień moduły (RPG/Gamifikację, 6-silnikowe szukajki modeli i mapę funkcji), zachowując 100% podstawowego warsztatu. Przełączenie na <strong>Tryb Ekspert</strong> natychmiast przywraca absolutnie wszystkie narzędzia bez utraty żadnych danych.</p>

  <h3>4.3 AI Spaghetti Guard (1-wierszowy kompaktowy status)</h3>
  <p>Na pulpicie PC karta <strong>AI Spaghetti Guard</strong> jest domyślnie zwinięta do 1 czystego wiersza (status, przełącznik WŁ/WYŁ, przycisk <em>Skanuj klatkę</em>). Kliknięcie nagłówka lub wykrycie ostrzeżenia/alarmu automatycznie rozwija podgląd klatki, metryki <em>Sobel Chaos / Blob</em> (lokalny CV v2 + opcjonalnie Google Gemini Vision API), bezpiecznik Auto-Pauzy (≥85%, w Pełnym LAN) i historię inspekcji.</p>

  <h3>4.4 Pasek Ekranu Blokady i 4 Widżety Ekranu Głównego Androida</h3>
  <ul>
    <li><strong>Usługa tła (<code>SpoolPilotForegroundService</code>):</strong> ciche powiadomienie stałe z żywym postępem, warstwą, ETA i temperaturami — działa nawet po zamknięciu aplikacji (również gdy wydruk uruchomiono z PC lub Bambu Studio).</li>
    <li><strong>4 natywne widżety pulpitu Android:</strong> <code>MiniPrinterWidget</code> (kompaktowy 2×1), <code>SlimStatusWidget</code> (smukły pasek 4×1 z postępem), <code>PrinterAppWidget</code> (pełna karta 4×2 z temperaturami, warstwami i ETA) oraz <code>SpoolRackWidget</code> (podgląd 4 slotów AMS z kolorami i pozostałymi gramami).</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 5 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 5 • Magazyn Szpul i Suszenie</div>
  <h2>Magazyn Szpul, Archiwum, Lista Zakupów, Suszenie oraz Skanery NFC / QR / EAN / AI</h2>

  <h3>5.1 Zarządzanie szpulami, Refille i rozróżnienie „Skończyła się (0 g)” vs „Archiwizuj”</h3>
  <ul>
    <li><strong>Dodawanie i edycja szpuli:</strong> marka (wbudowany katalog kolorów z automatycznym dopasowaniem HEX), materiał, podtyp (Basic, Matte, Silk, HF, CF, Marble…), waga netto etykiety (np. 1000 g / 500 g / 250 g), indywidualna tara pustej rolki (<code>core_weight</code>), gęstość <code>density_g_cm3</code> (domyślnie dobierana automatycznie z materiału/podtypu), cena/kg, średnica (1,75 / 2,85 mm), profil kalibracji (Flow Ratio, PA K, temp. dyszy i stołu), kod EAN, notatki oraz znacznik <strong>♻️ Refill</strong> (zlicza wolne puste szpule wielokrotnego użytku).</li>
    <li><strong>Krytyczne rozróżnienie przy kończeniu szpuli:</strong>
      <ul>
        <li><strong>🏁 Skończyła się fizycznie (0 g → Archiwum + Kalibracja)</strong> (<code>POST /api/spools/{id}/finish</code>) — używaj <em>wyłącznie</em>, gdy szpula fizycznie dojechała do pustej tulei! Zapisuje ostateczne 0 g, uruchamia samokalibrację EMA (globalną i per materiał), odpina sloty AMS/kolejkę, zapisuje nagrobek chmurowy (Bambu Cloud nie wskrzesi pustej szpuli!) i oferuje natychmiastowe <em>Cofnij</em> (<code>undo-finish</code>).</li>
        <li><strong>📦 Archiwizuj (bez kalibracji)</strong> — używaj, gdy odkładasz, sprzedajesz lub wyrzucasz napoczętą szpulę. Chowa szpulę do Archiwum bez żadnego wpływu na współczynniki kalibracji.</li>
      </ul>
    </li>
    <li><strong>Lista Zakupów i Prognoza Wykorzystania (Burn-Rate):</strong> SpoolPilot wylicza średnie tempo zużycia (g/tydzień) i podpowiada datę „Zamów do” z uwzględnieniem czasu dostawy (<code>reorder_lead_days</code>). Jednym kliknięciem dodasz kończącą się szpulę (lub Refill) na Listę Zakupów z linkami do sklepów.</li>
  </ul>

  <h3>5.2 Suszenie filamentu, timery i higrometr AMS</h3>
  <ul>
    <li>Każdy materiał ma własny interwał suszenia (<code>dry_days_pa_tpu</code> = 3 dni, <code>dry_days_petg_abs</code> = 7 dni, <code>dry_days_pla</code> = 30 dni — albo indywidualnie na szpuli).</li>
    <li>Uruchomienie timera suszarki (np. 4h / 55°C) odlicza czas w tle na PC i Androidzie, wysyła powiadomienie po zakończeniu i zapisuje pełną historię suszeń. Dostępny przycisk <strong>Drzemka 3 dni</strong>.</li>
    <li>Na zamkniętych AMS (AMS / AMS 2 Pro / AMS HT) przekroczenie progu <code>ams_humidity_alert_pct</code> wyzwala alert wilgotności (z 6-godzinnym cooldownem i 5% histerezy; otwarty AMS Lite jest inteligentnie pomijany).</li>
  </ul>

  <h3>5.3 Skanery: QR, NFC, kody kreskowe EAN/UPC i AI Skaner Etykiet (Gemini Vision)</h3>
  <ul>
    <li><strong>Etykiety QR/NFC do wydruku (<code>/spools/labels</code>):</strong> generuj gotowe do druku naklejki QR na szpule; na Androidzie zapisuj tagi NFC NTAG213/215 jednym zbliżeniem telefonu — późniejsze przyłożenie telefonu natychmiast otwiera kartę szpuli lub przypisuje ją do slotu AMS.</li>
    <li><strong>Kody kreskowe EAN/UPC + AI Skaner Etykiet:</strong> zeskanuj kod z pudełka filamentu lub zrób zdjęcie etykiety (Google Gemini Vision API działa na PC oraz na Androidzie w Wi-Fi i 4G/5G), aby automatycznie uzupełnić markę, materiał, kolor, wagę i temperatury.</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 6 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 6 • Precyzyjne Liczenie Filamentu v2</div>
  <h2>Silnik Rozliczania Filamentu v2, Ważenie i 4 Twarde Bezpieczniki</h2>
  <p>W wersji v{VERSION} rozliczanie gramów zostało podniesione do precyzji wagi kuchennej dzięki 5 współpracującym mechanizmom oraz <strong>4 żelaznym bezpiecznikom gwarantującym ZERO podwójnego liczenia tego samego odpadu</strong>:</p>

  <table>
    <thead><tr><th style="width:27%">Mechanizm v2</th><th style="width:45%">Jak działa w praktyce</th><th style="width:28%">Ustawienia / Endpoint</th></tr></thead>
    <tbody>
      <tr><td><strong>1. Dynamiczny narzut startowy z G-code + M983</strong></td><td>Zamiast stałego ryczałtu 1,5 g analizuje realną ekstruzję przed 1. warstwą w <code>.gcode.3mf</code> (np. ~0,34 g przy Turbo Start / Poop Saver vs ~2,3–2,5 g przy starcie fabrycznym z kalibracją <code>M983</code>). Na żywo weryfikuje też etap <code>stg_cur == 8</code> (odznaczenie Flow Dynamics w Bambu Studio nie doliczy niepotrzebnych 0,95 g!).</td><td><code>dynamic_gcode_overhead</code> (WŁ.), <code>m983_flow_cal_overhead_g</code> (0,95 g), fallback <code>per_print_overhead_g</code> (1,5 g)</td></tr>
      <tr><td><strong>2. Ręczne Load / Purge poza drukiem (<code>stg_cur==24</code>)</strong></td><td>Gdy drukarka jest w stanie <code>IDLE</code> i wykonasz ręczne załadowanie/przepłukanie z menu drukarki lub Handy, SpoolPilot po zakończeniu cyklu automatycznie odejmie mały odpad (domyślnie 1,0 g) z aktywnego slotu AMS/zewnętrznego (z poszanowaniem Dryer Feed Bypass i 12-sekundowym debouncem). <strong>Nigdy nie uruchamia się w trakcie druku!</strong></td><td><code>track_manual_load_purge</code> (WŁ.), <code>manual_load_purge_g</code> (1,0 g), wpis <code>manual_purge</code> w historii szpuli</td></tr>
      <tr><td><strong>3. Korekta gęstości + Auto-kalibracja per materiał</strong></td><td>Uwzględnia stosunek <code>gęstość_szpuli / gęstość_slicera</code> (np. PLA Matte 1,32 vs Generic PLA 1,24 = +6,45% dokładności!). Osobna samokalibracja EMA (<code>α=0,30</code>) uczy się strat oddzielnie dla <code>PLA</code>, <code>PLA MATTE</code>, <code>PLA-CF</code>, <code>PETG</code>, <code>TPU</code> itd. — ważenie PETG nie psuje współczynnika PLA.</td><td><code>use_density_correction</code> (WŁ.), <code>per_material_calibration</code> (WŁ.), pole <code>density_g_cm3</code> na szpuli</td></tr>
      <tr><td><strong>4. Osobny licznik zmian koloru AMS</strong></td><td>Oddziela procentowy mnożnik druku od mikro-odpadu mechanicznego (cięcie/końcówka) na każdą zmianę koloru AMS (domyślnie 0,10 g/zmiana — nie dubluje objętości płukania już policzonej przez slicer!). Przy anulowanym wydruku zlicza wyłącznie zmiany wykonane do warstwy przerwania.</td><td><code>ams_change_waste_g</code> (0,10 g/zmiana)</td></tr>
      <tr><td><strong>5. Indywidualna tara nowej pełnej szpuli (1000 g)</strong></td><td>Połóż fabrycznie nową szpulę raz na wadze kuchennej (np. 1258 g dla 1000 g netto) w oknie Ważenia (PC i Android) → SpoolPilot wylicza i zapisuje dokładną tarę <strong>tej konkretnej rolki</strong> (<code>258,0 g</code>). Każde kolejne ważenie ma dokładność ±1 g!</td><td><code>POST /api/spools/{id}/calibrate-tare</code> oraz sekcja <em>Ważysz NOWĄ pełną szpulę?</em> w oknie Ważenia</td></tr>
    </tbody>
  </table>

  <div class="callout green">
    <div class="callout-title">4 Twarde Bezpieczniki (Zero Podwójnego Liczenia i Zero Rozjechania Kalibracji)</div>
    <ol style="margin-bottom:0">
      <li><strong>Albo pomiar z G-code, albo stały ryczałt — NIGDY oba naraz:</strong> stałe <code>per_print_overhead_g</code> (1,5 g) wchodzi wyłącznie wtedy, gdy brakło pliku <code>.gcode.3mf</code> (np. tryb Cloud bez FTPS) lub G-code nie zawiera ruchów startowych przed 1. warstwą.</li>
      <li><strong>Odrzucanie outlierów (&gt;12–15% różnicy):</strong> jeden pominięty wydruk offline albo wyrzucona końcówka nigdy nie zepsują współczynnika strat.</li>
      <li><strong>Wygładzanie EMA (α = 0,28–0,30) + twardy limit 0% – 6%:</strong> kalibracja zmienia się łagodnie i nigdy nie „odleci”.</li>
      <li><strong>Zero grzebania wstecz:</strong> kalibracja (w tym opcjonalny <em>Podgląd kalibracji z archiwalnych szpul ≥500 g i resztką 1–80 g</em> pod <code>GET /api/spools/calibration-preview</code>) działa wyłącznie na <strong>przyszłe</strong> wydruki — nigdy nie modyfikuje historii ani obecnych wag szpul.</li>
    </ol>
  </div>
</section>

<!-- ==================== ROZDZIAŁ 7 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 7 • Komplet Narzędzi AMS</div>
  <h2>Wszystkie Narzędzia AMS i Wykorzystanie Końcówki Szpuli do Zera</h2>
  <p>Wszystkie narzędzia AMS zebrano w jednej przejrzystej sekcji z zakładkami: na PC <strong>Biblioteka i Slicery → Zmiana koloru AMS</strong> (5 zakładek), a na Androidzie <strong>⋯ Więcej akcji → Zmiana koloru AMS</strong> (4 zakładki):</p>

  <table>
    <thead><tr><th style="width:23%">Narzędzie AMS</th><th style="width:20%">Zgodność z trybem</th><th style="width:57%">Zastosowanie i sposób działania</th></tr></thead>
    <tbody>
      <tr><td><strong>🥇 Spool-Finisher <code>.gcode.3mf</code> (z Auto-Importem!)</strong></td><td>✅ Cloud-Safe, ✅ Pełny LAN, ✅ Offline, ✅ Bambu RFID + AMS Lite!</td><td>Rozwiązuje blokadę RFID/AMS Lite przy kontynuacji <em>innym kolorem</em> bez pauzy! Kliknij <strong>⚡ Auto-Import i Analizuj</strong> (automatycznie pobiera najnowszy pocięty <code>.gcode.3mf</code> z aktywnego wydruku FTPS, Biblioteki 3D, Pobranych lub Slicera — albo <strong>📡 Pobierz z drukarki</strong>). Aplikacja wylicza dokładną warstwę przed końcem szpuli (z zapasem bezp.), wstrzykuje czystą zmianę <code>M620/T/M621</code>, przelicza <code>.md5</code>, aktualizuje <code>slice_info.config</code> i automatycznie zapisuje plik do Biblioteki 3D (1 klik → Bambu Connect).</td></tr>
      <tr><td><strong>⚡ 1-Klik Smart 0 g Auto-Refill</strong></td><td>🔓 Pełny LAN (automat) lub 🛡️ Cloud-Safe (prowadzony)</td><td>Włącza firmware <em>AMS Filament Backup</em> i tymczasowo klonuje kolor/profil kończącego się slotu na slot zapasowy dowolnego koloru, zjeżdżając starą szpulę do 0 g. Po wydruku <strong>automatycznie przywraca prawdziwy kolor i odczyt RFID</strong>!</td></tr>
      <tr><td><strong>🔥 Podajnik z Suszarki (Dryer Feed Bypass)</strong></td><td>✅ Cloud-Safe (programowy) i 🔓 Pełny LAN (+ RFID)</td><td>Masz na uchwycie AMS Lite szpulę Bambu RFID, a chcesz puścić filament wprost z zewnętrznej suszarki (Sunlu S2 / Space Pi) do tego samego wlotu bez zdejmowania szpuli z uchwytu? Włącz Dryer Feed Bypass: SpoolPilot parkuje szpulę z uchwytu, rozlicza 100% gramów i Pre-Flight na szpuli z suszarki (w Cloud-Safe zero błędów na drukarce!), a po druku 1 klikiem przywraca szpulę z uchwytu.</td></tr>
      <tr><td><strong>🔄 Podmiana w Pauzie (Pause Swap)</strong></td><td>✅ Cloud-Safe i 🔓 Pełny LAN</td><td>Gdy wydruk zatrzymał się na braku filamentu i fizycznie zakładasz nową szpulę w ten sam slot: wpisujesz aktualny % postępu, a SpoolPilot archiwizuje pustą szpulę (0 g + samokalibracja) i dzieli gramy trwającego wydruku proporcjonalnie między starą a nową szpulę.</td></tr>
      <tr><td><strong>📡 Wirtualny RFID &amp; 🔓 AMS Lite Unlock</strong></td><td>🔓 Pełny LAN (Developer Mode)</td><td>Jednym kliknięciem zapisuje do dowolnego slotu AMS kolor, profil (<code>tray_info_idx</code>), temperatury min/max oraz K-Factor (Pressure Advance) z magazynu SpoolPilot. Funkcja <em>AMS Lite Unlock</em> wyłącza <code>tray_read_option</code>, pozwalając na klonowanie slotu nawet przy oryginalnych szpulach RFID po wysunięciu/wsunięciu końcówki na 3 cm.</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== ROZDZIAŁ 8 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 8 • Hybrydowe Chłodzenie Stołu PEI</div>
  <h2>Chłodzenie Stołu Po Wydruku: G-code vs LAN MQTT, Tryb Hybrydowy i A1 / A1 mini</h2>
  <p>SpoolPilot nigdy nie używa niebezpiecznej komendy <code>M190 R</code> (która w firmware Bambu Lab wywołuje błąd HMS). Zamiast tego oferuje <strong>dwa uzupełniające się systemy chłodzenia — i możesz włączyć OBA JEDNOCZEŚNIE (Tryb Hybrydowy)!</strong></p>

  <table>
    <thead><tr><th style="width:24%">System chłodzenia</th><th style="width:22%">Gdzie włączyć</th><th style="width:54%">Jak działa i kiedy się sprawdza</th></tr></thead>
    <tbody>
      <tr><td><strong>1. Chłodzenie w G-code (<code>machine_end_gcode</code>)</strong></td><td>G-code Studio → Kreator → <em>Chłodzenie stołu (G-code)</em></td><td>Wypala bezpieczną sekwencję nad wydrukiem + czasówkę <code>G4 S...</code> z nawiewem 100% w samym profilu drukarki / pliku <code>.3mf</code>. <strong>Działa w 100% w trybie Cloud-Safe oraz przy WYŁĄCZONYM PC i telefonie!</strong></td></tr>
      <tr><td><strong>2. Chłodzenie na żywo LAN MQTT</strong></td><td>Ustawienia (PC i Android) → <em>Keep cooling fan ON until bed cools</em> + próg °C (np. 35°C)</td><td>Po zakończeniu wydruku monitoruje realny termistor stołu po LAN MQTT, utrzymując nawiew 100% (z bezpiecznikiem 25 min) aż stół fizycznie spadnie do zadanej temperatury, po czym wyłącza wentylator i parkuje. Wymaga włączonego PC + Pełnego LAN Developer Mode.</td></tr>
      <tr><td><strong>3. Tryb Hybrydowy (OBA NARAZ!)</strong></td><td>Kreator G-code Studio → przycisk <strong>⚡ Włącz oba (Hybryda)</strong></td><td>W Cloud-Safe lub przy wyłączonym PC wykonuje się pełna autonomiczna czasówka G-code i głowica czysto parkuje. W Pełnym LAN + PC ON, jeśli po czasówce G-code stół nadal ma powyżej zadanej °C, LAN MQTT bezpiecznie podnosi Z (<code>ZUP</code>), wraca nad wydruk (<code>ZHOVER +10 mm</code>), dogasza omiataniem do dokładnej temperatury termistora, parkuje i wykonuje <code>M18</code>! <strong>Zero konfliktów i zero uwięzionej głowicy!</strong></td></tr>
    </tbody>
  </table>

  <div class="callout amber">
    <div class="callout-title">Dlaczego w opisach A1 / A1 mini pojawia się „ciche chłodzenie pasywne”?</div>
    Na drukarkach z otwartą ramą (A1 / A1 mini) nadmuch części (<code>P1</code>) nad samym wydrukiem świetnie chłodzi stół PEI. Wyjątkiem są <strong>dwie konkretne sytuacje</strong>:
    <ul style="margin-bottom:0">
      <li><strong>Model bardzo wysoki sięgający sufitu osi Z</strong> (&gt;175 mm na A1 mini lub &gt;251 mm na A1): brak miejsca na bezpieczne uniesienie dyszy nad wydruk, a włączanie <code>P1</code> na 100% nad gumowym czyścikiem na krawędzi stołu nie chłodzi płyty i tylko głośno wyje — dlatego SpoolPilot automatycznie wybiera ciche pasywne stygnięcie + powiadomienie z termistora.</li>
      <li><strong>Tryb Cloud-Safe (zablokowany zapis MQTT):</strong> jeśli nie masz chłodzenia w G-code, SpoolPilot nie wysyła zablokowanych komend wentylatora MQTT (zero błędów HMS), tylko czeka na realny termistor stołu i powiadamia Cię, gdy płyta osiągnie ≤35°C.</li>
    </ul>
  </div>
</section>

<!-- ==================== ROZDZIAŁ 9 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 9 • G-code Studio: Biblioteka Profili i Anti-Knock</div>
  <h2>98 Presetów, 124 Profile Dysz (0.2–0.8 mm) z Tree Support Anti-Knock i 27 Filamentów</h2>
  <p><strong>G-code Studio</strong> działa w 100% na PC oraz <strong>w 100% OFFLINE na Androidzie</strong> (identyczny katalog zsynchronizowany przez <code>export_gcode_studio_offline.py</code>). Wszystkie presety i profile można wgrywać jednym kliknięciem prosto do Bambu Studio / OrcaSlicer albo wstrzykiwać bezpośrednio w plik <code>.3mf</code> / <code>.gcode</code>.</p>

  <h3>9.1 Rozkład 124 profili procesu (dysz) i wbudowany pełnopredkościowy Anti-Knock</h3>
  <table>
    <thead><tr><th style="width:18%">Średnica dyszy</th><th style="width:14%">Liczba profili</th><th style="width:68%">Zakres zastosowań i wbudowana ochrona podpór drzewiastych</th></tr></thead>
    <tbody>
      <tr><td><strong>0.2 mm</strong></td><td>30 profili</td><td>Figurki, miniatury, mikrotekst, biżuteria, litofany (warstwy 0.06–0.14 mm) z pełną stabilizacją cienkich gałęzi drzew.</td></tr>
      <tr><td><strong>0.4 mm</strong></td><td>31 profili</td><td>Uniwersalne profile jakościowe, szybkie, wytrzymałościowe, mechaniczne, tryb wazy i wielokolorowe AMS.</td></tr>
      <tr><td><strong>0.6 mm</strong></td><td>33 profile</td><td>Szybkie części użytkowe, Gridfinity, obudowy, materiały z włóknem (PLA-CF, PETG-CF, PA6-CF).</td></tr>
      <tr><td><strong>0.8 mm</strong></td><td>30 profili</td><td>Masywne elementy konstrukcyjne, szybkie prototypy, donice, grube ścianki i wysoki przepływ.</td></tr>
    </tbody>
  </table>

  <div class="callout green">
    <div class="callout-title">Pełnopredkościowy Tree Support Anti-Knock (0% zwalniania wydruku!) w KAŻDYM profilu</div>
    Łamanie podpór drzewiastych (szczególnie na A1 / A1 mini z ruchomym stołem Y) eliminuje się <strong>bez zwalniania prędkości druku</strong> — SpoolPilot ma tę ochronę wbudowaną fabrycznie we <strong>wszystkich 119 profilach nie-wazowych</strong> (ze 124 łącznie) oraz we <strong>wszystkich 27 profilach filamentów</strong>:
    <ul style="margin-bottom:0">
      <li><strong>Niekolizyjne wypełnienie:</strong> wyłącznie <code>gyroid</code> lub <code>crosshatch</code> (zero krzyżującego się <em>Grid/Cubic</em> zahaczającego o dyszę).</li>
      <li><strong>Wzmocniona geometria drzew:</strong> <code>tree_support_wall_count = 2</code>, kołnierz <code>tree_support_brim_width = 7–8 mm</code>, kąt 40°, bezpieczna średnica pnia i dystans Z <code>0.20–0.22 mm</code>.</li>
      <li><strong><code>reduce_crossing_wall = 1</code> + <code>reduce_infill_retraction = 0</code>:</strong> dysza omija ściany i wykonuje czysty Z-Hop przy każdym przelocie.</li>
      <li><strong>27 profili filamentów ze Spiral / Slope Lift Z-Hop:</strong> <code>0.5 mm Spiral Lift</code> dla PLA, <code>0.6 mm Spiral Lift</code> dla PETG i kompozytów (CF/ABS/ASA/PA), <code>0.4 mm Slope Lift</code> dla miękkiego TPU — głowica przelatuje nad podwiniętymi czubkami bez zmniejszania prędkości druku!</li>
      <li><strong>Dodatkowy preset 1-klik:</strong> <code>tree_support_antiknock</code> (98. preset) naprawia dowolny istniejący projekt <code>.3mf</code> z MakerWorld jednym kliknięciem!</li>
    </ul>
  </div>
</section>

<!-- ==================== ROZDZIAŁ 10 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 10 • G-code Studio Power Tools</div>
  <h2>Kreator Start/End, Wieże Kalibracyjne, Inspektor X-Ray, Zdarzenia, Melodie i Makra</h2>
  <p>Wszystkie zaawansowane narzędzia Power Tools działają zarówno na PC, jak i offline na Androidzie (eksport gotowego <code>.gcode</code> / <code>.3mf</code> / szablonu):</p>
  <table>
    <thead><tr><th style="width:27%">Narzędzie G-code Studio</th><th style="width:73%">Możliwości i praktyczne zastosowanie</th></tr></thead>
    <tbody>
      <tr><td><strong>🧙 Kreator Start/End G-code + Diff vs Fabryczny</strong></td><td>5 gotowych szablonów (w tym <em>Turbo Start + Poop Saver</em> oszczędzający czas i ~1,1 g na każdym wydruku, <em>Cichy Start</em>, <em>Hybrydowe Chłodzenie</em>). Podgląd <strong>Diff vs Fabryczny</strong> podświetla na zielono/czerwono każdą zmienioną linię G-code przed zapisem profilu.</td></tr>
      <tr><td><strong>🗼 Pakiet Wież Kalibracyjnych</strong></td><td>Wstrzykuje dokładne kroki kalibracji bezpośrednio w dowolny plik <code>.3mf</code>, <code>.gcode.3mf</code> lub <code>.gcode</code>: <strong>PA K-Factor</strong> (<code>M900</code>), <strong>Flow %</strong> (<code>M221</code>), <strong>Prędkość %</strong> (<code>M220</code>), <strong>Wentylator %</strong> (<code>M106</code>) oraz <strong>Temperaturę</strong> (<code>M104</code>) — wraz z gotową <strong>tabelą linijki Z (mm → wartość)</strong> do odczytu suwmiarką.</td></tr>
      <tr><td><strong>🔬 Inspektor Warstw X-Ray &amp; Audyt Bezpieczeństwa</strong></td><td>Analizuje pocięty plik i rysuje 4 wykresy SVG (temperatura dyszy, stół, wentylator, prędkość/Z) oraz sprawdza <strong>10 sprzętowych reguł bezpieczeństwa</strong> (m.in. zakazane <code>M190 R</code>, przekroczenie limitu Z/X/Y drukarki, za wysoka temp. dyszy dla PTFE/materiału, brak chłodzenia, podejrzane retrakcje, brak powrotu <code>G90</code>).</td></tr>
      <tr><td><strong>🎯 Planer Zdarzeń Wielowarstwowych</strong></td><td>Dodaje dowolną liczbę zdarzeń po numerze warstwy lub wysokości <code>Z mm</code>: pauzy na włożenie magnesów/nakrętek (<code>M400 U1</code>), zmiany koloru <code>M600</code>, sygnały dźwiękowe <code>M1006</code> oraz dynamiczne zmiany temperatury, prędkości i nadmuchu.</td></tr>
      <tr><td><strong>🎵 Kompozytor Melodii M1006 &amp; Importer RTTTL</strong></td><td>12 wbudowanych melodii zakończenia wydruku + wizualny edytor nut (z regulacją głośności i podglądem Web Audio 100% offline!) + importer dzwonków RTTTL (np. Nokia/retro) oraz przycisk <strong>🧙 Wyślij do Kreatora End G-code</strong>.</td></tr>
      <tr><td><strong>🔧 4 Makra Serwisowe Offline</strong></td><td>Generuje gotowe pliki <code>.gcode</code> pod wybrany model drukarki: <strong>Cold-Pull</strong> (czyszczenie dyszy nylonem/PLA), <strong>Heat-Soak</strong> (wygrzewanie stołu/komory), <strong>Bezpieczna Wymiana Dyszy</strong> (parkowanie z przodu) oraz <strong>Color-Flush Purge</strong> (przepłukanie po ciemnym filamencie).</td></tr>
      <tr><td><strong>📂 Menedżer Profili + Porównywarka JSON + Ściągawka</strong></td><td>Podgląd i usuwanie duplikatów profili Bambu/Orca, <strong>⚖️ Porównaj 2 Profile</strong> (kolorowy Diff parametrów JSON), eksport/import paczek <code>.zip</code> oraz przeszukiwalna <strong>Ściągawka 25 komend G-code Bambu Lab offline</strong>.</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== ROZDZIAŁ 11 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 11 • Wiedza, Biblioteka 3D i Slicery</div>
  <h2>53 Poradniki 3D, Print Doctor (12 Usterek), Biblioteka 3D i Most Slicerów</h2>

  <h3>11.1 53 Dwujęzyczne Poradniki 3D + Print Doctor + Tabele</h3>
  <ul>
    <li><strong>53 poradniki praktyczne (PL + EN):</strong> podzielone na tematyczne grupy (kalibracja, materiały PLA/PETG/TPU/ABS/PA-CF, dysze 0.2–0.8 mm, podpory drzewiaste, AMS, suszenie, adhezja PEI, mechanika i gwinty, bezpieczeństwo). Zawierają m.in. dedykowany <strong>Poradnik #53</strong> o eliminacji łamania podpór drzewiastych bez zwalniania.</li>
    <li><strong>Print Doctor (12 najczęstszych usterek druku):</strong> interaktywna diagnostyka objaw → przyczyna → gotowe parametry naprawy (m.in. łamanie podpór drzewiastych, nitkowanie, podwijanie narożników, szew Z, słaba pierwsza warstwa, zatykanie dyszy).</li>
    <li><strong>Narzędzia pomocnicze:</strong> tabela luzów pod śruby metryczne M2–M8 i wkładki termoplastyczne oraz interaktywna <strong>Porównywarka Materiałów</strong> (wytrzymałość, temperatura HDT, elastyczność, wymagania suszenia).</li>
  </ul>

  <h3>11.2 Biblioteka 3D, Obserwator Pobranych, Pre-Flight Check i Most Slicerów</h3>
  <ul>
    <li><strong>Obserwator folderu Pobrane (<code>watch_windows_downloads</code>):</strong> automatycznie przechwytuje pobrane pliki <code>.stl</code>, <code>.3mf</code>, <code>.gcode.3mf</code>, <code>.step</code>, <code>.obj</code> i archiwa <code>.zip</code> (np. z Thingiverse/Cults3D), renderuje izometryczną miniaturę 3D, oblicza wymiary X×Y×Z mm, objętość cm³, dopasowanie do stołu A1 mini oraz szacowane gramy. Zabezpieczony przez sprawdzenie strumienia <code>Zone.Identifier</code>, dzięki czemu nie dubluje plików otwieranych bezpośrednio przez MakerWorld → Bambu Studio.</li>
    <li><strong>Pre-Flight Check <code>.3mf</code>:</strong> wrzuć pocięty <code>.gcode.3mf</code>, aby przed kliknięciem „Drukuj” porównać zapotrzebowanie każdego koloru z realnym stanem szpul w AMS (z uwzględnieniem marginesu dryfu) i wykryć niezgodność średnicy dyszy lub brak filamentu.</li>
    <li><strong>Most Slicerów (Bambu Studio, OrcaSlicer, PrusaSlicer, Creality Print):</strong> automatyczna synchronizacja aktywnych szpul, kolorów, cen/kg i profili kalibracji (Flow / PA K) wprost do presetów filamentów slicera (<code>studio_auto_sync_spools</code>, <code>export_all_slicers</code>) oraz inteligentne otwieranie modelu z wstrzyknięciem aktywnych slotów AMS (<code>studio_inject_ams_spools</code>).</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 12 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 12 • Warsztat, Biznes, Serwis i Eksploracja</div>
  <h2>Wyszukiwarka 3D, Kolejka, Zlecenia, Wycena, Statystyki, Serwis PEI i RPG</h2>
  <div class="two-col">
    <div class="box">
      <h4>🔍 Wyszukiwarka 3D i Odkrywanie (Tryb Ekspert)</h4>
      <p>Dwujęzyczna wyszukiwarka PL+EN (<code>search_bilingual_enabled</code>) przeszukująca jednocześnie <strong>6 silników</strong> (MakerWorld, Printables, Thingiverse z opcjonalnym tokenem API, Thangs, Cults3D, GrabCAD), spersonalizowane <em>Dla Ciebie (200+ modeli)</em> na bazie Twoich szpul i wydruków, 48 kategorii oraz 260 pomysłów (Blueprints).</p>
    </div>
    <div class="box">
      <h4>📋 Kolejka Wydruków i Zlecenia Klientów</h4>
      <p>Planuj serię wydruków z przypisaniem szpuli, modelu z Biblioteki 3D, priorytetu, klienta, wycenionej kwoty i flagi <em>Nocne Auto-Off</em>. Moduł <strong>Zleceń i ROI</strong> liczy przychód, koszt filamentu + prądu, czystą marżę i zwrot inwestycji zakupu drukarki (<code>printer_purchase_price_pln</code>).</p>
    </div>
    <div class="box">
      <h4>💰 Kalkulator Wyceny (1 klik z historii lub ręcznie)</h4>
      <p>Oblicza cenę dla klienta lub znajomego z uwzględnieniem: realnych gramów filamentu, ceny szpuli, zużycia prądu (w tym <strong>dwustrefowej taryfy nocnej</strong>), amortyzacji maszyny (zł/h), robocizny ręcznej, odpadu %, ryzyka nieudanego wydruku %, marży % i podatku VAT %.</p>
    </div>
    <div class="box">
      <h4>📊 Statystyki, Heatmapa 7×4 i Serwis PEI</h4>
      <p>Pełna historia wydruków z podziałem na sloty AMS, zdjęciem po wydruku, kosztem kWh i archiwum <code>.3mf</code>. Heatmapa aktywności 7×4, wycena magazynu, licznik motogodzin, harmonogram konserwacji (smarowanie osi, czyszczenie dyszy, paski) z wyprzedzeniem <code>maintenance_warn_before_hours</code> oraz licznik wydruków od mycia płyty PEI (<code>pei_wash_interval_prints</code>).</p>
    </div>
  </div>
  <p style="margin-top:6px"><strong>🏆 RPG i Gamifikacja (opcjonalna, ukrywana w Trybie Czystym):</strong> 156 celów i wyzwań warsztatowych, rangi, serie drukowania (streaks) oraz odznaki XP za kalibracje, suszenie i bezbłędne wydruki — w pełni wyłączalne przełącznikiem <code>gamification_enabled</code>.</p>
</section>

<!-- ==================== ROZDZIAŁ 13 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 13 • Automatyka, Alerty i Flota Multi-Vendor</div>
  <h2>Gniazdka Smart Plug, Powiadomienia, Cisza Nocna i Obsługa Wielu Drukarek</h2>

  <h3>13.1 Gniazdka Smart Plug i Bezpieczne Nocne Auto-Off</h3>
  <ul>
    <li><strong>7 obsługiwanych integracji (PC + Android 100% parytetu):</strong> <code>Shelly</code> (Gen1/Gen2/Gen3), <code>Tasmota</code>, <code>TP-Link Tapo</code>, <code>TP-Link Kasa</code>, <code>Tuya</code> (Local Key + Device ID), <code>Home Assistant</code> oraz własny <code>Webhook</code> (zabezpieczony przed SSRF).</li>
    <li><strong>Nocne Auto-Off (<code>smart_plug_auto_off_night</code>):</strong> po zakończeniu wydruku SpoolPilot <strong>nigdy nie odcina prądu na gorącej głowicy</strong> — czeka aż temperatura dyszy spadnie poniżej bezpiecznego progu <code>smart_plug_off_nozzle_c</code> (domyślnie 50°C), z ochroną przed błędnymi odczytami <code>NaN</code>, po czym bezpiecznie wyłącza zasilanie drukarki.</li>
  </ul>

  <h3>13.2 Kanały powiadomień i Cisza Nocna</h3>
  <ul>
    <li><strong>4 kanały równolegle:</strong> natywne powiadomienia Windows Toast, centrum powiadomień w przeglądarce (+ opcjonalny dźwięk i lektor głosowy TTS), <strong>ntfy.sh</strong> (push na telefon bez konta) oraz <strong>Discord Webhook</strong>.</li>
    <li><strong>Cisza Nocna (<code>quiet_hours_enabled</code>, domyślnie 22:00–07:00):</strong> wycisza niekrytyczne powiadomienia (kamienie milowe, etapy) w nocy, przepuszczając zawsze alarmy bezpieczeństwa (AI Spaghetti Guard).</li>
  </ul>

  <h3>13.3 Flota Multi-Vendor (45 presetów, przełączanie 1 klikiem)</h3>
  <table>
    <thead><tr><th style="width:22%">Sterownik</th><th style="width:26%">Protokół</th><th style="width:52%">Zakres obsługi</th></tr></thead>
    <tbody>
      <tr><td><strong>Bambu Lab (Verified)</strong></td><td>LAN MQTT (8883) + FTPS (990) + Cloud API</td><td>Pełna telemetria, AMS/AMS Lite/AMS 2 Pro/AMS HT, H2D dual-nozzle, <code>.gcode.3mf</code>, kamera, LED, Cloud-Safe i Developer Mode.</td></tr>
      <tr><td><strong>Klipper / Moonraker</strong></td><td>HTTP REST (domyślny port 7125)</td><td>Telemetria, dokładne <code>filament_used_mm → g</code> z gęstością szpuli, pauza/wznów/stop, kamera MJPEG/snapshot dla AI Guard.</td></tr>
      <tr><td><strong>PrusaLink</strong></td><td>REST API v1 (klucz API)</td><td>Obsługa Prusa MK4/MK4S, Core One, XL, Mini+ — status, temperatury, postęp, sterowanie i rozliczanie zamontowanej szpuli.</td></tr>
      <tr><td><strong>OctoPrint / Marlin</strong></td><td>OctoPrint REST API (klucz API)</td><td>Uniwersalne wsparcie dla drukarek Marlin/Ender/Anycubic/Artillery z kamerą i rozliczaniem gramów.</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== ROZDZIAŁ 14 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 14 • Elgato Stream Deck</div>
  <h2>Wtyczka Elgato Stream Deck SDK v2 (6 Kafelków Na Żywo)</h2>
  <p>Pobierz <code>SpoolPilot-StreamDeck-v{VERSION}.streamDeckPlugin</code> z GitHub Releases i kliknij dwukrotnie — wtyczka zainstaluje się automatycznie w aplikacji Elgato Stream Deck. W inspektorze kafelka podaj adres serwera PC (domyślnie <code>http://127.0.0.1:8090</code> lub adres LAN IPv4/IPv6 w nawiasach) i opcjonalny token parowania.</p>
  <table>
    <thead><tr><th style="width:26%">Kafelek (UUID)</th><th style="width:30%">Wyświetlanie na żywo (SVG)</th><th style="width:44%">Akcja po naciśnięciu przycisku</th></tr></thead>
    <tbody>
      <tr><td><strong>Print Progress &amp; ETA</strong><br><code>com.spoolpilot.progress</code></td><td>Pierścień postępu %, aktualna warstwa, pozostały czas ETA lub status Offline/Gotowa.</td><td>Odświeża natychmiast telemetrię i otwiera panel LIVE SpoolPilot.</td></tr>
      <tr><td><strong>Nozzle &amp; Bed Temps</strong><br><code>com.spoolpilot.temps</code></td><td>Na żywo temperatury dyszy i stołu PEI (w °C lub °F) z kolorowym wskaźnikiem nagrzewania.</td><td>Szybki podgląd / uzbrojenie chłodzenia stołu PEI.</td></tr>
      <tr><td><strong>Spool / AMS Slot</strong><br><code>com.spoolpilot.spool</code></td><td>Kolor, materiał i pozostałe gramy wybranego slotu AMS (A1–D4 lub szpula zewnętrzna).</td><td>Przełącza widok lub otwiera szybkie ważenie wybranego slotu.</td></tr>
      <tr><td><strong>Chamber LED</strong><br><code>com.spoolpilot.led</code></td><td>Stan oświetlenia komory/głowicy (WŁ./WYŁ.).</td><td>Przełącza światło LED (<code>ledctrl</code>) — <strong>działa nawet w trybie Cloud-Safe!</strong></td></tr>
      <tr><td><strong>Safe Pause / Resume</strong><br><code>com.spoolpilot.pause</code></td><td>Aktualny stan druku (Drukuje / Pauza).</td><td><strong>Bezpieczna pauza z podwójnym kliknięciem</strong> (chroni przed przypadkowym wciśnięciem łokciem!).</td></tr>
      <tr><td><strong>AI Spaghetti Guard</strong><br><code>com.spoolpilot.aiguard</code></td><td>Status strażnika AI i wynik ostatniej inspekcji.</td><td>Wyzwala natychmiastowy skan pojedynczej klatki kamery AI Guard.</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== ROZDZIAŁ 15 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 15 • Wszystkie 131 Ustawień, Kopie i Aktualizator</div>
  <h2>Kompletny Wykaz 131 Ustawień (PC ↔ Android 100%), Kopie Zapasowe i Auto-Updater</h2>
  <p>Na górze Ustawień (PC i Android) znajdują się <strong>Podstawowe ustawienia codzienne</strong> (Tryb Czysty/Ekspert, Motyw, Język, Drukarka + Tryb MQTT), a pozostałe opcje zgrupowano w zwijanych akordeonach. Wpisanie dowolnego słowa (np. <code>m983</code>, <code>tuya</code>, <code>webdav</code>, <code>tara</code>) w wyszukiwarce Ustawień <strong>automatycznie rozwija pasujące akordeony i podświetla szukane pole</strong>!</p>

  <table class="small-table">
    <thead><tr><th style="width:22%">Kategoria</th><th style="width:78%">Wszystkie 131 kluczy ustawień (synchronizowane PC Windows ↔ Android)</th></tr></thead>
    <tbody>
      <tr><td><strong>Wygląd, Język i Tryb (7)</strong></td><td><code>language</code> (EN/PL/DE/ES/FR/CS), <code>ui_experience_mode</code> (<code>clean</code>/<code>expert</code>), <code>ui_theme</code> (<code>dark</code>/<code>oled</code>/<code>light</code>), <code>ui_density</code> (<code>comfortable</code>/<code>compact</code>), <code>temp_unit</code> (<code>C</code>/<code>F</code>), <code>gamification_enabled</code>, <code>voice_tts_enabled</code>.</td></tr>
      <tr><td><strong>Precyzyjne Liczenie Filamentu v2 (14)</strong></td><td><code>dynamic_gcode_overhead</code>, <code>m983_flow_cal_overhead_g</code>, <code>per_print_overhead_g</code>, <code>waste_multiplier_pct</code>, <code>auto_calibrate_waste_factor</code>, <code>per_material_calibration</code>, <code>use_density_correction</code>, <code>ams_change_waste_g</code>, <code>track_manual_load_purge</code>, <code>manual_load_purge_g</code>, <code>material_waste_factors_json</code>, <code>waste_calibration_samples</code>, <code>waste_last_calibrated_at</code>, <code>waste_last_drift_g</code>.</td></tr>
      <tr><td><strong>Szpule, Suszenie i Serwis (13)</strong></td><td><code>low_spool_threshold_g</code>, <code>auto_archive_empty_g</code>, <code>default_spool_tare_g</code>, <code>default_filament_diameter_mm</code>, <code>extra_reusable_spools</code>, <code>reorder_lead_days</code>, <code>dry_days_pa_tpu</code>, <code>dry_days_petg_abs</code>, <code>dry_days_petg_tpu</code>, <code>dry_days_pla</code>, <code>prints_since_pei_wash</code>, <code>pei_wash_interval_prints</code>, <code>maintenance_warn_before_hours</code>.</td></tr>
      <tr><td><strong>Stawki, Prąd i Wycena (15)</strong></td><td><code>currency</code> (PLN/EUR/USD/GBP/CZK), <code>default_cost_per_kg</code>, <code>energy_cost_per_kwh</code>, <code>energy_night_tariff_enabled</code>, <code>energy_night_rate_kwh</code>, <code>energy_night_start</code>, <code>energy_night_end</code>, <code>printer_avg_watts</code>, <code>machine_depreciation_pln_h</code>, <code>labor_rate_pln_h</code>, <code>printer_purchase_price_pln</code>, <code>quote_default_margin_pct</code>, <code>quote_default_vat_pct</code>, <code>quote_default_waste_pct</code>, <code>quote_default_risk_pct</code>.</td></tr>
      <tr><td><strong>Automatyka Drukarki i Chmura (11)</strong></td><td><code>active_fan_until_bed_cooled</code>, <code>bed_cooled_temp_c</code>, <code>auto_clear_finished_after_cooldown</code>, <code>blink_led_on_finish</code>, <code>auto_finish_photo</code>, <code>cloud_sync_enabled</code>, <code>cloud_sync_interval_sec</code>, <code>bambu_cloud_region</code>, <code>auto_create_rfid_spools</code>, <code>start_with_windows</code>, <code>close_to_tray</code>.</td></tr>
      <tr><td><strong>AI Spaghetti Guard i Smart Plug (15)</strong></td><td><code>ai_guard_enabled</code>, <code>ai_guard_interval_sec</code>, <code>ai_guard_sensitivity</code>, <code>ai_guard_auto_pause</code>, <code>ai_guard_auto_light</code>, <code>gemini_api_key</code>, <code>smart_plug_enabled</code>, <code>smart_plug_type</code> (7 typów), <code>smart_plug_ip</code>, <code>smart_plug_user</code>, <code>smart_plug_password</code>, <code>smart_plug_device_id</code>, <code>smart_plug_local_key</code>, <code>smart_plug_auto_off_night</code>, <code>smart_plug_off_nozzle_c</code>.</td></tr>
      <tr><td><strong>Powiadomienia i Cisza Nocna (20)</strong></td><td><code>quiet_hours_enabled</code>, <code>quiet_hours_start</code>, <code>quiet_hours_end</code>, <code>notify_windows_toast</code>, <code>notify_browser</code>, <code>notify_sound</code>, <code>notify_print_finish</code>, <code>notify_print_failed</code>, <code>notify_stage_changes</code>, <code>notify_progress_milestones</code>, <code>notify_bed_cooled</code>, <code>notify_drying_reminder</code>, <code>notify_low_spool</code>, <code>notify_maintenance_due</code>, <code>notify_ams_humidity</code>, <code>ams_humidity_alert_pct</code>, <code>notify_printer_offline</code>, <code>notify_printer_online</code>, <code>ntfy_topic</code>, <code>discord_webhook_url</code>.</td></tr>
      <tr><td><strong>Slicery, Pobrane i Wyszukiwarka (16)</strong></td><td><code>preferred_slicer</code>, <code>export_all_slicers</code>, <code>watch_windows_downloads</code>, <code>auto_open_caught_in_studio</code>, <code>studio_inject_ams_spools</code>, <code>studio_auto_sync_spools</code>, <code>studio_sync_interval_min</code>, <code>studio_weight_in_preset_name</code>, <code>last_studio_sync_at</code>, <code>last_studio_filament_sync_at</code>, <code>last_studio_sync_count</code>, <code>last_studio_filament_sync_count</code>, <code>search_bilingual_enabled</code>, <code>search_default_sort</code> (<code>smart</code>/<code>popular</code>/<code>newest</code>), <code>rec_preferred_themes</code>, <code>thingiverse_api_token</code>.</td></tr>
      <tr><td><strong>Kopie Zapasowe, CSV i Aktualizacje (20)</strong></td><td><code>backup_auto_enabled</code>, <code>backup_interval_hours</code>, <code>backup_after_print</code>, <code>backup_keep_count</code>, <code>backup_include_thumbnails</code>, <code>backup_local_dir</code>, <code>backup_sync_documents_local</code>, <code>backup_sync_gdrive_local</code>, <code>backup_sync_onedrive_local</code>, <code>backup_sync_dropbox_local</code>, <code>backup_sync_mega_local</code>, <code>dropbox_access_token</code>, <code>webdav_url</code>, <code>webdav_user</code>, <code>webdav_password</code>, <code>last_backup_at</code>, <code>last_backup_path</code>, <code>csv_delimiter</code> (<code>;</code>/<code>,</code>), <code>auto_check_updates</code>, <code>update_channel</code> (<code>stable</code>/<code>alpha</code>).</td></tr>
    </tbody>
  </table>

  <h3>15.1 Kopie zapasowe (.zip SHA-256) i Auto-Aktualizator (Stable vs Alpha)</h3>
  <ul>
    <li><strong>Kopie <code>.zip</code> z weryfikacją SHA-256:</strong> tworzone automatycznie po każdym wydruku (<code>backup_after_print</code>), cyklicznie i na żądanie — replikowane równolegle do folderu Dokumenty, lokalnych dysków Google Drive / OneDrive / Dropbox / MEGA oraz na zdalny <strong>WebDAV</strong> (Nextcloud/Synology) lub Dropbox API. Eksport CSV (historia, szpule, zlecenia) obsługuje separator średnika <code>;</code> dla polskiego Excela.</li>
    <li><strong>Auto-Aktualizator 1-klik (PC i Android):</strong> sprawdza GitHub Releases na kanale <strong>Stable</strong> (zalecany) lub <strong>Alpha</strong>, weryfikuje podpis i pobiera instalator <code>.exe</code> lub <code>.apk</code> jednym kliknięciem z automatyczną kopią bazy przed aktualizacją.</li>
  </ul>
</section>

<!-- ==================== ROZDZIAŁ 16 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Rozdział 16 • FAQ i Rozwiązywanie Problemów</div>
  <h2>Najczęstsze Pytania, Diagnostyka Problemów i Skróty Klawiszowe</h2>

  <h3>16.1 Rozwiązywanie najczęstszych problemów</h3>
  <table>
    <thead><tr><th style="width:30%">Problem / Pytanie</th><th style="width:70%">Pewne rozwiązanie w SpoolPilot v{VERSION}</th></tr></thead>
    <tbody>
      <tr><td><strong>Końcówka szpuli z oryginalnym Bambu RFID na A1 mini + AMS Lite — jak dokończyć innym kolorem?</strong></td><td>Użyj <strong>🥇 Spool-Finisher <code>.gcode.3mf</code></strong> (PC lub Android → <em>Zmiana koloru AMS</em>). Kliknij <strong>⚡ Auto-Import i Analizuj</strong> (pobiera ostatni pocięty plik z drukarki/Biblioteki/Pobranych) i <strong>✨ Zbuduj</strong>. Działa w 100% z RFID, AMS Lite i trybem Cloud-Safe — zero pauz i zero przekładania rolek!</td></tr>
      <tr><td><strong>Błąd <code>HMS 0500_0500_0001_0007</code> na ekranie drukarki Bambu Lab</strong></td><td>Oznacza aktywne <em>Bambu Authorization Control</em> w nowym firmware przy połączeniu z chmurą. Kliknij pigułkę trybu MQTT w nagłówku LIVE i wybierz <strong>🛡️ Cloud-Safe</strong> (lub <strong>Auto</strong>). Błędy znikną natychmiast, a LED, telemetria, kamera, FTPS, liczenie gramów, Spool-Finisher i Dryer Feed będą działać dalej w 100%! Pełny zapis MQTT wymaga włączenia <em>LAN Only + Developer Mode</em> w menu drukarki.</td></tr>
      <tr><td><strong>Drukarka łamie lub przewraca podpory drzewiaste (szczególnie A1 / A1 mini)</strong></td><td>Użyj dowolnego ze <strong>119 nie-wazowych profili dysz SpoolPilot</strong> + jednego z <strong>27 profili filamentów ze Spiral Lift Z-Hop</strong> w G-code Studio (0% zwalniania wydruku!). Na gotowy projekt <code>.3mf</code> z MakerWorld użyj 1-klik presetu <code>tree_support_antiknock</code>. Szczegóły także w <em>Poradniku #53</em> i <em>Print Doctor</em>.</td></tr>
      <tr><td><strong>Android nie łączy się z serwerem PC po Wi-Fi lub LTE</strong></td><td>W sieci domowej sprawdź, czy PC ma otwarty port <code>8090</code> w Zaporze Windows (instalator dodaje regułę automatycznie) i zeskanuj ponownie <strong>📱 Paruj telefon</strong> (adres IP mógł się zmienić w routerze). Poza domem zainstaluj darmowy <strong>Tailscale</strong> na PC i telefonie i wpisz adres <code>http://100.x.y.z:8090</code> w Ustawieniach Androida — albo korzystaj z wbudowanego trybu 4G/5G Bambu Cloud.</td></tr>
      <tr><td><strong>Jak uzyskać dokładność wagi szpuli do ±1 g?</strong></td><td>Po zakupie nowej pełnej szpuli (1000 g) połóż ją raz na wadze kuchennej, otwórz okno Ważenia i użyj <strong>⚖️ Ważysz NOWĄ pełną szpulę? → Zapisz dokładną tarę</strong> (np. 1258 g → tara 258 g). Upewnij się też, że masz włączone <em>Precyzyjne liczenie v2</em> (dynamiczny narzut G-code, korekta gęstości, <code>stg_cur==24</code>, EMA per materiał). Przy końcu szpuli zawsze klikaj <strong>🏁 Skończyła się (0 g)</strong>, a nie zwykłe „Archiwizuj”.</td></tr>
      <tr><td><strong>Czy mogę skalibrować straty na podstawie wcześniej zużytych szpul z Archiwum?</strong></td><td>Tak — wejdź w <em>Ustawienia → Alerty, Stawki i Kalibracja → 🔬 Podgląd kalibracji z archiwalnych szpul</em>. SpoolPilot pokaże bezpieczny podgląd wyłącznie dla szpul z ≥500 g zużycia i realistyczną resztką 1–80 g (odrzucając anomalie &gt;12%), a po Twoim zatwierdzeniu zastosuje kalibrację wyłącznie na przyszłe wydruki.</td></tr>
    </tbody>
  </table>

  <div class="callout green" style="margin-top:8px">
    <div class="callout-title">⚡ Szybka Ściągawka Skrótów i Najważniejszych Kliknięć</div>
    <p style="margin:0">
      <code>Ctrl + K</code> — Globalna wyszukiwarka (wszystkie funkcje, szpule, wydruki, modele 3D) &nbsp;•&nbsp;
      <code>Klik w gramy szpuli</code> — Szybkie ważenie / kalibracja tary 1000 g &nbsp;•&nbsp;
      <code>Pigułka MQTT w nagłówku</code> — Szybka zmiana Cloud-Safe / Pełny LAN + tabela trybów &nbsp;•&nbsp;
      <code>✨ Tryb: Czysty / Ekspert</code> — 1-klik przełączanie widoku codziennego i pełnego &nbsp;•&nbsp;
      <code>📘 Instrukcja PDF</code> — Zawsze dostępna offline (PL: <code>/docs/manual_pl.pdf</code>, EN: <code>/docs/manual_en.pdf</code>).
    </p>
  </div>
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
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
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
                margin={"top": "14mm", "bottom": "14mm", "left": "12mm", "right": "12mm"},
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
        '<div style="width:100%;font-family:Segoe UI,DejaVu Sans,Arial,sans-serif;font-size:7.5pt;'
        'color:#64748b;padding:0 13mm;display:flex;justify-content:space-between;'
        'border-bottom:0.5px solid #e2e8f0;padding-bottom:3px;">'
        f'<span>SpoolPilot v{VERSION} — Kompletna Instrukcja Obsługi (PC, Android, Stream Deck)</span>'
        '<span>Pełna Dokumentacja (PL)</span>'
        '</div>'
    )
    footer_tpl = (
        '<div style="width:100%;font-family:Segoe UI,DejaVu Sans,Arial,sans-serif;font-size:7.5pt;'
        'color:#64748b;padding:0 13mm;display:flex;justify-content:space-between;'
        'border-top:0.5px solid #e2e8f0;padding-top:3px;">'
        '<span>github.com/jakubwichnera87-byte/SpoolPilot</span>'
        '<span>Strona <span class="pageNumber"></span> z <span class="totalPages"></span></span>'
        '</div>'
    )
    return _render_html_to_pdf(html, OUT_PDF, header_tpl, footer_tpl)


if __name__ == "__main__":
    generate_pdf()
