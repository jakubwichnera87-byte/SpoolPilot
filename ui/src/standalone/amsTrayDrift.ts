/**
 * Per-slot AMS % drift learning from pure Wi-Fi MQTT telemetry (zero extra hardware).
 * Exact TypeScript parity with `backend/services/ams_tray_drift.py`,
 * locked via `tests/fixtures/ams_tray_drift.json`.
 */

export const EMA_ALPHA = 0.25;
export const MIN_SAMPLE_GRAMS = 5.0;
export const MAX_RUN_DRY_PCT = 15;
export const MAX_RUN_DRY_GRAMS = 100.0;
export const MAX_LEARNED_RESERVE_G = 100.0;

export interface AmsTrayDriftRecord {
  ams_id?: number;
  slot_id?: number;
  samples: number;
  ema_error_g: number;
  ema_ratio: number;
  max_under_read_g: number;
  run_dry_g: number;
  run_dry_samples: number;
  recommended_reserve_g: number;
  last_updated?: string;
}

export type AmsTrayDriftMap = Record<string, AmsTrayDriftRecord>;

function roundN(v: number, decimals: number): number {
  const f = Math.pow(10, decimals);
  return Math.round((v + Number.EPSILON) * f) / f;
}

export function trayDriftKey(
  serialNumber: string | null | undefined,
  amsId: number,
  slotId: number,
  printerId?: number | null,
): string {
  const ser = String(serialNumber || "").trim().toUpperCase();
  const prefix = ser || `P${Math.trunc(Number(printerId || 0))}`;
  return `${prefix}:${Math.trunc(amsId)}:${Math.trunc(slotId)}`;
}

export function computeRecommendedReserveG(rec?: Partial<AmsTrayDriftRecord> | null): number {
  if (!rec || typeof rec !== "object") return 0;
  const runDryG = Math.max(0, Number(rec.run_dry_g || 0));
  const runDrySamples = Math.trunc(Number(rec.run_dry_samples || 0));
  const samples = Math.trunc(Number(rec.samples || 0));
  const emaErr = Number(rec.ema_error_g || 0);
  const maxUnder = Math.max(0, Number(rec.max_under_read_g || 0));

  const fromRunDry = runDrySamples >= 1 ? runDryG : 0;
  const fromBias = samples >= 2 ? Math.max(0, emaErr) * 1.5 + maxUnder * 0.5 : 0;
  return roundN(Math.min(MAX_LEARNED_RESERVE_G, Math.max(fromRunDry, fromBias)), 1);
}

export function effectiveTrayDriftMarginG(
  baseMarginG: number,
  driftMap: AmsTrayDriftMap | null | undefined,
  serialNumber: string | null | undefined,
  amsId: number | null | undefined,
  slotId: number | null | undefined,
  printerId?: number | null,
  enabled = true,
): { effectiveMarginG: number; learnedReserveG: number } {
  const base = Math.max(0, roundN(Number(baseMarginG || 0), 1));
  if (!enabled || !driftMap || amsId == null || slotId == null) {
    return { effectiveMarginG: base, learnedReserveG: 0 };
  }
  const key = trayDriftKey(serialNumber, amsId, slotId, printerId);
  let rec = driftMap[key];
  if (!rec && serialNumber && printerId != null) {
    rec = driftMap[trayDriftKey("", amsId, slotId, printerId)];
  }
  const learned = computeRecommendedReserveG(rec);
  return { effectiveMarginG: roundN(Math.max(base, learned), 1), learnedReserveG: learned };
}

