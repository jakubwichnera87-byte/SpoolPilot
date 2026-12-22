import { closeObservedJob, restoredResult } from "../standalone/printResult";
import { fetchPlateHeader, headerForecast } from "../standalone/cloudPlate";
import { agreedNozzle } from "../standalone/accountingLocal";
import { alignActive, phoneForecasts, shortageAlerts } from "../standalone/slotForecast";
import { localizeMessage } from "../i18n/messages";
import { watchDashboard } from "../platform/dashboardSocket";
import { updateServiceItems } from "../standalone/serviceHistory";
import { dryerClock } from "../standalone/dryer";
import type { SyncReceipt } from "../standalone/sync";
import { slotIssue } from "../standalone/slotCheck";
import { catalogSpool } from "../standalone/spoolHistory";
import { create } from "zustand";
import { completeColors, completeTares } from "../standalone/catalog";
import { resolveTrayNowToSlot } from "../standalone/mqttEngine";
import type {
  AppSettings,
  CatalogColorEntry,
  DashboardPayload,
  DryingLog,
  LivePrinterState,
  MaintenanceItem,
  MaintenanceLog,
  PrintJob,
  PrinterConfig,
  ShoppingItem,
  SlotView,
  Spool,
  SpoolTareEntry,
  TabId,
  TransportMode,
} from "../types/domain";
import { translate, type I18nKey } from "../i18n";
import {
  attachAndroidBridgeHandler,
  getNativeBridge,
  parseQrPairingUri,
  type BufferedNativeEvent,
} from "../platform/androidBridge";
import {
  apiClient,
  enqueuePendingOp,
  loadLocalSnapshot,
  loadPendingOps,
  queueUnreadable,
  requirePendingOps,
  saveLocalSnapshot,
  type AndroidConnectionMode,
  type PairingConfig,
} from "../platform/transport";
import {
  computeStandaloneActiveSpoolInfo,
  findRunningCloudTask,
  offlineResult,
  reconcileFinishedCloudTasksOffline,
  type CloudTaskPayload,
} from "../standalone/cloudSync";
import {
  DEFAULT_LIVE,
  DEFAULT_SETTINGS,
  applyThemeAndLangToDom,
  computeStatsFromPrints,
  getActivePrinterFromList,
  hydrateSlotSpools,
  loadBundledAndroidCatalogColors,
  maybeStartAndroidMqtt,
  mergeRecentPrintsIntoFull,
  normalizeActivePrintFilament,
  normalizeLiveState,
  splitAndDedupeSpools,
  type CloudSessionSnapshot,
  type PairClaimResponse,
  type PersistedSnapshot,
  type ToastMessage,
} from "./storeHelpers";
import { createOfflineSlice, type OfflineActions } from "./offlineSlice";
import { processNativeEvent } from "./nativeEventHandler";

export interface DesktopRemoteInfo {
  supported: boolean;
  mode: "local" | "remote";
  remote_url: string;
  tailscale_url: string;
  pair_token?: string;
  has_pair_token?: boolean;
  active_url: string;
  route: "local" | "lan" | "tailscale";
}

export {
  getActivePrinterFromList,
  maybeStartAndroidMqtt,
  normalizeActivePrintFilament,
  normalizeLiveState,
  type CloudSessionSnapshot,
  type ToastMessage,
};

interface AppState extends OfflineActions {
  booted: boolean;
  loading: boolean;
  syncing: boolean;
  importingCloudHistory: boolean;
  qrScannerOpen: boolean;
  inventoryShortcut?: { query?: string } | null;
  activeTab: TabId;
  transportMode: TransportMode;
  pairing: PairingConfig;
  desktopRemoteInfo: DesktopRemoteInfo | null;
  pendingOpsCount: number;
  queueDamaged: boolean;
  syncCenterOpen: boolean;
  syncReceipt: SyncReceipt | null;
  syncInterrupted: boolean;
  syncUpgradeRequired: boolean;
  backupFile: string | null;
  dashboard: DashboardPayload | null;
  live: LivePrinterState;
  spools: Spool[];
  archivedSpools: Spool[];
  slots: SlotView[];
  prints: PrintJob[];
  totalPrintsCount: number;
  deletedCloudTaskIds: string[];
  maintenance: MaintenanceItem[];
  maintenanceLogs: MaintenanceLog[];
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
  refreshDesktopRemoteInfo: () => Promise<void>;
  setAndroidConnectionMode: (mode: AndroidConnectionMode) => Promise<void>;
  refreshAll: (silent?: boolean) => Promise<void>;
  refreshSpools: (includeArchived?: boolean) => Promise<void>;
  refreshPrints: () => Promise<void>;
  refreshMaintenance: () => Promise<void>;
  refreshShopping: () => Promise<void>;
  refreshDryingLogs: () => Promise<void>;
  refreshCatalogs: () => Promise<void>;
  autoSyncAmsSlots: (unlockSlots?: boolean) => Promise<boolean>;
  syncMobileBundleFromPc: () => Promise<boolean>;
  pullCloudSessionFromPc: () => Promise<boolean>;
  setStandaloneCloudSession: (session: CloudSessionSnapshot, importedPrinters?: PrinterConfig[]) => void;
  clearStandaloneCloudSession: () => void;
  syncBambuCloudStandalone: () => Promise<boolean>;
  importFullCloudHistory: () => Promise<number>;
  updateSettings: (patch: Partial<AppSettings>) => Promise<void>;
  setPairingAndConnect: (cfg: PairingConfig) => Promise<boolean>;
  claimQrPairing: (rawQrOrUrl: string) => Promise<boolean>;
  disconnectPc: () => void;
  hydrateFromBundle: (bundle: PersistedSnapshot, opts?: { persist?: boolean; startMqtt?: boolean }) => void;
  handleNativeEvent: (ev: BufferedNativeEvent) => void;
  persistSnapshot: (synchronous?: boolean) => boolean;
  reloadAfterRestore: () => Promise<void>;
}

const emittedCloudHintKeys = new Set<string>();

let lastCloudPoll = -Infinity;
let stopPhoneRefresh: (() => void) | null = null;
let stopDashboardSocket: (() => void) | null = null;
let pollTimer: ReturnType<typeof setInterval> | null = null;

