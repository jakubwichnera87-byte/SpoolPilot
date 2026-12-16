import { expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/restock.json";
import { phoneBackup, readBackup } from "../backup";
import { orderFromSpool, restockSuggestions, validateLimits } from "../restock";
import type { ShoppingItem, Spool } from "../../types/domain";

const items: Spool[] = fixture.spools.map(sp => ({
  ...sp, is_rfid: false, archived: sp.archived ?? false, cost_per_kg: sp.cost_per_kg ?? 60,
}));

it("aggregates stock across rolls by colour, skips archived rolls and supports turning a material off", () => {
  const groups = restockSuggestions(items, [], fixture.settings);
  expect(groups).toHaveLength(1);
  expect(groups[0]).toMatchObject({ count: 2, limit: 300, grams: 300 });
  const draft = orderFromSpool(groups[0]!.spool);
  expect(draft).toMatchObject({ label_weight: 750, is_refill: true, source_spool_id: 13, only_if_missing: true });
  const order = { ...draft, id: -27, bought: false } as ShoppingItem;
  expect(restockSuggestions(items, [order], fixture.settings)).toEqual([]);
  expect(restockSuggestions(items, [{ ...order, bought: true }], fixture.settings)).toHaveLength(1);
  expect(restockSuggestions(items, [], { low_spool_threshold_g: 100 })[0]?.spool.id).toBe(16);
  expect(restockSuggestions(items, [], { low_spool_threshold_g: 0 })).toEqual([]);
});

it("respects exact limits and does not combine unrelated shades", () => {
  const rows = items.slice(0, 2).map((sp, i) => ({ ...sp, color_name: "", rgba: i ? "0011CCFF" : sp.rgba }));
  expect(restockSuggestions(rows, [], fixture.settings)).toHaveLength(2);
  expect(restockSuggestions(items, [], { ...fixture.settings, material_reserves_g: { PLA: 299, PETG: 0 } })).toEqual([]);
  expect(validateLimits({ " pla ": 300 })).toEqual({ PLA: 300 });
});

it.each([{ PLA: -1 }, { PETG: 51000 }, { ABS: true }, { "": 100 }, [], { PLA: 1, pla: 2 }])(
  "rejects invalid limits on phone import %#", limits => {
    expect(() => phoneBackup(readBackup(JSON.stringify({ spools: [], settings: { material_reserves_g: limits } })))).toThrow();
  });
