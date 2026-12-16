import { useState } from "react";
import { ArrowRight, Database, Smartphone, TriangleAlert } from "lucide-react";
import { Modal } from "../Modal";
import type { BackupCounts, BackupPreview } from "../../types/domain";
import type { I18nKey } from "../../i18n";
import { apiClient, loadPendingOps, queueUnreadable, savePendingOps } from "../../platform/transport";
import { phoneBackup, phonePreview, readBackup } from "../../standalone/backup";
import { applyThemeAndLangToDom, DEFAULT_LIVE, type PersistedSnapshot } from "../../store/storeHelpers";
import { useAppStore, maybeStartAndroidMqtt } from "../../store/useAppStore";

const rows: [keyof BackupCounts, I18nKey][] = [
  ["active", "restore.active"], ["remaining_g", "restore.mass"], ["archived", "restore.archived"],
  ["prints", "restore.prints"], ["favorites", "hist.favorites"], ["spool_drying_logs", "spools.drying_history"],
  ["maintenance_logs", "restore.journal"],
  ["shopping_list", "spools.sub_shopping"], ["maintenance_items", "restore.service"], ["printers", "restore.printers"],
];

function phoneState(): PersistedSnapshot {
  const s = useAppStore.getState();
  return {
    spools: s.spools, archived_spools: s.archivedSpools, prints: s.prints, slots: s.slots,
    maintenance_items: s.maintenance, maintenance_logs: s.maintenanceLogs, shopping_items: s.shoppingItems, drying_logs: s.dryingLogs,
    settings: s.settings, printers_list: s.dashboard?.printers_list, printer_config: s.dashboard?.printer_config,
  };
}

function prepare(raw: string) {
  const { transportMode, pairing } = useAppStore.getState();
  const local = transportMode === "android_standalone";
  try {
    const file = readBackup(raw);
    const bundle = local ? phoneBackup(file) : file;
    const current = phoneState();
    const plan = local ? { ...phonePreview(current, bundle), revision: JSON.stringify(current) } : null;
    const pending = apiClient.isAndroidEnv() ? loadPendingOps() : [];
    return { bundle, plan, local, transportMode, pairing, pending };
  } catch {
    return null;
  }
}

function restorePhone(bundle: PersistedSnapshot, replacePending: boolean): boolean {
  const previous = useAppStore.getState();
  const pending = loadPendingOps();
  let cleared = false;
  try {
    useAppStore.setState({ live: DEFAULT_LIVE, lastCloudTask: null });
    previous.hydrateFromBundle({
      ...bundle,
      printers_list: bundle.printers_list ?? previous.dashboard?.printers_list,
    }, { persist: false });
    if (replacePending) {
      savePendingOps([]);
      cleared = true;
      useAppStore.setState({ pendingOpsCount: 0 });
    }
    if (!previous.persistSnapshot(true)) throw new Error("storage");
  } catch {
    useAppStore.setState(previous);
    applyThemeAndLangToDom(previous.settings.ui_theme, previous.settings.language);
    if (cleared) savePendingOps(pending);
    return false;
  }
  const next = useAppStore.getState();
  maybeStartAndroidMqtt(next.dashboard?.printer_config, next.cloudSession);
  return true;
}

