import React, { useEffect, useState } from "react";
import { CheckCircle2, AlertTriangle, XCircle, MinusCircle, RefreshCw } from "lucide-react";
import { ReportAge } from "../ReportAge";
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
  const { t, dashboard, live, pairing, cloudSession } = useAppStore.getState();
  const pr = dashboard?.printer_config;
  const steps: ConnectionDiagnosticStep[] = [];
  const online = live.online && !live.awaiting_report;
  const mode = getNativeBridge()?.getNetworkMode?.()?.toLowerCase() || "unknown";
  const offline = ["none", "offline"].includes(mode);
  const names: Record<string, string> = { wifi: "Wi-Fi", vpn: "VPN", ethernet: "Ethernet", cellular: t("diag.cell") };
  steps.push({
    id: "network", label: t("diag.net"),
    status: offline && !online ? "warn" : names[mode] || online ? "ok" : "skip",
    detail: offline ? t("diag.none") : names[mode] || t("diag.unknown"),
  });
  const serial = pr?.serial_number?.trim();
  steps.push({
    id: "printer_config", label: t("diag.printer"), status: serial ? "ok" : "fail",
    detail: serial ? [pr?.name || pr?.model, serial.length > 7 ? "•••" + serial.slice(-4) : "•••"].join(" · ") : t("diag.add"),
  });
  const cloud = !live.cloud_session_expired && Boolean(cloudSession?.authenticated || cloudSession?.token);
  const lan = Boolean(pr?.ip_address && pr?.access_code);
  steps.push({
    id: "cloud_auth", label: t("diag.auth"), status: cloud ? "ok" : lan ? "skip" : "warn",
    detail: cloud ? t("diag.signed") : lan ? t("diag.optional") : t("diag.login"),
  });
  steps.push({
    id: "mqtt", label: t("diag.status"), status: online ? "ok" : "warn",
    detail: online ? t("diag.report") : live.awaiting_report ? t("diag.await") : t("diag.down"),
  });
  steps.push({
    id: "pc_link", label: "PC / Raspberry Pi", status: "skip",
    detail: pairing.pcBaseUrl || pairing.tailscaleUrl ? t("diag.paired") : t("diag.local"),
  });
  const ok = steps.every(s => s.status === "ok" || s.status === "skip");
  return {
    ok, mode: "android_standalone", checked_at: new Date().toISOString(),
    summary: !online ? t("diag.off") : !ok ? t("set.diag_summary_issue") : t("diag.report"),
    steps,
  };
}

export const ConnectionDiagnosticModal: React.FC<ConnectionDiagnosticModalProps> = ({ open, onClose }) => {
  const t = useAppStore((s) => s.t);
  const transportMode = useAppStore((s) => s.transportMode);
  const language = useAppStore(s => s.settings.language);
  const stamp = useAppStore(s => s.live.last_report_ms);
  const sequence = React.useRef(0);

  const [report, setReport] = useState<ConnectionDiagnosticReport | null>(null);
  const [running, setRunning] = useState(false);

  const runDiagnostic = async () => {
    const request = ++sequence.current;
    setRunning(true);
    try {
      if (transportMode === "android_standalone") {
        setReport(buildStandaloneDiagnostic());
        return;
      }
      const res = await apiClient.request<ConnectionDiagnosticReport>("/api/diagnostics/connection?lang=" + language, {
        method: "POST",
        body: {},
        timeoutMs: 20000,
      });
      if (request === sequence.current) setReport(res);
    } catch {
      if (request === sequence.current) setReport({ ok: false, summary: t("diag.failure"), steps: [] });
    } finally {
      if (request === sequence.current) setRunning(false);
    }
  };

  useEffect(() => {
    setReport(null);
    if (open) void runDiagnostic();
    const activeRequest = sequence;
    return () => { activeRequest.current++; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, transportMode, language]);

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
                disabled={running} data-testid="diag-check-again"
                onClick={() => void runDiagnostic()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/20 text-xs font-semibold"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${running ? "animate-spin" : ""}`} />
                {t("set.diag_rerun")}
              </button>
            </div>

            {stamp != null && <ReportAge stamp={stamp} />}
            <div className="space-y-2">
              {report.steps.map((step) => (
                <div
                  key={step.id}
                  data-testid={`diag-step-${step.id}`}
                  className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex items-start gap-3"
                >
                  <div className="mt-0.5">{renderIcon(step.status)}
                    <span className="sr-only">{step.status === "ok" ? "OK" : step.status === "fail" ? t("diag.fail")
                      : step.status === "warn" ? t("diag.issue") : t("diag.skip")}</span></div>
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
