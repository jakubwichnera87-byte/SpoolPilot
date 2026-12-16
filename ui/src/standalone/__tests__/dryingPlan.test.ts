import { expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/drying_checks.json";
import { dryingList, dryingReview } from "../dryingPlan";
import type { Spool } from "../../types/domain";

const now = Date.parse(fixture.now);
const review = (spool: Partial<Spool>) => dryingReview(spool as Spool, fixture.settings, now);
it.each(fixture.examples)("matches server defaults for $material", ({ material, ...expected }) => {
  expect(review({ material })).toMatchObject(expected);
});

it("respects UTC timestamps, custom intervals, snooze expiry and disabled reminders", () => {
  const spool = { material: "PETG", last_dried_at: "2026-03-23 01:00:00" };
  expect(review(spool)).toMatchObject({ state: "soon", next: now + 86400000 });
  expect(review({ ...spool, drying: { custom_interval_days: 0 } }).state).toBe("disabled");
  expect(review({ ...spool, dry_interval_days: 5, drying_snoozed_until: "2026-03-29T03:01:00+02:00" }).state).toBe("snoozed");
  expect(review({ ...spool, dry_interval_days: 5, drying_snoozed_until: fixture.now }).state).toBe("due");
});

it("prioritizes due rolls and excludes the dryer, empty rolls and archive", () => {
  const base = { material: "TPU", label_weight: 1000, weight_used: 150 } as Spool;
  const entries = [{ ...base, id: 1, last_dried_at: "2026-03-26 13:00:00" }, { ...base, id: 2 },
    { ...base, id: 3, archived: true }, { ...base, id: 4, weight_used: 1000 },
    { ...base, id: 5, dryer_active: { remaining_minutes: 20 } }];
  expect(dryingList(entries, fixture.settings, now).map(r => r.spool.id)).toEqual([2, 1]);
});
