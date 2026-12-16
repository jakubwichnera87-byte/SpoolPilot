/**
 * Standalone Android Bambu Cloud running-task grams & per-slot breakdown engine.
 * Verified against `tests/fixtures/cloud_tasks_grams.json`.
 */
import type { ActivePrintFilament, AppSettings, PrintJob, SlotView, Spool } from "../types/domain";
import { buildFilamentAccountingBreakdown, classifyRunoutRisk, driftMarginG, gramsSinceWeigh, round2, wasteForMaterial } from "./accountingLocal";
import { evaluateAmsBackupCoverage } from "./amsBackup";

export interface CloudAmsMappingItem {
  ams?: number;
  amsId?: number;
  slotId?: number;
  sourceColor?: string;
  targetColor?: string;
  filamentId?: string;
  filamentType?: string;
  weight?: number | string;
}

export interface CloudTaskPayload {
  deviceId?: string;
  id: number | string;
  title?: string;
  status?: number;
  weight?: number | string;
  costTime?: number;
  cover?: string;
  amsDetailMapping?: CloudAmsMappingItem[];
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
    let amsId = 0;
    let slotId = 0;
    if (item.amsId !== undefined && item.slotId !== undefined) {
      amsId = Number(item.amsId);
      slotId = Number(item.slotId);
    } else {
      const flat = Number(item.ams ?? 0);
      if (flat === 254 || flat === 255) {
        amsId = 255;
        slotId = 0;
      } else {
        amsId = Math.floor(flat / 4);
        slotId = flat % 4;
      }
    }
    const key = `${amsId}:${slotId}`;
    perSlot[key] = Math.round(((perSlot[key] || 0) + w) * 10) / 10;
    mappedSum += w;
  }

  const rawWeight = Number(task.weight || 0);
  const totalJobG =
    Number.isFinite(rawWeight) && rawWeight > 0
      ? Math.round(rawWeight * 10) / 10
      : Math.round(mappedSum * 10) / 10;

  return { totalJobG, perSlotGrams: perSlot };
}

export function computeStandaloneActiveSpoolInfo(params: {
  task: CloudTaskPayload | null;
  progressPct: number;
  activeAmsId: number | null;
  activeSlotId: number | null;
  slots: SlotView[];
  spools: Spool[];
  driftMarginG?: number;
}): ActivePrintFilament | null {
  const { task, progressPct, activeAmsId, activeSlotId, slots, spools } = params;
  const pct = Math.max(0, Math.min(100, Number(progressPct || 0)));

  const matchedSlot =
    activeAmsId !== null && activeSlotId !== null
      ? slots.find((s) => s.ams_id === activeAmsId && s.slot_id === activeSlotId) || null
      : null;

  const spool =
    matchedSlot?.spool ||
    (matchedSlot?.spool_id ? spools.find((sp) => sp.id === matchedSlot.spool_id) || null : null);

  if (!spool && !task) return null;

  const { totalJobG, perSlotGrams } = task
    ? extractCloudTaskSlotGrams(task)
    : { totalJobG: 0, perSlotGrams: {} };

  const activeKey =
    activeAmsId !== null && activeSlotId !== null ? `${activeAmsId}:${activeSlotId}` : "";
  const slotJobG = (activeKey && perSlotGrams[activeKey]) || totalJobG;
  const hasEstimate = slotJobG > 0;

  const beforeG = spool ? Math.max(0, Math.round(spool.remaining_g * 10) / 10) : 0;
  const usedSoFarG = hasEstimate ? Math.round(slotJobG * (pct / 100) * 10) / 10 : 0;
  const remainingNeededG = hasEstimate ? Math.round((slotJobG - usedSoFarG) * 10) / 10 : 0;
  const nowRemainingG = Math.max(0, Math.round((beforeG - usedSoFarG) * 10) / 10);
  // Stock is debited on finalization, so the baseline still includes the whole job.
  const afterPrintRawG = hasEstimate ? Math.round((beforeG - slotJobG) * 10) / 10 : beforeG;
  const driftMargin = params.driftMarginG ?? (spool ? driftMarginG(spool) : 5);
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
    remaining_needed_g: remainingNeededG,
    after_print_g: Math.max(0, afterPrintRawG),
    has_usage_estimate: hasEstimate,
    risk_level: effectiveRisk,
    runout_risk: effectiveRisk,
    shortfall_g: risk.shortfall_g,
    backup_covered: backupInfo.backup_covered,
    pooled_after_print_g: backupInfo.pooled_after_print_g,
    backup_spools: backupInfo.backup_spools,
    per_slot_grams: perSlotGrams,
    source: "android_cloud_standalone",
  };
}