export function updateTrayDriftFromPrint(
  driftMap: AmsTrayDriftMap | null | undefined,
  params: {
    serial_number?: string | null;
    printer_id?: number | null;
    ams_id: number;
    slot_id: number;
    start_pct: number | null | undefined;
    end_pct: number | null | undefined;
    label_weight_g: number;
    actual_g: number;
    now_iso?: string;
  },
): { map: AmsTrayDriftMap; accepted: boolean } {
  const out: AmsTrayDriftMap = { ...(driftMap || {}) };
  const sPct = Number(params.start_pct);
  const ePct = Number(params.end_pct);
  const lw = Number(params.label_weight_g);
  const act = Number(params.actual_g);
  if (
    params.start_pct == null ||
    params.end_pct == null ||
    !Number.isFinite(sPct) ||
    !Number.isFinite(ePct) ||
    !Number.isFinite(lw) ||
    !Number.isFinite(act)
  ) {
    return { map: out, accepted: false };
  }
  if (!(ePct > 0 && ePct < sPct && sPct <= 100) || lw <= 0 || act < MIN_SAMPLE_GRAMS) {
    return { map: out, accepted: false };
  }

  const amsDropG = ((sPct - ePct) * lw) / 100;
  if (amsDropG < 1) return { map: out, accepted: false };

  const errorG = act - amsDropG;
  if (Math.abs(errorG) > Math.max(120, act * 0.6)) {
    return { map: out, accepted: false };
  }

  const ratio = Math.max(0.5, Math.min(2.0, act / amsDropG));
  const key = trayDriftKey(params.serial_number, params.ams_id, params.slot_id, params.printer_id);
  const prev = out[key];
  const prevSamples = Math.trunc(Number(prev?.samples || 0));
  const prevEmaErr = Number(prev?.ema_error_g || 0);
  const prevEmaRatio = Number(prev?.ema_ratio || 1);
  const prevMaxUnder = Math.max(0, Number(prev?.max_under_read_g || 0));

  let newEmaErr: number;
  let newEmaRatio: number;
  let newMaxUnder: number;
  if (prevSamples <= 0) {
    newEmaErr = roundN(errorG, 2);
    newEmaRatio = roundN(ratio, 4);
    newMaxUnder = roundN(Math.max(0, errorG), 2);
  } else {
    newEmaErr = roundN(prevEmaErr * (1 - EMA_ALPHA) + errorG * EMA_ALPHA, 2);
    newEmaRatio = roundN(prevEmaRatio * (1 - EMA_ALPHA) + ratio * EMA_ALPHA, 4);
    const decayed = errorG <= 0 ? prevMaxUnder * 0.9 : prevMaxUnder;
    newMaxUnder = roundN(Math.max(decayed, Math.max(0, errorG)), 2);
  }

  const rec: AmsTrayDriftRecord = {
    ...(prev || {}),
    ams_id: Math.trunc(params.ams_id),
    slot_id: Math.trunc(params.slot_id),
    samples: prevSamples + 1,
    ema_error_g: newEmaErr,
    ema_ratio: newEmaRatio,
    max_under_read_g: newMaxUnder,
    run_dry_g: roundN(Math.max(0, Number(prev?.run_dry_g || 0)), 1),
    run_dry_samples: Math.trunc(Number(prev?.run_dry_samples || 0)),
    recommended_reserve_g: 0,
    last_updated: params.now_iso || new Date().toISOString(),
  };
  rec.recommended_reserve_g = computeRecommendedReserveG(rec);
  out[key] = rec;
  return { map: out, accepted: true };
}

export function commitTrayRunDry(
  driftMap: AmsTrayDriftMap | null | undefined,
  params: {
    serial_number?: string | null;
    printer_id?: number | null;
    ams_id: number;
    slot_id: number;
    last_pct: number | null | undefined;
    label_weight_g: number;
    retracted_by_tangle?: boolean;
    now_iso?: string;
  },
): { map: AmsTrayDriftMap; accepted: boolean } {
  const out: AmsTrayDriftMap = { ...(driftMap || {}) };
  const pct = Number(params.last_pct);
  const lw = Number(params.label_weight_g);
  if (params.retracted_by_tangle || params.last_pct == null || !Number.isFinite(pct) || lw <= 0) {
    return { map: out, accepted: false };
  }
  if (pct <= 0 || pct > MAX_RUN_DRY_PCT) {
    return { map: out, accepted: false };
  }
  const readingG = roundN(Math.min(MAX_RUN_DRY_GRAMS, (pct * lw) / 100), 1);
  if (readingG <= 0) return { map: out, accepted: false };

  const key = trayDriftKey(params.serial_number, params.ams_id, params.slot_id, params.printer_id);
  const prev = out[key];
  const prevN = Math.trunc(Number(prev?.run_dry_samples || 0));
  const prevRd = Math.max(0, Number(prev?.run_dry_g || 0));
  const newRd = prevN <= 0 ? readingG : roundN(prevRd * (1 - EMA_ALPHA) + readingG * EMA_ALPHA, 1);

  const rec: AmsTrayDriftRecord = {
    ...(prev || {}),
    ams_id: Math.trunc(params.ams_id),
    slot_id: Math.trunc(params.slot_id),
    samples: Math.trunc(Number(prev?.samples || 0)),
    ema_error_g: roundN(Number(prev?.ema_error_g || 0), 2),
    ema_ratio: roundN(Number(prev?.ema_ratio || 1), 4),
    max_under_read_g: roundN(Math.max(0, Number(prev?.max_under_read_g || 0)), 2),
    run_dry_g: newRd,
    run_dry_samples: prevN + 1,
    recommended_reserve_g: 0,
    last_updated: params.now_iso || new Date().toISOString(),
  };
  rec.recommended_reserve_g = computeRecommendedReserveG(rec);
  out[key] = rec;
  return { map: out, accepted: true };
}
