import { expect, it } from "vitest";
import precision from "../../../../tests/fixtures/precision_accounting_v2.json";
import sample from "../../../../tests/fixtures/manual_print.json";
import { canWeigh, unchangedWeight, weighPreview } from "../weighSeries";

it("uses the actual tare and rejects implausible input before weighing", () => {
  const sp = sample.spool;
  for (const raw of ["", " ", "12e3", "170.000", "169.99", "50000.1"]) expect(weighPreview(sp, raw)).toBeNull();
  expect(weighPreview(sp, "310,01")).toEqual({
    gross: precision.weigh_replay.gross, net: precision.weigh_replay.remaining, change: -9.5, review: false,
  });
  expect(weighPreview(sp, "170")).toMatchObject({ net: 0, review: true });
  expect(weighPreview({ ...sp, core_weight: 0 }, "140.01")).toMatchObject({ net: 140.01, review: false });
  expect(weighPreview({ ...sp, weight_used: 0 }, "920.01")?.review).toBe(true);
});

it("skips active, mounted, archived and changed rolls", () => {
  const sp = sample.spool;
  expect(canWeigh(sp, [])).toBe(true);
  expect(canWeigh(sp, [], sp.id)).toBe(false);
  expect(canWeigh({ ...sp, archived: true }, [])).toBe(false);
  expect(canWeigh(sp, [{ ams_id: 0, slot_id: 0, title: "A1", spool: sp }])).toBe(false);
  expect(unchangedWeight(sp, { ...sp, weight_used: 2 })).toBe(false);
});
