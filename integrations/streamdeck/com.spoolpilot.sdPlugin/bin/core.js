"use strict";

/**
 * SpoolPilot v8.1.0 — Stream Deck SDK v2 Core Controller & Zero-Bloat RFC6455 WebSocket Client.
 * Supports all Stream Deck Keypad models (Mini, MK.2, XL, Neo, Mobile, Pedal) + Stream Deck+ Encoders & Touch Strip.
 */

const crypto = require("node:crypto");
const EventEmitter = require("node:events");
const http = require("node:http");
const https = require("node:https");
const net = require("node:net");
const tls = require("node:tls");
const {
  normalizeSlotMode,
  cycleSlotMode,
  renderProgressKeySvg,
  renderProgressEncoderFeedback,
  renderTempsKeySvg,
  renderTempsEncoderFeedback,
  renderSpoolKeySvg,
  renderSpoolEncoderFeedback,
  renderLedKeySvg,
  renderPauseKeySvg,
  renderAiGuardKeySvg,
} = require("./svg_renderer");

const DEFAULT_SERVER_URL = "http://127.0.0.1:8090";
const LOCAL_FALLBACK_URL = "http://127.0.0.1:8765";
const DEFAULT_HOLD_MS = 1200;

const ACTION_UUIDS = {
  PROGRESS: "com.spoolpilot.progress",
  TEMPS: "com.spoolpilot.temps",
  SPOOL: "com.spoolpilot.spool",
  LED: "com.spoolpilot.led",
  PAUSE: "com.spoolpilot.pause",
  AIGUARD: "com.spoolpilot.aiguard",
};

/**
 * Minimal, dependency-free RFC 6455 WebSocket Client over node:net / node:tls.
 * Eliminates any node_modules bloat while supporting ws:// and wss:// on Windows & macOS.
 */
class Rfc6455WebSocketClient extends EventEmitter {
  constructor(urlStr) {
    super();
    this.url = new URL(urlStr);
    this.socket = null;
    this.readyState = 0; // 0=CONNECTING, 1=OPEN, 2=CLOSING, 3=CLOSED
    this._buffer = Buffer.alloc(0);
    this._handshakeDone = false;
    this._fragOpcode = 0;
    this._fragChunks = [];
    this._connect();
  }

  _connect() {
    const isSecure = this.url.protocol === "wss:";
    const port = Number(this.url.port) || (isSecure ? 443 : 80);
    const rawHost = this.url.hostname || "127.0.0.1";
    const host = rawHost.startsWith("[") && rawHost.endsWith("]") ? rawHost.slice(1, -1) : rawHost;
    const hostForHeader = host.includes(":") ? `[${host}]` : host;
    const wsKey = crypto.randomBytes(16).toString("base64");
    const expectedAccept = crypto
      .createHash("sha1")
      .update(wsKey + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
      .digest("base64");

    const opts = { host, port };
    if (isSecure && !net.isIP(host)) {
      opts.servername = host;
    }
    const sock = isSecure ? tls.connect(opts) : net.connect(opts);
    this.socket = sock;
    sock.setNoDelay(true);

    const handshakeTimer = setTimeout(() => {
      if (!this._handshakeDone && this.readyState === 0) {
        this.emit("error", new Error("WebSocket handshake timeout"));
        try { sock.destroy(); } catch (_) {}
      }
    }, 8000);
    if (typeof handshakeTimer.unref === "function") handshakeTimer.unref();
    const clearHandshakeTimer = () => clearTimeout(handshakeTimer);

    const onConnect = () => {
      const pathWithQuery = (this.url.pathname || "/") + (this.url.search || "");
      const defaultPort = isSecure ? 443 : 80;
      const hostHeader = Number(port) === defaultPort ? hostForHeader : `${hostForHeader}:${port}`;
      const reqLines = [
        `GET ${pathWithQuery} HTTP/1.1`,
        `Host: ${hostHeader}`,
        "Upgrade: websocket",
        "Connection: Upgrade",
        `Sec-WebSocket-Key: ${wsKey}`,
        "Sec-WebSocket-Version: 13",
        "\r\n",
      ];
      sock.write(reqLines.join("\r\n"));
    };

    sock.once(isSecure ? "secureConnect" : "connect", onConnect);

    sock.on("data", (chunk) => {
      this._buffer = Buffer.concat([this._buffer, chunk]);
      if (!this._handshakeDone) {
        const hdrEnd = this._buffer.indexOf("\r\n\r\n");
        if (hdrEnd === -1) return;
        const headerStr = this._buffer.subarray(0, hdrEnd).toString("utf8");
        this._buffer = this._buffer.subarray(hdrEnd + 4);
        clearHandshakeTimer();
        if (!/^HTTP\/1\.1 101\b/i.test(headerStr) || !headerStr.includes(expectedAccept)) {
          this.emit("error", new Error("WebSocket handshake rejected"));
          this.close();
          return;
        }
        this._handshakeDone = true;
        this.readyState = 1;
        this.emit("open");
      }
      this._drainFrames();
    });

    sock.on("error", (err) => {
      clearHandshakeTimer();
      this.emit("error", err);
    });

    sock.on("close", () => {
      clearHandshakeTimer();
      const prev = this.readyState;
      this.readyState = 3;
      if (prev !== 3) this.emit("close");
    });
  }

  _drainFrames() {
    while (this._buffer.length >= 2) {
      const b0 = this._buffer[0];
      const b1 = this._buffer[1];
      const fin = (b0 & 0x80) !== 0;
      const opcode = b0 & 0x0f;
      const masked = (b1 & 0x80) !== 0;
      let payloadLen = b1 & 0x7f;
      let offset = 2;

      if (payloadLen === 126) {
        if (this._buffer.length < 4) return;
        payloadLen = this._buffer.readUInt16BE(2);
        offset = 4;
      } else if (payloadLen === 127) {
        if (this._buffer.length < 10) return;
        payloadLen = Number(this._buffer.readBigUInt64BE(2));
        offset = 10;
      }
      if (!Number.isFinite(payloadLen) || payloadLen < 0 || payloadLen > 16 * 1024 * 1024) {
        this.emit("error", new Error("WebSocket frame too large"));
        this.close();
        return;
      }

      const maskLen = masked ? 4 : 0;
      if (this._buffer.length < offset + maskLen + payloadLen) return;

      let payload = this._buffer.subarray(offset + maskLen, offset + maskLen + payloadLen);
      if (masked) {
        const mask = this._buffer.subarray(offset, offset + 4);
        const unmasked = Buffer.allocUnsafe(payloadLen);
        for (let i = 0; i < payloadLen; i++) {
          unmasked[i] = payload[i] ^ mask[i & 3];
        }
        payload = unmasked;
      }
      this._buffer = this._buffer.subarray(offset + maskLen + payloadLen);

      if (opcode === 0x8) {
        // Close
        this.close();
        return;
      } else if (opcode === 0x9) {
        // Ping -> Pong
        this._sendFrame(0x0a, payload);
      } else if (opcode === 0x0a) {
        // Pong
      } else if (opcode === 0x1 || opcode === 0x2) {
        if (fin) {
          this.emit("message", payload.toString("utf8"));
        } else {
          this._fragOpcode = opcode;
          this._fragChunks = [payload];
        }
      } else if (opcode === 0x0 && this._fragOpcode) {
        this._fragChunks.push(payload);
        if (fin) {
          const full = Buffer.concat(this._fragChunks);
          this._fragOpcode = 0;
          this._fragChunks = [];
          this.emit("message", full.toString("utf8"));
        }
      }
    }
  }

  _sendFrame(opcode, payloadBuf) {
    if (this.readyState !== 1 || !this.socket || this.socket.destroyed) return false;
    const len = payloadBuf.length;
    let hdrLen = 2;
    if (len >= 126 && len <= 65535) hdrLen = 4;
    else if (len > 65535) hdrLen = 10;

    const mask = crypto.randomBytes(4);
    const frame = Buffer.allocUnsafe(hdrLen + 4 + len);
    frame[0] = 0x80 | (opcode & 0x0f);
    if (len < 126) {
      frame[1] = 0x80 | len;
    } else if (len <= 65535) {
      frame[1] = 0x80 | 126;
      frame.writeUInt16BE(len, 2);
    } else {
      frame[1] = 0x80 | 127;
      frame.writeBigUInt64BE(BigInt(len), 2);
    }
    mask.copy(frame, hdrLen);
    for (let i = 0; i < len; i++) {
      frame[hdrLen + 4 + i] = payloadBuf[i] ^ mask[i & 3];
    }
    this.socket.write(frame);
    return true;
  }

  send(text) {
    const buf = Buffer.from(String(text), "utf8");
    return this._sendFrame(0x1, buf);
  }

  close() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    try {
      if (this.socket && !this.socket.destroyed) {
        this.socket.destroy();
      }
    } catch (err) {
      console.debug("[StreamDeck] socket destroy skipped:", err?.message || err);
    }
    this.emit("close");
  }
}

