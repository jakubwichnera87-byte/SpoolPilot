import type { AppSettings, PrintJob, SlotView, Spool } from "../types/domain";

export type A1Model = "A1 Mini" | "A1";

export function a1Model(input?: string): A1Model | undefined {
  const name = input?.trim().toUpperCase().replace(/^BAMBU LAB\s*/, "").replace(/[ _-]/g, "");
  if (name === "A1MINI" || name === "A1M" || name === "N1") return "A1 Mini";
  if (name === "A1" || name === "N2S") return "A1";
}

export function planRepeat(job: PrintJob, spools: Spool[] | ReadonlyMap<number, Spool>, slots: SlotView[], copies: number, reserve: number) {
  if (!Number.isSafeInteger(copies) || copies < 1 || copies > 999 ||
    !Number.isFinite(reserve) || reserve < 0 || reserve > 10000) return null;
  const portions = job.slot_breakdown?.length ? job.slot_breakdown : [{ spool_id: job.spool_id, grams: job.filament_grams }];
  const weights = new Map<number, number>();
  let complete = true;
  for (const row of portions) {
    const grams = Number(row.grams ?? row.grams_used);
    if (!row.spool_id || !Number.isFinite(grams) || grams <= 0) {
      complete = false;
      continue;
    }
    weights.set(row.spool_id, (weights.get(row.spool_id) ?? 0) + grams);
  }
  // Aggregate repeated use of the same reel before subtracting the safety margin.
  const rows = [...weights].map(([id, grams]) => {
    const current = Array.isArray(spools) ? spools.find(s => s.id === id) : spools.get(id);
    const spool = current?.archived ? undefined : current;
    const slot = slots.find(s => (s.spool_id ?? s.spool?.id) === id);
    const needed = Math.ceil(grams * 100 - 1e-7) * copies;
    // remaining_g is rounded to a tenth for display. Prefer the actual net mass.
    const net = spool && Number.isFinite(spool.label_weight) && Number.isFinite(spool.weight_used)
      ? spool.label_weight - spool.weight_used : spool?.remaining_g;
    const available = net != null && Number.isFinite(net)
      ? Math.floor(Math.max(0, net) * 100 + 1e-7) - Math.ceil(reserve * 100 - 1e-7) : null;
    return {
      id, spool, slot: slot?.title,
      need: needed / 100,
      balance: available === null ? null : (available - needed) / 100,
      max: available === null ? null : Math.max(0, Math.floor(available / (needed / copies))),
    };
  });
  const accounted = Array.from(weights.values()).reduce((a, b) => a + b, 0);
  if (Math.abs(accounted - job.filament_grams) > 0.005 || !Number.isFinite(job.filament_grams) || job.filament_grams <= 0) complete = false;
  const capacity = complete && rows.length && rows.every(r => r.max !== null)
    ? Math.min(...rows.map(r => r.max!)) : null;
  return { rows, capacity, copies };
}

export const DEFAULT_RESERVE = 10;

export function isCompleted(status: string) {
  return /^(completed?|finish(?:ed)?|success(?:ful)?|done)$/i.test(String(status || "").trim());
}

export function canRepeat(job: PrintJob, stock: ReadonlyMap<number, Spool>) {
  if (!isCompleted(job.status)) return false;
  return (planRepeat(job, stock, [], 1, DEFAULT_RESERVE)?.capacity ?? 0) > 0;
}

type Rates = Pick<AppSettings, "energy_cost_per_kwh" | "printer_avg_watts" | "default_cost_per_kg">;

// Show only the consumables for repeating the same plate. Never mix historical
// amounts paid with the current rates, or present an incomplete sum as a total.
export function batchUsage(job: PrintJob, plan: NonNullable<ReturnType<typeof planRepeat>>, settings: Rates) {
  const { rows, copies, capacity } = plan;
  const seconds = Number.isFinite(job.duration_seconds) && job.duration_seconds > 0 ? job.duration_seconds * copies : null;
  const kwh = job.energy_kwh && job.energy_kwh > 0 && Number.isFinite(job.energy_kwh)
    ? job.energy_kwh * copies
    : seconds && Number.isFinite(settings.printer_avg_watts) && settings.printer_avg_watts > 0
      ? seconds * settings.printer_avg_watts / 3600000 : null;
  const grams = capacity === null ? null : rows.reduce((sum, r) => sum + r.need, 0);
  const price = (p?: number): p is number => p != null && Number.isFinite(p) && p >= 0;
  const filament = grams === null ? null : rows.reduce<number | null>((sum, r) => {
    const rate = r.spool?.cost_per_kg ?? settings.default_cost_per_kg;
    return sum !== null && price(rate) ? sum + r.need * rate / 1000 : null;
  }, 0);
  const energy = kwh !== null && price(settings.energy_cost_per_kwh) ? kwh * settings.energy_cost_per_kwh : null;
  const total = filament !== null && energy !== null ? filament + energy : null;
  return { seconds, kwh, grams, filament, energy, total };
}
