/**
 * Precision Filament Accounting v2, EMA self-calibration, and runout risk classification.
 * Exact TypeScript parity with `backend/gcode_analysis.py`, verified via `tests/fixtures/precision_accounting_v2.json`.
 */
import type { AppSettings, PrintBreakdown, Spool } from "../types/domain";

export interface DensityRatioResult {
  ratio: number;
  meta: {
    spool_density_g_cm3: number;
    slicer_density_g_cm3: number | null;
    density_factor: number;
    density_source: string;
    applied: boolean;
  };
}

// Keep specific subtypes ahead of their base materials, as in backend/gcode_analysis.py.
const MATERIAL_DENSITIES: [string, number][] = [
  ["PLA MATTE", 1.32],
  ["PLA-MATTE", 1.32],
  ["PLA MARBLE", 1.31],
  ["PLA-CF", 1.29],
  ["PLA CF", 1.29],
  ["PLA SPARKLE", 1.28],
  ["PLA GALAXY", 1.28],
  ["PLA METAL", 1.28],
  ["PLA SILK", 1.25],
  ["PLA WOOD", 1.2],
  ["PLA AERO", 1.05],
  ["LW-PLA", 1.05],
  ["PLA", 1.24],
  ["PETG-CF", 1.3],
  ["PETG CF", 1.3],
  ["PETG-GF", 1.32],
  ["PETG", 1.27],
  ["ABS-GF", 1.15],
  ["ABS-CF", 1.14],
  ["ABS", 1.05],
  ["ASA-CF", 1.16],
  ["ASA", 1.07],
  ["TPU", 1.21],
  ["TPE", 1.19],
  ["PA6-CF", 1.18],
  ["PAHT-CF", 1.18],
  ["PA-CF", 1.18],
  ["PA12-CF", 1.17],
  ["PA", 1.14],
  ["NYLON", 1.14],
  ["PC-FR", 1.22],
  ["PC", 1.2],
  ["PVA", 1.23],
  ["HIPS", 1.04],
  ["SUPPORT", 1.24],
];

export function defaultDensityForMaterial(material: string, subtype = ""): number {
  const name = `${(material || "PLA").trim()} ${(subtype || "").trim()}`.toUpperCase().trim();
  return MATERIAL_DENSITIES.find(([key]) => name.includes(key))?.[1] ?? 1.24;
}

export function computeDensityRatioWithMeta(
  spoolDensity: number | null | undefined,
  spoolMaterial: string,
  spoolSubtype = "",
  slicerDensity: number | null | undefined = null,
  _slicerMaterial = "",
  slicerDensitySource = "",
): DensityRatioResult {
  const spD =
    spoolDensity !== null && spoolDensity !== undefined && Number.isFinite(spoolDensity) && spoolDensity >= 0.6 && spoolDensity <= 3
      ? Number(spoolDensity)
      : defaultDensityForMaterial(spoolMaterial, spoolSubtype);

  // Never assume 1.24 when slicer metadata is absent (Cloud mode without G-code parsing)
  if (slicerDensity === null || slicerDensity === undefined || !Number.isFinite(slicerDensity) || slicerDensity < 0.6 || slicerDensity > 3) {
    return {
      ratio: 1.0,
      meta: {
        spool_density_g_cm3: Number(spD.toFixed(3)),
        slicer_density_g_cm3: null,
        density_factor: 1.0,
        density_source: slicerDensitySource || "skipped_no_slicer_meta",
        applied: false,
      },
    };
  }

  const slD = Number(slicerDensity);
  if (roundDecimal(Math.abs(spD - slD), 4) <= 0.01) {
    const src = slicerDensitySource ? `${slicerDensitySource}_matched` : "slicer_matched";
    return {
      ratio: 1.0,
      meta: {
        spool_density_g_cm3: Number(spD.toFixed(3)),
        slicer_density_g_cm3: Number(slD.toFixed(3)),
        density_factor: 1.0,
        density_source: src,
        applied: false,
      },
    };
  }

  const rawRatio = spD / slD;
  const clamped = Math.max(0.8, Math.min(1.25, rawRatio));
  const rounded = roundDecimal(clamped, 4);
  return {
    ratio: rounded,
    meta: {
      spool_density_g_cm3: Number(spD.toFixed(3)),
      slicer_density_g_cm3: Number(slD.toFixed(3)),
      density_factor: rounded,
      density_source: slicerDensitySource || "slicer_density",
      applied: true,
    },
  };
}

