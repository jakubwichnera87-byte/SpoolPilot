#!/usr/bin/env python3
"""Generate the complete, exhaustive English PDF Manual for SpoolPilot.

Output: docs/SpoolPilot_Manual_PC_Windows_EN.pdf
100% 1:1 parity with the Polish manual (scripts/generate_manual_pdf.py) and
100% verified against the live codebase (PC Windows + Android + Stream Deck).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from generate_manual_pdf import MANUAL_CSS, VERSION, _render_html_to_pdf  # noqa: E402

OUT_PDF_EN = ROOT / "docs" / "SpoolPilot_Manual_PC_Windows_EN.pdf"


def build_manual_html_en() -> str:
    return rf"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>SpoolPilot v{VERSION} — Complete User Manual (PC Windows, Android, Stream Deck)</title>
<style>{MANUAL_CSS}</style>
</head>
<body>

<!-- ==================== COVER ==================== -->
<section class="cover">
  <div>
    <div class="cover-badge">STABLE RELEASE v{VERSION} • WINDOWS PC + ANDROID (versionCode 187) + STREAM DECK</div>
    <h1><span>SpoolPilot</span> v{VERSION}<br>Complete User Manual</h1>
    <div class="cover-sub">
      Universal 3D Printing Command Center, Filament Inventory, AMS Suite, AI Spaghetti Guard, and G-code Studio.
      100% code-verified documentation — covering every single feature, tab, connection topology, and all 131 settings.
    </div>

    <div class="cover-stats">
      <div class="cover-stat"><strong>45</strong><span>Printer presets (Bambu, Klipper, Prusa, OctoPrint)</span></div>
      <div class="cover-stat"><strong>124 + 27</strong><span>Nozzle profiles (0.2–0.8 mm) + filament profiles</span></div>
      <div class="cover-stat"><strong>98 + 53</strong><span>G-code Studio presets + 3D guides</span></div>
      <div class="cover-stat"><strong>131 / 131</strong><span>Settings (100% parity PC Windows ↔ Android)</span></div>
    </div>

    <div class="cover-highlights">
      <h3>What Sets SpoolPilot v{VERSION} Apart?</h3>
      <ul>
        <li><strong>Precision Filament Accounting Engine v2 (Zero Double-Counting):</strong> dynamic pre-layer-1 startup extrusion parsed from G-code + <code>M983</code> / <code>stg_cur==8</code> Flow Cal detection, idle manual Load/Purge deduction (<code>stg_cur==24</code>) strictly outside prints, spool-vs-slicer density correction (e.g., PLA Matte 1.32 vs 1.24), per-material EMA self-calibration (0–6%), dedicated AMS color-change counter (0.10 g/swap), and individual spool tare calibration from weighing a new full 1000 g spool.</li>
        <li><strong>Spool-Finisher <code>.gcode.3mf</code> Auto-Import (PC + Android + FTPS):</strong> automatic discovery of sliced files from the printer FTPS, 3D Library, Downloads, and Slicer cache, pause-free mid-print color-swap injection for Bambu RFID + AMS Lite spools, <code>.md5</code> recalculation, and automatic 3D Library registration.</li>
        <li><strong>Hybrid PEI Bed Cooling (Zero <code>M190 R</code> Errors):</strong> simultaneous G-code timed cooling (works in Cloud-Safe and with PC turned OFF) + live LAN MQTT finish-cooling down to the exact thermistor °C target.</li>
        <li><strong>Full G-code Studio (PC + Android Offline):</strong> 124 nozzle profiles with full-speed <em>Tree Support Anti-Knock</em> (0% speed slowdown), 27 filament profiles with Spiral/Slope Lift Z-Hop, Calibration Towers, X-Ray Inspector (10 safety rules), Event Planner, M1006/RTTTL Melody Composer, Service Macros, and JSON Profile Comparator.</li>
        <li><strong>Modern Calm Interface (Clean Mode vs Expert Mode):</strong> minimalist 1-glance LIVE dashboard, 1-row AI Guard, tabbed AMS tools, smart auto-expanding Settings search, plus 4 Android home widgets + 6 Elgato Stream Deck SDK v2 keys.</li>
      </ul>
    </div>
  </div>

  <div class="cover-footer">
    <span>SpoolPilot v{VERSION} • Local SQLite database: <code>%LOCALAPPDATA%\SpoolPilotData\bambuspool.db</code></span>
    <span>English Manual (100% parity with PL) • github.com/jakubwichnera87-byte/SpoolPilot</span>
  </div>
</section>

<!-- ==================== TABLE OF CONTENTS ==================== -->
<section class="toc-page">
  <div class="ch-kicker">Table of Contents • SpoolPilot v{VERSION}</div>
  <h2>Chapter Guide (16 Chapters • PC + Android + Stream Deck)</h2>
  <p>This manual documents the complete architecture and every single tool across the Windows desktop app (<code>SpoolPilot_Setup_v{VERSION}.exe</code>), Android Companion app (<code>SpoolPilot-v{VERSION}.apk</code>), and Elgato Stream Deck plugin (<code>SpoolPilot-StreamDeck-v{VERSION}.streamDeckPlugin</code>).</p>
  <div class="toc-grid">
    <div class="toc-item"><strong>1. Installation, Architecture &amp; First Launch</strong><span>Windows installer, Android APK, local SQLite database, port 8090, 45 printer presets.</span></div>
    <div class="toc-item"><strong>2. QR Pairing, Networking &amp; 4 Topologies</strong><span>LAN Wi-Fi, Tailscale VPN, 4G/5G Cloud, Offline, PC/Android ON/OFF matrix, and Cloud Catch-Up.</span></div>
    <div class="toc-item"><strong>3. Bambu MQTT Modes: Cloud-Safe vs Full LAN</strong><span>Authorization Control (HMS 0500_0500_0001_0007), compatibility matrix, A1 / A1 mini + AMS Lite.</span></div>
    <div class="toc-item"><strong>4. LIVE Screen, Clean/Expert Mode &amp; Widgets</strong><span>Telemetry, °C/°F, 3-state risk margin, Color Timeline, Camera, AI Guard, 4 Android widgets.</span></div>
    <div class="toc-item"><strong>5. Spool Inventory, Archive, Shopping &amp; Drying</strong><span>Adding, editing, Archive vs 0 g Finish, dryer timers, NFC, QR, EAN, and Gemini AI scanner.</span></div>
    <div class="toc-item"><strong>6. Precision Filament Accounting v2 &amp; Weighing</strong><span>Dynamic G-code overhead + M983, stg_cur=24, density, per-material EMA, AMS swaps, 1000 g tare.</span></div>
    <div class="toc-item"><strong>7. Complete AMS Suite &amp; Running Spools to 0 g</strong><span>Spool-Finisher .3mf Auto-Import, Smart 0 g Auto-Refill, Dryer Feed Bypass, Virtual RFID, Pause Swap.</span></div>
    <div class="toc-item"><strong>8. Hybrid PEI Bed Cooling (Zero M190 R)</strong><span>G-code timer vs Live LAN MQTT, Hybrid Mode, and quiet passive cooling on A1 / A1 mini.</span></div>
    <div class="toc-item"><strong>9. G-code Studio: 98 Presets, 124 Nozzles, 27 Filaments</strong><span>Full-speed Tree Support Anti-Knock (0% slowdown), Spiral/Slope Lift Z-Hop, 0.2–0.8 mm nozzles.</span></div>
    <div class="toc-item"><strong>10. G-code Studio Power Tools (PC + Android Offline)</strong><span>Wizard + Diff, Calibration Towers, X-Ray (10 rules), Event Planner, M1006/RTTTL, Macros, Cheat Sheet.</span></div>
    <div class="toc-item"><strong>11. 53 3D Guides, Print Doctor, Library &amp; Slicers</strong><span>12 Print Doctor defects, 3D Library, Downloads Watcher, .3mf Pre-Flight, Slicer Bridge.</span></div>
    <div class="toc-item"><strong>12. 3D Search, Queue, Quoting, ROI, Service &amp; RPG</strong><span>6 3D engines, customer orders, price calculator, stats, PEI wash counter, maintenance, RPG.</span></div>
    <div class="toc-item"><strong>13. Smart Plugs, Notifications &amp; Multi-Vendor Fleet</strong><span>Shelly/Tasmota/Tapo/Kasa/Tuya/HA, Night Auto-Off, Toast/ntfy/Discord, Klipper/Prusa/OctoPrint.</span></div>
    <div class="toc-item"><strong>14. Elgato Stream Deck SDK v2 Plugin</strong><span>1-click installation and all 6 live keys including double-tap Safe Pause and AI Guard.</span></div>
    <div class="toc-item"><strong>15. Complete Reference of All 131 Settings &amp; Backups</strong><span>All 131 synced PC ↔ Android settings, Dark/OLED/Light themes, SHA-256 .zip backups, Stable vs Alpha.</span></div>
    <div class="toc-item"><strong>16. FAQ, Troubleshooting &amp; Shortcuts</strong><span>RFID on A1 mini + AMS Lite, HMS 0500_0500_0001_0007, snapped tree supports, networking, shortcuts.</span></div>
  </div>
  <div class="callout green" style="margin-top:14px">
    <div class="callout-title">Always Available Offline in Both Languages</div>
    Both complete PDF manuals are bundled directly inside the Windows installer and served locally without internet at:
    <code>/docs/manual.pdf?lang=en</code> (or <code>/docs/manual_en.pdf</code>) and <code>/docs/manual.pdf?lang=pl</code> (or <code>/docs/manual_pl.pdf</code>), as well as via the <strong>📘 PDF Manual</strong> button in the left sidebar of the PC app.
  </div>
</section>

<!-- ==================== CHAPTER 1 ==================== -->
<section class="chapter first-inline">
  <div class="ch-kicker">Chapter 1 • Architecture &amp; Setup</div>
  <h2>Installation, Local-First Architecture &amp; First Launch</h2>
  <p>SpoolPilot uses a <strong>Local-First</strong> architecture: its backend server (FastAPI + Python + SQLite) runs locally on your Windows PC on port <code>8090</code>, while the native desktop window (<code>desktop_app.py</code>), Android Companion app, and Stream Deck plugin communicate directly with it or with your printer over LAN — with zero subscription cloud servers.</p>

  <h3>1.1 Release v{VERSION} Installer Packages</h3>
  <table>
    <thead><tr><th style="width:28%">Package</th><th style="width:20%">Platform</th><th style="width:52%">Description &amp; Installation</th></tr></thead>
    <tbody>
      <tr><td><code>SpoolPilot_Setup_v{VERSION}.exe</code></td><td>Windows 10 / 11 (x64)</td><td>Complete Inno Setup installer with bundled backend, web UI, both PDF manuals (EN+PL), and Windows system tray integration. Upgrading overwrites only program binaries — <strong>never touches your database</strong>.</td></tr>
      <tr><td><code>SpoolPilot-v{VERSION}.apk</code></td><td>Android 8.0+ (<code>versionCode 187</code>)</td><td>Signed with a permanent release keystore (updates install cleanly in place without data loss). Includes foreground service, lock-screen status bar, 4 widgets, and full offline G-code Studio.</td></tr>
      <tr><td><code>SpoolPilot-StreamDeck-v{VERSION}.streamDeckPlugin</code></td><td>Elgato Stream Deck (Win/macOS)</td><td>SDK v2 plugin — double-click to install; provides 6 live keys talking directly to the PC server over LAN.</td></tr>
    </tbody>
  </table>

  <h3>1.2 Data Directory &amp; SQLite Database Safety</h3>
  <ul>
    <li><strong>Database &amp; user files:</strong> stored by default at <code>%LOCALAPPDATA%\SpoolPilotData\bambuspool.db</code> (can be overridden via the <code>SPOOLPILOT_DATA_DIR</code> environment variable for 100% isolated testing or portable setups).</li>
    <li><strong>Data subdirectories:</strong> <code>library/</code> (3D Library &amp; Downloads Watcher imports), <code>gcode_cache/</code> and <code>temp/</code> (FTPS <code>.gcode.3mf</code> cache), <code>downloads/</code> (generated Spool-Finisher files), <code>thumbnails/</code>, <code>photos/</code> (post-print photos &amp; AI Guard snapshots), and <code>backups/</code> (SHA-256 verified <code>.zip</code> archives).</li>
    <li><strong>First Launch &amp; Fleet Wizard (45 presets):</strong> opening SpoolPilot on a fresh database launches the printer setup wizard (<em>Settings → Printers &amp; Cloud → + Add Printer</em>). Choose from <strong>45 ready-made presets</strong> covering the entire Bambu Lab lineup (A1 mini, A1, P1P, P1S, X1C, X1E, dual-nozzle H2D), Klipper/Moonraker (Voron, Creality K1/K1C/K2, Elegoo, QIDI, Sovol), PrusaLink (MK4/MK4S, Core One, XL, Mini+), and OctoPrint.</li>
    <li><strong>Windows Autostart &amp; System Tray:</strong> under <em>Settings → Workshop</em>, enable <code>start_with_windows</code> (boots minimized to tray) and <code>close_to_tray</code> (clicking "X" minimizes to tray so background print monitoring never stops).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 2 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 2 • Networking, Pairing &amp; Topologies</div>
  <h2>QR Pairing PC ↔ Android, Network Modes &amp; All 4 Power Topologies</h2>

  <h3>2.1 One-Second QR Pairing (PC ↔ Android)</h3>
  <ol>
    <li>On PC, click <strong>Tools ▾ → 📱 Pair Phone</strong> in the top bar (or <em>Settings → Slicers &amp; Phone</em>). SpoolPilot generates a QR code containing your PC LAN URL (<code>http://192.168.x.x:8090</code>), optional Tailscale VPN address, and a secure pairing token (<code>pc_pair_token</code>) protecting sensitive endpoints (SQLite backups, API keys, settings writes).</li>
    <li>On Android, open <strong>☰ More → 📷 Pair PC QR</strong> (or the QR scanner icon) and point your camera at the PC screen (gallery photo import and manual IP/URL entry are also supported).</li>
    <li>Your phone immediately downloads the full sync bundle (<code>GET /api/mobile/bundle</code>): printer fleet, spools, AMS slots, print history, customer orders, print queue, maintenance tasks, and all 131 settings.</li>
  </ol>

  <h3>2.2 Four Android Network Modes</h3>
  <table>
    <thead><tr><th style="width:22%">Network Mode</th><th style="width:30%">When Active</th><th style="width:48%">Available Capabilities</th></tr></thead>
    <tbody>
      <tr><td><strong>Wi-Fi LAN (PC)</strong></td><td>Phone &amp; PC on the same home Wi-Fi network</td><td>Fastest 2-way sync with PC server, live camera, AI Guard, Spool-Finisher Auto-Import, SQLite backups, and printer control.</td></tr>
      <tr><td><strong>Tailscale VPN</strong></td><td>Away from home (LTE/5G/remote Wi-Fi) with Tailscale active on PC &amp; phone</td><td>Full remote access to your PC server at <code>100.x.y.z:8090</code> (identical features to home LAN).</td></tr>
      <tr><td><strong>4G/5G Bambu Cloud</strong></td><td>Away from home without VPN, or while PC is powered OFF</td><td>Direct live telemetry and history sync via Bambu Cloud API + local spool inventory, drying timers, quoting, and notifications.</td></tr>
      <tr><td><strong>Standalone / Offline</strong></td><td>No internet or intentionally working without a PC</td><td>Direct LAN MQTT (phone ↔ printer directly on local Wi-Fi), full <strong>Offline G-code Studio</strong> (124 nozzle profiles, 27 filaments, M1006), quote calculator, spool inventory, and weighing.</td></tr>
    </tbody>
  </table>

  <h3>2.3 All 4 Power Topologies (PC ON/OFF × Android ON/OFF) &amp; Cloud Catch-Up</h3>
  <table>
    <thead><tr><th style="width:24%">Power Topology</th><th style="width:42%">Behavior During a Print</th><th style="width:34%">Data Integrity &amp; Zero Duplicates</th></tr></thead>
    <tbody>
      <tr><td><strong>PC ON + Android ON</strong></td><td>PC collects LAN MQTT, pulls <code>.gcode.3mf</code> via FTPS, calculates grams with Engine v2, snaps post-print photo, and runs AI Guard. Android stays live-synced with PC.</td><td>Atomic single filament deduction (<code>grams_deducted</code> guard); full 2-way sync.</td></tr>
      <tr><td><strong>PC OFF + Android ON</strong></td><td>Android operates autonomously via Direct LAN MQTT or Bambu Cloud, updating all 4 widgets, lock-screen bar, drying timers, and local offline queue.</td><td>When PC powers back on, offline edits merge idempotently (<code>client_uuid</code> / <code>task_id</code>) — zero double-deduction.</td></tr>
      <tr><td><strong>PC ON + Android OFF</strong></td><td>PC in Windows tray settles the finished print, archives empty spools, cuts Smart Plug (Night Auto-Off), pushes <code>ntfy.sh</code> / Discord alerts, and creates backups.</td><td>Next time Android opens, it pulls the clean, up-to-date state from <code>/api/mobile/bundle</code>.</td></tr>
      <tr><td><strong>PC OFF + Android OFF</strong></td><td>Printer runs autonomously from SD card / Bambu Studio / Bambu Handy (and timed G-code bed cooling runs inside the printer itself!).</td><td>When PC or Android starts up later, <strong>Cloud Catch-Up</strong> detects missed jobs by <code>task_id</code>, logs them to history, deducts filament once, and adds runtime hours!</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== CHAPTER 3 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 3 • Firmware Safety &amp; MQTT Control Modes</div>
  <h2>Bambu MQTT Modes: Cloud-Safe vs Full LAN Developer Mode</h2>
  <p>Recent Bambu Lab firmware introduced <strong>Bambu Authorization Control</strong> — when a printer stays connected to Bambu Cloud (without <em>LAN Only + Developer Mode</em>), it rejects third-party MQTT write packets and pops up <code>HMS 0500_0500_0001_0007</code> on the screen. SpoolPilot handles this seamlessly by auto-detecting restricted firmware and exposing 3 explicit modes on the clickable MQTT pill in the LIVE header (PC and Android):</p>
  <ul>
    <li><span class="pill info">Auto (Recommended)</span> — automatically detects Authorization Control firmware and responds to the very first <code>HMS 0500_0500_0001_0007</code> signal by switching cleanly to Cloud-Safe. When LAN Developer Mode is active, full MQTT write control is used automatically.</li>
    <li><span class="pill warn">🛡️ Cloud-Safe (LED + Read)</span> — mutes all blocked MQTT write packets (zero annoying screen popups!). <strong>Chamber/toolhead LED (<code>ledctrl</code>)</strong>, full live telemetry, camera, FTPS, gram accounting, Spool-Finisher 3MF, software Dryer Feed Bypass, and Smart Plugs all continue working 100% error-free!</li>
    <li><span class="pill">🔓 Full LAN (Developer Mode)</span> — full two-way MQTT control (Pause, Resume, Stop, speed 50–166%, live bed cooling fan, Virtual RFID writes, 1-click MQTT Auto-Refill, AI Guard auto-pause). Requires enabling <em>LAN Only Mode → Developer Mode</em> on the printer touchscreen.</li>
  </ul>

  <h3>3.1 Complete Matrix: What Works in Which Mode? (Also Built Into the App!)</h3>
  <table class="small-table">
    <thead><tr><th style="width:31%">SpoolPilot Feature</th><th style="width:23%">🛡️ Cloud-Safe (Cloud / New FW)</th><th style="width:24%">🔓 Full LAN (Developer Mode)</th><th style="width:22%">📴 PC Off / Offline</th></tr></thead>
    <tbody>
      <tr><td><strong>Live Telemetry, Temps, Layers, ETA, Color Timeline, Engine v2 Accounting</strong></td><td>✅ 100% (LAN MQTT read + FTPS)</td><td>✅ 100% (LAN MQTT + FTPS)</td><td>✅ Android Direct LAN / Cloud Catch-Up</td></tr>
      <tr><td><strong>💡 Chamber / Toolhead LED (<code>ledctrl</code>)</strong></td><td>✅ 100% (zero screen errors!)</td><td>✅ 100%</td><td>✅ Android Direct LAN</td></tr>
      <tr><td><strong>📷 Live Camera + AI Spaghetti Guard</strong></td><td>✅ 100% (scanning + push/Toast alerts)</td><td>✅ 100% (+ automatic print pause)</td><td>— (requires PC server or Bambu Handy)</td></tr>
      <tr><td><strong>🌲 G-code Studio (98 presets, 124 nozzle profiles, 27 filaments, Towers, X-Ray, Melodies)</strong></td><td>✅ 100%</td><td>✅ 100%</td><td>✅ 100% (including Android Offline!)</td></tr>
      <tr><td><strong>❄️ Hybrid PEI Bed Cooling (G-code + LAN MQTT)</strong></td><td>✅ Autonomous G-code timer + thermistor alert</td><td>✅ G-code timer + live MQTT finish to exact °C</td><td>✅ Autonomous G-code timer inside printer</td></tr>
      <tr><td><strong>🥇 Spool-Finisher <code>.gcode.3mf</code> (Auto-Import + FTPS)</strong></td><td>✅ 100% (send via Bambu Connect / Studio)</td><td>✅ 100%</td><td>✅ 100% (local file)</td></tr>
      <tr><td><strong>🔥 Dryer Feed Bypass (External Dryer)</strong></td><td>✅ 100% (software accounting, zero popups)</td><td>✅ 100% (+ Virtual RFID profile write)</td><td>✅ Local Android state sync</td></tr>
      <tr><td><strong>⏸️ Pause / Stop / Speed / Manual Fan / Virtual RFID / 1-Click MQTT Auto-Refill</strong></td><td>🔒 Blocked by FW (use 1-click Bambu Handy or Spool-Finisher .3mf)</td><td>✅ 100%</td><td>—</td></tr>
      <tr><td><strong>🔌 Smart Plugs, Backups, Notifications, Quoting, Stats, Maintenance</strong></td><td>✅ 100%</td><td>✅ 100%</td><td>✅ 100%</td></tr>
    </tbody>
  </table>

  <div class="callout blue">
    <div class="callout-title">Key Advice for Bambu Lab A1 / A1 mini + AMS Lite Owners</div>
    If you keep Bambu Handy cloud access on the latest firmware, pick <strong>Auto</strong> or <strong>Cloud-Safe</strong> — you keep 100% of Bambu Handy, full telemetry, FTPS <code>.gcode.3mf</code> fetching, precision gram accounting, LED control, <strong>Spool-Finisher .3mf</strong> (finish RFID spools on AMS Lite!), and autonomous G-code bed cooling, without a single HMS popup on your printer screen.
  </div>
</section>

<!-- ==================== CHAPTER 4 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 4 • LIVE Dashboard &amp; Modern UI</div>
  <h2>LIVE Screen, Clean vs Expert Mode, AI Spaghetti Guard &amp; 4 Android Widgets</h2>

  <h3>4.1 Modern 1-Glance LIVE Layout (PC Windows &amp; Android)</h3>
  <ul>
    <li><strong>Streamlined Printer Header:</strong> active printer name + <strong>1 primary status pill</strong> (<code>Printing %</code> / <code>Cooling PEI</code> / <code>Ready</code> / <code>Offline</code>) + <strong>1 clickable MQTT mode pill</strong> (jumps straight to mode switcher &amp; compatibility matrix). Model, build volume, driver, IP address, firmware version, and Wi-Fi signal sit cleanly in a single understated subtitle line below.</li>
    <li><strong>Calm IDLE View:</strong> whenever the printer is idle (<code>IDLE</code> / <code>OFFLINE</code> at <code>0%</code>), the redundant <code>0%</code> progress bar and <code>0/0</code> layer counter collapse automatically for visual clarity. The moment a print starts, progress, layers, ETA, fan speeds, and active spool risk unfold smoothly.</li>
    <li><strong>Max 3 Everyday Actions + <code>⋯ More Actions</code>:</strong> directly below temperatures (Nozzle, Secondary Nozzle on H2D, PEI Bed, Chamber with live <code>°C / °F</code> toggle) sit only core daily buttons (PC: <em>Bed Cooling</em>, <em>Camera</em>, <em>⋯ More</em>; Android: <em>Bambu Handy</em>, <em>Bed Cooling</em>, <em>⋯ More Actions</em>). Infrequent actions (LED, AMS Color Swap, Bed Alert, Night Auto-Off, Lock-Screen Bar) live neatly inside the expandable menu.</li>
    <li><strong>Active Spool &amp; 3-State Runout Risk Margin:</strong> during printing, SpoolPilot forecasts real consumption using Engine v2 and computes a dynamic <em>drift margin</em> (<code>clamp(grams_since_weigh × 2.5%, 5 g, 30 g)</code>), displaying: <span class="pill">Safe (Green)</span>, <span class="pill warn">Risk (Amber — reserve below margin)</span>, or <strong>Insufficient Filament (Red)</strong>.</li>
    <li><strong>AMS Color-Change Timeline &amp; G-code Job Details:</strong> displays exact minutes and clock time until the next filament swap plus complete slicer metadata (layer height, walls, infill, Flow Ratio, PA K, temps, and objects skipped via <em>Skip Object</em>).</li>
  </ul>

  <h3>4.2 Clean Mode (Everyday) vs Expert Mode (Synced PC ↔ Android)</h3>
  <p>The <code>ui_experience_mode</code> setting (<code>clean</code> / <code>expert</code>) sits at the top of Settings and as a 1-click pill in the bottom-left PC sidebar (<code>✨ Mode: Clean</code>) and inside Android's <em>☰ More</em> drawer. <strong>Clean Mode</strong> (default) hides non-everyday modules (RPG/Gamification, 6-engine 3D search, feature map) while preserving 100% of your core workshop. Switching to <strong>Expert Mode</strong> instantly restores every single power module with zero data loss.</p>

  <h3>4.3 AI Spaghetti Guard (Compact 1-Row Status)</h3>
  <p>On the PC dashboard, <strong>AI Spaghetti Guard</strong> collapses by default to a single clean status row (status badge, ON/OFF toggle, <em>Scan Frame</em> button). Clicking the header or receiving a warning/alert automatically expands the live frame preview, <em>Sobel Chaos / Blob</em> metrics (local CV v2 + optional Google Gemini Vision API), Auto-Pause safeguard (≥85%, Full LAN), and inspection log.</p>

  <h3>4.4 Lock-Screen Bar &amp; 4 Native Android Home-Screen Widgets</h3>
  <ul>
    <li><strong>Background Service (<code>SpoolPilotForegroundService</code>):</strong> persistent silent notification displaying live %, layer, ETA, and temperatures — keeps updating even when the app is closed (including prints started from PC or Bambu Studio).</li>
    <li><strong>4 Native Android Widgets:</strong> <code>MiniPrinterWidget</code> (compact 2×1), <code>SlimStatusWidget</code> (sleek 4×1 progress bar), <code>PrinterAppWidget</code> (full 4×2 card with temps, layers, and ETA), and <code>SpoolRackWidget</code> (4-slot AMS view with colors and remaining grams).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 5 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 5 • Spool Inventory &amp; Drying</div>
  <h2>Spool Inventory, Archive, Shopping List, Drying &amp; NFC / QR / EAN / AI Scanners</h2>

  <h3>5.1 Managing Spools, Refills &amp; "Physically Empty (0 g)" vs "Archive"</h3>
  <ul>
    <li><strong>Adding &amp; Editing a Spool:</strong> brand (built-in color catalog with automatic HEX matching), material, subtype (Basic, Matte, Silk, HF, CF, Marble…), label net weight (1000 g / 500 g / 250 g), individual empty spool tare (<code>core_weight</code>), material density <code>density_g_cm3</code> (auto-filled from material/subtype), price/kg, diameter (1.75 / 2.85 mm), calibration profile (Flow Ratio, PA K, nozzle &amp; bed temps), EAN barcode, notes, and the <strong>♻️ Refill</strong> flag (tracks reusable empty cores).</li>
    <li><strong>Critical Distinction When Finishing a Spool:</strong>
      <ul>
        <li><strong>🏁 Physically Empty (0 g → Archive + Calibrate)</strong> (<code>POST /api/spools/{id}/finish</code>) — use <em>only</em> when the spool actually ran all the way down to the bare core! Records exact 0 g, triggers global &amp; per-material EMA calibration, unlinks AMS/queue slots, writes a cloud tombstone (so Bambu Cloud never resurrects an empty spool!), and provides instant <em>Undo</em> (<code>undo-finish</code>).</li>
        <li><strong>📦 Archive (No Calibration)</strong> — use when storing away, selling, or discarding a partially used spool. Moves it cleanly to Archive without touching calibration factors.</li>
      </ul>
    </li>
    <li><strong>Shopping List &amp; Burn-Rate Forecast:</strong> SpoolPilot calculates your average consumption rate (g/week) and suggests an "Order By" date factoring in delivery lead time (<code>reorder_lead_days</code>). Add low spools (or Refills) to your Shopping List with store links in 1 click.</li>
  </ul>

  <h3>5.2 Filament Drying, Timers &amp; AMS Hygrometer</h3>
  <ul>
    <li>Each material family has its own drying interval (<code>dry_days_pa_tpu</code> = 3 days, <code>dry_days_petg_abs</code> = 7 days, <code>dry_days_pla</code> = 30 days — or overridden per spool).</li>
    <li>Starting a dryer timer (e.g., 4h / 55°C) runs a synced countdown on PC and Android, alerts on completion, and logs full drying history. Includes a 1-click <strong>Snooze 3 Days</strong> button.</li>
    <li>On enclosed AMS units (AMS / AMS 2 Pro / AMS HT), exceeding <code>ams_humidity_alert_pct</code> fires a humidity alert (with 6-hour cooldown and 5% hysteresis; open AMS Lite units are intelligently skipped).</li>
  </ul>

  <h3>5.3 Scanners: QR, NFC, EAN/UPC Barcodes &amp; AI Label Scanner (Gemini Vision)</h3>
  <ul>
    <li><strong>Printable QR/NFC Labels (<code>/spools/labels</code>):</strong> generate print-ready QR stickers for spools; on Android, write NTAG213/215 NFC tags with a single tap — later tapping a spool immediately opens its card or assigns it to an AMS slot.</li>
    <li><strong>EAN/UPC Barcodes + AI Label Scanner:</strong> scan box barcodes or snap a photo of any spool label (Google Gemini Vision API works on PC and Android over both Wi-Fi and 4G/5G) to auto-fill brand, material, color, weight, and recommended temperatures.</li>
  </ul>
</section>

<!-- ==================== CHAPTER 6 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 6 • Precision Filament Accounting v2</div>
  <h2>Filament Accounting Engine v2, Kitchen-Scale Weighing &amp; 4 Hard Safeguards</h2>
  <p>Version v{VERSION} upgrades gram tracking to kitchen-scale accuracy through 5 cooperating engines protected by <strong>4 ironclad safeguards guaranteeing ZERO double-counting of the same waste</strong>:</p>

  <table>
    <thead><tr><th style="width:27%">Engine v2 Mechanism</th><th style="width:45%">How It Works in Practice</th><th style="width:28%">Settings / Endpoint</th></tr></thead>
    <tbody>
      <tr><td><strong>1. Dynamic G-code Startup Overhead + M983</strong></td><td>Instead of a blind flat 1.5 g fee, parses actual extrusion before Layer 1 from <code>.gcode.3mf</code> (e.g., ~0.34 g with Turbo Start / Poop Saver vs ~2.3–2.5 g with stock flush + <code>M983</code> Flow Cal). Also verifies live stage <code>stg_cur == 8</code> (unchecking Flow Dynamics in Bambu Studio never adds phantom 0.95 g!).</td><td><code>dynamic_gcode_overhead</code> (ON), <code>m983_flow_cal_overhead_g</code> (0.95 g), fallback <code>per_print_overhead_g</code> (1.5 g)</td></tr>
      <tr><td><strong>2. Idle Manual Load / Purge Deduction (<code>stg_cur==24</code>)</strong></td><td>When the printer is <code>IDLE</code> and you trigger a manual Load or Purge from the touchscreen or Handy, SpoolPilot automatically deducts the small purge waste (default 1.0 g) from the active AMS/external slot after completion (respecting Dryer Feed Bypass + 12 s debounce). <strong>Never fires mid-print!</strong></td><td><code>track_manual_load_purge</code> (ON), <code>manual_load_purge_g</code> (1.0 g), logged as <code>manual_purge</code></td></tr>
      <tr><td><strong>3. Density Correction + Per-Material EMA</strong></td><td>Applies <code>spool_density / slicer_density</code> (e.g., PLA Matte 1.32 vs Generic PLA 1.24 = +6.45% accuracy!). Dedicated EMA self-calibration (<code>α=0.30</code>) learns separate waste factors for <code>PLA</code>, <code>PLA MATTE</code>, <code>PLA-CF</code>, <code>PETG</code>, <code>TPU</code>, etc. — weighing PETG never skews PLA!</td><td><code>use_density_correction</code> (ON), <code>per_material_calibration</code> (ON), spool field <code>density_g_cm3</code></td></tr>
      <tr><td><strong>4. Dedicated AMS Color-Change Counter</strong></td><td>Separates percentage print loss from mechanical cut/tip micro-waste per AMS tool swap (default 0.10 g/swap — never duplicates slicer flush volume!). Cancelled prints count only swaps executed up to the cancellation layer.</td><td><code>ams_change_waste_g</code> (0.10 g/swap)</td></tr>
      <tr><td><strong>5. Individual Tare from New Full Spool (1000 g)</strong></td><td>Weigh a brand-new full spool once on a kitchen scale (e.g., 1258 g for a 1000 g net spool) inside the Weigh modal (PC &amp; Android) → SpoolPilot calculates and locks the exact empty core tare of <strong>that specific spool</strong> (<code>258.0 g</code>). Every future check weighs within ±1 g!</td><td><code>POST /api/spools/{id}/calibrate-tare</code> &amp; <em>Weighing a NEW full spool?</em> box</td></tr>
    </tbody>
  </table>

  <div class="callout green">
    <div class="callout-title">4 Ironclad Safeguards (Zero Double-Counting &amp; Zero Calibration Drift)</div>
    <ol style="margin-bottom:0">
      <li><strong>Either exact G-code measurement OR flat fallback — NEVER both:</strong> flat <code>per_print_overhead_g</code> (1.5 g) applies strictly when <code>.gcode.3mf</code> was unavailable (e.g., Cloud without FTPS) or contained no pre-layer-1 extrusion moves.</li>
      <li><strong>Outlier Rejection (&gt;12–15% delta):</strong> a single unlogged offline print or discarded tail end will never corrupt your waste factor.</li>
      <li><strong>EMA Smoothing (α = 0.28–0.30) + Hard 0% – 6% Clamp:</strong> calibration adapts gently spool by spool and can never run away.</li>
      <li><strong>Zero Retroactive Mutation:</strong> calibration (including the optional on-demand <em>Archived Spools Calibration Preview ≥500 g consumed &amp; 1–80 g residual</em> at <code>GET /api/spools/calibration-preview</code>) applies strictly to <strong>future</strong> prints — never altering history or current spool weights.</li>
    </ol>
  </div>
</section>

<!-- ==================== CHAPTER 7 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 7 • Complete AMS Toolkit</div>
  <h2>All AMS Tools &amp; Running Spool Ends Down to Zero</h2>
  <p>Every AMS tool is organized inside one clean segmented panel: on PC under <strong>Library &amp; Slicers → AMS Color Swap</strong> (5 tabs), and on Android under <strong>⋯ More Actions → AMS Color Swap</strong> (4 tabs):</p>

  <table>
    <thead><tr><th style="width:23%">AMS Tool</th><th style="width:20%">Mode Compatibility</th><th style="width:57%">Purpose &amp; Workflow</th></tr></thead>
    <tbody>
      <tr><td><strong>🥇 Spool-Finisher <code>.gcode.3mf</code> (With Auto-Import!)</strong></td><td>✅ Cloud-Safe, ✅ Full LAN, ✅ Offline, ✅ Bambu RFID + AMS Lite!</td><td>Solves the RFID/AMS Lite lock when continuing with a <em>different color</em> without pausing! Click <strong>⚡ Auto-Import &amp; Analyze</strong> (auto-discovers your latest sliced <code>.gcode.3mf</code> from active FTPS print, 3D Library, Downloads, or Slicer cache — or <strong>📡 Pull from Printer</strong>). SpoolPilot computes the exact safe layer before runout, injects a clean <code>M620/T/M621</code> swap, recalculates <code>.md5</code>, updates <code>slice_info.config</code>, and auto-saves the ready file to 3D Library (1 click → Bambu Connect).</td></tr>
      <tr><td><strong>⚡ 1-Click Smart 0 g Auto-Refill</strong></td><td>🔓 Full LAN (automatic) or 🛡️ Cloud-Safe (guided)</td><td>Enables firmware <em>AMS Filament Backup</em> and temporarily clones the finishing slot's color/profile onto any backup slot color, running the old spool all the way to 0 g. After printing, <strong>automatically restores the true backup color &amp; RFID reading</strong>!</td></tr>
      <tr><td><strong>🔥 Dryer Feed Bypass (External Dryer)</strong></td><td>✅ Cloud-Safe (software) &amp; 🔓 Full LAN (+ RFID)</td><td>Have a Bambu RFID spool mounted on an AMS Lite holder, yet want to feed filament straight from an external dryer (Sunlu S2 / Space Pi) into that same feeder without removing the mounted spool? Enable Dryer Feed Bypass: SpoolPilot parks the holder spool, tracks 100% of grams and Pre-Flight checks against the dryer spool (zero screen popups in Cloud-Safe!), and restores the holder spool in 1 click afterwards.</td></tr>
      <tr><td><strong>🔄 Pause Swap (Mid-Print Refill)</strong></td><td>✅ Cloud-Safe &amp; 🔓 Full LAN</td><td>When a print paused on runout and you physically load a fresh spool into the same slot: enter the current progress %, and SpoolPilot archives the empty spool (0 g + self-calibration) while splitting the ongoing job's grams proportionally between old and new spools.</td></tr>
      <tr><td><strong>📡 Virtual RFID &amp; 🔓 AMS Lite Unlock</strong></td><td>🔓 Full LAN (Developer Mode)</td><td>Writes color, filament profile (<code>tray_info_idx</code>), min/max temperatures, and K-Factor (Pressure Advance) directly from your SpoolPilot inventory to any AMS slot in 1 click. <em>AMS Lite Unlock</em> disables <code>tray_read_option</code> so even genuine RFID slots can be cloned after retracting/re-inserting the tip by 3 cm.</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== CHAPTER 8 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 8 • Hybrid PEI Bed Cooling</div>
  <h2>Post-Print Bed Cooling: G-code vs LAN MQTT, Hybrid Mode &amp; A1 / A1 mini</h2>
  <p>SpoolPilot never uses the hazardous <code>M190 R</code> command (which triggers HMS errors on Bambu Lab firmware). Instead, it provides <strong>two complementary cooling engines — and you can enable BOTH AT ONCE (Hybrid Mode)!</strong></p>

  <table>
    <thead><tr><th style="width:24%">Cooling Engine</th><th style="width:22%">Where to Enable</th><th style="width:54%">How It Works &amp; When It Excels</th></tr></thead>
    <tbody>
      <tr><td><strong>1. G-code Timed Cooling (<code>machine_end_gcode</code>)</strong></td><td>G-code Studio → Wizard → <em>Bed Cooling (G-code)</em></td><td>Bakes a safe hover sequence + <code>G4 S...</code> timer at 100% part-fan straight into your printer profile / <code>.3mf</code> file. <strong>Works 100% in Cloud-Safe AND even when both PC and phone are turned OFF!</strong></td></tr>
      <tr><td><strong>2. Live LAN MQTT Cooling</strong></td><td>Settings (PC &amp; Android) → <em>Keep cooling fan ON until bed cools</em> + target °C (e.g., 35°C)</td><td>Monitors the real bed thermistor over LAN MQTT after print finish, keeping cooling fan at 100% (with a 25 min safety cap) until the bed physically reaches your exact °C threshold, then shuts off the fan and parks. Requires PC ON + Full LAN Developer Mode.</td></tr>
      <tr><td><strong>3. Hybrid Mode (BOTH AT ONCE!)</strong></td><td>G-code Studio Wizard → <strong>⚡ Enable Both (Hybrid)</strong> button</td><td>In Cloud-Safe or with PC OFF, the autonomous G-code timer runs completely and parks cleanly. In Full LAN + PC ON, if the bed is still above your target °C after the G-code timer finishes, LAN MQTT safely raises Z (<code>ZUP</code>), sweeps back over the print (<code>ZHOVER +10 mm</code>), finishes cooling to exact thermistor °C, parks, and sends <code>M18</code>! <strong>Zero conflicts and zero trapped toolhead!</strong></td></tr>
    </tbody>
  </table>

  <div class="callout amber">
    <div class="callout-title">Why Does "Quiet Passive Cooling" Appear on A1 / A1 mini?</div>
    On open-frame printers (A1 / A1 mini), hovering the part-cooling fan (<code>P1</code>) above the print cools the PEI plate rapidly. There are <strong>two specific exceptions</strong>:
    <ul style="margin-bottom:0">
      <li><strong>Very tall prints near the Z ceiling</strong> (&gt;175 mm on A1 mini or &gt;251 mm on A1): there is no vertical clearance to hover safely over the model, and blasting <code>P1</code> at 100% over the side rubber wiper does not cool the bed and only whines loudly — so SpoolPilot automatically switches to quiet passive cooldown + exact thermistor alert.</li>
      <li><strong>Cloud-Safe Mode (MQTT writes blocked):</strong> if G-code timed cooling is not baked into the file, SpoolPilot never sends blocked MQTT fan commands (zero HMS errors); instead, it silently watches the live thermistor and notifies you the moment the bed hits ≤35°C.</li>
    </ul>
  </div>
</section>

<!-- ==================== CHAPTER 9 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 9 • G-code Studio: Profile Library &amp; Anti-Knock</div>
  <h2>98 Presets, 124 Nozzle Profiles (0.2–0.8 mm) with Tree Anti-Knock &amp; 27 Filaments</h2>
  <p><strong>G-code Studio</strong> runs 100% on PC and <strong>100% OFFLINE on Android</strong> (identical catalog synced via <code>export_gcode_studio_offline.py</code>). Every preset and profile installs in 1 click directly into Bambu Studio / OrcaSlicer or injects straight into any <code>.3mf</code> / <code>.gcode</code> file.</p>

  <h3>9.1 Breakdown of All 124 Nozzle Process Profiles &amp; Built-In Full-Speed Anti-Knock</h3>
  <table>
    <thead><tr><th style="width:18%">Nozzle Size</th><th style="width:14%">Profile Count</th><th style="width:68%">Use Cases &amp; Built-In Tree Support Protection</th></tr></thead>
    <tbody>
      <tr><td><strong>0.2 mm</strong></td><td>30 profiles</td><td>Miniatures, figurines, micro-text, jewelry, lithophanes (0.06–0.14 mm layers) with reinforced slim tree branches.</td></tr>
      <tr><td><strong>0.4 mm</strong></td><td>31 profiles</td><td>All-purpose quality, speed, structural strength, mechanical parts, vase mode, and multi-color AMS prints.</td></tr>
      <tr><td><strong>0.6 mm</strong></td><td>33 profiles</td><td>Fast functional parts, Gridfinity, enclosures, and fiber-filled composites (PLA-CF, PETG-CF, PA6-CF).</td></tr>
      <tr><td><strong>0.8 mm</strong></td><td>30 profiles</td><td>Heavy structural parts, rapid drafts, planters, thick walls, and maximum volumetric flow.</td></tr>
    </tbody>
  </table>

  <div class="callout green">
    <div class="callout-title">Full-Speed Tree Support Anti-Knock (0% Print Slowdown!) Built Into EVERY Profile</div>
    Snapping or knocking over tree supports (especially on A1 / A1 mini bed-slingers) is eliminated <strong>without slowing print speed</strong> — SpoolPilot ships this protection baked into <strong>all 119 non-vase process profiles</strong> (out of 124 total) and <strong>all 27 filament profiles</strong>:
    <ul style="margin-bottom:0">
      <li><strong>Non-crossing infill:</strong> strictly <code>gyroid</code> or <code>crosshatch</code> (zero self-intersecting <em>Grid/Cubic</em> ridges catching the nozzle).</li>
      <li><strong>Reinforced tree geometry:</strong> <code>tree_support_wall_count = 2</code>, wide <code>tree_support_brim_width = 7–8 mm</code>, 40° branch angle, sturdy trunk diameter, and clean <code>0.20–0.22 mm</code> top Z-distance.</li>
      <li><strong><code>reduce_crossing_wall = 1</code> + <code>reduce_infill_retraction = 0</code>:</strong> travel moves detour around outer walls and execute a clean Z-Hop on every jump.</li>
      <li><strong>All 27 filament profiles feature Spiral / Slope Lift Z-Hop:</strong> <code>0.5 mm Spiral Lift</code> for PLA, <code>0.6 mm Spiral Lift</code> for PETG &amp; composites (CF/ABS/ASA/PA), <code>0.4 mm Slope Lift</code> for soft TPU — the nozzle glides cleanly over curled tips at full speed!</li>
      <li><strong>1-Click Repair Preset:</strong> <code>tree_support_antiknock</code> (preset #98) upgrades any existing MakerWorld <code>.3mf</code> project in a single click!</li>
    </ul>
  </div>
</section>

<!-- ==================== CHAPTER 10 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 10 • G-code Studio Power Tools</div>
  <h2>Start/End Wizard, Calibration Towers, X-Ray Inspector, Events, Melodies &amp; Macros</h2>
  <p>Every advanced Power Tool works both on PC and 100% offline on Android (exporting ready-to-print <code>.gcode</code> / <code>.3mf</code> / profile templates):</p>
  <table>
    <thead><tr><th style="width:27%">G-code Studio Tool</th><th style="width:73%">Capabilities &amp; Practical Use</th></tr></thead>
    <tbody>
      <tr><td><strong>🧙 Start/End G-code Wizard + Diff vs Stock</strong></td><td>5 curated templates (including <em>Turbo Start + Poop Saver</em> saving time and ~1.1 g on every print, <em>Silent Start</em>, and <em>Hybrid Cooling</em>). Live <strong>Diff vs Stock</strong> highlights every added/removed G-code line in green/red before saving.</td></tr>
      <tr><td><strong>🗼 Calibration Towers Suite</strong></td><td>Injects exact calibration steps directly into any <code>.3mf</code>, <code>.gcode.3mf</code>, or <code>.gcode</code> file: <strong>PA K-Factor</strong> (<code>M900</code>), <strong>Flow %</strong> (<code>M221</code>), <strong>Speed %</strong> (<code>M220</code>), <strong>Fan %</strong> (<code>M106</code>), and <strong>Temperature</strong> (<code>M104</code>) — complete with a printable <strong>Z-height ruler table (mm → value)</strong> for caliper inspection.</td></tr>
      <tr><td><strong>🔬 Layer X-Ray Inspector &amp; Safety Audit</strong></td><td>Parses any sliced file to render 4 SVG charts (nozzle temp, bed temp, fan %, speed/Z) and runs <strong>10 hardware safety rules</strong> (catching forbidden <code>M190 R</code>, printer X/Y/Z axis bounds overflow, PTFE/material over-temp, missing cooling, excessive retractions, missing <code>G90</code> reset).</td></tr>
      <tr><td><strong>🎯 Multi-Layer Event Planner</strong></td><td>Schedules unlimited actions by layer index or <code>Z mm</code> height: magnet/nut insertion pauses (<code>M400 U1</code>), color changes (<code>M600</code>), buzzer cues (<code>M1006</code>), and dynamic temperature, speed, or fan overrides.</td></tr>
      <tr><td><strong>🎵 M1006 Melody Composer &amp; RTTTL Importer</strong></td><td>12 built-in end-of-print melodies + visual note sequencer (with volume control and 100% offline Web Audio preview!) + classic RTTTL ringtone importer and <strong>🧙 Send to End G-code Wizard</strong> button.</td></tr>
      <tr><td><strong>🔧 4 Offline Service Macros</strong></td><td>Generates printer-specific <code>.gcode</code> files: <strong>Cold-Pull</strong> (nylon/PLA nozzle declogging), <strong>Heat-Soak</strong> (bed/chamber pre-warming), <strong>Safe Nozzle Swap</strong> (front-center parking), and <strong>Color-Flush Purge</strong> (clearing dark pigments).</td></tr>
      <tr><td><strong>📂 Profile Manager + JSON Comparator + Cheat Sheet</strong></td><td>Browse and deduplicate Bambu/Orca profiles, <strong>⚖️ Compare 2 Profiles</strong> (color-coded JSON parameter Diff), export/import <code>.zip</code> bundles, plus a searchable offline <strong>25-Command Bambu G-code Cheat Sheet</strong>.</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== CHAPTER 11 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 11 • Knowledge Base, 3D Library &amp; Slicers</div>
  <h2>53 3D Guides, Print Doctor (12 Defects), 3D Library &amp; Slicer Bridge</h2>

  <h3>11.1 53 Bilingual 3D Guides + Print Doctor + Reference Tables</h3>
  <ul>
    <li><strong>53 practical guides (EN + PL):</strong> grouped by topic (calibration, PLA/PETG/TPU/ABS/PA-CF materials, 0.2–0.8 mm nozzles, tree supports, AMS, drying, PEI adhesion, threads &amp; hardware, safety). Includes dedicated <strong>Guide #53</strong> on eliminating snapped tree supports without slowing down.</li>
    <li><strong>Print Doctor (12 common defects):</strong> interactive symptom → root cause → exact fix parameters (snapped tree supports, stringing, corner warping, Z-seam, weak first layer, nozzle clogs, and more).</li>
    <li><strong>Workshop Reference Tools:</strong> metric M2–M8 bolt &amp; heat-set insert clearance table plus an interactive <strong>Material Comparator</strong> (strength, HDT heat resistance, flexibility, drying intervals).</li>
  </ul>

  <h3>11.2 3D Library, Downloads Watcher, Pre-Flight Check &amp; Slicer Bridge</h3>
  <ul>
    <li><strong>Windows Downloads Watcher (<code>watch_windows_downloads</code>):</strong> automatically captures downloaded <code>.stl</code>, <code>.3mf</code>, <code>.gcode.3mf</code>, <code>.step</code>, <code>.obj</code>, and <code>.zip</code> archives (e.g., Thingiverse/Cults3D), renders an isometric 3D thumbnail, calculates X×Y×Z dimensions, volume cm³, A1 mini plate fit, and estimated grams. Inspects <code>Zone.Identifier</code> streams so files opened directly from MakerWorld into Bambu Studio are never duplicated.</li>
    <li><strong><code>.3mf</code> Pre-Flight Check:</strong> drop any sliced <code>.gcode.3mf</code> before printing to verify every color's gram demand against live AMS spool balances (including drift margin) and catch nozzle diameter mismatches or runout risks early.</li>
    <li><strong>Slicer Bridge (Bambu Studio, OrcaSlicer, PrusaSlicer, Creality Print):</strong> auto-syncs active spools, HEX colors, prices/kg, and calibration profiles (Flow / PA K) directly into slicer filament presets (<code>studio_auto_sync_spools</code>, <code>export_all_slicers</code>) and opens models with live AMS slots pre-injected (<code>studio_inject_ams_spools</code>).</li>
  </ul>
</section>

<!-- ==================== CHAPTER 12 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 12 • Workshop, Business, Maintenance &amp; Discovery</div>
  <h2>3D Search, Print Queue, Quoting, ROI, Statistics, PEI Maintenance &amp; RPG</h2>
  <div class="two-col">
    <div class="box">
      <h4>🔍 3D Search &amp; Discovery (Expert Mode)</h4>
      <p>Bilingual EN+PL search (<code>search_bilingual_enabled</code>) querying <strong>6 engines simultaneously</strong> (MakerWorld, Printables, Thingiverse with optional API token, Thangs, Cults3D, GrabCAD), personalized <em>For You (200+ models)</em> matched to your spools and history, 48 categories, and 260 Blueprint ideas.</p>
    </div>
    <div class="box">
      <h4>📋 Print Queue &amp; Customer Orders</h4>
      <p>Schedule print batches with assigned spool, 3D Library model, priority, customer name, quoted price, and <em>Night Auto-Off</em> toggle. The <strong>Orders &amp; ROI</strong> tracker calculates revenue, filament + power cost, net margin, and printer payback progress (<code>printer_purchase_price_pln</code>).</p>
    </div>
    <div class="box">
      <h4>💰 Quote Calculator (1 Click from History or Manual)</h4>
      <p>Computes accurate client or friend pricing factoring in actual grams, spool cost, electricity (including <strong>dual-zone night tariff</strong>), machine depreciation (/h), manual labor, waste %, failure risk %, profit margin %, and VAT %.</p>
    </div>
    <div class="box">
      <h4>📊 Statistics, 7×4 Heatmap &amp; PEI Maintenance</h4>
      <p>Complete print log with per-AMS-slot breakdown, finish photo, kWh cost, and archived <code>.3mf</code>. 7×4 activity heatmap, inventory valuation, runtime hours, maintenance schedule (axis lubrication, nozzle cleaning, belts) with <code>maintenance_warn_before_hours</code> lead alerts, and PEI plate wash counter (<code>pei_wash_interval_prints</code>).</p>
    </div>
  </div>
  <p style="margin-top:6px"><strong>🏆 RPG &amp; Gamification (optional, hidden in Clean Mode):</strong> 156 workshop goals and challenges, ranks, printing streaks, and XP badges for calibrations, drying, and clean prints — completely toggleable via <code>gamification_enabled</code>.</p>
</section>

<!-- ==================== CHAPTER 13 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 13 • Automation, Alerts &amp; Multi-Vendor Fleet</div>
  <h2>Smart Plugs, Notifications, Quiet Hours &amp; Multi-Printer Fleet</h2>

  <h3>13.1 Smart Plugs &amp; Safe Night Auto-Off</h3>
  <ul>
    <li><strong>7 Supported Integrations (100% PC + Android Parity):</strong> <code>Shelly</code> (Gen1/Gen2/Gen3), <code>Tasmota</code>, <code>TP-Link Tapo</code>, <code>TP-Link Kasa</code>, <code>Tuya</code> (Local Key + Device ID), <code>Home Assistant</code>, and custom <code>Webhook</code> (SSRF-hardened).</li>
    <li><strong>Night Auto-Off (<code>smart_plug_auto_off_night</code>):</strong> after a print completes, SpoolPilot <strong>never cuts power while the hotend is hot</strong> — it waits until nozzle temperature drops safely below <code>smart_plug_off_nozzle_c</code> (default 50°C), with <code>NaN</code> sensor protection, before cleanly cutting mains power.</li>
  </ul>

  <h3>13.2 Notification Channels &amp; Quiet Hours</h3>
  <ul>
    <li><strong>4 Parallel Channels:</strong> native Windows Toast notifications, browser notification center (+ optional chime &amp; TTS voice announcements), <strong>ntfy.sh</strong> (account-free mobile push), and <strong>Discord Webhook</strong>.</li>
    <li><strong>Quiet Hours (<code>quiet_hours_enabled</code>, default 22:00–07:00):</strong> mutes non-critical alerts (progress milestones, stage transitions) overnight while always letting safety-critical alarms (AI Spaghetti Guard) through.</li>
  </ul>

  <h3>13.3 Multi-Vendor Fleet (45 Presets, 1-Click Switching)</h3>
  <table>
    <thead><tr><th style="width:22%">Driver</th><th style="width:26%">Protocol</th><th style="width:52%">Capabilities</th></tr></thead>
    <tbody>
      <tr><td><strong>Bambu Lab (Verified)</strong></td><td>LAN MQTT (8883) + FTPS (990) + Cloud API</td><td>Full telemetry, AMS/AMS Lite/AMS 2 Pro/AMS HT, H2D dual-nozzle, <code>.gcode.3mf</code>, camera, LED, Cloud-Safe &amp; Developer Mode.</td></tr>
      <tr><td><strong>Klipper / Moonraker</strong></td><td>HTTP REST (default port 7125)</td><td>Live telemetry, exact <code>filament_used_mm → g</code> using spool density, pause/resume/stop, MJPEG/snapshot camera for AI Guard.</td></tr>
      <tr><td><strong>PrusaLink</strong></td><td>REST API v1 (API Key)</td><td>Supports Prusa MK4/MK4S, Core One, XL, Mini+ — status, temps, progress, print control, and active spool deduction.</td></tr>
      <tr><td><strong>OctoPrint / Marlin</strong></td><td>OctoPrint REST API (API Key)</td><td>Universal support for Marlin/Ender/Anycubic/Artillery printers with camera streaming and gram tracking.</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== CHAPTER 14 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 14 • Elgato Stream Deck</div>
  <h2>Elgato Stream Deck SDK v2 Plugin (6 Live Hardware Keys)</h2>
  <p>Download <code>SpoolPilot-StreamDeck-v{VERSION}.streamDeckPlugin</code> from GitHub Releases and double-click to install into the Elgato Stream Deck app. In the Property Inspector, enter your PC server URL (default <code>http://127.0.0.1:8090</code> or LAN IPv4 / bracketed IPv6) and optional pairing token.</p>
  <table>
    <thead><tr><th style="width:26%">Key Action (UUID)</th><th style="width:30%">Live Display (SVG)</th><th style="width:44%">Button Press Action</th></tr></thead>
    <tbody>
      <tr><td><strong>Print Progress &amp; ETA</strong><br><code>com.spoolpilot.progress</code></td><td>Progress ring %, current layer, remaining ETA, or Ready/Offline badge.</td><td>Forces an instant telemetry refresh and opens the SpoolPilot LIVE dashboard.</td></tr>
      <tr><td><strong>Nozzle &amp; Bed Temps</strong><br><code>com.spoolpilot.temps</code></td><td>Live nozzle and PEI bed temperatures (°C or °F) with color heat state.</td><td>Quick temperature check / arms PEI bed cooling assist.</td></tr>
      <tr><td><strong>Spool / AMS Slot</strong><br><code>com.spoolpilot.spool</code></td><td>Color swatch, material, and remaining grams of the selected AMS slot (A1–D4 or external).</td><td>Cycles view or opens quick weighing for that slot.</td></tr>
      <tr><td><strong>Chamber LED</strong><br><code>com.spoolpilot.led</code></td><td>Live chamber/toolhead light state (ON/OFF).</td><td>Toggles LED lighting (<code>ledctrl</code>) — <strong>works even in Cloud-Safe mode!</strong></td></tr>
      <tr><td><strong>Safe Pause / Resume</strong><br><code>com.spoolpilot.pause</code></td><td>Current print state (Printing / Paused).</td><td><strong>Double-tap Safe Pause</strong> (prevents accidental elbow bumps from pausing prints!).</td></tr>
      <tr><td><strong>AI Spaghetti Guard</strong><br><code>com.spoolpilot.aiguard</code></td><td>AI Guard armed state and latest inspection verdict.</td><td>Triggers an immediate on-demand camera frame AI inspection.</td></tr>
    </tbody>
  </table>
</section>

<!-- ==================== CHAPTER 15 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 15 • All 131 Settings, Backups &amp; Auto-Updater</div>
  <h2>Complete Reference of All 131 Settings (PC ↔ Android 100%), Backups &amp; Updater</h2>
  <p>The top of Settings (both PC and Android) surfaces your <strong>Everyday Essentials</strong> (Clean/Expert Mode, Theme, Language, Printer + MQTT Mode), while advanced options sit neatly in collapsible accordions. Typing any keyword (e.g., <code>m983</code>, <code>tuya</code>, <code>webdav</code>, <code>tare</code>) into the Settings search bar <strong>automatically expands matching accordions and highlights the target control</strong>!</p>

  <table class="small-table">
    <thead><tr><th style="width:22%">Category</th><th style="width:78%">All 131 User-Editable Settings Keys (100% Synced PC Windows ↔ Android)</th></tr></thead>
    <tbody>
      <tr><td><strong>Appearance, Language &amp; Mode (7)</strong></td><td><code>language</code> (EN/PL/DE/ES/FR/CS), <code>ui_experience_mode</code> (<code>clean</code>/<code>expert</code>), <code>ui_theme</code> (<code>dark</code>/<code>oled</code>/<code>light</code>), <code>ui_density</code> (<code>comfortable</code>/<code>compact</code>), <code>temp_unit</code> (<code>C</code>/<code>F</code>), <code>gamification_enabled</code>, <code>voice_tts_enabled</code>.</td></tr>
      <tr><td><strong>Precision Filament Accounting v2 (14)</strong></td><td><code>dynamic_gcode_overhead</code>, <code>m983_flow_cal_overhead_g</code>, <code>per_print_overhead_g</code>, <code>waste_multiplier_pct</code>, <code>auto_calibrate_waste_factor</code>, <code>per_material_calibration</code>, <code>use_density_correction</code>, <code>ams_change_waste_g</code>, <code>track_manual_load_purge</code>, <code>manual_load_purge_g</code>, <code>material_waste_factors_json</code>, <code>waste_calibration_samples</code>, <code>waste_last_calibrated_at</code>, <code>waste_last_drift_g</code>.</td></tr>
      <tr><td><strong>Spools, Drying &amp; Maintenance (13)</strong></td><td><code>low_spool_threshold_g</code>, <code>auto_archive_empty_g</code>, <code>default_spool_tare_g</code>, <code>default_filament_diameter_mm</code>, <code>extra_reusable_spools</code>, <code>reorder_lead_days</code>, <code>dry_days_pa_tpu</code>, <code>dry_days_petg_abs</code>, <code>dry_days_petg_tpu</code>, <code>dry_days_pla</code>, <code>prints_since_pei_wash</code>, <code>pei_wash_interval_prints</code>, <code>maintenance_warn_before_hours</code>.</td></tr>
      <tr><td><strong>Rates, Power &amp; Quoting (15)</strong></td><td><code>currency</code> (PLN/EUR/USD/GBP/CZK), <code>default_cost_per_kg</code>, <code>energy_cost_per_kwh</code>, <code>energy_night_tariff_enabled</code>, <code>energy_night_rate_kwh</code>, <code>energy_night_start</code>, <code>energy_night_end</code>, <code>printer_avg_watts</code>, <code>machine_depreciation_pln_h</code>, <code>labor_rate_pln_h</code>, <code>printer_purchase_price_pln</code>, <code>quote_default_margin_pct</code>, <code>quote_default_vat_pct</code>, <code>quote_default_waste_pct</code>, <code>quote_default_risk_pct</code>.</td></tr>
      <tr><td><strong>Printer Automation &amp; Cloud (11)</strong></td><td><code>active_fan_until_bed_cooled</code>, <code>bed_cooled_temp_c</code>, <code>auto_clear_finished_after_cooldown</code>, <code>blink_led_on_finish</code>, <code>auto_finish_photo</code>, <code>cloud_sync_enabled</code>, <code>cloud_sync_interval_sec</code>, <code>bambu_cloud_region</code>, <code>auto_create_rfid_spools</code>, <code>start_with_windows</code>, <code>close_to_tray</code>.</td></tr>
      <tr><td><strong>AI Spaghetti Guard &amp; Smart Plug (15)</strong></td><td><code>ai_guard_enabled</code>, <code>ai_guard_interval_sec</code>, <code>ai_guard_sensitivity</code>, <code>ai_guard_auto_pause</code>, <code>ai_guard_auto_light</code>, <code>gemini_api_key</code>, <code>smart_plug_enabled</code>, <code>smart_plug_type</code> (7 types), <code>smart_plug_ip</code>, <code>smart_plug_user</code>, <code>smart_plug_password</code>, <code>smart_plug_device_id</code>, <code>smart_plug_local_key</code>, <code>smart_plug_auto_off_night</code>, <code>smart_plug_off_nozzle_c</code>.</td></tr>
      <tr><td><strong>Notifications &amp; Quiet Hours (20)</strong></td><td><code>quiet_hours_enabled</code>, <code>quiet_hours_start</code>, <code>quiet_hours_end</code>, <code>notify_windows_toast</code>, <code>notify_browser</code>, <code>notify_sound</code>, <code>notify_print_finish</code>, <code>notify_print_failed</code>, <code>notify_stage_changes</code>, <code>notify_progress_milestones</code>, <code>notify_bed_cooled</code>, <code>notify_drying_reminder</code>, <code>notify_low_spool</code>, <code>notify_maintenance_due</code>, <code>notify_ams_humidity</code>, <code>ams_humidity_alert_pct</code>, <code>notify_printer_offline</code>, <code>notify_printer_online</code>, <code>ntfy_topic</code>, <code>discord_webhook_url</code>.</td></tr>
      <tr><td><strong>Slicers, Downloads &amp; 3D Search (16)</strong></td><td><code>preferred_slicer</code>, <code>export_all_slicers</code>, <code>watch_windows_downloads</code>, <code>auto_open_caught_in_studio</code>, <code>studio_inject_ams_spools</code>, <code>studio_auto_sync_spools</code>, <code>studio_sync_interval_min</code>, <code>studio_weight_in_preset_name</code>, <code>last_studio_sync_at</code>, <code>last_studio_filament_sync_at</code>, <code>last_studio_sync_count</code>, <code>last_studio_filament_sync_count</code>, <code>search_bilingual_enabled</code>, <code>search_default_sort</code> (<code>smart</code>/<code>popular</code>/<code>newest</code>), <code>rec_preferred_themes</code>, <code>thingiverse_api_token</code>.</td></tr>
      <tr><td><strong>Backups, CSV &amp; Updates (20)</strong></td><td><code>backup_auto_enabled</code>, <code>backup_interval_hours</code>, <code>backup_after_print</code>, <code>backup_keep_count</code>, <code>backup_include_thumbnails</code>, <code>backup_local_dir</code>, <code>backup_sync_documents_local</code>, <code>backup_sync_gdrive_local</code>, <code>backup_sync_onedrive_local</code>, <code>backup_sync_dropbox_local</code>, <code>backup_sync_mega_local</code>, <code>dropbox_access_token</code>, <code>webdav_url</code>, <code>webdav_user</code>, <code>webdav_password</code>, <code>last_backup_at</code>, <code>last_backup_path</code>, <code>csv_delimiter</code> (<code>;</code>/<code>,</code>), <code>auto_check_updates</code>, <code>update_channel</code> (<code>stable</code>/<code>alpha</code>).</td></tr>
    </tbody>
  </table>

  <h3>15.1 Verified .zip SHA-256 Backups &amp; Auto-Updater (Stable vs Alpha)</h3>
  <ul>
    <li><strong>SHA-256 Verified <code>.zip</code> Backups:</strong> created automatically after every print (<code>backup_after_print</code>), on a schedule, and on demand — mirrored in parallel to Documents, local Google Drive / OneDrive / Dropbox / MEGA folders, plus remote <strong>WebDAV</strong> (Nextcloud/Synology) or Dropbox API. CSV exports (history, spools, orders) support both comma <code>,</code> and semicolon <code>;</code> Excel delimiters.</li>
    <li><strong>1-Click Auto-Updater (PC &amp; Android):</strong> checks GitHub Releases on your chosen channel — <strong>Stable</strong> (recommended) or <strong>Alpha</strong> — verifies integrity, takes an automatic safety backup of your SQLite DB, and downloads the <code>.exe</code> or <code>.apk</code> in 1 click.</li>
  </ul>
</section>

<!-- ==================== CHAPTER 16 ==================== -->
<section class="chapter">
  <div class="ch-kicker">Chapter 16 • FAQ &amp; Troubleshooting</div>
  <h2>Frequently Asked Questions, Troubleshooting &amp; Keyboard Shortcuts</h2>

  <h3>16.1 Solving the Most Common Questions</h3>
  <table>
    <thead><tr><th style="width:30%">Issue / Question</th><th style="width:70%">Verified Solution in SpoolPilot v{VERSION}</th></tr></thead>
    <tbody>
      <tr><td><strong>Ending a genuine Bambu RFID spool on A1 mini + AMS Lite — how to continue with another color?</strong></td><td>Use <strong>🥇 Spool-Finisher <code>.gcode.3mf</code></strong> (PC or Android → <em>AMS Color Swap</em>). Click <strong>⚡ Auto-Import &amp; Analyze</strong> (pulls your latest sliced file from Printer FTPS / 3D Library / Downloads) and click <strong>✨ Build</strong>. Works 100% with RFID, AMS Lite, and Cloud-Safe — zero pauses and zero spool swapping!</td></tr>
      <tr><td><strong>Error <code>HMS 0500_0500_0001_0007</code> on the Bambu Lab screen</strong></td><td>Caused by active <em>Bambu Authorization Control</em> on recent firmware while cloud-connected. Click the MQTT mode pill in the LIVE header and pick <strong>🛡️ Cloud-Safe</strong> (or <strong>Auto</strong>). Popups vanish immediately while LED, telemetry, camera, FTPS, gram accounting, Spool-Finisher, and Dryer Feed all keep working 100%! Full MQTT writes require enabling <em>LAN Only + Developer Mode</em> on the printer.</td></tr>
      <tr><td><strong>Printer snaps or knocks over tree supports (especially A1 / A1 mini)</strong></td><td>Use any of SpoolPilot's <strong>119 non-vase nozzle profiles</strong> + any of the <strong>27 Spiral Lift Z-Hop filament profiles</strong> in G-code Studio (0% print slowdown!). For an existing MakerWorld <code>.3mf</code>, apply the 1-click preset <code>tree_support_antiknock</code>. See also <em>Guide #53</em> and <em>Print Doctor</em>.</td></tr>
      <tr><td><strong>Android cannot reach the PC server over Wi-Fi or LTE</strong></td><td>On home Wi-Fi, make sure port <code>8090</code> is allowed in Windows Firewall (added automatically by the installer) and re-scan <strong>📱 Pair Phone</strong> (your router may have assigned a new LAN IP). Away from home, install free <strong>Tailscale</strong> on PC and phone and enter <code>http://100.x.y.z:8090</code> in Android Settings — or use the built-in 4G/5G Bambu Cloud mode.</td></tr>
      <tr><td><strong>How do I get ±1 g kitchen-scale spool accuracy?</strong></td><td>When opening a brand-new full spool (1000 g), weigh it once on a kitchen scale, open the Weigh modal, and click <strong>⚖️ Weighing a NEW full spool? → Save Exact Tare</strong> (e.g., 1258 g → 258 g tare). Keep <em>Precision Accounting v2</em> enabled (dynamic G-code overhead, density correction, <code>stg_cur==24</code>, per-material EMA). Always finish empty spools with <strong>🏁 Physically Empty (0 g)</strong> rather than plain "Archive".</td></tr>
      <tr><td><strong>Can I calibrate waste factors from previously finished spools in my Archive?</strong></td><td>Yes — go to <em>Settings → Alerts, Rates &amp; Calibration → 🔬 Preview Calibration from Archived Spools</em>. SpoolPilot shows a read-only preview strictly for eligible spools (≥500 g consumed &amp; realistic 1–80 g residual, rejecting &gt;12% outliers) and applies it strictly to future prints only after you confirm.</td></tr>
    </tbody>
  </table>

  <div class="callout green" style="margin-top:8px">
    <div class="callout-title">⚡ Quick Shortcuts &amp; Power-User Clicks</div>
    <p style="margin:0">
      <code>Ctrl + K</code> — Global Omnibox Search (all features, spools, prints, 3D models) &nbsp;•&nbsp;
      <code>Click spool grams</code> — Quick Weigh / 1000 g Tare Calibration &nbsp;•&nbsp;
      <code>Header MQTT Pill</code> — Instant Cloud-Safe / Full LAN switch &amp; mode table &nbsp;•&nbsp;
      <code>✨ Mode: Clean / Expert</code> — 1-click toggle between everyday &amp; full UI &nbsp;•&nbsp;
      <code>📘 PDF Manual</code> — Always built in offline (EN: <code>/docs/manual_en.pdf</code>, PL: <code>/docs/manual_pl.pdf</code>).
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
        'color:#64748b;padding:0 13mm;display:flex;justify-content:space-between;'
        'border-bottom:0.5px solid #e2e8f0;padding-bottom:3px;">'
        f'<span>SpoolPilot v{VERSION} — Complete User Manual (PC Windows, Android, Stream Deck)</span>'
        '<span>Full Documentation (EN)</span>'
        '</div>'
    )
    footer_tpl = (
        '<div style="width:100%;font-family:Segoe UI,DejaVu Sans,Arial,sans-serif;font-size:7.5pt;'
        'color:#64748b;padding:0 13mm;display:flex;justify-content:space-between;'
        'border-top:0.5px solid #e2e8f0;padding-top:3px;">'
        '<span>github.com/jakubwichnera87-byte/SpoolPilot</span>'
        '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span>'
        '</div>'
    )
    return _render_html_to_pdf(html, OUT_PDF_EN, header_tpl, footer_tpl)


if __name__ == "__main__":
    generate_pdf_en()
