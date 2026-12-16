import type { PrintJob, SlotView, Spool } from "../types/domain";

export type A1Model = "A1 Mini" | "A1";

export function a1Model(input?: string): A1Model | undefined {
  const name = input?.trim().toUpperCase().replace(/^BAMBU LAB\s*/, "").replace(/[ _-]/g, "");
  if (name === "A1MINI" || name === "A1M" || name === "N1") return "A1 Mini";
  if (name === "A1" || name === "N2S") return "A1";
}

export function planRepeat(job: PrintJob, spools: Spool[], slots: SlotView[], copies: number, reserve: number) {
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
    const spool = spools.find(s => s.id === id && !s.archived);
    const slot = slots.find(s => (s.spool_id ?? s.spool?.id) === id);
    const needed = Math.ceil(grams * 100 - 1e-7) * copies;
    const available = spool && Number.isFinite(spool.remaining_g)
      ? Math.floor(spool.remaining_g * 100 + 1e-7) - Math.ceil(reserve * 100) : null;
    return {
      id, spool, slot: slot?.title,
      need: needed / 100,
      balance: available === null ? null : (available - needed) / 100,
      max: available === null ? null : Math.max(0, Math.floor(available / (needed / copies))),
    };
  });
  const accounted = Array.from(weights.values()).reduce((a, b) => a + b, 0);
  if (Math.abs(accounted - job.filament_grams) > 0.1 || !Number.isFinite(job.filament_grams)) complete = false;
  const capacity = complete && rows.length && rows.every(r => r.max !== null)
    ? Math.min(...rows.map(r => r.max!)) : null;
  return { rows, capacity };
}
