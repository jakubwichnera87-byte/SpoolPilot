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
  Trash2,
  BookmarkPlus,
  ShieldCheck,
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

interface WizardTemplateItem {
  name: string;
  config: Record<string, unknown>;
}

interface FileAnalysisResult {
  ok?: boolean;
  filename?: string;
  analysis?: {
    weight_g?: number;
    total_time?: string;
    cost_pln?: number;
    nozzle_temp?: string | number;
    bed_temp?: string | number;
    layers?: number;
    filament?: string;
    printer?: string;
    ams_load_ok?: boolean;
    mesh_ok?: boolean;
    m622_balanced?: boolean;
    warnings?: string[];
    [key: string]: unknown;
  };
  detail?: string;
}

interface RtttlParseResult {
  ok?: boolean;
  name?: string;
  notes_count?: number;
  bpm?: number;
  duration_sec?: number;
  gcode?: string;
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

  // .3mf / .gcode file patcher + X-Ray analyzer state
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [patching, setPatching] = useState(false);
  const [patchResult, setPatchResult] = useState<PatchFileResult | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<FileAnalysisResult | null>(null);

  // Saved custom wizard templates
  const [templates, setTemplates] = useState<WizardTemplateItem[]>([]);
  const [templateName, setTemplateName] = useState("");
  const [savingTemplate, setSavingTemplate] = useState(false);

  // Custom RTTTL -> M1006 melody composer
  const [rtttlInput, setRtttlInput] = useState("Mario:d=4,o=5,b=100:16e6,16e6,32p,8e6,16c6,8e6,8g6");
  const [rtttlResult, setRtttlResult] = useState<RtttlParseResult | null>(null);
  const [rtttlBusy, setRtttlBusy] = useState(false);

  const loadTemplates = async () => {
    if (transportMode === "android_standalone") return;
    try {
      const res = await apiClient.request<{ ok?: boolean; templates?: Record<string, Record<string, unknown>> | WizardTemplateItem[] }>(
        "/api/gcode-studio/wizard/templates",
      );
      if (Array.isArray(res.templates)) {
        setTemplates(res.templates);
      } else if (res.templates && typeof res.templates === "object") {
        setTemplates(
          Object.entries(res.templates).map(([name, cfg]) => ({
            name,
            config: (cfg && typeof cfg === "object" ? cfg : {}) as Record<string, unknown>,
          })),
        );
      }
    } catch {
      // templates optional
    }
  };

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
    void loadTemplates();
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

