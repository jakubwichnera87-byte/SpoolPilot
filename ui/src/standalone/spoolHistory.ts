import type { PrintBreakdown, PrintJob, PrintSlotUsage, Spool } from "../types/domain";
import catalog from "./builtinCatalog.json";

// Only substitute unambiguous exact matches. Never infer a physical spool from its colour.
const colors = new Map<string, string | null>();
function colorKey(brand: string, line: string, hex: string) {
  return [brand, line, hex.replace(/^#/, "").slice(0, 6)].join("|").replace(/\s+/g, " ").trim().toUpperCase();
}
for (const row of catalog.colors) {
  const key = colorKey(row.manufacturer, row.material, row.hex_color);
  colors.set(key, colors.has(key) && colors.get(key) !== row.color_name ? null : row.color_name);
}

export function catalogSpool(sp: Spool): Spool {
  const label = String(sp.color_name || "").trim();
  if (label && !/^#[a-f0-9]{6}$/i.test(label)) return sp;
  const rgba = String(sp.rgba || sp.hex || label);
  if (!/^#?[a-f0-9]{6}([a-f0-9]{2})?$/i.test(rgba)) return sp;
  if (label && label.slice(1).toUpperCase() !== rgba.replace(/^#/, "").slice(0, 6).toUpperCase()) return sp;
  const name = colors.get(colorKey(sp.brand, [sp.material, sp.subtype].filter(Boolean).join(" "), rgba));
  return name ? { ...sp, color_name: name } : sp;
}

export function historyId(row: PrintSlotUsage) {
  return row.spool_id || row.history_spool_id;
}

export function usageLabel(row: PrintSlotUsage, sp?: Spool): string {
  if (!row.spool_id && row.history_spool_name) return row.history_spool_name;
  const label = row.spool_name || "";
  const hex = label.match(/(?:^|\s)(#[a-f0-9]{6})$/i)?.[1];
  if (!hex || !sp || row.spool_id !== sp.id) return label;
  const line = [sp.material, sp.subtype].filter(Boolean).join(" ");
  const prefix = label.slice(0, -7).trim();
  if (prefix && prefix !== [sp.brand, line].join(" ")) return label;
  const name = colors.get(colorKey(sp.brand, line, hex));
  return name ? label.slice(0, -7) + name : label;
}

export function hasUnlinkedUsage(p: PrintJob) {
  return p.slot_breakdown?.length ? p.slot_breakdown.some(row => !historyId(row)) : !p.spool_id;
}

export function unlinkedGrams(p: PrintJob) {
  return p.slot_breakdown?.length
    ? p.slot_breakdown.reduce((g, row) => g + (historyId(row) ? 0 : Number(row.grams ?? row.grams_used) || 0), 0)
    : p.spool_id ? 0 : Number(p.filament_grams) || 0;
}

export interface UsageLog {
  id?: number;
  print_id?: number;
  historyOnly?: boolean;
  event_type?: string;
  grams_used?: number;
  delta_grams?: number;
  cost_pln?: number;
  remaining_after_g?: number;
  note?: string;
  print_title?: string;
  print_status?: string;
  event_time?: string;
  created_at?: string;
}

// Reconstruct the view only. There is no inventory mutation or new debit here.
export function localUsage(prints: PrintJob[], spoolId: number): UsageLog[] {
  const seen = new Set<number>();
  const result: UsageLog[] = [];
  for (const p of prints) {
    if (!spoolId || seen.has(p.id)) continue;
    const rows = p.slot_breakdown || [];
    const linked = rows.filter(row => historyId(row) === spoolId);
    const single = !rows.length && p.spool_id === spoolId;
    const grams = single ? p.filament_grams : linked.reduce((sum, row) => sum + (Number(row.grams ?? row.grams_used) || 0), 0);
    if (!(grams > 0) || !Number.isFinite(grams)) continue;
    seen.add(p.id);
    result.push({
      historyOnly: linked.some(row => !row.spool_id),
      print_id: p.id, print_title: p.title, print_status: p.status,
      event_time: p.completed_at || p.started_at || p.created_at || "",
      grams_used: Math.round(grams * 100) / 100,
      cost_pln: single ? p.cost_pln : linked.reduce((sum, row) => sum + (Number(row.cost_pln) || 0), 0),
    });
  }
  return result.sort((a, b) => (b.event_time || "").localeCompare(a.event_time || ""));
}


export function historyLinkPayload(job: PrintJob, index: number, spool?: Spool) {
  const row = job.slot_breakdown?.[index];
  if (!row || row.spool_id) throw new Error("Invalid history link");
  return {
    print_id: job.id > 0 ? job.id : undefined,
    cloud_task_id: job.cloud_task_id && String(job.cloud_task_id) !== "0" ? String(job.cloud_task_id) : undefined,
    spool_id: spool?.id ?? null,
    print_data: { index, title: job.title, grams: row.grams, ams_id: row.ams_id, slot_id: row.slot_id,
      material: spool?.material, rgba: spool?.rgba },
  };
}

export function annotateUsage(job: PrintJob, index: number, spool?: Spool): PrintJob {
  return { ...job, slot_breakdown: job.slot_breakdown?.map((row, i) => {
    if (i !== index || row.spool_id) return row;
    return { ...row, history_spool_id: spool?.id, history_spool_name: spool
      ? [spool.brand, spool.material, spool.subtype, spool.color_name].filter(Boolean).join(" ") : undefined };
  }) };
}

export function uncertainArchiveColor(row: PrintSlotUsage) {
  return !historyId(row) && row.ams_id === 255 &&
    /^#?000000(?:FF)?$/i.test(row.color ?? row.color_hex ?? "") &&
    /\(#000000\)$/i.test(row.spool_name || "");
}

/** Group only unlinked portions. A multicolour job counts once per material. */
export function unlinkedMaterials(jobs: PrintJob[]) {
  const groups = new Map<string, { material: string; grams: number; jobs: Set<number> }>();
  for (const job of jobs) {
    const rows: PrintSlotUsage[] = job.slot_breakdown?.length
      ? job.slot_breakdown : [{ grams: job.filament_grams, spool_id: job.spool_id }];
    for (const row of rows) {
      if (historyId(row)) continue;
      const material = String(row.material || row.filament_type || job.filament_type || "").trim().toUpperCase() || "—";
      const group = groups.get(material) ?? { material, grams: 0, jobs: new Set<number>() };
      group.jobs.add(job.id);
      group.grams += Number(row.grams ?? row.grams_used) || 0;
      groups.set(material, group);
    }
  }
  return [...groups.values()].sort((a, b) => b.grams - a.grams);
}


export function interruptedLayerRange(details?: PrintBreakdown | null) {
  const lower = details?.base_before_stop_layer_g;
  const upper = details?.base_slicer_g;
  const layer = details?.stopped_layer;
  if (!layer || !Number.isInteger(layer) || layer < 1 || typeof lower !== "number" || typeof upper !== "number"
      || !(lower >= 0 && lower < upper && Number.isFinite(upper))) return null;
  return { layer, grams: lower.toFixed(2) + "–" + upper.toFixed(2) + " g" };
}
