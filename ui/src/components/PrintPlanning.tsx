import { useState } from "react";
import type { PrintJob } from "../types/domain";
import { useAppStore } from "../store/useAppStore";
import { planRepeat } from "../standalone/printPlanning";

const panel = "rounded-xl border border-slate-200 dark:border-cockpit-border p-3 bg-white dark:bg-cockpit-panel text-xs";
const field = "mt-1 w-full min-w-0 rounded-lg bg-slate-100 dark:bg-cockpit-card px-2 py-2 font-mono text-sm";
const heading = "cursor-pointer font-semibold text-slate-700 dark:text-slate-200";

export function RepeatPlan({ job }: { job: PrintJob }) {
  const t = useAppStore(s => s.t);
  const spools = useAppStore(s => s.spools);
  const slots = useAppStore(s => s.slots);
  const [copies, setCopies] = useState("1");
  const [reserve, setReserve] = useState("10");
  const plan = planRepeat(job, spools, slots, Number(copies), reserve.trim() ? Number(reserve.replace(",", ".")) : NaN);
  return <details className={panel} data-testid="repeat-plan">
    <summary className={heading}>{t("plan.repeat")}</summary>
    <p className="mt-2 text-slate-500 dark:text-slate-400">{t("plan.repeat_hint")}</p>
    <div className="grid grid-cols-2 gap-2 mt-3">
      <label>{t("plan.copies")}<input className={field} type="number" min={1} max={999}
        value={copies} onChange={e => setCopies(e.target.value)} /></label>
      <label>{t("plan.reserve")}<input className={field} inputMode="decimal"
        value={reserve} onChange={e => setReserve(e.target.value)} /></label>
    </div>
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
      </>}
    </div>
  </details>;
}
