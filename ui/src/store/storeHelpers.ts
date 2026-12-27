import type {
  ActivePrintFilament,
  AppSettings,
  CatalogColorEntry,
  DashboardPayload,
  DryingLog,
  Language,
  LivePrinterState,
  MaintenanceItem,
  MaintenanceLog,
  PrintJob,
  PrinterConfig,
  ShoppingItem,
  SlotView,
  Spool,
  SpoolTareEntry,
  ThemeMode,
} from "../types/domain";
import { getNativeBridge } from "../platform/androidBridge";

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

/**
 * Unified persisted snapshot schema compatible with BOTH v10 UI and legacy v9 / Java
 * (`MainActivity.java`, `PrintProgressService.java`, `PrinterAppWidget.java`).
 */
export interface PersistedSnapshot {
  slot_forecasts?: LivePrinterState["slot_forecasts"];
  cc_sched?: (import("../types/domain").NextColorChange & { job: string }) | null;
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
  maintenance_logs?: MaintenanceLog[];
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
  android_conn_mode?: string;
  mobile_pair_token?: string;
  has_configured_printer?: boolean;
  active_print_filament?: LivePrinterState["active_print_filament"];
  catalog_colors?: CatalogColorEntry[];
  spool_tares?: SpoolTareEntry[];
  deleted_cloud_task_ids?: string[];
}

export interface PairClaimResponse {
  ok?: boolean;
  paired?: boolean;
  lan_base_url?: string;
  remote_base_url?: string;
  bundle?: PersistedSnapshot;
}

