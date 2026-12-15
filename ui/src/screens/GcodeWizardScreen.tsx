import React, { useEffect, useState } from "react";
import { FileCode2, Copy, CheckCircle2, AlertTriangle, WifiOff, Play } from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";

interface WizardPreviewResult {
  ok: boolean;
  machine_start_gcode: string;
  machine_end_gcode: string;
  saved_sec?: number;
  est_waste_saved_g?: number;
  safety_warnings?: string[];
  changes?: string[];
  flow_cal_status?: string;
}

const PRINTER_MODELS = ["A1 mini", "A1", "P1S", "P1P", "X1C", "H2D"];
const BUILD_PLATES = ["Textured PEI Plate", "Cool Plate", "Smooth PEI Plate / High Temp Plate", "Engineering Plate"];

export const GcodeWizardScreen: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const transportMode = useAppStore((s) => s.transportMode);
  const setTab = useAppStore((s) => s.setTab);
  const addToast = useAppStore((s) => s.addToast);
  const dashboard = useAppStore((s) => s.dashboard);

  const [config, setConfig] = useState<Record<string, unknown>>({
    base_printer: dashboard?.printer_config?.model || "A1 mini",
    build_plate: "Textured PEI Plate",
    parallel_preheat: true,
    abl_mode: "auto",
    flow_cal_mode: "auto",
    vibration_sweep: "skip",
    nozzle_wipe: "fast",
    prime_line: "short",
    start_sound: "default",
    end_sound: "default",
    ams_unload_end: true,
    anti_ooze_tip: true,
    wait_bed_cool: false,
    wait_bed_cool_temp: 39,
    post_fan_cool_90s: false,
    end_lamp_blink: false,
    present_print: true,
  });

  const [preview, setPreview] = useState<WizardPreviewResult | null>(null);
  const [loading, setLoading] = useState(false);

  const runPreview = async (cfgToSend: Record<string, unknown>) => {
    if (transportMode === "android_standalone") return;
    setLoading(true);
    try {
      const res = await apiClient.request<WizardPreviewResult>("/api/gcode-studio/wizard/preview", {
        method: "POST",
        body: { config: cfgToSend },
      });
      setPreview(res);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (transportMode !== "android_standalone") {
      void runPreview(config);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [transportMode]);

  const copyText = async (txt: string) => {
    try {
      await navigator.clipboard.writeText(txt);
      addToast(t("gcode.copied"), "success");
    } catch {
      addToast(t("common.error"), "error");
    }
  };

  // Hardening #6: Clean PC-connection-required state on offline standalone Android (no duplicated .3mf TS parser)
  if (transportMode === "android_standalone") {
    return (
      <div className="max-w-lg mx-auto my-8 rounded-2xl p-8 text-center bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4" data-testid="gcode-offline-card">
        <div className="w-14 h-14 mx-auto rounded-2xl bg-sky-500/15 border border-sky-500/30 flex items-center justify-center">
          <WifiOff className="w-7 h-7 text-sky-400" />
        </div>
        <h1 className="text-xl font-bold">{t("gcode.offline_title")}</h1>
        <p className="text-sm text-slate-500 dark:text-cockpit-muted leading-relaxed">
          {t("gcode.offline_desc")}
        </p>
        <button
          type="button"
          onClick={() => setTab("settings")}
          className="px-5 py-2.5 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-sm font-semibold transition-colors"
        >
          {t("gcode.offline_cta")}
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-5" data-testid="screen-gcode">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <FileCode2 className="w-5 h-5 text-bambu-500" />
            {t("gcode.title")}
          </h1>
          <p className="text-xs text-slate-500 dark:text-cockpit-muted mt-0.5">{t("gcode.subtitle")}</p>
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={() => void runPreview(config)}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold disabled:opacity-50"
        >
          <Play className="w-3.5 h-3.5" />
          {loading ? t("common.loading") : t("gcode.generate")}
        </button>
      </div>

      {/* Wizard Controls */}
      <div className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-sm">
          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.printer_model")}</span>
            <select
              value={String(config.base_printer || "A1 mini")}
              onChange={(e) => setConfig({ ...config, base_printer: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {PRINTER_MODELS.map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.plate_type")}</span>
            <select
              value={String(config.build_plate || "Textured PEI Plate")}
              onChange={(e) => setConfig({ ...config, build_plate: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {BUILD_PLATES.map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">Auto Bed Leveling (ABL)</span>
            <select
              value={String(config.abl_mode || "auto")}
              onChange={(e) => setConfig({ ...config, abl_mode: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="full">Full Mesh</option>
              <option value="auto">Smart / Auto</option>
              <option value="skip">Skip (Use Stored Mesh)</option>
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">Flow Dynamics (M983)</span>
            <select
              value={String(config.flow_cal_mode || "auto")}
              onChange={(e) => setConfig({ ...config, flow_cal_mode: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="auto">Auto (Single Pass)</option>
              <option value="skip">Skip Flow Calibration</option>
              <option value="force">Force Flow Calibration</option>
            </select>
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 pt-2 border-t border-slate-200 dark:border-cockpit-border text-xs">
          {[
            { key: "parallel_preheat", label: "Parallel Nozzle + Bed Preheat" },
            { key: "anti_ooze_tip", label: "Anti-Ooze Retraction Tip" },
            { key: "ams_unload_end", label: "AMS Unload After Print" },
            { key: "wait_bed_cool", label: "Wait for Bed Cooldown (≤39°C)" },
            { key: "post_fan_cool_90s", label: "90s Post-Print Cooling Fan" },
            { key: "present_print", label: "Present Print Forward at End" },
          ].map((opt) => (
            <label
              key={opt.key}
              className="flex items-center gap-2.5 p-2.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border cursor-pointer"
            >
              <input
                type="checkbox"
                checked={Boolean(config[opt.key])}
                onChange={(e) => setConfig({ ...config, [opt.key]: e.target.checked })}
                className="accent-bambu-500 rounded"
              />
              <span className="font-medium">{opt.label}</span>
            </label>
          ))}
        </div>
      </div>

      {/* Conflict & Safety Verification Card */}
      {preview && (
        <>
          <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 text-sm">
              {preview.safety_warnings && preview.safety_warnings.length > 0 ? (
                <>
                  <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0" />
                  <div>
                    <div className="font-bold text-amber-400">{t("gcode.conflicts")}</div>
                    <ul className="text-xs text-amber-300 list-disc pl-4 mt-1">
                      {preview.safety_warnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </div>
                </>
              ) : (
                <>
                  <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
                  <span className="font-medium text-emerald-400">{t("gcode.no_conflicts")}</span>
                </>
              )}
            </div>

            <div className="flex items-center gap-3 text-xs font-mono">
              {preview.saved_sec ? (
                <span className="px-2.5 py-1 rounded-lg bg-bambu-500/15 text-bambu-400">
                  -{Math.round(preview.saved_sec)} s
                </span>
              ) : null}
              {preview.est_waste_saved_g ? (
                <span className="px-2.5 py-1 rounded-lg bg-sky-500/15 text-sky-400">
                  -{preview.est_waste_saved_g.toFixed(1)} g
                </span>
              ) : null}
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="font-bold text-sm">{t("gcode.start_gcode")}</h3>
                <button
                  type="button"
                  onClick={() => void copyText(preview.machine_start_gcode || "")}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs bg-bambu-500/15 text-bambu-400 font-semibold"
                >
                  <Copy className="w-3.5 h-3.5" />
                  {t("gcode.copy_start")}
                </button>
              </div>
              <pre className="p-3 rounded-xl bg-slate-950 text-emerald-300 text-[11px] font-mono overflow-auto max-h-80 whitespace-pre-wrap">
                {preview.machine_start_gcode}
              </pre>
            </div>

            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="font-bold text-sm">{t("gcode.end_gcode")}</h3>
                <button
                  type="button"
                  onClick={() => void copyText(preview.machine_end_gcode || "")}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs bg-bambu-500/15 text-bambu-400 font-semibold"
                >
                  <Copy className="w-3.5 h-3.5" />
                  {t("gcode.copy_end")}
                </button>
              </div>
              <pre className="p-3 rounded-xl bg-slate-950 text-sky-300 text-[11px] font-mono overflow-auto max-h-80 whitespace-pre-wrap">
                {preview.machine_end_gcode}
              </pre>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
