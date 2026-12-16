import { useMemo, useState } from "react";
import { History } from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { serviceHistory } from "../standalone/serviceHistory";

export function ServiceLog() {
  const t = useAppStore(s => s.t);
  const logs = useAppStore(s => s.maintenanceLogs);
  const activeId = useAppStore(s => s.dashboard?.printer_config?.id);
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(20);
  const rows = useMemo(() => {
    const term = query.toLowerCase().trim();
    return serviceHistory(logs, activeId)
      .filter(row => !term || [row.item_name, row.notes, row.performed_at].some(x => x?.toLowerCase().includes(term)));
  }, [logs, activeId, query]);
  return <section data-testid="service-history"
    className="p-4 rounded-2xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
    <div className="flex flex-wrap gap-3 justify-between items-center">
      <h3 className="font-bold text-sm inline-flex items-center gap-2"><History size={16} />{t("service.logs")} · {rows.length}</h3>
      <input type="search" value={query} data-testid="service-search" placeholder={t("service.search")}
        aria-label={t("service.search")} onChange={event => { setQuery(event.target.value); setLimit(20); }}
        className="w-full min-w-0 md:w-72 px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card text-xs" />
    </div>
    {!rows.length && <p className="text-xs text-slate-600 dark:text-slate-400">{t("service.empty")}</p>}
    <ol className="space-y-2 text-xs">
      {rows.slice(0, limit).map(row => <li data-testid="service-entry" key={row.id}
        className="rounded-xl p-3 space-y-1 bg-slate-50 dark:bg-cockpit-card">
        <div className="flex flex-wrap gap-x-3 gap-y-1 justify-between">
          <strong className="break-words min-w-0">{row.item_name}</strong>
          <span className="font-mono">{row.hours_at_maintenance.toFixed(1)} h</span>
        </div>
        <div className="text-slate-500 dark:text-slate-400">{row.performed_at.replace("T", " ").slice(0, 16)} UTC</div>
        {row.notes && <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{row.notes}</p>}
      </li>)}
    </ol>
    {rows.length > limit && <button type="button" className="text-xs underline" onClick={() => setLimit(limit + 20)}>
      {t("service.more")}
    </button>}
  </section>;
}
