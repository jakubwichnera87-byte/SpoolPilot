import { useMemo, useState } from "react";
import { QrCode } from "lucide-react";
import { Modal } from "./Modal";
import { saveTextFile } from "./CsvDownload";
import { useAppStore } from "../store/useAppStore";
import { labelCode, labelDocument, labelImage, maxLabels, type Paper } from "../standalone/spoolLabels";
import type { Spool } from "../types/domain";
import generatorLicence from "../../qrcode-generator-LICENSE.txt?raw";
import readerLicence from "../../jsQR-LICENSE.txt?raw";

export function SpoolLabels({ spools }: { spools: Spool[] }) {
  const t = useAppStore(s => s.t);
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-300 dark:border-cockpit-border font-semibold disabled:opacity-40"
      disabled={!spools.length} data-testid="labels-open" onClick={() => setOpen(true)}>
      <QrCode size={14} />{t("labels.title")}
    </button>
    {open && <LabelPicker spools={spools} close={() => setOpen(false)} />}
  </>;
}

function LabelPicker({ spools, close }: { spools: Spool[]; close: () => void }) {
  const t = useAppStore(s => s.t);
  const lang = useAppStore(s => s.settings.language);
  const active = useAppStore(s => s.spools);
  const archived = useAppStore(s => s.archivedSpools);
  const [paper, setPaper] = useState<Paper>("a4");
  const rows = useMemo(() => {
    const counts = new Map<string, number>();
    for (const sp of [...active, ...archived]) {
      const code = labelCode(sp);
      if (code) counts.set(code, (counts.get(code) ?? 0) + 1);
    }
    const keyed = spools.map(sp => ({ sp, code: labelCode(sp) || "" }));
    return keyed.filter(row => row.code && counts.get(row.code) === 1);
  }, [spools, active, archived]);
  const [selection, select] = useState(() => new Set(rows.slice(0, maxLabels).map(r => r.code)));
  const selected = rows.filter(r => selection.has(r.code));
  const preview = selected[0];
  const previewCode = preview?.code;
  const image = useMemo(() => previewCode && labelImage(previewCode), [previewCode]);
  function save() {
    try {
      const html = labelDocument(selected.map(row => row.sp), paper, lang);
      saveTextFile("SpoolPilot_QR_" + paper + ".html", "text/html", html);
    } catch { useAppStore.getState().addToast(t("common.error"), "error"); }
  }

  return <Modal open onClose={close} title={t("labels.title")} maxWidthClass="max-w-lg">
    <div className="space-y-3 text-xs" data-testid="label-picker">
      {preview && <div className="flex items-center gap-3 p-2 rounded-xl bg-slate-100 dark:bg-cockpit-card">
        <img src={image} alt={preview.code} data-testid="label-preview" width={116} height={116} className="rounded-lg" />
        <div className="min-w-0 [overflow-wrap:anywhere]">
          <strong className="text-sm">{preview.sp.material} {preview.sp.subtype}</strong>
          <div>{preview.sp.brand} · {preview.sp.color_name}</div>
          <div className="mt-2 font-mono">{preview.code}</div>
        </div>
      </div>}
      <label className="block">{t("labels.paper")}
        <select value={paper} onChange={event => setPaper(event.target.value as Paper)} data-testid="label-paper"
          className="block mt-1 rounded-lg w-full bg-slate-100 dark:bg-cockpit-card p-2">
          <option value="a4">{t("labels.sheet")}</option><option value="roll">{t("labels.roll")}</option>
        </select>
      </label>
      {spools.length > rows.length && <p role="status">{t("labels.skip")} · {spools.length - rows.length}</p>}
      {rows.length > maxLabels && <p>{t("labels.max")}</p>}
      <div className="flex flex-wrap gap-3 items-center">
        <strong>{selected.length} / {rows.length}</strong>
        {rows.length <= maxLabels && <button type="button" className="underline" onClick={() => select(new Set(rows.map(r => r.code)))}>
          {t("labels.all")}</button>}
        <button type="button" className="underline" onClick={() => select(new Set())}>{t("labels.none")}</button>
      </div>
      <div className="max-h-44 overflow-y-auto divide-y divide-slate-200 dark:divide-cockpit-border">
        {rows.map(({ sp, code }) => <label key={code} className="flex items-center gap-2 py-2">
          <input type="checkbox" checked={selection.has(code)} disabled={selected.length >= maxLabels && !selection.has(code)}
            data-testid={"label-select-" + sp.id} onChange={e => {
              const next = new Set(selection);
              if (e.target.checked) next.add(code);
              else next.delete(code);
              select(next);
            }} />
          <span className="min-w-0 [overflow-wrap:anywhere]">#{sp.id} · {sp.brand} {sp.material} {sp.color_name}
            <span className="block font-mono text-slate-500 dark:text-slate-400">{code}</span>
          </span>
        </label>)}
      </div>
      <p className="leading-relaxed">{t("labels.guide")}</p>
      <button type="button" className="w-full bg-emerald-700 text-white rounded-xl py-3 font-semibold disabled:opacity-40"
        data-testid="label-save" onClick={save} disabled={!selected.length}>{t("labels.save")} ({selected.length})</button>
      <details>
        <summary className="cursor-pointer">{t("labels.licenses")}</summary>
        <pre className="max-h-40 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere] text-[10px]">
          {"qrcode-generator\n" + generatorLicence + "\n\njsQR\n" + readerLicence}
        </pre>
      </details>
    </div>
  </Modal>;
}
