import React from "react";
import type { ColorChangeScheduleItem, NextColorChange, SlotView } from "../types/domain";
import { useAppStore } from "../store/useAppStore";

interface ColorTimelineBarProps {
  ncc: NextColorChange;
  remainingMinutes: number;
  currentLayer: number;
  slots: SlotView[];
}

function collapseSameTraySchedule(
  rawSched: ColorChangeScheduleItem[],
  startItem: NextColorChange["start"],
): ColorChangeScheduleItem[] {
  const physKey = (item: { ams_id?: number | null; slot_id?: number | null; slot_label?: string; filament?: number }) => {
    if (item.ams_id != null && item.slot_id != null) return `tray:${item.ams_id}:${item.slot_id}`;
    if (item.slot_label) return `lbl:${item.slot_label}`;
    return `fil:${item.filament ?? 0}`;
  };
  let curKey = startItem ? physKey(startItem) : null;
  const out: ColorChangeScheduleItem[] = [];
  for (const c of rawSched) {
    const k = physKey(c);
    if (curKey && k === curKey) continue;
    out.push(c);
    curKey = k;
  }
  return out;
}

function normalizeHex(raw?: string | null): string {
  const c = String(raw || "").trim();
  if (!c) return "#94a3b8";
  if (c.startsWith("#")) return c.length >= 7 ? c.slice(0, 7) : c;
  if (/^[0-9a-fA-F]{6,8}$/.test(c)) return `#${c.slice(0, 6)}`;
  return c;
}

