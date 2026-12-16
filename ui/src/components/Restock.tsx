import { useMemo, useState } from "react";
import { SlidersHorizontal, ShoppingCart, Plus, PackageCheck } from "lucide-react";
import { Modal } from "./Modal";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";
import { defaultReserve, orderFromSpool, restockSuggestions, validateLimits } from "../standalone/restock";
import type { Spool } from "../types/domain";

function Limits({ close }: { close: () => void }) {
  const t = useAppStore(s => s.t);
  const settings = useAppStore(s => s.settings);
  const spools = useAppStore(s => s.spools);
  const update = useAppStore(s => s.updateSettings);
  const offline = useAppStore(s => s.transportMode === "android_standalone");
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(
    Object.entries(settings.material_reserves_g || {}).map(([m, n]) => [m, String(n)])));
  const materials = [...new Set([...Object.keys(values), ...spools.map(s => s.material.trim().toUpperCase())])].filter(Boolean).sort();
  const fallback = defaultReserve(settings.low_spool_threshold_g);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);
  const valid = Object.values(values).every(v => v === "" || (/^\d+$/.test(v) && Number(v) <= 50000));
  async function save() {
    if (!valid || saving) return;
    setSaving(true);
    setError(false);
    try {
      const limits = validateLimits(Object.fromEntries(Object.entries(values)
        .filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)])));
      const patch = { material_reserves_g: limits };
      if (offline) {
        await update(patch);
        if (useAppStore.getState().settings.material_reserves_g !== limits) throw new Error("Storage unavailable");
      }
      else {
        const response = await apiClient.request<typeof patch>("/api/settings", { method: "PATCH", body: patch });
        if (!response?.material_reserves_g) throw new Error("Missing material limits");
        useAppStore.setState(s => ({ settings: { ...s.settings, ...patch } }));
        useAppStore.getState().persistSnapshot();
      }
      useAppStore.getState().addToast(t("common.saved"), "success");
      close();
    } catch { setError(true); }
    finally { setSaving(false); }
  }
  return <Modal open onClose={() => { if (!saving) close(); }} title={t("stock.edit")} maxWidthClass="max-w-md">
    <form className="space-y-4 text-sm" onSubmit={e => { e.preventDefault(); void save(); }}>
      <p className="text-xs leading-relaxed">{t("stock.setup")}</p>
      <div className="space-y-2">
        {materials.length === 0 && <p className="text-sm">{t("stock.first")}</p>}
        {materials.map(name => <label key={name} className="flex items-center justify-between gap-2">
          <span className="break-all font-semibold">{name}</span>
          <span className="flex items-center gap-2">
            <input data-testid="stock-threshold" type="number" min={0} max={50000} step={1} inputMode="numeric"
              className="w-24 rounded-lg px-2 py-2 text-right border border-slate-300 dark:border-cockpit-border bg-slate-50 dark:bg-cockpit-card tabular-nums"
              aria-label={name} placeholder={String(fallback)} value={values[name] ?? ""}
              onChange={e => setValues({ ...values, [name]: e.target.value })} />g
          </span>
        </label>)}
      </div>
      <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
        <strong>{t("stock.fallback")} {fallback} g. </strong>{t("stock.fallbackHelp")}
      </p>
      {(!valid || error) && <p className="text-red-600 dark:text-red-300 text-xs" role="alert">{t(!valid ? "stock.invalid" : "stock.error")}</p>}
      <div className="flex justify-end gap-2 text-xs font-semibold">
        <button type="button" className="px-3 py-2.5 rounded-xl border border-slate-400/40" disabled={saving} onClick={close}>{t("common.cancel")}</button>
        <button type="submit" className="px-4 py-2.5 rounded-xl bg-bambu-500 text-black disabled:opacity-50" data-testid="save-thresholds"
          disabled={!valid || saving || !materials.length}>{t("common.save")}</button>
      </div>
    </form>
  </Modal>;
}