export function findRunningCloudTask(
  tasks: CloudTaskPayload[],
  subtaskName?: string,
): CloudTaskPayload | null {
  if (!Array.isArray(tasks) || tasks.length === 0) return null;
  // Bambu Cloud status=1 is actively running/printing
  const running = tasks.find((t) => Number(t.status) === 1);
  if (running) return running;
  const sub = String(subtaskName || "").trim().toLowerCase();
  if (sub) {
    const byTitle = tasks.find((t) => {
      const tt = String(t.title || "").trim().toLowerCase();
      return tt && (tt === sub || tt.includes(sub) || sub.includes(tt));
    });
    if (byTitle) return byTitle;
  }
  return null;
}

export function reconcileFinishedCloudTasksOffline(params: {
  tasks: CloudTaskPayload[];
  existingPrints: PrintJob[];
  spools: Spool[];
  slots: SlotView[];
  deletedCloudTaskIds?: string[];
  wasteMultiplierPct?: number;
  materialFactors?: AppSettings["material_waste_factors"];
  perPrintOverheadG?: number;
}): {
  newPrints: PrintJob[];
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

  const knownIds = new Set<string>(deletedCloudTaskIds.map((x) => String(x)));
  let maxKnownNumericId = 0;
  for (const p of existingPrints) {
    if (p.cloud_task_id) {
      const s = String(p.cloud_task_id);
      knownIds.add(s);
      const n = Number(s);
      if (Number.isFinite(n) && n > maxKnownNumericId) maxKnownNumericId = n;
    }
  }

  // Only deduct tasks newer than our latest known cloud_task_id (prevents retroactively re-deducting old history)
  if (maxKnownNumericId === 0) {
    return { newPrints: [], updatedSpools: spools, deductedCount: 0 };
  }

  const nextSpools = spools.map((s) => ({ ...s }));
  const newPrints: PrintJob[] = [];
  let deductedCount = 0;
  let nextTempPrintId = -Math.floor(Date.now() % 1000000);

  for (const task of tasks) {
    const tid = String(task.id ?? "").trim();
    if (!tid || knownIds.has(tid)) continue;
    const tidNum = Number(tid);
    if (Number.isFinite(tidNum) && tidNum <= maxKnownNumericId) continue;

    // status=2 (completed), status=3 (failed/cancelled)
    const stNum = Number(task.status);
    if (stNum !== 2 && stNum !== 3) continue;

    const { totalJobG, perSlotGrams } = extractCloudTaskSlotGrams(task);
    if (totalJobG <= 0) continue;

    // As on PC, status 3 gives only the planned weight. Wait for a measured correction.
    const cancelled = stNum === 3;
    const slotEntries = cancelled ? [] : Object.entries(perSlotGrams);
    const breakdownList: NonNullable<PrintJob["slot_breakdown"]> = [];
    let totalDeductedForJob = 0;
    const countBefore = deductedCount;

    for (const [slotKey, rawG] of slotEntries) {
      const [amsStr, slotStr] = slotKey.split(":");
      const amsId = Number(amsStr);
      const slotId = Number(slotStr);
      const sl = slots.find((x) => x.ams_id === amsId && x.slot_id === slotId);
      const spId = sl?.spool?.id ?? sl?.spool_id ?? null;
      const spIdx = spId != null ? nextSpools.findIndex((s) => s.id === spId) : -1;

      const { total_g, breakdown } = buildFilamentAccountingBreakdown(rawG, {
        ...wasteForMaterial(wasteMultiplierPct, params.materialFactors,
          nextSpools[spIdx]?.material || "PLA", nextSpools[spIdx]?.subtype),
        startup_overhead_g: perPrintOverheadG,
        add_overhead: breakdownList.length === 0,
        density_ratio: 1.0, // Cloud mode: never blindly assume 1.24
      });

      totalDeductedForJob += total_g;
      if (spIdx >= 0 && nextSpools[spIdx]) {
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
        ams_id: amsId,
        slot_id: slotId,
        slot_label: sl?.title || slotKey,
        spool_id: spId,
        spool_name: spIdx >= 0 ? nextSpools[spIdx]!.color_name : undefined,
        grams: total_g,
        raw_grams: rawG,
        breakdown,
      });
    }

    newPrints.push({
      id: nextTempPrintId--,
      cloud_task_id: tid,
      title: String(task.title || `Cloud Print #${tid}`),
      status: cancelled ? "cancelled" : "completed",
      planned_grams: totalJobG,
      grams_deducted: deductedCount > countBefore,
      filament_grams: cancelled ? 0 : round2(totalDeductedForJob || totalJobG),
      duration_seconds: Math.max(0, Math.round(Number(task.costTime || 0))),
      completed_at: new Date().toISOString().replace("T", " ").slice(0, 19),
      cover_url: task.cover || null,
      slot_breakdown: breakdownList,
    });
    knownIds.add(tid);
  }

  return { newPrints, updatedSpools: nextSpools, deductedCount };
}

