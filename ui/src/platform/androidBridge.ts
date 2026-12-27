/**
 * Hardening #2: Synchronous Pre-Mount Java -> JS Bridge with Early Event Queue.
 *
 * `registerAndroidBridgeCallbacks()` MUST be called synchronously in `ui/src/main.tsx`
 * BEFORE `createRoot(...)` mounts React. Any native events emitted by `MainActivity.java`
 * during early WebView load (MQTT status/messages, QR scans, widget tab intents, backup
 * restores, Wi-Fi auto-sync) are captured immediately into `earlyQueue` and flushed into
 * the Zustand store as soon as `attachAndroidBridgeHandler()` runs.
 */
import type { TabId } from "../types/domain";

export interface NativeBridgeApi {
  // Exact MainActivity.java @JavascriptInterface signatures
  getAppVersion?: () => string;
  hasTestInstallation?: () => boolean;
  loadState?: () => string;
  loadPendingOps?: () => string;
  savePendingOps?: (json: string) => boolean;
  loadBundledColorCatalog?: () => string;
  saveState?: (json: string) => boolean | void;
  saveStateAsync?: (json: string) => void;
  updateLiveWidgetSnapshot?: (snapJson: string) => void;
  updateWidgetsNow?: () => void;
  getNetworkMode?: () => string;
  refreshPrinterStatus?: () => boolean;
  httpRequest?: (method: string, urlStr: string, bodyJson: string, bearerToken: string) => string;
  httpRequestAsync?: (
    cbId: string,
    method: string,
    urlStr: string,
    bodyJson: string,
    bearerToken: string,
  ) => void;
  saveExportToDownloads?: (fileName: string, mimeType: string, utf8Content: string) => string;
  shareExportFile?: (fileName: string, mimeType: string, utf8Content: string) => string;
  saveExportViaSafPicker?: (fileName: string, mimeType: string, utf8Content: string) => void;
  openBackupViaSafPicker?: () => void;
  downloadBinaryToDownloads?: (urlStr: string, fileName: string, mimeType: string, shareAfter: boolean) => void;
  downloadAndInstallUpdate?: (urlStr: string) => void;
  vibrateShort?: () => void;
  notifyUser?: (title: string, body: string) => void;
  startMqtt?: (
    host: string,
    port: number,
    user: string,
    pass: string,
    serial: string,
    modeLabel?: string,
  ) => void;
  getMqttDiagnostic?: () => string;
  stopMqtt?: () => void;
  previewLockScreenBar?: () => void;
  stopLockScreenBar?: () => void;
  sendMqttCommand?: (serial: string, commandJson: string) => boolean;
  openExternalUrl?: (url: string) => void;
  openBambuHandy?: () => boolean;
  openPocketSlice?: () => boolean;
  openExternalSlicer?: (pkg: string, fallbackUrl: string) => boolean;
  saveTextToDownloads?: (fileName: string, content: string, mimeType: string) => string;
  lastPrintResult?: () => string;
  clearFinishedPrintState?: () => void;
  syncBedCooldown?: (armed: boolean, targetC: number, startC: number) => void;
  shareText?: (title: string, text: string) => void;

  // Optional legacy / mock aliases kept for backwards compatibility in tests
  startQrScanner?: () => void;
  exportBackupSaf?: (filename: string, content: string) => void;
  importBackupSaf?: () => void;
  speakTts?: (text: string, lang?: string) => void;
  updateWidgets?: (json: string) => void;
  showNotification?: (title: string, body: string, channel?: string) => void;
  isNativeAndroid?: () => boolean;
}

export type BufferedNativeEvent =
  | { type: "mqtt_message"; topic: string; payload: string; receivedMs?: number }
  | { type: "mqtt_status"; connected: boolean; detail: string; waiting?: boolean }
  | { type: "cloud_auth_failed"; reason: string }
  | { type: "qr_scanned"; raw: string }
  | { type: "open_qr_scanner"; spool?: boolean }
  | { type: "spool_scanned"; raw: string }
  | { type: "mob_tab"; tab: string }
  | { type: "flush_persist" }
  | { type: "export_result"; ok: boolean; detail: string }
  | { type: "backup_restored"; json: string }
  | { type: "update_progress"; pct: number; status: string }
  | { type: "lock_bar_status"; active: boolean }
  | { type: "wifi_auto_sync"; ssid: string }
  | { type: "access_code_refreshed"; serial?: string; code: string }
  | { type: "shared_url"; url: string };

