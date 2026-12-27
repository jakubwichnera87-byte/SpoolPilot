export type TabId = "dashboard" | "spools" | "history" | "gcode" | "settings";
export type Language = "en" | "pl";
export type ThemeMode = "dark" | "light";
export type TransportMode = "pc_local" | "android_paired" | "android_standalone";

export interface BackupCounts {
  active: number;
  archived: number;
  remaining_g: number;
  prints: number;
  printers: number;
  shopping_list: number;
  spool_drying_logs: number;
  maintenance_items: number;
  maintenance_logs?: number;
  favorites?: number;
}

export interface MaterialChange {
  material: string;
  from_count: number;
  from_g: number;
  to_count: number;
  to_g: number;
}

export interface BackupPreview {
  print_pending?: boolean;
  materials?: MaterialChange[];
  before: BackupCounts;
  after: BackupCounts;
  revision: string;
}

export interface Spool {
  empty_undo?: { op:string; used:number; remaining:number; since?:number; weighed?:string|null; stamp:string; previous:Partial<AppSettings> };
  id: number;
  client_uuid?: string | null;
  storage_location?: string;
  other_mount?: { printer_id: number; name: string; label: string };
  ean_barcode?: string;
  brand: string;
  material: string;
  subtype: string;
  color_name: string;
  rgba: string;
  hex?: string;
  label_weight: number;
  core_weight: number;
  weight_used: number;
  grams_used_since_last_weigh?: number;
  last_weighed_at?: string | null;
  remaining_g: number;
  theoretical_remaining_g?: number;
  total_deducted_g?: number;
  remaining_pct?: number;
  cost_per_kg: number;
  diameter_mm?: number | null;
  density_g_cm3?: number | null;
  flow_ratio?: number | null;
  pa_k?: number | null;
  tag_uid?: string;
  tray_uuid?: string;
  tray_info_idx?: string;
  is_rfid: boolean | number;
  is_refill?: boolean | number;
  archived: boolean | number;
  notes?: string;
  last_dried_at?: string | null;
  last_dried_hours?: number | null;
  last_dried_temp?: number | null;
  dry_interval_days?: number | null;
  drying_snoozed_until?: string | null;
  drying?: {
    custom_interval_days?: number | null;
    last_dried_at?: string | null;
  };
  drying_started_at?: string | null;
  drying_until?: string | null;
  drying_target_temp?: number | null;
  drying_status?: {
    level?: "ok" | "soon" | "due" | "overdue" | string;
    days_since_dried?: number | null;
    days_remaining?: number | null;
    recommended_temp_c?: number;
    recommended_hours?: number;
  } | null;
  dryer_active?: {
    started_at?: string;
    target_minutes?: number;
    temp_c?: number;
    remaining_minutes?: number;
  } | null;
  burn_rate?: {
    grams_per_day?: number;
    days_left?: number | null;
    prints_count?: number;
  } | null;
  updated_at?: string;
  cloud_spool_id?: number | null;
  created_at?: string;
}

export interface SlotView {
  assigned_at?: string;
  ams_id: number;
  slot_id: number;
  title: string;
  subtitle?: string;
  unit_group?: string;
  ams_type?: string;
  is_external?: boolean;
  spool: Spool | null;
  spool_id?: number | null;
  manual_lock?: boolean;
  unit_telemetry?: {
    humidity?: number | string | null;
    humidity_raw?: number | string | null;
    temp?: number | string | null;
  } | null;
  dryer_feed?: {
    active?: boolean;
    mode?: string;
    dryer_spool_id?: number;
    lan_rfid_disabled?: boolean;
    lan_profile_pushed?: boolean;
    rfid_drift?: boolean;
  } | null;
  hardware?: SlotView["live_tray"] | null;
  live_tray?: {
    present?: boolean;
    hex?: string;
    rgba?: string;
    tray_weight?: number;
    tray_uuid?: string;
    tray_type?: string;
    tray_sub_brands?: string;
    tray_info_idx?: string;
    tray_color?: string;
    tag_uid?: string;
    remain?: number | null;
    is_rfid?: boolean;
  } | null;
}

export interface ColorChangeScheduleItem {
  layer: number;
  remaining_min: number;
  filament: number;
  slot_label?: string;
  color?: string;
  ams_id?: number | null;
  slot_id?: number | null;
}

