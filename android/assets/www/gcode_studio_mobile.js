/**
 * SpoolPilot Android G-code & Profile Studio (Online PC + 100% Offline Standalone)
 * Polished Dark-Mode Touch UI + Smooth Search + Authentic 3-Voice M1006 Synth & Generator
 */
(function () {
  "use strict";

  const ms = {
    subView: "presets", // presets | nozzles | melodies | wizard | tools
    online: false,
    pcBase: "",
    catalog: null,
    cat: "Wszystkie",
    search: "",
    selected: new Set(),
    expandedId: null,
    nozzle: "0.4",
    height: "Wszystkie",
    profSearch: "",
    melodyKey: "mario",
    melodyVol: 100,
    lastApply: null,
    wizCfg: null,
    wizPreview: null,
    wizCodeTab: "machine_start_gcode",
    mgrData: null,
    mgrTab: "process",
    tempTowerRes: null,
  };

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
      if (typeof currentLang !== "undefined") return currentLang === "pl";
      const sel = document.getElementById("mob-lang");
      if (sel && sel.value) return sel.value === "pl";
    } catch (_) {}
    return true;
  }
  function tr(pl, en) { return isPl() ? pl : en; }
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function mobToast(msg, isErr) {
    if (typeof showToast === "function") showToast(msg, isErr ? "err" : "ok");
    else if (typeof toast === "function") toast(msg, isErr ? "error" : "");
  }

  function resolvePcBase() {
    try {
      if (typeof getPreferredConnMode === "function" && getPreferredConnMode() === "standalone") return "";
      if (typeof getReachablePcBase === "function") return String(getReachablePcBase() || "").replace(/\/+$/, "");
    } catch (_) {}
    return "";
  }

  // --- Authentic 3-Voice Bambu M1006 G-code builder (100% parity with melodies.py) ---
  function buildM1006Offline(notes, volumePct) {
    const vp = Math.max(0, Math.min(100, Math.round(Number(volumePct) || 100)));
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
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return mobToast(tr("Brak obsługi Web Audio API.", "Web Audio API unavailable."), true);
    if (!_ctx) _ctx = new AC();
    if (_ctx.state === "suspended") _ctx.resume();
    const volScale = Math.max(0.05, Math.min(1, (Number(volumePct) || 100) / 100));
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
    const m = (ms.catalog?.melodies || []).find((x) => x.key === key);
    if (m) playMobNotes(m.notes, vol != null ? vol : ms.melodyVol);
  };
  window.mobGsStopMelody = stopMobAudio;

  async function apiPc(path, opts) {
    if (!ms.pcBase) throw new Error(tr("Wymagane połączenie z PC (LAN / Tailscale).", "Requires PC connection (LAN / Tailscale)."));
    const res = await fetch(ms.pcBase + path, opts);
    let data = {};
    try { data = await res.json(); } catch (_) {}
    if (!res.ok) throw new Error(data.detail || data.error || `HTTP ${res.status}`);
    return data;
  }

  window.initMobGcodeStudio = async function (forceRefresh) {
    ensureMobileGsStyles();
    const base = resolvePcBase();
    ms.pcBase = base;
    if (!ms.catalog) {
      ms.catalog = window.GCODE_STUDIO_OFFLINE ? Object.assign({ library_files: [], combos: {} }, window.GCODE_STUDIO_OFFLINE) : null;
      if (ms.catalog && !ms.wizCfg) ms.wizCfg = Object.assign({}, ms.catalog.wizard_default || {});
    }
    renderMobGcodeStudio();

    if (base && (!ms.online || forceRefresh)) {
      try {
        const liveCat = await apiPc("/api/gcode-studio/catalog");
        ms.catalog = liveCat;
        ms.online = true;
        if (!ms.wizCfg && liveCat.wizard_default) ms.wizCfg = Object.assign({}, liveCat.wizard_default);
        renderMobGcodeStudio();
      } catch (_) {
        ms.online = false;
        renderMobGcodeStudio();
      }
    } else if (!base) {
      ms.online = false;
      renderMobGcodeStudio();
    }
  };

  window.mobGsSetView = function (v) {
    ms.subView = v;
    renderMobGcodeStudio();
    if (v === "wizard" && ms.online && !ms.wizPreview) mobGsRefreshWizard();
    if (v === "tools" && ms.online && !ms.mgrData) mobGsLoadProfiles();
  };

  function badgeCls(b) {
    const s = String(b || "").toLowerCase();
    if (s.includes("bezpieczny") || s.includes("ams safe")) return "ok";
    if (s.includes("ryzyko") || s.includes("uwaga")) return "err";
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
      : `<span class="badge warn">📴 ${esc(tr("Offline", "Offline"))}</span>`;

    const tabs = [
      { id: "presets", lbl: `🎛️ ${tr("Presety", "Presets")}` },
      { id: "nozzles", lbl: `🔩 ${tr("Dysze 120", "120 Nozzles")}` },
      { id: "melodies", lbl: `🎵 ${tr("Melodie", "Melodies")}` },
      { id: "wizard", lbl: `🧙 ${tr("Kreator", "Wizard")}` },
      { id: "tools", lbl: `🔧 ${tr("Profile & Narzędzia", "Profiles & Tools")}` },
    ];

    root.innerHTML = `
      <div class="card" style="border-color:rgba(0,174,66,0.42)">
        <div class="row" style="gap:8px;margin-bottom:10px;align-items:center">
          <div style="min-width:0;flex:1">
            <strong style="font-size:0.94rem;display:block">⚙️ ${esc(tr("G-code & Profile Studio", "G-code & Profile Studio"))}</strong>
            <div class="muted" style="font-size:0.71rem">${esc(tr("86 presetów • 120 profili dysz • Melodie M1006", "86 presets • 120 nozzle profiles • M1006 Melodies"))}</div>
          </div>
          ${statusBadge}
          <button type="button" class="btn btn-sm" onclick="initMobGcodeStudio(true)">🔄</button>
        </div>
        <div class="mob-gs-chips">
          ${tabs
            .map(
              (t) => `<button type="button" class="mob-gs-chip ${ms.subView === t.id ? "act" : ""}" onclick="mobGsSetView('${t.id}')">${esc(t.lbl)}</button>`
            )
            .join("")}
        </div>
      </div>
      <div id="mob-gs-body"></div>
    `;

    const body = document.getElementById("mob-gs-body");
    if (!body) return;
    if (ms.subView === "presets") renderMobPresets(body);
    else if (ms.subView === "nozzles") renderMobNozzles(body);
    else if (ms.subView === "melodies") renderMobMelodies(body);
    else if (ms.subView === "wizard") renderMobWizard(body);
    else if (ms.subView === "tools") renderMobTools(body);
  }

  // --- SUBVIEW 1: PRESETS ---
  function buildMobPresetCardsHtml() {
    const c = ms.catalog;
    const q = ms.search.trim().toLowerCase();
    const list = (c.presets || []).filter((p) => {
      if (ms.cat !== "Wszystkie" && ms.cat !== "⭐ Moje Zestawy" && p.category !== ms.cat) return false;
      if (q && !`${p.name} ${p.short_desc} ${p.watch_out} ${p.badge}`.toLowerCase().includes(q)) return false;
      return true;
    });
    if (!list.length) return `<div class="card"><div class="muted">${esc(tr("Brak wyników.", "No matches."))}</div></div>`;
    return list
      .map((p) => {
        const sel = ms.selected.has(p.id);
        const exp = ms.expandedId === p.id;
        return `<div class="card" style="margin-bottom:8px;${sel ? "border-color:#00ae42;background:rgba(0,174,66,0.09)" : ""}" onclick="mobGsToggleSel('${esc(p.id)}')">
          <div class="row" style="align-items:flex-start;gap:8px">
            <div style="min-width:0;flex:1">
              <strong style="font-size:0.84rem">${sel ? "✅ " : ""}${esc(p.icon)} ${esc(p.name)}</strong>
              <div class="muted" style="font-size:0.75rem;margin-top:2px">${esc(p.short_desc)}</div>
            </div>
            <span class="badge ${badgeCls(p.badge)}">${esc(p.badge)}</span>
          </div>
          ${p.watch_out ? `<div style="margin-top:6px;font-size:0.72rem;color:#fcd34d;background:rgba(245,158,11,0.09);padding:5px 7px;border-radius:7px">⚠️ ${esc(p.watch_out)}</div>` : ""}
          <div class="row" style="margin-top:7px;gap:6px" onclick="event.stopPropagation()">
            <button type="button" class="btn btn-sm" onclick="mobGsToggleExp('${esc(p.id)}')">${exp ? "▾ " + esc(tr("Mniej", "Less")) : "▸ " + esc(tr("Opis", "Details"))}</button>
            <div style="display:flex;gap:5px">
              ${p.melody_key ? `<button type="button" class="btn btn-sm btn-c" onclick="mobGsPlayMelody('${esc(p.melody_key)}')">▶</button>` : ""}
              ${p.is_filament_tuned && ms.online ? `<button type="button" class="btn btn-sm btn-p" onclick="mobGsInstallFil('${esc(p.id)}')">📥 PC</button>` : ""}
            </div>
          </div>
          ${exp ? `<div style="margin-top:6px;padding:7px;border-radius:7px;background:rgba(0,0,0,0.3);font-size:0.74rem;white-space:pre-wrap">${esc(p.details)}</div>` : ""}
        </div>`;
      })
      .join("");
  }

  function renderMobPresets(body) {
    const c = ms.catalog;
    const libOpts = (c.library_files || [])
      .map((f) => `<option value="${f.id}">${esc(f.title || f.filename)}</option>`)
      .join("");

    const applyCard = ms.online
      ? `<div class="card" style="border-color:rgba(0,174,66,0.4)">
          <div class="row" style="margin-bottom:6px">
            <strong style="font-size:0.84rem">⚡ ${esc(tr("Zastosuj do pliku na PC", "Apply to File via PC"))} (${ms.selected.size})</strong>
            ${ms.selected.size ? `<button type="button" class="btn btn-sm" onclick="mobGsClearSel()">${esc(tr("Wyczyść", "Clear"))}</button>` : ""}
          </div>
          <input type="file" id="mob-gs-file" accept=".3mf,.gcode" class="inp" style="margin-bottom:6px" />
          <select id="mob-gs-lib" class="inp" style="margin-bottom:8px">
            <option value="">— ${esc(tr("lub wybierz z Biblioteki PC", "or pick from PC Library"))} —</option>
            ${libOpts}
          </select>
          <button type="button" class="btn btn-p btn-lg" style="width:100%" onclick="mobGsApply()" ${ms.selected.size ? "" : "disabled"}>
            ⚡ ${esc(tr("Modyfikuj plik (.3mf / .gcode)", "Modify File (.3mf / .gcode)"))}
          </button>
          ${
            ms.lastApply
              ? `<div style="margin-top:8px;padding:8px;border-radius:8px;background:rgba(0,174,66,0.1);border:1px solid rgba(0,174,66,0.35);font-size:0.78rem">
                  <div class="row" style="margin-bottom:4px">
                    <strong>✅ ${esc(ms.lastApply.output_filename)}</strong>
                    <a class="btn btn-p btn-sm" href="${esc(ms.pcBase + ms.lastApply.download_url)}" target="_blank">⬇️ ${esc(tr("Pobierz", "Download"))}</a>
                  </div>
                  <div class="muted">${(ms.lastApply.changes || []).slice(0, 6).map(esc).join(" • ")}</div>
                </div>`
              : ""
          }
        </div>`
      : `<div class="card" style="border-color:rgba(245,158,11,0.35)">
          <div class="muted" style="font-size:0.76rem">📴 ${esc(tr("Tryb offline: możesz przeglądać wszystkie 86 presetów, opisy i odsłuchiwać melodie. Połącz z PC, aby modyfikować pliki .3mf i instalować profile w Bambu Studio.", "Offline mode: browse all 86 presets & play melodies. Connect to PC to patch .3mf files and install profiles."))}</div>
        </div>`;

    body.innerHTML = `
      ${applyCard}
      <div class="card">
        <input type="search" id="mob-gs-search" class="inp" value="${esc(ms.search)}" placeholder="${esc(tr("Szukaj presetu…", "Search presets…"))}" oninput="mobGsSetSearch(this.value)" />
        <div class="mob-gs-chips" style="margin-top:8px">
          ${(c.categories || [])
            .filter((x) => x !== "⭐ Moje Zestawy")
            .map((cat) => `<button type="button" class="mob-gs-chip ${ms.cat === cat ? "act" : ""}" onclick="mobGsSetCat(${esc(JSON.stringify(cat))})">${esc(cat)}</button>`)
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
  window.mobGsSetCat = function (c) { ms.cat = c; renderMobGcodeStudio(); };
  window.mobGsToggleSel = function (id) {
    if (ms.selected.has(id)) ms.selected.delete(id); else ms.selected.add(id);
    renderMobGcodeStudio();
  };
  window.mobGsClearSel = function () { ms.selected.clear(); renderMobGcodeStudio(); };
  window.mobGsToggleExp = function (id) { ms.expandedId = ms.expandedId === id ? null : id; renderMobGcodeStudio(); };
  window.mobGsApply = async function () {
    const file = document.getElementById("mob-gs-file")?.files?.[0];
    const libId = document.getElementById("mob-gs-lib")?.value || "";
    if (!file && !libId) return mobToast(tr("Wybierz plik lub model z biblioteki.", "Choose a file or library model."), true);
    const fd = new FormData();
    fd.append("preset_ids_json", JSON.stringify(Array.from(ms.selected)));
    fd.append("params_json", "{}");
    if (file) fd.append("file", file); else fd.append("library_model_id", libId);
    try {
      mobToast(tr("Modyfikuję plik na PC…", "Patching file on PC…"));
      ms.lastApply = await apiPc("/api/gcode-studio/apply", { method: "POST", body: fd });
      mobToast(tr("Plik gotowy do pobrania!", "File ready to download!"));
      renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsInstallFil = async function (pid) {
    try {
      await apiPc("/api/gcode-studio/install-filament", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "single", preset_id: pid }),
      });
      mobToast(tr("Zainstalowano profil filamentu na PC!", "Installed filament profile on PC!"));
    } catch (err) { mobToast(err.message, true); }
  };

  // --- SUBVIEW 2: 120 NOZZLE PROFILES & 24 FILAMENTS ---
  function buildMobNozzleListHtml() {
    const c = ms.catalog;
    const q = ms.profSearch.trim().toLowerCase();
    if (ms.nozzle === "filaments") {
      const items = (c.filament_profiles || []).filter((f) => !q || `${f.name} ${f.short_desc} ${f.watch_out}`.toLowerCase().includes(q));
      return items.map((f) => `<div class="card" style="margin-bottom:8px">
        <div class="row" style="gap:8px;align-items:flex-start">
          <strong style="font-size:0.83rem;flex:1">${esc(f.name)}</strong>
          ${f.badge ? `<span class="badge ${badgeCls(f.badge)}">${esc(f.badge)}</span>` : ""}
        </div>
        <div class="muted" style="font-size:0.74rem;margin-top:3px">${esc(f.short_desc)}</div>
        ${f.watch_out ? `<div style="margin-top:5px;font-size:0.72rem;color:#fcd34d">⚠️ ${esc(f.watch_out)}</div>` : ""}
        ${ms.online ? `<button type="button" class="btn btn-p btn-sm" style="margin-top:7px" onclick="mobGsInstallFil('${esc(f.id)}')">📥 ${esc(tr("Zainstaluj na PC", "Install on PC"))}</button>` : ""}
      </div>`).join("") || `<div class="card"><div class="muted">${esc(tr("Brak wyników.", "No matches."))}</div></div>`;
    }
    const allN = (c.process_profiles || []).filter((p) => p.nozzle === ms.nozzle);
    const items = allN.filter((p) => (ms.height === "Wszystkie" || p.height === ms.height) && (!q || `${p.bambu_name} ${p.desc} ${p.watch_out}`.toLowerCase().includes(q)));
    return items.map((p) => {
      const ov = p.process_ov || {};
      const meta = [ov.layer_height ? `H:${ov.layer_height}` : "", ov.wall_loops ? `Walls:${ov.wall_loops}` : "", ov.sparse_infill_density ? `Infill:${ov.sparse_infill_density}` : ""].filter(Boolean).join(" · ");
      return `<div class="card" style="margin-bottom:8px">
        <div class="row" style="gap:8px;align-items:flex-start">
          <strong style="font-size:0.82rem;flex:1">${esc(p.bambu_name.replace(/@BBL.*$/, "").trim())}</strong>
          <span class="badge info">${esc(p.height)}</span>
        </div>
        <div class="muted" style="font-size:0.74rem;margin-top:3px">${esc(p.desc)}</div>
        ${meta ? `<div class="muted" style="font-size:0.71rem;margin-top:3px"><b>${esc(meta)}</b></div>` : ""}
        ${p.watch_out ? `<div style="margin-top:4px;font-size:0.71rem;color:#fcd34d">⚠️ ${esc(p.watch_out)}</div>` : ""}
        ${ms.online ? `<button type="button" class="btn btn-sm btn-p" style="margin-top:7px" onclick="mobGsInstallProc('${esc(p.id)}')">📥 ${esc(tr("Zainstaluj na PC", "Install on PC"))}</button>` : ""}
      </div>`;
    }).join("") || `<div class="card"><div class="muted">${esc(tr("Brak wyników.", "No matches."))}</div></div>`;
  }

  function renderMobNozzles(body) {
    const c = ms.catalog;
    const isFil = ms.nozzle === "filaments";
    const nTabs = [
      { id: "0.2", l: "0.2 mm" }, { id: "0.4", l: "0.4 mm" }, { id: "0.6", l: "0.6 mm" }, { id: "0.8", l: "0.8 mm" },
      { id: "filaments", l: tr("Filamenty (24)", "Filaments (24)") },
    ];
    let heights = [];
    if (!isFil) {
      const allN = (c.process_profiles || []).filter((p) => p.nozzle === ms.nozzle);
      heights = ["Wszystkie", ...Array.from(new Set(allN.map((p) => p.height)))];
      if (!heights.includes(ms.height)) ms.height = "Wszystkie";
    }

    body.innerHTML = `
      <div class="card">
        <div class="mob-gs-chips" style="margin-bottom:8px">
          ${nTabs.map((t) => `<button type="button" class="mob-gs-chip ${ms.nozzle === t.id ? "act" : ""}" onclick="mobGsSetNozzle('${t.id}')">${esc(t.l)}</button>`).join("")}
        </div>
        <input type="search" id="mob-gs-psearch" class="inp" value="${esc(ms.profSearch)}" placeholder="${esc(tr("Szukaj profilu dyszy…", "Search nozzle profile…"))}" oninput="mobGsSetProfSearch(this.value)" />
        ${heights.length ? `<div class="mob-gs-chips" style="margin-top:8px">${heights.map((h) => `<button type="button" class="mob-gs-chip ${ms.height === h ? "act" : ""}" onclick="mobGsSetHeight(${esc(JSON.stringify(h))})">${esc(h)}</button>`).join("")}</div>` : ""}
        ${ms.online && !isFil ? `<button type="button" class="btn btn-p btn-sm" style="margin-top:8px;width:100%" onclick="mobGsInstallNozzleAll('${esc(ms.nozzle)}')">📥 ${esc(tr(`Zainstaluj wszystkie 30 profili (${ms.nozzle} mm) na PC`, `Install all 30 (${ms.nozzle} mm) on PC`))}</button>` : ""}
      </div>
      <div id="mob-gs-profs-wrap">${buildMobNozzleListHtml()}</div>
    `;
  }

  window.mobGsSetNozzle = function (n) { ms.nozzle = n; ms.height = "Wszystkie"; renderMobGcodeStudio(); };
  window.mobGsSetHeight = function (h) { ms.height = h; renderMobGcodeStudio(); };
  window.mobGsSetProfSearch = function (v) {
    ms.profSearch = v;
    const wrap = document.getElementById("mob-gs-profs-wrap");
    if (wrap) wrap.innerHTML = buildMobNozzleListHtml();
  };
  window.mobGsInstallProc = async function (pid) {
    try {
      await apiPc("/api/gcode-studio/install-process", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preset_ids: [pid] }),
      });
      mobToast(tr("Zainstalowano profil na PC!", "Installed profile on PC!"));
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsInstallNozzleAll = async function (n) {
    try {
      const res = await apiPc("/api/gcode-studio/install-process", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ nozzle: n }),
      });
      mobToast(tr(`Zainstalowano ${res.installed_count} profili na PC!`, `Installed ${res.installed_count} profiles on PC!`));
    } catch (err) { mobToast(err.message, true); }
  };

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
          ${mels.map((m) => `<button type="button" class="mob-gs-chip ${m.key === ms.melodyKey ? "act" : ""}" onclick="mobGsSelMel('${esc(m.key)}')">${esc(m.icon)} ${esc(m.label)}</button>`).join("")}
        </div>
        ${cur ? `<div class="muted" style="font-size:0.75rem;margin-bottom:8px">${esc(cur.desc)}</div>` : ""}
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
  window.mobGsCopyMel = function () {
    const ta = document.getElementById("mob-gs-mel-ta");
    if (!ta) return;
    navigator.clipboard?.writeText(ta.value);
    mobToast(tr("Skopiowano G-code M1006!", "Copied M1006 G-code!"));
  };

  // --- SUBVIEW 4: REMOTE G-CODE WIZARD ---
  async function mobGsRefreshWizard() {
    if (!ms.online || !ms.wizCfg) return;
    try {
      ms.wizPreview = await apiPc("/api/gcode-studio/wizard/preview", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ config: ms.wizCfg }),
      });
      renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  }

  function renderMobWizard(body) {
    if (!ms.online) {
      body.innerHTML = `<div class="card"><div class="muted" style="font-size:0.8rem">📴 ${esc(tr("Kreator Stałego G-code wymaga połączenia z komputerem PC (szablony systemowe Bambu Studio są na PC).", "Permanent G-code Wizard requires PC connection (uses Bambu Studio templates on PC)."))}</div></div>`;
      return;
    }
    const c = ms.catalog;
    const cfg = ms.wizCfg || c.wizard_default;
    const tpls = Object.keys(c.wizard_templates || {});
    const pv = ms.wizPreview;
    const gcodeTxt = pv ? (pv.gcodes || pv)[ms.wizCodeTab] || "" : "";

    body.innerHTML = `
      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">🧙 ${esc(tr("Kreator Stałego G-code (PC)", "Permanent G-code Wizard (PC)"))}</strong>
        <div class="mob-gs-chips" style="margin-bottom:8px">
          ${tpls.map((t) => `<button type="button" class="mob-gs-chip" onclick="mobGsWizTpl(${esc(JSON.stringify(t))})">${esc(t)}</button>`).join("")}
        </div>
        <input type="text" class="inp" value="${esc(cfg.profile_name)}" oninput="mobGsWizSet('profile_name', this.value)" style="margin-bottom:6px" placeholder="${esc(tr("Nazwa profilu", "Profile name"))}" />
        <div class="grid2" style="gap:6px;margin-bottom:8px;font-size:0.78rem">
          <label><input type="checkbox" ${cfg.ams_load ? "checked" : ""} onchange="mobGsWizSet('ams_load', this.checked)" /> AMS Load</label>
          <label><input type="checkbox" ${cfg.parallel_preheat ? "checked" : ""} onchange="mobGsWizSet('parallel_preheat', this.checked)" /> Parallel Preheat</label>
          <label><input type="checkbox" ${cfg.vibration_sweep ? "checked" : ""} onchange="mobGsWizSet('vibration_sweep', this.checked)" /> Vibration Test</label>
          <label><input type="checkbox" ${cfg.nozzle_wipe ? "checked" : ""} onchange="mobGsWizSet('nozzle_wipe', this.checked)" /> Nozzle Wipe</label>
          <label><input type="checkbox" ${cfg.anti_ooze_tip ? "checked" : ""} onchange="mobGsWizSet('anti_ooze_tip', this.checked)" /> Anti-Ooze</label>
          <label><input type="checkbox" ${cfg.present_print ? "checked" : ""} onchange="mobGsWizSet('present_print', this.checked)" /> Present Print</label>
          <label><input type="checkbox" ${cfg.wait_bed_cool ? "checked" : ""} onchange="mobGsWizSet('wait_bed_cool', this.checked)" /> Bed Cooldown</label>
          <label><input type="checkbox" ${cfg.auto_eject ? "checked" : ""} onchange="mobGsWizSet('auto_eject', this.checked)" /> Auto-Eject</label>
        </div>
        <div class="grid2" style="gap:6px;margin-bottom:8px">
          <select class="inp" onchange="mobGsWizSet('wait_bed_cool_temp', this.value)">
            ${["35", "39", "42", "45"].map((t) => `<option value="${t}" ${String(cfg.wait_bed_cool_temp || "39") === t ? "selected" : ""}>❄️ ~${t}°C</option>`).join("")}
          </select>
          <input type="number" class="inp" min="0" max="1800" step="15" value="${Number(cfg.wait_bed_cool_sec || 0)}" oninput="mobGsWizSet('wait_bed_cool_sec', Number(this.value || 0))" placeholder="Cool sec (0=auto)" />
        </div>
        <div class="row" style="gap:6px">
          <button type="button" class="btn btn-sm" style="flex:1" onclick="mobGsWizPreviewBtn()">👁️ ${esc(tr("Podgląd", "Preview"))}</button>
          <button type="button" class="btn btn-p btn-sm" style="flex:1" onclick="mobGsWizSave()">💾 ${esc(tr("Zapisz na PC", "Save on PC"))}</button>
        </div>
        ${
          pv
            ? `<div style="margin-top:8px">
                <div class="mob-gs-chips" style="margin-bottom:6px">
                  <button type="button" class="mob-gs-chip ${ms.wizCodeTab === "machine_start_gcode" ? "act" : ""}" onclick="mobGsWizTab('machine_start_gcode')">Start</button>
                  <button type="button" class="mob-gs-chip ${ms.wizCodeTab === "machine_end_gcode" ? "act" : ""}" onclick="mobGsWizTab('machine_end_gcode')">End</button>
                  <button type="button" class="mob-gs-chip ${ms.wizCodeTab === "before_layer_change_gcode" ? "act" : ""}" onclick="mobGsWizTab('before_layer_change_gcode')">Layer</button>
                </div>
                <textarea class="inp" readonly style="min-height:150px;font-family:monospace;font-size:0.7rem">${esc(gcodeTxt)}</textarea>
              </div>`
            : ""
        }
      </div>
    `;
  }

  window.mobGsWizTpl = function (t) { ms.wizCfg = Object.assign({}, ms.catalog.wizard_templates[t]); mobGsRefreshWizard(); };
  window.mobGsWizSet = function (k, v) { ms.wizCfg[k] = v; };
  window.mobGsWizTab = function (t) { ms.wizCodeTab = t; renderMobGcodeStudio(); };
  window.mobGsWizPreviewBtn = mobGsRefreshWizard;
  window.mobGsWizSave = async function () {
    try {
      const res = await apiPc("/api/gcode-studio/wizard/save", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ config: ms.wizCfg }),
      });
      mobToast(tr(`Zapisano profil na PC (${res.saved_paths.length} plik)!`, `Saved profile on PC (${res.saved_paths.length} file)!`));
    } catch (err) { mobToast(err.message, true); }
  };

  // --- SUBVIEW 5: REMOTE PROFILE MANAGER & TEMP TOWER ---
  async function mobGsLoadProfiles() {
    if (!ms.online) return;
    try {
      ms.mgrData = await apiPc("/api/gcode-studio/profiles");
      renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  }

  function renderMobTools(body) {
    if (!ms.online) {
      body.innerHTML = `<div class="card"><div class="muted" style="font-size:0.8rem">📴 ${esc(tr("Menedżer profili Bambu Studio oraz Generator Wieży Temperatur wymagają połączenia z PC.", "Profile Manager & Temperature Tower Generator require PC connection."))}</div></div>`;
      return;
    }
    const profs = ms.mgrData?.profiles || { machine: [], filament: [], process: [] };
    const list = profs[ms.mgrTab] || [];
    const lib3mf = (ms.catalog.library_files || [])
      .filter((f) => String(f.file_ext || "").toLowerCase().includes("3mf"))
      .map((f) => `<option value="${f.id}">${esc(f.title || f.filename)}</option>`)
      .join("");

    body.innerHTML = `
      <div class="card">
        <strong style="font-size:0.86rem;display:block;margin-bottom:6px">🌡️ ${esc(tr("Generator Wieży Temperatur (.3mf)", "Temperature Tower Generator"))}</strong>
        <div class="grid2" style="gap:6px;margin-bottom:6px">
          <input type="number" id="mob-tt-start" class="inp" value="230" placeholder="Start °C" />
          <input type="number" id="mob-tt-end" class="inp" value="195" placeholder="End °C" />
        </div>
        <select id="mob-tt-lib" class="inp" style="margin-bottom:6px"><option value="">— ${esc(tr("Wybierz .3mf z biblioteki PC", "Pick .3mf from PC Library"))} —</option>${lib3mf}</select>
        <input type="file" id="mob-tt-file" accept=".3mf" class="inp" style="margin-bottom:6px" />
        <button type="button" class="btn btn-p btn-sm" style="width:100%" onclick="mobGsTempTower()">🌡️ ${esc(tr("Wygeneruj wieżę", "Generate Tower"))}</button>
        ${ms.tempTowerRes ? `<div style="margin-top:6px"><a class="btn btn-c btn-sm" href="${esc(ms.pcBase + ms.tempTowerRes.download_url)}" target="_blank">⬇️ ${esc(ms.tempTowerRes.output_filename)}</a></div>` : ""}
      </div>

      <div class="card">
        <div class="row" style="margin-bottom:8px">
          <strong style="font-size:0.86rem">🗂️ ${esc(tr("Profile Bambu Studio (PC)", "Bambu Studio Profiles (PC)"))}</strong>
          <button type="button" class="btn btn-sm" onclick="mobGsReloadProfs()">🔄</button>
        </div>
        <div class="mob-gs-chips" style="margin-bottom:8px">
          <button type="button" class="mob-gs-chip ${ms.mgrTab === "machine" ? "act" : ""}" onclick="mobGsMgrTab('machine')">${esc(tr("Drukarki", "Printers"))} (${(profs.machine || []).length})</button>
          <button type="button" class="mob-gs-chip ${ms.mgrTab === "filament" ? "act" : ""}" onclick="mobGsMgrTab('filament')">${esc(tr("Filamenty", "Filaments"))} (${(profs.filament || []).length})</button>
          <button type="button" class="mob-gs-chip ${ms.mgrTab === "process" ? "act" : ""}" onclick="mobGsMgrTab('process')">${esc(tr("Procesy", "Processes"))} (${(profs.process || []).length})</button>
        </div>
        ${list
          .slice(0, 40)
          .map(
            (p) => `<div class="row" style="padding:6px 0;border-bottom:1px solid rgba(255,255,255,0.06);gap:6px">
              <div style="min-width:0;flex:1;font-size:0.78rem"><b>${esc(p.name)}</b></div>
              <button type="button" class="btn btn-sm" onclick="mobGsDelProf(${esc(JSON.stringify(p.path))}, ${esc(JSON.stringify(p.name))})">🗑️</button>
            </div>`
          )
          .join("") || `<div class="muted">${esc(tr("Brak profili.", "No profiles."))}</div>`}
      </div>
    `;
  }

  window.mobGsReloadProfs = mobGsLoadProfiles;
  window.mobGsMgrTab = function (t) { ms.mgrTab = t; renderMobGcodeStudio(); };
  window.mobGsDelProf = async function (path, name) {
    if (!window.confirm(`${tr("Usunąć profil z PC", "Delete PC profile")} "${name}"?`)) return;
    try {
      await apiPc("/api/gcode-studio/profiles/delete", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ json_path: path }),
      });
      mobToast(tr("Usunięto profil na PC.", "Deleted profile on PC."));
      mobGsLoadProfiles();
    } catch (err) { mobToast(err.message, true); }
  };
  window.mobGsTempTower = async function () {
    const file = document.getElementById("mob-tt-file")?.files?.[0];
    const libId = document.getElementById("mob-tt-lib")?.value || "";
    if (!file && !libId) return mobToast(tr("Wybierz .3mf.", "Choose a .3mf."), true);
    const fd = new FormData();
    fd.append("start_temp", document.getElementById("mob-tt-start")?.value || "230");
    fd.append("end_temp", document.getElementById("mob-tt-end")?.value || "195");
    if (file) fd.append("file", file); else fd.append("library_model_id", libId);
    try {
      ms.tempTowerRes = await apiPc("/api/gcode-studio/tools/temp-tower", { method: "POST", body: fd });
      mobToast(tr("Wygenerowano wieżę temperatur!", "Temp tower ready!"));
      renderMobGcodeStudio();
    } catch (err) { mobToast(err.message, true); }
  };
})();
