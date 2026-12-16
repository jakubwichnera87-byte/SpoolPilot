import { expect, it } from "vitest";
import { batchUsage, canRepeat, isCompleted, planRepeat } from "../printPlanning";
import fixture from "../../../../tests/fixtures/repeat_batch.json";
import rolls from "../../../../tests/fixtures/restock.json";
import type { PrintJob, Spool } from "../../types/domain";

const jobs = fixture.jobs as PrintJob[];
const stock: Spool[] = rolls.spools.map(sp => ({
  ...sp, is_rfid: false, archived: sp.archived ?? false, cost_per_kg: sp.cost_per_kg ?? 60,
}));
const byId = new Map(stock.map(s => [s.id, s]));
const job = jobs[0]!;

it("only includes completed jobs with all charged reels active and 10 g left on each", () => {
  expect(jobs.filter(j => canRepeat(j, byId)).map(j => j.id)).toEqual([31]);
  for (const status of ["incomplete", "unfinished", "failed", "paused", "finalizing", "running", ""]) {
    expect(isCompleted(status)).toBe(false);
  }
  for (const status of ["success", "Completed", "FINISH", "finished"]) expect(isCompleted(status)).toBe(true);
  expect(canRepeat({ ...job, filament_grams: 62.51 }, byId)).toBe(false);
});

it("uses the net weight before display rounding and deducts the reserve once per reel", () => {
  const request = { ...jobs[1]!, filament_grams: 140 };
  const borderline = { ...stock[0]!, remaining_g: 150, weight_used: 600.01 };
  expect(planRepeat(request, [borderline], [], 1, 10)).toMatchObject({
    capacity: 0, rows: [{ balance: -0.01 }],
  });
  const exact = { ...borderline, weight_used: 600 };
  expect(planRepeat(request, [exact], [], 1, 10)?.capacity).toBe(1);
  expect(planRepeat(job, byId, [], 3, 10)?.capacity).toBe(3);
});

it("projects consumption at today's rates, without counting past costs or changing inventory", () => {
  const before = JSON.stringify([job, stock]);
  const plan = planRepeat(job, byId, [], fixture.expected.copies, 10)!;
  const usage = batchUsage(job, plan, fixture.settings);
  expect(usage.grams).toBe(fixture.expected.grams);
  expect(usage.seconds).toBe(fixture.expected.seconds);
  expect(usage.kwh).toBeCloseTo(fixture.expected.kwh);
  expect(usage.filament).toBeCloseTo(fixture.expected.filament);
  expect(usage.energy).toBeCloseTo(fixture.expected.energy);
  expect(usage.total).toBeCloseTo(fixture.expected.total);
  expect(JSON.stringify([job, stock])).toBe(before);
});

it("supports zero rates and missing measurements, and withholds incomplete totals", () => {
  const single = jobs[1]!;
  const plan = planRepeat(single, byId, [], 2, 0)!;
  expect(batchUsage(single, plan, fixture.settings).kwh).toBeCloseTo(0.15);
  expect(batchUsage(single, plan, { ...fixture.settings, energy_cost_per_kwh: 0 }).energy).toBe(0);
  expect(batchUsage({ ...single, duration_seconds: 0 }, plan, fixture.settings).total).toBeNull();
  expect(batchUsage(single, plan, { ...fixture.settings, printer_avg_watts: NaN }).total).toBeNull();
  const free = planRepeat(single, [{ ...stock[0]!, cost_per_kg: 0 }], [], 1, 0)!;
  expect(batchUsage(single, free, fixture.settings).filament).toBe(0);
  const incomplete = planRepeat(job, stock.slice(0, 1), [], 1, 0)!;
  expect(batchUsage(job, incomplete, fixture.settings)).toMatchObject({ total: null, grams: null });
});