export interface NextColorChange {
  minutes?: number | null;
  layer?: number;
  filament?: number;
  slot_label?: string;
  color?: string;
  remaining_changes?: number;
  total_changes?: number;
  schedule?: ColorChangeScheduleItem[];
  total_min?: number;
  slicer_rem_cur?: number | null;
  time_factor?: number;
  start?: {
    filament?: number;
    slot_label?: string;
    color?: string;
    ams_id?: number | null;
    slot_id?: number | null;
  } | null;
  total_layers?: number;
}

export interface ColorChangeEvent {
  layer?: number;
  from_slot?: string;
  to_slot?: string;
  to_color?: string;
  to_name?: string;
  eta_minutes?: number | null;
  grams_before?: number;
}

export interface ActivePrintFilament {
  active?: boolean;
  is_printing?: boolean;
  job_title?: string;
  active_slot_label?: string;
  slot_label?: string;
  active_ams_id?: number | null;
  active_slot_id?: number | null;
  spool_id?: number | null;
  spool_name?: string;
  spool_label?: string;
  spool_color_hex?: string;
  hex?: string;
  before_print_g?: number;
  spool_before_g?: number;
  remaining_now_g?: number;
  used_so_far_g?: number;
  now_remaining_g?: number;
  spool_live_g?: number;
  total_job_g?: number;
  estimated_total_g?: number;
  raw_estimated_total_g?: number;
  ftps_status?: string;
  material_mismatch?: boolean;
  used_source?: string;
  plate_grams?: number;
  is_approx_estimate?: boolean;
  tracking_id?: number;
  plan_confirmed?: boolean;
  studio_offers?: { name: string; grams: number; layers?: number; plate?: number; material?: string }[];
  plan_owner?: { serial: string; task: string; subtask: string; captured: number };
  plan_source?: "studio" | "manual" | "3mf" | "cloud" | "printer" | "telemetry" | "unknown";
  remaining_needed_g?: number;
  to_use_g?: number;
  after_print_g?: number;
  spool_after_g?: number;
  has_usage_estimate?: boolean;
  risk_level?: "safe" | "risk" | "shortage" | "unknown";
  runout_risk?: "safe" | "risk" | "shortage" | "unknown";
  shortfall_g?: number;
  backup_covered?: boolean;
  pooled_after_print_g?: number | null;
  backup_spools?: AmsBackupSpoolCandidate[];
  drift_margin_g?: number;
  learned_tray_reserve_g?: number;
  finish_epoch?: number | null;
  skipped_objects_count?: number;
  skipped_object_names?: string[];
  skipped_saved_g?: number;
  next_color_change?: NextColorChange | null;
  upcoming_color_changes?: ColorChangeEvent[];
  source?: string;
  per_slot_grams?: Record<string, number>;
}

export interface AmsBackupSpoolCandidate {
  slot_label: string;
  ams_id: number;
  slot_id: number;
  spool_id: number;
  spool_label: string;
  remaining_g: number;
  hex?: string;
}

export interface ConnectionDiagnosticStep {
  id: string;
  label: string;
  status: "ok" | "warn" | "fail" | "skip";
  detail: string;
  latency_ms?: number | null;
}

export interface ConnectionDiagnosticReport {
  ok: boolean;
  summary: string;
  recommendation?: string;
  mode?: string;
  checked_at?: string;
  steps: ConnectionDiagnosticStep[];
}

export interface LanPlateObject {
  id: number;
  name: string;
  grams: number;
  skipped: boolean;
  saved_grams?: number;
}

export interface LanModePayload {
  tier: "lan_unlocked" | "lan_locked" | "lan_configured_offline" | "cloud_only" | string;
  lan_configured: boolean;
  ip_address?: string;
  mqtt_port?: number;
  lan_mqtt_connected: boolean;
  cloud_mqtt_connected?: boolean;
  connection_mode?: string;
  is_lan_only: boolean;
  developer_mode_unlocked: boolean;
  mqtt_write_restricted: boolean;
  mqtt_write_blocked_cmd?: string;
  ftps_available: boolean;
  unlocked_features: string[];
  ams_hardware?: {
    auto_switch_filament?: boolean | null;
    rfid_insert_read?: boolean | null;
    rfid_startup_read?: boolean | null;
    backup_groups?: string[][];
  };
  hms_alerts?: Array<{ code?: string; msg?: string; title?: string; severity?: string }>;
  objects?: LanPlateObject[];
}

