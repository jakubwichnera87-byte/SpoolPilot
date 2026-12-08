"use strict";

/**
 * SpoolPilot v8.1.0 — Dynamic 144x144 Keypad SVG & Stream Deck+ Touch Strip Feedback Generator.
 * Zero external dependencies. Produces crisp, high-contrast OLED/LCD graphics as base64 SVG data URIs.
 */

const FONT_STACK = "'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif";

function escXml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function svgToDataUri(svgString) {
  return "data:image/svg+xml;base64," + Buffer.from(svgString, "utf8").toString("base64");
}

function normalizeHex(raw, fallback = "#00AE42") {
  const clean = String(raw || "").trim().replace(/^#/, "");
  if (/^[0-9a-fA-F]{6,8}$/.test(clean)) {
    return "#" + clean.slice(0, 6).toUpperCase();
  }
  if (/^[0-9a-fA-F]{3}$/.test(clean)) {
    return (
      "#" +
      clean
        .split("")
        .map((c) => c + c)
        .join("")
        .toUpperCase()
    );
  }
  return fallback;
}

function hexLuminance(hex) {
  const h = normalizeHex(hex, "#00AE42").slice(1);
  const r = parseInt(h.slice(0, 2), 16) / 255;
  const g = parseInt(h.slice(2, 4), 16) / 255;
  const b = parseInt(h.slice(4, 6), 16) / 255;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function formatEtaMinutes(mins, stateUpper) {
  const st = String(stateUpper || "").toUpperCase();
  if (st === "OFFLINE") return "OFFLINE";
  if (st === "IDLE") return "IDLE";
  if (st === "FINISH") return "DONE";
  if (st === "PAUSE") return "PAUSED";
  if (st === "FAILED") return "FAILED";
  const m = Math.max(0, Math.round(Number(mins) || 0));
  if (m <= 0) return st === "RUNNING" || st === "PREPARE" ? "<1m" : "IDLE";
  if (m >= 60) {
    const h = Math.floor(m / 60);
    const rem = m % 60;
    return rem > 0 ? `${h}h${String(rem).padStart(2, "0")}m` : `${h}h`;
  }
  return `${m}m`;
}

function truncateText(str, maxLen) {
  const s = String(str || "").trim();
  if (s.length <= maxLen) return s;
  return s.slice(0, Math.max(1, maxLen - 1)).trimEnd() + "…";
}

function classifyThermalState(actual, target, gcodeState) {
  const act = Number(actual) || 0;
  const tgt = Number(target) || 0;
  const st = String(gcodeState || "").toUpperCase();
  if (tgt > 0 && act < tgt - 3.0) {
    return { mode: "heating", color: "#F59E0B", bg: "#291D09", label: "HEATING" };
  }
  if ((st === "RUNNING" || st === "PREPARE") && tgt > 0) {
    return { mode: "printing", color: "#22C55E", bg: "#082616", label: "PRINTING" };
  }
  if (tgt > 0 && Math.abs(act - tgt) <= 3.0) {
    return { mode: "printing", color: "#22C55E", bg: "#082616", label: "READY" };
  }
  if (tgt <= 0 && act >= 38.0) {
    return { mode: "cooling", color: "#38BDF8", bg: "#091F2E", label: "COOLING" };
  }
  return { mode: "idle", color: "#94A3B8", bg: "#111827", label: "IDLE" };
}

function renderOfflineKeySvg(title = "SPOOLPILOT") {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
    <rect width="144" height="144" rx="22" fill="#0B0F17"/>
    <rect x="4" y="4" width="136" height="136" rx="18" fill="none" stroke="#1E293B" stroke-width="2"/>
    <text x="72" y="28" text-anchor="middle" font-family="${FONT_STACK}" font-size="12" font-weight="800" fill="#64748B" letter-spacing="0.8">${escXml(title)}</text>
    <circle cx="72" cy="68" r="22" fill="#161E2E" stroke="#334155" stroke-width="2.5"/>
    <circle cx="72" cy="68" r="7" fill="#F59E0B"/>
    <text x="72" y="114" text-anchor="middle" font-family="${FONT_STACK}" font-size="14" font-weight="800" fill="#94A3B8">OFFLINE</text>
    <text x="72" y="130" text-anchor="middle" font-family="${FONT_STACK}" font-size="10" font-weight="600" fill="#475569">Start SpoolPilot</text>
  </svg>`;
  return svgToDataUri(svg);
}

/**
 * 1. Print Progress & ETA (`com.spoolpilot.progress`)
 */
function renderProgressKeySvg(snapshot, flashPhase = 0) {
  if (!snapshot || !snapshot.serverReachable) {
    return renderOfflineKeySvg("PROGRESS");
  }
  const p = snapshot.printer || {};
  const ai = snapshot.aiGuard || {};
  const aiAlert = ai.enabled !== false && String(ai.status || "").toLowerCase() === "alert";

  const finiteNum = (v, fb = 0) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : fb;
  };
  if (aiAlert) {
    const bright = flashPhase % 2 === 0;
    const bgFill = bright ? "#B91C1C" : "#3B0707";
    const ringStroke = bright ? "#FCA5A5" : "#EF4444";
    const rawSc = ai.anomaly_score != null ? ai.anomaly_score : ai.spaghetti_score;
    const score = Math.max(0, Math.min(100, Math.round(finiteNum(rawSc, 90))));
    const svgAlert = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
      <rect width="144" height="144" rx="22" fill="${bgFill}"/>
      <rect x="4" y="4" width="136" height="136" rx="18" fill="none" stroke="${ringStroke}" stroke-width="4"/>
      <rect x="14" y="14" width="116" height="24" rx="8" fill="#7F1D1D"/>
      <text x="72" y="31" text-anchor="middle" font-family="${FONT_STACK}" font-size="13" font-weight="900" fill="#FEF2F2">🚨 AI ALERT</text>
      <text x="72" y="74" text-anchor="middle" font-family="${FONT_STACK}" font-size="28" font-weight="900" fill="#FFFFFF">${score}%</text>
      <text x="72" y="96" text-anchor="middle" font-family="${FONT_STACK}" font-size="12" font-weight="800" fill="#FECACA">SPAGHETTI!</text>
      <text x="72" y="124" text-anchor="middle" font-family="${FONT_STACK}" font-size="12" font-weight="700" fill="#FDE68A">CHECK PRINT</text>
    </svg>`;
    return svgToDataUri(svgAlert);
  }

  const st = p.online === false ? "OFFLINE" : String(p.gcode_state || "OFFLINE").toUpperCase();
  const pct = Math.max(0, Math.min(100, Math.round(Number(p.progress_pct) || 0)));
  const etaTxt = formatEtaMinutes(p.remaining_minutes, st);
  const curL = Math.max(0, Math.round(Number(p.current_layer) || 0));
  const totL = Math.max(0, Math.round(Number(p.total_layers) || 0));
  const layerTxt = totL > 0 ? `L ${curL}/${totL}` : curL > 0 ? `Layer ${curL}` : truncateText(p.model || "Ready", 14);

  let accent = "#00AE42";
  if (st === "PAUSE") accent = "#F59E0B";
  else if (st === "FAILED") accent = "#EF4444";
  else if (st === "IDLE" || st === "OFFLINE") accent = "#64748B";

  const r = 38;
  const circ = 2 * Math.PI * r;
  const dash = ((pct / 100) * circ).toFixed(1);

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
    <rect width="144" height="144" rx="22" fill="#0B1018"/>
    <rect x="4" y="4" width="136" height="136" rx="18" fill="none" stroke="#1E293B" stroke-width="2"/>
    <circle cx="72" cy="57" r="${r}" fill="none" stroke="#1E293B" stroke-width="9"/>
    <circle cx="72" cy="57" r="${r}" fill="none" stroke="${accent}" stroke-width="9"
      stroke-linecap="round" stroke-dasharray="${dash} ${circ.toFixed(1)}" transform="rotate(-90 72 57)"/>
    <text x="72" y="64" text-anchor="middle" font-family="${FONT_STACK}" font-size="23" font-weight="900" fill="#F8FAFC">${pct}%</text>
    <text x="72" y="114" text-anchor="middle" font-family="${FONT_STACK}" font-size="16" font-weight="800" fill="${accent}">${escXml(etaTxt)}</text>
    <text x="72" y="132" text-anchor="middle" font-family="${FONT_STACK}" font-size="12" font-weight="700" fill="#94A3B8">${escXml(layerTxt)}</text>
  </svg>`;
  return svgToDataUri(svg);
}

function renderProgressEncoderFeedback(snapshot, flashPhase = 0) {
  if (!snapshot || !snapshot.serverReachable) {
    return {
      title: "SpoolPilot Offline",
      value: "Start PC App",
      icon: renderOfflineKeySvg("SD+"),
      indicator: { value: 0, enabled: true, bar_bg_c: "0:#334155,1:#475569" },
    };
  }
  const p = snapshot.printer || {};
  const ai = snapshot.aiGuard || {};
  const aiAlert = ai.enabled !== false && String(ai.status || "").toLowerCase() === "alert";
  const pct = Math.max(0, Math.min(100, Math.round(Number(p.progress_pct) || 0)));

  if (aiAlert) {
    const rawSc = ai.anomaly_score != null ? ai.anomaly_score : ai.spaghetti_score;
    const numSc = Number(rawSc);
    const score = Math.max(0, Math.min(100, Math.round(Number.isFinite(numSc) ? numSc : 90)));
    return {
      title: flashPhase % 2 === 0 ? "🚨 AI SPAGHETTI!" : `⚠️ ANOMALY ${score}%`,
      value: "Tap strip to re-scan",
      icon: renderProgressKeySvg(snapshot, flashPhase),
      indicator: { value: 100, enabled: true, bar_bg_c: "0:#EF4444,1:#991B1B" },
    };
  }

  const st = p.online === false ? "OFFLINE" : String(p.gcode_state || "IDLE").toUpperCase();
  const jobClean = String(p.job_name || p.model || "SpoolPilot").replace(/\.(gcode|3mf|stl)$/i, "");
  const etaTxt = formatEtaMinutes(p.remaining_minutes, st);
  const curL = Math.max(0, Math.round(Number(p.current_layer) || 0));
  const totL = Math.max(0, Math.round(Number(p.total_layers) || 0));
  const layerPart = totL > 0 ? ` • L${curL}/${totL}` : "";
  const barColors =
    st === "PAUSE"
      ? "0:#F59E0B,1:#D97706"
      : st === "FAILED"
      ? "0:#EF4444,1:#B91C1C"
      : "0:#00AE42,1:#38BDF8";

  return {
    title: `${truncateText(jobClean, 14)} (${pct}%)`,
    value: `${etaTxt}${layerPart}`,
    icon: renderProgressKeySvg(snapshot, 0),
    indicator: { value: pct, enabled: true, bar_bg_c: barColors },
  };
}

/**
 * 2. Nozzle & Bed Temperatures (`com.spoolpilot.temps`)
 */
function renderTempsKeySvg(snapshot) {
  if (!snapshot || !snapshot.serverReachable) {
    return renderOfflineKeySvg("TEMPS");
  }
  const p = snapshot.printer || {};
  const st = String(p.gcode_state || "IDLE").toUpperCase();
  const nozAct = Math.round(Number(p.nozzle_temp) || 0);
  const nozTgt = Math.round(Number(p.nozzle_target) || 0);
  const bedAct = Math.round(Number(p.bed_temp) || 0);
  const bedTgt = Math.round(Number(p.bed_target) || 0);

  const nozTh = classifyThermalState(p.nozzle_temp, p.nozzle_target, st);
  const bedTh = classifyThermalState(p.bed_temp, p.bed_target, st);
  const topAccent = nozTh.mode !== "idle" ? nozTh.color : bedTh.color;

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
    <rect width="144" height="144" rx="22" fill="#0B1018"/>
    <rect x="4" y="4" width="136" height="136" rx="18" fill="none" stroke="#1E293B" stroke-width="2"/>
    <rect x="18" y="8" width="108" height="4" rx="2" fill="${topAccent}"/>

    <rect x="12" y="20" width="120" height="52" rx="12" fill="${nozTh.bg}" stroke="${nozTh.color}" stroke-opacity="0.55" stroke-width="1.5"/>
    <text x="22" y="38" font-family="${FONT_STACK}" font-size="11" font-weight="800" fill="#94A3B8">NOZZLE</text>
    <circle cx="118" cy="34" r="5" fill="${nozTh.color}"/>
    <text x="22" y="62" font-family="${FONT_STACK}" font-size="22" font-weight="900" fill="#F8FAFC">${nozAct}°<tspan font-size="14" font-weight="700" fill="${nozTh.color}"> / ${nozTgt}°</tspan></text>

    <rect x="12" y="80" width="120" height="52" rx="12" fill="${bedTh.bg}" stroke="${bedTh.color}" stroke-opacity="0.55" stroke-width="1.5"/>
    <text x="22" y="98" font-family="${FONT_STACK}" font-size="11" font-weight="800" fill="#94A3B8">BED</text>
    <circle cx="118" cy="94" r="5" fill="${bedTh.color}"/>
    <text x="22" y="122" font-family="${FONT_STACK}" font-size="22" font-weight="900" fill="#F8FAFC">${bedAct}°<tspan font-size="14" font-weight="700" fill="${bedTh.color}"> / ${bedTgt}°</tspan></text>
  </svg>`;
  return svgToDataUri(svg);
}

function renderTempsEncoderFeedback(snapshot) {
  if (!snapshot || !snapshot.serverReachable) {
    const offSvg = `<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">
      <rect width="200" height="100" rx="12" fill="#0B1018"/>
      <text x="100" y="46" text-anchor="middle" font-family="${FONT_STACK}" font-size="15" font-weight="800" fill="#94A3B8">TEMPS OFFLINE</text>
      <text x="100" y="68" text-anchor="middle" font-family="${FONT_STACK}" font-size="11" font-weight="600" fill="#64748B">Waiting for SpoolPilot…</text>
    </svg>`;
    return { canvas: svgToDataUri(offSvg) };
  }
  const p = snapshot.printer || {};
  const st = String(p.gcode_state || "IDLE").toUpperCase();
  const nozAct = Math.round(Number(p.nozzle_temp) || 0);
  const nozTgt = Math.round(Number(p.nozzle_target) || 0);
  const bedAct = Math.round(Number(p.bed_temp) || 0);
  const bedTgt = Math.round(Number(p.bed_target) || 0);
  const ledOn = Boolean(p.chamber_light);
  const nozTh = classifyThermalState(p.nozzle_temp, p.nozzle_target, st);
  const bedTh = classifyThermalState(p.bed_temp, p.bed_target, st);

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">
    <rect width="200" height="100" rx="12" fill="#0B1018"/>
    <text x="10" y="18" font-family="${FONT_STACK}" font-size="11" font-weight="800" fill="#CBD5E1">THERMAL</text>
    <rect x="118" y="5" width="74" height="18" rx="9" fill="${ledOn ? "#422006" : "#1E293B"}"/>
    <text x="155" y="18" text-anchor="middle" font-family="${FONT_STACK}" font-size="10" font-weight="800" fill="${ledOn ? "#FDE047" : "#94A3B8"}">LED: ${ledOn ? "ON" : "OFF"}</text>

    <rect x="6" y="28" width="91" height="64" rx="10" fill="${nozTh.bg}" stroke="${nozTh.color}" stroke-width="1.5"/>
    <text x="14" y="45" font-family="${FONT_STACK}" font-size="10" font-weight="800" fill="${nozTh.color}">NOZZLE</text>
    <text x="14" y="70" font-family="${FONT_STACK}" font-size="21" font-weight="900" fill="#FFFFFF">${nozAct}°</text>
    <text x="14" y="85" font-family="${FONT_STACK}" font-size="11" font-weight="700" fill="#94A3B8">Target ${nozTgt}°C</text>

    <rect x="103" y="28" width="91" height="64" rx="10" fill="${bedTh.bg}" stroke="${bedTh.color}" stroke-width="1.5"/>
    <text x="111" y="45" font-family="${FONT_STACK}" font-size="10" font-weight="800" fill="${bedTh.color}">BED</text>
    <text x="111" y="70" font-family="${FONT_STACK}" font-size="21" font-weight="900" fill="#FFFFFF">${bedAct}°</text>
    <text x="111" y="85" font-family="${FONT_STACK}" font-size="11" font-weight="700" fill="#94A3B8">Target ${bedTgt}°C</text>
  </svg>`;
  return { canvas: svgToDataUri(svg) };
}

/**
 * Resolves the requested spool slot (`active` or `ams_1`..`ams_4`) from normalized snapshot.
 */
const SPOOL_ROTATION_ORDER = ["ams_1", "ams_2", "ams_3", "ams_4", "active"];

function normalizeSlotMode(rawMode) {
  const s = String(rawMode ?? "active").trim().toLowerCase();
  if (s === "0" || s === "active" || s === "mounted") return "active";
  if (s === "1" || s === "ams_1" || s === "slot_1") return "ams_1";
  if (s === "2" || s === "ams_2" || s === "slot_2") return "ams_2";
  if (s === "3" || s === "ams_3" || s === "slot_3") return "ams_3";
  if (s === "4" || s === "ams_4" || s === "slot_4") return "ams_4";
  return "active";
}

function cycleSlotMode(currentMode, ticks = 1) {
  const norm = normalizeSlotMode(currentMode);
  const curIdx = SPOOL_ROTATION_ORDER.indexOf(norm);
  const step = Number(ticks) >= 0 ? 1 : -1;
  const count = Math.max(1, Math.min(4, Math.abs(Math.trunc(Number(ticks) || 1))));
  const nextIdx = (curIdx + step * count + SPOOL_ROTATION_ORDER.length * 10) % SPOOL_ROTATION_ORDER.length;
  return SPOOL_ROTATION_ORDER[nextIdx];
}

function resolveSpoolView(snapshot, slotMode, customLowGrams = 100) {
  const mode = normalizeSlotMode(slotMode);
  const rawLow = Number(customLowGrams);
  const snapLow = Number(snapshot?.lowSpoolThresholdG);
  const lowThr = Math.max(10, Number.isFinite(rawLow) && rawLow > 0 ? rawLow : (Number.isFinite(snapLow) && snapLow > 0 ? snapLow : 100));
  if (!snapshot || !snapshot.serverReachable) {
    return { reachable: false, mode, header: mode === "active" ? "ACTIVE" : mode.replace("ams_", "AMS "), spool: null, lowThr };
  }
  if (mode === "active") {
    const sp = snapshot.activeSpool?.spool || null;
    return {
      reachable: true,
      mode,
      header: "MOUNTED",
      spool: sp ? { ...sp, low_spool: Number(sp.remaining_g) < lowThr } : null,
      lowThr,
    };
  }
  const slotNum = parseInt(mode.split("_")[1], 10) || 1;
  const entry = (snapshot.amsSlots || []).find((x) => Number(x.index) === slotNum) || null;
  const sp = entry?.spool || null;
  return {
    reachable: true,
    mode,
    header: `AMS SLOT ${slotNum}`,
    spool: sp ? { ...sp, low_spool: Number(sp.remaining_g) < lowThr } : null,
    lowThr,
  };
}

/**
 * 3. Spool / AMS Slot Monitor (`com.spoolpilot.spool`)
 */
function renderSpoolKeySvg(snapshot, slotMode = "active", customLowGrams = 100) {
  const view = resolveSpoolView(snapshot, slotMode, customLowGrams);
  if (!view.reachable) {
    return renderOfflineKeySvg(view.header);
  }
  if (!view.spool) {
    const emptySvg = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
      <rect width="144" height="144" rx="22" fill="#0B1018"/>
      <rect x="4" y="4" width="136" height="136" rx="18" fill="none" stroke="#1E293B" stroke-width="2"/>
      <text x="72" y="26" text-anchor="middle" font-family="${FONT_STACK}" font-size="12" font-weight="800" fill="#94A3B8">${escXml(view.header)}</text>
      <circle cx="72" cy="68" r="24" fill="none" stroke="#334155" stroke-width="8" stroke-dasharray="6 5"/>
      <circle cx="72" cy="68" r="8" fill="#1E293B"/>
      <text x="72" y="120" text-anchor="middle" font-family="${FONT_STACK}" font-size="14" font-weight="800" fill="#64748B">EMPTY SLOT</text>
    </svg>`;
    return svgToDataUri(emptySvg);
  }

  const sp = view.spool;
  const filHex = normalizeHex(sp.hex, "#00AE42");
  const isVeryDark = hexLuminance(filHex) < 0.12;
  const ringOutline = isVeryDark ? "#94A3B8" : filHex;
  const remG = Math.max(0, Math.round(Number(sp.remaining_g) || 0));
  const lblW = Math.max(1, Number(sp.label_weight || 1000));
  const pct = Math.max(4, Math.min(100, Math.round(Number(sp.pct_remaining ?? ((remG / lblW) * 100)) || 0)));
  const isLow = Boolean(sp.low_spool);
  const matTxt = truncateText(sp.material || "PLA", 9);

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
    <rect width="144" height="144" rx="22" fill="#0B1018"/>
    <rect x="4" y="4" width="136" height="136" rx="18" fill="none" stroke="${ringOutline}" stroke-opacity="0.7" stroke-width="2.5"/>
    <rect x="0" y="0" width="144" height="10" fill="${filHex}"/>

    <text x="72" y="28" text-anchor="middle" font-family="${FONT_STACK}" font-size="11" font-weight="800" fill="#94A3B8">${escXml(view.header)}</text>

    <circle cx="38" cy="66" r="21" fill="#111827" stroke="${ringOutline}" stroke-width="9"/>
    <circle cx="38" cy="66" r="7" fill="#0B1018" stroke="#64748B" stroke-width="2"/>

    <text x="72" y="61" font-family="${FONT_STACK}" font-size="18" font-weight="900" fill="#F8FAFC">${escXml(matTxt)}</text>
    <text x="72" y="83" font-family="${FONT_STACK}" font-size="20" font-weight="900" fill="${isLow ? "#FBBF24" : "#E2E8F0"}">${remG}g</text>

    ${
      isLow
        ? `<rect x="16" y="97" width="112" height="22" rx="7" fill="#7C2D12" stroke="#F59E0B" stroke-width="1.5"/>
           <text x="72" y="112" text-anchor="middle" font-family="${FONT_STACK}" font-size="11" font-weight="900" fill="#FDE68A">⚠️ LOW &lt;${Math.round(view.lowThr)}g</text>`
        : `<text x="72" y="111" text-anchor="middle" font-family="${FONT_STACK}" font-size="11" font-weight="700" fill="#94A3B8">${escXml(truncateText(sp.color_name || sp.brand || "", 15))}</text>`
    }

    <rect x="16" y="125" width="112" height="8" rx="4" fill="#1E293B"/>
    <rect x="16" y="125" width="${Math.round((112 * pct) / 100)}" height="8" rx="4" fill="${isLow ? "#F59E0B" : filHex}"/>
  </svg>`;
  return svgToDataUri(svg);
}

function renderSpoolEncoderFeedback(snapshot, slotMode = "active", customLowGrams = 100) {
  const view = resolveSpoolView(snapshot, slotMode, customLowGrams);
  if (!view.reachable) {
    return {
      title: `${view.header} • Offline`,
      value: "Rotate dial to select",
      icon: renderOfflineKeySvg("SPOOL"),
      indicator: { value: 0, enabled: true, bar_bg_c: "0:#334155,1:#475569" },
    };
  }
  if (!view.spool) {
    return {
      title: view.header,
      value: "Empty Slot",
      icon: renderSpoolKeySvg(snapshot, slotMode, customLowGrams),
      indicator: { value: 0, enabled: true, bar_bg_c: "0:#1E293B,1:#334155" },
    };
  }
  const sp = view.spool;
  const filHex = normalizeHex(sp.hex, "#00AE42");
  const barHex = hexLuminance(filHex) < 0.08 ? "#64748B" : filHex;
  const remG = Math.max(0, Math.round(Number(sp.remaining_g) || 0));
  const lblW = Math.max(1, Number(sp.label_weight || 1000));
  const pct = Math.max(0, Math.min(100, Math.round(Number(sp.pct_remaining ?? ((remG / lblW) * 100)) || 0)));
  const shortHdr = view.mode === "active" ? "Active" : `AMS ${view.mode.split("_")[1]}`;

  return {
    title: `${shortHdr} • ${truncateText(`${sp.material || "PLA"} ${sp.color_name || ""}`.trim(), 13)}`,
    value: sp.low_spool ? `⚠️ LOW ${remG}g` : `${remG}g (${pct}%)`,
    icon: renderSpoolKeySvg(snapshot, slotMode, customLowGrams),
    indicator: { value: pct, enabled: true, bar_bg_c: `0:${barHex},1:${barHex}` },
  };
}

/**
 * 4. Chamber LED Toggle (`com.spoolpilot.led`)
 */
function renderLedKeySvg(snapshot) {
  if (!snapshot || !snapshot.serverReachable) {
    return renderOfflineKeySvg("CHAMBER LED");
  }
  const isOn = Boolean(snapshot.printer?.chamber_light);
  const bg = isOn ? "#1E1B0A" : "#0B1018";
  const border = isOn ? "#FACC15" : "#1E293B";
  const bulbFill = isOn ? "#FDE047" : "#1E293B";
  const bulbStroke = isOn ? "#FEF08A" : "#64748B";
  const rays = isOn
    ? `<g stroke="#FACC15" stroke-width="3" stroke-linecap="round">
         <line x1="72" y1="22" x2="72" y2="14"/>
         <line x1="40" y1="36" x2="33" y2="30"/>
         <line x1="104" y1="36" x2="111" y2="30"/>
         <line x1="30" y1="64" x2="21" y2="64"/>
         <line x1="114" y1="64" x2="123" y2="64"/>
       </g>`
    : "";

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
    <rect width="144" height="144" rx="22" fill="${bg}"/>
    <rect x="4" y="4" width="136" height="136" rx="18" fill="none" stroke="${border}" stroke-width="2.5"/>
    ${rays}
    <path d="M54 62 a18 18 0 1 1 36 0 c0 8 -6 13 -8 20 h-20 c-2 -7 -8 -12 -8 -20 z" fill="${bulbFill}" stroke="${bulbStroke}" stroke-width="2.5"/>
    <rect x="61" y="85" width="22" height="7" rx="3" fill="#94A3B8"/>
    <rect x="64" y="94" width="16" height="5" rx="2.5" fill="#64748B"/>
    <rect x="28" y="108" width="88" height="24" rx="12" fill="${isOn ? "#CA8A04" : "#1E293B"}"/>
    <text x="72" y="125" text-anchor="middle" font-family="${FONT_STACK}" font-size="13" font-weight="900" fill="${isOn ? "#FEFCE8" : "#94A3B8"}">LED ${isOn ? "ON" : "OFF"}</text>
  </svg>`;
  return svgToDataUri(svg);
}

