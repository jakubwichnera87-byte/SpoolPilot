/**
 * Standalone Android Bambu Cloud running-task grams & per-slot breakdown engine.
 * Verified against `tests/fixtures/cloud_tasks_grams.json`.
 */
import type { ActivePrintFilament, AppSettings, LivePrinterState, PrintJob, SlotView, Spool } from "../types/domain";
import { agreedNozzle, buildFilamentAccountingBreakdown, classifyRunoutRisk, driftMarginG, gramsSinceWeigh, round2, wasteForMaterial } from "./accountingLocal";
import { effectiveTrayDriftMarginG } from "./amsTrayDrift";
import { beforeLastWeigh, utcMillis } from "./manualPrint";
import { materialConflict, slotIssue } from "./slotCheck";
import { evaluateAmsBackupCoverage } from "./amsBackup";

export interface CloudAmsMappingItem {
  ams?: number;
  amsId?: number;
  slotId?: number;
  sourceColor?: string;
  targetColor?: string;
  filamentId?: string;
  filamentType?: string;
  targetFilamentType?: string;
  weight?: number | string;
}

export interface CloudTaskPayload {
  nozzleDiameter?: string | number;
  nozzle_diameter?: string | number;
  modelId?: string | number;
  profileId?: string | number;
  plateIndex?: number;
  deviceId?: string;
  id: number | string;
  title?: string;
  status?: number;
  weight?: number | string;
  costTime?: number;
  endTime?: string;
  cover?: string;
  amsDetailMapping?: CloudAmsMappingItem[];
}

// Keep Bambu Cloud slot addressing aligned with backend/bambu_cloud.py.
// The API often populates amsId and slotId with zeros alongside a global ams index.
export function cloudSlotKey(item: CloudAmsMappingItem): string {
  const valid = (value: unknown) => {
    if (typeof value !== "number" && (typeof value !== "string" || !/^\d+$/.test(value.trim()))) return -1;
    const n = Number(value);
    return Number.isSafeInteger(n) && n >= 0 ? n : -1;
  };
  const flat = valid(item.ams), unit = valid(item.amsId), slot = valid(item.slotId);
  const local = (id: number) => id >= 0 && id < 64;
  const ht = (id: number) => id >= 128 && id < 253;
  const decode = (id: number) => Math.floor(id / 4) + ":" + (id % 4);
  if ([254, 255].includes(flat) || unit === 255 || [254, 255].includes(slot)) return "255:0";
  if (flat === 253 || [253, 254].includes(unit) || slot === 253) return "254:0";
  if (flat > 0 && unit <= 0 && slot <= 0 && local(flat)) return decode(flat);
  if (slot >= 512 || flat >= 512) return decode(slot >= 512 ? slot : flat);
  if (ht(unit) || ht(flat)) return (ht(unit) ? unit : flat) + ":" + (slot >= 0 && slot < 4 ? slot : 0);
  if (!local(flat) && !local(slot)) return "-1:-1";
  const ams = unit >= 0 && unit < 16 ? unit : Math.floor((local(flat) ? flat : slot) / 4);
  return ams + ":" + ((local(slot) ? slot : flat) % 4);
}

export function extractCloudTaskSlotGrams(task: CloudTaskPayload): {
  totalJobG: number;
  perSlotGrams: Record<string, number>;
} {
  const perSlot: Record<string, number> = {};
  const mapping = Array.isArray(task.amsDetailMapping) ? task.amsDetailMapping : [];
  let mappedSum = 0;

  for (const item of mapping) {
    const w = Number(item.weight || 0);
    if (!Number.isFinite(w) || w <= 0) continue;
    const key = cloudSlotKey(item);
    perSlot[key] = (perSlot[key] || 0) + w;
    mappedSum += w;
  }

  for (const [key, grams] of Object.entries(perSlot)) perSlot[key] = round2(grams);
  const rawWeight = Number(task.weight || 0);
  const totalJobG = round2(mappedSum || (Number.isFinite(rawWeight) && rawWeight > 0 ? rawWeight : 0));

  return { totalJobG, perSlotGrams: perSlot };
}

