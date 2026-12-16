import { it, expect } from "vitest";
import sample from "../../../../tests/fixtures/manual_print.json";
import mock from "../../../../tests/fixtures/mqtt_ams_telemetry.json";
import type { SlotView, Spool } from "../../types/domain";
import { mountOptions } from "../slotCheck";
import { canWeigh } from "../weighSeries";
import { initialFilter, stockList } from "../inventory";

it("ranks verified tray matches, searches shelves, and excludes other printers from free stock", () => {
  const { other_mount, ...reading } = mock.mount_review;
  const target: SlotView = { ams_id: 0, slot_id: 3, title: "A4", spool: null, live_tray: reading };
  const mounted = { ...sample.spool, other_mount, storage_location: "Biuro", tag_uid: reading.tag_uid };
  const rolls: Spool[] = [
    { ...sample.spool, id: 21, material: "PETG" }, { ...sample.spool, id: 22, rgba: "000000FF" },
    { ...sample.spool, id: 23, ean_barcode: "00123567" }, mounted,
  ];
  const options = mountOptions(target, rolls, [target], true, "", false);
  expect(options.map(o => o.sp.id)).toEqual([13,23,22,21]);
  expect(options[0]).toMatchObject({ identified: true, from: "Garaż · A1" });
  expect(options[1]).toMatchObject({ rgb: true, identified: false });
  expect(options[3]?.issue).toBe("dash.wrong_material");
  expect(mountOptions(target, rolls, [target], true, "biuro", true)).toEqual([]);
  expect(mountOptions(target, rolls, [target], false, "00123567", true)[0]?.sp.id).toBe(23);
  expect(mountOptions(target, rolls, [target], false, "garaż", false)[0]?.identified).toBe(false);
  expect(canWeigh(mounted, [target])).toBe(false);
  const view = stockList(rolls, [target], null, { low_spool_threshold_g: 40, default_cost_per_kg: 50 },
    { ...initialFilter, status: "free" });
  expect(view.count).toBe(3);
});
