import { expect, it } from "vitest";
import { strToU8, zipSync } from "fflate";
import cases from "../../../../tests/fixtures/studio_plates.json";
import { plainSummary, readPlateMetadata, studioPrinter } from "../studioFile";

it("keeps A1 distinct from mini even if the mini is listed first", () => {
  const models = ["Bambu Lab A1 mini 0.4 nozzle", "Bambu Lab A1 0.4 nozzle"];
  for (const hint of ["A1", "N2S", "Bambu Lab A1"]) expect(studioPrinter(hint, models)).toBe(models[1]);
  for (const hint of ["A1 mini", "N1"]) expect(studioPrinter(hint, models)).toBe(models[0]);
});

it("uses numeric plate order without opening G-code members", () => {
  const input = Object.fromEntries(cases.map(p => ["Metadata/plate_" + p.plate + ".gcode", strToU8("G28")]));
  const plates = readPlateMetadata(zipSync(input));
  expect(plates.map(p => p.plate)).toEqual([2,10]);
  expect(plates.every(p => p.grams === null)).toBe(true);
  expect(() => readPlateMetadata(zipSync({ "3D/3dmodel.model": strToU8("<model/>") }))).toThrow("UNSLICED");
  expect(() => readPlateMetadata(new Uint8Array([0,1,2]))).toThrow();
});

it("accepts multi-colour Orca and Bambu headers without summing a duplicated total", () => {
  for (const p of cases) {
    const base = "; total layer number: " + p.layers + "\n; filament used [g] = " + p.weights.join(", ");
    expect(plainSummary(base).strands).toHaveLength(p.weights.filter(x=>x>0).length);
    expect(plainSummary(base)).toMatchObject({ grams: p.grams, layers: p.layers });
    expect(plainSummary(base+"\n; total filament weight [g] : "+p.grams).grams).toBe(p.grams);
  }
  expect(plainSummary("G28\nM83\nG1 X5").grams).toBeNull();
  expect(() => plainSummary("Not G-code")).toThrow();
});

it("does not substitute a different printer when the system has only the mini installed", () => {
  const mini = "Bambu Lab A1 mini 0.4 nozzle";
  for (const hint of ["A1","N2S"]) expect(studioPrinter(hint,[mini])).toBe("Bambu Lab A1 0.4 nozzle");
  expect(studioPrinter("N1",["Bambu Lab A1 0.4 nozzle"])).toBe(mini);
  expect(studioPrinter("C12",[mini])).toBe("Bambu Lab P1S 0.4 nozzle");
  expect(studioPrinter("A1 Mini",[mini.replace("0.4","0.2"),mini])).toBe(mini);
});

import materials from "../../../../tests/fixtures/plate_materials.json";
it.each(materials)("keeps the material of each active tool when the plate also has a total", p => {
  const header = "; total filament weight [g] = "+p.grams+"\n; filament used [g] = "+p.weights.join(", ")+
    "\n; filament_type = "+p.types.join(";");
  expect(plainSummary(header).strands.map(x=>x.material)).toEqual(p.expected);
});