export function computeStandaloneActiveSpoolInfo(params: {
  task: CloudTaskPayload | null;
  progressPct: number;
  preparing?: boolean;
  carry?: ActivePrintFilament | null;
  serial?: string;
  printerId?: number | null;
  taskId?: string;
  subtaskId?: string;
  activeAmsId: number | null;
  activeSlotId: number | null;
  slots: SlotView[];
  spools: Spool[];
  settings?: AppSettings;
  driftMarginG?: number;
}): ActivePrintFilament | null {
  const { task, progressPct, activeAmsId, activeSlotId, slots, spools, settings } = params;
  const pct = params.preparing ? 0 : Math.max(0, Math.min(100, Number(progressPct || 0)));

  const matchedSlot =
    activeAmsId !== null && activeSlotId !== null
      ? slots.find((s) => s.ams_id === activeAmsId && s.slot_id === activeSlotId) || null
      : null;

  const issue = matchedSlot?.spool ? slotIssue(matchedSlot) : null;
  if (issue && !(issue === "dash.wrong_tag" && settings?.ignore_ams_rfid)) return null;
  const spool =
    matchedSlot?.spool ||
    (matchedSlot?.spool_id ? spools.find((sp) => sp.id === matchedSlot.spool_id) || null : null);

  if (!spool && !task) return null;

  const { totalJobG, perSlotGrams } = task
    ? extractCloudTaskSlotGrams(task)
    : { totalJobG: 0, perSlotGrams: {} };

  const activeKey =
    activeAmsId !== null && activeSlotId !== null ? `${activeAmsId}:${activeSlotId}` : "";
  const conflicting = !matchedSlot?.dryer_feed?.active && Boolean(task?.amsDetailMapping?.some(item => cloudSlotKey(item) === activeKey &&
    Number(item.weight) > 0 && (materialConflict(item.filamentType, spool?.material) ||
      materialConflict(item.targetFilamentType, spool?.material) || materialConflict(item.targetFilamentType, item.filamentType))));
  const reported = Number(task?.weight || 0);
  const mismatch = reported > 0 && Math.abs(reported - totalJobG) > 0.05;
  const mappedKeys = Object.keys(perSlotGrams);
  const cloudRawG = conflicting || mismatch ? 0 : mappedKeys.length
    ? perSlotGrams[activeKey] || 0
    : (activeAmsId === 255 || activeAmsId === 254) ? totalJobG : 0;
  // Carry only the paired PC's forecast, never a receipt or a fabricated Cloud task.
  const prior = params.carry;
  const owner = prior?.plan_owner;
  const known = (id?: string) => Boolean(id && id !== "0");
  const keepPlan = owner && owner.serial === params.serial && Date.now() >= owner.captured &&
    Date.now() - owner.captured < 7 * 86400000 && (known(owner.task) || known(owner.subtask)) &&
    (!known(owner.task) || owner.task === params.taskId) && (!known(owner.subtask) || owner.subtask === params.subtaskId) &&
    prior?.active_ams_id === activeAmsId && prior.active_slot_id === activeSlotId &&
    spool && spool.id === prior.spool_id && matchedSlot && !issue && !conflicting && !mismatch &&
    (!task || (cloudRawG > 0 && Math.abs(cloudRawG - Number(prior.raw_estimated_total_g)) < 0.06)) &&
    ["3mf", "manual", "studio", "cloud"].includes(prior.plan_source || "") ? prior : null;

  let slotJobG = keepPlan?.estimated_total_g || keepPlan?.total_job_g || 0;
  if (!keepPlan && cloudRawG > 0) {
    if (settings && spool) {
      const nozzle = settings.per_nozzle_calibration === false
        ? null
        : agreedNozzle(task?.nozzleDiameter, task?.nozzle_diameter);
      const isPrimaryKey = mappedKeys.length === 0 || activeKey === mappedKeys[0];
      slotJobG = buildFilamentAccountingBreakdown(cloudRawG, {
        ...wasteForMaterial(
          settings.waste_multiplier_pct,
          settings.material_waste_factors,
          spool.material,
          spool.subtype,
          nozzle,
          settings.per_material_calibration,
        ),
        startup_overhead_g: settings.per_print_overhead_g,
        add_overhead: isPrimaryKey,
      }).total_g;
    } else {
      slotJobG = cloudRawG;
    }
  }
  const hasEstimate = slotJobG > 0;

  const beforeG = spool ? Math.max(0, Math.round(spool.remaining_g * 10) / 10) : 0;
  let usedSoFarG = hasEstimate ? Math.round(slotJobG * (pct / 100) * 10) / 10 : 0;
  // Monotonic live tracking on Standalone Android (matches PC backend core.py):
  // never drop used_so_far_g backward on brief mc_percent=0 glitches mid-print.
  if (
    !params.preparing &&
    hasEstimate &&
    prior &&
    prior.spool_id != null &&
    prior.spool_id === spool?.id &&
    prior.active_ams_id === activeAmsId &&
    prior.active_slot_id === activeSlotId &&
    typeof prior.used_so_far_g === "number" &&
    prior.used_so_far_g > usedSoFarG
  ) {
    usedSoFarG = Math.min(slotJobG, Math.round(prior.used_so_far_g * 10) / 10);
  }
  const remainingNeededG = hasEstimate ? Math.round(Math.max(0, slotJobG - usedSoFarG) * 10) / 10 : 0;
  const nowRemainingG = Math.max(0, Math.round((beforeG - usedSoFarG) * 10) / 10);
  // Stock is debited on finalization, so the baseline still includes the whole job.
  const afterPrintRawG = hasEstimate ? Math.round((beforeG - slotJobG) * 10) / 10 : beforeG;
  const baseMargin = params.driftMarginG ?? (spool ? driftMarginG(spool) : 5);
  const { effectiveMarginG: driftMargin, learnedReserveG } =
    params.driftMarginG == null && settings && activeAmsId !== null && activeSlotId !== null
      ? effectiveTrayDriftMarginG(
          baseMargin,
          settings.ams_tray_drift,
          params.serial,
          activeAmsId,
          activeSlotId,
          params.printerId,
          settings.ams_tray_drift_enabled !== false,
        )
      : { effectiveMarginG: baseMargin, learnedReserveG: 0 };
  const risk = hasEstimate && spool
    ? classifyRunoutRisk(afterPrintRawG, driftMargin)
    : { level: "unknown" as const, shortfall_g: 0 };

  const hydratedSlots = slots.map((sl) => ({
    ...sl,
    spool:
      sl.spool ||
      (sl.spool_id ? spools.find((sp) => sp.id === sl.spool_id) || null : null),
  }));
  const backupInfo = evaluateAmsBackupCoverage({
    active_spool: spool,
    active_ams_id: activeAmsId,
    active_slot_id: activeSlotId,
    slots: hydratedSlots,
    after_print_g: hasEstimate ? afterPrintRawG : null,
    drift_margin_g: driftMargin,
  });
  const effectiveRisk =
    backupInfo.backup_covered && (risk.level === "shortage" || risk.level === "risk")
      ? ("safe" as const)
      : risk.level;

  return {
    active: true,
    job_title: task?.title || "",
    active_slot_label: matchedSlot?.title || (activeAmsId === 255 ? "External" : activeKey || "AMS"),
    active_ams_id: activeAmsId,
    active_slot_id: activeSlotId,
    spool_id: spool?.id ?? null,
    spool_name: spool
      ? `${spool.brand} ${spool.material}${spool.subtype ? " " + spool.subtype : ""} ${spool.color_name}`.trim()
      : "",
    spool_color_hex: spool?.rgba ? "#" + spool.rgba.slice(0, 6) : "#00AE42",
    before_print_g: beforeG,
    used_so_far_g: usedSoFarG,
    now_remaining_g: nowRemainingG,
    total_job_g: slotJobG,
    estimated_total_g: slotJobG,
    raw_estimated_total_g: keepPlan?.raw_estimated_total_g ?? cloudRawG,
    plate_grams: keepPlan?.plate_grams ?? (mismatch ? 0 : totalJobG),
    plan_source: keepPlan?.plan_source ?? (task ? "cloud" : "unknown"),
    plan_owner: keepPlan?.plan_owner, plan_confirmed: keepPlan?.plan_confirmed,
    remaining_needed_g: remainingNeededG,
    after_print_g: Math.max(0, afterPrintRawG),
    has_usage_estimate: hasEstimate,
    risk_level: effectiveRisk,
    runout_risk: effectiveRisk,
    shortfall_g: risk.shortfall_g,
    drift_margin_g: driftMargin,
    learned_tray_reserve_g: learnedReserveG > 0 ? learnedReserveG : undefined,
    backup_covered: backupInfo.backup_covered,
    pooled_after_print_g: backupInfo.pooled_after_print_g,
    backup_spools: backupInfo.backup_spools,
    per_slot_grams: perSlotGrams,
    source: "android_cloud_standalone",
  };
}