/**
 * 5. Safe Pause / Resume (`com.spoolpilot.pause`) with Long-Press Confirmation Ring
 */
function renderPauseKeySvg(snapshot, holdProgress = 0, holdDurationMs = 1200, noticeText = "") {
  if (!snapshot || !snapshot.serverReachable) {
    return renderOfflineKeySvg("PAUSE/RESUME");
  }
  const st = String(snapshot.printer?.gcode_state || "IDLE").toUpperCase();
  const isPaused = st === "PAUSE";
  const isPrinting = st === "RUNNING" || st === "PREPARE";

  const prog = Math.max(0, Math.min(1, Number(holdProgress) || 0));
  const r = 42;
  const circ = 2 * Math.PI * r;
  const dash = (prog * circ).toFixed(1);
  const secsLbl = (Math.max(400, Number(holdDurationMs) || 1200) / 1000).toFixed(1) + "s";

  let accent = isPaused ? "#22C55E" : isPrinting ? "#F59E0B" : "#64748B";
  let mainLabel = isPaused ? "RESUME" : isPrinting ? "PAUSE" : "STANDBY";
  let subLabel = noticeText || (isPaused || isPrinting ? `Hold ${secsLbl}` : "No Active Job");

  if (prog > 0 && prog < 1) {
    accent = "#FBBF24";
    mainLabel = "HOLD…";
    subLabel = `${Math.round(prog * 100)}%`;
  } else if (prog >= 1) {
    accent = "#22C55E";
    mainLabel = "SENT!";
    subLabel = isPaused ? "Resuming" : "Pausing";
  }

  const centerIcon = isPaused
    ? `<polygon points="64,46 64,76 90,61" fill="${accent}"/>`
    : `<rect x="59" y="46" width="9" height="30" rx="3" fill="${accent}"/>
       <rect x="76" y="46" width="9" height="30" rx="3" fill="${accent}"/>`;

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
    <rect width="144" height="144" rx="22" fill="#0B1018"/>
    <rect x="4" y="4" width="136" height="136" rx="18" fill="none" stroke="${prog > 0 ? accent : "#1E293B"}" stroke-width="${prog > 0 ? 3.5 : 2}"/>
    <circle cx="72" cy="61" r="${r}" fill="none" stroke="#1E293B" stroke-width="8"/>
    ${
      prog > 0
        ? `<circle cx="72" cy="61" r="${r}" fill="none" stroke="${accent}" stroke-width="8"
             stroke-linecap="round" stroke-dasharray="${dash} ${circ.toFixed(1)}" transform="rotate(-90 72 61)"/>`
        : ""
    }
    ${centerIcon}
    <text x="72" y="118" text-anchor="middle" font-family="${FONT_STACK}" font-size="14" font-weight="900" fill="#F8FAFC">${escXml(mainLabel)}</text>
    <text x="72" y="134" text-anchor="middle" font-family="${FONT_STACK}" font-size="11" font-weight="700" fill="${accent}">${escXml(subLabel)}</text>
  </svg>`;
  return svgToDataUri(svg);
}

/**
 * 6. AI Spaghetti Guard Instant Check (`com.spoolpilot.aiguard`)
 */
function renderAiGuardKeySvg(snapshot, isInspecting = false) {
  if (!snapshot || !snapshot.serverReachable) {
    return renderOfflineKeySvg("AI GUARD");
  }
  const ai = snapshot.aiGuard || {};
  const rawStatus = String(ai.status || "idle").toLowerCase();
  const safeScore = (v) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : 0;
  };
  const score = Math.max(
    0,
    Math.min(100, Math.round(Math.max(safeScore(ai.anomaly_score), safeScore(ai.spaghetti_score), safeScore(ai.blob_score))))
  );
  const engineTxt = String(ai.engine || "cv_v2").toLowerCase().includes("gemini") ? "GEMINI 3" : "CV v2";

  let badgeTxt = "OK";
  let color = "#22C55E";
  let bg = "#071F14";
  if (isInspecting) {
    badgeTxt = "SCAN…";
    color = "#38BDF8";
    bg = "#082032";
  } else if (rawStatus === "alert") {
    badgeTxt = "ALERT";
    color = "#EF4444";
    bg = "#3B0707";
  } else if (rawStatus === "warning" || rawStatus === "warn") {
    badgeTxt = "WARN";
    color = "#F59E0B";
    bg = "#2B1B06";
  } else if (rawStatus === "disabled" || (ai.enabled === false && (!rawStatus || rawStatus === "idle"))) {
    badgeTxt = "OFF";
    color = "#64748B";
    bg = "#111827";
  } else if (rawStatus === "idle") {
    badgeTxt = "OK";
    color = "#22C55E";
    bg = "#0B1622";
  }

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
    <rect width="144" height="144" rx="22" fill="${bg}"/>
    <rect x="4" y="4" width="136" height="136" rx="18" fill="none" stroke="${color}" stroke-opacity="0.8" stroke-width="3"/>
    <text x="72" y="25" text-anchor="middle" font-family="${FONT_STACK}" font-size="11" font-weight="800" fill="#CBD5E1">AI GUARD • ${escXml(engineTxt)}</text>

    <path d="M72 34 L100 44 V65 C100 83 88 95 72 101 C56 95 44 83 44 65 V44 Z" fill="#0F172A" stroke="${color}" stroke-width="3"/>
    <text x="72" y="74" text-anchor="middle" font-family="${FONT_STACK}" font-size="22" font-weight="900" fill="#FFFFFF">${score}%</text>

    <rect x="26" y="109" width="92" height="24" rx="12" fill="${color}"/>
    <text x="72" y="126" text-anchor="middle" font-family="${FONT_STACK}" font-size="13" font-weight="900" fill="#090D14">${escXml(badgeTxt)}</text>
  </svg>`;
  return svgToDataUri(svg);
}

module.exports = {
  SPOOL_ROTATION_ORDER,
  normalizeHex,
  normalizeSlotMode,
  cycleSlotMode,
  resolveSpoolView,
  formatEtaMinutes,
  classifyThermalState,
  renderOfflineKeySvg,
  renderProgressKeySvg,
  renderProgressEncoderFeedback,
  renderTempsKeySvg,
  renderTempsEncoderFeedback,
  renderSpoolKeySvg,
  renderSpoolEncoderFeedback,
  renderLedKeySvg,
  renderPauseKeySvg,
  renderAiGuardKeySvg,
};
