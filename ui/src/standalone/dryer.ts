import type { Spool } from "../types/domain";

/** SQLite sends UTC without an offset. Android sends ISO 8601 with an offset. */
export function dryerClock(spool: Spool, now = Date.now()) {
  const active = spool.dryer_active;
  const raw = active?.started_at?.trim();
  const target = Number(active?.target_minutes);
  if (!raw || !Number.isFinite(target) || target <= 0 || target > 4320) return null;
  const iso = raw.replace(" ", "T");
  const started = Date.parse(/(?:Z|[+-]\d\d:?\d\d)$/i.test(iso) ? iso : iso + "Z");
  if (!Number.isFinite(started)) return null;
  const until = started + target * 60_000;
  const elapsed = Math.max(0, Math.min(now, until) - started);
  return {
    ended: now >= until,
    until,
    percent: Math.min(100, 100 * elapsed / (target * 60_000)),
    endedAt: new Date(Math.max(started, Math.min(now, until))).toISOString(),
    remaining: Math.ceil(Math.max(0, target - elapsed / 60_000)),
    minutes: Math.round(elapsed / 60_000),
    hours: Number((Math.max(1000, elapsed) / 3_600_000).toFixed(5)),
  };
}