/** Match only an unambiguous receipt from this printer. A title can be reused. */
export function offlineResult(tasks: CloudTaskPayload[], live: LivePrinterState, serial?: string) {
  if (!serial || live.online || !["RUNNING","PAUSE","PREPARE","PAUSED","PRINTING"].includes(live.gcode_state)) return null;
  const ids = [live.task_id, live.subtask_id].filter(id => id && id !== "0" && id !== "-1");
  const matches = tasks.filter(task => task.deviceId?.trim().toUpperCase() === serial &&
    ids.includes(String(task.id ?? "").trim()));
  if (matches.length !== 1) return null;
  const status = Number(matches[0]!.status);
  return status === 2 ? "FINISH" : status === 3 ? "FAILED" : null;
}

export function findRunningCloudTask(
  tasks: CloudTaskPayload[],
  subtaskName?: string,
  subtaskId?: string,
  taskId?: string,
): CloudTaskPayload | null {
  if (!Array.isArray(tasks) || tasks.length === 0) return null;
  // A stale task can stay "running" in the cloud after the next job starts.
  // Never apply it to a new, identified job, even if the titles are identical.
  const ids = [subtaskId, taskId].filter(id => id && id !== "0");
  if (ids.length) {
    const matches = tasks.filter(t => ids.includes(String(t.id)) && [0, 1].includes(Number(t.status)));
    return matches.length === 1 ? matches[0]! : null;
  }
  // Bambu Cloud status=1 is actively running/printing
  const running = tasks.find((t) => Number(t.status) === 1);
  if (running) return running;
  const sub = String(subtaskName || "").trim().toLowerCase();
  if (sub) {
    const byTitle = tasks.find((t) => {
      const tt = String(t.title || "").trim().toLowerCase();
      return Number(t.status ?? 0) === 0 && tt && (tt === sub || tt.includes(sub) || sub.includes(tt));
    });
    if (byTitle) return byTitle;
  }
  return null;
}