export interface AndroidBridgeHandlers {
  onEvent: (ev: BufferedNativeEvent) => void;
  onAndroidBack: () => boolean;
}

export interface ParsedQrPairing {
  lanUrl: string;
  tailscaleUrl: string;
  token: string;
}

interface PendingHttpEntry {
  resolve: (res: { status: number; body: string; error?: string }) => void;
  timer: ReturnType<typeof setTimeout>;
}

const MAX_EARLY_QUEUE = 128;
const earlyQueue: BufferedNativeEvent[] = [];
const pendingHttp = new Map<string, PendingHttpEntry>();
let activeHandlers: AndroidBridgeHandlers | null = null;
let bridgeRegistered = false;
let httpSeq = 0;

function enqueueOrDispatch(ev: BufferedNativeEvent): void {
  if (activeHandlers) {
    try {
      activeHandlers.onEvent(ev);
    } catch (err) {
      console.error("[SpoolPilot Bridge] handler error:", err);
    }
    return;
  }
  if (earlyQueue.length >= MAX_EARLY_QUEUE) {
    earlyQueue.shift();
  }
  earlyQueue.push(ev);
}

export function getNativeBridge(): NativeBridgeApi | null {
  const w = globalThis as unknown as { NativeBridge?: NativeBridgeApi };
  return w.NativeBridge ?? null;
}

export function isAndroidNativeEnv(): boolean {
  const nb = getNativeBridge();
  if (nb) return true;
  if (typeof __SPOOLPILOT_TARGET__ !== "undefined" && __SPOOLPILOT_TARGET__ === "android") {
    return true;
  }
  return typeof location !== "undefined" && location.protocol === "file:";
}

function cleanHttpBase(raw: string): string {
  const s = String(raw || "").trim().replace(/\/+$/, "");
  if (!s) return "";
  if (/^https?:\/\//i.test(s)) return s;
  return "";
}

/**
 * Parses SpoolPilot QR pairing payloads across all supported formats:
 *  - `spoolpilot://pair?lan=http%3A%2F%2F192.168.1.50%3A8090&ts=http%3A%2F%2F100.64.0.2%3A8090&t=TOKEN`
 *  - `bambuspool://pair?lan=...&ts=...&t=...`
 *  - `http://192.168.1.50:8090/pair?lan=...&ts=...&t=TOKEN`
 *  - `http://192.168.1.50:8090/pair?token=TOKEN`
 *  - JSON `{ lan_url, tailscale_url, token }` / `{ pcBaseUrl, tailscaleUrl, pairToken }`
 */
export function parseQrPairingUri(rawInput: string): ParsedQrPairing | null {
  const raw = String(rawInput || "").trim();
  if (!raw) return null;

  // 1. JSON payload support
  if (raw.startsWith("{")) {
    try {
      const obj = JSON.parse(raw) as Record<string, unknown>;
      const lanUrl = cleanHttpBase(String(obj.lan_url || obj.lan_base_url || obj.pcBaseUrl || obj.url || ""));
      const tailscaleUrl = cleanHttpBase(
        String(obj.tailscale_url || obj.remote_base_url || obj.tailscaleUrl || obj.ts || ""),
      );
      const token = String(obj.t || obj.token || obj.pairToken || obj.pair_token || "").trim();
      if ((lanUrl || tailscaleUrl) && token) {
        return { lanUrl, tailscaleUrl, token };
      }
    } catch {
      // fall through
    }
  }

  // 2. URL / custom scheme URI support
  try {
    const parsed = new URL(raw);
    const token = (
      parsed.searchParams.get("t") ||
      parsed.searchParams.get("token") ||
      parsed.searchParams.get("pair_token") ||
      ""
    ).trim();
    const paramLan = cleanHttpBase(parsed.searchParams.get("lan") || parsed.searchParams.get("lan_url") || "");
    const paramTs = cleanHttpBase(
      parsed.searchParams.get("ts") ||
        parsed.searchParams.get("tailscale") ||
        parsed.searchParams.get("tailscale_url") ||
        "",
    );
    const originFallback =
      parsed.protocol === "http:" || parsed.protocol === "https:" ? cleanHttpBase(`${parsed.protocol}//${parsed.host}`) : "";

    const lanUrl = paramLan || originFallback;
    const tailscaleUrl = paramTs && paramTs !== lanUrl ? paramTs : "";
    if ((lanUrl || tailscaleUrl) && token) {
      return { lanUrl, tailscaleUrl, token };
    }
  } catch {
    // ignore malformed URL
  }

  return null;
}

function extractBearerToken(headers: Record<string, string>): string {
  for (const [k, v] of Object.entries(headers)) {
    if (k.toLowerCase() === "authorization") {
      const s = String(v || "").trim();
      if (s.toLowerCase().startsWith("bearer ")) {
        return s.slice(7).trim();
      }
      return s;
    }
  }
  return "";
}

export function nativeHttpRequestAsync(
  method: string,
  url: string,
  headers: Record<string, string> = {},
  body = "",
  timeoutMs = 20000,
): Promise<{ status: number; body: string; error?: string }> {
  const nb = getNativeBridge();
  if (!nb || typeof nb.httpRequestAsync !== "function") {
    return Promise.reject(new Error("NativeBridge.httpRequestAsync unavailable"));
  }
  const reqId = `sp_req_${Date.now()}_${++httpSeq}`;
  const bearerToken = extractBearerToken(headers);

  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      pendingHttp.delete(reqId);
      resolve({ status: 0, body: "", error: "Native HTTP request timeout" });
    }, timeoutMs);
    pendingHttp.set(reqId, { resolve, timer });
    try {
      // Exact MainActivity.java signature:
      // httpRequestAsync(String cbId, String method, String urlStr, String bodyJson, String bearerToken)
      nb.httpRequestAsync!(reqId, method.toUpperCase(), url, body || "", bearerToken);
    } catch (err) {
      clearTimeout(timer);
      pendingHttp.delete(reqId);
      resolve({ status: 0, body: "", error: String(err) });
    }
  });
}

