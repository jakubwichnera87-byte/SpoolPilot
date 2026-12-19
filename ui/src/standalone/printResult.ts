import { getNativeBridge } from "../platform/androidBridge";
import type { LivePrinterState, PrintJob } from "../types/domain";

function id(value: unknown): string {
  const key = String(value ?? "").trim();
  return key === "0" || key === "-1" ? "" : key;
}

// A reused task ID alone is insufficient if the subtask IDs disagree.
function sameJob(live: LivePrinterState, task: unknown, subtask: unknown): boolean {
  const pairs = [[id(task), id(live.task_id)], [id(subtask), id(live.subtask_id)]]
    .filter(([a, b]) => a && b);
  return pairs.length > 0 && pairs.every(([a, b]) => a === b);
}

/** Recover a terminal MQTT report recorded while the WebView was suspended. */
export function restoredResult(live: LivePrinterState, serial?: string) {
  if (!serial?.trim() || !["RUNNING", "PREPARE", "PAUSE"].includes(live.gcode_state)) return null;
  try {
    const raw = getNativeBridge()?.lastPrintResult?.();
    if (!raw) return null;
    const r = JSON.parse(raw);
    if (r.serial?.trim().toUpperCase() !== serial.trim().toUpperCase() ||
        (r.state !== "FINISH" && r.state !== "FAILED") || !Number.isSafeInteger(r.received) ||
        r.received <= (live.last_report_ms ?? 0) || r.received > Date.now() ||
        !sameJob(live, r.task, r.subtask)) return null;
    return { state: String(r.state), received: Number(r.received) };
  } catch {
    return null;
  }
}

/** Close an existing open row immediately. Only reconciliation may book its grams. */
export function closeObservedJob(
  prints: PrintJob[], printerId: number | undefined, live: LivePrinterState, stamp?: number | null,
): PrintJob[] {
  if (!printerId) return prints;
  const matches = prints.filter(p => {
    if (p.printer_id !== printerId || p.source === "manual") return false;
    const cloudId = id(p.cloud_task_id);
    if (cloudId) return [id(live.task_id), id(live.subtask_id)].includes(cloudId);
    return sameJob(live, p.reported_task_id, p.subtask_id);
  });
  const row = matches[0];
  if (matches.length !== 1 || !row || !["printing", "finalizing"].includes(row.status)) return prints;
  return prints.map(p => p !== row ? p : {
    ...p,
    status: "completed",
    completed_at: stamp ? new Date(stamp).toISOString().slice(0, 19).replace("T", " ") : p.completed_at,
    awaiting_cloud_usage: !p.grams_deducted && p.logged_grams == null && !p.slot_breakdown?.length,
  });
}
