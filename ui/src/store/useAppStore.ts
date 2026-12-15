import { create } from "zustand";
import type {
  ActivePrintFilament,
  AppSettings,
  CatalogColorEntry,
  DashboardPayload,
  DryingLog,
  Language,
  LivePrinterState,
  MaintenanceItem,
  PrintJob,
  PrinterConfig,
  RepairPreviewResponse,
  ShoppingItem,
  SlotView,
  Spool,
  SpoolTareEntry,
  TabId,
  ThemeMode,
  TransportMode,
} from "../types/domain";
import { translate, type I18nKey } from "../i18n";
import {
  attachAndroidBridgeHandler,
  getNativeBridge,
  mapLegacyTabName,
  parseQrPairingUri,
  type BufferedNativeEvent,
} from "../platform/androidBridge";
import {
  apiClient,
  enqueuePendingOp,
  loadLocalSnapshot,
  loadPendingOps,
  saveLocalSnapshot,
  type PairingConfig,
} from "../platform/transport";
import { parseBambuMqttPayload } from "../standalone/mqttEngine";
import { matchOrCreateBambuRfidSpool } from "../standalone/rfidAutoAdd";
import { computeSelfCalibratedWastePct, type EmaCalibrationResult } from "../standalone/accountingLocal";
import {
  computeStandaloneActiveSpoolInfo,
  findRunningCloudTask,
  reconcileFinishedCloudTasksOffline,
  type CloudTaskPayload,
} from "../standalone/cloudSync";

export interface ToastMessage {
  id: string;
  kind: "success" | "error" | "info";
  text: string;
}

export interface CloudSessionSnapshot {
  authenticated?: boolean;
  token?: string;
  uid?: string;
  email?: string;
  region?: string;
}

const DEFAULT_SETTINGS: AppSettings = {
  language: "en",
  ui_theme: "dark",
  currency: "PLN",
  default_cost_per_kg: 60,
  energy_cost_per_kwh: 1.15,
  energy_night_rate_kwh: 0.75,
  energy_night_tariff_enabled: false,
  energy_night_start: "22:00",
  energy_night_end: "06:00",
  energy_g12_midday_enabled: false,
  energy_g12_midday_start: "13:00",
  energy_g12_midday_end: "15:00",
  energy_g12_weekend_enabled: false,
  printer_avg_watts: 95,
  low_spool_threshold_g: 100,
  notify_low_spool: true,
  per_print_overhead_g: 1.5,
  dynamic_gcode_overhead: true,
  m983_flow_cal_overhead_g: 0.95,
  track_manual_load_purge: true,
  manual_load_purge_g: 1.0,
  use_density_correction: true,
  per_material_calibration: true,
  ams_change_waste_g: 0.1,
  waste_multiplier_pct: 2.0,
  auto_calibrate_waste_factor: true,
  waste_calibration_samples: 0,
  waste_last_calibrated_at: "",
  waste_last_drift_g: 0,
  auto_create_rfid_spools: true,
  voice_tts_enabled: false,
  notify_print_finish: true,
  notify_print_failed: true,
  notify_bed_cooled: true,
  bed_cooled_temp_c: 35,
  notify_drying_reminder: true,
  notify_maintenance_due: true,
  dry_days_pa_tpu: 3,
  dry_days_petg_abs: 7,
  dry_days_pla: 30,
  pei_wash_interval_prints: 15,
  prints_since_pei_wash: 0,
  maintenance_warn_before_hours: 5,
  bambu_cloud_region: "global",
  cloud_sync_enabled: true,
  cloud_sync_interval_sec: 60,
  backup_auto_enabled: true,
  backup_interval_hours: 24,
  last_backup_at: "",
  debug_logging: false,
  start_with_windows: true,
  close_to_tray: true,
  extra_reusable_spools: 0,
  reorder_lead_days: 5,
};

const DEFAULT_LIVE: LivePrinterState = {
  online: false,
  gcode_state: "IDLE",
  subtask_name: "",
  progress_pct: 0,
  current_layer: 0,
  total_layers: 0,
  remaining_minutes: 0,
  nozzle_temp: 0,
  nozzle_target: 0,
  bed_temp: 0,
  bed_target: 0,
  active_tray: null,
  active_print_filament: null,
};

/**
 * Unified persisted snapshot schema compatible with BOTH v10 UI and legacy v9 / Java
 * (`MainActivity.java`, `PrintProgressService.java`, `PrinterAppWidget.java`).
 */
interface PersistedSnapshot {
  // v10 keys
  dashboard?: DashboardPayload | null;
  spools?: Spool[];
  archivedSpools?: Spool[];
  prints?: PrintJob[];
  totalPrintsCount?: number;
  maintenance?: MaintenanceItem[];
  shoppingItems?: ShoppingItem[];
  dryingLogs?: DryingLog[];
  settings?: Partial<AppSettings>;
  cloudSession?: CloudSessionSnapshot | null;

  // v9 / Java NativeBridge / mobile bundle top-level keys
  archived_spools?: Spool[];
  slots?: SlotView[];
  maintenance_items?: MaintenanceItem[];
  shopping_items?: ShoppingItem[];
  drying_logs?: DryingLog[];
  printer?: (PrinterConfig & Partial<LivePrinterState>) | null;
  printer_config?: PrinterConfig | null;
  printers_list?: PrinterConfig[];
  cloud?: CloudSessionSnapshot | null;
  lan_base_url?: string;
  remote_base_url?: string;
  tailscale_url?: string;
  pc_pair_token?: string;
  mobile_pair_token?: string;
  has_configured_printer?: boolean;
  active_print_filament?: LivePrinterState["active_print_filament"];
  catalog_colors?: CatalogColorEntry[];
  spool_tares?: SpoolTareEntry[];
  deleted_cloud_task_ids?: string[];
}

interface PairClaimResponse {
  ok?: boolean;
  paired?: boolean;
  lan_base_url?: string;
  remote_base_url?: string;
  bundle?: PersistedSnapshot;
}

interface AppState {
  booted: boolean;
  loading: boolean;
  syncing: boolean;
  importingCloudHistory: boolean;
  qrScannerOpen: boolean;
  activeTab: TabId;
  transportMode: TransportMode;
  pairing: PairingConfig;
  pendingOpsCount: number;
  dashboard: DashboardPayload | null;
  live: LivePrinterState;
  spools: Spool[];
  archivedSpools: Spool[];
  slots: SlotView[];
  prints: PrintJob[];
  totalPrintsCount: number;
  deletedCloudTaskIds: string[];
  maintenance: MaintenanceItem[];
  shoppingItems: ShoppingItem[];
  dryingLogs: DryingLog[];
  catalogColors: CatalogColorEntry[];
  spoolTares: SpoolTareEntry[];
  settings: AppSettings;
  cloudSession: CloudSessionSnapshot | null;
  toasts: ToastMessage[];
  lastCloudTask: CloudTaskPayload | null;
  lastError: string | null;

  // Derived helpers
  t: (key: I18nKey) => string;

  // Actions
  setTab: (tab: TabId) => void;
  setQrScannerOpen: (open: boolean) => void;
  addToast: (text: string, kind?: "success" | "error" | "info") => void;
  dismissToast: (id: string) => void;
  boot: () => Promise<void>;
  refreshAll: (silent?: boolean) => Promise<void>;
  refreshSpools: (includeArchived?: boolean) => Promise<void>;
  refreshPrints: () => Promise<void>;
  refreshMaintenance: () => Promise<void>;
  refreshShopping: () => Promise<void>;
  refreshDryingLogs: () => Promise<void>;
  refreshCatalogs: () => Promise<void>;
  autoSyncAmsSlots: (unlockSlots?: boolean) => Promise<boolean>;
  syncMobileBundleFromPc: () => Promise<boolean>;
  syncBambuCloudStandalone: () => Promise<boolean>;
  importFullCloudHistory: () => Promise<number>;
  applyLocalSpoolCreate: (draft: Omit<Spool, "id" | "remaining_g" | "weight_used" | "is_rfid" | "archived">) => Spool;
  applyLocalSpoolUpdate: (spoolId: number, patch: Partial<Spool>) => void;
  applyLocalSpoolWeigh: (spoolId: number, grossWeightG: number) => EmaCalibrationResult | null;
  applyLocalSpoolFinish: (spoolId: number) => void;
  applyLocalSlotAssign: (amsId: number, slotId: number, spoolId: number | null) => void;
  applyLocalDryerStart: (spoolId: number, durationHours: number, tempC: number) => void;
  applyLocalDryerStop: (spoolId: number, complete?: boolean) => void;
  applyLocalRecordDrying: (spoolId: number, durationHours: number, tempC: number) => void;
  applyLocalDrySnooze: (spoolId: number, days: number) => void;
  applyLocalDeletePrint: (printId: number) => void;
  applyLocalPerformMaint: (maintId: number) => void;
  applyLocalRepair: (preview: RepairPreviewResponse) => void;
  applyLocalPrinterSave: (printer: Partial<PrinterConfig> & { serial_number: string }) => void;
  updateSettings: (patch: Partial<AppSettings>) => Promise<void>;
  setPairingAndConnect: (cfg: PairingConfig) => Promise<boolean>;
  claimQrPairing: (rawQrOrUrl: string) => Promise<boolean>;
  disconnectPc: () => void;
  hydrateFromBundle: (bundle: PersistedSnapshot, opts?: { persist?: boolean; startMqtt?: boolean }) => void;
  handleNativeEvent: (ev: BufferedNativeEvent) => void;
  persistSnapshot: () => void;
}

