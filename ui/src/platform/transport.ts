/**
 * Unified Transport Layer:
 *  - PC Local (`pc_local`): same-origin FastAPI (`fetch` + WebSocket `/ws`)
 *  - Android Paired (`android_paired`): PC LAN / Tailscale base URL + `Authorization: Bearer <token>`
 *    using `NativeBridge.httpRequestAsync` when available (falls back to `fetch`)
 *  - Android Standalone (`android_standalone`): localStorage / NativeBridge state + `pending_ops` queue
 *    + direct Bambu Cloud API requests when PC is unreachable.
 */
import type { PendingMobileOp, TransportMode } from "../types/domain";
import { getNativeBridge, isAndroidNativeEnv, nativeHttpRequestAsync } from "./androidBridge";

const PAIRING_STORAGE_KEY = "spoolpilot_v10_pairing";
const SNAPSHOT_STORAGE_KEY = "spoolpilot_v10_snapshot";
const PENDING_OPS_KEY = "spoolpilot_v10_pending_ops";

export interface PairingConfig {
  pcBaseUrl: string;
  pairToken: string;
}

export function loadPairingConfig(): PairingConfig {
  try {
    const raw = localStorage.getItem(PAIRING_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<PairingConfig>;
      return {
        pcBaseUrl: String(parsed.pcBaseUrl || "").trim().replace(/\/+$/, ""),
        pairToken: String(parsed.pairToken || "").trim(),
      };
    }
    // Migrate legacy v9 localStorage keys seamlessly if present
    const legUrl = (localStorage.getItem("sp_pc_url") || localStorage.getItem("mob_pc_url") || "").trim().replace(/\/+$/, "");
    const legTok = (localStorage.getItem("sp_pair_token") || localStorage.getItem("mob_pair_token") || "").trim();
    if (legUrl) return { pcBaseUrl: legUrl, pairToken: legTok };
  } catch {
    // ignore storage errors
  }
  return { pcBaseUrl: "", pairToken: "" };
}

export function savePairingConfig(cfg: PairingConfig): void {
  const clean: PairingConfig = {
    pcBaseUrl: String(cfg.pcBaseUrl || "").trim().replace(/\/+$/, ""),
    pairToken: String(cfg.pairToken || "").trim(),
  };
  try {
    localStorage.setItem(PAIRING_STORAGE_KEY, JSON.stringify(clean));
  } catch {
    // ignore
  }
}

