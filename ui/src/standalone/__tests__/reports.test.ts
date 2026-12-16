import { expect, it } from "vitest";
import { spreadsheet } from "../csv";
import { encodeReport } from "../reports";
import { translate, type I18nKey } from "../../i18n";
import fixture from "../../../../tests/fixtures/repeat_batch.json";
import type { PrintJob, ShoppingItem } from "../../types/domain";

it("encodes numbers for local spreadsheet defaults and escapes newlines and formulas", () => {
  const csv = spreadsheet([["Roll", 'PLA "Silk"; yellow\r\nnew', 3.25, -5, null]], "pl");
  expect(csv).toBe('\uFEFF"Roll";"PLA ""Silk""; yellow new";3,25;-5;\r\n');
  expect(spreadsheet([[3.25, -5]], "en")).toBe("\uFEFF3.25,-5\r\n");
  for (const cell of ["=test", "\u200B+foo", " \t-x", " @test", "＝calculation"]) {
    expect(spreadsheet([[cell]], "pl").slice(1)).toMatch(/^"'/);
  }
});

it("uses a short allowlist and lists each physical spool only once", () => {
  const t = (k: I18nKey) => translate("en", k);
  const rows = fixture.jobs.map(j => ({ ...j, notes: "private", photo_url: "private" })) as PrintJob[];
  const output = encodeReport({ kind: "history", rows }, "en", t);
  expect(output).toContain('"#13 / #14"');
  expect(output).not.toContain("private");
  expect(output).not.toContain("9923901");
  const order = { id: 8, brand: "User", material: "PLA", color_name: "Yellow", notes: "private",
    label_weight: 750, qty: 3, refill_qty: 2, bought: false } as ShoppingItem;
  const shop = encodeReport({ kind: "shopping", rows: [order] }, "en", t);
  expect(shop).toContain(",3,2,750,2250");
  expect(shop).not.toContain("private");
});
