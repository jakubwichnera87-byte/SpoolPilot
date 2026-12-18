import { useEffect, useState } from "react";
import { ArrowLeft, Download, FilePenLine, RefreshCw, Save, Upload } from "lucide-react";
import { apiClient } from "../platform/transport";
import { useAppStore } from "../store/useAppStore";
import { saveTextFile } from "./CsvDownload";

type Kind = "machine" | "filament" | "process";
type Item = { key:string; name:string; kind:Kind; account:string; current:boolean; factory:boolean; filename:string };
type Catalog = { items:Item[]; active:Record<Kind,string[]> };
type Scalar = string | number | boolean;
type Value = Scalar | Scalar[];
type Preset = {
  key:string; revision:string; data:Record<string,unknown>; fields:Record<string,Value>; factory:boolean;
};
const base = "/api/gcode-studio/profiles/editor";
const locked = new Set("name from type inherits version instantiation is_custom_defined compatible_printers filament_settings_id printer_settings_id print_settings_id include setting_id filament_id user_id base_id printer_model printer_variant compatible_prints compatible_printers_condition compatible_prints_condition".split(" "));
const control = "rounded-xl border border-slate-300 dark:border-cockpit-border bg-white dark:bg-cockpit-card px-3 py-2.5 text-sm min-w-0 max-w-full";
const button = control + " inline-flex items-center gap-2 font-semibold hover:border-bambu-500 disabled:opacity-50";
const primary = "inline-flex items-center gap-2 rounded-xl bg-bambu-500 text-white font-semibold px-4 py-3 text-sm disabled:opacity-50";
const muted = "text-xs leading-relaxed text-slate-500 dark:text-cockpit-muted";
const values = (value: Value) => Array.isArray(value) ? value : [value];
const script = (name:string) => /gcode|g_code/i.test(name);
const order = (name:string) => name === "machine_start_gcode" ? 0 : script(name) ? 1 : 2;
const sorted = (doc:Preset) => Object.keys(doc.fields).sort((a,b) => order(a)-order(b) || a.localeCompare(b));

function parseFile(raw:string): Preset {
  const data = JSON.parse(raw);
  if (!data || typeof data.name !== "string" || !(data.inherits || data.from ||
      data.printer_settings_id || data.filament_settings_id || data.print_settings_id ||
      ["machine","filament","process"].includes(data.type))) throw Error();
  const fields = Object.fromEntries(Object.entries(data).filter(([k,v]) => !locked.has(k) &&
    values(v as Value).length && values(v as Value).every(x=>["number","boolean","string"].includes(typeof x))));
  return {data, fields:fields as Preset["fields"], key:"", factory:false, revision:""};
}

function decode(original:Value, input:string[]):Value {
  const converted = values(original).map((v,i) => {
    const raw = input[i] ?? "";
    if (typeof v === "number") {
      if (!raw.trim() || !Number.isFinite(Number(raw))) throw Error();
      return Number(raw);
    }
    return typeof v === "boolean" ? raw === "true" : raw;
  });
  return Array.isArray(original) ? converted : converted[0]!;
}

export function ProfileButton({open}:{open:()=>void}) {
  const t = useAppStore(s=>s.t);
  return <button type="button" className={button} data-testid="studio-profiles" onClick={open}>
    <FilePenLine size={17} className="text-bambu-500"/>{t("profile.title")}
  </button>;
}

