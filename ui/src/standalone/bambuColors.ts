/**
 * Official Bambu Lab color & RFID line code resolver (TypeScript parity with backend/filament_catalog.py).
 * Verified against shared golden fixtures in `tests/fixtures/bambu_colors.json`.
 */

export interface CatalogColorEntry {
  manufacturer: string;
  material: string;
  color_name: string;
  hex_color: string;
}

interface BambuColorSpec {
  material: string;
  subtype: string;
  name: string;
  hex6: string;
}

export const BAMBU_RFID_LINE_MAP: Record<string, [string, string]> = {
  GFA00: ["PLA", "Basic"],
  GFA01: ["PLA", "Matte"],
  GFA02: ["PLA", "Metal"],
  GFA05: ["PLA", "Silk"],
  GFA06: ["PLA", "Silk+"],
  GFA07: ["PLA", "Marble"],
  GFA08: ["PLA", "Sparkle"],
  GFA09: ["PLA", "Tough"],
  GFA11: ["PLA", "Aero"],
  GFA12: ["PLA", "Glow"],
  GFA15: ["PLA", "Galaxy"],
  GFA16: ["PLA", "Wood"],
  GFA50: ["PLA", "CF"],
  GFG00: ["PETG", "Basic"],
  GFG01: ["PETG", "Translucent"],
  GFG02: ["PETG", "HF"],
  GFG50: ["PETG", "CF"],
  GFB00: ["ABS", "Basic"],
  GFB01: ["ASA", "Basic"],
  GFB50: ["ABS", "GF"],
  GFB60: ["PA6", "CF"],
  GFN03: ["PA", "CF"],
  GFN04: ["PAHT", "CF"],
  GFN05: ["PA6", "CF"],
  GFS00: ["Support", "PLA"],
  GFS01: ["Support", "PA/PET"],
  GFS02: ["Support", "PLA/PETG"],
  GFU00: ["TPU", "95A HF"],
  GFU01: ["TPU", "95A"],
  GFU02: ["TPU", "for AMS"],
  GFC00: ["PC", "Basic"],
};

