import type { AppSettings, BayForecast, LivePrinterState, PrinterConfig, SlotForecasts, SlotView } from "../types/domain";
import { agreedNozzle, buildFilamentAccountingBreakdown, classifyRunoutRisk, driftMarginG, round2, wasteForMaterial } from "./accountingLocal";
import { effectiveTrayDriftMarginG } from "./amsTrayDrift";
import { cloudSlotKey, extractCloudTaskSlotGrams, type CloudTaskPayload } from "./cloudSync";
import { materialConflict, slotIssue } from "./slotCheck";

const known = (id?: string) => !!id && id !== "0";

export function samePrint(plan: SlotForecasts, live: LivePrinterState, serial: string) {
  if (!known(plan.task) && !known(plan.subtask) &&
      ((plan.title && live.subtask_name && plan.title !== live.subtask_name) ||
       (plan.layers && live.total_layers && plan.layers !== live.total_layers))) return false;
  return !!serial && plan.serial === serial && Date.now() >= plan.captured - 60000 && Date.now() - plan.captured < 7 * 86400000 &&
    (!known(plan.task) || plan.task === live.task_id) && (!known(plan.subtask) || plan.subtask === live.subtask_id);
}

export function bayResult(
  slot: SlotView,
  source: BayForecast["source"],
  raw: number | null,
  grams: number | null,
  settings?: AppSettings,
  printer?: PrinterConfig | null,
): BayForecast {
  const sp = slot.spool;
  const before = sp?.remaining_g ?? null;
  const delta = grams != null && before != null ? round2(before - grams) : null;
  const baseMargin = sp ? driftMarginG(sp) : 5;
  const { effectiveMarginG: marginG, learnedReserveG } = sp && settings
    ? effectiveTrayDriftMarginG(
        baseMargin,
        settings.ams_tray_drift,
        printer?.serial_number,
        slot.ams_id,
        slot.slot_id,
        printer?.id,
        settings.ams_tray_drift_enabled !== false,
      )
    : { effectiveMarginG: baseMargin, learnedReserveG: 0 };
  const row: BayForecast = { ams_id: 0, slot_id: slot.slot_id, spool_id: sp?.id ?? null, before_g: before, material: sp?.material,
    raw_g: raw, planned_g: grams, source,
    after_g: delta == null ? null : Math.max(0, delta), shortfall_g: delta == null ? null : Math.max(0, -delta),
    risk: delta == null || !sp ? "unknown" : grams === 0 ? "safe" : classifyRunoutRisk(delta, marginG).level };
  if (learnedReserveG > 0) row.learned_reserve_g = learnedReserveG;
  return row;
}

