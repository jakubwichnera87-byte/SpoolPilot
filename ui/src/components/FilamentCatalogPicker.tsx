import React, { useMemo, useState } from "react";
import { Palette, Search } from "lucide-react";
import type { CatalogColorEntry, SpoolTareEntry } from "../types/domain";
import { useAppStore } from "../store/useAppStore";

export interface CatalogSelectionResult {
  brand: string;
  material: string;
  subtype: string;
  color_name: string;
  rgba: string;
  density_g_cm3: number;
  core_weight?: number;
}

const DEFAULT_BRAND_TARE_G: Record<string, number> = {
  "bambu lab": 250,
  polymaker: 140,
  sunlu: 195,
  esun: 140,
  rosa3d: 165,
  fiberlogy: 240,
  prusament: 200,
  "spectrum filaments": 220,
  elegoo: 150,
  overture: 145,
  creality: 185,
  "devil design": 230,
  eryone: 150,
  anycubic: 170,
  "3djake": 190,
};

export function inferMaterialDensity(material: string, subtype: string): number {
  const full = `${material} ${subtype}`.toLowerCase();
  if (full.includes("matte")) return 1.32;
  if (full.includes("silk")) return 1.3;
  if (full.includes("pla-cf") || full.includes("pla cf")) return 1.22;
  if (full.includes("petg")) return 1.27;
  if (full.includes("asa")) return 1.07;
  if (full.includes("abs")) return 1.05;
  if (full.includes("tpu")) return 1.21;
  if (full.includes("paht") || full.includes("pa6") || full.includes("pa12") || full.includes("nylon")) return 1.18;
  if (full.includes("pc")) return 1.2;
  if (full.includes("pva")) return 1.23;
  return 1.24;
}

export function splitCatalogMaterialLine(rawLine: string): { material: string; subtype: string } {
  const s = String(rawLine || "").trim();
  if (!s) return { material: "PLA", subtype: "Basic" };
  const knownBases = ["PETG", "PET-G", "PLA", "ABS", "ASA", "TPU", "PA6", "PA12", "PAHT", "PA", "PC", "PVA", "Support", "HIPS", "PP"];
  const upper = s.toUpperCase();
  for (const base of knownBases) {
    if (upper === base) {
      return { material: base === "PET-G" ? "PETG" : base, subtype: "" };
    }
    if (upper.startsWith(base + " ") || upper.startsWith(base + "-") || upper.startsWith(base + "+")) {
      const rest = s.slice(base.length).replace(/^[\s-]+/, "").trim();
      return { material: base === "PET-G" ? "PETG" : base, subtype: rest };
    }
  }
  const parts = s.split(/\s+/);
  if (parts.length >= 2) {
    return { material: parts[0] || "PLA", subtype: parts.slice(1).join(" ") };
  }
  return { material: s, subtype: "" };
}

export function resolveDefaultTareForBrand(brand: string, tares: SpoolTareEntry[]): number | undefined {
  const low = String(brand || "").trim().toLowerCase();
  if (!low) return undefined;
  if (DEFAULT_BRAND_TARE_G[low] !== undefined) return DEFAULT_BRAND_TARE_G[low];
  const hit = tares.find((tr) => tr.name.toLowerCase().includes(low));
  return hit ? hit.core_weight : undefined;
}

interface FilamentCatalogPickerProps {
  colors: CatalogColorEntry[];
  tares?: SpoolTareEntry[];
  selectedColorName?: string;
  selectedHex?: string;
  onSelect: (res: CatalogSelectionResult) => void;
  compact?: boolean;
  expanded?: boolean;
}