// Official Bambu Lab filament palette matching backend/filament_catalog.py
export const OFFICIAL_BAMBU_COLORS: BambuColorSpec[] = [
  // PLA Basic
  { material: "PLA", subtype: "Basic", name: "Jade White", hex6: "FFFFFF" },
  { material: "PLA", subtype: "Basic", name: "Beige", hex6: "F7E6DE" },
  { material: "PLA", subtype: "Basic", name: "Gold", hex6: "E4BD68" },
  { material: "PLA", subtype: "Basic", name: "Silver", hex6: "A6A9AA" },
  { material: "PLA", subtype: "Basic", name: "Gray", hex6: "8E9089" },
  { material: "PLA", subtype: "Basic", name: "Bronze", hex6: "847D48" },
  { material: "PLA", subtype: "Basic", name: "Brown", hex6: "9D432C" },
  { material: "PLA", subtype: "Basic", name: "Red", hex6: "C12E1F" },
  { material: "PLA", subtype: "Basic", name: "Magenta", hex6: "EC008C" },
  { material: "PLA", subtype: "Basic", name: "Pink", hex6: "F55A74" },
  { material: "PLA", subtype: "Basic", name: "Orange", hex6: "FF6A13" },
  { material: "PLA", subtype: "Basic", name: "Yellow", hex6: "F4EE2A" },
  { material: "PLA", subtype: "Basic", name: "Bambu Green", hex6: "00AE42" },
  { material: "PLA", subtype: "Basic", name: "Mistletoe Green", hex6: "3F8E43" },
  { material: "PLA", subtype: "Basic", name: "Cyan", hex6: "0086D6" },
  { material: "PLA", subtype: "Basic", name: "Blue", hex6: "0A2989" },
  { material: "PLA", subtype: "Basic", name: "Purple", hex6: "5E43B7" },
  { material: "PLA", subtype: "Basic", name: "Blue Gray", hex6: "5B6579" },
  { material: "PLA", subtype: "Basic", name: "Dark Gray", hex6: "545454" },
  { material: "PLA", subtype: "Basic", name: "Black", hex6: "000000" },
  { material: "PLA", subtype: "Basic", name: "Black", hex6: "161616" },
  { material: "PLA", subtype: "Basic", name: "Light Gray", hex6: "D1D3D5" },
  { material: "PLA", subtype: "Basic", name: "Maroon Red", hex6: "9D2235" },
  { material: "PLA", subtype: "Basic", name: "Bright Green", hex6: "BECF00" },
  { material: "PLA", subtype: "Basic", name: "Turquoise", hex6: "00B1B7" },
  { material: "PLA", subtype: "Basic", name: "Cobalt Blue", hex6: "0056B8" },
  { material: "PLA", subtype: "Basic", name: "Indigo Purple", hex6: "482960" },
  { material: "PLA", subtype: "Basic", name: "Sunflower Yellow", hex6: "FEC600" },
  { material: "PLA", subtype: "Basic", name: "Hot Pink", hex6: "F5547C" },
  { material: "PLA", subtype: "Basic", name: "Cocoa Brown", hex6: "6F5034" },
  // PLA Matte
  { material: "PLA", subtype: "Matte", name: "Ivory White", hex6: "FFFFFF" },
  { material: "PLA", subtype: "Matte", name: "Bone White", hex6: "CBC6B8" },
  { material: "PLA", subtype: "Matte", name: "Desert Tan", hex6: "E8DBB7" },
  { material: "PLA", subtype: "Matte", name: "Latte Brown", hex6: "D3B7A7" },
  { material: "PLA", subtype: "Matte", name: "Caramel", hex6: "AE835B" },
  { material: "PLA", subtype: "Matte", name: "Terracotta", hex6: "B15533" },
  { material: "PLA", subtype: "Matte", name: "Dark Brown", hex6: "7D6556" },
  { material: "PLA", subtype: "Matte", name: "Dark Chocolate", hex6: "4D3324" },
  { material: "PLA", subtype: "Matte", name: "Lilac Purple", hex6: "AE96D4" },
  { material: "PLA", subtype: "Matte", name: "Sakura Pink", hex6: "E8AFCF" },
  { material: "PLA", subtype: "Matte", name: "Mandarin Orange", hex6: "F99963" },
  { material: "PLA", subtype: "Matte", name: "Lemon Yellow", hex6: "F7D959" },
  { material: "PLA", subtype: "Matte", name: "Plum", hex6: "950051" },
  { material: "PLA", subtype: "Matte", name: "Scarlet Red", hex6: "DE4343" },
  { material: "PLA", subtype: "Matte", name: "Dark Red", hex6: "BB3D43" },
  { material: "PLA", subtype: "Matte", name: "Dark Green", hex6: "68724D" },
  { material: "PLA", subtype: "Matte", name: "Grass Green", hex6: "61C680" },
  { material: "PLA", subtype: "Matte", name: "Apple Green", hex6: "C2E189" },
  { material: "PLA", subtype: "Matte", name: "Ice Blue", hex6: "A3D8E1" },
  { material: "PLA", subtype: "Matte", name: "Sky Blue", hex6: "56B7E6" },
  { material: "PLA", subtype: "Matte", name: "Marine Blue", hex6: "0078BF" },
  { material: "PLA", subtype: "Matte", name: "Dark Blue", hex6: "042F56" },
  { material: "PLA", subtype: "Matte", name: "Ash Gray", hex6: "9B9EA0" },
  { material: "PLA", subtype: "Matte", name: "Nardo Gray", hex6: "757575" },
  { material: "PLA", subtype: "Matte", name: "Charcoal", hex6: "000000" },
  { material: "PLA", subtype: "Matte", name: "Charcoal", hex6: "161616" },
  // PETG HF & Basic
  { material: "PETG", subtype: "HF", name: "White", hex6: "FFFFFF" },
  { material: "PETG", subtype: "HF", name: "Yellow", hex6: "FFD00B" },
  { material: "PETG", subtype: "HF", name: "Orange", hex6: "F75403" },
  { material: "PETG", subtype: "HF", name: "Green", hex6: "00AE42" },
  { material: "PETG", subtype: "HF", name: "Lime Green", hex6: "6EE53C" },
  { material: "PETG", subtype: "HF", name: "Forest Green", hex6: "39541A" },
  { material: "PETG", subtype: "HF", name: "Blue", hex6: "002E96" },
  { material: "PETG", subtype: "HF", name: "Lake Blue", hex6: "1F79E5" },
  { material: "PETG", subtype: "HF", name: "Red", hex6: "EB3A3A" },
  { material: "PETG", subtype: "HF", name: "Peanut Brown", hex6: "875718" },
  { material: "PETG", subtype: "HF", name: "Cream", hex6: "F9DFB9" },
  { material: "PETG", subtype: "HF", name: "Gray", hex6: "ADB1B2" },
  { material: "PETG", subtype: "HF", name: "Dark Gray", hex6: "515151" },
  { material: "PETG", subtype: "HF", name: "Black", hex6: "000000" },
  { material: "PETG", subtype: "HF", name: "Black", hex6: "161616" },
  { material: "PETG", subtype: "Basic", name: "Black", hex6: "000000" },
  { material: "PETG", subtype: "Basic", name: "Black", hex6: "161616" },
  { material: "PETG", subtype: "Basic", name: "White", hex6: "FFFFFF" },
];