  const handleSaveTemplate = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = templateName.trim();
    if (!clean || transportMode === "android_standalone") return;
    setSavingTemplate(true);
    try {
      await apiClient.request("/api/gcode-studio/wizard/templates", {
        method: "POST",
        body: { name: clean, config },
      });
      setTemplateName("");
      addToast(t("common.saved"), "success");
      await loadTemplates();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setSavingTemplate(false);
    }
  };

  const handleDeleteTemplate = async (name: string) => {
    try {
      await apiClient.request(`/api/gcode-studio/wizard/templates/${encodeURIComponent(name)}`, {
        method: "DELETE",
      });
      addToast(t("common.saved"), "success");
      await loadTemplates();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleAnalyzeFile = async () => {
    if (!selectedFile || transportMode === "android_standalone") return;
    setAnalyzing(true);
    setAnalysisResult(null);
    try {
      const form = new FormData();
      form.append("price_per_kg_pln", "60");
      form.append("file", selectedFile);
      const headers: Record<string, string> = {};
      if (transportMode === "android_paired" && pairing.pairToken) {
        headers.Authorization = `Bearer ${pairing.pairToken}`;
      }
      const resp = await fetch(apiClient.resolveUrl("/api/gcode-studio/tools/analyze"), {
        method: "POST",
        headers,
        body: form,
      });
      const data = (await resp.json().catch(() => ({}))) as FileAnalysisResult;
      if (!resp.ok || data.ok === false) {
        throw new Error(data.detail || `HTTP ${resp.status}`);
      }
      setAnalysisResult(data);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleParseRtttl = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rtttlInput.trim() || transportMode === "android_standalone") return;
    setRtttlBusy(true);
    try {
      const res = await apiClient.request<RtttlParseResult>("/api/gcode-studio/melodies/parse-rtttl", {
        method: "POST",
        body: { rtttl: rtttlInput.trim(), volume_pct: 70, tempo_scale: 1.0, transpose_semitones: 0 },
      });
      setRtttlResult(res);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setRtttlBusy(false);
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
            { key: "parallel_preheat", label: t("gcode.parallel_preheat") },
            { key: "nozzle_wipe", label: t("gcode.nozzle_wipe") },
            { key: "vibration_sweep", label: t("gcode.vibration_sweep") },
            { key: "anti_ooze_tip", label: t("gcode.anti_ooze_tip") },
            { key: "ams_unload_end", label: t("gcode.ams_unload_end") },
            { key: "wait_bed_cool", label: t("gcode.wait_bed_cool") },
            { key: "post_fan_cool_90s", label: t("gcode.post_fan_cool_90s") },
            { key: "end_lamp_blink", label: t("gcode.end_lamp_blink") },
            { key: "present_print", label: t("gcode.present_print") },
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
              disabled={!selectedFile || analyzing}
              onClick={() => void handleAnalyzeFile()}
              data-testid="btn-gcode-analyze-file"
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-sky-500/15 hover:bg-sky-500/25 text-sky-400 border border-sky-500/30 text-xs font-semibold disabled:opacity-40"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              {analyzing ? t("gcode.xray_analyzing") : t("gcode.xray_btn")}
            </button>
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

        {analysisResult?.analysis && (
          <div
            className="p-3 rounded-xl bg-sky-500/10 border border-sky-500/30 text-xs space-y-2"
            data-testid="gcode-xray-result"
          >
            <div className="font-bold text-sky-400 flex items-center gap-1.5">
              <ShieldCheck className="w-4 h-4" />
              {t("gcode.xray_title")} — {analysisResult.filename}
            </div>
            <div className="flex flex-wrap gap-3 font-mono text-[11px] text-slate-300">
              {analysisResult.analysis.weight_g != null && (
                <span>{Number(analysisResult.analysis.weight_g).toFixed(1)} g</span>
              )}
              {analysisResult.analysis.total_time && <span>{String(analysisResult.analysis.total_time)}</span>}
              {analysisResult.analysis.cost_pln != null && (
                <span>{Number(analysisResult.analysis.cost_pln).toFixed(2)} PLN</span>
              )}
              {analysisResult.analysis.nozzle_temp && !String(analysisResult.analysis.nozzle_temp).startsWith("?") && (
                <span>
                  Nozzle{" "}
                  {String(analysisResult.analysis.nozzle_temp).includes("°")
                    ? String(analysisResult.analysis.nozzle_temp)
                    : `${String(analysisResult.analysis.nozzle_temp)}°C`}
                </span>
              )}
              {analysisResult.analysis.bed_temp && !String(analysisResult.analysis.bed_temp).startsWith("?") && (
                <span>
                  Bed{" "}
                  {String(analysisResult.analysis.bed_temp).includes("°")
                    ? String(analysisResult.analysis.bed_temp)
                    : `${String(analysisResult.analysis.bed_temp)}°C`}
                </span>
              )}
              {analysisResult.analysis.layers != null && (
                <span>Layers: {String(analysisResult.analysis.layers)}</span>
              )}
              <span className={analysisResult.analysis.m622_balanced ? "text-emerald-400" : "text-red-400"}>
                M622: {analysisResult.analysis.m622_balanced ? "OK" : "ERR"}
              </span>
            </div>
            {Array.isArray(analysisResult.analysis.warnings) && analysisResult.analysis.warnings.length > 0 && (
              <ul className="text-[11px] text-amber-300 list-disc pl-4 space-y-0.5">
                {analysisResult.analysis.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {patchResult?.download_url && (
          <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs">
            <span className="font-mono text-emerald-400 truncate">
              {patchResult.output_filename || "SpoolPilot_Wizard.gcode.3mf"}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {patchResult.download_token &&
                (dashboard?.lan_mode?.ftps_available || Boolean(dashboard?.printer_config?.ip_address)) && (
                  <button
                    type="button"
                    data-testid="btn-gcode-lan-send-print"
                    onClick={async () => {
                      const canStart = dashboard?.lan_mode?.tier === "lan_unlocked";
                      try {
                        await apiClient.request("/api/lan/sdcard/print-wizard-token", {
                          method: "POST",
                          body: {
                            download_token: patchResult.download_token,
                            start_print: canStart,
                            plate_index: 1,
                            use_ams: Boolean(config.ams_load !== false),
                            bed_leveling: String(config.abl_mode || "checkbox") !== "skip",
                            flow_cali: String(config.flow_cal_mode || "skip") !== "skip",
                            vibration_cali: Boolean(config.vibration_sweep),
                          },
                          timeoutMs: 90000,
                        });
                        addToast(
                          canStart ? t("lan.wizard_send_print") : t("lan.wizard_upload_only"),
                          "success",
                        );
                      } catch (err) {
                        addToast(err instanceof Error ? err.message : t("common.error"), "error");
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 text-white font-semibold"
                  >
                    <Play className="w-3.5 h-3.5" />
                    {dashboard?.lan_mode?.tier === "lan_unlocked"
                      ? t("lan.wizard_send_print")
                      : t("lan.wizard_upload_only")}
                  </button>
                )}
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
          </div>
        )}
      </div>

      {/* Saved Custom Wizard Templates & Custom RTTTL Melody Composer */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
          <h2 className="font-bold text-sm flex items-center gap-2">
            <BookmarkPlus className="w-4 h-4 text-bambu-500" />
            {t("gcode.templates_title")}
          </h2>
          <form onSubmit={(e) => void handleSaveTemplate(e)} className="flex gap-2">
            <input
              value={templateName}
              onChange={(e) => setTemplateName(e.target.value)}
              placeholder={t("gcode.template_name_placeholder")}
              data-testid="gcode-template-name-input"
              className="flex-1 px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border text-xs"
            />
            <button
              type="submit"
              disabled={!templateName.trim() || savingTemplate}
              data-testid="btn-gcode-save-template"
              className="px-3 py-1.5 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold disabled:opacity-40"
            >
              {t("gcode.template_save")}
            </button>
          </form>
          {templates.length === 0 ? (
            <div className="text-xs text-slate-400">{t("gcode.template_empty")}</div>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {templates.map((tpl) => (
                <div
                  key={tpl.name}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border text-xs"
                >
                  <button
                    type="button"
                    onClick={() => {
                      const merged = { ...config, ...tpl.config };
                      setConfig(merged);
                      void runPreview(merged);
                    }}
                    className="font-medium hover:text-bambu-400"
                  >
                    {tpl.name}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDeleteTemplate(tpl.name)}
                    className="p-0.5 text-slate-400 hover:text-red-400"
                    title={t("spools.delete")}
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
          <h2 className="font-bold text-sm flex items-center gap-2">
            <Music className="w-4 h-4 text-sky-400" />
            {t("gcode.rtttl_title")}
          </h2>
          <form onSubmit={(e) => void handleParseRtttl(e)} className="flex gap-2">
            <input
              value={rtttlInput}
              onChange={(e) => setRtttlInput(e.target.value)}
              placeholder={t("gcode.rtttl_placeholder")}
              data-testid="gcode-rtttl-input"
              className="flex-1 px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border text-xs font-mono"
            />
            <button
              type="submit"
              disabled={!rtttlInput.trim() || rtttlBusy}
              data-testid="btn-gcode-parse-rtttl"
              className="px-3 py-1.5 rounded-xl bg-sky-500 hover:bg-sky-600 text-white text-xs font-semibold disabled:opacity-40"
            >
              {t("gcode.rtttl_convert")}
            </button>
          </form>
          {rtttlResult?.gcode && (
            <div className="space-y-1.5" data-testid="gcode-rtttl-result">
              <div className="flex items-center justify-between text-[11px] font-mono text-slate-400">
                <span>
                  {rtttlResult.name || "M1006"} • {rtttlResult.notes_count ?? 0} notes
                  {rtttlResult.duration_sec ? ` • ${Number(rtttlResult.duration_sec).toFixed(1)}s` : ""}
                </span>
                <button
                  type="button"
                  onClick={() => void copyText(rtttlResult.gcode || "")}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-bambu-500/15 text-bambu-400 font-semibold"
                >
                  <Copy className="w-3 h-3" />
                  {t("gcode.rtttl_copy")}
                </button>
              </div>
              <pre className="p-2 rounded-lg bg-slate-950 text-sky-300 text-[10px] font-mono overflow-auto max-h-24 whitespace-pre-wrap">
                {rtttlResult.gcode}
              </pre>
            </div>
          )}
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
