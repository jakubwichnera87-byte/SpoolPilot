import type { AppSettings, ShoppingItem, Spool } from "../types/domain";

export type MaterialLimits = Record<string, number>;

export function splitOrder(withSpool: number, refills: number) {
  const qty = withSpool + refills;
  if (!Number.isInteger(withSpool) || !Number.isInteger(refills) || withSpool < 0 ||
      refills < 0 || qty < 1 || qty > 99) return null;
  return { qty, spool_qty: withSpool, refill_qty: refills, is_refill: qty === refills };
}

export function orderParts(item: ShoppingItem) {
  const qty = item.qty ?? item.quantity ?? 1;
  const refills = item.refill_qty ?? (item.is_refill ? qty : 0);
  return { qty, refills, spools: qty - refills };
}

export function delivery(item: ShoppingItem, received: { spools: number; refills: number } = orderParts(item)) {
  const { qty, spools, refills } = orderParts(item);
  const take = splitOrder(received.spools, received.refills);
  if (!take || take.spool_qty > spools || take.refill_qty > refills) return null;
  const rest = splitOrder(spools - take.spool_qty, refills - take.refill_qty);
  const request = { expected_qty: qty, expected_refill_qty: refills, count: take.qty, refill_count: take.refill_qty };
  return { take, rest, request };
}

export function validateLimits(value: unknown): MaterialLimits {
  if (!value || Array.isArray(value) || typeof value !== "object" || Object.keys(value).length > 128) {
    throw new Error("Invalid material limits");
  }
  const normalized: MaterialLimits = {};
  for (const [raw, n] of Object.entries(value)) {
    const key = raw.trim().toUpperCase();
    if (!key || key.length > 60 || /\p{C}/u.test(key) || Object.prototype.hasOwnProperty.call(normalized, key) ||
      !Number.isSafeInteger(n) || n < 0 || n > 50000) throw new Error("Invalid material limit");
    normalized[key] = n;
  }
  return normalized;
}

function code(item: ShoppingItem | Spool) {
  return (item.rgba || item.hex || "00AE42").replace(/^#/, "").slice(0, 6).toUpperCase();
}

export function stockKey(item: ShoppingItem | Spool) {
  return JSON.stringify([item.brand || "Bambu Lab", item.material, item.subtype, item.color_name || "#" + code(item)]
    .map(part => String(part || "").trim().toUpperCase()));
}

export function defaultReserve(low: number) {
  return low > 0 ? Math.max(low, 250) : 0;
}

type Group = { key: string; spool: Spool; grams: number; limit: number; count: number };

export function restockSuggestions(spools: Spool[], items: ShoppingItem[],
  settings: Pick<AppSettings, "material_reserves_g" | "low_spool_threshold_g">) {
  const limits = settings.material_reserves_g || {};
  const fallback = defaultReserve(settings.low_spool_threshold_g);
  const onList = new Set(items.filter(item => !item.bought).map(stockKey));
  const groups = new Map<string, Group>();
  for (const spool of spools) {
    if (spool.archived) continue;
    const key = stockKey(spool);
    if (onList.has(key)) continue;
    const limit = limits[spool.material.trim().toUpperCase()] ?? fallback;
    if (limit <= 0) continue;
    const group = groups.get(key) || { key, spool, grams: 0, limit, count: 0 };
    // Server snapshots round remaining_g to 0.1 g for display. Keep centigrams when summing rolls.
    const net = spool.label_weight - spool.weight_used;
    group.grams += Math.round(Math.max(0, Number.isFinite(net) ? net : spool.remaining_g) * 100);
    group.count++;
    groups.set(key, group);
  }
  return [...groups.values()].map(g => ({ ...g, grams: g.grams / 100 }))
    .filter(g => g.grams <= g.limit)
    .sort((a, b) => a.grams - b.grams || a.key.localeCompare(b.key));
}

export function orderFromSpool(spool: Spool) {
  const color = code(spool);
  return {
    brand: spool.brand || "Bambu Lab", material: spool.material, subtype: spool.subtype || "",
    color_name: spool.color_name || "#" + color, rgba: color + "FF", quantity: 1,
    is_refill: Boolean(spool.is_refill), label_weight: spool.label_weight,
    source_spool_id: spool.id, only_if_missing: true,
  };
}
