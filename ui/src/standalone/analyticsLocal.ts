import type { AppSettings, DryingLog, PrintJob, Spool } from "../types/domain";

export interface AnalyticsBucket {
  key: string;
  label: string;
  count: number;
  grams?: number;
  hours?: number;
  pct: number;
}

export interface AnalyticsPayload {
  period_days?: number;
  summary?: {
    period_days?: number;
    total_finished?: number;
    completed_count?: number;
    failed_count?: number;
    cancelled_count?: number;
    success_rate_pct?: number;
    total_grams?: number;
    total_hours?: number;
    estimated_meters?: number;
    spool_equivalents_1kg?: number;
    avg_grams_per_print?: number;
    avg_minutes_per_print?: number;
    filament_cost_pln?: number;
    energy_cost_pln?: number;
    energy_kwh?: number;
    combined_cost_pln?: number;
    cost_per_print_pln?: number;
    cost_per_hour_pln?: number;
    cost_per_gram_pln?: number;
    total_waste_grams?: number;
    waste_pct?: number;
    total_waste_cost_pln?: number;
    failed_scrap_grams?: number;
    completed_purge_grams?: number;
  };
  waste?: {
    total_waste_grams: number;
    failed_scrap_grams: number;
    completed_purge_grams: number;
    total_waste_cost_pln: number;
    waste_pct: number;
  };
  daily_14d?: Array<{ day: string; grams: number; prints_count: number; cost_pln: number }>;
  monthly?: Array<{
    month: string;
    grams: number;
    prints_count: number;
    hours?: number;
    cost_pln?: number;
    energy_pln?: number;
  }>;
  by_material?: Array<{
    material: string;
    grams: number;
    cost_pln: number;
    count: number;
    completed_count?: number;
    success_rate_pct?: number;
  }>;
  by_color?: Array<{
    name: string;
    hex: string;
    grams: number;
    cost_pln: number;
    prints_count: number;
  }>;
  by_spool?: Array<{
    id: number;
    brand?: string;
    material?: string;
    subtype?: string;
    color_name?: string;
    hex?: string;
    logged_grams_used?: number;
    weight_used?: number;
    remaining_g?: number;
    prints_count?: number;
  }>;
  by_brand?: Array<{
    brand: string;
    spools_count: number;
    active_spools: number;
    total_used_g: number;
    remaining_g: number;
    stock_value_pln: number;
    avg_cost_per_kg: number;
  }>;
  by_weekday?: number[];
  by_weekday_grams?: number[];
  by_hour_blocks?: number[];
  size_buckets?: AnalyticsBucket[];
  duration_buckets?: AnalyticsBucket[];
  multicolor?: {
    single_count: number;
    multi_count: number;
    multi_pct: number;
    max_colors: number;
    avg_colors_in_multi: number;
  };
  streaks?: {
    current_days: number;
    best_days: number;
    active_days: number;
    grams_per_week: number;
    trend_pct: number | null;
    current_ok_prints?: number;
    best_ok_prints?: number;
  };
  mom_comparison?: {
    cur_30d_grams: number;
    prev_30d_grams: number;
    grams_delta_pct: number | null;
    cur_30d_prints: number;
    prev_30d_prints: number;
    prints_delta_pct: number | null;
    cur_30d_cost_pln: number;
    prev_30d_cost_pln: number;
    cost_delta_pct: number | null;
    cur_30d_hours: number;
    prev_30d_hours: number;
    hours_delta_pct: number | null;
  };
  efficiency?: {
    cost_per_gram_pln: number;
    cost_per_hour_pln: number;
    avg_cost_per_print_pln: number;
    grams_per_hour_avg: number;
    duty_cycle_pct: number;
    fil_share_pct: number;
    energy_share_pct: number;
    night_prints_share_pct: number;
    est_night_tariff_savings_pln: number;
  };
  records?: {
    longest?: { id: number; title: string; duration_seconds: number } | null;
    heaviest?: { id: number; title: string; grams: number } | null;
    most_expensive?: { id: number; title: string; total_cost_pln: number } | null;
    fastest_throughput?: { id: number; title: string; grams_per_hour: number; grams: number; duration_seconds: number } | null;
    most_economical?: { id: number; title: string; cost_per_gram_pln: number; grams: number; total_cost_pln: number } | null;
    busiest_day?: { day: string; prints_count: number; grams: number; hours: number } | null;
    top_repeated?: Array<{ title: string; count: number; grams: number }>;
  };
  inventory_health?: {
    active_spools: number;
    total_stock_g: number;
    total_stock_value_pln: number;
    runway_weeks: number | null;
    low_spools_count: number;
    wet_spools_count: number;
    refill_spools_count: number;
    avg_spool_fill_pct?: number;
  };
  inventory_valuation?: {
    total_remaining_value_pln: number;
    total_purchased_value_pln: number;
    consumed_value_pln: number;
    active_spools_count: number;
    archived_spools_count: number;
    low_spools_count: number;
    wet_spools_count: number;
    refill_spools_count: number;
    reusable_empty_spools?: number;
    avg_price_per_kg: number;
    avg_spool_fill_pct?: number;
  };
  drying_stats?: {
    total_sessions: number;
    total_hours: number;
    last_dried_at?: string | null;
  };
}

