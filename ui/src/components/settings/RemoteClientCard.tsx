import React, { useEffect, useState } from "react";
import { Server, Wifi, Laptop, CheckCircle2, AlertTriangle, RefreshCw, Cloud, Radio } from "lucide-react";
import { localizeMessage } from "../../i18n/messages";
import { useAppStore } from "../../store/useAppStore";
import { apiClient, type AndroidConnectionMode } from "../../platform/transport";

interface ProbeResult {
  ok: boolean;
  url?: string;
  version?: string;
  pi_model?: string;
  raspberry_pi_model?: string | null;
  ram_pct?: number | null;
  memory?: { used_pct?: number } | null;
  db_ok?: boolean | null;
  db_quick_check?: string | null;
  error?: string;
  latency_ms?: number;
}

type PyWebViewRemoteApi = {
  test_remote_server?: (url: string, pairToken?: string) => Promise<ProbeResult> | ProbeResult;
  set_desktop_mode?: (
    mode: "local" | "remote",
    remoteUrl: string,
    tailscaleUrl: string,
    pairToken: string,
    restart?: boolean,
  ) => Promise<{ ok?: boolean; error?: string; restarting?: boolean }> | { ok?: boolean; error?: string; restarting?: boolean };
};

function getPyWebViewApi(): PyWebViewRemoteApi | null {
  const w = window as Window & { pywebview?: { api?: PyWebViewRemoteApi } };
  return w.pywebview?.api ?? null;
}

