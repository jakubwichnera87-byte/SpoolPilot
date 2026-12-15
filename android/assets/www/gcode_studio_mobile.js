/**
 * SpoolPilot Android G-code & Profile Studio (Online PC + 100% Offline Standalone)
 * Polished Dark-Mode Touch UI + Smooth Search + Authentic 3-Voice M1006 Synth & Generator
 */
(function () {
  "use strict";

  const ms = {
    subView: "wizard", // wizard | melodies | tools (v9.5.0: Presets removed)
    online: false,
    pcBase: "",
    catalog: null,
    cat: "Wszystkie",
    search: "",
    selected: new Set(),
    presetParams: {},
    presetLimit: 15,
    expandedId: null,
    nozzle: "0.4",
    height: "Wszystkie",
    profSearch: "",
    expandedCompareId: null,
    showAllFilCompare: false,
    melodyKey: "mario",
    melodyVol: 100,
    lastApply: null,
    wizCfg: null,
    wizPreview: null,
    wizSeq: 0,
    wizCodeTab: "machine_start_gcode",
    wizEditingPath: null,
    wizEditingName: "",
    wizManualEdit: false,
    wizOverrides: {},
    wizApplyRes: null,
    wizApplyBusy: false,
    mgrData: null,
    mgrTab: "machine",
    mgrSearch: "",
    mgrHideBambuSpool: true,
    mgrEditing: null,
    mgrEditTab: "params", // params | json
    mgrPreviewProfiles: null,
    ttStart: "230",
    ttEnd: "195",
    ttStep: "5",
    ttHeight: "5.0",
    tempTowerRes: null,
  };

  const LS_WIZ_DRAFT = "sp_mob_gs_wiz_draft_v1";
  const LS_MGR_CACHE = "sp_mob_gs_mgr_cache_v1";
  const LS_COMBOS = "sp_mob_gs_combos_v1";
  const LS_CUSTOM_TPLS = "sp_mob_gs_custom_tpls_v1";
  const DEFAULT_BASE_PRINTERS = [
    "Bambu Lab A1 mini 0.4 nozzle",
    "Bambu Lab A1 mini 0.2 nozzle",
    "Bambu Lab A1 mini 0.6 nozzle",
    "Bambu Lab A1 mini 0.8 nozzle",
    "Bambu Lab A1 0.4 nozzle",
    "Bambu Lab A1 0.2 nozzle",
    "Bambu Lab A1 0.6 nozzle",
    "Bambu Lab A1 0.8 nozzle",
    "Bambu Lab P1P 0.4 nozzle",
    "Bambu Lab P1P 0.2 nozzle",
    "Bambu Lab P1P 0.6 nozzle",
    "Bambu Lab P1P 0.8 nozzle",
    "Bambu Lab P1S 0.4 nozzle",
    "Bambu Lab P1S 0.2 nozzle",
    "Bambu Lab P1S 0.6 nozzle",
    "Bambu Lab P1S 0.8 nozzle",
    "Bambu Lab X1 0.4 nozzle",
    "Bambu Lab X1 Carbon 0.4 nozzle",
    "Bambu Lab X1 Carbon 0.2 nozzle",
    "Bambu Lab X1 Carbon 0.6 nozzle",
    "Bambu Lab X1 Carbon 0.8 nozzle",
    "Bambu Lab X1E 0.4 nozzle",
    "Bambu Lab H2D 0.4 nozzle",
    "Bambu Lab H2D 0.2 nozzle",
    "Bambu Lab H2D 0.6 nozzle",
    "Bambu Lab H2D 0.8 nozzle",
    "Bambu Lab H2D Laser 0.4 nozzle",
  ];

  function ensureMobileGsStyles() {
    if (document.getElementById("mob-gs-styles")) return;
    const st = document.createElement("style");
    st.id = "mob-gs-styles";
    st.textContent = `
      .mob-gs-chips {
        display: flex;
        gap: 7px;
        overflow-x: auto;
        padding-bottom: 4px;
        scrollbar-width: none;
        -webkit-overflow-scrolling: touch;
      }
      .mob-gs-chips::-webkit-scrollbar { display: none; }
      .mob-gs-chip {
        appearance: none;
        -webkit-appearance: none;
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 7px 12px;
        border-radius: 999px;
        border: 1px solid #263345;
        background: #161f2c;
        color: #9fb0c5;
        font-size: 0.77rem;
        font-weight: 600;
        white-space: nowrap;
        flex-shrink: 0;
        cursor: pointer;
      }
      .mob-gs-chip.act {
        background: rgba(0, 174, 66, 0.18);
        border-color: #00ae42;
        color: #ffffff;
      }
      html[data-theme="light"] .mob-gs-chip {
        background: #f1f5f9;
        border-color: #cbd5e1;
        color: #334155;
      }
      html[data-theme="light"] .mob-gs-chip.act {
        background: #15803d;
        border-color: #15803d;
        color: #ffffff;
      }
      html[data-theme="light"] .mob-gs-offline-note {
        background: rgba(245, 158, 11, 0.14);
        border-color: rgba(180, 83, 9, 0.45);
        color: #92400e;
      }
      html[data-theme="light"] .mob-gs-field-lbl {
        color: #475569;
      }
      html[data-theme="light"] .mob-gs-chk {
        background: #f8fafc;
        border-color: #cbd5e1;
      }
      .mob-gs-offline-note {
        padding: 8px 10px;
        border-radius: 9px;
        background: rgba(245, 158, 11, 0.1);
        border: 1px solid rgba(245, 158, 11, 0.35);
        color: #fcd34d;
        font-size: 0.74rem;
        line-height: 1.4;
        margin-bottom: 10px;
      }
      .mob-gs-field-lbl {
        display: block;
        font-size: 0.72rem;
        color: #9fb0c5;
        margin-bottom: 3px;
      }
      .mob-gs-chk-list {
        display: flex;
        flex-direction: column;
        gap: 6px;
        margin-bottom: 10px;
      }
      .mob-gs-chk {
        display: flex;
        align-items: flex-start;
        gap: 9px;
        padding: 8px 10px;
        border-radius: 9px;
        background: rgba(255, 255, 255, 0.03);
        border: 1px solid rgba(255, 255, 255, 0.07);
        cursor: pointer;
      }
      .mob-gs-chk input[type="checkbox"] {
        margin-top: 2px;
        flex-shrink: 0;
        transform: scale(1.08);
      }
      .mob-gs-chk-body {
        min-width: 0;
        flex: 1;
      }
      .mob-gs-chk-title {
        display: block;
        font-size: 0.79rem;
        font-weight: 600;
        color: #eef4fb;
        line-height: 1.25;
      }
      .mob-gs-chk-desc {
        display: block;
        font-size: 0.7rem;
        color: #8ea1b8;
        line-height: 1.35;
        margin-top: 2px;
      }
      #p-gcode .badge {
        white-space: nowrap;
        flex-shrink: 0;
      }
      #p-gcode .btn {
        white-space: nowrap;
      }
    `;
    document.head.appendChild(st);
  }

  function isPl() {
    try {
      if (typeof isMobPl === "function") return Boolean(isMobPl());
      if (typeof currentLang !== "undefined") return currentLang === "pl";
      const sel = document.getElementById("mob-lang");
      if (sel && sel.value) return sel.value === "pl";
    } catch (_) {}
    return false;
  }
  function tr(pl, en) { return isPl() ? pl : en; }
  function pickText(obj, field) {
    if (!obj) return "";
    if (!isPl() && obj[field + "_en"]) return String(obj[field + "_en"]);
    return String(obj[field] != null ? obj[field] : "");
  }
  const EN_LABELS = {
    "Wszystkie": "All",
    "Start & Przygotowanie": "Start & Preparation",
    "Wyłączanie funkcji": "Disable Features",
    "Szybkość & Sport": "Speed & Sport",
    "Jakość & Cisza": "Quality & Silence",
    "Filamenty (Tuned)": "Filaments (Tuned)",
    "Koniec & Automatyzacja": "End & Automation",
    "Inne": "Other",
    "Textured PEI Plate (Teksturowana)": "Textured PEI Plate",
    "Smooth PEI / High Temp Plate (Gładka)": "Smooth PEI / High Temp Plate",
    "Zamiennik PEO / PEY / Holo (Bez QR)": "3rd-Party PEO / PEY / Holo (No QR)",
    "100 mm (fabryczny)": "100 mm (factory)",
    "50 mm (połowa)": "50 mm (half)",
    "25 mm (Poop Saver)": "25 mm (Poop Saver)",
    "10 mm (minimum)": "10 mm (minimum)",
    "Cisza (Mute)": "Silence (Mute)",
    "Fabryczna Bambu": "Factory Bambu",
    "Krótkie 'Pip' (0.3s)": "Short 'Beep' (0.3s)",
    "🔉 Krótkie 'Pip' (0.3s)": "🔉 Short 'Beep' (0.3s)",
    "Potrójne 'Pip-Pip-Pip'": "Triple 'Beep-Beep-Beep'",
    "🔔 Potrójne 'Pip-Pip-Pip'": "🔔 Triple 'Beep-Beep-Beep'",
    "Cichy 'Zen Gong' (spokojny)": "Quiet 'Zen Gong' (calm)",
    "🧘 Cichy 'Zen Gong' (spokojny)": "🧘 Quiet 'Zen Gong' (calm)",
    "Fanfara Zwycięstwa (FF Victory)": "Victory Fanfare (FF Victory)",
    "🏆 Fanfara Zwycięstwa (FF Victory)": "🏆 Victory Fanfare (FF Victory)",
    "Nokia Ringtone (Klasyk)": "Nokia Ringtone (Classic)",
    "📱 Nokia Ringtone (Klasyk)": "📱 Nokia Ringtone (Classic)",
    "☕ Codzienny Express (AMS)": "☕ Daily Express (AMS)",
    "🛡️ Fabryczny (Baza)": "🛡️ Factory (Base)",
    "🌙 Nocny Cichy": "🌙 Night Silent",
    "🔁 Seryjny (Ten sam kolor)": "🔁 Batch (Same Color)",
    "❄️ PETG Safe (Czekaj 39°C)": "❄️ PETG Safe (Wait 39°C)",
    "🫧 TPU / Szpula Zewnętrzna": "🫧 TPU / External Spool",
    "🧪 Nowa Płyta / Pełna Kalibracja": "🧪 New Plate / Full Calibration",
  };
  function trLabel(raw) {
    const s = String(raw == null ? "" : raw);
    if (isPl()) return s;
    return EN_LABELS[s] || s;
  }
  function wizOptLabel(field, val) {
    const v = String(val == null ? "" : val);
    const map = {
      flush_amount: {
        "100 mm (fabryczny)": tr("100 mm — Fabryczne (pewne czyszczenie koloru)", "100 mm — Factory (thorough color purge)"),
        "50 mm (połowa)": tr("50 mm — Połowa (mniej odpadu na starcie)", "50 mm — Half purge (less start waste)"),
        "25 mm (Poop Saver)": tr("25 mm — Poop Saver (oszczędny start)", "25 mm — Poop Saver (economical start)"),
        "10 mm (minimum)": tr("10 mm — Minimum (tylko ten sam kolor)", "10 mm — Minimum (same filament color only)"),
      },
      prime_line: {
        factory: tr("Fabryczna długa linia (cały przód stołu)", "Factory long prime line (full front edge)"),
        short: tr("Krótka linia 35 mm (mniej odpadu)", "Short 35 mm prime line (less waste)"),
        none: tr("Brak linii prime (zalecany skirt w slicerze)", "No prime line (enable skirt in slicer)"),
      },
      abl_mode: {
        checkbox: tr("Wg okna druku (domyślne z Bambu Studio)", "Follow Print Dialog (Bambu Studio default)"),
        skip: tr("Pomiń poziomowanie (~2 min szybciej)", "Skip Bed Leveling (saves ~2 min)"),
        force: tr("Wymuś pełne poziomowanie na każdym druku", "Force Full Bed Leveling every print"),
      },
      flow_cal_mode: {
        checkbox: tr("Wg okna druku (domyślne z Bambu Studio)", "Follow Print Dialog (Bambu Studio default)"),
        skip: tr("Pomiń kalibrację przepływu (~1 min szybciej)", "Skip Flow Calibration (saves ~1 min)"),
        force: tr("Wymuś kalibrację przepływu przed drukiem", "Force Flow Calibration before print"),
      },
      pei_z_offset: {
        "-0.04": tr("-0.04 mm (mocniejszy docisk — extra przyczepność)", "-0.04 mm (stronger squish — extra grip)"),
        "-0.02": tr("-0.02 mm (fabryczny docisk Textured PEI)", "-0.02 mm (factory Textured PEI squish)"),
        "0.00": tr("0.00 mm (neutralny — Smooth PEI / PETG)", "0.00 mm (neutral — Smooth plate / PETG)"),
        "+0.02": tr("+0.02 mm (lżejszy docisk — mniej stopy słonia)", "+0.02 mm (lighter squish — less elephant foot)"),
        "+0.04": tr("+0.04 mm (najlżejszy docisk — PETG / TPU)", "+0.04 mm (lightest squish — PETG / TPU)"),
      },
      layer2_speed: {
        "100%": tr("100% — Normalna (fabryczna prędkość)", "100% — Standard (factory speed)"),
        "50%": tr("50% — Cicha / Silent (najciszej i najładniej)", "50% — Silent (quietest & cleanest walls)"),
        "124%": tr("124% — Sport (szybszy druk od 2. warstwy)", "124% — Sport (faster from layer 2)"),
        "166%": tr("166% — Ludicrous (maks. tempo — uwaga)", "166% — Ludicrous (max speed — caution)"),
      },
      end_bed_mode: {
        off: tr("Wyłącz grzanie stołu po druku (zalecane)", "Turn bed heater OFF after print (recommended)"),
        warm_55: tr("Utrzymuj 55°C (PLA — gotowy na kolejny druk)", "Hold 55°C (PLA — ready for next print)"),
        warm_70: tr("Utrzymuj 70°C (PETG — bez stygnięcia stołu)", "Hold 70°C (PETG — stays preheated)"),
      },
      wait_bed_cool_temp: {
        "90s": tr("💨 90 s — Szybkie chłodzenie modelu (1.5 min, utwardzenie)", "💨 90s — Quick Part Cooldown (1.5 min, fast part set)"),
        "45": tr("❄️ ~45°C — Lekkie chłodzenie stołu (2 min 45 s / 165 s)", "❄️ ~45°C — Light Bed Cooldown (2m 45s / 165s)"),
        "42": tr("❄️ ~42°C — Średnie chłodzenie stołu (3 min 40 s / 220 s)", "❄️ ~42°C — Medium Bed Cooldown (3m 40s / 220s)"),
        "39": tr("❄️ ~39°C — Optymalne PLA / PETG (5 min / 300 s)", "❄️ ~39°C — Optimal PLA / PETG (5 min / 300s)"),
        "35": tr("❄️ ~35°C — Zimny stół, łatwe odklejanie (7 min / 420 s)", "❄️ ~35°C — Cool Bed, easiest release (7 min / 420s)"),
      },
      z_hop_height: {
        factory: tr("🛡️ Fabryczny Bambu (dziedzicz 0.4 mm)", "🛡️ Bambu Factory (inherit 0.4 mm)"),
        "0": tr("⬇️ 0 mm — Wyłączony (płaskie PLA)", "⬇️ 0 mm — Disabled (flat PLA)"),
        "0.2": tr("🔬 0.2 mm — Niski (dysza 0.2 mm / miniatury)", "🔬 0.2 mm — Low (0.2 mm nozzle / minis)"),
        "0.4": tr("🌀 0.4 mm — Standard (PLA / PETG)", "🌀 0.4 mm — Standard (PLA / PETG)"),
        "0.6": tr("🌊 0.6 mm — Bezpieczny (nawisy / infill)", "🌊 0.6 mm — Safe (overhangs / infill)"),
        "0.8": tr("🏗️ 0.8 mm — Wysoki (wieże / podpory)", "🏗️ 0.8 mm — High (tall towers / supports)"),
        "1": tr("🏔️ 1.0 mm — Bardzo wysoki (dysze 0.6–0.8)", "🏔️ 1.0 mm — Extra High (0.6–0.8 nozzle)"),
        "1.2": tr("🚀 1.2 mm — Max prześwit (ekstremalne nawisy)", "🚀 1.2 mm — Max Clearance (extreme)"),
      },
      z_hop_type: {
        factory: tr("🛡️ Fabryczny Bambu (dziedzicz)", "🛡️ Bambu Factory (inherit)"),
        "Auto Lift": tr("🤖 Auto Lift — Automatyczny", "🤖 Auto Lift — Automatic"),
        "Spiral Lift": tr("🌀 Spiral Lift — Spiralny (anty-nitka)", "🌀 Spiral Lift — Spiral (anti-string)"),
        "Slope Lift": tr("📐 Slope Lift — Skośny (gładkie szwy)", "📐 Slope Lift — Sloped (smooth seams)"),
        "Normal Lift": tr("⬆️ Normal Lift — Pionowy (podpory)", "⬆️ Normal Lift — Vertical (supports)"),
      },
      z_hop_above: {
        "0": tr("0 mm — Od 1. warstwy (zawsze)", "0 mm — From layer 1 (always)"),
        "0.16": tr("0.16 mm — Pomiń 1. warstwę (0.2 mm)", "0.16 mm — Skip layer 1 (0.2 mm)"),
        "0.2": tr("0.2 mm — Pomiń 1. warstwę (zalecane)", "0.2 mm — Skip layer 1 (recommended)"),
        "0.4": tr("0.4 mm — Od 3. warstwy", "0.4 mm — From layer 3"),
        "0.6": tr("0.6 mm — Powyżej 0.6 mm", "0.6 mm — Above 0.6 mm"),
        "1": tr("1.0 mm — Powyżej 1.0 mm", "1.0 mm — Above 1.0 mm"),
      },
    };
    return (map[field] && map[field][v]) || trLabel(v);
  }
  function trProfileMeta(raw) {
    let s = String(raw == null ? "" : raw);
    if (isPl() || !s) return s;
    const pairs = [
      ["Zsynchronizowany", "Synced"],
      ["Nowy (create)", "New (create)"],
      ["Zmiana (update)", "Modified (update)"],
      ["Do usunięcia (delete)", "Pending delete"],
      ["Lokalny", "Local"],
      ["Bezpieczny", "Safe"],
      ["Ostrożnie", "Caution"],
      ["Ryzyko", "Risk"],
      ["Bez AMS", "No AMS"],
      ["Chłodzenie OK", "Cooldown OK"],
      ["Anty-nitka", "Anti-Ooze"],
      ["ściany", "walls"],
      ["ścian", "walls"],
      ["warstwy", "layers"],
    ];
    pairs.forEach(([plTok, enTok]) => { s = s.split(plTok).join(enTok); });
    return s;
  }
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function mobToast(msg, isErr) {
    if (typeof showMobToast === "function") showMobToast(msg, isErr ? "err" : "ok");
    else if (typeof showToast === "function") showToast(msg, isErr ? "err" : "ok");
    else if (typeof toast === "function") toast(msg, isErr ? "error" : "");
  }

  function resolvePcBase() {
    try {
      if (typeof getPreferredConnMode === "function" && getPreferredConnMode() === "standalone") return "";
      if (typeof getReachablePcBase === "function") {
        const reach = String(getReachablePcBase() || "").replace(/\/+$/, "");
        if (reach) return reach;
      }
      if (typeof store !== "undefined" && store) {
        const cleanUrl = (u) => {
          const s = String(u || "").trim().replace(/\/+$/, "");
          return /^https?:\/\//i.test(s) ? s : "";
        };
        const lan = cleanUrl(store.lan_base_url);
        const rem = cleanUrl(store.remote_base_url);
        if (lan) return lan;
        if (rem) return rem;
      }
    } catch (_) {}
    return "";
  }

  function localizeMobDefaultProfileName(name) {
    const s = String(name || "");
    if (isPl() || !s) return s;
    return s
      .replace(/ - Moj Start$/i, " - My Start")
      .replace(/ - Codzienny Express$/i, " - Daily Express")
      .replace(/ - Wlasny$/i, " - Custom")
      .replace(/ - Fabryczny$/i, " - Factory")
      .replace(/ - Nocny Cichy$/i, " - Night Silent")
      .replace(/ - Seryjny$/i, " - Batch")
      .replace(/ - PETG Chlodzenie 39C$/i, " - PETG Cooldown 39C");
  }

  function mobGsTranslateNotice(rawTxt) {
    const s = String(rawTxt || "");
    if (isPl() || !s) return s;
    const reps = [
      [/\(Teksturowana\)/gi, ""],
      [/\(Gładka\)/gi, ""],
      [/Zamiennik PEO \/ PEY \/ Holo \(Bez QR\)/gi, "3rd-Party PEO / PEY / Holo (No QR)"],
      [/Niezbalansowane/gi, "Unbalanced"],
      [/w Start/gi, "in Start"],
      [/w Timelapse/gi, "in Timelapse"],
      [/Brak G29\.2 S1 \(siatka stołu\)!/gi, "Missing G29.2 S1 (bed mesh)!"],
      [/Brak jawnego czekania na grzanie dyszy M109 \(≥175°C\) w Start G-code!/gi, "Missing explicit M109 nozzle heat wait (≥175°C) in Start G-code!"],
      [/Wykryto M190 R \(wywołuje błąd HMS limitu stołu na A1 mini!\)/gi, "Detected M190 R (triggers bed-limit HMS error on A1 mini!)"],
    ];
    let out = s;
    for (const [rx, en] of reps) out = out.replace(rx, en);
    return out.replace(/\s{2,}/g, " ").trim();
  }

  function loadMobWizDraft(defaultCfg) {
    try {
      const raw = localStorage.getItem(LS_WIZ_DRAFT);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object" && parsed.cfg && typeof parsed.cfg === "object") {
          if (parsed.overrides && typeof parsed.overrides === "object" && !Array.isArray(parsed.overrides)) {
            ms.wizOverrides = Object.assign({}, parsed.overrides);
          }
          if (typeof parsed.manualEdit === "boolean") {
            ms.wizManualEdit = parsed.manualEdit;
          }
          return Object.assign({}, defaultCfg || {}, parsed.cfg);
        }
      }
    } catch (_) {}
    return Object.assign({}, defaultCfg || {});
  }

  function saveMobWizDraft() {
    try {
      if (!ms.wizCfg) return;
      localStorage.setItem(LS_WIZ_DRAFT, JSON.stringify({
        cfg: ms.wizCfg,
        overrides: ms.wizOverrides || {},
        manualEdit: !!ms.wizManualEdit,
        saved_at: Date.now(),
      }));
    } catch (_) {}
  }

  function loadMobMgrCache() {
    try {
      const raw = localStorage.getItem(LS_MGR_CACHE);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && parsed.profiles && typeof parsed.profiles === "object") {
          return parsed;
        }
      }
    } catch (_) {}
    return null;
  }

  function saveMobMgrCache(data) {
    try {
      if (!data || !data.profiles) return;
      const trimList = (arr) => (arr || []).slice(0, 60).map((p) => ({
        name: p.name,
        path: p.path,
        kind: p.kind,
        inherits: p.inherits || "",
        summary: p.summary || "",
        sync_status: p.sync_status || "",
        is_bambuspool: !!p.is_bambuspool,
        data: p.data || {},
      }));
      localStorage.setItem(LS_MGR_CACHE, JSON.stringify({
        cloud_sync_enabled: data.cloud_sync_enabled,
        cached_at: Date.now(),
        profiles: {
          machine: trimList(data.profiles.machine),
          filament: trimList(data.profiles.filament),
          process: trimList(data.profiles.process),
        },
      }));
    } catch (_) {}
  }

  function ensureOfflinePreviewProfiles() {
    if (!ms.mgrPreviewProfiles) {
      ms.mgrPreviewProfiles = {
        machine: [
          {
            name: "A1 Mini 0.4 — Silent Daily Driver",
            path: "offline-preview://machine/a1m-silent.json",
            kind: "machine",
            inherits: "Bambu Lab A1 mini 0.4 nozzle",
            is_preview: true,
            data: {
              type: "machine",
              name: "A1 Mini 0.4 — Silent Daily Driver",
              inherits: "Bambu Lab A1 mini 0.4 nozzle",
              default_bed_type: "Textured PEI Plate",
            },
            wizard_cfg: {
              base_printer: "Bambu Lab A1 mini 0.4 nozzle",
              profile_name: "A1 Mini 0.4 — Silent Daily Driver",
              build_plate: "Textured PEI Plate (Teksturowana)",
              ams_load: true,
              flush_amount: "25 mm (Poop Saver)",
              start_sound: false,
              start_melody: "Cisza (Mute)",
              start_melody_volume: 60,
              parallel_preheat: true,
              vibration_sweep: false,
              nozzle_wipe: false,
              abl_mode: "checkbox",
              flow_cal_mode: "skip",
              prime_line: "short",
              pei_z_offset: "-0.02",
              anti_ooze_tip: true,
              present_print: true,
              wait_bed_cool: false,
              wait_bed_cool_temp: "39",
              wait_bed_cool_sec: 0,
              auto_eject: false,
              end_bed_mode: "off",
              layer2_speed: "100%",
              end_melody: "🧘 Cichy 'Zen Gong' (spokojny)",
              end_melody_volume: 70,
            },
          },
          {
            name: "A1 0.4 — Fast Express (AMS)",
            path: "offline-preview://machine/a1-express.json",
            kind: "machine",
            inherits: "Bambu Lab A1 0.4 nozzle",
            is_preview: true,
            data: {
              type: "machine",
              name: "A1 0.4 — Fast Express (AMS)",
              inherits: "Bambu Lab A1 0.4 nozzle",
              default_bed_type: "Textured PEI Plate",
            },
            wizard_cfg: {
              base_printer: "Bambu Lab A1 0.4 nozzle",
              profile_name: "A1 0.4 — Fast Express (AMS)",
              build_plate: "Textured PEI Plate (Teksturowana)",
              ams_load: true,
              flush_amount: "10 mm (minimum)",
              start_sound: false,
              start_melody: "Cisza (Mute)",
              start_melody_volume: 80,
              parallel_preheat: true,
              vibration_sweep: false,
              nozzle_wipe: false,
              abl_mode: "skip",
              flow_cal_mode: "skip",
              prime_line: "short",
              pei_z_offset: "-0.02",
              anti_ooze_tip: true,
              present_print: true,
              wait_bed_cool: false,
              wait_bed_cool_temp: "39",
              wait_bed_cool_sec: 0,
              auto_eject: false,
              end_bed_mode: "off",
              layer2_speed: "100%",
              end_melody: "🔉 Krótkie 'Pip' (0.3s)",
              end_melody_volume: 80,
            },
          },
        ],
        filament: [
          {
            name: "Sunlu PLA+ — Tuned",
            path: "offline-preview://filament/sunlu-pla-plus.json",
            kind: "filament",
            inherits: "Generic PLA",
            is_preview: true,
            data: {
              type: "filament",
              name: "Sunlu PLA+ — Tuned",
              inherits: "Generic PLA",
              nozzle_temperature: ["215"],
              nozzle_temperature_initial_layer: ["220"],
              textured_plate_temp: ["60"],
              textured_plate_temp_initial_layer: ["60"],
              filament_flow_ratio: ["0.98"],
              filament_max_volumetric_speed: ["21"],
              pressure_advance: ["0.028"],
              filament_cost: ["62"],
            },
          },
          {
            name: "Bambu PETG HF — Dry",
            path: "offline-preview://filament/petg-hf.json",
            kind: "filament",
            inherits: "Bambu PETG HF @BBL A1M",
            is_preview: true,
            data: {
              type: "filament",
              name: "Bambu PETG HF — Dry",
              inherits: "Bambu PETG HF @BBL A1M",
              nozzle_temperature: ["245"],
              nozzle_temperature_initial_layer: ["245"],
              textured_plate_temp: ["75"],
              textured_plate_temp_initial_layer: ["75"],
              filament_flow_ratio: ["0.96"],
              filament_max_volumetric_speed: ["18"],
              pressure_advance: ["0.036"],
              filament_cost: ["99"],
            },
          },
        ],
        process: [
          {
            name: "0.20mm Quiet Detail @A1M",
            path: "offline-preview://process/020-silent.json",
            kind: "process",
            inherits: "0.20mm Standard @BBL A1M",
            is_preview: true,
            data: {
              type: "process",
              name: "0.20mm Quiet Detail @A1M",
              inherits: "0.20mm Standard @BBL A1M",
              layer_height: "0.20",
              wall_loops: "3",
              sparse_infill_density: "15%",
              outer_wall_speed: "140",
              sparse_infill_speed: "250",
              default_acceleration: "5000",
            },
          },
        ],
      };
    }
    const previewBadge = tr("🧪 Podgląd offline", "🧪 Offline Preview");
    const decorate = (arr, kind) => arr.map((p) => {
      const d = p.data || {};
      let sum = "";
      if (kind === "machine") sum = `${d.default_bed_type || "Textured PEI"} • AMS • Anti-Ooze`;
      else if (kind === "filament") sum = `${mobFirstVal(d, "nozzle_temperature") || "220"}°C / ${mobFirstVal(d, "textured_plate_temp") || "60"}°C • Flow ${mobFirstVal(d, "filament_flow_ratio") || "0.98"} • ${mobFirstVal(d, "filament_max_volumetric_speed") || "21"} mm³/s`;
      else sum = `${d.layer_height || "0.20"} mm • ${d.wall_loops || "3"} ${tr("ściany", "walls")} • ${d.sparse_infill_density || "15%"} • ${d.outer_wall_speed || "140"} mm/s`;
      return Object.assign({}, p, { summary: sum, sync_status: previewBadge });
    });
    return {
      isPreview: true,
      cloud_sync_enabled: null,
      profiles: {
        machine: decorate(ms.mgrPreviewProfiles.machine, "machine"),
        filament: decorate(ms.mgrPreviewProfiles.filament, "filament"),
        process: decorate(ms.mgrPreviewProfiles.process, "process"),
      },
    };
  }

  function getEffectiveMgrData() {
    if (ms.online && ms.mgrData && ms.mgrData.profiles) return ms.mgrData;
    const cached = ms.mgrData && ms.mgrData.profiles ? ms.mgrData : loadMobMgrCache();
    if (cached && cached.profiles) {
      const total = (cached.profiles.machine || []).length + (cached.profiles.filament || []).length + (cached.profiles.process || []).length;
      if (total > 0) return Object.assign({ isCached: true }, cached);
    }
    return ensureOfflinePreviewProfiles();
  }

  // --- Authentic 3-Voice Bambu M1006 G-code builder (100% parity with melodies.py) ---
  function buildM1006Offline(notes, volumePct) {
    const rawVp = (volumePct != null && volumePct !== "" && Number.isFinite(Number(volumePct))) ? Number(volumePct) : 100;
    const vp = Math.max(0, Math.min(100, Math.round(rawVp)));
    const lines = ["M17", "M400 S1", "M1006 S1"];
    (notes || []).forEach((n) => {
      const note = Number(n[0] || 0);
      const dur = Number(n[1] || 10);
      const vol = Number(n[2] != null ? n[2] : 100);
      const v = note > 0 ? (vp === 0 ? 0 : Math.max(1, Math.min(100, Math.round((vol * vp) / 100)))) : 100;
      lines.push(`M1006 A${note} B${dur} L${v} C${note} D${dur} M${v} E${note} F${dur} N${v}`);
    });
    lines.push("M1006 W");
    return lines.join("\n") + "\n";
  }

  // --- Web Audio API M1006 Player (works 100% offline in Android WebView) ---
  let _ctx = null;
  let _oscs = [];
  function stopMobAudio() {
    _oscs.forEach((o) => { try { o.stop(); } catch (_) {} });
    _oscs = [];
  }
  function playMobNotes(notes, volumePct) {
    stopMobAudio();
    if (!Array.isArray(notes) || !notes.length) return;
    const rawVp = (volumePct != null && volumePct !== "" && Number.isFinite(Number(volumePct))) ? Number(volumePct) : 100;
    if (rawVp <= 0) return;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return mobToast(tr("Brak obsługi Web Audio API.", "Web Audio API unavailable."), true);
    if (!_ctx) _ctx = new AC();
    if (_ctx.state === "suspended") _ctx.resume();
    const volScale = Math.max(0.05, Math.min(1, rawVp / 100));
    let t = _ctx.currentTime + 0.03;
    notes.forEach((tuple) => {
      const note = Number(tuple[0] || 0);
      const dur = Number(tuple[1] || 10);
      const nv = Number(tuple[2] != null ? tuple[2] : 100);
      const durSec = Math.max(0.02, (dur * 10) / 1000);
      if (note > 0 && nv > 0) {
        const freq = 440 * Math.pow(2, (note + 24 - 69) / 12);
        const osc = _ctx.createOscillator();
        const gain = _ctx.createGain();
        osc.type = "triangle";
        osc.frequency.setValueAtTime(freq, t);
        const peak = 0.24 * volScale * (nv / 100);
        gain.gain.setValueAtTime(0.0001, t);
        gain.gain.linearRampToValueAtTime(peak, t + 0.01);
        gain.gain.setValueAtTime(peak, Math.max(t + 0.012, t + durSec - 0.02));
        gain.gain.linearRampToValueAtTime(0.0001, t + durSec);
        osc.connect(gain);
        gain.connect(_ctx.destination);
        osc.start(t);
        osc.stop(t + durSec + 0.01);
        _oscs.push(osc);
      }
      t += durSec;
    });
  }

  window.mobGsPlayMelody = function (key, vol) {
    const m = (ms.catalog?.melodies || []).find((x) => x.key === key || x.label === key);
    if (m) playMobNotes(m.notes, vol != null ? vol : ms.melodyVol);
  };
  window.mobGsStopMelody = stopMobAudio;

  async function apiPc(path, opts) {
    const o = opts || {};
    const method = String(o.method || "GET").toUpperCase();
    const isFormData = typeof FormData !== "undefined" && o.body instanceof FormData;

    // Route non-multipart requests through SpoolPilot's native Bridge/callPcIfReachable (supports Tailscale, DoH, fast timeout & pair auth!)
    if (!isFormData && typeof callPcIfReachable === "function") {
      let bodyObj = null;
      if (o.body !== undefined && o.body !== null && method !== "GET" && method !== "HEAD") {
        bodyObj = typeof o.body === "string" ? JSON.parse(o.body) : o.body;
      }
      const r = await callPcIfReachable(method, path, bodyObj, { force: Boolean(o.force || method !== "GET") });
      if (!r || !r.ok) {
        let errDetail = r?.error || (r?.status ? `HTTP ${r.status}` : tr("Wymagane połączenie z PC (LAN / Tailscale).", "Requires PC connection (LAN / Tailscale)."));
        if (r?.body) {
          try {
            const parsedErr = JSON.parse(r.body);
            const rawDetail = parsedErr.detail || parsedErr.error;
            if (Array.isArray(rawDetail)) {
              errDetail = rawDetail.map((x) => (x && x.msg ? x.msg : JSON.stringify(x))).join("; ");
            } else if (rawDetail) {
              errDetail = rawDetail;
            }
          } catch (_) {}
        }
        throw new Error(typeof errDetail === "string" ? errDetail : JSON.stringify(errDetail));
      }
      if (typeof getReachablePcBase === "function") {
        const liveBase = String(getReachablePcBase() || "").replace(/\/+$/, "");
        if (liveBase) ms.pcBase = liveBase;
      }
      try { return JSON.parse(r.body || "{}"); } catch (_) { return {}; }
    }

    if (!ms.pcBase) {
      const freshBase = resolvePcBase();
      if (freshBase) ms.pcBase = freshBase;
    }
    if (!ms.pcBase) throw new Error(tr("Wymagane połączenie z PC (LAN / Tailscale).", "Requires PC connection (LAN / Tailscale)."));

    const headers = Object.assign({}, o.headers || {});
    const pcTok = (typeof store !== "undefined" && store?.pc_pair_token) ? String(store.pc_pair_token).trim() : "";
    if (pcTok && !headers["Authorization"]) headers["Authorization"] = "Bearer " + pcTok;

    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => { try { ctrl.abort(); } catch (_) {} }, isFormData ? 30000 : 6000) : null;
    try {
      const res = await fetch(ms.pcBase + path, Object.assign({}, o, { headers, signal: ctrl ? ctrl.signal : undefined }));
      let data = {};
      try { data = await res.json(); } catch (_) {}
      if (!res.ok) throw new Error(data.detail || data.error || `HTTP ${res.status}`);
      return data;
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  window.mobGsDownloadFile = function (downloadUrl, filename, shareAfter) {
    const base = ms.pcBase || resolvePcBase();
    const fullUrl = String(downloadUrl || "").startsWith("http") ? String(downloadUrl) : (base + String(downloadUrl || ""));
    const safeName = String(filename || "output.3mf").trim() || "output.3mf";
    const mime = safeName.toLowerCase().endsWith(".gcode") ? "text/plain" : "application/octet-stream";
    if (typeof Bridge !== "undefined" && typeof Bridge.downloadBinaryToDownloads === "function") {
      Bridge.downloadBinaryToDownloads(fullUrl, safeName, mime, Boolean(shareAfter));
      mobToast(shareAfter ? tr("Przygotowuję udostępnianie pliku…", "Preparing file to share…") : tr("Pobieranie do folderu Download/SpoolPilot…", "Downloading to Download/SpoolPilot…"));
      return;
    }
    const a = document.createElement("a");
    a.href = fullUrl;
    a.download = safeName;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 400);
  };

  window.initMobGcodeStudio = async function (forceRefresh) {
    ensureMobileGsStyles();
    const base = resolvePcBase();
    ms.pcBase = base;
    if (!ms.catalog) {
      ms.catalog = window.GCODE_STUDIO_OFFLINE ? Object.assign({ library_files: [], combos: {} }, window.GCODE_STUDIO_OFFLINE) : null;
      if (ms.catalog && !ms.wizCfg) {
        ms.wizCfg = loadMobWizDraft(ms.catalog.wizard_default || {});
        if (ms.wizCfg) ms.wizCfg.profile_name = localizeMobDefaultProfileName(ms.wizCfg.profile_name);
      }
    }
    if (!ms.mgrData) {
      const cached = loadMobMgrCache();
      if (cached) ms.mgrData = cached;
    }
    if (base && (!ms.online || forceRefresh)) {
      ms.connecting = true;
      renderMobGcodeStudio();
      try {
        const liveCat = await apiPc("/api/gcode-studio/catalog", { force: true });
        // If APK offline bundle is newer than PC server, merge any missing/upgraded entries so new profiles never vanish!
        const offCat = window.GCODE_STUDIO_OFFLINE;
        if (offCat && liveCat) {
          const mergeById = (liveArr, offArr) => {
            const out = Array.isArray(liveArr) ? liveArr.slice() : [];
            const idx = new Map(out.map((x, i) => [x.id, i]));
            for (const o of (Array.isArray(offArr) ? offArr : [])) {
              if (!idx.has(o.id)) {
                out.push(o);
              } else {
                const i = idx.get(o.id);
                const cur = out[i];
                const curOv = cur.process_ov || cur.filament_ov || {};
                const offOv = o.process_ov || o.filament_ov || {};
                if (Object.keys(offOv).length > Object.keys(curOv).length) {
                  out[i] = Object.assign({}, cur, o);
                }
              }
            }
            return out;
          };
          liveCat.presets = mergeById(liveCat.presets, offCat.presets);
          liveCat.process_profiles = mergeById(liveCat.process_profiles, offCat.process_profiles);
          liveCat.filament_profiles = mergeById(liveCat.filament_profiles, offCat.filament_profiles);
        }
        ms.catalog = liveCat;
        ms.online = true;
        ms.connecting = false;
        if (!ms.wizCfg && liveCat.wizard_default) {
          ms.wizCfg = loadMobWizDraft(liveCat.wizard_default);
        }
        if (ms.wizCfg) ms.wizCfg.profile_name = localizeMobDefaultProfileName(ms.wizCfg.profile_name);
        renderMobGcodeStudio();
        if (ms.subView === "wizard") mobGsRefreshWizard();
        if (ms.subView === "tools" || !ms.mgrData || ms.mgrData.isCached) mobGsLoadProfiles();
      } catch (_) {
        ms.online = false;
        ms.connecting = false;
        renderMobGcodeStudio();
      }
    } else if (!base) {
      ms.online = false;
      ms.connecting = false;
      renderMobGcodeStudio();
    } else {
      renderMobGcodeStudio();
    }
  };

  window.mobGsSetView = function (v) {
    const allowed = ["wizard", "melodies", "tools"];
    ms.subView = allowed.includes(v) ? v : "wizard";
    renderMobGcodeStudio();
    if (ms.subView === "wizard") {
      if (ms.online && !ms.wizPreview) mobGsRefreshWizard();
    }
  };

  function badgeCls(b) {
    const s = String(b || "").toLowerCase();
    if (s.includes("bezpieczny") || s.includes("ams safe")) return "ok";
    if (s.includes("ryzyko") || s.includes("uwaga")) return "off";
    if (s.includes("ostrożnie") || s.includes("mniej") || s.includes("speed")) return "warn";
    return "info";
  }

  function renderMobGcodeStudio() {
    ensureMobileGsStyles();
    const root = document.getElementById("mob-gcode-root");
    if (!root) return;
    if (!ms.catalog) {
      root.innerHTML = `<div class="card"><div class="muted">${esc(tr("Ładowanie katalogu G-code Studio…", "Loading G-code Studio…"))}</div></div>`;
      return;
    }

    const statusBadge = ms.online
      ? `<span class="badge">🟢 ${esc(tr("Online (PC)", "Online (PC)"))}</span>`
      : ms.connecting
        ? `<span class="badge info">⏳ ${esc(tr("Łączenie z PC…", "Connecting (PC)…"))}</span>`
        : `<span class="badge warn">📴 ${esc(tr("Offline", "Offline"))}</span>`;

    const tCnt = Object.keys(ms.catalog?.wizard_templates || {}).length || 7;
    const mCnt = Array.isArray(ms.catalog?.melodies)
      ? ms.catalog.melodies.length
      : (ms.catalog?.melodies && typeof ms.catalog.melodies === "object" ? Object.keys(ms.catalog.melodies).length : 14);
    const tabs = [
      { id: "wizard", lbl: `🧙 ${tr("Kreator", "Wizard")}` },
      { id: "melodies", lbl: `🎵 ${tr("Melodie", "Melodies")}` },
      { id: "tools", lbl: `🔧 ${tr("Narzędzia", "Tools")}` },
    ];
    if (!tabs.some((t) => t.id === ms.subView)) ms.subView = "wizard";

    root.innerHTML = `
      <div class="card" style="border-color:rgba(0,174,66,0.42)">
        <div class="row" style="gap:8px;margin-bottom:10px;align-items:center">
          <div style="min-width:0;flex:1">
            <strong style="font-size:0.94rem;display:block">⚙️ ${esc(tr("G-code Studio", "G-code Studio"))}</strong>
            <div class="muted" style="font-size:0.71rem">${esc(tr(`Kreator G-code (${tCnt} szablonów) • ${mCnt} melodii M1006 • Narzędzia`, `G-code Wizard (${tCnt} templates) • ${mCnt} M1006 melodies • Tools`))}</div>
          </div>
          ${statusBadge}
          <button type="button" class="btn btn-sm" onclick="initMobGcodeStudio(true)">🔄</button>
        </div>
        <div class="mob-gs-main-tabs" style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px">
          ${tabs
            .map(
              (t) => `<button type="button" class="mob-gs-chip ${ms.subView === t.id ? "act" : ""}" style="width:100%;justify-content:center;padding:8px 6px;font-size:0.76rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" onclick="mobGsSetView('${t.id}')">${esc(t.lbl)}</button>`
            )
            .join("")}
        </div>
      </div>
      <div id="mob-gs-body"></div>
    `;

    const body = document.getElementById("mob-gs-body");
    if (!body) return;
    if (ms.subView === "melodies") renderMobMelodies(body);
    else if (ms.subView === "tools") renderMobTools(body);
    else renderMobWizard(body);
  }
  window.renderMobGcodeStudio = renderMobGcodeStudio;

  // --- SUBVIEW 1: PRESETS ---
  function buildMobSelBarHtml() {
    const c = ms.catalog || { presets: [] };
    const selObjs = Array.from(ms.selected)
      .map((id) => (c.presets || []).find((p) => p.id === id))
      .filter(Boolean);
    const paramPresets = selObjs.filter((p) => p.requires_param);
    return `
      <div class="row" style="margin-bottom:6px">
        <strong style="font-size:0.84rem">⚡ ${esc(tr("Zastosuj do pliku na PC", "Apply to File via PC"))} (${selObjs.length})</strong>
        ${selObjs.length ? `<button type="button" class="btn btn-sm" onclick="mobGsClearSel()">${esc(tr("Wyczyść", "Clear"))}</button>` : ""}
      </div>
      ${(() => {
        const ids = Array.from(ms.selected);
        const rules = Array.isArray(c.conflict_rules) ? c.conflict_rules : [];
        const issues = [];
        for (const r of rules) {
          const lHits = ids.filter((id) => Array.isArray(r.left) && r.left.includes(id));
          const rHits = ids.filter((id) => Array.isArray(r.right) && r.right.includes(id));
          if (lHits.length && rHits.length) {
            issues.push({
              severity: r.severity || "warn",
              msg: isPl() ? (r.msg_pl || r.msg_en) : (r.msg_en || r.msg_pl),
              dropId: rHits[0],
            });
          }
        }
        if (!issues.length) return "";
        return `<div id="mob-gs-conflict-banner" style="display:grid;gap:6px;margin-bottom:8px">${issues.map((cf) => {
          const isErr = cf.severity === "error";
          const pDrop = (c.presets || []).find((p) => p.id === cf.dropId);
          const dropLbl = pDrop ? pickText(pDrop, "name") : cf.dropId;
          return `<div style="padding:7px 9px;border-radius:9px;font-size:0.74rem;line-height:1.35;border:1px solid ${isErr ? "rgba(239,68,68,0.45)" : "rgba(245,158,11,0.45)"};background:${isErr ? "rgba(239,68,68,0.11)" : "rgba(245,158,11,0.11)"}">
            <div style="font-weight:600;color:${isErr ? "#fca5a5" : "#fcd34d"};margin-bottom:4px">${isErr ? "⛔" : "⚠️"} ${esc(cf.msg)}</div>
            <button type="button" class="btn btn-sm" onclick="mobGsToggleSel('${esc(cf.dropId)}')">✕ ${esc(tr("Usuń", "Remove"))}: ${esc(dropLbl)}</button>
          </div>`;
        }).join("")}</div>`;
      })()}
      ${
        paramPresets.length
          ? `<div style="margin-bottom:6px">
              ${paramPresets
                .map((p) => {
                  const val = ms.presetParams[p.requires_param] != null ? ms.presetParams[p.requires_param] : p.default_param;
                  const hint = p.requires_param === "zhop_mm"
                    ? "mm, 0.0–2.0"
                    : (p.requires_param === "pause_layer" ? tr("nr warstwy", "layer #") : p.requires_param);
                  return `<label style="display:block;font-size:0.74rem;margin-bottom:4px">
                    <span class="muted">${esc(pickText(p, "name"))} (${esc(hint)})</span>
                    <input type="text" class="inp" value="${esc(val)}" oninput="mobGsSetParam('${esc(p.requires_param)}', this.value)" style="margin-top:2px" />
                  </label>`;
                })
                .join("")}
            </div>`
          : ""
      }
    `;
  }

  function updateMobSelBarInPlace() {
    const bar = document.getElementById("mob-gs-sel-bar");
    if (bar) bar.innerHTML = buildMobSelBarHtml();
    const btn = document.getElementById("mob-gs-apply-btn");
    if (btn) btn.disabled = ms.selected.size === 0;
    const sumCnt = document.getElementById("mob-gs-apply-cnt");
    if (sumCnt) sumCnt.textContent = String(ms.selected.size);
    const fold = document.getElementById("mob-gs-apply-fold");
    if (fold && ms.selected.size > 0) fold.open = true;
  }

  function buildMobPresetCardsHtml() {
    const c = ms.catalog;
    if (ms.cat === "⭐ Moje Zestawy") {
      let localCombos = {};
      try { localCombos = JSON.parse(localStorage.getItem(LS_COMBOS) || "{}") || {}; } catch (_) {}
      const mergedCombos = Object.assign({}, c.combos || {}, localCombos);
      const keys = Object.keys(mergedCombos);
      const saveCard = `<div class="card" style="margin-bottom:8px">
        <strong style="font-size:0.84rem;display:block;margin-bottom:6px">⭐ ${esc(tr("Zapisz aktualnie zaznaczone jako Zestaw", "Save Current Selection as Combo"))} (${ms.selected.size})</strong>
        <div class="row" style="gap:6px">
          <input type="text" id="mob-gs-combo-name" class="inp" style="flex:1;margin:0" placeholder="${esc(tr("Nazwa zestawu np. Mój PETG", "Combo name e.g. My PETG"))}" />
          <button type="button" class="btn btn-p btn-sm" onclick="mobGsSaveCombo()" ${ms.selected.size ? "" : "disabled"}>💾 ${esc(tr("Zapisz", "Save"))}</button>
        </div>
      </div>`;
      if (!keys.length) return saveCard + `<div class="card"><div class="muted">${esc(tr("Brak zapisanych zestawów. Zaznacz presety i zapisz pierwszy zestaw powyżej.", "No saved combos yet. Select presets and save your first combo above."))}</div></div>`;
      return saveCard + keys.map((name) => {
        const item = mergedCombos[name] || {};
        const ids = Array.isArray(item) ? item : (item.presets || item.preset_ids || []);
        return `<div class="card" style="margin-bottom:7px">
          <div class="row" style="gap:6px;align-items:center">
            <div style="flex:1;min-width:0"><b>⭐ ${esc(name)}</b><div class="muted" style="font-size:0.72rem">${ids.length} ${esc(tr("presetów", "presets"))}</div></div>
            <button type="button" class="btn btn-p btn-sm" onclick="mobGsApplyCombo(${esc(JSON.stringify(name))})">⚡ ${esc(tr("Wczytaj", "Load"))}</button>
            <button type="button" class="btn btn-sm" onclick="mobGsDelCombo(${esc(JSON.stringify(name))})">🗑️</button>
          </div>
        </div>`;
      }).join("");
    }
    const q = ms.search.trim().toLowerCase();
    const list = (c.presets || []).filter((p) => {
      if (ms.cat !== "Wszystkie" && ms.cat !== "⭐ Moje Zestawy" && p.category !== ms.cat) return false;
      if (q && !`${p.name} ${p.name_en || ""} ${p.short_desc} ${p.short_desc_en || ""} ${p.watch_out} ${p.watch_out_en || ""} ${p.badge} ${p.badge_en || ""}`.toLowerCase().includes(q)) return false;
      return true;
    });
    if (!list.length) return `<div class="card"><div class="muted">${esc(tr("Brak wyników.", "No matches."))}</div></div>`;
    const limit = q ? list.length : Math.max(15, Number(ms.presetLimit || 15));
    const shown = list.slice(0, limit);
    const remaining = list.length - shown.length;
    const cardsHtml = shown
      .map((p) => {
        const sel = ms.selected.has(p.id);
        const exp = ms.expandedId === p.id;
        const pName = pickText(p, "name");
        const pShort = pickText(p, "short_desc");
        const pWatch = pickText(p, "watch_out");
        const pDetails = pickText(p, "details");
        const pBadge = pickText(p, "badge");
        return `<div class="card" style="margin-bottom:7px;padding:10px 11px;${sel ? "border-color:#00ae42;background:rgba(0,174,66,0.09)" : ""}" onclick="mobGsToggleSel('${esc(p.id)}')">
          <div class="row" style="align-items:flex-start;gap:8px">
            <div style="min-width:0;flex:1">
              <strong style="font-size:0.84rem">${sel ? "✅ " : ""}${esc(p.icon)} ${esc(pName)}</strong>
              <div class="muted" style="font-size:0.74rem;margin-top:2px">${esc(pShort)}</div>
            </div>
            <span class="badge ${badgeCls(p.badge)}" style="flex-shrink:0">${esc(pBadge)}</span>
          </div>
          <div class="row" style="margin-top:7px;gap:6px" onclick="event.stopPropagation()">
            <button type="button" class="btn btn-sm" style="min-height:30px;padding:4px 9px" onclick="mobGsToggleExp('${esc(p.id)}')">${exp ? "▾ " + esc(tr("Mniej", "Less")) : "▸ " + esc(tr("Opis", "Details"))}${pWatch && !exp ? " ⚠️" : ""}</button>
            <div style="display:flex;gap:5px">
              ${p.melody_key ? `<button type="button" class="btn btn-sm btn-c" style="min-height:30px;padding:4px 9px" onclick="mobGsPlayMelody('${esc(p.melody_key)}')">▶</button>` : ""}
              ${p.is_filament_tuned && ms.online ? `<button type="button" class="btn btn-sm btn-p" style="min-height:30px;padding:4px 9px" onclick="mobGsInstallFil('${esc(p.id)}')">📥 PC</button>` : ""}
            </div>
          </div>
          ${exp ? `<div style="margin-top:7px;padding:8px;border-radius:8px;background:rgba(0,0,0,0.3);font-size:0.74rem;white-space:pre-wrap">${pWatch ? `<div style="margin-bottom:6px;color:#fcd34d;background:rgba(245,158,11,0.1);padding:5px 7px;border-radius:6px;white-space:normal">⚠️ ${esc(pWatch)}</div>` : ""}${esc(pDetails)}${p.is_filament_tuned ? renderMobFilCompareById(p.id) : ""}</div>` : ""}
        </div>`;
      })
      .join("");
    const pagerHtml = remaining > 0
      ? `<div class="row" style="gap:6px;margin-top:4px;margin-bottom:8px">
          <button type="button" class="btn btn-sm btn-p" style="flex:1" onclick="mobGsShowMorePresets(20)">${esc(tr(`Pokaż więcej (+${Math.min(20, remaining)} z ${remaining})`, `Show more (+${Math.min(20, remaining)} of ${remaining})`))}</button>
          <button type="button" class="btn btn-sm" onclick="mobGsShowMorePresets(999)">${esc(tr(`Wszystkie (${list.length})`, `Show all (${list.length})`))}</button>
        </div>`
      : "";
    return cardsHtml + pagerHtml;
  }

  function renderMobOfficialCompare(cmp) {
    if (!cmp || !Array.isArray(cmp.rows) || !cmp.rows.length) return "";
    const en = !isPl();
    const tdsVer = en ? (cmp.tds_version_en || cmp.tds_version || "") : (cmp.tds_version || "");
    const note = en ? (cmp.note_en || cmp.note_pl || "") : (cmp.note_pl || "");
    const drying = en ? (cmp.drying_en || cmp.drying_pl || "") : (cmp.drying_pl || "");
    const ams = en ? (cmp.ams_en || cmp.ams_pl || "") : (cmp.ams_pl || "");
    const metaBits = [
      tdsVer,
      cmp.nozzle_range ? `${tr("Dysza", "Nozzle")}: ${cmp.nozzle_range}` : "",
      cmp.density || "",
      drying ? `${tr("Suszenie", "Dry")}: ${drying}` : "",
      ams ? `AMS: ${ams}` : "",
    ].filter(Boolean);
    const rowsHtml = cmp.rows
      .map((r) => {
        const lbl = en ? (r.label_en || r.label_pl) : r.label_pl;
        const st = en ? (r.stock_en || r.stock) : r.stock;
        const tu = en ? (r.tuned_en || r.tuned) : r.tuned;
        return `<tr style="${r.changed ? "background:rgba(0,174,66,0.08)" : ""}">
          <td style="padding:4px 5px;border-bottom:1px solid rgba(148,163,184,0.14);color:#94a3b8">${esc(lbl)}</td>
          <td style="padding:4px 5px;border-bottom:1px solid rgba(148,163,184,0.14)">${esc(st)}</td>
          <td style="padding:4px 5px;border-bottom:1px solid rgba(148,163,184,0.14);${r.changed ? "color:#3ddc84;font-weight:700" : ""}">${esc(tu)}</td>
        </tr>`;
      })
      .join("");
    return `<div style="margin-top:8px;padding:8px;border-radius:8px;background:rgba(10,14,19,0.88);border:1px solid rgba(56,189,248,0.3);white-space:normal;font-size:0.71rem;line-height:1.35">
      <div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px;margin-bottom:5px">
        <strong style="color:#7dd3fc;word-break:break-word">📊 ${esc(cmp.parent_name || "")}</strong>
        <span style="font-size:0.65rem;color:#94a3b8">${esc(cmp.source || "bambulab/BambuStudio")}</span>
      </div>
      ${metaBits.length ? `<div style="font-size:0.68rem;color:#cbd5e1;margin-bottom:5px;word-break:break-word">${metaBits.map(esc).join(" · ")}</div>` : ""}
      ${note ? `<div style="font-size:0.69rem;color:#e2e8f0;background:rgba(0,174,66,0.1);border-left:2px solid #00ae42;padding:4px 6px;border-radius:0 5px 5px 0;margin-bottom:6px;word-break:break-word">${esc(note)}</div>` : ""}
      <div style="width:100%;overflow-x:auto">
        <table style="width:100%;border-collapse:collapse;font-size:0.69rem">
          <thead>
            <tr>
              <th style="text-align:left;padding:3px 5px;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.22)">${esc(tr("Parametr", "Param"))}</th>
              <th style="text-align:left;padding:3px 5px;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.22)">${esc(tr("Bambu (Oficjalny)", "Bambu (Official)"))}</th>
              <th style="text-align:left;padding:3px 5px;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.22)">${esc(tr("SpoolPilot", "SpoolPilot"))}</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    </div>`;
  }

  function renderMobFilCompareById(fid) {
    const c = ms.catalog;
    if (!c || !Array.isArray(c.filament_profiles)) return "";
    const fp = c.filament_profiles.find((x) => x.id === fid);
    return fp && fp.official_compare ? renderMobOfficialCompare(fp.official_compare) : "";
  }

  function renderMobAllFilCompare(items) {
    if (!items || !items.length) return "";
    const en = !isPl();
    const src = ms.catalog?.official_bambu_source;
    const srcTxt = src ? `${src.repo} @ ${src.commit} (${src.date})` : "bambulab/BambuStudio";
    const rByKey = (cmp, key) => (cmp?.rows || []).find((r) => r.key === key) || {};
    const cell = (r) => {
      const st = en ? (r.stock_en || r.stock || "—") : (r.stock || "—");
      const tu = en ? (r.tuned_en || r.tuned || "—") : (r.tuned || "—");
      return r.changed ? `<span style="color:#94a3b8">${esc(st)}</span> → <b style="color:#3ddc84">${esc(tu)}</b>` : esc(tu);
    };
    return `<div class="card" style="margin-bottom:8px;border-color:rgba(56,189,248,0.35)">
      <div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px;margin-bottom:5px">
        <strong style="font-size:0.8rem;color:#7dd3fc">📊 ${esc(tr("24 filamenty vs oficjalny Bambu Studio", "All 24 Filaments vs Official Bambu Studio"))}</strong>
        <span class="muted" style="font-size:0.66rem">${esc(srcTxt)}</span>
      </div>
      <div style="font-size:0.69rem;color:#e2e8f0;background:rgba(0,174,66,0.1);border-left:2px solid #00ae42;padding:4px 6px;border-radius:0 5px 5px 0;margin-bottom:6px">${esc(tr("Dane z oficjalnych profili BambuStudio (@BBL A1M) i kart TDS — w tym odświeżonego PETG Basic V3.0 (75 MPa, 245°C, 13 mm³/s, overhang 50%).", "Resolved from official BambuStudio (@BBL A1M) profiles & TDS — including renewed PETG Basic V3.0 (75 MPa, 245°C, 13 mm³/s, 50% overhang fan)."))}</div>
      <div style="width:100%;overflow-x:auto">
        <table style="width:100%;min-width:520px;border-collapse:collapse;font-size:0.68rem">
          <thead>
            <tr>
              <th style="text-align:left;padding:4px 5px;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.22)">${esc(tr("Filament", "Filament"))}</th>
              <th style="text-align:left;padding:4px 5px;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.22)">${esc(tr("Dysza", "Nozzle"))}</th>
              <th style="text-align:left;padding:4px 5px;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.22)">${esc(tr("Flow", "Flow"))}</th>
              <th style="text-align:left;padding:4px 5px;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.22)">${esc(tr("Stół PEI", "PEI Bed"))}</th>
              <th style="text-align:left;padding:4px 5px;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.22)">${esc(tr("Nawiew", "Fan"))}</th>
              <th style="text-align:left;padding:4px 5px;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.22)">${esc(tr("Slow-down", "Slow-down"))}</th>
            </tr>
          </thead>
          <tbody>
            ${items.map((f) => {
              const cmp = f.official_compare || {};
              return `<tr>
                <td style="padding:4px 5px;border-bottom:1px solid rgba(148,163,184,0.14)"><b>${esc(pickText(f, "name"))}</b><div class="muted" style="font-size:0.63rem">${esc(cmp.parent_name || "")}</div></td>
                <td style="padding:4px 5px;border-bottom:1px solid rgba(148,163,184,0.14)">${cell(rByKey(cmp, "nozzle"))}</td>
                <td style="padding:4px 5px;border-bottom:1px solid rgba(148,163,184,0.14)">${cell(rByKey(cmp, "volumetric"))}</td>
                <td style="padding:4px 5px;border-bottom:1px solid rgba(148,163,184,0.14)">${cell(rByKey(cmp, "textured_plate"))}</td>
                <td style="padding:4px 5px;border-bottom:1px solid rgba(148,163,184,0.14)">${cell(rByKey(cmp, "fan"))}</td>
                <td style="padding:4px 5px;border-bottom:1px solid rgba(148,163,184,0.14)">${cell(rByKey(cmp, "slow_down"))}</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    </div>`;
  }

  function renderMobPresets(body) {
    const c = ms.catalog;
    const libOpts = (c.library_files || [])
      .map((f) => `<option value="${f.id}">${esc(f.title || f.filename)}</option>`)
      .join("");

    const applyCard = `<details class="mob-fold-card" id="mob-gs-apply-fold" style="border-color:${ms.online ? "rgba(0,174,66,0.35)" : "rgba(245,158,11,0.32)"}" ${ms.selected.size > 0 || ms.lastApply ? "open" : ""}>
      <summary>
        <span>⚡ ${esc(tr("Zastosuj do pliku (.3mf / .gcode)", "Apply to File (.3mf / .gcode)"))} (<span id="mob-gs-apply-cnt">${ms.selected.size}</span>)</span>
      </summary>
      ${
        !ms.online
          ? `<div class="muted" style="font-size:0.73rem;color:#fcd34d;margin-bottom:8px">📴 ${esc(tr("Tryb offline — wybieraj presety i odsłuchuj melodie; modyfikacja pliku działa po połączeniu z PC.", "Offline mode — browse presets & preview melodies; file patching activates when connected to PC."))}</div>`
          : ""
      }
      <div id="mob-gs-sel-bar">${buildMobSelBarHtml()}</div>
      <input type="file" id="mob-gs-file" accept=".3mf,.gcode" class="inp" style="margin-bottom:6px" />
      <select id="mob-gs-lib" class="inp" style="margin-bottom:8px">
        <option value="">— ${esc(tr("lub wybierz z Biblioteki PC", "or pick from PC Library"))} —</option>
        ${libOpts}
      </select>
      <button type="button" id="mob-gs-apply-btn" class="btn ${ms.online ? "btn-p" : ""} btn-lg" style="width:100%" onclick="mobGsApply()" ${ms.selected.size ? "" : "disabled"}>
        ⚡ ${esc(ms.online ? tr("Modyfikuj plik (.3mf / .gcode)", "Modify File (.3mf / .gcode)") : tr("Modyfikuj plik (wymaga PC)", "Modify File (requires PC)"))}
      </button>
      ${
        ms.lastApply && ms.online
          ? `<div style="margin-top:8px;padding:8px;border-radius:8px;background:rgba(0,174,66,0.1);border:1px solid rgba(0,174,66,0.35);font-size:0.78rem">
              <div class="row" style="margin-bottom:4px;gap:6px;align-items:center;flex-wrap:wrap">
                <strong style="min-width:0;flex:1;word-break:break-all">✅ ${esc(ms.lastApply.output_filename)}</strong>
                <button type="button" class="btn btn-p btn-sm" style="flex-shrink:0" onclick="mobGsDownloadFile(${esc(JSON.stringify(ms.lastApply.download_url))}, ${esc(JSON.stringify(ms.lastApply.output_filename))}, false)">⬇️ ${esc(tr("Pobierz", "Download"))}</button>
                <button type="button" class="btn btn-sm" style="flex-shrink:0" onclick="mobGsDownloadFile(${esc(JSON.stringify(ms.lastApply.download_url))}, ${esc(JSON.stringify(ms.lastApply.output_filename))}, true)">📤 ${esc(tr("Udostępnij", "Share"))}</button>
              </div>
              <div class="muted">${(ms.lastApply.changes || []).slice(0, 6).map(esc).join(" • ")}</div>
            </div>`
          : ""
      }
    </details>`;

    body.innerHTML = `
      ${applyCard}
      <div class="card">
        <input type="search" id="mob-gs-search" class="inp" value="${esc(ms.search)}" placeholder="${esc(tr("Szukaj presetu…", "Search presets…"))}" oninput="mobGsSetSearch(this.value)" />
        <div class="mob-gs-chips" style="margin-top:8px">
          ${(c.categories || [])
            .map((cat) => `<button type="button" class="mob-gs-chip ${ms.cat === cat ? "act" : ""}" onclick="mobGsSetCat(${esc(JSON.stringify(cat))})">${esc(trLabel(cat))}</button>`)
            .join("")}
        </div>
      </div>
      <div id="mob-gs-cards-wrap">${buildMobPresetCardsHtml()}</div>
    `;
  }

  window.mobGsSetSearch = function (v) {
    ms.search = v;
    const wrap = document.getElementById("mob-gs-cards-wrap");
    if (wrap) wrap.innerHTML = buildMobPresetCardsHtml();
  };
  window.mobGsSetCat = function (c) { ms.cat = c; ms.presetLimit = 15; renderMobGcodeStudio(); };
  window.mobGsShowMorePresets = function (delta) {
    ms.presetLimit = Number(ms.presetLimit || 15) + Number(delta || 20);
    const wrap = document.getElementById("mob-gs-cards-wrap");
    if (wrap) wrap.innerHTML = buildMobPresetCardsHtml();
  };
  window.mobGsSetParam = function (k, v) { ms.presetParams[k] = v; };
  window.mobGsToggleSel = function (id) {
    if (ms.selected.has(id)) {
      ms.selected.delete(id);
    } else {
      const groups = (ms.catalog && ms.catalog.exclusive_groups) || {};
      const labels = (ms.catalog && ms.catalog.exclusive_group_labels) || {};
      for (const [grpKey, members] of Object.entries(groups)) {
        if (Array.isArray(members) && members.includes(id)) {
          let replaced = false;
          for (const m of members) {
            if (m !== id && ms.selected.has(m)) {
              ms.selected.delete(m);
              replaced = true;
            }
          }
          if (replaced) {
            const gl = labels[grpKey];
            const gName = gl ? (isPl() ? gl.pl : gl.en) : grpKey;
            mobToast(`🔄 ${tr("Przełączono w grupie", "Switched in group")}: ${gName}`);
          }
        }
      }
      ms.selected.add(id);
    }
    const wrap = document.getElementById("mob-gs-cards-wrap");
    if (wrap) wrap.innerHTML = buildMobPresetCardsHtml();
    updateMobSelBarInPlace();
  };
  window.mobGsClearSel = function () {
    ms.selected.clear();
    const wrap = document.getElementById("mob-gs-cards-wrap");
    if (wrap) wrap.innerHTML = buildMobPresetCardsHtml();
    updateMobSelBarInPlace();
  };
  window.mobGsSaveCombo = async function () {
    const inp = document.getElementById("mob-gs-combo-name");
    const name = String(inp?.value || "").trim();
    if (!name) return mobToast(tr("Podaj nazwę zestawu.", "Enter a combo name."), true);
    const ids = Array.from(ms.selected);
    if (!ids.length) return mobToast(tr("Zaznacz najpierw presety.", "Select presets first."), true);
    let localCombos = {};
    try { localCombos = JSON.parse(localStorage.getItem(LS_COMBOS) || "{}") || {}; } catch (_) {}
    localCombos[name] = { preset_ids: ids, params: Object.assign({}, ms.presetParams) };
    try { localStorage.setItem(LS_COMBOS, JSON.stringify(localCombos)); } catch (_) {}
    if (ms.catalog) ms.catalog.combos = Object.assign({}, ms.catalog.combos || {}, localCombos);
    if (ms.online) {
      try {
        await apiPc("/api/gcode-studio/combos", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, preset_ids: ids, params: ms.presetParams }),
        });
      } catch (_) {}
    }
    mobToast(tr(`⭐ Zapisano zestaw '${name}'!`, `⭐ Saved combo '${name}'!`));
    renderMobGcodeStudio();
  };
  window.mobGsApplyCombo = function (name) {
    let localCombos = {};
    try { localCombos = JSON.parse(localStorage.getItem(LS_COMBOS) || "{}") || {}; } catch (_) {}
    const merged = Object.assign({}, ms.catalog?.combos || {}, localCombos);
    const item = merged[name];
    if (!item) return;
    const ids = Array.isArray(item) ? item : (item.presets || item.preset_ids || []);
    ms.selected = new Set(ids);
    if (item.params) ms.presetParams = Object.assign({}, item.params);
    mobToast(tr(`✅ Wczytano zestaw '${name}' (${ids.length})`, `✅ Loaded combo '${name}' (${ids.length})`));
    ms.cat = "Wszystkie";
    renderMobGcodeStudio();
  };
  window.mobGsDelCombo = async function (name) {
    let localCombos = {};
    try { localCombos = JSON.parse(localStorage.getItem(LS_COMBOS) || "{}") || {}; } catch (_) {}
    delete localCombos[name];
    try { localStorage.setItem(LS_COMBOS, JSON.stringify(localCombos)); } catch (_) {}
    if (ms.catalog?.combos) delete ms.catalog.combos[name];
    if (ms.online) {
      try { await apiPc(`/api/gcode-studio/combos/${encodeURIComponent(name)}`, { method: "DELETE" }); } catch (_) {}
    }
    renderMobGcodeStudio();
  };
  window.mobGsToggleExp = function (id) {
    ms.expandedId = ms.expandedId === id ? null : id;
    const wrap = document.getElementById("mob-gs-cards-wrap");
    if (wrap) wrap.innerHTML = buildMobPresetCardsHtml();
  };
  window.mobGsApply = async function () {
    if (!ms.online) {
      return mobToast(tr("Brak połączenia z PC — zaznaczone presety pozostają gotowe po powrocie do sieci.", "No PC connection — selected presets stay ready when you reconnect."), true);
    }
    const file = document.getElementById("mob-gs-file")?.files?.[0];
    const libId = document.getElementById("mob-gs-lib")?.value || "";
    if (!file && !libId) return mobToast(tr("Wybierz plik lub model z biblioteki.", "Choose a file or library model."), true);
    const fd = new FormData();
    fd.append("preset_ids_json", JSON.stringify(Array.from(ms.selected)));
    fd.append("params_json", JSON.stringify(ms.presetParams || {}));
    if (file) fd.append("file", file); else fd.append("library_model_id", libId);
    try {
      mobToast(tr("Modyfikuję plik na PC…", "Patching file on PC…"));
      ms.lastApply = await apiPc("/api/gcode-studio/apply", { method: "POST", body: fd });
      mobToast(tr("Plik gotowy do pobrania!", "File ready to download!"));
      renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsInstallFil = async function () {
    mobToast(tr("Profile filamentów usunięto w SpoolPilot v9.x.", "Tuned filament profiles were removed in SpoolPilot v9.x."), true);
  };

  // --- SUBVIEW 2: 120 NOZZLE PROFILES & 24 FILAMENTS ---
  function buildMobNozzleListHtml() {
    const c = ms.catalog;
    const q = ms.profSearch.trim().toLowerCase();
    if (ms.nozzle === "filaments") {
      const items = (c.filament_profiles || []).filter((f) => !q || `${f.name} ${f.name_en || ""} ${f.parent_name || ""} ${f.short_desc} ${f.short_desc_en || ""} ${f.watch_out} ${f.watch_out_en || ""}`.toLowerCase().includes(q));
      const matrix = ms.showAllFilCompare ? renderMobAllFilCompare(items) : "";
      return matrix + (items.map((f) => {
        const fName = pickText(f, "name");
        const fShort = pickText(f, "short_desc");
        const fWatch = pickText(f, "watch_out");
        const fBadge = pickText(f, "badge");
        const cmp = f.official_compare;
        const cmpOpen = ms.expandedCompareId === f.id;
        const diffs = cmp ? cmp.changed_count : 0;
        return `<div class="card" style="margin-bottom:8px">
          <div class="row" style="gap:8px;align-items:flex-start">
            <strong style="font-size:0.83rem;flex:1">${esc(fName)}</strong>
            ${fBadge ? `<span class="badge ${badgeCls(f.badge)}">${esc(fBadge)}</span>` : ""}
          </div>
          <div class="muted" style="font-size:0.74rem;margin-top:3px">${esc(fShort)}</div>
          ${fWatch ? `<div style="margin-top:5px;font-size:0.72rem;color:#fcd34d">⚠️ ${esc(fWatch)}</div>` : ""}
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:7px">
            ${cmp ? `<button type="button" class="btn btn-sm" onclick="mobGsToggleCmp('${esc(f.id)}')">📊 ${esc(cmpOpen ? tr("Ukryj porównanie", "Hide comparison") : tr(`vs Bambu (${diffs})`, `vs Bambu (${diffs})`))}</button>` : ""}
            ${ms.online ? `<button type="button" class="btn btn-p btn-sm" onclick="mobGsInstallFil('${esc(f.id)}')">📥 ${esc(tr("Zainstaluj na PC", "Install on PC"))}</button>` : ""}
          </div>
          ${cmpOpen && cmp ? renderMobOfficialCompare(cmp) : ""}
        </div>`;
      }).join("") || `<div class="card"><div class="muted">${esc(tr("Brak wyników.", "No matches."))}</div></div>`);
    }
    const allN = (c.process_profiles || []).filter((p) => p.nozzle === ms.nozzle);
    const items = allN.filter((p) => (ms.height === "Wszystkie" || p.height === ms.height) && (!q || `${p.bambu_name} ${p.parent_name || ""} ${p.desc} ${p.desc_en || ""} ${p.watch_out} ${p.watch_out_en || ""}`.toLowerCase().includes(q)));
    return items.map((p) => {
      const ov = p.process_ov || {};
      const hasAntiKnock = ov.support_style === "tree_strong" && String(ov.tree_support_wall_count || "") === "2" && String(ov.reduce_crossing_wall || "") === "1";
      const meta = [ov.layer_height ? `H:${ov.layer_height}` : "", ov.wall_loops ? `${tr("Ściany", "Walls")}:${ov.wall_loops}` : "", ov.sparse_infill_density ? `Infill:${ov.sparse_infill_density}` : ""].filter(Boolean).join(" · ");
      const pDesc = pickText(p, "desc");
      const pWatch = pickText(p, "watch_out");
      const cmp = p.official_compare;
      const cmpOpen = ms.expandedCompareId === p.id;
      const diffs = cmp ? cmp.changed_count : 0;
      return `<div class="card" style="margin-bottom:8px">
        <div class="row" style="gap:6px;align-items:flex-start;flex-wrap:wrap">
          <strong style="font-size:0.82rem;flex:1;min-width:140px">${esc(p.bambu_name.replace(/@BBL.*$/, "").trim())}</strong>
          ${hasAntiKnock ? `<span class="badge ok" title="${esc(tr("Wbudowana pełnopredkościowa ochrona podpór drzewiastych (Tree Strong, 2 ściany, Brim, bezkolizyjne wypełnienie)", "Built-in full-speed Tree Support Anti-Knock (Tree Strong, 2 walls, Brim, non-crossing infill)"))}">🌲 Anti-Knock</span>` : ""}
          <span class="badge info">${esc(p.height)}</span>
        </div>
        <div class="muted" style="font-size:0.74rem;margin-top:3px">${esc(pDesc)}</div>
        ${meta ? `<div class="muted" style="font-size:0.71rem;margin-top:3px"><b>${esc(meta)}</b></div>` : ""}
        ${pWatch ? `<div style="margin-top:4px;font-size:0.71rem;color:#fcd34d">⚠️ ${esc(pWatch)}</div>` : ""}
        <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:7px">
          ${cmp ? `<button type="button" class="btn btn-sm" onclick="mobGsToggleCmp('${esc(p.id)}')">📊 ${esc(cmpOpen ? tr("Ukryj porównanie", "Hide comparison") : tr(`vs Bambu (${diffs})`, `vs Bambu (${diffs})`))}</button>` : ""}
          ${ms.online ? `<button type="button" class="btn btn-sm btn-p" onclick="mobGsInstallProc('${esc(p.id)}')">📥 ${esc(tr("Zainstaluj na PC", "Install on PC"))}</button>` : ""}
        </div>
        ${cmpOpen && cmp ? renderMobOfficialCompare(cmp) : ""}
      </div>`;
    }).join("") || `<div class="card"><div class="muted">${esc(tr("Brak wyników.", "No matches."))}</div></div>`;
  }


  // --- SUBVIEW 3: 100% OFFLINE M1006 MELODIES JUKEBOX ---
  function renderMobMelodies(body) {
    const mels = ms.catalog.melodies || [];
    const cur = mels.find((m) => m.key === ms.melodyKey) || mels[0];
    const gcode = cur ? buildM1006Offline(cur.notes, ms.melodyVol) : "";
    body.innerHTML = `
      <div class="card">
        <div class="row" style="margin-bottom:10px;gap:8px;align-items:center">
          <strong style="font-size:0.88rem;flex:1;min-width:0">🎵 ${esc(tr("Jukebox Melodii M1006", "M1006 Melody Jukebox"))}</strong>
          <div style="display:flex;gap:6px;flex-shrink:0">
            <button type="button" class="btn btn-p btn-sm" onclick="mobGsPlayMelody('${esc(cur ? cur.key : "")}')">▶ ${esc(tr("Graj", "Play"))}</button>
            <button type="button" class="btn btn-sm" onclick="mobGsStopMelody()">⏹ Stop</button>
          </div>
        </div>
        <div class="mob-gs-chips" style="margin-bottom:8px">
          ${mels.map((m) => `<button type="button" class="mob-gs-chip ${m.key === ms.melodyKey ? "act" : ""}" onclick="mobGsSelMel('${esc(m.key)}')">${esc(m.icon)} ${esc(pickText(m, "label"))}</button>`).join("")}
        </div>
        ${cur ? `<div class="muted" style="font-size:0.75rem;margin-bottom:8px">${esc(pickText(cur, "desc"))}</div>` : ""}
        <label style="display:block;font-size:0.76rem;margin-bottom:8px">
          ${esc(tr("Głośność", "Volume"))}: <b id="mob-gs-vol-lbl">${ms.melodyVol}%</b>
          <input type="range" min="10" max="100" step="5" value="${ms.melodyVol}" style="width:100%" oninput="mobGsSetMelVol(Number(this.value))" />
        </label>
        <textarea id="mob-gs-mel-ta" class="inp" readonly style="min-height:140px;font-family:monospace;font-size:0.72rem">${esc(gcode)}</textarea>
        <button type="button" class="btn btn-c btn-lg" style="width:100%;margin-top:8px" onclick="mobGsCopyMel()">📋 ${esc(tr("Kopiuj blok M1006", "Copy M1006 Block"))}</button>
      </div>
    `;
  }
  window.mobGsSelMel = function (k) { ms.melodyKey = k; renderMobGcodeStudio(); };
  window.mobGsSetMelVol = function (v) {
    ms.melodyVol = v;
    const lbl = document.getElementById("mob-gs-vol-lbl");
    if (lbl) lbl.textContent = `${v}%`;
    const cur = (ms.catalog.melodies || []).find((m) => m.key === ms.melodyKey);
    const ta = document.getElementById("mob-gs-mel-ta");
    if (cur && ta) ta.value = buildM1006Offline(cur.notes, v);
  };
  window.mobGsCopyMel = async function () {
    const ta = document.getElementById("mob-gs-mel-ta");
    if (!ta) return;
    let copied = false;
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try {
        await navigator.clipboard.writeText(ta.value);
        copied = true;
      } catch (_) {}
    }
    if (!copied) {
      try {
        ta.focus();
        ta.select();
        copied = document.execCommand("copy");
      } catch (_) {}
    }
    mobToast(
      copied
        ? tr("Skopiowano G-code M1006!", "Copied M1006 G-code!")
        : tr("Nie udało się skopiować — zaznacz tekst ręcznie.", "Copy failed — select text manually."),
      !copied
    );
  };

  // --- SUBVIEW 4: G-CODE WIZARD (ONLINE PC + 100% CLICKABLE OFFLINE DRAFT & PREVIEW) ---
  function getMobWizOverrides() {
    if (!ms.wizManualEdit || !ms.wizOverrides) return null;
    const out = {};
    Object.keys(ms.wizOverrides).forEach((k) => {
      if (typeof ms.wizOverrides[k] === "string") out[k] = ms.wizOverrides[k];
    });
    return Object.keys(out).length ? out : null;
  }

  function findMobMelodyByLabelOrKey(val) {
    const mels = ms.catalog?.melodies || [];
    return mels.find((m) => m.label === val || m.key === val || `${m.icon} ${m.label}` === val) || null;
  }

  function mobDetectPrinterEnvelope(basePrinter) {
    const bp = String(basePrinter || "").toLowerCase().trim();
    if (bp.includes("h2")) {
      return { label: "H2D 350x320x325", isCorexy: true, hasAux: true, hasChamber: true, unknown: false, maxZ: 325, bedMin: 15, bedMaxX: 335, bedMaxY: 305, centerX: 175, centerY: 160, parkX: 175, parkY: 322 };
    }
    if (bp.includes("p1p")) {
      return { label: "P1P 256x256x250", isCorexy: true, hasAux: false, hasChamber: false, unknown: false, maxZ: 250, bedMin: 15, bedMaxX: 241, bedMaxY: 241, centerX: 128, centerY: 128, parkX: 128, parkY: 250 };
    }
    if (bp.includes("x1") || bp.includes("p1") || bp.includes("p2")) {
      return { label: "CoreXY 256x256x250", isCorexy: true, hasAux: true, hasChamber: true, unknown: false, maxZ: 250, bedMin: 15, bedMaxX: 241, bedMaxY: 241, centerX: 128, centerY: 128, parkX: 128, parkY: 250 };
    }
    const isMini = bp.includes("mini") || bp.includes("a1m");
    if (bp.includes("a1") && !isMini) {
      return { label: "A1 256mm", isCorexy: false, hasAux: false, hasChamber: false, unknown: false, maxZ: 256, bedMin: 15, bedMaxX: 241, bedMaxY: 241, centerX: 128, centerY: 128, parkX: -48, parkY: 250 };
    }
    if (bp && !isMini) {
      const m = bp.match(/\b(\d{3})\b/);
      const dim = m ? Math.max(256, Math.min(400, Number(m[1]))) : 300;
      const bmax = Math.max(200, dim - 15);
      return { label: `CoreXY ${dim}mm`, isCorexy: true, hasAux: false, hasChamber: false, unknown: true, maxZ: dim, bedMin: 15, bedMaxX: bmax, bedMaxY: bmax, centerX: Math.round(dim / 2), centerY: Math.round(dim / 2), parkX: Math.round(dim / 2), parkY: Math.min(dim, bmax + 5) };
    }
    return { label: "A1 mini 180mm", isCorexy: false, hasAux: false, hasChamber: false, unknown: false, maxZ: 180, bedMin: 15, bedMaxX: 165, bedMaxY: 165, centerX: 90, centerY: 90, parkX: -13, parkY: 180 };
  }

  function buildMobOfflineWizPreview(cfg) {
    const c = cfg || {};
    const startMel = findMobMelodyByLabelOrKey(c.start_melody);
    const endMel = findMobMelodyByLabelOrKey(c.end_melody);
    const env = mobDetectPrinterEnvelope(c.base_printer || "Bambu Lab A1 mini 0.4 nozzle");

    const startLines = [
      `; ===== SpoolPilot Offline Preview (${c.base_printer || "Bambu Lab A1 mini 0.4 nozzle"}) =====`,
      `; Profile: ${c.profile_name || "Custom Start"}`,
      `; Build Plate: ${c.build_plate || "Textured PEI Plate"} | Plate QR: ${c.plate_detect !== false ? "ON" : "OFF"}`,
      `; AMS Load: ${c.ams_load ? "ON" : "OFF"} | Flush: ${c.flush_amount || "25 mm (Poop Saver)"}`,
      `; Parallel Preheat: ${c.parallel_preheat ? "ON" : "OFF"} | ABL: ${c.abl_mode || "checkbox"} | Flow Cal: ${c.flow_cal_mode || "skip"}`,
      `; Vibration Test: ${c.vibration_sweep ? "ON" : "SKIP"} | Nozzle Wipe: ${c.nozzle_wipe ? "ON" : "SKIP"} | Prime: ${c.prime_line || "short"}`,
      `; Clump Detect: ${c.clump_detect ? "ON" : "OFF"} | Tangle: ${c.tangle_detect ? "ON" : "OFF"} | Noise Cancel: ${c.motor_noise_cancel ? "ON" : "OFF"}`,
      `; PEI Z-Offset: ${c.pei_z_offset || "-0.02"} mm | Z-Hop: ${c.z_hop_height || "factory"} (${c.z_hop_type || "factory"})`,
      "",
      "G28 ; Home axes",
    ];
    if (c.start_sound === false || c.start_melody === "Cisza (Mute)") {
      startLines.push("; Start melody muted (M1006 skipped)");
    } else if (startMel) {
      startLines.push(`; Start melody: ${startMel.label} (${c.start_melody_volume || 100}%)`);
      startLines.push(buildM1006Offline(startMel.notes, c.start_melody_volume || 100).trim());
    } else {
      startLines.push("; Factory Bambu start chime");
    }
    if (c.prime_line === "short") startLines.push("G1 X18 Y5 Z0.3 F1200 ; Short prime line");
    else if (c.prime_line === "none") startLines.push("; Skipped prime line");
    startLines.push(`; Note: Full factory Bambu Studio template merge runs on PC.`);

    const maxZ = env.maxZ;
    const safeCeil = maxZ - 5;
    const parkX = env.parkX;
    const parkY = env.parkY;
    const coolMode = String(c.wait_bed_cool_temp || "39");
    const defaultSecMap = { "90s": 90, "45": 165, "42": 220, "39": 300, "35": 420 };
    const coolSec = c.wait_bed_cool
      ? (Number(c.wait_bed_cool_sec || 0) > 0 ? Number(c.wait_bed_cool_sec) : (defaultSecMap[coolMode] || 300))
      : (c.slow_anneal_cooldown ? 180 : 0);
    const coolTargetC = Math.max(20, Math.min(65, Math.round(Number(c.cool_target_temp || 35))));
    const isHybrid = !!(c.wait_bed_cool && c.cool_park_center);
    const anyCool = !!(c.wait_bed_cool || c.slow_anneal_cooldown || c.cool_park_center);

    const auxOn = env.hasAux ? "M106 P2 S255\n" : "";
    const chmOn = env.hasChamber ? "M106 P3 S255\n" : "";
    const auxOff = env.hasAux ? "M106 P2 S0\n" : "";
    const chmOff = env.hasChamber ? "M106 P3 S0\n" : "";
    const tallCorexyFans = (env.isCorexy && (env.hasAux || env.hasChamber))
      ? `; (Preset) MQTT_COOL_COREXY_AUX_ONLY\nM106 P1 S0\n${auxOn}${chmOn}G4 S${coolSec || 180}\n${auxOff}${chmOff}`
      : `; (Preset) MQTT_COOL_PASSIVE_TALL\nM106 P1 S0 ; passive cooldown`;

    const endLines = [
      `; ===== SpoolPilot Offline End Preview (${env.label}) =====`,
      `; Anti-Ooze Clean Tip: ${c.anti_ooze_tip ? "ON (-4.8mm safe retract + M104 S0 + 6s fan freeze)" : "OFF"}`,
      `; AMS Unload: ${c.ams_unload_end !== false ? "ON" : "OFF"} | End Bed: ${anyCool ? "off (overridden by cooling)" : (c.end_bed_mode || "off")}`,
      `; Active Cooling: ${isHybrid ? `HYBRID DUAL-MODE (${coolSec}s timed + LAN MQTT <=${coolTargetC}C)` : (c.cool_park_center ? `LIVE LAN MQTT (target <=${coolTargetC}C @ +10mm)` : (c.wait_bed_cool ? `${coolMode} (${coolSec}s @ +10mm, guard <=${safeCeil}mm)` : "OFF"))} | Anti-Warp 55C: ${c.slow_anneal_cooldown ? "ON (2 min)" : "OFF"}`,
      `; Auto-Eject: ${c.auto_eject ? (env.isCorexy ? "BLOCKED (CoreXY)" : "ON (height/by-object/all-PLA guarded)") : "OFF"}`,
      "",
    ];
    if (c.ams_unload_end === false) endLines.push("; AMS unload end disabled");
    if (c.anti_ooze_tip) endLines.push("; (Preset) Anti-Ooze Clean Tip\nG92 E0\nG1 E-1.8 F3600 ; Snap retract before lift\nM83\nG1 E-3.0 F600 ; Safe pressure-relief retract (-4.8mm total, NO M109 S140)\nM104 S0\nM106 P1 S255\nM400 P6000\nM106 P1 S0");
    if (!anyCool && c.end_bed_mode === "warm_55") endLines.push("M140 S55 ; Keep bed warm 55C");
    else if (!anyCool && c.end_bed_mode === "warm_70") endLines.push("M140 S70 ; Keep bed warm 70C");
    else endLines.push("M140 S0 ; Bed heater off");
    endLines.push("M104 S0 ; Nozzle heater off");
    if (c.slow_anneal_cooldown) {
      endLines.push("M106 P1 S0 ; Fan off during 55C anti-warp hold\nM140 S55\nG4 S120 ; 2 min stress relief\nM140 S0");
    }
    if (c.cool_park_center && !isHybrid) {
      endLines.push(
        `; SPOOLPILOT_COOL_TARGET=${coolTargetC}`,
        `{if max_layer_z <= ${safeCeil}.0 && print_sequence != "by object"}`,
        `G90\nG1 Z{min(max_layer_z + 15.0, ${maxZ}.0)} F1200 ; Lift Z FIRST (+15mm)`,
        `G1 X{max(${env.bedMin}.0, min(${env.bedMaxX}.0, first_layer_center_no_wipe_tower[0]))} Y{max(${env.bedMin}.0, min(${env.bedMaxY}.0, first_layer_center_no_wipe_tower[1]))} F6000 ; Center over model`,
        `G1 Z{min(max_layer_z + 10.0, ${maxZ}.0)} F1200 ; Hover +10mm — SpoolPilot LAN MQTT sweeps fan 100% until <=${coolTargetC}C`,
        `M106 P1 S255\n${auxOn}${chmOn}`.trimEnd(),
        `{else}`,
        `G90\n${env.unknown ? "G91\nG1 Z15 F1200\nG90" : `G1 Z${maxZ} F1200 ; Tall/by-object: lift Z FIRST`}\nG1 X${parkX} F6000\nG1 X${parkX} Y${parkY} F6000\n${(env.isCorexy && (env.hasAux || env.hasChamber)) ? `M106 P1 S0\n${auxOn}${chmOn}`.trimEnd() : "M106 P1 S0"}`,
        `{endif}`
      );
    } else if (coolSec > 0) {
      endLines.push(
        `; (Preset) Unified Post-Print Cooling`,
        `{if max_layer_z <= ${safeCeil}.0 && print_sequence != "by object"}`,
        `G90\nG1 Z{min(max_layer_z + 15.0, ${maxZ}.0)} F1200 ; Lift Z FIRST (+15mm)`,
        `G1 X{max(${env.bedMin}.0, min(${env.bedMaxX}.0, first_layer_center_no_wipe_tower[0]))} Y{max(${env.bedMin}.0, min(${env.bedMaxY}.0, first_layer_center_no_wipe_tower[1]))} F6000`,
        `G1 Z{min(max_layer_z + 10.0, ${maxZ}.0)} F1200 ; Hover +10mm (1cm) strong airflow`,
        `M106 P1 S255\n${auxOn}${chmOn}G4 S${coolSec}\nM106 P1 S0\n${auxOff}${chmOff}`.trimEnd(),
        `G1 Z{min(max_layer_z + 80.0, ${maxZ}.0)} F1200 ; Lift Z FIRST before parking\nG1 X${parkX} Y${parkY} F6000`,
        `{else}`,
        `G90\n${env.unknown ? "G91\nG1 Z15 F1200\nG90" : `G1 Z${maxZ} F1200 ; Tall/by-object: lift Z FIRST to full ceiling!`}\nG1 X${parkX} F6000\nG1 X${parkX} Y${parkY} F6000\n${tallCorexyFans.trimEnd()}`,
        `{endif}`
      );
      if (isHybrid) {
        endLines.push(
          `; (Preset) Hybrid Dual-Mode Bed Cooling (G-code Cloud-Safe + Live LAN MQTT) TARGET=${coolTargetC}`,
          `{if max_layer_z <= ${safeCeil}.0 && print_sequence != "by object"}`,
          `; (Preset) MQTT_COOL_SWEEP_SAFE XMID={max(${env.bedMin}.0, min(${env.bedMaxX}.0, first_layer_center_no_wipe_tower[0]))} YMID={max(${env.bedMin}.0, min(${env.bedMaxY}.0, first_layer_center_no_wipe_tower[1]))} PARKX=${parkX} PARKY=${parkY} TARGET=${coolTargetC}`,
          `{else}`,
          `${(env.isCorexy && (env.hasAux || env.hasChamber)) ? "; (Preset) MQTT_COOL_COREXY_AUX_ONLY" : "; (Preset) MQTT_COOL_PASSIVE_TALL"} TARGET=${coolTargetC}`,
          `{endif}`
        );
      }
    }
    const ejectActive = Boolean(c.auto_eject && !env.isCorexy);
    if (c.present_print && !c.cool_park_center && !c.end_showcase_pose && !ejectActive) {
      endLines.push(`G1 X${parkX} F6000 ; Safe off-bed clearance\nG1 X${parkX} Y${parkY} F6000 ; Present print`);
    }
    if (c.end_showcase_pose && !c.cool_park_center && !ejectActive) {
      endLines.push(`; (Preset) Photo / Camera Showcase Pose\nG90\nG1 X${parkX} F6000\nG1 X${parkX} Y${parkY} F6000\nM960 S5 P1`);
    }
    if (c.end_lamp_blink) {
      endLines.push("; (Preset) Visual LED blink completion alert\nM400\nM960 S5 P0\nM400 P450\nM960 S5 P1");
    }
    if (ejectActive) {
      const bedMaxX = env.bedMaxX;
      const bedMaxY = env.bedMaxY;
      const backSafe = bedMaxY - 30;
      endLines.push(
        `{if max_layer_z < 120.0 && print_sequence != "by object" && curr_bed_type == "Textured PEI Plate" && filament_type[initial_no_support_extruder] == "PLA" && filament_type[initial_extruder] == "PLA" && (first_layer_print_min[1] + first_layer_print_size[1]) <= ${backSafe}.0}`,
        `G90\nG1 Z{min(max_layer_z + 15.0, ${maxZ}.0)} F1200\nG1 X{max(15.0, min(${bedMaxX}.0, first_layer_center_no_wipe_tower[0]))} Y${bedMaxY} F6000`,
        `M17 S\nM17 Y0.3 ; Soft-torque 30% Y fuse (stalls gently if stuck!)\nG1 Z4 F600\nG1 Y5 F1200\nM400`,
        `G1 Z{min(max_layer_z + 20.0, ${maxZ}.0)} F1200 ; Lift Z FIRST\nM17 R\nG28 Y ; Re-home Y safely\nG1 X${parkX} Y${parkY} F6000`,
        `{endif}`
      );
    }
    if (c.end_sound === false || c.end_melody === "Cisza (Mute)") {
      endLines.push("; End melody muted");
    } else if (endMel) {
      endLines.push(`; End melody: ${endMel.label} (${c.end_melody_volume || 100}%)`);
      endLines.push(buildM1006Offline(endMel.notes, c.end_melody_volume || 100).trim());
    } else {
      endLines.push("; Factory Bambu finish chime");
    }

    const layerLines = [
      "; BEFORE_LAYER_CHANGE",
      "G92 E0",
      c.layer2_speed && c.layer2_speed !== "100%"
        ? `{if layer_num == 1}M220 S${String(c.layer2_speed).replace("%", "")} ; Layer 2 speed{endif}`
        : "; Speed 100% (factory)",
    ];
    const tlLines = c.clear_timelapse
      ? ["; Timelapse G-code cleared"]
      : ["; Factory Bambu Timelapse G-code (merged on PC)"];

    const flushStr = String(c.flush_amount || "");
    const flushSaved = flushStr.includes("10 mm") ? 0.72 : flushStr.includes("25 mm") ? 0.6 : flushStr.includes("50 mm") ? 0.4 : 0;
    const primeSaved = c.prime_line === "none" ? 0.3 : c.prime_line === "short" ? 0.15 : 0;
    const flowSaved = c.flow_cal_mode === "skip" ? 0.35 : 0;
    const estWasteSaved = Math.round((flushSaved + primeSaved + flowSaved) * 100) / 100;
    const flowCalStatus = c.flow_cal_mode === "skip" ? "disabled" : c.flow_cal_mode === "force" ? "forced" : "checkbox_no_retry";

    return {
      isOfflinePreview: true,
      est_waste_saved_g: estWasteSaved,
      flow_cal_status: flowCalStatus,
      nozzle_heat_ok: true,
      gcodes: {
        machine_start_gcode: startLines.join("\n"),
        machine_end_gcode: endLines.join("\n"),
        before_layer_change_gcode: layerLines.join("\n"),
        time_lapse_gcode: tlLines.join("\n"),
      },
    };
  }

  function loadMobLocalCustomTpls() {
    try {
      const raw = localStorage.getItem(LS_CUSTOM_TPLS);
      const parsed = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
    } catch (_) {
      return {};
    }
  }
  function saveMobLocalCustomTpls(obj) {
    try { localStorage.setItem(LS_CUSTOM_TPLS, JSON.stringify(obj || {})); } catch (_) {}
  }
  function getMobCustomWizTemplates() {
    const localTpls = loadMobLocalCustomTpls();
    const srvTpls = (ms.catalog && ms.catalog.custom_wizard_templates && typeof ms.catalog.custom_wizard_templates === "object")
      ? ms.catalog.custom_wizard_templates
      : {};
    return Object.assign({}, localTpls, srvTpls);
  }
  function getMobActivePrinterContext() {
    const st = typeof store !== "undefined" ? store : (window.store || {});
    const pr = st.printer || {};
    const slots = Array.isArray(st.slots) ? st.slots : [];
    const spools = Array.isArray(st.spools) ? st.spools : [];
    const spoolById = new Map(spools.map((s) => [Number(s.id), s]));
    const mounted = [];
    for (const sl of slots) {
      if (sl && sl.spool_id) {
        const sp = spoolById.get(Number(sl.spool_id));
        if (sp) mounted.push({ ams_id: Number(sl.ams_id), material: String(sp.material || "").toUpperCase(), brand: sp.brand || "" });
      }
    }
    const model = String(pr.printer_model || pr.model || pr.name || "").trim();
    const nozzle = String(pr.nozzle_diameter || pr.nozzle || "0.4").replace(/mm/i, "").trim() || "0.4";
    const hasAms = Boolean(pr.ams_type && String(pr.ams_type).toLowerCase() !== "none" && String(pr.ams_type).toLowerCase() !== "external");
    const mats = [...new Set(mounted.map((m) => m.material).filter(Boolean))];
    return { model, nozzle, hasAms, mounted, mats };
  }

  async function mobGsRefreshWizard() {
    if (!ms.wizCfg) return;
    if (!ms.online) {
      ms.wizPreview = buildMobOfflineWizPreview(ms.wizCfg);
      if (ms.subView === "wizard") renderMobGcodeStudio();
      return;
    }
    const seq = ++ms.wizSeq;
    try {
      const res = await apiPc("/api/gcode-studio/wizard/preview", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ config: ms.wizCfg }),
      });
      if (seq !== ms.wizSeq) return;
      ms.wizPreview = res;
      if (ms.subView === "wizard") renderMobGcodeStudio();
    } catch (err) {
      if (seq !== ms.wizSeq) return;
      ms.wizPreview = buildMobOfflineWizPreview(ms.wizCfg);
      if (ms.subView === "wizard") renderMobGcodeStudio();
      mobToast(err.message, true);
    }
  }

  function renderMobWizard(body) {
    const c = ms.catalog;
    const cfg = ms.wizCfg || loadMobWizDraft(c.wizard_default || {});
    ms.wizCfg = cfg;
    const tpls = Object.keys(c.wizard_templates || {});
    const customTpls = getMobCustomWizTemplates();
    const customTplNames = Object.keys(customTpls);
    const pv = ms.wizPreview || (!ms.online ? buildMobOfflineWizPreview(cfg) : null);
    const hasManual = ms.wizManualEdit && typeof ms.wizOverrides[ms.wizCodeTab] === "string";
    const gcodeTxt = hasManual ? ms.wizOverrides[ms.wizCodeTab] : (pv ? (pv.gcodes || pv)[ms.wizCodeTab] || "" : "");

    const effMgr = getEffectiveMgrData();
    const userPrinters = (effMgr.profiles && effMgr.profiles.machine && effMgr.profiles.machine.length)
      ? effMgr.profiles.machine.map((p) => ({ name: p.name, path: p.path }))
      : (c.user_printer_profiles || []);

    const rawPrinters = c.available_printers || c.base_printers;
    const printers = Array.isArray(rawPrinters) && rawPrinters.length
      ? rawPrinters.slice()
      : DEFAULT_BASE_PRINTERS.slice();
    if (cfg.base_printer && !printers.includes(cfg.base_printer)) printers.unshift(cfg.base_printer);

    const plates = [
      "Textured PEI Plate (Teksturowana)",
      "Smooth PEI / High Temp Plate (Gładka)",
      "Bambu Cool Plate SuperTack",
      "Bambu Cool Plate",
      "Zamiennik PEO / PEY / Holo (Bez QR)",
    ];
    if (cfg.build_plate && !plates.includes(cfg.build_plate)) plates.unshift(cfg.build_plate);

    const melOpts = Array.isArray(c.wizard_melody_options) && c.wizard_melody_options.length
      ? c.wizard_melody_options.slice()
      : ["Cisza (Mute)", "Fabryczna Bambu", ...(c.melodies || []).map((m) => m.label)];
    if (cfg.start_melody && !melOpts.includes(cfg.start_melody)) melOpts.push(cfg.start_melody);
    if (cfg.end_melody && !melOpts.includes(cfg.end_melody)) melOpts.push(cfg.end_melody);

    const optHtml = (arr, cur, field) => arr.map((v) => `<option value="${esc(v)}" ${cur === v ? "selected" : ""}>${esc(field ? wizOptLabel(field, v) : trLabel(v))}</option>`).join("");
    const startMelObj = findMobMelodyByLabelOrKey(cfg.start_melody);
    const endMelObj = findMobMelodyByLabelOrKey(cfg.end_melody);
    const mobChk = (key, title, desc) => `
      <label class="mob-gs-chk">
        <input type="checkbox" ${cfg[key] ? "checked" : ""} onchange="mobGsWizSet('${key}', this.checked, true)" />
        <span class="mob-gs-chk-body">
          <span class="mob-gs-chk-title">${esc(title)}</span>
          <span class="mob-gs-chk-desc">${esc(desc)}</span>
        </span>
      </label>`;

    const pCtx = getMobActivePrinterContext();
    const hasPetg = pCtx.mats.some((m) => m.includes("PETG"));
    const hasTpu = pCtx.mats.some((m) => m.includes("TPU"));
    const coolActive = Boolean(cfg.wait_bed_cool || cfg.slow_anneal_cooldown);
    const flowSt = pv ? String(pv.flow_cal_status || "") : "";
    const flowBadge = flowSt === "disabled"
      ? `<span class="badge">⚡ Flow Cal: ${esc(tr("Pominięty", "Skipped"))}</span>`
      : flowSt === "forced"
        ? `<span class="badge warn">🧪 Flow Cal: ${esc(tr("Wymuszony (1×)", "Forced (1×)"))}</span>`
        : (flowSt === "checkbox" || flowSt === "checkbox_no_retry")
          ? `<span class="badge">✅ Flow Cal: ${esc(tr("Checkbox (1× bez retry)", "Checkbox (1× no retry)"))}</span>`
          : "";
    const wasteG = pv ? Number(pv.est_waste_saved_g || 0) : 0;
    const safetyWarns = (pv && Array.isArray(pv.safety_warnings)) ? pv.safety_warnings : [];
    const safetyWarnHtml = safetyWarns.length
      ? `<div style="margin:6px 0;padding:6px 8px;border-radius:8px;background:rgba(251,191,36,0.12);border:1px solid rgba(251,191,36,0.35);font-size:0.72rem;line-height:1.35">${safetyWarns.map((w) => `⚠️ ${esc(mobGsTranslateNotice(w))}`).join("<br>")}</div>`
      : "";
    const origKeyMap = {
      machine_start_gcode: "orig_start",
      machine_end_gcode: "orig_end",
      time_lapse_gcode: "orig_tl",
      before_layer_change_gcode: "orig_before_layer",
    };
    const pvOrigText = pv
      ? ((pv.original && pv.original[ms.wizCodeTab]) || pv[origKeyMap[ms.wizCodeTab]] || "")
      : "";

    const applyRes = ms.wizApplyRes;
    const applyResHtml = applyRes
      ? (() => {
          const xray = applyRes.safety_after || {};
          const grade = xray.grade || "PASS";
          const gradeCls = grade === "PASS" ? "" : (grade === "WARN" ? "warn" : "off");
          const diffLines = Array.isArray(applyRes.diff_lines) ? applyRes.diff_lines : [];
          const chCnt = Array.isArray(applyRes.changes) ? applyRes.changes.length : 0;
          const outName = applyRes.output_filename || "patched.3mf";
          return `
            <div style="margin-top:8px;padding:8px;border-radius:10px;background:rgba(0,174,66,0.08);border:1px solid rgba(0,174,66,0.3)">
              <div class="row" style="gap:6px;align-items:center;margin-bottom:6px;flex-wrap:wrap">
                <strong style="font-size:0.78rem">${esc(applyRes.dry_run ? tr("🔍 Wynik Dry-Run (plik niezmieniony)", "🔍 Dry-Run Result (file unchanged)") : ("✅ " + outName))}</strong>
                <span class="badge ${gradeCls}">X-Ray: ${esc(grade)} (${Number(xray.fails || 0)}F / ${Number(xray.warns || 0)}W)</span>
                ${applyRes.file_kind ? `<span class="badge">${esc(String(applyRes.file_kind).toUpperCase())}</span>` : ""}
              </div>
              <div class="muted" style="font-size:0.72rem;margin-bottom:6px">${esc(tr(`Zastosowanych zmian: ${chCnt}${applyRes.saved_sec ? " • ~" + applyRes.saved_sec + " s szybciej" : ""}`, `Changes applied: ${chCnt}${applyRes.saved_sec ? " • ~" + applyRes.saved_sec + " s faster" : ""}`))}</div>
              ${
                diffLines.length
                  ? `<pre style="max-height:140px;overflow:auto;font-size:0.65rem;line-height:1.35;background:rgba(0,0,0,0.35);padding:6px;border-radius:7px;margin:0 0 6px 0;white-space:pre-wrap">${esc(diffLines.slice(0, 45).join("\n"))}</pre>`
                  : ""
              }
              ${
                !applyRes.dry_run && applyRes.download_url
                  ? `<div class="row" style="gap:6px">
                      <button type="button" class="btn btn-p btn-sm" style="flex:1" onclick="mobGsDownloadFile(${esc(JSON.stringify(applyRes.download_url))}, ${esc(JSON.stringify(outName))}, false)">⬇️ ${esc(tr("Pobierz", "Download"))}</button>
                      <button type="button" class="btn btn-sm" style="flex:1" onclick="mobGsDownloadFile(${esc(JSON.stringify(applyRes.download_url))}, ${esc(JSON.stringify(outName))}, true)">📤 ${esc(tr("Udostępnij", "Share"))}</button>
                    </div>`
                  : ""
              }
            </div>`;
        })()
      : "";

    body.innerHTML = `
      ${
        !ms.online
          ? `<div class="mob-gs-offline-note">📴 ${esc(tr("Tryb offline — możesz przeklikać wszystkie szablony, własne konfiguracje i edytor G-code. Zapis na PC i aplikowanie do plików .3mf/.gcode zadziała po powrocie do sieci.", "Offline mode — browse all templates, custom configs & G-code editor freely. PC save & .3mf/.gcode patching activate when reconnected."))}</div>`
          : ""
      }

      <div id="mob-wiz-smart-preflight" class="card" style="border-color:rgba(56,189,248,0.35)">
        <div class="row" style="gap:6px;align-items:center;margin-bottom:6px">
          <strong style="font-size:0.82rem;flex:1">🧭 ${esc(tr("Smart Preflight (Aktywna drukarka)", "Smart Preflight (Active Printer)"))}</strong>
          ${pCtx.model ? `<span class="badge">${esc(pCtx.model)}</span>` : ""}
        </div>
        <div class="muted" style="font-size:0.72rem;margin-bottom:7px">
          ${esc(pCtx.model
            ? tr(`Dysza ${pCtx.nozzle} mm • ${pCtx.hasAms ? "AMS aktywny" : "Szpula zewnętrzna"}${pCtx.mats.length ? " • Materiały: " + pCtx.mats.join(", ") : ""}`, `Nozzle ${pCtx.nozzle} mm • ${pCtx.hasAms ? "AMS active" : "External spool"}${pCtx.mats.length ? " • Materials: " + pCtx.mats.join(", ") : ""}`)
            : tr("Dopasuj bazową drukarkę i tryb AMS/materiału 1 kliknięciem.", "Match base printer, AMS & material mode in 1 tap."))}
        </div>
        <div class="mob-gs-chips">
          <button type="button" class="mob-gs-chip act" onclick="mobGsWizSyncFromActivePrinter()">🎯 ${esc(tr("Dopasuj do drukarki", "Match Active Printer"))}</button>
          ${hasPetg ? `<button type="button" class="mob-gs-chip" onclick="mobGsWizQuickMaterial('PETG')">🌀 ${esc(tr("Tryb PETG Safe", "PETG Safe Mode"))}</button>` : ""}
          ${hasTpu ? `<button type="button" class="mob-gs-chip" onclick="mobGsWizQuickMaterial('TPU')">🫧 ${esc(tr("Tryb TPU Zewn.", "TPU External Mode"))}</button>` : ""}
        </div>
      </div>

      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">📂 ${esc(ms.online ? tr("Wczytaj istniejący profil drukarki z PC", "Load Existing PC Printer Profile") : effMgr.isCached ? tr("Wczytaj zapisany profil drukarki (kopia z PC)", "Load Saved Printer Profile (PC Cache)") : tr("Wczytaj przykładowy profil drukarki (podgląd offline)", "Load Sample Printer Profile (Offline Preview)"))}</strong>
        <div class="row" style="gap:6px;margin-bottom:${ms.wizEditingPath ? "8px" : "0"}">
          <select id="mob-wiz-load-sel" class="inp" style="flex:1;min-width:0;margin:0">
            <option value="">— ${esc(tr(`Wybierz profil (${userPrinters.length})`, `Select profile (${userPrinters.length})`))} —</option>
            ${userPrinters.map((up) => `<option value="${esc(up.path)}" ${ms.wizEditingPath === up.path ? "selected" : ""}>${esc(up.name)}</option>`).join("")}
          </select>
          <button type="button" class="btn btn-sm" onclick="mobGsWizLoadSel()">📂 ${esc(tr("Edytuj", "Edit"))}</button>
        </div>
        ${
          ms.wizEditingPath
            ? `<div style="padding:7px 9px;border-radius:8px;background:rgba(0,174,66,0.12);border:1px solid rgba(0,174,66,0.36);font-size:0.75rem">
                <div class="row" style="gap:6px;align-items:center">
                  <div style="flex:1;min-width:0"><strong>✏️ ${esc(tr("Edycja w miejscu", "Editing in-place"))}:</strong> ${esc(ms.wizEditingName || cfg.profile_name)}</div>
                  <button type="button" class="btn btn-sm" onclick="mobGsWizNew()">🆕</button>
                </div>
              </div>`
            : ""
        }
      </div>

      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">🧙 ${esc(tr("Kreator Stałego G-code", "Permanent G-code Wizard"))}</strong>
        <div class="mob-gs-chips" style="margin-bottom:8px">
          ${tpls.map((t) => `<button type="button" class="mob-gs-chip" onclick="mobGsWizTpl(${esc(JSON.stringify(t))})">${esc(trLabel(t))}</button>`).join("")}
        </div>

        <div id="mob-wiz-custom-tpls" style="margin-bottom:10px;padding:7px 9px;border-radius:9px;background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.08)">
          <div class="row" style="gap:6px;align-items:center;margin-bottom:${customTplNames.length ? "6px" : "0"}">
            <span class="muted" style="font-size:0.72rem;font-weight:700;flex:1">⭐ ${esc(tr(`Moje Szablony (${customTplNames.length})`, `My Templates (${customTplNames.length})`))}</span>
            <button type="button" class="btn btn-sm" onclick="mobGsWizSaveCustomTemplate()">💾 ${esc(tr("Zapisz jako mój", "Save Current"))}</button>
          </div>
          ${
            customTplNames.length
              ? `<div class="mob-gs-chips">
                  ${customTplNames.map((nm) => `
                    <span style="display:inline-flex;align-items:center;gap:2px;flex-shrink:0">
                      <button type="button" class="mob-gs-chip" onclick="mobGsWizApplyCustomTemplate(${esc(JSON.stringify(nm))})">⭐ ${esc(nm)}</button>
                      <button type="button" class="btn btn-sm" style="padding:4px 7px;min-width:0" onclick="mobGsWizDeleteCustomTemplate(${esc(JSON.stringify(nm))})" title="${esc(tr("Usuń szablon", "Delete template"))}">🗑️</button>
                    </span>
                  `).join("")}
                </div>`
              : `<div class="muted" style="font-size:0.69rem;margin-top:4px">${esc(tr("Zapisz aktualną konfigurację jako własny szablon 1-klik.", "Save your current setup as a 1-tap personal template."))}</div>`
          }
        </div>

        <label class="mob-gs-field-lbl">${esc(tr("Drukarka bazowa (szablon startowy)", "Base Printer (factory template)"))}</label>
        <select class="inp" style="margin-bottom:8px" onchange="mobGsWizSet('base_printer', this.value, true)">
          ${optHtml(printers, cfg.base_printer)}
        </select>

        <label class="mob-gs-field-lbl">${esc(tr("Nazwa profilu w Bambu Studio", "Profile Name in Bambu Studio"))}</label>
        <input type="text" class="inp" value="${esc(cfg.profile_name || "")}" oninput="mobGsWizSet('profile_name', this.value)" style="margin-bottom:8px" placeholder="${esc(tr("Nazwa profilu", "Profile name"))}" />

        <label class="mob-gs-field-lbl">${esc(tr("Domyślna płyta robocza", "Default Build Plate"))}</label>
        <select class="inp" style="margin-bottom:8px" onchange="mobGsWizSet('build_plate', this.value, true)">
          ${optHtml(plates, cfg.build_plate)}
        </select>

        <label class="mob-gs-field-lbl">${esc(tr("Oczyszczanie dyszy na starcie (Flush)", "Startup Filament Purge (Flush)"))}</label>
        <select class="inp" style="margin-bottom:8px" onchange="mobGsWizSet('flush_amount', this.value, true)">
          ${optHtml(["100 mm (fabryczny)", "50 mm (połowa)", "25 mm (Poop Saver)", "10 mm (minimum)"], cfg.flush_amount, "flush_amount")}
        </select>

        <label class="mob-gs-field-lbl">${esc(tr("Linia rozruchowa z przodu stołu (Prime Line)", "Front Edge Prime Line"))}</label>
        <select class="inp" style="margin-bottom:8px" onchange="mobGsWizSet('prime_line', this.value, true)">
          ${optHtml(["factory", "short", "none"], cfg.prime_line, "prime_line")}
        </select>

        <label class="mob-gs-field-lbl">${esc(tr("Poziomowanie stołu przed drukiem (ABL)", "Auto Bed Leveling (ABL)"))}</label>
        <select class="inp" style="margin-bottom:8px" onchange="mobGsWizSet('abl_mode', this.value, true)">
          ${optHtml(["checkbox", "skip", "force"], cfg.abl_mode, "abl_mode")}
        </select>

        <label class="mob-gs-field-lbl">${esc(tr("Kalibracja przepływu / ciśnienia (Flow Cal)", "Flow Dynamics Calibration"))}</label>
        <select class="inp" style="margin-bottom:8px" onchange="mobGsWizSet('flow_cal_mode', this.value, true)">
          ${optHtml(["checkbox", "skip", "force"], cfg.flow_cal_mode, "flow_cal_mode")}
        </select>

        <label class="mob-gs-field-lbl">${esc(tr("Docisk 1. warstwy na PEI (Z-Offset)", "1st Layer Squish on PEI (Z-Offset)"))}</label>
        <select class="inp" style="margin-bottom:8px" onchange="mobGsWizSet('pei_z_offset', this.value, true)">
          ${optHtml(["-0.04", "-0.02", "0.00", "+0.02", "+0.04"], cfg.pei_z_offset, "pei_z_offset")}
        </select>

        <label class="mob-gs-field-lbl">${esc(tr("Prędkość druku od 2. warstwy", "Print Speed from Layer 2"))}</label>
        <select class="inp" style="margin-bottom:10px" onchange="mobGsWizSet('layer2_speed', this.value, true)">
          ${optHtml(["100%", "50%", "124%", "166%"], cfg.layer2_speed || "100%", "layer2_speed")}
        </select>

        <div class="mob-gs-field-lbl" style="font-weight:700;color:#eef4fb;margin-top:6px;margin-bottom:6px">🔼 ${esc(tr("Z-Hop & Unikanie kolizji dyszy (Ekstruder)", "Z-Hop & Nozzle Clearance (Extruder)"))}</div>
        <div class="mob-gs-chips" style="margin-bottom:8px">
          <button type="button" class="mob-gs-chip ${(cfg.z_hop_height || "factory") === "factory" && (cfg.z_hop_type || "factory") === "factory" ? "act" : ""}" onclick="mobGsWizZhopPreset('factory')">🛡️ ${esc(tr("Fabryczny", "Factory"))}</button>
          <button type="button" class="mob-gs-chip ${cfg.z_hop_height === "0.4" && cfg.z_hop_type === "Spiral Lift" ? "act" : ""}" onclick="mobGsWizZhopPreset('spiral_04')">🌀 ${esc(tr("PETG / Anty-nitka (0.4)", "PETG / Anti-String (0.4)"))}</button>
          <button type="button" class="mob-gs-chip ${cfg.z_hop_height === "0.4" && cfg.z_hop_type === "Slope Lift" ? "act" : ""}" onclick="mobGsWizZhopPreset('slope_04')">📐 ${esc(tr("PLA Silk / Szwy (0.4)", "PLA Silk / Seams (0.4)"))}</button>
          <button type="button" class="mob-gs-chip ${cfg.z_hop_height === "0.6" && cfg.z_hop_type === "Spiral Lift" ? "act" : ""}" onclick="mobGsWizZhopPreset('overhang_06')">🌊 ${esc(tr("Nawisy / Infill (0.6)", "Overhangs (0.6)"))}</button>
          <button type="button" class="mob-gs-chip ${cfg.z_hop_height === "0.8" && cfg.z_hop_type === "Normal Lift" ? "act" : ""}" onclick="mobGsWizZhopPreset('safe_08')">🏗️ ${esc(tr("Wysokie / Podpory (0.8)", "Tall / Supports (0.8)"))}</button>
          <button type="button" class="mob-gs-chip ${cfg.z_hop_height === "0.2" && cfg.z_hop_type === "Spiral Lift" ? "act" : ""}" onclick="mobGsWizZhopPreset('mini_02')">🔬 ${esc(tr("Miniatury / 0.2 mm", "Minis / 0.2 mm"))}</button>
          <button type="button" class="mob-gs-chip ${cfg.z_hop_height === "0" ? "act" : ""}" onclick="mobGsWizZhopPreset('off')">⬇️ ${esc(tr("Wyłączony (0 mm)", "Off (0 mm)"))}</button>
        </div>
        <div class="grid2" style="gap:6px;margin-bottom:6px">
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Wysokość Z-Hop", "Z-Hop Height"))}</label>
            <select class="inp" style="margin:0" onchange="mobGsWizSet('z_hop_height', this.value, true)">
              ${optHtml(["factory", "0", "0.2", "0.4", "0.6", "0.8", "1", "1.2"], String(cfg.z_hop_height ?? "factory"), "z_hop_height")}
            </select>
          </div>
          <div style="opacity:${String(cfg.z_hop_height ?? "factory") === "0" ? "0.5" : "1"}">
            <label class="mob-gs-field-lbl">${esc(tr("Typ Z-Hop", "Z-Hop Type"))}</label>
            <select class="inp" style="margin:0" ${String(cfg.z_hop_height ?? "factory") === "0" ? "disabled" : ""} onchange="mobGsWizSet('z_hop_type', this.value, true)">
              ${optHtml(["factory", "Auto Lift", "Spiral Lift", "Slope Lift", "Normal Lift"], String(cfg.z_hop_type ?? "factory"), "z_hop_type")}
            </select>
          </div>
          <div style="opacity:${String(cfg.z_hop_height ?? "factory") === "0" ? "0.5" : "1"}">
            <label class="mob-gs-field-lbl">${esc(tr("Podnoś Z powyżej", "Only Lift Above"))}</label>
            <select class="inp" style="margin:0" ${String(cfg.z_hop_height ?? "factory") === "0" ? "disabled" : ""} onchange="mobGsWizSet('z_hop_above', this.value, true)">
              ${optHtml(["0", "0.16", "0.2", "0.4", "0.6", "1"], String(cfg.z_hop_above ?? "0"), "z_hop_above")}
            </select>
          </div>
          <div style="opacity:${String(cfg.z_hop_height ?? "factory") === "0" ? "0.5" : "1"}">
            <label class="mob-gs-field-lbl">${esc(tr("Podnoś poniżej (mm, 0=brak)", "Lift Below (mm, 0=none)"))}</label>
            <input type="number" class="inp" min="0" max="350" step="1" style="margin:0" ${String(cfg.z_hop_height ?? "factory") === "0" ? "disabled" : ""} value="${Number(cfg.z_hop_below || 0)}" oninput="mobGsWizSet('z_hop_below', String(Math.max(0, Math.min(350, Number(this.value || 0)))))" />
          </div>
        </div>
        <div class="muted" style="font-size:0.71rem;line-height:1.45;margin-bottom:10px;padding:6px 8px;border-radius:8px;background:rgba(255,255,255,0.04)">
          <b>💡 ${esc(tr("Który tryb do czego?", "Which mode for what?"))}</b><br />
          • <b>Spiral (0.4)</b> — ${esc(tr("PETG, PLA, figurki (zrywa nitki)", "PETG, PLA, minis (breaks strings)"))}.<br />
          • <b>Slope (0.4)</b> — ${esc(tr("PLA Silk / gładkie szwy", "PLA Silk / smooth seams"))}.<br />
          • <b>Normal (0.8)</b> — ${esc(tr("wysokie wieże i podpory drzewiaste", "tall towers & tree supports"))}.<br />
          • <b>0 mm / 0.2 mm</b> — ${esc(tr("0 mm płaskie PLA; 0.2 mm dysza 0.2 / detale", "0 mm flat PLA; 0.2 mm nozzle / minis"))}.
        </div>

        <div class="mob-gs-field-lbl" style="font-weight:700;color:#eef4fb;margin-bottom:6px">🚀 ${esc(tr("Start, czujniki i zakończenie druku", "Start, Sensors & End Behavior"))}</div>
        <div class="mob-gs-chk-list">
          ${mobChk("ams_load", tr("Ładowanie filamentu z AMS", "AMS Filament Loading"), tr("Zachowuje automatyczne pobranie szpuli z AMS na starcie (wyłącz tylko bez AMS / dla TPU).", "Keeps automatic AMS spool loading at start (disable only without AMS / for TPU)."))}
          ${mobChk("ams_unload_end", tr("Rozładowanie AMS na końcu", "AMS Unload at End"), tr("Odblokowuje/cofa filament z powrotem do AMS po zakończeniu wydruku (M621).", "Unloads filament back to AMS after print completes (M621)."))}
          ${mobChk("parallel_preheat", tr("Równoległe grzanie stołu i dyszy", "Parallel Bed & Nozzle Preheat"), tr("Grzeje stół i dyszę jednocześnie zamiast po kolei (~45 s krótszy start).", "Heats bed & nozzle together instead of sequentially (~45s faster start)."))}
          ${mobChk("vibration_sweep", tr("Test rezonansu silników (Input Shaper)", "Vibration Resonance Sweep"), tr("Krótki test wibracji przed drukiem — można wyłączyć, gdy drukarka stoi stabilnie.", "Pre-print vibration sweep — safe to skip if printer hasn't been moved."))}
          ${mobChk("nozzle_wipe", tr("Długie szorowanie dyszy", "Long Nozzle Wipe Scrub"), tr("Pełna fabryczna procedura czyszczenia dyszy na wycieraczce (~70 s wolniej).", "Full factory wiper scrub before printing (~70s slower start)."))}
          ${mobChk("clump_detect", tr("Wykrywanie brył (Nozzle Clump)", "Nozzle Clump Detection"), tr("Sprawdza czy na dyszy nie skleiła się bryła filamentu przed startem.", "Detects filament blobs on nozzle prior to printing."))}
          ${mobChk("start_sound", tr("Dźwięk startowy drukarki", "Printer Start Sound"), tr("Włącza lub całkowicie wycisza melodię startową (M1006).", "Enables or mutes startup chime (M1006)."))}
          ${mobChk("end_sound", tr("Dźwięk zakończenia druku", "Print Finish Sound"), tr("Włącza lub całkowicie wycisza melodię końcową (M1006).", "Enables or mutes completion chime (M1006)."))}
          ${mobChk("anti_ooze_tip", tr("Czysta końcówka (Anty-nitka / Anti-Ooze)", "Anti-Ooze Clean Tip"), tr("Bezpieczna retrakcja -3 mm nad zsypem (łącznie -4.8 mm — bez ryzyka zatkania hotendu), natychmiastowe M104 S0 + 6 s podmuchu chłodzącego końcówkę.", "Safe -3 mm retract over chute (-4.8 mm total — zero clog risk), instant M104 S0 + 6s tip-freeze blast."))}
          ${mobChk("present_print", tr("Wysuń stół po zakończeniu", "Present Print Forward"), tr("Odjeżdża bezpiecznie głowicą poza stół i wysuwa płytę do przodu do łatwego odbioru.", "Clears toolhead off-bed and slides plate forward for easy removal."))}
          ${mobChk("end_lamp_blink", tr("3× Mruganie LED po wydruku", "3× Finish LED Blink Alert"), tr("Mruga lampką komory/głowicy 3 razy po zakończeniu druku (M960 w G-code).", "Blinks printer lamp 3 times on completion (M960 in G-code)."))}
          ${mobChk("end_showcase_pose", tr("Poza Foto / Podgląd (Lampka ON)", "Photo Showcase Pose (Lamp ON)"), tr("Wysuwa stół z lampką włączoną i parkuje głowicę z dala od kadru kamery.", "Presents print with lamp ON and parks toolhead out of camera view."))}
          ${mobChk("wait_bed_cool", tr("❄️ Chłodzenie CZASOWE w G-code (Autonomiczne / Cloud Safe)", "❄️ Timed Cooling in G-code (Autonomous / Cloud Safe)"), tr("Stały czas nadmuchu +10 mm nad modelem (90 s – 7 min wg trybu poniżej). Działa w 100% bez PC i z Bambu Cloud.", "Fixed-duration +10 mm fan sweep (90s – 7 min via mode below). Works 100% standalone with Bambu Cloud and even with PC off."))}
          ${mobChk("slow_anneal_cooldown", tr("🌡️ Powolne studzenie Anti-Warp (55°C przez 2 min)", "🌡️ Slow Anneal Anti-Warp (55°C for 2 min)"), tr("Najpierw wyłącza wentylator i trzyma stół na 55°C przez 2 min (odpręża grube PETG), dopiero potem uruchamia chłodzenie.", "First holds bed at 55°C for 2 min with fan OFF (relieves thick PETG warp), then cools down."))}
          ${mobChk("auto_eject", tr("Auto-Eject — miękki zrzut M17 Y0.3 (⚠️ eksperymentalne)", "Auto-Eject — Soft-Torque M17 Y0.3 (⚠️ experimental)"), tr("Obniża moc silnika Y do 30% (odpuści przy oporze!), zsuwa mały model PLA, podnosi Z i bazuje Y (G28 Y). Wyłącza Wysuń stół/Pozę Foto.", "Drops Y-motor to 30% torque (stalls gently if stuck!), pushes small PLA part off, lifts Z & re-homes Y (G28 Y). Disables Present/Showcase."))}
          ${mobChk("tangle_detect", tr("Czujnik splątania AMS", "AMS Tangle Detection"), tr("Pauzuje druk, gdy wykryje zablokowaną lub splątaną szpulę filamentu.", "Pauses print automatically if a tangled or jammed spool is detected."))}
          ${mobChk("plate_detect", tr("Wykrywanie kodu QR płyty roboczej", "Build Plate QR Detection"), tr("Sprawdza kod QR na płycie (wyłącz dla zamienników PEO/PEY bez kodu QR).", "Verifies plate QR code (disable for 3rd-party PEO/PEY plates without QR)."))}
          ${mobChk("motor_noise_cancel", tr("Tłumienie hałasu silników", "Motor Noise Cancellation"), tr("Aktywne wyciszanie silników krokowych podczas druku (zalecane ON).", "Active stepper motor noise reduction during printing (recommended ON)."))}
          ${mobChk("clear_timelapse", tr("Wyłącz ruchy Timelapse", "Disable Timelapse Moves"), tr("Usuwa zjazdy głowicy pod zdjęcia poklatkowe — mniej nitek i szybszy druk.", "Strips timelapse camera parking moves — cleaner walls & faster print."))}
        </div>

        <div class="grid2" style="gap:6px;margin-bottom:8px">
          <div>
            <label class="mob-gs-field-lbl">🎵 ${esc(tr("Melodia startu", "Start Melody"))}</label>
            <div class="row" style="gap:4px">
              <select class="inp" style="flex:1;min-width:0;margin:0" onchange="mobGsWizSet('start_melody', this.value, true)">
                ${optHtml(melOpts, cfg.start_melody)}
              </select>
              ${startMelObj ? `<button type="button" class="btn btn-sm btn-c" onclick="mobGsPlayWizMelody('start', ${esc(JSON.stringify(startMelObj.key))})">▶</button>` : ""}
            </div>
          </div>
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Głośność startu", "Start Vol"))}: <b id="mob-wiz-svol">${Number(cfg.start_melody_volume || 100)}%</b></label>
            <input type="range" min="10" max="100" step="5" value="${Number(cfg.start_melody_volume || 100)}" style="width:100%" oninput="mobGsWizVol('start_melody_volume', 'mob-wiz-svol', Number(this.value))" />
          </div>
          <div>
            <label class="mob-gs-field-lbl">🎵 ${esc(tr("Melodia końca", "End Melody"))}</label>
            <div class="row" style="gap:4px">
              <select class="inp" style="flex:1;min-width:0;margin:0" onchange="mobGsWizSet('end_melody', this.value, true)">
                ${optHtml(melOpts, cfg.end_melody)}
              </select>
              ${endMelObj ? `<button type="button" class="btn btn-sm btn-c" onclick="mobGsPlayWizMelody('end', ${esc(JSON.stringify(endMelObj.key))})">▶</button>` : ""}
            </div>
          </div>
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Głośność końca", "End Vol"))}: <b id="mob-wiz-evol">${Number(cfg.end_melody_volume || 100)}%</b></label>
            <input type="range" min="10" max="100" step="5" value="${Number(cfg.end_melody_volume || 100)}" style="width:100%" oninput="mobGsWizVol('end_melody_volume', 'mob-wiz-evol', Number(this.value))" />
          </div>
        </div>

        <div style="opacity:${coolActive ? "0.55" : "1"}">
          <label class="mob-gs-field-lbl">${esc(tr("Grzanie stołu po zakończeniu druku", "Bed Heater After Print"))}${coolActive ? ` (${esc(tr("wyłączone przez chłodzenie", "overridden by cooling"))})` : ""}</label>
          <select id="mob-wiz-end-bed" class="inp" style="margin-bottom:8px" ${coolActive ? "disabled" : ""} onchange="mobGsWizSet('end_bed_mode', this.value, true)">
            ${optHtml(["off", "warm_55", "warm_70"], cfg.end_bed_mode || "off", "end_bed_mode")}
          </select>
        </div>

        <div style="opacity:${cfg.wait_bed_cool ? "1" : "0.5"}">
          <label class="mob-gs-field-lbl">❄️ ${esc(tr("Tryb chłodzenia CZASOWEGO (Autonomiczne G-code)", "Timed Cooling Mode (Autonomous G-code)"))}</label>
          <select id="mob-wiz-cool-temp" class="inp" style="margin-bottom:8px" ${cfg.wait_bed_cool ? "" : "disabled"} onchange="mobGsWizSet('wait_bed_cool_temp', this.value, true)">
            ${optHtml(["90s", "45", "42", "39", "35"], String(cfg.wait_bed_cool_temp || "39"), "wait_bed_cool_temp")}
          </select>
        </div>

        <div style="margin-bottom:10px;opacity:${cfg.wait_bed_cool ? "1" : "0.5"}">
          <label class="mob-gs-field-lbl">⏱️ ${esc(tr("Własny czas nadmuchu w sek. (0 = wg trybu powyżej)", "Custom Fan Duration in sec (0 = use mode above)"))}</label>
          <input id="mob-wiz-cool-sec" type="number" class="inp" min="0" max="1800" step="15" ${cfg.wait_bed_cool ? "" : "disabled"} value="${Number(cfg.wait_bed_cool_sec || 0)}" oninput="mobGsWizSet('wait_bed_cool_sec', Number(this.value || 0))" placeholder="${esc(tr("0 = wg trybu", "0 = use mode"))}" />
        </div>

        <div class="row" style="gap:6px;flex-wrap:wrap">
          <button type="button" class="btn btn-sm" style="flex:1" onclick="mobGsWizPreviewBtn()">👁️ ${esc(tr("Podgląd", "Preview"))}</button>
          ${
            ms.wizEditingPath && ms.online
              ? `<button type="button" class="btn btn-p btn-sm" style="flex:1" onclick="mobGsWizSave(true)">💾 ${esc(tr("Nadpisz profil", "Overwrite"))}</button>
                 <button type="button" class="btn btn-sm" onclick="mobGsWizSave(false)">📋 ${esc(tr("Kopia", "Copy"))}</button>`
              : `<button type="button" class="btn btn-p btn-sm" style="flex:1" onclick="mobGsWizSave(false)">💾 ${esc(ms.online ? tr("Zapisz na PC", "Save on PC") : tr("Zapisz szkic (Offline)", "Save Draft (Offline)"))}</button>`
          }
        </div>
        ${
          pv
            ? `<div style="margin-top:10px">
                <div class="mob-gs-chips" style="margin-bottom:6px">
                  <button type="button" class="mob-gs-chip ${ms.wizCodeTab === "machine_start_gcode" ? "act" : ""}" onclick="mobGsWizTab('machine_start_gcode')">Start</button>
                  <button type="button" class="mob-gs-chip ${ms.wizCodeTab === "machine_end_gcode" ? "act" : ""}" onclick="mobGsWizTab('machine_end_gcode')">End</button>
                  <button type="button" class="mob-gs-chip ${ms.wizCodeTab === "before_layer_change_gcode" ? "act" : ""}" onclick="mobGsWizTab('before_layer_change_gcode')">Layer</button>
                  <button type="button" class="mob-gs-chip ${ms.wizCodeTab === "time_lapse_gcode" ? "act" : ""}" onclick="mobGsWizTab('time_lapse_gcode')">Timelapse</button>
                  <button type="button" class="mob-gs-chip ${ms.wizShowDiff ? "act" : ""}" onclick="mobGsWizToggleDiff()">🔍 ${esc(tr("Diff", "Diff"))}</button>
                  <button type="button" class="mob-gs-chip" onclick="mobGsWizCopyActiveCode()">📋 ${esc(tr("Kopiuj", "Copy"))}</button>
                </div>
                <div class="row" style="gap:5px;flex-wrap:wrap;margin-bottom:6px">
                  ${Number(pv.saved_sec || 0) > 0 ? `<span class="badge">⚡ ~${Number(pv.saved_sec)} s ${esc(tr("szybciej", "faster"))}</span>` : ""}
                  ${wasteG > 0 ? `<span class="badge">♻️ -${wasteG.toFixed(2)} g</span>` : ""}
                  ${flowBadge}
                </div>
                ${safetyWarnHtml}
                <label style="display:flex;align-items:center;gap:6px;font-size:0.75rem;margin-bottom:6px">
                  <input type="checkbox" ${ms.wizManualEdit ? "checked" : ""} onchange="mobGsWizManualToggle(this.checked)" />
                  <span>✏️ ${esc(tr("Edytuj G-code ręcznie", "Edit G-code manually"))}</span>
                </label>
                ${
                  ms.wizShowDiff && pvOrigText
                    ? mobBuildLineDiffHtml(pvOrigText, gcodeTxt)
                    : `<textarea id="mob-wiz-code-ta" class="inp" ${ms.wizManualEdit ? "" : "readonly"} oninput="mobGsWizManualInput(this.value)" style="min-height:150px;font-family:monospace;font-size:0.7rem">${esc(gcodeTxt)}</textarea>`
                }
              </div>`
            : ""
        }
      </div>

      <div id="mob-wiz-apply-card" class="card" style="border-color:rgba(0,174,66,0.35)">
        <strong style="font-size:0.86rem;display:block;margin-bottom:4px">⚡ ${esc(tr("Zastosuj Kreator do pliku .3mf / .gcode", "Apply Wizard Directly to .3mf / .gcode"))}</strong>
        <div class="muted" style="font-size:0.72rem;margin-bottom:8px">${esc(tr("Wstrzykuje powyższą konfigurację Kreatora prosto w pocięty plik + robi 11-punktowy skan X-Ray bezpieczeństwa.", "Patches your sliced file with the Wizard config above + runs the 11-rule X-Ray safety audit."))}</div>
        <input id="mob-wiz-apply-file" type="file" accept=".3mf,.gcode" class="inp" style="margin-bottom:8px" />
        <div class="row" style="gap:6px">
          <button type="button" id="mob-wiz-apply-dry-btn" class="btn btn-sm" style="flex:1" ${ms.wizApplyBusy ? "disabled" : ""} onclick="mobGsWizApplyFile(true)">🔍 ${esc(tr("Dry-Run Diff", "Dry-Run Diff"))}</button>
          <button type="button" id="mob-wiz-apply-go-btn" class="btn btn-p btn-sm" style="flex:1" ${ms.wizApplyBusy ? "disabled" : ""} onclick="mobGsWizApplyFile(false)">⚡ ${esc(ms.wizApplyBusy ? tr("Przetwarzam…", "Working…") : tr("Zastosuj i Pobierz", "Apply & Download"))}</button>
        </div>
        <div id="mob-wiz-apply-result">${applyResHtml}</div>
      </div>
    `;
  }

  window.mobGsWizCopyActiveCode = async function () {
    const pv = ms.wizPreview || (!ms.online ? buildMobOfflineWizPreview(ms.wizCfg || {}) : null);
    const hasManual = ms.wizManualEdit && typeof ms.wizOverrides[ms.wizCodeTab] === "string";
    const txt = hasManual ? ms.wizOverrides[ms.wizCodeTab] : (pv ? (pv.gcodes || pv)[ms.wizCodeTab] || "" : "");
    if (!txt) return mobToast(tr("Brak kodu do skopiowania.", "No G-code to copy."), true);
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(txt);
      } else {
        const ta = document.getElementById("mob-wiz-code-ta");
        if (ta) { ta.select(); document.execCommand("copy"); }
      }
      mobToast(tr("📋 Skopiowano G-code do schowka!", "📋 G-code copied to clipboard!"));
    } catch (_) {
      mobToast(tr("⚠️ Nie udało się skopiować — zaznacz tekst ręcznie.", "⚠️ Copy failed — select text manually."), true);
    }
  };
  window.mobGsWizSyncFromActivePrinter = function () {
    if (!ms.wizCfg) ms.wizCfg = loadMobWizDraft(ms.catalog?.wizard_default || {});
    const pCtx = getMobActivePrinterContext();
    const rawPrinters = ms.catalog?.available_printers || ms.catalog?.base_printers || DEFAULT_BASE_PRINTERS;
    if (pCtx.model) {
      const mLow = pCtx.model.toLowerCase();
      const noz = pCtx.nozzle;
      const match = rawPrinters.find((p) => {
        const pl = String(p).toLowerCase();
        return (pl.includes(mLow) || mLow.includes(pl.replace(/bambu lab\s+/i, "").replace(/\s+0\.\d\s*nozzle/i, ""))) && pl.includes(noz);
      }) || rawPrinters.find((p) => String(p).toLowerCase().includes(mLow));
      if (match) ms.wizCfg.base_printer = match;
    }
    ms.wizCfg.ams_load = pCtx.hasAms;
    ms.wizCfg.ams_unload_end = pCtx.hasAms;
    if (pCtx.mats.some((m) => m.includes("TPU"))) {
      ms.wizCfg.ams_load = false;
      ms.wizCfg.ams_unload_end = false;
      ms.wizCfg.z_hop_height = "0.4";
      ms.wizCfg.z_hop_type = "Spiral Lift";
    } else if (pCtx.mats.some((m) => m.includes("PETG"))) {
      ms.wizCfg.z_hop_height = "0.4";
      ms.wizCfg.z_hop_type = "Spiral Lift";
      ms.wizCfg.slow_anneal_cooldown = true;
      ms.wizCfg.end_bed_mode = "off";
    }
    saveMobWizDraft();
    mobToast(tr(`🎯 Dopasowano Kreator do: ${ms.wizCfg.base_printer}`, `🎯 Matched Wizard to: ${ms.wizCfg.base_printer}`));
    renderMobGcodeStudio();
    mobGsRefreshWizard();
  };
  window.mobGsWizQuickMaterial = function (mat) {
    if (!ms.wizCfg) ms.wizCfg = loadMobWizDraft(ms.catalog?.wizard_default || {});
    if (mat === "PETG") {
      ms.wizCfg.z_hop_height = "0.4";
      ms.wizCfg.z_hop_type = "Spiral Lift";
      ms.wizCfg.z_hop_above = "0.2";
      ms.wizCfg.slow_anneal_cooldown = true;
      ms.wizCfg.end_bed_mode = "off";
      ms.wizCfg.anti_ooze_tip = true;
    } else if (mat === "TPU") {
      ms.wizCfg.ams_load = false;
      ms.wizCfg.ams_unload_end = false;
      ms.wizCfg.z_hop_height = "0.4";
      ms.wizCfg.z_hop_type = "Spiral Lift";
      ms.wizCfg.anti_ooze_tip = true;
    }
    saveMobWizDraft();
    mobToast(tr(`✅ Ustawiono tryb ${mat}!`, `✅ Applied ${mat} mode!`));
    renderMobGcodeStudio();
    mobGsRefreshWizard();
  };
  window.mobGsWizSaveCustomTemplate = async function () {
    if (!ms.wizCfg) return;
    const defName = (ms.wizCfg.profile_name || "Mój Profil").trim().slice(0, 40);
    const name = typeof prompt === "function" ? prompt(tr("Nazwa własnego szablonu Kreatora:", "Custom Wizard template name:"), defName) : defName;
    if (!name || !String(name).trim()) return;
    const clean = String(name).trim();
    const localTpls = loadMobLocalCustomTpls();
    localTpls[clean] = Object.assign({}, ms.wizCfg);
    saveMobLocalCustomTpls(localTpls);
    if (ms.online) {
      try {
        const res = await apiPc("/api/gcode-studio/wizard/templates", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: clean, config: ms.wizCfg }),
        });
        if (ms.catalog && res.templates) ms.catalog.custom_wizard_templates = res.templates;
      } catch (err) {
        mobToast(tr("Zapisano lokalnie w telefonie (PC: ", "Saved on phone (PC: ") + err.message + ")", true);
        renderMobGcodeStudio();
        return;
      }
    }
    mobToast(tr(`⭐ Zapisano szablon „${clean}”!`, `⭐ Saved template "${clean}"!`));
    renderMobGcodeStudio();
  };
  window.mobGsWizApplyCustomTemplate = function (name) {
    const tpls = getMobCustomWizTemplates();
    const found = tpls[name];
    if (!found) return;
    const keepName = ms.wizEditingPath ? ms.wizCfg?.profile_name : null;
    const keepPrinter = ms.wizCfg?.base_printer || null;
    ms.wizCfg = Object.assign({}, ms.catalog?.wizard_default || {}, found);
    if (keepName) ms.wizCfg.profile_name = keepName;
    if (keepPrinter && !found.base_printer) ms.wizCfg.base_printer = keepPrinter;
    ms.wizOverrides = {};
    ms.wizPreview = null;
    saveMobWizDraft();
    mobToast(tr(`⭐ Wczytano „${name}”`, `⭐ Loaded "${name}"`));
    renderMobGcodeStudio();
    mobGsRefreshWizard();
  };
  window.mobGsWizDeleteCustomTemplate = async function (name) {
    const localTpls = loadMobLocalCustomTpls();
    delete localTpls[name];
    saveMobLocalCustomTpls(localTpls);
    if (ms.catalog && ms.catalog.custom_wizard_templates) {
      delete ms.catalog.custom_wizard_templates[name];
    }
    if (ms.online) {
      try {
        const res = await apiPc(`/api/gcode-studio/wizard/templates/${encodeURIComponent(name)}`, { method: "DELETE" });
        if (ms.catalog && res.templates) ms.catalog.custom_wizard_templates = res.templates;
      } catch (_) {}
    }
    mobToast(tr(`🗑️ Usunięto szablon „${name}”`, `🗑️ Deleted template "${name}"`));
    renderMobGcodeStudio();
  };
  window.mobGsWizApplyFile = async function (dryRun) {
    if (!ms.online) {
      return mobToast(tr("Połącz z PC (LAN / Tailscale), aby zastosować Kreator do pliku .3mf/.gcode.", "Connect to PC (LAN / Tailscale) to patch .3mf/.gcode files."), true);
    }
    const inp = document.getElementById("mob-wiz-apply-file");
    const file = inp && inp.files && inp.files[0];
    if (!file) {
      return mobToast(tr("Wybierz najpierw plik .3mf lub .gcode.", "Select a .3mf or .gcode file first."), true);
    }
    const dryBtn = document.getElementById("mob-wiz-apply-dry-btn");
    const goBtn = document.getElementById("mob-wiz-apply-go-btn");
    const resBox = document.getElementById("mob-wiz-apply-result");
    ms.wizApplyBusy = true;
    if (dryBtn) dryBtn.disabled = true;
    if (goBtn) { goBtn.disabled = true; goBtn.textContent = "⚡ " + tr("Przetwarzam…", "Working…"); }
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("config_json", JSON.stringify(ms.wizCfg || {}));
      fd.append("override_gcodes_json", JSON.stringify(getMobWizOverrides() || {}));
      fd.append("dry_run", dryRun ? "true" : "false");
      const res = await apiPc("/api/gcode-studio/wizard/apply-file", { method: "POST", body: fd });
      ms.wizApplyRes = res;
      mobToast(dryRun ? tr("🔍 Dry-Run Diff & X-Ray gotowy!", "🔍 Dry-Run Diff & X-Ray ready!") : tr("✅ Plik zmodyfikowany przez Kreator!", "✅ File patched with Wizard!"));
      if (resBox) {
        const xray = res.safety_after || {};
        const grade = xray.grade || "PASS";
        const gradeCls = grade === "PASS" ? "" : (grade === "WARN" ? "warn" : "off");
        const diffLines = Array.isArray(res.diff_lines) ? res.diff_lines : [];
        const chCnt = Array.isArray(res.changes) ? res.changes.length : 0;
        const outName = res.output_filename || "patched.3mf";
        resBox.innerHTML = `<div style="margin-top:8px;padding:8px;border-radius:10px;background:rgba(0,174,66,0.08);border:1px solid rgba(0,174,66,0.3)">
          <div class="row" style="gap:6px;align-items:center;margin-bottom:6px;flex-wrap:wrap">
            <strong style="font-size:0.78rem">${esc(res.dry_run ? tr("🔍 Wynik Dry-Run (plik niezmieniony)", "🔍 Dry-Run Result (file unchanged)") : ("✅ " + outName))}</strong>
            <span class="badge ${gradeCls}">X-Ray: ${esc(grade)} (${Number(xray.fails || 0)}F / ${Number(xray.warns || 0)}W)</span>
          </div>
          <div class="muted" style="font-size:0.72rem;margin-bottom:6px">${esc(tr(`Zastosowanych zmian: ${chCnt}`, `Changes applied: ${chCnt}`))}</div>
          ${diffLines.length ? `<pre style="max-height:140px;overflow:auto;font-size:0.65rem;line-height:1.35;background:rgba(0,0,0,0.35);padding:6px;border-radius:7px;margin:0 0 6px 0;white-space:pre-wrap">${esc(diffLines.slice(0, 45).join("\n"))}</pre>` : ""}
          ${!res.dry_run && res.download_url ? `<div class="row" style="gap:6px"><button type="button" class="btn btn-p btn-sm" style="flex:1" onclick="mobGsDownloadFile(${esc(JSON.stringify(res.download_url))}, ${esc(JSON.stringify(outName))}, false)">⬇️ ${esc(tr("Pobierz", "Download"))}</button><button type="button" class="btn btn-sm" style="flex:1" onclick="mobGsDownloadFile(${esc(JSON.stringify(res.download_url))}, ${esc(JSON.stringify(outName))}, true)">📤 ${esc(tr("Udostępnij", "Share"))}</button></div>` : ""}
        </div>`;
      }
    } catch (err) {
      mobToast(err.message, true);
    } finally {
      ms.wizApplyBusy = false;
      if (dryBtn) dryBtn.disabled = false;
      if (goBtn) { goBtn.disabled = false; goBtn.textContent = "⚡ " + tr("Zastosuj i Pobierz", "Apply & Download"); }
    }
  };

  window.mobGsWizTpl = function (t) {
    const keepName = ms.wizEditingPath ? ms.wizCfg?.profile_name : null;
    const keepPrinter = ms.wizCfg?.base_printer || null;
    ms.wizCfg = Object.assign({}, ms.catalog.wizard_templates[t]);
    if (keepName) ms.wizCfg.profile_name = keepName;
    else ms.wizCfg.profile_name = localizeMobDefaultProfileName(ms.wizCfg.profile_name);
    if (keepPrinter) ms.wizCfg.base_printer = keepPrinter;
    ms.wizOverrides = {};
    ms.wizPreview = null;
    saveMobWizDraft();
    renderMobGcodeStudio();
    mobGsRefreshWizard();
  };
  window.mobGsWizZhopPreset = function (presetKey) {
    if (!ms.wizCfg) ms.wizCfg = loadMobWizDraft(ms.catalog?.wizard_default || {});
    const presets = {
      factory:     { z_hop_height: "factory", z_hop_type: "factory",     z_hop_above: "0",    z_hop_below: "0" },
      spiral_04:   { z_hop_height: "0.4",     z_hop_type: "Spiral Lift", z_hop_above: "0.2",  z_hop_below: "0" },
      slope_04:    { z_hop_height: "0.4",     z_hop_type: "Slope Lift",  z_hop_above: "0.2",  z_hop_below: "0" },
      overhang_06: { z_hop_height: "0.6",     z_hop_type: "Spiral Lift", z_hop_above: "0.2",  z_hop_below: "0" },
      safe_08:     { z_hop_height: "0.8",     z_hop_type: "Normal Lift", z_hop_above: "0.2",  z_hop_below: "0" },
      mini_02:     { z_hop_height: "0.2",     z_hop_type: "Spiral Lift", z_hop_above: "0.16", z_hop_below: "0" },
      off:         { z_hop_height: "0",       z_hop_type: "Auto Lift",   z_hop_above: "0",    z_hop_below: "0" },
    };
    const p = presets[presetKey];
    if (!p) return;
    Object.assign(ms.wizCfg, p);
    saveMobWizDraft();
    if (!ms.online) {
      ms.wizPreview = buildMobOfflineWizPreview(ms.wizCfg);
      renderMobGcodeStudio();
    } else {
      renderMobGcodeStudio();
      mobGsRefreshWizard();
    }
  };
  window.mobGsWizEnableHybridCool = function () {
    // v9.5.0: Backward-compatible shim mapping to autonomous G-code timed cooling
    if (!ms.wizCfg) ms.wizCfg = loadMobWizDraft(ms.catalog?.wizard_default || {});
    ms.wizCfg.wait_bed_cool = true;
    ms.wizCfg.cool_park_center = false;
    ms.wizCfg.post_fan_cool_90s = false;
    ms.wizCfg.end_bed_mode = "off";
    saveMobWizDraft();
    if (!ms.online) {
      ms.wizPreview = buildMobOfflineWizPreview(ms.wizCfg);
      renderMobGcodeStudio();
    } else {
      renderMobGcodeStudio();
      mobGsRefreshWizard();
    }
  };
  window.mobGsWizSet = function (k, v, refresh) {
    if (!ms.wizCfg) ms.wizCfg = loadMobWizDraft(ms.catalog?.wizard_default || {});
    ms.wizCfg[k] = v;
    if (k === "auto_eject" && v) {
      ms.wizCfg.present_print = false;
      ms.wizCfg.end_showcase_pose = false;
    } else if ((k === "present_print" || k === "end_showcase_pose") && v) {
      ms.wizCfg.auto_eject = false;
      ms.wizCfg.cool_park_center = false;
    }
    if ((k === "wait_bed_cool" || k === "slow_anneal_cooldown") && v) {
      ms.wizCfg.end_bed_mode = "off";
    }
    if (k === "wait_bed_cool" || k === "wait_bed_cool_temp" || k === "wait_bed_cool_sec") {
      ms.wizCfg.post_fan_cool_90s = false;
    }
    if (k === "start_melody") ms.wizCfg.start_sound = v !== "Cisza (Mute)";
    if (k === "end_melody") ms.wizCfg.end_sound = v !== "Cisza (Mute)";
    saveMobWizDraft();
    if (refresh) {
      if (!ms.online) {
        ms.wizPreview = buildMobOfflineWizPreview(ms.wizCfg);
        renderMobGcodeStudio();
      } else {
        renderMobGcodeStudio();
        mobGsRefreshWizard();
      }
    }
  };
  let _mobWizVolTimer = null;
  window.mobGsPlayWizMelody = function (which, key) {
    const volKey = which === "start" ? "start_melody_volume" : "end_melody_volume";
    const vol = Number((ms.wizCfg && ms.wizCfg[volKey]) || 100);
    window.mobGsPlayMelody(key, vol);
  };
  window.mobGsWizVol = function (key, lblId, val) {
    if (!ms.wizCfg) return;
    ms.wizCfg[key] = val;
    const el = document.getElementById(lblId);
    if (el) el.textContent = `${val}%`;
    saveMobWizDraft();
    if (!ms.online) {
      ms.wizPreview = buildMobOfflineWizPreview(ms.wizCfg);
      const ta = document.getElementById("mob-wiz-code-ta");
      if (ta && !ms.wizManualEdit) ta.value = (ms.wizPreview.gcodes || {})[ms.wizCodeTab] || "";
    } else {
      if (_mobWizVolTimer) clearTimeout(_mobWizVolTimer);
      _mobWizVolTimer = setTimeout(() => {
        _mobWizVolTimer = null;
        if (ms.online) mobGsRefreshWizard();
      }, 220);
    }
  };
  window.mobGsWizTab = function (t) { ms.wizCodeTab = t; renderMobGcodeStudio(); };
  window.mobGsWizManualToggle = function (en) {
    ms.wizManualEdit = !!en;
    if (!en) ms.wizOverrides = {};
    saveMobWizDraft();
    renderMobGcodeStudio();
  };
  window.mobGsWizManualInput = function (v) {
    if (ms.wizManualEdit) {
      ms.wizOverrides[ms.wizCodeTab] = v;
      saveMobWizDraft();
    }
  };
  window.mobGsWizNew = function () {
    ms.wizEditingPath = null;
    ms.wizEditingName = "";
    ms.wizManualEdit = false;
    ms.wizOverrides = {};
    ms.wizPreview = null;
    ms.wizCfg = Object.assign({}, ms.catalog.wizard_default || {});
    ms.wizCfg.profile_name = localizeMobDefaultProfileName(ms.wizCfg.profile_name);
    saveMobWizDraft();
    renderMobGcodeStudio();
    mobGsRefreshWizard();
  };
  window.mobGsWizLoadSel = function () {
    const sel = document.getElementById("mob-wiz-load-sel");
    if (!sel || !sel.value) return mobToast(tr("Wybierz profil z listy.", "Select a profile."), true);
    window.mobGsOpenInWiz(sel.value);
  };
  window.mobGsOpenInWiz = async function (path) {
    if (!ms.online) {
      const eff = getEffectiveMgrData();
      const found = (eff.profiles?.machine || []).find((p) => p.path === path);
      if (!found) return mobToast(tr("Nie znaleziono profilu w kopii offline.", "Profile not found in offline cache."), true);
      const baseDef = Object.assign({}, ms.catalog?.wizard_default || {});
      ms.wizCfg = Object.assign(baseDef, found.wizard_cfg || {
        profile_name: found.name,
        base_printer: found.inherits || baseDef.base_printer,
      });
      ms.wizEditingPath = path;
      ms.wizEditingName = found.name || "";
      ms.wizManualEdit = false;
      ms.wizOverrides = {};
      ms.wizPreview = buildMobOfflineWizPreview(ms.wizCfg);
      ms.subView = "wizard";
      saveMobWizDraft();
      renderMobGcodeStudio();
      mobToast(tr("Wczytano profil do podglądu offline w Kreatorze!", "Loaded profile for offline Wizard preview!"));
      return;
    }
    try {
      const res = await apiPc("/api/gcode-studio/wizard/load-profile", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ json_path: path }),
      });
      ms.wizCfg = res.config;
      ms.wizEditingPath = path;
      ms.wizEditingName = res.config?.profile_name || "";
      ms.wizManualEdit = false;
      ms.wizOverrides = {};
      ms.wizPreview = null;
      ms.subView = "wizard";
      saveMobWizDraft();
      renderMobGcodeStudio();
      mobGsRefreshWizard();
      mobToast(tr("Wczytano profil do edycji!", "Loaded profile for editing!"));
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsWizPreviewBtn = mobGsRefreshWizard;
  window.mobGsWizSave = async function (overwrite) {
    saveMobWizDraft();
    if (!ms.online) {
      return mobToast(tr("💾 Zapisano szkic w telefonie — połącz z PC, aby wysłać do Bambu Studio.", "💾 Draft saved on phone — connect to PC to push to Bambu Studio."));
    }
    const payload = { config: ms.wizCfg, override_gcodes: getMobWizOverrides() };
    if (overwrite && ms.wizEditingPath && !String(ms.wizEditingPath).startsWith("offline-preview://")) {
      payload.editing_path = ms.wizEditingPath;
    }
    try {
      const res = await apiPc("/api/gcode-studio/wizard/save", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      if (res.primary_path) {
        ms.wizEditingPath = res.primary_path;
        ms.wizEditingName = ms.wizCfg.profile_name;
      }
      mobToast(
        res.overwrote_existing
          ? tr("Zaktualizowano profil na PC (bez duplikatu)!", "Updated PC profile in-place!")
          : tr(`Zapisano profil na PC (${res.saved_paths.length} plik)!`, `Saved profile on PC (${res.saved_paths.length} file)!`)
      );
      await mobGsLoadProfiles();
    } catch (err) { mobToast(err.message, true); }
  };

  // --- SUBVIEW 5: PROFILE MANAGER (ONLINE PC + OFFLINE CACHE/PREVIEW) & TEMP TOWER ---
  async function mobGsLoadProfiles() {
    if (!ms.online) return;
    try {
      const liveData = await apiPc("/api/gcode-studio/profiles");
      ms.mgrData = liveData;
      saveMobMgrCache(liveData);
      if (ms.catalog && ms.mgrData && ms.mgrData.profiles) {
        ms.catalog.user_printer_profiles = (ms.mgrData.profiles.machine || []).map((p) => ({ name: p.name, path: p.path }));
      }
      if (ms.subView === "tools" || ms.subView === "wizard") renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  }

  function mobFirstVal(data, key) {
    if (!data || data[key] == null) return "";
    const v = data[key];
    return Array.isArray(v) ? String(v[0] != null ? v[0] : "") : String(v);
  }

  function renderMobMgrEditor() {
    const ed = ms.mgrEditing;
    if (!ed) return "";
    const d = ed.data || {};
    const draft = ed.draftParams || {};
    const fields =
      ed.kind === "filament"
        ? [
            { k: "nozzle_temperature", lbl: tr("Dysza °C", "Nozzle °C"), ph: "220" },
            { k: "textured_plate_temp", lbl: tr("Stół PEI °C", "PEI Bed °C"), ph: "65" },
            { k: "filament_flow_ratio", lbl: "Flow Ratio", ph: "0.98" },
            { k: "filament_max_volumetric_speed", lbl: "Max mm³/s", ph: "21" },
            { k: "pressure_advance", lbl: "PA (K)", ph: "0.02" },
            { k: "filament_cost", lbl: tr("Cena /kg", "Cost /kg"), ph: "65" },
          ]
        : [
            { k: "layer_height", lbl: tr("Warstwa mm", "Layer mm"), ph: "0.20" },
            { k: "wall_loops", lbl: tr("Ściany", "Walls"), ph: "3" },
            { k: "sparse_infill_density", lbl: tr("Infill %", "Infill %"), ph: "15%" },
            { k: "outer_wall_speed", lbl: tr("Ściana zewn.", "Outer Wall"), ph: "160" },
            { k: "sparse_infill_speed", lbl: tr("Infill mm/s", "Infill mm/s"), ph: "270" },
            { k: "default_acceleration", lbl: tr("Przysp.", "Accel"), ph: "8000" },
          ];
    const showParams = ed.kind !== "machine" && ms.mgrEditTab !== "json";
    const rawJsonTxt = ed.rawText != null ? ed.rawText : JSON.stringify(d, null, 2);

    return `
      <div class="card" style="border-color:rgba(0,174,66,0.5)">
        <div class="row" style="margin-bottom:8px;gap:6px;align-items:center">
          <div style="min-width:0;flex:1">
            <strong style="font-size:0.84rem;display:block">⚙️ ${esc(tr("Edycja w miejscu", "In-Place Edit"))}</strong>
            <div class="muted" style="font-size:0.72rem;word-break:break-word">${esc(ed.name)}</div>
          </div>
          <button type="button" class="btn btn-sm" onclick="mobGsCloseEdit()">✖</button>
        </div>
        ${
          ed.kind !== "machine"
            ? `<div class="mob-gs-chips" style="margin-bottom:8px">
                <button type="button" class="mob-gs-chip ${showParams ? "act" : ""}" onclick="mobGsEditTab('params')">🎛️ ${esc(tr("Parametry", "Parameters"))}</button>
                <button type="button" class="mob-gs-chip ${!showParams ? "act" : ""}" onclick="mobGsEditTab('json')">{ } Raw JSON</button>
              </div>`
            : ""
        }
        ${
          showParams
            ? `<div class="grid2" id="mob-gs-edit-grid" style="gap:6px;margin-bottom:8px">
                ${fields
                  .map((f) => {
                    const curV = Object.prototype.hasOwnProperty.call(draft, f.k) ? draft[f.k] : mobFirstVal(d, f.k);
                    return `<label style="font-size:0.73rem"><span class="muted">${esc(f.lbl)}</span>
                      <input type="text" class="inp" data-pk="${esc(f.k)}" value="${esc(curV)}" oninput="mobGsDraftParam('${esc(f.k)}', this.value)" placeholder="${esc(f.ph)}" style="margin-top:2px" />
                    </label>`;
                  })
                  .join("")}
              </div>`
            : `<textarea id="mob-gs-raw-json" class="inp" oninput="mobGsDraftRaw(this.value)" style="min-height:170px;font-family:monospace;font-size:0.7rem;margin-bottom:8px">${esc(rawJsonTxt)}</textarea>`
        }
        <div class="row" style="gap:6px">
          <button type="button" class="btn btn-sm" style="flex:1" onclick="mobGsCloseEdit()">${esc(tr("Anuluj", "Cancel"))}</button>
          <button type="button" class="btn btn-p btn-sm" style="flex:1" onclick="${showParams ? "mobGsSaveEdit()" : "mobGsSaveRawJson()"}">💾 ${esc(ms.online ? tr("Zapisz w profilu", "Save In-Place") : tr("Zapisz podgląd", "Save Preview"))}</button>
        </div>
      </div>
    `;
  }

  function buildMobMgrListHtml() {
    const d = getEffectiveMgrData();
    const profs = d.profiles || { machine: [], filament: [], process: [] };
    const q = (ms.mgrSearch || "").trim().toLowerCase();
    const rawList = profs[ms.mgrTab] || [];
    const list = rawList.filter((p) => {
      if (ms.mgrTab === "filament" && ms.mgrHideBambuSpool && p.is_bambuspool) return false;
      if (!q) return true;
      return `${p.name || ""} ${p.summary || ""} ${p.inherits || ""}`.toLowerCase().includes(q);
    });
    return (
      list
        .slice(0, 50)
        .map(
          (p) => `<div style="padding:8px 0;border-bottom:1px solid rgba(255,255,255,0.06)">
            <div style="font-size:0.8rem;font-weight:700;word-break:break-word">${esc(p.name)}</div>
            ${p.summary ? `<div class="muted" style="font-size:0.71rem;margin-top:2px">${esc(trProfileMeta(p.summary))}</div>` : ""}
            <div class="row" style="gap:5px;margin-top:6px;flex-wrap:wrap">
              ${p.sync_status ? `<span class="badge" style="font-size:0.65rem">${esc(trProfileMeta(p.sync_status))}</span>` : ""}
              <div style="margin-left:auto;display:flex;gap:4px">
                ${
                  ms.mgrTab === "machine"
                    ? `<button type="button" class="btn btn-p btn-sm" onclick="mobGsOpenInWiz(${esc(JSON.stringify(p.path))})">✏️ ${esc(tr("Edytuj", "Edit"))}</button>
                       <button type="button" class="btn btn-sm" onclick="mobGsOpenEdit(${esc(JSON.stringify(p.path))}, 'json')">{ }</button>`
                    : `<button type="button" class="btn btn-p btn-sm" onclick="mobGsOpenEdit(${esc(JSON.stringify(p.path))}, 'params')">⚙️ ${esc(tr("Edytuj", "Edit"))}</button>`
                }
                <button type="button" class="btn btn-sm" onclick="mobGsRenameProf(${esc(JSON.stringify(p.path))}, ${esc(JSON.stringify(p.name))})">Aa</button>
                <button type="button" class="btn btn-sm" onclick="mobGsDupProf(${esc(JSON.stringify(p.path))}, ${esc(JSON.stringify(p.name))})">📋</button>
                <button type="button" class="btn btn-sm" onclick="mobGsDelProf(${esc(JSON.stringify(p.path))}, ${esc(JSON.stringify(p.name))})">🗑️</button>
              </div>
            </div>
          </div>`
        )
        .join("") || `<div class="muted">${esc(tr("Brak profili.", "No profiles."))}</div>`
    );
  }

  function renderMobTools(body) {
    const lib3mf = (ms.catalog.library_files || [])
      .filter((f) => {
        const ext = String(f.file_ext || "").toLowerCase();
        return ext.includes("3mf") || ext.includes("gcode");
      })
      .map((f) => `<option value="${f.id}">${esc(f.title || f.filename)}</option>`)
      .join("");

    body.innerHTML = `
      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">🌡️ ${esc(tr("Generator Wieży Temperatur (.3mf / .gcode)", "Temperature Tower Generator"))}</strong>
        <div class="grid2" style="gap:6px;margin-bottom:6px">
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Start °C (dół)", "Start °C (bottom)"))}</label>
            <input type="number" id="mob-tt-start" class="inp" value="${esc(ms.ttStart)}" oninput="mobGsSetTt('ttStart', this.value)" placeholder="230" />
          </div>
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Koniec °C (góra)", "End °C (top)"))}</label>
            <input type="number" id="mob-tt-end" class="inp" value="${esc(ms.ttEnd)}" oninput="mobGsSetTt('ttEnd', this.value)" placeholder="195" />
          </div>
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Krok °C", "Step °C"))}</label>
            <input type="number" id="mob-tt-step" class="inp" value="${esc(ms.ttStep)}" oninput="mobGsSetTt('ttStep', this.value)" placeholder="5" />
          </div>
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Wysokość sekcji (mm)", "Section Height (mm)"))}</label>
            <input type="number" step="0.5" id="mob-tt-height" class="inp" value="${esc(ms.ttHeight)}" oninput="mobGsSetTt('ttHeight', this.value)" placeholder="5.0" />
          </div>
        </div>
        <input type="file" id="mob-tt-file" accept=".3mf,.gcode" class="inp" style="margin-bottom:6px" />
        <button type="button" class="btn ${ms.online ? "btn-p" : ""} btn-sm" style="width:100%" onclick="mobGsTempTower()">🌡️ ${esc(ms.online ? tr("Wygeneruj wieżę", "Generate Tower") : tr("Wygeneruj wieżę (wymaga PC)", "Generate Tower (requires PC)"))}</button>
        ${ms.tempTowerRes && ms.online ? `<div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap"><button type="button" class="btn btn-c btn-sm" style="max-width:100%;overflow:hidden;text-overflow:ellipsis" onclick="mobGsDownloadFile(${esc(JSON.stringify(ms.tempTowerRes.download_url))}, ${esc(JSON.stringify(ms.tempTowerRes.output_filename))}, false)">⬇️ ${esc(ms.tempTowerRes.output_filename)}</button><button type="button" class="btn btn-sm" onclick="mobGsDownloadFile(${esc(JSON.stringify(ms.tempTowerRes.download_url))}, ${esc(JSON.stringify(ms.tempTowerRes.output_filename))}, true)">📤 ${esc(tr("Udostępnij", "Share"))}</button></div>` : ""}
      </div>
      ${renderMobV840PowerToolsHtml(lib3mf)}
    `;
  }

  window.mobGsSetTt = function (field, val) {
    if (field === "ttStart" || field === "ttEnd" || field === "ttStep" || field === "ttHeight") {
      ms[field] = String(val ?? "");
    }
  };
  window.mobGsReloadProfs = function () {
    if (!ms.online) return initMobGcodeStudio(true);
    return mobGsLoadProfiles();
  };
  window.mobGsCleanupDups = async function (cnt) {
    if (!ms.online) return mobToast(tr("Wymagane połączenie z PC.", "PC connection required."), true);
    if (
      !window.confirm(
        tr(
          `Usunąć ${cnt} wykrytych duplikatów / starszych wersji profili na PC? (Kopia zapasowa zostanie zapisana przed usunięciem.)`,
          `Remove ${cnt} detected duplicate / superseded profile(s) on PC? (A backup will be saved first.)`
        )
      )
    ) {
      return;
    }
    try {
      const res = await apiPc("/api/gcode-studio/profiles/cleanup-duplicates", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope: "all" }),
      });
      mobToast(tr(`Usunięto ${res.removed_count} duplikatów!`, `Removed ${res.removed_count} duplicate(s)!`));
      mobGsLoadProfiles();
    } catch (err) {
      mobToast(err.message, true);
    }
  };
  window.mobGsMgrTab = function (t) { ms.mgrTab = t; ms.mgrEditing = null; ms.mgrEditTab = "params"; renderMobGcodeStudio(); };
  window.mobGsMgrSearch = function (v) {
    ms.mgrSearch = v;
    const listWrap = document.getElementById("mob-gs-mgr-list");
    if (listWrap) listWrap.innerHTML = buildMobMgrListHtml();
  };
  window.mobGsToggleHideSpools = function (v) { ms.mgrHideBambuSpool = !!v; renderMobGcodeStudio(); };
  window.mobGsDraftParam = function (k, v) {
    if (!ms.mgrEditing) return;
    if (!ms.mgrEditing.draftParams) ms.mgrEditing.draftParams = {};
    ms.mgrEditing.draftParams[k] = v;
  };
  window.mobGsDraftRaw = function (v) {
    if (ms.mgrEditing) ms.mgrEditing.rawText = v;
  };
  window.mobGsEditTab = function (tab) {
    ms.mgrEditTab = tab === "json" ? "json" : "params";
    renderMobGcodeStudio();
  };
  window.mobGsOpenEdit = function (path, tab) {
    const eff = getEffectiveMgrData();
    const profs = eff.profiles || {};
    const found = (profs[ms.mgrTab] || []).find((p) => p.path === path);
    if (!found) return;
    const kind = found.kind || ms.mgrTab;
    ms.mgrEditTab = kind === "machine" ? "json" : (tab === "json" ? "json" : "params");
    ms.mgrEditing = {
      path: found.path,
      kind,
      name: found.name,
      data: Object.assign({}, found.data || {}),
      draftParams: {},
      rawText: null,
      isPreview: !!found.is_preview,
    };
    renderMobGcodeStudio();
  };
  window.mobGsCloseEdit = function () { ms.mgrEditing = null; renderMobGcodeStudio(); };
  window.mobGsSaveEdit = async function () {
    if (!ms.mgrEditing) return;
    const grid = document.getElementById("mob-gs-edit-grid");
    if (!grid) return;
    const updates = {};
    grid.querySelectorAll("input[data-pk]").forEach((inp) => {
      const k = inp.getAttribute("data-pk");
      const v = String(inp.value || "").trim();
      if (k && v) updates[k] = v;
    });
    if (!Object.keys(updates).length) return mobToast(tr("Wpisz min. 1 parametr.", "Enter at least 1 parameter."), true);
    if (!ms.online) {
      if (ms.mgrEditing.isPreview && ms.mgrPreviewProfiles && ms.mgrPreviewProfiles[ms.mgrEditing.kind]) {
        const target = ms.mgrPreviewProfiles[ms.mgrEditing.kind].find((p) => p.path === ms.mgrEditing.path);
        if (target && target.data) {
          Object.keys(updates).forEach((k) => {
            target.data[k] = Array.isArray(target.data[k]) ? [updates[k]] : updates[k];
          });
        }
      }
      ms.mgrEditing = null;
      renderMobGcodeStudio();
      return mobToast(tr("📱 Zaktualizowano podgląd lokalnie — zapis w Bambu Studio wymaga połączenia z PC.", "📱 Updated preview locally — saving to Bambu Studio requires PC connection."));
    }
    try {
      await apiPc("/api/gcode-studio/profiles/update-params", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_path: ms.mgrEditing.path, kind: ms.mgrEditing.kind, updates }),
      });
      ms.mgrEditing = null;
      mobToast(tr("Zaktualizowano profil na PC!", "Profile updated on PC!"));
      mobGsLoadProfiles();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsSaveRawJson = async function () {
    if (!ms.mgrEditing) return;
    const ta = document.getElementById("mob-gs-raw-json");
    if (!ta) return;
    let parsed;
    try { parsed = JSON.parse(ta.value); } catch (e) {
      return mobToast(tr(`Błąd składni JSON: ${e.message}`, `Invalid JSON: ${e.message}`), true);
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return mobToast(tr("JSON musi być obiektem.", "JSON must be an object."), true);
    }
    if (!ms.online) {
      if (ms.mgrEditing.isPreview && ms.mgrPreviewProfiles && ms.mgrPreviewProfiles[ms.mgrEditing.kind]) {
        const target = ms.mgrPreviewProfiles[ms.mgrEditing.kind].find((p) => p.path === ms.mgrEditing.path);
        if (target) target.data = parsed;
      }
      ms.mgrEditing = null;
      renderMobGcodeStudio();
      return mobToast(tr("📱 Zaktualizowano JSON w podglądzie — zapis na PC wymaga połączenia.", "📱 Updated preview JSON — saving to PC requires connection."));
    }
    try {
      await apiPc("/api/gcode-studio/profiles/raw-update", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_path: ms.mgrEditing.path, raw_json: parsed }),
      });
      ms.mgrEditing = null;
      mobToast(tr("Zapisano Raw JSON na PC!", "Saved Raw JSON on PC!"));
      mobGsLoadProfiles();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsRenameProf = async function (path, oldName) {
    if (!ms.online) return mobToast(tr("Zmiana nazwy profilu wymaga połączenia z PC.", "Renaming profiles requires PC connection."), true);
    const nn = window.prompt(tr("Nowa nazwa profilu:", "New profile name:"), oldName);
    if (!nn || !nn.trim() || nn.trim() === oldName) return;
    try {
      const res = await apiPc("/api/gcode-studio/profiles/rename", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ json_path: path, new_name: nn.trim() }),
      });
      if (ms.mgrEditing && ms.mgrEditing.path === path) ms.mgrEditing = null;
      if (ms.wizEditingPath === path) {
        ms.wizEditingPath = res.new_path || null;
        ms.wizEditingName = nn.trim();
        if (ms.wizCfg) ms.wizCfg.profile_name = nn.trim();
      }
      mobToast(tr("Zmieniono nazwę profilu.", "Profile renamed."));
      mobGsLoadProfiles();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsDupProf = async function (path, oldName) {
    if (!ms.online) return mobToast(tr("Duplikowanie profilu wymaga połączenia z PC.", "Duplicating profiles requires PC connection."), true);
    const nn = window.prompt(tr("Nazwa kopii profilu:", "Duplicate name:"), `${oldName} Copy`);
    if (!nn || !nn.trim()) return;
    try {
      await apiPc("/api/gcode-studio/profiles/duplicate", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ json_path: path, new_name: nn.trim() }),
      });
      mobToast(tr("Zduplikowano profil.", "Profile duplicated."));
      mobGsLoadProfiles();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsToggleCloud = async function (en) {
    if (!ms.online) return mobToast(tr("Przełącznik Cloud Sync wymaga połączenia z PC.", "Cloud Sync toggle requires PC connection."), true);
    try {
      const res = await apiPc("/api/gcode-studio/profiles/cloud-sync", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: !!en }),
      });
      mobToast(res.message || "OK", !res.ok);
      mobGsLoadProfiles();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsDelProf = async function (path, name) {
    if (!ms.online) return mobToast(tr("Usuwanie profilu wymaga połączenia z PC.", "Deleting profiles requires PC connection."), true);
    if (!window.confirm(`${tr("Usunąć profil z PC", "Delete PC profile")} "${name}"?`)) return;
    try {
      const res = await apiPc("/api/gcode-studio/profiles/delete", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ json_path: path }),
      });
      if (ms.mgrEditing && ms.mgrEditing.path === path) ms.mgrEditing = null;
      if (ms.wizEditingPath === path) {
        ms.wizEditingPath = null;
        ms.wizEditingName = "";
      }
      mobToast(
        res.deleted === "queued_cloud_delete"
          ? tr("Oznaczono do usunięcia w Bambu Cloud — zrestartuj Bambu Studio.", "Queued for Cloud delete — restart Bambu Studio.")
          : tr("Usunięto profil na PC.", "Deleted profile on PC.")
      );
      mobGsLoadProfiles();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsTempTower = async function () {
    if (!ms.online) return mobToast(tr("Generator Wieży Temperatur .3mf wymaga połączenia z PC.", "Temp Tower .3mf generator requires PC connection."), true);
    const file = document.getElementById("mob-tt-file")?.files?.[0];
    const libId = document.getElementById("mob-tt-lib")?.value || "";
    if (!file && !libId) return mobToast(tr("Wybierz .3mf.", "Choose a .3mf."), true);
    const fd = new FormData();
    fd.append("start_temp", document.getElementById("mob-tt-start")?.value || "230");
    fd.append("end_temp", document.getElementById("mob-tt-end")?.value || "195");
    fd.append("step_temp", document.getElementById("mob-tt-step")?.value || "5");
    fd.append("step_mm", document.getElementById("mob-tt-height")?.value || "5.0");
    if (file) fd.append("file", file); else fd.append("library_model_id", libId);
    try {
      ms.tempTowerRes = await apiPc("/api/gcode-studio/tools/temp-tower", { method: "POST", body: fd });
      mobToast(tr("Wygenerowano wieżę temperatur!", "Temp tower ready!"));
      renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  };

  // =========================================================================
  // v8.4.1 100% ADDITIVE ANDROID G-CODE STUDIO POWER TOOLS (OFFLINE + PC)
  // 1. Wizard Live Factory Diff   2. Calibration Tower Suite (PA K/Flow/Speed/Fan)
  // 3. Deep Layer X-Ray & 10-Rule Safety Inspector   4. Multi-Layer Event Planner
  // 5. Offline RTTTL Custom M1006 Composer + Send to Wizard
  // 6. Offline Service Macros (Cold-Pull / Heat-Soak / Nozzle Swap / Color Purge)
  // 7. Offline Searchable Bambu Lab G-code Cheat Sheet
  // =========================================================================
  ms.wizShowDiff = false;
  ms.v84CalMode = "pa_k";
  ms.v84CalStart = "0.010";
  ms.v84CalEnd = "0.060";
  ms.v84CalStep = "0.005";
  ms.v84CalStepHeight = "5.0";
  ms.v84CalBaseHeight = "1.0";
  ms.v84CalRes = null;
  ms.v84XrayPrinter = "a1";
  ms.v84XrayRes = null;
  ms.v84Events = [{ trigger: "layer", value: 15, action: "pause", param: "", label: "Insert Magnet" }];
  ms.v84EventsRes = null;
  ms.v84Rtttl = "WorkshopChime:d=8,o=5,b=160:c,e,g,4c6";
  ms.v84RtttlVol = 100;
  ms.v84RtttlTempoPct = 100;
  ms.v84RtttlTranspose = 0;
  ms.v84RtttlGcode = "";
  ms.v84RefQ = "";
  ms.v84MacroKind = "cold_pull";
  ms.v84MacroParams = { meltC: 250, pullC: 95, coolSec: 45, bedC: 100, soakMin: 15, auxFanPct: 40, swapC: 220, liftZ: 120, purgeC: 240, purgeMm: 80 };

  function mobBuildLineDiffHtml(origTxt, newTxt) {
    const a = String(origTxt || "").split(/\r?\n/);
    const b = String(newTxt || "").split(/\r?\n/);
    const setA = new Set(a.map((x) => x.trim()).filter(Boolean));
    const setB = new Set(b.map((x) => x.trim()).filter(Boolean));
    const rows = [];
    let added = 0, removed = 0;
    b.forEach((ln) => {
      const t = ln.trim();
      if (t && !setA.has(t)) {
        added++;
        rows.push(`<div style="background:rgba(34,197,94,0.16);color:var(--ok);padding:1px 4px">+ ${esc(ln)}</div>`);
      } else {
        rows.push(`<div style="opacity:0.7;padding:1px 4px">  ${esc(ln)}</div>`);
      }
    });
    a.forEach((ln) => {
      const t = ln.trim();
      if (t && !setB.has(t)) {
        removed++;
        rows.push(`<div style="background:rgba(239,68,68,0.16);color:var(--err);padding:1px 4px">- ${esc(ln)}</div>`);
      }
    });
    return `<div style="font-size:0.72rem;margin-bottom:4px"><b>🔍 ${esc(tr("Diff vs fabryczny", "Diff vs Factory"))}</b>: <span style="color:var(--ok)">+${added}</span> / <span style="color:var(--err)">-${removed}</span></div><div class="inp" style="max-height:200px;overflow:auto;font-family:monospace;font-size:0.66rem;white-space:pre;padding:6px">${rows.join("")}</div>`;
  }

  window.mobGsWizToggleDiff = function () {
    ms.wizShowDiff = !ms.wizShowDiff;
    renderMobGcodeStudio();
  };

  function mobBuildSparklineSvg(points, key, color, maxFallback) {
    if (!points || points.length < 2) return "";
    const vals = points.map((p) => Number(p[key] || 0));
    const hi = Math.max(maxFallback || 1, ...vals);
    const lo = Math.min(0, ...vals);
    const span = Math.max(1, hi - lo);
    const w = 180, h = 38;
    const coords = vals.map((v, i) => {
      const x = ((i / (vals.length - 1)) * w).toFixed(1);
      const y = (h - 4 - ((v - lo) / span) * (h - 8)).toFixed(1);
      return `${x},${y}`;
    }).join(" ");
    return `<svg viewBox="0 0 ${w} ${h}" style="width:100%;height:38px;background:var(--elev);border-radius:6px;border:1px solid var(--border)"><polyline fill="none" stroke="${color}" stroke-width="2" points="${coords}" /></svg>`;
  }

  function mobBuildUtilityMacroGcode(kind, p) {
    const num = (v, fb, lo, hi) => {
      const n = Number(v);
      if (!Number.isFinite(n)) return fb;
      return Math.max(lo, Math.min(hi, Math.round(n)));
    };
    const pKey = String(ms.v84XrayPrinter || "a1").toLowerCase();
    const capsMap = {
      a1_mini: { maxZ: 175, maxBed: 80, maxNoz: 300, hasAux: false, parkX: 90, parkY: 20, purgeX: -13.0, purgeY: 90 },
      a1:      { maxZ: 250, maxBed: 100, maxNoz: 300, hasAux: false, parkX: 128, parkY: 25, purgeX: -48.0, purgeY: 128 },
      p1p:     { maxZ: 250, maxBed: 100, maxNoz: 300, hasAux: false, parkX: 128, parkY: 25, purgeX: 60, purgeY: 250 },
      p1s:     { maxZ: 250, maxBed: 100, maxNoz: 300, hasAux: true,  parkX: 128, parkY: 25, purgeX: 60, purgeY: 250 },
      x1c:     { maxZ: 250, maxBed: 110, maxNoz: 300, hasAux: true,  parkX: 128, parkY: 25, purgeX: 60, purgeY: 250 },
      x1e:     { maxZ: 250, maxBed: 120, maxNoz: 320, hasAux: true,  parkX: 128, parkY: 25, purgeX: 60, purgeY: 250 },
      h2d:     { maxZ: 320, maxBed: 120, maxNoz: 350, hasAux: true,  parkX: 160, parkY: 25, purgeX: 80, purgeY: 310 },
      large_350: { maxZ: 340, maxBed: 120, maxNoz: 320, hasAux: true, parkX: 175, parkY: 25, purgeX: 80, purgeY: 340 },
    };
    const cap = capsMap[pKey] || capsMap.a1;
    const chime = buildM1006Offline([[52, 10, 80], [64, 14, 80]], 100).trim();
    if (kind === "cold_pull") {
      const meltC = num(p.meltC, 250, 180, cap.maxNoz);
      const pullC = num(p.pullC, 95, 70, 160);
      const coolSec = num(p.coolSec, 45, 10, 180);
      return [
        `; SpoolPilot — Safe Cold-Pull Nozzle Clean (${pKey}, ${meltC}C -> ${pullC}C)`,
        "; Cloud-Safe: timed fan cooldown (never M190 R)",
        "G90", "G28", `G1 X${cap.parkX} Y${cap.parkY} Z${Math.min(80, cap.maxZ)} F3000`,
        `M109 S${meltC}`, "M83", "G1 E10 F120", "M400",
        `M104 S${pullC}`, "M106 P1 S255", `G4 S${coolSec}`,
        "M18 E ; Release extruder stepper for manual pull",
        chime,
        "M400 U1 ; PAUSE — release extruder lever and pull filament straight up!",
        "M106 P1 S0", "M104 S0", "M84",
      ].join("\n");
    }
    if (kind === "heat_soak") {
      const bedC = num(p.bedC, Math.min(100, cap.maxBed), 40, cap.maxBed);
      const soakMin = num(p.soakMin, 15, 1, 60);
      const auxPct = num(p.auxFanPct, 40, 0, 100);
      const auxPwm = Math.round((auxPct * 255) / 100);
      return [
        `; SpoolPilot — Bed & Chamber Heat-Soak (${pKey}, ${bedC}C / ${soakMin} min, max ${cap.maxBed}C)`,
        "G90", "G28", "G1 Z40 F1200",
        `M140 S${bedC}`, `M190 S${bedC}`,
        ...(cap.hasAux ? [`M106 P2 S${auxPwm}`] : ["; Open-frame printer: skipping P2 Aux fan"]),
        `G4 S${soakMin * 60}`,
        ...(cap.hasAux ? ["M106 P2 S0"] : []),
        chime,
      ].join("\n");
    }
    if (kind === "nozzle_swap") {
      const swapC = num(p.swapC, 220, 170, Math.min(290, cap.maxNoz));
      const liftZ = num(p.liftZ, Math.min(120, cap.maxZ), 60, cap.maxZ);
      return [
        `; SpoolPilot — Safe Nozzle Swap / Hot-Tighten (${pKey}, ${swapC}C, Z=${liftZ}mm <= ${cap.maxZ}mm)`,
        "G90", "G28", `G1 X${cap.parkX} Y${cap.parkY} Z${liftZ} F3000`,
        `M109 S${swapC}`, "M83", "G1 E-5 F600", "M400",
        "M104 S0 ; Turn off hotend before clip swap (cool <50C on A1 quick-swap)",
        chime,
        "M400 U1 ; PAUSE — wait for safe temp then swap nozzle",
        "M104 S0", "M84",
      ].join("\n");
    }
    const purgeC = num(p.purgeC, 240, 180, cap.maxNoz);
    const purgeMm = num(p.purgeMm, 80, 15, 250);
    const chunks = [];
    let rem = purgeMm;
    while (rem > 0) {
      const step = Math.min(25, rem);
      chunks.push(`G1 E${step} F180`, "M400");
      rem -= step;
    }
    return [
      `; SpoolPilot — Color-Flush Purge (${pKey}, ${purgeMm} mm @ ${purgeC}C)`,
      "G90", "G28", `G1 Z${Math.min(100, cap.maxZ)} F1800`,
      `G1 X${cap.purgeX} Y${cap.purgeY} F6000`,
      `M109 S${purgeC}`, "M83",
      ...chunks,
      "G1 E-2 F1200", "M400", "M104 S0",
      chime,
    ].join("\n");
  }

  function mobParseRtttlOffline(rawStr, opts) {
    const o = opts || {};
    const vol = Math.max(10, Math.min(100, Number(o.vol != null ? o.vol : (ms.v84RtttlVol || 100))));
    const tempoPct = Math.max(40, Math.min(250, Number(o.tempoPct != null ? o.tempoPct : (ms.v84RtttlTempoPct || 100))));
    const transpose = Math.max(-24, Math.min(24, Math.round(Number(o.transpose != null ? o.transpose : (ms.v84RtttlTranspose || 0)))));
    const parts = String(rawStr || "").trim().split(":");
    if (parts.length < 3) throw new Error(tr("Nieprawidłowy format RTTTL (Nazwa:d=4,o=5,b=120:nuty)", "Invalid RTTTL format (Name:d=4,o=5,b=120:notes)"));
    const name = parts[0].replace(/[\r\n;]+/g, " ").trim().slice(0, 64) || "Custom";
    let dDef = 4, oDef = 5, bpm = 120;
    parts[1].split(",").forEach((kv) => {
      const [k, v] = kv.trim().toLowerCase().split("=");
      const iv = parseInt(v, 10);
      if (k === "d" && iv > 0) dDef = iv;
      if (k === "o" && iv >= 3 && iv <= 7) oDef = iv;
      if (k === "b" && iv >= 30 && iv <= 400) bpm = iv;
    });
    const effBpm = Math.max(20, Math.min(500, (bpm * tempoPct) / 100));
    const semi = { c: 0, "c#": 1, d: 2, "d#": 3, e: 4, f: 5, "f#": 6, g: 7, "g#": 8, a: 9, "a#": 10, b: 11, h: 11 };
    const wholeMs = (60000 / effBpm) * 4;
    const notes = [];
    const tuples = [];
    parts.slice(2).join(":").split(",").slice(0, 120).forEach((tok) => {
      const m = tok.trim().toLowerCase().match(/^(\d+)?([a-hp]#?)(\.?)(\d)?(\.?)$/);
      if (!m) return;
      const div = parseInt(m[1] || String(dDef), 10) || dDef;
      let msVal = wholeMs / div;
      if (m[3] || m[5]) msVal *= 1.5;
      const dur10 = Math.max(2, Math.min(250, Math.round(msVal / 10)));
      if (m[2] === "p") {
        notes.push({ freq: 0, durMs: dur10 * 10 });
        tuples.push([0, dur10, 0]);
        return;
      }
      const sVal = semi[m[2]];
      if (sVal === undefined) return;
      const oct = parseInt(m[4] || String(oDef), 10) || oDef;
      const midi = Math.max(48, Math.min(96, (oct + 1) * 12 + sVal + transpose));
      const bNote = Math.max(24, Math.min(72, midi - 24));
      const freq = 440 * Math.pow(2, (midi - 69) / 12);
      notes.push({ freq, durMs: dur10 * 10 });
      tuples.push([bNote, dur10, 100]);
    });
    if (!tuples.length) throw new Error(tr("Brak prawidłowych nut w kodzie RTTTL.", "No valid notes found in RTTTL string."));
    const gcode = `; SpoolPilot Custom Melody: ${name}\n` + buildM1006Offline(tuples, vol).trim();
    return { name, gcode, notes };
  }

  function renderMobV840PowerToolsHtml(lib3mf) {
    const off = window.GCODE_STUDIO_OFFLINE || {};
    const refList = off.gcode_reference || [];
    const rtttlPresets = off.rtttl_presets || [];
    const q = (ms.v84RefQ || "").trim().toLowerCase();
    const filteredRef = refList.filter((item) => !q || `${item.cmd} ${item.title_en} ${item.title_pl} ${item.desc_en} ${item.desc_pl}`.toLowerCase().includes(q));
    const pl = isPl();

    const xrayHtml = ms.v84XrayRes && ms.online
      ? (() => {
          const sm = ms.v84XrayRes.summary || {};
          const tl = ms.v84XrayRes.timeline || [];
          const chks = ms.v84XrayRes.checks || [];
          return `<div style="margin-top:8px">
            <div style="font-size:0.78rem;font-weight:700;margin-bottom:4px">${sm.safety_grade === "PASS" ? "🟢 PASS" : (sm.safety_grade === "WARN" ? "🟡 WARN" : "🔴 FAIL")} — ${esc(ms.v84XrayRes.source_name || "")}</div>
            <div class="muted" style="font-size:0.7rem;margin-bottom:6px">${sm.total_layers} ${esc(tr("warstw", "layers"))} • Z ${sm.max_z_mm} mm • ${sm.peak_nozzle_c}°C / ${sm.peak_bed_c}°C</div>
            ${tl.length >= 2 ? `<div class="grid2" style="gap:6px;margin-bottom:6px"><div><div class="muted" style="font-size:0.66rem">🔥 ${esc(tr("Dysza", "Nozzle"))}</div>${mobBuildSparklineSvg(tl, "nozzle_c", "#f97316", 260)}</div><div><div class="muted" style="font-size:0.66rem">❄️ ${esc(tr("Wentylator %", "Fan %"))}</div>${mobBuildSparklineSvg(tl, "fan_pct", "#38bdf8", 100)}</div></div>` : ""}
            <div style="display:grid;gap:4px">${chks.map((c) => `<div style="font-size:0.7rem;padding:4px 6px;border-radius:6px;background:var(--elev);border-left:3px solid ${c.status === "fail" ? "#ef4444" : (c.status === "warn" ? "#f59e0b" : (c.status === "info" ? "#38bdf8" : "#22c55e"))}"><b>${esc(pl ? c.title_pl : c.title_en)}</b> — <span class="muted">${esc(pl ? c.detail_pl : c.detail_en)}</span></div>`).join("")}</div>
          </div>`;
        })()
      : "";

    return `
      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">🧪 ${esc(tr("Wieże Kalibracyjne (PA K / Flow / Prędkość / Went.)", "Calibration Towers (PA K / Flow / Speed / Fan)"))}</strong>
        <div class="mob-gs-chips" style="margin-bottom:6px">
          <button type="button" class="mob-gs-chip ${ms.v84CalMode === "pa_k" ? "act" : ""}" onclick="mobGsV84CalMode('pa_k','0.010','0.060','0.005')">PA K</button>
          <button type="button" class="mob-gs-chip ${ms.v84CalMode === "flow" ? "act" : ""}" onclick="mobGsV84CalMode('flow','92','108','2')">Flow %</button>
          <button type="button" class="mob-gs-chip ${ms.v84CalMode === "speed" ? "act" : ""}" onclick="mobGsV84CalMode('speed','60','160','20')">${esc(tr("Prędkość %", "Speed %"))}</button>
          <button type="button" class="mob-gs-chip ${ms.v84CalMode === "fan" ? "act" : ""}" onclick="mobGsV84CalMode('fan','0','100','20')">${esc(tr("Wentylator %", "Fan %"))}</button>
        </div>
        <div class="grid3" style="gap:6px;margin-bottom:6px">
          <input type="number" step="any" class="inp" value="${esc(ms.v84CalStart)}" oninput="mobGsV84SetField('v84CalStart',this.value)" placeholder="${esc(tr("Start", "Start"))}" />
          <input type="number" step="any" class="inp" value="${esc(ms.v84CalEnd)}" oninput="mobGsV84SetField('v84CalEnd',this.value)" placeholder="${esc(tr("Koniec", "End"))}" />
          <input type="number" step="any" class="inp" value="${esc(ms.v84CalStep)}" oninput="mobGsV84SetField('v84CalStep',this.value)" placeholder="${esc(tr("Krok", "Step"))}" />
        </div>
        <div class="grid2" style="gap:6px;margin-bottom:6px">
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Wysokość segmentu (mm)", "Segment Height (mm)"))}</label>
            <input type="number" step="0.5" min="1" max="50" class="inp" style="margin:0" value="${esc(ms.v84CalStepHeight)}" oninput="mobGsV84SetField('v84CalStepHeight',this.value)" />
          </div>
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Wysokość podstawy (mm)", "Base Height (mm)"))}</label>
            <input type="number" step="0.2" min="0" max="30" class="inp" style="margin:0" value="${esc(ms.v84CalBaseHeight)}" oninput="mobGsV84SetField('v84CalBaseHeight',this.value)" />
          </div>
        </div>
        <input type="file" id="mob-cal-file" accept=".3mf,.gcode" class="inp" style="margin-bottom:6px" />
        <button type="button" class="btn ${ms.online ? "btn-p" : ""} btn-sm" style="width:100%" onclick="mobGsV84RunCalTower()">🧪 ${esc(ms.online ? tr("Generuj wieżę + linijkę Z", "Generate Tower + Z-Ruler") : tr("Wymaga PC Online", "Requires PC Online"))}</button>
        ${ms.v84CalRes && ms.online ? `<div style="margin-top:6px"><button type="button" class="btn btn-c btn-sm" style="width:100%;margin-bottom:4px" onclick="mobGsDownloadFile(${esc(JSON.stringify(ms.v84CalRes.download_url))}, ${esc(JSON.stringify(ms.v84CalRes.output_filename))}, false)">⬇️ ${esc(ms.v84CalRes.output_filename)}</button><div class="muted" style="font-size:0.7rem">${(ms.v84CalRes.bands || []).map((b) => `<b>#${b.step}</b> ${b.z_from_mm}–${b.z_to_mm}mm: ${esc(b.display)}`).join(" • ")}</div></div>` : ""}
      </div>

      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">🔬 ${esc(tr("Inspektor Warstw X-Ray & 11 Reguł Bezpieczeństwa", "Deep Layer X-Ray & 11-Rule Safety Audit"))}</strong>
        <select id="mob-xray-printer" class="inp" style="margin-bottom:6px" onchange="mobGsV84SetField('v84XrayPrinter',this.value)">
          <option value="a1_mini" ${ms.v84XrayPrinter === "a1_mini" ? "selected" : ""}>A1 mini (180³ mm / 80°C bed)</option>
          <option value="a1" ${ms.v84XrayPrinter === "a1" ? "selected" : ""}>A1 (256³ mm / 100°C bed)</option>
          <option value="p1p" ${ms.v84XrayPrinter === "p1p" ? "selected" : ""}>P1P (256×256×250 mm / 100°C)</option>
          <option value="p1s" ${ms.v84XrayPrinter === "p1s" ? "selected" : ""}>P1S (256×256×250 mm / 100°C)</option>
          <option value="x1c" ${ms.v84XrayPrinter === "x1c" ? "selected" : ""}>X1 / X1C (256×256×250 mm / 110°C)</option>
          <option value="x1e" ${ms.v84XrayPrinter === "x1e" ? "selected" : ""}>X1E (256×256×250 mm / 320°C / 120°C)</option>
          <option value="h2d" ${ms.v84XrayPrinter === "h2d" ? "selected" : ""}>H2D (350×320×325 mm / 350°C / 120°C)</option>
          <option value="large_350" ${ms.v84XrayPrinter === "large_350" ? "selected" : ""}>Large 350³ mm</option>
        </select>
        <input type="file" id="mob-xray-file" accept=".3mf,.gcode" class="inp" style="margin-bottom:6px" />
        <button type="button" class="btn ${ms.online ? "btn-p" : ""} btn-sm" style="width:100%" onclick="mobGsV84RunXray()">🔬 ${esc(ms.online ? tr("Skanuj warstwy i bezpieczeństwo", "Run X-Ray & Safety Audit") : tr("Wymaga PC Online", "Requires PC Online"))}</button>
        ${xrayHtml}
      </div>

      <div class="card">
        <div class="row" style="margin-bottom:6px;gap:6px">
          <strong style="font-size:0.86rem;flex:1">📌 ${esc(tr("Planer Zdarzeń Wielowarstwowych", "Multi-Layer Event Planner"))}</strong>
          <button type="button" class="btn btn-sm" onclick="mobGsV84AddEvent()">+ ${esc(tr("Dodaj", "Add"))}</button>
        </div>
        <div style="display:grid;gap:6px;margin-bottom:6px">
          ${ms.v84Events.map((ev, idx) => `
            <div style="padding:6px;border-radius:8px;background:var(--elev);border:1px solid var(--border);display:grid;gap:5px">
              <div style="display:grid;grid-template-columns:1fr 0.7fr 1.2fr 30px;gap:4px">
                <select class="inp" onchange="mobGsV84UpdEvent(${idx},'trigger',this.value)">
                  <option value="layer" ${ev.trigger === "layer" ? "selected" : ""}>${esc(tr("Warstwa #", "Layer #"))}</option>
                  <option value="z_mm" ${ev.trigger === "z_mm" ? "selected" : ""}>Z mm</option>
                </select>
                <input type="number" step="any" class="inp" value="${esc(ev.value)}" oninput="mobGsV84UpdEvent(${idx},'value',Number(this.value))" />
                <select class="inp" onchange="mobGsV84UpdEvent(${idx},'action',this.value)">
                  <option value="pause" ${ev.action === "pause" ? "selected" : ""}>⏸️ ${esc(tr("Pauza", "Pause"))}</option>
                  <option value="m600_swap" ${ev.action === "m600_swap" ? "selected" : ""}>🎨 M600</option>
                  <option value="beep" ${ev.action === "beep" ? "selected" : ""}>🔔 ${esc(tr("Dźwięk", "Beep"))}</option>
                  <option value="nozzle_temp" ${ev.action === "nozzle_temp" ? "selected" : ""}>🔥 ${esc(tr("Dysza", "Nozzle"))}</option>
                  <option value="bed_temp" ${ev.action === "bed_temp" ? "selected" : ""}>🛏️ ${esc(tr("Stół", "Bed"))}</option>
                  <option value="speed_pct" ${ev.action === "speed_pct" ? "selected" : ""}>⚡ ${esc(tr("Prędkość", "Speed"))}</option>
                  <option value="fan_pct" ${ev.action === "fan_pct" ? "selected" : ""}>❄️ ${esc(tr("Wentylator", "Fan"))}</option>
                  <option value="custom" ${ev.action === "custom" ? "selected" : ""}>⌨️ ${esc(tr("Własny G-code", "Custom G-code"))}</option>
                </select>
                <button type="button" class="btn btn-sm" onclick="mobGsV84DelEvent(${idx})">✕</button>
              </div>
              <div class="grid2" style="gap:4px">
                <input type="text" class="inp" value="${esc(ev.param || "")}" placeholder="${esc(tr("Wartość", "Value"))}" oninput="mobGsV84UpdEvent(${idx},'param',this.value)" />
                <input type="text" class="inp" value="${esc(ev.label || "")}" placeholder="${esc(tr("Opis np. Magnes", "Label e.g. Magnet"))}" oninput="mobGsV84UpdEvent(${idx},'label',this.value)" />
              </div>
            </div>
          `).join("")}
        </div>
        <input type="file" id="mob-ev-file" accept=".3mf,.gcode" class="inp" style="margin-bottom:6px" />
        <button type="button" class="btn ${ms.online ? "btn-p" : ""} btn-sm" style="width:100%" onclick="mobGsV84RunEvents()">📌 ${esc(ms.online ? tr("Wstrzyknij zdarzenia", "Inject Events") : tr("Wymaga PC Online", "Requires PC Online"))}</button>
        ${ms.v84EventsRes && ms.online ? `<div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap"><button type="button" class="btn btn-c btn-sm" style="flex:1" onclick="mobGsDownloadFile(${esc(JSON.stringify(ms.v84EventsRes.download_url))}, ${esc(JSON.stringify(ms.v84EventsRes.output_filename))}, false)">⬇️ ${esc(ms.v84EventsRes.output_filename)}</button><button type="button" class="btn btn-sm" onclick="mobGsDownloadFile(${esc(JSON.stringify(ms.v84EventsRes.download_url))}, ${esc(JSON.stringify(ms.v84EventsRes.output_filename))}, true)">📤</button></div>` : ""}
      </div>

      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">🎹 ${esc(tr("Kompozytor M1006 / RTTTL (100% Offline)", "M1006 / RTTTL Composer (100% Offline)"))}</strong>
        ${rtttlPresets.length ? `<div class="mob-gs-chips" style="margin-bottom:6px">${rtttlPresets.map((p) => `<button type="button" class="mob-gs-chip" onclick="mobGsV84LoadRtttl(${esc(JSON.stringify(p.rtttl))})">${esc(pl ? p.name_pl : p.name_en)}</button>`).join("")}</div>` : ""}
        <input type="text" class="inp" value="${esc(ms.v84Rtttl)}" oninput="mobGsV84SetField('v84Rtttl',this.value)" style="margin-bottom:6px" />
        <div class="grid3" style="gap:6px;margin-bottom:6px">
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Głośność %", "Vol %"))}</label>
            <input type="number" min="10" max="100" step="5" class="inp" style="margin:0" value="${Number(ms.v84RtttlVol || 100)}" oninput="mobGsV84SetField('v84RtttlVol',Number(this.value||100))" />
          </div>
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Tempo %", "Tempo %"))}</label>
            <input type="number" min="40" max="250" step="5" class="inp" style="margin:0" value="${Number(ms.v84RtttlTempoPct || 100)}" oninput="mobGsV84SetField('v84RtttlTempoPct',Number(this.value||100))" />
          </div>
          <div>
            <label class="mob-gs-field-lbl">${esc(tr("Transpozycja", "Transpose"))}</label>
            <input type="number" min="-24" max="24" step="1" class="inp" style="margin:0" value="${Number(ms.v84RtttlTranspose || 0)}" oninput="mobGsV84SetField('v84RtttlTranspose',Number(this.value||0))" />
          </div>
        </div>
        <div class="grid2" style="gap:6px;margin-bottom:6px">
          <button type="button" class="btn btn-p btn-sm" onclick="mobGsV84PlayRtttl()">▶ ${esc(tr("Kompiluj i graj", "Compile & Play"))}</button>
          <button type="button" class="btn btn-sm" onclick="mobGsV84CopyRtttl()">📋 ${esc(tr("Kopiuj M1006", "Copy M1006"))}</button>
        </div>
        <button type="button" class="btn btn-sm" style="width:100%" onclick="mobGsV84SendRtttlToWizard()">🧙 ${esc(tr("Wyślij do Kreatora (End G-code)", "Send to Wizard End G-code"))}</button>
        ${ms.v84RtttlGcode ? `<textarea class="inp" readonly style="margin-top:6px;min-height:90px;font-family:monospace;font-size:0.68rem">${esc(ms.v84RtttlGcode)}</textarea>` : ""}
      </div>

      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">🛠️ ${esc(tr("Makra Serwisowe G-code (100% Offline)", "Service Utility G-code Macros (100% Offline)"))}</strong>
        <div class="mob-gs-chips" style="margin-bottom:6px">
          <button type="button" class="mob-gs-chip ${ms.v84MacroKind === "cold_pull" ? "act" : ""}" onclick="mobGsV84MacroKind('cold_pull')">🧊 Cold-Pull</button>
          <button type="button" class="mob-gs-chip ${ms.v84MacroKind === "heat_soak" ? "act" : ""}" onclick="mobGsV84MacroKind('heat_soak')">🔥 Heat-Soak</button>
          <button type="button" class="mob-gs-chip ${ms.v84MacroKind === "nozzle_swap" ? "act" : ""}" onclick="mobGsV84MacroKind('nozzle_swap')">🔧 ${esc(tr("Dysza", "Nozzle"))}</button>
          <button type="button" class="mob-gs-chip ${ms.v84MacroKind === "color_flush" ? "act" : ""}" onclick="mobGsV84MacroKind('color_flush')">🎨 ${esc(tr("Płukanie", "Purge"))}</button>
        </div>
        ${mobBuildMacroInputsHtml()}
        <textarea id="mob-gs-v84-macro-ta" class="inp" readonly style="min-height:110px;font-family:monospace;font-size:0.68rem;margin-bottom:6px">${esc(mobBuildUtilityMacroGcode(ms.v84MacroKind, ms.v84MacroParams))}</textarea>
        <div class="grid2" style="gap:6px">
          <button type="button" class="btn btn-sm" onclick="mobGsV84CopyMacro()">📋 ${esc(tr("Kopiuj", "Copy"))}</button>
          <button type="button" class="btn btn-p btn-sm" onclick="mobGsV84DownloadMacro()">⬇️ .gcode</button>
        </div>
      </div>

      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">📚 ${esc(tr("Ściągawka G-code Bambu Lab (100% Offline)", "Bambu Lab G-code Cheat Sheet (100% Offline)"))}</strong>
        <input type="search" class="inp" value="${esc(ms.v84RefQ)}" placeholder="${esc(tr("Szukaj np. M1006, M400, G29…", "Search e.g. M1006, M400, G29…"))}" oninput="mobGsV84SetRefQ(this.value)" style="margin-bottom:6px" />
        <div id="mob-gs-v84-ref-list" style="display:grid;gap:6px;max-height:260px;overflow:auto">
          ${buildMobV84RefListHtml(filteredRef)}
        </div>
      </div>
    `;
  }

  function mobBuildMacroInputsHtml() {
    const p = ms.v84MacroParams || {};
    const fld = (key, label, min, max) => `<div>
      <label class="mob-gs-field-lbl">${esc(label)}</label>
      <input type="number" class="inp" style="margin:0" min="${min}" max="${max}" value="${Number(p[key] ?? 0)}" oninput="mobGsV84SetMacroParam('${key}', Number(this.value || 0))" />
    </div>`;
    if (ms.v84MacroKind === "cold_pull") {
      return `<div class="grid3" style="gap:6px;margin-bottom:6px">${fld("meltC", tr("Topnienie °C", "Melt °C"), 180, 300)}${fld("pullC", tr("Wyciąg °C", "Pull °C"), 70, 160)}${fld("coolSec", tr("Chłodz. s", "Cool s"), 10, 180)}</div>`;
    }
    if (ms.v84MacroKind === "heat_soak") {
      return `<div class="grid3" style="gap:6px;margin-bottom:6px">${fld("bedC", tr("Stół °C", "Bed °C"), 40, 120)}${fld("soakMin", tr("Czas min", "Minutes"), 1, 60)}${fld("auxFanPct", tr("Aux Fan %", "Aux %"), 0, 100)}</div>`;
    }
    if (ms.v84MacroKind === "nozzle_swap") {
      return `<div class="grid2" style="gap:6px;margin-bottom:6px">${fld("swapC", tr("Dysza °C", "Swap °C"), 170, 290)}${fld("liftZ", tr("Wys. Z mm", "Lift Z mm"), 60, 220)}</div>`;
    }
    return `<div class="grid2" style="gap:6px;margin-bottom:6px">${fld("purgeC", tr("Dysza °C", "Purge °C"), 180, 300)}${fld("purgeMm", tr("Długość mm", "Purge mm"), 15, 250)}</div>`;
  }

  window.mobGsV84SetMacroParam = function (k, v) {
    if (!ms.v84MacroParams) ms.v84MacroParams = {};
    ms.v84MacroParams[k] = v;
    const ta = document.getElementById("mob-gs-v84-macro-ta");
    if (ta) ta.value = mobBuildUtilityMacroGcode(ms.v84MacroKind, ms.v84MacroParams);
  };

  function buildMobV84RefListHtml(list) {
    const pl = isPl();
    if (!list.length) return `<div class="muted">${esc(tr("Brak pasujących komend.", "No matching commands."))}</div>`;
    return list.slice(0, 25).map((item) => `
      <div style="padding:7px;border-radius:8px;background:var(--elev);border-left:3px solid ${item.safety === "danger" ? "#ef4444" : (item.safety === "caution" ? "#f59e0b" : "#22c55e")}">
        <div class="row"><code style="font-weight:700;font-size:0.78rem">${esc(item.cmd)}</code><button type="button" class="btn btn-sm" style="min-height:26px;padding:2px 8px" onclick="mobGsV84CopySnippet(${esc(JSON.stringify(item.snippet))})">📋</button></div>
        <div style="font-size:0.76rem;font-weight:600;margin-top:2px">${esc(pl ? item.title_pl : item.title_en)}</div>
        <div class="muted" style="font-size:0.69rem">${esc(pl ? item.desc_pl : item.desc_en)}</div>
      </div>
    `).join("");
  }

  window.mobGsV84SetField = function (key, val) {
    ms[key] = val;
  };
  window.mobGsV84SetRefQ = function (val) {
    ms.v84RefQ = String(val || "");
    const el = document.getElementById("mob-gs-v84-ref-list");
    if (!el) return;
    const refList = (window.GCODE_STUDIO_OFFLINE || {}).gcode_reference || [];
    const q = ms.v84RefQ.trim().toLowerCase();
    el.innerHTML = buildMobV84RefListHtml(refList.filter((item) => !q || `${item.cmd} ${item.title_en} ${item.title_pl} ${item.desc_en} ${item.desc_pl}`.toLowerCase().includes(q)));
  };
  window.mobGsV84CalMode = function (mode, s, e, st) {
    ms.v84CalMode = mode; ms.v84CalStart = s; ms.v84CalEnd = e; ms.v84CalStep = st; ms.v84CalRes = null;
    renderMobGcodeStudio();
  };
  window.mobGsV84RunCalTower = async function () {
    if (!ms.online) return mobToast(tr("Wymaga połączenia z PC.", "PC connection required."), true);
    const file = document.getElementById("mob-cal-file")?.files?.[0];
    const libId = document.getElementById("mob-cal-lib")?.value || "";
    if (!file && !libId) return mobToast(tr("Wybierz .3mf lub .gcode.", "Choose a .3mf or .gcode file."), true);
    const fd = new FormData();
    fd.append("mode", ms.v84CalMode);
    fd.append("start_val", ms.v84CalStart);
    fd.append("end_val", ms.v84CalEnd);
    fd.append("step_val", ms.v84CalStep);
    fd.append("step_height_mm", ms.v84CalStepHeight || "5.0");
    fd.append("base_height_mm", ms.v84CalBaseHeight || "1.0");
    if (file) fd.append("file", file); else fd.append("library_model_id", libId);
    try {
      ms.v84CalRes = await apiPc("/api/gcode-studio/tools/calibration-tower", { method: "POST", body: fd });
      mobToast(tr("✅ Wieża kalibracyjna gotowa!", "✅ Calibration tower ready!"));
      renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsV84LoadRtttl = function (r) { ms.v84Rtttl = r; mobGsV84PlayRtttl(); };
  window.mobGsV84PlayRtttl = function () {
    try {
      const parsed = mobParseRtttlOffline(ms.v84Rtttl);
      ms.v84RtttlGcode = parsed.gcode;
      renderMobGcodeStudio();
      stopMobAudio();
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        if (!_ctx) _ctx = new AudioCtx();
        if (_ctx.state === "suspended") _ctx.resume();
        const volGain = Math.min(0.25, (Math.max(10, Math.min(100, Number(ms.v84RtttlVol || 100))) / 100) * 0.22);
        let t0 = _ctx.currentTime + 0.03;
        parsed.notes.forEach((n) => {
          const dur = Math.max(0.02, n.durMs / 1000);
          if (n.freq > 0) {
            const osc = _ctx.createOscillator();
            const g = _ctx.createGain();
            osc.type = "triangle"; osc.frequency.value = n.freq;
            g.gain.setValueAtTime(volGain, t0); g.gain.exponentialRampToValueAtTime(0.001, t0 + dur);
            osc.connect(g); g.connect(_ctx.destination);
            osc.start(t0); osc.stop(t0 + dur);
            _oscs.push(osc);
          }
          t0 += dur + 0.015;
        });
      }
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsV84CopyRtttl = function () {
    if (!ms.v84RtttlGcode) mobGsV84PlayRtttl();
    if (ms.v84RtttlGcode && navigator.clipboard) {
      navigator.clipboard.writeText(ms.v84RtttlGcode).then(() => mobToast(tr("📋 Skopiowano M1006!", "📋 Copied M1006!"))).catch(() => {});
    }
  };
  window.mobGsV84CopySnippet = function (txt) {
    if (navigator.clipboard) navigator.clipboard.writeText(txt).then(() => mobToast(tr("📋 Skopiowano!", "📋 Copied!"))).catch(() => {});
  };
  window.mobGsV84RunXray = async function () {
    if (!ms.online) return mobToast(tr("Wymaga połączenia z PC.", "PC connection required."), true);
    const file = document.getElementById("mob-xray-file")?.files?.[0];
    const libId = document.getElementById("mob-xray-lib")?.value || "";
    if (!file && !libId) return mobToast(tr("Wybierz pocięty .gcode lub .gcode.3mf.", "Choose a sliced .gcode or .gcode.3mf."), true);
    const fd = new FormData();
    fd.append("printer_profile", ms.v84XrayPrinter || "a1");
    if (file) fd.append("file", file); else fd.append("library_model_id", libId);
    try {
      ms.v84XrayRes = await apiPc("/api/gcode-studio/tools/inspect-layers", { method: "POST", body: fd });
      mobToast(tr("🔬 Skan X-Ray zakończony!", "🔬 Layer X-Ray scan complete!"));
      renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsV84AddEvent = function () {
    ms.v84Events.push({ trigger: "layer", value: 25, action: "pause", param: "", label: "" });
    renderMobGcodeStudio();
  };
  window.mobGsV84DelEvent = function (idx) {
    if (ms.v84Events.length <= 1) return;
    ms.v84Events.splice(idx, 1);
    renderMobGcodeStudio();
  };
  window.mobGsV84UpdEvent = function (idx, field, val) {
    if (ms.v84Events[idx]) ms.v84Events[idx][field] = val;
  };
  window.mobGsV84RunEvents = async function () {
    if (!ms.online) return mobToast(tr("Wymaga połączenia z PC.", "PC connection required."), true);
    const file = document.getElementById("mob-ev-file")?.files?.[0];
    const libId = document.getElementById("mob-ev-lib")?.value || "";
    if (!file && !libId) return mobToast(tr("Wybierz .3mf lub .gcode.", "Choose a .3mf or .gcode."), true);
    const fd = new FormData();
    fd.append("events_json", JSON.stringify(ms.v84Events));
    if (ms.v84XrayPrinter) fd.append("printer_profile", ms.v84XrayPrinter);
    if (file) fd.append("file", file); else fd.append("library_model_id", libId);
    try {
      ms.v84EventsRes = await apiPc("/api/gcode-studio/tools/inject-layer-events", { method: "POST", body: fd });
      mobToast(tr("📌 Zdarzenia zostały wstrzyknięte!", "📌 Multi-layer events injected!"));
      renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsV84SendRtttlToWizard = async function () {
    try {
      if (!ms.v84RtttlGcode) {
        const parsed = mobParseRtttlOffline(ms.v84Rtttl);
        ms.v84RtttlGcode = parsed.gcode;
      }
    } catch (err) {
      return mobToast(err.message, true);
    }
    if (!ms.wizCfg && ms.catalog?.wizard_default) {
      ms.wizCfg = loadMobWizDraft(ms.catalog.wizard_default);
    }
    if (!ms.wizPreview) {
      try { await mobGsRefreshWizard(); } catch (_) {}
    }
    const baseEnd = String(
      ms.wizOverrides.machine_end_gcode ||
      ms.wizPreview?.gcodes?.machine_end_gcode ||
      ms.wizPreview?.machine_end_gcode ||
      ""
    );
    const m1006Re = /(?:^|\n)(?:;\s*SpoolPilot Custom Melody[^\n]*\n)?(?:M17\s*\n)?(?:M400 S1\s*\n)?M1006 S1[\s\S]*?M1006 W[^\n]*/m;
    const block = ms.v84RtttlGcode.trim();
    const nextEnd = m1006Re.test(baseEnd)
      ? baseEnd.replace(m1006Re, "\n" + block)
      : (baseEnd.trimEnd() + "\n\n" + block + "\n");
    ms.wizOverrides.machine_end_gcode = nextEnd.trim() + "\n";
    ms.wizManualEdit = true;
    ms.wizCodeTab = "machine_end_gcode";
    ms.subView = "wizard";
    renderMobGcodeStudio();
    mobToast(tr("🧙 Wstawiono melodię RTTTL do End G-code Kreatora!", "🧙 Inserted RTTTL melody into Wizard End G-code!"));
  };
  window.mobGsV84MacroKind = function (k) {
    ms.v84MacroKind = k;
    renderMobGcodeStudio();
  };
  window.mobGsV84CopyMacro = function () {
    const txt = mobBuildUtilityMacroGcode(ms.v84MacroKind, ms.v84MacroParams);
    if (navigator.clipboard) navigator.clipboard.writeText(txt).then(() => mobToast(tr("📋 Skopiowano makro!", "📋 Macro copied!"))).catch(() => {});
  };
  window.mobGsV84DownloadMacro = function () {
    const txt = mobBuildUtilityMacroGcode(ms.v84MacroKind, ms.v84MacroParams);
    const fname = `SpoolPilot_${ms.v84MacroKind}.gcode`;
    if (typeof Bridge !== "undefined" && Bridge && typeof Bridge.saveTextToDownloads === "function") {
      try {
        const resRaw = Bridge.saveTextToDownloads(fname, txt + "\n", "text/plain");
        const parsed = typeof resRaw === "string" && resRaw.startsWith("{") ? JSON.parse(resRaw) : { ok: Boolean(resRaw) };
        if (parsed && parsed.ok) {
          mobToast(tr(`⬇️ Zapisano ${fname} w Pobrane`, `⬇️ Saved ${fname} to Downloads`));
          return;
        }
      } catch (_) {}
    }
    if (typeof Bridge !== "undefined" && Bridge && typeof Bridge.shareText === "function") {
      try {
        Bridge.shareText(fname, txt + "\n");
        mobToast(tr(`📤 Udostępniono ${fname}`, `📤 Shared ${fname}`));
        return;
      } catch (_) {}
    }
    const blob = new Blob([txt + "\n"], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = fname;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    mobToast(tr(`⬇️ Pobrano ${fname}`, `⬇️ Downloaded ${fname}`));
  };
})();
