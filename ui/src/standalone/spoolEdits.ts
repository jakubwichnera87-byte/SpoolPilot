import type { Spool } from "../types/domain";

export const fieldLabels = {
  brand: "spools.brand", material: "spools.material", subtype: "spools.subtype",
  color_name: "spools.color_name", rgba: "spools.color_hex",
  label_weight: "spools.label_weight", core_weight: "spools.core_weight",
  cost_per_kg: "spools.cost_per_kg", dry_interval_days: "dry.interval",
  diameter_mm: "spools.diameter", density_g_cm3: "spools.density",
  flow_ratio: "spools.flow_ratio", pa_k: "spools.pa_k",
  notes: "shelf.notes", storage_location: "shelf.location", ean_barcode: "shelf.barcode",
} as const;
type Field = keyof typeof fieldLabels;
const fields = Object.keys(fieldLabels) as Field[];

export function spoolDraft(sp: Spool) {
  return { ...sp, diameter_mm: sp.diameter_mm ?? 1.75,
    dry_interval_days: sp.dry_interval_days ?? sp.drying?.custom_interval_days ?? null };
}

export function changedFields(original: Spool, draft: Partial<Spool>) {
  return fields.filter(key => (original[key] ?? null) !== (draft[key] ?? null));
}

/** Send a sparse PATCH. The original form may be hours older than the server's weights or notes. */
export function selectEdits(original: Spool, draft: Partial<Spool>, payload: Partial<Spool>) {
  const keys = changedFields(original, draft);
  const changes: Partial<Spool> & { clear_custom_dry_interval?: boolean } =
    Object.fromEntries(keys.map(key => [key, payload[key]]));
  if (keys.includes("dry_interval_days") && draft.dry_interval_days == null) {
    changes.clear_custom_dry_interval = true;
  }
  const expected = Object.fromEntries(keys.map(key => [key, original[key] ?? null]));
  return { changes, expected: { ...expected, archived: Boolean(original.archived) } };
}

export function rebaseDraft(original: Spool, draft: Partial<Spool>, latest: Spool) {
  const entries = changedFields(original, draft).map(key => [key, draft[key]]);
  return { ...latest, ...Object.fromEntries(entries) };
}
