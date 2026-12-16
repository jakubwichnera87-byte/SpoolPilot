import React, { useEffect, useState } from "react";
import { PackageCheck } from "lucide-react";
import { Modal } from "../Modal";
import { useAppStore } from "../../store/useAppStore";
import { apiClient } from "../../platform/transport";
import { getNativeBridge } from "../../platform/androidBridge";

interface DebugLogsResponse {
  entries?: Array<{ ts?: string; level?: string; logger?: string; message?: string }>;
  debug_logging?: boolean;
}

interface DebugLogsModalProps {
  open: boolean;
  onClose: () => void;
}

export const DebugLogsModal: React.FC<DebugLogsModalProps> = ({ open, onClose }) => {
  const t = useAppStore((s) => s.t);
  const transportMode = useAppStore((s) => s.transportMode);
  const pairing = useAppStore((s) => s.pairing);
  const settings = useAppStore((s) => s.settings);
  const addToast = useAppStore((s) => s.addToast);

  const [debugLogs, setDebugLogs] = useState<DebugLogsResponse | null>(null);
  const [downloadingZip, setDownloadingZip] = useState(false);

  const fetchLogs = async () => {
    if (transportMode === "android_standalone") {
      const st = useAppStore.getState();
      const nb = getNativeBridge();
      const mqttDiag = nb && typeof nb.getMqttDiagnostic === "function" ? nb.getMqttDiagnostic() : "N/A";
      const netMode = nb && typeof nb.getNetworkMode === "function" ? nb.getNetworkMode() : "web";
      const appVer = nb && typeof nb.getAppVersion === "function" ? nb.getAppVersion() : "20.0.0";
      const ts = new Date().toISOString().slice(0, 19);
      setDebugLogs({
        debug_logging: Boolean(st.settings.debug_logging),
        entries: [
          { ts, level: "INFO", logger: "android", message: `App v${appVer} | mode=${st.transportMode} | net=${netMode}` },
          { ts, level: "INFO", logger: "pairing", message: `LAN=${st.pairing.pcBaseUrl || "(none)"} | Tailscale=${st.pairing.tailscaleUrl || "(none)"}` },
          { ts, level: "INFO", logger: "mqtt", message: `online=${st.live.online} | state=${st.live.gcode_state} | diag=${mqttDiag}` },
          { ts, level: "INFO", logger: "store", message: `spools=${st.spools.length} | prints=${st.prints.length} | pendingOps=${st.pendingOpsCount}` },
          { ts, level: "INFO", logger: "cloud", message: `authenticated=${Boolean(st.cloudSession?.authenticated)} | region=${st.cloudSession?.region || st.settings.bambu_cloud_region}` },
        ],
      });
      return;
    }
    try {
      const res = await apiClient.request<DebugLogsResponse>("/api/debug/logs?limit=200");
      setDebugLogs(res);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  useEffect(() => {
    if (open) {
      void fetchLogs();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, transportMode]);

  const handleClear = async () => {
    if (transportMode === "android_standalone") {
      setDebugLogs({ entries: [], debug_logging: Boolean(settings.debug_logging) });
      return;
    }
    try {
      await apiClient.request("/api/debug/logs/clear", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await fetchLogs();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleDownloadTxt = async () => {
    try {
      let text = "";
      if (transportMode === "android_standalone") {
        text = (debugLogs?.entries || [])
          .map((e) => `${e.ts || ""} [${e.level || "INFO"}] ${e.logger || ""}: ${e.message || ""}`)
          .join("\n");
      } else {
        const headers: Record<string, string> = {};
        if (transportMode === "android_paired" && pairing.pairToken) {
          headers.Authorization = `Bearer ${pairing.pairToken}`;
        }
        const resp = await fetch(apiClient.resolveUrl("/api/debug/logs/download"), { headers });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        text = await resp.text();
      }
      const fname = `SpoolPilot_Debug_${new Date().toISOString().slice(0, 10)}.txt`;
      const nb = getNativeBridge();
      if (nb && typeof nb.saveExportViaSafPicker === "function") {
        nb.saveExportViaSafPicker(fname, "text/plain", text);
        return;
      }
      const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleDownloadSupportZip = async () => {
    setDownloadingZip(true);
    try {
      const fname = `SpoolPilot_Support_Package_${new Date().toISOString().slice(0, 10)}.zip`;
      if (transportMode === "android_standalone") {
        const st = useAppStore.getState();
        const sanitized = JSON.stringify(
          {
            generated_at: new Date().toISOString(),
            mode: st.transportMode,
            live: st.live,
            spools_count: st.spools.length,
            prints_count: st.prints.length,
            pending_ops_count: st.pendingOpsCount,
            logs: debugLogs?.entries || [],
          },
          null,
          2,
        );
        const nb = getNativeBridge();
        const jsonName = fname.replace(/\.zip$/, ".json");
        if (nb && typeof nb.saveExportViaSafPicker === "function") {
          nb.saveExportViaSafPicker(jsonName, "application/json", sanitized);
          return;
        }
        const blob = new Blob([sanitized], { type: "application/json;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = jsonName;
        a.click();
        URL.revokeObjectURL(url);
        return;
      }

      const baseUrl = apiClient.resolveUrl("/api/debug/support-package");
      const nb = (globalThis as unknown as {
        NativeBridge?: {
          downloadBinaryToDownloads?: (url: string, name: string, mime: string, shareAfter: boolean) => void;
        };
      }).NativeBridge;
      if (nb && typeof nb.downloadBinaryToDownloads === "function") {
        const sep = baseUrl.includes("?") ? "&" : "?";
        const nativeUrl = pairing.pairToken ? `${baseUrl}${sep}token=${encodeURIComponent(pairing.pairToken)}` : baseUrl;
        nb.downloadBinaryToDownloads(nativeUrl, fname, "application/zip", false);
        addToast(t("set.support_package_zip"), "success");
        return;
      }

      const headers: Record<string, string> = {};
      if (transportMode === "android_paired" && pairing.pairToken) {
        headers.Authorization = `Bearer ${pairing.pairToken}`;
      }
      const resp = await fetch(baseUrl, { headers });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      a.click();
      URL.revokeObjectURL(url);
      addToast(t("set.support_package_zip"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setDownloadingZip(false);
    }
  };

  return (
    <Modal open={open} title={t("set.debug_view")} onClose={onClose} maxWidthClass="max-w-3xl">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] text-slate-400">{t("set.support_package_desc")}</span>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void handleClear()}
              className="px-3 py-1.5 rounded-lg text-xs bg-slate-200 dark:bg-cockpit-card"
            >
              {t("set.debug_clear")}
            </button>
            <button
              type="button"
              onClick={() => void handleDownloadTxt()}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-200 dark:bg-cockpit-card hover:bg-slate-300 dark:hover:bg-white/10"
            >
              {t("set.debug_download")}
            </button>
            <button
              type="button"
              data-testid="btn-download-support-package"
              disabled={downloadingZip}
              onClick={() => void handleDownloadSupportZip()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-bambu-500 hover:bg-bambu-600 disabled:opacity-50 text-white"
            >
              <PackageCheck className="w-3.5 h-3.5" />
              {t("set.support_package_zip")}
            </button>
          </div>
        </div>
        <pre className="p-3 rounded-xl bg-slate-950 text-slate-200 text-[11px] font-mono overflow-auto max-h-96 whitespace-pre-wrap">
          {(debugLogs?.entries || [])
            .map((e) => `${e.ts || ""} [${e.level || "INFO"}] ${e.logger || ""}: ${e.message || ""}`)
            .join("\n") || "No debug log entries yet."}
        </pre>
      </div>
    </Modal>
  );
};
