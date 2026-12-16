import React, { useEffect, useState } from "react";
import { Modal } from "../Modal";
import { useAppStore } from "../../store/useAppStore";
import { apiClient } from "../../platform/transport";
import { buildLocalRepairPreview, type HistoricalPrintUsageInput } from "../../standalone/repairLocal";
import type { RepairPreviewResponse } from "../../types/domain";

interface RepairAccountingModalProps {
  open: boolean;
  onClose: () => void;
}

export const RepairAccountingModal: React.FC<RepairAccountingModalProps> = ({ open, onClose }) => {
  const t = useAppStore((s) => s.t);
  const transportMode = useAppStore((s) => s.transportMode);
  const spools = useAppStore((s) => s.spools);
  const prints = useAppStore((s) => s.prints);
  const catalogColors = useAppStore((s) => s.catalogColors);
  const settings = useAppStore((s) => s.settings);
  const applyLocalRepair = useAppStore((s) => s.applyLocalRepair);
  const refreshAll = useAppStore((s) => s.refreshAll);
  const addToast = useAppStore((s) => s.addToast);

  const [preview, setPreview] = useState<RepairPreviewResponse | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    const load = async () => {
      setBusy(true);
      setPreview(null);
      try {
        if (transportMode === "android_standalone") {
          const printsBySpoolId: Record<number, HistoricalPrintUsageInput[]> = {};
          const wastePct = Number(settings.filament_waste_pct ?? settings.waste_multiplier_pct ?? 2.0);
          const overheadG = Number(settings.per_print_overhead_g ?? 1.5);
          for (const p of prints) {
            if (Array.isArray(p.slot_breakdown) && p.slot_breakdown.length > 0) {
              for (const sb of p.slot_breakdown) {
                const sid = Number(sb.spool_id || 0);
                if (!sid) continue;
                const oldG = Math.max(0, Number(sb.grams || 0));
                const baseG = Math.max(0, Number(sb.breakdown?.base_slicer_g ?? sb.raw_grams ?? oldG));
                if (oldG <= 0 && baseG <= 0) continue;
                if (!printsBySpoolId[sid]) printsBySpoolId[sid] = [];
                printsBySpoolId[sid].push({
                  id: p.id,
                  base_slicer_g: baseG,
                  old_deducted_g: oldG,
                  overhead_g: overheadG,
                  waste_pct: wastePct,
                });
              }
            } else if (p.spool_id) {
              const sid = Number(p.spool_id);
              const oldG = Math.max(0, Number(p.filament_grams || 0));
              if (sid > 0 && oldG > 0) {
                if (!printsBySpoolId[sid]) printsBySpoolId[sid] = [];
                printsBySpoolId[sid].push({
                  id: p.id,
                  base_slicer_g: oldG,
                  old_deducted_g: oldG,
                  overhead_g: overheadG,
                  waste_pct: wastePct,
                });
              }
            }
          }
          if (!cancelled) {
            setPreview(buildLocalRepairPreview(spools, printsBySpoolId, catalogColors));
          }
          return;
        }
        const res = await apiClient.request<RepairPreviewResponse>("/api/accounting/repair-preview");
        if (!cancelled) setPreview(res);
      } catch (err) {
        if (!cancelled) addToast(err instanceof Error ? err.message : t("common.error"), "error");
      } finally {
        if (!cancelled) setBusy(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [open, transportMode, spools, prints, catalogColors, settings, addToast, t]);

  const handleApply = async () => {
    setBusy(true);
    try {
      if (transportMode === "android_standalone") {
        if (preview) applyLocalRepair(preview);
        addToast(t("common.saved"), "success");
        onClose();
        return;
      }
      await apiClient.request("/api/accounting/repair-apply", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      onClose();
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} title={t("set.repair_title")} onClose={onClose} maxWidthClass="max-w-2xl">
      {busy && !preview ? (
        <div className="py-8 text-center text-sm text-slate-400">{t("common.loading")}</div>
      ) : !preview || (preview.affected_spools || []).length === 0 ? (
        <div className="py-8 text-center text-sm text-emerald-400">{t("set.repair_none")}</div>
      ) : (
        <div className="space-y-4">
          <div className="p-3 rounded-xl bg-bambu-500/10 border border-bambu-500/30 text-xs font-mono flex justify-between">
            <span>
              {t("set.repair_restored")}: <strong>+{preview.total_recovered_g ?? 0} g</strong>
            </span>
            <span>
              {t("work.adjusted")} · <strong>{preview.color_fixes_count ?? 0}</strong>
            </span>
          </div>
          <div className="space-y-2 max-h-72 overflow-y-auto">
            {(preview.affected_spools || []).map((sp) => {
              const cBefore = sp.color_before || sp.old_color_name || "";
              const cAfter = sp.color_after || sp.new_color_name || "";
              const hasColorFix = Boolean(cAfter && cBefore && cAfter !== cBefore);
              const remBefore = sp.before_remaining_g ?? sp.old_remaining_g ?? 0;
              const remAfter = sp.after_remaining_g ?? sp.new_remaining_g ?? 0;
              const rec = sp.recovered_g ?? sp.delta_g ?? 0;
              return (
                <div
                  key={sp.spool_id}
                  className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border text-xs space-y-1"
                >
                  <div className="font-semibold">
                    #{sp.spool_id} {sp.name || sp.spool_name}
                    {hasColorFix && (
                      <span className="ml-2 text-bambu-400">
                        ({cBefore} → {cAfter})
                      </span>
                    )}
                  </div>
                  <div className="font-mono text-slate-400">
                    {remBefore} g → <strong className="text-bambu-400">{remAfter} g</strong> (+{rec} g)
                  </div>
                </div>
              );
            })}
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card"
            >
              {t("common.cancel")}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleApply()}
              className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white"
            >
              {t("set.repair_apply")}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
};