export const DEFAULT_SETTINGS: AppSettings = {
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
  per_nozzle_calibration: true,
  ams_change_waste_g: 0.1,
  waste_multiplier_pct: 2.0,
  auto_calibrate_waste_factor: true,
  waste_calibration_samples: 0,
  waste_last_calibrated_at: "",
  waste_last_drift_g: 0,
  ams_tray_drift_enabled: true,
  ams_tray_drift: {},
  auto_create_rfid_spools: true,
  ignore_ams_rfid: false,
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

export const DEFAULT_LIVE: LivePrinterState = {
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

export function applyThemeAndLangToDom(theme: ThemeMode, lang: Language): void {
  if (typeof document === "undefined") return;
  document.documentElement.lang = lang;
  if (theme === "light") {
    document.documentElement.classList.remove("dark");
  } else {
    document.documentElement.classList.add("dark");
  }
}

export function splitAndDedupeSpools(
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

export function hydrateSlotSpools(slots: SlotView[], spools: Spool[]): SlotView[] {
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

export function mergeRecentPrintsIntoFull(existing: PrintJob[], recent: PrintJob[]): PrintJob[] {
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

export function computeStatsFromPrints(prints: PrintJob[], activeSpools: Spool[], prCfg: PrinterConfig | null) {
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
  // Older servers estimated grams from time. Show no forecast for those.
  if (raw.is_approx_estimate && !raw.plan_source) {
    raw = { ...raw, estimated_total_g: 0, total_job_g: 0, has_usage_estimate: false,
      risk_level: "unknown", runout_risk: "unknown", backup_covered: false, shortfall_g: 0,
      used_so_far_g: 0, now_remaining_g: raw.spool_before_g, after_print_g: undefined };
  }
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
  const isOnline = !incoming?.awaiting_report && Boolean(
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
  const rawMerged = merged as Record<string, unknown>;
  const writeBlocked = Boolean(rawMerged.mqtt_write_blocked || rawMerged.mqtt_write_restricted);
  let nextLanMode = incoming?.lan_mode ?? base.lan_mode;
  if (incoming?.lan_mode === undefined && (incoming?.lan_connected !== undefined || rawMerged.lan_connected !== undefined)) {
    const lanConn = Boolean(incoming?.lan_connected ?? rawMerged.lan_connected);
    if (lanConn) {
      const nextTier = writeBlocked ? "lan_locked" : "lan_unlocked";
      nextLanMode = {
        tier: nextTier,
        lan_configured: true,
        ip_address: nextLanMode?.ip_address || "",
        mqtt_port: nextLanMode?.mqtt_port || 8883,
        lan_mqtt_connected: true,
        cloud_mqtt_connected: Boolean(rawMerged.cloud_mqtt_connected),
        connection_mode: String(rawMerged.connection_mode || "lan"),
        is_lan_only: nextLanMode?.is_lan_only ?? !rawMerged.cloud_mqtt_connected,
        developer_mode_unlocked: !writeBlocked,
        mqtt_write_restricted: writeBlocked,
        ftps_available: nextLanMode?.ftps_available ?? true,
        unlocked_features: nextLanMode?.unlocked_features || [],
        ams_hardware: nextLanMode?.ams_hardware,
        hms_alerts: nextLanMode?.hms_alerts || [],
        objects: nextLanMode?.objects || [],
      };
    } else if (nextLanMode && (nextLanMode.tier === "lan_unlocked" || nextLanMode.tier === "lan_locked")) {
      nextLanMode = {
        ...nextLanMode,
        tier: nextLanMode.ip_address ? "lan_configured_offline" : "cloud_only",
        lan_mqtt_connected: false,
      };
    }
  }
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
    bed_cooldown_target: incoming?.bed_cooldown_target ?? base.bed_cooldown_target,
    bed_cooldown_start_temp: incoming?.bed_cooldown_start_temp ?? base.bed_cooldown_start_temp,
    bed_cooldown_progress_pct: incoming?.bed_cooldown_progress_pct ?? base.bed_cooldown_progress_pct,
    active_print_filament: normalizeActivePrintFilament(rawFil),
    ...(nextLanMode ? { lan_mode: nextLanMode } : {}),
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
  const ipRaw = String(printerCfg?.ip_address || "").trim();
  const accessCode = String(printerCfg?.access_code || "").trim();
  const token = String(cloud?.token || "").trim();
  const uid = String(cloud?.uid || "").trim();
  const preferLan = Boolean(
    ipRaw && accessCode && (printerCfg?.lan_only || !token || !uid || (printerCfg?.lan_only == null && printerCfg?.connection_mode === "lan")),
  );

  if (preferLan) {
    const [hostPart, portPart] = ipRaw.includes(":") ? ipRaw.split(":", 2) : [ipRaw, ""];
    const portNum = portPart && /^\d+$/.test(portPart) ? Number(portPart) : 8883;
    try {
      nb.startMqtt(hostPart || ipRaw, portNum, "bblp", accessCode, serial, "lan");
      return;
    } catch {
      // fall through to Cloud MQTT if available
    }
  }

  if (printerCfg?.lan_only) return;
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

  if (ipRaw && accessCode) {
    const [hostPart, portPart] = ipRaw.includes(":") ? ipRaw.split(":", 2) : [ipRaw, ""];
    const portNum = portPart && /^\d+$/.test(portPart) ? Number(portPart) : 8883;
    try {
      nb.startMqtt(hostPart || ipRaw, portNum, "bblp", accessCode, serial, "lan");
    } catch {
      // ignore bridge errors
    }
  }
}

export function loadBundledAndroidCatalogColors(): CatalogColorEntry[] {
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

export function hexToRgbTuple(hex?: string | null): [number, number, number] | null {
  const c = String(hex || "").replace(/^#/, "").trim();
  if (c.length < 6) return null;
  const r = parseInt(c.slice(0, 2), 16);
  const g = parseInt(c.slice(2, 4), 16);
  const b = parseInt(c.slice(4, 6), 16);
  if (Number.isNaN(r) || Number.isNaN(g) || Number.isNaN(b)) return null;
  return [r, g, b];
}

export function findBestNonRfidSpoolMatch(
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
    } else if (dist === bestDist) {
      // The AMS cannot distinguish identical untagged reels.
      best = null;
    }
  }
  return best;
}

export function getActivePrinterFromList(printers: PrinterConfig[]): PrinterConfig | null {
  return printers.find((p) => Boolean(p.is_active)) || printers[0] || null;
}
