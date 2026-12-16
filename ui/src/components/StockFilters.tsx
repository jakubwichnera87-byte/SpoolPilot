import { useState } from "react";
import { CsvDownload } from "./CsvDownload";
import { SpoolLabels } from "./SpoolLabels";
import { Scale, SlidersHorizontal, RotateCcw } from "lucide-react";
import { WeighSeries } from "./WeighSeries";
import { canWeigh } from "../standalone/weighSeries";
import type { Spool } from "../types/domain";
import { useAppStore } from "../store/useAppStore";
import { initialFilter, stockFilters, stockOrder, type StockFilter, type StockList } from "../standalone/inventory";

const control = "mt-1 w-full min-w-0 px-2 py-2 rounded-lg text-xs bg-white dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border";

export function StockFilters({ filter, change, list, materials, locations }: {
  locations: string[];
  filter: StockFilter; change: (next: StockFilter) => void; list: StockList; materials: string[];
}) {
  const t = useAppStore(s => s.t);
  const lang = useAppStore(s => s.settings.language);
  const threshold = useAppStore(s => s.settings.low_spool_threshold_g);
  const slots = useAppStore(s => s.slots);
  const active = useAppStore(s => s.live.active_print_filament?.spool_id);
  const [series, setSeries] = useState<Spool[] | null>(null);
  const available = list.rows.filter(r => canWeigh(r.sp, slots, active));
  const [open, setOpen] = useState(false);
  const enabled = filter.status !== "any" || !!filter.minimum || !!filter.reserve || filter.unit === "m" ||
    !!filter.material || filter.order !== "normal" || filter.location !== undefined;
  const fmt = (n: number) => n.toLocaleString(lang, { maximumFractionDigits: 2 });
  return <section className="space-y-3 rounded-xl p-3 border border-slate-200 dark:border-cockpit-border bg-white dark:bg-cockpit-panel text-xs">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <dl className="flex flex-wrap items-center gap-x-4 gap-y-2" data-testid="stock-summary">
        {([[t("inv.active"), list.count], [t("inv.total"), (list.projected ? "≈ " : "") + fmt(list.grams) + " g"],
           [t("inv.value"), list.worth === null ? "—" :
             list.worth.toLocaleString(lang, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " PLN"]] as const).map(([label, amount]) =>
          <div key={label}>
            <dt className="text-slate-600 dark:text-slate-400">{label}</dt>
            <dd className="font-bold text-sm tabular-nums">{amount}</dd>
          </div>)}
      </dl>
      <div className="flex flex-wrap items-center gap-1">
        <button data-testid="inv-options" type="button" onClick={() => setOpen(!open)} aria-expanded={open}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-300 dark:border-cockpit-border font-semibold">
          <SlidersHorizontal size={14} />{t("inv.filters")}{enabled && <span className="w-2 h-2 rounded-full bg-bambu-500" />}
        </button>
        {enabled && <button type="button" className="inline-flex items-center gap-1.5 px-2 py-2 font-semibold"
          data-testid="inv-reset" onClick={() => change(initialFilter)}><RotateCcw size={13} />{t("inv.reset")}</button>}
        <CsvDownload data={{ kind: "inventory", rows: list.rows }} />
        <SpoolLabels spools={list.rows.map(row => row.sp)} />
        {available.length > 1 && <button type="button" className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-300 dark:border-cockpit-border font-semibold"
          data-testid="series-start" onClick={() => setSeries(available.map(r => r.sp))}>
          <Scale size={14} />{t("series.title")} ({available.length})
        </button>}
      </div>
    </div>
    {open && <div className="grid gap-2 grid-cols-2 md:grid-cols-4">
      <label className="min-w-0">{t("inv.material")}
        <select className={control} data-testid="inv-material" value={filter.material}
          onChange={e => change({ ...filter, material: e.target.value })}>
          <option value="">{t("inv.any")}</option>
          {materials.map(name => <option key={name}>{name}</option>)}
        </select>
      </label>
      <label className="min-w-0">{t("inv.status")}
        <select className={control} data-testid="inv-status" value={filter.status}
          onChange={e => change({ ...filter, status: e.target.value as StockFilter["status"] })}>
          {stockFilters.map(id => <option key={id} value={id} disabled={id === "low" && threshold <= 0}>
            {t(`inv.${id}`)}{id === "low" && threshold > 0 ? " ≤ " + fmt(threshold) + " g" : ""}
          </option>)}
        </select>
      </label>
      <div className="min-w-0">
        <label htmlFor="roll-minimum">{t("inv.job")}</label>
        <div className="flex items-center gap-1">
          <input id="roll-minimum" className={control} data-testid="inv-min" inputMode="decimal" placeholder="0"
            aria-invalid={!list.validAmount} value={filter.minimum}
            onChange={e => change({ ...filter, minimum: e.target.value })} />
          <select aria-label={t("inv.unit")} className={control + " max-w-[3.5rem]"} data-testid="inv-unit"
            value={filter.unit ?? "g"} onChange={e => change({ ...filter, unit: e.target.value === "m" ? "m" : "g" })}>
            <option value="g">g</option><option value="m">m</option>
          </select>
        </div>
      </div>
      <label className="min-w-0">{t("inv.reserve")}
        <input className={control} data-testid="inv-reserve" inputMode="decimal" placeholder="0"
          aria-invalid={!list.validReserve} value={filter.reserve ?? ""}
          onChange={e => change({ ...filter, reserve: e.target.value })} />
      </label>
      <label className="min-w-0">{t("inv.sort")}
        <select className={control} data-testid="inv-order" value={filter.order}
          onChange={e => change({ ...filter, order: e.target.value as StockFilter["order"] })}>
          {stockOrder.map(id => <option key={id} value={id}>{t(`inv.${id}`)}</option>)}
        </select>
      </label>
      {(locations.length > 0 || filter.location !== undefined) && <label className="min-w-0 col-span-2">{t("shelf.location")}
        <select className={control} data-testid="inv-location" value={filter.location === undefined ? "" : ":" + filter.location}
          onChange={e => change({ ...filter, location: e.target.value ? e.target.value.slice(1) : undefined })}>
          <option value="">{t("inv.any")}</option>
          <option value=":">{t("shelf.empty")}</option>
          {locations.map(name => <option key={name} value={":" + name}>{name}</option>)}
          {filter.location && !locations.includes(filter.location) && <option value={":" + filter.location}>{filter.location}</option>}
        </select>
      </label>}
      <div className="col-span-full leading-relaxed text-slate-600 dark:text-slate-400">{t("inv.hint")}</div>
      <p className="col-span-full leading-relaxed text-slate-600 dark:text-slate-400">{t("inv.lengthHint")}</p>
    </div>}
    {!list.valid && <p role="alert" className="text-red-600 dark:text-red-300">{t("inv.amountError")}</p>}
    {series && <WeighSeries items={series} close={() => setSeries(null)} />}
  </section>;
}
