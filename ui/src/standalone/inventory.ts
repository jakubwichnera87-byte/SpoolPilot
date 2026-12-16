import type { ActivePrintFilament, AppSettings, SlotView, Spool } from "../types/domain";
import { netCentigrams } from "./printPlanning";

export const stockFilters = ["any", "low", "mounted", "free", "drying", "due", "unused"] as const;
export const stockOrder = ["normal", "least", "most", "worth", "alphabetical"] as const;
export type StockFilter = {
  location?: string;
  status: typeof stockFilters[number];
  order: typeof stockOrder[number];
  material: string;
  minimum: string;
};
export const initialFilter: StockFilter = { status: "any", order: "normal", material: "", minimum: "" };

export function shelfNames(rows: Spool[]) {
  return [...new Set(rows.map(s => s.storage_location?.trim() || "").filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}

export function stockList(spools: Spool[], slots: SlotView[], active: ActivePrintFilament | null | undefined,
  settings: Pick<AppSettings, "low_spool_threshold_g" | "default_cost_per_kg">, filter: StockFilter) {
  const mounts = new Map<number, string[]>();
  for (const slot of slots) {
    const id = slot.spool_id ?? slot.spool?.id;
    if (id) mounts.set(id, [...(mounts.get(id) || []), slot.title]);
  }
  const minimum = Number(filter.minimum.replace(",", "."));
  const valid = (!filter.minimum || /^\d+(?:[,.]\d{0,2})?$/.test(filter.minimum)) && minimum <= 50000;
  const rows = spools.map(sp => {
    const estimate = active?.spool_id === sp.id && active.has_usage_estimate !== false && !sp.archived
      ? active.now_remaining_g ?? active.spool_live_g ?? active.remaining_now_g : undefined;
    const projected = estimate != null && Number.isFinite(estimate);
    const left = projected ? Math.max(0, Math.round(estimate * 100)) / 100 : (netCentigrams(sp) ?? 0) / 100;
    const price = sp.cost_per_kg ?? settings.default_cost_per_kg;
    const value = Number.isFinite(price) && price >= 0 ? left * price / 1000 : null;
    const assigned = mounts.get(sp.id) || [];
    const other = sp.other_mount;
    const label = other ? (other.name || "#" + other.printer_id) + " · " + other.label : "";
    return { sp, left, projected, value, slots: label ? [...assigned, label] : assigned };
  }).filter(({ sp, left, slots }) => {
    if (!valid || left < minimum || (filter.material && sp.material.trim().toUpperCase() !== filter.material)) return false;
    if (filter.location !== undefined && (sp.storage_location?.trim() || "") !== filter.location) return false;
    if (filter.status === "any") return true;
    if (sp.archived) return false;
    switch (filter.status) {
      case "low": return settings.low_spool_threshold_g > 0 && left <= settings.low_spool_threshold_g;
      case "mounted": return slots.length > 0;
      case "free": return !slots.length && !sp.dryer_active && left > 0;
      case "drying": return !!sp.dryer_active;
      case "due": return !sp.dryer_active && ["due", "overdue"].includes(sp.drying_status?.level || "");
      case "unused": return sp.weight_used === 0;
    }
  });
  if (filter.order !== "normal") rows.sort((a, b) => {
    switch (filter.order) {
      case "least": return a.left - b.left;
      case "most": return b.left - a.left;
      case "worth": return (b.value ?? -1) - (a.value ?? -1);
      case "alphabetical": return (a.sp.color_name || "").localeCompare(b.sp.color_name || "");
      default: return 0;
    }
  });
  const activeRows = rows.filter(r => !r.sp.archived);
  return {
    rows, valid, count: activeRows.length,
    grams: activeRows.reduce((n, r) => n + Math.round(100 * r.left), 0) / 100,
    worth: activeRows.reduce<number | null>((n, r) => n === null || r.value === null ? null : n + r.value, 0),
    projected: activeRows.some(r => r.projected),
  };
}
export type StockList = ReturnType<typeof stockList>;
