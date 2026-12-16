import { estimatedGross, roundDecimal, round2 } from "../standalone/accountingLocal";
import { dryerClock } from "../standalone/dryer";
import { dryingReview } from "../standalone/dryingPlan";
import { DryingPlan } from "../components/DryingPlan";
import { localUsage, type UsageLog } from "../standalone/spoolHistory";
import { CatalogBrowser } from "../components/CatalogBrowser";
import { Reel } from "../components/Reel";
import { Restock } from "../components/Restock";
import { StockFilters } from "../components/StockFilters";
import { CsvDownload } from "../components/CsvDownload";
import { initialFilter, shelfNames, stockList } from "../standalone/inventory";
import React, { useEffect, useMemo, useState } from "react";
import {
  Plus,
  Search,
  Scale,
  Edit3,
  Flame,
  CheckCircle2,
  Trash2,
  GitMerge,
  ShoppingCart,
  PackageCheck,
  Timer,
  Wrench,
  BarChart3,
  RotateCcw,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient, newPendingOp } from "../platform/transport";
import { delivery, orderParts, splitOrder } from "../standalone/restock";
import { Modal } from "../components/Modal";
import { FilamentCatalogPicker } from "../components/FilamentCatalogPicker";
import type { ShoppingItem, Spool } from "../types/domain";

type SpoolsSubTab = "catalog" | "inventory" | "drying" | "shopping";

