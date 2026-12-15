import React, { useEffect, useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Trash2,
  Wrench,
  CheckCircle2,
  Plus,
  BarChart3,
  Clock,
  Zap,
  Disc3,
  Search,
  CloudDownload,
  Download,
  RefreshCw,
  Edit3,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";
import { Modal } from "../components/Modal";
import type { PrintJob } from "../types/domain";

type HistorySubTab = "prints" | "analytics" | "service";
type PrintStatusFilter = "all" | "completed" | "failed";

interface AnalyticsPayload {
  summary?: {
    total_prints?: number;
    total_finished?: number;
    completed_prints?: number;
    completed_count?: number;
    failed_prints?: number;
    failed_count?: number;
    cancelled_count?: number;
    success_rate_pct?: number;
    total_grams?: number;
    total_cost_pln?: number;
    filament_cost_pln?: number;
    total_energy_pln?: number;
    energy_cost_pln?: number;
    total_energy_kwh?: number;
    energy_kwh?: number;
    combined_cost_pln?: number;
    total_hours?: number;
  };
  waste?: {
    total_filament_grams?: number;
    completed_purge_grams?: number;
    failed_scrap_grams?: number;
    failed_prints_count?: number;
    total_waste_grams?: number;
    waste_pct?: number;
    purge_cost_pln?: number;
    failed_scrap_cost_pln?: number;
    total_waste_cost_pln?: number;
  };
  daily_14d?: Array<{
    day: string;
    grams: number;
    prints_count?: number;
    filament_pln?: number;
    energy_pln?: number;
  }>;
  by_material?: Array<{
    material: string;
    grams: number;
    prints?: number;
    count?: number;
    cost_pln?: number;
  }>;
}

function formatDuration(sec: number): string {
  const s = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
}

function resolvePrintThumbUrl(p: PrintJob): string | null {
  const raw = String(p.thumbnail_url || p.cover_url || p.thumbnail_path || "").trim();
  if (!raw) return null;
  if (raw.startsWith("http://") || raw.startsWith("https://") || raw.startsWith("data:")) return raw;
  try {
    return apiClient.resolveUrl(raw.startsWith("/") ? raw : `/thumbnails/${raw}`);
  } catch {
    return null;
  }
}

export const HistoryScreen: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const prints = useAppStore((s) => s.prints);
  const spools = useAppStore((s) => s.spools);
  const totalPrintsCount = useAppStore((s) => s.totalPrintsCount);
  const maintenance = useAppStore((s) => s.maintenance);
  const dashboard = useAppStore((s) => s.dashboard);
  const settings = useAppStore((s) => s.settings);
  const transportMode = useAppStore((s) => s.transportMode);
  const importingCloudHistory = useAppStore((s) => s.importingCloudHistory);
  const refreshPrints = useAppStore((s) => s.refreshPrints);
  const refreshMaintenance = useAppStore((s) => s.refreshMaintenance);
  const refreshAll = useAppStore((s) => s.refreshAll);
  const importFullCloudHistory = useAppStore((s) => s.importFullCloudHistory);
  const applyLocalDeletePrint = useAppStore((s) => s.applyLocalDeletePrint);
  const applyLocalPerformMaint = useAppStore((s) => s.applyLocalPerformMaint);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const addToast = useAppStore((s) => s.addToast);

  const [subTab, setSubTab] = useState<HistorySubTab>("prints");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<PrintStatusFilter>("all");
  const [visibleLimit, setVisibleLimit] = useState(100);
  const [expandedPrintId, setExpandedPrintId] = useState<number | null>(null);
  const [analytics, setAnalytics] = useState<AnalyticsPayload | null>(null);
  const [addMaintOpen, setAddMaintOpen] = useState(false);
  const [newMaint, setNewMaint] = useState({ name: "", interval_hours: 100, description: "" });
  const [manualPrintOpen, setManualPrintOpen] = useState(false);
  const [manualForm, setManualForm] = useState({
    title: "",
    spool_id: "",
    filament_grams: "25",
    duration_minutes: "60",
    status: "completed",
  });
  const [offsetOpen, setOffsetOpen] = useState(false);
  const [hoursOffsetInput, setHoursOffsetInput] = useState("");

  useEffect(() => {
    if (transportMode !== "android_standalone") {
      void refreshPrints();
    }
  }, [refreshPrints, transportMode]);

  useEffect(() => {
    if (subTab === "service" && transportMode !== "android_standalone") {
      void refreshMaintenance();
    }
    if (subTab === "analytics" && transportMode !== "android_standalone") {
      apiClient
        .request<AnalyticsPayload>("/api/analytics")
        .then(setAnalytics)
        .catch(() => {
          // keep fallback from dashboard.stats / local prints
        });
    }
  }, [subTab, transportMode, refreshMaintenance]);

  const filteredPrints = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return prints.filter((p) => {
      const st = String(p.status || "").toLowerCase();
      const isOk = st.includes("finish") || st.includes("complete") || st === "success";
      const isFail = st.includes("fail") || st.includes("cancel");
      if (statusFilter === "completed" && !isOk) return false;
      if (statusFilter === "failed" && !isFail) return false;
      if (q) {
        const hay = [
          p.title,
          p.filament_type,
          p.notes,
          ...(p.slot_breakdown || []).map((sb) => sb.spool_name || sb.slot_label || ""),
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [prints, searchQuery, statusFilter]);

  const visiblePrints = useMemo(
    () => filteredPrints.slice(0, visibleLimit),
    [filteredPrints, visibleLimit],
  );

  const localByMaterial = useMemo(() => {
    const map = new Map<string, { material: string; grams: number; prints: number; count?: number }>();
    for (const p of prints) {
      const mat = String(p.filament_type || "PLA").trim() || "PLA";
      const cur = map.get(mat) || { material: mat, grams: 0, prints: 0 };
      cur.grams += Number(p.filament_grams || 0);
      cur.prints += 1;
      map.set(mat, cur);
    }
    return Array.from(map.values()).sort((a, b) => b.grams - a.grams);
  }, [prints]);

  const localWaste = useMemo(() => {
    let totalFil = 0;
    let failedScrap = 0;
    let failedCost = 0;
    for (const p of prints) {
      const g = Math.max(0, Number(p.filament_grams || 0));
      totalFil += g;
      const st = String(p.status || "").toLowerCase();
      if (st.includes("fail") || st.includes("cancel") || st === "aborted") {
        failedScrap += g;
        failedCost +=
          Math.max(0, Number(p.cost_pln || 0)) + Math.max(0, Number(p.energy_cost_pln ?? p.energy_pln ?? 0));
      }
    }
    const wastePct = totalFil > 0 ? Math.round((failedScrap / totalFil) * 1000) / 10 : 0;
    return {
      completed_purge_grams: 0,
      failed_scrap_grams: Math.round(failedScrap * 10) / 10,
      total_waste_grams: Math.round(failedScrap * 10) / 10,
      waste_pct: wastePct,
      total_waste_cost_pln: Math.round(failedCost * 100) / 100,
    };
  }, [prints]);

  const localDaily14d = useMemo(() => {
    const map = new Map<string, { day: string; grams: number; prints_count: number }>();
    const cutoff = Date.now() - 14 * 86400_000;
    for (const p of prints) {
      const raw = p.completed_at || p.started_at || p.created_at;
      if (!raw) continue;
      const d = new Date(raw);
      if (Number.isNaN(d.getTime()) || d.getTime() < cutoff) continue;
      const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      const cur = map.get(key) || { day: key, grams: 0, prints_count: 0 };
      cur.grams = Math.round((cur.grams + Math.max(0, Number(p.filament_grams || 0))) * 10) / 10;
      cur.prints_count += 1;
      map.set(key, cur);
    }
    return Array.from(map.values()).sort((a, b) => a.day.localeCompare(b.day));
  }, [prints]);

  const handleDeletePrint = async (printId: number) => {
    if (!window.confirm(`${t("hist.delete_print")} #${printId}?`)) return;
    if (transportMode === "android_standalone") {
      applyLocalDeletePrint(printId);
      addToast(t("common.saved"), "success");
      return;
    }
    try {
      await apiClient.request(`/api/prints/${printId}`, { method: "DELETE" });
      addToast(t("common.saved"), "success");
      await refreshPrints();
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleAddManualPrint = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const sid = manualForm.spool_id ? Number(manualForm.spool_id) : null;
      const chosen = sid ? spools.find((s) => s.id === sid) : null;
      await apiClient.request("/api/prints/manual", {
        method: "POST",
        body: {
          title: manualForm.title.trim(),
          spool_id: sid,
          filament_grams: Number(manualForm.filament_grams || 0),
          duration_minutes: Number(manualForm.duration_minutes || 0),
          status: manualForm.status,
          filament_type: chosen?.material || "PLA",
          filament_color: chosen?.color_name || "",
        },
      });
      setManualPrintOpen(false);
      setManualForm({ title: "", spool_id: "", filament_grams: "25", duration_minutes: "60", status: "completed" });
      addToast(t("common.saved"), "success");
      await refreshPrints();
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleResyncPrintCloud = async (printId: number) => {
    try {
      await apiClient.request(`/api/prints/${printId}/resync-cloud`, { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshPrints();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleCorrectPrintGrams = async (p: PrintJob) => {
    const primarySpoolId = p.slot_breakdown?.find((sb) => sb.spool_id)?.spool_id ?? p.spool_id ?? null;
    if (!primarySpoolId) {
      addToast("No spool linked to this print", "info");
      return;
    }
    const raw = window.prompt(`${t("hist.correct_usage")} (${p.title}):`, String(p.filament_grams || 0));
    if (raw === null) return;
    const grams = Number(raw);
    if (!Number.isFinite(grams) || grams < 0) return;
    try {
      await apiClient.request(`/api/prints/${p.id}/correct-usage`, {
        method: "POST",
        body: { entries: [{ spool_id: primarySpoolId, grams }] },
      });
      addToast(t("common.saved"), "success");
      await refreshPrints();
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleQuickDeduct = async (p: PrintJob, percent: number) => {
    try {
      await apiClient.request(`/api/prints/${p.id}/quick-deduct`, {
        method: "POST",
        body: { percent },
      });
      addToast(`${t("hist.quick_deduct")}: ${percent}%`, "success");
      await refreshPrints();
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleDownload3mf = async (p: PrintJob) => {
    const fileName = `${(p.title || `print_${p.id}`).replace(/[^a-zA-Z0-9._-]+/g, "_")}.3mf`;
    const pairToken = useAppStore.getState().pairing.pairToken;
    const baseDlUrl = apiClient.resolveUrl(`/api/prints/${p.id}/download-3mf`);
    try {
      const nb = (globalThis as unknown as {
        NativeBridge?: {
          downloadBinaryToDownloads?: (url: string, name: string, mime: string, shareAfter: boolean) => void;
        };
      }).NativeBridge;
      if (nb && typeof nb.downloadBinaryToDownloads === "function") {
        const sep = baseDlUrl.includes("?") ? "&" : "?";
        const nativeUrl = pairToken ? `${baseDlUrl}${sep}token=${encodeURIComponent(pairToken)}` : baseDlUrl;
        nb.downloadBinaryToDownloads(nativeUrl, fileName, "application/vnd.ms-package.3dmanufacturing-3dmodel+xml", false);
        addToast(t("hist.download_3mf"), "success");
        return;
      }
      const headers: Record<string, string> = {};
      if (transportMode === "android_paired" && pairToken) {
        headers.Authorization = `Bearer ${pairToken}`;
      }
      const res = await fetch(baseDlUrl, { headers });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fileName;
      a.click();
      URL.revokeObjectURL(url);
      addToast(t("hist.download_3mf"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleDeleteMaint = async (itemId: number) => {
    if (!window.confirm(t("hist.maint_delete_confirm"))) return;
    try {
      await apiClient.request(`/api/maintenance/${itemId}`, { method: "DELETE" });
      addToast(t("common.saved"), "success");
      await refreshMaintenance();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleSaveHoursOffset = async (e: React.FormEvent) => {
    e.preventDefault();
    const val = Number(hoursOffsetInput);
    if (!Number.isFinite(val) || val < 0) return;
    try {
      await apiClient.request("/api/printer/hours-offset", {
        method: "PATCH",
        body: { print_hours_offset: val },
      });
      setOffsetOpen(false);
      addToast(t("common.saved"), "success");
      await refreshAll(true);
      await refreshMaintenance();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handlePerformMaint = async (itemId: number) => {
    if (transportMode === "android_standalone") {
      applyLocalPerformMaint(itemId);
      addToast(t("common.saved"), "success");
      return;
    }
    try {
      await apiClient.request(`/api/maintenance/${itemId}/perform`, { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshMaintenance();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleAddMaint = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiClient.request("/api/maintenance", {
        method: "POST",
        body: {
          name: newMaint.name.trim(),
          interval_hours: Number(newMaint.interval_hours || 100),
          description: newMaint.description.trim(),
        },
      });
      setAddMaintOpen(false);
      setNewMaint({ name: "", interval_hours: 100, description: "" });
      addToast(t("common.saved"), "success");
      await refreshMaintenance();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const stats = dashboard?.stats;
  const sumFilamentCost =
    analytics?.summary?.filament_cost_pln ??
    analytics?.summary?.total_cost_pln ??
    stats?.total_cost_pln ??
    0;
  const sumEnergyCost =
    analytics?.summary?.energy_cost_pln ??
    analytics?.summary?.total_energy_pln ??
    stats?.total_energy_pln ??
    0;
  const sumCombinedCost =
    analytics?.summary?.combined_cost_pln ??
    stats?.combined_cost_pln ??
    sumFilamentCost + sumEnergyCost;
  const totalPrints =
    analytics?.summary?.total_finished ??
    analytics?.summary?.total_prints ??
    stats?.total_prints ??
    prints.length;
  const completedPrints =
    analytics?.summary?.completed_count ??
    analytics?.summary?.completed_prints ??
    stats?.completed_prints ??
    0;
  const successRate =
    analytics?.summary?.success_rate_pct ??
    (totalPrints > 0 ? Math.round((completedPrints / totalPrints) * 100) : 100);
  const materialBreakdown =
    analytics?.by_material && analytics.by_material.length > 0
      ? analytics.by_material
      : localByMaterial;
  const wasteData = analytics?.waste ?? localWaste;
  const daily14d =
    analytics?.daily_14d && analytics.daily_14d.length > 0
      ? analytics.daily_14d
      : localDaily14d;

  const totalKnownPrints = Math.max(totalPrintsCount, prints.length);

  return (
    <div className="space-y-5" data-testid="screen-history">
      {/* Subtabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex p-1 rounded-xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          {(
            [
              { id: "prints", label: `${t("hist.sub_prints")} (${totalKnownPrints})` },
              { id: "analytics", label: t("hist.sub_analytics") },
              { id: "service", label: t("hist.sub_service") },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              data-testid={`history-sub-${item.id}`}
              onClick={() => setSubTab(item.id)}
              className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                subTab === item.id
                  ? "bg-bambu-500 text-white"
                  : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-white/5"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        {subTab === "prints" && transportMode !== "android_standalone" && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="btn-add-manual-print"
              onClick={() => setManualPrintOpen(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border hover:border-bambu-500/50"
            >
              <Plus className="w-3.5 h-3.5" />
              {t("hist.add_manual")}
            </button>
            <button
              type="button"
              data-testid="btn-import-full-cloud-history"
              disabled={importingCloudHistory}
              onClick={() => void importFullCloudHistory()}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 disabled:opacity-50 text-bambu-400 border border-bambu-500/30"
            >
              <CloudDownload className="w-4 h-4" />
              {importingCloudHistory ? t("hist.importing_cloud") : t("hist.import_cloud_full")}
            </button>
          </div>
        )}

        {subTab === "service" && (
          <button
            type="button"
            onClick={() => setAddMaintOpen(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-bambu-500 hover:bg-bambu-600 text-white"
          >
            <Plus className="w-4 h-4" />
            {t("hist.service_add")}
          </button>
        )}
      </div>

      {/* PRINTS SUBTAB */}
      {subTab === "prints" && (
        <div className="space-y-3">
          {/* Search + status filters + count badge */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                data-testid="input-history-search"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setVisibleLimit(100);
                }}
                placeholder={t("hist.search_placeholder")}
                className="w-full pl-9 pr-3 py-2 rounded-xl text-xs bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border"
              />
            </div>

            <div className="inline-flex p-0.5 rounded-xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border text-xs">
              {(
                [
                  { id: "all", label: t("hist.filter_all") },
                  { id: "completed", label: t("hist.filter_completed") },
                  { id: "failed", label: t("hist.filter_failed") },
                ] as const
              ).map((flt) => (
                <button
                  key={flt.id}
                  type="button"
                  onClick={() => {
                    setStatusFilter(flt.id);
                    setVisibleLimit(100);
                  }}
                  className={`px-2.5 py-1.5 rounded-lg font-medium transition-colors ${
                    statusFilter === flt.id
                      ? "bg-bambu-500 text-white"
                      : "text-slate-500 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-white/5"
                  }`}
                >
                  {flt.label}
                </button>
              ))}
            </div>

            <div
              data-testid="history-prints-count"
              className="text-xs font-mono text-slate-400 tabular-nums px-2"
            >
              {t("hist.showing_count")} {filteredPrints.length} {t("hist.of_total")} {totalKnownPrints}
            </div>
          </div>

          {filteredPrints.length === 0 ? (
            <div className="rounded-2xl p-10 text-center bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border text-sm text-slate-400">
              {t("hist.no_prints")}
            </div>
          ) : (
            <div className="space-y-2.5">
              {visiblePrints.map((p) => {
                const expanded = expandedPrintId === p.id;
                const statusLow = String(p.status || "").toLowerCase();
                const isOk =
                  statusLow.includes("finish") || statusLow.includes("complete") || statusLow === "success";
                const isFail = statusLow.includes("fail") || statusLow.includes("cancel");
                const thumbUrl = resolvePrintThumbUrl(p);

                return (
                  <div
                    key={p.id}
                    data-testid="history-print-row"
                    className="rounded-2xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border overflow-hidden"
                  >
                    <div className="p-3.5 sm:p-4 flex items-center justify-between gap-3">
                      <div
                        role="button"
                        tabIndex={0}
                        onClick={() => setExpandedPrintId(expanded ? null : p.id)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setExpandedPrintId(expanded ? null : p.id);
                          }
                        }}
                        className="flex items-center gap-3 min-w-0 flex-1 cursor-pointer text-left"
                      >
                        {thumbUrl && (
                          <img
                            src={thumbUrl}
                            alt=""
                            loading="lazy"
                            onError={(e) => {
                              (e.currentTarget as HTMLImageElement).style.display = "none";
                            }}
                            className="w-11 h-11 rounded-xl object-cover bg-slate-900 border border-slate-200 dark:border-cockpit-border shrink-0"
                          />
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span
                              className={`w-2 h-2 rounded-full shrink-0 ${
                                isOk ? "bg-emerald-400" : isFail ? "bg-red-400" : "bg-sky-400"
                              }`}
                            />
                            <span className="font-semibold text-sm truncate">{p.title || `Print #${p.id}`}</span>
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-3 text-xs font-mono text-slate-400 tabular-nums">
                            <span>{Math.round((p.filament_grams || 0) * 10) / 10} g</span>
                            <span>{formatDuration(p.duration_seconds)}</span>
                            {p.cost_pln ? <span>{p.cost_pln.toFixed(2)} PLN</span> : null}
                            {(p.energy_cost_pln ?? p.energy_pln) ? (
                              <span>⚡ {Number(p.energy_cost_pln ?? p.energy_pln).toFixed(2)} PLN</span>
                            ) : null}
                            <span>{String(p.completed_at || p.created_at || "").slice(0, 16)}</span>
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          data-testid="btn-expand-print"
                          onClick={() => setExpandedPrintId(expanded ? null : p.id)}
                          className="p-2 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-white/10"
                          title={t("hist.breakdown")}
                        >
                          {expanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDeletePrint(p.id)}
                          className="p-2 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10"
                          title={t("hist.delete_print")}
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>

                    {/* Per-slot Precision Accounting v2 Debug Breakdown + Correction Controls */}
                    {expanded && (
                      <div className="px-4 pb-4 pt-2 border-t border-slate-200 dark:border-cockpit-border bg-slate-50/70 dark:bg-cockpit-card/50 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                            {t("hist.breakdown")}
                          </div>
                          {transportMode !== "android_standalone" && (
                            <div className="flex flex-wrap items-center gap-2">
                              {isFail && !p.grams_deducted && (p.planned_grams ?? 0) > 0 && (
                                <div className="inline-flex items-center gap-1" data-testid="quick-deduct-group">
                                  <span className="text-[11px] text-amber-400 font-semibold mr-0.5">
                                    {t("hist.quick_deduct")}:
                                  </span>
                                  {[25, 50, 75].map((pct) => (
                                    <button
                                      key={pct}
                                      type="button"
                                      onClick={() => void handleQuickDeduct(p, pct)}
                                      className="px-2 py-1 rounded-lg text-[11px] font-mono font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-400"
                                    >
                                      {pct}%
                                    </button>
                                  ))}
                                </div>
                              )}
                              {(p.has_3mf || p.archive_3mf_path) && (
                                <button
                                  type="button"
                                  onClick={() => void handleDownload3mf(p)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400"
                                >
                                  <Download className="w-3 h-3" />
                                  {t("hist.download_3mf")}
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => void handleCorrectPrintGrams(p)}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-200 dark:bg-cockpit-panel hover:border-bambu-500 border border-slate-300 dark:border-cockpit-border"
                              >
                                <Edit3 className="w-3 h-3" />
                                {t("hist.correct_usage")}
                              </button>
                              {p.cloud_task_id && (
                                <button
                                  type="button"
                                  onClick={() => void handleResyncPrintCloud(p.id)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-sky-500/15 text-sky-400"
                                >
                                  <RefreshCw className="w-3 h-3" />
                                  {t("hist.resync_cloud")}
                                </button>
                              )}
                            </div>
                          )}
                        </div>

                        {p.slot_breakdown && p.slot_breakdown.length > 0 ? (
                          <div className="space-y-2">
                            {p.slot_breakdown.map((sb, idx) => (
                              <div
                                key={idx}
                                className="p-3 rounded-xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border text-xs space-y-1.5"
                              >
                                <div className="flex items-center justify-between font-semibold">
                                  <span>{sb.spool_name || sb.slot_label || `Slot #${idx + 1}`}</span>
                                  <span className="font-mono text-bambu-400">{sb.grams} g</span>
                                </div>
                                {sb.breakdown && (
                                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 pt-1 text-[11px] font-mono text-slate-400 tabular-nums">
                                    <div>{t("hist.base_slicer")}: {sb.breakdown.base_slicer_g} g</div>
                                    <div>
                                      {t("hist.density_factor")}: ×{sb.breakdown.density_factor} ({sb.breakdown.density_source})
                                    </div>
                                    <div>{t("hist.startup_overhead")}: +{sb.breakdown.startup_overhead_g} g</div>
                                    <div>
                                      {t("hist.ams_waste")}: +{sb.breakdown.ams_waste_g} g ({sb.breakdown.ams_swaps})
                                    </div>
                                    <div>
                                      {t("hist.waste_factor")}: +{sb.breakdown.waste_factor_g} g ({sb.breakdown.waste_pct}%)
                                    </div>
                                    <div className="font-bold text-slate-200">
                                      {t("hist.total_deducted")}: {sb.breakdown.total_deducted_g} g
                                    </div>
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        ) : (
                          <div className="text-xs text-slate-400 font-mono">
                            Total: {p.filament_grams} g • {p.filament_type || "PLA"}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}

              {filteredPrints.length > visibleLimit && (
                <div className="flex justify-center pt-2">
                  <button
                    type="button"
                    data-testid="btn-history-show-more"
                    onClick={() => setVisibleLimit((prev) => prev + 200)}
                    className="px-4 py-2 rounded-xl text-xs font-semibold bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border hover:border-bambu-500/50 text-bambu-400"
                  >
                    {t("hist.show_more")} ({filteredPrints.length - visibleLimit})
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* ANALYTICS SUBTAB */}
      {subTab === "analytics" && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
              <div className="flex items-center gap-1.5 text-xs text-slate-400">
                <Disc3 className="w-3.5 h-3.5 text-bambu-500" />
                {t("hist.analytics_filament_cost")}
              </div>
              <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">{sumFilamentCost.toFixed(2)} PLN</div>
            </div>
            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
              <div className="flex items-center gap-1.5 text-xs text-slate-400">
                <Zap className="w-3.5 h-3.5 text-amber-400" />
                {t("hist.analytics_energy_cost")}
              </div>
              <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">{sumEnergyCost.toFixed(2)} PLN</div>
            </div>
            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
              <div className="flex items-center gap-1.5 text-xs text-slate-400">
                <BarChart3 className="w-3.5 h-3.5 text-sky-400" />
                {t("hist.analytics_combined_cost")}
              </div>
              <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">{sumCombinedCost.toFixed(2)} PLN</div>
            </div>
            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
              <div className="flex items-center gap-1.5 text-xs text-slate-400">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                {t("hist.analytics_success_rate")}
              </div>
              <div className="mt-1.5 font-mono font-bold text-xl tabular-nums">{Math.round(successRate)}%</div>
            </div>
          </div>

          {/* Filament Waste & Scrap KPI Strip */}
          <div
            data-testid="analytics-waste-strip"
            className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3"
          >
            <h3 className="font-bold text-sm">{t("hist.analytics_waste")}</h3>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
                <div className="text-slate-400">{t("hist.analytics_purge")}</div>
                <div className="mt-1 font-mono font-bold text-base tabular-nums">
                  {Number(wasteData.completed_purge_grams ?? 0).toFixed(1)} g
                </div>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
                <div className="text-slate-400">{t("hist.analytics_scrap")}</div>
                <div className="mt-1 font-mono font-bold text-base tabular-nums text-amber-400">
                  {Number(wasteData.failed_scrap_grams ?? 0).toFixed(1)} g
                </div>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
                <div className="text-slate-400">{t("hist.analytics_waste_pct")}</div>
                <div className="mt-1 font-mono font-bold text-base tabular-nums">
                  {Number(wasteData.waste_pct ?? 0).toFixed(1)}%
                </div>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
                <div className="text-slate-400">{t("hist.analytics_scrap_cost")}</div>
                <div className="mt-1 font-mono font-bold text-base tabular-nums text-red-400">
                  {Number(wasteData.total_waste_cost_pln ?? 0).toFixed(2)} PLN
                </div>
              </div>
            </div>
          </div>

          {/* Daily Filament Usage (Last 14 Days) */}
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
                      className="flex-1 min-w-[28px] h-full flex flex-col items-center justify-end gap-1"
                      title={`${row.day}: ${row.grams} g (${row.prints_count ?? 1})`}
                    >
                      <span className="text-[10px] font-mono text-slate-400 tabular-nums">
                        {Math.round(Number(row.grams || 0))}g
                      </span>
                      <div className="w-full max-w-[32px] flex-1 flex items-end">
                        <div
                          className="w-full rounded-t-md bg-bambu-500/80 hover:bg-bambu-400 transition-all"
                          style={{ height: `${hPct}%` }}
                        />
                      </div>
                      <span className="text-[10px] font-mono text-slate-500 dark:text-slate-400">{shortDay}</span>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="text-xs text-slate-400 py-4 text-center">{t("hist.no_prints")}</div>
            )}
          </div>

          <div className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
            <h3 className="font-bold text-sm">{t("hist.analytics_by_material")}</h3>
            {materialBreakdown.length > 0 ? (
              <div className="space-y-2.5">
                {materialBreakdown.map((m) => {
                  const maxG = Math.max(1, ...materialBreakdown.map((x) => x.grams || 0));
                  const pct = Math.min(100, Math.round(((m.grams || 0) / maxG) * 100));
                  const cnt = m.prints ?? m.count ?? 0;
                  return (
                    <div key={m.material} className="space-y-1">
                      <div className="flex justify-between text-xs font-mono">
                        <span className="font-semibold">{m.material}</span>
                        <span>
                          {Math.round(m.grams)} g ({cnt})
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
              <div className="text-xs text-slate-400 py-4 text-center">{t("hist.no_prints")}</div>
            )}
          </div>
        </div>
      )}

      {/* SERVICE / MAINTENANCE SUBTAB */}
      {subTab === "service" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border flex items-center justify-between gap-2">
              <div>
                <div className="text-xs text-slate-400">{t("hist.service_motohours")}</div>
                <div className="text-2xl font-mono font-bold tabular-nums mt-1">
                  {(stats?.motogodziny ?? 0).toFixed(1)} h
                </div>
              </div>
              <div className="flex items-center gap-2">
                {transportMode !== "android_standalone" && (
                  <button
                    type="button"
                    onClick={() => {
                      setHoursOffsetInput(String(dashboard?.printer_config?.hours_offset ?? 0));
                      setOffsetOpen(true);
                    }}
                    className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-cockpit-card hover:border-bambu-500 border border-slate-200 dark:border-cockpit-border"
                  >
                    {t("hist.hours_offset_btn")}
                  </button>
                )}
                <Clock className="w-7 h-7 text-bambu-500/70" />
              </div>
            </div>
            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border flex items-center justify-between gap-2">
              <div>
                <div className="text-xs text-slate-400">{t("hist.service_pei_wash")}</div>
                <div className="text-2xl font-mono font-bold tabular-nums mt-1">
                  {settings.prints_since_pei_wash} / {settings.pei_wash_interval_prints}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  data-testid="btn-service-pei-reset"
                  onClick={() => void updateSettings({ prints_since_pei_wash: 0 })}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-sky-500/15 hover:bg-sky-500/25 text-sky-400 border border-sky-500/30"
                >
                  {t("set.pei_wash_reset")}
                </button>
                <Wrench className="w-7 h-7 text-sky-400/70" />
              </div>
            </div>
          </div>

          <div className="space-y-2.5">
            {maintenance.map((m) => {
              const pct = Math.max(0, Math.min(100, Number(m.pct_used || 0)));
              const isDue = m.status === "due" || m.status === "overdue" || pct >= 100;
              const isSoon = m.status === "soon" || pct >= 80;
              return (
                <div
                  key={m.id}
                  className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2.5"
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="font-semibold text-sm">{m.name}</div>
                      {m.description && <div className="text-xs text-slate-400">{m.description}</div>}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                          isDue
                            ? "bg-red-500/20 text-red-400"
                            : isSoon
                              ? "bg-amber-500/20 text-amber-400"
                              : "bg-emerald-500/20 text-emerald-400"
                        }`}
                      >
                        {isDue ? t("hist.service_due") : isSoon ? t("hist.service_soon") : t("hist.service_ok")}
                      </span>
                      <button
                        type="button"
                        onClick={() => void handlePerformMaint(m.id)}
                        className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400"
                      >
                        {t("hist.service_perform")}
                      </button>
                      {transportMode !== "android_standalone" && (
                        <button
                          type="button"
                          onClick={() => void handleDeleteMaint(m.id)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10"
                          title={t("hist.delete_print")}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="space-y-1">
                    <div className="flex justify-between text-[11px] font-mono text-slate-400">
                      <span>{(m.hours_since ?? 0).toFixed(1)} h / {m.interval_hours} h</span>
                      <span>{Math.round(pct)}%</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-slate-200 dark:bg-cockpit-card overflow-hidden">
                      <div
                        className={`h-full rounded-full ${isDue ? "bg-red-500" : isSoon ? "bg-amber-400" : "bg-bambu-500"}`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Add Manual Print Modal */}
      <Modal open={manualPrintOpen} title={t("hist.add_manual")} onClose={() => setManualPrintOpen(false)}>
        <form onSubmit={(e) => void handleAddManualPrint(e)} className="space-y-3 text-sm">
          <label className="block space-y-1">
            <span className="text-xs text-slate-400">{t("hist.manual_title")}</span>
            <input
              required
              value={manualForm.title}
              onChange={(e) => setManualForm({ ...manualForm, title: e.target.value })}
              placeholder={t("hist.manual_title_placeholder")}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <label className="block space-y-1">
            <span className="text-xs text-slate-400">{t("hist.manual_spool")}</span>
            <select
              value={manualForm.spool_id}
              onChange={(e) => setManualForm({ ...manualForm, spool_id: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="">—</option>
              {spools.map((sp) => (
                <option key={sp.id} value={sp.id}>
                  {sp.id > 0 ? `#${sp.id}` : "Offline"} {sp.brand} {sp.material} {sp.subtype} — {sp.color_name} ({Math.round(sp.remaining_g)} g)
                </option>
              ))}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-xs text-slate-400">{t("hist.manual_grams")}</span>
              <input
                type="number"
                step="0.1"
                min="0"
                required
                value={manualForm.filament_grams}
                onChange={(e) => setManualForm({ ...manualForm, filament_grams: e.target.value })}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-xs text-slate-400">{t("hist.manual_minutes")}</span>
              <input
                type="number"
                min="0"
                value={manualForm.duration_minutes}
                onChange={(e) => setManualForm({ ...manualForm, duration_minutes: e.target.value })}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono"
              />
            </label>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setManualPrintOpen(false)} className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card">
              {t("common.cancel")}
            </button>
            <button type="submit" className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white">
              {t("common.save")}
            </button>
          </div>
        </form>
      </Modal>

      {/* Edit Motohours Offset Modal */}
      <Modal open={offsetOpen} title={t("hist.hours_offset_btn")} onClose={() => setOffsetOpen(false)}>
        <form onSubmit={(e) => void handleSaveHoursOffset(e)} className="space-y-3 text-sm">
          <label className="block space-y-1">
            <span className="text-xs text-slate-400">{t("hist.hours_offset_label")}</span>
            <input
              type="number"
              step="0.5"
              min="0"
              required
              value={hoursOffsetInput}
              onChange={(e) => setHoursOffsetInput(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono"
            />
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setOffsetOpen(false)} className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card">
              {t("common.cancel")}
            </button>
            <button type="submit" className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white">
              {t("common.save")}
            </button>
          </div>
        </form>
      </Modal>

      {/* Add Maintenance Task Modal */}
      <Modal open={addMaintOpen} title={t("hist.service_add")} onClose={() => setAddMaintOpen(false)}>
        <form onSubmit={(e) => void handleAddMaint(e)} className="space-y-3 text-sm">
          <input
            required
            placeholder={t("hist.maint_name_placeholder")}
            value={newMaint.name}
            onChange={(e) => setNewMaint({ ...newMaint, name: e.target.value })}
            className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
          />
          <label className="block space-y-1">
            <span className="text-xs text-slate-400">{t("hist.service_interval")}</span>
            <input
              type="number"
              required
              min={1}
              value={newMaint.interval_hours}
              onChange={(e) => setNewMaint({ ...newMaint, interval_hours: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setAddMaintOpen(false)}
              className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card"
            >
              {t("common.cancel")}
            </button>
            <button type="submit" className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white">
              {t("common.save")}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