// Match the material buckets used by normalize_material_cal_key on the PC.
export function materialKey(material: string, subtype = ""): string {
  const mat = (material || "PLA").trim().toUpperCase();
  const full = mat + " " + (subtype || "").toUpperCase();
  if (mat.includes("PLA")) {
    if (full.includes("MATTE")) return "PLA MATTE";
    if (/CF|CARBON/.test(full)) return "PLA-CF";
    for (const kind of ["MARBLE", "SILK", "WOOD"]) {
      if (full.includes(kind)) return "PLA " + kind;
    }
    return /AERO|LW-PLA/.test(full) ? "LW-PLA" : "PLA";
  }
  if (mat.includes("PETG")) return /CF|CARBON/.test(full) ? "PETG-CF" : "PETG";
  if (/TPU|TPE/.test(mat)) return "TPU";
  if (mat.includes("ASA")) return "ASA";
  if (mat.includes("ABS")) return "ABS";
  if (/PA|NYLON/.test(mat)) return /CF|HT/.test(full) ? "PA-CF" : "PA";
  if (/^PC($| |-)/.test(mat)) return "PC";
  if (mat.includes("PVA")) return "PVA";
  return (mat.split(" ")[0] || "PLA").slice(0, 20);
}

export function agreedNozzle(...values: unknown[]): number | null {
  const sizes = new Set(values.filter(v => v != null && v !== "").map(v => Number(String(v).trim().replace(",","."))));
  const mm = [...sizes][0];
  return sizes.size === 1 && mm && [.2,.4,.6,.8].includes(mm) ? mm : null;
}

export function wasteForMaterial(
  globalPct: number, factors: AppSettings["material_waste_factors"], material: string, subtype = "",
  nozzle?: number | null, perMaterial = true,
) {
  const key = materialKey(material, subtype);
  const keys = perMaterial ? [key, key.split(/[ -]/)[0]!] : [];
  if (nozzle) keys.unshift((perMaterial ? key : "*") + " @" + nozzle.toFixed(1));
  for (const source of keys) {
    const entry = factors?.[source];
    if (entry && Number(entry.samples) >= 1 && Number.isFinite(entry.waste_pct)) {
      return { waste_multiplier_pct: entry.waste_pct, waste_source: source };
    }
  }
  return { waste_multiplier_pct: globalPct, waste_source: "global" };
}

export interface BreakdownOptions {
  waste_multiplier_pct?: number;
  waste_source?: string;
  startup_overhead_g?: number;
  add_overhead?: boolean;
  overhead_source?: string;
  flow_cali_active?: boolean;
  density_ratio?: number;
  density_meta?: DensityRatioResult["meta"] | null;
  ams_changes_count?: number;
  ams_change_waste_g?: number;
  ams_waste_skipped_reason?: string;
}

// Python rounds exact ties to even. Only binary fractions with denominator
// 2^(places+1) can be exact decimal half-steps. Avoid scaling near-ties first.
export function roundDecimal(value: number, places: number): number {
  const halfSteps = Math.abs(value) * 2 ** (places + 1);
  if (halfSteps % 2 === 1) {
    const scale = 10 ** places;
    const floor = Math.floor(value * scale);
    return (floor % 2 === 0 ? floor : floor + 1) / scale;
  }
  return Number(value.toFixed(places));
}

export function round2(v: number): number {
  return roundDecimal(v, 2);
}

export function buildFilamentAccountingBreakdown(
  rawG: number,
  opts: BreakdownOptions = {},
): { total_g: number; breakdown: PrintBreakdown } {
  const base = Math.max(0, Number(rawG || 0));
  const dRatio = Math.max(0.8, Math.min(1.25, Number(opts.density_ratio ?? 1.0)));
  const wastePct = Math.max(0, Math.min(25, Number(opts.waste_multiplier_pct ?? 0.0)));
  const addOverhead = opts.add_overhead !== false;
  const overheadG = addOverhead ? Math.max(0, Math.min(50, Number(opts.startup_overhead_g ?? 0.0))) : 0.0;
  const amsSwaps = Math.max(0, Math.floor(Number(opts.ams_changes_count ?? 0)));
  const amsWastePerSwap = Math.max(0, Math.min(3, Number(opts.ams_change_waste_g ?? 0.0)));
  const amsWasteG = round2(amsSwaps * amsWastePerSwap);

  const afterDensity = base * dRatio;
  const densityDeltaG = round2(afterDensity - base);
  const wasteFactorG = round2(afterDensity * (wastePct / 100.0));
  const totalDeductedG = round2(afterDensity * (1 + wastePct / 100) + overheadG + amsSwaps * amsWastePerSwap);

  const dm = opts.density_meta;
  const breakdown: PrintBreakdown = {
    base_slicer_g: round2(base),
    density_factor: roundDecimal(dRatio, 4),
    density_delta_g: densityDeltaG,
    slicer_density_g_cm3: dm ? dm.slicer_density_g_cm3 : null,
    spool_density_g_cm3: dm ? dm.spool_density_g_cm3 : null,
    density_source: dm?.density_source || (Math.abs(dRatio - 1) >= 0.004 ? "applied" : "skipped"),
    startup_overhead_g: round2(overheadG),
    overhead_source: overheadG > 0 ? opts.overhead_source || "static_fallback" : "none",
    flow_cali_active: Boolean(opts.flow_cali_active),
    ams_swaps: amsSwaps,
    ams_waste_g: amsWasteG,
    ams_waste_skipped_reason: opts.ams_waste_skipped_reason || "",
    waste_pct: round2(wastePct),
    waste_source: opts.waste_source || "global",
    waste_factor_g: wasteFactorG,
    total_deducted_g: totalDeductedG,
  };

  return { total_g: totalDeductedG, breakdown };
}

