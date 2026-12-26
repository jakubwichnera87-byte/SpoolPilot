import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Download,
  FilePenLine,
  History,
  RefreshCw,
  Save,
  ShieldCheck,
  Sliders,
  Sparkles,
  Upload,
} from "lucide-react";
import { apiClient } from "../platform/transport";
import { useAppStore } from "../store/useAppStore";
import { fieldCategory, fieldInfo, type FieldCategory } from "../i18n/profileFields";
import { saveTextFile } from "./CsvDownload";

type Kind = "machine" | "filament" | "process";
type Item = {
  key: string;
  name: string;
  kind: Kind;
  account: string;
  current: boolean;
  factory: boolean;
  filename: string;
  path?: string;
};
type Catalog = { items: Item[]; active: Record<Kind, string[]> };
type Scalar = string | number | boolean;
type Value = Scalar | Scalar[];
type AuditIssue = { level: "error" | "warning" | "info"; code: string; field: string; message_pl: string; message_en: string };
type AuditReport = {
  ok: boolean;
  severity: "ok" | "warning" | "error";
  issues: AuditIssue[];
  stats?: Record<string, unknown>;
};
type BackupItem = { filename: string; size: number; mtime: number };
type Preset = {
  key: string;
  kind?: Kind;
  account?: string;
  path?: string;
  filename?: string;
  revision: string;
  data: Record<string, unknown>;
  fields: Record<string, Value>;
  factory: boolean;
  audit?: AuditReport;
  backups?: BackupItem[];
  detected_nozzle?: string | null;
  detected_material?: string | null;
  compatible_printers?: string[];
};
type NozzleRecommendRes = {
  ok: boolean;
  nozzle_mm: string;
  material: string;
  style: string;
  patch: Record<string, Value>;
  suggested_name: string;
  warnings_pl: string[];
  warnings_en: string[];
  audit: AuditReport;
};

const base = "/api/gcode-studio/profiles/editor";
const locked = new Set(
  "name from type inherits version instantiation is_custom_defined compatible_printers filament_settings_id printer_settings_id print_settings_id include setting_id filament_id user_id base_id printer_model printer_variant compatible_prints compatible_printers_condition compatible_prints_condition".split(
    " ",
  ),
);
const control =
  "rounded-xl border border-slate-300 dark:border-cockpit-border bg-white dark:bg-cockpit-card px-3 py-2.5 text-sm min-w-0 max-w-full";
const button = control + " inline-flex items-center gap-2 font-semibold hover:border-bambu-500 disabled:opacity-50";
const primary =
  "inline-flex items-center gap-2 rounded-xl bg-bambu-500 text-white font-semibold px-4 py-3 text-sm disabled:opacity-50";
const muted = "text-xs leading-relaxed text-slate-500 dark:text-cockpit-muted";
const values = (value: Value) => (Array.isArray(value) ? value : [value]);
const script = (name: string) => /gcode|g_code/i.test(name);
const order = (name: string) => (name === "machine_start_gcode" ? 0 : script(name) ? 1 : 2);
const sorted = (doc: Preset) => Object.keys(doc.fields).sort((a, b) => order(a) - order(b) || a.localeCompare(b));

function parseFile(raw: string): Preset {
  const data = JSON.parse(raw);
  if (
    !data ||
    typeof data.name !== "string" ||
    !(
      data.inherits ||
      data.from ||
      data.printer_settings_id ||
      data.filament_settings_id ||
      data.print_settings_id ||
      ["machine", "filament", "process"].includes(data.type)
    )
  )
    throw Error();
  const fields = Object.fromEntries(
    Object.entries(data).filter(
      ([k, v]) =>
        !locked.has(k) &&
        values(v as Value).length &&
        values(v as Value).every((x) => ["number", "boolean", "string"].includes(typeof x)),
    ),
  );
  const kind: Kind = data.filament_settings_id || data.type === "filament"
    ? "filament"
    : data.print_settings_id || data.type === "process"
      ? "process"
      : "machine";
  return { data, fields: fields as Preset["fields"], key: "", kind, factory: false, revision: "" };
}

function decode(original: Value, input: string[]): Value {
  const converted = values(original).map((v, i) => {
    const raw = input[i] ?? "";
    if (typeof v === "number") {
      if (!raw.trim() || !Number.isFinite(Number(raw))) throw Error();
      return Number(raw);
    }
    return typeof v === "boolean" ? raw === "true" : raw;
  });
  return Array.isArray(original) ? converted : converted[0]!;
}

