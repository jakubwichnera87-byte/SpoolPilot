import type { AppSettings, PrintJob, SlotView, Spool } from "../types/domain";

export type A1Model = "A1 Mini" | "A1";

export function netCentigrams(spool: Spool) {
  // remaining_g is rounded to a tenth for display. Prefer the actual net mass.
  const net = Number.isFinite(spool.label_weight) && Number.isFinite(spool.weight_used)
    ? spool.label_weight - spool.weight_used : spool.remaining_g;
  return Number.isFinite(net) ? Math.floor(Math.max(0, net) * 100 + 1e-7) : null;
}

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
    const net = spool ? netCentigrams(spool) : null;
    const available = net === null ? null : net - Math.ceil(reserve * 100 - 1e-7);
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
  return { rows, capacity, copies, reserve, complete };
}

export const DEFAULT_RESERVE = 10;

export function isCompleted(status: string) {
  return /^(completed?|finish(?:ed)?|success(?:ful)?|done)$/i.test(String(status || "").trim());
}

export function canRepeat(job: PrintJob, stock: ReadonlyMap<number, Spool>, equivalents?: ReturnType<typeof replacementIndex>) {
  if (!isCompleted(job.status)) return false;
  const original = planRepeat(job, stock, [], 1, DEFAULT_RESERVE);
  return (original?.capacity ?? 0) > 0 || !!(equivalents && replacementPlan(job, original, equivalents, []));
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

// A matching label on a roll of a different shade is not sufficient. A replacement
// must match the brand, material, variant, label and RGB code of the saved reel.
function replacementKey(spool: Spool) {
  const part = (x?: string) => String(x || "").trim().toUpperCase();
  const hex = part(spool.rgba || spool.hex).replace(/^#/, "");
  if (!part(spool.brand) || !part(spool.material) || !/^[0-9A-F]{6}([0-9A-F]{2})?$/.test(hex)) return null;
  const diameter = spool.diameter_mm ?? 1.75;
  if (!Number.isFinite(diameter) || diameter <= 0) return null;
  return JSON.stringify([part(spool.brand), part(spool.material), part(spool.subtype), part(spool.color_name), hex.slice(0, 6), diameter]);
}

export function replacementIndex(stock: ReadonlyMap<number, Spool>) {
  const groups = new Map<string, { id: number; left: number }[]>();
  for (const spool of stock.values()) {
    if (spool.archived || spool.dryer_active || spool.other_mount) continue;
    const key = replacementKey(spool);
    const left = netCentigrams(spool);
    if (!key || !left) continue;
    const group = groups.get(key) || [];
    group.push({ id: spool.id, left });
    groups.set(key, group);
  }
  for (const group of groups.values()) group.sort((a, b) => a.left - b.left || a.id - b.id);
  return { stock, groups };
}

export function replacementPlan(job: PrintJob, original: ReturnType<typeof planRepeat>,
  index: ReturnType<typeof replacementIndex>, slots: SlotView[]) {
  if (!original || !original.complete || (original.capacity ?? 0) >= original.copies) return null;
  const { stock, groups } = index;
  const claimed = new Set(original.rows.map(r => r.id));
  const swaps = new Map<number, number>();
  // Allocate the largest request first. Use the smallest sufficient roll,
  // never rely on automatic spool switching and never count one reel twice.
  const short = original.rows.filter(r => r.balance === null || r.balance < 0);
  for (const row of short.sort((a, b) => b.need - a.need)) {
    const source = stock.get(row.id);
    const key = source && replacementKey(source);
    if (!key) return null;
    const required = Math.round(row.need * 100) + Math.ceil(original.reserve * 100 - 1e-7);
    const candidate = groups.get(key)?.find(s => !claimed.has(s.id) && s.left >= required);
    if (!candidate) return null;
    claimed.add(candidate.id);
    swaps.set(row.id, candidate.id);
  }
  if (!swaps.size) return null;
  const replaced = (id?: number | null) => id ? (swaps.get(id) ?? id) : id;
  const simulated = {
    ...job, spool_id: replaced(job.spool_id),
    slot_breakdown: job.slot_breakdown?.map(r => ({ ...r, spool_id: replaced(r.spool_id) })),
  };
  const plan = planRepeat(simulated, stock, slots, original.copies, original.reserve);
  return plan && (plan.capacity ?? 0) >= original.copies ? { swaps, plan } : null;
}
