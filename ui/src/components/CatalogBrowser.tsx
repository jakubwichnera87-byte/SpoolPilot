import { useState } from "react";
import { Plus, Scale } from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import type { CatalogColorEntry, SpoolTareEntry } from "../types/domain";
import { FilamentCatalogPicker, type CatalogSelectionResult } from "./FilamentCatalogPicker";
import { Reel } from "./Reel";

interface Props {
  colors: CatalogColorEntry[];
  tares: SpoolTareEntry[];
  onAdd: (selection: CatalogSelectionResult) => void;
}

export function CatalogBrowser({ colors, tares, onAdd }: Props) {
  const t = useAppStore(s => s.t);
  const [weigh, setWeigh] = useState(false);
  const [picked, setPicked] = useState<CatalogSelectionResult>();
  const [tareName, setTareName] = useState("");
  const [gross, setGross] = useState("");
  const [search, setSearch] = useState("");
  const tare = tares.find(row => row.name === tareName);
  const net = tare && gross.trim() && Number.isFinite(Number(gross))
    ? Math.round((Number(gross) - tare.core_weight) * 10) / 10 : null;
  const matches = tares.filter(row => row.name.toLowerCase().includes(search.trim().toLowerCase()));
  const hex = picked ? "#" + picked.rgba.slice(0, 6) : "#17b798";

  return <section className="catalog" data-testid="catalog-browser">
    <div className="catalog-modes">
      <button aria-pressed={!weigh} onClick={() => setWeigh(false)}>{t("catalog.colors")} <b>{colors.length}</b></button>
      <button data-testid="catalog-tares" aria-pressed={weigh} onClick={() => setWeigh(true)}>{t("catalog.tares")} <b>{tares.length}</b></button>
    </div>
    {!weigh ? <div className="catalog-layout">
      <div className="catalog-preview">
        <Reel color={hex} />
        <div>
          <h3>{picked?.color_name || t("catalog.choose")}</h3>
          {picked && <>
            <p>{picked.brand} · {picked.material} {picked.subtype}</p>
            <p><code>{hex}</code> · {picked.density_g_cm3} g/cm³</p>
            <button data-testid="catalog-add" onClick={() => onAdd(picked)}>
              <Plus size={16} />{t("spools.add_spool")}
            </button>
          </>}
        </div>
      </div>
      <FilamentCatalogPicker expanded colors={colors} tares={tares}
        selectedColorName={picked?.color_name} selectedHex={picked?.rgba} onSelect={setPicked} />
    </div> : <div className="catalog-layout">
      <div className="catalog-preview calc">
        <h3><Scale size={19} /> {t("catalog.calc")}</h3>
        <p>{t("catalog.calc_hint")}</p>
        <label>{t("catalog.gross")}
          <input type="number" step="0.1" min="0" inputMode="decimal" value={gross}
            placeholder="0" data-testid="tare-gross" onChange={event => setGross(event.target.value)} />
        </label>
        {tare && <p>{tare.name} · {tare.core_weight} g</p>}
        <div className="calc-total">{t("catalog.net")}
          <output data-testid="tare-net">{net == null ? "—" : net < 0 ? t("catalog.below") : net + " g"}</output>
        </div>
      </div>
      <div className="tare-directory">
        <input type="search" value={search} placeholder={t("catalog.find")}
          aria-label={t("catalog.find")} onChange={event => setSearch(event.target.value)} />
        {matches.map(row => <button key={row.name} data-testid="catalog-tare-row"
          aria-pressed={row.name === tareName} onClick={() => setTareName(row.name)}>
          {row.name}<b>{row.core_weight} g</b>
        </button>)}
        {!matches.length && <p>{t("catalog.no_match")}</p>}
      </div>
    </div>}
  </section>;
}