export const FilamentCatalogPicker: React.FC<FilamentCatalogPickerProps> = ({
  colors,
  tares = [],
  selectedColorName,
  selectedHex,
  onSelect,

  expanded = false,
}) => {
  const t = useAppStore((s) => s.t);
  const [brandFilter, setBrandFilter] = useState<string>("");
  const [materialFilter, setMaterialFilter] = useState<string>("");
  const [query, setQuery] = useState<string>("");

  const brands = useMemo(() => {
    const set = new Set<string>();
    for (const c of colors) {
      if (c.manufacturer) set.add(c.manufacturer);
    }
    return Array.from(set).sort((a, b) => {
      if (a.toLowerCase() === "bambu lab") return -1;
      if (b.toLowerCase() === "bambu lab") return 1;
      return a.localeCompare(b);
    });
  }, [colors]);

  const materialsForBrand = useMemo(() => {
    const set = new Set<string>();
    for (const c of colors) {
      if (brandFilter && c.manufacturer !== brandFilter) continue;
      if (c.material) set.add(c.material);
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  }, [colors, brandFilter]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return colors.filter((c) => {
      if (brandFilter && c.manufacturer !== brandFilter) return false;
      if (materialFilter && c.material !== materialFilter) return false;
      if (q) {
        const hay = `${c.manufacturer} ${c.material} ${c.color_name} ${c.hex_color}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [colors, brandFilter, materialFilter, query]);



  if (colors.length === 0) return null;

  const normSelectedHex = String(selectedHex || "").replace(/^#/, "").slice(0, 6).toUpperCase();

  return (
    <div
      data-testid="filament-catalog-picker"
      className="rounded-xl p-3 bg-slate-50 dark:bg-cockpit-card/70 border border-slate-200 dark:border-cockpit-border space-y-2.5"
    >
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-bold flex items-center gap-1.5 text-slate-700 dark:text-slate-200">
          <Palette className="w-3.5 h-3.5 text-bambu-500" />
          {t("spools.catalog_title")}
        </span>
        <span className="font-mono text-[11px] text-slate-400">
          {filtered.length} / {colors.length} {t("spools.catalog_colors_count")}
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
        <select
          data-testid="catalog-brand-select"
          value={brandFilter}
          onChange={(e) => {
            setBrandFilter(e.target.value);
            setMaterialFilter("");
          }}
          className="px-2.5 py-1.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-300 dark:border-cockpit-border"
        >
          <option value="">{t("spools.catalog_all_brands")} ({brands.length})</option>
          {brands.map((b) => (
            <option key={b} value={b}>
              {b}
            </option>
          ))}
        </select>

        <select
          data-testid="catalog-material-select"
          value={materialFilter}
          onChange={(e) => setMaterialFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-300 dark:border-cockpit-border"
        >
          <option value="">{t("spools.catalog_all_materials")} ({materialsForBrand.length})</option>
          {materialsForBrand.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            data-testid="catalog-search-input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("spools.catalog_search")}
            className="w-full pl-8 pr-2.5 py-1.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-300 dark:border-cockpit-border"
          />
        </div>
      </div>

      <div className={expanded ? "swatch-directory" : "grid grid-cols-2 sm:grid-cols-3 gap-1.5 max-h-44 overflow-y-auto pr-1"}>
        {filtered.length === 0 && <p className="p-3 text-xs">{t("catalog.no_match")}</p>}
        {filtered.map((c, idx) => {
          const hx = c.hex_color.startsWith("#") ? c.hex_color : `#${c.hex_color}`;
          const hx6 = hx.replace(/^#/, "").slice(0, 6).toUpperCase();
          const isSelected =
            selectedColorName &&
            selectedColorName.toLowerCase() === c.color_name.toLowerCase() &&
            (!normSelectedHex || normSelectedHex === hx6);

          return (
            <button
              key={`${c.manufacturer}:${c.material}:${c.color_name}:${idx}`}
              type="button"
              data-testid="catalog-color-swatch"
              aria-pressed={!!isSelected}
              title={[c.manufacturer, c.material, c.color_name, hx].join(" · ")}
              onClick={() => {
                const { material, subtype } = splitCatalogMaterialLine(c.material);
                const density = inferMaterialDensity(material, subtype);
                const coreWeight = resolveDefaultTareForBrand(c.manufacturer, tares);
                onSelect({
                  brand: c.manufacturer,
                  material,
                  subtype,
                  color_name: c.color_name,
                  rgba: `${hx6}FF`,
                  density_g_cm3: density,
                  ...(coreWeight !== undefined ? { core_weight: coreWeight } : {}),
                });
              }}
              className={`flex items-center gap-2 p-1.5 rounded-lg border text-left transition-colors ${
                isSelected
                  ? "border-bambu-500 bg-bambu-500/15"
                  : "border-slate-200 dark:border-cockpit-border bg-white dark:bg-cockpit-panel hover:border-bambu-500/60"
              }`}
            >
              <span
                className="w-5 h-5 rounded-full border border-white/30 shrink-0 shadow-inner"
                style={{ backgroundColor: hx }}
              />
              <div className="min-w-0 leading-tight">
                <div className="text-[11px] font-semibold truncate">{c.color_name}</div>
                <div className="text-[10px] text-slate-400 truncate">
                  {c.manufacturer} • {c.material}
                </div>
                {expanded && <code>#{hx6}</code>}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
};