export function phoneForecasts(live: LivePrinterState, printer: PrinterConfig | null | undefined, slots: SlotView[],
  settings: AppSettings, cloud?: CloudTaskPayload | null): SlotForecasts | null {
  if (printer?.ams_type !== "ams_lite" || !["RUNNING","PAUSE","PREPARE"].includes(live.gcode_state)) return null;
  const serial = printer.serial_number;
  const previous = live.slot_forecasts;
  const nozzle = Number(live.printer_info?.stable_nozzle_diameter);
  const mismatch = previous?.nozzle_mm && nozzle && nozzle !== previous.nozzle_mm;
  const prior = previous && samePrint(previous, live, serial)
    && !(previous.plate && live.plate_idx && previous.plate !== live.plate_idx)
    && !(previous.layers && live.total_layers && previous.layers !== live.total_layers) ? previous : null;
  const cloudStatus = Number(cloud?.status);
  const cloudActive = cloudStatus === 1 || (live.gcode_state === "PREPARE" && cloudStatus === 0);
  const task = !printer.lan_only && cloud && cloudActive && String(cloud.deviceId).toUpperCase() === serial.toUpperCase() &&
    [live.task_id,live.subtask_id].some(id => known(id) && id === String(cloud.id)) ? cloud : null;
  const mapped = task && extractCloudTaskSlotGrams(task);
  const keys = Object.keys(mapped?.perSlotGrams || {});
  const badPlan = task && mapped && (keys.includes("-1:-1") || task.amsDetailMapping?.some(item =>
    !Number.isFinite(Number(item.weight || 0)) || Number(item.weight) < 0) ||
    (Number(task.weight) > 0 && Math.abs(mapped.totalJobG - Number(task.weight)) > .05));
  const rows = slots.filter(s => s.ams_id === 0 && s.slot_id >= 0 && s.slot_id < 4).map(slot => {
    const sp = slot.spool, key = "0:" + slot.slot_id;
    const prev = prior?.rows.find(r => r.slot_id === slot.slot_id &&
      !(mismatch && (r.source === "archive" || r.source === "cache" || r.source === "profile")));
    const empty = bayResult(slot,"unknown",null,null,settings,printer);
    if (!sp || sp.archived) return empty;
    const issue = slotIssue(slot);
    const error = (issue && !(issue === "dash.wrong_tag" && settings.ignore_ams_rfid)) ||
      (!slot.dryer_feed?.active && (slot.live_tray ?? slot.hardware)?.present === false) ||
      task?.amsDetailMapping?.some(item => cloudSlotKey(item) === key && Number(item.weight) > 0 &&
      (materialConflict(sp.material, item.filamentType) || materialConflict(sp.material,item.targetFilamentType)));
    if (error || materialConflict(prev?.material ?? "",sp.material)) return bayResult(slot,"conflict",null,null,settings,printer);
    const raw = !badPlan && mapped && keys.length ? mapped.perSlotGrams[key] ?? 0 : null;
    if (prev?.layer_usage && (mismatch || live.skipped_ids?.some(id => !prior?.skipped?.includes(id)))) return empty;
    if (prev?.spool_id === sp.id && prev.planned_g != null && (raw == null || prev.source === "3mf" ||
        (prev.source !== "input" && prev.raw_g != null && Math.abs(prev.raw_g - raw) <= .05) || prev.replacement)) {
      return { ...prev, ...bayResult(slot,prev.source,prev.raw_g,prev.planned_g,settings,printer) };
    }
    const replaced = prev?.spool_id != null && prev.spool_id !== sp.id;
    const mass = raw ?? (replaced && prev.source !== "input" ? prev.raw_g : null);
    if (mass == null) return empty;
    // Without a layer profile, a change during a multicolour job needs a fresh per-reel estimate.
    if (replaced && live.progress_pct > 0 && mass > 0 &&
        (prior?.rows.filter(r => (r.planned_g ?? 0) > 0).length !== 1 || live.active_tray !== slot.slot_id))
      return { ...empty, replacement: true };
    if (prev?.replacement && prev.planned_g == null && !replaced) return prev;
    const needed = replaced ? round2(mass * Math.max(0,1-live.progress_pct/100)) : mass;
    const grams = needed > 0 ? buildFilamentAccountingBreakdown(needed, {
      ...wasteForMaterial(settings.waste_multiplier_pct, settings.material_waste_factors,
        sp.material, sp.subtype, settings.per_nozzle_calibration === false ? null :
          agreedNozzle(task?.nozzleDiameter, task?.nozzle_diameter, nozzle || null, prior?.nozzle_mm), settings.per_material_calibration), startup_overhead_g: settings.per_print_overhead_g,
      add_overhead: !replaced && key === keys[0],
    }).total_g : 0;
    return { ...bayResult(slot,raw == null && prev ? prev.source : "cloud",needed,grams,settings,printer), replacement: replaced };
  });
  return { serial, title:live.subtask_name, plate:prior?.plate ?? live.plate_idx, skipped:prior?.skipped,
    layers:live.total_layers || prior?.layers, state:live.gcode_state, nozzle_mm:prior?.nozzle_mm, task: live.task_id || "", subtask: live.subtask_id || "", job: prior?.job,
    captured: prior?.captured ?? Date.now(), rows };
}