export function reconcileFinishedCloudTasksOffline(params: {
  tasks: CloudTaskPayload[];
  printer?: {id: number; serial_number: string} | null;
  existingPrints: PrintJob[];
  spools: Spool[];
  slots: SlotView[];
  deletedCloudTaskIds?: string[];
  observedSlots?: Map<string, Record<string, number>>;
  observedNozzles?: Map<string, number>;
  perNozzle?: boolean;
  perMaterial?: boolean;
  wasteMultiplierPct?: number;
  materialFactors?: AppSettings["material_waste_factors"];
  perPrintOverheadG?: number;
}): {
  newPrints: PrintJob[];
  mergedPrints: PrintJob[];
  updatedSpools: Spool[];
  deductedCount: number;
} {
  const {
    tasks,
    existingPrints,
    spools,
    slots,
    deletedCloudTaskIds = [],
    wasteMultiplierPct = 2.0,
    perPrintOverheadG = 1.5,
  } = params;

  const isOpen = (job: PrintJob) => (["printing","finalizing","needs_review"].includes(job.status)
      || (job.status === "completed" && job.awaiting_cloud_usage === true))
    && !job.grams_deducted && job.logged_grams == null && !job.slot_breakdown?.length;
  const printer = params.printer;
  const serial = printer?.serial_number?.trim().toUpperCase();
  const replacements = new Map<number,PrintJob>();
  const aliases = new Map<string,PrintJob[]>();
  const knownIds = new Set<string>(deletedCloudTaskIds.map((x) => String(x)));
  let maxKnownNumericId = 0;
  for (const p of existingPrints) {
    if (p.source !== "manual") {
      const identifiers = p.cloud_task_id ? [p.cloud_task_id] : [p.subtask_id, p.reported_task_id];
      for (const key of new Set(identifiers.map(v => String(v || "").trim()))) {
        if (!key || key === "0" || key === "-1") continue;
        const rows = aliases.get(key) ?? [];
        rows.push(p);
        aliases.set(key,rows);
      }
    }
    if (p.cloud_task_id) {
      const s = String(p.cloud_task_id);
      if (!isOpen(p)) knownIds.add(s);
      const n = Number(s);
      if (Number.isFinite(n) && n > maxKnownNumericId) maxKnownNumericId = n;
    }
  }

  const nextSpools = spools.map((s) => ({ ...s }));
  const newPrints: PrintJob[] = [];
  let deductedCount = 0;
  const reservedIds = new Set(existingPrints.map(p => p.id));
  let nextTempPrintId = -Math.max(1, Date.now());

  for (const task of tasks) {
    const tid = String(task.id ?? "").trim();
    if (!tid || tid === "0" || tid === "-1" || knownIds.has(tid)) continue;
    const device = task.deviceId?.trim().toUpperCase();
    if (device && serial && device !== serial) continue;
    // A PC snapshot may contain the running row even on the first print.
    // Keep its stable local ID and annotations. A filename never binds a receipt.
    const matches = aliases.get(tid) ?? [];
    const open = matches[0];
    if (open && (matches.length !== 1 || !isOpen(open) || replacements.has(open.id)
      || !serial || device !== serial || !printer?.id || printer.id !== open.printer_id)) continue;
    if (open && !open.cloud_task_id) {
      const other = [open.subtask_id,open.reported_task_id].find(v => v && v !== tid && v !== "0");
      if (other && tasks.some(t => String(t.id) === other && [2,3].includes(Number(t.status)))) continue;
    }
    const tidNum = Number(tid);
    const observed = params.observedSlots?.get(tid);
    const nozzle = agreedNozzle(task.nozzleDiameter, task.nozzle_diameter, open?.settings?.nozzle,
      params.observedNozzles?.get(tid));
    // Without a history baseline accept only a job witnessed running on this printer.
    // The usual history and deletion checks above still prevent a second debit.
    if (!open && !observed && (!maxKnownNumericId || !Number.isSafeInteger(tidNum) || tidNum <= maxKnownNumericId)) continue;

    // status=2 (completed), status=3 (failed/cancelled)
    const stNum = Number(task.status);
    if (stNum !== 2 && stNum !== 3) continue;
    if (open?.awaiting_cloud_usage && stNum !== 2) continue;

    const { totalJobG, perSlotGrams } = extractCloudTaskSlotGrams(task);
    if (totalJobG <= 0 && !(open && stNum === 3)) continue;

    // As on PC, status 3 gives only the planned weight. Wait for a measured correction.
    const cancelled = stNum === 3;
    const end = utcMillis(task.endTime);
    const finished = new Date(Number.isFinite(end) ? end : Date.now()).toISOString();
    let slotEntries: [string, number][] = cancelled ? [] : Object.entries(perSlotGrams);
    if (!cancelled && slotEntries.length === 0 && totalJobG > 0) {
      const feedKeys = open?.running_feed ? Object.keys(open.running_feed) : [];
      const obsKeys = observed ? Object.keys(observed) : [];
      if (feedKeys.length === 1) {
        slotEntries = [[feedKeys[0]!, totalJobG]];
      } else if (obsKeys.length === 1) {
        slotEntries = [[obsKeys[0]!, totalJobG]];
      } else {
        const ext = slots.find((sl) => (sl.ams_id === 255 || sl.ams_id === 254) && (sl.spool || sl.spool_id));
        const hasAmsSpool = slots.some((sl) => sl.ams_id !== 255 && sl.ams_id !== 254 && (sl.spool || sl.spool_id));
        if (ext && !hasAmsSpool) {
          slotEntries = [[`${ext.ams_id}:${ext.slot_id}`, totalJobG]];
        }
      }
    }
    const breakdownList: NonNullable<PrintJob["slot_breakdown"]> = [];
    let totalDeductedForJob = 0;
    const countBefore = deductedCount;

    for (const [slotKey, rawG] of slotEntries) {
      const [amsStr, slotStr] = slotKey.split(":");
      const amsId = Number(amsStr);
      const slotId = Number(slotStr);
      const sl = slots.find((x) => x.ams_id === amsId && x.slot_id === slotId);
      const assigned = sl?.spool?.id ?? sl?.spool_id ?? null;
      const feed = open?.running_feed;
      const saved = feed?.[slotKey];
      const candidate = feed != null ? saved?.id ?? null : observed ? observed[slotKey] ?? null : assigned;
      const feedConflict = saved && observed && observed[slotKey] !== saved.id;
      const current = spools.find(sp => sp.id === candidate);
      const conflict = sl && current && assigned === candidate && slotIssue({ ...sl, spool: current });
      const materials = (task.amsDetailMapping ?? []).filter(item => cloudSlotKey(item) === slotKey && Number(item.weight) > 0)
        .flatMap(item => [item.targetFilamentType?.trim(), item.filamentType?.trim()]).filter(Boolean);
      const wrongMaterial = !sl?.dryer_feed?.active && materials.some(m => materialConflict(m, current?.material));
      const replaced = !observed && sl?.assigned_at && utcMillis(sl.assigned_at) > end;
      const changedDuringPrint = !observed && feed == null && sl?.assigned_at && open?.started_at
        && utcMillis(sl.assigned_at) > utcMillis(open.started_at);
      const spId = conflict || wrongMaterial || (replaced && feed == null) || changedDuringPrint ||
        feedConflict || materialConflict(saved?.material,current?.material) ||
        !current || current.archived || amsId < 0 ? null : candidate;
      const spIdx = spId != null ? nextSpools.findIndex((s) => s.id === spId) : -1;

      const { total_g, breakdown } = buildFilamentAccountingBreakdown(rawG, {
        ...wasteForMaterial(wasteMultiplierPct, params.materialFactors,
          nextSpools[spIdx]?.material || materials[0] || "PLA", nextSpools[spIdx]?.subtype,
          params.perNozzle === false ? null : nozzle, params.perMaterial),
        startup_overhead_g: perPrintOverheadG,
        add_overhead: breakdownList.length === 0,
        density_ratio: 1.0, // Cloud mode: never blindly assume 1.24
      });

      totalDeductedForJob += total_g;
      // A delayed Cloud task still belongs in history. Each reel has its
      // own last weighing, so other slots in the same print may need a debit.
      if (spIdx >= 0 && nextSpools[spIdx] && !beforeLastWeigh(finished, nextSpools[spIdx].last_weighed_at)) {
        const sp = nextSpools[spIdx]!;
        const newUsed = round2((sp.weight_used || 0) + total_g);
        const sinceWeigh = gramsSinceWeigh(sp);
        const theoretical = Math.round(((sp.label_weight || 1000) - newUsed) * 10) / 10;
        nextSpools[spIdx] = {
          ...sp,
          weight_used: newUsed,
          grams_used_since_last_weigh: round2(sinceWeigh + total_g),
          theoretical_remaining_g: theoretical,
          remaining_g: Math.max(0, theoretical),
        };
        deductedCount += 1;
      }

      breakdownList.push({
        nozzle_mm: nozzle,
        ams_id: amsId,
        slot_id: slotId,
        slot_label: sl?.title || (amsId < 0 ? "—" : slotKey),
        spool_id: spId,
        filament_type: materials[0],
        spool_name: spIdx >= 0 ? nextSpools[spIdx]!.color_name : undefined,
        grams: total_g,
        raw_grams: rawG,
        breakdown,
      });
    }

    while (reservedIds.has(nextTempPrintId)) nextTempPrintId--;
    const finishedJob: PrintJob = {
      ...open,
      id: open?.id ?? nextTempPrintId--,
      printer_id: open?.printer_id ?? printer?.id,
      running_feed: undefined,
      awaiting_cloud_usage: undefined,
      cloud_task_id: tid,
      title: String(open?.title || task.title || `Cloud Print #${tid}`),
      status: cancelled ? "cancelled" : "completed",
      planned_grams: totalJobG || open?.planned_grams || 0,
      grams_deducted: deductedCount > countBefore,
      filament_grams: cancelled ? 0 : round2(totalDeductedForJob || totalJobG),
      duration_seconds: Math.max(0, Math.round(Number(task.costTime || 0))),
      completed_at: finished.replace("T", " ").replace(/(?:\.000)?Z$/, ""),
      cover_url: task.cover || null,
      slot_breakdown: breakdownList,
    };
    if (open) replacements.set(open.id,finishedJob);
    else newPrints.push(finishedJob);
    knownIds.add(tid);
  }

  const mergedPrints = replacements.size || newPrints.length
    ? [...newPrints, ...existingPrints.map(row => replacements.get(row.id) ?? row)] : existingPrints;
  return { newPrints, mergedPrints, updatedSpools: nextSpools, deductedCount };
}

