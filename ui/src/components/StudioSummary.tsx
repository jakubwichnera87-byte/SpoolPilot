/// <reference types="vite/client" />
import license from "../../fflate-LICENSE.txt?raw";
import { useAppStore } from "../store/useAppStore";
import { round2 } from "../standalone/accountingLocal";
import type { StudioPlate } from "../standalone/studioFile";

export function StudioSummary({ plates, selection, select, rate, setRate, busy }: {
  busy: boolean;
  plates: StudioPlate[]; selection: number; select: (n: number) => void; rate: string; setRate: (value: string) => void;
}) {
  const t = useAppStore(s => s.t);
  const picked = plates.find(p => p.plate === selection) ?? plates[0];
  if (!picked) return null;
  const duration = picked.seconds ? Math.ceil(picked.seconds / 60) + " min" : picked.time;
  return <section data-testid="studio-summary" className="space-y-3 rounded-xl p-3 text-left bg-sky-500/5 border border-sky-500/20 text-xs">
    <div className="flex flex-wrap gap-3 justify-between">
      {picked.plate != null && <label className="flex items-center gap-2">{t("gcode.plate_number")}
        <select disabled={busy} data-testid="studio-plate" value={picked.plate} onChange={e => select(Number(e.target.value))}
          className="p-2 rounded-lg bg-white dark:bg-cockpit-card">
          {plates.map(p => <option key={p.plate} value={p.plate}>#{p.plate}</option>)}
        </select>
      </label>}
      <label className="flex items-center gap-2">{t("gcode.material_cost")}
        <input disabled={busy} type="number" step="0.01" min="0" max="100000" data-testid="studio-rate"
          className="w-24 rounded-lg p-2 bg-white dark:bg-cockpit-card" value={rate}
          onChange={e => setRate(e.target.value)} />
      </label>
    </div>
    <div className="flex flex-wrap items-baseline gap-3 font-mono">
      <strong className="text-sm">{picked.grams == null ? "— g" : picked.grams.toFixed(2) + " g"}</strong>
      {picked.grams != null && rate !== "" && Number(rate) >= 0 && Number(rate) <= 100000 &&
        <span>{round2(picked.grams / 1000 * Number(rate)).toFixed(2)} PLN</span>}
      {duration && <span>{duration}</span>}
      {picked.layers && <span>{t("gcode.layers_count")} {picked.layers}</span>}
    </div>
    {picked.strands.map((f,i) => <div key={i} className="flex items-center gap-2 [overflow-wrap:anywhere]">
      <span className="h-3 w-3 rounded-full ring-1 ring-slate-400" style={{ backgroundColor:
        /^#[a-f0-9]{6}([a-f0-9]{2})?$/i.test(f.color) ? f.color : "transparent" }} />
      <span>{f.material} {f.color}</span><span className="ml-auto font-mono shrink-0">{f.grams.toFixed(2)} g</span>
    </div>)}
    <p className="text-slate-500 dark:text-slate-400">{t("gcode.local_hint")}</p>
    <details className="text-[11px] text-slate-500"><summary>fflate · MIT</summary><pre className="whitespace-pre-wrap">{license}</pre></details>
  </section>;
}
