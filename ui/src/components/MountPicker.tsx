import { useState } from "react";
import { useAppStore } from "../store/useAppStore";
import { matchOrCreateBambuRfidSpool } from "../standalone/rfidAutoAdd";
import { mountOptions, tag, slotReading } from "../standalone/slotCheck";
import type { SlotView, Spool } from "../types/domain";

export function MountPicker({ slot, assign, busy, dryerFeed }: { slot: SlotView; assign: (spool: Spool | null, link?: {link_tag:string;link_uuid:string}, draft?:Omit<Spool,"id">) => void; busy: boolean; dryerFeed?: boolean }) {
  const t = useAppStore(s => s.t);
  const spools = useAppStore(s => s.spools);
  const slots = useAppStore(s => s.slots);
  const online = useAppStore(s => s.live.online);
  const [query, setQuery] = useState("");
  const [free, setFree] = useState(false);
  const lite = useAppStore(s => s.dashboard?.printer_config?.ams_type === "ams_lite" && !s.settings.ignore_ams_rfid);
  const archived = useAppStore(s => s.archivedSpools);
  const current = slots.find(sl => sl.ams_id === slot.ams_id && sl.slot_id === slot.slot_id);
  if (!current) return <p role="alert">{t("mount.moved")}</p>;
  const effectiveCurrent: SlotView =
    dryerFeed === true
      ? { ...current, dryer_feed: { ...(current.dryer_feed || {}), active: true } }
      : dryerFeed === false
        ? { ...current, dryer_feed: null }
        : current;
  const options = mountOptions(effectiveCurrent, spools, slots, online, query, free);
  const reading = online && lite && effectiveCurrent.ams_id === 0 && !effectiveCurrent.dryer_feed?.active ? slotReading(effectiveCurrent) : undefined;
  const ids = [tag(reading?.tag_uid),tag(reading?.tray_uuid)].filter(Boolean);
  const activeMatches = spools.filter(sp => ids.includes(tag(sp.tag_uid)) || ids.includes(tag(sp.tray_uuid)));
  const archivedMatches = archived.filter(sp => ids.includes(tag(sp.tag_uid)) || ids.includes(tag(sp.tray_uuid)));
  const ambiguous = activeMatches.length > 1;
  const archivedOwner = !activeMatches.length && archivedMatches.length > 0;
  const link = ids.length && !activeMatches.length ? {link_tag:tag(reading?.tag_uid),link_uuid:tag(reading?.tray_uuid)} : undefined;
  const create = link && reading?.tray_type && matchOrCreateBambuRfidSpool([],null,{
    ...reading,ams_id:0,slot_id:current.slot_id,tray_type:reading.tray_type,tray_color:reading.tray_color || "808080FF"
  });
  return <div className="space-y-2">
    {ambiguous && <p role="alert">{t("bay.ambiguous")}</p>}
    {archivedOwner && <p role="status" className="p-2.5 text-xs rounded-xl bg-amber-500/10 text-amber-800 dark:text-amber-300">{t("bay.archived_rfid")}</p>}
    {link && <div className="p-3 text-sm rounded-xl bg-bambu-500/10 space-y-2">
      <p>{t("bay.new")}</p>
      {create && create.action === "create_new" && <button type="button" disabled={busy}
        className="font-semibold underline" onClick={()=>assign(null,link,create.draft)}>
        {t("bay.create")} · {create.draft.material} {create.draft.color_name} · {create.draft.remaining_g} g
      </button>}
    </div>}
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
        const blocked = !!ambiguous || !!link && (!!tag(sp.tag_uid) || !!tag(sp.tray_uuid) || issue === "dash.wrong_material") ||
          !!ids.length && !link && !identified;
        const warnings = [
          from && !same && t(locked ? "mount.locked" : "mount.move") + " " + from,
          link ? t("bay.link") : issue && t(issue), sp.dryer_active && t("mount.drying"), sp.remaining_g <= 0 && t("mount.depleted"),
        ].filter(Boolean);
        const shade = (sp.rgba || sp.hex || "").replace(/^#/, "").slice(0, 6);
        return <button key={sp.id} type="button" disabled={busy || blocked} data-testid="mount-roll" data-roll-id={sp.id}
          className="w-full flex items-start gap-3 p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card hover:border-bambu-500 border border-slate-200 dark:border-cockpit-border text-left"
          onClick={() => {
            if (warnings.length && !window.confirm([...warnings, t("mount.confirm") + " " + current.title + "?"].join("\n"))) return;
            assign(sp,link);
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
