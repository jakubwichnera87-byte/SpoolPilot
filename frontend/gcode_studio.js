/**
 * SpoolPilot G-code & Profile Studio (PC Frontend Module)
 * Clean, self-contained UI for:
 *  1) Presets & .3mf/.gcode Modifier (+ Custom Combos + Library integration)
 *  2) 120 Nozzle Process Profiles (0.2 / 0.4 / 0.6 / 0.8 mm) & 24 Tuned Filaments
 *  3) Permanent G-code Wizard (Live Preview + Safety Audit + Bambu CLI Test)
 *  4) Bambu Studio Profile Manager (Rename, Duplicate, Delete, Quick Edit, ZIP, Cloud Sync)
 *  5) Tools & M1006 Jukebox (Web Audio API Melody Synth, Temp Tower, File Analyzer, .3mf Diff)
 */
(function () {
  "use strict";

  const gs = {
    loaded: false,
    loading: false,
    catalog: null,
    subView: "wizard", // wizard | tools
    cat: "Wszystkie",
    filSub: "Wszystkie",
    search: "",
    selectedPresets: new Set(),
    presetParams: {},
    expandedPresetId: null,
    lastApplyResult: null,
    // Nozzle profiles view
    nozzleTab: "0.4", // 0.2 | 0.4 | 0.6 | 0.8 | filaments
    heightFilter: "Wszystkie",
    profSearch: "",
    expandedCompareId: null,
    showAllFilCompare: false,
    // Wizard view
    wizConfig: null,
    wizPreview: null,
    wizApplyResult: null,
    wizCodeTab: "machine_start_gcode",
    wizTimer: null,
    wizSeq: 0,
    wizEditingPath: null,
    wizEditingName: "",
    wizLoadNotes: [],
    wizManualEdit: false,
    wizOverrides: {},
    // Profile manager view
    mgrData: null,
    mgrLoading: false,
    mgrSeq: 0,
    mgrTab: "machine", // machine | filament | process
    mgrSearch: "",
    mgrHideBambuSpool: true,
    mgrSelectedPaths: new Set(),
    mgrShowDups: false,
    mgrDupSelected: new Set(),
    mgrEditing: null, // { path, kind, name, data, tab: 'params'|'raw', rawText, draftParams, bedType }
    mgrDiffRes: null,
    // Melodies
    melodyKey: "mario",
    melodyVol: 100,
    melodyGcode: "",
    melSeq: 0,
    melTimer: null,
    // Tools results & persisted inputs
    ttStart: "230",
    ttEnd: "195",
    ttStep: "5",
    ttMm: "5.0",
    analyzeRes: null,
    diffRes: null,
    tempTowerRes: null,
  };

  // --- Helpers ---
  function isPl() {
    const sel = document.getElementById("sel-lang");
    if (sel && sel.value) return sel.value === "pl";
    return (document.documentElement.lang || "en").toLowerCase().startsWith("pl");
  }

  function tr(pl, en) {
    return isPl() ? pl : en;
  }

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
    "⭐ Moje Zestawy": "⭐ My Combos",
    "Inne": "Other",
    "Textured PEI Plate (Teksturowana)": "Textured PEI Plate",
    "Smooth PEI / High Temp Plate (Gładka)": "Smooth PEI / High Temp Plate",
    "Zamiennik PEO / PEY / Holo (Bez QR)": "3rd-Party PEO / PEY / Holo (No QR)",
    "100 mm (fabryczny)": "100 mm (factory)",
    "50 mm (połowa)": "50 mm (half)",
    "25 mm (Poop Saver)": "25 mm (Poop Saver)",
    "10 mm (minimum)": "10 mm (minimum)",
    "Fabryczna Bambu": "Factory Bambu",
    "Cisza (Mute)": "Silence (Mute)",
    "🔉 Krótkie 'Pip' (0.3s)": "🔉 Short 'Beep' (0.3s)",
    "🔔 Potrójne 'Pip-Pip-Pip'": "🔔 Triple 'Beep-Beep-Beep'",
    "🧘 Cichy 'Zen Gong' (spokojny)": "🧘 Quiet 'Zen Gong' (calm)",
    "🏆 Fanfara Zwycięstwa (FF Victory)": "🏆 Victory Fanfare (FF Victory)",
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
        factory: tr("🛡️ Fabryczny Bambu (dziedzicz 0.4 mm z bazy)", "🛡️ Bambu Factory (inherit 0.4 mm from base)"),
        "0": tr("⬇️ 0 mm — Wyłączony (płaskie PLA, max ostrość)", "⬇️ 0 mm — Disabled (flat PLA, crisp seams)"),
        "0.2": tr("🔬 0.2 mm — Niski (dysza 0.2 mm / miniatury)", "🔬 0.2 mm — Low (0.2 mm nozzle / miniatures)"),
        "0.4": tr("🌀 0.4 mm — Standard (uniwersalny PLA / PETG)", "🌀 0.4 mm — Standard (all-round PLA / PETG)"),
        "0.6": tr("🌊 0.6 mm — Bezpieczny (nawisy / szorowanie po infillu)", "🌊 0.6 mm — Safe (overhangs / infill scrape)"),
        "0.8": tr("🏗️ 0.8 mm — Wysoki (wysokie wieże / podpory drzewiaste)", "🏗️ 0.8 mm — High (tall towers / tree supports)"),
        "1": tr("🏔️ 1.0 mm — Bardzo wysoki (duże dysze 0.6–0.8 / wysoki model)", "🏔️ 1.0 mm — Extra High (0.6–0.8 nozzle / tall part)"),
        "1.2": tr("🚀 1.2 mm — Maksymalny prześwit (ekstremalne nawisy)", "🚀 1.2 mm — Max Clearance (extreme overhangs)"),
      },
      z_hop_type: {
        factory: tr("🛡️ Fabryczny Bambu (dziedzicz z bazy)", "🛡️ Bambu Factory (inherit from base)"),
        "Auto Lift": tr("🤖 Auto Lift — Automatyczny (domyślny Bambu)", "🤖 Auto Lift — Automatic (Bambu default)"),
        "Spiral Lift": tr("🌀 Spiral Lift — Spiralny (zrywa nitki: PETG / PLA)", "🌀 Spiral Lift — Spiral (breaks strings: PETG / PLA)"),
        "Slope Lift": tr("📐 Slope Lift — Skośny (płynne szwy: PLA Silk)", "📐 Slope Lift — Sloped (smooth seams: PLA Silk)"),
        "Normal Lift": tr("⬆️ Normal Lift — Pionowy (najbezpieczniejszy nad podporami)", "⬆️ Normal Lift — Vertical (safest over supports)"),
      },
      z_hop_above: {
        "0": tr("0 mm — Od 1. warstwy (zawsze)", "0 mm — From layer 1 (always)"),
        "0.16": tr("0.16 mm — Pomiń 1. warstwę (dysza 0.2 mm)", "0.16 mm — Skip layer 1 (0.2 mm nozzle)"),
        "0.2": tr("0.2 mm — Pomiń 1. warstwę (czysty spód — zalecane)", "0.2 mm — Skip layer 1 (clean bottom — recommended)"),
        "0.4": tr("0.4 mm — Dopiero od 3. warstwy", "0.4 mm — Start from layer 3"),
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
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(msg, type) {
    if (typeof window.toast === "function") {
      window.toast(msg, type);
      return;
    }
    const c = document.getElementById("toast-container");
    if (!c) return;
    const el = document.createElement("div");
    el.className = "toast" + (type ? " " + type : "");
    el.textContent = msg;
    c.appendChild(el);
    setTimeout(() => el.remove(), 3800);
  }

  async function gsFetch(url, opts) {
    const res = await fetch(url, opts);
    let data = null;
    try {
      data = await res.json();
    } catch (_) {
      data = {};
    }
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      if (data && data.detail !== undefined) {
        if (Array.isArray(data.detail)) {
          msg = data.detail.map((e) => (e && typeof e === "object" ? (e.msg || JSON.stringify(e)) : String(e))).join("; ");
        } else if (typeof data.detail === "object" && data.detail !== null) {
          msg = JSON.stringify(data.detail);
        } else {
          msg = String(data.detail);
        }
      } else if (data && data.error) {
        msg = String(data.error);
      }
      throw new Error(msg);
    }
    return data;
  }

  // --- Web Audio API M1006 Synthesizer (works offline on PC & Android) ---
  let _audioCtx = null;
  let _audioStopFlag = false;
  let _audioOscs = [];

  function stopM1006Audio() {
    _audioStopFlag = true;
    _audioOscs.forEach((o) => {
      try { o.stop(); } catch (err) { console.debug("M1006 oscillator stop ignored:", err); }
    });
    _audioOscs = [];
  }

  function playM1006Notes(notes, volumePct) {
    stopM1006Audio();
    if (!Array.isArray(notes) || !notes.length) return;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) {
      showToast(tr("Brak obsługi Web Audio API w przeglądarce.", "Web Audio API not supported."), "error");
      return;
    }
    if (!_audioCtx) _audioCtx = new AC();
    if (_audioCtx.state === "suspended") _audioCtx.resume();
    _audioStopFlag = false;

    const volScale = Math.max(0.05, Math.min(1, (Number(volumePct) || 100) / 100));
    let t = _audioCtx.currentTime + 0.03;
    notes.forEach((tuple) => {
      const note = Number(tuple[0] || 0);
      const durUnits = Number(tuple[1] || 10);
      const noteVol = Number(tuple[2] != null ? tuple[2] : 100);
      const durSec = Math.max(0.02, (durUnits * 10) / 1000);
      if (note > 0 && noteVol > 0) {
        const midi = note + 24;
        const freq = 440 * Math.pow(2, (midi - 69) / 12);
        const osc = _audioCtx.createOscillator();
        const gain = _audioCtx.createGain();
        osc.type = "triangle";
        osc.frequency.setValueAtTime(freq, t);
        const peak = 0.22 * volScale * (noteVol / 100);
        gain.gain.setValueAtTime(0.0001, t);
        gain.gain.linearRampToValueAtTime(peak, t + 0.01);
        gain.gain.setValueAtTime(peak, Math.max(t + 0.012, t + durSec - 0.025));
        gain.gain.linearRampToValueAtTime(0.0001, t + durSec);
        osc.connect(gain);
        gain.connect(_audioCtx.destination);
        osc.start(t);
        osc.stop(t + durSec + 0.01);
        _audioOscs.push(osc);
      }
      t += durSec;
    });
  }

  window.gsPlayMelodyKey = function (melodyKey, volOverride) {
    if (!gs.catalog || !gs.catalog.melodies) return;
    const m = gs.catalog.melodies.find((x) => x.key === melodyKey);
    if (!m) return;
    playM1006Notes(m.notes, volOverride != null ? volOverride : gs.melodyVol);
  };
  window.gsStopMelody = stopM1006Audio;

  function badgeClass(badge) {
    const b = String(badge || "").toLowerCase();
    if (b.includes("bezpieczny") || b.includes("ams safe")) return "gs-badge-safe";
    if (b.includes("ryzyko") || b.includes("uwaga")) return "gs-badge-danger";
    if (b.includes("ostrożnie") || b.includes("mniej") || b.includes("speed")) return "gs-badge-warn";
    if (b.includes("silent")) return "gs-badge-info";
    return "gs-badge-neutral";
  }

  function localizeDefaultProfileName(name) {
    let s = String(name || "");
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

  // --- Initialization & Data Load ---
  async function loadCatalog(force) {
    if (gs.loading) return;
    if (gs.loaded && !force) {
      renderGcodeStudio();
      return;
    }
    gs.loading = true;
    const root = document.getElementById("gcode-studio-root");
    if (root && !gs.loaded) {
      root.innerHTML = `<div class="card"><div class="muted-line">${esc(tr("Ładowanie G-code & Profile Studio…", "Loading G-code & Profile Studio…"))}</div></div>`;
    }
    try {
      gs.catalog = await gsFetch("/api/gcode-studio/catalog");
      if (!gs.wizConfig && gs.catalog.wizard_default) {
        gs.wizConfig = Object.assign({}, gs.catalog.wizard_default);
        gs.wizConfig.profile_name = localizeDefaultProfileName(gs.wizConfig.profile_name);
      }
      if (gs.catalog.melodies && gs.catalog.melodies.length && !gs.melodyGcode) {
        const m = gs.catalog.melodies.find((x) => x.key === gs.melodyKey) || gs.catalog.melodies[0];
        gs.melodyKey = m.key;
        gs.melodyGcode = m.gcode;
      }
      gs.loaded = true;
      renderGcodeStudio();
      if (gs.subView === "wizard" && !gs.wizPreview) {
        refreshWizardPreview();
      }
    } catch (err) {
      if (root) {
        root.innerHTML = `<div class="card"><div class="muted-line" style="color:var(--danger)">${esc(err.message)}</div></div>`;
      }
    } finally {
      gs.loading = false;
    }
  }

  window.initGcodeStudioTab = function (force) {
    loadCatalog(!!force);
  };

  // Re-render immediately when user changes interface language (#sel-lang or custom bs-lang-changed event)
  function _bindLangListener() {
    const langSel = document.getElementById("sel-lang");
    if (langSel && !langSel.dataset.gsLangBound) {
      langSel.dataset.gsLangBound = "1";
      langSel.addEventListener("change", function () {
        if (gs.loaded) renderGcodeStudio();
      });
    }
  }
  window.addEventListener("bs-lang-changed", function () {
    if (gs.loaded) renderGcodeStudio();
  });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", _bindLangListener);
  } else {
    _bindLangListener();
  }

  window.gsSetSubView = function (view) {
    gs.subView = view === "tools" ? "tools" : "wizard";
    renderGcodeStudio();
    if (gs.subView === "wizard" && !gs.wizPreview) {
      refreshWizardPreview();
    }
  };

  // --- Main Render Shell ---
  function renderGcodeStudio() {
    const root = document.getElementById("gcode-studio-root");
    if (!root || !gs.catalog) return;

    const c = gs.catalog;
    const bStatus = c.bambu_studio_installed
      ? c.bambu_studio_running
        ? `<span class="gs-status-pill warn">● ${esc(tr("Bambu Studio otwarte", "Bambu Studio Running"))}</span>`
        : `<span class="gs-status-pill ok">● ${esc(tr("Bambu Studio gotowe", "Bambu Studio Ready"))}</span>`
      : "";

    const views = [
      { id: "wizard", icon: "🧙", label: tr("Kreator G-code", "G-code Wizard") },
      { id: "tools", icon: "🔬", label: tr("Narzędzia, X-Ray & Melodie", "Tools, X-Ray & Melodies") },
    ];
    if (!views.some((v) => v.id === gs.subView)) gs.subView = "wizard";

    root.innerHTML = `
      <div class="gs-topbar card">
        <div class="gs-topbar-left">
          <div class="gs-view-pills" role="tablist">
            ${views
              .map(
                (v) => `<button type="button" class="gs-view-pill ${gs.subView === v.id ? "active" : ""}" onclick="gsSetSubView('${v.id}')">
                  <span>${v.icon}</span> <span>${esc(v.label)}</span>
                </button>`
              )
              .join("")}
          </div>
        </div>
        <div class="gs-topbar-right">
          ${bStatus}
          <button type="button" class="btn btn-ghost btn-sm" onclick="initGcodeStudioTab(true)" title="${esc(tr("Odśwież katalog", "Refresh catalog"))}">🔄</button>
        </div>
      </div>
      <div id="gs-view-body"></div>
    `;

    const body = document.getElementById("gs-view-body");
    if (!body) return;
    if (gs.subView === "tools") renderToolsView(body);
    else renderWizardView(body);
  }

  // =========================================================================
  // VIEW 1: PRESETS & .3MF / .GCODE MODIFIER
  // =========================================================================
  function detectPcPresetConflicts(catalog, selectedSet) {
    const ids = Array.from(selectedSet || []);
    const issues = [];
    if (!catalog || ids.length < 2) return issues;
    const rules = Array.isArray(catalog.conflict_rules) ? catalog.conflict_rules : [];
    for (const r of rules) {
      const lHits = ids.filter((id) => Array.isArray(r.left) && r.left.includes(id));
      const rHits = ids.filter((id) => Array.isArray(r.right) && r.right.includes(id));
      if (lHits.length && rHits.length) {
        issues.push({
          id: r.id,
          severity: r.severity || "warn",
          msg: isPl() ? (r.msg_pl || r.msg_en) : (r.msg_en || r.msg_pl),
          dropId: lHits[0],
          dropRightId: rHits[0],
        });
      }
    }
    return issues;
  }

  function buildDockSelectionHtml() {
    const c = gs.catalog;
    const selectedObjs = Array.from(gs.selectedPresets)
      .map((id) => c.presets.find((p) => p.id === id))
      .filter(Boolean);
    const paramPresets = selectedObjs.filter((p) => p.requires_param);
    const conflicts = detectPcPresetConflicts(c, gs.selectedPresets);
    const conflictHtml = conflicts.length
      ? `<div class="gs-conflict-box" id="gs-conflict-banner" style="margin:8px 0;display:grid;gap:6px">
          ${conflicts
            .map((cf) => {
              const isErr = cf.severity === "error";
              const pDrop = c.presets.find((p) => p.id === cf.dropRightId) || c.presets.find((p) => p.id === cf.dropId);
              const dropTarget = pDrop ? pDrop.id : cf.dropRightId;
              const dropLabel = pDrop ? pickText(pDrop, "name") : dropTarget;
              return `<div style="padding:8px 10px;border-radius:10px;font-size:0.78rem;line-height:1.38;border:1px solid ${isErr ? "rgba(239,68,68,0.45)" : "rgba(245,158,11,0.45)"};background:${isErr ? "rgba(239,68,68,0.10)" : "rgba(245,158,11,0.10)"}">
                <div style="font-weight:600;color:${isErr ? "#fca5a5" : "#fcd34d"};margin-bottom:4px">${isErr ? "⛔" : "⚠️"} ${esc(cf.msg)}</div>
                <button type="button" class="btn btn-ghost btn-xs" onclick="gsTogglePreset('${esc(dropTarget)}')">✕ ${esc(tr("Usuń", "Remove"))}: ${esc(dropLabel)}</button>
              </div>`;
            })
            .join("")}
        </div>`
      : "";
    return `
      <div class="card-header" style="margin-bottom:10px">
        <h3>⚡ ${esc(tr("Akcja na pliku", "Apply to File"))}</h3>
        ${selectedObjs.length ? `<button type="button" class="btn btn-ghost btn-xs" onclick="gsClearSelected()">${esc(tr("Wyczyść", "Clear"))} (${selectedObjs.length})</button>` : ""}
      </div>
      <div class="gs-selected-chips">
        ${
          selectedObjs.length
            ? selectedObjs
                .map(
                  (p) => `<span class="gs-chip">${esc(p.icon)} ${esc(pickText(p, "name"))} <button type="button" onclick="gsTogglePreset('${esc(p.id)}')">×</button></span>`
                )
                .join("")
            : `<span class="muted-line">${esc(tr("Kliknij karty po lewej, aby wybrać presety.", "Select preset cards on the left."))}</span>`
        }
      </div>
      ${conflictHtml}
      ${
        paramPresets.length
          ? `<div class="gs-params-box">
              ${paramPresets
                .map((p) => {
                  const val = gs.presetParams[p.requires_param] != null ? gs.presetParams[p.requires_param] : p.default_param;
                  const hint = p.requires_param === "zhop_mm"
                    ? tr("mm, 0.0–2.0", "mm, 0.0–2.0")
                    : (p.requires_param === "pause_layer" ? tr("nr warstwy", "layer #") : p.requires_param);
                  return `<label class="gs-field">
                    <span>${esc(pickText(p, "name"))} (${esc(hint)})</span>
                    <input type="text" class="input select-sm" value="${esc(val)}" oninput="gsSetParam('${esc(p.requires_param)}', this.value)" />
                  </label>`;
                })
                .join("")}
            </div>`
          : ""
      }
    `;
  }

  function updateDockSelectionInPlace() {
    const selWrap = document.getElementById("gs-dock-selection");
    if (selWrap) selWrap.innerHTML = buildDockSelectionHtml();
    const hasSel = gs.selectedPresets.size > 0;
    document.querySelectorAll("#gs-dock-btns-wrap button").forEach((b) => {
      b.disabled = !hasSel;
    });
  }

  function renderPresetsView(container) {
    const c = gs.catalog;
    const isFilCat = gs.cat === "Filamenty (Tuned)";
    const hasSel = gs.selectedPresets.size > 0;

    const libOpts = (c.library_files || [])
      .map((f) => `<option value="${f.id}">${esc(f.title || f.filename)} (${esc(f.file_ext)})</option>`)
      .join("");

    const applyBox = gs.lastApplyResult
      ? `<div class="gs-result-box">
          <div class="gs-result-head">
            <strong>✅ ${esc(gs.lastApplyResult.output_filename)}</strong>
            <div class="btn-row" style="gap:5px">
              ${
                c.bambu_studio_installed && gs.lastApplyResult.download_token
                  ? `<button type="button" class="btn btn-secondary btn-xs" onclick="gsOpenDownloadInStudio(${esc(JSON.stringify(gs.lastApplyResult.download_token))})">🚀 ${esc(tr("Otwórz w Studio", "Open in Studio"))}</button>`
                  : ""
              }
              <a class="btn btn-primary btn-xs" href="${esc(gs.lastApplyResult.download_url)}" download>⬇️ ${esc(tr("Pobierz plik", "Download"))}</a>
            </div>
          </div>
          <ul class="gs-changes-list">${(gs.lastApplyResult.changes || []).map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
        </div>`
      : "";

    container.innerHTML = `
      <div class="gs-split-layout">
        <div class="gs-main-col card">
          <div class="gs-filter-header">
            <input type="search" id="gs-preset-search" class="input select-sm" value="${esc(gs.search)}"
              placeholder="${esc(tr("Szukaj presetu, np. AMS, cisza, PLA Matte, melodia…", "Search presets, e.g. AMS, silent, PLA Matte…"))}"
              oninput="gsSetSearch(this.value)" />
            <div class="gs-cat-pills">
              ${c.categories
                .map(
                  (cat) => `<button type="button" class="gs-pill ${gs.cat === cat ? "active" : ""}" onclick="gsSetCat(${esc(JSON.stringify(cat))})">${esc(trLabel(cat))}</button>`
                )
                .join("")}
            </div>
            ${
              isFilCat
                ? `<div class="gs-cat-pills sub">
                    ${c.filament_subgroups
                      .map(
                        (sg) => `<button type="button" class="gs-pill ${gs.filSub === sg ? "active" : ""}" onclick="gsSetFilSub(${esc(JSON.stringify(sg))})">${esc(trLabel(sg))}</button>`
                      )
                      .join("")}
                  </div>`
                : ""
            }
          </div>
          <div id="gs-presets-cards-wrap"></div>
        </div>

        <aside class="gs-dock-col">
          <div class="card gs-sticky-dock">
            <div id="gs-dock-selection">${buildDockSelectionHtml()}</div>

            <div class="gs-field">
              <span>1. ${esc(tr("Wgraj plik .3mf lub .gcode", "Upload .3mf or .gcode file"))}</span>
              <input type="file" id="gs-apply-file" accept=".3mf,.gcode" class="input select-sm" />
            </div>

            <div class="gs-field">
              <span>${esc(tr("…lub wybierz z Biblioteki 3D SpoolPilota", "…or pick from SpoolPilot 3D Library"))}</span>
              
            </div>

            ${
              c.bambu_studio_installed
                ? `<label class="checkbox-row" style="margin:6px 0 10px">
                    <input type="checkbox" id="gs-open-in-studio" />
                    <span>${esc(tr("Otwórz gotowy plik w Bambu Studio", "Open output in Bambu Studio"))}</span>
                  </label>`
                : ""
            }

            <div id="gs-dock-btns-wrap" class="gs-dock-btns">
              <button type="button" class="btn btn-primary" onclick="gsApplySelected()" ${hasSel ? "" : "disabled"}>
                ⚡ ${esc(tr("Zastosuj presety do pliku", "Apply Presets to File"))}
              </button>
              <button type="button" class="btn btn-ghost btn-sm" onclick="gsSaveCurrentCombo()" ${hasSel ? "" : "disabled"}>
                ⭐ ${esc(tr("Zapisz jako Mój Zestaw", "Save as Custom Combo"))}
              </button>
            </div>

            <div id="gs-apply-result-wrap">${applyBox}</div>
          </div>
        </aside>
      </div>
    `;
    renderPresetsCardsOnly();
  }

  function renderPresetsCardsOnly() {
    const wrap = document.getElementById("gs-presets-cards-wrap");
    if (!wrap || !gs.catalog) return;
    const c = gs.catalog;
    const isCombos = gs.cat === "⭐ Moje Zestawy";
    const isFilCat = gs.cat === "Filamenty (Tuned)";
    const q = gs.search.trim().toLowerCase();
    const filtered = c.presets.filter((p) => {
      if (!isCombos && gs.cat !== "Wszystkie" && p.category !== gs.cat) return false;
      if (isFilCat && gs.filSub !== "Wszystkie" && p.sub_group !== gs.filSub) return false;
      if (q) {
        const hay = `${p.name} ${p.name_en || ""} ${p.short_desc} ${p.short_desc_en || ""} ${p.details} ${p.details_en || ""} ${p.watch_out} ${p.watch_out_en || ""} ${p.badge} ${p.badge_en || ""} ${p.id}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (isCombos) {
      const entries = Object.entries(c.combos || {});
      wrap.innerHTML = entries.length
        ? `<div class="gs-cards-grid">${entries
            .map(([cname, pids]) => {
              const names = (pids || [])
                .map((id) => {
                  const pr = c.presets.find((x) => x.id === id);
                  return pr ? `${pr.icon} ${pickText(pr, "name")}` : id;
                })
                .join(" · ");
              return `<div class="gs-card">
                <div class="gs-card-head">
                  <strong>${esc(cname)}</strong>
                  <span class="gs-badge gs-badge-safe">${(pids || []).length} ${esc(tr("presetów", "presets"))}</span>
                </div>
                <div class="gs-card-desc">${esc(names)}</div>
                <div class="gs-card-actions">
                  <button type="button" class="btn btn-primary btn-sm" onclick="gsLoadCombo(${esc(JSON.stringify(cname))})">✅ ${esc(tr("Wybierz zestaw", "Load Combo"))}</button>
                  <button type="button" class="btn btn-ghost btn-sm" onclick="gsDeleteCombo(${esc(JSON.stringify(cname))})">🗑️</button>
                </div>
              </div>`;
            })
            .join("")}</div>`
        : `<div class="muted-line">${esc(tr("Brak zapisanych zestawów. Zaznacz presety i kliknij „Zapisz zestaw”.", "No saved combos yet."))}</div>`;
      return;
    }
    wrap.innerHTML = filtered.length
      ? `<div class="gs-cards-grid">${filtered
          .map((p) => {
            const sel = gs.selectedPresets.has(p.id);
            const exp = gs.expandedPresetId === p.id;
            const pName = pickText(p, "name");
            const pShort = pickText(p, "short_desc");
            const pWatch = pickText(p, "watch_out");
            const pDetails = pickText(p, "details");
            const pBadge = pickText(p, "badge");
            return `<div class="gs-card ${sel ? "selected" : ""}" onclick="gsTogglePreset('${esc(p.id)}')">
              <div class="gs-card-head">
                <div class="gs-card-title">
                  <span class="gs-check">${sel ? "✓" : ""}</span>
                  <span>${esc(p.icon)}</span>
                  <strong>${esc(pName)}</strong>
                </div>
                <span class="gs-badge ${badgeClass(p.badge)}">${esc(pBadge)}</span>
              </div>
              <div class="gs-card-desc">${esc(pShort)}</div>
              ${pWatch ? `<div class="gs-watchout">⚠️ ${esc(pWatch)}</div>` : ""}
              <div class="gs-card-footer" onclick="event.stopPropagation()">
                <button type="button" class="btn btn-ghost btn-xs" onclick="gsToggleDetails('${esc(p.id)}')">
                  ${exp ? "▾ " + esc(tr("Ukryj opis", "Hide details")) : "▸ " + esc(tr("Co robi?", "Details"))}
                </button>
                <div class="btn-row" style="gap:4px">
                  ${p.melody_key ? `<button type="button" class="btn btn-secondary btn-xs" onclick="gsPlayMelodyKey('${esc(p.melody_key)}')">▶ ${esc(tr("Odsłuch", "Play"))}</button>` : ""}
                  ${p.is_filament_tuned ? `<button type="button" class="btn btn-secondary btn-xs" onclick="gsInstallSingleFilament('${esc(p.id)}')">📥 ${esc(tr("Do Bambu", "Install"))}</button>` : ""}
                </div>
              </div>
              ${exp ? `<div class="gs-details-box" onclick="event.stopPropagation()">${esc(pDetails)}${p.is_filament_tuned ? renderFilamentOfficialCompareById(p.id) : ""}</div>` : ""}
            </div>`;
          })
          .join("")}</div>`
      : `<div class="muted-line">${esc(tr("Brak presetów pasujących do filtra.", "No presets match your search."))}</div>`;
  }

  window.gsSetSearch = function (v) {
    gs.search = v;
    renderPresetsCardsOnly();
  };
  window.gsSetCat = function (c) {
    gs.cat = c;
    gs.filSub = "Wszystkie";
    renderGcodeStudio();
  };
  window.gsSetFilSub = function (s) {
    gs.filSub = s;
    renderGcodeStudio();
  };
  window.gsTogglePreset = function (id) {
    if (gs.selectedPresets.has(id)) {
      gs.selectedPresets.delete(id);
    } else {
      const groups = (gs.catalog && gs.catalog.exclusive_groups) || {};
      const labels = (gs.catalog && gs.catalog.exclusive_group_labels) || {};
      for (const [grpKey, members] of Object.entries(groups)) {
        if (Array.isArray(members) && members.includes(id)) {
          let replaced = false;
          for (const m of members) {
            if (m !== id && gs.selectedPresets.has(m)) {
              gs.selectedPresets.delete(m);
              replaced = true;
            }
          }
          if (replaced) {
            const gl = labels[grpKey];
            const gName = gl ? (isPl() ? gl.pl : gl.en) : grpKey;
            showToast(`🔄 ${tr("Przełączono w grupie", "Switched in group")}: ${gName}`);
          }
        }
      }
      gs.selectedPresets.add(id);
    }
    renderPresetsCardsOnly();
    updateDockSelectionInPlace();
  };
  window.gsClearSelected = function () {
    gs.selectedPresets.clear();
    renderPresetsCardsOnly();
    updateDockSelectionInPlace();
  };
  window.gsToggleDetails = function (id) {
    gs.expandedPresetId = gs.expandedPresetId === id ? null : id;
    renderPresetsCardsOnly();
  };
  window.gsSetParam = function (k, v) {
    gs.presetParams[k] = v;
  };
  window.gsLoadCombo = function (name) {
    const pids = (gs.catalog.combos || {})[name] || [];
    gs.selectedPresets = new Set(pids);
    gs.cat = "Wszystkie";
    showToast(`${tr("Załadowano zestaw", "Loaded combo")}: ${name}`);
    renderGcodeStudio();
  };
  window.gsSaveCurrentCombo = async function () {
    const pids = Array.from(gs.selectedPresets);
    if (!pids.length) return;
    const name = window.prompt(tr("Nazwa zestawu presetów:", "Custom combo name:"));
    if (!name || !name.trim()) return;
    try {
      const res = await gsFetch("/api/gcode-studio/combos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim(), preset_ids: pids }),
      });
      gs.catalog.combos = res.combos;
      showToast(tr("Zapisano zestaw!", "Combo saved!"));
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsDeleteCombo = async function (name) {
    if (!window.confirm(`${tr("Usunąć zestaw", "Delete combo")} "${name}"?`)) return;
    try {
      const res = await gsFetch(`/api/gcode-studio/combos/${encodeURIComponent(name)}`, { method: "DELETE" });
      gs.catalog.combos = res.combos;
      showToast(tr("Usunięto zestaw.", "Combo deleted."));
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsApplySelected = async function () {
    const pids = Array.from(gs.selectedPresets);
    if (!pids.length) return showToast(tr("Wybierz co najmniej 1 preset.", "Select at least 1 preset."), "error");
    const fileInp = document.getElementById("gs-apply-file");
    const libSel = document.getElementById("gs-apply-lib-id");
    const openChk = document.getElementById("gs-open-in-studio");
    const file = fileInp && fileInp.files && fileInp.files[0];
    const libId = libSel ? libSel.value : "";
    if (!file && !libId) {
      return showToast(tr("Wybierz plik .3mf/.gcode lub model z biblioteki.", "Choose a .3mf/.gcode file or library model."), "error");
    }
    const fd = new FormData();
    fd.append("preset_ids_json", JSON.stringify(pids));
    fd.append("params_json", JSON.stringify(gs.presetParams || {}));
    fd.append("open_in_studio", openChk && openChk.checked ? "true" : "false");
    if (file) fd.append("file", file);
    else fd.append("library_model_id", libId);

    try {
      showToast(tr("Przetwarzanie pliku…", "Processing file…"));
      const res = await gsFetch("/api/gcode-studio/apply", { method: "POST", body: fd });
      gs.lastApplyResult = res;
      showToast(`${tr("Gotowe!", "Done!")} (${(res.changes || []).length} ${tr("zmian", "changes")})`);
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsSaveAsPrinterProfile = async function () {
    const pids = Array.from(gs.selectedPresets);
    if (!pids.length) return;
    const name = window.prompt(tr("Nazwa profilu drukarki w Bambu Studio:", "Bambu Studio printer profile name:"), "Bambu Lab A1 mini 0.4 nozzle - SpoolPilot");
    if (!name || !name.trim()) return;
    try {
      const res = await gsFetch("/api/gcode-studio/save-printer-profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile_name: name.trim(), preset_ids: pids, params: gs.presetParams || {} }),
      });
      showToast(
        tr(`Zapisano profil (${res.saved_paths.length} plik(i)).`, `Saved profile (${res.saved_paths.length} file(s)).`) +
          (res.bambu_running ? tr(" Uruchom ponownie Bambu Studio.", " Restart Bambu Studio to see it.") : "")
      );
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  // =========================================================================
  // VIEW 3: PERMANENT G-CODE WIZARD
  // =========================================================================
  async function refreshWizardPreview() {
    if (!gs.wizConfig) return;
    const seq = ++gs.wizSeq;
    try {
      const res = await gsFetch("/api/gcode-studio/wizard/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ config: gs.wizConfig }),
      });
      if (seq !== gs.wizSeq) return;
      gs.wizPreview = res;
      if (gs.subView === "wizard") updateWizardPreviewPane();
    } catch (err) {
      if (seq !== gs.wizSeq) return;
      gs.wizPreview = { error: err.message };
      if (gs.subView === "wizard") updateWizardPreviewPane();
    }
  }

  function scheduleWizardPreview() {
    clearTimeout(gs.wizTimer);
    gs.wizTimer = setTimeout(refreshWizardPreview, 240);
  }

  window.gsOpenDownloadInStudio = async function (token) {
    if (!token) return;
    try {
      const res = await gsFetch("/api/gcode-studio/tools/open-in-studio", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ download_token: token }),
      });
      showToast(tr(`Otwarto ${res.opened || "plik"} w Bambu Studio!`, `Opened ${res.opened || "file"} in Bambu Studio!`));
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  function getActiveWizardOverrides() {
    if (!gs.wizManualEdit || !gs.wizOverrides) return null;
    const out = {};
    Object.keys(gs.wizOverrides).forEach((k) => {
      if (typeof gs.wizOverrides[k] === "string") out[k] = gs.wizOverrides[k];
    });
    return Object.keys(out).length ? out : null;
  }

  function updateWizardPreviewPane() {
    const box = document.getElementById("gs-wiz-preview-pane");
    if (!box) return;
    // Never clobber textarea while user is actively typing in manual edit mode
    const activeTa = document.getElementById("gs-wiz-gcode-text");
    if (gs.wizManualEdit && activeTa && document.activeElement === activeTa) return;
    const pv = gs.wizPreview;
    if (!pv) {
      box.innerHTML = `<div class="muted-line">${esc(tr("Generowanie podglądu G-code…", "Generating G-code preview…"))}</div>`;
      return;
    }
    if (pv.error) {
      box.innerHTML = `<div class="gs-watchout">⚠️ ${esc(pv.error)}</div>`;
      return;
    }
    const warns = pv.warnings || pv.safety_warnings || [];
    const logs = pv.logs || pv.changes || [];
    const codeTabs = [
      { k: "machine_start_gcode", l: "Start G-code" },
      { k: "machine_end_gcode", l: "End G-code" },
      { k: "before_layer_change_gcode", l: "Before Layer" },
      { k: "time_lapse_gcode", l: "Timelapse" },
    ];
    const gcodes = pv.gcodes || pv;
    const hasManualTab = gs.wizManualEdit && typeof gs.wizOverrides[gs.wizCodeTab] === "string";
    const activeCode = hasManualTab ? gs.wizOverrides[gs.wizCodeTab] : (gcodes[gs.wizCodeTab] || "");
    const savedSec = Number(pv.saved_sec || 0);
    const savedG = Number(pv.est_waste_saved_g || 0);
    const fcSt = pv.flow_cal_status || "";
    const fcLbl = fcSt === "disabled"
      ? tr("Flow Cal M983: OFF", "Flow Cal M983: OFF")
      : (fcSt === "forced"
        ? tr("Flow Cal M983: Wymuszona", "Flow Cal M983: Forced")
        : (fcSt === "checkbox" ? tr("Flow Cal M983: Z checkboxa", "Flow Cal M983: Checkbox") : ""));
    const origMap = {
      machine_start_gcode: pv.orig_start || "",
      machine_end_gcode: pv.orig_end || "",
      time_lapse_gcode: pv.orig_tl || "",
      before_layer_change_gcode: "",
    };
    const origCode = origMap[gs.wizCodeTab] || "";

    box.innerHTML = `
      <div class="gs-safety-strip ${warns.length ? "warn" : "ok"}">
        ${
          warns.length
            ? `<strong>⚠️ ${esc(tr("Uwagi bezpieczeństwa", "Safety Notices"))} (${warns.length}):</strong><ul>${warns.map((w) => `<li>${esc(gsTranslateWizLog(w))}</li>`).join("")}</ul>`
            : `<strong>🟢 ${esc(tr("Audyt bezpieczeństwa G-code: OK", "G-code Safety Audit: OK"))}</strong>`
        }
        <div class="btn-row wrap" style="gap:6px;margin-top:6px">
          ${savedSec > 0 ? `<span class="gs-kv">⚡ ${esc(tr("Oszczędność startu", "Start time saved"))}: ~${Math.round(savedSec)} s</span>` : ""}
          ${savedG > 0 ? `<span class="gs-kv">🧵 ${esc(tr("Mniej odpadu", "Less waste"))}: ~${savedG.toFixed(2)} g</span>` : ""}
          ${fcLbl ? `<span class="gs-kv">🌊 ${esc(fcLbl)}</span>` : ""}
        </div>
      </div>
      ${logs.length ? `<div class="gs-wiz-logs">${logs.map((x) => `<span class="gs-kv">✓ ${esc(gsTranslateWizLog(x))}</span>`).join("")}</div>` : ""}
      <div class="row wrap" style="justify-content:space-between;align-items:center;gap:8px;margin:10px 0 8px">
        <div class="gs-cat-pills sub" style="margin:0">
          ${codeTabs
            .map(
              (t) => `<button type="button" class="gs-pill ${gs.wizCodeTab === t.k ? "active" : ""}" onclick="gsSetWizCodeTab('${t.k}')">${esc(t.l)}${gs.wizManualEdit && typeof gs.wizOverrides[t.k] === "string" ? " *" : ""}</button>`
            )
            .join("")}
        </div>
        <div class="btn-row wrap" style="gap:6px">
          <button type="button" class="btn btn-secondary btn-xs" onclick="gsWizCopyActiveCode()">📋 ${esc(tr("Kopiuj G-code", "Copy G-code"))}</button>
          ${
            origCode
              ? `<button type="button" class="btn ${gs.wizShowDiff ? "btn-primary" : "btn-secondary"} btn-xs" onclick="gsWizToggleDiff()">🔍 ${esc(tr("Diff vs Fabryczny", "Diff vs Factory"))}</button>`
              : ""
          }
          <label class="checkbox-row" style="font-size:0.78rem;margin:0">
            <input type="checkbox" ${gs.wizManualEdit ? "checked" : ""} onchange="gsWizToggleManual(this.checked)" />
            <span>✏️ ${esc(tr("Edytuj G-code ręcznie", "Edit G-code manually"))}</span>
          </label>
          ${
            gs.wizManualEdit && Object.keys(gs.wizOverrides || {}).length
              ? `<button type="button" class="btn btn-ghost btn-xs" onclick="gsWizResetManual()">↺ ${esc(tr("Przywróć", "Reset"))}</button>`
              : ""
          }
        </div>
      </div>
      ${
        gs.wizShowDiff && origCode
          ? gsBuildLineDiffHtml(origCode, activeCode)
          : `<textarea id="gs-wiz-gcode-text" class="gs-code-area ${gs.wizManualEdit ? "editable" : ""}" ${gs.wizManualEdit ? "" : "readonly"} oninput="gsWizManualInput(this.value)">${esc(activeCode)}</textarea>`
      }
    `;
  }

  function renderWizardView(container) {
    const c = gs.catalog;
    const cfg = gs.wizConfig || c.wizard_default;
    const printers = c.available_printers && c.available_printers.length ? c.available_printers.slice() : [cfg.base_printer];
    if (cfg.base_printer && !printers.includes(cfg.base_printer)) printers.unshift(cfg.base_printer);
    const plates = [
      "Textured PEI Plate (Teksturowana)",
      "Smooth PEI / High Temp Plate (Gładka)",
      "Bambu Cool Plate SuperTack",
      "Bambu Cool Plate",
      "Zamiennik PEO / PEY / Holo (Bez QR)",
    ];
    if (cfg.build_plate && !plates.includes(cfg.build_plate)) plates.unshift(cfg.build_plate);
    const melOpts = c.wizard_melody_options || ["Fabryczna Bambu", "Cisza (Mute)"];

    const userPrinters = (gs.mgrData && gs.mgrData.profiles && gs.mgrData.profiles.machine)
      ? gs.mgrData.profiles.machine.map((p) => ({ name: p.name, path: p.path }))
      : (c.user_printer_profiles || []);

    const optList = (arr, cur, field) =>
      arr.map((v) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(field ? wizOptLabel(field, v) : trLabel(v))}</option>`).join("");
    const chk = (key, label, desc) =>
      `<label class="gs-chk-card">
        <input type="checkbox" data-wiz-key="${key}" ${cfg[key] ? "checked" : ""} onchange="gsWizSet('${key}', this.checked)" />
        <span class="gs-chk-card-body">
          <span class="gs-chk-card-title">${esc(label)}</span>
          ${desc ? `<span class="gs-chk-card-desc">${esc(desc)}</span>` : ""}
        </span>
      </label>`;

    const tplBtns = Object.keys(c.wizard_templates || {})
      .map(
        (tname) => `<button type="button" class="gs-pill" onclick="gsWizApplyTemplate(${esc(JSON.stringify(tname))})">${esc(trLabel(tname))}</button>`
      )
      .join("");

    const libOpts = (c.library_files || [])
      .filter((f) => String(f.file_ext || "").toLowerCase().includes("3mf"))
      .map((f) => `<option value="${f.id}">${esc(f.title || f.filename)}</option>`)
      .join("");

    const editingBanner = gs.wizEditingPath
      ? `<div class="gs-edit-banner">
          <div style="min-width:0;flex:1">
            <strong>✏️ ${esc(tr("Edytujesz istniejący profil drukarki", "Editing existing printer profile"))}: ${esc(gs.wizEditingName || cfg.profile_name)}</strong>
            <div class="muted-line" style="font-size:0.76rem;margin-top:2px">${esc(tr("Kliknięcie „Nadpisz profil” zaktualizuje ten sam plik w Bambu Studio bez tworzenia duplikatu (także po zmianie nazwy).", "Clicking “Overwrite Profile” updates this exact Bambu Studio profile in-place without creating duplicates (even if renamed)."))}</div>
            ${
              gs.wizLoadNotes && gs.wizLoadNotes.length
                ? `<div class="gs-wiz-logs" style="margin-top:6px;margin-bottom:0">${gs.wizLoadNotes.map((n) => `<span class="gs-kv">${esc(n)}</span>`).join("")}</div>`
                : ""
            }
          </div>
          <div class="btn-row" style="gap:6px;flex-shrink:0">
            <button type="button" class="btn btn-danger-ghost btn-xs" onclick="gsWizDeleteCurrent()">🗑️ ${esc(tr("Usuń profil", "Delete Profile"))}</button>
            <button type="button" class="btn btn-ghost btn-xs" onclick="gsWizNewMode()">🆕 ${esc(tr("Nowy profil", "New Profile"))}</button>
          </div>
        </div>`
      : "";

    const customTpls = c.custom_wizard_templates || {};
    const customTplBtns = Object.keys(customTpls)
      .map(
        (tname) => `<span class="gs-pill" style="display:inline-flex;align-items:center;gap:5px;padding-right:6px">
          <span style="cursor:pointer" onclick="gsWizApplyCustomTemplate(${esc(JSON.stringify(tname))})">⭐ ${esc(tname)}</span>
          <button type="button" style="background:none;border:0;color:inherit;opacity:0.75;cursor:pointer;padding:0 2px" title="${esc(tr("Usuń szablon", "Delete template"))}" onclick="gsWizDeleteCustomTemplate(${esc(JSON.stringify(tname))})">×</button>
        </span>`
      )
      .join("");

    // Smart Auto-Preflight from active SpoolPilot printer & mounted AMS/External spools
    const _appState = typeof state !== "undefined" ? state : (typeof window.state !== "undefined" ? window.state : null);
    const dash = (_appState && _appState.dashboard) ? _appState.dashboard : null;
    const actPr = dash && dash.printer ? dash.printer : null;
    const actSlots = (dash && Array.isArray(dash.slots)) ? dash.slots : [];
    const mountedMats = Array.from(new Set(actSlots.filter((s) => s && s.spool && s.spool.material).map((s) => String(s.spool.material).toUpperCase())));
    const hasPetg = mountedMats.some((m) => m.includes("PETG"));
    const hasTpu = mountedMats.some((m) => m.includes("TPU"));
    const smartPreflightHtml = actPr
      ? `<div class="card" id="gs-wiz-smart-preflight" style="margin-bottom:12px;padding:10px 14px;border-color:rgba(0,174,66,0.32)">
          <div class="row wrap" style="gap:8px;align-items:center;justify-content:space-between">
            <div style="font-size:0.82rem;line-height:1.4">
              <strong>🤖 ${esc(tr("Smart Auto-Dopasowanie", "Smart Auto-Preflight"))}:</strong>
              <span>${esc(actPr.name || actPr.model || "Bambu Lab")}</span>
              ${mountedMats.length ? `<span class="muted-line"> • ${esc(mountedMats.join(", "))}</span>` : ""}
            </div>
            <div class="btn-row wrap" style="gap:6px">
              <button type="button" class="btn btn-secondary btn-xs" onclick="gsWizSyncFromActivePrinter()">🖨️ ${esc(tr("Dopasuj drukarkę", "Match Active Printer"))}</button>
              ${hasPetg ? `<button type="button" class="btn btn-secondary btn-xs" onclick="gsWizApplyTemplate('❄️ PETG Safe (Czekaj 39°C)')">🔷 ${esc(tr("Zastosuj PETG Safe", "Apply PETG Safe"))}</button>` : ""}
              ${hasTpu ? `<button type="button" class="btn btn-secondary btn-xs" onclick="gsWizApplyTemplate('🫧 TPU / Szpula Zewnętrzna')">🫧 ${esc(tr("Zastosuj TPU / External", "Apply TPU / External"))}</button>` : ""}
            </div>
          </div>
        </div>`
      : "";

    container.innerHTML = `
      ${smartPreflightHtml}
      <div class="card gs-wiz-loader-bar" style="margin-bottom:12px">
        <div class="row wrap" style="gap:8px;align-items:center;justify-content:space-between">
          <div class="btn-row wrap" style="gap:8px;flex:1;min-width:260px">
            <span style="font-weight:600;font-size:0.84rem">📂 ${esc(tr("Wczytaj istniejący profil drukarki z Bambu Studio:", "Load existing Bambu Studio printer profile:"))}</span>
            <select id="gs-wiz-load-sel" class="input select-sm" style="flex:1;min-width:220px;max-width:440px">
              <option value="">— ${esc(tr(userPrinters.length ? `Wybierz profil (${userPrinters.length})` : "Brak zapisanych profili drukarek", userPrinters.length ? `Select profile (${userPrinters.length})` : "No saved printer profiles"))} —</option>
              ${userPrinters
                .map((up) => `<option value="${esc(up.path)}" ${gs.wizEditingPath === up.path ? "selected" : ""}>${esc(up.name)}</option>`)
                .join("")}
            </select>
            <button type="button" class="btn btn-secondary btn-sm" onclick="gsWizLoadSelected()">📂 ${esc(tr("Wczytaj do edycji", "Load for Editing"))}</button>
          </div>
        </div>
        ${editingBanner}
      </div>

      <div class="gs-split-layout wiz">
        <div class="card gs-wiz-form">
          <div class="card-header" style="margin-bottom:10px">
            <h3>🧙 ${esc(tr("Konfiguracja Stałego G-code", "Permanent G-code Configuration"))}</h3>
            <button type="button" class="btn btn-ghost btn-xs" onclick="gsWizSaveCustomTemplate()">⭐ ${esc(tr("Zapisz szablon", "Save Template"))}</button>
          </div>
          <div class="gs-cat-pills sub" style="margin-bottom:12px">${tplBtns}${customTplBtns}</div>

          <div class="gs-form-grid">
            <label class="gs-field">
              <span>${esc(tr("Drukarka bazowa (szablon)", "Base Printer (template)"))}</span>
              <select class="input select-sm" onchange="gsWizSet('base_printer', this.value)">${optList(printers, cfg.base_printer)}</select>
            </label>
            <label class="gs-field">
              <span>${esc(tr("Nazwa profilu w Bambu Studio", "Profile Name in Bambu Studio"))}</span>
              <input type="text" class="input select-sm" value="${esc(cfg.profile_name)}" oninput="gsWizSet('profile_name', this.value)" />
            </label>
            <label class="gs-field">
              <span>${esc(tr("Domyślna płyta robocza", "Default Build Plate"))}</span>
              <select class="input select-sm" onchange="gsWizSet('build_plate', this.value)">${optList(plates, cfg.build_plate)}</select>
            </label>
            <label class="gs-field">
              <span>${esc(tr("Oczyszczanie na starcie (Flush)", "Startup Filament Purge (Flush)"))}</span>
              <select class="input select-sm" onchange="gsWizSet('flush_amount', this.value)">
                ${optList(["100 mm (fabryczny)", "50 mm (połowa)", "25 mm (Poop Saver)", "10 mm (minimum)"], cfg.flush_amount, "flush_amount")}
              </select>
            </label>
            <label class="gs-field">
              <span>${esc(tr("Poziomowanie stołu (ABL)", "Auto Bed Leveling (ABL)"))}</span>
              <select class="input select-sm" onchange="gsWizSet('abl_mode', this.value)">${optList(["checkbox", "skip", "force"], cfg.abl_mode, "abl_mode")}</select>
            </label>
            <label class="gs-field">
              <span>${esc(tr("Kalibracja przepływu (Flow Cal)", "Flow Dynamics Calibration"))}</span>
              <select class="input select-sm" onchange="gsWizSet('flow_cal_mode', this.value)">${optList(["checkbox", "skip", "force"], cfg.flow_cal_mode, "flow_cal_mode")}</select>
            </label>
            <label class="gs-field">
              <span>${esc(tr("Linia rozruchowa (Prime Line)", "Front Edge Prime Line"))}</span>
              <select class="input select-sm" onchange="gsWizSet('prime_line', this.value)">${optList(["factory", "short", "none"], cfg.prime_line, "prime_line")}</select>
            </label>
            <label class="gs-field">
              <span>${esc(tr("Docisk 1. warstwy PEI (Z-Offset)", "1st Layer PEI Z-Offset"))}</span>
              <select class="input select-sm" onchange="gsWizSet('pei_z_offset', this.value)">${optList(["-0.04", "-0.02", "0.00", "+0.02", "+0.04"], cfg.pei_z_offset, "pei_z_offset")}</select>
            </label>
          </div>

          <details class="gs-accordion" open>
            <summary>🚀 ${esc(tr("Start & Czujniki", "Start & Sensors"))}</summary>
            <div class="gs-chk-grid">
              ${chk("ams_load", tr("Ładowanie filamentu z AMS", "AMS Filament Loading"), tr("Zachowuje automatyczne pobranie szpuli z AMS na starcie (wyłącz tylko bez AMS).", "Keeps automatic AMS spool loading at start (disable only without AMS)."))}
              ${chk("parallel_preheat", tr("Równoległe grzanie stołu i dyszy", "Parallel Bed & Nozzle Preheat"), tr("Grzeje stół i dyszę jednocześnie zamiast po kolei (~45 s krótszy start).", "Heats bed & nozzle together instead of sequentially (~45s faster start)."))}
              ${chk("bed_heat_soak", tr("Wygrzewanie stołu (Heat Soak)", "Bed Heat Soak"), tr("Wyrównuje temperaturę stołu przed poziomowaniem (do dużych wydruków / PETG).", "Holds bed temp briefly before probing so heat evens out (large parts / PETG)."))}
              ${chk("vibration_sweep", tr("Test rezonansu (Input Shaper)", "Vibration Resonance Sweep"), tr("Krótki test drgań przed drukiem — można pominąć, jeśli drukarka stoi stabilnie.", "Pre-print vibration sweep — safe to skip if printer hasn't been moved."))}
              ${chk("nozzle_wipe", tr("Długie szorowanie dyszy", "Long Nozzle Wipe Scrub"), tr("Pełna fabryczna procedura czyszczenia dyszy na wycieraczce (~70 s wolniej).", "Full factory wiper scrub before printing (~70s slower start)."))}
              ${chk("tangle_detect", tr("Czujnik splątania AMS", "AMS Tangle Detection"), tr("Pauzuje druk przy wykryciu zablokowanej lub splątanej szpuli.", "Pauses print automatically if a tangled or jammed spool is detected."))}
              ${chk("plate_detect", tr("Wykrywanie płyty roboczej (QR)", "Build Plate QR Detection"), tr("Sprawdza kod QR na płycie (wyłącz dla zamienników PEO/PEY bez QR).", "Verifies plate QR code (disable for 3rd-party PEO/PEY plates without QR)."))}
              ${chk("clump_detect", tr("Detekcja gluta na dyszy", "Nozzle Clump Detection"), tr("Sprawdza czy na końcówce dyszy nie przykleił się kłębek plastiku.", "Checks for plastic blob buildup on the nozzle early in the print."))}
              ${chk("motor_noise_cancel", tr("Tłumienie hałasu silników", "Motor Noise Cancellation"), tr("Aktywne wyciszanie silników krokowych podczas druku (zalecane ON).", "Active stepper motor noise reduction during printing (recommended ON)."))}
              ${chk("logo_lamp", tr("Podświetlenie logo głowicy", "Toolhead Logo Light"), tr("Włącza lub gasi diodę LED na froncie głowicy.", "Toggles the front LED logo light on the toolhead."))}
              ${chk("clear_timelapse", tr("Wyłącz ruchy Timelapse", "Disable Timelapse Moves"), tr("Usuwa zjazdy głowicy pod zdjęcia poklatkowe — mniej nitek i szybszy druk.", "Strips timelapse camera parking moves — cleaner walls & faster print."))}
            </div>
          </details>

          <details class="gs-accordion" open>
            <summary>🔼 ${esc(tr("Z-Hop & Unikanie kolizji dyszy (Ekstruder)", "Z-Hop & Nozzle Clearance (Extruder)"))}</summary>
            <div class="gs-cat-pills sub" style="margin-bottom:10px">
              <button type="button" class="gs-pill ${(cfg.z_hop_height || "factory") === "factory" && (cfg.z_hop_type || "factory") === "factory" ? "active" : ""}" onclick="gsWizApplyZhopPreset('factory')">🛡️ ${esc(tr("Fabryczny", "Factory"))}</button>
              <button type="button" class="gs-pill ${cfg.z_hop_height === "0.4" && cfg.z_hop_type === "Spiral Lift" ? "active" : ""}" onclick="gsWizApplyZhopPreset('spiral_04')">🌀 ${esc(tr("PETG / Anty-nitka (0.4)", "PETG / Anti-String (0.4)"))}</button>
              <button type="button" class="gs-pill ${cfg.z_hop_height === "0.4" && cfg.z_hop_type === "Slope Lift" ? "active" : ""}" onclick="gsWizApplyZhopPreset('slope_04')">📐 ${esc(tr("PLA Silk / Gładkie szwy (0.4)", "PLA Silk / Smooth Seams (0.4)"))}</button>
              <button type="button" class="gs-pill ${cfg.z_hop_height === "0.6" && cfg.z_hop_type === "Spiral Lift" ? "active" : ""}" onclick="gsWizApplyZhopPreset('overhang_06')">🌊 ${esc(tr("Nawisy / Szorowanie (0.6)", "Overhangs / Scrape (0.6)"))}</button>
              <button type="button" class="gs-pill ${cfg.z_hop_height === "0.8" && cfg.z_hop_type === "Normal Lift" ? "active" : ""}" onclick="gsWizApplyZhopPreset('safe_08')">🏗️ ${esc(tr("Wysokie / Podpory (0.8)", "Tall / Supports (0.8)"))}</button>
              <button type="button" class="gs-pill ${cfg.z_hop_height === "0.2" && cfg.z_hop_type === "Spiral Lift" ? "active" : ""}" onclick="gsWizApplyZhopPreset('mini_02')">🔬 ${esc(tr("Miniatury / 0.2 mm", "Miniatures / 0.2 mm"))}</button>
              <button type="button" class="gs-pill ${cfg.z_hop_height === "0" ? "active" : ""}" onclick="gsWizApplyZhopPreset('off')">⬇️ ${esc(tr("Wyłączony (0 mm)", "Off (0 mm)"))}</button>
            </div>
            <div class="gs-form-grid">
              <label class="gs-field">
                <span>${esc(tr("Wysokość Z-Hop (z_hop)", "Z-Hop Height (z_hop)"))}</span>
                <select id="gs-wiz-zhop-h" class="input select-sm" onchange="gsWizSet('z_hop_height', this.value)">
                  ${optList(["factory", "0", "0.2", "0.4", "0.6", "0.8", "1", "1.2"], String(cfg.z_hop_height ?? "factory"), "z_hop_height")}
                </select>
              </label>
              <label class="gs-field" id="gs-wiz-zhop-type-wrap" style="opacity:${String(cfg.z_hop_height ?? "factory") === "0" ? "0.5" : "1"}">
                <span>${esc(tr("Typ Z-Hop (z_hop_types)", "Z-Hop Type (z_hop_types)"))}</span>
                <select id="gs-wiz-zhop-type" class="input select-sm" ${String(cfg.z_hop_height ?? "factory") === "0" ? "disabled" : ""} onchange="gsWizSet('z_hop_type', this.value)">
                  ${optList(["factory", "Auto Lift", "Spiral Lift", "Slope Lift", "Normal Lift"], String(cfg.z_hop_type ?? "factory"), "z_hop_type")}
                </select>
              </label>
              <label class="gs-field" id="gs-wiz-zhop-above-wrap" style="opacity:${String(cfg.z_hop_height ?? "factory") === "0" ? "0.5" : "1"}">
                <span>${esc(tr("Podnoś Z tylko powyżej (retract_lift_above)", "Only Lift Z Above (retract_lift_above)"))}</span>
                <select id="gs-wiz-zhop-above" class="input select-sm" ${String(cfg.z_hop_height ?? "factory") === "0" ? "disabled" : ""} onchange="gsWizSet('z_hop_above', this.value)">
                  ${optList(["0", "0.16", "0.2", "0.4", "0.6", "1"], String(cfg.z_hop_above ?? "0"), "z_hop_above")}
                </select>
              </label>
              <label class="gs-field" id="gs-wiz-zhop-below-wrap" style="opacity:${String(cfg.z_hop_height ?? "factory") === "0" ? "0.5" : "1"}">
                <span>${esc(tr("Podnoś Z tylko poniżej (mm, 0 = bez limitu)", "Only Lift Z Below (mm, 0 = no limit)"))}</span>
                <input id="gs-wiz-zhop-below" type="number" class="input select-sm" min="0" max="350" step="1" ${String(cfg.z_hop_height ?? "factory") === "0" ? "disabled" : ""} value="${Number(cfg.z_hop_below || 0)}" oninput="gsWizSet('z_hop_below', String(Math.max(0, Math.min(350, Number(this.value || 0)))))" />
              </label>
            </div>
            <div class="muted-line" style="margin-top:8px;font-size:0.78rem;line-height:1.5">
              <strong>💡 ${esc(tr("Który tryb Z-Hop do czego?", "Which Z-Hop mode for what?"))}</strong><br />
              • <b>Spiral Lift (0.4 mm)</b> — ${esc(tr("PETG, PLA z wieloma przejazdami, figurki (spirala ukręca i zrywa nitki)", "PETG, multi-island PLA, figurines (spiral twists off strings)"))}.<br />
              • <b>Slope Lift (0.4 mm)</b> — ${esc(tr("PLA Silk / Glossy, modele ozdobne (płynny skośny podjazd = brak kropek na szwie)", "PLA Silk / Glossy, decorative shells (angled ramp = cleaner seams)"))}.<br />
              • <b>Normal Lift (0.8 mm)</b> — ${esc(tr("wysokie/wąskie wieże i podpory drzewiaste (pionowy skok chroni przed strąceniem)", "tall/thin towers & tree supports (vertical lift prevents knock-overs)"))}.<br />
              • <b>0 mm (OFF) / 0.2 mm</b> — ${esc(tr("0 mm do płaskich modeli PLA; 0.2 mm Spiral pod dyszę 0.2 mm i miniatury", "0 mm for flat PLA; 0.2 mm Spiral for 0.2 mm nozzle & miniatures"))}.
            </div>
          </details>

          <details class="gs-accordion" open>
            <summary>🎵 ${esc(tr("Melodie Start / Koniec & Zakończenie druku", "Melodies & End G-code"))}</summary>
            <div class="gs-form-grid">
              <label class="gs-field">
                <span>${esc(tr("Melodia startowa", "Start Melody"))}</span>
                <select class="input select-sm" onchange="gsWizSet('start_melody', this.value)">${optList(melOpts, cfg.start_melody)}</select>
              </label>
              <label class="gs-field">
                <span>${esc(tr("Głośność startu", "Start Volume"))}: <b id="gs-wiz-svol-lbl">${cfg.start_melody_volume}%</b></span>
                <input type="range" min="10" max="100" step="5" value="${cfg.start_melody_volume}" oninput="gsWizSet('start_melody_volume', Number(this.value))" />
              </label>
              <label class="gs-field">
                <span>${esc(tr("Melodia końcowa", "End Melody"))}</span>
                <select class="input select-sm" onchange="gsWizSet('end_melody', this.value)">${optList(melOpts, cfg.end_melody)}</select>
              </label>
              <label class="gs-field">
                <span>${esc(tr("Głośność końca", "End Volume"))}: <b id="gs-wiz-evol-lbl">${cfg.end_melody_volume}%</b></span>
                <input type="range" min="10" max="100" step="5" value="${cfg.end_melody_volume}" oninput="gsWizSet('end_melody_volume', Number(this.value))" />
              </label>
              <label class="gs-field" id="gs-wiz-end-bed-wrap" style="opacity:${(cfg.wait_bed_cool || cfg.slow_anneal_cooldown || cfg.auto_eject) ? "0.55" : "1"}">
                <span>${esc(tr("Grzanie stołu po druku", "Bed Heater After Print"))}${(cfg.wait_bed_cool || cfg.slow_anneal_cooldown || cfg.auto_eject) ? ` <em style="font-weight:400;font-size:0.74rem">(${esc(tr("wyłączone przez chłodzenie / Auto-Eject", "overridden by cooling / Auto-Eject"))})</em>` : ""}</span>
                <select id="gs-wiz-end-bed" class="input select-sm" ${(cfg.wait_bed_cool || cfg.slow_anneal_cooldown || cfg.auto_eject) ? "disabled" : ""} onchange="gsWizSet('end_bed_mode', this.value)">${optList(["off", "warm_55", "warm_70"], cfg.end_bed_mode, "end_bed_mode")}</select>
              </label>
              <label class="gs-field">
                <span>${esc(tr("Prędkość od 2. warstwy", "Print Speed from Layer 2"))}</span>
                <select class="input select-sm" onchange="gsWizSet('layer2_speed', this.value)">${optList(["100%", "50%", "124%", "166%"], cfg.layer2_speed, "layer2_speed")}</select>
              </label>
              <label class="gs-field" id="gs-wiz-cool-temp-wrap" style="opacity:${cfg.wait_bed_cool ? "1" : "0.5"}">
                <span>❄️ ${esc(tr("Tryb chłodzenia CZASOWEGO (autonomiczne G-code)", "Timed Cooling Mode (Autonomous G-code)"))}</span>
                <select id="gs-wiz-cool-temp" class="input select-sm" ${cfg.wait_bed_cool ? "" : "disabled"} onchange="gsWizSet('wait_bed_cool_temp', this.value)">${optList(["90s", "45", "42", "39", "35"], String(cfg.wait_bed_cool_temp || "39"), "wait_bed_cool_temp")}</select>
              </label>
              <label class="gs-field" id="gs-wiz-cool-sec-wrap" style="opacity:${cfg.wait_bed_cool ? "1" : "0.5"}">
                <span>⏱️ ${esc(tr("Własny czas nadmuchu (s, 0 = wg trybu wyżej)", "Custom Fan Duration (s, 0 = use mode above)"))}</span>
                <input id="gs-wiz-cool-sec" type="number" class="input select-sm" min="0" max="1800" step="15" ${cfg.wait_bed_cool ? "" : "disabled"} value="${Number(cfg.wait_bed_cool_sec || 0)}" oninput="gsWizSet('wait_bed_cool_sec', Number(this.value || 0))" />
              </label>
            </div>
            <div class="gs-chk-grid" style="margin-top:8px">
              ${chk("ams_unload_end", tr("Cofnij filament do AMS po druku", "Unload Filament to AMS at End"), tr("Odcina i zwija filament z powrotem do AMS po zakończeniu wydruku.", "Cuts and retracts filament back into AMS when print finishes."))}
              ${chk("anti_ooze_tip", tr("Czysta końcówka (Anty-nitka / Anti-Ooze)", "Anti-Ooze Clean Tip"), tr("Bezpieczna retrakcja -3 mm nad zsypem (łącznie -4.8 mm — bez ryzyka zatkania hotendu), natychmiastowe wyłączenie grzałki (M104 S0 + 6 s na spadek ciśnienia) i 3× strzepnięcie na wycieraczce.", "Safe -3 mm retract over chute (-4.8 mm total — zero clog risk), instant heater off (M104 S0 + 6 s pressure drop) & 3× snap wipe on wiper."))}
              ${chk("present_print", tr("Wysuń stół z wydrukiem", "Present Print Forward"), tr("Bezpiecznie odjeżdża głowicą poza stół i wysuwa płytę do przodu.", "Clears toolhead off-bed and slides plate forward for easy removal."))}
              ${chk("wait_bed_cool", tr("❄️ Chłodzenie CZASOWE w G-code (Autonomiczne / Bez PC)", "❄️ Timed Cooling in G-code (Autonomous / No PC)"), tr("Autonomiczny nadmuch +10 mm nad modelem w G-code (bez M190 R). Działa w 100% przez Bambu Cloud i przy wyłączonym PC!", "Autonomous +10 mm G-code fan blow (no M190 R). Works 100% with Bambu Cloud and even when PC is off!"))}
              ${chk("slow_anneal_cooldown", tr("🌡️ Powolne studzenie Anti-Warp (55°C przez 2 min)", "🌡️ Slow Anneal Anti-Warp (55°C for 2 min)"), tr("Najpierw wyłącza wentylator i trzyma stół na 55°C przez 2 min (odpręża grube PETG), dopiero potem uruchamia chłodzenie.", "First holds bed at 55°C for 2 min with fan OFF (relieves thick PETG warp), then cools down."))}
              ${chk("end_lamp_blink", tr("Mignij 3× lampką LED na koniec", "Blink LED 3× on Finish"), tr("Ciche powiadomienie wizualne — 3× mrugnięcie LED-em na zakończenie wydruku.", "Silent visual alert — flashes camera/chamber LED 3× when print finishes."))}
              ${chk("end_showcase_pose", tr("Poza wystawowa (Showcase)", "Showcase Camera Pose"), tr("Parkuje głowicę z boku i zapala światło, by kamera dobrze widziała model.", "Parks toolhead aside with light on for a clean finished-print camera view."))}
              ${chk("auto_eject", tr("Auto-Eject — miękki zrzut M17 Y0.3 (⚠️ eksperymentalne)", "Auto-Eject — Soft-Torque M17 Y0.3 (⚠️ experimental)"), tr("Po schłodzeniu obniża moc silnika Y do 30% (odpuści przy oporze!), zsuwa mały model PLA, podnosi Z i bazuje Y (G28 Y). Wyklucza Prezentację i Pozę Foto.", "After cooldown drops Y-motor to 30% torque (stalls gently if stuck!), pushes small PLA part off, lifts Z & re-homes Y (G28 Y). Disables Present/Showcase."))}
            </div>
          </details>
        </div>

        <div class="card gs-wiz-preview-col">
          <div class="card-header" style="margin-bottom:10px">
            <h3>👁️ ${esc(tr("Podgląd na żywo & Zapis", "Live Preview & Save"))}</h3>
            <div class="btn-row wrap">
              <button type="button" class="btn btn-secondary btn-sm" onclick="gsWizRefresh()">🔄 ${esc(tr("Odśwież", "Refresh"))}</button>
              ${
                gs.wizEditingPath
                  ? `<button type="button" class="btn btn-primary btn-sm" onclick="gsWizSave(true)">💾 ${esc(tr("Nadpisz profil", "Overwrite Profile"))}</button>
                     <button type="button" class="btn btn-secondary btn-sm" onclick="gsWizSave(false)">📋 ${esc(tr("Zapisz jako kopię", "Save as Copy"))}</button>`
                  : `<button type="button" class="btn btn-primary btn-sm" onclick="gsWizSave(false)">💾 ${esc(tr("Zapisz w Bambu Studio", "Save to Bambu Studio"))}</button>`
              }
            </div>
          </div>
          <div id="gs-wiz-preview-pane"></div>

          <div class="gs-cli-test-box" id="gs-wiz-apply-box" style="margin-top:12px">
            <div style="font-weight:600;font-size:0.84rem;margin-bottom:6px">⚡ ${esc(tr("Zastosuj konfigurację Kreatora bezpośrednio do pliku (.3mf / .gcode)", "Apply Wizard Config Directly to a File (.3mf / .gcode)"))}</div>
            <div class="row wrap" style="gap:8px;align-items:center">
              <input type="file" id="gs-wiz-apply-file" accept=".3mf,.gcode" class="input select-sm" style="flex:1;min-width:200px" />
              <button type="button" class="btn btn-secondary btn-sm" onclick="gsWizApplyFile(true)">👁️ ${esc(tr("Podgląd zmian (Dry-Run)", "Preview Diff (Dry-Run)"))}</button>
              <button type="button" class="btn btn-primary btn-sm" onclick="gsWizApplyFile(false)">⚡ ${esc(tr("Zastosuj i Pobierz", "Apply & Download"))}</button>
            </div>
            <div id="gs-wiz-apply-result" style="margin-top:8px">${gsBuildWizApplyResultHtml()}</div>
          </div>

          ${
            c.bambu_studio_installed
              ? `<div class="gs-cli-test-box">
                  <div class="gs-field">
                    <span>🧪 ${esc(tr("Test składni w Bambu Studio CLI (wybierz przykładowy .3mf)", "Syntax Test in Bambu CLI (pick sample .3mf)"))}</span>
                    <div class="row wrap" style="gap:8px;align-items:center">
                      <input type="file" id="gs-wiz-cli-file" accept=".3mf" class="input select-sm" style="flex:1;min-width:180px" />
                      <button type="button" class="btn btn-secondary btn-sm" onclick="gsWizTestCli()">🧪 ${esc(tr("Test CLI", "Run CLI Test"))}</button>
                    </div>
                  </div>
                  <div id="gs-wiz-cli-out" class="muted-line"></div>
                </div>`
              : ""
          }
        </div>
      </div>
    `;
    updateWizardPreviewPane();
  }

  function gsBuildWizApplyResultHtml() {
    const r = gs.wizApplyResult;
    if (!r) return "";
    const grade = (r.safety_after && r.safety_after.grade) || "PASS";
    const gradeColor = grade === "FAIL" ? "#f87171" : (grade === "WARN" ? "#fbbf24" : "#4ade80");
    const diffHtml = (r.diff_lines && r.diff_lines.length)
      ? `<pre class="gs-code-area" style="max-height:210px;margin-top:6px;font-size:0.74rem">${r.diff_lines.map((ln) => {
          if (ln.startsWith("+")) return `<span style="color:#4ade80">${esc(ln)}</span>`;
          if (ln.startsWith("-")) return `<span style="color:#f87171">${esc(ln)}</span>`;
          if (ln.startsWith("@@")) return `<span style="color:#38bdf8">${esc(ln)}</span>`;
          return esc(ln);
        }).join("\n")}</pre>`
      : "";
    const cfgDiffHtml = (r.config_diffs && r.config_diffs.length)
      ? `<div class="gs-wiz-logs" style="margin-top:6px">${r.config_diffs.map((d) => `<span class="gs-kv">${esc(d.key)}: ${esc(d.before)} → <b>${esc(d.after)}</b></span>`).join("")}</div>`
      : "";
    const warnItems = [];
    if (Array.isArray(r.safety_warnings)) {
      r.safety_warnings.forEach((w) => warnItems.push(`⚠️ ${esc(w)}`));
    }
    if (r.safety_after && Array.isArray(r.safety_after.checks)) {
      r.safety_after.checks
        .filter((ck) => ck && ck.status && ck.status !== "ok")
        .forEach((ck) => warnItems.push(`${ck.status === "fail" ? "🔴" : "🟡"} ${esc(isPl() ? (ck.detail_pl || ck.name_pl || ck.id) : (ck.detail_en || ck.name_en || ck.id))}`));
    }
    const warnHtml = warnItems.length
      ? `<div style="margin-top:6px;padding:6px 8px;border-radius:8px;background:rgba(251,191,36,0.1);border:1px solid rgba(251,191,36,0.35);font-size:0.76rem;line-height:1.4">${warnItems.join("<br>")}</div>`
      : "";
    return `<div class="gs-result-box" style="margin-top:6px">
      <div class="row wrap" style="justify-content:space-between;align-items:center;gap:8px">
        <div>
          <strong>${r.dry_run ? "👁️ " + esc(tr("Podgląd Dry-Run (plik niezmieniony)", "Dry-Run Preview (file unchanged)")) : "✅ " + esc(r.output_filename || "OK")}</strong>
          <span class="gs-kv" style="margin-left:6px;color:${gradeColor}">🛡️ X-Ray: ${esc(grade)}</span>
          ${r.saved_sec ? `<span class="gs-kv">⚡ ~${Math.round(r.saved_sec)} s</span>` : ""}
          ${r.est_waste_saved_g ? `<span class="gs-kv">🧵 ~${Number(r.est_waste_saved_g).toFixed(2)} g</span>` : ""}
        </div>
        ${!r.dry_run && r.download_url ? `<a class="btn btn-primary btn-xs" href="${esc(r.download_url)}" download="${esc(r.output_filename || "")}">⬇️ ${esc(tr("Pobierz plik", "Download File"))}</a>` : ""}
      </div>
      ${warnHtml}
      ${cfgDiffHtml}
      ${diffHtml}
    </div>`;
  }

  window.gsWizCopyActiveCode = async function () {
    const pv = gs.wizPreview;
    if (!pv) return;
    const gcodes = pv.gcodes || pv;
    const hasManualTab = gs.wizManualEdit && typeof gs.wizOverrides[gs.wizCodeTab] === "string";
    const activeCode = hasManualTab ? gs.wizOverrides[gs.wizCodeTab] : (gcodes[gs.wizCodeTab] || "");
    if (!activeCode.trim()) return showToast(tr("Brak kodu G-code w tej zakładce.", "No G-code in this tab."), "warn");
    try {
      await navigator.clipboard.writeText(activeCode);
      showToast(tr("📋 Skopiowano G-code do schowka!", "📋 Copied G-code to clipboard!"));
    } catch (_) {
      showToast(tr("Nie udało się skopiować — zaznacz tekst ręcznie.", "Copy failed — select text manually."), "warn");
    }
  };

  window.gsWizSyncFromActivePrinter = function () {
    const _appState = typeof state !== "undefined" ? state : (typeof window.state !== "undefined" ? window.state : null);
    const dash = (_appState && _appState.dashboard) ? _appState.dashboard : null;
    const actPr = dash && dash.printer ? dash.printer : null;
    if (!actPr || !gs.wizConfig || !gs.catalog) return;
    const model = String(actPr.model || actPr.name || "").toLowerCase();
    const printers = gs.catalog.available_printers || [];
    let match = null;
    if (model.includes("a1 mini") || model.includes("a1m")) match = printers.find((p) => p.toLowerCase().includes("a1 mini") && p.includes("0.4"));
    else if (model.includes("h2d")) match = printers.find((p) => p.toLowerCase().includes("h2d") && p.includes("0.4"));
    else if (model.includes("x1e")) match = printers.find((p) => p.toLowerCase().includes("x1e") && p.includes("0.4"));
    else if (model.includes("x1")) match = printers.find((p) => p.toLowerCase().includes("x1") && p.includes("0.4"));
    else if (model.includes("p1s")) match = printers.find((p) => p.toLowerCase().includes("p1s") && p.includes("0.4"));
    else if (model.includes("p1p")) match = printers.find((p) => p.toLowerCase().includes("p1p") && p.includes("0.4"));
    else if (model.includes("a1")) match = printers.find((p) => p.toLowerCase().includes("bambu lab a1 0.4"));
    if (match) {
      gs.wizConfig.base_printer = match;
      showToast(`🖨️ ${tr("Dopasowano drukarkę", "Matched printer")}: ${match}`);
      renderGcodeStudio();
      refreshWizardPreview();
    } else {
      showToast(tr("Nie znaleziono pasującego szablonu 0.4 mm.", "No matching 0.4 mm template found."), "warn");
    }
  };

  window.gsWizSaveCustomTemplate = async function () {
    if (!gs.wizConfig) return;
    const name = window.prompt(tr("Nazwa własnego szablonu Kreatora:", "Custom Wizard template name:"), gs.wizConfig.profile_name || "Mój szablon");
    if (!name || !name.trim()) return;
    try {
      const res = await gsFetch("/api/gcode-studio/wizard/templates", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim(), config: gs.wizConfig }),
      });
      if (gs.catalog) gs.catalog.custom_wizard_templates = res.templates || {};
      showToast(`⭐ ${tr("Zapisano szablon Kreatora", "Saved Wizard template")}: ${name.trim()}`);
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  window.gsWizApplyCustomTemplate = function (name) {
    const tpl = ((gs.catalog && gs.catalog.custom_wizard_templates) || {})[name];
    if (!tpl) return;
    const keepName = gs.wizEditingPath ? gs.wizConfig?.profile_name : null;
    const keepPrinter = gs.wizConfig?.base_printer || null;
    gs.wizConfig = Object.assign({}, gs.wizConfig || {}, tpl);
    if (keepName) gs.wizConfig.profile_name = keepName;
    if (keepPrinter && !tpl.base_printer) gs.wizConfig.base_printer = keepPrinter;
    gs.wizManualEdit = false;
    gs.wizOverrides = {};
    showToast(`⭐ ${tr("Wczytano szablon", "Loaded template")}: ${name}`);
    renderGcodeStudio();
    refreshWizardPreview();
  };

  window.gsWizDeleteCustomTemplate = async function (name) {
    if (!window.confirm(tr(`Usunąć szablon „${name}”?`, `Delete template '${name}'?`))) return;
    try {
      const res = await gsFetch(`/api/gcode-studio/wizard/templates/${encodeURIComponent(name)}`, { method: "DELETE" });
      if (gs.catalog) gs.catalog.custom_wizard_templates = res.templates || {};
      showToast(tr("Usunięto szablon.", "Template deleted."));
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  window.gsWizApplyFile = async function (dryRun) {
    if (!gs.wizConfig) return;
    const fInp = document.getElementById("gs-wiz-apply-file");
    const file = fInp && fInp.files && fInp.files[0];
    if (!file) {
      return showToast(tr("Wybierz najpierw plik .3mf lub .gcode.", "Select a .3mf or .gcode file first."), "warn");
    }
    const fd = new FormData();
    fd.append("config_json", JSON.stringify(gs.wizConfig));
    const ov = getActiveWizardOverrides();
    if (ov) fd.append("override_gcodes_json", JSON.stringify(ov));
    fd.append("dry_run", dryRun ? "true" : "false");
    fd.append("file", file);
    try {
      showToast(dryRun ? tr("Generowanie podglądu Dry-Run…", "Generating Dry-Run preview…") : tr("Aplikowanie Kreatora do pliku…", "Applying Wizard to file…"));
      const res = await gsFetch("/api/gcode-studio/wizard/apply-file", { method: "POST", body: fd });
      gs.wizApplyResult = res;
      const box = document.getElementById("gs-wiz-apply-result");
      if (box) box.innerHTML = gsBuildWizApplyResultHtml();
      showToast(dryRun ? tr("👁️ Podgląd Dry-Run gotowy!", "👁️ Dry-Run preview ready!") : tr("✅ Plik zmodyfikowany — gotowy do pobrania!", "✅ File patched — ready to download!"));
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  window.gsWizEnableHybridCool = function () {
    if (!gs.wizConfig) return;
    gs.wizConfig.wait_bed_cool = true;
    gs.wizConfig.cool_park_center = false;
    gs.wizConfig.post_fan_cool_90s = false;
    gs.wizConfig.end_bed_mode = "off";
    renderGcodeStudio();
    gsWizRefresh();
  };

  window.gsWizSet = function (key, val) {
    if (!gs.wizConfig) return;
    gs.wizConfig[key] = val;
    gs.wizConfig.cool_park_center = false;
    const syncChk = (k, v) => {
      gs.wizConfig[k] = v;
      const el = document.querySelector(`input[data-wiz-key="${k}"]`);
      if (el) el.checked = !!v;
    };
    if (key === "auto_eject" && val) {
      syncChk("present_print", false);
      syncChk("end_showcase_pose", false);
      gs.wizConfig.end_bed_mode = "off";
    } else if ((key === "present_print" || key === "end_showcase_pose") && val) {
      syncChk("auto_eject", false);
      if (key === "present_print") syncChk("end_showcase_pose", false);
      if (key === "end_showcase_pose") syncChk("present_print", false);
    }
    if (key === "wait_bed_cool" || key === "wait_bed_cool_temp" || key === "wait_bed_cool_sec") {
      gs.wizConfig.post_fan_cool_90s = false;
    }
    if (
      key === "wait_bed_cool" ||
      key === "slow_anneal_cooldown" ||
      key === "auto_eject" ||
      key === "present_print" ||
      key === "end_showcase_pose"
    ) {
      const coolOn = !!gs.wizConfig.wait_bed_cool;
      const anyCool = coolOn || !!gs.wizConfig.slow_anneal_cooldown || !!gs.wizConfig.auto_eject;
      const ct = document.getElementById("gs-wiz-cool-temp");
      const cs = document.getElementById("gs-wiz-cool-sec");
      const eb = document.getElementById("gs-wiz-end-bed");
      const ctw = document.getElementById("gs-wiz-cool-temp-wrap");
      const csw = document.getElementById("gs-wiz-cool-sec-wrap");
      const ebw = document.getElementById("gs-wiz-end-bed-wrap");
      if (ct) ct.disabled = !coolOn;
      if (cs) cs.disabled = !coolOn;
      if (ctw) ctw.style.opacity = coolOn ? "1" : "0.5";
      if (csw) csw.style.opacity = coolOn ? "1" : "0.5";
      if (eb) eb.disabled = anyCool;
      if (ebw) ebw.style.opacity = anyCool ? "0.55" : "1";
    }
    if (key === "z_hop_height") {
      const zOff = String(val) === "0";
      for (const [id, wid] of [
        ["gs-wiz-zhop-type", "gs-wiz-zhop-type-wrap"],
        ["gs-wiz-zhop-above", "gs-wiz-zhop-above-wrap"],
        ["gs-wiz-zhop-below", "gs-wiz-zhop-below-wrap"],
      ]) {
        const el = document.getElementById(id);
        const wr = document.getElementById(wid);
        if (el) el.disabled = zOff;
        if (wr) wr.style.opacity = zOff ? "0.5" : "1";
      }
    }
    if (key === "start_melody") gs.wizConfig.start_sound = val !== "Cisza (Mute)";
    if (key === "end_melody") gs.wizConfig.end_sound = val !== "Cisza (Mute)";
    if (key === "start_melody_volume") {
      const el = document.getElementById("gs-wiz-svol-lbl");
      if (el) el.textContent = `${val}%`;
    }
    if (key === "end_melody_volume") {
      const el = document.getElementById("gs-wiz-evol-lbl");
      if (el) el.textContent = `${val}%`;
    }
    scheduleWizardPreview();
  };
  window.gsWizApplyZhopPreset = function (presetKey) {
    if (!gs.wizConfig) return;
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
    Object.assign(gs.wizConfig, p);
    renderGcodeStudio();
    refreshWizardPreview();
  };
  window.gsWizToggleManual = function (en) {
    gs.wizManualEdit = !!en;
    if (!en) gs.wizOverrides = {};
    updateWizardPreviewPane();
  };
  window.gsWizResetManual = function () {
    gs.wizOverrides = {};
    updateWizardPreviewPane();
    showToast(tr("Przywrócono G-code z opcji kreatora.", "Restored G-code from wizard options."));
  };
  window.gsWizManualInput = function (val) {
    if (!gs.wizManualEdit) return;
    gs.wizOverrides[gs.wizCodeTab] = val;
  };
  window.gsWizApplyTemplate = function (tname) {
    const tpl = (gs.catalog.wizard_templates || {})[tname];
    if (!tpl) return;
    const keepName = gs.wizEditingPath ? gs.wizConfig?.profile_name : null;
    const keepPrinter = gs.wizConfig?.base_printer || null;
    gs.wizConfig = Object.assign({}, tpl);
    if (keepName) gs.wizConfig.profile_name = keepName;
    else gs.wizConfig.profile_name = localizeDefaultProfileName(gs.wizConfig.profile_name);
    if (keepPrinter) gs.wizConfig.base_printer = keepPrinter;
    gs.wizOverrides = {};
    gs.wizPreview = null;
    renderGcodeStudio();
    refreshWizardPreview();
  };
  window.gsWizNewMode = function () {
    gs.wizEditingPath = null;
    gs.wizEditingName = "";
    gs.wizLoadNotes = [];
    gs.wizManualEdit = false;
    gs.wizOverrides = {};
    gs.wizPreview = null;
    gs.wizConfig = Object.assign({}, gs.catalog?.wizard_default || {});
    gs.wizConfig.profile_name = localizeDefaultProfileName(gs.wizConfig.profile_name);
    renderGcodeStudio();
    refreshWizardPreview();
  };
  window.gsWizLoadSelected = function () {
    const sel = document.getElementById("gs-wiz-load-sel");
    if (!sel || !sel.value) {
      return showToast(tr("Wybierz istniejący profil z listy.", "Select an existing profile from the list."), "error");
    }
    window.gsMgrOpenInWizard(sel.value);
  };
  window.gsWizDeleteCurrent = async function () {
    if (!gs.wizEditingPath) return;
    const nm = gs.wizEditingName || gs.wizConfig?.profile_name || "profile";
    if (!window.confirm(`${tr("Usunąć profil drukarki z Bambu Studio", "Delete printer profile from Bambu Studio")} "${nm}"?`)) return;
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_path: gs.wizEditingPath }),
      });
      const msg =
        res.deleted === "queued_cloud_delete"
          ? tr("Oznaczono profil do usunięcia w Bambu Cloud Sync — zniknie po restarcie Bambu Studio.", "Marked for Bambu Cloud Sync deletion — will disappear after restarting Bambu Studio.")
          : tr("Usunięto profil drukarki.", "Printer profile deleted.");
      showToast(msg);
      gs.wizEditingPath = null;
      gs.wizEditingName = "";
      gs.wizLoadNotes = [];
      await loadProfileManager();
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsSetWizCodeTab = function (tab) {
    gs.wizCodeTab = tab;
    updateWizardPreviewPane();
  };
  window.gsWizRefresh = refreshWizardPreview;
  window.gsWizSave = async function (overwriteExisting) {
    if (!gs.wizConfig) return;
    const payload = {
      config: gs.wizConfig,
      override_gcodes: getActiveWizardOverrides(),
    };
    if (overwriteExisting && gs.wizEditingPath) {
      payload.editing_path = gs.wizEditingPath;
    }
    try {
      const res = await gsFetch("/api/gcode-studio/wizard/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (res.primary_path) {
        gs.wizEditingPath = res.primary_path;
        gs.wizEditingName = gs.wizConfig.profile_name;
      }
      const actionLbl = res.overwrote_existing
        ? tr("Zaktualizowano istniejący profil", "Updated existing profile")
        : tr("Zapisano nowy profil kreatora", "Saved new wizard profile");
      showToast(
        `${actionLbl} (${res.saved_paths.length} ${tr("plik(i)", "file(s)")})!` +
          (res.bambu_running ? tr(" Uruchom ponownie Bambu Studio.", " Restart Bambu Studio.") : "")
      );
      await loadProfileManager();
      if (gs.subView === "wizard") renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsWizTestCli = async function () {
    const cliFile = document.getElementById("gs-wiz-cli-file")?.files?.[0] || document.getElementById("gs-wiz-apply-file")?.files?.[0];
    if (!cliFile || !/\.3mf$/i.test(cliFile.name || "")) {
      return showToast(tr("Wybierz przykładowy plik .3mf do testu CLI.", "Select a sample .3mf file for CLI test."), "error");
    }
    const out = document.getElementById("gs-wiz-cli-out");
    if (out) out.textContent = tr("Uruchamianie testu w bambu-studio.exe CLI…", "Running Bambu CLI test…");
    const fd = new FormData();
    fd.append("config_json", JSON.stringify(gs.wizConfig));
    const overrides = getActiveWizardOverrides();
    if (overrides) fd.append("override_gcodes_json", JSON.stringify(overrides));
    fd.append("file", cliFile);
    try {
      const res = await gsFetch("/api/gcode-studio/wizard/test-cli", { method: "POST", body: fd });
      if (out) {
        const cliMsg = res.ok
          ? (res.summary || res.message || `${tr("Sukces CLI! Czas modelu", "CLI OK! Model time")}: ${res.model_time || "—"} • ${tr("Łącznie", "Total")}: ${res.total_time || "—"}`)
          : (res.error || res.message || JSON.stringify(res));
        out.textContent = (res.ok ? "✅ " : "❌ ") + cliMsg;
      }
    } catch (err) {
      if (out) out.textContent = "❌ " + err.message;
    }
  };

  // =========================================================================
  // VIEW 4: BAMBU STUDIO PROFILE MANAGER (FULL IN-PLACE EDITING)
  // =========================================================================
  async function loadProfileManager() {
    const seq = ++gs.mgrSeq;
    gs.mgrLoading = true;
    try {
      const nextData = await gsFetch("/api/gcode-studio/profiles");
      if (seq !== gs.mgrSeq) return;
      gs.mgrData = nextData;
      if (gs.mgrData && gs.mgrData.profiles) {
        const allValidPaths = new Set();
        ["machine", "filament", "process"].forEach((k) => {
          (gs.mgrData.profiles[k] || []).forEach((p) => allValidPaths.add(p.path));
        });
        gs.mgrSelectedPaths.forEach((p) => {
          if (!allValidPaths.has(p)) gs.mgrSelectedPaths.delete(p);
        });
        if (gs.mgrEditing && !allValidPaths.has(gs.mgrEditing.path)) {
          gs.mgrEditing = null;
        }
        if (gs.wizEditingPath && !allValidPaths.has(gs.wizEditingPath)) {
          gs.wizEditingPath = null;
          gs.wizEditingName = "";
        }
        if (gs.catalog) {
          gs.catalog.user_printer_profiles = (gs.mgrData.profiles.machine || []).map((p) => ({
            name: p.name,
            path: p.path,
          }));
        }
      }
      if (gs.subView === "manager") renderGcodeStudio();
    } catch (err) {
      if (seq === gs.mgrSeq) showToast(err.message, "error");
    } finally {
      if (seq === gs.mgrSeq) gs.mgrLoading = false;
    }
  }

  function firstVal(data, key) {
    if (!data || data[key] == null) return "";
    const v = data[key];
    return Array.isArray(v) ? String(v[0] != null ? v[0] : "") : String(v);
  }

  function getFilteredMgrList() {
    if (!gs.mgrData) return [];
    const profs = gs.mgrData.profiles || { machine: [], filament: [], process: [] };
    const q = gs.mgrSearch.trim().toLowerCase();
    return (profs[gs.mgrTab] || []).filter((p) => {
      if (gs.mgrTab === "filament" && gs.mgrHideBambuSpool && p.is_bambuspool) return false;
      if (!q) return true;
      return `${p.name || ""} ${p.inherits || ""} ${p.summary || ""} ${p.path || ""}`.toLowerCase().includes(q);
    });
  }

  function riskBadgeHtml(risk) {
    if (risk === "danger") return `<span class="gs-badge gs-badge-danger">🔴 ${esc(tr("Uwaga / Błąd", "Alert"))}</span>`;
    if (risk === "warn") return `<span class="gs-badge gs-badge-warn">🟡 ${esc(tr("Ostrożnie", "Caution"))}</span>`;
    return "";
  }

  function renderMgrEditorPanel() {
    const ed = gs.mgrEditing;
    if (!ed) return "";
    const d = ed.data || {};
    const draft = ed.draftParams || {};
    const isRaw = ed.tab === "raw" || ed.kind === "machine";

    const filFields = [
      { k: "nozzle_temperature", lbl: tr("Temp. dyszy (°C)", "Nozzle Temp (°C)"), ph: "220" },
      { k: "nozzle_temperature_initial_layer", lbl: tr("Dysza 1. warstwa (°C)", "Nozzle 1st Layer (°C)"), ph: "220" },
      { k: "textured_plate_temp", lbl: tr("Stół Textured PEI (°C)", "Textured PEI Bed (°C)"), ph: "65" },
      { k: "textured_plate_temp_initial_layer", lbl: tr("Stół 1. warstwa (°C)", "Bed 1st Layer (°C)"), ph: "65" },
      { k: "hot_plate_temp", lbl: tr("Stół Gładki / High Temp (°C)", "Smooth/High Temp Bed (°C)"), ph: "60" },
      { k: "filament_flow_ratio", lbl: tr("Flow Ratio", "Flow Ratio"), ph: "0.98" },
      { k: "filament_max_volumetric_speed", lbl: tr("Max przepływ (mm³/s)", "Max Volumetric (mm³/s)"), ph: "21" },
      { k: "pressure_advance", lbl: tr("Pressure Advance (K)", "Pressure Advance (K)"), ph: "0.02" },
      { k: "filament_cost", lbl: tr("Cena (PLN/kg)", "Cost (/kg)"), ph: "65" },
      { k: "fan_min_speed", lbl: tr("Wentylator min (%)", "Fan Min (%)"), ph: "70" },
      { k: "fan_max_speed", lbl: tr("Wentylator max (%)", "Fan Max (%)"), ph: "100" },
      { k: "slow_down_layer_time", lbl: tr("Min. czas warstwy (s)", "Min Layer Time (s)"), ph: "6" },
    ];

    const procFields = [
      { k: "layer_height", lbl: tr("Wysokość warstwy (mm)", "Layer Height (mm)"), ph: "0.20" },
      { k: "initial_layer_print_height", lbl: tr("1. warstwa (mm)", "First Layer (mm)"), ph: "0.20" },
      { k: "wall_loops", lbl: tr("Liczba ścian (Wall Loops)", "Wall Loops"), ph: "3" },
      { k: "top_shell_layers", lbl: tr("Warstwy górne (Top)", "Top Shell Layers"), ph: "5" },
      { k: "bottom_shell_layers", lbl: tr("Warstwy dolne (Bottom)", "Bottom Shell Layers"), ph: "4" },
      { k: "sparse_infill_density", lbl: tr("Wypełnienie (%)", "Infill Density (%)"), ph: "15%" },
      { k: "sparse_infill_pattern", lbl: tr("Wzór wypełnienia", "Infill Pattern"), ph: "gyroid" },
      { k: "outer_wall_speed", lbl: tr("Prędkość ściany zewn. (mm/s)", "Outer Wall Speed (mm/s)"), ph: "160" },
      { k: "inner_wall_speed", lbl: tr("Prędkość ściany wewn. (mm/s)", "Inner Wall Speed (mm/s)"), ph: "250" },
      { k: "sparse_infill_speed", lbl: tr("Prędkość wypełnienia (mm/s)", "Infill Speed (mm/s)"), ph: "270" },
      { k: "top_surface_speed", lbl: tr("Prędkość góry (mm/s)", "Top Surface Speed (mm/s)"), ph: "150" },
      { k: "initial_layer_speed", lbl: tr("Prędkość 1. warstwy (mm/s)", "Initial Layer Speed (mm/s)"), ph: "50" },
      { k: "default_acceleration", lbl: tr("Przyspieszenie domyślne", "Default Acceleration"), ph: "8000" },
      { k: "outer_wall_acceleration", lbl: tr("Przyspieszenie ściany zewn.", "Outer Wall Accel"), ph: "4000" },
      { k: "enable_support", lbl: tr("Podpory (0 = wył., 1 = wł.)", "Enable Support (0/1)"), ph: "0" },
      { k: "support_type", lbl: tr("Typ podpór", "Support Type"), ph: "tree(auto)" },
    ];

    const fields = ed.kind === "filament" ? filFields : procFields;

    const machinePlateBar =
      ed.kind === "machine"
        ? `<div class="row wrap" style="gap:8px;align-items:center;margin-bottom:10px;padding:8px 10px;border-radius:8px;background:rgba(0,174,66,0.08);border:1px solid rgba(0,174,66,0.28)">
            <span style="font-size:0.8rem;font-weight:600">📋 ${esc(tr("Domyślna płyta robocza w BambuStudio.conf:", "Default build plate in BambuStudio.conf:"))}</span>
            <select id="gs-mgr-bed-sel" class="input select-sm" style="max-width:260px">
              ${["Textured PEI Plate", "High Temp Plate", "Supertack Plate", "Cool Plate", "Engineering Plate"]
                .map((b) => `<option value="${esc(b)}" ${ed.bedType === b ? "selected" : ""}>${esc(b)}</option>`)
                .join("")}
            </select>
            <button type="button" class="btn btn-secondary btn-xs" onclick="gsMgrSaveBedType()">💾 ${esc(tr("Zapisz płytę", "Save Plate"))}</button>
            <button type="button" class="btn btn-primary btn-xs" onclick="gsMgrOpenInWizard(${esc(JSON.stringify(ed.path))})">🧙 ${esc(tr("Edytuj G-code w Kreatorze", "Edit G-code in Wizard"))}</button>
          </div>`
        : "";

    return `
      <div class="card gs-mgr-editor" style="margin-bottom:14px">
        <div class="card-header" style="margin-bottom:10px">
          <div>
            <h3>⚙️ ${esc(tr("Edycja w miejscu (bez tworzenia nowego pliku)", "In-Place Profile Editor (No Duplicate Created)"))}</h3>
            <div class="muted-line" style="font-size:0.78rem">${esc(ed.name)} · <code>${esc(ed.kind)}</code></div>
          </div>
          <div class="btn-row" style="gap:6px">
            ${
              ed.kind !== "machine"
                ? `<button type="button" class="gs-pill ${ed.tab === "params" ? "active" : ""}" onclick="gsMgrEditSetTab('params')">🎛️ ${esc(tr("Parametry", "Parameters"))}</button>
                   <button type="button" class="gs-pill ${ed.tab === "raw" ? "active" : ""}" onclick="gsMgrEditSetTab('raw')">{ } Raw JSON</button>`
                : ""
            }
            <button type="button" class="btn btn-ghost btn-sm" onclick="gsMgrCloseEdit()">✖ ${esc(tr("Zamknij", "Close"))}</button>
          </div>
        </div>
        ${machinePlateBar}
        ${
          !isRaw
            ? `<div class="gs-form-grid" id="gs-mgr-edit-grid">
                ${fields
                  .map((f) => {
                    const curV = Object.prototype.hasOwnProperty.call(draft, f.k) ? draft[f.k] : firstVal(d, f.k);
                    return `<label class="gs-field">
                      <span>${esc(f.lbl)}</span>
                      <input type="text" class="input select-sm" data-param-key="${esc(f.k)}" value="${esc(curV)}" oninput="gsMgrDraftParam('${esc(f.k)}', this.value)" placeholder="${esc(tr("Dziedziczy", "Inherited"))} (${esc(f.ph)})" />
                    </label>`;
                  })
                  .join("")}
              </div>
              <div class="btn-row" style="margin-top:12px;justify-content:flex-end;gap:8px">
                <span class="muted-line" style="font-size:0.76rem;margin-right:auto">${esc(tr("Puste pola pozostają bez zmian (dziedziczone). Zapis nadpisuje ten sam plik .json i zachowuje ID chmury Bambu.", "Blank fields stay untouched (inherited). Saving updates the exact same .json file and preserves Bambu Cloud ID."))}</span>
                <button type="button" class="btn btn-secondary btn-sm" onclick="gsMgrCloseEdit()">${esc(tr("Anuluj", "Cancel"))}</button>
                <button type="button" class="btn btn-primary btn-sm" onclick="gsMgrSaveEditParams()">💾 ${esc(tr("Zapisz zmiany w profilu", "Save Changes to Profile"))}</button>
              </div>`
            : `<textarea id="gs-mgr-raw-json" class="gs-code-area editable" oninput="gsMgrDraftRaw(this.value)">${esc(ed.rawText != null ? ed.rawText : JSON.stringify(d, null, 2))}</textarea>
               <div class="btn-row" style="margin-top:10px;justify-content:flex-end;gap:8px">
                 <span class="muted-line" style="font-size:0.76rem;margin-right:auto">${esc(tr("Bezpośrednia edycja JSON w miejscu (nazwa pliku i ID chmury zostają zachowane).", "Direct in-place JSON edit (filename and cloud ID preserved)."))}</span>
                 <button type="button" class="btn btn-secondary btn-sm" onclick="gsMgrCloseEdit()">${esc(tr("Anuluj", "Cancel"))}</button>
                 <button type="button" class="btn btn-primary btn-sm" onclick="gsMgrSaveRawJson()">💾 ${esc(tr("Zapisz JSON w miejscu", "Save JSON In-Place"))}</button>
               </div>`
        }
      </div>
    `;
  }

  function buildMgrRowsHtml() {
    if (!gs.mgrData) return "";
    const list = getFilteredMgrList();
    if (!list.length) {
      return `<div class="muted-line">${esc(tr("Brak profili użytkownika w tej kategorii.", "No user profiles in this category."))}</div>`;
    }
    return list
      .map((p) => {
        const checked = gs.mgrSelectedPaths.has(p.path);
        const isEditingThis = gs.mgrEditing && gs.mgrEditing.path === p.path;
        return `<div class="gs-mgr-row ${isEditingThis ? "editing" : ""}">
          <label class="gs-mgr-name">
            <input type="checkbox" ${checked ? "checked" : ""} onchange="gsMgrToggleSelect(${esc(JSON.stringify(p.path))})" />
            <div style="min-width:0;flex:1">
              <div class="gs-mgr-title-line">
                <strong>${esc(p.name)}</strong>
                ${p.sync_status ? `<span class="gs-badge gs-badge-neutral">${esc(trProfileMeta(p.sync_status))}</span>` : ""}
                ${riskBadgeHtml(p.risk)}
              </div>
              ${p.summary ? `<div class="gs-mgr-summary">${esc(trProfileMeta(p.summary))}</div>` : ""}
              <div class="muted-line" style="font-size:0.74rem">${esc(p.inherits ? `↳ ${p.inherits}` : "")}</div>
            </div>
          </label>
          <div class="btn-row wrap" style="gap:4px;flex-shrink:0">
            ${
              gs.mgrTab === "machine"
                ? `<button type="button" class="btn btn-primary btn-xs" onclick="gsMgrOpenInWizard(${esc(JSON.stringify(p.path))})">✏️ ${esc(tr("Edytuj (Kreator)", "Edit (Wizard)"))}</button>
                   <button type="button" class="btn btn-secondary btn-xs" onclick="gsMgrOpenEdit(${esc(JSON.stringify(p.path))}, 'raw')" title="${esc(tr("Edytuj JSON i płytę", "Edit JSON & plate"))}">{ } JSON</button>`
                : `<button type="button" class="btn btn-primary btn-xs" onclick="gsMgrOpenEdit(${esc(JSON.stringify(p.path))}, 'params')">⚙️ ${esc(tr("Edytuj", "Edit"))}</button>`
            }
            <button type="button" class="btn btn-ghost btn-xs" title="${esc(tr("Zmień nazwę", "Rename"))}" onclick="gsMgrRename(${esc(JSON.stringify(p.path))}, ${esc(JSON.stringify(p.name))})">Aa</button>
            <button type="button" class="btn btn-ghost btn-xs" title="${esc(tr("Duplikuj", "Duplicate"))}" onclick="gsMgrDuplicate(${esc(JSON.stringify(p.path))}, ${esc(JSON.stringify(p.name))})">📋</button>
            <button type="button" class="btn btn-danger-ghost btn-xs" title="${esc(tr("Usuń profil", "Delete profile"))}" onclick="gsMgrDelete(${esc(JSON.stringify(p.path))}, ${esc(JSON.stringify(p.name))})">🗑️</button>
          </div>
        </div>`;
      })
      .join("");
  }

  function renderManagerView(container) {
    if (!gs.mgrData) {
      container.innerHTML = `<div class="card"><div class="muted-line">${esc(tr("Wczytywanie profili Bambu Studio…", "Loading Bambu Studio profiles…"))}</div></div>`;
      if (!gs.mgrLoading) loadProfileManager();
      return;
    }
    const d = gs.mgrData;
    const profs = d.profiles || { machine: [], filament: [], process: [] };
    const filNonSpoolCnt = (profs.filament || []).filter((p) => !p.is_bambuspool).length;
    const filSpoolCnt = (profs.filament || []).length - filNonSpoolCnt;

    const tabBtns = [
      { id: "machine", lbl: `🖨️ ${tr("Drukarki", "Printers")} (${(profs.machine || []).length})` },
      { id: "filament", lbl: `🧵 ${tr("Filamenty", "Filaments")} (${(profs.filament || []).length})` },
      { id: "process", lbl: `⚙️ ${tr("Procesy", "Processes")} (${(profs.process || []).length})` },
    ];

    const dupItems = d.duplicate_profiles || [];
    const dupTotal = Number(d.duplicate_profiles_count != null ? d.duplicate_profiles_count : d.duplicate_bambuspools_count || 0);
    const dupPanelHtml =
      gs.mgrShowDups && dupItems.length > 0
        ? `<div class="card" style="margin-bottom:14px;border-color:rgba(245,158,11,0.45);background:rgba(245,158,11,0.06)">
            <div class="card-header" style="margin-bottom:10px">
              <div>
                <strong>🧹 ${esc(tr(`Wykryte duplikaty i stare wersje profili (${dupItems.length})`, `Detected Duplicate & Superseded Profiles (${dupItems.length})`))}</strong>
                <div class="muted-line" style="font-size:0.78rem">${esc(tr("Wszystkie usuwane pliki są najpierw zabezpieczane kopią zapasową (_backup_duplicates_*). Odznacz profile, które chcesz zachować.", "All removed files are backed up first (_backup_duplicates_*). Uncheck any profile you want to keep."))}</div>
              </div>
              <div class="btn-row wrap">
                <button type="button" class="btn btn-secondary btn-xs" onclick="gsMgrDupSelectAll(true)">${esc(tr("Zaznacz wszystkie", "Select All"))}</button>
                <button type="button" class="btn btn-ghost btn-xs" onclick="gsMgrDupSelectAll(false)">${esc(tr("Odznacz", "Clear"))}</button>
                <button type="button" class="btn btn-primary btn-sm" onclick="gsMgrCleanupSelectedDups()" ${gs.mgrDupSelected.size ? "" : "disabled"}>
                  🧹 ${esc(tr(`Usuń wybrane (${gs.mgrDupSelected.size})`, `Remove Selected (${gs.mgrDupSelected.size})`))}
                </button>
                <button type="button" class="btn btn-ghost btn-xs" onclick="gsMgrToggleDupsPanel()">✕</button>
              </div>
            </div>
            <div class="gs-mgr-list" style="max-height:280px;overflow:auto">
              ${dupItems
                .map((it) => {
                  const chk = gs.mgrDupSelected.has(it.path);
                  const reason = isPl() ? it.reason_pl || it.reason_en : it.reason_en || it.reason_pl;
                  return `<div class="gs-mgr-row">
                    <label class="gs-mgr-name">
                      <input type="checkbox" ${chk ? "checked" : ""} onchange="gsMgrToggleDupItem(${esc(JSON.stringify(it.path))})" />
                      <div>
                        <strong>${esc(it.name)}</strong>
                        <span class="gs-badge gs-badge-warn" style="margin-left:6px">${esc(it.kind)}</span>
                        <div class="muted-line" style="font-size:0.75rem">${esc(reason)}</div>
                      </div>
                    </label>
                  </div>`;
                })
                .join("")}
            </div>
          </div>`
        : "";

    container.innerHTML = `
      ${renderMgrEditorPanel()}
      ${renderMgrDiffPanel()}
      ${dupPanelHtml}
      <div class="card">
        <div class="card-header" style="margin-bottom:12px">
          <div class="gs-cat-pills">
            ${tabBtns
              .map(
                (t) => `<button type="button" class="gs-pill ${gs.mgrTab === t.id ? "active" : ""}" onclick="gsMgrSetTab('${t.id}')">${esc(t.lbl)}</button>`
              )
              .join("")}
          </div>
          <div class="btn-row wrap">
            ${
              dupTotal > 0
                ? `<button type="button" class="btn btn-secondary btn-sm" style="border-color:rgba(245,158,11,0.5)" onclick="gsMgrToggleDupsPanel()">🧹 ${esc(tr(`Duplikaty (${dupTotal})`, `Duplicates (${dupTotal})`))}</button>`
                : `<span class="gs-status-pill ok">✓ ${esc(tr("0 duplikatów", "0 duplicates"))}</span>`
            }
            ${
              d.cloud_sync_enabled !== null
                ? `<button type="button" class="btn btn-secondary btn-sm" onclick="gsMgrToggleCloud(${d.cloud_sync_enabled ? "false" : "true"})">
                    ☁️ Cloud Sync: ${d.cloud_sync_enabled ? "ON" : "OFF"}
                  </button>`
                : ""
            }
            ${
              d.bambu_running
                ? `<button type="button" class="btn btn-danger-ghost btn-sm" onclick="gsMgrCloseBambu()">⏹ ${esc(tr("Zamknij Bambu Studio", "Close Bambu Studio"))}</button>`
                : ""
            }
            <label class="btn btn-secondary btn-sm" style="cursor:pointer">
              📥 ${esc(tr("Import ZIP", "Import ZIP"))}
              <input type="file" accept=".zip" class="hidden" onchange="gsMgrImportZip(this.files[0])" />
            </label>
            <button type="button" class="btn btn-secondary btn-sm" onclick="gsMgrCompareSelected()" ${gs.mgrSelectedPaths.size === 2 ? "" : "disabled"}>
              ⚖️ ${esc(tr("Porównaj 2", "Compare 2"))}
            </button>
            <button type="button" class="btn btn-secondary btn-sm" onclick="gsMgrExportZip()" ${gs.mgrSelectedPaths.size ? "" : "disabled"}>
              📤 ${esc(tr("Eksport ZIP", "Export ZIP"))} (${gs.mgrSelectedPaths.size})
            </button>
            <button type="button" class="btn btn-danger-ghost btn-sm" onclick="gsMgrBatchDelete()" ${gs.mgrSelectedPaths.size ? "" : "disabled"}>
              🗑️ ${esc(tr("Usuń zaznaczone", "Delete Selected"))} (${gs.mgrSelectedPaths.size})
            </button>
            <button type="button" class="btn btn-ghost btn-sm" onclick="gsMgrRefresh()">🔄</button>
          </div>
        </div>

        <div class="row wrap" style="gap:10px;align-items:center;margin-bottom:12px">
          <input type="search" id="gs-mgr-search" class="input select-sm gs-search-inp" value="${esc(gs.mgrSearch)}"
            placeholder="${esc(tr("Filtruj profile po nazwie, bazie lub parametrach…", "Filter profiles by name, parent, or settings…"))}"
            oninput="gsMgrSetSearch(this.value)" />
          ${
            gs.mgrTab === "filament" && filSpoolCnt > 0
              ? `<label class="checkbox-row" style="font-size:0.8rem;margin:0">
                  <input type="checkbox" ${gs.mgrHideBambuSpool ? "checked" : ""} onchange="gsMgrToggleHideSpools(this.checked)" />
                  <span>${esc(tr(`Ukryj auto-szpule BambuSpool # (${filSpoolCnt})`, `Hide auto BambuSpool # spools (${filSpoolCnt})`))}</span>
                </label>`
              : ""
          }
          <div class="btn-row" style="gap:5px;margin-left:auto">
            <button type="button" class="btn btn-ghost btn-xs" onclick="gsMgrSelectVisible(true)">☑️ ${esc(tr("Zaznacz widoczne", "Select Visible"))}</button>
            ${gs.mgrSelectedPaths.size ? `<button type="button" class="btn btn-ghost btn-xs" onclick="gsMgrSelectVisible(false)">✖ ${esc(tr("Odznacz", "Clear"))}</button>` : ""}
          </div>
        </div>

        <div id="gs-mgr-list-wrap" class="gs-mgr-list">
          ${buildMgrRowsHtml()}
        </div>
      </div>
    `;
  }

  window.gsMgrRefresh = loadProfileManager;
  window.gsMgrSetTab = function (t) {
    gs.mgrTab = t;
    gs.mgrEditing = null;
    gs.mgrDiffRes = null;
    gs.mgrSelectedPaths.clear();
    renderGcodeStudio();
  };
  window.gsMgrDraftParam = function (k, v) {
    if (!gs.mgrEditing) return;
    if (!gs.mgrEditing.draftParams) gs.mgrEditing.draftParams = {};
    gs.mgrEditing.draftParams[k] = v;
  };
  window.gsMgrDraftRaw = function (v) {
    if (!gs.mgrEditing) return;
    gs.mgrEditing.rawText = v;
  };
  window.gsMgrToggleHideSpools = function (v) {
    gs.mgrHideBambuSpool = !!v;
    renderGcodeStudio();
  };
  window.gsMgrSelectVisible = function (selectAll) {
    if (!selectAll) {
      gs.mgrSelectedPaths.clear();
    } else {
      getFilteredMgrList().forEach((p) => gs.mgrSelectedPaths.add(p.path));
    }
    renderGcodeStudio();
  };
  window.gsMgrSetSearch = function (v) {
    gs.mgrSearch = v;
    const wrap = document.getElementById("gs-mgr-list-wrap");
    if (wrap) wrap.innerHTML = buildMgrRowsHtml();
  };
  window.gsMgrToggleSelect = function (path) {
    if (gs.mgrSelectedPaths.has(path)) gs.mgrSelectedPaths.delete(path);
    else gs.mgrSelectedPaths.add(path);
    renderGcodeStudio();
  };
  window.gsMgrOpenEdit = function (path, tab) {
    if (!gs.mgrData) return;
    const profs = gs.mgrData.profiles || {};
    const list = profs[gs.mgrTab] || [];
    const found = list.find((p) => p.path === path);
    if (!found) return;
    let bedType = "Textured PEI Plate";
    const sum = String(found.summary || "");
    if (sum.includes("Smooth/High Temp")) bedType = "High Temp Plate";
    else if (sum.includes("SuperTack")) bedType = "Supertack Plate";
    else if (sum.includes("Cool Plate")) bedType = "Cool Plate";
    else if (sum.includes("Engineering Plate")) bedType = "Engineering Plate";
    gs.mgrEditing = {
      path: found.path,
      kind: found.kind || gs.mgrTab,
      name: found.name,
      data: found.data || {},
      tab: tab || (gs.mgrTab === "machine" ? "raw" : "params"),
      rawText: JSON.stringify(found.data || {}, null, 2),
      draftParams: {},
      bedType,
    };
    renderGcodeStudio();
    document.querySelector(".gs-mgr-editor")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };
  window.gsMgrEditSetTab = function (tab) {
    if (!gs.mgrEditing) return;
    gs.mgrEditing.tab = tab;
    renderGcodeStudio();
  };
  window.gsMgrCloseEdit = function () {
    gs.mgrEditing = null;
    renderGcodeStudio();
  };
  window.gsMgrSaveEditParams = async function () {
    if (!gs.mgrEditing) return;
    const grid = document.getElementById("gs-mgr-edit-grid");
    if (!grid) return;
    const updates = {};
    grid.querySelectorAll("input[data-param-key]").forEach((inp) => {
      const k = inp.getAttribute("data-param-key");
      const v = String(inp.value || "").trim();
      if (k && v) updates[k] = v;
    });
    if (!Object.keys(updates).length) {
      return showToast(tr("Wpisz co najmniej jeden parametr do zapisania.", "Enter at least one parameter to save."), "error");
    }
    try {
      await gsFetch("/api/gcode-studio/profiles/update-params", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          json_path: gs.mgrEditing.path,
          kind: gs.mgrEditing.kind,
          updates,
        }),
      });
      showToast(tr("Zaktualizowano profil w miejscu (bez tworzenia duplikatu)!", "Profile updated in-place (no duplicate created)!"));
      gs.mgrEditing = null;
      await loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrSaveRawJson = async function () {
    if (!gs.mgrEditing) return;
    const ta = document.getElementById("gs-mgr-raw-json");
    if (!ta) return;
    let parsed = null;
    try {
      parsed = JSON.parse(ta.value);
    } catch (e) {
      return showToast(`${tr("Niepoprawny JSON", "Invalid JSON")}: ${e.message}`, "error");
    }
    try {
      await gsFetch("/api/gcode-studio/profiles/raw-update", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_path: gs.mgrEditing.path, raw_json: parsed }),
      });
      showToast(tr("Zapisano JSON profilu w miejscu!", "Saved profile JSON in-place!"));
      gs.mgrEditing = null;
      await loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrSaveBedType = async function () {
    if (!gs.mgrEditing) return;
    const sel = document.getElementById("gs-mgr-bed-sel");
    if (!sel) return;
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/set-bed-type", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_path: gs.mgrEditing.path, bed_type: sel.value }),
      });
      if (res.ok && gs.mgrEditing) gs.mgrEditing.bedType = sel.value;
      showToast(res.message || tr("Zapisano płytę roboczą.", "Build plate saved."), res.ok ? undefined : "error");
      await loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrOpenInWizard = async function (path) {
    try {
      const res = await gsFetch("/api/gcode-studio/wizard/load-profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_path: path }),
      });
      gs.wizConfig = res.config;
      gs.wizEditingPath = path;
      gs.wizEditingName = res.config?.profile_name || "";
      gs.wizLoadNotes = Array.isArray(res.notes) ? res.notes : [];
      gs.wizManualEdit = false;
      gs.wizOverrides = {};
      gs.wizPreview = null;
      gs.subView = "wizard";
      renderGcodeStudio();
      refreshWizardPreview();
      showToast(tr("Wczytano istniejący profil do edycji w Kreatorze!", "Loaded existing profile into Wizard for in-place editing!"));
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrRename = async function (path, oldName) {
    const newName = window.prompt(tr("Nowa nazwa profilu:", "New profile name:"), oldName);
    if (!newName || !newName.trim() || newName.trim() === oldName) return;
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/rename", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_path: path, new_name: newName.trim() }),
      });
      gs.mgrSelectedPaths.delete(path);
      if (gs.mgrEditing && gs.mgrEditing.path === path) gs.mgrEditing = null;
      if (gs.wizEditingPath === path) {
        gs.wizEditingPath = res.new_path || null;
        gs.wizEditingName = newName.trim();
        if (gs.wizConfig) gs.wizConfig.profile_name = newName.trim();
      }
      showToast(tr("Zmieniono nazwę profilu.", "Profile renamed."));
      loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrDuplicate = async function (path, oldName) {
    const newName = window.prompt(tr("Nazwa kopii profilu:", "Duplicate profile name:"), `${oldName} Copy`);
    if (!newName || !newName.trim()) return;
    try {
      await gsFetch("/api/gcode-studio/profiles/duplicate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_path: path, new_name: newName.trim() }),
      });
      showToast(tr("Zduplikowano profil.", "Profile duplicated."));
      loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrDelete = async function (path, name) {
    if (!window.confirm(`${tr("Usunąć profil", "Delete profile")} "${name}"?`)) return;
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_path: path }),
      });
      gs.mgrSelectedPaths.delete(path);
      if (gs.mgrEditing && gs.mgrEditing.path === path) gs.mgrEditing = null;
      if (gs.wizEditingPath === path) {
        gs.wizEditingPath = null;
        gs.wizEditingName = "";
      }
      const msg =
        res.deleted === "queued_cloud_delete"
          ? tr("Oznaczono do usunięcia w Bambu Cloud Sync — zniknie po restarcie Bambu Studio.", "Queued for Bambu Cloud Sync delete — disappears after restarting Bambu Studio.")
          : tr("Usunięto profil.", "Profile deleted.");
      showToast(msg);
      loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrBatchDelete = async function () {
    const paths = Array.from(gs.mgrSelectedPaths);
    if (!paths.length) return;
    if (!window.confirm(tr(`Usunąć ${paths.length} zaznaczonych profili z Bambu Studio?`, `Delete ${paths.length} selected Bambu Studio profiles?`))) return;
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/batch-delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_paths: paths }),
      });
      if (gs.wizEditingPath && paths.includes(gs.wizEditingPath)) {
        gs.wizEditingPath = null;
        gs.wizEditingName = "";
      }
      gs.mgrSelectedPaths.clear();
      gs.mgrEditing = null;
      const cloudNote = res.queued_cloud_delete > 0
        ? tr(` (${res.queued_cloud_delete} w kolejce Cloud Sync — zrestartuj Bambu Studio)`, ` (${res.queued_cloud_delete} queued for Cloud Sync — restart Bambu Studio)`)
        : "";
      showToast(tr(`Usunięto ${res.total_deleted} profili${cloudNote}.`, `Deleted ${res.total_deleted} profiles${cloudNote}.`));
      loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrExportZip = async function () {
    const paths = Array.from(gs.mgrSelectedPaths);
    if (!paths.length) return;
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/export-zip", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ json_paths: paths }),
      });
      const a = document.createElement("a");
      a.href = res.download_url;
      a.download = "";
      a.style.display = "none";
      document.body.appendChild(a);
      a.click();
      setTimeout(() => a.remove(), 400);
      showToast(tr(`Wyeksportowano ${res.count} profili do ZIP.`, `Exported ${res.count} profiles to ZIP.`));
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrImportZip = async function (file) {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/import-zip", { method: "POST", body: fd });
      showToast(tr(`Zaimportowano ${res.imported_count} profili!`, `Imported ${res.imported_count} profiles!`));
      loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrToggleDupsPanel = function () {
    gs.mgrShowDups = !gs.mgrShowDups;
    if (gs.mgrShowDups && gs.mgrData && Array.isArray(gs.mgrData.duplicate_profiles)) {
      gs.mgrDupSelected = new Set(gs.mgrData.duplicate_profiles.map((x) => x.path));
    }
    renderGcodeStudio();
  };
  window.gsMgrDupSelectAll = function (on) {
    if (!on) {
      gs.mgrDupSelected.clear();
    } else if (gs.mgrData && Array.isArray(gs.mgrData.duplicate_profiles)) {
      gs.mgrDupSelected = new Set(gs.mgrData.duplicate_profiles.map((x) => x.path));
    }
    renderGcodeStudio();
  };
  window.gsMgrToggleDupItem = function (path) {
    if (gs.mgrDupSelected.has(path)) gs.mgrDupSelected.delete(path);
    else gs.mgrDupSelected.add(path);
    renderGcodeStudio();
  };
  window.gsMgrCleanupSelectedDups = async function () {
    const paths = Array.from(gs.mgrDupSelected);
    if (!paths.length) return;
    if (
      !window.confirm(
        tr(
          `Usunąć ${paths.length} wybranych duplikatów / starszych wersji profili?\n(Przed usunięciem zostanie utworzona kopia zapasowa w folderze Bambu Studio.)`,
          `Remove ${paths.length} selected duplicate / superseded profile(s)?\n(A backup will be saved inside your Bambu Studio folder first.)`
        )
      )
    ) {
      return;
    }
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/cleanup-duplicates", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paths, scope: "all" }),
      });
      gs.mgrShowDups = false;
      gs.mgrDupSelected.clear();
      showToast(
        tr(
          `Usunięto ${res.removed_count} duplikatów (kopia zapasowa utworzona).`,
          `Removed ${res.removed_count} duplicate(s) (backup created).`
        )
      );
      loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrCleanupDups = async function () {
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/cleanup-duplicates", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope: "all" }),
      });
      showToast(
        tr(
          `Usunięto ${res.removed_count ?? 0} duplikatów profili.`,
          `Removed ${res.removed_count ?? 0} duplicate profile(s).`
        )
      );
      loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrToggleCloud = async function (en) {
    try {
      const res = await gsFetch("/api/gcode-studio/profiles/cloud-sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: !!en }),
      });
      showToast(res.message || "OK", res.ok ? undefined : "error");
      loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsMgrCloseBambu = async function () {
    try {
      await gsFetch("/api/gcode-studio/profiles/close-bambu", { method: "POST" });
      showToast(tr("Zamknięto Bambu Studio.", "Closed Bambu Studio."));
      loadProfileManager();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  // =========================================================================
  // VIEW 5: TOOLS & M1006 MELODIES JUKEBOX
  // =========================================================================
  function renderToolsView(container) {
    const c = gs.catalog;
    const mels = c.melodies || [];
    const curMel = mels.find((m) => m.key === gs.melodyKey) || mels[0];
    const libAll = (c.library_files || [])
      .filter((f) => {
        const ex = String(f.file_ext || "").toLowerCase();
        return ex.includes("3mf") || ex.includes("gcode");
      })
      .map((f) => `<option value="${f.id}">${esc(f.title || f.filename)}</option>`)
      .join("");
    const lib3mf = (c.library_files || [])
      .filter((f) => String(f.file_ext || "").toLowerCase().includes("3mf"))
      .map((f) => `<option value="${f.id}">${esc(f.title || f.filename)}</option>`)
      .join("");

    container.innerHTML = `
      <div class="gs-tools-grid">
        <div class="card">
          <div class="card-header" style="margin-bottom:10px">
            <h3>🎵 ${esc(tr("Jukebox Melodii Bambu M1006", "Bambu M1006 Melody Jukebox"))}</h3>
            <div class="btn-row">
              <button type="button" class="btn btn-primary btn-sm" onclick="gsPlayMelodyKey('${esc(curMel ? curMel.key : "")}')">▶ ${esc(tr("Odsłuchaj", "Play"))}</button>
              <button type="button" class="btn btn-secondary btn-sm" onclick="gsStopMelody()">⏹ ${esc(tr("Stop", "Stop"))}</button>
            </div>
          </div>
          <div class="gs-cat-pills sub" style="margin-bottom:10px">
            ${mels
              .map(
                (m) => `<button type="button" class="gs-pill ${m.key === gs.melodyKey ? "active" : ""}" onclick="gsSelectMelody('${esc(m.key)}')">${esc(m.icon)} ${esc(pickText(m, "label"))}</button>`
              )
              .join("")}
          </div>
          ${curMel ? `<div class="muted-line" style="margin-bottom:8px">${esc(pickText(curMel, "desc"))}</div>` : ""}
          <label class="gs-field">
            <span>${esc(tr("Głośność", "Volume"))}: <b id="gs-mel-vol-lbl">${gs.melodyVol}%</b></span>
            <input type="range" min="10" max="100" step="5" value="${gs.melodyVol}" oninput="gsSetMelodyVol(Number(this.value))" />
          </label>
          <textarea id="gs-mel-gcode" class="gs-code-area compact" readonly>${esc(gs.melodyGcode || (curMel ? curMel.gcode : ""))}</textarea>
          <div class="btn-row" style="margin-top:8px">
            <button type="button" class="btn btn-secondary btn-sm" onclick="gsCopyMelodyGcode()">📋 ${esc(tr("Kopiuj M1006 G-code", "Copy M1006 G-code"))}</button>
          </div>
        </div>

        <div class="card">
          <div class="card-header" style="margin-bottom:10px">
            <h3>🌡️ ${esc(tr("Generator Wieży Temperatur (.3mf / .gcode)", "Temperature Tower Generator (.3mf / .gcode)"))}</h3>
          </div>
          <div class="gs-form-grid">
            <label class="gs-field"><span>${esc(tr("Start °C (dół)", "Start °C"))}</span><input type="number" id="gs-tt-start" class="input select-sm" value="${esc(gs.ttStart)}" oninput="gsSetTtField('ttStart',this.value)" min="160" max="320" /></label>
            <label class="gs-field"><span>${esc(tr("Koniec °C (góra)", "End °C"))}</span><input type="number" id="gs-tt-end" class="input select-sm" value="${esc(gs.ttEnd)}" oninput="gsSetTtField('ttEnd',this.value)" min="160" max="320" /></label>
            <label class="gs-field"><span>${esc(tr("Krok °C", "Step °C"))}</span><input type="number" id="gs-tt-step" class="input select-sm" value="${esc(gs.ttStep)}" oninput="gsSetTtField('ttStep',this.value)" min="1" max="25" /></label>
            <label class="gs-field"><span>${esc(tr("Wysokość sekcji (mm)", "Section mm"))}</span><input type="number" id="gs-tt-mm" class="input select-sm" value="${esc(gs.ttMm)}" oninput="gsSetTtField('ttMm',this.value)" step="0.5" /></label>
          </div>
          <div class="gs-field">
            <span>${esc(tr("Plik .3mf / .gcode wieży (upload lub z biblioteki)", "Tower .3mf / .gcode (upload or library)"))}</span>
            <input type="file" id="gs-tt-file" accept=".3mf,.gcode" class="input select-sm" />
            
          </div>
          <button type="button" class="btn btn-primary btn-sm" onclick="gsRunTempTower()">🌡️ ${esc(tr("Wstrzyknij wieżę temperatur", "Generate Temp Tower"))}</button>
          ${
            gs.tempTowerRes
              ? `<div class="gs-result-box" style="margin-top:10px">
                  <div class="gs-result-head">
                    <strong>✅ ${esc(gs.tempTowerRes.output_filename)}</strong>
                    <a class="btn btn-primary btn-xs" href="${esc(gs.tempTowerRes.download_url)}" download>⬇️ ${esc(tr("Pobierz", "Download"))}</a>
                  </div>
                  <ul class="gs-changes-list">${(gs.tempTowerRes.changes || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
                </div>`
              : ""
          }
        </div>

        <div class="card">
          <div class="card-header" style="margin-bottom:10px">
            <h3>🔍 ${esc(tr("Analizator Pliku (.3mf / .gcode)", "File Analyzer (.3mf / .gcode)"))}</h3>
          </div>
          <div class="gs-field">
            <input type="file" id="gs-an-file" accept=".3mf,.gcode" class="input select-sm" />
            
          </div>
          <button type="button" class="btn btn-secondary btn-sm" onclick="gsRunAnalyze()">🔍 ${esc(tr("Analizuj plik", "Analyze File"))}</button>
          ${
            gs.analyzeRes
              ? (() => {
                  const an = gs.analyzeRes.analysis || {};
                  const warns = Array.isArray(an.warnings) ? an.warnings : [];
                  const entries = Object.entries(an).filter(([k, v]) => k !== "ok" && v !== null && v !== "" && typeof v !== "object");
                  return `<div class="gs-result-box" style="margin-top:10px">
                    <strong>${esc(gs.analyzeRes.filename)}</strong>
                    ${warns.length ? `<div class="gs-safety-strip warn" style="margin:6px 0"><strong>⚠️ ${esc(tr("Ostrzeżenia", "Warnings"))} (${warns.length}):</strong><ul>${warns.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></div>` : ""}
                    <div class="gs-kv-row" style="margin-top:6px">
                      ${entries.map(([k, v]) => `<span class="gs-kv">${esc(k.replace(/_/g, " "))}: <b>${esc(v)}</b></span>`).join("")}
                    </div>
                  </div>`;
                })()
              : ""
          }
        </div>

        <div class="card">
          <div class="card-header" style="margin-bottom:10px">
            <h3>⚖️ ${esc(tr("Porównywarka dwóch .3mf (Diff)", "Compare Two .3mf Files (Diff)"))}</h3>
          </div>
          <div class="gs-form-grid">
            <label class="gs-field"><span>${esc(tr("Plik A", "File A"))}</span><input type="file" id="gs-diff-a" accept=".3mf" class="input select-sm" /></label>
            <label class="gs-field"><span>${esc(tr("Plik B", "File B"))}</span><input type="file" id="gs-diff-b" accept=".3mf" class="input select-sm" /></label>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" onclick="gsRunDiff()">⚖️ ${esc(tr("Porównaj parametry", "Compare Settings"))}</button>
          ${
            gs.diffRes
              ? `<div class="gs-result-box" style="margin-top:10px">
                  <strong>${esc(tr("Znaleziono różnic", "Differences found"))}: ${gs.diffRes.diff_count}</strong>
                  <div class="gs-diff-table">
                    ${(gs.diffRes.diffs || [])
                      .slice(0, 60)
                      .map((d) => `<div class="gs-diff-row"><code>${esc(d.key)}</code><span class="gs-diff-a">${esc(d.val_a)}</span><span class="gs-diff-b">${esc(d.val_b)}</span></div>`)
                      .join("")}
                  </div>
                </div>`
              : ""
          }
        </div>
        ${renderV840PowerToolsCardsHtml(libAll)}
      </div>
    `;
  }

  window.gsSelectMelody = async function (key) {
    clearTimeout(gs.melTimer);
    gs.melodyKey = key;
    gs.melodyGcode = "";
    if (gs.subView === "tools") renderGcodeStudio();
    const seq = ++gs.melSeq;
    try {
      const res = await gsFetch("/api/gcode-studio/melodies/gcode", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ melody_key: key, volume_pct: gs.melodyVol }),
      });
      if (seq !== gs.melSeq) return;
      gs.melodyGcode = res.gcode;
    } catch (_) {
      if (seq !== gs.melSeq) return;
      gs.melodyGcode = "";
    }
    if (gs.subView === "tools") renderGcodeStudio();
  };
  window.gsSetMelodyVol = function (vol) {
    gs.melodyVol = vol;
    const lbl = document.getElementById("gs-mel-vol-lbl");
    if (lbl) lbl.textContent = `${vol}%`;
    clearTimeout(gs.melTimer);
    gs.melTimer = setTimeout(async () => {
      const seq = ++gs.melSeq;
      try {
        const res = await gsFetch("/api/gcode-studio/melodies/gcode", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ melody_key: gs.melodyKey, volume_pct: vol }),
        });
        if (seq !== gs.melSeq) return;
        gs.melodyGcode = res.gcode;
        const ta = document.getElementById("gs-mel-gcode");
        if (ta) ta.value = res.gcode;
      } catch (err) { console.warn("Failed to preview M1006 melody gcode:", err); }
    }, 120);
  };
  window.gsCopyMelodyGcode = async function () {
    const ta = document.getElementById("gs-mel-gcode");
    if (!ta) return;
    let copied = false;
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try {
        await navigator.clipboard.writeText(ta.value);
        copied = true;
      } catch (err) { console.debug("Clipboard API failed for M1006 gcode:", err); }
    }
    if (!copied) {
      try {
        ta.focus();
        ta.select();
        copied = document.execCommand("copy");
      } catch (err) { console.warn("Fallback copy failed for M1006 gcode:", err); }
    }
    showToast(
      copied
        ? tr("Skopiowano blok M1006 do schowka!", "Copied M1006 G-code!")
        : tr("Nie udało się skopiować — zaznacz tekst ręcznie.", "Copy failed — please select text manually."),
      copied ? undefined : "error"
    );
  };
  window.gsSetTtField = function (field, val) {
    if (field === "ttStart" || field === "ttEnd" || field === "ttStep" || field === "ttMm") {
      gs[field] = String(val ?? "");
    }
  };
  window.gsRunTempTower = async function () {
    const file = document.getElementById("gs-tt-file")?.files?.[0];
    const libId = document.getElementById("gs-tt-lib")?.value || "";
    if (!file && !libId) return showToast(tr("Wybierz plik .3mf.", "Choose a .3mf file."), "error");
    const fd = new FormData();
    fd.append("start_temp", document.getElementById("gs-tt-start")?.value || "230");
    fd.append("end_temp", document.getElementById("gs-tt-end")?.value || "195");
    fd.append("step_temp", document.getElementById("gs-tt-step")?.value || "5");
    fd.append("step_mm", document.getElementById("gs-tt-mm")?.value || "5.0");
    if (file) fd.append("file", file);
    else fd.append("library_model_id", libId);
    try {
      gs.tempTowerRes = await gsFetch("/api/gcode-studio/tools/temp-tower", { method: "POST", body: fd });
      showToast(tr("Wygenerowano wieżę temperatur!", "Temperature tower generated!"));
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsRunAnalyze = async function () {
    const file = document.getElementById("gs-an-file")?.files?.[0];
    const libId = document.getElementById("gs-an-lib")?.value || "";
    if (!file && !libId) return showToast(tr("Wybierz plik .3mf lub .gcode.", "Choose a .3mf or .gcode file."), "error");
    const fd = new FormData();
    if (file) fd.append("file", file);
    else fd.append("library_model_id", libId);
    try {
      gs.analyzeRes = await gsFetch("/api/gcode-studio/tools/analyze", { method: "POST", body: fd });
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsRunDiff = async function () {
    const fa = document.getElementById("gs-diff-a")?.files?.[0];
    const fb = document.getElementById("gs-diff-b")?.files?.[0];
    if (!fa || !fb) return showToast(tr("Wybierz oba pliki .3mf do porównania.", "Choose both .3mf files."), "error");
    const fd = new FormData();
    fd.append("file_a", fa);
    fd.append("file_b", fb);
    try {
      gs.diffRes = await gsFetch("/api/gcode-studio/tools/compare-3mf", { method: "POST", body: fd });
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  // =========================================================================
  // v8.4.0 100% ADDITIVE G-CODE STUDIO POWER SUITE (PC)
  // 1. Live Wizard Factory Diff   2. Calibration Tower Suite (PA K/Flow/Speed/Fan)
  // 3. Layer X-Ray & 10-Rule Safety Inspector + Inline SVG Sparklines
  // 4. Multi-Layer Event Planner  5. Custom RTTTL Melody Composer
  // 6. Searchable Bambu Lab G-code Cheat Sheet
  // =========================================================================
  gs.wizShowDiff = false;
  gs.v84CalMode = "pa_k";
  gs.v84CalStart = "0.010";
  gs.v84CalEnd = "0.060";
  gs.v84CalStep = "0.005";
  gs.v84CalStepMm = "5.0";
  gs.v84CalBaseMm = "1.0";
  gs.v84CalRes = null;
  gs.v84XrayPrinter = "a1";
  gs.v84XrayRes = null;
  gs.v84Events = [{ trigger: "layer", value: 15, action: "pause", param: "", label: "Insert Magnet" }];
  gs.v84EventsRes = null;
  gs.v84RtttlInput = "WorkshopChime:d=8,o=5,b=160:c,e,g,4c6";
  gs.v84RtttlVol = 80;
  gs.v84RtttlTempo = 1.0;
  gs.v84RtttlTrans = 0;
  gs.v84RtttlRes = null;
  gs.v84RefData = null;
  gs.v84RefQuery = "";
  gs.v84RefCat = "all";
  gs.v84MacroKind = "cold_pull";
  gs.v84MacroParams = {
    meltC: 250,
    pullC: 95,
    coolSec: 45,
    bedC: 100,
    soakMin: 15,
    auxFanPct: 40,
    swapC: 220,
    liftZ: 120,
    purgeC: 240,
    purgeMm: 80,
  };

  function renderMgrDiffPanel() {
    const d = gs.mgrDiffRes;
    if (!d) return "";
    const rows = Array.isArray(d.diffs) ? d.diffs : [];
    const fmtVal = (v) => {
      if (v === null || v === undefined) return "—";
      if (typeof v === "string") return v.length > 120 ? v.slice(0, 120) + "…" : v;
      try {
        const s = JSON.stringify(v);
        return s.length > 120 ? s.slice(0, 120) + "…" : s;
      } catch (_) {
        return String(v);
      }
    };
    return `
      <div class="card" id="gs-mgr-diff-panel" style="margin-bottom:14px;border-color:rgba(56,189,248,0.45)">
        <div class="card-header" style="margin-bottom:10px">
          <div>
            <h3>⚖️ ${esc(tr("Porównanie 2 profili JSON", "2-Profile JSON Comparison"))}</h3>
            <div class="muted-line" style="font-size:0.78rem">
              <b>A:</b> ${esc(d.name_a || "")} &nbsp;vs&nbsp; <b>B:</b> ${esc(d.name_b || "")}
              &nbsp;·&nbsp; <span class="gs-badge">${Number(d.diff_count ?? d.total_diffs ?? rows.length)} ${esc(tr("różnic", "diffs"))}</span>
            </div>
          </div>
          <button type="button" class="btn btn-ghost btn-sm" onclick="gsMgrCloseDiff()">✖ ${esc(tr("Zamknij", "Close"))}</button>
        </div>
        ${
          rows.length
            ? `<div class="gs-diff-table" style="max-height:300px;overflow:auto">
                ${rows
                  .map(
                    (r) => `<div class="gs-diff-row" style="grid-template-columns:minmax(140px,1.2fr) minmax(120px,1fr) minmax(120px,1fr);gap:8px">
                      <code>${esc(r.key)}</code>
                      <span style="color:var(--danger);word-break:break-word">${esc(fmtVal(r.val_a !== undefined ? r.val_a : r.a))}</span>
                      <span style="color:var(--accent);word-break:break-word">${esc(fmtVal(r.val_b !== undefined ? r.val_b : r.b))}</span>
                    </div>`
                  )
                  .join("")}
              </div>`
            : `<div class="muted-line">${esc(tr("Oba profile mają identyczne parametry JSON!", "Both profiles have identical JSON parameters!"))}</div>`
        }
      </div>
    `;
  }

  window.gsMgrCloseDiff = function () {
    gs.mgrDiffRes = null;
    renderGcodeStudio();
  };

  window.gsMgrCompareSelected = async function () {
    const paths = Array.from(gs.mgrSelectedPaths || []);
    if (paths.length !== 2) {
      return showToast(tr("Zaznacz dokładnie 2 profile do porównania.", "Select exactly 2 profiles to compare."), "error");
    }
    try {
      gs.mgrDiffRes = await gsFetch("/api/gcode-studio/profiles/diff", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path_a: paths[0], path_b: paths[1] }),
      });
      renderGcodeStudio();
      const panel = document.getElementById("gs-mgr-diff-panel");
      if (panel) panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  function gsBuildUtilityMacroGcode(kind, p) {
    const num = (v, fb, lo, hi) => {
      const n = Number(v);
      if (!Number.isFinite(n)) return fb;
      return Math.max(lo, Math.min(hi, Math.round(n)));
    };
    const pKey = String(gs.v84XrayPrinter || "a1").toLowerCase();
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
    const chime = [
      "M17",
      "M400 S1",
      "M1006 S1",
      "M1006 A52 B10 L80 C52 D10 M80 E52 F10 N80",
      "M1006 A64 B14 L80 C64 D14 M80 E64 F14 N80",
      "M1006 W",
    ].join("\n");

    if (kind === "cold_pull") {
      const meltC = num(p.meltC, 250, 180, cap.maxNoz);
      const pullC = num(p.pullC, 95, 70, 160);
      const coolSec = num(p.coolSec, 45, 10, 180);
      return [
        `; SpoolPilot — Safe Cold-Pull Nozzle Clean (${pKey}, Melt ${meltC}C -> Pull ${pullC}C)`,
        "; Cloud-Safe: uses timed fan cooldown (never M190 R)",
        "G90",
        "G28",
        `G1 X${cap.parkX} Y${cap.parkY} Z${Math.min(80, cap.maxZ)} F3000 ; Front service position`,
        `M109 S${meltC} ; Heat nozzle to melt residue`,
        "M83 ; Relative extrusion",
        "G1 E10 F120 ; Prime filament tip slightly",
        "M400 ; Wait for prime extrusion to complete before cooling",
        `M104 S${pullC} ; Set cold-pull target`,
        "M106 P1 S255 ; Part fan 100% for fast controlled cooldown",
        `G4 S${coolSec} ; Timed cooldown to pull window`,
        "M18 E ; Release extruder stepper so filament can be pulled manually",
        chime,
        "M400 U1 ; PAUSE — release extruder lever and firmly pull filament straight up!",
        "M106 P1 S0 ; Part fan OFF",
        "M104 S0 ; Hotend OFF",
        "M84 ; Motors OFF",
      ].join("\n");
    }
    if (kind === "heat_soak") {
      const bedC = num(p.bedC, Math.min(100, cap.maxBed), 40, cap.maxBed);
      const soakMin = num(p.soakMin, 15, 1, 60);
      const auxPct = num(p.auxFanPct, 40, 0, 100);
      const auxPwm = Math.round((auxPct * 255) / 100);
      return [
        `; SpoolPilot — Bed & Chamber Thermal Heat-Soak (${pKey}, ${bedC}C / ${soakMin} min, max ${cap.maxBed}C)`,
        "G90",
        "G28",
        "G1 Z40 F1200 ; Position bed for air circulation",
        `M140 S${bedC} ; Start bed heating`,
        `M190 S${bedC} ; Wait for target bed temp (heating only)`,
        ...(cap.hasAux ? [`M106 P2 S${auxPwm} ; Aux fan ${auxPct}% to circulate warm chamber air`] : ["; Open-frame printer: skipping P2 Aux fan"]),
        `G4 S${soakMin * 60} ; Heat-soak timer (${soakMin} min)`,
        ...(cap.hasAux ? ["M106 P2 S0 ; Aux fan OFF"] : []),
        chime,
        "; Chamber is thermally stabilized — ready for print! (Bed stays warm; turn off manually if unused.)",
      ].join("\n");
    }
    if (kind === "nozzle_swap") {
      const swapC = num(p.swapC, 220, 170, Math.min(290, cap.maxNoz));
      const liftZ = num(p.liftZ, Math.min(120, cap.maxZ), 60, cap.maxZ);
      return [
        `; SpoolPilot — Safe Nozzle Swap / Hot-Tighten (${pKey}, ${swapC}C, Z=${liftZ}mm <= ${cap.maxZ}mm)`,
        "G90",
        "G28",
        `G1 X${cap.parkX} Y${cap.parkY} Z${liftZ} F3000 ; Ergonomic nozzle access position`,
        `M109 S${swapC} ; Heat nozzle for safe unload / hot-tighten`,
        "M83",
        "G1 E-5 F600 ; Small anti-ooze retract (use filament cutter before full unload!)",
        "M400",
        "M104 S0 ; Turn hotend OFF before manual clip swap (A1 quick-swap MUST cool below 50C!)",
        chime,
        "M400 U1 ; PAUSE — wait for safe temp (<50C for A1 quick-swap) then swap nozzle",
        "M104 S0 ; Hotend OFF",
        "M84 ; Motors OFF",
      ].join("\n");
    }
    // color_flush
    const purgeC = num(p.purgeC, 240, 180, cap.maxNoz);
    const purgeMm = num(p.purgeMm, 80, 15, 250);
    const chunks = [];
    let rem = purgeMm;
    while (rem > 0) {
      const step = Math.min(25, rem);
      chunks.push(`G1 E${step} F180 ; Safe <=25mm extrusion chunk`);
      chunks.push("M400");
      rem -= step;
    }
    return [
      `; SpoolPilot — Color-Flush Nozzle Purge (${pKey}, ${purgeMm} mm @ ${purgeC}C)`,
      "; Automatically homes, lifts Z safely, and splits into <=25mm M83 chunks",
      "G90",
      "G28 ; Home before purge so nozzle is never on the build plate",
      `G1 Z${Math.min(100, cap.maxZ)} F1800 ; Safe purge clearance above bed`,
      `G1 X${cap.purgeX} Y${cap.purgeY} F6000 ; Move to purge chute / safe rear area`,
      `M109 S${purgeC} ; Heat nozzle for purge`,
      "M83 ; Relative extrusion",
      ...chunks,
      "G1 E-2 F1200 ; Anti-ooze retract",
      "M400",
      "M104 S0 ; Hotend OFF",
      chime,
    ].join("\n");
  }

  function gsTranslateWizLog(rawTxt) {
    const s = String(rawTxt || "");
    if (isPl()) return s;
    const reps = [
      [/Ustawiono melodię startową:/gi, "Set start melody:"],
      [/Ustawiono melodię końcową:/gi, "Set end melody:"],
      [/Kalibracja przepływu M983 WYMUSZONA/gi, "Flow Calibration M983 FORCED"],
      [/ABL G29 WYMUSZONY/gi, "ABL G29 FORCED"],
      [/Melodia startowa/gi, "Start melody"],
      [/Melodia końcowa/gi, "End melody"],
      [/Grzanie równoległe/gi, "Parallel preheat"],
      [/Test wibracji/gi, "Vibration sweep"],
      [/Szorowanie dyszy/gi, "Nozzle wipe"],
      [/Kalibracja przepływu/gi, "Flow calibration"],
      [/Krótka linia prime/gi, "Short prime line"],
      [/Brak linii prime/gi, "No prime line"],
      [/Sprawdzanie zatorów/gi, "Nozzle clump check"],
      [/Anty-nitka: czyszczenie końcówki dyszy na szczotce po druku/gi, "Anti-ooze: clean nozzle tip on brush after print"],
      [/Anty-nitka: czyszczenie końcówki/gi, "Anti-ooze: clean nozzle tip"],
      [/Anty-nitka/gi, "Anti-ooze"],
      [/Flush startowy/gi, "Start flush"],
      [/dyszy na szczotce po druku/gi, "on brush after print"],
      [/Poziomowanie stołu/gi, "Bed leveling"],
      [/Wykrywanie płyty/gi, "Plate detection"],
      [/Wykrywanie splątania/gi, "Tangle detection"],
      [/Wykrywanie spaghetti/gi, "Spaghetti detection"],
      [/Dioda logo/gi, "Logo LED"],
      [/Rozładunek AMS na końcu/gi, "AMS unload at end"],
      [/Bez rozładunku AMS/gi, "Skip AMS unload"],
      [/Czekaj na ostygnięcie stołu/gi, "Wait for bed cooldown"],
      [/Chłodzenie wentylatorem po druku/gi, "Post-print fan cooling"],
      [/Wygrzewanie stołu/gi, "Bed heat soak"],
      [/Mrugnięcie LED na koniec/gi, "End LED blink signal"],
      [/Prezentacja wydruku/gi, "Present finished print"],
      [/Poza pokazowa/gi, "Showcase end pose"],
      [/Redukcja hałasu silników/gi, "Motor noise cancellation"],
      [/Połowa przepłukiwania/gi, "Half flush poop"],
      [/Domyślna płyta/gi, "Default build plate"],
      [/Cichy tryb nocny/gi, "Night silent mode"],
      [/Wyciszono dźwięki/gi, "Sounds muted"],
      [/Utrzymanie ciepłego stołu/gi, "Keep bed warm"],
      [/Korekta Z-offset/gi, "Z-offset tweak"],
      [/Czas wygrzewania/gi, "Heat soak time"],
      [/Tryb Ultra Start \(BEZ ładowania AMS\)/gi, "Ultra Start Mode (NO AMS loading)"],
      [/\(Teksturowana\)/gi, ""],
      [/\(Gładka\)/gi, ""],
      [/Zamiennik PEO \/ PEY \/ Holo \(Bez QR\)/gi, "3rd-Party PEO / PEY / Holo (No QR)"],
      [/Płyta:/gi, "Build plate:"],
      [/Głośność melodii startowej:/gi, "Start melody volume:"],
      [/Głośność melodii końcowej:/gi, "End melody volume:"],
      [/Wygrzewanie stołu Heat Soak/gi, "Bed Heat Soak"],
      [/ABL G29 OFF \(pewne G28 T145 \+ siatka G29\.2 S1\)/gi, "ABL G29 OFF (safe G28 T145 + mesh G29.2 S1)"],
      [/ABL G29 WYMUSZONY/gi, "ABL G29 FORCED"],
      [/Kalibracja przepływu M983 WYMUSZONA/gi, "Flow Calibration M983 FORCED"],
      [/Wykrywanie płyty QR OFF/gi, "Build plate QR detection OFF"],
      [/Lampka głowicy OFF/gi, "Toolhead LED OFF"],
      [/Timelapse całkowicie wyłączony/gi, "Timelapse completely disabled"],
      [/Prędkość od 2\. warstwy:/gi, "Speed from layer 2:"],
      [/\(Nocny\)/gi, "(Silent)"],
      [/Bez cofania filamentu do AMS/gi, "Skip AMS filament unload"],
      [/Stół po druku:/gi, "Bed after print:"],
      [/Stopniowe wygrzewanie Anti-Warp/gi, "Gradual Anti-Warp cooldown"],
      [/Sygnał wizualny: 3× mrugnięcie LED/gi, "Visual signal: 3× LED blink"],
      [/Poza Foto \/ Podgląd/gi, "Photo / Showcase pose"],
      [/Niezbalansowane/gi, "Unbalanced"],
      [/w Start/gi, "in Start"],
      [/w Timelapse/gi, "in Timelapse"],
      [/Brak G29\.2 S1 \(siatka stołu\)!/gi, "Missing G29.2 S1 (bed mesh)!"],
      [/Brak jawnego czekania na grzanie dyszy M109 \(≥175°C\) w Start G-code!/gi, "Missing explicit M109 nozzle heat wait (≥175°C) in Start G-code!"],
      [/Wykryto M190 R \(wywołuje błąd HMS limitu stołu na A1 mini!\)/gi, "Detected M190 R (triggers bed-limit HMS error on A1 mini!)"],
      [/\bWYMUSZONA\b/gi, "FORCED"],
      [/\bWYMUSZONY\b/gi, "FORCED"],
      [/\bsek\b/gi, "s"],
    ];
    let out = s;
    for (const [rx, en] of reps) out = out.replace(rx, en);
    return out.replace(/\s{2,}/g, " ").trim();
  }

  function gsBuildLineDiffHtml(origTxt, newTxt) {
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
        rows.push(`<div style="background:rgba(34,197,94,0.16);color:var(--accent);padding:1px 6px">+ ${esc(ln)}</div>`);
      } else {
        rows.push(`<div style="opacity:0.72;padding:1px 6px">  ${esc(ln)}</div>`);
      }
    });
    a.forEach((ln) => {
      const t = ln.trim();
      if (t && !setB.has(t)) {
        removed++;
        rows.push(`<div style="background:rgba(239,68,68,0.16);color:var(--danger);padding:1px 6px">- ${esc(ln)}</div>`);
      }
    });
    return `<div style="margin-bottom:6px;font-size:0.78rem"><b>🔍 ${esc(tr("Różnice vs fabryczny Bambu", "Diff vs Stock Bambu"))}</b>: <span style="color:var(--accent)">+${added}</span> / <span style="color:var(--danger)">-${removed}</span></div><div class="gs-code-area" style="max-height:320px;overflow:auto;font-family:monospace;font-size:0.76rem;white-space:pre">${rows.join("")}</div>`;
  }

  window.gsWizToggleDiff = function () {
    gs.wizShowDiff = !gs.wizShowDiff;
    updateWizardPreviewPane();
  };

  function buildSparklineSvg(points, key, color, maxFallback) {
    if (!points || points.length < 2) return "";
    const vals = points.map((p) => Number(p[key] || 0));
    const hi = Math.max(maxFallback || 1, ...vals);
    const lo = Math.min(0, ...vals);
    const span = Math.max(1, hi - lo);
    const w = 220, h = 44;
    const coords = vals.map((v, i) => {
      const x = ((i / (vals.length - 1)) * w).toFixed(1);
      const y = (h - 4 - ((v - lo) / span) * (h - 8)).toFixed(1);
      return `${x},${y}`;
    }).join(" ");
    return `<svg viewBox="0 0 ${w} ${h}" style="width:100%;height:44px;background:var(--bg-elev);border-radius:6px;border:1px solid var(--border)"><polyline fill="none" stroke="${color}" stroke-width="2" points="${coords}" /></svg>`;
  }

  async function ensureV84RefLoaded() {
    if (gs.v84RefData) return;
    try {
      gs.v84RefData = await gsFetch("/api/gcode-studio/reference");
      if (gs.subView === "tools") renderGcodeStudio();
    } catch (err) { console.warn("Failed to load G-code Studio reference data:", err); }
  }

  function renderV840PowerToolsCardsHtml(libAll) {
    if (!gs.v84RefData) ensureV84RefLoaded();
    const refCmds = gs.v84RefData?.commands || [];
    const rtttlPresets = gs.v84RefData?.rtttl_presets || [];
    const qRef = (gs.v84RefQuery || "").trim().toLowerCase();
    const filteredRef = refCmds.filter((c) => {
      if (gs.v84RefCat !== "all" && c.cat !== gs.v84RefCat) return false;
      if (!qRef) return true;
      return `${c.cmd} ${c.title_en} ${c.title_pl} ${c.desc_en} ${c.desc_pl} ${c.snippet}`.toLowerCase().includes(qRef);
    });

    const calModes = [
      { id: "pa_k", lbl: tr("PA K-Factor (M900)", "PA K-Factor (M900)"), def: ["0.010", "0.060", "0.005"] },
      { id: "flow", lbl: tr("Flow Rate % (M221)", "Flow Rate % (M221)"), def: ["92", "108", "2"] },
      { id: "speed", lbl: tr("Prędkość % (M220)", "Speed % (M220)"), def: ["60", "160", "20"] },
      { id: "fan", lbl: tr("Wentylator % (M106)", "Part Fan % (M106)"), def: ["0", "100", "20"] },
    ];

    return `
      <div class="card" id="gs-v84-cal-card">
        <div class="card-header" style="margin-bottom:10px">
          <h3>🧪 ${esc(tr("Pakiet Wież Kalibracyjnych v8.4 (PA K / Flow / Prędkość / Wentylator)", "Calibration Tower Suite v8.4 (PA K / Flow / Speed / Fan)"))}</h3>
        </div>
        <div class="gs-cat-pills sub" style="margin-bottom:8px">
          ${calModes.map((m) => `<button type="button" class="gs-pill ${gs.v84CalMode === m.id ? "active" : ""}" onclick="gsV84SetCalMode('${m.id}','${m.def[0]}','${m.def[1]}','${m.def[2]}')">${esc(m.lbl)}</button>`).join("")}
        </div>
        <div class="gs-form-grid">
          <label class="gs-field"><span>${esc(tr("Start (dół)", "Start"))}</span><input type="number" step="any" id="gs-cal-start" class="input select-sm" value="${esc(gs.v84CalStart)}" oninput="gsV84SetField('v84CalStart',this.value)" /></label>
          <label class="gs-field"><span>${esc(tr("Koniec (góra)", "End"))}</span><input type="number" step="any" id="gs-cal-end" class="input select-sm" value="${esc(gs.v84CalEnd)}" oninput="gsV84SetField('v84CalEnd',this.value)" /></label>
          <label class="gs-field"><span>${esc(tr("Krok", "Step"))}</span><input type="number" step="any" id="gs-cal-step" class="input select-sm" value="${esc(gs.v84CalStep)}" oninput="gsV84SetField('v84CalStep',this.value)" /></label>
          <label class="gs-field"><span>${esc(tr("Sekcja / Baza (mm)", "Step / Base mm"))}</span><div style="display:grid;grid-template-columns:1fr 1fr;gap:4px"><input type="number" step="0.5" id="gs-cal-step-mm" class="input select-sm" style="min-width:0;width:100%" value="${esc(gs.v84CalStepMm)}" title="Step mm" oninput="gsV84SetField('v84CalStepMm',this.value)" /><input type="number" step="0.5" id="gs-cal-base-mm" class="input select-sm" style="min-width:0;width:100%" value="${esc(gs.v84CalBaseMm)}" title="Base mm" oninput="gsV84SetField('v84CalBaseMm',this.value)" /></div></label>
        </div>
        <div class="gs-field">
          <input type="file" id="gs-cal-file" accept=".3mf,.gcode" class="input select-sm" />
          
        </div>
        <button type="button" class="btn btn-primary btn-sm" onclick="gsV84RunCalTower()">🧪 ${esc(tr("Generuj wieżę + linijkę Z", "Generate Tower + Z-Ruler"))}</button>
        ${
          gs.v84CalRes
            ? `<div class="gs-result-box" style="margin-top:10px">
                <div class="gs-result-head">
                  <strong>✅ ${esc(gs.v84CalRes.output_filename)} (${gs.v84CalRes.steps_count} ${esc(tr("kroków", "steps"))})</strong>
                  <div class="btn-row">
                    <a class="btn btn-primary btn-xs" href="${esc(gs.v84CalRes.download_url)}" download>⬇️ ${esc(tr("Pobierz", "Download"))}</a>
                    ${gs.v84CalRes.bambu_connect_url ? `<a class="btn btn-secondary btn-xs" href="${esc(gs.v84CalRes.bambu_connect_url)}">🚀 Bambu Connect</a>` : ""}
                  </div>
                </div>
                <div class="gs-diff-table" style="margin-top:6px;max-height:170px;overflow:auto">
                  ${(gs.v84CalRes.bands || []).map((b) => `<div class="gs-diff-row"><span>#${b.step} (${b.z_from_mm}–${b.z_to_mm} mm)</span><b>${esc(b.display)}</b><code>${esc(b.gcode_cmd)}</code></div>`).join("")}
                </div>
              </div>`
            : ""
        }
      </div>

      <div class="card" id="gs-v84-xray-card">
        <div class="card-header" style="margin-bottom:10px">
          <h3>🔬 ${esc(tr("Inspektor Warstw X-Ray & Audyt 11 Reguł Bezpieczeństwa", "Deep Layer X-Ray & 11-Rule Safety Inspector"))}</h3>
        </div>
        <div class="gs-form-grid">
          <label class="gs-field"><span>${esc(tr("Profil drukarki / pole robocze", "Printer profile / build volume"))}</span>
            <select id="gs-xray-printer" class="input select-sm" onchange="gsV84SetField('v84XrayPrinter',this.value)">
              <option value="a1_mini" ${gs.v84XrayPrinter === "a1_mini" ? "selected" : ""}>A1 mini (180³ mm • 80°C bed)</option>
              <option value="a1" ${gs.v84XrayPrinter === "a1" ? "selected" : ""}>A1 (256³ mm • 100°C bed)</option>
              <option value="p1p" ${gs.v84XrayPrinter === "p1p" ? "selected" : ""}>P1P (256³ mm • 100°C bed)</option>
              <option value="p1s" ${gs.v84XrayPrinter === "p1s" ? "selected" : ""}>P1S (256³ mm • 100°C bed)</option>
              <option value="x1c" ${gs.v84XrayPrinter === "x1c" ? "selected" : ""}>X1C (256³ mm • 110°C bed)</option>
              <option value="x1e" ${gs.v84XrayPrinter === "x1e" ? "selected" : ""}>X1E (256³ mm • 120°C / 320°C)</option>
              <option value="h2d" ${gs.v84XrayPrinter === "h2d" ? "selected" : ""}>H2D (350×320×325 mm • 350°C)</option>
              <option value="large_350" ${gs.v84XrayPrinter === "large_350" ? "selected" : ""}>Large 350³ mm</option>
            </select>
          </label>
          <label class="gs-field"><span>${esc(tr("Plik .gcode / .gcode.3mf", "Sliced .gcode / .gcode.3mf"))}</span>
            <input type="file" id="gs-xray-file" accept=".3mf,.gcode" class="input select-sm" />
          </label>
        </div>
        <div class="gs-field">
          
        </div>
        <button type="button" class="btn btn-primary btn-sm" onclick="gsV84RunXray()">🔬 ${esc(tr("Skanuj warstwy i bezpieczeństwo", "Run X-Ray & Safety Audit"))}</button>
        ${
          gs.v84XrayRes
            ? (() => {
                const sm = gs.v84XrayRes.summary || {};
                const tl = gs.v84XrayRes.timeline || [];
                const chks = gs.v84XrayRes.checks || [];
                const evs = gs.v84XrayRes.events || [];
                const pl = isPl();
                return `<div class="gs-result-box" style="margin-top:10px">
                  <div class="gs-result-head">
                    <strong>${sm.safety_grade === "PASS" ? "🟢 PASS" : (sm.safety_grade === "WARN" ? "🟡 WARN" : "🔴 FAIL")} — ${esc(gs.v84XrayRes.source_name)}</strong>
                    <span class="gs-kv">${sm.total_layers} ${esc(tr("warstw", "layers"))} • Z ${sm.max_z_mm} mm • ${typeof window.fmtTemp === "function" ? `${window.fmtTemp(sm.peak_nozzle_c, 0)} / ${window.fmtTemp(sm.peak_bed_c, 0)}` : `${sm.peak_nozzle_c}°C / ${sm.peak_bed_c}°C`}</span>
                  </div>
                  ${
                    tl.length >= 2
                      ? `<div class="gs-form-grid" style="margin-top:8px">
                          <div><div class="muted-line">🔥 ${esc(tr("Dysza °C", "Nozzle °C"))} (${sm.peak_nozzle_c}°)</div>${buildSparklineSvg(tl, "nozzle_c", "#f97316", 260)}</div>
                          <div><div class="muted-line">🛏️ ${esc(tr("Stół °C", "Bed °C"))} (${sm.peak_bed_c}°)</div>${buildSparklineSvg(tl, "bed_c", "#eab308", 110)}</div>
                          <div><div class="muted-line">❄️ ${esc(tr("Wentylator %", "Part Fan %"))}</div>${buildSparklineSvg(tl, "fan_pct", "#38bdf8", 100)}</div>
                          <div><div class="muted-line">⚡ ${esc(tr("Prędkość %", "Speed %"))}</div>${buildSparklineSvg(tl, "speed_pct", "#22c55e", 166)}</div>
                        </div>`
                      : ""
                  }
                  <div style="display:grid;gap:4px;margin-top:8px">
                    ${chks.map((c) => `<div style="font-size:0.78rem;padding:4px 7px;border-radius:6px;background:var(--bg-elev);border-left:3px solid ${c.status === "fail" ? "#ef4444" : (c.status === "warn" ? "#f59e0b" : (c.status === "info" ? "#38bdf8" : "#22c55e"))}"><b>${esc(pl ? c.title_pl : c.title_en)}</b> — <span class="muted-line">${esc(pl ? c.detail_pl : c.detail_en)}</span></div>`).join("")}
                  </div>
                  ${evs.length ? `<div class="muted-line" style="margin-top:6px"><b>${esc(tr("Zdarzenia", "Events"))} (${evs.length}):</b> ${evs.slice(0, 10).map((e) => `L${e.layer} (${e.z_mm}mm): ${esc(e.detail)}`).join(" • ")}</div>` : ""}
                </div>`;
              })()
            : ""
        }
      </div>

      <div class="card" id="gs-v84-events-card">
        <div class="card-header" style="margin-bottom:10px">
          <h3>📌 ${esc(tr("Planer Zdarzeń Wielowarstwowych (Pauzy / M600 / Sygnały / Temp)", "Multi-Layer Event Planner (Pauses / Swaps / Beeps / Temps)"))}</h3>
          <button type="button" class="btn btn-secondary btn-xs" onclick="gsV84AddEventRow()">+ ${esc(tr("Dodaj zdarzenie", "Add Event"))}</button>
        </div>
        <div style="display:grid;gap:6px;margin-bottom:8px">
          ${gs.v84Events.map((ev, idx) => `
            <div style="display:grid;gap:5px;padding:7px;border-radius:8px;background:var(--bg-elev);border:1px solid var(--border)">
              <div style="display:grid;grid-template-columns:minmax(78px,1fr) minmax(62px,0.8fr) minmax(110px,1.5fr) 30px;gap:5px;align-items:center">
                <select class="input select-sm" style="min-width:0;width:100%" onchange="gsV84UpdateEvent(${idx},'trigger',this.value)">
                  <option value="layer" ${ev.trigger === "layer" ? "selected" : ""}>${esc(tr("Warstwa #", "Layer #"))}</option>
                  <option value="z_mm" ${ev.trigger === "z_mm" ? "selected" : ""}>Z (mm)</option>
                </select>
                <input type="number" step="any" class="input select-sm" style="min-width:0;width:100%" value="${esc(ev.value)}" oninput="gsV84UpdateEvent(${idx},'value',Number(this.value))" />
                <select class="input select-sm" style="min-width:0;width:100%" onchange="gsV84UpdateEvent(${idx},'action',this.value)">
                  <option value="pause" ${ev.action === "pause" ? "selected" : ""}>⏸️ Pause (M400 U1)</option>
                  <option value="m600_swap" ${ev.action === "m600_swap" ? "selected" : ""}>🎨 Swap (M600)</option>
                  <option value="beep" ${ev.action === "beep" ? "selected" : ""}>🔔 Beep (M1006)</option>
                  <option value="nozzle_temp" ${ev.action === "nozzle_temp" ? "selected" : ""}>🔥 Nozzle °C</option>
                  <option value="bed_temp" ${ev.action === "bed_temp" ? "selected" : ""}>🛏️ Bed °C</option>
                  <option value="speed_pct" ${ev.action === "speed_pct" ? "selected" : ""}>⚡ Speed %</option>
                  <option value="fan_pct" ${ev.action === "fan_pct" ? "selected" : ""}>❄️ Fan %</option>
                  <option value="custom" ${ev.action === "custom" ? "selected" : ""}>✏️ Custom</option>
                </select>
                <button type="button" class="btn btn-danger-ghost btn-xs" onclick="gsV84RemoveEventRow(${idx})">✕</button>
              </div>
              <div style="display:grid;grid-template-columns:minmax(78px,0.7fr) 1fr;gap:5px">
                <input type="text" class="input select-sm" style="min-width:0;width:100%" value="${esc(ev.param || "")}" placeholder="${ev.action === "pause" || ev.action === "beep" ? "—" : tr("Wartość / G-code", "Value / G-code")}" oninput="gsV84UpdateEvent(${idx},'param',this.value)" />
                <input type="text" class="input select-sm" style="min-width:0;width:100%" value="${esc(ev.label || "")}" placeholder="${esc(tr("Opis (np. Magnes M3)", "Label (e.g. M3 Magnet)"))}" oninput="gsV84UpdateEvent(${idx},'label',this.value)" />
              </div>
            </div>
          `).join("")}
        </div>
        <div class="gs-field">
          <input type="file" id="gs-ev-file" accept=".3mf,.gcode" class="input select-sm" />
          
        </div>
        <button type="button" class="btn btn-primary btn-sm" onclick="gsV84RunEvents()">📌 ${esc(tr("Wstrzyknij zdarzenia w plik", "Inject Events into File"))}</button>
        ${
          gs.v84EventsRes
            ? `<div class="gs-result-box" style="margin-top:10px">
                <div class="gs-result-head">
                  <strong>✅ ${esc(gs.v84EventsRes.output_filename)} (${gs.v84EventsRes.injected_events} ${esc(tr("zdarzeń", "events"))})</strong>
                  <a class="btn btn-primary btn-xs" href="${esc(gs.v84EventsRes.download_url)}" download>⬇️ ${esc(tr("Pobierz", "Download"))}</a>
                </div>
              </div>`
            : ""
        }
      </div>

      <div class="card" id="gs-v84-rtttl-card">
        <div class="card-header" style="margin-bottom:10px">
          <h3>🎹 ${esc(tr("Kompozytor Melodii M1006 & Importer RTTTL", "Custom M1006 Melody Composer & RTTTL Importer"))}</h3>
        </div>
        ${rtttlPresets.length ? `<div class="gs-cat-pills sub" style="margin-bottom:8px">${rtttlPresets.map((p) => `<button type="button" class="gs-pill" onclick="gsV84LoadRtttlPreset(${esc(JSON.stringify(p.rtttl))})">${esc(isPl() ? p.name_pl : p.name_en)}</button>`).join("")}</div>` : ""}
        <label class="gs-field">
          <span>${esc(tr("Ciąg RTTTL (np. Nokia Ringtone)", "RTTTL Ringtone String"))}</span>
          <input type="text" id="gs-rtttl-inp" class="input select-sm" value="${esc(gs.v84RtttlInput)}" oninput="gsV84SetField('v84RtttlInput',this.value)" />
        </label>
        <div class="gs-form-grid">
          <label class="gs-field"><span>${esc(tr("Głośność %", "Volume %"))}</span><input type="number" min="5" max="100" class="input select-sm" value="${gs.v84RtttlVol}" oninput="gsV84SetField('v84RtttlVol',Number(this.value||80))" /></label>
          <label class="gs-field"><span>${esc(tr("Tempo ×", "Tempo ×"))}</span><input type="number" min="0.4" max="2.5" step="0.1" class="input select-sm" value="${gs.v84RtttlTempo}" oninput="gsV84SetField('v84RtttlTempo',Number(this.value||1))" /></label>
          <label class="gs-field"><span>${esc(tr("Transpozycja (półtony)", "Transpose (semitones)"))}</span><input type="number" min="-12" max="12" step="1" class="input select-sm" value="${gs.v84RtttlTrans}" oninput="gsV84SetField('v84RtttlTrans',Number(this.value||0))" /></label>
        </div>
        <div class="btn-row wrap" style="margin-bottom:8px">
          <button type="button" class="btn btn-primary btn-sm" onclick="gsV84ParseRtttl(true)">▶ ${esc(tr("Kompiluj i odsłuchaj", "Compile & Preview"))}</button>
          ${gs.v84RtttlRes ? `<button type="button" class="btn btn-secondary btn-sm" onclick="gsV84CopyRtttl()">📋 ${esc(tr("Kopiuj M1006", "Copy M1006"))}</button>` : ""}
          <button type="button" class="btn btn-secondary btn-sm" onclick="gsV84SendRtttlToWizard()">🧙 ${esc(tr("Wyślij do Kreatora (End G-code)", "Send to Wizard End G-code"))}</button>
        </div>
        ${
          gs.v84RtttlRes
            ? `<div class="muted-line" style="margin-bottom:4px">🎵 <b>${esc(gs.v84RtttlRes.name)}</b> • ${gs.v84RtttlRes.notes_count} ${esc(tr("nut", "notes"))} • ${gs.v84RtttlRes.duration_sec}s</div><textarea class="gs-code-area compact" readonly>${esc(gs.v84RtttlRes.gcode)}</textarea>`
            : ""
        }
      </div>

      <div class="card" id="gs-v84-macros-card" style="grid-column: 1 / -1">
        <div class="card-header" style="margin-bottom:8px">
          <h3>🛠️ ${esc(tr("Generator Makr Serwisowych G-code (100% Offline — Cold-Pull / Heat-Soak / Dysza / Płukanie)", "Utility Service G-code Macro Generator (100% Offline — Cold-Pull / Heat-Soak / Nozzle Swap / Purge)"))}</h3>
        </div>
        <div class="gs-cat-pills sub" style="margin-bottom:8px">
          <button type="button" class="gs-pill ${gs.v84MacroKind === "cold_pull" ? "active" : ""}" onclick="gsV84SetMacroKind('cold_pull')">🧊 Cold-Pull</button>
          <button type="button" class="gs-pill ${gs.v84MacroKind === "heat_soak" ? "active" : ""}" onclick="gsV84SetMacroKind('heat_soak')">🔥 ${esc(tr("Wygrzewanie stołu", "Heat-Soak"))}</button>
          <button type="button" class="gs-pill ${gs.v84MacroKind === "nozzle_swap" ? "active" : ""}" onclick="gsV84SetMacroKind('nozzle_swap')">🔧 ${esc(tr("Wymiana dyszy", "Nozzle Swap"))}</button>
          <button type="button" class="gs-pill ${gs.v84MacroKind === "color_flush" ? "active" : ""}" onclick="gsV84SetMacroKind('color_flush')">🎨 ${esc(tr("Płukanie dyszy", "Color Purge"))}</button>
        </div>
        <div class="gs-form-grid" style="margin-bottom:8px">
          ${
            gs.v84MacroKind === "cold_pull"
              ? `<label class="gs-field"><span>${esc(tr("Topienie °C", "Melt °C"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.meltC}" oninput="gsV84SetMacroParam('meltC',this.value)" /></label>
                 <label class="gs-field"><span>${esc(tr("Wyciąganie °C", "Pull °C"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.pullC}" oninput="gsV84SetMacroParam('pullC',this.value)" /></label>
                 <label class="gs-field"><span>${esc(tr("Chłodzenie (s)", "Cooldown (s)"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.coolSec}" oninput="gsV84SetMacroParam('coolSec',this.value)" /></label>`
              : gs.v84MacroKind === "heat_soak"
              ? `<label class="gs-field"><span>${esc(tr("Stół °C", "Bed °C"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.bedC}" oninput="gsV84SetMacroParam('bedC',this.value)" /></label>
                 <label class="gs-field"><span>${esc(tr("Czas (min)", "Duration (min)"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.soakMin}" oninput="gsV84SetMacroParam('soakMin',this.value)" /></label>
                 <label class="gs-field"><span>${esc(tr("Wentylator AUX %", "AUX Fan %"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.auxFanPct}" oninput="gsV84SetMacroParam('auxFanPct',this.value)" /></label>`
              : gs.v84MacroKind === "nozzle_swap"
              ? `<label class="gs-field"><span>${esc(tr("Temp. robocza °C", "Service Temp °C"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.swapC}" oninput="gsV84SetMacroParam('swapC',this.value)" /></label>
                 <label class="gs-field"><span>${esc(tr("Wysokość Z (mm)", "Z Lift (mm)"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.liftZ}" oninput="gsV84SetMacroParam('liftZ',this.value)" /></label>`
              : `<label class="gs-field"><span>${esc(tr("Temp. dyszy °C", "Nozzle Temp °C"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.purgeC}" oninput="gsV84SetMacroParam('purgeC',this.value)" /></label>
                 <label class="gs-field"><span>${esc(tr("Długość płukania (mm)", "Purge Length (mm)"))}</span><input type="number" class="input select-sm" value="${gs.v84MacroParams.purgeMm}" oninput="gsV84SetMacroParam('purgeMm',this.value)" /></label>`
          }
        </div>
        <textarea id="gs-v84-macro-ta" class="gs-code-area compact" readonly style="min-height:145px">${esc(gsBuildUtilityMacroGcode(gs.v84MacroKind, gs.v84MacroParams))}</textarea>
        <div class="btn-row wrap" style="margin-top:8px">
          <button type="button" class="btn btn-secondary btn-sm" onclick="gsV84CopyMacro()">📋 ${esc(tr("Kopiuj G-code", "Copy G-code"))}</button>
          <button type="button" class="btn btn-primary btn-sm" onclick="gsV84DownloadMacro()">⬇️ ${esc(tr("Pobierz plik .gcode", "Download .gcode"))}</button>
        </div>
      </div>

      <div class="card" id="gs-v84-ref-card" style="grid-column: 1 / -1">
        <div class="card-header" style="margin-bottom:8px">
          <h3>📚 ${esc(tr("Ściągawka G-code Bambu Lab (Komendy & Snippety)", "Bambu Lab G-code Cheat Sheet & Snippet Library"))}</h3>
          <input type="search" id="gs-v84-ref-search" class="input select-sm" style="max-width:260px" value="${esc(gs.v84RefQuery)}" placeholder="${esc(tr("Szukaj np. M1006, M400, G29, M190…", "Search e.g. M1006, M400, G29, M190…"))}" oninput="gsV84SetRefQuery(this.value)" />
        </div>
        <div id="gs-v84-ref-grid" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:8px;max-height:320px;overflow:auto">
          ${buildV84RefCardsHtml(filteredRef)}
        </div>
      </div>
    `;
  }

  function buildV84RefCardsHtml(list) {
    if (!list.length) return `<div class="muted-line">${esc(tr("Brak pasujących komend G-code.", "No matching G-code commands."))}</div>`;
    return list.map((item) => `
      <div style="padding:8px 10px;border-radius:8px;background:var(--bg-elev);border:1px solid ${item.safety === "danger" ? "rgba(239,68,68,0.55)" : (item.safety === "caution" ? "rgba(245,158,11,0.45)" : "var(--border)")}">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
          <code style="font-weight:700;color:${item.safety === "danger" ? "var(--danger)" : "var(--accent)"}">${esc(item.cmd)}</code>
          <button type="button" class="btn btn-ghost btn-xs" onclick="gsV84CopySnippet(${esc(JSON.stringify(item.snippet))})">📋</button>
        </div>
        <div style="font-size:0.8rem;font-weight:600;margin:3px 0">${esc(isPl() ? item.title_pl : item.title_en)}</div>
        <div class="muted-line" style="font-size:0.74rem">${esc(isPl() ? item.desc_pl : item.desc_en)}</div>
      </div>
    `).join("");
  }

  window.gsV84SetField = function (key, val) {
    gs[key] = val;
  };
  window.gsV84SetRefQuery = function (val) {
    gs.v84RefQuery = String(val || "");
    const grid = document.getElementById("gs-v84-ref-grid");
    if (!grid) return;
    const refCmds = gs.v84RefData?.commands || [];
    const qRef = gs.v84RefQuery.trim().toLowerCase();
    const filtered = refCmds.filter((c) => {
      if (gs.v84RefCat !== "all" && c.cat !== gs.v84RefCat) return false;
      if (!qRef) return true;
      return `${c.cmd} ${c.title_en} ${c.title_pl} ${c.desc_en} ${c.desc_pl} ${c.snippet}`.toLowerCase().includes(qRef);
    });
    grid.innerHTML = buildV84RefCardsHtml(filtered);
  };
  window.gsV84SetCalMode = function (mode, s, e, st) {
    gs.v84CalMode = mode;
    gs.v84CalStart = s;
    gs.v84CalEnd = e;
    gs.v84CalStep = st;
    gs.v84CalRes = null;
    renderGcodeStudio();
  };
  window.gsV84RunCalTower = async function () {
    const file = document.getElementById("gs-cal-file")?.files?.[0];
    const libId = document.getElementById("gs-cal-lib")?.value || "";
    if (!file && !libId) return showToast(tr("Wybierz plik .3mf lub .gcode.", "Choose a .3mf or .gcode file."), "error");
    const fd = new FormData();
    fd.append("mode", gs.v84CalMode);
    fd.append("start_val", gs.v84CalStart);
    fd.append("end_val", gs.v84CalEnd);
    fd.append("step_val", gs.v84CalStep);
    fd.append("step_height_mm", gs.v84CalStepMm || "5.0");
    fd.append("base_height_mm", gs.v84CalBaseMm || "1.0");
    if (file) fd.append("file", file);
    else fd.append("library_model_id", libId);
    try {
      gs.v84CalRes = await gsFetch("/api/gcode-studio/tools/calibration-tower", { method: "POST", body: fd });
      showToast(tr("✅ Wygenerowano wieżę kalibracyjną!", "✅ Calibration tower generated!"));
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsV84RunXray = async function () {
    const file = document.getElementById("gs-xray-file")?.files?.[0];
    const libId = document.getElementById("gs-xray-lib")?.value || "";
    if (!file && !libId) return showToast(tr("Wybierz pocięty plik .gcode lub .gcode.3mf.", "Choose a sliced .gcode or .gcode.3mf file."), "error");
    const fd = new FormData();
    fd.append("printer_profile", gs.v84XrayPrinter || "a1");
    if (file) fd.append("file", file);
    else fd.append("library_model_id", libId);
    try {
      gs.v84XrayRes = await gsFetch("/api/gcode-studio/tools/inspect-layers", { method: "POST", body: fd });
      showToast(tr("🔬 Skan X-Ray zakończony!", "🔬 Layer X-Ray scan complete!"));
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsV84AddEventRow = function () {
    gs.v84Events.push({ trigger: "layer", value: 25, action: "pause", param: "", label: "" });
    renderGcodeStudio();
  };
  window.gsV84RemoveEventRow = function (idx) {
    if (gs.v84Events.length <= 1) return;
    gs.v84Events.splice(idx, 1);
    renderGcodeStudio();
  };
  window.gsV84UpdateEvent = function (idx, field, val) {
    if (gs.v84Events[idx]) gs.v84Events[idx][field] = val;
  };
  window.gsV84RunEvents = async function () {
    const file = document.getElementById("gs-ev-file")?.files?.[0];
    if (!file) return showToast(tr("Wybierz plik .3mf lub .gcode.", "Choose a .3mf or .gcode file."), "error");
    const fd = new FormData();
    fd.append("events_json", JSON.stringify(gs.v84Events));
    if (gs.v84XrayPrinter) fd.append("printer_profile", gs.v84XrayPrinter);
    fd.append("file", file);
    try {
      gs.v84EventsRes = await gsFetch("/api/gcode-studio/tools/inject-layer-events", { method: "POST", body: fd });
      showToast(tr("📌 Zdarzenia zostały wstrzyknięte!", "📌 Multi-layer events injected!"));
      renderGcodeStudio();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsV84LoadRtttlPreset = function (rtttlStr) {
    gs.v84RtttlInput = rtttlStr;
    gsV84ParseRtttl(true);
  };
  window.gsV84ParseRtttl = async function (playAudio) {
    try {
      const res = await gsFetch("/api/gcode-studio/melodies/parse-rtttl", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          rtttl: gs.v84RtttlInput,
          volume_pct: gs.v84RtttlVol,
          tempo_scale: gs.v84RtttlTempo,
          transpose_semitones: gs.v84RtttlTrans,
        }),
      });
      gs.v84RtttlRes = res;
      renderGcodeStudio();
      if (playAudio && Array.isArray(res.preview_notes)) {
        try {
          stopM1006Audio();
          const AudioCtx = window.AudioContext || window.webkitAudioContext;
          if (AudioCtx) {
            if (!_audioCtx) _audioCtx = new AudioCtx();
            if (_audioCtx.state === "suspended") _audioCtx.resume();
            let t0 = _audioCtx.currentTime + 0.03;
            res.preview_notes.forEach((n) => {
              const dur = Math.max(0.02, Number(n.dur_ms || 80) / 1000);
              if (n.freq_hz > 0) {
                const osc = _audioCtx.createOscillator();
                const g = _audioCtx.createGain();
                osc.type = "triangle";
                osc.frequency.value = n.freq_hz;
                g.gain.setValueAtTime(Math.min(0.25, (Number(n.vol || 80) / 100) * 0.22), t0);
                g.gain.exponentialRampToValueAtTime(0.001, t0 + dur);
                osc.connect(g);
                g.connect(_audioCtx.destination);
                osc.start(t0);
                osc.stop(t0 + dur);
                _audioOscs.push(osc);
              }
              t0 += dur + 0.015;
            });
          }
        } catch (err) { console.debug("RTTTL WebAudio playback error:", err); }
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  window.gsV84CopyRtttl = async function () {
    if (!gs.v84RtttlRes?.gcode) return;
    try {
      await navigator.clipboard.writeText(gs.v84RtttlRes.gcode);
      showToast(tr("📋 Skopiowano M1006 G-code!", "📋 Copied M1006 G-code!"));
    } catch (err) {
      console.warn("Clipboard write failed for RTTTL G-code:", err);
      showToast(tr("⚠️ Nie udało się skopiować do schowka", "⚠️ Copy to clipboard failed"), "error");
    }
  };
  window.gsV84CopySnippet = async function (txt) {
    try {
      await navigator.clipboard.writeText(txt);
      showToast(tr("📋 Skopiowano snippet G-code!", "📋 Copied G-code snippet!"));
    } catch (err) {
      console.warn("Clipboard write failed for G-code snippet:", err);
      showToast(tr("⚠️ Nie udało się skopiować do schowka", "⚠️ Copy to clipboard failed"), "error");
    }
  };
  window.gsV84SendRtttlToWizard = async function () {
    if (!gs.v84RtttlRes?.gcode) {
      await window.gsV84ParseRtttl(false);
    }
    const m1006 = gs.v84RtttlRes?.gcode;
    if (!m1006) return;
    if (!gs.wizConfig && gs.catalog?.wizard_default) {
      gs.wizConfig = Object.assign({}, gs.catalog.wizard_default);
    }
    if (!gs.wizPreview) {
      try {
        await refreshWizardPreview();
      } catch (err) { console.warn("Failed to refresh wizard preview before RTTTL insert:", err); }
    }
    const baseEnd = String(gs.wizOverrides.machine_end_gcode || gs.wizPreview?.machine_end_gcode || gs.wizPreview?.gcodes?.machine_end_gcode || "");
    const m1006BlockRe = /(?:^|\n)(?:;\s*SpoolPilot Custom Melody[^\n]*\n)?(?:M17\s*\n)?(?:M400 S1\s*\n)?M1006 S1[\s\S]*?M1006 W[^\n]*/m;
    const cleanedBlock = m1006.trim();
    const updatedEnd = m1006BlockRe.test(baseEnd)
      ? baseEnd.replace(m1006BlockRe, "\n" + cleanedBlock)
      : (baseEnd.trimEnd() + "\n\n" + cleanedBlock + "\n");
    gs.wizOverrides.machine_end_gcode = updatedEnd.trim() + "\n";
    gs.wizManualEdit = true;
    gs.wizCodeTab = "machine_end_gcode";
    gs.subView = "wizard";
    renderGcodeStudio();
    showToast(tr("🧙 Wstawiono melodię RTTTL do End G-code w Kreatorze!", "🧙 Inserted RTTTL melody into Wizard End G-code!"));
  };
  window.gsV84SetMacroKind = function (k) {
    gs.v84MacroKind = k;
    renderGcodeStudio();
  };
  window.gsV84SetMacroParam = function (k, v) {
    gs.v84MacroParams[k] = Number(v);
    const ta = document.getElementById("gs-v84-macro-ta");
    if (ta) ta.value = gsBuildUtilityMacroGcode(gs.v84MacroKind, gs.v84MacroParams);
  };
  window.gsV84CopyMacro = async function () {
    const txt = gsBuildUtilityMacroGcode(gs.v84MacroKind, gs.v84MacroParams);
    try {
      await navigator.clipboard.writeText(txt);
      showToast(tr("📋 Skopiowano makro serwisowe!", "📋 Copied service macro G-code!"));
    } catch (err) {
      console.warn("Clipboard write failed for service macro:", err);
      showToast(tr("⚠️ Nie udało się skopiować do schowka", "⚠️ Copy to clipboard failed"), "error");
    }
  };
  window.gsV84DownloadMacro = function () {
    const txt = gsBuildUtilityMacroGcode(gs.v84MacroKind, gs.v84MacroParams);
    const fname = `SpoolPilot_${gs.v84MacroKind}.gcode`;
    const blob = new Blob([txt + "\n"], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    showToast(tr(`⬇️ Pobrano ${fname}`, `⬇️ Downloaded ${fname}`));
  };

  // v9.1.0: Full-panel drag-and-drop for .gcode / .3mf files onto G-code Studio
  (function bindStudioGlobalDropzone() {
    const pane = document.getElementById("studio-pane-gcode");
    if (!pane || pane.dataset.v91DropBound) return;
    pane.dataset.v91DropBound = "1";
    let dragDepth = 0;
    pane.addEventListener("dragenter", (e) => {
      if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes("Files")) return;
      e.preventDefault();
      dragDepth += 1;
      pane.style.outline = "2px dashed var(--accent, #22c55e)";
      pane.style.outlineOffset = "-4px";
    });
    pane.addEventListener("dragover", (e) => {
      if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes("Files")) return;
      e.preventDefault();
    });
    pane.addEventListener("dragleave", () => {
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) pane.style.outline = "";
    });
    pane.addEventListener("drop", (e) => {
      dragDepth = 0;
      pane.style.outline = "";
      const files = e.dataTransfer && e.dataTransfer.files;
      if (!files || !files.length) return;
      const f = files[0];
      if (!/\.(gcode|3mf)$/i.test(f.name || "")) return;
      e.preventDefault();
      const targetInp =
        document.getElementById("gs-wiz-apply-file") ||
        document.getElementById("gs-xray-file") ||
        document.getElementById("gs-ev-file") ||
        pane.querySelector('input[type="file"]');
      if (targetInp && typeof DataTransfer === "function") {
        const dt = new DataTransfer();
        dt.items.add(f);
        targetInp.files = dt.files;
        targetInp.dispatchEvent(new Event("change", { bubbles: true }));
        showToast(tr(`📂 Wczytano plik: ${f.name}`, `📂 Loaded file: ${f.name}`));
      }
    });
  })();
})();
