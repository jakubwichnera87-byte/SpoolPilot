import { describe, expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/backup_preview.json";
import changes from "../../../../tests/fixtures/backup_materials.json";
import unconfigured from "../../../../tests/fixtures/backup_unconfigured.json";
import { phoneBackup, phonePreview, readBackup } from "../backup";

const parse = (data: unknown) => phoneBackup(readBackup("\uFEFF" + JSON.stringify(data)));

describe("portable backup import", () => {
  it("preserves destination printers when the backup only has a placeholder", () => {
    const current = parse({ ...fixture, printers_list: [{ id: 8, name: "Workshop" }, { id: 9, name: "Office" }] });
    const next = parse(unconfigured);
    expect(next.printer_config).toBeUndefined();
    expect(next.printers_list).toBeUndefined();
    expect(phonePreview(current, next).after).toMatchObject({ printers: 2, remaining_g: 730 });
    expect(phonePreview({}, next).after.printers).toBe(0);
  });

  it("counts a mirrored archive once, preserves IDs and ignores live state and pairing", () => {
    const next = parse({ ...fixture, pc_pair_token: "do-not-install", lan_base_url: "http://example.test",
      dashboard: { printer: { online: true } }, active_print_filament: { spool_id: 777 } });
    expect(next).not.toHaveProperty("pc_pair_token");
    expect(next).not.toHaveProperty("lan_base_url");
    expect(next).not.toHaveProperty("dashboard");
    expect(next.active_print_filament).toBeNull();
    expect(next.slots?.[0]?.spool_id).toBe(-44);
    expect(next.spools?.[0]?.core_weight).toBe(0);
    expect(phonePreview({}, next).after).toEqual({ active: 1, archived: 1, remaining_g: 876.55, printers: 0,
      prints: 1, shopping_list: 1, spool_drying_logs: 1, maintenance_items: 0, favorites: 0, maintenance_logs: 0 });
  });

  it("compares active materials even when the roll count is unchanged", () => {
    const current = parse({ spools: [{ id: 8, material: " ABS ", label_weight: 1000, weight_used: 120 }] });
    const next = parse({ ...fixture, prints: fixture.prints.map(p => ({ ...p, is_favorite: true })) });
    expect(phonePreview(current, next).materials).toEqual(changes);
    expect(phonePreview(current, next).after.favorites).toBe(1);
    expect(phonePreview(next, next).materials).toEqual([]);
    expect(phonePreview(next, parse({ prints: [] })).materials).toEqual([]);
  });

  it("keeps omitted history, clears explicitly empty history and removes old slot assignments", () => {
    const current = parse(fixture);
    const next = parse({ spools: [] });
    expect(next.slots).toEqual([]);
    expect(phonePreview(current, next).after).toMatchObject({ active: 0, archived: 0, prints: 1 });
    expect(phonePreview(current, parse({ prints: [] })).after).toMatchObject({ active: 1, prints: 0 });
  });

  it.each([null, [1], { path: "not-a-backup" }, { spools: [null] }, { spools: [7] },
    { spools: [fixture.spools[0], fixture.spools[0]] }, { prints: [{ id: 33, slot_breakdown: 5 }] },
    { ...fixture, archived_spools: [{ ...fixture.archived_spools[0], weight_used: 33 }] },
    { ...fixture, slots: [{ spool_id: 99 }] },
  ])("rejects malformed or conflicting input %#", (value) => {
    expect(() => parse(value)).toThrow();
  });
});
