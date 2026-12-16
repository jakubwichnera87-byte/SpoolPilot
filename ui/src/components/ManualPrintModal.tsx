import { useRef, useState, type FormEvent } from "react";
import { Modal } from "./Modal";
import { apiClient, newPendingOp } from "../platform/transport";
import { useAppStore } from "../store/useAppStore";
import type { ManualPrint } from "../standalone/manualPrint";

const field = "w-full min-w-0 px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border";
const label = "block min-w-0 space-y-1 text-xs text-slate-600 dark:text-slate-300";

export function ManualPrintModal({ close }: { close: () => void }) {
  const t = useAppStore(s => s.t);
  const spools = useAppStore(s => s.spools);
  const lang = useAppStore(s => s.settings.language);
  const [title, setTitle] = useState("");
  const [spoolId, setSpoolId] = useState("");
  const [grams, setGrams] = useState("25");
  const [minutes, setMinutes] = useState("60");
  const [status, setStatus] = useState<ManualPrint["status"]>("completed");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const attempt = useRef<{ key: string; id: string } | null>(null);
  const spool = spools.find(s => String(s.id) === spoolId);
  const net = spool ? Math.round((spool.label_weight - spool.weight_used - Number(grams)) * 100) / 100 : null;
  const valid = title.trim() && (!spoolId || spool) && grams !== "" && Number(grams) >= 0 && Number(grams) <= 100000;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy || !valid) return;
    setBusy(true);
    setError(false);
    const state = useAppStore.getState();
    const draft: ManualPrint = {
      title: title.trim(), spool_id: spool?.id ?? null,
      filament_grams: Number(grams), duration_minutes: Number(minutes),
      notes: notes.trim(), status,
    };
    // Keep the receipt id across a LAN/Tailscale retry or a switch to offline.
    const key = JSON.stringify(draft);
    if (attempt.current?.key !== key) attempt.current = { key, id: newPendingOp("print_manual", {}).id };
    const id = attempt.current.id;
    try {
      if (state.transportMode === "android_standalone") state.addLocalPrint(draft, id);
      else {
        await apiClient.request("/api/prints/manual", { method: "POST", body: { ...draft, op_id: id } });
        await state.refreshPrints();
        await state.refreshAll(true);
      }
      state.addToast(t("common.saved"), "success");
      close();
    } catch { setError(true); }
    finally { setBusy(false); }
  }

  return <Modal open onClose={() => { if (!busy) close(); }} title={t("hist.add_manual")} maxWidthClass="max-w-md">
    <form onSubmit={e => void submit(e)} className="space-y-3 text-sm">
      <label className={label}>
        <span>{t("hist.manual_title")}</span>
        <input required data-testid="manual-title" value={title} onChange={e => setTitle(e.target.value)}
          placeholder={t("hist.manual_title_placeholder")} className={field} />
      </label>
      <label className={label}>
        <span>{t("hist.manual_spool")}</span>
        <select data-testid="manual-spool" value={spoolId} onChange={e => setSpoolId(e.target.value)} className={field}>
          <option value="">{t("manual.none")}</option>
          {spools.map(sp => <option key={sp.id} value={sp.id}>
            {sp.id > 0 ? "#" + sp.id : "Offline"} {sp.brand} {sp.material} {sp.subtype} — {sp.color_name} ({Math.round(sp.remaining_g)} g)
          </option>)}
        </select>
      </label>
      <div className="grid grid-cols-2 gap-3">
        <label className={label}>
          <span>{t("hist.manual_grams")}</span>
          <input required type="number" step="0.01" min="0" max="100000" inputMode="decimal" data-testid="manual-grams"
            value={grams} onChange={e => setGrams(e.target.value)} className={field} />
        </label>
        <label className={label}>
          <span>{t("hist.manual_minutes")}</span>
          <input type="number" min="0" max="100000" inputMode="numeric" data-testid="manual-duration"
            value={minutes} onChange={e => setMinutes(e.target.value)} className={field} />
        </label>
      </div>
      {net !== null && grams !== "" && <p data-testid="manual-balance" role="status"
        className={net < 0 ? "text-xs text-amber-700 dark:text-amber-300" : "text-xs"}>
        {t(net < 0 ? "manual.over" : "manual.after")} <strong>{Math.abs(net).toLocaleString(lang, { maximumFractionDigits: 2 })} g</strong>
      </p>}
      <label className={label}>
        <span>{t("manual.result")}</span>
        <select className={field} data-testid="manual-outcome" value={status}
          onChange={e => setStatus(e.target.value as ManualPrint["status"])}>
          <option value="completed">{t("manual.done")}</option>
          <option value="failed">{t("manual.failed")}</option>
          <option value="cancelled">{t("manual.cancelled")}</option>
        </select>
      </label>
      <label className={label}>
        <span>{t("manual.notes")}</span>
        <textarea rows={2} className={field} data-testid="manual-notes" value={notes} onChange={e => setNotes(e.target.value)} />
      </label>
      <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-400">{t("manual.hint")}</p>
      {error && <p role="alert" className="text-xs text-red-600 dark:text-red-300">{t("manual.error")}</p>}
      <div className="flex justify-end gap-2 text-xs">
        <button type="button" disabled={busy} onClick={close} className="px-4 py-2 rounded-xl bg-slate-200 dark:bg-cockpit-card">
          {t("common.cancel")}
        </button>
        <button type="submit" data-testid="save-manual-print" disabled={busy || !valid}
          className="px-4 py-2 rounded-xl font-semibold bg-bambu-500 text-black disabled:opacity-50">{t("common.save")}</button>
      </div>
    </form>
  </Modal>;
}
