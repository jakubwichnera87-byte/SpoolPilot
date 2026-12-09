"use strict";

let sdWebsocket = null;
let piUUID = "";
let actionUUID = "";
let actionSettings = {};
let globalSettings = {};

const ACTION_HINTS = {
  "com.spoolpilot.progress":
    "Keypad: shows circular %, ETA, layer & flashes red on AI Spaghetti Alert (press opens SpoolPilot). Stream Deck+: wide $B1 progress bar; tap strip to run an instant AI Guard check.",
  "com.spoolpilot.temps":
    "Keypad: live Nozzle & Bed actual/target °C with thermal color coding (press toggles Chamber LED). Stream Deck+: dual temperature LCD card; dial press toggles Chamber LED.",
  "com.spoolpilot.spool":
    "Tints key & touch-strip bar with the exact filament hex color, material, grams & <100g warning. Rotate Stream Deck+ dial to cycle AMS Slots 1–4 & Active Spool live!",
  "com.spoolpilot.led":
    "1-click Chamber LED toggle ON/OFF with live illuminated bulb indicator.",
  "com.spoolpilot.pause":
    "Accidental-press safety: hold key down until the confirmation ring completes before Pause/Resume is sent.",
  "com.spoolpilot.aiguard":
    "Shows Gemini 3 Vision / CV status (OK, WARN, ALERT) and anomaly %. Press for an immediate snapshot check.",
};

function sendMsg(obj) {
  if (sdWebsocket && sdWebsocket.readyState === WebSocket.OPEN) {
    sdWebsocket.send(JSON.stringify(obj));
  }
}

function updateContextVisibility() {
  document.getElementById("sec-spool").classList.toggle("hidden", actionUUID !== "com.spoolpilot.spool");
  document.getElementById("sec-pause").classList.toggle("hidden", actionUUID !== "com.spoolpilot.pause");
  const hintEl = document.getElementById("action-summary-txt");
  if (hintEl) {
    hintEl.textContent = ACTION_HINTS[actionUUID] || "Connected to SpoolPilot Command Center.";
  }
}

function populateFormFields(opts = {}) {
  const activeEl = document.activeElement;
  const srvInput = document.getElementById("inp-server-url");
  if (srvInput && activeEl !== srvInput && opts.includeServerUrl !== false) {
    srvInput.value = globalSettings.serverUrl || actionSettings.serverUrl || "http://127.0.0.1:8090";
  }

  const slotSel = document.getElementById("sel-slot-mode");
  if (slotSel && activeEl !== slotSel) {
    slotSel.value = actionSettings.slotMode || "active";
  }

  const lowInp = document.getElementById("inp-low-grams");
  if (lowInp && activeEl !== lowInp) {
    const rawLow = Number(actionSettings.lowSpoolGrams);
    lowInp.value = Number.isFinite(rawLow) && rawLow >= 10 ? rawLow : 100;
  }

  const holdRange = document.getElementById("rng-hold-ms");
  const holdLbl = document.getElementById("lbl-hold-sec");
  const rawMs = Number(actionSettings.holdDurationMs);
  const ms = Number.isFinite(rawMs) && rawMs >= 500 ? rawMs : 1200;
  if (holdRange && activeEl !== holdRange) holdRange.value = String(ms);
  if (holdLbl && activeEl !== holdRange) holdLbl.textContent = (ms / 1000).toFixed(1) + " s";
}

function saveActionSettings() {
  const slotSel = document.getElementById("sel-slot-mode");
  const lowInp = document.getElementById("inp-low-grams");
  const holdRange = document.getElementById("rng-hold-ms");

  if (actionUUID === "com.spoolpilot.spool") {
    actionSettings.slotMode = slotSel ? slotSel.value : "active";
    const parsedLow = Number(lowInp?.value);
    actionSettings.lowSpoolGrams = Number.isFinite(parsedLow) ? Math.max(10, Math.min(500, parsedLow)) : 100;
  }
  if (actionUUID === "com.spoolpilot.pause") {
    const parsedHold = Number(holdRange?.value);
    actionSettings.holdDurationMs = Number.isFinite(parsedHold) ? Math.max(500, Math.min(3000, parsedHold)) : 1200;
  }

  sendMsg({
    event: "setSettings",
    context: piUUID,
    payload: actionSettings,
  });
}