export function Restock() {
  const t = useAppStore(s => s.t);
  const settings = useAppStore(s => s.settings);
  const spools = useAppStore(s => s.spools);
  const items = useAppStore(s => s.shoppingItems);
  const [editing, setEditing] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const groups = useMemo(() => restockSuggestions(spools, items, settings), [spools, items, settings]);
  const open = items.filter(item => !item.bought);
  const totals = open.reduce((sum, item) => {
    const n = item.qty ?? item.quantity ?? 1;
    sum.count += n;
    sum.weight += (item.label_weight ?? 1000) * n;
    sum.refills += item.refill_qty ?? (item.is_refill ? n : 0);
    return sum;
  }, { count: 0, weight: 0, refills: 0 });
  async function add(spool: Spool) {
    if (busy) return;
    const state = useAppStore.getState();
    const draft = orderFromSpool(spool);
    setBusy(true);
    try {
      if (state.transportMode === "android_standalone") state.applyLocalShopAdd(draft);
      else {
        await apiClient.request("/api/shopping-list", {
          method: "POST",
          body: { ...draft, color_hex: draft.rgba, op_id: "restock_" + Date.now() + "_" + Math.random().toString(36).slice(2) },
        });
        await state.refreshShopping();
      }
      state.addToast(t("stock.added"), "success");
    } catch { state.addToast(t("common.error"), "error"); }
    finally { setBusy(false); }
  }
  const format = (n: number) => n.toLocaleString(settings.language, { maximumFractionDigits: 2 });
  return <>
    <section className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3" data-testid="restock">
      <header className="flex flex-wrap gap-2 items-center justify-between">
        <h3 className="flex items-center gap-2 text-sm font-bold">
          <ShoppingCart size={16} className="text-bambu-500" />{t("stock.title")}
          <span className="text-slate-500 dark:text-slate-400 tabular-nums">{groups.length}</span>
        </h3>
        <button type="button" data-testid="edit-thresholds" onClick={() => setEditing(true)}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-300 dark:border-cockpit-border text-xs font-semibold">
          <SlidersHorizontal size={14} />{t("stock.edit")}
        </button>
      </header>
      <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">{t("stock.help")}</p>
      {!groups.length && <div className="flex gap-2 text-xs items-center py-1">
        <PackageCheck size={16} className="text-bambu-500" />{t("stock.ready")}
      </div>}
      <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {(showAll ? groups : groups.slice(0, 6)).map(({ key, spool, grams, limit, count }) => {
          const order = orderFromSpool(spool);
          return <div key={key} className="rounded-xl p-3 bg-slate-50 dark:bg-cockpit-card space-y-3 min-w-0" data-testid="restock-item">
            <div className="flex items-center gap-2.5">
              <span className="w-7 h-7 rounded-full shrink-0 border border-slate-400/30" style={{ backgroundColor: "#" + order.rgba.slice(0, 6) }} />
              <div className="text-xs min-w-0">
                <div className="text-sm font-bold break-words">{order.color_name}</div>
                <div className="text-slate-600 dark:text-slate-400 break-words">{order.brand} · {order.material} {order.subtype}</div>
              </div>
            </div>
            <div className="space-y-1">
              <div className="flex flex-wrap items-baseline justify-between gap-x-1 text-xs tabular-nums">
                <strong className="text-amber-800 dark:text-amber-300">{format(grams)} g</strong>
                <span>{t("stock.limit")} {format(limit)} g</span>
              </div>
              <div className="h-1 rounded-full overflow-hidden bg-slate-200 dark:bg-slate-700">
                <div className="h-full bg-amber-500 rounded-full" style={{ width: Math.min(100, 100 * grams / limit) + "%" }} />
              </div>
            </div>
            <div className="flex items-center justify-between flex-wrap gap-2 text-xs">
              <span>{t("stock.rolls")} · {count}</span>
              <button type="button" onClick={() => void add(spool)} disabled={busy} data-testid="restock-add"
                className="inline-flex items-center gap-1 font-semibold rounded-lg px-2 py-2 bg-bambu-500 text-black disabled:opacity-60">
                <Plus size={14} />{t("stock.add")} · {format(order.label_weight)} g
              </button>
            </div>
          </div>;
        })}
      </div>
      {groups.length > 6 && <button type="button" className="text-xs font-semibold underline" onClick={() => setShowAll(!showAll)}>
        {t(showAll ? "stock.more" : "stock.showAll")}
      </button>}
    </section>
    {totals.count > 0 && <dl className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs" data-testid="shopping-summary">
      {([[t("stock.summary"), totals.count], [t("stock.net"), format(totals.weight) + " g"],
         [t("stock.refills"), totals.refills], [t("stock.withSpool"), totals.count - totals.refills]] as const).map(([label, amount]) =>
        <div key={label} className="rounded-xl px-3 py-2 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <dt className="text-slate-600 dark:text-slate-400">{label}</dt>
          <dd className="font-bold text-base tabular-nums">{amount}</dd>
        </div>)}
    </dl>}
    {editing && <Limits close={() => setEditing(false)} />}
  </>;
}
