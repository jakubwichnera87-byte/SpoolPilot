import type { PersistedSnapshot } from "../store/storeHelpers";
import type { BackupCounts, MaterialChange, Spool } from "../types/domain";
import { splitAndDedupeSpools } from "../store/storeHelpers";
import { validateLimits } from "./restock";

function object(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

export function readBackup(raw: string): PersistedSnapshot {
  const bundle: unknown = JSON.parse(raw.replace(/^\uFEFF/, ""));
  if (!object(bundle) || !["spools", "archived_spools", "prints"].some(k => Array.isArray(bundle[k]))) {
    throw new Error("Missing inventory or history");
  }
  for (const key of ["spools", "archived_spools", "archivedSpools", "prints", "slots", "maintenance_items",
    "maintenance", "maintenance_logs", "shopping_items", "shoppingItems", "drying_logs", "dryingLogs", "printers_list", "printers"]) {
    if (!(key in bundle)) continue;
    const rows = bundle[key];
    if (!Array.isArray(rows) || rows.some(r => !object(r) || !Object.keys(r).length)) throw new Error(key);
  }
  for (const key of ["settings", "printer_config", "printer", "cloud", "dashboard"]) {
    if (bundle[key] != null && !object(bundle[key])) throw new Error(key);
  }
  return bundle as PersistedSnapshot;
}

function checkSpool(sp: Spool) {
  if (!Number.isSafeInteger(sp.id) || !sp.id || typeof sp.material !== "string" || !sp.material.trim() ||
      !Number.isFinite(sp.label_weight) || sp.label_weight <= 0 ||
      !Number.isFinite(sp.weight_used) || sp.weight_used < 0 ||
      (sp.core_weight != null && (!Number.isFinite(sp.core_weight) || sp.core_weight < 0)) ||
      [sp.brand, sp.rgba, sp.color_name, sp.subtype, sp.storage_location, sp.ean_barcode].some(s => s != null && typeof s !== "string") ||
      (sp.dryer_active && typeof sp.dryer_active.started_at !== "string")) {
    throw new Error("Invalid spool");
  }
}

/** Accept both PC's mirrored archive and Android's separate active and archived arrays. */
export function phoneBackup(bundle: PersistedSnapshot): PersistedSnapshot {
  if (bundle.settings?.material_reserves_g !== undefined) {
    bundle = { ...bundle, settings: { ...bundle.settings, material_reserves_g: validateLimits(bundle.settings.material_reserves_g) } };
  }
  const rows = new Map<number, Spool>();
  const archived = new Set<number>();
  for (const sp of bundle.spools ?? []) {
    checkSpool(sp);
    if (rows.has(sp.id)) throw new Error("Duplicate spool");
    rows.set(sp.id, sp);
  }
  for (const sp of bundle.archived_spools ?? bundle.archivedSpools ?? []) {
    checkSpool(sp);
    const copy = rows.get(sp.id);
    if (archived.has(sp.id) || (copy && (!copy.archived || JSON.stringify(copy) !== JSON.stringify(sp)))) {
      throw new Error("Conflicting archive");
    }
    archived.add(sp.id);
    rows.set(sp.id, { ...sp, archived: true });
  }
  const ids = new Set<number>();
  for (const print of bundle.prints ?? []) {
    if (!Number.isSafeInteger(print.id) || ids.has(print.id) || typeof print.title !== "string" ||
        (print.slot_breakdown != null && (!Array.isArray(print.slot_breakdown) ||
          print.slot_breakdown.some(row => !object(row))))) throw new Error("Invalid print");
    ids.add(print.id);
  }
  for (const log of bundle.maintenance_logs ?? []) {
    if (!Number.isSafeInteger(log.id) || !Number.isSafeInteger(log.maintenance_item_id) ||
      typeof log.item_name !== "string" || typeof log.performed_at !== "string" ||
      (log.notes != null && typeof log.notes !== "string") ||
      !Number.isFinite(log.hours_at_maintenance) || log.hours_at_maintenance < 0) throw new Error("Invalid service log");
  }
  const inventory = bundle.spools || bundle.archived_spools || bundle.archivedSpools;
  const list = [...rows.values()].map(sp => ({
    ...sp, other_mount: undefined, remaining_g: Math.max(0, Number((sp.label_weight - sp.weight_used).toFixed(2))),
  }));
  const split = splitAndDedupeSpools(list);
  // An unconfigured PC exports a sample printer solely for its dashboard.
  const placeholder = bundle.has_configured_printer === false && !bundle.printers_list?.length;
  const printer = placeholder ? undefined :
    bundle.printer_config ?? (bundle.printer?.serial_number ? bundle.printer : undefined);
  // A file must never install a pairing key, redirect the client or replay live printer telemetry.
  return {
    ...(inventory ? { spools: split.active, archived_spools: split.archived } : {}),
    slots: bundle.slots?.map(slot => {
      const id = slot.spool_id ?? slot.spool?.id ?? null;
      if (id != null && inventory && !rows.has(id)) throw new Error("Unknown spool");
      return { ...slot, spool: null, spool_id: id };
    }) ?? (inventory ? [] : undefined),
    prints: bundle.prints,
    maintenance_items: bundle.maintenance_items ?? bundle.maintenance,
    maintenance_logs: bundle.maintenance_logs ?? (bundle.maintenance_items || bundle.maintenance ? [] : undefined),
    shopping_items: bundle.shopping_items ?? bundle.shoppingItems,
    drying_logs: bundle.drying_logs ?? bundle.dryingLogs,
    settings: bundle.settings,
    printer_config: printer,
    printers_list: placeholder ? undefined : bundle.printers_list ?? (printer ? [printer] : undefined),
    cloud: bundle.cloud,
    deleted_cloud_task_ids: bundle.deleted_cloud_task_ids,
    active_print_filament: null,
  };
}

export function phoneCounts(state: PersistedSnapshot): BackupCounts {
  const active = state.spools ?? [];
  return {
    active: active.length,
    archived: state.archived_spools?.length ?? 0,
    remaining_g: Number(active.reduce((sum, sp) => sum + Math.max(0, sp.label_weight - sp.weight_used), 0).toFixed(2)),
    prints: state.prints?.length ?? 0,
    shopping_list: state.shopping_items?.length ?? 0,
    spool_drying_logs: state.drying_logs?.length ?? 0,
    maintenance_items: state.maintenance_items?.length ?? 0,
    maintenance_logs: state.maintenance_logs?.length ?? 0,
    favorites: state.prints?.filter(p => p.is_favorite).length ?? 0,
    printers: state.printers_list?.length ?? 0,
  };
}

function materialTotals(rows: Spool[] = []) {
  const stock = new Map<string, { count: number; grams: number }>();
  for (const row of rows) {
    if (row.archived) continue;
    const material = row.material?.trim().toUpperCase() || "—";
    const amount = stock.get(material) ?? { count: 0, grams: 0 };
    amount.count++;
    amount.grams += Math.max(0, row.label_weight - row.weight_used);
    stock.set(material, amount);
  }
  return stock;
}

export function phonePreview(current: PersistedSnapshot, next: PersistedSnapshot) {
  const merged = { ...current };
  for (const [k, value] of Object.entries(next)) {
    if (value !== undefined) Object.assign(merged, { [k]: value });
  }
  const before = materialTotals(current.spools), after = materialTotals(merged.spools);
  const materials: MaterialChange[] = [];
  for (const material of [...new Set([...before.keys(), ...after.keys()])].sort()) {
    const start = before.get(material), end = after.get(material);
    const from = Number(start?.grams.toFixed(2) ?? 0), to = Number(end?.grams.toFixed(2) ?? 0);
    if (start?.count === end?.count && from === to) continue;
    materials.push({ material, from_count: start?.count ?? 0, from_g: from, to_count: end?.count ?? 0, to_g: to });
  }
  return { before: phoneCounts(current), after: phoneCounts(merged), materials };
}
