import { ProfileButton, StudioProfileEditor } from "../components/StudioProfileEditor";
import { studioText } from "../i18n/studio";
import { inspectLocalFile, printerFamily, studioPrinter, type StudioPlate } from "../standalone/studioFile";
import { StudioSummary } from "../components/StudioSummary";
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
  FolderOpen,
  RefreshCw,
  Edit3,
  RotateCcw,
  GitCompare,
  X,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";
import { getNativeBridge } from "../platform/androidBridge";

interface AuditIssue {
  level: "error" | "warning" | "info";
  code: string;
  field: string;
  message_pl: string;
  message_en: string;
}

interface WizardAudit {
  ok: boolean;
  severity: "ok" | "warning" | "error";
  issues: AuditIssue[];
  stats?: Record<string, unknown>;
}

interface WizardPreviewResult {
  fallback_template?: boolean;
  ok: boolean;
  machine_start_gcode: string;
  machine_end_gcode: string;
  orig_start?: string;
  orig_end?: string;
  before_layer_change_gcode?: string;
  timelapse_gcode?: string;
  saved_sec?: number;
  est_waste_saved_g?: number;
  safety_warnings?: string[];
  changes?: string[];
  flow_cal_status?: string;
  ams_ok?: boolean;
  balance_ok?: boolean;
  mesh_ok?: boolean;
  nozzle_heat_ok?: boolean;
  audit?: WizardAudit;
}

interface UserPrinterProfile {
  name: string;
  path: string;
}

interface WizardCatalogResponse {
  ok?: boolean;
  available_printers?: string[];
  user_printer_profiles?: UserPrinterProfile[];
  wizard_melody_options?: string[];
  wizard_templates?: Record<string, Record<string, unknown>>;
  bambu_studio_installed?: boolean;
  bambu_studio_running?: boolean;
}

interface WizardLoadProfileResponse {
  ok?: boolean;
  config?: Record<string, unknown>;
  notes?: string[];
  editing_path?: string;
  raw_gcodes?: {
    machine_start_gcode?: string;
    machine_end_gcode?: string;
    before_layer_change_gcode?: string;
    time_lapse_gcode?: string;
  };
  audit?: WizardAudit;
  bambu_running?: boolean;
}

type DiffLine = { kind: "same" | "add" | "del" | "skip"; text: string };

function computeCompactDiff(orig: string, next: string): DiffLine[] {
  const a = (orig || "").replace(/\r\n/g, "\n").split("\n");
  const b = (next || "").replace(/\r\n/g, "\n").split("\n");
  const raw: DiffLine[] = [];
  if (a.length * b.length > 180000) {
    a.forEach((text) => raw.push({ kind: "del", text }));
    b.forEach((text) => raw.push({ kind: "add", text }));
  } else {
    const m = a.length;
    const n = b.length;
    const dp: Uint16Array[] = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
    for (let i = m - 1; i >= 0; i--) {
      for (let j = n - 1; j >= 0; j--) {
        dp[i]![j] = a[i] === b[j] ? dp[i + 1]![j + 1]! + 1 : Math.max(dp[i + 1]![j]!, dp[i]![j + 1]!);
      }
    }
    let i = 0;
    let j = 0;
    while (i < m && j < n) {
      if (a[i] === b[j]) {
        raw.push({ kind: "same", text: a[i]! });
        i++;
        j++;
      } else if (dp[i + 1]![j]! >= dp[i]![j + 1]!) {
        raw.push({ kind: "del", text: a[i]! });
        i++;
      } else {
        raw.push({ kind: "add", text: b[j]! });
        j++;
      }
    }
    while (i < m) raw.push({ kind: "del", text: a[i++]! });
    while (j < n) raw.push({ kind: "add", text: b[j++]! });
  }
  const changed = new Set<number>();
  raw.forEach((line, idx) => {
    if (line.kind !== "same") {
      for (let k = Math.max(0, idx - 2); k <= Math.min(raw.length - 1, idx + 2); k++) {
        changed.add(k);
      }
    }
  });
  if (changed.size === 0) return [];
  const compact: DiffLine[] = [];
  let skipping = false;
  raw.forEach((line, idx) => {
    if (changed.has(idx)) {
      skipping = false;
      compact.push(line);
    } else if (!skipping) {
      skipping = true;
      compact.push({ kind: "skip", text: "···" });
    }
  });
  return compact;
}

interface PatchFileResult {
  ok?: boolean;
  output_filename?: string;
  plate_indices?: number[];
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
    plate_indices?: number[];
    plate_index?: number;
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
  "Bambu Lab A1 mini 0.8 nozzle",
  "Bambu Lab A1 0.4 nozzle",
  "Bambu Lab P1S 0.4 nozzle",
  "Bambu Lab P1P 0.4 nozzle",
  "Bambu Lab X1 Carbon 0.4 nozzle",
  "Bambu Lab H2D 0.4 nozzle",
];

const BUILD_PLATES = [
  "Textured PEI Plate (Teksturowana)",
  "Smooth PEI / High Temp Plate (Gładka)",
  "Bambu Cool Plate SuperTack",
  "Bambu Cool Plate",
  "Zamiennik PEO / PEY / Holo (Bez QR)",
];

const FLUSH_OPTIONS = [
  "100 mm (fabryczny)",
  "50 mm (połowa)",
  "25 mm (Poop Saver)",
  "10 mm (minimum)",
];

const PEI_Z_OFFSETS = ["-0.04", "-0.02", "0.00", "+0.02", "+0.04"];
const ZHOP_HEIGHTS = ["factory", "0", "0.2", "0.4", "0.6", "0.8", "1", "1.2"];
const ZHOP_TYPES = ["factory", "Auto Lift", "Spiral Lift", "Slope Lift", "Normal Lift"];
const ZHOP_ABOVE_OPTS = ["0", "0.16", "0.2", "0.4", "0.6", "1"];

type ZhopPresetId = "factory" | "spiral_04" | "slope_04" | "overhang_06" | "safe_08" | "mini_02" | "off";

const ZHOP_PRESETS: Record<ZhopPresetId, { z_hop_height: string; z_hop_type: string; z_hop_above: string; z_hop_below: string }> = {
  factory: { z_hop_height: "factory", z_hop_type: "factory", z_hop_above: "0", z_hop_below: "0" },
  spiral_04: { z_hop_height: "0.4", z_hop_type: "Spiral Lift", z_hop_above: "0.2", z_hop_below: "0" },
  slope_04: { z_hop_height: "0.4", z_hop_type: "Slope Lift", z_hop_above: "0.2", z_hop_below: "0" },
  overhang_06: { z_hop_height: "0.6", z_hop_type: "Spiral Lift", z_hop_above: "0.2", z_hop_below: "0" },
  safe_08: { z_hop_height: "0.8", z_hop_type: "Normal Lift", z_hop_above: "0.2", z_hop_below: "0" },
  mini_02: { z_hop_height: "0.2", z_hop_type: "Spiral Lift", z_hop_above: "0.16", z_hop_below: "0" },
  off: { z_hop_height: "0", z_hop_type: "Auto Lift", z_hop_above: "0", z_hop_below: "0" },
};

const DEFAULT_MELODY_OPTIONS = ["Fabryczna Bambu", "Cisza (Mute)"];

