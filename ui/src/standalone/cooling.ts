import type { LivePrinterState, ActivePrintFilament } from "../types/domain";

// Match the native PrintProgressService stale warning threshold.
export const REPORT_STALE_MS = 20 * 60000;

// A final script may wait for the plate to cool while Bambu still reports
// RUNNING. This is a display hint only, never a synthetic completion event.
export function coolingAfterLayers(s: LivePrinterState): boolean {
  return !!s.online && !s.awaiting_report && coolingReadings(s);
}

export function coolingReadings(s: LivePrinterState): boolean {
  return s.gcode_state === "RUNNING"
    && s.total_layers > 0 && s.current_layer === s.total_layers && s.progress_pct >= 80
    && s.nozzle_target === 0 && s.bed_target === 0 && s.nozzle_temp > 0 && s.nozzle_temp < 170
    && s.bed_temp > 0;
}

export function displayedStock(info: ActivePrintFilament | null, cooling: boolean) {
  const now = info?.now_remaining_g ?? info?.spool_live_g ?? info?.remaining_now_g;
  const final = info?.after_print_g ?? info?.spool_after_g;
  const forecast = cooling && info?.used_source !== "printer" && !!info?.has_usage_estimate
    && final != null && Number.isFinite(final);
  return {grams: forecast ? final : now, forecast};
}