/** Sparse cumulative centigrams. Hold the last completed value between active layers. */
export function layerUsed(live: LivePrinterState, row: BayForecast): number | null {
  const plan = live.slot_forecasts, points = row.layer_usage, layer = live.current_layer;
  if (!plan || !points?.length || row.source !== "3mf" || row.planned_g == null ||
      !plan.layers || (!known(plan.task) && !known(plan.subtask)) ||
      (known(plan.task) && plan.task !== live.task_id) || (known(plan.subtask) && plan.subtask !== live.subtask_id) ||
      (plan.plate && live.plate_idx && plan.plate !== live.plate_idx) ||
      (live.total_layers && plan.layers !== live.total_layers) ||
      live.skipped_ids?.some(id => !plan.skipped?.includes(id))) return null;
  if (live.gcode_state === "PREPARE") return 0;
  if (!["RUNNING","PAUSE"].includes(live.gcode_state) || !Number.isInteger(layer) || layer < 1 || layer > plan.layers) return null;
  let lo = 0, hi = points.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (points[mid]![0] <= layer) lo = mid + 1;
    else hi = mid;
  }
  if (!lo) return 0;
  const [at, middle, end] = points[lo - 1]!;
  const grams = (at === layer ? middle : end) / 100;
  return Number.isFinite(grams) && grams >= 0 && grams <= row.planned_g ? grams : null;
}

// Keep the large active reel card and the four smaller bay cards in agreement.
export function alignActive(live: LivePrinterState) {
  const info = live.active_print_filament;
  if (!info || info.active_ams_id !== 0) return;
  const row = live.slot_forecasts?.rows.find(r => r.slot_id === info.active_slot_id);
  if (!row) return;
  if (row.spool_id !== info.spool_id || row.planned_g == null) {
    live.active_print_filament = { ...info, has_usage_estimate: false, estimated_total_g: 0,
      raw_estimated_total_g: 0, total_job_g: 0, after_print_g: undefined, spool_after_g: undefined,
      risk_level:"unknown", runout_risk:"unknown", backup_covered:false, material_mismatch: row.source === "conflict" };
    return;
  }
  const preparing = live.gcode_state === "PREPARE" || (live.current_layer === 0 && live.total_layers > 0);
  const done = preparing ? 0
    : info.estimated_total_g && info.used_so_far_g != null && info.used_source && !["none","progress"].includes(info.used_source)
      ? info.used_so_far_g / info.estimated_total_g : live.progress_pct / 100;
  const byLayer = info.used_source === "printer" ? null : layerUsed(live, row);
  const used = byLayer ?? round2(row.planned_g * Math.max(0, Math.min(1, done)));
  live.active_print_filament = { ...info, before_print_g: row.before_g ?? undefined,
    used_source: byLayer != null ? "gcode" : info.used_source,
    estimated_total_g: row.planned_g, total_job_g: row.planned_g, raw_estimated_total_g: row.raw_g ?? undefined,
    now_remaining_g: Math.max(0,(row.before_g ?? 0)-used), spool_live_g: Math.max(0,(row.before_g ?? 0)-used),
    used_so_far_g: used, to_use_g: round2(row.planned_g - used),
    after_print_g: row.after_g ?? undefined, shortfall_g: row.shortfall_g ?? undefined,
    learned_tray_reserve_g: row.learned_reserve_g ?? info.learned_tray_reserve_g,
    risk_level: row.risk, runout_risk: row.risk, has_usage_estimate: true, material_mismatch:false };
}

export function shortageAlerts(plan: SlotForecasts, storage: Pick<Storage,"getItem"|"setItem">, send: (row: BayForecast) => void) {
  const key = "spoolpilot.shortage." + plan.serial;
  const job = known(plan.subtask) ? "sub:" + plan.subtask : known(plan.task) ? "task:" + plan.task : "local:" + (plan.job ?? plan.captured);
  let warned: Record<string,number> = {};
  try {
    const saved = JSON.parse(storage.getItem(key) || "null");
    if (saved?.job === job) warned = saved.warned || {};
  } catch { /* tolerate corrupt older snapshots */ }
  for (const row of plan.rows) {
    const bay = String(row.slot_id);
    if (row.risk === "unknown" || row.spool_id == null) continue;
    if (row.risk !== "shortage") delete warned[bay];
    else if (warned[bay] !== row.spool_id) {
      send(row);
      warned[bay] = row.spool_id;
    }
  }
  storage.setItem(key,JSON.stringify({job,warned}));
}