export const GcodeWizardScreen: React.FC = () => {
  const [editingProfile, setEditingProfile] = useState(false);
  const language = useAppStore(s => s.settings.language);
  const display = (text: string) => studioText(text, language);
  const t = useAppStore((s) => s.t);
  const transportMode = useAppStore((s) => s.transportMode);
  const pairing = useAppStore((s) => s.pairing);
  const setTab = useAppStore((s) => s.setTab);
  const addToast = useAppStore((s) => s.addToast);
  const dashboard = useAppStore((s) => s.dashboard);

  const nozzle = useAppStore(s => s.live.printer_info?.stable_nozzle_diameter);
  const [printerModels, setPrinterModels] = useState<string[]>(DEFAULT_PRINTER_MODELS);
  const [userProfiles, setUserProfiles] = useState<UserPrinterProfile[]>([]);
  const [selectedUserProfile, setSelectedUserProfile] = useState<string>("");
  const [editingPath, setEditingPath] = useState<string | null>(null);
  const [loadedNotes, setLoadedNotes] = useState<string[]>([]);
  const [bambuRunning, setBambuRunning] = useState<boolean>(false);
  const [loadingProfile, setLoadingProfile] = useState<boolean>(false);
  const [closingBambu, setClosingBambu] = useState<boolean>(false);
  const [manualEditMode, setManualEditMode] = useState<boolean>(false);
  const [manualStart, setManualStart] = useState<string>("");
  const [manualEnd, setManualEnd] = useState<string>("");
  const [showDiff, setShowDiff] = useState<boolean>(false);
  const [melodyOptions, setMelodyOptions] = useState<string[]>(DEFAULT_MELODY_OPTIONS);
  const [starterTemplates, setStarterTemplates] = useState<Record<string, Record<string, unknown>>>({});
  const [slicerInstalled, setSlicerInstalled] = useState<boolean>(false);

  const [config, setConfig] = useState<Record<string, unknown>>({
    base_printer: studioPrinter(dashboard?.printer_config?.model, DEFAULT_PRINTER_MODELS, nozzle),
    profile_name: studioPrinter(dashboard?.printer_config?.model, DEFAULT_PRINTER_MODELS, nozzle) + " - SpoolPilot Wizard",
    build_plate: "Textured PEI Plate (Teksturowana)",
    ams_load: true,
    flush_amount: "25 mm (Poop Saver)",
    parallel_preheat: true,
    bed_heat_soak: false,
    abl_mode: "checkbox",
    flow_cal_mode: "skip",
    vibration_sweep: false,
    nozzle_wipe: false,
    prime_line: "short",
    pei_z_offset: "-0.02",
    tangle_detect: true,
    plate_detect: true,
    clump_detect: false,
    spaghetti_detect: true,
    motor_noise_cancel: true,
    logo_lamp: true,
    clear_timelapse: false,
    start_sound: false,
    start_melody: "Cisza (Mute)",
    start_melody_volume: 100,
    end_sound: true,
    end_melody: "Fabryczna Bambu",
    end_melody_volume: 100,
    ams_unload_end: true,
    anti_ooze_tip: true,
    end_bed_mode: "off",
    wait_bed_cool: false,
    wait_bed_cool_temp: "39",
    wait_bed_cool_sec: 0,
    post_fan_cool_90s: false,
    slow_anneal_cooldown: false,
    end_lamp_blink: false,
    end_showcase_pose: false,
    present_print: true,
    auto_eject: false,
    layer2_speed: "100%",
    z_hop_height: "factory",
    z_hop_type: "factory",
    z_hop_above: "0",
    z_hop_below: "0",
  });

  const updateWizField = (key: string, val: unknown) => {
    setConfig((prev) => {
      const next: Record<string, unknown> = { ...prev, [key]: val };
      if (key === "base_printer" && prev.profile_name === prev.base_printer + " - SpoolPilot Wizard") {
        next.profile_name = val + " - SpoolPilot Wizard";
      } else if (key === "start_melody") {
        next.start_sound = val !== "Cisza (Mute)";
      } else if (key === "end_melody") {
        next.end_sound = val !== "Cisza (Mute)";
      } else if (key === "auto_eject" && Boolean(val)) {
        next.present_print = false;
        next.end_showcase_pose = false;
        next.end_bed_mode = "off";
      } else if (key === "present_print" && Boolean(val)) {
        next.auto_eject = false;
        next.end_showcase_pose = false;
      } else if (key === "end_showcase_pose" && Boolean(val)) {
        next.auto_eject = false;
        next.present_print = false;
      } else if ((key === "wait_bed_cool" || key === "slow_anneal_cooldown") && Boolean(val)) {
        next.end_bed_mode = "off";
      }
      return next;
    });
  };

  const [preview, setPreview] = useState<WizardPreviewResult | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [loading, setLoading] = useState(false);
  const [savingSlicer, setSavingSlicer] = useState(false);

  // .3mf / .gcode file patcher + X-Ray analyzer state
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [patching, setPatching] = useState(false);
  const [patchResult, setPatchResult] = useState<PatchFileResult | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<FileAnalysisResult | null>(null);

  const defaultPrice = useAppStore(s => s.settings.default_cost_per_kg);
  const [rate, setRate] = useState(String(defaultPrice ?? 60));
  const [plates, setPlates] = useState<StudioPlate[]>([]);
  const [plate, setPlate] = useState(0);
  const [reading, setReading] = useState(false);
  const [sending, setSending] = useState(false);
  const [fileError, setFileError] = useState("");
  const requestId = useRef(0);
  const previewId = useRef(0);
  const invalidRate = rate === "" || !(Number(rate) >= 0 && Number(rate) <= 100000);
  const printerKey = dashboard?.printer_config?.serial_number;
  const model = dashboard?.printer_config?.model;
  const differentPrinter = !!model && (!printerFamily(model) || printerFamily(model) !== printerFamily(String(config.base_printer)));
  const configStamp = useRef(config);
  useEffect(() => {
    configStamp.current = config;
    setPatchResult(null);
  }, [config]);
  useEffect(() => {
    setPatchResult(null);
    setAnalysisResult(null);
    requestId.current++;
    setReading(false);
    setPatching(false);
    setAnalyzing(false);
  }, [transportMode, printerKey, model]);

  const chooseFile = async (file: File | null) => {
    const id = ++requestId.current;
    setSelectedFile(file);
    setPatchResult(null);
    setAnalysisResult(null);
    setFileError("");
    setPlates([]);
    setPlate(0);
    if (!file) return;
    setReading(true);
    try {
      const results = await inspectLocalFile(file);
      if (id !== requestId.current) return;
      setPlates(results);
      setPlate(results[0]?.plate ?? 0);
    } catch (e) {
      if (id !== requestId.current) return;
      const code = e instanceof Error ? e.message : "";
      setFileError(t(code === "LARGE" ? "gcode.too_large" : code === "UNSLICED" ? "gcode.unsliced" : "gcode.invalid_file"));
    } finally { if (id === requestId.current) setReading(false); }
  };

  const filePicker = <input ref={fileInputRef} type="file" accept=".3mf,.gcode" data-testid="gcode-file-input"
    disabled={patching || sending || analyzing}
    onChange={e => void chooseFile(e.target.files?.[0] ?? null)}
    className="block min-w-0 max-w-full text-xs text-slate-600 dark:text-slate-300 file:mr-2 file:py-2 file:px-3 file:rounded-lg file:border file:border-slate-300 dark:file:border-cockpit-border file:bg-slate-200 dark:file:bg-cockpit-card file:text-slate-800 dark:file:text-slate-100 file:text-xs file:font-semibold" />;
  const fileSummary = <>
    {reading && <p role="status">{t("gcode.xray_analyzing")}</p>}
    {fileError && <p role="alert" className="text-sm text-orange-600 dark:text-orange-300">{fileError}</p>}
    <StudioSummary busy={sending || analyzing || patching} plates={plates} selection={plate} select={n => {
      setPlate(n);
      setAnalysisResult(null);
    }} rate={rate} setRate={v => { setRate(v); setAnalysisResult(null); }} />
  </>;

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

  const refreshCatalogMeta = async () => {
    if (transportMode === "android_standalone") return;
    try {
      const cat = await apiClient.request<WizardCatalogResponse>("/api/gcode-studio/catalog");
      const up = Array.isArray(cat.user_printer_profiles) ? cat.user_printer_profiles : [];
      setUserProfiles(up);
      setSelectedUserProfile((prev) => (prev && up.some((u) => u.path === prev) ? prev : up[0]?.path || ""));
      setBambuRunning(Boolean(cat.bambu_studio_running));
      setSlicerInstalled(Boolean(cat.bambu_studio_installed));
    } catch {
      // optional refresh
    }
  };

  const runPreview = async (cfgToSend: Record<string, unknown>) => {
    if (transportMode === "android_standalone") return;
    const id = ++previewId.current;
    setLoading(true);
    try {
      const res = await apiClient.request<WizardPreviewResult>("/api/gcode-studio/wizard/preview", {
        method: "POST",
        body: { config: cfgToSend },
      });
      if (id === previewId.current) {
        setPreview(res);
        setManualStart(res.machine_start_gcode || "");
        setManualEnd(res.machine_end_gcode || "");
      }
    } catch (err) {
      if (id === previewId.current) addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      if (id === previewId.current) setLoading(false);
    }
  };

  const handleLoadUserProfile = async (jsonPath: string) => {
    if (!jsonPath || transportMode === "android_standalone") return;
    setLoadingProfile(true);
    try {
      const res = await apiClient.request<WizardLoadProfileResponse>("/api/gcode-studio/wizard/load-profile", {
        method: "POST",
        body: { json_path: jsonPath },
      });
      const loadedCfg: Record<string, unknown> = { ...(res.config || {}) };
      if (loadedCfg.post_fan_cool_90s && !loadedCfg.wait_bed_cool) {
        loadedCfg.wait_bed_cool = true;
        loadedCfg.wait_bed_cool_temp = "90s";
      }
      loadedCfg.post_fan_cool_90s = false;
      const baseP = String(loadedCfg.base_printer || "");
      if (baseP) {
        setPrinterModels((prev) => (prev.includes(baseP) ? prev : [baseP, ...prev]));
      }
      setConfig(loadedCfg);
      const resolvedPath = res.editing_path || jsonPath;
      setEditingPath(resolvedPath);
      setSelectedUserProfile(resolvedPath);
      setLoadedNotes(Array.isArray(res.notes) ? res.notes : []);
      setBambuRunning(Boolean(res.bambu_running));
      setManualEditMode(false);
      await runPreview(loadedCfg);
      addToast(`${t("gcode.editing_banner")}: ${String(loadedCfg.profile_name || "")}`, "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setLoadingProfile(false);
    }
  };

  const handleDetachProfile = () => {
    setEditingPath(null);
    setLoadedNotes([]);
    setManualEditMode(false);
    setConfig((prev) => ({
      ...prev,
      profile_name: `${String(prev.base_printer || printerModels[0])} - SpoolPilot Wizard`,
    }));
  };

  const handleCloseBambuStudio = async () => {
    if (transportMode !== "pc_local") return;
    setClosingBambu(true);
    try {
      await apiClient.request("/api/gcode-studio/profiles/close-bambu", { method: "POST" });
      setBambuRunning(false);
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setClosingBambu(false);
    }
  };

  useEffect(() => {
    if (transportMode === "android_standalone") return;
    let cancelled = false;
    setCatalogLoading(true);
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
        const up = Array.isArray(cat.user_printer_profiles) ? cat.user_printer_profiles : [];
        setUserProfiles(up);
        setSelectedUserProfile((prev) => (prev && up.some((u) => u.path === prev) ? prev : up[0]?.path || ""));
        setBambuRunning(Boolean(cat.bambu_studio_running));
        const nextPrinter = studioPrinter(model, printers, nozzle);
        setPrinterModels(printers.includes(nextPrinter) ? printers : [nextPrinter, ...printers]);
        setMelodyOptions(melodies);
        if (cat.wizard_templates && typeof cat.wizard_templates === "object") {
          setStarterTemplates(cat.wizard_templates);
        }
        setSlicerInstalled(Boolean(cat.bambu_studio_installed));
        const next = { ...config, base_printer: nextPrinter, profile_name: nextPrinter + " - SpoolPilot Wizard" };
        setConfig(next);
        void runPreview(next);
      })
      .catch(() => {
        if (!cancelled) {
          const fallback = studioPrinter(dashboard?.printer_config?.model, DEFAULT_PRINTER_MODELS, nozzle);
          const next = { ...config, base_printer: fallback, profile_name: fallback + " - SpoolPilot Wizard" };
          setConfig(next);
          setPrinterModels([...new Set([fallback, ...DEFAULT_PRINTER_MODELS])]);
          void runPreview(next);
        }
      }).finally(() => { if (!cancelled) setCatalogLoading(false); });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [transportMode, printerKey, model]);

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
    const id = requestId.current;
    setAnalyzing(true);
    setAnalysisResult(null);
    try {
      const form = new FormData();
      form.append("price_per_kg_pln", rate);
      if (plate) form.append("plate_index", String(plate));
      form.append("file", selectedFile);
      const headers: Record<string, string> = {};
      const auth = transportMode === "android_paired" ? pairing.pairToken : apiClient.getDesktopRemoteToken();
      if (auth) headers.Authorization = `Bearer ${auth}`;
      const resp = await fetch(apiClient.resolveUrl("/api/gcode-studio/tools/analyze"), {
        method: "POST",
        headers,
        body: form,
      });
      const data = (await resp.json().catch(() => ({}))) as FileAnalysisResult;
      if (!resp.ok || data.ok === false) {
        throw new Error(data.detail || `HTTP ${resp.status}`);
      }
      if (id !== requestId.current) return;
      if (!data.analysis) throw new Error(t("gcode.invalid_file"));
      if (!plates.length && data.analysis.plate_indices?.length) {
        setPlates(data.analysis.plate_indices.map(n => ({ plate: n, grams: null, strands: [] })));
        setPlate(data.analysis.plate_index ?? 0);
        setFileError("");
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

  const handleSaveToSlicer = async (asCopy = false) => {
    if (transportMode !== "pc_local") return;
    setSavingSlicer(true);
    try {
      const overrideGcodes = manualEditMode
        ? { machine_start_gcode: manualStart, machine_end_gcode: manualEnd }
        : undefined;
      const res = await apiClient.request<{
        ok?: boolean;
        saved_paths?: string[];
        primary_path?: string;
        backup_names?: string[];
        bambu_running?: boolean;
      }>("/api/gcode-studio/wizard/save", {
        method: "POST",
        body: {
          config,
          editing_path: asCopy ? null : editingPath,
          override_gcodes: overrideGcodes,
        },
      });
      const count = res.saved_paths?.length || 1;
      const bakNote = res.backup_names && res.backup_names.length > 0 ? " (.bak)" : "";
      setBambuRunning(Boolean(res.bambu_running));
      if (!asCopy && res.primary_path) {
        setEditingPath(res.primary_path);
        setSelectedUserProfile(res.primary_path);
      }
      addToast(`${t("gcode.saved_slicer")} (${count})${bakNote}`, "success");
      void refreshCatalogMeta();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setSavingSlicer(false);
    }
  };

  const handlePatchFile = async () => {
    if (!selectedFile || transportMode === "android_standalone") return;
    const id = requestId.current;
    setPatching(true);
    setPatchResult(null);
    try {
      const form = new FormData();
      form.append("config_json", JSON.stringify(config));
      if (manualEditMode) {
        form.append(
          "override_gcodes_json",
          JSON.stringify({ machine_start_gcode: manualStart, machine_end_gcode: manualEnd }),
        );
      }
      form.append("dry_run", "false");
      form.append("file", selectedFile);

      const headers: Record<string, string> = {};
      const auth = transportMode === "android_paired" ? pairing.pairToken : apiClient.getDesktopRemoteToken();
      if (auth) headers.Authorization = `Bearer ${auth}`;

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
      if (id !== requestId.current || config !== configStamp.current) return;
      if (!data.download_url) throw new Error(t("gcode.invalid_file"));
      if (data.plate_indices?.length && !plates.length) {
        setPlates(data.plate_indices.map(n => ({ plate: n, grams: null, strands: [] })));
        setPlate(data.plate_indices[0]!);
      }
      setPatchResult(data);
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setPatching(false);
    }
  };

  const isA1Mini = /a1\s*mini/i.test(String(config.base_printer || ""));
  const ultraStartActive = config.ams_load === false;
  const clumpDisabledByTl = Boolean(config.clear_timelapse);

  // Local inspection stays read-only. Patching and dispatch require the PC.
  if (editingProfile) {
    return (
      <StudioProfileEditor
        close={() => setEditingProfile(false)}
        openInWizard={
          transportMode === "pc_local"
            ? (path) => {
                setEditingProfile(false);
                void handleLoadUserProfile(path);
              }
            : undefined
        }
      />
    );
  }
  if (transportMode === "android_standalone") {
    return (
      <div className="space-y-4 max-w-lg mx-auto">
        <section className="space-y-3 rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <h1 className="font-bold text-lg">{t("gcode.local_title")}</h1>
          <ProfileButton open={() => setEditingProfile(true)} />
          <p className="text-sm">{t("gcode.local_intro")}</p>
          {filePicker}
          {fileSummary}
        </section>
        <section
          className="space-y-3 rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border"
          data-testid="gcode-external-slicers-card"
        >
          <h2 className="font-bold text-sm flex items-center gap-2">
            <FileCode2 className="w-4 h-4 text-bambu-500" />
            {t("gcode.external_slicers_title")}
          </h2>
          <p className="text-xs text-slate-500 dark:text-cockpit-muted leading-relaxed">
            {t("gcode.external_slicers_desc")}
          </p>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              data-testid="btn-open-pocketslice"
              onClick={() => {
                const nb = getNativeBridge();
                if (nb?.openPocketSlice) {
                  nb.openPocketSlice();
                } else if (nb?.openExternalUrl) {
                  nb.openExternalUrl("https://github.com/pavel0009/PocketSlice");
                } else {
                  window.open("https://github.com/pavel0009/PocketSlice", "_blank", "noopener,noreferrer");
                }
              }}
              className="px-4 py-2 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold transition-colors"
            >
              {t("gcode.open_pocketslice")}
            </button>
            <button
              type="button"
              data-testid="btn-open-plateful"
              onClick={() => {
                const nb = getNativeBridge();
                if (nb?.openExternalUrl) {
                  nb.openExternalUrl("https://github.com/YwVeEiS/Plateful");
                } else {
                  window.open("https://github.com/YwVeEiS/Plateful", "_blank", "noopener,noreferrer");
                }
              }}
              className="px-4 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card hover:bg-slate-200 dark:hover:bg-cockpit-border text-xs font-semibold border border-slate-300 dark:border-cockpit-border transition-colors"
            >
              {t("gcode.open_plateful")}
            </button>
          </div>
        </section>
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
          <ProfileButton open={() => setEditingProfile(true)} />
          {transportMode === "pc_local" && (
            <>
              <button
                type="button"
                disabled={savingSlicer || catalogLoading}
                onClick={() => void handleSaveToSlicer(false)}
                data-testid="btn-gcode-save-slicer"
                title={slicerInstalled ? "" : "Bambu Studio / OrcaSlicer"}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border hover:border-bambu-500 text-xs font-semibold disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5 text-bambu-500" />
                {savingSlicer
                  ? t("common.loading")
                  : editingPath
                    ? t("gcode.overwrite_profile_btn")
                    : t("gcode.save_slicer_btn")}
              </button>
              {editingPath && (
                <button
                  type="button"
                  disabled={savingSlicer || catalogLoading}
                  onClick={() => void handleSaveToSlicer(true)}
                  data-testid="btn-gcode-save-copy"
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border hover:border-sky-500 text-xs font-semibold disabled:opacity-50"
                >
                  <Copy className="w-3.5 h-3.5 text-sky-400" />
                  {t("gcode.save_copy_btn")}
                </button>
              )}
            </>
          )}
          <button
            type="button"
            disabled={loading || catalogLoading}
            onClick={() => void runPreview(config)}
            data-testid="btn-gcode-generate"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            {loading ? t("common.loading") : t("gcode.generate")}
          </button>
        </div>
      </div>

      {/* Real Load & Edit Existing Bambu Studio Printer Profile Card */}
      {transportMode === "pc_local" && (userProfiles.length > 0 || slicerInstalled || editingPath) && (
        <section
          data-testid="gcode-load-profile-card"
          className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="font-bold text-sm flex items-center gap-2">
                <FolderOpen className="w-4 h-4 text-bambu-500" />
                {t("gcode.load_profile_title")}
              </h2>
              <p className="text-xs text-slate-500 dark:text-cockpit-muted mt-0.5 leading-relaxed">
                {t("gcode.load_profile_hint")}
              </p>
            </div>
            <button
              type="button"
              onClick={() => void refreshCatalogMeta()}
              title={t("common.refresh")}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border hover:border-bambu-500 text-xs font-semibold"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              {t("common.refresh")}
            </button>
          </div>

          {userProfiles.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <select
                data-testid="select-gcode-user-profile"
                value={selectedUserProfile}
                onChange={(e) => setSelectedUserProfile(e.target.value)}
                className="flex-1 min-w-[220px] px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border text-xs"
              >
                <option value="">{t("gcode.load_profile_select")}</option>
                {userProfiles.map((up) => (
                  <option key={up.path} value={up.path}>
                    {up.name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                data-testid="btn-gcode-load-profile"
                disabled={!selectedUserProfile || loadingProfile || catalogLoading}
                onClick={() => void handleLoadUserProfile(selectedUserProfile)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold disabled:opacity-50"
              >
                <FolderOpen className="w-3.5 h-3.5" />
                {loadingProfile ? t("common.loading") : t("gcode.load_profile_btn")}
              </button>
            </div>
          )}

          {bambuRunning && (
            <div className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-700 dark:text-amber-300">
              <span className="flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                {t("gcode.studio_running_warn")}
              </span>
              <button
                type="button"
                disabled={closingBambu}
                onClick={() => void handleCloseBambuStudio()}
                className="px-2.5 py-1 rounded-lg bg-amber-500 hover:bg-amber-600 text-white font-semibold disabled:opacity-50"
              >
                {closingBambu ? t("common.loading") : t("gcode.close_studio_btn")}
              </button>
            </div>
          )}

          {editingPath && (
            <div
              data-testid="gcode-editing-banner"
              className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs space-y-1.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-semibold text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5 [overflow-wrap:anywhere]">
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                  {t("gcode.editing_banner")}: <span className="font-mono">{String(config.profile_name || "")}</span>
                </div>
                <button
                  type="button"
                  onClick={handleDetachProfile}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/80 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border hover:border-slate-500 text-xs font-semibold"
                >
                  <X className="w-3 h-3" />
                  {t("gcode.new_profile_btn")}
                </button>
              </div>
              {loadedNotes.length > 0 && (
                <ul className="text-[11px] text-emerald-800 dark:text-emerald-200 list-disc pl-4 space-y-0.5">
                  {loadedNotes.map((n, idx) => (
                    <li key={idx}>{display(n)}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </section>
      )}

      {preview?.fallback_template && (
        <p data-testid="studio-fallback" className="text-sm text-amber-700 dark:text-amber-300">{t("gcode.fallback")}</p>
      )}
      {/* Wizard Controls */}
      <fieldset disabled={catalogLoading || patching || sending} className="min-w-0 rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-5">
        {/* Built-in Quick Starter Templates */}
        {Object.keys(starterTemplates).length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 pb-3 border-b border-slate-200 dark:border-cockpit-border" data-testid="gcode-starter-templates">
            <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-400 mr-1">
              {t("gcode.quick_starters")}:
            </span>
            {Object.entries(starterTemplates).map(([name, tplCfg]) => (
              <button
                key={name}
                type="button"
                onClick={() => {
                  const merged = {
                    ...config,
                    ...tplCfg,
                    base_printer: config.base_printer || tplCfg.base_printer,
                    profile_name: config.profile_name,
                  };
                  setConfig(merged);
                  void runPreview(merged);
                }}
                className="px-2.5 py-1 rounded-lg text-xs font-medium bg-slate-100 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border hover:border-bambu-500/60 hover:text-bambu-400 transition-colors"
              >
                {display(name)}
              </button>
            ))}
          </div>
        )}

        {/* Core Machine & Calibration Selects */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-sm">
          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.printer_model")}</span>
            <select data-testid="studio-printer"
              value={String(config.base_printer || printerModels[0])}
              onChange={(e) => updateWizField("base_printer", e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {printerModels.map((m) => (
                <option key={m} value={m}>
                  {display(m)}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.plate_type")}</span>
            <select
              value={String(config.build_plate || BUILD_PLATES[0])}
              onChange={(e) => updateWizField("build_plate", e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {BUILD_PLATES.map((p) => (
                <option key={p} value={p}>
                  {display(p)}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("work.abl")}</span>
            <select
              value={String(config.abl_mode || "checkbox")}
              onChange={(e) => updateWizField("abl_mode", e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="checkbox">{t("gcode.abl_checkbox")}</option>
              <option value="skip">{t("gcode.abl_skip")}</option>
              <option value="force">{t("gcode.abl_force")}</option>
            </select>
            <span className="block text-[11px] leading-snug text-slate-500 dark:text-cockpit-muted">
              {t("gcode.desc_abl_mode")}
            </span>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("work.flow")}</span>
            <select
              value={String(config.flow_cal_mode || "skip")}
              onChange={(e) => updateWizField("flow_cal_mode", e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="skip">{t("gcode.flow_skip")}</option>
              <option value="checkbox">{t("gcode.flow_checkbox")}</option>
              <option value="force">{t("gcode.flow_force")}</option>
            </select>
            <span className="block text-[11px] leading-snug text-slate-500 dark:text-cockpit-muted">
              {t("gcode.desc_flow_cal_mode")}
            </span>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.flush_amount")}</span>
            <select
              value={String(config.flush_amount || "25 mm (Poop Saver)")}
              onChange={(e) => updateWizField("flush_amount", e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {FLUSH_OPTIONS.map((f) => (
                <option key={f} value={f}>
                  {display(f)}
                </option>
              ))}
            </select>
            <span className="block text-[11px] leading-snug text-slate-500 dark:text-cockpit-muted">
              {t("gcode.desc_flush_amount")}
            </span>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.prime_line")}</span>
            <select
              value={String(config.prime_line || "short")}
              onChange={(e) => updateWizField("prime_line", e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="short">{t("gcode.prime_short")}</option>
              <option value="factory">{t("gcode.prime_factory")}</option>
              <option value="none">{t("gcode.prime_none")}</option>
            </select>
            <span className="block text-[11px] leading-snug text-slate-500 dark:text-cockpit-muted">
              {t("gcode.desc_prime_line")}
            </span>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.pei_z_offset")}</span>
            <select
              data-testid="select-pei-z-offset"
              value={String(config.pei_z_offset || "-0.02")}
              onChange={(e) => updateWizField("pei_z_offset", e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {PEI_Z_OFFSETS.map((z) => (
                <option key={z} value={z}>
                  {z} mm
                </option>
              ))}
            </select>
            <span className="block text-[11px] leading-snug text-slate-500 dark:text-cockpit-muted">
              {t("gcode.desc_pei_z_offset")}
            </span>
          </label>

          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("gcode.layer2_speed")}</span>
            <select
              data-testid="select-layer2-speed"
              value={String(config.layer2_speed || "100%")}
              onChange={(e) => updateWizField("layer2_speed", e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="100%">{t("gcode.speed_100")}</option>
              <option value="50%">{t("gcode.speed_50")}</option>
              <option value="124%">{t("gcode.speed_124")}</option>
              <option value="166%">{t("gcode.speed_166")}</option>
            </select>
            <span className="block text-[11px] leading-snug text-slate-500 dark:text-cockpit-muted">
              {t("gcode.desc_layer2_speed")}
            </span>
          </label>
        </div>

        {/* Section 1: Start & Sensors */}
        <details open className="pt-3 border-t border-slate-200 dark:border-cockpit-border space-y-2.5" data-testid="gcode-sec-start-sensors">
          <summary className="text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-300 cursor-pointer select-none">
            🚀 {t("gcode.sec_start_sensors")}
          </summary>
          {ultraStartActive && (
            <p className="text-xs px-3 py-2 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300">
              {t("gcode.ultra_start_notice")}
            </p>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 pt-2 text-xs">
            {[
              { key: "ams_load", label: t("gcode.ams_load"), desc: t("gcode.desc_ams_load"), amsOnly: false, x1cOnly: false },
              { key: "parallel_preheat", label: t("gcode.parallel_preheat"), desc: t("gcode.desc_parallel_preheat"), amsOnly: true, x1cOnly: false },
              { key: "bed_heat_soak", label: t("gcode.bed_heat_soak"), desc: t("gcode.desc_bed_heat_soak"), amsOnly: true, x1cOnly: false },
              { key: "vibration_sweep", label: t("gcode.vibration_sweep"), desc: t("gcode.desc_vibration_sweep"), amsOnly: true, x1cOnly: false },
              { key: "nozzle_wipe", label: t("gcode.nozzle_wipe"), desc: t("gcode.desc_nozzle_wipe"), amsOnly: true, x1cOnly: false },
              { key: "tangle_detect", label: t("gcode.tangle_detect"), desc: t("gcode.desc_tangle_detect"), amsOnly: true, x1cOnly: false },
              { key: "plate_detect", label: t("gcode.plate_detect"), desc: t("gcode.desc_plate_detect"), amsOnly: true, x1cOnly: false },
              { key: "clump_detect", label: t("gcode.clump_detect"), desc: t("gcode.desc_clump_detect"), amsOnly: false, x1cOnly: false },
              { key: "spaghetti_detect", label: t("gcode.spaghetti_detect"), desc: t("gcode.desc_spaghetti_detect"), amsOnly: true, x1cOnly: true },
              { key: "motor_noise_cancel", label: t("gcode.motor_noise_cancel"), desc: t("gcode.desc_motor_noise_cancel"), amsOnly: true, x1cOnly: false },
              { key: "logo_lamp", label: t("gcode.logo_lamp"), desc: t("gcode.desc_logo_lamp"), amsOnly: true, x1cOnly: true },
              { key: "clear_timelapse", label: t("gcode.clear_timelapse"), desc: t("gcode.desc_clear_timelapse"), amsOnly: false, x1cOnly: false },
            ].map((opt) => {
              const dimmed = (ultraStartActive && opt.amsOnly) || (opt.key === "clump_detect" && clumpDisabledByTl);
              const disabledOpt = opt.key === "clump_detect" && clumpDisabledByTl;
              return (
                <label
                  key={opt.key}
                  className={`flex items-start gap-2.5 p-2.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border ${
                    disabledOpt ? "cursor-not-allowed opacity-50" : dimmed ? "cursor-pointer opacity-55" : "cursor-pointer"
                  }`}
                >
                  <input
                    type="checkbox"
                    data-testid={`chk-wiz-${opt.key}`}
                    disabled={disabledOpt}
                    checked={disabledOpt ? false : Boolean(config[opt.key])}
                    onChange={(e) => updateWizField(opt.key, e.target.checked)}
                    className="accent-bambu-500 rounded mt-0.5 shrink-0"
                  />
                  <span className="min-w-0 space-y-0.5">
                    <span className="flex flex-wrap items-center gap-1.5 font-medium leading-snug">
                      <span>{opt.label}</span>
                      {isA1Mini && opt.x1cOnly && (
                        <span className="px-1.5 py-0.2 rounded bg-slate-200 dark:bg-slate-800 text-[10px] font-semibold text-slate-600 dark:text-slate-300">
                          {t("gcode.a1m_only_x1c")}
                        </span>
                      )}
                    </span>
                    <span className="block text-[11px] leading-snug text-slate-500 dark:text-cockpit-muted">
                      {disabledOpt ? t("gcode.clump_needs_tl") : opt.desc}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
        </details>

        {/* Section 2: Z-Hop & Extruder Clearance */}
        <details open className="pt-3 border-t border-slate-200 dark:border-cockpit-border space-y-3" data-testid="gcode-sec-zhop">
          <summary className="text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-300 cursor-pointer select-none">
            🔼 {t("gcode.sec_zhop")}
          </summary>
          <div className="flex flex-wrap gap-1.5 pt-2">
            {(
              [
                { id: "factory", label: t("gcode.zhop_preset_factory") },
                { id: "spiral_04", label: t("gcode.zhop_preset_spiral04") },
                { id: "slope_04", label: t("gcode.zhop_preset_slope04") },
                { id: "overhang_06", label: t("gcode.zhop_preset_overhang06") },
                { id: "safe_08", label: t("gcode.zhop_preset_safe08") },
                { id: "mini_02", label: t("gcode.zhop_preset_mini02") },
                { id: "off", label: t("gcode.zhop_preset_off") },
              ] as const
            ).map((zp) => {
              const p = ZHOP_PRESETS[zp.id];
              const isActive =
                String(config.z_hop_height || "factory") === p.z_hop_height &&
                (p.z_hop_height === "0" || String(config.z_hop_type || "factory") === p.z_hop_type);
              return (
                <button
                  key={zp.id}
                  type="button"
                  data-testid={`btn-zhop-${zp.id}`}
                  onClick={() => setConfig((prev) => ({ ...prev, ...p }))}
                  className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition-colors ${
                    isActive
                      ? "bg-bambu-500/20 border-bambu-500 text-bambu-400"
                      : "bg-slate-100 dark:bg-cockpit-card border-slate-200 dark:border-cockpit-border hover:border-bambu-500/50"
                  }`}
                >
                  {zp.label}
                </button>
              );
            })}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-sm">
            <label className="space-y-1">
              <span className="text-xs text-slate-400">{t("gcode.zhop_height")}</span>
              <select
                data-testid="select-zhop-height"
                value={String(config.z_hop_height ?? "factory")}
                onChange={(e) => updateWizField("z_hop_height", e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              >
                {ZHOP_HEIGHTS.map((h) => (
                  <option key={h} value={h}>
                    {h === "factory" ? t("gcode.zhop_preset_factory") : h === "0" ? t("gcode.zhop_preset_off") : `${h} mm`}
                  </option>
                ))}
              </select>
            </label>

            <label className={`space-y-1 ${String(config.z_hop_height) === "0" ? "opacity-50" : ""}`}>
              <span className="text-xs text-slate-400">{t("gcode.zhop_type")}</span>
              <select
                data-testid="select-zhop-type"
                disabled={String(config.z_hop_height) === "0"}
                value={String(config.z_hop_type ?? "factory")}
                onChange={(e) => updateWizField("z_hop_type", e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border disabled:opacity-60"
              >
                {ZHOP_TYPES.map((zt) => (
                  <option key={zt} value={zt}>
                    {zt === "factory" ? t("gcode.zhop_preset_factory") : display(zt)}
                  </option>
                ))}
              </select>
            </label>

            <label className={`space-y-1 ${String(config.z_hop_height) === "0" ? "opacity-50" : ""}`}>
              <span className="text-xs text-slate-400">{t("gcode.zhop_above")}</span>
              <select
                disabled={String(config.z_hop_height) === "0"}
                value={String(config.z_hop_above ?? "0")}
                onChange={(e) => updateWizField("z_hop_above", e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border disabled:opacity-60"
              >
                {ZHOP_ABOVE_OPTS.map((a) => (
                  <option key={a} value={a}>
                    {a === "0" ? "0 mm" : `> ${a} mm`}
                  </option>
                ))}
              </select>
            </label>

            <label className={`space-y-1 ${String(config.z_hop_height) === "0" ? "opacity-50" : ""}`}>
              <span className="text-xs text-slate-400">{t("gcode.zhop_below")}</span>
              <input
                type="number"
                min={0}
                max={350}
                step={1}
                disabled={String(config.z_hop_height) === "0"}
                value={Number(config.z_hop_below || 0)}
                onChange={(e) =>
                  updateWizField("z_hop_below", String(Math.max(0, Math.min(350, Number(e.target.value || 0)))))
                }
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border disabled:opacity-60"
              />
            </label>
          </div>
        </details>

        {/* Section 3: Melodies, Cooling & End G-code */}
        <details open className="pt-3 border-t border-slate-200 dark:border-cockpit-border space-y-3" data-testid="gcode-sec-melodies-end">
          <summary className="text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-300 cursor-pointer select-none">
            🎵 {t("gcode.sec_melodies_end")}
          </summary>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 pt-2 text-sm">
            <label className="space-y-1">
              <span className="text-xs text-slate-400 flex items-center gap-1">
                <Music className="w-3 h-3 text-bambu-500" />
                {t("gcode.start_melody")}
              </span>
              <select
                data-testid="select-start-melody"
                value={String(config.start_melody || "Cisza (Mute)")}
                onChange={(e) => updateWizField("start_melody", e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              >
                {melodyOptions.map((m) => (
                  <option key={m} value={m}>
                    {display(m)}
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-xs text-slate-400 flex justify-between">
                <span>{t("gcode.start_volume")}</span>
                <span className="font-mono text-bambu-400">{Number(config.start_melody_volume ?? 100)}%</span>
              </span>
              <input
                type="range"
                min={10}
                max={100}
                step={5}
                value={Number(config.start_melody_volume ?? 100)}
                onChange={(e) => updateWizField("start_melody_volume", Number(e.target.value))}
                className="w-full accent-bambu-500 mt-2"
              />
            </label>

            <label className="space-y-1">
              <span className="text-xs text-slate-400 flex items-center gap-1">
                <Music className="w-3 h-3 text-sky-400" />
                {t("gcode.end_melody")}
              </span>
              <select
                data-testid="select-end-melody"
                value={String(config.end_melody || "Fabryczna Bambu")}
                onChange={(e) => updateWizField("end_melody", e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              >
                {melodyOptions.map((m) => (
                  <option key={m} value={m}>
                    {display(m)}
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-xs text-slate-400 flex justify-between">
                <span>{t("gcode.end_volume")}</span>
                <span className="font-mono text-sky-400">{Number(config.end_melody_volume ?? 100)}%</span>
              </span>
              <input
                type="range"
                min={10}
                max={100}
                step={5}
                value={Number(config.end_melody_volume ?? 100)}
                onChange={(e) => updateWizField("end_melody_volume", Number(e.target.value))}
                className="w-full accent-sky-500 mt-2"
              />
            </label>

            <label
              className={`space-y-1 ${
                Boolean(config.wait_bed_cool) || Boolean(config.slow_anneal_cooldown) || Boolean(config.auto_eject)
                  ? "opacity-50"
                  : ""
              }`}
            >
              <span className="text-xs text-slate-400">{t("gcode.end_bed_mode")}</span>
              <select
                data-testid="select-end-bed-mode"
                disabled={
                  Boolean(config.wait_bed_cool) || Boolean(config.slow_anneal_cooldown) || Boolean(config.auto_eject)
                }
                value={String(config.end_bed_mode || "off")}
                onChange={(e) => updateWizField("end_bed_mode", e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border disabled:opacity-60"
              >
                <option value="off">{t("gcode.end_bed_off")}</option>
                <option value="warm_55">{t("gcode.end_bed_warm55")}</option>
                <option value="warm_70">{t("gcode.end_bed_warm70")}</option>
              </select>
            </label>

            <label className={`space-y-1 ${config.wait_bed_cool ? "" : "opacity-50"}`}>
              <span className="text-xs text-slate-400">{t("gcode.bed_cool_temp")}</span>
              <select
                data-testid="select-bed-cool-temp"
                disabled={!config.wait_bed_cool}
                value={String(config.wait_bed_cool_temp || "39")}
                onChange={(e) => updateWizField("wait_bed_cool_temp", e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border disabled:opacity-60"
              >
                <option value="90s">{t("work.express")}</option>
                <option value="45">≤ 45°C</option>
                <option value="42">≤ 42°C</option>
                <option value="39">≤ 39°C</option>
                <option value="35">≤ 35°C</option>
              </select>
            </label>

            <label className={`space-y-1 ${config.wait_bed_cool ? "" : "opacity-50"}`}>
              <span className="text-xs text-slate-400">{t("gcode.cool_custom_sec")}</span>
              <input
                type="number"
                min={0}
                max={1800}
                step={15}
                disabled={!config.wait_bed_cool}
                value={Number(config.wait_bed_cool_sec || 0)}
                onChange={(e) => updateWizField("wait_bed_cool_sec", Number(e.target.value || 0))}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border disabled:opacity-60"
              />
            </label>

            {transportMode === "pc_local" && (
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("gcode.profile_name")}</span>
                <input
                  type="text"
                  value={String(config.profile_name || "")}
                  onChange={(e) => updateWizField("profile_name", e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 pt-1 text-xs">
            {[
              { key: "ams_unload_end", label: t("gcode.ams_unload_end"), desc: t("gcode.desc_ams_unload_end") },
              { key: "anti_ooze_tip", label: t("gcode.anti_ooze_tip"), desc: t("gcode.desc_anti_ooze_tip") },
              { key: "present_print", label: t("gcode.present_print"), desc: t("gcode.desc_present_print") },
              { key: "wait_bed_cool", label: t("gcode.wait_bed_cool"), desc: t("gcode.desc_wait_bed_cool") },
              { key: "slow_anneal_cooldown", label: t("gcode.slow_anneal"), desc: t("gcode.desc_slow_anneal") },
              { key: "end_lamp_blink", label: t("gcode.end_lamp_blink"), desc: t("gcode.desc_end_lamp_blink") },
              { key: "end_showcase_pose", label: t("gcode.showcase_pose"), desc: t("gcode.desc_end_showcase_pose") },
              { key: "auto_eject", label: t("gcode.auto_eject"), desc: t("gcode.desc_auto_eject") },
            ].map((opt) => (
              <label
                key={opt.key}
                className="flex items-start gap-2.5 p-2.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border cursor-pointer"
              >
                <input
                  type="checkbox"
                  data-testid={`chk-wiz-${opt.key}`}
                  checked={Boolean(config[opt.key])}
                  onChange={(e) => updateWizField(opt.key, e.target.checked)}
                  className="accent-bambu-500 rounded mt-0.5 shrink-0"
                />
                <span className="min-w-0 space-y-0.5">
                  <span className="block font-medium leading-snug">{opt.label}</span>
                  <span className="block text-[11px] leading-snug text-slate-500 dark:text-cockpit-muted">
                    {opt.desc}
                  </span>
                </span>
              </label>
            ))}
          </div>
        </details>
      </fieldset>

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
            {filePicker}
            <button
              type="button"
              disabled={!selectedFile || sending || reading || analyzing || patching || invalidRate}
              onClick={() => void handleAnalyzeFile()}
              data-testid="btn-gcode-analyze-file"
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-sky-500/15 hover:bg-sky-500/25 text-sky-400 border border-sky-500/30 text-xs font-semibold disabled:opacity-40"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              {analyzing ? t("gcode.xray_analyzing") : t("gcode.xray_btn")}
            </button>
            <button
              type="button"
              disabled={!selectedFile || sending || reading || analyzing || patching || catalogLoading}
              onClick={() => void handlePatchFile()}
              data-testid="btn-gcode-patch-file"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold disabled:opacity-40"
            >
              <Upload className="w-3.5 h-3.5" />
              {catalogLoading ? t("common.loading") : patching ? t("gcode.patching") : t("gcode.patch_file_btn")}
            </button>
          </div>
        </div>

        {fileSummary}
        {analysisResult?.analysis && (
          <div
            className="p-3 rounded-xl bg-sky-500/10 border border-sky-500/30 text-xs space-y-2"
            data-testid="gcode-xray-result"
          >
            <div className="font-bold text-sky-700 dark:text-sky-400 flex items-center gap-1.5 [overflow-wrap:anywhere]">
              <ShieldCheck className="w-4 h-4" />
              {t("gcode.xray_title")} — {analysisResult.filename}
            </div>
            <div className="flex flex-wrap gap-3 font-mono text-[11px] text-slate-700 dark:text-slate-300">
              {analysisResult.analysis.weight_g != null && (
                <span>{Number(analysisResult.analysis.weight_g).toFixed(2)} g</span>
              )}
              {analysisResult.analysis.total_time && <span>{String(analysisResult.analysis.total_time)}</span>}
              {analysisResult.analysis.cost_pln != null && (
                <span>{Number(analysisResult.analysis.cost_pln).toFixed(2)} PLN</span>
              )}
              {analysisResult.analysis.nozzle_temp && !String(analysisResult.analysis.nozzle_temp).startsWith("?") && (
                <span>
                  {t("dash.nozzle")}{" "}
                  {String(analysisResult.analysis.nozzle_temp).includes("°")
                    ? String(analysisResult.analysis.nozzle_temp)
                    : `${String(analysisResult.analysis.nozzle_temp)}°C`}
                </span>
              )}
              {analysisResult.analysis.bed_temp && !String(analysisResult.analysis.bed_temp).startsWith("?") && (
                <span>
                  {t("dash.bed")}{" "}
                  {String(analysisResult.analysis.bed_temp).includes("°")
                    ? String(analysisResult.analysis.bed_temp)
                    : `${String(analysisResult.analysis.bed_temp)}°C`}
                </span>
              )}
              {analysisResult.analysis.layers != null && (
                <span>{t("gcode.layers_count")} · {String(analysisResult.analysis.layers)}</span>
              )}
              <span className={analysisResult.analysis.m622_balanced ? "text-emerald-400" : "text-red-400"}>
                M622: {analysisResult.analysis.m622_balanced ? "OK" : "ERR"}
              </span>
            </div>
            {Array.isArray(analysisResult.analysis.warnings) && analysisResult.analysis.warnings.length > 0 && (
              <ul className="text-[11px] text-amber-300 list-disc pl-4 space-y-0.5">
                {analysisResult.analysis.warnings.map((w, i) => (
                  <li key={i}>{display(w)}</li>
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
              {differentPrinter && <p role="alert" className="text-amber-600">{t("gcode.wrong_model")}</p>}
              {!differentPrinter && patchResult.download_token && patchResult.plate_indices?.includes(plate) &&
                (dashboard?.lan_mode?.ftps_available || Boolean(dashboard?.printer_config?.ip_address)) && (
                  <button
                    type="button"
                    disabled={sending || patching || reading || analyzing}
                    data-testid="btn-gcode-lan-send-print"
                    onClick={async () => {
                      const canStart = dashboard?.lan_mode?.tier === "lan_unlocked";
                      if (canStart && !window.confirm(t("gcode.confirm_plate") + " #" + plate + " · " + dashboard?.printer_config?.name + "?")) return;
                      setSending(true);
                      try {
                        await apiClient.request("/api/lan/sdcard/print-wizard-token", {
                          method: "POST",
                          body: {
                            download_token: patchResult.download_token,
                            expected_printer_id: dashboard?.printer_config?.id,
                            expected_serial: printerKey,
                            start_print: canStart,
                            plate_index: plate,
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
                      } finally { setSending(false); }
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
              disabled={!templateName.trim() || savingTemplate || catalogLoading}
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
                      if (catalogLoading || patching || sending) return;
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
                  {rtttlResult.name || "M1006"} • {rtttlResult.notes_count ?? 0} {t("work.notes")}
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
      {preview && (() => {
        const auditIssues = preview.audit?.issues || [];
        const hasDupIssue = auditIssues.some((iss) => /dup/i.test(iss.code));
        const hasAuditErrors = auditIssues.some((iss) => iss.level === "error");
        const activeStart = manualEditMode ? manualStart : (preview.machine_start_gcode || "");
        const activeEnd = manualEditMode ? manualEnd : (preview.machine_end_gcode || "");
        const startDiff = showDiff && preview.orig_start ? computeCompactDiff(preview.orig_start, activeStart) : [];
        const endDiff = showDiff && preview.orig_end ? computeCompactDiff(preview.orig_end, activeEnd) : [];
        const warningTexts = Array.from(
          new Set([
            ...(preview.safety_warnings || []).map((w) => display(w)),
            ...auditIssues
              .filter((iss) => iss.level !== "info")
              .map((iss) => (language === "pl" ? iss.message_pl : iss.message_en)),
          ]),
        );
        return (
          <>
            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-start gap-2.5 text-sm">
                  {hasAuditErrors || warningTexts.length > 0 ? (
                    <>
                      <AlertTriangle className={`w-5 h-5 shrink-0 mt-0.5 ${hasAuditErrors ? "text-red-400" : "text-amber-400"}`} />
                      <div>
                        <div className={`font-bold ${hasAuditErrors ? "text-red-500 dark:text-red-400" : "text-amber-600 dark:text-amber-400"}`}>
                          {t("gcode.conflicts")}
                        </div>
                        <ul className="text-xs text-amber-700 dark:text-amber-300 list-disc pl-4 mt-1 space-y-0.5">
                          {warningTexts.map((w, i) => (
                            <li key={i}>{w}</li>
                          ))}
                        </ul>
                      </div>
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
                      <span className="font-medium text-emerald-600 dark:text-emerald-400">{t("gcode.no_conflicts")}</span>
                    </>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
                  {preview.saved_sec ? (
                    <span className="px-2.5 py-1 rounded-lg bg-bambu-500/15 text-bambu-500 dark:text-bambu-400">
                      -{Math.round(preview.saved_sec)} s
                    </span>
                  ) : null}
                  {preview.est_waste_saved_g ? (
                    <span className="px-2.5 py-1 rounded-lg bg-sky-500/15 text-sky-600 dark:text-sky-400">
                      -{preview.est_waste_saved_g.toFixed(1)} g
                    </span>
                  ) : null}
                </div>
              </div>

              {/* Compact A1 Mini Hardware & Syntax Verification Badges */}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-200 dark:border-cockpit-border">
                <div className="flex flex-wrap gap-1.5 text-[11px] font-mono">
                  {[
                    { label: "AMS M620/M621", ok: preview.ams_ok !== false },
                    { label: "M622/M623", ok: preview.balance_ok !== false },
                    { label: "Mesh G29.2 S1", ok: preview.mesh_ok !== false },
                    { label: "Nozzle M109", ok: preview.nozzle_heat_ok !== false },
                    { label: hasDupIssue ? t("gcode.audit_dups") : t("gcode.audit_no_dups"), ok: !hasDupIssue },
                  ].map((b) => (
                    <span
                      key={b.label}
                      className={`px-2 py-0.5 rounded-lg border ${
                        b.ok
                          ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-600 dark:text-emerald-400"
                          : "bg-red-500/10 border-red-500/30 text-red-600 dark:text-red-400"
                      }`}
                    >
                      {b.ok ? "✓" : "✗"} {b.label}
                    </span>
                  ))}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    data-testid="btn-gcode-toggle-diff"
                    onClick={() => setShowDiff((v) => !v)}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold border transition-colors ${
                      showDiff
                        ? "bg-violet-500/15 border-violet-500/40 text-violet-500 dark:text-violet-300"
                        : "bg-slate-100 dark:bg-cockpit-card border-slate-300 dark:border-cockpit-border hover:border-violet-500"
                    }`}
                  >
                    <GitCompare className="w-3.5 h-3.5" />
                    {showDiff ? t("gcode.hide_diff_btn") : t("gcode.show_diff_btn")}
                  </button>
                  <button
                    type="button"
                    data-testid="btn-gcode-edit-raw"
                    onClick={() => {
                      if (!manualEditMode) {
                        setManualStart(preview.machine_start_gcode || "");
                        setManualEnd(preview.machine_end_gcode || "");
                      }
                      setManualEditMode((v) => !v);
                    }}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold border transition-colors ${
                      manualEditMode
                        ? "bg-amber-500/15 border-amber-500/40 text-amber-600 dark:text-amber-300"
                        : "bg-slate-100 dark:bg-cockpit-card border-slate-300 dark:border-cockpit-border hover:border-bambu-500"
                    }`}
                  >
                    <Edit3 className="w-3.5 h-3.5" />
                    {t("gcode.edit_raw_btn")}
                  </button>
                  {manualEditMode && (
                    <button
                      type="button"
                      onClick={() => {
                        setManualStart(preview.machine_start_gcode || "");
                        setManualEnd(preview.machine_end_gcode || "");
                        setManualEditMode(false);
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border hover:border-slate-500"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      {t("gcode.reset_generated_btn")}
                    </button>
                  )}
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="font-bold text-sm">{t("gcode.start_gcode")}</h3>
                  <button
                    type="button"
                    onClick={() => void copyText(activeStart)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs bg-bambu-500/15 text-bambu-400 font-semibold"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    {t("gcode.copy_start")}
                  </button>
                </div>
                {showDiff && startDiff.length > 0 ? (
                  <pre className="p-3 rounded-xl bg-slate-950 text-[11px] font-mono overflow-auto max-h-80 whitespace-pre-wrap">
                    {startDiff.map((ln, idx) => (
                      <div
                        key={idx}
                        className={
                          ln.kind === "add"
                            ? "text-emerald-300 bg-emerald-500/15 px-1"
                            : ln.kind === "del"
                              ? "text-red-300 bg-red-500/15 px-1 line-through opacity-80"
                              : ln.kind === "skip"
                                ? "text-slate-500 py-0.5 select-none"
                                : "text-slate-300 px-1"
                        }
                      >
                        {ln.kind === "add" ? "+ " : ln.kind === "del" ? "- " : ln.kind === "skip" ? "" : "  "}
                        {ln.text}
                      </div>
                    ))}
                  </pre>
                ) : manualEditMode ? (
                  <textarea
                    data-testid="textarea-gcode-start"
                    rows={14}
                    value={manualStart}
                    onChange={(e) => setManualStart(e.target.value)}
                    className="w-full p-3 rounded-xl bg-slate-950 text-emerald-300 text-[11px] font-mono border border-amber-500/40 focus:outline-none focus:border-amber-400"
                  />
                ) : (
                  <pre className="p-3 rounded-xl bg-slate-950 text-emerald-300 text-[11px] font-mono overflow-auto max-h-80 whitespace-pre-wrap">
                    {activeStart}
                  </pre>
                )}
              </div>

              <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="font-bold text-sm">{t("gcode.end_gcode")}</h3>
                  <button
                    type="button"
                    onClick={() => void copyText(activeEnd)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs bg-bambu-500/15 text-bambu-400 font-semibold"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    {t("gcode.copy_end")}
                  </button>
                </div>
                {showDiff && endDiff.length > 0 ? (
                  <pre className="p-3 rounded-xl bg-slate-950 text-[11px] font-mono overflow-auto max-h-80 whitespace-pre-wrap">
                    {endDiff.map((ln, idx) => (
                      <div
                        key={idx}
                        className={
                          ln.kind === "add"
                            ? "text-emerald-300 bg-emerald-500/15 px-1"
                            : ln.kind === "del"
                              ? "text-red-300 bg-red-500/15 px-1 line-through opacity-80"
                              : ln.kind === "skip"
                                ? "text-slate-500 py-0.5 select-none"
                                : "text-slate-300 px-1"
                        }
                      >
                        {ln.kind === "add" ? "+ " : ln.kind === "del" ? "- " : ln.kind === "skip" ? "" : "  "}
                        {ln.text}
                      </div>
                    ))}
                  </pre>
                ) : manualEditMode ? (
                  <textarea
                    data-testid="textarea-gcode-end"
                    rows={14}
                    value={manualEnd}
                    onChange={(e) => setManualEnd(e.target.value)}
                    className="w-full p-3 rounded-xl bg-slate-950 text-sky-300 text-[11px] font-mono border border-amber-500/40 focus:outline-none focus:border-amber-400"
                  />
                ) : (
                  <pre className="p-3 rounded-xl bg-slate-950 text-sky-300 text-[11px] font-mono overflow-auto max-h-80 whitespace-pre-wrap">
                    {activeEnd}
                  </pre>
                )}
              </div>
            </div>

            {Array.isArray(preview.changes) && preview.changes.length > 0 && (
              <div className="flex flex-wrap gap-1.5" data-testid="gcode-preview-changes">
                {preview.changes.map((chg, idx) => (
                  <span
                    key={idx}
                    className="px-2 py-0.5 rounded-lg text-[11px] font-mono bg-bambu-500/10 text-bambu-400 border border-bambu-500/20"
                  >
                    ✓ {display(chg)}
                  </span>
                ))}
              </div>
            )}

            {Boolean(preview.before_layer_change_gcode && preview.before_layer_change_gcode.trim()) && (
              <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="font-bold text-sm">{t("gcode.before_layer_gcode")}</h3>
                  <button
                    type="button"
                    onClick={() => void copyText(preview.before_layer_change_gcode || "")}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs bg-violet-500/15 text-violet-400 font-semibold"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    {t("gcode.copy_layer")}
                  </button>
                </div>
                <pre className="p-3 rounded-xl bg-slate-950 text-violet-300 text-[11px] font-mono overflow-auto max-h-48 whitespace-pre-wrap">
                  {preview.before_layer_change_gcode}
                </pre>
              </div>
            )}
          </>
        );
      })()}
    </div>
  );
};