export function mapLegacyTabName(raw: string): TabId {
  const s = String(raw || "").trim().toLowerCase();
  if (s === "spools" || s === "drying" || s === "shopping" || s === "filament") return "spools";
  if (s === "history" || s === "prints" || s === "analytics" || s === "maintenance" || s === "service") {
    return "history";
  }
  if (s === "gcode" || s === "studio" || s === "gcode_studio") return "gcode";
  if (s === "settings" || s === "pair" || s === "more") return "settings";
  return "dashboard";
}

export function registerAndroidBridgeCallbacks(): void {
  if (bridgeRegistered) return;
  bridgeRegistered = true;

  const w = globalThis as unknown as Record<string, unknown>;

  // 1. Native HTTP async callback
  // Real MainActivity.java invokes 2 args: __onNativeHttpAsync(cbId, '{"ok":true,"status":200,"body":"..."}')
  // Legacy / mock tests may invoke 4 args: __onNativeHttpAsync(reqId, status, body, err)
  w.__onNativeHttpAsync = (
    reqId: string,
    second: number | string,
    third?: string,
    fourth?: string,
  ) => {
    const entry = pendingHttp.get(String(reqId));
    if (!entry) return;
    clearTimeout(entry.timer);
    pendingHttp.delete(String(reqId));

    if (typeof second === "string" && third === undefined) {
      try {
        const parsed = JSON.parse(second) as {
          ok?: boolean;
          status?: number;
          body?: string;
          error?: string;
        };
        entry.resolve({
          status: Number(parsed.status || 0),
          body: typeof parsed.body === "string" ? parsed.body : "",
          error: parsed.error ? String(parsed.error) : parsed.ok === false ? "Native HTTP error" : undefined,
        });
        return;
      } catch {
        entry.resolve({
          status: 0,
          body: "",
          error: "Malformed native HTTP response",
        });
        return;
      }
    }

    entry.resolve({
      status: Number(second || 0),
      body: typeof third === "string" ? third : "",
      error: fourth ? String(fourth) : undefined,
    });
  };

  // 2. MQTT callbacks
  // Accept both legacy onNativeMqttMessage(rawJson) and the serial-scoped (topic, payload).
  w.onNativeMqttMessage = (first: string, second?: string, receivedMs?: number) => {
    if (second === undefined) {
      enqueueOrDispatch({ type: "mqtt_message", topic: "", payload: String(first || "") });
    } else {
      enqueueOrDispatch({ type: "mqtt_message", topic: String(first || ""), payload: String(second || ""), receivedMs });
    }
  };
  w.onNativeMqttStatus = (connected: boolean | string, detail?: string) => {
    const low = String(connected).toLowerCase();
    const isConn = connected === true || low === "connected" || low === "true" || low === "online";
    enqueueOrDispatch({ type: "mqtt_status", connected: isConn, detail: String(detail || connected || ""),
      ...(low === "broker_connected" ? { waiting: true } : {}) });
  };
  w.onNativeCloudAuthFailed = (reason?: string) => {
    enqueueOrDispatch({ type: "cloud_auth_failed", reason: String(reason || "auth_failed") });
  };

  // 3. QR & Spool scanner callbacks
  w.onNativeQrScanned = (raw: string) => {
    enqueueOrDispatch({ type: "qr_scanned", raw: String(raw || "") });
  };
  w.onNativeSpoolScanned = (raw: string | number) => {
    enqueueOrDispatch({ type: "spool_scanned", raw: String(raw ?? "") });
  };
  w.openQrScannerModal = (purpose?: string) => {
    enqueueOrDispatch({ type: "open_qr_scanner", spool: purpose === "spool" });
  };

  // 4. Widget tab intents, Android back button & lifecycle persist
  w.mobTab = (tab: string) => {
    enqueueOrDispatch({ type: "mob_tab", tab: String(tab || "dashboard") });
  };
  w.flushPersistNow = () => {
    enqueueOrDispatch({ type: "flush_persist" });
  };
  w.handleAndroidBack = (): boolean => {
    if (activeHandlers) {
      return activeHandlers.onAndroidBack();
    }
    return false;
  };

  // 5. Backup SAF, OTA progress, lock-screen bar, Wi-Fi auto-sync, legacy safe no-ops
  w.onNativeExportResult = (ok: boolean, detail?: string) => {
    enqueueOrDispatch({ type: "export_result", ok: Boolean(ok), detail: String(detail || "") });
  };
  w.onNativeBackupRestored = (json: string) => {
    enqueueOrDispatch({ type: "backup_restored", json: String(json || "") });
  };
  w.onNativeUpdateProgress = (first: number | string, second?: number | string, third?: string) => {
    if (typeof first === "string") {
      // Real MainActivity.java: onNativeUpdateProgress(stage, pct, msg)
      enqueueOrDispatch({
        type: "update_progress",
        pct: Number(second || 0),
        status: String(third || first || ""),
      });
    } else {
      enqueueOrDispatch({
        type: "update_progress",
        pct: Number(first || 0),
        status: String(second || ""),
      });
    }
  };
  w.onNativeLockBarStatus = (active: boolean) => {
    enqueueOrDispatch({ type: "lock_bar_status", active: Boolean(active) });
  };
  w.onNativeWifiAutoSync = (ssid?: string) => {
    enqueueOrDispatch({ type: "wifi_auto_sync", ssid: String(ssid || "") });
  };
  w.onNativeAccessCodeRefreshed = (first?: string, second?: string) => {
    if (second !== undefined) {
      enqueueOrDispatch({
        type: "access_code_refreshed",
        serial: String(first || ""),
        code: String(second || ""),
      });
    } else {
      enqueueOrDispatch({ type: "access_code_refreshed", code: String(first || "") });
    }
  };
  w.onNativeSharedUrl = (url?: string) => {
    enqueueOrDispatch({ type: "shared_url", url: String(url || "") });
  };
  w.onNativeLabelPhoto = () => {
    // Removed in v10.0 (AI label scanner retired) — registered safely as no-op to avoid ReferenceError.
  };
}

export function attachAndroidBridgeHandler(handlers: AndroidBridgeHandlers): () => void {
  activeHandlers = handlers;
  // Drain buffered early events in exact FIFO order
  while (earlyQueue.length > 0) {
    const ev = earlyQueue.shift();
    if (ev) {
      try {
        handlers.onEvent(ev);
      } catch (err) {
        console.error("[SpoolPilot Bridge] flush error:", err);
      }
    }
  }
  return () => {
    if (activeHandlers === handlers) {
      activeHandlers = null;
    }
  };
}

/** Test-only helper to reset bridge state cleanly between unit tests */
export function __resetAndroidBridgeForTest(): void {
  earlyQueue.length = 0;
  pendingHttp.forEach((v) => clearTimeout(v.timer));
  pendingHttp.clear();
  activeHandlers = null;
  bridgeRegistered = false;
}