function swatchHex(rgba?: string | null): string {
  const clean = String(rgba || "").replace(/^#/, "");
  return clean.length >= 6 ? `#${clean.slice(0, 6)}` : "#00AE42";
}

interface DuplicateSpoolSummary {
  id: number;
  brand?: string;
  material?: string;
  subtype?: string;
  color_name?: string;
  remaining_g?: number;
  is_rfid?: boolean;
}

interface DuplicatePair {
  recommended_keep_id?: number;
  recommended_merge_id?: number;
  keep?: DuplicateSpoolSummary;
  duplicate?: DuplicateSpoolSummary;
  primary_id?: number;
  duplicate_id?: number;
  keep_id?: number;
  drop_id?: number;
  reason?: string;
  primary_name?: string;
  duplicate_name?: string;
}

export const SpoolsScreen: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const lang = useAppStore((s) => s.settings.language);
  const spools = useAppStore((s) => s.spools);
  const slots = useAppStore(s => s.slots);
  const settings = useAppStore(s => s.settings);
  const archivedSpools = useAppStore((s) => s.archivedSpools);
  const dashboard = useAppStore((s) => s.dashboard);
  const active = useAppStore(s => s.live.active_print_filament);
  const shoppingItems = useAppStore((s) => s.shoppingItems);
  const dryingLogs = useAppStore((s) => s.dryingLogs);
  const catalogColors = useAppStore((s) => s.catalogColors);
  const spoolTares = useAppStore((s) => s.spoolTares);
  const transportMode = useAppStore((s) => s.transportMode);
  const refreshAll = useAppStore((s) => s.refreshAll);
  const refreshSpools = useAppStore((s) => s.refreshSpools);
  const refreshShopping = useAppStore((s) => s.refreshShopping);
  const refreshDryingLogs = useAppStore((s) => s.refreshDryingLogs);
  const refreshCatalogs = useAppStore((s) => s.refreshCatalogs);
  const applyLocalSpoolCreate = useAppStore((s) => s.applyLocalSpoolCreate);
  const applyLocalSpoolUpdate = useAppStore((s) => s.applyLocalSpoolUpdate);
  const applyLocalSpoolWeigh = useAppStore((s) => s.applyLocalSpoolWeigh);
  const applyLocalSpoolFinish = useAppStore((s) => s.applyLocalSpoolFinish);
  const applyLocalSpoolRestore = useAppStore((s) => s.applyLocalSpoolRestore);
  const applyLocalSpoolDelete = useAppStore((s) => s.applyLocalSpoolDelete);
  const applyLocalDryerStart = useAppStore((s) => s.applyLocalDryerStart);
  const applyLocalDryerStop = useAppStore((s) => s.applyLocalDryerStop);
  const applyLocalRecordDrying = useAppStore((s) => s.applyLocalRecordDrying);
  const applyLocalDrySnooze = useAppStore((s) => s.applyLocalDrySnooze);
  const applyLocalShopAdd = useAppStore((s) => s.applyLocalShopAdd);
  const applyLocalShopToStock = useAppStore((s) => s.applyLocalShopToStock);
  const applyLocalShopDelete = useAppStore((s) => s.applyLocalShopDelete);
  const addToast = useAppStore((s) => s.addToast);
  const setTab = useAppStore((s) => s.setTab);

  const [subTab, setSubTab] = useState<SpoolsSubTab>("inventory");
  const [search, setSearch] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [inventoryFilter, setInventoryFilter] = useState(initialFilter);

  // Modals
  const [editSpool, setEditSpool] = useState<Partial<Spool> | null>(null);
  const [isNewSpool, setIsNewSpool] = useState(false);
  const [weighTarget, setWeighTarget] = useState<Spool | null>(null);
  const [grossWeight, setGrossWeight] = useState("");
  const [calibrateTareMode, setCalibrateTareMode] = useState(false);
  const [dryTarget, setDryTarget] = useState<Spool | null>(null);
  const [dryTemp, setDryTemp] = useState("55");
  const [dryMinutes, setDryMinutes] = useState("360");
  const [snoozeDays, setSnoozeDays] = useState(7);
  const [dryerNow, setDryerNow] = useState(Date.now);
  function openDryer(sp: Spool) {
    if (sp.dryer_active) {
      setSubTab("drying");
      return;
    }
    const now = Date.now();
    const plan = dryingReview(sp, settings, now);
    setDryerNow(now);
    setDryTemp(plan.known ? String(plan.temp) : "");
    setDryMinutes(plan.known ? String(plan.hours * 60) : "");
    setSnoozeDays(7);
    setDryTarget(sp);
  }
  const prints = useAppStore(s => s.prints);
  const [statsId, setStatsId] = useState<number | null>(null);
  const statsSpool = spools.find(s => s.id === statsId) ?? archivedSpools.find(s => s.id === statsId);
  const [ledger, setLedger] = useState<UsageLog[]>([]);
  const localRows = useMemo(() => statsId == null ? [] : localUsage(prints, statsId), [prints, statsId]);
  const fromPrints = !ledger.length || transportMode === "android_standalone";
  const spoolLogs = fromPrints ? localRows : [
    ...ledger, ...localRows.filter(row => row.historyOnly && !ledger.some(log => log.print_id === row.print_id)),
  ].sort((a, b) => (b.event_time || "").localeCompare(a.event_time || ""));
  const loggedGrams = spoolLogs.reduce((sum, row) => sum + (Number(row.grams_used) || 0), 0);
  const difference = (statsSpool?.weight_used || 0) - loggedGrams;
  const [logsLoading, setLogsLoading] = useState(false);
  const [dupModalOpen, setDupModalOpen] = useState(false);
  const [dupPairs, setDupPairs] = useState<DuplicatePair[]>([]);
  const [shopModalOpen, setShopModalOpen] = useState(false);
  const [newShop, setNewShop] = useState({
    brand: "Bambu Lab",
    material: "PLA",
    subtype: "Basic",
    color_name: "",
    rgba: "#00AE42",
    label_weight: 1000,
    spool_qty: 0,
    refill_qty: 1,
    notes: "",
  });
  const [shopSaving, setShopSaving] = useState(false);
  const [shopReceipt, setShopReceipt] = useState("");
  const [shoppingSearch, setShoppingSearch] = useState("");
  const [deliveryForm, setDeliveryForm] = useState<{
    item: ShoppingItem; spools: number; refills: number; receipt: string;
  } | null>(null);
  const preview = deliveryForm && delivery(deliveryForm.item, deliveryForm);
  const split = splitOrder(newShop.spool_qty, newShop.refill_qty);
  const visibleOrder = shoppingItems.filter(it => [it.brand, it.material, it.subtype, it.color_name, it.note, it.notes]
    .filter(Boolean).join(" ").toLowerCase().includes(shoppingSearch.trim().toLowerCase()));

  useEffect(() => {
    if (catalogColors.length === 0) void refreshCatalogs();
  }, [catalogColors.length, refreshCatalogs]);

  useEffect(() => {
    if (showArchived) void refreshSpools(true);
  }, [showArchived, refreshSpools]);

  useEffect(() => {
    if (subTab === "drying") void refreshDryingLogs();
    if (subTab === "shopping") void refreshShopping();
  }, [subTab, refreshDryingLogs, refreshShopping]);

  const displayedSpools = useMemo(() => {
    const current = transportMode !== "android_standalone" ? spools : spools.map(sp => {
      const { state } = dryingReview(sp, settings, dryerNow);
      return { ...sp, drying_status: { ...sp.drying_status, level: state } };
    });
    const base = showArchived ? [...current, ...archivedSpools] : current;
    const q = search.trim().toLowerCase();
    if (!q) return base;
    if (/^#-?\d+$/.test(q) && q.length !== 7) return base.filter(s => "#" + s.id === q);
    return base.filter((s) =>
      [swatchHex(s.rgba), "#" + s.id, s.brand, s.material, s.subtype, s.color_name, s.notes, s.storage_location,
        s.ean_barcode, s.other_mount?.name].filter(Boolean).join(" ").toLowerCase().includes(q),
    );
  }, [spools, archivedSpools, showArchived, search, dryerNow, settings, transportMode]);

  const materials = useMemo(() => [...new Set([...spools, ...archivedSpools]
    .map(sp => sp.material.trim().toUpperCase()).filter(Boolean))].sort(), [spools, archivedSpools]);
  const locations = useMemo(() => shelfNames([...spools, ...archivedSpools]), [spools, archivedSpools]);
  const inventory = useMemo(() => stockList(displayedSpools, slots, active, settings, inventoryFilter),
    [displayedSpools, slots, active, settings, inventoryFilter]);

  const openAddSpool = () => {
    setIsNewSpool(true);
    setEditSpool({
      brand: "Bambu Lab",
      material: "PLA",
      subtype: "Basic",
      color_name: "Bambu Green",
      rgba: "00AE42FF",
      label_weight: 1000,
      core_weight: 250,
      cost_per_kg: 80,
      density_g_cm3: 1.24,
      flow_ratio: null,
      pa_k: null,
      notes: "",
    });
  };

  const openEditSpool = (sp: Spool) => {
    setIsNewSpool(false);
    setEditSpool({ ...sp, dry_interval_days: sp.dry_interval_days ?? sp.drying?.custom_interval_days ?? null });
  };

  const handleSaveSpool = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editSpool) return;
    const rgbaClean = String(editSpool.rgba || "00AE42").replace(/^#/, "").toUpperCase();
    const rgbaFull = rgbaClean.length === 6 ? rgbaClean + "FF" : rgbaClean;

    const payload = {
      brand: String(editSpool.brand || "Bambu Lab").trim(),
      material: String(editSpool.material || "PLA").trim(),
      subtype: String(editSpool.subtype || "").trim(),
      color_name: String(editSpool.color_name || "Custom").trim(),
      rgba: rgbaFull,
      label_weight: Number(editSpool.label_weight || 1000),
      core_weight: Number(editSpool.core_weight ?? 250),
      cost_per_kg: Number(editSpool.cost_per_kg ?? settings.default_cost_per_kg),
      dry_interval_days: editSpool.dry_interval_days ?? null,
      clear_custom_dry_interval: !isNewSpool && editSpool.dry_interval_days == null,
      density_g_cm3: editSpool.density_g_cm3 ? Number(editSpool.density_g_cm3) : null,
      flow_ratio: editSpool.flow_ratio ? Number(editSpool.flow_ratio) : null,
      pa_k: editSpool.pa_k ?? null,
      notes: String(editSpool.notes || ""),
      storage_location: editSpool.storage_location?.trim() || "",
      ean_barcode: editSpool.ean_barcode?.trim() || "",
    };

    try {
      if (transportMode === "android_standalone") {
        if (isNewSpool) {
          applyLocalSpoolCreate(payload);
        } else if (editSpool.id) {
          applyLocalSpoolUpdate(editSpool.id, payload);
        }
        setEditSpool(null);
        addToast(t("common.saved"), "success");
        return;
      }

      if (isNewSpool) {
        await apiClient.request("/api/spools", { method: "POST", body: payload });
      } else if (editSpool.id) {
        await apiClient.request(`/api/spools/${editSpool.id}`, { method: "PATCH", body: payload });
      }
      setEditSpool(null);
      addToast(t("common.saved"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleWeighSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!weighTarget) return;
    const gross = Number(grossWeight);
    if (!Number.isFinite(gross) || gross < 0 || gross > 50000) return;

    try {
      if (calibrateTareMode) {
        const labelW = Number(weighTarget.label_weight || 1000);
        const computedTare = roundDecimal(gross - labelW, 1);
        if (computedTare < 0 || computedTare > 1000) {
          addToast(`${t("common.error")}: tare ${computedTare} g`, "error");
          return;
        }
        if (transportMode === "android_standalone") {
          applyLocalSpoolUpdate(weighTarget.id, { core_weight: computedTare, weight_used: 0 });
          setWeighTarget(null);
          setGrossWeight("");
          setCalibrateTareMode(false);
          addToast(`${t("spools.tare_calibrated")}: ${computedTare} g`, "success");
          return;
        }
        await apiClient.request(`/api/spools/${weighTarget.id}/calibrate-tare`, {
          method: "POST",
          body: { new_full_gross_g: gross, label_weight_g: labelW, reset_used_to_zero: true },
        });
        setWeighTarget(null);
        setGrossWeight("");
        setCalibrateTareMode(false);
        addToast(`${t("spools.tare_calibrated")}: ${computedTare} g`, "success");
        await refreshAll(true);
        return;
      }

      if (transportMode === "android_standalone") {
        const cal = applyLocalSpoolWeigh(weighTarget.id, gross);
        setWeighTarget(null);
        setGrossWeight("");
        if (cal?.updated) {
          addToast(`${t("spools.ema_calibrated")}: ${cal.new_waste_pct}%`, "success");
        } else if (cal?.reason === "outlier") {
          addToast(t("spools.ema_outlier"), "info");
        } else {
          addToast(t("common.saved"), "success");
        }
        return;
      }

      const res = await apiClient.request<{
        waste_calibration?: { updated?: boolean; reason?: string; new_waste_pct?: number };
      }>(`/api/spools/${weighTarget.id}/weigh`, {
        method: "POST",
        body: { gross_weight_g: gross },
      });

      setWeighTarget(null);
      setGrossWeight("");
      if (res.waste_calibration?.updated) {
        addToast(`${t("spools.ema_calibrated")}: ${res.waste_calibration.new_waste_pct}%`, "success");
      } else if (res.waste_calibration?.reason === "outlier") {
        addToast(t("spools.ema_outlier"), "info");
      } else {
        addToast(t("common.saved"), "success");
      }
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleDeleteDryingLog = async (logId: number) => {
    try {
      await apiClient.request(`/api/drying-logs/${logId}`, { method: "DELETE" });
      addToast(t("common.saved"), "success");
      await refreshDryingLogs();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleClearDryingLogs = async () => {
    if (!window.confirm(t("spools.confirm_clear_drying"))) return;
    try {
      await apiClient.request("/api/drying-logs/clear", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshDryingLogs();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleFinishSpool = async (sp: Spool) => {
    if (!window.confirm(`${t("spools.finish")}: ${sp.color_name}?`)) return;
    try {
      if (transportMode === "android_standalone") {
        applyLocalSpoolFinish(sp.id);
        addToast(t("common.saved"), "success");
        return;
      }
      await apiClient.request(`/api/spools/${sp.id}/finish`, { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshAll(true);
      if (showArchived) await refreshSpools(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleUndoFinish = async (sp: Spool) => {
    try {
      if (transportMode === "android_standalone") {
        applyLocalSpoolRestore(sp.id);
        addToast(t("common.saved"), "success");
        return;
      }
      await apiClient.request(`/api/spools/${sp.id}/undo-finish`, { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshAll(true);
      await refreshSpools(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleSnoozeDrying = async (sp: Spool) => {
    try {
      if (transportMode === "android_standalone") {
        applyLocalDrySnooze(sp.id, snoozeDays);
        setDryTarget(null);
        addToast(t("common.saved"), "success");
        return;
      }
      await apiClient.request(`/api/spools/${sp.id}/snooze-drying`, {
        method: "POST",
        body: { days: snoozeDays, disable_permanently: false },
      });
      setDryTarget(null);
      addToast(t("common.saved"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  useEffect(() => {
    if (statsId == null || transportMode === "android_standalone") {
      setLogsLoading(false);
      return;
    }
    let active = true;
    setLogsLoading(true);
    apiClient.request<UsageLog[] | { items?: UsageLog[] }>(
      `/api/spools/${statsId}/logs?limit=5000`,
    ).then(res => {
      if (active) setLedger(Array.isArray(res) ? res : res.items || []);
    }).catch(() => {
      if (active) setLedger([]);
    }).finally(() => {
      if (active) setLogsLoading(false);
    });
    return () => { active = false; };
  }, [statsId, transportMode]);

  const handleDeleteSpool = async (sp: Spool) => {
    if (!window.confirm(`${t("spools.delete")}: ${sp.color_name}?`)) return;
    try {
      if (transportMode === "android_standalone") {
        applyLocalSpoolDelete(sp.id);
        addToast(t("common.saved"), "success");
        return;
      }
      await apiClient.request(`/api/spools/${sp.id}`, { method: "DELETE" });
      addToast(t("common.saved"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleStartDryer = async (mode: "start" | "log") => {
    if (!dryTarget) return;
    const temp = Number(dryTemp);
    const mins = Number(dryMinutes);
    if (!Number.isInteger(temp) || temp < 30 || temp > 150 || !Number.isInteger(mins) || mins < 15 || mins > 4320) {
      addToast(t("spools.dryer_invalid"), "error");
      return;
    }
    const hours = mins / 60;
    if (transportMode === "android_standalone") {
      if (mode === "start") {
        applyLocalDryerStart(dryTarget.id, hours, temp);
      } else {
        applyLocalRecordDrying(dryTarget.id, hours, temp);
      }
      setDryTarget(null);
      addToast(t("common.saved"), "success");
      return;
    }
    try {
      if (mode === "start") {
        await apiClient.request(`/api/spools/${dryTarget.id}/dryer/start`, {
          method: "POST",
          body: { temp_c: temp, duration_hours: hours },
        });
      } else {
        await apiClient.request(`/api/spools/${dryTarget.id}/dry`, {
          method: "POST",
          body: { temp_c: temp, duration_hours: hours },
        });
      }
      setDryTarget(null);
      addToast(t("common.saved"), "success");
      await refreshAll(true);
      await refreshDryingLogs();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleStopDryer = async (sp: Spool, complete = true) => {
    if (transportMode === "android_standalone") {
      applyLocalDryerStop(sp.id, complete);
      addToast(t("common.saved"), "success");
      return;
    }
    try {
      await apiClient.request(`/api/spools/${sp.id}/dryer/stop`, { method: "POST", body: { complete } });
      addToast(t("common.saved"), "success");
      await refreshAll(true);
      await refreshDryingLogs();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const openDuplicatesModal = async () => {
    setDupModalOpen(true);
    try {
      const res = await apiClient.request<{ duplicates?: DuplicatePair[]; pairs?: DuplicatePair[] }>("/api/spools/duplicates");
      setDupPairs(res.duplicates || res.pairs || []);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleMergePair = async (pair: DuplicatePair) => {
    const keepId = pair.recommended_keep_id ?? pair.keep?.id ?? pair.keep_id ?? pair.primary_id;
    const dropId = pair.recommended_merge_id ?? pair.duplicate?.id ?? pair.drop_id ?? pair.duplicate_id;
    if (!keepId || !dropId) return;
    try {
      await apiClient.request("/api/spools/merge", {
        method: "POST",
        body: { keep_spool_id: keepId, merge_spool_id: dropId },
      });
      addToast(t("common.saved"), "success");
      await refreshAll(true);
      await openDuplicatesModal();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleAddShoppingItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (shopSaving || !split) return;
    setShopSaving(true);
    try {
      const draft = { ...newShop, ...split, quantity: split.qty, notes: newShop.notes.trim() };
      if (transportMode === "android_standalone") {
        applyLocalShopAdd({ ...draft, receipt: shopReceipt });
      } else {
        const hx = newShop.rgba.replace(/^#/, "").toUpperCase();
        await apiClient.request("/api/shopping-list", {
          method: "POST",
          body: { ...draft, op_id: shopReceipt, color_hex: swatchHex(newShop.rgba), rgba: hx.length === 6 ? hx + "FF" : hx },
        });
        await refreshShopping();
      }
      setShopModalOpen(false);
      setShoppingSearch("");
      setNewShop({ ...newShop, notes: "", spool_qty: 0, refill_qty: 1 });
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(transportMode === "android_standalone" ? t("set.storage_error") :
        err instanceof Error ? err.message : t("common.error"), "error");
    } finally { setShopSaving(false); }
  };

  const handleShopToStock = async (item: ShoppingItem) => {
    const form = deliveryForm?.item.id === item.id ? deliveryForm : undefined;
    const batch = delivery(item, form);
    if (!batch || shopSaving) return;
    setShopSaving(true);
    try {
      if (transportMode === "android_standalone") {
        const current = useAppStore.getState().shoppingItems.find(it => it.id === item.id);
        if (!current || orderParts(current).qty !== batch.request.expected_qty ||
            orderParts(current).refills !== batch.request.expected_refill_qty) {
          setDeliveryForm(null);
          addToast(t("delivery.changed"), "error");
          return;
        }
        applyLocalShopToStock(item.id, form);
      } else {
        await apiClient.request(`/api/shopping-list/${item.id}/to-stock`, { method: "POST",
          body: { ...batch.request, op_id: form?.receipt || newPendingOp("shop_to_stock", {}).id } });
        await refreshShopping();
        await refreshAll(true);
      }
      setDeliveryForm(null);
      addToast(t("stock.stocked"), "success");
    } catch (error) {
      if ([404, 412].includes((error as { status?: number })?.status ?? 0)) {
        setDeliveryForm(null);
        addToast(t("delivery.changed"), "error");
        await refreshShopping();
      } else if ((error as { status?: number })?.status === 426) addToast(t("sync.upgradeHost"), "error");
      else addToast(t(transportMode === "android_standalone" ? "set.storage_error" : "common.error"), "error");
    } finally { setShopSaving(false); }
  };

  const handleDeleteShoppingItem = async (itemId: number) => {
    try {
      if (transportMode === "android_standalone") {
        applyLocalShopDelete(itemId);
        addToast(t("common.saved"), "success");
        return;
      }
      await apiClient.request(`/api/shopping-list/${itemId}`, { method: "DELETE" });
      addToast(t("common.saved"), "success");
      await refreshShopping();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  useEffect(() => {
    if (subTab !== "drying" && subTab !== "inventory") return;
    setDryerNow(Date.now());
    const clock = setInterval(() => setDryerNow(Date.now()), subTab === "drying" ? 5000 : 60000);
    return () => clearInterval(clock);
  }, [subTab]);
  const activeDryerSpools = spools.filter((s) => Boolean(s.dryer_active));
  const forecast = dashboard?.filament_shopping_list;

  return (
    <div className="space-y-5" data-testid="screen-spools">
      {/* Sub-navigation bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex p-1 rounded-xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
          {(
            [
              { id: "inventory", label: t("spools.sub_inventory") },
              { id: "catalog", label: t("catalog.tab") },
              { id: "drying", label: t("spools.sub_drying") },
              { id: "shopping", label: t("spools.sub_shopping") },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              data-testid={`spools-sub-${item.id}`}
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

        <div className="flex flex-wrap items-center gap-2">
          {subTab === "inventory" && (
            <>
              {transportMode !== "android_standalone" && (
                <button
                  type="button"
                  onClick={() => void openDuplicatesModal()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border hover:border-bambu-500/50"
                >
                  <GitMerge className="w-3.5 h-3.5" />
                  {t("spools.check_duplicates")}
                </button>
              )}
              <button
                type="button"
                onClick={() => setTab("settings")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border hover:border-bambu-500/50"
              >
                <Wrench className="w-3.5 h-3.5" />
                {t("spools.repair_accounting")}
              </button>
              <button
                type="button"
                data-testid="btn-add-spool"
                onClick={openAddSpool}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-bambu-500 hover:bg-bambu-600 text-white"
              >
                <Plus className="w-4 h-4" />
                {t("spools.add_spool")}
              </button>
            </>
          )}
          {subTab === "shopping" && (
            <button
              type="button"
              data-testid="order-add"
              onClick={() => { setShopReceipt(newPendingOp("shop_add", {}).id); setShopModalOpen(true); }}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-bambu-500 hover:bg-bambu-600 text-white"
            >
              <Plus className="w-4 h-4" />
              {t("spools.shop_add")}
            </button>
          )}
        </div>
      </div>

      {subTab === "catalog" && (
        <CatalogBrowser colors={catalogColors} tares={spoolTares} onAdd={selection => {
          openAddSpool();
          setEditSpool(prev => ({ ...prev, ...selection }));
        }} />
      )}

      {/* INVENTORY SUBTAB */}
      {subTab === "inventory" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={t("spools.search_placeholder")}
                data-testid="roll-search"
                className="w-full pl-9 pr-3 py-2 rounded-xl text-sm bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border focus:outline-none focus:border-bambu-500"
              />
            </div>
            <label className="inline-flex items-center gap-2 text-xs font-medium cursor-pointer select-none">
              <input
                type="checkbox"
                checked={showArchived}
                onChange={(e) => setShowArchived(e.target.checked)}
                className="rounded accent-bambu-500"
              />
              {t("spools.show_archived")}
            </label>
          </div>

          <StockFilters filter={inventoryFilter} change={setInventoryFilter} list={inventory} materials={materials} locations={locations} />
          {inventory.rows.length === 0 ? (
            <div className="rounded-2xl p-10 text-center bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border text-sm text-slate-400">
              {t("spools.empty_state")}
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {inventory.rows.map(({ sp, projected, left, slots: assigned }) => {
                const hex = swatchHex(sp.rgba);
                const pct = sp.label_weight > 0 ? Math.max(0, Math.min(100, (left / sp.label_weight) * 100)) : 0;
                return (
                  <div
                    key={sp.id}
                    data-testid="inventory-roll"
                    data-roll-id={sp.id}
                    className={`rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border flex flex-col justify-between gap-3 ${
                      sp.archived ? "opacity-65" : ""
                    }`}
                  >
                    <div className="space-y-3">
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-3 min-w-0">
                          <div className="w-16 shrink-0"><Reel color={hex} fraction={pct/100} /></div>
                          <div className="min-w-0">
                            <div className="font-bold text-sm truncate">{sp.color_name}</div>
                            <div className="text-xs text-slate-500 dark:text-cockpit-muted truncate">
                              {sp.brand} • {sp.material} {sp.subtype}
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {Boolean(sp.is_rfid) && (
                            <span className="px-1.5 py-0.5 rounded bg-bambu-500/15 text-bambu-400 text-[10px] font-bold">
                              {t("spools.rfid_badge")}
                            </span>
                          )}
                          {(sp.drying_status?.level === "due" || sp.drying_status?.level === "overdue") && (
                            <span className="px-1.5 py-0.5 rounded bg-orange-500/20 text-orange-400 text-[10px] font-bold">
                              💧 {t("spools.drying_due")}
                            </span>
                          )}
                          {sp.drying_status?.level === "soon" && (
                            <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-400 text-[10px] font-bold">
                              {t("spools.drying_soon")}
                            </span>
                          )}
                          {Boolean(sp.archived) && (
                            <span className="px-1.5 py-0.5 rounded bg-slate-500/20 text-slate-400 text-[10px] font-bold">
                              {t("spools.archived_badge")}
                            </span>
                          )}
                        </div>
                      </div>

                      {sp.storage_location && <button type="button" className="max-w-full text-xs font-medium text-left
                        rounded-lg px-2 py-1 bg-slate-100 dark:bg-cockpit-card [overflow-wrap:anywhere]"
                        data-testid="shelf-name" title={t("shelf.filter")}
                        aria-pressed={inventoryFilter.location === sp.storage_location.trim()}
                        onClick={() => setInventoryFilter({ ...inventoryFilter,
                          location: inventoryFilter.location === sp.storage_location?.trim() ? undefined : sp.storage_location?.trim() })}>
                        {t("shelf.location")} · {sp.storage_location}
                      </button>}
                      <div className="space-y-1">
                        <div className="flex justify-between text-xs font-mono tabular-nums">
                          <span>
                            {projected ? t("work.estimate") : t("spools.remaining")}: <strong>{Math.round(left)} g</strong>
                            {!!assigned.length && <span className="ml-1 font-semibold [overflow-wrap:anywhere]">· {assigned.join(", ")}</span>}
                          </span>
                          <span className="text-slate-400">{Math.round(pct)}%</span>
                        </div>
                        <div className="h-2 rounded-full bg-slate-200 dark:bg-cockpit-card overflow-hidden">
                          <div className="h-full rounded-full" style={{ width: `${pct}%`, backgroundColor: hex }} />
                        </div>
                        <div className="flex flex-wrap gap-2 pt-1 text-[11px] font-mono text-slate-400">
                          {sp.id > 0 ? (
                            <span>#{sp.id}</span>
                          ) : (
                            <span className="text-amber-400">Offline</span>
                          )}
                          {sp.density_g_cm3 ? <span>{sp.density_g_cm3} g/cm³</span> : null}
                          {sp.flow_ratio ? <span>FR {sp.flow_ratio}</span> : null}
                          {sp.pa_k ? <span>K {sp.pa_k}</span> : null}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-200 dark:border-cockpit-border">
                      <button
                        type="button"
                        onClick={() => {
                          setWeighTarget(sp);
                          setGrossWeight(String(estimatedGross(sp)));
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400"
                      >
                        <Scale className="w-3.5 h-3.5" />
                        {t("spools.weigh")}
                      </button>
                      <button
                        type="button"
                        onClick={() => openEditSpool(sp)}
                        data-testid="roll-edit"
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                        {t("spools.edit")}
                      </button>
                      <button
                        type="button"
                        onClick={() => openDryer(sp)}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-orange-500/15 hover:bg-orange-500/25 text-orange-400"
                      >
                        <Flame className="w-3.5 h-3.5" />
                        {t(sp.dryer_active ? "spools.dryer_active" : "spools.dry")}
                      </button>
                      <button
                        type="button"
                        data-testid="btn-spool-stats"
                        onClick={() => { setLedger([]); setStatsId(sp.id); }}
                        className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg text-xs font-medium text-slate-400 hover:text-sky-400 hover:bg-sky-500/10"
                        title={t("spools.stats_logs")}
                      >
                        <BarChart3 className="w-3.5 h-3.5" />
                      </button>
                      {!sp.archived ? (
                        <button
                          type="button"
                          onClick={() => void handleFinishSpool(sp)}
                          className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg text-xs font-medium text-slate-400 hover:text-emerald-400 hover:bg-emerald-500/10"
                          title={t("spools.finish")}
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => void handleUndoFinish(sp)}
                          className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg text-xs font-medium text-emerald-400 hover:bg-emerald-500/15"
                          title={t("spools.undo_finish")}
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void handleDeleteSpool(sp)}
                        className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg text-xs font-medium text-slate-400 hover:text-red-400 hover:bg-red-500/10 ml-auto"
                        title={t("spools.delete")}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* DRYING SUBTAB */}
      {subTab === "drying" && (
        <div className="space-y-4">
          {activeDryerSpools.length > 0 && (
            <div className="rounded-2xl p-4 bg-orange-500/10 border border-orange-500/30 space-y-3">
              <div className="flex items-center gap-2 font-bold text-sm text-orange-400">
                <Timer className="w-4 h-4" />
                {t("spools.dryer_active")}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {activeDryerSpools.map((sp) => {
                  const clock = dryerClock(sp, dryerNow);
                  return (
                    <div key={sp.id} data-testid="dryer-session"
                      className="rounded-xl p-3 bg-white/80 dark:bg-cockpit-panel border border-orange-500/30 space-y-3">
                      <div className="font-semibold text-sm [overflow-wrap:anywhere]">{sp.color_name} ({sp.material})</div>
                      <div className="flex flex-wrap justify-between gap-1 text-xs font-mono">
                        <span className="text-orange-500">
                          {sp.dryer_active?.temp_c ?? "—"}°C · {clock?.remaining ?? sp.dryer_active?.remaining_minutes ?? 0} min
                        </span>
                        {clock && <span>{t("spools.dryer_end")} {new Date(clock.until).toLocaleString(
                          lang === "pl" ? "pl-PL" : "en-GB",
                          { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" },
                        )}</span>}
                      </div>
                      {clock && <progress className="block h-1.5 w-full accent-orange-500"
                        aria-label={t("spools.dryer_active")} max={100} value={clock.percent} />}
                      <div className="flex flex-wrap gap-2">
                        <button type="button" className="text-xs px-2 py-2 text-slate-500 dark:text-slate-300"
                          onClick={() => void handleStopDryer(sp, false)}>
                          {t("spools.dryer_cancel")}
                        </button>
                        <button type="button" onClick={() => void handleStopDryer(sp)}
                          className="px-3 py-2 rounded-lg bg-orange-500 text-black text-xs font-semibold">
                          {t("spools.dryer_stop")}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          <DryingPlan now={dryerNow} open={openDryer} />
          <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-bold text-sm">{t("spools.drying_history")}</h3>
              {dryingLogs.length > 0 && transportMode !== "android_standalone" && (
                <button
                  type="button"
                  onClick={() => void handleClearDryingLogs()}
                  className="px-2.5 py-1 rounded-lg text-[11px] font-medium text-red-400 bg-red-500/10 hover:bg-red-500/20"
                >
                  {t("spools.clear_drying_logs")}
                </button>
              )}
            </div>
            {dryingLogs.length === 0 ? (
              <div className="text-xs text-slate-400 py-4 text-center">{t("spools.dryer_empty")}</div>
            ) : (
              <div className="divide-y divide-slate-200 dark:divide-cockpit-border">
                {dryingLogs.slice(0, 30).map((log) => (
                  <div key={log.id} data-testid="drying-row"
                    className="py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                    <div className="min-w-0">
                      <span className="font-semibold [overflow-wrap:anywhere]">{log.spool_name || `#${log.spool_id}`}</span>
                      <span className="block mt-1 text-slate-500 dark:text-slate-400 font-mono">
                        {log.temp_c ?? "—"}°C •{" "}
                        {typeof log.duration_hours === "number" && log.duration_hours > 0
                          ? `${Math.round(log.duration_hours * 60)} min`
                          : `${log.duration_minutes ?? 0} min`}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="font-mono text-slate-400">{String(log.dried_at || "").replace("T", " ").slice(0, 16) + " UTC"}</span>
                      {transportMode !== "android_standalone" && log.id > 0 && (
                        <button
                          type="button"
                          onClick={() => void handleDeleteDryingLog(log.id)}
                          className="p-1 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10"
                          title={t("spools.delete")}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* SHOPPING SUBTAB */}
      {subTab === "shopping" && (
        <div className="space-y-4">
          <Restock />
          {forecast && forecast.items && forecast.items.length > 0 && (
            <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="font-bold text-sm flex items-center gap-2">
                  <ShoppingCart className="w-4 h-4 text-bambu-500" />
                  {t("spools.shop_forecast")}
                </h3>
                <span className="text-xs font-mono text-slate-400">
                  ~{Math.round(forecast.estimated_total_pln || 0)} PLN
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {forecast.items.map((it, idx) => (
                  <div
                    key={idx}
                    className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex items-center justify-between gap-2"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <span
                        className="w-5 h-5 rounded-full shrink-0"
                        style={{ backgroundColor: swatchHex(it.rgba) }}
                      />
                      <div className="min-w-0">
                        <div className="text-xs font-semibold truncate">
                          {it.material} {it.subtype} — {it.color_name}
                        </div>
                        <div className="text-[11px] font-mono text-slate-400">
                          {Math.round(it.remaining_g)} g •{" "}
                          {it.recommended_format === "refill" ? t("spools.shop_refill") : t("spools.shop_with_spool")}
                        </div>
                      </div>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold shrink-0 ${
                        it.urgency === "order_now"
                          ? "bg-red-500/20 text-red-400"
                          : "bg-amber-500/20 text-amber-400"
                      }`}
                    >
                      {it.urgency === "order_now" ? t("spools.shop_order_now") : t("spools.shop_order_soon")}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
            <div className="flex flex-wrap justify-between items-center gap-2">
              <h3 className="font-bold text-sm">{t("spools.shop_manual")}</h3>
              <CsvDownload data={{ kind: "shopping", rows: visibleOrder.filter(it => !it.bought) }} />
            </div>
            {(shoppingItems.length > 1 || shoppingSearch) && <input type="search" value={shoppingSearch}
              placeholder={t("order.find")} aria-label={t("order.find")} onChange={event => setShoppingSearch(event.target.value)}
              data-testid="order-search" className="w-full px-3 py-2 text-sm rounded-xl bg-slate-100 dark:bg-cockpit-card" />}
            {visibleOrder.length === 0 ? (
              <div className="text-xs text-slate-400 py-6 text-center">{t(shoppingSearch ? "order.noMatch" : "stock.empty")}</div>
            ) : (
              <div className="space-y-2">
                {visibleOrder.map((it) => {
                  const qtyVal = Number(it.qty ?? it.quantity ?? 1);
                  const swatch = swatchHex(it.hex || it.rgba);
                  return (
                    <div
                      key={it.id}
                      data-testid="shopping-item"
                      className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex flex-wrap items-center justify-between gap-3"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <span
                          className="w-5 h-5 rounded-full shrink-0 border border-black/15 dark:border-white/20"
                          style={{ backgroundColor: swatch }}
                        />
                        <div className="min-w-0">
                          <div className="text-sm font-semibold truncate">
                            {it.brand} {it.material} {it.subtype} — {it.color_name} (×{qtyVal})
                          </div>
                          <div className="text-xs text-slate-400 font-mono break-words">
                            {it.refill_qty && it.spool_qty
                              ? `${t("stock.refills")} ×${it.refill_qty} · ${t("stock.withSpool")} ×${it.spool_qty}`
                              : it.is_refill ? t("spools.shop_refill") : t("spools.shop_with_spool")}
                            {" · "}{it.label_weight ?? 1000} g
                            {it.estimated_price_pln ? ` • ${Math.round(it.estimated_price_pln)} PLN` : ""}
                            {it.note || it.notes ? ` • ${it.note || it.notes}` : ""}
                          </div>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {!it.bought && qtyVal > 1 && <button type="button" disabled={shopSaving}
                          onClick={() => setDeliveryForm({ item: it, spools: orderParts(it).spools ? 1 : 0,
                            refills: orderParts(it).spools ? 0 : 1, receipt: newPendingOp("shop_to_stock", {}).id })}
                          data-testid="delivery-open" className="rounded-lg px-2 py-1.5 text-xs font-semibold bg-slate-200 dark:bg-slate-700">
                          {t("delivery.partial")}
                        </button>}
                        {!it.bought && (
                          <button
                            type="button"
                            disabled={shopSaving}
                            onClick={() => void handleShopToStock(it)}
                            data-testid="shopping-to-stock"
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400 text-xs font-semibold"
                          >
                            <PackageCheck className="w-3.5 h-3.5" />
                            {t("spools.shop_to_stock")}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleDeleteShoppingItem(it.id)}
                          title={t("spools.delete")}
                          className="p-1.5 rounded-lg hover:bg-red-500/15 text-red-400"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Add / Edit Spool Modal */}
      <Modal
        open={editSpool !== null}
        title={isNewSpool ? t("spools.add_spool") : `${t("spools.edit")} #${editSpool?.id ?? ""}`}
        onClose={() => setEditSpool(null)}
        maxWidthClass="max-w-2xl"
      >
        {editSpool && (
          <form onSubmit={(e) => void handleSaveSpool(e)} className="space-y-3 text-sm">
            {/* Full Built-in + Custom Filament & Color Catalog Picker */}
            <FilamentCatalogPicker
              colors={catalogColors}
              tares={spoolTares}
              selectedColorName={editSpool.color_name}
              selectedHex={editSpool.rgba}
              onSelect={(sel) =>
                setEditSpool({
                  ...editSpool,
                  brand: sel.brand,
                  material: sel.material,
                  subtype: sel.subtype,
                  color_name: sel.color_name,
                  rgba: sel.rgba,
                  density_g_cm3: sel.density_g_cm3,
                  ...(sel.core_weight !== undefined ? { core_weight: sel.core_weight } : {}),
                })
              }
            />

            <div className="grid grid-cols-2 gap-3">
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.brand")}</span>
                <input
                  required
                  value={editSpool.brand || ""}
                  onChange={(e) => setEditSpool({ ...editSpool, brand: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.material")}</span>
                <input
                  required
                  value={editSpool.material || ""}
                  onChange={(e) => setEditSpool({ ...editSpool, material: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.subtype")}</span>
                <input
                  value={editSpool.subtype || ""}
                  onChange={(e) => setEditSpool({ ...editSpool, subtype: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.color_name")}</span>
                <input
                  required
                  value={editSpool.color_name || ""}
                  onChange={(e) => setEditSpool({ ...editSpool, color_name: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.color_hex")}</span>
                <div className="flex items-center gap-2">
                  <input
                    type="color"
                    value={swatchHex(editSpool.rgba)}
                    onChange={(e) => setEditSpool({ ...editSpool, rgba: e.target.value.replace("#", "") + "FF" })}
                    className="w-14 h-10 rounded-xl bg-transparent cursor-pointer shrink-0"
                  />
                  <input
                    type="text"
                    value={swatchHex(editSpool.rgba)}
                    onChange={(e) => {
                      const clean = e.target.value.replace(/^#/, "").trim();
                      if (clean.length <= 8) setEditSpool({ ...editSpool, rgba: clean });
                    }}
                    className="flex-1 px-2.5 py-2 rounded-xl font-mono text-xs bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                  />
                </div>
              </label>
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.cost_per_kg")}</span>
                <input
                  type="number"
                  step="0.5"
                  value={editSpool.cost_per_kg ?? 60}
                  onChange={(e) => setEditSpool({ ...editSpool, cost_per_kg: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.label_weight")}</span>
                <input
                  type="number"
                  value={editSpool.label_weight ?? 1000}
                  onChange={(e) => setEditSpool({ ...editSpool, label_weight: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.core_weight")}</span>
                <input
                  type="number"
                  value={editSpool.core_weight ?? 250}
                  onChange={(e) => setEditSpool({ ...editSpool, core_weight: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>

              {spoolTares.length > 0 && (
                <label className="space-y-1 col-span-2">
                  <span className="text-xs text-slate-400">{t("spools.catalog_tare_preset")}</span>
                  <select
                    data-testid="catalog-tare-select"
                    value=""
                    onChange={(e) => {
                      const w = Number(e.target.value);
                      if (Number.isFinite(w) && w > 0) {
                        setEditSpool({ ...editSpool, core_weight: w });
                      }
                    }}
                    className="w-full px-3 py-2 rounded-xl text-xs bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                  >
                    <option value="">{t("spools.catalog_tare_custom")}</option>
                    {spoolTares.map((tr) => (
                      <option key={tr.name} value={tr.core_weight}>
                        {tr.name} ({tr.core_weight} g)
                      </option>
                    ))}
                  </select>
                </label>
              )}

              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.density")}</span>
                <input
                  type="number"
                  step="0.01"
                  value={editSpool.density_g_cm3 ?? ""}
                  onChange={(e) => setEditSpool({ ...editSpool, density_g_cm3: e.target.value ? Number(e.target.value) : null })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
              <label className="space-y-1">
                <span className="text-xs text-slate-400">{t("spools.flow_ratio")}</span>
                <input
                  type="number"
                  step="0.001"
                  value={editSpool.flow_ratio ?? ""}
                  onChange={(e) => setEditSpool({ ...editSpool, flow_ratio: e.target.value ? Number(e.target.value) : null })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
              <label className="space-y-1 col-span-2">
                <span className="text-xs text-slate-400">{t("dry.interval")}</span>
                <input type="number" step={1} min={0} max={365} inputMode="numeric" data-testid="dry-interval"
                  placeholder={t("dry.default")} value={editSpool.dry_interval_days ?? ""}
                  onChange={e => setEditSpool({ ...editSpool, dry_interval_days: e.target.value ? Number(e.target.value) : null })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
                <span className="block text-xs text-slate-500 dark:text-slate-400">{t("dry.intervalHint")}</span>
              </label>
              <label className="space-y-1 col-span-2 min-w-0">
                <span className="text-xs text-slate-500 dark:text-slate-400">{t("shelf.location")}</span>
                <input type="text" list="roll-shelves" maxLength={120} data-testid="roll-location" value={editSpool.storage_location ?? ""}
                  placeholder={t("shelf.example")} onChange={e => setEditSpool({ ...editSpool, storage_location: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
                <datalist id="roll-shelves">{locations.map(name => <option key={name} value={name} />)}</datalist>
              </label>
              <label className="space-y-1 col-span-2 min-w-0">
                <span className="text-xs text-slate-500 dark:text-slate-400">{t("shelf.barcode")}</span>
                <input type="text" data-testid="roll-barcode" value={editSpool.ean_barcode ?? ""} autoComplete="off"
                  onChange={e => setEditSpool({ ...editSpool, ean_barcode: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
              </label>
              <label className="space-y-1 col-span-2 min-w-0">
                <span className="text-xs text-slate-500 dark:text-slate-400">{t("shelf.notes")}</span>
                <textarea rows={2} data-testid="roll-notes" value={editSpool.notes ?? ""}
                  onChange={e => setEditSpool({ ...editSpool, notes: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
              </label>
              <label className="space-y-1 col-span-2">
                <span className="text-xs text-slate-400">{t("spools.pa_k")}</span>
                <input
                  type="number"
                  step="0.001"
                  value={editSpool.pa_k ?? ""}
                  onChange={(e) => setEditSpool({ ...editSpool, pa_k: e.target.value ? Number(e.target.value) : null })}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                />
              </label>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 pt-3">
              {transportMode !== "android_standalone" ? (
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const matLine = [editSpool.material, editSpool.subtype].filter(Boolean).join(" ").trim() || "PLA";
                      await apiClient.request("/api/catalogs/colors", {
                        method: "POST",
                        body: {
                          manufacturer: String(editSpool.brand || "Custom").trim(),
                          material: matLine,
                          color_name: String(editSpool.color_name || "Custom").trim(),
                          hex_color: swatchHex(editSpool.rgba),
                        },
                      });
                      await refreshCatalogs();
                      addToast(t("common.saved"), "success");
                    } catch (err) {
                      addToast(err instanceof Error ? err.message : t("common.error"), "error");
                    }
                  }}
                  className="px-3 py-2 rounded-xl text-xs font-medium bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 text-bambu-400"
                >
                  + {t("spools.catalog_save_custom")}
                </button>
              ) : (
                <span />
              )}
              <div className="flex gap-2">
                <button type="button" onClick={() => setEditSpool(null)} className="px-4 py-2 rounded-xl text-xs font-medium bg-slate-200 dark:bg-cockpit-card">
                  {t("common.cancel")}
                </button>
                <button type="submit" data-testid="roll-save" className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white">
                  {t("common.save")}
                </button>
              </div>
            </div>
          </form>
        )}
      </Modal>

      {/* Weigh Spool Modal */}
      <Modal
        open={weighTarget !== null}
        title={`${t("spools.weigh")} — ${weighTarget?.color_name || ""}`}
        onClose={() => {
          setWeighTarget(null);
          setCalibrateTareMode(false);
        }}
      >
        {weighTarget && (
          <form onSubmit={(e) => void handleWeighSubmit(e)} className="space-y-4">
            <label className="block space-y-1">
              <span className="text-xs text-slate-400">{t("spools.gross_weight")}</span>
              <input
                type="number"
                step="0.01" min="0" max="50000" data-testid="spool-gross"
                required
                value={grossWeight}
                onChange={(e) => setGrossWeight(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl text-base font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
            </label>
            <label className="flex items-start gap-2.5 p-2.5 rounded-xl bg-slate-100/70 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border cursor-pointer">
              <input
                type="checkbox"
                checked={calibrateTareMode}
                onChange={(e) => setCalibrateTareMode(e.target.checked)}
                className="accent-bambu-500 mt-0.5"
              />
              <span className="space-y-0.5 text-xs">
                <span className="block font-semibold">{t("spools.calibrate_tare_mode")}</span>
                <span className="block text-[11px] text-slate-400">{t("spools.calibrate_tare_hint")}</span>
              </span>
            </label>
            <div className="p-3 rounded-xl bg-bambu-500/10 border border-bambu-500/30 text-xs font-mono flex justify-between">
              <span>{calibrateTareMode ? t("spools.core_weight") : t("spools.net_remaining_preview")}</span>
              <strong className="text-bambu-400">
                {calibrateTareMode
                  ? `${roundDecimal(Number(grossWeight || 0) - Number(weighTarget.label_weight ?? 1000), 1)} g`
                  : `${Math.max(0, round2(Number(grossWeight || 0) - Number(weighTarget.core_weight ?? 250)))} g`}
              </strong>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setWeighTarget(null);
                  setCalibrateTareMode(false);
                }}
                className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card"
              >
                {t("common.cancel")}
              </button>
              <button type="submit" className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white">
                {calibrateTareMode ? t("spools.calibrate_tare_btn") : t("common.save")}
              </button>
            </div>
          </form>
        )}
      </Modal>

      {/* Dry Spool Modal */}
      <Modal
        open={dryTarget !== null}
        title={`${t("spools.dry")} — ${dryTarget?.color_name || ""}`}
        onClose={() => setDryTarget(null)}
      >
        <div className="space-y-4">
          <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-300">
            {t(dryTarget && dryingReview(dryTarget, settings, dryerNow).known ? "dry.check" : "dry.unknown")}
          </p>
          <div className="grid grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-xs text-slate-400">{t("spools.dryer_temp")}</span>
              <input
                type="number"
                value={dryTemp}
                onChange={(e) => setDryTemp(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
            </label>
            <label className="space-y-1">
              <span className="text-xs text-slate-400">{t("spools.dryer_duration")}</span>
              <input
                type="number"
                value={dryMinutes}
                onChange={(e) => setDryMinutes(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
            </label>
          </div>
          {Number(dryMinutes) >= 15 && Number(dryMinutes) <= 4320 && <p className="text-xs">
            {t("dry.end")} <strong>{new Date(dryerNow + Number(dryMinutes) * 60000).toLocaleString(lang,
              { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</strong>
          </p>}
          {dryTarget && <div className="flex flex-wrap items-center gap-2 text-xs">
            <button type="button" data-testid="snooze-button" onClick={() => void handleSnoozeDrying(dryTarget)}
              className="px-3 py-2 rounded-xl font-semibold bg-slate-100 dark:bg-cockpit-card">
              {t("dry.snooze")}
            </button>
            <select data-testid="snooze-days" aria-label={t("dry.snooze")} value={snoozeDays}
              className="px-2 py-2 rounded-lg bg-slate-100 dark:bg-cockpit-card"
              onChange={e => setSnoozeDays(Number(e.target.value))}>
              {[1, 3, 7, 14].map(days => <option key={days} value={days}>{days} {t(days === 1 ? "dry.day" : "dry.days")}</option>)}
            </select>
          </div>}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" onClick={() => void handleStartDryer("log")} className="px-3.5 py-2 rounded-xl text-xs font-medium bg-slate-200 dark:bg-cockpit-card">
              {t("spools.dryer_log_quick")}
            </button>
            <button type="button" onClick={() => void handleStartDryer("start")} className="px-3.5 py-2 rounded-xl text-xs font-semibold bg-orange-500 text-white">
              {t("spools.dryer_start")}
            </button>
          </div>
        </div>
      </Modal>

      {/* Spool Stats & Usage History Modal */}
      <Modal
        open={!!statsSpool}
        title={`${t("spools.stats_logs")} — ${statsSpool?.color_name || ""}`}
        onClose={() => setStatsId(null)}
        maxWidthClass="max-w-xl"
      >
        {statsSpool && (
          <div className="space-y-4" data-testid="modal-spool-stats">
            <div className="grid grid-cols-3 gap-2.5 text-xs font-mono">
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
                <div className="text-slate-400">{t("spools.remaining")}</div>
                <div className="text-base font-bold text-bambu-400 mt-0.5">{Math.round(statsSpool.remaining_g)} g</div>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
                <div className="text-slate-400">{t("spools.used")}</div>
                <div className="text-base font-bold mt-0.5">{Math.round(statsSpool.weight_used || 0)} g</div>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
                <div className="text-slate-400">{t("spools.last_dried")}</div>
                <div className="text-xs font-bold mt-1">
                  {statsSpool.last_dried_at ? String(statsSpool.last_dried_at).slice(0, 10) : "—"}
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                {t("spools.usage_history")}
              </div>
              {!!statsSpool.is_rfid && !statsSpool.last_weighed_at && (
                <p className="text-xs text-slate-500 dark:text-slate-400">{t("spools.verify_rfid")}</p>
              )}
              {!logsLoading && (
                <div className="space-y-1 text-xs text-slate-500 dark:text-slate-300" data-testid="usage-summary">
                  <div>{t(fromPrints ? "spools.from_prints" : "spools.from_ledger")} · {spoolLogs.length} · <strong>{loggedGrams.toFixed(2)} g</strong></div>
                  {Math.abs(difference) >= 0.005 && <div>
                    {t("spools.balance_gap")} {difference.toFixed(2)} g
                    {Math.abs(difference) >= 0.1 && <div className="mt-1 text-slate-400">{t("spools.balance_hint")}</div>}
                  </div>}
                </div>
              )}
              {logsLoading ? (
                <div className="py-6 text-center text-xs text-slate-400">{t("common.loading")}</div>
              ) : spoolLogs.length === 0 ? (
                <div className="py-6 text-center text-xs text-slate-400">{t("spools.no_logs")}</div>
              ) : (
                <div className="divide-y divide-slate-200 dark:divide-cockpit-border max-h-96 overflow-y-auto">
                  {spoolLogs.some(lg => lg.print_id && Number(lg.grams_used) > 0) && (
                    <p className="pb-2 text-[11px] text-slate-500 dark:text-slate-400">{t("spools.repeat_hint")}</p>
                  )}
                  {spoolLogs.map((lg, idx) => {
                    const usedG =
                      typeof lg.grams_used === "number"
                        ? -lg.grams_used
                        : typeof lg.delta_grams === "number"
                          ? lg.delta_grams
                          : null;
                    return (
                      <div data-testid="usage-row" key={lg.id ?? lg.print_id ?? idx} className="py-2 flex items-center justify-between gap-2 text-xs">
                        <div className="min-w-0">
                          <div className="font-semibold truncate">
                            {lg.print_title || lg.note || lg.event_type || "Print"}
                            {lg.historyOnly && <span className="block text-sky-500 text-[10px]">{t("hist.only")}</span>}
                          </div>
                          <div className="text-[11px] font-mono text-slate-400">
                            {String(lg.event_time || lg.created_at || "").slice(0, 16)}
                            {lg.print_status && !["completed", "finish"].includes(lg.print_status.toLowerCase()) ? ` • ${lg.print_status}` : ""}
                          </div>
                        </div>
                        <div className="font-mono text-right shrink-0">
                          {usedG !== null && (
                            <div className={usedG < 0 ? "text-amber-400" : "text-emerald-400"}>
                              {usedG > 0 ? `+${usedG.toFixed(2)}` : usedG.toFixed(2)} g
                            </div>
                          )}
                          {lg.print_id && usedG !== null && usedG < 0 && (
                            <div className="text-[10px] text-slate-500 dark:text-slate-300" title={t("spools.repeat_hint")}>
                              {t("spools.repeat")} ≈ {Math.floor(Math.max(0, statsSpool.remaining_g) / -usedG)}×
                            </div>
                          )}
                          {typeof lg.cost_pln === "number" && lg.cost_pln > 0 && (
                            <div className="text-[10px] text-slate-400">{lg.cost_pln.toFixed(2)} PLN</div>
                          )}
                          {typeof lg.remaining_after_g === "number" && (
                            <div className="text-[10px] text-slate-400">→ {Math.round(lg.remaining_after_g)} g</div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        )}
      </Modal>

      {/* Duplicates Modal */}
      <Modal open={dupModalOpen} title={t("spools.duplicates_title")} onClose={() => setDupModalOpen(false)} maxWidthClass="max-w-xl">
        {dupPairs.length === 0 ? (
          <div className="text-sm text-slate-400 text-center py-6">{t("spools.duplicates_none")}</div>
        ) : (
          <div className="space-y-2.5">
            {dupPairs.map((pair, idx) => {
              const keepId = pair.recommended_keep_id ?? pair.keep?.id ?? pair.keep_id ?? pair.primary_id;
              const dropId = pair.recommended_merge_id ?? pair.duplicate?.id ?? pair.drop_id ?? pair.duplicate_id;
              const keepLabel = pair.keep
                ? `${pair.keep.brand || ""} ${pair.keep.material || ""} ${pair.keep.subtype || ""} ${pair.keep.color_name || ""}`.trim()
                : pair.primary_name || "";
              const dupLabel = pair.duplicate
                ? `${pair.duplicate.brand || ""} ${pair.duplicate.material || ""} ${pair.duplicate.subtype || ""} ${pair.duplicate.color_name || ""}`.trim()
                : pair.duplicate_name || "";
              return (
                <div
                  key={idx}
                  className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex items-center justify-between gap-3"
                >
                  <div className="text-xs min-w-0 space-y-0.5">
                    <div className="font-semibold truncate">
                      Keep #{keepId} {keepLabel}
                      {pair.keep?.is_rfid ? " [RFID]" : ""}
                      {typeof pair.keep?.remaining_g === "number" ? ` (${Math.round(pair.keep.remaining_g)} g)` : ""}
                    </div>
                    <div className="text-slate-400 truncate">
                      Merge #{dropId} {dupLabel}
                      {typeof pair.duplicate?.remaining_g === "number" ? ` (${Math.round(pair.duplicate.remaining_g)} g)` : ""} •{" "}
                      {pair.reason || "duplicate"}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleMergePair(pair)}
                    className="px-3 py-1.5 rounded-lg bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold shrink-0"
                  >
                    {t("spools.merge_now")}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </Modal>

      <Modal open={!!deliveryForm} title={t("delivery.partial")} maxWidthClass="max-w-sm"
        onClose={() => { if (!shopSaving) setDeliveryForm(null); }}>
        {deliveryForm && <form className="space-y-4 text-sm" onSubmit={event => {
          event.preventDefault();
          void handleShopToStock(deliveryForm.item);
        }}>
          <div className="font-semibold break-words">
            {deliveryForm.item.brand} {deliveryForm.item.material} {deliveryForm.item.subtype} · {deliveryForm.item.color_name}
          </div>
          {(["spools", "refills"] as const).map(field => {
            const max = orderParts(deliveryForm.item)[field];
            return max > 0 && <label key={field} className="flex items-center justify-between gap-2">
              <span>{t(field === "spools" ? "stock.withSpool" : "stock.refills")} (≤ {max})</span>
              <input type="number" required min={0} max={max} inputMode="numeric" data-testid={"delivery-" + field}
                value={deliveryForm[field]} disabled={shopSaving}
                onChange={event => setDeliveryForm({ ...deliveryForm, [field]: Number(event.target.value) })}
                className="w-20 px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
            </label>;
          })}
          <div role="status" data-testid="delivery-preview" className="rounded-xl p-3 bg-bambu-500/10 space-y-1">
            {preview ? <>
              <p className="font-semibold">+{preview.take.qty} · {round2(preview.take.qty * (deliveryForm.item.label_weight ?? 1000))} g</p>
              <p className="text-xs">{t("delivery.remaining")} · {t("stock.withSpool")} ×{preview.rest?.spool_qty ?? 0}
                {" · "}{t("stock.refills")} ×{preview.rest?.refill_qty ?? 0}</p>
            </> : t("delivery.invalid")}
          </div>
          <button type="submit" data-testid="delivery-save" disabled={shopSaving || !preview}
            className="w-full rounded-xl px-3 py-2 font-semibold bg-bambu-500 text-white disabled:opacity-40">{t("spools.shop_to_stock")}</button>
        </form>}
      </Modal>

      {/* Add Shopping Item Modal */}
      <Modal open={shopModalOpen} title={t("spools.shop_add")} onClose={() => { if (!shopSaving) setShopModalOpen(false); }} maxWidthClass="max-w-xl">
        <form onSubmit={(e) => void handleAddShoppingItem(e)} className="space-y-3 text-sm">
          <FilamentCatalogPicker
            colors={catalogColors}
            tares={spoolTares}
            selectedColorName={newShop.color_name}
            selectedHex={newShop.rgba}
            compact
            onSelect={(sel) =>
              setNewShop({
                ...newShop,
                brand: sel.brand,
                material: sel.material,
                subtype: sel.subtype,
                color_name: sel.color_name,
                rgba: swatchHex(sel.rgba),
              })
            }
          />
          <div className="grid grid-cols-2 gap-3 min-w-0">
            <input
              placeholder={t("spools.brand")}
              value={newShop.brand}
              onChange={(e) => setNewShop({ ...newShop, brand: e.target.value })}
              className="min-w-0 w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
            <input
              placeholder={t("spools.material")}
              value={newShop.material}
              onChange={(e) => setNewShop({ ...newShop, material: e.target.value })}
              className="min-w-0 w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
            <input
              required
              placeholder={t("spools.color_name")}
              data-testid="order-color" value={newShop.color_name}
              onChange={(e) => setNewShop({ ...newShop, color_name: e.target.value })}
              className="min-w-0 w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
            <input
              type="color"
              value={newShop.rgba}
              onChange={(e) => setNewShop({ ...newShop, rgba: e.target.value })}
              className="h-10 w-full rounded-xl"
            />
          </div>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <label className="col-span-2">{t("stock.weight")}
              <input type="number" min={50} max={10000} required step="any"
                value={newShop.label_weight || ""} onChange={e => setNewShop({ ...newShop, label_weight: Number(e.target.value) })}
                className="block w-full mt-1 px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
            </label>
            {(["spool_qty", "refill_qty"] as const).map(field => <label key={field} className="min-w-0">
              {t(field === "spool_qty" ? "stock.withSpool" : "stock.refills")}
              <input type="number" min={0} max={99} inputMode="numeric" data-testid={"order-" + field}
                value={newShop[field] || ""} placeholder="0" onChange={e => setNewShop({ ...newShop, [field]: Number(e.target.value) })}
                className="block w-full mt-1 px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
            </label>)}
          </div>
          {split ? <p role="status" data-testid="order-total" className="text-sm font-semibold">
            {t("stock.rolls")} · {split.qty} · {(split.qty * newShop.label_weight).toLocaleString(lang)} g
          </p> : <p role="alert" className="text-xs text-amber-700 dark:text-amber-300">{t("order.limit")}</p>}
          <label className="block text-xs">{t("order.notes")}
            <input maxLength={300} data-testid="order-notes" value={newShop.notes} onChange={e => setNewShop({ ...newShop, notes: e.target.value })}
              className="w-full mt-1 px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border" />
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" disabled={shopSaving} onClick={() => setShopModalOpen(false)} className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card">
              {t("common.cancel")}
            </button>
            <button type="submit" disabled={!split || shopSaving} data-testid="order-save" className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white">
              {t("common.save")}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