/**
 * Lightweight HTTP JSON helper using Node's built-in http/https modules.
 */
function httpJsonRequest(method, fullUrl, bodyObj = null, timeoutMs = 4500) {
  return new Promise((resolve, reject) => {
    let parsed;
    try {
      parsed = new URL(fullUrl);
    } catch (err) {
      reject(err);
      return;
    }
    const isHttps = parsed.protocol === "https:";
    const transport = isHttps ? https : http;
    const payloadStr = bodyObj !== null ? JSON.stringify(bodyObj) : null;
    const headers = { Accept: "application/json" };
    if (payloadStr !== null) {
      headers["Content-Type"] = "application/json";
      headers["Content-Length"] = Buffer.byteLength(payloadStr, "utf8");
    }

    const req = transport.request(
      {
        method,
        hostname: String(parsed.hostname || "").replace(/^\[|\]$/g, ""),
        port: parsed.port || (isHttps ? 443 : 80),
        path: (parsed.pathname || "/") + (parsed.search || ""),
        headers,
        timeout: timeoutMs,
      },
      (res) => {
        const chunks = [];
        res.on("data", (c) => chunks.push(c));
        res.on("end", () => {
          const txt = Buffer.concat(chunks).toString("utf8");
          let json = null;
          try {
            json = txt ? JSON.parse(txt) : {};
          } catch (_) {
            json = { raw: txt };
          }
          resolve({ status: res.statusCode || 0, ok: (res.statusCode || 0) >= 200 && (res.statusCode || 0) < 300, data: json });
        });
      }
    );

    req.on("timeout", () => {
      req.destroy(new Error("HTTP timeout"));
    });
    req.on("error", (err) => reject(err));
    if (payloadStr !== null) req.write(payloadStr);
    req.end();
  });
}

