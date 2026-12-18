import { useState } from "react";
import { inspectLocalFile, type StudioPlate } from "../standalone/studioFile";
import type { ActivePrintFilament } from "../types/domain";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";

const transfer: Record<string,[string,string]> = {
  waiting: ["Czekam na dane wydruku", "Waiting for job details"],
  reading: ["Pobieranie pliku z drukarki", "Reading file from printer"],
  missing_ip: ["Uzupełnij adres LAN drukarki", "Set printer LAN address"],
  missing_code: ["Uzupełnij kod dostępu drukarki", "Set printer access code"],
  auth: ["Drukarka odrzuciła logowanie. Sprawdź adres IP i kod dostępu w profilu drukarki", "Printer refused login. Check the printer IP and LAN access code in its profile"],
  denied: ["Zalogowano, ale drukarka odmówiła dostępu do pliku. Sprawdź dostęp do karty SD", "Signed in, but the printer denied file access. Check SD card access"],
  network: ["Sprawdź połączenie z drukarką w sieci lokalnej", "Check local connection to printer"],
  transfer: ["Nie udało się odczytać pliku", "Could not read file"],
  missing_file: ["Brak pasującego pliku na drukarce", "No matching file on printer"],
  ambiguous: ["Pasuje kilka plików", "Several files match"],
  invalid: ["Brak użytecznej masy w pliku", "No usable mass in file"],
  mismatch: ["Niezgodna płyta lub liczba warstw", "Plate or layer count differs"],
};
type Option = Partial<StudioPlate> & { name?: string; material?: string };
export function PlatePlan({ info }: { info: ActivePrintFilament }) {
  const language = useAppStore(s => s.settings.language);
  const pl = language === "pl";
  const printer = useAppStore(s => s.dashboard?.printer_config?.id);
  const lite = useAppStore(s => s.dashboard?.printer_config?.ams_type === "ams_lite");
  const mode = useAppStore(s => s.transportMode);
  const refresh = useAppStore(s => s.refreshAll);
  const [picked, setPicked] = useState<Option[]>([]);
  const [selected, select] = useState<Option>();
  const [value, setValue] = useState("");
  const [error, showError] = useState("");
  const [busy, setBusy] = useState(false);
  if (mode === "android_standalone" || !printer || !info.tracking_id || !info.spool_id || info.plan_source === "3mf") return null;
  const slot = info.slot_label || info.active_slot_label;
  const grams = Number(value.replace(",", "."));
  const fileError = pl ? "Wybierz pocięty plik z masą jednej szpuli." : "Choose a sliced file with weight for one feed.";
  const choose = (option: Option) => {
    showError("");
    select(option);
    setValue(String(option.grams || ""));
  };
  const load = async (file?: File) => {
    if (!file || busy) return;
    setBusy(true);
    setValue("");
    setPicked([]);
    select(undefined);
    try {
      const plates = (await inspectLocalFile(file)).filter(p => p.grams && p.strands.length <= 1 && (!p.strands.length || Math.abs(p.strands[0]!.grams-p.grams)<=.05));
      if (!plates.length) throw Error();
      setPicked(plates);
      if (plates.length === 1) choose(plates[0]!);
    } catch { showError(fileError); }
    finally { setBusy(false); }
  };
  const apply = async () => {
    const prompt = pl ? "Potwierdź całą płytę z jednej szpuli" : "Confirm the entire plate uses this one reel";
    if (!window.confirm(prompt + "\n" + slot + " · " + info.spool_name + " · " + grams.toFixed(2) + " g")) return;
    setBusy(true);
    try {
      const material = selected?.material || selected?.strands?.[0]?.material;
      await apiClient.request("/api/studio/confirm", { method:"POST", body:{
        printer, job: info.tracking_id, spool: info.spool_id, grams, plate:selected?.plate,
        layers:selected?.layers, material:material === "—" ? "" : material, source:selected ? "studio" : "manual",
      }});
      setValue("");
      showError("");
      await refresh(true);
    } catch (e) {
      showError((pl ? "Sprawdź połączenie, płytę i szpulę. " : "Check the connection, plate and reel. ") +
        (e instanceof Error ? e.message : ""));
    } finally { setBusy(false); }
  };
  const retry = async () => {
    setBusy(true);
    showError("");
    try {
      await apiClient.request("/api/studio/read-again", {
        method:"POST", body:{printer, job:info.tracking_id},
      });
      await refresh(true);
    } catch {
      showError(pl ? "Sprawdź połączenie i aktywny wydruk. Ponów po 30 s." :
        "Check the connection and current job. Retry after 30 seconds.");
    } finally { setBusy(false); }
  };
  const reason = info.ftps_status && transfer[info.ftps_status]?.[pl ? 0 : 1];
  return <>
    {info.ftps_status === "cached" && <p className="text-xs text-emerald-600 dark:text-bambu-400" role="status">
      {pl ? "Odtworzono zweryfikowany plik 3MF tego wydruku" : "Restored this print’s verified 3MF"}
    </p>}
    {reason && !info.has_usage_estimate && !info.plate_grams && <p className="text-xs text-amber-500" role="status">FTPS · {reason}
      {info.ftps_status!=="waiting" && info.ftps_status!=="reading" && (pl ? ". Ponowię automatycznie." : ". Will retry automatically.")}</p>}
    {!info.has_usage_estimate && !info.plate_grams && reason && !["waiting","reading"].includes(info.ftps_status || "") &&
      <button type="button" className="text-xs px-3 py-2 rounded-lg border border-current disabled:opacity-50"
        data-testid="retry-plate" disabled={busy} onClick={()=>void retry()}>
        {pl ? "Pobierz plan ponownie" : "Read plan again"}
      </button>}
    {error && <span role="alert" className="text-xs text-amber-500">{error}</span>}
    <details className="text-xs w-full min-w-0" data-testid="studio-plan">
    <summary className="cursor-pointer font-semibold text-emerald-600 dark:text-bambu-400 py-1">
      {pl ? "Plan z Bambu Studio" : "Bambu Studio plan"} · {slot}
    </summary>
    <div className="grid gap-2 pt-2">
      <p>{pl ? "Tylko dla jednej szpuli. Plan przed korektami. Rozliczenie po zakończeniu." :
        "One reel only. Enter the unadjusted plate mass. Stock is updated at completion."}</p>
      {info.plan_source==="studio" && !info.plan_confirmed && !!info.plate_grams &&
        <button type="button" className="border rounded-lg p-2 text-left" onClick={()=>choose({grams:info.plate_grams})}>
          {pl ? "Wykryty plan" : "Detected plan"} · {info.plate_grams} g
        </button>}
      {[...(info.studio_offers || []), ...picked].map((p,i) =>
        <button key={i} type="button" className="border rounded-lg p-2 text-left break-all" onClick={()=>choose(p)}>
          {p.name || (pl ? "Płyta" : "Plate")} {p.plate || ""} · {p.grams} g
        </button>)}
      <input className="w-full min-w-0" type="file" accept=".3mf,.gcode" disabled={busy}
        aria-label="3MF / G-code" onChange={e => void load(e.currentTarget.files?.[0])}/>
      {(!lite || selected) && <div className="flex items-center gap-2">
        <input type="text" inputMode="decimal" placeholder={pl ? "Masa płyty (g)" : "Plate mass (g)"}
          readOnly={lite} value={value} className="w-0 flex-1 bg-transparent border rounded-lg p-2"
          onChange={e => {select(undefined); setValue(e.target.value);}} />
        <button type="button" className="rounded-lg p-2 bg-bambu-500 text-black disabled:opacity-50"
          disabled={busy || !/^\d{1,5}([.,]\d{1,2})?$/.test(value) || grams<=0 || grams>10000}
          onClick={()=>void apply()}>{pl ? "Przypisz" : "Assign"}</button>
      </div>}
    </div>
  </details></>;
}