export function ProfileButton({ open }: { open: () => void }) {
  const t = useAppStore((s) => s.t);
  return (
    <button type="button" className={button} data-testid="studio-profiles" onClick={open}>
      <FilePenLine size={17} className="text-bambu-500" />
      {t("profile.title")}
    </button>
  );
}

export function StudioProfileEditor({
  close,
  openInWizard,
}: {
  close: () => void;
  openInWizard?: (profilePath: string) => void;
}) {
  const t = useAppStore((s) => s.t);
  const language = useAppStore((s) => s.settings.language);
  const spools = useAppStore((s) => s.spools);
  const liveNozzle = useAppStore((s) => s.live.printer_info?.stable_nozzle_diameter);
  const local = useAppStore((s) => s.transportMode === "android_standalone");

  const [catalog, setCatalog] = useState<Catalog>();
  const [refresh, setRefresh] = useState(0);
  const [kindFilter, setKindFilter] = useState<"all" | Kind>("all");
  const [profileQuery, setProfileQuery] = useState("");
  const [selected, select] = useState("");
  const [doc, setDoc] = useState<Preset>();
  const [field, setField] = useState("");
  const [fieldCat, setFieldCat] = useState<"all" | "edited" | FieldCategory>("all");
  const [search, filter] = useState("");
  const [edits, setEdits] = useState<Record<string, string[]>>({});
  const [audit, setAudit] = useState<AuditReport | undefined>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [studioOpenErr, setStudioOpenErr] = useState(false);
  const [saved, setSaved] = useState("");
  const [confirming, confirmSave] = useState(false);

  // Nozzle-specific filament tuner state
  const [tuneNozzle, setTuneNozzle] = useState<string>("0.4");
  const [tuneStyle, setTuneStyle] = useState<"quality" | "balanced" | "speed" | "strength">("balanced");
  const [tuneSpoolId, setTuneSpoolId] = useState<string>("");
  const [tuneNotes, setTuneNotes] = useState<string[]>([]);
  const [copyName, setCopyName] = useState<string>("");

  const changed = Object.keys(edits);
  const discard = () => !changed.length || window.confirm(t("profile.discard"));

  const visibleItems = (catalog?.items ?? []).filter((i) => {
    if (kindFilter !== "all" && i.kind !== kindFilter) return false;
    const q = profileQuery.trim().toLowerCase();
    if (q && !`${i.name} ${i.account} ${i.kind}`.toLowerCase().includes(q)) return false;
    return true;
  });

  const allFieldNames = doc ? sorted(doc) : [];
  const names = allFieldNames.filter((k) => {
    if (fieldCat === "edited" && !edits[k]) return false;
    if (fieldCat !== "all" && fieldCat !== "edited" && fieldCategory(k) !== fieldCat) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    const info = fieldInfo(k);
    const hay = `${k} ${info?.pl ?? ""} ${info?.en ?? ""}`.toLowerCase();
    return hay.includes(q);
  });
  const active = names.includes(field) ? field : names[0] ?? "";
  const value = doc?.fields[active];
  const activeInfo = active ? fieldInfo(active) : undefined;
  const choices = catalog?.items.filter((i) => i.current && i.kind === "machine") ?? [];
  const picked = catalog?.items.find((i) => i.key === selected);
  const calibratedSpools = spools.filter((sp) => !sp.archived && (sp.flow_ratio != null || sp.pa_k != null));

  function show(next?: Preset) {
    setDoc(next);
    setField(next ? sorted(next)[0] ?? "" : "");
    setFieldCat("all");
    filter("");
    setEdits({});
    setAudit(next?.audit);
    setSaved("");
    setError("");
    setStudioOpenErr(false);
    confirmSave(false);
    setTuneNotes([]);
    setCopyName("");
    if (next) {
      const n = next.detected_nozzle || (liveNozzle && ["0.2", "0.4", "0.6", "0.8"].includes(String(liveNozzle)) ? String(liveNozzle) : "0.4");
      setTuneNozzle(n);
    }
  }

  useEffect(() => {
    if (local) {
      setCatalog(undefined);
      setBusy(false);
      return;
    }
    let live = true;
    setBusy(true);
    apiClient
      .request<Catalog>(base)
      .then((c) => {
        if (!live) return;
        setCatalog(c);
        const machines = c.items.filter((i) => i.current && i.kind === "machine");
        select(machines.length === 1 ? machines[0]!.key : "");
      })
      .catch(() => {
        if (live) setError(t("profile.unavailable"));
      })
      .finally(() => {
        if (live) setBusy(false);
      });
    return () => {
      live = false;
    };
  }, [local, t, refresh]);

  async function load(overrideKey?: string) {
    const keyToLoad = overrideKey ?? selected;
    if (!keyToLoad || !discard()) return;
    setBusy(true);
    setError("");
    setStudioOpenErr(false);
    try {
      const loaded = await apiClient.request<Preset>(base + "/read", { method: "POST", body: { key: keyToLoad } });
      show(loaded);
    } catch {
      setError(t("profile.unavailable"));
    } finally {
      setBusy(false);
    }
  }

  async function openFile(file: File) {
    if (!discard()) return;
    setBusy(true);
    try {
      if (file.size > 2 * 1024 * 1024) throw Error();
      show(parseFile(await file.text()));
    } catch {
      setError(t("profile.invalid"));
    } finally {
      setBusy(false);
    }
  }

  function change(index: number, text: string) {
    if (value === undefined) return;
    const original = values(value).map(String);
    const edited = [...(edits[active] ?? original)];
    edited[index] = text;
    const next = { ...edits, [active]: edited };
    if (edited.every((s, i) => s === original[i])) delete next[active];
    setEdits(next);
    confirmSave(false);
    setError("");
    setStudioOpenErr(false);
    setSaved("");
  }

  function decodeEdits(): Record<string, Value> | null {
    if (!doc) return null;
    try {
      return Object.fromEntries(changed.map((k) => [k, decode(doc.fields[k]!, edits[k]!)]));
    } catch {
      setError(t("profile.number"));
      return null;
    }
  }

  async function runAudit() {
    if (!doc || !doc.key || local) return;
    const changes = decodeEdits();
    if (!changes) return;
    setBusy(true);
    try {
      const res = await apiClient.request<AuditReport>(base + "/audit", {
        method: "POST",
        body: { key: doc.key, changes, target_nozzle: doc.kind === "filament" ? tuneNozzle : undefined },
      });
      setAudit(res);
    } catch {
      setError(t("profile.unavailable"));
    } finally {
      setBusy(false);
    }
  }

  async function applyNozzleTune() {
    if (!doc || !doc.key || local) return;
    setBusy(true);
    setError("");
    try {
      const pickedSpool = calibratedSpools.find((s) => String(s.id) === tuneSpoolId);
      const res = await apiClient.request<NozzleRecommendRes>(base + "/recommend-nozzle", {
        method: "POST",
        body: {
          key: doc.key,
          nozzle_mm: tuneNozzle,
          style: tuneStyle,
          spool_flow_ratio: pickedSpool?.flow_ratio ?? undefined,
          spool_pa_k: pickedSpool?.pa_k ?? undefined,
        },
      });
      const nextEdits: Record<string, string[]> = { ...edits };
      for (const [k, v] of Object.entries(res.patch)) {
        if (!(k in doc.fields)) continue;
        const orig = values(doc.fields[k]!).map(String);
        const target = values(v).map(String);
        if (target.every((s, i) => s === orig[i])) {
          delete nextEdits[k];
        } else {
          nextEdits[k] = target;
        }
      }
      setEdits(nextEdits);
      setCopyName(res.suggested_name);
      setAudit(res.audit);
      setTuneNotes(language === "pl" ? res.warnings_pl : res.warnings_en);
      setFieldCat("edited");
      confirmSave(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("profile.unavailable"));
    } finally {
      setBusy(false);
    }
  }

  async function saveNozzleCopy() {
    if (!doc || !doc.key || local || !copyName.trim()) return;
    const changes = decodeEdits();
    if (!changes) return;
    setBusy(true);
    setError("");
    setStudioOpenErr(false);
    setSaved("");
    try {
      const res = await apiClient.request<{ saved: string; name: string; key: string }>(base + "/save-copy", {
        method: "POST",
        body: {
          key: doc.key,
          revision: doc.revision,
          new_name: copyName.trim(),
          changes,
          target_nozzle: doc.kind === "filament" ? tuneNozzle : undefined,
        },
      });
      show();
      setSaved(`${t("profile.copy_saved")}: ${res.saved}`);
      const refreshed = await apiClient.request<Catalog>(base).catch(() => undefined);
      if (refreshed) {
        setCatalog(refreshed);
        select(res.key);
      }
    } catch (e) {
      const reason = e instanceof Error ? e.message : "";
      if (reason === "studio_open") setStudioOpenErr(true);
      setError(
        t(
          reason === "studio_open"
            ? "profile.running"
            : reason === "profile_changed"
              ? "profile.conflict"
              : "profile.unavailable",
        ),
      );
    } finally {
      setBusy(false);
    }
  }

  async function restoreBackup(backupName: string) {
    if (!doc || !doc.key || local) return;
    if (!window.confirm(`${t("profile.restore_btn")} ${backupName}?`)) return;
    setBusy(true);
    setError("");
    setStudioOpenErr(false);
    try {
      const res = await apiClient.request<{ restored: string; from_backup: string }>(base + "/restore", {
        method: "POST",
        body: { key: doc.key, revision: doc.revision, backup_name: backupName },
      });
      const reloaded = await apiClient.request<Preset>(base + "/read", { method: "POST", body: { key: doc.key } });
      show(reloaded);
      setSaved(`${t("profile.restored_ok")}: ${res.from_backup}`);
    } catch (e) {
      const reason = e instanceof Error ? e.message : "";
      if (reason === "studio_open") setStudioOpenErr(true);
      setError(
        t(
          reason === "studio_open"
            ? "profile.running"
            : reason === "profile_changed"
              ? "profile.conflict"
              : "profile.unavailable",
        ),
      );
    } finally {
      setBusy(false);
    }
  }

  async function closeBambuStudio() {
    setBusy(true);
    try {
      await apiClient.request("/api/gcode-studio/profiles/close-bambu", { method: "POST" });
      setStudioOpenErr(false);
      setError("");
    } catch {
      setError(t("profile.unavailable"));
    } finally {
      setBusy(false);
    }
  }

  async function write(exportOnly: boolean) {
    if (!doc) return;
    setError("");
    setStudioOpenErr(false);
    setSaved("");
    const changes = decodeEdits();
    if (!changes) return;
    const data = { ...doc.data, ...changes };
    if (exportOnly) {
      const file = String(data.name).replace(/[\\/:*?"<>|]/g, "_") + ".json";
      try {
        saveTextFile(file, "application/json", JSON.stringify(data, null, 4));
      } catch {
        setError(t("profile.unavailable"));
      }
      return;
    }
    setBusy(true);
    try {
      const res = await apiClient.request<{ saved: string; backup?: string }>(base + "/save", {
        method: "POST",
        body: { key: doc.key, revision: doc.revision, changes },
      });
      show();
      setSaved(t("profile.saved") + " " + res.saved + (res.backup ? " · " + t("profile.backup") + " " + res.backup : ""));
      const refreshed = await apiClient.request<Catalog>(base).catch(() => undefined);
      if (refreshed) {
        setCatalog(refreshed);
        const account = catalog?.items.find((i) => i.key === doc.key)?.account;
        select(refreshed.items.find((i) => i.account === account && i.filename === res.saved && !i.factory)?.key ?? "");
      }
    } catch (e) {
      const reason = e instanceof Error ? e.message : "";
      if (reason === "studio_open") setStudioOpenErr(true);
      setError(
        t(
          reason === "studio_open"
            ? "profile.running"
            : reason === "profile_changed"
              ? "profile.conflict"
              : "profile.unavailable",
        ),
      );
    } finally {
      setBusy(false);
      confirmSave(false);
    }
  }

  const fmtVal = (v: Value | string[]) => {
    const txt = Array.isArray(v) ? v.join(", ") : String(v);
    if (txt.includes("\n") || txt.length > 60) {
      return `${txt.split("\n").length} lines (${txt.length} chars)`;
    }
    return txt;
  };

  return (
    <section className="space-y-4 max-w-5xl mx-auto" data-testid="studio-editor">
      <div className="flex items-center flex-wrap gap-3">
        <button
          className={button}
          disabled={busy}
          onClick={() => {
            if (discard()) close();
          }}
        >
          <ArrowLeft size={16} />
          G-code Studio
        </button>
        <h1 className="font-bold text-lg">{t("profile.title")}</h1>
      </div>

      <fieldset
        disabled={busy}
        className="min-w-0 rounded-2xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border p-4 space-y-3"
      >
        {!local && (
          <>
            <div className="flex items-center gap-2 justify-between">
              <p className={muted}>{t("profile.hint")}</p>
              <button
                className={button}
                aria-label={t("common.refresh")}
                title={t("common.refresh")}
                onClick={() => {
                  if (discard()) {
                    show();
                    setRefresh((n) => n + 1);
                  }
                }}
              >
                <RefreshCw size={16} />
              </button>
            </div>
            {catalog && Object.values(catalog.active).flat().length > 0 && (
              <p className="text-sm break-words">
                <span className="text-bambu-500 font-semibold">{t("profile.current")} · </span>
                {Object.values(catalog.active).flat().join(" · ")}
              </p>
            )}

            {/* Category filter pills + quick search across profiles */}
            {catalog?.items.length ? (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {(["all", "machine", "filament", "process"] as const).map((kf) => (
                    <button
                      key={kf}
                      type="button"
                      onClick={() => setKindFilter(kf)}
                      className={`px-2.5 py-1 rounded-lg text-xs font-semibold border transition-colors ${
                        kindFilter === kf
                          ? "bg-bambu-500/20 border-bambu-500 text-bambu-400"
                          : "bg-slate-100 dark:bg-cockpit-card border-slate-200 dark:border-cockpit-border"
                      }`}
                    >
                      {kf === "all" ? t("profile.all") : t(`profile.${kf}` as `profile.${Kind}`)}
                    </button>
                  ))}
                  <input
                    type="search"
                    value={profileQuery}
                    onChange={(e) => setProfileQuery(e.target.value)}
                    placeholder={t("profile.search_profiles")}
                    className="ml-auto px-2.5 py-1 rounded-lg text-xs border border-slate-300 dark:border-cockpit-border bg-white dark:bg-cockpit-card min-w-0 w-44 max-w-full"
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  <select
                    aria-label={t("profile.title")}
                    className={control + " grow w-56"}
                    value={selected}
                    onChange={(e) => {
                      select(e.target.value);
                      confirmSave(false);
                    }}
                  >
                    <option value="">{t("profile.choose")}</option>
                    {visibleItems.map((i) => (
                      <option key={i.key} value={i.key}>
                        {i.current ? "★ " : ""}
                        {t(("profile." + i.kind) as `profile.${Kind}`)} · {i.name} · {i.account}{" "}
                        {i.factory ? "· " + t("profile.factory") : ""}
                      </option>
                    ))}
                  </select>
                  <button className={button} data-testid="profile-load" disabled={!picked} onClick={() => void load()}>
                    {doc && picked?.key === doc.key ? <RefreshCw size={16} /> : <Upload size={16} />}
                    {doc && picked?.key === doc.key ? t("common.refresh") : t("profile.load")}
                  </button>
                </div>
              </div>
            ) : (
              !busy && <p className="text-sm">{t("profile.none")}</p>
            )}
            {choices.length > 1 && <p className={muted}>{t("profile.account")}</p>}
          </>
        )}
        <div className="flex items-center gap-3 flex-wrap">
          <label className={button + " cursor-pointer"}>
            <Upload size={16} />
            {t("profile.file")}
            <input
              type="file"
              className="sr-only"
              accept=".json,application/json"
              data-testid="profile-file"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void openFile(f);
                e.target.value = "";
              }}
            />
          </label>
          <span className={muted + " flex-1 min-w-40"}>{t("profile.portable")}</span>
        </div>
      </fieldset>

      {busy && <p role="status">{t("common.loading")}</p>}
      {saved && (
        <p role="status" className="text-emerald-500 break-all">
          {saved}
        </p>
      )}

      {doc && (
        <fieldset
          disabled={busy}
          className="min-w-0 rounded-2xl p-4 space-y-4 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="font-semibold break-words">
                {String(doc.data.name)} · {catalog?.items.find((i) => i.key === doc.key)?.account ?? "JSON"}
              </h2>
              {!!doc.data.inherits && (
                <p className={muted}>
                  {t("profile.parent")} · {String(doc.data.inherits)}
                </p>
              )}
              {doc.compatible_printers && doc.compatible_printers.length > 0 && (
                <p className={muted}>
                  {t("profile.compatible_nozzles")}: {doc.compatible_printers.join(", ")}
                </p>
              )}
            </div>
            {doc.kind === "machine" && doc.path && !doc.factory && openInWizard && (
              <button
                type="button"
                data-testid="profile-open-wizard"
                onClick={() => {
                  if (discard()) openInWizard(doc.path!);
                }}
                className={button}
              >
                <Sparkles size={15} className="text-bambu-500" />
                {t("profile.open_in_wizard")}
              </button>
            )}
          </div>

          {/* Live Safety & Duplicate Audit Banner */}
          {audit && (
            <div
              data-testid="profile-audit-banner"
              className={`rounded-xl p-3 border text-xs space-y-1.5 ${
                audit.severity === "error"
                  ? "bg-red-500/10 border-red-500/30 text-red-700 dark:text-red-300"
                  : audit.severity === "warning"
                    ? "bg-amber-500/10 border-amber-500/30 text-amber-800 dark:text-amber-300"
                    : "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-bold inline-flex items-center gap-1.5">
                  {audit.severity === "ok" ? (
                    <CheckCircle2 size={15} />
                  ) : audit.severity === "error" ? (
                    <AlertTriangle size={15} />
                  ) : (
                    <ShieldCheck size={15} />
                  )}
                  {t("profile.audit_title")}:{" "}
                  {audit.severity === "ok"
                    ? t("profile.audit_ok")
                    : audit.severity === "error"
                      ? t("profile.audit_errors")
                      : t("profile.audit_warnings")}
                </span>
                {doc.key && !local && (
                  <button
                    type="button"
                    onClick={() => void runAudit()}
                    className="px-2 py-0.5 rounded-lg border border-current/30 text-[11px] font-semibold hover:bg-black/5 dark:hover:bg-white/5"
                  >
                    {t("profile.audit_check_btn")}
                  </button>
                )}
              </div>
              {audit.issues.length > 0 && (
                <ul className="list-disc pl-4 space-y-0.5">
                  {audit.issues.map((iss, idx) => (
                    <li key={idx}>
                      <span className="font-mono text-[11px] opacity-80">[{iss.field}]</span>{" "}
                      {language === "pl" ? iss.message_pl : iss.message_en}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Nozzle-Specific Filament Tuner (shown for Filament profiles on PC) */}
          {doc.kind === "filament" && doc.key && !local && (
            <div
              data-testid="filament-nozzle-tuner"
              className="rounded-xl p-3.5 bg-bambu-500/5 border border-bambu-500/25 space-y-3"
            >
              <div>
                <h3 className="text-sm font-bold flex items-center gap-1.5">
                  <Sliders size={15} className="text-bambu-500" />
                  {t("profile.nozzle_tuner_title")}
                </h3>
                <p className={muted + " mt-0.5"}>{t("profile.nozzle_tuner_hint")}</p>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
                <label className="space-y-1">
                  <span className="text-slate-500 dark:text-slate-400 font-semibold">{t("profile.nozzle_size")}</span>
                  <select
                    data-testid="tuner-nozzle"
                    value={tuneNozzle}
                    onChange={(e) => setTuneNozzle(e.target.value)}
                    className={control + " w-full py-2 text-xs"}
                  >
                    <option value="0.2">0.2 mm (Detale / Miniatury)</option>
                    <option value="0.4">0.4 mm (Uniwersalna)</option>
                    <option value="0.6">0.6 mm (Szybka / CF / Wood)</option>
                    <option value="0.8">0.8 mm (Grube ściany / Max Flow)</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-slate-500 dark:text-slate-400 font-semibold">{t("profile.tune_style")}</span>
                  <select
                    data-testid="tuner-style"
                    value={tuneStyle}
                    onChange={(e) => setTuneStyle(e.target.value as typeof tuneStyle)}
                    className={control + " w-full py-2 text-xs"}
                  >
                    <option value="balanced">{t("profile.style_balanced")}</option>
                    <option value="quality">{t("profile.style_quality")}</option>
                    <option value="speed">{t("profile.style_speed")}</option>
                    <option value="strength">{t("profile.style_strength")}</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-slate-500 dark:text-slate-400 font-semibold">{t("profile.pull_spool_cal")}</span>
                  <select
                    value={tuneSpoolId}
                    onChange={(e) => setTuneSpoolId(e.target.value)}
                    className={control + " w-full py-2 text-xs"}
                  >
                    <option value="">{t("profile.pull_spool_none")}</option>
                    {calibratedSpools.map((sp) => (
                      <option key={sp.id} value={String(sp.id)}>
                        #{sp.id} {sp.material} {sp.color_name}
                        {sp.flow_ratio != null ? ` · Flow ${sp.flow_ratio}` : ""}
                        {sp.pa_k != null ? ` · K ${sp.pa_k}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="flex flex-wrap items-end gap-2">
                <button
                  type="button"
                  data-testid="btn-apply-nozzle-tune"
                  onClick={() => void applyNozzleTune()}
                  className={button + " py-2 text-xs"}
                >
                  <Sparkles size={14} className="text-bambu-500" />
                  {t("profile.apply_nozzle_tune")}
                </button>
                <label className="flex-1 min-w-44 space-y-1 text-xs">
                  <span className="text-slate-500 dark:text-slate-400">{t("profile.copy_name_label")}</span>
                  <input
                    type="text"
                    value={copyName}
                    onChange={(e) => setCopyName(e.target.value)}
                    placeholder={`${String(doc.data.name)} - ${tuneNozzle} nozzle`}
                    className={control + " w-full py-2 text-xs"}
                  />
                </label>
                <button
                  type="button"
                  data-testid="btn-save-nozzle-copy"
                  disabled={!copyName.trim() || doc.key !== selected}
                  onClick={() => void saveNozzleCopy()}
                  className={primary + " py-2 px-3 text-xs"}
                >
                  <Save size={14} />
                  {t("profile.save_nozzle_copy")}
                </button>
              </div>
              {tuneNotes.length > 0 && (
                <ul className="text-xs text-amber-700 dark:text-amber-300 list-disc pl-4 space-y-0.5">
                  {tuneNotes.map((n, i) => (
                    <li key={i}>{n}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Field category quick-filter chips */}
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                { id: "all", label: t("profile.cat_all") },
                { id: "edited", label: `${t("profile.cat_edited")} (${changed.length})` },
                { id: "gcode", label: t("profile.cat_gcode") },
                { id: "temp", label: t("profile.cat_temp") },
                { id: "flow", label: t("profile.cat_flow") },
                { id: "cooling", label: t("profile.cat_cooling") },
                { id: "retract", label: t("profile.cat_retract") },
                { id: "speed", label: t("profile.cat_speed") },
              ] as const
            ).map((chip) => (
              <button
                key={chip.id}
                type="button"
                onClick={() => setFieldCat(chip.id)}
                className={`px-2 py-1 rounded-lg text-[11px] font-semibold border transition-colors ${
                  fieldCat === chip.id
                    ? "bg-bambu-500/20 border-bambu-500 text-bambu-400"
                    : "bg-slate-100 dark:bg-cockpit-card border-slate-200 dark:border-cockpit-border"
                }`}
              >
                {chip.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap gap-2">
            <input
              type="search"
              className={control + " grow w-44"}
              value={search}
              onChange={(e) => filter(e.target.value)}
              placeholder={t("profile.find")}
            />
            <select
              className={control + " grow w-60"}
              aria-label={t("profile.field")}
              value={active}
              onChange={(e) => setField(e.target.value)}
            >
              {names.map((k) => (
                <option key={k} value={k}>
                  {edits[k] ? "• " : ""}
                  {k}
                </option>
              ))}
            </select>
          </div>

          {value === undefined ? (
            <p className={muted}>{t("profile.noFields")}</p>
          ) : (
            <>
              <div className="space-y-1">
                <p className="text-xs font-mono break-all">
                  {active} {!(active in doc.data) && " · " + t("profile.inherited")}
                </p>
                {activeInfo && (
                  <div className="rounded-lg bg-slate-50 dark:bg-cockpit-card/70 border border-slate-200 dark:border-cockpit-border px-3 py-2 text-xs space-y-0.5">
                    <p className="text-slate-700 dark:text-slate-200">
                      {language === "pl" ? activeInfo.pl : activeInfo.en}
                    </p>
                    {(activeInfo.hint_pl || activeInfo.hint_en) && (
                      <p className="text-bambu-600 dark:text-bambu-400">
                        💡 {language === "pl" ? activeInfo.hint_pl : activeInfo.hint_en}
                      </p>
                    )}
                  </div>
                )}
              </div>
              {values(value).map((v, i) => {
                const current = edits[active]?.[i] ?? String(v);
                return typeof v === "boolean" ? (
                  <input
                    key={i}
                    aria-label={active}
                    type="checkbox"
                    checked={current === "true"}
                    onChange={(e) => change(i, String(e.target.checked))}
                  />
                ) : (
                  <textarea
                    key={active + i}
                    aria-label={active}
                    spellCheck={false}
                    value={current}
                    onChange={(e) => change(i, e.target.value)}
                    rows={script(active) || current.includes("\n") ? 12 : 1}
                    className={control + " w-full block font-mono leading-relaxed resize-y"}
                  />
                );
              })}
              {edits[active] && (
                <button
                  className={button}
                  onClick={() => {
                    const next = { ...edits };
                    delete next[active];
                    setEdits(next);
                    confirmSave(false);
                  }}
                >
                  {t("profile.reset")}
                </button>
              )}
            </>
          )}

          {changed.length > 0 && (
            <div className="rounded-xl bg-slate-50 dark:bg-cockpit-card/60 border border-slate-200 dark:border-cockpit-border p-3 space-y-1 text-xs">
              <div className="font-semibold text-slate-700 dark:text-slate-200">
                {t("profile.diff_title")} ({changed.length}):
              </div>
              <ul className="space-y-0.5 font-mono text-[11px] max-h-36 overflow-y-auto">
                {changed.map((k) => (
                  <li key={k} className="break-all">
                    <span className="text-bambu-500">{k}</span>: {fmtVal(doc.fields[k]!)} →{" "}
                    <span className="text-emerald-600 dark:text-emerald-400">{fmtVal(edits[k]!)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            {doc.key && !local && !confirming && (
              <button
                className={primary}
                data-testid="profile-save"
                disabled={!changed.length || doc.key !== selected}
                onClick={() => confirmSave(true)}
              >
                <Save size={16} />
                {t(doc.factory ? "profile.copy" : "profile.save")}
              </button>
            )}
            <button className={button} onClick={() => void write(true)}>
              <Download size={16} />
              {t("profile.export")}
            </button>
          </div>

          {confirming && !local && doc.key === selected && (
            <div className="space-y-2">
              <p className="text-sm">
                {t("profile.confirm")} <strong>{String(doc.data.name)}</strong>
              </p>
              <div className="flex gap-2">
                <button className={primary} data-testid="profile-confirm" onClick={() => void write(false)}>
                  {t("common.confirm")}
                </button>
                <button className={button} onClick={() => confirmSave(false)}>
                  {t("common.cancel")}
                </button>
              </div>
            </div>
          )}

          {/* Backups (.bak) 1-click restore */}
          {doc.backups && doc.backups.length > 0 && !local && (
            <details className="pt-2 border-t border-slate-200 dark:border-cockpit-border text-xs">
              <summary className="cursor-pointer font-semibold inline-flex items-center gap-1.5 text-slate-600 dark:text-slate-300">
                <History size={14} />
                {t("profile.backups_title")} ({doc.backups.length})
              </summary>
              <div className="mt-2 space-y-1.5 max-h-40 overflow-y-auto">
                {doc.backups.map((bk) => (
                  <div
                    key={bk.filename}
                    className="flex flex-wrap items-center justify-between gap-2 p-2 rounded-lg bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border"
                  >
                    <span className="font-mono text-[11px] break-all">
                      {bk.filename} · {new Date(bk.mtime * 1000).toLocaleString()}
                    </span>
                    <button
                      type="button"
                      onClick={() => void restoreBackup(bk.filename)}
                      className="px-2.5 py-1 rounded-lg bg-slate-200 dark:bg-cockpit-panel hover:border-bambu-500 border border-slate-300 dark:border-cockpit-border text-[11px] font-semibold"
                    >
                      {t("profile.restore_btn")}
                    </button>
                  </div>
                ))}
              </div>
            </details>
          )}
        </fieldset>
      )}

      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3 text-amber-700 dark:text-amber-300 text-sm">
          <span>{error}</span>
          {studioOpenErr && !local && (
            <button type="button" onClick={() => void closeBambuStudio()} className={button + " py-1.5 text-xs"}>
              {t("profile.close_studio")}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
