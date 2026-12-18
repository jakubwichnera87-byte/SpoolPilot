import { unzipSync } from "fflate";
import { round2 } from "./accountingLocal";

export interface StudioPlate {
  plate?: number;
  grams: number | null;
  seconds?: number;
  time?: string;
  layers?: number;
  strands: { material: string; color: string; grams: number }[];
}

const families: Record<string,string> = {
  a1mini: "A1 mini", a1m: "A1 mini", n1: "A1 mini", a1: "A1", n2s: "A1",
  p1p: "P1P", c11: "P1P", p1s: "P1S", c12: "P1S", x1e: "X1E", c13: "X1E",
  x1c: "X1 Carbon", x1carbon: "X1 Carbon", blp001: "X1 Carbon", x1: "X1", blp002: "X1",
  h2d: "H2D", o1d: "H2D", h2dlaser: "H2D Laser", o1e: "H2D Laser", o1l: "H2D Laser",
};
export function printerFamily(value?: string) {
  const name = String(value || "").trim().toLowerCase().replace(/^bambu lab\s*/, "")
    .replace(/\s+\d+(?:\.\d+)?\s*(?:mm\s*)?nozzle.*$/, "").replace(/[\s_-]+/g, "");
  return families[name];
}
export function studioPrinter(hint: string | undefined, models: string[], fitted?: string) {
  const family = printerFamily(hint);
  const diameter = Number(fitted?.replace(",", "."));
  if (family && [0.2,0.4,0.6,0.8].includes(diameter)) {
    return models.find(p => printerFamily(p) === family && p.toLowerCase().endsWith(" "+diameter+" nozzle"))
      ?? `Bambu Lab ${family} ${diameter} nozzle`;
  }
  const exact = models.find(p => p.toLowerCase() === hint?.trim().toLowerCase());
  if (exact) return exact;
  if (!family) return models[0] || "Bambu Lab A1 mini 0.4 nozzle";
  const compatible = models.filter(p => printerFamily(p) === family);
  return compatible.find(p => / 0\.4 nozzle$/i.test(p)) ?? compatible[0] ?? `Bambu Lab ${family} 0.4 nozzle`;
}

function positive(value: unknown): number {
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : 0;
}

export function plainSummary(text: string): StudioPlate {
  if (!/^\s*(?:N\d+\s+)?(?:[GMT]\d+|;\s*(?:total layer number|total filament weight|filament used))/im.test(text)) {
    throw new Error("INVALID");
  }
  const feeds = text.match(/;\s*filament used \[g\]\s*[:=]\s*([^\r\n]+)/i);
  const materials = (text.match(/;\s*filament_type\s*[:=]\s*([^\r\n]+)/i)?.[1] || "").split(/[,;]/);
  const weights = text.match(/;\s*total filament weight \[g\]\s*[:=]\s*([^\r\n]+)/i)
    ?? feeds;
  const sum = (weights?.[1] || "").split(/[,;\s]+/).reduce((a, x) => a + positive(x), 0);
  return {
    grams: sum > 0 ? round2(sum) : null,
    layers: positive(text.match(/total layer number:\s*(\d+)/i)?.[1]) || undefined,
    time: text.match(/total estimated time:\s*([^;\r\n]+)/i)?.[1]?.trim(),
    strands: (feeds?.[1] || weights?.[1] || "").trim().split(/[,;\s]+/).map((g,i) => ({
      material: materials[i]?.replace(/"/g,"").trim() || "", color:"", grams:positive(g),
    })).filter(f=>f.grams>0),
  };
}

export function readPlateMetadata(data: Uint8Array): StudioPlate[] {
  const ids = new Set<number>();
  let seen = false;
  const meta = "Metadata/slice_info.config";
  const xml = unzipSync(data, { filter: f => {
    const n = f.name.match(/^Metadata\/plate_([1-9]\d*)\.gcode$/)?.[1];
    if (n && f.originalSize) {
      if (ids.has(Number(n))) throw new Error("INVALID");
      ids.add(Number(n));
    }
    if (f.name !== meta) return false;
    if (seen || f.originalSize > 2 * 1024 * 1024) throw new Error("INVALID");
    seen = true;
    return true;
  } })[meta];
  if (!ids.size) throw new Error("UNSLICED");
  const byId = new Map<number, StudioPlate>();
  if (xml) {
    const raw = new TextDecoder().decode(xml);
    if (/<!DOCTYPE/i.test(raw)) throw new Error("INVALID");
    const doc = new DOMParser().parseFromString(raw, "application/xml");
    if (doc.querySelector("parsererror")) throw new Error("INVALID");
    const plates = doc.querySelectorAll("plate");
    for (const p of plates) {
      const field = (k: string) => p.querySelector(`metadata[key="${k}"]`)?.getAttribute("value");
      const id = positive(field("index")) || (ids.size === 1 && plates.length === 1 ? [...ids][0] : undefined);
      if (!id || !ids.has(id)) continue;
      const strands = Array.from(p.querySelectorAll("filament")).map(f => ({
        material: f.getAttribute("type") || "—", color: f.getAttribute("color") || "",
        grams: positive(f.getAttribute("used_g")),
      })).filter(f => f.grams > 0);
      const total = positive(field("weight")) || strands.reduce((sum, f) => sum + f.grams, 0);
      byId.set(id, { plate: id, strands, grams: total ? round2(total) : null, seconds: positive(field("prediction")) });
    }
  }
  return [...ids].sort((a,b) => a-b).map(plate => byId.get(plate) ?? { plate, grams: null, strands: [] });
}

/** Read-only. No upload, inventory changes, machine commands or extraction to disk. */
export async function inspectLocalFile(file: File): Promise<StudioPlate[]> {
  if (/\.gcode$/i.test(file.name)) {
    const chunk = 256 * 1024;
    const head = await file.slice(0, chunk).text();
    const tail = file.size > chunk ? await file.slice(-chunk).text() : "";
    return [plainSummary(head + "\n" + tail)];
  }
  if (!/\.3mf$/i.test(file.name)) throw new Error("INVALID");
  if (file.size > 48 * 1024 * 1024) throw new Error("LARGE");
  return readPlateMetadata(new Uint8Array(await file.arrayBuffer()));
}
