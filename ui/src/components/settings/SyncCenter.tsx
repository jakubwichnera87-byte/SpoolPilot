import { useState } from "react";
import { CheckCircle2, CloudOff, RefreshCw, TriangleAlert } from "lucide-react";
import { Modal } from "../Modal";
import { useAppStore } from "../../store/useAppStore";
import { apiClient, loadPendingOps, queueUnreadable } from "../../platform/transport";
import { queueRows, type SyncReceipt } from "../../standalone/sync";
import type { I18nKey } from "../../i18n";

const counters: [Exclude<keyof SyncReceipt, "at">, I18nKey][] = [
  ["applied", "sync.applied"], ["duplicate", "sync.duplicate"], ["stale", "sync.stale"],
  ["rejected", "sync.rejected"], ["retry", "sync.retrying"], ["waiting", "sync.waiting"],
];

export function SyncCenter() {
  const t = useAppStore(s => s.t);
  const lang = useAppStore(s => s.settings.language);
  const receipt = useAppStore(s => s.syncReceipt);
  const interrupted = useAppStore(s => s.syncInterrupted);
  const upgrade = useAppStore(s => s.syncUpgradeRequired);
  const refresh = useAppStore(s => s.refreshAll);
  const syncing = useAppStore(s => s.syncing);
  const count = useAppStore(s => s.pendingOpsCount);
  const damaged = useAppStore(s => s.queueDamaged) || queueUnreadable();
  const [limit, setLimit] = useState(20);
  const canSend = apiClient.hasPcBaseUrl();
  const skipped = Boolean(receipt?.stale || receipt?.rejected);
  const rows = queueRows(loadPendingOps().slice(0, limit));
  const when = (ms: number) => Number.isFinite(ms) ?
    new Date(ms).toLocaleString(lang, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
  const close = () => useAppStore.setState({ syncCenterOpen: false });

  if (damaged) return <Modal open onClose={close} title={t("sync.title")} maxWidthClass="max-w-md">
    <div data-testid="sync-center" className="space-y-4 text-sm">
      <p className="font-semibold flex items-center gap-2"><TriangleAlert size={18} />{t("sync.checkStorage")}</p>
      <p role="alert" data-testid="queue-unreadable" className="leading-relaxed">{t("sync.damaged")}</p>
      <button type="button" data-testid="queue-reread" disabled={syncing} onClick={() => void refresh(false)}
        className="rounded-xl bg-bambu-500 text-black font-semibold w-full py-3">{t("sync.reread")}</button>
    </div>
  </Modal>;
  return <Modal open onClose={close} title={t("sync.title")} maxWidthClass="max-w-md">
    <div data-testid="sync-center" className="space-y-4 text-sm">
      <div className="flex items-center justify-between gap-3" role="status">
        <div className="flex items-center gap-2 font-semibold">
          {count ? <CloudOff size={18} className="text-amber-500" /> :
            skipped ? <TriangleAlert size={18} className="text-amber-500" /> :
              <CheckCircle2 size={18} className="text-bambu-500" />}
          {t(count ? "sync.pending" : receipt && !skipped ? "sync.ok" : "sync.empty")}
        </div>
        <span className="font-bold text-lg tabular-nums">{count}</span>
      </div>
      {count > 0 && <>
        <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-300">
          {t(!canSend ? "sync.local" : upgrade ? "sync.upgradeHost" : interrupted ? "sync.unconfirmed" : "sync.queueHelp")}
        </p>
        {canSend && upgrade && <p className="text-xs font-medium" data-testid="sync-upgrade">{t("sync.kept")}</p>}
        <button type="button" className="w-full flex items-center justify-center gap-2 rounded-xl py-3 bg-bambu-500 text-black font-semibold disabled:opacity-60"
          disabled={syncing} data-testid="sync-retry" onClick={() => {
            if (canSend) void refresh(false);
            else { close(); useAppStore.getState().setTab("settings"); }
          }}>
          {canSend && <RefreshCw size={16} className={syncing ? "animate-spin" : ""} />}
          {t(!canSend ? "nav.settings" : syncing ? "common.loading" : "sync.retry")}
        </button>
      </>}
      {receipt && <section data-testid="sync-receipt" className="rounded-xl p-3 space-y-2 bg-slate-100 dark:bg-cockpit-card">
        <header className="flex flex-wrap gap-1 justify-between text-xs font-semibold">
          <h4>{t("sync.recent")}</h4><time>{when(receipt.at)}</time>
        </header>
        <dl className="space-y-1">
          {counters.map(([key, label]) => receipt[key] > 0 ? <div key={key} className="flex justify-between gap-2">
            <dt>{t(label)}</dt><dd className="tabular-nums font-bold">{receipt[key]}</dd>
          </div> : null)}
        </dl>
        {skipped && <p className="text-xs leading-relaxed text-amber-800 dark:text-amber-300">{t("sync.advice")}</p>}
      </section>}
      {count > 0 && <ol className="divide-y divide-slate-200 dark:divide-cockpit-border text-xs">
        {rows.map(row => <li key={row.id} className="flex justify-between flex-wrap py-2 gap-1" data-testid="sync-operation">
          <span className="font-medium">{t(row.label)}</span>
          <time className="text-slate-500 dark:text-slate-400">{when(row.ts)}</time>
        </li>)}
      </ol>}
      {count > limit && <button className="px-3 py-2 text-xs font-semibold underline" type="button"
        onClick={() => setLimit(n => n + 20)}>{t("sync.more")}</button>}
    </div>
  </Modal>;
}
