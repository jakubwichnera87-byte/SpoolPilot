import builtin from "./builtinCatalog.json";
import type { CatalogColorEntry, SpoolTareEntry } from "../types/domain";

function merge<T>(defaults: T[], custom: T[], key: (entry: T) => string) {
  const values = new Map(defaults.map(row => [key(row), row]));
  for (const row of custom) values.set(key(row), row);
  return [...values.values()];
}

// A partial legacy snapshot must not hide newer presets or overwrite custom values.
export const completeColors = (colors: CatalogColorEntry[]) =>
  merge(builtin.colors, colors, c => [c.manufacturer, c.material, c.color_name].map(v => String(v).trim().toLowerCase()).join("\0"));
export const completeTares = (tares: SpoolTareEntry[]) =>
  merge(builtin.tares, tares, t => String(t.name).trim().toLowerCase());