export function StudioProfileEditor({close}:{close:()=>void}) {
  const t = useAppStore(s=>s.t);
  const local = useAppStore(s=>s.transportMode === "android_standalone");
  const [catalog,setCatalog] = useState<Catalog>();
  const [refresh,setRefresh] = useState(0);
  const [selected,select] = useState("");
  const [doc,setDoc] = useState<Preset>();
  const [field,setField] = useState("");
  const [search,filter] = useState("");
  const [edits,setEdits] = useState<Record<string,string[]>>({});
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const [saved,setSaved] = useState("");
  const [confirming,confirmSave] = useState(false);
  const changed = Object.keys(edits);
  const discard = () => !changed.length || window.confirm(t("profile.discard"));
  const names = doc ? sorted(doc).filter(k=>k.toLowerCase().includes(search.trim().toLowerCase())) : [];
  const active = names.includes(field) ? field : names[0] ?? "";
  const value = doc?.fields[active];
  const choices = catalog?.items.filter(i=>i.current && i.kind === "machine") ?? [];
  const picked = catalog?.items.find(i=>i.key === selected);

  function show(next?:Preset) {
    setDoc(next); setField(next ? sorted(next)[0] ?? "" : ""); filter("");
    setEdits({}); setSaved(""); setError(""); confirmSave(false);
  }

  useEffect(()=>{
    if (local) { setCatalog(undefined); setBusy(false); return; }
    let live = true;
    setBusy(true);
    apiClient.request<Catalog>(base).then(c=>{
      if (!live) return;
      setCatalog(c);
      const machines = c.items.filter(i=>i.current && i.kind === "machine");
      select(machines.length === 1 ? machines[0]!.key : "");
    }).catch(()=>{if (live) setError(t("profile.unavailable"));})
      .finally(()=>{if (live) setBusy(false);});
    return ()=>{live=false;};
  },[local,t,refresh]);

  async function load() {
    if (!selected || !discard()) return;
    setBusy(true); setError("");
    try {
      show(await apiClient.request<Preset>(base+"/read",{method:"POST",body:{key:selected}}));
    } catch { setError(t("profile.unavailable")); }
    finally { setBusy(false); }
  }

  async function openFile(file:File) {
    if (!discard()) return;
    setBusy(true);
    try {
      if (file.size > 2*1024*1024) throw Error();
      show(parseFile(await file.text()));
    } catch { setError(t("profile.invalid")); }
    finally { setBusy(false); }
  }

  function change(index:number, text:string) {
    if (value === undefined) return;
    const original = values(value).map(String);
    const edited = [...(edits[active] ?? original)];
    edited[index]=text;
    const next = {...edits, [active]:edited};
    if (edited.every((s,i)=>s===original[i])) delete next[active];
    setEdits(next); confirmSave(false); setError(""); setSaved("");
  }

  async function write(exportOnly:boolean) {
    if (!doc) return;
    setError(""); setSaved("");
    let changes;
    try {
      changes = Object.fromEntries(changed.map(k=>[k,decode(doc.fields[k]!,edits[k]!)]));
    } catch { setError(t("profile.number")); return; }
    const data = {...doc.data,...changes};
    if (exportOnly) {
      const file = String(data.name).replace(/[\\/:*?"<>|]/g,"_")+".json";
      try { saveTextFile(file,"application/json",JSON.stringify(data,null,4)); }
      catch { setError(t("profile.unavailable")); }
      return;
    }
    setBusy(true);
    try {
      const res = await apiClient.request<{saved:string;backup?:string}>(base+"/save",{
        method:"POST", body:{key:doc.key,revision:doc.revision,changes},
      });
      show();
      setSaved(t("profile.saved")+" "+res.saved+(res.backup ? " · "+t("profile.backup")+" "+res.backup : ""));
      const refreshed = await apiClient.request<Catalog>(base).catch(()=>undefined);
      if (refreshed) {
        setCatalog(refreshed);
        const account = catalog?.items.find(i=>i.key===doc.key)?.account;
        select(refreshed.items.find(i=>i.account===account && i.filename===res.saved && !i.factory)?.key ?? "");
      }
    } catch(e) {
      const reason = e instanceof Error ? e.message : "";
      setError(t(reason==="studio_open" ? "profile.running" : reason==="profile_changed" ? "profile.conflict" : "profile.unavailable"));
    } finally { setBusy(false); confirmSave(false); }
  }

  return <section className="space-y-4 max-w-5xl mx-auto" data-testid="studio-editor">
    <div className="flex items-center flex-wrap gap-3">
      <button className={button} disabled={busy} onClick={()=>{if(discard()) close();}}><ArrowLeft size={16}/>G-code Studio</button>
      <h1 className="font-bold text-lg">{t("profile.title")}</h1>
    </div>
    <fieldset disabled={busy} className="min-w-0 rounded-2xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border p-4 space-y-3">
      {!local && <>
        <div className="flex items-center gap-2 justify-between">
          <p className={muted}>{t("profile.hint")}</p>
          <button className={button} aria-label={t("common.refresh")} title={t("common.refresh")}
            onClick={()=>{if(discard()){show();setRefresh(n=>n+1);}}}><RefreshCw size={16}/></button>
        </div>
        {catalog && Object.values(catalog.active).flat().length>0 &&
          <p className="text-sm break-words"><span className="text-bambu-500 font-semibold">{t("profile.current")} · </span>
            {Object.values(catalog.active).flat().join(" · ")}</p>}
        {catalog?.items.length ? <div className="flex flex-wrap gap-2">
          <select aria-label={t("profile.title")} className={control+" grow w-56"} value={selected} onChange={e=>{select(e.target.value);confirmSave(false);}}>
            <option value="">{t("profile.choose")}</option>
            {catalog.items.map(i=><option key={i.key} value={i.key}>
              {i.current ? "★ " : ""}{t(("profile."+i.kind) as `profile.${Kind}`)} · {i.name} · {i.account} {i.factory ? "· "+t("profile.factory") : ""}
            </option>)}
          </select>
          <button className={button} data-testid="profile-load" disabled={!picked} onClick={load}>
            {doc && picked?.key===doc.key ? <RefreshCw size={16}/> : <Upload size={16}/>}
            {doc && picked?.key===doc.key ? t("common.refresh") : t("profile.load")}
          </button>
        </div> : !busy && <p className="text-sm">{t("profile.none")}</p>}
        {choices.length>1 && <p className={muted}>{t("profile.account")}</p>}
      </>}
      <div className="flex items-center gap-3 flex-wrap">
        <label className={button+" cursor-pointer"}><Upload size={16}/>{t("profile.file")}
          <input type="file" className="sr-only" accept=".json,application/json" data-testid="profile-file" onChange={e=>{
            const f=e.target.files?.[0]; if(f) void openFile(f); e.target.value="";
          }}/>
        </label>
        <span className={muted+" flex-1 min-w-40"}>{t("profile.portable")}</span>
      </div>
    </fieldset>
    {busy && <p role="status">{t("common.loading")}</p>}
    {saved && <p role="status" className="text-emerald-500 break-all">{saved}</p>}
    {doc && <fieldset disabled={busy} className="min-w-0 rounded-2xl p-4 space-y-3 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border">
      <h2 className="font-semibold break-words">{String(doc.data.name)} · {catalog?.items.find(i=>i.key===doc.key)?.account ?? "JSON"}</h2>
      {!!doc.data.inherits && <p className={muted}>{t("profile.parent")} · {String(doc.data.inherits)}</p>}
      <div className="flex flex-wrap gap-2">
        <input type="search" className={control+" grow w-44"} value={search} onChange={e=>filter(e.target.value)} placeholder={t("profile.find")}/>
        <select className={control+" grow w-60"} aria-label={t("profile.field")} value={active} onChange={e=>setField(e.target.value)}>
          {names.map(k=><option key={k} value={k}>{edits[k] ? "• " : ""}{k}</option>)}
        </select>
      </div>
      {value === undefined ? <p className={muted}>{t("profile.noFields")}</p> : <>
        <p className="text-xs font-mono break-all">{active} {!(active in doc.data) && " · "+t("profile.inherited")}</p>
        {values(value).map((v,i)=>{
          const current = edits[active]?.[i] ?? String(v);
          return typeof v==="boolean" ? <input key={i} aria-label={active} type="checkbox" checked={current==="true"} onChange={e=>change(i,String(e.target.checked))}/> :
            <textarea key={active+i} aria-label={active} spellCheck={false} value={current} onChange={e=>change(i,e.target.value)}
              rows={script(active) || current.includes("\n") ? 12 : 1}
              className={control+" w-full block font-mono leading-relaxed resize-y"}/>;
        })}
        {edits[active] && <button className={button} onClick={()=>{const next={...edits};delete next[active];setEdits(next);confirmSave(false);}}>{t("profile.reset")}</button>}
      </>}
      {changed.length>0 && <p className={muted+" break-words"}>{t("profile.changes")} · {changed.join(", ")}</p>}
      <div className="flex flex-wrap gap-2">
        {doc.key && !local && !confirming && <button className={primary} data-testid="profile-save"
          disabled={!changed.length || doc.key!==selected} onClick={()=>confirmSave(true)}>
          <Save size={16}/>{t(doc.factory ? "profile.copy" : "profile.save")}
        </button>}
        <button className={button} onClick={()=>write(true)}><Download size={16}/>{t("profile.export")}</button>
      </div>
      {confirming && !local && doc.key===selected && <div className="space-y-2">
        <p className="text-sm">{t("profile.confirm")} <strong>{String(doc.data.name)}</strong></p>
        <div className="flex gap-2">
          <button className={primary} data-testid="profile-confirm" onClick={()=>write(false)}>{t("common.confirm")}</button>
          <button className={button} onClick={()=>confirmSave(false)}>{t("common.cancel")}</button>
        </div>
      </div>}
    </fieldset>}
    {error && <p role="alert" className="text-amber-700 dark:text-amber-300 text-sm">{error}</p>}
  </section>;
}
