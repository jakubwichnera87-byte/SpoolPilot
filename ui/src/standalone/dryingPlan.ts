import type { AppSettings, Spool } from "../types/domain";
import { roundDecimal } from "./accountingLocal";

// Keep the same material families as backend.notifier. Boundary checks prevent
// matching PA in a brand name and TPU in unrelated identifiers.
const presets = [
  [/(^|[^A-Z0-9])(?:PPA-CF|PPS-CF)([^A-Z0-9]|$)/, 100, 12, "dry_days_pa_tpu"],
  [/(^|[^A-Z0-9])PET-CF([^A-Z0-9]|$)/, 80, 10, "dry_days_pa_tpu"],
  [/(^|[^A-Z0-9])(?:NYLON|PAHT|PA(?:-CF|\d+)?)([^A-Z0-9]|$)/, 80, 12, "dry_days_pa_tpu"],
  [/(^|[^A-Z0-9])(?:TPU(?:\d{2}[AD])?|BVOH)([^A-Z0-9]|$)/, 70, 8, "dry_days_pa_tpu"],
  [/(^|[^A-Z0-9])TPE([^A-Z0-9]|$)/, 65, 8, "dry_days_pa_tpu"],
  [/(^|[^A-Z0-9])PVA([^A-Z0-9]|$)/, 75, 10, "dry_days_pa_tpu"],
  [/(^|[^A-Z0-9])(?:PET-?G|PCTG)([^A-Z0-9]|$)/, 65, 8, "dry_days_petg_abs"],
  [/(^|[^A-Z0-9])(?:ABS|ASA)([^A-Z0-9]|$)/, 75, 8, "dry_days_petg_abs"],
  [/(^|[^A-Z0-9])PC([^A-Z0-9]|$)/, 80, 10, "dry_days_petg_abs"],
  [/(^|[^A-Z0-9])PLA([^A-Z0-9]|$)/, 50, 6, "dry_days_pla"],
] as const;
const fallback = { dry_days_pa_tpu: 3, dry_days_petg_abs: 7, dry_days_pla: 30 };
type Intervals = Pick<AppSettings, keyof typeof fallback>;

function utc(value?: string | null) {
  if (!value) return null;
  const iso = value.trim().replace(" ", "T");
  const ms = Date.parse(/(?:Z|[+-]\d\d:?\d\d)$/i.test(iso) ? iso : iso + "Z");
  return Number.isFinite(ms) ? ms : null;
}

export function dryingReview(spool: Spool, settings: Intervals, now: number) {
  const match = presets.find(([pattern]) => pattern.test((spool.material || "PLA").trim().toUpperCase()));
  const group = match?.[3] ?? "dry_days_pla";
  const custom = spool.dry_interval_days === undefined ? spool.drying?.custom_interval_days : spool.dry_interval_days;
  const days = custom ?? (settings[group] > 0 ? Math.floor(settings[group]) : fallback[group]);
  const last = utc(spool.last_dried_at ?? spool.drying?.last_dried_at);
  const added = utc(spool.created_at);
  const until = utc(spool.drying_snoozed_until);
  const age = last === null ? null : roundDecimal(Math.max(0, now - last) / 86400000, 1);
  const hygroscopic = group !== "dry_days_pla";
  const due = age !== null ? age >= days : hygroscopic ||
    (added !== null ? now - added >= days * 86400000 : ["due", "overdue"].includes(spool.drying_status?.level || ""));
  const state = spool.dryer_active ? "drying" : days <= 0 ? "disabled" :
    due && until !== null && until > now ? "snoozed" :
    due ? "due" : age !== null && age >= days * 0.75 ? "soon" : "ok";
  const next = state === "snoozed" ? until : last !== null ? last + days * 86400000 :
    !hygroscopic && added !== null ? added + days * 86400000 : null;
  return { state, next, days, last, temp: match?.[1] ?? 55, hours: match?.[2] ?? 6, known: !!match } as const;
}

export function dryingList(spools: Spool[], settings: Intervals, now: number) {
  const priority = { due: 0, soon: 1, snoozed: 2, ok: 3, disabled: 4, drying: 5 };
  return spools.filter(s => !s.archived && !s.dryer_active && s.weight_used < s.label_weight)
    .map(spool => ({ spool, ...dryingReview(spool, settings, now) }))
    .filter(r => ["due", "soon", "snoozed"].includes(r.state))
    .sort((a, b) => priority[a.state] - priority[b.state] || (a.next ?? 0) - (b.next ?? 0) || a.spool.id - b.spool.id);
}