export interface BayForecast {
  /** [layer, cumulative centigrams at midpoint, cumulative centigrams at end]. */
  layer_usage?: [number, number, number][];
  ams_id: number;
  slot_id: number;
  spool_id: number | null;
  material?: string | null;
  before_g: number | null;
  raw_g: number | null;
  planned_g: number | null;
  after_g: number | null;
  shortfall_g: number | null;
  risk: "unknown" | "safe" | "risk" | "shortage";
  source: "3mf" | "profile" | "archive" | "cache" | "telemetry" | "cloud" | "studio" | "manual" | "input" | "unknown" | "conflict";
  replacement?: boolean;
  learned_reserve_g?: number;
}

export interface SlotForecasts {
  plate?: number | null;
  skipped?: number[];
  nozzle_mm?: number | null;
  title?: string;
  layers?: number;
  state?: string;
  serial: string;
  task: string;
  subtask: string;
  job?: number | null;
  captured: number;
  rows: BayForecast[];
}

export interface LivePrinterState {
  skipped_ids?: number[];
  printer_info?: { stable_nozzle_diameter?: string };
  plate_idx?: number;
  slot_forecasts?: SlotForecasts | null;
  online: boolean;
  printer_online?: boolean;
  connected?: boolean;
  broker_connected?: boolean;
  awaiting_report?: boolean;
  last_report_ms?: number | null;
  lan_connected?: boolean;
  cloud_mqtt_connected?: boolean;
  connection_mode?: string;
  gcode_state: string;
  subtask_name: string;
  subtask_id?: string;
  task_id?: string;
  progress_pct: number;
  current_layer: number;
  total_layers: number;
  remaining_minutes: number;
  nozzle_temp: number;
  nozzle_target: number;
  bed_temp: number;
  bed_target: number;
  chamber_temp?: number | null;
  cooling_fan_pct?: number;
  aux_fan_pct?: number;
  chamber_fan_pct?: number;
  speed_level?: number;
  light_on?: boolean;
  chamber_light?: boolean;
  active_tray?: number | null;
  cover_url?: string;
  stage_label?: string;
  stage_pl?: string;
  bed_cooldown_watch?: boolean;
  bed_cooldown_waiting?: boolean;
  bed_cooldown_armed?: boolean;
  bed_cooldown_target?: number;
  bed_cooldown_start_temp?: number;
  bed_cooldown_progress_pct?: number;
  active_bed_cooling?: boolean;
  active_cool_fan_on?: boolean;
  finish_ready_to_clear?: boolean;
  plate_needs_clearing?: boolean;
  mqtt_connected?: boolean;
  cloud_session_expired?: boolean;
  cloud_session_error?: string;
  hms_alerts?: Array<{ code?: string; msg?: string; title?: string; severity?: string }>;
  skipped_objects_count?: number;
  skipped_object_names?: string[];
  active_print_filament?: ActivePrintFilament | null;
  lan_mode?: LanModePayload | null;
  ams_units?: Array<{
    id: number;
    trayMask?: number;
    humidity?: string | number | null;
    temp?: string | number | null;
    trays?: Array<Record<string, unknown>>;
  }>;
}

export interface PrinterConfig {
  lan_only?: boolean | null;
  id: number;
  avg_watts?: number;
  name: string;
  model: string;
  serial_number: string;
  ip_address?: string;
  access_code?: string;
  ams_type?: string;
  ams_count?: number;
  is_active: boolean | number;
  connection_mode?: string;
  total_print_hours?: number;
  hours_offset?: number;
  due_maint_count?: number;
}

export interface PrintBreakdown {
  stopped_layer?: number;
  base_before_stop_layer_g?: number;
  base_slicer_g: number;
  density_factor: number;
  density_delta_g: number;
  slicer_density_g_cm3: number | null;
  spool_density_g_cm3: number | null;
  density_source: string;
  startup_overhead_g: number;
  overhead_source: string;
  flow_cali_active: boolean;
  ams_swaps: number;
  ams_waste_g: number;
  ams_waste_skipped_reason: string;
  waste_pct: number;
  waste_source: string;
  waste_factor_g: number;
  total_deducted_g: number;
}