export function normalizeHex6(raw: string | undefined | null): string {
  const clean = String(raw || "").trim().replace(/^#/, "").toUpperCase();
  if (/^[0-9A-F]{8}$/.test(clean)) return clean.slice(0, 6);
  if (/^[0-9A-F]{6}$/.test(clean)) return clean;
  if (/^[0-9A-F]{3}$/.test(clean)) {
    return clean
      .split("")
      .map((c) => c + c)
      .join("");
  }
  return "808080";
}

export function normalizeRgba(raw: string | undefined | null): string {
  const clean = String(raw || "").trim().replace(/^#/, "").toUpperCase();
  if (/^[0-9A-F]{8}$/.test(clean)) return clean;
  return normalizeHex6(clean) + "FF";
}

function hexToRgb(h6: string): [number, number, number] {
  const n = normalizeHex6(h6);
  return [parseInt(n.slice(0, 2), 16), parseInt(n.slice(2, 4), 16), parseInt(n.slice(4, 6), 16)];
}

export function colorDistanceRgb(a: string, b: string): number {
  const [r1, g1, b1] = hexToRgb(a);
  const [r2, g2, b2] = hexToRgb(b);
  return Math.hypot(r1 - r2, g1 - g2, b1 - b2);
}

export function resolveBambuRfidLine(
  trayType = "",
  traySubBrands = "",
  trayInfoIdx = "",
): { material: string; subtype: string; label: string } {
  const idx = String(trayInfoIdx || "").trim().toUpperCase();
  const mapped = BAMBU_RFID_LINE_MAP[idx];
  if (mapped) {
    const [mat, sub] = mapped;
    return { material: mat, subtype: sub, label: sub ? `${mat} ${sub}` : mat };
  }
  const baseMat = String(trayType || "").trim() || "PLA";
  const sb = String(traySubBrands || "").trim();
  if (sb) {
    const lowSb = sb.toLowerCase();
    const lowMat = baseMat.toLowerCase();
    if (lowSb.startsWith(lowMat + " ")) {
      const sub = sb.slice(baseMat.length).trim();
      return { material: baseMat, subtype: sub, label: `${baseMat} ${sub}`.trim() };
    }
    return { material: baseMat, subtype: sb, label: `${baseMat} ${sb}`.trim() };
  }
  return { material: baseMat, subtype: "", label: baseMat };
}

function humanFallbackColorName(h6: string): string {
  const [r, g, b] = hexToRgb(h6);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const lum = 0.299 * r + 0.587 * g + 0.114 * b;
  const sat = max === 0 ? 0 : (max - min) / max;

  if (sat < 0.14) {
    if (lum < 38) return "Black";
    if (lum < 110) return "Dark Gray";
    if (lum < 195) return "Gray";
    if (lum < 235) return "Light Gray";
    return "White";
  }

  let hue = 0;
  const d = max - min;
  if (d > 0) {
    if (max === r) hue = ((g - b) / d + (g < b ? 6 : 0)) * 60;
    else if (max === g) hue = ((b - r) / d + 2) * 60;
    else hue = ((r - g) / d + 4) * 60;
  }

  const darkPrefix = lum < 95 ? "Dark " : lum > 200 ? "Light " : "";
  if (hue < 15 || hue >= 345) return `${darkPrefix}Red`;
  if (hue < 40) return `${darkPrefix}Orange`;
  if (hue < 70) return `${darkPrefix}Yellow`;
  if (hue < 160) return `${darkPrefix}Green`;
  if (hue < 200) return `${darkPrefix}Cyan`;
  if (hue < 255) return `${darkPrefix}Blue`;
  if (hue < 295) return `${darkPrefix}Purple`;
  return `${darkPrefix}Pink`;
}

export function resolveBambuRfidColorName(
  rgba: string,
  material = "",
  subtype = "",
  trayInfoIdx = "",
  extraCatalog?: CatalogColorEntry[],
): string {
  const targetHex = normalizeHex6(rgba);
  let mat = String(material || "").trim().toUpperCase();
  let sub = String(subtype || "").trim().toUpperCase();
  if (trayInfoIdx) {
    const line = resolveBambuRfidLine(material, subtype, trayInfoIdx);
    if (!mat) mat = line.material.toUpperCase();
    if (!sub) sub = line.subtype.toUpperCase();
  }

  const candidates: Array<{ name: string; hex6: string; matMatch: boolean; subMatch: boolean }> = [];

  for (const c of OFFICIAL_BAMBU_COLORS) {
    candidates.push({
      name: c.name,
      hex6: c.hex6,
      matMatch: !mat || c.material.toUpperCase() === mat,
      subMatch: !sub || c.subtype.toUpperCase() === sub,
    });
  }

  if (extraCatalog && extraCatalog.length > 0) {
    for (const c of extraCatalog) {
      if (!String(c.manufacturer || "").toLowerCase().includes("bambu")) continue;
      const cm = String(c.material || "").toUpperCase();
      candidates.push({
        name: c.color_name,
        hex6: normalizeHex6(c.hex_color),
        matMatch: !mat || cm.startsWith(mat),
        subMatch: !sub || cm.includes(sub),
      });
    }
  }

  // Tier 1: exact hex + material + subtype
  for (const c of candidates) {
    if (c.hex6 === targetHex && c.matMatch && c.subMatch) return c.name;
  }
  // Tier 2: exact hex + material
  for (const c of candidates) {
    if (c.hex6 === targetHex && c.matMatch) return c.name;
  }
  // Tier 3: closest within same material + subtype (<= 26 RGB distance)
  let bestDist = 9999;
  let bestName = "";
  for (const c of candidates) {
    if (!c.matMatch || !c.subMatch) continue;
    const dist = colorDistanceRgb(targetHex, c.hex6);
    if (dist < bestDist) {
      bestDist = dist;
      bestName = c.name;
    }
  }
  if (bestName && bestDist <= 26) return bestName;

  // Tier 4: closest within same material (<= 20 RGB distance)
  bestDist = 9999;
  bestName = "";
  for (const c of candidates) {
    if (!c.matMatch) continue;
    const dist = colorDistanceRgb(targetHex, c.hex6);
    if (dist < bestDist) {
      bestDist = dist;
      bestName = c.name;
    }
  }
  if (bestName && bestDist <= 20) return bestName;

  // Tier 5: human-readable HSL name (never raw #HEX)
  return humanFallbackColorName(targetHex);
}