export const RemoteClientCard: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const language = useAppStore((s) => s.settings.language);
  const transportMode = useAppStore((s) => s.transportMode);
  const pairing = useAppStore((s) => s.pairing);
  const desktopRemoteInfo = useAppStore((s) => s.desktopRemoteInfo);
  const refreshDesktopRemoteInfo = useAppStore((s) => s.refreshDesktopRemoteInfo);
  const setAndroidConnectionMode = useAppStore((s) => s.setAndroidConnectionMode);
  const setPairingAndConnect = useAppStore((s) => s.setPairingAndConnect);
  const addToast = useAppStore((s) => s.addToast);

  const isAndroid = apiClient.isAndroidEnv();
  const isNativeDesktop = Boolean(desktopRemoteInfo?.supported);
  const isPcRemote = !isAndroid && desktopRemoteInfo?.mode === "remote";

  const [remoteUrl, setRemoteUrl] = useState(
    isAndroid ? pairing.pcBaseUrl || "" : desktopRemoteInfo?.remote_url || "",
  );
  const [tailscaleUrl, setTailscaleUrl] = useState(
    isAndroid ? pairing.tailscaleUrl || "" : desktopRemoteInfo?.tailscale_url || "",
  );
  const [pairToken, setPairToken] = useState(isAndroid ? pairing.pairToken || "" : "");
  const [testing, setTesting] = useState(false);
  const [applying, setApplying] = useState(false);
  const [probe, setProbe] = useState<ProbeResult | null>(null);

  useEffect(() => {
    if (isAndroid) {
      setRemoteUrl(pairing.pcBaseUrl || "");
      setTailscaleUrl(pairing.tailscaleUrl || "");
      setPairToken(pairing.pairToken || "");
    } else if (desktopRemoteInfo) {
      setRemoteUrl((prev) => prev || desktopRemoteInfo.remote_url || "");
      setTailscaleUrl((prev) => prev || desktopRemoteInfo.tailscale_url || "");
    }
  }, [isAndroid, pairing.pcBaseUrl, pairing.tailscaleUrl, pairing.pairToken, desktopRemoteInfo]);

  const handleTestServer = async () => {
    const target = (remoteUrl || tailscaleUrl).trim();
    if (!target) {
      setProbe({ ok: false, error: t("work.needURL") });
      return;
    }
    setTesting(true);
    setProbe(null);
    const t0 = Date.now();
    try {
      if (!isAndroid) {
        const pyApi = getPyWebViewApi();
        if (pyApi && typeof pyApi.test_remote_server === "function") {
          const res = await pyApi.test_remote_server(target, pairToken.trim());
          setProbe({ ...res, latency_ms: Date.now() - t0 });
          return;
        }
        const res = await apiClient.request<ProbeResult>("/api/desktop/test-remote", {
          method: "POST",
          body: { url: target, pair_token: pairToken.trim() },
          timeoutMs: 8000,
        });
        setProbe({ ...res, latency_ms: Date.now() - t0 });
        return;
      }

      // Android probe directly via NativeBridge / fetch
      const clean = target.replace(/\/+$/, "");
      const normUrl = /^https?:\/\//i.test(clean) ? clean : `http://${clean}`;
      const health = await apiClient.requestAbsolute<{ ok?: boolean; version?: string; pairing_required?: boolean }>(
        `${normUrl}/api/health`,
        { bearerToken: pairToken.trim() || undefined, timeoutMs: 5000 },
      );
      if (health?.pairing_required) throw new Error(t("pi.pair"));
      let piModel = "";
      let ramPct: number | null = null;
      let dbOk: boolean | null = null;
      try {
        const sys = await apiClient.requestAbsolute<{
          hardware?: { device_model?: string };
          memory?: { used_pct?: number };
          database?: { integrity_ok?: boolean };
        }>(`${normUrl}/api/system/info`, {
          bearerToken: pairToken.trim() || undefined,
          timeoutMs: 4000,
        });
        piModel = sys.hardware?.device_model || "";
        ramPct = typeof sys.memory?.used_pct === "number" ? sys.memory.used_pct : null;
        dbOk = typeof sys.database?.integrity_ok === "boolean" ? sys.database.integrity_ok : null;
      } catch {
        // system/info may require token or older server; health is enough
      }
      setProbe({
        ok: health?.ok === true,
        url: normUrl,
        version: health?.version || "",
        pi_model: piModel,
        ram_pct: ramPct,
        db_ok: dbOk,
        latency_ms: Date.now() - t0,
      });
    } catch (err) {
      setProbe({
        ok: false,
        url: target,
        error: err instanceof Error ? err.message : String(err),
        latency_ms: Date.now() - t0,
      });
    } finally {
      setTesting(false);
    }
  };

  const handlePcModeSwitch = async (nextMode: "local" | "remote") => {
    if (nextMode === "remote" && !remoteUrl.trim() && !tailscaleUrl.trim()) {
      addToast(t("set.remote_url_lan"), "error");
      return;
    }
    setApplying(true);
    try {
      const pyApi = getPyWebViewApi();
      if (pyApi && typeof pyApi.set_desktop_mode === "function") {
        const res = await pyApi.set_desktop_mode(
          nextMode,
          remoteUrl.trim(),
          tailscaleUrl.trim(),
          pairToken.trim(),
          true,
        );
        if (res && res.ok === false) {
          addToast(res.error || t("common.error"), "error");
          return;
        }
        addToast(t("set.remote_restarting"), "success");
        await refreshDesktopRemoteInfo();
        return;
      }
      // Browser fallback: save desktop_mode.json on local server so next SpoolPilot.exe launch uses it
      await apiClient.request("/api/desktop/mode", {
        method: "POST",
        body: {
          mode: nextMode,
          remote_url: remoteUrl.trim(),
          tailscale_url: tailscaleUrl.trim(),
          pair_token: pairToken.trim(),
        },
      });
      await refreshDesktopRemoteInfo();
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setApplying(false);
    }
  };

  const handleAndroidModeSelect = async (mode: AndroidConnectionMode) => {
    setApplying(true);
    try {
      if (mode !== "standalone" && (remoteUrl.trim() || tailscaleUrl.trim())) {
        await setPairingAndConnect({
          pcBaseUrl: remoteUrl.trim() || tailscaleUrl.trim(),
          tailscaleUrl: remoteUrl.trim() && tailscaleUrl.trim() ? tailscaleUrl.trim() : "",
          pairToken: pairToken.trim(),
          connectionMode: mode,
        });
      } else {
        await setAndroidConnectionMode(mode);
      }
    } finally {
      setApplying(false);
    }
  };

  const androidMode: AndroidConnectionMode = pairing.connectionMode || "auto";
  const androidRoute = apiClient.getActiveAndroidRoute();

  return (
    <section
      data-testid="remote-client-card"
      className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold text-sm flex items-center gap-2">
          <Server className="w-4 h-4 text-violet-400" />
          {t("set.remote_title")}
        </h2>
        {!isAndroid ? (
          <span
            data-testid="pc-remote-mode-badge"
            className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
              isPcRemote
                ? "bg-violet-500/15 text-violet-400 border border-violet-500/30"
                : "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30"
            }`}
          >
            {isPcRemote ? t("set.remote_mode_remote") : t("set.remote_mode_local")}
          </span>
        ) : (
          <span
            data-testid="android-route-badge"
            className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
              transportMode === "android_paired"
                ? "bg-violet-500/15 text-violet-400 border border-violet-500/30"
                : "bg-sky-500/15 text-sky-400 border border-sky-500/30"
            }`}
          >
            {t("set.remote_active_route")}:{" "}
            {androidRoute === "tailscale"
              ? "Tailscale"
              : androidRoute === "lan"
                ? "LAN"
                : "Cloud"}
          </span>
        )}
      </div>

      <p className="text-xs text-slate-500 dark:text-cockpit-muted">
        {isAndroid ? t("set.remote_desc_android") : t("set.remote_desc_pc")}
      </p>

      {/* Android 3-mode selector */}
      {isAndroid && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          {(
            [
              {
                id: "remote_client" as AndroidConnectionMode,
                label: t("set.remote_mode_android_remote"),
                icon: Server,
              },
              {
                id: "auto" as AndroidConnectionMode,
                label: t("set.remote_mode_android_auto"),
                icon: Radio,
              },
              {
                id: "standalone" as AndroidConnectionMode,
                label: t("set.remote_mode_android_standalone"),
                icon: Cloud,
              },
            ] as const
          ).map((opt) => {
            const Icon = opt.icon;
            const active = androidMode === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                data-testid={`android-mode-${opt.id}`}
                disabled={applying}
                onClick={() => void handleAndroidModeSelect(opt.id)}
                className={`flex items-center gap-2 px-3 py-2.5 rounded-xl text-xs font-semibold border transition-colors text-left ${
                  active
                    ? "bg-violet-500/15 text-violet-400 border-violet-500/40"
                    : "bg-slate-50 dark:bg-cockpit-card text-slate-600 dark:text-slate-300 border-slate-200 dark:border-cockpit-border hover:border-violet-500/40"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>
      )}

      {/* Remote server URL inputs (PC Thin-Client or Android Remote Client) */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
        <label className="space-y-1">
          <span className="text-slate-400">{t("set.remote_url_lan")}</span>
          <input
            type="text"
            data-testid="remote-url-lan-input"
            placeholder="http://192.168.1.50:8090"
            value={remoteUrl}
            onChange={(e) => setRemoteUrl(e.target.value)}
            className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono"
          />
        </label>
        <label className="space-y-1">
          <span className="text-slate-400">{t("set.remote_url_ts")}</span>
          <input
            type="text"
            data-testid="remote-url-ts-input"
            placeholder="http://100.x.y.z:8090"
            value={tailscaleUrl}
            onChange={(e) => setTailscaleUrl(e.target.value)}
            className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono"
          />
        </label>
        <label className="space-y-1">
          <span className="text-slate-400">{t("set.remote_token_opt")}</span>
          <input
            type="password"
            data-testid="remote-token-input"
            placeholder="••••••••"
            value={pairToken}
            onChange={(e) => setPairToken(e.target.value)}
            className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono"
          />
        </label>
      </div>

      {/* Action buttons */}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          data-testid="btn-remote-test"
          disabled={testing}
          onClick={() => void handleTestServer()}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-200 dark:bg-cockpit-card hover:bg-slate-300 dark:hover:bg-white/10 disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${testing ? "animate-spin" : ""}`} />
          {testing ? t("set.remote_testing") : t("set.remote_test_btn")}
        </button>

        {!isAndroid ? (
          <>
            <button
              type="button"
              data-testid="btn-pc-connect-remote"
              disabled={applying}
              onClick={() => void handlePcModeSwitch("remote")}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-violet-600 hover:bg-violet-500 text-white disabled:opacity-50"
            >
              <Wifi className="w-3.5 h-3.5" />
              {t("set.remote_connect_btn")}
            </button>
            {isPcRemote && (
              <button
                type="button"
                data-testid="btn-pc-switch-local"
                disabled={applying}
                onClick={() => void handlePcModeSwitch("local")}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white disabled:opacity-50"
              >
                <Laptop className="w-3.5 h-3.5" />
                {t("set.remote_switch_local_btn")}
              </button>
            )}
          </>
        ) : (
          <button
            type="button"
            data-testid="btn-android-connect-remote"
            disabled={applying}
            onClick={() => void handleAndroidModeSelect("remote_client")}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-violet-600 hover:bg-violet-500 text-white disabled:opacity-50"
          >
            <Wifi className="w-3.5 h-3.5" />
            {t("set.remote_connect_btn")}
          </button>
        )}
      </div>

      {!isAndroid && !isNativeDesktop && (
        <div className="text-[11px] text-slate-400">{t("set.remote_web_hint")}</div>
      )}

      {/* Probe result box */}
      {probe && (
        <div
          data-testid="remote-probe-result"
          className={`p-3 rounded-xl border text-xs flex items-start gap-2.5 ${
            probe.ok
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
              : "bg-red-500/10 border-red-500/30 text-red-300"
          }`}
        >
          {probe.ok ? (
            <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-emerald-400" />
          ) : (
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-red-400" />
          )}
          <div className="space-y-0.5 min-w-0">
            <div className="font-semibold">
              {probe.ok ? t("set.remote_ok_prefix") : t("set.remote_fail_prefix")}
              {probe.latency_ms ? ` (${probe.latency_ms} ms)` : ""}
            </div>
            {probe.ok ? (
              <div className="font-mono text-[11px] text-slate-300 break-all">
                {probe.url}
                {probe.version ? ` • v${probe.version}` : ""}
                {probe.pi_model || probe.raspberry_pi_model
                  ? ` • ${probe.pi_model || probe.raspberry_pi_model}`
                  : ""}
                {typeof (probe.ram_pct ?? probe.memory?.used_pct) === "number"
                  ? ` • RAM ${probe.ram_pct ?? probe.memory?.used_pct}%`
                  : ""}
                {probe.db_ok === true || probe.db_quick_check === "ok" ? " • SQLite OK" : ""}
              </div>
            ) : (
              <div className="font-mono text-[11px] break-all">{localizeMessage(probe.error || t("work.failed"), language)}</div>
            )}
          </div>
        </div>
      )}
    </section>
  );
};
