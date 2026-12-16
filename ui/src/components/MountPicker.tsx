import { useState } from "react";
import { useAppStore } from "../store/useAppStore";
import { mountOptions } from "../standalone/slotCheck";
import type { SlotView, Spool } from "../types/domain";

export function MountPicker({ slot, assign, busy }: { slot: SlotView; assign: (spool: Spool) => void; busy: boolean }) {
  const t = useAppStore(s => s.t);
  const spools = useAppStore(s => s.spools);
  const slots = useAppStore(s => s.slots);
  const online = useAppStore(s => s.live.online);
  const [query, setQuery] = useState("");
  const [free, setFree] = useState(false);
  const current = slots.find(sl => sl.ams_id === slot.ams_id && sl.slot_id === slot.slot_id);
  if (!current) return <p role="alert">{t("mount.moved")}</p>;
  const options = mountOptions(current, spools, slots, online, query, free);
  return <div className="space-y-2">
    <input type="search" autoComplete="off" className="w-full p-3 text-sm rounded-xl bg-slate-100 dark:bg-cockpit-card"
      data-testid="mount-search" value={query} onChange={event => setQuery(event.target.value)}
      placeholder={t("spools.search_placeholder")} aria-label={t("spools.search_placeholder")} />
    <label className="flex items-center gap-2 text-xs py-1">
      <input type="checkbox" className="accent-bambu-500" checked={free} onChange={e => setFree(e.target.checked)}
        data-testid="mount-free" />
      {t("mount.free")} · {options.length}
    </label>
    {!options.length && <p className="py-3 text-xs">{t("mount.empty")}</p>}
    <div className="space-y-2 max-h-80 overflow-y-auto">
      {options.map(({ sp, from, current: same, issue, identified, rgb, match, locked }) => {
        const warnings = [
          from && !same && t(locked ? "mount.locked" : "mount.move") + " " + from,
          issue && t(issue), sp.dryer_active && t("mount.drying"), sp.remaining_g <= 0 && t("mount.depleted"),
        ].filter(Boolean);
        const shade = (sp.rgba || sp.hex || "").replace(/^#/, "").slice(0, 6);
        return <button key={sp.id} type="button" disabled={busy} data-testid="mount-roll" data-roll-id={sp.id}
          className="w-full flex items-start gap-3 p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card hover:border-bambu-500 border border-slate-200 dark:border-cockpit-border text-left"
          onClick={() => {
            if (warnings.length && !window.confirm([...warnings, t("mount.confirm") + " " + current.title + "?"].join("\n"))) return;
            assign(sp);
          }}>
          <span className="w-6 h-6 rounded-full border border-white/20 shrink-0" style={{ backgroundColor: "#" + shade }} />
          <span className="min-w-0 text-xs space-y-0.5 [overflow-wrap:anywhere]">
            <strong className="block text-sm">{sp.brand} {sp.material} {sp.subtype} — {sp.color_name}</strong>
            <span className="block text-slate-600 dark:text-slate-400 font-mono">
              #{sp.id} · {Math.round(sp.remaining_g)} g / {Math.round(sp.label_weight)} g
            </span>
            {sp.storage_location && <span className="block">{sp.storage_location}</span>}
            {same && <span className="block font-semibold">{t("mount.this")}</span>}
            {!issue && (identified || match) && <span className="block text-emerald-700 dark:text-emerald-400">
              {t(identified ? "mount.tag" : rgb ? "mount.shade" : "mount.match")}
            </span>}
            {warnings.length > 0 && <span className="block text-amber-700 dark:text-amber-300">{warnings.join(" · ")}</span>}
          </span>
        </button>;
      })}
    </div>
  </div>;
}