export interface PrintSlotUsage {
  nozzle_mm?: number | null;
  // History-only assignment. Never use as an inventory debit or refund.
  history_spool_id?: number;
  history_spool_name?: string;
  grams_used?: number;
  cost_pln?: number;
  ams_id?: number;
  slot_id?: number;
  slot_label?: string;
  spool_id?: number | null;
  spool_name?: string;
  color_hex?: string;
  grams: number;
  raw_grams?: number;
  material?: string;
  filament_type?: string;
  color?: string;
  accounting?: PrintBreakdown | null;
  breakdown?: PrintBreakdown | null;
}

export interface PrintJob {
  awaiting_cloud_usage?: boolean;
  settings?: {nozzle?: string | number} | null;
  subtask_id?: string | null;
  reported_task_id?: string | null;
  running_feed?: Record<string, {id: number; material: string}> | null;
  logged_grams?: number;
  id: number;
  source?: string;
  printer_id?: number | null;
  manual_op_id?: string;
  is_favorite?: boolean | number;
  cloud_task_id?: string | null;
  title: string;
  status: string;
  filament_grams: number;
  filament_type?: string;
  cost_pln?: number;
  energy_cost_pln?: number;
  energy_pln?: number;
  energy_kwh?: number;
  duration_seconds: number;
  started_at?: string | null;
  completed_at?: string | null;
  created_at?: string | null;
  thumbnail_url?: string | null;
  thumbnail_path?: string | null;
  cover_url?: string | null;
  spool_id?: number | null;
  slot_breakdown?: PrintSlotUsage[];
  notes?: string;
  grams_deducted?: number | boolean;
  planned_grams?: number;
  archive_3mf_path?: string | null;
  has_3mf?: boolean;
}

export interface MaintenanceItem {
  creation_op_id?: string;
  id: number;
  printer_id?: number | null;
  pct_worn?: number;
  name: string;
  description?: string;
  interval_hours: number;
  last_performed_hours: number;
  last_performed_at?: string | null;
  current_hours?: number;
  hours_since?: number;
  hours_remaining?: number;
  pct_used?: number;
  status?: "ok" | "soon" | "due" | "overdue" | string;
}

export interface MaintenanceLog {
  id: number;
  printer_id?: number | null;
  maintenance_item_id: number;
  item_name: string;
  performed_at: string;
  hours_at_maintenance: number;
  notes?: string | null;
}

export interface ShoppingItem {
  id: number;
  creation_op_id?: string;
  source_spool_id?: number | null;
  label_weight?: number;
  refill_qty?: number;
  spool_qty?: number;
  brand: string;
  material: string;
  subtype?: string;
  color_name: string;
  rgba?: string;
  hex?: string;
  quantity?: number;
  qty?: number;
  estimated_price_pln?: number;
  is_refill?: boolean | number;
  bought: boolean | number;
  note?: string;
  notes?: string;
  url?: string;
}

export interface ForecastShoppingItem {
  material: string;
  subtype?: string;
  color_name: string;
  rgba?: string;
  remaining_g: number;
  days_left: number | null;
  recommended_rolls: number;
  recommended_format?: "refill" | "with_spool" | string;
  urgency?: "order_now" | "order_soon" | "ok" | string;
  estimated_pln?: number;
}

export interface DryingLog {
  id: number;
  spool_id: number;
  spool_name?: string;
  temp_c: number;
  duration_hours?: number;
  duration_minutes?: number;
  dried_at: string;
  notes?: string;
}

