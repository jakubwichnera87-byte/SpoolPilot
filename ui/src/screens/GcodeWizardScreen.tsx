import React, { useEffect, useRef, useState } from "react";
import {
  FileCode2,
  Copy,
  CheckCircle2,
  AlertTriangle,
  WifiOff,
  Play,
  Upload,
  Download,
  Save,
  Music,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";
import { getNativeBridge } from "../platform/androidBridge";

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

interface WizardCatalogResponse {
  ok?: boolean;
  available_printers?: string[];
  wizard_melody_options?: string[];
  bambu_studio_installed?: boolean;
  bambu_studio_running?: boolean;
}

interface PatchFileResult {
  ok?: boolean;
  output_filename?: string;
  download_token?: string;
  download_url?: string;
  changes?: string[];
  detail?: string;
}

const DEFAULT_PRINTER_MODELS = [
  "Bambu Lab A1 mini 0.4 nozzle",
  "Bambu Lab A1 0.4 nozzle",
  "Bambu Lab P1S 0.4 nozzle",
  "Bambu Lab P1P 0.4 nozzle",
  "Bambu Lab X1 Carbon 0.4 nozzle",
  "Bambu Lab H2D 0.4 nozzle",
];

const BUILD_PLATES = [
  "Textured PEI Plate (Teksturowana)",
  "Smooth PEI Plate / High Temp Plate",
  "Cool Plate",
  "Engineering Plate",
];

const FLUSH_OPTIONS = [
  "100 mm (fabryczny)",
  "50 mm (połowa)",
  "25 mm (Poop Saver)",
  "10 mm (minimum)",
];

const DEFAULT_MELODY_OPTIONS = ["Fabryczna Bambu", "Cisza (Mute)"];

function matchPrinterDefault(modelHint: string | undefined, available: string[]): string {
  const hint = String(modelHint || "").trim().toLowerCase();
  if (hint) {
    const exact = available.find((p) => p.toLowerCase() === hint);
    if (exact) return exact;
    const partial = available.find((p) => p.toLowerCase().includes(hint));
    if (partial) return partial;
  }
  return available[0] || DEFAULT_PRINTER_MODELS[0] || "Bambu Lab A1 mini 0.4 nozzle";
}

export const GcodeWizardScreen: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const transportMode = useAppStore((s) => s.transportMode);
  const pairing = useAppStore((s) => s.pairing);
  const setTab = useAppStore((s) => s.setTab);
  const addToast = useAppStore((s) => s.addToast);
  const dashboard = useAppStore((s) => s.dashboard);

  const [printerModels, setPrinterModels] = useState<string[]>(DEFAULT_PRINTER_MODELS);
  const [melodyOptions, setMelodyOptions] = useState<string[]>(DEFAULT_MELODY_OPTIONS);
  const [slicerInstalled, setSlicerInstalled] = useState<boolean>(false);

  const [config, setConfig] = useState<Record<string, unknown>>({
    base_printer: matchPrinterDefault(dashboard?.printer_config?.model, DEFAULT_PRINTER_MODELS),
    profile_name: "Bambu Lab A1 mini 0.4 nozzle - SpoolPilot Wizard",
    build_plate: "Textured PEI Plate (Teksturowana)",
    ams_load: true,
    flush_amount: "25 mm (Poop Saver)",
    parallel_preheat: true,
    abl_mode: "checkbox",
    flow_cal_mode: "skip",
    vibration_sweep: false,
    nozzle_wipe: false,
    prime_line: "short",
    start_sound: false,
    start_melody: "Cisza (Mute)",
    end_sound: true,
    end_melody: "Fabryczna Bambu",
    ams_unload_end: true,
    anti_ooze_tip: true,
    wait_bed_cool: false,
    wait_bed_cool_temp: "39",
    post_fan_cool_90s: false,
    end_lamp_blink: false,
    present_print: true,
  });

  const [preview, setPreview] = useState<WizardPreviewResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [savingSlicer, setSavingSlicer] = useState(false);

  // .3mf / .gcode file patcher state
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [patching, setPatching] = useState(false);
  const [patchResult, setPatchResult] = useState<PatchFileResult | null>(null);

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
    if (transportMode === "android_standalone") return;
    let cancelled = false;
    apiClient
      .request<WizardCatalogResponse>("/api/gcode-studio/catalog")
      .then((cat) => {
        if (cancelled) return;
        const printers =
          Array.isArray(cat.available_printers) && cat.available_printers.length > 0
            ? cat.available_printers
            : DEFAULT_PRINTER_MODELS;
        const melodies =
          Array.isArray(cat.wizard_melody_options) && cat.wizard_melody_options.length > 0
            ? cat.wizard_melody_options
            : DEFAULT_MELODY_OPTIONS;
        setPrinterModels(printers);
        setMelodyOptions(melodies);
        setSlicerInstalled(Boolean(cat.bambu_studio_installed));
        setConfig((prev) => {
          const nextPrinter = printers.includes(String(prev.base_printer || ""))
            ? String(prev.base_printer)
            : matchPrinterDefault(dashboard?.printer_config?.model, printers);
          const next = { ...prev, base_printer: nextPrinter };
          void runPreview(next);
          return next;
        });
      })
      .catch(() => {
        if (!cancelled) {
          void runPreview(config);
        }
      });
    return () => {
      cancelled = true;
    };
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

  const handleSaveToSlicer = async () => {
    if (transportMode !== "pc_local") return;
    setSavingSlicer(true);
    try {
      const res = await apiClient.request<{
        ok?: boolean;
        saved_paths?: string[];
        bambu_running?: boolean;
      }>("/api/gcode-studio/wizard/save", {
        method: "POST",
        body: { config },
      });
      const count = res.saved_paths?.length || 1;
      addToast(`${t("gcode.saved_slicer")} (${count})`, "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setSavingSlicer(false);
    }
  };

  const handlePatchFile = async () => {
    if (!selectedFile || transportMode === "android_standalone") return;
    setPatching(true);
    setPatchResult(null);
    try {
      const form = new FormData();
      form.append("config_json", JSON.stringify(config));
      form.append("dry_run", "false");
      form.append("file", selectedFile);

      const headers: Record<string, string> = {};
      if (transportMode === "android_paired" && pairing.pairToken) {
        headers.Authorization = `Bearer ${pairing.pairToken}`;
      }

      const url = apiClient.resolveUrl("/api/gcode-studio/wizard/apply-file");
      const resp = await fetch(url, {
        method: "POST",
        headers,
        body: form,
      });
      const data = (await resp.json().catch(() => ({}))) as PatchFileResult;
      if (!resp.ok || data.ok === false) {
        throw new Error(data.detail || `HTTP ${resp.status}`);
      }
      setPatchResult(data);
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setPatching(false);
    }
  };

  // Hardening #6: Clean PC-connection-required state on offline standalone Android (no duplicated .3mf TS parser)
  if (transportMode === "android_standalone") {
    return (
      <div
        className="max-w-lg mx-auto my-8 rounded-2xl p-8 text-center bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4"
        data-testid="gcode-offline-card"
      >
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
        <div className="flex flex-wrap items-center gap-2">
          {transportMode === "pc_local" && (
            <button
              type="button"
              disabled={savingSlicer}
              onClick={() => void handleSaveToSlicer()}
              data-testid="btn-gcode-save-slicer"
              title={slicerInstalled ? "" : "Bambu Studio / OrcaSlicer"}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border hover:border-bambu-500 text-xs font-semibold disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5 text-bambu-500" />
              {savingSlicer ? t("common.loading") : t("gcode.save_slicer_btn")}
            </button>
          )}
          <button
            type="button"
            disabled={loading}
            onClick={() => void runPreview(config)}
            data-testid="btn-gcode-generate"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            {loading ? t("common.loading") : t("gcode.generate")}
          </button>
        </div>
      </div>

      {/* Wizard Controls */}
      <div className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-sm">
          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.printer_model")}</span>
            <select
              value={String(config.base_printer || printerModels[0])}
              onChange={(e) => setConfig({ ...config, base_printer: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {printerModels.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.plate_type")}</span>
            <select
              value={String(config.build_plate || BUILD_PLATES[0])}
              onChange={(e) => setConfig({ ...config, build_plate: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {BUILD_PLATES.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">Auto Bed Leveling (ABL)</span>
            <select
              value={String(config.abl_mode || "checkbox")}
              onChange={(e) => setConfig({ ...config, abl_mode: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="checkbox">Smart / Checkbox</option>
              <option value="skip">Skip (Use Stored Mesh)</option>
              <option value="force">Force Full Mesh</option>
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">Flow Dynamics (M983)</span>
            <select
              value={String(config.flow_cal_mode || "skip")}
              onChange={(e) => setConfig({ ...config, flow_cal_mode: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="skip">Skip Flow Calibration</option>
              <option value="checkbox">Checkbox (Single Pass)</option>
              <option value="force">Force Flow Calibration</option>
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.flush_amount")}</span>
            <select
              value={String(config.flush_amount || "25 mm (Poop Saver)")}
              onChange={(e) => setConfig({ ...config, flush_amount: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {FLUSH_OPTIONS.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.prime_line")}</span>
            <select
              value={String(config.prime_line || "short")}
              onChange={(e) => setConfig({ ...config, prime_line: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="short">Short (35 mm)</option>
              <option value="factory">Factory Full</option>
              <option value="none">None (Skip)</option>
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400 flex items-center gap-1">
              <Music className="w-3 h-3 text-bambu-500" />
              {t("gcode.start_melody")}
            </span>
            <select
              data-testid="select-start-melody"
              value={String(config.start_melody || "Cisza (Mute)")}
              onChange={(e) =>
                setConfig({
                  ...config,
                  start_melody: e.target.value,
                  start_sound: e.target.value !== "Cisza (Mute)",
                })
              }
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {melodyOptions.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400 flex items-center gap-1">
              <Music className="w-3 h-3 text-sky-400" />
              {t("gcode.end_melody")}
            </span>
            <select
              data-testid="select-end-melody"
              value={String(config.end_melody || "Fabryczna Bambu")}
              onChange={(e) =>
                setConfig({
                  ...config,
                  end_melody: e.target.value,
                  end_sound: e.target.value !== "Cisza (Mute)",
                })
              }
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {melodyOptions.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 pt-2 border-t border-slate-200 dark:border-cockpit-border text-xs">
          {[
            { key: "parallel_preheat", label: "Parallel Nozzle + Bed Preheat" },
            { key: "nozzle_wipe", label: t("gcode.nozzle_wipe") },
            { key: "vibration_sweep", label: t("gcode.vibration_sweep") },
            { key: "anti_ooze_tip", label: "Anti-Ooze Retraction Tip" },
            { key: "ams_unload_end", label: "AMS Unload After Print" },
            { key: "wait_bed_cool", label: "Wait for Bed Cooldown" },
            { key: "post_fan_cool_90s", label: "90s Post-Print Cooling Fan" },
            { key: "end_lamp_blink", label: t("gcode.end_lamp_blink") },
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

        {(Boolean(config.wait_bed_cool) || transportMode === "pc_local") && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-slate-200 dark:border-cockpit-border text-xs">
            {transportMode === "pc_local" && (
              <label className="space-y-1">
                <span className="text-slate-400">{t("gcode.profile_name")}</span>
                <input
                  type="text"
                  value={String(config.profile_name || "")}
                  onChange={(e) => setConfig({ ...config, profile_name: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border text-sm"
                />
              </label>
            )}
            {Boolean(config.wait_bed_cool) && (
              <label className="space-y-1">
                <span className="text-slate-400">{t("gcode.bed_cool_temp")}</span>
                <select
                  value={String(config.wait_bed_cool_temp || "39")}
                  onChange={(e) => setConfig({ ...config, wait_bed_cool_temp: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border text-sm"
                >
                  <option value="35">≤ 35°C</option>
                  <option value="39">≤ 39°C</option>
                  <option value="42">≤ 42°C</option>
                  <option value="45">≤ 45°C</option>
                </select>
              </label>
            )}
          </div>
        )}
      </div>

      {/* Patch .gcode.3mf / .gcode File Card */}
      <div
        className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
        data-testid="gcode-patch-file-card"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-bold text-sm flex items-center gap-2">
              <Upload className="w-4 h-4 text-bambu-500" />
              {t("gcode.patch_file_title")}
            </h2>
            <p className="text-xs text-slate-500 dark:text-cockpit-muted mt-0.5">
              {t("gcode.patch_file_hint")}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept=".3mf,.gcode"
              data-testid="gcode-file-input"
              onChange={(e) => {
                setSelectedFile(e.target.files?.[0] || null);
                setPatchResult(null);
              }}
              className="text-xs text-slate-600 dark:text-slate-300 file:mr-2 file:py-1.5 file:px-3 file:rounded-lg file:border file:border-slate-300 dark:file:border-cockpit-border file:bg-slate-200 dark:file:bg-cockpit-card file:text-slate-800 dark:file:text-slate-100 file:text-xs file:font-semibold file:cursor-pointer"
            />
            <button
              type="button"
              disabled={!selectedFile || patching}
              onClick={() => void handlePatchFile()}
              data-testid="btn-gcode-patch-file"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold disabled:opacity-40"
            >
              <Upload className="w-3.5 h-3.5" />
              {patching ? t("gcode.patching") : t("gcode.patch_file_btn")}
            </button>
          </div>
        </div>

        {patchResult?.download_url && (
          <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs">
            <span className="font-mono text-emerald-400 truncate">
              {patchResult.output_filename || "SpoolPilot_Wizard.gcode.3mf"}
            </span>
            <a
              href={apiClient.resolveUrl(patchResult.download_url)}
              download={patchResult.output_filename || "SpoolPilot_Wizard.gcode.3mf"}
              data-testid="gcode-download-patched"
              onClick={(e) => {
                const nb = getNativeBridge();
                if (nb && typeof nb.downloadBinaryToDownloads === "function") {
                  e.preventDefault();
                  nb.downloadBinaryToDownloads(
                    apiClient.resolveUrl(patchResult.download_url!),
                    patchResult.output_filename || "SpoolPilot_Wizard.gcode.3mf",
                    "application/octet-stream",
                    true,
                  );
                }
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-600 text-white font-semibold"
            >
              <Download className="w-3.5 h-3.5" />
              {t("gcode.download_patched")}
            </a>
          </div>
        )}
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
