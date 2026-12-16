import { useRef, useState } from "react";
import { NotebookPen } from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient, newPendingOp } from "../platform/transport";
import { Modal } from "./Modal";
import type { PrintJob } from "../types/domain";

export function PrintNote({ job }: { job: PrintJob }) {
  const t = useAppStore(s => s.t);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);
  const attempt = useRef<{ id: string; value: string } | null>(null);
  const local = job.id <= 0 && !job.manual_op_id && (!job.cloud_task_id || String(job.cloud_task_id) === "0");
  async function save() {
    const note = text.trim();
    if (busy || !note) return;
    if (attempt.current?.value !== note) attempt.current = { id: newPendingOp("print_note", {}).id, value: note };
    const receipt = attempt.current.id;
    setBusy(true);
    setError(false);
    const state = useAppStore.getState();
    try {
      if (state.transportMode === "android_standalone") state.addLocalPrintNote(job, note, receipt);
      else {
        const response = await apiClient.request<{ok: boolean}>("/api/prints/" + job.id + "/notes", {
          method: "POST", body: { op_id: receipt, note, title: job.title },
        });
        if (!response.ok) throw new Error("Unconfirmed");
        await state.refreshPrints();
      }
      attempt.current = null;
      setText("");
      setOpen(false);
      state.addToast(t("common.saved"), "success");
    } catch { setError(true); }
    finally { setBusy(false); }
  }
  return <section className="text-xs leading-relaxed space-y-1">
    {job.notes && <p data-testid="print-notes" className="whitespace-pre-wrap [overflow-wrap:anywhere]">{job.notes}</p>}
    <button type="button" className="flex items-center gap-2 py-2 font-semibold text-emerald-700 dark:text-emerald-400"
      data-testid="append-note" onClick={() => { setOpen(true); setError(false); }}>
      <NotebookPen size={15} />{t("printNotes.add")}
    </button>
    <Modal open={open} onClose={() => { if (!busy) setOpen(false); }} title={t("printNotes.add")} maxWidthClass="max-w-md">
      <form className="space-y-3" onSubmit={e => { e.preventDefault(); void save(); }}>
        <strong className="block text-sm [overflow-wrap:anywhere]">{job.title}</strong>
        <label className="block">{t("printNotes.hint")}
          <textarea rows={4} maxLength={4000} data-testid="print-note-input" value={text} disabled={busy}
            onChange={e => setText(e.target.value)} className="mt-2 text-sm w-full rounded-xl p-3 bg-slate-100 dark:bg-cockpit-card" />
        </label>
        {local && <p>{t("printNotes.local")}</p>}
        {error && <p role="alert" className="text-red-600 dark:text-red-300">{t("printNotes.error")}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="px-3 py-2" disabled={busy} onClick={() => setOpen(false)}>{t("common.cancel")}</button>
          <button type="submit" className="rounded-xl px-4 py-2 font-semibold bg-bambu-500 text-black disabled:opacity-50"
            data-testid="print-note-save" disabled={busy || !text.trim()}>{t("common.save")}</button>
        </div>
      </form>
    </Modal>
  </section>;
}