export interface AppSettings {
  language: Language;
  ui_theme: ThemeMode;
  update_channel?: "stable" | "alpha" | string;
  currency: string;
  default_cost_per_kg: number;
  energy_cost_per_kwh: number;
  energy_night_rate_kwh: number;
  energy_night_tariff_enabled: boolean;
  energy_night_start: string;
  energy_night_end: string;
  energy_g12_midday_enabled: boolean;
  energy_g12_midday_start: string;
  energy_g12_midday_end: string;
  energy_g12_weekend_enabled: boolean;
  printer_avg_watts: number;
  low_spool_threshold_g: number;
  material_reserves_g?: Record<string, number>;
  notify_low_spool: boolean;
  per_print_overhead_g: number;
  dynamic_gcode_overhead: boolean;
  m983_flow_cal_overhead_g: number;
  track_manual_load_purge: boolean;
  manual_load_purge_g: number;
  use_density_correction: boolean;
  per_material_calibration: boolean;
  per_nozzle_calibration?: boolean;
  material_waste_factors?: Record<string, { waste_pct: number; samples?: number }>;
  ams_change_waste_g: number;
  waste_multiplier_pct: number;
  auto_calibrate_waste_factor: boolean;
  waste_calibration_samples: number;
  waste_last_calibrated_at: string;
  waste_last_drift_g: number;
  ams_tray_drift_enabled?: boolean;
  ams_tray_drift?: Record<string, {
    ams_id?: number;
    slot_id?: number;
    samples: number;
    ema_error_g: number;
    ema_ratio: number;
    max_under_read_g: number;
    run_dry_g: number;
    run_dry_samples: number;
    recommended_reserve_g: number;
    last_updated?: string;
  }>;
  auto_create_rfid_spools: boolean;
  ignore_ams_rfid: boolean;
  voice_tts_enabled: boolean;
  notify_print_finish: boolean;
  notify_print_failed: boolean;
  notify_bed_cooled: boolean;
  bed_cooled_temp_c: number;
  notify_drying_reminder: boolean;
  notify_maintenance_due: boolean;
  dry_days_pa_tpu: number;
  dry_days_petg_abs: number;
  dry_days_pla: number;
  pei_wash_interval_prints: number;
  prints_since_pei_wash: number;
  maintenance_warn_before_hours: number;
  bambu_cloud_region: string;
  cloud_sync_enabled: boolean;
  cloud_sync_interval_sec: number;
  backup_auto_enabled: boolean;
  backup_interval_hours: number;
  last_backup_at: string;
  debug_logging?: boolean;
  start_with_windows?: boolean;
  close_to_tray?: boolean;
  extra_reusable_spools?: number;
  reorder_lead_days?: number;
  [key: string]: unknown;
}

export interface DashboardPayload {
  slot_forecasts?: SlotForecasts | null;
  pi_server?: { architecture: string; uptime_seconds: number; free_mib: number; database_kib: number };
  has_configured_printer: boolean;
  archived_spools_count?: number;
  printer: LivePrinterState;
  lan_mode?: LanModePayload | null;
  active_print_filament?: ActivePrintFilament | null;
  printer_config: PrinterConfig | null;
  printers_list: PrinterConfig[];
  slots: SlotView[];
  spools: Spool[];
  filament_shopping_list?: {
    items: ForecastShoppingItem[];
    order_now_count: number;
    order_soon_count: number;
    total_recommended_rolls: number;
    estimated_total_pln: number;
    lead_days: number;
  };
  drying_alerts?: Array<Record<string, unknown>>;
  unread_notifications?: number;
  lan_base_url?: string;
  stats: {
    total_prints: number;
    completed_prints: number;
    failed_prints: number;
    total_grams: number;
    total_cost_pln: number;
    total_energy_pln: number;
    total_energy_kwh: number;
    combined_cost_pln: number;
    total_hours: number;
    motogodziny: number;
    active_spools_count: number;
    total_remaining_grams: number;
  };
  cloud: {
    authenticated: boolean;
    email: string;
    uid: string;
    region: string;
    last_sync_at?: string | null;
    last_ok?: boolean | null;
    last_error?: string | null;
    session_expired?: boolean;
    session_error?: string;
  };
  settings: AppSettings;
  recent_prints: PrintJob[];
}

export interface RepairSpoolPreview {
  spool_id: number;
  name?: string;
  spool_name?: string;
  material: string;
  subtype: string;
  color_before?: string;
  color_after?: string;
  old_color_name?: string;
  new_color_name?: string;
  color_changed?: boolean;
  before_remaining_g?: number;
  after_remaining_g?: number;
  recovered_g?: number;
  old_remaining_g?: number;
  new_remaining_g?: number;
  delta_g?: number;
  old_weight_used_g?: number;
  new_weight_used_g?: number;
  prints_affected: number;
  reasons?: string[];
}

export interface RepairPreviewResponse {
  ok: boolean;
  affected_spools_count: number;
  total_recovered_g: number;
  color_fixes_count: number;
  affected_spools: RepairSpoolPreview[];
}

export interface PendingMobileOp {
  id: string;
  submitted?: boolean;
  kind: string;
  ts: string;
  payload: Record<string, unknown>;
}

export interface CatalogColorEntry {
  manufacturer: string;
  material: string;
  color_name: string;
  hex_color: string;
}

export interface SpoolTareEntry {
  name: string;
  core_weight: number;
}

