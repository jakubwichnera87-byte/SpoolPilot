import { Download } from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { getNativeBridge } from "../platform/androidBridge";
import { encodeReport, type Report } from "../standalone/reports";

export function saveTextFile(name: string, type: string, text: string) {
  const native = getNativeBridge();
  if (native?.saveExportViaSafPicker) {
    native.saveExportViaSafPicker(name, type, text);
    return;
  }
  const link = document.createElement("a");
  link.download = name;
  link.href = URL.createObjectURL(new Blob([text], { type: type + ";charset=utf-8" }));
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

export function CsvDownload({ data }: { data: Report }) {
  const t = useAppStore(s => s.t);
  const lang = useAppStore(s => s.settings.language);
  function save() {
    try {
      const text = encodeReport(data, lang, t);
      const name = "SpoolPilot_" + data.kind + "_" + new Date().toISOString().slice(0, 10) + ".csv";
      saveTextFile(name, "text/csv", text);
    } catch { useAppStore.getState().addToast(t("common.error"), "error"); }
  }
  return <button type="button" onClick={save} title={t("csv.download")} aria-label={t("csv.download")}
    data-testid={"csv-" + data.kind} disabled={!data.rows.length}
    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-300 dark:border-cockpit-border text-xs font-semibold disabled:opacity-40">
    <Download size={14} />CSV
  </button>;
}
