import { useEffect, useState } from "react";
import { Radio } from "lucide-react";
import { useAppStore } from "../store/useAppStore";

/** Replaying a cached frame must not reset the clock after an outage. */
export function ReportAge({ stamp }: { stamp: number }) {
  const t = useAppStore(s => s.t);
  const language = useAppStore(s => s.settings.language);
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => tick(n => n + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const date = new Date(stamp);
  if (stamp <= 0 || !Number.isFinite(date.getTime())) return null;
  const now = Date.now();
  const seconds = Math.max(0, Math.floor((now - stamp) / 1000));
  const age = stamp > now + 5000 ? t("link.clock")
    : seconds < 60 ? seconds + " s"
    : seconds < 3600 ? Math.floor(seconds / 60) + " min"
    : seconds < 86400 ? Math.floor(seconds / 3600) + " h"
    : Math.floor(seconds / 86400) + " d";
  const label = t("link.last") + " • " + date.toLocaleString(language === "pl" ? "pl-PL" : "en-GB");
  return <time data-testid="last-printer-report" dateTime={date.toISOString()} title={label}
    aria-label={label} className="inline-flex items-center gap-1 text-[11px] font-medium tabular-nums text-slate-500 dark:text-cockpit-muted">
    <Radio aria-hidden="true" size={13} />{t("link.reading")} · {age}
  </time>;
}
