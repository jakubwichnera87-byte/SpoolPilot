import { describe, expect, it } from "vitest";
import samples from "../../../../tests/fixtures/spool_labels.json";
import { labelCode, labelDocument, newSpoolIdentity, parseLabel } from "../spoolLabels";

describe("local spool labels", () => {
  it("keeps the original code through sync, a new weight, and a different shelf", () => {
    const { first, second } = samples;
    const updated = { ...first, id: 119, storage_location: "B5", remaining_g: 60, created_at: "2026-09-10 14:00:00" };
    const code = labelCode(first)!;
    expect(labelCode(updated)).toBe(code);
    expect(code).not.toBe(labelCode(second));
    expect(parseLabel(code.toLowerCase().replace(/-/g, " "))).toBe(code);
    expect(labelCode({ id: -212 })).toBeNull();
    expect(newSpoolIdentity()).not.toBe(newSpoolIdentity());
    for (const raw of ["spoolpilot://pair?t=private", "https://example.org/" + code, code + "/", "SP-XXXXX-XXXXO"]) {
      expect(parseLabel(raw)).toBeNull();
    }
  });

  it("escapes untrusted text and omits secrets and mutable amounts", () => {
    const { first } = samples;
    const html = labelDocument([{ ...first, color_name: "<script>alert(1)</script>", rgba: '"><svg />' }], "roll", "pl");
    for (const banned of ["<script", "<svg", first.tag_uid, first.notes, first.client_uuid, "980 g"]) {
      expect(html).not.toContain(banned);
    }
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("Tara 182,3 g");
    expect(html).toContain("50mm 25mm");
    expect(() => labelDocument([first, first], "a4", "en")).toThrow();
    expect(() => labelDocument(Array(101).fill(first), "a4", "en")).toThrow();
  });
});
