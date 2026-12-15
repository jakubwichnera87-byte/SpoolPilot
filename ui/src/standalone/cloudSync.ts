/**
 * Standalone Android Bambu Cloud running-task grams & per-slot breakdown engine.
 * Verified against `tests/fixtures/cloud_tasks_grams.json`.
 */
import type { ActivePrintFilament, SlotView, Spool } from "../types/domain";
import { classifyRunoutRisk } from "./accountingLocal";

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
  const afterPrintRawG = hasEstimate ? Math.round((beforeG - remainingNeededG) * 10) / 10 : beforeG;
  const risk = hasEstimate
    ? classifyRunoutRisk(afterPrintRawG, params.driftMarginG ?? 10.0)
    : { level: "unknown" as const, shortfall_g: 0 };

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
    after_print_g: afterPrintRawG,
    has_usage_estimate: hasEstimate,
    risk_level: risk.level,
    shortfall_g: risk.shortfall_g,
    per_slot_grams: perSlotGrams,
    source: "android_cloud_standalone",
  };
}
