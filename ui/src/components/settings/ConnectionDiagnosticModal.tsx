import React, { useEffect, useState } from "react";
import { CheckCircle2, AlertTriangle, XCircle, MinusCircle, RefreshCw } from "lucide-react";
import { Modal } from "../Modal";
import { useAppStore } from "../../store/useAppStore";
import { apiClient } from "../../platform/transport";
import { getNativeBridge } from "../../platform/androidBridge";
import type { ConnectionDiagnosticReport, ConnectionDiagnosticStep } from "../../types/domain";

interface ConnectionDiagnosticModalProps {
  open: boolean;
  onClose: () => void;
}

function buildStandaloneDiagnostic(): ConnectionDiagnosticReport {
  const st = useAppStore.getState();
  const nb = getNativeBridge();
  const pr = st.dashboard?.printer_config;
  const steps: ConnectionDiagnosticStep[] = [];

  const netMode = nb && typeof nb.getNetworkMode === "function" ? nb.getNetworkMode() : "web";
  steps.push({
    id: "network",
    label: "Android Network Interface",
    status: netMode && netMode !== "NONE" ? "ok" : "fail",
    detail: `Network: ${netMode || "unknown"}`,
  });

  steps.push({
    id: "printer_config",
    label: "Active Bambu Lab Printer",
    status: pr?.serial_number ? "ok" : "fail",
    detail: pr?.serial_number
      ? `${pr.name || pr.model} (SN: ${pr.serial_number.slice(0, 6)}...${pr.serial_number.slice(-3)})`
      : "No printer configured yet. Use Add Printer or sign in to Bambu Cloud.",
  });

  const hasCloud = Boolean(st.cloudSession?.authenticated || st.cloudSession?.token);
  steps.push({
    id: "cloud_auth",
    label: "Bambu Cloud Session",
    status: hasCloud ? "ok" : pr?.ip_address && pr?.access_code ? "skip" : "warn",
    detail: hasCloud
      ? `Signed in (${st.cloudSession?.email || st.cloudSession?.uid || "Cloud"}, region=${st.cloudSession?.region || "global"})`
      : "Not signed in to Bambu Cloud (required when LAN Only is OFF).",
  });

  const mqttDiag = nb && typeof nb.getMqttDiagnostic === "function" ? nb.getMqttDiagnostic() : "N/A";
  steps.push({
    id: "mqtt",
    label: "Native MQTT Telemetry",
    status: st.live.mqtt_connected || st.live.online ? "ok" : "warn",
    detail: `online=${st.live.online}, state=${st.live.gcode_state || "IDLE"}, diag=${mqttDiag}`,
  });

  steps.push({
    id: "pc_link",
    label: "PC / Raspberry Pi Server Link",
    status: st.pairing.pcBaseUrl || st.pairing.tailscaleUrl ? "warn" : "skip",
    detail:
      st.pairing.pcBaseUrl || st.pairing.tailscaleUrl
        ? `Paired (${st.pairing.pcBaseUrl || st.pairing.tailscaleUrl}), currently unreachable — running Standalone.`
        : "Not paired with PC/Raspberry Pi server (optional).",
  });

  const hasFail = steps.some((x) => x.status === "fail");
  const hasWarn = steps.some((x) => x.status === "warn");
  return {
    ok: !hasFail && !hasWarn,
    mode: "android_standalone",
    checked_at: new Date().toISOString().slice(0, 19),
    summary: hasFail
      ? "Missing required printer or network configuration."
      : hasWarn
        ? "Standalone mode active — check highlighted items if printer appears Offline."
        : "Android Standalone telemetry is healthy.",
    steps,
  };
}

export const ConnectionDiagnosticModal: React.FC<ConnectionDiagnosticModalProps> = ({ open, onClose }) => {
  const t = useAppStore((s) => s.t);
  const transportMode = useAppStore((s) => s.transportMode);
  const addToast = useAppStore((s) => s.addToast);

  const [report, setReport] = useState<ConnectionDiagnosticReport | null>(null);
  const [running, setRunning] = useState(false);

  const runDiagnostic = async () => {
    setRunning(true);
    try {
      if (transportMode === "android_standalone") {
        setReport(buildStandaloneDiagnostic());
        return;
      }
      const res = await apiClient.request<ConnectionDiagnosticReport>("/api/diagnostics/connection", {
        method: "POST",
        body: {},
        timeoutMs: 20000,
      });
      setReport(res);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setRunning(false);
    }
  };

  useEffect(() => {
    if (open) {
      void runDiagnostic();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, transportMode]);

  const renderIcon = (status: ConnectionDiagnosticStep["status"]) => {
    if (status === "ok") return <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />;
    if (status === "warn") return <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />;
    if (status === "fail") return <XCircle className="w-4 h-4 text-red-400 shrink-0" />;
    return <MinusCircle className="w-4 h-4 text-slate-400 shrink-0" />;
  };

  return (
    <Modal open={open} title={t("set.diag_title")} onClose={onClose} maxWidthClass="max-w-2xl">
      <div className="space-y-4 text-xs" data-testid="modal-connection-diagnostic">
        {running && !report ? (
          <div className="py-8 text-center text-slate-400 font-mono">{t("set.diag_running")}</div>
        ) : report ? (
          <>
            <div
              className={`p-3 rounded-xl border flex flex-wrap items-center justify-between gap-2 ${
                report.ok
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-400"
                  : "bg-amber-500/10 border-amber-500/30 text-amber-300"
              }`}
            >
              <div className="space-y-0.5">
                <div className="font-semibold">
                  {report.summary || (report.ok ? t("set.diag_summary_ok") : t("set.diag_summary_issue"))}
                </div>
                {report.recommendation && (
                  <div className="text-[11px] opacity-90">{report.recommendation}</div>
                )}
              </div>
              <button
                type="button"
                disabled={running}
                onClick={() => void runDiagnostic()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/20 text-xs font-semibold"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${running ? "animate-spin" : ""}`} />
                {t("set.diag_rerun")}
              </button>
            </div>

            <div className="space-y-2">
              {report.steps.map((step) => (
                <div
                  key={step.id}
                  data-testid={`diag-step-${step.id}`}
                  className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex items-start gap-3"
                >
                  <div className="mt-0.5">{renderIcon(step.status)}</div>
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900 dark:text-slate-100">{step.label}</span>
                      {typeof step.latency_ms === "number" && (
                        <span className="font-mono text-[11px] text-slate-400">{step.latency_ms} ms</span>
                      )}
                    </div>
                    <div className="font-mono text-[11px] text-slate-500 dark:text-slate-400 break-words">
                      {step.detail}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </>
        ) : null}
      </div>
    </Modal>
  );
};
