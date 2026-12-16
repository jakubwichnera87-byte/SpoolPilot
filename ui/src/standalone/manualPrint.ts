import type { AppSettings, PrintJob, Spool } from "../types/domain";
import { round2, roundDecimal } from "./accountingLocal";

export type ManualPrint = {
  title: string;
  status: "completed" | "cancelled" | "failed";
  filament_grams: number;
  duration_minutes: number;
  spool_id: number | null;
  notes: string;
};

export function manualRecord(draft: ManualPrint, spool: Spool | undefined, settings: AppSettings,
  stamp: string, id: number, operation: string): { print: PrintJob; updated?: Spool } {
  const title = draft.title.trim();
  const valid = (value: number) => Number.isFinite(value) && value >= 0 && value <= 100000;
  if (!title || !valid(draft.filament_grams) || !valid(draft.duration_minutes) ||
    !["completed", "failed", "cancelled"].includes(draft.status) ||
    (spool?.id ?? null) !== draft.spool_id || spool?.archived) throw new Error("Invalid print");
  const grams = round2(draft.filament_grams);
  const duration = roundDecimal(draft.duration_minutes * 60, 0);
  const kwh = roundDecimal(duration / 3600 * (settings.printer_avg_watts / 1000), 3);
  const cost = round2(grams / 1000 * (spool?.cost_per_kg ?? settings.default_cost_per_kg));
  const when = stamp.replace("T", " ").slice(0, 19);
  const print: PrintJob = {
    id, manual_op_id: operation, title, status: draft.status,
    duration_seconds: duration, created_at: when, completed_at: when,
    notes: draft.notes.trim(), filament_grams: grams, planned_grams: grams,
    filament_type: spool ? [spool.material, spool.subtype].filter(Boolean).join(" ") : "PLA",
    cost_pln: cost, energy_kwh: kwh, energy_cost_pln: round2(kwh * settings.energy_cost_per_kwh),
    grams_deducted: !!spool && grams > 0,
    slot_breakdown: spool ? [{
      spool_id: spool.id, material: spool.material,
      spool_name: [spool.brand, spool.material, spool.subtype, spool.color_name].filter(Boolean).join(" "),
      color_hex: "#" + (spool.rgba || spool.hex || "00AE42").replace(/^#/, "").slice(0, 6), grams, cost_pln: cost,
    }] : [],
  };
  if (!spool || grams === 0) return { print };
  const used = round2(spool.weight_used + grams);
  const net = round2(spool.label_weight - used);
  const remaining = Math.max(net, 0);
  return { print, updated: {
    ...spool, weight_used: used, remaining_g: remaining, theoretical_remaining_g: net,
    remaining_pct: roundDecimal(100 * remaining / Math.max(1, spool.label_weight), 1),
    grams_used_since_last_weigh: round2((spool.grams_used_since_last_weigh ?? 0) + grams),
  } };
}
