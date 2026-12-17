/**
 * Unified Transport Layer:
 *  - PC Local (`pc_local`): same-origin FastAPI (`fetch` + WebSocket `/ws`)
 *  - Android Paired (`android_paired`): PC LAN / Tailscale base URL + `Authorization: Bearer <token>`
 *    with automatic LAN -> Tailscale fallback using `NativeBridge.httpRequestAsync` when available
 *  - Android Standalone (`android_standalone`): localStorage / NativeBridge state + `pending_ops` queue
 *    + automatic lossless v9 -> v10 state migration.
 */
import type { PendingMobileOp, TransportMode } from "../types/domain";
import { needsCurrentHost, parseQueue, verifySyncReply, type SyncAck, type SyncReceipt } from "../standalone/sync";
import { translate } from "../i18n";
import { getNativeBridge, isAndroidNativeEnv, nativeHttpRequestAsync } from "./androidBridge";

const PAIRING_STORAGE_KEY = "spoolpilot_v10_pairing";
const SNAPSHOT_STORAGE_KEY = "spoolpilot_v10_snapshot";
const PENDING_OPS_KEY = "spoolpilot_v10_pending_ops";

export type AndroidConnectionMode = "auto" | "remote_client" | "standalone";

export interface PairingConfig {
  pcBaseUrl: string;
  tailscaleUrl?: string;
  pairToken: string;
  connectionMode?: AndroidConnectionMode;
}

function normalizeAndroidConnMode(raw: unknown): AndroidConnectionMode {
  const s = String(raw || "")
    .trim()
    .toLowerCase();
  if (s === "remote_client" || s === "standalone") return s;
  return "auto";
}

function cleanBaseUrl(raw: unknown): string {
  return String(raw || "").trim().replace(/\/+$/, "");
}

function parseJsonObjectSafe(raw: string | null | undefined): Record<string, unknown> | null {
  if (!raw || !raw.trim().startsWith("{")) return null;
  try {
    const obj = JSON.parse(raw) as unknown;
    if (obj && typeof obj === "object" && !Array.isArray(obj)) {
      return obj as Record<string, unknown>;
    }
  } catch {
    // ignore malformed JSON
  }
  return null;
}

function tryReadNativeStateObject(): Record<string, unknown> | null {
  try {
    const nb = getNativeBridge();
    if (nb && typeof nb.loadState === "function") {
      return parseJsonObjectSafe(nb.loadState());
    }
  } catch {
    // ignore malformed native state
  }
  return null;
}

function tryReadLegacyBsMobObject(): Record<string, unknown> | null {
  try {
    return parseJsonObjectSafe(localStorage.getItem("bs_mob"));
  } catch {
    return null;
  }
}

function extractPairingFromStateObj(obj: Record<string, unknown> | null): PairingConfig | null {
  if (!obj) return null;
  const lanUrl = cleanBaseUrl(obj.lan_base_url || obj.pc_base_url || obj.lan_url);
  const tsUrl = cleanBaseUrl(obj.remote_base_url || obj.tailscale_url || obj.remote_url);
  const tok = String(
    obj.pc_pair_token || obj.mobile_pair_token || obj.pair_token || "",
  ).trim();
  const mode = normalizeAndroidConnMode(obj.connection_mode || obj.android_conn_mode);
  if (lanUrl || tsUrl) {
    return {
      pcBaseUrl: lanUrl || tsUrl,
      tailscaleUrl: lanUrl && tsUrl && tsUrl !== lanUrl ? tsUrl : "",
      pairToken: tok,
      connectionMode: mode,
    };
  }
  return null;
}

