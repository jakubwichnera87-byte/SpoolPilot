import { Modal } from "../Modal";
import React, { useEffect, useState, useRef } from "react";
import {
  ChevronDown,
  ChevronUp,
  Cpu,
  Disc3,
  Flame,
  FolderOpen,
  Move,
  Play,
  RefreshCw,
  ShieldAlert,
  SkipForward,
  Terminal,
  Trash2,
  Upload,
  Wind,
  Zap,
} from "lucide-react";
import { useAppStore } from "../../store/useAppStore";
import { apiClient } from "../../platform/transport";
import {
  buildBambuAmsChangeFilamentCmd,
  buildBambuAmsControlCmd,
  buildBambuAmsFilamentSettingCmd,
  buildBambuAmsUserSettingCmd,
  buildBambuCleanPrintErrorCmd,
  buildBambuExtrusionCaliCmd,
  buildBambuGcodeLineCmd,
  buildBambuPrintOptionCmd,
  buildBambuSkipObjectsCmd,
  buildBambuUnloadFilamentCmd,
  dispatchAndroidMqttCommand,
} from "../../standalone/mqttCommands";
import type { LanModePayload, LanPlateObject, SlotView } from "../../types/domain";
import type { I18nKey } from "../../i18n";

type LanProTab = "ams" | "control" | "objects" | "sdcard";

interface SdFileEntry {
  name: string;
  path: string;
  size_bytes: number;
  modified_hint?: string;
}