export function BackupRestoreModal({ raw }: { raw: string }) {
  const t = useAppStore(s => s.t);
  const language = useAppStore(s => s.settings.language);
  const mode = useAppStore(s => s.transportMode);
  const printing = useAppStore(s => ["PREPARE", "RUNNING", "PAUSE", "SLICING"].includes(s.live.gcode_state));
  const [file] = useState(() => prepare(raw));
  const [plan, setPlan] = useState<BackupPreview | null>(file?.plan ?? null);
  const [busy, setBusy] = useState(false);
  const [replacePending, setReplacePending] = useState(false);
  const [error, setError] = useState<I18nKey | null>(file ? null : "restore.invalid");
  const close = () => { if (!busy) useAppStore.setState({ backupFile: null }); };
  const hasPending = !!file?.pending.length;
  const unpaired = file?.local && !file.pairing.pcBaseUrl && !file.pairing.tailscaleUrl;
  const problem = error ?? (apiClient.isAndroidEnv() && queueUnreadable() ? "sync.damaged"
    : mode !== file?.transportMode ? "restore.changed"
    : file.local && apiClient.hasPcBaseUrl() ? "restore.disconnected"
    : plan?.print_pending ? "restore.unfinished"
    : hasPending && !unpaired ? "restore.pending" : printing ? "restore.printing" : null);
  const destination = file?.local ? "restore.phone" : "restore.server";

  async function submit() {
    if (!file || busy || problem) return;
    const state = useAppStore.getState();
    if (apiClient.getMode() !== file.transportMode || file.pairing !== state.pairing ||
        (file.local && apiClient.hasPcBaseUrl())) return setError("restore.changed");
    if ((apiClient.isAndroidEnv() && queueUnreadable()) || (hasPending && !replacePending) ||
        (apiClient.isAndroidEnv() && JSON.stringify(loadPendingOps()) !== JSON.stringify(file.pending))) {
      return setError("restore.changed");
    }
    setBusy(true);
    try {
      if (!plan) {
        const response = await apiClient.request<BackupPreview>("/api/backup/preview-json", {
          method: "POST", body: { bundle: file.bundle }, timeoutMs: 60000,
        });
        if (!response.revision || !response.before || !response.after) return setError("restore.unavailable");
        setPlan(response);
        return;
      }
      if (file.local) {
        if (JSON.stringify(phoneState()) !== plan.revision) return setError("restore.changed");
        if (!restorePhone(file.bundle, replacePending)) return setError("set.storage_error");
      } else {
        const result = await apiClient.request<{ ok: boolean }>("/api/backup/apply-json", {
          method: "POST", body: { bundle: file.bundle, revision: plan.revision }, timeoutMs: 60000,
        });
        if (!result.ok) return setError("restore.verify");
        await state.reloadAfterRestore();
      }
      useAppStore.setState({ backupFile: null });
      state.addToast(state.t("restore.done"), "success");
    } catch (e) {
      const status = (e as { status?: number }).status;
      setError(status === 409 ? "restore.changed" : status === 400 ? "restore.invalid" :
        plan ? "restore.verify" : "restore.unavailable");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={close} title={t("restore.title")} maxWidthClass="max-w-md">
      <div className="space-y-4 text-sm" data-testid="restore-review">
        {file && <div className="flex items-center gap-2 font-semibold">
          {file.local ? <Smartphone size={18} /> : <Database size={18} />}
          <span data-testid="restore-target">{t(destination)}</span>
        </div>}
        {plan && <table className="w-full text-xs tabular-nums text-right" data-testid="restore-plan">
          <thead className="text-slate-500 dark:text-slate-400">
            <tr><th /><th>{t("restore.before")}</th><th /><th>{t("restore.after")}</th></tr>
          </thead>
          <tbody>
            {rows.map(([key, label]) => {
              const before = plan.before[key], after = plan.after[key];
              if (before == null || after == null) return null;
              return <tr key={key} className="border-b border-slate-200 dark:border-cockpit-border">
                <th scope="row" className="text-left font-medium py-2 pr-1">{t(label)}</th>
                <td>{before.toLocaleString(language)}</td>
                <td className="px-1 text-slate-400"><ArrowRight size={12} /></td>
                <td className={after < before ? "text-amber-700 dark:text-amber-300 font-bold" : "font-bold"}>
                  {after.toLocaleString(language)}
                </td>
              </tr>;
            })}
          </tbody>
        </table>}
        {!!plan?.materials?.length && <details className="text-xs space-y-2" data-testid="restore-materials">
          <summary className="cursor-pointer font-semibold py-1">{t("restore.materials")} ({plan.materials.length})</summary>
          <p className="text-slate-600 dark:text-slate-400">{t("restore.materialHint")}</p>
          <ul className="space-y-2 tabular-nums">
            {plan.materials.map(m => <li key={m.material} className="rounded-xl p-3 bg-slate-100 dark:bg-cockpit-card">
              <strong className="block [overflow-wrap:anywhere]">{m.material}</strong>
              <span className="flex items-center flex-wrap gap-2 mt-1 [overflow-wrap:anywhere]">
                <span>{m.from_count} · {m.from_g.toLocaleString(language)} g</span>
                <ArrowRight size={12} />
                <span className={m.to_g < m.from_g || m.to_count < m.from_count ? "text-amber-700 dark:text-amber-300 font-bold" : ""}>
                  {m.to_count} · {m.to_g.toLocaleString(language)} g
                </span>
              </span>
            </li>)}
          </ul>
        </details>}
        <p className="flex gap-2 text-xs leading-relaxed text-amber-800 dark:text-amber-200" role={problem ? "alert" : undefined}>
          <TriangleAlert className="shrink-0" size={16} />
          {t(problem ?? (plan ? "restore.warning" : "restore.upload"))}
        </p>
        {!problem && hasPending && unpaired && <label className="flex items-start gap-2 text-xs leading-relaxed">
          <input type="checkbox" className="mt-1 accent-bambu-500" checked={replacePending}
            onChange={event => setReplacePending(event.target.checked)} />
          {t("restore.replacePending")} ({file.pending.length})
        </label>}
        <div className="flex flex-wrap justify-end gap-2 text-xs font-semibold">
          <button type="button" className="rounded-xl px-3 py-2.5 border border-slate-400/40"
            data-testid="restore-cancel" onClick={close} disabled={busy}>{t("common.cancel")}</button>
          {!problem && <button type="button" className="rounded-xl px-3 py-2.5 bg-bambu-500 text-black disabled:opacity-50"
            data-testid={plan ? "restore-apply" : "restore-preview"} disabled={busy || (hasPending && !replacePending)} onClick={() => void submit()}>
            {t(busy ? "common.loading" : !plan ? "restore.preview" : file?.local ? "restore.applyPhone" : "restore.applyServer")}
          </button>}
        </div>
      </div>
    </Modal>
  );
}
