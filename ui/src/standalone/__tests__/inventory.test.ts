import { expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/restock.json";
import { initialFilter, linearDensity, shelfNames, stockList, type StockFilter } from "../inventory";
import shelf from "../../../../tests/fixtures/roll_shelf.json";
import type { SlotView, Spool } from "../../types/domain";

const rolls: Spool[] = fixture.spools.map(sp => ({
  ...sp, is_rfid: false, archived: sp.archived ?? false, cost_per_kg: sp.cost_per_kg ?? 60,
}));
const slots: SlotView[] = [{ ams_id: 0, slot_id: 1, title: "A2", spool_id: 13, spool: null }];
const cfg = { ...fixture.settings, default_cost_per_kg: 50 };
const list = (patch: Partial<StockFilter>, spools = rolls) => stockList(spools, slots, null, cfg, { ...initialFilter, ...patch });
const ids = (patch: Partial<StockFilter>) => list(patch).rows.map(r => r.sp.id);

it("filters by shelf including empty locations without confusing shelf 2 and shelf 20", () => {
  const rows = [...rolls.map(r => r.id === 13 ? { ...r, ...shelf } : r),
    { ...rolls[0]!, id: 33, storage_location: shelf.storage_location + "0" }];
  expect(shelfNames(rows)).toEqual([shelf.storage_location, shelf.storage_location + "0"]);
  expect(list({ location: shelf.storage_location }, rows).rows.map(r => r.sp.id)).toEqual([13]);
  expect(list({ location: "" }, rows).rows.map(r => r.sp.id)).toEqual([14, 15, 16]);
});

it("calculates filtered active totals in centigrams and excludes the archive from valuation", () => {
  const snapshot = JSON.stringify(rolls);
  expect(list({})).toMatchObject({ count: 3, grams: 309, projected: false });
  expect(list({}).worth).toBeCloseTo(20.94);
  expect(ids({ material: "PLA", minimum: "149,52", order: "most" })).toEqual([15, 14]);
  expect(ids({ status: "free", order: "least" })).toEqual([16, 14]);
  expect(ids({ status: "mounted" })).toEqual([13]);
  expect(ids({ status: "low" })).toEqual([16]);
  expect(list({ minimum: "-1" }).valid).toBe(false);
  expect(JSON.stringify(rolls)).toBe(snapshot);
});

it("uses live readings for the mounted roll and separates drying from available rolls", () => {
  const view = stockList(rolls, slots, { spool_id: 13, now_remaining_g: 65.12 }, cfg, { ...initialFilter, status: "low" });
  expect(view).toMatchObject({ count: 2, grams: 74.12, projected: true });
  const drying = [{ ...rolls[1]!, dryer_active: { remaining_minutes: 20 } }];
  expect(list({ status: "free" }, drying).count).toBe(0);
  expect(list({ status: "drying" }, drying).count).toBe(1);
  expect(list({ status: "due" }, [{ ...rolls[0]!, drying_status: { level: "overdue" } }]).count).toBe(1);
});

it("uses the roll diameter and density and leaves the reserve only once", () => {
  const thin = { ...rolls[1]!, label_weight: 1000, weight_used: 0, diameter_mm: 1.75, density_g_cm3: 1.24 };
  const thick = { ...thin, diameter_mm: 2.85, id: 21 };
  const view = list({ unit: "m", minimum: "100,00", reserve: "100" }, [thin, thick]);
  expect(linearDensity(thin)).toBeCloseTo(2.9825495, 5);
  expect(view.rows[0]?.fit).toEqual({ consumption: 298.26, after: 701.74, copies: 3 });
  expect(view.rows[1]?.fit?.copies).toBe(1);
  expect(view.rows[0]?.metres).toBe(335.28);
  expect(list({ minimum: "300", reserve: "100" }, [thin]).rows[0]?.fit?.copies).toBe(3);
  expect(list({ unit: "m", minimum: "100", reserve: "701.75" }, [thin]).count).toBe(0);
  expect(list({ minimum: "0", reserve: "1000" }, [thin]).rows[0]?.fit).toBeNull();
});

it("avoids guessing length with corrupt measurements and avoids rounding up live stock", () => {
  const invalid = { ...rolls[1]!, diameter_mm: 0 };
  expect(list({ unit: "m", minimum: "1" }, [invalid]).count).toBe(0);
  expect(list({ minimum: "1" }, [invalid]).rows[0]?.metres).toBeNull();
  for (const bad of ["-1", "3,141", "Infinity", "1.2.3", "50000,01"]) {
    expect(list({ minimum: "1", reserve: bad }).valid).toBe(false);
  }
  const live = { spool_id: 14, now_remaining_g: 10.999 };
  expect(stockList([invalid], [], live, cfg, { ...initialFilter, minimum: "11" }).count).toBe(0);
  expect(stockList([invalid], [], live, cfg, { ...initialFilter, status: "free" }).count).toBe(0);
});
