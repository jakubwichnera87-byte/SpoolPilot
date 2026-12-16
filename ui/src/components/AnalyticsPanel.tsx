import React, { useEffect, useMemo, useState } from "react";
import {
  BarChart3,
  CheckCircle2,
  Clock,
  Disc3,
  Flame,
  Gauge,
  Moon,
  Package,
  Palette,
  Repeat,
  Trophy,
  TrendingDown,
  TrendingUp,
  Zap,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";
import {
  computeLocalRichAnalytics,
  type AnalyticsPayload,
} from "../standalone/analyticsLocal";
import type { I18nKey } from "../i18n";

type PeriodOption = 7 | 30 | 90 | 0;

function formatDurationShort(sec: number): string {
  const s = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
}

function DeltaPill({ pct }: { pct: number | null | undefined }) {
  if (pct === null || pct === undefined || Number.isNaN(pct)) return null;
  const up = pct >= 0;
  return (
    <span
      className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-md text-[10px] font-mono font-bold ${
        up ? "bg-emerald-500/15 text-emerald-400" : "bg-amber-500/15 text-amber-400"
      }`}
    >
      {up ? <TrendingUp className="w-2.5 h-2.5" /> : <TrendingDown className="w-2.5 h-2.5" />}
      {up ? "+" : ""}
      {pct}%
    </span>
  );
}

export const AnalyticsPanel: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const prints = useAppStore((s) => s.prints);
  const spools = useAppStore((s) => s.spools);
  const archivedSpools = useAppStore((s) => s.archivedSpools);
  const dryingLogs = useAppStore((s) => s.dryingLogs);
  const settings = useAppStore((s) => s.settings);
  const transportMode = useAppStore((s) => s.transportMode);

  const [days, setDays] = useState<PeriodOption>(0);
  const [serverData, setServerData] = useState<AnalyticsPayload | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (transportMode === "android_standalone") {
      setServerData(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    const qs = days > 0 ? `?days=${days}` : "";
    apiClient
      .request<AnalyticsPayload>(`/api/analytics${qs}`)
      .then((res) => {
        if (!cancelled) setServerData(res);
      })
      .catch(() => {
        if (!cancelled) setServerData(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [days, transportMode]);

  const localData = useMemo(
    () =>
      computeLocalRichAnalytics({
        prints,
        spools,
        archivedSpools,
        dryingLogs,
        settings,
        days,
      }),
    [prints, spools, archivedSpools, dryingLogs, settings, days],
  );

  const data: AnalyticsPayload = serverData ?? localData;
  const currency = settings.currency || "PLN";

  const summary = data.summary ?? localData.summary!;
  const waste = data.waste ?? localData.waste!;
  const daily14d = data.daily_14d ?? localData.daily_14d ?? [];
  const monthly = data.monthly ?? localData.monthly ?? [];
  const byMaterial = data.by_material ?? localData.by_material ?? [];
  const byColor = data.by_color ?? localData.by_color ?? [];
  const bySpool = data.by_spool ?? localData.by_spool ?? [];
  const byBrand = data.by_brand ?? localData.by_brand ?? [];
  const byWeekday = data.by_weekday ?? localData.by_weekday ?? [0, 0, 0, 0, 0, 0, 0];
  const byWeekdayGrams = data.by_weekday_grams ?? localData.by_weekday_grams ?? [0, 0, 0, 0, 0, 0, 0];
  const byHourBlocks = data.by_hour_blocks ?? localData.by_hour_blocks ?? [0, 0, 0, 0];
  const sizeBuckets = data.size_buckets ?? localData.size_buckets ?? [];
  const durBuckets = data.duration_buckets ?? localData.duration_buckets ?? [];
  const multicolor = data.multicolor ?? localData.multicolor!;
  const streaks = data.streaks ?? localData.streaks!;
  const mom = data.mom_comparison ?? localData.mom_comparison!;
  const eff = data.efficiency ?? localData.efficiency!;
  const records = data.records ?? localData.records!;
  const invHealth = data.inventory_health ?? localData.inventory_health!;
  const invVal = data.inventory_valuation ?? localData.inventory_valuation!;
  const dryingStats = data.drying_stats ?? localData.drying_stats!;

  const totalGrams = Number(summary.total_grams || 0);
  const totalHours = Number(summary.total_hours || 0);
  const totalFinished = Number(summary.total_finished || 0);
  const filCost = Number(summary.filament_cost_pln || 0);
  const enCost = Number(summary.energy_cost_pln || 0);
  const combCost = Number(summary.combined_cost_pln || filCost + enCost);
  const enKwh = Number(summary.energy_kwh || 0);
  const successRate = Number(summary.success_rate_pct ?? 100);
  const estMeters = Number(summary.estimated_meters ?? localData.summary?.estimated_meters ?? 0);
  const spoolEquiv = Number(summary.spool_equivalents_1kg ?? Math.round((totalGrams / 1000) * 100) / 100);

  const dayKeys: I18nKey[] = [
    "an.days_short_0",
    "an.days_short_1",
    "an.days_short_2",
    "an.days_short_3",
    "an.days_short_4",
    "an.days_short_5",
    "an.days_short_6",
  ];
  const todDefs: Array<{ idx: number; label: string; color: string }> = [
    { idx: 0, label: t("an.tod_night"), color: "bg-indigo-500" },
    { idx: 1, label: t("an.tod_morning"), color: "bg-amber-400" },
    { idx: 2, label: t("an.tod_afternoon"), color: "bg-sky-400" },
    { idx: 3, label: t("an.tod_evening"), color: "bg-violet-500" },
  ];
  const todTotal = byHourBlocks.reduce((a, b) => a + b, 0);
  const maxWeekdayG = Math.max(1, ...byWeekdayGrams);

  return (
    <div className="space-y-4" data-testid="analytics-deep-panel">
      {/* Period Selector Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div
          data-testid="analytics-period-filter"
          className="inline-flex p-1 rounded-xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border"
        >
          {(
            [
              { d: 7 as PeriodOption, key: "an.period_7d" as I18nKey },
              { d: 30 as PeriodOption, key: "an.period_30d" as I18nKey },
              { d: 90 as PeriodOption, key: "an.period_90d" as I18nKey },
              { d: 0 as PeriodOption, key: "an.period_all" as I18nKey },
            ] as const
          ).map((p) => (
            <button
              key={p.d}
              type="button"
              data-testid={`analytics-period-${p.d}`}
              onClick={() => setDays(p.d)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                days === p.d
                  ? "bg-bambu-500 text-white"
                  : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-white/5"
              }`}
            >
              {t(p.key)}
            </button>
          ))}
        </div>
        {loading && <span className="text-[11px] font-mono text-slate-400">{t("status.syncing")}</span>}
      </div>

      {/* 8-Card Executive KPI Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3" data-testid="analytics-kpi-grid">
        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Disc3 className="w-3.5 h-3.5 text-bambu-500" />
            {t("hist.analytics_filament_cost")}
          </div>
          <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">
            {filCost.toFixed(2)} {currency}
          </div>
          <div className="mt-0.5 text-[11px] font-mono text-slate-400">
            {eff.fil_share_pct ?? 100}% • {(eff.cost_per_gram_pln ?? 0).toFixed(3)} {currency}/g
          </div>
        </div>

        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Zap className="w-3.5 h-3.5 text-amber-400" />
            {t("an.kpi_energy")}
          </div>
          <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">
            {enCost.toFixed(2)} {currency}
          </div>
          <div className="mt-0.5 text-[11px] font-mono text-slate-400">
            {enKwh.toFixed(2)} kWh ({eff.energy_share_pct ?? 0}%)
          </div>
        </div>

        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <BarChart3 className="w-3.5 h-3.5 text-sky-400" />
            {t("hist.analytics_combined_cost")}
          </div>
          <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">
            {combCost.toFixed(2)} {currency}
          </div>
          <div className="mt-0.5 text-[11px] font-mono text-slate-400">
            {(eff.cost_per_hour_pln ?? 0).toFixed(2)} {currency}/h
          </div>
        </div>

        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
            {t("an.kpi_success_rate")}
          </div>
          <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">{successRate.toFixed(1)}%</div>
          <div className="mt-0.5 text-[11px] font-mono text-slate-400">
            ✓{summary.completed_count ?? 0} • ✕{(summary.failed_count ?? 0) + (summary.cancelled_count ?? 0)} / {totalFinished}
          </div>
        </div>

        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Disc3 className="w-3.5 h-3.5 text-emerald-400" />
            {t("an.kpi_filament")}
          </div>
          <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">
            {totalGrams >= 1000 ? `${(totalGrams / 1000).toFixed(2)} kg` : `${Math.round(totalGrams)} g`}
          </div>
          <div className="mt-0.5 text-[11px] font-mono text-slate-400">
            {spoolEquiv.toFixed(2)} {t("an.spools_equiv")}
          </div>
        </div>

        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Clock className="w-3.5 h-3.5 text-violet-400" />
            {t("an.kpi_print_time")}
          </div>
          <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">
            {totalHours.toFixed(1)} h
          </div>
          <div className="mt-0.5 text-[11px] font-mono text-slate-400">
            {(totalHours / 24).toFixed(1)} d • {t("an.duty_cycle")}: {eff.duty_cycle_pct ?? 0}%
          </div>
        </div>

        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <BarChart3 className="w-3.5 h-3.5 text-teal-400" />
            {t("an.kpi_avg_print")}
          </div>
          <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">
            {Math.round(Number(summary.avg_grams_per_print || 0))} g
          </div>
          <div className="mt-0.5 text-[11px] font-mono text-slate-400">
            {Math.round(Number(summary.avg_minutes_per_print || 0))} min • {(eff.avg_cost_per_print_pln ?? 0).toFixed(2)} {currency}
          </div>
        </div>

        <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Gauge className="w-3.5 h-3.5 text-orange-400" />
            {t("an.kpi_burn_rate")}
          </div>
          <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">
            {(eff.grams_per_hour_avg ?? 0).toFixed(1)} g/h
          </div>
          <div className="mt-0.5 text-[11px] font-mono text-slate-400">
            ~{Math.round(estMeters)} {t("an.meters_est")} • {Math.round(streaks.grams_per_week || 0)} {t("work.weekly")}
          </div>
        </div>
      </div>

      {/* 30-Day Month-over-Month Trend Comparison */}
      <div
        data-testid="analytics-mom-strip"
        className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
      >
        <h3 className="font-bold text-sm">{t("an.mom_title")}</h3>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("an.mom_grams")}</span>
              <DeltaPill pct={mom.grams_delta_pct} />
            </div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums">{Math.round(mom.cur_30d_grams)} g</div>
            <div className="text-[10px] font-mono text-slate-400">{t("work.prev")} · {Math.round(mom.prev_30d_grams)} g</div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("an.mom_prints")}</span>
              <DeltaPill pct={mom.prints_delta_pct} />
            </div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums">{mom.cur_30d_prints}</div>
            <div className="text-[10px] font-mono text-slate-400">{t("work.prev")} · {mom.prev_30d_prints}</div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("an.mom_hours")}</span>
              <DeltaPill pct={mom.hours_delta_pct} />
            </div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums">{mom.cur_30d_hours.toFixed(1)} h</div>
            <div className="text-[10px] font-mono text-slate-400">{t("work.prev")} · {mom.prev_30d_hours.toFixed(1)} h</div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("an.mom_cost")}</span>
              <DeltaPill pct={mom.cost_delta_pct} />
            </div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums">
              {mom.cur_30d_cost_pln.toFixed(2)} {currency}
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              {t("work.prev")} · {mom.prev_30d_cost_pln.toFixed(2)} {currency}
            </div>
          </div>
        </div>
      </div>

      {/* Filament Waste & Scrap KPI Strip (preserves data-testid for E2E) */}
      <div
        data-testid="analytics-waste-strip"
        className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
      >
        <h3 className="font-bold text-sm">{t("hist.analytics_waste")}</h3>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("hist.analytics_purge")}</div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums">
              {Number(waste.completed_purge_grams ?? 0).toFixed(1)} g
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("hist.analytics_scrap")}</div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums text-amber-400">
              {Number(waste.failed_scrap_grams ?? 0).toFixed(1)} g
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("hist.analytics_waste_pct")}</div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums">
              {Number(waste.waste_pct ?? 0).toFixed(1)}%
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("hist.analytics_scrap_cost")}</div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums text-red-400">
              {Number(waste.total_waste_cost_pln ?? 0).toFixed(2)} {currency}
            </div>
          </div>
        </div>
      </div>

      {/* Inventory Valuation & Health */}
      <div
        data-testid="analytics-inventory-card"
        className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-bold text-sm flex items-center gap-2">
            <Package className="w-4 h-4 text-bambu-500" />
            {t("an.inv_title")}
          </h3>
          {dryingStats.total_sessions > 0 && (
            <span className="text-[11px] font-mono text-amber-400">
              {t("an.drying_summary")}: {dryingStats.total_sessions} ({dryingStats.total_hours} h)
            </span>
          )}
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs">
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.inv_stock_val")}</div>
            <div className="mt-1 font-mono font-bold text-sm text-emerald-400 tabular-nums">
              {invVal.total_remaining_value_pln.toFixed(0)} {currency}
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              {(invHealth.total_stock_g / 1000).toFixed(2)} kg
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.inv_purchased_val")}</div>
            <div className="mt-1 font-mono font-bold text-sm tabular-nums">
              {invVal.total_purchased_value_pln.toFixed(0)} {currency}
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              {t("an.inv_consumed_val")}: {invVal.consumed_value_pln.toFixed(0)}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.inv_avg_price")}</div>
            <div className="mt-1 font-mono font-bold text-sm tabular-nums">
              {invVal.avg_price_per_kg.toFixed(1)} {currency}
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              {t("an.inv_avg_fill")}: {(invVal.avg_spool_fill_pct ?? invHealth.avg_spool_fill_pct ?? 0).toFixed(0)}%
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.inv_runway")}</div>
            <div className="mt-1 font-mono font-bold text-sm text-sky-400 tabular-nums">
              {invHealth.runway_weeks !== null ? `${invHealth.runway_weeks} ${t("an.inv_weeks")}` : "—"}
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              {Math.round(streaks.grams_per_week || 0)} {t("work.weekly")}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.inv_active_arch")}</div>
            <div className="mt-1 font-mono font-bold text-sm tabular-nums">
              {invVal.active_spools_count} / {invVal.archived_spools_count}
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              {t("work.refill")} · {invVal.refill_spools_count}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.inv_low_wet")}</div>
            <div className="mt-1 font-mono font-bold text-sm tabular-nums">
              <span className={invVal.low_spools_count > 0 ? "text-amber-400" : ""}>{invVal.low_spools_count}</span>
              {" / "}
              <span className={invVal.wet_spools_count > 0 ? "text-sky-400" : ""}>{invVal.wet_spools_count}</span>
            </div>
          </div>
        </div>
      </div>

      {/* Personal Records & Streaks */}
      <div
        data-testid="analytics-records-card"
        className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
      >
        <h3 className="font-bold text-sm flex items-center gap-2">
          <Trophy className="w-4 h-4 text-amber-400" />
          {t("an.records_title")}
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.rec_longest")}</div>
            <div className="mt-1 font-mono font-bold text-sm text-violet-400">
              {records.longest ? formatDurationShort(records.longest.duration_seconds) : "—"}
            </div>
            <div className="text-[11px] text-slate-400 truncate">{records.longest?.title || "—"}</div>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.rec_heaviest")}</div>
            <div className="mt-1 font-mono font-bold text-sm text-bambu-400">
              {records.heaviest ? `${records.heaviest.grams} g` : "—"}
            </div>
            <div className="text-[11px] text-slate-400 truncate">{records.heaviest?.title || "—"}</div>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.rec_costliest")}</div>
            <div className="mt-1 font-mono font-bold text-sm text-amber-400">
              {records.most_expensive ? `${records.most_expensive.total_cost_pln.toFixed(2)} ${currency}` : "—"}
            </div>
            <div className="text-[11px] text-slate-400 truncate">{records.most_expensive?.title || "—"}</div>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.rec_busiest_day")}</div>
            <div className="mt-1 font-mono font-bold text-sm text-sky-400">
              {records.busiest_day ? `${Math.round(records.busiest_day.grams)} g` : "—"}
            </div>
            <div className="text-[11px] font-mono text-slate-400">
              {records.busiest_day
                ? `${records.busiest_day.day} (${records.busiest_day.prints_count}×)`
                : "—"}
            </div>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400 flex items-center gap-1">
              <Flame className="w-3 h-3 text-orange-400" />
              {t("an.rec_streak_days")}
            </div>
            <div className="mt-1 font-mono font-bold text-sm tabular-nums">
              {streaks.current_days} d ({t("an.rec_best")}: {streaks.best_days} d)
            </div>
            <div className="text-[11px] font-mono text-slate-400">{t("work.days")} · {streaks.active_days}</div>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400 flex items-center gap-1">
              <CheckCircle2 className="w-3 h-3 text-emerald-400" />
              {t("an.rec_streak_ok")}
            </div>
            <div className="mt-1 font-mono font-bold text-sm text-emerald-400 tabular-nums">
              {streaks.current_ok_prints ?? 0} ({t("an.rec_best")}: {streaks.best_ok_prints ?? 0})
            </div>
            <div className="text-[11px] font-mono text-slate-400">
              {t("an.rec_cur")} / {t("an.rec_best")}
            </div>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.rec_fastest")}</div>
            <div className="mt-1 font-mono font-bold text-sm text-teal-400">
              {records.fastest_throughput ? `${records.fastest_throughput.grams_per_hour} g/h` : "—"}
            </div>
            <div className="text-[11px] text-slate-400 truncate">
              {records.fastest_throughput?.title || "—"}
            </div>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="text-slate-400">{t("an.rec_economical")}</div>
            <div className="mt-1 font-mono font-bold text-sm text-emerald-400">
              {records.most_economical
                ? `${records.most_economical.cost_per_gram_pln.toFixed(3)} ${currency}/g`
                : "—"}
            </div>
            <div className="text-[11px] text-slate-400 truncate">
              {records.most_economical?.title || "—"}
            </div>
          </div>
        </div>
      </div>

      {/* Charts Row: Daily 14d + Monthly 12m */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div
          data-testid="analytics-daily-14d"
          className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
        >
          <h3 className="font-bold text-sm">{t("hist.analytics_daily_14d")}</h3>
          {daily14d.length > 0 ? (
            <div className="flex items-end gap-1.5 h-36 pt-4 overflow-x-auto">
              {daily14d.map((row) => {
                const maxG = Math.max(1, ...daily14d.map((r) => Number(r.grams || 0)));
                const hPct = Math.max(6, Math.round((Number(row.grams || 0) / maxG) * 100));
                const shortDay = String(row.day || "").slice(5);
                return (
                  <div
                    key={row.day}
                    className="flex-1 min-w-[24px] h-full flex flex-col items-center justify-end gap-1"
                    title={`${row.day}: ${row.grams} g (${row.prints_count ?? 1})`}
                  >
                    <span className="text-[9px] font-mono text-slate-400 tabular-nums">
                      {row.grams > 0 ? `${Math.round(row.grams)}g` : ""}
                    </span>
                    <div className="w-full max-w-[28px] flex-1 flex items-end">
                      <div
                        className="w-full rounded-t-md bg-bambu-500/80 hover:bg-bambu-400 transition-all"
                        style={{ height: `${hPct}%` }}
                      />
                    </div>
                    <span className="text-[9px] font-mono text-slate-500 dark:text-slate-400">{shortDay}</span>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-xs text-slate-400 py-4 text-center">{t("an.no_data_period")}</div>
          )}
        </div>

        <div
          data-testid="analytics-monthly-12m"
          className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
        >
          <h3 className="font-bold text-sm">{t("an.monthly_title")}</h3>
          {monthly.length > 0 ? (
            <div className="flex items-end gap-2 h-36 pt-4 overflow-x-auto">
              {monthly.map((row) => {
                const maxG = Math.max(1, ...monthly.map((r) => Number(r.grams || 0)));
                const hPct = Math.max(8, Math.round((Number(row.grams || 0) / maxG) * 100));
                return (
                  <div
                    key={row.month}
                    className="flex-1 min-w-[34px] h-full flex flex-col items-center justify-end gap-1"
                    title={`${row.month}: ${row.grams} g • ${row.prints_count} prints`}
                  >
                    <span className="text-[9px] font-mono text-slate-400 tabular-nums">
                      {row.grams >= 1000 ? `${(row.grams / 1000).toFixed(1)}kg` : `${Math.round(row.grams)}g`}
                    </span>
                    <div className="w-full max-w-[32px] flex-1 flex items-end">
                      <div
                        className="w-full rounded-t-md bg-sky-500/80 hover:bg-sky-400 transition-all"
                        style={{ height: `${hPct}%` }}
                      />
                    </div>
                    <span className="text-[9px] font-mono text-slate-500 dark:text-slate-400">
                      {String(row.month || "").slice(2)}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-xs text-slate-400 py-4 text-center">{t("an.no_data_period")}</div>
          )}
        </div>
      </div>

      {/* Printing Rhythm: Weekday + Time-of-Day / Night G12 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div
          data-testid="analytics-weekday-chart"
          className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
        >
          <h3 className="font-bold text-sm">{t("an.weekday_title")}</h3>
          <div className="grid grid-cols-7 gap-2 h-32 pt-3 items-end">
            {dayKeys.map((dk, idx) => {
              const g = byWeekdayGrams[idx] ?? 0;
              const cnt = byWeekday[idx] ?? 0;
              const hPct = Math.max(8, Math.round((g / maxWeekdayG) * 100));
              return (
                <div
                  key={dk}
                  className="h-full flex flex-col items-center justify-end gap-1"
                  title={`${t(dk)}: ${Math.round(g)} g (${cnt})`}
                >
                  <span className="text-[10px] font-mono text-slate-400 tabular-nums">{cnt}</span>
                  <div className="w-full max-w-[28px] flex-1 flex items-end">
                    <div
                      className="w-full rounded-t-md bg-violet-500/80 hover:bg-violet-400 transition-all"
                      style={{ height: `${hPct}%` }}
                    />
                  </div>
                  <span className="text-[10px] font-mono text-slate-400">{t(dk)}</span>
                </div>
              );
            })}
          </div>
        </div>

        <div
          data-testid="analytics-time-of-day"
          className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-bold text-sm flex items-center gap-1.5">
              <Moon className="w-4 h-4 text-indigo-400" />
              {t("an.time_of_day_title")}
            </h3>
            <span className="text-[11px] font-mono text-indigo-400">
              {t("an.night_share")}: {eff.night_prints_share_pct ?? 0}%
            </span>
          </div>
          <div className="space-y-2.5">
            {todDefs.map((b) => {
              const cnt = byHourBlocks[b.idx] ?? 0;
              const pct = todTotal > 0 ? Math.round((cnt / todTotal) * 100) : 0;
              return (
                <div key={b.idx} className="space-y-1">
                  <div className="flex justify-between text-xs font-mono">
                    <span>{b.label}</span>
                    <span>
                      {cnt} ({pct}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-200 dark:bg-cockpit-card overflow-hidden">
                    <div className={`h-full rounded-full ${b.color}`} style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
          {(eff.est_night_tariff_savings_pln ?? 0) > 0 && (
            <div className="pt-1 text-[11px] font-mono text-emerald-400">
              ⚡ {t("an.night_savings")}: ~{eff.est_night_tariff_savings_pln.toFixed(2)} {currency}
            </div>
          )}
        </div>
      </div>

      {/* Print Size & Duration Distribution + Single vs Multicolor */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4" data-testid="analytics-distributions">
        <div className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2.5">
          <h3 className="font-bold text-sm">{t("an.size_buckets")}</h3>
          {sizeBuckets.map((b) => (
            <div key={b.key} className="space-y-1">
              <div className="flex justify-between text-xs font-mono">
                <span>{b.label}</span>
                <span>
                  {b.count} ({b.pct}%)
                </span>
              </div>
              <div className="h-2 rounded-full bg-slate-200 dark:bg-cockpit-card overflow-hidden">
                <div className="h-full rounded-full bg-emerald-500" style={{ width: `${Math.min(100, b.pct)}%` }} />
              </div>
            </div>
          ))}
        </div>

        <div className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2.5">
          <h3 className="font-bold text-sm">{t("an.dur_buckets")}</h3>
          {durBuckets.map((b) => (
            <div key={b.key} className="space-y-1">
              <div className="flex justify-between text-xs font-mono">
                <span>{b.label}</span>
                <span>
                  {b.count} ({b.pct}%)
                </span>
              </div>
              <div className="h-2 rounded-full bg-slate-200 dark:bg-cockpit-card overflow-hidden">
                <div className="h-full rounded-full bg-sky-500" style={{ width: `${Math.min(100, b.pct)}%` }} />
              </div>
            </div>
          ))}
        </div>

        <div className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
          <h3 className="font-bold text-sm flex items-center gap-1.5">
            <Palette className="w-4 h-4 text-pink-400" />
            {t("an.multicolor_title")}
          </h3>
          <div className="space-y-2 text-xs font-mono">
            <div className="flex justify-between">
              <span>{t("an.single_color")}</span>
              <span>
                {multicolor.single_count} ({(100 - multicolor.multi_pct).toFixed(1)}%)
              </span>
            </div>
            <div className="flex justify-between text-pink-400">
              <span>{t("an.multi_color")}</span>
              <span>
                {multicolor.multi_count} ({multicolor.multi_pct.toFixed(1)}%)
              </span>
            </div>
            <div className="h-3 rounded-full bg-slate-200 dark:bg-cockpit-card overflow-hidden flex">
              <div
                className="h-full bg-bambu-500"
                style={{ width: `${Math.max(0, 100 - multicolor.multi_pct)}%` }}
              />
              <div className="h-full bg-pink-500" style={{ width: `${multicolor.multi_pct}%` }} />
            </div>
            {multicolor.multi_count > 0 && (
              <div className="text-[11px] text-slate-400 pt-1">
                {t("work.max")} {multicolor.max_colors} • {t("work.avg")} {multicolor.avg_colors_in_multi}
              </div>
            )}
          </div>
          {records.top_repeated && records.top_repeated.length > 0 && (
            <div className="pt-2 border-t border-slate-200 dark:border-cockpit-border space-y-1">
              <div className="text-[11px] font-semibold text-slate-400 flex items-center gap-1">
                <Repeat className="w-3 h-3" />
                {t("an.top_repeated")}
              </div>
              {records.top_repeated.slice(0, 3).map((rep) => (
                <div key={rep.title} className="flex justify-between text-[11px] font-mono gap-2">
                  <span className="truncate text-slate-300">{rep.title}</span>
                  <span className="shrink-0 text-bambu-400">
                    {rep.count}× ({Math.round(rep.grams)}g)
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Material, Top Colors & Top Spools / Brands */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
          <h3 className="font-bold text-sm">{t("hist.analytics_by_material")}</h3>
          {byMaterial.length > 0 ? (
            <div className="space-y-2.5">
              {byMaterial.map((m) => {
                const maxG = Math.max(1, ...byMaterial.map((x) => x.grams || 0));
                const pct = Math.min(100, Math.round(((m.grams || 0) / maxG) * 100));
                return (
                  <div key={m.material} className="space-y-1">
                    <div className="flex justify-between text-xs font-mono">
                      <span className="font-semibold">
                        {m.material}{" "}
                        {m.success_rate_pct !== undefined && (
                          <span className="text-emerald-400 font-normal">({m.success_rate_pct}%)</span>
                        )}
                      </span>
                      <span>
                        {Math.round(m.grams)} g • {m.count}× • {Number(m.cost_pln || 0).toFixed(0)} {currency}
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-200 dark:bg-cockpit-card overflow-hidden">
                      <div className="h-full rounded-full bg-bambu-500" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-xs text-slate-400 py-4 text-center">{t("an.no_data_period")}</div>
          )}
        </div>

        <div
          data-testid="analytics-top-colors"
          className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
        >
          <h3 className="font-bold text-sm">{t("an.top_colors_title")}</h3>
          {byColor.length > 0 ? (
            <div className="space-y-2.5">
              {byColor.slice(0, 6).map((c) => {
                const maxG = Math.max(1, ...byColor.map((x) => x.grams || 0));
                const pct = Math.min(100, Math.round(((c.grams || 0) / maxG) * 100));
                return (
                  <div key={c.name} className="space-y-1">
                    <div className="flex items-center justify-between text-xs font-mono gap-2">
                      <span className="flex items-center gap-2 min-w-0">
                        <span
                          className="w-3 h-3 rounded-full border border-white/20 shrink-0"
                          style={{ backgroundColor: c.hex || "#00AE42" }}
                        />
                        <span className="truncate font-semibold">{c.name}</span>
                      </span>
                      <span className="shrink-0">
                        {Math.round(c.grams)} g ({c.prints_count}×)
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-200 dark:bg-cockpit-card overflow-hidden">
                      <div
                        className="h-full rounded-full"
                        style={{ width: `${pct}%`, backgroundColor: c.hex || "#00AE42" }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-xs text-slate-400 py-4 text-center">{t("an.no_data_period")}</div>
          )}
        </div>
      </div>

      {/* Top Spools & Brand Leaderboard */}
      {(bySpool.length > 0 || byBrand.length > 0) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {bySpool.length > 0 && (
            <div className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2.5">
              <h3 className="font-bold text-sm">{t("an.top_spools_title")}</h3>
              {bySpool.slice(0, 6).map((sp) => (
                <div
                  key={sp.id}
                  className="flex items-center justify-between gap-2 text-xs py-1.5 border-b border-slate-100 dark:border-cockpit-border/50 last:border-0"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className="w-3 h-3 rounded-full border border-white/20 shrink-0"
                      style={{ backgroundColor: sp.hex || "#00AE42" }}
                    />
                    <span className="truncate font-medium">
                      {sp.brand ? `${sp.brand} ` : ""}
                      {sp.material} {sp.subtype} {sp.color_name}
                    </span>
                  </div>
                  <span className="font-mono shrink-0 text-bambu-400">
                    {Math.round(Number(sp.logged_grams_used ?? sp.weight_used ?? 0))} g
                  </span>
                </div>
              ))}
            </div>
          )}

          {byBrand.length > 0 && (
            <div className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2.5">
              <h3 className="font-bold text-sm">{t("an.by_brand_title")}</h3>
              {byBrand.slice(0, 6).map((b) => (
                <div
                  key={b.brand}
                  className="flex items-center justify-between gap-2 text-xs py-1.5 border-b border-slate-100 dark:border-cockpit-border/50 last:border-0"
                >
                  <div className="min-w-0">
                    <div className="font-semibold truncate">{b.brand}</div>
                    <div className="text-[11px] font-mono text-slate-400">
                      {b.active_spools}/{b.spools_count} • ~{b.avg_cost_per_kg.toFixed(0)} {currency}/kg
                    </div>
                  </div>
                  <div className="text-right font-mono shrink-0">
                    <div className="text-bambu-400">{Math.round(b.total_used_g)} g</div>
                    <div className="text-[10px] text-slate-400">
                      {t("work.value")} · {b.stock_value_pln.toFixed(0)} {currency}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
