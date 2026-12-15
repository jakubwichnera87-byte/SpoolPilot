/**
 * Local Before/After Over-Deduction & #HEX Color Repair engine for standalone Android.
 * Verified against `tests/fixtures/repair_before_after.json`.
 */
import type { RepairPreviewResponse, RepairSpoolPreview, Spool } from "../types/domain";
import { buildFilamentAccountingBreakdown } from "./accountingLocal";
import { resolveBambuRfidColorName, type CatalogColorEntry } from "./bambuColors";

export interface HistoricalPrintUsageInput {
  id: number;
  base_slicer_g: number;
  old_deducted_g: number;
  overhead_g?: number;
  waste_pct?: number;
}

export function previewSingleSpoolRepair(
  spool: Spool,
  prints: HistoricalPrintUsageInput[],
  extraCatalog?: CatalogColorEntry[],
): {
  preview: RepairSpoolPreview;
  old_sum_g: number;
  new_sum_g: number;
  saved_g: number;
} {
  const isHexName = !spool.color_name || /^#?[0-9a-fA-F]{6,8}$/.test(spool.color_name.trim());
  const isBambu = String(spool.brand || "").toLowerCase().includes("bambu") || Boolean(spool.is_rfid);
  const newColorName =
    isHexName && isBambu
      ? resolveBambuRfidColorName(spool.rgba, spool.material, spool.subtype, spool.tray_info_idx || "", extraCatalog)
      : spool.color_name;
  const colorChanged = newColorName !== spool.color_name;

  let oldSum = 0;
  let newSum = 0;
  let affectedPrints = 0;
  for (const p of prints) {
    const oldG = Math.max(0, Number(p.old_deducted_g || 0));
    const { total_g: newG } = buildFilamentAccountingBreakdown(p.base_slicer_g, {
      waste_multiplier_pct: p.waste_pct ?? 2.0,
      startup_overhead_g: p.overhead_g ?? 1.5,
      add_overhead: true,
      density_ratio: 1.0,
    });
    oldSum += oldG;
    newSum += newG;
    if (Math.abs(oldG - newG) > 0.25) affectedPrints += 1;
  }

  oldSum = Math.round(oldSum * 100) / 100;
  newSum = Math.round(newSum * 100) / 100;
  const saved = Math.round((oldSum - newSum) * 100) / 100;

  const oldUsed = Math.max(0, Number(spool.weight_used || 0));
  const newUsed = Math.max(0, Math.round((oldUsed - saved) * 10) / 10);
  const labelW = Math.max(1, Number(spool.label_weight || 1000));
  const oldRem = Math.max(0, Math.round((labelW - oldUsed) * 10) / 10);
  const newRem = Math.max(0, Math.round((labelW - newUsed) * 10) / 10);

  const reasons: string[] = [];
  if (saved > 0.25) reasons.push("over_deduction_recalculated");
  if (colorChanged) reasons.push("hex_color_resolved");

  return {
    old_sum_g: oldSum,
    new_sum_g: newSum,
    saved_g: saved,
    preview: {
      spool_id: spool.id,
      spool_name: `${spool.brand} ${spool.material}${spool.subtype ? " " + spool.subtype : ""} ${newColorName}`.trim(),
      material: spool.material,
      subtype: spool.subtype,
      old_color_name: spool.color_name,
      new_color_name: newColorName,
      color_changed: colorChanged,
      old_remaining_g: oldRem,
      new_remaining_g: newRem,
      delta_g: Math.round((newRem - oldRem) * 10) / 10,
      old_weight_used_g: oldUsed,
      new_weight_used_g: newUsed,
      prints_affected: affectedPrints,
      reasons,
    },
  };
}

export function buildLocalRepairPreview(
  spools: Spool[],
  printsBySpoolId: Record<number, HistoricalPrintUsageInput[]>,
  extraCatalog?: CatalogColorEntry[],
): RepairPreviewResponse {
  const items: RepairSpoolPreview[] = [];
  let totalRestored = 0;
  let colorFixes = 0;

  for (const sp of spools) {
    if (sp.archived) continue;
    const { preview, saved_g } = previewSingleSpoolRepair(sp, printsBySpoolId[sp.id] || [], extraCatalog);
    if ((preview.reasons?.length ?? 0) > 0) {
      items.push(preview);
      if (saved_g > 0) totalRestored += saved_g;
      if (preview.color_changed) colorFixes += 1;
    }
  }

  return {
    ok: true,
    affected_spools_count: items.length,
    total_recovered_g: Math.round(totalRestored * 10) / 10,
    color_fixes_count: colorFixes,
    affected_spools: items,
  };
}
