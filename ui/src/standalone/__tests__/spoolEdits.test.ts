import { describe, expect, it } from "vitest";
import base from "../../../../tests/fixtures/roll_shelf.json";
import { changedFields, rebaseDraft, selectEdits, spoolDraft } from "../spoolEdits";

const original = spoolDraft({
  ...base, id: 8, weight_used: 150, remaining_g: 600, cost_per_kg: 50, archived: false, is_rfid: 0,
  drying: { custom_interval_days: 9 },
});

describe("edits on more than one device", () => {
  it("leaves inherited settings, weights and untouched metadata off the wire", () => {
    const draft = { ...original, cost_per_kg: 0, storage_location: "  B-22 " };
    const payload = { ...draft, storage_location: "B-22", remaining_g: 700 };
    expect(selectEdits(original, draft, payload)).toEqual({
      changes: { cost_per_kg: 0, storage_location: "B-22" },
      expected: { cost_per_kg: 50, storage_location: base.storage_location, archived: false },
    });
    expect(changedFields(original, { ...original, weight_used: 200 })).toEqual([]);
  });

  it("clears a custom drying interval explicitly and keeps a concurrent weighing", () => {
    const draft = { ...original, dry_interval_days: null, notes: "dry" };
    const latest = { ...original, weight_used: 200, remaining_g: 550, notes: "new", pa_k: 0.045 };
    const merged = rebaseDraft(original, draft, latest);
    expect(merged).toMatchObject({ weight_used: 200, remaining_g: 550, notes: "dry", pa_k: 0.045 });
    expect(selectEdits(latest, merged, merged)).toEqual({
      changes: { dry_interval_days: null, clear_custom_dry_interval: true, notes: "dry" },
      expected: { dry_interval_days: 9, notes: "new", archived: false },
    });
  });
});
