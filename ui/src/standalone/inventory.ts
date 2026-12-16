import type { ActivePrintFilament, AppSettings, SlotView, Spool } from "../types/domain";
import { netCentigrams } from "./printPlanning";
import { defaultDensityForMaterial } from "./accountingLocal";

export const stockFilters = ["any", "low", "mounted", "free", "drying", "due", "unused"] as const;
export const stockOrder = ["normal", "least", "most", "worth", "alphabetical"] as const;
export type StockFilter = {
  location?: string;
  status: typeof stockFilters[number];
  order: typeof stockOrder[number];
  material: string;
  minimum: string;
  unit?: "g" | "m";
  reserve?: string;
};
export const initialFilter: StockFilter = { status: "any", order: "normal", material: "", minimum: "" };

export function shelfNames(rows: Spool[]) {
  return [...new Set(rows.map(s => s.storage_location?.trim() || "").filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}

// A one metre cylinder of diameter d mm has volume πd²/4 cm³.
export function linearDensity(sp: Pick<Spool, "diameter_mm" | "density_g_cm3" | "material" | "subtype">) {
  const diameter = sp.diameter_mm ?? 1.75;
  const density = sp.density_g_cm3 ?? defaultDensityForMaterial(sp.material, sp.subtype);
  if (!Number.isFinite(diameter) || diameter < 1 || diameter > 3.5 ||
      !Number.isFinite(density) || density < 0.6 || density > 3) return null;
  return Math.PI * diameter ** 2 * density / 4;
}

function quantity(raw = "") {
  if (!raw.trim()) return 0;
  if (!/^\d+(?:[,.]\d{0,2})?$/.test(raw.trim())) return null;
  const n = Number(raw.trim().replace(",", "."));
  return n <= 50000 ? n : null;
}

/** Leave the reserve untouched, even when several copies fit the same roll. */
function capacity(grams: number, gramsPerMetre: number | null, amount: number, unit: "g" | "m", reserve: number) {
  const multiplier = unit === "m" ? gramsPerMetre : 1;
  if (multiplier === null) return null;
  const cost = Math.ceil(amount * multiplier * 100 - 1e-8);
  const net = Math.round(grams * 100);
  const spendable = net - Math.round(reserve * 100);
  if (cost <= 0 || !Number.isSafeInteger(cost) || !Number.isSafeInteger(spendable) || spendable < cost) return null;
  return { copies: Math.floor(spendable / cost), after: (net - cost) / 100, consumption: cost / 100 };
}

export function stockList(spools: Spool[], slots: SlotView[], active: ActivePrintFilament | null | undefined,
  settings: Pick<AppSettings, "low_spool_threshold_g" | "default_cost_per_kg">, filter: StockFilter) {
  const mounts = new Map<number, string[]>();
  for (const slot of slots) {
    const id = slot.spool_id ?? slot.spool?.id;
    if (id) mounts.set(id, [...(mounts.get(id) || []), slot.title]);
  }
  const minimum = quantity(filter.minimum);
  const reserve = quantity(filter.reserve);
  const valid = minimum !== null && reserve !== null;
  const rows = spools.map(sp => {
    const estimate = active?.spool_id === sp.id && active.has_usage_estimate !== false && !sp.archived
      ? active.now_remaining_g ?? active.spool_live_g ?? active.remaining_now_g : undefined;
    const projected = estimate != null && Number.isFinite(estimate);
    const left = projected ? Math.max(0, Math.floor(estimate * 100 + 1e-7)) / 100 : (netCentigrams(sp) ?? 0) / 100;
    const perMetre = linearDensity(sp);
    const metres = perMetre === null ? null : Math.floor(left / perMetre * 100) / 100;
    const fit = valid && minimum > 0 ? capacity(left, perMetre, minimum, filter.unit ?? "g", reserve) : null;
    const price = sp.cost_per_kg ?? settings.default_cost_per_kg;
    const value = Number.isFinite(price) && price >= 0 ? left * price / 1000 : null;
    const assigned = mounts.get(sp.id) || [];
    const other = sp.other_mount;
    const label = other ? (other.name || "#" + other.printer_id) + " · " + other.label : "";
    return { sp, left, projected, value, metres, fit, slots: label ? [...assigned, label] : assigned };
  }).filter(({ sp, left, slots, fit }) => {
    if (!valid || (minimum > 0 ? !fit : left < reserve)) return false;
    if (filter.material && sp.material.trim().toUpperCase() !== filter.material) return false;
    if (filter.location !== undefined && (sp.storage_location?.trim() || "") !== filter.location) return false;
    if (filter.status === "any") return true;
    if (sp.archived) return false;
    switch (filter.status) {
      case "low": return settings.low_spool_threshold_g > 0 && left <= settings.low_spool_threshold_g;
      case "mounted": return slots.length > 0;
      case "free": return !slots.length && sp.id !== active?.spool_id && !sp.dryer_active && left > 0;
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
    rows, valid, validAmount: minimum !== null, validReserve: reserve !== null, count: activeRows.length,
    grams: activeRows.reduce((n, r) => n + Math.round(100 * r.left), 0) / 100,
    worth: activeRows.reduce<number | null>((n, r) => n === null || r.value === null ? null : n + r.value, 0),
    projected: activeRows.some(r => r.projected),
  };
}
export type StockList = ReturnType<typeof stockList>;