export function loadPairingConfig(): PairingConfig {
  try {
    let raw: string | null = null;
    try { raw = localStorage.getItem(PAIRING_STORAGE_KEY); } catch { /* Use native pairing. */ }
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<PairingConfig>;
      const pcBaseUrl = cleanBaseUrl(parsed.pcBaseUrl);
      const tailscaleUrl = cleanBaseUrl(parsed.tailscaleUrl);
      const pairToken = String(parsed.pairToken || "").trim();
      const connectionMode = normalizeAndroidConnMode(parsed.connectionMode);
      if (pcBaseUrl || tailscaleUrl || parsed.connectionMode) {
        return { pcBaseUrl, tailscaleUrl, pairToken, connectionMode };
      }
    }

    // 1. Migrate legacy v9 pairing keys stored inside NativeBridge.loadState() JSON
    const fromNative = extractPairingFromStateObj(tryReadNativeStateObject());
    if (fromNative) {
      savePairingConfig(fromNative);
      return fromNative;
    }

    // 2. Migrate legacy v9 pairing keys stored in localStorage("bs_mob")
    const fromBsMob = extractPairingFromStateObj(tryReadLegacyBsMobObject());
    if (fromBsMob) {
      savePairingConfig(fromBsMob);
      return fromBsMob;
    }

    // 3. Migrate legacy individual localStorage keys seamlessly if present
    const legUrl = cleanBaseUrl(
      localStorage.getItem("sp_pc_url") || localStorage.getItem("mob_pc_url") || "",
    );
    const legTs = cleanBaseUrl(
      localStorage.getItem("sp_ts_url") || localStorage.getItem("mob_remote_url") || "",
    );
    const legTok = (
      localStorage.getItem("sp_pair_token") ||
      localStorage.getItem("mob_pair_token") ||
      ""
    ).trim();
    if (legUrl || legTs) {
      const migrated: PairingConfig = {
        pcBaseUrl: legUrl || legTs,
        tailscaleUrl: legUrl && legTs && legTs !== legUrl ? legTs : "",
        pairToken: legTok,
        connectionMode: "auto",
      };
      savePairingConfig(migrated);
      return migrated;
    }
  } catch {
    // ignore storage errors
  }
  return { pcBaseUrl: "", tailscaleUrl: "", pairToken: "", connectionMode: "auto" };
}

export function savePairingConfig(cfg: PairingConfig): void {
  const clean: PairingConfig = {
    pcBaseUrl: cleanBaseUrl(cfg.pcBaseUrl),
    tailscaleUrl: cleanBaseUrl(cfg.tailscaleUrl),
    pairToken: String(cfg.pairToken || "").trim(),
    connectionMode: normalizeAndroidConnMode(cfg.connectionMode),
  };
  try {
    localStorage.setItem(PAIRING_STORAGE_KEY, JSON.stringify(clean));
  } catch {
    // ignore
  }
}

export function requirePendingOps(): PendingMobileOp[] {
  const nb = getNativeBridge();
  // An empty string is the native sentinel for a pre-migration installation.
  const native = nb?.loadPendingOps ? nb.loadPendingOps() : "";
  if (typeof native !== "string") throw new Error("INVALID_OFFLINE_QUEUE");
  return parseQueue(native === "" ? localStorage.getItem(PENDING_OPS_KEY) : native);
}

export function queueUnreadable(): boolean {
  try {
    requirePendingOps();
    return false;
  } catch { return true; }
}

// For rendering only. Any read used to replace, sync or modify data must fail closed.
export function loadPendingOps(): PendingMobileOp[] {
  try { return requirePendingOps(); } catch { return []; }
}

export function savePendingOps(ops: PendingMobileOp[]): void {
  requirePendingOps();
  const json = JSON.stringify(ops);
  parseQueue(json);
  const nb = getNativeBridge();
  if (nb?.savePendingOps && nb.loadPendingOps) {
    if (!nb.savePendingOps(json)) throw new Error("Offline sync storage unavailable");
    // Prevent previously acknowledged legacy operations from reappearing on migration.
    try { localStorage.removeItem(PENDING_OPS_KEY); } catch { /* Native is authoritative. */ }
    return;
  }
  localStorage.setItem(PENDING_OPS_KEY, json);
}