const FILAMENT_AREA_CM2 = Math.PI * (0.175 / 2) ** 2;
const MATERIAL_DENSITY: Record<string, number> = {
  PLA: 1.24,
  PETG: 1.27,
  ABS: 1.04,
  ASA: 1.07,
  TPU: 1.21,
  PA: 1.14,
  PA6: 1.14,
  PA12: 1.02,
  PC: 1.2,
  PVA: 1.23,
  HIPS: 1.04,
  PCTG: 1.23,
};

export function estimateFilamentMeters(grams: number, material = "PLA"): number {
  const g = Math.max(0, Number(grams) || 0);
  if (g <= 0) return 0;
  const baseMat = (material || "PLA").trim().toUpperCase().split(/\s+/)[0] || "PLA";
  const density = MATERIAL_DENSITY[baseMat] ?? 1.24;
  return Math.round(((g / density) / FILAMENT_AREA_CM2 / 100) * 10) / 10;
}

function round1(v: number): number {
  return Math.round(v * 10) / 10;
}

function round2(v: number): number {
  return Math.round(v * 100) / 100;
}

function parsePrintDate(p: PrintJob): Date | null {
  const raw = p.completed_at || p.started_at || p.created_at;
  if (!raw) return null;
  const d = new Date(raw);
  return Number.isNaN(d.getTime()) ? null : d;
}