export const LanProPanel: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const dashboard = useAppStore((s) => s.dashboard);
  const live = useAppStore((s) => s.live);
  const slots = useAppStore((s) => s.slots);
  const transportMode = useAppStore((s) => s.transportMode);
  const refreshAll = useAppStore((s) => s.refreshAll);
  const addToast = useAppStore((s) => s.addToast);

  const serverLanMode: LanModePayload | null =
    live.lan_mode ?? dashboard?.lan_mode ?? null;

  // On Standalone Android on Home Wi-Fi, detect direct LAN eligibility if IP + Access Code exist
  const prCfg = dashboard?.printer_config;
  const standaloneHasLan =
    transportMode === "android_standalone" &&
    Boolean(prCfg?.ip_address && prCfg?.access_code && live.online && live.lan_connected);

  const tier = transportMode === "android_standalone"
    ? (standaloneHasLan ? "lan_unlocked" : "cloud_only")
    : serverLanMode?.tier || (live.lan_connected ? "lan_unlocked" : "cloud_only");

  const isUnlocked = tier === "lan_unlocked";
  const isLockedHybrid = tier === "lan_locked";

  const [expanded, setExpanded] = useState(true);
  const [subTab, setSubTab] = useState<LanProTab>("ams");
  const [busy, setBusy] = useState(false);

  // AMS Pro controls
  const amsHw = serverLanMode?.ams_hardware;
  const [rfidInsert, setRfidInsert] = useState<boolean>(amsHw?.rfid_insert_read ?? true);
  const [rfidStartup, setRfidStartup] = useState<boolean>(amsHw?.rfid_startup_read ?? true);
  const [remainCal, setRemainCal] = useState<boolean>(true);
  const [autoRefill, setAutoRefill] = useState<boolean>(amsHw?.auto_switch_filament ?? true);
  const [spoofPrimary, setSpoofPrimary] = useState("0:0");
  const [spoofBackup, setSpoofBackup] = useState("0:1");

  // Hardware & Motion controls
  const [nozzleInput, setNozzleInput] = useState(String(Math.round(live.nozzle_target || 0)));
  const [bedInput, setBedInput] = useState(String(Math.round(live.bed_target || 0)));
  const [gcodeInput, setGcodeInput] = useState("M106 P1 S128");

  // SD Card browser
  const sdRequest = useRef(0);
  const [sdAction, setSdAction] = useState<{ path: string; kind: "print" | "delete" | "upload"; file?: File } | null>(null);
  const [sdPlate, setSdPlate] = useState("1");
  const sdStart = sdAction?.kind === "print" || (sdAction?.kind === "upload" && isUnlocked && /\.3mf$/i.test(sdAction.path));
  const sdPlateNumber = Number(sdPlate);
  const badPlate = !Number.isInteger(sdPlateNumber) || sdPlateNumber < 1 || sdPlateNumber > 32;
  const [sdDir, setSdDir] = useState("/cache");
  const [sdFiles, setSdFiles] = useState<SdFileEntry[]>([]);
  const [sdLoading, setSdLoading] = useState(false);
  const [uploadingSd, setUploadingSd] = useState(false);

  useEffect(() => {
    if (amsHw?.rfid_insert_read !== undefined && amsHw.rfid_insert_read !== null) {
      setRfidInsert(Boolean(amsHw.rfid_insert_read));
    }
    if (amsHw?.rfid_startup_read !== undefined && amsHw.rfid_startup_read !== null) {
      setRfidStartup(Boolean(amsHw.rfid_startup_read));
    }
    if (amsHw?.auto_switch_filament !== undefined && amsHw.auto_switch_filament !== null) {
      setAutoRefill(Boolean(amsHw.auto_switch_filament));
    }
  }, [amsHw?.rfid_insert_read, amsHw?.rfid_startup_read, amsHw?.auto_switch_filament]);

  const loadSdFiles = async (dir = sdDir) => {
    if (transportMode === "android_standalone") return;
    const request = ++sdRequest.current;
    setSdLoading(true);
    try {
      const res = await apiClient.request<{ files?: SdFileEntry[] }>(
        `/api/lan/sdcard/files?directory=${encodeURIComponent(dir)}`,
      );
      if (request !== sdRequest.current) return;
      setSdFiles(Array.isArray(res.files) ? res.files : []);
    } catch (err) {
      if (request !== sdRequest.current) return;
      setSdFiles([]);
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      if (request === sdRequest.current) setSdLoading(false);
    }
  };

  useEffect(() => {
    sdRequest.current++;
    setSdAction(null);
    setSdFiles([]);
    setSdPlate("1");
    if (expanded && (subTab === "sdcard" || isLockedHybrid) && (isUnlocked || isLockedHybrid) && transportMode !== "android_standalone") {
      void loadSdFiles(sdDir);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expanded, subTab, sdDir, isUnlocked, isLockedHybrid, transportMode, prCfg?.id, prCfg?.serial_number]);

  // Hide completely in pure Cloud-only mode so Cloud users see zero clutter!
  if (!isUnlocked && !isLockedHybrid) {
    return null;
  }

  const serial = String(prCfg?.serial_number || "").trim();
  const stateUpper = String(live.gcode_state || "IDLE").toUpperCase();
  const isPrinting = stateUpper === "RUNNING" || stateUpper === "PREPARE";
  const plateObjects: LanPlateObject[] = serverLanMode?.objects || [];

  const handleRetestUnlock = async () => {
    setBusy(true);
    try {
      await apiClient.request("/api/lan/retest-unlock", { method: "POST", body: {} });
      await refreshAll(true);
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handlePushVirtualRfid = async (slot: SlotView) => {
    const sp = slot.spool;
    if (!sp) return;
    if (transportMode === "android_standalone") {
      const ok = dispatchAndroidMqttCommand(
        serial,
        buildBambuAmsFilamentSettingCmd({
          amsId: slot.ams_id,
          slotId: slot.slot_id,
          trayType: sp.material,
          trayInfoIdx: sp.tray_info_idx || "GFL99",
          trayColorRgba: sp.rgba,
        }),
      );
      if (ok && sp.pa_k && sp.pa_k > 0) {
        dispatchAndroidMqttCommand(serial, buildBambuExtrusionCaliCmd(slot.ams_id, slot.slot_id, sp.pa_k));
      }
      addToast(ok ? `${t("lan.pushed_vrfid_ok")} ${slot.title}` : t("dash.mqtt_failed"), ok ? "success" : "error");
      return;
    }

    setBusy(true);
    try {
      await apiClient.request("/api/lan/ams/push-spool", {
        method: "POST",
        body: {
          ams_id: slot.ams_id,
          slot_id: slot.slot_id,
          spool_id: sp.id,
          push_pa_k: true,
        },
      });
      addToast(`${t("lan.pushed_vrfid_ok")} ${slot.title}`, "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleRfidToggle = async (patch: {
    tray_read_option?: boolean;
    startup_read_option?: boolean;
    calibrate_remain_flag?: boolean;
    rescan_slot_id?: number;
  }) => {
    if (transportMode === "android_standalone") {
      const ok = dispatchAndroidMqttCommand(
        serial,
        buildBambuAmsUserSettingCmd({
          amsId: 0,
          trayReadOption: patch.tray_read_option,
          startupReadOption: patch.startup_read_option,
          calibrateRemainFlag: patch.calibrate_remain_flag,
        }),
      );
      if (ok) {
        if (patch.tray_read_option !== undefined) setRfidInsert(patch.tray_read_option);
        if (patch.startup_read_option !== undefined) setRfidStartup(patch.startup_read_option);
        if (patch.calibrate_remain_flag !== undefined) setRemainCal(patch.calibrate_remain_flag);
        addToast(t("common.saved"), "success");
      }
      return;
    }

    setBusy(true);
    try {
      await apiClient.request("/api/lan/ams/rfid-settings", {
        method: "POST",
        body: { ams_id: 0, ...patch },
      });
      if (patch.tray_read_option !== undefined) setRfidInsert(patch.tray_read_option);
      if (patch.startup_read_option !== undefined) setRfidStartup(patch.startup_read_option);
      if (patch.calibrate_remain_flag !== undefined) setRemainCal(patch.calibrate_remain_flag);
      addToast(t("common.saved"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleAutoRefillToggle = async (nextVal: boolean) => {
    if (transportMode === "android_standalone") {
      const ok = dispatchAndroidMqttCommand(serial, buildBambuPrintOptionCmd(nextVal));
      if (ok) {
        setAutoRefill(nextVal);
        addToast(t("common.saved"), "success");
      }
      return;
    }
    setBusy(true);
    try {
      await apiClient.request("/api/lan/ams/print-options", {
        method: "POST",
        body: { auto_switch_filament: nextVal },
      });
      setAutoRefill(nextVal);
      addToast(t("common.saved"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleAmsAction = async (action: "load" | "unload" | "resume" | "reset", amsId = 0, slotId = 0) => {
    if (transportMode === "android_standalone") {
      let cmd = "";
      if (action === "unload") cmd = buildBambuUnloadFilamentCmd();
      else if (action === "load") {
        const tray = amsId === 255 ? 254 : amsId * 4 + slotId;
        cmd = buildBambuAmsChangeFilamentCmd(tray, 220);
      } else {
        cmd = buildBambuAmsControlCmd(action);
      }
      const ok = dispatchAndroidMqttCommand(serial, cmd);
      addToast(ok ? t("common.saved") : t("dash.mqtt_failed"), ok ? "success" : "error");
      return;
    }
    setBusy(true);
    try {
      await apiClient.request("/api/lan/ams/filament-action", {
        method: "POST",
        body: { action, ams_id: amsId, slot_id: slotId, target_temp_c: 220 },
      });
      addToast(t("common.saved"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleApplyBackupSpoof = async () => {
    const [pA, pS] = spoofPrimary.split(":").map(Number);
    const [bA, bS] = spoofBackup.split(":").map(Number);
    setBusy(true);
    try {
      await apiClient.request("/api/lan/ams/spoof-backup", {
        method: "POST",
        body: {
          primary_ams_id: pA || 0,
          primary_slot_id: pS || 0,
          backup_ams_id: bA || 0,
          backup_slot_id: bS ?? 1,
        },
      });
      addToast(t("common.saved"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleSetTemp = async (target: "nozzle" | "bed", tempC: number) => {
    if (transportMode === "android_standalone") {
      const g = target === "nozzle" ? `M104 S${tempC}\n` : `M140 S${tempC}\n`;
      const ok = dispatchAndroidMqttCommand(serial, buildBambuGcodeLineCmd(g));
      addToast(ok ? t("common.saved") : t("dash.mqtt_failed"), ok ? "success" : "error");
      return;
    }
    setBusy(true);
    try {
      await apiClient.request("/api/lan/control/temperature", {
        method: "POST",
        body: { target, temp_c: tempC },
      });
      addToast(`${target.toUpperCase()}: ${tempC}°C`, "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleSetFan = async (fan: "part" | "aux" | "chamber", pct: number) => {
    if (transportMode === "android_standalone") {
      const pIdx = fan === "part" ? 1 : fan === "aux" ? 2 : 3;
      const pwm = Math.round((pct / 100) * 255);
      const ok = dispatchAndroidMqttCommand(serial, buildBambuGcodeLineCmd(`M106 P${pIdx} S${pwm}\n`));
      addToast(ok ? `${fan.toUpperCase()}: ${pct}%` : t("dash.mqtt_failed"), ok ? "success" : "error");
      return;
    }
    setBusy(true);
    try {
      await apiClient.request("/api/lan/control/fan", {
        method: "POST",
        body: { fan, pct },
      });
      addToast(`${fan.toUpperCase()}: ${pct}%`, "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleJog = async (axis: string, stepMm = 10) => {
    if (transportMode === "android_standalone") {
      if (isPrinting) return;
      let g = "";
      if (axis === "HOME") g = "G28\n";
      else if (axis === "MOTORS_OFF") g = "M18\n";
      else if (axis === "E") {
        if ((live.nozzle_temp || 0) < 170) {
          addToast(t("work.cold"), "error");
          return;
        }
        g = `M83\nG1 E${stepMm} F300\n`;
      } else {
        g = `G91\nG1 ${axis}${stepMm} F2400\nG90\n`;
      }
      const ok = dispatchAndroidMqttCommand(serial, buildBambuGcodeLineCmd(g));
      addToast(ok ? `${axis} ${stepMm || ""}` : t("dash.mqtt_failed"), ok ? "success" : "error");
      return;
    }
    setBusy(true);
    try {
      await apiClient.request("/api/lan/control/jog", {
        method: "POST",
        body: { axis, step_mm: stepMm },
      });
      addToast(`${axis}`, "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleSendGcode = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!gcodeInput.trim()) return;
    if (transportMode === "android_standalone") {
      const ok = dispatchAndroidMqttCommand(serial, buildBambuGcodeLineCmd(gcodeInput.trim()));
      addToast(ok ? t("dash.mqtt_sent") : t("dash.mqtt_failed"), ok ? "success" : "error");
      return;
    }
    setBusy(true);
    try {
      await apiClient.request("/api/lan/control/gcode", {
        method: "POST",
        body: { gcode: gcodeInput.trim() },
      });
      addToast(t("dash.mqtt_sent"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleClearError = async () => {
    if (transportMode === "android_standalone") {
      const ok = dispatchAndroidMqttCommand(serial, buildBambuCleanPrintErrorCmd());
      addToast(ok ? t("common.saved") : t("dash.mqtt_failed"), ok ? "success" : "error");
      return;
    }
    setBusy(true);
    try {
      await apiClient.request("/api/lan/control/clear-error", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleSkipObject = async (objId: number) => {
    if (transportMode === "android_standalone") {
      const ok = dispatchAndroidMqttCommand(serial, buildBambuSkipObjectsCmd([objId]));
      addToast(ok ? `#${objId} ${t("lan.skipped_badge")}` : t("dash.mqtt_failed"), ok ? "success" : "error");
      return;
    }
    setBusy(true);
    try {
      await apiClient.request("/api/lan/skip-objects", {
        method: "POST",
        body: { object_ids: [objId] },
      });
      addToast(`#${objId} ${t("lan.skipped_badge")}`, "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleStartSdPrint = async (remotePath: string) => {
    setBusy(true);
    try {
      await apiClient.request("/api/lan/sdcard/print", {
        method: "POST",
        body: { remote_path: remotePath, plate_index: sdPlateNumber, expected_printer_id: prCfg?.id,
          expected_serial: prCfg?.serial_number, use_ams: slots.some((s) => !s.is_external) },
      });
      addToast(t("lan.sdcard_print"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteSdFile = async (remotePath: string) => {
    setBusy(true);
    try {
      const query = new URLSearchParams({ path: remotePath });
      if (prCfg?.id) query.set("expected_printer_id", String(prCfg.id));
      if (prCfg?.serial_number) query.set("expected_serial", prCfg.serial_number);
      await apiClient.request(`/api/lan/sdcard/files?${query}`, {
        method: "DELETE",
      });
      await loadSdFiles(sdDir);
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleUploadAndPrintSd = async (file: File) => {
    setUploadingSd(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("start_print", String(sdStart));
      fd.append("plate_index", sdPlate);
      if (prCfg?.id) fd.append("expected_printer_id", String(prCfg.id));
      if (prCfg?.serial_number) fd.append("expected_serial", prCfg.serial_number);
      fd.append("use_ams", String(slots.some((s) => !s.is_external)));
      const url = apiClient.resolveUrl("/api/lan/sdcard/upload-and-print");
      const headers: Record<string, string> = {};
      const tok = apiClient.isAndroidEnv() ? apiClient.getPairing().pairToken : apiClient.getDesktopRemoteToken();
      if (tok) headers.Authorization = `Bearer ${tok}`;
      const resp = await fetch(url, { method: "POST", headers, body: fd });
      if (!resp.ok) {
        const j = (await resp.json().catch(() => ({}))) as { detail?: string };
        throw new Error(j.detail || `HTTP ${resp.status}`);
      }
      addToast(sdStart ? t("lan.sdcard_upload_print") : t("lan.wizard_upload_only"), "success");
      if (sdDir === "/cache") await loadSdFiles("/cache");
      else setSdDir("/cache");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setUploadingSd(false);
    }
  };

  const sdBlocked = busy || uploadingSd || isPrinting || stateUpper === "PAUSE";
  const sdTitle = sdAction?.kind === "delete" ? t("lan.delete_sd") : sdStart
    ? t("gcode.confirm_plate") + " #" + sdPlate : t("lan.wizard_upload_only");
  const amsSlotsOnly = slots.filter((s) => !s.is_external);

  return (
    <section
      data-testid="lan-pro-panel"
      className={`rounded-2xl border transition-colors ${
        isUnlocked
          ? "bg-white dark:bg-cockpit-panel border-emerald-500/40 shadow-sm"
          : "bg-white dark:bg-cockpit-panel border-amber-500/40"
      }`}
    >
      {/* Header bar */}
      <div className="p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <div
            className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${
              isUnlocked
                ? "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30"
                : "bg-amber-500/15 text-amber-400 border border-amber-500/30"
            }`}
          >
            {isUnlocked ? <Zap className="w-5 h-5" /> : <ShieldAlert className="w-5 h-5" />}
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-bold text-sm">{t("lan.panel_title")}</h2>
              <span
                data-testid="lan-mode-tier-badge"
                className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wide ${
                  isUnlocked
                    ? "bg-emerald-500/20 text-emerald-400 border border-emerald-500/30"
                    : "bg-amber-500/20 text-amber-400 border border-amber-500/30"
                }`}
              >
                {isUnlocked ? t("lan.badge_unlocked") : t("lan.badge_locked")}
              </span>
              {serverLanMode?.ip_address && (
                <span className="text-[11px] font-mono text-slate-400">
                  {serverLanMode.ip_address}:{serverLanMode.mqtt_port || 8883}
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 dark:text-cockpit-muted mt-0.5">
              {isUnlocked ? t("lan.panel_subtitle_unlocked") : t("lan.panel_subtitle_locked")}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {isLockedHybrid && transportMode !== "android_standalone" && (
            <button
              type="button"
              data-testid="btn-lan-retest-unlock"
              disabled={busy}
              onClick={() => void handleRetestUnlock()}
              className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-400 border border-amber-500/30"
            >
              {t("lan.retest_unlock")}
            </button>
          )}
          <button
            type="button"
            data-testid="btn-lan-pro-toggle"
            onClick={() => setExpanded((v) => !v)}
            className="p-2 rounded-xl bg-slate-100 dark:bg-cockpit-card hover:bg-slate-200 dark:hover:bg-white/10"
          >
            {expanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {expanded && (
        <div className="px-4 pb-4 pt-1 border-t border-slate-200 dark:border-cockpit-border space-y-4">
          {/* Sub-tabs */}
          <div className="flex flex-wrap gap-1.5 pt-2">
            {(
              [
                ...(isUnlocked
                  ? [
                      { id: "ams" as LanProTab, key: "lan.tab_ams" as I18nKey, icon: Disc3 },
                      { id: "control" as LanProTab, key: "lan.tab_control" as I18nKey, icon: Cpu },
                      { id: "objects" as LanProTab, key: "lan.tab_objects" as I18nKey, icon: SkipForward },
                    ]
                  : []),
                ...(transportMode !== "android_standalone"
                  ? [{ id: "sdcard" as LanProTab, key: "lan.tab_sdcard" as I18nKey, icon: FolderOpen }]
                  : []),
              ] as const
            ).map((tab) => {
              const Icon = tab.icon;
              const active = (isLockedHybrid ? "sdcard" : subTab) === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  data-testid={`lan-tab-${tab.id}`}
                  onClick={() => setSubTab(tab.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold transition-colors ${
                    active
                      ? "bg-emerald-500 text-white"
                      : "bg-slate-100 dark:bg-cockpit-card text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-white/10"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {t(tab.key)}
                </button>
              );
            })}
          </div>

          {/* SUBTAB 1: AMS PRO & VIRTUAL RFID */}
          {isUnlocked && subTab === "ams" && (
            <div className="space-y-4" data-testid="lan-section-ams">
              {/* Per-slot Virtual RFID / Load / Re-scan grid */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
                {slots.map((slot) => (
                  <div
                    key={`lan-${slot.ams_id}:${slot.slot_id}`}
                    className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border space-y-2 text-xs"
                  >
                    <div className="flex items-center justify-between font-semibold">
                      <span className="font-mono">{slot.title}</span>
                      <span className="truncate max-w-[130px] text-slate-400">
                        {slot.spool ? `${slot.spool.material} ${slot.spool.color_name}` : t("dash.empty_slot")}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        data-testid={`btn-lan-vrfid-${slot.ams_id}-${slot.slot_id}`}
                        disabled={busy || !slot.spool}
                        onClick={() => void handlePushVirtualRfid(slot)}
                        className="flex-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-400 border border-emerald-500/30 font-semibold disabled:opacity-40"
                      >
                        ⚡ {t("lan.push_vrfid")}
                      </button>
                      <button
                        type="button"
                        disabled={busy || isPrinting}
                        onClick={() => void handleAmsAction("load", slot.ams_id, slot.slot_id)}
                        className="px-2 py-1.5 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 text-sky-400 font-semibold disabled:opacity-40"
                      >
                        {t("lan.load_slot")}
                      </button>
                      {!slot.is_external && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRfidToggle({ rescan_slot_id: slot.slot_id })}
                          title={t("lan.rescan_rfid")}
                          className="p-1.5 rounded-lg bg-slate-200 dark:bg-cockpit-panel hover:text-bambu-400"
                        >
                          <RefreshCw className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {/* AMS RFID Reader Hardware Switches & Unload/Reset */}
              <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-bold text-xs">{t("lan.rfid_reader_title")}</div>
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      data-testid="btn-lan-ams-unload"
                      disabled={busy || isPrinting}
                      onClick={() => void handleAmsAction("unload")}
                      className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-400 disabled:opacity-40"
                    >
                      {t("lan.unload_filament")}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleAmsAction("resume")}
                      className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-200 dark:bg-cockpit-panel"
                    >
                      {t("lan.ams_resume")}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleAmsAction("reset")}
                      className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-200 dark:bg-cockpit-panel"
                    >
                      {t("lan.ams_reset")}
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 text-xs">
                  <label className="flex items-center justify-between p-2.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border cursor-pointer">
                    <span>{t("lan.rfid_on_insert")}</span>
                    <input
                      type="checkbox"
                      data-testid="chk-lan-rfid-insert"
                      checked={rfidInsert}
                      onChange={(e) => void handleRfidToggle({ tray_read_option: e.target.checked })}
                      className="accent-emerald-500"
                    />
                  </label>
                  <label className="flex items-center justify-between p-2.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border cursor-pointer">
                    <span>{t("lan.rfid_on_startup")}</span>
                    <input
                      type="checkbox"
                      data-testid="chk-lan-rfid-startup"
                      checked={rfidStartup}
                      onChange={(e) => void handleRfidToggle({ startup_read_option: e.target.checked })}
                      className="accent-emerald-500"
                    />
                  </label>
                  <label className="flex items-center justify-between p-2.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border cursor-pointer">
                    <span>{t("lan.rfid_remain_cal")}</span>
                    <input
                      type="checkbox"
                      checked={remainCal}
                      onChange={(e) => void handleRfidToggle({ calibrate_remain_flag: e.target.checked })}
                      className="accent-emerald-500"
                    />
                  </label>
                  <label className="flex items-center justify-between p-2.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border cursor-pointer">
                    <span>{t("lan.auto_refill")}</span>
                    <input
                      type="checkbox"
                      data-testid="chk-lan-auto-refill"
                      checked={autoRefill}
                      onChange={(e) => void handleAutoRefillToggle(e.target.checked)}
                      className="accent-emerald-500"
                    />
                  </label>
                </div>
              </div>

              {/* Cross-Color Auto-Refill Spoof */}
              {amsSlotsOnly.length >= 2 && transportMode !== "android_standalone" && (
                <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border space-y-2.5 text-xs">
                  <div className="font-bold">{t("lan.spoof_title")}</div>
                  <p className="text-[11px] text-slate-400">{t("lan.spoof_desc")}</p>
                  <div className="flex flex-wrap items-end gap-2">
                    <label className="space-y-1">
                      <span className="text-[11px] text-slate-400">{t("lan.spoof_primary")}</span>
                      <select
                        value={spoofPrimary}
                        onChange={(e) => setSpoofPrimary(e.target.value)}
                        className="block px-3 py-1.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-300 dark:border-cockpit-border"
                      >
                        {amsSlotsOnly.map((s) => (
                          <option key={`p-${s.ams_id}:${s.slot_id}`} value={`${s.ams_id}:${s.slot_id}`}>
                            {s.title} {s.spool ? `(${s.spool.color_name})` : ""}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="space-y-1">
                      <span className="text-[11px] text-slate-400">{t("lan.spoof_backup")}</span>
                      <select
                        value={spoofBackup}
                        onChange={(e) => setSpoofBackup(e.target.value)}
                        className="block px-3 py-1.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-300 dark:border-cockpit-border"
                      >
                        {amsSlotsOnly.map((s) => (
                          <option key={`b-${s.ams_id}:${s.slot_id}`} value={`${s.ams_id}:${s.slot_id}`}>
                            {s.title} {s.spool ? `(${s.spool.color_name})` : ""}
                          </option>
                        ))}
                      </select>
                    </label>
                    <button
                      type="button"
                      data-testid="btn-lan-spoof-apply"
                      disabled={busy || spoofPrimary === spoofBackup}
                      onClick={() => void handleApplyBackupSpoof()}
                      className="px-3.5 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 text-white font-semibold disabled:opacity-40"
                    >
                      {t("lan.spoof_apply")}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* SUBTAB 2: HARDWARE, FANS, JOG & G-CODE CONSOLE */}
          {isUnlocked && subTab === "control" && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 text-xs" data-testid="lan-section-control">
              {/* Temperatures & Quick Preheats */}
              <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border space-y-2.5">
                <div className="font-bold flex items-center gap-1.5">
                  <Flame className="w-3.5 h-3.5 text-orange-400" />
                  {t("lan.temp_title")}
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div className="flex gap-1.5">
                    <input
                      type="number"
                      min={0}
                      max={300}
                      data-testid="input-lan-nozzle-temp"
                      value={nozzleInput}
                      onChange={(e) => setNozzleInput(e.target.value)}
                      placeholder={t("dash.nozzle") + " °C"}
                      className="w-full px-2.5 py-1.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-300 dark:border-cockpit-border font-mono"
                    />
                    <button
                      type="button"
                      data-testid="btn-lan-set-nozzle"
                      disabled={busy}
                      onClick={() => void handleSetTemp("nozzle", Number(nozzleInput || 0))}
                      className="px-2.5 py-1.5 rounded-lg bg-orange-500/20 text-orange-400 font-semibold"
                    >
                      {t("lan.temp_set")}
                    </button>
                  </div>
                  <div className="flex gap-1.5">
                    <input
                      type="number"
                      min={0}
                      max={120}
                      data-testid="input-lan-bed-temp"
                      value={bedInput}
                      onChange={(e) => setBedInput(e.target.value)}
                      placeholder={t("dash.bed") + " °C"}
                      className="w-full px-2.5 py-1.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-300 dark:border-cockpit-border font-mono"
                    />
                    <button
                      type="button"
                      data-testid="btn-lan-set-bed"
                      disabled={busy}
                      onClick={() => void handleSetTemp("bed", Number(bedInput || 0))}
                      className="px-2.5 py-1.5 rounded-lg bg-sky-500/20 text-sky-400 font-semibold"
                    >
                      {t("lan.temp_set")}
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      void handleSetTemp("nozzle", 215);
                      void handleSetTemp("bed", 60);
                    }}
                    className="px-2.5 py-1 rounded-lg bg-emerald-500/15 text-emerald-400 font-semibold"
                  >
                    {t("lan.preheat_pla")}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      void handleSetTemp("nozzle", 240);
                      void handleSetTemp("bed", 75);
                    }}
                    className="px-2.5 py-1 rounded-lg bg-sky-500/15 text-sky-400 font-semibold"
                  >
                    {t("lan.preheat_petg")}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      void handleSetTemp("nozzle", 0);
                      void handleSetTemp("bed", 0);
                    }}
                    className="px-2.5 py-1 rounded-lg bg-slate-200 dark:bg-cockpit-panel font-semibold"
                  >
                    {t("lan.heaters_off")}
                  </button>
                </div>
              </div>

              {/* 3-Channel Cooling Fans */}
              <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border space-y-2.5">
                <div className="font-bold flex items-center gap-1.5">
                  <Wind className="w-3.5 h-3.5 text-sky-400" />
                  {t("lan.fans_title")}
                </div>
                {(
                  [
                    { id: "part" as const, label: t("lan.fan_part") },
                    { id: "aux" as const, label: t("lan.fan_aux") },
                    { id: "chamber" as const, label: t("lan.fan_chamber") },
                  ] as const
                ).map((f) => (
                  <div key={f.id} className="flex items-center justify-between gap-2">
                    <span className="font-medium">{f.label}</span>
                    <div className="flex gap-1">
                      {[0, 25, 50, 75, 100].map((pct) => (
                        <button
                          key={pct}
                          type="button"
                          data-testid={`btn-lan-fan-${f.id}-${pct}`}
                          disabled={busy}
                          onClick={() => void handleSetFan(f.id, pct)}
                          className="px-2 py-1 rounded bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border hover:border-sky-400 font-mono"
                        >
                          {pct}%
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </div>

              {/* Safe XYZ Jog & Heated Extruder */}
              <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border space-y-2.5">
                <div className="font-bold flex items-center gap-1.5">
                  <Move className="w-3.5 h-3.5 text-violet-400" />
                  {t("lan.jog_title")}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    data-testid="btn-lan-home"
                    disabled={busy || isPrinting}
                    onClick={() => void handleJog("HOME")}
                    className="px-2.5 py-1.5 rounded-lg bg-violet-500/15 text-violet-400 font-semibold disabled:opacity-40"
                  >
                    {t("lan.home_all")}
                  </button>
                  {(
                    [
                      ["X", -10],
                      ["X", 10],
                      ["Y", -10],
                      ["Y", 10],
                      ["Z", -5],
                      ["Z", 10],
                    ] as const
                  ).map(([ax, stp]) => (
                    <button
                      key={`${ax}${stp}`}
                      type="button"
                      disabled={busy || isPrinting}
                      onClick={() => void handleJog(ax, stp)}
                      className="px-2.5 py-1.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border font-mono disabled:opacity-40"
                    >
                      {ax}
                      {stp > 0 ? `+${stp}` : stp}
                    </button>
                  ))}
                  <button
                    type="button"
                    disabled={busy || isPrinting}
                    onClick={() => void handleJog("MOTORS_OFF")}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-200 dark:bg-cockpit-panel font-semibold disabled:opacity-40"
                  >
                    {t("lan.motors_off")}
                  </button>
                </div>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  <button
                    type="button"
                    disabled={busy || isPrinting}
                    onClick={() => void handleJog("E", 10)}
                    className="px-3 py-1.5 rounded-lg bg-emerald-500/15 text-emerald-400 font-semibold disabled:opacity-40"
                  >
                    {t("lan.extrude")}
                  </button>
                  <button
                    type="button"
                    disabled={busy || isPrinting}
                    onClick={() => void handleJog("E", -10)}
                    className="px-3 py-1.5 rounded-lg bg-amber-500/15 text-amber-400 font-semibold disabled:opacity-40"
                  >
                    {t("lan.retract")}
                  </button>
                </div>
              </div>

              {/* Direct G-code Console & Clear Error */}
              <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border space-y-2.5">
                <div className="flex items-center justify-between">
                  <div className="font-bold flex items-center gap-1.5">
                    <Terminal className="w-3.5 h-3.5 text-emerald-400" />
                    {t("lan.gcode_title")}
                  </div>
                  <button
                    type="button"
                    data-testid="btn-lan-clear-error"
                    disabled={busy}
                    onClick={() => void handleClearError()}
                    className="px-2.5 py-1 rounded-lg bg-red-500/15 text-red-400 font-semibold"
                  >
                    {t("lan.clear_error")}
                  </button>
                </div>
                <form onSubmit={(e) => void handleSendGcode(e)} className="flex gap-2">
                  <input
                    data-testid="input-lan-gcode"
                    value={gcodeInput}
                    onChange={(e) => setGcodeInput(e.target.value)}
                    placeholder="M106 P1 S255"
                    className="flex-1 px-3 py-1.5 rounded-lg bg-white dark:bg-cockpit-panel border border-slate-300 dark:border-cockpit-border font-mono"
                  />
                  <button
                    type="submit"
                    data-testid="btn-lan-send-gcode"
                    disabled={busy || !gcodeInput.trim()}
                    className="px-3.5 py-1.5 rounded-lg bg-emerald-500 text-white font-semibold disabled:opacity-40"
                  >
                    {t("lan.gcode_send")}
                  </button>
                </form>
              </div>
            </div>
          )}

          {/* SUBTAB 3: MID-PRINT SKIP OBJECTS */}
          {isUnlocked && subTab === "objects" && (
            <div className="space-y-3 text-xs" data-testid="lan-section-objects">
              <div className="font-bold">{t("lan.objects_title")}</div>
              {plateObjects.length > 0 ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {plateObjects.map((obj) => (
                    <div
                      key={obj.id}
                      data-testid={`lan-object-${obj.id}`}
                      className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <div className="font-semibold truncate">{obj.name}</div>
                        <div className="font-mono text-[11px] text-slate-400">
                          ID #{obj.id} • {obj.grams.toFixed(1)} g
                          {obj.saved_grams ? ` (-${obj.saved_grams.toFixed(1)} g)` : ""}
                        </div>
                      </div>
                      {obj.skipped ? (
                        <span className="px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-400 font-bold">
                          {t("lan.skipped_badge")}
                        </span>
                      ) : (
                        <button
                          type="button"
                          data-testid={`btn-skip-object-${obj.id}`}
                          disabled={busy || !isPrinting}
                          onClick={() => void handleSkipObject(obj.id)}
                          className="px-2.5 py-1 rounded-lg bg-red-500/15 hover:bg-red-500/25 text-red-400 font-semibold disabled:opacity-40"
                        >
                          {t("lan.skip_btn")}
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="p-4 rounded-xl bg-slate-50 dark:bg-cockpit-card text-slate-400 text-center">
                  {t("lan.objects_empty")}
                </div>
              )}
            </div>
          )}

          {/* SUBTAB 4: FTPS SD CARD BROWSER & DIRECT LAN PRINT */}
          {(isLockedHybrid || subTab === "sdcard") && transportMode !== "android_standalone" && (
            <div className="space-y-3 text-xs" data-testid="lan-section-sdcard">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-bold">{t("lan.sdcard_title")}</span>
                  {(["/cache", "/", "/model"] as const).map((dir) => (
                    <button
                      key={dir}
                      type="button"
                      onClick={() => setSdDir(dir)}
                      className={`px-2.5 py-1 rounded-lg font-mono ${
                        sdDir === dir
                          ? "bg-bambu-500 text-white"
                          : "bg-slate-100 dark:bg-cockpit-card text-slate-400"
                      }`}
                    >
                      {dir}
                    </button>
                  ))}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-600 text-white font-semibold cursor-pointer">
                    <Upload className="w-3.5 h-3.5" />
                    <span>{uploadingSd ? "..." : t("lan.choose_sd_file")}</span>
                    <input
                      type="file"
                      accept=".3mf,.gcode" disabled={sdBlocked} data-testid="sd-upload-file"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) { setSdPlate("1"); setSdAction({ kind: "upload", file: f, path: f.name }); }
                        e.currentTarget.value = "";
                      }}
                    />
                  </label>
                  <button
                    type="button"
                    data-testid="btn-lan-sdcard-refresh"
                    disabled={sdLoading}
                    onClick={() => void loadSdFiles(sdDir)}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-100 dark:bg-cockpit-card"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${sdLoading ? "animate-spin" : ""}`} />
                    {t("lan.sdcard_refresh")}
                  </button>
                </div>
              </div>

              <Modal open={!!sdAction} onClose={() => setSdAction(null)} title={sdTitle}>
                <p className="text-sm font-bold">{prCfg?.name} · {prCfg?.model}</p>
                <p className="mt-1 mb-4 text-sm break-all font-mono">{sdAction?.path}</p>
                {sdStart && <label className="flex items-center justify-between gap-2 text-sm">
                  {t("gcode.plate_number")} (1–32)
                  <input type="number" min="1" max="32" step="1" value={sdPlate}
                    data-testid="sd-plate" onChange={e => setSdPlate(e.target.value)}
                    className="px-3 py-2 w-24 rounded-lg bg-slate-100 dark:bg-cockpit-card" />
                </label>}
                <div className="mt-5 flex flex-wrap justify-end gap-3">
                  <button type="button" data-testid="btn-sd-cancel" onClick={() => setSdAction(null)}
                    className="p-2 rounded-lg">{t("common.cancel")}</button>
                  <button type="button" data-testid="btn-sd-confirm"
                    disabled={sdBlocked || (sdStart && badPlate) || !prCfg?.id}
                    className={`px-4 py-2 rounded-lg text-white disabled:opacity-40 ${sdAction?.kind === "delete" ? "bg-red-600" : "bg-emerald-600"}`}
                    onClick={() => {
                      if (!sdAction) return;
                      if (sdAction.kind === "delete") void handleDeleteSdFile(sdAction.path);
                      else if (sdAction.kind === "print") void handleStartSdPrint(sdAction.path);
                      else if (sdAction.file) void handleUploadAndPrintSd(sdAction.file);
                      setSdAction(null);
                    }}>
                    {sdAction?.kind === "delete" ? t("spools.delete") : t("common.confirm")}
                  </button>
                </div>
              </Modal>

              {sdFiles.length > 0 ? (
                <div className="space-y-1.5 max-h-60 overflow-y-auto">
                  {sdFiles.map((f) => (
                    <div
                      key={f.path}
                      data-testid="lan-sdcard-file-row"
                      className="p-2.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <div className="font-mono font-semibold truncate">{f.name}</div>
                        <div className="text-[10px] font-mono text-slate-400">
                          {(f.size_bytes / 1024).toFixed(1)} KB {f.modified_hint ? `• ${f.modified_hint}` : ""}
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {isUnlocked && /\.3mf$/i.test(f.name) && (
                          <button
                            type="button"
                            data-testid={`btn-sdcard-print-${f.name}`}
                            disabled={sdBlocked}
                            onClick={() => { setSdPlate("1"); setSdAction({ kind: "print", path: f.path }); }}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-400 font-semibold disabled:opacity-40"
                          >
                            <Play className="w-3 h-3" />
                            {t("lan.sdcard_print")}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={sdBlocked} aria-label={t("lan.delete_sd")}
                          onClick={() => setSdAction({ kind: "delete", path: f.path })}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="p-4 rounded-xl bg-slate-50 dark:bg-cockpit-card text-slate-400 text-center">
                  {t("lan.sdcard_empty")}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
};
