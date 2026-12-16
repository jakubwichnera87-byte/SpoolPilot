import type { SlotView, Spool } from "../types/domain";
import { estimatedGross, round2, roundDecimal } from "./accountingLocal";

export function weightSnapshot(spool: Spool) {
  return { expected_weight_used: spool.weight_used, expected_label_weight: spool.label_weight,
    expected_core_weight: spool.core_weight ?? 250 };
}

export function fullRollTare(label: number, gross: number) {
  if (!Number.isFinite(label) || !Number.isFinite(gross) || label < 50 || gross < label || gross > 50000) return null;
  const tare = roundDecimal(gross - label, 1);
  return tare <= 1000 ? tare : null;
}

export function canWeigh(sp: Spool, slots: SlotView[], active?: number | null) {
  return !sp.archived && !sp.other_mount && !sp.dryer_active && sp.id !== active &&
    !slots.some(sl => (sl.spool_id ?? sl.spool?.id) === sp.id);
}

export function weighPreview(sp: Spool, raw: string) {
  const clean = raw.trim().replace(",", ".");
  if (!/^\d+(?:\.\d{1,2})?$/.test(clean)) return null;
  const gross = Number(clean);
  const tare = sp.core_weight ?? 250;
  if (gross > 50000 || gross < tare || !Number.isFinite(tare)) return null;
  const net = round2(gross - tare);
  const change = round2(gross - estimatedGross(sp));
  const review = net > sp.label_weight || Math.abs(change) >= Math.max(20, sp.label_weight * 0.1);
  return { gross, net, change, review };
}

export function unchangedWeight(before: Spool, current: Spool) {
  return before.id === current.id && before.core_weight === current.core_weight && before.label_weight === current.label_weight &&
    before.weight_used === current.weight_used && before.last_weighed_at === current.last_weighed_at;
}
