import { materialConflict } from "../standalone/slotCheck";
import { ManualPrintModal } from "../components/ManualPrintModal";
import { CsvDownload } from "../components/CsvDownload";
import { ServiceLog } from "../components/ServiceLog";
import { HistoryRange } from "../components/HistoryRange";
import { PrintNote } from "../components/PrintNote";
import { allHistory, matchesHistory, previousPeriod, printTime } from "../standalone/historyRange";
import { forPrinter, serviceProgress } from "../standalone/serviceHistory";
import { ConfirmOutcome, CorrectUsage, HistoryAssignment, needsOutcome } from "../components/HistoryAssignment";
import { RepeatPlan } from "../components/PrintPlanning";
import { canRepeat, isCompleted, replacementIndex } from "../standalone/printPlanning";
import { interruptedLayerRange, unlinkedMaterials, uncertainArchiveColor, historyId, hasUnlinkedUsage, unlinkedGrams, usageLabel } from "../standalone/spoolHistory";
import React, { useEffect, useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Trash2,
  Wrench,
  Plus,
  Clock,
  Search,
  Star,
  CloudDownload,
  Download,
  RefreshCw,
  Edit3,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient, newPendingOp } from "../platform/transport";
import { Modal } from "../components/Modal";
import { AnalyticsPanel } from "../components/AnalyticsPanel";
import type { MaintenanceItem, PrintJob } from "../types/domain";

type HistorySubTab = "prints" | "analytics" | "service";
type PrintStatusFilter = "all" | "completed" | "failed" | "unlinked" | "ready" | "review";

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