function localDayKey(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function localMonthKey(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function deltaPct(cur: number, prev: number): number | null {
  if (prev <= 0.01) return null;
  return round1(((cur - prev) / prev) * 100);
}

/**
 * Computes full rich 3D printing analytics locally from Zustand state
 * (100% parity with backend GET /api/analytics for Offline Android standalone mode).
 */
export function computeLocalRichAnalytics(params: {
  prints: PrintJob[];
  spools: Spool[];
  archivedSpools?: Spool[];
  dryingLogs?: DryingLog[];
  settings: AppSettings;
  days?: number;
  now?: Date;
}): AnalyticsPayload {
  const {
    prints,
    spools,
    archivedSpools = [],
    dryingLogs = [],
    settings,
    days = 0,
    now = new Date(),
  } = params;

  const finishedAll = prints.filter((p) => {
    const st = String(p.status || "").toLowerCase();
    return st !== "printing" && st !== "finalizing";
  });

  const nowMs = now.getTime();
  const cutoffMs = days > 0 ? nowMs - days * 86400_000 : null;
  const prevCutoffMs = days > 0 ? nowMs - days * 2 * 86400_000 : null;
  const ms30d = nowMs - 30 * 86400_000;
  const ms60d = nowMs - 60 * 86400_000;

  const defaultCostKg = Number(settings.default_cost_per_kg ?? 60);
  const dayRateKwh = Number(settings.energy_cost_per_kwh ?? 1.15);
  const nightRateKwh = Number(settings.energy_night_rate_kwh ?? 0.75);
  const lowThr = Number(settings.low_spool_threshold_g ?? 100);
  const wastePctCfg = Number(settings.waste_multiplier_pct || 0);

  const spoolById = new Map<number, Spool>();
  for (const s of [...spools, ...archivedSpools]) {
    spoolById.set(s.id, s);
  }

  let cur30Grams = 0;
  let prev30Grams = 0;
  let cur30Prints = 0;
  let prev30Prints = 0;
  let cur30Cost = 0;
  let prev30Cost = 0;
  let cur30Hours = 0;
  let prev30Hours = 0;
  let prevPeriodGrams = 0;

  const allDayOrdinals = new Set<number>();
  const periodPrints: Array<{ p: PrintJob; dt: Date | null }> = [];

  for (const p of finishedAll) {
    const dt = parsePrintDate(p);
    const g = Math.max(0, Number(p.filament_grams || 0));
    const hrs = Math.max(0, Number(p.duration_seconds || 0)) / 3600;
    const cost = Number(p.cost_pln || 0) + Number(p.energy_cost_pln ?? p.energy_pln ?? 0);

    if (dt) {
      const ord = Math.floor(Date.UTC(dt.getFullYear(), dt.getMonth(), dt.getDate()) / 86400_000);
      allDayOrdinals.add(ord);
      const tMs = dt.getTime();
      if (tMs >= ms30d) {
        cur30Grams += g;
        cur30Prints += 1;
        cur30Cost += cost;
        cur30Hours += hrs;
      } else if (tMs >= ms60d) {
        prev30Grams += g;
        prev30Prints += 1;
        prev30Cost += cost;
        prev30Hours += hrs;
      }
      if (cutoffMs !== null && tMs < cutoffMs) {
        if (prevCutoffMs !== null && tMs >= prevCutoffMs) {
          prevPeriodGrams += g;
        }
        continue;
      }
    } else if (cutoffMs !== null) {
      continue;
    }

    periodPrints.push({ p, dt });
  }

  // Sort newest first for consistent streak/record semantics
  periodPrints.sort((a, b) => (b.dt?.getTime() ?? 0) - (a.dt?.getTime() ?? 0));

  let totalGrams = 0;
  let totalMeters = 0;
  let totalSeconds = 0;
  let filPln = 0;
  let enPln = 0;
  let enKwh = 0;
  let okCnt = 0;
  let failCnt = 0;
  let cancelCnt = 0;
  let failedScrapG = 0;
  let completedPurgeG = 0;
  let earliestMs: number | null = null;

  const byWeekday = [0, 0, 0, 0, 0, 0, 0];
  const byWeekdayGrams = [0, 0, 0, 0, 0, 0, 0];
  const byHourBlocks = [0, 0, 0, 0];
  const activeDays = new Set<string>();

  const sizeAcc: Record<string, AnalyticsBucket> = {
    tiny: { key: "tiny", label: "<20 g", count: 0, grams: 0, pct: 0 },
    small: { key: "small", label: "20–100 g", count: 0, grams: 0, pct: 0 },
    medium: { key: "medium", label: "100–300 g", count: 0, grams: 0, pct: 0 },
    large: { key: "large", label: "300+ g", count: 0, grams: 0, pct: 0 },
  };
  const durAcc: Record<string, AnalyticsBucket> = {
    quick: { key: "quick", label: "<1 h", count: 0, hours: 0, pct: 0 },
    short: { key: "short", label: "1–4 h", count: 0, hours: 0, pct: 0 },
    long: { key: "long", label: "4–10 h", count: 0, hours: 0, pct: 0 },
    marathon: { key: "marathon", label: "10+ h", count: 0, hours: 0, pct: 0 },
  };

  const dayMap = new Map<string, { day: string; prints_count: number; grams: number; hours: number; cost_pln: number }>();
  const monthMap = new Map<string, { month: string; grams: number; prints_count: number; hours: number; cost_pln: number; energy_pln: number }>();
  const matMap = new Map<string, { material: string; grams: number; cost_pln: number; count: number; completed_count: number }>();
  const colorMap = new Map<string, { name: string; hex: string; grams: number; cost_pln: number; prints_count: number }>();
  const spoolUsageMap = new Map<number, { grams: number; prints: number }>();
  const titleMap = new Map<string, { title: string; count: number; grams: number }>();

  let longest: { id: number; title: string; duration_seconds: number } | null = null;
  let heaviest: { id: number; title: string; grams: number } | null = null;
  let mostExpensive: { id: number; title: string; total_cost_pln: number } | null = null;
  let fastest: { id: number; title: string; grams_per_hour: number; grams: number; duration_seconds: number } | null = null;
  let economical: { id: number; title: string; cost_per_gram_pln: number; grams: number; total_cost_pln: number } | null = null;

  let singleCount = 0;
  let multiCount = 0;
  let maxColors = 0;
  let multiColorsSum = 0;

  for (const { p, dt } of periodPrints) {
    const st = String(p.status || "completed").toLowerCase();
    const g = Math.max(0, Number(p.filament_grams || 0));
    const durS = Math.max(0, Number(p.duration_seconds || 0));
    const hrs = durS / 3600;
    // Use recorded charges only, like the server and the calendar summary.
    // Today's default price must never reprice a free or incomplete historical row.
    const fCost = Number(p.cost_pln ?? 0);
    const eCost = Number(p.energy_cost_pln ?? p.energy_pln ?? 0);
    const eKwh = Number(p.energy_kwh || 0);
    const totCost = round2(fCost + eCost);
    const mat = (String(p.filament_type || "PLA").trim().split(/\s+/)[0] || "PLA").toUpperCase();

    totalGrams += g;
    totalMeters += estimateFilamentMeters(g, mat);
    totalSeconds += durS;
    filPln += fCost;
    enPln += eCost;
    enKwh += eKwh;

    if (st === "completed") {
      okCnt += 1;
      if (wastePctCfg > 0 && g > 0) {
        completedPurgeG += (g * wastePctCfg) / (100 + wastePctCfg);
      }
    } else if (st === "cancelled" || st === "canceled") {
      cancelCnt += 1;
      failedScrapG += g;
    } else {
      failCnt += 1;
      failedScrapG += g;
    }

    // Size & duration buckets
    const sk = g < 20 ? "tiny" : g < 100 ? "small" : g < 300 ? "medium" : "large";
    sizeAcc[sk]!.count += 1;
    sizeAcc[sk]!.grams = round1((sizeAcc[sk]!.grams || 0) + g);

    const dk = hrs < 1 ? "quick" : hrs < 4 ? "short" : hrs < 10 ? "long" : "marathon";
    durAcc[dk]!.count += 1;
    durAcc[dk]!.hours = round2((durAcc[dk]!.hours || 0) + hrs);

    // Date-based aggregations
    if (dt) {
      const tMs = dt.getTime();
      if (earliestMs === null || tMs < earliestMs) earliestMs = tMs;
      const wd = (dt.getDay() + 6) % 7; // Mon=0 .. Sun=6
      const hb = Math.min(3, Math.floor(dt.getHours() / 6));
      byWeekday[wd] = (byWeekday[wd] ?? 0) + 1;
      byWeekdayGrams[wd] = round1((byWeekdayGrams[wd] ?? 0) + g);
      byHourBlocks[hb] = (byHourBlocks[hb] ?? 0) + 1;

      const dKey = localDayKey(dt);
      activeDays.add(dKey);
      const dPrev = dayMap.get(dKey) ?? { day: dKey, prints_count: 0, grams: 0, hours: 0, cost_pln: 0 };
      dPrev.prints_count += 1;
      dPrev.grams = round1(dPrev.grams + g);
      dPrev.hours = round2(dPrev.hours + hrs);
      dPrev.cost_pln = round2(dPrev.cost_pln + totCost);
      dayMap.set(dKey, dPrev);

      const mKey = localMonthKey(dt);
      const mPrev = monthMap.get(mKey) ?? { month: mKey, grams: 0, prints_count: 0, hours: 0, cost_pln: 0, energy_pln: 0 };
      mPrev.grams = round1(mPrev.grams + g);
      mPrev.prints_count += 1;
      mPrev.hours = round2(mPrev.hours + hrs);
      mPrev.cost_pln = round2(mPrev.cost_pln + fCost);
      mPrev.energy_pln = round2(mPrev.energy_pln + eCost);
      monthMap.set(mKey, mPrev);
    }

    // Records
    const title = String(p.title || `#${p.id}`).trim();
    if (durS > 0 && (!longest || durS > longest.duration_seconds)) {
      longest = { id: p.id, title, duration_seconds: durS };
    }
    if (g > 0 && (!heaviest || g > heaviest.grams)) {
      heaviest = { id: p.id, title, grams: round1(g) };
    }
    if (totCost > 0 && (!mostExpensive || totCost > mostExpensive.total_cost_pln)) {
      mostExpensive = { id: p.id, title, total_cost_pln: totCost };
    }
    if (st === "completed" && durS >= 600 && g >= 5) {
      const gph = round1(g / hrs);
      if (!fastest || gph > fastest.grams_per_hour) {
        fastest = { id: p.id, title, grams_per_hour: gph, grams: round1(g), duration_seconds: durS };
      }
    }
    if (st === "completed" && g >= 10 && totCost > 0) {
      const cpg = Math.round((totCost / g) * 1000) / 1000;
      if (!economical || cpg < economical.cost_per_gram_pln) {
        economical = { id: p.id, title, cost_per_gram_pln: cpg, grams: round1(g), total_cost_pln: totCost };
      }
    }

    const normTitle = title.replace(/\s+/g, " ");
    const tk = normTitle.toLowerCase();
    const tc = titleMap.get(tk) ?? { title: normTitle, count: 0, grams: 0 };
    tc.count += 1;
    tc.grams = round1(tc.grams + g);
    titleMap.set(tk, tc);

    // Material, colors, spools, multicolor
    const bd = Array.isArray(p.slot_breakdown) ? p.slot_breakdown.filter((b) => Number(b.grams || 0) > 0.05) : [];
    const nColors = Math.max(1, bd.length);
    if (nColors > maxColors) maxColors = nColors;
    if (nColors >= 2) {
      multiCount += 1;
      multiColorsSum += nColors;
    } else {
      singleCount += 1;
    }

    const mPrev = matMap.get(mat) ?? { material: mat, grams: 0, cost_pln: 0, count: 0, completed_count: 0 };
    mPrev.grams = round1(mPrev.grams + g);
    mPrev.cost_pln = round2(mPrev.cost_pln + fCost);
    mPrev.count += 1;
    if (st === "completed") mPrev.completed_count += 1;
    matMap.set(mat, mPrev);

    if (bd.length > 0) {
      for (const b of bd) {
        const bg = Number(b.grams || 0);
        const sp = typeof b.spool_id === "number" ? spoolById.get(b.spool_id) : undefined;
        const cName = sp
          ? `${sp.material} ${sp.subtype ? sp.subtype + " " : ""}${sp.color_name}`.trim()
          : (b.spool_name || mat);
        const rawHex = String(sp?.rgba || b.color_hex || "#00AE42").replace(/^#/, "").slice(0, 6);
        const cHex = rawHex.length === 6 ? `#${rawHex}` : "#00AE42";
        const ck = cName.toLowerCase();
        const cPrev = colorMap.get(ck) ?? { name: cName, hex: cHex, grams: 0, cost_pln: 0, prints_count: 0 };
        cPrev.grams = round1(cPrev.grams + bg);
        cPrev.cost_pln = round2(cPrev.cost_pln + (bg / 1000) * (sp?.cost_per_kg ?? defaultCostKg));
        cPrev.prints_count += 1;
        colorMap.set(ck, cPrev);

        if (typeof b.spool_id === "number") {
          const su = spoolUsageMap.get(b.spool_id) ?? { grams: 0, prints: 0 };
          su.grams = round1(su.grams + bg);
          su.prints += 1;
          spoolUsageMap.set(b.spool_id, su);
        }
      }
    } else if (typeof p.spool_id === "number") {
      const sp = spoolById.get(p.spool_id);
      const su = spoolUsageMap.get(p.spool_id) ?? { grams: 0, prints: 0 };
      su.grams = round1(su.grams + g);
      su.prints += 1;
      spoolUsageMap.set(p.spool_id, su);
      if (sp) {
        const cName = `${sp.material} ${sp.subtype ? sp.subtype + " " : ""}${sp.color_name}`.trim();
        const ck = cName.toLowerCase();
        const rawHex = String(sp.rgba || "#00AE42").replace(/^#/, "").slice(0, 6);
        const cHex = rawHex.length === 6 ? `#${rawHex}` : "#00AE42";
        const cPrev = colorMap.get(ck) ?? { name: cName, hex: cHex, grams: 0, cost_pln: 0, prints_count: 0 };
        cPrev.grams = round1(cPrev.grams + g);
        cPrev.cost_pln = round2(cPrev.cost_pln + fCost);
        cPrev.prints_count += 1;
        colorMap.set(ck, cPrev);
      }
    }
  }

  // Consecutive completed prints streak (chronological oldest -> newest)
  let bestOkStreak = 0;
  let runOk = 0;
  for (let i = periodPrints.length - 1; i >= 0; i -= 1) {
    const st = String(periodPrints[i]?.p.status || "").toLowerCase();
    if (st === "completed") {
      runOk += 1;
      if (runOk > bestOkStreak) bestOkStreak = runOk;
    } else if (st === "failed" || st === "cancelled" || st === "canceled") {
      runOk = 0;
    }
  }

  // Day streaks across all history
  const sortedOrds = Array.from(allDayOrdinals).sort((a, b) => a - b);
  let bestDayStreak = 0;
  let runDay = 0;
  let prevOrd: number | null = null;
  for (const ord of sortedOrds) {
    runDay = prevOrd !== null && ord === prevOrd + 1 ? runDay + 1 : 1;
    if (runDay > bestDayStreak) bestDayStreak = runDay;
    prevOrd = ord;
  }
  const todayOrd = Math.floor(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / 86400_000);
  let curOrd: number | null = allDayOrdinals.has(todayOrd)
    ? todayOrd
    : allDayOrdinals.has(todayOrd - 1)
      ? todayOrd - 1
      : null;
  let curDayStreak = 0;
  while (curOrd !== null && allDayOrdinals.has(curOrd)) {
    curDayStreak += 1;
    curOrd -= 1;
  }

  const fin = periodPrints.length;
  const totalHours = round2(totalSeconds / 3600);
  const combPln = round2(filPln + enPln);
  const successRate = fin > 0 ? round1((okCnt / fin) * 100) : 100;
  const totalWasteG = round1(failedScrapG + completedPurgeG);
  const wastePct = totalGrams > 0 ? round1((totalWasteG / totalGrams) * 100) : 0;
  const wasteCostPln = round2((totalWasteG / 1000) * defaultCostKg);

  // Finalize bucket percentages
  const sizeBuckets = Object.values(sizeAcc).map((b) => ({
    ...b,
    pct: fin > 0 ? round1((b.count / fin) * 100) : 0,
  }));
  const durationBuckets = Object.values(durAcc).map((b) => ({
    ...b,
    pct: fin > 0 ? round1((b.count / fin) * 100) : 0,
  }));

  // 14-day sparkline
  const daily14d: Array<{ day: string; grams: number; prints_count: number; cost_pln: number }> = [];
  for (let i = 13; i >= 0; i -= 1) {
    const d = new Date(nowMs - i * 86400_000);
    const dk = localDayKey(d);
    const entry = dayMap.get(dk);
    daily14d.push({
      day: dk,
      grams: entry?.grams ?? 0,
      prints_count: entry?.prints_count ?? 0,
      cost_pln: entry?.cost_pln ?? 0,
    });
  }

  // Monthly (up to 12 months sorted ascending)
  const monthly = Array.from(monthMap.values())
    .sort((a, b) => a.month.localeCompare(b.month))
    .slice(-12);

  // Busiest day
  let busiestDay: { day: string; prints_count: number; grams: number; hours: number } | null = null;
  for (const d of dayMap.values()) {
    if (!busiestDay || d.grams > busiestDay.grams) {
      busiestDay = { day: d.day, prints_count: d.prints_count, grams: d.grams, hours: d.hours };
    }
  }

  // Span & burn rate
  const spanDays =
    days > 0
      ? days
      : earliestMs !== null
        ? Math.max(1, (nowMs - earliestMs) / 86400_000)
        : 1;
  const gramsPerWeek = totalGrams > 0 ? round1((totalGrams / spanDays) * 7) : 0;
  const trendPct =
    days > 0 && prevPeriodGrams > 0.5
      ? Math.round(((totalGrams - prevPeriodGrams) / prevPeriodGrams) * 100)
      : null;

  // Inventory valuation & brand leaderboard
  const allSpools = [...spools, ...archivedSpools];
  const stockG = round1(spools.reduce((s, sp) => s + Math.max(0, Number(sp.remaining_g || 0)), 0));
  const unitCost = (sp: Spool) => Number(sp.cost_per_kg ?? defaultCostKg);
  const stockVal = round2(
    spools.reduce((s, sp) => s + (Math.max(0, Number(sp.remaining_g || 0)) / 1000) * unitCost(sp), 0),
  );
  const purchasedVal = round2(
    allSpools.reduce((s, sp) => s + (Number(sp.label_weight || 1000) / 1000) * unitCost(sp), 0),
  );
  const consumedVal = round2(
    allSpools.reduce((s, sp) => s + (Math.max(0, Number(sp.weight_used || 0)) / 1000) * unitCost(sp), 0),
  );
  const lowCnt = spools.filter((sp) => Number(sp.remaining_g || 0) < lowThr).length;
  const wetCnt = spools.filter(
    (sp) => sp.drying_status?.level === "due" || sp.drying_status?.level === "overdue",
  ).length;
  const refillCnt = spools.filter((sp) => Boolean((sp as unknown as { is_refill?: boolean }).is_refill)).length;
  const avgFillPct =
    spools.length > 0
      ? round1(
          spools.reduce(
            (s, sp) => s + Math.min(100, (Math.max(0, Number(sp.remaining_g || 0)) / Math.max(1, Number(sp.label_weight || 1000))) * 100),
            0,
          ) / spools.length,
        )
      : 0;
  const avgPriceKg =
    spools.length > 0
      ? round2(spools.reduce((s, sp) => s + unitCost(sp), 0) / spools.length)
      : round2(defaultCostKg);
  const runwayWeeks = gramsPerWeek >= 1 ? round1(stockG / gramsPerWeek) : null;

  const brandMap = new Map<
    string,
    { brand: string; spools_count: number; active_spools: number; total_used_g: number; remaining_g: number; stock_value_pln: number; _costSum: number }
  >();
  for (const sp of allSpools) {
    const bName = (sp.brand || "Generic").trim() || "Generic";
    const bk = bName.toLowerCase();
    const uc = unitCost(sp);
    const isArch = Boolean(sp.archived);
    const rem = isArch ? 0 : Math.max(0, Number(sp.remaining_g || 0));
    const be = brandMap.get(bk) ?? {
      brand: bName,
      spools_count: 0,
      active_spools: 0,
      total_used_g: 0,
      remaining_g: 0,
      stock_value_pln: 0,
      _costSum: 0,
    };
    be.spools_count += 1;
    if (!isArch) {
      be.active_spools += 1;
      be.remaining_g = round1(be.remaining_g + rem);
      be.stock_value_pln = round2(be.stock_value_pln + (rem / 1000) * uc);
    }
    be.total_used_g = round1(be.total_used_g + Math.max(0, Number(sp.weight_used || 0)));
    be._costSum += uc;
    brandMap.set(bk, be);
  }
  const byBrand = Array.from(brandMap.values())
    .sort((a, b) => b.total_used_g - a.total_used_g || b.remaining_g - a.remaining_g)
    .map((b) => ({
      brand: b.brand,
      spools_count: b.spools_count,
      active_spools: b.active_spools,
      total_used_g: b.total_used_g,
      remaining_g: b.remaining_g,
      stock_value_pln: b.stock_value_pln,
      avg_cost_per_kg: round2(b._costSum / Math.max(1, b.spools_count)),
    }));

  const bySpool = Array.from(spoolUsageMap.entries())
    .map(([id, u]) => {
      const sp = spoolById.get(id);
      const rawHex = String(sp?.rgba || "#00AE42").replace(/^#/, "").slice(0, 6);
      return {
        id,
        brand: sp?.brand || "",
        material: sp?.material || "",
        subtype: sp?.subtype || "",
        color_name: sp?.color_name || `#${id}`,
        hex: rawHex.length === 6 ? `#${rawHex}` : "#00AE42",
        logged_grams_used: u.grams,
        weight_used: sp?.weight_used ?? u.grams,
        remaining_g: sp?.remaining_g ?? 0,
        prints_count: u.prints,
      };
    })
    .sort((a, b) => b.logged_grams_used - a.logged_grams_used)
    .slice(0, 8);

  const hbTot = byHourBlocks.reduce((a, b) => a + b, 0);
  const nightSharePct = hbTot > 0 ? round1(((byHourBlocks[0] ?? 0) / hbTot) * 100) : 0;
  const dayRatio = hbTot > 0 ? Math.max(0, 1 - (byHourBlocks[0] ?? 0) / hbTot) : 0.75;
  const estNightSavings = round2(Math.max(0, enKwh * dayRatio * Math.max(0, dayRateKwh - nightRateKwh)));
  const dutyCyclePct = totalHours > 0.01 ? round1(Math.min(100, (totalHours / Math.max(24, spanDays * 24)) * 100)) : 0;

  const dryInPeriod = dryingLogs.filter((dl) => {
    if (cutoffMs === null) return true;
    const d = new Date(dl.dried_at);
    return !Number.isNaN(d.getTime()) && d.getTime() >= cutoffMs;
  });
  const dryHours = round1(
    dryInPeriod.reduce((s, d) => s + Number(d.duration_hours ?? (Number(d.duration_minutes || 0) / 60)), 0),
  );

  return {
    period_days: days,
    summary: {
      period_days: days,
      total_finished: fin,
      completed_count: okCnt,
      failed_count: failCnt,
      cancelled_count: cancelCnt,
      success_rate_pct: successRate,
      total_grams: round1(totalGrams),
      total_hours: totalHours,
      estimated_meters: round1(totalMeters),
      spool_equivalents_1kg: round2(totalGrams / 1000),
      avg_grams_per_print: fin > 0 ? round1(totalGrams / fin) : 0,
      avg_minutes_per_print: fin > 0 ? Math.round(totalSeconds / 60 / fin) : 0,
      filament_cost_pln: round2(filPln),
      energy_cost_pln: round2(enPln),
      energy_kwh: round2(enKwh),
      combined_cost_pln: combPln,
      cost_per_print_pln: fin > 0 ? round2(combPln / fin) : 0,
      cost_per_hour_pln: totalHours > 0.05 ? round2(combPln / totalHours) : 0,
      cost_per_gram_pln: totalGrams > 0.5 ? Math.round((combPln / totalGrams) * 1000) / 1000 : 0,
      total_waste_grams: totalWasteG,
      waste_pct: wastePct,
      total_waste_cost_pln: wasteCostPln,
      failed_scrap_grams: round1(failedScrapG),
      completed_purge_grams: round1(completedPurgeG),
    },
    waste: {
      total_waste_grams: totalWasteG,
      failed_scrap_grams: round1(failedScrapG),
      completed_purge_grams: round1(completedPurgeG),
      total_waste_cost_pln: wasteCostPln,
      waste_pct: wastePct,
    },
    daily_14d: daily14d,
    monthly,
    by_material: Array.from(matMap.values())
      .sort((a, b) => b.grams - a.grams)
      .map((m) => ({
        ...m,
        success_rate_pct: m.count > 0 ? round1((m.completed_count / m.count) * 100) : 100,
      })),
    by_color: Array.from(colorMap.values())
      .sort((a, b) => b.grams - a.grams)
      .slice(0, 12),
    by_spool: bySpool,
    by_brand: byBrand,
    by_weekday: byWeekday,
    by_weekday_grams: byWeekdayGrams,
    by_hour_blocks: byHourBlocks,
    size_buckets: sizeBuckets,
    duration_buckets: durationBuckets,
    multicolor: {
      single_count: singleCount,
      multi_count: multiCount,
      multi_pct: singleCount + multiCount > 0 ? round1((multiCount / (singleCount + multiCount)) * 100) : 0,
      max_colors: maxColors,
      avg_colors_in_multi: multiCount > 0 ? round1(multiColorsSum / multiCount) : 0,
    },
    streaks: {
      current_days: curDayStreak,
      best_days: bestDayStreak,
      active_days: activeDays.size,
      grams_per_week: gramsPerWeek,
      trend_pct: trendPct,
      current_ok_prints: runOk,
      best_ok_prints: bestOkStreak,
    },
    mom_comparison: {
      cur_30d_grams: round1(cur30Grams),
      prev_30d_grams: round1(prev30Grams),
      grams_delta_pct: deltaPct(cur30Grams, prev30Grams),
      cur_30d_prints: cur30Prints,
      prev_30d_prints: prev30Prints,
      prints_delta_pct: deltaPct(cur30Prints, prev30Prints),
      cur_30d_cost_pln: round2(cur30Cost),
      prev_30d_cost_pln: round2(prev30Cost),
      cost_delta_pct: deltaPct(cur30Cost, prev30Cost),
      cur_30d_hours: round1(cur30Hours),
      prev_30d_hours: round1(prev30Hours),
      hours_delta_pct: deltaPct(cur30Hours, prev30Hours),
    },
    efficiency: {
      cost_per_gram_pln: totalGrams > 0.5 ? Math.round((combPln / totalGrams) * 1000) / 1000 : 0,
      cost_per_hour_pln: totalHours > 0.05 ? round2(combPln / totalHours) : 0,
      avg_cost_per_print_pln: fin > 0 ? round2(combPln / fin) : 0,
      grams_per_hour_avg: totalHours > 0.05 ? round1(totalGrams / totalHours) : 0,
      duty_cycle_pct: dutyCyclePct,
      fil_share_pct: combPln > 0.01 ? round1((filPln / combPln) * 100) : 100,
      energy_share_pct: combPln > 0.01 ? round1((enPln / combPln) * 100) : 0,
      night_prints_share_pct: nightSharePct,
      est_night_tariff_savings_pln: estNightSavings,
    },
    records: {
      longest,
      heaviest,
      most_expensive: mostExpensive,
      fastest_throughput: fastest,
      most_economical: economical,
      busiest_day: busiestDay,
      top_repeated: Array.from(titleMap.values())
        .filter((x) => x.count >= 2)
        .sort((a, b) => b.count - a.count || b.grams - a.grams)
        .slice(0, 5),
    },
    inventory_health: {
      active_spools: spools.length,
      total_stock_g: stockG,
      total_stock_value_pln: stockVal,
      runway_weeks: runwayWeeks,
      low_spools_count: lowCnt,
      wet_spools_count: wetCnt,
      refill_spools_count: refillCnt,
      avg_spool_fill_pct: avgFillPct,
    },
    inventory_valuation: {
      total_remaining_value_pln: stockVal,
      total_purchased_value_pln: purchasedVal,
      consumed_value_pln: consumedVal,
      active_spools_count: spools.length,
      archived_spools_count: archivedSpools.length,
      low_spools_count: lowCnt,
      wet_spools_count: wetCnt,
      refill_spools_count: refillCnt,
      avg_price_per_kg: avgPriceKg,
      avg_spool_fill_pct: avgFillPct,
    },
    drying_stats: {
      total_sessions: dryInPeriod.length,
      total_hours: dryHours,
      last_dried_at: dryInPeriod[0]?.dried_at ?? null,
    },
  };
}
