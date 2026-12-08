#!/usr/bin/env python3
"""Generate the exhaustive English PC & Windows PDF Manual for SpoolPilot.

Output: docs/SpoolPilot_Manual_PC_Windows_EN.pdf
Covers ALL 19 chapters — every single SpoolPilot PC, Android, Multi-Vendor,
AMS, G-code Studio, AI Guard, Smart Plug, Pricing, and Sync feature in detail.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from generate_manual_pdf import VERSION, _render_html_to_pdf  # noqa: E402

OUT_PDF_EN = ROOT / "docs" / "SpoolPilot_Manual_PC_Windows_EN.pdf"


def build_manual_html_en() -> str:
    return rf"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>SpoolPilot v{VERSION} — Complete PC, Windows &amp; Android User Manual (EN)</title>
<style>
  @page {{ size: A4; margin: 15mm 13mm 15mm 13mm; }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", "DejaVu Sans", "Liberation Sans", Arial, sans-serif;
    color: #0f172a;
    background: #ffffff;
    font-size: 9.1pt;
    line-height: 1.44;
    margin: 0;
    padding: 0;
  }}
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
    margin-bottom: 12px;
  }}
  .cover h1 {{ font-size: 30pt; line-height: 1.12; margin: 0 0 10px 0; color: #ffffff; }}
  .cover h1 span {{ color: #00d25b; }}
  .cover-sub {{ font-size: 11.2pt; color: #cbd5e1; line-height: 1.48; margin-bottom: 16px; }}
  .cover-stats {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 9px; margin: 14px 0 18px 0; }}
  .cover-stat {{
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 10px;
    padding: 10px 9px;
  }}
  .cover-stat strong {{ display: block; font-size: 15pt; color: #4ade80; line-height: 1.15; }}
  .cover-stat span {{ font-size: 7.8pt; color: #cbd5e1; }}
  .cover-highlights {{
    background: rgba(0, 0, 0, 0.28);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-left: 4px solid #00d25b;
    border-radius: 10px;
    padding: 13px 15px;
    font-size: 8.8pt;
    color: #e2e8f0;
  }}
  .cover-highlights li {{ margin: 4px 0; }}
  .cover-foot {{
    display: flex;
    justify-content: space-between;
    font-size: 8.2pt;
    color: #94a3b8;
    border-top: 1px solid rgba(255, 255, 255, 0.14);
    padding-top: 10px;
  }}
  .chapter {{ page-break-before: always; }}
  .chapter.first {{ page-break-before: auto; }}
  .ch-kicker {{
    font-size: 7.8pt;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.9px;
    color: #008f36;
    margin-bottom: 3px;
  }}
  h2 {{
    font-size: 16pt;
    color: #0f172a;
    margin: 0 0 9px 0;
    padding-bottom: 5px;
    border-bottom: 2px solid #00ae42;
  }}
  h3 {{ font-size: 11.2pt; color: #0f172a; margin: 12px 0 5px 0; }}
  p {{ margin: 0 0 7px 0; }}
  ul, ol {{ margin: 4px 0 8px 0; padding-left: 18px; }}
  li {{ margin: 3px 0; }}
  code {{
    font-family: Consolas, "DejaVu Sans Mono", monospace;
    background: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 0 4px;
    font-size: 8.2pt;
    color: #0f172a;
  }}
  table {{ width: 100%; border-collapse: collapse; margin: 7px 0 11px 0; font-size: 8.3pt; }}
  th {{
    background: #0f172a;
    color: #ffffff;
    text-align: left;
    padding: 6px 8px;
    font-weight: 700;
  }}
  td {{ border: 1px solid #cbd5e1; padding: 5px 8px; vertical-align: top; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 9px; margin: 7px 0 10px 0; }}
  .mini-card {{
    border: 1px solid #cbd5e1;
    background: #f8fafc;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 8.4pt;
  }}
  .mini-card strong {{ display: block; color: #0f172a; margin-bottom: 3px; font-size: 9pt; }}
  .callout {{
    border-radius: 8px;
    padding: 9px 11px;
    margin: 8px 0 10px 0;
    font-size: 8.5pt;
    border: 1px solid #cbd5e1;
    border-left-width: 4px;
  }}
  .callout.green {{ background: #f0fdf4; border-color: #86efac; border-left-color: #16a34a; }}
  .callout.blue {{ background: #eff6ff; border-color: #93c5fd; border-left-color: #2563eb; }}
  .callout.orange {{ background: #fff7ed; border-color: #fdba74; border-left-color: #ea580c; }}
  .callout-title {{ font-weight: 700; margin-bottom: 3px; color: #0f172a; }}
</style>
</head>
<body>

<!-- ==================== COVER PAGE ==================== -->
<section class="cover">
  <div>
    <div class="cover-badge">OFFICIAL COMPLETE USER MANUAL • VERSION v{VERSION} (ENGLISH)</div>
    <h1>Spool<span>Pilot</span> v{VERSION}</h1>
    <div class="cover-sub">
      Universal Multi-Vendor 3D Printer &amp; Filament Command Center for Windows PC, Android &amp; Elgato Stream Deck.<br/>
      Every single feature, setting, G-code tool, safety guard, calibration workflow, and offline/online topology — documented in full with zero omissions.
    </div>
    <div class="cover-stats">
      <div class="cover-stat"><strong>4 Vendors</strong><span>Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint</span></div>
      <div class="cover-stat"><strong>124 Profiles</strong><span>Nozzle 0.2/0.4/0.6/0.8 mm • Full-Speed Anti-Knock</span></div>
      <div class="cover-stat"><strong>98 Presets</strong><span>G-code Studio, X-Ray, Towers, Events, RTTTL &amp; Macros</span></div>
      <div class="cover-stat"><strong>53 Guides</strong><span>Interactive Slicer Guides + 13-Defect Print Doctor</span></div>
    </div>
    <div class="cover-highlights">
      <strong>What is inside this complete v{VERSION} manual:</strong>
      <ul>
        <li><strong>Chapters 1–5:</strong> Installation, Multi-Vendor Fleet Setup, Live Telemetry, Live Color-Change Timeline, AMS / Virtual RFID / Dryer Feed Bypass &amp; Smart 0 g Auto-Refill.</li>
        <li><strong>Chapters 6–10:</strong> Spool Inventory, Kitchen Scale Calibration, QR/NFC, AI Label Scanner, Drying &amp; AMS Humidity Alerts, Burn-Rate &amp; Shopping List, Print History &amp; Zero-Double-Deduction Sync.</li>
        <li><strong>Chapters 11–14:</strong> AI Spaghetti Guard (CV + Gemini), Wi-Fi Smart Plugs (Shelly/Tasmota/Tapo/Tuya) &amp; Night Auto-Off, 3D Model Library, .3mf Pre-Flight Check, Quote Calculator, Orders, Queue, Maintenance &amp; RPG.</li>
        <li><strong>Chapters 15–19:</strong> Full G-code Studio v8.4.7 Power Suite, exact explanation of <em>Keep Cooling Fan On Until Bed Cools</em> vs Live MQTT Cooling, Tree Support Anti-Knock Profiles &amp; Fix Guide, All 4 PC/Android ON/OFF Topologies, Themes (Dark/OLED/Light), °C/°F &amp; Auto-Updater.</li>
      </ul>
    </div>
  </div>
  <div class="cover-foot">
    <span>Open-Source • 100% Local Privacy • github.com/jakubwichnera87-byte/SpoolPilot</span>
    <span>English Edition • v{VERSION}</span>
  </div>
</section>

<!-- ==================== CHAPTER 1 ==================== -->
<section class="chapter first">
  <div class="ch-kicker">Chapter 1 • Getting Started &amp; Architecture</div>
  <h2>Installation, Startup Modes, Local Storage &amp; Privacy</h2>
  <p>
    <strong>SpoolPilot</strong> is a local-first 3D printing command center built for makers and print farms. On Windows it runs as a native desktop window (with minimize-to-tray background daemon mode) serving its web UI at <code>http://127.0.0.1:8090</code> (and LAN IP for your phone/tablet). All spool records, print history, credentials, camera frames, and G-code files stay <strong>100% local</strong> on your computer with zero external telemetry.
  </p>
  <div class="two-col">
    <div class="mini-card">
      <strong>Windows Installer (SpoolPilot_Setup_v{VERSION}.exe)</strong>
      Per-user Inno Setup installer (no admin needed), optional Desktop icon &amp; Start-in-Tray autostart. Data is safely preserved across upgrades in <code>%LOCALAPPDATA%\SpoolPilotData\bambuspool.db</code>.
    </div>
    <div class="mini-card">
      <strong>Built-In 1-Click GitHub Auto-Updater</strong>
      Checks GitHub Releases for newer Stable builds, downloads the installer with byte-size &amp; redirect verification, and launches silent upgrade cleanly while preserving 100% of your database.
    </div>
  </div>
  <div class="callout blue">
    <div class="callout-title">🛡️ Cloud-Safe Mode (Zero Printer HMS Errors!)</div>
    SpoolPilot automatically respects Bambu Lab firmware authorization policies: when Bambu Cloud/Firmware restricts LAN MQTT writes, SpoolPilot stays in read-only monitoring mode, never injects risky commands like <code>M190 R</code>, and keeps all telemetry, FTPS <code>.3mf</code> inspection, and spool accounting working seamlessly.
  </div>
</section>

<!-- ==================== CHAPTER 2 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 2 • Multi-Vendor Fleet</div>
  <h2>Adding Printers: Bambu Lab, Klipper/Moonraker, PrusaLink &amp; OctoPrint</h2>
  <p>
    Manage a single printer or an entire mixed-brand fleet from the top header switcher or <em>Settings → Printers / Fleet</em>. Use <strong>🔍 Auto-Discover LAN Printers</strong> to scan your local subnet automatically (SSRF-hardened), or configure each printer manually:
  </p>
  <table>
    <thead><tr><th>Vendor / Driver</th><th>Protocol &amp; Credentials</th><th>Capabilities</th></tr></thead>
    <tbody>
      <tr><td><strong>Bambu Lab</strong> (A1 mini, A1, P1P/P1S, X1C/X1E, H2D)</td><td>LAN TLS MQTT (8883) + FTPS (990) + Access Code + Serial + optional Bambu Cloud Token</td><td>Full telemetry, live camera, AMS/AMS Lite/AMS 2 Pro/HT, Virtual RFID, Dryer Bypass, Live Bed Cooling, Color-Change Timeline, Cloud Catch-Up.</td></tr>
      <tr><td><strong>Klipper / Moonraker</strong> (Voron, Creality K1/K2, Sovol, Elegoo)</td><td>Moonraker HTTP API (port 7125) + optional API Key</td><td>Live temps, progress, layer counts, Pause/Resume/Stop, webcam snapshot, auto spool deduction &amp; history.</td></tr>
      <tr><td><strong>PrusaLink</strong> (MK4/MK4S, XL, CORE One, MINI+)</td><td>PrusaLink HTTP Digest Auth or <code>X-Api-Key</code></td><td>Live temps, job progress, Pause/Resume/Stop, camera snapshot, automatic job tracking.</td></tr>
      <tr><td><strong>OctoPrint</strong> (Any Marlin/RepRap printer)</td><td>OctoPrint REST API (port 5000) + Application API Key</td><td>Live status (with strict <code>FAILED</code> vs <code>OFFLINE</code> accuracy), temps, Pause/Resume/Stop, webcam snapshot.</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== CHAPTER 3 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 3 • Live Dashboard &amp; Color-Change Timeline</div>
  <h2>Live Telemetry, Real-Time Filament Deduction &amp; Color-Change Timeline</h2>
  <ul>
    <li><strong>Live KPI Cards:</strong> Available Filament (kg &amp; active spool count), Total Filament Used, Total Cost (Filament + Electricity), and Verified Printer Runtime Hours (motogodziny).</li>
    <li><strong>Live Status Strip:</strong> Printer model badge, online/LAN/Cloud status, Nozzle 1 &amp; 2 (H2D dual-extruder aware!), Heatbed &amp; Chamber temperatures (live <code>°C</code> or <code>°F</code>), Part/Aux/Chamber fan %, Wi-Fi RSSI, progress bar, layer counter, remaining time &amp; finish clock, plus Pause/Resume/Stop, Print Speed (50% Silent / 100% Normal / 124% Sport / 166% Ludicrous), and Chamber Light controls.</li>
    <li><strong>Active Spool &amp; Live Gram Pill:</strong> Displays the exact physical spool currently printing, grams before print → live remaining now → projected remaining after print, and triggers a high-visibility warning if the spool is short for the job.</li>
    <li><strong>Live AMS Color-Change Timeline (<code>next_color_change</code>):</strong> Automatically parses the sliced <code>.3mf</code> (<code>M73 R</code> marks + toolchange commands <code>T0–T15</code>), resolves project filaments through your active <code>ams_mapping</code> to physical trays (<code>A1–D4</code>), collapses consecutive swaps mapped to the same physical tray, and displays:
      <ul>
        <li>Color-segmented progress bar showing completed vs upcoming color segments across the whole print.</li>
        <li>Exact clock time &amp; countdown to the next swap (e.g. <em>Next change: 14:22 (in 18 min) → Slot A3 • layer 48 • left 6/12</em>) dynamically scaled by live printer pace (Silent / Sport / Ludicrous).</li>
        <li>Expandable schedule list of upcoming swaps (windowed cleanly so even 400–1000-swap prints never truncate upcoming changes) on BOTH PC and Android (with offline cache).</li>
      </ul>
    </li>
    <li><strong>Live Camera Feed:</strong> On-demand or live MJPEG/LAN camera viewer right inside the Dashboard (with bounded timeouts so unresponsive streams never freeze the UI).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 4 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 4 • AMS, Virtual RFID &amp; Dryer Bypass</div>
  <h2>AMS / AMS Lite / AMS 2 Pro / HT, Virtual RFID, Dryer Feed Bypass &amp; Smart Auto-Refill</h2>
  <ul>
    <li><strong>Visual Slot Tiles (A1–D4 + External Spool):</strong> Shows loaded spool color, brand, material, remaining grams, RFID badge, and AMS unit temperature &amp; humidity (% + hygrometer bar).</li>
    <li><strong>📡 1-Click Virtual RFID + K-Factor Push:</strong> Assign any 3rd-party spool (Sunlu, eSUN, Rosa3D, Prusament, etc.) to an AMS slot and push its exact material type, nozzle temp range, color hex, and calibrated Pressure Advance K-Factor straight to the printer! Includes AMS Lite temporary RFID unlock/restore watch when needed.</li>
    <li><strong>🔌 Dryer Feed Bypass (Print Straight from Filament Dryer):</strong> Click the plug icon on any AMS slot to mark it as fed directly from an external dryer box — SpoolPilot tracks exact gram deductions and syncs Dryer Bypass status to Android automatically.</li>
    <li><strong>🔀 AMS Color Swap, Smart 0 g Auto-Refill &amp; Spool-Finisher 3MF:</strong>
      <ul>
        <li><strong>Smart 0 g Auto-Refill:</strong> Pairs two matching spools (<code>filam_bak</code>) so when spool #1 empties to 0 g, the AMS continues seamlessly onto spool #2 without pausing — and SpoolPilot deducts exact grams from spool #1 then spool #2!</li>
        <li><strong>Spool-Finisher 3MF:</strong> Helps burn down partial 30–150 g remnant spools cleanly by computing multi-spool swaps and safe transition margins before you slice.</li>
      </ul>
    </li>
    <li><strong>AMS High Humidity Alerts:</strong> Monitors enclosed AMS / AMS 2 Pro / AMS HT units (automatically excluding open-air AMS Lite) and fires a push alert whenever humidity crosses <code>ams_humidity_alert_pct</code> (with 6-hour per-AMS cooldown and 5% hysteresis to prevent alert spam).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 5 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 5 • Spool Inventory &amp; Drying</div>
  <h2>Spool Inventory, Kitchen Scale, QR/NFC, AI Label Scanner, Drying &amp; Spoolman</h2>
  <ul>
    <li><strong>Complete Spool CRUD &amp; Defaults:</strong> Track Brand, Material, Variant (Basic/Matte/Silk/HF/CF/TPU), Color Name &amp; Hex, Net Weight, Empty Spool Tare (<code>default_spool_tare_g</code>), Filament Diameter (<code>default_filament_diameter_mm</code>), Cost, Purchase Store/Notes, Location, and Active/Archived status.</li>
    <li><strong>⚖️ Kitchen Scale Calibration:</strong> Place any spool on a kitchen scale, enter total gross weight, and SpoolPilot subtracts empty spool tare to calculate exact remaining grams (and remembers your tare per brand!).</li>
    <li><strong>📷 AI Spool Label Scanner (Gemini Vision — PC &amp; Android 4G/5G):</strong> Snap or upload a photo of any filament box/spool sticker; Gemini Vision automatically extracts brand, material, color, weight, diameter, and nozzle/bed temp ranges into the New Spool form!</li>
    <li><strong>🏷️ Printable QR / NFC Spool Labels:</strong> Generate printable label sheets with QR codes (<code>spoolpilot://spool/&lt;id&gt;</code>) and NFC tags so scanning a spool with your phone jumps directly to weigh, dry, or load it into an AMS slot.</li>
    <li><strong>💧 Active Filament Drying Tracker:</strong> Start timed drying sessions per spool with target temperature &amp; duration, live countdown banner, early-stop reconciliation (syncs cleanly between PC &amp; Android offline), and moisture-age reminders for hygroscopic filaments (PETG/TPU/PA/PVA).</li>
    <li><strong>📦 Auto-Archive Empty Spools &amp; 1-Click Spoolman Import:</strong> Automatically archives depleted spools once remaining weight drops to <code>≤ auto_archive_empty_g</code> (clearing active drying flags cleanly), and imports your existing Spoolman server inventory in 1 click (SSRF-protected).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 6 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 6 • Burn-Rate &amp; Smart Shopping List</div>
  <h2>Consumption Forecasting, Low-Spool Alerts &amp; Smart Restock Planner</h2>
  <ul>
    <li><strong>Burn-Rate Forecasting (<code>burn_rate.py</code>):</strong> Analyzes your actual print history per material &amp; color to estimate how many days of printing remain on every active spool.</li>
    <li><strong>Smart Shopping List:</strong> Automatically flags materials as <em>Order Now</em> or <em>Order Soon</em> based on your lead-time days, low-spool threshold (<code>low_spool_threshold_g</code>, default 100 g), and active orders/queue demand, calculating total recommended rolls and estimated budget.</li>
    <li><strong>Bulk Cost Estimator:</strong> Quickly adjust roll quantities and prices to plan vendor orders before running dry mid-week.</li>
  </ul>
</section>

<!-- ==================== CHAPTER 7 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 7 • Print History &amp; Zero-Double-Deduction Sync</div>
  <h2>Print History, Cost Analytics, Self-Learning Weights &amp; Cloud Catch-Up</h2>
  <ul>
    <li><strong>Complete Print Log:</strong> Records model name, thumbnail, printer, status (Completed/Failed/Cancelled), duration, exact filament used (per-spool breakdown for multi-color AMS prints!), filament cost, electricity cost (from real Smart Plug Wh or configured printer wattage × kWh tariff), and timestamp.</li>
    <li><strong>Manual Print Logging &amp; Self-Learning Calibration:</strong> Log ad-hoc prints manually or correct actual post-print weight; SpoolPilot's finish-spool self-learning adjusts future weight estimates automatically.</li>
    <li><strong>Bulletproof 4-Way Zero-Double-Deduction Sync:</strong> Uses unique Bambu Cloud <code>task_id</code> + normalized fingerprint matching so prints completed via LAN, Bambu Cloud, or Android Standalone are NEVER deducted twice from your spools.</li>
  </ul>
</section>

<!-- ==================== CHAPTER 8 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 8 • 3D Model Library, Pre-Flight &amp; Slicer Bridge</div>
  <h2>3D Library (.3mf/.stl/.step/.gcode), Pre-Flight Check &amp; Universal Slicer Bridge</h2>
  <ul>
    <li><strong>Local 3D Model Library:</strong> Drag-and-drop or index folders of <code>.3mf</code>, <code>.gcode.3mf</code>, <code>.stl</code>, and <code>.step</code> files. Extracts embedded thumbnails, dimensions, multi-plate filament estimates, print time, and lets you tag/favorite/quote any model.</li>
    <li><strong>🛫 Multi-Color .3mf Pre-Flight Check:</strong> Before printing, inspects every filament slot in a <code>.3mf</code> against your active spool inventory &amp; AMS slots, checking remaining grams, moisture/drying status, and highlighting exact shortages before you hit Print.</li>
    <li><strong>🌉 Universal Slicer Bridge:</strong> 1-click launch models into Bambu Studio, OrcaSlicer, or PrusaSlicer, plus automatic sync of your physical spools as custom filament profiles inside your slicer (with auto-sync interval &amp; duplicate profile cleanup).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 9 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 9 • Commercial Workshop &amp; Orders</div>
  <h2>Quote Calculator, Saved Quote Defaults, Client Orders, Print Queue &amp; ROI</h2>
  <ul>
    <li><strong>3D Print Quote Calculator:</strong> Computes exact material cost (+ waste/purge %), electricity cost, machine depreciation/hr, post-processing labor, failure risk buffer, profit margin, and VAT/tax — with your preferred defaults persisted in Settings (<code>quote_default_margin_pct</code>, <code>quote_default_vat_pct</code>, <code>quote_default_waste_pct</code>, <code>quote_default_risk_pct</code>).</li>
    <li><strong>Client Orders &amp; Print Queue:</strong> Convert any quote straight into a Client Order (tracking status: New → Printing → Post-Processing → Ready → Delivered, payment &amp; net profit), schedule jobs into the Print Queue, and track <strong>Printer ROI %</strong> against your purchase price.</li>
  </ul>
</section>

<!-- ==================== CHAPTER 10 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 10 • Maintenance, PEI Wash &amp; Analytics</div>
  <h2>Maintenance Schedule, PEI Wash Counter, 365-Day Heatmap &amp; RPG Gamification</h2>
  <ul>
    <li><strong>Runtime-Driven Maintenance Tracker:</strong> Tracks carbon rod cleaning, lead-screw lubrication, belt tension, PTFE tubes, extruder gears, cutter blade, and nozzle wear against actual printer hours. Marks tasks <em>Soon</em> at <code>≤ maintenance_warn_before_hours</code> (or ≥80% worn) and sends automated daily reminders (<code>notify_maintenance_due</code>).</li>
    <li><strong>🧼 PEI Plate Wash Reminder:</strong> Counts prints since your last dish-soap wash and alerts you every <code>pei_wash_interval_prints</code> prints (with 1-click <em>Washed PEI</em> reset on both PC and Android!).</li>
    <li><strong>Analytics &amp; 3D Printing RPG:</strong> Monthly gram/cost charts, 365-day activity heatmap, brand/material leaderboards, personal records, plus optional Gamification (XP, levels, weekly quests, skill trees, and Smart Blueprint recommendations).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 11 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 11 • AI Spaghetti Guard &amp; Safety</div>
  <h2>AI Spaghetti Guard (Local CV + Gemini Vision)</h2>
  <p>
    Protects long and overnight prints automatically using your printer's local LAN camera (zero cloud video streaming required unless you opt in to Gemini Vision confirmation):
  </p>
  <ul>
    <li><strong>Two-Stage Detection:</strong> Stage 1 runs fast local Computer Vision (Sobel edge / frame-diff anomaly scoring) on your PC; Stage 2 optionally confirms anomalies with Gemini Vision to eliminate false positives.</li>
    <li><strong>Auto-Pause &amp; Instant Alerts:</strong> Configurable sensitivity, check interval, alert-only vs auto-pause on confirmed spaghetti/blob/detachment, manual <em>AI Check</em> button, and live status badge on PC, Android, and Stream Deck.</li>
  </ul>
</section>

<!-- ==================== CHAPTER 12 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 12 • Wi-Fi Smart Plugs &amp; Night Auto-Off</div>
  <h2>Shelly, Tasmota, TP-Link Kasa/Tapo &amp; Tuya Integration</h2>
  <ul>
    <li><strong>Live Power &amp; Energy Metering:</strong> Displays real-time Watts (W) and session kWh directly on the Dashboard, feeding exact energy costs into print history.</li>
    <li><strong>🌙 Safe Night Auto-Off:</strong> Arm Night Auto-Off before bed; once the print finishes, SpoolPilot waits until <strong>both</strong> nozzle(s) and heatbed cool safely below your threshold (hardened with <code>math.isfinite()</code> so corrupt/<code>NaN</code> readings can NEVER trigger premature power-off!) before cutting power cleanly.</li>
    <li><strong>Full PC &amp; Android Configuration:</strong> Supports Shelly Gen1/Gen2/Gen3, Tasmota HTTP, TP-Link Kasa/Tapo (IP + email/password), and Tuya Local (IP + Device ID + Local Key) with SSRF validation and clean socket teardown.</li>
  </ul>
</section>

<!-- ==================== CHAPTER 13 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 13 • G-code Studio (Core &amp; Profiles)</div>
  <h2>G-code Studio: 98 Presets, 124 Nozzle Profiles &amp; 27 Tuned Filaments</h2>
  <ul>
    <li><strong>98 Curated Presets (<code>.3mf</code> / <code>.gcode</code> Modifier):</strong> Start speedups, quiet night modes, Z-hop presets (<code>0.2</code>/<code>0.4</code>/<code>0.6</code>/<code>0.8 mm</code>), <strong><code>🌲 Tree Support Anti-Knock</code></strong>, AMS poop savers, melodies, showcase poses, and custom multi-preset Combos.</li>
    <li><strong>124 Nozzle Process Profiles (0.2 / 0.4 / 0.6 / 0.8 mm) + 27 Filament Profiles — Built-in Full-Speed Anti-Knock:</strong> CLI-verified Bambu Studio profiles spanning ultra-detail miniatures, silk mirror finish, daily gold, functional PETG/TPU, heavy armor, vase mode, and turbo drafts. Every single non-vase process profile (119/119) includes built-in <strong>0%-slowdown Tree Support Anti-Knock</strong> (<code>Tree Strong</code>, 2 wall loops, 6–8 mm tree brim, 6° flare, non-crossing infill, <code>reduce_crossing_wall=1</code>) and all 27 filament profiles include <strong>Spiral Lift Z-Hop</strong> — with live comparison against Official Factory Bambu profiles and 1-click install!</li>
    <li><strong>27 Tuned Filament Profiles:</strong> Calibrated profiles for Bambu PLA Basic/Matte/Silk/Tough/CF/Wood, PETG Basic/HF, TPU, ABS/ASA, and Generic HS spools with safe flow caps and cooling curves.</li>
    <li><strong>Bambu Studio Profile Manager:</strong> Browse, search, quick-edit parameters or Raw JSON in-place (preserving Bambu Cloud IDs!), rename, duplicate, delete, batch ZIP import/export, toggle Cloud Sync, clean up duplicate profiles, and compare any 2 profiles side-by-side with <strong><code>⚖️ Compare 2</code></strong> (JSON Diff panel).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 14 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 14 • G-code Studio (Wizard &amp; Bed Cooling Explained!)</div>
  <h2>Permanent G-code Wizard &amp; Exact Guide to Bed Cooling Modes</h2>
  <p>
    The <strong>Permanent G-code Wizard</strong> builds safe, Cloud-Safe custom printer profiles (Start, End, Before Layer Change, Timelapse) with Live Factory Diff (<code>🔍 Diff vs Factory</code>), estimated time-saved badge (<code>saved_sec</code>), Bambu Studio CLI syntax test, and 100% offline draft support on Android.
  </p>
  <h3>How Hybrid Dual-Mode Bed Cooling (G-code + LAN MQTT Together), A1/A1 mini Passive Cooldown &amp; Mode Matrix Work</h3>
  <p>
    SpoolPilot offers <strong>two complementary zero-HMS-error bed cooling systems — and in v8.4.7 you can enable BOTH AT ONCE (❄️⚡ Hybrid Dual-Mode)</strong>! Neither ever emits <code>M190 R</code>:
  </p>
  <div class="two-col">
    <div class="mini-card">
      <strong>1) G-code Wizard Mode (Autonomous / Cloud-Safe / Offline)</strong>
      Enabling <code>wait_bed_cool</code> injects a safe timed sequence straight into <code>machine_end_gcode</code>: heaters OFF (<code>M140 S0</code>, <code>M104 S0</code>), safe Z-lift over the print (+10 mm), 100% fan (<code>M106 P1 S255</code>) for calibrated <code>G4 S...</code> duration (90 s – 420 s or custom), then <code>M106 P1 S0</code> and clean park. <strong>Runs 100% autonomously on the printer even in Cloud-Safe mode or with PC &amp; phone OFF!</strong>
    </div>
    <div class="mini-card">
      <strong>2) Live LAN MQTT Mode (Settings „Keep cooling fan ON until bed cools” / Wizard <code>cool_park_center</code>)</strong>
      Closed-loop <strong>real bed thermistor cooling</strong> over LAN MQTT (Developer Mode): monitors live bed temperature every second, automatically stops fans, parks head, disables motors (<code>M18</code>), and notifies you the exact instant the bed reaches <code>bed_cooled_temp_c</code> (e.g. 35°C).
    </div>
  </div>
  <div class="mini-card" style="margin-top:8px">
    <strong>3) ❄️⚡ Hybrid Dual-Mode (Enable Both Simultaneously!) &amp; Why A1/A1 mini Mentions „Silent Passive Cooldown”</strong><br/>
    • <strong>Both ON together (<code>⚡ Enable Both (Hybrid)</code>):</strong> in <strong>Cloud-Safe or PC OFF</strong>, the printer runs the autonomous G-code overhead timer and parks cleanly (zero popups!). In <strong>Full LAN Developer Mode + PC ON</strong>, if the bed is still above your target °C after the G-code timer, LAN MQTT smoothly re-enters +10 mm above the model, sweeps to the <strong>exact real thermistor °C</strong>, parks, and alerts you!<br/>
    • <strong>What „silent passive cooldown” on A1 / A1 mini means:</strong> A1 &amp; A1 mini have no side Aux (<code>P2</code>) or Chamber (<code>P3</code>) fan — only toolhead fan <code>P1</code>. Passive watch (natural cooling + thermistor alert) is used <strong>only</strong> when (a) a ceiling-tall model (<code>&gt;175 mm</code> A1 mini / <code>&gt;251 mm</code> A1) leaves no overhead room so parking beside the purge wiper would loudly blow <code>P1</code> into empty air, or (b) Cloud-Safe blocks MQTT <code>M106</code> writes (while baked-in G-code cooling still runs normally!).
  </div>
  <h3>What Works in Each Mode? (🛡️ Cloud-Safe vs 🔓 Full LAN Developer Mode vs 📴 Offline)</h3>
  <ul>
    <li><strong>Always Works (Cloud-Safe + Full LAN + Zero Popups):</strong> Live telemetry, temps, layers, AMS Color-Change Timeline, Gram Tracking, History, Spool Inventory, <strong>💡 Chamber/Toolhead LED (<code>ledctrl</code>)</strong>, Live Camera + AI Guard alerts, <strong>full G-code Studio (all 124 Anti-Knock profiles + 27 filaments + Hybrid Cooling)</strong>, Spool-Finisher <code>.3mf</code>, Dryer Feed, Smart Plugs, <strong>100% Android Settings parity (111/111)</strong>, Backups, Quotes &amp; Notifications.</li>
    <li><strong>Requires 🔓 Full LAN (Developer Mode on printer):</strong> Remote Pause/Stop/Speed, axis jog, manual MQTT fan (<code>M106</code>), live MQTT bed sweep top-up to exact °C, AI Guard auto-pause, and 1-click MQTT AMS Auto-Refill (in Cloud-Safe seamlessly replaced by 1-tap Bambu Handy &amp; Spool-Finisher <code>.3mf</code>).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 15 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 15 • G-code Studio v8.4.7 Power Suite</div>
  <h2>Calibration Towers, Layer X-Ray, Multi-Layer Events, RTTTL, Macros &amp; Cheat Sheet</h2>
  <ul>
    <li><strong>🧪 Calibration Tower Suite (PA K / Flow / Speed / Fan + Temp):</strong> Generates Z-stepped calibration towers with an exact Z-height ruler table on unsliced <code>.3mf</code> projects (updating <code>different_settings_to_system</code> so Bambu Studio honors it), sliced <code>.gcode.3mf</code> (updating plate <code>.md5</code> automatically!), and raw <code>.gcode</code>.</li>
    <li><strong>🔬 Deep Layer X-Ray &amp; 10-Rule Hardware Safety Inspector (PC + Android):</strong> Scans any sliced <code>.gcode</code> / <code>.gcode.3mf</code> layer-by-layer (deduplicating Bambu/Orca markers cleanly), plots 4 inline SVG sparklines (Nozzle °C, Bed °C, Part Fan %, Speed %), lists pauses/toolchanges, and audits 10 hardware safety rules (zero <code>M190 R</code>, balanced <code>M622/M623</code> &amp; <code>M620/M621</code> pairs, bed mesh, unexpanded placeholders, thermal limits, cold extrusion, build volume bounds, extreme retraction, speed sanity).</li>
    <li><strong>📌 Multi-Layer Event Planner (PC + Android):</strong> Schedule multiple pauses (<code>M400 U1</code> for magnets/nuts), filament swaps (<code>M600</code>), audible beeps (<code>M1006</code>), temperature, speed, fan, or safe custom commands at exact 1-based Layer <code>#</code> (auto-converted to Bambu 0-based <code>layer_num</code> in <code>.3mf</code>) or <code>Z mm</code> height — works on <code>.3mf</code>, <code>.gcode.3mf</code>, and <code>.gcode</code>!</li>
    <li><strong>🎹 Custom M1006 Melody Composer &amp; RTTTL Importer (PC + 100% Offline Android):</strong> Converts any RTTTL ringtone string into authentic 3-voice Bambu Lab <code>M17</code> / <code>M400 S1</code> / <code>M1006</code> G-code (sanitized against G-code injection) with Web Audio synth preview and 1-click <strong>🧙 Send to Wizard End G-code</strong>.</li>
    <li><strong>🛠️ 100% Offline Service Utility Macros (PC + Android):</strong> Instant copy &amp; <code>.gcode</code> download for <strong>🧊 Cold-Pull Nozzle Clean</strong> (Cloud-Safe timed fan cooldown — zero <code>M190 R</code>), <strong>🔥 Bed &amp; Chamber Heat-Soak</strong>, <strong>🔧 Safe Nozzle Swap / Hot-Tighten</strong>, and <strong>🎨 Color-Flush Purge</strong> (auto-chunked into <code>≤25 mm</code> <code>M83</code> extrusions).</li>
    <li><strong>📚 Searchable Bambu Lab G-code Cheat Sheet:</strong> 100% offline command reference with safety badges and 1-click snippet copy on both PC and Android.</li>
  </ul>
</section>

<!-- ==================== CHAPTER 16 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 16 • Tree Support Anti-Knock &amp; 53 Guides</div>
  <h2>Stopping Broken Tree Supports + 53 Interactive Guides &amp; Print Doctor</h2>
  <p>
    Snapped or knocked-over tree supports (especially on Y-axis bedslingers like Bambu Lab A1 / A1 mini) are almost always caused by crossing infill (<em>Grid/Cubic</em>), fragile 1-wall slim branches, tiny auto brims, and fast travel without Z-Hop. SpoolPilot v8.4.7 includes a complete built-in solution:
  </p>
  <ol>
    <li><strong>Built Into ALL 124 Nozzle Profiles &amp; 27 Filaments (0% Speed Loss!):</strong> Every non-vase SpoolPilot process profile (119/119 across 0.2 / 0.4 / 0.6 / 0.8 mm nozzles) automatically ships with <code>Tree Strong</code>, <strong>2 branch wall loops</strong>, nozzle-matched branch diameter (2 / 2.8–3 / 3.5 / 4 mm), 6° flare, <strong>6–8 mm tree brim</strong>, non-crossing infill, <code>Avoid Crossing Walls</code>, 2 interface layers &amp; clean top Z-distance — at <strong>100% full print &amp; travel speed</strong>! All 27 filament profiles add full-speed <code>0.5–0.6 mm Spiral Lift Z-Hop</code> (<code>0.4 mm Slope Lift</code> on soft TPU).</li>
    <li><strong>Patch Any MakerWorld <code>.3mf</code> in 1 Click (Full Speed):</strong> Select preset <strong><code>🌲 Tree Support Anti-Knock — Full Speed</code></strong> in <em>G-code Studio → Presets</em> to inject all anti-knock settings + <code>0.6 mm Spiral Lift Z-Hop</code> directly into your <code>.3mf</code> without slowing down your print.</li>
    <li><strong>Live MQTT Control Mode Badge (PC &amp; Android):</strong> Both Live Dashboard headers show a clickable mode badge (<code>🛡️ Cloud-Safe (LED + Read)</code>, <code>🔓 Full LAN (Developer Mode)</code>, or <code>✅ Auto LAN</code>). If both G-code timed cooling and Settings <code>Keep cooling fan ON until bed cools</code> are enabled, SpoolPilot detects finished G-code cooling automatically and avoids redundant fan restart over the purge wiper.</li>
    <li><strong>Follow Guide #53 &amp; Print Doctor #13 (PC + Android):</strong> Dish-soap wash your PEI plate (never IPA alone!), orient tall narrow prints along the Y-axis on A1/A1 mini, turn Aux Fan to 0% for PLA/PETG, and dry moist PETG/PLA so hardened nozzle blobs never clip branches.</li>
  </ol>
  <p>
    All <strong>53 Interactive Guides</strong> (slicer settings, materials, AMS multi-material, miniatures, overhangs, Print-in-Place, Vase/Fuzzy Skin, TPU, CF/GF, CAD/DFM, Gridfinity, cosplay, G-code pauses, maintenance, acoustics, safety, Klipper, business pricing) and the <strong>13-Defect Print Doctor</strong> are available 100% offline on both PC and Android.
  </p>
</section>

<!-- ==================== CHAPTER 17 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 17 • Android Companion App &amp; Stream Deck</div>
  <h2>Android App (120Hz WebView), 4 Home-Screen Widgets, QR Pairing &amp; Stream Deck</h2>
  <ul>
    <li><strong>1-Scan QR Pairing:</strong> Open <em>Settings → Slicers &amp; Phone</em> on PC → click <strong>📱 Pair Phone (QR)</strong> and scan with the Android app to pair LAN URL + sync token automatically.</li>
    <li><strong>Full Offline &amp; Standalone Support:</strong> Works seamlessly via PC LAN, Tailscale VPN, Direct Printer LAN MQTT, or Bambu Cloud. Includes full Offline G-code Studio (98 presets, 124 profiles, RTTTL composer, Service Utility Macros, Cheat Sheet, Wizard drafts), 53 Guides, Print Doctor, Spool CRUD, Dryer timers, and AI Label Scanner.</li>
    <li><strong>4 Native Android Home-Screen Widgets:</strong> Compact Print Status, Detailed Telemetry + ETA, AMS 4-Slot Rack, and Spool Inventory Quick Glance.</li>
    <li><strong>Elgato Stream Deck SDK v2 Plugin:</strong> Live SVG hardware keys for print progress %, nozzle/bed temps, AI Spaghetti Guard status, active spool remaining grams, chamber light, pause/resume, and quick bed cooldown.</li>
  </ul>
</section>

<!-- ==================== CHAPTER 18 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 18 • Operational Topologies (PC/Android ON &amp; OFF)</div>
  <h2>How SpoolPilot Works Across All 4 Power &amp; Connectivity Scenarios</h2>
  <table>
    <thead><tr><th>Topology</th><th>What Happens During &amp; After the Print</th><th>Data Consistency Guarantee</th></tr></thead>
    <tbody>
      <tr><td><strong>PC ON + Android ON</strong></td><td>PC polls LAN MQTT + FTPS <code>.3mf</code>, computes exact gram deductions &amp; live Color-Change Timeline; Android syncs live state &amp; history over LAN.</td><td>Single atomic spool deduction; full 2-way LAN synchronization.</td></tr>
      <tr><td><strong>PC OFF + Android ON</strong></td><td>Android connects directly via Direct LAN MQTT / Bambu Cloud, updates home widgets, tracks drying timers &amp; Virtual RFID standalone.</td><td>When PC boots later, Cloud Sync + mobile sync merge records cleanly with <strong>Zero Double-Deduction</strong>.</td></tr>
      <tr><td><strong>PC ON + Android OFF</strong></td><td>PC tray daemon deducts spools, auto-archives empty rolls, triggers Bed Cooldown &amp; Night Auto-Off Smart Plug, sends <code>ntfy.sh</code>/Discord pushes, and updates PEI wash &amp; maintenance hours.</td><td>Opening Android later pulls the complete up-to-date snapshot from <code>/api/mobile/bundle</code>.</td></tr>
      <tr><td><strong>PC OFF + Android OFF</strong></td><td>Printer prints completely solo from SD card, Bambu Handy, or Cloud.</td><td>Next time PC or Android opens, <strong>Bambu Cloud Catch-Up</strong> detects missed jobs by <code>task_id</code>, logs them once, deducts filament accurately, and updates runtime hours!</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== CHAPTER 19 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 19 • Workshop Settings, Themes, Alerts &amp; Shortcuts</div>
  <h2>All Workshop Settings, Themes (Dark/OLED/Light), °C/°F, Notifications &amp; Backup</h2>
  <ul>
    <li><strong>Workshop Themes &amp; UI Density (PC + Android):</strong> Choose between <em>Dark Slate</em>, <em>OLED Pure Black</em>, and high-contrast <em>Workshop Light</em>, plus <em>Comfortable</em> or <em>Compact</em> density and live <strong>°C / °F</strong> temperature unit switching across Nozzle, Bed, Chamber, AMS, and Bed Cooldown UI.</li>
    <li><strong>6 Languages:</strong> Instant switching between English (EN), Polish (PL), German (DE), Spanish (ES), French (FR), and Czech (CS).</li>
    <li><strong>External Push Alerts &amp; Quiet Hours:</strong> Windows Toasts, in-app alert center, <strong>ntfy.sh</strong> and <strong>Discord</strong> webhooks (SSRF-hardened), plus configurable Quiet Hours (<code>HH:MM–HH:MM</code>) that silence non-critical alerts overnight.</li>
    <li><strong>Automated Backups &amp; Restore:</strong> Automatic SQLite backup after every print (<code>backup_after_print</code>), full JSON/DB export, and 1-click Restore.</li>
    <li><strong>Precision Filament Accounting Engine v2 (Zero Double-Counting):</strong> Dynamic G-code pre-layer-1 startup overhead + <code>M983</code> / <code>stg_cur == 8</code> Flow Cal detection (replaces flat 1.5 g — never both), idle manual Load/Purge deduction (<code>stg_cur == 24</code> strictly outside prints), spool-vs-slicer density correction (e.g. PLA Matte 1.32 vs 1.24 g/cm³), per-material EMA self-calibration (0–6% clamp, &gt;12–15% outlier guard), dedicated AMS color-change micro-waste (<code>0.10 g/swap</code>), individual spool tare calibration from weighing a new full 1000 g spool, and read-only archived-spools calibration preview (≥500 g, 1–80 g residual, future prints only).</li>
    <li><strong>Spool-Finisher <code>.gcode.3mf</code> Auto-Import &amp; Calm Modern UI (PC + Android):</strong> 1-click auto-discovery from Printer FTPS, 3D Library, Downloads &amp; Slicer cache + automatic 3D Library registration, synced <strong>Clean Mode vs Expert Mode</strong>, minimalist 1-glance Live screen (hidden 0% bar when idle, 1-row AI Guard, max 3 actions + <code>⋯ More</code>), segmented AMS Swap tabs, and Settings smart search that auto-expands matching accordions.</li>
  </ul>
  <div class="callout orange" style="margin-top:10px">
    <div class="callout-title">⚡ Quick Keyboard &amp; Workflow Cheat Sheet</div>
    <p style="margin:0">
      <code>Ctrl + K</code> — Global Omnibox (all features, spools, prints, 3D models) &nbsp;•&nbsp;
      <code>🔌 on AMS slot</code> — Dryer Feed Bypass &nbsp;•&nbsp;
      <code>📡 on AMS slot</code> — 1-Click Virtual RFID + K-Factor &nbsp;•&nbsp;
      <code>⚖️ / click grams</code> — Quick Kitchen Scale Weigh &nbsp;•&nbsp;
      <code>📘 PDF Manual</code> — Offline EN (<code>/docs/manual_en.pdf</code>) &amp; PL (<code>/docs/manual_pl.pdf</code>) manuals always built in!
    </p>
  </div>
</section>

</body>
</html>
"""


def generate_pdf_en() -> Path:
    html = build_manual_html_en()
    header_tpl = (
        '<div style="width:100%;font-family:Segoe UI,DejaVu Sans,Arial,sans-serif;font-size:7.5pt;'
        'color:#64748b;padding:0 14mm;display:flex;justify-content:space-between;'
        'border-bottom:0.5px solid #e2e8f0;padding-bottom:3px;">'
        f'<span>SpoolPilot v{VERSION} — Complete User Manual (PC, Windows &amp; Android)</span>'
        '<span>Full Feature Reference (EN)</span>'
        '</div>'
    )
    footer_tpl = (
        '<div style="width:100%;font-family:Segoe UI,DejaVu Sans,Arial,sans-serif;font-size:7.5pt;'
        'color:#64748b;padding:0 14mm;display:flex;justify-content:space-between;'
        'border-top:0.5px solid #e2e8f0;padding-top:3px;">'
        '<span>github.com/jakubwichnera87-byte/SpoolPilot</span>'
        '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span>'
        '</div>'
    )
    return _render_html_to_pdf(html, OUT_PDF_EN, header_tpl, footer_tpl)


if __name__ == "__main__":
    generate_pdf_en()