// A paired Android WebView has no session cookie for the Pi. Keep the token
// out of image URLs and never send it to external covers or redirect targets.
function PrintThumbnail({ url }: { url: string }) {
  const token = useAppStore((s) => s.transportMode === "android_paired" ? s.pairing.pairToken : "");
  const base = apiClient.getActiveAndroidBase();
  const local = Boolean(token && base) && url.startsWith(apiClient.resolveUrl("/thumbnails/", base));
  const slot = React.useRef<HTMLSpanElement>(null);
  const [blob, setBlob] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFailed(false);
    setBlob("");
    const target = slot.current;
    if (!local || !target) return;
    const controller = new AbortController();
    const { signal } = controller;
    let objectUrl = "";
    async function load() {
      try {
        const response = await fetch(url, {
          headers: { Authorization: `Bearer ${token}` }, signal, redirect: "error", credentials: "omit",
        });
        if (!response.ok) throw new Error("Image unavailable");
        const image = await response.blob();
        if (signal.aborted) return;
        objectUrl = URL.createObjectURL(image);
        setBlob(objectUrl);
      } catch {
        if (!signal.aborted) setFailed(true);
      }
    }
    const observer = new IntersectionObserver((entries) => {
      if (!entries.some(entry => entry.isIntersecting)) return;
      observer.disconnect();
      void load();
    }, { rootMargin: "180px" });
    observer.observe(target);
    return () => {
      observer.disconnect();
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [local, token, url]);
  const src = local ? blob : url;
  return (
    <span ref={slot} hidden={failed} className="w-11 h-11 shrink-0">
      {src && <img src={src} alt="" loading="lazy" onError={() => setFailed(true)}
        className="w-full h-full rounded-xl object-cover bg-slate-900 border border-slate-200 dark:border-cockpit-border" />}
    </span>
  );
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
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [includeEquivalent, setIncludeEquivalent] = useState(false);
  const [savingFavorite, setSavingFavorite] = useState<number | null>(null);
  const [orphanMaterial, setOrphanMaterial] = useState("");
  const [statusFilter, setStatusFilter] = useState<PrintStatusFilter>("all");
  const [visibleLimit, setVisibleLimit] = useState(100);
  const [expandedPrintId, setExpandedPrintId] = useState<number | null>(null);
  const [addMaintOpen, setAddMaintOpen] = useState(false);
  const [service, setService] = useState<{ id: number; name: string; receipt: string } | null>(null);
  const [serviceNote, setServiceNote] = useState("");
  const [logging, setLogging] = useState(false);
  const saveLocalService = useAppStore(s => s.saveLocalService);
  const configured = !!(dashboard?.printer_config?.id || dashboard?.printer_config?.serial_number);
  const [editingId, setEditingId] = useState<number>();
  const [taskReceipt, setTaskReceipt] = useState("");
  const [newMaint, setNewMaint] = useState({ name: "", interval_hours: 100, description: "" });
  const [manualPrintOpen, setManualPrintOpen] = useState(false);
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
  }, [subTab, transportMode, refreshMaintenance]);

  const archived = useAppStore(s => s.archivedSpools);
  const refreshSpools = useAppStore(s => s.refreshSpools);
  useEffect(() => {
    if (transportMode !== "android_standalone") void refreshSpools(true);
  }, [transportMode, refreshSpools]);
  const byId = useMemo(() => new Map([...archived, ...spools].map(sp => [sp.id, sp])), [spools, archived]);
  const review = useMemo(() => {
    const warnings = new Map<number, string>();
    for (const p of prints) {
      if (needsOutcome(p)) {
        warnings.set(p.id,t("hist.outcome"));
        continue;
      }
      if (!isCompleted(p.status) && !/fail|cancel/i.test(p.status)) continue;
      const reasons = [];
      const planned = Number(p.planned_grams || 0);
      if (isCompleted(p.status) && planned > 0 && Math.round(planned * 100) - Math.round(p.filament_grams * 100) > 2)
        reasons.push(t("hist.review_plan") + " " + planned.toFixed(2) + " g");
      if (p.logged_grams != null && Math.abs(Math.round(p.logged_grams * 100) - Math.round(p.filament_grams * 100)) > 10)
        reasons.push(t("hist.review_logged") + " " + p.logged_grams.toFixed(2) + " g");
      if (p.slot_breakdown?.some(sb => materialConflict(sb.filament_type, byId.get(historyId(sb) ?? 0)?.material || sb.material)))
        reasons.push(t("hist.material_conflict"));
      if (reasons.length) warnings.set(p.id, reasons.join(" · "));
    }
    return warnings;
  }, [prints, byId, t]);
  const equivalents = useMemo(() => statusFilter === "ready" && includeEquivalent ? replacementIndex(byId) : undefined,
    [statusFilter, includeEquivalent, byId]);
  const [range, setRange] = useState(allHistory);
  const candidates = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return prints.filter((p) => {
      if (favoritesOnly && !p.is_favorite) return false;
      const st = String(p.status || "").toLowerCase();
      const isOk = isCompleted(st);
      const isFail = st.includes("fail") || st.includes("cancel");
      if (statusFilter === "review" && !review.has(p.id)) return false;
      if (statusFilter === "completed" && !isOk) return false;
      if (statusFilter === "failed" && !isFail) return false;
      if (statusFilter === "unlinked" && !hasUnlinkedUsage(p)) return false;
      if (statusFilter === "ready" && !canRepeat(p, byId, equivalents)) return false;
      if (/^#-?\d+$/.test(q) && q.length !== 7) {
        return p.slot_breakdown?.length ? p.slot_breakdown.some(sb => "#" + historyId(sb) === q) : "#" + p.spool_id === q;
      }
      if (q) {
        const hay = [
          p.title,
          p.filament_type,
          p.notes,
          ...(p.slot_breakdown || []).flatMap(sb => [
            sb.spool_name, sb.slot_label, sb.material, sb.filament_type, sb.color, sb.color_hex, usageLabel(sb, byId.get(sb.spool_id ?? 0)),
          ]),
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [prints, searchQuery, statusFilter, byId, favoritesOnly, equivalents, review]);
  const searchedPrints = useMemo(() => candidates.filter(p => matchesHistory(p, range)), [candidates, range]);

  const groups = useMemo(() => statusFilter === "unlinked" ? unlinkedMaterials(searchedPrints) : [],
    [statusFilter, searchedPrints]);
  const selectedGroup = groups.find(g => g.material === orphanMaterial);
  const filteredPrints = useMemo(() => selectedGroup
    ? searchedPrints.filter(p => selectedGroup.jobs.has(p.id)) : searchedPrints,
    [searchedPrints, selectedGroup]);
  const preceding = useMemo(() => {
    const filter = previousPeriod(range);
    if (!filter) return null;
    const matches = candidates.filter(p => matchesHistory(p, filter));
    if (!selectedGroup) return { filter, rows: matches };
    const previousGroup = unlinkedMaterials(matches).find(g => g.material === selectedGroup.material);
    return { filter, rows: matches.filter(p => previousGroup?.jobs.has(p.id)) };
  }, [candidates, range, selectedGroup]);
  const visiblePrints = useMemo(
    () => filteredPrints.slice(0, visibleLimit),
    [filteredPrints, visibleLimit],
  );

  const toggleFavorite = async (job: PrintJob) => {
    if (savingFavorite !== null) return;
    setSavingFavorite(job.id);
    try {
      const value = !job.is_favorite;
      if (transportMode === "android_standalone") {
        useAppStore.getState().setLocalFavorite(job, value);
      } else {
        const saved = await apiClient.request<PrintJob>(`/api/prints/${job.id}`, {
          method: "PATCH", body: { is_favorite: value },
        });
        if (saved.id !== job.id || !!saved.is_favorite !== value) throw new Error(t("work.saveError"));
        useAppStore.setState(s => ({
          prints: s.prints.map(p => p.id === job.id ? { ...p, is_favorite: value } : p),
        }));
        useAppStore.getState().persistSnapshot();
      }
    } catch { addToast(t("common.error"), "error"); }
    finally { setSavingFavorite(null); }
  };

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

  const handleResyncPrintCloud = async (printId: number) => {
    try {
      await apiClient.request(`/api/prints/${printId}/resync-cloud`, { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshPrints();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const [correcting, setCorrecting] = useState<PrintJob | null>(null);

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
        // The native downloader sends the pairing header to the local server.
        nb.downloadBinaryToDownloads(baseDlUrl, fileName, "application/vnd.ms-package.3dmanufacturing-3dmodel+xml", false);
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

  const handlePerformMaint = async () => {
    if (!service || logging) return;
    setLogging(true);
    try {
      if (transportMode === "android_standalone") applyLocalPerformMaint(service.id, serviceNote, service.receipt);
      else {
        await apiClient.request(`/api/maintenance/${service.id}/perform`, {
          method: "POST", body: { notes: serviceNote.trim(), op_id: service.receipt },
        });
        await refreshMaintenance();
      }
      setService(null);
      addToast(t("common.saved"), "success");
    } catch { addToast(t("common.error"), "error"); }
    finally { setLogging(false); }
  };

  const openTask = (item?: MaintenanceItem) => {
    setEditingId(item?.id);
    setTaskReceipt(newPendingOp(item ? "maint_patch" : "maint_add", {}).id);
    setNewMaint({ name: item?.name ?? "", description: item?.description ?? "", interval_hours: item?.interval_hours ?? 100 });
    setAddMaintOpen(true);
  };

  const handleAddMaint = async (e: React.FormEvent) => {
    e.preventDefault();
    if (logging || !newMaint.name.trim()) return;
    setLogging(true);
    try {
      const draft = { ...newMaint, name: newMaint.name.trim(), description: newMaint.description.trim() };
      if (transportMode === "android_standalone") saveLocalService(draft, editingId, taskReceipt);
      else {
        await apiClient.request(editingId ? `/api/maintenance/${editingId}` : "/api/maintenance", {
          method: editingId ? "PATCH" : "POST",
          body: editingId ? draft : { ...draft, printer_id: dashboard?.printer_config?.id, op_id: taskReceipt },
        });
        await refreshMaintenance();
      }
      setAddMaintOpen(false);
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally { setLogging(false); }
  };

  const stats = dashboard?.stats;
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

        {subTab === "prints" && (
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
            {transportMode !== "android_standalone" && (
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
            )}
          </div>
        )}

        {subTab === "service" && (
          <button
            type="button"
            onClick={() => openTask()}
            disabled={!configured}
            data-testid="service-add"
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-bambu-500 hover:bg-bambu-600 text-white"
          >
            <Plus className="w-4 h-4" />
            {t(configured ? "hist.service_add" : "service.configure")}
          </button>
        )}
      </div>

      {/* PRINTS SUBTAB */}
      {subTab === "prints" && (
        <div className="space-y-3">
          {/* Search + status filters + count badge */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative flex-1 min-w-[150px]">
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
            <button type="button" aria-pressed={favoritesOnly} data-testid="filter-favorites"
              onClick={() => { setFavoritesOnly(!favoritesOnly); setVisibleLimit(100); }}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border border-slate-300 dark:border-cockpit-border aria-pressed:border-amber-500 aria-pressed:bg-amber-400/10">
              <Star size={15} className="text-amber-600 dark:text-amber-400" fill={favoritesOnly ? "currentColor" : "none"} />
              {t("hist.favorites")}
            </button>

            <div className="inline-flex flex-wrap p-0.5 rounded-xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border text-xs">
              {(
                [
                  { id: "all", label: t("hist.filter_all") },
                  { id: "completed", label: t("hist.filter_completed") },
                  { id: "failed", label: t("hist.filter_failed") },
                  { id: "unlinked", label: t("hist.filter_unlinked") },
                  { id: "ready", label: t("plan.ready") },
                  { id: "review", label: t("hist.review") + " (" + review.size + ")" },
                ] as const
              ).map((flt) => (
                <button
                  key={flt.id}
                  type="button"
                  aria-pressed={statusFilter === flt.id}
                  data-testid={`filter-${flt.id}`}
                  onClick={() => {
                    setStatusFilter(flt.id);
                    setOrphanMaterial("");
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
            <CsvDownload data={{ kind: "history", rows: filteredPrints }} />
          </div>
          <HistoryRange source={prints} rows={filteredPrints} filter={range} preceding={preceding}
            partial={totalKnownPrints > prints.length}
            onChange={next => { setRange(next); setOrphanMaterial(""); setVisibleLimit(100); }} />

          {statusFilter === "review" && <p className="text-sm">{t("hist.review_hint")}</p>}
          {statusFilter === "ready" && (
            <div className="text-xs leading-relaxed space-y-1">
              <p className="text-slate-600 dark:text-slate-300">{t("plan.readyHint")}</p>
              <label className="inline-flex items-center gap-2 cursor-pointer py-1 font-semibold">
                <input type="checkbox" className="accent-bambu-500" data-testid="include-equivalent"
                  checked={includeEquivalent} onChange={e => { setIncludeEquivalent(e.target.checked); setVisibleLimit(100); }} />
                {t("plan.include")}
              </label>
            </div>
          )}
          {statusFilter === "unlinked" && (
            <div className="space-y-2">
            <p data-testid="unlinked-total" className="text-xs text-slate-500 dark:text-slate-300">
              {t("hist.unlinked_hint")} <strong>{(selectedGroup?.grams ?? filteredPrints.reduce((sum, p) => sum + unlinkedGrams(p), 0)).toFixed(2)} g</strong>
            </p>
            <div className="flex flex-wrap gap-2">
              {groups.map(g => <button key={g.material} data-testid="unlinked-material" type="button"
                aria-pressed={selectedGroup === g}
                onClick={() => { setOrphanMaterial(selectedGroup === g ? "" : g.material); setVisibleLimit(100); }}
                className="max-w-full [overflow-wrap:anywhere] rounded-lg border px-3 py-2 text-xs font-medium border-slate-400/40 aria-pressed:bg-bambu-500/15 aria-pressed:border-bambu-500">
                {g.material} · {g.jobs.size} · {g.grams.toFixed(2)} g
              </button>)}
            </div>
            </div>
          )}
          {filteredPrints.length === 0 ? (
            <div className="rounded-2xl p-10 text-center bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border text-sm text-slate-400">
              {t("hist.no_prints")}
            </div>
          ) : (
            <div className="space-y-2.5">
              {visiblePrints.map((p) => {
                const expanded = expandedPrintId === p.id;
                const statusLow = String(p.status || "").toLowerCase();
                const isOk = isCompleted(statusLow);
                const isFail = statusLow.includes("fail") || statusLow.includes("cancel");
                const recordedOnly = p.source === "manual" && !p.grams_deducted && p.filament_grams > 0 &&
                  p.slot_breakdown?.some(row => !!row.spool_id);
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
                          <PrintThumbnail key={thumbUrl} url={thumbUrl} />
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span
                              className={`w-2 h-2 rounded-full shrink-0 ${
                                isOk ? "bg-emerald-400" : isFail ? "bg-red-400" : "bg-sky-400"
                              }`}
                            />
                            <span className="font-semibold text-sm truncate">{p.title || `${t("csv.job")} #${p.id}`}</span>
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-3 text-xs font-mono text-slate-400 tabular-nums">
                            <span>{Math.round((p.filament_grams || 0) * 10) / 10} g</span>
                            <span>{formatDuration(p.duration_seconds)}</span>
                            {p.cost_pln ? <span>{p.cost_pln.toFixed(2)} PLN</span> : null}
                            {(p.energy_cost_pln ?? p.energy_pln) ? (
                              <span>⚡ {Number(p.energy_cost_pln ?? p.energy_pln).toFixed(2)} PLN</span>
                            ) : null}
                            <span>{printTime(p)}</span>
                          </div>
                          {review.has(p.id) && <p data-testid="review-reason" className="mt-1 break-words text-xs text-amber-700 dark:text-amber-400">
                            #{p.id} · {p.filament_grams.toFixed(2)} g · {review.get(p.id)}
                          </p>}
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        <button type="button" data-testid="print-favorite" aria-pressed={!!p.is_favorite}
                          title={t(p.is_favorite ? "hist.unstar" : "hist.star")}
                          aria-label={t(p.is_favorite ? "hist.unstar" : "hist.star") + " · " + p.title}
                          disabled={savingFavorite !== null} onClick={() => void toggleFavorite(p)}
                          className="p-2 rounded-lg text-slate-500 dark:text-slate-400 hover:bg-amber-500/10 aria-pressed:text-amber-600 dark:aria-pressed:text-amber-400">
                          <Star size={16} fill={p.is_favorite ? "currentColor" : "none"} />
                        </button>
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
                        <PrintNote job={p} />
                        {needsOutcome(p) && transportMode !== "android_standalone" && <ConfirmOutcome job={p} />}
                        {recordedOnly && <p className="text-xs text-slate-600 dark:text-slate-300">{t("manual.savedOnly")}</p>}
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                            {t("hist.breakdown")}
                          </div>
                          {transportMode !== "android_standalone" && (
                            <div className="flex flex-wrap items-center gap-2">
                              {isFail && !recordedOnly && !p.grams_deducted && (p.planned_grams ?? 0) > 0 && (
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
                              {!recordedOnly && !hasUnlinkedUsage(p) && !p.slot_breakdown?.some(row => !row.spool_id) && <button
                                type="button"
                                onClick={() => setCorrecting(p)}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-200 dark:bg-cockpit-panel hover:border-bambu-500 border border-slate-300 dark:border-cockpit-border"
                              >
                                <Edit3 className="w-3 h-3" />
                                {t("hist.correct_usage")}
                              </button>}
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
                            {p.slot_breakdown.map((sb, idx) => {
                              const details = sb.breakdown ?? sb.accounting;
                              const assignedMaterial = byId.get(historyId(sb) ?? 0)?.material || sb.material;
                              const estimate = ["failed", "cancelled"].includes(p.status) ? interruptedLayerRange(details) : null;
                              return (
                              <div
                                key={idx}
                                className="p-3 rounded-xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border text-xs space-y-1.5"
                              >
                                <div className="flex items-center justify-between font-semibold">
                                  <span className="min-w-0">
                                    {usageLabel(sb, byId.get(sb.spool_id ?? 0)) || sb.slot_label || `Slot #${idx + 1}`}
                                    <span className="block text-[11px] text-slate-500 dark:text-slate-400">
                                      {historyId(sb) ? "#" + historyId(sb) : t("hist.filter_unlinked")}
                                      {!sb.spool_id && sb.history_spool_id ? " · " + t("hist.only") : ""}
                                      {sb.slot_label && sb.spool_name ? " · " + sb.slot_label : ""}
                                    </span>
                                  </span>
                                  <span className="font-mono text-bambu-400 shrink-0">{sb.grams} g</span>
                                </div>
                                {estimate && <div data-testid="stopped-layer-estimate" className="p-2 rounded-lg bg-amber-500/10 text-amber-800 dark:text-amber-300">
                                  <strong>{t("hist.stopped_layer")} {estimate.layer} · {estimate.grams}</strong>
                                  <p>{t("hist.stopped_hint")}</p>
                                </div>}
                                {materialConflict(sb.filament_type, assignedMaterial) && (
                                  <p data-testid="material-conflict" className="text-amber-700 dark:text-amber-400">
                                    {t("hist.material_conflict")} · {sb.filament_type} / {assignedMaterial}
                                  </p>
                                )}
                                {uncertainArchiveColor(sb) && (
                                  <p className="text-amber-700 dark:text-amber-400">{t("hist.placeholder_black")}</p>
                                )}
                                <HistoryAssignment key={String(sb.history_spool_id)} job={p} index={idx} />
                                {details && (
                                  <div data-testid="usage-calculation" className="grid grid-cols-2 sm:grid-cols-3 [overflow-wrap:anywhere] gap-2 pt-1 text-[11px] font-mono text-slate-400 tabular-nums">
                                    <div>{t("hist.base_slicer")}: {details.base_slicer_g} g</div>
                                    <div>
                                      {t("hist.density_factor")}: ×{details.density_factor} ({details.density_source})
                                    </div>
                                    <div>{t("hist.startup_overhead")}: +{details.startup_overhead_g} g</div>
                                    <div>
                                      {t("hist.ams_waste")}: +{details.ams_waste_g} g ({details.ams_swaps})
                                    </div>
                                    <div>
                                      {t("hist.waste_factor")}: +{details.waste_factor_g} g ({details.waste_pct}%)
                                    </div>
                                    <div className="font-bold text-slate-800 dark:text-slate-200">
                                      {t("hist.total_deducted")}: {details.total_deducted_g} g
                                    </div>
                                  </div>
                                )}
                              </div>
                              );
                            })}
                          </div>
                        ) : (
                          <div className="text-xs text-slate-400 font-mono">
                            {p.filament_grams} g {p.filament_type || ""} {p.spool_id ? "#" + p.spool_id : t("hist.filter_unlinked")}
                          </div>
                        )}
                        {isOk && p.filament_grams > 0 && <RepeatPlan job={p} preferEquivalent={!!equivalents} />}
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
      {subTab === "analytics" && <AnalyticsPanel />}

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
            {forPrinter(maintenance, dashboard?.printer_config?.id).map((m) => {
              const { pct, due: isDue, soon: isSoon, since, left } = serviceProgress(m);
              return (
                <div
                  key={m.id}
                  data-testid="service-card"
                  className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="font-semibold text-sm break-words">{m.name}</div>
                      {m.description && <div className="text-xs text-slate-400 break-words">{m.description}</div>}
                      <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                        {t(left < 0 ? "service.overdue" : "service.remaining")} {Math.abs(left).toFixed(1)} h
                      </p>
                    </div>
                    <div className="flex items-center flex-wrap gap-2">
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
                        data-testid="service-done"
                        onClick={() => {
                          setServiceNote("");
                          setService({ id: m.id, name: m.name, receipt: newPendingOp("maint_done", {}).id });
                        }}
                        className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400"
                      >
                        {t("hist.service_perform")}
                      </button>
                      <button type="button" onClick={() => openTask(m)} data-testid="service-edit"
                        className="p-2 rounded-lg text-slate-500 hover:bg-bambu-500/10 dark:text-slate-300"
                        title={t("service.edit")} aria-label={t("service.edit")}>
                        <Edit3 className="w-4 h-4" />
                      </button>
                      {transportMode !== "android_standalone" && (
                        <button
                          type="button"
                          onClick={() => void handleDeleteMaint(m.id)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10"
                          title={t("service.delete")}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="space-y-1">
                    <div className="flex justify-between text-[11px] font-mono text-slate-400">
                      <span>{since.toFixed(1)} h / {m.interval_hours} h</span>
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
          <ServiceLog />
        </div>
      )}

      {correcting && <CorrectUsage job={correcting} close={() => setCorrecting(null)} />}
      {manualPrintOpen && <ManualPrintModal close={() => setManualPrintOpen(false)} />}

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

      {service && <Modal open onClose={() => { if (!logging) setService(null); }} title={t("service.confirm")}>
        <form className="space-y-4 text-sm" onSubmit={event => { event.preventDefault(); void handlePerformMaint(); }}>
          <strong className="block break-words">{service.name}</strong>
          <label className="block text-xs">
            {t("manual.notes")}
            <textarea value={serviceNote} onChange={event => setServiceNote(event.target.value)} rows={3}
              data-testid="service-note" className="mt-1 w-full p-3 rounded-xl bg-slate-100 dark:bg-cockpit-card" />
          </label>
          <div className="flex flex-wrap justify-end gap-2 text-xs">
            <button type="button" disabled={logging} onClick={() => setService(null)} className="rounded-xl px-3 py-2">{t("common.cancel")}</button>
            <button type="submit" disabled={logging} data-testid="confirm-service"
              className="rounded-xl px-4 py-2 font-semibold bg-bambu-500 text-black">{t("common.save")}</button>
          </div>
        </form>
      </Modal>}
      {/* Add Maintenance Task Modal */}
      <Modal open={addMaintOpen} title={t(editingId ? "service.edit" : "hist.service_add")} onClose={() => { if (!logging) setAddMaintOpen(false); }}>
        <form onSubmit={(e) => void handleAddMaint(e)} className="space-y-3 text-sm">
          <input
            required
            data-testid="service-name" aria-label={t("hist.maint_name_placeholder")}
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
              min={1} max={50000} step="any" data-testid="service-hours"
              value={newMaint.interval_hours || ""}
              onChange={(e) => setNewMaint({ ...newMaint, interval_hours: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <label className="block space-y-1">
            <span className="text-xs text-slate-400">{t("service.description")}</span>
            <textarea rows={3} data-testid="service-description" value={newMaint.description}
              onChange={event => setNewMaint({ ...newMaint, description: event.target.value })}
              className="w-full p-3 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={logging} onClick={() => setAddMaintOpen(false)}
              className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card"
            >
              {t("common.cancel")}
            </button>
            <button type="submit" data-testid="service-save" disabled={logging || !newMaint.name.trim()} className="disabled:opacity-50 px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white">
              {t("common.save")}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
