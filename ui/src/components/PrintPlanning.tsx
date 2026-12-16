import { useMemo, useState } from "react";
import type { PrintJob } from "../types/domain";
import { useAppStore } from "../store/useAppStore";
import { batchUsage, DEFAULT_RESERVE, planRepeat, replacementIndex, replacementPlan } from "../standalone/printPlanning";

const panel = "rounded-xl border border-slate-200 dark:border-cockpit-border p-3 bg-white dark:bg-cockpit-panel text-xs";
const field = "mt-1 w-full min-w-0 rounded-lg bg-slate-100 dark:bg-cockpit-card px-2 py-2 font-mono text-sm";
const heading = "cursor-pointer font-semibold text-slate-700 dark:text-slate-200";

export function RepeatPlan({ job, preferEquivalent }: { job: PrintJob; preferEquivalent?: boolean }) {
  const t = useAppStore(s => s.t);
  const spools = useAppStore(s => s.spools);
  const archived = useAppStore(s => s.archivedSpools);
  const slots = useAppStore(s => s.slots);
  const index = useMemo(() => replacementIndex(new Map([...archived, ...spools].map(s => [s.id, s]))), [archived, spools]);
  const [preview, setPreview] = useState<boolean>();
  const [copies, setCopies] = useState("1");
  const [reserve, setReserve] = useState(String(DEFAULT_RESERVE));
  const original = planRepeat(job, index.stock, slots, Number(copies), reserve.trim() ? Number(reserve.replace(",", ".")) : NaN);
  const equivalent = replacementPlan(job, original, index, slots);
  const show = !!equivalent && (preview ?? !!preferEquivalent);
  const plan = show ? equivalent.plan : original;
  return <details className={panel} data-testid="repeat-plan">
    <summary className={heading}>{t("plan.repeat")}</summary>
    <p className="mt-2 text-slate-500 dark:text-slate-400">{t("plan.repeat_hint")}</p>
    <div className="grid grid-cols-2 gap-2 mt-3">
      <label>{t("plan.copies")}<input className={field} type="number" min={1} max={999}
        value={copies} onChange={e => setCopies(e.target.value)} /></label>
      <label>{t("plan.reserve")}<input className={field} inputMode="decimal"
        value={reserve} onChange={e => setReserve(e.target.value)} /></label>
    </div>
    {equivalent && <div className="mt-3 p-2.5 rounded-lg border border-sky-500/40 space-y-1.5">
      <label className="flex items-center gap-2 cursor-pointer font-semibold">
        <input type="checkbox" data-testid="use-equivalent" className="accent-bambu-500"
          checked={show} onChange={e => setPreview(e.target.checked)} />
        {t("plan.preview")}
      </label>
      <div className="flex gap-2 flex-wrap font-mono" data-testid="preview-swaps">
        {[...equivalent.swaps].map(([oldId, newId]) => <span key={oldId}>#{oldId} → #{newId}</span>)}
      </div>
      <p className="text-slate-600 dark:text-slate-400 leading-relaxed">{t("plan.same")}</p>
    </div>}
    <div className="mt-2 space-y-2" aria-live="polite">
      {!plan ? <p>{t("plan.invalid")}</p> : <>
        {plan.rows.map(r => <div key={r.id} className="rounded-lg p-2.5 bg-slate-100 dark:bg-cockpit-card">
          <div className="flex flex-wrap justify-between gap-1">
            <strong>#{r.id} {r.spool?.color_name || t("plan.missing")}</strong>
            <span>{r.slot || t("plan.unmounted")}</span>
          </div>
          <div className="mt-1 flex flex-wrap justify-between gap-1 tabular-nums">
            <span>{t("plan.need")} {r.need.toFixed(2)} g</span>
            {r.balance !== null && <span className={r.balance < 0 ? "text-red-600 dark:text-red-400" : "text-emerald-600 dark:text-emerald-400"}>
              {t(r.balance < 0 ? "plan.short" : "plan.spare")} {Math.abs(r.balance).toFixed(2)} g
            </span>}
          </div>
        </div>)}
        <p data-testid="repeat-capacity" className="font-semibold">{plan.capacity === null ? t("plan.unknown") : t("plan.max") + " " + plan.capacity + "×"}</p>
        <BatchSummary job={job} plan={plan} />
      </>}
    </div>
  </details>;
}

function BatchSummary({ job, plan }: { job: PrintJob; plan: NonNullable<ReturnType<typeof planRepeat>> }) {
  const settings = useAppStore(s => s.settings);
  const t = useAppStore(s => s.t);
  const { grams, seconds, kwh, filament, energy, total } = batchUsage(job, plan, settings);
  const number = (v: number, precision: number) => v.toLocaleString(settings.language, {
    minimumFractionDigits: precision, maximumFractionDigits: precision,
  });
  const price = (v: number | null) => v === null ? "—" : number(v, 2) + " PLN";
  const minutes = seconds && Math.ceil(seconds / 60);
  const hours = minutes && Math.floor(minutes / 60);
  return <section className="pt-3 mt-3 border-t border-slate-200 dark:border-cockpit-border" data-testid="batch-summary">
    <h4 className="mb-2 font-semibold">{t("plan.series")} · {plan.copies}×</h4>
    <dl className="grid gap-1 tabular-nums">
      <div className="flex flex-wrap gap-1 justify-between">
        <dt>{t("plan.duration")}</dt>
        <dd>{!minutes ? "—" : (hours ? hours + " h " : "") + minutes % 60 + " min"}</dd>
      </div>
      <div className="flex flex-wrap gap-1 justify-between">
        <dt>{t("plan.filament")}{grams !== null && " · " + number(grams, 2) + " g"}</dt><dd>{price(filament)}</dd>
      </div>
      <div className="flex flex-wrap gap-1 justify-between">
        <dt>{t("plan.energy")}{kwh !== null && " · " + number(kwh, 3) + " kWh"}</dt><dd>{price(energy)}</dd>
      </div>
      {total !== null && <>
        <div className="flex flex-wrap gap-1 justify-between text-sm font-bold mt-1">
          <dt>{t("plan.total")}</dt><dd data-testid="batch-total">{price(total)}</dd>
        </div>
        {plan.copies > 1 && <div className="flex flex-wrap gap-1 justify-between">
          <dt>{t("plan.each")}</dt><dd>{price(total / plan.copies)}</dd>
        </div>}
      </>}
    </dl>
    <p className="mt-2 leading-relaxed text-slate-600 dark:text-slate-400">
      {total === null ? t("plan.partial") : t("plan.currentRates")}
    </p>
  </section>;
}
