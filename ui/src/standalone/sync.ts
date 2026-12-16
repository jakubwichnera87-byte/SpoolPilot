import type { PendingMobileOp } from "../types/domain";
import type { I18nKey } from "../i18n";

// A legacy server silently ignores new fields inside known operations. In particular,
// partial deliveries would lose their requested split and slot transfers their owner check.
const changedOperations = new Set([
  "shop_add", "shop_del", "shop_to_stock", "slot", "dry_snooze", "spool_weigh", "spool_tare",
  "print_manual", "print_note", "print_fav", "maint_add", "maint_patch", "maint_done",
]);
const changedFields = [
  "expected_owner_id", "expected_weight_used", "storage_location", "dry_interval_days",
  "material_reserves_g", "print_op_id", "shop_op_id", "refill_count", "only_if_missing",
];
function hasNewFields(body: unknown) {
  return !!body && typeof body === "object" && changedFields.some(key => Object.prototype.hasOwnProperty.call(body, key));
}

export function needsCurrentHost(path: string, body: unknown) {
  if (path === "/api/mobile/sync-ops" && body && typeof body === "object" && "ops" in body && Array.isArray(body.ops)) {
    return body.ops.some(op => changedOperations.has(op.kind) || hasNewFields(op) ||
      hasNewFields(op.spool_data) || hasNewFields(op.settings_data));
  }
  return path.startsWith("/api/shopping-list") || path.startsWith("/api/maintenance") ||
    path === "/api/prints/manual" || path.endsWith("/calibrate-tare") || hasNewFields(body);
}

export interface SyncReceipt {
  at: number;
  applied: number;
  duplicate: number;
  stale: number;
  rejected: number;
  retry: number;
  waiting: number;
}

export interface SyncAck {
  ok?: boolean;
  applied: number;
  skipped_duplicates?: number;
  skipped_stale?: number;
  rejected_op_ids?: string[];
  failed_op_ids?: string[];
  unapplied_op_ids?: string[];
  id_map?: Record<string, number>;
}

/** Never delete an operation unless the entire reply accounts for the submitted batch. */
export function verifySyncReply(res: SyncAck, sent: PendingMobileOp[]) {
  const submitted = new Set(sent.map(op => op.id));
  const invalid = () => { throw new Error("INVALID_SYNC_ACK"); };
  if (!res || (res.ok !== undefined && res.ok !== true) || submitted.size !== sent.length ||
      sent.some(op => !op.id || typeof op.id !== "string")) invalid();
  const counts = [res.applied, res.skipped_duplicates ?? 0, res.skipped_stale ?? 0];
  if (counts.some(n => !Number.isSafeInteger(n) || n < 0)) invalid();
  const seen = new Set<string>();
  for (const ids of [res.failed_op_ids, res.unapplied_op_ids, res.rejected_op_ids]) {
    if (ids === undefined) continue;
    if (!Array.isArray(ids)) invalid();
    for (const id of ids) {
      if (!submitted.has(id) || seen.has(id)) invalid();
      seen.add(id);
    }
  }
  if (counts.reduce((sum, n) => sum + n, 0) + seen.size !== sent.length) invalid();
  if (res.id_map !== undefined && (!res.id_map || Array.isArray(res.id_map) ||
      typeof res.id_map !== "object" || Object.values(res.id_map).some(n => !Number.isSafeInteger(n) || n <= 0))) invalid();
  const receipt: SyncReceipt = {
    at: Date.now(), applied: res.applied, duplicate: res.skipped_duplicates ?? 0,
    stale: res.skipped_stale ?? 0, rejected: res.rejected_op_ids?.length ?? 0,
    retry: res.failed_op_ids?.length ?? 0, waiting: res.unapplied_op_ids?.length ?? 0,
  };
  return { receipt, retryIds: new Set([...(res.failed_op_ids || []), ...(res.unapplied_op_ids || [])]) };
}

// A malformed queue must never be treated as an empty queue. Older backups can contain
// rows without receipts. Keep them visible for review, but do not upload them blindly.
export function parseQueue(raw: string | null): PendingMobileOp[] {
  if (raw === null) return [];
  const rows: unknown = JSON.parse(raw);
  if (!Array.isArray(rows)) throw new Error("INVALID_OFFLINE_QUEUE");
  const seen = new Set<string>();
  for (const row of rows) {
    if (!row || typeof row.kind !== "string" || !row.kind.trim() ||
      (row.payload !== undefined && (!row.payload || typeof row.payload !== "object" || Array.isArray(row.payload))) ||
      (row.id !== undefined && (typeof row.id !== "string" || !row.id.trim() || seen.has(row.id)))) {
      throw new Error("INVALID_OFFLINE_QUEUE");
    }
    if (row.id) seen.add(row.id);
  }
  return rows;
}

const labels = new Map<string, I18nKey>([
  ["spool_tare", "spools.calibrate_tare_btn"],
  ["spool_create", "sync.newSpool"], ["spool_update", "sync.editSpool"], ["spool_weigh", "sync.weigh"],
  ["spool_finish", "sync.finish"], ["spool_restore", "sync.reactivate"], ["spool_delete", "sync.deleteSpool"],
  ["slot", "sync.slot"], ["dryer_start", "sync.dryerStart"], ["dryer_stop", "sync.dryerStop"],
  ["maint_add", "hist.service_add"], ["maint_patch", "service.edit"],
  ["dry", "sync.dry"], ["dry_snooze", "sync.snooze"], ["maint_done", "sync.maintenance"],
  ["history_link", "sync.link"], ["cloud_task_spool_map", "sync.link"], ["print_del", "sync.deletePrint"],
  ["print_manual", "sync.newPrint"], ["shop_add", "sync.shopAdd"], ["shop_del", "sync.shopDelete"],
  ["print_fav", "sync.favorite"],
  ["print_note", "printNotes.add"],
  ["shop_to_stock", "sync.purchase"], ["repair_accounting", "sync.accounting"], ["printer_save", "sync.printer"],
  ["settings_patch", "sync.settings"],
]);

// Deliberately omit payloads (including printer access codes), raw error details and pairing keys.
export function queueRows(ops: PendingMobileOp[]) {
  return ops.map(({ id, ts, kind }) => ({ id, ts: Date.parse(ts), label: labels.get(kind) ?? "sync.other" as I18nKey }));
}

export function appendNote(notes: string | undefined, text: string) {
  const old = notes ?? "";
  const note = text.trim();
  if (!note || note.length > 4000) throw new Error("Invalid note");
  return old + (old && !old.endsWith("\n") ? "\n" : "") + note;
}