const emittedCloudHintKeys = new Set<string>();

let wsRef: WebSocket | null = null;
let wsReconnectTimer: ReturnType<typeof setTimeout> | null = null;
let pollTimer: ReturnType<typeof setInterval> | null = null;

function applyThemeAndLangToDom(theme: ThemeMode, lang: Language): void {
  if (typeof document === "undefined") return;
  document.documentElement.lang = lang;
  if (theme === "light") {
    document.documentElement.classList.remove("dark");
  } else {
    document.documentElement.classList.add("dark");
  }
}

function splitAndDedupeSpools(
  primarySpools?: Spool[],
  extraArchived?: Spool[],
): { active: Spool[]; archived: Spool[] } {
  const byId = new Map<number, Spool>();
  for (const sp of [...(extraArchived || []), ...(primarySpools || [])]) {
    if (sp && typeof sp.id === "number") {
      byId.set(sp.id, sp);
    }
  }
  const active: Spool[] = [];
  const archived: Spool[] = [];
  for (const sp of byId.values()) {
    if (sp.archived) archived.push(sp);
    else active.push(sp);
  }
  active.sort((a, b) => a.id - b.id);
  archived.sort((a, b) => b.id - a.id);
  return { active, archived };
}

function hydrateSlotSpools(slots: SlotView[], spools: Spool[]): SlotView[] {
  const byId = new Map<number, Spool>();
  for (const sp of spools) {
    byId.set(sp.id, sp);
  }
  return slots.map((sl) => {
    const sid = sl.spool?.id ?? sl.spool_id ?? null;
    const matched = sid != null ? byId.get(sid) ?? sl.spool ?? null : sl.spool ?? null;
    return {
      ...sl,
      spool_id: sid,
      spool: matched,
    };
  });
}

function mergeRecentPrintsIntoFull(existing: PrintJob[], recent: PrintJob[]): PrintJob[] {
  if (!recent.length) return existing;
  if (!existing.length) return recent;
  const byId = new Map<number, PrintJob>();
  for (const p of existing) byId.set(p.id, p);
  for (const p of recent) byId.set(p.id, p);
  return Array.from(byId.values()).sort((a, b) => {
    const ta = String(a.completed_at || a.started_at || a.created_at || "");
    const tb = String(b.completed_at || b.started_at || b.created_at || "");
    if (tb !== ta) return tb.localeCompare(ta);
    return b.id - a.id;
  });
}

function computeStatsFromPrints(prints: PrintJob[], activeSpools: Spool[], prCfg: PrinterConfig | null) {
  let completed = 0;
  let failed = 0;
  let totalGrams = 0;
  let totalCost = 0;
  let totalEnergy = 0;
  let totalKwh = 0;
  let totalSec = 0;
  for (const p of prints) {
    const st = String(p.status || "").toLowerCase();
    if (st.includes("fail") || st.includes("cancel")) failed += 1;
    else if (st.includes("complete") || st.includes("finish") || st === "success") completed += 1;
    totalGrams += Number(p.filament_grams || 0);
    totalCost += Number(p.cost_pln || 0);
    totalEnergy += Number(p.energy_cost_pln ?? p.energy_pln ?? 0);
    totalKwh += Number(p.energy_kwh || 0);
    totalSec += Number(p.duration_seconds || 0);
  }
  const totalHours = totalSec / 3600;
  const totalRem = activeSpools.reduce((acc, s) => acc + Math.max(0, Number(s.remaining_g || 0)), 0);
  return {
    total_prints: prints.length,
    completed_prints: completed,
    failed_prints: failed,
    total_grams: Math.round(totalGrams * 10) / 10,
    total_cost_pln: Math.round(totalCost * 100) / 100,
    total_energy_pln: Math.round(totalEnergy * 100) / 100,
    total_energy_kwh: Math.round(totalKwh * 100) / 100,
    combined_cost_pln: Math.round((totalCost + totalEnergy) * 100) / 100,
    total_hours: Math.round(totalHours * 10) / 10,
    motogodziny: Number(prCfg?.total_print_hours ?? totalHours),
    active_spools_count: activeSpools.length,
    total_remaining_grams: Math.round(totalRem * 10) / 10,
  };
}

export function normalizeActivePrintFilament(
  raw: ActivePrintFilament | null | undefined,
): ActivePrintFilament | null {
  if (!raw || typeof raw !== "object") return null;
  const spoolName = String(raw.spool_name || raw.spool_label || "").trim();
  const slotLabel = String(raw.active_slot_label || raw.slot_label || "").trim();
  const colorHex = String(raw.spool_color_hex || raw.hex || "#00AE42").trim();
  const beforeG = raw.before_print_g ?? raw.spool_before_g ?? raw.remaining_now_g;
  const nowG = raw.now_remaining_g ?? raw.spool_live_g ?? raw.remaining_now_g;
  const afterG = raw.after_print_g ?? raw.spool_after_g;
  const totalJobG = raw.total_job_g ?? raw.estimated_total_g ?? 0;
  const hasUsage =
    raw.has_usage_estimate !== undefined
      ? Boolean(raw.has_usage_estimate)
      : Number(totalJobG || 0) > 0 || Number(raw.used_so_far_g || 0) > 0;
  const risk = raw.risk_level ?? raw.runout_risk ?? "unknown";
  return {
    ...raw,
    spool_name: spoolName,
    spool_label: spoolName,
    active_slot_label: slotLabel,
    slot_label: slotLabel,
    spool_color_hex: colorHex,
    hex: colorHex,
    before_print_g: beforeG,
    spool_before_g: beforeG,
    now_remaining_g: nowG,
    spool_live_g: nowG,
    after_print_g: afterG,
    spool_after_g: afterG,
    total_job_g: totalJobG,
    estimated_total_g: totalJobG,
    has_usage_estimate: hasUsage,
    risk_level: risk,
    runout_risk: risk,
  };
}

export function normalizeLiveState(
  base: LivePrinterState,
  incoming: Partial<LivePrinterState> | null | undefined,
  explicitActiveFilament?: ActivePrintFilament | null,
): LivePrinterState {
  const merged = { ...base, ...(incoming || {}) };
  const isOnline = Boolean(
    incoming?.online ??
      incoming?.printer_online ??
      incoming?.connected ??
      incoming?.mqtt_connected ??
      incoming?.broker_connected ??
      incoming?.cloud_mqtt_connected ??
      incoming?.lan_connected ??
      base.online,
  );
  const lightState = Boolean(
    incoming?.chamber_light ?? incoming?.light_on ?? base.chamber_light ?? base.light_on ?? false,
  );
  const cooldownArmed = Boolean(
    incoming?.bed_cooldown_waiting ??
      incoming?.bed_cooldown_watch ??
      incoming?.bed_cooldown_armed ??
      base.bed_cooldown_waiting ??
      base.bed_cooldown_watch ??
      false,
  );
  const rawFil =
    explicitActiveFilament !== undefined
      ? explicitActiveFilament
      : incoming?.active_print_filament !== undefined
        ? incoming.active_print_filament
        : base.active_print_filament;
  return {
    ...merged,
    online: isOnline,
    printer_online: isOnline,
    mqtt_connected: Boolean(
      incoming?.mqtt_connected ??
        incoming?.broker_connected ??
        incoming?.cloud_mqtt_connected ??
        incoming?.lan_connected ??
        base.mqtt_connected,
    ),
    light_on: lightState,
    chamber_light: lightState,
    bed_cooldown_watch: cooldownArmed,
    bed_cooldown_waiting: cooldownArmed,
    bed_cooldown_armed: cooldownArmed,
    active_print_filament: normalizeActivePrintFilament(rawFil),
  };
}

export function maybeStartAndroidMqtt(
  printerCfg: PrinterConfig | null | undefined,
  cloud: CloudSessionSnapshot | null | undefined,
): void {
  const nb = getNativeBridge();
  if (!nb || typeof nb.startMqtt !== "function") return;
  const serial = String(printerCfg?.serial_number || "").trim();
  if (!serial) return;
  const token = String(cloud?.token || "").trim();
  const uid = String(cloud?.uid || "").trim();
  const region = String(cloud?.region || "global").trim().toLowerCase();
  if (token && uid) {
    const host = region === "china" || region === "cn" ? "cn.mqtt.bambulab.com" : "us.mqtt.bambulab.com";
    try {
      nb.startMqtt(host, 8883, `u_${uid}`, token, serial, "cloud");
      return;
    } catch {
      // ignore bridge errors
    }
  }
  const ip = String(printerCfg?.ip_address || "").trim();
  const accessCode = String(printerCfg?.access_code || "").trim();
  if (ip && accessCode) {
    try {
      nb.startMqtt(ip, 8883, "bblp", accessCode, serial, "lan");
    } catch {
      // ignore bridge errors
    }
  }
}

function loadBundledAndroidCatalogColors(): CatalogColorEntry[] {
  try {
    const nb = getNativeBridge();
    if (nb && typeof nb.loadBundledColorCatalog === "function") {
      const raw = nb.loadBundledColorCatalog();
      if (raw && raw.trim().startsWith("[")) {
        const parsed = JSON.parse(raw) as unknown;
        if (Array.isArray(parsed)) return parsed as CatalogColorEntry[];
      }
    }
  } catch {
    // ignore malformed bundled catalog
  }
  return [];
}