export interface EmaCalibrationResult {
  updated: boolean;
  reason: "calibrated" | "sample_too_small" | "outlier" | "unknown_nozzle" | "mixed_nozzles";
  nozzle_mm?: number;
  old_waste_pct: number;
  new_waste_pct: number;
  drift_g: number;
  observed_extra_pct: number;
  sample_grams: number;
  theoretical_expected_g: number;
  outlier_limit_pct: number;
}

export function computeSelfCalibratedWastePct(
  currentWastePct: number,
  expectedRemainingG: number,
  measuredRemainingG: number,
  gramsUsedSinceLastWeigh: number,
  opts?: {
    min_sample_g?: number;
    max_outlier_pct?: number;
    ema_alpha?: number;
    min_pct?: number;
    max_pct?: number;
  },
): EmaCalibrationResult {
  const minSample = opts?.min_sample_g ?? 150.0;
  const maxOutlier = opts?.max_outlier_pct ?? 15.0;
  const alpha = opts?.ema_alpha ?? 0.3;
  const minPct = opts?.min_pct ?? 0.0;
  const rawPct = Number.isFinite(currentWastePct) ? currentWastePct : 0;
  const maxPct = Math.max(opts?.max_pct ?? 6, Math.min(15, rawPct));

  const cur = Math.max(minPct, Math.min(maxPct, rawPct));
  const drift = expectedRemainingG - measuredRemainingG;
  const sample = Math.max(0, Number(gramsUsedSinceLastWeigh || 0));

  if (sample < minSample) {
    return {
      updated: false,
      reason: "sample_too_small",
      old_waste_pct: round2(cur),
      new_waste_pct: round2(cur),
      drift_g: roundDecimal(drift, 1),
      observed_extra_pct: 0,
      sample_grams: roundDecimal(sample, 1),
      theoretical_expected_g: roundDecimal(expectedRemainingG, 1),
      outlier_limit_pct: maxOutlier,
    };
  }

  const observedExtraPct = (drift / sample) * 100;
  if (Math.abs(observedExtraPct) > maxOutlier) {
    return {
      updated: false,
      reason: "outlier",
      old_waste_pct: round2(cur),
      new_waste_pct: round2(cur),
      drift_g: roundDecimal(drift, 1),
      observed_extra_pct: round2(observedExtraPct),
      sample_grams: roundDecimal(sample, 1),
      theoretical_expected_g: roundDecimal(expectedRemainingG, 1),
      outlier_limit_pct: maxOutlier,
    };
  }

  const impliedTarget = Math.max(minPct, Math.min(maxPct, cur + observedExtraPct));
  const updated = round2(Math.max(minPct, Math.min(maxPct, (1 - alpha) * cur + alpha * impliedTarget)));
  return {
    updated: true,
    reason: "calibrated",
    old_waste_pct: round2(cur),
    new_waste_pct: updated,
    drift_g: roundDecimal(drift, 1),
    observed_extra_pct: round2(observedExtraPct),
    sample_grams: roundDecimal(sample, 1),
    theoretical_expected_g: roundDecimal(expectedRemainingG, 1),
    outlier_limit_pct: maxOutlier,
  };
}

export function gramsSinceWeigh(spool: Spool): number {
  const tracked = spool.grams_used_since_last_weigh ?? 0;
  return Math.max(0, spool.last_weighed_at || tracked > 0 ? tracked : spool.weight_used || 0);
}

export function driftMarginG(spool: Spool): number {
  return roundDecimal(Math.max(5, Math.min(30, gramsSinceWeigh(spool) * 0.025)), 1);
}

export interface RunoutRiskResult {
  level: "safe" | "risk" | "shortage";
  after_print_raw_g: number;
  drift_margin_g: number;
  shortfall_g: number;
  buffer_g: number;
}

export function classifyRunoutRisk(afterPrintRawG: number, driftMarginG: number): RunoutRiskResult {
  const margin = Math.max(5, driftMarginG);
  return {
    level: afterPrintRawG < 0 ? "shortage" : afterPrintRawG < margin ? "risk" : "safe",
    after_print_raw_g: roundDecimal(afterPrintRawG, 1),
    drift_margin_g: roundDecimal(margin, 1),
    shortfall_g: roundDecimal(Math.max(0, -afterPrintRawG), 1),
    buffer_g: roundDecimal(Math.max(0, afterPrintRawG), 1),
  };
}


export function estimatedGross(spool: {label_weight: number; weight_used: number; core_weight?: number | null}) {
  return round2(Math.max(0, spool.label_weight - spool.weight_used) + (spool.core_weight ?? 250));
}
