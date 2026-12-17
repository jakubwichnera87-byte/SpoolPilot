import { useState } from "react";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";
import { historyLinkPayload } from "../standalone/spoolHistory";
import type { PrintJob } from "../types/domain";
import { Modal } from "./Modal";

const field = "w-full min-w-0 px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border text-sm";
const primary = "px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white disabled:opacity-50";

export function HistoryAssignment({ job, index }: { job: PrintJob; index: number }) {
  const t = useAppStore(s => s.t);
  const spools = useAppStore(s => s.spools);
  const archived = useAppStore(s => s.archivedSpools);
  const mode = useAppStore(s => s.transportMode);
  const [selection, setSelection] = useState(String(job.slot_breakdown?.[index]?.history_spool_id || ""));
  const [busy, setBusy] = useState(false);
  const row = job.slot_breakdown?.[index];
  if (!row || row.spool_id || ["printing", "finalizing"].includes(job.status)) return null;
  const options = [...spools, ...archived];
  const chosen = options.find(s => s.id === Number(selection));
  const save = async () => {
    const store = useAppStore.getState();
    setBusy(true);
    try {
      if (mode === "android_standalone") {
        store.linkLocalHistory(job, index, chosen);
      } else {
        const op = { kind: "history_link", op_id: "link_" + Date.now() + "_" + Math.random().toString(36).slice(2),
          ...historyLinkPayload(job, index, chosen) };
        const result = await apiClient.request<{ applied: number }>("/api/mobile/sync-ops",
          { method: "POST", body: { ops: [op] } });
        if (result.applied !== 1) throw new Error("Not applied");
        await store.refreshPrints();
      }
      store.addToast(t("common.saved"), "success");
    } catch {
      store.addToast(t("hist.link_failed"), "error");
    } finally { setBusy(false); }
  };
  return <details className="pt-1" data-testid="history-assignment">
    <summary className="cursor-pointer text-sky-600 dark:text-sky-400">{t("hist.link")}</summary>
    <p className="my-2 text-slate-500 dark:text-slate-400">{t("hist.link_hint")}</p>
    <select className={field} aria-label={t("hist.manual_spool")} value={selection} onChange={e => setSelection(e.target.value)}>
      <option value="">{t("hist.filter_unlinked")}</option>
      {options.map(s => <option key={s.id} value={s.id}>#{s.id} {s.brand} {s.material} {s.subtype} · {s.color_name}
        {s.archived ? " · " + t("spools.archived_badge") : ""}</option>)}
    </select>
    <button className={primary + " mt-2"} type="button" disabled={busy || (!!selection && !chosen) ||
      selection === String(row.history_spool_id || "")} onClick={() => void save()}>{t("common.save")}</button>
  </details>;
}

export function needsOutcome(job: PrintJob) {
  return !job.grams_deducted && job.logged_grams == null && (job.status === "needs_review" ||
    (job.status === "completed" && Number(job.planned_grams) > 0 &&
      ["lan", "cloud", "hybrid"].includes(job.source || "") && !job.slot_breakdown?.length));
}