function saveAndTestServerUrl() {
  const srvInput = document.getElementById("inp-server-url");
  const urlVal = (srvInput?.value || "http://127.0.0.1:8090").trim() || "http://127.0.0.1:8090";
  if (srvInput) srvInput.value = urlVal;
  globalSettings.serverUrl = urlVal;
  actionSettings.serverUrl = urlVal;

  sendMsg({
    event: "setGlobalSettings",
    context: piUUID,
    payload: globalSettings,
  });
  saveActionSettings();
  sendMsg({
    event: "sendToPlugin",
    action: actionUUID,
    context: piUUID,
    payload: { cmd: "setServerUrl", serverUrl: urlVal },
  });
}

function applyPluginLiveStatus(statusPayload) {
  const pill = document.getElementById("conn-status-pill");
  const detail = document.getElementById("conn-detail-txt");
  if (!pill || !detail || !statusPayload) return;

  if (statusPayload.connected) {
    pill.className = "status-pill ok";
    pill.textContent = "● Connected";
    const pName = statusPayload.printerName || "SpoolPilot";
    const pState = statusPayload.printerState || "IDLE";
    const resolved = statusPayload.resolvedUrl ? ` (${statusPayload.resolvedUrl})` : "";
    detail.textContent = `${pName} • ${pState}${resolved}`;
  } else {
    pill.className = "status-pill off";
    pill.textContent = "○ Offline";
    detail.textContent = "Waiting for SpoolPilot desktop/server…";
  }

  const slotSel = document.getElementById("sel-slot-mode");
  if (slotSel) {
    const opts = Array.from(slotSel.options);
    const hasLiveSlots = Boolean(statusPayload.connected && Array.isArray(statusPayload.amsSlots) && statusPayload.amsSlots.length);
    if (!hasLiveSlots) {
      for (let i = 1; i <= 4; i++) {
        const opt = opts.find((o) => o.value === `ams_${i}`);
        if (opt) opt.textContent = `AMS Slot ${i} (A${i})`;
      }
    } else {
      statusPayload.amsSlots.forEach((sl) => {
        const opt = opts.find((o) => o.value === sl.slot_key);
        if (opt && sl.label) {
          opt.textContent = `AMS Slot ${sl.index} — ${sl.label}`;
        }
      });
    }
  }
}

// Required global callback invoked by Elgato Stream Deck Property Inspector host
window.connectElgatoStreamDeckSocket = function (
  inPort,
  inPropertyInspectorUUID,
  inRegisterEvent,
  inInfo,
  inActionInfo
) {
  piUUID = inPropertyInspectorUUID;
  try {
    const parsedAction = typeof inActionInfo === "string" ? JSON.parse(inActionInfo) : inActionInfo;
    actionUUID = parsedAction?.action || "";
    actionSettings = parsedAction?.payload?.settings || {};
  } catch (err) {
    console.warn("[StreamDeck PI] Failed parsing actionInfo:", err?.message || err);
  }

  updateContextVisibility();
  populateFormFields();

  sdWebsocket = new WebSocket("ws://127.0.0.1:" + inPort);
  sdWebsocket.onopen = function () {
    sendMsg({ event: inRegisterEvent, uuid: inPropertyInspectorUUID });
    sendMsg({ event: "getGlobalSettings", context: inPropertyInspectorUUID });
    sendMsg({
      event: "sendToPlugin",
      action: actionUUID,
      context: piUUID,
      payload: { cmd: "getStatus" },
    });
  };

  sdWebsocket.onmessage = function (evt) {
    try {
      const msg = JSON.parse(evt.data);
      if (msg.event === "didReceiveGlobalSettings") {
        globalSettings = msg.payload?.settings || {};
        populateFormFields({ includeServerUrl: true });
      } else if (msg.event === "didReceiveSettings") {
        actionSettings = msg.payload?.settings || {};
        populateFormFields({ includeServerUrl: false });
      } else if (msg.event === "sendToPropertyInspector") {
        applyPluginLiveStatus(msg.payload);
      }
    } catch (err) {
      console.warn("[StreamDeck PI] Invalid WS message:", err?.message || err);
    }
  };
};

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("btn-save-url")?.addEventListener("click", saveAndTestServerUrl);
  document.getElementById("inp-server-url")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") saveAndTestServerUrl();
  });
  document.getElementById("sel-slot-mode")?.addEventListener("change", saveActionSettings);
  document.getElementById("inp-low-grams")?.addEventListener("change", saveActionSettings);
  document.getElementById("rng-hold-ms")?.addEventListener("input", (e) => {
    const ms = Number(e.target.value || 1200);
    const lbl = document.getElementById("lbl-hold-sec");
    if (lbl) lbl.textContent = (ms / 1000).toFixed(1) + " s";
  });
  document.getElementById("rng-hold-ms")?.addEventListener("change", saveActionSettings);
});
