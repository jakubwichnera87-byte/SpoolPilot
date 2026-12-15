import { create } from "zustand";
import type {
  AppSettings,
  DashboardPayload,
  DryingLog,
  Language,
  LivePrinterState,
  MaintenanceItem,
  PrintJob,
  PrinterConfig,
  ShoppingItem,
  SlotView,
  Spool,
  TabId,
  ThemeMode,
  TransportMode,
} from "../types/domain";
import { translate, type I18nKey } from "../i18n";
import {
  attachAndroidBridgeHandler,
  getNativeBridge,
  mapLegacyTabName,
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
import { computeStandaloneActiveSpoolInfo, type CloudTaskPayload } from "../standalone/cloudSync";

export interface ToastMessage {
  id: string;
  kind: "success" | "error" | "info";
  text: string;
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

interface PersistedSnapshot {
  dashboard: DashboardPayload | null;
  spools: Spool[];
  archivedSpools: Spool[];
  prints: PrintJob[];
  maintenance: MaintenanceItem[];
  shoppingItems: ShoppingItem[];
  dryingLogs: DryingLog[];
  settings: AppSettings;
}

interface AppState {
  booted: boolean;
  loading: boolean;
  syncing: boolean;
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
  maintenance: MaintenanceItem[];
  shoppingItems: ShoppingItem[];
  dryingLogs: DryingLog[];
  settings: AppSettings;
  toasts: ToastMessage[];
  lastCloudTask: CloudTaskPayload | null;
  lastError: string | null;

  // Derived helpers
  t: (key: I18nKey) => string;

  // Actions
  setTab: (tab: TabId) => void;
  addToast: (text: string, kind?: "success" | "error" | "info") => void;
  dismissToast: (id: string) => void;
  boot: () => Promise<void>;
  refreshAll: (silent?: boolean) => Promise<void>;
  refreshSpools: (includeArchived?: boolean) => Promise<void>;
  refreshPrints: () => Promise<void>;
  refreshMaintenance: () => Promise<void>;
  refreshShopping: () => Promise<void>;
  refreshDryingLogs: () => Promise<void>;
  updateSettings: (patch: Partial<AppSettings>) => Promise<void>;
  setPairingAndConnect: (cfg: PairingConfig) => Promise<boolean>;
  disconnectPc: () => void;
  handleNativeEvent: (ev: BufferedNativeEvent) => void;
  persistSnapshot: () => void;
}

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

export const useAppStore = create<AppState>((set, get) => ({
  booted: false,
  loading: true,
  syncing: false,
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
  maintenance: [],
  shoppingItems: [],
  dryingLogs: [],
  settings: DEFAULT_SETTINGS,
  toasts: [],
  lastCloudTask: null,
  lastError: null,

  t: (key: I18nKey) => {
    const lang = get().settings.language === "pl" ? "pl" : "en";
    return translate(lang, key);
  },

  setTab: (tab: TabId) => set({ activeTab: tab }),

  addToast: (text, kind = "info") => {
    const id = `t_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
    set((s) => ({ toasts: [...s.toasts.slice(-3), { id, kind, text }] }));
    setTimeout(() => {
      get().dismissToast(id);
    }, 4000);
  },

  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),

  persistSnapshot: () => {
    const s = get();
    const snap: PersistedSnapshot = {
      dashboard: s.dashboard,
      spools: s.spools,
      archivedSpools: s.archivedSpools,
      prints: s.prints,
      maintenance: s.maintenance,
      shoppingItems: s.shoppingItems,
      dryingLogs: s.dryingLogs,
      settings: s.settings,
    };
    saveLocalSnapshot(snap);
    const nb = getNativeBridge();
    if (nb && typeof nb.updateWidgets === "function") {
      try {
        nb.updateWidgets(
          JSON.stringify({
            online: s.live.online,
            state: s.live.gcode_state,
            job: s.live.subtask_name,
            progress_pct: s.live.progress_pct,
            remaining_minutes: s.live.remaining_minutes,
            nozzle_temp: s.live.nozzle_temp,
            bed_temp: s.live.bed_temp,
            active_spool: s.live.active_print_filament?.spool_name || "",
            active_remaining_g: s.live.active_print_filament?.now_remaining_g ?? null,
          }),
        );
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

          // Zero-duplicate offline Bambu RFID auto-add when enabled in settings
          if (st.settings.auto_create_rfid_spools !== false && parsed.trays.length > 0) {
            for (const tr of parsed.trays) {
              if (!tr.is_rfid) continue;
              const slotIdx = curSlots.findIndex((sl) => sl.ams_id === tr.ams_id && sl.slot_id === tr.slot_id);
              const existingSlotSpoolId = slotIdx >= 0 ? curSlots[slotIdx]?.spool?.id ?? curSlots[slotIdx]?.spool_id ?? null : null;
              const decision = matchOrCreateBambuRfidSpool(curSpools, existingSlotSpoolId, tr);
              if (decision.action === "create_new") {
                const tempId = -Math.floor(Date.now() % 1000000);
                const created: Spool = { id: tempId, ...decision.draft };
                curSpools.unshift(created);
                enqueuePendingOp("spool_create", decision.draft as unknown as Record<string, unknown>);
                spoolsChanged = true;
                if (slotIdx >= 0 && curSlots[slotIdx]) {
                  curSlots[slotIdx] = { ...curSlots[slotIdx]!, spool: created, spool_id: tempId };
                }
              } else if (decision.action === "bind_existing") {
                const spIdx = curSpools.findIndex((sp) => sp.id === decision.spool_id);
                if (spIdx >= 0 && curSpools[spIdx]) {
                  curSpools[spIdx] = {
                    ...curSpools[spIdx]!,
                    tag_uid: decision.tag_uid,
                    color_name: decision.color_name,
                    is_rfid: true,
                  };
                  spoolsChanged = true;
                }
              }
            }
          }

          const nextLive: LivePrinterState = { ...st.live, ...parsed.livePatch };
          if (
            st.transportMode === "android_standalone" &&
            (nextLive.gcode_state === "RUNNING" || nextLive.gcode_state === "PAUSE")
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
        } catch {
          // ignore malformed MQTT frame
        }
        break;
      }
      case "qr_scanned": {
        try {
          const url = new URL(ev.raw);
          const token = url.searchParams.get("token") || "";
          const base = `${url.protocol}//${url.host}`;
          if (base && token) {
            void st.setPairingAndConnect({ pcBaseUrl: base, pairToken: token });
          }
        } catch {
          st.addToast(`QR: ${ev.raw}`, "info");
        }
        break;
      }
      case "wifi_auto_sync": {
        void st.refreshAll(true);
        break;
      }
      case "export_result": {
        st.addToast(ev.ok ? ev.detail || "Backup exported" : ev.detail || "Export failed", ev.ok ? "success" : "error");
        break;
      }
      case "backup_restored": {
        try {
          const parsed = JSON.parse(ev.json) as Partial<PersistedSnapshot>;
          if (parsed && Array.isArray(parsed.spools)) {
            set({
              spools: parsed.spools,
              prints: Array.isArray(parsed.prints) ? parsed.prints : st.prints,
              settings: parsed.settings ? { ...st.settings, ...parsed.settings } : st.settings,
            });
            st.persistSnapshot();
            st.addToast("Backup restored", "success");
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

    // 1. Hydrate local snapshot instantly for zero-flicker startup (especially offline Android)
    const snap = loadLocalSnapshot<PersistedSnapshot>();
    if (snap) {
      const mergedSettings: AppSettings = { ...DEFAULT_SETTINGS, ...(snap.settings || {}) };
      applyThemeAndLangToDom(mergedSettings.ui_theme, mergedSettings.language);
      set({
        dashboard: snap.dashboard || null,
        live: snap.dashboard?.printer || DEFAULT_LIVE,
        spools: snap.spools || [],
        archivedSpools: snap.archivedSpools || [],
        slots: snap.dashboard?.slots || [],
        prints: snap.prints || [],
        maintenance: snap.maintenance || [],
        shoppingItems: snap.shoppingItems || [],
        dryingLogs: snap.dryingLogs || [],
        settings: mergedSettings,
      });
    } else {
      applyThemeAndLangToDom(DEFAULT_SETTINGS.ui_theme, DEFAULT_SETTINGS.language);
    }

    // 2. Attach to the synchronous pre-mount Android bridge & drain any early buffered events!
    attachAndroidBridgeHandler({
      onEvent: (ev) => get().handleNativeEvent(ev),
      onAndroidBack: () => {
        if (get().activeTab !== "dashboard") {
          set({ activeTab: "dashboard" });
          return true;
        }
        return false;
      },
    });

    set({ booted: true });

    // 3. Initial sync from PC backend (or fallback cleanly to offline Android standalone)
    await get().refreshAll(false);

    // 4. Open live WebSocket on PC local mode for real-time telemetry updates
    if (!apiClient.isAndroidEnv() && typeof WebSocket !== "undefined") {
      const connectWs = () => {
        try {
          const proto = location.protocol === "https:" ? "wss:" : "ws:";
          const ws = new WebSocket(`${proto}//${location.host}/ws`);
          wsRef = ws;
          ws.onmessage = (msg) => {
            try {
              const data = JSON.parse(String(msg.data)) as { type?: string; data?: Partial<LivePrinterState> };
              if (data.type === "printer_state" && data.data) {
                set((s) => ({ live: { ...s.live, ...data.data } }));
              } else if (data.type === "refresh") {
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

    // 5. Periodic gentle background refresh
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
      const mergedSettings: AppSettings = { ...DEFAULT_SETTINGS, ...(dash.settings || {}) };
      applyThemeAndLangToDom(mergedSettings.ui_theme, mergedSettings.language);

      set({
        dashboard: dash,
        live: {
          ...(dash.printer || DEFAULT_LIVE),
          active_print_filament: dash.active_print_filament ?? dash.printer?.active_print_filament ?? null,
        },
        spools: dash.spools || [],
        slots: dash.slots || [],
        prints: dash.recent_prints || get().prints,
        settings: mergedSettings,
        transportMode: apiClient.getMode(),
        pendingOpsCount: loadPendingOps().length,
        loading: false,
        syncing: false,
        lastError: null,
      });
      get().persistSnapshot();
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
      const res = await apiClient.request<{ spools?: Spool[] } | Spool[]>(`/api/spools${qs}`);
      const list = Array.isArray(res) ? res : res.spools || [];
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
      const res = await apiClient.request<{ prints?: PrintJob[] } | PrintJob[]>("/api/prints?limit=120");
      const list = Array.isArray(res) ? res : res.prints || [];
      set({ prints: list });
      get().persistSnapshot();
    } catch {
      // keep cached prints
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
      const res = await apiClient.request<{ logs?: DryingLog[] } | DryingLog[]>("/api/drying-logs");
      const logs = Array.isArray(res) ? res : res.logs || [];
      set({ dryingLogs: logs });
      get().persistSnapshot();
    } catch {
      // keep cached
    }
  },

  updateSettings: async (patch: Partial<AppSettings>) => {
    const nextSettings: AppSettings = { ...get().settings, ...patch };
    applyThemeAndLangToDom(nextSettings.ui_theme, nextSettings.language);
    set({ settings: nextSettings });
    get().persistSnapshot();

    if (get().transportMode === "android_standalone") {
      enqueuePendingOp("settings_patch", patch as Record<string, unknown>);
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
      get().addToast(get().t("status.pc_connected"), "success");
      return true;
    } catch (err) {
      set({ transportMode: apiClient.getMode() });
      get().addToast(err instanceof Error ? err.message : "Cannot reach PC server", "error");
      return false;
    }
  },

  disconnectPc: () => {
    apiClient.setPairing({ pcBaseUrl: "", pairToken: "" });
    apiClient.setPcReachable(false);
    set({
      pairing: { pcBaseUrl: "", pairToken: "" },
      transportMode: apiClient.getMode(),
    });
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
