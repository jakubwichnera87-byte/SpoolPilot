import type { I18nKey } from "../i18n";
import type { PrintJob, ShoppingItem } from "../types/domain";
import type { StockList } from "./inventory";
import { spreadsheet, type CsvCell } from "./csv";
import { isCompleted } from "./printPlanning";
import { printTime } from "./historyRange";

export type Report =
  | { kind: "inventory"; rows: StockList["rows"] }
  | { kind: "shopping"; rows: ShoppingItem[] }
  | { kind: "history"; rows: PrintJob[] };

// Explicit allowlists keep private notes, tag identifiers and printer settings out of CSV files.
export function encodeReport(data: Report, language: string, t: (key: I18nKey) => string) {
  const flag = (v: unknown) => t(v ? "csv.yes" : "csv.no");
  const spool = [t("csv.brand"), t("csv.material"), t("csv.variant"), t("csv.color"), "RGB"];
  function info(s: StockList["rows"][number]["sp"] | ShoppingItem) {
    return [s.brand, s.material, s.subtype, s.color_name, (s.rgba || s.hex || "").replace(/^#/, "").slice(0, 6)];
  }
  let rows: CsvCell[][];
  if (data.kind === "inventory") {
    rows = [["ID", ...spool, t("csv.nominal"), t("csv.tare"), t("csv.net"), t("csv.estimated"), t("csv.value"),
      t("csv.slot"), t("csv.archived"), t("csv.metres")], ...data.rows.map(({ sp, left, slots, value, projected, metres }) =>
      [sp.id, ...info(sp), sp.label_weight, sp.core_weight, left, flag(projected), value === null ? null : Number(value.toFixed(2)),
        sp.other_mount ? "#" + sp.other_mount.printer_id + " · " + sp.other_mount.label : slots.join(" / "), flag(sp.archived), metres])];
  } else if (data.kind === "shopping") {
    rows = [[...spool, t("csv.rolls"), t("csv.refills"), t("csv.nominal"), t("csv.total")],
      ...data.rows.map(s => {
        const count = s.qty ?? s.quantity ?? 1;
        const grams = s.label_weight ?? 1000;
        return [...info(s), count, s.refill_qty ?? (s.is_refill ? count : 0), grams, grams * count];
      })];
  } else {
    rows = [["ID", t("csv.job"), t("csv.status"), t("csv.day"), t("csv.duration"), t("csv.filament"),
      t("csv.cost"), t("csv.power"), t("csv.costEnergy"), t("csv.favorite"), t("csv.reels"),
      t("range.machineId"), t("range.localTime")],
      ...data.rows.map(p => {
        const ids = p.slot_breakdown?.length ? p.slot_breakdown.map(r => r.spool_id ?? r.history_spool_id) : [p.spool_id];
        const status = isCompleted(p.status) ? t("hist.filter_completed") : p.status === "failed" ? t("hist.filter_failed") :
          p.status === "cancelled" ? t("manual.cancelled") : p.status;
        return [p.id, p.title, status, p.completed_at, p.duration_seconds, p.filament_grams,
          p.cost_pln, p.energy_kwh, p.energy_cost_pln ?? p.energy_pln, flag(p.is_favorite),
          [...new Set(ids.filter(id => !!id))].map(id => "#" + id).join(" / "), p.printer_id, printTime(p)];
      })];
  }
  return spreadsheet(rows, language);
}
