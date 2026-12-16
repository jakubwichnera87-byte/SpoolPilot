import { expect, it } from "vitest";
import cases from "../../../../tests/fixtures/stopped_layer.json";
import { interruptedLayerRange } from "../spoolHistory";
import type { PrintBreakdown } from "../../types/domain";

it.each(cases)("shows only a nonempty interval for the last known layer $layer, slot $slot", c => {
  const row = { base_slicer_g: c.full_g, base_before_stop_layer_g: c.before_g, stopped_layer: c.layer } as PrintBreakdown;
  const estimate = interruptedLayerRange(row);
  expect(estimate?.grams ?? null).toBe(c.full_g > c.before_g ? c.before_g.toFixed(2) + "–" + c.full_g.toFixed(2) + " g" : null);
  expect(interruptedLayerRange({ ...row, stopped_layer: undefined })).toBeNull();
});