export function loadPendingOps(): PendingMobileOp[] {
  try {
    const raw = localStorage.getItem(PENDING_OPS_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? (arr as PendingMobileOp[]) : [];
  } catch {
    return [];
  }
}

export function savePendingOps(ops: PendingMobileOp[]): void {
  try {
    localStorage.setItem(PENDING_OPS_KEY, JSON.stringify(ops));
  } catch {
    // ignore
  }
}

export function enqueuePendingOp(kind: string, payload: Record<string, unknown>): PendingMobileOp {
  const op: PendingMobileOp = {
    id: `op_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    kind,
    ts: new Date().toISOString(),
    payload,
  };
  const ops = loadPendingOps();
  ops.push(op);
  savePendingOps(ops);
  return op;
}

export function saveLocalSnapshot(data: unknown): void {
  try {
    const json = JSON.stringify(data);
    localStorage.setItem(SNAPSHOT_STORAGE_KEY, json);
    const nb = getNativeBridge();
    if (nb && typeof nb.saveState === "function") {
      nb.saveState(json);
    }
  } catch {
    // ignore quota errors
  }
}

export function loadLocalSnapshot<T>(): T | null {
  try {
    const nb = getNativeBridge();
    if (nb && typeof nb.loadState === "function") {
      const nativeRaw = nb.loadState();
      if (nativeRaw && nativeRaw.trim().startsWith("{")) {
        return JSON.parse(nativeRaw) as T;
      }
    }
    const raw = localStorage.getItem(SNAPSHOT_STORAGE_KEY);
    if (raw) return JSON.parse(raw) as T;
  } catch {
    // ignore
  }
  return null;
}

export class ApiClient {
  private pairing: PairingConfig;
  private isAndroid: boolean;
  private pcReachable: boolean;

  constructor() {
    this.isAndroid = isAndroidNativeEnv();
    this.pairing = loadPairingConfig();
    this.pcReachable = !this.isAndroid;
  }

  public getPairing(): PairingConfig {
    return { ...this.pairing };
  }

  public setPairing(cfg: PairingConfig): void {
    this.pairing = {
      pcBaseUrl: cfg.pcBaseUrl.trim().replace(/\/+$/, ""),
      pairToken: cfg.pairToken.trim(),
    };
    savePairingConfig(this.pairing);
  }

  public setPcReachable(ok: boolean): void {
    this.pcReachable = ok;
  }

  public getMode(): TransportMode {
    if (!this.isAndroid) return "pc_local";
    if (this.pairing.pcBaseUrl && this.pcReachable) return "android_paired";
    return "android_standalone";
  }

  public isAndroidEnv(): boolean {
    return this.isAndroid;
  }

  public hasPcBaseUrl(): boolean {
    return !this.isAndroid || Boolean(this.pairing.pcBaseUrl);
  }

  public resolveUrl(path: string): string {
    if (path.startsWith("http://") || path.startsWith("https://")) return path;
    if (!this.isAndroid) return path;
    const base = this.pairing.pcBaseUrl;
    if (!base) throw new Error("PC_NOT_PAIRED");
    return `${base}${path.startsWith("/") ? path : "/" + path}`;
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
    const url = this.resolveUrl(path);
    const headers: Record<string, string> = {
      Accept: "application/json",
      ...(opts?.headers || {}),
    };
    if (this.pairing.pairToken && this.isAndroid) {
      headers.Authorization = `Bearer ${this.pairing.pairToken}`;
    }

    let bodyStr = "";
    if (opts?.body !== undefined) {
      headers["Content-Type"] = "application/json";
      bodyStr = JSON.stringify(opts.body);
    }

    const nb = getNativeBridge();
    if (this.isAndroid && nb && typeof nb.httpRequestAsync === "function") {
      const res = await nativeHttpRequestAsync(method, url, headers, bodyStr, opts?.timeoutMs ?? 15000);
      if (res.error || res.status === 0) {
        this.pcReachable = false;
        throw new Error(res.error || "Network error");
      }
      if (res.status >= 400) {
        let detail = `HTTP ${res.status}`;
        try {
          const j = JSON.parse(res.body) as { detail?: string };
          if (j.detail) detail = String(j.detail);
        } catch {
          // ignore
        }
        throw new Error(detail);
      }
      this.pcReachable = true;
      if (!res.body.trim()) return {} as T;
      return JSON.parse(res.body) as T;
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), opts?.timeoutMs ?? 15000);
    try {
      const resp = await fetch(url, {
        method,
        headers,
        body: opts?.body !== undefined ? bodyStr : undefined,
        signal: controller.signal,
      });
      if (!resp.ok) {
        let detail = `HTTP ${resp.status}`;
        try {
          const j = (await resp.json()) as { detail?: string };
          if (j.detail) detail = String(j.detail);
        } catch {
          // ignore
        }
        throw new Error(detail);
      }
      this.pcReachable = true;
      const text = await resp.text();
      if (!text.trim()) return {} as T;
      return JSON.parse(text) as T;
    } catch (err) {
      if (this.isAndroid) this.pcReachable = false;
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  public async flushPendingOpsToPc(): Promise<{ applied: number; remaining: number }> {
    if (!this.isAndroid || !this.pairing.pcBaseUrl) {
      return { applied: 0, remaining: loadPendingOps().length };
    }
    const ops = loadPendingOps();
    if (ops.length === 0) return { applied: 0, remaining: 0 };

    const res = await this.request<{
      applied?: number;
      failed_op_ids?: string[];
      unapplied_op_ids?: string[];
    }>("/api/mobile/sync-ops", {
      method: "POST",
      body: { ops },
    });

    const keepIds = new Set([...(res.failed_op_ids || []), ...(res.unapplied_op_ids || [])]);
    const remaining = ops.filter((o) => keepIds.has(o.id));
    savePendingOps(remaining);
    return { applied: Number(res.applied || 0), remaining: remaining.length };
  }
}

export const apiClient = new ApiClient();
