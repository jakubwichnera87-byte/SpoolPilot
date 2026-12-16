import { expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/history_range.json";
import { allHistory, historyTotals, matchesHistory, previousPeriod, printTime, recentDays } from "../historyRange";

it("works in local calendar dates across month, leap and daylight saving boundaries", () => {
  expect(recentDays(7, new Date(2024, 2, 5))).toEqual({ from: "2024-02-28", to: "2024-03-05" });
  expect(recentDays(30, new Date(2026, 0, 3))).toEqual({ from: "2025-12-05", to: "2026-01-03" });
  expect(recentDays(1, new Date(2026, 9, 25, 23, 58))).toEqual({ from: "2026-10-25", to: "2026-10-25" });
  expect(printTime(fixture.prints[0]!)).toBe(printTime({ created_at: "2026-03-28T23:00:00Z" }));
  expect(printTime(fixture.prints[4]!)).toBe("");
  const undated = fixture.prints[4]!;
  expect(matchesHistory(undated, { ...allHistory, printer: "none" })).toBe(true);
  expect(matchesHistory(undated, { ...allHistory, to: "2026-03-31" })).toBe(false);
  expect(fixture.prints.filter(job => matchesHistory(job, {
    printer: "8", from: "2026-03-27", to: "2026-03-30" })).map(job => job.id)).toEqual([1, 2, 3]);
});

it("compares adjacent inclusive calendar ranges and preserves printer and note filters", () => {
  for (const [from, to, start, end] of fixture.periods) {
    expect(previousPeriod({ from: from!, to: to!, printer: "11", withNotes: true }))
      .toEqual({ from: start, to: end, printer: "11", withNotes: true });
  }
  for (const from of ["", "invalid", "2026-02-29", "2026-03-09", "0001-01-01"]) {
    expect(previousPeriod({ from, to: "2026-03-08", printer: "" })).toBeNull();
  }
});

it("counts each matching print once, including cancellations and legacy energy costs", () => {
  expect(historyTotals(fixture.prints.slice(0, 2))).toEqual({
    grams: 30.03, seconds: 3645, kwh: 0.096, filament: 1.22, energy: 0.07, total: 1.29,
    completed: 1, failed: 1, partial: 0,
  });
  expect(historyTotals(fixture.prints)).toMatchObject({ partial: 3, failed: 2, completed: 3 });
});
