import { expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/substitutions.json";
import type { PrintJob, Spool } from "../../types/domain";
import { batchUsage, planRepeat, replacementIndex, replacementPlan } from "../printPlanning";

const stock = fixture.rolls.map(row => ({ ...fixture.base, ...row }));
const job: PrintJob = fixture.job;
function simulate(reels: Spool[], copies = 1, reserve = 10, entry = job) {
  const index = replacementIndex(new Map(reels.map(s => [s.id, s])));
  const base = planRepeat(entry, index.stock, [], copies, reserve);
  return replacementPlan(entry, base, index, []);
}

it("simulates whole replacement rolls and re-prices the batch without touching the actual inventory", () => {
  const snapshot = JSON.stringify([stock, job]);
  const result = simulate(stock)!;
  expect([...result.swaps]).toEqual(fixture.expected);
  expect(result.plan.capacity).toBe(1);
  expect(result.plan.rows.map(row => row.balance)).toEqual([0, 0]);
  expect(batchUsage(job, result.plan, { energy_cost_per_kwh: 1.15, printer_avg_watts: 100, default_cost_per_kg: 50 })
    .filament).toBeCloseTo(15.1);
  expect(JSON.stringify([stock, job])).toBe(snapshot);
  expect(simulate(stock, 2)).toBeNull();
  expect(simulate(stock, 1, 10.01)).toBeNull();
});

it("requires the same roll specification and excludes incomplete or ambiguous history", () => {
  for (const patch of [{ material: "PETG" }, { brand: "Other" }, { color_name: "Yellow" }, { rgba: "FC76AFFF" },
    { subtype: "Basic" }, { diameter_mm: 2.85 }, { archived: true }, { dryer_active: { remaining_minutes: 20 } }]) {
    expect(simulate(stock.map(s => s.id === 15 ? { ...s, ...patch } : s))).toBeNull();
  }
  expect(simulate(stock, 1, 10, { ...job, filament_grams: 280 })).toBeNull();
  expect(simulate(stock.filter(s => s.id !== 13))).toBeNull();
});

it("does not promise one spare to two reels or reuse a roll already required for another color", () => {
  const subset = stock.filter(s => s.id <= 15);
  expect(simulate(subset)).toBeNull();
  const reserved = { ...job, slot_breakdown: [{ spool_id: 13, grams: 70 }, { spool_id: 15, grams: 170 }] };
  expect(simulate(subset, 1, 10, reserved)).toBeNull();
});
