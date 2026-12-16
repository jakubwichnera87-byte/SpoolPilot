import type { MaintenanceItem, MaintenanceLog } from "../types/domain";

type ServiceRow = { printer_id?: number | null };

// A desktop response covers one printer. Preserve the other printers from the phone bundle.
export function updateServiceItems(current: MaintenanceItem[], incoming: MaintenanceItem[], printerId?: number) {
  if (!printerId) return incoming;
  return [...current.filter(m => m.printer_id && m.printer_id !== printerId), ...incoming];
}

export function forPrinter<T extends ServiceRow>(items: T[], id?: number | null) {
  return items.filter(row => row.printer_id == null || row.printer_id === id);
}

export function serviceProgress(item: MaintenanceItem) {
  const since = Math.max(0, item.hours_since ?? (item.current_hours ?? 0) - item.last_performed_hours);
  const pct = Math.max(0, Math.min(100, item.pct_worn ?? item.pct_used ?? (100 * since / Math.max(1, item.interval_hours))));
  const left = item.hours_remaining ?? item.interval_hours - since;
  const due = left <= 0 || item.status === "due" || item.status === "overdue";
  return { since, pct, left, due, soon: !due && (pct >= 80 || item.status === "soon") };
}

export function serviceHistory(logs: MaintenanceLog[], printerId?: number | null) {
  return forPrinter(logs, printerId).sort((a, b) => b.performed_at.localeCompare(a.performed_at) || b.id - a.id);
}