export function ConfirmOutcome({job}: {job: PrintJob}) {
  const t = useAppStore(s => s.t);
  const spools = useAppStore(s => s.spools);
  const [busy, setBusy] = useState(false);
  const [result, choose] = useState("");
  const [adjust, setAdjust] = useState(true);
  const [parts, update] = useState([{id: "", grams: ""}]);
  const amount = (value: string) => /^\d+(?:[,.]\d{1,2})?$/.test(value.trim()) ? Number(value.replace(",", ".")) : NaN;
  const empty = result === "cancelled";
  const valid = result && (empty || (new Set(parts.map(p => p.id)).size === parts.length &&
    parts.every(p => spools.some(s => String(s.id) === p.id && !s.archived) && amount(p.grams) > 0 && amount(p.grams) <= 20000)));
  const total = empty ? 0 : parts.reduce((sum,p) => sum + amount(p.grams), 0);
  const save = async () => {
    if (!valid || busy) return;
    const store = useAppStore.getState();
    setBusy(true);
    try {
      await apiClient.request("/api/prints/" + job.id + "/correct-usage", {
        method: "POST", body: {
          offline_outcome: result, expected_status: job.status, expected_grams: job.filament_grams,
          adjust_spools: !empty && adjust,
          entries: empty ? [] : parts.map(p => ({spool_id: Number(p.id), grams: amount(p.grams)})),
        },
      });
      store.addToast(t("common.saved"), "success");
      await store.refreshPrints();
      await store.refreshAll(true);
    } catch (e) {
      store.addToast(e instanceof Error ? e.message : t("common.error"), "error");
    } finally { setBusy(false); }
  };
  return <div data-testid="offline-outcome" className="rounded-xl border border-amber-500/40 p-3 space-y-2 text-sm">
    <strong>{t("hist.outcome")}</strong>
    {Number(job.planned_grams) > 0 && <p>{t("hist.offline_plan")} {Number(job.planned_grams).toFixed(2)} g</p>}
    <p>{t("hist.offline_help")}</p>
    <select className={field} aria-label={t("hist.outcome")} value={result} onChange={e => choose(e.target.value)}>
      <option value="">{t("hist.outcome")}</option>
      <option value="completed">{t("hist.offline_ok")}</option>
      <option value="failed">{t("hist.offline_partial")}</option>
      <option value="cancelled">{t("hist.offline_none")}</option>
    </select>
    {result && !empty && <>
      {parts.map((p,i) => <div key={i} className="flex flex-wrap gap-1">
        <select aria-label={t("hist.manual_spool")} className={field} value={p.id}
          onChange={e => update(parts.map((v,j) => i === j ? {...v,id:e.target.value} : v))}>
          <option value="">{t("hist.manual_spool")}</option>
          {spools.filter(s=>!s.archived).map(s => <option key={s.id} value={s.id}>#{s.id} {s.brand} {s.material} {s.subtype} · {s.color_name}</option>)}
        </select>
        <label className="flex-1 min-w-32">{t("hist.offline_grams")}
          <input className={field} inputMode="decimal" value={p.grams} onChange={e =>
            update(parts.map((v,j) => i === j ? {...v,grams:e.target.value} : v))}/>
        </label>
        {parts.length>1 && <button type="button" className="p-2" onClick={()=> update(parts.filter((_,j)=>i!==j))}>{t("hist.offline_remove")}</button>}
      </div>)}
      {parts.length<16 && <button type="button" className="underline" onClick={()=>update([...parts,{id:"",grams:""}])}>{t("hist.offline_add")}</button>}
      <label className="block"><input type="checkbox" checked={adjust} onChange={e=>setAdjust(e.target.checked)}/> {t("hist.offline_adjust")}</label>
    </>}
    <button type="button" className={primary} disabled={!valid || busy} onClick={()=>void save()}>
      {t("common.save")}{valid ? " · " + total.toFixed(2) + " g" : ""}
    </button>
  </div>;
}

export function CorrectUsage({ job, close }: { job: PrintJob; close: () => void }) {
  const t = useAppStore(s => s.t);
  const mode = useAppStore(s => s.transportMode);
  const [busy, setBusy] = useState(false);
  const [entries, setEntries] = useState(() => {
    const groups = new Map<number, { spool_id: number; name: string; grams: string }>();
    const portions = job.slot_breakdown?.length ? job.slot_breakdown : [{ spool_id: job.spool_id, grams: job.filament_grams }];
    for (const row of portions) {
      if (!row.spool_id) return [];
      const prev = groups.get(row.spool_id);
      groups.set(row.spool_id, { spool_id: row.spool_id, name: row.spool_name || "",
        grams: (Number(prev?.grams || 0) + Number(row.grams)).toFixed(2) });
    }
    return [...groups.values()];
  });
  const total = entries.reduce((sum, e) => sum + Number(e.grams), 0);
  const disabled = busy || !entries.length || mode === "android_standalone" || entries.some(e =>
    !e.grams || !Number.isFinite(Number(e.grams)) || Number(e.grams) < 0 || Number(e.grams) > 20000);
  const submit = async () => {
    if (disabled) return;
    const store = useAppStore.getState();
    setBusy(true);
    try {
      await apiClient.request("/api/prints/" + job.id + "/correct-usage", {
        method: "POST", body: {
          entries: entries.map(e => ({ spool_id: e.spool_id, grams: Number(e.grams) })),
          expected_grams: job.filament_grams,
        },
      });
      store.addToast(t("common.saved"), "success");
      close();
      await store.refreshPrints();
      await store.refreshAll(true);
    } catch (e) {
      store.addToast(e instanceof Error ? e.message : t("common.error"), "error");
    } finally { setBusy(false); }
  };
  return <Modal open title={t("hist.correct_usage")} onClose={close}>
    <form className="space-y-3 text-sm" onSubmit={e => { e.preventDefault(); void submit(); }}>
      <p className="break-words font-bold">{job.title}</p>
      <p>{t("hist.adjust_hint")}</p>
      {entries.map((e, i) => <label key={e.spool_id} className="block">
        #{e.spool_id} {e.name} (g)
        <input type="number" step="0.01" min="0" max="20000" required value={e.grams} className={field}
          onChange={event => setEntries(entries.map((v, j) => i === j ? { ...v, grams: event.target.value } : v))} />
      </label>)}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <strong>{job.filament_grams} g → {total.toFixed(2)} g</strong>
        <button type="submit" className={primary} disabled={disabled}>{t("common.save")}</button>
      </div>
    </form>
  </Modal>;
}