// Local IDs must stay negative and unique across rapid adds, imports and restarts.
export function temporaryIdAllocator(items: { id: number }[]) {
  const reserved = new Set(items.map(item => item.id));
  for (const op of loadPendingOps()) {
    const id = op.payload?.client_temp_id;
    if (typeof id === "number") reserved.add(id);
    if (Array.isArray(op.payload?.stock_temp_ids)) {
      for (const sid of op.payload.stock_temp_ids) reserved.add(sid);
    }
  }
  let next = -Math.max(1, Date.now());
  return () => {
    while (reserved.has(next)) next--;
    return next--;
  };
}

export function newPendingOp(kind: string, payload: Record<string, unknown>): PendingMobileOp {
  return {
    id: `op_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    kind,
    ts: new Date().toISOString(),
    payload,
  };
}

export function enqueuePendingOp(kind: string, payload: Record<string, unknown>): PendingMobileOp {
  const op = newPendingOp(kind, payload);
  const ops = requirePendingOps();
  ops.push(op);
  savePendingOps(ops);
  return op;
}

export function saveLocalSnapshot(data: unknown, synchronous = false): boolean {
  let json: string;
  try {
    json = JSON.stringify({ ...(data as object), snapshot_saved_ms: Date.now() });
  } catch { return false; }
  let saved = false;
  try {
    localStorage.setItem(SNAPSHOT_STORAGE_KEY, json);
    saved = true;
  } catch { /* The full print history can exceed WebView's localStorage quota. */ }
  try {
    const nb = getNativeBridge();
    // If native storage is the only copy, wait for the write result.
    if ((!saved || synchronous) && nb?.saveState) return nb.saveState(json) !== false || saved;
    if (nb?.saveStateAsync) nb.saveStateAsync(json);
    else if (nb?.saveState) return nb.saveState(json) !== false || saved;
    else return saved;
    return true;
  } catch { return saved; }
}

function readWebSnapshot() {
  try {
    return parseJsonObjectSafe(localStorage.getItem(SNAPSHOT_STORAGE_KEY));
  } catch { return null; }
}

function scoreSnapshotRichness(obj: Record<string, unknown> | null): number {
  if (!obj) return -1;
  let score = 0;
  const cloud = (obj.cloud || obj.cloudSession) as Record<string, unknown> | undefined;
  if (cloud && String(cloud.token || "").trim()) score += 50;
  if (cloud && (cloud.authenticated || cloud.email || cloud.uid)) score += 20;
  if (String(obj.lan_base_url || obj.remote_base_url || "").trim()) score += 40;
  if (String(obj.pc_pair_token || "").trim()) score += 25;
  if (Array.isArray(obj.spools) && obj.spools.length > 0) score += 30 + Math.min(20, obj.spools.length);
  if (Array.isArray(obj.prints) && obj.prints.length > 0) score += 20 + Math.min(20, obj.prints.length);
  if (obj.printer || obj.printer_config) score += 10;
  return score;
}

export function loadLocalSnapshot<T>(): T | null {
  try {
    const candidates: Array<Record<string, unknown> | null> = [
      tryReadNativeStateObject(),
      readWebSnapshot(),
      tryReadLegacyBsMobObject(),
    ];
    // After migration, a smaller inventory or signed-out account is intentional.
    // Compare the two current stores only, never backfill from a stale v9 login.
    const current = candidates.slice(0, 2).reverse().filter(c => typeof c?.snapshot_saved_ms === "number");
    if (current.length) {
      return current.sort((a, b) => Number(b?.snapshot_saved_ms) - Number(a?.snapshot_saved_ms))[0] as T;
    }
    let best: Record<string, unknown> | null = null;
    let bestScore = -1;
    for (const c of candidates) {
      const sc = scoreSnapshotRichness(c);
      if (sc > bestScore) {
        best = c;
        bestScore = sc;
      }
    }
    if (best) {
      // Backfill any missing cloud credentials or pairing keys from secondary legacy sources (e.g. bs_mob)
      for (const other of candidates) {
        if (!other || other === best) continue;
        if (!best.lan_base_url && other.lan_base_url) best.lan_base_url = other.lan_base_url;
        if (!best.remote_base_url && other.remote_base_url) best.remote_base_url = other.remote_base_url;
        if (!best.pc_pair_token && other.pc_pair_token) best.pc_pair_token = other.pc_pair_token;
        const bestCloud = (best.cloud || best.cloudSession) as Record<string, unknown> | undefined;
        const otherCloud = (other.cloud || other.cloudSession) as Record<string, unknown> | undefined;
        if (otherCloud && String(otherCloud.token || "").trim() && !(bestCloud && String(bestCloud.token || "").trim())) {
          best.cloud = { ...(bestCloud || {}), ...otherCloud };
          best.cloudSession = { ...(bestCloud || {}), ...otherCloud };
        }
      }
      return best as T;
    }
  } catch {
    // ignore
  }
  return null;
}

export class ApiClient {
  private flushRequest?: Promise<{ applied: number; remaining: number }>;
  private receipt: SyncReceipt | null = null;

  public getSyncReceipt(): SyncReceipt | null {
    return this.receipt;
  }

  private pairing: PairingConfig;
  private isAndroid: boolean;
  private pcReachable: boolean;
  private routeSequence = 0;
  private lastReply = 0;
  private readonly routeListeners = new Set<() => void>();
  public readonly subscribeRoute = (listener: () => void) => {
    this.routeListeners.add(listener);
    return () => { this.routeListeners.delete(listener); };
  };
  public readonly routeSnapshot = () => this.getActiveAndroidRoute();
  private reportRoute(seq: number, pairing: PairingConfig, base?: string): void {
    // A delayed timeout on an old network must not mask a newer successful poll.
    if (pairing !== this.pairing || seq < this.lastReply) return;
    if (base) {
      this.lastReply = seq;
      this.activeAndroidBase = base;
    }
    this.setPcReachable(Boolean(base));
  }
  private activeAndroidBase: string;
  private desktopRemoteToken: string;

  constructor() {
    this.isAndroid = isAndroidNativeEnv();
    this.pairing = loadPairingConfig();
    this.pcReachable = !this.isAndroid;
    this.activeAndroidBase = this.pairing.pcBaseUrl || this.pairing.tailscaleUrl || "";
    this.desktopRemoteToken = "";
  }

  public setDesktopRemoteToken(token: string): void {
    this.desktopRemoteToken = String(token || "").trim();
  }

  public getDesktopRemoteToken(): string {
    return this.desktopRemoteToken;
  }

  public reloadPairingFromStorage(): PairingConfig {
    this.pairing = loadPairingConfig();
    this.activeAndroidBase = this.pairing.pcBaseUrl || this.pairing.tailscaleUrl || "";
    return { ...this.pairing };
  }

  public getPairing(): PairingConfig {
    return { ...this.pairing };
  }

  public setPairing(cfg: PairingConfig): void {
    const pcBaseUrl = cleanBaseUrl(cfg.pcBaseUrl);
    const tailscaleUrl = cleanBaseUrl(cfg.tailscaleUrl);
    const mode = cfg.connectionMode ?? this.pairing.connectionMode ?? "auto";
    this.pairing = {
      pcBaseUrl,
      tailscaleUrl: tailscaleUrl && tailscaleUrl !== pcBaseUrl ? tailscaleUrl : "",
      pairToken: String(cfg.pairToken || "").trim(),
      connectionMode: mode,
    };
    this.activeAndroidBase = this.pairing.pcBaseUrl || this.pairing.tailscaleUrl || "";
    savePairingConfig(this.pairing);
  }

  public getConnectionMode(): AndroidConnectionMode {
    return this.pairing.connectionMode || "auto";
  }

  public setConnectionMode(mode: AndroidConnectionMode): PairingConfig {
    this.pairing = {
      ...this.pairing,
      connectionMode: mode,
    };
    if (mode === "standalone") {
      this.pcReachable = false;
    }
    savePairingConfig(this.pairing);
    return { ...this.pairing };
  }

  public setPcReachable(ok: boolean): void {
    this.pcReachable = ok;
    for (const listener of this.routeListeners) listener();
  }

  public getMode(): TransportMode {
    if (!this.isAndroid) return "pc_local";
    if (this.pairing.connectionMode === "standalone") return "android_standalone";
    if (this.hasPcBaseUrl() && this.pcReachable) return "android_paired";
    return "android_standalone";
  }

  public isAndroidEnv(): boolean {
    return this.isAndroid;
  }

  public hasPcBaseUrl(): boolean {
    if (!this.isAndroid) return true;
    if (this.pairing.connectionMode === "standalone") return false;
    return Boolean(this.pairing.pcBaseUrl || this.pairing.tailscaleUrl);
  }

  public getActiveAndroidBase(): string {
    return this.activeAndroidBase;
  }

  public getActiveAndroidRoute(): "lan" | "tailscale" | "offline" {
    if (!this.isAndroid || !this.pcReachable || this.pairing.connectionMode === "standalone") {
      return "offline";
    }
    const base = cleanBaseUrl(this.activeAndroidBase);
    if (!base) return "offline";
    if (this.pairing.tailscaleUrl && base === cleanBaseUrl(this.pairing.tailscaleUrl)) {
      return "tailscale";
    }
    if (base.includes(".ts.net") || /^https?:\/\/100\./.test(base)) {
      return "tailscale";
    }
    return "lan";
  }

  public getCandidateBases(): string[] {
    if (!this.isAndroid) return [""];
    const list: string[] = [];
    const pushUnique = (u: string) => {
      const c = cleanBaseUrl(u);
      if (c && !list.includes(c)) list.push(c);
    };
    pushUnique(this.activeAndroidBase);
    pushUnique(this.pairing.pcBaseUrl);
    pushUnique(this.pairing.tailscaleUrl || "");
    return list;
  }

  public resolveUrl(path: string, baseOverride?: string): string {
    if (path.startsWith("http://") || path.startsWith("https://")) return path;
    if (!this.isAndroid) return path;
    const base = cleanBaseUrl(baseOverride ?? (this.activeAndroidBase || this.pairing.pcBaseUrl || this.pairing.tailscaleUrl));
    if (!base) throw new Error("PC_NOT_PAIRED");
    return `${base}${path.startsWith("/") ? path : "/" + path}`;
  }

  private async executeHttpOnce<T>(
    url: string,
    method: string,
    headers: Record<string, string>,
    bodyStr: string,
    hasBody: boolean,
    timeoutMs: number,
  ): Promise<T> {
    const nb = getNativeBridge();
    if (this.isAndroid && nb && typeof nb.httpRequestAsync === "function") {
      const res = await nativeHttpRequestAsync(method, url, headers, bodyStr, timeoutMs);
      if (res.error || res.status === 0) {
        throw new Error(res.error || "Network error");
      }
      if (res.status >= 400) {
        let detail = `HTTP ${res.status}`;
        try {
          const j = JSON.parse(res.body) as { detail?: unknown };
          if (typeof j.detail === "string" && j.detail) detail = j.detail;
          else if (Array.isArray(j.detail)) detail = "Check the form fields.";
        } catch {
          // ignore
        }
        const httpErr = new Error(detail) as Error & { status?: number };
        httpErr.status = res.status;
        throw httpErr;
      }
      if (!res.body.trim()) return {} as T;
      return JSON.parse(res.body) as T;
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const resp = await fetch(url, {
        method,
        headers,
        body: hasBody ? bodyStr : undefined,
        signal: controller.signal,
      });
      if (!resp.ok) {
        let detail = `HTTP ${resp.status}`;
        try {
          const j = (await resp.json()) as { detail?: unknown };
          if (typeof j.detail === "string" && j.detail) detail = j.detail;
          else if (Array.isArray(j.detail)) detail = "Check the form fields.";
        } catch {
          // ignore
        }
        const httpErr = new Error(detail) as Error & { status?: number };
        httpErr.status = resp.status;
        throw httpErr;
      }
      const text = await resp.text();
      if (!text.trim()) return {} as T;
      return JSON.parse(text) as T;
    } finally {
      clearTimeout(timer);
    }
  }

  /** Direct absolute URL request (used by 1-scan QR pair-claim and server probe). */
  public async requestAbsolute<T>(
    absoluteUrl: string,
    opts?: {
      method?: string;
      body?: unknown;
      bearerToken?: string;
      timeoutMs?: number;
    },
  ): Promise<T> {
    const method = (opts?.method || "GET").toUpperCase();
    const headers: Record<string, string> = { Accept: "application/json" };
    if (opts?.bearerToken) {
      headers.Authorization = `Bearer ${opts.bearerToken}`;
    }
    let bodyStr = "";
    const hasBody = opts?.body !== undefined;
    if (hasBody) {
      headers["Content-Type"] = "application/json";
      bodyStr = JSON.stringify(opts.body);
    }
    return this.executeHttpOnce<T>(absoluteUrl, method, headers, bodyStr, hasBody, opts?.timeoutMs ?? 12000);
  }

  public async request<T>(
    path: string,
    opts?: {
      method?: string;
      body?: unknown;
      headers?: Record<string, string>;
      timeoutMs?: number;
    },
  ): Promise<T> {
    const method = (opts?.method || "GET").toUpperCase();
    const headers: Record<string, string> = {
      Accept: "application/json",
      ...(opts?.headers || {}),
    };
    if (this.pairing.pairToken && this.isAndroid) {
      headers.Authorization = `Bearer ${this.pairing.pairToken}`;
    } else if (!this.isAndroid && this.desktopRemoteToken && !headers.Authorization) {
      headers.Authorization = `Bearer ${this.desktopRemoteToken}`;
    }

    let bodyStr = "";
    const hasBody = opts?.body !== undefined;
    if (hasBody) {
      headers["Content-Type"] = "application/json";
      bodyStr = JSON.stringify(opts.body);
    }
    const timeoutMs = opts?.timeoutMs ?? 15000;

    // Absolute URL or PC local: single request
    if (!this.isAndroid || path.startsWith("http://") || path.startsWith("https://")) {
      const url = this.resolveUrl(path);
      try {
        const data = await this.executeHttpOnce<T>(url, method, headers, bodyStr, hasBody, timeoutMs);
        this.pcReachable = true;
        return data;
      } catch (err) {
        if (this.isAndroid) this.pcReachable = false;
        throw err;
      }
    }

    // Android forced standalone mode never probes PC server
    if (this.pairing.connectionMode === "standalone") {
      this.pcReachable = false;
      throw new Error("ANDROID_STANDALONE_FORCED");
    }

    // Android paired / remote_client: try primary base (LAN) first, then seamlessly fallback to Tailscale if configured!
    const candidates = this.getCandidateBases();
    if (candidates.length === 0) {
      this.pcReachable = false;
      throw new Error("PC_NOT_PAIRED");
    }

    const seq = ++this.routeSequence;
    let lastErr: unknown = new Error("Network error");
    const checkHost = method !== "GET" && needsCurrentHost(path, opts?.body);
    const pairing = this.pairing;
    for (const base of candidates) {
      if (pairing !== this.pairing) throw new Error("SYNC_CONNECTION_CHANGED");
      const url = this.resolveUrl(path, base);
      try {
        if (checkHost) {
          // Check the actual destination, including a fallback over Tailscale, before writing.
          const health = await this.executeHttpOnce<{ mobile_sync_protocol?: number }>(
            this.resolveUrl("/api/health", base), "GET", { Accept: "application/json" }, "", false, Math.min(4500, timeoutMs),
          );
          if (pairing !== this.pairing) throw new Error("SYNC_CONNECTION_CHANGED");
          if (!Number.isSafeInteger(health?.mobile_sync_protocol) || (health?.mobile_sync_protocol ?? 0) < 2) {
            const lang = typeof document !== "undefined" && document.documentElement.lang === "pl" ? "pl" : "en";
            throw Object.assign(new Error(translate(lang, "sync.upgradeHost")), { status: 426 });
          }
        }
        const data = await this.executeHttpOnce<T>(url, method, headers, bodyStr, hasBody, timeoutMs);
        this.reportRoute(seq, pairing, base);
        return data;
      } catch (err) {
        lastErr = err;
        // Do NOT retry across bases if server actually responded with an application HTTP error (4xx/5xx)
        const status = (err as { status?: number })?.status;
        if (typeof status === "number" && status >= 400) {
          this.reportRoute(seq, pairing, base);
          throw err;
        }
      }
    }

    this.reportRoute(seq, pairing);
    if (lastErr instanceof Error && lastErr.message === "SYNC_CONNECTION_CHANGED") throw lastErr;
    const lang = typeof document !== "undefined" && document.documentElement.lang === "pl" ? "pl" : "en";
    throw new Error(translate(lang, "status.pc_lost") + ". " + translate(lang, "status.pc_retry"));
  }

  public flushPendingOpsToPc(): Promise<{ applied: number; remaining: number }> {
    // A user retry can overlap the 10-second poll. Only one request owns a batch.
    this.flushRequest ??= this.sendPendingOps().finally(() => { this.flushRequest = undefined; });
    return this.flushRequest;
  }

  private async sendPendingOps(): Promise<{ applied: number; remaining: number }> {
    if (!this.isAndroid || !this.hasPcBaseUrl()) {
      return { applied: 0, remaining: loadPendingOps().length };
    }
    const ops = requirePendingOps();
    if (ops.length === 0) return { applied: 0, remaining: 0 };
    if (ops.some(op => !op.id)) throw new Error("MISSING_OFFLINE_RECEIPT");
    // Once an add has left the phone its contents are immutable. If the response is
    // lost, a subsequent delivery must reference the original receipt on the PC.
    if (ops.some(o => o.kind === "shop_add" && !o.submitted)) {
      savePendingOps(ops.map(o => o.kind === "shop_add" ? { ...o, submitted: true } : o));
    }

    const pairing = this.pairing;
    const wireOps = ops.map((o) => ({
      ...(o.payload || {}),
      op_id: o.id,
      kind: o.kind,
      ts: o.ts,
    }));

    const res = await this.request<SyncAck>("/api/mobile/sync-ops", {
      method: "POST",
      body: { ops: wireOps },
    });

    if (pairing !== this.pairing) throw new Error("SYNC_CONNECTION_CHANGED");
    const { receipt, retryIds } = verifySyncReply(res, ops);
    const remap = (id: unknown) => {
      const resolved = typeof id === "number" && id < 0 ? res.id_map?.[String(id)] : undefined;
      return resolved && Number.isSafeInteger(resolved) && resolved > 0 ? resolved : id;
    };
    // Changes queued while the request was in flight belong to the next batch.
    const acknowledged = new Set(ops.filter((o) => !retryIds.has(o.id)).map((o) => o.id));
    const remaining = requirePendingOps().filter((o) => !acknowledged.has(o.id)).map((op) => {
      // A create in the acknowledged batch may have resolved a queued offline spool.
      const payload = { ...op.payload };
      if ("spool_id" in payload) payload.spool_id = remap(payload.spool_id);
      const shop = payload.shop_data;
      if (shop && typeof shop === "object" && "source_spool_id" in shop) {
        payload.shop_data = { ...shop, source_spool_id: remap(shop.source_spool_id) };
      }
      const print = payload.print_data;
      if (print && typeof print === "object" && "spool_id" in print) {
        payload.print_data = { ...print, spool_id: remap(print.spool_id) };
      }
      const slots = payload.slot_spool_map;
      if (slots && typeof slots === "object") {
        payload.slot_spool_map = Object.fromEntries(Object.entries(slots).map(([k, id]) => [k, remap(id)]));
      }
      return { ...op, payload };
    });
    savePendingOps(remaining);
    this.receipt = receipt;
    return { applied: Number(res.applied || 0), remaining: remaining.length };
  }
}

export const apiClient = new ApiClient();
