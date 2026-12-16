import { useRef, useState } from "react";
import { Scale } from "lucide-react";
import { Modal } from "./Modal";
import { apiClient, newPendingOp } from "../platform/transport";
import { useAppStore } from "../store/useAppStore";
import { estimatedGross } from "../standalone/accountingLocal";
import { canWeigh, unchangedWeight, weighPreview } from "../standalone/weighSeries";
import type { Spool } from "../types/domain";

type Props = { items: Spool[]; close: () => void };
type Save = { spool: Spool; change: number };

export function WeighSeries({ items, close }: Props) {
  const t = useAppStore(s => s.t);
  const lang = useAppStore(s => s.settings.language);
  const [index, setIndex] = useState(0);
  const [saved, setSaved] = useState<Save[]>([]);
  const [gross, setGross] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [conflict, setConflict] = useState(false);
  const attempt = useRef<{ key: string; receipt: string } | null>(null);
  const item = items[index];
  const current = useAppStore(s => s.spools.find(sp => sp.id === item?.id));
  const slots = useAppStore(s => s.slots);
  const live = useAppStore(s => s.live.active_print_filament?.spool_id);
  const preview = item && weighPreview(item, gross);
  const changed = conflict || !item || !current || !canWeigh(current, slots, live) || !unchangedWeight(item, current);
  const fmt = (n: number) => n.toLocaleString(lang, { maximumFractionDigits: 2 }) + " g";
  const delta = (n: number) => (n > 0 ? "+" : "") + fmt(n);
  const disabled = busy || changed || !preview || (preview.review && !confirmed);

  function advance() {
    setIndex(i => i + 1);
    setGross("");
    setConfirmed(false);
    setError(false);
    setConflict(false);
    attempt.current = null;
  }

  async function save() {
    if (disabled || !item || !preview) return;
    const state = useAppStore.getState();
    const key = item.id + "/" + preview.gross;
    if (attempt.current?.key !== key) attempt.current = { key, receipt: newPendingOp("spool_weigh", {}).id };
    setBusy(true);
    setError(false);
    try {
      if (state.transportMode === "android_standalone") {
        state.applyLocalSpoolWeigh(item.id, preview.gross, attempt.current.receipt);
      } else {
        await apiClient.request("/api/spools/" + item.id + "/weigh", {
          method: "POST",
          body: { gross_weight_g: preview.gross, op_id: attempt.current.receipt, expected_weight_used: item.weight_used,
            expected_label_weight: item.label_weight, expected_core_weight: item.core_weight ?? 250 },
        });
        await state.refreshSpools(true);
      }
      setSaved(previous => [...previous, { spool: item, change: preview.change }]);
      advance();
    } catch (e) {
      if ((e as {status?: number}).status === 409) setConflict(true);
      else setError(true);
    } finally { setBusy(false); }
  }

  return <Modal open onClose={() => { if (!busy) close(); }} title={t("series.title")} maxWidthClass="max-w-md">
    <div className="space-y-4 text-sm" data-testid="series-dialog">
      <div className="flex flex-wrap justify-between gap-2 text-xs">
        <span>{t("series.saved")} <strong>{saved.length}</strong></span>
        <span>{t("series.skipped")} <strong>{index - saved.length}</strong></span>
        <span>{t("series.left")} <strong>{items.length - index}</strong></span>
      </div>
      {item ? <form key={item.id} className="space-y-3" onSubmit={event => { event.preventDefault(); void save(); }}>
        <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-400">{t("series.scope")}</p>
        <div className="rounded-xl bg-slate-100 dark:bg-cockpit-card p-3 space-y-1 [overflow-wrap:anywhere]">
          <strong data-testid="series-current">#{item.id} · {item.color_name}</strong>
          <div className="text-xs">{[item.brand, item.material, item.subtype, item.storage_location].filter(Boolean).join(" · ")}</div>
          <div className="text-xs">{t("spools.core_weight")} · {fmt(item.core_weight ?? 250)}</div>
          <div className="text-xs">{t("series.expected")} · {fmt(estimatedGross(item))}</div>
        </div>
        {changed ? <p role="alert" className="text-amber-700 dark:text-amber-300">{t("series.changed")}</p> : <>
          <label className="block text-xs font-medium">
            {t("spools.gross_weight")}
            <input type="text" inputMode="decimal" autoComplete="off" disabled={busy}
              data-testid="series-gross" value={gross} onChange={e => { setGross(e.target.value); setConfirmed(false); }}
              className="w-full mt-1 p-3 text-base font-mono rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
          </label>
          {gross && !preview && <p role="alert" className="text-xs text-amber-700 dark:text-amber-300">{t("series.invalid")}</p>}
          {preview && <div role="status" className="flex items-center flex-wrap gap-2 text-xs" data-testid="series-preview">
            <Scale size={17} />{t("series.net")} <strong>{fmt(preview.net)}</strong>
            <span>{t("series.change")} <strong>{delta(preview.change)}</strong></span>
          </div>}
          {preview?.review && <label className="flex items-start gap-2 text-xs leading-relaxed">
            <input className="accent-bambu-500 mt-1" data-testid="series-review" type="checkbox" checked={confirmed}
              onChange={event => setConfirmed(event.target.checked)} />
            {t(preview.net > item.label_weight ? "series.larger" : "series.check")}
          </label>}
        </>}
        {error && <p role="alert" className="text-xs text-red-600 dark:text-red-300">{t("series.error")}</p>}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-semibold">
          <button type="button" className="rounded-xl px-3 py-3 bg-slate-100 dark:bg-cockpit-card" disabled={busy}
            onClick={advance} data-testid="series-skip">{t("series.skip")}</button>
          <button type="submit" className="rounded-xl px-3 py-3 bg-bambu-500 text-black disabled:opacity-50"
            data-testid="series-save" disabled={disabled}>{t("series.next")}</button>
        </div>
      </form> : <div data-testid="series-result" className="space-y-2">
        <p className="font-semibold">{t("series.total")} · {delta(saved.reduce((sum, s) => sum + Math.round(s.change * 100), 0) / 100)}</p>
        <ol className="space-y-1 text-xs">{saved.map(s => <li key={s.spool.id} className="[overflow-wrap:anywhere]">
          #{s.spool.id} · {s.spool.color_name} · <strong>{delta(s.change)}</strong>
        </li>)}</ol>
      </div>}
      <button type="button" className="w-full py-2 text-sm font-medium underline" disabled={busy}
        onClick={close} data-testid="series-close">{t(item ? "series.stop" : "series.close")}</button>
    </div>
  </Modal>;
}