// A local edit may be queued while a remote read is in flight.
function protectPhoneState() {
  if (!apiClient.isAndroidEnv()) return false;
  try { return !apiClient.hasPcBaseUrl() || requirePendingOps().length > 0; }
  catch { return true; }
}

function disconnectedSnapshot(live: LivePrinterState): LivePrinterState {
  return { ...live, online: false, printer_online: false, connected: false, mqtt_connected: false,
    broker_connected: false, awaiting_report: false, lan_connected: false, cloud_mqtt_connected: false };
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
  desktopRemoteInfo: null,
  pendingOpsCount: loadPendingOps().length,
  queueDamaged: apiClient.isAndroidEnv() && queueUnreadable(),
  syncCenterOpen: false,
  syncReceipt: null,
  syncInterrupted: false,
  syncUpgradeRequired: false,
  backupFile: null,
  dashboard: null,
  live: DEFAULT_LIVE,
  spools: [],
  archivedSpools: [],
  slots: [],
  prints: [],
  totalPrintsCount: 0,
  deletedCloudTaskIds: [],
  maintenance: [],
  maintenanceLogs: [],
  shoppingItems: [],
  dryingLogs: [],
  catalogColors: completeColors(loadBundledAndroidCatalogColors()),
  spoolTares: completeTares([]),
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
    if (kind === "error") text = localizeMessage(text, get().settings.language);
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
      (bundle.spools ?? cur.spools).map(catalogSpool),
      (bundle.archivedSpools ?? bundle.archived_spools ?? cur.archivedSpools).map(catalogSpool),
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
    const rawSettingsObj = (bundle.settings || {}) as Record<string, unknown>;
    const legacySetToken = String(rawSettingsObj.bambu_cloud_token || "").trim();
    const legacySetUid = String(rawSettingsObj.bambu_cloud_uid || "").trim();
    const legacySetEmail = String(rawSettingsObj.bambu_cloud_email || "").trim();
    const mergedCloudToken = String(
      incomingCloud?.token || legacySetToken || cur.cloudSession?.token || "",
    ).trim();
    const mergedCloudUid = String(
      incomingCloud?.uid || legacySetUid || cur.cloudSession?.uid || "",
    ).trim();
    const mergedCloudEmail = String(
      incomingCloud?.email || legacySetEmail || cur.cloudSession?.email || "",
    ).trim();
    const mergedCloudRegion = String(
      incomingCloud?.region || cur.cloudSession?.region || mergedSettings.bambu_cloud_region || "global",
    ).trim();
    const hasAnyCloud = Boolean(
      incomingCloud || mergedCloudToken || mergedCloudEmail || cur.cloudSession,
    );
    const nextCloudSession: CloudSessionSnapshot | null = hasAnyCloud
      ? {
          authenticated: Boolean(
            incomingCloud?.authenticated ||
              mergedCloudToken ||
              (mergedCloudUid && mergedCloudEmail) ||
              cur.cloudSession?.authenticated,
          ),
          token: mergedCloudToken,
          uid: mergedCloudUid,
          email: mergedCloudEmail,
          region: mergedCloudRegion,
        }
      : cur.cloudSession;

    const nextLive: LivePrinterState = normalizeLiveState(
      { ...DEFAULT_LIVE, ...cur.live },
      bundle.dashboard?.printer,
      bundle.active_print_filament !== undefined
        ? bundle.active_print_filament
        : bundle.dashboard?.active_print_filament,
    );

    nextLive.slot_forecasts = bundle.slot_forecasts ?? bundle.dashboard?.printer?.slot_forecasts ?? null;
    // The compact mobile bundle lacks a live MQTT snapshot. Keep the job identity
    // until the phone can compare the first report with the paired PC plan.
    if (!bundle.dashboard?.printer && nextLive.slot_forecasts && nextPrCfg?.serial_number === nextLive.slot_forecasts.serial) {
      nextLive.task_id = nextLive.slot_forecasts.task;
      nextLive.subtask_id = nextLive.slot_forecasts.subtask;
      nextLive.subtask_name = nextLive.slot_forecasts.title || "";
      nextLive.total_layers = nextLive.slot_forecasts.layers || 0;
      nextLive.gcode_state = nextLive.slot_forecasts.state ?? nextLive.gcode_state;
      nextLive.online = false;
      nextLive.awaiting_report = true;
    }
    alignActive(nextLive);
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
        ? completeColors(bundle.catalog_colors)
        : cur.catalogColors;
    const nextSpoolTares =
      Array.isArray(bundle.spool_tares) && bundle.spool_tares.length > 0
        ? completeTares(bundle.spool_tares)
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
      maintenanceLogs: bundle.maintenance_logs ?? cur.maintenanceLogs,
      shoppingItems: nextShop,
      dryingLogs: nextDrying,
      catalogColors: nextCatalogColors,
      spoolTares: nextSpoolTares,
      settings: mergedSettings,
      cloudSession: nextCloudSession,
    });

    if (opts?.persist !== false) {
      const old = cur.dashboard?.printer_config;
      const changed = old?.serial_number !== nextPrCfg?.serial_number || old?.ip_address !== nextPrCfg?.ip_address ||
        old?.access_code !== nextPrCfg?.access_code || cur.cloudSession?.token !== nextCloudSession?.token;
      get().persistSnapshot(!!opts?.startMqtt && changed);
    }
    if (opts?.startMqtt) {
      maybeStartAndroidMqtt(nextPrCfg, nextCloudSession);
    }
  },

  persistSnapshot: (synchronous = false) => {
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
      slot_forecasts: s.live.slot_forecasts,
      dashboard: s.dashboard && {
        // The top-level snapshot already carries the per-layer plan. Keep a single copy.
        ...s.dashboard, slot_forecasts: undefined, printer: { ...s.live, slot_forecasts: undefined },
        active_print_filament: s.live.active_print_filament ?? null,
      },
      cc_sched: s.live.active_print_filament?.next_color_change?.schedule?.length && s.live.subtask_name
        ? { ...s.live.active_print_filament.next_color_change, job: s.live.subtask_name } : null,
      spools: s.spools,
      archivedSpools: s.archivedSpools,
      archived_spools: s.archivedSpools,
      slots: s.slots,
      prints: s.prints,
      totalPrintsCount: s.totalPrintsCount,
      deleted_cloud_task_ids: s.deletedCloudTaskIds,
      maintenance: s.maintenance,
      maintenance_items: s.maintenance,
      maintenance_logs: s.maintenanceLogs,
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
      android_conn_mode: s.pairing.connectionMode,
    };
    const saved = saveLocalSnapshot(snap, synchronous);
    if (!saved && apiClient.isAndroidEnv() && !s.toasts.some(toast => toast.text === s.t("set.storage_error"))) {
      s.addToast(s.t("set.storage_error"), "error");
    }

    const nb = getNativeBridge();
    if (nb) {
      const widgetPayload = JSON.stringify({
        online: s.live.online,
        printerName: prCfg?.name || prCfg?.model || "SpoolPilot",
        state: s.live.gcode_state,
        job: s.live.subtask_name,
        progress_pct: s.live.progress_pct,
        progress: s.live.progress_pct,
        remaining_minutes: s.live.online ? s.live.remaining_minutes : 0,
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
    return saved;
  },

  reloadAfterRestore: async () => {
    // A normal dashboard refresh merges recent prints, which would retain removed jobs.
    const s = get();
    await s.refreshAll(false);
    await Promise.all([s.refreshSpools(true), s.refreshPrints(), s.refreshMaintenance(),
      s.refreshShopping(), s.refreshDryingLogs()]);
  },

  handleNativeEvent: (ev: BufferedNativeEvent) => {
    processNativeEvent(ev, set, get);
  },

  refreshDesktopRemoteInfo: async () => {
    if (apiClient.isAndroidEnv()) return;
    type PyWebViewWin = Window & {
      pywebview?: {
        api?: {
          get_desktop_mode?: () => Promise<DesktopRemoteInfo> | DesktopRemoteInfo;
        };
      };
    };
    try {
      const pyApi = (window as PyWebViewWin).pywebview?.api;
      if (pyApi && typeof pyApi.get_desktop_mode === "function") {
        const info = await pyApi.get_desktop_mode();
        if (info && typeof info === "object") {
          if (info.pair_token) {
            apiClient.setDesktopRemoteToken(info.pair_token);
          }
          set({
            desktopRemoteInfo: {
              supported: true,
              mode: info.mode === "remote" ? "remote" : "local",
              remote_url: String(info.remote_url || ""),
              tailscale_url: String(info.tailscale_url || ""),
              pair_token: info.pair_token ? String(info.pair_token) : "",
              has_pair_token: Boolean(info.has_pair_token || info.pair_token),
              active_url: String(info.active_url || window.location.origin),
              route: info.route === "tailscale" ? "tailscale" : info.route === "lan" ? "lan" : "local",
            },
          });
          return;
        }
      }
      // Fallback for plain browser against local/remote FastAPI backend
      const info = await apiClient.request<Partial<DesktopRemoteInfo>>("/api/desktop/mode");
      if (info && typeof info === "object") {
        const host = window.location.hostname || "";
        const isLocalHost = host === "127.0.0.1" || host === "localhost" || host === "::1";
        const isTs = host.includes(".ts.net") || host.startsWith("100.");
        const detectedRoute: "local" | "lan" | "tailscale" =
          info.route === "tailscale" || isTs
            ? "tailscale"
            : info.route === "lan" || !isLocalHost
              ? "lan"
              : "local";
        set({
          desktopRemoteInfo: {
            supported: false,
            mode: info.mode === "remote" ? "remote" : isLocalHost ? "local" : "remote",
            remote_url: String(info.remote_url || ""),
            tailscale_url: String(info.tailscale_url || ""),
            has_pair_token: Boolean(info.has_pair_token),
            active_url: String(info.active_url || window.location.origin),
            route: detectedRoute,
          },
        });
      }
    } catch {
      // ignore if backend doesn't expose desktop mode yet
    }
  },

  setAndroidConnectionMode: async (mode: AndroidConnectionMode) => {
    const updated = apiClient.setConnectionMode(mode);
    set({
      pairing: updated,
      transportMode: apiClient.getMode(),
    });
    get().persistSnapshot();
    if (mode === "standalone") {
      // Start standalone Cloud MQTT immediately when user chooses Cloud Standalone
      const st = get();
      maybeStartAndroidMqtt(st.dashboard?.printer_config ?? null, st.cloudSession);
      if (st.cloudSession?.token) {
        void st.syncBambuCloudStandalone();
      }
      get().addToast(get().t("status.cloud_standalone"), "info");
      return;
    }
    if (apiClient.hasPcBaseUrl()) {
      await get().refreshAll(false);
      if (apiClient.getMode() === "android_paired") {
        void get().refreshPrints();
        void get().syncMobileBundleFromPc();
        get().addToast(get().t("status.pc_connected"), "success");
      } else if (mode === "auto") {
        const st = get();
        maybeStartAndroidMqtt(st.dashboard?.printer_config ?? null, st.cloudSession);
      }
    }
  },

  boot: async () => {
    if (get().booted) return;

    // 0. On desktop pywebview, detect Thin-Client Remote Mode & Bearer token BEFORE initial API fetch
    if (!apiClient.isAndroidEnv()) {
      await get().refreshDesktopRemoteInfo();
    }

    // 1. Reload pairing config (migrates v9 NativeBridge.loadState + bs_mob pairing keys automatically)
    let pairing = apiClient.reloadPairingFromStorage();

    // 2. Hydrate local snapshot (handles BOTH v10 snapshots AND legacy v9 Android store JSON!)
    const snap = loadLocalSnapshot<PersistedSnapshot>();
    const preferRemoteFirst = apiClient.isAndroidEnv() && pairing.connectionMode === "remote_client" && apiClient.hasPcBaseUrl();
    if (snap) {
      const snapLan = String(snap.lan_base_url || "").trim().replace(/\/+$/, "");
      const snapRem = String(snap.remote_base_url || "").trim().replace(/\/+$/, "");
      const snapTok = String(snap.pc_pair_token || "").trim();
      if ((snapLan || snapRem) && (!pairing.pcBaseUrl || (!pairing.pairToken && snapTok))) {
        apiClient.setPairing({
          pcBaseUrl: pairing.pcBaseUrl || snapLan || snapRem,
          tailscaleUrl: pairing.tailscaleUrl || (snapLan && snapRem && snapRem !== snapLan ? snapRem : ""),
          pairToken: pairing.pairToken || snapTok,
          connectionMode: pairing.connectionMode || "auto",
        });
        pairing = apiClient.getPairing();
      }
      set({ pairing });
      // Do NOT start competing standalone MQTT immediately when dedicated Remote Client mode is active
      get().hydrateFromBundle(snap, { persist: false, startMqtt: apiClient.isAndroidEnv() && !preferRemoteFirst });
      // Cold-start readings are cached until the PC or printer reports again.
      set(s => ({ live: disconnectedSnapshot(s.live) }));
    } else {
      set({ pairing });
      applyThemeAndLangToDom(DEFAULT_SETTINGS.ui_theme, DEFAULT_SETTINGS.language);
    }

    const recoverResult = () => {
      const state = get();
      if (state.transportMode !== "android_standalone") return;
      const printer = state.dashboard?.printer_config;
      const result = restoredResult(state.live, printer?.serial_number);
      if (!result) return;
      const live = { ...disconnectedSnapshot(state.live), gcode_state:result.state,
        remaining_minutes:0, last_report_ms:result.received, active_print_filament:null, slot_forecasts:null,
        ...(result.state === "FINISH" ? {progress_pct:100, plate_needs_clearing:true} : {}) };
      set({live, lastCloudTask:null, prints:result.state === "FINISH" ?
        closeObservedJob(state.prints, printer?.id, live, result.received) : state.prints});
      get().persistSnapshot(true);
    };
    recoverResult();

    // 3. Attach to the synchronous pre-mount Android bridge & drain any early buffered events!
    attachAndroidBridgeHandler({
      onEvent: (ev) => get().handleNativeEvent(ev),
      onAndroidBack: () => {
        if (document.querySelector('[role="dialog"][aria-modal="true"]')) {
          window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
          return true;
        }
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

    // 4. Initial sync from PC/Pi backend (pulls dashboard + FULL print history + FULL catalog!)
    await get().refreshAll(false);
    recoverResult();
    if (!apiClient.isAndroidEnv() || apiClient.getMode() === "android_paired") {
      void get().refreshPrints();
      void get().refreshCatalogs();
      if (apiClient.isAndroidEnv()) {
        void get().syncMobileBundleFromPc();
      }
    } else if (apiClient.isAndroidEnv() && preferRemoteFirst) {
      // Remote server unreachable on boot — gracefully wake standalone Cloud MQTT fallback
      const st = get();
      maybeStartAndroidMqtt(st.dashboard?.printer_config ?? null, st.cloudSession);
    }

    // 5. Open live WebSocket on PC local/remote mode for real-time telemetry updates
    if (!apiClient.isAndroidEnv() && typeof WebSocket !== "undefined") {
      stopDashboardSocket?.();
      stopDashboardSocket = watchDashboard(() => {
        const proto = location.protocol === "https:" ? "wss:" : "ws:";
        const token = apiClient.getDesktopRemoteToken();
        const query = token ? `?token=${encodeURIComponent(token)}` : "";
        return new WebSocket(`${proto}//${location.host}/ws${query}`);
      }, msg => {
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
      });
    }

    // 6. Periodic gentle background refresh (faster 10s on Android Remote Client / Paired, 20s on Desktop with WS)
    if (pollTimer) clearInterval(pollTimer);
    const pollMs = apiClient.isAndroidEnv() ? 10000 : 20000;
    let polling = false;
    let resumePending = false;
    let stopped = false;
    const pollDashboard = (resume = false) => {
      if (stopped || !apiClient.hasPcBaseUrl()) return;
      if (polling) {
        // A request sent on the old network may still be timing out.
        if (resume) resumePending = true;
        return;
      }
      polling = true;
      void get().refreshAll(true).finally(() => {
        polling = false;
        if (resumePending) {
          resumePending = false;
          pollDashboard();
        }
      });
    };
    stopPhoneRefresh?.();
    if (apiClient.isAndroidEnv() && typeof window !== "undefined" && typeof document !== "undefined") {
      const resume = () => {
        if (document.visibilityState === "visible") {
          recoverResult();
          pollDashboard(true);
          const state = get();
          if (!state.live.online && Date.now() - lastCloudPoll >= 30000) void state.syncBambuCloudStandalone();
        }
      };
      window.addEventListener("online", resume);
      document.addEventListener("visibilitychange", resume);
      stopPhoneRefresh = () => {
        stopped = true;
        window.removeEventListener("online", resume);
        document.removeEventListener("visibilitychange", resume);
      };
    }
    const tickDryers = () => {
      const state = get();
      if (state.transportMode !== "android_standalone") return;
      for (const spool of state.spools) {
        if (spool.dryer_active && dryerClock(spool)?.ended) state.applyLocalDryerStop(spool.id);
      }
    };
    tickDryers();
    pollTimer = setInterval(() => {
      tickDryers();
      pollDashboard();
      // Cloud may mark a job complete long after FINISH, or when the app was asleep.
      const state = get();
      const interval = Math.max(30, Number(state.settings.cloud_sync_interval_sec) || 60);
      if (state.transportMode === "android_standalone" && state.settings.cloud_sync_enabled !== false
          && state.cloudSession?.token && Date.now() - lastCloudPoll >= interval * 1000) {
        void state.syncBambuCloudStandalone();
      }
    }, pollMs);
  },

  refreshAll: async (silent = false) => {
    if (!silent) set({ syncing: true });
    try {
      if (apiClient.isAndroidEnv()) {
        if (queueUnreadable()) {
          set({ queueDamaged: true, transportMode: "android_standalone", syncing: false, loading: false });
          return;
        }
        if (get().queueDamaged) set({ queueDamaged: false, pendingOpsCount: loadPendingOps().length });
      }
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

      // A manual refresh should also check the result when a paired PC is off.
      if (!silent && !get().live.online && get().transportMode === "android_standalone") {
        void get().syncBambuCloudStandalone();
      }

      // Do not replace local inventory with a stale server response after an interrupted upload.
      if (apiClient.isAndroidEnv() && loadPendingOps().length) {
        try {
          const result = await apiClient.flushPendingOpsToPc();
          const receipt = apiClient.getSyncReceipt();
          if (receipt && receipt !== get().syncReceipt && (receipt.rejected || receipt.stale)) {
            get().addToast(get().t("sync.review"), "error");
          }
          set({ syncReceipt: receipt, pendingOpsCount: result.remaining, syncInterrupted: false, syncUpgradeRequired: false });
        } catch (error) {
          set({ syncInterrupted: true, pendingOpsCount: loadPendingOps().length,
            syncUpgradeRequired: (error as { status?: number })?.status === 426 });
        }
        if (protectPhoneState()) {
          const wasPaired = get().transportMode === "android_paired";
          set({ transportMode: "android_standalone", loading: false, syncing: false });
          if (wasPaired && apiClient.getMode() === "android_standalone") {
            const state = get();
            set({ live: disconnectedSnapshot(state.live) });
            maybeStartAndroidMqtt(state.dashboard?.printer_config, state.cloudSession);
          }
          return;
        }
        // A successful batch can replace temporary IDs in purchases, print links and archived spools.
        await get().syncMobileBundleFromPc();
      }

      const dash = await apiClient.request<DashboardPayload>("/api/dashboard",
        apiClient.isAndroidEnv() ? { timeoutMs: 4500 } : undefined);
      if (protectPhoneState()) {
        set({ syncing: false, loading: false });
        return;
      }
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
              (dash.printer_config.ip_address && prevPr && prevPr.serial_number === dash.printer_config.serial_number ? prevPr.access_code : ""),
          }
        : dash.printer_config;
      const normalizedFil = normalizeActivePrintFilament(
        dash.active_print_filament ?? dash.printer?.active_print_filament ?? null,
      );
      const nextLive = normalizeLiveState(DEFAULT_LIVE, dash.printer, normalizedFil);
      if (normalizedFil && nextPrCfg?.serial_number && apiClient.isAndroidEnv() &&
          (nextLive.subtask_id || nextLive.task_id) && normalizedFil.has_usage_estimate) {
        normalizedFil.plan_owner = { serial: nextPrCfg.serial_number, task: nextLive.task_id || "",
          subtask: nextLive.subtask_id || "", captured: Date.now() };
        if (normalizedFil.active_ams_id != null && normalizedFil.active_slot_id != null) {
          nextLive.active_tray = normalizedFil.active_ams_id === 255 ? 254 :
            normalizedFil.active_ams_id * 4 + normalizedFil.active_slot_id;
        }
        nextLive.active_print_filament = normalizedFil;
      }
      nextLive.slot_forecasts = dash.slot_forecasts ?? null;
      alignActive(nextLive);
      const labeledSpools = (dash.spools || []).map(catalogSpool);
      const nextDash: DashboardPayload = {
        ...dash,
        spools: labeledSpools,
        slots: hydrateSlotSpools(dash.slots || [], labeledSpools),
        printer_config: nextPrCfg,
        active_print_filament: normalizedFil,
      };

      // NEVER clobber full print history with the 20-item dashboard.recent_prints list!
      const mergedPrints = mergeRecentPrintsIntoFull(get().prints, dash.recent_prints || []);
      const statsTotal = Number(dash.stats?.total_prints || 0);
      const nextTotalPrints = Math.max(statsTotal, mergedPrints.length);

      const prevSpools = get().spools;
      const prevArchived = get().archivedSpools;
      const activeIds = new Set(labeledSpools.map((s) => s.id));
      const prunedArchived = prevArchived.filter((s) => !activeIds.has(s.id));
      const expectedArchivedCount =
        typeof dash.archived_spools_count === "number" ? dash.archived_spools_count : null;
      const activeDisappeared = prevSpools.some((s) => !activeIds.has(s.id));
      const archivedNeedsSync =
        (expectedArchivedCount !== null && expectedArchivedCount !== prunedArchived.length) ||
        activeDisappeared ||
        prunedArchived.length !== prevArchived.length;

      set({
        dashboard: nextDash,
        live: nextLive,
        spools: nextDash.spools,
        archivedSpools: prunedArchived,
        slots: nextDash.slots,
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

      // Keep archivedSpools in sync with PC so archived RFID tombstones and restored spools never diverge.
      if (archivedNeedsSync) {
        void get().refreshSpools(true);
      }

      // If backend has more prints than currently loaded in memory, fetch the full history!
      if (statsTotal > mergedPrints.length) {
        void get().refreshPrints();
      }
    } catch (err) {
      const wasPaired = get().transportMode === "android_paired";
      const fallback = wasPaired && apiClient.getMode() === "android_standalone";
      if (fallback) {
        const state = get();
        set({ transportMode: "android_standalone", live: disconnectedSnapshot(state.live) });
        maybeStartAndroidMqtt(state.dashboard?.printer_config, state.cloudSession);
      }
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
      if (protectPhoneState()) return;
      const list = (Array.isArray(res) ? res : res.spools ?? res.items ?? []).map(catalogSpool);
      if (includeArchived) {
        const activeList = list.filter((s) => !s.archived);
        const archivedList = list.filter((s) => Boolean(s.archived));
        set((s) => ({
          spools: activeList,
          archivedSpools: archivedList,
          dashboard: s.dashboard
            ? { ...s.dashboard, spools: activeList, archived_spools_count: archivedList.length }
            : s.dashboard,
        }));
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
      if (protectPhoneState()) return;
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
      const res = await apiClient.request<{ items?: MaintenanceItem[]; logs?: MaintenanceLog[]; printer_id?: number }>("/api/maintenance");
      if (protectPhoneState()) return;
      set(s => {
        const maintenance = updateServiceItems(s.maintenance, res.items || [], res.printer_id);
        const valid = new Set(maintenance.map(item => item.id));
        const logs = new Map(s.maintenanceLogs.filter(log => valid.has(log.maintenance_item_id)).map(log => [log.id, log]));
        for (const log of res.logs || []) logs.set(log.id, log);
        return { maintenance, maintenanceLogs: [...logs.values()] };
      });
      get().persistSnapshot();
    } catch {
      // keep cached
    }
  },

  refreshShopping: async () => {
    try {
      const res = await apiClient.request<{ items?: ShoppingItem[] }>("/api/shopping-list");
      if (protectPhoneState()) return;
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
      if (protectPhoneState()) return;
      const logs = Array.isArray(res) ? res : res.items ?? res.logs ?? [];
      set({ dryingLogs: logs });
      get().persistSnapshot();
    } catch {
      // keep cached
    }
  },

  refreshCatalogs: async () => {
    try {
      if (get().transportMode === "android_standalone") return;
      const res = await apiClient.request<{
        colors?: CatalogColorEntry[];
        spool_tares?: SpoolTareEntry[];
      }>("/api/catalogs");
      const colors = Array.isArray(res.colors) ? res.colors : get().catalogColors;
      const tares = Array.isArray(res.spool_tares) ? res.spool_tares : get().spoolTares;
      set({ catalogColors: completeColors(colors), spoolTares: completeTares(tares) });
      get().persistSnapshot();
    } catch {
      // Keep local presets and custom entries while the PC is unreachable.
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
      const msg = get().dashboard?.printer_config?.ams_type === "ams_lite" ? get().t("bay.synced") :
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

  pullCloudSessionFromPc: async () => {
    try {
      const cs = await apiClient.request<CloudSessionSnapshot>("/api/mobile/cloud-session");
      if (cs && (cs.token || cs.authenticated || cs.email)) {
        const cur = get();
        const isAuthed = Boolean(cs.authenticated || cs.token || cs.email);
        const tok = String(cs.token || cur.cloudSession?.token || "").trim();
        const uid = String(cs.uid || cur.cloudSession?.uid || "").trim();
        const email = String(cs.email || cur.cloudSession?.email || "").trim();
        const region = String(cs.region || cur.cloudSession?.region || cur.settings.bambu_cloud_region || "global").trim();
        const nextCs: CloudSessionSnapshot = {
          authenticated: isAuthed,
          token: tok,
          uid,
          email,
          region,
        };
        set((s) => ({
          cloudSession: nextCs,
          dashboard: s.dashboard
            ? {
                ...s.dashboard,
                cloud: {
                  ...s.dashboard.cloud,
                  authenticated: isAuthed,
                  email,
                  uid,
                  region,
                },
              }
            : s.dashboard,
        }));
        get().persistSnapshot(true);
        if (apiClient.isAndroidEnv()) {
          maybeStartAndroidMqtt(get().dashboard?.printer_config ?? null, nextCs);
        }
        return true;
      }
      return false;
    } catch {
      return false;
    }
  },

  setStandaloneCloudSession: (session: CloudSessionSnapshot, importedPrinters?: PrinterConfig[]) => {
    const cur = get();
    const existingList = cur.dashboard?.printers_list || [];
    let nextList = existingList;
    if (Array.isArray(importedPrinters) && importedPrinters.length > 0) {
      const bySn = new Map<string, PrinterConfig>();
      for (const p of existingList) {
        if (p.serial_number) bySn.set(p.serial_number.toUpperCase(), p);
      }
      for (const p of importedPrinters) {
        if (!p.serial_number) continue;
        const key = p.serial_number.toUpperCase();
        const prev = bySn.get(key);
        bySn.set(key, prev ? { ...prev, ...p, id: prev.id, is_active: prev.is_active || p.is_active } : p);
      }
      nextList = Array.from(bySn.values());
      if (nextList.length > 0 && !nextList.some((p) => p.is_active)) {
        nextList[0] = { ...nextList[0]!, is_active: true };
      }
    }
    const nextPrCfg =
      nextList.find((p) => p.is_active) || nextList[0] || cur.dashboard?.printer_config || null;
    const isAuthed = Boolean(session.authenticated || session.token || session.email);
    const email = String(session.email || "").trim();
    const uid = String(session.uid || "").trim();
    const region = String(session.region || cur.settings.bambu_cloud_region || "global").trim();
    const normalizedSession: CloudSessionSnapshot = {
      authenticated: isAuthed,
      token: String(session.token || "").trim(),
      uid,
      email,
      region,
    };
    const baseDash: DashboardPayload = cur.dashboard || {
      has_configured_printer: Boolean(nextPrCfg),
      archived_spools_count: cur.archivedSpools.length,
      printer: cur.live,
      active_print_filament: cur.live.active_print_filament ?? null,
      printer_config: nextPrCfg,
      printers_list: nextList,
      slots: cur.slots,
      spools: cur.spools,
      stats: computeStatsFromPrints(cur.prints, cur.spools, nextPrCfg),
      cloud: {
        authenticated: isAuthed,
        email,
        uid,
        region,
      },
      settings: { ...cur.settings, bambu_cloud_region: region },
      recent_prints: cur.prints.slice(0, 20),
    };
    set({
      cloudSession: normalizedSession,
      settings: { ...cur.settings, bambu_cloud_region: region },
      dashboard: {
        ...baseDash,
        has_configured_printer: Boolean(nextPrCfg),
        printer_config: nextPrCfg,
        printers_list: nextList,
        cloud: {
          ...baseDash.cloud,
          authenticated: isAuthed,
          email,
          uid,
          region,
        },
      },
    });
    get().persistSnapshot(true);
    if (apiClient.isAndroidEnv()) {
      maybeStartAndroidMqtt(nextPrCfg, normalizedSession);
    }
  },

  clearStandaloneCloudSession: () => {
    const region = String(get().settings.bambu_cloud_region || "global").trim();
    const emptyCloud: CloudSessionSnapshot = {
      authenticated: false,
      token: "",
      uid: "",
      email: "",
      region,
    };
    set((s) => ({
      cloudSession: emptyCloud,
      dashboard: s.dashboard
        ? {
            ...s.dashboard,
            cloud: {
              ...s.dashboard.cloud,
              authenticated: false,
              email: "",
              uid: "",
              region,
            },
          }
        : s.dashboard,
    }));
    get().persistSnapshot();
  },

  syncMobileBundleFromPc: async () => {
    if (protectPhoneState()) return false;
    try {
      const lang = get().settings.language === "pl" ? "pl" : "en";
      const bundle = await apiClient.request<PersistedSnapshot>(
        `/api/mobile/bundle?full_export=true&lang=${lang}`,
      );
      if (bundle && typeof bundle === "object" && !protectPhoneState()) {
        get().hydrateFromBundle(bundle, { persist: true, startMqtt: apiClient.isAndroidEnv() });
        await get().pullCloudSessionFromPc();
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
    if (!token || st.dashboard?.printer_config?.lan_only || st.transportMode !== "android_standalone" || st.settings.cloud_sync_enabled === false) return false;
    lastCloudPoll = Date.now();
    const region = String(st.cloudSession?.region || st.settings.bambu_cloud_region || "global").toLowerCase();
    const host = region === "china" || region === "cn" ? "https://api.bambulab.cn" : "https://api.bambulab.com";
    try {
      const res = await apiClient.requestAbsolute<{ hits?: CloudTaskPayload[]; tasks?: CloudTaskPayload[] }>(
        `${host}/v1/user-service/my/tasks?limit=15`,
        { method: "GET", bearerToken: token, timeoutMs: 12000 },
      );
      const cur = get();
      const serial = st.dashboard?.printer_config?.serial_number?.trim().toUpperCase();
      if (serial !== cur.dashboard?.printer_config?.serial_number?.trim().toUpperCase()
        || token !== cur.cloudSession?.token?.trim() || cur.transportMode !== "android_standalone") return false;
      const allTasks = Array.isArray(res.hits) ? res.hits : Array.isArray(res.tasks) ? res.tasks : [];
      const tasks = allTasks.filter(task => !serial || !task.deviceId || String(task.deviceId).trim().toUpperCase() === serial);
      if (tasks.length === 0) return false;
      const runningTask = ["RUNNING", "PAUSE", "PREPARE"].includes(cur.live.gcode_state)
        ? findRunningCloudTask(tasks, cur.live.subtask_name, cur.live.subtask_id, cur.live.task_id) : null;
      const nextLive: LivePrinterState = { ...cur.live };
      const buildCurrentSlotSpoolMap = (slotList: SlotView[]): Record<string, number> => {
        const m: Record<string, number> = {};
        for (const sl of slotList) {
          if (sl.spool && slotIssue(sl)) continue;
          const sid = sl.spool?.id ?? sl.spool_id;
          if (typeof sid === "number" && sid !== 0) {
            m[`${sl.ams_id}:${sl.slot_id}`] = sid;
          }
        }
        return m;
      };
      // Reuse the durable slot hint after an app restart. A hint from another
      // printer or one generated only after completion cannot bootstrap history.
      const observedSlots = new Map<string, Record<string, number>>();
      const observedNozzles = new Map<string, number>();
      for (const op of loadPendingOps()) {
        const data = op.payload;
        if (op.kind !== "cloud_task_spool_map" || !serial || data.printer_serial !== serial ||
            data.observed_running !== true || !data.slot_spool_map || typeof data.slot_spool_map !== "object") continue;
        const tid = String(data.cloud_task_id);
        observedSlots.set(tid, data.slot_spool_map as Record<string, number>);
        if (data.nozzle_mm != null) observedNozzles.set(tid, agreedNozzle(observedNozzles.get(tid),data.nozzle_mm) ?? 0);
      }
      const maybeQueueCloudTaskHint = (taskId: string | number | undefined, slotMap: Record<string, number>, observed = false) => {
        const tid = String(taskId ?? "").trim();
        if (!tid || Object.keys(slotMap).length === 0) return;
        const nozzle = observed && [cur.live.task_id,cur.live.subtask_id].includes(tid) &&
          ["RUNNING","PAUSE"].includes(cur.live.gcode_state)
          ? agreedNozzle(cur.live.printer_info?.stable_nozzle_diameter,cur.live.slot_forecasts?.nozzle_mm) : null;
        if (JSON.stringify(observedSlots.get(tid)) === JSON.stringify(slotMap) &&
            (!nozzle || observedNozzles.get(tid) === nozzle)) return;
        const dedupeKey = `${serial}|${tid}|${observed}|${nozzle}|${JSON.stringify(slotMap)}`;
        if (emittedCloudHintKeys.has(dedupeKey)) return;
        emittedCloudHintKeys.add(dedupeKey);
        enqueuePendingOp("cloud_task_spool_map", {
          cloud_task_id: tid,
          printer_serial: serial,
          observed_running: observed,
          nozzle_mm: nozzle,
          slot_spool_map: slotMap,
        });
      };

      if (runningTask) {
        if (runningTask.cover) nextLive.cover_url = runningTask.cover;
        const { amsId: activeAmsId, slotId: activeSlotId } = resolveTrayNowToSlot(cur.live.active_tray);
        const activeInfo = activeAmsId === null ? null : computeStandaloneActiveSpoolInfo({
          task: runningTask,
          carry: cur.live.active_print_filament,
          serial: cur.dashboard?.printer_config?.serial_number,
          printerId: cur.dashboard?.printer_config?.id,
          subtaskId: cur.live.subtask_id, taskId: cur.live.task_id,
          progressPct: cur.live.progress_pct, preparing: cur.live.gcode_state === "PREPARE" || (cur.live.current_layer === 0 && cur.live.total_layers > 0),
          activeAmsId,
          activeSlotId,
          slots: cur.slots,
          spools: cur.spools,
          settings: cur.settings,
        });
        const plan = cur.live.active_print_filament?.next_color_change;
        nextLive.active_print_filament = activeInfo && plan ? { ...activeInfo, next_color_change: plan } : activeInfo;
        if (Number(runningTask.status) === 1) {
          const confirmed = !!serial && String(runningTask.deviceId || "").trim().toUpperCase() === serial;
          maybeQueueCloudTaskHint(runningTask.id, buildCurrentSlotSpoolMap(cur.slots), confirmed);
        }
      }

      const reconciled = reconcileFinishedCloudTasksOffline({
        tasks, observedSlots, observedNozzles, printer: cur.dashboard?.printer_config,
        existingPrints: cur.prints,
        spools: cur.spools,
        slots: cur.slots,
        deletedCloudTaskIds: cur.deletedCloudTaskIds,
        wasteMultiplierPct: cur.settings.waste_multiplier_pct,
        materialFactors: cur.settings.material_waste_factors,
        perNozzle: cur.settings.per_nozzle_calibration,
        perMaterial: cur.settings.per_material_calibration,
        perPrintOverheadG: cur.settings.per_print_overhead_g,
      });

      // Never send the current tray as historical evidence after a print.
      // Only observations made while the same device was printing can do that.
      let nextPrints = reconciled.mergedPrints;
      const nextSpools = reconciled.deductedCount > 0 ? reconciled.updatedSpools : cur.spools;
      const nextSlots =
        reconciled.deductedCount > 0 ? hydrateSlotSpools(cur.slots, nextSpools) : cur.slots;

      // A printer can lose power before MQTT delivers FINISH. A matching cloud
      // receipt closes only the live view. Inventory remains owned by reconciliation above.
      const finished = offlineResult(tasks, cur.live, serial);
      if (finished) {
        nextLive.gcode_state = finished;
        nextLive.remaining_minutes = 0;
        if (finished === "FINISH") {
          nextLive.progress_pct = 100;
          nextLive.plate_needs_clearing = true;
          nextPrints = closeObservedJob(nextPrints, cur.dashboard?.printer_config?.id, nextLive);
        }
      }
      nextLive.slot_forecasts = finished ? null : phoneForecasts(nextLive, cur.dashboard?.printer_config,
        nextSlots, cur.settings, runningTask);
      if (finished) nextLive.active_print_filament = null;
      alignActive(nextLive);
      set({
        lastCloudTask: finished ? null : runningTask ?? cur.lastCloudTask,
        live: nextLive,
        prints: nextPrints,
        totalPrintsCount: Math.max(cur.totalPrintsCount, nextPrints.length),
        spools: nextSpools,
        slots: nextSlots,
        pendingOpsCount: loadPendingOps().length,
      });
      get().persistSnapshot();
      if (!finished && runningTask && serial && nextLive.slot_forecasts && Number(runningTask.status) === 1 &&
          String(runningTask.deviceId || "").toUpperCase() === serial) {
        const tray = nextLive.active_tray;
        const initial = nextLive.slot_forecasts.rows.find(r => r.slot_id === tray);
        const valid = () => {
          const s = get(), p = s.dashboard?.printer_config, live = s.live;
          return !!initial?.spool_id && s.transportMode === "android_standalone" && !p?.lan_only &&
            p?.serial_number.toUpperCase() === serial && s.cloudSession?.token === token &&
            s.settings.cloud_sync_enabled !== false && live.gcode_state === "RUNNING" &&
            [live.task_id,live.subtask_id].some(id => id && id !== "0" && id === String(runningTask.id)) &&
            live.active_tray === tray && live.total_layers > 0 && !!live.slot_forecasts &&
            !live.slot_forecasts.rows.some(r => r.source === "profile") &&
            live.slot_forecasts.rows.some(r => r.slot_id === tray && r.spool_id === initial.spool_id &&
              r.source === "unknown" && !r.replacement);
        };
        void fetchPlateHeader(host,token,runningTask,serial,valid).then(text => {
          if (!text || !valid()) return;
          const s = get(), plan = s.live.slot_forecasts;
          const slot = s.slots.find(sl => sl.ams_id === 0 && sl.slot_id === tray);
          if (!plan || !slot || slot.spool?.id !== initial?.spool_id) return;
          const estimate = headerForecast(text,runningTask,s.live,slot,s.settings);
          if (!estimate) return;
          const live = {...s.live,slot_forecasts:{...plan,nozzle_mm:estimate.nozzle,
            rows:plan.rows.map(r => r.slot_id === tray ? estimate.row : r)}};
          alignActive(live);
          set({live});
          get().persistSnapshot(true);
        }).catch(()=>{ /* The per-slot manual forecast remains available. */ });
      }
      return true;
    } catch {
      return false;
    }
  },

  ...createOfflineSlice(set, get),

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
    const offline = get().transportMode === "android_standalone";
    if (offline) {
      try {
        enqueuePendingOp("settings_patch", { settings_data: patch as Record<string, unknown> });
      } catch {
        set({ queueDamaged: queueUnreadable() });
        get().addToast(get().t("set.storage_error"), "error");
        return;
      }
    }
    const nextSettings: AppSettings = { ...get().settings, ...patch };
    applyThemeAndLangToDom(nextSettings.ui_theme, nextSettings.language);
    set({ settings: nextSettings });
    get().persistSnapshot();

    if (offline) {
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
    apiClient.setPairing(apiClient.getConnectionMode() === "standalone" && cfg.connectionMode == null
      ? { ...cfg, connectionMode:"auto" } : cfg);
    set({ pairing: apiClient.getPairing() });
    get().persistSnapshot();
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
      get().persistSnapshot();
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

        const altUrl = [parsed.tailscaleUrl, res.remote_base_url, res.lan_base_url, parsed.lanUrl]
          .map((u) => String(u || "").trim().replace(/\/+$/, ""))
          .find((u) => Boolean(u) && u !== base) || "";
        apiClient.setPairing({
          pcBaseUrl: base,
          tailscaleUrl: altUrl,
          pairToken: parsed.token,
          connectionMode: apiClient.getConnectionMode() === "standalone" ? "auto" : apiClient.getConnectionMode(),
        });
        apiClient.setPcReachable(true);
        set({
          pairing: apiClient.getPairing(),
          transportMode: apiClient.getMode(),
          qrScannerOpen: false,
        });

        if (res.bundle && typeof res.bundle === "object" && !protectPhoneState()) {
          get().hydrateFromBundle(res.bundle, { persist: true, startMqtt: apiClient.isAndroidEnv() });
        }
        await get().pullCloudSessionFromPc();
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

export function closeLiveSockets(): void {
  stopPhoneRefresh?.();
  stopPhoneRefresh = null;
  stopDashboardSocket?.();
  stopDashboardSocket = null;
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

// Both paired dashboard refreshes and standalone MQTT/Cloud updates pass here.
useAppStore.subscribe((s, prev) => {
  const plan = s.live.slot_forecasts;
  if (!plan || plan === prev.live.slot_forecasts || !s.live.online || !s.settings.notify_low_spool ||
      !["RUNNING","PAUSE"].includes(s.live.gcode_state) || s.transportMode === "pc_local") return;
  const bridge = getNativeBridge();
  if (!bridge?.notifyUser) return;
  try {
    shortageAlerts(plan, localStorage, row => {
      const reel = s.slots.find(sl => sl.ams_id === 0 && sl.slot_id === row.slot_id)?.spool;
      bridge.notifyUser!(s.t("notif.runout_title"),
        "A" + (row.slot_id+1) + " · " + [reel?.material, reel?.color_name].filter(Boolean).join(" ") +
        " · " + s.t("bay.short") + " " + row.shortfall_g + " g");
    });
  } catch { /* Notification permissions and WebView storage may be unavailable. */ }
});
