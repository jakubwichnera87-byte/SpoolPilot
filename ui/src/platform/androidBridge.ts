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
  saveState?: (json: string) => void;
  loadState?: () => string;
  httpRequestAsync?: (
    reqId: string,
    method: string,
    url: string,
    headersJson: string,
    body: string,
  ) => void;
  startMqtt?: (host: string, port: number, user: string, pass: string, serial: string) => void;
  stopMqtt?: () => void;
  publishMqtt?: (topic: string, payload: string) => boolean;
  startQrScanner?: () => void;
  exportBackupSaf?: (filename: string, content: string) => void;
  importBackupSaf?: () => void;
  speakTts?: (text: string, lang?: string) => void;
  updateWidgets?: (json: string) => void;
  showNotification?: (title: string, body: string, channel?: string) => void;
  openExternalUrl?: (url: string) => void;
  getAppVersion?: () => string;
  isNativeAndroid?: () => boolean;
}

export type BufferedNativeEvent =
  | { type: "mqtt_message"; topic: string; payload: string }
  | { type: "mqtt_status"; connected: boolean; detail: string }
  | { type: "cloud_auth_failed"; reason: string }
  | { type: "qr_scanned"; raw: string }
  | { type: "spool_scanned"; raw: string }
  | { type: "mob_tab"; tab: string }
  | { type: "flush_persist" }
  | { type: "export_result"; ok: boolean; detail: string }
  | { type: "backup_restored"; json: string }
  | { type: "update_progress"; pct: number; status: string }
  | { type: "lock_bar_status"; active: boolean }
  | { type: "wifi_auto_sync"; ssid: string }
  | { type: "access_code_refreshed"; code: string }
  | { type: "shared_url"; url: string };

export interface AndroidBridgeHandlers {
  onEvent: (ev: BufferedNativeEvent) => void;
  onAndroidBack: () => boolean;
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
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      pendingHttp.delete(reqId);
      resolve({ status: 0, body: "", error: "Native HTTP request timeout" });
    }, timeoutMs);
    pendingHttp.set(reqId, { resolve, timer });
    try {
      nb.httpRequestAsync!(reqId, method.toUpperCase(), url, JSON.stringify(headers), body);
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

  // 1. Native HTTP async callback (invoked by MainActivity.java)
  w.__onNativeHttpAsync = (reqId: string, status: number, body: string, err?: string) => {
    const entry = pendingHttp.get(String(reqId));
    if (!entry) return;
    clearTimeout(entry.timer);
    pendingHttp.delete(String(reqId));
    entry.resolve({
      status: Number(status || 0),
      body: typeof body === "string" ? body : "",
      error: err ? String(err) : undefined,
    });
  };

  // 2. MQTT callbacks
  w.onNativeMqttMessage = (topic: string, payload: string) => {
    enqueueOrDispatch({ type: "mqtt_message", topic: String(topic || ""), payload: String(payload || "") });
  };
  w.onNativeMqttStatus = (connected: boolean | string, detail?: string) => {
    const isConn = connected === true || String(connected).toLowerCase() === "connected" || String(connected) === "true";
    enqueueOrDispatch({ type: "mqtt_status", connected: isConn, detail: String(detail || connected || "") });
  };
  w.onNativeCloudAuthFailed = (reason?: string) => {
    enqueueOrDispatch({ type: "cloud_auth_failed", reason: String(reason || "auth_failed") });
  };

  // 3. QR & Spool scanner callbacks
  w.onNativeQrScanned = (raw: string) => {
    enqueueOrDispatch({ type: "qr_scanned", raw: String(raw || "") });
  };
  w.onNativeSpoolScanned = (raw: string) => {
    enqueueOrDispatch({ type: "spool_scanned", raw: String(raw || "") });
  };
  w.openQrScannerModal = () => {
    enqueueOrDispatch({ type: "mob_tab", tab: "settings" });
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
  w.onNativeUpdateProgress = (pct: number, status?: string) => {
    enqueueOrDispatch({ type: "update_progress", pct: Number(pct || 0), status: String(status || "") });
  };
  w.onNativeLockBarStatus = (active: boolean) => {
    enqueueOrDispatch({ type: "lock_bar_status", active: Boolean(active) });
  };
  w.onNativeWifiAutoSync = (ssid?: string) => {
    enqueueOrDispatch({ type: "wifi_auto_sync", ssid: String(ssid || "") });
  };
  w.onNativeAccessCodeRefreshed = (code?: string) => {
    enqueueOrDispatch({ type: "access_code_refreshed", code: String(code || "") });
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
