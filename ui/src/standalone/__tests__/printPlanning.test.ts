import { expect, it } from "vitest";
import type { PrintJob, Spool, SlotView } from "../../types/domain";
import { a1Model, planRepeat } from "../printPlanning";

it("recognizes A1 series product names and Cloud IDs without other mini printers", () => {
  for (const id of ["N1", "A1 mini", "Bambu Lab A1 Mini", "A1M"]) expect(a1Model(id)).toBe("A1 Mini");
  for (const id of ["N2S", "A1", "Bambu Lab A1"]) expect(a1Model(id)).toBe("A1");
  for (const id of ["P1S", "Other Mini", "A10", ""]) expect(a1Model(id)).toBeUndefined();
});

const reels = [{ id: 1, remaining_g: 110 }, { id: -2, remaining_g: 36.3 }] as Spool[];
const slots = [{ ams_id: 0, slot_id: 1, spool_id: -2, title: "A2" }] as SlotView[];
const job = { filament_grams: 63.15, slot_breakdown: [
  { spool_id: 1, grams: 20 }, { spool_id: -2, grams: 13.15 }, { spool_id: 1, grams: 30 },
] } as PrintJob;

it("reserves grams only once per spool and calculates the limiting color for all repeats", () => {
  const snapshot = JSON.stringify([job, reels, slots]);
  expect(planRepeat(job, reels, slots, 3, 10)).toMatchObject({
    capacity: 2, rows: [{ id: 1, need: 150, balance: -50 }, { id: -2, slot: "A2", need: 39.45, balance: -13.15 }],
  });
  expect(planRepeat(job, reels, slots, 2, 10)?.rows[1]?.balance).toBe(0);
  expect(JSON.stringify([job, reels, slots])).toBe(snapshot);
});

it("withholds repeat counts on partial or archived stock and rejects invalid quantities", () => {
  const unknown = { ...job, slot_breakdown: [{ spool_id: 1, grams: 50 }, { spool_id: null, grams: 13.15 }] };
  expect(planRepeat(unknown, reels, slots, 1, 0)?.capacity).toBeNull();
  expect(planRepeat({ ...job, filament_grams: 120 }, reels, slots, 1, 0)?.capacity).toBeNull();
  expect(planRepeat(job, reels.map(r => ({ ...r, archived: true })), slots, 1, 0)?.capacity).toBeNull();
  expect(planRepeat(job, reels, slots, 1.5, 10)).toBeNull();
  expect(planRepeat(job, reels, slots, 1, -1)).toBeNull();
  expect(planRepeat({ spool_id: 1, filament_grams: 55 } as PrintJob, reels, [], 1, 0)?.capacity).toBe(2);
});
