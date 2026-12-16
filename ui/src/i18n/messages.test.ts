import { describe, it, expect } from "vitest";
import { localizeMessage } from "./messages";
import { en } from "./en";
import { pl } from "./pl";

describe("language selection", () => {
  it("covers every app key in both languages", () => {
    expect(Object.keys(en).sort()).toEqual(Object.keys(pl).sort());
    for (const value of [...Object.values(en), ...Object.values(pl)]) expect(value.trim()).not.toBe("");
  });

  it("translates the action and diagnostic separately, keeping transport errors unmodified", () => {
    const source = "MQTT connected, but no fresh printer report. — 💡 Check the serial number and wake the printer, then retry.";
    expect(localizeMessage(source, "pl")).toContain("Sprawdź numer seryjny");
    expect(localizeMessage(source, "pl")).toContain("Brak aktualnego raportu");
    expect(localizeMessage(source, "en")).toBe(source);
    expect(localizeMessage("PC_NOT_PAIRED", "en")).toContain("Pair");
    expect(localizeMessage("PC_NOT_PAIRED", "pl")).toContain("sparuj");
  });

  it("keeps numbers, port, currency strings and unknown messages intact", () => {
    expect(localizeMessage("Spool #895 not found.", "pl")).toBe("Nie znaleziono szpuli nr 895.");
    expect(localizeMessage("Setting '$1' must be a finite number between 0 and 1.", "pl"))
      .toBe("Ustawienie „$1” wymaga liczby od 0 do 1.");
    expect(localizeMessage("Direct LAN MQTT :19883 + FTPS :990 OK (IDLE) — live report received", "pl"))
      .toContain("19883 + FTPS :990 OK (IDLE)");
    for (const source of ["custom", "toString", "constructor", "__proto__", "HTTP 412", "Printer {}"])
      expect(localizeMessage(source, "pl")).toBe(source);
  });
});
