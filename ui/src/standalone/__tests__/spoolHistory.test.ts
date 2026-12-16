import { expect, it } from "vitest";
import type { Spool, PrintJob } from "../../types/domain";
import { uncertainArchiveColor, unlinkedMaterials, catalogSpool, hasUnlinkedUsage, localUsage, unlinkedGrams, usageLabel } from "../spoolHistory";
import fixture from "../../../../tests/fixtures/bambu_colors.json";

const sample = fixture.color_cases.find(c => c.expected_name === "Sunflower Yellow")!;
const spool = { id: 8, brand: "Bambu Lab", material: sample.material, subtype: sample.subtype,
  rgba: sample.rgba, color_name: "#FEC600" } as Spool;

it("labels exact catalog matches in both the imported inventory and print view", () => {
  const resolved = catalogSpool(spool);
  expect(resolved.color_name).toBe(sample.expected_name);
  const row = { spool_id: 8, grams: 10, spool_name: "Bambu Lab PLA Basic #FEC600" };
  expect(usageLabel(row, resolved)).toBe("Bambu Lab PLA Basic Sunflower Yellow");
  expect(usageLabel(row, { ...resolved, id: 9 })).toBe(row.spool_name);
  expect(usageLabel(row, { ...resolved, material: "PETG" })).toBe(row.spool_name);
  expect(spool.color_name).toBe("#FEC600");
});

it("keeps custom labels, conflicting data, near matches and unknown manufacturers", () => {
  for (const change of [{ color_name: "Yellow 2" }, { rgba: "FEC601FF" },
    { rgba: "FEC601FF", color_name: "#FEC601" }, { brand: "Custom" }]) {
    const original = { ...spool, ...change };
    expect(catalogSpool(original)).toBe(original);
  }
});

it("sums only explicitly linked slots and separates unassigned consumption", () => {
  const job = { id: 7, filament_grams: 100, slot_breakdown: [
    { spool_id: 8, grams: 30.99, cost_pln: 2 }, { spool_id: 8, grams: 4.12, cost_pln: 0.1 },
    { spool_id: 9, grams: 50 }, { spool_id: null, grams: 14.89 },
  ] } as PrintJob;
  expect(localUsage([job, job], 8)).toMatchObject([{ grams_used: 35.11, cost_pln: 2.1 }]);
  expect(hasUnlinkedUsage(job)).toBe(true);
  expect(unlinkedGrams(job)).toBe(14.89);
  expect(localUsage([job], 10)).toHaveLength(0);
});

it("supports negative local IDs, partial ledgers, older single-spool records and descending dates", () => {
  const old = { id: 1, spool_id: -8, filament_grams: 60, created_at: "2025-01-01" } as PrintJob;
  const recent = { ...old, id: 2, completed_at: "2025-01-03", slot_breakdown: [{ spool_id: -8, grams: 22 }] };
  expect(localUsage([old, recent], -8).map(x => x.grams_used)).toEqual([22, 60]);
  expect(hasUnlinkedUsage(old)).toBe(false);
  expect(unlinkedGrams(old)).toBe(0);
  expect(localUsage([{ ...recent, slot_breakdown: [{ spool_id: null, grams: 22 }] }], -8)).toEqual([]);
});

it("counts a job once per material and excludes previously linked usage", () => {
  const raw = { ams_id: 255, spool_name: "PLA (#000000)", color: "#000000", filament_type: "PLA", grams: 11 };
  expect(uncertainArchiveColor(raw)).toBe(true);
  expect(uncertainArchiveColor({ ...raw, ams_id: 0 })).toBe(false);
  expect(uncertainArchiveColor({ ...raw, spool_id: 10 })).toBe(false);
  const groups = unlinkedMaterials([
    { id: 1, slot_breakdown: [raw, raw, { ...raw, filament_type: "PETG" }, { ...raw, history_spool_id: 1 }] },
    { id: 2, filament_grams: 2.5, filament_type: "petg" },
  ] as PrintJob[]);
  expect(groups.map(g => [g.material, g.grams, g.jobs.size])).toEqual([["PLA", 22, 1], ["PETG", 13.5, 2]]);
});
