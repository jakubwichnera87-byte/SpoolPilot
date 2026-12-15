/**
 * Precision Filament Accounting v2, EMA self-calibration, and runout risk classification.
 * Exact TypeScript parity with `backend/gcode_analysis.py`, verified via `tests/fixtures/precision_accounting_v2.json`.
 */
import type { PrintBreakdown } from "../types/domain";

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

export function defaultDensityForMaterial(material: string, subtype = ""): number {
  const m = String(material || "").trim().toUpperCase();
  const s = String(subtype || "").trim().toUpperCase();
  if (m === "PLA") {
    if (s.includes("MATTE")) return 1.32;
    if (s.includes("SILK")) return 1.26;
    if (s.includes("CF")) return 1.22;
    if (s.includes("AERO")) return 1.21;
    if (s.includes("WOOD")) return 1.28;
    return 1.24;
  }
  if (m === "PETG") {
    if (s.includes("HF")) return 1.28;
    if (s.includes("CF")) return 1.25;
    return 1.27;
  }
  if (m === "ABS") return 1.05;
  if (m === "ASA") return 1.07;
  if (m === "TPU") return 1.22;
  if (m === "PC") return 1.2;
  if (m.startsWith("PA")) return 1.15;
  return 1.24;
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
    spoolDensity !== null && spoolDensity !== undefined && Number.isFinite(spoolDensity) && spoolDensity > 0
      ? Number(spoolDensity)
      : defaultDensityForMaterial(spoolMaterial, spoolSubtype);

  // Never assume 1.24 when slicer metadata is absent (Cloud mode without G-code parsing)
  if (slicerDensity === null || slicerDensity === undefined || !Number.isFinite(slicerDensity) || slicerDensity <= 0) {
    return {
      ratio: 1.0,
      meta: {
        spool_density_g_cm3: Number(spD.toFixed(3)),
        slicer_density_g_cm3: null,
        density_factor: 1.0,
        density_source: "skipped_no_slicer_meta",
        applied: false,
      },
    };
  }

  const slD = Number(slicerDensity);
  if (Math.abs(spD - slD) <= 0.01) {
    const src = slicerDensitySource ? `${slicerDensitySource}_matched` : "matched";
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
  const clamped = Math.max(0.75, Math.min(1.35, rawRatio));
  const rounded = Number(clamped.toFixed(4));
  return {
    ratio: rounded,
    meta: {
      spool_density_g_cm3: Number(spD.toFixed(3)),
      slicer_density_g_cm3: Number(slD.toFixed(3)),
      density_factor: rounded,
      density_source: slicerDensitySource || "gcode_metadata",
      applied: true,
    },
  };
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

function round2(v: number): number {
  return Math.round(v * 100) / 100;
}

export function buildFilamentAccountingBreakdown(
  rawG: number,
  opts: BreakdownOptions = {},
): { total_g: number; breakdown: PrintBreakdown } {
  const base = Math.max(0, Number(rawG || 0));
  const dRatio = Number(opts.density_ratio ?? 1.0);
  const wastePct = Math.max(0, Number(opts.waste_multiplier_pct ?? 0.0));
  const addOverhead = opts.add_overhead !== false;
  const overheadG = addOverhead ? Math.max(0, Number(opts.startup_overhead_g ?? 0.0)) : 0.0;
  const amsSwaps = Math.max(0, Math.floor(Number(opts.ams_changes_count ?? 0)));
  const amsWastePerSwap = Math.max(0, Number(opts.ams_change_waste_g ?? 0.0));
  const amsWasteG = round2(amsSwaps * amsWastePerSwap);

  const afterDensity = base * dRatio;
  const densityDeltaG = round2(afterDensity - base);
  const wasteFactorG = round2(afterDensity * (wastePct / 100.0));
  const totalDeductedG = round2(afterDensity + wasteFactorG + overheadG + amsWasteG);

  const dm = opts.density_meta;
  const breakdown: PrintBreakdown = {
    base_slicer_g: round2(base),
    density_factor: Number(dRatio.toFixed(4)),
    density_delta_g: densityDeltaG,
    slicer_density_g_cm3: dm ? dm.slicer_density_g_cm3 : null,
    spool_density_g_cm3: dm ? dm.spool_density_g_cm3 : null,
    density_source: dm ? dm.density_source : dRatio === 1.0 ? "none" : "custom",
    startup_overhead_g: round2(overheadG),
    overhead_source: opts.overhead_source || "static_fallback",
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
  reason: "calibrated" | "sample_too_small" | "outlier";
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
  const maxPct = opts?.max_pct ?? 6.0;

  const cur = Number(currentWastePct || 0);
  const drift = round2(expectedRemainingG - measuredRemainingG);
  const sample = Math.max(0, Number(gramsUsedSinceLastWeigh || 0));

  if (sample < minSample) {
    return {
      updated: false,
      reason: "sample_too_small",
      old_waste_pct: round2(cur),
      new_waste_pct: round2(cur),
      drift_g: drift,
      observed_extra_pct: 0,
      sample_grams: round2(sample),
      theoretical_expected_g: round2(expectedRemainingG),
      outlier_limit_pct: maxOutlier,
    };
  }

  const observedExtraPct = round2((drift / sample) * 100.0);
  if (Math.abs(observedExtraPct) > maxOutlier) {
    return {
      updated: false,
      reason: "outlier",
      old_waste_pct: round2(cur),
      new_waste_pct: round2(cur),
      drift_g: drift,
      observed_extra_pct: observedExtraPct,
      sample_grams: round2(sample),
      theoretical_expected_g: round2(expectedRemainingG),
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
    drift_g: drift,
    observed_extra_pct: observedExtraPct,
    sample_grams: round2(sample),
    theoretical_expected_g: round2(expectedRemainingG),
    outlier_limit_pct: maxOutlier,
  };
}

export interface RunoutRiskResult {
  level: "safe" | "risk" | "shortage";
  after_print_raw_g: number;
  drift_margin_g: number;
  shortfall_g: number;
  buffer_g: number;
}

export function classifyRunoutRisk(afterPrintRawG: number, driftMarginG: number): RunoutRiskResult {
  const after = round2(afterPrintRawG);
  const margin = Math.max(0, round2(driftMarginG));
  if (after < 0) {
    return {
      level: "shortage",
      after_print_raw_g: after,
      drift_margin_g: margin,
      shortfall_g: round2(Math.abs(after)),
      buffer_g: 0,
    };
  }
  if (after < margin) {
    return {
      level: "risk",
      after_print_raw_g: after,
      drift_margin_g: margin,
      shortfall_g: 0,
      buffer_g: after,
    };
  }
  return {
    level: "safe",
    after_print_raw_g: after,
    drift_margin_g: margin,
    shortfall_g: 0,
    buffer_g: after,
  };
}