function hexToRgbTuple(hex?: string | null): [number, number, number] | null {
  const c = String(hex || "").replace(/^#/, "").trim();
  if (c.length < 6) return null;
  const r = parseInt(c.slice(0, 2), 16);
  const g = parseInt(c.slice(2, 4), 16);
  const b = parseInt(c.slice(4, 6), 16);
  if (Number.isNaN(r) || Number.isNaN(g) || Number.isNaN(b)) return null;
  return [r, g, b];
}

function findBestNonRfidSpoolMatch(
  spools: Spool[],
  occupiedSpoolIds: Set<number>,
  trayType: string,
  trayColor: string,
): Spool | null {
  const matTarget = String(trayType || "").trim().toUpperCase().split(/[\s-]/)[0] || "";
  const trayRgb = hexToRgbTuple(trayColor);
  if (!matTarget || !trayRgb) return null;

  let best: Spool | null = null;
  let bestDist = 65; // close RGB tolerance to prevent false auto-assignments
  for (const sp of spools) {
    if (sp.archived || occupiedSpoolIds.has(sp.id)) continue;
    const spMat = String(sp.material || "").trim().toUpperCase().split(/[\s-]/)[0] || "";
    if (spMat !== matTarget) continue;
    const spRgb = hexToRgbTuple(sp.rgba);
    if (!spRgb) continue;
    const dist = Math.hypot(spRgb[0] - trayRgb[0], spRgb[1] - trayRgb[1], spRgb[2] - trayRgb[2]);
    if (dist < bestDist) {
      bestDist = dist;
      best = sp;
    }
  }
  return best;
}

export const useAppStore = create<AppState>((set, get) => ({
  booted: false,
  loading: true,
  syncing: false,
  importingCloudHistory: false,
  qrScannerOpen: false,
  activeTab: "dashboard",
  transportMode: apiClient.getMode(),
  pairing: apiClient.getPairing(),
  pendingOpsCount: loadPendingOps().length,
  dashboard: null,
  live: DEFAULT_LIVE,
  spools: [],
  archivedSpools: [],
  slots: [],
  prints: [],
  totalPrintsCount: 0,
  deletedCloudTaskIds: [],
  maintenance: [],
  shoppingItems: [],
  dryingLogs: [],
  catalogColors: [],
  spoolTares: [],
  settings: DEFAULT_SETTINGS,
  cloudSession: null,
  toasts: [],
  lastCloudTask: null,
  lastError: null,

  t: (key: I18nKey) => {
    const lang = get().settings.language === "pl" ? "pl" : "en";
    return translate(lang, key);
  },

  setTab: (tab: TabId) => set({ activeTab: tab }),
  setQrScannerOpen: (open: boolean) => set({ qrScannerOpen: open }),

  addToast: (text, kind = "info") => {
    const id = `t_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
    set((s) => ({ toasts: [...s.toasts.slice(-3), { id, kind, text }] }));
    setTimeout(() => {
      get().dismissToast(id);
    }, 4500);
  },

  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),

  hydrateFromBundle: (bundle, opts) => {
    const cur = get();
    const { active, archived } = splitAndDedupeSpools(
      bundle.spools ?? cur.spools,
      bundle.archivedSpools ?? bundle.archived_spools ?? cur.archivedSpools,
    );
    const allSpoolsForSlots = [...active, ...archived];
    const rawSlots = bundle.slots ?? bundle.dashboard?.slots ?? cur.slots;
    const hydratedSlots = hydrateSlotSpools(rawSlots || [], allSpoolsForSlots);

    const rawPrints = Array.isArray(bundle.prints)
      ? bundle.prints
      : Array.isArray(bundle.dashboard?.recent_prints) && cur.prints.length === 0
        ? bundle.dashboard.recent_prints
        : cur.prints;

    const mergedSettings: AppSettings = {
      ...DEFAULT_SETTINGS,
      ...(cur.settings || {}),
      ...(bundle.dashboard?.settings || {}),
      ...(bundle.settings || {}),
    };
    applyThemeAndLangToDom(mergedSettings.ui_theme, mergedSettings.language);

    const nextMaint =
      bundle.maintenance ?? bundle.maintenance_items ?? cur.maintenance;
    const nextShop =
      bundle.shoppingItems ?? bundle.shopping_items ?? cur.shoppingItems;
    const nextDrying =
      bundle.dryingLogs ?? bundle.drying_logs ?? cur.dryingLogs;

    const nextPrCfg: PrinterConfig | null =
      bundle.printer_config ??
      bundle.dashboard?.printer_config ??
      (bundle.printer && typeof bundle.printer.serial_number === "string"
        ? (bundle.printer as PrinterConfig)
        : cur.dashboard?.printer_config ?? null);

    const nextPrList: PrinterConfig[] =
      bundle.printers_list ??
      bundle.dashboard?.printers_list ??
      (nextPrCfg ? [nextPrCfg] : cur.dashboard?.printers_list ?? []);

    const incomingCloud = bundle.cloud ?? bundle.cloudSession ?? null;
    const nextCloudSession: CloudSessionSnapshot | null = incomingCloud
      ? {
          authenticated: Boolean(
            incomingCloud.authenticated || (incomingCloud.token && incomingCloud.uid) || incomingCloud.email,
          ),
          token: incomingCloud.token ?? cur.cloudSession?.token ?? "",
          uid: incomingCloud.uid ?? cur.cloudSession?.uid ?? "",
          email: incomingCloud.email ?? cur.cloudSession?.email ?? "",
          region: incomingCloud.region ?? cur.cloudSession?.region ?? mergedSettings.bambu_cloud_region ?? "global",
        }
      : cur.cloudSession;

    const nextLive: LivePrinterState = normalizeLiveState(
      { ...DEFAULT_LIVE, ...cur.live },
      bundle.dashboard?.printer,
      bundle.active_print_filament !== undefined
        ? bundle.active_print_filament
        : bundle.dashboard?.active_print_filament,
    );

    const computedStats = computeStatsFromPrints(rawPrints, active, nextPrCfg);
    const nextDashboard: DashboardPayload = bundle.dashboard
      ? {
          ...bundle.dashboard,
          spools: active,
          slots: hydratedSlots,
          settings: mergedSettings,
          printer_config: nextPrCfg,
          printers_list: nextPrList,
          cloud: {
            authenticated: Boolean(bundle.dashboard.cloud?.authenticated || nextCloudSession?.authenticated),
            email: bundle.dashboard.cloud?.email || nextCloudSession?.email || "",
            uid: bundle.dashboard.cloud?.uid || nextCloudSession?.uid || "",
            region: bundle.dashboard.cloud?.region || nextCloudSession?.region || "global",
            last_sync_at: bundle.dashboard.cloud?.last_sync_at,
            last_ok: bundle.dashboard.cloud?.last_ok,
            last_error: bundle.dashboard.cloud?.last_error,
            session_expired: bundle.dashboard.cloud?.session_expired,
            session_error: bundle.dashboard.cloud?.session_error,
          },
        }
      : {
          has_configured_printer: Boolean(bundle.has_configured_printer ?? nextPrCfg),
          archived_spools_count: archived.length,
          printer: nextLive,
          active_print_filament: nextLive.active_print_filament ?? null,
          printer_config: nextPrCfg,
          printers_list: nextPrList,
          slots: hydratedSlots,
          spools: active,
          lan_base_url: bundle.lan_base_url || cur.pairing.pcBaseUrl,
          stats: computedStats,
          cloud: {
            authenticated: Boolean(nextCloudSession?.authenticated),
            email: nextCloudSession?.email || "",
            uid: nextCloudSession?.uid || "",
            region: nextCloudSession?.region || "global",
          },
          settings: mergedSettings,
          recent_prints: rawPrints.slice(0, 20),
        };

    const totalCount = Math.max(
      Number(bundle.totalPrintsCount || 0),
      Number(nextDashboard.stats?.total_prints || 0),
      rawPrints.length,
    );

    const nextCatalogColors =
      Array.isArray(bundle.catalog_colors) && bundle.catalog_colors.length > 0
        ? bundle.catalog_colors
        : cur.catalogColors;
    const nextSpoolTares =
      Array.isArray(bundle.spool_tares) && bundle.spool_tares.length > 0
        ? bundle.spool_tares
        : cur.spoolTares;

    const nextDeletedCloudIds = Array.from(
      new Set([
        ...cur.deletedCloudTaskIds,
        ...(Array.isArray(bundle.deleted_cloud_task_ids)
          ? bundle.deleted_cloud_task_ids.map((x) => String(x))
          : []),
      ]),
    );

    set({
      dashboard: nextDashboard,
      live: nextLive,
      spools: active,
      archivedSpools: archived,
      slots: hydratedSlots,
      prints: rawPrints,
      totalPrintsCount: totalCount,
      deletedCloudTaskIds: nextDeletedCloudIds,
      maintenance: nextMaint,
      shoppingItems: nextShop,
      dryingLogs: nextDrying,
      catalogColors: nextCatalogColors,
      spoolTares: nextSpoolTares,
      settings: mergedSettings,
      cloudSession: nextCloudSession,
    });

    if (opts?.persist !== false) {
      get().persistSnapshot();
    }
    if (opts?.startMqtt) {
      maybeStartAndroidMqtt(nextPrCfg, nextCloudSession);
    }
  },

  persistSnapshot: () => {
    const s = get();
    const prCfg = s.dashboard?.printer_config ?? null;
    const printersList = s.dashboard?.printers_list ?? (prCfg ? [prCfg] : []);
    const cloudObj: CloudSessionSnapshot = {
      authenticated: Boolean(s.cloudSession?.authenticated || s.dashboard?.cloud?.authenticated),
      token: s.cloudSession?.token || "",
      uid: s.cloudSession?.uid || s.dashboard?.cloud?.uid || "",
      email: s.cloudSession?.email || s.dashboard?.cloud?.email || "",
      region: s.cloudSession?.region || s.dashboard?.cloud?.region || s.settings.bambu_cloud_region || "global",
    };

    // Save BOTH v10 keys AND v9/Java NativeBridge keys so PrintProgressService & PrinterAppWidget work seamlessly!
    const snap: PersistedSnapshot = {
      dashboard: s.dashboard,
      spools: s.spools,
      archivedSpools: s.archivedSpools,
      archived_spools: s.archivedSpools,
      slots: s.slots,
      prints: s.prints,
      totalPrintsCount: s.totalPrintsCount,
      deleted_cloud_task_ids: s.deletedCloudTaskIds,
      maintenance: s.maintenance,
      maintenance_items: s.maintenance,
      shoppingItems: s.shoppingItems,
      shopping_items: s.shoppingItems,
      dryingLogs: s.dryingLogs,
      drying_logs: s.dryingLogs,
      catalog_colors: s.catalogColors,
      spool_tares: s.spoolTares,
      settings: s.settings,
      cloudSession: cloudObj,
      cloud: cloudObj,
      printer: prCfg,
      printer_config: prCfg,
      printers_list: printersList,
      has_configured_printer: Boolean(prCfg),
      lan_base_url: s.pairing.pcBaseUrl,
      remote_base_url: s.pairing.tailscaleUrl || "",
      pc_pair_token: s.pairing.pairToken,
    };
    saveLocalSnapshot(snap);

    const nb = getNativeBridge();
    if (nb) {
      const widgetPayload = JSON.stringify({
        online: s.live.online,
        printerName: prCfg?.name || prCfg?.model || "SpoolPilot",
        state: s.live.gcode_state,
        job: s.live.subtask_name,
        progress_pct: s.live.progress_pct,
        progress: s.live.progress_pct,
        remaining_minutes: s.live.remaining_minutes,
        nozzle_temp: s.live.nozzle_temp,
        bed_temp: s.live.bed_temp,
        active_spool: s.live.active_print_filament?.spool_name || "",
        active_remaining_g: s.live.active_print_filament?.now_remaining_g ?? null,
        connMode: s.transportMode === "android_paired" ? "pc" : "cloud",
      });
      try {
        if (typeof nb.updateLiveWidgetSnapshot === "function") {
          nb.updateLiveWidgetSnapshot(widgetPayload);
        } else if (typeof nb.updateWidgets === "function") {
          nb.updateWidgets(widgetPayload);
        }
        if (typeof nb.updateWidgetsNow === "function") {
          nb.updateWidgetsNow();
        }
      } catch {
        // ignore widget bridge errors
      }
    }
  },

  handleNativeEvent: (ev: BufferedNativeEvent) => {
    const st = get();
    switch (ev.type) {
      case "mob_tab": {
        set({ activeTab: mapLegacyTabName(ev.tab) });
        break;
      }
      case "open_qr_scanner": {
        set({ activeTab: "settings", qrScannerOpen: true });
        break;
      }
      case "flush_persist": {
        st.persistSnapshot();
        break;
      }
      case "mqtt_status": {
        set((s) => ({
          live: { ...s.live, mqtt_connected: ev.connected, online: ev.connected || s.live.online },
        }));
        break;
      }
      case "cloud_auth_failed": {
        set((s) => ({
          live: { ...s.live, cloud_session_expired: true, cloud_session_error: ev.reason },
        }));
        break;
      }
      case "mqtt_message": {
        try {
          const json = JSON.parse(ev.payload) as unknown;
          const parsed = parseBambuMqttPayload(json);
          if (!parsed) return;

          const curSpools = [...st.spools];
          const curSlots = [...st.slots];
          let spoolsChanged = false;

          const assignSpoolToSlot = (targetIdx: number, spoolObj: Spool) => {
            if (targetIdx < 0 || !curSlots[targetIdx]) return;
            // Release this spool from any other slot first so a spool is never duplicated across two slots
            for (let j = 0; j < curSlots.length; j++) {
              if (j !== targetIdx && (curSlots[j]?.spool_id === spoolObj.id || curSlots[j]?.spool?.id === spoolObj.id)) {
                curSlots[j] = { ...curSlots[j]!, spool: null, spool_id: null };
                spoolsChanged = true;
              }
            }
            if (curSlots[targetIdx]!.spool_id !== spoolObj.id || curSlots[targetIdx]!.spool?.id !== spoolObj.id) {
              curSlots[targetIdx] = {
                ...curSlots[targetIdx]!,
                spool: spoolObj,
                spool_id: spoolObj.id,
                manual_lock: false,
              };
              spoolsChanged = true;
            }
          };

          if (parsed.trays.length > 0) {
            const occupiedSpoolIds = new Set<number>();
            for (const sl of curSlots) {
              const sid = sl.spool?.id ?? sl.spool_id;
              if (typeof sid === "number") occupiedSpoolIds.add(sid);
            }

            // Pass 1: RFID trays (exact tag_uid / tray_uuid / manual-to-RFID auto-bind / auto-create)
            for (const tr of parsed.trays) {
              if (!tr.is_rfid) continue;
              const slotIdx = curSlots.findIndex((sl) => sl.ams_id === tr.ams_id && sl.slot_id === tr.slot_id);
              if (slotIdx >= 0 && curSlots[slotIdx]?.manual_lock) continue;

              const existingSlotSpoolId =
                slotIdx >= 0 ? curSlots[slotIdx]?.spool?.id ?? curSlots[slotIdx]?.spool_id ?? null : null;
              const decision = matchOrCreateBambuRfidSpool(curSpools, existingSlotSpoolId, tr);

              if (decision.action === "create_new" && st.settings.auto_create_rfid_spools !== false) {
                const tempId = -Math.floor((Date.now() % 1000000) + slotIdx + 1);
                const created: Spool = { id: tempId, ...decision.draft };
                curSpools.unshift(created);
                enqueuePendingOp("spool_create", {
                  client_temp_id: tempId,
                  spool_data: { ...decision.draft, _auto_rfid: true },
                });
                enqueuePendingOp("slot", {
                  ams_id: tr.ams_id,
                  slot_id: tr.slot_id,
                  spool_id: tempId,
                });
                spoolsChanged = true;
                occupiedSpoolIds.add(tempId);
                assignSpoolToSlot(slotIdx, created);
              } else if (decision.action === "bind_existing") {
                const spIdx = curSpools.findIndex((sp) => sp.id === decision.spool_id);
                if (spIdx >= 0 && curSpools[spIdx]) {
                  const updated: Spool = {
                    ...curSpools[spIdx]!,
                    tag_uid: decision.tag_uid,
                    color_name: decision.color_name,
                    is_rfid: true,
                  };
                  curSpools[spIdx] = updated;
                  spoolsChanged = true;
                  occupiedSpoolIds.add(updated.id);
                  assignSpoolToSlot(slotIdx, updated);
                }
              } else if (decision.action === "match_existing") {
                const matched = curSpools.find((sp) => sp.id === decision.spool_id);
                if (matched) {
                  occupiedSpoolIds.add(matched.id);
                  assignSpoolToSlot(slotIdx, matched);
                }
              }
            }

            // Pass 2: Non-RFID trays (3rd-party filaments configured in Bambu Studio/Handy -> auto-match by material + color)
            for (const tr of parsed.trays) {
              if (tr.is_rfid) continue;
              const slotIdx = curSlots.findIndex((sl) => sl.ams_id === tr.ams_id && sl.slot_id === tr.slot_id);
              if (slotIdx < 0 || curSlots[slotIdx]?.manual_lock || curSlots[slotIdx]?.spool) continue;
              const matched = findBestNonRfidSpoolMatch(curSpools, occupiedSpoolIds, tr.tray_type, tr.tray_color);
              if (matched) {
                occupiedSpoolIds.add(matched.id);
                assignSpoolToSlot(slotIdx, matched);
              }
            }
          }

          const prevState = String(st.live.gcode_state || "").toUpperCase();
          const nextLive: LivePrinterState = { ...st.live, ...parsed.livePatch };
          const nextState = String(nextLive.gcode_state || "").toUpperCase();
          if (
            st.transportMode === "android_standalone" &&
            (nextState === "RUNNING" || nextState === "PAUSE")
          ) {
            const activeInfo = computeStandaloneActiveSpoolInfo({
              task: st.lastCloudTask,
              progressPct: nextLive.progress_pct,
              activeAmsId: parsed.activeAmsId,
              activeSlotId: parsed.activeSlotId,
              slots: curSlots,
              spools: curSpools,
            });
            if (activeInfo) {
              nextLive.active_print_filament = activeInfo;
            }
          }

          set({
            live: nextLive,
            ...(spoolsChanged ? { spools: curSpools, slots: curSlots, pendingOpsCount: loadPendingOps().length } : {}),
          });

          // Native Android alerts (print finished/failed, filament runout shortage, bed cooldown reached)
          if (st.transportMode === "android_standalone") {
            const nb = getNativeBridge();
            const notifyLocal = (title: string, body: string) => {
              try {
                if (nb && typeof nb.notifyUser === "function") {
                  nb.notifyUser(title, body);
                }
                if (nb && typeof nb.vibrateShort === "function") {
                  nb.vibrateShort();
                }
              } catch {
                // ignore notification errors
              }
              if (st.settings.voice_tts_enabled && typeof window !== "undefined" && "speechSynthesis" in window) {
                try {
                  const u = new SpeechSynthesisUtterance(`${title}. ${body}`);
                  u.lang = st.settings.language === "pl" ? "pl-PL" : "en-US";
                  window.speechSynthesis.speak(u);
                } catch {
                  // ignore TTS errors
                }
              }
            };

            const jobTitle = nextLive.subtask_name || st.dashboard?.printer_config?.name || "3D Print";
            if (prevState === "RUNNING" && nextState === "FINISH") {
              set((cur) => ({ live: { ...cur.live, plate_needs_clearing: true } }));
              notifyLocal(st.t("notif.print_finished_title"), jobTitle);
            } else if (prevState === "RUNNING" && nextState === "FAILED") {
              notifyLocal(st.t("notif.print_failed_title"), jobTitle);
            }

            if (
              nextState === "RUNNING" &&
              nextLive.active_print_filament?.risk_level === "shortage" &&
              st.live.active_print_filament?.risk_level !== "shortage"
            ) {
              const spName = nextLive.active_print_filament.spool_name || "";
              const deficit = Math.round(
                nextLive.active_print_filament.shortfall_g ??
                  Math.abs(nextLive.active_print_filament.after_print_g ?? 0),
              );
              notifyLocal(
                st.t("notif.runout_title"),
                `${spName ? `${spName} — ` : ""}${st.t("notif.runout_body")} (-${deficit} g)`,
              );
            }

            const coolTarget = Number(st.settings.bed_cooled_temp_c || 39);
            if (
              st.live.bed_cooldown_armed &&
              nextLive.bed_temp > 0 &&
              nextLive.bed_temp <= coolTarget &&
              nextState !== "RUNNING"
            ) {
              set((cur) => ({ live: { ...cur.live, bed_cooldown_armed: false } }));
              notifyLocal(
                st.t("dash.cooldown_watch"),
                `${Math.round(nextLive.bed_temp)}°C ≤ ${coolTarget}°C`,
              );
            }

            // Automatically pull Bambu Cloud running/finished task grams when PC is powered off!
            if (st.cloudSession?.token) {
              if (prevState !== "RUNNING" && nextState === "RUNNING") {
                set({ lastCloudTask: null });
                setTimeout(() => void get().syncBambuCloudStandalone(), 6000);
                setTimeout(() => void get().syncBambuCloudStandalone(), 22000);
              } else if (prevState === "RUNNING" && (nextState === "FINISH" || nextState === "FAILED")) {
                setTimeout(() => void get().syncBambuCloudStandalone(), 8000);
              }
            }
          }
        } catch {
          // ignore malformed MQTT frame
        }
        break;
      }
      case "qr_scanned": {
        void st.claimQrPairing(ev.raw);
        break;
      }
      case "wifi_auto_sync": {
        void st.refreshAll(true);
        break;
      }
      case "lock_bar_status": {
        st.addToast(
          ev.active ? st.t("set.android_lockbar_preview") : st.t("set.android_lockbar_stop"),
          ev.active ? "success" : "info",
        );
        break;
      }
      case "export_result": {
        st.addToast(ev.ok ? ev.detail || "Backup exported" : ev.detail || "Export failed", ev.ok ? "success" : "error");
        break;
      }
      case "backup_restored": {
        try {
          const parsed = JSON.parse(ev.json) as PersistedSnapshot;
          if (parsed && (Array.isArray(parsed.spools) || Array.isArray(parsed.prints))) {
            st.hydrateFromBundle(parsed, { persist: true, startMqtt: true });
            st.addToast("Backup restored", "success");
          } else {
            st.addToast("Invalid backup JSON", "error");
          }
        } catch {
          st.addToast("Invalid backup JSON", "error");
        }
        break;
      }
      default:
        break;
    }
  },

  boot: async () => {
    if (get().booted) return;

    // 1. Reload pairing config (migrates v9 NativeBridge.loadState pairing keys automatically)
    const pairing = apiClient.reloadPairingFromStorage();
    set({ pairing });

    // 2. Hydrate local snapshot (handles BOTH v10 snapshots AND legacy v9 Android store JSON!)
    const snap = loadLocalSnapshot<PersistedSnapshot>();
    if (snap) {
      get().hydrateFromBundle(snap, { persist: false, startMqtt: apiClient.isAndroidEnv() });
    } else {
      applyThemeAndLangToDom(DEFAULT_SETTINGS.ui_theme, DEFAULT_SETTINGS.language);
    }

    // 3. Attach to the synchronous pre-mount Android bridge & drain any early buffered events!
    attachAndroidBridgeHandler({
      onEvent: (ev) => get().handleNativeEvent(ev),
      onAndroidBack: () => {
        if (get().qrScannerOpen) {
          set({ qrScannerOpen: false });
          return true;
        }
        if (get().activeTab !== "dashboard") {
          set({ activeTab: "dashboard" });
          return true;
        }
        return false;
      },
    });

    set({ booted: true });

    // 4. Initial sync from PC backend (pulls dashboard + FULL print history + FULL catalog!)
    const bundledColors = loadBundledAndroidCatalogColors();
    if (bundledColors.length > 0 && get().catalogColors.length === 0) {
      set({ catalogColors: bundledColors });
    }
    await get().refreshAll(false);
    if (!apiClient.isAndroidEnv() || apiClient.getMode() === "android_paired") {
      void get().refreshPrints();
      void get().refreshCatalogs();
      if (apiClient.isAndroidEnv()) {
        void get().syncMobileBundleFromPc();
      }
    }

    // 5. Open live WebSocket on PC local mode for real-time telemetry updates
    if (!apiClient.isAndroidEnv() && typeof WebSocket !== "undefined") {
      const connectWs = () => {
        try {
          const proto = location.protocol === "https:" ? "wss:" : "ws:";
          const ws = new WebSocket(`${proto}//${location.host}/ws`);
          wsRef = ws;
          ws.onmessage = (msg) => {
            try {
              const data = JSON.parse(String(msg.data)) as {
                type?: string;
                printer?: Partial<LivePrinterState>;
                data?: Partial<LivePrinterState>;
              };
              const incomingLive = data.printer ?? data.data;
              if ((data.type === "state" || data.type === "printer_state") && incomingLive) {
                set((s) => ({
                  live: normalizeLiveState(s.live, incomingLive),
                }));
              } else if (data.type === "refresh" || data.type === "slots_updated") {
                void get().refreshAll(true);
              }
            } catch {
              // ignore
            }
          };
          ws.onclose = () => {
            wsRef = null;
            if (wsReconnectTimer) clearTimeout(wsReconnectTimer);
            wsReconnectTimer = setTimeout(connectWs, 4000);
          };
        } catch {
          // ignore
        }
      };
      connectWs();
    }

    // 6. Periodic gentle background refresh
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(() => {
      if (apiClient.hasPcBaseUrl()) {
        void get().refreshAll(true);
      }
    }, 20000);
  },

  refreshAll: async (silent = false) => {
    if (!silent) set({ syncing: true });
    try {
      if (apiClient.isAndroidEnv() && !apiClient.hasPcBaseUrl()) {
        set({
          loading: false,
          syncing: false,
          transportMode: "android_standalone",
          pendingOpsCount: loadPendingOps().length,
        });
        if (get().cloudSession?.token) {
          void get().syncBambuCloudStandalone();
        }
        return;
      }

      // Flush offline mobile queue to PC BEFORE pulling fresh state (prevents stale overwrites)
      if (apiClient.isAndroidEnv()) {
        try {
          await apiClient.flushPendingOpsToPc();
        } catch {
          // PC might be sleeping; handled below
        }
      }

      const dash = await apiClient.request<DashboardPayload>("/api/dashboard");
      const prevDash = get().dashboard;
      const mergedSettings: AppSettings = { ...DEFAULT_SETTINGS, ...(dash.settings || {}) };
      applyThemeAndLangToDom(mergedSettings.ui_theme, mergedSettings.language);

      // Preserve previously known printer access_code if dashboard masked it for the same serial_number
      const prevPr = prevDash?.printer_config;
      const nextPrCfg = dash.printer_config
        ? {
            ...dash.printer_config,
            access_code:
              dash.printer_config.access_code ||
              (prevPr && prevPr.serial_number === dash.printer_config.serial_number ? prevPr.access_code : ""),
          }
        : dash.printer_config;
      const normalizedFil = normalizeActivePrintFilament(
        dash.active_print_filament ?? dash.printer?.active_print_filament ?? null,
      );
      const nextLive = normalizeLiveState(DEFAULT_LIVE, dash.printer, normalizedFil);
      const nextDash: DashboardPayload = {
        ...dash,
        printer_config: nextPrCfg,
        active_print_filament: normalizedFil,
      };

      // NEVER clobber full print history with the 20-item dashboard.recent_prints list!
      const mergedPrints = mergeRecentPrintsIntoFull(get().prints, dash.recent_prints || []);
      const statsTotal = Number(dash.stats?.total_prints || 0);
      const nextTotalPrints = Math.max(statsTotal, mergedPrints.length);

      set({
        dashboard: nextDash,
        live: nextLive,
        spools: dash.spools || [],
        slots: dash.slots || [],
        prints: mergedPrints,
        totalPrintsCount: nextTotalPrints,
        settings: mergedSettings,
        transportMode: apiClient.getMode(),
        pendingOpsCount: loadPendingOps().length,
        loading: false,
        syncing: false,
        lastError: null,
      });
      get().persistSnapshot();

      // If backend has more prints than currently loaded in memory, fetch the full history!
      if (statsTotal > mergedPrints.length) {
        void get().refreshPrints();
      }
    } catch (err) {
      set({
        loading: false,
        syncing: false,
        transportMode: apiClient.getMode(),
        lastError: err instanceof Error ? err.message : String(err),
      });
    }
  },

  refreshSpools: async (includeArchived = false) => {
    try {
      const qs = includeArchived ? "?include_archived=true" : "";
      const res = await apiClient.request<{ spools?: Spool[]; items?: Spool[] } | Spool[]>(`/api/spools${qs}`);
      const list = Array.isArray(res) ? res : res.spools ?? res.items ?? [];
      if (includeArchived) {
        set({
          spools: list.filter((s) => !s.archived),
          archivedSpools: list.filter((s) => Boolean(s.archived)),
        });
      } else {
        set({ spools: list });
      }
      get().persistSnapshot();
    } catch {
      // keep cached spools offline
    }
  },

  refreshPrints: async () => {
    try {
      const res = await apiClient.request<{ items?: PrintJob[]; prints?: PrintJob[]; total?: number } | PrintJob[]>(
        "/api/prints?limit=5000",
      );
      const list = Array.isArray(res) ? res : res.items ?? res.prints ?? [];
      const total = Array.isArray(res) ? list.length : Math.max(Number(res.total || 0), list.length);
      set({ prints: list, totalPrintsCount: total });
      get().persistSnapshot();
    } catch {
      // keep cached prints offline
    }
  },

  refreshMaintenance: async () => {
    try {
      const res = await apiClient.request<{ items?: MaintenanceItem[] }>("/api/maintenance");
      set({ maintenance: res.items || [] });
      get().persistSnapshot();
    } catch {
      // keep cached
    }
  },

  refreshShopping: async () => {
    try {
      const res = await apiClient.request<{ items?: ShoppingItem[] }>("/api/shopping-list");
      set({ shoppingItems: res.items || [] });
      get().persistSnapshot();
    } catch {
      // keep cached
    }
  },

  refreshDryingLogs: async () => {
    try {
      const res = await apiClient.request<{ items?: DryingLog[]; logs?: DryingLog[] } | DryingLog[]>(
        "/api/drying-logs",
      );
      const logs = Array.isArray(res) ? res : res.items ?? res.logs ?? [];
      set({ dryingLogs: logs });
      get().persistSnapshot();
    } catch {
      // keep cached
    }
  },

  refreshCatalogs: async () => {
    try {
      if (get().transportMode === "android_standalone") {
        const bundled = loadBundledAndroidCatalogColors();
        if (bundled.length > 0 && get().catalogColors.length === 0) {
          set({ catalogColors: bundled });
        }
        return;
      }
      const res = await apiClient.request<{
        colors?: CatalogColorEntry[];
        spool_tares?: SpoolTareEntry[];
      }>("/api/catalogs");
      const colors = Array.isArray(res.colors) ? res.colors : get().catalogColors;
      const tares = Array.isArray(res.spool_tares) ? res.spool_tares : get().spoolTares;
      set({ catalogColors: colors, spoolTares: tares });
      get().persistSnapshot();
    } catch {
      const bundled = loadBundledAndroidCatalogColors();
      if (bundled.length > 0 && get().catalogColors.length === 0) {
        set({ catalogColors: bundled });
      }
    }
  },

  autoSyncAmsSlots: async (unlockSlots = true) => {
    if (get().transportMode === "android_standalone") {
      get().addToast(get().t("gcode.offline_title"), "info");
      return false;
    }
    try {
      const res = await apiClient.request<{
        synced_trays?: number;
        unlocked_count?: number;
      }>("/api/ams/sync-now", {
        method: "POST",
        body: { unlock_slots: unlockSlots, request_pushall: true },
      });
      await get().refreshAll(true);
      const synced = Number(res?.synced_trays || 0);
      const msg =
        synced > 0
          ? `${get().t("dash.ams_synced_toast")} (${synced})`
          : get().t("dash.ams_synced_toast");
      get().addToast(msg, "success");
      return true;
    } catch (err) {
      get().addToast(err instanceof Error ? err.message : get().t("common.error"), "error");
      return false;
    }
  },

  syncMobileBundleFromPc: async () => {
    try {
      const lang = get().settings.language === "pl" ? "pl" : "en";
      const bundle = await apiClient.request<PersistedSnapshot>(
        `/api/mobile/bundle?full_export=true&lang=${lang}`,
      );
      if (bundle && typeof bundle === "object") {
        get().hydrateFromBundle(bundle, { persist: true, startMqtt: apiClient.isAndroidEnv() });
        return true;
      }
      return false;
    } catch {
      return false;
    }
  },

  syncBambuCloudStandalone: async () => {
    const st = get();
    const token = String(st.cloudSession?.token || "").trim();
    if (!token) return false;
    const region = String(st.cloudSession?.region || st.settings.bambu_cloud_region || "global").toLowerCase();
    const host = region === "china" || region === "cn" ? "https://api.bambulab.cn" : "https://api.bambulab.com";
    try {
      const res = await apiClient.requestAbsolute<{ hits?: CloudTaskPayload[]; tasks?: CloudTaskPayload[] }>(
        `${host}/v1/user-service/my/tasks?limit=15`,
        { method: "GET", bearerToken: token, timeoutMs: 12000 },
      );
      const tasks = Array.isArray(res.hits) ? res.hits : Array.isArray(res.tasks) ? res.tasks : [];
      if (tasks.length === 0) return false;

      const cur = get();
      const runningTask = findRunningCloudTask(tasks, cur.live.subtask_name);
      const nextLive: LivePrinterState = { ...cur.live };
      const buildCurrentSlotSpoolMap = (slotList: SlotView[]): Record<string, number> => {
        const m: Record<string, number> = {};
        for (const sl of slotList) {
          const sid = sl.spool?.id ?? sl.spool_id;
          if (typeof sid === "number" && sid !== 0) {
            m[`${sl.ams_id}:${sl.slot_id}`] = sid;
          }
        }
        return m;
      };
      const maybeQueueCloudTaskHint = (taskId: string | number | undefined, slotMap: Record<string, number>) => {
        const tid = String(taskId ?? "").trim();
        if (!tid || Object.keys(slotMap).length === 0) return;
        const dedupeKey = `${tid}|${JSON.stringify(slotMap)}`;
        if (emittedCloudHintKeys.has(dedupeKey)) return;
        emittedCloudHintKeys.add(dedupeKey);
        enqueuePendingOp("cloud_task_spool_map", {
          cloud_task_id: tid,
          slot_spool_map: slotMap,
        });
      };

      if (runningTask) {
        if (runningTask.cover) nextLive.cover_url = runningTask.cover;
        const activeTray = cur.live.active_tray;
        const activeAmsId =
          typeof activeTray === "number" ? (activeTray >= 254 ? 255 : Math.floor(activeTray / 4)) : null;
        const activeSlotId =
          typeof activeTray === "number" ? (activeTray >= 254 ? 0 : activeTray % 4) : null;
        const activeInfo = computeStandaloneActiveSpoolInfo({
          task: runningTask,
          progressPct: cur.live.progress_pct,
          activeAmsId,
          activeSlotId,
          slots: cur.slots,
          spools: cur.spools,
        });
        if (activeInfo) nextLive.active_print_filament = activeInfo;
        maybeQueueCloudTaskHint(runningTask.id, buildCurrentSlotSpoolMap(cur.slots));
      }

      const reconciled = reconcileFinishedCloudTasksOffline({
        tasks,
        existingPrints: cur.prints,
        spools: cur.spools,
        slots: cur.slots,
        deletedCloudTaskIds: cur.deletedCloudTaskIds,
        wasteMultiplierPct: cur.settings.waste_multiplier_pct,
        perPrintOverheadG: cur.settings.per_print_overhead_g,
      });

      for (const np of reconciled.newPrints) {
        if (np.cloud_task_id && Array.isArray(np.slot_breakdown) && np.slot_breakdown.length > 0) {
          const tMap: Record<string, number> = {};
          for (const sb of np.slot_breakdown) {
            if (sb.ams_id != null && sb.slot_id != null && typeof sb.spool_id === "number" && sb.spool_id !== 0) {
              tMap[`${sb.ams_id}:${sb.slot_id}`] = sb.spool_id;
            }
          }
          maybeQueueCloudTaskHint(np.cloud_task_id, tMap);
        }
      }

      const nextPrints =
        reconciled.newPrints.length > 0 ? [...reconciled.newPrints, ...cur.prints] : cur.prints;
      const nextSpools = reconciled.deductedCount > 0 ? reconciled.updatedSpools : cur.spools;
      const nextSlots =
        reconciled.deductedCount > 0 ? hydrateSlotSpools(cur.slots, nextSpools) : cur.slots;

      set({
        lastCloudTask: runningTask ?? cur.lastCloudTask,
        live: nextLive,
        prints: nextPrints,
        totalPrintsCount: Math.max(cur.totalPrintsCount, nextPrints.length),
        spools: nextSpools,
        slots: nextSlots,
        pendingOpsCount: loadPendingOps().length,
      });
      get().persistSnapshot();
      return true;
    } catch {
      return false;
    }
  },

  applyLocalSpoolCreate: (draft) => {
    const tempId = -Math.floor(Date.now() % 1000000);
    const labelW = Math.max(1, Number(draft.label_weight || 1000));
    const created: Spool = {
      id: tempId,
      ...draft,
      weight_used: 0,
      remaining_g: labelW,
      theoretical_remaining_g: labelW,
      is_rfid: false,
      archived: false,
    };
    enqueuePendingOp("spool_create", {
      client_temp_id: tempId,
      spool_data: { ...draft },
    });
    set((s) => ({
      spools: [created, ...s.spools],
      pendingOpsCount: loadPendingOps().length,
    }));
    get().persistSnapshot();
    return created;
  },

  applyLocalSpoolUpdate: (spoolId, patch) => {
    enqueuePendingOp("spool_update", {
      spool_id: spoolId,
      spool_data: { ...patch },
    });
    set((s) => {
      const nextSpools = s.spools.map((sp) => {
        if (sp.id !== spoolId) return sp;
        const merged = { ...sp, ...patch };
        const labelW = Number(merged.label_weight || sp.label_weight || 1000);
        const used = Number(merged.weight_used || 0);
        const theoretical = Math.round((labelW - used) * 10) / 10;
        return { ...merged, theoretical_remaining_g: theoretical, remaining_g: Math.max(0, theoretical) };
      });
      return {
        spools: nextSpools,
        slots: hydrateSlotSpools(s.slots, nextSpools),
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
  },

  applyLocalSpoolWeigh: (spoolId, grossWeightG) => {
    const st = get();
    const target = st.spools.find((sp) => sp.id === spoolId);
    if (!target) return null;

    const core = Number(target.core_weight ?? 250);
    const measuredRem = Math.max(0, Math.round((grossWeightG - core) * 10) / 10);
    const labelW = Math.max(1, Number(target.label_weight || 1000));
    const prevTheoretical =
      typeof target.theoretical_remaining_g === "number"
        ? target.theoretical_remaining_g
        : Math.round((labelW - Number(target.weight_used || 0)) * 10) / 10;
    const sampleGrams = Math.max(0, Number(target.weight_used || 0));

    let calRes: EmaCalibrationResult | null = null;
    let nextSettings = st.settings;
    if (st.settings.auto_calibrate_waste_factor !== false) {
      calRes = computeSelfCalibratedWastePct(
        st.settings.waste_multiplier_pct,
        prevTheoretical,
        measuredRem,
        sampleGrams,
      );
      if (calRes.updated) {
        nextSettings = {
          ...st.settings,
          waste_multiplier_pct: calRes.new_waste_pct,
          waste_calibration_samples: Number(st.settings.waste_calibration_samples || 0) + 1,
          waste_last_drift_g: calRes.drift_g,
          waste_last_calibrated_at: new Date().toISOString().slice(0, 19),
        };
      }
    }

    const newUsed = Math.max(0, Math.round((labelW - measuredRem) * 10) / 10);
    enqueuePendingOp("spool_weigh", { spool_id: spoolId, gross_weight_g: grossWeightG });
    set((s) => {
      const nextSpools = s.spools.map((sp) =>
        sp.id === spoolId
          ? {
              ...sp,
              weight_used: newUsed,
              remaining_g: measuredRem,
              theoretical_remaining_g: measuredRem,
            }
          : sp,
      );
      return {
        spools: nextSpools,
        slots: hydrateSlotSpools(s.slots, nextSpools),
        settings: nextSettings,
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
    return calRes;
  },

  applyLocalSpoolFinish: (spoolId) => {
    enqueuePendingOp("spool_finish", { spool_id: spoolId });
    set((s) => {
      const target = s.spools.find((sp) => sp.id === spoolId);
      if (!target) return { pendingOpsCount: loadPendingOps().length };
      const archivedItem: Spool = {
        ...target,
        archived: true,
        remaining_g: 0,
        weight_used: target.label_weight,
      };
      const nextSpools = s.spools.filter((sp) => sp.id !== spoolId);
      return {
        spools: nextSpools,
        archivedSpools: [archivedItem, ...s.archivedSpools],
        slots: hydrateSlotSpools(s.slots, nextSpools),
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
  },

  applyLocalSlotAssign: (amsId, slotId, spoolId) => {
    enqueuePendingOp("slot", {
      ams_id: amsId,
      slot_id: slotId,
      spool_id: spoolId ?? 0,
    });
    set((s) => {
      const chosen = spoolId ? s.spools.find((sp) => sp.id === spoolId) || null : null;
      const nextSlots = s.slots.map((sl) => {
        if (sl.ams_id === amsId && sl.slot_id === slotId) {
          return { ...sl, spool_id: chosen ? chosen.id : null, spool: chosen };
        }
        if (chosen && (sl.spool_id === chosen.id || sl.spool?.id === chosen.id)) {
          return { ...sl, spool_id: null, spool: null };
        }
        return sl;
      });
      return {
        slots: nextSlots,
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
  },

  applyLocalDryerStart: (spoolId, durationHours, tempC) => {
    const nowIso = new Date().toISOString();
    enqueuePendingOp("dryer_start", {
      spool_id: spoolId,
      duration_hours: durationHours,
      target_temp_c: Math.round(tempC),
      started_at: nowIso,
    });
    set((s) => {
      const nextSpools = s.spools.map((sp) =>
        sp.id === spoolId
          ? {
              ...sp,
              dryer_active: {
                started_at: nowIso,
                target_minutes: Math.round(durationHours * 60),
                temp_c: Math.round(tempC),
                remaining_minutes: Math.round(durationHours * 60),
              },
            }
          : sp,
      );
      return {
        spools: nextSpools,
        slots: hydrateSlotSpools(s.slots, nextSpools),
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
  },

  applyLocalDryerStop: (spoolId, complete = true) => {
    const nowIso = new Date().toISOString();
    enqueuePendingOp("dryer_stop", {
      spool_id: spoolId,
      complete,
    });
    set((s) => {
      const spObj = s.spools.find((x) => x.id === spoolId);
      const nextSpools = s.spools.map((sp) =>
        sp.id === spoolId
          ? {
              ...sp,
              dryer_active: null,
              last_dried_at: complete ? nowIso : sp.last_dried_at,
            }
          : sp,
      );
      const nextLogs: DryingLog[] =
        complete && spObj
          ? [
              {
                id: -Math.floor(Date.now() % 1000000),
                spool_id: spoolId,
                spool_name: `${spObj.brand} ${spObj.material} ${spObj.color_name}`.trim(),
                duration_minutes: Math.round(spObj.dryer_active?.target_minutes || 240),
                temp_c: spObj.dryer_active?.temp_c || 55,
                dried_at: nowIso,
                notes: "Offline Android",
              },
              ...s.dryingLogs,
            ]
          : s.dryingLogs;
      return {
        spools: nextSpools,
        slots: hydrateSlotSpools(s.slots, nextSpools),
        dryingLogs: nextLogs,
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
  },

  applyLocalRecordDrying: (spoolId, durationHours, tempC) => {
    const nowIso = new Date().toISOString();
    enqueuePendingOp("dry", {
      spool_id: spoolId,
      duration_hours: durationHours,
      target_temp_c: Math.round(tempC),
    });
    set((s) => {
      const spObj = s.spools.find((x) => x.id === spoolId);
      const nextSpools = s.spools.map((sp) =>
        sp.id === spoolId ? { ...sp, last_dried_at: nowIso } : sp,
      );
      const nextLogs: DryingLog[] = spObj
        ? [
            {
              id: -Math.floor(Date.now() % 1000000),
              spool_id: spoolId,
              spool_name: `${spObj.brand} ${spObj.material} ${spObj.color_name}`.trim(),
              duration_minutes: Math.round(durationHours * 60),
              temp_c: Math.round(tempC),
              dried_at: nowIso,
              notes: "Offline Android",
            },
            ...s.dryingLogs,
          ]
        : s.dryingLogs;
      return {
        spools: nextSpools,
        slots: hydrateSlotSpools(s.slots, nextSpools),
        dryingLogs: nextLogs,
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
  },

  applyLocalDrySnooze: (spoolId, days) => {
    enqueuePendingOp("dry_snooze", {
      spool_id: spoolId,
      snooze_days: days,
    });
    set((s) => {
      const nextSpools = s.spools.map((sp) =>
        sp.id === spoolId
          ? {
              ...sp,
              drying_status: sp.drying_status
                ? { ...sp.drying_status, level: "ok", days_remaining: days }
                : { level: "ok", days_remaining: days },
            }
          : sp,
      );
      return {
        spools: nextSpools,
        slots: hydrateSlotSpools(s.slots, nextSpools),
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
  },

  applyLocalDeletePrint: (printId) => {
    const target = get().prints.find((p) => p.id === printId);
    const cloudTid = target?.cloud_task_id ? String(target.cloud_task_id) : undefined;
    enqueuePendingOp("print_del", {
      print_id: printId > 0 ? printId : undefined,
      cloud_task_id: cloudTid,
    });
    set((s) => {
      const nextPrints = s.prints.filter((p) => p.id !== printId);
      const nextDeleted =
        cloudTid && !s.deletedCloudTaskIds.includes(cloudTid)
          ? [...s.deletedCloudTaskIds, cloudTid]
          : s.deletedCloudTaskIds;
      return {
        prints: nextPrints,
        totalPrintsCount: Math.max(0, nextPrints.length),
        deletedCloudTaskIds: nextDeleted,
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
  },

  applyLocalPerformMaint: (maintId) => {
    const nowIso = new Date().toISOString();
    enqueuePendingOp("maint_done", { maint_id: maintId });
    set((s) => ({
      maintenance: s.maintenance.map((m) =>
        m.id === maintId
          ? {
              ...m,
              last_performed_at: nowIso,
              last_performed_hours: m.current_hours ?? m.last_performed_hours,
              hours_since: 0,
              hours_remaining: m.interval_hours,
              pct_used: 0,
              status: "ok",
            }
          : m,
      ),
      pendingOpsCount: loadPendingOps().length,
    }));
    get().persistSnapshot();
  },

  applyLocalRepair: (preview) => {
    const byId = new Map(preview.affected_spools.map((item) => [item.spool_id, item]));
    if (byId.size === 0) return;
    enqueuePendingOp("repair_accounting", {
      target_waste_pct: Number(get().settings.waste_multiplier_pct ?? 2.0),
      reset_ema: true,
    });
    set((s) => {
      const nextSpools = s.spools.map((sp) => {
        const fix = byId.get(sp.id);
        if (!fix) return sp;
        const newRem = fix.new_remaining_g ?? fix.after_remaining_g ?? sp.remaining_g;
        const newUsed = fix.new_weight_used_g ?? Math.max(0, Math.round((sp.label_weight - newRem) * 10) / 10);
        const newColor = fix.new_color_name || fix.color_after || sp.color_name;
        return {
          ...sp,
          color_name: newColor,
          weight_used: newUsed,
          remaining_g: newRem,
          theoretical_remaining_g: newRem,
        };
      });
      return {
        spools: nextSpools,
        slots: hydrateSlotSpools(s.slots, nextSpools),
        pendingOpsCount: loadPendingOps().length,
      };
    });
    get().persistSnapshot();
  },

  importFullCloudHistory: async () => {
    set({ importingCloudHistory: true });
    try {
      const res = await apiClient.request<{ ok?: boolean; imported?: number; updated?: number; error?: string }>(
        "/api/cloud/import-full-history",
        { method: "POST", body: {}, timeoutMs: 60000 },
      );
      if (res && res.ok === false && res.error) {
        get().addToast(res.error, "error");
        return 0;
      }
      await get().refreshAll(true);
      await get().refreshPrints();
      if (apiClient.isAndroidEnv()) {
        await get().syncMobileBundleFromPc();
      }
      const count = Number(res?.imported || 0) + Number(res?.updated || 0);
      const msg =
        count > 0
          ? `${get().t("hist.import_cloud_done")} (+${count})`
          : get().t("hist.import_cloud_done");
      get().addToast(msg, "success");
      return count;
    } catch (err) {
      get().addToast(err instanceof Error ? err.message : get().t("common.error"), "error");
      return 0;
    } finally {
      set({ importingCloudHistory: false });
    }
  },

  updateSettings: async (patch: Partial<AppSettings>) => {
    const nextSettings: AppSettings = { ...get().settings, ...patch };
    applyThemeAndLangToDom(nextSettings.ui_theme, nextSettings.language);
    set({ settings: nextSettings });
    get().persistSnapshot();

    if (get().transportMode === "android_standalone") {
      enqueuePendingOp("settings_patch", { settings_data: patch as Record<string, unknown> });
      set({ pendingOpsCount: loadPendingOps().length });
      return;
    }

    try {
      await apiClient.request("/api/settings", { method: "PATCH", body: patch });
      get().addToast(get().t("common.saved"), "success");
    } catch (err) {
      get().addToast(err instanceof Error ? err.message : get().t("common.error"), "error");
    }
  },

  setPairingAndConnect: async (cfg: PairingConfig) => {
    apiClient.setPairing(cfg);
    set({ pairing: apiClient.getPairing() });
    try {
      await apiClient.request<{ ok: boolean }>("/api/health");
      await get().refreshAll(false);
      await get().refreshPrints();
      if (apiClient.isAndroidEnv()) {
        await get().syncMobileBundleFromPc();
      }
      get().addToast(get().t("status.pc_connected"), "success");
      return true;
    } catch (err) {
      set({ transportMode: apiClient.getMode() });
      get().addToast(err instanceof Error ? err.message : "Cannot reach PC server", "error");
      return false;
    }
  },

  claimQrPairing: async (rawQrOrUrl: string) => {
    const parsed = parseQrPairingUri(rawQrOrUrl);
    if (!parsed) {
      get().addToast(get().t("set.pair_invalid_qr"), "error");
      return false;
    }

    const candidates = [parsed.lanUrl, parsed.tailscaleUrl].filter(Boolean);
    const lang = get().settings.language === "pl" ? "pl" : "en";
    get().addToast(get().t("set.pair_claiming"), "info");
    set({ syncing: true });

    let lastErr: unknown = null;
    for (const base of candidates) {
      try {
        const claimUrl = `${base}/api/mobile/pair-claim?t=${encodeURIComponent(parsed.token)}&lang=${lang}`;
        const res = await apiClient.requestAbsolute<PairClaimResponse>(claimUrl, {
          method: "GET",
          bearerToken: parsed.token,
          timeoutMs: 15000,
        });

        // Always keep the URL that actually succeeded (`base`) as primary so pairing via
        // Tailscale (away from home) or localhost never gets overwritten by an unreachable LAN IP!
        const altUrl = [parsed.tailscaleUrl, res.remote_base_url, res.lan_base_url, parsed.lanUrl]
          .map((u) => String(u || "").trim().replace(/\/+$/, ""))
          .find((u) => Boolean(u) && u !== base) || "";
        apiClient.setPairing({
          pcBaseUrl: base,
          tailscaleUrl: altUrl,
          pairToken: parsed.token,
        });
        apiClient.setPcReachable(true);
        set({
          pairing: apiClient.getPairing(),
          transportMode: apiClient.getMode(),
          qrScannerOpen: false,
        });

        if (res.bundle && typeof res.bundle === "object") {
          get().hydrateFromBundle(res.bundle, { persist: true, startMqtt: apiClient.isAndroidEnv() });
        }
        await get().refreshAll(true);
        await get().refreshPrints();

        set({ syncing: false, loading: false, lastError: null });
        get().addToast(get().t("set.pair_success"), "success");
        return true;
      } catch (err) {
        lastErr = err;
      }
    }

    set({ syncing: false });
    // Fallback to direct pairing connection if server did not support /api/mobile/pair-claim
    const ok = await get().setPairingAndConnect({
      pcBaseUrl: parsed.lanUrl || parsed.tailscaleUrl,
      tailscaleUrl: parsed.lanUrl && parsed.tailscaleUrl ? parsed.tailscaleUrl : "",
      pairToken: parsed.token,
    });
    if (!ok && lastErr) {
      get().addToast(lastErr instanceof Error ? lastErr.message : get().t("common.error"), "error");
    }
    return ok;
  },

  applyLocalPrinterSave: (printer) => {
    const s = get();
    const cleanSn = String(printer.serial_number || "").trim();
    if (!cleanSn) return;
    const prevList = s.dashboard?.printers_list || [];
    const existingIdx = prevList.findIndex(
      (p) => (printer.id && p.id === printer.id) || p.serial_number === cleanSn,
    );
    const saved: PrinterConfig = {
      id: existingIdx >= 0 ? prevList[existingIdx]!.id : printer.id || Date.now(),
      name: String(printer.name || `Bambu Lab ${printer.model || "A1 Mini"}`).trim(),
      model: String(printer.model || "A1 Mini").trim(),
      serial_number: cleanSn,
      ip_address: String(printer.ip_address || "").trim(),
      access_code: String(printer.access_code || "").trim(),
      ams_type: String(printer.ams_type || "ams_lite"),
      ams_count: Number(printer.ams_count ?? 1),
      is_active: true,
    };
    const nextList: PrinterConfig[] = prevList.map((p) => ({ ...p, is_active: false }));
    if (existingIdx >= 0) {
      nextList[existingIdx] = saved;
    } else {
      nextList.push(saved);
    }
    const baseDash: DashboardPayload = s.dashboard || {
      has_configured_printer: true,
      archived_spools_count: s.archivedSpools.length,
      printer: s.live,
      active_print_filament: s.live.active_print_filament ?? null,
      printer_config: saved,
      printers_list: nextList,
      slots: s.slots,
      spools: s.spools,
      lan_base_url: s.pairing.pcBaseUrl,
      stats: computeStatsFromPrints(s.prints, s.spools, saved),
      cloud: {
        authenticated: Boolean(s.cloudSession?.authenticated),
        email: s.cloudSession?.email || "",
        uid: s.cloudSession?.uid || "",
        region: s.cloudSession?.region || "global",
      },
      settings: s.settings,
      recent_prints: s.prints.slice(0, 20),
    };
    set({
      dashboard: {
        ...baseDash,
        has_configured_printer: true,
        printer_config: saved,
        printers_list: nextList,
      },
    });
    get().persistSnapshot();
    maybeStartAndroidMqtt(saved, s.cloudSession);
  },

  disconnectPc: () => {
    apiClient.setPairing({ pcBaseUrl: "", tailscaleUrl: "", pairToken: "" });
    apiClient.setPcReachable(false);
    set({
      pairing: { pcBaseUrl: "", tailscaleUrl: "", pairToken: "" },
      transportMode: apiClient.getMode(),
    });
    get().persistSnapshot();
    get().addToast(get().t("status.cloud_standalone"), "info");
  },
}));

export function getActivePrinterFromList(printers: PrinterConfig[]): PrinterConfig | null {
  return printers.find((p) => Boolean(p.is_active)) || printers[0] || null;
}

export function closeLiveSockets(): void {
  if (wsRef) {
    wsRef.close();
    wsRef = null;
  }
  if (wsReconnectTimer) {
    clearTimeout(wsReconnectTimer);
    wsReconnectTimer = null;
  }
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}
