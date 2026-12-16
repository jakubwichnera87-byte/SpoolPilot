import type { PrintJob } from "../types/domain";
import { isCompleted } from "./printPlanning";

type DateFields = Pick<PrintJob, "completed_at" | "created_at" | "started_at">;
export type HistoryFilter = { from: string; to: string; printer: string; withNotes?: boolean };
export const allHistory: HistoryFilter = { from: "", to: "", printer: "" };

const two = (n: number) => String(n).padStart(2, "0");
export function localDay(date: Date) {
  return [String(date.getFullYear()).padStart(4, "0"), two(date.getMonth() + 1), two(date.getDate())].join("-");
}

// SQLite stores UTC without an offset. Respect explicit offsets on cloud imports.
// Comparing calendar dates keeps a 23-hour or 25-hour local day intact.
export function printTime(job: DateFields): string {
  for (const raw of [job.completed_at, job.created_at, job.started_at]) {
    if (!raw) continue;
    const iso = raw.trim().replace(" ", "T");
    if (/^\d{4}-\d\d-\d\d$/.test(iso)) return iso;
    const date = new Date(/(?:Z|[+-]\d\d:?\d\d)$/i.test(iso) ? iso : iso + "Z");
    if (Number.isFinite(date.getTime())) return localDay(date) + " " + two(date.getHours()) + ":" + two(date.getMinutes());
  }
  return "";
}

export function recentDays(days: 1 | 7 | 30, now = new Date()) {
  const first = new Date(now.getFullYear(), now.getMonth(), now.getDate() - days + 1, 12);
  return { from: localDay(first), to: localDay(now) };
}

// Both inputs are local calendar labels. Count whole calendar days in UTC so
// neither DST changes nor the user's time zone move a comparison boundary.
export function previousPeriod(filter: HistoryFilter): HistoryFilter | null {
  const day = 86_400_000;
  const parse = (label: string) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(label)) return NaN;
    const value = Date.parse(label + "T00:00:00Z");
    return Number.isFinite(value) && new Date(value).toISOString().slice(0, 10) === label ? value : NaN;
  };
  const from = parse(filter.from);
  const to = parse(filter.to);
  const start = from - (to - from + day);
  if (!Number.isFinite(start) || to < from || start < Date.parse("0001-01-01T00:00:00Z")) return null;
  return { ...filter, from: new Date(start).toISOString().slice(0, 10), to: new Date(from - day).toISOString().slice(0, 10) };
}

export function matchesHistory(job: PrintJob, filter: HistoryFilter) {
  if (filter.withNotes && !job.notes?.trim()) return false;
  if (filter.printer && String(job.printer_id ?? "none") !== filter.printer) return false;
  if (!filter.from && !filter.to) return true;
  const day = printTime(job).slice(0, 10);
  return !!day && (!filter.from || day >= filter.from) && (!filter.to || day <= filter.to);
}

export function historyTotals(rows: PrintJob[]) {
  let grams = 0, seconds = 0, kwh = 0, filament = 0, energy = 0, completed = 0, failed = 0, partial = 0;
  for (const p of rows) {
    const charge = p.energy_cost_pln ?? p.energy_pln;
    if (charge == null || p.cost_pln == null) partial++;
    grams += Math.round((p.filament_grams || 0) * 100);
    seconds += p.duration_seconds || 0;
    kwh += Math.round((p.energy_kwh || 0) * 1000);
    filament += Math.round((p.cost_pln || 0) * 100);
    energy += Math.round((charge || 0) * 100);
    if (isCompleted(p.status || "")) completed++;
    else if (/fail|cancel/i.test(p.status)) failed++;
  }
  return { grams: grams / 100, seconds, kwh: kwh / 1000, filament: filament / 100, energy: energy / 100,
    total: (filament + energy) / 100, completed, failed, partial };
}