function sanitizeBaseUrl(rawUrl) {
  const trimmed = String(rawUrl || "").trim().replace(/\/+$/, "");
  if (!trimmed) return DEFAULT_SERVER_URL;
  if (!/^https?:\/\//i.test(trimmed)) return "http://" + trimmed;
  return trimmed;
}

/**
 * Normalizes either `/api/streamdeck/status` OR `/api/dashboard` into a unified snapshot object.
 */
function normalizeBackendPayload(raw, baseUrl) {
  if (!raw || typeof raw !== "object") return null;

  // Format A: `/api/streamdeck/status`
  if (Array.isArray(raw.ams_slots) && raw.printer) {
    return {
      serverReachable: true,
      baseUrl,
      dashboardUrl: raw.dashboard_url || baseUrl,
      lowSpoolThresholdG: Number(raw.low_spool_threshold_g || 100),
      printer: { ...raw.printer },
      activeSpool: raw.active_spool || { slot_key: "active", title: "Active Spool", spool: null },
      amsSlots: raw.ams_slots,
      aiGuard: { ...(raw.ai_guard || {}) },
    };
  }

  // Format B: `/api/dashboard` fallback
  const pr = raw.printer || {};
  const spools = Array.isArray(raw.spools) ? raw.spools : [];
  const slots = Array.isArray(raw.slots) ? raw.slots : [];
  const lowThr = Number(raw.settings?.low_spool_threshold_g || 100);

  const packSp = (sp) => {
    if (!sp) return null;
    const rem = Number(sp.remaining_g ?? sp.remaining_grams ?? 0);
    const lbl = Math.max(1, Number(sp.label_weight || 1000));
    return {
      id: sp.id,
      brand: sp.brand || "",
      material: sp.material || "PLA",
      subtype: sp.subtype || "",
      color_name: sp.color_name || "",
      hex: sp.hex || "#00AE42",
      remaining_g: rem,
      label_weight: lbl,
      pct_remaining: Math.max(0, Math.min(100, Math.round((rem / lbl) * 100))),
      low_spool: rem < lowThr,
    };
  };

  const nonExt = slots.filter((s) => !s.is_external);
  const amsSlots = [0, 1, 2, 3].map((i) => ({
    index: i + 1,
    slot_key: `ams_${i + 1}`,
    title: nonExt[i]?.title || `AMS ${i + 1}`,
    is_active: Boolean(nonExt[i]?.is_active_extruder),
    spool: packSp(nonExt[i]?.spool),
  }));

  const mountedId = raw.active_print_filament?.spool_id || pr.mounted_spool_id || raw.printer_config?.mounted_spool_id;
  const mountedSp = spools.find((s) => Number(s.id) === Number(mountedId)) || slots.find((s) => s.spool)?.spool || spools[0] || null;
  const ai = raw.ai_guard || {};
  const hasConnFlag = pr.connected !== undefined || pr.lan_connected !== undefined || pr.cloud_mqtt_connected !== undefined;
  const isPrinterOnline = hasConnFlag ? Boolean(pr.connected || pr.lan_connected || pr.cloud_mqtt_connected) : true;

  return {
    serverReachable: true,
    baseUrl,
    dashboardUrl: baseUrl,
    lowSpoolThresholdG: lowThr,
    printer: {
      name: pr.name || raw.printer_config?.name || "SpoolPilot",
      model: pr.model || raw.printer_config?.model || "3D Printer",
      driver_type: pr.driver_type || raw.printer_config?.driver_type || "bambu",
      online: isPrinterOnline,
      gcode_state: String(pr.gcode_state || "IDLE").toUpperCase(),
      progress_pct: Number(pr.progress_pct || 0),
      remaining_minutes: Number(pr.remaining_minutes || 0),
      current_layer: Number(pr.current_layer || 0),
      total_layers: Number(pr.total_layers || 0),
      job_name: pr.subtask_name || pr.gcode_file || "",
      nozzle_temp: Number(pr.nozzle_temp || 0),
      nozzle_target: Number(pr.nozzle_target || 0),
      bed_temp: Number(pr.bed_temp || 0),
      bed_target: Number(pr.bed_target || 0),
      chamber_light: Boolean(pr.chamber_light),
      filament_used_g: Number(pr.filament_used_g || 0),
    },
    activeSpool: {
      slot_key: "active",
      title: raw.active_print_filament?.slot_label || "Active Spool",
      spool: packSp(mountedSp),
    },
    amsSlots,
    aiGuard: {
      status: String(ai.status || "idle").toLowerCase(),
      anomaly_score: Math.max(Number(ai.anomaly_score || 0), Number(ai.spaghetti_score || 0), Number(ai.blob_score || 0)),
      spaghetti_score: Number(ai.spaghetti_score || 0),
      blob_score: Number(ai.blob_score || 0),
      confidence: Number(ai.confidence || 0),
      engine: ai.engine || "cv_v2",
      summary: ai.summary || ai.summary_pl || "",
    },
  };
}

/**
 * Main Stream Deck Plugin Controller.
 */
class SpoolPilotStreamDeckPlugin {
  constructor(options = {}) {
    this.pluginUUID = options.pluginUUID || "com.spoolpilot";
    this.registerEvent = options.registerEvent || "registerPlugin";
    this.sdPort = options.port || null;
    this.sendToHostFn = options.sendToHostFn || null;
    this.pollIntervalMs = options.pollIntervalMs || 2500;

    this.sdWs = null;
    this.backendWs = null;
    this.backendWsUrl = "";
    this.backendReconnectTimer = null;
    this._startDelayTimer = null;
    this.pollTimer = null;
    this._pollLoopStarted = false;
    this.flashTimer = null;
    this.flashPhase = 0;
    this.stopped = false;

    this.globalSettings = {
      serverUrl: DEFAULT_SERVER_URL,
    };
    this.resolvedBaseUrl = DEFAULT_SERVER_URL;
    this._pollSeq = 0;
    this._disablePortFallback = process.env.SPOOLPILOT_DISABLE_PORT_FALLBACK === "1";

    // context -> { action, context, controller, settings }
    this.instances = new Map();
    // context -> { startedAt, intervalId, timeoutId, triggered, durationMs }
    this.pauseHolds = new Map();
    this._noticeTimers = new Map();
    this.inspectingAi = false;

    this.snapshot = {
      serverReachable: false,
      baseUrl: DEFAULT_SERVER_URL,
      dashboardUrl: DEFAULT_SERVER_URL,
      lowSpoolThresholdG: 100,
      printer: {},
      activeSpool: { slot_key: "active", title: "Active Spool", spool: null },
      amsSlots: [],
      aiGuard: { status: "idle", anomaly_score: 0 },
    };
  }

  start() {
    this.stopped = false;
    if (this.sdPort && !this.sendToHostFn) {
      this._connectStreamDeckHost();
      // Give Stream Deck host 180ms to deliver didReceiveGlobalSettings before first poll
      this._startDelayTimer = setTimeout(() => {
        this._startDelayTimer = null;
        if (!this.stopped && !this._pollLoopStarted) this._startBackendLoop();
      }, 180);
    } else {
      this._startBackendLoop();
    }
    this.flashTimer = setInterval(() => {
      if (this.snapshot?.aiGuard?.enabled !== false && String(this.snapshot?.aiGuard?.status || "").toLowerCase() === "alert") {
        this.flashPhase = (this.flashPhase + 1) % 2;
        this.renderAllInstances([ACTION_UUIDS.PROGRESS]);
      }
    }, 650);
  }

  stop() {
    this.stopped = true;
    this._pollLoopStarted = false;
    if (this._startDelayTimer) {
      clearTimeout(this._startDelayTimer);
      this._startDelayTimer = null;
    }
    if (this.pollTimer) {
      clearTimeout(this.pollTimer);
      this.pollTimer = null;
    }
    if (this.flashTimer) {
      clearInterval(this.flashTimer);
      this.flashTimer = null;
    }
    if (this.backendReconnectTimer) {
      clearTimeout(this.backendReconnectTimer);
      this.backendReconnectTimer = null;
    }
    for (const t of this._noticeTimers.values()) {
      clearTimeout(t);
    }
    this._noticeTimers.clear();
    for (const ctx of this.pauseHolds.keys()) {
      this._clearPauseHold(ctx);
    }
    if (this.backendWs) this.backendWs.close();
    if (this.sdWs) this.sdWs.close();
  }

  sendToHost(msgObj) {
    if (this.sendToHostFn) {
      this.sendToHostFn(msgObj);
      return;
    }
    if (this.sdWs && this.sdWs.readyState === 1) {
      this.sdWs.send(JSON.stringify(msgObj));
    }
  }

  _connectStreamDeckHost() {
    const ws = new Rfc6455WebSocketClient(`ws://127.0.0.1:${this.sdPort}`);
    this.sdWs = ws;
    ws.on("open", () => {
      this.sendToHost({ event: this.registerEvent, uuid: this.pluginUUID });
      this.sendToHost({ event: "getGlobalSettings", context: this.pluginUUID });
    });
    ws.on("message", (rawTxt) => {
      try {
        const msg = JSON.parse(rawTxt);
        this.handleStreamDeckMessage(msg);
      } catch (err) {
        console.warn("[StreamDeck] invalid host WS message:", err?.message || err);
      }
    });
    ws.on("error", () => {});
    ws.on("close", () => {
      if (!this.stopped) {
        this.stop();
        if (this.sdPort) process.exit(0);
      }
    });
  }

  getConfiguredServerUrl(instanceSettings = null) {
    const fromInst = instanceSettings?.serverUrl ? String(instanceSettings.serverUrl).trim() : "";
    const fromGlobal = this.globalSettings?.serverUrl ? String(this.globalSettings.serverUrl).trim() : "";
    return sanitizeBaseUrl(fromInst || fromGlobal || DEFAULT_SERVER_URL);
  }

  async _fetchStatusFromCandidate(baseUrl) {
    try {
      const r1 = await httpJsonRequest("GET", `${baseUrl}/api/streamdeck/status`, null, 2800);
      if (r1.ok && r1.data && typeof r1.data === "object") {
        return normalizeBackendPayload(r1.data, baseUrl);
      }
    } catch (err) {
      console.debug("[StreamDeck] status endpoint fallback:", err?.message || err);
    }
    const r2 = await httpJsonRequest("GET", `${baseUrl}/api/dashboard`, null, 3200);
    if (r2.ok && r2.data && typeof r2.data === "object") {
      return normalizeBackendPayload(r2.data, baseUrl);
    }
    throw new Error("SpoolPilot unreachable");
  }

  async pollBackendOnce() {
    if (this.stopped) return false;
    const mySeq = ++this._pollSeq;
    const configured = this.getConfiguredServerUrl();
    const candidates = [configured];
    if (
      !this._disablePortFallback &&
      (configured === "http://127.0.0.1:8090" || configured === "http://localhost:8090") &&
      !candidates.includes(LOCAL_FALLBACK_URL)
    ) {
      candidates.push(LOCAL_FALLBACK_URL);
    }

    for (const cand of candidates) {
      try {
        const snap = await this._fetchStatusFromCandidate(cand);
        if (mySeq !== this._pollSeq || this.stopped) return false;
        if (snap) {
          this.resolvedBaseUrl = cand;
          this.snapshot = snap;
          this.renderAllInstances();
          this._broadcastStatusToPI();
          // Always ensure WS targets `cand` (_connectBackendWebSocket is a no-op if already connected to the same wsTarget).
          this._connectBackendWebSocket(cand);
          return true;
        }
      } catch (err) {
        console.debug("[StreamDeck] backend candidate unreachable:", cand, err?.message || err);
      }
    }

    if (mySeq !== this._pollSeq || this.stopped) return false;
    if (this.snapshot.serverReachable) {
      this.snapshot = { ...this.snapshot, serverReachable: false };
      this.renderAllInstances();
      this._broadcastStatusToPI();
    } else {
      this.renderAllInstances();
    }
    return false;
  }

  _startBackendLoop() {
    if (this._pollLoopStarted || this.pollTimer || this.stopped) return;
    this._pollLoopStarted = true;
    const scheduleNext = () => {
      if (this.stopped) {
        this._pollLoopStarted = false;
        return;
      }
      this.pollTimer = setTimeout(async () => {
        this.pollTimer = null;
        try {
          await this.pollBackendOnce();
        } catch (err) {
          console.warn("[StreamDeck] pollBackendOnce error:", err?.message || err);
        }
        scheduleNext();
      }, this.pollIntervalMs);
    };
    this.pollBackendOnce().catch(() => {}).finally(scheduleNext);
  }

  _connectBackendWebSocket(baseUrl) {
    if (this.stopped) return;
    const wsScheme = baseUrl.startsWith("https://") ? "wss://" : "ws://";
    const wsTarget = wsScheme + baseUrl.replace(/^https?:\/\//i, "") + "/ws";
    if (this.backendWs && (this.backendWs.readyState === 0 || this.backendWs.readyState === 1) && this.backendWsUrl === wsTarget) {
      return;
    }
    if (this.backendWs) {
      try {
        this.backendWs.close();
      } catch (err) {
        console.debug("[StreamDeck] previous backendWs close:", err?.message || err);
      }
    }
    this.backendWsUrl = wsTarget;
    const ws = new Rfc6455WebSocketClient(wsTarget);
    this.backendWs = ws;

    ws.on("message", (txt) => {
      if (this.backendWs !== ws) return;
      try {
        const msg = JSON.parse(txt);
        this.applyBackendWsEvent(msg);
      } catch (err) {
        console.warn("[StreamDeck] backend WS parse error:", err?.message || err);
      }
    });

    ws.on("close", () => {
      if (this.stopped || this.backendWs !== ws) return;
      if (this.backendReconnectTimer) clearTimeout(this.backendReconnectTimer);
      this.backendReconnectTimer = setTimeout(() => {
        if (!this.stopped) this.pollBackendOnce();
      }, 2000);
    });

    ws.on("error", () => {});
  }

  applyBackendWsEvent(msg) {
    if (!msg || typeof msg !== "object") return;
    if (msg.type === "state" && msg.printer) {
      const p = msg.printer;
      this.snapshot.serverReachable = true;
      const nextState = String(p.gcode_state ?? this.snapshot.printer.gcode_state ?? "IDLE").toUpperCase();
      const hasConnFlag = p.connected !== undefined || p.lan_connected !== undefined || p.cloud_mqtt_connected !== undefined;
      this.snapshot.printer = {
        ...this.snapshot.printer,
        name: p.name ?? this.snapshot.printer.name,
        model: p.model ?? this.snapshot.printer.model,
        driver_type: p.driver_type ?? this.snapshot.printer.driver_type,
        online: hasConnFlag ? Boolean(p.connected || p.lan_connected || p.cloud_mqtt_connected) : this.snapshot.printer.online,
        gcode_state: nextState,
        progress_pct: Number(p.progress_pct ?? this.snapshot.printer.progress_pct ?? 0),
        remaining_minutes: Number(p.remaining_minutes ?? this.snapshot.printer.remaining_minutes ?? 0),
        current_layer: Number(p.current_layer ?? this.snapshot.printer.current_layer ?? 0),
        total_layers: Number(p.total_layers ?? this.snapshot.printer.total_layers ?? 0),
        job_name: nextState === "IDLE" ? (p.subtask_name || p.gcode_file || "") : (p.subtask_name || p.gcode_file || this.snapshot.printer.job_name || ""),
        nozzle_temp: Number(p.nozzle_temp ?? this.snapshot.printer.nozzle_temp ?? 0),
        nozzle_target: Number(p.nozzle_target ?? this.snapshot.printer.nozzle_target ?? 0),
        bed_temp: Number(p.bed_temp ?? this.snapshot.printer.bed_temp ?? 0),
        bed_target: Number(p.bed_target ?? this.snapshot.printer.bed_target ?? 0),
        chamber_light: Boolean(p.chamber_light ?? this.snapshot.printer.chamber_light),
        filament_used_g: Number(p.filament_used_g ?? this.snapshot.printer.filament_used_g ?? 0),
      };
      if (msg.ai_guard) {
        this._mergeAiResult(msg.ai_guard);
      }
      this.renderAllInstances();
    } else if (msg.type === "ai_guard_alert" && msg.alert) {
      this._mergeAiResult(msg.alert);
      this.renderAllInstances();
    } else if (msg.type === "ai_guard_update" && msg.ai_guard) {
      this._mergeAiResult(msg.ai_guard);
      this.renderAllInstances();
    } else if (msg.type === "refresh") {
      this.pollBackendOnce();
    }
  }

  _mergeAiResult(aiObj, isManual = false) {
    if (!aiObj || typeof aiObj !== "object" || Object.keys(aiObj).length === 0) return;
    if (!isManual && this.snapshot.aiGuard?.enabled === false && aiObj.enabled !== true) {
      this.snapshot.aiGuard = {
        ...this.snapshot.aiGuard,
        enabled: false,
        status: "disabled",
      };
      return;
    }
    const nextEnabled = aiObj.enabled !== undefined ? Boolean(aiObj.enabled) : this.snapshot.aiGuard?.enabled;
    const rawStatus = String(aiObj.status || this.snapshot.aiGuard?.status || "ok").toLowerCase();
    this.snapshot.aiGuard = {
      ...this.snapshot.aiGuard,
      ...aiObj,
      enabled: nextEnabled,
      status: (!isManual && nextEnabled === false) ? "disabled" : rawStatus,
      anomaly_score: Math.max(
        Number(aiObj.anomaly_score || 0),
        Number(aiObj.spaghetti_score || 0),
        Number(aiObj.blob_score || 0)
      ),
    };
  }

  async handleStreamDeckMessage(msg) {
    if (!msg || !msg.event) return;
    const { event, action, context, payload } = msg;

    switch (event) {
      case "didReceiveGlobalSettings": {
        const st = payload?.settings || {};
        if (st.serverUrl) {
          this.globalSettings.serverUrl = sanitizeBaseUrl(st.serverUrl);
          this.globalSettings.serverUrlCustomized = true;
          this.resolvedBaseUrl = this.globalSettings.serverUrl;
        }
        if (this._startDelayTimer) {
          clearTimeout(this._startDelayTimer);
          this._startDelayTimer = null;
        }
        if (!this._pollLoopStarted) {
          this._startBackendLoop();
        } else {
          await this.pollBackendOnce();
        }
        break;
      }

      case "willAppear": {
        const controller = payload?.controller || "Keypad";
        const settings = { ...(payload?.settings || {}) };
        if (settings.serverUrl && !this.globalSettings.serverUrlCustomized) {
          this.globalSettings.serverUrl = sanitizeBaseUrl(settings.serverUrl);
        }
        this.instances.set(context, { action, context, controller, settings });
        this.renderInstance(context);
        break;
      }

      case "willDisappear": {
        this._clearPauseHold(context);
        if (this._pauseTriggeredContexts) this._pauseTriggeredContexts.delete(context);
        const nt = this._noticeTimers.get(context);
        if (nt) clearTimeout(nt);
        this._noticeTimers.delete(context);
        if (this._activeNoticeText) this._activeNoticeText.delete(context);
        this.instances.delete(context);
        break;
      }

      case "didReceiveSettings": {
        const existing = this.instances.get(context);
        const controller = payload?.controller || existing?.controller || "Keypad";
        const settings = { ...(payload?.settings || {}) };
        this.instances.set(context, { action, context, controller, settings });
        if (settings.serverUrl && !this.globalSettings.serverUrlCustomized) {
          this.globalSettings.serverUrl = sanitizeBaseUrl(settings.serverUrl);
          await this.pollBackendOnce();
        } else {
          this.renderInstance(context);
        }
        break;
      }

      case "propertyInspectorDidAppear": {
        this._sendStatusToPI(action, context);
        break;
      }

      case "sendToPlugin": {
        await this._handlePropertyInspectorRequest(action, context, payload || {});
        break;
      }

      case "keyDown": {
        if (action === ACTION_UUIDS.PAUSE) {
          this._startPauseHold(context, payload?.settings);
        }
        break;
      }

      case "keyUp": {
        await this._handleKeyUp(action, context, payload?.settings);
        break;
      }

      case "dialRotate": {
        if (action === ACTION_UUIDS.SPOOL) {
          this._handleSpoolDialRotate(context, payload?.ticks || 1);
        }
        break;
      }

      case "dialDown": {
        const now = Date.now();
        if (!this._lastDialPressAt) this._lastDialPressAt = new Map();
        if (now - (this._lastDialPressAt.get(context) || 0) < 250) break;
        this._lastDialPressAt.set(context, now);
        await this._handleDialPress(action, context);
        break;
      }

      case "dialPress": {
        if (payload?.pressed === true) {
          const now = Date.now();
          if (!this._lastDialPressAt) this._lastDialPressAt = new Map();
          if (now - (this._lastDialPressAt.get(context) || 0) < 250) break;
          this._lastDialPressAt.set(context, now);
          await this._handleDialPress(action, context);
        }
        break;
      }

      case "touchTap": {
        await this._handleTouchTap(action, context);
        break;
      }

      default:
        break;
    }
  }

  async _handlePropertyInspectorRequest(action, context, payload) {
    if (payload.cmd === "setServerUrl" && payload.serverUrl) {
      const clean = sanitizeBaseUrl(payload.serverUrl);
      this.globalSettings.serverUrl = clean;
      this.globalSettings.serverUrlCustomized = true;
      this.resolvedBaseUrl = clean;
      this.sendToHost({
        event: "setGlobalSettings",
        context: this.pluginUUID,
        payload: { ...this.globalSettings },
      });
      await this.pollBackendOnce();
      this._sendStatusToPI(action, context);
    } else if (payload.cmd === "testConnection") {
      if (payload.serverUrl) {
        const testUrl = sanitizeBaseUrl(payload.serverUrl);
        let snap = null;
        try {
          snap = await this._fetchStatusFromCandidate(testUrl);
        } catch (err) {
          console.warn("[StreamDeck] testConnection failed:", err?.message || err);
        }
        if (snap) {
          this.globalSettings.serverUrl = testUrl;
          this.globalSettings.serverUrlCustomized = true;
          this.resolvedBaseUrl = testUrl;
          this.snapshot = snap;
          this.renderAllInstances();
          this._connectBackendWebSocket(testUrl);
        } else {
          // Do not overwrite working saved serverUrl on a failed test probe
          this._sendStatusToPI(action, context, { connected: false, serverUrl: testUrl });
          return;
        }
      } else {
        await this.pollBackendOnce();
      }
      this._sendStatusToPI(action, context);
    } else if (payload.cmd === "getStatus") {
      this._sendStatusToPI(action, context);
    }
  }

  _sendStatusToPI(action, context, overrides = null) {
    if (!context) return;
    this.sendToHost({
      event: "sendToPropertyInspector",
      action,
      context,
      payload: {
        connected: overrides && "connected" in overrides ? Boolean(overrides.connected) : Boolean(this.snapshot?.serverReachable),
        serverUrl: (overrides && overrides.serverUrl) || this.globalSettings.serverUrl || DEFAULT_SERVER_URL,
        resolvedUrl: this.resolvedBaseUrl,
        printerName: this.snapshot?.printer?.name || "",
        printerState: this.snapshot?.printer?.gcode_state || "OFFLINE",
        amsSlots: (this.snapshot?.amsSlots || []).map((s) => ({
          index: s.index,
          slot_key: s.slot_key,
          label: s.spool ? `${s.spool.material} ${s.spool.color_name} (${Math.round(s.spool.remaining_g)}g)` : "Empty",
        })),
      },
    });
  }

  _broadcastStatusToPI() {
    for (const inst of this.instances.values()) {
      this._sendStatusToPI(inst.action, inst.context);
    }
  }

  renderAllInstances(filterActions = null) {
    for (const [ctx, inst] of this.instances.entries()) {
      if (filterActions && !filterActions.includes(inst.action)) continue;
      this.renderInstance(ctx);
    }
  }

  renderInstance(context, overrides = {}) {
    const inst = this.instances.get(context);
    if (!inst) return;
    const { action, controller, settings } = inst;
    const isEncoder = String(controller).toLowerCase() === "encoder";

    if (action === ACTION_UUIDS.PROGRESS) {
      if (isEncoder) {
        this.sendToHost({
          event: "setFeedback",
          context,
          payload: renderProgressEncoderFeedback(this.snapshot, this.flashPhase),
        });
      } else {
        this.sendToHost({
          event: "setImage",
          context,
          payload: { image: renderProgressKeySvg(this.snapshot, this.flashPhase), target: 0 },
        });
      }
    } else if (action === ACTION_UUIDS.TEMPS) {
      if (isEncoder) {
        this.sendToHost({
          event: "setFeedback",
          context,
          payload: renderTempsEncoderFeedback(this.snapshot),
        });
      } else {
        this.sendToHost({
          event: "setImage",
          context,
          payload: { image: renderTempsKeySvg(this.snapshot), target: 0 },
        });
      }
    } else if (action === ACTION_UUIDS.SPOOL) {
      const slotMode = normalizeSlotMode(settings?.slotMode ?? settings?.slotIndex ?? "active");
      const lowG = Number(settings?.lowSpoolGrams || this.snapshot.lowSpoolThresholdG || 100);
      if (isEncoder) {
        this.sendToHost({
          event: "setFeedback",
          context,
          payload: renderSpoolEncoderFeedback(this.snapshot, slotMode, lowG),
        });
      } else {
        this.sendToHost({
          event: "setImage",
          context,
          payload: { image: renderSpoolKeySvg(this.snapshot, slotMode, lowG), target: 0 },
        });
      }
    } else if (action === ACTION_UUIDS.LED) {
      this.sendToHost({
        event: "setImage",
        context,
        payload: { image: renderLedKeySvg(this.snapshot), target: 0 },
      });
    } else if (action === ACTION_UUIDS.PAUSE) {
      const holdMs = Math.max(400, Number(settings?.holdDurationMs || DEFAULT_HOLD_MS));
      let holdProg = overrides.holdProgress;
      if (holdProg === undefined) {
        const activeHold = this.pauseHolds.get(context);
        if (activeHold) {
          holdProg = activeHold.triggered
            ? 1.0
            : Math.max(0, Math.min(1, (Date.now() - activeHold.startedAt) / Math.max(1, activeHold.durationMs)));
        } else {
          holdProg = 0;
        }
      }
      if (overrides.noticeText !== undefined) {
        if (!this._activeNoticeText) this._activeNoticeText = new Map();
        if (overrides.noticeText) this._activeNoticeText.set(context, overrides.noticeText);
        else this._activeNoticeText.delete(context);
      }
      const notice = overrides.noticeText !== undefined
        ? overrides.noticeText
        : ((this._noticeTimers.has(context) && this._activeNoticeText?.get(context)) || "");
      this.sendToHost({
        event: "setImage",
        context,
        payload: { image: renderPauseKeySvg(this.snapshot, holdProg, holdMs, notice), target: 0 },
      });
    } else if (action === ACTION_UUIDS.AIGUARD) {
      this.sendToHost({
        event: "setImage",
        context,
        payload: { image: renderAiGuardKeySvg(this.snapshot, this.inspectingAi), target: 0 },
      });
    }
  }

  _openDashboardUrl(subhash = "") {
    const base = this.snapshot?.dashboardUrl || this.resolvedBaseUrl || this.getConfiguredServerUrl();
    this.sendToHost({
      event: "openUrl",
      payload: { url: base + subhash },
    });
  }

  async _toggleChamberLed(context) {
    if (!this.snapshot.serverReachable) {
      this.sendToHost({ event: "showAlert", context });
      return false;
    }
    const nextOn = !Boolean(this.snapshot.printer?.chamber_light);
    try {
      const res = await httpJsonRequest("POST", `${this.resolvedBaseUrl}/api/printer/light`, { on: nextOn }, 4000);
      if (res.ok) {
        this.snapshot.printer.chamber_light = nextOn;
        this.renderAllInstances([ACTION_UUIDS.LED, ACTION_UUIDS.TEMPS]);
        this.sendToHost({ event: "showOk", context });
        return true;
      }
    } catch (err) {
      console.warn("[StreamDeck] LED toggle failed:", err?.message || err);
    }
    this.sendToHost({ event: "showAlert", context });
    return false;
  }

  async _triggerAiGuardCheck(context) {
    if (!this.snapshot.serverReachable) {
      this.sendToHost({ event: "showAlert", context });
      return false;
    }
    if (this.inspectingAi) {
      return false;
    }
    this.inspectingAi = true;
    this.renderAllInstances([ACTION_UUIDS.AIGUARD]);

    try {
      let res = await httpJsonRequest("POST", `${this.resolvedBaseUrl}/api/ai-guard/inspect`, {}, 15000);
      if (res.status === 404) {
        res = await httpJsonRequest("POST", `${this.resolvedBaseUrl}/api/ai-guard/check-now`, {}, 15000);
      }
      this.inspectingAi = false;
      if (res.ok && res.data && res.data.ok !== false) {
        this._mergeAiResult(res.data, true);
        this.renderAllInstances([ACTION_UUIDS.AIGUARD, ACTION_UUIDS.PROGRESS]);
        if (String(res.data.status || this.snapshot.aiGuard.status).toLowerCase() === "alert") {
          this.sendToHost({ event: "showAlert", context });
        } else {
          this.sendToHost({ event: "showOk", context });
        }
        return true;
      }
    } catch (err) {
      console.warn("[StreamDeck] AI Guard inspect failed:", err?.message || err);
    }
    this.inspectingAi = false;
    this.renderAllInstances([ACTION_UUIDS.AIGUARD]);
    this.sendToHost({ event: "showAlert", context });
    return false;
  }

  _startPauseHold(context, eventSettings) {
    this._clearPauseHold(context);
    const inst = this.instances.get(context);
    const mergedSettings = { ...(inst?.settings || {}), ...(eventSettings || {}) };
    if (inst) inst.settings = mergedSettings;
    const durationMs = Math.max(400, Number(mergedSettings.holdDurationMs || DEFAULT_HOLD_MS));
    const startedAt = Date.now();

    const holdState = {
      startedAt,
      durationMs,
      triggered: false,
      intervalId: null,
      timeoutId: null,
    };
    this.pauseHolds.set(context, holdState);
    this.renderInstance(context, { holdProgress: 0.08 });

    holdState.intervalId = setInterval(() => {
      const elapsed = Date.now() - startedAt;
      const prog = Math.min(0.98, elapsed / durationMs);
      this.renderInstance(context, { holdProgress: prog });
    }, 100);

    holdState.timeoutId = setTimeout(async () => {
      if (holdState.intervalId) clearInterval(holdState.intervalId);
      holdState.triggered = true;
      if (!this._pauseTriggeredContexts) this._pauseTriggeredContexts = new Set();
      this._pauseTriggeredContexts.add(context);
      await this._executeSafePauseResume(context);
    }, durationMs);
  }

  _clearPauseHold(context) {
    const h = this.pauseHolds.get(context);
    if (!h) return;
    if (h.intervalId) clearInterval(h.intervalId);
    if (h.timeoutId) clearTimeout(h.timeoutId);
    this.pauseHolds.delete(context);
  }

  async _executeSafePauseResume(context) {
    if (!this.snapshot.serverReachable) {
      this._clearPauseHold(context);
      this.sendToHost({ event: "showAlert", context });
      this.renderInstance(context, { holdProgress: 0 });
      return false;
    }
    const st = String(this.snapshot.printer?.gcode_state || "IDLE").toUpperCase();
    if (!["RUNNING", "PREPARE", "PAUSE"].includes(st)) {
      this._clearPauseHold(context);
      this.sendToHost({ event: "showAlert", context });
      this.renderInstance(context, { holdProgress: 0 });
      return false;
    }
    const cmdAction = st === "PAUSE" ? "resume" : "pause";
    try {
      const res = await httpJsonRequest(
        "POST",
        `${this.resolvedBaseUrl}/api/printer/action`,
        { action: cmdAction },
        5000
      );
      if (res.ok) {
        // Render green "SENT!" with the pre-command state first, then flip state & clear hold after 350ms
        this.renderInstance(context, { holdProgress: 1.0 });
        this.snapshot.printer.gcode_state = cmdAction === "pause" ? "PAUSE" : "RUNNING";
        this.sendToHost({ event: "showOk", context });
        setTimeout(() => {
          this._clearPauseHold(context);
          if (!this.stopped) this.renderAllInstances([ACTION_UUIDS.PAUSE, ACTION_UUIDS.PROGRESS]);
        }, 350);
        return true;
      }
    } catch (err) {
      console.warn("[StreamDeck] Safe pause/resume failed:", err?.message || err);
    }
    this._clearPauseHold(context);
    this.sendToHost({ event: "showAlert", context });
    this.renderInstance(context, { holdProgress: 0 });
    return false;
  }

  async _handleKeyUp(action, context, eventSettings) {
    if (action === ACTION_UUIDS.PAUSE) {
      const h = this.pauseHolds.get(context);
      const holdMs = h?.durationMs || Number(eventSettings?.holdDurationMs || DEFAULT_HOLD_MS);
      const wasTriggered = Boolean(h?.triggered || this._pauseTriggeredContexts?.has(context));
      if (this._pauseTriggeredContexts) this._pauseTriggeredContexts.delete(context);
      this._clearPauseHold(context);
      if (!wasTriggered) {
        const secs = (Math.max(400, holdMs) / 1000).toFixed(1);
        this.renderInstance(context, { holdProgress: 0, noticeText: `Hold >= ${secs}s!` });
        const prevTimer = this._noticeTimers.get(context);
        if (prevTimer) clearTimeout(prevTimer);
        const timerId = setTimeout(() => {
          this._noticeTimers.delete(context);
          if (!this.stopped && this.instances.has(context)) {
            this.renderInstance(context, { holdProgress: 0 });
          }
        }, 1200);
        this._noticeTimers.set(context, timerId);
      } else if (!this._noticeTimers.has(context)) {
        this.renderInstance(context, { holdProgress: 0 });
      }
      return;
    }

    if (action === ACTION_UUIDS.PROGRESS) {
      this._openDashboardUrl("");
    } else if (action === ACTION_UUIDS.TEMPS) {
      await this._toggleChamberLed(context);
    } else if (action === ACTION_UUIDS.SPOOL) {
      this._handleSpoolDialRotate(context, 1);
    } else if (action === ACTION_UUIDS.LED) {
      await this._toggleChamberLed(context);
    } else if (action === ACTION_UUIDS.AIGUARD) {
      await this._triggerAiGuardCheck(context);
    }
  }

  _handleSpoolDialRotate(context, ticks) {
    const inst = this.instances.get(context);
    if (!inst) return;
    const cur = normalizeSlotMode(inst.settings?.slotMode ?? inst.settings?.slotIndex ?? "active");
    const next = cycleSlotMode(cur, ticks);
    inst.settings = { ...(inst.settings || {}), slotMode: next };
    this.sendToHost({
      event: "setSettings",
      context,
      payload: inst.settings,
    });
    this.renderInstance(context);
  }

  async _handleDialPress(action, context) {
    if (action === ACTION_UUIDS.TEMPS) {
      await this._toggleChamberLed(context);
    } else if (action === ACTION_UUIDS.PROGRESS) {
      this._openDashboardUrl("");
    } else if (action === ACTION_UUIDS.SPOOL) {
      this._openDashboardUrl("");
    }
  }

  async _handleTouchTap(action, context) {
    if (action === ACTION_UUIDS.PROGRESS) {
      await this._triggerAiGuardCheck(context);
    } else if (action === ACTION_UUIDS.TEMPS) {
      await this._toggleChamberLed(context);
    } else if (action === ACTION_UUIDS.SPOOL) {
      this._handleSpoolDialRotate(context, 1);
    }
  }
}

module.exports = {
  ACTION_UUIDS,
  DEFAULT_SERVER_URL,
  LOCAL_FALLBACK_URL,
  DEFAULT_HOLD_MS,
  Rfc6455WebSocketClient,
  httpJsonRequest,
  sanitizeBaseUrl,
  normalizeBackendPayload,
  SpoolPilotStreamDeckPlugin,
};
