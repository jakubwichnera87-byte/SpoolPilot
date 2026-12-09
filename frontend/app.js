/* SpoolPilot v8.0 Frontend — Universal Multi-Vendor 3D Printer & Filament Command Center (Bambu Lab • Klipper/Moonraker • PrusaLink • OctoPrint), Universal Slicer Bridge, Mega-Search 3.0, RPG MAX, Burn-Rate & 6-Language i18n */

const state = {
  dashboard: null,
  printerConfig: null,
  hardwarePresets: [],
  wizBrandFilter: "all",
  slicersOverview: null,
  catalogs: null,
  discoverData: null,
  activeDiscoverCat: "hot",
  activeDiscoverDept: "all",
  discoverCatSearch: "",
  rpgSubView: "near",
  rpgTreeFilter: "all",
  rpgChCatFilter: "all",
  rpgChSearch: "",
  gamificationEnabled: true,
  skillTreesExpanded: false,
  challengesExpanded: false,
  ranksLadderExpanded: false,
  curatedIdeasExpanded: true,
  showAll85IdeasOverride: false,
  onboardingDismissed: false,
  cameraOpen: false,
  activeTab: "dashboard",
  lastQuoteShareText: "",
  cloudVerifyMode: "email",
  cloudTfaKey: "",
  langSyncedFromApi: false,
  _langGen: 0,
  ws: null,
  modelSearchItems: [],
  modelSearchPage: 1,
  modelSearchHasMore: false,
  hasRunCustomSearch: false,
  selectedSearchPlatforms: new Set(["all"]),
  modelBookmarks: [],
  bookmarkedKeys: new Map(),
  spoolEndFilterActive: false,
  backupsOverview: null,
  locallyClearedJobKey: null,
  autoClearTriggeredFor: null,
  // v7.1 Mega Recommendation Hub & Dashboard Hero Picks
  dashRecSeed: 0,
  dashHeroPicks: [],
  dashHeroLoading: false,
  dashHeroLoadedOnce: false,
  recData: null,
  recAllItems: [],
  recLanes: [],
  recSmartBlueprints: [],
  recActiveLane: "all",
  recBlueprintThemeFilter: "all",
  recPage: 1,
  recSeed: 0,
  recHasMore: true,
  recDismissedCount: 0,
  recLoading: false,
};

function debounce(fn, waitMs = 260) {
  let timer = null;
  return function (...args) {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => fn.apply(this, args), waitMs);
  };
}

function isDarkHexColor(rawHex) {
  const clean = String(rawHex || "").trim().replace(/^#/, "");
  if (!/^[0-9a-fA-F]{6}$/.test(clean)) return false;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  const lum = 0.299 * r + 0.587 * g + 0.114 * b;
  return lum < 52;
}

function isQuietHoursNow() {
  const s = state.dashboard?.settings;
  if (!s || !s.quiet_hours_enabled) return false;
  const parseMin = (hhmm, def) => {
    const parts = String(hhmm || def).split(":");
    const h = Number(parts[0]);
    const m = Number(parts[1] || 0);
    if (Number.isNaN(h)) return 0;
    return h * 60 + (Number.isNaN(m) ? 0 : m);
  };
  const startM = parseMin(s.quiet_hours_start, "23:00");
  const endM = parseMin(s.quiet_hours_end, "07:00");
  const now = new Date();
  const curM = now.getHours() * 60 + now.getMinutes();
  if (startM === endM) return false;
  return startM > endM ? curM >= startM || curM < endM : curM >= startM && curM < endM;
}

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function _t(key, varsOrFallback, maybeFallback) {
  if (typeof window.t === "function") return window.t(key, varsOrFallback, maybeFallback);
  return typeof varsOrFallback === "string" ? varsOrFallback : key;
}

function isPlLang() {
  return (typeof window.getCurrentLang === "function" ? window.getCurrentLang() : "en") === "pl";
}

function isGamificationOn() {
  return state.gamificationEnabled !== false;
}

function applyGamificationVisibility(enabled) {
  const on = Boolean(enabled);
  state.gamificationEnabled = on;
  document.body?.classList.toggle("gamification-off", !on);
  if (!on && state.activeTab === "rpg" && typeof window.switchTab === "function") {
    window.switchTab("dashboard");
  }
  const dashHdr = $("#dash-recs-card h2");
  if (dashHdr) {
    dashHdr.textContent = on
      ? _t("dash_rec.title")
      : isPlLang()
      ? "🎯 Co Wydrukować Teraz? — Spersonalizowane Propozycje AI"
      : "🎯 What to Print Next? — Personalized AI Picks";
  }
  const dashSub = $("#dash-rec-sub");
  if (dashSub) {
    dashSub.textContent = on
      ? _t("dash_rec.sub")
      : isPlLang()
      ? "Analiza Twoich wydruków i aktywnych szpul w AMS — 12 najlepszych propozycji gotowych do druku!"
      : "Tailored to your print history & mounted AMS spools — 12 top picks ready to print!";
  }
}

function formatDryerCountdown(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  if (hrs > 0) return `${hrs}h ${String(mins).padStart(2, "0")}m`;
  if (mins > 0) return `${mins}m`;
  return s > 0 ? "<1m" : "0m";
}

function parseUtcIsoMs(iso) {
  if (!iso) return NaN;
  const raw = String(iso).trim().replace(" ", "T");
  const hasTz = /[zZ]$|[+-]\d{2}:?\d{2}$/.test(raw);
  return new Date(hasTz ? raw : `${raw}Z`).getTime();
}

function computeRemainingDrySec(dr) {
  if (!dr) return 0;
  if (dr.drying_until) {
    const ms = parseUtcIsoMs(dr.drying_until);
    if (Number.isFinite(ms)) return Math.max(0, Math.floor((ms - Date.now()) / 1000));
  }
  return Math.max(0, Math.floor(Number(dr.drying_remaining_sec || 0)));
}

function getMoistureState(dr) {
  if (!dr) return "dry";
  if (dr.is_drying || dr.moisture_state === "drying" || dr.status === "drying") {
    if (dr.drying_until) {
      const rem = computeRemainingDrySec(dr);
      if (rem <= 0) return "dry";
    }
    return "drying";
  }
  if (dr.moisture_state === "wet" || dr.needs_drying || dr.status === "due") return "wet";
  if (dr.moisture_state === "soon" || dr.status === "soon") return "soon";
  return "dry";
}

function trDryingLabel(dr) {
  if (!dr) return "";
  const st = getMoistureState(dr);
  if (st === "drying") {
    const rem = computeRemainingDrySec(dr);
    return `${_t("dry.state_drying", "Drying")} ${formatDryerCountdown(rem)}`;
  }
  if (st === "wet") return _t("dry.state_wet", "Wet");
  if (st === "soon") return _t("dry.state_soon", "Dry Soon");
  return _t("dry.state_dry", "Dry");
}

// Whole-print colour-change view under the live spool chip: the next change spelled out (time, slot, spool),
// a bar coloured by which filament prints when, and an expandable list of every change with its clock time.
function ccSpoolName(c) {
  if (!c) return "";
  let ams = c.ams_id;
  let slot = c.slot_id;
  if (ams === null || ams === undefined) {
    const m = /^([A-Z])(\d)$/.exec(String(c.slot_label || "")); // "A3" -> AMS 0, slot 2
    if (!m) return "";
    ams = m[1].charCodeAt(0) - 65;
    slot = Number(m[2]) - 1;
  }
  const sp = (state.dashboard?.spools || []).find((s) =>
    (s.assigned_slots || []).some((a) => Number(a.ams_id) === Number(ams) && Number(a.slot_id) === Number(slot)),
  );
  return sp ? [sp.material, sp.subtype, sp.color_name].filter(Boolean).join(" ") : "";
}

function ccPhysicalTrayKey(c) {
  if (!c) return "";
  if (c.ams_id !== null && c.ams_id !== undefined && c.slot_id !== null && c.slot_id !== undefined) {
    return `t:${Number(c.ams_id)}:${Number(c.slot_id)}`;
  }
  const lbl = String(c.slot_label || "").trim().toUpperCase();
  if (lbl) return `l:${lbl}`;
  return `f:${Number(c.filament || 0)}`;
}

function collapseSameTraySchedule(sched, startObj) {
  if (!Array.isArray(sched) || !sched.length) return [];
  let prevKey = startObj ? ccPhysicalTrayKey(startObj) : "";
  const seenKeys = new Set();
  if (prevKey) seenKeys.add(prevKey);
  const out = [];
  for (const c of sched) {
    if (!c) continue;
    const key = ccPhysicalTrayKey(c);
    if (key) seenKeys.add(key);
    if (prevKey && key === prevKey) continue;
    out.push(c);
    prevKey = key;
  }
  return seenKeys.size <= 1 ? [] : out;
}

function renderColorTimeline(anchor, ncc, remMin, layer) {
  let el = document.getElementById("live-cc-timeline");
  const rawSched = ncc && Array.isArray(ncc.schedule) ? ncc.schedule : [];
  const sched = collapseSameTraySchedule(rawSched, ncc?.start || null);
  if (!anchor || !sched.length || remMin <= 0) {
    if (el) el.remove();
    return;
  }
  if (!el) {
    el = document.createElement("div");
    el.id = "live-cc-timeline";
    el.style.cssText = "margin-top:8px;padding:8px 10px;border-radius:10px;background:rgba(56,189,248,0.07);border:1px solid rgba(56,189,248,0.3);font-size:0.8rem";
    const host = anchor.closest(".job-metrics-row") || anchor;
    host.insertAdjacentElement("afterend", el);
  }
  const pl = isPlLang();
  const total = Math.max(Number(ncc.total_min || 0), remMin, ...sched.map((c) => Number(c.remaining_min) || 0), 1);
  const slicerCur = Number(layer) <= 0
    ? total
    : (Number(ncc.slicer_rem_cur) > 0 ? Number(ncc.slicer_rem_cur) : Math.min(total, remMin));
  const items = sched.map((c) => ({
    ...c,
    done: Number(c.layer) < layer || (Number(c.layer) === layer && Number(c.remaining_min) >= slicerCur),
  }));
  const upcoming = items.filter((c) => !c.done);
  const pos = (rm) => Math.max(0, Math.min(100, ((total - rm) / total) * 100));
  // Slicer minutes -> real minutes, scaled proportionally against current slicer mark
  const tf = Number(ncc.time_factor) > 0 ? Number(ncc.time_factor) : 1;
  const real = (m) => Math.max(0, Math.round(m * tf));
  const etaForChange = (c) => {
    const cRem = Number(c.remaining_min || 0);
    if (slicerCur > 0) return Math.max(0, Math.round(remMin * (Math.max(0, slicerCur - cRem) / slicerCur)));
    return real(Math.max(0, remMin - cRem));
  };
  const clockReal = (realMin) => new Date(Date.now() + Math.max(0, Math.round(realMin)) * 60000).toLocaleTimeString(pl ? "pl-PL" : undefined, { hour: "2-digit", minute: "2-digit" });
  const fmtInReal = (mRaw) => {
    const m = Math.max(0, Math.round(mRaw));
    return m < 1 ? (pl ? "teraz" : "now") : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`;
  };
  const dot = (col, size = 11) => `<span style="display:inline-block;width:${size}px;height:${size}px;border-radius:50%;background:${esc(col || "#64748b")};border:1px solid rgba(255,255,255,.45);vertical-align:middle"></span>`;
  const who = (c) => {
    const nm = ccSpoolName(c);
    return `<strong>${esc(c.slot_label || "F" + c.filament)}</strong>${nm ? ` ${esc(nm)}` : ""}`;
  };
  // Bar segments: each stretch is painted with the filament that prints during it
  const segs = [];
  let fromP = 0;
  let col = ncc.start?.color || "#94a3b8";
  items.forEach((c) => {
    const p = pos(Number(c.remaining_min));
    if (p > fromP) segs.push({ a: fromP, b: p, col });
    fromP = p;
    col = c.color || "#94a3b8";
  });
  segs.push({ a: fromP, b: 100, col });
  const nowP = Number(layer) <= 0 ? 0 : pos(slicerCur);
  const bar = segs
    .map((g) => `<span style="position:absolute;top:0;bottom:0;left:${g.a.toFixed(2)}%;width:${Math.max(0.3, g.b - g.a).toFixed(2)}%;background:${esc(g.col)};opacity:${g.b <= nowP ? 0.35 : 0.95}"></span>`)
    .join("");
  let head;
  if (upcoming.length) {
    const n = upcoming[0];
    const hasExactNext =
      ncc.minutes !== null &&
      ncc.minutes !== undefined &&
      ncc.minutes !== "" &&
      Number.isFinite(Number(ncc.minutes)) &&
      Number(ncc.layer) === Number(n.layer);
    const nextRealMin = hasExactNext ? Math.max(0, Number(ncc.minutes)) : etaForChange(n);
    head = `<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">${dot(n.color, 16)}<span>🎨 ${pl ? "Następna zmiana" : "Next change"}: <strong style="font-size:0.95rem">${clockReal(nextRealMin)}</strong> (${pl ? "za" : "in"} ${fmtInReal(nextRealMin)}) → ${who(n)}</span><span class="muted-line" style="display:inline;margin-left:auto">${pl ? "warstwa" : "layer"} ${Number(n.layer)} • ${pl ? "zostało" : "left"} ${upcoming.length}/${items.length}</span></div>`;
  } else {
    head = `<div>🎨 ${pl ? `Wszystkie zmiany koloru za nami (${items.length}) — do końca jednym kolorem` : `All ${items.length} colour changes done — one colour to the end`}</div>`;
  }
  const wasOpen = el.querySelector("details")?.open;
  const rows = upcoming
    .map((c, i) => {
      const mReal = etaForChange(c);
      return `<div style="display:grid;grid-template-columns:66px 86px 74px 1fr;gap:6px;align-items:center;padding:3px 0;border-top:1px solid rgba(255,255,255,.06)${i === 0 ? ";font-weight:600" : ""}"><span>${clockReal(mReal)}</span><span class="muted-line" style="display:inline">${pl ? "za" : "in"} ${fmtInReal(mReal)}</span><span class="muted-line" style="display:inline">${pl ? "warstwa" : "layer"} ${Number(c.layer)}</span><span>${dot(c.color)} → ${who(c)}</span></div>`;
    })
    .join("");
  el.innerHTML = `${head}
    <div style="position:relative;height:16px;margin:8px 0 3px;border-radius:8px;overflow:hidden;background:rgba(255,255,255,0.08)">${bar}
      <span style="position:absolute;top:-1px;bottom:-1px;width:3px;margin-left:-1px;background:#fff;box-shadow:0 0 4px #000;left:${nowP.toFixed(2)}%"></span></div>
    <div style="display:flex;justify-content:space-between" class="muted-line"><span>start</span><span>${pl ? "teraz" : "now"} ${Math.round(nowP)}%</span><span title="${esc(pl ? `Tempo tego wydruku: ×${tf.toFixed(2)} względem szacunku slicera (bez pauz)` : `This print runs at ×${tf.toFixed(2)} of the slicer estimate (pauses excluded)`)}">${pl ? "koniec" : "end"} ${clockReal(remMin)}${Math.abs(tf - 1) >= 0.03 ? ` (${tf < 1 ? "−" : "+"}${Math.round(Math.abs(tf - 1) * 100)}% ${pl ? "tempo" : "pace"})` : ""}</span></div>
    ${upcoming.length ? `<details style="margin-top:5px"${wasOpen ? " open" : ""}><summary style="cursor:pointer">📋 ${pl ? `Lista zmian (${upcoming.length})` : `All changes (${upcoming.length})`}</summary><div style="margin-top:4px;max-height:320px;overflow:auto">${rows}</div></details>` : ""}`;
}

// "dried 3 days ago" / "never dried" for slot and spool cards (moisture state alone said nothing about when).
function dryAgoText(dr) {
  const pl = isPlLang();
  if (!dr || !dr.last_dried_at) return pl ? "nie suszona" : "never dried";
  const t = parseUtcIsoMs(dr.last_dried_at);
  if (!Number.isFinite(t)) return "";
  const days = Math.floor((Date.now() - t) / 86400000);
  if (days <= 0) return pl ? "suszona dziś" : "dried today";
  if (days === 1) return pl ? "suszona wczoraj" : "dried yesterday";
  return pl ? `suszona ${days} dni temu` : `dried ${days} days ago`;
}

function dryPillTitle(dr) {
  const pl = isPlLang();
  if (!dr || !dr.last_dried_at) return pl ? "Stan wilgotności. Brak zapisanego suszenia." : "Moisture state. No drying recorded.";
  const extra = `${dr.last_dried_hours ? ` ${dr.last_dried_hours}h` : ""}${dr.last_dried_temp ? ` @ ${window.fmtTemp(dr.last_dried_temp, 0)}` : ""}`;
  return `${pl ? "Stan wilgotności. Ostatnie suszenie" : "Moisture state. Last dried"}: ${fmtDate(dr.last_dried_at)}${extra}`;
}

function fmtFlowRatio(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return "";
  return n.toFixed(3).replace(/0$/, "");
}

function buildCalibrationSummaryHtml(sp) {
  if (!sp) return "";
  const parts = [];
  if (sp.flow_ratio !== null && sp.flow_ratio !== undefined && sp.flow_ratio !== "") {
    parts.push(`${esc(_t("cal.flow_short", "Flow"))} <strong>${fmtFlowRatio(sp.flow_ratio)}</strong>`);
  }
  if (sp.pa_k !== null && sp.pa_k !== undefined && sp.pa_k !== "") {
    parts.push(`K <strong>${Number(sp.pa_k).toFixed(3)}</strong>`);
  }
  const noz = sp.nozzle_temp ?? sp.nozzle_temp_opt;
  const bed = sp.bed_temp ?? sp.bed_temp_opt;
  if (noz !== null && noz !== undefined && bed !== null && bed !== undefined) {
    parts.push(`<strong>${window.convTempNum(noz, 0)}/${window.fmtTemp(bed, 0)}</strong>`);
  } else if (noz !== null && noz !== undefined) {
    const nozLbl = _t("cal.nozzle_temp", "Nozzle").replace(/\s*\(°[CF]\)\s*$/i, "");
    parts.push(`${esc(nozLbl)} <strong>${window.fmtTemp(noz, 0)}</strong>`);
  } else if (bed !== null && bed !== undefined) {
    const bedLbl = _t("cal.bed_temp", "Bed").replace(/\s*\(°[CF]\)\s*$/i, "");
    parts.push(`${esc(bedLbl)} <strong>${window.fmtTemp(bed, 0)}</strong>`);
  }
  if (!parts.length) return "";
  return `<div class="cal-summary-line">${parts.join(" · ")}</div>`;
}

function renderWasteStrip(waste, containerId) {
  const el = document.getElementById(containerId);
  if (!el) return;
  const w = waste || {};
  const purgeG = Number(w.completed_purge_grams ?? w.total_purge_grams ?? 0);
  const scrapG = Number(w.failed_scrap_grams || 0);
  const wastePct = Number(w.waste_pct || 0);
  const wasteCost = Number(w.total_waste_cost_pln || 0);
  el.innerHTML = `
    <div class="waste-kpi-cell">
      <span class="waste-kpi-lbl">${esc(_t("waste.purge", "Purge Waste"))}</span>
      <span class="waste-kpi-val">${purgeG.toFixed(1)} g</span>
    </div>
    <div class="waste-kpi-cell">
      <span class="waste-kpi-lbl">${esc(_t("waste.failed_scrap", "Failed Scrap"))}</span>
      <span class="waste-kpi-val">${scrapG.toFixed(1)} g</span>
    </div>
    <div class="waste-kpi-cell">
      <span class="waste-kpi-lbl">${esc(_t("waste.total_pct", "Total Waste %"))}</span>
      <span class="waste-kpi-val">${wastePct.toFixed(1)}%</span>
    </div>
    <div class="waste-kpi-cell">
      <span class="waste-kpi-lbl">${esc(_t("waste.scrap_cost", "Scrap Cost"))}</span>
      <span class="waste-kpi-val">${fmtPln(wasteCost)}</span>
    </div>`;
}

function trAiSummary(raw) {
  const s = String(raw || "").trim();
  if (!s) return _t("live.ai_guard_idle");
  if (isPlLang()) return s;
  if (s.includes("Czuwa") || s.includes("Oczekiwanie") || s.includes("Brak aktywnego")) return _t("live.ai_guard_idle");
  if (s.includes("czysto") || s.includes("Prawidłowy")) return "Frame clean — print looks healthy";
  if (s.includes("SPAGHETTI") || s.includes("ALARM")) return "Potential Spaghetti / Blob detected!";
  if (!/[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]/.test(s)) return s;
  return _t("live.ai_guard_idle");
}

function trPlugStatus(raw) {
  const s = String(raw || "");
  if (isPlLang() || !s) return s;
  if (s.includes("Uzbrojono") || s.includes("uzbrojony")) return "Night Auto-Off armed (waits for cooldown)";
  return "Auto-Off standby";
}

function trBackupTargetLabel(raw) {
  const s = String(raw || "");
  if (isPlLang() || !s) return s;
  return s
    .replace(/Dokumenty \(Lokalne kopie\)/gi, "Documents (Local Backups)")
    .replace(/Dysk Google \(Google Drive\)/gi, "Google Drive")
    .replace(/Katalog aplikacji/gi, "App Data Folder")
    .replace(/Własny folder/gi, "Custom Folder");
}

function trFitLabel(m) {
  if (!m) return "";
  if (isPlLang() && m.fit_label_pl) return m.fit_label_pl;
  const spec = resolvePrinterSpec();
  const fit = String(m.fits_a1_mini || "ok");
  if (fit === "ok") return `✅ Fits ${spec.model} (${spec.volShort})`;
  if (fit === "rotate45") return `🔄 Fits ${spec.model} rotated 45°`;
  if (fit.startsWith("scale:")) return `⚠️ Scale to ${fit.split(":")[1]}% (${spec.model})`;
  return "📐 CAD / 3MF Model";
}

function trMatchedSpoolLabel(raw) {
  const s = String(raw || "");
  if (isPlLang() || !s) return s;
  if (s === "Brak szpuli") return "No matching spool";
  return s.replace(/wolne\)/g, "free)");
}

const SORT_GROUPS_28 = [
  {
    pl: "🧠 AI & Moja Drukarka (7)",
    en: "🧠 AI & My Printer (7)",
    items: [
      ["smart", "🧠 AI Smart Score (Najlepsze 6 baz)", "🧠 AI Smart Score (Best across 6 engines)"],
      ["taste", "🧬 Dopasowanie do Twojego gustu", "🧬 Personal Taste Match"],
      ["ready_now", "✅ Gotowe do druku z moich szpul", "✅ Ready to Print with My Spools"],
      ["ams_match", "🎨 Najlepsze dopasowanie palety AMS", "🎨 Best AMS Color Palette Match"],
      ["spool_killer", "♻️ Spool Killer (idealne pod końcówki)", "♻️ Spool Killer (finish remnants)"],
      ["xp", "🏆 Najwięcej punktów +XP", "🏆 Highest +XP Reward"],
      ["next_upgrade", "🟢 Najlepsze ulepszenia mojej drukarki", "🟢 Top Upgrades for Active Printer"],
    ],
  },
  {
    pl: "⏱️ Czas & Bezpieczeństwo (5)",
    en: "⏱️ Time & Safety (5)",
    items: [
      ["fastest", "⚡ Najszybszy druk (min rosnąco)", "⚡ Fastest Print (min asc)"],
      ["longest", "🌙 Najdłuższe projekty (maratony)", "🌙 Longest Endurance Builds"],
      ["time_of_day", "🕒 Idealne na obecną porę dnia", "🕒 Best for Current Time of Day"],
      ["night_safe", "🛡️ Bezpieczne na noc (bez podpór)", "🛡️ Overnight Safe (support-free)"],
      ["quick_win", "🎯 Szybki efekt (<60m + wysoka ocena)", "🎯 Quick Win (<60m + top rated)"],
    ],
  },
  {
    pl: "💰 Koszt, Waga & ROI (6)",
    en: "💰 Cost, Weight & ROI (6)",
    items: [
      ["cheapest", "🪙 Najniższy koszt własny (PLN)", "🪙 Lowest Self-Cost"],
      ["priciest", "💎 Największe projekty (koszt malejąco)", "💎 Largest Showcase Projects"],
      ["lightest", "🪶 Najlżejsze w gramach (g ↑)", "🪶 Lightest Weight (g ↑)"],
      ["heaviest", "🧱 Najcięższe konstrukcje (g ↓)", "🧱 Heaviest Builds (g ↓)"],
      ["roi", "💼 Najwyższy potencjał zysku ROI", "💼 Highest Sales / ROI Value"],
      ["zero_waste", "🔥 Zero-Waste (<30 g mikro-hity)", "🔥 Zero-Waste (<30 g micro-hits)"],
    ],
  },
  {
    pl: "🌍 Społeczność & Odkrywanie (10)",
    en: "🌍 Community & Discovery (10)",
    items: [
      ["downloads", "⬇️ TOP Pobrań Wszech Czasów", "⬇️ All-Time Most Downloads"],
      ["likes", "❤️ Najwięcej polubień", "❤️ Most Likes"],
      ["makes", "🖨️ Najwięcej udanych wydruków (Makes)", "🖨️ Most Verified Makes"],
      ["proven_ratio", "🏅 Najpewniejsze (Makes / Pobrania)", "🏅 Highest Make-to-Download Ratio"],
      ["viral_ratio", "🚀 Wschodzące hity (Likes / Pobrania)", "🚀 Viral Ratio (Likes / Downloads)"],
      ["rating", "⭐ Najwyższa ocena użytkowników", "⭐ Highest Community Rating"],
      ["hidden_gems", "🔮 Ukryte Perełki (<800 pobrań, ocena ≥4.7)", "🔮 Hidden Gems (<800 dl, ≥4.7★)"],
      ["newest", "🆕 Najnowsze publikacje", "🆕 Newest Releases"],
      ["small_bed", "📐 Kompaktowe pod mały stół (A1 Mini)", "📐 Compact Bed Friendly (A1 Mini)"],
      ["random", "🎲 Losowe odkrycia (Tasuj!)", "🎲 Serendipity Shuffle"],
    ],
  },
];

function populateSort28Selects() {
  const pl = isPlLang();
  $$(".js-sort-28-select").forEach((sel) => {
    if (document.activeElement === sel && sel.options.length > 5) return;
    const prev = sel.value || "smart";
    sel.innerHTML = SORT_GROUPS_28.map((grp) => {
      const opts = grp.items
        .filter(([id]) => isGamificationOn() || id !== "xp")
        .map(([id, lblPl, lblEn]) => `<option value="${id}">${esc(pl ? lblPl : lblEn)}</option>`)
        .join("");
      return `<optgroup label="${esc(pl ? grp.pl : grp.en)}">${opts}</optgroup>`;
    }).join("");
    if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
    else sel.value = "smart";
  });
}

const PRINTER_MODEL_SPECS = {
  "A1 Mini": {
    model: "A1 Mini",
    dims: [180, 180, 180],
    tag: "Bedslinger",
    enclosed: false,
    heated_chamber: false,
    dual_nozzle: false,
    has_aux_fan: false,
    max_nozzle_c: 300,
    max_bed_c: 80,
    max_chamber_c: 0,
    default_ams: "ams_lite",
  },
  A1: {
    model: "A1",
    dims: [256, 256, 256],
    tag: "Bedslinger",
    enclosed: false,
    heated_chamber: false,
    dual_nozzle: false,
    has_aux_fan: false,
    max_nozzle_c: 300,
    max_bed_c: 100,
    max_chamber_c: 0,
    default_ams: "ams_lite",
  },
  P1P: {
    model: "P1P",
    dims: [256, 256, 256],
    tag: "CoreXY",
    enclosed: false,
    heated_chamber: false,
    dual_nozzle: false,
    has_aux_fan: true,
    max_nozzle_c: 300,
    max_bed_c: 100,
    max_chamber_c: 0,
    default_ams: "ams_std",
  },
  P1S: {
    model: "P1S",
    dims: [256, 256, 256],
    tag: "CoreXY",
    enclosed: true,
    heated_chamber: false,
    dual_nozzle: false,
    has_aux_fan: true,
    max_nozzle_c: 300,
    max_bed_c: 100,
    max_chamber_c: 0,
    default_ams: "ams_std",
  },
  X1: {
    model: "X1",
    dims: [256, 256, 256],
    tag: "Lidar",
    enclosed: true,
    heated_chamber: false,
    dual_nozzle: false,
    has_aux_fan: true,
    max_nozzle_c: 300,
    max_bed_c: 110,
    max_chamber_c: 0,
    default_ams: "ams_std",
  },
  X1C: {
    model: "X1C",
    dims: [256, 256, 256],
    tag: "Lidar",
    enclosed: true,
    heated_chamber: false,
    dual_nozzle: false,
    has_aux_fan: true,
    max_nozzle_c: 300,
    max_bed_c: 110,
    max_chamber_c: 0,
    default_ams: "ams_std",
  },
  X1E: {
    model: "X1E",
    dims: [256, 256, 256],
    tag: "Chamber 60°C",
    enclosed: true,
    heated_chamber: true,
    dual_nozzle: false,
    has_aux_fan: true,
    max_nozzle_c: 320,
    max_bed_c: 120,
    max_chamber_c: 60,
    default_ams: "ams_std",
  },
  H2D: {
    model: "H2D",
    dims: [350, 320, 325],
    tag: "Dual Nozzle",
    enclosed: true,
    heated_chamber: true,
    dual_nozzle: true,
    has_aux_fan: true,
    max_nozzle_c: 350,
    max_bed_c: 120,
    max_chamber_c: 65,
    default_ams: "ams_2_pro",
  },
  "H2D Laser": {
    model: "H2D Laser",
    dims: [350, 320, 325],
    tag: "Dual Nozzle • Laser",
    enclosed: true,
    heated_chamber: true,
    dual_nozzle: true,
    has_aux_fan: true,
    max_nozzle_c: 350,
    max_bed_c: 120,
    max_chamber_c: 65,
    default_ams: "ams_2_pro",
  },
};

function normalizeModelName(rawModel) {
  const s = String(rawModel || "").trim();
  if (!s) return "A1 Mini";
  if (PRINTER_MODEL_SPECS[s]) return s;
  const u = s.toUpperCase();
  if (u.includes("H2D") && u.includes("LASER")) return "H2D Laser";
  if (u.includes("H2D") || u === "O1D") return "H2D";
  if (u.includes("X1E") || u === "C13") return "X1E";
  if (u.includes("X1C") || u.includes("CARBON") || u === "BL-P001") return "X1C";
  if (u.includes("X1")) return "X1";
  if (u.includes("P1S") || u === "C12") return "P1S";
  if (u.includes("P1P") || u === "C11") return "P1P";
  if (u.includes("MINI") || u === "N1") return "A1 Mini";
  if (u === "A1" || u.includes("A1 ") || u === "N2S") return "A1";
  return s;
}

function resolvePrinterSpec(prOverride = null) {
  const cfg = state.dashboard?.printer_config || {};
  const live = prOverride || state.dashboard?.printer || {};
  const candidateRaw = live.printer_spec || live.spec || (!prOverride ? (cfg.spec || cfg.printer_spec) : null) || {};
  const driverType = String(live.driver_type || cfg.driver_type || candidateRaw.driver_type || "bambu").toLowerCase();
  const rawModelInput = String(live.model || (!prOverride ? cfg.model : "") || candidateRaw.model || "A1 Mini").trim();
  const modelKey = driverType === "bambu" ? normalizeModelName(rawModelInput) : (rawModelInput || "3D Printer");
  const base = PRINTER_MODEL_SPECS[modelKey] || {
    model: modelKey,
    dims: [220, 220, 250],
    tag: driverType === "moonraker" ? "Klipper" : driverType === "prusalink" ? "PrusaLink" : driverType === "octoprint" ? "OctoPrint" : "FDM",
    enclosed: false,
    heated_chamber: false,
    dual_nozzle: false,
    has_aux_fan: false,
    max_nozzle_c: 300,
    max_bed_c: 110,
    max_chamber_c: 0,
    default_ams: driverType === "bambu" ? "ams_lite" : "none",
  };
  const rawSpec = candidateRaw || {};

  let dims = base.dims.slice();
  if (Array.isArray(rawSpec.build_volume) && rawSpec.build_volume.length >= 3) {
    dims = rawSpec.build_volume.map((n) => Number(n) || 220);
  } else if (Array.isArray(rawSpec.dims) && rawSpec.dims.length >= 3) {
    dims = rawSpec.dims.map((n) => Number(n) || 220);
  } else if (rawSpec.build_x || rawSpec.bed_x || rawSpec.x_mm || cfg.bed_x || live.bed_x) {
    dims = [
      Number(rawSpec.build_x || rawSpec.bed_x || rawSpec.x_mm || live.bed_x || cfg.bed_x || base.dims[0]),
      Number(rawSpec.build_y || rawSpec.bed_y || rawSpec.y_mm || live.bed_y || cfg.bed_y || base.dims[1]),
      Number(rawSpec.build_z || rawSpec.bed_z || rawSpec.z_mm || live.bed_z || cfg.bed_z || base.dims[2]),
    ];
  }

  const [bx, by, bz] = dims;
  const enclosed = Boolean(rawSpec.enclosed ?? base.enclosed);
  const heatedChamber = Boolean(rawSpec.heated_chamber ?? rawSpec.chamber_heater ?? rawSpec.active_chamber ?? base.heated_chamber);
  const dualNozzle = Boolean(rawSpec.dual_nozzle ?? base.dual_nozzle);
  const hasAuxFan = Boolean(rawSpec.has_aux_fan ?? rawSpec.aux_fan ?? base.has_aux_fan ?? enclosed);
  const volShort = bx === by && by === bz && bx === 256 ? "256³ mm" : `${bx}×${by}×${bz} mm`;
  const tag = rawSpec.tag || rawSpec.kinematics_label || base.tag || "";
  const badgeText =
    rawSpec.badge ||
    (modelKey === "A1 Mini" ? `${modelKey} (${volShort})` : `${modelKey} (${volShort}${tag ? ` • ${tag}` : ""})`);

  return {
    model: modelKey,
    driver_type: driverType,
    brand: live.brand || cfg.brand || rawSpec.brand || (driverType === "bambu" ? "Bambu Lab" : ""),
    support_badge: live.support_badge || cfg.support_badge || (driverType === "bambu" ? "Verified" : "Beta"),
    bx,
    by,
    bz,
    dims: [bx, by, bz],
    volShort,
    badgeText,
    enclosed,
    heated_chamber: heatedChamber,
    dual_nozzle: dualNozzle,
    has_aux_fan: hasAuxFan,
    max_nozzle_c: Number(rawSpec.max_nozzle_c || rawSpec.nozzle_max_c || base.max_nozzle_c || 300),
    max_bed_c: Number(rawSpec.max_bed_c || rawSpec.bed_max_c || base.max_bed_c || 100),
    max_chamber_c: Number(rawSpec.max_chamber_c || rawSpec.chamber_max_c || base.max_chamber_c || 0),
    default_ams: driverType === "bambu" ? (rawSpec.default_ams || base.default_ams || "ams_lite") : "none",
  };
}

function formatDriverBadgeMeta(driverTypeRaw, supportBadgeRaw = "") {
  const dt = String(driverTypeRaw || "bambu").toLowerCase();
  if (dt === "moonraker") return { cls: "beta", text: _t("drv.moonraker_beta", "⚡ Klipper / Moonraker • Beta"), proto: "Moonraker REST" };
  if (dt === "prusalink") return { cls: "beta", text: _t("drv.prusalink_beta", "🟠 PrusaLink • Beta"), proto: "PrusaLink REST" };
  if (dt === "octoprint") return { cls: "beta", text: _t("drv.octoprint_beta", "🐙 OctoPrint • Beta"), proto: "OctoPrint REST" };
  const verified = String(supportBadgeRaw || "Verified").toLowerCase() !== "beta";
  return {
    cls: verified ? "verified" : "beta",
    text: _t("drv.bambu_verified", "✓ Bambu Lab • Verified"),
    proto: "LAN MQTT",
  };
}

function updatePrinterSpecHint(modelVal) {
  const hintEl = $("#pr-model-spec-hint");
  if (!hintEl) return;
  const drv = String($("#inp-pr-driver")?.value || state.dashboard?.printer_config?.driver_type || "bambu").toLowerCase();
  if (drv !== "bambu") {
    const bx = Number($("#inp-pr-bed-x")?.value || 220);
    const by = Number($("#inp-pr-bed-y")?.value || 220);
    const bz = Number($("#inp-pr-bed-z")?.value || 250);
    const watts = Number($("#inp-pr-watts")?.value || 120);
    const meta = formatDriverBadgeMeta(drv);
    hintEl.textContent = `📐 ${modelVal || "Custom Printer"}: ${bx}×${by}×${bz} mm • ${meta.proto} • ~${watts} W`;
    return;
  }
  const key = normalizeModelName(modelVal);
  const sp = PRINTER_MODEL_SPECS[key] || PRINTER_MODEL_SPECS["A1 Mini"];
  const [bx, by, bz] = sp.dims;
  const amsLbl = typeof window.translateAmsType === "function" ? window.translateAmsType(sp.default_ams) : sp.default_ams;
  const chamberInfo = sp.max_chamber_c > 0 ? ` / ${_t("live.chamber")}: ${window.fmtTemp(sp.max_chamber_c, 0)}` : sp.enclosed ? ` • Enclosed` : "";
  const dualInfo = sp.dual_nozzle ? " • Dual Nozzle (2× Hotend)" : "";
  hintEl.textContent = `📐 ${key}: ${bx}×${by}×${bz} mm (${sp.tag}${dualInfo}) • Max: ${window.fmtTemp(sp.max_nozzle_c, 0)} / ${window.fmtTemp(sp.max_bed_c, 0)}${chamberInfo} • AMS: ${amsLbl}`;
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function jsArg(val) {
  return JSON.stringify(val ?? "")
    .replace(/&/g, "\\u0026")
    .replace(/'/g, "\\u0027")
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

function safeUrl(raw) {
  const s = String(raw ?? "").trim();
  if (!s) return "";
  if (/^https?:\/\//i.test(s) || (s.startsWith("/") && !s.startsWith("//"))) {
    return esc(s);
  }
  return "";
}

const FX_RATES_FROM_PLN = {
  PLN: 1.0,
  EUR: 0.2326,
  USD: 0.25,
  GBP: 0.196,
  CZK: 5.85,
};

function getFxRate(cur) {
  const code = String(cur || state.dashboard?.settings?.currency || "PLN").toUpperCase();
  const srvRates = state.dashboard?.fx_rates;
  if (srvRates && Number.isFinite(Number(srvRates[code])) && Number(srvRates[code]) > 0) {
    return Number(srvRates[code]);
  }
  return FX_RATES_FROM_PLN[code] ?? 1.0;
}

function fmtPln(val) {
  const raw = Number(val || 0);
  const cur = String(state.dashboard?.settings?.currency || "PLN").toUpperCase();
  const num = Number.isFinite(raw) ? raw * getFxRate(cur) : 0;
  if (cur === "USD") return `$${num.toFixed(2)}`;
  if (cur === "GBP") return `£${num.toFixed(2)}`;
  if (cur === "EUR") return isPlLang() ? `${num.toFixed(2).replace(".", ",")} €` : `€${num.toFixed(2)}`;
  if (cur === "CZK") return isPlLang() ? `${num.toFixed(2).replace(".", ",")} Kč` : `${num.toFixed(2)} CZK`;
  return isPlLang() ? `${num.toFixed(2).replace(".", ",")} zł` : `${num.toFixed(2)} PLN`;
}

function fmtDuration(sec) {
  const s = Math.max(0, Math.round(Number(sec || 0)));
  if (!s) return "—";
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const hLbl = _t("unit.hours_short", "godz.");
  const mLbl = _t("unit.min_short", "min");
  return h > 0 ? `${h} ${hLbl} ${m} ${mLbl}` : `${Math.max(1, m)} ${mLbl}`;
}

function fmtEtaMinutes(mins) {
  const m = Number(mins || 0);
  if (m <= 0) return "—";
  const hLbl = _t("unit.hours_short", "godz.");
  const mLbl = _t("unit.min_short", "min");
  return m >= 60 ? `${Math.floor(m / 60)} ${hLbl} ${m % 60} ${mLbl}` : `${m} ${mLbl}`;
}

/** Wall-clock end time of the running print (device-local), e.g. "21:45" or "Sat 01:10" when it ends on another day. */
function fmtFinishClock(epochSec, remainingMin) {
  let ms = Number(epochSec || 0) * 1000;
  if (!(ms > 0)) {
    const m = Number(remainingMin || 0);
    if (!(m > 0)) return "";
    ms = Date.now() + m * 60000;
  }
  const d = new Date(ms);
  if (Number.isNaN(d.getTime())) return "";
  const loc = typeof window.getDateLocaleTag === "function" ? window.getDateLocaleTag() : "pl-PL";
  const hhmm = d.toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit" });
  const sameDay = d.toDateString() === new Date().toDateString();
  return sameDay ? hhmm : `${d.toLocaleDateString(loc, { weekday: "short" })} ${hhmm}`;
}

function fmtDate(iso) {
  if (!iso) return "—";
  const ms = parseUtcIsoMs(iso);
  if (!Number.isFinite(ms)) return String(iso).slice(0, 16);
  const d = new Date(ms);
  const loc = typeof window.getDateLocaleTag === "function" ? window.getDateLocaleTag() : "pl-PL";
  return d.toLocaleString(loc, { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

function nowLocalDatetimeInput() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function playNotificationChime(severity = "info") {
  if (isQuietHoursNow() && severity !== "error") return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    const notes = severity === "error" ? [380, 290, 220] : severity === "warning" ? [440, 523] : [523.25, 659.25, 783.99];
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.001, now + idx * 0.11);
      gain.gain.exponentialRampToValueAtTime(0.09, now + idx * 0.11 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.11 + 0.24);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.11);
      osc.stop(now + idx * 0.11 + 0.26);
    });
    setTimeout(() => {
      try { ctx.close(); } catch (err) { console.debug("Notification AudioContext close:", err); }
    }, 700);
  } catch (err) {
    console.debug("Notification chime unavailable:", err);
  }
}

function toast(msg, severity = "info") {
  const box = $("#toast-container");
  if (!box) return null;
  const el = document.createElement("div");
  const cls = severity === true || severity === "error" ? " error" : severity === "warning" ? " warning" : "";
  el.className = `toast${cls}`;
  el.textContent = String(msg ?? "");
  box.appendChild(el);
  setTimeout(() => el.remove(), 5800);
  return el;
}

function handleLiveNotification(notif) {
  const box = $("#toast-container");
  if (box && notif) {
    const el = document.createElement("div");
    const cls = notif.severity === true || notif.severity === "error" ? " error" : notif.severity === "warning" ? " warning" : "";
    el.className = `toast${cls}`;
    const titleEl = document.createElement("strong");
    titleEl.textContent = String(notif.title ?? "");
    const bodyEl = document.createElement("div");
    bodyEl.style.marginTop = "3px";
    bodyEl.style.opacity = "0.92";
    bodyEl.textContent = String(notif.body ?? "");
    el.appendChild(titleEl);
    el.appendChild(bodyEl);
    box.appendChild(el);
    setTimeout(() => el.remove(), 5800);
  }
  if (notif.play_sound) playNotificationChime(notif.severity);
  if (notif.browser_push && "Notification" in window && Notification.permission === "granted") {
    try { new Notification(notif.title, { body: notif.body }); } catch (err) { console.debug("Browser Notification error:", err); }
  }
  loadDashboard();
}

async function api(path, opts = {}) {
  const headers = opts.body instanceof FormData ? { ...(opts.headers || {}) } : { "Content-Type": "application/json", ...(opts.headers || {}) };
  let res;
  try {
    res = await fetch(path, { ...opts, headers });
  } catch (err) {
    const netErr = new Error(err?.message || (isPlLang() ? "Błąd połączenia z serwerem SpoolPilot" : "Network error connecting to SpoolPilot"));
    netErr.isApiError = true;
    netErr.isNetworkError = true;
    throw netErr;
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      if (Array.isArray(err.detail)) {
        detail =
          err.detail
            .map((e) =>
              e && typeof e === "object"
                ? (Array.isArray(e.loc) && e.loc.length > 1 ? `${e.loc.slice(1).join(".")}: ` : "") + (e.msg || "")
                : String(e)
            )
            .filter(Boolean)
            .join("; ") || detail;
      } else if (err.detail && typeof err.detail === "object") {
        detail = err.detail.message || err.detail.error || JSON.stringify(err.detail);
      } else {
        detail = err.detail || err.message || err.error || detail;
      }
    } catch (parseErr) {
      console.debug("Non-JSON API error response:", parseErr);
    }
    const apiErr = new Error(String(detail));
    apiErr.isApiError = true;
    apiErr.status = res.status;
    throw apiErr;
  }
  return res.json();
}

// Surface otherwise-silent API failures (e.g. button handlers without try/catch) as a de-duplicated error toast.
let __lastApiErrToast = { msg: "", at: 0 };
window.addEventListener("unhandledrejection", (ev) => {
  const err = ev?.reason;
  if (!err || !err.isApiError) return;
  ev.preventDefault();
  const msg = String(err.message || "").trim();
  if (!msg) return;
  const now = Date.now();
  if (msg === __lastApiErrToast.msg && now - __lastApiErrToast.at < 8000) return;
  __lastApiErrToast = { msg, at: now };
  toast(`⚠️ ${msg}`, "error");
});

window.revealPathOnDisk = async (targetPath) => {
  if (!targetPath) return;
  const openMsg = isPlLang()
    ? `📂 Otwarto w Eksploratorze Windows: ${targetPath}`
    : `📂 Opened in File Explorer: ${targetPath}`;
  try {
    if (window.pywebview?.api?.reveal_in_explorer) {
      const r = await window.pywebview.api.reveal_in_explorer(targetPath);
      if (r && r.ok) {
        toast(openMsg);
        return;
      }
    }
    await api("/api/system/reveal-path", {
      method: "POST",
      body: JSON.stringify({ path: targetPath }),
    });
    toast(openMsg);
  } catch (err) {
    toast(`${isPlLang() ? "Ścieżka" : "Path"}: ${targetPath} (${err.message})`, "warning");
  }
};

function renderSavedPathsBanner(bannerEl, headingHtml, paths, extraHtml = "") {
  if (!bannerEl) return;
  const cleanPaths = Array.from(new Set((paths || []).filter(Boolean).map(String)));
  bannerEl.classList.remove("hidden");
  const rowsHtml = cleanPaths
    .map((p) => {
      const safeJs = jsArg(p);
      return `
        <div class="saved-path-row">
          <span class="saved-path-code">📄 ${esc(p)}</span>
          <button type="button" class="btn btn-primary btn-sm" onclick='revealPathOnDisk(${safeJs})'>
            ${esc(_t("backup.reveal_file_btn", "📂 Pokaż zapisany plik w Eksploratorze Windows"))}
          </button>
        </div>`;
    })
    .join("");
  bannerEl.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
      <div>${headingHtml}</div>
      <div class="btn-row wrap">
        ${extraHtml}
        <button type="button" class="btn btn-ghost btn-sm" onclick="this.closest('.csv-saved-banner').classList.add('hidden')">✕</button>
      </div>
    </div>
    ${rowsHtml}
  `;
}

window.switchTab = function switchTab(tabName) {
  state.activeTab = tabName;
  $$(".nav-tab[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName && !(tabName === "studio" && (state._studioSub === "queue" || state._studioSub === "gcode"))));
  $("#nav-btn-queue")?.classList.toggle("active", tabName === "studio" && state._studioSub === "queue");
  $("#nav-btn-gcode")?.classList.toggle("active", tabName === "studio" && state._studioSub === "gcode");
  $$(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
  if (typeof window.syncPcSidebarSubGroups === "function") window.syncPcSidebarSubGroups();
  if (tabName === "dashboard" && typeof window.refreshPcAmsSpoofStatus === "function") window.refreshPcAmsSpoofStatus();
  try {
    window.scrollTo(0, 0);
    document.querySelector(".main-content")?.scrollTo(0, 0);
  } catch (err) {
    console.debug("Scroll reset skipped:", err);
  }
  if (tabName === "spools" && state._spoolsSub === "drying" && typeof loadPcGlobalDryingHistory === "function") loadPcGlobalDryingHistory();
  if (tabName === "prints") loadPrints();
  if (tabName === "studio") loadBambuStudioTab();
  if (tabName === "models") {
    state._userOpenedDiscover = true;
    loadModelBookmarks(false);
    populateRecSpoolSelect();
    if (!state.recData && !state.recLoading) {
      loadPersonalizedRecommendations(1, false);
    } else {
      renderRecommendationsView();
    }
    loadDiscoverHub(state.activeDiscoverCat, !state.hasRunCustomSearch);
  }
  if (tabName === "rpg") {
    loadDiscoverHub(state.activeDiscoverCat, false);
    if (state.dashboard) renderDashboardHeroRecs(state.dashboard);
    if (!state.dashHeroLoadedOnce && !state.dashHeroLoading && !state.recLoading) {
      const cachedPicks = state.recData?.hero_picks?.length
        ? state.recData.hero_picks
        : (state.recData?.all_items || []).slice(0, 12);
      if (cachedPicks.length) {
        state.dashHeroPicks = cachedPicks.slice(0, 12);
        state.dashHeroLoadedOnce = true;
        if (state.dashboard) renderDashboardHeroRecs(state.dashboard);
      } else {
        fetchDashboardLiveHeroPicks(false);
      }
    }
  }
  if (tabName === "maintenance") loadMaintenanceAndAnalytics();
  if (tabName === "settings") {
    loadBackupsOverview();
    window.setPcSettingsCat(state._settingsCat || "printers");
  }
};

function openModal(id) { document.getElementById(id)?.classList.remove("hidden"); }
function closeModal(id) {
  document.getElementById(id)?.classList.add("hidden");
  if (id === "modal-3d-viewer" && typeof viewer3dState !== "undefined") {
    if (viewer3dState.raf) {
      cancelAnimationFrame(viewer3dState.raf);
      viewer3dState.raf = null;
    }
    viewer3dState.dragging = false;
  }
}

/* Live Printer Telemetry (Multi-Vendor: Bambu Lab Verified • Klipper/Moonraker • PrusaLink • OctoPrint) */
// Browser tab title shows the live job ("▶ 42% · 1h 12m │ SpoolPilot…"), so progress is visible from any other tab.
const TAB_TITLE_SEP = " │ ";
function isPrinterOnline(pr) {
  if (!pr) return false;
  if (pr.printer_online !== undefined && pr.printer_online !== null) return Boolean(pr.printer_online);
  return Boolean(pr.connected || pr.lan_connected || pr.cloud_mqtt_connected);
}

function fmtPrinterLastSeen(pr, pl) {
  const raw = pr?.last_seen || pr?.last_message_at || "";
  if (!raw) return "";
  try {
    const iso = String(raw).includes("T") ? String(raw) : String(raw).replace(" ", "T") + "Z";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const now = new Date();
    const sameDay = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
    const hhmm = d.toLocaleTimeString(pl ? "pl-PL" : undefined, { hour: "2-digit", minute: "2-digit" });
    if (sameDay) return hhmm;
    const ddmm = d.toLocaleDateString(pl ? "pl-PL" : undefined, { day: "2-digit", month: "2-digit" });
    return `${ddmm} ${hhmm}`;
  } catch (_) {
    return "";
  }
}

function updateTabTitleFromPrinter(pr, gstate, plateCleared) {
  try {
    const cur = document.title || "";
    const idx = cur.indexOf(TAB_TITLE_SEP);
    const base = idx >= 0 ? cur.slice(idx + TAB_TITLE_SEP.length) : cur;
    const pl = isPlLang();
    const online = isPrinterOnline(pr);
    const pct = Math.max(0, Math.min(100, Math.round(Number(pr?.progress_pct || 0))));
    let prefix = "";
    if (!online || gstate === "OFFLINE") {
      prefix = "🔴 Offline";
    } else if (gstate === "RUNNING" || gstate === "PREPARE") {
      const eta = Number(pr?.remaining_minutes) > 0 ? ` · ${fmtEtaMinutes(pr.remaining_minutes)}` : "";
      prefix = `▶ ${pct}%${eta}`;
    } else if (gstate === "PAUSE") {
      prefix = `⏸ ${pct}% ${pl ? "pauza" : "paused"}`;
    } else if (gstate === "FINISH" && !plateCleared) {
      prefix = `✅ ${pl ? "Gotowe" : "Done"}`;
    } else if (gstate === "FAILED") {
      prefix = `⚠️ ${pl ? "Błąd druku" : "Print failed"}`;
    }
    const next = prefix ? `${prefix}${TAB_TITLE_SEP}${base}` : base;
    if (next !== cur) document.title = next;
  } catch (err) {
    console.debug("Tab title update failed:", err);
  }
}

function syncBambuCloudCardVisibility() {
  const card = $("#card-bambu-cloud");
  if (!card) return;
  const isBambu = state._isBambuPrinter !== false;
  const cat = String(state._settingsCat || "printers");
  card.classList.toggle("hidden", !isBambu || (cat !== "all" && cat !== "printers"));
}

function renderPrinterLive(pr) {
  if (!pr) return;
  const pl = isPlLang();
  const spec = resolvePrinterSpec(pr);
  const drvMeta = formatDriverBadgeMeta(spec.driver_type, pr.support_badge || spec.support_badge);
  const isBambu = spec.driver_type === "bambu";
  state._isBambuPrinter = isBambu;
  const pill = $("#pill-printer");
  const connected = isPrinterOnline(pr);
  const lastSeenTxt = fmtPrinterLastSeen(pr, pl);
  if (pill) {
    pill.className = `status-pill ${connected ? "online" : "offline"}`;
  }
  const modeLabel = connected
    ? (isBambu ? (pr.lan_connected ? "Online • LAN" : "Online • Cloud") : `Online • ${drvMeta.proto}`)
    : _t("topbar.disconnected", "Offline");
  if ($("#pill-printer-text")) {
    $("#pill-printer-text").textContent = `${spec.model || pr.model || "Printer"} • ${modeLabel}`;
  }

  const stripEl = $("#live-status-strip");
  if (stripEl) {
    stripEl.classList.toggle("is-online", connected);
    stripEl.classList.toggle("is-offline", !connected);
  }
  const onlinePill = $("#live-online-pill");
  if (onlinePill) {
    onlinePill.className = `printer-online-pill ${connected ? "is-online" : "is-offline"}`;
    if (connected) {
      const via = isBambu ? (pr.lan_connected ? "LAN" : "Cloud") : drvMeta.proto;
      onlinePill.textContent = `🟢 Online • ${via}`;
    } else {
      onlinePill.textContent = lastSeenTxt
        ? `🔴 Offline • ${pl ? "ostatnio" : "last seen"} ${lastSeenTxt}`
        : "🔴 Offline";
    }
  }

  // Dynamic Brand Adaptation: hide Bambu-only Cloud/SD widgets when non-Bambu printer is active
  $("#btn-quick-sync")?.classList.toggle("hidden", !isBambu);
  syncBambuCloudCardVisibility();
  $("#btn-sync-cloud-printers")?.classList.toggle("hidden", !isBambu);
  $("#studio-sdcard-card")?.classList.toggle("hidden", !isBambu);
  $("#btn-studio-sub-sdcard")?.classList.toggle("hidden", !isBambu);
  if (!isBambu && state._studioSub === "sdcard" && typeof window.setPcStudioSub === "function") {
    window.setPcStudioSub("library");
  }

  const defaultPrinterTitle = isBambu ? `Bambu Lab ${spec.model}` : `${spec.brand ? spec.brand + " " : ""}${spec.model}`.trim();
  $("#live-printer-name").textContent = pr.name || state.dashboard?.printer_config?.name || defaultPrinterTitle;
  if ($("#live-printer-model-badge")) {
    $("#live-printer-model-badge").textContent = spec.badgeText;
  }
  const drvBadge = $("#live-driver-badge");
  if (drvBadge) {
    drvBadge.className = `driver-badge-pill ${drvMeta.cls}`;
    drvBadge.textContent = drvMeta.text;
  }
  const portSuffix = !isBambu && (pr.port || state.dashboard?.printer_config?.port) ? `:${pr.port || state.dashboard?.printer_config?.port}` : "";
  $("#live-printer-ip").textContent = pr.ip_address ? `${pr.ip_address}${portSuffix}` : _t("live.no_ip", "No IP");
  $("#live-printer-fw").textContent = pr.firmware_version ? `FW ${pr.firmware_version}` : drvMeta.proto;
  if (typeof renderMqttAuthLockBanner === "function") renderMqttAuthLockBanner(pr);
  if (connected && pr.wifi_signal) {
    $("#live-wifi-wrap").classList.remove("hidden");
    $("#live-printer-wifi").textContent = pr.wifi_signal;
  } else {
    $("#live-wifi-wrap")?.classList.add("hidden");
  }

  // Live Filament mm & grams metric for REST / Klipper / Prusa / OctoPrint & Bambu
  const filMmWrap = $("#live-filament-mm-metric");
  const filMmEl = $("#live-filament-mm");
  const usedMm = Number(pr.filament_used_mm || 0);
  const usedG = Number(pr.filament_used_g || 0);
  if (filMmWrap && filMmEl) {
    if (connected && (usedMm > 0 || usedG > 0)) {
      filMmWrap.classList.remove("hidden");
      filMmEl.textContent = usedMm > 0
        ? `${(usedMm / 1000).toFixed(2)} m (${usedG.toFixed(1)} g)`
        : `${usedG.toFixed(1)} g`;
    } else {
      filMmWrap.classList.add("hidden");
    }
  }

  const badge = $("#live-state-badge");
  const gstate = !connected ? "OFFLINE" : (pr.gcode_state || "OFFLINE").toUpperCase();
  const bedTemp = Number(pr.bed_temp || 0);
  const cdTarget = Number(pr.bed_cooldown_target || state.dashboard?.settings?.bed_cooled_temp_c || 35);
  const jobKey = String(pr.subtask_name || pr.gcode_file || "job");

  if (gstate === "RUNNING" || gstate === "PREPARE" || gstate === "PAUSE") {
    state.locallyClearedJobKey = null;
    state.autoClearTriggeredFor = null;
  }

  const plateCleared = Boolean(
    pr.plate_cleared || (gstate === "FINISH" && state.locallyClearedJobKey && state.locallyClearedJobKey === jobKey)
  );
  const isPrintingOrPaused = connected && (gstate === "RUNNING" || gstate === "PREPARE" || gstate === "PAUSE" || gstate === "SLICING");

  // Hide / lock Pause, Resume, Stop when IDLE / FINISH / OFFLINE / FAILED
  const actionPills = $("#live-action-pills");
  if (actionPills) {
    actionPills.classList.toggle("hidden", !isPrintingOrPaused);
  }
  if ($("#btn-act-pause")) $("#btn-act-pause").classList.toggle("hidden", !(gstate === "RUNNING" || gstate === "PREPARE"));
  if ($("#btn-act-resume")) $("#btn-act-resume").classList.toggle("hidden", gstate !== "PAUSE");
  if ($("#btn-act-stop")) $("#btn-act-stop").classList.toggle("hidden", !isPrintingOrPaused);

  const finBanner = $("#live-finished-banner");
  const progBar = $("#live-progress-bar");

  if (gstate === "FINISH" && !plateCleared) {
    const isCooled = Boolean(pr.finish_ready_to_clear || bedTemp <= cdTarget);
    const lastJob = pr.subtask_name || pr.last_finished_title || pr.gcode_file || (isPlLang() ? "Wydruk 3D" : "3D Print");

    if (!isCooled) {
      // PEI Bed is still cooling down after print
      const estMin = Number(
        pr.cooldown_est_minutes || pr.bed_cooldown_minutes_est || Math.max(1, Math.round((bedTemp - cdTarget) / 2.2))
      );
      badge.textContent = _t("live.finish_cooling_badge", "❄️ Studzenie PEI");
      badge.className = "state-badge cooling";
      $("#live-job-title").textContent = lastJob;
      const rawCoolTxt = _t(
        "live.finish_cooling",
        { cur: bedTemp.toFixed(1), target: Math.round(cdTarget), min: estMin },
        `❄️ Wydruk ukończony — studzenie stołu PEI (${window.fmtTemp(bedTemp, 1)} → ${window.fmtTemp(Math.round(cdTarget), 0)} • ~${estMin} min)`
      );
      const dispCoolTxt = (typeof window.getTempUnit === "function" && window.getTempUnit() === "F")
        ? rawCoolTxt.replace(bedTemp.toFixed(1) + "\u00b0C", window.fmtTemp(bedTemp, 1)).replace(Math.round(cdTarget) + "\u00b0C", window.fmtTemp(Math.round(cdTarget), 0))
        : rawCoolTxt;
      $("#live-job-stage").textContent = dispCoolTxt;
      $("#live-progress-pct").textContent = "100%";
      progBar.style.width = "100%";
      progBar.classList.add("cooling");
      $("#live-layers").textContent = `${pr.total_layers || pr.current_layer || 0} / ${pr.total_layers || 0}`;
      $("#live-eta").textContent = `~${estMin} ${_t("unit.min_short", "min")} (PEI)`;
      $("#live-fan").textContent = `${pr.cooling_fan_pct || 0}%`;
      $("#live-progress-body")?.classList.remove("is-idle-collapsed");
      $("#live-progress-pct")?.classList.remove("is-idle-collapsed");

      if (finBanner) {
        const peiCnt = Number(state.dashboard?.settings?.prints_since_pei_wash || 0);
        const peiInt = Number(state.dashboard?.settings?.pei_wash_interval_prints ?? 15);
        const peiDue = peiInt > 0 && peiCnt >= peiInt;
        const peiBadge = peiCnt > 0 ? `<span class="slot-tag${peiDue ? " warn" : ""}" style="${peiDue ? "background:rgba(245,158,11,.22);color:#fbbf24;border:1px solid rgba(245,158,11,.45)" : ""}">🧼 PEI: ${peiCnt}${peiInt > 0 ? "/" + peiInt : ""}${peiDue ? (isPlLang() ? " — UMYJ!" : " — WASH!") : ""}</span>` : "";
        finBanner.className = "finished-plate-banner cooling-mode";
        finBanner.innerHTML = `
          <div>❄️ <strong>${esc(lastJob)}</strong> — ${esc(dispCoolTxt)} ${peiBadge}</div>
          <div class="btn-row wrap">
            <button type="button" class="btn btn-secondary btn-sm" onclick="clearPrinterPlate(false, false)">${esc(_t("live.clear_plate_early", "🧹 Cleared Plate"))}</button>
            <button type="button" class="btn btn-ghost btn-sm" onclick="clearPrinterPlate(false, true)">🧼 ${isPlLang() ? "Umyto PEI" : "Washed PEI"}</button>
          </div>
        `;
      }
    } else {
      // Bed cooled! Clean ready view (NO stuck 100% progress bar!)
      if (state.dashboard?.settings?.auto_clear_finished_after_cooldown && state.autoClearTriggeredFor !== jobKey) {
        state.autoClearTriggeredFor = jobKey;
        setTimeout(() => window.clearPrinterPlate(true), 400);
      }
      badge.textContent = _t("live.finish_ready_badge", "✅ Wydruk gotowy");
      badge.className = "state-badge running";
      $("#live-job-title").textContent = _t("live.print_ready_clean", "✅ Wydruk gotowy / Gotowa na kolejny wydruk");
      const rawPlateReady = _t(
        "live.plate_cooled_ready",
        { cur: bedTemp.toFixed(1) },
        `Płyta PEI ostygła (${window.fmtTemp(bedTemp, 1)}) — możesz bezpiecznie zdjąć wydruk ze stołu`
      );
      $("#live-job-stage").textContent = (typeof window.getTempUnit === "function" && window.getTempUnit() === "F")
        ? rawPlateReady.replace(bedTemp.toFixed(1) + "\u00b0C", window.fmtTemp(bedTemp, 1))
        : rawPlateReady;
      $("#live-progress-pct").textContent = "✓";
      progBar.style.width = "0%";
      progBar.classList.remove("cooling");
      $("#live-layers").textContent = "—";
      $("#live-eta").textContent = "—";
      $("#live-fan").textContent = `${pr.cooling_fan_pct || 0}%`;

      if (finBanner) {
        const peiCnt = Number(state.dashboard?.settings?.prints_since_pei_wash || 0);
        const peiInt = Number(state.dashboard?.settings?.pei_wash_interval_prints ?? 15);
        const peiDue = peiInt > 0 && peiCnt >= peiInt;
        const peiBadge = peiCnt > 0 ? `<span class="slot-tag${peiDue ? " warn" : ""}" style="${peiDue ? "background:rgba(245,158,11,.22);color:#fbbf24;border:1px solid rgba(245,158,11,.45)" : ""}">🧼 PEI: ${peiCnt}${peiInt > 0 ? "/" + peiInt : ""}${peiDue ? (isPlLang() ? " — UMYJ!" : " — WASH!") : ""}</span>` : "";
        finBanner.className = "finished-plate-banner";
        finBanner.innerHTML = `
          <div>✅ <span>${esc(_t("live.last_finished", "Last finished:"))}</span> <strong>${esc(lastJob)}</strong> ${peiBadge}</div>
          <div class="btn-row wrap">
            <button type="button" class="btn btn-primary btn-sm" onclick="clearPrinterPlate(false, false)">
              ${esc(_t("live.clear_plate_btn", "🧹 Cleared Plate"))}
            </button>
            <button type="button" class="btn btn-secondary btn-sm" onclick="clearPrinterPlate(false, true)">🧼 ${isPlLang() ? "Umyto PEI" : "Washed PEI"}</button>
          </div>
        `;
      }
    }
  } else {
    progBar?.classList.remove("cooling");
    finBanner?.classList.add("hidden");

    const effectiveState = !connected ? "OFFLINE" : (plateCleared && gstate === "FINISH" ? "IDLE" : gstate);
    badge.textContent =
      typeof window.translatePrinterState === "function"
        ? window.translatePrinterState(effectiveState, effectiveState === "OFFLINE" ? null : (effectiveState === "IDLE" ? "Gotowa" : pr.state_pl))
        : pr.state_pl || effectiveState;
    badge.className = `state-badge ${
      effectiveState === "RUNNING" || effectiveState === "PREPARE"
        ? "running"
        : effectiveState === "OFFLINE"
        ? "offline"
        : effectiveState === "FAILED"
        ? "failed"
        : "idle"
    }`;

    if (effectiveState === "OFFLINE") {
      $("#live-job-title").textContent = pl ? "🔴 Drukarka offline (wyłączona lub brak połączenia)" : "🔴 Printer offline (powered off or unreachable)";
      const offlineDetail = pr.broker_connected
        ? (pl
            ? `Cloud MQTT nasłuchuje${lastSeenTxt ? ` • Ostatnio online: ${lastSeenTxt}` : ""} — status zmieni się automatycznie po włączeniu`
            : `Cloud MQTT listening${lastSeenTxt ? ` • Last seen: ${lastSeenTxt}` : ""} — updates automatically when powered on`)
        : (lastSeenTxt
            ? (pl ? `Ostatnio online: ${lastSeenTxt} • SpoolPilot połączy się automatycznie` : `Last seen: ${lastSeenTxt} • SpoolPilot will reconnect automatically`)
            : (pl ? "Włącz drukarkę lub sprawdź Wi-Fi / LAN w Ustawieniach" : "Power on printer or check Wi-Fi / LAN in Settings"));
      $("#live-job-stage").textContent = offlineDetail;
      $("#live-job-stage").title = "";
      $("#live-progress-pct").textContent = "OFF";
      progBar.style.width = "0%";
      $("#live-layers").textContent = "—";
      $("#live-eta").textContent = "—";
      $("#live-fan").textContent = "—";
      $("#live-progress-body")?.classList.add("is-idle-collapsed");
      $("#live-progress-pct")?.classList.add("is-idle-collapsed");
    } else if (effectiveState === "IDLE") {
      $("#live-job-title").textContent = _t("live.ready_next", "Gotowa na kolejny wydruk");
      $("#live-job-stage").textContent = _t("live.waiting_job", "Oczekiwanie na zlecenie");
      $("#live-job-stage").title = "";
      $("#live-progress-pct").textContent = "0%";
      progBar.style.width = "0%";
      $("#live-layers").textContent = "0 / 0";
      $("#live-eta").textContent = "—";
      $("#live-fan").textContent = `${pr.cooling_fan_pct || 0}%`;
      $("#live-progress-body")?.classList.add("is-idle-collapsed");
      $("#live-progress-pct")?.classList.add("is-idle-collapsed");
    } else {
      $("#live-progress-body")?.classList.remove("is-idle-collapsed");
      $("#live-progress-pct")?.classList.remove("is-idle-collapsed");
      $("#live-job-title").textContent =
        pr.subtask_name || (effectiveState === "RUNNING" ? pr.gcode_file : "") || _t("live.ready_next", "Gotowa na kolejny wydruk");
      const baseStageTxt =
        typeof window.translatePrinterStage === "function"
          ? window.translatePrinterStage(pr.stage_code, pr.stage_pl, effectiveState)
          : pr.stage_pl || "—";
      const filInfo = pr.active_print_filament || state.dashboard?.active_print_filament || null;
      const skipCnt = Number(pr.skipped_objects_count || filInfo?.skipped_objects_count || 0);
      const skipSaved = Number(filInfo?.skipped_saved_g || 0);
      if (skipCnt > 0) {
        const skipLbl = isPlLang()
          ? `⏭️ Pominięto ${skipCnt} ${skipCnt === 1 ? "obiekt" : (skipCnt < 5 ? "obiekty" : "obiektów")}${skipSaved > 0 ? ` (−${skipSaved.toFixed(1)} g)` : ""}`
          : `⏭️ Skipped ${skipCnt} ${skipCnt === 1 ? "object" : "objects"}${skipSaved > 0 ? ` (−${skipSaved.toFixed(1)} g)` : ""}`;
        $("#live-job-stage").textContent = `${baseStageTxt} • ${skipLbl}`;
        const skipNames = (pr.skipped_object_names?.length ? pr.skipped_object_names : filInfo?.skipped_object_names) || [];
        if (skipNames.length) $("#live-job-stage").title = skipNames.join(", ");
      } else {
        $("#live-job-stage").textContent = baseStageTxt;
        $("#live-job-stage").title = "";
      }

      const pct = Number(pr.progress_pct || 0);
      $("#live-progress-pct").textContent = `${pct}%`;
      progBar.style.width = `${Math.max(0, Math.min(100, pct))}%`;
      $("#live-layers").textContent = `${pr.current_layer || 0} / ${pr.total_layers || 0}`;
      const effFinEpoch = pr.active_print_filament?.finish_epoch ?? state.dashboard?.active_print_filament?.finish_epoch ?? null;
      const finClock = fmtFinishClock(effFinEpoch, pr.remaining_minutes);
      $("#live-eta").textContent = fmtEtaMinutes(pr.remaining_minutes) + (finClock ? ` • ${isPlLang() ? "koniec" : "ends"} ${finClock}` : "");
      $("#live-fan").textContent = `${pr.cooling_fan_pct || 0}%`;
    }
  }

  updateTabTitleFromPrinter(pr, gstate, plateCleared);

  // Aux & Chamber Fans (P1P / P1S / X1 / X1C / X1E / H2D, hidden for A1 Mini & A1)
  const auxFansWrap = $("#live-aux-chamber-fans");
  if (auxFansWrap) {
    const rawAux = pr.aux_fan_pct ?? pr.aux_fan ?? null;
    const rawChamFan = pr.chamber_fan_pct ?? pr.chamber_fan ?? null;
    const showAuxFans = Boolean(
      spec.enclosed ||
      spec.has_aux_fan ||
      (rawAux !== null && rawAux !== undefined && Number(rawAux) > 0) ||
      (rawChamFan !== null && rawChamFan !== undefined && Number(rawChamFan) > 0)
    );
    auxFansWrap.classList.toggle("hidden", !showAuxFans);
    if (showAuxFans) {
      if ($("#live-aux-fan")) $("#live-aux-fan").textContent = connected ? `${Math.round(Number(rawAux || 0))}%` : "—";
      if ($("#live-chamber-fan")) $("#live-chamber-fan").textContent = connected ? `${Math.round(Number(rawChamFan || 0))}%` : "—";
    }
  }

  // Nozzle 1 & Dual Nozzle (#box-nozzle-2 for H2D / H2D Laser) — respects temp_unit (°C / °F)
  const _tNum = (c, d = 1) => (typeof window.convTempNum === "function" ? window.convTempNum(c, d) : Number(c || 0).toFixed(d));
  $("#live-nozzle-temp").textContent = connected ? _tNum(pr.nozzle_temp || 0, 1) : "—";
  $("#live-nozzle-target").textContent = connected ? _tNum(pr.nozzle_target || 0, 0) : "—";

  const boxNoz2 = $("#box-nozzle-2");
  const rawNoz2 = pr.nozzle_2_temp ?? pr.nozzle2_temp ?? pr.right_nozzle_temp ?? null;
  const rawNoz2Target = pr.nozzle_2_target ?? pr.nozzle2_target ?? pr.right_nozzle_target ?? 0;
  const showDualNozzle = Boolean(spec.dual_nozzle || (rawNoz2 !== null && rawNoz2 !== undefined && Number(rawNoz2) > 0));
  if (boxNoz2) {
    boxNoz2.classList.toggle("hidden", !showDualNozzle);
    if ($("#lbl-nozzle-1")) {
      $("#lbl-nozzle-1").textContent = showDualNozzle ? _t("live.nozzle_left", "Dysza L (Hotend 1)") : _t("live.nozzle", "Dysza (Hotend)");
    }
    if (showDualNozzle) {
      if ($("#lbl-nozzle-2")) $("#lbl-nozzle-2").textContent = _t("live.nozzle_right", "Dysza P (Hotend 2)");
      if ($("#live-nozzle2-temp")) $("#live-nozzle2-temp").textContent = connected ? _tNum(rawNoz2 || 0, 1) : "—";
      if ($("#live-nozzle2-target")) $("#live-nozzle2-target").textContent = connected ? _tNum(rawNoz2Target || 0, 0) : "—";
    }
  }

  // Heatbed
  $("#live-bed-temp").textContent = connected ? _tNum(pr.bed_temp || 0, 1) : "—";
  $("#live-bed-target").textContent = connected ? _tNum(pr.bed_target || 0, 0) : "—";

  // Chamber Temperature (#box-chamber-temp for enclosed printers P1S / X1 / X1C / X1E / H2D)
  const boxChamber = $("#box-chamber-temp");
  if (boxChamber) {
    const rawChamber = pr.chamber_temp ?? pr.chamber_temper ?? null;
    const rawChamberTarget = pr.chamber_target ?? pr.chamber_target_temp ?? null;
    const showChamber = Boolean(spec.enclosed || spec.heated_chamber);
    boxChamber.classList.toggle("hidden", !showChamber);
    if (showChamber) {
      if ($("#live-chamber-temp")) $("#live-chamber-temp").textContent = connected ? _tNum(rawChamber || 0, 1) : "—";
      const showChamberTarget = Boolean(spec.heated_chamber || Number(rawChamberTarget || 0) > 0);
      if ($("#live-chamber-target-wrap")) {
        $("#live-chamber-target-wrap").classList.toggle("hidden", !showChamberTarget || !connected);
      }
      if (showChamberTarget && $("#live-chamber-target")) {
        $("#live-chamber-target").textContent = connected ? _tNum(rawChamberTarget || 0, 0) : "—";
      }
    }
  }

  // Active Spool & Gram Deduction Pill in Read-Only Live Status Bar
  const fil = pr.active_print_filament || state.dashboard?.active_print_filament || null;
  const spoolChip = $("#live-active-spool-chip");
  if (spoolChip) {
    const pl = isPlLang();
    spoolChip.title = "";
    if (isPrintingOrPaused && fil?.next_color_change) {
      renderColorTimeline(spoolChip, fil.next_color_change, Number(pr.remaining_minutes || 0), Number(pr.current_layer || 0));
    } else {
      renderColorTimeline(null, null, 0, 0); // drop a stale timeline after the job
    }
    try {
      renderLiveJobInfo(spoolChip, pr);
    } catch (e) {
      console.warn("live job info", e);
    }
    if (!state.dashboard?.has_configured_printer && (!state.dashboard?.printers_list || !state.dashboard.printers_list.length)) {
      spoolChip.innerHTML = pl
        ? `🖨️ Nie podłączono jeszcze drukarki — użyj przewodnika powyżej`
        : `🖨️ No printer connected yet — use the quick-start guide above`;
    } else if (fil) {
      const dotCls = isDarkHexColor(fil.hex) ? " dark-spool-ring" : "";
      const dotHtml = `<span class="bd-dot${dotCls}" style="background:${esc(fil.hex || "#00ae42")}"></span>`;
      if (isPrintingOrPaused && Number(fil.estimated_total_g || 0) > 0) {
        const ap = fil.is_approx_estimate ? "~" : "";
        const g0 = (v) => Math.round(Number(v || 0));
        const estTotal = Number(fil.estimated_total_g || 0);
        const beforeRaw = Number(fil.spool_before_g ?? fil.remaining_now_g ?? 0);
        const before = g0(beforeRaw);
        const pctVal = Math.max(0, Math.min(100, Number(pr.progress_pct || 0)));
        const usedSrc = String(fil.used_source || "");
        const jobMonoKey = `${pr.subtask_name || pr.gcode_file || ""}|${fil.spool_id ?? fil.slot_label ?? ""}`;
        if (!state._liveUsedMono || state._liveUsedMono.key !== jobMonoKey || (pctVal === 0 && Number(pr.current_layer || 0) <= 0)) {
          state._liveUsedMono = { key: jobMonoKey, maxUsed: 0 };
        }
        let usedSoFar = Number(fil.used_so_far_g || 0);
        // Recompute live used/remaining grams on WebSocket "state" ticks where pr.active_print_filament is omitted
        if (!pr.active_print_filament && estTotal > 0) {
          const prUsed = Number(pr.filament_used_g || 0);
          const hasSkipSnaps = Array.isArray(fil.skipped_snapshots) && fil.skipped_snapshots.length > 0;
          const anchorPct = Number(fil.used_anchor_pct);
          if (prUsed > 0.05 || usedSrc === "printer") {
            usedSoFar = prUsed > 0.05 ? Math.min(Math.max(estTotal, state._liveUsedMono.maxUsed), prUsed) : usedSoFar;
          } else if (usedSrc === "gcode" || usedSrc === "segmented" || hasSkipSnaps) {
            const lastSnap = hasSkipSnaps ? fil.skipped_snapshots[fil.skipped_snapshots.length - 1] : null;
            const aPct = Number.isFinite(anchorPct) && anchorPct >= 0
              ? anchorPct
              : (lastSnap ? Math.max(0, Math.min(100, Number(lastSnap.skip_progress || 0))) : 0);
            const aUsed = Math.max(
              usedSoFar,
              lastSnap ? Number(lastSnap.used_at_skip || 0) : 0,
              state._liveUsedMono.maxUsed
            );
            const remAfter = Math.max(0, estTotal - aUsed);
            if (aPct >= 100) {
              usedSoFar = aUsed + (pctVal >= 100 ? remAfter : 0);
            } else if (pctVal <= aPct) {
              usedSoFar = aUsed;
            } else {
              const deltaFrac = Math.max(0, Math.min(1, (pctVal - aPct) / (100 - aPct)));
              usedSoFar = aUsed + remAfter * deltaFrac;
            }
          } else {
            usedSoFar = estTotal * (pctVal / 100);
          }
        }
        usedSoFar = Math.max(usedSoFar, state._liveUsedMono.maxUsed);
        usedSoFar = Math.min(usedSoFar, Math.max(estTotal, state._liveUsedMono.maxUsed));
        state._liveUsedMono.maxUsed = usedSoFar;
        const liveRaw = Math.max(0, beforeRaw - usedSoFar);
        const toUse = Math.max(0, estTotal - usedSoFar);
        const live = g0(liveRaw);
        const after = g0(fil.spool_after_g ?? fil.after_print_g);
        const srcTxt = (Number(pr.filament_used_g || 0) > 0.05 || usedSrc === "printer")
          ? (pl ? "z drukarki" : "from printer")
          : usedSrc === "gcode"
            ? (pl ? "z G-code (warstwy)" : "from G-code (layers)")
            : usedSrc === "segmented"
              ? (pl ? "segmentowo (po pominięciu)" : "segmented (skip-adjusted)")
              : (pl ? "szacunek: plan × postęp" : "estimate: plan × progress");
        const tip = pl
          ? `Gramy są odejmowane od szpuli w bazie dopiero po zakończeniu wydruku. „Teraz” = stan przed wydrukiem − zużycie do tej pory (${srcTxt}).`
          : `Grams are committed to the spool only when the print ends. "Now" = spool before print − used so far (${srcTxt}).`;
        spoolChip.title = tip;
        spoolChip.innerHTML = pl
          ? `${dotHtml} <span><strong>${esc(fil.slot_label)}</strong> • ${esc(fil.spool_label)}: przed <strong>${before} g</strong> → teraz <strong>~${live} g</strong> → po wydruku <strong>${ap}${after} g</strong> • do końca jeszcze <strong>${ap}${toUse.toFixed(0)} g</strong> (łącznie ${ap}${estTotal.toFixed(1)} g)</span>`
          : `${dotHtml} <span><strong>${esc(fil.slot_label)}</strong> • ${esc(fil.spool_label)}: before <strong>${before} g</strong> → now <strong>~${live} g</strong> → after print <strong>${ap}${after} g</strong> • <strong>${ap}${toUse.toFixed(0)} g</strong> still to use (${ap}${estTotal.toFixed(1)} g total)</span>`;
        const driftMargin = Math.max(5, Number(fil.drift_margin_g || 5));
        const afterRaw = beforeRaw - estTotal;
        const riskLvl = String(
          fil.runout_risk || (afterRaw < 0 ? "shortage" : (afterRaw < driftMargin ? "risk" : "safe"))
        );
        const shortG = Math.round(Math.max(0, Number(fil.shortfall_g || (afterRaw < 0 ? -afterRaw : 0))));
        if (riskLvl === "shortage") {
          spoolChip.innerHTML += pl
            ? ` <span class="dry-pill wet" style="margin-left:6px">🔴 Zabraknie ~${shortG || 1} g (±${Math.round(driftMargin)} g) — przygotuj nową szpulę</span>`
            : ` <span class="dry-pill wet" style="margin-left:6px">🔴 Short ~${shortG || 1} g (±${Math.round(driftMargin)} g) — prepare spare spool</span>`;
          const warnKey = `short|${pr.subtask_name || pr.gcode_file || ""}|${fil.spool_id}`;
          if (state._shortfallWarnKey !== warnKey) {
            state._shortfallWarnKey = warnKey;
            toast(
              pl
                ? `🔴 ${fil.spool_label}: na szpuli jest ~${before} g, a wydruk potrzebuje ~${Math.round(estTotal)} g. Przygotuj nową szpulę.`
                : `🔴 ${fil.spool_label}: spool has ~${before} g, print needs ~${Math.round(estTotal)} g. Have a spare spool ready.`,
              "warning"
            );
          }
        } else if (riskLvl === "risk") {
          const sinceW = Math.round(Number(fil.grams_used_since_last_weigh || 0));
          spoolChip.innerHTML += pl
            ? ` <span class="dry-pill soon" style="margin-left:6px">🟡 Na styk (±${Math.round(driftMargin)} g marginesu${sinceW > 0 ? `, bez ważenia od ${sinceW} g` : ""}) — zważ szpulę</span>`
            : ` <span class="dry-pill soon" style="margin-left:6px">🟡 Tight (±${Math.round(driftMargin)} g margin${sinceW > 0 ? `, ${sinceW} g since weigh` : ""}) — weigh spool</span>`;
        } else {
          spoolChip.innerHTML += pl
            ? ` <span class="dry-pill dry" style="margin-left:6px">🟢 Bezpiecznie (±${Math.round(driftMargin)} g)</span>`
            : ` <span class="dry-pill dry" style="margin-left:6px">🟢 Safe (±${Math.round(driftMargin)} g)</span>`;
        }
      } else {
        spoolChip.innerHTML = pl
          ? `${dotHtml} <span>Aktywna szpula <strong>${esc(fil.slot_label)}</strong>: ${esc(fil.spool_label)} (<strong>${Math.round(Number(fil.remaining_now_g || 0))} g</strong>${isPrintingOrPaused ? " — przed wydrukiem, brak szacunku zużycia" : ""})</span>`
          : `${dotHtml} <span>Active spool <strong>${esc(fil.slot_label)}</strong>: ${esc(fil.spool_label)} (<strong>${Math.round(Number(fil.remaining_now_g || 0))} g</strong>${isPrintingOrPaused ? " — before print, no usage estimate" : ""})</span>`;
      }
    } else {
      spoolChip.textContent = pl ? `🧵 Magazyn szpul gotowy` : `🧵 Spool inventory ready`;
    }
  }

  const cdBar = $("#bed-cooldown-bar");
  const cdBtn = $("#btn-toggle-cooldown");
  const coolNowBtn = $("#btn-cool-bed-now");
  const cdTargetRound = Math.round(cdTarget);
  const cdTargetDisp = window.fmtTemp(cdTargetRound, 0);
  const cdCurDisp = window.fmtTemp(Number(pr.bed_temp || 0), 1);
  const isActivelyPrinting = ["RUNNING", "PREPARE", "PAUSE", "SLICING"].includes(String(pr.gcode_state || "").toUpperCase());
  if (pr.bed_cooldown_waiting) {
    cdBar.classList.add("armed");
    const cdKey = pr.active_bed_sweep
      ? "live.cooldown_active_sweep"
      : (pr.active_bed_cooling ? "live.cooldown_active_fan" : "live.cooldown_armed");
    const rawCd = _t(cdKey, { cur: Number(pr.bed_temp || 0).toFixed(1), target: cdTargetRound });
    const dispCd = typeof window.fmtTemp === "function" && window.getTempUnit && window.getTempUnit() === "F"
      ? rawCd.replace(Number(pr.bed_temp || 0).toFixed(1) + "\u00b0C", cdCurDisp).replace(cdTargetRound + "\u00b0C", cdTargetDisp)
      : rawCd;
    $("#bed-cooldown-text").innerHTML = `<strong>${esc(dispCd)}</strong>`;
    cdBtn.textContent = _t("live.cancel", "Anuluj");
  } else {
    cdBar.classList.remove("armed");
    const rawIdle = _t("live.cooldown_idle", { target: cdTargetRound });
    $("#bed-cooldown-text").textContent = (typeof window.fmtTemp === "function" && window.getTempUnit && window.getTempUnit() === "F")
      ? rawIdle.replace(cdTargetRound + "\u00b0C", cdTargetDisp)
      : rawIdle;
    cdBtn.textContent = _t("live.watch_now", "Czuwaj teraz");
  }
  if (coolNowBtn) {
    const coolingActive = Boolean(pr.active_bed_cooling);
    coolNowBtn.disabled = isActivelyPrinting && !coolingActive;
    coolNowBtn.textContent = coolingActive
      ? (pl ? "⏹️ Zatrzymaj chłodzenie" : "⏹️ Stop Cooling")
      : (pl ? `❄️ Schłodź stół teraz (≤${cdTargetDisp})` : `❄️ Cool Bed Now (≤${cdTargetDisp})`);
    coolNowBtn.title = isActivelyPrinting
      ? (pl ? "Niedostępne podczas aktywnego wydruku" : "Unavailable while actively printing")
      : (pl ? "Wyłącza grzałki (M140/M104 S0) i włącza nawiew 100% aż stół ostygnie do zadanej temp." : "Turns heaters off (M140/M104 S0) and blasts cooling fan(s) 100% until bed reaches target °C.");
  }

  // HMS Diagnostics Box
}

window.sendLiveDriverAction = async (action) => {
  const pl = isPlLang();
  if (action === "stop") {
    const ok = confirm(pl ? "⏹️ Czy na pewno zatrzymać bieżący wydruk?" : "⏹️ Stop and cancel the active print job?");
    if (!ok) return;
  }
  try {
    const res = await api("/api/printer/action", {
      method: "POST",
      body: JSON.stringify({ action }),
    });
    toast(`✅ ${res.message || action.toUpperCase()}`);
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.clearPrinterPlate = async (silent = false, washedPei = false) => {
  const pr = state.dashboard?.printer || {};
  state.locallyClearedJobKey = String(pr.subtask_name || pr.gcode_file || "job");
  try {
    await api("/api/printer/clear-plate", {
      method: "POST",
      body: JSON.stringify({ washed_pei: Boolean(washedPei) }),
    });
  } catch (err) {
    console.warn("clearPrinterPlate API warning:", err);
  }
  if (!silent) {
    toast(
      washedPei
        ? (isPlLang() ? "🧼 Zapisano mycie płyty PEI i wyzerowano licznik!" : "🧼 Recorded PEI wash and reset wash counter!")
        : (isPlLang() ? "🧹 Potwierdzono zdjęcie wydruku — stół oznaczony jako czysty i gotowy!" : "🧹 Build plate marked clean and ready for your next print!")
    );
  }
  if (state.dashboard?.printer) {
    state.dashboard.printer.plate_cleared = true;
    renderPrinterLive(state.dashboard.printer);
  }
  loadDashboard();
};

window.togglePcChamberLed = async () => {
  state._pcLedOn = !Boolean(state._pcLedOn);
  try {
    await api("/api/printer/light", { method: "POST", body: JSON.stringify({ on: state._pcLedOn }) });
    toast(state._pcLedOn ? (isPlLang() ? "💡 Włączono lampkę komory." : "💡 Chamber LED turned ON.") : (isPlLang() ? "💡 Wyłączono lampkę komory." : "💡 Chamber LED turned OFF."));
  } catch (err) {
    toast(err.message, "error");
  }
};

window.refreshPcLiveCameraSnapshot = () => {
  const img = $("#live-camera-img");
  if (!img) return;
  state._pcCamStreaming = false;
  img.src = `/api/camera/snapshot?t=${Date.now()}`;
};

window.togglePcLiveCameraStream = () => {
  const img = $("#live-camera-img");
  const btn = $("#btn-live-cam-stream");
  if (!img) return;
  state._pcCamStreaming = !Boolean(state._pcCamStreaming);
  if (state._pcCamStreaming) {
    img.src = `/api/camera/stream?t=${Date.now()}`;
    if (btn) btn.textContent = isPlLang() ? "⏸️ Zatrzymaj MJPEG" : "⏸️ Stop MJPEG";
  } else {
    img.src = `/api/camera/snapshot?t=${Date.now()}`;
    if (btn) btn.textContent = isPlLang() ? "▶️ Strumień MJPEG" : "▶️ MJPEG Stream";
  }
};

window.togglePcLiveCamera = (forceOpen = null) => {
  const panel = $("#live-camera-panel");
  const img = $("#live-camera-img");
  if (!panel) return;
  const shouldOpen = forceOpen === null ? panel.classList.contains("hidden") : Boolean(forceOpen);
  panel.classList.toggle("hidden", !shouldOpen);
  if (shouldOpen) {
    window.refreshPcLiveCameraSnapshot();
  } else {
    state._pcCamStreaming = false;
    if (img) img.removeAttribute("src");
  }
};

window.setPcPrintSpeed = async (level) => {
  const lv = Number(level);
  if (![1, 2, 3, 4].includes(lv)) return;
  try {
    await api("/api/printer/speed", { method: "POST", body: JSON.stringify({ level: lv }) });
    toast(isPlLang() ? `⚡ Zmieniono prędkość druku (poziom ${lv}).` : `⚡ Print speed set (level ${lv}).`);
  } catch (err) {
    toast(err.message, "error");
  }
};

window.logoutPcBambuCloud = async () => {
  const pl = isPlLang();
  if (!confirm(pl ? "Wylogować konto Bambu Cloud na tym PC?" : "Log out of Bambu Cloud on this PC?")) return;
  try {
    await api("/api/cloud/logout", { method: "POST" });
    toast(pl ? "🚪 Wylogowano z Bambu Cloud." : "🚪 Logged out of Bambu Cloud.");
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.reconnectPcActivePrinter = async () => {
  try {
    await api("/api/printer/reconnect", { method: "POST" });
    toast(isPlLang() ? "🔄 Wymuszono ponowne połączenie z drukarką…" : "🔄 Reconnecting to active printer…");
    setTimeout(() => loadDashboard(), 1200);
  } catch (err) {
    toast(err.message, "error");
  }
};

window.editPcPrinterHoursOffset = async () => {
  const pl = isPlLang();
  const curOff = Number(state._maintData?.offset_hours || state.dashboard?.printer_config?.print_hours_offset || 0);
  const raw = prompt(
    pl ? "Podaj początkowe motogodziny drukarki (offset przed SpoolPilot, w godz.):" : "Enter initial printer runtime hours offset (hours logged before SpoolPilot):",
    String(curOff)
  );
  if (raw === null) return;
  const val = Number(String(raw).replace(",", "."));
  if (!Number.isFinite(val) || val < 0 || val > 200000) {
    toast(pl ? "Podaj poprawną liczbę godzin (≥ 0)." : "Enter a valid number of hours (≥ 0).", "error");
    return;
  }
  try {
    await api("/api/printer/hours-offset", { method: "PATCH", body: JSON.stringify({ print_hours_offset: val }) });
    toast(pl ? `✅ Zapisano korektę motogodzin: ${val} h` : `✅ Saved runtime hours offset: ${val} h`);
    if (typeof loadMaintenanceTab === "function") await loadMaintenanceTab();
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.clearPcGeminiKey = async () => {
  const pl = isPlLang();
  if (!confirm(pl ? "Usunąć zapisany klucz Google Gemini API?" : "Clear saved Google Gemini API key?")) return;
  try {
    await api("/api/settings", { method: "PATCH", body: JSON.stringify({ clear_gemini_api_key: true }) });
    if ($("#inp-gemini-key")) $("#inp-gemini-key").value = "";
    toast(pl ? "🗑️ Usunięto klucz Gemini API." : "🗑️ Cleared Gemini API key.");
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.cleanupPcStudioDuplicates = async () => {
  const pl = isPlLang();
  try {
    const res = await api("/api/studio/cleanup-duplicates", { method: "POST" });
    const cnt = Number(res.removed_files || 0);
    toast(pl ? `🧹 Wyczyszczono duplikaty presetów (${cnt} plików).` : `🧹 Cleaned duplicate presets (${cnt} files).`);
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

function speakPolishTts(text, severity = "info") {
  if (!state.dashboard?.settings?.voice_tts_enabled) return;
  if (isQuietHoursNow() && String(severity || "").toLowerCase() !== "error") return;
  try {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = typeof window.getTtsLangTag === "function" ? window.getTtsLangTag() : "pl-PL";
      u.rate = 1.03;
      window.speechSynthesis.speak(u);
    }
  } catch (err) {
    console.debug("SpeechSynthesis unavailable:", err);
  }
}

function renderAiAndSmartPlug(ai, plug, aiLogs = null, settings = null) {
  const pl = isPlLang();
  const effSettings = settings || state.dashboard?.settings || null;
  if (ai) {
    const enabledFromSettings = effSettings ? Boolean(effSettings.ai_guard_enabled) : true;
    const enabled = enabledFromSettings && ai.enabled !== false && ai.status !== "disabled";

    const dashToggleBtn = $("#btn-ai-toggle-dash");
    if (dashToggleBtn) {
      dashToggleBtn.textContent = enabled ? (pl ? "🟢 WŁ." : "🟢 ON") : (pl ? "⚫ WYŁ." : "⚫ OFF");
      dashToggleBtn.className = `btn btn-sm ${enabled ? "btn-secondary" : "btn-danger-ghost"}`;
      dashToggleBtn.title = enabled
        ? (pl ? "Kliknij, aby natychmiast wyłączyć Strażnika AI" : "Click to turn AI Spaghetti Guard OFF")
        : (pl ? "Kliknij, aby włączyć Strażnika AI" : "Click to turn AI Spaghetti Guard ON");
    }

    if ($("#ai-guard-status-txt")) {
      $("#ai-guard-status-txt").textContent = enabled
        ? trAiSummary(ai.summary || ai.summary_pl)
        : (pl ? "Strażnik AI jest WYŁĄCZONY (brak skanowania w tle i alertów)." : "AI Spaghetti Guard is OFF (background scanning & alerts halted).");
    }
    const aiBadge = $("#ai-guard-badge");
    if (aiBadge) {
      if (!enabled) {
        aiBadge.textContent = pl ? "⚫ WYŁ. / Wyłączony" : "⚫ OFF / Disabled";
        aiBadge.className = "state-badge idle";
      } else if (ai.status === "alert") {
        aiBadge.textContent = pl ? "🚨 ALARM SPAGHETTI" : "🚨 SPAGHETTI ALERT";
        aiBadge.className = "state-badge failed";
        const aiExp = document.getElementById("ai-guard-expand-details");
        if (aiExp) aiExp.open = true;
      } else if (ai.status === "warning") {
        aiBadge.textContent = pl ? "⚠️ Obserwacja" : "⚠️ Watching";
        aiBadge.className = "state-badge cooling";
        const aiExp = document.getElementById("ai-guard-expand-details");
        if (aiExp) aiExp.open = true;
      } else {
        aiBadge.textContent = pl ? "🟢 Czuwa w tle" : "🟢 Monitoring";
        aiBadge.className = "state-badge running";
      }
    }

    if ($("#ai-guard-metrics")) {
      if (!enabled) {
        $("#ai-guard-metrics").textContent = pl ? "Silnik: WYŁĄCZONY • Skanowanie wstrzymane" : "Engine: OFF • Scanning halted";
      } else {
        const spg = Number(ai.spaghetti_score || 0).toFixed(0);
        const blb = Number(ai.blob_score || 0).toFixed(0);
        const eng = String(ai.engine || "cv_v2").toUpperCase();
        $("#ai-guard-metrics").textContent = `${pl ? "Silnik" : "Engine"}: ${eng} • Spaghetti: ${spg}% • Blob: ${blb}%`;
      }
    }

    const apPill = $("#ai-autopause-pill");
    if (apPill && effSettings) {
      const apOn = enabled && Boolean(effSettings.ai_guard_auto_pause);
      apPill.textContent = apOn
        ? pl
          ? "⏸️ Bezpiecznik Auto-Pauzy (≥85%): WŁ."
          : "⏸️ Auto-Pause Fuse (≥85%): ON"
        : pl
        ? "⏸️ Bezpiecznik Auto-Pauzy: WYŁ. (ustaw)"
        : "⏸️ Auto-Pause Fuse: OFF (configure)";
      apPill.className = `slot-tag ${apOn ? "rfid" : "manual"}`;
    }

    const frameWrap = $("#ai-guard-frame-wrap");
    const frameImg = $("#ai-guard-frame-img");
    if (frameWrap && frameImg) {
      if (enabled && ai.photo_url) {
        frameWrap.classList.remove("hidden");
        frameImg.src = ai.photo_url;
        if ($("#ai-guard-frame-cap")) {
          $("#ai-guard-frame-cap").textContent = ai.checked_at
            ? `${pl ? "Ostatnia klatka LAN" : "Last LAN frame"}: ${fmtDate(ai.checked_at)}`
            : _t("live.ai_frame_cap");
        }
      } else {
        frameWrap.classList.add("hidden");
      }
    }

    const em = $("#ai-emergency-banner");
    if (em) {
      if (enabled && ai.status === "alert") {
        em.classList.remove("hidden");
        em.innerHTML = `
          <div style="display:flex;gap:14px;align-items:center">
            ${ai.photo_url ? `<a href="${esc(ai.photo_url)}" target="_blank"><img src="${esc(ai.photo_url)}" class="print-thumb" style="width:82px;height:62px" /></a>` : "🚨"}
            <div>
              <strong style="color:#fca5a5;font-size:1rem">${esc(_t("banner.ai_alarm", { conf: Number(ai.confidence || 0).toFixed(0) }))}</strong>
              <div>${esc(trAiSummary(ai.summary || ai.summary_pl))}</div>
            </div>
          </div>
          <div class="btn-row">
            <button class="btn btn-primary" style="background:#ef4444" onclick="emergencyPauseNow()">${esc(_t("banner.emergency_pause"))}</button>
            <button class="btn btn-secondary btn-sm" onclick="document.getElementById('ai-emergency-banner').classList.add('hidden')">${esc(_t("banner.hide"))}</button>
          </div>
        `;
      } else {
        em.classList.add("hidden");
      }
    }
  }

  const logsBox = $("#ai-guard-logs-list");
  if (logsBox && Array.isArray(aiLogs)) {
    if (!aiLogs.length) {
      logsBox.innerHTML = `<div class="muted-line" style="font-size:0.76rem">${esc(_t("live.ai_logs_empty"))}</div>`;
    } else {
      logsBox.innerHTML = aiLogs
        .slice(0, 6)
        .map((lg) => {
          const stCls = lg.status === "alert" ? "alert" : lg.status === "warning" ? "warn" : "";
          const ico = lg.status === "alert" ? "🚨" : lg.status === "warning" ? "⚠️" : "✅";
          const thumbHtml = lg.photo_url
            ? `<a href="${esc(lg.photo_url)}" target="_blank"><img src="${esc(lg.photo_url)}" class="print-thumb" style="width:42px;height:32px;border-radius:6px" onerror="this.style.display='none'" /></a>`
            : `<span style="font-size:1rem">${ico}</span>`;
          const rawEng = String(lg.engine || "");
          const engM = rawEng.match(/\(([^)]+)\)/);
          const engLbl = engM ? engM[1] : rawEng === "cv_v2" ? "CV v2" : rawEng;
          return `
            <div class="ai-log-mini-row ${stCls}">
              ${thumbHtml}
              <div style="min-width:0;flex:1">
                <div style="display:flex;justify-content:space-between;gap:6px;align-items:center">
                  <strong>${ico} ${pl ? "Warstwa" : "Layer"} ${Number(lg.layer_num || 0)} (${Math.round(Number(lg.confidence || 0))}%)</strong>
                  <span class="muted-line" style="font-size:0.69rem">${engLbl ? `${esc(engLbl)} · ` : ""}${fmtDate(lg.created_at)}</span>
                </div>
                <div class="muted-line" style="font-size:0.72rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(trAiSummary(lg.summary_pl))}</div>
              </div>
            </div>`;
        })
        .join("");
      const logsFold = $("#ai-logs-fold");
      if (logsFold && aiLogs.slice(0, 3).some((lg) => lg.status === "alert" || lg.status === "warning")) {
        logsFold.open = true;
      }
    }
  }

  if (plug && $("#smart-plug-bar")) {
    const pb = $("#smart-plug-bar");
    const pbtn = $("#btn-toggle-night-off");
    if (pbtn) pbtn.textContent = plug.auto_off_armed ? _t("live.auto_off_active") : _t("live.auto_off");
    pb.classList.toggle("armed", Boolean(plug.auto_off_armed));
    if (plug.enabled && plug.reachable) {
      $("#smart-plug-text").innerHTML =
        `${esc(_t("live.plug_label"))} (${esc(plug.plug_type.toUpperCase())}): <strong>${esc(plug.is_on ? _t("live.plug_on") : _t("live.plug_off"))} • ${plug.power_watts} W</strong> (${plug.today_kwh} kWh) • ${esc(trPlugStatus(plug.auto_off_status_pl))}`;
    } else if (plug.auto_off_armed) {
      $("#smart-plug-text").textContent = trPlugStatus(plug.auto_off_status_pl);
    } else {
      $("#smart-plug-text").textContent = _t("live.plug_unconfigured");
    }
  }
}

window.emergencyPauseNow = async () => {
  try {
    await api("/api/printer/action", { method: "POST", body: JSON.stringify({ action: "pause" }) });
    toast(`⏸️ ${_t("banner.emergency_pause")}`, "warning");
  } catch (err) {
    toast(`⚠️ ${err?.message || "Pause failed"}`, "error");
  }
};

function renderDryingBanner(alerts, dueMaintCount) {
  const banner = $("#drying-alerts-banner");
  const spec = resolvePrinterSpec();
  const rows = [];
  if (dueMaintCount > 0) {
    rows.push(`
      <div class="drying-banner-row">
        <div><strong>${esc(_t("banner.maint_due", { model: spec.model }))}</strong> ${esc(_t("banner.maint_tasks", { count: dueMaintCount }))}</div>
        <button class="btn btn-secondary btn-sm" onclick="switchTab('maintenance');setPcMaintSub('service')">${esc(_t("banner.open_maint"))}</button>
      </div>
    `);
  }
  (alerts || []).forEach((sp) => {
    const slotTxt = sp.assigned_slots?.length ? ` (${sp.assigned_slots.map((a) => a.label).join(", ")})` : "";
    const dr = sp.drying;
    rows.push(`
      <div class="drying-banner-row">
        <div>
          <strong>${esc(_t("banner.dry_filament"))}</strong>
          ${esc(sp.brand)} <strong>${esc(sp.material)} ${esc(sp.subtype)} — ${esc(sp.color_name)}</strong>${esc(slotTxt)}
          • <span style="color:#fcd34d">${esc(trDryingLabel(dr))}</span>
          <span class="muted-line">${esc(_t("banner.recommended", { temp: dr.recommended_temp_c, hrs: dr.recommended_hours }))}</span>
        </div>
        <div class="btn-row">
          <button class="btn btn-primary btn-sm" onclick="openDryModal(${sp.id})">${esc(_t("banner.record_dry"))}</button>
          <button class="btn btn-secondary btn-sm" onclick="snoozeDrying(${sp.id})">${esc(_t("banner.snooze_3d"))}</button>
        </div>
      </div>
    `);
  });
  banner.classList.toggle("hidden", !rows.length);
  if (rows.length > 1) {
    const wasOpen = Boolean(banner.querySelector("details.drying-fold")?.open);
    const pl = isPlLang();
    const dryCnt = (alerts || []).length;
    const summaryParts = [];
    if (dryCnt > 0) summaryParts.push(pl ? `💧 ${dryCnt} szpul wymaga suszenia` : `💧 ${dryCnt} spools need drying`);
    if (dueMaintCount > 0) summaryParts.push(pl ? `🛠️ ${dueMaintCount} zadań serwisowych` : `🛠️ ${dueMaintCount} service tasks due`);
    const names = (alerts || []).slice(0, 3).map((sp) => `${sp.material} ${sp.subtype || ""} ${sp.color_name}`.replace(/\s+/g, " ").trim()).join(", ");
    banner.innerHTML = `
      <details class="drying-fold"${wasOpen ? " open" : ""}>
        <summary class="drying-fold-summary">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0">
            <strong>${esc(summaryParts.join(" • "))}</strong>
            ${names ? `<span class="muted-line" style="margin:0">${esc(names)}${dryCnt > 3 ? "…" : ""}</span>` : ""}
          </div>
          <span class="btn btn-secondary btn-sm">${pl ? "Pokaż / Susz ▾" : "Show / Dry ▾"}</span>
        </summary>
        <div class="drying-fold-body">${rows.join("")}</div>
      </details>`;
  } else {
    banner.innerHTML = rows.join("");
  }
}

function trSlotTitle(raw) {
  const s = String(raw || "");
  if (isPlLang() || !s) return s;
  return s
    .replace(/Szpula\s+Zewnętrzna/gi, _t("ams.external", "External Spool"))
    .replace(/Zewnętrzna/gi, _t("ams.external", "External"))
    .replace(/Zewn\.\s*L/gi, "Ext. L")
    .replace(/Zewn\.\s*P/gi, "Ext. R");
}

function trSlotSubtitle(raw) {
  const s = String(raw || "");
  if (isPlLang() || !s) return s;
  return s
    .replace(/Uchwyt boczny|Szpula zewnętrzna/gi, "External holder")
    .replace(/Podajnik AMS/gi, "AMS feeder")
    .replace(/Moduł wysokotemp\./gi, "High-temp unit");
}

function renderSingleSlotCard(slot) {
  const pl = isPlLang();
  const sp = slot.spool;
  const hw = slot.hardware;
  const df = slot.dryer_feed || null;
  const peers = Array.isArray(slot.backup_group_peers) ? slot.backup_group_peers : [];
  const slotTitleDisp = trSlotTitle(slot.title);
  const slotSubDisp = trSlotSubtitle(slot.subtitle);
  const activeCls = slot.is_active_extruder ? " active-extruder" : "";
  const dueCls = sp && sp.drying?.needs_drying ? " needs-drying" : "";
  const dfCls = df ? " dryer-feed-active" : "";
  let badgeHtml = `<span class="slot-tag">${esc(_t("slots.empty"))}</span>`;
  if (df) {
    badgeHtml = `<span class="slot-tag" style="background:rgba(249,115,22,0.18);color:#fb923c;border:1px solid rgba(249,115,22,0.45)">🔥 ${pl ? "Suszarka → AMS" : "Dryer Feed"}</span>`;
  } else if (sp) {
    badgeHtml = sp.is_rfid
      ? `<span class="slot-tag rfid">RFID Bambu</span>`
      : `<span class="slot-tag manual">${esc(slot.manual_lock ? _t("slots.manual_locked") : _t("slots.manual"))}</span>`;
  } else if (hw && hw.present && hw.tray_type) {
    badgeHtml = `<span class="slot-tag">${esc(_t("slots.detected", { type: hw.tray_type }))}</span>`;
  }

  const peerPillHtml = peers.length
    ? `<div style="font-size:0.72rem;padding:3px 7px;border-radius:7px;background:rgba(16,185,129,0.14);border:1px solid rgba(16,185,129,0.38);color:#34d399;margin-top:4px">🔗 Auto-Refill → ${esc(peers.join(", "))}</div>`
    : "";

  const dryerBypassBoxHtml = df
    ? `<div style="font-size:0.72rem;padding:5px 7px;border-radius:8px;background:rgba(249,115,22,0.12);border:1px solid rgba(249,115,22,0.35);color:#fdba74;margin-top:4px;display:flex;flex-direction:column;gap:3px">
        <span>🔥 <strong>${esc(df.dryer_label || (pl ? "Zewn. suszarka" : "External Dryer"))}</strong></span>
        ${df.parked_spool_label ? `<span style="opacity:.85">${pl ? "Na uchwycie:" : "Parked on hub:"} ${esc(df.parked_spool_label)}</span>` : ""}
        ${df.rfid_drift ? `<span style="color:#fbbf24">⚠️ ${pl ? "Wykryto RFID szpuli z uchwytu — wysuń/wsuń końcówkę" : "Parked RFID detected — pull/reinsert tip"}</span>` : ""}
      </div>`
    : "";

  if (!sp) {
    const hwHex = hw && hw.present && hw.hex ? hw.hex : "#1e293b";
    const hwDarkCls = isDarkHexColor(hwHex) ? " dark-spool-ring" : "";
    const hwHint = hw && hw.present && hw.tray_type ? `${esc(hw.tray_type)} (${esc(hw.hex)})` : esc(_t("slots.no_spool"));
    const bypassBtnHtml = !slot.is_external
      ? `<button class="btn btn-ghost btn-sm" title="${pl ? "Drukuj z suszarki na tym wlocie AMS" : "Feed external dryer spool into this AMS inlet"}" onclick="openPcDryerFeedForSlot(${Number(slot.ams_id)}, ${Number(slot.slot_id)})">🔌</button>`
      : "";
    return `
      <div class="slot-card${activeCls}${dfCls}">
        <div class="slot-top"><span class="slot-title">${esc(slotTitleDisp)}</span>${badgeHtml}</div>
        <div class="slot-spool-body">
          <div class="spool-ring${hwDarkCls}" style="background:${esc(hwHex)}"></div>
          <div class="slot-spool-info"><div class="slot-mat">${esc(slotSubDisp)}</div><div class="slot-color-txt">${hwHint}</div></div>
        </div>
        ${peerPillHtml}${dryerBypassBoxHtml}
        <div class="slot-actions">
          <button class="btn btn-secondary btn-sm" style="flex:1" onclick='openAssignModal(${Number(slot.ams_id)}, ${Number(slot.slot_id)}, ${jsArg(slotTitleDisp)}, null)'>${esc(_t("slots.assign"))}</button>
          ${bypassBtnHtml}
        </div>
      </div>`;
  }

  const barCls = sp.pct_left < 10 ? "crit" : sp.pct_left < 22 ? "low" : "";
  const ringDarkCls = isDarkHexColor(sp.hex) ? " dark-spool-ring" : "";
  const dr = sp.drying || {};
  const mState = getMoistureState(dr);
  const dryAttr = mState === "drying" && dr.drying_until ? ` data-dryer-until="${esc(dr.drying_until)}"` : "";
  const bypassActionHtml = df
    ? `<button class="btn btn-primary btn-sm" title="${pl ? "Zakończ podawanie z suszarki i przywróć szpulę z uchwytu" : "End Dryer Feed and restore parked hub spool"}" onclick="disablePcDryerFeed(${Number(slot.ams_id)}, ${Number(slot.slot_id)})">↩️ ${pl ? "Uchwyt" : "Hub"}</button>`
    : (!slot.is_external
      ? `<button class="btn btn-ghost btn-sm" title="${pl ? "Drukuj z suszarki na tym wlocie AMS (bez zdejmowania szpuli z uchwytu)" : "Feed external dryer spool into this AMS inlet (keep parked spool on holder)"}" onclick="openPcDryerFeedForSlot(${Number(slot.ams_id)}, ${Number(slot.slot_id)})">🔌</button>`
      : "");
  return `
    <div class="slot-card${activeCls}${dueCls}${dfCls}">
      <div class="slot-top"><span class="slot-title">${esc(slotTitleDisp)} ${slot.is_active_extruder ? "⚡" : ""}</span>${badgeHtml}</div>
      <div class="slot-spool-body">
        <div class="spool-ring${ringDarkCls}" style="background:${esc(sp.hex)}"></div>
        <div class="slot-spool-info"><div class="slot-mat">${esc(sp.material)} ${esc(sp.subtype)}</div><div class="slot-color-txt">${esc(sp.color_name || sp.brand)}</div></div>
      </div>
      <div>
        <div class="slot-grams-row">
          <span class="slot-grams-strong" style="cursor:pointer" title="${pl ? "Kliknij, żeby poprawić ilość filamentu" : "Click to correct the amount of filament"}" onclick="openWeighModal(${sp.id}, true)">${sp.remaining_g.toFixed(0)} g ✏️</span>
          <span class="muted-line">${sp.pct_left.toFixed(0)}% • ${fmtPln(sp.remaining_value_pln)}</span>
        </div>
        <div class="mini-bar"><div class="mini-bar-fill ${barCls}" style="width:${sp.pct_left}%"></div></div>
      </div>
      <div class="dry-pill ${esc(mState)}"${dryAttr} title="${esc(dryPillTitle(dr))}">${mState === "wet" ? "💧" : "🔥"} ${esc(trDryingLabel(dr))}${mState === "drying" ? "" : ` <span style="opacity:.75;font-weight:400">• ${esc(dryAgoText(dr))}</span>`}</div>
      ${peerPillHtml}${dryerBypassBoxHtml}
      <div class="slot-actions">
        <button class="btn btn-secondary btn-sm" style="flex:1" onclick='openAssignModal(${Number(slot.ams_id)}, ${Number(slot.slot_id)}, ${jsArg(slotTitleDisp)}, ${Number(sp.id)})'>${esc(_t("slots.change"))}</button>
        ${bypassActionHtml}
        <button class="btn btn-secondary btn-sm" title="${pl ? "Wirtualny RFID: zapisz kolor, typ, temp. i K-factor do AMS przez MQTT" : "Virtual RFID: push color, material, temps & K-factor to AMS via MQTT"}" onclick="writeVirtualRfidToSlot(${Number(sp.id)}, ${Number(slot.ams_id)}, ${Number(slot.slot_id)})">📡</button>
        <button class="btn btn-secondary btn-sm" title="${esc(_t("slots.dry_title"))}" onclick="openDryModal(${sp.id})">🔥</button>
        <button class="btn btn-ghost btn-sm" title="${esc(_t("slots.weigh_title"))}" onclick="openWeighModal(${sp.id})">⚖️</button>
        <button class="btn btn-ghost btn-sm" title="${esc(_t("slots.qr_title"))}" onclick="openQrModal(${sp.id})">🏷️</button>
      </div>
    </div>`;
}

const ENCLOSED_AMS_TYPES = new Set(["ams_std", "ams_2_pro", "ams_ht"]);

function buildAmsHumiditySparklineHtml(amsId, isGood) {
  const histMap = state.dashboard?.ams_humidity_history;
  const rawPts = histMap && amsId !== null && amsId !== undefined ? histMap[String(amsId)] : null;
  if (!Array.isArray(rawPts) || rawPts.length < 2) return "";
  const pts = rawPts.map(Number).filter((v) => Number.isFinite(v) && v >= 0 && v <= 100);
  if (pts.length < 2) return "";
  const minV = Math.min(...pts);
  const maxV = Math.max(...pts);
  const span = Math.max(4, maxV - minV);
  const w = 44;
  const h = 14;
  const coords = pts
    .map((v, idx) => {
      const x = ((idx / (pts.length - 1)) * (w - 2) + 1).toFixed(1);
      const y = (h - 2 - ((v - minV) / span) * (h - 4)).toFixed(1);
      return `${x},${y}`;
    })
    .join(" ");
  const stroke = isGood ? "#10b981" : "#f59e0b";
  const tip = _t("ams.hum_trend_title", { min: Math.round(minV), max: Math.round(maxV) });
  return `<span class="ams-badge ams-hum-spark" title="${esc(tip)}" style="display:inline-flex;align-items:center;padding:2px 6px"><svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-label="${esc(tip)}"><polyline fill="none" stroke="${stroke}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" points="${coords}"/></svg></span>`;
}

function buildAmsUnitTelemetryBarHtml(groupName, amsTypeRaw, telemetry, amsId = null) {
  const amsType = String(amsTypeRaw || "ams_lite").toLowerCase();
  const isExternal = amsType === "external" || amsType === "none" || groupName === "External";
  if (isExternal) {
    return `
      <div class="ams-unit-bar">
        <span class="ams-unit-title">🧵 ${esc(_t("ams.external"))}</span>
      </div>`;
  }

  const tel = telemetry || {};
  const badges = [];
  const typeLabel = typeof window.translateAmsType === "function" ? window.translateAmsType(amsType) : amsType;
  badges.push(`<span class="ams-badge">${esc(typeLabel)}</span>`);

  // Open AMS Lite has NO hygrometer — only display humidity on enclosed AMS modules and only when humidity_pct > 0!
  const isEnclosedUnit = ENCLOSED_AMS_TYPES.has(amsType);
  const humPct = tel.humidity_pct !== null && tel.humidity_pct !== undefined ? Number(tel.humidity_pct) : null;
  const humIdx = tel.humidity_idx !== null && tel.humidity_idx !== undefined ? Number(tel.humidity_idx) : null;
  if (isEnclosedUnit && humPct !== null && humPct > 0) {
    const idxPart = humIdx !== null && humIdx > 0 ? ` (${_t("ams.index", { idx: humIdx })})` : "";
    const valStr = `${Math.round(humPct)}%${idxPart}`;
    const humLim = Number(state.dashboard?.settings?.ams_humidity_alert_pct ?? 35);
    const isGood = humPct < humLim;
    badges.push(`<span class="ams-badge ${isGood ? "hum-good" : "hum-warn"}">${esc(_t("ams.humidity", { val: valStr }))}</span>`);
    const sparkHtml = buildAmsHumiditySparklineHtml(amsId, isGood);
    if (sparkHtml) badges.push(sparkHtml);
  } else if (isEnclosedUnit) {
    const sparkHtml = buildAmsHumiditySparklineHtml(amsId, true);
    if (sparkHtml) badges.push(sparkHtml);
  }

  if (isEnclosedUnit && tel.temp_c !== null && tel.temp_c !== undefined && Number(tel.temp_c) > 0) {
    badges.push(`<span class="ams-badge">🌡️ ${window.fmtTemp(tel.temp_c, 1)}</span>`);
  }

  const dryMin = Number(tel.dry_time_min || 0);
  if (isEnclosedUnit && dryMin > 0) {
    badges.push(`<span class="ams-badge drying-active">${esc(_t("ams.drying_now", { min: Math.round(dryMin) }))}</span>`);
  } else if (amsType === "ams_2_pro") {
    badges.push(`<span class="ams-badge dryer-cap">${esc(_t("ams.dryer_65"))}</span>`);
  } else if (amsType === "ams_ht") {
    badges.push(`<span class="ams-badge dryer-cap">${esc(_t("ams.dryer_85"))}</span>`);
  }

  return `
    <div class="ams-unit-bar">
      <span class="ams-unit-title">🗄️ ${esc(groupName)}</span>
      <div class="ams-telemetry-badges">${badges.join("")}</div>
    </div>`;
}

window.mountSpoolOnActivePrinter = async (spoolIdRaw) => {
  const spoolId = spoolIdRaw ? Number(spoolIdRaw) : null;
  try {
    const res = await api("/api/printer/mount-spool", {
      method: "POST",
      body: JSON.stringify({ spool_id: spoolId || null }),
    });
    const pl = isPlLang();
    toast(
      spoolId
        ? (pl ? `📌 Zamontowano szpulę #${spoolId} jako aktywną na drukarce!` : `📌 Mounted spool #${spoolId} on active printer!`)
        : (pl ? "Odpięto zamontowaną szpulę." : "Unmounted active spool.")
    );
    await loadDashboard();
    return res;
  } catch (err) {
    toast(err.message, "error");
  }
};

function renderMountedSingleSpoolHeroHtml(slots, printerCfg) {
  const pl = isPlLang();
  const allSpools = state.dashboard?.spools || [];
  const extSlot = (slots || []).find((s) => s.is_external) || (slots || [])[0] || null;
  const mountedId = Number(printerCfg?.mounted_spool_id || extSlot?.spool?.id || 0) || null;
  const mountedSpool = allSpools.find((s) => Number(s.id) === mountedId) || extSlot?.spool || null;
  const optionsHtml = [
    `<option value="">${esc(_t("mount.none_opt", "— No spool mounted (select from inventory) —"))}</option>`,
    ...allSpools.map(
      (s) =>
        `<option value="${s.id}" ${Number(s.id) === Number(mountedSpool?.id || 0) ? "selected" : ""}>#${s.id} ${esc(s.brand)} ${esc(s.material)} ${esc(s.subtype || "")} — ${esc(s.color_name)} (${Math.round(s.remaining_g)} g)</option>`
    ),
  ].join("");

  let activeDetailsHtml = `
    <div class="muted-line" style="font-size:0.8rem">
      ${esc(_t("mount.card_sub"))}
    </div>`;

  if (mountedSpool) {
    const ringDarkCls = isDarkHexColor(mountedSpool.hex) ? " dark-spool-ring" : "";
    const barCls = mountedSpool.pct_left < 10 ? "crit" : mountedSpool.pct_left < 22 ? "low" : "";
    const dr = mountedSpool.drying || { status: "ok", needs_drying: false };
    const mState = getMoistureState(dr);
    const dryAttr = mState === "drying" && dr.drying_until ? ` data-dryer-until="${esc(dr.drying_until)}"` : "";
    activeDetailsHtml = `
      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
        <div class="spool-swatch-lg${ringDarkCls}" style="background:${esc(mountedSpool.hex || "#00ae42")}"></div>
        <div style="flex:1;min-width:190px">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <strong style="font-size:0.96rem">${esc(mountedSpool.brand)} • ${esc(mountedSpool.material)} ${esc(mountedSpool.subtype || "")}</strong>
            <span class="slot-tag rfid">${esc(_t("mount.mounted_badge", "⚡ Currently Mounted"))}</span>
            <span class="dry-pill ${esc(mState)}"${dryAttr} title="${esc(dryPillTitle(dr))}">${mState === "wet" ? "💧" : "🔥"} ${esc(trDryingLabel(dr))}${mState === "drying" ? "" : ` • ${esc(dryAgoText(dr))}`}</span>
          </div>
          <div class="muted-line">${esc(mountedSpool.color_name || mountedSpool.hex)} • <strong>${Number(mountedSpool.remaining_g || 0).toFixed(1)} g</strong> / ${Number(mountedSpool.label_weight || 1000).toFixed(0)} g (${Number(mountedSpool.pct_left || 0).toFixed(0)}%)</div>
          <div class="mini-bar" style="margin-top:6px"><div class="mini-bar-fill ${barCls}" style="width:${mountedSpool.pct_left || 0}%"></div></div>
          ${buildSpoolForecastBarHtml(mountedSpool)}
        </div>
        <div class="btn-row wrap">
          <button type="button" class="btn btn-secondary btn-sm" onclick="openWeighModal(${mountedSpool.id})">⚖️ ${pl ? "Zważ" : "Weigh"}</button>
          <button type="button" class="btn btn-secondary btn-sm" onclick="openDryModal(${mountedSpool.id})">🔥 ${pl ? "Suszenie" : "Dry"}</button>
          <button type="button" class="btn btn-ghost btn-sm" onclick="openQrModal(${mountedSpool.id})">🏷️ QR/NFC</button>
        </div>
      </div>
      <div class="muted-line" style="font-size:0.75rem">
        ${esc(_t("mount.card_sub"))}
      </div>`;
  }

  return `
    <div class="mounted-spool-hero-card">
      <div class="mounted-spool-select-row">
        <strong style="font-size:0.84rem">${esc(_t("mount.select_lbl", "Mounted Spool:"))}</strong>
        <select id="sel-mounted-spool-dash" class="input select-sm" onchange="mountSpoolOnActivePrinter(this.value)">
          ${optionsHtml}
        </select>
        <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('btn-add-spool')?.click()">+ ${pl ? "Nowa szpula" : "New Spool"}</button>
      </div>
      ${activeDetailsHtml}
    </div>
  `;
}

function renderSlots(slots, printerCfg) {
  const container = $("#slots-container");
  if (!container) return;
  const list = Array.isArray(slots) ? slots : [];
  const amsSlots = list.filter((s) => !s.is_external);
  const driverType = String(printerCfg?.driver_type || "bambu").toLowerCase();
  const cfgAmsType = String(printerCfg?.ams_type || amsSlots[0]?.ams_type || (driverType === "bambu" ? "ams_lite" : "none")).toLowerCase();
  const isSingleSpoolMode = driverType !== "bambu" || amsSlots.length === 0 || cfgAmsType === "none";

  // Dynamic card header
  const titleEl = $("#slots-card-title");
  if (titleEl) {
    if (isSingleSpoolMode) {
      titleEl.textContent = _t("mount.card_title", "🧵 Active / Mounted Spool on Printer");
    } else if (list.length <= 5) {
      const amsName = typeof window.translateAmsType === "function" ? window.translateAmsType(cfgAmsType) : cfgAmsType;
      titleEl.textContent = _t("ams.header_single", { ams: amsName });
    } else {
      titleEl.textContent = _t("ams.header_cascade", { count: amsSlots.length });
    }
  }

  if (isSingleSpoolMode) {
    container.className = "ams-units-stack";
    container.innerHTML = renderMountedSingleSpoolHeroHtml(list, printerCfg);
    return;
  }

  // Group slots by unit_group if present
  const groups = [];
  const groupMap = new Map();
  list.forEach((sl) => {
    const gKey = sl.unit_group || (sl.is_external ? "External" : "AMS");
    if (!groupMap.has(gKey)) {
      const gObj = {
        name: gKey,
        isExternal: Boolean(sl.is_external || gKey === "External"),
        amsType: sl.ams_type || (sl.is_external ? "external" : cfgAmsType),
        telemetry: sl.unit_telemetry || null,
        slots: [],
      };
      groupMap.set(gKey, gObj);
      groups.push(gObj);
    }
    const g = groupMap.get(gKey);
    if (!g.telemetry && sl.unit_telemetry) g.telemetry = sl.unit_telemetry;
    g.slots.push(sl);
  });

  const nonExtGroups = groups.filter((g) => !g.isExternal);
  const firstUnit = nonExtGroups[0];
  const hasEnclosedTelemetry = Boolean(firstUnit && ENCLOSED_AMS_TYPES.has(String(firstUnit.amsType || "").toLowerCase()));

  // Single open AMS Lite (<= 5 slots: 4x AMS Lite + External) -> clean 1-row 5-card grid without fake humidity bar!
  if (list.length <= 5 && nonExtGroups.length <= 1 && !hasEnclosedTelemetry) {
    container.className = "slots-grid";
    container.innerHTML = list.map(renderSingleSlotCard).join("");
    return;
  }

  // Single Enclosed / Dryer AMS (<= 5 slots, 1 unit + External) -> Telemetry bar on top + unified 5-card row!
  if (list.length <= 5 && nonExtGroups.length === 1 && hasEnclosedTelemetry) {
    container.className = "ams-units-stack";
    container.innerHTML = `
      <div class="ams-unit-section">
        ${buildAmsUnitTelemetryBarHtml(firstUnit.name, firstUnit.amsType, firstUnit.telemetry, firstUnit.slots[0]?.ams_id)}
        <div class="slots-grid">${list.map(renderSingleSlotCard).join("")}</div>
      </div>`;
    return;
  }

  // Multi-Unit AMS Cascade (>5 slots or multiple AMS + AMS HT modules)
  container.className = "ams-units-stack";
  container.innerHTML = groups
    .map(
      (g) => `
      <div class="ams-unit-section">
        ${buildAmsUnitTelemetryBarHtml(g.name, g.amsType, g.telemetry, g.slots[0]?.ams_id)}
        <div class="slots-grid">${g.slots.map(renderSingleSlotCard).join("")}</div>
      </div>`
    )
    .join("");
}
window.renderSlots = renderSlots;

function renderTopbarAndFleetPrinters(printersList, activeCfg) {
  const pl = isPlLang();
  const hasRealPrinters = Array.isArray(printersList) && printersList.length > 0;
  const list = hasRealPrinters ? printersList : [];

  // Topbar quick switcher (#sel-active-printer)
  const sel = $("#sel-active-printer");
  if (sel && document.activeElement !== sel) {
    if (!hasRealPrinters) {
      sel.innerHTML = `<option value="" selected>${pl ? "🖨️ Brak drukarki…" : "🖨️ No printer…"}</option><option value="add_new">${pl ? "➕ Podłącz drukarkę…" : "➕ Connect printer…"}</option>`;
    } else {
      sel.innerHTML = list
        .map((p) => {
          const isAct = Boolean(p.is_active || (activeCfg && p.id === activeCfg.id));
          const drv = String(p.driver_type || "bambu").toLowerCase();
          const mod = drv === "bambu" ? normalizeModelName(p.model || "A1 Mini") : (p.model || "3D Printer");
          const nameTxt = p.name || `${p.brand || (drv === "bambu" ? "Bambu Lab" : "")} ${mod}`.trim();
          const label = nameTxt.toLowerCase().includes(mod.toLowerCase()) ? nameTxt : `${nameTxt} (${mod})`;
          const activeDot = isPrinterOnline(state.dashboard?.printer) ? "🟢" : "🔴";
          return `<option value="${esc(p.id)}" ${isAct ? "selected" : ""}>${isAct ? activeDot : "🖨️"} ${esc(label)}</option>`;
        })
        .join("");
    }
  }

  // Settings Fleet list (#fleet-printers-list)
  const fleetBox = $("#fleet-printers-list");
  if (fleetBox) {
    if (!hasRealPrinters) {
      fleetBox.innerHTML = `
        <div class="empty-state-box" style="padding:18px">
          <div style="font-size:1.5rem">🖨️</div>
          <strong>${pl ? "Brak skonfigurowanych drukarek 3D w bazie" : "No 3D printers configured yet"}</strong>
          <div class="muted-line">${pl ? "Dodaj w 60 sekund drukarkę Bambu Lab, Klipper/Moonraker (Creality, Voron, QIDI, Elegoo), PrusaLink lub OctoPrint." : "Connect Bambu Lab, Klipper/Moonraker (Creality K1/K2, Voron, QIDI, Elegoo), PrusaLink, or OctoPrint in 60 seconds."}</div>
          <div class="btn-row wrap" style="margin-top:4px">
            <button type="button" class="btn btn-primary btn-sm" onclick="openModal('modal-add-printer')">${pl ? "+ Dodaj drukarkę (43+ modeli)" : "+ Add Printer (43+ Presets)"}</button>
            <button type="button" class="btn btn-secondary btn-sm" onclick="openModal('modal-cloud')">${pl ? "☁️ Bambu Cloud" : "☁️ Bambu Cloud"}</button>
          </div>
        </div>`;
      return;
    }
    fleetBox.innerHTML = list
      .map((p) => {
        const isAct = Boolean(p.is_active || (activeCfg && p.id === activeCfg.id));
        const drv = String(p.driver_type || "bambu").toLowerCase();
        const drvMeta = formatDriverBadgeMeta(drv, p.support_badge);
        const mod = drv === "bambu" ? normalizeModelName(p.model || "A1 Mini") : (p.model || "3D Printer");
        const bx = Number(p.bed_x || p.spec?.bed_x || PRINTER_MODEL_SPECS[mod]?.dims?.[0] || 220);
        const by = Number(p.bed_y || p.spec?.bed_y || PRINTER_MODEL_SPECS[mod]?.dims?.[1] || 220);
        const bz = Number(p.bed_z || p.spec?.bed_z || PRINTER_MODEL_SPECS[mod]?.dims?.[2] || 250);
        const amsType = String(p.ams_type || (drv === "bambu" ? "ams_lite" : "none")).toLowerCase();
        const amsCnt = drv !== "bambu" || amsType === "none" ? 0 : Number(p.ams_count ?? 1);
        const htCnt = Number(p.ams_ht_count ?? p.ht_count ?? 0);
        const slotSummary =
          amsCnt > 0
            ? `${amsCnt}× ${typeof window.translateAmsType === "function" ? window.translateAmsType(amsType) : amsType}${htCnt > 0 ? ` + ${htCnt}× AMS HT` : ""}`
            : p.mounted_spool_id
            ? `🧵 Spool #${p.mounted_spool_id}`
            : _t("ams.none");
        const hostDisp = p.ip_address ? `${p.ip_address}${drv !== "bambu" && p.port ? `:${p.port}` : ""}` : "—";
        return `
          <div class="fleet-printer-row ${isAct ? "active-printer" : ""}">
            <div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
                <strong>${esc(p.name || `${p.brand || ""} ${mod}`.trim())}</strong>
                <span class="driver-badge-pill ${drvMeta.cls}">${esc(drvMeta.text)}</span>
                <span class="model-spec-pill">${esc(mod)} • ${bx}×${by}×${bz} mm</span>
                ${isAct ? `<span class="slot-tag rfid">${esc(_t("set.active_badge"))}</span>` : ""}
              </div>
              <div class="muted-line">Host: <strong>${esc(hostDisp)}</strong>${drv === "bambu" && p.serial_number ? ` • SN: ${esc(p.serial_number)}` : ""} • ${esc(slotSummary)}</div>
            </div>
            <div class="btn-row">
              ${
                !isAct && p.id
                  ? `<button type="button" class="btn btn-primary btn-sm" onclick="activatePrinterById(${Number(p.id)})">${esc(_t("set.activate_btn"))}</button>
                     <button type="button" class="btn btn-danger-ghost btn-sm" title="Delete" onclick="deletePrinterFromFleet(${Number(p.id)})">🗑️</button>`
                  : ""
              }
            </div>
          </div>`;
      })
      .join("");
  }
}

window.activatePrinterById = async (printerId) => {
  if (!printerId) return;
  try {
    const res = await api(`/api/printers/${printerId}/activate`, { method: "POST" });
    state.dashHeroLoadedOnce = false;
    state.dashHeroLoading = false;
    state.dashHeroPicks = [];
    state.recData = null;
    state.discoverData = null;
    state.locallyClearedJobKey = null;
    state.autoClearTriggeredFor = null;
    state._shortfallWarnKey = null;
    await loadDashboard();
    const activeName = res?.printer?.name || state.dashboard?.printer_config?.name || `#${printerId}`;
    toast(_t("toast.printer_activated", { name: activeName }));
    if (state.activeTab === "dashboard" && !state.dashHeroLoading && !state.dashHeroLoadedOnce) {
      fetchDashboardLiveHeroPicks(false);
    }
    if (state.activeTab === "models") {
      loadPersonalizedRecommendations(1, false);
      loadDiscoverHub(state.activeDiscoverCat || "hot", !state.hasRunCustomSearch);
    }
    if (state.activeTab === "prints") loadPrints();
    if (state.activeTab === "studio") loadBambuStudioTab();
    if (state.activeTab === "maintenance") loadMaintenanceAndAnalytics();
  } catch (err) {
    toast(err.message, "error");
    const sel = $("#sel-active-printer");
    const curActId = state.dashboard?.printer_config?.id;
    if (sel && curActId) sel.value = String(curActId);
  }
};

window.deletePrinterFromFleet = async (printerId) => {
  if (!printerId || !confirm(isPlLang() ? "Usunąć tę nieaktywną drukarkę z floty?" : "Remove this inactive printer from your fleet?")) return;
  try {
    await api(`/api/printers/${printerId}`, { method: "DELETE" });
    toast(_t("toast.printer_deleted"));
    await loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

function renderOnboardingWizard(data) {
  const box = $("#onboarding-wizard-card");
  if (!box) return;
  const pl = isPlLang();
  const hasPrinter = Boolean(data.has_configured_printer || (Array.isArray(data.printers_list) && data.printers_list.length > 0));
  const hasSpools = Array.isArray(data.spools) && data.spools.length > 0;
  const hasCloudOrPrints = Boolean(data.cloud?.authenticated || Number(data.stats?.total_prints || 0) > 0);

  if ((hasPrinter && hasSpools) || state.onboardingDismissed) {
    box.classList.add("hidden");
    return;
  }

  box.classList.remove("hidden");
  box.innerHTML = `
    <div class="card-header" style="margin-bottom:4px">
      <div>
        <h2>${pl ? "🚀 Witaj w SpoolPilot — Szybki Start w 3 Krokach" : "🚀 Welcome to SpoolPilot — 3-Step Quick Start"}</h2>
        <div class="muted-line">${pl ? "Skonfiguruj swój warsztat w 30 sekund: dowolna drukarka 3D (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint), magazyn szpul z wagą/QR/NFC i mostek do Slicerów." : "Set up your workshop in 30 seconds: auto-discover any 3D printer (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint), add spools with scale/QR/NFC, and sync your slicer."}</div>
      </div>
      <div class="btn-row wrap">
        ${(!hasPrinter && !hasSpools) ? `<button type="button" id="btn-onboarding-import-backup" class="btn btn-secondary btn-sm" onclick="document.getElementById('inp-restore-backup')?.click()">${pl ? "♻️ Importuj kopię (.db / .zip / .json)" : "♻️ Import Backup (.db / .zip / .json)"}</button>` : ""}
        <button type="button" class="btn btn-ghost btn-sm" onclick="state.onboardingDismissed=true;document.getElementById('onboarding-wizard-card').classList.add('hidden')">${pl ? "Ukryj przewodnik ✕" : "Hide guide ✕"}</button>
      </div>
    </div>
    <div class="onboarding-steps-grid">
      <div class="onboarding-step-box ${hasPrinter ? "done" : ""}">
        <div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
            <span class="slot-tag ${hasPrinter ? "rfid" : "manual"}">${hasPrinter ? (pl ? "✅ Krok 1 gotowy" : "✅ Step 1 done") : (pl ? "Krok 1 z 3" : "Step 1 of 3")}</span>
            <span>🖨️</span>
          </div>
          <strong style="font-size:0.93rem">${pl ? "1. Podłącz drukarkę 3D (43+ modeli)" : "1. Connect Your 3D Printer (43+ Presets)"}</strong>
          <p class="muted-line" style="margin-top:4px">${pl ? "Wybierz Bambu Lab, Creality K1/K2, Prusa MK4S/Core One, Voron, QIDI, Elegoo lub OctoPrint i kliknij <strong>Testuj połączenie</strong>." : "Pick Bambu Lab, Creality K1/K2, Prusa MK4S/Core One, Voron, QIDI, Elegoo, or OctoPrint and click <strong>Test Connection</strong>."}</p>
        </div>
        <div class="btn-row wrap">
          <button type="button" class="btn ${hasPrinter ? "btn-secondary" : "btn-primary"} btn-sm" onclick="openModal('modal-add-printer')">${pl ? "🖨️ Dodaj drukarkę" : "🖨️ Add Printer"}</button>
          <button type="button" class="btn btn-secondary btn-sm" onclick="openModal('modal-cloud')">${pl ? "☁️ Bambu Cloud" : "☁️ Bambu Cloud"}</button>
        </div>
      </div>

      <div class="onboarding-step-box ${hasSpools ? "done" : ""}">
        <div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
            <span class="slot-tag ${hasSpools ? "rfid" : "manual"}">${hasSpools ? (pl ? "✅ Krok 2 gotowy" : "✅ Step 2 done") : (pl ? "Krok 2 z 3" : "Step 2 of 3")}</span>
            <span>🧵</span>
          </div>
          <strong style="font-size:0.93rem">${pl ? "2. Dodaj szpulę i zamontuj na drukarce" : "2. Add & Mount Your First Spool"}</strong>
          <p class="muted-line" style="margin-top:4px">${pl ? "Wybierz kolor z 638 barw i tarę rolki — SpoolPilot sam odejmie gramy po każdym wydruku (z AMS lub z długości filamentu mm × gęstość)!" : "Pick from 638 filament colors & 91 tare weights — SpoolPilot deducts exact grams automatically after every print (AMS or mm × density)!"}</p>
        </div>
        <div class="btn-row wrap">
          <button type="button" class="btn ${hasSpools ? "btn-secondary" : "btn-primary"} btn-sm" onclick="document.getElementById('btn-add-spool').click()">${pl ? "+ Dodaj pierwszą szpulę" : "+ Add First Spool"}</button>
        </div>
      </div>

      <div class="onboarding-step-box ${hasCloudOrPrints ? "done" : ""}">
        <div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
            <span class="slot-tag ${hasCloudOrPrints ? "rfid" : ""}">${pl ? "Krok 3 z 3" : "Step 3 of 3"}</span>
            <span>🎯</span>
          </div>
          <strong style="font-size:0.93rem">${pl ? "3. Zsynchronizuj Slicer i odkryj 250+ modeli" : "3. Sync Your Slicer & Explore 250+ Models"}</strong>
          <p class="muted-line" style="margin-top:4px">${pl ? "Wyślij szpule z cenami do Bambu Studio, OrcaSlicer, PrusaSlicer lub Creality Print i przeglądaj propozycje 3D w 48 kategoriach." : "Export your spools & costs to Bambu Studio, OrcaSlicer, PrusaSlicer, or Creality Print and browse 3D picks across 48 categories."}</p>
        </div>
        <div class="btn-row wrap">
          <button type="button" class="btn btn-secondary btn-sm" onclick="switchTab('studio')">📐 Slicer &amp; 3D Vault</button>
          <button type="button" class="btn btn-primary btn-sm" onclick="switchTab('models');setPcModelsSub('picks')">${pl ? "🎯 Propozycje 250+ →" : "🎯 250+ Picks →"}</button>
        </div>
      </div>
    </div>
  `;
}

function renderDashboard(data) {
  if (!data) return;
  state.dashboard = data;
  state.printerConfig = data.printer_config || null;

  // Sync initial language from API if user hasn't explicitly picked one yet
  if (!state.langSyncedFromApi) {
    state.langSyncedFromApi = true;
    const savedLocal = localStorage.getItem("bs_lang");
    if (!savedLocal && data.settings?.language && typeof window.applyLanguage === "function") {
      window.applyLanguage(data.settings.language, false);
    }
  }

  const spec = resolvePrinterSpec(data.printer);

  $("#nav-spools-count").textContent = data.spools.length;
  $("#nav-prints-count").textContent = data.stats.total_prints;
  const qCntInit = Number(data.queue_count ?? data.stats?.queue_count ?? 0) || 0;
  if ($("#nav-queue-count")) $("#nav-queue-count").textContent = String(qCntInit);
  if ($("#studio-queue-sub-cnt")) $("#studio-queue-sub-cnt").textContent = String(qCntInit);
  if (data.lan_base_url) {
    $("#apk-lan-url").textContent = data.lan_base_url;
    if ($("#apk-qr-img") && !$("#apk-qr-img").dataset.loaded) {
      api("/api/downloads/info").then((dl) => {
        const qrSrc = dl.pair_qr_data_uri || dl.apk_qr_data_uri;
        if (qrSrc && $("#apk-qr-img")) {
          $("#apk-qr-img").src = qrSrc;
          $("#apk-qr-img").dataset.loaded = "1";
        }
      }).catch(() => {});
    }
  }

  const maintBadge = $("#nav-maint-badge");
  maintBadge.classList.toggle("hidden", !(data.printer_config.due_maintenance_count > 0));
  maintBadge.textContent = data.printer_config.due_maintenance_count;

  const nb = $("#notif-unread-badge");
  nb.classList.toggle("hidden", !(data.unread_notifications > 0));
  nb.textContent = data.unread_notifications;
  if ($("#tts-pill-lbl")) {
    $("#tts-pill-lbl").textContent = data.settings.voice_tts_enabled ? _t("topbar.tts_on") : _t("topbar.tts_off");
  }

  renderOnboardingWizard(data);
  renderTopbarAndFleetPrinters(data.printers_list, data.printer_config);
  renderDryingBanner(data.drying_alerts, data.printer_config.due_maintenance_count);
  renderAiAndSmartPlug(data.ai_guard, data.smart_plug, data.ai_guard_logs, data.settings);

  const cloudBtn = $("#btn-quick-sync");
  cloudBtn.className = `status-pill cloud-btn ${data.cloud.authenticated ? "cloud-ok" : "offline"}`;
  $("#pill-cloud-text").textContent = data.cloud.authenticated ? _t("topbar.cloud_ok") : _t("topbar.cloud_none");

  const remG = data.stats.total_remaining_grams;
  $("#kpi-remaining").textContent = remG >= 1000 ? `${(remG / 1000).toFixed(2)} kg` : `${Math.round(remG)} g`;
  $("#kpi-spools-sub").textContent = _t("kpi.spools_sub", { count: data.stats.active_spools_count });

  $("#kpi-used").textContent = `${(data.stats.total_grams / 1000).toFixed(2)} kg`;
  $("#kpi-prints-sub").textContent = _t("kpi.prints_sub", { completed: data.stats.completed_prints, total: data.stats.total_prints });

  $("#kpi-cost").textContent = fmtPln(data.stats.combined_cost_pln);
  $("#kpi-rate-sub").textContent = _t("kpi.cost_sub", { fil: fmtPln(data.stats.total_cost_pln), energy: fmtPln(data.stats.total_energy_pln) });

  if ($("#kpi-hours-label")) {
    $("#kpi-hours-label").textContent = _t("kpi.hours", { model: spec.model });
  }
  $("#kpi-hours").textContent = `${data.stats.motogodziny.toFixed(1)} ${_t("unit.hours_short")}`;
  $("#kpi-cloud-sub").textContent = _t("kpi.hours_sub", { hours: data.stats.total_hours });

  renderPrinterLive(data.printer);
  renderSlots(data.slots, data.printer_config);

  // Personalized Next-Print AI & RPG Spotlight on Dashboard (12 Hero Picks + Instant Blueprint Fallback)
  const gamifOn = data.settings?.gamification_enabled !== false;
  applyGamificationVisibility(gamifOn);
  populateSort28Selects();
  populateRecSpoolSelect();
  renderDashboardHeroRecs(data);
  if (data.gamification && gamifOn) {
    renderRpgGamificationCard(data.gamification, state.discoverData?.low_spool_tip || "");
  }

  // Recent Prints
  if (!data.recent_prints || !data.recent_prints.length) {
    const pl = isPlLang();
    $("#recent-prints-grid").innerHTML = `
      <div class="empty-state-box">
        <div class="empty-state-icon">📜</div>
        <strong>${pl ? "Brak zapisanych jeszcze wydruków w historii" : "No prints saved in history yet"}</strong>
        <div class="muted-line">${pl ? "Po ukończeniu pierwszego wydruku LAN lub synchronizacji konta Bambu Cloud pojawią się tutaj miniatury 3MF, zużyte gramy, koszt prądu i szybka wycena 💰." : "After your first completed LAN print or Bambu Cloud sync, 3MF thumbnails, grams used, power cost, and 1-click pricing 💰 will appear here."}</div>
        <div class="btn-row wrap" style="margin-top:4px">
          <button type="button" class="btn btn-primary btn-sm" onclick="switchTab('models');setPcModelsSub('picks')">${pl ? "🎯 Wybierz pierwszy model z 250+ propozycji" : "🎯 Pick Your First Model from 250+ Ideas"}</button>
          <button type="button" class="btn btn-secondary btn-sm" onclick="openModal('modal-cloud')">${pl ? "☁️ Zaimportuj historię z Bambu Cloud" : "☁️ Import History from Bambu Cloud"}</button>
        </div>
      </div>`;
  } else {
    $("#recent-prints-grid").innerHTML = data.recent_prints
      .map((p) => {
        const thumb = p.thumbnail_url ? `<img class="print-thumb" src="${esc(p.thumbnail_url)}" alt="" loading="lazy" onerror="this.onerror=null;this.replaceWith(Object.assign(document.createElement('div'),{className:'print-thumb-placeholder',textContent:'🧊'}))" />` : `<div class="print-thumb-placeholder">🧊</div>`;
        const filSummary = formatPrintFilamentsSummaryPc(p);
        return `
          <div class="print-mini-card">
            ${thumb}
            <div class="print-mini-body">
              <div class="print-mini-title" title="${esc(p.title)}">${p.is_favorite ? "⭐ " : ""}${esc(p.title)}</div>
              <div class="print-mini-meta"><strong>${p.filament_grams.toFixed(1)} g</strong> • ${fmtPln(p.total_cost_pln)} • ${fmtDuration(p.duration_seconds)}</div>
              ${filSummary ? `<div class="print-mini-meta" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis" title="${esc(filSummary)}">🧵 ${esc(filSummary)}</div>` : ""}
              <div class="print-mini-meta" style="display:flex;justify-content:space-between;align-items:center">
                <span><span class="source-pill ${esc(p.source)}">${esc(p.source)}</span> ${fmtDate(p.completed_at)}</span>
                <button class="btn btn-ghost btn-sm" style="padding:2px 6px" title="${esc(_t("topbar.quote_title"))}" onclick='openQuoteModal(${jsArg(p.title)}, ${Number(p.filament_grams || 0)}, ${Number(p.duration_seconds || 0)})'>💰</button>
              </div>
            </div>
          </div>`;
      })
      .join("");
  }

  renderFilamentShoppingListCard(data.filament_shopping_list, "spools-shopping-list-card");
  if ((!state._shopLoadedAt || Date.now() - state._shopLoadedAt > 20000) && document.activeElement?.id !== "shop-color-filter") {
    state._shopLoadedAt = Date.now();
    loadShoppingList();
  }
  renderSpoolsInventory(data.spools);

  // Settings sync
  $("#settings-cloud-badge").textContent = data.cloud.authenticated ? _t("set.cloud_connected") : _t("set.cloud_no_token");
  $("#settings-cloud-badge").className = `state-badge ${data.cloud.authenticated ? "running" : "failed"}`;
  $("#set-cloud-email").textContent = data.cloud.email || "—";
  $("#set-cloud-uid").textContent = data.cloud.uid || "—";
  $("#set-cloud-last-sync").textContent = data.cloud.last_sync_at ? fmtDate(data.cloud.last_sync_at) : "—";
  $("#set-cloud-baseline").textContent = data.cloud.baseline_task_id || "Auto";

  const s = data.settings;
  if (Array.isArray(data.hardware_catalog?.presets) && data.hardware_catalog.presets.length) {
    state.hardwarePresets = data.hardware_catalog.presets;
    initPrinterPresetsUI();
  }
  const activeFormId = document.activeElement?.form?.id;
  if (activeFormId !== "form-printer") {
    const cfg = data.printer_config || {};
    const drv = String(cfg.driver_type || "bambu").toLowerCase();
    const normModel = drv === "bambu" ? normalizeModelName(cfg.model || "A1 Mini") : (cfg.model || "Custom Printer");
    const defAms = drv === "bambu" ? (PRINTER_MODEL_SPECS[normModel]?.default_ams || "ams_lite") : "none";
    const rawAmsType = String(cfg.ams_type || defAms).toLowerCase();
    const normAmsType = rawAmsType === "ams" || rawAmsType === "standard" ? "ams_std" : rawAmsType === "external" ? "none" : rawAmsType;

    $("#inp-pr-name").value = cfg.name || "";
    $("#inp-pr-serial").value = cfg.serial_number || "";
    $("#inp-pr-ip").value = cfg.ip_address || "";
    $("#inp-pr-code").value = cfg.access_code || "";
    if ($("#inp-pr-driver")) $("#inp-pr-driver").value = drv;
    if ($("#inp-pr-port")) $("#inp-pr-port").value = String(cfg.port || (drv === "bambu" ? 8883 : drv === "moonraker" ? 7125 : 80));
    if ($("#inp-pr-apikey")) $("#inp-pr-apikey").value = cfg.api_key || "";
    if ($("#inp-pr-camera-url")) $("#inp-pr-camera-url").value = cfg.camera_url || "";
    if ($("#inp-pr-custom-model")) $("#inp-pr-custom-model").value = drv !== "bambu" ? (cfg.model || "") : "";
    if ($("#inp-pr-bed-x")) $("#inp-pr-bed-x").value = String(cfg.bed_x || cfg.spec?.bed_x || 220);
    if ($("#inp-pr-bed-y")) $("#inp-pr-bed-y").value = String(cfg.bed_y || cfg.spec?.bed_y || 220);
    if ($("#inp-pr-bed-z")) $("#inp-pr-bed-z").value = String(cfg.bed_z || cfg.spec?.bed_z || 250);
    if ($("#inp-pr-watts")) $("#inp-pr-watts").value = String(cfg.avg_watts || s.printer_avg_watts || 110);
    toggleEditPrinterDriverFields(drv);

    const modSel = $("#inp-pr-model");
    if (modSel) {
      if (drv === "bambu" && PRINTER_MODEL_SPECS[normModel]) {
        modSel.value = normModel;
      } else {
        if (![...modSel.options].some((o) => o.value === normModel)) {
          const dynOpt = document.createElement("option");
          dynOpt.value = normModel;
          dynOpt.textContent = normModel;
          modSel.appendChild(dynOpt);
        }
        modSel.value = normModel;
      }
    }
    if ($("#inp-pr-ams-type")) $("#inp-pr-ams-type").value = drv === "bambu" ? normAmsType : "none";
    if ($("#inp-pr-ams-count")) {
      const cnt = drv !== "bambu" || normAmsType === "none" ? 0 : Number(cfg.ams_count ?? cfg.ams_units ?? 1);
      $("#inp-pr-ams-count").value = String(Math.max(0, Math.min(4, cnt)));
    }
    if ($("#inp-pr-ht-count")) {
      const htc = drv === "bambu" ? Number(cfg.ams_ht_count ?? cfg.ht_count ?? 0) : 0;
      $("#inp-pr-ht-count").value = String(Math.max(0, Math.min(4, htc)));
    }
    updatePrinterSpecHint(normModel);
  }
  const normPrefSlicer = (raw) => {
    const v = String(raw || "auto").toLowerCase();
    if (v === "bambu") return "bambu_studio";
    if (v === "orca") return "orcaslicer";
    if (v === "prusa") return "prusaslicer";
    return v;
  };
  if ($("#sel-preferred-slicer-tab") && document.activeElement !== $("#sel-preferred-slicer-tab")) {
    $("#sel-preferred-slicer-tab").value = normPrefSlicer(s.preferred_slicer);
  }
  if ($("#sel-preferred-slicer-set") && document.activeElement !== $("#sel-preferred-slicer-set")) {
    $("#sel-preferred-slicer-set").value = normPrefSlicer(s.preferred_slicer);
  }
  if ($("#lbl-energy-night-enabled")) {
    $("#lbl-energy-night-enabled").textContent = isPlLang()
      ? "🌙 Aktywuj dwustrefową taryfę nocną prądu (G12)"
      : "🌙 Enable Night Tariff electricity rate";
  }
  if ($("#btn-cloud-logout")) {
    $("#btn-cloud-logout").classList.toggle("hidden", !Boolean(data.cloud?.authenticated));
  }
  const cloudRegVal = String(s.bambu_cloud_region || data.cloud?.region || "global").toLowerCase();
  if ($("#cloud-region") && document.activeElement !== $("#cloud-region")) {
    $("#cloud-region").value = cloudRegVal;
  }
  if ($("#sel-bambu-cloud-region") && document.activeElement !== $("#sel-bambu-cloud-region")) {
    $("#sel-bambu-cloud-region").value = cloudRegVal;
  }
  if ($("#badge-gemini-key-saved")) $("#badge-gemini-key-saved").classList.toggle("hidden", !Boolean(s.gemini_api_key_set));
  if ($("#btn-clear-gemini-key")) $("#btn-clear-gemini-key").classList.toggle("hidden", !Boolean(s.gemini_api_key_set));
  if ($("#badge-dropbox-saved")) $("#badge-dropbox-saved").classList.toggle("hidden", !Boolean(s.dropbox_token_set));
  if ($("#badge-webdav-saved")) $("#badge-webdav-saved").classList.toggle("hidden", !Boolean(s.webdav_password_set));
  if ($("#sel-live-speed")) {
    const spdLvl = Number(data.printer?.spd_lvl || 0);
    if ([1, 2, 3, 4].includes(spdLvl) && document.activeElement !== $("#sel-live-speed")) {
      $("#sel-live-speed").value = String(spdLvl);
    }
    $("#sel-live-speed").disabled = Boolean(data.mqtt_write_blocked);
  }
  if (typeof applyWorkshopAppearance === "function") applyWorkshopAppearance(s);
  if (activeFormId !== "form-settings") {
    $("#inp-default-cost").value = s.default_cost_per_kg;
    $("#inp-energy-cost").value = s.energy_cost_per_kwh;
    if ($("#inp-energy-night-cost")) $("#inp-energy-night-cost").value = s.energy_night_rate_kwh ?? 0.75;
    if ($("#inp-energy-night-start")) $("#inp-energy-night-start").value = s.energy_night_start || "22:00";
    if ($("#inp-energy-night-end")) $("#inp-energy-night-end").value = s.energy_night_end || "06:00";
    if ($("#chk-energy-night-enabled")) $("#chk-energy-night-enabled").checked = Boolean(s.energy_night_tariff_enabled);
    $("#inp-avg-watts").value = s.printer_avg_watts;
    $("#inp-depr-rate").value = s.machine_depreciation_pln_h;
    if ($("#inp-printer-price")) $("#inp-printer-price").value = s.printer_purchase_price_pln ?? 899;
    $("#inp-labor-rate").value = s.labor_rate_pln_h;
    if ($("#inp-low-spool-threshold")) $("#inp-low-spool-threshold").value = s.low_spool_threshold_g ?? 100;
    if ($("#inp-per-print-overhead")) $("#inp-per-print-overhead").value = s.per_print_overhead_g ?? 1.5;
    if ($("#inp-waste-mult-pct")) $("#inp-waste-mult-pct").value = s.waste_multiplier_pct ?? 2.0;
    if ($("#chk-auto-cal-waste")) $("#chk-auto-cal-waste").checked = s.auto_calibrate_waste_factor !== false;
    if ($("#chk-dynamic-gcode-overhead")) $("#chk-dynamic-gcode-overhead").checked = s.dynamic_gcode_overhead !== false;
    if ($("#inp-m983-overhead")) $("#inp-m983-overhead").value = s.m983_flow_cal_overhead_g ?? 0.95;
    if ($("#chk-track-manual-purge")) $("#chk-track-manual-purge").checked = s.track_manual_load_purge !== false;
    if ($("#inp-manual-purge-g")) $("#inp-manual-purge-g").value = s.manual_load_purge_g ?? 1.0;
    if ($("#chk-use-density-corr")) $("#chk-use-density-corr").checked = s.use_density_correction !== false;
    if ($("#chk-per-mat-cal")) $("#chk-per-mat-cal").checked = s.per_material_calibration !== false;
    if ($("#inp-ams-change-waste-g")) $("#inp-ams-change-waste-g").value = s.ams_change_waste_g ?? 0.10;
    const matBadgesEl = $("#lbl-per-mat-cal-badges");
    if (matBadgesEl) {
      const mwf = s.material_waste_factors && typeof s.material_waste_factors === "object" ? s.material_waste_factors : {};
      const entries = Object.entries(mwf).filter(([, v]) => v && typeof v === "object" && v.waste_pct != null);
      matBadgesEl.innerHTML = entries.length
        ? entries.map(([k, v]) => `<span class="badge" title="${esc(k)}: ${Number(v.samples || 0)}×">${esc(k)}: ${Number(v.waste_pct).toFixed(2)}%</span>`).join("")
        : `<span class="muted-line" style="font-size:0.75rem">${isPlLang() ? "Per materiał: czeka na próbki" : "Per-material: waiting for samples"}</span>`;
    }
    if ($("#lbl-waste-cal-status")) {
      const calN = Number(s.waste_calibration_samples || 0);
      const lastD = Number(s.waste_last_drift_g || 0);
      $("#lbl-waste-cal-status").textContent = calN > 0
        ? (isPlLang()
          ? `${calN} kalibracji (ostatni dryft: ${lastD >= 0 ? "+" : ""}${lastD.toFixed(1)} g)`
          : `${calN} weigh calibration${calN === 1 ? "" : "s"} (last drift: ${lastD >= 0 ? "+" : ""}${lastD.toFixed(1)} g)`)
        : (isPlLang() ? "Czeka na ważenie (≥150 g)" : "Waiting for weigh-in (≥150 g)");
    }
    if ($("#sel-currency")) $("#sel-currency").value = (s.currency || "PLN").toUpperCase();
    if ($("#sel-csv-delimiter")) $("#sel-csv-delimiter").value = s.csv_delimiter || ";";
    if ($("#chk-auto-clear-plate")) $("#chk-auto-clear-plate").checked = Boolean(s.auto_clear_finished_after_cooldown);
    if ($("#chk-blink-led-finish")) $("#chk-blink-led-finish").checked = Boolean(s.blink_led_on_finish);
    if ($("#chk-active-fan-bed-cool")) $("#chk-active-fan-bed-cool").checked = Boolean(s.active_fan_until_bed_cooled);
    if ($("#chk-disable-ams-auto-unload")) $("#chk-disable-ams-auto-unload").checked = Boolean(s.disable_ams_auto_unload);
    if ($("#inp-workshop-bed-cool-temp")) $("#inp-workshop-bed-cool-temp").value = Math.round(Number(s.bed_cooled_temp_c ?? 35));
    $("#chk-finish-photo").checked = s.auto_finish_photo;
    if ($("#chk-watch-downloads")) $("#chk-watch-downloads").checked = Boolean(s.watch_windows_downloads);
    if ($("#chk-auto-open-studio")) $("#chk-auto-open-studio").checked = Boolean(s.auto_open_caught_in_studio);
    if ($("#chk-inject-spools")) $("#chk-inject-spools").checked = Boolean(s.studio_inject_ams_spools);
    $("#inp-sync-interval").value = data.cloud.cloud_sync_interval_sec;
    $("#chk-cloud-sync").checked = data.cloud.cloud_sync_enabled;
    $("#chk-auto-rfid").checked = s.auto_create_rfid_spools;
    if ($("#chk-start-with-windows")) $("#chk-start-with-windows").checked = s.start_with_windows !== false;
    if ($("#chk-close-to-tray")) $("#chk-close-to-tray").checked = s.close_to_tray !== false;
    if ($("#chk-search-bilingual")) $("#chk-search-bilingual").checked = s.search_bilingual_enabled !== false;
    if ($("#sel-search-default-sort")) $("#sel-search-default-sort").value = s.search_default_sort || "smart";
    if ($("#inp-thingiverse-token")) {
      $("#inp-thingiverse-token").placeholder = s.thingiverse_token_set
        ? (isPlLang() ? "✓ Zapisany token (zostaw puste aby zachować)" : "✓ Saved token (leave blank to keep)")
        : "Optional bearer token";
    }
    if ($("#sel-ui-theme")) $("#sel-ui-theme").value = (s.ui_theme || "dark").toLowerCase();
    if ($("#sel-settings-theme-quick")) $("#sel-settings-theme-quick").value = (s.ui_theme || "dark").toLowerCase();
    if ($("#sel-settings-lang-quick")) $("#sel-settings-lang-quick").value = (s.language || localStorage.getItem("bs_lang") || "en").toLowerCase();
    if ($("#sel-ui-density")) $("#sel-ui-density").value = (s.ui_density || "comfortable").toLowerCase();
    if ($("#sel-ui-experience-mode")) $("#sel-ui-experience-mode").value = (s.ui_experience_mode || "clean").toLowerCase();
    if ($("#sel-temp-unit")) $("#sel-temp-unit").value = (s.temp_unit || "C").toUpperCase();
    if ($("#inp-pei-wash-interval")) $("#inp-pei-wash-interval").value = s.pei_wash_interval_prints ?? 15;
    if ($("#inp-auto-archive-empty")) $("#inp-auto-archive-empty").value = s.auto_archive_empty_g ?? 0;
    if ($("#inp-def-spool-tare")) $("#inp-def-spool-tare").value = s.default_spool_tare_g ?? 250;
    if ($("#inp-def-fil-diam")) $("#inp-def-fil-diam").value = s.default_filament_diameter_mm ?? 1.75;
    if ($("#inp-quote-def-margin")) $("#inp-quote-def-margin").value = s.quote_default_margin_pct ?? 30;
    if ($("#inp-quote-def-vat")) $("#inp-quote-def-vat").value = s.quote_default_vat_pct ?? 23;
    if ($("#inp-quote-def-waste")) $("#inp-quote-def-waste").value = s.quote_default_waste_pct ?? 10;
    if ($("#inp-quote-def-risk")) $("#inp-quote-def-risk").value = s.quote_default_risk_pct ?? 5;
  }
  if (activeFormId !== "form-studio-autosync") {
    syncStudioAutoSyncUI(s);
    if ($("#chk-export-all-slicers")) $("#chk-export-all-slicers").checked = s.export_all_slicers !== false;
  }
  if (activeFormId !== "form-ai-guard") {
    $("#chk-ai-enabled").checked = s.ai_guard_enabled;
    $("#chk-ai-autolight").checked = s.ai_guard_auto_light;
    $("#chk-ai-autopause").checked = s.ai_guard_auto_pause;
    $("#inp-ai-interval").value = s.ai_guard_interval_sec;
    $("#inp-ai-sens").value = s.ai_guard_sensitivity;
  }
  if (activeFormId !== "form-smart-plug") {
    $("#chk-plug-enabled").checked = s.smart_plug_enabled;
    if ($("#chk-smart-plug-auto-off")) $("#chk-smart-plug-auto-off").checked = Boolean(s.smart_plug_auto_off_night);
    $("#sel-plug-type").value = s.smart_plug_type || "shelly";
    $("#inp-plug-ip").value = s.smart_plug_ip || "";
    $("#inp-plug-user").value = s.smart_plug_user || "";
    $("#inp-plug-devid").value = s.smart_plug_device_id || "";
    if ($("#inp-plug-off-nozzle")) $("#inp-plug-off-nozzle").value = Math.round(Number(s.smart_plug_off_nozzle_c ?? 50));
  }
  if (activeFormId !== "form-notifications") {
    $("#chk-notif-win").checked = s.notify_windows_toast;
    $("#chk-notif-browser").checked = s.notify_browser;
    $("#chk-notif-sound").checked = s.notify_sound;
    $("#chk-notif-finish").checked = s.notify_print_finish;
    $("#chk-notif-failed").checked = s.notify_print_failed;
    $("#chk-notif-stages").checked = s.notify_stage_changes;
    $("#chk-notif-milestones").checked = s.notify_progress_milestones;
    $("#chk-notif-bed").checked = s.notify_bed_cooled;
    $("#chk-notif-drying").checked = s.notify_drying_reminder;
    if ($("#chk-notif-low-spool")) $("#chk-notif-low-spool").checked = s.notify_low_spool !== false;
    if ($("#chk-notif-maint")) $("#chk-notif-maint").checked = s.notify_maintenance_due !== false;
    if ($("#chk-notif-ams-hum")) $("#chk-notif-ams-hum").checked = s.notify_ams_humidity !== false;
    if ($("#chk-notif-printer-offline")) $("#chk-notif-printer-offline").checked = s.notify_printer_offline !== false;
    if ($("#chk-notif-printer-online")) $("#chk-notif-printer-online").checked = s.notify_printer_online !== false;
    $("#inp-bed-cooled-temp").value = s.bed_cooled_temp_c;
    if ($("#inp-dry-days-pa-tpu")) $("#inp-dry-days-pa-tpu").value = s.dry_days_pa_tpu ?? 3;
    $("#inp-dry-days-petg").value = s.dry_days_petg_abs ?? s.dry_days_petg_tpu ?? 7;
    $("#inp-dry-days-pla").value = s.dry_days_pla;
    if ($("#inp-maint-warn-h")) $("#inp-maint-warn-h").value = s.maintenance_warn_before_hours ?? 5;
    if ($("#inp-ams-hum-pct")) $("#inp-ams-hum-pct").value = s.ams_humidity_alert_pct ?? 35;
    if ($("#chk-quiet-hours")) $("#chk-quiet-hours").checked = Boolean(s.quiet_hours_enabled);
    if ($("#inp-quiet-start")) $("#inp-quiet-start").value = s.quiet_hours_start || "22:00";
    if ($("#inp-quiet-end")) $("#inp-quiet-end").value = s.quiet_hours_end || "07:00";
    $("#inp-ntfy-topic").value = s.ntfy_topic || "";
    $("#inp-discord-webhook").value = s.discord_webhook_url || "";
  }
  if (document.activeElement?.id !== "inp-reorder-lead-days") {
    if ($("#chk-gamification-enabled")) $("#chk-gamification-enabled").checked = s.gamification_enabled !== false;
    if ($("#inp-reorder-lead-days")) $("#inp-reorder-lead-days").value = String(s.reorder_lead_days ?? 5);
  }
}

function fmtShortDayMonth(isoDate) {
  if (!isoDate) return "—";
  const parts = String(isoDate).slice(0, 10).split("-");
  if (parts.length === 3) return `${parts[2]}.${parts[1]}`;
  return String(isoDate).slice(0, 10);
}

// ---- My filament shopping list (persistent; refill vs with spool, quantity, from spools or the colour catalog) ----
window.addSpoolToShopping = async (spoolId, qty = 1, forceRefill = null) => {
  const sp = [...(state.dashboard?.spools || []), ...(state._archivedCache || [])].find((s) => Number(s.id) === Number(spoolId));
  if (!sp) return;
  const safeQty = Math.max(1, Math.min(99, Math.round(Number(qty) || 1)));
  const isRef = forceRefill === null || forceRefill === undefined ? Boolean(sp.is_refill) : Boolean(forceRefill);
  try {
    await api("/api/shopping-list", {
      method: "POST",
      body: JSON.stringify({
        brand: sp.brand || "Bambu Lab",
        material: sp.material || "PLA",
        subtype: sp.subtype || "",
        color_name: sp.color_name || "",
        color_hex: sp.hex || "#FFFFFF",
        is_refill: isRef,
        qty: safeQty,
        refill_qty: isRef ? safeQty : 0,
        spool_qty: isRef ? 0 : safeQty,
        label_weight: Number(sp.label_weight) || 1000,
        source_spool_id: Number(sp.id),
      }),
    });
    const pl = isPlLang();
    toast(
      pl
        ? `🛒 Dodano ${safeQty}× (${isRef ? "♻️ Refill" : "🧵 Ze szpulą"}) do listy`
        : `🛒 Added ${safeQty}× (${isRef ? "♻️ Refill" : "🧵 With spool"}) to list`,
    );
    loadShoppingList();
  } catch (err) {
    toast(`⚠️ ${err?.message || "Failed to add item"}`, "error");
  }
};

function isLightHexColor(hex) {
  const clean = String(hex || "").replace("#", "").trim();
  if (!/^[0-9a-fA-F]{6}$/.test(clean)) return false;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return (0.299 * r + 0.587 * g + 0.114 * b) > 215;
}

function colorDotRingClass(hex) {
  if (isDarkHexColor(hex)) return " dark-ring";
  if (isLightHexColor(hex)) return " light-ring";
  return "";
}

async function loadShoppingList(manual = false) {
  const reqSeq = (state._shopReqSeq = (state._shopReqSeq || 0) + 1);
  try {
    const fresh = await api("/api/shopping-list");
    if (reqSeq !== state._shopReqSeq) return;
    state.shopping = fresh;
    state._shopLoadedAt = Date.now();
    if (manual) toast(isPlLang() ? "🔄 Lista zakupów zsynchronizowana" : "🔄 Shopping list synced");
  } catch (_) {
    if (reqSeq !== state._shopReqSeq) return;
    state.shopping = state.shopping || { items: [], suggestions: [] };
  }
  renderMyShoppingList();
}

function shopSplitOf(it) {
  const qty = Math.max(1, Math.min(99, Math.round(Number(it?.qty || 1))));
  const refillQty =
    it?.refill_qty !== undefined && it?.refill_qty !== null
      ? Math.max(0, Math.min(qty, Math.round(Number(it.refill_qty) || 0)))
      : it?.is_refill
      ? qty
      : 0;
  const spoolQty = Math.max(0, qty - refillQty);
  return { qty, refillQty, spoolQty };
}
function shopSplitText(it, pl) {
  const { qty, refillQty, spoolQty } = shopSplitOf(it);
  if (refillQty > 0 && spoolQty > 0) {
    return pl ? `${refillQty}× refill + ${spoolQty}× ze szpulą` : `${refillQty}× refill + ${spoolQty}× with spool`;
  }
  if (refillQty >= qty) return `${qty}× refill`;
  return pl ? `${qty}× ze szpulą` : `${qty}× with spool`;
}
window.shopUpdateAddTotal = () => {
  const pl = isPlLang();
  const rq = Math.max(0, Math.min(99, Math.floor(Number($("#shop-add-refill-qty")?.value) || 0)));
  const sq = Math.max(0, Math.min(99, Math.floor(Number($("#shop-add-spool-qty")?.value) || 0)));
  const tot = rq + sq;
  const el = $("#shop-add-total-lbl");
  if (el) el.textContent = pl ? `Razem: ${tot}×` : `Total: ${tot}×`;
};
window.shopAdjustSplit = async (id, field, delta) => {
  const it = (state.shopping?.items || []).find((x) => Number(x.id) === Number(id));
  if (!it) return;
  const cur = shopSplitOf(it);
  let nextRefill = cur.refillQty;
  let nextSpool = cur.spoolQty;
  if (field === "refill") {
    nextRefill = Math.max(0, Math.min(99, nextRefill + Math.round(Number(delta || 0))));
  } else if (field === "spool") {
    nextSpool = Math.max(0, Math.min(99, nextSpool + Math.round(Number(delta || 0))));
  }
  if (nextRefill + nextSpool <= 0 || nextRefill + nextSpool > 99) return;
  const nextQty = nextRefill + nextSpool;
  await shopPatch(id, {
    qty: nextQty,
    refill_qty: nextRefill,
    spool_qty: nextSpool,
    is_refill: nextRefill > 0 && nextSpool === 0,
  });
};
window.shopPatch = async (id, patch) => {
  const numId = Number(id);
  const it = (state.shopping?.items || []).find((x) => Number(x.id) === numId);
  // Optimistic local update so rapid + / - clicks never read stale state
  if (it) {
    Object.assign(it, patch);
    renderMyShoppingList();
  }
  state._shopPatchChains = state._shopPatchChains || {};
  const prev = state._shopPatchChains[numId] || Promise.resolve();
  const next = prev.then(async () => {
    try {
      const updated = await api(`/api/shopping-list/${numId}`, { method: "PATCH", body: JSON.stringify(patch) });
      const curItem = (state.shopping?.items || []).find((x) => Number(x.id) === numId);
      if (curItem && updated && typeof updated === "object") {
        Object.assign(curItem, updated);
      }
      if (state._shopPatchChains[numId] === next) {
        loadShoppingList();
      }
    } catch (err) {
      toast(`⚠️ ${err?.message || "Shopping update failed"}`, "error");
      loadShoppingList();
    }
  });
  state._shopPatchChains[numId] = next;
  return next;
};
window.shopDelete = async (id) => {
  try {
    await api(`/api/shopping-list/${Number(id)}`, { method: "DELETE" });
    loadShoppingList();
  } catch (err) {
    toast(`⚠️ ${err?.message || "Delete failed"}`, "error");
  }
};
window.shopBought = async (id) => {
  if (state._shopBusy) return;
  const pl = isPlLang();
  const it = (state.shopping?.items || []).find((x) => Number(x.id) === Number(id));
  if (!it) return;
  const { qty, refillQty, spoolQty } = shopSplitOf(it);
  const splitTxt = shopSplitText(it, pl);
  const toStock = confirm(
    pl
      ? `Kupione: ${qty}× ${it.material} ${it.subtype} ${it.color_name} (${splitTxt}).\n\nOK = od razu dodaj do magazynu (${splitTxt})\nAnuluj = tylko odhacz na liście`
      : `Bought: ${qty}× ${it.material} ${it.subtype} ${it.color_name} (${splitTxt}).\n\nOK = add to inventory now (${splitTxt})\nCancel = just tick it off`,
  );
  state._shopBusy = true;
  try {
    if (toStock) {
      const r = await api(`/api/shopping-list/${Number(id)}/to-stock`, { method: "POST" });
      const rAdded = Number(r.refill_added ?? refillQty);
      const sAdded = Number(r.with_spool_added ?? spoolQty);
      const detail =
        rAdded > 0 && sAdded > 0
          ? pl
            ? `${rAdded}× refill + ${sAdded}× ze szpulą`
            : `${rAdded}× refill + ${sAdded}× with spool`
          : rAdded > 0
          ? `${rAdded}× refill`
          : pl
          ? `${sAdded}× ze szpulą`
          : `${sAdded}× with spool`;
      toast(pl ? `📦 Dodano do magazynu: ${detail}` : `📦 Added to stock: ${detail}`);
      loadDashboard();
    } else {
      await api(`/api/shopping-list/${Number(id)}`, { method: "PATCH", body: JSON.stringify({ bought: true }) });
    }
    loadShoppingList();
  } catch (err) {
    toast(`⚠️ ${err?.message || "Shopping update failed"}`, "error");
  } finally {
    state._shopBusy = false;
  }
};
window.shopCopy = async () => {
  const pl = isPlLang();
  const items = (state.shopping?.items || []).filter((x) => !x.bought);
  let sumRefill = 0;
  let sumSpool = 0;
  const lines = items.map((it) => {
    const { qty, refillQty, spoolQty } = shopSplitOf(it);
    sumRefill += refillQty;
    sumSpool += spoolQty;
    return `• ${qty}× ${it.brand} ${it.material} ${it.subtype} ${it.color_name} — ${shopSplitText(it, pl)}`.replace(/\s+/g, " ");
  });
  const total = sumRefill + sumSpool;
  const footer = pl
    ? `\nRazem: ${total}× (🧵 ${sumSpool} ze szpulą, ♻️ ${sumRefill} refill)`
    : `\nTotal: ${total}× (🧵 ${sumSpool} with spool, ♻️ ${sumRefill} refill)`;
  const txt = `${lines.join("\n")}${items.length ? footer : ""}`;
  try {
    await navigator.clipboard.writeText(txt);
    toast(pl ? "📋 Lista skopiowana" : "📋 List copied");
  } catch (_) {
    prompt(pl ? "Skopiuj listę:" : "Copy the list:", txt);
  }
};
const PC_CATALOG_CATEGORIES = [
  { id: "all", pl: "Wszystkie", en: "All", icon: "🎨" },
  { id: "pla_matte", pl: "PLA Matte", en: "PLA Matte", icon: "✨" },
  { id: "pla_basic", pl: "PLA / PLA+", en: "PLA / PLA+", icon: "🟢" },
  { id: "pla_silk", pl: "PLA Silk", en: "PLA Silk", icon: "🪩" },
  { id: "pla_special", pl: "PLA Specjalny", en: "PLA Special", icon: "🪨" },
  { id: "petg", pl: "PETG", en: "PETG", icon: "💧" },
  { id: "abs_asa", pl: "ABS / ASA", en: "ABS / ASA", icon: "🔥" },
  { id: "tpu", pl: "TPU", en: "TPU", icon: "🛞" },
  { id: "engineering", pl: "Techniczne", en: "Engineering", icon: "⚙️" },
];

const PC_CATALOG_HUES = [
  { id: "all", pl: "Wszystkie", en: "All", dot: "" },
  { id: "neutral", pl: "Czerń/Biel/Szary", en: "Neutrals", dot: "linear-gradient(135deg,#111 50%,#f8fafc 50%)" },
  { id: "red", pl: "Czerwień/Róż", en: "Red / Pink", dot: "#dc2626" },
  { id: "orange", pl: "Pomarańcz/Żółty", en: "Orange / Yellow", dot: "#f59e0b" },
  { id: "green", pl: "Zieleń", en: "Green", dot: "#16a34a" },
  { id: "blue", pl: "Niebieski/Turkus", en: "Blue / Cyan", dot: "#2563eb" },
  { id: "purple", pl: "Fiolet", en: "Purple", dot: "#7c3aed" },
  { id: "earth", pl: "Brąz/Ziemia", en: "Earth / Wood", dot: "#92400e" },
];

function classifyCatalogMaterial(matName) {
  const s = String(matName || "").toLowerCase();
  if (/(matte|\bmatt\b|polyterra)/.test(s)) return "pla_matte";
  if (/(silk|magicpla)/.test(s)) return "pla_silk";
  if (/(petg|pet-g)/.test(s)) return "petg";
  if (/(tpu|flex)/.test(s)) return "tpu";
  if (/(\babs\b|\babs\+|\basa\b)/.test(s)) return "abs_asa";
  if (/(paht|pa6|\bpa-cf|\bpc\b|pc blend|support|pva|bvoh|hips|pctg)/.test(s)) return "engineering";
  if (/(metal|marble|sparkle|galaxy|glow|wood|pla-cf|aero|tough)/.test(s)) return "pla_special";
  return "pla_basic";
}

function parseCatalogMaterialLine(matName) {
  const raw = String(matName || "").trim();
  if (!raw) return { material: "PLA", subtype: "" };
  const rules = [
    [/\bPLA-CF\b/i, "PLA-CF"],
    [/\bPETG-CF\b/i, "PETG-CF"],
    [/\bPAHT-CF\b/i, "PAHT-CF"],
    [/\bPA6-CF\b/i, "PA6-CF"],
    [/\bPA-CF\b/i, "PA-CF"],
    [/\bPLA\+/i, "PLA+"],
    [/\bABS\+/i, "ABS+"],
    [/\bPET-?G\b/i, "PETG"],
    [/\bTPU(?:\s*\d+A)?/i, "TPU"],
    [/\bASA\b/i, "ASA"],
    [/\bABS\b/i, "ABS"],
    [/\bPC\b/i, "PC"],
    [/\bSupport\b/i, "Support"],
    [/\b(CR-?Silk|FiberSilk)\b/i, "PLA"],
    [/ePLA|ecoPLA|magicPLA|\bPLA\b/i, "PLA"],
  ];
  for (const [rx, base] of rules) {
    const m = raw.match(rx);
    if (m) {
      let rest = raw.replace(m[0], " ").replace(/[-_]+/g, " ").replace(/\s+/g, " ").trim();
      if (base === "TPU" && /\d+A/i.test(m[0])) {
        const shore = m[0].match(/\d+A/i)[0].toUpperCase();
        rest = `${shore}${rest ? " " + rest : ""}`;
      }
      if (base === "PLA" && /^(CR-?Silk|FiberSilk)$/i.test(m[0])) {
        rest = `${m[0]}${rest ? " " + rest : ""}`.trim();
      } else if (base === "PLA" && /ePLA|ecoPLA|magicPLA/i.test(m[0])) {
        const prefix = m[0].replace(/PLA/i, "").trim();
        if (prefix) rest = `${prefix}${rest ? " " + rest : ""}`;
      }
      if (base === "Support") rest = rest.replace(/^for\s+/i, "").trim();
      return { material: base, subtype: rest };
    }
  }
  const [first, ...sub] = raw.split(/\s+/);
  return { material: first || "PLA", subtype: sub.join(" ") };
}

function classifyHexHueFamily(hexStr) {
  const clean = String(hexStr || "").replace(/^#/, "").trim();
  if (clean.length < 6) return "neutral";
  const r = parseInt(clean.slice(0, 2), 16) / 255;
  const g = parseInt(clean.slice(2, 4), 16) / 255;
  const b = parseInt(clean.slice(4, 6), 16) / 255;
  if ([r, g, b].some((v) => Number.isNaN(v))) return "neutral";
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const d = max - min;
  const l = (max + min) / 2;
  const s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
  if (l < 0.13 || l > 0.92 || s < 0.13) return "neutral";
  let h = 0;
  if (d !== 0) {
    if (max === r) h = ((g - b) / d) % 6;
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h = Math.round(h * 60);
    if (h < 0) h += 360;
  }
  if (h >= 12 && h <= 46 && (l < 0.48 || (s < 0.56 && l < 0.78))) return "earth";
  if (h >= 330 || h < 15) return "red";
  if (h >= 15 && h < 64) return "orange";
  if (h >= 64 && h < 168) return "green";
  if (h >= 168 && h < 252) return "blue";
  return "purple";
}

function getPcCatalogState() {
  if (!state._shopCat) {
    state._shopCat = {
      category: "all",
      brand: "Bambu Lab",
      material: "PLA Basic",
      hue: "all",
      query: "",
      selected: null,
      weightG: 1000,
      note: "",
      customOpen: false,
    };
  }
  return state._shopCat;
}

function _buildPcShopCatalogStatusMaps() {
  const stockByExact = new Map();
  const stockByLoose = new Map();
  const spools = (state._lastSpools || state.dashboard?.spools || []).filter((s) => !s.archived);
  spools.forEach((sp) => {
    const rem = Math.max(0, Number(sp.remaining_g ?? Number(sp.label_weight || 1000) - Number(sp.weight_used || 0)));
    const exactK = [sp.brand, sp.material, sp.subtype, sp.color_name].map((v) => String(v || "").trim().toLowerCase()).join("|");
    const looseK = [sp.brand, sp.material, sp.color_name].map((v) => String(v || "").trim().toLowerCase()).join("|");
    stockByExact.set(exactK, (stockByExact.get(exactK) || 0) + rem);
    stockByLoose.set(looseK, (stockByLoose.get(looseK) || 0) + rem);
  });
  const cartByExact = new Map();
  const cartByLoose = new Map();
  (state.shopping?.items || [])
    .filter((x) => !x.bought)
    .forEach((it) => {
      const sp = shopSplitOf(it);
      const exactK = [it.brand, it.material, it.subtype, it.color_name].map((v) => String(v || "").trim().toLowerCase()).join("|");
      const looseK = [it.brand, it.material, it.color_name].map((v) => String(v || "").trim().toLowerCase()).join("|");
      cartByExact.set(exactK, (cartByExact.get(exactK) || 0) + sp.qty);
      cartByLoose.set(looseK, (cartByLoose.get(looseK) || 0) + sp.qty);
    });
  return { stockByExact, stockByLoose, cartByExact, cartByLoose };
}

function _lookupPcCatalogItemStatus(c, maps) {
  const parsed = parseCatalogMaterialLine(c.material);
  const exactK = [c.manufacturer, parsed.material, parsed.subtype, c.color_name].map((v) => String(v || "").trim().toLowerCase()).join("|");
  const looseK = [c.manufacturer, parsed.material, c.color_name].map((v) => String(v || "").trim().toLowerCase()).join("|");
  const stockG = maps.stockByExact.has(exactK) ? maps.stockByExact.get(exactK) : maps.stockByLoose.get(looseK);
  const cartQty = maps.cartByExact.has(exactK) ? maps.cartByExact.get(exactK) : maps.cartByLoose.get(looseK);
  return { stockG: stockG !== undefined ? Math.round(stockG) : null, cartQty: cartQty || 0 };
}

function _sortPcMaterialLines(mats) {
  const prio = [
    "PLA Basic",
    "PLA Matte",
    "PolyTerra PLA Matte",
    "ePLA-Matte",
    "Matte PLA",
    "PLA Matt",
    "CR-PLA Matte",
    "ecoPLA Matt",
    "PLA+",
    "Rapid PLA+",
    "Hyper PLA",
    "PLA Starter",
    "PLA Premium",
    "Easy PLA",
    "PLA Silk",
    "PETG HF",
    "PETG Basic",
    "PETG",
    "ABS",
    "ASA",
    "TPU 95A HF",
  ];
  return [...new Set(mats)].sort((a, b) => {
    const ia = prio.indexOf(a);
    const ib = prio.indexOf(b);
    if (ia !== -1 || ib !== -1) return (ia === -1 ? 999 : ia) - (ib === -1 ? 999 : ib);
    return a.localeCompare(b);
  });
}

window.shopSetCatalogCategory = (catId) => {
  const cs = getPcCatalogState();
  cs.category = catId || "all";
  cs.hue = "all";
  shopRefreshCatalogBrowser("category");
};

window.shopSetCatalogBrand = (brandVal) => {
  const cs = getPcCatalogState();
  cs.brand = brandVal || "__ALL__";
  cs.hue = "all";
  shopRefreshCatalogBrowser("brand");
};

window.shopSetCatalogMaterial = (matVal) => {
  const cs = getPcCatalogState();
  cs.material = matVal || "__ALL__";
  cs.hue = "all";
  shopRefreshCatalogBrowser("material");
};

window.shopSetCatalogHue = (hueId) => {
  const cs = getPcCatalogState();
  cs.hue = hueId || "all";
  shopRenderColorGrid();
};

window.shopStepAddQty = (which, delta) => {
  const id = which === "refill" ? "#shop-add-refill-qty" : "#shop-add-spool-qty";
  const inp = $(id);
  if (!inp) return;
  const cur = Math.max(0, Math.min(99, Math.floor(Number(inp.value) || 0)));
  inp.value = String(Math.max(0, Math.min(99, cur + Number(delta || 0))));
  shopUpdateAddTotal();
};

window.shopAddFromCatalog = async () => {
  if (state._shopBusy) return;
  const pl = isPlLang();
  const cs = getPcCatalogState();
  const selItem = cs.selected;
  const colorSel = $("#shop-add-color");
  const opt = colorSel?.selectedOptions?.[0];
  const brand = selItem?.manufacturer || $("#shop-add-brand")?.value;
  const mat = selItem?.material || $("#shop-add-material")?.value;
  const colorName = selItem?.color_name || opt?.value || "";
  const colorHex = selItem?.hex_color || opt?.dataset?.hex || "#FFFFFF";
  if (!brand || brand === "__ALL__" || !mat || mat === "__ALL__" || !colorName) {
    return toast(pl ? "Wybierz producenta, materiał i kolor" : "Pick a manufacturer, material and colour");
  }
  const refillQty = Math.max(0, Math.min(99, Math.floor(Number($("#shop-add-refill-qty")?.value) || 0)));
  const spoolQty = Math.max(0, Math.min(99, Math.floor(Number($("#shop-add-spool-qty")?.value) || 0)));
  const totalQty = refillQty + spoolQty;
  if (totalQty <= 0) return toast(pl ? "Podaj ilość (ze szpulą lub refill)" : "Enter a quantity (with spool or refill)");
  if (totalQty > 99) return toast(pl ? "Maksymalnie 99 sztuk na pozycję" : "Maximum 99 rolls per item");
  const weightG = Math.max(50, Math.min(10000, Number($("#shop-add-weight")?.value) || 1000));
  const note = String($("#shop-add-note")?.value || "").trim();
  const parsed = parseCatalogMaterialLine(mat);
  state._shopBusy = true;
  try {
    await api("/api/shopping-list", {
      method: "POST",
      body: JSON.stringify({
        brand,
        material: parsed.material,
        subtype: parsed.subtype,
        color_name: colorName,
        color_hex: colorHex,
        is_refill: refillQty > 0 && spoolQty === 0,
        qty: totalQty,
        refill_qty: refillQty,
        spool_qty: spoolQty,
        label_weight: weightG,
        note,
      }),
    });
    if ($("#shop-add-note")) $("#shop-add-note").value = "";
    toast(pl ? `🛒 Dodano: ${brand} ${mat} — ${colorName}` : `🛒 Added: ${brand} ${mat} — ${colorName}`);
    loadShoppingList();
  } catch (err) {
    toast(`⚠️ ${err?.message || "Failed to add item"}`, "error");
  } finally {
    state._shopBusy = false;
  }
};

window.shopAddCustomCatalogColor = async () => {
  if (state._shopBusy) return;
  const pl = isPlLang();
  const brand = String($("#shop-custom-brand")?.value || "").trim();
  const mat = String($("#shop-custom-mat")?.value || "").trim();
  const colorName = String($("#shop-custom-name")?.value || "").trim();
  const colorHex = String($("#shop-custom-hex")?.value || "#00AE42").trim().toUpperCase();
  const saveToCat = Boolean($("#shop-custom-save")?.checked);
  if (!brand || !mat || !colorName) {
    return toast(pl ? "Podaj producenta, rodzaj materiału i nazwę koloru" : "Enter manufacturer, material line and color name", "error");
  }
  const refillQty = Math.max(0, Math.min(99, Math.floor(Number($("#shop-add-refill-qty")?.value) || 0)));
  const spoolQty = Math.max(0, Math.min(99, Math.floor(Number($("#shop-add-spool-qty")?.value) || 0)));
  const totalQty = Math.max(1, refillQty + spoolQty);
  if (totalQty > 99) {
    return toast(pl ? "Łączna ilość (ze szpulą + refill) nie może przekroczyć 99" : "Total quantity (with spool + refill) cannot exceed 99", "error");
  }
  const weightG = Math.max(50, Math.min(10000, Number($("#shop-add-weight")?.value) || 1000));
  const parsed = parseCatalogMaterialLine(mat);
  state._shopBusy = true;
  try {
    if (saveToCat) {
      const res = await api("/api/catalogs/colors", {
        method: "POST",
        body: JSON.stringify({ manufacturer: brand, material: mat, color_name: colorName, hex_color: colorHex }),
      });
      if (res?.color && state.catalogs?.colors) {
        const key = `${brand.toLowerCase()}|${mat.toLowerCase()}|${colorName.toLowerCase()}`;
        const idx = state.catalogs.colors.findIndex((c) => `${c.manufacturer.toLowerCase()}|${c.material.toLowerCase()}|${c.color_name.toLowerCase()}` === key);
        if (idx >= 0) state.catalogs.colors[idx] = res.color;
        else state.catalogs.colors.push(res.color);
      }
    }
    await api("/api/shopping-list", {
      method: "POST",
      body: JSON.stringify({
        brand,
        material: parsed.material,
        subtype: parsed.subtype,
        color_name: colorName,
        color_hex: colorHex,
        is_refill: refillQty > 0 && spoolQty === 0,
        qty: totalQty,
        refill_qty: refillQty > 0 ? refillQty : 0,
        spool_qty: refillQty > 0 || spoolQty > 0 ? spoolQty : 1,
        label_weight: weightG,
      }),
    });
    if ($("#shop-custom-name")) $("#shop-custom-name").value = "";
    toast(pl ? `🎨 Dodano własny filament: ${brand} ${mat} — ${colorName}` : `🎨 Added custom filament: ${brand} ${mat} — ${colorName}`);
    loadShoppingList();
  } catch (err) {
    toast(`⚠️ ${err?.message || "Failed to add custom filament"}`, "error");
  } finally {
    state._shopBusy = false;
  }
};

window.shopRefreshCatalogBrowser = (trigger = "init") => {
  const allColors = state.catalogs?.colors || [];
  if (!allColors.length) return;
  const pl = isPlLang();
  const cs = getPcCatalogState();

  // 1. Category pills with live counts
  const catBar = $("#shop-cat-pills");
  if (catBar) {
    const catCounts = { all: allColors.length };
    allColors.forEach((c) => {
      const cat = classifyCatalogMaterial(c.material);
      catCounts[cat] = (catCounts[cat] || 0) + 1;
    });
    catBar.innerHTML = PC_CATALOG_CATEGORIES.filter((cat) => (catCounts[cat.id] || 0) > 0)
      .map(
        (cat) => `<button type="button" class="cat-pill${cs.category === cat.id ? " active" : ""}" onclick="shopSetCatalogCategory('${cat.id}')">${cat.icon} ${esc(pl ? cat.pl : cat.en)} <span class="cat-pill-cnt">${catCounts[cat.id] || 0}</span></button>`,
      )
      .join("");
  }

  // 2. Colors matching active category
  const inCategory = cs.category === "all" ? allColors : allColors.filter((c) => classifyCatalogMaterial(c.material) === cs.category);

  // 3. Brand selector (sorted with Bambu Lab first, filtered to brands having active category)
  const brandCounts = new Map();
  inCategory.forEach((c) => brandCounts.set(c.manufacturer, (brandCounts.get(c.manufacturer) || 0) + 1));
  const brands = [...brandCounts.keys()].sort((a, b) => (a === "Bambu Lab" ? -1 : b === "Bambu Lab" ? 1 : a.localeCompare(b)));
  if (cs.brand !== "__ALL__" && !brandCounts.has(cs.brand)) {
    cs.brand = brands[0] || "__ALL__";
  }
  const brandSel = $("#shop-add-brand");
  if (brandSel) {
    const allLbl = pl ? `🌐 Wszyscy producenci (${inCategory.length})` : `🌐 All manufacturers (${inCategory.length})`;
    brandSel.innerHTML =
      `<option value="__ALL__"${cs.brand === "__ALL__" ? " selected" : ""}>${esc(allLbl)}</option>` +
      brands.map((b) => `<option value="${esc(b)}"${b === cs.brand ? " selected" : ""}>${esc(b)} (${brandCounts.get(b)})</option>`).join("");
  }

  // 4. Material line chips & synced hidden/compact <select> for selected brand + category
  const inBrand = cs.brand === "__ALL__" ? inCategory : inCategory.filter((c) => c.manufacturer === cs.brand);
  const matCounts = new Map();
  inBrand.forEach((c) => matCounts.set(c.material, (matCounts.get(c.material) || 0) + 1));
  const mats = _sortPcMaterialLines([...matCounts.keys()]);
  if (cs.brand === "__ALL__") {
    if (cs.material !== "__ALL__" && !matCounts.has(cs.material)) cs.material = "__ALL__";
  } else if (!matCounts.has(cs.material)) {
    cs.material = mats[0] || "__ALL__";
  }
  const matSel = $("#shop-add-material");
  if (matSel) {
    const allMatOpt = cs.brand === "__ALL__" ? `<option value="__ALL__"${cs.material === "__ALL__" ? " selected" : ""}>${pl ? "Wszystkie rodzaje" : "All material lines"} (${inBrand.length})</option>` : "";
    matSel.innerHTML = allMatOpt + mats.map((m) => `<option value="${esc(m)}"${m === cs.material ? " selected" : ""}>${esc(m)} (${matCounts.get(m)})</option>`).join("");
  }
  const matPills = $("#shop-mat-pills");
  if (matPills) {
    const allPill =
      cs.brand === "__ALL__"
        ? `<button type="button" class="cat-pill${cs.material === "__ALL__" ? " active" : ""}" onclick="shopSetCatalogMaterial('__ALL__')">${pl ? "Wszystkie" : "All"} <span class="cat-pill-cnt">${inBrand.length}</span></button>`
        : "";
    matPills.innerHTML =
      allPill +
      mats
        .map(
          (m) => `<button type="button" class="cat-pill${cs.material === m ? " active" : ""}" data-mat="${esc(m)}" onclick="shopSetCatalogMaterial(this.dataset.mat)">${esc(m)} <span class="cat-pill-cnt">${matCounts.get(m)}</span></button>`,
        )
        .join("");
  }

  // 5. Material info & refill compatibility strip
  const infoStrip = $("#shop-cat-info-strip");
  if (infoStrip) {
    const sampleMat = cs.material !== "__ALL__" ? cs.material : mats[0] || "";
    const catKey = cs.category !== "all" ? cs.category : classifyCatalogMaterial(sampleMat);
    const meta = (state.catalogs?.material_meta || {})[catKey] || {};
    const bMeta = cs.brand !== "__ALL__" ? (state.catalogs?.brand_meta || {})[cs.brand.toLowerCase()] : null;
    const archReusable = Number(state.shopping?.summary?.archived_reusable_spools || 0);
    const extraEmpty = Math.max(0, Math.min(99, parseInt(state.dashboard?.settings?.extra_reusable_spools || "0", 10) || 0));
    const totalFreeShells = archReusable + extraEmpty;
    const hasRefill = bMeta
      ? Boolean(bMeta.has_refill && (!bMeta.refill_lines?.length || cs.material === "__ALL__" || bMeta.refill_lines.some((rl) => rl.toLowerCase() === String(cs.material).toLowerCase())))
      : cs.brand === "__ALL__";
    const tags = [];
    if (meta.nozzle_c) tags.push(`<span class="cat-info-tag">🌡️ ${esc(meta.nozzle_c)} / ${pl ? "Stół" : "Bed"} ${esc(meta.bed_c || "")}</span>`);
    if (meta.ams_ok === false) tags.push(`<span class="cat-info-tag warn">⚠️ ${pl ? "Zewn. szpula (bez AMS)" : "External spool (no AMS)"}</span>`);
    else if (meta.ams_ok === true) tags.push(`<span class="cat-info-tag ok">✅ AMS / AMS Lite</span>`);
    if (cs.brand !== "__ALL__") {
      if (hasRefill) {
        tags.push(`<span class="cat-info-tag ok">♻️ ${pl ? "Dostępny jako Refill" : "Refill available"}</span>`);
      } else {
        tags.push(`<span class="cat-info-tag">🧵 ${pl ? "Zwykle ze szpulą" : "Usually with spool"}</span>`);
      }
      if (bMeta?.default_tare_g) {
        tags.push(`<span class="cat-info-tag">⚖️ ${pl ? "Tara" : "Tare"} ~${Math.round(bMeta.default_tare_g)}g</span>`);
      }
    }
    if (totalFreeShells > 0 && hasRefill) {
      tags.push(`<span class="cat-info-tag ok">📦 ${pl ? `Masz ${totalFreeShells} wolnych pustych szpul pod Refill!` : `${totalFreeShells} free empty spool(s) ready for Refill!`}</span>`);
    }
    infoStrip.innerHTML = tags.join("");
    infoStrip.classList.toggle("hidden", !tags.length);
  }

  // 6. Populate hidden color select for legacy compatibility + render hue filter & swatch grid
  const activePool = cs.material === "__ALL__" ? inBrand : inBrand.filter((c) => c.material === cs.material);
  state._shopCatActivePool = activePool;
  const colSel = $("#shop-add-color");
  if (colSel) {
    colSel.innerHTML = activePool
      .map(
        (c, idx) => `<option value="${esc(c.color_name)}" data-idx="${idx}" data-hex="${esc(c.hex_color)}" data-brand="${esc(c.manufacturer)}" data-mat="${esc(c.material)}">${esc(c.color_name)}</option>`,
      )
      .join("");
  }
  if (trigger === "brand" || trigger === "material" || trigger === "category") {
    if ($("#shop-color-filter") && trigger !== "search") $("#shop-color-filter").value = "";
  }
  // Keep current selection if still in pool or matched by active global search filter
  const activeSearchQ = String($("#shop-color-filter")?.value || "").trim().toLowerCase();
  const stillInPool =
    cs.selected &&
    activePool.find(
      (c) =>
        c.manufacturer === cs.selected.manufacturer &&
        c.material === cs.selected.material &&
        c.color_name === cs.selected.color_name,
    );
  const keptGlobalSel =
    !stillInPool &&
    trigger === "render" &&
    activeSearchQ &&
    cs.selected &&
    allColors.find(
      (c) =>
        c.manufacturer === cs.selected.manufacturer &&
        c.material === cs.selected.material &&
        c.color_name === cs.selected.color_name,
    );
  cs.selected = stillInPool || keptGlobalSel || activePool[0] || null;
  if (colSel && cs.selected) {
    const idx = activePool.indexOf(cs.selected);
    if (idx >= 0) colSel.selectedIndex = idx;
  }
  shopColorSwatch();
  shopRenderColorGrid();
};

window.shopRenderColorGrid = () => {
  const grid = $("#shop-color-swatch-grid");
  if (!grid) return;
  const pl = isPlLang();
  const cs = getPcCatalogState();
  const q = String($("#shop-color-filter")?.value || "").trim().toLowerCase();
  const tokens = q ? q.split(/\s+/).filter(Boolean) : [];
  const allColors = state.catalogs?.colors || [];

  // When searching across "All manufacturers", or if query doesn't match current brand/mat, smoothly expand search
  let pool = state._shopCatActivePool || [];
  let expandedGlobal = false;
  if (tokens.length) {
    const localHits = pool.filter((c) => {
      const hay = `${c.manufacturer} ${c.material} ${c.color_name} ${c.hex_color}`.toLowerCase();
      return tokens.every((t) => hay.includes(t));
    });
    if (localHits.length) {
      pool = localHits;
    } else {
      pool = allColors.filter((c) => {
        const hay = `${c.manufacturer} ${c.material} ${c.color_name} ${c.hex_color}`.toLowerCase();
        return tokens.every((t) => hay.includes(t));
      });
      expandedGlobal = true;
    }
  }

  // Render hue family quick filter pills based on available colors in current pool
  const hueBar = $("#shop-cat-hue-bar");
  if (hueBar) {
    const hueCounts = { all: pool.length };
    pool.forEach((c) => {
      const hf = classifyHexHueFamily(c.hex_color);
      hueCounts[hf] = (hueCounts[hf] || 0) + 1;
    });
    if (cs.hue !== "all" && !hueCounts[cs.hue]) cs.hue = "all";
    hueBar.innerHTML = PC_CATALOG_HUES.filter((h) => h.id === "all" || (hueCounts[h.id] || 0) > 0)
      .map(
        (h) => `<button type="button" class="cat-hue-pill${cs.hue === h.id ? " active" : ""}" onclick="shopSetCatalogHue('${h.id}')">${h.dot ? `<span class="cat-hue-dot" style="background:${h.dot}"></span>` : ""}${esc(pl ? h.pl : h.en)} <span class="cat-pill-cnt">${hueCounts[h.id] || 0}</span></button>`,
      )
      .join("");
  }

  const visible = cs.hue === "all" ? pool : pool.filter((c) => classifyHexHueFamily(c.hex_color) === cs.hue);
  state._shopCatVisible = visible;
  if (!visible.length) {
    grid.innerHTML = `<div class="muted-line" style="grid-column:1/-1;padding:8px">${pl ? "Brak pasujących kolorów — możesz dodać własny kolor poniżej." : "No matching colors — you can add a custom color below."}</div>`;
    return;
  }

  const maps = _buildPcShopCatalogStatusMaps();
  const showMetaSub = expandedGlobal || cs.brand === "__ALL__" || cs.material === "__ALL__";
  const rawLowShop = Number(state.dashboard?.settings?.low_spool_threshold_g ?? 100);
  const lowThr = Math.max(0, Number.isFinite(rawLowShop) ? rawLowShop : 100);

  grid.innerHTML =
    (expandedGlobal
      ? `<div class="muted-line" style="grid-column:1/-1;font-size:0.72rem;padding:2px 4px">🌐 ${pl ? `Wyniki ze wszystkich producentów (${visible.length}):` : `Matches across all manufacturers (${visible.length}):`}</div>`
      : "") +
    visible
      .slice(0, 120)
      .map((c, idx) => {
        const hex = String(c.hex_color || "#888888").toUpperCase();
        const isSel =
          cs.selected &&
          cs.selected.manufacturer === c.manufacturer &&
          cs.selected.material === c.material &&
          cs.selected.color_name === c.color_name;
        const cat = classifyCatalogMaterial(c.material);
        const finishCls = cat === "pla_silk" ? " finish-silk" : cat === "pla_special" ? " finish-special" : "";
        const st = _lookupPcCatalogItemStatus(c, maps);
        const badges = [];
        if (st.stockG !== null) {
          const isLow = st.stockG <= lowThr;
          badges.push(`<span class="swatch-mini-badge ${isLow ? "low" : "stock"}" title="${pl ? "Zapas w Twoim magazynie" : "In your warehouse"}">${isLow ? "⚠️" : "📦"}${st.stockG}g</span>`);
        }
        if (st.cartQty > 0) {
          badges.push(`<span class="swatch-mini-badge cart" title="${pl ? "Już na liście zakupów" : "Already on shopping list"}">🛒${st.cartQty}×</span>`);
        }
        return `<button type="button" class="color-swatch-chip${isSel ? " selected" : ""}" onclick="shopPickCatalogIndex(${idx})" title="${esc(`${c.manufacturer} · ${c.material} — ${c.color_name} (${hex})`)}">
          <span class="color-swatch-dot${colorDotRingClass(hex)}${finishCls}" style="background:${esc(hex)}"></span>
          <span class="color-swatch-chip-body">
            <span class="color-swatch-chip-name">${esc(c.color_name)}</span>
            ${showMetaSub ? `<span class="color-swatch-chip-sub">${esc(c.manufacturer)} · ${esc(c.material)}</span>` : ""}
          </span>
          ${badges.length ? `<span class="color-swatch-badges">${badges.join("")}</span>` : ""}
        </button>`;
      })
      .join("");
};

window.shopPickCatalogIndex = (idx) => {
  const c = (state._shopCatVisible || [])[Number(idx)];
  if (!c) return;
  const cs = getPcCatalogState();
  cs.selected = c;
  const colSel = $("#shop-add-color");
  if (colSel) {
    const matchOpt = [...colSel.options].find((o) => o.value === c.color_name && o.dataset.brand === c.manufacturer && o.dataset.mat === c.material);
    if (matchOpt) colSel.value = matchOpt.value;
  }
  shopColorSwatch();
  shopRenderColorGrid();
};

window.shopPickColor = (colorName) => {
  const pool = state._shopCatVisible || state._shopCatActivePool || [];
  const idx = pool.findIndex((c) => c.color_name === colorName);
  if (idx >= 0) shopPickCatalogIndex(idx);
};

window.shopCatalogChanged = (level) => {
  const cs = getPcCatalogState();
  if (level === "brand") {
    cs.brand = $("#shop-add-brand")?.value || "Bambu Lab";
    shopRefreshCatalogBrowser("brand");
  } else {
    cs.material = $("#shop-add-material")?.value || "__ALL__";
    shopRefreshCatalogBrowser("material");
  }
};

window.shopColorSwatch = () => {
  const pl = isPlLang();
  const cs = getPcCatalogState();
  const sel = cs.selected;
  const hex = String(sel?.hex_color || "#888888").toUpperCase();
  const name = sel ? `${sel.manufacturer} · ${sel.material} — ${sel.color_name}` : "—";
  const sw = $("#shop-add-swatch");
  if (sw) {
    const cat = sel ? classifyCatalogMaterial(sel.material) : "";
    const finishCls = cat === "pla_silk" ? " finish-silk" : cat === "pla_special" ? " finish-special" : "";
    sw.style.background = hex;
    sw.className = `color-swatch-dot lg${colorDotRingClass(hex)}${finishCls}`;
  }
  if ($("#shop-add-color-label")) $("#shop-add-color-label").textContent = name;
  if ($("#shop-add-color-hex-lbl")) $("#shop-add-color-hex-lbl").textContent = hex;
  const stockEl = $("#shop-add-stock-pill");
  if (stockEl && sel) {
    const maps = _buildPcShopCatalogStatusMaps();
    const st = _lookupPcCatalogItemStatus(sel, maps);
    if (st.stockG !== null) {
      stockEl.textContent = pl ? `📦 W magazynie: ${st.stockG} g` : `📦 In stock: ${st.stockG} g`;
      stockEl.className = "swatch-mini-badge " + (st.stockG <= 150 ? "low" : "stock");
      stockEl.classList.remove("hidden");
    } else {
      stockEl.textContent = pl ? "Brak w magazynie" : "Not in stock";
      stockEl.className = "slot-tag";
      stockEl.classList.remove("hidden");
    }
  }
};
window.renderPcShopWarehouseRows = () => {
  const box = document.getElementById("pc-shop-warehouse-list");
  if (!box) return;
  const pl = isPlLang();
  const q = String($("#pc-shop-wh-search")?.value || "").trim().toLowerCase();
  const stockSpools = (state._lastSpools || state.dashboard?.spools || []).filter((s) => !s.archived);
  const openItems = (state.shopping?.items || []).filter((x) => !x.bought);
  const onListMap = new Map();
  openItems.forEach((it) => {
    const k = [it.brand, it.material, it.subtype, it.color_name].join("|").toLowerCase();
    onListMap.set(k, shopSplitOf(it));
  });
  const grouped = new Map();
  stockSpools.forEach((sp) => {
    const k = [sp.brand, sp.material, sp.subtype, sp.color_name].join("|").toLowerCase();
    const g = grouped.get(k) || {
      key: k,
      rep: sp,
      remG: 0,
      count: 0,
      refillCount: 0,
      spoolCount: 0,
    };
    g.remG += Math.max(0, Number(sp.remaining_g ?? Number(sp.label_weight || 1000) - Number(sp.weight_used || 0)));
    g.count += 1;
    if (sp.is_refill) g.refillCount += 1;
    else g.spoolCount += 1;
    grouped.set(k, g);
  });
  const rows = [...grouped.values()]
    .filter((g) => {
      if (!q) return true;
      const hay = `${g.rep.brand || ""} ${g.rep.material || ""} ${g.rep.subtype || ""} ${g.rep.color_name || ""}`.toLowerCase();
      return hay.includes(q);
    })
    .sort((a, b) => a.remG - b.remG);
  if (!rows.length) {
    box.innerHTML = `<div class="muted-line" style="padding:6px 0">${
      stockSpools.length
        ? pl
          ? "Brak pasujących filamentów w magazynie."
          : "No matching filaments in stock."
        : pl
        ? "Magazyn filamentów jest pusty."
        : "Your filament warehouse is empty."
    }</div>`;
    return;
  }
  const dot = (h) => `<span class="bd-dot${isDarkHexColor(h) ? " dark-spool-ring" : ""}" style="background:${esc(h || "#888")};width:13px;height:13px;flex-shrink:0"></span>`;
  box.innerHTML = rows
    .map((g) => {
      const sp = g.rep;
      const onList = onListMap.get(g.key);
      const onListTag = onList
        ? `<span class="slot-tag" style="background:rgba(16,185,129,.16);color:#6ee7b7">🛒 ${onList.qty}× (${onList.spoolQty}🧵+${onList.refillQty}♻️)</span>`
        : "";
      return `
      <div class="shopping-item-row" style="align-items:center;flex-wrap:wrap;gap:6px;padding:6px 8px">
        <div style="display:flex;align-items:center;gap:8px;min-width:180px;flex:1">
          ${dot(sp.hex)}
          <div style="min-width:0">
            <strong style="font-size:0.81rem">${esc(`${sp.brand} ${sp.material} ${sp.subtype} — ${sp.color_name}`.replace(/\s+/g, " "))}</strong>
            <div class="muted-line" style="font-size:0.73rem">${Math.round(g.remG)} g (${g.count}×: 🧵 ${g.spoolCount} / ♻️ ${g.refillCount}) ${onListTag}</div>
          </div>
        </div>
        <div class="btn-row" style="gap:4px">
          <button type="button" class="btn btn-ghost btn-sm" onclick="addSpoolToShopping(${Number(sp.id)}, 1, false)" title="${pl ? "Dodaj 1× ze szpulą" : "Add 1× with spool"}">+1 🧵 ${pl ? "Szpula" : "Spool"}</button>
          <button type="button" class="btn btn-ghost btn-sm" onclick="addSpoolToShopping(${Number(sp.id)}, 1, true)" title="${pl ? "Dodaj 1× jako Refill" : "Add 1× as Refill"}">+1 ♻️ Refill</button>
        </div>
      </div>`;
    })
    .join("");
};

async function renderMyShoppingList() {
  const card = document.getElementById("my-shopping-list-card");
  if (!card) return;
  const pl = isPlLang();
  const data = state.shopping || { items: [], suggestions: [] };
  const open = data.items.filter((x) => !x.bought);
  const done = data.items.filter((x) => x.bought);
  const summary = data.summary || {};
  const rolls = open.reduce((a, x) => a + shopSplitOf(x).qty, 0);
  const totalRefills = open.reduce((a, x) => a + shopSplitOf(x).refillQty, 0);
  const totalWithSpool = open.reduce((a, x) => a + shopSplitOf(x).spoolQty, 0);
  const stockSpools = state._lastSpools || state.dashboard?.spools || [];
  const stockRefills = Number(summary.stock_refills ?? stockSpools.filter((s) => s.is_refill).length);
  const stockWithSpool = Number(summary.stock_with_spool ?? stockSpools.filter((s) => !s.is_refill).length);
  const archivedReusable = Number(summary.archived_reusable_spools || 0);
  const dot = (h) => `<span class="bd-dot${isDarkHexColor(h) ? " dark-spool-ring" : ""}" style="background:${esc(h || "#888")};width:14px;height:14px;flex-shrink:0"></span>`;
  const row = (it) => {
    const { qty, refillQty, spoolQty } = shopSplitOf(it);
    const allSpool = spoolQty === qty && refillQty === 0;
    const allRefill = refillQty === qty && spoolQty === 0;
    const wtLbl = Number(it.label_weight) && Number(it.label_weight) !== 1000 ? ` • ${Math.round(Number(it.label_weight))}g` : "";
    return `
    <div class="shopping-item-row" style="align-items:center;flex-wrap:wrap;gap:8px${it.bought ? ";opacity:.5" : ""}">
      <div style="display:flex;align-items:center;gap:8px;min-width:190px;flex:1">${dot(it.hex)}
        <div style="min-width:0">
          <strong style="font-size:0.84rem">${esc(`${it.brand} ${it.material} ${it.subtype} — ${it.color_name}`.replace(/\s+/g, " "))}</strong>
          <div class="muted-line" style="font-size:0.74rem">${qty}× (${esc(shopSplitText(it, pl))})${wtLbl}${it.note ? ` • ${esc(it.note)}` : ""}</div>
        </div>
      </div>
      ${it.bought ? `<span class="slot-tag">✅ ${pl ? "kupione" : "bought"}</span><button class="btn btn-ghost btn-sm" onclick="shopDelete(${it.id})">🗑</button>` : `
      <div class="btn-row wrap" style="gap:6px;align-items:center">
        <div style="display:inline-flex;align-items:center;gap:3px;padding:2px 6px;border-radius:8px;border:1px solid ${spoolQty > 0 ? "rgba(59,130,246,.42)" : "rgba(148,163,184,.22)"};background:${spoolQty > 0 ? "rgba(59,130,246,.12)" : "transparent"}" title="${pl ? "Ile sztuk kupić na własnej szpuli" : "How many rolls to buy with a plastic spool"}">
          <span style="font-size:0.74rem;font-weight:700;color:${spoolQty > 0 ? "#93c5fd" : "var(--text-muted)"}">🧵 ${pl ? "Szpula" : "Spool"}</span>
          <button class="btn btn-ghost btn-sm" style="padding:1px 6px;min-height:24px" onclick="shopAdjustSplit(${it.id}, 'spool', -1)" ${spoolQty <= 0 || qty <= 1 ? "disabled" : ""}>−</button>
          <strong style="min-width:20px;text-align:center;font-size:0.82rem">${spoolQty}</strong>
          <button class="btn btn-ghost btn-sm" style="padding:1px 6px;min-height:24px" onclick="shopAdjustSplit(${it.id}, 'spool', 1)" ${qty >= 99 ? "disabled" : ""}>+</button>
        </div>
        <div style="display:inline-flex;align-items:center;gap:3px;padding:2px 6px;border-radius:8px;border:1px solid ${refillQty > 0 ? "rgba(16,185,129,.45)" : "rgba(148,163,184,.22)"};background:${refillQty > 0 ? "rgba(16,185,129,.12)" : "transparent"}" title="${pl ? "Ile sztuk kupić jako sam Refill (bez szpuli)" : "How many rolls to buy as filament-only Refill"}">
          <span style="font-size:0.74rem;font-weight:700;color:${refillQty > 0 ? "#6ee7b7" : "var(--text-muted)"}">♻️ Refill</span>
          <button class="btn btn-ghost btn-sm" style="padding:1px 6px;min-height:24px" onclick="shopAdjustSplit(${it.id}, 'refill', -1)" ${refillQty <= 0 || qty <= 1 ? "disabled" : ""}>−</button>
          <strong style="min-width:20px;text-align:center;font-size:0.82rem">${refillQty}</strong>
          <button class="btn btn-ghost btn-sm" style="padding:1px 6px;min-height:24px" onclick="shopAdjustSplit(${it.id}, 'refill', 1)" ${qty >= 99 ? "disabled" : ""}>+</button>
        </div>
        <button class="btn btn-sm ${allSpool ? "btn-secondary" : "btn-ghost"}" style="font-size:0.72rem;padding:3px 7px" onclick="shopPatch(${it.id}, {qty:${qty}, refill_qty:0, spool_qty:${qty}, is_refill:false})" title="${pl ? "Wszystkie sztuki ze szpulą" : "All rolls with spool"}">${pl ? "100% szpula" : "All spool"}</button>
        <button class="btn btn-sm ${allRefill ? "btn-secondary" : "btn-ghost"}" style="font-size:0.72rem;padding:3px 7px" onclick="shopPatch(${it.id}, {qty:${qty}, refill_qty:${qty}, spool_qty:0, is_refill:true})" title="${pl ? "Wszystkie sztuki jako Refill" : "All rolls as Refill"}">${pl ? "100% refill" : "All refill"}</button>
        ${safeUrl(it.store_url) ? `<a class="btn btn-ghost btn-sm" href="${safeUrl(it.store_url)}" target="_blank" rel="noopener noreferrer" title="${pl ? "Szukaj w sklepie" : "Search the store"}">🔗</a>` : ""}
        <button class="btn btn-secondary btn-sm" onclick="shopBought(${it.id})">✅ ${pl ? "Kupione" : "Bought"}</button>
        <button class="btn btn-ghost btn-sm" onclick="shopDelete(${it.id})">🗑</button>
      </div>`}
    </div>`;
  };
  const sugg = (data.suggestions || [])
    .map((sg) => `<button class="btn btn-ghost btn-sm" onclick="addSpoolToShopping(${Number(sg.source_spool_id)})">${dot(sg.hex)} ➕ ${esc(`${sg.material} ${sg.subtype} ${sg.color_name}`.replace(/\s+/g, " "))} <span class="muted-line" style="display:inline">(${Math.round(sg.remaining_g)} g)</span></button>`)
    .join("");
  await ensureCatalogsLoaded();
  const totalCatColors = (state.catalogs?.colors || []).length;
  const totalCatBrands = new Set((state.catalogs?.colors || []).map((c) => c.manufacturer)).size;
  const keep = {
    filter: $("#shop-color-filter")?.value || "",
    refillQty: $("#shop-add-refill-qty")?.value,
    spoolQty: $("#shop-add-spool-qty")?.value,
    weight: $("#shop-add-weight")?.value,
    note: $("#shop-add-note")?.value || "",
    open: card.querySelector("details.shop-add")?.open,
    whOpen: card.querySelector("details.shop-wh")?.open,
    bulkOpen: card.querySelector("details.shop-bulk-calc")?.open,
    whQuery: $("#pc-shop-wh-search")?.value || "",
    spoolPrice: $("#pc-bulk-spool-price")?.value,
    refillPrice: $("#pc-bulk-refill-price")?.value,
    bulkTier: $("#pc-bulk-tier")?.value,
    customPct: $("#pc-bulk-custom-pct")?.value,
  };
  const cur = String(state.dashboard?.settings?.currency || "PLN").toUpperCase();
  const extraEmptySpools = Math.max(0, Math.min(99, parseInt(state.dashboard?.settings?.extra_reusable_spools || "0", 10) || 0));
  const totalEmptyShells = archivedReusable + extraEmptySpools;
  const rawCostKg = Number(state.dashboard?.settings?.default_cost_per_kg);
  const defSpoolPrice = Number.isFinite(rawCostKg) && rawCostKg > 0 ? Math.max(1, Math.round(rawCostKg)) : 89;
  const defRefillPrice = defSpoolPrice >= 40 ? Math.max(1, defSpoolPrice - 14) : Math.max(1, Math.round(defSpoolPrice * 0.85));
  const whDefaultOpen = keep.whOpen !== undefined ? Boolean(keep.whOpen) : false;
  const catDefaultOpen = keep.open !== undefined ? Boolean(keep.open) : open.length === 0;
  const stockMeta = pl
    ? `Magazyn: 🧵 ${stockWithSpool} ze szpulą • ♻️ ${stockRefills} refill • 📦 ${totalEmptyShells} wolnych pustych szpul (${archivedReusable} arch. + ${extraEmptySpools} w szufladzie)`
    : `Stock: 🧵 ${stockWithSpool} with spool • ♻️ ${stockRefills} refill • 📦 ${totalEmptyShells} empty reusable spools (${archivedReusable} arch. + ${extraEmptySpools} in drawer)`;
  card.innerHTML = `
    <div class="card-header" style="margin-bottom:8px;flex-wrap:wrap;gap:8px">
      <div>
        <h3 style="font-size:0.96rem">🛒 ${pl ? "Moja lista zakupów" : "My shopping list"}</h3>
        <div class="muted-line">${
          open.length
            ? `${rolls}× ${pl ? "do kupienia" : "to buy"} — 🧵 ${totalWithSpool} ${pl ? "ze szpulą" : "with spool"} • ♻️ ${totalRefills} refill`
            : pl
            ? "Pusta — dodaj filament ze szpuli (🛒 Do listy), z magazynu poniżej albo z zaawansowanego katalogu."
            : "Empty — add from a spool (🛒 To list), your warehouse below or the advanced filament catalog."
        }</div>
        <div class="muted-line" style="font-size:0.74rem;margin-top:2px">${stockMeta}</div>
      </div>
      <div class="btn-row" style="gap:6px">
        <button class="btn btn-ghost btn-sm" onclick="loadShoppingList(true)" title="${pl ? "Odśwież / zsynchronizuj listę" : "Refresh / sync list"}">🔄 Sync</button>
        ${open.length ? `<button class="btn btn-secondary btn-sm" onclick="shopCopy()">📋 ${pl ? "Kopiuj listę" : "Copy list"}</button>` : ""}
      </div>
    </div>
    <div class="shopping-list-grid">${open.map(row).join("")}</div>
    ${sugg ? `<div class="muted-line" style="margin:8px 0 4px">💡 ${pl ? "Kończą się (kliknij, żeby dodać):" : "Running low (click to add):"}</div><div class="btn-row wrap" style="gap:4px">${sugg}</div>` : ""}
    <details class="shop-bulk-calc"${keep.bulkOpen ? " open" : ""}>
      <summary class="muted-line" style="cursor:pointer;font-weight:600">💰 ${pl ? `Kalkulator Bulk 4+/6+/8+, Oszczędności Refill i Wolne Puste Szpule (${totalEmptyShells})` : `Bulk 4+/6+/8+ Discount, Refill Savings & Empty Reusable Spools (${totalEmptyShells})`}</summary>
      <div class="shop-bulk-grid">
        <div class="shop-bulk-card">
          <div style="font-size:0.78rem;font-weight:700">📦 ${pl ? "Pula wolnych pustych szpul" : "Reusable Empty Spools Pool"}</div>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <span class="muted-line" style="font-size:0.74rem">${pl ? `Z archiwum: ${archivedReusable} • W szufladzie:` : `Archived: ${archivedReusable} • In drawer:`}</span>
            <div style="display:inline-flex;align-items:center;gap:4px">
              <button type="button" class="btn btn-ghost btn-sm" style="padding:1px 7px;min-height:24px" onclick="stepPcExtraEmptySpools(-1)" ${extraEmptySpools <= 0 ? "disabled" : ""}>−</button>
              <strong id="pc-extra-empty-cnt" style="min-width:22px;text-align:center;font-size:0.84rem">${extraEmptySpools}</strong>
              <button type="button" class="btn btn-ghost btn-sm" style="padding:1px 7px;min-height:24px" onclick="stepPcExtraEmptySpools(1)">+</button>
            </div>
          </div>
          <div id="pc-bulk-shells-msg" class="shop-bulk-tip">—</div>
        </div>
        <div class="shop-bulk-card">
          <div style="font-size:0.78rem;font-weight:700">🏷️ ${pl ? "Ceny bazowe i rabat ilościowy (Bulk)" : "Unit Prices & Bulk Tier Discount"}</div>
          <div class="shop-bulk-row">
            <label>${pl ? `Ze szpulą (${esc(cur)})` : `With spool (${esc(cur)})`}<input id="pc-bulk-spool-price" type="number" min="1" step="1" value="${defSpoolPrice}" class="input" oninput="updatePcShopBulkCalc()" /></label>
            <label>${pl ? `Refill (${esc(cur)})` : `Refill (${esc(cur)})`}<input id="pc-bulk-refill-price" type="number" min="1" step="1" value="${defRefillPrice}" class="input" oninput="updatePcShopBulkCalc()" /></label>
          </div>
          <div class="shop-bulk-row">
            <label>${pl ? "Próg Bulk" : "Bulk Tier"}
              <select id="pc-bulk-tier" class="input" onchange="updatePcShopBulkCalc()">
                <option value="auto" selected>${pl ? "Auto (4+ -15%, 6+ -20%, 8+ -25%)" : "Auto (4+ -15%, 6+ -20%, 8+ -25%)"}</option>
                <option value="0">${pl ? "Brak rabatu (0%)" : "No discount (0%)"}</option>
                <option value="15">4+ (−15%)</option>
                <option value="20">6+ (−20%)</option>
                <option value="25">8+ (−25%)</option>
                <option value="custom">${pl ? "Własny %" : "Custom %"}</option>
              </select>
            </label>
            <label>${pl ? "Własny rabat %" : "Custom %"}<input id="pc-bulk-custom-pct" type="number" min="0" max="60" step="1" value="10" class="input" oninput="updatePcShopBulkCalc()" /></label>
          </div>
        </div>
        <div class="shop-bulk-card">
          <div style="font-size:0.78rem;font-weight:700">📊 ${pl ? "Podsumowanie zamówienia" : "Order Summary & Savings"}</div>
          <div id="pc-bulk-total-res" class="shop-bulk-res">—</div>
          <div id="pc-bulk-tier-tip" class="shop-bulk-tip">—</div>
        </div>
      </div>
    </details>
    <details class="shop-wh" style="margin-top:10px"${whDefaultOpen ? " open" : ""}>
      <summary class="muted-line" style="cursor:pointer;font-weight:600">📦 ${pl ? `Twój magazyn filamentów (${stockSpools.length} szpul — sprawdź zapas i dodaj do zakupów)` : `Your filament warehouse (${stockSpools.length} spools — check stock & quick-add)`}</summary>
      <div style="margin-top:8px">
        <input id="pc-shop-wh-search" type="search" class="input" style="max-width:340px;margin-bottom:6px" placeholder="${pl ? "Szukaj w magazynie (kolor, materiał, marka)…" : "Search warehouse (color, material, brand)…"}" oninput="renderPcShopWarehouseRows()" />
        <div id="pc-shop-warehouse-list" class="shopping-list-grid" style="max-height:280px;overflow-y:auto"></div>
      </div>
    </details>
    <details class="shop-add" style="margin-top:8px"${catDefaultOpen ? " open" : ""}>
      <summary class="muted-line" style="cursor:pointer;font-weight:600">🎨 ${pl ? `Katalog filamentów i palety kolorów (${totalCatColors} kolorów · ${totalCatBrands} producentów — PLA Matte, Silk, PETG, ASA, TPU…)` : `Filament Catalog & Color Palettes (${totalCatColors} colors · ${totalCatBrands} brands — PLA Matte, Silk, PETG, ASA, TPU…)`}</summary>
      <div class="cat-browser-box">
        <div id="shop-cat-pills" class="cat-pill-bar"></div>
        <div class="btn-row wrap" style="gap:6px;align-items:center">
          <select id="shop-add-brand" class="input" style="width:auto;min-width:200px" onchange="shopCatalogChanged('brand')"></select>
          <select id="shop-add-material" class="hidden" onchange="shopCatalogChanged('material')"></select>
          <input id="shop-color-filter" type="search" class="input" style="flex:1;min-width:190px" placeholder="${pl ? "Szukaj koloru, materiału lub producenta (np. matte green, terracotta, ivory)…" : "Search color, material or brand (e.g. matte green, terracotta, ivory)…"}" oninput="shopRenderColorGrid()" />
          <select id="shop-add-color" class="hidden" onchange="shopColorSwatch();shopRenderColorGrid()"></select>
        </div>
        <div id="shop-mat-pills" class="cat-pill-bar"></div>
        <div id="shop-cat-info-strip" class="cat-info-strip hidden"></div>
        <div id="shop-cat-hue-bar" class="cat-hue-bar"></div>
        <div id="shop-color-swatch-grid" class="color-swatch-grid" style="max-height:250px"></div>
        <div class="color-picker-preview-bar">
          <span id="shop-add-swatch" class="color-swatch-dot lg"></span>
          <strong id="shop-add-color-label" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">—</strong>
          <span id="shop-add-stock-pill" class="slot-tag hidden"></span>
          <span id="shop-add-color-hex-lbl" class="muted-line" style="font-family:monospace;margin-left:auto">#000000</span>
        </div>
        <div class="cat-qty-bar">
          <div class="cat-stepper">
            <span>🧵 ${pl ? "Ze szpulą" : "With spool"}</span>
            <button type="button" class="btn btn-ghost btn-sm" style="padding:1px 6px;min-height:24px" onclick="shopStepAddQty('spool',-1)">−</button>
            <input id="shop-add-spool-qty" type="number" min="0" max="99" value="1" class="input" oninput="shopUpdateAddTotal()" />
            <button type="button" class="btn btn-ghost btn-sm" style="padding:1px 6px;min-height:24px" onclick="shopStepAddQty('spool',1)">+</button>
          </div>
          <div class="cat-stepper">
            <span>♻️ Refill</span>
            <button type="button" class="btn btn-ghost btn-sm" style="padding:1px 6px;min-height:24px" onclick="shopStepAddQty('refill',-1)">−</button>
            <input id="shop-add-refill-qty" type="number" min="0" max="99" value="0" class="input" oninput="shopUpdateAddTotal()" />
            <button type="button" class="btn btn-ghost btn-sm" style="padding:1px 6px;min-height:24px" onclick="shopStepAddQty('refill',1)">+</button>
          </div>
          <select id="shop-add-weight" class="input" style="width:auto" title="${pl ? "Waga rolki" : "Roll weight"}">
            <option value="1000" selected>1000 g (1 kg)</option>
            <option value="500">500 g</option>
            <option value="250">250 g</option>
            <option value="2000">2000 g (2 kg)</option>
          </select>
          <input id="shop-add-note" type="text" class="input" style="flex:1;min-width:130px" placeholder="${pl ? "Notatka (opcjonalnie)…" : "Note (optional)…"}" />
          <span id="shop-add-total-lbl" class="slot-tag">${pl ? "Razem: 1×" : "Total: 1×"}</span>
          <button type="button" class="btn btn-primary btn-sm" onclick="shopAddFromCatalog()">➕ ${pl ? "Dodaj do zakupów" : "Add to list"}</button>
        </div>
        <details style="margin-top:2px">
          <summary class="muted-line" style="cursor:pointer;font-size:0.76rem">🛠️ ${pl ? "Brak konkretnego koloru lub producenta? Dodaj własny filament" : "Missing a specific color or brand? Add a custom filament"}</summary>
          <div class="btn-row wrap" style="gap:6px;margin-top:6px;align-items:center">
            <input id="shop-custom-brand" type="text" class="input" style="width:140px" placeholder="${pl ? "Producent (np. Bambu Lab)" : "Brand (e.g. Bambu Lab)"}" />
            <input id="shop-custom-mat" type="text" class="input" style="width:140px" placeholder="${pl ? "Rodzaj (np. PLA Matte)" : "Type (e.g. PLA Matte)"}" />
            <input id="shop-custom-name" type="text" class="input" style="flex:1;min-width:130px" placeholder="${pl ? "Nazwa koloru…" : "Color name…"}" />
            <input id="shop-custom-hex" type="color" class="input color-input" value="#00ae42" style="width:44px;min-width:44px;padding:2px" />
            <label style="display:inline-flex;align-items:center;gap:4px;font-size:0.74rem"><input id="shop-custom-save" type="checkbox" checked /> ${pl ? "Zapisz w katalogu" : "Save to catalog"}</label>
            <button type="button" class="btn btn-secondary btn-sm" onclick="shopAddCustomCatalogColor()">➕ ${pl ? "Dodaj własny" : "Add custom"}</button>
          </div>
        </details>
      </div>
    </details>
    ${done.length ? `<details style="margin-top:6px"><summary class="muted-line" style="cursor:pointer">✅ ${pl ? "Kupione" : "Bought"} (${done.length})</summary><div class="shopping-list-grid">${done.map(row).join("")}</div></details>` : ""}`;
  card.classList.remove("hidden");
  if (typeof updatePcShoppingSubBadge === "function") updatePcShoppingSubBadge();
  if (keep.whQuery && $("#pc-shop-wh-search")) $("#pc-shop-wh-search").value = keep.whQuery;
  renderPcShopWarehouseRows();
  if (keep.filter && $("#shop-color-filter")) {
    $("#shop-color-filter").value = keep.filter;
  }
  shopRefreshCatalogBrowser("render");
  if (keep.spoolQty !== undefined && $("#shop-add-spool-qty")) $("#shop-add-spool-qty").value = keep.spoolQty;
  if (keep.refillQty !== undefined && $("#shop-add-refill-qty")) $("#shop-add-refill-qty").value = keep.refillQty;
  if (keep.weight && $("#shop-add-weight")) $("#shop-add-weight").value = keep.weight;
  if (keep.note && $("#shop-add-note")) $("#shop-add-note").value = keep.note;
  if (keep.spoolPrice && $("#pc-bulk-spool-price")) $("#pc-bulk-spool-price").value = keep.spoolPrice;
  if (keep.refillPrice && $("#pc-bulk-refill-price")) $("#pc-bulk-refill-price").value = keep.refillPrice;
  if (keep.bulkTier && $("#pc-bulk-tier")) $("#pc-bulk-tier").value = keep.bulkTier;
  if (keep.customPct && $("#pc-bulk-custom-pct")) $("#pc-bulk-custom-pct").value = keep.customPct;
  shopUpdateAddTotal();
  updatePcShopBulkCalc();
}

window.stepPcExtraEmptySpools = async (delta) => {
  const pl = isPlLang();
  state.dashboard = state.dashboard || {};
  state.dashboard.settings = state.dashboard.settings || {};
  const cur = Math.max(0, Math.min(99, parseInt(state.dashboard.settings.extra_reusable_spools || "0", 10) || 0));
  const next = Math.max(0, Math.min(99, cur + Number(delta || 0)));
  if (next === cur) return;
  state.dashboard.settings.extra_reusable_spools = String(next);
  renderMyShoppingList();
  try {
    await api("/api/settings", { method: "PATCH", body: JSON.stringify({ extra_reusable_spools: String(next) }) });
  } catch (e) {
    state.dashboard.settings.extra_reusable_spools = String(cur);
    renderMyShoppingList();
    toast(pl ? `⚠️ Nie udało się zapisać liczby pustych szpul: ${e?.message || e}` : `⚠️ Failed to save empty spool count: ${e?.message || e}`, "error");
  }
};

window.updatePcShopBulkCalc = () => {
  const pl = isPlLang();
  const cur = String(state.dashboard?.settings?.currency || "PLN").toUpperCase();
  const data = state.shopping || { items: [], summary: {} };
  const open = (data.items || []).filter((x) => !x.bought);
  const rolls = open.reduce((a, x) => a + shopSplitOf(x).qty, 0);
  const totalRefills = open.reduce((a, x) => a + shopSplitOf(x).refillQty, 0);
  const totalWithSpool = open.reduce((a, x) => a + shopSplitOf(x).spoolQty, 0);
  const archivedReusable = Number(data.summary?.archived_reusable_spools || 0);
  const extraEmpty = Math.max(0, Math.min(99, parseInt(state.dashboard?.settings?.extra_reusable_spools || "0", 10) || 0));
  const totalEmptyShells = archivedReusable + extraEmpty;

  const spoolPrice = Math.max(1, Number($("#pc-bulk-spool-price")?.value) || 89);
  const refillPrice = Math.max(1, Number($("#pc-bulk-refill-price")?.value) || 75);
  const tierSel = $("#pc-bulk-tier")?.value || "auto";
  const customPct = Math.max(0, Math.min(60, Number($("#pc-bulk-custom-pct")?.value) || 0));

  let discPct = 0;
  if (tierSel === "auto") {
    discPct = rolls >= 8 ? 25 : rolls >= 6 ? 20 : rolls >= 4 ? 15 : 0;
  } else if (tierSel === "custom") {
    discPct = customPct;
  } else {
    discPct = Math.max(0, Math.min(60, Number(tierSel) || 0));
  }

  const baseSum = totalWithSpool * spoolPrice + totalRefills * refillPrice;
  const allSpoolsSum = rolls * spoolPrice;
  const finalTotal = baseSum * (1 - discPct / 100);
  const bulkSaved = baseSum - finalTotal;
  const refillSaved = Math.max(0, (allSpoolsSum - baseSum) * (1 - discPct / 100));

  const resEl = $("#pc-bulk-total-res");
  if (resEl) {
    if (!rolls) {
      resEl.innerHTML = pl
        ? `Dodaj szpule do listy zakupów, aby przeliczyć rabat Bulk i oszczędność na Refillach.`
        : `Add rolls to your shopping list to calculate Bulk tier discounts & Refill savings.`;
    } else {
      resEl.innerHTML = pl
        ? `<div>Razem (${rolls}×): <strong>${finalTotal.toFixed(0)} ${esc(cur)}</strong> <span style="opacity:.85">(${(finalTotal / rolls).toFixed(1)} ${esc(cur)}/rolka)</span></div>
           <div>🏷️ Rabat Bulk (−${discPct}%): <strong>−${bulkSaved.toFixed(0)} ${esc(cur)}</strong> • ♻️ Refille oszczędzają: <strong>${refillSaved.toFixed(0)} ${esc(cur)}</strong></div>`
        : `<div>Total (${rolls}×): <strong>${finalTotal.toFixed(0)} ${esc(cur)}</strong> <span style="opacity:.85">(${(finalTotal / rolls).toFixed(1)} ${esc(cur)}/roll)</span></div>
           <div>🏷️ Bulk (−${discPct}%): <strong>−${bulkSaved.toFixed(0)} ${esc(cur)}</strong> • ♻️ Refills save: <strong>${refillSaved.toFixed(0)} ${esc(cur)}</strong></div>`;
    }
  }

  const tipEl = $("#pc-bulk-tier-tip");
  if (tipEl) {
    let nextTarget = 4;
    let nextPct = 15;
    if (rolls >= 8) {
      nextTarget = 0;
    } else if (rolls >= 6) {
      nextTarget = 8;
      nextPct = 25;
    } else if (rolls >= 4) {
      nextTarget = 6;
      nextPct = 20;
    }
    if (!nextTarget) {
      tipEl.textContent = pl
        ? "🎉 Maksymalny próg Bambu Bulk (8+ rolek = −25%) aktywny!"
        : "🎉 Top Bambu Bulk tier (8+ rolls = −25%) unlocked!";
    } else {
      const need = nextTarget - rolls;
      tipEl.textContent = pl
        ? `💡 Dorzuć jeszcze ${need} rolk${need === 1 ? "ę" : need < 5 ? "i" : "ek"}, aby odblokować próg Bulk ${nextTarget}+ (−${nextPct}%)!`
        : `💡 Add ${need} more roll${need === 1 ? "" : "s"} to unlock the ${nextTarget}+ Bulk tier (−${nextPct}%)!`;
    }
  }

  const shellsEl = $("#pc-bulk-shells-msg");
  if (shellsEl) {
    if (totalRefills > totalEmptyShells) {
      const deficit = totalRefills - totalEmptyShells;
      shellsEl.className = "shop-bulk-warn";
      shellsEl.textContent = pl
        ? `⚠️ Masz ${totalEmptyShells} pustych szpul na ${totalRefills} planowanych Refilli — brakuje ${deficit}! Zmień ${deficit} szt. na „Ze szpulą” albo dodrukuj pustą szpulę.`
        : `⚠️ You have ${totalEmptyShells} empty shells for ${totalRefills} planned Refills — short by ${deficit}! Switch ${deficit} to "With spool" or print reusable spool(s).`;
    } else if (totalEmptyShells > totalRefills && totalWithSpool > 0) {
      const canConvert = Math.min(totalWithSpool, totalEmptyShells - totalRefills);
      const extraSave = Math.max(0, canConvert * (spoolPrice - refillPrice) * (1 - discPct / 100));
      shellsEl.className = "shop-bulk-tip";
      shellsEl.textContent = pl
        ? `✅ Masz ${totalEmptyShells} wolnych pustych szpul! Możesz zamienić ${canConvert}× „Ze szpulą” na ♻️ Refill i zaoszczędzić dodatkowo ~${extraSave.toFixed(0)} ${cur}.`
        : `✅ You have ${totalEmptyShells} free empty shells! Switch ${canConvert}× "With spool" to ♻️ Refill to save an extra ~${extraSave.toFixed(0)} ${cur}.`;
    } else {
      shellsEl.className = "shop-bulk-tip";
      shellsEl.textContent = pl
        ? `✅ Bilans pustych szpul OK: ${totalEmptyShells} wolnych szpul na ${totalRefills} Refilli w koszyku.`
        : `✅ Empty shells balance OK: ${totalEmptyShells} free shells for ${totalRefills} Refills in cart.`;
    }
  }
};

function _forecastSplitOf(it) {
  const qty = Math.max(1, Math.min(99, Math.round(Number(it?.recommended_rolls) || 1)));
  if (it && it.recommended_refills !== undefined && it.recommended_with_spool !== undefined) {
    const refQ = Math.max(0, Math.min(qty, Math.round(Number(it.recommended_refills) || 0)));
    const spQ = Math.max(0, qty - refQ);
    return { qty, refillQty: refQ, spoolQty: spQ };
  }
  const isRef = Boolean(it?.refill_eligible || it?.is_refill);
  return { qty, refillQty: isRef ? qty : 0, spoolQty: isRef ? 0 : qty };
}

function _fmtForecastSplitLabel(refQ, spQ, pl) {
  if (refQ > 0 && spQ > 0) return `${refQ}× ♻️ Refill + ${spQ}× 🧵 ${pl ? "Ze szpulą" : "With spool"}`;
  if (refQ > 0) return `${refQ}× ♻️ Refill`;
  return `${spQ}× 🧵 ${pl ? "Ze szpulą" : "With spool"}`;
}

window.addForecastItemToShopping = async (spoolId, qty = 1, refillQty = 0, spoolQty = 1) => {
  const pl = isPlLang();
  const shopData = state._lastShopForecast || state.dashboard?.filament_shopping_list;
  const fromForecast = [...(shopData?.items || []), ...(shopData?.watch_items || [])].find((x) => Number(x.spool_id) === Number(spoolId));
  const fromSpools = (state._lastSpools || state.dashboard?.spools || []).find((s) => Number(s.id) === Number(spoolId));
  const src = fromForecast || fromSpools;
  if (!src) return;
  const safeQty = Math.max(1, Math.min(99, Math.round(Number(qty) || 1)));
  const safeRef = Math.max(0, Math.min(safeQty, Math.round(Number(refillQty) || 0)));
  const safeSp = Math.max(0, safeQty - safeRef);
  try {
    await api("/api/shopping-list", {
      method: "POST",
      body: JSON.stringify({
        brand: src.brand || "Bambu Lab",
        material: src.material || "PLA",
        subtype: src.subtype || "",
        color_name: src.color_name || "",
        color_hex: src.hex || src.color_hex || "#FFFFFF",
        is_refill: safeRef > 0 && safeSp === 0,
        qty: safeQty,
        refill_qty: safeRef,
        spool_qty: safeSp,
        label_weight: Number(src.roll_weight_g || src.label_weight || 1000),
        source_spool_id: Number(spoolId),
      }),
    });
    toast(
      pl
        ? `🛒 Dodano: ${_fmtForecastSplitLabel(safeRef, safeSp, true)}`
        : `🛒 Added: ${_fmtForecastSplitLabel(safeRef, safeSp, false)}`,
    );
    loadShoppingList();
  } catch (err) {
    toast(`⚠️ ${err?.message || "Add failed"}`, "error");
  }
};

window.addAllUrgentToShoppingList = async () => {
  if (state._shopBusy) return;
  const pl = isPlLang();
  const shopData = state._lastShopForecast || state.dashboard?.filament_shopping_list;
  const items = (shopData?.items || []).filter((it) => it && it.spool_id);
  if (!items.length) return;
  state._shopBusy = true;
  let added = 0;
  try {
    for (const it of items) {
      try {
        const sp = _forecastSplitOf(it);
        await api("/api/shopping-list", {
          method: "POST",
          body: JSON.stringify({
            brand: it.brand || "Bambu Lab",
            material: it.material || "PLA",
            subtype: it.subtype || "",
            color_name: it.color_name || "",
            color_hex: it.hex || "#FFFFFF",
            is_refill: sp.refillQty > 0 && sp.spoolQty === 0,
            qty: sp.qty,
            refill_qty: sp.refillQty,
            spool_qty: sp.spoolQty,
            label_weight: Number(it.roll_weight_g || 1000),
            source_spool_id: Number(it.spool_id),
          }),
        });
        added++;
      } catch (err) {
        console.warn("Failed to add urgent spool to shopping list:", err);
      }
    }
    if (added > 0) {
      toast(pl ? `🛒 Dodano ${added} pilnych szpul do listy zakupów!` : `🛒 Added ${added} urgent spool(s) to your shopping list!`);
      loadShoppingList();
    }
  } finally {
    state._shopBusy = false;
  }
};

function renderFilamentShoppingListCard(shopData, targetId) {
  const card = document.getElementById(targetId);
  if (!card) return;
  if (shopData) state._lastShopForecast = shopData;
  const items = shopData?.items || [];
  if (!items.length) {
    card.classList.add("hidden");
    card.innerHTML = "";
    return;
  }
  const pl = isPlLang();
  const lead = Number(shopData.reorder_lead_days || 5);
  const totRolls = Number(shopData.total_recommended_rolls || items.length);
  const totRefills = Number(
    shopData.total_recommended_refills ?? items.reduce((a, x) => a + _forecastSplitOf(x).refillQty, 0),
  );
  const totWithSpool = Number(
    shopData.total_recommended_with_spool ?? Math.max(0, totRolls - totRefills),
  );
  const freeShells = Number(shopData.free_reusable_spools || 0);
  const totPln = Number(shopData.total_estimated_cost_pln || 0);
  const bb = shopData.bulk_bundle || null;
  let bundleHtml = "";
  if (bb && totRolls > 0) {
    if (bb.qualifies_now) {
      bundleHtml = `<div style="margin:6px 0 10px;padding:8px 10px;border-radius:10px;background:rgba(0,174,66,0.12);border:1px solid rgba(74,222,128,0.4);font-size:0.8rem">
        🎁 <strong>${pl ? `Pakiet hurtowy gotowy (${totRolls} rolek ≥ ${bb.min_rolls_for_discount})` : `Bulk discount tier ready (${totRolls} rolls ≥ ${bb.min_rolls_for_discount})`}</strong> — ${pl ? "zamawiając razem oszczędzasz ok." : "bundling saves approx."} <strong style="color:#4ade80">~${fmtPln(bb.est_bulk_savings_pln)}</strong> (~15%)!
        ${shopData.next_order_by_date ? ` • 📆 ${pl ? "Najbliższy termin" : "Next deadline"}: <strong>${fmtShortDayMonth(shopData.next_order_by_date)}</strong>` : ""}
      </div>`;
    } else {
      const needMore = Number(bb.rolls_needed_for_bulk || 0);
      bundleHtml = `<div style="margin:6px 0 10px;padding:8px 10px;border-radius:10px;background:rgba(56,189,248,0.1);border:1px solid rgba(56,189,248,0.35);font-size:0.8rem">
        💡 <strong>${pl ? `Do rabatu hurtowego (${bb.min_rolls_for_discount}+ rolek) brakuje ${needMore} rol.` : `Add ${needMore} more roll(s) for ${bb.min_rolls_for_discount}+ bulk discount`}</strong>
        ${bb.qualifies_with_watch ? (pl ? " — dobierz z listy „Obserwuj (15–45 dni)” poniżej i zaoszczędź " : " — bundle with Watch List (15–45d) below to save ") : (pl ? " — łączne oszczędności ok. " : " — est. savings ")}
        <strong style="color:#7dd3fc">~${fmtPln(bb.est_bulk_savings_pln)}</strong>!
      </div>`;
    }
  }
  const reasonLabel = (r) => {
    if (r === "queue_exceeds_stock") return pl ? "⚠️ Kolejka > zapas" : "⚠️ Queue > stock";
    if (r === "runout_before_delivery") return pl ? "🚚 Braknie przed dostawą" : "🚚 Runs out before delivery";
    if (r === "low_stock") return pl ? "📉 Niski stan" : "📉 Low stock";
    return pl ? "⏳ Wkrótce koniec" : "⏳ Running low soon";
  };
  const nextByTag = shopData.next_order_by_date
    ? `<span class="slot-tag">📆 ${pl ? "Zamów do" : "Order by"} <strong>${fmtShortDayMonth(shopData.next_order_by_date)}</strong></span>`
    : "";
  const freeShellNote = freeShells > 0
    ? ` • ♻️ ${freeShells} ${pl ? "wolnych szpul z archiwum" : "free reusable spools from archive"}`
    : "";
  card.classList.remove("hidden");
  card.innerHTML = `
    <div class="card-header" style="margin-bottom:8px">
      <div>
        <h3 style="font-size:0.96rem">${esc(_t("spools.shopping_title"))}</h3>
        <div class="muted-line">${esc(_t("spools.shopping_sub"))} (${pl ? `dostawa ~${lead} dni` : `lead time ~${lead}d`})${freeShellNote}</div>
      </div>
      <div class="btn-row wrap">
        ${shopData.order_now_count > 0 ? `<span class="dry-pill due">🚨 ${shopData.order_now_count} ${pl ? "pilne" : "urgent"}</span>` : ""}
        ${shopData.order_soon_count > 0 ? `<span class="dry-pill soon">🛒 ${shopData.order_soon_count} ${pl ? "wkrótce" : "soon"}</span>` : ""}
        ${nextByTag}
        <span class="slot-tag rfid">📦 ${totRolls}× (♻️ ${totRefills} refill • 🧵 ${totWithSpool} ${pl ? "ze szpulą" : "with spool"}) • ~<strong>${fmtPln(totPln)}</strong></span>
        <button type="button" class="btn btn-primary btn-sm" onclick="addAllUrgentToShoppingList()">🛒 ${pl ? "Dodaj wszystkie do listy" : "Add all to list"}</button>
      </div>
    </div>
    ${bundleHtml}
    <div class="shopping-list-grid">
      ${items
        .map((it) => {
          const isNow = it.reorder_status === "order_now";
          const dotCls = isDarkHexColor(it.hex) ? " dark-spool-ring" : "";
          const daysStr = it.days_remaining != null ? `⏳ ~${it.days_remaining} ${pl ? "dni" : "d"}` : "";
          const byStr = it.reorder_by_date ? `📆 ${pl ? "Zamów do" : "Order by"} ${fmtShortDayMonth(it.reorder_by_date)}` : "";
          const filTitle = it.filament_label || `${it.material || ""} ${it.subtype || ""} ${it.color_name || ""}`.replace(/\s+/g, " ").trim();
          const wkStr = Number(it.grams_per_week || 0) > 0 ? ` • 🔥 ${Math.round(it.grams_per_week)} g/${pl ? "tydz." : "wk"}` : "";
          const sp = _forecastSplitOf(it);
          const splitBadgeStyle = sp.refillQty > 0 && sp.spoolQty === 0
            ? "background:rgba(16,185,129,.16);color:#6ee7b7;border:1px solid rgba(16,185,129,.42)"
            : sp.refillQty > 0 && sp.spoolQty > 0
              ? "background:rgba(56,189,248,.14);color:#bae6fd;border:1px solid rgba(56,189,248,.38)"
              : "background:rgba(59,130,246,.12);color:#93c5fd;border:1px solid rgba(59,130,246,.38)";
          const splitTag = ` <span class="slot-tag" style="${splitBadgeStyle}">${esc(_fmtForecastSplitLabel(sp.refillQty, sp.spoolQty, pl))}</span>`;
          return `
            <div class="shopping-item-row ${isNow ? "urgent" : "soon"}">
              <div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1">
                <span class="bd-dot${dotCls}" style="background:${esc(it.hex || "#00ae42")};width:14px;height:14px;flex-shrink:0"></span>
                <div style="min-width:0">
                  <strong style="font-size:0.84rem">#${it.spool_id} ${esc(filTitle)}</strong> <span class="muted-line" style="display:inline;font-size:0.72rem">(${esc(it.brand)})</span>${splitTag}
                  <div class="muted-line" style="font-size:0.73rem">
                    <strong>${Math.round(it.free_after_queue_g ?? it.remaining_g ?? 0)} g</strong> ${pl ? "wolne" : "free"}${wkStr}
                    ${daysStr ? ` • ${daysStr}` : ""}
                    ${byStr ? ` • <strong>${esc(byStr)}</strong>` : ""}
                    • <span>${esc(reasonLabel(it.urgency_reason))}</span>
                  </div>
                </div>
              </div>
              <div style="text-align:right;flex-shrink:0">
                <span class="dry-pill ${isNow ? "due" : "soon"}">${esc(isNow ? _t("spools.order_now") : _t("spools.order_soon"))}</span>
                <div class="muted-line" style="font-size:0.72rem;margin-top:2px"><strong>${sp.qty}×</strong> (~${fmtPln(it.estimated_cost_pln)})</div>
                <button type="button" class="btn btn-ghost btn-sm" style="margin-top:3px" onclick="addForecastItemToShopping(${Number(it.spool_id)}, ${sp.qty}, ${sp.refillQty}, ${sp.spoolQty})">🛒 ${pl ? "Do listy" : "To list"}</button>
              </div>
            </div>`;
        })
        .join("")}
    </div>
  `;
}

function buildSpoolForecastBarHtml(sp) {
  const fc = sp.forecast;
  if (!fc) return "";
  const pl = isPlLang();
  const st = fc.reorder_status || "idle";
  const stPill =
    st === "order_now"
      ? `<span class="dry-pill due">${esc(_t("spools.order_now"))}</span>`
      : st === "order_soon"
      ? `<span class="dry-pill soon">${esc(_t("spools.order_soon"))}</span>`
      : st === "ok"
      ? `<span class="slot-tag rfid">${esc(_t("spools.order_ok"))}</span>`
      : `<span class="slot-tag">${esc(_t("spools.order_idle"))}</span>`;

  const parts = [];
  if (Number(fc.grams_per_day || 0) > 0) {
    parts.push(`📉 ~<strong>${Number(fc.grams_per_day).toFixed(1)} ${pl ? "g/dzień" : "g/day"}</strong>`);
  } else {
    parts.push(`📉 ${pl ? "0 g / 30 dni" : "0 g / 30d"}`);
  }
  if (fc.days_remaining !== null && fc.days_remaining !== undefined) {
    parts.push(`⏳ ~<strong>${fc.days_remaining} ${pl ? "dni" : "d"}</strong>`);
  }
  if (fc.reorder_by_date && (st === "order_now" || st === "order_soon" || fc.days_remaining <= 45)) {
    parts.push(`🛒 ${pl ? "Zamów do" : "Order by"} <strong>${fmtShortDayMonth(fc.reorder_by_date)}</strong>`);
  }
  return `
    <div class="spool-forecast-bar ${esc(st)}">
      <span>${parts.join(" • ")}</span>
      ${stPill}
    </div>
  `;
}

/* Spools tab QoL: search / filter / sort toolbar (persisted per browser), archived view with restore. */
const SPOOL_VIEW_KEY = "spoolpilot_spool_view_v1";
function getSpoolView() {
  if (!state.spoolView) {
    let saved = {};
    try {
      saved = JSON.parse(localStorage.getItem(SPOOL_VIEW_KEY) || "{}") || {};
    } catch (_) {
      saved = {};
    }
    const filters = ["all", "low", "ams", "with_spool", "refill", "wet", "archived"];
    const sorts = ["default", "rem_asc", "rem_desc", "pct_asc", "brand", "material"];
    state.spoolView = {
      q: "",
      // "archived" is a one-off view: never restore it on reload, so the inventory never looks empty by surprise.
      filter: filters.includes(saved.filter) && saved.filter !== "archived" ? saved.filter : "all",
      sort: sorts.includes(saved.sort) ? saved.sort : "default",
    };
  }
  return state.spoolView;
}
function saveSpoolView() {
  const v = getSpoolView();
  try {
    localStorage.setItem(SPOOL_VIEW_KEY, JSON.stringify({ filter: v.filter, sort: v.sort }));
  } catch (err) {
    console.debug("Failed to persist spoolView:", err);
  }
}

function spoolMatchesQuery(sp, q) {
  if (!q) return true;
  const hay = [
    sp.brand,
    sp.material,
    sp.subtype,
    sp.color_name,
    sp.hex,
    sp.notes,
    sp.ean_barcode,
    ...(sp.assigned_slots || []).map((a) => a.label),
  ]
    .map((v) => String(v ?? "").toLowerCase())
    .join(" ");
  return q
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((tok) => hay.includes(tok));
}

function spoolFilterPredicates(lowThr) {
  return {
    all: () => true,
    low: (sp) => Number(sp.remaining_g) <= lowThr || Number(sp.pct_left) < 22,
    ams: (sp) => (sp.assigned_slots || []).length > 0,
    with_spool: (sp) => !sp.is_refill,
    refill: (sp) => Boolean(sp.is_refill),
    wet: (sp) => {
      const m = getMoistureState(sp.drying || {});
      return m === "wet" || Boolean(sp.drying?.needs_drying);
    },
  };
}

function sortSpools(list, sort) {
  const out = list.slice();
  const str = (v) => String(v ?? "").toLowerCase();
  const byName = (a, b) =>
    str(a.brand).localeCompare(str(b.brand)) || str(a.material).localeCompare(str(b.material)) || str(a.color_name).localeCompare(str(b.color_name));
  if (sort === "rem_asc") out.sort((a, b) => Number(a.remaining_g) - Number(b.remaining_g));
  else if (sort === "rem_desc") out.sort((a, b) => Number(b.remaining_g) - Number(a.remaining_g));
  else if (sort === "pct_asc") out.sort((a, b) => Number(a.pct_left) - Number(b.pct_left));
  else if (sort === "brand") out.sort(byName);
  else if (sort === "material") out.sort((a, b) => str(a.material).localeCompare(str(b.material)) || byName(a, b));
  return out;
}

function ensureSpoolsToolbar(spools, lowThr) {
  const bar = $("#spools-toolbar");
  if (!bar) return;
  const pl = isPlLang();
  const v = getSpoolView();
  const lang = typeof window.getCurrentLang === "function" ? window.getCurrentLang() : pl ? "pl" : "en";
  // Build once per language so typing in the search box is never interrupted by live dashboard refreshes.
  if (bar.dataset.lang !== lang) {
    bar.dataset.lang = lang;
    const opt = (val, label) => `<option value="${val}"${v.sort === val ? " selected" : ""}>${label}</option>`;
    bar.innerHTML = `
      <input type="search" id="spools-search" class="input" autocomplete="off" value="${esc(v.q)}"
        placeholder="${pl ? "Szukaj szpuli, materiału, koloru…" : "Search spools, material, color…"}" />
      <div class="spool-filter-chips" role="group">
        ${["all", "low", "ams", "with_spool", "refill", "wet", "archived"]
          .map((f) => `<button type="button" class="btn btn-ghost btn-sm spool-filter-chip" data-spool-filter="${f}"></button>`)
          .join("")}
      </div>
      <select id="spools-sort" class="input select-sm" title="${pl ? "Sortowanie" : "Sort"}">
        ${opt("default", pl ? "Kolejność dodania" : "Date added")}
        ${opt("rem_asc", pl ? "Najmniej gramów" : "Least grams left")}
        ${opt("rem_desc", pl ? "Najwięcej gramów" : "Most grams left")}
        ${opt("pct_asc", pl ? "Najmniej % (do zamówienia)" : "Lowest % (reorder first)")}
        ${opt("brand", pl ? "Marka A–Z" : "Brand A–Z")}
        ${opt("material", pl ? "Materiał A–Z" : "Material A–Z")}
      </select>
      <span id="spools-count" class="muted-line" style="margin-left:auto"></span>`;
    $("#spools-search").addEventListener("input", (e) => {
      getSpoolView().q = e.target.value || "";
      rerenderSpoolsFromCache();
    });
    $("#spools-sort").addEventListener("change", (e) => {
      getSpoolView().sort = e.target.value || "default";
      saveSpoolView();
      rerenderSpoolsFromCache();
    });
    $$("#spools-toolbar [data-spool-filter]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const view = getSpoolView();
        const f = btn.dataset.spoolFilter;
        view.filter = view.filter === f && f !== "all" ? "all" : f;
        saveSpoolView();
        rerenderSpoolsFromCache();
      })
    );
  }
  const preds = spoolFilterPredicates(lowThr);
  const labels = pl
    ? { all: "Wszystkie", low: "⚠️ Końcówki", ams: "🗄️ W AMS", with_spool: "🧵 Ze szpulą", refill: "♻️ Refill", wet: "💧 Do suszenia", archived: "📦 Archiwum" }
    : { all: "All", low: "⚠️ Low", ams: "🗄️ In AMS", with_spool: "🧵 With spool", refill: "♻️ Refill", wet: "💧 Needs drying", archived: "📦 Archived" };
  $$("#spools-toolbar [data-spool-filter]").forEach((btn) => {
    const f = btn.dataset.spoolFilter;
    const archCnt = Array.isArray(state._archivedCache)
      ? state._archivedCache.length
      : Number(state.dashboard?.archived_spools_count ?? 0);
    const n = f === "archived" ? archCnt : (spools || []).filter(preds[f]).length;
    btn.textContent = `${labels[f]} (${n})`;
    btn.classList.toggle("active", v.filter === f);
    btn.setAttribute("aria-pressed", v.filter === f ? "true" : "false");
  });
}

function rerenderSpoolsFromCache() {
  renderSpoolsInventory(state._lastSpools || []);
}

async function renderArchivedSpools(box, countEl) {
  const pl = isPlLang();
  const reqId = (state._archivedReq = (state._archivedReq || 0) + 1);
  if (!state._archivedCache) box.innerHTML = `<p class="muted-line">${pl ? "Wczytywanie archiwum…" : "Loading archive…"}</p>`;
  let rows = state._archivedCache || [];
  try {
    rows = (await api("/api/spools?include_archived=true")).filter((s) => s.archived);
    state._archivedCache = rows;
    if (state.dashboard) state.dashboard.archived_spools_count = rows.length;
    const archChip = document.querySelector('#spools-toolbar [data-spool-filter="archived"]');
    if (archChip) archChip.textContent = `${pl ? "📦 Archiwum" : "📦 Archived"} (${rows.length})`;
  } catch (err) {
    console.warn("Failed to fetch archived spools:", err);
  }
  if (reqId !== state._archivedReq || getSpoolView().filter !== "archived") return;
  const v = getSpoolView();
  const list = sortSpools(rows.filter((sp) => spoolMatchesQuery(sp, v.q)), v.sort);
  if (countEl) countEl.textContent = pl ? `${list.length} w archiwum` : `${list.length} archived`;
  if (!list.length) {
    box.innerHTML = `<div class="empty-state-box"><div class="empty-state-icon">📦</div><strong>${
      rows.length ? (pl ? "Brak wyników w archiwum" : "No archived spools match") : pl ? "Archiwum jest puste" : "The archive is empty"
    }</strong></div>`;
    return;
  }
  const clearArchBarPc = `<div class="card" style="grid-column:1/-1;padding:10px 14px;display:flex;align-items:center;justify-content:space-between;gap:10px;border-color:rgba(239,68,68,0.28);background:rgba(239,68,68,0.06)">
    <span class="muted-line">${pl ? `Zarchiwizowane szpule: ${list.length} — możesz je przywrócić lub trwale usunąć.` : `Archived spools: ${list.length} — restore or permanently delete them.`}</span>
    <button type="button" class="btn btn-danger-ghost btn-sm" onclick="clearAllArchivedSpoolsPc()">🧹 ${pl ? "Wyczyść archiwum" : "Clear Archive"}</button>
  </div>`;
  box.innerHTML = clearArchBarPc + list
    .map((sp) => {
      const isRef = Boolean(sp.is_refill);
      const refillToggleBtn = `<button type="button" class="slot-tag" style="cursor:pointer;border:1px solid ${isRef ? "rgba(16,185,129,.45)" : "rgba(59,130,246,.38)"};background:${isRef ? "rgba(16,185,129,.16)" : "rgba(59,130,246,.12)"};color:${isRef ? "#6ee7b7" : "#93c5fd"}" onclick="toggleSpoolRefill(${sp.id}, ${!isRef})" title="${pl ? "Kliknij, aby edytować czy ta szpula była Refillem czy ze szpulą (wpływa na liczbę wolnych pustych szpul!)" : "Click to edit whether this finished spool was a Refill or With spool (updates available reusable spool count!)"}">${isRef ? "♻️ Refill" : pl ? "🧵 Ze szpulą" : "🧵 With spool"}</button>`;
      return `
      <div class="spool-card spool-card-archived">
        <div class="spool-card-head">
          <div class="spool-swatch-lg${isDarkHexColor(sp.hex) ? " dark-spool-ring" : ""}" style="background:${esc(sp.hex)}"></div>
          <div class="spool-title-wrap">
            <h3>${esc(sp.brand)} • ${esc(sp.material)} ${esc(sp.subtype)}</h3>
            <div class="muted-line">${esc(sp.color_name || sp.hex)} — ${Number(sp.remaining_g || 0).toFixed(0)} g / ${Number(sp.label_weight || 0).toFixed(0)} g</div>
            <div style="margin-top:5px;display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              ${refillToggleBtn}
              <span class="muted-line" style="font-size:0.72rem">${isRef ? (pl ? "Sam wkład (bez plastikowej szpuli)" : "Filament-only refill") : (pl ? "Pusta szpula wielorazowa dostępna pod Refill" : "Reusable empty spool available for Refills")}</span>
            </div>
          </div>
        </div>
        <div class="btn-row wrap">
          <button class="btn btn-primary btn-sm" onclick="restoreSpool(${sp.id})">${pl ? "↩️ Przywróć do magazynu" : "↩️ Restore to inventory"}</button>
          <button class="btn btn-secondary btn-sm" onclick="duplicateSpool(${sp.id})">${pl ? "➕ Kup taką samą" : "➕ Add same again"}</button>
          <button class="btn btn-ghost btn-sm" onclick="openSpoolLogsModal(${sp.id})">${esc(_t("spools.logs_btn"))}</button>
          <button class="btn btn-danger-ghost btn-sm" onclick="deleteArchivedSpoolPermanently(${sp.id})">${pl ? "🗑️ Usuń trwale" : "🗑️ Delete permanently"}</button>
        </div>
      </div>`;
    })
    .join("");
}

window.toggleSpoolRefill = async (id, nextVal) => {
  const pl = isPlLang();
  const isRef = Boolean(nextVal);
  try {
    await api(`/api/spools/${Number(id)}`, { method: "PATCH", body: JSON.stringify({ is_refill: isRef }) });
    for (const arr of [state._lastSpools, state.dashboard?.spools, state._archivedCache]) {
      const hit = (arr || []).find((s) => Number(s.id) === Number(id));
      if (hit) hit.is_refill = isRef;
    }
    if (getSpoolView().filter === "archived") {
      renderArchivedSpools($("#spools-grid"), $("#spools-count"));
    } else {
      renderSpoolsInventory(state._lastSpools || []);
    }
    if (state.shopping) loadShoppingList();
    if (typeof loadDashboard === "function") loadDashboard();
    toast(
      isRef
        ? pl
          ? "♻️ Oznaczono jako Refill (bez własnej szpuli)"
          : "♻️ Marked as Refill (filament only)"
        : pl
        ? "🧵 Oznaczono jako filament ze szpulą"
        : "🧵 Marked as With spool",
    );
  } catch (err) {
    toast(`⚠️ ${err?.message || "Update failed"}`, "error");
  }
};

function renderSpoolsInventory(allSpools) {
  const box = $("#spools-grid");
  if (!box) return;
  state._lastSpools = allSpools || [];
  const rawLowThr = Number(state.dashboard?.settings?.low_spool_threshold_g ?? 100);
  const lowThr = Math.max(0, Number.isFinite(rawLowThr) ? rawLowThr : 100);
  ensureSpoolsToolbar(state._lastSpools, lowThr);
  const view = getSpoolView();
  const countEl = $("#spools-count");
  if (view.filter === "archived") {
    renderArchivedSpools(box, countEl);
    return;
  }
  state._archivedCache = null;
  const pred = spoolFilterPredicates(lowThr)[view.filter] || (() => true);
  const spools = sortSpools(state._lastSpools.filter((sp) => pred(sp) && spoolMatchesQuery(sp, view.q)), view.sort);
  const pl = isPlLang();
  if (countEl) {
    const total = state._lastSpools.length;
    const remSum = spools.reduce((acc, sp) => acc + (Number(sp.remaining_g) || 0), 0);
    const refCnt = spools.filter((sp) => Boolean(sp.is_refill)).length;
    const spCnt = spools.length - refCnt;
    countEl.textContent = total
      ? `${spools.length === total ? total : `${spools.length} / ${total}`} ${pl ? "szpul" : "spools"} (🧵 ${spCnt} / ♻️ ${refCnt}) • ${(remSum / 1000).toFixed(2)} kg`
      : "";
  }
  if (state._lastSpools.length && !spools.length) {
    box.innerHTML = `
      <div class="empty-state-box">
        <div class="empty-state-icon">🔎</div>
        <strong>${pl ? "Żadna szpula nie pasuje do filtrów" : "No spools match these filters"}</strong>
        <div class="btn-row wrap" style="margin-top:6px">
          <button type="button" class="btn btn-secondary btn-sm" onclick="clearSpoolFilters()">${pl ? "Wyczyść filtry" : "Clear filters"}</button>
        </div>
      </div>`;
    return;
  }
  if (!spools || !spools.length) {
    box.innerHTML = `
      <div class="empty-state-box">
        <div class="empty-state-icon">🧵</div>
        <strong style="font-size:1.05rem">${pl ? "Twój magazyn szpul jest jeszcze pusty" : "Your spool inventory is empty"}</strong>
        <div class="muted-line" style="max-width:580px">${pl ? "Dodaj pierwszą szpulę filamentu (z wbudowanym katalogiem kolorów Bambu Lab i tarą pustych rolek), wydrukuj etykiety QR lub zapisz tagi NFC NTAG213/215 do błyskawicznego ważenia telefonem!" : "Add your first filament spool (with built-in Bambu Lab colors & spool tare weights), print QR labels, or write NFC NTAG213/215 tags for instant kitchen-scale weighing!"}</div>
        <div class="btn-row wrap" style="margin-top:6px">
          <button type="button" class="btn btn-primary" onclick="document.getElementById('btn-add-spool').click()">${pl ? "+ Dodaj pierwszą szpulę do magazynu" : "+ Add First Spool"}</button>
          <button type="button" class="btn btn-secondary" onclick="switchTab('dashboard')">${pl ? "🗄️ Zobacz sloty AMS na Pulpicie" : "🗄️ View AMS Slots on Dashboard"}</button>
        </div>
      </div>`;
    return;
  }
  box.innerHTML = spools
    .map((sp) => {
      const isLowGram = sp.remaining_g <= lowThr;
      const barCls = sp.pct_left < 10 ? "crit" : sp.pct_left < 22 || isLowGram ? "low" : "";
      const swatchDarkCls = isDarkHexColor(sp.hex) ? " dark-spool-ring" : "";
      const slotPills = (sp.assigned_slots || []).map((a) => `<span class="slot-tag rfid">${esc(_t("spools.in_slot", { slot: a.label }))}</span>`).join("");
      const lowBadge = isLowGram ? `<span class="dry-pill soon">⚠️ ${pl ? "Końcówka" : "Low"} (&le;${Math.round(lowThr)}g)</span>` : "";
      const dr = sp.drying || {};
      const mState = getMoistureState(dr);
      const isDrying = mState === "drying";
      const dryDetails = isDrying
        ? window.fmtTemp(dr.drying_target_temp || dr.recommended_temp_c, 0)
        : dr.last_dried_at
        ? `${pl ? "Ostatnio suszona" : "Last dried"}: ${fmtDate(dr.last_dried_at)} (${dr.last_dried_hours ?? "?"}h${dr.last_dried_temp ? ` @ ${window.fmtTemp(dr.last_dried_temp, 0)}` : ""}) • ${dryAgoText(dr)}`
        : `${window.fmtTemp(dr.recommended_temp_c || 55, 0)} / ${dr.recommended_hours || 6} ${_t("unit.hours_short")}`;
      const calHtml = buildCalibrationSummaryHtml(sp);
      const isRef = Boolean(sp.is_refill);
      const refillToggleBtn = `<button type="button" class="slot-tag" style="cursor:pointer;border:1px solid ${isRef ? "rgba(16,185,129,.45)" : "rgba(59,130,246,.38)"};background:${isRef ? "rgba(16,185,129,.16)" : "rgba(59,130,246,.12)"};color:${isRef ? "#6ee7b7" : "#93c5fd"}" onclick="toggleSpoolRefill(${sp.id}, ${!isRef})" title="${pl ? "Kliknij, aby przełączyć: Refill ↔ Ze szpulą" : "Click to toggle: Refill ↔ With spool"}">${isRef ? "♻️ Refill" : pl ? "🧵 Ze szpulą" : "🧵 With spool"}</button>`;

      return `
        <div class="spool-card ${mState === "wet" ? "spool-due" : ""}">
          <div class="spool-card-head">
            <div class="spool-swatch-lg${swatchDarkCls}" style="background:${esc(sp.hex)}"></div>
            <div class="spool-title-wrap">
              <h3>${esc(sp.brand)} • ${esc(sp.material)} ${esc(sp.subtype)}</h3>
              <div class="muted-line">${esc(sp.color_name || sp.hex)}</div>
              <div class="spool-badges">
                ${sp.is_rfid ? `<span class="slot-tag rfid">RFID Bambu</span>` : `<span class="slot-tag manual">${esc(_t("slots.manual"))}</span>`}
                ${refillToggleBtn}
                ${slotPills}
                ${lowBadge}
              </div>
            </div>
          </div>
          <div class="spool-stats-box">
            <div class="spool-big-nums">
              <span class="spool-rem-big" style="cursor:pointer" title="${isPlLang() ? "Kliknij, żeby poprawić ilość filamentu" : "Click to correct the amount of filament"}" onclick="openWeighModal(${sp.id}, true)">${sp.remaining_g.toFixed(1)} g ✏️ <span class="muted-line" style="font-weight:500">/ ${sp.label_weight.toFixed(0)} g</span></span>
              <strong>${sp.pct_left.toFixed(0)}%</strong>
            </div>
            <div class="mini-bar"><div class="mini-bar-fill ${barCls}" style="width:${sp.pct_left}%"></div></div>
            <div class="spool-sub-grid">
              <span>${esc(_t("spools.used"))} <strong>${sp.weight_used.toFixed(1)} g</strong></span>
              <span>${esc(_t("spools.value"))} <strong>${fmtPln(sp.remaining_value_pln)}</strong></span>
              <span>${esc(_t("spools.gross"))} <strong>${sp.gross_estimate_g.toFixed(0)} g</strong></span>
              <span>${sp.reserved_queue_g > 0 ? `${esc(_t("spools.in_queue"))} <strong style="color:#fcd34d">-${sp.reserved_queue_g} g (${esc(_t("spools.free"))} ${sp.free_after_queue_g} g)</strong>` : `${esc(_t("spools.tare"))} <strong>${sp.core_weight.toFixed(0)} g</strong>`}</span>
            </div>
            ${calHtml}
            ${buildSpoolForecastBarHtml(sp)}
          </div>
          <div class="spool-dry-box">
            <div>
              <div class="dry-pill ${esc(mState)}" ${isDrying && dr.drying_until ? `data-dryer-until="${esc(dr.drying_until)}"` : ""} style="margin-bottom:3px">${esc(trDryingLabel(dr))}</div>
              <div class="muted-line" style="font-size:0.73rem">${esc(dryDetails)}</div>
            </div>
            ${isDrying
              ? `<button class="btn btn-secondary btn-sm" onclick="stopSpoolDryer(${sp.id}, true)">${esc(_t("dry.stop_btn", "Stop & Complete"))}</button>`
              : `<button class="btn ${mState === "wet" ? "btn-primary" : "btn-secondary"} btn-sm" onclick="openDryModal(${sp.id})">${esc(_t("spools.dry_btn"))}</button>`}
          </div>
          <div class="btn-row spool-card-footer">
            <button class="btn btn-secondary btn-sm" onclick="openWeighModal(${sp.id})">${esc(_t("spools.weigh_btn"))}</button>
            <button class="btn btn-secondary btn-sm" onclick="openEditSpoolModal(${sp.id})">${esc(_t("spools.edit_btn"))}</button>
            <button class="btn btn-secondary btn-sm" onclick="openSpoolLogsModal(${sp.id})" title="${pl ? "Historia użycia tego filamentu" : "Usage history for this filament"}">📊 ${pl ? "Historia" : "History"}</button>
            ${(sp.remaining_g <= lowThr || sp.pct_left <= 15) ? `<button class="btn btn-secondary btn-sm" style="border-color:rgba(251,191,36,0.45);color:#fde68a" onclick="finishSpool(${sp.id})" title="${pl ? "Oznacz szpulę jako pustą (0 g), skalibruj straty i przenieś do archiwum" : "Mark spool empty (0 g), self-calibrate loss & archive"}">🏁 ${pl ? "Skończył się" : "Finished"}</button>` : ""}
            <details class="ui-menu-pop card-more-menu" style="margin-left:auto">
              <summary class="btn btn-ghost btn-sm" title="${pl ? "Więcej akcji" : "More actions"}">⋯</summary>
              <div class="ui-menu-panel">
                <button class="ui-menu-item" onclick="finishSpool(${sp.id})">🏁 ${pl ? "Skończył się (0 g → Archiwum + Nauka)" : "Finished (0 g → Archive & Learn)"}</button>
                <button class="ui-menu-item" onclick="openQrModal(${sp.id})">🏷️ QR / NFC</button>
                <button class="ui-menu-item" onclick="addSpoolToShopping(${sp.id})">🛒 ${pl ? "Do listy zakupów" : "To shopping list"}</button>
                <button class="ui-menu-item" onclick="duplicateSpool(${sp.id})">➕ ${pl ? "Kup taką samą" : "Same again"}</button>
                <button class="ui-menu-item" onclick="openSpoolLogsModal(${sp.id})">${esc(_t("spools.logs_btn"))}</button>
                <button class="ui-menu-item danger" onclick="archiveSpool(${sp.id})">${esc(_t("spools.archive_btn"))}</button>
              </div>
            </details>
          </div>
        </div>`;
    })
    .join("");
}

function updatePcShoppingSubBadge() {
  const badge = document.getElementById("spools-shop-sub-cnt");
  if (!badge) return;
  const openManual = (state.shopping?.items || []).filter((x) => !x.bought).length;
  const urgentAuto = (state.dashboard?.filament_shopping_list?.items || []).length;
  const total = openManual + urgentAuto;
  badge.textContent = String(total);
  badge.classList.toggle("hidden", total <= 0);
}

window.setPcSpoolsSub = (sub) => {
  const target = sub === "shopping" ? "shopping" : sub === "drying" ? "drying" : "inventory";
  state._spoolsSub = target;
  document.querySelectorAll("#spools-subtabs [data-spools-sub]").forEach((b) => {
    b.classList.toggle("active", b.dataset.spoolsSub === target);
  });
  document.getElementById("spools-pane-inventory")?.classList.toggle("hidden", target !== "inventory");
  document.getElementById("spools-pane-shopping")?.classList.toggle("hidden", target !== "shopping");
  document.getElementById("spools-pane-drying")?.classList.toggle("hidden", target !== "drying");
  if (target === "shopping") {
    loadShoppingList();
  } else if (target === "drying") {
    loadPcGlobalDryingHistory();
  }
  if (typeof window.syncPcSidebarSubGroups === "function") window.syncPcSidebarSubGroups();
};

window.loadPcGlobalDryingHistory = async () => {
  const listEl = document.getElementById("pc-drying-hist-list");
  if (!listEl) return;
  const pl = isPlLang();
  const titleEl = document.getElementById("pc-drying-hist-title");
  const subEl = document.getElementById("pc-drying-hist-sub");
  if (titleEl) titleEl.textContent = pl ? "🔥 Historia suszenia filamentów" : "🔥 Filament Drying History";
  const sel = document.getElementById("pc-drying-spool-filter");
  const curFilter = sel ? sel.value : "";
  if (sel) {
    const spools = (state.dashboard?.spools || []).slice().sort((a, b) => Number(a.id) - Number(b.id));
    const opts = [
      `<option value="">${pl ? "Wszystkie szpule" : "All spools"}</option>`,
      ...spools.map((s) => {
        const lbl = formatSpoolFilamentLabelPc(s) || `${s.material || "PLA"} ${s.color_name || ""}`.trim();
        return `<option value="${Number(s.id)}" ${String(s.id) === String(curFilter) ? "selected" : ""}>#${Number(s.id)} ${esc(lbl)}</option>`;
      }),
    ];
    sel.innerHTML = opts.join("");
  }
  try {
    const qs = curFilter ? `?spool_id=${encodeURIComponent(curFilter)}&limit=200` : "?limit=200";
    const res = await api(`/api/drying-logs${qs}`);
    const items = Array.isArray(res?.items) ? res.items : [];
    const cntBadge = document.getElementById("spools-dry-sub-cnt");
    if (cntBadge && !curFilter) {
      cntBadge.textContent = String(items.length);
      cntBadge.classList.toggle("hidden", items.length <= 0);
    }
    if (subEl) {
      subEl.textContent = pl
        ? `Sesje: ${items.length} • Łącznie: ${Number(res?.total_hours || 0).toFixed(1)} h suszenia (możesz usunąć dowolny wpis)`
        : `Sessions: ${items.length} • Total: ${Number(res?.total_hours || 0).toFixed(1)} h drying (click trash to delete any entry)`;
    }
    if (!items.length) {
      listEl.innerHTML = `<div class="empty-state-box" style="padding:20px"><div class="empty-state-icon">🔥</div><strong>${pl ? "Brak zapisanych sesji suszenia" : "No drying sessions recorded yet"}</strong><div class="muted-line">${pl ? "Uruchom suszarkę lub zapisz ręczne suszenie na karcie wybranej szpuli — każdy wpis pojawi się tutaj." : "Start a dryer timer or log drying from any spool card — every session appears here."}</div></div>`;
      return;
    }
    listEl.innerHTML = items
      .map((l) => {
        const dotCls = isDarkHexColor(l.hex) ? " dark-spool-ring" : "";
        const filLbl = l.filament_label || `${l.material || "PLA"} ${l.subtype || ""} ${l.color_name || ""}`.replace(/\s+/g, " ").trim();
        return `<div class="log-item">
          <div style="display:flex;align-items:center;gap:10px;min-width:0;flex:1">
            <span class="bd-dot${dotCls}" style="background:${esc(l.hex || "#64748b")};width:14px;height:14px;flex-shrink:0"></span>
            <div style="min-width:0">
              <div><strong>#${Number(l.spool_id)} ${esc(filLbl)}</strong> <span class="slot-tag" style="margin-left:4px">${Number(l.duration_hours || 0).toFixed(1)}h${l.temp_c ? ` @ ${window.fmtTemp(Number(l.temp_c), 0)}` : ""}</span></div>
              <div class="muted-line">${fmtDate(l.dried_at)}${l.notes ? ` • ${esc(l.notes)}` : ""}</div>
            </div>
          </div>
          <div class="btn-row" style="flex-shrink:0">
            <button type="button" class="btn btn-danger-ghost btn-sm" title="${pl ? "Usuń wpis suszenia" : "Delete drying entry"}" onclick="removeGlobalDryingLog(${Number(l.id)}, ${Number(l.spool_id)})">🗑️</button>
          </div>
        </div>`;
      })
      .join("");
  } catch (err) {
    listEl.innerHTML = `<div class="muted-line">${esc(err?.message || "Failed to load drying history")}</div>`;
  }
};

window.clearPcDryingHistory = async () => {
  const pl = isPlLang();
  const selVal = document.getElementById("pc-drying-spool-filter")?.value || "";
  const msg = selVal
    ? (pl ? `Wyczyścić historię suszenia szpuli #${selVal}?` : `Clear drying history for spool #${selVal}?`)
    : (pl ? "Wyczyścić całą historię suszenia wszystkich szpul?" : "Clear entire drying history for all spools?");
  if (!confirm(msg)) return;
  try {
    await api("/api/drying-logs/clear", {
      method: "POST",
      body: JSON.stringify(selVal ? { spool_id: Number(selVal) } : {}),
    });
    toast(pl ? "🧹 Wyczyszczono historię suszenia." : "🧹 Drying history cleared.");
    await loadPcGlobalDryingHistory();
    loadDashboard();
  } catch (err) {
    toast("⚠️ " + (err?.message || err), "error");
  }
};

window.removeGlobalDryingLog = async (logId, spoolId) => {
  const pl = isPlLang();
  try {
    await api(`/api/drying-logs/${Number(logId)}`, { method: "DELETE" });
    toast(pl ? "🗑️ Usunięto wpis z historii suszenia." : "🗑️ Drying history entry deleted.");
    await loadPcGlobalDryingHistory();
    if (spoolId && $("#dry-spool-id")?.value && Number($("#dry-spool-id").value) === Number(spoolId)) {
      refreshDryingLogsList(spoolId);
    }
    loadDashboard();
  } catch (err) {
    toast("⚠️ " + (err?.message || err), "error");
  }
};

window.setPcModelsSub = (sub) => {
  if (sub === "rpg") {
    window.switchTab("rpg");
    return;
  }
  const allowed = ["search", "picks", "radar"];
  const target = allowed.includes(sub) ? sub : "search";
  state._modelsSub = target;
  document.querySelectorAll("#models-subtabs [data-models-sub]").forEach((b) => {
    b.classList.toggle("active", b.dataset.modelsSub === target);
  });
  allowed.forEach((key) => {
    document.getElementById(`models-pane-${key}`)?.classList.toggle("hidden", key !== target);
  });
};

window.syncPcSidebarSubGroups = () => {
  const activeTab = state.activeTab || "dashboard";
  document.querySelectorAll(".nav-sub-group[data-parent-tab]").forEach((grp) => {
    const parent = grp.dataset.parentTab;
    const isOpen = parent === activeTab && !(parent === "studio" && (state._studioSub === "queue" || state._studioSub === "gcode"));
    grp.classList.toggle("open", isOpen);
  });
  const activeMap = {
    spools: state._spoolsSub || "inventory",
    studio: state._studioSub || "library",
    maintenance: state._maintSub || "orders",
    settings: state._settingsCat || "printers",
  };
  document.querySelectorAll(".nav-sub-btn[data-sub-target]").forEach((btn) => {
    const [p, sub] = String(btn.dataset.subTarget || "").split(":");
    btn.classList.toggle("active", p === activeTab && activeMap[p] === sub);
  });
};

window.setPcStudioSub = (sub) => {
  const allowed = ["library", "queue", "slicers", "ams_swap", "gcode", "cheatsheets", "sdcard"];
  const target = allowed.includes(sub) ? sub : "library";
  state._studioSub = target;
  document.querySelectorAll("#studio-subtabs [data-studio-sub]").forEach((b) => {
    b.classList.toggle("active", b.dataset.studioSub === target);
  });
  allowed.forEach((key) => {
    document.getElementById(`studio-pane-${key}`)?.classList.toggle("hidden", key !== target);
  });
  if (state.activeTab === "studio") {
    document.querySelector('.nav-tab[data-tab="studio"]')?.classList.toggle("active", target !== "queue" && target !== "gcode");
    document.getElementById("nav-btn-queue")?.classList.toggle("active", target === "queue");
    document.getElementById("nav-btn-gcode")?.classList.toggle("active", target === "gcode");
  }
  window.syncPcSidebarSubGroups();
  if (target === "gcode" && typeof window.initGcodeStudioTab === "function") {
    window.initGcodeStudioTab();
  }
  if (target === "ams_swap" && typeof window.initPcAmsSwapPane === "function") {
    window.initPcAmsSwapPane();
  }
};

window.jumpToPcQueue = () => {
  state._studioSub = "queue";
  window.switchTab("studio");
  window.setPcStudioSub("queue");
};

window.jumpToPcGcodeStudio = () => {
  state._studioSub = "gcode";
  window.switchTab("studio");
  window.setPcStudioSub("gcode");
};

window.jumpToPcAmsSwap = () => {
  state._studioSub = "ams_swap";
  window.switchTab("studio");
  window.setPcStudioSub("ams_swap");
};

window.submitPcQuickQueueJob = async () => {
  const pl = isPlLang();
  const title = ($("#inp-pc-q-title")?.value || "").trim();
  if (!title) return;
  const grams = Math.max(0, parseFloat($("#inp-pc-q-grams")?.value || "0") || 0);
  const mins = Math.max(0, parseFloat($("#inp-pc-q-mins")?.value || "0") || 0);
  const spoolRaw = $("#sel-pc-q-spool")?.value || "";
  const clientName = ($("#inp-pc-q-client")?.value || "").trim();
  const nightOff = Boolean($("#chk-pc-q-night")?.checked);
  try {
    const qPayload = {
      title,
      platform: "manual",
      estimated_grams: grams,
      estimated_seconds: Math.round(mins * 60),
      client_name: clientName,
      night_auto_off: nightOff,
    };
    if (spoolRaw) qPayload.spool_id = Number(spoolRaw);
    await api("/api/queue", {
      method: "POST",
      body: JSON.stringify(qPayload),
    });
    if ($("#inp-pc-q-title")) $("#inp-pc-q-title").value = "";
    if ($("#inp-pc-q-grams")) $("#inp-pc-q-grams").value = "";
    if ($("#inp-pc-q-mins")) $("#inp-pc-q-mins").value = "";
    if ($("#inp-pc-q-client")) $("#inp-pc-q-client").value = "";
    if ($("#chk-pc-q-night")) $("#chk-pc-q-night").checked = false;
    toast(pl ? "📋 Dodano zadanie do Kolejki wydruków!" : "📋 Added job to Print Queue!");
    await loadBambuStudioTab();
    loadDashboard();
  } catch (err) {
    toast(err.message || String(err), "error");
  }
};

window.setPcMaintSub = (sub) => {
  const allowed = ["orders", "service", "analytics"];
  const target = allowed.includes(sub) ? sub : "orders";
  state._maintSub = target;
  document.querySelectorAll("#maint-subtabs [data-maint-sub]").forEach((b) => {
    b.classList.toggle("active", b.dataset.maintSub === target);
  });
  allowed.forEach((key) => {
    document.getElementById(`maint-pane-${key}`)?.classList.toggle("hidden", key !== target);
  });
  window.syncPcSidebarSubGroups();
};

window.setPcSettingsCat = (cat) => {
  const target = String(cat || "printers");
  state._settingsCat = target;
  const fInp = document.getElementById("settings-inline-filter");
  if (fInp && fInp.value) fInp.value = "";
  document.getElementById("settings-filter-empty")?.classList.add("hidden");
  document.querySelectorAll("#settings-cat-bar [data-set-filter]").forEach((b) => {
    b.classList.toggle("active", b.dataset.setFilter === target);
  });
  const resolveCat = (card) => {
    if (card.dataset && card.dataset.settingsCat) return card.dataset.settingsCat;
    if (card.id === "gamification-reorder-card" || card.querySelector("#form-notifications") || card.querySelector("#form-settings")) return "workshop";
    if (card.querySelector("#btn-backup-run-now") || card.querySelector("#sel-update-channel")) return "backups";
    if (card.querySelector("#apk-qr-img") || card.querySelector("#btn-export-all-slicers-set")) return "slicers";
    if (card.querySelector("#form-ai-guard") || card.querySelector("#form-smart-plug")) return "ai";
    if (card.id === "card-bambu-cloud" || card.querySelector("#btn-add-printer-fleet")) return "printers";
    return "all";
  };
  document.querySelectorAll("#tab-settings .settings-grid > .card").forEach((card) => {
    if (card.id === "card-bambu-cloud") return;
    const c = resolveCat(card);
    card.classList.toggle("hidden", target !== "all" && c !== target);
  });
  syncBambuCloudCardVisibility();
  window.syncPcSidebarSubGroups();
};

window.filterPcSettingsCards = (rawQ) => {
  const q = String(rawQ || "").trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  document.querySelectorAll("#tab-settings .settings-search-hit").forEach((el) => el.classList.remove("settings-search-hit"));
  if (!q) {
    document.querySelectorAll("#tab-settings details[data-search-opened='1']").forEach((det) => {
      det.open = false;
      delete det.dataset.searchOpened;
    });
    window.setPcSettingsCat(state._settingsCat || "printers");
    return;
  }
  const tokens = q.split(/\s+/).filter(Boolean);
  let visibleCount = 0;
  document.querySelectorAll("#tab-settings .settings-grid > .card").forEach((card) => {
    const txt = (card.textContent || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const match = tokens.every((tk) => txt.includes(tk));
    card.classList.toggle("hidden", !match);
    if (match) {
      visibleCount++;
      card.querySelectorAll("details").forEach((det) => {
        const dTxt = (det.textContent || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
        if (tokens.every((tk) => dTxt.includes(tk))) {
          if (!det.open) det.dataset.searchOpened = "1";
          det.open = true;
        }
      });
      card.querySelectorAll("label, .kv-row").forEach((lbl) => {
        const lTxt = (lbl.textContent || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
        if (tokens.every((tk) => lTxt.includes(tk))) lbl.classList.add("settings-search-hit");
      });
    }
  });
  document.getElementById("settings-filter-empty")?.classList.toggle("hidden", visibleCount > 0);
};

window.setPcAmsSwapTool = (toolKey) => {
  const target = String(toolKey || "finisher");
  state._amsSwapTool = target;
  document.querySelectorAll("#pc-ams-swap-subtabs [data-ams-tool]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.amsTool === target);
  });
  const mapIds = {
    finisher: "card-ams-spool-finisher",
    refill: "card-ams-mqtt-refill",
    dryer: "card-ams-dryer-feed",
    pause: "card-ams-pause-swap",
    vrfid: "card-virtual-rfid-hub",
  };
  Object.entries(mapIds).forEach(([k, id]) => {
    document.getElementById(id)?.classList.toggle("hidden", k !== target);
  });
};

// --- AMS Multi-Color Continuation Suite (PC) ---
window.refreshPcAmsSpoofStatus = async () => {
  try {
    const res = await api("/api/ams/auto-refill-status");
    const active = Boolean(res?.active && res?.spoof);
    const pl = isPlLang();
    const sp = res?.spoof || {};
    const spoofedLbl = sp.spoofed_label || sp.backup_label || "A2";
    const peerLbl = sp.spoofed_side === "source" ? (sp.backup_label || "A2") : (sp.source_label || "A1");
    const autoRestTxt = sp.auto_restore_on_finish !== false
      ? (pl ? " (auto-przywrócenie po druku WŁ.)" : " (auto-restore after print ON)")
      : "";
    const txt = active
      ? (pl
        ? `⚡ Aktywny 0 g Auto-Refill: slot ${spoofedLbl} udaje ${peerLbl} (${sp.spoofed_type} #${String(sp.spoofed_color || "").slice(0, 6)})${autoRestTxt}.`
        : `⚡ Active 0 g Auto-Refill: slot ${spoofedLbl} mirrors ${peerLbl} (${sp.spoofed_type} #${String(sp.spoofed_color || "").slice(0, 6)})${autoRestTxt}.`)
      : "";
    ["#dash-ams-spoof-banner", "#ams-mqtt-active-pill"].forEach((sel) => {
      document.querySelector(sel)?.classList.toggle("hidden", !active);
    });
    ["#dash-ams-spoof-text", "#ams-mqtt-active-text"].forEach((sel) => {
      const el = document.querySelector(sel);
      if (el) el.textContent = txt;
    });
  } catch (err) {
    console.warn("refreshPcAmsSpoofStatus failed:", err);
  }
};

window.initPcAmsSwapPane = () => {
  const pl = isPlLang();
  const spools = (state.dashboard?.spools || []).filter((s) => !s.archived);
  const optsHtml = `<option value="">${pl ? "— Wybierz szpulę —" : "— Select spool —"}</option>` +
    spools.map((s) => {
      const rem = Math.round(Number(s.remaining_g ?? Math.max(0, (s.label_weight || 1000) - (s.weight_used || 0))));
      return `<option value="${Number(s.id)}" data-rem="${rem}">#${Number(s.id)} ${esc(s.brand || "")} ${esc(s.material || "")} ${esc(s.color_name || "")} (${rem} g)</option>`;
    }).join("");
  ["#sel-sf-source-spool", "#sel-sf-target-spool", "#sel-pswap-old-spool", "#sel-pswap-new-spool", "#sel-vrfid-spool", "#sel-df-spool"].forEach((sel) => {
    const el = document.querySelector(sel);
    if (!el) return;
    const prev = el.value;
    el.innerHTML = optsHtml;
    if (prev && Array.from(el.options).some((o) => o.value === prev)) el.value = prev;
  });
  // Dynamically populate ALL AMS slot selectors (supports multi-AMS B1..D4 & AMS HT, not only A1..A4!)
  const allSlots = Array.isArray(state.dashboard?.slots) ? state.dashboard.slots : [];
  const amsOnlySlots = allSlots.filter((sl) => !sl.is_external);
  const slotOptHtml = (sl) => {
    const val = `${Number(sl.ams_id)}:${Number(sl.slot_id)}`;
    const lbl = sl.title || `AMS ${Number(sl.ams_id) + 1} #${Number(sl.slot_id) + 1}`;
    const spLbl = sl.spool ? ` — ${sl.spool.material || ""} ${sl.spool.color_name || ""}`.trim() : "";
    return `<option value="${val}">${esc(lbl + (spLbl ? ` (${spLbl})` : ""))}</option>`;
  };
  if (amsOnlySlots.length > 0) {
    const amsHtml = amsOnlySlots.map(slotOptHtml).join("");
    const allHtml = allSlots.map(slotOptHtml).join("");
    ["#sel-sf-source-slot", "#sel-sf-target-slot", "#sel-refill-src-slot", "#sel-refill-bak-slot", "#sel-df-slot"].forEach((sel) => {
      const el = document.querySelector(sel);
      if (!el) return;
      const prev = el.value;
      el.innerHTML = amsHtml;
      if (prev && Array.from(el.options).some((o) => o.value === prev)) el.value = prev;
    });
    const sfSrcSlotEl = document.getElementById("sel-sf-source-slot");
    const sfTgtSlotEl = document.getElementById("sel-sf-target-slot");
    if (sfSrcSlotEl && sfTgtSlotEl && sfSrcSlotEl.value === sfTgtSlotEl.value && sfTgtSlotEl.options.length > 1) {
      sfTgtSlotEl.selectedIndex = 1;
    }
    ["#sel-pswap-slot", "#sel-vrfid-slot"].forEach((sel) => {
      const el = document.querySelector(sel);
      if (!el) return;
      const prev = el.value;
      el.innerHTML = allHtml || amsHtml;
      if (prev && Array.from(el.options).some((o) => o.value === prev)) el.value = prev;
    });
  }
  const srcSel = document.getElementById("sel-sf-source-spool");
  if (srcSel && !srcSel.dataset.wiredSf) {
    srcSel.dataset.wiredSf = "1";
    srcSel.addEventListener("change", () => {
      const opt = srcSel.options[srcSel.selectedIndex];
      const rem = opt?.dataset?.rem;
      if (rem !== undefined && rem !== "" && document.getElementById("inp-sf-remaining-g")) {
        document.getElementById("inp-sf-remaining-g").value = rem;
      }
    });
  }
  const fileInp = document.getElementById("inp-sf-3mf-file");
  const autoSel = document.getElementById("sel-sf-auto-source");
  if (fileInp && !fileInp.dataset.wiredSfAuto) {
    fileInp.dataset.wiredSfAuto = "1";
    fileInp.addEventListener("change", () => {
      if (fileInp.files?.[0] && autoSel) {
        const badge = document.getElementById("sf-auto-status");
        if (badge) {
          badge.className = "badge";
          badge.textContent = (isPlLang() ? "📁 Plik ręczny: " : "📁 Manual file: ") + fileInp.files[0].name;
        }
      }
    });
  }
  if (autoSel && !autoSel.dataset.wiredSfAuto) {
    autoSel.dataset.wiredSfAuto = "1";
    autoSel.addEventListener("change", () => {
      if (autoSel.value && fileInp) fileInp.value = "";
    });
  }
  const livePct = Number(state.dashboard?.printer?.progress_pct ?? state.dashboard?.printer?.progress ?? 0);
  const pctInp = document.getElementById("inp-pswap-pct");
  if (pctInp && livePct > 0 && livePct < 100) pctInp.value = String(Math.round(livePct));
  window.refreshPcAmsSpoofStatus();
  if (typeof window.setPcAmsSwapTool === "function") window.setPcAmsSwapTool(state._amsSwapTool || "finisher");
  const plSwap = isPlLang();
  const amsTabLbls = {
    "btn-amst-finisher": plSwap ? "🥇 Spool-Finisher .3mf" : "🥇 Spool-Finisher .3mf",
    "btn-amst-refill": plSwap ? "⚡ 0 g Auto-Refill" : "⚡ 0 g Auto-Refill",
    "btn-amst-dryer": plSwap ? "🔥 Podajnik suszarki" : "🔥 Dryer Feed",
    "btn-amst-pause": plSwap ? "🔄 Podmiana w pauzie" : "🔄 Pause Swap",
    "btn-amst-vrfid": plSwap ? "📡 Wirtualny RFID" : "📡 Virtual RFID",
  };
  Object.entries(amsTabLbls).forEach(([id, txt]) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  });
  if (typeof window.refreshPcSpoolFinisherCandidates === "function") window.refreshPcSpoolFinisherCandidates(false);
  if (typeof window.localizePcVirtualRfidHub === "function") window.localizePcVirtualRfidHub();
  if (typeof window.refreshPcAmsLiteStatus === "function") window.refreshPcAmsLiteStatus();
  if (typeof window.refreshPcDryerFeedStatus === "function") window.refreshPcDryerFeedStatus();
};

function _parsePcSfSlotIdx(val, fallback = 0) {
  const s = String(val ?? "").trim();
  if (!s) return fallback;
  if (s.includes(":")) {
    const [a, b] = s.split(":").map(Number);
    if (Number.isFinite(a) && Number.isFinite(b) && a >= 0 && b >= 0) {
      return Math.max(0, Math.min(15, a * 4 + b));
    }
  }
  const n = Number(s);
  return Number.isFinite(n) ? Math.max(0, Math.min(15, Math.trunc(n))) : fallback;
}

window.refreshPcSpoolFinisherCandidates = async (showToast = false) => {
  const pl = isPlLang();
  const sel = document.getElementById("sel-sf-auto-source");
  const badge = document.getElementById("sf-auto-status");
  if (!sel) return [];
  try {
    const res = await api("/api/ams/spool-finisher/candidates");
    const cands = Array.isArray(res?.candidates) ? res.candidates : [];
    const prev = sel.value;
    if (!cands.length) {
      sel.innerHTML = `<option value="">${pl ? "— Brak wykrytych pociętych .gcode.3mf (użyj FTPS lub wybierz plik poniżej) —" : "— No sliced .gcode.3mf detected yet (pull via FTPS or pick file below) —"}</option>`;
      if (badge) {
        badge.className = "badge warn";
        badge.textContent = pl ? "0 wykrytych .gcode.3mf" : "0 .gcode.3mf detected";
      }
      if (showToast) toast(pl ? "ℹ️ Brak wykrytych pociętych .gcode.3mf w Bibliotece, Pobranych ani cache." : "ℹ️ No sliced .gcode.3mf found in Library, Downloads, or cache.");
      return [];
    }
    sel.innerHTML = cands.map((c, idx) => {
      const srcLbl = pl ? (c.source_label_pl || c.source) : (c.source_label_en || c.source);
      const gTxt = Number(c.total_grams || 0) > 0 ? ` • ${Number(c.total_grams).toFixed(1)} g` : "";
      const tag = c.is_active_job ? (pl ? " [AKTYWNY]" : " [ACTIVE]") : (idx === 0 ? (pl ? " [NAJNOWSZY]" : " [LATEST]") : "");
      return `<option value="${esc(c.token)}">${esc(srcLbl)} — ${esc(c.filename)}${esc(gTxt)}${esc(tag)}</option>`;
    }).join("");
    if (prev && cands.some((c) => c.token === prev)) {
      sel.value = prev;
    } else {
      sel.value = cands[0].token;
    }
    if (badge) {
      badge.className = "badge ok";
      badge.textContent = pl ? `✅ Wykryto ${cands.length} plik(ów) .gcode.3mf` : `✅ ${cands.length} .gcode.3mf ready`;
    }
    if (showToast) toast(pl ? `✅ Wykryto ${cands.length} pociętych plików .gcode.3mf!` : `✅ Found ${cands.length} sliced .gcode.3mf file(s)!`);
    return cands;
  } catch (err) {
    if (badge) {
      badge.className = "badge warn";
      badge.textContent = pl ? "⚠️ Błąd skanowania" : "⚠️ Scan error";
    }
    if (showToast) toast("⚠️ " + (err.message || err), "error");
    return [];
  }
};

window.autoImportLatestPcSpoolFinisher = async () => {
  const pl = isPlLang();
  const fileInp = document.getElementById("inp-sf-3mf-file");
  if (fileInp) fileInp.value = "";
  const cands = await window.refreshPcSpoolFinisherCandidates(false);
  if (!cands.length) {
    toast(pl ? "⚠️ Brak pociętego .gcode.3mf — kliknij «Pobierz z drukarki (FTPS)» lub wybierz plik z dysku." : "⚠️ No sliced .gcode.3mf detected — click 'Pull from Printer (FTPS)' or pick a file from disk.", "error");
    return;
  }
  const sel = document.getElementById("sel-sf-auto-source");
  if (sel && !sel.value) sel.value = cands[0].token;
  // Auto-fill remaining_g from the spool loaded in selected source AMS slot if user didn't enter grams yet
  const remEl = document.getElementById("inp-sf-remaining-g");
  const srcSpoolEl = document.getElementById("sel-sf-source-spool");
  if (remEl && !remEl.value && (!srcSpoolEl || !srcSpoolEl.value)) {
    const slotVal = String(document.getElementById("sel-sf-source-slot")?.value || "0:0");
    const [sa, ss] = slotVal.includes(":") ? slotVal.split(":").map(Number) : [0, Number(slotVal) || 0];
    const matchedSlot = (state.dashboard?.slots || []).find((sl) => Number(sl.ams_id) === sa && Number(sl.slot_id) === ss && sl.spool);
    if (matchedSlot?.spool) {
      if (srcSpoolEl && Array.from(srcSpoolEl.options).some((o) => String(o.value) === String(matchedSlot.spool.id))) {
        srcSpoolEl.value = String(matchedSlot.spool.id);
      }
      const remCalc = Math.max(1, Math.round(Number(matchedSlot.spool.remaining_g ?? ((matchedSlot.spool.label_weight || 1000) - (matchedSlot.spool.weight_used || 0)))));
      remEl.value = String(remCalc);
    } else if (srcSpoolEl && srcSpoolEl.options.length > 1) {
      srcSpoolEl.selectedIndex = 1;
      const remAttr = srcSpoolEl.options[1]?.dataset?.rem;
      if (remAttr) remEl.value = remAttr;
    }
  }
  toast(pl ? `⚡ Zaimportowano automatycznie: ${cands[0].filename}` : `⚡ Auto-imported: ${cands[0].filename}`);
  await window.analyzePcSpoolFinisher();
};

window.fetchPcSpoolFinisherFromPrinter = async () => {
  const pl = isPlLang();
  const btn = document.getElementById("btn-sf-fetch-printer");
  const prevTxt = btn?.textContent || "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = pl ? "⏳ Pobieranie FTPS…" : "⏳ Pulling FTPS…";
  }
  try {
    const res = await api("/api/ams/spool-finisher/import-from-printer", { method: "POST", body: "{}" });
    const cand = res?.candidate;
    if (cand?.token) {
      const fileInp = document.getElementById("inp-sf-3mf-file");
      if (fileInp) fileInp.value = "";
      await window.refreshPcSpoolFinisherCandidates(false);
      const sel = document.getElementById("sel-sf-auto-source");
      if (sel) sel.value = cand.token;
      toast(pl ? `📡 Pobrano z drukarki: ${cand.filename}` : `📡 Pulled from printer: ${cand.filename}`);
      const remVal = document.getElementById("inp-sf-remaining-g")?.value || "";
      const srcSid = document.getElementById("sel-sf-source-spool")?.value || "";
      if (remVal || srcSid) await window.analyzePcSpoolFinisher();
    }
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = prevTxt;
    }
  }
};

window.analyzePcSpoolFinisher = async () => {
  const pl = isPlLang();
  const fileInp = document.getElementById("inp-sf-3mf-file");
  const file = fileInp?.files?.[0];
  const autoTok = document.getElementById("sel-sf-auto-source")?.value || "";
  const box = document.getElementById("sf-result-box");
  if (!file && !autoTok) {
    toast(pl ? "⚠️ Wybierz plik z listy Auto-Import, pobierz z drukarki (FTPS) lub wskaż .gcode.3mf z dysku." : "⚠️ Pick a file from Auto-Import, pull via FTPS, or choose a sliced .gcode.3mf from disk.", "error");
    return;
  }
  const fd = new FormData();
  if (file) {
    fd.append("file", file);
  } else {
    fd.append("source_token", autoTok);
  }
  const srcSid = document.getElementById("sel-sf-source-spool")?.value || "";
  const remVal = document.getElementById("inp-sf-remaining-g")?.value || "";
  if (srcSid) fd.append("source_spool_id", srcSid);
  if (remVal !== "") fd.append("remaining_g", remVal);
  fd.append("source_slot_idx", String(_parsePcSfSlotIdx(document.getElementById("sel-sf-source-slot")?.value, 0)));
  fd.append("safety_margin_g", document.getElementById("inp-sf-margin-g")?.value || "6");
  try {
    const r = await fetch("/api/ams/spool-finisher/analyze", { method: "POST", body: fd });
    const d = await r.json();
    if (!r.ok || !d.ok) throw new Error(d.detail || d.error || "Analysis failed");
    if (box) {
      box.classList.remove("hidden", "ok", "warn");
      const srcNote = d.filename ? `<div class="muted-line" style="font-size:0.78rem;margin-bottom:4px">📄 ${esc(d.filename)}</div>` : "";
      if (!d.switch_needed) {
        box.classList.add("ok");
        box.innerHTML = srcNote + (pl
          ? `✅ <strong>Wystarczy filamentu na szpuli źródłowej!</strong> Projekt wymaga <strong>${d.total_source_g} g</strong>, a masz <strong>${d.remaining_g} g</strong> (zostanie ok. ${d.source_leftover_g} g). Przełączenie koloru nie jest konieczne.`
          : `✅ <strong>Enough filament on source spool!</strong> Print needs <strong>${d.total_source_g} g</strong> and you have <strong>${d.remaining_g} g</strong> (~${d.source_leftover_g} g left). No color switch needed.`);
      } else {
        box.classList.add("warn");
        box.innerHTML = srcNote + (pl
          ? `🔀 <strong>Przełączenie zaplanowane na warstwie ${d.switch_layer} / ${d.total_layers} (${d.switch_pct}%)</strong><br>Ze szpuli źródłowej zejdzie <strong>${d.source_used_before_switch_g} g</strong> (bezpieczny zapas: ${d.source_leftover_g} g), a ze slotu docelowego <strong>${d.target_used_after_switch_g} g</strong>. Kliknij <em>Zbuduj i pobierz</em>, aby wygenerować gotowy .gcode.3mf!`
          : `🔀 <strong>Cutover planned at layer ${d.switch_layer} / ${d.total_layers} (${d.switch_pct}%)</strong><br>Source spool uses <strong>${d.source_used_before_switch_g} g</strong> (safety leftover: ${d.source_leftover_g} g), target slot continues with <strong>${d.target_used_after_switch_g} g</strong>. Click <em>Build &amp; Download</em> to generate the ready .gcode.3mf!`);
      }
    }
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

function renderMqttAuthLockBanner(pr) {
  const pl = isPlLang();
  const banner = document.getElementById("mqtt-auth-lock-banner");
  const modeSel = document.getElementById("sel-mqtt-cloud-safe-mode");
  const badge = document.getElementById("mqtt-cloud-safe-status-badge");
  const lblTitle = document.getElementById("lbl-mqtt-cloud-safe-title");
  const lblSub = document.getElementById("lbl-mqtt-cloud-safe-sub");
  const retryBtn = document.getElementById("btn-mqtt-retry-writes");
  const mode = String(pr?.mqtt_cloud_safe_mode || "auto").toLowerCase();
  const restricted = Boolean(pr?.mqtt_write_restricted || pr?.mqtt_write_blocked || mode === "on");
  const authFwSuspected = Boolean(pr?.auth_locked_fw_suspected || pr?.mqtt_capabilities?.auth_locked_fw_suspected);
  const fwStr = String(pr?.firmware_version || pr?.mqtt_capabilities?.firmware_version || "").trim();
  if (modeSel && modeSel.value !== mode) modeSel.value = mode;
  if (lblTitle) lblTitle.textContent = pl ? "🛡️ Tryb sterowania Bambu MQTT" : "🛡️ Bambu MQTT Control Mode";
  if (lblSub) {
    const fwNote = fwStr
      ? (authFwSuspected
          ? (pl ? ` Wykryto firmware ${fwStr} z Bambu Authorization Control — bez LAN Developer Mode drukarka wymaga trybu Cloud-Safe.` : ` Detected firmware ${fwStr} with Bambu Authorization Control — without LAN Developer Mode, use Cloud-Safe.`)
          : (pl ? ` Wykryto firmware ${fwStr}.` : ` Detected firmware ${fwStr}.`))
      : "";
    lblSub.textContent = (pl
      ? "Światło LED (ledctrl), Telemetria, Kamera, FTPS, Licznik gramów, Spool-Finisher 3MF i Podajnik z suszarki (programowy) działają zawsze — nawet na zablokowanym firmware w chmurze."
      : "Chamber LED (ledctrl), Telemetry, Camera, FTPS, Gram Tracking, Spool-Finisher 3MF & software Dryer Feed Bypass always work — even on locked Cloud firmware.") + fwNote;
  }
  if (retryBtn) retryBtn.textContent = pl ? "🔄 Ponów zapis MQTT" : "🔄 Retry Writes";
  const livePill = document.getElementById("live-mqtt-mode-pill");
  const isBambu = String(pr?.driver_type || "bambu").toLowerCase() === "bambu";
  const badgeText = restricted
    ? (pl ? "🛡️ Cloud-Safe (LED + Odczyt)" : "🛡️ Cloud-Safe (LED + Read)")
    : mode === "off"
      ? (pl ? "🔓 Pełny LAN (Developer Mode)" : "🔓 Full LAN (Developer Mode)")
      : authFwSuspected
        ? (pl ? "⚠️ Auto (Nowy FW • Cloud-Safe zalecany)" : "⚠️ Auto (Auth FW • Cloud-Safe advised)")
        : (pl ? "✅ Auto LAN (Pełny MQTT)" : "✅ Auto LAN (Full MQTT)");
  const badgeCls = (restricted || (mode === "auto" && authFwSuspected)) ? "badge warn" : "badge";
  if (badge) {
    badge.className = badgeCls;
    badge.textContent = badgeText;
  }
  if (livePill) {
    if (!isBambu) {
      livePill.classList.add("hidden");
    } else {
      livePill.classList.remove("hidden");
      livePill.className = badgeCls;
      livePill.textContent = badgeText;
      livePill.title = pl
        ? "Aktualny tryb połączenia Bambu MQTT (kliknij, aby zmienić w Ustawieniach)"
        : "Current Bambu MQTT control mode (click to change in Settings)";
    }
  }
  const matSum = document.getElementById("lbl-pc-mqtt-matrix-sum");
  const matBody = document.getElementById("pc-mqtt-mode-matrix-body");
  if (matSum) {
    matSum.textContent = pl
      ? "📋 Co działa w jakim trybie? (🛡️ Cloud-Safe vs 🔓 Pełny LAN Developer Mode vs 📴 Offline)"
      : "📋 What works in each mode? (🛡️ Cloud-Safe vs 🔓 Full LAN Developer Mode vs 📴 Offline)";
  }
  if (matBody) {
    const rows = pl
      ? [
          ["Telemetria Live, Temp., Warstwy, Oś zmian koloru, Licznik gramów", "✅ 100%", "✅ 100%", "✅ (Cloud / Cache)"],
          ["💡 Światło LED komory / głowicy (ledctrl)", "✅ 100% (bez błędów!)", "✅ 100%", "—"],
          ["📷 Kamera na żywo + AI Spaghetti Guard (alerty)", "✅ 100% (alerty)", "✅ 100% (+ auto-pauza)", "—"],
          ["🌲 G-code Studio (124 profile Anti-Knock, 27 filamentów, .3mf, Melodie)", "✅ 100%", "✅ 100%", "✅ 100% (Offline)"],
          ["❄️⚡ Hybrydowe Chłodzenie Stołu (G-code + LAN MQTT razem!)", "✅ Czasówka G-code + alert termistora", "✅ G-code + dogaszenie MQTT do dokładnej °C", "✅ Autonomiczna czasówka G-code"],
          ["❄️ Chłodzenie pasywne na A1/A1 mini", "Gdy Cloud-Safe lub model >175/251 mm (brak miejsca nad wydrukiem na P1)", "Tylko gdy model dotyka sufitu (>175/251 mm — P1 nie wyje nad czyścikiem!)", "Chłodzenie w G-code działa zawsze"],
          ["⏸️ Pauza / Stop / Prędkość / Ruch osi / Ręczny nawiew MQTT", "🔒 Zablokowane (1-klik Bambu Handy)", "✅ 100%", "—"],
          ["🔀 Kontynuacja końcówki szpuli (AMS Swap)", "✅ Spool-Finisher .3mf + Podajnik Suszarki", "✅ 1-klik MQTT + Spool-Finisher .3mf", "✅ Spool-Finisher .3mf"],
          ["🔌 Gniazdko Smart Plug, Kopie zapasowe, Powiadomienia, Wycena", "✅ 100%", "✅ 100%", "✅ 100%"],
        ]
      : [
          ["Live Telemetry, Temps, Layers, Color-Change Timeline, Gram Tracking", "✅ 100%", "✅ 100%", "✅ (Cloud / Cache)"],
          ["💡 Chamber / Toolhead LED Light (ledctrl)", "✅ 100% (popup-free!)", "✅ 100%", "—"],
          ["📷 Live Camera + AI Spaghetti Guard", "✅ 100% (alerts)", "✅ 100% (+ auto-pause)", "—"],
          ["🌲 G-code Studio (124 Anti-Knock profiles, 27 filaments, .3mf, Melodies)", "✅ 100%", "✅ 100%", "✅ 100% (Offline)"],
          ["❄️⚡ Hybrid Dual-Mode Bed Cooling (G-code + LAN MQTT together!)", "✅ G-code timer + thermistor alert", "✅ G-code + MQTT top-up to exact °C", "✅ Autonomous G-code timer"],
          ["❄️ Silent passive cooldown on A1/A1 mini", "When Cloud-Safe or tall model >175/251 mm (no overhead clearance for P1)", "Only on ceiling-tall models (>175/251 mm — avoids screaming P1 over wiper!)", "G-code cooling always runs"],
          ["⏸️ Pause / Stop / Speed / Axis Jog / Manual MQTT Fan", "🔒 Blocked (use 1-tap Bambu Handy)", "✅ 100%", "—"],
          ["🔀 Low-Spool Continuation (AMS Swap)", "✅ Spool-Finisher .3mf + Dryer Feed", "✅ 1-click MQTT + Spool-Finisher .3mf", "✅ Spool-Finisher .3mf"],
          ["🔌 Smart Plug, Backups, Notifications, Quote Calculator", "✅ 100%", "✅ 100%", "✅ 100%"],
        ];
    matBody.innerHTML = `<table class="data-table" style="font-size:0.78rem;width:100%">
      <thead><tr>
        <th>${esc(pl ? "Funkcja" : "Feature")}</th>
        <th>🛡️ ${esc(pl ? "Cloud-Safe (Nowy FW)" : "Cloud-Safe (Auth FW)")}</th>
        <th>🔓 ${esc(pl ? "Pełny LAN (Dev Mode)" : "Full LAN (Dev Mode)")}</th>
        <th>📴 ${esc(pl ? "PC Wyłączony / Offline" : "PC Off / Offline")}</th>
      </tr></thead>
      <tbody>${rows.map(([f, a, b, c]) => `<tr><td><strong>${esc(f)}</strong></td><td>${esc(a)}</td><td>${esc(b)}</td><td>${esc(c)}</td></tr>`).join("")}</tbody>
    </table>`;
  }
  if (!banner) return;
  if (!isBambu || !restricted) {
    banner.classList.add("hidden");
    banner.innerHTML = "";
    return;
  }
  banner.classList.remove("hidden");
  const srcNote = pr?.mqtt_write_blocked_source === "hms_0500_0500_0001_0007"
    ? "HMS 0500_0500_0001_0007"
    : (mode === "on" ? (pl ? "tryb ręczny Cloud-Safe" : "manual Cloud-Safe") : "Bambu Authorization Control");
  banner.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;width:100%">
      <div style="min-width:220px;flex:1;font-size:0.84rem;line-height:1.45">
        <strong>🛡️ ${pl ? "Tryb Cloud-Safe aktywny" : "Cloud-Safe Mode Active"}</strong>
        <span class="badge warn" style="margin-left:6px">${esc(srcNote)}</span>
        <div class="muted-line" style="margin-top:4px;font-size:0.79rem">
          ${pl
            ? "✅ Działają w 100% bez błędów: <strong>💡 Światło LED (ledctrl)</strong>, Telemetria na żywo, Kamera, FTPS, Licznik gramów, Spool-Finisher 3MF (→ Bambu Connect), Podajnik z suszarki i Smart Plug. Zablokowane komendy zapisu MQTT zostały wyciszone (zero popupów na drukarce)."
            : "✅ Working 100% popup-free: <strong>💡 Chamber LED (ledctrl)</strong>, Live Telemetry, Camera, FTPS, Gram Tracking, Spool-Finisher 3MF (→ Bambu Connect), Software Dryer Feed Bypass &amp; Smart Plug. Restricted MQTT write packets are muted so the printer never pops up errors."}
        </div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button type="button" class="btn btn-secondary btn-sm" onclick="setPcMqttCloudSafeMode('auto', true)">🔄 ${pl ? "Ponów zapis MQTT" : "Retry MQTT Writes"}</button>
        <button type="button" class="btn btn-ghost btn-sm" onclick="switchTab('settings');setPcSettingsCat('printers')">⚙️ ${pl ? "Ustawienia MQTT" : "MQTT Settings"}</button>
      </div>
    </div>
  `;
}

window.setPcMqttCloudSafeMode = async (mode, clearBlock = false) => {
  const pl = isPlLang();
  try {
    const res = await api("/api/printer/mqtt-cloud-safe", {
      method: "POST",
      body: JSON.stringify({ mode: String(mode || "auto"), clear_block: Boolean(clearBlock) }),
    });
    await loadDashboard();
    toast(
      res.mqtt_write_restricted
        ? (pl ? "🛡️ Włączono tryb Cloud-Safe (LED + odczyt, zero błędów na drukarce)" : "🛡️ Cloud-Safe mode enabled (LED + read-only, zero popups)")
        : (pl ? "🔄 Odblokowano pełne komendy MQTT (Auto / Developer Mode)" : "🔄 MQTT writes re-enabled (Auto / Developer Mode)")
    );
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.openInBambuConnect = async (localFilePath, displayName, fallbackUrl) => {
  const pl = isPlLang();
  try {
    const res = await api("/api/printer/bambu-connect-open", {
      method: "POST",
      body: JSON.stringify({
        file_path: String(localFilePath || ""),
        name: String(displayName || ""),
        launch_local: true,
      }),
    });
    if (res && res.launched_local) {
      toast(pl ? "🚀 Otwarto plik w Bambu Connect!" : "🚀 Opened file in Bambu Connect!");
      return;
    }
    if (res && res.bambu_connect_url) {
      window.location.href = res.bambu_connect_url;
      return;
    }
  } catch (err) {
    console.warn("openInBambuConnect fallback:", err);
  }
  if (fallbackUrl) {
    window.location.href = fallbackUrl;
  } else {
    toast(pl ? "⚠️ Zainstaluj oficjalną aplikację Bambu Connect, aby wysyłać pliki 1-klikiem." : "⚠️ Install official Bambu Connect to send files in 1 click.", "error");
  }
};

window.buildPcSpoolFinisher = async () => {
  const pl = isPlLang();
  const file = document.getElementById("inp-sf-3mf-file")?.files?.[0];
  const autoTok = document.getElementById("sel-sf-auto-source")?.value || "";
  const box = document.getElementById("sf-result-box");
  if (!file && !autoTok) {
    toast(pl ? "⚠️ Wybierz plik z listy Auto-Import, pobierz z drukarki (FTPS) lub wskaż .gcode.3mf z dysku." : "⚠️ Pick a file from Auto-Import, pull via FTPS, or choose a sliced .gcode.3mf from disk.", "error");
    return;
  }
  const fd = new FormData();
  if (file) {
    fd.append("file", file);
  } else {
    fd.append("source_token", autoTok);
  }
  const srcSid = document.getElementById("sel-sf-source-spool")?.value || "";
  const tgtSid = document.getElementById("sel-sf-target-spool")?.value || "";
  const remVal = document.getElementById("inp-sf-remaining-g")?.value || "";
  if (srcSid) fd.append("source_spool_id", srcSid);
  if (tgtSid) fd.append("target_spool_id", tgtSid);
  if (remVal !== "") fd.append("remaining_g", remVal);
  fd.append("source_slot_idx", String(_parsePcSfSlotIdx(document.getElementById("sel-sf-source-slot")?.value, 0)));
  fd.append("target_slot_idx", String(_parsePcSfSlotIdx(document.getElementById("sel-sf-target-slot")?.value, 1)));
  fd.append("safety_margin_g", document.getElementById("inp-sf-margin-g")?.value || "6");
  const autoLib = document.getElementById("chk-sf-auto-library") ? Boolean(document.getElementById("chk-sf-auto-library").checked) : true;
  fd.append("auto_import_library", autoLib ? "true" : "false");
  try {
    const r = await fetch("/api/ams/spool-finisher/build", { method: "POST", body: fd });
    const d = await r.json();
    if (!r.ok || !d.ok) throw new Error(d.detail || d.error || "Build failed");
    if (box) {
      box.classList.remove("hidden", "warn");
      box.classList.add("ok");
      const bcBtn = d.bambu_connect_url
        ? ` <button type="button" class="btn btn-secondary btn-sm" style="margin-top:8px" onclick="openInBambuConnect(${esc(JSON.stringify(d.local_file_path || ""))}, ${esc(JSON.stringify(d.output_filename || ""))}, ${esc(JSON.stringify(d.bambu_connect_url || ""))})">🚀 ${pl ? "Otwórz w Bambu Connect" : "Open in Bambu Connect"}</button>`
        : "";
      const libPill = d.library_imported
        ? ` <span class="badge ok" style="margin-top:8px">📚 ${pl ? "Zapisano w Bibliotece 3D" : "Saved to 3D Library"}</span>`
        : "";
      box.innerHTML = pl
        ? `🎉 <strong>Gotowe! Wygenerowano ${esc(d.output_filename)}</strong><br>Automatyczna zmiana <strong>${esc(d.source_slot_label)} → ${esc(d.target_slot_label)}</strong> na warstwie <strong>${d.switch_layer}/${d.total_layers} (${d.switch_pct}%)</strong> (${d.source_used_before_switch_g} g + ${d.target_used_after_switch_g} g).<br><div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center"><a href="${esc(d.download_url)}" class="btn btn-primary btn-sm" style="margin-top:8px;display:inline-flex;text-decoration:none">⬇️ Pobierz ${esc(d.output_filename)}</a>${bcBtn}${libPill}</div>`
        : `🎉 <strong>Ready! Generated ${esc(d.output_filename)}</strong><br>Automatic switch <strong>${esc(d.source_slot_label)} → ${esc(d.target_slot_label)}</strong> at layer <strong>${d.switch_layer}/${d.total_layers} (${d.switch_pct}%)</strong> (${d.source_used_before_switch_g} g + ${d.target_used_after_switch_g} g).<br><div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center"><a href="${esc(d.download_url)}" class="btn btn-primary btn-sm" style="margin-top:8px;display:inline-flex;text-decoration:none">⬇️ Download ${esc(d.output_filename)}</a>${bcBtn}${libPill}</div>`;
    }
    toast(pl ? "✅ Wygenerowano Spool-Finisher .gcode.3mf!" : "✅ Generated Spool-Finisher .gcode.3mf!");
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.activatePcAmsAutoRefill = async () => {
  const pl = isPlLang();
  const [sa, ss] = String(document.getElementById("sel-refill-src-slot")?.value || "0:0").split(":").map(Number);
  const [ba, bs] = String(document.getElementById("sel-refill-bak-slot")?.value || "0:1").split(":").map(Number);
  const disableRfid = Boolean(document.getElementById("chk-refill-disable-rfid")?.checked);
  const box = document.getElementById("ams-mqtt-result-box");
  try {
    const res = await api("/api/ams/auto-refill-bridge", {
      method: "POST",
      body: JSON.stringify({
        source_ams_id: sa,
        source_slot_id: ss,
        backup_ams_id: ba,
        backup_slot_id: bs,
        disable_rfid_read: disableRfid,
      }),
    });
    await window.refreshPcAmsSpoofStatus();
    if (box) {
      box.classList.remove("hidden", "ok", "warn");
      box.classList.add(res.warning ? "warn" : "ok");
      box.textContent = res.warning
        ? `⚠️ ${res.warning}`
        : (pl
          ? `✅ Slot ${res.spoof.backup_label} tymczasowo udaje ${res.spoof.source_label} (${res.spoof.spoofed_type}). Włącz Auto-Refill i puść wydruk!`
          : `✅ Slot ${res.spoof.backup_label} now mirrors ${res.spoof.source_label} (${res.spoof.spoofed_type}). Enable Auto-Refill and start printing!`);
    }
    toast(pl ? "⚡ Aktywowano mostek AMS Auto-Refill!" : "⚡ AMS Auto-Refill bridge activated!");
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.restorePcAmsAutoRefill = async () => {
  const pl = isPlLang();
  try {
    const res = await api("/api/ams/auto-refill-restore", { method: "POST" });
    await window.refreshPcAmsSpoofStatus();
    const box = document.getElementById("ams-mqtt-result-box");
    if (box) {
      box.classList.remove("hidden", "warn");
      box.classList.add("ok");
      box.textContent = res.restored
        ? (pl ? `↩️ Przywrócono prawdziwy kolor slotu ${res.restored_slot}!` : `↩️ Restored real color on slot ${res.restored_slot}!`)
        : (pl ? "Brak aktywnego mostka do przywrócenia." : "No active spoof bridge to restore.");
    }
    toast(res.restored ? (pl ? "↩️ Przywrócono kolor slotu AMS!" : "↩️ AMS slot color restored!") : (pl ? "Brak aktywnego mostka." : "No active bridge."));
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.submitPcPauseSpoolSwap = async () => {
  const pl = isPlLang();
  const [aid, sid] = String(document.getElementById("sel-pswap-slot")?.value || "0:0").split(":").map(Number);
  const oldIdRaw = document.getElementById("sel-pswap-old-spool")?.value || "";
  const newIdRaw = document.getElementById("sel-pswap-new-spool")?.value || "";
  const pctVal = Number(document.getElementById("inp-pswap-pct")?.value || 50);
  const finishOld = Boolean(document.getElementById("chk-pswap-finish-old")?.checked);
  if (!newIdRaw) {
    toast(pl ? "⚠️ Wybierz nową szpulę wkładaną w slot." : "⚠️ Select the replacement spool.", "error");
    return;
  }
  try {
    const res = await api("/api/printer/pause-spool-swap", {
      method: "POST",
      body: JSON.stringify({
        ams_id: aid,
        slot_id: sid,
        old_spool_id: oldIdRaw ? Number(oldIdRaw) : null,
        new_spool_id: Number(newIdRaw),
        finish_old_spool: finishOld,
        progress_pct: pctVal,
      }),
    });
    const box = document.getElementById("pswap-result-box");
    if (box) {
      box.classList.remove("hidden", "warn");
      box.classList.add("ok");
      const split = res.estimated_split || {};
      box.innerHTML = pl
        ? `✅ <strong>Podmieniono slot ${esc(res.slot_label)} przy ${split.progress_pct}%!</strong>${res.old_spool_finished ? " Stara szpula zarchiwizowana (0 g + samokalibracja)." : ""} Po zakończeniu druku nowa szpula zostanie obciążona tylko pozostałą częścią (${100 - Number(split.progress_pct || 0)}%).`
        : `✅ <strong>Swapped slot ${esc(res.slot_label)} at ${split.progress_pct}%!</strong>${res.old_spool_finished ? " Depleted spool archived (0 g + self-calibration)." : ""} When print completes, only the remaining ${100 - Number(split.progress_pct || 0)}% will be deducted from the replacement spool.`;
    }
    toast(pl ? "🔄 Podmiana szpuli w locie zapisana!" : "🔄 Mid-print spool swap recorded!");
    await loadDashboard();
    window.initPcAmsSwapPane();
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

// --- Virtual RFID (1-Click Color + Type + Temps + K-Factor) & AMS Lite Unlock & Dryer Feed ---
window.localizePcVirtualRfidHub = () => {
  const pl = isPlLang();
  const setT = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };
  setT("btn-open-pdf-manual", pl ? "📘 Instrukcja PDF" : "📘 PDF Manual");
  const manualLink = document.getElementById("btn-open-pdf-manual");
  if (manualLink) manualLink.href = pl ? "/docs/manual.pdf?lang=pl" : "/docs/manual.pdf?lang=en";
  setT("lbl-refill-auto-restore", pl ? "Automatycznie przywróć prawdziwy kolor slotu i odczyt RFID po zakończeniu wydruku" : "Auto-restore real slot color & RFID auto-read when print finishes");
  setT("btn-refill-smart", pl ? "⚡ 1-Klik: Kontynuuj z innego koloru (0 g, Auto-RFID)" : "⚡ 1-Click Smart 0 g Auto-Refill (Auto RFID Solver)");
  setT("vrfid-hub-title", pl ? "📡 Wirtualny RFID (Kolor + Temp. + K-factor) i 🔓 Odblokowanie AMS / AMS Lite" : "📡 Virtual RFID (Color + Temps + K-Factor) & 🔓 AMS / AMS Lite Unlock");
  setT("vrfid-hub-sub", pl ? "1-klik zapisu koloru, profilu materiału (tray_info_idx), temperatur dyszy oraz współczynnika K-factor prosto z bazy SpoolPilot do slotu AMS przez LAN MQTT — plus live odblokowanie AMS / AMS Lite dla natywnego Auto-Refill 0 g." : "1-click push of spool color, material profile (tray_info_idx), min/max nozzle temps, and Pressure Advance K-factor straight into any AMS slot via LAN MQTT — plus live AMS / AMS Lite RFID unlock watcher for 0 g Auto-Refill.");
  setT("btn-vrfid-refresh", pl ? "🔄 Odśwież sloty" : "🔄 Refresh Slots");
  setT("vrfid-writer-hdr", pl ? "📡 1-klik Wirtualny RFID (Magazyn / QR / NFC → AMS)" : "📡 1-Click Virtual RFID Writer (Inventory / QR / NFC → AMS)");
  setT("vrfid-lbl-spool", pl ? "Szpula z magazynu" : "Spool from Inventory");
  setT("vrfid-lbl-slot", pl ? "Docelowy slot AMS / Zewnętrzny" : "Target AMS / External Slot");
  setT("vrfid-lbl-k", pl ? "K-factor (opcjonalnie, puste = K-factor szpuli)" : "K-Factor (optional override, blank = spool PA K)");
  setT("vrfid-lbl-unlock", pl ? "Automatycznie uzbrój AMS Lite Unlock jeśli slot ma RFID Bambu" : "Auto-arm AMS Lite Unlock if slot has Bambu RFID");
  setT("btn-vrfid-push", pl ? "📡 Zapisz Wirtualny RFID do slotu AMS" : "📡 Write Virtual RFID to AMS Slot");
  setT("amslite-hdr", pl ? "🔓 Odblokowanie AMS / AMS Lite do 0 g Auto-Refill (nawet dla 2 szpul Bambu RFID!)" : "🔓 AMS / AMS Lite 0 g Auto-Refill Unlock (Even with 2 Bambu RFID Spools!)");
  setT("amslite-desc", pl ? "Wyłącza auto-odczyt RFID w AMS (tray_read_option=false). Jeśli slot zapasowy A2 ma zablokowany chip RFID, wysuń końcówkę filamentu z podajnika A2 na ~3 cm i wsuń z powrotem — SpoolPilot sam wykryje odblokowanie i sklonuje A1→A2, dzięki czemu drukarka zjedzie A1 do absolutnego 0 g bez przekładania szpul!" : "Disables AMS auto-RFID scan (tray_read_option=false). If backup slot A2 is RFID-locked, pull filament 3 cm out of A2 feeder and push back in — SpoolPilot detects unlock in real time and clones A1→A2 so native Auto-Refill burns A1 all the way to 0 g without swapping spools!");
  setT("btn-amslite-unlock", pl ? "🔓 Uzbrój AMS Lite Unlock (0 g Auto-Refill)" : "🔓 Arm AMS Lite Unlock (0 g Auto-Refill)");
  setT("btn-amslite-restore", pl ? "↩️ Przywróć i odczytaj RFID" : "↩️ Restore & Re-read RFID");
  // Dryer Feed Bypass card
  setT("df-hub-title", pl ? "🔥 Podawanie z Suszarki na wlot AMS (Bypass szpuli z uchwytu)" : "🔥 AMS Dryer Feed Bypass (External Dryer → AMS Inlet)");
  setT("df-hub-sub", pl ? "Drukuj bezpośrednio z zewnętrznej suszarki (Sunlu / Creality / PolyDryer) wpiętej w wlot AMS lub AMS Lite, na którym fizycznie wisi zupełnie inna szpula (nawet Bambu RFID)! Blokuje nadpisanie RFID, wysyła Wirtualny RFID + K-factor, rozlicza dokładne gramy ze szpuli w suszarce i 1 klikiem przywraca szpulę z uchwytu." : "Print straight from an external filament dryer (Sunlu / Creality / PolyDryer) routed into an AMS or AMS Lite inlet while a completely different spool stays mounted on that holder! Suppresses RFID overwrites, pushes Virtual RFID + K-factor, deducts exact grams from the dryer spool, and restores the parked hub spool in 1 click.");
  setT("btn-df-refresh", pl ? "🔄 Odśwież" : "🔄 Refresh");
  setT("df-lbl-slot", pl ? "Wlot AMS / AMS Lite" : "AMS / AMS Lite Inlet");
  setT("df-lbl-spool", pl ? "Szpula w suszarce (zewnętrzna)" : "Dryer / External Spool");
  setT("df-lbl-note", pl ? "Opis suszarki (opcjonalnie)" : "Dryer Source Note (optional)");
  setT("df-lbl-suppress", pl ? "Zablokuj skan RFID szpuli z uchwytu i przypnij wlot do szpuli z suszarki" : "Suppress parked spool RFID scan & lock slot to dryer spool");
  setT("df-lbl-sendk", pl ? "Wyślij Wirtualny RFID + K-factor szpuli z suszarki do AMS (MQTT)" : "Push dryer spool Virtual RFID + K-factor to AMS via MQTT");
  setT("btn-df-enable", pl ? "🔥 Włącz podawanie z suszarki na wlot AMS" : "🔥 Enable Dryer Feed on AMS Inlet");
};

window.togglePcAmsFilamentBackup = async (enabled) => {
  const pl = isPlLang();
  try {
    const res = await api("/api/ams/filament-backup-toggle", {
      method: "POST",
      body: JSON.stringify({ enabled: Boolean(enabled) }),
    });
    await window.refreshPcAmsLiteStatus();
    toast(
      res.enabled
        ? (pl ? "✅ Włączono AMS Filament Backup w drukarce!" : "✅ Enabled firmware AMS Filament Backup!")
        : (pl ? "⏸️ Wyłączono AMS Filament Backup w drukarce." : "⏸️ Disabled firmware AMS Filament Backup.")
    );
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.activatePcSmartAutoRefill = async () => {
  const pl = isPlLang();
  const [sa, ss] = String(document.getElementById("sel-refill-src-slot")?.value || "0:0").split(":").map(Number);
  const [ba, bs] = String(document.getElementById("sel-refill-bak-slot")?.value || "0:1").split(":").map(Number);
  const autoRestore = document.getElementById("chk-refill-auto-restore") ? Boolean(document.getElementById("chk-refill-auto-restore").checked) : true;
  const box = document.getElementById("ams-mqtt-result-box");
  try {
    const res = await api("/api/ams/smart-auto-refill", {
      method: "POST",
      body: JSON.stringify({
        source_ams_id: sa,
        source_slot_id: ss,
        backup_ams_id: ba,
        backup_slot_id: bs,
        auto_restore_on_finish: autoRestore,
      }),
    });
    await window.refreshPcAmsSpoofStatus();
    await window.refreshPcAmsLiteStatus();
    await loadDashboard();
    if (box) {
      box.classList.remove("hidden", "ok", "warn");
      const sp = res.spoof || {};
      if (res.strategy === "cloud_safe_guided") {
        box.classList.add("ok");
        const steps = pl ? (res.manual_steps_pl || []) : (res.manual_steps_en || []);
        const listHtml = steps.map((s) => `<div style="margin-top:4px">${esc(s)}</div>`).join("");
        box.innerHTML = pl
          ? `🛡️ <strong>Tryb Cloud-Safe (zero błędów na drukarce!)</strong> — zapisano parę <strong>${esc(sp.source_label)} → ${esc(sp.backup_label)}</strong> do automatycznego podziału gramów.${listHtml}`
          : `🛡️ <strong>Cloud-Safe Mode (zero printer popups!)</strong> — armed <strong>${esc(sp.source_label)} → ${esc(sp.backup_label)}</strong> for live gram-splitting.${listHtml}`;
      } else if (res.strategy === "instant_backup_clone") {
        box.classList.add("ok");
        box.innerHTML = pl
          ? `✅ <strong>Gotowe bez dotykania drukarki!</strong> Włączono <em>AMS Filament Backup</em> i sklonowano profil <strong>${esc(sp.source_label)} → ${esc(sp.backup_label)}</strong> (${esc(sp.spoofed_type)} ${esc(sp.spoofed_tray_info_idx)}). Gdy ${esc(sp.source_label)} zejdzie do 0 g, drukarka sama przełączy się na ${esc(sp.backup_label)}!`
          : `✅ <strong>Ready with zero physical touch!</strong> Enabled <em>AMS Filament Backup</em> and cloned <strong>${esc(sp.source_label)} → ${esc(sp.backup_label)}</strong> (${esc(sp.spoofed_type)} ${esc(sp.spoofed_tray_info_idx)}). When ${esc(sp.source_label)} hits 0 g, AMS switches straight to ${esc(sp.backup_label)}!`;
      } else if (res.strategy === "instant_source_clone") {
        box.classList.add("ok");
        box.innerHTML = pl
          ? `🧠 <strong>Inteligentne ominięcie RFID (0 dotykania)!</strong> Ponieważ ${esc(sp.backup_label)} ma chip Bambu RFID, SpoolPilot sklonował jego profil w odwrotną stronę na edytowalny slot <strong>${esc(sp.source_label)}</strong> (${esc(sp.spoofed_type)} ${esc(sp.spoofed_tray_info_idx)}) i włączył <em>AMS Filament Backup</em>. Drukarka widzi oba sloty jako parę Auto-Refill 0 g!`
          : `🧠 <strong>Smart RFID Auto-Direction (zero touch)!</strong> Because ${esc(sp.backup_label)} is Bambu RFID-locked, SpoolPilot cloned its exact profile onto editable slot <strong>${esc(sp.source_label)}</strong> (${esc(sp.spoofed_type)} ${esc(sp.spoofed_tray_info_idx)}) and enabled <em>AMS Filament Backup</em>. Firmware pairs them for 0 g Auto-Refill!`;
      } else {
        box.classList.add("warn");
        box.innerHTML = pl
          ? `🔓 <strong>Oba sloty (${esc(sp.source_label)} i ${esc(sp.backup_label)}) mają oryginalny chip Bambu RFID.</strong> Wyłączono auto-odczyt RFID i włączono <em>AMS Filament Backup</em>. <strong>Bez zdejmowania szpul:</strong> wysuń tylko końcówkę filamentu z podajnika <strong>${esc(sp.backup_label)}</strong> na ~3 cm (1 s) i wsuń z powrotem (1 s) — SpoolPilot sam wykryje odblokowanie i sklonuje profil!`
          : `🔓 <strong>Both ${esc(sp.source_label)} and ${esc(sp.backup_label)} have Bambu RFID tags locked in RAM.</strong> Disabled auto-RFID scan and enabled <em>AMS Filament Backup</em>. <strong>No spool swapping needed:</strong> pull the filament tip ~3 cm out of <strong>${esc(sp.backup_label)}</strong> feeder (1 s) and push it back in (1 s) — SpoolPilot will immediately inject the cloned profile!`;
      }
    }
    toast(
      res.requires_tip_reinsert
        ? (pl ? `🔓 Wysuń i wsuń końcówkę na 3 cm w ${res.spoofed_label} (bez przekładania szpul)!` : `🔓 Pull & reinsert filament tip 3 cm in ${res.spoofed_label} (no spool swap)!`)
        : (pl ? "⚡ 1-Klik 0 g Auto-Refill aktywny!" : "⚡ 1-Click 0 g Auto-Refill ready!")
    );
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.refreshPcAmsLiteStatus = async () => {
  const pl = isPlLang();
  const strip = document.getElementById("ams-lite-slots-status");
  const stBox = document.getElementById("ams-lite-unlock-status");
  const fwBadge = document.getElementById("ams-backup-fw-badge");
  const grpStrip = document.getElementById("ams-backup-groups-strip");
  const fwBtn = document.getElementById("btn-ams-backup-toggle");
  try {
    const data = await api("/api/ams/lite-status");
    if (fwBadge) {
      const asw = data.ams_auto_switch;
      if (asw === true) {
        fwBadge.textContent = pl ? "✅ AMS Filament Backup: WŁĄCZONY" : "✅ AMS Filament Backup: ON";
        fwBadge.className = "badge";
        if (fwBtn) {
          fwBtn.textContent = pl ? "⏸️ Wyłącz Backup" : "⏸️ Disable Backup";
          fwBtn.setAttribute("onclick", "togglePcAmsFilamentBackup(false)");
        }
      } else if (asw === false) {
        fwBadge.textContent = pl ? "⚠️ AMS Filament Backup: WYŁĄCZONY" : "⚠️ AMS Filament Backup: OFF";
        fwBadge.className = "badge warn";
        if (fwBtn) {
          fwBtn.textContent = pl ? "⚡ Włącz Backup w drukarce" : "⚡ Enable Firmware Backup";
          fwBtn.setAttribute("onclick", "togglePcAmsFilamentBackup(true)");
        }
      } else {
        fwBadge.textContent = pl ? "🔄 AMS Filament Backup: Gotowy do włączenia" : "🔄 AMS Filament Backup: Ready";
        fwBadge.className = "badge purp";
        if (fwBtn) {
          fwBtn.textContent = pl ? "⚡ Włącz Backup w drukarce" : "⚡ Enable Firmware Backup";
          fwBtn.setAttribute("onclick", "togglePcAmsFilamentBackup(true)");
        }
      }
    }
    if (grpStrip) {
      const grps = Array.isArray(data.ams_backup_groups) ? data.ams_backup_groups : [];
      if (grps.length) {
        const fmt = grps.map((g) => g.map((k) => {
          const [a, s] = String(k).split(":").map(Number);
          return `${String.fromCharCode(65 + (a || 0))}${(s || 0) + 1}`;
        }).join(" ↔ ")).join(" • ");
        grpStrip.textContent = (pl ? "🔗 Grupy firmware: " : "🔗 Firmware pairs: ") + fmt;
      } else {
        grpStrip.textContent = pl ? "Brak sparowanych grup Auto-Refill w firmware" : "No active firmware Auto-Refill pairs yet";
      }
    }
    if (strip && Array.isArray(data.slots)) {
      strip.innerHTML = data.slots.map((sl) => {
        const dot = `<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:${esc(sl.hex || "#1e293b")};border:1px solid rgba(255,255,255,0.45)"></span>`;
        const dfBadge = sl.dryer_feed ? (pl ? " • 🔥 Suszarka" : " • 🔥 Dryer Feed") : "";
        const lockLbl = !sl.present
          ? (pl ? "Pusty" : "Empty")
          : (sl.is_rfid ? (pl ? "🔒 RFID Bambu" : "🔒 Bambu RFID") : (pl ? "🔓 Edytowalny MQTT" : "🔓 MQTT Editable"));
        const kPart = sl.k != null ? ` • K=${Number(sl.k).toFixed(3)}` : "";
        const idxPart = sl.tray_info_idx ? ` (${esc(sl.tray_info_idx)})` : "";
        const cls = sl.dryer_feed ? "badge warn" : (sl.is_rfid ? "badge warn" : (sl.present ? "badge" : "badge purp"));
        return `<span class="${cls}" style="display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border-radius:999px;background:var(--bg-elev);border:1px solid ${sl.dryer_feed ? "rgba(249,115,22,0.55)" : (sl.is_rfid ? "rgba(245,158,11,0.45)" : "rgba(0,174,66,0.35)")};font-size:0.78rem">${dot} <strong>${esc(sl.label)}</strong> ${esc(sl.tray_type || "—")}${idxPart}${kPart} • ${lockLbl}${dfBadge}</span>`;
      }).join("");
    }
    if (stBox) {
      const w = data.unlock_watch;
      if (w && w.status) {
        stBox.classList.remove("hidden", "ok", "warn");
        if (w.status === "waiting_remove") {
          stBox.classList.add("warn");
          stBox.innerHTML = pl
            ? `⏳ <strong>Uzbrojono odblokowanie slotu ${esc(w.slot_label)}!</strong> Auto-odczyt RFID wyłączony — wysuń teraz końcówkę filamentu z podajnika <strong>${esc(w.slot_label)}</strong> na ~3 cm (aż zgaśnie obecność), a potem wsuń z powrotem.`
            : `⏳ <strong>Unlock armed for slot ${esc(w.slot_label)}!</strong> Auto-RFID scan disabled — pull filament ~3 cm out of <strong>${esc(w.slot_label)}</strong> feeder, then push it back in.`;
        } else if (w.status === "waiting_reinsert") {
          stBox.classList.add("warn");
          stBox.innerHTML = pl
            ? `⚡ <strong>Wykryto wyjęcie filamentu ze slotu ${esc(w.slot_label)}!</strong> Wsuń końcówkę z powrotem — SpoolPilot natychmiast zapisze profil przez MQTT!`
            : `⚡ <strong>Filament removal detected on ${esc(w.slot_label)}!</strong> Push filament back in now — SpoolPilot will inject the MQTT profile immediately!`;
        } else if (w.status === "completed") {
          stBox.classList.add("ok");
          stBox.innerHTML = pl
            ? `✅ <strong>Slot ${esc(w.slot_label)} odblokowany i zapisany przez MQTT!</strong> Natywny Auto-Refill 0 g / Podajnik Suszarki jest aktywny.`
            : `✅ <strong>Slot ${esc(w.slot_label)} unlocked &amp; written via MQTT!</strong> Native 0 g Auto-Refill / Dryer Feed is active.`;
        }
      } else {
        stBox.classList.add("hidden");
        stBox.classList.remove("ok", "warn");
        stBox.innerHTML = "";
      }
    }
  } catch (err) {
    console.warn("refreshPcAmsLiteStatus failed:", err);
  }
};

window.refreshPcDryerFeedStatus = async () => {
  const pl = isPlLang();
  const listEl = document.getElementById("ams-dryer-feed-active-list");
  const spSel = document.getElementById("sel-df-spool");
  try {
    const data = await api("/api/ams/dryer-feed");
    if (spSel && Array.isArray(data.eligible_spools)) {
      const prev = spSel.value;
      spSel.innerHTML = `<option value="">${pl ? "— Wybierz szpulę z suszarki —" : "— Select dryer spool —"}</option>` +
        data.eligible_spools.map((s) => {
          const dryTag = s.in_dryer ? (pl ? "🔥 [W suszarce] " : "🔥 [In Dryer] ") : "";
          return `<option value="${Number(s.id)}">${dryTag}#${Number(s.id)} ${esc(s.brand)} ${esc(s.material)} ${esc(s.color_name)} (${Number(s.remaining_g || 0).toFixed(0)} g)</option>`;
        }).join("");
      if (prev && Array.from(spSel.options).some((o) => o.value === prev)) spSel.value = prev;
    }
    if (listEl) {
      const active = Array.isArray(data.active_bypasses) ? data.active_bypasses : [];
      if (!active.length) {
        listEl.innerHTML = `<div class="muted-line" style="font-size:0.8rem">${pl ? "Brak aktywnych wlotów AMS zasilanych z zewnętrznej suszarki." : "No AMS inlets are currently overridden by an external dryer feed."}</div>`;
      } else {
        listEl.innerHTML = active.map((b) => `
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:9px 12px;border-radius:10px;background:rgba(249,115,22,0.12);border:1px solid rgba(249,115,22,0.4)">
            <div style="font-size:0.82rem">
              <strong>🔥 ${esc(b.slot_label)} ← ${esc(b.dryer_spool_label || ("#" + b.dryer_spool_id))}</strong>
              <span class="muted-line"> • ${esc(b.dryer_label || (pl ? "Suszarka" : "Dryer"))}</span>
              ${b.parked_spool_label ? `<div class="muted-line" style="font-size:0.75rem">${pl ? "Zaparkowana na uchwycie:" : "Parked on holder:"} ${esc(b.parked_spool_label)}</div>` : ""}
              ${b.rfid_drift ? `<div style="font-size:0.75rem;color:#fbbf24">⚠️ ${pl ? "Wykryto RFID szpuli z uchwytu — wysuń/wsuń końcówkę z suszarki 3 cm, aby wyczyścić RAM AMS" : "Parked spool RFID detected — pull/reinsert dryer tip 3 cm to clear AMS RAM"}</div>` : ""}
            </div>
            <button type="button" class="btn btn-primary btn-sm" onclick="disablePcDryerFeed(${Number(b.ams_id)}, ${Number(b.slot_id)})">↩️ ${pl ? "Zakończ suszarkę i przywróć uchwyt" : "End Dryer Feed & Restore Hub"}</button>
          </div>
        `).join("");
      }
    }
  } catch (err) {
    console.warn("refreshPcDryerFeedStatus failed:", err);
  }
};

window.enablePcDryerFeed = async () => {
  const pl = isPlLang();
  const [aid, sid] = String(document.getElementById("sel-df-slot")?.value || "0:0").split(":").map(Number);
  const spId = document.getElementById("sel-df-spool")?.value || "";
  const note = document.getElementById("inp-df-label")?.value || "";
  const suppressRfid = document.getElementById("chk-df-suppress-rfid") ? Boolean(document.getElementById("chk-df-suppress-rfid").checked) : true;
  const sendK = document.getElementById("chk-df-send-k") ? Boolean(document.getElementById("chk-df-send-k").checked) : true;
  if (!spId) {
    toast(pl ? "⚠️ Wybierz szpulę znajdującą się w suszarce." : "⚠️ Select the spool inside your external dryer.", "error");
    return;
  }
  const box = document.getElementById("df-result-box");
  try {
    const res = await api("/api/ams/dryer-feed/enable", {
      method: "POST",
      body: JSON.stringify({
        ams_id: aid,
        slot_id: sid,
        spool_id: Number(spId),
        dryer_label: note,
        suppress_rfid: suppressRfid,
        send_k_factor: sendK,
      }),
    });
    if (box) {
      box.classList.remove("hidden", "ok", "warn");
      const prof = res.profile || {};
      if (res.cloud_safe_applied) {
        box.classList.add("ok");
        const hint = pl ? (res.manual_printer_hint_pl || "") : (res.manual_printer_hint_en || "");
        box.innerHTML = `🛡️ <strong>${pl ? `Wlot ${esc(res.slot_label)} zasilany z suszarki (tryb Cloud-Safe — zero błędów)!` : `Inlet ${esc(res.slot_label)} in Dryer Feed Bypass (Cloud-Safe — zero popups)!`}</strong><br>${esc(hint)}`;
      } else if (res.requires_tip_reinsert) {
        box.classList.add("warn");
        box.innerHTML = pl
          ? `⏳ <strong>Wlot ${esc(res.slot_label)} przełączony na suszarkę (szpula z uchwytu zapamiętana)!</strong> Ponieważ uchwyt miał wczytany chip Bambu RFID, wysuń stary filament z wlotu <strong>${esc(res.slot_label)}</strong> i wsuń filament z suszarki — SpoolPilot automatycznie wgra profil <strong>${esc(prof.tray_type)} (${esc(prof.tray_info_idx)})</strong> bez skanowania RFID!`
          : `⏳ <strong>Inlet ${esc(res.slot_label)} switched to Dryer Feed (parked spool remembered)!</strong> Since the holder had a Bambu RFID tag in RAM, pull the old tip out of <strong>${esc(res.slot_label)}</strong> and insert the dryer filament — SpoolPilot will auto-inject <strong>${esc(prof.tray_type)} (${esc(prof.tray_info_idx)})</strong> without scanning RFID!`;
      } else {
        box.classList.add("ok");
        box.innerHTML = pl
          ? `✅ <strong>Wlot ${esc(res.slot_label)} zasilany z suszarki!</strong> Zapisano profil <strong>${esc(prof.tray_type)} (${esc(prof.tray_info_idx)})</strong>${prof.k_value != null ? ` • K=${Number(prof.k_value).toFixed(3)}` : ""}. Wszystkie gramy i Pre-Flight rozliczą szpulę z suszarki, a szpula na uchwycie jest bezpieczna.`
          : `✅ <strong>Inlet ${esc(res.slot_label)} is now in Dryer Feed Bypass!</strong> Pushed <strong>${esc(prof.tray_type)} (${esc(prof.tray_info_idx)})</strong>${prof.k_value != null ? ` • K=${Number(prof.k_value).toFixed(3)}` : ""}. Grams, Pre-Flight & Slicer Sync now track the dryer spool while keeping the parked hub spool safe.`;
      }
    }
    toast(pl ? `🔥 Włączono podawanie z suszarki na ${res.slot_label}!` : `🔥 Dryer Feed Bypass enabled on ${res.slot_label}!`);
    await loadDashboard();
    await window.refreshPcDryerFeedStatus();
    await window.refreshPcAmsLiteStatus();
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.disablePcDryerFeed = async (amsId, slotId) => {
  const pl = isPlLang();
  try {
    const res = await api("/api/ams/dryer-feed/disable", {
      method: "POST",
      body: JSON.stringify({
        ams_id: Number(amsId),
        slot_id: Number(slotId),
        restore_parked_spool: true,
        rescan_rfid: true,
      }),
    });
    const box = document.getElementById("df-result-box");
    if (box) {
      box.classList.remove("hidden", "warn");
      box.classList.add("ok");
      box.textContent = res.cloud_safe_applied
        ? (pl
          ? `🛡️ Zakończono tryb suszarki na wlocie ${res.slot_label} — przywrócono zaparkowaną szpulę z uchwytu (Cloud-Safe, zero błędów)!`
          : `🛡️ Ended Dryer Feed on ${res.slot_label} — restored parked hub spool (Cloud-Safe, zero popups)!`)
        : (pl
          ? `↩️ Zakończono tryb suszarki na wlocie ${res.slot_label} — przywrócono szpulę z uchwytu i auto-odczyt RFID!`
          : `↩️ Ended Dryer Feed on ${res.slot_label} — restored parked hub spool and automatic RFID read!`);
    }
    toast(pl ? `↩️ Przywrócono uchwyt na ${res.slot_label}!` : `↩️ Restored hub spool on ${res.slot_label}!`);
    await loadDashboard();
    await window.refreshPcDryerFeedStatus();
    await window.refreshPcAmsLiteStatus();
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.openPcDryerFeedForSlot = (amsId, slotId) => {
  window.jumpToPcAmsSwap();
  setTimeout(() => {
    const sel = document.getElementById("sel-df-slot");
    if (sel) sel.value = `${Number(amsId)}:${Number(slotId)}`;
    const card = document.getElementById("card-ams-dryer-feed");
    if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
  }, 120);
};

window.writeVirtualRfidToSlot = async (spoolId, amsId, slotId, kOverride = null, amsLiteUnlock = true) => {
  const pl = isPlLang();
  try {
    const res = await api("/api/ams/virtual-rfid", {
      method: "POST",
      body: JSON.stringify({
        spool_id: Number(spoolId),
        ams_id: Number(amsId),
        slot_id: Number(slotId),
        send_k_factor: true,
        k_value: kOverride !== null && kOverride !== "" ? Number(kOverride) : null,
        assign_slot: true,
        ams_lite_unlock: Boolean(amsLiteUnlock),
      }),
    });
    const prof = res.profile || {};
    const kTxt = res.sent_k_factor && prof.k_value != null ? ` • K=${Number(prof.k_value).toFixed(3)}` : "";
    if (res.unlock_state && res.unlock_state.status === "waiting_remove") {
      toast(
        pl
          ? `🔓 Slot ${res.slot_label} ma chip RFID — wysuń końcówkę na 3 cm i wsuń z powrotem, a SpoolPilot zapisze Wirtualny RFID!`
          : `🔓 Slot ${res.slot_label} is RFID-locked — pull filament 3 cm & reinsert to auto-write Virtual RFID!`,
        "info"
      );
    } else if (res.warning) {
      toast(`⚠️ ${res.warning}`, "info");
    } else {
      toast(
        pl
          ? `📡 Wirtualny RFID zapisany na ${res.slot_label}: ${prof.tray_type} (${prof.tray_info_idx}) ${window.convTempNum(prof.nozzle_temp_min, 0)}–${window.fmtTemp(prof.nozzle_temp_max, 0)}${kTxt}`
          : `📡 Virtual RFID written to ${res.slot_label}: ${prof.tray_type} (${prof.tray_info_idx}) ${window.convTempNum(prof.nozzle_temp_min, 0)}–${window.fmtTemp(prof.nozzle_temp_max, 0)}${kTxt}`
      );
    }
    await window.refreshPcAmsLiteStatus();
    return res;
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
    return null;
  }
};

window.submitPcVirtualRfid = async () => {
  const pl = isPlLang();
  const spId = document.getElementById("sel-vrfid-spool")?.value || "";
  if (!spId) {
    toast(pl ? "⚠️ Wybierz szpulę z magazynu." : "⚠️ Select a spool from inventory.", "error");
    return;
  }
  const [aid, sid] = String(document.getElementById("sel-vrfid-slot")?.value || "0:0").split(":").map(Number);
  const kRaw = document.getElementById("inp-vrfid-k")?.value;
  const unlock = Boolean(document.getElementById("chk-vrfid-unlock")?.checked);
  const res = await window.writeVirtualRfidToSlot(Number(spId), aid, sid, kRaw !== "" ? Number(kRaw) : null, unlock);
  const box = document.getElementById("vrfid-result-box");
  if (box && res) {
    const prof = res.profile || {};
    box.classList.remove("hidden", "ok", "warn");
    box.classList.add(res.warning || res.unlock_state?.status === "waiting_remove" ? "warn" : "ok");
    const kPart = prof.k_value != null ? ` • K=${Number(prof.k_value).toFixed(3)}` : "";
    box.innerHTML = res.unlock_state?.status === "waiting_remove"
      ? (pl
        ? `⏳ <strong>Slot ${esc(res.slot_label)} ma chip Bambu RFID.</strong> Wyłączono auto-odczyt — wysuń końcówkę na 3 cm i wsuń z powrotem, aby zapisać <strong>${esc(prof.tray_type)} (${esc(prof.tray_info_idx)})</strong>${kPart}.`
        : `⏳ <strong>Slot ${esc(res.slot_label)} has a Bambu RFID chip.</strong> Auto-read disabled — pull filament 3 cm &amp; reinsert to write <strong>${esc(prof.tray_type)} (${esc(prof.tray_info_idx)})</strong>${kPart}.`)
      : (pl
        ? `✅ <strong>Wirtualny RFID zapisany na ${esc(res.slot_label)}!</strong> ${esc(prof.tray_type)} (${esc(prof.tray_info_idx)}) • ${window.convTempNum(prof.nozzle_temp_min, 0)}–${window.fmtTemp(prof.nozzle_temp_max, 0)}${kPart}${res.warning ? `<br>⚠️ ${esc(res.warning)}` : ""}`
        : `✅ <strong>Virtual RFID written to ${esc(res.slot_label)}!</strong> ${esc(prof.tray_type)} (${esc(prof.tray_info_idx)}) • ${window.convTempNum(prof.nozzle_temp_min, 0)}–${window.fmtTemp(prof.nozzle_temp_max, 0)}${kPart}${res.warning ? `<br>⚠️ ${esc(res.warning)}` : ""}`);
  }
};

window.activatePcAmsLiteUnlock = async () => {
  const pl = isPlLang();
  const [sa, ss] = String(document.getElementById("sel-refill-src-slot")?.value || "0:0").split(":").map(Number);
  const [ba, bs] = String(document.getElementById("sel-refill-bak-slot")?.value || "0:1").split(":").map(Number);
  try {
    const res = await api("/api/ams/lite-unlock", {
      method: "POST",
      body: JSON.stringify({
        source_ams_id: sa,
        source_slot_id: ss,
        backup_ams_id: ba,
        backup_slot_id: bs,
        mode: "auto_refill",
      }),
    });
    await window.refreshPcAmsSpoofStatus();
    await window.refreshPcAmsLiteStatus();
    toast(
      res.status === "completed"
        ? (pl ? `✅ Slot ${res.slot_label} odblokowany! Natywny Auto-Refill 0 g aktywny!` : `✅ Slot ${res.slot_label} unlocked! Native 0 g Auto-Refill active!`)
        : (pl ? `🔓 AMS Lite Unlock uzbrojony na ${res.slot_label} — wysuń i wsuń końcówkę filamentu!` : `🔓 AMS Lite Unlock armed on ${res.slot_label} — pull & reinsert filament tip!`)
    );
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.restorePcAmsLiteRfid = async () => {
  const pl = isPlLang();
  const [ba, bs] = String(document.getElementById("sel-refill-bak-slot")?.value || "0:1").split(":").map(Number);
  try {
    await api("/api/ams/lite-restore-rfid", {
      method: "POST",
      body: JSON.stringify({ ams_id: ba, slot_id: bs, rescan_rfid: true }),
    });
    await api("/api/ams/auto-refill-restore", { method: "POST" }).catch(() => {});
    await window.refreshPcAmsSpoofStatus();
    await window.refreshPcAmsLiteStatus();
    const stBox = document.getElementById("ams-lite-unlock-status");
    if (stBox) {
      stBox.classList.remove("hidden", "warn");
      stBox.classList.add("ok");
      stBox.textContent = pl
        ? "↩️ Przywrócono automatyczny odczyt RFID w AMS i zlecono ponowne skanowanie slotu."
        : "↩️ Restored automatic RFID scanning on AMS and triggered slot re-read.";
    }
    toast(pl ? "↩️ Przywrócono RFID w AMS!" : "↩️ AMS RFID restored!");
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

document.addEventListener("click", (ev) => {
  document.querySelectorAll("details.ui-menu-pop[open]").forEach((det) => {
    if (!det.contains(ev.target) || ev.target.closest(".ui-menu-item")) {
      det.open = false;
    }
  });
});

/* TAB 2: 6-ENGINE PRO 3D META-SEARCH, BOOKMARKS, LIVE CONTESTS, CHALLENGES & IDEA GENERATOR */
function getPlatformBadgeHtml(it) {
  const plat = String(it.platform || "makerworld").toLowerCase();
  const authorLow = String(it.author || "").toLowerCase();
  const urlLow = String(it.web_url || "").toLowerCase();
  if (plat === "makerworld") return `<span class="plat-pill makerworld">🟢 MakerWorld</span>`;
  if (plat === "printables") return `<span class="plat-pill printables">🟠 Printables</span>`;
  if (plat === "thangs") return `<span class="plat-pill thangs">🔵 Thangs 3D</span>`;
  if (plat === "myminifactory" || plat === "mmf") return `<span class="plat-pill myminifactory">🟣 MyMiniFactory</span>`;
  if (plat === "smithsonian") return `<span class="plat-pill smithsonian">🏛️ Smithsonian CC0</span>`;
  if (plat === "github" || plat === "nasa") {
    const isNasa = Boolean(it.is_nasa || plat === "nasa" || authorLow.includes("nasa") || urlLow.includes("nasa"));
    return `<span class="plat-pill github">${isNasa ? "🚀 NASA 3D" : "🐙 GitHub 3D"}</span>`;
  }
  return `<span class="plat-pill github">🌐 ${esc(it.platform_label || plat)}</span>`;
}

function getModelBookmarkKey(it) {
  if (!it) return "";
  const plat = String(it.platform || "makerworld").toLowerCase();
  const mid = String(it.external_id ?? it.model_id ?? it.id ?? it.web_url ?? "");
  return `${plat}:${mid}`;
}

function syncSourcePillsUI(platformVal, toggleMulti = false) {
  const ALL_6 = ["makerworld", "printables", "thangs", "myminifactory", "github", "smithsonian"];
  if (!state.selectedSearchPlatforms) state.selectedSearchPlatforms = new Set(["all"]);
  const norm = String(platformVal || "all").trim().toLowerCase();

  if (norm === "bookmarks") {
    state.selectedSearchPlatforms = new Set(["bookmarks"]);
  } else if (norm === "all" || !norm) {
    state.selectedSearchPlatforms = new Set(["all"]);
  } else if (norm.includes(",")) {
    state.selectedSearchPlatforms = new Set(norm.split(",").map((s) => s.trim()).filter(Boolean));
  } else if (toggleMulti) {
    state.selectedSearchPlatforms.delete("all");
    state.selectedSearchPlatforms.delete("bookmarks");
    if (state.selectedSearchPlatforms.has(norm)) {
      state.selectedSearchPlatforms.delete(norm);
    } else {
      state.selectedSearchPlatforms.add(norm);
    }
    if (!state.selectedSearchPlatforms.size || state.selectedSearchPlatforms.size === ALL_6.length) {
      state.selectedSearchPlatforms = new Set(["all"]);
    }
  } else {
    state.selectedSearchPlatforms = new Set([norm]);
  }

  const sel = $("#sel-model-platform");
  if (sel) {
    if (state.selectedSearchPlatforms.has("bookmarks")) sel.value = "bookmarks";
    else if (state.selectedSearchPlatforms.has("all") || state.selectedSearchPlatforms.size > 1) sel.value = "all";
    else sel.value = [...state.selectedSearchPlatforms][0] || "all";
  }

  $$("#model-sources-bar .source-engine-pill").forEach((btn) => {
    const p = btn.dataset.srcPlat;
    btn.classList.toggle("active", state.selectedSearchPlatforms.has(p));
  });
}

function getEffectivePlatformParam() {
  if (!state.selectedSearchPlatforms || state.selectedSearchPlatforms.has("all")) return "all";
  if (state.selectedSearchPlatforms.has("bookmarks")) return "bookmarks";
  return [...state.selectedSearchPlatforms].join(",") || "all";
}

function collectProFiltersState() {
  return {
    only_3mf: Boolean($("#chk-filter-only-3mf")?.checked),
    only_my_spools: Boolean($("#chk-filter-my-spools")?.checked),
    match_ams_palette: Boolean($("#chk-filter-ams-palette")?.checked),
    spool_killer_mode: Boolean(state.spoolEndFilterActive),
    bilingual: Boolean($("#chk-filter-bilingual")?.checked ?? true),
    finish_by_hhmm: ($("#inp-filter-finish-by")?.value || "").trim(),
    min_grams: Number($("#inp-filter-min-g")?.value || 0),
    max_grams: Number($("#inp-filter-max-g")?.value || 0),
    min_minutes: Number($("#inp-filter-min-min")?.value || 0),
    max_minutes: Number($("#inp-filter-max-min")?.value || 0),
    max_cost_pln: Number($("#inp-filter-max-pln")?.value || 0),
    material: ($("#sel-filter-material")?.value || "").trim(),
    spool_id: Number($("#sel-filter-spool")?.value || 0),
    min_rating: Number($("#sel-flt-min-rating")?.value || 0),
    min_downloads: Number($("#inp-flt-min-downloads")?.value || 0),
    min_likes: Number($("#inp-flt-min-likes")?.value || 0),
    no_supports: Boolean($("#chk-flt-no-supports")?.checked),
    no_hardware: Boolean($("#chk-flt-no-hardware")?.checked),
    multicolor_only: Boolean($("#chk-flt-multicolor")?.checked),
    single_color_only: Boolean($("#chk-flt-singlecolor")?.checked),
    vase_mode_only: Boolean($("#chk-flt-vasemode")?.checked),
    fits_active_bed: Boolean($("#chk-flt-fits-bed")?.checked),
    hide_printed: Boolean($("#chk-flt-hide-printed")?.checked),
    only_bookmarked: Boolean($("#chk-flt-bookmarked")?.checked),
    can_inspect_only: Boolean($("#chk-flt-can-inspect")?.checked),
    open_license_only: Boolean($("#chk-flt-open-license")?.checked),
  };
}

function updateProFiltersBadge() {
  const f = collectProFiltersState();
  let cnt = 0;
  if (f.only_3mf) cnt++;
  if (f.only_my_spools) cnt++;
  if (f.match_ams_palette) cnt++;
  if (f.spool_killer_mode) cnt++;
  if (f.finish_by_hhmm) cnt++;
  if (f.min_grams > 0 || f.max_grams > 0) cnt++;
  if (f.min_minutes > 0 || f.max_minutes > 0) cnt++;
  if (f.max_cost_pln > 0) cnt++;
  if (f.material) cnt++;
  if (f.spool_id > 0) cnt++;
  if (f.min_rating > 0) cnt++;
  if (f.min_downloads > 0) cnt++;
  if (f.min_likes > 0) cnt++;
  if (f.no_supports) cnt++;
  if (f.no_hardware) cnt++;
  if (f.multicolor_only) cnt++;
  if (f.single_color_only) cnt++;
  if (f.vase_mode_only) cnt++;
  if (f.fits_active_bed) cnt++;
  if (f.hide_printed) cnt++;
  if (f.only_bookmarked) cnt++;
  if (f.can_inspect_only) cnt++;
  if (f.open_license_only) cnt++;

  const badge = $("#pro-filters-count-badge");
  if (badge) {
    badge.classList.toggle("hidden", cnt === 0);
    badge.textContent = String(cnt);
  }
  return f;
}

window.clearAllProFilters = () => {
  [
    "#chk-filter-only-3mf",
    "#chk-filter-my-spools",
    "#chk-filter-ams-palette",
    "#chk-flt-no-supports",
    "#chk-flt-no-hardware",
    "#chk-flt-multicolor",
    "#chk-flt-singlecolor",
    "#chk-flt-vasemode",
    "#chk-flt-fits-bed",
    "#chk-flt-hide-printed",
    "#chk-flt-bookmarked",
    "#chk-flt-can-inspect",
    "#chk-flt-open-license",
  ].forEach((s) => {
    const el = $(s);
    if (el) el.checked = false;
  });
  [
    "#inp-filter-finish-by",
    "#inp-filter-min-g",
    "#inp-filter-max-g",
    "#inp-filter-min-min",
    "#inp-filter-max-min",
    "#inp-filter-max-pln",
    "#inp-flt-min-downloads",
    "#inp-flt-min-likes",
  ].forEach((s) => {
    const el = $(s);
    if (el) el.value = "";
  });
  if ($("#sel-filter-material")) $("#sel-filter-material").value = "";
  if ($("#sel-filter-spool")) $("#sel-filter-spool").value = "0";
  if ($("#sel-flt-min-rating")) $("#sel-flt-min-rating").value = "0";
  state.spoolEndFilterActive = false;
  $("#btn-filter-spool-end")?.classList.remove("active");
  $$(".js-finish-preset").forEach((b) => b.classList.remove("active"));
  updateProFiltersBadge();
  run3DModelSearch(1, false);
};

async function loadModelBookmarks(renderIntoGrid = false) {
  try {
    const res = await api("/api/models/bookmarks");
    const items = res.items || res.bookmarks || (Array.isArray(res) ? res : []);
    state.modelBookmarks = items.map((b) => {
      const extId = String(b.external_id ?? b.model_id ?? b.id ?? "");
      const wg = Number(b.weight_g ?? b.weight_grams ?? b.estimated_grams ?? b.grams ?? 0);
      const dSec = Number(b.duration_sec ?? b.prediction_sec ?? (b.estimated_seconds || 0));
      const dMin = Number(b.duration_min ?? b.print_minutes ?? b.estimated_minutes ?? b.minutes ?? (dSec > 0 ? Math.round(dSec / 60) : 0));
      return {
        ...b,
        id: extId,
        external_id: extId,
        bookmark_db_id: b.id,
        platform: b.platform || "makerworld",
        weight_g: wg,
        weight_grams: wg,
        duration_sec: dSec > 0 ? dSec : dMin * 60,
        duration_min: dMin,
        print_minutes: dMin,
        is_bookmarked: true,
      };
    });
    state.bookmarkedKeys = new Map();
    state.modelBookmarks.forEach((b) => {
      state.bookmarkedKeys.set(getModelBookmarkKey(b), b.bookmark_db_id ?? true);
    });
    if ($("#bookmarks-pill-count")) {
      $("#bookmarks-pill-count").textContent = String(state.modelBookmarks.length);
    }
    if (renderIntoGrid) {
      $("#models-search-telemetry")?.classList.add("hidden");
      $("#models-pagination-wrap")?.classList.add("hidden");
      if ($("#models-results-heading")) {
        $("#models-results-heading").textContent = `${_t("disc.src_bookmarks", "⭐ Zapisane zakładki")} (${state.modelBookmarks.length})`;
      }
      renderModelSearchCards(
        state.modelBookmarks,
        isPlLang()
          ? "Brak zapisanych zakładek — kliknij ⭐ przy dowolnym modelu, aby zachować go na później!"
          : "No saved bookmarks yet — click ⭐ on any 3D model card to save it for later!"
      );
    }
  } catch (_) {
    if (renderIntoGrid) {
      renderModelSearchCards([], isPlLang() ? "Brak zapisanych zakładek modeli 3D." : "No saved 3D model bookmarks.");
    }
  }
}

function syncBookmarkFlagInMemory(bmKey, savedBool) {
  const applyList = (arr) => {
    if (!Array.isArray(arr)) return;
    arr.forEach((x) => {
      if (getModelBookmarkKey(x) === bmKey) x.is_bookmarked = savedBool;
    });
  };
  applyList(state.modelSearchItems);
  applyList(state.recAllItems);
  applyList(state.dashHeroPicks);
  (state.recLanes || []).forEach((ln) => applyList(ln.items));

  $$(`.bookmark-star-btn[data-bm-key="${CSS.escape ? CSS.escape(bmKey) : bmKey.replace(/"/g, '\\"')}"]`).forEach((b) => {
    b.classList.toggle("saved", savedBool);
    b.textContent = savedBool ? "⭐" : "☆";
    b.title = savedBool ? _t("disc.bookmark_saved", "⭐ Zapisano") : _t("disc.bookmark_save", "⭐ Zapisz na później");
  });
}

window.toggleModelBookmarkEnc = async (encodedJson, btnEl) => {
  try {
    const it = JSON.parse(decodeURIComponent(encodedJson));
    const plat = String(it.platform || "makerworld").toLowerCase();
    const extId = String(it.external_id ?? it.model_id ?? it.id ?? "");
    const key = getModelBookmarkKey({ ...it, platform: plat, external_id: extId });
    const existingBmId = state.bookmarkedKeys.get(key);
    const isSavedNow = Boolean(existingBmId || (btnEl && btnEl.classList.contains("saved")));

    if (isSavedNow) {
      const delRef =
        existingBmId && existingBmId !== true
          ? existingBmId
          : encodeURIComponent(`${plat}:${extId}`);
      await api(
        `/api/models/bookmarks/${delRef}?platform=${encodeURIComponent(plat)}&model_id=${encodeURIComponent(String(it.id || it.external_id || ""))}`,
        { method: "DELETE" }
      );
      state.bookmarkedKeys.delete(key);
      syncBookmarkFlagInMemory(key, false);
      toast(isPlLang() ? "🗑️ Usunięto model z zakładek." : "🗑️ Removed model from bookmarks.");
      await loadModelBookmarks($("#sel-model-platform")?.value === "bookmarks");
    } else {
      const gramsVal = Number(it.weight_g ?? it.weight_grams ?? it.estimated_grams ?? it.grams ?? 0);
      const durSec = Number(it.duration_sec ?? it.prediction_sec ?? (it.estimated_seconds || 0));
      const minsVal = Number(
        it.duration_min ?? it.print_minutes ?? it.estimated_minutes ?? it.minutes ?? (durSec > 0 ? Math.round(durSec / 60) : 0)
      );
      const res = await api("/api/models/bookmarks", {
        method: "POST",
        body: JSON.stringify({
          platform: plat,
          external_id: extId,
          model_id: extId,
          id: extId,
          title: it.title || "Model 3D",
          author: it.author || "",
          thumbnail_url: it.thumbnail_url || "",
          web_url: it.web_url || "",
          download_url: it.download_url || "",
          weight_g: gramsVal,
          weight_grams: gramsVal,
          duration_sec: durSec > 0 ? Math.round(durSec) : Math.round(minsVal * 60),
          print_minutes: minsVal,
          has_3mf: Boolean(it.has_3mf),
        }),
      });
      state.bookmarkedKeys.set(key, res?.id || res?.bookmark?.id || true);
      syncBookmarkFlagInMemory(key, true);
      toast(isPlLang() ? `⭐ Zapisano w zakładkach: ${it.title}` : `⭐ Saved to bookmarks: ${it.title}`);
      await loadModelBookmarks(false);
    }
  } catch (err) {
    toast(err.message, "error");
  }
};

window.openMyMiniFactoryWithWatcher = (webUrl, title) => {
  const safe = safeUrl(webUrl);
  if (safe) window.open(safe, "_blank", "noopener,noreferrer");
  toast(
    isPlLang()
      ? `🟣 Otwarto ${title || "MyMiniFactory"} — kliknij Download na stronie, a Strażnik Pobranych SpoolPilot automatycznie przechwyci i rozpakuje plik .ZIP/.STL do Twojej Biblioteki 3D!`
      : `🟣 Opened ${title || "MyMiniFactory"} — click Download on the page and SpoolPilot Downloads Catcher will automatically import the .ZIP/.STL into your 3D Vault!`
  );
};

function renderSingleModelCardHtml(it, opts = {}) {
  const plat = String(it.platform || "makerworld").toLowerCase();
  const extId = String(it.external_id ?? it.model_id ?? it.id ?? "");
  const platBadge = getPlatformBadgeHtml(it);
  const bmKey = getModelBookmarkKey(it);
  if (it.is_bookmarked && !state.bookmarkedKeys.has(bmKey)) {
    state.bookmarkedKeys.set(bmKey, it.bookmark_db_id || true);
  }
  const isSaved = Boolean(it.is_bookmarked || state.bookmarkedKeys.has(bmKey));

  const grams = Number(it.weight_g ?? it.weight_grams ?? it.estimated_grams ?? it.grams ?? 0);
  const durSec = Number(it.duration_sec ?? it.prediction_sec ?? (it.estimated_seconds || 0));
  const mins = Number(
    it.duration_min ?? it.print_minutes ?? it.estimated_minutes ?? it.minutes ?? (durSec > 0 ? Math.round(durSec / 60) : 0)
  );
  const queueSec = durSec > 0 ? Math.round(durSec) : Math.round(mins * 60);
  const costPln = Number(it.estimated_cost_pln ?? it.total_cost_pln ?? it.cost_pln ?? 0);
  const matchedSpool = it.matched_spool_label || it.matched_spool || it.spool_match_label || it.ready_spool || "";
  const lowWarn = it.enough_filament === false || it.spool_match_status === "insufficient";
  const has3mf = Boolean(it.has_3mf || it.is_3mf || (it.profiles_count && Number(it.profiles_count) > 0));
  const makesCnt = Number(it.makes || it.prints_count || 0);
  const ratingVal = Number(it.rating || 0);

  const statsParts = [];
  if (plat === "github") {
    statsParts.push(`⭐ ${it.likes || 0}`);
    statsParts.push(`🍴 ${it.downloads || 0}`);
  } else {
    if (it.likes !== undefined) statsParts.push(`❤️ ${it.likes || 0}`);
    if (it.downloads !== undefined) statsParts.push(`⬇️ ${it.downloads || 0}`);
    if (makesCnt > 0) statsParts.push(`🖨️ ${makesCnt}`);
    if (ratingVal > 0) statsParts.push(`⭐ ${ratingVal.toFixed(1)}`);
  }

  const techBadges = [];
  if (has3mf) techBadges.push(`<span class="slot-tag rfid">📦 .3mf</span>`);
  if (grams > 0) techBadges.push(`<span class="slot-tag">⚖️ ~${Math.round(grams)} g</span>`);
  if (mins > 0) techBadges.push(`<span class="slot-tag">⏱️ ~${mins} min</span>`);
  if (it.finish_eta_hhmm) {
    techBadges.push(`<span class="eta-clock-tag">🏁 ~${esc(it.finish_eta_hhmm)}</span>`);
  }
  if (costPln > 0) techBadges.push(`<span class="slot-tag" style="color:#4ade80">💰 ${fmtPln(costPln)}</span>`);
  if (Number(it.ams_palette_match_pct || 0) >= 60) {
    techBadges.push(`<span class="ams-match-tag">🎨 ${Math.round(Number(it.ams_palette_match_pct))}% AMS</span>`);
  }
  if (it.no_supports) {
    techBadges.push(`<span class="slot-tag">${isPlLang() ? "🚫 Bez podpór" : "🚫 Support-free"}</span>`);
  }
  if (matchedSpool) {
    techBadges.push(
      `<span class="slot-tag ${lowWarn ? "manual" : "rfid"}">${lowWarn ? "⚠️" : "🧵"} ${esc(trMatchedSpoolLabel(matchedSpool))}</span>`
    );
  }

  const encItem = encodeURIComponent(
    JSON.stringify({
      id: extId,
      external_id: extId,
      platform: plat,
      title: it.title || "Model 3D",
      author: it.author || "",
      thumbnail_url: it.thumbnail_url || "",
      web_url: it.web_url || "",
      download_url: it.download_url || "",
      weight_g: grams,
      weight_grams: grams,
      duration_sec: queueSec,
      duration_min: mins,
      print_minutes: mins,
      has_3mf: has3mf,
    })
  );

  const safeTitleJson = jsArg(it.title || "Model 3D");
  const safePlatJson = jsArg(plat);
  const safeUrlJson = jsArg(it.web_url || "");
  const safeThumbJson = jsArg(it.thumbnail_url || "");
  const pl = isPlLang();

  let primaryBtnHtml = "";
  if (plat === "smithsonian") {
    if (it.download_url) {
      const ext = String(it.download_ext || (String(it.download_url).toLowerCase().endsWith(".stl") ? ".stl" : ".zip"));
      const baseSlug = String(it.title || "smithsonian_cc0").replace(/[^a-zA-Z0-9_-]+/g, "_").slice(0, 48);
      const fname = baseSlug.endsWith(ext) ? baseSlug : `${baseSlug}${ext}`;
      const safeDlJson = jsArg(it.download_url);
      const safeFnJson = jsArg(fname);
      primaryBtnHtml = `
        <button type="button" class="btn btn-primary btn-sm" style="flex:1" onclick='downloadDirectToStudio(${safeDlJson}, ${safeFnJson}, "smithsonian", true)'>
          ${pl ? "🚀 Pobierz prosto do Studio" : "🚀 Download to Studio"}
        </button>
        <button type="button" class="btn btn-secondary btn-sm" title="${pl ? "Zapisz w Bibliotece 3D" : "Save to 3D Library"}" onclick='downloadDirectToStudio(${safeDlJson}, ${safeFnJson}, "smithsonian", false)'>📥</button>
      `;
    } else {
      primaryBtnHtml = `
        <button type="button" class="btn btn-primary btn-sm" style="flex:1" onclick='inspectModelCard("smithsonian", ${jsArg(extId)}, ${jsArg(encItem)})'>
          ${pl ? "🏛️ Pobierz CC0 do Studio" : "🏛️ Import CC0 to Studio"}
        </button>
      `;
    }
  } else if (plat === "thangs") {
    primaryBtnHtml = `
      <button type="button" class="btn btn-primary btn-sm" style="flex:1" onclick='inspectModelCard("thangs", ${jsArg(extId)}, ${jsArg(encItem)})'>
        ${pl ? "🔍 Części CAD i Studio" : "🔍 CAD Parts & Studio"}
      </button>
    `;
  } else if (plat === "myminifactory" || plat === "mmf") {
    if (it.download_url) {
      const safeDlJson = jsArg(it.download_url);
      const safeFnJson = jsArg(`${String(it.title || "mmf_model").replace(/[^a-zA-Z0-9_-]+/g, "_").slice(0, 44)}.stl`);
      primaryBtnHtml = `
        <button type="button" class="btn btn-primary btn-sm" style="flex:1" onclick='downloadDirectToStudio(${safeDlJson}, ${safeFnJson}, "myminifactory", true)'>
          ${pl ? "🚀 Pobierz do Studio" : "🚀 Download to Studio"}
        </button>
      `;
    } else {
      primaryBtnHtml = `
        <button type="button" class="btn btn-primary btn-sm" style="flex:1" onclick='openMyMiniFactoryWithWatcher(${safeUrlJson}, ${safeTitleJson})'>
          ${pl ? "🟣 Otwórz i Pobierz (Auto-Strażnik)" : "🟣 Open & Download (Auto-Catch)"}
        </button>
      `;
    }
  } else {
    primaryBtnHtml = `
      <button type="button" class="btn btn-primary btn-sm" style="flex:1" onclick='inspectModelCard(${jsArg(plat)}, ${jsArg(extId)}, ${jsArg(encItem)})'>
        ${esc(_t("disc.open_files_studio", "🚀 Pliki 3D i Bambu Studio"))}
      </button>
    `;
  }

  const rawReason = pl ? (it.reason_pl || it.reason_en || "") : (it.reason_en || "");
  const xpReward = isGamificationOn() ? Number(it.xp_reward || 0) : 0;
  const recRibbonHtml =
    rawReason || xpReward > 0
      ? `<div class="rec-card-ribbon">
           <span class="rec-reason-txt">${esc(rawReason || it.reason_badge || (pl ? "🎯 Polecany model" : "🎯 Recommended"))}</span>
           ${xpReward > 0 ? `<span class="rec-xp-gold">+${xpReward} XP</span>` : ""}
         </div>`
      : "";

  const modelKey = it.model_key || `${plat}:${extId}`;
  const showDismiss = Boolean(opts.allowDismiss || it.rec_lane || it.reason_pl);
  let dismissBtnHtml = "";
  if (showDismiss && extId) {
    const encDismiss = encodeURIComponent(
      JSON.stringify({
        model_key: modelKey,
        platform: plat,
        external_id: extId,
        title: it.title || "Model 3D",
      })
    );
    dismissBtnHtml = `<button type="button" class="btn btn-ghost btn-sm dismiss-rec-btn" title="${esc(_t("rec.dismiss_tip", "Ukryj propozycję / Już drukowałem"))}" onclick='dismissRecommendationModel(${jsArg(encDismiss)}, this)'>🙈</button>`;
  }

  const similarBtnHtml =
    opts.context !== "similar"
      ? `<button type="button" class="btn btn-secondary btn-sm" title="${esc(_t("disc.similar_tip"))}" onclick='openSimilarModelsModal(${jsArg(encItem)})'>🔥</button>`
      : "";

  return `
    <div class="spool-card" data-model-key="${esc(modelKey)}">
      ${recRibbonHtml}
      ${it.thumbnail_url ? `<img class="model-card-cover" src="${esc(it.thumbnail_url)}" alt="" loading="lazy" onerror="this.onerror=null;this.replaceWith(Object.assign(document.createElement('div'),{className:'model-card-cover',style:'display:grid;place-items:center;font-size:2.2rem',textContent:'🧊'}))" />` : `<div class="model-card-cover" style="display:grid;place-items:center;font-size:2.2rem">🧊</div>`}
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:6px">
          ${platBadge}
          <span class="muted-line" style="font-size:0.74rem">${statsParts.join(" • ")}</span>
        </div>
        <h3 class="model-card-title-clamp" title="${esc(it.title)}">${esc(it.title)}</h3>
        <div class="muted-line">${esc(_t("disc.author", { author: it.author || (pl ? "Twórca 3D" : "3D Creator") }))}${it.license ? ` • ${esc(it.license)}` : ""}</div>
        ${techBadges.length ? `<div class="spool-badges" style="margin-top:6px">${techBadges.join("")}</div>` : ""}
      </div>
      <div class="btn-row wrap" style="margin-top:auto">
        ${primaryBtnHtml}
        <button type="button" class="btn btn-secondary btn-sm bookmark-star-btn ${isSaved ? "saved" : ""}" data-bm-key="${esc(bmKey)}" title="${esc(isSaved ? _t("disc.bookmark_saved") : _t("disc.bookmark_save"))}" onclick='toggleModelBookmarkEnc(${jsArg(encItem)}, this)'>${isSaved ? "⭐" : "☆"}</button>
        <button type="button" class="btn btn-secondary btn-sm" title="${pl ? "Dodaj do kolejki druku" : "Add to print queue"}" onclick='addModelToQueue(${safeTitleJson}, ${safePlatJson}, ${safeUrlJson}, ${safeThumbJson}, ${grams}, ${queueSec})'>➕</button>
        ${similarBtnHtml}
        ${dismissBtnHtml}
        ${safeUrl(it.web_url) ? `<a href="${safeUrl(it.web_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-ghost btn-sm" style="text-decoration:none" title="${pl ? "Otwórz stronę źródłową" : "Open source page"}">↗</a>` : ""}
      </div>
    </div>`;
}

function renderModelSearchCards(items, emptyMsg) {
  const grid = $("#models-results-grid");
  if (!grid) return;
  if ($("#models-results-count")) {
    $("#models-results-count").textContent = items.length
      ? _t("disc.models_ready", { count: items.length }, `${items.length} modeli gotowych do pobrania`)
      : "";
  }
  if (!items.length) {
    grid.innerHTML = `<div class="card" style="grid-column:1 / -1"><p class="muted-line">${esc(emptyMsg)}</p></div>`;
    return;
  }
  grid.innerHTML = items.map((it) => renderSingleModelCardHtml(it)).join("");
}

function renderBlueprintCardHtml(bp, opts = {}) {
  const pl = isPlLang();
  const titleTxt = pl ? (bp.title || bp.title_pl || "Blueprint 3D") : (bp.title_en || bp.title || "3D Blueprint");
  const whyTxt = pl ? (bp.why || bp.why_pl || "") : (bp.why_en || bp.why || "");
  const safeQ = jsArg(bp.query || titleTxt || "bambu lab");
  const safeTitle = jsArg(titleTxt);
  const xpVal = isGamificationOn() ? Number(bp.xp || bp.xp_reward || 110) : 0;
  const costPln = Number(bp.estimated_cost_pln || 0);
  const reasonTxt = pl
    ? bp.reason_pl || (bp.theme_label ? `${bp.theme_icon || "💡"} ${bp.theme_label}` : "")
    : bp.reason_en || (bp.theme_label ? `${bp.theme_icon || "💡"} ${bp.theme_label}` : "💡 Proven Blueprint");
  const mKey = `blueprint:${bp.id || titleTxt}`;
  let dismissHtml = "";
  if (opts.allowDismiss && bp.id) {
    const encDis = encodeURIComponent(
      JSON.stringify({
        model_key: mKey,
        platform: "blueprint",
        external_id: String(bp.id),
        title: titleTxt,
      })
    );
    dismissHtml = `<button type="button" class="btn btn-ghost btn-sm dismiss-rec-btn" title="${esc(_t("rec.dismiss_tip", "Ukryj propozycję"))}" onclick='dismissRecommendationModel(${jsArg(encDis)}, this)'>🙈</button>`;
  }

  return `
    <div class="idea-card" data-model-key="${esc(mKey)}">
      <div>
        ${
          reasonTxt || xpVal > 0
            ? `<div class="rec-card-ribbon" style="margin-bottom:8px">
                 <span class="rec-reason-txt">${esc(reasonTxt || (pl ? "💡 Sprawdzony Blueprint" : "💡 Proven Blueprint"))}</span>
                 ${xpVal > 0 ? `<span class="rec-xp-gold">+${xpVal} XP</span>` : ""}
               </div>`
            : ""
        }
        <div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-bottom:5px">
          <span class="slot-tag">${esc(bp.mat || "PLA")} • ~${bp.grams || 30} g • ~${bp.mins || 45} min${costPln > 0 ? ` • ${fmtPln(costPln)}` : ""}</span>
          <span class="slot-tag ${bp.ready_spool ? "rfid" : ""}">${bp.ready_spool ? (bp.in_ams_now ? (pl ? "⚡ W AMS!" : "⚡ In AMS!") : esc(_t("disc.has_spool"))) : esc(bp.diff || (pl ? "Projekt" : "Project"))}</span>
        </div>
        <strong style="font-size:0.91rem;display:block;margin-bottom:4px">${esc(bp.theme_icon || "💡")} ${esc(titleTxt)}</strong>
        <div class="muted-line" style="font-size:0.78rem">${esc(whyTxt)}</div>
        ${bp.ready_spool ? `<div class="muted-line" style="margin-top:5px;color:#4ade80;font-size:0.76rem">🧵 ${pl ? "Pasuje" : "Match"}: <strong>${esc(trMatchedSpoolLabel(bp.ready_spool))}</strong></div>` : ""}
      </div>
      <div class="btn-row wrap">
        <button type="button" class="btn btn-primary btn-sm" style="flex:1" onclick='openBlueprintModelsInSearch(${safeQ})'>${pl ? "🔍 Szukaj w 6 bazach" : "🔍 Search 6 Engines"}</button>
        <button type="button" class="btn btn-secondary btn-sm" onclick='openQuoteModal(${safeTitle}, ${Number(bp.grams || 30)}, ${Number(bp.mins || 45) * 60})'>💰</button>
        ${dismissHtml}
      </div>
    </div>`;
}

window.openSimilarModelsModal = async (encodedJson) => {
  try {
    const it = JSON.parse(decodeURIComponent(encodedJson));
    const pl = isPlLang();
    openModal("modal-similar-models");
    if ($("#similar-modal-title")) {
      $("#similar-modal-title").textContent = `${_t("modal.similar_title")} — ${it.title || ""}`.slice(0, 96);
    }
    if ($("#similar-modal-sub")) {
      $("#similar-modal-sub").textContent = pl
        ? `Przeszukiwanie 6 baz 3D pod kątem podobnej tematyki oraz projektów autora „${it.author || "—"}”…`
        : `Searching 6 3D engines for similar designs and models by “${it.author || "—"}”…`;
    }
    const grid = $("#similar-modal-grid");
    if (grid) grid.innerHTML = `<div class="muted-line">⏳ …</div>`;
    const qs = new URLSearchParams({
      title: String(it.title || ""),
      author: String(it.author || ""),
      platform: String(it.platform || ""),
      exclude_id: String(it.external_id || it.id || ""),
    });
    const res = await api(`/api/recommendations/similar?${qs.toString()}`);
    const items = res.items || [];
    if ($("#similar-modal-sub")) {
      $("#similar-modal-sub").textContent = pl
        ? `Znaleziono ${items.length} pokrewnych modeli 3D (w tym od tego samego twórcy):`
        : `Found ${items.length} related 3D models (including same creator):`;
    }
    if (grid) {
      grid.innerHTML = items.length
        ? items.map((m) => renderSingleModelCardHtml(m, { context: "similar" })).join("")
        : `<p class="muted-line">${pl ? "Brak dodatkowych podobnych modeli." : "No additional similar models found."}</p>`;
    }
  } catch (err) {
    toast(err.message, "error");
  }
};

window.openBlueprintModelsInSearch = (queryStr) => {
  if (state.activeTab !== "models") {
    window.switchTab("models");
  }
  window.quickSearchIdea(queryStr);
};

/* =========================================================================
   v7.0 DASHBOARD HERO PICKS + RPG GAMIFICATION 2.0 + 200-280+ REC HUB
   ========================================================================= */

function renderDashboardHeroRecs(dashData) {
  const card = $("#dash-recs-card");
  if (!card || !dashData) return;
  const g = dashData.gamification || state.recData?.gamification || {};
  const taste = dashData.taste_profile || state.recData?.taste_profile || {};
  const snap = dashData.recommendations_snapshot || {};

  const strip = $("#dash-rpg-taste-strip");
  if (strip) {
    const lv = g.level || 1;
    const maxLv = g.max_level || 50;
    const xpPct = Math.min(100, Math.max(4, Number(g.level_progress_pct ?? 20)));
    const streakDays = Number(g.streak_days || 0);
    const topThemes = taste.top_themes || [];
    const pl = isPlLang();

    const themeTagsHtml = topThemes
      .map((t) => {
        const exHint = Array.isArray(t.examples) && t.examples.length ? `${pl ? "Po wydrukach" : "From prints"}: ${t.examples.slice(0, 3).join(", ")}` : t.label || t.short;
        return `<button type="button" class="taste-tag-mini ${t.pinned ? "pinned" : ""}" title="${esc(exHint)}" onclick='jumpToRecHubTheme(${jsArg(t.id)})'>
          ${esc(t.icon || "🎯")} ${esc(t.short || t.label)}${t.pinned ? " 📌" : ""}
        </button>`;
      })
      .join("");

    const rpgRowHtml = isGamificationOn()
      ? `<div class="dash-rpg-row">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
            <strong style="font-size:0.9rem;color:#f8fafc">${esc(_t("rpg.level_fmt", { lv, max: maxLv }))} • ${esc(g.rank_title || (pl ? "🌱 Adept Pierwszej Warstwy I" : "🌱 First Layer Novice I"))}</strong>
            ${g.league_name ? `<span class="slot-tag rfid">${esc(g.league_icon || "🏅")} ${esc(g.league_name)}</span>` : ""}
            <span class="dash-rpg-bar-mini"><div style="width:${xpPct}%"></div></span>
            <span style="font-size:0.78rem;color:#4ade80;font-weight:700">${g.xp || 0} / ${g.next_rank_xp || 80} XP</span>
            <span class="slot-tag streak-pill">${esc(_t("rpg.streak_fmt", { days: streakDays }))}</span>
            ${g.weekly_boss ? `<span class="slot-tag" style="border:1px solid rgba(245,158,11,0.45);color:#fde68a">👑 Boss +${g.weekly_boss.xp_bonus || 450} XP</span>` : ""}
          </div>
          <span class="muted-line" style="font-size:0.75rem">${esc(g.rank_perk || "")}</span>
        </div>`
      : "";

    strip.innerHTML = `
      ${rpgRowHtml}
      ${
        themeTagsHtml
          ? `<div class="dash-taste-tags">
               <span class="muted-line" style="font-size:0.76rem;font-weight:700">${esc(_t("dash_rec.taste_detected"))}</span>
               ${themeTagsHtml}
             </div>`
          : ""
      }
    `;
  }

  const grid = $("#dash-hero-picks-grid");
  if (!grid) return;

  const pickLimit = state.dashHeroExpanded ? 12 : 4;
  const toggleBtn = $("#btn-dash-toggle-all-recs");
  if (toggleBtn) {
    toggleBtn.textContent = state.dashHeroExpanded
      ? _t("dash_rec.show_less", "Show 4 picks")
      : _t("dash_rec.show_all", "Show all 12 picks");
  }

  if (state.dashHeroPicks && state.dashHeroPicks.length) {
    grid.innerHTML = state.dashHeroPicks
      .slice(0, pickLimit)
      .map((it) => renderSingleModelCardHtml(it, { allowDismiss: true, context: "dash" }))
      .join("");
  } else {
    // Zero-latency instant fallback from recommendations_snapshot.top_picks_instant while live 12 picks stream in!
    const instantPicks = (snap.top_picks_instant || []).slice(0, pickLimit);
    if (instantPicks.length) {
      grid.innerHTML = instantPicks.map((bp) => renderBlueprintCardHtml(bp, { allowDismiss: true })).join("");
    }
  }

  if (state.activeTab === "rpg" && !state.dashHeroLoadedOnce && !state.dashHeroLoading) {
    fetchDashboardLiveHeroPicks(false);
  }
}

window.toggleDashHeroExpand = () => {
  state.dashHeroExpanded = !state.dashHeroExpanded;
  if (state.dashboard) renderDashboardHeroRecs(state.dashboard);
};

window.jumpToRecHubTheme = (themeId) => {
  const themeToPurpose = {
    automotive: "car_auto",
    printer_mods: "printer_upgrade",
    workshop_org: "workshop",
    mechanical: "mechanical",
    kit_cards_models: "kit_cards",
    high_roi: "sell_roi",
    edc_fidgets: "fun_flexi",
    flexi_art: "fun_flexi",
  };
  const purp = themeToPurpose[themeId] || "all";
  if ($("#sel-rec-purpose")) $("#sel-rec-purpose").value = purp;
  state.recActiveLane = "all";
  window.switchTab("models");
  if (typeof window.setPcModelsSub === "function") window.setPcModelsSub("picks");
  loadPersonalizedRecommendations(1, false);
  setTimeout(() => $("#rec-hub-card")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
};

async function fetchDashboardLiveHeroPicks(incrementSeed = false, opts = {}) {
  const userInitiated = Boolean(incrementSeed || (opts && opts.userInitiated));
  const expMode = String(state.dashboard?.settings?.ui_experience_mode || localStorage.getItem("sp_ui_exp_mode") || "clean").toLowerCase();
  // Avoid background recommendation prefetch spam in Clean Mode or before the user opens Discover/Models.
  if (!userInitiated && (expMode === "clean" || (!state._userOpenedDiscover && state.activeTab !== "models" && state.activeTab !== "rpg"))) {
    return;
  }
  if (state.dashHeroLoading) return;
  state.dashHeroLoading = true;
  const gen = state._langGen;
  if (incrementSeed) {
    state.dashRecSeed += 1;
    state.recSeed = state.dashRecSeed;
  }
  const btn = $("#btn-dash-refresh-recs");
  if (btn && incrementSeed) {
    btn.disabled = true;
    btn.textContent = isPlLang() ? "⏳ Losowanie świeżych modeli…" : "⏳ Shuffling fresh picks…";
  }
  try {
    const curLang = typeof window.getCurrentLang === "function" ? window.getCurrentLang() : "en";
    const prefetchFlag = userInitiated ? "" : "&prefetch=true";
    const res = await api(
      `/api/recommendations?purpose=all&time_mode=auto&spool_id=0&only_3mf=false&lang=${encodeURIComponent(curLang)}&page=1&seed=${state.dashRecSeed}${prefetchFlag}`
    );
    if (gen !== state._langGen) return;
    state.dashHeroLoadedOnce = true;
    const picks = (res.hero_picks && res.hero_picks.length ? res.hero_picks : (res.all_items || []).slice(0, 12));
    state.dashHeroPicks = picks;

    // Pre-warm full Recommendation Hub in memory if not yet customized!
    if (!state.recData || incrementSeed) {
      state.recData = res;
      state.recPage = 1;
      state.recAllItems = res.all_items || [];
      state.recLanes = (res.lanes || []).map((ln) => ({ ...ln, items: [...(ln.items || [])] }));
      state.recSmartBlueprints = res.smart_blueprints || [];
      state.recHasMore = Boolean(res.has_more);
      state.recDismissedCount = Number(res.dismissed_count || 0);
      if (state.activeTab === "models") {
        renderRecommendationsView();
      }
    }
    if (res.gamification) {
      if (state.dashboard) state.dashboard.gamification = res.gamification;
      renderRpgGamificationCard(res.gamification, state.discoverData?.low_spool_tip || "");
    }
    if (res.taste_profile && state.dashboard) {
      state.dashboard.taste_profile = res.taste_profile;
    }
    if (state.dashboard) {
      renderDashboardHeroRecs(state.dashboard);
    } else if ($("#dash-hero-picks-grid") && picks.length) {
      $("#dash-hero-picks-grid").innerHTML = picks
        .slice(0, state.dashHeroExpanded ? 12 : 4)
        .map((it) => renderSingleModelCardHtml(it, { allowDismiss: true, context: "dash" }))
        .join("");
    }
    if (incrementSeed) {
      toast(
        isPlLang()
          ? `🎯 Załadowano świeży zestaw propozycji (${(res.all_items || []).length} żywych modeli w puli)!`
          : `🎯 Loaded fresh recommendation set (${(res.all_items || []).length} live models in pool)!`
      );
    }
  } catch (err) {
    if (gen !== state._langGen) return;
    if (incrementSeed) toast(err.message, "error");
  } finally {
    if (gen === state._langGen) {
      state.dashHeroLoading = false;
      if (btn) {
        btn.disabled = false;
        btn.textContent = _t("dash_rec.shuffle_btn", "🔄 Shuffle Recommendations");
      }
    }
  }
}

window.setRpgSubView = (viewName) => {
  state.rpgSubView = viewName || "near";
  const g = state.discoverData?.gamification || state.recData?.gamification || state.dashboard?.gamification;
  if (g) renderRpgGamificationCard(g, state.discoverData?.low_spool_tip || "");
};

window.activateZeroWasteBounty = (spoolId, maxGrams, queryStr) => {
  if (state.activeTab !== "models") window.switchTab("models");
  if (typeof window.setPcModelsSub === "function") window.setPcModelsSub("search");
  state.spoolEndFilterActive = true;
  $("#btn-filter-spool-end")?.classList.add("active");
  if ($("#inp-filter-max-g")) $("#inp-filter-max-g").value = String(maxGrams || 90);
  if ($("#sel-filter-spool") && spoolId) $("#sel-filter-spool").value = String(spoolId);
  if ($("#sel-model-sort")) $("#sel-model-sort").value = "spool_killer";
  if ($("#inp-model-query")) $("#inp-model-query").value = queryStr || "";
  updateProFiltersBadge();
  run3DModelSearch(1, false);
  setTimeout(() => $("#mega-search-card")?.scrollIntoView({ behavior: "smooth", block: "start" }), 40);
};

function renderRpgGamificationCard(g, lowSpoolTip = "") {
  if (!g) return;
  if (!isGamificationOn() || g.enabled === false) {
    applyGamificationVisibility(false);
    return;
  }
  const pl = isPlLang();
  const lv = Number(g.level || 1);
  const maxLv = Number(g.max_level || 50);
  const xpPct = Math.min(100, Math.max(4, Number(g.level_progress_pct ?? 15)));
  const doneCh = Number(g.completed_challenges || 0);
  const totCh = Number(g.total_challenges || (g.challenges?.length || 60));
  const doneNodes = Number(g.unlocked_skill_nodes || 0);
  const totNodes = Number(g.total_skill_nodes || 96);

  if ($("#disc-rank-title")) {
    $("#disc-rank-title").textContent = `🏆 ${_t("rpg.level_fmt", { lv, max: maxLv })} — ${g.rank_title || "🌱"}`;
  }
  if ($("#rpg-league-badge")) {
    $("#rpg-league-badge").textContent = `${g.league_icon || "🏅"} ${g.league_name || (pl ? "Liga I: Żelazo" : "League I: Iron")}`;
  }
  if ($("#rpg-level-badge")) {
    $("#rpg-level-badge").textContent = `Lv. ${lv} / ${maxLv}`;
  }
  if ($("#rpg-streak-badge")) {
    $("#rpg-streak-badge").textContent = _t("rpg.streak_fmt", { days: g.streak_days ?? 0 });
  }
  if ($("#rpg-week-badge")) {
    $("#rpg-week-badge").textContent = _t("rpg.week_fmt", { cnt: g.prints_last_7_days ?? 0 });
  }
  if ($("#rpg-trees-badge")) {
    $("#rpg-trees-badge").textContent = `🌳 ${pl ? "Skille" : "Skills"}: ${doneNodes} / ${totNodes}`;
  }
  if ($("#disc-ch-badge")) {
    $("#disc-ch-badge").textContent = `🏅 ${_t("disc.challenges_badge", { done: doneCh, total: totCh })}`;
  }
  if ($("#disc-kg-badge")) {
    $("#disc-kg-badge").textContent = `⚖️ ${_t("disc.kg_badge", { kg: Number(g.total_kg_printed || 0).toFixed(2) })}`;
  }
  if ($("#disc-xp-bar")) $("#disc-xp-bar").style.width = `${xpPct}%`;
  if ($("#disc-xp-text")) {
    const toNext = g.xp_to_next_rank !== undefined ? ` • ${pl ? "brakuje" : "need"} ${g.xp_to_next_rank} XP` : "";
    $("#disc-xp-text").textContent = `${g.xp || 0} XP / ${g.next_rank_xp || 80} XP${toNext}`;
  }

  if ($("#disc-low-spool-tip")) {
    const parts = [];
    if (g.rank_perk) parts.push(`✨ <strong>${pl ? "Bonus rangi" : "Rank Perk"}:</strong> ${esc(g.rank_perk)}`);
    if (lowSpoolTip) parts.push(`💡 <strong>Zero-Waste:</strong> ${esc(lowSpoolTip)}`);
    if (parts.length) $("#disc-low-spool-tip").innerHTML = parts.join(" &nbsp;•&nbsp; ");
  }

  // Dynamic Zero-Waste Bounty (<120g spool)
  const bountyBox = $("#rpg-zero-waste-banner");
  if (bountyBox) {
    const zb = g.zero_waste_bounty;
    if (zb && zb.active) {
      bountyBox.classList.remove("hidden");
      const dotCls = isDarkHexColor(zb.hex) ? " dark-spool-ring" : "";
      bountyBox.innerHTML = `
        <div style="flex:1;min-width:240px">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:3px">
            <span class="rec-xp-gold">+${zb.xp} XP</span>
            <span class="bd-dot${dotCls}" style="background:${esc(zb.hex || "#f59e0b")}"></span>
            <strong style="color:#fde68a">${esc(zb.title)}</strong>
          </div>
          <div class="muted-line" style="color:#e2e8f0">${esc(zb.desc)}</div>
        </div>
        <button type="button" class="btn btn-primary btn-sm" onclick='activateZeroWasteBounty(${Number(zb.spool_id || 0)}, ${Number(zb.max_grams || 90)}, ${jsArg(zb.search_query || "")})'>
          ${esc(_t("rpg.bounty_btn"))}
        </button>
      `;
    } else {
      bountyBox.classList.add("hidden");
    }
  }

  // Sub-view buttons active state & dynamic counts
  const sub = state.rpgSubView || "near";
  if ($("#btn-rpg-tab-near")) {
    $("#btn-rpg-tab-near").textContent = _t("rpg.tab_near");
    $("#btn-rpg-tab-near").classList.toggle("active", sub === "near");
  }
  if ($("#btn-toggle-skill-trees")) {
    $("#btn-toggle-skill-trees").textContent = _t("rpg.trees_btn_max", { done: doneNodes, total: totNodes });
    $("#btn-toggle-skill-trees").classList.toggle("active", sub === "trees");
  }
  if ($("#btn-toggle-challenges")) {
    $("#btn-toggle-challenges").textContent = _t("rpg.challenges_btn_max", { done: doneCh, total: totCh });
    $("#btn-toggle-challenges").classList.toggle("active", sub === "challenges");
  }
  if ($("#btn-toggle-ranks-ladder")) {
    $("#btn-toggle-ranks-ladder").textContent = _t("rpg.ranks_btn");
    $("#btn-toggle-ranks-ladder").classList.toggle("active", sub === "ranks");
  }
  if ($("#btn-toggle-seasonal-badges")) {
    $("#btn-toggle-seasonal-badges").textContent = `${_t("rpg.badges_btn")} (${g.unlocked_seasonal_badges || 0}/${g.total_seasonal_badges || 12})`;
    $("#btn-toggle-seasonal-badges").classList.toggle("active", sub === "badges");
  }

  // Weekly Boss Print Banner (+440-750 XP)
  const bossEl = $("#rpg-weekly-boss-banner");
  if (bossEl) {
    const boss = g.weekly_boss;
    if (boss && boss.title) {
      const safeBossQ = jsArg(boss.query || "dummy 13 kit card");
      bossEl.classList.remove("hidden");
      bossEl.innerHTML = `
        <div style="flex:1;min-width:250px">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px">
            <span class="boss-xp-pill">👑 +${boss.xp_bonus || 450} XP</span>
            <strong style="font-size:0.95rem;color:#fef08a">${esc(boss.title)}</strong>
            ${boss.est_hours ? `<span class="slot-tag">⏱️ ${esc(boss.est_hours)} • ${esc(boss.difficulty || "")}</span>` : ""}
          </div>
          <div class="muted-line" style="color:#e2e8f0">${esc(boss.desc || "")}</div>
        </div>
        <div class="btn-row wrap">
          <button type="button" class="btn btn-primary" onclick='quickSearchIdea(${safeBossQ})'>
            ${esc(_t("rpg.boss_fight_btn"))}
          </button>
        </div>
      `;
    } else {
      bossEl.classList.add("hidden");
    }
  }

  // Sub-view 1: Near 100% Completion
  const nearGrid = $("#rpg-near-grid");
  if (nearGrid) {
    nearGrid.classList.toggle("hidden", sub !== "near");
    if (sub === "near") {
      nearGrid.innerHTML = (g.near_completion || [])
        .slice(0, 8)
        .map((q) => {
          const safeQ = jsArg(q.search_query || "bambu lab");
          return `
            <div class="challenge-card clickable-challenge" onclick='quickSearchIdea(${safeQ})'>
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
                <strong>${esc(q.icon)} ${esc(q.title)}</strong>
                <span class="slot-tag manual">+${q.xp} XP</span>
              </div>
              <div class="muted-line" style="font-size:0.77rem">${esc(q.desc)}</div>
              <div>
                <div style="display:flex;justify-content:space-between;font-size:0.75rem;margin-bottom:3px">
                  <span>${pl ? "Postęp" : "Progress"}: <strong>${q.progress} / ${q.target}</strong></span>
                  <strong>${q.pct}%</strong>
                </div>
                <div class="mini-bar"><div class="mini-bar-fill" style="width:${q.pct}%"></div></div>
              </div>
              <button type="button" class="btn btn-secondary btn-sm" onclick='event.stopPropagation(); quickSearchIdea(${safeQ})'>
                ${esc(_t("rpg.pick_models_btn"))}
              </button>
            </div>`;
        })
        .join("");
    }
  }

  // Sub-view 2: 16 Skill Trees × 6 Tiers = 96 Mastery Nodes
  const treesWrap = $("#rpg-trees-wrap");
  if (treesWrap) {
    treesWrap.classList.toggle("hidden", sub !== "trees");
    if (sub === "trees") {
      const trees = g.skill_trees || [];
      const tFilterBar = $("#rpg-tree-filter-bar");
      if (tFilterBar) {
        tFilterBar.innerHTML = [
          `<button type="button" class="chip-btn ${state.rpgTreeFilter === "all" ? "active" : ""}" onclick="state.rpgTreeFilter='all';setRpgSubView('trees')">${esc(_t("rpg.all_trees"))}</button>`,
          ...trees.map(
            (tr) =>
              `<button type="button" class="chip-btn ${state.rpgTreeFilter === tr.id ? "active" : ""}" onclick='state.rpgTreeFilter=${jsArg(tr.id)};setRpgSubView("trees")'>${esc(tr.icon)} ${esc(tr.title)} (${tr.unlocked_count}/${tr.total_count})</button>`
          ),
        ].join("");
      }
      const visibleTrees = state.rpgTreeFilter === "all" ? trees : trees.filter((tr) => tr.id === state.rpgTreeFilter);
      const treesGrid = $("#rpg-skill-trees-grid");
      if (treesGrid) {
        treesGrid.innerHTML = visibleTrees
          .map((tr) => {
            const nodesHtml = (tr.nodes || [])
              .map((nd) => {
                const safeNodeQ = jsArg(nd.query || tr.title || "bambu lab");
                return `
                  <div class="skill-node-box ${nd.done ? "unlocked" : ""}">
                    <div>
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:4px">
                        <span class="skill-tier-pill">Tier ${nd.tier}</span>
                        <span class="slot-tag ${nd.done ? "rfid" : "manual"}">${nd.done ? `✅ +${nd.xp} XP` : `+${nd.xp} XP`}</span>
                      </div>
                      <strong style="display:block;margin:3px 0 4px;font-size:0.81rem">${esc(nd.title)}</strong>
                      <div style="display:flex;justify-content:space-between;font-size:0.71rem;color:var(--text-muted);margin-bottom:3px">
                        <span>${nd.progress} / ${nd.target}</span>
                        <span>${nd.pct}%</span>
                      </div>
                      <div class="mini-bar"><div class="mini-bar-fill" style="width:${nd.pct}%"></div></div>
                    </div>
                    <button type="button" class="btn btn-secondary btn-sm" style="width:100%;padding:4px 7px;font-size:0.71rem" onclick='quickSearchIdea(${safeNodeQ})'>
                      ${esc(_t("rpg.pick_models_btn"))}
                    </button>
                  </div>`;
              })
              .join("");
            return `
              <div class="skill-tree-card">
                <div class="skill-tree-head">
                  <div>
                    <strong style="font-size:0.92rem">${esc(tr.icon)} ${esc(tr.title)}</strong>
                    <div class="muted-line" style="font-size:0.75rem">${esc(tr.subtitle || "")}</div>
                  </div>
                  <span class="slot-tag ${tr.unlocked_count === tr.total_count ? "rfid" : ""}">${tr.unlocked_count || 0}/${tr.total_count || 6} (${tr.pct || 0}%)</span>
                </div>
                <div class="mini-bar"><div class="mini-bar-fill" style="width:${tr.pct || 0}%"></div></div>
                <div class="skill-nodes-list">${nodesHtml}</div>
              </div>`;
          })
          .join("");
      }
    }
  }

  // Sub-view 3: 60 Operational Challenges with 5-Category Filter & Search
  const chWrap = $("#rpg-challenges-wrap");
  if (chWrap) {
    chWrap.classList.toggle("hidden", sub !== "challenges");
    if (sub === "challenges") {
      const cats = g.challenge_categories || [];
      const allCh = g.challenges || [];
      const catsBar = $("#rpg-ch-cats-bar");
      if (catsBar) {
        catsBar.innerHTML = [
          `<button type="button" class="chip-btn ${state.rpgChCatFilter === "all" ? "active" : ""}" onclick="state.rpgChCatFilter='all';setRpgSubView('challenges')">${esc(_t("rpg.all_ch"))}</button>`,
          ...cats.map((c) => {
            const cnt = allCh.filter((x) => x.category === c.id).length;
            return `<button type="button" class="chip-btn ${state.rpgChCatFilter === c.id ? "active" : ""}" onclick='state.rpgChCatFilter=${jsArg(c.id)};setRpgSubView("challenges")'>${esc(c.icon)} ${esc(c.label)} (${cnt})</button>`;
          }),
        ].join("");
      }
      const qTerm = String(state.rpgChSearch || "").trim().toLowerCase();
      const filteredCh = allCh.filter((ch) => {
        if (state.rpgChCatFilter !== "all" && ch.category !== state.rpgChCatFilter) return false;
        if (qTerm && !`${ch.title} ${ch.desc}`.toLowerCase().includes(qTerm)) return false;
        return true;
      });
      const chGrid = $("#disc-challenges-grid");
      if (chGrid) {
        chGrid.innerHTML = filteredCh
          .map((ch) => {
            const safeQ = jsArg(ch.search_query || "bambu lab");
            return `
              <div class="challenge-card clickable-challenge ${ch.done ? "done" : ""}" onclick='quickSearchIdea(${safeQ})'>
                <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
                  <strong>${esc(ch.icon)} ${esc(ch.title)}</strong>
                  <span class="slot-tag ${ch.done ? "rfid" : "manual"}">${ch.done ? `✅ +${ch.xp} XP` : `+${ch.xp} XP`}</span>
                </div>
                <div class="muted-line" style="font-size:0.78rem">${esc(ch.desc)}</div>
                <div>
                  <div style="display:flex;justify-content:space-between;font-size:0.76rem;margin-bottom:4px">
                    <span>${pl ? "Postęp" : "Progress"}: <strong>${ch.progress} / ${ch.target}</strong></span>
                    <span>${ch.pct}%</span>
                  </div>
                  <div class="mini-bar"><div class="mini-bar-fill" style="width:${ch.pct}%"></div></div>
                </div>
                <button type="button" class="btn btn-secondary btn-sm" onclick='event.stopPropagation(); quickSearchIdea(${safeQ})'>
                  ${esc(_t("disc.find_challenge_models"))}
                </button>
              </div>`;
          })
          .join("");
      }
    }
  }

  // Sub-view 4: 50 Ranks & 10 Leagues Progression Ladder
  const ranksGrid = $("#rpg-ranks-ladder-grid");
  if (ranksGrid) {
    ranksGrid.classList.toggle("hidden", sub !== "ranks");
    if (sub === "ranks") {
      const leaguesRow = (g.leagues || [])
        .map(
          (lg) =>
            `<span class="slot-tag ${lg.current ? "rfid" : ""}" style="${lg.unlocked ? `border-color:${esc(lg.color)}` : "opacity:0.6"}">${esc(lg.icon)} ${esc(lg.name)} (Lv.${lg.min_lvl}–${lg.max_lvl})</span>`
        )
        .join("");
      const ranksCards = (g.ranks_ladder || [])
        .map((rk) => {
          const isCurrent = Number(rk.level) === lv;
          return `
            <div class="rank-step-card ${rk.unlocked ? "unlocked" : ""} ${isCurrent ? "current-rank" : ""}">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                <strong>Lv.${rk.level}: ${esc(rk.title)}</strong>
                <span class="slot-tag ${rk.unlocked ? "rfid" : ""}">${rk.xp_required} XP</span>
              </div>
              <div class="muted-line" style="font-size:0.72rem;margin-top:2px">${esc(rk.league_icon || "")} ${esc(rk.league_name || "")} • ${esc(rk.perk || "")}</div>
            </div>`;
        })
        .join("");
      ranksGrid.innerHTML = `<div style="grid-column:1/-1;display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px">${leaguesRow}</div>${ranksCards}`;
    }
  }

  // Sub-view 5: 12 Seasonal Badges
  const badgesGrid = $("#rpg-seasonal-badges-grid");
  if (badgesGrid) {
    badgesGrid.classList.toggle("hidden", sub !== "badges");
    if (sub === "badges") {
      badgesGrid.innerHTML = (g.seasonal_badges || [])
        .map((sb) => {
          const safeQ = jsArg(sb.query || "bambu lab");
          return `
            <div class="rank-step-card ${sb.unlocked ? "unlocked" : ""}" style="cursor:pointer" onclick='quickSearchIdea(${safeQ})'>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                <strong>${esc(sb.icon)} ${esc(sb.title)}</strong>
                <span class="slot-tag ${sb.unlocked ? "rfid" : "manual"}">${sb.unlocked ? `✅ +${sb.xp} XP` : `+${sb.xp} XP`}</span>
              </div>
              <div class="muted-line" style="font-size:0.74rem;margin:4px 0">${sb.progress} / ${sb.target} (${sb.pct}%)</div>
              <div class="mini-bar"><div class="mini-bar-fill" style="width:${sb.pct}%"></div></div>
            </div>`;
        })
        .join("");
    }
  }
}

function populateRecSpoolSelect() {
  const spools = state.dashboard?.spools || [];
  ["#sel-rec-spool", "#sel-filter-spool"].forEach((selId) => {
    const sel = $(selId);
    if (!sel || document.activeElement === sel) return;
    const curVal = sel.value || "0";
    const allOpt = `<option value="0">${esc(_t("rec.spool_all", "Wszystkie szpule z magazynu"))}</option>`;
    const spoolOpts = spools
      .map((sp) => {
        const slotMark = sp.assigned_slots?.length ? "⚡ AMS • " : "";
        return `<option value="${sp.id}" ${String(sp.id) === String(curVal) ? "selected" : ""}>#${sp.id} ${slotMark}${esc(sp.material)} ${esc(sp.subtype || "")} ${esc(sp.color_name)} (${Math.round(sp.remaining_g)}g)</option>`;
      })
      .join("");
    sel.innerHTML = allOpt + spoolOpts;
    if ([...sel.options].some((o) => o.value === String(curVal))) {
      sel.value = String(curVal);
    }
  });
}

const REC_LANE_SHORT_LABELS = {
  for_you: "🧬 Twój Styl",
  recent_inspired: "🚀 Po ostatnich wydrukach",
  xp_quests: "🏆 Misje +XP",
  spool_match: "🧵 Pod Twoje Szpule",
  time_fit: "⏱️ Na teraz",
  mechanical_pip: "⚙️ Mechanika",
  high_roi: "💰 Hity ROI",
  explore_new: "🧭 Nowe Horyzonty",
};

const REC_LANE_SHORT_LABELS_EN = {
  for_you: "🧬 Your Style",
  recent_inspired: "🚀 Inspired by Recent",
  xp_quests: "🏆 +XP Quests",
  spool_match: "🧵 Match My Spools",
  time_fit: "⏱️ Fits Right Now",
  mechanical_pip: "⚙️ Mechanical",
  high_roi: "💰 High-ROI Hits",
  explore_new: "🧭 New Horizons",
};

function getRecLaneShortLabels() {
  return isPlLang() ? REC_LANE_SHORT_LABELS : REC_LANE_SHORT_LABELS_EN;
}

async function loadPersonalizedRecommendations(page = 1, append = false) {
  if (append && state.recLoading) return;
  const reqSeq = (state._recReqSeq = (state._recReqSeq || 0) + 1);
  state.recLoading = true;
  const gen = state._langGen;

  const purpose = $("#sel-rec-purpose")?.value || "all";
  const timeMode = $("#sel-rec-time")?.value || "auto";
  const spoolId = Number($("#sel-rec-spool")?.value || 0);
  const recSort = $("#sel-rec-sort")?.value || "smart";
  const only3mf = Boolean($("#chk-rec-only-3mf")?.checked);
  const curLang = typeof window.getCurrentLang === "function" ? window.getCurrentLang() : "en";

  const grid = $("#rec-models-grid");
  const loadMoreBtn = $("#btn-rec-load-more");
  const shuffleBtn = $("#btn-rec-shuffle");

  if (!append) {
    if (grid && !state.recAllItems.length) {
      grid.innerHTML = `<div class="card" style="grid-column:1 / -1"><p class="muted-line">${isPlLang() ? "🧠 Równoległe generowanie 200+ spersonalizowanych propozycji wydruków z 6 baz 3D pod Twój profil gustu i szpule…" : "🧠 Streaming 200+ personalized 3D recommendations from 6 engines tailored to your taste & spools…"}</p></div>`;
    }
    if (shuffleBtn) shuffleBtn.disabled = true;
  } else if (loadMoreBtn) {
    loadMoreBtn.disabled = true;
    loadMoreBtn.textContent = isPlLang()
      ? `⏳ Doładowywanie kolejnych ~180+ propozycji (Strona ${page})…`
      : `⏳ Loading ~180+ more suggestions (Page ${page})…`;
  }

  const qs = new URLSearchParams({
    purpose,
    time_mode: timeMode,
    spool_id: String(spoolId),
    sort: recSort,
    only_3mf: String(only3mf),
    lang: curLang,
    page: String(page),
    seed: String(state.recSeed),
  });

  try {
    const res = await api(`/api/recommendations?${qs.toString()}`);
    if (gen !== state._langGen || reqSeq !== state._recReqSeq) return;
    state.recData = res;
    state.recPage = page;
    state.recHasMore = Boolean(res.has_more);
    state.recDismissedCount = Number(res.dismissed_count || 0);
    state.recSmartBlueprints = res.smart_blueprints || [];

    // Update Auto time label if returned
    const autoOpt = $("#sel-rec-time option[value='auto']");
    const serverAuto = (res.time_options || []).find((x) => x.id === "auto");
    if (autoOpt && serverAuto?.label && (typeof window.getCurrentLang !== "function" || window.getCurrentLang() === "pl")) {
      autoOpt.textContent = serverAuto.label;
    }

    const incomingAll = res.all_items || [];
    const incomingLanes = res.lanes || [];

    if (append) {
      const seenAll = new Set(state.recAllItems.map((x) => x.model_key || getModelBookmarkKey(x)));
      incomingAll.forEach((it) => {
        const k = it.model_key || getModelBookmarkKey(it);
        if (!seenAll.has(k)) {
          seenAll.add(k);
          state.recAllItems.push(it);
        }
      });

      const laneMap = new Map(state.recLanes.map((l) => [l.id, l]));
      incomingLanes.forEach((incLn) => {
        const exLn = laneMap.get(incLn.id);
        if (!exLn) {
          state.recLanes.push({ ...incLn, items: [...(incLn.items || [])] });
        } else {
          const seenLn = new Set((exLn.items || []).map((x) => x.model_key || getModelBookmarkKey(x)));
          (incLn.items || []).forEach((it) => {
            const k = it.model_key || getModelBookmarkKey(it);
            if (!seenLn.has(k)) {
              seenLn.add(k);
              exLn.items.push(it);
            }
          });
        }
      });
    } else {
      state.recAllItems = incomingAll;
      state.recLanes = incomingLanes.map((ln) => ({ ...ln, items: [...(ln.items || [])] }));
    }

    if (gen !== state._langGen || reqSeq !== state._recReqSeq) return;
    if (res.gamification) {
      if (state.dashboard) state.dashboard.gamification = res.gamification;
      renderRpgGamificationCard(res.gamification, state.discoverData?.low_spool_tip || "");
    }
    if (res.taste_profile && state.dashboard) {
      state.dashboard.taste_profile = res.taste_profile;
      renderDashboardHeroRecs(state.dashboard);
    }

    renderRecommendationsView();
  } catch (err) {
    if (gen !== state._langGen || reqSeq !== state._recReqSeq) return;
    if (!append && grid) {
      grid.innerHTML = `<div class="card" style="grid-column:1 / -1"><p class="muted-line">${isPlLang() ? "Błąd silnika rekomendacji" : "Recommendation engine error"}: ${esc(err.message)}</p></div>`;
    } else {
      toast(err.message, "error");
    }
  } finally {
    if (gen === state._langGen && reqSeq === state._recReqSeq) {
      state.recLoading = false;
      if (shuffleBtn) shuffleBtn.disabled = false;
      if (loadMoreBtn) loadMoreBtn.disabled = false;
    }
  }
}

function updateRecommendationCountersAndPills() {
  const shownCnt = state.recAllItems.length;
  const bpsCnt = state.recSmartBlueprints.length || 260;
  const pl = isPlLang();
  if ($("#rec-shown-counter")) {
    $("#rec-shown-counter").innerHTML = `<strong>${esc(_t("rec.shown_live_fmt", { shown: shownCnt, bps: bpsCnt }))}</strong>`;
  }
  const disWrap = $("#rec-dismissed-wrap");
  if (disWrap) {
    disWrap.classList.toggle("hidden", !(state.recDismissedCount > 0));
    if ($("#rec-dismissed-count")) {
      $("#rec-dismissed-count").textContent = String(state.recDismissedCount);
    }
  }

  if (!isGamificationOn() && state.recActiveLane === "xp_quests") {
    state.recActiveLane = "all";
  }

  const lanesBar = $("#rec-lanes-bar");
  if (lanesBar) {
    const pills = [];
    pills.push(`
      <button type="button" class="rec-lane-pill ${state.recActiveLane === "all" ? "active" : ""}" onclick="selectRecLane('all')">
        <span>${esc(_t("rec.lane_all_fmt", { cnt: shownCnt }))}</span>
      </button>
    `);
    (state.recLanes || [])
      .filter((ln) => isGamificationOn() || ln.id !== "xp_quests")
      .forEach((ln) => {
        const lblMap = pl ? REC_LANE_SHORT_LABELS : REC_LANE_SHORT_LABELS_EN;
        const shortLbl = lblMap[ln.id] || `${ln.icon || "🎯"} ${ln.title}`;
        const cnt = (ln.items || []).length;
        pills.push(`
          <button type="button" class="rec-lane-pill ${state.recActiveLane === ln.id ? "active" : ""}" onclick='selectRecLane(${jsArg(ln.id)})'>
            <span>${esc(shortLbl)}</span>
            <span class="rec-lane-cnt">${cnt}</span>
          </button>
        `);
      });
    pills.push(`
      <button type="button" class="rec-lane-pill blueprint-pill ${state.recActiveLane === "blueprints" ? "active" : ""}" onclick="selectRecLane('blueprints')">
        <span>${esc(_t("rec.lane_blueprints_fmt", { cnt: bpsCnt }))}</span>
      </button>
    `);
    lanesBar.innerHTML = pills.join("");
  }
}

function renderRecommendationsView() {
  const pl = isPlLang();
  const taste = state.recData?.taste_profile || state.dashboard?.taste_profile || {};
  const allThemes = taste.all_themes || [];
  const analyzedCnt = taste.analyzed_prints_count ?? state.dashboard?.stats?.total_prints ?? 0;
  const anchors = (taste.recent_anchors || []).slice(0, 4);

  if ($("#rec-taste-summary")) {
    const anchorHtml = anchors.length
      ? `<span style="color:#7dd3fc">${pl ? "Ostatnie bazy gustu" : "Recent taste anchors"}: <strong>${esc(anchors.join(" • "))}</strong></span>`
      : "";
    $("#rec-taste-summary").innerHTML = `
      <span>${esc(_t("rec.taste_summary_fmt", { cnt: analyzedCnt }))}</span>
      ${anchorHtml}
    `;
  }

  if ($("#rec-themes-pills") && allThemes.length) {
    $("#rec-themes-pills").innerHTML = allThemes
      .map((t) => {
        const tLabel = pl ? t.label : (t.label_en || t.short_en || t.id.replace(/_/g, " "));
        const tShort = pl ? (t.short || t.label) : (t.short_en || t.id.replace(/_/g, " "));
        const exTip =
          Array.isArray(t.examples) && t.examples.length
            ? `${tLabel}\n${pl ? "Wykryte w historii" : "Detected in history"}: ${t.examples.join(", ")}`
            : tLabel;
        const cls = t.pinned ? "pinned" : t.affinity_pct > 0 ? "detected" : "";
        return `
          <button type="button" class="theme-pref-pill ${cls}" title="${esc(exTip)}" onclick='togglePinnedTasteTheme(${jsArg(t.id)})'>
            <span>${esc(t.icon)} ${esc(tShort)}</span>
            ${t.affinity_pct > 0 ? `<span class="theme-pct-mini">${t.affinity_pct}%</span>` : ""}
            ${t.pinned ? `<span>📌</span>` : ""}
          </button>`;
      })
      .join("");
  }

  updateRecommendationCountersAndPills();

  const banner = $("#rec-active-lane-banner");
  const grid = $("#rec-models-grid");
  const pagWrap = $("#rec-pagination-wrap");
  const loadMoreBtn = $("#btn-rec-load-more");
  if (!grid) return;

  if (state.recActiveLane === "blueprints") {
    pagWrap?.classList.add("hidden");
    const bps = state.recSmartBlueprints.length
      ? state.recSmartBlueprints
      : state.discoverData?.curated_ideas || [];
    const filteredBps =
      state.recBlueprintThemeFilter === "all"
        ? bps
        : bps.filter((b) => b.theme === state.recBlueprintThemeFilter);

    if (banner) {
      const themeChips = [
        `<button type="button" class="chip-btn ${state.recBlueprintThemeFilter === "all" ? "active" : ""}" onclick="filterRecBlueprintsByTheme('all')">${pl ? "Wszystkie" : "All"} (${bps.length})</button>`,
        ...allThemes.map((t) => {
          const c = bps.filter((b) => b.theme === t.id).length;
          const tShort = pl ? t.short : (t.short_en || t.id.replace(/_/g, " "));
          return c > 0
            ? `<button type="button" class="chip-btn ${state.recBlueprintThemeFilter === t.id ? "active" : ""}" onclick='filterRecBlueprintsByTheme(${jsArg(t.id)})'>${esc(t.icon)} ${esc(tShort)} (${c})</button>`
            : "";
        }),
      ].join("");
      banner.innerHTML = `
        <div><strong>💡 ${pl ? `Baza ${bps.length} Sprawdzonych Blueprintów 3D` : `${bps.length} Curated 3D Blueprints`}</strong>:</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">${themeChips}</div>
      `;
    }

    grid.innerHTML = filteredBps.length
      ? filteredBps.map((bp) => renderBlueprintCardHtml(bp, { allowDismiss: true })).join("")
      : `<div class="card" style="grid-column:1 / -1"><p class="muted-line">${pl ? "Brak Blueprintów w wybranym filtrze." : "No Blueprints matching this filter."}</p></div>`;
    return;
  }

  let itemsToRender = [];
  if (state.recActiveLane === "all") {
    itemsToRender = state.recAllItems;
    if (banner) {
      banner.innerHTML = `
        <div>🌊 <strong>${pl ? `Mega-Strumień Propozycji (${itemsToRender.length} unikalnych modeli na żywo)` : `Mega-Stream Recommendations (${itemsToRender.length} unique live models)`}</strong></div>
        <span class="muted-line">${pl ? "Strona" : "Page"} 1–${state.recPage} • Seed #${state.recSeed}</span>
      `;
    }
  } else {
    const activeLn = (state.recLanes || []).find((l) => l.id === state.recActiveLane);
    itemsToRender = activeLn?.items || [];
    if (banner && activeLn) {
      banner.innerHTML = `
        <div><strong>${esc(activeLn.icon)} ${esc(activeLn.title)} (${itemsToRender.length})</strong> — <span class="muted-line">${esc(activeLn.subtitle || "")}</span></div>
        <button type="button" class="btn btn-ghost btn-sm" onclick="selectRecLane('all')">🌊 ${pl ? "Pokaż wszystkie" : "Show all"} (${state.recAllItems.length})</button>
      `;
    }
  }

  if (!itemsToRender.length) {
    grid.innerHTML = `<div class="card" style="grid-column:1 / -1"><p class="muted-line">${pl ? "Brak propozycji dla bieżących filtrów — poluzuj filtry lub kliknij „🔄 Zaproponuj świeże 200+ modeli!”." : "No suggestions for current filters — relax filters or click “🔄 Suggest Fresh 200+ Models!”."}</p></div>`;
  } else {
    grid.innerHTML = itemsToRender.map((it) => renderSingleModelCardHtml(it, { allowDismiss: true })).join("");
  }

  if (pagWrap && loadMoreBtn) {
    pagWrap.classList.toggle("hidden", !state.recHasMore || !state.recAllItems.length);
    const nextP = (state.recPage || 1) + 1;
    loadMoreBtn.textContent = _t("rec.load_more_fmt", { page: nextP });
  }
}

window.selectRecLane = (laneId) => {
  state.recActiveLane = laneId || "all";
  renderRecommendationsView();
};

window.filterRecBlueprintsByTheme = (themeId) => {
  state.recBlueprintThemeFilter = themeId || "all";
  renderRecommendationsView();
};

window.togglePinnedTasteTheme = async (themeId) => {
  const taste = state.recData?.taste_profile || state.dashboard?.taste_profile || {};
  const curPinned = new Set(taste.pinned_themes || []);
  if (curPinned.has(themeId)) curPinned.delete(themeId);
  else curPinned.add(themeId);
  const nextArr = Array.from(curPinned);

  try {
    await api("/api/recommendations/preferences", {
      method: "POST",
      body: JSON.stringify({ preferred_themes: nextArr }),
    });
    if (taste.all_themes) {
      taste.pinned_themes = nextArr;
      taste.all_themes.forEach((t) => {
        t.pinned = curPinned.has(t.id);
      });
    }
    toast(_t("rec.prefs_saved_toast", "📌 Zaktualizowano przypięte zainteresowania — ładuję świeże modele!"));
    await loadPersonalizedRecommendations(1, false);
  } catch (err) {
    toast(err.message, "error");
  }
};

window.dismissRecommendationModel = async (encodedPayload, btnEl) => {
  try {
    const info = JSON.parse(decodeURIComponent(encodedPayload));
    const mKey = String(info.model_key || `${info.platform}:${info.external_id}`);
    const cardEl = btnEl?.closest("[data-model-key]");
    if (cardEl) {
      cardEl.classList.add("dismissing");
      setTimeout(() => cardEl.remove(), 190);
    }

    const res = await api("/api/recommendations/dismiss", {
      method: "POST",
      body: JSON.stringify({
        model_key: mKey,
        platform: info.platform || "",
        external_id: String(info.external_id || ""),
        title: info.title || "",
        reason: "dismissed",
      }),
    });

    const notDismissed = (x) => (x.model_key || getModelBookmarkKey(x)) !== mKey && `blueprint:${x.id}` !== mKey;
    state.recAllItems = state.recAllItems.filter(notDismissed);
    (state.recLanes || []).forEach((ln) => {
      ln.items = (ln.items || []).filter(notDismissed);
    });
    state.recSmartBlueprints = state.recSmartBlueprints.filter((b) => `blueprint:${b.id}` !== mKey);
    state.dashHeroPicks = state.dashHeroPicks.filter(notDismissed);
    state.recDismissedCount = Number(res.dismissed_count ?? state.recDismissedCount + 1);

    updateRecommendationCountersAndPills();
    const tEl = toast(
      _t(
        "rec.dismissed_toast",
        { title: (info.title || "Model").slice(0, 44) },
        isPlLang() ? `🙈 Ukryto propozycję: ${(info.title || "Model").slice(0, 44)}` : `🙈 Hidden suggestion: ${(info.title || "Model").slice(0, 44)}`
      )
    );
    if (tEl) {
      const undoBtn = document.createElement("button");
      undoBtn.type = "button";
      undoBtn.className = "link-btn";
      undoBtn.style.marginLeft = "6px";
      undoBtn.textContent = isPlLang() ? "Cofnij" : "Undo";
      undoBtn.addEventListener("click", () => window.undoDismissSingleModel(mKey));
      tEl.appendChild(undoBtn);
    }
  } catch (err) {
    toast(err.message, "error");
  }
};

window.undoDismissSingleModel = async (modelKey) => {
  try {
    const res = await api(`/api/recommendations/dismiss?model_key=${encodeURIComponent(modelKey)}`, {
      method: "DELETE",
    });
    state.recDismissedCount = Number(res.dismissed_count || 0);
    toast(isPlLang() ? "Przywrócono ukryty model." : "Hidden model restored.");
    await loadPersonalizedRecommendations(1, false);
    if (state.dashHeroLoadedOnce) fetchDashboardLiveHeroPicks(false);
  } catch (err) {
    toast(err.message, "error");
  }
};

window.restoreAllDismissedRecommendations = async () => {
  try {
    await api("/api/recommendations/dismiss", { method: "DELETE" });
    state.recDismissedCount = 0;
    toast(_t("rec.restored_toast", isPlLang() ? "♻️ Przywrócono ukryte propozycje!" : "♻️ Restored hidden suggestions!"));
    await loadPersonalizedRecommendations(1, false);
    fetchDashboardLiveHeroPicks(false);
  } catch (err) {
    toast(err.message, "error");
  }
};

function renderLiveContestsStrip(contests) {
  window._lastDiscoverContests = contests;
  const strip = $("#disc-contests-strip");
  if (!strip) return;
  const list = Array.isArray(contests) ? contests : [];
  if (!list.length) {
    strip.classList.add("hidden");
    return;
  }
  const pl = isPlLang();
  strip.classList.remove("hidden");
  strip.innerHTML = `
    <div style="font-size:0.79rem;font-weight:800;color:#fde68a">
      ${pl ? "🏆 Żywe Konkursy Projektowe 3D (MakerWorld &amp; Printables)" : "🏆 Live 3D Design Contests (MakerWorld &amp; Printables)"}
    </div>
    <div class="contests-cards-row">
      ${list
        .map((c) => {
          const safeQ = jsArg(c.search_query || c.query || c.title || "contest");
          const platIcon = String(c.platform || "").toLowerCase().includes("makerworld") ? "🟢" : "🟠";
          const metaTxt = c.entries_count ? ` (${c.entries_count} ${pl ? "prac" : "entries"})` : c.deadline || c.ends_at ? ` • ${c.deadline || c.ends_at}` : "";
          const cUrl = safeUrl(c.url || c.web_url);
          return `
            <div class="contest-card-pill">
              <span>${platIcon} <strong>${esc(c.title)}</strong><span class="muted-line">${esc(metaTxt)}</span></span>
              <button type="button" class="btn btn-primary btn-sm" style="padding:3px 8px;font-size:0.71rem" onclick='quickSearchIdea(${safeQ})'>${pl ? "🔍 Podgląd" : "🔍 Preview"}</button>
              ${cUrl ? `<a href="${cUrl}" target="_blank" rel="noopener noreferrer" class="mw-link">↗</a>` : ""}
            </div>`;
        })
        .join("")}
    </div>
  `;
}

function renderDiscoverCuratedIdeas() {
  const grid = $("#disc-ideas-grid");
  if (!grid) return;
  const pl = isPlLang();
  grid.classList.toggle("hidden", !state.curatedIdeasExpanded);

  const d = state.discoverData || {};
  const rawIdeas =
    state.showAll85IdeasOverride && state.recSmartBlueprints.length
      ? state.recSmartBlueprints
      : d.curated_ideas || state.recSmartBlueprints || [];

  if ($("#disc-ideas-count-badge")) {
    const totFull = state.recSmartBlueprints.length || 260;
    const canExpandAll = d.active_category && d.active_category.id !== "hot" && !state.showAll85IdeasOverride && rawIdeas.length < totFull;
    $("#disc-ideas-count-badge").innerHTML = canExpandAll
      ? `💡 ${rawIdeas.length} • <button type="button" class="link-btn" onclick="showAll85CuratedIdeasNow()">${pl ? `Pokaż wszystkie ${totFull}` : `Show all ${totFull}`}</button>`
      : `💡 ${rawIdeas.length} ${pl ? "Blueprintów" : "Blueprints"}`;
  }

  grid.innerHTML = rawIdeas.map((idCard) => renderBlueprintCardHtml(idCard, { allowDismiss: false })).join("");
}

window.showAll85CuratedIdeasNow = async () => {
  const gen = state._langGen;
  state.showAll85IdeasOverride = true;
  if (!state.recSmartBlueprints.length) {
    try {
      const curLang = typeof window.getCurrentLang === "function" ? window.getCurrentLang() : "en";
      const hot = await api(`/api/discover?category=hot&lang=${encodeURIComponent(curLang)}`);
      if (gen !== state._langGen) return;
      if (hot.curated_ideas?.length) state.recSmartBlueprints = hot.curated_ideas;
    } catch (err) {
      console.warn("Failed to load curated ideas:", err);
    }
  }
  if (gen !== state._langGen) return;
  state.curatedIdeasExpanded = true;
  renderDiscoverCuratedIdeas();
};

function renderDiscoverDepartmentsAndCategories() {
  const d = state.discoverData || {};
  const depts = d.departments || [];
  const cats = d.categories || [];
  const pl = isPlLang();

  const deptsBar = $("#disc-depts-bar");
  if (deptsBar && depts.length) {
    deptsBar.innerHTML = [
      `<button type="button" class="dept-pill ${state.activeDiscoverDept === "all" ? "active" : ""}" onclick="state.activeDiscoverDept='all';renderDiscoverDepartmentsAndCategories()">${esc(_t("disc.dept_all"))}</button>`,
      ...depts.map((dp) => {
        const lbl = pl ? (dp.label_pl || dp.label) : (dp.label_en || dp.label);
        return `<button type="button" class="dept-pill ${state.activeDiscoverDept === dp.id ? "active" : ""}" onclick='state.activeDiscoverDept=${jsArg(dp.id)};renderDiscoverDepartmentsAndCategories()'>${esc(dp.icon)} ${esc(lbl)}</button>`;
      }),
    ].join("");
  }

  const catsBar = $("#disc-categories-bar");
  if (catsBar) {
    const qFilter = String(state.discoverCatSearch || "").trim().toLowerCase();
    const visibleCats = cats.filter((c) => {
      if (c.id === "hot" && state.activeDiscoverDept === "all" && !qFilter) return true;
      if (state.activeDiscoverDept !== "all" && c.dept_id && c.dept_id !== state.activeDiscoverDept) return false;
      if (qFilter) {
        const hay = `${c.label || ""} ${c.label_pl || ""} ${c.label_en || ""} ${c.desc || ""}`.toLowerCase();
        if (!hay.includes(qFilter)) return false;
      }
      return true;
    });
    catsBar.innerHTML = visibleCats
      .map((c) => {
        const lbl = pl ? (c.label_pl || c.label) : (c.label_en || c.label);
        return `<button type="button" class="cat-pill ${c.id === d.active_category?.id ? "active" : ""}" onclick='loadDiscoverHub(${jsArg(c.id)}, true)'>${esc(lbl)}</button>`;
      })
      .join("");
  }

  if ($("#disc-cat-desc") && d.active_category) {
    const act = d.active_category;
    const actLbl = pl ? (act.label_pl || act.label) : (act.label_en || act.label);
    const actDesc = pl ? (act.desc_pl || act.desc) : (act.desc_en || act.desc);
    $("#disc-cat-desc").textContent = `${actLbl} — ${actDesc}`;
  }
}

async function loadDiscoverHub(categoryId = "hot", showTrendingInGrid = true) {
  const gen = state._langGen;
  state.activeDiscoverCat = categoryId;
  state.showAll85IdeasOverride = false;
  const pl = isPlLang();
  const curLang = typeof window.getCurrentLang === "function" ? window.getCurrentLang() : "en";
  if (showTrendingInGrid) state.hasRunCustomSearch = false;
  if (showTrendingInGrid && $("#models-results-grid")) {
    $("#models-results-grid").innerHTML = `<div class="card" style="grid-column:1 / -1"><p class="muted-line">${pl ? "🔥 Pobieranie ~100 gorących trendów 3D z 6 baz oraz 260 sprawdzonych Blueprintów…" : "🔥 Fetching ~100 live 3D hits across 6 engines & 260 proven Blueprints…"}</p></div>`;
  }
  try {
    const d = await api(`/api/discover?category=${encodeURIComponent(categoryId)}&lang=${encodeURIComponent(curLang)}`);
    if (gen !== state._langGen) return;
    state.discoverData = d;
    if (d.gamification && isGamificationOn()) {
      renderRpgGamificationCard(d.gamification, d.low_spool_tip || "");
    }

    renderLiveContestsStrip(d.live_contests || d.contests || []);
    renderDiscoverDepartmentsAndCategories();
    renderDiscoverCuratedIdeas();

    if (showTrendingInGrid) {
      $("#models-search-telemetry")?.classList.add("hidden");
      $("#models-pagination-wrap")?.classList.add("hidden");
      state.modelSearchItems = d.trending_models || [];
      if ($("#models-results-heading")) {
        const actLbl = pl
          ? (d.active_category?.label_pl || d.active_category?.label || "🔥 Gorące Trendy")
          : (d.active_category?.label_en || d.active_category?.label || "🔥 Trending Hits");
        $("#models-results-heading").textContent = `${actLbl} (${state.modelSearchItems.length})`;
      }
      renderModelSearchCards(
        state.modelSearchItems,
        pl ? "Brak modeli w tej kategorii — wpisz własne hasło powyżej!" : "No models in this category — type a custom query above!"
      );
    }
  } catch (err) {
    if (gen !== state._langGen) return;
    if (showTrendingInGrid) run3DModelSearch(1, false);
  }
}

window.quickSearchIdea = (queryStr) => {
  if (state.activeTab !== "models") window.switchTab("models");
  if (typeof window.setPcModelsSub === "function") window.setPcModelsSub("search");
  if ($("#inp-model-query")) $("#inp-model-query").value = queryStr;
  syncSourcePillsUI("all");
  run3DModelSearch(1, false);
  setTimeout(() => $("#models-results-heading")?.scrollIntoView({ behavior: "smooth", block: "start" }), 40);
};

window.spinIdeaRoulette = () => {
  const pool = state.recSmartBlueprints?.length
    ? state.recSmartBlueprints
    : state.discoverData?.curated_ideas?.length
    ? state.discoverData.curated_ideas
    : (isPlLang()
        ? [
            { title: "Koszyk Poop Chute do Bambu Lab", grams: 55, mins: 95, mat: "PLA", xp: 150, query: "bambu poop deflector bin", why: "Koniec z kulkami filamentu za biurkiem!" },
            { title: "Przegubowy Smok Print-in-Place", grams: 65, mins: 150, mat: "PLA", xp: 180, query: "articulated crystal dragon flexi", why: "Wychodzi ze stołu w pełni ruchomy bez podpór!" },
            { title: "Manekin DUMMY 13", grams: 42, mins: 110, mat: "PETG", xp: 200, query: "dummy 13 printable jointed figure", why: "Kultowa figurka z pełną artykulacją stawów!" },
          ]
        : [
            { title: "Poop Chute Bin for Bambu Lab", grams: 55, mins: 95, mat: "PLA", xp: 150, query: "bambu poop deflector bin", why: "Catch purge filament cleanly behind your printer." },
            { title: "Articulated Dragon Print-in-Place", grams: 65, mins: 150, mat: "PLA", xp: 180, query: "articulated crystal dragon flexi", why: "Prints fully articulated with zero supports." },
            { title: "DUMMY 13 Jointed Figure", grams: 42, mins: 110, mat: "PETG", xp: 200, query: "dummy 13 printable jointed figure", why: "Iconic fully articulated printable action figure." },
          ]);
  const pick = pool[Math.floor(Math.random() * pool.length)];
  const box = $("#disc-roulette-box");
  if (!box) return;
  box.classList.remove("hidden");
  const safeQ = jsArg(pick.query || pick.title);
  const safeTitle = jsArg(pick.title);
  box.innerHTML = `
    <div style="flex:1;min-width:240px">
      <div style="font-size:0.75rem;color:#38bdf8;font-weight:800;text-transform:uppercase">${esc(_t("disc.roulette_badge", "Random Pick"))} ${pick.xp ? `<span class="rec-xp-gold" style="margin-left:6px">+${pick.xp} XP</span>` : ""}</div>
      <h3 style="margin:3px 0">${esc(pick.title)} <span class="slot-tag">${esc(pick.mat)} • ~${pick.grams} g • ~${pick.mins} min</span></h3>
      <div class="muted-line">${esc(pick.why)} ${pick.ready_spool ? `• <strong style="color:#4ade80">${isPlLang() ? "Gotowa szpula" : "Ready spool"}: ${esc(pick.ready_spool)}</strong>` : ""}</div>
    </div>
    <div class="btn-row wrap">
      <button type="button" class="btn btn-primary btn-sm" onclick='quickSearchIdea(${safeQ})'>${esc(_t("disc.show_models", "🔍 Pokaż modele 3D do pobrania"))}</button>
      <button type="button" class="btn btn-secondary btn-sm" onclick='openQuoteModal(${safeTitle}, ${Number(pick.grams || 30)}, ${Number(pick.mins || 45) * 60})'>${isPlLang() ? "💰 Wyceń" : "💰 Quote"}</button>
      <button type="button" class="btn btn-ghost btn-sm" onclick="spinIdeaRoulette()">${esc(_t("disc.spin_again", "🔄 Losuj inny"))}</button>
    </div>`;
};

window.toggleSkillTreesPanel = () => {
  state.skillTreesExpanded = !state.skillTreesExpanded;
  $("#rpg-skill-trees-grid")?.classList.toggle("hidden", !state.skillTreesExpanded);
  $("#btn-toggle-skill-trees")?.classList.toggle("active", state.skillTreesExpanded);
};

window.toggleChallengesPanel = () => {
  state.challengesExpanded = !state.challengesExpanded;
  $("#disc-challenges-grid")?.classList.toggle("hidden", !state.challengesExpanded);
  $("#btn-toggle-challenges")?.classList.toggle("active", state.challengesExpanded);
};

window.toggleRanksLadderPanel = () => {
  state.ranksLadderExpanded = !state.ranksLadderExpanded;
  $("#rpg-ranks-ladder-grid")?.classList.toggle("hidden", !state.ranksLadderExpanded);
  $("#btn-toggle-ranks-ladder")?.classList.toggle("active", state.ranksLadderExpanded);
};

function renderSearchTelemetryBar(res, allItems) {
  const bar = $("#models-search-telemetry");
  if (!bar) return;
  const rawCounts = res.source_counts || res.platform_counts || res.engine_counts || null;
  const counts = {
    makerworld: 0,
    printables: 0,
    thangs: 0,
    myminifactory: 0,
    github: 0,
    smithsonian: 0,
  };
  if (rawCounts && typeof rawCounts === "object") {
    Object.keys(counts).forEach((k) => {
      counts[k] = Number(rawCounts[k] || 0);
    });
  } else {
    (allItems || []).forEach((it) => {
      const p = String(it.platform || "").toLowerCase();
      if (p === "mmf") counts.myminifactory++;
      else if (p === "nasa") counts.github++;
      else if (counts[p] !== undefined) counts[p]++;
    });
  }

  const expandedEn =
    res.translated_query ||
    res.query_en ||
    res.expanded_query ||
    (Array.isArray(res.queries_used) && res.queries_used.length > 1 ? res.queries_used.slice(1).join(", ") : "");

  const pl = isPlLang();
  const bilingualHtml = res.is_all_time_top
    ? `<div>🏆 <strong>${pl ? "Globalny Ranking TOP Wszech Czasów (puste zapytanie)" : "Global All-Time TOP Ranking (empty query)"}</strong> • ${pl ? "Strona" : "Page"} ${state.modelSearchPage}</div>`
    : expandedEn
    ? `<div>🌐 ${pl ? "Automatycznie rozszerzono zapytanie PL → EN" : "Expanded bilingual query"}: <strong style="color:#7dd3fc">„${esc(expandedEn)}”</strong></div>`
    : `<div>🧠 <strong>${pl ? "6-Silnikowa Metawyszukiwarka 3D:" : "6-Engine 3D Meta-Search:"}</strong> ${pl ? "strona" : "page"} ${state.modelSearchPage}</div>`;

  const engineBadges = [
    ["🟢 MakerWorld", counts.makerworld],
    ["🟠 Printables", counts.printables],
    ["🔵 Thangs", counts.thangs],
    ["🟣 MyMiniFactory", counts.myminifactory],
    ["🐙 GitHub/NASA", counts.github],
    ["🏛️ Smithsonian", counts.smithsonian],
  ]
    .map(([lbl, cnt]) => `<span class="engine-count-chip">${esc(lbl)}: <strong>${cnt}</strong></span>`)
    .join("");

  bar.classList.remove("hidden");
  bar.innerHTML = `
    ${bilingualHtml}
    <div style="display:flex;gap:6px;flex-wrap:wrap">${engineBadges}</div>
  `;
}

async function run3DModelSearch(page = 1, append = false) {
  const gen = state._langGen;
  const searchSeq = (state._modelSearchSeq = (state._modelSearchSeq || 0) + 1);
  state.hasRunCustomSearch = true;
  const platform = getEffectivePlatformParam();
  const pl = isPlLang();

  if (platform === "bookmarks") {
    await loadModelBookmarks(true);
    return;
  }

  // Empty query q="" = Global All-Time TOP Ranking across all 6 platforms!
  const q = ($("#inp-model-query")?.value || "").trim();
  const sort = $("#sel-model-sort")?.value || (q === "" ? "downloads" : "smart");
  const flt = updateProFiltersBadge();

  state.modelSearchPage = page;
  const grid = $("#models-results-grid");
  const loadMoreBtn = $("#btn-load-more-models");

  if (!append) {
    if ($("#models-results-heading")) {
      $("#models-results-heading").textContent =
        q === ""
          ? pl
            ? "🏆 Globalny TOP Wszech Czasów z 6 Baz 3D"
            : "🏆 Global All-Time TOP Models Across 6 Engines"
          : _t("disc.results_for", { q });
    }
    if (grid) {
      grid.innerHTML = `<div class="card" style="grid-column:1 / -1"><p class="muted-line">${
        q === ""
          ? pl
            ? "🏆 Pobieranie Globalnego TOP Wszech Czasów z MakerWorld, Printables, Thangs, MyMiniFactory, GitHub i Smithsonian…"
            : "🏆 Fetching Global All-Time TOP hits from MakerWorld, Printables, Thangs, MyMiniFactory, GitHub & Smithsonian…"
          : pl
          ? `🔍 Równoległe przeszukiwanie 6 baz 3D dla „${esc(q)}”…`
          : `🔍 Searching 6 3D engines in parallel for “${esc(q)}”…`
      }</p></div>`;
    }
  } else if (loadMoreBtn) {
    loadMoreBtn.disabled = true;
    loadMoreBtn.textContent = pl ? `⏳ Ładowanie strony ${page}…` : `⏳ Loading page ${page}…`;
  }

  const qs = new URLSearchParams({
    q,
    platform,
    sort,
    page: String(page),
    only_3mf: String(flt.only_3mf),
    only_my_spools: String(flt.only_my_spools),
    match_ams_palette: String(flt.match_ams_palette),
    spool_killer_mode: String(flt.spool_killer_mode),
    bilingual: String(flt.bilingual),
    no_supports: String(flt.no_supports),
    no_hardware: String(flt.no_hardware),
    multicolor_only: String(flt.multicolor_only),
    single_color_only: String(flt.single_color_only),
    vase_mode_only: String(flt.vase_mode_only),
    fits_active_bed: String(flt.fits_active_bed),
    hide_printed: String(flt.hide_printed),
    only_bookmarked: String(flt.only_bookmarked),
    can_inspect_only: String(flt.can_inspect_only),
    open_license_only: String(flt.open_license_only),
  });
  if (flt.finish_by_hhmm) qs.set("finish_by_hhmm", flt.finish_by_hhmm);
  if (flt.min_grams > 0) qs.set("min_grams", String(flt.min_grams));
  if (flt.max_grams > 0) qs.set("max_grams", String(flt.max_grams));
  if (flt.min_minutes > 0) qs.set("min_minutes", String(flt.min_minutes));
  if (flt.max_minutes > 0) qs.set("max_minutes", String(flt.max_minutes));
  if (flt.max_cost_pln > 0) qs.set("max_cost_pln", String(flt.max_cost_pln));
  if (flt.material) qs.set("material", flt.material);
  if (flt.spool_id > 0) qs.set("spool_id", String(flt.spool_id));
  if (flt.min_rating > 0) qs.set("min_rating", String(flt.min_rating));
  if (flt.min_downloads > 0) qs.set("min_downloads", String(flt.min_downloads));
  if (flt.min_likes > 0) qs.set("min_likes", String(flt.min_likes));

  try {
    const res = await api(`/api/models/search?${qs.toString()}`);
    if (gen !== state._langGen || searchSeq !== state._modelSearchSeq) return;
    if ($("#external-portals-strip") && res.external_portals) {
      $("#external-portals-strip").innerHTML =
        `<span class="muted-line">${pl ? "Dodatkowe portale (Auto-Strażnik Pobranych):" : "More portals (Auto-Downloads Catcher):"}</span>` +
        (res.external_portals || [])
          .filter((p) => safeUrl(p.url))
          .map((p) => `<a href="${safeUrl(p.url)}" target="_blank" rel="noopener noreferrer" title="${esc(p.hint || "")}" class="chip-btn" style="text-decoration:none">${esc(p.badge)} ↗</a>`)
          .join("");
    }

    if (!append && page === 1 && q) {
      if (res.direct_makerworld_id) inspectModelCard("makerworld", res.direct_makerworld_id);
      else if (res.direct_printables_id) inspectModelCard("printables", res.direct_printables_id);
      else if (res.direct_github_repo) inspectModelCard("github", res.direct_github_repo);
      else if (res.direct_thangs_id) inspectModelCard("thangs", res.direct_thangs_id);
    }

    const incoming = res.items || [];
    if (append) {
      const seen = new Set(state.modelSearchItems.map(getModelBookmarkKey));
      incoming.forEach((it) => {
        const k = getModelBookmarkKey(it);
        if (!seen.has(k)) {
          seen.add(k);
          state.modelSearchItems.push(it);
        }
      });
    } else {
      state.modelSearchItems = incoming;
    }

    renderSearchTelemetryBar(res, state.modelSearchItems);
    renderModelSearchCards(
      state.modelSearchItems,
      pl
        ? "Brak bezpośrednich wyników dla wybranych filtrów — poluzuj filtry PRO lub kliknij 🧹 Wyczyść filtry!"
        : "No models match your active PRO filters — relax filters or click 🧹 Clear All Filters!"
    );

    const hasMore = res.has_more !== undefined ? Boolean(res.has_more) : incoming.length >= 6;
    state.modelSearchHasMore = hasMore;
    const pagWrap = $("#models-pagination-wrap");
    if (pagWrap && loadMoreBtn) {
      pagWrap.classList.toggle("hidden", !hasMore || !state.modelSearchItems.length);
      loadMoreBtn.disabled = false;
      loadMoreBtn.textContent = _t("disc.load_more", { page: page + 1 });
    }
  } catch (err) {
    if (gen !== state._langGen || searchSeq !== state._modelSearchSeq) return;
    if (loadMoreBtn) loadMoreBtn.disabled = false;
    if (!append && grid) {
      grid.innerHTML = `<div class="card" style="grid-column:1 / -1"><p class="muted-line">${esc(err.message)}</p></div>`;
    } else {
      toast(err.message, "error");
    }
  }
}

window.inspectModelCard = async (platform, modelId, encodedFallback = "") => {
  const pl = isPlLang();
  openModal("modal-model-inspect");
  const body = $("#inspect-modal-body");
  const spec = resolvePrinterSpec();
  $("#inspect-modal-title").textContent = pl ? "Pobieranie plików 3D i sprawdzanie Twoich szpul…" : "Fetching 3D files & checking your spools…";
  body.innerHTML = `<p class="muted-line">${pl ? "Łączenie z API" : "Connecting to API"} (${esc(platform)})…</p>`;

  let fallbackIt = null;
  if (encodedFallback) {
    try { fallbackIt = JSON.parse(decodeURIComponent(encodedFallback)); } catch (err) { console.debug("Invalid encodedFallback:", err); }
  }

  try {
    if (platform === "makerworld") {
      const d = await api(`/api/models/makerworld/${encodeURIComponent(modelId)}`);
      $("#inspect-modal-title").textContent = d.title;
      body.innerHTML = `
        <div style="display:flex;gap:14px;align-items:center">
          ${d.cover_url ? `<img src="${esc(d.cover_url)}" class="print-thumb" style="width:90px;height:90px" />` : ""}
          <div>
            <div class="muted-line">${pl ? "Autor" : "Author"}: <strong>${esc(d.author)}</strong> • ❤️ ${d.likes} • ⬇️ ${d.downloads}</div>
            ${safeUrl(d.web_url) ? `<a href="${safeUrl(d.web_url)}" target="_blank" rel="noopener noreferrer" class="mw-link">${pl ? "Otwórz kartę modelu na MakerWorld ↗" : "Open model on MakerWorld ↗"}</a>` : ""}
          </div>
        </div>
        <h4 style="font-size:0.9rem;margin-top:6px">${pl ? `Wybierz profil (.3mf) — sprawdzono szpule w AMS (${esc(spec.model)}), rezerwacje i wilgotność:` : `Select print profile (.3mf) — verified against AMS (${esc(spec.model)}), reservations & humidity:`}</h4>
        <div class="logs-list">
          ${
            d.profiles.length
              ? d.profiles
                  .map((pr) => {
                    const filChips = (pr.filaments || [])
                      .map(
                        (f) =>
                          `<span class="bd-chip"><span class="bd-dot${isDarkHexColor(f.color) ? " dark-spool-ring" : ""}" style="background:${esc(f.color)}"></span>${esc(f.type)}: ${f.grams}g → ${esc(f.matched_spool)} ${f.enough ? "✓" : "⚠️"} ${f.drying_due ? (pl ? "Wysusz!" : "Dry!") : ""}</span>`
                      )
                      .join("");
                    return `
                      <div class="spool-stats-box">
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                          <div>
                            <strong>${esc(pr.title)}</strong>
                            <div class="muted-line">${pr.weight_grams} g • ${fmtDuration(pr.prediction_sec)} • ${pl ? "Koszt własny" : "Material cost"}: <strong style="color:#4ade80">${fmtPln(pr.total_cost_pln)}</strong></div>
                          </div>
                          <div class="btn-row wrap">
                            <button class="btn btn-secondary btn-sm" onclick='openQuoteModal(${jsArg(d.title + " — " + pr.title)}, ${Number(pr.weight_grams || 0)}, ${Number(pr.prediction_sec || 0)})'>${pl ? "Wyceń" : "Quote"}</button>
                            <button class="btn btn-secondary btn-sm" onclick='downloadAndLaunchMakerWorld(${Number(pr.instance_id || 0)}, false, ${jsArg(d.title)})'>${pl ? "Do Biblioteki" : "To Library"}</button>
                            <button class="btn btn-primary btn-sm" onclick='downloadAndLaunchMakerWorld(${Number(pr.instance_id || 0)}, true, ${jsArg(d.title)})'>${pl ? "Otwórz w Studio" : "Open in Studio"}</button>
                          </div>
                        </div>
                        ${filChips ? `<div class="breakdown-chips" style="margin-top:8px">${filChips}</div>` : ""}
                      </div>`;
                  })
                  .join("")
              : `<p class="muted-line">${pl ? "Ten model nie posiada gotowych profili .3mf — pobierz surowe STL ze strony MakerWorld (Strażnik Pobranych sam je rozpakuje!)." : "This model has no pre-sliced .3mf profiles — download raw STL from MakerWorld (Downloads Watcher will auto-import it)."}</p>`
          }
        </div>
      `;
    } else if (platform === "thangs") {
      const d = await api(`/api/models/thangs/${encodeURIComponent(modelId)}`);
      const title = d.title || fallbackIt?.title || `Thangs #${modelId}`;
      const webUrl = d.web_url || d.url || fallbackIt?.web_url || `https://thangs.com/model/${encodeURIComponent(modelId)}`;
      const cover = d.cover_url || d.thumbnail_url || fallbackIt?.thumbnail_url || "";
      const parts = d.parts || d.files || d.attachments || [];
      $("#inspect-modal-title").textContent = title;
      body.innerHTML = `
        <div style="display:flex;gap:14px;align-items:center">
          ${cover ? `<img src="${esc(cover)}" class="print-thumb" style="width:90px;height:90px" />` : ""}
          <div>
            <div class="muted-line">${pl ? "Autor" : "Author"}: <strong>${esc(d.author || fallbackIt?.author || "Thangs 3D")}</strong> ${d.likes !== undefined ? `• ❤️ ${d.likes}` : ""} ${d.downloads !== undefined ? `• ⬇️ ${d.downloads}` : ""}</div>
            ${d.description ? `<div class="muted-line" style="margin-top:4px;max-height:64px;overflow:auto">${esc(String(d.description).slice(0, 280))}</div>` : ""}
          </div>
        </div>
        <div class="calc-preview">
          ${pl
            ? `<strong>Strażnik Pobranych czuwa w tle:</strong> kliknij <em>Download</em> na stronie modelu Thangs, a pobrana paczka <code>.zip / .stl / .step</code> automatycznie trafi do Biblioteki 3D i sprawdzi wymiary stołu ${esc(spec.model)}!`
            : `<strong>Downloads Watcher is active:</strong> click <em>Download</em> on Thangs and the <code>.zip / .stl / .step</code> package will auto-import into your 3D Library and verify ${esc(spec.model)} bed fit.`}
        </div>
        ${
          parts.length
            ? `<h4 style="font-size:0.9rem;margin-top:4px">${pl ? "Części składowe CAD / 3D wykryte w modelu" : "CAD / 3D parts detected in model"} (${parts.length}):</h4>
               <div class="logs-list">
                 ${parts
                   .map((pt) => {
                     const pname = pt.name || pt.filename || pt.title || "part.stl";
                     const dlUrl = pt.download_url || pt.url || "";
                     const safeDl = jsArg(dlUrl);
                     const safeFn = jsArg(pname);
                     return `
                       <div class="log-item">
                         <div><strong>${esc(pname)}</strong> ${pt.size_mb ? `<span class="muted-line">(${pt.size_mb} MB)</span>` : ""}</div>
                         ${
                           dlUrl
                             ? `<div class="btn-row">
                                  <button type="button" class="btn btn-secondary btn-sm" onclick='downloadDirectToStudio(${safeDl}, ${safeFn}, "thangs", false)'>${pl ? "Biblioteka" : "Library"}</button>
                                  <button type="button" class="btn btn-primary btn-sm" onclick='downloadDirectToStudio(${safeDl}, ${safeFn}, "thangs", true)'>${pl ? "Do Studio" : "Open Studio"}</button>
                                </div>`
                             : `<span class="slot-tag">${pl ? "Część CAD" : "CAD Part"}</span>`
                         }
                       </div>`;
                   })
                   .join("")}
               </div>`
            : ""
        }
        <div class="btn-row wrap" style="margin-top:6px">
          ${
            d.download_url
              ? `<button type="button" class="btn btn-primary" onclick='downloadDirectToStudio(${jsArg(d.download_url)}, ${jsArg((title || "thangs_model") + ".stl")}, "thangs", true)'>${pl ? "Pobierz do Bambu Studio" : "Download to Bambu Studio"}</button>`
              : ""
          }
          ${safeUrl(webUrl) ? `<a href="${safeUrl(webUrl)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary" style="text-decoration:none">${pl ? "Otwórz stronę modelu na Thangs 3D ↗" : "Open model on Thangs 3D ↗"}</a>` : ""}
        </div>
      `;
    } else if (platform === "smithsonian") {
      const dl = fallbackIt?.download_url || "";
      const title = fallbackIt?.title || `Smithsonian #${modelId}`;
      const ext = dl && String(dl).toLowerCase().endsWith(".stl") ? ".stl" : ".zip";
      const scanFname = `${String(title).replace(/[^a-zA-Z0-9_-]+/g, "_").slice(0, 48) || "smithsonian_scan"}${ext}`;
      const safeDl = jsArg(dl);
      const safeFn = jsArg(scanFname);
      $("#inspect-modal-title").textContent = title;
      body.innerHTML = `
        <div class="calc-preview">${pl ? "Oficjalny skan 3D <strong>Smithsonian Open Access (Domena Publiczna CC0)</strong>." : "Official 3D scan from <strong>Smithsonian Open Access (Public Domain CC0)</strong>."}</div>
        <div class="btn-row wrap">
          ${
            dl
              ? `<button type="button" class="btn btn-secondary" onclick='downloadDirectToStudio(${safeDl}, ${safeFn}, "smithsonian", false)'>${pl ? "Zapisz w Bibliotece 3D" : "Save to 3D Library"}</button>
                 <button type="button" class="btn btn-primary" onclick='downloadDirectToStudio(${safeDl}, ${safeFn}, "smithsonian", true)'>${pl ? `Pobierz i otwórz na stole ${esc(spec.model)}` : `Download & open on ${esc(spec.model)}`}</button>`
              : ""
          }
          ${safeUrl(fallbackIt?.web_url) ? `<a href="${safeUrl(fallbackIt.web_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-secondary" style="text-decoration:none">${pl ? "Otwórz kartę muzeum Smithsonian ↗" : "Open Smithsonian page ↗"}</a>` : ""}
        </div>
      `;
    } else if (platform === "github" || platform === "nasa") {
      const d = await api(`/api/models/github/${modelId}`);
      $("#inspect-modal-title").textContent = d.title;
      body.innerHTML = `
        <div>
          <div class="muted-line">${esc(d.description || "")} • ⭐ ${d.likes}</div>
          ${safeUrl(d.web_url) ? `<a href="${safeUrl(d.web_url)}" target="_blank" rel="noopener noreferrer" class="mw-link">${pl ? "Otwórz repozytorium GitHub ↗" : "Open GitHub repository ↗"}</a>` : ""}
        </div>
        <h4 style="font-size:0.9rem;margin-top:6px">${pl ? "Pliki 3D znalezione w repozytorium (.stl / .3mf / .step / .zip):" : "3D files found in repository (.stl / .3mf / .step / .zip):"}</h4>
        <div class="logs-list">
          ${
            d.files.length
              ? d.files
                  .map(
                    (f) => `
                  <div class="log-item">
                    <div style="min-width:0;flex:1"><strong style="word-break:break-all">${esc(f.name)}</strong> <span class="muted-line">(${f.size_mb} MB)</span></div>
                    <div class="btn-row">
                      <button class="btn btn-secondary btn-sm" onclick='downloadDirectToStudio(${jsArg(f.download_url)}, ${jsArg(f.filename)}, "github", false)'>${pl ? "Biblioteka" : "Library"}</button>
                      <button class="btn btn-primary btn-sm" onclick='downloadDirectToStudio(${jsArg(f.download_url)}, ${jsArg(f.filename)}, "github", true)'>${pl ? "Do Studio" : "Open Studio"}</button>
                    </div>
                  </div>`
                  )
                  .join("")
              : `<p class="muted-line">${pl ? "Brak bezpośrednich plików .stl/.3mf w głównej gałęzi repozytorium." : "No direct .stl/.3mf files found in the default branch."}</p>`
          }
        </div>
      `;
    } else {
      const d = await api(`/api/models/printables/${encodeURIComponent(modelId)}`);
      $("#inspect-modal-title").textContent = d.title;
      body.innerHTML = `
        <div style="display:flex;gap:14px;align-items:center">
          ${safeUrl(d.cover_url) ? `<img src="${safeUrl(d.cover_url)}" class="print-thumb" style="width:90px;height:90px" />` : ""}
          <div>
            <div class="muted-line">${pl ? "Autor" : "Author"}: <strong>${esc(d.author)}</strong> • ❤️ ${d.likes} • ⬇️ ${d.downloads}</div>
            ${safeUrl(d.web_url) ? `<a href="${safeUrl(d.web_url)}" target="_blank" rel="noopener noreferrer" class="mw-link">${pl ? "Otwórz na Printables.com ↗" : "Open on Printables.com ↗"}</a>` : ""}
          </div>
        </div>
        <h4 style="font-size:0.9rem;margin-top:6px">${pl ? `Pliki modelu (.3mf / .stl / .step) — wstrzyknie Twoje szpule AMS i wymiary ${esc(spec.model)}:` : `Model files (.3mf / .stl / .step) — auto-injects your AMS spools & ${esc(spec.model)} bed size:`}</h4>
        <div class="logs-list">
          ${d.files
            .map(
              (f) => `
              <div class="log-item">
                <div><strong>${esc(f.name)}</strong> <span class="muted-line">(${f.size_mb} MB)</span></div>
                <div class="btn-row">
                  <button class="btn btn-secondary btn-sm" onclick='downloadAndLaunchPrintables(${jsArg(d.id)}, ${jsArg(f.file_id)}, ${jsArg(f.name)}, false)'>${pl ? "Do Biblioteki" : "To Library"}</button>
                  <button class="btn btn-primary btn-sm" onclick='downloadAndLaunchPrintables(${jsArg(d.id)}, ${jsArg(f.file_id)}, ${jsArg(f.name)}, true)'>${pl ? "Otwórz w Studio" : "Open in Studio"}</button>
                </div>
              </div>`
            )
            .join("")}
        </div>
      `;
    }
  } catch (err) {
    const fbUrl = fallbackIt?.web_url || "";
    body.innerHTML = `
      <p class="muted-line">${pl ? `Szczegóły API niedostępne (${esc(err.message)}) — możesz pobrać model bezpośrednio ze strony:` : `API details unavailable (${esc(err.message)}) — you can download directly from the source page:`}</p>
      ${safeUrl(fbUrl) ? `<a href="${safeUrl(fbUrl)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm" style="text-decoration:none;align-self:flex-start">${pl ? "Otwórz stronę modelu ↗" : "Open model page ↗"}</a>` : ""}
    `;
  }
};

window.downloadAndLaunchMakerWorld = async (instanceId, openStudio = true, designTitle = "") => {
  const pl = isPlLang();
  toast(
    openStudio
      ? (pl ? "Pobieranie .3mf z MakerWorld i otwieranie w Bambu Studio…" : "Downloading .3mf from MakerWorld & opening in Bambu Studio…")
      : (pl ? "Dodawanie modelu z MakerWorld do Biblioteki 3D…" : "Adding MakerWorld model to 3D Library…")
  );
  try {
    const res = await api("/api/models/makerworld/open", {
      method: "POST",
      body: JSON.stringify({ instance_id: instanceId, open_studio: openStudio, title: designTitle }),
    });
    toast(
      openStudio
        ? (pl ? `Otwarto „${res.filename}” w Bambu Studio.` : `Opened "${res.filename}" in Bambu Studio.`)
        : (pl ? `Zapisano „${res.filename}” w Bibliotece 3D.` : `Saved "${res.filename}" to 3D Library.`)
    );
    if (openStudio) closeModal("modal-model-inspect");
    if (state.activeTab === "studio") loadBambuStudioTab();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.downloadAndLaunchPrintables = async (modelId, fileId, filename, openStudio = true) => {
  const pl = isPlLang();
  toast(
    openStudio
      ? (pl ? `Pobieranie „${filename}” z Twoimi szpulami do Bambu Studio…` : `Downloading "${filename}" with your spools to Bambu Studio…`)
      : (pl ? `Dodawanie „${filename}” do Biblioteki 3D…` : `Adding "${filename}" to 3D Library…`)
  );
  try {
    const res = await api("/api/models/printables/open", {
      method: "POST",
      body: JSON.stringify({ model_id: modelId, file_id: fileId, filename, open_studio: openStudio }),
    });
    toast(
      openStudio
        ? (pl ? `Otwarto „${res.filename}” w Bambu Studio.` : `Opened "${res.filename}" in Bambu Studio.`)
        : (pl ? "Zapisano w Bibliotece 3D." : "Saved to 3D Library.")
    );
    if (openStudio) closeModal("modal-model-inspect");
    if (state.activeTab === "studio") loadBambuStudioTab();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.downloadDirectToStudio = async (url, filename, platform = "github", openStudio = true) => {
  const pl = isPlLang();
  toast(pl ? `Pobieranie „${filename}” i analiza geometrii 3D…` : `Downloading "${filename}" & analyzing 3D geometry…`);
  try {
    const res = await api("/api/models/direct/open", {
      method: "POST",
      body: JSON.stringify({ url, filename, platform, open_studio: openStudio }),
    });
    toast(
      openStudio
        ? (pl ? `Otwarto „${res.filename}” z Twoimi szpulami w Bambu Studio.` : `Opened "${res.filename}" with your spools in Bambu Studio.`)
        : (pl ? "Dodano do Biblioteki 3D." : "Added to 3D Library.")
    );
    if (openStudio) closeModal("modal-model-inspect");
    if (state.activeTab === "studio") loadBambuStudioTab();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.addModelToQueue = async (title, platform, url, thumb, grams = 0, sec = 0, libId = null, filePath = "") => {
  const pl = isPlLang();
  const clientRaw = prompt(pl ? "Opcjonalnie: dla kogo wydruk (np. znajomy / klient)? Zostaw puste jeśli dla siebie:" : "Optional: client or recipient name (leave empty for personal print):", "");
  if (clientRaw === null) return;
  const client = clientRaw.trim();
  const night = confirm(pl ? "Czy to będzie druk nocny (automatycznie wyłączyć smart-gniazdko po spadku stołu ≤35°C)?" : "Arm Night Auto-Off (turn off smart plug once bed cools ≤35°C)?");
  await api("/api/queue", {
    method: "POST",
    body: JSON.stringify({
      title,
      platform,
      external_url: url,
      file_path: filePath,
      thumbnail_url: thumb,
      estimated_grams: Number(grams || 0),
      estimated_seconds: Number(sec || 0),
      library_model_id: libId,
      client_name: client,
      night_auto_off: night,
    }),
  });
  toast(pl ? "Dodano do Kolejki z wirtualną rezerwacją na szpuli." : "Added to Print Queue with virtual spool reservation.");
  loadDashboard();
  if (state.activeTab === "studio") loadBambuStudioTab();
};

/* TAB 3: Bambu Studio, Queue & SD Card */
function renderProjectCard(proj) {
  const pl = isPlLang();
  const thumb = proj.thumbnail_url ? `<img class="print-thumb" src="${esc(proj.thumbnail_url)}" alt="" />` : `<div class="print-thumb-placeholder">📐</div>`;
  const slotsHtml = (proj.slots || [])
    .map(
      (s) => `
      <span class="bd-chip" title="${esc(s.matched_spool_name)} (${pl ? "dostępne" : "avail"}: ${s.matched_remaining_g}g)">
        <span class="bd-dot" style="background:${esc(s.color_hex)}"></span>
        ${esc(s.filament_type)}: <strong>${s.used_g} g</strong> ${s.enough_filament ? "✅" : "⚠️"}
      </span>`
    )
    .join("");
  const statusBadge =
    proj.can_print_now === true
      ? `<span class="slot-tag rfid">${pl ? "✅ Wystarczy na szpulach" : "✅ Spools ready"}</span>`
      : proj.can_print_now === false
      ? `<span class="dry-pill due">${pl ? "⚠️ Za mało filamentu!" : "⚠️ Insufficient filament!"}</span>`
      : `<span class="slot-tag">${pl ? "Projekt 3D (przed cięciem)" : "3D Project (unsliced)"}</span>`;
  const flowWarnBadge = proj.flow_warning
    ? ` <span class="slot-tag manual" title="${pl ? "Różnica Flow Ratio między plikiem .3mf a skalibrowaną szpulą" : "Flow Ratio mismatch between sliced .3mf and calibrated spool"}">🎯 ${pl ? "Różny Flow" : "Flow Δ"}</span>`
    : "";

  return `
    <div class="spool-card">
      <div style="display:flex;gap:12px;align-items:center">
        ${thumb}
        <div style="min-width:0;flex:1">
          <h3 style="font-size:0.92rem;word-break:break-word">${esc(proj.title)}</h3>
          <div class="muted-line">${proj.size_mb} MB • ${proj.is_sliced ? `${proj.total_grams} g • ${fmtDuration(proj.estimated_time_sec)}` : pl ? "Niepocięty .3mf" : "Unsliced .3mf"}</div>
          <div style="margin-top:5px">${statusBadge}${flowWarnBadge}</div>
        </div>
      </div>
      ${
        proj.is_sliced
          ? `<div class="spool-stats-box">
              <div style="display:flex;justify-content:space-between;font-size:0.83rem">
                <span>${pl ? "Koszt własny:" : "Self-cost:"}</span>
                <strong style="color:#4ade80">${fmtPln(proj.total_cost_pln)}</strong>
              </div>
              <div class="breakdown-chips" style="margin-top:8px">${slotsHtml}</div>
            </div>`
          : ""
      }
      <div class="btn-row wrap">
        ${proj.path ? `<button class="btn btn-primary btn-sm" style="flex:1" onclick='openProjectInStudio(${jsArg(proj.path)})'>${pl ? "🚀 Otwórz w Bambu Studio" : "🚀 Open in Bambu Studio"}</button>` : ""}
        ${proj.is_sliced ? `<button class="btn btn-secondary btn-sm" onclick='openQuoteModal(${jsArg(proj.title)}, ${Number(proj.total_grams || 0)}, ${Number(proj.estimated_time_sec || 0)})'>${esc(_t("prints.quote_btn"))}</button>` : ""}
      </div>
    </div>`;
}

state.plateBasket = [];
state.libraryItems = [];
let viewer3dState = {
  triangles: [],
  dims: [0, 0, 0],
  plate: [180, 180, 180],
  model: "A1 Mini",
  yaw: 0.65,
  pitch: 0.45,
  zoom: 1.0,
  wireframe: false,
  autoRotate: true,
  dragging: false,
  modelId: null,
  raf: null,
};

function clear3DViewerCanvas() {
  if (viewer3dState.raf) {
    cancelAnimationFrame(viewer3dState.raf);
    viewer3dState.raf = null;
  }
  viewer3dState.triangles = [];
  viewer3dState.dims = [0, 0, 0];
  viewer3dState.dragging = false;
  const canvas = $("#mesh-3d-canvas");
  if (canvas) {
    const ctx = canvas.getContext("2d");
    if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
  }
}

function renderPlateBasket() {
  const bar = $("#plate-basket-bar");
  if (!bar) return;
  if (!state.plateBasket.length) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  const spec = resolvePrinterSpec();
  const totG = state.plateBasket.reduce((a, b) => a + Number(b.estimated_grams || 0), 0);
  const totClient = state.plateBasket.reduce((a, b) => a + Number(b.client_price_pln || 0), 0);
  if ($("#plate-basket-heading")) {
    $("#plate-basket-heading").innerHTML = `🧩 ${esc(spec.model)} (${spec.bx}×${spec.by} mm) — <span id="plate-basket-count">${state.plateBasket.length}</span>`;
  } else if ($("#plate-basket-count")) {
    $("#plate-basket-count").textContent = state.plateBasket.length;
  }
  $("#plate-basket-summary").innerHTML =
    `<strong style="color:#4ade80">~${totG.toFixed(1)} g</strong> • <strong>${fmtPln(totClient)}</strong> • AMS (${esc(spec.model)})`;
  $("#plate-basket-chips").innerHTML = state.plateBasket
    .map(
      (m) =>
        `<span class="bd-chip">🧊 ${esc(m.title)} (${m.estimated_grams}g) <button class="btn btn-ghost btn-sm" style="padding:0 5px" onclick="removeFromPlateBasket(${m.id})">✕</button></span>`
    )
    .join("");
}

window.togglePlateBasket = (modelId) => {
  const m = state.libraryItems.find((x) => x.id === modelId);
  if (!m) return;
  const idx = state.plateBasket.findIndex((x) => x.id === modelId);
  if (idx >= 0) state.plateBasket.splice(idx, 1);
  else state.plateBasket.push(m);
  renderPlateBasket();
  renderLibraryGrid(state.libraryItems);
};

window.removeFromPlateBasket = (modelId) => {
  state.plateBasket = state.plateBasket.filter((x) => x.id !== modelId);
  renderPlateBasket();
  renderLibraryGrid(state.libraryItems);
};

window.loadPlateFillerSuggestions = async (targetBoxId = "library-filler-standalone-box") => {
  const box = document.getElementById(targetBoxId);
  if (!box) return;
  const pl = isPlLang();
  box.classList.remove("hidden");
  box.innerHTML = `<div class="muted-line">🧩 ${pl ? "Wyszukiwanie lekkich dopełniaczy stołu (<15 g) pod ten sam filament…" : "Finding lightweight (<15 g) corner-filler models for your active filament…"}</div>`;
  try {
    const basketIds = state.plateBasket.map((x) => x.id);
    const res = await api("/api/library/plate-filler-suggestions", {
      method: "POST",
      body: JSON.stringify({ model_ids: basketIds, max_grams: 15.0 }),
    });
    const libF = res.library_fillers || [];
    const curF = res.curated_quick_fillers || [];
    const mat = res.filament_type || "PLA";
    const freePct = res.free_area_pct ?? 100;

    const libChips = libF
      .map((m) => {
        const allIds = [...new Set([...basketIds, m.id])];
        return `
          <div class="shopping-item-row" style="padding:7px 10px">
            <div style="min-width:0">
              <strong style="font-size:0.8rem">🧊 ${esc(m.title)}</strong>
              <div class="muted-line" style="font-size:0.71rem">~${m.estimated_grams} g • ${esc(m.file_ext.toUpperCase())}</div>
            </div>
            <div class="btn-row">
              <button type="button" class="btn btn-secondary btn-sm" onclick="togglePlateBasket(${m.id})">${esc(_t("studio.add_plate"))}</button>
              <button type="button" class="btn btn-primary btn-sm" onclick="openLibraryModelsInStudio([${allIds.join(",")}])">🚀 Studio</button>
            </div>
          </div>`;
      })
      .join("");

    const bpChips = curF
      .map((bp) => {
        const bTitle = pl ? (bp.title || bp.title_pl) : (bp.title_en || bp.title);
        const safeQ = jsArg(bp.query || bTitle);
        return `
          <div class="shopping-item-row" style="padding:7px 10px">
            <div style="min-width:0">
              <strong style="font-size:0.8rem">${esc(bp.theme_icon || "💡")} ${esc(bTitle)}</strong>
              <div class="muted-line" style="font-size:0.71rem">${esc(bp.mat)} • ~${bp.grams} g • ~${bp.mins} min</div>
            </div>
            <button type="button" class="btn btn-secondary btn-sm" onclick='openBlueprintModelsInSearch(${safeQ})'>🔍</button>
          </div>`;
      })
      .join("");

    box.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
        <div>
          <strong>🧩 ${pl ? `Dopełniacz Stołu (<15 g • ${esc(mat)})` : `Build-Plate Corner Filler (<15 g • ${esc(mat)})`}</strong>
          <span class="muted-line"> • ${pl ? `Wolne miejsce na płycie PEI: ~${freePct}%` : `Free PEI plate area: ~${freePct}%`}</span>
        </div>
        <button type="button" class="btn btn-ghost btn-sm" onclick="document.getElementById('${targetBoxId}').classList.add('hidden')">✕</button>
      </div>
      ${libChips ? `<div class="muted-line" style="margin-bottom:5px">${pl ? "📦 Z Twojej lokalnej Biblioteki 3D (1-klik otwórz razem w Bambu Studio):" : "📦 From your local 3D Library (1-click open together in Bambu Studio):"}</div><div class="shopping-list-grid" style="margin-bottom:8px">${libChips}</div>` : ""}
      ${bpChips ? `<div class="muted-line" style="margin-bottom:5px">${pl ? "💡 Szybkie mikro-modele <15 g pod ten sam materiał:" : "💡 Quick <15 g micro-prints for the same filament:"}</div><div class="shopping-list-grid">${bpChips}</div>` : ""}
    `;
  } catch (err) {
    box.innerHTML = `<div class="muted-line">${esc(err.message)}</div>`;
  }
};

function renderLibraryGrid(items) {
  const grid = $("#library-models-grid");
  if (!grid) return;
  const pl = isPlLang();
  if (!items.length) {
    grid.innerHTML = `
      <div class="empty-state-box" style="grid-column:1/-1">
        <div class="empty-state-icon">🧊</div>
        <strong>${pl ? "Twoja lokalna Biblioteka 3D jest jeszcze pusta" : "Your local 3D Model Vault is empty"}</strong>
        <div class="muted-line">${esc(_t("studio.lib_empty"))}</div>
      </div>`;
    return;
  }
  grid.innerHTML = items
    .map((m) => {
      const inBasket = state.plateBasket.some((x) => x.id === m.id);
      const thumb = m.thumbnail_url
        ? `<img class="print-thumb" src="${esc(m.thumbnail_url)}" style="width:68px;height:68px" alt="" />`
        : `<div class="print-thumb-placeholder">🧊</div>`;
      const dims = m.dim_x_mm > 0 ? `${m.dim_x_mm}×${m.dim_y_mm}×${m.dim_z_mm} mm` : `${m.size_mb} MB`;
      return `
        <div class="spool-card" style="${inBasket ? "border-color:#00ae42;box-shadow:0 0 0 1px #00ae42" : ""}">
          <div style="display:flex;gap:11px;align-items:center">
            ${thumb}
            <div style="min-width:0;flex:1">
              <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                <span class="slot-tag">${esc(m.file_ext.toUpperCase())} • ${esc(m.platform)}</span>
                ${m.drying_warning ? `<span class="dry-pill due">💧 ${esc(_t("banner.dry_filament"))}</span>` : ""}
              </div>
              <h3 style="font-size:0.9rem;margin-top:4px;word-break:break-word">${esc(m.title)}</h3>
              <div class="muted-line">${esc(dims)} • ~<strong>${m.estimated_grams} g</strong></div>
            </div>
          </div>
          <div class="spool-stats-box" style="font-size:0.78rem">
            <div>${esc(trFitLabel(m))}</div>
            <div class="muted-line" style="margin-top:3px">🧵 <strong>${esc(trMatchedSpoolLabel(m.matched_spool_label))}</strong> ${m.enough_filament ? "✅" : "⚠️"}</div>
            <div class="muted-line">🤝 <strong>${fmtPln(m.friend_price_pln)}</strong> • 💼 <strong style="color:#4ade80">${fmtPln(m.client_price_pln)}</strong></div>
          </div>
          <div class="btn-row wrap">
            ${m.triangles > 0 ? `<button class="btn btn-secondary btn-sm" onclick="open3DViewer(${m.id})">🧊 3D</button>` : ""}
            ${String(m.file_ext || "").toLowerCase().includes("3mf") ? `<button class="btn btn-secondary btn-sm" onclick="runPreflightLibraryModel(${m.id})">${esc(_t("preflight.btn_short", "✈️ Pre-Flight"))}</button>` : ""}
            <button class="btn btn-primary btn-sm" onclick="openLibraryModelsInStudio([${m.id}])">🚀 Studio</button>
            <button class="btn ${inBasket ? "btn-primary" : "btn-secondary"} btn-sm" onclick="togglePlateBasket(${m.id})">${esc(inBasket ? _t("studio.on_plate") : _t("studio.add_plate"))}</button>
            <button class="btn btn-secondary btn-sm" onclick='addModelToQueue(${jsArg(m.title)}, ${jsArg(m.platform)}, ${jsArg(m.source_url || "")}, ${jsArg(m.thumbnail_url || "")}, ${Number(m.estimated_grams || 0)}, ${Number(m.estimated_seconds || 0)}, ${Number(m.id)}, ${jsArg(m.file_path)})'>📋</button>
            <button class="btn btn-ghost btn-sm" onclick='openQuoteModal(${jsArg(m.title)}, ${Number(m.estimated_grams || 0)}, ${Number(m.estimated_seconds || 3600)})'>💰</button>
            <button class="btn btn-danger-ghost btn-sm" style="margin-left:auto" onclick="deleteLibraryModel(${m.id})">🗑️</button>
          </div>
        </div>`;
    })
    .join("");
}

window.openLibraryModelsInStudio = async (ids) => {
  const spec = resolvePrinterSpec();
  toast(`🚀 Bambu Studio (${spec.model} • ${spec.bx}×${spec.by} mm)…`);
  try {
    const res = await api("/api/library/open-plate", {
      method: "POST",
      body: JSON.stringify({ model_ids: ids, inject_spools: true }),
    });
    toast(`✅ Bambu Studio (${res.models_count})`);
  } catch (err) {
    toast(err.message, "error");
  }
};

window.deleteLibraryModel = async (id) => {
  if (!confirm(isPlLang() ? "Usunąć model z Biblioteki 3D?" : "Remove this model from 3D Library?")) return;
  await api(`/api/library/${id}`, { method: "DELETE" });
  state.plateBasket = state.plateBasket.filter((x) => x.id !== id);
  renderPlateBasket();
  loadBambuStudioTab();
};

/* Interactive 360° 3D Mesh Viewer on Active Bambu Lab Printer Build Plate (180³ / 256³ / 350×320×325 mm) */
window.open3DViewer = async (modelId) => {
  const reqSeq = (viewer3dState._reqSeq = (viewer3dState._reqSeq || 0) + 1);
  clear3DViewerCanvas();
  openModal("modal-3d-viewer");
  viewer3dState.modelId = modelId;
  const spec = resolvePrinterSpec();
  viewer3dState.plate = [spec.bx, spec.by, spec.bz];
  viewer3dState.model = spec.model;
  $("#viewer3d-title").textContent = _t("viewer.title_loading");
  if ($("#viewer3d-meta")) {
    $("#viewer3d-meta").textContent = _t("viewer.default_meta", "Drag to rotate • Mouse wheel to zoom");
  }
  if ($("#btn-3d-open-studio")) {
    $("#btn-3d-open-studio").textContent = _t("viewer.open_studio", { model: spec.model });
  }
  try {
    const res = await api(`/api/library/${modelId}/mesh`);
    if (reqSeq !== viewer3dState._reqSeq || $("#modal-3d-viewer")?.classList.contains("hidden")) return;
    if (!res.ok || !res.triangles || !res.triangles.length) {
      clear3DViewerCanvas();
      $("#viewer3d-title").textContent = "—";
      return;
    }
    if (Array.isArray(res.build_volume) && res.build_volume.length >= 3) {
      viewer3dState.plate = res.build_volume.map((n) => Number(n) || 180);
    }
    const [bx, by, bz] = viewer3dState.plate;
    viewer3dState.triangles = res.triangles;
    viewer3dState.dims = res.dims;
    viewer3dState.yaw = 0.65;
    viewer3dState.pitch = 0.48;
    viewer3dState.zoom = 1.0;
    const loc = typeof window.getDateLocaleTag === "function" ? window.getDateLocaleTag() : "pl-PL";
    $("#viewer3d-title").textContent = _t("viewer.title_loaded", {
      title: res.title,
      dims: `${res.dims[0]}×${res.dims[1]}×${res.dims[2]}`,
      model: spec.model,
      plate: `${bx}×${by}×${bz}`,
    });
    $("#viewer3d-meta").textContent = _t("viewer.meta", { tris: res.total_triangles.toLocaleString(loc) });
    start3DRenderLoop();
  } catch (err) {
    if (reqSeq !== viewer3dState._reqSeq) return;
    clear3DViewerCanvas();
    $("#viewer3d-title").textContent = "—";
    toast(err.message, "error");
  }
};

function draw3DViewerFrame() {
  const canvas = $("#mesh-3d-canvas");
  if (!canvas || $("#modal-3d-viewer").classList.contains("hidden")) {
    viewer3dState.raf = null;
    return;
  }
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  if (viewer3dState.autoRotate) viewer3dState.yaw += 0.008;

  const [bx, by] = viewer3dState.plate || [180, 180, 180];
  const halfX = bx / 2;
  const halfY = by / 2;

  const cy = Math.cos(viewer3dState.yaw), sy = Math.sin(viewer3dState.yaw);
  const cp = Math.cos(viewer3dState.pitch), sp = Math.sin(viewer3dState.pitch);
  const maxDim = Math.max(bx, by, ...viewer3dState.dims);
  const scale = ((Math.min(w, h) * 0.72) / maxDim) * viewer3dState.zoom;
  const centerZ = (viewer3dState.dims[2] || 20) * 0.35;

  const project = (x, y, z) => {
    const rx = x * cy - y * sy;
    const ry = x * sy + y * cy;
    const rz = z - centerZ;
    const py3 = ry * sp + rz * cp;
    const depth = ry * cp - rz * sp;
    return [w * 0.5 + rx * scale, h * 0.58 - py3 * scale, depth];
  };

  // Draw Active Printer PEI Build Plate Grid (-bx/2..+bx/2, -by/2..+by/2, step 20–32 mm)
  const stepX = bx === 256 ? 32 : bx >= 300 ? 25 : 20;
  const stepY = by === 256 || by === 320 ? 32 : by >= 300 ? 25 : 20;
  ctx.strokeStyle = "rgba(56, 189, 248, 0.22)";
  ctx.lineWidth = 1;
  for (let gx = -halfX; gx <= halfX + 0.01; gx += stepX) {
    const a = project(gx, -halfY, 0), b = project(gx, halfY, 0);
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
  }
  for (let gy = -halfY; gy <= halfY + 0.01; gy += stepY) {
    const c = project(-halfX, gy, 0), d = project(halfX, gy, 0);
    ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.lineTo(d[0], d[1]); ctx.stroke();
  }
  ctx.strokeStyle = "#00ae42";
  ctx.lineWidth = 2;
  const corners = [
    project(-halfX, -halfY, 0),
    project(halfX, -halfY, 0),
    project(halfX, halfY, 0),
    project(-halfX, halfY, 0),
  ];
  ctx.beginPath();
  corners.forEach((p, i) => (i === 0 ? ctx.moveTo(p[0], p[1]) : ctx.lineTo(p[0], p[1])));
  ctx.closePath();
  ctx.stroke();

  const faces = [];
  const tris = viewer3dState.triangles;
  for (let i = 0; i < tris.length; i++) {
    const t = tris[i];
    const p0 = project(t[0], t[1], t[2]);
    const p1 = project(t[3], t[4], t[5]);
    const p2 = project(t[6], t[7], t[8]);
    const ux = t[3] - t[0], uy = t[4] - t[1], uz = t[5] - t[2];
    const vx = t[6] - t[0], vy = t[7] - t[1], vz = t[8] - t[2];
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const nl = Math.hypot(nx, ny, nz) || 1;
    const shade = 0.32 + 0.68 * Math.abs((nx * -0.4 + ny * -0.5 + nz * 0.75) / nl);
    faces.push({ d: (p0[2] + p1[2] + p2[2]) / 3, p0, p1, p2, shade });
  }
  faces.sort((a, b) => b.d - a.d);

  const wf = viewer3dState.wireframe;
  ctx.lineWidth = 0.6;
  for (let i = 0; i < faces.length; i++) {
    const f = faces[i];
    ctx.beginPath();
    ctx.moveTo(f.p0[0], f.p0[1]);
    ctx.lineTo(f.p1[0], f.p1[1]);
    ctx.lineTo(f.p2[0], f.p2[1]);
    ctx.closePath();
    if (!wf) {
      ctx.fillStyle = `rgb(${Math.round(14 + 12 * f.shade)}, ${Math.round(35 + 175 * f.shade)}, ${Math.round(30 + 78 * f.shade)})`;
      ctx.fill();
    } else {
      ctx.strokeStyle = `rgba(74, 222, 128, ${0.25 + 0.6 * f.shade})`;
      ctx.stroke();
    }
  }

  viewer3dState.raf = requestAnimationFrame(draw3DViewerFrame);
}

function start3DRenderLoop() {
  if (!viewer3dState.raf) viewer3dState.raf = requestAnimationFrame(draw3DViewerFrame);
}

function syncStudioAutoSyncUI(sOverride = null, studioRes = null) {
  const s = sOverride || state.dashboard?.settings || {};
  const autoOn = Boolean(s.studio_auto_sync_spools);
  const intervalMin = Number(s.studio_sync_interval_min || 15);
  const lastSync =
    studioRes?.last_studio_sync_at ||
    studioRes?.last_studio_filament_sync_at ||
    s.last_studio_sync_at ||
    s.last_studio_filament_sync_at ||
    "";
  const profCount =
    studioRes?.synced_spools_count ??
    studioRes?.last_studio_sync_count ??
    s.last_studio_sync_count ??
    s.last_studio_filament_sync_count ??
    studioRes?.custom_profiles?.length ??
    s.studio_synced_profiles_count ??
    state.dashboard?.spools?.length ??
    0;

  if ($("#chk-studio-autosync-tab")) $("#chk-studio-autosync-tab").checked = autoOn;
  if ($("#inp-studio-sync-interval-tab")) $("#inp-studio-sync-interval-tab").value = String(intervalMin);

  if ($("#chk-studio-autosync-set")) $("#chk-studio-autosync-set").checked = autoOn;
  if ($("#inp-studio-sync-interval-set")) $("#inp-studio-sync-interval-set").value = String(intervalMin);

  const pl = isPlLang();
  const statusTxt = pl
    ? `Auto-Sync: ${autoOn ? `🟢 Aktywny (co ${intervalMin} min)` : "⚪ Wyłączony"} • Ostatni zapis: ${lastSync ? fmtDate(lastSync) : "—"} • Profile w Bambu Studio: ${profCount}`
    : `Auto-Sync: ${autoOn ? `🟢 Active (every ${intervalMin} min)` : "⚪ Disabled"} • Last sync: ${lastSync ? fmtDate(lastSync) : "—"} • Bambu Studio presets: ${profCount}`;
  const cloudNote = !autoOn && Boolean(state.dashboard?.cloud?.authenticated)
    ? (pl ? " • Wagi w Bambu Handy/Studio (chmura) nadal aktualizują się automatycznie" : " • Weights in Bambu Handy/Studio (cloud) still update automatically")
    : "";
  if ($("#studio-autosync-status-tab")) $("#studio-autosync-status-tab").textContent = statusTxt + cloudNote;
  if ($("#studio-autosync-status-set")) $("#studio-autosync-status-set").textContent = statusTxt + cloudNote;
}

async function saveStudioAutoSyncConfig(fromTab = "tab", runSyncNow = false) {
  const autoOn =
    fromTab === "tab" ? Boolean($("#chk-studio-autosync-tab")?.checked) : Boolean($("#chk-studio-autosync-set")?.checked);
  const intervalMin = Math.max(
    1,
    Number((fromTab === "tab" ? $("#inp-studio-sync-interval-tab")?.value : $("#inp-studio-sync-interval-set")?.value) || 15)
  );

  const prefSlicer = $("#sel-preferred-slicer-tab")?.value || $("#sel-preferred-slicer-set")?.value || state.dashboard?.settings?.preferred_slicer || "auto";
  await api("/api/settings", {
    method: "PATCH",
    body: JSON.stringify({
      preferred_slicer: prefSlicer,
      studio_auto_sync_spools: autoOn,
      studio_sync_interval_min: intervalMin,
      export_all_slicers: Boolean($("#chk-export-all-slicers")?.checked ?? true),
    }),
  });

  if (runSyncNow) {
    toast(isPlLang() ? "🎨 Zapisywanie szpul, kolorów i cen do Bambu Studio…" : "🎨 Saving spools, colors & costs to Bambu Studio Filament Manager…");
    const res = await api("/api/studio/export-spools", {
      method: "POST",
      body: JSON.stringify({}),
    });
    const cfm = res.cloud_filament_manager || {};
    const dupCnt = Number(res.removed_duplicates || 0);
    const dupNote = dupCnt > 0
      ? (isPlLang() ? ` (🧹 usunięto ${dupCnt} starych duplikatów)` : ` (🧹 removed ${dupCnt} old duplicates)`)
      : "";
    if (cfm.ok) {
      const cfmDel = Number(cfm.deleted || 0);
      const cfmImp = Number(cfm.imported || 0);
      const extraBits = [];
      if (cfmImp > 0) extraBits.push(isPlLang() ? `+${cfmImp} z Handy` : `+${cfmImp} from Handy`);
      if (cfmDel > 0) extraBits.push(isPlLang() ? `-${cfmDel} usuniętych` : `-${cfmDel} deleted`);
      const extraTxt = extraBits.length ? ` (${extraBits.join(", ")})` : "";
      toast(isPlLang() ? `✅ Zsynchronizowano ${res.exported_count ?? 0} profili lokalnych + ${cfm.synced_total ?? 0} szpul w Chmurze Bambu${extraTxt}!${dupNote}` : `✅ Synced ${res.exported_count ?? 0} local presets + ${cfm.synced_total ?? 0} spools in Bambu Cloud${extraTxt}!${dupNote}`);
    } else if (cfm.error && !cfm.skipped) {
      toast(isPlLang() ? `⚠️ Lokalnie: ${res.exported_count ?? 0} profili, ale Chmura Bambu Filament Manager zwróciła błąd: ${cfm.error}` : `⚠️ Local: ${res.exported_count ?? 0} presets, but Bambu Cloud Filament Manager error: ${cfm.error}`, "error");
    } else {
      toast(isPlLang() ? `✅ Wyeksportowano ${res.exported_count ?? 0} profili szpul do Bambu Studio!${dupNote}` : `✅ Exported ${res.exported_count ?? 0} spool presets to Bambu Studio!${dupNote}`);
    }
  } else {
    toast(isPlLang() ? "💾 Zapisano ustawienia automatycznej synchronizacji!" : "💾 Saved automatic slicer sync settings!");
  }
  await loadDashboard();
  if (state.activeTab === "studio") await loadBambuStudioTab();
}

// --- Bambu Studio / OrcaSlicer Practical Cheat Sheets (PL + EN, 100% offline) ---
state._studioCsCat = "all";

function getStudioCheatSheetsData(pl) {
  return [
    {
      id: "lines",
      cat: pl ? "📐 Warstwy i dysze" : "📐 Layers & Nozzles",
      title: pl ? "📐 Wysokość warstwy, dysze (0.2–0.8 mm) i szerokość linii" : "📐 Layer Height, Nozzles (0.2–0.8 mm) & Line Width",
      headers: pl ? ["Parametr", "Wartość", "Kiedy stosować"] : ["Setting", "Value", "When to Use"],
      rows: pl ? [
        ["Dysza 0.2 mm — Miniatury", "0.06–0.12 mm (linia 0.22)", "Figurki RPG, bardzo drobny tekst, płytki z mikrodetalem (3–4× dłużej)."],
        ["Dysza 0.4 mm — Extra Fine", "0.08 mm", "Figurki, rzeźby, bardzo łagodne skosy i zaokrąglenia (~2.5× dłużej)."],
        ["Dysza 0.4 mm — Fine", "0.12 mm", "Drobne detale, gwinty M3–M8, pionowe napisy, gładkie łuki."],
        ["Dysza 0.4 mm — Optimal", "0.16 mm", "Najlepszy kompromis jakość / czas dla obudów i części mechanicznych."],
        ["Dysza 0.4 mm — Standard", "0.20 mm", "Codzienny profil bazowy dla dyszy 0.4 mm."],
        ["Dysza 0.4 mm — Draft", "0.24–0.28 mm", "Prototypy, organizery, Gridfinity, pudełka (do 2× szybciej)."],
        ["Dysza 0.6 mm — Wytrzymałe / CF", "0.18–0.42 mm (linia 0.62–0.65)", "Części strukturalne i filamenty z włóknem (CF/GF — mniejsze ryzyko zatkania!)."],
        ["Dysza 0.8 mm — Duże bryły", "0.24–0.56 mm (linia 0.82–0.85)", "Wazony (Vase Mode), wielkie pojemniki, szybkie prototypy (limitowane przepływem!)."],
        ["Variable Layer Height", "Adaptive 0.5 + Smooth 2×", "Cienkie warstwy tylko na kopułach i skosach, grube na prostych ścianach."],
        ["Initial layer width", "0.50 mm (dla dyszy 0.4)", "Pewniejsza adhezja 1. warstwy, wybacza drobne nierówności stołu."],
        ["Outer / Inner wall width", "0.42 / 0.45 mm", "0.42 mm = ostrość detali; 0.45 mm = mocniejsze ściany i czystsze skosy."],
        ["Top surface / Support width", "0.40–0.42 / 0.36–0.38 mm", "Węższa góra = ostrzejsze logo; cieńsze podpory = łatwiejsze odrywanie."],
        ["Wall generator", "Arachne / Classic", "Arachne: napisy, cienkie ścianki, logo. Classic: gwinty, części techniczne i pasowania."],
      ] : [
        ["0.2 mm Nozzle — Miniatures", "0.06–0.12 mm (0.22 width)", "Tabletop minis, tiny text, fine emblems (3–4x slower)."],
        ["0.4 mm Nozzle — Extra Fine", "0.08 mm", "Figurines, sculptures, shallow domes (~2.5x longer)."],
        ["0.4 mm Nozzle — Fine", "0.12 mm", "Fine detail, M3–M8 threads, vertical text, smooth curves."],
        ["0.4 mm Nozzle — Optimal", "0.16 mm", "Best quality/speed balance for enclosures and functional parts."],
        ["0.4 mm Nozzle — Standard", "0.20 mm", "Everyday baseline profile for a 0.4 mm nozzle."],
        ["0.4 mm Nozzle — Draft", "0.24–0.28 mm", "Prototypes, bins, Gridfinity organizers (up to 2x faster)."],
        ["0.6 mm Nozzle — Strong / CF", "0.18–0.42 mm (0.62–0.65 width)", "Structural brackets and fiber-filled filaments (CF/GF clogs far less!)."],
        ["0.8 mm Nozzle — Large parts", "0.24–0.56 mm (0.82–0.85 width)", "Vase Mode, big bins, fast drafts (often hits max volumetric flow)."],
        ["Variable Layer Height", "Adaptive 0.5 + Smooth 2x", "Fine layers only on domes/slopes, fast layers on vertical walls."],
        ["Initial layer width", "0.50 mm (0.4 nozzle)", "Stronger first-layer squish; forgives minor bed variance."],
        ["Outer / Inner wall width", "0.42 / 0.45 mm", "0.42 mm = crisp detail; 0.45 mm = stronger walls & cleaner slopes."],
        ["Top surface / Support width", "0.40–0.42 / 0.36–0.38 mm", "Narrower top = sharper text; thinner supports detach cleanly."],
        ["Wall generator", "Arachne / Classic", "Arachne: thin walls, logos, text. Classic: mechanical tolerances & threads."],
      ],
      tip: pl
        ? "Zasada kciuka: max wysokość warstwy ≤ 75% dyszy (0.2 → 0.14 mm; 0.4 → 0.30 mm; 0.6 → 0.42 mm), a szerokość linii 100–125% dyszy (max 150% przy mocnych ścianach)."
        : "Rule of thumb: max layer height <= 75% of nozzle (0.2 -> 0.14 mm; 0.4 -> 0.30 mm; 0.6 -> 0.42 mm), and line width 100–125% of nozzle (up to 150% for thick walls).",
    },
    {
      id: "walls",
      cat: pl ? "🧱 Ściany i powłoki" : "🧱 Walls & Shells",
      title: pl ? "🧱 Ściany (Wall Loops), Powłoki Górne/Dolne i Wytrzymałość" : "🧱 Wall Loops, Top/Bottom Shells & Strength Engineering",
      headers: pl ? ["Parametr", "Zalecana wartość", "Wpływ na część"] : ["Parameter", "Recommended", "Effect on Part"],
      rows: pl ? [
        ["Wall loops — Dekoracje", "2 ściany", "Lekkie figurki, ozdoby, modele nieobciążone mechanicznie."],
        ["Wall loops — Standard", "3 ściany (1.2–1.3 mm)", "Codzienne obudowy, uchwyty na kable, organizery."],
        ["Wall loops — Techniczne / Uchwyty", "4–6 ścian (1.8–2.6 mm)", "Ściany dają ~3× więcej sztywności i odporności na zginanie niż samo wypełnienie!"],
        ["Top shell layers / thickness", "4–5 warstw (≥ 0.8–1.0 mm)", "Eliminuje prześwity wypełnienia i „pillowing” (dziurki na górze)."],
        ["Bottom shell layers", "3–4 warstwy (≥ 0.6–0.8 mm)", "Mocna podstawa i brak prześwitywania na jasnych filamentach."],
        ["Order of walls: Inner/Outer", "Domyślne / Nawisy", "Wewnętrzna ściana podtrzymuje zewnętrzną — znacznie ładniejsze nawisy."],
        ["Order of walls: Outer/Inner", "Precyzja wymiarowa", "Najdokładniejsze otwory, gwinty i brak widocznego wzoru infillu na boku."],
        ["Order of walls: Inner/Outer/Inner", "Jakość powierzchni (Orca/Bambu)", "Świetny kompromis — gładsze ściany zewnętrzne bez utraty jakości nawisów."],
        ["Only one wall on top surfaces", "WŁ. (dla płaskich napisów)", "Dużo ostrzejsze małe litery, ikony i logotypy na górnej płaszczyźnie."],
        ["Only one wall on first layer", "WŁ. (dla kolorowego spodu)", "Ostre napisy i grafiki drukowane twarzą w dół na płycie PEI."],
        ["Top surface pattern", "Monotonic Line / Concentric / Hilbert", "Monotonic = najrówniejsza góra; Concentric = okrągłe kapsle; Hilbert = faktura maskująca linie."],
        ["Alternate extra wall", "WŁ. dla dużych obciążeń", "Co druga warstwa ma +1 ścianę — wiąże powłokę głęboko z wypełnieniem."],
      ] : [
        ["Wall loops — Decor", "2 walls", "Light figurines, display models, non-load-bearing parts."],
        ["Wall loops — Everyday", "3 walls (1.2–1.3 mm)", "Standard enclosures, cable clips, desk organizers."],
        ["Wall loops — Structural / Brackets", "4–6 walls (1.8–2.6 mm)", "Walls add ~3x more bending strength and stiffness than extra infill!"],
        ["Top shell layers / thickness", "4–5 layers (>= 0.8–1.0 mm)", "Prevents infill show-through and top-skin pillowing."],
        ["Bottom shell layers", "3–4 layers (>= 0.6–0.8 mm)", "Solid base and prevents light-color bottom translucency."],
        ["Order of walls: Inner/Outer", "Default / Overhangs", "Inner perimeter anchors the outer wall — much cleaner overhangs."],
        ["Order of walls: Outer/Inner", "Dimensional accuracy", "Tightest holes, threads, and cleanest outer wall finish."],
        ["Order of walls: Inner/Outer/Inner", "Surface quality", "Great middle ground — smoother outer walls while keeping decent overhangs."],
        ["Only one wall on top surfaces", "ON (flat text/logos)", "Dramatically sharper small lettering and icons on top faces."],
        ["Only one wall on first layer", "ON (face-down graphics)", "Crisper multicolor text printed face-down on the PEI plate."],
        ["Top surface pattern", "Monotonic Line / Concentric / Hilbert", "Monotonic = uniform; Concentric = round caps; Hilbert = textured matte hide."],
        ["Alternate extra wall", "ON for heavy loads", "Adds +1 wall every other layer to interlock shell and infill."],
      ],
      tip: pl
        ? "Jeśli na 0.12 mm zostawisz tylko 3 górne warstwy (3 × 0.12 = 0.36 mm), góra będzie dziurawa! Zawsze ustawiaj Top shell thickness ≥ 0.8 mm niezależnie od wysokości warstwy."
        : "At 0.12 mm layer height, 3 top layers is only 0.36 mm thick and will pillow! Always keep Top shell thickness >= 0.8 mm regardless of layer height.",
    },
    {
      id: "infill",
      cat: pl ? "🕸️ Wypełnienie (Infill)" : "🕸️ Infill Patterns",
      title: pl ? "🕸️ Wzory wypełnienia (Infill), gęstość i obciążenia" : "🕸️ Infill Patterns, Density & Load Guide",
      headers: pl ? ["Wzór / Parametr", "Gęstość", "Zastosowanie i pułapki"] : ["Pattern / Setting", "Density", "Best Use & Traps"],
      rows: pl ? [
        ["Gyroid", "15–25%", "Najlepszy wzór ogólny — izotropowy (mocny w każdej osi), dysza nigdy nie przecina linii."],
        ["Cross Hatch", "15–20%", "Cichy i szybki wzór bez kolizji dyszy — mniej wibracji stołu niż Gyroid na dużych modelach."],
        ["Adaptive Cubic", "15–25%", "Gęstsze przy ścianach i górze, rzadkie w środku — oszczędza filament w wielkich bryłach."],
        ["Cubic / Support Cubic", "15–30%", "Dobra sztywność 3D; Support Cubic zagęszcza się tylko pod górnymi powierzchniami."],
        ["Lightning", "10–25%", "TYLKO ozdoby i figurki — buduje drzewka tylko tam, gdzie trzeba podeprzeć sufit (minimalna waga)."],
        ["Rectilinear / Aligned Rectilinear", "10–100%", "Szybkie i bez kolizji (warstwy naprzemienne); Aligned świetnie znosi ściskanie w 1 osi."],
        ["3D Honeycomb", "20–35%", "Bardzo duża odporność na ściskanie i ładny efekt przy filamentach półprzezroczystych."],
        ["Grid / Triangles (UNIKAJ!)", "—", "Linie krzyżują się na tej samej warstwie — dysza uderza w skrzyżowania i zrywa wysokie wydruki!"],
        ["100% Infill vs 6–8 ścian", "40–60% + 6 ścian", "100% infill często powoduje nadlewki i wypaczenia — 6 ścian + 40% Gyroid bywa równie mocne."],
        ["Infill/wall overlap", "15–25%", "15% (domyślne) na ładny wygląd; 25% gdy ściana rozwarstwia się od wypełnienia."],
        ["Sparse infill combination", "WŁ. (opcjonalnie)", "Drukuje wypełnienie co 2 warstwy (np. 0.40 mm przy warstwie 0.20 mm) — przyspiesza duże modele."],
      ] : [
        ["Gyroid", "15–25%", "Best all-rounder — near-isotropic strength, zero nozzle crossing collisions."],
        ["Cross Hatch", "15–20%", "Quiet, fast, non-crossing — less bed vibration than Gyroid on large prints."],
        ["Adaptive Cubic", "15–25%", "Dense near shells/roofs, sparse deep inside — saves material on bulky parts."],
        ["Cubic / Support Cubic", "15–30%", "Solid 3D stiffness; Support Cubic concentrates density right under roofs."],
        ["Lightning", "10–25%", "Decor/figurines ONLY — grows branches only where needed to support top roofs."],
        ["Rectilinear / Aligned Rectilinear", "10–100%", "Fast and non-crossing (alternating layers); Aligned resists uniaxial compression."],
        ["3D Honeycomb", "20–35%", "High compressive strength and great visual look inside translucent filaments."],
        ["Grid / Triangles (AVOID!)", "—", "Lines cross on the same layer — nozzle hits bumps and knocks tall parts loose!"],
        ["100% Infill vs 6–8 Walls", "40–60% + 6 walls", "100% infill magnifies over-extrusion & warping — 6 walls + 40% Gyroid is safer."],
        ["Infill/wall overlap", "15–25%", "15% default for clean exterior; 25% if perimeter separates from infill."],
        ["Sparse infill combination", "ON (optional)", "Prints infill every 2 layers (e.g. 0.40 mm on 0.20 mm walls) to speed up big prints."],
      ],
      warn: pl
        ? "Domyślny profil wielu modeli z MakerWorld nadal ma ustawiony wzór Grid — zawsze przed cięciem przełącz go na Gyroid lub Cross Hatch!"
        : "Many uploaded MakerWorld profiles still default to Grid — always switch Sparse infill to Gyroid or Cross Hatch before slicing!",
    },
    {
      id: "supports",
      cat: pl ? "🌳 Podpory i Interfejs" : "🌳 Supports & Interface",
      title: pl ? "🌳 Podpory (Tree / Normal) i dwumateriałowy interfejs PLA ↔ PETG" : "🌳 Supports (Tree / Normal) & Multi-Material PLA ↔ PETG Interface",
      headers: pl ? ["Ustawienie podpór", "Zalecana wartość", "Jak uzyskać idealny spód"] : ["Support Setting", "Recommended", "How to Get Clean Undersides"],
      rows: pl ? [
        ["Type: Tree (auto) — Organic / Slim", "Figurki, łuki, obłe kształty", "Zużywa mniej filamentu, omija detal i łatwo się odłamuje."],
        ["Type: Tree (Strong / Hybrid)", "Ciężkie płaskie półki", "Hybrid stawia stabilne kolumny pod płaskimi nawisami i gałęzie pod łukami."],
        ["Type: Normal (Snug)", "Płaskie mosty i kieszenie", "Ciasno przylega do obrysu zwisu, nie rozlewa się po całym modelu."],
        ["On build plate only", "Zaznacz gdy możliwe", "Nie stawia podpór na ładnych górnych powierzchniach modelu (brak blizn!)."],
        ["Threshold angle", "25°–30° (nawis >60°)", "Bambu dobrze drukuje do ~55–60° bez podpór — nie dawaj 45°, bo narobisz zbędnych podpór."],
        ["Top Z distance (ten sam materiał)", "0.20–0.24 mm (1× warstwa)", "Przy 0.20 mm odchodzi lekko; 0.16 mm ładniejszy spód, ale trudniejsze odrywanie."],
        ["Top Z distance (PLA ↔ PETG!)", "0.00 mm", "PETG nie skleja się z PLA — zerowy dystans daje spód gładki jak ze stołu!"],
        ["Top interface layers", "2–3 warstwy (2 dla interfejsu)", "Tworzy gęstą „poduszkę” pod nawisem; dla PETG/PLA ustaw 2–3 warstwy."],
        ["Top interface spacing", "0.20–0.50 mm (0.00 dla PLA↔PETG)", "0.00 mm = pełna lita powierzchnia styku tylko przy innym materiale lub Support for PLA."],
        ["Support/object XY distance", "0.35–0.50 mm", "Chroni pionowe ścianki przed przyklejeniem się bocznym pnia podpory."],
        ["Support wall loops (Tree)", "2 ściany dla wysokich drzew", "Zapobiega łamaniu się wysokich, chudych gałęzi Tree Support w połowie druku."],
        ["Brim wokół podpór (Tree)", "Support brim 5 mm", "Wysokie gałęzie Tree często odklejają się od PEI bez własnego brima."],
      ] : [
        ["Type: Tree (auto) — Organic / Slim", "Figurines, curves, organic", "Uses less filament, routes around detail, and breaks away easily."],
        ["Type: Tree (Strong / Hybrid)", "Heavy flat shelves", "Hybrid puts rigid columns under flat areas and branches under curves."],
        ["Type: Normal (Snug)", "Flat ledges & pockets", "Hugs the overhang tightly without sprawling across the part."],
        ["On build plate only", "Enable when possible", "Avoids growing supports on top of finished model faces (zero scars!)."],
        ["Threshold angle", "25–30 deg (>60 deg overhang)", "Bambu printers handle ~55–60 deg cleanly — 45 deg spawns unnecessary supports."],
        ["Top Z distance (same material)", "0.20–0.24 mm (~1 layer)", "0.20 mm pops off cleanly; 0.16 mm looks nicer but sticks harder."],
        ["Top Z distance (PLA <-> PETG!)", "0.00 mm", "PETG does not bond to PLA — zero gap yields a near glass-smooth underside!"],
        ["Top interface layers", "2–3 layers (2 for interface)", "Builds a solid pillow under overhangs; use 2–3 for dissimilar interface."],
        ["Top interface spacing", "0.20–0.50 mm (0.00 for PLA<->PETG)", "0.00 mm solid skin ONLY with dissimilar interface or Bambu Support for PLA."],
        ["Support/object XY distance", "0.35–0.50 mm", "Prevents support trunks from fusing into nearby vertical walls."],
        ["Support wall loops (Tree)", "2 walls for tall trees", "Stops tall thin Tree branches from snapping mid-print."],
        ["Support brim (Tree)", "5 mm support brim", "Tall Tree trunks detach easily from PEI unless anchored by a brim."],
      ],
      warn: pl
        ? "Złota reguła interfejsu PLA ↔ PETG: zmieniaj materiał TYLKO dla „Support/raft interface” (nie dla całej podpory!) — zamiast 200 zmian koloru masz tylko 2–6 zmian i ułamek odpadu!"
        : "Golden rule for PLA <-> PETG supports: assign the dissimilar spool ONLY to 'Support/raft interface' (not the whole support base!) — 2–6 swaps instead of 200!",
    },
    {
      id: "purge",
      cat: pl ? "🎨 Purge (AMS)" : "🎨 Purge (AMS)",
      title: pl ? "🎨 Purge Volume / Flushing Volumes (AMS / AMS Lite bez marnowania)" : "🎨 Purge Volume / Flushing Volumes (Cut AMS / AMS Lite Waste)",
      headers: pl ? ["Przejście / Opcja", "Zalecana wartość", "Uwagi praktyczne"] : ["Transition / Option", "Recommended", "Practical Notes"],
      rows: pl ? [
        ["Flushing multiplier", "0.60–0.70", "Domyślne 1.0 bywa przesadzone — 0.65 oszczędza ok. 35% poopu."],
        ["Czarny → Biały / Żółty", "500–650 mm³", "Nie schodź poniżej 450 mm³, inaczej zostanie szary pasek."],
        ["Czerwony / Granat → Biały", "450–550 mm³", "Czerwony pigment mocno barwi jasne warstwy."],
        ["Średni kolor → Inny średni", "220–300 mm³", "Np. Niebieski ↔ Zielony, Szary ↔ Pomarańczowy."],
        ["Jasny → Czarny / Ciemny", "120–180 mm³", "Czarny natychmiast kryje jasny filament — tu oszczędzasz najwięcej."],
        ["PLA ↔ PETG (interfejs podpór!)", "750–800 mm³", "KRYTYCZNE! Śladowy PETG w PLA osłabia zgrzew i model pęka na tej warstwie!"],
        ["Flush into objects' infill", "WŁ. dla ciemnych", "Wyłącz dla białych/jasnych/transparentnych modeli (kolor przebija przez ściany)."],
        ["Flush into this object", "Model zrzutowy", "Wrzuć na stół klips/brelok/kostkę — zjada poop zamiast kosza."],
        ["Drukowanie wielu sztuk naraz", "Klonuj (Ctrl+K) na 1 stół", "10 breloków na stole generuje TYLE SAMO odpadu AMS co 1 brelok (10× mniej straty/szt.!)."],
        ["Long retraction when cut", "WŁ. (~18 mm)", "Cofa filament przed cięciem — zmniejsza ilość odpadów o ok. 20%."],
        ["Prime tower", "Zostaw WŁ. (szer. 20–35 mm)", "Stabilizuje ciśnienie dyszy przy zmianie koloru; zapobiega dziurom na początku ściany."],
        ["Print by Object (Sekwencyjnie)", "Kilka jednokolorowych modeli", "Drukuj osobne jednokolorowe obiekty po kolei na 1 stole — 0 zmian koloru między warstwami!"],
        ["AMS Lite — kartonowe szpule", "Adapter plastikowy na rant", "Goły karton pyli i ślizga się na rolkach AMS; nakładaj pierścienie lub taśmę izolacyjną."],
      ] : [
        ["Flushing multiplier", "0.60–0.70", "Default 1.0 is conservative — 0.65 typically saves ~35% purge waste."],
        ["Black -> White / Yellow", "500–650 mm3", "Avoid going below 450 mm3 or you will get gray banding."],
        ["Red / Navy -> White", "450–550 mm3", "Red pigment bleeds strongly into white layers."],
        ["Mid color -> Mid color", "220–300 mm3", "E.g. Blue <-> Green, Gray <-> Orange."],
        ["Light -> Black / Dark", "120–180 mm3", "Black covers light colors fast — biggest savings here."],
        ["PLA <-> PETG (support interface!)", "750–800 mm3", "CRITICAL! Trace PETG inside PLA destroys layer adhesion and causes delamination."],
        ["Flush into objects' infill", "ON for dark prints", "Keep OFF for white/light/translucent parts (bleeds through walls)."],
        ["Flush into this object", "Utility dump part", "Place a fidget/clip/organizer on the plate to absorb purge instead of trash."],
        ["Batch multiples on one plate", "Clone (Ctrl+K) on 1 plate", "10 keychains generate the EXACT SAME AMS poop as 1 keychain (10x less waste/unit!)."],
        ["Long retraction when cut", "ON (~18 mm)", "Pulls filament back before cutting — cuts AMS poop by ~20%."],
        ["Prime tower", "Keep ON (20–35 mm width)", "Re-stabilizes nozzle pressure after swaps; prevents voids on wall starts."],
        ["Print by Object (Sequential)", "Separate single-color parts", "Print different single-color parts one after another on 1 plate — zero mid-layer swaps!"],
        ["AMS Lite — Cardboard spools", "Printed rim adapter", "Bare cardboard sheds dust and slips on AMS rollers; fit rim rings or tape."],
      ],
      warn: pl
        ? "Przy użyciu PETG jako interfejsu podpory pod PLA (lub PLA pod PETG) ustaw Z-distance = 0.00 mm, Top interface layers = 2, Interface spacing = 0 mm oraz Flush PLA↔PETG = 800 mm³."
        : "When using PETG as support interface for PLA (or vice versa): set Top Z distance = 0.00 mm, Top interface layers = 2, Interface spacing = 0 mm, and PLA<->PETG flush = 800 mm3.",
    },
    {
      id: "adhesion",
      cat: pl ? "🛏️ Płyty PEI i 1. warstwa" : "🛏️ Plates & First Layer",
      title: pl ? "🛏️ Płyty robocze (PEI / Smooth / Cool / SuperTack), 1. warstwa i Warping" : "🛏️ Build Plates (PEI / Smooth / Cool / SuperTack), First Layer & Warping",
      headers: pl ? ["Płyta / Technika", "Temp. / Ustawienie", "Zasady praktyczne"] : ["Plate / Technique", "Temp / Setting", "Practical Rules"],
      rows: pl ? [
        ["Textured PEI (Złota/Czarna)", "PLA 55–65°C • PETG 70–80°C", "Najbardziej uniwersalna; nadaje drobną fakturę; po ostygnięciu model sam odskakuje."],
        ["Smooth PEI / High Temp Plate", "PLA 55–60°C • PETG 70°C + KLEJ!", "Lustrzany spód! Dla PETG i TPU ZAWSZE użyj cienkiej warstwy kleju (inaczej wyrwiesz powłokę PEI!)."],
        ["Bambu Cool Plate SuperTack", "PLA 45°C • PETG 70°C", "Ogromna przyczepność w niskiej temperaturze — oszczędza prąd i zapobiega warpingowi."],
        ["Mycie płyty PEI", "Ciepła woda + płyn do naczyń", "IPA (alkohol) tylko rozmazuje tłuszcz z palców — co 5–10 wydruków myj płynem i nie dotykaj powierzchni!"],
        ["Initial layer speed", "30–50 mm/s (infill 60–80)", "Wolniejsza 1. warstwa dramatycznie poprawia trzymanie drobnych napisów i małych nóżek."],
        ["Brim — Outer brim only", "5–8 mm, gap 0.10–0.15 mm", "Brim gap 0.12 mm trzyma narożnik, ale odchodzi ręką bez nożyka."],
        ["Mouse Ears (Uszy myszy)", "Brim type: Mouse ear (krążki)", "Dodaje małe okrągłe łatki TYLKO na ostrych rogach — zero czyszczenia prostych krawędzi!"],
        ["Elephant foot compensation", "0.10–0.15 mm", "Usuwa „stopę słonia” na 1. warstwie — kluczowe dla zębatek, gwintów i print-in-place."],
        ["Grzanie komory (ABS / ASA / PC)", "Stół 100°C przez 15–20 min przed startem", "Zanim ruszysz z ABS/ASA na P1S/X1C, rozgrzej komorę do ≥40–45°C (zero pęknięć między warstwami)."],
        ["Wyłączenie chłodzenia na starcie", "No cooling for first 1–3 layers", "PLA: 1 warstwa bez nawiewu; PETG/ABS: 3 warstwy bez nawiewu dla maksymalnej adhezji."],
      ] : [
        ["Textured PEI (Gold/Black)", "PLA 55–65C • PETG 70–80C", "Best everyday plate; matte bottom texture; prints self-release once cooled."],
        ["Smooth PEI / High Temp Plate", "PLA 55–60C • PETG 70C + GLUE!", "Mirror-smooth bottom! ALWAYS apply glue stick for PETG/TPU or it can rip PEI coating!"],
        ["Bambu Cool Plate SuperTack", "PLA 45C • PETG 70C", "Extreme low-temp grip — cuts warping and saves power."],
        ["Cleaning PEI plates", "Warm water + dish soap", "IPA merely smears finger oils — wash with plain dish soap every 5–10 prints and avoid touching!"],
        ["Initial layer speed", "30–50 mm/s (infill 60–80)", "Slowing first layer dramatically improves adhesion for tiny text and small feet."],
        ["Brim — Outer brim only", "5–8 mm, gap 0.10–0.15 mm", "0.12 mm brim-object gap holds corners down while peeling off cleanly by hand."],
        ["Mouse Ears", "Brim type: Mouse ear", "Places anchor discs ONLY on sharp corners — zero cleanup on straight edges!"],
        ["Elephant foot compensation", "0.10–0.15 mm", "Removes bottom flare on layer 1 — essential for gears, threads, and print-in-place."],
        ["Chamber preheat (ABS / ASA / PC)", "Bed 100C for 15–20 min pre-print", "Heat-soak P1S/X1C chamber to >=40–45C before printing ABS/ASA to stop warping."],
        ["No cooling on first layers", "1–3 layers fan OFF", "PLA: 1 layer fan OFF; PETG/ABS: 3 layers fan OFF for rock-solid bed bonding."],
      ],
      warn: pl
        ? "Nigdy nie odrywaj PETG ani TPU na gorąco z płyty Smooth PEI bez kleju w sztyfcie — potrafi oderwać płat powłoki razem z wydrukiem!"
        : "Never print PETG or TPU on bare Smooth PEI without glue stick as a release agent — it can bond permanently and tear the PEI sheet!",
    },
    {
      id: "speed",
      cat: pl ? "⚡ Prędkość i Chłodzenie" : "⚡ Speed & Cooling",
      title: pl ? "⚡ Prędkości, Max Volumetric Flow (mm³/s) i Wentylatory" : "⚡ Print Speed, Max Volumetric Flow (mm3/s) & Cooling Fans",
      headers: pl ? ["Parametr", "Zalecana wartość", "Wpływ na jakość i wytrzymałość"] : ["Setting", "Recommended", "Impact on Quality & Strength"],
      rows: pl ? [
        ["Max volumetric speed — PLA / PLA+", "21–24 mm³/s (HF: do 28)", "Limit fizyczny topienia w głowicy; powyżej tej wartości ściany matowieją i tracą zgrzew."],
        ["Max volumetric speed — PETG", "11–14 mm³/s (PETG HF: 18–21)", "Zwykły PETG nie lubi pośpiechu — za szybki przepływ = matowe smugi i słabe warstwy."],
        ["Max volumetric speed — Silk PLA", "8–12 mm³/s", "Jedwabisty połysk wymaga równomiernego, wolnego topienia."],
        ["Max volumetric speed — TPU 95A", "3.0–4.5 mm³/s", "Szybszy przepływ wygina miękki filament w ekstruderze i kończy się brakiem ekstruzji."],
        ["Max volumetric speed — ABS / ASA", "18–22 mm³/s", "Dobry przepływ, ale pamiętaj o zamkniętej, ciepłej komorze."],
        ["Outer wall speed (Wygląd)", "60–120 mm/s (Silk: 50 mm/s)", "Równa, wolniejsza ściana zewnętrzna = jednakowy połysk bez poziomych pasów (VFA/gloss bands)."],
        ["Outer wall acceleration", "3000–5000 mm/s²", "Niższe przyspieszenie na zewnętrznej ścianie redukuje ghosting/ringing bez dużej straty czasu."],
        ["Slow down for overhangs", "Zaznacz (10–50 mm/s)", "Automatycznie zwalnia na 50% / 75% / 100% zwisach — krytyczne dla ładnych łuków."],
        ["Aux Fan (P1S / X1C) — PUŁAPKA!", "0% dla PLA/PETG przy dużych bryłach", "Mocny nawiew boczny Aux Fan z lewej strony często podwija lewy narożnik dużych wydruków!"],
        ["Min layer time (Layer time)", "6–8 s (PLA) / 10–12 s (PETG)", "Zwalnia na cienkich iglicach i kominach, aby warstwa zdążyła zastygnąć przed następną."],
        ["Tryby prędkości drukarki", "Silent 50% / Standard 100% / Sport 124%", "Na Sport/Ludicrous podnieś temp. dyszy o +5–10°C, inaczej spadnie wytrzymałość międzywarstwowa!"],
      ] : [
        ["Max volumetric speed — PLA / PLA+", "21–24 mm3/s (HF: up to 28)", "Hotend melt ceiling; exceeding it causes matte weak layers and under-extrusion."],
        ["Max volumetric speed — PETG", "11–14 mm3/s (PETG HF: 18–21)", "Standard PETG dislikes high speed — too fast causes dull streaks and brittle layers."],
        ["Max volumetric speed — Silk PLA", "8–12 mm3/s", "Consistent glossy sheen requires slow, steady extrusion."],
        ["Max volumetric speed — TPU 95A", "3.0–4.5 mm3/s", "Going faster buckles soft TPU in the extruder gears."],
        ["Max volumetric speed — ABS / ASA", "18–22 mm3/s", "Flows well, provided the chamber is enclosed and preheated."],
        ["Outer wall speed (Finish)", "60–120 mm/s (Silk: 50 mm/s)", "Constant slower outer wall eliminates glossy/matte horizontal speed bands."],
        ["Outer wall acceleration", "3000–5000 mm/s2", "Lower outer-wall accel reduces ghosting/ringing with minimal time penalty."],
        ["Slow down for overhangs", "Enable (10–50 mm/s)", "Automatically slows down at 50%/75%/100% overhang zones."],
        ["Aux Fan (P1S / X1C) — TRAP!", "0% on large flat PLA/PETG", "Strong left-side Aux Fan blast frequently warps the left corner of big prints!"],
        ["Min layer time", "6–8 s (PLA) / 10–12 s (PETG)", "Slows down tall thin spires/chimneys so plastic solidifies before the next pass."],
        ["Printer Speed Modes", "Silent 50% / Standard 100% / Sport 124%", "Raise nozzle temp +5–10C if using Sport/Ludicrous or layer bonding drops sharply!"],
      ],
      tip: pl
        ? "Widzisz w podglądzie pociętego modelu nagłą zmianę koloru na zakładce „Speed” (np. tam gdzie kończy się dno pudełka)? To dokładnie tam pojawi się linia zmiany połysku (Benchys hull line) — wyrównaj Outer wall speed!"
        : "Spot a sudden color jump in Preview -> Speed (e.g. right where a box floor ends)? That is exactly where a gloss band (hull line) will appear — cap Outer wall speed to match!",
    },
    {
      id: "seams",
      cat: pl ? "✨ Szwy, Ironing i Mosty" : "✨ Seams, Ironing & Bridges",
      title: pl ? "✨ Szew (Scarf Seam), Prasowanie (Ironing), Fuzzy Skin i Mosty" : "✨ Scarf Seams, Ironing, Fuzzy Skin & Bridging",
      headers: pl ? ["Funkcja", "Sprawdzone parametry", "Efekt i zastosowanie"] : ["Feature", "Proven Settings", "Effect & Best Use"],
      rows: pl ? [
        ["Seam position: Aligned / Back", "Aligned (kanty) / Back (tył)", "Aligned chowa szew w najostrzejszym wewnętrznym narożniku modelu."],
        ["Scarf Joint Seam (Szew ukośny)", "Contour, Length 15–20 mm, Steps 10", "Płynnie zwęża początek i koniec pętli — niemal całkowicie usuwa szew na walcach i kulach!"],
        ["Seam Painting (klawisz P)", "Ręczna linia w cieniu", "Narysuj szew dokładnie tam, gdzie nie widać go z przodu (np. tył figurki/obudowy)."],
        ["Ironing — Type", "Top surfaces (lub Topmost only)", "Wygładza płaską górę rozgrzaną dyszą jak żelazkiem — efekt niemal wtryskowy."],
        ["Ironing — Speed / Flow / Spacing", "30–40 mm/s • Flow 10–15% • 0.10 mm", "Zbyt mały flow (<8%) = szorstkie rysy; zbyt duży (>20%) = nadlewki przy krawędziach."],
        ["Fuzzy Skin (Skóra strukturalna)", "Contour • Point dist 0.3 • Thick 0.2", "Nadaje chropowatą, matową fakturę przypominającą nylon PA-CF — świetnie maskuje warstwy!"],
        ["Fuzzy Skin — drobna matowa", "Point dist 0.15 • Thick 0.10", "Subtelna tekstura „odlewu proszkowego” na obudowach elektroniki."],
        ["Bridge flow & speed", "Flow 0.90–0.95 • Speed 35–50 mm/s", "Lekko napięta nitka + 100% Part Fan = czyste mosty bez zwisów nawet na 30–40 mm."],
        ["Thick bridges", "WYŁ. (dla dokładności) / WŁ. (wytrzymałość)", "Wyłączone daje cieńsze, gładsze mosty pod krótkie otwory."],
        ["Arch / Top Z-hop", "Auto / Slope (Spiral) 0.4 mm", "Spiralny Z-hop redukuje „pajęczynki” przy przeskokach nad detalem."],
      ] : [
        ["Seam position: Aligned / Back", "Aligned (corners) / Back", "Aligned tucks the seam neatly into the sharpest hidden corner."],
        ["Scarf Joint Seam", "Contour, Length 15–20 mm, Steps 10", "Ramps extrusion smoothly at loop start/end — nearly erases seams on cylinders!"],
        ["Seam Painting (Key P)", "Manual hidden line", "Draw exact seam path on the back/underside of figurines and cases."],
        ["Ironing — Type", "Top surfaces (or Topmost only)", "Glides hot nozzle across flat tops for a near injection-molded finish."],
        ["Ironing — Speed / Flow / Spacing", "30–40 mm/s • Flow 10–15% • 0.10 mm", "Too little flow (<8%) leaves scratches; too much (>20%) piles edges."],
        ["Fuzzy Skin (Grip texture)", "Contour • Point dist 0.3 • Thick 0.2", "Adds tactile matte texture like PA-CF — completely hides layer lines!"],
        ["Fuzzy Skin — Subtle matte", "Point dist 0.15 • Thick 0.10", "Fine powder-coated texture ideal for electronics enclosures."],
        ["Bridge flow & speed", "Flow 0.90–0.95 • Speed 35–50 mm/s", "Slight tension + 100% Part Fan = clean 30–40 mm bridges without sag."],
        ["Thick bridges", "OFF (clean) / ON (strong)", "OFF gives cleaner, less droopy bridges across short gaps."],
        ["Z-hop type", "Auto / Slope (Spiral) 0.4 mm", "Spiral/Slope Z-hop cuts wisps compared to straight vertical hops."],
      ],
      tip: pl
        ? "W przypadku Fuzzy Skin nigdy nie używaj trybu „All walls” na częściach z otworami pod śruby — tryb „Contour” teksturować będzie wyłącznie zewnętrzny obrys!"
        : "With Fuzzy Skin, avoid 'All walls' on parts with screw holes — 'Contour' applies texture strictly to the outside perimeter!",
    },
    {
      id: "calibration",
      cat: pl ? "🎯 Kalibracja" : "🎯 Calibration",
      title: pl ? "🎯 Kalibracja filamentu (PA / K-Factor, Flow Rate, Retrakcja)" : "🎯 Filament Calibration (PA / K-Factor, Flow Rate & Retraction)",
      headers: pl ? ["Test / Parametr", "Typowy zakres", "Jak odczytać i ustawić"] : ["Test / Parameter", "Typical Range", "How to Read & Tune"],
      rows: pl ? [
        ["Flow Dynamics (PA / K-Factor) — PLA", "K = 0.018–0.028", "Wybierz linię z najostrzejszym kątem i brakiem przerw/zgrubień przy zmianie prędkości."],
        ["Flow Dynamics (PA / K-Factor) — PETG", "K = 0.030–0.048", "PETG jest bardziej sprężysty niż PLA — wymaga wyższego współczynnika K."],
        ["Flow Dynamics (PA / K-Factor) — TPU", "K = 0.060–0.120 (lub wył.)", "Na miękkim TPU testuj metodą Pattern (nie Line) na małej prędkości."],
        ["Flow Ratio (Pass 1 → Pass 2)", "0.94–1.02 (PLA zwykle ~0.98)", "Wybierz najgładszy kafel w dotyku (bez szpar między liniami i bez chropowatych rantów)."],
        ["Wzór na nowy Flow Ratio", "Old × (100 + wartość) / 100", "Np. Old = 0.98 i najlepszy kafel = -2 → 0.98 × 0.98 = 0.960."],
        ["Temp Tower (Wieża temperatur)", "Co 5°C (np. 230 → 195°C)", "Wybierz najniższą temp. z czystymi mostami i mocnym zgrzewem (spróbuj złamać w rękach!)."],
        ["Retraction (Direct Drive Bambu)", "0.6–0.8 mm • 30–40 mm/s", "Direct drive NIE wymaga 4–6 mm retrakcji — za duża retrakcja zatyka heatbreak!"],
        ["Max Volumetric Flow Test", "Od 5 do 30 mm³/s", "Znajdź wysokość gdzie pojawia się mat/braki i odejmij 15% jako bezpieczny limit."],
        ["Input Shaping (Calibration menu)", "Po każdym przestawieniu drukarki", "Jeśli przeniesiesz drukarkę na inne biurko lub podłożysz matę — odpal kalibrację wibracji!"],
      ] : [
        ["Flow Dynamics (PA / K-Factor) — PLA", "K = 0.018–0.028", "Pick the line with the crispest corners and zero gaps/bulges at speed transitions."],
        ["Flow Dynamics (PA / K-Factor) — PETG", "K = 0.030–0.048", "PETG is more elastic than PLA — usually needs a higher K-factor."],
        ["Flow Dynamics (PA / K-Factor) — TPU", "K = 0.060–0.120 (or OFF)", "Use Pattern method at low speed for soft TPU."],
        ["Flow Ratio (Pass 1 -> Pass 2)", "0.94–1.02 (PLA ~0.98)", "Pick the smoothest tile to your fingernail (no gaps between lines, no rough ridges)."],
        ["New Flow Ratio formula", "Old * (100 + tile) / 100", "E.g. Old = 0.98 and best tile = -2 -> 0.98 * 0.98 = 0.960."],
        ["Temp Tower", "5C steps (e.g. 230 -> 195C)", "Pick the lowest temp with clean bridges AND strong layer bond (snap-test it!)."],
        ["Retraction (Bambu Direct Drive)", "0.6–0.8 mm • 30–40 mm/s", "Direct drive NEVER needs 4–6 mm retraction — excessive retraction causes heat-creep clogs!"],
        ["Max Volumetric Flow Test", "5 to 30 mm3/s sweep", "Find height where surface turns rough/gappy, then subtract 15% as your safe ceiling."],
        ["Input Shaping (Vibration Calib.)", "After moving printer", "Re-run vibration calibration whenever you move the printer or change feet/surface."],
      ],
      tip: pl
        ? "Zapisuj wykalibrowane Flow Ratio i K-Factor od razu w edycji szpuli w SpoolPilot — przy eksporcie do Bambu Studio/OrcaSlicer trafią automatycznie do Twoich profili!"
        : "Save calibrated Flow Ratio & K-Factor directly inside each spool in SpoolPilot — exporting to Bambu Studio/OrcaSlicer syncs them straight into your presets!",
    },
    {
      id: "checkboxes",
      cat: pl ? "☑️ Co zaznaczać" : "☑️ What to Check",
      title: pl ? "☑️ Kluczowe opcje i checkboxy Bambu Studio — co zaznaczać i kiedy" : "☑️ Key Bambu Studio Checkboxes — What to Enable & When",
      headers: pl ? ["Opcja w Bambu Studio", "Ustawienie", "Kiedy włączyć / wyłączyć"] : ["Bambu Studio Option", "Setting", "When to Enable / Avoid"],
      rows: pl ? [
        ["Precise wall", "Zaznacz", "Dla obudów elektroniki, mechanizmów, pasowań na wcisk i części ze śrubami."],
        ["Avoid crossing wall", "Zaznacz dla PETG/TPU", "Zmniejsza nitkowanie wewnątrz otworów i między słupkami (lekko wydłuża podróże)."],
        ["Reduce infill retraction", "Zaznacz (domyślne) / WYŁ. na PETG", "Wyłączenie na PETG pomaga, gdy dysza ciągnie nitki wewnątrz przezroczystego wydruku."],
        ["Detect thin walls", "Tylko w Classic (w Arachne zbędne)", "Ratuje cienkie ścianki w generatorze Classic, które inaczej znikają po pocięciu."],
        ["Detect overhang walls", "Zawsze WŁ.", "Pozwala slicerowi wykrywać zwisy i zwalniać nad nimi z pełnym chłodzeniem."],
        ["Ensure vertical shell thickness", "WŁ. (wył. tylko przy cienkich rurkach)", "Chroni przed dziurami na łagodnych pochyłych ściankach."],
        ["Arc fitting (G2/G3)", "WŁ.", "Zamienia setki krótkich odcinków na płynne łuki — mniejsze pliki i gładsze walce."],
        ["Reverse on odd", "WŁ. przy zwisach na łukach", "Odwraca kierunek co drugiej warstwy — zmniejsza podwijanie się łuków."],
        ["Flush into objects' infill", "WŁ. (ciemne) / WYŁ. (białe)", "Ukrywa część odpadów AMS w wypełnieniu bez marnowania na poop."],
        ["Auto-orient / Lay on Face", "Przed cięciem", "Zawsze sprawdzaj, czy najdłuższa płaska ściana leży w 100% na stole (zielona 1. warstwa)."],
        ["Make overhangs printable", "Dla modeli bez podpór", "Automatycznie zmienia geometrię zwisów w kąty drukowalne bez podpór (uwaga: zmienia kształt!)."],
        ["Spiral vase (Vase mode)", "1 ściana ciągła, 0% infill, 0 top", "Bezszwowe wazony i abażury — ustaw Outer wall width na 0.60–0.80 mm (nawet na dyszy 0.4!)."],
      ] : [
        ["Precise wall", "Enable", "Electronics enclosures, snap-fits, gears, and tight tolerances."],
        ["Avoid crossing wall", "Enable for PETG/TPU", "Cuts stringing across holes and posts (adds slight travel time)."],
        ["Reduce infill retraction", "ON default / OFF for clear PETG", "Turning OFF reduces internal wisps on translucent PETG parts."],
        ["Detect thin walls", "Classic only (redundant in Arachne)", "Rescues thin features that otherwise disappear in Classic wall mode."],
        ["Detect overhang walls", "Keep ON", "Lets the slicer identify overhangs and apply cooling/slowdown."],
        ["Ensure vertical shell thickness", "ON (OFF only on hollow shells)", "Prevents gaps on shallow sloped walls."],
        ["Arc fitting (G2/G3)", "ON", "Converts segmented circles into true arcs — smoother cylinders and smaller G-code."],
        ["Reverse on odd", "ON for curved overhangs", "Alternates loop direction every layer to reduce overhang curling."],
        ["Flush into objects' infill", "ON (dark) / OFF (white)", "Hides AMS purge inside infill instead of tossing it into the poop chute."],
        ["Auto-orient / Lay on Face", "Before slicing", "Verify the base sits 100% flat on the plate (solid green first layer in preview)."],
        ["Make overhangs printable", "Support-free parts", "Modifies steep overhangs into self-supporting chamfers (alters geometry!)."],
        ["Spiral vase (Vase mode)", "1 continuous wall, 0% infill, 0 top", "Seamless vases/lampshades — push Outer wall width to 0.60–0.80 mm even on a 0.4 nozzle!"],
      ],
      tip: pl
        ? "W trybie Spiral Vase na zwykłej dyszy 0.4 mm możesz spokojnie ustawić szerokość ściany na 0.65–0.75 mm — wazon będzie sztywny i wodoszczelny przy druku 1 ciągłą linią!"
        : "In Spiral Vase mode on a standard 0.4 mm nozzle, you can safely push wall width to 0.65–0.75 mm — making vases rigid and watertight in one continuous spiral!",
    },
    {
      id: "materials",
      cat: pl ? "🌡️ Materiały" : "🌡️ Materials",
      title: pl ? "🌡️ Materiały: Temperatury, Komora, Suszenie, Dysze i AMS" : "🌡️ Materials: Temps, Chamber, Drying, Nozzles & AMS Safety",
      headers: pl ? ["Materiał", "Dysza / Stół (PEI)", "Komora / Chłodz. / Dysza", "Suszenie", "AMS?"] : ["Material", "Nozzle / Bed (PEI)", "Chamber / Fan / Nozzle", "Drying", "AMS?"],
      rows: pl ? [
        ["PLA / PLA+", "210–220°C / 55–60°C", "Otwarte drzwi • Fan 100% • Stal/Hart.", "50°C / 4–6 h", "✅ Tak"],
        ["PLA Matte / Silk", "215–225°C / 55–60°C", "Zewn. 50–80 mm/s (Silk) • Fan 100%", "50°C / 4–6 h", "✅ Tak"],
        ["PLA-CF / Glow / Wood", "215–230°C / 55–60°C", "DYSZA HARTOWANA! (0.4/0.6 mm)", "50–55°C / 6 h", "⚠️ Ściera podajnik"],
        ["PETG / PETG HF", "235–255°C / 70–80°C", "Półotwarte • Fan 30–50%", "65°C / 6–8 h", "✅ Tak"],
        ["PCTG", "250–265°C / 75–85°C", "Półotwarte • Fan 20–40% • Wysoka udarność", "65°C / 6–8 h", "✅ Tak"],
        ["ABS / ASA", "260–275°C / 95–105°C", "ZAMKNIĘTA + preheat! • Fan 10–30%", "75–80°C / 6–8 h", "✅ Tak (suchy)"],
        ["TPU 95A / 85A", "220–235°C / 35–45°C", "Otwarte • Max vol ~3.5 mm³/s", "55°C / 6–8 h", "⛔ NIE! (External)"],
        ["Bambu TPU for AMS (68D)", "220–240°C / 35–45°C", "Twardszy TPU zaprojektowany pod AMS", "60°C / 6–8 h", "✅ Tak"],
        ["PC (Poliwęglan)", "270–290°C / 100–110°C", "ZAMKNIĘTA ≥50°C • Klej na PEI!", "80°C / 8–12 h", "✅ Tak (suchy)"],
        ["PA / PA-CF / PAHT-CF", "270–300°C / 80–100°C", "DYSZA HARTOWANA 0.6! • Zamknięta", "80–85°C / 8–12 h", "⚠️ PAHT/CF ściera rurki"],
        ["PVA / Support for PLA", "190–220°C / 50–60°C", "Tylko interfejs! Bardzo higroskopijny", "50–55°C / 6–8 h", "✅ Tak (w suchym AMS)"],
      ] : [
        ["PLA / PLA+", "210–220C / 55–60C", "Door open • Fan 100% • Any nozzle", "50C / 4–6 h", "✅ Yes"],
        ["PLA Matte / Silk", "215–225C / 55–60C", "Outer wall 50–80 mm/s (Silk) • Fan 100%", "50C / 4–6 h", "✅ Yes"],
        ["PLA-CF / Glow / Wood", "215–230C / 55–60C", "HARDENED NOZZLE! (0.4/0.6 mm)", "50–55C / 6 h", "⚠️ Abrasive to feeder"],
        ["PETG / PETG HF", "235–255C / 70–80C", "Vented • Fan 30–50%", "65C / 6–8 h", "✅ Yes"],
        ["PCTG", "250–265C / 75–85C", "Vented • Fan 20–40% • High impact", "65C / 6–8 h", "✅ Yes"],
        ["ABS / ASA", "260–275C / 95–105C", "ENCLOSED + preheat! • Fan 10–30%", "75–80C / 6–8 h", "✅ Yes (dry)"],
        ["TPU 95A / 85A", "220–235C / 35–45C", "Open • Max vol ~3.5 mm3/s", "55C / 6–8 h", "⛔ NO! (External)"],
        ["Bambu TPU for AMS (68D)", "220–240C / 35–45C", "Stiffer TPU engineered for AMS", "60C / 6–8 h", "✅ Yes"],
        ["PC (Polycarbonate)", "270–290C / 100–110C", "ENCLOSED >=50C • Glue on PEI!", "80C / 8–12 h", "✅ Yes (dry)"],
        ["PA / PA-CF / PAHT-CF", "270–300C / 80–100C", "HARDENED 0.6 NOZZLE! • Enclosed", "80–85C / 8–12 h", "⚠️ Abrasive to PTFE"],
        ["PVA / Support for PLA", "190–220C / 50–60C", "Interface only! Highly hygroscopic", "50–55C / 6–8 h", "✅ Yes (dry AMS)"],
      ],
      warn: pl
        ? "Filamenty Glow-in-the-dark, CF i GF błyskawicznie wycierają zwykłą dyszę ze stali nierdzewnej (A1/P1P/P1S) — używaj wyłącznie dyszy z hartowanej stali i ekstrudera hartowanego!"
        : "Glow-in-the-dark, CF, and GF filaments rapidly grind out stainless steel nozzles — always use a hardened steel nozzle and hardened extruder gears!",
    },
    {
      id: "tolerances",
      cat: pl ? "📏 Tolerancje i Śruby" : "📏 Tolerances & Hardware",
      title: pl ? "📏 Tolerancje CAD, śruby M2–M5, wkładki termiczne i magnesy" : "📏 CAD Clearances, M2–M5 Screws, Heat-Set Inserts & Magnets",
      headers: pl ? ["Zastosowanie", "Luz / Średnica", "Wskazówka do slicera / CAD"] : ["Application", "Clearance / Dia.", "Slicer / CAD Tip"],
      rows: pl ? [
        ["Pasowanie na wcisk (Press fit)", "0.10–0.15 mm / str.", "Włącz Precise wall + Outer/Inner."],
        ["Pasowanie suwliwe / wieczko", "0.20–0.25 mm / str.", "Komfortowe składanie ręką bez szlifowania."],
        ["Luźny zawias / Print-in-place", "0.30–0.40 mm", "Warstwa 0.16–0.20 mm, Elephant foot comp. 0.15 mm."],
        ["Śruba M2 / M3 / M4 / M5 (przelot)", "2.3 / 3.3 / 4.3 / 5.4 mm", "Otwory pionowe zawsze lekko się kurczą w FDM."],
        ["Śruba samogwintująca w plastiku", "M3 → 2.75 mm • M4 → 3.65 mm", "Min. 4 Wall loops; wkręcaj powoli bez przegrzewania gwintu."],
        ["Wkładki termiczne (CNC Kitchen/Voron)", "M3: 4.0 • M4: 5.3 • M5: 6.4 mm", "Min. 4–5 Wall loops! Głębokość otworu = długość wkładki + 1.5 mm."],
        ["Magnesy neodymowe (wcisk/klej)", "6×2 → Ø6.15 • 8×3 → Ø8.15 mm", "Głębokość +0.2 mm; dodaj pauzę (Pause at layer) dla ukrytych magnesów!"],
        ["Łożysko 608 (Ø22×7 mm)", "Gniazdo Ø22.20 mm", "Wydrukuj mały test-pierścień przed drukiem całej obudowy."],
        ["X-Y hole compensation", "+0.08 do +0.12 mm", "Powiększa TYLKO otwory (promień) bez zmiany wymiaru zewnętrznego."],
        ["X-Y contour compensation", "-0.05 do +0.05 mm", "Koryguje wymiar zewnętrzny części (np. gdy pokrywa jest minimalnie za ciasna)."],
      ] : [
        ["Press fit (tight)", "0.10–0.15 mm / side", "Enable Precise wall + Outer/Inner wall order."],
        ["Sliding fit / snap lids", "0.20–0.25 mm / side", "Smooth hand assembly without sanding."],
        ["Print-in-place hinges/bearings", "0.30–0.40 mm", "0.16–0.20 mm layer height, Elephant foot comp. 0.15 mm."],
        ["M2 / M3 / M4 / M5 clearance", "2.3 / 3.3 / 4.3 / 5.4 mm", "Vertical holes always shrink slightly in FDM."],
        ["Self-tapping into plastic", "M3 -> 2.75 mm • M4 -> 3.65 mm", "Use 4+ Wall loops; drive screws slowly to avoid stripping."],
        ["Heat-set inserts (Voron/CNC)", "M3: 4.0 • M4: 5.3 • M5: 6.4 mm", "4–5 Wall loops min! Hole depth = insert length + 1.5 mm."],
        ["Neodymium magnets", "6x2 -> 6.15 • 8x3 -> 8.15 mm", "Depth +0.2 mm; use Pause at Layer in Preview to embed magnets inside!"],
        ["608 Bearing (22x7 mm)", "Pocket 22.20 mm", "Print a quick 2-minute test ring before committing to a large housing."],
        ["X-Y hole compensation", "+0.08 to +0.12 mm", "Widens holes ONLY (radially) without changing outer dimensions."],
        ["X-Y contour compensation", "-0.05 to +0.05 mm", "Fine-tunes outer shell size when mating parts are slightly tight."],
      ],
      tip: pl
        ? "Chcesz wtopić magnes lub nakrętkę w środku wydruku? W podglądzie (Preview) najedź suwakiem na warstwę zamykającą kieszeń → PPM na suwak → „Add Pause”. (Uwaga: dysza stalowa może przyciągnąć magnes — daj kroplę kleju CA!)"
        : "Embedding magnets or nuts mid-print? In Preview, drag the layer slider to the roof layer above the pocket -> right-click slider -> 'Add Pause'. (Tip: steel nozzles attract magnets — add a drop of superglue!)",
    },
    {
      id: "mechanics",
      cat: pl ? "⚙️ Konstrukcja FDM" : "⚙️ Functional Design",
      title: pl ? "⚙️ Orientacja modelu, anizotropia i projektowanie mocnych części" : "⚙️ Part Orientation, Anisotropy & Functional FDM Design",
      headers: pl ? ["Zasada inżynierska", "Jak zastosować", "Dlaczego to działa"] : ["Engineering Rule", "How to Apply", "Why It Works"],
      rows: pl ? [
        ["Anizotropia (kierunek warstw)", "Kładź obciążenie WZDŁUŻ warstw", "Wydruk jest ~2–3× słabszy na rozrywanie w osi Z (między warstwami) niż w osi X/Y."],
        ["Haki, klipsy i uchwyty L", "Drukuj NA BOKU (nie na stojąco!)", "Kształt litery L drukowany na boku ma ciągłe nitki na zgięciu — nie pęknie przy obciążeniu."],
        ["Orientacja pod kątem 45°", "Obróć smukłe osie o 45°", "Rozkłada naprężenia zginające i ścinające między płaszczyznami warstw."],
        ["Faza 45° zamiast zaokrąglenia na dole", "Chamfer 45° na krawędzi stołu", "Fillet (łuk) na dole zaczyna się od 80° zwisu i brzydko się podwija — faza 45° wychodzi idealnie!"],
        ["Otwory poziome (łezka / teardrop)", "Kształt kropli / diamentu", "Góra okrągłego otworu poziomego zwisa — wierzchołek 45° drukuje się bez podpór i bez jajka."],
        ["Mostek ofiarny (Sacrificial bridge)", "1 warstwa (0.20 mm) w pogłębieniu", "Zamyka otwór pod łeb śruby w powietrzu, tworząc czysty mostek — po druku przebijasz go wiertłem!"],
        ["Modifier Mesh (Lokalne wzmocnienie)", "PPM na model → Add Modifier", "Dodaj cylinder wokół otworu na śrubę z 6 ścianami / 60% infill bez marnowania filamentu w reszcie modelu!"],
        ["Cięcie dużych modeli (klawisz C)", "Cut + Connectors (Dowel / Plug)", "Bambu Studio samo robi kołki i gniazda z zadanym luzem 0.15–0.20 mm do łatwego klejenia."],
      ] : [
        ["Anisotropy (layer direction)", "Align load ALONG layers", "FDM parts are ~2–3x weaker in Z tension (between layers) than along X/Y."],
        ["Hooks, clips & L-brackets", "Print ON THEIR SIDE", "An L-bracket printed flat on its side runs continuous filaments around the bend."],
        ["45-degree tilt trick", "Rotate slender shafts 45 deg", "Distributes bending and shear loads across layer planes."],
        ["45-deg Chamfer over bottom Fillet", "Use chamfer on bed edge", "Bottom fillets start as steep ~80 deg overhangs and curl — 45 deg chamfers print crisply!"],
        ["Horizontal holes (Teardrop)", "Teardrop / diamond top", "Circular horizontal holes sag at the crown — a 45 deg peak prints cleanly support-free."],
        ["Sacrificial bridge (Counterbores)", "1-layer (0.20 mm) membrane", "Turns a floating circular overhang into a clean straight bridge — poke through after printing!"],
        ["Modifier Mesh (Local strength)", "Right-click part -> Add Modifier", "Put 6 walls / 60% infill ONLY around bolt holes without wasting filament elsewhere!"],
        ["Splitting big parts (Key C)", "Cut + Connectors (Dowel / Plug)", "Bambu Studio auto-generates alignment pins/sockets with 0.15–0.20 mm tolerance."],
      ],
      tip: pl
        ? "Modifier Mesh to najpotężniejsza ukryta funkcja Bambu Studio: PPM na model → Add Modifier → ustawiasz inne ściany, gęstość, brak Fuzzy Skin przy otworach albo inny wzór tylko w wybranym fragmencie!"
        : "Modifier Meshes are Bambu Studio's superpower: right-click model -> Add Modifier -> override walls, infill, or disable Fuzzy Skin strictly around screw holes!",
    },
    {
      id: "troubleshoot",
      cat: pl ? "🛠️ Diagnostyka" : "🛠️ Troubleshooting",
      title: pl ? "🛠️ Diagnostyka błędów druku — Objaw → Przyczyna → Naprawa" : "🛠️ Troubleshooting — Symptom -> Root Cause -> Exact Fix",
      headers: pl ? ["Objaw na wydruku", "Najczęstsza przyczyna", "Co zmienić"] : ["Print Symptom", "Most Likely Cause", "Exact Fix"],
      rows: pl ? [
        ["Podwijają się rogi (Warping)", "Tłusta płyta PEI lub Aux Fan", "Umyj PEI płynem do naczyń, Aux Fan = 0% (PLA/PETG), dodaj Mouse Ears / Brim, +5°C stół."],
        ["Nitkowanie / Pajęczyny (Stringing)", "Wilgotny filament / wysoka temp.", "Wysusz szpulę (zwłaszcza PETG/TPU!), włącz Avoid crossing wall, -5–10°C dysza."],
        ["Brudny pas po zmianie koloru", "Za mały Purge Volume", "Podnieś Flushing volume dla pary o +150 mm³ i mnożnik ≥ 0.75 (ciemny → biały)."],
        ["Model pęka przy warstwie podpór", "Mieszanie PLA i PETG", "Ustaw płukanie PLA↔PETG na 800 mm³ — nawet 1% domieszki całkowicie niszczy spoinę."],
        ["Stukanie dyszy / zerwany wydruk", "Wypełnienie Grid", "Zmień Sparse infill z Grid na Gyroid lub Cross Hatch."],
        ["Brzydkie zwisy (Overhangs)", "Za wysoka warstwa / mało chłodzenia", "Warstwa 0.12–0.16 mm, Inner/Outer, włącz Slow down for overhangs, Fan 100%."],
        ["Dziurki / bąble na górze (Pillowing)", "Za mało warstw górnych / słabe chłodz.", "Zwiększ Top shell layers do 5 (≥0.9 mm) i gęstość infill ≥15%."],
        ["Prążki na ściankach (VFA / Ghosting)", "Rezonans prędkości lub luźne paski", "Zmień Outer wall speed (np. z 60 na 120 lub 180 mm/s) i puść kalibrację Input Shaping."],
        ["Pozioma linia zmiany połysku", "Nagły skok prędkości warstwy", "Wyrównaj Outer wall speed lub ustaw stały wolniejszy profil ściany zewnętrznej."],
        ["Heat creep / Zatkana dysza na PLA", "Zamknięta gorąca komora (P1S/X1C)", "Dla PLA ZAWSZE uchyl drzwi lub zdejmij górną szybę — temp. komory <38°C!"],
        ["Niedolane ścianki / kruchy wydruk", "Przekroczony Max Volumetric Flow", "Obniż Max volumetric speed o 20% lub podnieś temp. dyszy o +5–10°C."],
        ["„Blob of death” (kula plastiku)", "Odklejony wydruk przykleił się do dyszy", "Umyj PEI, obserwuj 1. warstwę i włącz Strażnika AI + Auto-Pauzę w SpoolPilot!"],
      ] : [
        ["Corners lifting (Warping)", "Oily PEI plate or Aux Fan", "Wash PEI with dish soap, Aux Fan = 0% (PLA/PETG), add Mouse Ears / Brim, +5C bed."],
        ["Stringing / wisps", "Wet filament or too hot", "Dry the spool (especially PETG/TPU!), enable Avoid crossing wall, lower nozzle 5–10C."],
        ["Color bleed after AMS swap", "Purge volume too low", "Increase that pair's Flushing volume by +150 mm3 and multiplier >= 0.75 (dark -> white)."],
        ["Part snaps at support layer", "PLA/PETG cross-contamination", "Set PLA<->PETG flush to 800 mm3 — even trace mixing breaks layer bonds."],
        ["Nozzle scraping / knocked part", "Grid infill collisions", "Switch Sparse infill from Grid to Gyroid or Cross Hatch."],
        ["Droopy overhangs", "Thick layers / low cooling", "Drop layer height to 0.12–0.16 mm, Inner/Outer walls, Slow down for overhangs, Fan 100%."],
        ["Pinholes / bumps on top (Pillowing)", "Too few top layers / low infill", "Raise Top shell layers to 5 (>=0.9 mm) and infill >=15%."],
        ["Vertical ripples (VFA / Ghosting)", "Speed resonance or belt tension", "Change Outer wall speed (e.g. 60 -> 120 or 180 mm/s) and run Input Shaping calibration."],
        ["Horizontal gloss change band", "Abrupt layer speed transition", "Cap Outer wall speed so print speed stays uniform across floor-to-wall transitions."],
        ["Heat creep / PLA clog", "Closed hot chamber (P1S/X1C)", "ALWAYS crack the door or top glass for PLA — keep chamber below 38C!"],
        ["Under-extrusion / brittle walls", "Exceeded Max Volumetric Flow", "Lower Max volumetric speed by 20% or raise nozzle temp +5–10C."],
        ["Blob of death on hotend", "Detached print stuck to nozzle", "Wash PEI, check layer 1, and keep SpoolPilot AI Guard + Auto-Pause enabled!"],
      ],
    },
    {
      id: "shortcuts",
      cat: pl ? "⌨️ Skróty i Triki" : "⌨️ Shortcuts & Tricks",
      title: pl ? "⌨️ Skróty klawiszowe i triki myszą Bambu Studio / OrcaSlicer" : "⌨️ Bambu Studio / OrcaSlicer Keyboard Shortcuts & Mouse Tricks",
      headers: pl ? ["Skrót / Gest", "Akcja", "Kiedy przyspiesza pracę"] : ["Shortcut / Action", "Function", "How It Speeds Up Workflow"],
      rows: pl ? [
        ["F", "Lay on Face", "Klikasz dowolną ściankę modelu, a slicer kładzie ją idealnie płasko na stole."],
        ["M / R / S", "Move / Rotate / Scale", "Błyskawiczne przesuwanie, obrót i skalowanie bez szukania ikon."],
        ["C", "Cut (Cięcie + kołki)", "Przecięcie dużego modelu na 2 części z automatycznymi kołkami łączącymi."],
        ["N", "Color Painting", "Malowanie kolorów AMS (Smart Fill / Height Range / Brush / Sphere)."],
        ["L", "Support Painting", "Wymuszanie podpór (LPM) i blokowanie podpór (PPM) pędzlem."],
        ["P", "Seam Painting", "Ręczne rysowanie linii szwu (LPM) lub zakazywanie szwu na froncie (PPM)."],
        ["A / Shift+A", "Auto-Arrange (wszystkie / aktywny stół)", "Automatyczne upakowanie obiektów na stołach roboczych."],
        ["Ctrl+K / Ctrl+G", "Clone / Slice Plate", "Szybkie powielenie wielu sztuk i pocięcie aktywnego stołu."],
        ["Ctrl+1..6", "Widoki kamery (Top/Front/Side/Iso)", "Błyskawiczne sprawdzenie równości podstawy i zwisów z boku."],
        ["U", "Measure Tool (Miarka)", "Pomiar odległości między ściankami i średnicy otworów wprost w slicerze!"],
        ["G", "Assembly View (Składanie)", "Łączenie wieloczęściowych modeli dokładnie ścianka do ścianki."],
        ["Ctrl+Shift+V (na suwaku Preview)", "Color Change / Pause at Layer", "PPM na plusie suwaka warstw pozwala dodać zmianę koloru bez malowania lub pauzę na magnesy."],
        ["Spacja (na obiekcie)", "Szybki podgląd / fokus kamery", "Centruje kamerę na wybranym modelu (klawisz Z zbliża zaznaczony obiekt)."],
      ] : [
        ["F", "Lay on Face", "Click any flat face to snap it perfectly flat onto the build plate."],
        ["M / R / S", "Move / Rotate / Scale", "Instant transform tools without hunting the toolbar."],
        ["C", "Cut (with connectors)", "Split oversized parts with built-in alignment dowels/plugs."],
        ["N", "Color Painting", "AMS multicolor painting (Smart Fill / Height Range / Brush / Sphere)."],
        ["L", "Support Painting", "Force supports (LMB) or block supports (RMB) selectively."],
        ["P", "Seam Painting", "Paint exact seam placement (LMB) or block front-face seams (RMB)."],
        ["A / Shift+A", "Auto-Arrange (all / active plate)", "Automatically pack objects efficiently across build plates."],
        ["Ctrl+K / Ctrl+G", "Clone / Slice Plate", "Duplicate batches quickly and slice the active plate."],
        ["Ctrl+1..6", "Camera Views (Top/Front/Side/Iso)", "Quickly inspect base flatness and overhang angles."],
        ["U", "Measure Tool", "Measure hole diameters and clearances right inside the slicer!"],
        ["G", "Assembly View", "Snap multi-part assemblies face-to-face accurately."],
        ["Right-click Preview Slider", "Color Change / Pause at Layer", "Insert layer-height color swaps (without painting) or pauses for embedded magnets/nuts."],
        ["Z (with object selected)", "Zoom to Object", "Centers and zooms the camera directly onto the selected part."],
      ],
    },
    {
      id: "presets_recipes",
      cat: pl ? "🎯 Gotowe przepisy" : "🎯 Settings Recipes",
      title: pl ? "🎯 Gotowe przepisy ustawień Bambu Studio (Cel → Dokładne parametry)" : "🎯 Ready-to-Use Bambu Studio Settings Recipes (Goal → Exact Values)",
      headers: pl ? ["Cel wydruku", "Kluczowe ustawienia", "Dlaczego to działa"] : ["Print Goal", "Exact Parameters", "Why It Works"],
      rows: pl ? [
        ["Figurka / detal (0.4 mm)", "0.08–0.12 mm • Arachne • 3 walls • Outer/Inner • 15% Gyroid", "Arachne zachowuje cienkie rysy twarzy, Outer/Inner daje równą fakturę bez artefaktów."],
        ["Figurka ultra-detal (0.2 mm)", "0.06–0.08 mm • Outer wall 40–60 mm/s • Tree Slim • Brim 5 mm", "Jakość zbliżona do żywicy SLA na A1/P1/X1 bez zapachu żywicy!"],
        ["Część techniczna / uchwyt", "0.20 mm • 5–6 walls • 25–35% Gyroid/Cross Hatch • Inner/Outer", "Wytrzymałość dają ściany (walls), NIE 100% infill. 5 ścian bije 80% wypełnienia."],
        ["Szybki prototyp / test pasowania", "0.28 mm • 2 walls • 10% Lightning/Gyroid • 0.45–0.50 mm line width", "Drukuje ~2× szybciej przy minimalnym zużyciu filamentu — idealny do testu wymiarów."],
        ["Wielokolor AMS (Eko / mało poopu)", "Flushing mult. 0.65 • Flush into infill ON • Clone 4–8× na stole • Long retraction when cut", "Oszczędza 40–75% odpadu! 8 breloków generuje tyle samo poopu co 1 brelok."],
        ["Wodoszczelny wazon / doniczka", "0.16 mm • 4 walls (lub 0.6 mm dysza × 2 walls) • Flow +3% • Seam Random/Scarf", "Szersza linia (0.55–0.65 mm) + lekki nadmiar flow zamyka mikropory między ścieżkami."],
        ["Idealne podpory PLA + PETG", "Support Interface = PETG (do PLA) • Top Z = 0.0 mm • Interface spacing = 0 • Flush 800 mm³", "PLA i PETG się nie kleją — spód nad podporą jest gładki jak ze stołu!"],
        ["Druk nocny cichy (<45 dB)", "Silent Mode (50%) • Accel Outer 2500 • Aux Fan 0% • Chamber Fan 40%", "Eliminuje gwizd wentylatorów i rezonans stołu w nocy bez spadku jakości."],
        ["Elastyczne TPU 95A (bez AMS)", "External spool • Max Vol. Speed 3.5 mm³/s • Retraction 0.4 mm • Avoid crossing wall ON", "Stałe powolne ciśnienie eliminuje zacięcia i nitkowanie w ekstruderze."],
        ["HueForge / Litofan", "0.08 mm (1st layer 0.16) • 100% Rectilinear (Aligned) • Classic wall • Color change po warstwie", "Pełne 100% wypełnienie zapewnia powtarzalną przepuszczalność światła (TD)."],
      ] : [
        ["Miniature / detail (0.4 mm)", "0.08–0.12 mm • Arachne • 3 walls • Outer/Inner • 15% Gyroid", "Arachne preserves tiny features while Outer/Inner delivers ultra-clean outer walls."],
        ["Ultra-detail miniature (0.2 mm)", "0.06–0.08 mm • Outer wall 40–60 mm/s • Tree Slim • 5 mm Brim", "Near-resin detail on A1/P1/X1 with zero toxic resin cleanup."],
        ["Strong mechanical part", "0.20 mm • 5–6 walls • 25–35% Gyroid/Cross Hatch • Inner/Outer", "Strength comes from wall loops, NOT 100% infill. 5 walls beats 80% infill."],
        ["Fast draft / fit test", "0.28 mm • 2 walls • 10% Lightning/Gyroid • 0.45–0.50 mm line width", "Prints ~2x faster using minimal filament — ideal for checking tolerances."],
        ["AMS Multicolor (Eco / low poop)", "Flushing mult. 0.65 • Flush into infill ON • Clone 4–8x • Long retraction when cut", "Cuts purge waste by 40–75%! 8 keychains create the same purge as 1."],
        ["Watertight vase / planter", "0.16 mm • 4 walls (or 0.6 mm nozzle × 2 walls) • Flow +3% • Scarf seam", "Wider extrusions + slight over-extrusion seal microscopic interlayer pinholes."],
        ["Glass-smooth PLA+PETG supports", "Support Interface = PETG (for PLA) • Top Z = 0.0 mm • Spacing 0 • Flush 800 mm³", "PLA & PETG do not bond — undersides peel off looking like the build plate."],
        ["Quiet night print (<45 dB)", "Silent Mode (50%) • Outer Accel 2500 • Aux Fan 0% • Chamber Fan 40%", "Removes fan whine and vibration rumble at night with even cleaner walls."],
        ["Flexible TPU 95A (no AMS)", "External spool • Max Vol. Speed 3.5 mm³/s • Retraction 0.4 mm • Avoid crossing wall ON", "Low constant volumetric pressure prevents jams and stringing."],
        ["HueForge / Lithophane", "0.08 mm (1st layer 0.16) • 100% Rectilinear • Classic wall • Layer color changes", "Solid 100% fill guarantees predictable light Transmission Distance (TD)."],
      ],
      tip: pl
        ? "Zapisuj swoje sprawdzone przepisy jako własne Process Presets w Bambu Studio (np. '0.20 Strong 5W', '0.12 Clean Scarf') — oszczędza to masę klikania przy każdym projekcie!"
        : "Save your favorite recipes as custom Process Presets in Bambu Studio (e.g. '0.20 Strong 5W', '0.12 Clean Scarf') so they are always one click away!",
    },
    {
      id: "nozzles",
      cat: pl ? "🔩 Dysze 0.2–0.8" : "🔩 Nozzles 0.2–0.8",
      title: pl ? "🔩 Poradnik dysz Bambu (0.2 / 0.4 / 0.6 / 0.8 mm i stal hartowana)" : "🔩 Bambu Nozzle Guide (0.2 / 0.4 / 0.6 / 0.8 mm & Hardened Steel)",
      headers: pl ? ["Dysza", "Warstwa / Linia", "Zastosowanie i uwagi"] : ["Nozzle", "Layer / Line Width", "Best Use & Notes"],
      rows: pl ? [
        ["0.2 mm Stainless Steel", "0.06–0.14 mm / linia 0.22 mm", "Figurki, napisy <3 mm, biżuteria, breloki z drobnym logo. NIE do CF/GF/Sparkle/Wood (zatyka się!)."],
        ["0.4 mm Stainless / Hardened", "0.08–0.28 mm / linia 0.42 mm", "Uniwersalny standard 90% wydruków. Wersja Hardened Steel wymagana do Glow-in-the-dark, CF, GF, Wood, Metal."],
        ["0.6 mm Hardened Steel", "0.18–0.42 mm / linia 0.62–0.65 mm", "Szybkie pudła, organizery, uchwyty, PLA-CF / PETG-CF / PA-CF. 2 ściany 0.6 ≈ 3 ściany 0.4, czas krótszy o 35–45%!"],
        ["0.8 mm Hardened Steel", "0.24–0.56 mm / linia 0.82–0.85 mm", "Masywne wazony (Vase mode z grubą ścianką!), formy, szybkie obudowy. Ogranicz Max Vol. Flow żeby nie niedolewać."],
        ["Wymiana w A1 / A1 Mini", "Quick-Swap na klips (<30 sek.)", "Zawsze ZIMNA dysza (<50°C)! Po zmianie rozmiaru zaktualizuj dyszę w menu drukarki ORAZ w Bambu Studio."],
        ["Materiały ścierne (CF/GF/Glow)", "Tylko Hardened Steel + Hardened Extruder Gear", "Zwykła dysza mosiężna/stalowa wyciera się po 1–2 rolkach Glow/CF i traci dokładność wymiarową."],
      ] : [
        ["0.2 mm Stainless Steel", "0.06–0.14 mm / 0.22 mm width", "Miniatures, tiny text <3 mm, jewelry, sharp logos. NEVER use with CF/GF/Wood/Sparkle (clogs!)."],
        ["0.4 mm Stainless / Hardened", "0.08–0.28 mm / 0.42 mm width", "All-rounder for 90% of prints. Hardened Steel is required for Glow, CF, GF, Wood, and Metal fills."],
        ["0.6 mm Hardened Steel", "0.18–0.42 mm / 0.62–0.65 mm width", "Fast boxes, Gridfinity, brackets, PLA-CF/PETG-CF/PA-CF. 35–45% faster with stronger single walls!"],
        ["0.8 mm Hardened Steel", "0.24–0.56 mm / 0.82–0.85 mm width", "Thick Vase Mode planters & massive shells. Watch Max Volumetric Flow so hotend keeps up."],
        ["A1 / A1 Mini Quick-Swap", "Tool-free clip (<30 sec)", "Always swap COLD (<50C)! Update nozzle size both on the printer screen AND in Bambu Studio."],
        ["Abrasive filaments (CF/GF/Glow)", "Hardened Nozzle + Hardened Gears", "Standard stainless/brass wears oversized after just 1–2 spools of Glow or Carbon Fiber."],
      ],
      tip: pl
        ? "Na dyszy 0.4 mm możesz ustawić Outer/Inner Line Width na 0.50–0.60 mm (przy 0.20 mm warstwie) — dostajesz grubsze i mocniejsze ścianki BEZ zmiany dyszy!"
        : "With a 0.4 mm nozzle you can safely push Line Width to 0.50–0.60 mm (at 0.20 mm layer) for stronger walls without swapping nozzles!",
    },
    {
      id: "filaments_pro",
      cat: pl ? "🧪 Filamenty Pro" : "🧪 Filaments Pro",
      title: pl ? "🧪 Poradnik parametrów filamentów (Temperatury, Max Flow, Chłodzenie, Suszenie)" : "🧪 Filament Settings Handbook (Temps, Max Flow, Cooling, Drying)",
      headers: pl ? ["Filament", "Dysza / Stół / Flow", "Chłodzenie, Komora i Suszenie"] : ["Filament", "Nozzle / Bed / Max Flow", "Cooling, Chamber & Drying"],
      rows: pl ? [
        ["PLA Basic / PLA+", "210–220°C / 55–65°C / 21 mm³/s", "Fan 100%, Aux 0–40%, drzwi OTWARTE w P1S/X1C. Suszenie: 50°C / 6–8h."],
        ["PLA Matte (np. Ash Gray)", "215–225°C / 55–65°C / 18–20 mm³/s", "Świetnie ukrywa warstwy! Lekko bardziej kruchy niż Basic — dodaj +1 ścianę. Suszenie: 50°C / 8h."],
        ["PLA Silk (Błyszczący)", "220–230°C / 60°C / 10–12 mm³/s", "Outer wall 40–60 mm/s dla lustrzanego połysku (za szybko = matowy!). Zawsze powolna 1. warstwa."],
        ["PETG HF (High Flow)", "235–245°C / 70°C / 21 mm³/s", "Zawsze wysusz przed drukiem (65°C / 8h)! Fan 20–50%, Aux 0%. Na Smooth PEI użyj kleju (separator)."],
        ["PETG Basic / Translucent", "245–255°C / 70–80°C / 12–15 mm³/s", "Higroskopijny — susz 65°C / 8h. Wolniej = czystsza przezroczystość (flow 1.01, fan 15%)."],
        ["TPU 95A / 95A HF", "225–235°C / 35–45°C / 3.5–8 mm³/s", "NIE wkładaj do AMS (wyjątek: Bambu TPU for AMS 68D). Susz 65–70°C / 8h. Klej na gładkim PEI."],
        ["ASA / ABS", "260–275°C / 95–105°C / 16–20 mm³/s", "Tylko zamknięta komora (P1S/X1C/H2D)! Podgrzej stół 15 min przed startem, wentylacja, Fan 10–30%, Aux 0%."],
        ["PLA-CF / PETG-CF", "220–255°C / 60–75°C / 12–18 mm³/s", "Hardened nozzle (0.4/0.6 mm)! Susz przed drukiem, matowe wykończenie premium, sztywne części."],
        ["PA6-CF / PAHT-CF (Nylon)", "280–300°C / 100°C / 10–14 mm³/s", "Krytyczne suszenie 80°C / 8–12h i druk wprost z suszarki! Komora zamknięta, Fan 0–20%, klej w sztyfcie."],
      ] : [
        ["PLA Basic / PLA+", "210–220C / 55–65C / 21 mm³/s", "Fan 100%, Aux 0–40%, open door/top on P1S/X1C. Dry: 50C / 6–8h."],
        ["PLA Matte (e.g. Ash Gray)", "215–225C / 55–65C / 18–20 mm³/s", "Hides layer lines superbly! Slightly less layer adhesion than Basic — add +1 wall. Dry: 50C / 8h."],
        ["PLA Silk", "220–230C / 60C / 10–12 mm³/s", "Cap Outer wall at 40–60 mm/s for mirror gloss (too fast turns dull!). Slow first layer."],
        ["PETG HF (High Flow)", "235–245C / 70C / 21 mm³/s", "Always dry first (65C / 8h)! Fan 20–50%, Aux 0%. Use glue stick as release agent on Smooth PEI."],
        ["PETG Basic / Translucent", "245–255C / 70–80C / 12–15 mm³/s", "Very hygroscopic — dry 65C / 8h. Slower speed + low fan gives crystal-clear glass look."],
        ["TPU 95A / 95A HF", "225–235C / 35–45C / 3.5–8 mm³/s", "Never feed into AMS (except Bambu TPU for AMS 68D). Dry 65–70C / 8h. Glue on smooth PEI."],
        ["ASA / ABS", "260–275C / 95–105C / 16–20 mm³/s", "Enclosed printer only (P1S/X1C/H2D)! Heat-soak bed 15 min, vent fumes, Fan 10–30%, Aux 0%."],
        ["PLA-CF / PETG-CF", "220–255C / 60–75C / 12–18 mm³/s", "Hardened nozzle (0.4/0.6 mm)! Dry before printing — ultra-stiff matte carbon finish."],
        ["PA6-CF / PAHT-CF (Nylon)", "280–300C / 100C / 10–14 mm³/s", "Mandatory 80C / 8–12h drying & print directly from drybox! Enclosed, Fan 0–20%, glue stick."],
      ],
      tip: pl
        ? "PLA Matte (jak Ash Gray czy Charcoal) najlepiej wygląda przy 215–220°C i równej prędkości zewnętrznej ścianki 120–160 mm/s — zero pasków połysku!"
        : "PLA Matte (like Ash Gray or Charcoal) looks cleanest at 215–220C with a uniform 120–160 mm/s outer wall speed — zero sheen bands!",
    },
    {
      id: "printers_bambu",
      cat: pl ? "🖨️ Modele Bambu" : "🖨️ Bambu Models",
      title: pl ? "🖨️ Ustawienia pod konkretny model Bambu (A1 / A1 Mini / P1S / X1C / H2D)" : "🖨️ Model-Specific Bambu Tips (A1 / A1 Mini / P1S / X1C / H2D)",
      headers: pl ? ["Model / System", "Kluczowy nawyk", "Dlaczego ma znaczenie"] : ["Model / System", "Key Habit / Setting", "Why It Matters"],
      rows: pl ? [
        ["A1 / A1 Mini (Bed-Slinger)", "Ustaw wysokie, wąskie modele WZDŁUŻ osi Y + Z-hop 0.4 mm", "Ruch stołu przód-tył kołysze cienkie modele ustawione poprzecznie — obrót o 90° ratuje wydruk!"],
        ["A1 / A1 Mini + AMS Lite", "Nie zostawiaj PETG/TPU tygodniami na otwartym AMS Lite", "AMS Lite jest otwarty — używaj obudowy z silikagelem lub chowaj szpule do worków próżniowych."],
        ["P1S / X1C (Zamknięta komora)", "Dla PLA uchyl drzwi lub zdejmij górną szybę; dla PETG/ABS/ASA zamknij", "Zbyt ciepła komora (>38°C) miękczy PLA w ekstruderze i powoduje heat creep (zator)."],
        ["X1C / H2D (LiDAR & Auto Flow)", "Wyłącz Auto Flow Calibration na czarnej / błyszczącej płycie PEI", "LiDAR słabiej czyta na Textured PEI i połysku — lepiej zapisać skalibrowany K-factor na stałe w szpuli."],
        ["AMS / AMS 2 Pro", "Dosyp silikagel w pojemnikach + trzymaj wilgotność <20% RH", "Szpule w szczelnym AMS z silikagelem pozostają suche 3–6× dłużej niż na półce."],
        ["Konserwacja Bambu", "Smaruj prowadnice X/Y i śruby Z co ~100–200h; myj PEI płynem co ~10 wydruków", "SpoolPilot pilnuje motogodzin automatycznie w zakładce Serwis i przypomni na czas!"],
      ] : [
        ["A1 / A1 Mini (Bed-Slinger)", "Orient tall narrow parts ALONG Y-axis + Z-hop 0.4 mm", "Bed acceleration rocks thin sideways parts — rotating 90 deg stabilizes tall prints dramatically."],
        ["A1 / A1 Mini + AMS Lite", "Don't leave PETG/TPU on open AMS Lite for weeks", "AMS Lite is open-air — use dry enclosures or return hygroscopic spools to vacuum bags."],
        ["P1S / X1C (Enclosed)", "Crack door or top glass for PLA; keep closed for ABS/ASA/PA", "Chamber temps >38C soften PLA inside the extruder and trigger heat-creep clogs."],
        ["X1C / H2D (LiDAR)", "Skip Auto Flow Cal on dark/textured plates; save K-factor", "LiDAR struggles on Textured PEI — saved spool K-factors are faster and more consistent."],
        ["AMS / AMS 2 Pro", "Add desiccant pods & keep humidity <20% RH", "Sealed AMS with fresh silica gel keeps spools dry 3–6x longer between drying cycles."],
        ["Bambu Maintenance", "Lube X/Y rails & Z-screws every ~100–200h; dish-soap PEI regularly", "SpoolPilot tracks exact print hours in the Maintenance tab and reminds you automatically!"],
      ],
    },
    {
      id: "seams_surface",
      cat: pl ? "✨ Powierzchnia i szwy" : "✨ Surface & Seams",
      title: pl ? "✨ Idealna powierzchnia: Scarf Seam, Prasowanie (Ironing), Fuzzy Skin i góra" : "✨ Surface Perfection: Scarf Seam, Ironing, Fuzzy Skin & Top Patterns",
      headers: pl ? ["Funkcja Bambu Studio", "Rekomendowane wartości", "Efekt wizualny"] : ["Bambu Studio Feature", "Recommended Values", "Visual Result"],
      rows: pl ? [
        ["Scarf Joint Seam (Szew skośny)", "Contour and hole • Length 15–20 mm • Steps 10 • Flow 1.0", "Prawie całkowicie kasuje pionową bliznę szwu na cylindrach, wazonach i rurkach!"],
        ["Ironing (Prasowanie góry)", "Top surfaces • Speed 40–60 mm/s • Flow 22–28% • Spacing 0.10 mm", "Górna płaszczyzna wygląda jak wtryskarka! Idealne pod tabliczki z tekstem i pudełka."],
        ["Top Surface Pattern", "Monotonic Line (płaskie) / Concentric (okrągłe) / Hilbert Curve (matowe)", "Monotonic Line usuwa smugi; Hilbert Curve daje luksusową, jednolitą teksturę bez linii."],
        ["Fuzzy Skin (Faktura skóry)", "Contour • Point distance 0.3 mm • Thickness 0.15–0.25 mm", "Ukrywa 100% linii warstw i szwów! Świetny chwyt na rączkach, obudowach i doniczkach."],
        ["Variable Layer Height", "Ikona na górnym pasku → Adaptive (0.50) + Smooth (2×)", "Daje gęste warstwy 0.08 mm tylko na kopułach i zaokrągleniach, a 0.20 mm na prostych ścianach."],
        ["Avoid Crossing Wall", "WŁĄCZONE (Max detour 300 mm) dla PETG/TPU/Silk", "Dysza porusza się nad wnętrzem modelu — zero nitek na zewnątrz i brak bąbli na ściankach."],
      ] : [
        ["Scarf Joint Seam", "Contour and hole • Length 15–20 mm • Steps 10 • Flow 1.0", "Virtually erases the vertical seam line on cylinders, vases, and curved shells!"],
        ["Ironing (Top surfaces)", "Top surfaces • Speed 40–60 mm/s • Flow 22–28% • Spacing 0.10 mm", "Makes flat tops look injection-molded! Amazing for signs, lids, and coasters."],
        ["Top Surface Pattern", "Monotonic Line (flat) / Concentric (round) / Hilbert Curve (matte)", "Monotonic removes shading streaks; Hilbert Curve gives a luxury textured finish."],
        ["Fuzzy Skin", "Contour • Point distance 0.3 mm • Thickness 0.15–0.25 mm", "Hides 100% of layer lines and seams! Great grippy texture on handles & enclosures."],
        ["Variable Layer Height", "Top toolbar icon → Adaptive (0.50) + Smooth (2x)", "Uses fine 0.08 mm layers only on shallow domes/curves while keeping straight walls fast."],
        ["Avoid Crossing Wall", "ON (Max detour 300 mm) for PETG/TPU/Silk", "Keeps travel moves inside the part — dramatically reduces exterior stringing and zits."],
      ],
    },
    {
      id: "bambu_workflow",
      cat: pl ? "🚀 Workflow Pro" : "🚀 Pro Workflow",
      title: pl ? "🚀 Bambu Studio Pro Workflow: Print by Object, Płyty, Tekst & Projekty .3mf" : "🚀 Bambu Studio Pro Workflow: Print by Object, Multi-Plate, Text & .3mf",
      headers: pl ? ["Technika", "Gdzie kliknąć", "Zysk w codziennym druku"] : ["Technique", "Where to Find It", "Real-World Benefit"],
      rows: pl ? [
        ["Print by Object (Sekwencyjnie)", "Others → Special mode → Print sequence: By object", "Drukuje każdy obiekt do końca przed kolejnym — ZERO nitkowania i różne kolory bez zmian AMS!"],
        ["Ustawienia Per-Object", "Zakładka Process → przełącz Global na Objects", "Jedna płyta, różne ścianki/infill/podpory dla każdego obiektu osobno!"],
        ["Wiele płyt w jednym .3mf", "Ikona '+' (Add Plate) na górze widoku Prepare", "Trzymaj cały wieloczęściowy projekt (np. korpus + pokrywa + klipsy) w jednym pliku .3mf."],
        ["Wytłaczanie tekstu / SVG", "Zaznacz model → ikona 'T' (Text) lub PPM → Add Part → SVG", "Dodasz numer, imię lub logo wprost na modelu (Emboss +0.6 mm lub Deboss -0.6 mm + kolor AMS!)."],
        ["Negative Part (Wycinanie otworu)", "PPM na model → Add Negative Part (Cylinder / Cube)", "Wytniesz otwór na śrubę, kabel lub magnes w pobranym STL bez otwierania CAD-a!"],
        ["Porównanie przed drukiem (Preview)", "Color Scheme → przełącz Line Type / Speed / Flow / Layer Time", "W 5 sekund wykryjesz wąskie gardła prędkości, skoki połysku (Speed) i słabe mosty!"],
      ] : [
        ["Print by Object (Sequential)", "Others → Special mode → Print sequence: By object", "Finishes each part before starting the next — ZERO stringing and multi-color with 1 swap/part!"],
        ["Per-Object Overrides", "Process panel → switch Global to Objects", "Set different wall counts, infill, or supports per part on the exact same plate."],
        ["Multi-Plate .3mf Projects", "Click '+' (Add Plate) in Prepare toolbar", "Keep an entire multi-part assembly organized inside a single .3mf project file."],
        ["Text & SVG Emboss/Deboss", "Select part → 'T' icon (Text) or Right-click → Add Part → SVG", "Add crisp text/logos (+0.6 mm raised or -0.6 mm recessed) and color them with AMS!"],
        ["Negative Part (Boolean Cut)", "Right-click part → Add Negative Part (Cylinder / Cube)", "Punch clean screw holes, magnet pockets, or cable slots into any STL without CAD!"],
        ["Preview Diagnostic Views", "Color Scheme → inspect Speed / Flow / Layer Time", "Spot gloss-band speed jumps, volumetric bottlenecks, and overheating areas in 5 seconds!"],
      ],
      tip: pl
        ? "Zawsze zapisuj gotowe projekty jako .3mf (File → Save Project), a nie .stl — plik .3mf pamięta kolory AMS, podpory, modyfikatory i ustawienia, a SpoolPilot odczyta z niego dokładne gramy!"
        : "Always save projects as .3mf (File -> Save Project) instead of .stl — .3mf preserves AMS colors, modifiers & settings, and SpoolPilot extracts exact grams from it!",
    },
    {
      id: "build_plates",
      cat: pl ? "🧲 Płyty robocze" : "🧲 Build Plates",
      title: pl ? "🧲 Poradnik płyt roboczych (Textured PEI, Smooth PEI, SuperTack, Efekty)" : "🧲 Build Plate Guide (Textured PEI, Smooth PEI, SuperTack & Effect Sheets)",
      headers: pl ? ["Typ płyty", "Stół / Separator", "Kiedy używać i jak czyścić"] : ["Plate Type", "Bed Temp / Release", "Best Use & Cleaning"],
      rows: pl ? [
        ["Textured PEI (Złota)", "PLA 55–65°C • PETG 70–80°C", "Uniwersalny król codziennego druku! Delikatna chropowata faktura ukrywa linie spodu; PETG odchodzi po ostygnięciu."],
        ["Smooth PEI / High Temp", "PLA 55°C • PETG 70°C + KLEJ!", "Idealnie płaski, satynowy spód do tabliczek i części klejonych. Dla PETG/TPU/PC ZAWSZE klej w sztyfcie jako separator!"],
        ["Cool Plate SuperTack", "PLA 45°C • PETG 65°C (bez kleju)", "Ekstremalna przyczepność w niższej temperaturze — oszczędza prąd i eliminuje podwinięcia bez brima!"],
        ["Płyty 3D Effect (Carbon / Holo)", "Ustaw Smooth PEI • 1st layer 30 mm/s", "Przenoszą wzór karbonu lub hologramu na spód modelu! Myj TYLKO ciepłą wodą + płynem do naczyń (nigdy acetonem!)."],
        ["Mycie płyty (Złota zasada)", "Ciepła woda + zwykły płyn do naczyń", "IPA tylko rozmazuje tłuszcz z palców — raz na 5–10 wydruków umyj płytę pod kranem bez dotykania powierzchni roboczej!"],
        ["Stygnięcie przed zdjęciem", "Poczekaj aż stół spadnie <35°C", "Model sam odskoczy z kliknięciem — nie zdzieraj szpachelką na gorąco, bo uszkodzisz powłokę PEI!"],
      ] : [
        ["Textured PEI (Gold)", "PLA 55–65C • PETG 70–80C", "Daily workhorse! Fine grain hides bottom lines; PETG self-releases cleanly once cool."],
        ["Smooth PEI / High Temp", "PLA 55C • PETG 70C + GLUE!", "Glass-flat satin bottoms for signs and glued parts. ALWAYS apply glue stick as a release barrier for PETG/TPU/PC!"],
        ["Cool Plate SuperTack", "PLA 45C • PETG 65C (no glue)", "Ultra-strong grip at lower bed temps — cuts power draw and prevents corner warping without brims!"],
        ["3D Effect Plates (Carbon / Holo)", "Select Smooth PEI • 1st layer 30 mm/s", "Transfers carbon weave or holographic shimmer onto layer 1! Wash ONLY with warm dish soap (never acetone!)."],
        ["Plate washing (Golden rule)", "Warm water + plain dish soap", "IPA smears skin oils around — wash under tap with dish soap every 5–10 prints and never touch the print surface!"],
        ["Wait for cooldown", "Let bed cool below 35C", "Prints self-pop with a crisp click — never pry hot parts off PEI or you risk tearing the coating!"],
      ],
      warn: pl
        ? "PETG i TPU potrafią na stałe rozerwać gładką powłokę Smooth PEI — zawsze nałóż cienką warstwę kleju w sztyfcie jako warstwę rozdzielającą!"
        : "PETG and TPU can permanently rip Smooth PEI coatings — always apply a thin layer of glue stick as a release barrier!",
    },
    {
      id: "painting_ams",
      cat: pl ? "🎨 Malowanie AMS" : "🎨 AMS Painting",
      title: pl ? "🎨 Malowanie kolorów AMS w Bambu Studio (Color Painting & Mniej Poopu)" : "🎨 Bambu Studio AMS Color Painting & Waste-Cutting Guide",
      headers: pl ? ["Narzędzie / Opcja", "Ustawienie", "Jak malować czysto i oszczędnie"] : ["Tool / Setting", "Value", "How to Paint Cleanly & Save Purge"],
      rows: pl ? [
        ["Fill (Wiaderko) + Smart Fill", "Klawisz N → Fill • Kąt 15–35°", "Jednym kliknięciem maluje całe płaszczyzny po krawędziach modelu zamiast ręcznego męczenia pędzlem."],
        ["Height Range (Malowanie warstw)", "Klawisz N → Height Range", "Maluje pasy po wysokości (np. podstawa + napis) — daje tylko 1 zmianę koloru zamiast 50!"],
        ["Gap Fill / Edge Detection", "Smart Fill Angle 25–30°", "Zapobiega „rozlewaniu się” koloru na sąsiednie zaokrąglone ścianki przy figurkach."],
        ["Kolejność 1. warstwy (Face-down)", "Plate Settings → First layer filament seq.", "Dla tabliczek/breloków drukowanych napisem w dół ustaw NAJPIERW kolor tekstu, potem tło — ostre litery bez rozmycia!"],
        ["Flush into Object / Infill", "PPM na obiekt → Flush options", "Wrzucaj czyszczenie koloru w wypełnienie lub w dodatkowy „model śmietnikowy” (np. brelok/kostkę) obok na płycie!"],
        ["Mnożnik płukania (Flushing Vol.)", "Multiplier 0.60–0.70 (jasny→ciemny 0.5)", "Domyślne 1.00 marnuje 30–40% filamentu; podnoś wysoko (≥0.85) TYLKO dla czarny → biały/żółty!"],
        ["Prime Tower (Wieża)", "Width 25–35 mm • Volume 35 mm³", "Stabilizuje ciśnienie w dyszy po zmianie koloru — nie wyłączaj przy szczegółowych grafikach i napisach."],
      ] : [
        ["Fill (Bucket) + Smart Fill", "Key N → Fill • Angle 15–35°", "Colors entire faces cleanly along sharp edges in one click instead of hand-brushing."],
        ["Height Range Painting", "Key N → Height Range", "Paints horizontal bands (e.g. base + raised text) — triggers just 1 color swap instead of 50!"],
        ["Edge Detection tuning", "Smart Fill Angle 25–30°", "Prevents paint from bleeding across adjacent curved surfaces on figurines."],
        ["First Layer Sequence (Face-down)", "Plate Settings → First layer filament seq.", "For face-down logos/keychains, print the TEXT/DETAIL color FIRST, then background — razor-sharp lettering!"],
        ["Flush into Object / Infill", "Right-click model → Flush options", "Hide purge inside infill or drop a sacrifice fidget/Gridfinity bin on the plate as a 'Flush into Object' target!"],
        ["Flushing Volumes Multiplier", "Multiplier 0.60–0.70 (light→dark 0.5)", "Default 1.00 wastes 30–40% filament; only keep high (>=0.85) for dark → white/yellow transitions!"],
        ["Prime Tower tuning", "Width 25–35 mm • Volume 35 mm³", "Re-pressurizes the nozzle cleanly after swaps — keep ON for crisp logos and fine lettering."],
      ],
      tip: pl
        ? "Układając model wielokolorowy płasko (napis na górze/dole zamiast na pionowej ścianie), często redukujesz liczbę zmian koloru z 80 do 3!"
        : "Orienting multicolor logos flat on top/bottom instead of vertical walls often slashes AMS swaps from 80 down to just 3!",
    },
    {
      id: "modifiers_mesh",
      cat: pl ? "🧩 Modyfikatory" : "🧩 Modifiers",
      title: pl ? "🧩 Modyfikatory, Height Range, Boolean i Split (Bez CAD-a!)" : "🧩 Modifiers, Height Range, Mesh Booleans & Split (No CAD Needed!)",
      headers: pl ? ["Funkcja Bambu Studio", "Gdzie kliknąć", "Praktyczne zastosowanie"] : ["Bambu Studio Tool", "Where to Click", "Practical Use Case"],
      rows: pl ? [
        ["Height Range Modifier", "PPM na model → Height range modifier", "Np. dół 0–4 mm z 50% infill dla ciężaru, a góra 4–80 mm z 10% Gyroid lub drobniejszą warstwą 0.12 mm!"],
        ["Primitive Modifier (Cube/Cyl)", "PPM → Add Modifier → Cylinder/Cube", "Wzmocnij TYLKO strefę wokół śruby (6 ścian, 60% infill) lub wyłącz Fuzzy Skin na otworach i gwintach."],
        ["Negative Part (Wycięcie)", "PPM → Add Negative Part", "Natychmiast wytniesz otwór na magnes, kabel, śrubę M3 albo ścięcie podstawy bez eksportu z Fusion/Blender."],
        ["Mesh Boolean (Cięcie/Łączenie)", "Zaznacz 2 obiekty → ikona Boolean", "Łącz (Union), odejmuj (Difference) lub wycinaj część wspólną (Intersection) bezpośrednio na stole!"],
        ["Split to Objects vs Parts", "Ikony 'O' / 'P' na górnym pasku", "Split to Objects rozdziela leżące elementy na stole; Split to Parts utrzymuje części w powietrzu (np. wielokolor AMS)."],
        ["Support Enforcer / Blocker", "PPM → Add Support Blocker / Paint (L)", "Zablokuj zbędne podpory w małych otworach śrub (gdzie mostek sam da radę) i oszczędź czas czyszczenia."],
      ] : [
        ["Height Range Modifier", "Right-click model → Height range modifier", "Example: bottom 0–4 mm at 50% infill for weighted base, upper 4–80 mm at 10% Gyroid or fine 0.12 mm layers!"],
        ["Primitive Modifier (Cube/Cyl)", "Right-click → Add Modifier → Cylinder/Cube", "Reinforce ONLY bolt zones (6 walls, 60% infill) or disable Fuzzy Skin around screw holes and threads."],
        ["Negative Part (Cutout)", "Right-click → Add Negative Part", "Punch clean magnet pockets, cable pass-throughs, or M3 bolt holes straight inside the slicer without CAD."],
        ["Mesh Boolean", "Select 2 objects → Boolean toolbar icon", "Combine (Union), subtract (Difference), or intersect meshes right on the build plate!"],
        ["Split to Objects vs Parts", "'O' / 'P' icons on top toolbar", "Split to Objects drops parts onto the bed; Split to Parts preserves floating Z-heights for multicolor assemblies."],
        ["Support Blocker / Enforcer", "Right-click → Support Blocker / Key L", "Block unnecessary supports inside small screw holes where bridges span cleanly without cleanup."],
      ],
      tip: pl
        ? "Chcesz cięższą podstawkę? Dodaj Modifier Cube na dole + ustaw 80% infill, albo Pause at Layer i wsyp kulki stalowe / nakrętki M8 do wypełnienia!"
        : "Want a weighted base? Add a bottom Modifier Cube at 80% infill, or add a Pause at Layer and drop steel BBs / M8 nuts inside!",
    },
    {
      id: "threads_fasteners",
      cat: pl ? "🔩 Gwinty i łożyska" : "🔩 Threads & Parts",
      title: pl ? "🔩 Drukowane gwinty, nakrętki, zatrzaski i łożyska" : "🔩 3D-Printed Threads, Captive Nuts, Snap-Fits & Bearings",
      headers: pl ? ["Element mechaniczny", "Parametry w Studio", "Wskazówka konstruktorska"] : ["Mechanical Element", "Slicer Settings", "Engineering Tip"],
      rows: pl ? [
        ["Gwint drukowany (M6–M20)", "Warstwa 0.12 mm • Outer/Inner • Precise wall", "Dodaj luz 0.15–0.20 mm na boku lub X-Y contour -0.08 mm; unikaj gwintów <M6 (lepiej wkładka mosiężna)."],
        ["Wkładki termotopliwe (Heat-set)", "Min. 4–5 Wall loops • 220–240°C grot", "M3: otwór Ø4.0 mm, M4: Ø5.3 mm, M5: Ø6.4 mm. Wciskaj prosto do ~90% i dociśnij płaskim metalem na zero!"],
        ["Ukryta nakrętka (Captive Nut)", "Pause at Layer • luz sześciokąta +0.25 mm", "Kieszeń o 0.2 mm głębsza niż nakrętka — dysza nigdy nie uderzy w stal przy zamykaniu dachu!"],
        ["Zatrzaski (Snap-fit hooks)", "Drukuj PŁASKO (zgięcie w płaszczyźnie X/Y)", "PETG lub ABS/ASA znoszą setki zgięć; PLA po czasie odkształca się plastycznie (creep)."],
        ["Łożyska 608 / 625 / MR105", "Ø22.20 / Ø16.20 / Ø10.20 mm • 4 ściany", "Dodaj fazę 0.5 mm na wejściu gniazda — łożysko wchodzi równiutko bez pękania ścianki."],
        ["Otwory pod śruby z łbem stożk.", "Kąt 45° bez podpór + 1-warstwowy mostek", "Dla otworu od dołu dodaj 1 warstwę (0.20 mm) mostka ofiarnego zamiast podpór — przebijasz wiertłem w 2 s!"],
      ] : [
        ["Printed threads (M6–M20)", "0.12 mm layer • Outer/Inner • Precise wall", "Use 0.15–0.20 mm side clearance or -0.08 mm X-Y contour; below M6 use heat-set brass inserts instead."],
        ["Heat-set brass inserts", "4–5 Wall loops min • Iron 220–240C", "M3: Ø4.0 mm, M4: Ø5.3 mm, M5: Ø6.4 mm. Press straight to 90% then flush-press with a flat metal block!"],
        ["Captive hex nuts", "Pause at Layer • hex clearance +0.25 mm", "Make pocket 0.2 mm deeper than nut thickness so the nozzle never collides with steel when bridging!"],
        ["Snap-fit cantilevers", "Print FLAT (flex along X/Y layer lines)", "PETG and ABS/ASA survive hundreds of flex cycles; PLA gradually creeps under constant spring load."],
        ["608 / 625 / MR105 Bearings", "Ø22.20 / Ø16.20 / Ø10.20 mm • 4 walls", "Add a 0.5 mm lead-in chamfer on the bore so bearings press in straight without splitting walls."],
        ["Floating counterbores", "1-layer (0.20 mm) sacrificial bridge", "Bridges cleanly in mid-air with zero support scars — punch through with a drill bit in 2 seconds!"],
      ],
    },
    {
      id: "lithophane_hueforge",
      cat: pl ? "🖼️ HueForge & Litofan" : "🖼️ HueForge & Litho",
      title: pl ? "🖼️ HueForge, Litofany i Płaskorzeźby wielokolorowe" : "🖼️ HueForge, Lithophanes & Multicolor Relief Plaques",
      headers: pl ? ["Technika", "Dokładne ustawienia", "Klucz do ostrego obrazu"] : ["Technique", "Exact Settings", "Key to Sharp Results"],
      rows: pl ? [
        ["HueForge (Filament Painting)", "Warstwa 0.08 mm • 1st layer 0.16 mm • 100% Infill", "Ustaw Sparse Infill 100% Rectilinear (Aligned) i Wall Generator = Classic, aby zachować dokładne TD kolorów!"],
        ["HueForge — Zmiany koloru", "Preview → PPM na warstwie → Change Filament", "Zawsze sprawdzaj numery warstw z HueForge po pocięciu (Slice), bo zmiana 1st layer przesuwa indeks o 1!"],
        ["Litofan (Zdjęcie pod światło)", "PIONOWO wzdłuż osi Y • 0.12 mm • 99% infill", "Drukowanie w pionie daje ~4× wyższą rozdzielczość szczegółów twarzy niż na płasko! Dodaj 8 mm Brim."],
        ["Litofan — Najlepszy filament", "Biały PLA Matte / Cool White (TD 2–4)", "Zwykły biały PLA Basic lub Matte Ivory White daje ciepły kontrast; unikaj żółtawych i półprzezroczystych."],
        ["Tabliczki / Breloki Face-Down", "Arachne • 1st layer 0.20 • Line width 0.35–0.40", "Drobniejsza szerokość linii 1. warstwy (0.35 mm) na płycie Textured PEI czyni małe litery żyletą!"],
        ["Kolorowy litofan CMYK", "Bambu CMYK PLA Bundle + 0.2/0.4 mm", "Kolejność warstw C/M/Y/W tworzy pełnokolorowe zdjęcie podświetlane LED 6500K."],
      ] : [
        ["HueForge (Filament Painting)", "0.08 mm layer • 0.16 mm 1st • 100% Infill", "Use 100% Rectilinear infill and Classic wall generator so Transmission Distance (TD) blends stay accurate!"],
        ["HueForge — Layer Swaps", "Preview → Right-click layer → Change Filament", "Always verify exact swap layer numbers AFTER slicing — changing first-layer height shifts indices by 1!"],
        ["Lithophane (Backlit Photo)", "STAND UPRIGHT along Y-axis • 0.12 mm • 99%", "Vertical orientation yields ~4x sharper facial detail than laying flat! Add an 8 mm outer Brim."],
        ["Lithophane — Best Filament", "White PLA Basic / Matte Ivory (TD 2–4)", "Consistent white PLA gives crisp grayscale tonal range; avoid translucent or high-TD whites."],
        ["Face-Down Plaques / Keychains", "Arachne • 1st layer 0.20 • Width 0.35–0.40", "Narrower first-layer line width (0.35 mm) on Textured PEI renders tiny text razor-sharp!"],
        ["Color CMYK Lithophane", "Bambu CMYK PLA Bundle + 0.2/0.4 mm", "Layered Cyan/Magenta/Yellow/White blends into vivid full-color photos over a 6500K LED backlight."],
      ],
    },
    {
      id: "clear_glass",
      cat: pl ? "💎 Druk jak szkło" : "💎 Glass-Clear",
      title: pl ? "💎 Krystalicznie przezroczyste wydruki (Clear PETG / PC)" : "💎 Printing Optical Glass-Clear Parts (Clear PETG / PC)",
      headers: pl ? ["Parametr", "Wartość pod przejrzystość", "Dlaczego usuwa mleczną mgiełkę"] : ["Parameter", "Glass-Clear Value", "Why It Eliminates Cloudiness"],
      rows: pl ? [
        ["Suszenie (Obowiązkowe!)", "PETG 65°C / 8h (zero bąbelków pary!)", "Każda mikrobąbelka pary rozprasza światło — mokry Clear PETG zawsze wyjdzie mleczny."],
        ["Wysokość warstwy", "0.10–0.12 mm (równe wszystkie warstwy)", "Mniejsze szczeliny powietrzne między sąsiednimi ścieżkami = mniej załamań światła."],
        ["Wypełnienie (Infill)", "100% Aligned Rectilinear • Kąt 0° (jedna oś!)", "Wszystkie nitki biegną równolegle w jednym kierunku jak światłowód — zero kratki rozpraszającej!"],
        ["Liczba ścian i Top/Bottom", "1–2 Wall loops • 0 Top / 0 Bottom shells", "Eliminuje krzyżujące się warstwy wierzchnie; całość to jednolite równoległe ścieżki."],
        ["Flow Ratio & Temperatura", "Flow 1.01–1.03 • Dysza +10°C (255–265°C)", "Lekki nadmiar gorącego tworzywa całkowicie zalewa mikroszczeliny powietrzne między nitkami."],
        ["Prędkość i Chłodzenie", "20–30 mm/s WSZĘDZIE • Fan 0% (WYŁ.!)", "Wolne, powolne stygnięcie stapia sąsiednie ścieżki w jedną niemal optyczną bryłę!"],
      ] : [
        ["Drying (Mandatory!)", "PETG 65C / 8h (zero steam micro-bubbles!)", "Even microscopic moisture bubbles scatter light — wet Clear PETG always prints milky."],
        ["Layer Height", "0.10–0.12 mm (uniform throughout)", "Smaller air pockets between adjacent extrusions mean dramatically less internal refraction."],
        ["Infill Pattern & Angle", "100% Aligned Rectilinear • 0° Angle", "Every strand runs strictly parallel in one direction like optical fibers — zero cross-hatch haze!"],
        ["Walls & Top/Bottom", "1–2 Wall loops • 0 Top / 0 Bottom shells", "Prevents criss-crossing top/bottom lines so light travels through a uniform solid block."],
        ["Flow Ratio & Nozzle Temp", "Flow 1.01–1.03 • Nozzle +10C (255–265C)", "Slight hot over-extrusion completely fills microscopic air voids between lines."],
        ["Speed & Cooling Fan", "20–30 mm/s EVERYWHERE • Part Fan 0% (OFF!)", "Slow, hot fusion welds adjacent passes into a near-transparent glass-like block!"],
      ],
      tip: pl
        ? "Na koniec lekko przeszlifuj papierem wodnym 400→2000 i psiknij bezbarwnym lakierem akrylowym (gloss clear coat) — efekt jak prawdziwe szkło!"
        : "Wet-sand 400→2000 grit and mist with gloss acrylic clear coat for true lens-like optical clarity!",
    },
    {
      id: "cooling_chambers",
      cat: pl ? "❄️ Chłodzenie i komora" : "❄️ Cooling & Chamber",
      title: pl ? "❄️ Chłodzenie (Part / Aux / Chamber Fan) i Zarządzanie Komorą" : "❄️ Cooling (Part / Aux / Chamber Fan) & Chamber Control",
      headers: pl ? ["Wentylator / Strefa", "Zalecenia per materiał", "Typowe pułapki i efekty"] : ["Fan / Zone", "Per-Material Setting", "Common Traps & Effects"],
      rows: pl ? [
        ["Part Cooling Fan (Głowica)", "PLA 100% • PETG 25–50% • ABS/ASA 10–25%", "Zbyt mocny nawiew na PETG/ABS powoduje słaby zgrzew i rozwarstwianie przy obciążeniu."],
        ["Aux Fan (Boczny P1S/X1C)", "PLA/PETG duże płaskie: 0% • Małe detale: 40–70%", "Najczęstszy winowajca podwijania lewego narożnika płyty w P1S/X1C! Wyłączaj dla pudełek i Gridfinity."],
        ["Chamber Exhaust Fan", "PLA 70–100% (otwarte drzwi) • ABS/ASA 0–20%", "Dla PLA trzymaj komorę <38°C (chroni przed heat creep); dla ABS/ASA nie wyciągaj ciepła w trakcie druku."],
        ["No Cooling First Layers", "PLA: 1 warstwa • PETG/ABS: 2–3 warstwy", "Ciepła pierwsza warstwa wtapia się w płytę PEI — koniec z odklejaniem drobnych elementów!"],
        ["Slow Down for Better Cooling", "Min layer time: PLA 6–8s • PETG 10–12s", "Automatycznie zwalnia na czubkach wieżyczek, uszach figurek i cienkich słupkach, żeby nie topiły się w glut."],
        ["Preheat Komory (ABS/ASA/PC)", "Stół 100°C przez 15–20 min przed startem", "Rozgrzewa wnętrze P1S/X1C do 45–55°C — drastycznie ogranicza skurcz i pękanie wysokich części!"],
      ] : [
        ["Part Cooling Fan (Toolhead)", "PLA 100% • PETG 25–50% • ABS/ASA 10–25%", "Excessive cooling on PETG/ABS causes weak layer bonds and delamination under load."],
        ["Aux Fan (Left P1S/X1C)", "Large flat PLA/PETG: 0% • Fine details: 40–70%", "#1 culprit behind left-corner warping on P1S/X1C! Turn OFF for boxes and Gridfinity bins."],
        ["Chamber Exhaust Fan", "PLA 70–100% (open door) • ABS/ASA 0–20%", "Keep chamber <38C for PLA (prevents heat creep); don't dump heat during ABS/ASA prints."],
        ["No Cooling First Layers", "PLA: 1 layer • PETG/ABS: 2–3 layers", "Warm first layers bond deeply into PEI — stops small parts from popping loose early!"],
        ["Slow Down for Better Cooling", "Min layer time: PLA 6–8s • PETG 10–12s", "Auto-slows narrow spires, figurine ears, and thin posts so they solidify before the next layer."],
        ["Chamber Heat-Soak (ABS/ASA/PC)", "Bed at 100C for 15–20 min before print", "Warms P1S/X1C enclosure to 45–55C — dramatically cuts warping and layer splitting on tall parts!"],
      ],
    },
    {
      id: "drying_storage",
      cat: pl ? "💧 Suszenie i mag." : "💧 Drying & Storage",
      title: pl ? "💧 Suszenie filamentów, objawy wilgoci i przechowywanie szpul" : "💧 Filament Drying, Moisture Symptoms & Spool Storage",
      headers: pl ? ["Temat / Materiał", "Temperatura i czas", "Na co uważać"] : ["Topic / Material", "Temp & Duration", "Watch Out For"],
      rows: pl ? [
        ["Objawy mokrej szpuli", "Trzaski przy dyszy • nitki • matowe bąble", "Mokre PLA robi się kruche (pęka w rurce PTFE AMS!); mokry PETG/TPU tworzy włosy i porowatą skórkę."],
        ["PLA / PLA Matte / Silk", "50–55°C przez 4–8 godzin", "NIE przekraczaj 55°C — zwoje PLA miękną (~60°C) i potrafią się skleić na szpuli!"],
        ["PETG / PETG HF / PCTG", "65°C przez 6–8 godzin", "NOWA fabrycznie zafoliowana szpula PETG często bywa wilgotna — zawsze warto dosuszyć przed dużym drukiem!"],
        ["TPU 95A / ABS / ASA", "TPU 55–65°C (8h) • ABS/ASA 75–80°C (6–8h)", "TPU pije wodę w kilka godzin na otwartym powietrzu — przy długich wydrukach podawaj wprost z suszarki."],
        ["PA6-CF / PAHT-CF / PC", "80–85°C przez 8–12 godzin", "Używaj szpul High-Temp (nie zwykłych Bambu PLA max 70°C!) i drukuj prosto z podgrzewanego dryboxa."],
        ["Magazynowanie & Silikagel", "Worki próżniowe / AMS <15–20% RH", "Pomarańczowy silikagel (bez kobaltu!) łatwo zregenerujesz w piekarniku/suszarcę w 100°C; zapisuj suszenia w SpoolPilot!"],
      ] : [
        ["Wet filament symptoms", "Popping/hissing • heavy stringing • fuzzy blobs", "Wet PLA turns brittle (snaps inside AMS PTFE tubes!); wet PETG/TPU creates strings and rough zits."],
        ["PLA / PLA Matte / Silk", "50–55C for 4–8 hours", "NEVER exceed 55C — PLA softens near 60C and strands can fuse together on the spool!"],
        ["PETG / PETG HF / PCTG", "65C for 6–8 hours", "Even brand-new factory-sealed PETG often arrives damp — dry before critical prints!"],
        ["TPU 95A / ABS / ASA", "TPU 55–65C (8h) • ABS/ASA 75–80C (6–8h)", "TPU absorbs moisture in hours in open air — feed straight from a heated drybox for long prints."],
        ["PA6-CF / PAHT-CF / PC", "80–85C for 8–12 hours", "Requires High-Temp spools (standard Bambu reusable spools max out at 70C!) and drybox feeding."],
        ["Storage & Desiccant", "Vacuum bags / AMS <15–20% RH", "Orange (cobalt-free!) indicating silica gel recharges cleanly; log every cycle in SpoolPilot Drying History!"],
      ],
      tip: pl
        ? "Rejestruj każde suszenie w SpoolPilot (Szpule → Historia suszenia) — aplikacja policzy, kiedy szpula ponownie wymaga dosuszenia!"
        : "Log every drying cycle in SpoolPilot (Spools → Drying History) — the app automatically tracks when each spool gets damp again!",
    },
    {
      id: "orca_vs_bambu",
      cat: pl ? "🐋 Orca vs Bambu" : "🐋 Orca vs Bambu",
      title: pl ? "🐋 Bambu Studio vs OrcaSlicer — Różnice, Kalibracje i Kiedy Który" : "🐋 Bambu Studio vs OrcaSlicer — Key Differences & When to Use Which",
      headers: pl ? ["Obszar", "Bambu Studio", "OrcaSlicer"] : ["Area", "Bambu Studio", "OrcaSlicer"],
      rows: pl ? [
        ["Integracja MakerWorld & Cloud", "Natywna (1-klik .3mf + profile + Bambu Handy)", "Działa świetnie w LAN-Only i przez Network Plugin (część nowych firmware wymaga trybu Developer/LAN)."],
        ["Wbudowane testy kalibracji", "Flow Dynamics (PA) + Flow Rate (podstawowe)", "Pełen zestaw: Temp Tower, Flow Pass 1 & 2, PA Pattern/Tower, Retraction, Tolerance, Max Flow, VFA!"],
        ["Zaawansowane ściany i szwy", "Scarf Seam, Arachne, Precise Wall (stabilne)", "Dodatkowo: Small Area Flow Compensation, precyzyjne strojenie Scarf, Reverse on Odd, eksperymentalne ulepszenia."],
        ["Wsparcie dla innych drukarek", "Głównie Bambu Lab + podstawowe profile", "Pierwszorzędne profile Klipper, Voron, Prusa, Creality, Elegoo, Flashforge i Bambu w jednym programie."],
        ["Eksport profili ze SpoolPilot", "Bezpośredni Sync profili filamentów (1 klik)", "Pełny eksport JSON/profile — identyczne K-Factor i Flow Ratio przeniesiesz między oba slicery!"],
      ] : [
        ["MakerWorld & Cloud Sync", "Native (1-click .3mf + profiles + Bambu Handy)", "Works great over LAN-Only / Network Plugin (newer Bambu firmware may require LAN Developer mode)."],
        ["Built-in Calibration Suite", "Flow Dynamics (PA) + Flow Rate basics", "Complete built-in suite: Temp Tower, Flow Pass 1 & 2, PA Pattern, Retraction, Tolerance, Max Flow, VFA!"],
        ["Advanced Walls & Seams", "Scarf Seam, Arachne, Precise Wall (rock-solid)", "Adds Small Area Flow Compensation, granular Scarf tuning, and bleeding-edge extrusion features."],
        ["Multi-Brand Fleet Support", "Bambu Lab first + basic third-party profiles", "First-class Klipper, Voron, Prusa, Creality, Elegoo, Flashforge & Bambu in one unified slicer."],
        ["SpoolPilot Profile Sync", "1-click direct filament profile export", "Full JSON/profile export — carry identical K-Factor & Flow Ratio across both slicers seamlessly!"],
      ],
    },
    {
      id: "batch_farm",
      cat: pl ? "🏭 Druk seryjny" : "🏭 Batch & Costing",
      title: pl ? "🏭 Druk seryjny, Auto-Refill AMS i Wycena Wydruków" : "🏭 Batch Production, AMS Auto-Refill & Accurate Print Pricing",
      headers: pl ? ["Technika produkcji", "Ustawienie / Wzór", "Jak zwiększyć zysk i niezawodność"] : ["Production Technique", "Setting / Formula", "How to Boost Reliability & Margin"],
      rows: pl ? [
        ["AMS Filament Backup (Auto-Refill)", "Device → AMS Settings → Auto-Refill ON", "Załaduj 2 szpule IDENTYCZNEGO typu i koloru (np. końcówka 80g + nowa 1kg) — drukarka sama przełączy bez przestoju!"],
        ["Batching wielokolorowy", "Klony (Ctrl+K) 6–12× na jednej płycie", "Tyle samo poopu AMS dla 10 sztuk co dla 1 — koszt jednostkowy spada nawet o 60%!"],
        ["Kolejność By Object (Serie)", "Others → Print sequence: By object", "Jeśli 1 element się odklei, reszta stołu jest bezpieczna (a przejazdy nie zostawiają nitek)."],
        ["Kalkulacja wyceny zlecenia", "(Filament + Purge + Prąd) × 1.15–1.25 + praca", "Zawsze doliczaj 15–20% rezerwy na nieudane próby, zużycie dyszy/PEI i czas przygotowania pliku."],
        ["Zabezpieczenie przed brakiem", "SpoolPilot → Planer zakupów + Statystyki", "Sprawdzaj prognozę dni do końca szpuli zanim odpalisz serię na noc, żeby nie utknąć w połowie zlecenia."],
      ] : [
        ["AMS Filament Backup (Auto-Refill)", "Device → AMS Settings → Auto-Refill ON", "Load 2 spools with IDENTICAL type & color (e.g. 80g tail + fresh 1kg) — auto-switches seamlessly overnight!"],
        ["Multicolor Batching", "Clone (Ctrl+K) 6–12x on a single plate", "Exact same AMS purge waste for 10 units as for 1 — drops per-unit cost by up to 60%!"],
        ["Sequential Batching", "Others → Print sequence: By object", "If one piece detaches, earlier finished pieces stay untouched and travel stringing disappears."],
        ["Job Quote Formula", "(Filament + Purge + Power) × 1.15–1.25 + labor", "Always include 15–20% failure/wear margin for nozzles, PEI plates, and slicing/prep time."],
        ["Stockout Prevention", "SpoolPilot → Smart Restock Planner", "Check predicted days-left before launching overnight batches so you never stall mid-order."],
      ],
    },
    {
      id: "error_codes",
      cat: pl ? "🚨 Kody HMS i Zatory" : "🚨 HMS & Clogs",
      title: pl ? "🚨 Najczęstsze kody błędów Bambu (HMS) i Cold Pull krok po kroku" : "🚨 Common Bambu HMS Error Codes & Step-by-Step Cold Pull",
      headers: pl ? ["Kod HMS / Problem", "Przyczyna", "Szybka naprawa"] : ["HMS Code / Issue", "Root Cause", "Fast Fix"],
      rows: pl ? [
        ["HMS 0700 (AMS Overload / Pullback)", "Zbyt ciasny łuk PTFE, zaklinowana szpula lub karton", "Sprawdź rurki PTFE pod kątem przetarć, załóż adapter na kartonową szpulę i upewnij się, że nic nie haczy."],
        ["HMS 0300 (Bed Level / Nozzle Force)", "Resztka plastiku na czubku dyszy lub krzywa płyta", "Rozgrzej dyszę do 200°C, przetrzyj mosiężną szczotką / silikonowym wiperem i sprawdź ułożenie płyty PEI."],
        ["HMS 1200 (Filament Cutter Stuck)", "Stępione ostrze lub zablokowana dźwignia noża", "Wyjmij rurkę PTFE, cofnij dźwignię ręcznie; wymieniaj tanie ostrze cutter blade co ~5000 zmian koloru!"],
        ["HMS 0C00 (Nozzle Temp / Sensor)", "Luźna wtyczka termistora / grzałki hotendu", "Wyłącz drukarkę, sprawdź wtyczki hotendu w głowicy (w A1 sprawdź styki za klipsem szybkozłączki)."],
        ["Cold Pull (Czyszczenie zatoru)", "250°C (wsuń PLA) → schłódź do 95°C → pociągnij!", "Wyciąga spalone drobinki i resztki CF/PETG prosto z wnętrza dyszy — powtórz 2× aż końcówka będzie idealnie czysta."],
        ["Przetarte rurki PTFE", "Filament ślizga się po ostrym zgięciu po ~500–800h", "Zawsze trzymaj zapasową rurkę PTFE 4×2.5 mm — przetarta rurka powoduje losowe błędy podawania AMS!"],
      ] : [
        ["HMS 0700 (AMS Overload / Pullback)", "Tight PTFE bend, tangled spool, or cardboard rim", "Check PTFE tubes for wear, slip plastic rim adapters onto cardboard spools, and clear snagging."],
        ["HMS 0300 (Bed Level / Nozzle Force)", "Plastic ooze on nozzle tip or misaligned plate", "Heat nozzle to 200C, clean tip/silicone wiper, and re-seat the build plate against rear alignment tabs."],
        ["HMS 1200 (Filament Cutter Stuck)", "Dull cutter blade or jammed lever", "Release PTFE, wiggle cutter lever free; replace the cheap cutter blade every ~5,000 AMS swaps!"],
        ["HMS 0C00 (Nozzle Temp / Sensor)", "Loose hotend thermistor / heater connector", "Power off printer and firmly re-seat hotend plugs (on A1 check the magnetic quick-swap contacts)."],
        ["Cold Pull (Unclogging Nozzle)", "250C (push PLA) → cool to 95C → firm pull!", "Extracts burnt debris and stray CF/PETG particles right out of the nozzle — repeat 2x until tip is spotless."],
        ["Worn PTFE Tubes", "Abrasive filament wears bends after ~500–800h", "Keep spare 4×2.5 mm PTFE tubing on hand — worn tubes trigger random AMS feed/retract failures!"],
      ],
      warn: pl
        ? "Zanim odkręcisz cokolwiek przy elektronice głowicy (wtyczki termistora/wentylatora), ZAWSZE wyłącz zasilacz z tyłu drukarki!"
        : "Before unplugging any toolhead thermistor or fan cable, ALWAYS flip the rear power switch OFF first!",
    },
    ...(typeof window.getExtraStudioCheatSheetsData === "function" ? window.getExtraStudioCheatSheetsData(pl) : []),
  ];
}

function _getSavedStudioGuideIds() {
  try {
    const raw = JSON.parse(localStorage.getItem("sp_saved_studio_guides") || "[]");
    return new Set(Array.isArray(raw) ? raw.map(String) : []);
  } catch (_) {
    return new Set();
  }
}

window.toggleSaveStudioGuide = (id) => {
  const saved = _getSavedStudioGuideIds();
  const key = String(id || "");
  if (!key) return;
  if (saved.has(key)) saved.delete(key);
  else saved.add(key);
  try {
    localStorage.setItem("sp_saved_studio_guides", JSON.stringify([...saved]));
  } catch (err) {
    console.debug("Failed to save studio guides to localStorage:", err);
  }
  renderStudioCheatSheets();
};

window.copyStudioGuideCard = async (id) => {
  const pl = isPlLang();
  const s = getStudioCheatSheetsData(pl).find((x) => x.id === id);
  if (!s) return;
  const lines = [
    s.title,
    ...s.rows.map((r) => `• ${r[0]}: ${r[1]} — ${r[2]}`),
    ...(s.tip ? [`💡 ${s.tip}`] : []),
    ...(s.warn ? [`⚠️ ${s.warn}`] : []),
  ];
  try {
    await navigator.clipboard.writeText(lines.join("\n"));
    toast(pl ? "📋 Skopiowano poradnik do schowka!" : "📋 Guide copied to clipboard!");
  } catch (_) {
    prompt(pl ? "Skopiuj poradnik:" : "Copy guide:", lines.join("\n"));
  }
};

window.setStudioCsGroup = (grpId) => {
  state._studioCsGroup = grpId || "all";
  state._studioCsCat = "all";
  renderStudioCheatSheets();
};

window.setStudioCsCat = (catId) => {
  state._studioCsCat = catId || "all";
  renderStudioCheatSheets();
};

window.toggleStudioGuideCalcs = (forceOpen) => {
  const box = $("#studio-cs-calcs");
  if (!box) return;
  const open = typeof forceOpen === "boolean" ? forceOpen : box.classList.contains("hidden");
  box.classList.toggle("hidden", !open);
  if (open) {
    $("#studio-cs-diag")?.classList.add("hidden");
    renderStudioGuideCalcs();
  }
  $("#btn-studio-cs-calcs")?.classList.toggle("btn-primary", open);
  $("#btn-studio-cs-calcs")?.classList.toggle("btn-secondary", !open);
  if (open) {
    $("#btn-studio-cs-diag")?.classList.remove("btn-primary");
    $("#btn-studio-cs-diag")?.classList.add("btn-secondary");
  }
};

window.toggleStudioPrintDoctor = (forceOpen) => {
  const box = $("#studio-cs-diag");
  if (!box) return;
  const open = typeof forceOpen === "boolean" ? forceOpen : box.classList.contains("hidden");
  box.classList.toggle("hidden", !open);
  if (open) {
    $("#studio-cs-calcs")?.classList.add("hidden");
    renderStudioPrintDoctor();
  }
  $("#btn-studio-cs-diag")?.classList.toggle("btn-primary", open);
  $("#btn-studio-cs-diag")?.classList.toggle("btn-secondary", !open);
  if (open) {
    $("#btn-studio-cs-calcs")?.classList.remove("btn-primary");
    $("#btn-studio-cs-calcs")?.classList.add("btn-secondary");
  }
};

window.selectStudioDiagSymptom = (id) => {
  state._studioDiagSymptom = id;
  renderStudioPrintDoctor();
};

window.selectStudioDiagMat = (mat) => {
  state._studioDiagMat = mat;
  renderStudioPrintDoctor();
};

window.jumpToDiagGuide = (guideId) => {
  if (!guideId) return;
  const srch = $("#studio-cs-search");
  if (srch) srch.value = "";
  state._studioCsGroup = "all";
  state._studioCsCat = guideId;
  renderStudioCheatSheets();
  const bodyEl = $("#studio-cs-body");
  if (bodyEl && typeof bodyEl.scrollIntoView === "function") {
    bodyEl.scrollIntoView({ behavior: "smooth", block: "start" });
  }
};

window.renderStudioPrintDoctor = () => {
  const box = $("#studio-cs-diag");
  if (!box) return;
  const pl = isPlLang();
  const items = typeof window.getStudioPrintDoctorData === "function" ? window.getStudioPrintDoctorData(pl) : [];
  if (!items.length) return;
  const selId = state._studioDiagSymptom && items.some((x) => x.id === state._studioDiagSymptom) ? state._studioDiagSymptom : items[0].id;
  const selMat = state._studioDiagMat || "PLA";
  const cur = items.find((x) => x.id === selId) || items[0];
  const mats = ["PLA", "PETG", "ABS", "TPU", "CF"];
  const matLabels = { PLA: "PLA", PETG: "PETG", ABS: "ABS/ASA", TPU: "TPU", CF: "PA/CF" };
  box.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px">
      <strong style="font-size:0.86rem">🩺 ${pl ? "Print Doctor — Interaktywna Diagnostyka Wad Wydruku (12 problemów)" : "Print Doctor — Interactive 3D Defect Troubleshooter (12 defects)"}</strong>
      <button type="button" class="btn btn-ghost btn-sm" onclick="toggleStudioPrintDoctor(false)">✕</button>
    </div>
    <div class="cs-diag-grid">
      ${items
        .map(
          (it) =>
            `<button type="button" class="cs-diag-chip${it.id === selId ? " active" : ""}" onclick="selectStudioDiagSymptom('${esc(it.id)}')">${it.icon} ${esc(it.label)}</button>`
        )
        .join("")}
    </div>
    <div class="cs-diag-mats">
      <span class="muted-line" style="font-size:0.74rem">${pl ? "Filament:" : "Material:"}</span>
      ${mats
        .map(
          (m) =>
            `<button type="button" class="cs-diag-mat-btn${m === selMat ? " active" : ""}" onclick="selectStudioDiagMat('${m}')">${matLabels[m]}</button>`
        )
        .join("")}
    </div>
    <div class="cs-diag-card">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
        <strong style="font-size:0.86rem">${cur.icon} ${esc(cur.label)} — ${pl ? "Plan naprawy w 3 krokach" : "3-Step Actionable Fix"}</strong>
        ${
          cur.guideId
            ? `<button type="button" class="btn btn-secondary btn-sm" onclick="jumpToDiagGuide('${esc(cur.guideId)}')">📘 ${pl ? "Otwórz pełny poradnik" : "Open full guide"}</button>`
            : ""
        }
      </div>
      <ol class="cs-diag-steps">
        ${(cur.base || []).map((step) => `<li>${esc(step)}</li>`).join("")}
      </ol>
      ${cur.byMat && cur.byMat[selMat] ? `<div class="cs-diag-mat-note">🎯 ${esc(cur.byMat[selMat])}</div>` : ""}
    </div>`;
};

window.renderStudioGuideCalcs = () => {
  const box = $("#studio-cs-calcs");
  if (!box) return;
  const pl = isPlLang();
  const bolts = window.STUDIO_BOLT_TABLE || {};
  const boltKeys = Object.keys(bolts);
  const mats = window.STUDIO_MATERIAL_COMPARE || {};
  const matKeys = Object.keys(mats);
  const rawCostKg = Number(state.dashboard?.settings?.default_cost_per_kg);
  const defCostKg = Number.isFinite(rawCostKg) && rawCostKg > 0 ? Math.max(1, Math.round(rawCostKg)) : 85;
  const ids = [
    "cs-flow-mode", "cs-flow-spool", "cs-flow-old", "cs-flow-mod", "cs-flow-exp", "cs-flow-meas",
    "cs-vol-w", "cs-vol-h", "cs-vol-s",
    "cs-noz-sel", "cs-bolt-sel",
    "cs-ams-model", "cs-ams-purge", "cs-ams-copies", "cs-ams-price",
    "cs-cmp-a", "cs-cmp-b",
  ];
  const prev = Object.assign({}, state._studioCalcVals || {});
  ids.forEach((id) => {
    const el = document.getElementById(id);
    if (el && el.value !== "") prev[id] = el.value;
  });
  state._studioCalcVals = prev;
  const valOf = (id, fallback) => (prev[id] !== undefined && prev[id] !== "" ? prev[id] : String(fallback));
  const curFlowMode = valOf("cs-flow-mode", "tile_bambu");
  const curFlowSpool = valOf("cs-flow-spool", "");
  const activeSpoolsForCalc = (state.dashboard?.spools || []).filter((s) => !s.archived);
  box.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px">
      <strong style="font-size:0.86rem">🧮 ${pl ? "Szybkie Kalkulatory 3D (6 narzędzi — Bambu Studio / OrcaSlicer)" : "Quick 3D Slicer & Hardware Calculators (6 tools)"}</strong>
      <button type="button" class="btn btn-ghost btn-sm" onclick="toggleStudioGuideCalcs(false)">✕</button>
    </div>
    <div class="cs-calc-grid">
      <div class="cs-calc-box">
        <h4>🎯 ${pl ? "Kalibracja Flow Ratio + Zapis na szpuli" : "Flow Ratio Calibration + Save to Spool"}</h4>
        <div class="cs-calc-row" style="grid-template-columns:repeat(2,minmax(0,1fr));margin-bottom:6px">
          <label style="min-width:0">${pl ? "Metoda" : "Method"}
            <select id="cs-flow-mode" class="input" style="width:100%;min-width:0" onchange="onPcFlowCalcModeOrSpoolChange('mode')">
              <option value="tile_bambu"${curFlowMode === "tile_bambu" ? " selected" : ""}>${pl ? "Płytki Bambu / Orca Pass 1–2 (%)" : "Bambu / Orca Tiles Pass 1–2 (%)"}</option>
              <option value="tile_yolo"${curFlowMode === "tile_yolo" ? " selected" : ""}>${pl ? "OrcaSlicer YOLO (±0.0X)" : "OrcaSlicer YOLO (±0.0X)"}</option>
              <option value="wall"${curFlowMode === "wall" ? " selected" : ""}>${pl ? "Suwmiarka (ścianka mm)" : "Caliper (wall mm)"}</option>
            </select>
          </label>
          <label style="min-width:0">${pl ? "Szpula (opcj.)" : "Spool (opt.)"}
            <select id="cs-flow-spool" class="input" style="width:100%;min-width:0" onchange="onPcFlowCalcModeOrSpoolChange('spool')">
              <option value="">${pl ? "— Wybierz szpulę —" : "— Select spool —"}</option>
              ${activeSpoolsForCalc.map((s) => `<option value="${Number(s.id)}"${String(s.id) === String(curFlowSpool) ? " selected" : ""}>#${Number(s.id)} ${esc(s.brand || "")} ${esc(s.material || "")} ${esc(s.color_name || "")}${s.flow_ratio != null ? ` (${fmtFlowRatio(s.flow_ratio)})` : ""}</option>`).join("")}
            </select>
          </label>
        </div>
        <div class="cs-calc-row" id="cs-flow-inputs-tile" style="${curFlowMode === "wall" ? "display:none" : "grid-template-columns:repeat(2,minmax(0,1fr))"}">
          <label style="min-width:0">${pl ? "Stary Flow" : "Old Flow"}<input id="cs-flow-old" type="number" min="0.5" max="1.5" step="0.001" value="${esc(valOf("cs-flow-old", "0.98"))}" class="input" style="width:100%;min-width:0" oninput="updateStudioGuideCalcs()" /></label>
          <label id="cs-flow-mod-lbl" style="min-width:0">${curFlowMode === "tile_yolo" ? (pl ? "Korekta YOLO (np. -0.03)" : "YOLO Step (e.g. -0.03)") : (pl ? "Płytka Pass 1/2 (np. -5)" : "Tile Pass 1/2 (e.g. -5)")}<input id="cs-flow-mod" type="number" step="${curFlowMode === "tile_yolo" ? "0.005" : "1"}" value="${esc(valOf("cs-flow-mod", curFlowMode === "tile_yolo" ? "-0.02" : "-5"))}" class="input" style="width:100%;min-width:0" oninput="updateStudioGuideCalcs()" /></label>
        </div>
        <div class="cs-calc-row" id="cs-flow-inputs-wall" style="${curFlowMode === "wall" ? "" : "display:none"}">
          <label>${pl ? "Stary Flow" : "Old Flow"}<input id="cs-flow-old-wall" type="number" min="0.5" max="1.5" step="0.001" value="${esc(valOf("cs-flow-old", "0.98"))}" class="input" oninput="document.getElementById('cs-flow-old').value=this.value;updateStudioGuideCalcs()" /></label>
          <label>${pl ? "Wzór (mm)" : "Target (mm)"}<input id="cs-flow-exp" type="number" min="0.05" step="0.01" value="${esc(valOf("cs-flow-exp", "0.84"))}" class="input" oninput="updateStudioGuideCalcs()" /></label>
          <label>${pl ? "Zmierz. (mm)" : "Meas. (mm)"}<input id="cs-flow-meas" type="number" min="0.05" step="0.01" value="${esc(valOf("cs-flow-meas", "0.86"))}" class="input" oninput="updateStudioGuideCalcs()" /></label>
        </div>
        <div style="display:flex;align-items:center;gap:6px;margin-top:6px;flex-wrap:wrap">
          <div id="cs-flow-res" class="cs-calc-res" style="margin-top:0;flex:1">—</div>
          <button type="button" class="btn btn-primary btn-sm" onclick="saveCalculatedFlowToSpoolPc()">💾 ${pl ? "Zapisz na szpuli" : "Save to Spool"}</button>
        </div>
      </div>
      <div class="cs-calc-box">
        <h4>⚡ ${pl ? "Max Volumetric Speed (mm³/s)" : "Volumetric Flow Speed (mm³/s)"}</h4>
        <div class="cs-calc-row">
          <label>${pl ? "Szer. (mm)" : "Width (mm)"}<input id="cs-vol-w" type="number" min="0.05" step="0.02" value="${esc(valOf("cs-vol-w", "0.42"))}" class="input" oninput="updateStudioGuideCalcs()" /></label>
          <label>${pl ? "Warstwa" : "Layer"}<input id="cs-vol-h" type="number" min="0.04" step="0.02" value="${esc(valOf("cs-vol-h", "0.20"))}" class="input" oninput="updateStudioGuideCalcs()" /></label>
          <label>${pl ? "Pręd. mm/s" : "Speed mm/s"}<input id="cs-vol-s" type="number" min="1" step="10" value="${esc(valOf("cs-vol-s", "200"))}" class="input" oninput="updateStudioGuideCalcs()" /></label>
        </div>
        <div id="cs-vol-res" class="cs-calc-res">—</div>
      </div>
      <div class="cs-calc-box">
        <h4>🔩 ${pl ? "Dobór warstwy pod dyszę" : "Nozzle & Layer Height Advisor"}</h4>
        <select id="cs-noz-sel" class="input" onchange="updateStudioGuideCalcs()">
          <option value="0.2"${valOf("cs-noz-sel", "0.4") === "0.2" ? " selected" : ""}>0.2 mm (${pl ? "Figurki / Mikrotekst" : "Miniatures / Micro text"})</option>
          <option value="0.4"${valOf("cs-noz-sel", "0.4") === "0.4" ? " selected" : ""}>0.4 mm (${pl ? "Uniwersalna" : "All-round standard"})</option>
          <option value="0.6"${valOf("cs-noz-sel", "0.4") === "0.6" ? " selected" : ""}>0.6 mm (${pl ? "Szybki druk / CF / Gridfinity" : "Fast draft / CF / Gridfinity"})</option>
          <option value="0.8"${valOf("cs-noz-sel", "0.4") === "0.8" ? " selected" : ""}>0.8 mm (${pl ? "Wazy / Gigantyczne formy" : "Vases / Heavy molds"})</option>
        </select>
        <div id="cs-noz-res" class="cs-calc-res">—</div>
      </div>
      <div class="cs-calc-box">
        <h4>📏 ${pl ? "Otwory pod śruby i inserty M2–M6" : "Metric Bolt & Heat-Set Insert Holes"}</h4>
        <select id="cs-bolt-sel" class="input" onchange="updateStudioGuideCalcs()">
          ${boltKeys.map((k) => `<option value="${esc(k)}"${k === valOf("cs-bolt-sel", "M3") ? " selected" : ""}>${esc(k)}</option>`).join("")}
        </select>
        <div id="cs-bolt-res" class="cs-calc-res">—</div>
      </div>
      <div class="cs-calc-box">
        <h4>🎨 ${pl ? "Symulator AMS Batch & Purge (Poop)" : "AMS Batch & Purge (Poop) Simulator"}</h4>
        <div class="cs-calc-row" style="grid-template-columns:repeat(4,minmax(0,1fr))">
          <label>${pl ? "Model (g)" : "Model (g)"}<input id="cs-ams-model" type="number" min="1" step="5" value="${esc(valOf("cs-ams-model", "25"))}" class="input" oninput="updateStudioGuideCalcs()" /></label>
          <label>${pl ? "Purge (g)" : "Purge (g)"}<input id="cs-ams-purge" type="number" min="0" step="5" value="${esc(valOf("cs-ams-purge", "60"))}" class="input" oninput="updateStudioGuideCalcs()" /></label>
          <label>${pl ? "Szt./płyta" : "Copies"}<input id="cs-ams-copies" type="number" min="1" max="50" step="1" value="${esc(valOf("cs-ams-copies", "6"))}" class="input" oninput="updateStudioGuideCalcs()" /></label>
          <label>${pl ? "Cena/kg" : "Cost/kg"}<input id="cs-ams-price" type="number" min="1" step="5" value="${esc(valOf("cs-ams-price", defCostKg))}" class="input" oninput="updateStudioGuideCalcs()" /></label>
        </div>
        <div id="cs-ams-res" class="cs-calc-res">—</div>
      </div>
      <div class="cs-calc-box">
        <h4>⚖️ ${pl ? "Porównywarka Materiałów (A vs B)" : "Material Quick Comparator (A vs B)"}</h4>
        <div class="cs-calc-row" style="grid-template-columns:repeat(2,minmax(0,1fr))">
          <select id="cs-cmp-a" class="input" onchange="updateStudioGuideCalcs()">
            ${matKeys.map((k) => `<option value="${esc(k)}"${k === valOf("cs-cmp-a", "PLA Matte") ? " selected" : ""}>${esc(k)}</option>`).join("")}
          </select>
          <select id="cs-cmp-b" class="input" onchange="updateStudioGuideCalcs()">
            ${matKeys.map((k) => `<option value="${esc(k)}"${k === valOf("cs-cmp-b", "PETG HF") ? " selected" : ""}>${esc(k)}</option>`).join("")}
          </select>
        </div>
        <div id="cs-cmp-res"></div>
      </div>
    </div>`;
  updateStudioGuideCalcs();
};

window.onPcFlowCalcModeOrSpoolChange = (which) => {
  state._studioCalcVals = state._studioCalcVals || {};
  const modeEl = document.getElementById("cs-flow-mode");
  const spEl = document.getElementById("cs-flow-spool");
  if (which === "spool" && spEl && spEl.value) {
    const sp = (state.dashboard?.spools || []).find((x) => String(x.id) === String(spEl.value));
    if (sp) {
      const matUp = String(sp.material || "PLA").toUpperCase();
      const subUp = String(sp.subtype || "").toUpperCase();
      const defFl = sp.flow_ratio != null ? Number(sp.flow_ratio) : (matUp.includes("TPU") ? 1.0 : matUp.includes("PETG") ? (subUp.includes("HF") ? 0.94 : 0.95) : (matUp.includes("ABS") || matUp.includes("ASA")) ? 0.95 : 0.98);
      const oldTxt = fmtFlowRatio(defFl) || "0.98";
      state._studioCalcVals["cs-flow-old"] = oldTxt;
      if (document.getElementById("cs-flow-old")) document.getElementById("cs-flow-old").value = oldTxt;
      if (document.getElementById("cs-flow-old-wall")) document.getElementById("cs-flow-old-wall").value = oldTxt;
    }
  }
  if (which === "mode" && modeEl) {
    state._studioCalcVals["cs-flow-mode"] = modeEl.value;
    const modInp = document.getElementById("cs-flow-mod");
    const curMod = Number(modInp ? modInp.value : state._studioCalcVals["cs-flow-mod"]);
    if (modeEl.value === "tile_yolo" && (!Number.isFinite(curMod) || Math.abs(curMod) >= 0.5)) {
      state._studioCalcVals["cs-flow-mod"] = "-0.02";
      if (modInp) modInp.value = "-0.02";
    } else if (modeEl.value === "tile_bambu" && (!Number.isFinite(curMod) || (curMod !== 0 && Math.abs(curMod) < 0.5))) {
      state._studioCalcVals["cs-flow-mod"] = "-5";
      if (modInp) modInp.value = "-5";
    }
    window.renderStudioGuideCalcs();
    return;
  }
  window.updateStudioGuideCalcs();
};

window.saveCalculatedFlowToSpoolPc = async () => {
  const pl = isPlLang();
  const spId = document.getElementById("cs-flow-spool")?.value;
  if (!spId) {
    toast(pl ? "Najpierw wybierz szpulę z listy w kalkulatorze Flow Ratio." : "Select a spool in the Flow Ratio calculator first.", "error");
    return;
  }
  const fVal = Number(state._lastCalculatedFlowPc);
  if (!Number.isFinite(fVal) || fVal < 0.5 || fVal > 1.5) {
    toast(pl ? "Wyliczony Flow Ratio jest poza zakresem 0.50–1.50." : "Calculated Flow Ratio is outside 0.50–1.50.", "error");
    return;
  }
  try {
    const rounded = Number(fVal.toFixed(3));
    await api(`/api/spools/${encodeURIComponent(spId)}`, {
      method: "PATCH",
      body: JSON.stringify({ flow_ratio: rounded }),
    });
    state._studioCalcVals = state._studioCalcVals || {};
    state._studioCalcVals["cs-flow-old"] = fmtFlowRatio(rounded);
    state._studioCalcVals["cs-flow-mod"] = "0";
    if (document.getElementById("cs-flow-old")) document.getElementById("cs-flow-old").value = fmtFlowRatio(rounded);
    if (document.getElementById("cs-flow-old-wall")) document.getElementById("cs-flow-old-wall").value = fmtFlowRatio(rounded);
    if (document.getElementById("cs-flow-mod")) document.getElementById("cs-flow-mod").value = "0";
    if (document.getElementById("cs-flow-meas") && document.getElementById("cs-flow-exp")) {
      document.getElementById("cs-flow-meas").value = document.getElementById("cs-flow-exp").value;
      state._studioCalcVals["cs-flow-meas"] = document.getElementById("cs-flow-exp").value;
    }
    toast(pl ? `✅ Zapisano Flow Ratio ${fmtFlowRatio(rounded)} na szpuli #${spId} i zaktualizowano profil Slicera!` : `✅ Saved Flow Ratio ${fmtFlowRatio(rounded)} to spool #${spId} & synced slicer preset!`);
    await loadDashboard();
    window.renderStudioGuideCalcs();
  } catch (err) {
    toast(err.message || "Flow save failed", "error");
  }
};

window.importBambuStudioCalibrations = async () => {
  const pl = isPlLang();
  try {
    const res = await api("/api/studio/import-calibrations", { method: "POST" });
    if (res.updated_count > 0) {
      toast(
        pl
          ? `🎯 Zaimportowano kalibracje Flow/PA K na ${res.updated_count} szpul(e) z Bambu Studio!`
          : `🎯 Imported Flow/PA K calibrations onto ${res.updated_count} spool(s) from Bambu Studio!`
      );
      await loadDashboard();
      await loadBambuStudioTab();
    } else {
      toast(
        pl
          ? `Brak nowych dopasowanych kalibracji w BambuStudio.conf (przeskanowano: ${res.total_calibrations_scanned || 0}).`
          : `No new matching calibrations found in BambuStudio.conf (scanned: ${res.total_calibrations_scanned || 0}).`
      );
    }
  } catch (err) {
    toast(err.message || "Calibration import error", "error");
  }
};

window.updateStudioGuideCalcs = () => {
  const pl = isPlLang();
  state._studioCalcVals = state._studioCalcVals || {};
  [
    "cs-flow-mode", "cs-flow-spool", "cs-flow-old", "cs-flow-mod", "cs-flow-exp", "cs-flow-meas",
    "cs-vol-w", "cs-vol-h", "cs-vol-s",
    "cs-noz-sel", "cs-bolt-sel",
    "cs-ams-model", "cs-ams-purge", "cs-ams-copies", "cs-ams-price",
    "cs-cmp-a", "cs-cmp-b",
  ].forEach((id) => {
    const el = document.getElementById(id);
    if (el && el.value !== "") state._studioCalcVals[id] = el.value;
  });
  const posNum = (id, fallback, minVal = 0.01) => {
    const raw = document.getElementById(id)?.value;
    if (raw === undefined || raw === "") return fallback;
    const n = Number(raw);
    return Number.isFinite(n) && n >= minVal ? n : Math.max(minVal, fallback);
  };
  const anyNum = (id, fallback) => {
    const raw = document.getElementById(id)?.value;
    if (raw === undefined || raw === "") return fallback;
    const n = Number(raw);
    return Number.isFinite(n) ? n : fallback;
  };
  const nonNegNum = (id, fallback) => {
    const raw = document.getElementById(id)?.value;
    if (raw === undefined || raw === "") return fallback;
    const n = Number(raw);
    return Number.isFinite(n) && n >= 0 ? n : fallback;
  };
  const flowMode = document.getElementById("cs-flow-mode")?.value || "tile_bambu";
  let fOld = posNum(flowMode === "wall" ? "cs-flow-old-wall" : "cs-flow-old", 0.98, 0.1);
  if (fOld >= 50 && fOld <= 150) fOld = fOld / 100.0;
  let fRawNew = fOld;
  if (flowMode === "tile_bambu") {
    const modPct = anyNum("cs-flow-mod", -5);
    fRawNew = (fOld * (100.0 + modPct)) / 100.0;
  } else if (flowMode === "tile_yolo") {
    const modStep = anyNum("cs-flow-mod", -0.02);
    fRawNew = fOld + modStep;
  } else {
    const fExp = posNum("cs-flow-exp", 0.84, 0.05);
    const fMeas = posNum("cs-flow-meas", 0.84, 0.05);
    fRawNew = (fOld * fExp) / fMeas;
  }
  const fNew = Math.max(0.5, Math.min(1.5, fRawNew));
  state._lastCalculatedFlowPc = Number(fNew.toFixed(3));
  if ($("#cs-flow-res")) {
    const diffPct = ((fNew / Math.max(0.1, fOld) - 1) * 100).toFixed(1);
    $("#cs-flow-res").textContent = pl
      ? `Nowy Flow Ratio: ${fNew.toFixed(3)} (${Number(diffPct) >= 0 ? "+" : ""}${diffPct}%)`
      : `New Flow Ratio: ${fNew.toFixed(3)} (${Number(diffPct) >= 0 ? "+" : ""}${diffPct}%)`;
  }

  const vw = posNum("cs-vol-w", 0.42, 0.05);
  const vh = posNum("cs-vol-h", 0.2, 0.04);
  const vs = posNum("cs-vol-s", 200, 1);
  const vol = vw * vh * vs;
  const volNote =
    vol <= 3.5
      ? pl ? "✅ OK nawet dla TPU" : "✅ Safe even for TPU"
      : vol <= 14
      ? pl ? "✅ OK dla PLA i PETG" : "✅ Safe for PLA & PETG"
      : vol <= 21
      ? pl ? "⚡ OK dla PLA Basic / PETG HF" : "⚡ OK for PLA Basic / PETG HF"
      : pl ? "⚠️ Powyżej limitu standardowej dyszy Bambu (~21)!" : "⚠️ Exceeds standard Bambu hotend (~21)!";
  if ($("#cs-vol-res")) {
    $("#cs-vol-res").textContent = `${vol.toFixed(1)} mm³/s — ${volNote}`;
  }

  const noz = posNum("cs-noz-sel", 0.4, 0.1);
  const minL = (noz * 0.2).toFixed(2);
  const optL = (noz * 0.5).toFixed(2);
  const maxL = (noz * 0.75).toFixed(2);
  const lineW = (noz * 1.05).toFixed(2);
  if ($("#cs-noz-res")) {
    $("#cs-noz-res").textContent = pl
      ? `Warstwa: ${minL}–${maxL} mm (opt. ${optL}) • Ściana: ${lineW} mm`
      : `Layer: ${minL}–${maxL} mm (opt ${optL}) • Width: ${lineW} mm`;
  }

  const bKey = $("#cs-bolt-sel")?.value || "M3";
  const b = (window.STUDIO_BOLT_TABLE || {})[bKey];
  if ($("#cs-bolt-res") && b) {
    $("#cs-bolt-res").textContent = pl
      ? `Luz: ${b.clear} • Gwint: ${b.tap} • Insert: ${b.insert} • Nakrętka: ${b.nut}`
      : `Clear: ${b.clear} • Tap: ${b.tap} • Insert: ${b.insert} • Hex nut: ${b.nut}`;
  }

  const rawCostKg = Number(state.dashboard?.settings?.default_cost_per_kg);
  const defCostKg = Number.isFinite(rawCostKg) && rawCostKg > 0 ? Math.max(1, Math.round(rawCostKg)) : 85;
  const amsM = posNum("cs-ams-model", 25, 1);
  const amsP = nonNegNum("cs-ams-purge", 60);
  const amsN = Math.max(1, Math.min(50, Math.round(posNum("cs-ams-copies", 6, 1))));
  const amsPrice = posNum("cs-ams-price", defCostKg, 1);
  const cur = String(state.dashboard?.settings?.currency || "PLN").toUpperCase();
  const purgePerSingle = amsP;
  const purgePerBatch = amsP / amsN;
  const costSingle = ((amsM + purgePerSingle) / 1000) * amsPrice;
  const costBatch = ((amsM + purgePerBatch) / 1000) * amsPrice;
  const wasteSavedPct = amsP > 0 ? Math.round((1 - 1 / amsN) * 100) : 0;
  if ($("#cs-ams-res")) {
    $("#cs-ams-res").textContent = pl
      ? `Purge/szt: ${purgePerSingle.toFixed(0)} g → ${purgePerBatch.toFixed(1)} g (−${wasteSavedPct}% odpadu) • Koszt/szt: ${costSingle.toFixed(2)} → ${costBatch.toFixed(2)} ${cur}`
      : `Purge/part: ${purgePerSingle.toFixed(0)} g → ${purgePerBatch.toFixed(1)} g (−${wasteSavedPct}% waste) • Cost/part: ${costSingle.toFixed(2)} → ${costBatch.toFixed(2)} ${cur}`;
  }

  const mats = window.STUDIO_MATERIAL_COMPARE || {};
  const kA = $("#cs-cmp-a")?.value || "PLA Matte";
  const kB = $("#cs-cmp-b")?.value || "PETG HF";
  const mA = mats[kA];
  const mB = mats[kB];
  const cmpEl = $("#cs-cmp-res");
  if (cmpEl && mA && mB) {
    const rows = [
      [pl ? "Temp. HDT" : "Heat HDT", mA.hdt, mB.hdt],
      ["UV / Outdoor", mA.uv, mB.uv],
      [pl ? "Udarn. / Wytrz." : "Toughness", mA.tough, mB.tough],
      [pl ? "Łatwość druku" : "Ease", mA.ease, mB.ease],
      ["AMS", mA.ams, mB.ams],
      [pl ? "Suszenie" : "Drying", mA.dry, mB.dry],
      [pl ? "Cena" : "Cost", mA.cost, mB.cost],
    ];
    cmpEl.innerHTML = `<table class="cs-cmp-table"><thead><tr><th></th><th>${esc(kA)}</th><th>${esc(kB)}</th></tr></thead><tbody>${rows
      .map((r) => `<tr><td>${esc(r[0])}</td><td>${esc(r[1])}</td><td>${esc(r[2])}</td></tr>`)
      .join("")}</tbody></table>`;
  }
};

window.renderStudioCheatSheets = () => {
  const groupsEl = $("#studio-cs-groups");
  const pillsEl = $("#studio-cs-pills");
  const metaEl = $("#studio-cs-meta");
  const bodyEl = $("#studio-cs-body");
  if (!pillsEl || !bodyEl) return;
  const pl = isPlLang();
  const sheets = getStudioCheatSheetsData(pl);
  const savedSet = _getSavedStudioGuideIds();
  const activeGroup = state._studioCsGroup || "all";
  const activeCat = state._studioCsCat || "all";
  const q = String($("#studio-cs-search")?.value || "").trim().toLowerCase();

  const calcBtn = $("#btn-studio-cs-calcs");
  if (calcBtn) calcBtn.textContent = pl ? "🧮 Kalkulatory 3D" : "🧮 3D Calculators";
  const diagBtn = $("#btn-studio-cs-diag");
  if (diagBtn) diagBtn.textContent = pl ? "🩺 Print Doctor" : "🩺 Print Doctor";
  if ($("#studio-cs-calcs") && !$("#studio-cs-calcs").classList.contains("hidden")) renderStudioGuideCalcs();
  if ($("#studio-cs-diag") && !$("#studio-cs-diag").classList.contains("hidden")) renderStudioPrintDoctor();

  const groups = Array.isArray(window.STUDIO_GUIDE_GROUPS) ? window.STUDIO_GUIDE_GROUPS : [];
  if (groupsEl && groups.length) {
    groupsEl.innerHTML = groups
      .map((g) => {
        const cnt =
          g.id === "all"
            ? sheets.length
            : g.id === "saved"
            ? sheets.filter((s) => savedSet.has(s.id)).length
            : sheets.filter((s) => (g.ids || []).includes(s.id)).length;
        return `<button type="button" class="cs-group-tab${activeGroup === g.id ? " active" : ""}" onclick="setStudioCsGroup('${g.id}')">${g.icon} ${esc(pl ? g.pl : g.en)} <span class="cat-pill-cnt">(${cnt})</span></button>`;
      })
      .join("");
  }

  const activeGroupObj = groups.find((g) => g.id === activeGroup);
  const inGroup =
    activeGroup === "all"
      ? sheets
      : activeGroup === "saved"
      ? sheets.filter((s) => savedSet.has(s.id))
      : activeGroupObj?.ids
      ? sheets.filter((s) => activeGroupObj.ids.includes(s.id))
      : sheets;

  const pillPool = q ? sheets : inGroup;
  if (pillPool.length > 14) {
    pillsEl.innerHTML = `<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;width:100%">
      <span class="muted-line" style="font-size:0.78rem">${pl ? "Temat poradnika:" : "Guide topic:"}</span>
      <select class="input select-sm" style="min-width:250px;max-width:420px" onchange="setStudioCsCat(this.value)">
        <option value="all" ${activeCat === "all" ? "selected" : ""}>${pl ? "Wszystkie w grupie" : "All in group"} (${pillPool.length})</option>
        ${pillPool.map((s) => `<option value="${esc(s.id)}" ${activeCat === s.id ? "selected" : ""}>${esc(s.cat)}${savedSet.has(s.id) ? " ⭐" : ""}</option>`).join("")}
      </select>
      ${activeCat !== "all" ? `<button type="button" class="btn btn-ghost btn-sm" onclick="setStudioCsCat('all')">✕ ${pl ? "Pokaż wszystkie" : "Show all"}</button>` : ""}
    </div>`;
  } else {
    pillsEl.innerHTML = [
      `<button type="button" class="cs-pill${activeCat === "all" ? " active" : ""}" onclick="setStudioCsCat('all')">${pl ? "Wszystkie w grupie" : "All in group"} (${pillPool.length})</button>`,
      ...pillPool.map((s) => `<button type="button" class="cs-pill${activeCat === s.id ? " active" : ""}" onclick="setStudioCsCat('${s.id}')">${esc(s.cat)}${savedSet.has(s.id) ? " ⭐" : ""}</button>`),
    ].join("");
  }

  const searchBase = q ? sheets : inGroup;
  const filtered = searchBase
    .filter((s) => activeCat === "all" || s.id === activeCat)
    .map((s) => {
      if (!q) return s;
      const hitSheet = `${s.title} ${s.cat || ""} ${s.tip || ""} ${s.warn || ""}`.toLowerCase().includes(q);
      const matchedRows = s.rows.filter((r) => r.join(" ").toLowerCase().includes(q));
      if (!hitSheet && !matchedRows.length) return null;
      return { ...s, rows: matchedRows.length ? matchedRows : s.rows };
    })
    .filter(Boolean);

  const shownTips = filtered.reduce((acc, s) => acc + s.rows.length, 0);
  const totalTips = sheets.reduce((acc, s) => acc + s.rows.length, 0);
  if (metaEl) {
    metaEl.textContent = pl
      ? `Wyświetlono ${filtered.length} z ${sheets.length} poradników (${shownTips} z ${totalTips} wskazówek)${q ? ` dla „${q}”` : ""}`
      : `Showing ${filtered.length} of ${sheets.length} guides (${shownTips} of ${totalTips} tips)${q ? ` for "${q}"` : ""}`;
  }

  if (!filtered.length) {
    bodyEl.innerHTML = `<div class="muted-line" style="grid-column:1/-1;padding:10px">${
      activeGroup === "saved" && !q
        ? pl
          ? "Brak zapisanych poradników — kliknij ⭐ na dowolnej karcie, aby ją przypiąć."
          : "No saved guides yet — click ⭐ on any guide card to pin it here."
        : pl
        ? "Brak pasujących pozycji w poradnikach."
        : "No matching entries in Studio Guides."
    }</div>`;
    return;
  }

  bodyEl.innerHTML = filtered
    .map((s) => {
      const isSaved = savedSet.has(s.id);
      return `
    <div class="cs-card">
      <div class="cs-card-hdr">
        <h3>${esc(s.title)}</h3>
        <div class="cs-card-actions">
          <button type="button" class="cs-icon-btn${isSaved ? " saved" : ""}" onclick="toggleSaveStudioGuide('${s.id}')" title="${pl ? "Zapisz / przypnij poradnik" : "Bookmark guide"}">${isSaved ? "★" : "☆"}</button>
          <button type="button" class="cs-icon-btn" onclick="copyStudioGuideCard('${s.id}')" title="${pl ? "Kopiuj cały poradnik" : "Copy guide"}">📋</button>
        </div>
      </div>
      <div class="cs-table-wrap">
        <table class="cs-table">
          <thead><tr>${s.headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead>
          <tbody>
            ${s.rows.map((r) => `<tr>${r.map((cell, idx) => `<td>${idx === 1 ? `<span class="cs-code">${esc(cell)}</span>` : esc(cell)}</td>`).join("")}</tr>`).join("")}
          </tbody>
        </table>
      </div>
      ${s.tip ? `<div class="cs-tip">💡 ${esc(s.tip)}</div>` : ""}
      ${s.warn ? `<div class="cs-warn">⚠️ ${esc(s.warn)}</div>` : ""}
    </div>`;
    })
    .join("");
};

async function loadBambuStudioTab() {
  state._everLoaded = state._everLoaded || {};
  state._everLoaded.studio = true;
  renderStudioCheatSheets();
  const gen = state._langGen;
  try {
    const qSearch = ($("#inp-library-search")?.value || "").trim();
    const spec = resolvePrinterSpec();
    const [res, qRes, libRes] = await Promise.all([
      api("/api/studio/overview"),
      api("/api/queue"),
      api(`/api/library?search=${encodeURIComponent(qSearch)}`),
    ]);
    if (gen !== state._langGen) return;
    state.libraryItems = libRes.items || [];
    renderLibraryGrid(state.libraryItems);
    renderPlateBasket();
    syncStudioAutoSyncUI(state.dashboard?.settings, res);

    const pl = isPlLang();
    $("#studio-presets-line").textContent = pl
      ? `Maszyna: ${res.machine_preset} • Jakość: ${res.process_preset || "Standard"} • Profile własne w Bambu Studio: ${(res.custom_profiles || []).length}`
      : `Machine: ${res.machine_preset} • Process: ${res.process_preset || "Standard"} • Custom Bambu Studio presets: ${(res.custom_profiles || []).length}`;

    const calChips = (res.calibrations || []).map(
      (c) => `<span class="bd-chip">🎯 ${pl ? "Kalibracja" : "Calibration"} (${esc(spec.model)}): <strong>${esc(c.filament_name)}</strong> (${c.nozzle_diameter}mm) → Flow Ratio <strong>${fmtFlowRatio(c.flow_ratio)}</strong></span>`
    );
    const importCalBtn = `<button type="button" class="btn btn-secondary btn-sm" onclick="importBambuStudioCalibrations()">📥 ${pl ? "Importuj Flow/PA K z Bambu Studio na szpule" : "Import Flow/PA K from Bambu Studio to Spools"}</button>`;
    $("#studio-calis-box").innerHTML = calChips.length ? `${calChips.join("")} ${importCalBtn}` : importCalBtn;

    $("#studio-projects-grid").innerHTML = res.recent_projects.length
      ? res.recent_projects.map(renderProjectCard).join("")
      : `<p class="muted-line">${pl ? "Brak ostatnich plików .3mf." : "No recent .3mf projects found."}</p>`;

    const activeQueuedCount = (qRes.items || []).filter((q) => q.status !== "done").length;
    if ($("#nav-queue-count")) $("#nav-queue-count").textContent = String(activeQueuedCount);
    if ($("#studio-queue-sub-cnt")) $("#studio-queue-sub-cnt").textContent = String(activeQueuedCount);
    const qSpoolSel = $("#sel-pc-q-spool");
    if (qSpoolSel) {
      const prevSel = qSpoolSel.value;
      const spOpts = [
        `<option value="">${pl ? "— Auto / Szpula (opcj.) —" : "— Auto / Spool (opt.) —"}</option>`,
        ...(state.dashboard?.spools || []).map((s) => {
          const lbl = formatSpoolFilamentLabelPc(s) || `${s.material || "PLA"} ${s.color_name || ""}`.trim();
          return `<option value="${Number(s.id)}" ${String(s.id) === String(prevSel) ? "selected" : ""}>#${Number(s.id)} ${esc(lbl)} (${Math.round(s.free_after_queue_g ?? s.remaining_g ?? 0)}g)</option>`;
        }),
      ];
      qSpoolSel.innerHTML = spOpts.join("");
    }

    state._lastQueueItems = qRes.items || [];
    $("#print-queue-list").innerHTML = qRes.items.length
      ? qRes.items
          .map(
            (q, qIdx) => {
              const minsQ = Math.round(Number(q.estimated_seconds || 0) / 60);
              const durQ = minsQ > 0 ? (minsQ >= 60 ? `${Math.floor(minsQ / 60)}h ${minsQ % 60}m` : `${minsQ}m`) : "";
              return `
          <div class="log-item" style="${q.status === "done" ? "opacity:0.62" : ""}">
            <div style="display:flex;gap:10px;align-items:center;flex:1;min-width:0">
              ${q.thumbnail_url ? `<img src="${esc(q.thumbnail_url)}" class="print-thumb" style="width:44px;height:44px" />` : "📋"}
              <div style="min-width:0">
                <strong>${esc(q.title)}</strong>
                ${q.client_name ? `<span class="slot-tag manual">👤 ${esc(q.client_name)}</span>` : ""}
                ${q.night_auto_off ? `<span class="slot-tag">🌙 Auto-Off</span>` : ""}
                ${q.spool_drying_due ? `<span class="dry-pill due">💧 ${esc(_t("banner.dry_filament"))}</span>` : ""}
                <div class="muted-line">
                  ${q.estimated_grams > 0 ? `~<strong>${q.estimated_grams} g</strong> • ` : ""}
                  ${durQ ? `⏱️ ${durQ} • ` : ""}
                  ${q.spool_label ? `${pl ? "Rezerwacja" : "Reserved"}: <strong>${esc(q.spool_label)}</strong> • ` : ""}
                  ${pl ? "Źródło" : "Source"}: ${esc(q.platform)}
                  ${safeUrl(q.external_url) ? `• <a href="${safeUrl(q.external_url)}" target="_blank" rel="noopener noreferrer" class="mw-link">Link ↗</a>` : ""}
                </div>
              </div>
            </div>
            <div class="btn-row wrap">
              <button type="button" class="btn btn-ghost btn-sm" title="${pl ? "Przesuń wyżej" : "Move up"}" ${qIdx === 0 ? "disabled" : ""} onclick="movePcQueueItem(${q.id}, 'up')">⬆️</button>
              <button type="button" class="btn btn-ghost btn-sm" title="${pl ? "Przesuń niżej" : "Move down"}" ${qIdx === qRes.items.length - 1 ? "disabled" : ""} onclick="movePcQueueItem(${q.id}, 'down')">⬇️</button>
              ${q.status !== "done" ? `<button type="button" class="btn btn-secondary btn-sm" title="${pl ? "Oznacz jako wydrukowane i odejmij gramy ze szpuli" : "Mark completed & deduct filament"}" onclick="completePcQueueItem(${q.id})">✅ ${pl ? "Wydrukowano" : "Done"}</button>` : ""}
              <button type="button" class="btn btn-secondary btn-sm" title="${pl ? "Edytuj pozycję kolejki" : "Edit queue item"}" onclick="editPcQueueItem(${q.id})">✏️</button>
              ${q.status !== "done" && q.status !== "launched" ? `<button class="btn btn-primary btn-sm" onclick="launchQueueJob(${q.id})">${pl ? "🚀 Studio" : "🚀 Slicer"}</button>` : `<span class="muted-line">${pl ? "Otwarto ✓" : "Opened ✓"}</span>`}
              <button class="btn btn-danger-ghost btn-sm" title="${pl ? "Usuń z kolejki" : "Remove from queue"}" onclick="removeQueueItem(${q.id})">🗑️</button>
            </div>
          </div>`;
            }
          )
          .join("")
      : `<div class="empty-state-box" style="padding:18px"><div class="empty-state-icon">📋</div><strong>${esc(_t("studio.queue_empty"))}</strong></div>`;
  } catch (err) {
    toast(`Bambu Studio: ${err.message}`, "error");
  }
}

window.movePcQueueItem = async (id, direction) => {
  try {
    await api(`/api/queue/${Number(id)}/move`, {
      method: "POST",
      body: JSON.stringify({ direction }),
    });
    await loadBambuStudioTab();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.completePcQueueItem = async (id) => {
  const pl = isPlLang();
  const q = (state._lastQueueItems || []).find((x) => Number(x.id) === Number(id));
  const msg = pl
    ? `Oznaczyć „${q?.title || "#" + id}” jako wydrukowane, zapisać w Historii Wydruków i odjąć ~${Number(q?.estimated_grams || 0).toFixed(0)} g ze szpuli?`
    : `Mark "${q?.title || "#" + id}" completed, log to Print History, and deduct ~${Number(q?.estimated_grams || 0).toFixed(0)} g from spool?`;
  if (!confirm(msg)) return;
  try {
    await api(`/api/queue/${Number(id)}/complete`, {
      method: "POST",
      body: JSON.stringify({ deduct_spool: true, delete_from_queue: true }),
    });
    toast(pl ? "✅ Wydruk zapisany w historii, filament odjęty!" : "✅ Print logged & filament deducted!");
    await loadDashboard();
    await loadBambuStudioTab();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.editPcQueueItem = async (id) => {
  const pl = isPlLang();
  const q = (state._lastQueueItems || []).find((x) => Number(x.id) === Number(id));
  if (!q) return;
  const nextTitle = prompt(pl ? "Nazwa zadania w kolejce:" : "Queue job title:", q.title || "");
  if (nextTitle === null) return;
  const nextGramsRaw = prompt(pl ? "Szacowana waga (g):" : "Estimated weight (g):", String(q.estimated_grams || 0));
  if (nextGramsRaw === null) return;
  const curMins = Math.round(Number(q.estimated_seconds || 0) / 60);
  const nextMinsRaw = prompt(pl ? "Szacowany czas (min):" : "Estimated time (min):", String(curMins));
  if (nextMinsRaw === null) return;
  const nextClient = prompt(pl ? "Klient / notatka:" : "Client / note:", q.client_name || "");
  if (nextClient === null) return;
  try {
    await api(`/api/queue/${Number(id)}`, {
      method: "PATCH",
      body: JSON.stringify({
        title: nextTitle.trim() || q.title,
        estimated_grams: Math.max(0, parseFloat(nextGramsRaw) || 0),
        estimated_seconds: Math.max(0, Math.round((parseFloat(nextMinsRaw) || 0) * 60)),
        client_name: nextClient.trim(),
      }),
    });
    toast(pl ? "✏️ Zaktualizowano pozycję w kolejce." : "✏️ Queue item updated.");
    await loadDashboard();
    await loadBambuStudioTab();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.clearPcPrintQueue = async () => {
  const pl = isPlLang();
  if (!confirm(pl ? "Wyczyścić całą kolejkę wydruków?" : "Clear the entire print queue?")) return;
  try {
    await api("/api/queue/clear", { method: "POST", body: JSON.stringify({ mode: "all" }) });
    toast(pl ? "🧹 Wyczyszczono kolejkę wydruków." : "🧹 Print queue cleared.");
    await loadDashboard();
    await loadBambuStudioTab();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.togglePcManualPrintForm = () => {
  const card = $("#pc-manual-print-card");
  if (!card) return;
  const pl = isPlLang();
  const isNowOpen = card.classList.toggle("hidden") === false;
  if (isNowOpen) {
    const sel = $("#sel-man-p-spool");
    if (sel) {
      const opts = [
        `<option value="">${pl ? "— Bez szpuli / Ogólny —" : "— No spool / Generic —"}</option>`,
        ...(state.dashboard?.spools || []).map((s) => {
          const lbl = formatSpoolFilamentLabelPc(s) || `${s.material || "PLA"} ${s.color_name || ""}`.trim();
          return `<option value="${Number(s.id)}">#${Number(s.id)} ${esc(lbl)} (${Math.round(s.remaining_g || 0)}g)</option>`;
        }),
      ];
      sel.innerHTML = opts.join("");
    }
    $("#inp-man-p-title")?.focus();
  }
};

window.submitPcManualPrint = async () => {
  const pl = isPlLang();
  const title = ($("#inp-man-p-title")?.value || "").trim();
  if (!title) return;
  const grams = Math.max(0, parseFloat($("#inp-man-p-grams")?.value || "0") || 0);
  const mins = Math.max(0, parseFloat($("#inp-man-p-mins")?.value || "0") || 0);
  const spoolVal = $("#sel-man-p-spool")?.value || "";
  const statusVal = $("#sel-man-p-status")?.value || "completed";
  const deduct = Boolean($("#chk-man-p-deduct")?.checked);
  try {
    await api("/api/prints/manual", {
      method: "POST",
      body: JSON.stringify({
        title,
        spool_id: spoolVal ? Number(spoolVal) : null,
        filament_grams: grams,
        duration_minutes: mins,
        status: statusVal,
        deduct_spool: deduct,
      }),
    });
    if ($("#inp-man-p-title")) $("#inp-man-p-title").value = "";
    if ($("#inp-man-p-grams")) $("#inp-man-p-grams").value = "";
    if ($("#inp-man-p-mins")) $("#inp-man-p-mins").value = "";
    $("#pc-manual-print-card")?.classList.add("hidden");
    toast(pl ? "✅ Dodano ręczny wydruk do historii!" : "✅ Manual print added to history!");
    await loadDashboard();
    await loadPrints();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.requeueHistoricalPrintPc = async (title, grams, seconds, filamentType, mwUrl) => {
  const pl = isPlLang();
  try {
    await api("/api/queue", {
      method: "POST",
      body: JSON.stringify({
        title: String(title || "Re-print"),
        platform: mwUrl ? "makerworld" : "history",
        external_url: String(mwUrl || ""),
        estimated_grams: Math.max(0, Number(grams) || 0),
        estimated_seconds: Math.max(0, Math.round(Number(seconds) || 0)),
        filament_type: String(filamentType || "PLA").split(/\s+/)[0] || "PLA",
      }),
    });
    toast(pl ? `📋 Dodano „${title}” ponownie do kolejki!` : `📋 Re-queued "${title}"!`);
    await loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.exportAllSlicersNow = async () => {
  if (state._slicerExporting) return;
  state._slicerExporting = true;
  const btns = [$("#btn-export-all-slicers-tab"), $("#btn-export-all-slicers-set")].filter(Boolean);
  btns.forEach((b) => { b.disabled = true; });
  const pl = isPlLang();
  const pref = $("#sel-preferred-slicer-tab")?.value || $("#sel-preferred-slicer-set")?.value || "auto";
  toast(pl ? "🎨 Eksportowanie profili szpul do zainstalowanych Slicerów…" : "🎨 Exporting spool presets to Bambu Studio, OrcaSlicer, PrusaSlicer & Creality Print…");
  try {
    await api("/api/settings", { method: "PATCH", body: JSON.stringify({ preferred_slicer: pref }) });
    const res = await api("/api/slicers/export-spools", {
      method: "POST",
      body: JSON.stringify({ slicer: "all" }),
    });
    const counts = res.counts_by_slicer || res.slicers || {};
    const extractCount = (v) => {
      if (typeof v === "object" && v !== null) {
        return Number(v.written ?? v.presets_written ?? v.exported ?? v.count ?? 0) || 0;
      }
      return Number(v) || 0;
    };
    const summaryParts = Object.entries(counts)
      .map(([k, v]) => [k, extractCount(v)])
      .filter(([, n]) => n > 0)
      .map(([k, n]) => `${k}: ${n}`);
    const total = res.total_exported ?? res.total_written ?? Object.values(counts).reduce((acc, v) => acc + extractCount(v), 0);
    const cfm = res.cloud_filament_manager || {};
    if (cfm.error && !cfm.skipped) {
      toast(
        pl
          ? `⚠️ Slicery: ${summaryParts.join(" • ") || total}, ale błąd Chmury Bambu: ${cfm.error}`
          : `⚠️ Slicers: ${summaryParts.join(" • ") || total}, but Bambu Cloud error: ${cfm.error}`,
        "error"
      );
    } else {
      const cloudTag = cfm.ok
        ? (pl ? ` + Chmura Bambu (${cfm.synced_total ?? 0} szpul)` : ` + Bambu Cloud (${cfm.synced_total ?? 0} spools)`)
        : "";
      toast(
        pl
          ? `✅ Wyeksportowano szpule (${summaryParts.join(" • ") || total})${cloudTag}!`
          : `✅ Exported spool presets (${summaryParts.join(" • ") || total})${cloudTag}!`
      );
    }
    await loadDashboard();
    if (state.activeTab === "studio") await loadBambuStudioTab();
  } catch (err) {
    toast(err.message, "error");
  } finally {
    state._slicerExporting = false;
    btns.forEach((b) => { b.disabled = false; });
  }
};

window.launchQueueJob = async (id) => {
  const pl = isPlLang();
  toast(pl ? "🚀 Uruchamianie zadania z kolejki w Slicerze…" : "🚀 Launching queued job in Slicer…");
  try {
    const res = await api(`/api/queue/${id}/launch`, { method: "POST" });
    toast(
      res.night_auto_off_armed
        ? (pl ? `🌙 Otwarto w Slicerze i uzbrojono Auto-Off gniazdka (<${window.fmtTemp(Number(state.dashboard?.settings?.bed_cooled_temp_c ?? 35), 0)})!` : `🌙 Opened in Slicer and armed Night Auto-Off (<${window.fmtTemp(Number(state.dashboard?.settings?.bed_cooled_temp_c ?? 35), 0)})!`)
        : (pl ? "✅ Otwarto zadanie w Slicerze!" : "✅ Opened queued job in Slicer!")
    );
    loadBambuStudioTab();
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.removeQueueItem = async (id) => {
  await api(`/api/queue/${id}`, { method: "DELETE" });
  loadBambuStudioTab();
  loadDashboard();
};

window.openProjectInStudio = async (projectPath) => {
  const pl = isPlLang();
  const pref = $("#sel-preferred-slicer-tab")?.value || $("#sel-preferred-slicer-set")?.value || state.dashboard?.settings?.preferred_slicer || "auto";
  try {
    const res = await api("/api/slicers/open", {
      method: "POST",
      body: JSON.stringify({ slicer_id: pref, project_path: projectPath || null }),
    });
    if (res && res.ok === false) throw new Error(res.error || "Failed");
    toast(`🚀 ${pl ? "Uruchamianie" : "Launching"} ${res?.slicer_name || "Slicer"}…`);
  } catch (err) {
    toast(`⚠️ ${err.message || (pl ? "Nie udało się uruchomić Slicera" : "Failed to launch Slicer")}`, "error");
  }
};

/* PRICING / QUOTE CALCULATOR MODAL */
window.openQuoteModal = async (title = "", grams = 50, durationSec = 3600) => {
  const defTitle = isPlLang() ? "Wydruk 3D" : "3D Print Job";
  $("#qt-title").value = title || defTitle;
  $("#qt-grams").value = Math.max(1, Number(grams || 25).toFixed(1));
  $("#qt-minutes").value = Math.max(5, Math.round(Number(durationSec || 3600) / 60));
  $("#qt-qty").value = 1;
  if (state.dashboard?.settings?.default_cost_per_kg) {
    $("#qt-fil-rate").value = state.dashboard.settings.default_cost_per_kg;
  }
  const qSet = state.dashboard?.settings || {};
  if ($("#qt-margin") && qSet.quote_default_margin_pct != null) $("#qt-margin").value = qSet.quote_default_margin_pct;
  if ($("#qt-waste") && qSet.quote_default_waste_pct != null) $("#qt-waste").value = qSet.quote_default_waste_pct;
  if ($("#qt-risk") && qSet.quote_default_risk_pct != null) $("#qt-risk").value = qSet.quote_default_risk_pct;
  if ($("#qt-vat") && qSet.quote_default_vat_pct != null) {
    const vStr = String(Math.round(Number(qSet.quote_default_vat_pct)));
    if (Array.from($("#qt-vat").options).some((o) => o.value === vStr)) $("#qt-vat").value = vStr;
  }
  openModal("modal-quote");
  await recalculateQuoteLive();
};

function renderQuoteResultsBox(res) {
  const box = $("#quote-results-box");
  if (!box || !res || !res.breakdown_unit) return;
  const pl = isPlLang();
  const b = res.breakdown_unit;
  box.innerHTML = `
      <div class="quote-tiers">
        <div class="quote-tier-card">
          <div class="muted-line">${pl ? "🤝 Cena „po koleżeńsku” (dla znajomego)" : "🤝 Friend / Maker Price"}</div>
          <div class="quote-price-big">${fmtPln(res.friend_total_pln)}</div>
          <div class="muted-line">${fmtPln(res.friend_unit_pln)} / ${pl ? "szt. (materiał, prąd, zużycie drukarki + bufor)" : "pc (material, power, wear + buffer)"}</div>
        </div>
        <div class="quote-tier-card highlight">
          <div class="muted-line">${pl ? "💼 Cena dla klienta / komercyjna" : "💼 Client / Commercial Price"}</div>
          <div class="quote-price-big">${fmtPln(res.client_total_pln)}</div>
          <div class="muted-line">${fmtPln(res.client_unit_gross_pln)} / ${pl ? "szt. • Czysty zysk" : "pc • Net profit"}: <strong style="color:#4ade80">+${fmtPln(res.estimated_profit_pln)}</strong></div>
        </div>
      </div>
      <div class="spool-sub-grid" style="font-size:0.78rem">
        <span>${pl ? "Koszt filamentu (+odpad)" : "Filament (+purge)"}: <strong>${fmtPln(b.filament_pln)}</strong></span>
        <span>${pl ? "Koszt prądu" : "Electricity"} (${b.energy_kwh} kWh): <strong>${fmtPln(b.energy_pln)}</strong></span>
        <span>${pl ? "Amortyzacja" : "Wear"} (${esc(resolvePrinterSpec().model)}): <strong>${fmtPln(b.machine_wear_pln)}</strong></span>
        <span>${pl ? "Ryzyko + obróbka" : "Risk + labor"}: <strong>${fmtPln(b.risk_buffer_pln + b.labor_pln)}</strong></span>
      </div>
    `;
}

async function recalculateQuoteLive() {
  const reqSeq = (state._quoteReqSeq = (state._quoteReqSeq || 0) + 1);
  try {
    const numOr = (sel, fallback, minVal = 0) => {
      const raw = ($(sel)?.value ?? "").trim();
      if (raw === "") return fallback;
      const n = Number(raw);
      return Number.isFinite(n) ? Math.max(minVal, n) : fallback;
    };
    const res = await api("/api/pricing/calculate", {
      method: "POST",
      body: JSON.stringify({
        title: $("#qt-title").value,
        grams: numOr("#qt-grams", 10, 0.5),
        print_seconds: Math.round(numOr("#qt-minutes", 30, 1) * 60),
        filament_cost_per_kg: numOr("#qt-fil-rate", 60, 0),
        waste_pct: numOr("#qt-waste", 8, 0),
        prep_minutes: numOr("#qt-prep", 10, 0),
        failure_risk_pct: numOr("#qt-risk", 10, 0),
        client_markup_pct: numOr("#qt-margin", 120, 0),
        quantity: Math.round(numOr("#qt-qty", 1, 1)),
        vat_pct: numOr("#qt-vat", 0, 0),
      }),
    });
    if (reqSeq !== state._quoteReqSeq) return false;
    state.lastQuoteResult = res;
    state.lastQuoteShareText = res.share_text;
    renderQuoteResultsBox(res);
    return true;
  } catch (_) {
    if (reqSeq === state._quoteReqSeq) {
      state.lastQuoteResult = null;
    }
    return false;
  }
}

/* QR / NFC Modal & Android QR Pairing Modal */
window.openQrModal = async (spoolId) => {
  const pl = isPlLang();
  const sp = (state.dashboard?.spools || []).find((s) => s.id === spoolId);
  const res = await api(`/api/spools/${spoolId}/qr`);
  $("#qr-modal-title").textContent = sp ? `🏷️ ${sp.material} ${sp.color_name}` : `🏷️ ${pl ? "Szpula" : "Spool"} #${spoolId}`;
  $("#qr-modal-img").src = res.qr_data_uri;
  $("#qr-modal-url").value = res.quick_url;
  if ($("#qr-modal-deep")) {
    $("#qr-modal-deep").value = res.nfc_deep_link || `spoolpilot://spool/${spoolId}`;
  }
  $("#qr-open-quick-link").href = `/s/${spoolId}`;
  openModal("modal-qr");
};

let _lastPairInfo = null;
let _pairModalMode = "pair";

function _renderPairModalView() {
  if (!_lastPairInfo) return;
  const pl = isPlLang();
  const isApk = _pairModalMode === "apk";
  $("#pair-modal-title").textContent = pl ? "📱 Połącz SpoolPilot Android przez Kod QR" : "📱 Pair SpoolPilot Android via QR";
  $("#btn-pair-mode-link").className = `btn ${!isApk ? "btn-primary" : "btn-secondary"} btn-sm`;
  $("#btn-pair-mode-link").textContent = pl ? "🔗 1. Paruj aplikację z PC" : "🔗 1. Pair App with PC";
  $("#btn-pair-mode-apk").className = `btn ${isApk ? "btn-primary" : "btn-secondary"} btn-sm`;
  $("#btn-pair-mode-apk").textContent = pl ? "📥 2. Pobierz APK" : "📥 2. Download APK";
  $("#btn-copy-pair-url").textContent = pl ? "📋 Kopiuj link" : "📋 Copy Link";
  $("#btn-rotate-pair-token").textContent = pl ? "🔄 Nowy kod QR" : "🔄 Reset QR Token";
  $("#btn-rotate-pair-token").classList.toggle("hidden", isApk);

  if (isApk) {
    $("#pair-modal-qr-img").src = _lastPairInfo.apk_qr_data_uri || _lastPairInfo.qr_data_uri;
    $("#pair-modal-desc").innerHTML = pl
      ? "Zeskanuj aparatem telefonu, aby pobrać instalator <strong>SpoolPilot-v8.4.7.apk</strong> bezpośrednio z tego komputera przez domowe Wi-Fi:"
      : "Scan with your phone camera to download <strong>SpoolPilot-v8.4.7.apk</strong> directly from this PC over Wi-Fi:";
    $("#pair-modal-urls").innerHTML = `<div>📥 APK URL: <strong>${esc(_lastPairInfo.apk_url)}</strong></div>`;
  } else {
    $("#pair-modal-qr-img").src = _lastPairInfo.qr_data_uri;
    $("#pair-modal-desc").innerHTML = pl
      ? "Otwórz <strong>SpoolPilot</strong> na telefonie i kliknij <strong>📷 Skanuj QR</strong> (lub zeskanuj zwykłym aparatem telefonu) — Wi-Fi LAN, Tailscale, drukarki i szpule zsynchronizują się automatycznie!"
      : "Open <strong>SpoolPilot</strong> on your phone and tap <strong>📷 Scan QR</strong> (or scan with your phone camera) — Wi-Fi LAN, Tailscale, printers &amp; spools configure automatically!";
    const tsRow = _lastPairInfo.tailscale_url
      ? `<div style="margin-top:4px;color:#c4b5fd">🛡️ Tailscale VPN: <strong>${esc(_lastPairInfo.tailscale_url)}</strong></div>`
      : `<div style="margin-top:4px;opacity:0.75">🛡️ Tailscale VPN: ${pl ? "opcjonalnie (brak aktywnego 100.x.y.z)" : "optional (not detected)"}</div>`;
    $("#pair-modal-urls").innerHTML = `
      <div>🏠 Wi-Fi LAN: <strong>${esc(_lastPairInfo.lan_url)}</strong></div>
      ${tsRow}
      <div style="margin-top:4px;color:#86efac">🖨️ ${esc(_lastPairInfo.printer_name || "SpoolPilot")} • 🧵 ${Number(_lastPairInfo.spools_count || 0)} ${pl ? "szpul" : "spools"}</div>
    `;
  }
}

window.switchPairModalMode = (mode) => {
  _pairModalMode = mode === "apk" ? "apk" : "pair";
  _renderPairModalView();
};

window.openPairPhoneModal = async (defaultMode = "pair") => {
  _pairModalMode = defaultMode === "apk" ? "apk" : "pair";
  try {
    _lastPairInfo = await api("/api/mobile/pair-info");
    _renderPairModalView();
    openModal("modal-pair-phone");
  } catch (err) {
    toast(err.message || "QR Pairing error", "error");
  }
};

function formatSpoolFilamentLabelPc(sp) {
  if (!sp) return "";
  const mat = String(sp.material || "").trim();
  let sub = String(sp.subtype || "").trim();
  const col = String(sp.color_name || "").trim();
  if (mat && sub) {
    if (sub.toLowerCase() === mat.toLowerCase()) sub = "";
    else if (sub.toLowerCase().startsWith(mat.toLowerCase() + " ")) sub = sub.slice(mat.length).trim();
  }
  const prefix = [mat, sub].filter(Boolean).join(" ").trim();
  if (col && prefix && col.toLowerCase().startsWith(prefix.toLowerCase())) return col;
  return [mat, sub, col].filter(Boolean).join(" ").trim();
}

function formatBreakdownFilamentLabelPc(b, p) {
  if (!b) return String(p?.filament_type || "").trim();
  if (b.spool_id !== undefined && b.spool_id !== null) {
    const sp = (state.dashboard?.spools || []).find((s) => Number(s.id) === Number(b.spool_id));
    if (sp) {
      const lbl = formatSpoolFilamentLabelPc(sp);
      if (lbl) return lbl;
    }
  }
  const direct = String(b.filament_label || "").trim();
  if (direct) return direct;
  const partsLbl = formatSpoolFilamentLabelPc({
    material: b.material || b.filament_type || p?.filament_type || "",
    subtype: b.subtype || "",
    color_name: b.color_name || "",
  });
  if (partsLbl && (b.subtype || b.color_name)) return partsLbl;
  const rawName = String(b.spool_name || "").trim();
  if (rawName && !/^(?:Nieprzypisana szpula|Unassigned spool|Bambu Cloud Archive)$/i.test(rawName)) {
    return rawName.replace(/^(?:Bambu Lab|Bambu)\s+/i, "").trim() || rawName;
  }
  return String(b.filament_type || p?.filament_type || "").trim();
}

function formatPrintFilamentsSummaryPc(p) {
  const bd = Array.isArray(p?.slot_breakdown) ? p.slot_breakdown : [];
  const labels = [];
  const seen = new Set();
  for (const b of bd) {
    const lbl = formatBreakdownFilamentLabelPc(b, p);
    if (lbl && !seen.has(lbl.toLowerCase())) {
      seen.add(lbl.toLowerCase());
      labels.push(lbl);
    }
  }
  if (labels.length) return labels.join(" + ");
  return String(p?.filament_type || "").trim();
}

/* Prints History */
async function loadPrints() {
  const gen = state._langGen;
  const reqSeq = (state._printsReqSeq = (state._printsReqSeq || 0) + 1);
  const search = $("#prints-search").value.trim();
  const status = $("#prints-status-filter").value;
  const source = $("#prints-source-filter").value;
  const favOnly = $("#prints-fav-only").checked;
  const qs = new URLSearchParams({ search, status, source, favorites_only: String(favOnly), limit: "250" });
  const [res, an] = await Promise.all([api(`/api/prints?${qs}`), api("/api/analytics").catch(() => null)]);
  if (gen !== state._langGen || reqSeq !== state._printsReqSeq) return;
  state.prints = res.items || [];
  if (an && an.waste) renderWasteStrip(an.waste, "prints-waste-strip");
  else renderWasteStrip(null, "prints-waste-strip");
  const listBox = $("#prints-list");
  if (!res.items.length) {
    listBox.innerHTML = `
      <div class="empty-state-box">
        <div class="empty-state-icon">📜</div>
        <strong>${esc(_t("prints.empty"))}</strong>
      </div>`;
    return;
  }
  listBox.innerHTML = res.items
    .map((p) => {
      const thumb = p.thumbnail_url ? `<img class="print-thumb" src="${esc(p.thumbnail_url)}" alt="" loading="lazy" />` : `<div class="print-thumb-placeholder">🧊</div>`;
      const statusLbl = p.status === "completed" ? _t("prints.completed") : p.status === "printing" ? _t("prints.printing") : _t("prints.failed");
      const statusCls = p.status === "completed" ? "running" : p.status === "printing" ? "idle" : "failed";
      const bdHtml = (p.slot_breakdown || [])
        .map(
          (b) => {
            const cHex = b.color || "#00ae42";
            const dCls = isDarkHexColor(cHex) ? " dark-spool-ring" : "";
            const filLbl = formatBreakdownFilamentLabelPc(b, p);
            const slotTxt = String(b.slot_label || "").trim();
            const labelPart = slotTxt && filLbl ? `${slotTxt} • ${filLbl}` : (filLbl || slotTxt);
            return `<span class="bd-chip"><span class="bd-dot${dCls}" style="background:${esc(cHex)}"></span>${esc(labelPart)}: ${Number(b.grams || 0).toFixed(1)} g</span>`;
          }
        )
        .join("");
      const filSummary = formatPrintFilamentsSummaryPc(p);
      return `
        <div class="print-row-card">
          ${thumb}
          <div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <button class="fav-btn ${p.is_favorite ? "active" : ""}" onclick="toggleFavoritePrint(${p.id}, ${!p.is_favorite})">⭐</button>
              <strong>${esc(p.title)}</strong>
              <span class="source-pill ${esc(p.source)}">${esc(p.source)}</span>
              <span class="state-badge ${statusCls}" style="font-size:0.65rem;padding:2px 7px">${esc(statusLbl)}</span>
              ${safeUrl(p.makerworld_url) ? `<a href="${safeUrl(p.makerworld_url)}" target="_blank" rel="noopener noreferrer" class="mw-link">🌐 MakerWorld ↗</a>` : ""}
              ${safeUrl(p.photo_url) ? `<a href="${safeUrl(p.photo_url)}" target="_blank" rel="noopener noreferrer" class="mw-link">📸 Photo ↗</a>` : ""}
              ${p.has_3mf ? `<a href="/api/prints/${Number(p.id)}/download-3mf" class="mw-link">📥 .3mf</a>` : ""}
            </div>
            <div class="muted-line">${fmtDate(p.completed_at)} • ${fmtDuration(p.duration_seconds)}${filSummary ? ` • ${esc(filSummary)}` : ""}</div>
            ${bdHtml || Number(p.purge_grams) > 0 ? `<div class="breakdown-chips">${bdHtml}${Number(p.purge_grams) > 0 ? `<span class="bd-chip" title="${isPlLang() ? "Płukanie przy zmianie koloru + wieża czyszcząca (wliczone w sumę)" : "Colour-change purge + prime tower (included in the total)"}">♻️ ${isPlLang() ? "odpad" : "waste"} ${Number(p.purge_grams).toFixed(1)} g</span>` : ""}</div>` : ""}
            ${printDetailsHtml(p)}
            ${p.grams_deducted && p.status !== "printing" ? `<button type="button" class="btn btn-ghost btn-sm" style="margin-top:3px" onclick="openUsageCorrection(${Number(p.id)})">✏️ ${isPlLang() ? "Popraw zużycie" : "Correct usage"}</button>` : ""}
            ${(p.status === "cancelled" || p.status === "failed") && !p.grams_deducted ? `
              <div class="quick-deduct-pill">
                <span>⚖️ ${esc(_t("prints.quick_deduct_q", "How much printed?"))} ${p.planned_grams > 0 ? `(${Number(p.planned_grams).toFixed(0)} g)` : ""}</span>
                <button type="button" class="btn btn-secondary btn-sm" onclick="quickDeductPrint(${p.id}, 25, false)">25%</button>
                <button type="button" class="btn btn-secondary btn-sm" onclick="quickDeductPrint(${p.id}, 50, false)">50%</button>
                <button type="button" class="btn btn-secondary btn-sm" onclick="quickDeductPrint(${p.id}, 75, false)">75%</button>
                <button type="button" class="btn btn-primary btn-sm" onclick="quickDeductPrint(${p.id}, null, true)">${esc(_t("prints.quick_deduct_custom", "Custom g"))}</button>
              </div>` : ""}
            ${p.status === "completed" && !p.grams_deducted ? `
              <details style="margin-top:4px;display:inline-block">
                <summary class="btn btn-ghost btn-sm" style="list-style:none;display:inline-flex">⚖️ ${isPlLang() ? "Odlicz ze szpuli" : "Deduct from spool"}</summary>
                <div class="quick-deduct-pill" style="margin-top:5px">
                  <button type="button" class="btn btn-secondary btn-sm" onclick="quickDeductPrint(${p.id}, 25, false)">25%</button>
                  <button type="button" class="btn btn-secondary btn-sm" onclick="quickDeductPrint(${p.id}, 50, false)">50%</button>
                  <button type="button" class="btn btn-secondary btn-sm" onclick="quickDeductPrint(${p.id}, 75, false)">75%</button>
                  <button type="button" class="btn btn-secondary btn-sm" onclick="quickDeductPrint(${p.id}, 100, false)">100%</button>
                  <button type="button" class="btn btn-primary btn-sm" onclick="quickDeductPrint(${p.id}, null, true)">${esc(_t("prints.quick_deduct_custom", "Custom g"))}</button>
                </div>
              </details>` : ""}
          </div>
          <div class="print-row-metrics">
            <div class="print-row-grams">${p.filament_grams.toFixed(2)} g</div>
            <div class="print-row-cost">${fmtPln(p.total_cost_pln)}</div>
          </div>
          <div class="btn-row wrap">
            ${(p.has_3mf || p.makerworld_url) ? `<button class="btn btn-primary btn-sm" onclick="reopenPrintInStudio(${Number(p.id)})">📐 Studio</button>` : ""}
            <button type="button" class="btn btn-secondary btn-sm" title="${isPlLang() ? "Dodaj ponownie do kolejki wydruków" : "Add back to print queue"}" onclick='requeueHistoricalPrintPc(${jsArg(p.title)}, ${Number(p.filament_grams || 0)}, ${Number(p.duration_seconds || 0)}, ${jsArg(p.filament_type || "PLA")}, ${jsArg(p.makerworld_url || "")})'>🔁 ${isPlLang() ? "Kolejka" : "Queue"}</button>
            <button class="btn btn-secondary btn-sm" onclick='openQuoteModal(${jsArg(p.title)}, ${Number(p.filament_grams || 0)}, ${Number(p.duration_seconds || 0)})'>${esc(_t("prints.quote_btn"))}</button>
            <button class="btn btn-ghost btn-sm" onclick="removePrint(${p.id})">🗑️</button>
          </div>
        </div>`;
    })
    .join("");
}

// Slicer settings + objects of a print (from its G-code), collapsed under "⚙️".
// Slicer settings of a job (from the G-code config block) as label/value chips; shared by History and the live view.
function slicerSettingsRows(st, slotBreakdown) {
  const pl = isPlLang();
  const rows = [];
  const add = (lbl, val) => {
    if (val !== undefined && val !== null && val !== false && String(val) !== "") rows.push(`<span><span class="muted-line">${esc(lbl)}:</span> ${esc(String(val))}</span>`);
  };
  const yes = pl ? "tak" : "yes";
  const usedMats = Array.isArray(slotBreakdown)
    ? [...new Set(
        slotBreakdown
          .filter((b) => Number(b.grams || 0) > 0)
          .map((b) => String(b.filament_type || "").trim().toUpperCase().split(/[\s-]+/)[0].replace(/\+$/, ""))
          .filter(Boolean),
      )]
    : [];
  const origProfiles = Array.isArray(st.filament_profiles)
    ? st.filament_profiles.map((x) => String(x || "").trim()).filter(Boolean)
    : [];
  let rawProfiles = origProfiles.slice();
  let rawTemps = st.nozzle_temps
    ? String(st.nozzle_temps).split(/[,;/]/).map((x) => x.trim()).filter(Boolean)
    : [];
  if (!st.prime_tower && usedMats.length && rawProfiles.length > 1) {
    const matchedIdx = rawProfiles
      .map((prof, idx) => (usedMats.some((mat) => new RegExp(`\\b${mat.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`, "i").test(prof)) ? idx : -1))
      .filter((idx) => idx >= 0);
    if (matchedIdx.length && matchedIdx.length < rawProfiles.length) {
      rawProfiles = matchedIdx.map((idx) => origProfiles[idx]);
      if (rawTemps.length === origProfiles.length) {
        rawTemps = matchedIdx.map((idx) => rawTemps[idx]);
      }
    }
  }
  const cleanProfiles = [...new Set(rawProfiles.map((x) => x.replace(/\s*@.*$/, "").trim()).filter(Boolean))];
  const cleanTemps = [...new Set(rawTemps)].map((t) => (/^\d+$/.test(t) ? window.fmtTemp(Number(t), 0) : t));

  add(pl ? "Profil" : "Profile", st.print_profile);
  add(pl ? "Warstwa" : "Layer", st.layer_height ? `${st.layer_height} mm${st.first_layer_height ? ` (${pl ? "1." : "1st"} ${st.first_layer_height})` : ""}` : "");
  add(pl ? "Ścianki" : "Walls", st.walls);
  add(pl ? "Góra/dół" : "Top/bottom", st.top_layers || st.bottom_layers ? `${st.top_layers || "?"}/${st.bottom_layers || "?"}` : "");
  add(pl ? "Wypełnienie" : "Infill", st.infill ? `${st.infill} ${st.infill_pattern || ""}`.trim() : "");
  add(pl ? "Podpory" : "Supports", st.supports === "off" ? (pl ? "brak" : "off") : st.supports);
  add("Brim", st.brim && st.brim !== "no_brim" ? st.brim : "");
  add(pl ? "Wieża czyszcząca" : "Prime tower", st.prime_tower ? yes : "");
  add(pl ? "Prasowanie" : "Ironing", st.ironing && st.ironing !== "no ironing" ? st.ironing : "");
  add(pl ? "Tryb wazy" : "Vase mode", st.vase ? yes : "");
  add(pl ? "Kolejność" : "Sequence", st.sequence && st.sequence !== "by layer" ? st.sequence : "");
  add(pl ? "Stół" : "Bed", st.bed);
  add(pl ? "Dysza" : "Nozzle", st.nozzle ? `${st.nozzle} mm` : "");
  if (cleanTemps.length) add(pl ? "Temp. dyszy" : (cleanTemps.length > 1 ? "Nozzle temps" : "Nozzle temp"), cleanTemps.join(" / "));
  if (st.flow_ratios) add("Flow Ratio", st.flow_ratios);
  if (st.pressure_advance) add("PA K", st.pressure_advance);
  add(pl ? "Szew" : "Seam", st.seam);
  if (cleanProfiles.length) add(pl ? (cleanProfiles.length > 1 ? "Filamenty" : "Filament") : (cleanProfiles.length > 1 ? "Filaments" : "Filament"), cleanProfiles.join(", "));
  add(pl ? "Drukarka" : "Printer", st.printer_profile);
  return rows;
}

// Live: slicer settings of the running job + extra printer facts (nozzle, SD, timelapse, download, firmware…)
function renderLiveJobInfo(anchor, pr) {
  let el = document.getElementById("live-job-info");
  if (!pr || !isPrinterOnline(pr)) {
    if (el) el.remove();
    return;
  }
  const pl = isPlLang();
  const js = pr?.job_settings;
  const info = pr?.printer_info || {};
  const printing = ["RUNNING", "PAUSE", "PREPARE"].includes(String(pr?.gcode_state || "").toUpperCase());
  const chips = [];
  const chip = (txt, warn) => chips.push(`<span class="dry-pill${warn ? " wet" : ""}">${esc(txt)}</span>`);
  if (info.nozzle_diameter) chip(`🔩 ${pl ? "Dysza" : "Nozzle"} ${info.nozzle_diameter} mm${info.nozzle_type ? ` ${String(info.nozzle_type).replace(/_/g, " ")}` : ""}`);
  if (js?.settings?.nozzle && info.nozzle_diameter && Math.abs(Number(js.settings.nozzle) - Number(info.nozzle_diameter)) > 0.01)
    chip(pl ? `⚠️ Plik na dyszę ${js.settings.nozzle} mm` : `⚠️ Sliced for ${js.settings.nozzle} mm`, true);
  if (printing && info.download_pct !== null && info.download_pct !== undefined && info.download_pct > 0 && info.download_pct < 100)
    chip(`⬇️ ${pl ? "Pobieranie pliku" : "Downloading file"} ${info.download_pct}%`);
  if (info.speed_pct && info.speed_pct !== 100) chip(`⚡ ${pl ? "Prędkość" : "Speed"} ${info.speed_pct}%`);
  if (info.sdcard === false) chip(pl ? "💾 Brak karty SD (timelapse niemożliwy)" : "💾 No SD card (no timelapse)", true);
  if (info.timelapse) chip("🎞️ Timelapse");
  if (info.first_layer_inspector) chip(pl ? "🔍 Inspekcja 1. warstwy" : "🔍 First-layer inspection");
  if (info.spaghetti_detector) chip(pl ? "🍝 Wykrywanie spaghetti" : "🍝 Spaghetti detection");
  if (info.firmware_new) chip(`⬆️ ${pl ? "Firmware" : "Firmware"} ${info.firmware_new} ${pl ? "dostępny" : "available"}`);
  const mw = info.makerworld_url && /^https:\/\/makerworld\.com\//.test(info.makerworld_url)
    ? ` <a href="${esc(info.makerworld_url)}" target="_blank" rel="noopener" class="dry-pill">🌐 MakerWorld</a>` : "";
  const rows = printing && js?.settings ? slicerSettingsRows(js.settings) : [];
  const objs = printing && Array.isArray(js?.objects) ? js.objects : [];
  if (!anchor || (!chips.length && !rows.length && !mw)) {
    if (el) el.remove();
    return;
  }
  if (!el) {
    el = document.createElement("div");
    el.id = "live-job-info";
    el.style.cssText = "margin-top:6px;font-size:0.76rem";
    const host = anchor.closest(".job-metrics-row") || anchor;
    (document.getElementById("live-cc-timeline") || host).insertAdjacentElement("afterend", el);
  }
  const wasOpen = el.querySelector("details")?.open;
  el.innerHTML = `<div class="btn-row wrap" style="gap:4px">${chips.join("")}${mw}</div>${
    rows.length
      ? `<details class="print-details" style="margin-top:4px"${wasOpen ? " open" : ""}><summary class="muted-line" style="cursor:pointer">⚙️ ${pl ? "Ustawienia slicera tego wydruku" : "Slicer settings of this print"}</summary>
         <div class="btn-row wrap" style="gap:4px 14px;margin-top:4px">${rows.join("")}</div>${
           objs.length ? `<div class="breakdown-chips" style="margin-top:4px">${objs.map((o) => `<span class="bd-chip">${esc(o.name || "#" + o.id)}${Number(o.grams) > 0 ? ` • ${Number(o.grams).toFixed(1)} g` : ""}</span>`).join("")}</div>` : ""
         }</details>`
      : ""
  }`;
}

// Correct what a finished print used, per spool (e.g. a cancelled print charged in full, or the wrong spool).
window.openUsageCorrection = async (printId) => {
  const pl = isPlLang();
  let p = null;
  try {
    p = await api(`/api/prints/${Number(printId)}`);
  } catch (_) {
    p = null;
  }
  if (!p) return toast(pl ? "Nie znaleziono wydruku" : "Print not found");
  const allDashSpools = state.dashboard?.spools || [];
  const spools = allDashSpools.filter((s) => !s.archived);
  const cur = {};
  (p.slot_breakdown || []).forEach((b) => {
    if (b.spool_id) cur[b.spool_id] = (cur[b.spool_id] || 0) + Number(b.grams || 0);
  });
  const shownIds = new Set(spools.map((s) => Number(s.id)));
  (p.slot_breakdown || []).forEach((b) => {
    const sid = Number(b.spool_id || 0);
    if (!sid || shownIds.has(sid)) return;
    shownIds.add(sid);
    const archivedSp = allDashSpools.find((s) => Number(s.id) === sid);
    spools.push(archivedSp || {
      id: sid,
      material: b.material || b.filament_type || "",
      subtype: b.subtype || "",
      color_name: b.color_name || b.filament_label || b.spool_name || `#${sid}`,
      hex: b.color || "#888888",
      archived: true,
      assigned_slots: [],
    });
  });
  const hasCloudTid = Boolean(String(p.cloud_task_id || p.subtask_id || "").trim());
  document.getElementById("modal-usage-fix")?.remove();
  const wrap = document.createElement("div");
  wrap.id = "modal-usage-fix";
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<div class="modal" style="max-width:540px">
    <div class="modal-header"><h3>✏️ ${pl ? "Popraw zużycie" : "Correct usage"}: ${esc(p.title)}</h3><button class="modal-close" onclick="document.getElementById('modal-usage-fix').remove()">✕</button></div>
    <p class="muted-line">${pl ? "Wpisz, ile naprawdę zeszło z każdej szpuli. Szpule zmienią się tylko o różnicę względem tego, co już odjęto." : "Enter what each spool really used. Spools change only by the difference to what was already deducted."}</p>
    ${hasCloudTid ? `<div style="margin:8px 0">
      <button type="button" class="btn btn-sm" id="usage-fix-cloud-resync">🔄 ${pl ? "Pobierz dokładne gramy z Bambu Cloud" : "Fetch exact grams from Bambu Cloud"}</button>
      <div id="usage-fix-cloud-preview" class="muted-line" style="margin-top:6px"></div>
    </div>` : ""}
    <div style="display:grid;gap:6px;margin:8px 0;max-height:50vh;overflow-y:auto;padding-right:4px">${spools
      .map(
        (s) => `<label style="display:flex;align-items:center;gap:8px"><span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:${esc(s.hex || "#888")};border:1px solid #fff6"></span>
        <span style="flex:1">${esc(`${s.material} ${s.subtype || ""} ${s.color_name || ""}`.replace(/\s+/g, " "))}${s.archived ? ` <span class="muted-line" style="display:inline">(${pl ? "archiwum" : "archived"})</span>` : ""}${(s.assigned_slots || []).length ? ` <span class="muted-line" style="display:inline">(${esc(s.assigned_slots.map((a) => a.label).join(", "))})</span>` : ""}</span>
        <input type="number" min="0" step="0.1" class="usage-fix-inp" data-spool="${Number(s.id)}" value="${cur[s.id] ? Number(cur[s.id]).toFixed(2) : ""}" placeholder="0" style="width:90px"> g</label>`,
      )
      .join("")}</div>
    <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="usage-fix-adjust" checked> ${pl ? "Popraw też stan szpul (odznacz, jeśli szpule już poprawiłeś ręcznie)" : "Also adjust the spools (untick if you already fixed the spools by hand)"}</label>
    <div class="btn-row" style="margin-top:10px;justify-content:flex-end"><button class="btn btn-primary" id="usage-fix-save">${pl ? "Zapisz" : "Save"}</button></div>
  </div>`;
  document.body.appendChild(wrap);
  const resyncBtn = wrap.querySelector("#usage-fix-cloud-resync");
  if (resyncBtn) {
    resyncBtn.addEventListener("click", async () => {
      const prevEl = wrap.querySelector("#usage-fix-cloud-preview");
      resyncBtn.disabled = true;
      if (prevEl) prevEl.textContent = pl ? "Pobieranie dokładnych danych z Bambu Cloud..." : "Fetching exact breakdown from Bambu Cloud...";
      try {
        const cr = await api(`/api/prints/${Number(printId)}/resync-cloud`, { method: "POST" });
        if (!cr || !cr.ok || !Array.isArray(cr.breakdown) || !cr.breakdown.length) {
          const errTxt = cr?.error || (pl ? "Brak danych slotów w Bambu Cloud." : "No per-slot data returned from Bambu Cloud.");
          if (prevEl) prevEl.textContent = `⚠️ ${errTxt}`;
          return;
        }
        const bySpool = {};
        const validInputIds = new Set(Array.from(wrap.querySelectorAll(".usage-fix-inp")).map((i) => Number(i.dataset.spool)));
        let matchedGrams = 0;
        let unmatchedGrams = 0;
        const chips = cr.breakdown.map((b) => {
          const g = Number(b.grams || 0);
          const sid = b.spool_id ? Number(b.spool_id) : 0;
          if (sid && validInputIds.has(sid)) {
            bySpool[sid] = (bySpool[sid] || 0) + g;
            matchedGrams += g;
          } else if (g > 0) {
            unmatchedGrams += g;
          }
          return `<span class="bd-chip"><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${esc(b.color || "#888")};margin-right:4px"></span>${esc(b.slot_label || "AMS")} • ${esc(b.filament_type || "PLA")}: <strong>${g.toFixed(1)} g</strong></span>`;
        });
        const matchedCount = Object.keys(bySpool).length;
        if (matchedCount > 0) {
          wrap.querySelectorAll(".usage-fix-inp").forEach((inp) => {
            const sid = Number(inp.dataset.spool);
            inp.value = bySpool[sid] ? Number(bySpool[sid]).toFixed(2) : "";
          });
        }
        if (prevEl) {
          let noteTxt = "";
          if (matchedCount === 0) {
            noteTxt = pl
              ? `⚠️ Pobrano z Chmury (${Number(cr.total_grams || 0).toFixed(1)} g), ale żadna szpula nie jest obecnie przypisana do tych slotów — nie wyczyszczono pól. Wpisz wartości ręcznie poniżej.`
              : `⚠️ Loaded from Cloud (${Number(cr.total_grams || 0).toFixed(1)} g), but none of those slots match a listed spool — existing inputs were kept. Enter values manually below.`;
          } else if (unmatchedGrams > 0.05) {
            noteTxt = pl
              ? `⚠️ Dopasowano ${matchedGrams.toFixed(1)} g, ale ${unmatchedGrams.toFixed(1)} g pochodzi z nieprzypisanych slotów — dopisz brakujące gramy ręcznie przed zapisem.`
              : `⚠️ Matched ${matchedGrams.toFixed(1)} g, while ${unmatchedGrams.toFixed(1)} g came from unassigned slots — assign the remaining grams manually before saving.`;
          } else {
            noteTxt = pl
              ? `Pobrano z Chmury (${Number(cr.total_grams || 0).toFixed(1)} g). Sprawdź przypisane pola i kliknij Zapisz.`
              : `Loaded from Cloud (${Number(cr.total_grams || 0).toFixed(1)} g). Review the filled values and click Save.`;
          }
          prevEl.innerHTML = `<div class="breakdown-chips" style="margin-top:4px">${chips.join("")}</div><div style="margin-top:4px">${noteTxt}</div>`;
        }
      } catch (err) {
        if (prevEl) prevEl.textContent = `⚠️ ${err?.message || (pl ? "Błąd połączenia z Bambu Cloud." : "Bambu Cloud request failed.")}`;
      } finally {
        resyncBtn.disabled = false;
      }
    });
  }
  const saveBtn = wrap.querySelector("#usage-fix-save");
  saveBtn.addEventListener("click", async () => {
    if (saveBtn.disabled) return;
    saveBtn.disabled = true;
    try {
      const entries = [...wrap.querySelectorAll(".usage-fix-inp")]
        .map((i) => ({ spool_id: Number(i.dataset.spool), grams: Number(i.value || 0) }))
        .filter((e) => e.grams > 0);
      const res = await api(`/api/prints/${Number(printId)}/correct-usage`, {
        method: "POST",
        body: JSON.stringify({ entries, adjust_spools: wrap.querySelector("#usage-fix-adjust").checked }),
      });
      if (res?.ok) {
        wrap.remove();
        toast(pl ? `✅ Poprawiono: ${Number(res.print?.filament_grams || 0).toFixed(1)} g` : `✅ Corrected: ${Number(res.print?.filament_grams || 0).toFixed(1)} g`);
        loadPrints();
        loadDashboard();
      }
    } catch (err) {
      toast(err?.message || (pl ? "Błąd zapisu korekty" : "Failed to save correction"), "error");
    } finally {
      saveBtn.disabled = false;
    }
  });
};

function printDetailsHtml(p) {
  const st = p.settings;
  const objs = Array.isArray(p.objects) ? p.objects : [];
  if (!st && !objs.length) return "";
  const pl = isPlLang();
  const rows = [];
  if (st) rows.push(...slicerSettingsRows(st, p.slot_breakdown));
  const objSum = objs.reduce((acc, o) => acc + (Number(o.grams) > 0 ? Number(o.grams) : 0), 0);
  const extraG = Number(p.filament_grams || 0) - objSum;
  const extraChip = objSum > 0 && extraG >= 0.5
    ? `<span class="bd-chip" style="opacity:0.85">${pl ? "Podpory / brim / odpad" : "Supports / brim / waste"} • +${extraG.toFixed(1)} g</span>`
    : "";
  const objHtml = objs.length
    ? `<div style="margin-top:6px"><strong>${pl ? "Obiekty na stole" : "Objects on the plate"} (${objs.length})</strong><div class="breakdown-chips">${objs
        .map((o) => `<span class="bd-chip">${esc(o.name || "#" + o.id)}${Number(o.grams) > 0 ? ` • ${Number(o.grams).toFixed(1)} g` : ""}</span>`)
        .join("")}${extraChip}</div></div>`
    : "";
  return `<details class="print-details" style="margin-top:4px"><summary class="muted-line" style="cursor:pointer">⚙️ ${pl ? "Ustawienia druku i obiekty" : "Print settings & objects"}</summary>
    <div class="btn-row wrap" style="gap:4px 14px;margin-top:4px">${rows.join("")}</div>${objHtml}</details>`;
}

window.toggleFavoritePrint = async (printId, fav) => {
  await api(`/api/prints/${printId}`, { method: "PATCH", body: JSON.stringify({ is_favorite: fav }) });
  loadPrints();
  loadDashboard();
};

/* Client Orders, Printer ROI, Maintenance & Analytics */
window.setPcAnalyticsPeriod = (days) => {
  state._analyticsDays = Math.max(0, Number(days) || 0);
  document.querySelectorAll("#pc-analytics-period-pills [data-an-days]").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.anDays) === state._analyticsDays);
  });
  loadMaintenanceAndAnalytics();
};

async function loadMaintenanceAndAnalytics() {
  state._everLoaded = state._everLoaded || {};
  state._everLoaded.maint = true;
  const reqSeq = (state._maintReqSeq = (state._maintReqSeq || 0) + 1);
  const gen = state._langGen;
  const anDays = Number(state._analyticsDays || 0);
  const anUrl = anDays > 0 ? `/api/analytics?days=${encodeURIComponent(anDays)}` : "/api/analytics";
  const [maint, an, ord] = await Promise.all([api("/api/maintenance"), api(anUrl), api("/api/orders")]);
  if (gen !== state._langGen || reqSeq !== state._maintReqSeq) return;
  state.orders = ord?.items || [];
  const spec = resolvePrinterSpec();
  const pl = isPlLang();

  // Localize period switcher buttons
  document.querySelectorAll("#pc-analytics-period-pills [data-an-days]").forEach((b) => {
    const d = Number(b.dataset.anDays);
    b.classList.toggle("active", d === anDays);
    b.textContent = d === 0 ? (pl ? "Wszystko" : "All time") : (pl ? `${d} dni` : `${d}d`);
  });
  if ($("#pc-an-hdr-title")) $("#pc-an-hdr-title").textContent = pl ? "📊 Zaawansowane statystyki i planowanie zakupów szpul" : "📊 Advanced Analytics & Spool Restock Advisor";
  if ($("#pc-an-hdr-sub")) $("#pc-an-hdr-sub").textContent = pl
    ? "Wydajność, koszty, rytm druku, najczęstsze kolory i prognoza kiedy oraz jakie szpule zamówić"
    : "Efficiency, costs, printing rhythm, top colors, and forecast of when & which spools to buy";
  if ($("#pc-an-colors-title")) $("#pc-an-colors-title").textContent = pl ? "🎨 Najczęściej używane kolory i filamenty" : "🎨 Most Used Colors & Filaments";
  if ($("#pc-an-colors-sub")) $("#pc-an-colors-sub").textContent = pl ? "Pełne nazwy (materiał + typ + kolor), gramy i koszt" : "Full names (material + subtype + color), grams & cost";
  if ($("#pc-an-rhythm-title")) $("#pc-an-rhythm-title").textContent = pl ? "📅 Kiedy drukujesz, serie i rekordy" : "📅 Printing Rhythm, Streaks & Records";
  if ($("#pc-an-rhythm-sub")) $("#pc-an-rhythm-sub").textContent = pl ? "Rozkład dni tygodnia, pory dnia, rekordy i kondycja magazynu" : "Weekday/time distribution, records & inventory health";

  const shopListData = an?.filament_shopping_list || state.dashboard?.filament_shopping_list;
  renderFilamentShoppingListCard(shopListData, "analytics-shopping-list-card");

  if (ord && ord.roi) {
    const r = ord.roi;
    $("#roi-summary-line").innerHTML =
      `💰 <strong>${fmtPln(r.total_revenue_pln)}</strong> • Net: <strong style="color:#4ade80">+${fmtPln(r.total_profit_pln)}</strong> / ${fmtPln(r.printer_price_pln)} → <strong>ROI ${r.roi_pct}% (${esc(spec.model)})</strong>`;
    $("#roi-progress-bar").style.width = `${Math.min(100, r.roi_pct)}%`;
    const orderStatusLabel = (st) => {
      const key = String(st || "").trim().toLowerCase();
      if (key === "rozliczone" || key === "paid") return _t("maint.paid_badge");
      if (key === "wycenione" || key === "quoted") return _t("maint.order_status_quoted");
      if (key === "w_druku" || key === "printing") return _t("maint.order_status_printing");
      if (key === "gotowe" || key === "ready") return _t("maint.order_status_ready");
      return String(st || "").toUpperCase();
    };
    $("#client-orders-list").innerHTML = ord.items.length
      ? ord.items
          .map(
            (o) => `
          <div class="log-item">
            <div>
              <strong>💼 ${esc(o.title)} (${o.quantity}×) — 👤 ${esc(o.client_name)}</strong>
              <div class="muted-line"><strong>${fmtPln(o.price_charged_pln)}</strong> • <strong style="color:#4ade80">+${fmtPln(o.profit_pln)}</strong> • <strong>${esc(orderStatusLabel(o.status))}</strong></div>
            </div>
            <div class="btn-row">
              ${!["rozliczone", "paid"].includes(String(o.status || "").trim().toLowerCase()) ? `<button class="btn btn-primary btn-sm" onclick="markOrderPaid(${o.id})">${esc(_t("maint.mark_paid"))}</button>` : `<span class="slot-tag rfid">${esc(_t("maint.paid_badge"))}</span>`}
              <button class="btn btn-danger-ghost btn-sm" onclick="removeClientOrder(${o.id})">🗑️</button>
            </div>
          </div>`
          )
          .join("")
      : `<div class="empty-state-box" style="padding:18px"><div class="empty-state-icon">💼</div><strong>${esc(_t("maint.orders_empty"))}</strong></div>`;
  }
  $("#maint-total-hours-badge").textContent = _t("maint.hours_badge", { model: spec.model, hours: maint.total_hours.toFixed(1) });
  $("#maint-items-grid").innerHTML = maint.items.length
    ? maint.items
        .map((it) => {
          const barCls = it.status === "due" ? "crit" : it.status === "soon" ? "low" : "";
          const stTxt = it.status === "due" ? _t("maint.due_now", { hrs: Math.abs(it.hours_remaining).toFixed(1) }) : _t("maint.in_hours", { hrs: it.hours_remaining.toFixed(1) });
          const itemName = pl ? trMaintItemNamePl(it.name) : trMaintItemName(it.name);
          const itemDesc = pl ? trMaintItemDescPl(it.description) : trMaintItemDesc(it.description);
          return `
            <div class="spool-card ${it.status === "due" ? "spool-due" : ""}">
              <div style="display:flex;justify-content:space-between;gap:8px">
                <div><h3>${esc(it.icon)} ${esc(itemName)}</h3><div class="muted-line">${esc(itemDesc)}</div></div>
                <span class="dry-pill ${esc(it.status)}">${it.pct_worn.toFixed(0)}%</span>
              </div>
              <div>
                <div style="display:flex;justify-content:space-between;font-size:0.78rem;margin-bottom:4px">
                  <span>${esc(_t("maint.since_last"))} <strong>${it.hours_since.toFixed(1)}h / ${Number(it.interval_hours || 50).toFixed(0)}h</strong></span><span class="muted-line">${esc(stTxt)}</span>
                </div>
                <div class="mini-bar"><div class="mini-bar-fill ${barCls}" style="width:${Math.max(0, Math.min(100, Number(it.pct_worn) || 0))}%"></div></div>
              </div>
              <div class="btn-row wrap">
                <button class="btn ${it.status === "due" ? "btn-primary" : "btn-secondary"} btn-sm" style="flex:1" onclick="performMaint(${it.id})">${esc(_t("maint.perform_now"))}</button>
                <button type="button" class="btn btn-secondary btn-sm" title="${pl ? "Zmień interwał (godziny)" : "Edit interval (hours)"}" onclick="editMaintIntervalPc(${it.id}, ${Number(it.interval_hours || 50)})">✏️</button>
                <button type="button" class="btn btn-danger-ghost btn-sm" title="${pl ? "Usuń zadanie serwisowe" : "Delete maintenance task"}" onclick="deleteMaintItemPc(${it.id})">🗑️</button>
              </div>
            </div>`;
        })
        .join("")
    : `<div class="empty-state-box" style="padding:20px"><div class="empty-state-icon">🛠️</div><strong>${pl ? "Harmonogram serwisowy pojawi się po dodaniu drukarki" : "Maintenance schedule appears once a printer is configured"}</strong></div>`;

  $("#maint-logs-list").innerHTML = maint.logs.slice(0, 12).map(
    (l) => `<div class="log-item"><div><strong>✅ ${esc(pl ? trMaintItemNamePl(l.item_name) : trMaintItemName(l.item_name))}</strong>${l.notes ? ` — ${esc(l.notes)}` : ""}</div><div class="muted-line">${fmtDate(l.performed_at)} • ${Number(l.hours_at_maintenance).toFixed(1)} ${_t("unit.hours_short")}</div></div>`
  ).join("");

  const s = an.summary || {};
  const st = an.streaks || {};
  const drySt = an.drying_stats || {};
  const eff = an.efficiency || {};
  const mom = an.mom_comparison || {};
  const out = an.outcomes || {};
  const iv = an.inventory_valuation || {};
  const broi = an.business_roi || {};
  const curCode = String(state.dashboard?.settings?.currency || "PLN").toUpperCase();
  const curLbl = curCode === "USD" ? "$" : curCode === "GBP" ? "£" : curCode === "EUR" ? "€" : curCode === "CZK" ? "Kč" : (pl ? "zł" : "PLN");
  const kgFmt = (g) => {
    const n = Number(g || 0);
    return n >= 1000 ? `${(n / 1000).toFixed(2)} kg` : `${Math.round(n)} g`;
  };
  const fmtDelta = (d) => {
    if (d === null || d === undefined || !Number.isFinite(Number(d))) return `<span class="muted-line" style="font-size:0.72rem;display:inline">—</span>`;
    const num = Number(d);
    const col = num > 0 ? "#38bdf8" : num < 0 ? "#4ade80" : "var(--text-muted)";
    return `<span style="font-size:0.74rem;font-weight:700;color:${col}">${num > 0 ? "▲" : num < 0 ? "▼" : "•"}${Math.abs(num).toFixed(0)}%</span>`;
  };
  const trendBadge = st.trend_pct === null || st.trend_pct === undefined
    ? ""
    : ` <span style="font-size:0.75rem;color:${st.trend_pct > 0 ? "#fbbf24" : "#4ade80"}">${st.trend_pct > 0 ? "▲" : "▼"}${Math.abs(st.trend_pct)}%</span>`;

  const kpiGrid = $("#analytics-kpi-grid");
  if (kpiGrid) {
    kpiGrid.innerHTML = [
      { l: pl ? "Wydruki (udane / wszystkie)" : "Prints (done / total)", v: `${Number(s.completed_count || 0)} / ${Number(s.total_finished || 0)} (${s.success_rate_pct == null ? "—" : `${Number(s.success_rate_pct).toFixed(1)}%`})` },
      { l: pl ? "Zużyty filament" : "Filament used", v: `${kgFmt(s.total_grams)}${trendBadge}` },
      { l: pl ? "Łączny koszt (mat.+prąd)" : "Total cost (mat.+power)", v: `${fmtPln(s.combined_cost_pln || 0)}` },
      { l: pl ? "Średnio / wydruk" : "Avg / print", v: `${fmtPln(s.cost_per_print_pln || 0)} • ${Math.round(s.avg_grams_per_print || 0)} g` },
      { l: pl ? "Koszt / godz. i / g" : "Cost / hour & / g", v: `${fmtPln(s.cost_per_hour_pln || 0)}/h • ${(Number(s.cost_per_gram_pln || 0) * getFxRate(curCode)).toFixed(3)} ${curLbl}/g` },
      { l: pl ? "Średnia prędkość druku" : "Avg throughput", v: `${Number(eff.grams_per_hour_avg || 0).toFixed(1)} g/h` },
      { l: pl ? "Czas pracy / Obciążenie" : "Runtime / Duty cycle", v: `${Number(s.total_hours || 0).toFixed(1)} h (${Number(eff.duty_cycle_pct || 0).toFixed(1)}%)` },
      { l: pl ? "Struktura kosztów (Mat./Prąd)" : "Cost split (Fil./Power)", v: `${Number(eff.fil_share_pct ?? 100).toFixed(0)}% / ${Number(eff.energy_share_pct ?? 0).toFixed(0)}% (${Number(s.energy_kwh || 0).toFixed(2)} kWh)` },
      { l: pl ? "Wartość filamentu na półce" : "Active stock value", v: `${fmtPln(iv.total_remaining_value_pln ?? an.inventory_health?.total_stock_value_pln ?? 0)}` },
      { l: pl ? "Potencjał taryfy nocnej G12" : "Est. night-tariff savings", v: `~${fmtPln(eff.est_night_tariff_savings_pln || 0)} (${Number(eff.night_prints_share_pct || 0).toFixed(0)}% 🌙)` },
      { l: pl ? "Tempo tygodniowe" : "Weekly pace", v: `~${kgFmt(st.grams_per_week || 0)}/${pl ? "tydz." : "wk"}` },
      { l: pl ? "Suszenie / Spłata ROI" : "Drying / Printer ROI", v: `${Number(drySt.total_sessions || 0)}× (${Number(drySt.total_hours || 0).toFixed(1)}h) • ${Number(broi.printer_payoff_pct || 0).toFixed(0)}% ROI` },
    ].map((c) => `<div class="waste-kpi"><div class="waste-kpi-lbl">${esc(c.l)}</div><div class="waste-kpi-val">${c.v}</div></div>`).join("");
  }

  // Segmented Outcome & Reliability Bar
  const outEl = $("#analytics-outcomes-bar");
  if (outEl) {
    const okPct = Number(out.ok_pct ?? s.success_rate_pct ?? 0);
    const canPct = Number(out.cancel_pct ?? 0);
    const failPct = Number(out.fail_pct ?? 0);
    outEl.innerHTML = `<div style="padding:10px 12px;border-radius:10px;background:rgba(255,255,255,0.025);border:1px solid var(--border)">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;font-size:0.78rem;margin-bottom:6px">
        <strong>🎯 ${pl ? "Niezawodność wydruków i bilans strat" : "Print Outcomes & Waste Breakdown"}</strong>
        <span>
          <span style="color:#4ade80;font-weight:700">✅ ${pl ? "Ukończone" : "Completed"}: ${Number(out.ok_cnt ?? s.completed_count ?? 0)} (${okPct.toFixed(1)}%)</span> •
          <span style="color:#fbbf24">⏹️ ${pl ? "Anulowane" : "Cancelled"}: ${Number(out.cancel_cnt ?? s.cancelled_count ?? 0)} (${canPct.toFixed(1)}%)</span> •
          <span style="color:#f87171">❌ ${pl ? "Błędy" : "Failed"}: ${Number(out.fail_cnt ?? s.failed_count ?? 0)} (${failPct.toFixed(1)}%)</span>
        </span>
      </div>
      <div style="display:flex;height:9px;border-radius:999px;overflow:hidden;background:rgba(255,255,255,0.06)">
        <div style="width:${okPct}%;background:#22c55e"></div>
        <div style="width:${canPct}%;background:#f59e0b"></div>
        <div style="width:${failPct}%;background:#ef4444"></div>
      </div>
      <div class="muted-line" style="margin-top:6px;font-size:0.74rem">
        ♻️ ${pl ? "Płukanie wielokolorowe (Purge + wieża)" : "Multicolor purge + tower"}: <strong>${Number(out.completed_purge_grams ?? s.completed_purge_grams ?? 0).toFixed(1)} g</strong> •
        🗑️ ${pl ? "Straty na przerwanych/błędnych" : "Failed/cancelled scrap"}: <strong>${Number(out.failed_scrap_grams ?? s.failed_scrap_grams ?? 0).toFixed(1)} g</strong> •
        💸 ${pl ? "Łączny koszt odpadu" : "Total waste cost"}: <strong>${fmtPln(out.wasted_pln ?? s.total_waste_cost_pln ?? 0)}</strong>
      </div>
    </div>`;
  }

  // 30-Day Month-over-Month (MoM) Comparison Strip
  const momEl = $("#analytics-mom-strip");
  if (momEl) {
    momEl.innerHTML = `<div style="padding:10px 12px;border-radius:10px;background:rgba(56,189,248,0.06);border:1px solid rgba(56,189,248,0.22)">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px">
        <strong style="font-size:0.79rem">📈 ${pl ? "Porównanie 30 dni vs poprzednie 30 dni (MoM)" : "Last 30 Days vs Previous 30 Days (MoM)"}</strong>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px;font-size:0.78rem">
        <div><span class="muted-line">${pl ? "Filament 30d:" : "30d Filament:"}</span> <strong>${kgFmt(mom.cur_30d_grams || 0)}</strong> ${fmtDelta(mom.grams_delta_pct)} <span class="muted-line">(${pl ? "poprz." : "prev."} ${kgFmt(mom.prev_30d_grams || 0)})</span></div>
        <div><span class="muted-line">${pl ? "Wydruki 30d:" : "30d Prints:"}</span> <strong>${Number(mom.cur_30d_prints || 0)}</strong> ${fmtDelta(mom.prints_delta_pct)} <span class="muted-line">(${pl ? "poprz." : "prev."} ${Number(mom.prev_30d_prints || 0)})</span></div>
        <div><span class="muted-line">${pl ? "Czas druku 30d:" : "30d Print time:"}</span> <strong>${Number(mom.cur_30d_hours || 0).toFixed(1)} h</strong> ${fmtDelta(mom.hours_delta_pct)} <span class="muted-line">(${pl ? "poprz." : "prev."} ${Number(mom.prev_30d_hours || 0).toFixed(1)} h)</span></div>
        <div><span class="muted-line">${pl ? "Koszt 30d:" : "30d Cost:"}</span> <strong>${fmtPln(mom.cur_30d_cost_pln || 0)}</strong> ${fmtDelta(mom.cost_delta_pct)} <span class="muted-line">(${pl ? "poprz." : "prev."} ${fmtPln(mom.prev_30d_cost_pln || 0)})</span></div>
      </div>
    </div>`;
  }

  // 30/60-day Material Restock Planner & Watch List (15-45d)
  const restockCard = $("#analytics-restock-planner-card");
  if (restockCard) {
    const matDem = Array.isArray(shopListData?.material_demand_30d) ? shopListData.material_demand_30d : [];
    const watch = Array.isArray(shopListData?.watch_items) ? shopListData.watch_items : [];
    const leadD = Number(shopListData?.reorder_lead_days || 5);
    const matRows = matDem.length
      ? `<div class="cs-table-wrap"><table class="cs-table">
          <thead><tr>
            <th>${pl ? "Materiał" : "Material"}</th>
            <th>${pl ? "W magazynie" : "In stock"}</th>
            <th>${pl ? "Tempo / tydz." : "Burn / wk"}</th>
            <th>${pl ? "Zapotrzeb. 30d" : "30d demand"}</th>
            <th>${pl ? "Zapas na" : "Runway"}</th>
            <th>${pl ? "Ile dokupić (30d / 60d)" : "Buy (30d / 60d)"}</th>
          </tr></thead>
          <tbody>${matDem.map((m) => {
            const rw = m.runway_days !== null && m.runway_days !== undefined ? `${m.runway_days} ${pl ? "dni" : "d"}` : "∞";
            const rwColor = m.runway_days !== null && m.runway_days <= leadD ? "#fca5a5" : (m.runway_days !== null && m.runway_days <= 21 ? "#fde68a" : "#4ade80");
            const buyTxt = m.recommended_rolls_30d > 0
              ? `<strong style="color:#fca5a5">+${m.recommended_rolls_30d}× 1kg</strong> (~${fmtPln(m.est_cost_30d_pln)})`
              : (m.recommended_rolls_60d > 0
                ? `<span style="color:#fde68a">0 / +${m.recommended_rolls_60d}× (60d)</span>`
                : `<span style="color:#4ade80">✅ OK</span>`);
            return `<tr>
              <td><strong>${esc(m.material)}</strong> <span class="muted-line" style="display:inline">(${m.active_spools})</span></td>
              <td>${kgFmt(m.free_stock_g)}</td>
              <td>${Math.round(m.grams_per_week || 0)} g</td>
              <td>${kgFmt(m.demand_30d_g)}</td>
              <td><strong style="color:${rwColor}">${esc(rw)}</strong></td>
              <td>${buyTxt}</td>
            </tr>`;
          }).join("")}</tbody>
        </table></div>`
      : `<div class="muted-line">${pl ? "Dodaj szpule i wykonaj kilka wydruków, aby wyliczyć 30- i 60-dniową prognozę zakupów." : "Add spools and complete a few prints to unlock 30/60-day restock forecasting."}</div>`;

    const watchHtml = watch.length
      ? `<div style="margin-top:12px">
          <div style="font-weight:700;font-size:0.84rem;margin-bottom:6px">👀 ${pl ? "Obserwuj (skończą się za 15–45 dni — dobre do dorzucenia w pakiet 4+ rolek):" : "Watch List (running out in 15–45d — ideal to bundle for 4+ roll discounts):"}</div>
          <div class="shopping-list-grid">${watch.map((w) => {
            const dotCls = isDarkHexColor(w.hex) ? " dark-spool-ring" : "";
            const lbl = w.filament_label || `${w.material} ${w.subtype || ""} ${w.color_name || ""}`.replace(/\s+/g, " ").trim();
            const sp = _forecastSplitOf(w);
            return `<div class="shopping-item-row" style="border-color:rgba(56,189,248,0.35)">
              <div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1">
                <span class="bd-dot${dotCls}" style="background:${esc(w.hex || "#38bdf8")};width:12px;height:12px;flex-shrink:0"></span>
                <div style="min-width:0">
                  <strong style="font-size:0.8rem">#${w.spool_id} ${esc(lbl)}</strong> <span class="slot-tag" style="font-size:0.7rem">${esc(_fmtForecastSplitLabel(sp.refillQty, sp.spoolQty, pl))}</span>
                  <div class="muted-line" style="font-size:0.72rem">${Math.round(w.free_after_queue_g)} g • ~${Math.round(w.grams_per_week || 0)} g/${pl ? "tydz." : "wk"} • ⏳ ~${w.days_remaining} ${pl ? "dni" : "d"}${w.reorder_by_date ? ` • 📆 ${pl ? "Zamów do" : "Order by"} <strong>${fmtShortDayMonth(w.reorder_by_date)}</strong>` : ""}</div>
                </div>
              </div>
              <button type="button" class="btn btn-ghost btn-sm" onclick="addForecastItemToShopping(${Number(w.spool_id)}, ${sp.qty}, ${sp.refillQty}, ${sp.spoolQty})">🛒 +${sp.qty}</button>
            </div>`;
          }).join("")}</div>
        </div>`
      : "";

    restockCard.innerHTML = `
      <div class="card-header" style="margin-bottom:8px">
        <div>
          <h2 style="font-size:0.96rem">📦 ${pl ? "Planer zakupów filamentu (30 / 60 dni) — Kiedy i jakie szpule kupować" : "Filament Restock Planner (30 / 60 Days) — When & What to Buy"}</h2>
          <div class="muted-line">${pl ? `Uwzględnia tempo zużycia z ostatnich 30 dni, kolejkę wydruków i czas dostawy (${leadD} dni)` : `Factors in 30-day burn rate, queued jobs, and ${leadD}-day shipping lead time`}</div>
        </div>
        <button type="button" class="btn btn-secondary btn-sm" onclick="switchTab('spools');setPcSpoolsSub('shopping')">🛒 ${pl ? "Otwórz listę zakupów" : "Open Shopping List"}</button>
      </div>
      ${matRows}
      ${watchHtml}
    `;
  }

  renderWasteStrip(an?.waste, "analytics-waste-strip");
  renderWasteStrip(an?.waste, "prints-waste-strip");
  $("#analytics-summary-line").textContent = pl
    ? `Skuteczność: ${s.success_rate_pct}% • Średnio: ${s.avg_grams_per_print} g (${s.avg_minutes_per_print} min) • Energia: ${s.energy_kwh} kWh`
    : `Success: ${s.success_rate_pct}% • Avg: ${s.avg_grams_per_print} g (${s.avg_minutes_per_print} min) • Power: ${s.energy_kwh} kWh`;
  const maxG = Math.max(10, ...(an.daily_14d || []).map((d) => Number(d.grams || 0)));
  $("#chart-daily-bars").innerHTML = (an.daily_14d || []).map((d) => {
    const hPct = Math.max(4, Math.round((Number(d.grams || 0) / maxG) * 100));
    return `<div class="bar-col"><div class="bar-val">${Math.round(Number(d.grams || 0))}g</div><div class="bar-fill" style="height:${hPct}%"></div><div class="bar-lbl">${esc(String(d.day || "").slice(5))}</div></div>`;
  }).join("");

  // 6-Month Visual Dual-Bar Trend Chart
  const monBarsEl = $("#chart-monthly-bars");
  if (monBarsEl) {
    const mon6 = (an.monthly || []).slice(0, 6).reverse();
    if (mon6.length) {
      const mxMG = Math.max(10, ...mon6.map((m) => Number(m.grams || 0)));
      const mxMC = Math.max(5, ...mon6.map((m) => Number(m.filament_pln || 0) + Number(m.energy_pln || 0)));
      monBarsEl.innerHTML = `<div style="padding:10px;border-radius:10px;background:rgba(255,255,255,0.02);border:1px solid var(--border)">
        <div class="muted-line" style="font-size:0.73rem;margin-bottom:6px;display:flex;justify-content:space-between">
          <span>📊 ${pl ? "Trend 6-miesięczny" : "6-Month Trend"}</span>
          <span><span style="color:#00ae42">■</span> ${pl ? "Filament (g)" : "Grams"} &nbsp; <span style="color:#38bdf8">■</span> ${pl ? "Koszt" : "Cost"} (${curLbl})</span>
        </div>
        <div style="display:flex;align-items:flex-end;gap:10px;height:96px;padding-top:14px">
          ${mon6.map((m) => {
            const gV = Number(m.grams || 0);
            const cV = Number(m.filament_pln || 0) + Number(m.energy_pln || 0);
            const gh = Math.max(4, Math.round((gV / mxMG) * 64));
            const ch = Math.max(4, Math.round((cV / mxMC) * 64));
            return `<div style="flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;gap:3px">
              <div style="font-size:0.65rem;color:var(--text-muted);white-space:nowrap">${kgFmt(gV)}</div>
              <div style="display:flex;align-items:flex-end;gap:3px;width:100%;max-width:44px;height:66px;justify-content:center">
                <div title="${kgFmt(gV)}" style="flex:1;height:${gh}px;background:#00ae42;border-radius:3px 3px 0 0"></div>
                <div title="${fmtPln(cV)}" style="flex:1;height:${ch}px;background:#38bdf8;border-radius:3px 3px 0 0"></div>
              </div>
              <div style="font-size:0.68rem;color:var(--text-muted)">${esc(String(m.month || "").slice(2))}</div>
            </div>`;
          }).join("")}
        </div>
      </div>`;
    } else {
      monBarsEl.innerHTML = "";
    }
  }

  $("#chart-materials-list").innerHTML = (an.by_material || []).map(
    (m) => `<div class="log-item"><div><strong>🧵 ${esc(m.material)}</strong> (${m.count} • <span style="color:#4ade80">${Number(m.success_rate_pct ?? 100).toFixed(0)}% OK</span>)</div><div><strong>${Number(m.grams || 0).toFixed(1)} g</strong> • <span style="color:#4ade80">${fmtPln(m.cost_pln || 0)}</span></div></div>`
  ).join("");

  $("#chart-monthly-list").innerHTML = (an.monthly || []).map(
    (m) => `<div class="log-item"><div><strong>📅 ${esc(m.month)}</strong> (${m.prints_count}× • ${kgFmt(m.grams || 0)} • ${Number(m.hours || 0).toFixed(1)}h)</div><strong>${fmtPln(Number(m.filament_pln || 0) + Number(m.energy_pln || 0))}</strong></div>`
  ).join("");

  // Top Colors & Filaments Leaderboard (with full PLA Matte Ash Gray names)
  const topColsEl = $("#analytics-top-colors-list");
  if (topColsEl) {
    const cols = Array.isArray(an.by_color) ? an.by_color : [];
    const maxColG = Math.max(1, ...cols.map((c) => Number(c.grams || 0)));
    topColsEl.innerHTML = cols.length
      ? cols.map((c) => {
          const pct = Math.max(4, Math.round((Number(c.grams || 0) / maxColG) * 100));
          const dotCls = isDarkHexColor(c.hex) ? " dark-spool-ring" : "";
          return `<div class="log-item" style="flex-direction:column;align-items:stretch;gap:5px">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
              <span style="display:flex;align-items:center;gap:7px;min-width:0"><span class="bd-dot${dotCls}" style="background:${esc(c.hex || "#00ae42")};width:12px;height:12px;flex-shrink:0"></span><strong style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.name)}</strong> <span class="muted-line" style="display:inline">(${Number(c.prints_count || 0)}×)</span></span>
              <span style="white-space:nowrap"><strong>${kgFmt(c.grams)}</strong> • <span style="color:#4ade80">${fmtPln(c.cost_pln || 0)}</span></span>
            </div>
            <div style="height:6px;border-radius:4px;background:rgba(255,255,255,0.08);overflow:hidden"><div style="height:100%;width:${pct}%;background:${esc(c.hex || "#00ae42")};border-radius:4px"></div></div>
          </div>`;
        }).join("")
      : `<div class="muted-line">${pl ? "Brak danych o kolorach w wybranym okresie." : "No color usage data in this period."}</div>`;
  }

  // Brand Leaderboard
  const brandsEl = $("#analytics-brands-box");
  if (brandsEl) {
    const brands = Array.isArray(an.by_brand) ? an.by_brand : [];
    const mxBG = Math.max(1, ...brands.map((b) => Number(b.total_used_g || 0) + Number(b.remaining_g || 0)));
    brandsEl.innerHTML = brands.length
      ? `<div style="border-top:1px solid var(--border);padding-top:10px">
          <div style="font-weight:700;font-size:0.84rem;margin-bottom:7px">🏷️ ${pl ? "Ranking producentów filamentu (zużycie + zapas)" : "Filament Brand Leaderboard (used + in stock)"}</div>
          <div class="logs-list">${brands.slice(0, 8).map((b) => {
            const uPct = Math.max(3, Math.round((Number(b.total_used_g || 0) / mxBG) * 100));
            return `<div class="log-item" style="flex-direction:column;align-items:stretch;gap:4px">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:0.8rem">
                <span><strong>${esc(b.brand)}</strong> <span class="muted-line" style="display:inline">(${b.active_spools}/${b.spools_count} ${pl ? "szpul" : "spools"} • ~${fmtPln(b.avg_cost_per_kg)}/kg)</span></span>
                <span><strong>${kgFmt(b.total_used_g)}</strong> ${pl ? "zużyto" : "used"} • <span style="color:#4ade80">${kgFmt(b.remaining_g)} (${fmtPln(b.stock_value_pln)})</span></span>
              </div>
              <div style="height:5px;border-radius:3px;background:rgba(255,255,255,0.07);overflow:hidden"><div style="height:100%;width:${uPct}%;background:#38bdf8;border-radius:3px"></div></div>
            </div>`;
          }).join("")}</div>
        </div>`
      : "";
  }

  // 7x4 Weekly x Time-of-Day Heatmap
  const hmEl = $("#analytics-heatmap-box");
  if (hmEl) {
    const hm = Array.isArray(an.heatmap_7x4) && an.heatmap_7x4.length === 7 ? an.heatmap_7x4 : Array.from({ length: 7 }, () => [0, 0, 0, 0]);
    const hmG = Array.isArray(an.heatmap_7x4_grams) && an.heatmap_7x4_grams.length === 7 ? an.heatmap_7x4_grams : Array.from({ length: 7 }, () => [0, 0, 0, 0]);
    const mxCell = Math.max(1, ...hm.flat());
    const wdShort = pl ? ["Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd"] : ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
    const slotHdrs = pl ? ["🌙 00–06", "🌅 06–12", "☀️ 12–18", "🌆 18–24"] : ["🌙 00–06", "🌅 06–12", "☀️ 12–18", "🌆 18–24"];
    hmEl.innerHTML = `<div style="padding:10px;border-radius:10px;background:rgba(255,255,255,0.02);border:1px solid var(--border)">
      <div style="font-size:0.76rem;font-weight:700;margin-bottom:6px">🗓️ ${pl ? "Mapa aktywności 7×4 (Dzień tygodnia × Pora dnia)" : "7×4 Activity Heatmap (Weekday × Time of Day)"}</div>
      <div style="display:grid;grid-template-columns:36px repeat(4,1fr);gap:4px;font-size:0.7rem;align-items:center">
        <div></div>
        ${slotHdrs.map((h) => `<div style="text-align:center;color:var(--text-muted);font-size:0.66rem">${h}</div>`).join("")}
        ${wdShort.map((dLbl, dIdx) => `
          <div style="font-weight:700;color:var(--text-muted)">${dLbl}</div>
          ${[0, 1, 2, 3].map((bIdx) => {
            const cnt = Number(hm[dIdx]?.[bIdx] || 0);
            const gCell = Number(hmG[dIdx]?.[bIdx] || 0);
            const alpha = cnt > 0 ? (0.18 + 0.72 * (cnt / mxCell)).toFixed(2) : "0.04";
            return `<div title="${dLbl} ${slotHdrs[bIdx]}: ${cnt}× (${Math.round(gCell)} g)" style="text-align:center;padding:5px 2px;border-radius:6px;background:rgba(0,174,66,${alpha});border:1px solid rgba(255,255,255,0.06);color:${cnt > 0 ? "#fff" : "var(--text-muted)"};font-weight:${cnt > 0 ? "700" : "400"}">${cnt > 0 ? `${cnt}×` : "·"}</div>`;
          }).join("")}
        `).join("")}
      </div>
    </div>`;
  }

  // Printing Rhythm, Streaks, Records & Inventory Health
  const rhythmEl = $("#analytics-rhythm-box");
  if (rhythmEl) {
    const wdArr = Array.isArray(an.by_weekday) ? an.by_weekday : [0, 0, 0, 0, 0, 0, 0];
    const wdLbls = pl ? ["Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd"] : ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
    const hrArr = Array.isArray(an.by_hour_blocks) ? an.by_hour_blocks : [0, 0, 0, 0];
    const hrLbls = ["0–6", "6–12", "12–18", "18–24"];
    const miniBars = (arr, lbls, color) => {
      const mx = Math.max(1, ...arr);
      return `<div style="display:flex;align-items:flex-end;gap:4px;height:62px;margin-top:6px">${arr.map((v, i) => `<div style="flex:1;display:flex;flex-direction:column;align-items:center;gap:2px"><span style="font-size:0.65rem;color:var(--text-muted)">${v || ""}</span><div style="width:100%;height:${Math.max(3, Math.round((v / mx) * 38))}px;background:${color};border-radius:3px;opacity:${v ? 1 : 0.2}"></div><span style="font-size:0.68rem;color:var(--text-muted)">${lbls[i]}</span></div>`).join("")}</div>`;
    };
    rhythmEl.innerHTML = `
      <div style="display:grid;grid-template-columns:1.4fr 1fr;gap:12px">
        <div><div class="muted-line" style="font-size:0.75rem">${pl ? "Dni tygodnia" : "Day of week"}</div>${miniBars(wdArr, wdLbls, "#38bdf8")}</div>
        <div><div class="muted-line" style="font-size:0.75rem">${pl ? "Pora dnia" : "Time of day"}</div>${miniBars(hrArr, hrLbls, "#f59e0b")}</div>
      </div>
      <div class="muted-line" style="margin-top:8px">🔥 ${pl ? "Aktualna seria" : "Current streak"}: <strong>${Number(st.current_days || 0)} ${pl ? "dni" : "d"}</strong> • ${pl ? "Rekord" : "Best"}: <strong>${Number(st.best_days || 0)} ${pl ? "dni" : "d"}</strong> • ${pl ? "Dni z drukiem" : "Active days"}: <strong>${Number(st.active_days || 0)}</strong></div>
    `;
  }

  const recEl = $("#analytics-records-box");
  if (recEl) {
    const rec = an.records || {};
    const rep = Array.isArray(rec.top_repeated) ? rec.top_repeated : [];
    const lines = [];
    if (rec.longest) lines.push(`⏱️ ${pl ? "Najdłuższy" : "Longest"}: <strong>${esc(rec.longest.title)}</strong> (${fmtDuration(rec.longest.duration_seconds)})`);
    if (rec.heaviest) lines.push(`⚖️ ${pl ? "Najcięższy" : "Heaviest"}: <strong>${esc(rec.heaviest.title)}</strong> (${Number(rec.heaviest.grams).toFixed(1)} g)`);
    if (rec.most_expensive) lines.push(`💰 ${pl ? "Najdroższy" : "Most expensive"}: <strong>${esc(rec.most_expensive.title)}</strong> (${fmtPln(rec.most_expensive.total_cost_pln)})`);
    if (rec.fastest_throughput) lines.push(`⚡ ${pl ? "Najszybszy przepływ" : "Fastest throughput"}: <strong>${esc(rec.fastest_throughput.title)}</strong> (${Number(rec.fastest_throughput.grams_per_hour).toFixed(1)} g/h)`);
    if (rec.most_economical) lines.push(`🪙 ${pl ? "Najbardziej ekonomiczny" : "Most economical"}: <strong>${esc(rec.most_economical.title)}</strong> (${Number(rec.most_economical.cost_per_gram_pln).toFixed(3)} ${curLbl}/g)`);
    if (rep.length) lines.push(`🔁 ${pl ? "Najczęściej drukowane" : "Most repeated"}: ${rep.slice(0, 3).map((r) => `<strong>${esc(r.title)}</strong> (${r.count}×)`).join(", ")}`);
    recEl.innerHTML = lines.length
      ? `<div style="padding:9px 11px;border-radius:10px;background:rgba(255,255,255,0.03);border:1px solid var(--border);font-size:0.8rem;display:grid;gap:4px"><strong>🏆 ${pl ? "Rekordy warsztatu" : "Workshop Records"}</strong>${lines.map((x) => `<div>${x}</div>`).join("")}</div>`
      : "";
  }

  const invEl = $("#analytics-inventory-health-box");
  if (invEl) {
    const ih = an.inventory_health || {};
    const cheapTxt = iv.cheapest_spool ? `<div>💚 ${pl ? "Najtańsza szpula" : "Cheapest spool"}: <strong>${esc(iv.cheapest_spool.label)}</strong> (${fmtPln(iv.cheapest_spool.cost_per_kg)}/kg)</div>` : "";
    const priceTxt = iv.priciest_spool ? `<div>💎 ${pl ? "Najdroższa szpula" : "Priciest spool"}: <strong>${esc(iv.priciest_spool.label)}</strong> (${fmtPln(iv.priciest_spool.cost_per_kg)}/kg)</div>` : "";
    invEl.innerHTML = `<div style="padding:10px 12px;border-radius:10px;background:rgba(0,174,66,0.08);border:1px solid rgba(74,222,128,0.3);font-size:0.8rem;display:grid;gap:4px">
      <div>
        <strong>🧵 ${pl ? "Wycena i kondycja magazynu" : "Inventory Valuation & Health"}:</strong>
        ${Number(ih.active_spools || 0)} ${pl ? "aktywnych" : "active"} (${Number(iv.archived_spools_count || 0)} ${pl ? "arch." : "arch."}) •
        <strong>${kgFmt(ih.total_stock_g || 0)}</strong> (~<strong>${fmtPln(ih.total_stock_value_pln || 0)}</strong>)
        ${ih.runway_weeks ? ` • ⏳ ${pl ? "zapas na" : "runway"} ~<strong>${ih.runway_weeks} ${pl ? "tyg." : "wks"}</strong>` : ""}
      </div>
      <div class="muted-line" style="font-size:0.75rem">
        💳 ${pl ? "Wartość zakupiona łącznie" : "Total purchased"}: <strong>${fmtPln(iv.total_purchased_value_pln || 0)}</strong> •
        🔥 ${pl ? "Przedrukowano" : "Consumed"}: <strong>${fmtPln(iv.consumed_value_pln || 0)}</strong> •
        🏷️ ${pl ? "Śr. cena" : "Avg"}: <strong>${fmtPln(iv.avg_price_per_kg || 0)}/kg</strong> •
        ♻️ ${pl ? "Wolne puste szpule" : "Reusable empty spools"}: <strong>${Number(iv.reusable_empty_spools || 0)}</strong>
      </div>
      ${cheapTxt}${priceTxt}
    </div>`;
  }
}

function trMaintItemNamePl(raw) {
  const s = String(raw || "").trim();
  const low = s.toLowerCase();
  if (low.includes("wash pei") || (low.includes("pei") && low.includes("plate"))) return "Mycie płyty stołu PEI ciepłą wodą z płynem";
  if (low.includes("lubricate") && low.includes("y")) return "Smarowanie prowadnic osi Y";
  if (low.includes("lubricate") && low.includes("x")) return "Smarowanie prowadnicy / prętów osi X";
  if (low.includes("lead") || (low.includes("lubricate") && low.includes("z"))) return "Czyszczenie i smarowanie śrub trapezowych Z";
  if (low.includes("nozzle") || low.includes("hotend") || low.includes("silicone sock")) return "Przegląd dyszy, skarpety silikonowej i nożyka";
  if (low.includes("extruder") || low.includes("belt")) return "Kontrola naciągu pasków i kół ekstrudera";
  if (low.includes("carbon rod")) return "Czyszczenie prętów węglowych (IPA)";
  if (low.includes("ptfe")) return "Kontrola rurek PTFE i rozdzielacza AMS";
  if (low.includes("cutter") || low.includes("wiper")) return "Czyszczenie nożyka filamentu i wycieraczki";
  return s;
}

function trMaintItemDescPl(raw) {
  const s = String(raw || "").trim();
  const low = s.toLowerCase();
  if (low.includes("dish soap") || low.includes("warm water")) return "Umyj ciepłą wodą z płynem do naczyń dla pewnej adhezji pierwszej warstwy.";
  if (low.includes("lubricant oil") || low.includes("wipe dust")) return "Przetrzyj kurz i nanieś cienką warstwę oleju smarującego.";
  if (low.includes("grease")) return "Usuń stary smar ze śrub Z i nałóż świeży smar PTFE / litowy.";
  if (low.includes("silicone sock") || low.includes("nozzle tip")) return "Sprawdź zużycie końcówki dyszy, skarpetę silikonową i ostrze obcinaka.";
  if (low.includes("extruder gear") || low.includes("filament dust")) return "Przedmuchaj i oczyść radełka ekstrudera z pyłu filamentu.";
  if (low.includes("ptfe tube")) return "Sprawdź zagięcia rurek PTFE i opory przesuwu filamentu.";
  return s;
}

window.editMaintIntervalPc = async (itemId, curHours) => {
  const pl = isPlLang();
  const raw = prompt(pl ? "Nowy interwał serwisowy (w godzinach druku):" : "New maintenance interval (print hours):", String(curHours || 50));
  if (raw === null) return;
  const hrs = Math.max(1, parseFloat(raw) || Number(curHours || 50));
  try {
    await api(`/api/maintenance/${Number(itemId)}`, { method: "PATCH", body: JSON.stringify({ interval_hours: hrs }) });
    toast(pl ? "✏️ Zaktualizowano interwał serwisowy." : "✏️ Maintenance interval updated.");
    loadMaintenanceAndAnalytics();
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.deleteMaintItemPc = async (itemId) => {
  const pl = isPlLang();
  if (!confirm(pl ? "Usunąć to zadanie z harmonogramu serwisowego?" : "Delete this maintenance task?")) return;
  try {
    await api(`/api/maintenance/${Number(itemId)}`, { method: "DELETE" });
    toast(pl ? "🗑️ Usunięto zadanie serwisowe." : "🗑️ Maintenance task deleted.");
    loadMaintenanceAndAnalytics();
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
};

function trMaintItemName(raw) {
  const s = String(raw || "");
  if (s.includes("Smarowanie") && s.includes("Y")) return "Lubricate Y-axis guide rails";
  if (s.includes("Smarowanie") && s.includes("X")) return "Lubricate X-axis rail / rods";
  if (s.includes("śruby") || (s.includes("osi Z") && /smar|czyszcz/i.test(s))) return "Clean & grease Z-axis leadscrews";
  if (s.includes("PEI") || s.includes("płyty")) return "Wash PEI build plate with dish soap";
  if (s.includes("dyszy") || s.includes("Hotend") || s.includes("głowicy")) return "Inspect hotend, silicone sock & cutter";
  if (s.includes("ekstrudera")) return "Clean extruder gears & filament sensor";
  if (s.includes("PTFE") || s.includes("AMS")) return "Check PTFE tubes & AMS hub";
  return s;
}

function trMaintItemDesc(raw) {
  const s = String(raw || "");
  if (s.includes("oleju") || s.includes("prowadnic")) return "Wipe dust and apply thin Bambu lubricant oil.";
  if (s.includes("smaru") || s.includes("trapez")) return "Clean old grease and apply fresh lithium/PTFE grease.";
  if (s.includes("płynem") || s.includes("tłuszcz")) return "Wash with warm water and dish soap for strong adhesion.";
  if (s.includes("silikon") || s.includes("nożyka")) return "Check nozzle tip wear, silicone sock, and filament cutter.";
  if (s.includes("radełek")) return "Brush filament dust from extruder gears.";
  if (s.includes("rurek")) return "Inspect PTFE tube bends and connector resistance.";
  return s;
}

window.performMaint = async (itemId) => {
  const pl = isPlLang();
  const notes = prompt(pl ? "Notatka do przeglądu (opcjonalnie):" : "Maintenance notes (optional):", "") ?? null;
  if (notes === null) return;
  await api(`/api/maintenance/${itemId}/perform`, { method: "POST", body: JSON.stringify({ notes }) });
  toast(pl ? "Zapisano wykonanie konserwacji." : "Maintenance logged.");
  loadMaintenanceAndAnalytics();
  loadDashboard();
};

const PC_QUICK_SWATCHES = [
  { hex: "#000000", name: "Black" },
  { hex: "#FFFFFF", name: "Ivory White" },
  { hex: "#00AE42", name: "Bambu Green" },
  { hex: "#DE4343", name: "Scarlet Red" },
  { hex: "#0056B8", name: "Cobalt Blue" },
  { hex: "#FF6A13", name: "Orange" },
  { hex: "#F7D959", name: "Lemon Yellow" },
  { hex: "#9B9EA0", name: "Ash Gray" },
  { hex: "#475569", name: "Charcoal" },
  { hex: "#A3D8E1", name: "Ice Blue" },
  { hex: "#38BDF8", name: "Cyan Sky" },
  { hex: "#8B5CF6", name: "Royal Purple" },
  { hex: "#EC4899", name: "Magenta" },
  { hex: "#E8AFCF", name: "Sakura Pink" },
  { hex: "#AE835B", name: "Latte Brown" },
  { hex: "#D97706", name: "Gold Silk" },
  { hex: "#84CC16", name: "Neon Lime" },
  { hex: "#14B8A6", name: "Teal" },
];

function normalizePcHex6(rawVal) {
  let s = String(rawVal || "").trim().replace(/^#/, "");
  if (/^[0-9a-fA-F]{3}$/.test(s)) {
    s = s[0] + s[0] + s[1] + s[1] + s[2] + s[2];
  } else if (/^[0-9a-fA-F]{8}$/.test(s)) {
    s = s.slice(0, 6);
  }
  return /^[0-9a-fA-F]{6}$/.test(s) ? `#${s.toUpperCase()}` : null;
}

function syncPcSpoolHexInputs(hexVal) {
  const clean = normalizePcHex6(hexVal) || "#00AE42";
  if ($("#spool-color-hex")) $("#spool-color-hex").value = clean.toLowerCase();
  if ($("#spool-color-hex-text")) $("#spool-color-hex-text").value = clean.toUpperCase();
  renderPcSpoolQuickSwatches(clean);
}

function renderPcSpoolQuickSwatches(selectedHex) {
  const box = $("#spool-quick-swatches");
  if (!box) return;
  const norm = String(selectedHex || "").toUpperCase();
  box.innerHTML = PC_QUICK_SWATCHES.map((sw, idx) => {
    const isSel = sw.hex.toUpperCase() === norm;
    return `<button type="button" class="spool-quick-swatch-btn${isSel ? " selected" : ""}" onclick="pickPcSpoolQuickSwatch(${idx})" title="${esc(sw.name)} (${esc(sw.hex)})">
      <span class="color-swatch-dot${colorDotRingClass(sw.hex)}" style="width:13px;height:13px;background:${esc(sw.hex)}"></span>
      <span>${esc(sw.name)}</span>
    </button>`;
  }).join("");
}

window.pickPcSpoolQuickSwatch = (idx) => {
  const sw = PC_QUICK_SWATCHES[idx];
  if (!sw) return;
  if ($("#spool-color-name")) $("#spool-color-name").value = sw.name;
  syncPcSpoolHexInputs(sw.hex);
};

window.setPcSpoolCatFilter = (kind, val) => {
  if (!state._pcSpoolCatFilter) state._pcSpoolCatFilter = { cat: "all", brand: "Bambu Lab" };
  state._pcSpoolCatFilter[kind] = val;
  renderSpoolCatalogVisualPicker($("#spool-catalog-color-search")?.value || "");
};

window.renderSpoolCatalogVisualPicker = (query = "") => {
  const box = $("#spool-catalog-visual-picker");
  if (!box) return;
  const pl = isPlLang();
  const all = state.catalogs?.colors || [];
  if (!state._pcSpoolCatFilter) state._pcSpoolCatFilter = { cat: "all", brand: "Bambu Lab" };
  const flt = state._pcSpoolCatFilter;
  const tokens = String(query || "").trim().toLowerCase().split(/[\s|()]+/).filter(Boolean);

  const inCat = flt.cat === "all" ? all : all.filter((c) => classifyCatalogMaterial(c.material) === flt.cat);
  const brandSet = [...new Set(inCat.map((c) => c.manufacturer))].sort((a, b) => (a === "Bambu Lab" ? -1 : b === "Bambu Lab" ? 1 : a.localeCompare(b)));
  if (flt.brand !== "__ALL__" && !brandSet.includes(flt.brand)) flt.brand = brandSet[0] || "__ALL__";

  let matches;
  if (tokens.length) {
    matches = all
      .filter((c) => {
        const hay = `${c.manufacturer} ${c.material} ${c.color_name} ${c.hex_color}`.toLowerCase();
        return tokens.every((tok) => hay.includes(tok));
      })
      .slice(0, 80);
  } else {
    const base = flt.brand === "__ALL__" ? inCat : inCat.filter((c) => c.manufacturer === flt.brand);
    matches = base.slice(0, 80);
  }
  state._pcCatalogVisualMatches = matches;

  const catPills = PC_CATALOG_CATEGORIES.map(
    (cat) => `<button type="button" class="cat-pill${flt.cat === cat.id ? " active" : ""}" style="padding:2px 7px;font-size:0.69rem" onclick="setPcSpoolCatFilter('cat','${cat.id}')">${cat.icon} ${esc(pl ? cat.pl : cat.en)}</button>`,
  ).join("");
  const brandOpts =
    `<option value="__ALL__"${flt.brand === "__ALL__" ? " selected" : ""}>🌐 ${pl ? "Wszyscy" : "All brands"}</option>` +
    brandSet.map((b) => `<option value="${esc(b)}"${b === flt.brand ? " selected" : ""}>${esc(b)}</option>`).join("");
  const headerBar = `<div style="grid-column:1/-1;display:flex;flex-direction:column;gap:5px;padding-bottom:5px;border-bottom:1px solid var(--border);margin-bottom:2px">
    <div class="cat-pill-bar">${catPills}</div>
    <div style="display:flex;gap:6px;align-items:center">
      <select class="input" style="width:auto;padding:3px 7px;font-size:0.74rem" onchange="setPcSpoolCatFilter('brand',this.value)">${brandOpts}</select>
      <span class="muted-line" style="font-size:0.7rem">${matches.length} ${pl ? "kolorów" : "colors"}</span>
    </div>
  </div>`;

  if (!matches.length) {
    box.innerHTML = `${headerBar}<div class="muted-line" style="grid-column:1/-1;padding:6px">${pl ? "Brak pasujących kolorów w katalogu" : "No matching catalog colors"}</div>`;
    return;
  }
  box.innerHTML =
    headerBar +
    matches
      .map((c, idx) => {
        const hex = c.hex_color || "#888888";
        return `<button type="button" class="catalog-visual-item" onclick="pickSpoolCatalogVisualColor(${idx})" title="${esc(c.manufacturer)} ${esc(c.material)} — ${esc(c.color_name)} (${esc(hex)})">
        <span class="color-swatch-dot${colorDotRingClass(hex)}" style="background:${esc(hex)}"></span>
        <div style="min-width:0;flex:1">
          <div style="font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.color_name)}</div>
          <div class="catalog-visual-meta">${esc(c.manufacturer)} · ${esc(c.material)} · ${esc(hex.toUpperCase())}</div>
        </div>
      </button>`;
      })
      .join("");
};

window.toggleSpoolCatalogVisualPicker = (forceOpen) => {
  const box = $("#spool-catalog-visual-picker");
  if (!box) return;
  const open = typeof forceOpen === "boolean" ? forceOpen : box.classList.contains("hidden");
  box.classList.toggle("hidden", !open);
  if (open) renderSpoolCatalogVisualPicker($("#spool-catalog-color-search")?.value || "");
};

window.pickSpoolCatalogVisualColor = (idx) => {
  const c = (state._pcCatalogVisualMatches || [])[idx];
  if (!c) return;
  if ($("#spool-brand")) $("#spool-brand").value = c.manufacturer || "Bambu Lab";
  const parsed = parseCatalogMaterialLine(c.material || "PLA");
  setSpoolMaterialSafe(parsed.material, parsed.subtype);
  if ($("#spool-color-name")) $("#spool-color-name").value = c.color_name || "";
  syncPcSpoolHexInputs(c.hex_color || "#00ae42");
  if ($("#spool-catalog-color-search")) $("#spool-catalog-color-search").value = `${c.manufacturer} | ${c.material} | ${c.color_name} (${c.hex_color})`;
  toggleSpoolCatalogVisualPicker(false);
};

async function ensureCatalogsLoaded() {
  const curLang = isPlLang() ? "pl" : "en";
  if (state.catalogs && state._catalogsLang === curLang) return;
  try {
    if (!state.catalogs) {
      state.catalogs = await api("/api/catalogs");
      $("#datalist-colors").innerHTML = state.catalogs.colors
        .map((c) => `<option value="${esc(c.manufacturer)} | ${esc(c.material)} | ${esc(c.color_name)} (${esc(c.hex_color)})"></option>`)
        .join("");
    }
    const pl = curLang === "pl";
    const topPresets = [
      { name: pl ? "Bambu Lab — Wielorazowa / Karton" : "Bambu Lab — Reusable / Cardboard", core_weight: 250 },
      { name: pl ? "Devil Design — Plastik" : "Devil Design — Plastic", core_weight: 245 },
      { name: pl ? "Fiberlogy — Plastik" : "Fiberlogy — Plastic", core_weight: 235 },
      { name: pl ? "Spectrum Filaments — Plastik" : "Spectrum Filaments — Plastic", core_weight: 240 },
      { name: pl ? "Sunlu / Jayo — Plastik" : "Sunlu / Jayo — Plastic", core_weight: 195 },
      ...(state.catalogs.spool_tares || []),
    ];
    $("#spool-brand-preset").innerHTML = topPresets.map((t) => `<option value="${esc(t.name)}|${t.core_weight}">${esc(t.name)} (${t.core_weight} g)</option>`).join("");
    state._catalogsLang = curLang;
  } catch (err) {
    console.warn("Failed to populate spool brand presets:", err);
  }
}

window.openDryModal = async (spoolId) => {
  const sp = (state.dashboard?.spools || []).find((s) => s.id === spoolId);
  if (!sp) return;
  const dr = sp.drying || {};
  $("#dry-spool-id").value = sp.id;
  $("#dry-modal-title").textContent = `${isPlLang() ? "Suszenie" : "Drying"}: ${sp.brand} ${sp.material} ${sp.subtype} (${sp.color_name})`;
  $("#dry-recommendation-hint").innerHTML = isPlLang()
    ? `Rekomendacja dla <strong>${esc(sp.material)}</strong>: <strong>${window.fmtTemp(dr.recommended_temp_c ?? 55, 0)}</strong> przez <strong>${dr.recommended_hours ?? 6} godz.</strong>`
    : `Recommended for <strong>${esc(sp.material)}</strong>: <strong>${window.fmtTemp(dr.recommended_temp_c ?? 55, 0)}</strong> for <strong>${dr.recommended_hours ?? 6} hrs</strong>`;
  $("#dry-when").value = nowLocalDatetimeInput();
  $("#dry-hours").value = dr.last_dried_hours || dr.recommended_hours || 6;
  $("#dry-temp").value = dr.drying_target_temp || dr.last_dried_temp || dr.recommended_temp_c || 55;
  $("#dry-interval-days").value = dr.custom_interval_days ?? "";
  $("#dry-notes").value = "";
  const activeBanner = $("#dry-active-banner");
  const activeCnt = $("#dry-active-countdown");
  if (activeBanner) {
    const isDrying = getMoistureState(dr) === "drying";
    activeBanner.classList.toggle("hidden", !isDrying);
    if (activeCnt) {
      if (isDrying) {
        const rem = computeRemainingDrySec(dr);
        activeCnt.textContent = `${formatDryerCountdown(rem)} • ${window.fmtTemp(dr.drying_target_temp || dr.recommended_temp_c || 55, 0)}`;
        activeCnt.dataset.dryerUntil = dr.drying_until || "";
      } else {
        activeCnt.textContent = "";
        delete activeCnt.dataset.dryerUntil;
        activeCnt.removeAttribute("data-dryer-until");
      }
    }
  }
  openModal("modal-dry");
  await refreshDryingLogsList(sp.id);
};

window.startSpoolDryer = async (spoolId, durationHours, tempC, notes = "") => {
  if (state._dryerBusy) return;
  state._dryerBusy = true;
  const btns = [$("#btn-start-dryer-timer"), $("#btn-stop-dryer-complete"), $("#btn-stop-dryer-cancel")].filter(Boolean);
  btns.forEach((b) => { b.disabled = true; });
  try {
    await api(`/api/spools/${spoolId}/dryer/start`, {
      method: "POST",
      body: JSON.stringify({
        duration_hours: Number(durationHours),
        temp_c: Math.round(Number(tempC)),
        notes: notes || null,
      }),
    });
    closeModal("modal-dry");
    toast(_t("dry.started_toast", "Dryer timer started"));
    loadDashboard();
  } catch (err) {
    toast("⚠️ " + err.message, "error");
  } finally {
    state._dryerBusy = false;
    btns.forEach((b) => { b.disabled = false; });
  }
};

window.stopSpoolDryer = async (spoolId, complete = true) => {
  if (state._dryerBusy) return;
  state._dryerBusy = true;
  const btns = [$("#btn-start-dryer-timer"), $("#btn-stop-dryer-complete"), $("#btn-stop-dryer-cancel")].filter(Boolean);
  btns.forEach((b) => { b.disabled = true; });
  try {
    await api(`/api/spools/${spoolId}/dryer/stop`, {
      method: "POST",
      body: JSON.stringify({ complete: Boolean(complete) }),
    });
    closeModal("modal-dry");
    toast(complete ? _t("dry.stopped_toast", "Drying session completed") : _t("dry.cancelled_toast", "Dryer timer cancelled"));
    loadDashboard();
    if (typeof loadPcGlobalDryingHistory === "function") loadPcGlobalDryingHistory();
  } catch (err) {
    toast("⚠️ " + err.message, "error");
  } finally {
    state._dryerBusy = false;
    btns.forEach((b) => { b.disabled = false; });
  }
};

async function refreshDryingLogsList(spoolId) {
  const box = $("#dry-logs-list");
  if (!box) return;
  try {
    const logs = await api(`/api/spools/${spoolId}/drying-logs`);
    box.innerHTML = logs.length
      ? logs.map((l) => `<div class="log-item"><div><strong>${Number(l.duration_hours).toFixed(1)}h ${l.temp_c ? `@ ${window.fmtTemp(l.temp_c, 0)}` : ""}</strong><div class="muted-line">${fmtDate(l.dried_at)}${l.notes ? ` • ${esc(l.notes)}` : ""}</div></div><button class="btn btn-ghost btn-sm" onclick="removeDryingLog(${l.id}, ${spoolId})">🗑️</button></div>`).join("")
      : `<p class="muted-line">${isPlLang() ? "Brak zapisanych sesji suszenia." : "No drying sessions recorded yet."}</p>`;
  } catch (err) {
    console.warn("Failed to load drying logs:", err);
  }
}

window.removeDryingLog = async (logId, spoolId) => {
  try {
    await api(`/api/drying-logs/${logId}`, { method: "DELETE" });
    await refreshDryingLogsList(spoolId);
    if (typeof loadPcGlobalDryingHistory === "function") loadPcGlobalDryingHistory();
    loadDashboard();
  } catch (err) {
    toast("⚠️ " + (err?.message || err), "error");
  }
};

window.snoozeDrying = async (spoolId) => {
  try {
    await api(`/api/spools/${spoolId}/snooze-drying`, { method: "POST", body: JSON.stringify({ days: 3 }) });
    loadDashboard();
  } catch (err) {
    toast("⚠️ " + (err?.message || err), "error");
  }
};

async function openNotificationsModal() {
  const body = $("#notifs-list-body");
  if (body) body.innerHTML = `<p class="muted-line">${isPlLang() ? "Ładowanie…" : "Loading…"}</p>`;
  openModal("modal-notifs");
  try {
    const res = await api("/api/notifications");
    await api("/api/notifications/read-all", { method: "POST" }).catch(() => {});
    $("#notif-unread-badge")?.classList.add("hidden");
    const items = Array.isArray(res?.items) ? res.items : [];
    if (body) {
      body.innerHTML = items.length
        ? items.map((n) => `<div class="log-item"><div><strong>${esc(n.title)}</strong><div style="font-size:0.81rem">${esc(n.body)}</div><div class="muted-line">${fmtDate(n.created_at)}</div></div></div>`).join("")
        : `<p class="muted-line">${isPlLang() ? "Brak powiadomień." : "No notifications yet."}</p>`;
    }
  } catch (err) {
    if (body) body.innerHTML = `<p class="muted-line">⚠️ ${esc(err?.message || "Failed to load notifications")}</p>`;
    toast(`⚠️ ${err?.message || "Failed to load notifications"}`, "error");
  }
}

window.openAssignModal = (amsId, slotId, slotTitle, currentSpoolId) => {
  $("#assign-modal-title").textContent = `${isPlLang() ? "Przypisz szpulę" : "Assign Spool"} — ${slotTitle}`;
  $("#assign-ams-id").value = amsId;
  $("#assign-slot-id").value = slotId;
  const spools = state.dashboard?.spools || [];
  $("#assign-spool-select").innerHTML = spools.map((s) => `<option value="${s.id}" ${s.id === currentSpoolId ? "selected" : ""}>${esc(s.brand)} ${esc(s.material)} ${esc(s.subtype)} — ${esc(s.color_name)} (${s.remaining_g.toFixed(0)} g)</option>`).join("");
  const chosen = spools.find((s) => s.id === (currentSpoolId || spools[0]?.id));
  $("#assign-manual-lock").checked = chosen ? !chosen.is_rfid : true;
  openModal("modal-assign");
};

window.openWeighModal = (spoolId, focusNet = false) => {
  const sp = (state.dashboard?.spools || []).find((s) => s.id === spoolId);
  if (!sp) return;
  $("#weigh-spool-id").value = sp.id;
  $("#weigh-spool-title").textContent = `${sp.brand} ${sp.material} ${sp.subtype} — ${sp.color_name}`;
  $("#weigh-core").value = sp.core_weight;
  $("#weigh-gross").value = Math.round(sp.gross_estimate_g);
  $("#weigh-net-preview").textContent = `${Math.max(0, Math.round(sp.gross_estimate_g) - sp.core_weight).toFixed(1)} g`;
  if ($("#weigh-net-direct")) $("#weigh-net-direct").value = Math.round(sp.remaining_g);
  if ($("#weigh-new-full-gross")) $("#weigh-new-full-gross").value = "";
  if ($("#weigh-new-full-preview")) {
    const lblW = Number(sp.label_weight || 1000);
    $("#weigh-new-full-preview").textContent = isPlLang()
      ? `Połóż NOWĄ pełną szpulę (${lblW} g netto) na wadze i wpisz odczyt (np. ${Math.round(lblW + Number(sp.core_weight || 250))} g).`
      : `Place a NEW full spool (${lblW} g net) on your scale and enter the reading (e.g. ${Math.round(lblW + Number(sp.core_weight || 250))} g).`;
  }
  if ($("#weigh-new-full-details")) $("#weigh-new-full-details").open = false;
  openModal("modal-weigh");
  if (focusNet) setTimeout(() => $("#weigh-net-direct")?.select(), 50);
};

window.updatePcNewFullTarePreview = () => {
  const spId = Number($("#weigh-spool-id")?.value || 0);
  const sp = (state.dashboard?.spools || []).find((s) => Number(s.id) === spId);
  const lblW = Number(sp?.label_weight || 1000);
  const gross = Number($("#weigh-new-full-gross")?.value || 0);
  const prevEl = $("#weigh-new-full-preview");
  if (!prevEl) return;
  if (!Number.isFinite(gross) || gross <= lblW) {
    prevEl.textContent = isPlLang()
      ? `Wpisz wagę brutto > ${lblW} g (np. ${lblW + 258} g).`
      : `Enter gross weight > ${lblW} g (e.g. ${lblW + 258} g).`;
    return;
  }
  const tare = Number((gross - lblW).toFixed(1));
  prevEl.innerHTML = isPlLang()
    ? `✅ Wyliczona dokładna tara tej szpuli: <strong>${tare} g</strong> (${gross} g − ${lblW} g netto)`
    : `✅ Exact individual spool tare: <strong>${tare} g</strong> (${gross} g − ${lblW} g net)`;
};

window.calibratePcSpoolTareFromNewFull = async () => {
  const pl = isPlLang();
  const spId = Number($("#weigh-spool-id")?.value || 0);
  const gross = Number($("#weigh-new-full-gross")?.value || 0);
  if (!spId || !Number.isFinite(gross) || gross <= 50) {
    toast(pl ? "⚠️ Wpisz odczyt wagi nowej pełnej szpuli (g)." : "⚠️ Enter the scale reading of the new full spool (g).", "error");
    return;
  }
  try {
    const res = await api(`/api/spools/${spId}/calibrate-tare`, {
      method: "POST",
      body: JSON.stringify({ new_full_gross_g: gross, reset_used_to_zero: true }),
    });
    if ($("#weigh-core")) $("#weigh-core").value = res.calibrated_tare_g;
    if ($("#weigh-gross")) $("#weigh-gross").value = gross;
    if ($("#weigh-net-direct")) $("#weigh-net-direct").value = Math.round(res.label_weight || 1000);
    if ($("#weigh-net-preview")) $("#weigh-net-preview").textContent = `${Number(res.label_weight || 1000).toFixed(1)} g`;
    toast(pl ? `⚖️ Zapisano dokładną tarę szpuli: ${res.calibrated_tare_g} g (±1 g precyzji)!` : `⚖️ Saved exact individual tare: ${res.calibrated_tare_g} g (±1 g precision)!`);
    await loadDashboard();
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.previewArchivedSpoolsCalibration = async () => {
  const pl = isPlLang();
  const box = $("#archived-cal-preview-box");
  if (!box) return;
  try {
    const res = await api("/api/spools/calibration-preview");
    box.classList.remove("hidden");
    if (!res.qualified_count) {
      box.innerHTML = pl
        ? `ℹ️ <strong>Brak bezpiecznych szpul archiwalnych do kalibracji</strong> (wymagane ≥ 500 g zużycia i realistyczna resztka 1–80 g; pominięto ${res.skipped_count} anomalii/niepełnych).`
        : `ℹ️ <strong>No eligible archived spools found</strong> (requires ≥ 500 g tracked usage & realistic 1–80 g residual; skipped ${res.skipped_count} incomplete/outlier spools).`;
      return;
    }
    const matLines = Object.entries(res.proposed_material_waste_factors || {})
      .map(([k, v]) => `<span class="badge">${esc(k)}: ${Number(v.waste_pct).toFixed(2)}%</span>`)
      .join(" ");
    const spList = (res.qualified_spools || []).slice(0, 8).map((sp) => {
      const srcTxt = sp.residual_source === "empty_spool"
        ? (pl ? "zakończona 0 g (empty_spool)" : "finished 0 g (empty_spool)")
        : (pl ? "archiwalna resztka" : "archived residual");
      const densTag = sp.density_adjusted
        ? (pl ? ` • skoryg. o gęstość ${sp.density_g_cm3} g/cm³` : ` • density-adjusted ${sp.density_g_cm3} g/cm³`)
        : "";
      const sign = Number(sp.observed_extra_pct) >= 0 ? "+" : "";
      return `• #${sp.id} ${esc(sp.brand)} ${esc(sp.material)} ${esc(sp.color_name)} (${sp.weight_used} g, ${pl ? "resztka" : "left"} ${sp.raw_residual_g ?? sp.residual_g} g → ${sign}${sp.observed_extra_pct}% • ${esc(srcTxt)}${esc(densTag)})`;
    }).join("<br>");
    box.innerHTML = (pl
      ? `<div><strong>🔬 Bezpieczny podgląd kalibracji (${res.qualified_count} szpul ≥500 g; pominięto ${res.skipped_count} anomalii):</strong></div>
         <div class="muted-line" style="margin:4px 0">${spList}</div>
         <div style="margin:6px 0">Globalnie: <strong>${res.current_global_waste_pct}% → ${res.proposed_global_waste_pct}%</strong> &nbsp; ${matLines}</div>
         <div class="muted-line" style="font-size:0.75rem;margin-bottom:6px">🛡️ Zero zmian wstecz — korekta zadziała wyłącznie na przyszłe wydruki (EMA α=0.28, limit 0–6%).</div>
         <button type="button" class="btn btn-primary btn-sm" onclick="applyArchivedSpoolsCalibration()">✅ Zastosuj kalibrację na przyszłe wydruki</button>`
      : `<div><strong>🔬 Safe Calibration Preview (${res.qualified_count} spools ≥500 g; skipped ${res.skipped_count} outliers):</strong></div>
         <div class="muted-line" style="margin:4px 0">${spList}</div>
         <div style="margin:6px 0">Global: <strong>${res.current_global_waste_pct}% → ${res.proposed_global_waste_pct}%</strong> &nbsp; ${matLines}</div>
         <div class="muted-line" style="font-size:0.75rem;margin-bottom:6px">🛡️ Zero retroactive edits — applies strictly to FUTURE prints (EMA α=0.28, 0–6% clamp).</div>
         <button type="button" class="btn btn-primary btn-sm" onclick="applyArchivedSpoolsCalibration()">✅ Apply Calibration to Future Prints</button>`);
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

window.applyArchivedSpoolsCalibration = async () => {
  const pl = isPlLang();
  try {
    const res = await api("/api/spools/calibration-apply", { method: "POST", body: "{}" });
    if (res.applied) {
      toast(pl
        ? `✅ Zastosowano kalibrację (${res.current_global_waste_pct}% → ${res.proposed_global_waste_pct}%, tylko przyszłe wydruki)!`
        : `✅ Applied calibration (${res.current_global_waste_pct}% → ${res.proposed_global_waste_pct}%, future prints only)!`);
      $("#archived-cal-preview-box")?.classList.add("hidden");
      await loadDashboard();
    } else {
      toast(pl ? "ℹ️ Brak szpul spełniających bezpieczne kryteria." : "ℹ️ No spools met safe criteria.");
    }
  } catch (err) {
    toast("⚠️ " + (err.message || err), "error");
  }
};

// Keep "gross on the scale" and "filament left" in step, whichever one the user types
document.addEventListener("input", (e) => {
  const id = e.target?.id;
  if (id !== "weigh-net-direct" && id !== "weigh-gross" && id !== "weigh-core") return;
  const core = Number($("#weigh-core").value || 0);
  if (id === "weigh-net-direct") {
    const net = Math.max(0, Number($("#weigh-net-direct").value || 0));
    $("#weigh-gross").value = Number((net + core).toFixed(1));
    $("#weigh-net-preview").textContent = `${net.toFixed(1)} g`;
  } else {
    const net = Math.max(0, Number($("#weigh-gross").value || 0) - core);
    $("#weigh-net-preview").textContent = `${net.toFixed(1)} g`;
    if ($("#weigh-net-direct")) $("#weigh-net-direct").value = Number(net.toFixed(1));
  }
});

/* BACKUP CENTER (SQLite + Google Drive / OneDrive / Dropbox / MEGA / WebDAV + Polish Excel CSV) */
function normalizePathsFromApiResponse(res) {
  if (!res) return [];
  const rawList = [];
  const pushItem = (v) => {
    if (!v) return;
    if (typeof v === "string") rawList.push(v);
    else if (typeof v === "object" && (v.path || v.file_path)) rawList.push(v.path || v.file_path);
  };
  (res.saved_paths || res.paths || res.files || res.csv_files || []).forEach(pushItem);
  pushItem(res.primary_path);
  pushItem(res.zip_path);
  pushItem(res.path);
  pushItem(res.file_path);
  pushItem(res.prints_csv);
  pushItem(res.spools_csv);
  pushItem(res.orders_csv);
  return Array.from(new Set(rawList.filter(Boolean)));
}

function sanitizeBackupCustomDir(raw) {
  const s = String(raw ?? "").trim();
  if (["true", "false", "1", "0", "null", "none", "undefined"].includes(s.toLowerCase())) {
    return "";
  }
  return s;
}

function collectBackupSyncFlagsFromDom() {
  const flags = {};
  const allTargetChks = $$(".chk-backup-target");
  allTargetChks.forEach((chk) => {
    const tidLow = String(chk.dataset.targetId || "").toLowerCase();
    const sKey = chk.dataset.settingKey || "";
    const isChecked = Boolean(chk.checked);
    if (sKey && sKey !== "backup_local_dir") {
      flags[sKey] = isChecked;
    }
    if (tidLow === "local_documents" || tidLow.includes("document")) {
      flags.backup_sync_documents_local = isChecked;
    }
    if (tidLow.includes("gdrive") || tidLow.includes("google")) {
      flags.backup_sync_gdrive_local = isChecked;
    }
    if (tidLow.includes("onedrive")) {
      flags.backup_sync_onedrive_local = isChecked;
    }
    if (tidLow.includes("dropbox")) {
      flags.backup_sync_dropbox_local = isChecked;
    }
    if (tidLow.includes("mega")) {
      flags.backup_sync_mega_local = isChecked;
    }
  });
  return { flags, allTargetChks };
}

function renderBackupsOverviewData(ov) {
  if (!ov) return;
  const pl = isPlLang();
  state.backupsOverview = ov;
  const dbPath = ov.db_path || ov.database_path || ov.DB_PATH || "";
  const dbSize = ov.db_size_mb ?? ov.size_mb ?? (ov.db_size_bytes ? (Number(ov.db_size_bytes) / (1024 * 1024)).toFixed(2) : "—");
  const cfg = ov.config || ov.settings || state.dashboard?.settings || {};
  const lastRun = ov.last_backup_at || cfg.last_backup_at || "";

  if ($("#backup-db-path")) $("#backup-db-path").textContent = dbPath || "data/bambuspool.db";
  if ($("#backup-db-size")) $("#backup-db-size").textContent = `${dbSize} MB`;
  if ($("#backup-last-run")) $("#backup-last-run").textContent = lastRun ? fmtDate(lastRun) : pl ? "Brak jeszcze automatycznej kopii" : "No automatic backup yet";
  if ($("#btn-reveal-db-path")) $("#btn-reveal-db-path").dataset.dbPath = dbPath;

  // Render detected Cloud & Local folders with checkboxes (strictly honoring t.enabled === false!)
  const targets = ov.targets || ov.cloud_targets || ov.detected_folders || ov.destinations || [];
  const targetsGrid = $("#backup-cloud-targets-grid");
  if (targetsGrid) {
    if (!targets.length) {
      targetsGrid.innerHTML = `<div class="muted-line">${pl ? "Domyślny katalog kopii lokalnych (Dokumenty / data/backups)." : "Default local backup folder (Documents / data/backups)."}</div>`;
    } else {
      targetsGrid.innerHTML = targets
        .map((t) => {
          const tid = t.id || t.key || t.setting_key || t.provider || t.name || "local";
          const sKey = t.setting_key || "";
          const tPath = t.path || t.backup_dir || t.folder || "";
          const avail = Boolean(t.available ?? t.detected ?? t.exists ?? Boolean(tPath));
          const checked = t.enabled !== undefined ? Boolean(t.enabled) : Boolean(t.selected ?? avail);
          const icon = avail ? "🟢" : "⚪";
          const label = trBackupTargetLabel(t.label || t.name || tid);
          return `
            <label class="checkbox-row box-check" style="${avail ? "border-color:rgba(0,174,66,0.4)" : "opacity:0.55"}">
              <input type="checkbox" class="chk-backup-target" data-target-id="${esc(tid)}" data-setting-key="${esc(sKey)}" data-target-path="${esc(tPath)}" ${checked && avail ? "checked" : ""} ${avail ? "" : "disabled"} />
              <div style="min-width:0;flex:1">
                <div><strong>${icon} ${esc(label)}</strong></div>
                <div class="muted-line" style="font-size:0.72rem;word-break:break-all">${tPath ? esc(tPath) : pl ? "Nie wykryto na tym komputerze" : "Not detected on this PC"}</div>
              </div>
            </label>`;
        })
        .join("");
    }
  }

  if (document.activeElement?.form?.id !== "form-backups") {
    if ($("#chk-backup-auto")) $("#chk-backup-auto").checked = Boolean(cfg.backup_auto_enabled ?? cfg.auto_backup_enabled ?? true);
    if ($("#chk-backup-after-print")) $("#chk-backup-after-print").checked = Boolean(cfg.backup_after_print ?? cfg.backup_on_print_finish ?? true);
    if ($("#chk-backup-include-thumbs")) $("#chk-backup-include-thumbs").checked = Boolean(cfg.backup_include_thumbnails ?? false);
    if ($("#inp-backup-interval-h")) $("#inp-backup-interval-h").value = String(cfg.backup_interval_hours ?? cfg.auto_backup_interval_hours ?? 24);
    if ($("#inp-backup-keep-count")) $("#inp-backup-keep-count").value = String(cfg.backup_keep_count ?? cfg.backup_retention_count ?? 10);
    if ($("#inp-backup-custom-dir")) {
      $("#inp-backup-custom-dir").value = sanitizeBackupCustomDir(cfg.backup_local_dir || cfg.backup_custom_dir || "");
    }
    if ($("#inp-webdav-url")) $("#inp-webdav-url").value = cfg.webdav_url || cfg.backup_webdav_url || "";
    if ($("#inp-webdav-user")) $("#inp-webdav-user").value = cfg.webdav_user || cfg.webdav_username || cfg.backup_webdav_user || "";
  }

  const recList = ov.recent_backups || ov.backups || ov.history || [];
  const recBox = $("#backups-recent-list");
  if (recBox) {
    recBox.innerHTML = recList.length
      ? recList
          .slice(0, 10)
          .map((b) => {
            const bPath = b.path || b.file_path || "";
            const bName = b.filename || b.name || (bPath ? bPath.split(/[\\/]/).pop() : "backup.zip");
            const bSize = b.size_mb ?? (b.size_bytes ? (Number(b.size_bytes) / (1024 * 1024)).toFixed(2) : "");
            const bWhen = b.created_at || b.modified_at || "";
            const safePathJs = jsArg(bPath);
            return `
              <div class="log-item">
                <div style="min-width:0;flex:1">
                  <strong>📦 ${esc(bName)}</strong> ${bSize ? `<span class="slot-tag">${esc(bSize)} MB</span>` : ""}
                  <div class="muted-line" style="font-size:0.74rem;word-break:break-all">${bWhen ? `${fmtDate(bWhen)} • ` : ""}${esc(bPath)}</div>
                </div>
                <div class="btn-row wrap">
                  ${bPath ? `<button type="button" class="btn btn-secondary btn-sm" onclick='revealPathOnDisk(${safePathJs})'>${esc(_t("backup.reveal_file_btn", "📂 Pokaż w Eksploratorze"))}</button>` : ""}
                  ${bPath ? `<button type="button" class="btn btn-ghost btn-sm" onclick='restoreBackupFromPath(${safePathJs})'>♻️ ${pl ? "Przywróć" : "Restore"}</button>` : ""}
                </div>
              </div>`;
          })
          .join("")
      : `<p class="muted-line">${pl ? "Brak utworzonych jeszcze paczek .zip — kliknij przycisk wyżej, aby zapisać pierwszą pełną kopię!" : "No .zip backup archives created yet — click Create Full Backup above!"}</p>`;
  }
}

async function loadBackupsOverview() {
  const gen = state._langGen;
  try {
    const ov = await api("/api/backups/overview");
    if (gen !== state._langGen) return;
    renderBackupsOverviewData(ov);
  } catch (err) {
    console.warn("Failed to load backups overview:", err);
  }
}

window.restoreBackupFromPath = async (backupPath) => {
  if (!backupPath) return;
  const pl = isPlLang();
  const msg = pl
    ? `Przywrócić dane z kopii na dysku?\n\n${backupPath}\n\nObecna baza zostanie automatycznie zabezpieczona przed nadpisaniem.`
    : `Restore data from local backup?\n\n${backupPath}\n\nYour current database will be backed up before overwriting.`;
  if (!confirm(msg)) return;
  try {
    toast(pl ? "Przywracanie bazy danych i ustawień z kopii…" : "Restoring database & settings from backup…");
    const res = await api("/api/backups/restore", {
      method: "POST",
      body: JSON.stringify({ path: backupPath }),
    });
    toast(pl ? `Przywrócono kopię zapasową. ${res.message || ""}` : `Backup restored. ${res.message || ""}`);
    await loadDashboard();
    await loadBackupsOverview();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.exportCsvToDiskAndReveal = async (kind = "all", bannerId = "backup-action-result-banner") => {
  const pl = isPlLang();
  const delim = $("#sel-csv-delimiter")?.value || ";";
  toast(pl ? "Zapisywanie arkuszy CSV (UTF-8 BOM dla MS Excel) na dysku…" : "Exporting UTF-8 BOM CSV sheets for Excel…");
  try {
    const res = await api("/api/backups/export-csv", {
      method: "POST",
      body: JSON.stringify({ kind, delimiter: delim }),
    });
    const paths = normalizePathsFromApiResponse(res);
    const bannerEl = document.getElementById(bannerId);
    const extraLinks = [];
    if (kind === "prints" || kind === "all") {
      extraLinks.push(`<a href="/api/prints/export/csv" class="btn btn-secondary btn-sm" style="text-decoration:none">${pl ? "Pobierz Wydruki.csv" : "Download Prints.csv"}</a>`);
    }
    if (kind === "spools" || kind === "all") {
      extraLinks.push(`<a href="/api/spools/export/csv" class="btn btn-secondary btn-sm" style="text-decoration:none">${pl ? "Pobierz Szpule.csv" : "Download Spools.csv"}</a>`);
    }
    if (kind === "orders" || kind === "all") {
      extraLinks.push(`<a href="/api/orders/export/csv" class="btn btn-secondary btn-sm" style="text-decoration:none">${pl ? "Pobierz Zlecenia.csv" : "Download Orders.csv"}</a>`);
    }
    renderSavedPathsBanner(
      bannerEl,
      pl ? `<strong>Zapisano arkusze CSV dla Excela na dysku.</strong>` : `<strong>Saved Excel CSV sheets to disk.</strong>`,
      paths,
      extraLinks.join(" ")
    );
    if (paths[0]) {
      const tEl = toast(`${pl ? "Zapisano CSV" : "Saved CSV"}: ${paths[0]}`);
      if (tEl) {
        const btnWrap = document.createElement("div");
        btnWrap.style.marginTop = "6px";
        const rBtn = document.createElement("button");
        rBtn.type = "button";
        rBtn.className = "btn btn-primary btn-sm";
        rBtn.textContent = pl ? "Pokaż w Eksploratorze" : "Show in Folder";
        rBtn.addEventListener("click", () => window.revealPathOnDisk(paths[0]));
        btnWrap.appendChild(rBtn);
        tEl.appendChild(btnWrap);
      }
    } else {
      toast(pl ? "Wygenerowano arkusze CSV." : "CSV sheets exported.");
    }
  } catch (err) {
    // Fallback to HTTP CSV download if endpoint unavailable
    if (kind === "prints") window.location.href = "/api/prints/export/csv";
    toast(err.message, "error");
  }
};

function setSpoolMaterialSafe(rawMatStr, explicitSubtype = null) {
  const sel = $("#spool-material");
  if (!sel) return;
  const raw = String(rawMatStr || "PLA").trim();
  const options = Array.from(sel.options).map((o) => o.value);
  const findOpt = (candidate) => options.find((o) => o.toUpperCase() === String(candidate || "").toUpperCase());

  // 1. Exact match on full string (e.g. PLA-CF, PETG-CF, PAHT-CF, PA-CF, PLA+)
  const fullMatch = findOpt(raw);
  if (fullMatch) {
    sel.value = fullMatch;
    if (explicitSubtype !== null && $("#spool-subtype")) $("#spool-subtype").value = explicitSubtype;
    return;
  }

  // 2. Match first token + remaining subtype (e.g. "PLA Matte" -> "PLA" + "Matte", "PETG HF" -> "PETG" + "HF")
  const parts = raw.split(/\s+/);
  const firstTok = parts[0] || "PLA";
  const restSubtype = explicitSubtype !== null ? explicitSubtype : parts.slice(1).join(" ");
  const tokMatch = findOpt(firstTok);
  if (tokMatch) {
    sel.value = tokMatch;
    if ($("#spool-subtype")) $("#spool-subtype").value = restSubtype;
    return;
  }

  // 3. Normalized engineering aliases (e.g. PA6-CF -> PA-CF, ASA-Aero -> ASA)
  const up = firstTok.toUpperCase();
  let alias = null;
  if (up.startsWith("PAHT")) alias = "PAHT-CF";
  else if (up.startsWith("PA") && up.includes("CF")) alias = "PA-CF";
  else if (up.startsWith("PLA") && up.includes("CF")) alias = "PLA-CF";
  else if (up.startsWith("PETG") && up.includes("CF")) alias = "PETG-CF";
  else if (up.startsWith("PLA")) alias = "PLA";
  else if (up.startsWith("PETG")) alias = "PETG";
  else if (up.startsWith("TPU")) alias = "TPU";
  else if (up.startsWith("ASA")) alias = "ASA";
  else if (up.startsWith("ABS")) alias = "ABS";
  else if (up.startsWith("PC") && !up.startsWith("PCTG")) alias = "PC";
  else if (up.startsWith("PA")) alias = "PA";

  if (alias && findOpt(alias)) {
    sel.value = findOpt(alias);
    if ($("#spool-subtype")) $("#spool-subtype").value = restSubtype || (raw !== alias ? raw : "");
    return;
  }

  // 4. Never allow sel.value to become ""! Append dynamic option cleanly
  const dynOpt = document.createElement("option");
  dynOpt.value = firstTok;
  dynOpt.textContent = firstTok;
  sel.appendChild(dynOpt);
  sel.value = firstTok;
  if ($("#spool-subtype")) $("#spool-subtype").value = restSubtype;
}

function syncSpoolHiddenFields(meta = {}) {
  const formEl = $("#form-spool");
  const ean = meta.ean_barcode != null ? String(meta.ean_barcode) : "";
  const nMin = meta.nozzle_temp_min != null ? String(meta.nozzle_temp_min) : "";
  const nMax = meta.nozzle_temp_max != null ? String(meta.nozzle_temp_max) : "";
  const diam = meta.diameter_mm != null ? String(meta.diameter_mm) : "";
  if ($("#spool-ean-barcode")) $("#spool-ean-barcode").value = ean;
  if ($("#spool-nozzle-temp-min")) $("#spool-nozzle-temp-min").value = nMin;
  if ($("#spool-nozzle-temp-max")) $("#spool-nozzle-temp-max").value = nMax;
  if ($("#spool-diameter-mm")) $("#spool-diameter-mm").value = diam;
  if (formEl) {
    formEl.dataset.eanBarcode = ean;
    formEl.dataset.nozzleTempMin = nMin;
    formEl.dataset.nozzleTempMax = nMax;
    formEl.dataset.diameterMm = diam;
  }
}

async function openNewSpoolModal() {
  await ensureCatalogsLoaded();
  syncSpoolHiddenFields({});
  $("#modal-spool-title").textContent = isPlLang() ? "Dodaj nową szpulę" : "Add New Spool";
  $("#spool-id").value = "";
  if ($("#spool-brand")) $("#spool-brand").value = "Bambu Lab";
  setSpoolMaterialSafe("PLA", "");
  $("#spool-catalog-color-search").value = "";
  $("#spool-color-name").value = "";
  syncPcSpoolHexInputs("#00ae42");
  toggleSpoolCatalogVisualPicker(false);
  if ($("#spool-subtype")) $("#spool-subtype").value = "";
  if ($("#spool-label-weight")) $("#spool-label-weight").value = "1000";
  if ($("#spool-remaining")) $("#spool-remaining").value = "1000";
  const defTare = state.dashboard?.settings?.default_spool_tare_g ?? 250;
  const defDiam = state.dashboard?.settings?.default_filament_diameter_mm ?? 1.75;
  if ($("#spool-core-weight")) $("#spool-core-weight").value = String(defTare);
  if ($("#spool-density")) $("#spool-density").value = "";
  if ($("#spool-diameter")) $("#spool-diameter").value = String(defDiam);
  if ($("#spool-cost")) $("#spool-cost").value = "";
  if ($("#spool-notes")) $("#spool-notes").value = "";
  if ($("#spool-flow-ratio")) $("#spool-flow-ratio").value = "";
  if ($("#spool-pa-k")) $("#spool-pa-k").value = "";
  if ($("#spool-nozzle-temp")) $("#spool-nozzle-temp").value = "";
  if ($("#spool-bed-temp")) $("#spool-bed-temp").value = "";
  if ($("#spool-adv-details")) $("#spool-adv-details").open = false;
  if ($("#spool-is-refill")) $("#spool-is-refill").checked = false;
  openModal("modal-spool");
}

window.openEditSpoolModal = async (spoolId) => {
  await ensureCatalogsLoaded();
  const sp = (state.dashboard?.spools || []).find((s) => s.id === spoolId);
  if (!sp) return;
  syncSpoolHiddenFields({
    ean_barcode: sp.ean_barcode || "",
    nozzle_temp_min: sp.nozzle_temp_min ?? "",
    nozzle_temp_max: sp.nozzle_temp_max ?? "",
    diameter_mm: sp.diameter_mm ?? "",
  });
  $("#modal-spool-title").textContent = isPlLang() ? "Edytuj szpulę" : "Edit Spool";
  $("#spool-id").value = sp.id;
  if ($("#spool-catalog-color-search")) $("#spool-catalog-color-search").value = "";
  $("#spool-brand").value = sp.brand;
  setSpoolMaterialSafe(sp.material, sp.subtype || "");
  $("#spool-color-name").value = sp.color_name;
  syncPcSpoolHexInputs(sp.hex || sp.rgba || "#00ae42");
  toggleSpoolCatalogVisualPicker(false);
  $("#spool-label-weight").value = sp.label_weight;
  $("#spool-remaining").value = sp.remaining_g;
  // Remember what the form showed: if the weights are not touched, saving must not write them back (a print that
  // finished while the form was open would otherwise be undone by the old value).
  state._editSpoolOrig = { id: String(sp.id), remaining: String(sp.remaining_g), label: String(sp.label_weight) };
  $("#spool-core-weight").value = sp.core_weight;
  if ($("#spool-density")) {
    $("#spool-density").value = sp.density_g_cm3 != null ? String(sp.density_g_cm3) : "";
    $("#spool-density").placeholder = sp.effective_density_g_cm3 ? `Auto (${sp.effective_density_g_cm3})` : "1.24 / 1.32";
  }
  if ($("#spool-is-refill")) $("#spool-is-refill").checked = Boolean(sp.is_refill);
  $("#spool-cost").value = sp.cost_per_kg ?? "";
  $("#spool-flow-ratio").value = sp.flow_ratio ?? "";
  $("#spool-pa-k").value = sp.pa_k ?? "";
  $("#spool-nozzle-temp").value = (sp.nozzle_temp ?? sp.nozzle_temp_opt) ?? "";
  $("#spool-bed-temp").value = (sp.bed_temp ?? sp.bed_temp_opt) ?? "";
  const calDet = $("#spool-adv-details");
  if (calDet) {
    calDet.open = Boolean(sp.flow_ratio != null || sp.pa_k != null || sp.nozzle_temp != null || sp.bed_temp != null || (sp.notes && String(sp.notes).trim()));
  }
  $("#spool-notes").value = sp.notes || "";
  openModal("modal-spool");
};

window.setSpoolLogsFilter = (flt) => {
  state._spoolLogsFilter = flt || "all";
  renderSpoolLogsModalView();
};

window.jumpToPrintFromSpoolLog = (title) => {
  closeModal("modal-logs");
  if (typeof switchTab === "function") switchTab("prints");
  const inp = $("#prints-search");
  if (inp) {
    inp.value = String(title || "");
    inp.dispatchEvent(new Event("input", { bubbles: true }));
  }
};

window.exportSpoolLogsCsv = () => {
  const ctx = state._spoolLogsCtx;
  if (!ctx || !Array.isArray(ctx.logs)) return;
  const delim = String(state.dashboard?.settings?.csv_delimiter || ";");
  const escCsv = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const headers = ["Date", "Print Title", "Status", "Grams Used", "Cost", "Duration (s)", "Printer", "Source"];
  const rows = ctx.logs.map((l) => [
    l.event_time || l.created_at || "",
    l.print_title || "",
    l.print_status || l.status || "completed",
    Number(l.grams_used || 0).toFixed(2),
    Number(l.cost_pln || 0).toFixed(2),
    l.duration_seconds != null ? Math.round(Number(l.duration_seconds)) : "",
    l.printer_name || "",
    l.source || "lan",
  ]);
  const csv = "\uFEFF" + [headers, ...rows].map((r) => r.map(escCsv).join(delim)).join("\r\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `spool_${ctx.spoolId}_usage_history.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
};

function renderSpoolLogsModalView() {
  const body = $("#logs-modal-body");
  const ctx = state._spoolLogsCtx;
  if (!body || !ctx) return;
  const pl = isPlLang();
  const sp = ctx.spool;
  const logs = Array.isArray(ctx.logs) ? ctx.logs : [];
  const flt = state._spoolLogsFilter || "all";
  const prevQ = $("#spool-logs-search")?.value ?? state._spoolLogsSearch ?? "";
  state._spoolLogsSearch = prevQ;
  const q = String(prevQ).trim().toLowerCase();

  const normStatus = (l) => String(l.print_status || l.status || "completed").toLowerCase();
  const isFail = (st) => st === "failed" || st === "cancelled" || st === "canceled" || st === "error";
  const isManualSrc = (l) => {
    const s = String(l.source || "").toLowerCase();
    return s === "correction" || s === "quick_deduct" || s === "manual" || s === "weigh";
  };

  let totalG = 0;
  let totalCost = 0;
  let totalSec = 0;
  let okCnt = 0;
  let failCnt = 0;
  logs.forEach((l) => {
    totalG += Number(l.grams_used || 0);
    totalCost += Number(l.cost_pln || 0);
    totalSec += Math.max(0, Number(l.duration_seconds || 0));
    if (isFail(normStatus(l))) failCnt++;
    else okCnt++;
  });
  const avgG = logs.length ? totalG / logs.length : 0;
  const labelW = Math.max(1, Number(sp?.label_weight || 1000));
  const remG = sp ? Math.max(0, Number(sp.remaining_g ?? (labelW - Number(sp.weight_used || 0)))) : null;
  const pctUsed = Math.min(100, (totalG / labelW) * 100);
  const fmtDurShort = (sec) => {
    const s = Math.max(0, Math.round(Number(sec || 0)));
    if (!s) return "";
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    return h > 0 ? `${h}h ${m}m` : `${Math.max(1, m)}m`;
  };
  const srcLabel = (src) => {
    const s = String(src || "lan").toLowerCase();
    if (s === "cloud") return "☁️ Cloud";
    if (s === "correction") return pl ? "✏️ Korekta" : "✏️ Correction";
    if (s === "quick_deduct") return pl ? "⚡ Szybkie odliczenie" : "⚡ Quick deduct";
    if (s === "import") return "📥 Import";
    if (s === "legacy") return pl ? "📜 Archiwum" : "📜 Legacy";
    return "📡 LAN";
  };

  const filtered = logs.filter((l) => {
    const st = normStatus(l);
    if (flt === "ok" && isFail(st)) return false;
    if (flt === "fail" && !isFail(st)) return false;
    if (flt === "manual" && !isManualSrc(l)) return false;
    if (q) {
      const hay = `${l.print_title || ""} ${l.printer_name || ""} ${l.source || ""} ${st}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const spHeadHtml = sp
    ? `<div class="spool-usage-head">
        <div class="spool-swatch-lg${isDarkHexColor(sp.hex) ? " dark-spool-ring" : ""}" style="background:${esc(sp.hex || "#00ae42")}"></div>
        <div style="flex:1;min-width:0">
          <strong style="font-size:0.95rem">#${Number(sp.id)} ${esc(sp.brand || "")} • ${esc(sp.material || "")} ${esc(sp.subtype || "")}</strong>
          <div class="muted-line" style="font-size:0.78rem">${esc(sp.color_name || sp.hex || "")} • ${pl ? "Pozostało" : "Remaining"}: <strong>${remG.toFixed(1)} g</strong> / ${labelW.toFixed(0)} g</div>
        </div>
        ${logs.length ? `<button type="button" class="btn btn-secondary btn-sm" onclick="exportSpoolLogsCsv()">⬇️ CSV</button>` : ""}
      </div>`
    : "";

  const kpisHtml = `
    <div class="spool-usage-kpis">
      <div class="spool-usage-kpi">
        <div class="spool-usage-kpi-lbl">${pl ? "Zarejestrowane zużycie" : "Logged usage"}</div>
        <div class="spool-usage-kpi-val">${totalG.toFixed(1)} g</div>
        <div class="spool-usage-kpi-sub">${pctUsed.toFixed(0)}% ${pl ? "rolki" : "of roll"}</div>
      </div>
      <div class="spool-usage-kpi">
        <div class="spool-usage-kpi-lbl">${pl ? "Wydruki / wpisy" : "Prints / entries"}</div>
        <div class="spool-usage-kpi-val">${logs.length}</div>
        <div class="spool-usage-kpi-sub">✅ ${okCnt}${failCnt ? ` · ❌ ${failCnt}` : ""}</div>
      </div>
      <div class="spool-usage-kpi">
        <div class="spool-usage-kpi-lbl">${pl ? "Koszt zużycia" : "Usage cost"}</div>
        <div class="spool-usage-kpi-val">${fmtPln(totalCost)}</div>
        <div class="spool-usage-kpi-sub">${pl ? "Łącznie" : "Total"}</div>
      </div>
      <div class="spool-usage-kpi">
        <div class="spool-usage-kpi-lbl">${pl ? "Średnio / czas druku" : "Avg / print time"}</div>
        <div class="spool-usage-kpi-val">${avgG.toFixed(1)} g</div>
        <div class="spool-usage-kpi-sub">${totalSec > 0 ? `⏱ ${fmtDurShort(totalSec)}` : (pl ? "na wpis" : "per entry")}</div>
      </div>
    </div>`;

  const toolbarHtml = logs.length
    ? `<div class="spool-usage-toolbar">
        <div class="btn-row wrap" style="gap:5px">
          <button type="button" class="cat-pill${flt === "all" ? " active" : ""}" onclick="setSpoolLogsFilter('all')">${pl ? "Wszystkie" : "All"} <span class="cat-pill-cnt">${logs.length}</span></button>
          <button type="button" class="cat-pill${flt === "ok" ? " active" : ""}" onclick="setSpoolLogsFilter('ok')">✅ ${pl ? "Udane" : "Completed"} <span class="cat-pill-cnt">${okCnt}</span></button>
          ${failCnt > 0 ? `<button type="button" class="cat-pill${flt === "fail" ? " active" : ""}" onclick="setSpoolLogsFilter('fail')">❌ ${pl ? "Nieudane" : "Failed"} <span class="cat-pill-cnt">${failCnt}</span></button>` : ""}
          <button type="button" class="cat-pill${flt === "manual" ? " active" : ""}" onclick="setSpoolLogsFilter('manual')">✏️ ${pl ? "Korekty" : "Manual"}</button>
        </div>
        <input id="spool-logs-search" type="search" class="input" style="max-width:230px;min-width:150px" value="${esc(prevQ)}" placeholder="${pl ? "Szukaj wydruku lub drukarki…" : "Search print or printer…"}" oninput="state._spoolLogsSearch=this.value;renderSpoolLogsModalView()" />
      </div>`
    : "";

  const rowsHtml = filtered.length
    ? `<div class="spool-usage-list">${filtered
        .map((l) => {
          const st = normStatus(l);
          const failed = isFail(st);
          const ico = failed ? "❌" : "✅";
          const gVal = Number(l.grams_used || 0);
          const gSign = gVal >= 0 ? `-${gVal.toFixed(1)} g` : `+${Math.abs(gVal).toFixed(1)} g`;
          const durTxt = fmtDurShort(l.duration_seconds);
          const thumbHtml = l.thumbnail_url
            ? `<img src="${esc(l.thumbnail_url)}" class="spool-usage-thumb" alt="" onerror="this.style.display='none'" />`
            : `<div class="spool-usage-ico">${ico}</div>`;
          const jumpBtn = l.print_id
            ? `<button type="button" class="btn btn-ghost btn-sm" style="padding:2px 6px" title="${pl ? "Pokaż w zakładce Wydruki" : "Find in Prints tab"}" onclick='jumpToPrintFromSpoolLog(${jsArg(String(l.print_title || ""))})'>🔎</button>`
            : "";
          return `<div class="spool-usage-row">
            ${thumbHtml}
            <div style="flex:1;min-width:0">
              <div style="display:flex;align-items:center;gap:6px">
                <strong style="font-size:0.86rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(l.print_title || (pl ? "Wydruk 3D" : "3D Print"))}</strong>
                ${jumpBtn}
              </div>
              <div class="spool-usage-meta">
                <span>${ico} ${fmtDate(l.event_time || l.created_at)}</span>
                ${durTxt ? `<span>• ⏱ ${esc(durTxt)}</span>` : ""}
                ${l.printer_name ? `<span>• 🖨️ ${esc(l.printer_name)}</span>` : ""}
                <span class="slot-tag" style="font-size:0.66rem;padding:1px 6px">${esc(srcLabel(l.source))}</span>
              </div>
            </div>
            <div class="spool-usage-amt">
              <strong style="font-size:0.9rem;color:${failed ? "#fca5a5" : "#4ade80"}">${esc(gSign)}</strong>
              ${Number(l.cost_pln || 0) > 0 ? `<div class="muted-line" style="font-size:0.72rem">${fmtPln(l.cost_pln)}</div>` : ""}
            </div>
          </div>`;
        })
        .join("")}</div>`
    : `<p class="muted-line" style="padding:14px 4px">${
        logs.length
          ? pl ? "Brak wpisów pasujących do filtra." : "No usage entries match your filter."
          : pl ? "Brak jeszcze zarejestrowanych wydruków z użyciem tej szpuli. Historia uzupełnia się automatycznie po każdym wydruku." : "No usage entries recorded for this spool yet. History fills automatically after every print."
      }</p>`;

  const focusWasSearch = document.activeElement && document.activeElement.id === "spool-logs-search";
  const caretPos = focusWasSearch ? document.activeElement.selectionStart : null;
  body.innerHTML = spHeadHtml + kpisHtml + toolbarHtml + rowsHtml;
  if (focusWasSearch && $("#spool-logs-search")) {
    const inp = $("#spool-logs-search");
    inp.focus();
    if (caretPos !== null) inp.setSelectionRange(caretPos, caretPos);
  }
}

window.openSpoolLogsModal = async (spoolId) => {
  const pl = isPlLang();
  const sp =
    (state._lastSpools || []).find((s) => Number(s.id) === Number(spoolId)) ||
    (state.dashboard?.spools || []).find((s) => Number(s.id) === Number(spoolId)) ||
    (state._archivedCache || []).find((s) => Number(s.id) === Number(spoolId)) ||
    null;
  const titleEl = $("#logs-modal-title");
  if (titleEl) {
    titleEl.textContent = pl ? "📊 Historia użycia filamentu" : "📊 Filament Usage History";
  }
  state._spoolLogsFilter = "all";
  state._spoolLogsSearch = "";
  openModal("modal-logs");
  $("#logs-modal-body").innerHTML = `<p class="muted-line" style="padding:12px 4px">${pl ? "Ładowanie historii użycia…" : "Loading usage history…"}</p>`;
  try {
    const logs = await api(`/api/spools/${Number(spoolId)}/logs`);
    state._spoolLogsCtx = { spoolId: Number(spoolId), spool: sp, logs: Array.isArray(logs) ? logs : [] };
    renderSpoolLogsModalView();
  } catch (err) {
    $("#logs-modal-body").innerHTML = `<p class="muted-line" style="color:#fca5a5">⚠️ ${esc(err?.message || "Failed to load usage history")}</p>`;
  }
};

window.finishSpool = async (spoolId) => {
  const pl = isPlLang();
  const sp = (state.dashboard?.spools || []).find((s) => s.id === spoolId);
  const name = sp ? `${sp.brand} ${sp.material} ${sp.color_name || ""}`.trim() : `#${spoolId}`;
  const remTxt = sp ? `${Number(sp.remaining_g || 0).toFixed(1)} g` : "";
  const msg = pl
    ? `Oznaczyć szpulę „${name}” jako całkowicie zużytą (0 g)?\n\n• System zapisze 0 g (było ${remTxt || "—"}) i przeniesie szpulę do Archiwum.\n• Jeśli wydrukowano ≥150 g, SpoolPilot automatycznie skalibruje współczynnik strat na podstawie faktycznego końca szpuli!`
    : `Mark spool "${name}" as completely finished (0 g)?\n\n• Sets remaining weight to 0 g (was ${remTxt || "—"}) and archives the spool.\n• If ≥150 g was tracked, SpoolPilot automatically self-calibrates your global waste factor from this ground-truth empty point!`;
  if (!confirm(msg)) return;
  const hadSlots = Boolean(sp && (sp.assigned_slots || []).length);
  try {
    const res = await api(`/api/spools/${spoolId}/finish`, { method: "POST" });
    state._archivedCache = null;
    if (res && res.undo_snapshot) {
      state._finishUndoSnapshots = state._finishUndoSnapshots || {};
      state._finishUndoSnapshots[spoolId] = res.undo_snapshot;
    }
    if (state.dashboard && Array.isArray(state.dashboard.spools)) {
      state.dashboard.spools = state.dashboard.spools.filter((s) => Number(s.id) !== Number(spoolId));
      state.dashboard.archived_spools_count = Number(state.dashboard.archived_spools_count || 0) + 1;
    }
    if (Array.isArray(state._lastSpools)) {
      state._lastSpools = state._lastSpools.filter((s) => Number(s.id) !== Number(spoolId));
      renderSpoolsInventory(state._lastSpools);
    }
    closeModal("modal-weigh");
    await loadDashboard();
    const wc = res?.waste_calibration;
    let calNote = "";
    if (wc && wc.updated) {
      calNote = pl
        ? ` • 🧠 Samokalibracja: straty ${wc.old_waste_pct}% → ${wc.new_waste_pct}% (dryf ${wc.drift_g > 0 ? "+" : ""}${wc.drift_g} g)`
        : ` • 🧠 Self-calibrated loss: ${wc.old_waste_pct}% → ${wc.new_waste_pct}% (drift ${wc.drift_g > 0 ? "+" : ""}${wc.drift_g} g)`;
    } else if (wc && wc.reason === "outlier") {
      calNote = pl
        ? ` • ℹ️ Pominięto samokalibrację (duża różnica ${wc.drift_g} g)`
        : ` • ℹ️ Calibration skipped (large diff ${wc.drift_g} g)`;
    }
    const shellNote = res?.reusable_spool_added
      ? (pl ? " • +1 pusta szpula pod Refill" : " • +1 empty reusable spool")
      : "";
    const el = toast(
      pl
        ? `🏁 Skończono: ${name} (${Number(res?.previous_remaining_g || 0).toFixed(1)} g → 0 g)${calNote}${shellNote}`
        : `🏁 Finished: ${name} (${Number(res?.previous_remaining_g || 0).toFixed(1)} g → 0 g)${calNote}${shellNote}`
    );
    if (el) {
      const undo = document.createElement("button");
      undo.type = "button";
      undo.className = "btn btn-secondary btn-sm";
      undo.style.marginLeft = "10px";
      undo.textContent = pl ? "Cofnij" : "Undo";
      undo.addEventListener("click", async () => {
        undo.disabled = true;
        try {
          if (res && res.undo_snapshot) {
            await api(`/api/spools/${spoolId}/undo-finish`, {
              method: "POST",
              body: JSON.stringify(res.undo_snapshot),
            });
          } else {
            const patchBody = { archived: 0 };
            if (res && typeof res.previous_weight_used_g === "number") {
              patchBody.weight_used = res.previous_weight_used_g;
            }
            await api(`/api/spools/${spoolId}`, { method: "PATCH", body: JSON.stringify(patchBody) });
          }
          state._archivedCache = (state._archivedCache || []).filter((s) => s.id !== spoolId);
          toast(
            hadSlots
              ? (pl ? "Przywrócono szpulę, wagę i stan kalibracji. Przypisz ją ponownie do slotu AMS." : "Spool, weight & calibration state restored. Reassign it to its AMS slot.")
              : (pl ? "Przywrócono szpulę, wagę i stan kalibracji." : "Spool, weight & calibration state restored.")
          );
          await loadDashboard();
        } catch (err) {
          toast(err.message || "Restore error", "error");
        }
        el.remove();
      });
      el.appendChild(undo);
    }
  } catch (err) {
    toast(err?.message || (pl ? "Nie udało się zakończyć szpuli" : "Failed to finish spool"), "error");
  }
};

window.finishSpoolFromWeighModal = () => {
  const sid = Number($("#weigh-spool-id")?.value || 0);
  if (sid > 0) window.finishSpool(sid);
};

window.archiveSpool = async (spoolId) => {
  const pl = isPlLang();
  if (!confirm(pl ? "Zarchiwizować szpulę?" : "Archive this spool?")) return;
  const sp = (state.dashboard?.spools || []).find((s) => Number(s.id) === Number(spoolId));
  const hadSlots = Boolean(sp && (sp.assigned_slots || []).length);
  try {
    await api(`/api/spools/${spoolId}`, { method: "DELETE" });
    state._archivedCache = null;
    if (state.dashboard && Array.isArray(state.dashboard.spools)) {
      state.dashboard.spools = state.dashboard.spools.filter((s) => Number(s.id) !== Number(spoolId));
      state.dashboard.archived_spools_count = Number(state.dashboard.archived_spools_count || 0) + 1;
    }
    if (Array.isArray(state._lastSpools)) {
      state._lastSpools = state._lastSpools.filter((s) => Number(s.id) !== Number(spoolId));
      renderSpoolsInventory(state._lastSpools);
    }
    await loadDashboard();
    const name = sp ? `${sp.brand} ${sp.material} ${sp.color_name || ""}`.trim() : `#${spoolId}`;
    const el = toast(pl ? `Zarchiwizowano: ${name}` : `Archived: ${name}`);
    if (el) {
      const undo = document.createElement("button");
      undo.type = "button";
      undo.className = "btn btn-secondary btn-sm";
      undo.style.marginLeft = "10px";
      undo.textContent = pl ? "Cofnij" : "Undo";
      undo.addEventListener("click", async () => {
        undo.disabled = true;
        await window.restoreSpool(spoolId, hadSlots);
        el.remove();
      });
      el.appendChild(undo);
    }
  } catch (err) {
    toast(err?.message || (pl ? "Nie udało się zarchiwizować szpuli" : "Failed to archive spool"), "error");
  }
};

window.restoreSpool = async (spoolId, hadSlots = false) => {
  const pl = isPlLang();
  try {
    const snap = (state._finishUndoSnapshots && state._finishUndoSnapshots[spoolId]) || {};
    await api(`/api/spools/${spoolId}/undo-finish`, { method: "POST", body: JSON.stringify(snap) });
    if (state._finishUndoSnapshots) delete state._finishUndoSnapshots[spoolId];
    state._archivedCache = (state._archivedCache || []).filter((s) => s.id !== spoolId);
    toast(
      hadSlots
        ? (pl ? "Przywrócono szpulę. Przypisz ją ponownie do slotu AMS." : "Spool restored. Assign it to its AMS slot again.")
        : (pl ? "Przywrócono szpulę do magazynu." : "Spool restored to inventory.")
    );
    loadDashboard();
  } catch (err) {
    toast(err.message || "Restore error", "error");
  }
};

window.deleteArchivedSpoolPermanently = async (spoolId) => {
  const pl = isPlLang();
  const sp = (state._archivedCache || []).find((s) => Number(s.id) === Number(spoolId));
  const lbl = sp ? `#${sp.id} ${sp.brand || ""} ${sp.material || ""} ${sp.color_name || ""}`.trim() : `#${spoolId}`;
  if (!confirm(pl ? `Trwale usunąć szpulę ${lbl} z archiwum?\nTej operacji nie można cofnąć.` : `Permanently delete spool ${lbl} from archive?\nThis action cannot be undone.`)) {
    return;
  }
  try {
    await api(`/api/spools/${Number(spoolId)}?permanent=true`, { method: "DELETE" });
    state._archivedCache = (state._archivedCache || []).filter((s) => Number(s.id) !== Number(spoolId));
    toast(pl ? `🗑️ Trwale usunięto szpulę ${lbl} z archiwum.` : `🗑️ Permanently deleted spool ${lbl} from archive.`);
    loadDashboard();
  } catch (err) {
    toast(err.message || "Delete error", "error");
  }
};

window.clearAllArchivedSpoolsPc = async () => {
  const pl = isPlLang();
  const v = getSpoolView();
  const targets = (state._archivedCache || []).filter((sp) => spoolMatchesQuery(sp, v.q));
  if (!targets.length) return;
  if (!confirm(pl ? `Trwale usunąć wszystkie widoczne szpule z archiwum (${targets.length} szt.)?\nTej operacji nie można cofnąć.` : `Permanently delete all visible archived spools (${targets.length})?\nThis cannot be undone.`)) {
    return;
  }
  try {
    for (const sp of targets) {
      await api(`/api/spools/${Number(sp.id)}?permanent=true`, { method: "DELETE" });
    }
    const removedSet = new Set(targets.map((s) => Number(s.id)));
    state._archivedCache = (state._archivedCache || []).filter((s) => !removedSet.has(Number(s.id)));
    toast(pl ? `🧹 Trwale usunięto ${targets.length} szpul z archiwum.` : `🧹 Permanently deleted ${targets.length} archived spool(s).`);
    loadDashboard();
  } catch (err) {
    toast(err.message || "Clear archive error", "error");
  }
};

window.duplicateSpool = async (spoolId) => {
  const pool = [...(state.dashboard?.spools || []), ...(state._archivedCache || [])];
  const sp = pool.find((s) => s.id === spoolId);
  if (!sp) return;
  await openNewSpoolModal();
  const pl = isPlLang();
  $("#modal-spool-title").textContent = pl ? "Nowa szpula (kopia ustawień)" : "New Spool (copied settings)";
  // Same filament, fresh roll: copy identity, price & calibration, but start full and without RFID / notes.
  syncSpoolHiddenFields({
    ean_barcode: sp.ean_barcode || "",
    nozzle_temp_min: sp.nozzle_temp_min ?? "",
    nozzle_temp_max: sp.nozzle_temp_max ?? "",
    diameter_mm: sp.diameter_mm ?? "",
  });
  $("#spool-brand").value = sp.brand || "";
  setSpoolMaterialSafe(sp.material, sp.subtype || "");
  $("#spool-color-name").value = sp.color_name || "";
  syncPcSpoolHexInputs(sp.hex || "#00AE42");
  const lw = Number(sp.label_weight) > 0 ? Number(sp.label_weight) : 1000;
  $("#spool-label-weight").value = lw;
  $("#spool-remaining").value = lw;
  if ($("#spool-is-refill")) $("#spool-is-refill").checked = Boolean(sp.is_refill);
  $("#spool-core-weight").value = sp.core_weight ?? 250;
  $("#spool-cost").value = sp.cost_per_kg ?? "";
  $("#spool-flow-ratio").value = sp.flow_ratio ?? "";
  $("#spool-pa-k").value = sp.pa_k ?? "";
  $("#spool-nozzle-temp").value = (sp.nozzle_temp ?? sp.nozzle_temp_opt) ?? "";
  $("#spool-bed-temp").value = (sp.bed_temp ?? sp.bed_temp_opt) ?? "";
  const calDet = $("#spool-adv-details");
  if (calDet) calDet.open = Boolean(sp.flow_ratio != null || sp.pa_k != null || sp.nozzle_temp != null || sp.bed_temp != null);
  $("#spool-notes").value = "";
};

window.clearSpoolFilters = () => {
  const v = getSpoolView();
  v.q = "";
  v.filter = "all";
  saveSpoolView();
  const inp = $("#spools-search");
  if (inp) inp.value = "";
  rerenderSpoolsFromCache();
};

window.removePrint = async (printId) => {
  if (!confirm(isPlLang() ? "Usunąć wpis i przywrócić gramy na szpulę?" : "Delete this print entry and restore grams to spool?")) return;
  await api(`/api/prints/${printId}?restore_grams=true`, { method: "DELETE" });
  loadPrints();
  loadDashboard();
};

async function loadDashboard() {
  const gen = state._langGen;
  const reqId = (state._dashReqSeq = (state._dashReqSeq || 0) + 1);
  try {
    const curLang = typeof window.getCurrentLang === "function" ? window.getCurrentLang() : "en";
    const data = await api(`/api/dashboard?lang=${encodeURIComponent(curLang)}`);
    if (gen !== state._langGen || reqId !== state._dashReqSeq) return;
    renderDashboard(data);
  } catch (err) {
    console.warn("loadDashboard failed:", err);
  }
}
const fetchDashboard = loadDashboard;
window.fetchDashboard = loadDashboard;
const debouncedFetchDashboard = debounce(() => loadDashboard(), 400);

let _wsHasConnectedOnce = false;
let _wsOfflineTimer = null;

function connectWebSocket() {
  if (state.ws && (state.ws.readyState === WebSocket.OPEN || state.ws.readyState === WebSocket.CONNECTING)) {
    return;
  }
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${location.host}/ws`);
  state.ws = ws;
  ws.onopen = () => {
    if (_wsOfflineTimer) {
      clearTimeout(_wsOfflineTimer);
      _wsOfflineTimer = null;
    }
    if (_wsHasConnectedOnce) {
      loadDashboard();
    }
    _wsHasConnectedOnce = true;
  };
  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === "state" && msg.printer) {
        if (state.dashboard) state.dashboard.printer = msg.printer;
        renderPrinterLive(msg.printer);
        if (msg.ai_guard) {
          if (state.dashboard) state.dashboard.ai_guard = msg.ai_guard;
          renderAiAndSmartPlug(msg.ai_guard, state.dashboard?.smart_plug);
        }
      }
      else if (msg.type === "notification" && msg.notification) {
        handleLiveNotification(msg.notification);
        speakPolishTts(`${msg.notification.title}. ${msg.notification.body}`, msg.notification.severity || "info");
      }
      else if (msg.type === "ai_guard_alert" && msg.alert) {
        if (state.dashboard) state.dashboard.ai_guard = msg.alert;
        renderAiAndSmartPlug(msg.alert, state.dashboard?.smart_plug);
      }
      else if (msg.type === "ai_guard_update" && (msg.ai_guard || msg.alert)) {
        const aiObj = msg.ai_guard || msg.alert;
        if (state.dashboard) state.dashboard.ai_guard = aiObj;
        renderAiAndSmartPlug(aiObj, state.dashboard?.smart_plug);
      }
      else if (msg.type === "library_caught" && msg.items?.length) {
        toast(isPlLang() ? `📥 Przechwycono automatycznie model 3D z Pobranych: ${msg.items[0].title}!` : `📥 Auto-imported 3D model from Downloads: ${msg.items[0].title}!`);
        loadDashboard();
        if (state.activeTab === "studio") loadBambuStudioTab();
      }
      else if (msg.type === "dryer_updated" && msg.spool_id) {
        if (msg.spool && Array.isArray(state.dashboard?.spools)) {
          const idx = state.dashboard.spools.findIndex((s) => Number(s.id) === Number(msg.spool_id));
          if (idx >= 0) {
            state.dashboard.spools[idx] = { ...state.dashboard.spools[idx], ...msg.spool };
          }
        }
        // Live-update open Dry Modal on PC if Android or another client started/stopped drying for this spool!
        const dryModal = $("#modal-dry");
        if (dryModal && !dryModal.classList.contains("hidden") && Number($("#dry-spool-id")?.value) === Number(msg.spool_id) && msg.spool?.drying) {
          const dr = msg.spool.drying;
          const activeBanner = $("#dry-active-banner");
          const activeCnt = $("#dry-active-countdown");
          if (activeBanner) {
            const isDryingNow = getMoistureState(dr) === "drying";
            activeBanner.classList.toggle("hidden", !isDryingNow);
            if (activeCnt) {
              if (isDryingNow) {
                const rem = computeRemainingDrySec(dr);
                activeCnt.textContent = `${formatDryerCountdown(rem)} • ${window.fmtTemp(dr.drying_target_temp || dr.recommended_temp_c || 55, 0)}`;
                activeCnt.dataset.dryerUntil = dr.drying_until || "";
              } else {
                activeCnt.textContent = "";
                delete activeCnt.dataset.dryerUntil;
                activeCnt.removeAttribute("data-dryer-until");
              }
            }
          }
          if (typeof refreshDryingLogsList === "function") refreshDryingLogsList(Number(msg.spool_id));
        }
        loadDashboard();
        if (state.activeTab === "spools" && state._spoolsSub === "drying" && typeof loadPcGlobalDryingHistory === "function") {
          loadPcGlobalDryingHistory();
        }
      }
      else if (msg.type === "refresh" || msg.type === "slots_updated") {
        state._shopLoadedAt = 0;
        loadDashboard();
        if (state.activeTab === "prints") loadPrints();
        else if (state.activeTab === "studio") loadBambuStudioTab();
        else if (state.activeTab === "maintenance") loadMaintenanceAndAnalytics();
        else if (state.activeTab === "spools" && state._spoolsSub === "drying" && typeof loadPcGlobalDryingHistory === "function") loadPcGlobalDryingHistory();
      }
    } catch (err) {
      console.warn("WebSocket message parse/dispatch error:", err);
    }
  };
  ws.onclose = () => {
    if (state.ws === ws) state.ws = null;
    if (!_wsOfflineTimer) {
      _wsOfflineTimer = setTimeout(() => {
        _wsOfflineTimer = null;
        if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
          const pill = $("#pill-printer");
          if (pill) pill.className = "status-pill offline";
          if ($("#pill-printer-text")) {
            $("#pill-printer-text").textContent = isPlLang() ? "SpoolPilot • Ponowne łączenie…" : "SpoolPilot • Reconnecting…";
          }
        }
      }, 4500);
    }
    setTimeout(connectWebSocket, 3500);
  };
}

/* 60-Second Multi-Vendor Add-Printer Wizard & Connection Tester */
const WIZ_SETUP_GUIDES = {
  bambu: {
    en: ["1. Open printer touchscreen → Settings → WLAN (note IP) & Access Code (8 chars), OR click ☁️ Bambu Cloud.", "2. Optional: click 🔍 Auto-Scan Local Wi-Fi above to fill IP & Serial automatically.", "3. Click 🔌 Test Connection → + Add & Activate Printer."],
    pl: ["1. Otwórz ekran drukarki → Ustawienia → WLAN (IP) i Access Code (8 znaków) LUB użyj ☁️ Bambu Cloud.", "2. Opcjonalnie kliknij 🔍 Auto-Skanuj Wi-Fi powyżej, aby automatycznie uzupełnić IP i SN.", "3. Kliknij 🔌 Testuj połączenie → + Dodaj i aktywuj drukarkę."],
    de: ["1. Drucker-Touchscreen → Einstellungen → WLAN (IP) & Access Code (8 Zeichen) ODER ☁️ Bambu Cloud.", "2. Optional: 🔍 Lokales WLAN scannen klicken, um IP & Seriennummer automatisch auszufüllen.", "3. 🔌 Verbindung testen → + Drucker hinzufügen & aktivieren."],
    es: ["1. Pantalla de la impresora → Ajustes → WLAN (IP) y Access Code (8 caracteres) O ☁️ Bambu Cloud.", "2. Opcional: pulsa 🔍 Escanear Wi-Fi local para rellenar IP y serie automáticamente.", "3. Pulsa 🔌 Probar conexión → + Añadir y activar impresora."],
    fr: ["1. Écran de l'imprimante → Paramètres → WLAN (IP) et Access Code (8 car.) OU ☁️ Bambu Cloud.", "2. Optionnel : cliquez sur 🔍 Scanner le Wi-Fi local pour remplir IP et numéro de série.", "3. Cliquez sur 🔌 Tester la connexion → + Ajouter et activer."],
    cs: ["1. Displej tiskárny → Nastavení → WLAN (IP) a Access Code (8 znaků) NEBO ☁️ Bambu Cloud.", "2. Volitelně klikněte na 🔍 Skenovat lokální Wi-Fi pro automatické vyplnění IP a SN.", "3. Klikněte na 🔌 Otestovat připojení → + Přidat a aktivovat."],
  },
  moonraker: {
    en: ["1. Find your printer's Wi-Fi IP (Mainsail / Fluidd URL) — default Moonraker port is 7125 (Creality K1/K2: enable via Helper Script).", "2. Click 🔍 Auto-Scan Local Wi-Fi above or paste IP; API Key is optional on trusted LANs.", "3. Optional: keep /webcam/?action=snapshot for AI Spaghetti Guard → click 🔌 Test Connection."],
    pl: ["1. Sprawdź adres IP drukarki (ten sam co Mainsail / Fluidd) — domyślny port Moonraker to 7125 (Creality K1/K2: włącz Helper Script).", "2. Kliknij 🔍 Auto-Skanuj Wi-Fi powyżej lub wpisz IP; klucz API jest opcjonalny w domowej sieci LAN.", "3. Opcjonalnie zostaw /webcam/?action=snapshot dla AI Spaghetti Guard → kliknij 🔌 Testuj połączenie."],
    de: ["1. IP-Adresse des Druckers ablesen (Mainsail / Fluidd) — Standard-Moonraker-Port ist 7125.", "2. 🔍 Lokales WLAN scannen klicken oder IP eingeben; API-Key im LAN meist optional.", "3. Optional: /webcam/?action=snapshot für AI Spaghetti Guard → 🔌 Verbindung testen."],
    es: ["1. Busca la IP Wi-Fi de tu impresora (Mainsail / Fluidd) — el puerto Moonraker es 7125.", "2. Pulsa 🔍 Escanear Wi-Fi local o escribe la IP; la clave API es opcional en LAN.", "3. Opcional: deja /webcam/?action=snapshot para AI Guard → 🔌 Probar conexión."],
    fr: ["1. Trouvez l'IP Wi-Fi de l'imprimante (Mainsail / Fluidd) — le port Moonraker par défaut est 7125.", "2. Cliquez sur 🔍 Scanner le Wi-Fi local ou saisissez l'IP ; la clé API est optionnelle en LAN.", "3. Optionnel : gardez /webcam/?action=snapshot pour AI Guard → 🔌 Tester la connexion."],
    cs: ["1. Zjistěte Wi-Fi IP tiskárny (Mainsail / Fluidd) — výchozí port Moonraker je 7125.", "2. Klikněte na 🔍 Skenovat lokální Wi-Fi nebo zadejte IP; API klíč je v domácí LAN volitelný.", "3. Volitelně ponechte /webcam/?action=snapshot pro AI Guard → 🔌 Otestovat připojení."],
  },
  prusalink: {
    en: ["1. On Prusa LCD open Settings → Network → PrusaLink and copy the IP & API Key (or Digest Password).", "2. Paste IP (port 80) and API Key / Password below — SpoolPilot auto-detects both X-Api-Key and HTTP Digest!", "3. Click 🔌 Test Connection → + Add & Activate Printer."],
    pl: ["1. Na ekranie Prusa otwórz Ustawienia → Sieć → PrusaLink i spisz IP oraz Klucz API (lub hasło Digest).", "2. Wpisz IP (port 80) oraz Klucz API / Hasło — SpoolPilot automatycznie obsługuje X-Api-Key i HTTP Digest!", "3. Kliknij 🔌 Testuj połączenie → + Dodaj i aktywuj drukarkę."],
    de: ["1. Am Prusa-Display: Einstellungen → Netzwerk → PrusaLink öffnen und IP + API-Key (oder Passwort) kopieren.", "2. IP (Port 80) & API-Key eingeben — SpoolPilot unterstützt X-Api-Key und HTTP Digest automatisch!", "3. 🔌 Verbindung testen → + Drucker hinzufügen & aktivieren."],
    es: ["1. En el LCD de Prusa: Ajustes → Red → PrusaLink y copia la IP y Clave API (o contraseña Digest).", "2. Introduce IP (puerto 80) y Clave API — SpoolPilot soporta X-Api-Key y HTTP Digest automáticamente.", "3. Pulsa 🔌 Probar conexión → + Añadir y activar impresora."],
    fr: ["1. Sur l'écran Prusa : Réglages → Réseau → PrusaLink, copiez l'IP et la Clé API (ou mot de passe Digest).", "2. Saisissez IP (port 80) et Clé API — SpoolPilot gère X-Api-Key et HTTP Digest automatiquement !", "3. Cliquez sur 🔌 Tester la connexion → + Ajouter et activer."],
    cs: ["1. Na displeji Prusa: Nastavení → Síť → PrusaLink — opište IP a API klíč (nebo heslo Digest).", "2. Zadejte IP (port 80) a API klíč — SpoolPilot podporuje X-Api-Key i HTTP Digest automaticky!", "3. Klikněte na 🔌 Otestovat připojení → + Přidat a aktivovat."],
  },
  octoprint: {
    en: ["1. Open OctoPrint Web UI → Settings (wrench) → API → copy your Global or Application Key.", "2. Enter OctoPrint IP (port 80 for OctoPi, or 5000 for direct OctoPrint) and paste the API Key.", "3. Keep /webcam/?action=snapshot for AI Spaghetti Guard → click 🔌 Test Connection."],
    pl: ["1. Otwórz OctoPrint → Ustawienia (klucz) → API → skopiuj Global lub Application Key.", "2. Wpisz IP OctoPrint (port 80 dla OctoPi lub 5000 dla bezpośredniego OctoPrint) i wklej klucz API.", "3. Zostaw /webcam/?action=snapshot dla AI Spaghetti Guard → kliknij 🔌 Testuj połączenie."],
    de: ["1. OctoPrint Web-UI → Einstellungen → API → Global- oder Application-Key kopieren.", "2. IP (Port 80 für OctoPi oder 5000 direkt) und API-Key eingeben.", "3. /webcam/?action=snapshot für AI Spaghetti Guard behalten → 🔌 Verbindung testen."],
    es: ["1. Abre OctoPrint → Ajustes → API → copia tu clave Global o de Aplicación.", "2. Introduce la IP (puerto 80 en OctoPi o 5000 directo) y pega la clave API.", "3. Mantén /webcam/?action=snapshot para AI Guard → pulsa 🔌 Probar conexión."],
    fr: ["1. Ouvrez OctoPrint → Paramètres → API → copiez votre clé Globale ou d'Application.", "2. Saisissez l'IP (port 80 sur OctoPi ou 5000 direct) et collez la clé API.", "3. Gardez /webcam/?action=snapshot pour AI Guard → cliquez sur 🔌 Tester la connexion."],
    cs: ["1. Otevřete OctoPrint → Nastavení → API → zkopírujte Global nebo Application Key.", "2. Zadejte IP (port 80 pro OctoPi nebo 5000 přímo) a vložte API klíč.", "3. Ponechte /webcam/?action=snapshot pro AI Guard → klikněte na 🔌 Otestovat připojení."],
  },
};

function renderWizardSetupGuide(drvRaw) {
  const box = $("#wiz-setup-guide");
  if (!box) return;
  const drv = String(drvRaw || $("#add-pr-driver")?.value || "bambu").toLowerCase();
  const lang = typeof window.getCurrentLang === "function" ? window.getCurrentLang() : "en";
  const byDrv = WIZ_SETUP_GUIDES[drv] || WIZ_SETUP_GUIDES.bambu;
  const steps = byDrv[lang] || byDrv.en;
  const titleMap = {
    en: "📖 3-Step Setup Guide",
    pl: "📖 Instrukcja konfiguracji (3 kroki)",
    de: "📖 3-Schritte-Anleitung",
    es: "📖 Guía rápida en 3 pasos",
    fr: "📖 Guide rapide en 3 étapes",
    cs: "📖 Rychlý průvodce (3 kroky)",
  };
  const scanBtnMap = {
    en: "🔍 Auto-Scan Local Wi-Fi",
    pl: "🔍 Auto-Skanuj lokalne Wi-Fi",
    de: "🔍 Lokales WLAN scannen",
    es: "🔍 Escanear Wi-Fi local",
    fr: "🔍 Scanner le Wi-Fi local",
    cs: "🔍 Skenovat lokální Wi-Fi",
  };
  if ($("#btn-auto-scan-lan") && !$("#btn-auto-scan-lan").disabled) {
    $("#btn-auto-scan-lan").textContent = scanBtnMap[lang] || scanBtnMap.en;
  }
  const drvLabel = drv === "bambu" ? "Bambu Lab" : drv === "moonraker" ? "Klipper / Moonraker" : drv === "prusalink" ? "PrusaLink" : "OctoPrint";
  box.innerHTML = `<div style="font-weight:700;margin-bottom:4px;color:#7dd3fc">${esc(titleMap[lang] || titleMap.en)} — ${esc(drvLabel)}</div>`
    + steps.map((s) => `<div style="margin-top:2px;color:var(--text-muted)">${esc(s)}</div>`).join("");
}

window._lastDiscoveredPrinters = [];

window.applyDiscoveredPrinter = (idx) => {
  const p = (window._lastDiscoveredPrinters || [])[Number(idx)];
  if (!p) return;
  const drv = String(p.driver_type || "bambu").toLowerCase();
  if ($("#add-pr-driver")) $("#add-pr-driver").value = drv;
  toggleWizardDriverFields(drv);
  if (p.preset_id && $("#add-pr-preset")) {
    const opt = Array.from($("#add-pr-preset").options).find((o) => o.value === p.preset_id);
    if (opt) $("#add-pr-preset").value = p.preset_id;
  }
  if ($("#add-pr-name")) {
    $("#add-pr-name").value = p.name || p.model || "3D Printer";
    $("#add-pr-name").dataset.userEdited = "1";
  }
  if ($("#add-pr-ip")) $("#add-pr-ip").value = p.ip_address || "";
  if ($("#add-pr-port")) {
    $("#add-pr-port").value = String(p.port || (drv === "bambu" ? 8883 : drv === "moonraker" ? 7125 : 80));
    $("#add-pr-port").dataset.userEdited = "1";
  }
  if ($("#add-pr-serial") && p.serial_number) $("#add-pr-serial").value = p.serial_number;
  if ($("#add-pr-camera-url") && p.camera_url) $("#add-pr-camera-url").value = p.camera_url;
  if ($("#add-pr-bed-x") && p.bed_x) $("#add-pr-bed-x").value = String(p.bed_x);
  if ($("#add-pr-bed-y") && p.bed_y) $("#add-pr-bed-y").value = String(p.bed_y);
  if ($("#add-pr-bed-z") && p.bed_z) $("#add-pr-bed-z").value = String(p.bed_z);
  if ($("#add-pr-watts") && p.avg_watts) $("#add-pr-watts").value = String(p.avg_watts);
  if (drv === "bambu" && $("#add-pr-model") && p.model) {
    const mOpt = Array.from($("#add-pr-model").options).find((o) => o.value === p.model);
    if (mOpt) $("#add-pr-model").value = p.model;
  }
  toast(isPlLang() ? `✅ Wypełniono dane: ${p.name} (${p.ip_address})` : `✅ Autofilled: ${p.name} (${p.ip_address})`);
};

window.runLanPrinterAutoDiscovery = async (customTargets = null) => {
  const btn = $("#btn-auto-scan-lan");
  const box = $("#wiz-discovery-results");
  const pl = isPlLang();
  if (btn) {
    btn.disabled = true;
    btn.textContent = pl ? "⏳ Skanowanie Wi-Fi (~2-3 s)…" : "⏳ Scanning local Wi-Fi (~2-3 s)…";
  }
  if (box) {
    box.classList.remove("hidden");
    box.innerHTML = `<div class="muted-line">${pl ? "🔍 Szukam drukarek Bambu Lab, Klipper/Moonraker, PrusaLink i OctoPrint w sieci lokalnej…" : "🔍 Scanning for Bambu Lab, Klipper/Moonraker, PrusaLink & OctoPrint on local subnet…"}</div>`;
  }
  try {
    const payload = customTargets ? { timeout_sec: 2.5, custom_targets: customTargets } : { timeout_sec: 2.8 };
    const res = await api("/api/printers/discover", { method: "POST", body: JSON.stringify(payload) });
    const items = Array.isArray(res.printers) ? res.printers : [];
    window._lastDiscoveredPrinters = items;
    if (!items.length) {
      if (box) {
        box.innerHTML = `<div class="muted-line">${pl ? `Nie znaleziono drukarek w podsieci ${esc(res.subnet || "")} (${res.elapsed_sec || 0}s). Upewnij się, że drukarka jest włączona w tej samej sieci Wi-Fi lub wpisz jej IP ręcznie poniżej.` : `No printers found on ${esc(res.subnet || "LAN")} (${res.elapsed_sec || 0}s). Ensure your printer is powered on in the same Wi-Fi network or enter its IP manually below.`}</div>`;
      }
      return res;
    }
    if (box) {
      box.innerHTML = items
        .map(
          (p, i) => `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:7px 10px;border:1px solid rgba(0,174,66,0.45);border-radius:10px;background:rgba(0,174,66,0.08)">
            <div style="min-width:0">
              <strong>${esc(p.name || p.model)}</strong>
              <span class="slot-tag rfid" style="margin-left:6px">${esc(p.badge || p.driver_type)}</span>
              <div class="muted-line" style="font-size:0.75rem">${esc(p.ip_address)}:${Number(p.port || 80)} • ${esc(p.details || "")}</div>
            </div>
            <button type="button" class="btn btn-primary btn-sm wiz-use-discovered-btn" data-disc-idx="${i}" onclick="applyDiscoveredPrinter(${i})">${pl ? "Użyj tej drukarki" : "Use this printer"}</button>
          </div>`
        )
        .join("");
    }
    return res;
  } catch (err) {
    if (box) box.innerHTML = `<div class="muted-line" style="color:#fca5a5">❌ ${esc(err.message)}</div>`;
    return { ok: false, printers: [] };
  } finally {
    if (btn) {
      btn.disabled = false;
      renderWizardSetupGuide();
    }
  }
};

function toggleWizardDriverFields(drvRaw, preservePort = false) {
  const drv = String(drvRaw || "bambu").toLowerCase();
  const isBambu = drv === "bambu";
  $("#wiz-bambu-fields")?.classList.toggle("hidden", !isBambu);
  $("#wiz-rest-fields")?.classList.toggle("hidden", isBambu);
  const portInp = $("#add-pr-port");
  if (!preservePort && portInp && !portInp.dataset.userEdited) {
    portInp.value = drv === "bambu" ? "8883" : drv === "moonraker" ? "7125" : drv === "octoprint" ? "5000" : "80";
  }
  renderWizardSetupGuide(drv);
}

function toggleEditPrinterDriverFields(drvRaw) {
  const drv = String(drvRaw || "bambu").toLowerCase();
  const isBambu = drv === "bambu";
  state._isBambuPrinter = isBambu;
  $("#bambu-pr-fields")?.classList.toggle("hidden", !isBambu);
  $("#rest-pr-fields")?.classList.toggle("hidden", isBambu);
  syncBambuCloudCardVisibility();
  $("#btn-sync-cloud-printers")?.classList.toggle("hidden", !isBambu);
}

function initPrinterPresetsUI() {
  const presets = state.hardwarePresets || [];
  if (!presets.length) return;
  const pillsBox = $("#wiz-brand-pills");
  const sel = $("#add-pr-preset");
  if (!sel) return;

  const brands = ["all", ...Array.from(new Set(presets.map((p) => p.brand).filter(Boolean)))];
  if (pillsBox) {
    pillsBox.innerHTML = brands
      .map((b) => {
        const lbl = b === "all" ? (isPlLang() ? "Wszystkie marki" : "All Brands") : b;
        return `<button type="button" class="chip-btn ${state.wizBrandFilter === b ? "active" : ""}" onclick='setWizardBrandFilter(${jsArg(b)})'>${esc(lbl)}</button>`;
      })
      .join("");
  }

  const prevVal = sel.value;
  const filtered = state.wizBrandFilter === "all" ? presets : presets.filter((p) => p.brand === state.wizBrandFilter);
  const grouped = new Map();
  filtered.forEach((p) => {
    const grp = p.brand || "Other";
    if (!grouped.has(grp)) grouped.set(grp, []);
    grouped.get(grp).push(p);
  });

  sel.innerHTML = Array.from(grouped.entries())
    .map(([brand, arr]) => {
      const opts = arr
        .map(
          (p) =>
            `<option value="${esc(p.id)}">${esc(p.name)} (${p.bed_x}×${p.bed_y}×${p.bed_z}mm • ${p.driver_type === "bambu" ? "Verified" : "Beta"})</option>`
        )
        .join("");
      return `<optgroup label="${esc(brand)}">${opts}</optgroup>`;
    })
    .join("");

  if (prevVal && [...sel.options].some((o) => o.value === prevVal)) {
    sel.value = prevVal;
  } else if (sel.options.length && !sel.dataset.initialized) {
    sel.dataset.initialized = "1";
    applyWizardPreset(sel.value);
  }
}

window.setWizardBrandFilter = (brand) => {
  state.wizBrandFilter = brand || "all";
  initPrinterPresetsUI();
  const sel = $("#add-pr-preset");
  if (sel && sel.value) applyWizardPreset(sel.value);
};

function applyWizardPreset(presetId) {
  const p = (state.hardwarePresets || []).find((x) => x.id === presetId);
  if (!p) return;
  const drv = String(p.driver_type || "bambu").toLowerCase();
  if ($("#add-pr-driver")) $("#add-pr-driver").value = drv;
  if ($("#add-pr-port")) {
    $("#add-pr-port").dataset.userEdited = "";
    $("#add-pr-port").value = String(p.default_port || (drv === "bambu" ? 8883 : drv === "moonraker" ? 7125 : 80));
  }
  if ($("#add-pr-bed-x")) $("#add-pr-bed-x").value = String(p.bed_x || 220);
  if ($("#add-pr-bed-y")) $("#add-pr-bed-y").value = String(p.bed_y || 220);
  if ($("#add-pr-bed-z")) $("#add-pr-bed-z").value = String(p.bed_z || 250);
  if ($("#add-pr-watts")) $("#add-pr-watts").value = String(p.avg_watts || 110);
  if ($("#add-pr-camera-url") && !$("#add-pr-camera-url").value) {
    $("#add-pr-camera-url").placeholder = p.default_camera_path ? `http://<IP>${p.default_camera_path}` : "http://192.168.1.50/webcam/?action=snapshot";
  }
  if ($("#add-pr-name") && !$("#add-pr-name").dataset.userEdited) {
    $("#add-pr-name").value = p.name || "";
  }
  if (drv === "bambu" && $("#add-pr-model")) {
    const mod = normalizeModelName(p.model_code || p.name);
    if (PRINTER_MODEL_SPECS[mod]) $("#add-pr-model").value = mod;
    if ($("#add-pr-ams-type")) $("#add-pr-ams-type").value = p.default_ams || PRINTER_MODEL_SPECS[mod]?.default_ams || "ams_lite";
    if ($("#add-pr-ams-count")) $("#add-pr-ams-count").value = (p.default_ams || "ams_lite") === "none" ? "0" : "1";
  }
  toggleWizardDriverFields(drv, true);
}

async function runPrinterConnectionTest(payload, resultBoxId) {
  const box = document.getElementById(resultBoxId);
  const pl = isPlLang();
  if (box) {
    box.className = "conn-test-box";
    box.classList.remove("hidden");
    box.textContent = pl ? "⏳ Testowanie połączenia z drukarką…" : "⏳ Testing live connection to printer…";
  }
  try {
    const res = await api("/api/printers/test-connection", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (box) {
      box.className = `conn-test-box ${res.ok ? "ok" : "err"}`;
      const extra = res.firmware ? ` • FW: ${res.firmware}` : "";
      box.textContent = res.ok
        ? `✅ ${res.message || "Connected"}${extra}`
        : `❌ ${res.message || res.error || (pl ? "Brak odpowiedzi z drukarki" : "Printer unreachable")}`;
    }
    return res;
  } catch (err) {
    if (box) {
      box.className = "conn-test-box err";
      box.textContent = `❌ ${err.message}`;
    }
    return { ok: false, message: err.message };
  }
}

function applyWorkshopAppearance(s) {
  if (!s) return;
  const theme = String(s.ui_theme || localStorage.getItem("sp_ui_theme") || "dark").toLowerCase();
  const density = String(s.ui_density || localStorage.getItem("sp_ui_density") || "comfortable").toLowerCase();
  const expMode = String(s.ui_experience_mode || localStorage.getItem("sp_ui_exp_mode") || "clean").toLowerCase();
  const tUnit = String(s.temp_unit || localStorage.getItem("sp_temp_unit") || "C").toUpperCase();
  const cleanTheme = ["dark", "oled", "light"].includes(theme) ? theme : "dark";
  const cleanDensity = ["comfortable", "compact"].includes(density) ? density : "comfortable";
  const cleanExp = expMode === "expert" ? "expert" : "clean";
  const cleanUnit = tUnit === "F" ? "F" : "C";
  document.documentElement.dataset.theme = cleanTheme;
  document.documentElement.dataset.density = cleanDensity;
  document.documentElement.dataset.uiMode = cleanExp;
  document.body.classList.toggle("ui-mode-clean", cleanExp === "clean");
  const modeBtn = document.getElementById("btn-pc-ui-mode-toggle");
  if (modeBtn) {
    const pl = typeof isPlLang === "function" && isPlLang();
    modeBtn.textContent = cleanExp === "clean"
      ? (pl ? "✨ Tryb: Czysty" : "✨ Mode: Clean")
      : (pl ? "🛠️ Tryb: Ekspert" : "🛠️ Mode: Expert");
  }
  const modeSel = document.getElementById("sel-ui-experience-mode");
  if (modeSel && modeSel.value !== cleanExp) modeSel.value = cleanExp;
  const thQuick = document.getElementById("sel-settings-theme-quick");
  if (thQuick && thQuick.value !== cleanTheme) thQuick.value = cleanTheme;
  document.querySelectorAll(".temp-unit-lbl").forEach((el) => {
    el.textContent = cleanUnit === "F" ? "°F" : "°C";
  });
  try {
    localStorage.setItem("sp_ui_theme", cleanTheme);
    localStorage.setItem("sp_ui_density", cleanDensity);
    localStorage.setItem("sp_ui_exp_mode", cleanExp);
    localStorage.setItem("sp_temp_unit", cleanUnit);
  } catch (err) {
    console.debug("Failed to persist appearance settings to localStorage:", err);
  }
}

window.setPcUiExperienceMode = async (mode) => {
  const clean = String(mode || "clean").toLowerCase() === "expert" ? "expert" : "clean";
  applyWorkshopAppearance({ ...(state.dashboard?.settings || {}), ui_experience_mode: clean });
  try {
    await api("/api/settings", { method: "PATCH", body: JSON.stringify({ ui_experience_mode: clean }) });
    if (state.dashboard?.settings) state.dashboard.settings.ui_experience_mode = clean;
    toast(isPlLang()
      ? (clean === "clean" ? "✨ Włączono Tryb Czysty (Codzienny)" : "🛠️ Włączono Tryb Ekspert (Wszystkie narzędzia)")
      : (clean === "clean" ? "✨ Clean Mode enabled (Everyday)" : "🛠️ Expert Mode enabled (All tools)"));
  } catch (err) {
    console.warn("Failed to save ui_experience_mode:", err);
  }
};

window.togglePcUiExperienceMode = () => {
  const cur = document.documentElement.dataset.uiMode || "clean";
  window.setPcUiExperienceMode(cur === "clean" ? "expert" : "clean");
};

window.quickSetPcTheme = async (theme) => {
  const clean = ["dark", "oled", "light"].includes(String(theme || "").toLowerCase()) ? String(theme).toLowerCase() : "dark";
  if ($("#sel-ui-theme")) $("#sel-ui-theme").value = clean;
  applyWorkshopAppearance({ ...(state.dashboard?.settings || {}), ui_theme: clean });
  try {
    await api("/api/settings", { method: "PATCH", body: JSON.stringify({ ui_theme: clean }) });
    if (state.dashboard?.settings) state.dashboard.settings.ui_theme = clean;
  } catch (err) {
    console.warn("Failed to save ui_theme:", err);
  }
};

window.quickSetPcLang = (lang) => {
  const sel = document.getElementById("sel-lang");
  if (sel) {
    sel.value = lang;
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  } else if (typeof window.applyLanguage === "function") {
    window.applyLanguage(lang, true, true);
  }
};

window.convTempNum = (tempC, digits = 0) => {
  const n = Number(tempC);
  if (!Number.isFinite(n)) return "—";
  const unit = String(state.dashboard?.settings?.temp_unit || localStorage.getItem("sp_temp_unit") || "C").toUpperCase();
  return unit === "F" ? ((n * 9) / 5 + 32).toFixed(digits) : n.toFixed(digits);
};

window.fmtTemp = (tempC, digits = 0) => {
  const n = Number(tempC);
  if (!Number.isFinite(n)) return "—";
  const unit = String(state.dashboard?.settings?.temp_unit || localStorage.getItem("sp_temp_unit") || "C").toUpperCase();
  if (unit === "F") return `${((n * 9) / 5 + 32).toFixed(digits)}°F`;
  return `${n.toFixed(digits)}°C`;
};

document.addEventListener("DOMContentLoaded", () => {
  applyWorkshopAppearance({});
  // Instant 0ms language initialization (English default for fresh installs without clobbering server language!)
  if (typeof window.applyLanguage === "function") {
    const savedLang = localStorage.getItem("bs_lang");
    window.applyLanguage(savedLang || "en", false, Boolean(savedLang));
  }
  if (typeof localizePcVirtualRfidHub === "function") localizePcVirtualRfidHub();

  populateSort28Selects();

  window.addEventListener("bs-lang-changed", () => {
    if (typeof localizePcVirtualRfidHub === "function") localizePcVirtualRfidHub();
    // 1. Advance monotonic language generation so ALL in-flight fetches from prior language are discarded
    state._langGen += 1;

    // 2. Clear any prior-language toasts before the new toast is shown
    const toastBox = $("#toast-container");
    if (toastBox) toastBox.innerHTML = "";

    // 3. Invalidate stale language-specific caches & loading locks
    state.dashHeroLoading = false;
    state.recLoading = false;
    // Stale fetches skip their finally-block once the generation changes, so release their buttons here.
    ["#btn-dash-refresh-recs", "#btn-rec-shuffle", "#btn-rec-load-more", "#btn-load-more-models"].forEach((sel) => {
      const b = $(sel);
      if (b) b.disabled = false;
    });
    const dashRefreshBtn = $("#btn-dash-refresh-recs");
    if (dashRefreshBtn) dashRefreshBtn.textContent = _t("dash_rec.shuffle_btn", "🔄 Shuffle Recommendations");
    state.dashHeroPicks = [];
    state.recData = null;
    state.recAllItems = [];
    state.recLanes = [];
    state.recSmartBlueprints = [];
    state.discoverData = null;
    if (state.dashboard) {
      state.dashboard.gamification = null;
      state.dashboard.recommendations_snapshot = null;
      state.dashboard.taste_profile = null;
    }
    const rouletteBox = $("#disc-roulette-box");
    if (rouletteBox) {
      rouletteBox.classList.add("hidden");
      rouletteBox.innerHTML = "";
    }

    // 4. Synchronous UI re-renders
    populateSort28Selects();
    applyGamificationVisibility(state.gamificationEnabled);
    renderWizardSetupGuide();
    if (window._lastDiscoverContests) renderLiveContestsStrip(window._lastDiscoverContests);
    if (state.dashboard) renderDashboard(state.dashboard);
    if (state.backupsOverview) renderBackupsOverviewData(state.backupsOverview);
    if (state.libraryItems?.length) renderLibraryGrid(state.libraryItems);
    if (typeof window._rerenderUpdaterUi === "function") window._rerenderUpdaterUi();
    renderPlateBasket();
    if (typeof window.renderStudioCheatSheets === "function") window.renderStudioCheatSheets();
    const qSpoolOpt0 = $("#sel-pc-q-spool option[value='']");
    if (qSpoolOpt0) qSpoolOpt0.textContent = isPlLang() ? "— Auto / Szpula (opcj.) —" : "— Auto / Spool (opt.) —";
    const calImpBtn = document.querySelector("#studio-calis-box button[onclick*='importBambuStudioCalibrations']");
    if (calImpBtn) {
      calImpBtn.textContent = isPlLang()
        ? "📥 Importuj Flow/PA K z Bambu Studio na szpule"
        : "📥 Import Flow/PA K from Bambu Studio to Spools";
    }

    // 4b. Re-render or clear dynamic Dry Modal DOM so zero stale-language nodes survive
    const dryModal = $("#modal-dry");
    if (dryModal) {
      const drySpoolId = Number($("#dry-spool-id")?.value || 0);
      if (!dryModal.classList.contains("hidden") && drySpoolId > 0) {
        window.openDryModal(drySpoolId);
      } else {
        const dryHint = $("#dry-recommendation-hint");
        if (dryHint) dryHint.innerHTML = "";
        const dryLogs = $("#dry-logs-list");
        if (dryLogs) dryLogs.innerHTML = "";
        const dryCnt = $("#dry-active-countdown");
        if (dryCnt) {
          dryCnt.textContent = "";
          dryCnt.removeAttribute("data-dryer-until");
        }
        const dryTitle = $("#dry-modal-title");
        if (dryTitle) dryTitle.textContent = isPlLang() ? "Suszenie" : "Drying";
      }
    }

    // 5. Re-fetch dashboard, discovery (with trending grid refresh!), and recommendations in the new language
    loadDashboard();
    state._everLoaded = state._everLoaded || {};
    state._everLoaded.discover = Boolean(
      state._everLoaded.discover ||
      state.activeTab === "models" ||
      $("#disc-depts-bar")?.children.length ||
      $("#disc-categories-bar")?.children.length ||
      $("#disc-ideas-grid")?.children.length ||
      $("#models-results-grid")?.children.length ||
      $("#disc-cat-desc")?.textContent?.trim() ||
      $("#rpg-league-badge")?.textContent?.trim()
    );
    const hadDiscoverDom = state._everLoaded.discover;
    state._everLoaded.recs = Boolean(
      state._everLoaded.recs ||
      state.activeTab === "models" ||
      $("#rec-models-grid")?.children.length ||
      $("#rec-lanes-bar")?.children.length ||
      $("#rec-taste-summary")?.children.length
    );
    const hadRecsDom = state._everLoaded.recs;
    // Synchronously clear Discover Hub, Recommendations & RPG DOM before any async re-fetch so zero stale nodes survive
    [
      "#disc-depts-bar",
      "#disc-categories-bar",
      "#disc-ideas-grid",
      "#disc-low-spool-tip",
      "#rpg-zero-waste-banner",
      "#rpg-weekly-boss-banner",
      "#rpg-near-grid",
      "#rpg-tree-filter-bar",
      "#rpg-skill-trees-grid",
      "#rpg-ch-cats-bar",
      "#disc-challenges-grid",
      "#rpg-ranks-ladder-grid",
      "#rpg-seasonal-badges-grid",
      "#dash-rpg-taste-strip",
      "#rec-taste-summary",
      "#rec-themes-pills",
      "#rec-shown-counter",
      "#rec-lanes-bar",
      "#rec-active-lane-banner",
      "#rec-models-grid",
      "#models-search-telemetry",
    ].forEach((sel) => {
      const el = $(sel);
      if (el) el.innerHTML = "";
    });
    [
      "#disc-rank-title",
      "#rpg-league-badge",
      "#rpg-streak-badge",
      "#rpg-week-badge",
      "#rpg-trees-badge",
      "#disc-ch-badge",
      "#disc-kg-badge",
      "#disc-xp-text",
      "#disc-cat-desc",
      "#btn-rec-load-more",
      "#models-results-count",
    ].forEach((sel) => {
      const el = $(sel);
      if (el) el.textContent = "";
    });
    $("#rec-pagination-wrap")?.classList.add("hidden");
    $("#models-search-telemetry")?.classList.add("hidden");
    if (!state.hasRunCustomSearch) {
      const mGrid = $("#models-results-grid");
      if (mGrid) mGrid.innerHTML = "";
    }
    if (hadDiscoverDom) {
      loadDiscoverHub(state.activeDiscoverCat || "hot", !state.hasRunCustomSearch);
    }
    state.recLoading = false;
    if (hadRecsDom) {
      loadPersonalizedRecommendations(1, false);
    }
    const hadHeroDom = Boolean(
      state.dashHeroLoadedOnce || $("#dash-hero-picks-grid")?.children.length
    );
    const heroGrid = $("#dash-hero-picks-grid");
    if (heroGrid) heroGrid.innerHTML = "";
    if (hadHeroDom) {
      fetchDashboardLiveHeroPicks(false);
    }
    if (state.hasRunCustomSearch && state.modelSearchItems?.length && $("#sel-model-platform")?.value !== "bookmarks") {
      renderModelSearchCards(state.modelSearchItems, "—");
    } else if ($("#sel-model-platform")?.value === "bookmarks") {
      loadModelBookmarks(true);
    }

    // 6. Synchronously clear & re-fetch ANY previously-populated background tabs (NOT only state.activeTab!)
    state._everLoaded.prints = Boolean(
      state._everLoaded.prints ||
      state.activeTab === "prints" ||
      $("#prints-list")?.children.length ||
      $("#prints-waste-strip")?.children.length
    );
    const hadPrintsDom = state._everLoaded.prints;
    state._everLoaded.maint = Boolean(
      state._everLoaded.maint ||
      state.activeTab === "maintenance" ||
      $("#maint-items-grid")?.children.length ||
      $("#roi-summary-line")?.textContent?.trim() ||
      $("#client-orders-list")?.children.length ||
      $("#analytics-waste-strip")?.children.length ||
      $("#analytics-kpi-grid")?.children.length ||
      $("#analytics-restock-planner-card")?.children.length
    );
    const hadMaintDom = state._everLoaded.maint;
    state._everLoaded.studio = Boolean(
      state._everLoaded.studio ||
      state.activeTab === "studio" ||
      $("#studio-projects-grid")?.children.length ||
      $("#studio-presets-line")?.textContent?.trim() ||
      $("#print-queue-list")?.children.length
    );
    const hadStudioDom = state._everLoaded.studio;
    state._everLoaded.drying = Boolean(
      state._everLoaded.drying ||
      (state.activeTab === "spools" && state._spoolsSub === "drying") ||
      $("#pc-drying-hist-list")?.children.length
    );
    const hadPcDryingDom = state._everLoaded.drying;
    [
      "#prints-list",
      "#prints-waste-strip",
      "#maint-items-grid",
      "#maint-logs-list",
      "#roi-summary-line",
      "#client-orders-list",
      "#analytics-kpi-grid",
      "#analytics-outcomes-bar",
      "#analytics-mom-strip",
      "#analytics-restock-planner-card",
      "#analytics-waste-strip",
      "#analytics-shopping-list-card",
      "#chart-monthly-bars",
      "#analytics-top-colors-list",
      "#analytics-brands-box",
      "#analytics-heatmap-box",
      "#analytics-rhythm-box",
      "#analytics-records-box",
      "#analytics-inventory-health-box",
      "#pc-drying-hist-list",
      "#studio-projects-grid",
      "#print-queue-list",
    ].forEach((sel) => {
      const el = $(sel);
      if (el) el.innerHTML = "";
    });
    const plNow = isPlLang();
    if ($("#pc-an-hdr-title")) $("#pc-an-hdr-title").textContent = plNow ? "📊 Zaawansowane statystyki i planowanie zakupów szpul" : "📊 Advanced Analytics & Spool Restock Advisor";
    if ($("#pc-an-hdr-sub")) $("#pc-an-hdr-sub").textContent = plNow ? "Wydajność, koszty, rytm druku, najczęstsze kolory i prognoza kiedy oraz jakie szpule zamówić" : "Output, costs, printing rhythm, top colors & forecast of when and which spools to buy";
    if ($("#pc-an-colors-title")) $("#pc-an-colors-title").textContent = plNow ? "🎨 Najczęściej używane kolory i filamenty" : "🎨 Most Used Colors & Filaments";
    if ($("#pc-an-colors-sub")) $("#pc-an-colors-sub").textContent = plNow ? "Pełne nazwy (materiał + typ + kolor), gramy i koszt" : "Full names (material + subtype + color), grams & cost";
    if ($("#pc-an-rhythm-title")) $("#pc-an-rhythm-title").textContent = plNow ? "📅 Kiedy drukujesz, serie i rekordy" : "📅 Printing Rhythm, Streaks & Records";
    if ($("#pc-an-rhythm-sub")) $("#pc-an-rhythm-sub").textContent = plNow ? "Rozkład dni tygodnia, pory dnia, rekordy i kondycja magazynu" : "Weekday/time distribution, records & inventory health";
    const allPill = document.querySelector('#pc-analytics-period-pills [data-an-days="0"]');
    if (allPill) allPill.textContent = plNow ? "Wszystko" : "All";
    if ($("#pc-drying-hist-title")) $("#pc-drying-hist-title").textContent = plNow ? "🔥 Historia suszenia filamentów" : "🔥 Filament Drying History";
    if ($("#pc-drying-hist-sub")) $("#pc-drying-hist-sub").textContent = plNow ? "Wszystkie zapisane sesje suszenia z możliwością usunięcia" : "All recorded drying sessions with one-click delete";
    const dryAllOpt = document.querySelector('#pc-drying-spool-filter option[value=""]');
    if (dryAllOpt) dryAllOpt.textContent = plNow ? "Wszystkie szpule" : "All spools";
    if (state.shopping) {
      renderMyShoppingList();
    }
    const logsModalEl = $("#modal-logs");
    if (logsModalEl && !logsModalEl.classList.contains("hidden") && state._spoolLogsCtx) {
      if ($("#logs-modal-title")) $("#logs-modal-title").textContent = plNow ? "📊 Historia użycia filamentu" : "📊 Filament Usage History";
      renderSpoolLogsModalView();
    } else if ($("#logs-modal-body")) {
      $("#logs-modal-body").innerHTML = "";
    }
    [
      "#maint-total-hours-badge",
      "#analytics-summary-line",
      "#studio-presets-line",
    ].forEach((sel) => {
      const el = $(sel);
      if (el) el.textContent = "";
    });
    if (hadPrintsDom) {
      loadPrints();
    }
    if (hadMaintDom) {
      loadMaintenanceAndAnalytics();
    }
    if (hadStudioDom) {
      loadBambuStudioTab();
    }
    if (state.activeTab === "settings") {
      loadBackupsOverview();
    }
    if (hadPcDryingDom && typeof loadPcGlobalDryingHistory === "function") {
      loadPcGlobalDryingHistory();
    }
  });

  $("#sel-lang")?.addEventListener("change", (e) => {
    if (typeof window.applyLanguage === "function") {
      const code = window.applyLanguage(e.target.value, true);
      if (typeof window.localizePcVirtualRfidHub === "function") window.localizePcVirtualRfidHub();
      if (state.lastQuoteResult && typeof renderQuoteResultsBox === "function") {
        renderQuoteResultsBox(state.lastQuoteResult);
      }
      const meta = window.I18N_LANGS?.[code];
      toast(_t("toast.lang_changed", { lang: meta ? `${meta.flag} ${meta.name}` : code.toUpperCase() }));
    }
  });

  $("#sel-active-printer")?.addEventListener("change", (e) => {
    if (e.target.value === "add_new") {
      e.target.value = String(state.dashboard?.printer_config?.id || "");
      if (typeof initPrinterPresetsUI === "function") initPrinterPresetsUI();
      openModal("modal-add-printer");
      return;
    }
    const pid = Number(e.target.value);
    if (pid) window.activatePrinterById(pid);
  });

  $$(".nav-tab[data-tab]").forEach((btn) => btn.addEventListener("click", () => {
    if (btn.dataset.tab === "studio" && (state._studioSub === "queue" || state._studioSub === "gcode")) {
      state._studioSub = "library";
      window.setPcStudioSub("library");
    }
    window.switchTab(btn.dataset.tab);
  }));
  $$("[data-goto-tab]").forEach((btn) => btn.addEventListener("click", () => window.switchTab(btn.dataset.gotoTab)));
  $$("[data-close-modal]").forEach((btn) => btn.addEventListener("click", () => closeModal(btn.dataset.closeModal)));

  // --- Universal Live Omnibox 2.0 (PC Topbar + Ctrl+K + "/" fallback) ---
  // Searches 85+ app features/calculators/settings, 52 Cheat Sheet guides (incl. parameter rows),
  // 12 Print Doctor defects, G-code Studio presets/profiles/melodies, AND live user data:
  // active & archived spools (#ID, brand, color, EAN, Flow), print history, queue, orders, library & maintenance,
  // with Polish stemming, 75+ PL<->EN 3D synonym clusters, and Levenshtein <= 1 typo tolerance!
  const _normSearchStr = (s) =>
    String(s || "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/ł/g, "l");

  const _stemOmniTok = (tk) => {
    if (!tk || tk.length < 4) return tk;
    const sfxs = ["ami", "ach", "om", "ow", "em", "ie", "ego", "emu", "ych", "ymi", "aniu", "eniu", "anie", "enie", "owka", "owy", "owa", "owe", "ka", "ki", "ek", "y", "i", "a", "e", "u"];
    for (const sfx of sfxs) {
      if (tk.endsWith(sfx) && tk.length - sfx.length >= 3) return tk.slice(0, -sfx.length);
    }
    if (tk.endsWith("s") && tk.length >= 5) return tk.slice(0, -1);
    return tk;
  };

  const _OMNI_SYNONYM_GROUPS = [
    ["flow", "flow ratio", "przeplyw", "ekstruzja", "extrusion", "mnoznik", "kalibracja flow", "m221"],
    ["pa", "pa k", "k-factor", "kfactor", "pressure advance", "linear advance", "m900"],
    ["stringing", "nitkowanie", "nitki", "pajeczyna", "oozing", "retrakcja", "retraction"],
    ["warping", "odklejanie", "podwijanie", "rogi", "adhezja", "adhesion", "brim", "klej"],
    ["clog", "zator", "zatkana", "zatkany", "cold pull", "underextrusion", "brak ekstruzji"],
    ["elephant", "stopa slonia", "rozplaszczona"],
    ["pillowing", "dziury", "gorna warstwa", "top shell"],
    ["overhang", "overhangs", "nawisy", "mosty", "bridges", "podpory", "supports", "tree"],
    ["seam", "szew", "z-seam", "scarf", "blizna"],
    ["ringing", "ghosting", "vfa", "prazki", "wibracje", "input shaping", "rezonans"],
    ["layershift", "przesuniecie", "zgubione kroki", "belt", "paski"],
    ["delamination", "rozwarstwianie", "pekanie", "slabe warstwy"],
    ["dryer", "drying", "suszarka", "suszenie", "wilgoc", "mokry", "moisture", "wet", "desiccant", "silikagel"],
    ["spool", "spools", "szpula", "szpule", "rolka", "filament", "magazyn", "inwentarz", "inventory"],
    ["archive", "archiwum", "puste", "zuzyte", "usuniete", "kosz"],
    ["weigh", "waga", "zwaz", "zwazyc", "tara", "tare", "gramy"],
    ["queue", "kolejka", "planowanie", "rezerwacja", "zadania"],
    ["history", "historia", "wydruki", "prints", "ostatnie", " dziennik"],
    ["manual print", "reczny wydruk", "dodaj wydruk", "zewnetrzny wydruk"],
    ["quote", "pricing", "wycena", "kalkulator kosztow", "koszt", "cena", "marza", "zarobek"],
    ["orders", "zlecenia", "klienci", "faktura", "roi", "zwrot"],
    ["analytics", "statystyki", "wykresy", "raporty", "zuzycie", "prognoza", "heatmapa", "rekordy"],
    ["maintenance", "serwis", "konserwacja", "smarowanie", "oliwienie", "przeglad", "motogodziny", "ptfe"],
    ["camera", "kamera", "wideo", "stream", "podglad", "spaghetti", "blob", "ai guard", "straznik"],
    ["smart plug", "gniazdko", "shelly", "tasmota", "auto-off", "wylacz drukarke", "prad", "kwh", "taryfa"],
    ["sdcard", "microsd", "karta pamieci", "timelapse", "filmy", "nagrania", "ftps"],
    ["slicer", "bambu studio", "orcaslicer", "prusaslicer", "creality", "eksport profili", "synchronizacja"],
    ["gcode", "g-code", "modyfikator", "presety", "melodie", "m1006", "mario", "temp tower", "wieza temperatur", "duplikaty"],
    ["nozzle", "dysza", "hotend", "0.2", "0.4", "0.6", "0.8"],
    ["bed", "stol", "pei", "plyta", "textured", "smooth", "cool plate"],
    ["ams", "ams lite", "slot", "wielokolorowy", "multicolor", "poop", "purge", "odpad"],
    ["qr", "nfc", "barcode", "ean", "etykiety", "naklejki", "skaner"],
    ["phone", "android", "telefon", "aplikacja mobilna", "apk", "parowanie", "tailscale", "lan"],
    ["backup", "restore", "kopia", "kopia zapasowa", "przywroc", "csv", "aktualizacja", "update"],
    ["bolt", "insert", "sruby", "gwinty", "inserty", "m2", "m3", "m4", "m5", "m6"],
    ["volumetric", "mm3/s", "przeplyw maksymalny", "predkosc objetosciowa"],
  ];

  const _expandOmniTokenVariants = (tk) => {
    const out = new Set([tk]);
    const st = _stemOmniTok(tk);
    if (st && st.length >= 2) out.add(st);
    for (const grp of _OMNI_SYNONYM_GROUPS) {
      if (grp.some((term) => term === tk || (tk.length >= 3 && (term.startsWith(tk) || tk.startsWith(term))) || (st.length >= 3 && term.startsWith(st)))) {
        grp.forEach((term) => {
          out.add(term);
          term.split(/\s+/).forEach((w) => { if (w.length >= 2) out.add(w); });
        });
      }
    }
    return [...out];
  };

  const _damerauLev1 = (word, pat) => {
    if (Math.abs(word.length - pat.length) > 1) return false;
    let i = 0;
    let j = 0;
    let edits = 0;
    while (i < word.length && j < pat.length) {
      if (word[i] === pat[j]) {
        i++;
        j++;
      } else if (i + 1 < word.length && j + 1 < pat.length && word[i] === pat[j + 1] && word[i + 1] === pat[j]) {
        edits++;
        if (edits > 1) return false;
        i += 2;
        j += 2;
      } else {
        edits++;
        if (edits > 1) return false;
        if (word.length > pat.length) i++;
        else if (pat.length > word.length) j++;
        else {
          i++;
          j++;
        }
      }
    }
    if (i < word.length || j < pat.length) edits += (word.length - i) + (pat.length - j);
    return edits <= 1;
  };

  const _scoreOmniEntry = (it, tokens, rawNorm) => {
    const titleNorm = _normSearchStr(`${it.pl} ${it.en}`);
    const titleWords = titleNorm.split(/[^a-z0-9#.+-]+/).filter(Boolean);
    const subNorm = _normSearchStr(`${it.subPl || ""} ${it.subEn || ""}`);
    const hay = _normSearchStr(`${it.pl} ${it.en} ${it.subPl || ""} ${it.subEn || ""} ${it.catPl || ""} ${it.catEn || ""} ${it.kw || ""}`);
    const hayWords = hay.split(/[^a-z0-9#.+-]+/).filter(Boolean);

    let total = Number(it.boost || 0) + (it.isStatic ? 12 : 0);
    if (rawNorm.length >= 3 && titleNorm.includes(rawNorm)) total += 180;

    for (const rawTk of tokens) {
      const cleanIdTk = rawTk.startsWith("#") ? rawTk.slice(1) : rawTk;
      if (it.exactId && (rawTk === `#${it.exactId}` || (rawTk === String(it.exactId) && tokens.length === 1))) {
        total += 320;
        continue;
      }
      const variants = _expandOmniTokenVariants(cleanIdTk || rawTk);
      let bestTkScore = -1;
      for (const v of variants) {
        const isOrig = v === rawTk || v === cleanIdTk;
        const wMult = isOrig ? 1.0 : 0.78;
        if (titleNorm.startsWith(v) || titleNorm.includes(" " + v) || titleNorm.includes("#" + v)) {
          bestTkScore = Math.max(bestTkScore, 150 * wMult);
        } else if (titleNorm.includes(v)) {
          bestTkScore = Math.max(bestTkScore, 105 * wMult);
        } else if (subNorm && (subNorm.includes(" " + v) || subNorm.startsWith(v) || subNorm.includes(v))) {
          bestTkScore = Math.max(bestTkScore, 80 * wMult);
        } else if (hay.includes(v)) {
          bestTkScore = Math.max(bestTkScore, 45 * wMult);
        }
      }
      // Typo-tolerant fallback (Damerau-Levenshtein <= 1 incl. adjacent transpositions on words of length >= 4)
      if (bestTkScore < 0 && rawTk.length >= 4) {
        const titleFuzzy = titleWords.some(
          (tw) => tw.length >= 4 && (_damerauLev1(tw, rawTk) || (tw.length > rawTk.length && _damerauLev1(tw.slice(0, rawTk.length), rawTk)))
        );
        if (titleFuzzy) {
          bestTkScore = 92;
        } else {
          const hayFuzzy = hayWords.some(
            (hw) => hw.length >= 4 && (_damerauLev1(hw, rawTk) || (hw.length > rawTk.length && _damerauLev1(hw.slice(0, rawTk.length), rawTk)))
          );
          if (hayFuzzy) bestTkScore = 24;
        }
      }
      if (bestTkScore < 0) return -1;
      total += bestTkScore;
    }
    return total;
  };

  const _pulseTargetCard = (sel) => {
    setTimeout(() => {
      const el = typeof sel === "string" ? document.querySelector(sel) : sel;
      if (!el) return;
      el.scrollIntoView({ behavior: "smooth", block: "start" });
      el.classList.add("feature-jump-highlight");
      setTimeout(() => el.classList.remove("feature-jump-highlight"), 1600);
    }, 120);
  };

  const _openGcodeStudioView = (subView, presetQuery = "") => {
    window.switchTab("studio");
    window.setPcStudioSub("gcode");
    setTimeout(() => {
      if (typeof window.gsSetSubView === "function") window.gsSetSubView(subView);
      if (presetQuery) {
        setTimeout(() => {
          const gsInp = document.querySelector("#gs-preset-search, #gcode-studio-root input[type='search'], #gcode-studio-root input[placeholder*='Szukaj'], #gcode-studio-root input[placeholder*='Search']");
          if (gsInp) {
            gsInp.value = presetQuery;
            gsInp.dispatchEvent(new Event("input", { bubbles: true }));
          }
        }, 120);
      }
    }, 160);
  };

  const _openCalcBoxPc = (focusSel) => {
    window.switchTab("studio");
    window.setPcStudioSub("cheatsheets");
    setTimeout(() => {
      window.toggleStudioGuideCalcs(true);
      if (focusSel) {
        setTimeout(() => {
          const el = document.querySelector(focusSel);
          if (el) {
            el.scrollIntoView({ behavior: "smooth", block: "center" });
            el.focus?.();
          }
        }, 90);
      }
    }, 80);
  };

  const PC_FEATURE_DIRECTORY = [
    { id: "print_queue", ico: "📋", en: "Print Queue & Spool Reservation", pl: "Kolejka wydruków i rezerwacja gramów", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "queue kolejka wydrukow planowanie zadania rezerwacja auto-off", run: () => { window.jumpToPcQueue(); _pulseTargetCard("#card-print-queue"); } },
    { id: "dashboard", ico: "📡", en: "Live Dashboard & Printer Telemetry", pl: "Pulpit i Telemetria drukarki na żywo", catEn: "Workshop", catPl: "Warsztat", kw: "dashboard pulpit live status temperatura dysza stol postep online predkosc swiatlo", run: () => window.switchTab("dashboard") },
    { id: "ams_slots", ico: "🎛️", en: "AMS Slots & External Spool Assignment", pl: "Sloty AMS i przypisanie szpuli zewnętrznej", catEn: "Workshop", catPl: "Warsztat", kw: "ams lite slot a1 a2 a3 a4 external zewnetrzna wilgotnosc uchwyt", run: () => { window.switchTab("dashboard"); _pulseTargetCard("#slots-container"); } },
    { id: "live_camera", ico: "📷", en: "Live Printer Camera Preview", pl: "Podgląd kamery drukarki na żywo", catEn: "Workshop", catPl: "Warsztat", kw: "camera kamera podglad wideo live stream klatka mjpeg", run: () => { window.switchTab("dashboard"); _pulseTargetCard("#ai-guard-card"); } },
    { id: "ai_guard_dash", ico: "🛡️", en: "AI Spaghetti & Blob Guard Monitor", pl: "Strażnik AI Spaghetti i Bloba", catEn: "AI Guard", catPl: "Strażnik AI", kw: "ai spaghetti blob guard straznik detekcja pauza gemini wizja", run: () => { window.switchTab("dashboard"); _pulseTargetCard("#ai-guard-card"); } },
    { id: "spools_inv", ico: "🧵", en: "Filament Spools Inventory", pl: "Magazyn szpul filamentu", catEn: "Spools", catPl: "Szpule", kw: "spools szpule magazyn filament pla petg tpu abs asa pa pc kolor waga inwentarz", run: () => { window.switchTab("spools"); window.setPcSpoolsSub("inventory"); } },
    { id: "spool_add", ico: "➕", en: "Add New Filament Spool", pl: "Dodaj nową szpulę filamentu", catEn: "Spools", catPl: "Szpule", kw: "add new spool dodaj nowa szpula filament rolka ean", run: () => openNewSpoolModal() },
    { id: "spools_archive", ico: "🗄️", en: "Archived / Empty Spools & Permanent Delete", pl: "Archiwum pustych szpul (przywróć lub usuń trwale)", catEn: "Spools", catPl: "Szpule", kw: "archive archiwum puste zuzyte szpule usun trwale wyczysc przywroc", run: () => { window.switchTab("spools"); window.setPcSpoolsSub("inventory"); setTimeout(() => { $("#spools-toolbar [data-spool-filter='archived']")?.click(); _pulseTargetCard("#spools-grid"); }, 100); } },
    { id: "shopping_list", ico: "🛒", en: "Filament Shopping List & Restock", pl: "Lista zakupów filamentów i braki", catEn: "Spools", catPl: "Szpule", kw: "shopping list lista zakupow zamow dokup brakujace to-stock", run: () => { window.switchTab("spools"); window.setPcSpoolsSub("shopping"); } },
    { id: "drying_hist", ico: "🔥", en: "Filament Dryer & Drying History", pl: "Suszarka i historia suszenia filamentów", catEn: "Spools", catPl: "Szpule", kw: "dryer drying suszarka suszenie wilgoc historia temperatura wyczysc", run: () => { window.switchTab("spools"); window.setPcSpoolsSub("drying"); } },
    { id: "qr_labels_sheet", ico: "🏷️", en: "Printable QR & NFC Spool Labels Sheet", pl: "Arkusz etykiet QR i NFC na szpule do druku", catEn: "Spools", catPl: "Szpule", kw: "qr nfc labels etykiety naklejki druk kod a4", run: () => window.open("/spools/labels", "_blank") },
    { id: "spoolman_imp", ico: "📥", en: "Import Spools from Spoolman", pl: "Import szpul z bazy Spoolman", catEn: "Spools", catPl: "Szpule", kw: "spoolman import migracja szpule json csv", run: () => { window.switchTab("spools"); document.getElementById("modal-spoolman-import")?.classList.remove("hidden"); } },
    { id: "spools_csv_exp", ico: "📤", en: "Export Spools Inventory to CSV", pl: "Eksport magazynu szpul do pliku CSV (Excel)", catEn: "Spools", catPl: "Szpule", kw: "csv excel eksport szpul tabela", run: () => window.open("/api/spools/export/csv", "_blank") },
    { id: "prints_history", ico: "📜", en: "Print History (LAN + Bambu Cloud)", pl: "Historia wydruków (LAN + Bambu Cloud)", catEn: "History", catPl: "Historia", kw: "history historia wydrukow wydruki archiwum zuzycie korekta ulubione notatki", run: () => window.switchTab("prints") },
    { id: "print_manual_add", ico: "✍️", en: "Log Manual / External 3D Print", pl: "Dodaj ręczny wydruk i odejmij filament ze szpuli", catEn: "History", catPl: "Historia", kw: "manual print reczny wydruk dodaj wpis odejmij gramy", run: () => { window.switchTab("prints"); setTimeout(() => { if ($("#pc-manual-print-card")?.classList.contains("hidden")) window.togglePcManualPrintForm?.(); _pulseTargetCard("#pc-manual-print-card"); }, 80); } },
    { id: "prints_csv_exp", ico: "📤", en: "Export Print History to CSV", pl: "Eksport historii wydruków do CSV (Excel)", catEn: "History", catPl: "Historia", kw: "csv excel eksport wydrukow historia", run: () => window.open("/api/prints/export/csv", "_blank") },
    { id: "model_library", ico: "📦", en: "Local 3D Model Library (.3mf / .stl / .zip)", pl: "Biblioteka modeli 3D (.3mf / .stl / .zip)", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "library biblioteka modeli vault pliki 3mf stl step pobrane podglad 3d", run: () => { window.switchTab("studio"); window.setPcStudioSub("library"); } },
    { id: "plate_filler", ico: "🧩", en: "Multi-Model Plate Builder & Filler (<15g)", pl: "Łączenie modeli na stole i Dopełniacz (<15g)", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "plate filler dopelniacz koszyk lacz modele resztki smart plate", run: () => { window.switchTab("studio"); window.setPcStudioSub("library"); document.getElementById("btn-open-plate-filler-top")?.click(); } },
    { id: "slicer_sync", ico: "🎨", en: "Slicer Bridge & Export Spools (Bambu / Orca / Prusa)", pl: "Synchronizacja szpul ze Slicerem (Bambu / Orca / Prusa / Creality)", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "slicer bambu studio orcaslicer prusaslicer creality eksport synchronizacja profile json ini", run: () => { window.switchTab("studio"); window.setPcStudioSub("slicers"); } },
    { id: "import_studio_cal", ico: "🎯", en: "Import Flow Ratio & PA K Calibrations from Bambu Studio", pl: "Importuj kalibracje Flow Ratio i PA K z Bambu Studio na szpule", catEn: "Calibration", catPl: "Kalibracja", kw: "flow ratio pa k k-factor import kalibracja bambu studio calis", run: () => { window.switchTab("studio"); window.setPcStudioSub("slicers"); window.importBambuStudioCalibrations?.(); } },
    { id: "preflight_3mf", ico: "✈️", en: ".3mf Pre-Flight Spool, Flow & Dryness Check", pl: "Analizator .3mf Pre-Flight (gramy, wilgoć i zgodność Flow Ratio)", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "preflight analizator 3mf sprawdz przed drukiem wycena flow wilgoc", run: () => { openModal("modal-preflight"); } },
    { id: "calc_flow_ratio", ico: "🎯", en: "Flow Ratio Calculator (Tiles Pass 1/2, YOLO & Caliper + Save to Spool)", pl: "Kalkulator Flow Ratio (Płytki Pass 1/2, YOLO i Suwmiarka + Zapis na szpuli)", catEn: "Calculator", catPl: "Kalkulator", kw: "flow ratio kalkulator kalibracja przeplyw plytki pass 1 pass 2 yolo suwmiarka zapisz na szpuli extrusion multiplier", run: () => _openCalcBoxPc("#cs-flow-old") },
    { id: "calc_vol_speed", ico: "⚡", en: "Max Volumetric Speed Calculator (mm³/s)", pl: "Kalkulator Max Volumetric Speed (mm³/s — przepływ hotendu)", catEn: "Calculator", catPl: "Kalkulator", kw: "volumetric speed mm3/s kalkulator przeplyw predkosc hotend", run: () => _openCalcBoxPc("#cs-vol-s") },
    { id: "calc_nozzle_layer", ico: "🔩", en: "Nozzle Size & Optimal Layer Height Advisor (0.2–0.8 mm)", pl: "Dobór wysokości warstwy pod dyszę (0.2 / 0.4 / 0.6 / 0.8 mm)", catEn: "Calculator", catPl: "Kalkulator", kw: "nozzle layer height dysza warstwa szerokosc linii 0.2 0.4 0.6 0.8", run: () => _openCalcBoxPc("#cs-noz-sel") },
    { id: "calc_bolts_inserts", ico: "📏", en: "Metric Bolt & Heat-Set Insert Hole Sizes (M2–M6)", pl: "Tabela otworów pod śruby i inserty mosiężne na gorąco (M2–M6)", catEn: "Calculator", catPl: "Kalkulator", kw: "bolts screws heat-set inserts sruby gwinty inserty otwory m2 m2.5 m3 m4 m5 m6", run: () => _openCalcBoxPc("#cs-bolt-sel") },
    { id: "calc_ams_purge", ico: "🎨", en: "AMS Batch & Purge (Poop) Cost Simulator", pl: "Symulator kosztu odpadu AMS (Poop / Purge na pełnym stole)", catEn: "Calculator", catPl: "Kalkulator", kw: "ams batch purge poop odpad wielokolorowy kalkulator koszt kopie", run: () => _openCalcBoxPc("#cs-ams-copies") },
    { id: "calc_mat_compare", ico: "⚖️", en: "Filament Material Comparator (PLA vs PETG vs ABS vs TPU vs CF)", pl: "Porównywarka materiałów 3D (PLA / PETG / ABS / ASA / TPU / PA-CF)", catEn: "Calculator", catPl: "Kalkulator", kw: "porownywarka materialow compare pla petg abs asa tpu cf temperatura wytrzymałość", run: () => _openCalcBoxPc("#cs-cmp-a") },
    { id: "gs_presets", ico: "🎛️", en: "G-code Studio: 97 Presets & .3mf/.gcode Modifier", pl: "G-code Studio: 97 Presetów i modyfikator .3mf/.gcode", catEn: "G-code Studio", catPl: "G-code Studio", kw: "gcode studio presety modyfikator turbo start poop saver z-offset sport m600", run: () => _openGcodeStudioView("presets") },
    { id: "gs_profiles120", ico: "🔩", en: "G-code Studio: 124 Nozzle & 27 Filament Profiles (0.20mm @ 0.6mm, Bambu TPU)", pl: "G-code Studio: 124 Profile dysz i 27 Filamentów (0.20mm na 0.6mm, Bambu TPU)", catEn: "G-code Studio", catPl: "G-code Studio", kw: "profile dysz 0.2 0.20 0.4 0.6 0.8 filamenty tuned tpu ams 95a 90a porownanie bambu", run: () => _openGcodeStudioView("profiles120") },
    { id: "gs_wizard", ico: "🧙", en: "G-code Studio: Custom Printer Profile Wizard", pl: "G-code Studio: Kreator własnego profilu drukarki", catEn: "G-code Studio", catPl: "G-code Studio", kw: "wizard kreator profilu drukarki start end gcode staly", run: () => _openGcodeStudioView("wizard") },
    { id: "gs_manager_dups", ico: "🧹", en: "Bambu Profile Manager & Duplicate Cleaner", pl: "Menedżer profili Bambu Studio i Usuwanie duplikatów", catEn: "G-code Studio", catPl: "G-code Studio", kw: "duplikaty duplicates menedzer profili czyszczenie usun kopia zip", run: () => _openGcodeStudioView("manager") },
    { id: "gs_tools_melodies", ico: "🎵", en: "Temp Tower Generator, .3mf X-Ray & M1006 Melodies", pl: "Wieża Temperatur, Rentgen .3mf, Diff i Melodie M1006", catEn: "G-code Studio", catPl: "G-code Studio", kw: "temp tower wieza temperatur melodie dzwieki m1006 mario star wars nokia tetris zelda rentgen xray diff", run: () => _openGcodeStudioView("tools") },
    { id: "cheatsheets", ico: "📘", en: "Bambu Studio / OrcaSlicer Cheat Sheets (53 Guides + Tree Support Fix)", pl: "Ściągawki Bambu Studio / OrcaSlicer (53 poradniki + Podpory Drzewiaste)", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "cheatsheets sciagawki poradniki ustawienia slicera podpory drzewiaste tree support antiknock", run: () => { window.switchTab("studio"); window.setPcStudioSub("cheatsheets"); } },
    { id: "print_doctor_main", ico: "🩺", en: "Print Doctor — 12 Print Defect Troubleshooters", pl: "Print Doctor — Diagnostyka 12 wad wydruku 3D", catEn: "Diagnostics", catPl: "Diagnostyka", kw: "print doctor diagnostyka wady bledy wydruku pomoc", run: () => { window.switchTab("studio"); window.setPcStudioSub("cheatsheets"); setTimeout(() => window.toggleStudioPrintDoctor(true), 80); } },
    { id: "sdcard_ftps", ico: "💾", en: "Printer SD Card & Timelapse Videos (FTPS)", pl: "Karta microSD drukarki i nagrania Timelapse (FTPS)", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "sd card karta pamieci timelapse filmy nagrania ftps", run: () => { window.switchTab("studio"); window.setPcStudioSub("sdcard"); } },
    { id: "models_search", ico: "🌐", en: "6-Engine 3D Model Mega-Search & URL Import", pl: "Mega-Wyszukiwarka Modeli 3D (MakerWorld / Printables / Thangs)", catEn: "Explore 3D", catPl: "Modele 3D", kw: "search wyszukiwarka modeli makerworld printables thangs myminifactory thingiverse import url", run: () => { window.switchTab("models"); window.setPcModelsSub("search"); setTimeout(() => $("#inp-model-query")?.focus(), 120); } },
    { id: "models_bookmarks", ico: "⭐", en: "Saved 3D Model Bookmarks", pl: "Zapisane zakładki modeli 3D (Ulubione modele)", catEn: "Explore 3D", catPl: "Modele 3D", kw: "bookmarks zakladki zapisane ulubione modele", run: () => { window.switchTab("models"); window.setPcModelsSub("search"); const sel = $("#sel-model-platform"); if (sel) { sel.value = "bookmarks"; sel.dispatchEvent(new Event("change")); } } },
    { id: "models_picks", ico: "🎯", en: "Personalized 3D Print Picks For You (200+)", pl: "Spersonalizowane propozycje wydruków Dla Ciebie (200+)", catEn: "Explore 3D", catPl: "Modele 3D", kw: "picks propozycje dla ciebie rekomendacje co wydrukowac", run: () => { window.switchTab("models"); window.setPcModelsSub("picks"); } },
    { id: "models_radar", ico: "🔥", en: "3D Trends Radar & 260 Curated Blueprints", pl: "Radar Trendów 3D i 260 Blueprintów", catEn: "Explore 3D", catPl: "Modele 3D", kw: "trends radar trendy kategorie konkursy blueprints pomysly", run: () => { window.switchTab("models"); window.setPcModelsSub("radar"); } },
    { id: "rpg_gamification", ico: "🏆", en: "3D Printing RPG, Quests, Skill Trees & Badges", pl: "Grywalizacja RPG, Poziomy XP, Wyzwania i Odznaki", catEn: "RPG", catPl: "RPG", kw: "rpg xp level poziom wyzwania quests odznaki drzewka boss", run: () => window.switchTab("rpg") },
    { id: "client_orders", ico: "💼", en: "Client Orders & Printer ROI Payoff Tracker", pl: "Zlecenia klientów i zwrot kosztu drukarki (ROI %)", catEn: "Business", catPl: "Finanse", kw: "orders zlecenia klienci zarobek roi zwrot drukarki faktura przychod", run: () => { window.switchTab("maintenance"); window.setPcMaintSub("orders"); } },
    { id: "quote_modal", ico: "💰", en: "3D Print Pricing & Quote Calculator", pl: "Wycena wydruku 3D — Kalkulator kosztów i marży", catEn: "Business", catPl: "Finanse", kw: "quote pricing wycena wyceny kalkulator koszt marza prad cena amortyzacja", run: () => window.openQuoteModal(isPlLang() ? "Wydruk 3D" : "3D Print", 45, 3600) },
    { id: "printer_maint", ico: "🛠️", en: "Printer Maintenance & Service Schedule", pl: "Konserwacja i serwis drukarki (smarowanie, paski, dysza)", catEn: "Service", catPl: "Serwis", kw: "maintenance serwis konserwacja smarowanie przeglad motogodziny osie paski rurki ptfe", run: () => { window.switchTab("maintenance"); window.setPcMaintSub("service"); } },
    { id: "analytics_costs", ico: "📊", en: "Advanced Analytics, Heatmap, Brands & Spool Forecast", pl: "Zaawansowane statystyki, heatmapa, marki i prognoza zużycia", catEn: "Analytics", catPl: "Statystyki", kw: "analytics statystyki wykresy koszty zuzycie kolory rytm prognoza heatmapa marki rekordy wycena magazynu", run: () => { window.switchTab("maintenance"); window.setPcMaintSub("analytics"); } },
    { id: "pair_phone", ico: "📱", en: "Pair Android Phone via QR Code", pl: "Sparuj telefon Android przez kod QR", catEn: "Mobile", catPl: "Telefon", kw: "pair phone telefon android apk qr parowanie", run: () => window.openPairPhoneModal() },
    { id: "add_printer_modal", ico: "➕", en: "Add New 3D Printer (Bambu / Klipper / Prusa / OctoPrint)", pl: "Dodaj nową drukarkę 3D do floty (Bambu / Klipper / Prusa / OctoPrint)", catEn: "Fleet", catPl: "Drukarki", kw: "add printer dodaj drukarke klipper moonraker prusa creality elegoo voron", run: () => { if (typeof initPrinterPresetsUI === "function") initPrinterPresetsUI(); openModal("modal-add-printer"); } },
    { id: "mini_hud", ico: "🪟", en: "Floating Always-on-Top Mini-HUD Widget", pl: "Pływające okienko Mini-HUD (zawsze na wierzchu)", catEn: "Tools", catPl: "Narzędzia", kw: "mini hud widget okienko plywajace zawsze na wierzchu", run: () => document.getElementById("btn-open-minihud")?.click() },
    { id: "notifs_center", ico: "🔔", en: "Notification Center & Alerts", pl: "Centrum powiadomień i alerty", catEn: "Tools", catPl: "Narzędzia", kw: "notifications powiadomienia dzwonek alerty", run: () => document.getElementById("btn-open-notifs")?.click() },
    { id: "set_printers", ico: "🖨️", en: "Printer Fleet & Connection Settings (IP / Access Code)", pl: "Ustawienia floty drukarek i połączenia (IP / Access Code)", catEn: "Settings", catPl: "Ustawienia", kw: "settings ustawienia drukarka ip serial access code klipper moonraker prusa octoprint", run: () => { window.switchTab("settings"); window.setPcSettingsCat("printers"); } },
    { id: "set_cloud", ico: "☁️", en: "Bambu Cloud Login & History Sync", pl: "Logowanie i synchronizacja Bambu Cloud", catEn: "Settings", catPl: "Ustawienia", kw: "bambu cloud chmura logowanie token konto synchronizacja handy", run: () => { window.switchTab("settings"); window.setPcSettingsCat("printers"); _pulseTargetCard("#card-bambu-cloud"); } },
    { id: "set_smart_plug", ico: "🔌", en: "Wi-Fi Smart Plug & Night Auto-Off (<35°C)", pl: "Smart-Gniazdko Wi-Fi (Shelly / Tasmota / Auto-Off)", catEn: "Settings", catPl: "Ustawienia", kw: "smart plug gniazdko shelly tasmota wylacz po ostygnieciu waty", run: () => { window.switchTab("settings"); window.setPcSettingsCat("ai"); _pulseTargetCard("#form-smart-plug"); } },
    { id: "set_ai_cfg", ico: "🤖", en: "AI Camera Guard Settings & Gemini Key", pl: "Konfiguracja Strażnika AI Kamery i klucza Gemini", catEn: "Settings", catPl: "Ustawienia", kw: "gemini api key klucz kamera ai ustawienia", run: () => { window.switchTab("settings"); window.setPcSettingsCat("ai"); _pulseTargetCard("#form-ai-guard"); } },
    { id: "set_rates", ico: "⚡", en: "Electricity Tariffs, Currency & Drying Thresholds", pl: "Taryfy prądu (nocna), waluta i progi suszenia", catEn: "Settings", catPl: "Ustawienia", kw: "electricity prad kwh taryfa nocna waluta stawki prog niskiej szpuli", run: () => { window.switchTab("settings"); window.setPcSettingsCat("workshop"); } },
    { id: "set_self_cal", ico: "🧠", en: "Self-Learning Filament Waste Calibration (EMA)", pl: "Samokalibracja zużycia filamentu i narzut (EMA)", catEn: "Calibration", catPl: "Kalibracja", kw: "samokalibracja kalibracja zuzycie odpad straty waste multiplier ema waga narzut", run: () => { window.switchTab("settings"); window.setPcSettingsCat("workshop"); _pulseTargetCard("#lbl-waste-cal-status"); } },
    { id: "ams_color_swap", ico: "🔀", en: "AMS Color Swap: Spool-Finisher 3MF, MQTT Auto-Refill & Pause Swap", pl: "Zmiana koloru AMS: Spool-Finisher 3MF, Auto-Refill MQTT i Podmiana w pauzie", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "ams swap refill inny kolor resztka spool finisher 3mf pauza podmiana szpuli rfid", run: () => { window.jumpToPcAmsSwap(); _pulseTargetCard("#card-ams-spool-finisher"); } },
    { id: "ams_smart_refill", ico: "⚡", en: "1-Click Smart 0 g Auto-Refill Any-Color (Auto RFID Solver)", pl: "1-Klik: Kontynuuj z innego koloru (0 g Auto-Refill + RFID Solver)", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "smart auto refill 0g inny kolor rfid solver filam_bak backup bez przekladania szpul", run: () => { window.jumpToPcAmsSwap(); _pulseTargetCard("#card-ams-mqtt-refill"); } },
    { id: "ams_dryer_feed", ico: "🔥", en: "AMS Dryer Feed Bypass (External Dryer Spool → AMS Inlet)", pl: "Podawanie z Suszarki na wlot AMS (Bypass szpuli na uchwycie)", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "dryer feed bypass suszarka zewnetrzna wlot ams lite uchwyt inna szpula sunlu creality polydryer", run: () => { window.jumpToPcAmsSwap(); _pulseTargetCard("#card-ams-dryer-feed"); } },
    { id: "virtual_rfid_ams_lite", ico: "📡", en: "Virtual RFID (Color + Temps + K-Factor) & AMS Lite 0 g Unlock", pl: "Wirtualny RFID (Kolor + Temp. + K-factor) i Odblokowanie AMS Lite 0 g", catEn: "3D Workflow", catPl: "Strefa 3D", kw: "virtual wirtualny rfid k-factor k factor pressure advance mqtt ams lite unlock odblokowanie 0g", run: () => { window.jumpToPcAmsSwap(); _pulseTargetCard("#card-virtual-rfid-hub"); } },
    { id: "pdf_manual", ico: "📘", en: "Full SpoolPilot PC & Windows PDF Manual (All Features)", pl: "Pełna Instrukcja Obsługi SpoolPilot PC / Windows (PDF)", catEn: "Tools", catPl: "Narzędzia", kw: "pdf manual instrukcja pomoc dokumentacja opis funkcji przewodnik windows pc", run: () => window.open(`/docs/manual.pdf?lang=${isPlLang() ? "pl" : "en"}`, "_blank") },
    { id: "cool_bed_now", ico: "❄️", en: "1-Click Cool Bed Now (Active Fan Cooldown)", pl: "Schłodź stół teraz 1-klikiem (Aktywny nawiew)", catEn: "Workshop", catPl: "Warsztat", kw: "cool bed chlodzenie stolu wentylator pei szybkie studzenie", run: () => { window.switchTab("dashboard"); _pulseTargetCard("#bed-cooldown-bar"); } },
    { id: "set_backups", ico: "💾", en: "Backups, Restore, CSV Export & App Updates", pl: "Kopie zapasowe (Backup / Restore), CSV i Aktualizacje", catEn: "Settings", catPl: "Ustawienia", kw: "backup kopia zapasowa przywroc eksport csv json aktualizacja update", run: () => { window.switchTab("settings"); window.setPcSettingsCat("backups"); } },
    { id: "set_lang", ico: "🌐", en: "Interface Language (PL / EN / DE / ES / FR / CS)", pl: "Zmiana języka interfejsu (PL / EN / DE / ES / FR / CS)", catEn: "Settings", catPl: "Ustawienia", kw: "language jezyk polski english deutsch espanol francais cestina tlumaczenie", run: () => { $("#sel-lang")?.focus(); } },
  ];

  window.openPcFeatureMapModal = () => {
    const inp = document.getElementById("inp-feature-map-filter");
    if (inp) inp.value = "";
    window.renderPcFeatureMap("");
    openModal("modal-feature-map");
    setTimeout(() => inp?.focus(), 60);
  };

  window.renderPcFeatureMap = (rawQ = "") => {
    const grid = document.getElementById("feature-map-grid");
    if (!grid) return;
    const pl = isPlLang();
    const q = String(rawQ || "").trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const tokens = q ? q.split(/\s+/).filter(Boolean) : [];
    const grouped = new Map();
    PC_FEATURE_DIRECTORY.forEach((item) => {
      const hay = `${item.pl} ${item.en} ${item.catPl} ${item.catEn} ${item.kw || ""}`.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
      if (tokens.length && !tokens.every((tk) => hay.includes(tk))) return;
      const cat = pl ? item.catPl : item.catEn;
      if (!grouped.has(cat)) grouped.set(cat, []);
      grouped.get(cat).push(item);
    });
    if (!grouped.size) {
      grid.innerHTML = `<div class="muted-line" style="grid-column:1/-1;text-align:center;padding:20px">${pl ? "Brak pasujących funkcji." : "No matching features found."}</div>`;
      return;
    }
    grid.innerHTML = Array.from(grouped.entries()).map(([cat, items]) => `
      <div class="fmap-group">
        <div class="fmap-group-title">${esc(cat)}</div>
        ${items.map((it) => `
          <button type="button" class="fmap-item-btn" onclick="closeModal('modal-feature-map');executePcFeatureJump('${esc(it.id)}')">
            <span>${it.ico}</span><span>${esc(pl ? it.pl : it.en)}</span>
          </button>
        `).join("")}
      </div>
    `).join("");
  };

  const _buildDynamicPcOmniboxEntries = (rawTrimmed) => {
    const dyn = [];
    const pl = isPlLang();

    // 1. All 12 Print Doctor defect symptoms
    const docPl = typeof window.getStudioPrintDoctorData === "function" ? window.getStudioPrintDoctorData(true) : [];
    const docEn = typeof window.getStudioPrintDoctorData === "function" ? window.getStudioPrintDoctorData(false) : [];
    docPl.forEach((d, idx) => {
      const enObj = docEn[idx] || d;
      const tipsKw = [...(d.base || []), ...(enObj.base || [])].join(" ").slice(0, 260);
      dyn.push({
        id: `doc_${d.id}`,
        ico: d.icon || "🩺",
        pl: `Print Doctor: ${d.label}`,
        en: `Print Doctor: ${enObj.label}`,
        catPl: "Diagnostyka",
        catEn: "Diagnostics",
        kw: `print doctor problem wada blad ${d.id} ${tipsKw}`,
        boost: 8,
        run: () => {
          window.switchTab("studio");
          window.setPcStudioSub("cheatsheets");
          setTimeout(() => {
            window.toggleStudioPrintDoctor(true);
            window.selectStudioDiagSymptom(d.id);
          }, 80);
        },
      });
    });

    // 2. All 52 Cheat Sheet Guides (including every parameter/setting row inside!)
    const sheetsPl = typeof getStudioCheatSheetsData === "function" ? getStudioCheatSheetsData(true) : [];
    const sheetsEn = typeof getStudioCheatSheetsData === "function" ? getStudioCheatSheetsData(false) : [];
    sheetsPl.forEach((s, idx) => {
      const sEn = sheetsEn[idx] || s;
      const rowTerms = (s.rows || []).map((r) => `${r[0]} ${r[1]}`).join(" ");
      const rowTermsEn = (sEn.rows || []).map((r) => `${r[0]} ${r[1]}`).join(" ");
      dyn.push({
        id: `cs_${s.id}`,
        ico: "📘",
        pl: `Poradnik: ${s.title}`,
        en: `Guide: ${sEn.title}`,
        subPl: s.cat || "",
        subEn: sEn.cat || "",
        catPl: "Ściągawka",
        catEn: "Cheat Sheet",
        kw: `${s.id} ${rowTerms} ${rowTermsEn} ${s.tip || ""} ${sEn.tip || ""}`,
        run: () => {
          window.switchTab("studio");
          window.setPcStudioSub("cheatsheets");
          setTimeout(() => window.jumpToDiagGuide(s.id), 80);
        },
      });
    });

    // 3. Popular G-code Studio Preset Shortcuts
    [
      { q: "Turbo", pl: "G-code Preset: Szybki Start (Turbo Warmup)", en: "G-code Preset: Turbo Fast Start", kw: "turbo start szybkie grzanie poziomowanie" },
      { q: "Poop", pl: "G-code Preset: Oszczędzanie odpadu AMS (Poop Saver)", en: "G-code Preset: AMS Poop / Purge Saver", kw: "poop saver purge flush oszczednosc odpadu ams" },
      { q: "M600", pl: "G-code Preset: Pauza na zmianę koloru (M600 / M400 U1)", en: "G-code Preset: Layer Pause / Color Swap (M600)", kw: "m600 m400 pauza na warstwie zmiana koloru magnesy" },
      { q: "Z-Offset", pl: "G-code Preset: Korekta Z-Offset (Textured PEI / PETG)", en: "G-code Preset: Z-Offset Micro-Adjustment", kw: "z-offset z offset pierwsza warstwa docisk petg pei" },
      { q: "Anneal", pl: "G-code Preset: Chłodzenie / Wyżarzanie na stole", en: "G-code Preset: Bed Cooldown & Annealing", kw: "chlodzenie wyzarzanie anneal odklejanie" },
    ].forEach((gp, gi) => {
      dyn.push({
        id: `gsp_${gi}`,
        ico: "⚡",
        pl: gp.pl,
        en: gp.en,
        catPl: "G-code Preset",
        catEn: "G-code Preset",
        kw: gp.kw,
        run: () => _openGcodeStudioView("presets", gp.q),
      });
    });

    // 4. Live Active Spools from state.dashboard.spools
    (state.dashboard?.spools || []).forEach((sp) => {
      const sid = Number(sp.id);
      const rem = Math.round(Number(sp.remaining_g ?? 0));
      const slots = (sp.assigned_slots || [])
        .map((sl) => (sl && typeof sl === "object" ? String(sl.label || "") : String(sl || "")))
        .filter(Boolean)
        .join(", ");
      const flTxt = sp.flow_ratio != null ? ` • Flow ${fmtFlowRatio(sp.flow_ratio)}` : "";
      const slotTxt = slots ? ` [${slots}]` : "";
      const lbl = `#${sid} ${sp.brand || ""} ${sp.material || ""} ${sp.subtype || ""} — ${sp.color_name || ""} (${rem}g${flTxt})${slotTxt}`.replace(/\s+/g, " ").trim();
      dyn.push({
        id: `sp_${sid}`,
        exactId: String(sid),
        ico: "🧵",
        pl: lbl,
        en: lbl,
        catPl: "Szpula",
        catEn: "Spool",
        kw: `szpula spool #${sid} ${sp.ean_barcode || ""} ${sp.notes || ""} ${slots} ${sp.hex || ""}`,
        boost: 14,
        run: () => window.openEditSpoolModal(sid),
      });
    });

    // 5. Archived Spools (if loaded)
    (state._archivedCache || state.archivedSpools || []).forEach((sp) => {
      const sid = Number(sp.id);
      const lbl = `#${sid} ${sp.brand || ""} ${sp.material || ""} — ${sp.color_name || ""}`.replace(/\s+/g, " ").trim();
      dyn.push({
        id: `sp_arch_${sid}`,
        exactId: String(sid),
        ico: "🗄️",
        pl: `[Archiwum] ${lbl}`,
        en: `[Archived] ${lbl}`,
        catPl: "Archiwum",
        catEn: "Archive",
        kw: `archiwum archived szpula #${sid} ${sp.ean_barcode || ""} ${sp.notes || ""}`,
        run: () => {
          window.switchTab("spools");
          window.setPcSpoolsSub("inventory");
          setTimeout(() => {
            $("#spools-toolbar [data-spool-filter='archived']")?.click();
            _pulseTargetCard("#spools-grid");
          }, 100);
        },
      });
    });

    // 6. Recent / Loaded Print History
    const printsSrc = (state.prints && state.prints.length ? state.prints : state.dashboard?.recent_prints) || [];
    printsSrc.slice(0, 60).forEach((p) => {
      if (!p || !p.title) return;
      const gTxt = Number(p.filament_grams || 0) > 0 ? ` (${Math.round(Number(p.filament_grams))}g)` : "";
      dyn.push({
        id: `pr_${p.id}`,
        ico: "📜",
        pl: `${p.title}${gTxt}`,
        en: `${p.title}${gTxt}`,
        catPl: "Wydruk",
        catEn: "Print",
        kw: `wydruk print historia ${p.filament_type || ""} ${p.notes || ""} ${p.printer_name || ""}`,
        run: () => {
          window.switchTab("prints");
          setTimeout(() => {
            const ps = $("#prints-search");
            if (ps) {
              ps.value = p.title;
              if (typeof loadPrints === "function") loadPrints();
            }
          }, 90);
        },
      });
    });

    // 7. Print Queue Items
    (state._lastQueueItems || []).forEach((qItem) => {
      if (!qItem || !qItem.title) return;
      dyn.push({
        id: `qi_${qItem.id}`,
        ico: "📋",
        pl: `${qItem.title}${qItem.client_name ? ` (${qItem.client_name})` : ""}`,
        en: `${qItem.title}${qItem.client_name ? ` (${qItem.client_name})` : ""}`,
        catPl: "W kolejce",
        catEn: "Queued",
        kw: `kolejka queue ${qItem.platform || ""} ${qItem.client_name || ""}`,
        boost: 6,
        run: () => { window.jumpToPcQueue(); _pulseTargetCard("#card-print-queue"); },
      });
    });

    // 8. Local 3D Model Library
    (state.libraryItems || []).slice(0, 60).forEach((m) => {
      const mTitle = m.title || m.filename || "";
      if (!mTitle) return;
      dyn.push({
        id: `lib_${m.id}`,
        ico: "📦",
        pl: mTitle,
        en: mTitle,
        catPl: "Biblioteka 3D",
        catEn: "3D Library",
        kw: `biblioteka library model 3mf stl ${m.filename || ""} ${m.category || ""}`,
        run: () => {
          window.switchTab("studio");
          window.setPcStudioSub("library");
          setTimeout(() => {
            const ls = $("#inp-library-search");
            if (ls) {
              ls.value = mTitle;
              loadBambuStudioTab();
            }
          }, 90);
        },
      });
    });

    // 9. Client Orders (if loaded)
    (state.orders || []).slice(0, 40).forEach((ord) => {
      const oLbl = `${ord.client_name || ""} — ${ord.item_title || ord.title || ""}`.replace(/^ — | — $/g, "").trim();
      if (!oLbl) return;
      dyn.push({
        id: `ord_${ord.id}`,
        ico: "💼",
        pl: oLbl,
        en: oLbl,
        catPl: "Zlecenie",
        catEn: "Order",
        kw: `zlecenie order klient ${ord.status || ""} ${ord.notes || ""}`,
        run: () => { window.switchTab("maintenance"); window.setPcMaintSub("orders"); },
      });
    });

    // 10. Printers in Fleet
    (state.dashboard?.printers_list || []).forEach((pr) => {
      if (!pr || !pr.name) return;
      dyn.push({
        id: `fleet_${pr.id}`,
        ico: "🖨️",
        pl: `${pl ? "Przełącz drukarkę" : "Switch printer"}: ${pr.name} (${pr.model || "3D"})`,
        en: `Switch printer: ${pr.name} (${pr.model || "3D"})`,
        catPl: "Flota",
        catEn: "Fleet",
        kw: `drukarka printer ${pr.ip_address || ""} ${pr.serial_number || ""} ${pr.vendor || ""}`,
        run: () => window.activatePrinterById?.(Number(pr.id)),
      });
    });

    // 11. Instant 1-Click 6-Engine 3D Model Search Action for ANY typed query
    if (rawTrimmed && rawTrimmed.length >= 2) {
      dyn.push({
        id: "act_search_3d_web",
        ico: "🌐",
        pl: `Szukaj modelu 3D „${rawTrimmed}” w 6 bazach (MakerWorld, Printables, Thangs…)`,
        en: `Search 3D models for "${rawTrimmed}" across 6 engines (MakerWorld, Printables…)`,
        catPl: "Szukaj 3D",
        catEn: "3D Search",
        kw: rawTrimmed,
        alwaysAppend: true,
        run: () => {
          window.switchTab("models");
          window.setPcModelsSub("search");
          setTimeout(() => {
            const mq = $("#inp-model-query");
            if (mq) mq.value = rawTrimmed;
            if ($("#sel-model-platform")?.value === "bookmarks" && typeof syncSourcePillsUI === "function") {
              syncSourcePillsUI("all");
            }
            if (typeof run3DModelSearch === "function") run3DModelSearch(1, false);
          }, 90);
        },
      });
    }

    return dyn;
  };

  let _pcSearchActiveIdx = 0;
  let _pcSearchMatches = [];

  const closePcGlobalSearch = () => {
    $("#pc-global-search-results")?.classList.add("hidden");
  };

  window.executePcFeatureJump = (id) => {
    const item = _pcSearchMatches.find((x) => x.id === id) || PC_FEATURE_DIRECTORY.find((x) => x.id === id);
    const inp = $("#pc-global-feature-search");
    if (inp) {
      inp.value = "";
      inp.blur();
    }
    closePcGlobalSearch();
    if (item && typeof item.run === "function") item.run();
  };

  const renderPcGlobalSearchDropdown = () => {
    const inp = $("#pc-global-feature-search");
    const drop = $("#pc-global-search-results");
    if (!inp || !drop) return;
    const pl = isPlLang();
    const rawTrimmed = inp.value.trim();
    const q = _normSearchStr(rawTrimmed);
    const tokens = q ? q.split(/\s+/).filter(Boolean) : [];

    if (!tokens.length) {
      _pcSearchMatches = PC_FEATURE_DIRECTORY.slice(0, 14);
    } else {
      const dynList = _buildDynamicPcOmniboxEntries(rawTrimmed);
      const webAction = dynList.find((x) => x.alwaysAppend);
      const staticTagged = PC_FEATURE_DIRECTORY.map((x) => ({ ...x, isStatic: true }));
      const candidates = [...staticTagged, ...dynList.filter((x) => !x.alwaysAppend)];
      const scored = [];
      candidates.forEach((it, orderIdx) => {
        const sc = _scoreOmniEntry(it, tokens, q);
        if (sc >= 0) scored.push({ it, score: sc - orderIdx * 0.005 });
      });
      scored.sort((a, b) => b.score - a.score);
      // Per-category diversity cap on dynamic user data rows so 500 spools/queue items never drown out core features
      const catCounts = {};
      const diverse = [];
      for (const entry of scored) {
        const it = entry.it;
        if (!it.isStatic) {
          const ck = it.catEn || "dyn";
          const cap = ck === "Spool" ? 6 : 4;
          if ((catCounts[ck] || 0) >= cap) continue;
          catCounts[ck] = (catCounts[ck] || 0) + 1;
        }
        diverse.push(it);
        if (diverse.length >= 15) break;
      }
      _pcSearchMatches = diverse;
      if (webAction) _pcSearchMatches.push(webAction);
    }
    if (_pcSearchActiveIdx >= _pcSearchMatches.length) _pcSearchActiveIdx = 0;

    if (!_pcSearchMatches.length) {
      drop.innerHTML = `<div class="global-search-empty">${pl ? "Brak pasującej funkcji lub danych — spróbuj innego hasła." : "No matching feature or item found — try another keyword."}</div>`;
    } else {
      drop.innerHTML = _pcSearchMatches
        .map(
          (it, idx) => `<button type="button" role="option" class="global-search-item ${idx === _pcSearchActiveIdx ? "is-active" : ""}" onmousedown="event.preventDefault(); executePcFeatureJump('${esc(it.id)}')" onclick="executePcFeatureJump('${esc(it.id)}')">
            <span class="global-search-item-main">
              <span class="global-search-item-ico">${it.ico}</span>
              <span class="global-search-item-lbl">${esc(pl ? it.pl : it.en)}</span>
            </span>
            <span class="global-search-item-cat">${esc(pl ? it.catPl : it.catEn)}</span>
          </button>`
        )
        .join("");
    }
    drop.classList.remove("hidden");
  };

  const gInp = $("#pc-global-feature-search");
  if (gInp) {
    gInp.addEventListener("focus", () => {
      _pcSearchActiveIdx = 0;
      renderPcGlobalSearchDropdown();
    });
    gInp.addEventListener("input", () => {
      _pcSearchActiveIdx = 0;
      renderPcGlobalSearchDropdown();
    });
    gInp.addEventListener("keydown", (ev) => {
      const drop = $("#pc-global-search-results");
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        if (drop?.classList.contains("hidden")) renderPcGlobalSearchDropdown();
        else if (_pcSearchMatches.length) {
          _pcSearchActiveIdx = (_pcSearchActiveIdx + 1) % _pcSearchMatches.length;
          renderPcGlobalSearchDropdown();
        }
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        if (_pcSearchMatches.length) {
          _pcSearchActiveIdx = (_pcSearchActiveIdx - 1 + _pcSearchMatches.length) % _pcSearchMatches.length;
          renderPcGlobalSearchDropdown();
        }
      } else if (ev.key === "Enter") {
        if (_pcSearchMatches.length) {
          ev.preventDefault();
          window.executePcFeatureJump(_pcSearchMatches[_pcSearchActiveIdx]?.id || _pcSearchMatches[0].id);
        }
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        closePcGlobalSearch();
        gInp.blur();
      }
    });
    gInp.addEventListener("blur", () => setTimeout(closePcGlobalSearch, 150));
  }
  document.addEventListener("mousedown", (ev) => {
    const wrap = $("#pc-global-search-wrap");
    if (wrap && !wrap.contains(ev.target)) closePcGlobalSearch();
  });

  // Global keyboard shortcuts: Escape closes search/modal; Ctrl+K / Cmd+K opens Global Feature Search Omnibox
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      if (!$("#pc-global-search-results")?.classList.contains("hidden")) {
        closePcGlobalSearch();
        return;
      }
      const openModals = $$(".modal-backdrop:not(.hidden)");
      if (openModals.length) {
        const topModal = openModals[openModals.length - 1];
        if (topModal.id) closeModal(topModal.id);
      }
      return;
    }
    // "/" focuses the search box of the current tab (like GitHub / Gmail), unless the user is already typing.
    if (ev.key === "/" && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {
      const t = ev.target;
      const typing = t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));
      if (!typing && !$$(".modal-backdrop:not(.hidden)").length) {
        const activeTab = $(".nav-tab.active")?.dataset?.tab || "";
        if (activeTab === "models" && typeof window.setPcModelsSub === "function") window.setPcModelsSub("search");
        if (activeTab === "spools" && typeof window.setPcSpoolsSub === "function") window.setPcSpoolsSub("inventory");
        const target = { spools: "#spools-search", prints: "#prints-search", models: "#inp-model-query" }[activeTab] || "#pc-global-feature-search";
        const inp = target ? $(target) : null;
        if (inp) {
          ev.preventDefault();
          inp.focus();
          inp.select();
        }
      }
      return;
    }
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      const omni = $("#pc-global-feature-search");
      if (omni) {
        omni.focus();
        omni.select();
        renderPcGlobalSearchDropdown();
      }
    }
  });

  state.lastQuoteResult = null;
  $("#btn-open-minihud")?.addEventListener("click", async () => {
    if (window.pywebview?.api?.toggle_mini_hud) {
      try {
        const r = await window.pywebview.api.toggle_mini_hud();
        const pl = isPlLang();
        toast(
          r?.visible
            ? (pl ? "Otwarto pływający Mini-HUD (Zawsze na wierzchu)." : "Floating Mini-HUD opened (Always on Top).")
            : (pl ? "Ukryto pływający Mini-HUD." : "Floating Mini-HUD hidden.")
        );
        return;
      } catch (err) {
        console.debug("pywebview toggle_mini_hud fallback:", err);
      }
    }
    window.open("/mini-hud", "BambuSpoolMiniHUD", "width=375,height=255,menubar=no,toolbar=no,location=no,status=no");
  });
  $("#btn-toggle-tts")?.addEventListener("click", async () => {
    const next = !Boolean(state.dashboard?.settings?.voice_tts_enabled);
    await api("/api/settings", { method: "PATCH", body: JSON.stringify({ voice_tts_enabled: next }) });
    await loadDashboard();
    if (next) speakPolishTts(_t("tts.activated"));
    toast(next ? _t("toast.tts_on") : _t("toast.tts_off"));
  });
  $$("[data-ws-preset]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const pr = btn.dataset.wsPreset;
      const modelLbl = resolvePrinterSpec().model;
      if (!confirm(`${modelLbl}: ${btn.textContent}?`)) return;
      try {
        const res = await api("/api/printer/workshop", { method: "POST", body: JSON.stringify({ preset: pr }) });
        toast(res.message);
      } catch (err) {
        toast(err.message, "error");
      }
    })
  );

  async function copyTextSafe(text, okMsg) {
    const val = String(text || "");
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(val);
        toast(okMsg);
        return;
      }
    } catch (err) {
      console.debug("Clipboard API unavailable, using prompt fallback:", err);
    }
    window.prompt(isPlLang() ? "Skopiuj tekst (Ctrl+C):" : "Copy text (Ctrl+C):", val);
  }

  // Topbar Quote Calculator
  $("#btn-open-quote-top").addEventListener("click", () => window.openQuoteModal(isPlLang() ? "Wydruk 3D" : "3D Print", 45, 3600));
  let _quoteDebounceTimer = null;
  $("#form-quote").addEventListener("input", () => {
    clearTimeout(_quoteDebounceTimer);
    _quoteDebounceTimer = setTimeout(() => { recalculateQuoteLive(); }, 120);
  });
  $("#btn-copy-quote").addEventListener("click", async () => {
    await copyTextSafe(state.lastQuoteShareText || "", isPlLang() ? "Skopiowano gotową wycenę do schowka." : "Copied print quote to clipboard.");
  });
  $("#btn-print-quote-pdf")?.addEventListener("click", () => {
    const curLang = typeof window.getCurrentLang === "function" ? window.getCurrentLang() : "en";
    const curCode = state.dashboard?.settings?.currency || "PLN";
    const qs = new URLSearchParams({
      title: $("#qt-title").value || (isPlLang() ? "Wydruk 3D" : "3D Print"),
      client: $("#qt-client")?.value || (isPlLang() ? "Klient" : "Client"),
      grams: ($("#qt-grams")?.value || "").trim() || "10",
      minutes: ($("#qt-minutes")?.value || "").trim() || "30",
      qty: String(Math.max(1, Math.round(Number($("#qt-qty")?.value || 1) || 1))),
      margin: ($("#qt-margin")?.value || "").trim() || "120",
      vat: ($("#qt-vat")?.value || "").trim() || "0",
      currency: curCode,
      lang: curLang,
    });
    for (const [k, sel] of [["fil_rate", "#qt-fil-rate"], ["waste", "#qt-waste"], ["prep", "#qt-prep"], ["risk", "#qt-risk"]]) {
      const v = ($(sel)?.value ?? "").trim();
      if (v !== "") qs.set(k, v);
    }
    window.open(`/quote/sheet?${qs}`, "_blank");
  });
  $("#btn-save-quote-order")?.addEventListener("click", async (e) => {
    if (state._orderSaving) return;
    const btn = e.currentTarget;
    state._orderSaving = true;
    if (btn) btn.disabled = true;
    try {
      const pl = isPlLang();
      const okCalc = await recalculateQuoteLive();
      const r = state.lastQuoteResult;
      if (!okCalc || !r) {
        toast(pl ? "⚠️ Nie udało się przeliczyć wyceny — sprawdź pola i spróbuj ponownie." : "⚠️ Could not calculate quote — check inputs and retry.", "error");
        return;
      }
      const useCommercial = confirm(
        pl
          ? "Zapisać w cenie Komercyjnej dla klienta (OK) czy Koleżeńskiej dla znajomego (Anuluj)?"
          : "Save at Commercial client price (OK) or Friend price (Cancel)?"
      );
      const orderQty = Math.max(1, Math.round(Number($("#qt-qty").value || 1) || 1));
      const vatPct = Math.max(0, Number($("#qt-vat")?.value || 0));
      const commercialNetTotal = Number(r.client_unit_net_pln || 0) * orderQty;
      const charged = useCommercial
        ? (vatPct > 0 && commercialNetTotal > 0 ? Number(commercialNetTotal.toFixed(2)) : r.client_total_pln)
        : r.friend_total_pln;
      const b = r.breakdown_unit || {};
      const unitSelfCost = Number(b.filament_pln || 0) + Number(b.energy_pln || 0) + Number(b.machine_wear_pln || 0) + Number(b.risk_buffer_pln || 0) + (useCommercial ? Number(b.labor_pln || 0) : 0);
      const selfCost = Number((unitSelfCost * r.quantity).toFixed(2));
      const vatNote = useCommercial && vatPct > 0
        ? (pl ? `Netto (brutto z VAT ${vatPct}%: ${fmtPln(r.client_total_pln || 0)})` : `Net (gross incl. ${vatPct}% VAT: ${fmtPln(r.client_total_pln || 0)})`)
        : "";
      const rawGramsStr = ($("#qt-grams")?.value ?? "").trim();
      const clampedUnitG = rawGramsStr !== "" && Number.isFinite(Number(rawGramsStr)) ? Math.max(0.5, Number(rawGramsStr)) : 10;
      const rawMinsStr = ($("#qt-minutes")?.value ?? "").trim();
      const clampedUnitMin = rawMinsStr !== "" && Number.isFinite(Number(rawMinsStr)) ? Math.max(1, Number(rawMinsStr)) : 30;
      await api("/api/orders", {
        method: "POST",
        body: JSON.stringify({
          client_name: $("#qt-client")?.value || (useCommercial ? (pl ? "Klient" : "Client") : (pl ? "Znajomy" : "Friend")),
          title: $("#qt-title").value,
          quantity: orderQty,
          grams_total: clampedUnitG * orderQty,
          print_seconds: Math.round(clampedUnitMin * 60 * orderQty),
          cost_self_pln: selfCost,
          price_charged_pln: charged,
          notes: vatNote,
        }),
      });
      closeModal("modal-quote");
      toast(pl ? "Zapisano zlecenie i doliczono zysk do zwrotu kosztu drukarki (ROI)." : "Order saved and profit added to printer ROI.");
      window.switchTab("maintenance");
      if (typeof window.setPcMaintSub === "function") window.setPcMaintSub("orders");
    } catch (err) {
      toast(`⚠️ ${err?.message || "Order save failed"}`, "error");
    } finally {
      state._orderSaving = false;
      if (btn) btn.disabled = false;
    }
  });
  window.markOrderPaid = async (id) => {
    await api(`/api/orders/${id}`, { method: "PATCH", body: JSON.stringify({ status: "rozliczone" }) });
    loadMaintenanceAndAnalytics();
  };
  window.removeClientOrder = async (id) => {
    await api(`/api/orders/${id}`, { method: "DELETE" });
    loadMaintenanceAndAnalytics();
  };

  $("#btn-copy-nfc-url").addEventListener("click", async () => {
    const val = ($("#qr-modal-deep")?.value || $("#qr-modal-url").value || "").trim();
    await copyTextSafe(val, isPlLang() ? "Skopiowano link SpoolPilot. Wklej go jako rekord URI w NFC Tools." : "Copied SpoolPilot URI. Paste it as a URI record in NFC Tools.");
  });

  $("#btn-copy-pair-url")?.addEventListener("click", async () => {
    if (!_lastPairInfo) return;
    const target = _pairModalMode === "apk" ? _lastPairInfo.apk_url : _lastPairInfo.pair_url;
    await copyTextSafe(target || "", isPlLang() ? "Skopiowano link parowania." : "Copied pairing link.");
  });

  $("#btn-rotate-pair-token")?.addEventListener("click", async () => {
    try {
      _lastPairInfo = await api("/api/mobile/pair-rotate", { method: "POST" });
      if ($("#apk-qr-img") && _lastPairInfo.qr_data_uri) {
        $("#apk-qr-img").src = _lastPairInfo.qr_data_uri;
      }
      _renderPairModalView();
      toast(isPlLang() ? "Wygenerowano nowy bezpieczny kod QR parowania." : "Generated a new secure pairing QR token.");
    } catch (err) {
      toast(err.message, "error");
    }
  });

window.reopenPrintInStudio = async (printId) => {
  const pl = isPlLang();
  toast(pl ? "Pobieranie projektu i otwieranie w Bambu Studio…" : "Fetching project & opening in Bambu Studio…");
  try {
    await api(`/api/prints/${printId}/reopen-studio`, { method: "POST" });
    toast(pl ? "Otwarto historyczny wydruk w Bambu Studio." : "Opened historical print in Bambu Studio.");
  } catch (err) {
    toast(err.message, "error");
  }
};

  // 3D Model Search + Universal Importer + Plate Basket + 3D Viewer Bindings
  if ($("#bookmarklet-pill")) {
    const bUrl = `${location.origin}/api/bookmarklet/add`;
    $("#bookmarklet-pill").href = `javascript:void(window.open('${bUrl}?url='+encodeURIComponent(location.href)+'&title='+encodeURIComponent(document.title),'_blank','width=440,height=260'))`;
    $("#bookmarklet-pill").addEventListener("click", (e) => {
      e.preventDefault();
      toast(isPlLang() ? "Przeciągnij ten przycisk myszką na pasek zakładek w przeglądarce." : "Drag this button onto your browser bookmarks bar.");
    });
  }

  $("#form-import-any-url")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const u = $("#inp-import-any-url").value.trim();
    if (!u) return;
    const pl = isPlLang();
    toast(pl ? "Pobieranie modelu z linku, analiza siatki 3D i uruchamianie Bambu Studio…" : "Downloading model from URL, analyzing 3D mesh & launching Studio…");
    try {
      const res = await api("/api/library/import-url", { method: "POST", body: JSON.stringify({ url: u, open_studio: true }) });
      toast(pl ? `Pobrano „${res.filename}” do Biblioteki 3D i otwarto w Bambu Studio.` : `Imported "${res.filename}" to 3D Library & opened in Studio.`);
      $("#inp-import-any-url").value = "";
      loadDashboard();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  $("#inp-upload-library")?.addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const pl = isPlLang();
    const fd = new FormData();
    fd.append("file", f);
    toast(pl ? `Rozpakowywanie i analiza 3D pliku „${f.name}”…` : `Extracting & analyzing 3D file "${f.name}"…`);
    try {
      const res = await api("/api/library/upload?open_studio=true", { method: "POST", body: fd });
      toast(pl ? `Zaimportowano ${res.items.length} model(i) do Biblioteki 3D i otwarto w Bambu Studio.` : `Imported ${res.items.length} model(s) to 3D Library & opened in Studio.`);
      window.switchTab("studio");
      if (typeof window.setPcStudioSub === "function") window.setPcStudioSub("library");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      e.target.value = "";
    }
  });

  const scanDownloadsNow = async () => {
    const pl = isPlLang();
    toast(pl ? "Skanowanie folderu Pobrane w poszukiwaniu plików .stl / .3mf / .step / .zip…" : "Scanning Downloads folder for .stl / .3mf / .step / .zip files…");
    const res = await api("/api/library/scan-downloads", { method: "POST" });
    toast(pl ? `Zaimportowano / zaktualizowano ${res.imported} modeli 3D w Bibliotece.` : `Imported / updated ${res.imported} 3D model(s) in Library.`);
    window.switchTab("studio");
    if (typeof window.setPcStudioSub === "function") window.setPcStudioSub("library");
    loadBambuStudioTab();
  };
  $("#btn-scan-win-downloads")?.addEventListener("click", scanDownloadsNow);
  $("#btn-scan-downloads-studio")?.addEventListener("click", scanDownloadsNow);

  $("#inp-library-search")?.addEventListener("input", debounce(() => loadBambuStudioTab(), 260));

  $("#btn-export-spools-studio")?.addEventListener("click", () => saveStudioAutoSyncConfig("tab", true));
  $("#btn-export-all-slicers-tab")?.addEventListener("click", () => window.exportAllSlicersNow());
  $("#btn-export-all-slicers-set")?.addEventListener("click", () => window.exportAllSlicersNow());
  const syncPrefSlicer = async (val) => {
    if ($("#sel-preferred-slicer-tab")) $("#sel-preferred-slicer-tab").value = val;
    if ($("#sel-preferred-slicer-set")) $("#sel-preferred-slicer-set").value = val;
    await api("/api/settings", { method: "PATCH", body: JSON.stringify({ preferred_slicer: val }) });
    toast(isPlLang() ? "Zapisano domyślny Slicer." : "Saved preferred Slicer.");
  };
  $("#sel-preferred-slicer-tab")?.addEventListener("change", (e) => syncPrefSlicer(e.target.value));
  $("#sel-preferred-slicer-set")?.addEventListener("change", (e) => syncPrefSlicer(e.target.value));
  $("#btn-save-studio-autosync-tab")?.addEventListener("click", () => saveStudioAutoSyncConfig("tab", false));
  $("#btn-sync-studio-now-tab")?.addEventListener("click", () => saveStudioAutoSyncConfig("tab", true));
  $("#btn-sync-studio-now-set")?.addEventListener("click", () => saveStudioAutoSyncConfig("set", true));
  $("#form-studio-autosync")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    await saveStudioAutoSyncConfig("set", false);
  });

  $("#btn-plate-clear")?.addEventListener("click", () => {
    state.plateBasket = [];
    renderPlateBasket();
    renderLibraryGrid(state.libraryItems);
  });
  $("#btn-plate-quote")?.addEventListener("click", () => {
    const g = state.plateBasket.reduce((a, b) => a + Number(b.estimated_grams || 0), 0);
    const s = state.plateBasket.reduce((a, b) => a + Number(b.estimated_seconds || 0), 0);
    const title = isPlLang() ? `Wspólny stół (${state.plateBasket.length} modeli)` : `Shared Plate (${state.plateBasket.length} models)`;
    window.openQuoteModal(title, g, s);
  });
  $("#btn-plate-launch")?.addEventListener("click", () => {
    const ids = state.plateBasket.map((x) => x.id);
    if (ids.length) window.openLibraryModelsInStudio(ids);
  });

  // 3D Viewer Mouse & Controls
  const cv3d = $("#mesh-3d-canvas");
  if (cv3d) {
    let lx = 0, ly = 0;
    cv3d.addEventListener("pointerdown", (ev) => {
      viewer3dState.dragging = true;
      lx = ev.clientX;
      ly = ev.clientY;
      viewer3dState.autoRotate = false;
      try { cv3d.setPointerCapture(ev.pointerId); } catch (err) { console.debug("3D viewer setPointerCapture skipped:", err); }
    });
    cv3d.addEventListener("pointermove", (ev) => {
      if (!viewer3dState.dragging) return;
      viewer3dState.yaw += (ev.clientX - lx) * 0.012;
      viewer3dState.pitch = Math.max(-1.3, Math.min(1.4, viewer3dState.pitch + (ev.clientY - ly) * 0.012));
      lx = ev.clientX;
      ly = ev.clientY;
    });
    const stop3dDrag = () => { viewer3dState.dragging = false; };
    cv3d.addEventListener("pointerup", stop3dDrag);
    cv3d.addEventListener("pointercancel", stop3dDrag);
    cv3d.addEventListener("lostpointercapture", stop3dDrag);
    cv3d.addEventListener("wheel", (ev) => {
      ev.preventDefault();
      viewer3dState.zoom = Math.max(0.35, Math.min(3.5, viewer3dState.zoom * (ev.deltaY < 0 ? 1.12 : 0.89)));
    }, { passive: false });
  }
  $("#btn-3d-wireframe")?.addEventListener("click", () => { viewer3dState.wireframe = !viewer3dState.wireframe; });
  $("#btn-3d-autorotate")?.addEventListener("click", () => { viewer3dState.autoRotate = !viewer3dState.autoRotate; });
  $("#btn-3d-open-studio")?.addEventListener("click", () => {
    if (viewer3dState.modelId) window.openLibraryModelsInStudio([viewer3dState.modelId]);
  });

  $("#btn-plate-suggest-fillers")?.addEventListener("click", () => window.loadPlateFillerSuggestions("plate-filler-box"));
  $("#btn-open-plate-filler-top")?.addEventListener("click", () => window.loadPlateFillerSuggestions("library-filler-standalone-box"));

  const saveGamifAndReorderSettings = async () => {
    const gamifOn = Boolean($("#chk-gamification-enabled")?.checked ?? true);
    const leadDays = Math.max(1, Math.min(30, Number($("#inp-reorder-lead-days")?.value || 5)));
    applyGamificationVisibility(gamifOn);
    populateSort28Selects();
    try {
      await api("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({
          gamification_enabled: gamifOn,
          reorder_lead_days: leadDays,
        }),
      });
      toast(
        isPlLang()
          ? gamifOn
            ? `🏆 Grywalizacja RPG MAX włączona • czas dostawy: ${leadDays} dni`
            : `🛠️ Wyłączono grywalizację — czysty tryb profesjonalny • czas dostawy: ${leadDays} dni`
          : gamifOn
          ? `🏆 RPG Gamification MAX enabled • courier lead time: ${leadDays}d`
          : `🛠️ Gamification disabled — clean pro mode • courier lead time: ${leadDays}d`
      );
      await loadDashboard();
      if (state.recData) loadPersonalizedRecommendations(1, false);
    } catch (err) {
      toast(err.message, "error");
    }
  };
  $("#chk-gamification-enabled")?.addEventListener("change", saveGamifAndReorderSettings);
  $("#btn-save-gamif-reorder")?.addEventListener("click", saveGamifAndReorderSettings);

  // Dashboard Hero Recommendations & RPG MAX + 200+ Recommendation Hub Bindings
  $("#btn-dash-refresh-recs")?.addEventListener("click", () => fetchDashboardLiveHeroPicks(true));
  $("#btn-dash-open-rec-hub")?.addEventListener("click", () => {
    window.switchTab("models");
    if (typeof window.setPcModelsSub === "function") window.setPcModelsSub("picks");
    setTimeout(() => $("#rec-hub-card")?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
  });

  $("#btn-spin-idea")?.addEventListener("click", () => window.spinIdeaRoulette());
  $("#inp-rpg-ch-search")?.addEventListener(
    "input",
    debounce((e) => {
      state.rpgChSearch = e.target.value || "";
      window.setRpgSubView("challenges");
    }, 150)
  );
  $("#inp-cat-filter")?.addEventListener(
    "input",
    debounce((e) => {
      state.discoverCatSearch = e.target.value || "";
      renderDiscoverDepartmentsAndCategories();
    }, 120)
  );
  $("#btn-toggle-ideas-collapse")?.addEventListener("click", () => {
    state.curatedIdeasExpanded = !state.curatedIdeasExpanded;
    renderDiscoverCuratedIdeas();
  });

  $("#sel-rec-purpose")?.addEventListener("change", () => loadPersonalizedRecommendations(1, false));
  $("#sel-rec-time")?.addEventListener("change", () => loadPersonalizedRecommendations(1, false));
  $("#sel-rec-spool")?.addEventListener("change", () => loadPersonalizedRecommendations(1, false));
  $("#sel-rec-sort")?.addEventListener("change", () => loadPersonalizedRecommendations(1, false));
  $("#chk-rec-only-3mf")?.addEventListener("change", () => loadPersonalizedRecommendations(1, false));
  $("#btn-rec-shuffle")?.addEventListener("click", () => {
    state.recSeed += 1;
    state.dashRecSeed = state.recSeed;
    loadPersonalizedRecommendations(1, false);
  });
  $("#btn-rec-restore-dismissed")?.addEventListener("click", () => window.restoreAllDismissedRecommendations());
  $("#btn-rec-load-more")?.addEventListener("click", () => {
    loadPersonalizedRecommendations((state.recPage || 1) + 1, true);
  });

  $("#btn-search-alltime-top")?.addEventListener("click", () => {
    if ($("#inp-model-query")) $("#inp-model-query").value = "";
    syncSourcePillsUI("all", false);
    if ($("#sel-model-sort")) $("#sel-model-sort").value = "downloads";
    run3DModelSearch(1, false);
    $("#models-results-heading")?.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  $$("#model-sources-bar .source-engine-pill").forEach((pill) =>
    pill.addEventListener("click", () => {
      const plat = pill.dataset.srcPlat || "all";
      const isMultiToggle = plat !== "all" && plat !== "bookmarks";
      syncSourcePillsUI(plat, isMultiToggle);
      run3DModelSearch(1, false);
    })
  );

  $("#sel-model-platform")?.addEventListener("change", (e) => {
    syncSourcePillsUI(e.target.value, false);
    run3DModelSearch(1, false);
  });

  $("#sel-model-sort")?.addEventListener("change", () => run3DModelSearch(1, false));
  [
    "#chk-filter-only-3mf",
    "#chk-filter-my-spools",
    "#chk-filter-ams-palette",
    "#chk-filter-bilingual",
    "#inp-filter-finish-by",
    "#inp-filter-min-g",
    "#inp-filter-max-g",
    "#inp-filter-min-min",
    "#inp-filter-max-min",
    "#inp-filter-max-pln",
    "#sel-filter-material",
    "#sel-filter-spool",
    "#sel-flt-min-rating",
    "#inp-flt-min-downloads",
    "#inp-flt-min-likes",
    "#chk-flt-no-supports",
    "#chk-flt-no-hardware",
    "#chk-flt-multicolor",
    "#chk-flt-singlecolor",
    "#chk-flt-vasemode",
    "#chk-flt-fits-bed",
    "#chk-flt-hide-printed",
    "#chk-flt-bookmarked",
    "#chk-flt-can-inspect",
    "#chk-flt-open-license",
  ].forEach((sel) => {
    $(sel)?.addEventListener("change", () => run3DModelSearch(1, false));
  });

  $$(".js-finish-preset").forEach((btn) =>
    btn.addEventListener("click", () => {
      const raw = btn.dataset.finishPreset || "";
      const inp = $("#inp-filter-finish-by");
      if (!inp) return;
      if (raw.startsWith("+")) {
        const addM = Number(raw.slice(1)) || 60;
        const dt = new Date(Date.now() + addM * 60000);
        inp.value = `${String(dt.getHours()).padStart(2, "0")}:${String(dt.getMinutes()).padStart(2, "0")}`;
      } else {
        inp.value = raw;
      }
      $$(".js-finish-preset").forEach((b) => b.classList.toggle("active", b === btn));
      run3DModelSearch(1, false);
    })
  );

  $$(".js-g-preset").forEach((btn) =>
    btn.addEventListener("click", () => {
      const minG = Number(btn.dataset.minG || 0);
      const maxG = Number(btn.dataset.maxG || 0);
      if ($("#inp-filter-min-g")) $("#inp-filter-min-g").value = minG > 0 ? String(minG) : "";
      if ($("#inp-filter-max-g")) $("#inp-filter-max-g").value = maxG > 0 ? String(maxG) : "";
      run3DModelSearch(1, false);
    })
  );

  $$(".js-m-preset").forEach((btn) =>
    btn.addEventListener("click", () => {
      const minM = Number(btn.dataset.minM || 0);
      const maxM = Number(btn.dataset.maxM || 0);
      if ($("#inp-filter-min-min")) $("#inp-filter-min-min").value = minM > 0 ? String(minM) : "";
      if ($("#inp-filter-max-min")) $("#inp-filter-max-min").value = maxM > 0 ? String(maxM) : "";
      run3DModelSearch(1, false);
    })
  );

  $$(".js-pln-preset").forEach((btn) =>
    btn.addEventListener("click", () => {
      const pln = Number(btn.dataset.pln || 0);
      if ($("#inp-filter-max-pln")) $("#inp-filter-max-pln").value = pln > 0 ? String(pln) : "";
      run3DModelSearch(1, false);
    })
  );

  $("#btn-clear-pro-filters")?.addEventListener("click", () => window.clearAllProFilters());

  $("#btn-filter-spool-end")?.addEventListener("click", () => {
    state.spoolEndFilterActive = !state.spoolEndFilterActive;
    const btn = $("#btn-filter-spool-end");
    const maxGInp = $("#inp-filter-max-g");
    btn?.classList.toggle("active", state.spoolEndFilterActive);
    if (state.spoolEndFilterActive) {
      const spools = (state.dashboard?.spools || []).filter((s) => Number(s.free_after_queue_g ?? s.remaining_g) > 3);
      spools.sort((a, b) => Number(a.free_after_queue_g ?? a.remaining_g) - Number(b.free_after_queue_g ?? b.remaining_g));
      const lightest = spools[0];
      const limitG = lightest ? Math.max(5, Math.floor(Number(lightest.free_after_queue_g ?? lightest.remaining_g))) : 85;
      if (maxGInp) maxGInp.value = String(limitG);
      const pl = isPlLang();
      toast(
        lightest
          ? (pl
              ? `Ustawiono limit pod najlżejszą szpulę: ≤ ${limitG} g (${lightest.material} ${lightest.color_name})`
              : `Filtered to lightest spool: ≤ ${limitG} g (${lightest.material} ${lightest.color_name})`)
          : (pl ? `Ustawiono filtr końcówek szpuli: maks. ${limitG} g` : `Spool-end filter active: max ${limitG} g`)
      );
    } else if (maxGInp) {
      maxGInp.value = "";
    }
    run3DModelSearch(1, false);
  });

  $("#btn-load-more-models")?.addEventListener("click", () => {
    run3DModelSearch((state.modelSearchPage || 1) + 1, true);
  });

  $("#form-model-search").addEventListener("submit", (e) => {
    e.preventDefault();
    if ($("#sel-model-platform")?.value === "bookmarks") syncSourcePillsUI("all");
    run3DModelSearch(1, false);
  });
  $$("[data-q]").forEach((btn) =>
    btn.addEventListener("click", () => {
      $("#inp-model-query").value = btn.dataset.q;
      if ($("#sel-model-platform")?.value === "bookmarks") syncSourcePillsUI("all");
      run3DModelSearch(1, false);
    })
  );

  // AI Spaghetti Guard (Background single-frame LAN inspection — zero manual machine remote duplication)
  const runAiCheck = async () => {
    const modelLbl = resolvePrinterSpec().model;
    toast(isPlLang() ? `🤖 Skanowanie pojedynczej klatki LAN (${modelLbl})…` : `🤖 Inspecting camera snapshot (${modelLbl})…`);
    try {
      const res = await api("/api/ai-guard/check-now", { method: "POST" });
      if (res.ok) {
        toast(`🤖 AI (${String(res.engine || "AI").toUpperCase()}): ${trAiSummary(res.summary || res.summary_pl)}`, res.status === "alert" ? "error" : "info");
        loadDashboard();
      } else toast(res.error || (isPlLang() ? "Kamera niedostępna" : "Camera snapshot unavailable"), "error");
    } catch (err) {
      toast(err.message, "error");
    }
  };
  $("#btn-ai-check-now")?.addEventListener("click", runAiCheck);
  $("#btn-ai-test-settings")?.addEventListener("click", runAiCheck);

  const persistAiGuardEnabledInstant = async (enabledBool) => {
    const val = Boolean(enabledBool);
    if ($("#chk-ai-enabled")) $("#chk-ai-enabled").checked = val;
    if (state.dashboard?.settings) state.dashboard.settings.ai_guard_enabled = val;
    try {
      await api("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({ ai_guard_enabled: val }),
      });
      toast(
        val
          ? (isPlLang() ? "🤖 Strażnik AI WŁĄCZONY!" : "🤖 AI Spaghetti Guard turned ON!")
          : (isPlLang() ? "⚫ Strażnik AI WYŁĄCZONY (zatrzymano skanowanie i alerty)." : "⚫ AI Spaghetti Guard turned OFF (scanning & alerts halted).")
      );
      await loadDashboard();
    } catch (err) {
      toast(err.message, "error");
    }
  };

  $("#chk-ai-enabled")?.addEventListener("change", (e) => {
    persistAiGuardEnabledInstant(e.target.checked);
  });

  $("#btn-ai-toggle-dash")?.addEventListener("click", () => {
    const cur = Boolean(state.dashboard?.settings?.ai_guard_enabled ?? true);
    persistAiGuardEnabledInstant(!cur);
  });

  $("#btn-test-gemini-key")?.addEventListener("click", async () => {
    const out = $("#gemini-key-test-result");
    const rawKey = ($("#inp-gemini-key")?.value || "").trim();
    if (out) {
      out.className = "conn-test-box";
      out.textContent = isPlLang() ? "⏳ Testowanie klucza Gemini API…" : "⏳ Testing Gemini API key…";
    }
    try {
      const res = await api("/api/ai-guard/test-key", {
        method: "POST",
        body: JSON.stringify({ api_key: rawKey || null }),
      });
      if (out) {
        if (res.ok) {
          out.className = "conn-test-box ok";
          out.textContent = res.message || `✅ Connected (${res.model || "gemini-3-flash-preview"})`;
        } else {
          out.className = "conn-test-box err";
          out.textContent = `❌ ${res.error || "Invalid Gemini API key"}`;
        }
      }
    } catch (err) {
      if (out) {
        out.className = "conn-test-box err";
        out.textContent = `❌ ${err.message || "Request failed"}`;
      }
    }
  });

  $("#form-ai-guard").addEventListener("submit", async (e) => {
    e.preventDefault();
    const keyVal = ($("#inp-gemini-key")?.value || "").trim();
    await api("/api/settings", {
      method: "PATCH",
      body: JSON.stringify({
        ai_guard_enabled: $("#chk-ai-enabled").checked,
        ai_guard_auto_light: $("#chk-ai-autolight").checked,
        ai_guard_auto_pause: $("#chk-ai-autopause").checked,
        ai_guard_interval_sec: Number($("#inp-ai-interval").value),
        ai_guard_sensitivity: Number($("#inp-ai-sens").value),
        gemini_api_key: keyVal,
      }),
    });
    toast(isPlLang() ? "🤖 Zapisano ustawienia Strażnika AI kamery!" : "🤖 Saved AI Spaghetti Guard settings!");
    await loadDashboard();
  });

  // Smart Plug Wi-Fi & Night Auto-Off
  $("#btn-toggle-night-off").addEventListener("click", async () => {
    const next = !Boolean(state.dashboard?.smart_plug?.auto_off_armed);
    await api("/api/smart-plug/auto-off", { method: "POST", body: JSON.stringify({ armed: next }) });
    const pl = isPlLang();
    const offNoz = Math.round(Number(state.dashboard?.settings?.smart_plug_off_nozzle_c ?? 50));
    const offBed = Math.round(Number(state.dashboard?.settings?.bed_cooled_temp_c ?? 35));
    toast(
      next
        ? (pl ? `Uzbrojono Auto-Off na noc. Drukarka wyłączy się po ostygnięciu dyszy (<${window.fmtTemp(offNoz, 0)}) i stołu (≤${window.fmtTemp(offBed, 0)}).` : `Night Auto-Off armed. Power will cut once nozzle (<${window.fmtTemp(offNoz, 0)}) & bed (≤${window.fmtTemp(offBed, 0)}) cool.`)
        : (pl ? "Wyłączono Auto-Off na noc." : "Night Auto-Off disarmed.")
    );
    loadDashboard();
  });

  $("#sel-bambu-cloud-region")?.addEventListener("change", async (e) => {
    const reg = String(e.target.value || "global").toLowerCase();
    if ($("#cloud-region")) $("#cloud-region").value = reg;
    try {
      await api("/api/settings", { method: "PATCH", body: JSON.stringify({ bambu_cloud_region: reg }) });
      if (state.dashboard?.settings) state.dashboard.settings.bambu_cloud_region = reg;
      toast(isPlLang() ? `🌐 Zapisano region Bambu Cloud: ${reg.toUpperCase()}` : `🌐 Saved Bambu Cloud region: ${reg.toUpperCase()}`);
      loadDashboard();
    } catch (err) {
      toast(err.message || "Failed to save cloud region", "error");
    }
  });

  $("#form-smart-plug").addEventListener("submit", async (e) => {
    e.preventDefault();
    const offNozRaw = $("#inp-plug-off-nozzle")?.value;
    const offNozVal = Math.max(20, Math.min(120, Number(offNozRaw !== "" && offNozRaw != null ? offNozRaw : 50)));
    await api("/api/settings", {
      method: "PATCH",
      body: JSON.stringify({
        smart_plug_enabled: $("#chk-plug-enabled").checked,
        smart_plug_auto_off_night: Boolean($("#chk-smart-plug-auto-off")?.checked),
        smart_plug_type: $("#sel-plug-type").value,
        smart_plug_ip: $("#inp-plug-ip").value.trim(),
        smart_plug_user: $("#inp-plug-user").value.trim(),
        smart_plug_password: $("#inp-plug-pass").value,
        smart_plug_device_id: $("#inp-plug-devid").value.trim(),
        smart_plug_local_key: $("#inp-plug-key").value,
        smart_plug_off_nozzle_c: offNozVal,
      }),
    });
    toast(isPlLang() ? "Zapisano konfigurację smart-gniazdka Wi-Fi." : "Saved smart Wi-Fi plug settings.");
    loadDashboard();
  });

  $("#btn-plug-on").addEventListener("click", async () => {
    try {
      await api("/api/smart-plug/power", { method: "POST", body: JSON.stringify({ on: true }) });
      toast(isPlLang() ? "Włączono zasilanie gniazdka." : "Smart plug turned ON.");
      loadDashboard();
    } catch (err) { toast(err.message, "error"); }
  });

  $("#btn-plug-off").addEventListener("click", async () => {
    const pl = isPlLang();
    if (!confirm(pl ? "Wyłączyć teraz zasilanie smart-gniazdka drukarki?" : "Turn off printer smart plug power now?")) return;
    try {
      await api("/api/smart-plug/power", { method: "POST", body: JSON.stringify({ on: false }) });
      toast(pl ? "Wyłączono zasilanie gniazdka." : "Smart plug turned OFF.");
      loadDashboard();
    } catch (err) { toast(err.message, "error"); }
  });

  // Bambu Studio Launcher (Manual printer remote buttons removed in favor of Bambu Handy / Bambu Studio role split)
  const launchStudio = () => window.openProjectInStudio(null);
  $("#btn-launch-studio-top")?.addEventListener("click", launchStudio);
  $("#btn-open-bambu-studio")?.addEventListener("click", launchStudio);
  $("#btn-refresh-studio")?.addEventListener("click", loadBambuStudioTab);

  $("#inp-analyze-3mf").addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    try {
      const fd = new FormData();
      fd.append("file", f);
      toast(isPlLang() ? "Analizowanie pliku .3mf…" : "Analyzing .3mf file…");
      const res = await api("/api/studio/analyze-3mf", { method: "POST", body: fd });
      const box = $("#studio-analyzed-result");
      box.classList.remove("hidden");
      box.innerHTML = renderProjectCard(res);
    } catch (err) {
      toast(`⚠️ ${err?.message || "3MF analysis failed"}`, "error");
    } finally {
      e.target.value = "";
    }
  });

  $("#btn-load-sdcard").addEventListener("click", async () => {
    const pl = isPlLang();
    const folder = $("#sdcard-folder-select").value;
    const box = $("#sdcard-files-list");
    box.innerHTML = `<p class="muted-line">${pl ? "Łączenie z kartą SD drukarki po FTPS…" : "Connecting to printer SD card via FTPS…"}</p>`;
    let res;
    try {
      res = await api(`/api/sdcard/files?folder=${encodeURIComponent(folder)}`);
    } catch (err) {
      box.innerHTML = `<p class="muted-line">⚠️ ${esc(err?.message || (pl ? "Błąd połączenia z kartą SD" : "SD card connection error"))}</p>`;
      return;
    }
    const files = Array.isArray(res?.files) ? res.files : [];
    box.innerHTML = files.length
      ? files.map((f) => `<div class="log-item"><div><strong>${esc(f.name)}</strong><div class="muted-line">${esc(f.folder)} • ${f.size_mb} MB</div></div><a href="/api/sdcard/download?path=${encodeURIComponent(f.remote_path)}" class="btn btn-secondary btn-sm" style="text-decoration:none">${pl ? "Pobierz" : "Download"}</a></div>`).join("")
      : `<p class="muted-line">${pl ? "Brak plików w wybranym folderze." : "No files in selected folder."}</p>`;
  });

  $("#btn-add-maint").addEventListener("click", async () => {
    const pl = isPlLang();
    const name = prompt(pl ? "Nazwa zadania serwisowego:" : "Maintenance task name:");
    if (!name || !name.trim()) return;
    const rawHrs = prompt(pl ? "Interwał (godz.):" : "Interval (hours):", "100");
    if (rawHrs === null) return;
    const hrs = Number(String(rawHrs).replace(",", ".").trim());
    if (!Number.isFinite(hrs) || hrs <= 0) {
      toast(pl ? "Podaj dodatnią liczbę godzin (np. 100)." : "Enter a positive number of hours (e.g. 100).", "error");
      return;
    }
    await api("/api/maintenance", { method: "POST", body: JSON.stringify({ name: name.trim(), interval_hours: hrs }) });
    loadMaintenanceAndAnalytics();
  });

  const runFullCloudImport = async () => {
    const pl = isPlLang();
    toast(pl ? "Pobieranie pełnej historii z Bambu Cloud…" : "Fetching full print history from Bambu Cloud…");
    const res = await api("/api/cloud/import-full-history", { method: "POST" });
    if (res.ok) toast(pl ? `Historia zsynchronizowana (nowe: ${res.imported}, łącznie w chmurze: ${res.total_cloud_tasks}).` : `History synced (new: ${res.imported}, cloud total: ${res.total_cloud_tasks}).`);
    loadDashboard();
    if (state.activeTab === "prints") loadPrints();
  };
  $("#btn-import-full-cloud").addEventListener("click", runFullCloudImport);
  $("#btn-cloud-full-settings").addEventListener("click", runFullCloudImport);

  $$("[data-dry-hrs]").forEach((btn) => btn.addEventListener("click", () => { $("#dry-hours").value = btn.dataset.dryHrs; }));
  $("#form-dry").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (state._drySaving) return;
    state._drySaving = true;
    const submitBtn = e.currentTarget?.querySelector("button[type='submit']");
    if (submitBtn) submitBtn.disabled = true;
    try {
      const intRaw = $("#dry-interval-days").value.trim();
      const rawWhen = ($("#dry-when").value || "").trim();
      const parsedWhen = rawWhen ? new Date(rawWhen) : null;
      const driedAtIso = parsedWhen && Number.isFinite(parsedWhen.getTime()) ? parsedWhen.toISOString() : rawWhen;
      await api(`/api/spools/${$("#dry-spool-id").value}/dry`, {
        method: "POST",
        body: JSON.stringify({
          dried_at: driedAtIso,
          duration_hours: Number($("#dry-hours").value),
          temp_c: Number($("#dry-temp").value),
          dry_interval_days: intRaw !== "" ? Number(intRaw) : null,
          notes: $("#dry-notes").value,
        }),
      });
      closeModal("modal-dry");
      toast(isPlLang() ? "🔥 Zapisano suszenie!" : "🔥 Drying session saved!");
      loadDashboard();
      if (typeof loadPcGlobalDryingHistory === "function") loadPcGlobalDryingHistory();
    } catch (err) {
      toast(err.message || "Drying save error", "error");
    } finally {
      state._drySaving = false;
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  $("#btn-snooze-drying-modal").addEventListener("click", async () => {
    const id = Number($("#dry-spool-id").value);
    closeModal("modal-dry");
    await window.snoozeDrying(id);
  });

  $("#btn-start-dryer-timer")?.addEventListener("click", async () => {
    const id = Number($("#dry-spool-id").value);
    if (!id) return;
    await window.startSpoolDryer(id, Number($("#dry-hours").value || 6), Number($("#dry-temp").value || 55), $("#dry-notes").value.trim());
  });
  $("#btn-stop-dryer-complete")?.addEventListener("click", async () => {
    const id = Number($("#dry-spool-id").value);
    if (!id) return;
    await window.stopSpoolDryer(id, true);
  });
  $("#btn-stop-dryer-cancel")?.addEventListener("click", async () => {
    const id = Number($("#dry-spool-id").value);
    if (!id) return;
    await window.stopSpoolDryer(id, false);
  });

  setInterval(() => {
    let anyExpired = false;
    document.querySelectorAll("[data-dryer-until]").forEach((el) => {
      const iso = el.getAttribute("data-dryer-until");
      if (!iso) return;
      const ms = parseUtcIsoMs(iso);
      if (!Number.isFinite(ms)) return;
      const diffMs = ms - Date.now();
      if (diffMs <= 0) {
        el.removeAttribute("data-dryer-until");
        anyExpired = true;
        if (el.id === "dry-active-countdown") {
          el.textContent = "";
          $("#dry-active-banner")?.classList.add("hidden");
        } else {
          el.classList.remove("drying");
          el.classList.add("dry");
          el.textContent = `🔥 ${_t("dry.state_dry", "Dry")}`;
        }
        return;
      }
      const rem = Math.max(0, Math.floor(diffMs / 1000));
      if (el.id === "dry-active-countdown") {
        const suffix = (el.textContent || "").split("•")[1] || "";
        el.textContent = suffix ? `${formatDryerCountdown(rem)} •${suffix}` : formatDryerCountdown(rem);
      } else {
        el.textContent = `🔥 ${_t("dry.state_drying", "Drying")} ${formatDryerCountdown(rem)}`;
      }
    });
    if (anyExpired) debouncedFetchDashboard();
  }, 30000);

  $("#btn-toggle-cooldown").addEventListener("click", async () => {
    const next = !Boolean(state.dashboard?.printer?.bed_cooldown_waiting);
    await api("/api/printer/bed-cooldown-watch", { method: "POST", body: JSON.stringify({ arm: next }) });
    loadDashboard();
  });

  $("#btn-cool-bed-now")?.addEventListener("click", async () => {
    const pl = isPlLang();
    const isCooling = Boolean(state.dashboard?.printer?.active_bed_cooling);
    try {
      const res = await api("/api/printer/cool-bed-now", {
        method: "POST",
        body: JSON.stringify({ arm: !isCooling }),
      });
      if (res?.stopped) {
        toast(pl ? "⏹️ Zatrzymano aktywne chłodzenie stołu." : "⏹️ Active bed cooling stopped.");
      } else if (res?.already_cool) {
        toast(
          pl
            ? `✅ Stół jest już chłodny (${window.fmtTemp(Number(res.current_bed_c || 0), 1)} ≤ ${window.fmtTemp(Math.round(res.target_c || 35), 0)})!`
            : `✅ Build plate is already cool (${window.fmtTemp(Number(res.current_bed_c || 0), 1)} ≤ ${window.fmtTemp(Math.round(res.target_c || 35), 0)})!`
        );
      } else if (res?.ok) {
        toast(
          pl
            ? `❄️💨 Włączono aktywne chłodzenie stołu (100% nawiew do ≤${window.fmtTemp(Math.round(res.target_c || 35), 0)}, grzałki OFF)!`
            : `❄️💨 Active bed cooling engaged (100% fan until ≤${window.fmtTemp(Math.round(res.target_c || 35), 0)}, heaters OFF)!`
        );
      } else {
        toast(res?.error || (pl ? "⚠️ Nie udało się włączyć chłodzenia stołu." : "⚠️ Could not start active bed cooling."), "error");
      }
      loadDashboard();
    } catch (err) {
      toast(err?.message || (pl ? "Błąd sterowania chłodzeniem" : "Bed cooling error"), "error");
    }
  });

  $("#btn-open-notifs").addEventListener("click", openNotificationsModal);
  $("#btn-notifs-clear").addEventListener("click", async () => {
    await api("/api/notifications", { method: "DELETE" });
    openNotificationsModal();
    loadDashboard();
  });
  const triggerTestNotif = () => api("/api/notifications/test", { method: "POST" });
  $("#btn-test-notif").addEventListener("click", triggerTestNotif);
  $("#btn-notifs-test-modal").addEventListener("click", triggerTestNotif);
  $("#btn-enable-browser-notif").addEventListener("click", () => {
    if (typeof Notification === "undefined" || typeof Notification.requestPermission !== "function") {
      toast(isPlLang() ? "Powiadomienia przeglądarki nie są obsługiwane w tej przeglądarce / kontekście HTTP." : "Browser notifications are not supported in this browser or HTTP context.", "warning");
      return;
    }
    Notification.requestPermission();
  });

  // Keep both bed_cooled_temp_c inputs synchronized so saving either form never overwrites the other
  $("#inp-workshop-bed-cool-temp")?.addEventListener("input", (e) => {
    if ($("#inp-bed-cooled-temp")) $("#inp-bed-cooled-temp").value = e.target.value;
  });
  $("#inp-bed-cooled-temp")?.addEventListener("input", (e) => {
    if ($("#inp-workshop-bed-cool-temp")) $("#inp-workshop-bed-cool-temp").value = e.target.value;
  });

  $("#form-notifications").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const bedCoolVal = Math.max(20, Math.min(80, Number($("#inp-bed-cooled-temp").value || 35)));
      if ($("#inp-workshop-bed-cool-temp")) $("#inp-workshop-bed-cool-temp").value = String(bedCoolVal);
      await api("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({
          notify_windows_toast: $("#chk-notif-win").checked,
          notify_browser: $("#chk-notif-browser").checked,
          notify_sound: $("#chk-notif-sound").checked,
          notify_print_finish: $("#chk-notif-finish").checked,
          notify_print_failed: $("#chk-notif-failed").checked,
          notify_stage_changes: $("#chk-notif-stages").checked,
          notify_progress_milestones: $("#chk-notif-milestones").checked,
          notify_bed_cooled: $("#chk-notif-bed").checked,
          notify_drying_reminder: $("#chk-notif-drying").checked,
          notify_low_spool: Boolean($("#chk-notif-low-spool")?.checked ?? true),
          notify_maintenance_due: Boolean($("#chk-notif-maint")?.checked ?? true),
          notify_ams_humidity: Boolean($("#chk-notif-ams-hum")?.checked ?? true),
          notify_printer_offline: Boolean($("#chk-notif-printer-offline")?.checked ?? true),
          notify_printer_online: Boolean($("#chk-notif-printer-online")?.checked ?? true),
          bed_cooled_temp_c: bedCoolVal,
          dry_days_pa_tpu: Math.max(1, Math.min(3650, Math.round(Number($("#inp-dry-days-pa-tpu")?.value || 3)))),
          dry_days_petg_abs: Number($("#inp-dry-days-petg").value) > 0 ? Math.min(3650, Math.round(Number($("#inp-dry-days-petg").value))) : 7,
          dry_days_pla: Math.max(1, Math.min(3650, Math.round(Number($("#inp-dry-days-pla").value || 30)))),
          maintenance_warn_before_hours: Math.max(0, Math.min(500, Number($("#inp-maint-warn-h")?.value ?? 5))),
          ams_humidity_alert_pct: Math.max(10, Math.min(95, Math.round(Number($("#inp-ams-hum-pct")?.value ?? 35)))),
          quiet_hours_enabled: Boolean($("#chk-quiet-hours")?.checked),
          quiet_hours_start: $("#inp-quiet-start")?.value || "22:00",
          quiet_hours_end: $("#inp-quiet-end")?.value || "07:00",
          ntfy_topic: $("#inp-ntfy-topic").value.trim(),
          discord_webhook_url: $("#inp-discord-webhook").value.trim(),
        }),
      });
      toast(isPlLang() ? "🔔 Zapisano ustawienia powiadomień oraz Ciszy Nocnej!" : "🔔 Saved notification & Quiet Hours settings!");
      loadDashboard();
    } catch (err) {
      toast(err.message || "Notification settings error", "error");
    }
  });

  $("#spool-catalog-color-search").addEventListener("change", (e) => {
    const m = e.target.value.match(/^(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\((#[0-9A-Fa-f]{6})\)$/);
    if (m) {
      $("#spool-brand").value = m[1].trim();
      const parsed = parseCatalogMaterialLine(m[2].trim());
      setSpoolMaterialSafe(parsed.material, parsed.subtype);
      $("#spool-color-name").value = m[3].trim();
      syncPcSpoolHexInputs(m[4]);
      toggleSpoolCatalogVisualPicker(false);
    }
  });
  $("#spool-catalog-color-search").addEventListener("focus", () => {
    if (state.catalogs?.colors?.length) toggleSpoolCatalogVisualPicker(true);
  });
  $("#spool-catalog-color-search").addEventListener("input", (e) => {
    if (state.catalogs?.colors?.length) {
      toggleSpoolCatalogVisualPicker(true);
      renderSpoolCatalogVisualPicker(e.target.value);
    }
  });
  $("#spool-color-hex")?.addEventListener("input", (e) => {
    syncPcSpoolHexInputs(e.target.value);
  });
  $("#spool-color-hex-text")?.addEventListener("input", (e) => {
    const norm = normalizePcHex6(e.target.value);
    if (norm) {
      if ($("#spool-color-hex")) $("#spool-color-hex").value = norm.toLowerCase();
      renderPcSpoolQuickSwatches(norm);
    }
  });
  $("#spool-color-hex-text")?.addEventListener("change", (e) => {
    const norm = normalizePcHex6(e.target.value);
    syncPcSpoolHexInputs(norm || $("#spool-color-hex")?.value || "#00ae42");
  });
  $("#spool-brand-preset").addEventListener("change", (e) => {
    const [b, cw] = e.target.value.split("|");
    $("#spool-brand").value = b.split("—")[0].split("-")[0].trim();
    $("#spool-core-weight").value = cw;
  });

  $("#btn-add-spool").addEventListener("click", () => openNewSpoolModal());

  $("#form-spool").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (state._spoolSaving) return;
    state._spoolSaving = true;
    const formEl = e.currentTarget;
    const submitBtn = formEl?.querySelector("button[type='submit']");
    if (submitBtn) submitBtn.disabled = true;
    try {
      const id = $("#spool-id").value;
      const costRaw = $("#spool-cost").value.trim();
      const parseOptNum = (sel, isInt = false, dsKey = "") => {
        const rawVal = $(sel)?.value ?? (dsKey && formEl?.dataset ? formEl.dataset[dsKey] : "");
        const raw = String(rawVal ?? "").trim();
        if (raw === "") return null;
        const n = Number(raw);
        return Number.isFinite(n) ? (isInt ? Math.round(n) : n) : null;
      };
      const eanRaw = String($("#spool-ean-barcode")?.value ?? formEl?.dataset?.eanBarcode ?? "").trim();
      const diamVal = parseOptNum("#spool-diameter-mm", false, "diameterMm");
      let parsedFlow = parseOptNum("#spool-flow-ratio", false);
      if (parsedFlow !== null && parsedFlow >= 50 && parsedFlow <= 150) {
        parsedFlow = Number((parsedFlow / 100.0).toFixed(4));
      }
      const payload = {
        brand: $("#spool-brand").value,
        material: $("#spool-material").value,
        subtype: $("#spool-subtype").value,
        color_name: $("#spool-color-name").value,
        color_hex: $("#spool-color-hex").value,
        label_weight: Number($("#spool-label-weight").value),
        remaining_grams: Number($("#spool-remaining").value),
        core_weight: Number($("#spool-core-weight").value),
        cost_per_kg: costRaw ? Number(costRaw) : null,
        clear_custom_cost: !costRaw,
        flow_ratio: parsedFlow,
        pa_k: parseOptNum("#spool-pa-k", false),
        density_g_cm3: parseOptNum("#spool-density", false),
        nozzle_temp: parseOptNum("#spool-nozzle-temp", true),
        bed_temp: parseOptNum("#spool-bed-temp", true),
        ean_barcode: eanRaw || null,
        nozzle_temp_min: parseOptNum("#spool-nozzle-temp-min", true, "nozzleTempMin"),
        nozzle_temp_max: parseOptNum("#spool-nozzle-temp-max", true, "nozzleTempMax"),
        notes: $("#spool-notes").value,
        is_refill: Boolean($("#spool-is-refill")?.checked),
      };
      if (diamVal !== null) payload.diameter_mm = diamVal;
      const orig = state._editSpoolOrig;
      if (
        id &&
        orig &&
        orig.id === String(id) &&
        String($("#spool-remaining").value) === orig.remaining &&
        String($("#spool-label-weight").value) === orig.label
      ) {
        delete payload.remaining_grams;
        delete payload.label_weight;
      }
      if (id) await api(`/api/spools/${id}`, { method: "PATCH", body: JSON.stringify(payload) });
      else await api("/api/spools", { method: "POST", body: JSON.stringify(payload) });
      closeModal("modal-spool");
      loadDashboard();
    } catch (err) {
      toast(err.message || "Spool save error", "error");
    } finally {
      state._spoolSaving = false;
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  $("#form-weigh").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (state._weighSaving) return;
    state._weighSaving = true;
    const submitBtn = e.currentTarget?.querySelector("button[type='submit']");
    if (submitBtn) submitBtn.disabled = true;
    try {
      const wRes = await api(`/api/spools/${$("#weigh-spool-id").value}/weigh`, {
        method: "POST",
        body: JSON.stringify({ gross_weight_g: Number($("#weigh-gross").value), core_weight_g: Number($("#weigh-core").value) }),
      });
      closeModal("modal-weigh");
      if (wRes?.waste_calibration?.updated) {
        const wc = wRes.waste_calibration;
        toast(
          isPlLang()
            ? `🎯 Skalibrowano współczynnik strat: ${Number(wc.old_waste_pct).toFixed(1)}% → ${Number(wc.new_waste_pct).toFixed(1)}% (dryft ${wc.drift_g >= 0 ? "+" : ""}${Number(wc.drift_g).toFixed(1)} g / ${Math.round(wc.sample_grams)} g)`
            : `🎯 Self-calibrated waste factor: ${Number(wc.old_waste_pct).toFixed(1)}% → ${Number(wc.new_waste_pct).toFixed(1)}% (drift ${wc.drift_g >= 0 ? "+" : ""}${Number(wc.drift_g).toFixed(1)} g / ${Math.round(wc.sample_grams)} g)`,
          "success"
        );
      }
      loadDashboard();
    } catch (err) {
      toast(err.message || "Weigh update error", "error");
    } finally {
      state._weighSaving = false;
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  $("#form-assign").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/slots/assign", {
        method: "POST",
        body: JSON.stringify({
          ams_id: Number($("#assign-ams-id").value),
          slot_id: Number($("#assign-slot-id").value),
          spool_id: Number($("#assign-spool-select").value),
          manual_lock: $("#assign-manual-lock").checked,
        }),
      });
      closeModal("modal-assign");
      loadDashboard();
    } catch (err) {
      toast(err.message || "Slot assign error", "error");
    }
  });

  $("#btn-unassign-slot").addEventListener("click", async () => {
    try {
      await api("/api/slots/unassign", { method: "POST", body: JSON.stringify({ ams_id: Number($("#assign-ams-id").value), slot_id: Number($("#assign-slot-id").value) }) });
      closeModal("modal-assign");
      loadDashboard();
    } catch (err) {
      toast(err.message || "Slot unassign error", "error");
    }
  });

  const runSync = async () => {
    try {
      const res = await api("/api/cloud/sync", { method: "POST" });
      const cfm = res.cloud_filament_manager || {};
      if (!res.ok) {
        toast(res.error || "Sync failed", "error");
      } else if (cfm.error && !cfm.skipped) {
        toast(
          isPlLang()
            ? `⚠️ Wydruki: +${res.imported || 0}, ale błąd Filament Managera Bambu: ${cfm.error}`
            : `⚠️ Prints: +${res.imported || 0}, but Bambu Filament Manager error: ${cfm.error}`,
          "error"
        );
      } else {
        const fmSummary = cfm.ok
          ? (isPlLang()
              ? ` • Szpule Handy: akt. ${cfm.updated || 0}, dod. ${cfm.created || 0}, z Handy +${cfm.imported || 0}${cfm.deleted ? `, usun. ${cfm.deleted}` : ""}`
              : ` • Handy spools: upd ${cfm.updated || 0}, new ${cfm.created || 0}, from Handy +${cfm.imported || 0}${cfm.deleted ? `, del ${cfm.deleted}` : ""}`)
          : "";
        toast(
          isPlLang()
            ? `Cloud zsynchronizowany (wydruki: +${res.imported || 0}${fmSummary}).`
            : `Cloud synced (prints: +${res.imported || 0}${fmSummary}).`,
          "info"
        );
      }
      loadDashboard();
    } catch (err) {
      toast(err.message || "Cloud sync error", "error");
    }
  };
  $("#btn-quick-sync").addEventListener("click", runSync);
  $("#btn-cloud-sync-now").addEventListener("click", runSync);
  $("#btn-refresh-access-code").addEventListener("click", async () => {
    const res = await api("/api/cloud/refresh-access-code", { method: "POST" });
    toast(res.ok ? `Access Code: ${res.access_code}` : res.message);
    loadDashboard();
  });

  $("#prints-search").addEventListener("input", debounce(loadPrints, 260));
  $("#prints-status-filter").addEventListener("change", loadPrints);
  $("#prints-source-filter").addEventListener("change", loadPrints);
  $("#prints-fav-only").addEventListener("change", loadPrints);
  $("#btn-export-prints-csv")?.addEventListener("click", () => window.exportCsvToDiskAndReveal("prints", "prints-csv-banner"));
  $("#btn-export-spools-csv")?.addEventListener("click", () => window.exportCsvToDiskAndReveal("spools", "spools-csv-banner"));

  // Backup Center & Cloud Sync Handlers
  $("#btn-refresh-backups")?.addEventListener("click", () => loadBackupsOverview());
  $("#btn-reveal-db-path")?.addEventListener("click", () => {
    const dbP = $("#btn-reveal-db-path")?.dataset?.dbPath || $("#backup-db-path")?.textContent || "";
    window.revealPathOnDisk(dbP);
  });

  $("#btn-backup-run-now")?.addEventListener("click", async (e) => {
    if (state._backupRunning) return;
    state._backupRunning = true;
    const btn = e.currentTarget;
    if (btn) btn.disabled = true;
    const pl = isPlLang();
    const { flags, allTargetChks } = collectBackupSyncFlagsFromDom();
    const selectedIds = allTargetChks.filter((c) => c.checked).map((c) => c.dataset.targetId).filter(Boolean);
    const selectedPaths = allTargetChks.filter((c) => c.checked).map((c) => c.dataset.targetPath).filter(Boolean);
    const customDir = sanitizeBackupCustomDir($("#inp-backup-custom-dir")?.value || "");
    toast(pl ? "Tworzenie pełnej kopii zapasowej .zip (SQLite + ustawienia + 3 arkusze CSV)…" : "Creating full .zip backup (SQLite + settings + 3 CSV sheets)…");
    try {
      // Persist current cloud/local target checkboxes first so backend run_backup_now() syncs exact checked folders!
      if (allTargetChks.length) {
        await api("/api/settings", {
          method: "PATCH",
          body: JSON.stringify({
            ...flags,
            backup_local_dir: customDir,
          }),
        });
      }
      const res = await api("/api/backups/run", {
        method: "POST",
        body: JSON.stringify({
          targets: selectedIds,
          target_paths: selectedPaths,
          custom_dir: customDir || null,
        }),
      });
      const paths = normalizePathsFromApiResponse(res);
      const remoteNote = res.remote_summary || res.cloud_status || "";
      renderSavedPathsBanner(
        $("#backup-action-result-banner"),
        `${pl ? "<strong>Utworzono pełną kopię zapasową .zip (baza + ustawienia + 3 arkusze CSV).</strong>" : "<strong>Full .zip backup created (DB + settings + 3 CSV sheets).</strong>"} ${remoteNote ? `<span class="muted-line">(${esc(remoteNote)})</span>` : ""}`,
        paths,
        `<a href="/api/backup/download" class="btn btn-secondary btn-sm" style="text-decoration:none">${pl ? "Pobierz .db" : "Download .db"}</a>`
      );
      toast(pl ? `Zapisano kopię zapasową .zip (${paths.length || 1} lokalizacji).` : `Saved .zip backup (${paths.length || 1} location(s)).`);
      await loadBackupsOverview();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      state._backupRunning = false;
      if (btn) btn.disabled = false;
    }
  });

  $("#btn-backup-export-csv")?.addEventListener("click", () => {
    window.exportCsvToDiskAndReveal("all", "backup-action-result-banner");
  });

  $("#inp-restore-backup")?.addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const pl = isPlLang();
    const confirmMsg = pl
      ? `⚠️ Zaimportować bazę danych i ustawienia z pliku „${f.name}”?\n\nObecna baza zostanie automatycznie zabezpieczona przed nadpisaniem.`
      : `⚠️ Import database & settings from "${f.name}"?\n\nYour current database will be backed up automatically before importing.`;
    if (!confirm(confirmMsg)) {
      e.target.value = "";
      return;
    }
    const fd = new FormData();
    fd.append("file", f);
    toast(pl ? `♻️ Importowanie danych z „${f.name}”…` : `♻️ Importing data from "${f.name}"…`);
    try {
      const res = await api("/api/backup/import", { method: "POST", body: fd });
      const spC = Number(res.spools ?? res.restored_spools ?? 0);
      const prC = Number(res.printers ?? res.restored_printers ?? 0);
      const hiC = Number(res.prints ?? res.restored_prints ?? 0);
      const summaryTxt = pl
        ? `✅ Zaimportowano pomyślnie! Drukarki: ${prC}, Szpule: ${spC}, Wydruki: ${hiC}.`
        : `✅ Import complete! Printers: ${prC}, Spools: ${spC}, Prints: ${hiC}.`;
      toast(summaryTxt);
      const bannerEl = document.getElementById("backup-action-result-banner");
      if (bannerEl) {
        bannerEl.classList.remove("hidden");
        bannerEl.innerHTML = `<strong>${esc(summaryTxt)}</strong>`;
      }
      await loadDashboard();
      await loadBackupsOverview();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      e.target.value = "";
    }
  });

  $("#form-backups")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const { flags, allTargetChks } = collectBackupSyncFlagsFromDom();
    const selectedIds = allTargetChks.filter((c) => c.checked).map((c) => c.dataset.targetId).filter(Boolean);
    const selectedPaths = allTargetChks.filter((c) => c.checked).map((c) => c.dataset.targetPath).filter(Boolean);
    const customDir = sanitizeBackupCustomDir($("#inp-backup-custom-dir")?.value || "");
    if ($("#inp-backup-custom-dir") && $("#inp-backup-custom-dir").value !== customDir) {
      $("#inp-backup-custom-dir").value = customDir;
    }
    const payload = {
      backup_auto_enabled: Boolean($("#chk-backup-auto")?.checked),
      backup_after_print: Boolean($("#chk-backup-after-print")?.checked),
      backup_include_thumbnails: Boolean($("#chk-backup-include-thumbs")?.checked),
      backup_interval_hours: Math.max(1, Number($("#inp-backup-interval-h")?.value || 24)),
      backup_keep_count: Math.max(1, Number($("#inp-backup-keep-count")?.value || 10)),
      backup_local_dir: customDir,
      webdav_url: ($("#inp-webdav-url")?.value || "").trim(),
      webdav_user: ($("#inp-webdav-user")?.value || "").trim(),
      ...flags,
    };
    const dbxTok = ($("#inp-dropbox-token")?.value || "").trim();
    if (dbxTok) {
      payload.dropbox_access_token = dbxTok;
    }
    const wPass = $("#inp-webdav-pass")?.value || "";
    if (wPass) {
      payload.webdav_password = wPass;
    }
    try {
      await api("/api/settings", { method: "PATCH", body: JSON.stringify(payload) });
      toast(
        isPlLang()
          ? "💾 Zapisano harmonogram kopii zapasowych i wybrane foldery chmurowe!"
          : "💾 Saved backup schedule and selected cloud folders!"
      );
      await loadBackupsOverview();
      await loadDashboard();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Multi-Vendor Fleet, 60-Second Add-Printer Wizard & AMS Cascade Configuration
  $("#inp-pr-driver")?.addEventListener("change", (e) => {
    const drv = e.target.value;
    toggleEditPrinterDriverFields(drv);
    if ($("#inp-pr-port")) {
      $("#inp-pr-port").value = drv === "bambu" ? "8883" : drv === "moonraker" ? "7125" : "80";
    }
    const modHint = drv === "bambu" ? ($("#inp-pr-model")?.value || "") : (($("#inp-pr-custom-model")?.value || "").trim() || "Custom Printer");
    updatePrinterSpecHint(modHint);
  });
  $("#inp-pr-custom-model")?.addEventListener("input", (e) => {
    if (($("#inp-pr-driver")?.value || "bambu").toLowerCase() !== "bambu") {
      updatePrinterSpecHint((e.target.value || "").trim() || "Custom Printer");
    }
  });

  $("#add-pr-preset")?.addEventListener("change", (e) => applyWizardPreset(e.target.value));
  $("#add-pr-driver")?.addEventListener("change", (e) => toggleWizardDriverFields(e.target.value));
  $("#add-pr-port")?.addEventListener("input", (e) => { e.target.dataset.userEdited = "1"; });
  $("#add-pr-name")?.addEventListener("input", (e) => { e.target.dataset.userEdited = "1"; });
  $("#btn-auto-scan-lan")?.addEventListener("click", () => window.runLanPrinterAutoDiscovery(window.__testDiscoverTargets || null));
  renderWizardSetupGuide($("#add-pr-driver")?.value || "bambu");

  $("#btn-test-add-printer")?.addEventListener("click", () => {
    const drv = $("#add-pr-driver")?.value || "bambu";
    runPrinterConnectionTest(
      {
        driver_type: drv,
        ip_address: ($("#add-pr-ip")?.value || "").trim(),
        port: Number($("#add-pr-port")?.value || (drv === "bambu" ? 8883 : drv === "moonraker" ? 7125 : 80)),
        api_key: ($("#add-pr-apikey")?.value || "").trim(),
        access_code: ($("#add-pr-code")?.value || "").trim(),
        serial_number: ($("#add-pr-serial")?.value || "").trim(),
        camera_url: ($("#add-pr-camera-url")?.value || "").trim(),
      },
      "wiz-test-result"
    );
  });

  $("#btn-test-active-printer")?.addEventListener("click", () => {
    const drv = $("#inp-pr-driver")?.value || "bambu";
    runPrinterConnectionTest(
      {
        printer_id: state.dashboard?.printer_config?.id ?? null,
        driver_type: drv,
        ip_address: ($("#inp-pr-ip")?.value || "").trim(),
        port: Number($("#inp-pr-port")?.value || (drv === "bambu" ? 8883 : drv === "moonraker" ? 7125 : 80)),
        api_key: ($("#inp-pr-apikey")?.value || "").trim(),
        access_code: ($("#inp-pr-code")?.value || "").trim(),
        serial_number: ($("#inp-pr-serial")?.value || "").trim(),
        camera_url: ($("#inp-pr-camera-url")?.value || "").trim(),
      },
      "active-pr-test-result"
    );
  });

  $("#inp-pr-model")?.addEventListener("change", (e) => {
    const mod = normalizeModelName(e.target.value);
    updatePrinterSpecHint(mod);
    const sp = PRINTER_MODEL_SPECS[mod];
    const amsSel = $("#inp-pr-ams-type");
    if (sp && amsSel && amsSel.value !== "none") {
      if ((mod === "A1 Mini" || mod === "A1") && amsSel.value !== "ams_lite") {
        amsSel.value = "ams_lite";
        if ($("#inp-pr-ams-count")) $("#inp-pr-ams-count").value = "1";
      } else if (mod !== "A1 Mini" && mod !== "A1" && amsSel.value === "ams_lite") {
        amsSel.value = sp.default_ams || "ams_std";
      }
    }
  });

  $("#inp-pr-ams-type")?.addEventListener("change", (e) => {
    const cntSel = $("#inp-pr-ams-count");
    if (!cntSel) return;
    if (e.target.value === "none") cntSel.value = "0";
    else if (cntSel.value === "0") cntSel.value = "1";
  });

  $("#add-pr-model")?.addEventListener("change", (e) => {
    const mod = normalizeModelName(e.target.value);
    const sp = PRINTER_MODEL_SPECS[mod];
    if (sp && $("#add-pr-ams-type")) {
      $("#add-pr-ams-type").value = sp.default_ams || "ams_std";
      if ($("#add-pr-ams-count")) $("#add-pr-ams-count").value = "1";
    }
  });

  $("#add-pr-ams-type")?.addEventListener("change", (e) => {
    const cntSel = $("#add-pr-ams-count");
    if (!cntSel) return;
    if (e.target.value === "none") cntSel.value = "0";
    else if (cntSel.value === "0") cntSel.value = "1";
  });

  $("#btn-add-printer-fleet")?.addEventListener("click", () => {
    initPrinterPresetsUI();
    openModal("modal-add-printer");
  });

  $("#form-add-printer")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (state._printerSaving) return;
    state._printerSaving = true;
    const submitBtn = e.currentTarget?.querySelector("button[type='submit']");
    if (submitBtn) submitBtn.disabled = true;
    const presetId = $("#add-pr-preset")?.value || "";
    const presetObj = (state.hardwarePresets || []).find((x) => x.id === presetId) || null;
    const drv = ($("#add-pr-driver")?.value || presetObj?.driver_type || "bambu").toLowerCase();
    const amsType = drv === "bambu" ? ($("#add-pr-ams-type")?.value || "ams_std") : "none";
    const amsCnt = drv !== "bambu" || amsType === "none" ? 0 : Number($("#add-pr-ams-count")?.value || 1);
    const htCnt = drv === "bambu" ? Number($("#add-pr-ht-count")?.value || 0) : 0;
    const modelStr = drv === "bambu" ? ($("#add-pr-model")?.value || "A1 Mini") : (presetObj?.model_code || presetObj?.name || $("#add-pr-name")?.value?.trim() || "Custom Printer");
    try {
      await api("/api/printers", {
        method: "POST",
        body: JSON.stringify({
          preset_id: presetId,
          brand: presetObj?.brand || (drv === "bambu" ? "Bambu Lab" : ""),
          driver_type: drv,
          name: $("#add-pr-name").value.trim(),
          serial_number: ($("#add-pr-serial")?.value || "").trim(),
          ip_address: $("#add-pr-ip").value.trim(),
          port: Number($("#add-pr-port")?.value || (drv === "bambu" ? 8883 : drv === "moonraker" ? 7125 : 80)),
          api_key: ($("#add-pr-apikey")?.value || "").trim(),
          camera_url: ($("#add-pr-camera-url")?.value || "").trim(),
          access_code: ($("#add-pr-code")?.value || "").trim(),
          model: modelStr,
          bed_x: Number($("#add-pr-bed-x")?.value || presetObj?.bed_x || 220),
          bed_y: Number($("#add-pr-bed-y")?.value || presetObj?.bed_y || 220),
          bed_z: Number($("#add-pr-bed-z")?.value || presetObj?.bed_z || 250),
          avg_watts: Number($("#add-pr-watts")?.value || presetObj?.avg_watts || 110),
          ams_type: amsType,
          ams_count: amsCnt,
          ams_ht_count: htCnt,
          ht_count: htCnt,
          set_active: true,
          activate: true,
        }),
      });
      closeModal("modal-add-printer");
      $("#form-add-printer").reset();
      if ($("#add-pr-name")) delete $("#add-pr-name").dataset.userEdited;
      if ($("#add-pr-port")) delete $("#add-pr-port").dataset.userEdited;
      if ($("#add-pr-preset")) delete $("#add-pr-preset").dataset.initialized;
      $("#wiz-test-result")?.classList.add("hidden");
      toast(_t("toast.printer_added"));
      await loadDashboard();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      state._printerSaving = false;
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  $("#btn-sync-cloud-printers")?.addEventListener("click", async () => {
    try {
      const res = await api("/api/printers/sync-cloud", { method: "POST" });
      const cnt = res.devices_count ?? ((Number(res.added || 0) + Number(res.updated || 0)) || (res.items?.length || 0));
      toast(_t("toast.cloud_printers_synced", { count: cnt }));
      await loadDashboard();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  $("#form-printer").addEventListener("submit", async (e) => {
    e.preventDefault();
    const drv = ($("#inp-pr-driver")?.value || "bambu").toLowerCase();
    const amsType = drv === "bambu" ? ($("#inp-pr-ams-type")?.value || "ams_lite") : "none";
    const amsCnt = drv !== "bambu" || amsType === "none" ? 0 : Number($("#inp-pr-ams-count")?.value || 1);
    const htCnt = drv === "bambu" ? Number($("#inp-pr-ht-count")?.value || 0) : 0;
    const curCfg = state.dashboard?.printer_config || {};
    const effModel =
      drv === "bambu"
        ? ($("#inp-pr-model")?.value || curCfg.model || "A1 Mini")
        : (($("#inp-pr-custom-model")?.value || "").trim() || curCfg.model || $("#inp-pr-name")?.value?.trim() || "Custom Printer");
    const rawApiKey = ($("#inp-pr-apikey")?.value || "").trim();
    const printerPayload = {
      brand: curCfg.brand || (drv === "bambu" ? "Bambu Lab" : ""),
      driver_type: drv,
      name: $("#inp-pr-name").value.trim(),
      serial_number: ($("#inp-pr-serial")?.value || "").trim(),
      ip_address: $("#inp-pr-ip").value.trim(),
      port: Number($("#inp-pr-port")?.value || (drv === "bambu" ? 8883 : drv === "moonraker" ? 7125 : 80)),
      camera_url: ($("#inp-pr-camera-url")?.value || "").trim(),
      access_code: ($("#inp-pr-code")?.value || "").trim(),
      model: effModel,
      bed_x: Number($("#inp-pr-bed-x")?.value || curCfg.bed_x || 220),
      bed_y: Number($("#inp-pr-bed-y")?.value || curCfg.bed_y || 220),
      bed_z: Number($("#inp-pr-bed-z")?.value || curCfg.bed_z || 250),
      avg_watts: Number($("#inp-pr-watts")?.value || curCfg.avg_watts || 110),
      ams_type: amsType,
      ams_count: amsCnt,
      ams_ht_count: htCnt,
      ht_count: htCnt,
    };
    if (rawApiKey) printerPayload.api_key = rawApiKey;
    try {
      await api("/api/printer", {
        method: "PUT",
        body: JSON.stringify(printerPayload),
      });
      toast(_t("toast.printer_saved"));
      await loadDashboard();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  $("#form-settings").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const nightChk = $("#chk-energy-night-enabled");
      const nightEnabled = nightChk
        ? Boolean(nightChk.checked)
        : Boolean(state.dashboard?.settings?.energy_night_tariff_enabled);
      const _numOr = (sel, def) => {
        const el = $(sel);
        if (!el || String(el.value ?? "").trim() === "") return def;
        const n = Number(el.value);
        return Number.isFinite(n) ? n : def;
      };
      const uiThemeVal = ($("#sel-ui-theme")?.value || "dark").toLowerCase();
      const uiDensityVal = ($("#sel-ui-density")?.value || "comfortable").toLowerCase();
      await api("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({
          default_cost_per_kg: Math.max(0, _numOr("#inp-default-cost", 60)),
          energy_cost_per_kwh: Math.max(0, _numOr("#inp-energy-cost", 1.15)),
          energy_night_rate_kwh: Math.max(0, _numOr("#inp-energy-night-cost", 0.75)),
          energy_night_tariff_enabled: nightEnabled,
          energy_night_start: $("#inp-energy-night-start")?.value || "22:00",
          energy_night_end: $("#inp-energy-night-end")?.value || "06:00",
          printer_avg_watts: Math.max(0, _numOr("#inp-avg-watts", 95)),
          machine_depreciation_pln_h: Math.max(0, _numOr("#inp-depr-rate", 1.5)),
          printer_purchase_price_pln: Math.max(0, _numOr("#inp-printer-price", 899)),
          labor_rate_pln_h: Math.max(0, _numOr("#inp-labor-rate", 40)),
          low_spool_threshold_g: Math.max(0, $("#inp-low-spool-threshold")?.value !== "" ? Number($("#inp-low-spool-threshold").value) : 100),
          per_print_overhead_g: Math.max(0, Math.min(25, _numOr("#inp-per-print-overhead", 1.5))),
          dynamic_gcode_overhead: Boolean($("#chk-dynamic-gcode-overhead")?.checked ?? true),
          m983_flow_cal_overhead_g: Math.max(0, Math.min(5, _numOr("#inp-m983-overhead", 0.95))),
          track_manual_load_purge: Boolean($("#chk-track-manual-purge")?.checked ?? true),
          manual_load_purge_g: Math.max(0, Math.min(10, _numOr("#inp-manual-purge-g", 1.0))),
          use_density_correction: Boolean($("#chk-use-density-corr")?.checked ?? true),
          per_material_calibration: Boolean($("#chk-per-mat-cal")?.checked ?? true),
          ams_change_waste_g: Math.max(0, Math.min(3, _numOr("#inp-ams-change-waste-g", 0.10))),
          waste_multiplier_pct: Math.max(0, Math.min(15, _numOr("#inp-waste-mult-pct", 2.0))),
          auto_calibrate_waste_factor: Boolean($("#chk-auto-cal-waste")?.checked ?? true),
          currency: $("#sel-currency")?.value || "PLN",
          csv_delimiter: $("#sel-csv-delimiter")?.value || ";",
          auto_clear_finished_after_cooldown: Boolean($("#chk-auto-clear-plate")?.checked),
          blink_led_on_finish: Boolean($("#chk-blink-led-finish")?.checked),
          active_fan_until_bed_cooled: Boolean($("#chk-active-fan-bed-cool")?.checked),
          disable_ams_auto_unload: Boolean($("#chk-disable-ams-auto-unload")?.checked),
          bed_cooled_temp_c: Math.max(20, Math.min(80, Number($("#inp-workshop-bed-cool-temp")?.value || 35))),
          auto_finish_photo: $("#chk-finish-photo").checked,
          watch_windows_downloads: $("#chk-watch-downloads")?.checked ?? true,
          auto_open_caught_in_studio: $("#chk-auto-open-studio")?.checked ?? false,
          studio_inject_ams_spools: $("#chk-inject-spools")?.checked ?? true,
          cloud_sync_interval_sec: Math.max(5, Math.min(86400, Math.round(_numOr("#inp-sync-interval", 60)))),
          cloud_sync_enabled: $("#chk-cloud-sync").checked,
          auto_create_rfid_spools: $("#chk-auto-rfid").checked,
          start_with_windows: Boolean($("#chk-start-with-windows")?.checked ?? true),
          close_to_tray: Boolean($("#chk-close-to-tray")?.checked ?? true),
          search_bilingual_enabled: Boolean($("#chk-search-bilingual")?.checked ?? true),
          search_default_sort: $("#sel-search-default-sort")?.value || "smart",
          ui_theme: uiThemeVal,
          ui_density: uiDensityVal,
          ui_experience_mode: ($("#sel-ui-experience-mode")?.value || "clean").toLowerCase(),
          temp_unit: ($("#sel-temp-unit")?.value || "C").toUpperCase(),
          pei_wash_interval_prints: Math.max(0, Math.min(1000, Math.round(_numOr("#inp-pei-wash-interval", 15)))),
          auto_archive_empty_g: Math.max(0, Math.min(100, _numOr("#inp-auto-archive-empty", 0))),
          default_spool_tare_g: Math.max(0, Math.min(2000, _numOr("#inp-def-spool-tare", 250))),
          default_filament_diameter_mm: Math.max(1.0, Math.min(3.5, _numOr("#inp-def-fil-diam", 1.75))),
          quote_default_margin_pct: Math.max(0, Math.min(500, _numOr("#inp-quote-def-margin", 30))),
          quote_default_vat_pct: Math.max(0, Math.min(100, _numOr("#inp-quote-def-vat", 23))),
          quote_default_waste_pct: Math.max(0, Math.min(100, _numOr("#inp-quote-def-waste", 10))),
          quote_default_risk_pct: Math.max(0, Math.min(100, _numOr("#inp-quote-def-risk", 5))),
          ...((($("#inp-thingiverse-token")?.value || "").trim()) ? { thingiverse_api_token: $("#inp-thingiverse-token").value.trim() } : {}),
        }),
      });
      applyWorkshopAppearance({ ui_theme: uiThemeVal, ui_density: uiDensityVal, temp_unit: ($("#sel-temp-unit")?.value || "C").toUpperCase() });
      toast(isPlLang() ? "✅ Zapisano stawki wyceny, walutę, progi szpul i automatyzację!" : "✅ Saved pricing rates, currency, thresholds & automation!");
      loadDashboard();
    } catch (err) {
      toast(err.message || "Settings save error", "error");
    }
  });

  $("#btn-open-cloud-login").addEventListener("click", () => {
    if ($("#cloud-region")) $("#cloud-region").value = (state.dashboard?.cloud?.region || "global").toLowerCase();
    openModal("modal-cloud");
  });
  $("#form-cloud-login").addEventListener("submit", async (e) => {
    e.preventDefault();
    const region = $("#cloud-region")?.value || "global";
    try {
      const res = await api("/api/cloud/login", { method: "POST", body: JSON.stringify({ email: $("#cloud-email").value, password: $("#cloud-password").value, region }) });
      if (res.status === "ok") { closeModal("modal-cloud"); loadDashboard(); }
      else if (res.status === "verify_code" || res.status === "tfa") {
        state.cloudVerifyMode = res.status === "tfa" ? "tfa" : "email";
        state.cloudTfaKey = res.tfa_key || "";
        $("#form-cloud-verify").classList.remove("hidden");
      } else toast(res.message || "Cloud login failed", "error");
    } catch (err) {
      toast(err.message || "Cloud login error", "error");
    }
  });
  $("#form-cloud-verify").addEventListener("submit", async (e) => {
    e.preventDefault();
    const region = $("#cloud-region")?.value || "global";
    try {
      const res = await api("/api/cloud/verify", { method: "POST", body: JSON.stringify({ email: $("#cloud-email").value, code: $("#cloud-verify-code").value, mode: state.cloudVerifyMode, tfa_key: state.cloudTfaKey, region }) });
      if (res.status === "ok") { closeModal("modal-cloud"); loadDashboard(); }
      else toast(res.message || "Verification failed", "error");
    } catch (err) {
      toast(err.message || "Cloud verification error", "error");
    }
  });
  $("#form-cloud-token").addEventListener("submit", async (e) => {
    e.preventDefault();
    const region = $("#cloud-region")?.value || "global";
    try {
      await api("/api/cloud/token", { method: "POST", body: JSON.stringify({ token: $("#cloud-raw-token").value, email: $("#cloud-email").value, region }) });
      closeModal("modal-cloud");
      loadDashboard();
    } catch (err) {
      toast(err.message || "Cloud token error", "error");
    }
  });

  // --- v8.2.0: Quick-Deduct, GitHub Auto-Updater, AI Spool Label Scanner, .3mf Pre-Flight & Spoolman Importer ---
  let latestUpdaterInfo = null;
  let updaterPollTimer = null;

  window.quickDeductPrint = async (printId, pct, askCustom) => {
    let body = {};
    if (askCustom) {
      const raw = prompt(isPlLang() ? "Podaj zużytą wagę filamentu (g):" : "Enter filament grams actually used (g):", "15");
      if (raw === null) return;
      const gVal = Number(String(raw).replace(",", "."));
      if (!Number.isFinite(gVal) || gVal < 0) {
        toast(isPlLang() ? "Podaj prawidłową liczbę gramów." : "Enter a valid number of grams.", "error");
        return;
      }
      body = { grams: gVal };
    } else {
      body = { percent: Number(pct) };
    }
    try {
      let res;
      try {
        res = await api(`/api/prints/${printId}/quick-deduct`, {
          method: "POST",
          body: JSON.stringify(body),
        });
      } catch (firstErr) {
        // No mounted/assigned spool to deduct from (e.g. AMS slot without a spool): let the user pick one.
        if (!/select a spool/i.test(String(firstErr && firstErr.message || ""))) throw firstErr;
        const spools = (await api("/api/spools")) || [];
        if (!Array.isArray(spools) || !spools.length) throw firstErr;
        const lines = spools.slice(0, 40).map(sp => `#${sp.id}  ${sp.brand || ""} ${sp.material || ""} ${sp.color_name || ""} (${Math.round(Number(sp.remaining_g || 0))} g)`.replace(/\s+/g, " ").trim());
        const pick = prompt(
          (isPlLang() ? "Ten wydruk nie ma przypisanej szpuli. Wpisz numer szpuli, z której odjąć:\n\n" : "This print has no assigned spool. Enter the spool number to deduct from:\n\n") + lines.join("\n"),
          String(spools[0].id)
        );
        if (pick === null) return;
        const pickId = Number(String(pick).replace("#", "").trim());
        if (!spools.some(sp => Number(sp.id) === pickId)) {
          toast(isPlLang() ? "Nie ma szpuli o takim numerze." : "No spool with that number.", "error");
          return;
        }
        res = await api(`/api/prints/${printId}/quick-deduct`, {
          method: "POST",
          body: JSON.stringify({ ...body, spool_id: pickId }),
        });
      }
      if (res.already_deducted) {
        toast(isPlLang() ? "Ten wydruk został już odliczony." : "This print was already deducted.");
      } else {
        toast(isPlLang() ? `✅ Odliczono ${res.deducted_grams} g ze szpuli!` : `✅ Deducted ${res.deducted_grams} g from spool!`);
      }
      loadPrints();
      loadDashboard();
    } catch (err) {
      toast(err.message, "error");
    }
  };

  function getSelectedUpdateChannel() {
    const sel = $("#sel-update-channel");
    const val = (sel && sel.value) || latestUpdaterInfo?.update_channel || "stable";
    return val === "alpha" ? "alpha" : "stable";
  }

  function renderUpdaterUi(info) {
    latestUpdaterInfo = info;
    const banner = $("#updater-top-banner");
    const bannerTxt = $("#updater-banner-text");
    const bannerAlphaBadge = $("#updater-channel-badge");
    const setAlphaBadge = $("#updater-set-alpha-badge");
    const topbarAlphaBadge = $("#topbar-alpha-badge");
    const statusEl = $("#updater-settings-status");
    const metaEl = $("#updater-build-meta");
    const setInstallBtn = $("#btn-updater-install-set");
    const switchStableBtn = $("#btn-updater-switch-stable");
    const apkBtn = $("#btn-updater-apk");
    const selChannel = $("#sel-update-channel");
    const chkAuto = $("#chk-auto-check-updates");

    if (chkAuto && typeof info?.auto_check_updates === "boolean") {
      chkAuto.checked = info.auto_check_updates;
    }
    const activeChannel = (info?.update_channel === "alpha") ? "alpha" : "stable";
    if (selChannel && info?.update_channel) {
      selChannel.value = activeChannel;
    }
    const isAlphaBanner = (activeChannel === "alpha" || Boolean(info?.is_prerelease)) && !info?.switch_to_stable_available;
    const isAlphaBadge = activeChannel === "alpha" || info?.installed_channel === "alpha";
    if (bannerAlphaBadge) bannerAlphaBadge.classList.toggle("hidden", !isAlphaBanner);
    if (setAlphaBadge) setAlphaBadge.classList.toggle("hidden", !isAlphaBadge);
    if (topbarAlphaBadge) topbarAlphaBadge.classList.toggle("hidden", !isAlphaBadge);
    if (banner) banner.classList.toggle("is-alpha", isAlphaBanner);
    if (switchStableBtn) switchStableBtn.classList.toggle("hidden", activeChannel !== "alpha" && info?.installed_channel !== "alpha");

    const apkAsset = info?.assets?.android_apk;
    const apkUrl = apkAsset?.url || apkAsset?.browser_download_url || "";
    if (apkBtn) {
      if (apkUrl) {
        apkBtn.href = apkUrl;
        apkBtn.classList.remove("hidden");
      } else {
        apkBtn.classList.add("hidden");
      }
    }

    const curVer = info?.current_version || "8.4.7";
    if (metaEl) {
      const parts = [];
      parts.push(`${isPlLang() ? "Kanał" : "Channel"}: ${activeChannel === "alpha" ? "Alpha" : "Stable"}`);
      if (info?.build_sha) parts.push(`Build SHA: ${info.build_sha}`);
      else if (info?.installed_sha) parts.push(`Installed SHA: ${info.installed_sha}`);
      if (info?.published_at) parts.push(`${isPlLang() ? "Opublikowano" : "Published"}: ${String(info.published_at).slice(0, 16).replace("T", " ")} UTC`);
      metaEl.textContent = parts.join(" • ");
      metaEl.classList.toggle("hidden", parts.length === 0);
    }

    if (!info || !info.ok) {
      if (statusEl) {
        statusEl.textContent = isPlLang()
          ? `Obecna wersja: v${curVer} • Sprawdzanie aktualizacji niedostępne (${info?.error || "offline"}).`
          : `Current version: v${curVer} • Update check unavailable (${info?.error || "offline"}).`;
      }
      if (setInstallBtn) setInstallBtn.classList.add("hidden");
      if (banner) banner.classList.add("hidden");
      return;
    }
    if (info.skipped) {
      if (statusEl) {
        statusEl.textContent = isPlLang()
          ? `Obecna wersja: v${curVer} • Automatyczne sprawdzanie wyłączone.`
          : `Current version: v${curVer} • Automatic update checks disabled.`;
      }
      if (setInstallBtn) setInstallBtn.classList.add("hidden");
      if (banner) banner.classList.add("hidden");
      return;
    }
    const canInstall = Boolean(info.update_available || info.switch_to_stable_available);
    if (canInstall) {
      const verLbl = (info.is_prerelease || activeChannel === "alpha") && !info.switch_to_stable_available
        ? `alpha-latest${info.build_sha ? " (" + info.build_sha + ")" : ""}`
        : `v${info.latest_version}`;
      if (statusEl) {
        if (info.switch_to_stable_available) {
          statusEl.innerHTML = isPlLang()
            ? `${esc(_t("updater.status_rollback_ready", "Wersja Stable gotowa do instalacji"))}: <strong>${esc(verLbl)}</strong>`
            : `${esc(_t("updater.status_rollback_ready", "Stable release ready to install"))}: <strong>${esc(verLbl)}</strong>`;
        } else {
          statusEl.innerHTML = isPlLang()
            ? `Dostępna nowa wersja <strong>${esc(verLbl)}</strong> (obecnie v${esc(curVer)}).`
            : `New version <strong>${esc(verLbl)}</strong> available (installed: v${esc(curVer)}).`;
        }
      }
      if (setInstallBtn) setInstallBtn.classList.remove("hidden");
      const dismissKey = `${activeChannel}:${info.build_sha || info.latest_version || ""}`;
      const dismissedVer = sessionStorage.getItem("sp_dismissed_update_ver");
      if (banner && dismissedVer !== dismissKey) {
        if (bannerTxt) {
          bannerTxt.textContent = isPlLang()
            ? `Dostępna aktualizacja SpoolPilot ${verLbl}`
            : `SpoolPilot ${verLbl} is available`;
        }
        banner.classList.remove("hidden");
      }
    } else {
      if (statusEl) {
        statusEl.textContent = isPlLang()
          ? `Masz najnowszą wersję SpoolPilot v${curVer} (${activeChannel === "alpha" ? "Alpha" : "Stable"}).`
          : `Up to date — SpoolPilot v${curVer} (${activeChannel === "alpha" ? "Alpha" : "Stable"}).`;
      }
      if (setInstallBtn) setInstallBtn.classList.add("hidden");
      if (banner) banner.classList.add("hidden");
    }
  }

  window._rerenderUpdaterUi = () => {
    if (latestUpdaterInfo) renderUpdaterUi(latestUpdaterInfo);
  };

  let updaterCheckSeq = 0;

  async function checkAppUpdates(force = false, channelOverride = null) {
    const reqSeq = ++updaterCheckSeq;
    try {
      const ch = channelOverride || (latestUpdaterInfo ? getSelectedUpdateChannel() : null);
      const q = new URLSearchParams({ force: force ? "true" : "false" });
      if (ch) q.set("channel", ch);
      const res = await api(`/api/updater/check?${q.toString()}`);
      if (reqSeq !== updaterCheckSeq) return;
      renderUpdaterUi(res);
      if (force) {
        if (res.update_available || res.switch_to_stable_available) {
          const verTag = (res.is_prerelease && !res.switch_to_stable_available) ? `alpha-latest${res.build_sha ? " (" + res.build_sha + ")" : ""}` : `v${res.latest_version}`;
          toast(isPlLang() ? `Dostępna wersja SpoolPilot ${verTag}` : `SpoolPilot ${verTag} available`);
        } else if (res.ok) {
          toast(isPlLang() ? `Masz najnowszą wersję (v${res.current_version})` : `Already on latest version (v${res.current_version})`);
        } else {
          toast(res.error || "Update check failed", "error");
        }
      }
    } catch (err) {
      console.warn("Update check failed:", err);
    }
  }

  let updaterPollSeenActive = false;

  async function pollUpdaterProgress() {
    try {
      const st = await api("/api/updater/status");
      const isActive = st.status === "downloading" || st.status === "backing_up";
      if (isActive) updaterPollSeenActive = true;
      const pct = Math.max(0, Math.min(100, Number(st.progress_pct || 0)));
      ["#updater-banner-prog-wrap", "#updater-set-prog-wrap"].forEach((sel) => {
        const el = $(sel);
        if (el) el.classList.toggle("hidden", !isActive);
      });
      ["#updater-banner-prog-fill", "#updater-set-prog-fill"].forEach((sel) => {
        const el = $(sel);
        if (el) el.style.width = `${pct}%`;
      });
      const statusEl = $("#updater-settings-status");
      if (statusEl && st.message) {
        const extra = st.total_mb > 0 ? ` (${st.downloaded_mb}/${st.total_mb} MB • ${pct}%)` : "";
        statusEl.textContent = `${st.message}${extra}`;
      }
      if (st.status === "ready" || st.status === "installing" || (updaterPollSeenActive && (st.status === "error" || st.status === "idle"))) {
        if (updaterPollTimer) { clearInterval(updaterPollTimer); updaterPollTimer = null; }
      }
    } catch (err) {
      console.warn("Updater progress poll failed:", err);
    }
  }

  async function triggerWindowsUpdateInstall() {
    const ch = getSelectedUpdateChannel();
    const promptMsg = isPlLang()
      ? `Utworzyć kopię bezpieczeństwa bazy (.zip) i zainstalować wydanie SpoolPilot (${ch === "alpha" ? "Alpha" : "Stable"})?`
      : `Create a verified .zip DB backup and install the latest SpoolPilot ${ch === "alpha" ? "Alpha" : "Stable"} release now?`;
    if (!confirm(promptMsg)) return;
    updaterPollSeenActive = false;
    if (!updaterPollTimer) updaterPollTimer = setInterval(pollUpdaterProgress, 600);
    try {
      const res = await api("/api/updater/install-windows", { method: "POST", body: JSON.stringify({ channel: ch }) });
      updaterPollSeenActive = true;
      toast(
        isPlLang()
          ? `Uruchomiono instalator (${res.target_version || ch}). Backup zapisany. SpoolPilot zamknie się na chwilę i sam uruchomi ponownie.`
          : `Update installer launched (${res.target_version || ch}). Safety backup created. SpoolPilot will close for a moment and restart by itself.`
      );
      pollUpdaterProgress();
    } catch (err) {
      if (updaterPollTimer) { clearInterval(updaterPollTimer); updaterPollTimer = null; }
      toast(err.message, "error");
    }
  }

  $("#btn-updater-check-now")?.addEventListener("click", () => checkAppUpdates(true));
  // "When does the printer reach layer N?" (e.g. to drop in magnets / nuts), from the job's G-code timing.
  $("#btn-layer-eta")?.addEventListener("click", () => {
    const box = $("#layer-eta-box");
    if (!box) return;
    box.classList.toggle("hidden");
    if (!box.classList.contains("hidden")) $("#inp-layer-eta")?.focus();
  });
  let layerEtaTimer = null;
  let layerEtaSeq = 0;
  $("#inp-layer-eta")?.addEventListener("input", (e) => {
    clearTimeout(layerEtaTimer);
    const reqSeq = ++layerEtaSeq;
    const out = $("#layer-eta-out");
    const n = parseInt(e.target.value, 10);
    if (!out) return;
    if (!n || n < 1 || n > 100000) {
      out.textContent = "";
      return;
    }
    layerEtaTimer = setTimeout(async () => {
      const pl = isPlLang();
      try {
        const r = await fetch(`/api/printer/layer-eta?layer=${n}`);
        const d = await r.json().catch(() => ({}));
        if (reqSeq !== layerEtaSeq) return;
        if (!r.ok || d.available === false) {
          const msg = typeof d?.detail === "string"
            ? d.detail
            : (Array.isArray(d?.detail) ? (d.detail[0]?.msg || "—") : "—");
          out.textContent = msg;
          return;
        }
        if (d.reached) {
          out.textContent = pl ? "już wydrukowana" : "already printed";
          return;
        }
        const m = Number(d.minutes || 0);
        const when = m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
        const clock = new Date(Number(d.eta_epoch) * 1000).toLocaleTimeString(pl ? "pl-PL" : undefined, { hour: "2-digit", minute: "2-digit" });
        out.textContent = pl ? `za ~${when} (${clock})` : `in ~${when} (${clock})`;
      } catch (err) {
        console.warn("Layer ETA fetch error:", err);
        if (reqSeq !== layerEtaSeq) return;
        out.textContent = "—";
      }
    }, 350);
  });
  $("#btn-updater-install-banner")?.addEventListener("click", triggerWindowsUpdateInstall);
  $("#btn-updater-install-set")?.addEventListener("click", triggerWindowsUpdateInstall);
  $("#btn-updater-install-modal")?.addEventListener("click", triggerWindowsUpdateInstall);
  $("#btn-updater-dismiss")?.addEventListener("click", () => {
    const ch = getSelectedUpdateChannel();
    const dismissKey = `${ch}:${latestUpdaterInfo?.build_sha || latestUpdaterInfo?.latest_version || ""}`;
    sessionStorage.setItem("sp_dismissed_update_ver", dismissKey);
    $("#updater-top-banner")?.classList.add("hidden");
  });
  $("#btn-updater-whats-new")?.addEventListener("click", () => {
    if (!latestUpdaterInfo) return;
    const tEl = $("#updater-notes-title");
    const bEl = $("#updater-notes-body");
    const lEl = $("#updater-notes-gh-link");
    const shaSuffix = latestUpdaterInfo.build_sha ? ` (${latestUpdaterInfo.build_sha})` : "";
    if (tEl) tEl.textContent = `${latestUpdaterInfo.is_prerelease ? "🧪 Alpha — " : ""}${latestUpdaterInfo.release_name || "SpoolPilot v" + latestUpdaterInfo.latest_version}${shaSuffix}`;
    if (bEl) bEl.textContent = latestUpdaterInfo.release_notes || "See GitHub Releases for full changelog.";
    const ghUrl = latestUpdaterInfo.release_url || latestUpdaterInfo.html_url;
    if (lEl && ghUrl) lEl.href = ghUrl;
    openModal("modal-updater-notes");
  });
  $("#btn-updater-streamdeck")?.addEventListener("click", async () => {
    const ch = getSelectedUpdateChannel();
    toast(isPlLang() ? "Pobieranie wtyczki Stream Deck z GitHub…" : "Downloading Stream Deck plugin from GitHub…");
    try {
      const res = await api("/api/updater/download-streamdeck", { method: "POST", body: JSON.stringify({ channel: ch }) });
      toast(res.asset_name || "Stream Deck plugin downloaded");
      if (res.download_url) window.open(res.download_url, "_blank");
    } catch (err) {
      toast(err.message, "error");
    }
  });
  $("#sel-update-channel")?.addEventListener("change", async (e) => {
    const ch = e.target.value === "alpha" ? "alpha" : "stable";
    const prevInfo = latestUpdaterInfo;
    updaterCheckSeq++;
    renderUpdaterUi({ ...(latestUpdaterInfo || { ok: true }), update_channel: ch });
    try {
      await api("/api/settings", { method: "PATCH", body: JSON.stringify({ update_channel: ch }) });
      sessionStorage.removeItem("sp_dismissed_update_ver");
      toast(_t("updater.channel_saved", "Update channel updated."));
      await checkAppUpdates(true, ch);
    } catch (err) {
      if (prevInfo) renderUpdaterUi(prevInfo);
      toast(err.message, "error");
    }
  });
  $("#btn-updater-switch-stable")?.addEventListener("click", async () => {
    const sel = $("#sel-update-channel");
    if (sel) sel.value = "stable";
    const prevInfo = latestUpdaterInfo;
    updaterCheckSeq++;
    renderUpdaterUi({ ...(latestUpdaterInfo || { ok: true }), update_channel: "stable" });
    try {
      await api("/api/settings", { method: "PATCH", body: JSON.stringify({ update_channel: "stable" }) });
      sessionStorage.removeItem("sp_dismissed_update_ver");
      toast(_t("updater.switched_stable", "Switched back to Stable channel."));
      await checkAppUpdates(true, "stable");
    } catch (err) {
      if (prevInfo) renderUpdaterUi(prevInfo);
      toast(err.message, "error");
    }
  });
  $("#chk-auto-check-updates")?.addEventListener("change", async (e) => {
    try {
      await api("/api/settings", { method: "PATCH", body: JSON.stringify({ auto_check_updates: Boolean(e.target.checked) }) });
      toast(isPlLang() ? "Zapisano ustawienie aktualizacji" : "Update preference saved");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // --- AI Spool Label & Barcode Scanner (PC) ---
  async function handleSpoolLabelScanFile(file) {
    if (!file) return;
    const st = $("#spool-scan-status");
    if (st) st.textContent = isPlLang() ? "🤖 Analizuję etykietę przez Gemini 3 Flash…" : "🤖 Scanning spool label with Gemini 3 Flash…";
    toast(isPlLang() ? "📷 Skanuję etykietę szpuli (AI)…" : "📷 Scanning spool label with AI…");
    try {
      const fd = new FormData();
      fd.append("file", file);
      const data = await api("/api/spools/scan-label", { method: "POST", body: fd });
      if (!data.ok) {
        const msg = data.error || data.detail || "Scan failed";
        if (st) st.textContent = `⚠️ ${msg}`;
        toast(`⚠️ ${msg}`, "error");
        return;
      }
      const sp = data.spool || {};
      // Await openNewSpoolModal BEFORE populating scanned fields so async reset never wipes them!
      if ($("#modal-spool")?.classList.contains("hidden")) {
        await openNewSpoolModal();
      } else {
        await ensureCatalogsLoaded();
      }
      const isEditing = Boolean(($("#spool-id")?.value || "").trim());
      if ($("#spool-brand") && sp.brand) $("#spool-brand").value = sp.brand;
      if (sp.material) {
        setSpoolMaterialSafe(sp.material, sp.subtype || "");
      } else if ($("#spool-subtype") && sp.subtype) {
        $("#spool-subtype").value = sp.subtype;
      }
      if ($("#spool-color-name") && sp.color_name) $("#spool-color-name").value = sp.color_name;
      if (sp.color_hex) syncPcSpoolHexInputs(sp.color_hex);
      if ($("#spool-label-weight") && sp.initial_grams) $("#spool-label-weight").value = sp.initial_grams;
      if (!isEditing && $("#spool-remaining") && sp.initial_grams) {
        $("#spool-remaining").value = sp.initial_grams;
      }
      if ($("#spool-core-weight") && sp.spool_tare_grams) $("#spool-core-weight").value = sp.spool_tare_grams;
      if ($("#spool-nozzle-temp") && (sp.nozzle_temp || (sp.nozzle_temp_min && sp.nozzle_temp_max))) {
        const optNoz = sp.nozzle_temp ?? Math.round((Number(sp.nozzle_temp_min) + Number(sp.nozzle_temp_max)) / 2);
        if (Number.isFinite(optNoz) && optNoz >= 150 && optNoz <= 500 && !$("#spool-nozzle-temp").value) {
          $("#spool-nozzle-temp").value = String(optNoz);
        }
      }
      if ($("#spool-bed-temp") && sp.bed_temp && !$("#spool-bed-temp").value) {
        $("#spool-bed-temp").value = String(sp.bed_temp);
      }
      const formEl = $("#form-spool");
      syncSpoolHiddenFields({
        ean_barcode: sp.ean_barcode ?? (isEditing ? (formEl?.dataset?.eanBarcode || "") : ""),
        nozzle_temp_min: sp.nozzle_temp_min ?? (isEditing ? (formEl?.dataset?.nozzleTempMin || "") : ""),
        nozzle_temp_max: sp.nozzle_temp_max ?? (isEditing ? (formEl?.dataset?.nozzleTempMax || "") : ""),
        diameter_mm: sp.diameter_mm ?? (isEditing ? (formEl?.dataset?.diameterMm || "") : ""),
      });
      const noteBits = [];
      if (sp.nozzle_temp_min && sp.nozzle_temp_max) noteBits.push(`Nozzle ${window.convTempNum(sp.nozzle_temp_min, 0)}-${window.fmtTemp(sp.nozzle_temp_max, 0)}`);
      if (sp.bed_temp) noteBits.push(`Bed ${window.fmtTemp(sp.bed_temp, 0)}`);
      if (sp.ean_barcode) noteBits.push(`EAN: ${sp.ean_barcode}`);
      if ($("#spool-notes") && noteBits.length) {
        const curNotes = ($("#spool-notes").value || "").trim();
        $("#spool-notes").value = isEditing && curNotes ? `${curNotes} • ${noteBits.join(" • ")}` : noteBits.join(" • ");
      }
      const scanLbl = [sp.brand, sp.material, sp.color_name].filter(Boolean).join(" ") || "Spool";
      const modelBit = data.model ? ` • ${data.model}` : "";
      if (st) st.textContent = `✅ ${scanLbl} (${Math.round((sp.confidence || 0.9) * 100)}%${modelBit})`;
      toast(isPlLang() ? `✅ Skan etykiety AI: ${scanLbl}` : `✅ AI Label Scan: ${scanLbl}`);
    } catch (err) {
      if (st) st.textContent = `⚠️ ${err.message}`;
      toast(err.message, "error");
    }
  }

  $("#btn-scan-spool-label")?.addEventListener("click", () => {
    const inp = $("#inp-spool-label-file");
    if (inp) { inp.value = ""; inp.click(); }
  });
  $("#btn-modal-scan-label")?.addEventListener("click", () => {
    const inp = $("#inp-spool-label-file");
    if (inp) { inp.value = ""; inp.click(); }
  });
  $("#inp-spool-label-file")?.addEventListener("change", (e) => {
    const f = e.target.files?.[0];
    if (f) handleSpoolLabelScanFile(f);
  });
  const scanDrop = $("#spool-scan-dropzone");
  if (scanDrop) {
    scanDrop.addEventListener("dragover", (e) => { e.preventDefault(); scanDrop.classList.add("dragover"); });
    scanDrop.addEventListener("dragleave", () => scanDrop.classList.remove("dragover"));
    scanDrop.addEventListener("drop", (e) => {
      e.preventDefault();
      scanDrop.classList.remove("dragover");
      const f = e.dataTransfer?.files?.[0];
      if (f) handleSpoolLabelScanFile(f);
    });
  }

  // --- Multi-Color .3mf Pre-Flight Spool Check ---
  function renderPreflightResult(data) {
    const box = $("#preflight-result-box");
    if (!box) return;
    const pl = isPlLang();
    const badge = data.ready
      ? `<span class="state-badge running">✅ ${pl ? "GOTOWE DO DRUKU" : "READY TO PRINT"}</span>`
      : data.can_print_after_swap
      ? `<span class="state-badge idle">🔄 ${pl ? "WYMAGA ZMIANY SZPULI Z PÓŁKI" : "SWAP NEEDED FROM SHELF"}</span>`
      : `<span class="state-badge failed">⚠️ ${pl ? "BRAK FILAMENTU" : "FILAMENT SHORTAGE"}</span>`;

    const rowsHtml = (data.filaments || []).map((f) => {
      const icon = f.status === "ok" ? "✅" : f.status === "swap_needed" ? "🔄" : "❌";
      const loadedMoisture = f.loaded_spool && (f.loaded_spool.moisture_state === "wet" || f.loaded_spool.moisture_state === "soon")
        ? ` <span class="dry-pill ${esc(f.loaded_spool.moisture_state)}">${esc(f.loaded_spool.moisture_state === "wet" ? _t("dry.state_wet", "Wet") : _t("dry.state_soon", "Dry Soon"))}</span>`
        : "";
      const loadedFlowMis = f.loaded_spool && f.loaded_spool.flow_mismatch
        ? ` <span class="slot-tag manual" title="${pl ? "Różnica Flow Ratio względem pliku .3mf" : "Flow Ratio differs from sliced .3mf"}">🎯 Flow ${fmtFlowRatio(f.loaded_spool.spool_flow_ratio)} vs .3mf ${fmtFlowRatio(f.sliced_flow_ratio)}</span>`
        : "";
      const loadedTxt = f.loaded_spool
        ? `${pl ? "Załadowano" : "Loaded"}: <strong>${esc(f.loaded_spool.label)}</strong> (${f.loaded_spool.remaining_g} g)${loadedMoisture}${loadedFlowMis}`
        : (pl ? "Brak załadowanej pasującej szpuli" : "No matching spool loaded");
      const replTxt = f.suggested_replacement && f.status !== "ok"
        ? `<div class="muted-line" style="color:#38bdf8">💡 ${pl ? "Sugerowany zamiennik z półki" : "Closest shelf replacement"}: <strong>${esc(f.suggested_replacement.label)}</strong> (${f.suggested_replacement.remaining_g} g • Δ${f.suggested_replacement.color_delta})</div>`
        : "";
      const shortTxt = f.status === "shortage"
        ? `<div style="color:#f87171;font-weight:700">⚠️ ${pl ? "Brakuje" : "Shortage"}: ${f.shortage_grams} g</div>`
        : "";
      return `
        <div class="preflight-row ${esc(f.status)}">
          <div style="display:flex;align-items:center;gap:10px;flex:1;min-width:220px">
            <span class="bd-dot" style="width:18px;height:18px;background:${esc(f.color_hex)}"></span>
            <div>
              <div><strong>${icon} Slot #${f.slot_id} • ${esc(f.material)}</strong> — ${pl ? "Wymagane" : "Required"}: <strong>${f.required_grams} g</strong></div>
              <div class="muted-line">${loadedTxt}</div>
              ${replTxt}${shortTxt}
            </div>
          </div>
        </div>`;
    }).join("");

    const purgeG = Number(data.estimated_purge_grams || 0);
    const wastePct = Number(data.estimated_waste_pct || 0);
    const purgeHtml = purgeG > 0
      ? ` • ${esc(_t("waste.est_purge", "Est. Purge"))}: <strong>${purgeG.toFixed(1)} g</strong> (${wastePct.toFixed(1)}%)`
      : "";
    const mWarns = Array.isArray(data.moisture_warnings) ? data.moisture_warnings : [];
    const moistureWarnHtml = mWarns.length > 0
      ? `<div class="preflight-moisture-bar"><strong>${esc(_t("preflight.moisture_warn_hdr", "Moisture advisory (non-blocking)"))}:</strong> ${mWarns.map((w) => `Slot #${w.slot_id} ${esc(w.label || w.material)} (${esc(w.moisture_state === "wet" ? _t("dry.state_wet", "Wet") : _t("dry.state_soon", "Dry Soon"))})`).join(" · ")}</div>`
      : "";
    const fWarns = Array.isArray(data.flow_warnings) ? data.flow_warnings : [];
    const flowWarnHtml = fWarns.length > 0
      ? `<div class="preflight-moisture-bar" style="border-color:rgba(56,189,248,0.45);color:#bae6fd"><strong>🎯 ${pl ? "Kalibracja Flow Ratio" : "Flow Ratio Calibration Advisory"}:</strong> ${fWarns.map((w) => `Slot #${w.slot_id} ${esc(w.label)}: ${pl ? "szpula ma" : "spool"} <strong>${fmtFlowRatio(w.spool_flow_ratio)}</strong>, ${pl ? "a plik .3mf pocięto z" : "sliced .3mf has"} <strong>${fmtFlowRatio(w.sliced_flow_ratio)}</strong>`).join(" · ")}</div>`
      : "";

    const rWarns = Array.isArray(data.risk_warnings) ? data.risk_warnings : [];
    const riskWarnHtml = rWarns.length > 0
      ? `<div class="preflight-moisture-bar" style="border-color:rgba(250,204,21,0.5);color:#fef08a"><strong>${rWarns.some((w) => w.level === "shortage") ? "🔴" : "🟡"} ${pl ? "Ryzyko braku filamentu (margines błędu wagi)" : "Runout Risk Advisory (Weigh Drift Margin)"}:</strong> ${rWarns.map((w) => `Slot #${w.slot_id} ${esc(w.label)}: ${w.level === "shortage" ? (pl ? `brak ~${w.shortfall_g} g` : `short ~${w.shortfall_g} g`) : (pl ? `zostanie tylko ~${w.after_print_g} g (margines ±${w.drift_margin_g} g — zważ szpulę)` : `only ~${w.after_print_g} g left (±${w.drift_margin_g} g margin — weigh spool)`)}`).join(" · ")}</div>`
      : "";

    box.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;padding:8px 0">
        <div><strong>🧊 ${esc(data.title || data.filename)}</strong> • ${data.total_required_grams} g • ${fmtDuration(data.estimated_time_sec || 0)}${purgeHtml}</div>
        ${badge}
      </div>
      ${riskWarnHtml}
      ${moistureWarnHtml}
      ${flowWarnHtml}
      ${rowsHtml}`;
  }

  async function runPreflightUploadFile(file) {
    if (!file) return;
    const lbl = $("#preflight-file-label");
    const box = $("#preflight-result-box");
    if (lbl) lbl.textContent = `⏳ ${file.name}…`;
    if (box) box.innerHTML = `<div class="muted-line">${isPlLang() ? "Analizuję plik .3mf…" : "Analyzing .3mf filament slots…"}</div>`;
    try {
      const fd = new FormData();
      fd.append("file", file);
      const data = await api("/api/preflight/check-3mf", { method: "POST", body: fd });
      if (lbl) lbl.textContent = `📄 ${file.name}`;
      renderPreflightResult(data);
    } catch (err) {
      if (box) box.innerHTML = `<div style="color:#f87171">⚠️ ${esc(err.message)}</div>`;
    }
  }

  window.runPreflightLibraryModel = async (modelId) => {
    openModal("modal-preflight");
    const box = $("#preflight-result-box");
    if (box) box.innerHTML = `<div class="muted-line">${isPlLang() ? "Sprawdzam szpule dla modelu…" : "Running pre-flight check…"}</div>`;
    try {
      const fd = new FormData();
      fd.append("library_model_id", String(modelId));
      const data = await api("/api/preflight/check-3mf", { method: "POST", body: fd });
      renderPreflightResult(data);
    } catch (err) {
      if (box) box.innerHTML = `<div style="color:#f87171">⚠️ ${esc(err.message)}</div>`;
    }
  };

  $("#btn-open-preflight")?.addEventListener("click", () => {
    if ($("#preflight-result-box")) $("#preflight-result-box").innerHTML = "";
    openModal("modal-preflight");
  });
  $("#btn-preflight-pick")?.addEventListener("click", () => {
    const inp = $("#inp-preflight-3mf");
    if (inp) { inp.value = ""; inp.click(); }
  });
  $("#inp-preflight-3mf")?.addEventListener("change", (e) => {
    const f = e.target.files?.[0];
    if (f) runPreflightUploadFile(f);
  });
  const pfDrop = $("#preflight-dropzone");
  if (pfDrop) {
    pfDrop.addEventListener("dragover", (e) => { e.preventDefault(); pfDrop.classList.add("dragover"); });
    pfDrop.addEventListener("dragleave", () => pfDrop.classList.remove("dragover"));
    pfDrop.addEventListener("drop", (e) => {
      e.preventDefault();
      pfDrop.classList.remove("dragover");
      const f = e.dataTransfer?.files?.[0];
      if (f) runPreflightUploadFile(f);
    });
  }

  // --- 1-Click Spoolman Importer ---
  function openSpoolmanModal() {
    const resBox = $("#spoolman-import-result");
    if (resBox) { resBox.classList.add("hidden"); resBox.textContent = ""; }
    openModal("modal-spoolman-import");
  }
  $("#btn-open-spoolman-import")?.addEventListener("click", openSpoolmanModal);
  $("#btn-open-spoolman-set")?.addEventListener("click", openSpoolmanModal);
  $("#form-spoolman-import")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (state._spoolmanImporting) return;
    const urlVal = ($("#inp-spoolman-url")?.value || "").trim();
    const fileObj = $("#inp-spoolman-file")?.files?.[0];
    const resBox = $("#spoolman-import-result");
    if (!urlVal && !fileObj) {
      toast(isPlLang() ? "Podaj adres serwera Spoolman lub wybierz plik .json/.csv." : "Enter a Spoolman URL or pick a .json/.csv file.", "error");
      return;
    }
    state._spoolmanImporting = true;
    const submitBtn = e.currentTarget?.querySelector("button[type='submit']");
    if (submitBtn) submitBtn.disabled = true;
    try {
      const fd = new FormData();
      if (fileObj) fd.append("file", fileObj);
      if (urlVal) fd.append("spoolman_url", urlVal);
      const data = await api("/api/spools/import-spoolman", { method: "POST", body: fd });
      const msg = data.message || `Imported ${Number(data.imported || 0)}, skipped ${Number(data.skipped_duplicates || 0)} duplicates`;
      if (resBox) {
        resBox.classList.remove("hidden");
        resBox.innerHTML = `✅ <strong>${esc(msg)}</strong>`;
      }
      toast(`✅ ${msg}`);
      loadDashboard();
    } catch (err) {
      if (resBox) {
        resBox.classList.remove("hidden");
        resBox.innerHTML = `<span style="color:#f87171">⚠️ ${esc(err.message)}</span>`;
      }
      toast(err.message, "error");
    } finally {
      state._spoolmanImporting = false;
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  async function init() {
    await loadModelBookmarks(false);
    await loadDashboard();
    connectWebSocket();
    setInterval(loadDashboard, 30000);
    setTimeout(() => checkAppUpdates(false), 1800);
  }
  init();
});
