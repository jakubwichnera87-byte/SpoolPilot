import { useRef, useState } from "react";
import { Modal } from "./Modal";
import { apiClient, newPendingOp } from "../platform/transport";
import { useAppStore } from "../store/useAppStore";
import { estimatedGross } from "../standalone/accountingLocal";
import { fullRollTare, unchangedWeight, weighPreview, weightSnapshot } from "../standalone/weighSeries";
import type { Spool } from "../types/domain";
import type { I18nKey } from "../i18n";

type Calibration = { nozzle_mm?: number; updated?: boolean; reason?: string; new_waste_pct?: number };
const mass = (raw: string) => /^\d+(?:[.,]\d{1,2})?$/.test(raw.trim()) ? Number(raw.trim().replace(",", ".")) : NaN;
const input = "w-full mt-1 px-3 py-2 rounded-xl text-base font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border";

export function WeighModal({ spool, close }: { spool: Spool; close: () => void }) {
  const t = useAppStore(s => s.t);
  const lang = useAppStore(s => s.settings.language);
  const current = useAppStore(s => s.spools.find(sp => sp.id === spool.id));
  const [full, setFull] = useState(false);
  const [gross, setGross] = useState(String(estimatedGross(spool)));
  const [core, setCore] = useState(String(spool.core_weight ?? 250));
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<I18nKey | null>(null);
  const attempt = useRef<{ key: string; receipt: string } | null>(null);
  const changed = !current || !!current.archived || !unchangedWeight(spool, current) || problem === "tare.changed";
  const tare = fullRollTare(spool.label_weight, mass(gross));
  const coreWeight = mass(core);
  const preview = coreWeight <= 10000 ? weighPreview({ ...spool, core_weight: coreWeight }, gross) : null;
  const valid = full ? tare !== null : !!preview;
  const needsCheck = full ? spool.weight_used > 0 : preview?.review;
  const disabled = changed || busy || !valid || (needsCheck && !confirm);
  const fmt = (n: number) => n.toLocaleString(lang, { maximumFractionDigits: 2 }) + " g";

  async function save() {
    if (disabled) return;
    const state = useAppStore.getState();
    const key = [full, mass(gross), coreWeight].join("/");
    if (attempt.current?.key !== key) attempt.current = { key, receipt: newPendingOp("spool_weigh", {}).id };
    const receipt = attempt.current.receipt;
    setBusy(true);
    setProblem(null);
    try {
      let calibration: Calibration | null = null;
      const replacement = coreWeight !== (spool.core_weight ?? 250) ? coreWeight : undefined;
      if (state.transportMode === "android_standalone") {
        if (full) state.calibrateFullSpool(spool.id, mass(gross), receipt);
        else calibration = state.applyLocalSpoolWeigh(spool.id, mass(gross), receipt, replacement);
      } else {
        const payload = full ? { new_full_gross_g: mass(gross), reset_used_to_zero: true }
          : { gross_weight_g: mass(gross), core_weight_g: replacement };
        const response = await apiClient.request<{ waste_calibration?: Calibration }>(
          "/api/spools/" + spool.id + (full ? "/calibrate-tare" : "/weigh"), {
            method: "POST", body: { ...payload, ...weightSnapshot(spool), op_id: receipt },
          });
        calibration = response.waste_calibration ?? null;
        await state.refreshAll(true);
      }
      if (full && tare !== null) state.addToast(t("spools.tare_calibrated") + " · " + fmt(tare), "success");
      else if (calibration?.updated) state.addToast(t("spools.ema_calibrated") + " · " + calibration.new_waste_pct + "%" +
        (calibration.nozzle_mm ? " · Ø " + calibration.nozzle_mm + " mm" : ""), "success");
      else if (calibration?.reason === "mixed_nozzles" || calibration?.reason === "unknown_nozzle")
        state.addToast(t(calibration.reason === "mixed_nozzles" ? "set.mixed_nozzles" : "set.unknown_nozzle"), "info");
      else if (calibration?.reason === "outlier") state.addToast(t("spools.ema_outlier"), "info");
      else state.addToast(t("common.saved"), "success");
      close();
    } catch (error) {
      const status = (error as { status?: number })?.status;
      setProblem(status === 409 || status === 412 ? "tare.changed" : status === 426 ? "sync.upgradeHost" : "series.error");
    } finally { setBusy(false); }
  }

  return <Modal open onClose={() => { if (!busy) close(); }} title={t("spools.weigh")} maxWidthClass="max-w-md">
    <form className="space-y-3 text-sm" onSubmit={event => { event.preventDefault(); void save(); }}>
      <p className="font-semibold [overflow-wrap:anywhere]">{spool.brand} {spool.material} · {spool.color_name} · {fmt(spool.label_weight)}</p>
      <label className="block text-xs">
        {t("tare.gross")}
        <input inputMode="decimal" autoComplete="off" className={input} disabled={busy} data-testid="spool-gross"
          value={gross} onChange={event => { setGross(event.target.value); setConfirm(false); }} />
      </label>
      {!full && <label className="block text-xs">
        {t("tare.empty")}
        <input inputMode="decimal" autoComplete="off" className={input} disabled={busy} data-testid="spool-tare"
          value={core} onChange={event => { setCore(event.target.value); setConfirm(false); }} />
        <span className="block mt-1 text-slate-500 dark:text-slate-400">{t("tare.coreHint")}</span>
      </label>}
      <label className="flex items-start gap-2 text-xs">
        <input type="checkbox" className="accent-bambu-500" checked={full} disabled={busy} data-testid="tare-full"
          onChange={event => { setFull(event.target.checked); setConfirm(false); }} />
        <span>{t("spools.calibrate_tare_mode")}</span>
      </label>
      {full && <p className="text-xs">{t("spools.calibrate_tare_hint")}</p>}
      <div role="status" data-testid="tare-preview" className="p-3 rounded-xl bg-bambu-500/10 text-xs tabular-nums">
        {changed ? t("tare.changed") : !valid ? t(full ? "tare.invalid" : "series.invalid")
          : full && tare !== null ? <strong>{t("spools.core_weight")} · {fmt(tare)}</strong>
            : preview && <>
              <strong>{t("series.net")} · {fmt(preview.net)}</strong>
              <p>{t("series.change")} · {preview.change > 0 ? "+" : ""}{fmt(preview.change)}</p>
            </>}
      </div>
      {!changed && valid && needsCheck && <label className="flex items-start gap-2 text-xs text-amber-800 dark:text-amber-300">
        <input type="checkbox" checked={confirm} disabled={busy} data-testid="tare-confirm"
          onChange={event => setConfirm(event.target.checked)} />
        {t(full ? "tare.reset" : preview && preview.net > spool.label_weight ? "series.larger" : "series.check")}
      </label>}
      {!changed && problem && <p role="alert" className="text-sm text-red-500">{t(problem)}</p>}
      <div className="flex flex-wrap justify-end gap-2 text-xs">
        <button type="button" disabled={busy} onClick={close} className="px-3 py-2 rounded-xl bg-slate-200 dark:bg-cockpit-card">
          {t("common.cancel")}
        </button>
        <button type="submit" disabled={disabled} data-testid="tare-save"
          className="px-4 py-2 rounded-xl font-semibold bg-bambu-500 text-white disabled:opacity-40">
          {t(full ? "spools.calibrate_tare_btn" : "common.save")}
        </button>
      </div>
    </form>
  </Modal>;
}
