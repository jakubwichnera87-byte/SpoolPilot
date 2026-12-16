import { CalendarRange, ChevronDown } from "lucide-react";
import { useMemo, useState } from "react";
import { allHistory, historyTotals, recentDays, type HistoryFilter } from "../standalone/historyRange";
import { useAppStore } from "../store/useAppStore";
import type { PrintJob } from "../types/domain";

type Props = {
  source: PrintJob[];
  rows: PrintJob[];
  filter: HistoryFilter;
  onChange: (value: HistoryFilter) => void;
  preceding: { filter: HistoryFilter; rows: PrintJob[] } | null;
  partial: boolean;
};

const field = "block w-full min-w-0 max-w-full mt-1 rounded-xl p-2 text-sm bg-slate-100 dark:bg-cockpit-card";
const chip = "rounded-lg px-3 py-2 font-semibold bg-slate-100 dark:bg-cockpit-card";
export function HistoryRange({ source, rows, filter, onChange, partial, preceding }: Props) {
  const [open, setOpen] = useState(false);
  const t = useAppStore(s => s.t);
  const language = useAppStore(s => s.settings.language);
  const printers = useAppStore(s => s.dashboard?.printers_list);
  const current = useAppStore(s => s.dashboard?.printer_config);
  const ids = useMemo(() => Array.from(new Set(source.map(p => p.printer_id ?? null))), [source]);
  const totals = useMemo(() => historyTotals(rows), [rows]);
  const previous = useMemo(() => preceding ? historyTotals(preceding.rows) : null, [preceding]);
  const active = !!(filter.from || filter.to || filter.printer || filter.withNotes);
  const invalid = !!filter.to && filter.from > filter.to;
  const money = (value: number) => value.toLocaleString(language,
    { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " PLN";
  const compare = (label: string, value: number, before: number, unit = "", digits = 0) => {
    const delta = Number((value - before).toFixed(digits));
    return <tr>
      <th scope="row" className="text-left font-medium py-1.5">{label}</th>
      <td>{before.toLocaleString(language, { maximumFractionDigits: digits })}{unit}</td>
      <td className="font-semibold">{delta > 0 ? "+" : ""}{delta.toLocaleString(language, { maximumFractionDigits: digits })}{unit}</td>
    </tr>;
  };
  const printerName = (id: number | null) => {
    if (id === null) return t("range.unknown");
    const name = printers?.find(p => p.id === id)?.name || (current?.id === id && current.name);
    return name ? name + " · #" + id : "#" + id;
  };
  const time = Math.floor(totals.seconds / 3600) + " h " + Math.floor(totals.seconds / 60 % 60) + " min";
  const summary = [
    [t("range.consumption"), totals.grams.toLocaleString(language) + " g"],
    [t("range.duration"), time], [t("range.power"), totals.kwh.toLocaleString(language) + " kWh"],
    [t("range.cost"), money(totals.filament)], [t("range.energy"), money(totals.energy)],
    [t("range.total"), money(totals.total)],
  ];
  return <section className="rounded-2xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border text-xs">
    <div className="flex items-center flex-wrap px-1">
      <button type="button" className="inline-flex items-center gap-2 text-left flex-1 p-3 font-semibold min-w-0"
        data-testid="history-range" aria-expanded={open} aria-controls="history-range-panel" onClick={() => setOpen(!open)}>
        <CalendarRange size={16} className="shrink-0 text-emerald-600 dark:text-emerald-400" />
        <span className="min-w-0 [overflow-wrap:anywhere]">
          {t("range.title")}
          {active && <span className="block mt-1 text-emerald-700 dark:text-emerald-400 font-normal">
            {[filter.withNotes && t("printNotes.filter"), filter.printer && printerName(filter.printer === "none" ? null : Number(filter.printer)),
              (filter.from || filter.to) && (filter.from || "…") + " – " + (filter.to || "…")].filter(Boolean).join(" · ")}
          </span>}
        </span>
        <ChevronDown size={16} className={open ? "rotate-180 shrink-0" : "shrink-0"} />
      </button>
      {active && <button type="button" className="px-3 py-2 font-medium hover:underline" data-testid="range-clear"
        onClick={() => onChange(allHistory)}>{t("range.clear")}</button>}
    </div>
    <div hidden={!open} id="history-range-panel" className="px-4 pb-4 space-y-3">
      <div className="flex flex-wrap gap-2">
        {([1, 7, 30] as const).map(days => <button key={days} type="button" className={chip} data-testid={"days-" + days}
          onClick={() => onChange({ ...filter, ...recentDays(days) })}>
          {days === 1 ? t("range.today") : days === 7 ? t("range.week") : t("range.month")}
        </button>)}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {(["from", "to"] as const).map(key => <label key={key} className="block min-w-0">
          {t(key === "from" ? "range.from" : "range.to")}
          <input type="date" className={field} data-testid={"range-" + key} value={filter[key]}
            aria-invalid={invalid} onChange={event => onChange({ ...filter, [key]: event.target.value })} />
        </label>)}
        <label className="block min-w-0">{t("range.machine")}
          <select className={field} value={filter.printer} data-testid="range-printer"
            onChange={event => onChange({ ...filter, printer: event.target.value })}>
            <option value="">{t("hist.filter_all")}</option>
            {ids.map(id => <option key={id ?? "none"} value={id ?? "none"}>{printerName(id)}</option>)}
            {filter.printer && !ids.some(id => String(id ?? "none") === filter.printer) &&
              <option value={filter.printer}>{t("range.unavailable")}</option>}
          </select>
        </label>
      </div>
      <label className="flex items-center gap-2 text-xs">
        <input type="checkbox" className="accent-bambu-500" data-testid="notes-only" checked={!!filter.withNotes}
          onChange={event => onChange({ ...filter, withNotes: event.target.checked })} />
        {t("printNotes.filter")}
      </label>
      {invalid ? <p role="alert" className="text-red-600 dark:text-red-300">{t("range.invalid")}</p> :
        <div data-testid="range-summary" className="space-y-2">
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            <strong>{t("range.matches")} {rows.length}</strong>
            <span>{t("hist.filter_completed")} {totals.completed}</span>
            <span>{t("range.failed")} {totals.failed}</span>
          </div>
          <dl className="grid grid-cols-2 sm:grid-cols-3 gap-x-2 gap-y-3 pt-1">
            {summary.map(([label, amount]) => <div key={label} className="min-w-0 [overflow-wrap:anywhere]">
              <dt className="text-slate-600 dark:text-slate-400">{label}</dt>
              <dd className="font-semibold tabular-nums text-sm mt-0.5">{amount}</dd>
            </div>)}
          </dl>
          {totals.partial > 0 && <p className="text-amber-700 dark:text-amber-300">{t("range.missing")} {totals.partial}</p>}
          {preceding && previous && !partial && <details className="border-t border-slate-200 dark:border-cockpit-border pt-2"
            data-testid="range-comparison">
            <summary className="cursor-pointer font-semibold py-1">
              {t("range.compare")}
              <span className="block font-normal mt-1">{preceding.filter.from} – {preceding.filter.to}</span>
            </summary>
            {!preceding.rows.length ? <p>{t("range.prevEmpty")}</p> : <>
              <table className="w-full table-fixed tabular-nums text-right [overflow-wrap:anywhere]" data-testid="range-previous">
                <thead><tr>
                  <th scope="col" className="text-left">{t("range.matches")}</th>
                  <th scope="col">{t("range.before")}</th>
                  <th scope="col">{t("range.delta")}</th>
                </tr></thead>
                <tbody>
                  {compare(t("range.jobs"), rows.length, preceding.rows.length)}
                  {compare(t("range.failureRate"), totals.failed, previous.failed)}
                  {compare(t("range.consumption"), totals.grams, previous.grams, " g", 2)}
                  {compare(t("range.duration"), totals.seconds / 3600, previous.seconds / 3600, " h", 2)}
                  {compare(t("range.power"), totals.kwh, previous.kwh, " kWh", 3)}
                  {!previous.partial && !totals.partial && compare(t("range.total"), totals.total, previous.total, " PLN", 2)}
                </tbody>
              </table>
              {!!(previous.partial || totals.partial) && <p className="text-amber-700 dark:text-amber-300">{t("range.skipCosts")}</p>}
              <p className="mt-1 text-slate-600 dark:text-slate-400">{t("range.scope")}</p>
            </>}
          </details>}
        </div>}
    </div>
    {partial && <p className="px-4 pb-3 text-amber-700 dark:text-amber-300">{t("range.partial")} {source.length}</p>}
  </section>;
}
