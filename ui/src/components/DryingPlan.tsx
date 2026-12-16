import { useState } from "react";
import { CalendarClock } from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { dryingList } from "../standalone/dryingPlan";
import type { Spool } from "../types/domain";

export function DryingPlan({ now, open }: { now: number; open: (s: Spool) => void }) {
  const t = useAppStore(s => s.t);
  const settings = useAppStore(s => s.settings);
  const spools = useAppStore(s => s.spools);
  const [all, setAll] = useState(false);
  const rows = dryingList(spools, settings, now);
  const format = (n: number) => new Date(n).toLocaleDateString(settings.language,
    { day: "numeric", month: "short", year: "numeric" });
  return <section data-testid="drying-plan" className="p-4 rounded-2xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
    <h3 className="font-bold text-sm inline-flex items-center gap-2"><CalendarClock size={16} />{t("dry.plan")} · {rows.length}</h3>
    <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-400">{t(rows.length ? "dry.hint" : "dry.clear")}</p>
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
      {(all ? rows : rows.slice(0, 6)).map(({ spool, state, next, last }) =>
        <button type="button" className="rounded-xl p-3 bg-slate-50 dark:bg-cockpit-card space-y-2 min-w-0 text-left text-xs"
          key={spool.id} onClick={() => open(spool)} data-testid="drying-plan-row">
          <div className="flex items-center justify-between flex-wrap gap-1">
            <strong className={state === "due" ? "text-amber-700 dark:text-amber-300" : "text-slate-600 dark:text-slate-300"}>
              {t(state === "due" ? "dry.due" : state === "soon" ? "dry.soon" : "dry.snoozed")}
            </strong>
            {next !== null && <span>{format(next)}</span>}
          </div>
          <div className="font-semibold break-words">{spool.material} {spool.subtype} · {spool.color_name}</div>
          <div className="text-slate-600 dark:text-slate-400">{spool.id > 0 && "#" + spool.id + " · "}
            {last === null ? t("dry.never") : t("dry.last") + " " + format(last)}
          </div>
        </button>)}
    </div>
    {rows.length > 6 && <button type="button" onClick={() => setAll(!all)} className="text-xs underline">
      {t(all ? "stock.more" : "stock.showAll")}
    </button>}
  </section>;
}