export const ColorTimelineBar: React.FC<ColorTimelineBarProps> = ({
  ncc,
  remainingMinutes,
  currentLayer,
  slots,
}) => {
  const t = useAppStore((s) => s.t);
  const lang = useAppStore((s) => s.settings.language);
  const isPl = lang === "pl";

  const rawSched = Array.isArray(ncc.schedule) ? ncc.schedule : [];
  const sched = collapseSameTraySchedule(rawSched, ncc.start ?? null);
  if (sched.length === 0 || remainingMinutes <= 0) return null;

  const total = Math.max(
    Number(ncc.total_min || 0),
    remainingMinutes,
    ...sched.map((c) => Number(c.remaining_min) || 0),
    1,
  );
  const slicerCur =
    currentLayer <= 0
      ? total
      : Number(ncc.slicer_rem_cur || 0) > 0
        ? Number(ncc.slicer_rem_cur)
        : Math.min(total, remainingMinutes);

  const items = sched.map((c) => ({
    ...c,
    done:
      Number(c.layer) < currentLayer ||
      (Number(c.layer) === currentLayer && Number(c.remaining_min) >= slicerCur),
  }));
  const upcoming = items.filter((c) => !c.done);

  const pos = (rm: number) => Math.max(0, Math.min(100, ((total - rm) / total) * 100));
  const tf = Number(ncc.time_factor || 0) > 0 ? Number(ncc.time_factor) : 1;

  const etaForChange = (c: ColorChangeScheduleItem): number => {
    const cRem = Number(c.remaining_min || 0);
    if (slicerCur > 0) {
      return Math.max(0, Math.round(remainingMinutes * (Math.max(0, slicerCur - cRem) / slicerCur)));
    }
    return Math.max(0, Math.round(Math.max(0, remainingMinutes - cRem) * tf));
  };

  const formatClock = (realMin: number): string =>
    new Date(Date.now() + Math.max(0, Math.round(realMin)) * 60000).toLocaleTimeString(
      isPl ? "pl-PL" : undefined,
      { hour: "2-digit", minute: "2-digit" },
    );

  const formatDuration = (mRaw: number): string => {
    const m = Math.max(0, Math.round(mRaw));
    if (m < 1) return t("dash.cc_now");
    if (m < 60) return `${m} min`;
    return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`;
  };

  const resolveSpoolName = (c: ColorChangeScheduleItem): string => {
    if (c.ams_id != null && c.slot_id != null) {
      const sl = slots.find((s) => s.ams_id === c.ams_id && s.slot_id === c.slot_id);
      if (sl?.spool) {
        return [sl.spool.material, sl.spool.subtype, sl.spool.color_name].filter(Boolean).join(" ").trim();
      }
    }
    return "";
  };

  // Paint proportional colored segments across 0..100% print duration
  const segs: Array<{ a: number; b: number; col: string }> = [];
  let fromP = 0;
  let curCol = normalizeHex(ncc.start?.color);
  for (const c of items) {
    const p = pos(Number(c.remaining_min));
    if (p > fromP) segs.push({ a: fromP, b: p, col: curCol });
    fromP = p;
    curCol = normalizeHex(c.color);
  }
  segs.push({ a: fromP, b: 100, col: curCol });
  const nowP = currentLayer <= 0 ? 0 : pos(slicerCur);

  const nextEv = upcoming[0] ?? null;
  const hasExactNext =
    nextEv !== null &&
    ncc.minutes !== null &&
    ncc.minutes !== undefined &&
    Number.isFinite(Number(ncc.minutes)) &&
    Number(ncc.layer) === Number(nextEv.layer);
  const nextRealMin = nextEv
    ? hasExactNext
      ? Math.max(0, Number(ncc.minutes))
      : etaForChange(nextEv)
    : 0;

  return (
    <div
      className="mt-2.5 p-3 rounded-xl bg-sky-500/10 border border-sky-500/30 text-xs space-y-2 text-slate-800 dark:text-slate-100"
      data-testid="color-change-timeline"
    >
      {/* Headline: Next change clock time + in X min + slot + spool + layer + count */}
      {nextEv ? (
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="w-3.5 h-3.5 rounded-full border border-slate-400/50 dark:border-white/50 shrink-0"
            style={{ backgroundColor: normalizeHex(nextEv.color) }}
          />
          <span>
            🎨 {t("dash.cc_next")}:{" "}
            <strong className="font-mono text-sm">{formatClock(nextRealMin)}</strong>{" "}
            <span className="text-sky-700 dark:text-sky-300 font-mono">
              ({t("dash.cc_in")} {formatDuration(nextRealMin)})
            </span>{" "}
            →{" "}
            <strong>{nextEv.slot_label || `F${nextEv.filament}`}</strong>
            {resolveSpoolName(nextEv) ? ` ${resolveSpoolName(nextEv)}` : ""}
          </span>
          <span className="ml-auto font-mono text-[11px] text-slate-500 dark:text-slate-400">
            {t("dash.cc_layer")} {nextEv.layer} • {t("dash.cc_left")} {upcoming.length}/{items.length}
          </span>
        </div>
      ) : (
        <div>
          🎨 {t("dash.cc_all_done")} ({items.length})
        </div>
      )}

      {/* Proportional multi-color segment bar with live playhead marker */}
      <div className="relative h-4 rounded-lg overflow-hidden bg-slate-200/80 dark:bg-white/10" data-testid="color-timeline-bar">
        {segs.map((g, idx) => (
          <span
            key={idx}
            style={{
              position: "absolute",
              top: 0,
              bottom: 0,
              left: `${g.a.toFixed(2)}%`,
              width: `${Math.max(0.4, g.b - g.a).toFixed(2)}%`,
              backgroundColor: g.col,
              opacity: g.b <= nowP ? 0.35 : 0.95,
            }}
          />
        ))}
        <span
          style={{
            position: "absolute",
            top: "-1px",
            bottom: "-1px",
            width: "3px",
            marginLeft: "-1px",
            backgroundColor: "#ffffff",
            boxShadow: "0 0 4px #000000",
            left: `${nowP.toFixed(2)}%`,
          }}
        />
      </div>

      {/* Start / Now % / End HH:MM + Pace factor */}
      <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 dark:text-slate-400">
        <span>{t("dash.cc_start")}</span>
        <span>
          {t("dash.cc_now")} {Math.round(nowP)}%
        </span>
        <span>
          {t("dash.cc_end")} {formatClock(remainingMinutes)}
          {Math.abs(tf - 1) >= 0.03
            ? ` (${tf < 1 ? "−" : "+"}${Math.round(Math.abs(tf - 1) * 100)}% ${t("dash.cc_pace")})`
            : ""}
        </span>
      </div>

      {/* Expandable full schedule of upcoming color changes */}
      {upcoming.length > 0 && (
        <details className="pt-1 border-t border-slate-300/60 dark:border-white/10" data-testid="color-timeline-details">
          <summary className="cursor-pointer font-semibold text-sky-700 dark:text-sky-300 hover:text-sky-600 dark:hover:text-sky-200 select-none">
            📋 {t("dash.cc_list")} ({upcoming.length})
          </summary>
          <div className="mt-2 max-h-60 overflow-auto divide-y divide-slate-200/70 dark:divide-white/5 font-mono text-[11px]">
            {upcoming.map((c, idx) => {
              const mReal = idx === 0 && hasExactNext ? nextRealMin : etaForChange(c);
              const spName = resolveSpoolName(c);
              return (
                <div
                  key={`${c.layer}-${c.filament}-${idx}`}
                  className={`grid grid-cols-[54px_82px_74px_1fr] gap-2 items-center py-1.5 ${
                    idx === 0 ? "font-semibold text-slate-900 dark:text-white" : "text-slate-600 dark:text-slate-300"
                  }`}
                >
                  <span>{formatClock(mReal)}</span>
                  <span className="text-slate-500 dark:text-slate-400">
                    {t("dash.cc_in")} {formatDuration(mReal)}
                  </span>
                  <span className="text-slate-500 dark:text-slate-400">
                    {t("dash.cc_layer")} {c.layer}
                  </span>
                  <span className="flex items-center gap-1.5 min-w-0 truncate">
                    <span
                      className="w-2.5 h-2.5 rounded-full border border-slate-400/50 dark:border-white/40 shrink-0"
                      style={{ backgroundColor: normalizeHex(c.color) }}
                    />
                    <span className="truncate">
                      → <strong>{c.slot_label || `F${c.filament}`}</strong>
                      {spName ? ` ${spName}` : ""}
                    </span>
                  </span>
                </div>
              );
            })}
          </div>
        </details>
      )}
    </div>
  );
};
