import { useState } from "react";
import type { BayForecast, SlotForecasts, SlotView } from "../types/domain";
import { useAppStore } from "../store/useAppStore";
import { apiClient, enqueuePendingOp, loadPendingOps } from "../platform/transport";
import { alignActive, bayResult, layerUsed } from "../standalone/slotForecast";

export function BayEstimate({slot,plan,row}: {slot: SlotView; plan: SlotForecasts; row: BayForecast}) {
  const t = useAppStore(s => s.t);
  const used = useAppStore(s => layerUsed(s.live, row));
  const [value,setValue] = useState("");
  const [editing,setEditing] = useState(false);
  const [busy,setBusy] = useState(false);
  const grams = Number(value.trim().replace(",","."));
  const valid = /^\d{1,5}([.,]\d{1,2})?$/.test(value.trim()) && grams <= 10000;
  async function save(g: number | null) {
    const s = useAppStore.getState();
    if (!slot.spool || busy) return;
    setBusy(true);
    try {
      if (s.transportMode === "android_standalone") {
        const next = bayResult(slot,g == null ? "unknown" : "input",g,g);
        if (plan.job || [plan.task,plan.subtask].some(id => id && id !== "0")) {
          enqueuePendingOp("slot_forecast", { printer_serial:plan.serial, slot_id:slot.slot_id, spool_id:slot.spool.id,
            print_data:{task:plan.task, subtask:plan.subtask, job:plan.job, grams:g} });
        }
        const live = {...s.live,slot_forecasts:{...plan,rows:plan.rows.map(r => r.slot_id === row.slot_id ? next : r)}};
        alignActive(live);
        useAppStore.setState({live,pendingOpsCount:loadPendingOps().length});
        s.persistSnapshot(true);
      } else {
        await apiClient.request("/api/slots/forecast",{method:"POST",body:{
          printer_id:s.dashboard?.printer_config?.id, job:plan.job, slot_id:slot.slot_id, spool_id:slot.spool.id, grams:g,
        }});
        await s.refreshAll(true);
      }
      setEditing(false);
    } catch { s.addToast(t("mount.moved"),"error"); }
    finally { setBusy(false); }
  }
  const tone = row.risk === "shortage" ? "bg-red-500/10 text-red-700 dark:text-red-300" :
    row.risk === "risk" || row.source === "conflict" ? "bg-amber-500/10 text-amber-700 dark:text-amber-300" :
      "bg-slate-100 dark:bg-cockpit-card";
  return <section data-testid="bay-forecast" className={"rounded-xl p-2.5 space-y-1.5 text-xs tabular-nums " + tone}>
    {row.planned_g == null ? <p>{t(row.source === "conflict" ? "bay.conflict" : "bay.unknown")}</p> :
      <>
        <div className="flex flex-wrap justify-between gap-1">
          <span>{t("dash.before_print")} {row.before_g} g</span>
          <span>{t("bay.plan")} {row.planned_g} g</span>
        </div>
        {used != null && row.before_g != null && <div data-testid="layer-balance" className="flex flex-wrap justify-between gap-1">
          <span>{t("dash.now_rem")} · G-code</span>
          <span>≈ {Math.max(0, row.before_g - used).toFixed(2)} g</span>
        </div>}
        <div className="flex flex-wrap justify-between gap-1 font-bold">
          <span>{t("dash.after_print")}</span><span>≈ {row.after_g} g</span>
        </div>
        {row.risk === "shortage" && <strong role="alert">{t("bay.short")} {row.shortfall_g} g</strong>}
        {row.risk === "risk" && <strong>{t("bay.low")}</strong>}
        {row.source === "cloud" && <p>Bambu Cloud · AMS</p>}
        {row.source === "profile" && <p>Bambu Cloud · G-code</p>}
        {row.source === "archive" && <p>{t("bay.archive")}</p>}
        {row.source === "cache" && <p>{t("bay.cache")}</p>}
        {row.source === "input" && <p>{t("bay.manual")}</p>}
      </>}
    {slot.spool && ["input","unknown","archive","cache"].includes(row.source) && (editing ?
      <form className="space-y-2" onSubmit={e=>{ e.preventDefault(); if(valid) void save(grams); }}>
        <label className="block">{t("bay.help")}
          <input className="mt-1 p-2 border rounded-lg bg-transparent w-full" inputMode="decimal" value={value}
            onChange={e=>setValue(e.target.value)} aria-label={slot.title+" · "+t("bay.plan")+" (g)"} />
        </label>
        <div className="flex gap-3 flex-wrap">
          <button disabled={busy || !valid} className="font-bold disabled:opacity-40">{t("common.save")}</button>
          {row.source === "input" && <button type="button" disabled={busy} onClick={()=>void save(null)}>{t("bay.clear")}</button>}
          <button type="button" onClick={()=>setEditing(false)}>{t("common.cancel")}</button>
        </div>
      </form> : <button className="underline py-1 font-semibold" onClick={()=>{
        setValue(String(row.planned_g ?? "")); setEditing(true);
      }}>{t("bay.enter")}</button>)}
  </section>;
}
