import { coolingAfterLayers, coolingReadings, displayedStock, REPORT_STALE_MS } from "../standalone/cooling";
import { PlatePlan } from "../components/PlatePlan";
import { BayEstimate } from "../components/BayEstimate";
import { MountPicker } from "../components/MountPicker";
import { ReportAge } from "../components/ReportAge";
import { slotIssue, slotReading } from "../standalone/slotCheck";
import React, { useState } from "react";
import {
  Flame,
  Gauge,
  SlidersHorizontal,
  Thermometer,
  Layers,
  Clock,
  Wind,
  Sparkles,
  Lightbulb,
  Pause,
  Play,
  Square,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Disc3,
  Plus,
  X,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient, enqueuePendingOp } from "../platform/transport";
import { getNativeBridge } from "../platform/androidBridge";
import {
  buildBambuChamberLightCmd,
  buildBambuCoolBedCmd,
  buildBambuPrintActionCmd,
  buildBambuSpeedCmd,
  dispatchAndroidMqttCommand,
} from "../standalone/mqttCommands";
import { Reel } from "../components/Reel";
import { Modal } from "../components/Modal";
import { ColorTimelineBar } from "../components/ColorTimelineBar";
import { LanProPanel } from "../components/lan/LanProPanel";
import type { SlotView, Spool } from "../types/domain";

function formatEta(minutes: number): string {
  const m = Math.max(0, Math.round(minutes || 0));
  if (m === 0) return "—";
  const h = Math.floor(m / 60);
  const rem = m % 60;
  return h > 0 ? `${h}h ${rem}m` : `${rem} min`;
}

function swatchHex(rgba?: string | null): string {
  const clean = String(rgba || "").replace(/^#/, "");
  if (clean.length >= 6) return `#${clean.slice(0, 6)}`;
  return "#64748b";
}

export const DashboardScreen: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const lang = useAppStore((s) => s.settings.language);
  const bedCoolSetting = useAppStore((s) => s.settings.bed_cooled_temp_c);
  const dashboard = useAppStore((s) => s.dashboard);
  const live = useAppStore((s) => s.live);
  const slots = useAppStore((s) => s.slots);
  const lite = dashboard?.printer_config?.ams_type === "ams_lite";
  const [moreControls, setMoreControls] = useState(false);
  const [savingSlot, setSavingSlot] = useState(false);
  const setTab = useAppStore((s) => s.setTab);
  const refreshAll = useAppStore((s) => s.refreshAll);
  const autoSyncAmsSlots = useAppStore((s) => s.autoSyncAmsSlots);
  const applyLocalSlotAssign = useAppStore((s) => s.applyLocalSlotAssign);
  const addToast = useAppStore((s) => s.addToast);
  const transportMode = useAppStore((s) => s.transportMode);
  const unpaired = useAppStore(s => !s.pairing.pcBaseUrl && !s.pairing.tailscaleUrl);

  const [assignModalSlot, setAssignModalSlot] = useState<SlotView | null>(null);
  const [assignManualLock, setAssignManualLock] = useState(false);
  const [assignDryerFeed, setAssignDryerFeed] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const serverLanMode = live.lan_mode ?? dashboard?.lan_mode ?? null;
  const prCfg = dashboard?.printer_config;
  const canLanWrite = transportMode === "android_standalone"
    ? Boolean(prCfg?.ip_address && prCfg?.access_code && live.online && live.lan_connected)
    : serverLanMode?.tier === "lan_unlocked";

  const stateUpper = String(live.gcode_state || "IDLE").toUpperCase();
  const isPrinting = stateUpper === "RUNNING" || stateUpper === "PREPARE" || stateUpper === "PRINTING";
  const isPaused = stateUpper === "PAUSE" || stateUpper === "PAUSED";
  const isActiveJob = isPrinting || isPaused || ["SLICING", "RESUME"].includes(stateUpper);
  const activeSpool = live.active_print_filament ?? null;
  const activeBay = activeSpool?.active_ams_id === 0 ? live.slot_forecasts?.rows.find(r =>
    r.slot_id === activeSpool.active_slot_id && r.spool_id === activeSpool.spool_id) : undefined;
  const fitted = Number(live.printer_info?.stable_nozzle_diameter);
  const sliced = live.slot_forecasts?.nozzle_mm;
  const diameterMismatch = !!(sliced && fitted && fitted !== sliced);
  const plateGrams = Number(activeSpool?.plate_grams || 0);
  const rawGrams = Number(activeSpool?.raw_estimated_total_g || 0);
  const plannedGrams = Number(activeSpool?.estimated_total_g || 0);
  const planSource = activeBay?.source ?? activeSpool?.plan_source;
  const stats = dashboard?.stats;

  const runPrinterPost = async (path: string, body?: Record<string, unknown>, label?: string) => {
    const nb = getNativeBridge();
    const clearNative = () => {
      if (!nb || typeof nb.clearFinishedPrintState !== "function") return;
      try {
        nb.clearFinishedPrintState();
      } catch {
        // ignore bridge error
      }
    };

    if (transportMode === "android_standalone") {
      const serial = String(dashboard?.printer_config?.serial_number || "").trim();
      if (path === "/api/printer/clear-plate") {
        if (isActiveJob) return;
        try {
          if (serial) enqueuePendingOp("clear_plate", {
            printer_serial: serial, print_data: { title: live.subtask_name }, notes: body?.washed_pei ? "washed" : "",
          });
        } catch { addToast(t("set.storage_error"), "error"); return; }
        clearNative();
        useAppStore.setState((s) => ({
          live: { ...s.live, plate_needs_clearing: false },
        }));
        addToast(label || t("common.saved"), "success");
        return;
      }
      if (path === "/api/printer/cool-bed-now") {
        if (isActiveJob) {
          addToast(t("dash.cool_bed_printing_guard"), "info");
          return;
        }
        const arm = body?.arm !== false;
        const targetC = Math.max(20, Math.min(65, Number(body?.target_c ?? bedCoolSetting ?? 35)));
        const startC = Math.max(Number(live.bed_cooldown_start_temp || 0), Number(live.bed_temp || 0), targetC + 5);
        const ok = dispatchAndroidMqttCommand(serial, buildBambuCoolBedCmd(arm));
        if (ok) {
          useAppStore.setState((s) => ({
            settings: { ...s.settings, bed_cooled_temp_c: targetC },
            live: {
              ...s.live,
              active_cool_fan_on: arm,
              active_bed_cooling: arm,
              bed_cooldown_armed: arm,
              bed_cooldown_waiting: arm,
              bed_cooldown_watch: arm,
              bed_cooldown_target: targetC,
              bed_cooldown_start_temp: arm ? Math.round(startC * 10) / 10 : 0,
            },
          }));
          useAppStore.getState().persistSnapshot();
          if (nb && typeof nb.syncBedCooldown === "function") {
            try { nb.syncBedCooldown(arm, targetC, startC); } catch { /* ignore */ }
          }
          addToast(`${label || t("dash.cool_bed")} (${t("dash.mqtt_sent")})`, "success");
        } else {
          addToast(t("dash.mqtt_failed"), "error");
        }
        return;
      }
      if (path === "/api/printer/action") {
        const act = String(body?.action || "").toLowerCase();
        if (act === "pause" || act === "resume" || act === "stop") {
          const ok = dispatchAndroidMqttCommand(serial, buildBambuPrintActionCmd(act));
          addToast(ok ? `${label || act} (${t("dash.mqtt_sent")})` : t("dash.mqtt_failed"), ok ? "success" : "error");
          return;
        }
      }
      if (path === "/api/printer/light") {
        const on = Boolean(body?.on);
        const ok = dispatchAndroidMqttCommand(serial, buildBambuChamberLightCmd(on));
        if (ok) {
          useAppStore.setState((s) => ({ live: { ...s.live, chamber_light: on, light_on: on } }));
          addToast(`${label || t("dash.light")} (${t("dash.mqtt_sent")})`, "success");
        } else {
          addToast(t("dash.mqtt_failed"), "error");
        }
        return;
      }
      if (path === "/api/printer/speed") {
        const lvl = Number(body?.level || 2);
        if (lvl === 1 || lvl === 2 || lvl === 3 || lvl === 4) {
          const ok = dispatchAndroidMqttCommand(serial, buildBambuSpeedCmd(lvl));
          if (ok) {
            useAppStore.setState((s) => ({ live: { ...s.live, speed_level: lvl } }));
            addToast(`${label || t("dash.speed")} (${t("dash.mqtt_sent")})`, "success");
          } else {
            addToast(t("dash.mqtt_failed"), "error");
          }
          return;
        }
      }
      if (path === "/api/printer/bed-cooldown-watch") {
        const arm = Boolean(body?.arm);
        const targetC = Math.max(20, Math.min(65, Number(body?.target_c ?? live.bed_cooldown_target ?? bedCoolSetting ?? 35)));
        const bedCur = Number(live.bed_temp || 0);
        const startC = Math.max(Number(live.bed_cooldown_start_temp || 0), bedCur, targetC + 5);
        const coolPctNow = bedCur > 0 && bedCur <= targetC
          ? 100
          : Math.max(0, Math.min(99, Math.round(((startC - bedCur) / Math.max(5, startC - targetC)) * 100)));
        useAppStore.setState((s) => ({
          settings: { ...s.settings, bed_cooled_temp_c: targetC },
          live: {
            ...s.live,
            bed_cooldown_armed: arm,
            bed_cooldown_watch: arm,
            bed_cooldown_waiting: arm,
            bed_cooldown_target: targetC,
            bed_cooldown_start_temp: Math.round(startC * 10) / 10,
            bed_cooldown_progress_pct: coolPctNow,
          },
        }));
        useAppStore.getState().persistSnapshot();
        if (nb && typeof nb.syncBedCooldown === "function") {
          try { nb.syncBedCooldown(arm, targetC, startC); } catch { /* ignore */ }
        }
        addToast(arm ? `${t("dash.cooldown_armed")} (${Math.round(targetC)}°C)` : t("dash.cooldown_watch"), "success");
        return;
      }
      addToast(t("gcode.offline_title"), "info");
      return;
    }

    setBusyAction(path);
    try {
      const resp = await apiClient.request<{ armed?: boolean; target_c?: number; start_c?: number }>(path, {
        method: "POST",
        body: body || {},
      });
      if (path === "/api/printer/clear-plate") clearNative();
      if (
        (path === "/api/printer/bed-cooldown-watch" || path === "/api/printer/cool-bed-now") &&
        nb &&
        typeof nb.syncBedCooldown === "function"
      ) {
        try {
          const effTarget = Number(resp?.target_c ?? body?.target_c ?? live.bed_cooldown_target ?? bedCoolSetting ?? 35);
          const effStart = Number(resp?.start_c ?? live.bed_cooldown_start_temp ?? live.bed_temp ?? effTarget + 5);
          nb.syncBedCooldown(Boolean(resp?.armed ?? body?.arm), effTarget, effStart);
        } catch {
          // ignore bridge error
        }
      }
      addToast(label || t("common.saved"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBusyAction(null);
    }
  };

  const handleAutoSyncAms = async () => {
    setBusyAction("/api/ams/sync-now");
    try {
      await autoSyncAmsSlots(!lite);
    } finally {
      setBusyAction(null);
    }
  };

  React.useEffect(() => {
    setAssignModalSlot(null);
    setAssignManualLock(false);
    setAssignDryerFeed(false);
  }, [dashboard?.printer_config?.id, dashboard?.printer_config?.serial_number]);

  const handleAssignSpool = async (slot: SlotView, spool: Spool | null,
    link?: {link_tag:string;link_uuid:string}, draft?: Omit<Spool,"id">) => {
    if (savingSlot) return;
    setSavingSlot(true);
    try {
      const effDryerFeed = !slot.is_external && spool ? assignDryerFeed : undefined;
      const effManualLock = effDryerFeed ? true : assignManualLock;
      const effLink = effDryerFeed ? undefined : link;
      let lanHardwareOverride = false;
      let lanRfidRestored = false;
      if (draft) spool = transportMode === "android_standalone" ? useAppStore.getState().applyLocalSpoolCreate(draft)
        : await apiClient.request<Spool>("/api/spools", {method:"POST",body:draft});
      if (transportMode === "android_standalone") {
        const res = applyLocalSlotAssign(
          slot.ams_id,
          slot.slot_id,
          spool?.id ?? null,
          !!spool && effManualLock,
          effLink,
          effDryerFeed,
        );
        lanHardwareOverride = Boolean(res?.lanHardwareOverride);
        lanRfidRestored = Boolean(res?.lanRfidRestored);
      } else {
        const res = await apiClient.request<{
          ok?: boolean;
          lan_hardware_override?: boolean;
          lan_rfid_restored?: boolean;
        }>(spool ? "/api/slots/assign" : "/api/slots/unassign", {
          method: "POST",
          body: {
            ams_id: slot.ams_id, slot_id: slot.slot_id, printer_id: dashboard?.printer_config?.id || undefined,
            ...(spool && {
              ...effLink,
              spool_id: spool.id,
              manual_lock: effManualLock,
              ...(effDryerFeed !== undefined ? { dryer_feed: effDryerFeed } : {}),
              expected_owner_id: spool.other_mount?.printer_id ?? 0,
            }),
          },
        });
        lanHardwareOverride = Boolean(res?.lan_hardware_override);
        lanRfidRestored = Boolean(res?.lan_rfid_restored);
        await refreshAll(true);
      }
      setAssignModalSlot(null);
      setAssignManualLock(false);
      setAssignDryerFeed(false);
      addToast(
        lanHardwareOverride
          ? t("dash.dryer_bypass_lan_applied")
          : lanRfidRestored
            ? t("dash.dryer_bypass_lan_restored")
            : t("common.saved"),
        "success",
      );
    } catch (err) {
      if ((err as {status?: number}).status === 412) {
        addToast(t("mount.moved"), "error");
        await refreshAll(true);
      } else addToast(t(transportMode === "android_standalone" ? "set.storage_error" : "common.error"), "error");
    } finally { setSavingSlot(false); }
  };

  const risk = activeSpool?.risk_level || activeSpool?.runout_risk || "unknown";
  const loaded = slots.find(sl => sl.spool && (sl.spool.id === activeSpool?.spool_id ||
    (sl.ams_id === activeSpool?.active_ams_id && sl.slot_id === activeSpool?.active_slot_id)));
  const cooling = coolingAfterLayers(live);
  const {grams: stock, forecast} = displayedStock(activeSpool, cooling);
  const hasReel = !!(activeSpool?.spool_name || activeSpool?.spool_label);
  const offlineEnd = !live.online && (stateUpper === "FINISH" || stateUpper === "FAILED");
  const unconfirmed = !live.online && isActiveJob;
  const lastCooling = unconfirmed && coolingReadings(live);
  const lastReport = unconfirmed ? live.last_report_ms : null;
  const [, refreshAge] = useState(0);
  React.useEffect(() => {
    if (!lastReport) return;
    const wait = lastReport + REPORT_STALE_MS - Date.now();
    if (wait <= 0 || wait > REPORT_STALE_MS) return;
    const timer = setTimeout(() => refreshAge(n => n + 1), wait + 50);
    return () => clearTimeout(timer);
  }, [lastReport]);
  const pendingEnd = lastCooling || (!!lastReport && Date.now() - lastReport >= REPORT_STALE_MS);
  const compact = isActiveJob && !cooling;
  const hasEstimate = activeSpool?.has_usage_estimate || plannedGrams > 0;
  const after = activeSpool?.after_print_g ?? activeSpool?.spool_after_g;
  const before = activeSpool?.before_print_g ?? activeSpool?.spool_before_g ?? activeSpool?.remaining_now_g;
  const hasBalance = hasReel && hasEstimate && !activeSpool?.material_mismatch && after != null && Number.isFinite(after);
  const shortfall = risk === "shortage" ? activeSpool?.shortfall_g : null;
  const tray = activeSpool?.active_slot_label || activeSpool?.slot_label;
  const speeds = [
    { lvl: 1, label: t("dash.speed_silent") },
    { lvl: 2, label: t("dash.speed_standard") },
    { lvl: 3, label: t("dash.speed_sport") },
    { lvl: 4, label: t("dash.speed_ludicrous") },
  ];
  const speed = speeds.find(option => option.lvl === live.speed_level);
  const effectiveCoolTarget = Math.max(
    20,
    Math.min(65, Math.round(Number(live.bed_cooldown_target ?? bedCoolSetting ?? 35))),
  );
  const [coolTargetInput, setCoolTargetInput] = useState<string>(String(effectiveCoolTarget));
  React.useEffect(() => {
    setCoolTargetInput(String(effectiveCoolTarget));
  }, [effectiveCoolTarget]);

  const cooldownArmed = Boolean(
    live.bed_cooldown_waiting ?? live.bed_cooldown_watch ?? live.bed_cooldown_armed,
  );
  const bedNow = Number(live.bed_temp || 0);
  const coolStart = Math.max(Number(live.bed_cooldown_start_temp || 0), bedNow, effectiveCoolTarget + 5);
  const bedCooled = bedNow > 0 && bedNow <= effectiveCoolTarget;
  const coolPct = bedCooled
    ? 100
    : typeof live.bed_cooldown_progress_pct === "number" && live.bed_cooldown_progress_pct > 0
      ? Math.min(99, Math.round(live.bed_cooldown_progress_pct))
      : Math.max(0, Math.min(99, Math.round(((coolStart - bedNow) / Math.max(5, coolStart - effectiveCoolTarget)) * 100)));
  const showCooldownBar =
    live.online &&
    bedNow > 0 &&
    (cooling ||
      (!isActiveJob &&
        (cooldownArmed ||
          Boolean(live.active_bed_cooling || live.active_cool_fan_on) ||
          stateUpper === "FINISH" ||
          bedNow > effectiveCoolTarget + 1)));

  const applyCooldownTarget = (rawTarget: number, armOverride?: boolean) => {
    const clamped = Math.max(20, Math.min(65, Math.round(rawTarget)));
    setCoolTargetInput(String(clamped));
    const shouldArm = armOverride !== undefined ? armOverride : true;
    void runPrinterPost(
      "/api/printer/bed-cooldown-watch",
      { arm: shouldArm, target_c: clamped, persist_default: true },
      `${t("dash.cooldown_bar_title")}: ${clamped}°C`,
    );
  };

  const progress = stateUpper === "FINISH" ? 100 : Math.max(0, Math.min(100, Math.round(live.progress_pct || 0)));
  const status = live.awaiting_report ? t("link.wait") : !live.online ? t("status.offline") :
    stateUpper === "FINISH" ? t("notif.print_finished_title") : stateUpper === "FAILED" ? t("notif.print_failed_title") :
    cooling ? t("status.cooling") : isPrinting
    ? t("status.printing") : isPaused ? t("status.paused") : t("status.idle");

  return (
    <div className="space-y-5" data-testid="screen-dashboard">
      {/* Onboarding empty state when no printer configured */}
      {dashboard && !dashboard.has_configured_printer && (
        <div className="rounded-2xl p-6 bg-white dark:bg-cockpit-panel border border-bambu-500/30 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-lg font-bold">{t("dash.no_printer")}</h2>
            <p className="text-sm text-slate-500 dark:text-cockpit-muted mt-1">{t("dash.no_printer_hint")}</p>
          </div>
          <button
            type="button"
            onClick={() => setTab("settings")}
            className="px-4 py-2.5 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-sm font-semibold transition-colors shrink-0"
          >
            {t("dash.go_settings")}
          </button>
        </div>
      )}

      {(offlineEnd || pendingEnd) ? (
        <section className="monitor" data-testid="print-monitor">
          <div className="job-head flex-wrap">
            <div className="job-state offline"><span/>{t("status.offline")}</div>
            {live.last_report_ms ? <ReportAge stamp={live.last_report_ms}/> : null}
          </div>
          <div className="job-name"><h2>{live.subtask_name || dashboard?.printer_config?.name}</h2></div>
          <div role="status" data-testid="offline-result" className="text-sm space-y-1">
            <strong className={stateUpper === "FINISH" ? "text-emerald-500" : "text-amber-500"}>
              {t(pendingEnd ? "dash.end_unknown" : stateUpper === "FINISH" ? "notif.print_finished_title" : "notif.print_failed_title")}
              {stateUpper === "FINISH" && " · 100%"}
            </strong>
            {pendingEnd && live.total_layers > 0 && <p className="stale-reading">
              {t("dash.last_layer")} {live.current_layer}/{live.total_layers}
              {lastCooling && <span> · {t("dash.heating")} {t("dash.heating_off").toLowerCase()}</span>}
            </p>}
          </div>
        </section>
      ) : <section className={`monitor${hasReel ? " with-reel" : ""}${compact ? " printing" : ""}`} data-testid="print-monitor">
        <article className="job">
          <div className="job-head flex-wrap">
            <div className={`job-state ${!live.online ? "offline" : isPaused ? "paused" : isPrinting ? "running" : ""}`}>
              <span />{status}
            </div>
              {live.last_report_ms ? <ReportAge stamp={live.last_report_ms} /> : null}
              {typeof live.chamber_temp === "number" && live.chamber_temp > 0 && (
                <span className="text-[11px] font-normal text-sky-400">
                  {t("dash.chamber")} {Math.round(live.chamber_temp)}°C
                </span>
              )}
          </div>
          <div className="job-name">
            {live.cover_url && <img alt="" src={live.cover_url} onError={e => { e.currentTarget.hidden = true; }} />}
            <h2>{live.subtask_name || dashboard?.printer_config?.name || status}</h2>
          </div>
          {!live.online && isActiveJob && <p role="status" className="stale-reading">{t("catalog.stale")}</p>}
          {cooling ? (
            <div data-testid="cooling-phase" role="status" className="rounded-xl p-4 bg-sky-400/10 text-sm">
              <strong className="text-sky-500">{t("dash.cooling_wait")}</strong>
              <p className="mt-1">{t("dash.cooling_note")} {progress}%.</p>
            </div>
          ) : compact ? (
            <div className="print-overview tabular-nums" data-testid="print-overview">
              <div className="progress-dial" role="progressbar" aria-label={t("dash.progress")}
                aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}>
                <svg viewBox="0 0 120 120" aria-hidden="true">
                  <circle cx="60" cy="60" r="54" stroke="var(--line)" />
                  {progress > 0 && <circle cx="60" cy="60" r="54" pathLength="100"
                    stroke="currentColor" strokeDasharray={`${progress} 100`} strokeLinecap="round" />}
                </svg>
                <strong>{progress}%</strong>
                <span title={t("dash.layer")}><Layers size={13} aria-hidden="true"/>
                  <span className="sr-only">{t("dash.layer")}</span>
                  {live.current_layer || 0} / {live.total_layers || "—"}
                </span>
              </div>
              <div className="print-outlook">
                <div>
                  <span><Clock size={14}/>{t("dash.eta")}</span>
                  <div className="eta-line" data-testid="time-left">
                    <strong>{unconfirmed ? "—" : formatEta(live.remaining_minutes)}</strong>
                    {live.online && isPrinting && !live.awaiting_report && live.remaining_minutes > 0 && (
                      <span className="finish-time" title={t("dash.finish_at")}>
                        <span className="sr-only">{t("dash.finish_at")} </span>
                        {new Date(Date.now() + live.remaining_minutes * 60000).toLocaleTimeString(
                          lang === "pl" ? "pl-PL" : undefined, { hour: "2-digit", minute: "2-digit" })}
                      </span>
                    )}
                  </div>
                </div>
                {hasReel && <div className="balance" data-risk={hasBalance ? risk : "unknown"} data-testid="after-balance">
                  <span><Disc3 size={15}/>{shortfall && shortfall > 0 && hasBalance ? t("bay.short") : t("dash.after_print")}
                    {tray && <b>{tray}</b>}
                  </span>
                  <strong>{hasBalance ? <>
                    {shortfall && shortfall > 0 ? Math.ceil(shortfall) : Math.round(Math.max(0,after))} <small>g</small>
                  </> : "—"}</strong>
                </div>}
              </div>
            </div>
          ) : <div className="job-progress">
            <strong>{progress}%</strong>
            <div role="progressbar" aria-label={t("dash.progress")} aria-valuenow={progress}
              aria-valuemin={0} aria-valuemax={100}>
              <span style={{ width: progress + "%" }} />
            </div>
          </div>}
            {/* Full Color Change Timeline Bar (v9 1:1 parity: proportional color segments + HH:MM + in X min + layer + schedule) */}
            {isActiveJob && !cooling && activeSpool?.next_color_change?.schedule && activeSpool.next_color_change.schedule.length > 0 && (
              <ColorTimelineBar
                ncc={activeSpool.next_color_change}
                remainingMinutes={Number(live.remaining_minutes || 0)}
                currentLayer={Number(live.current_layer || 0)}
                slots={slots}
                paused={isPaused || !live.online}
              />
            )}

            {/* Bed Cooldown Progress Bar + Configurable Target Temp (PC & Android) */}
            {showCooldownBar && (
              <div
                data-testid="bed-cooldown-bar"
                className={`rounded-xl p-3 border space-y-2.5 text-xs ${
                  bedCooled
                    ? "bg-emerald-500/10 border-emerald-500/30"
                    : "bg-sky-500/10 border-sky-500/30"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 font-semibold">
                    <Thermometer className={`w-4 h-4 shrink-0 ${bedCooled ? "text-emerald-400" : "text-sky-400"}`} />
                    <span className={bedCooled ? "text-emerald-600 dark:text-emerald-300" : "text-sky-700 dark:text-sky-300"}>
                      {bedCooled
                        ? `${t("dash.cooldown_ready")} (${bedNow.toFixed(1)}°C ≤ ${effectiveCoolTarget}°C)`
                        : `${t("dash.cooldown_bar_title")}: ${bedNow.toFixed(1)}°C → ${effectiveCoolTarget}°C`}
                    </span>
                  </div>
                  <span
                    className={`font-mono font-bold tabular-nums ${
                      bedCooled ? "text-emerald-500" : "text-sky-500 dark:text-sky-300"
                    }`}
                  >
                    {coolPct}%
                  </span>
                </div>

                <div
                  role="progressbar"
                  aria-label={t("dash.cooldown_bar_title")}
                  aria-valuenow={coolPct}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  className="h-2.5 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden"
                >
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${
                      bedCooled
                        ? "bg-emerald-500"
                        : "bg-gradient-to-r from-sky-500 to-cyan-400"
                    }`}
                    style={{ width: `${Math.max(4, coolPct)}%` }}
                  />
                </div>

                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                  <span className="text-[11px] text-slate-500 dark:text-cockpit-muted font-medium mr-0.5">
                    {t("dash.cooldown_target_label")}:
                  </span>
                  {[30, 35, 39, 42, 45].map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      data-testid={`btn-cool-target-${preset}`}
                      disabled={busyAction !== null}
                      onClick={() => applyCooldownTarget(preset, true)}
                      className={`px-2 py-0.5 rounded-lg font-mono text-[11px] font-semibold border transition-colors ${
                        effectiveCoolTarget === preset
                          ? "bg-sky-500 text-white border-sky-500"
                          : "bg-white/70 dark:bg-cockpit-card border-slate-300 dark:border-cockpit-border hover:border-sky-400"
                      }`}
                    >
                      {preset}°
                    </button>
                  ))}
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const n = Number(coolTargetInput);
                      if (Number.isFinite(n)) applyCooldownTarget(n, true);
                    }}
                    className="inline-flex items-center gap-1"
                  >
                    <input
                      type="number"
                      min={20}
                      max={65}
                      step={1}
                      data-testid="input-cool-target"
                      aria-label={t("dash.cooldown_target_label")}
                      value={coolTargetInput}
                      onChange={(e) => setCoolTargetInput(e.target.value)}
                      className="w-14 px-1.5 py-0.5 rounded-lg text-[11px] font-mono bg-white dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
                    />
                    <button
                      type="submit"
                      data-testid="btn-cool-target-apply"
                      disabled={busyAction !== null}
                      className="px-2 py-0.5 rounded-lg text-[11px] font-semibold bg-sky-500/20 hover:bg-sky-500/30 text-sky-600 dark:text-sky-300 border border-sky-500/30"
                    >
                      {t("dash.cooldown_apply")}
                    </button>
                  </form>
                  {cooldownArmed && !bedCooled && (
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => applyCooldownTarget(effectiveCoolTarget, false)}
                      className="ml-auto px-2 py-0.5 rounded-lg text-[11px] font-semibold bg-slate-200/80 dark:bg-cockpit-card hover:border-red-400 border border-slate-300 dark:border-cockpit-border"
                    >
                      {t("dash.cooldown_stop")}
                    </button>
                  )}
                </div>
              </div>
            )}

        {compact ? <div className="print-telemetry tabular-nums">
          <span title={t("dash.nozzle")}><Flame size={16} className="text-orange-400"/>
            <span className="sr-only">{t("dash.nozzle")}</span>
            <b>{Math.round(live.nozzle_temp || 0)}°</b> / {Math.round(live.nozzle_target || 0)}°
          </span>
          <span title={t("dash.bed")}><Thermometer size={16} className="text-rose-400"/>
            <span className="sr-only">{t("dash.bed")}</span>
            <b>{Math.round(live.bed_temp || 0)}°</b> / {Math.round(live.bed_target || 0)}°
          </span>
          {speed && <span title={t("dash.speed")}><Gauge size={16}/><b>{speed.label}</b></span>}
        </div> : <div className="metrics">
          <div className="rounded-xl p-3 bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-cockpit-muted">
              <Flame className="w-3.5 h-3.5 text-orange-400" />
              {t("dash.nozzle")}
            </div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums">
              {Math.round(live.nozzle_temp || 0)}°C
              <span className="text-xs font-normal text-slate-400"> / {cooling ? t("dash.heating_off") : Math.round(live.nozzle_target || 0) + "°"}</span>
            </div>
          </div>

          <div className="rounded-xl p-3 bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-cockpit-muted">
              <Thermometer className="w-3.5 h-3.5 text-rose-400" />
              {t("dash.bed")}
            </div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums">
              {Math.round(live.bed_temp || 0)}°C
              <span className="text-xs font-normal text-slate-400"> / {cooling ? t("dash.heating_off") : Math.round(live.bed_target || 0) + "°"}</span>
            </div>
          </div>

          <div className="rounded-xl p-3 bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-cockpit-muted">
              <Layers className="w-3.5 h-3.5 text-sky-400" />
              {t("dash.layer")}
            </div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums">
              {live.current_layer || 0}
              <span className="text-xs font-normal text-slate-400"> / {live.total_layers || 0}</span>
            </div>
          </div>

          <div className="rounded-xl p-3 bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border">
            <div className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-cockpit-muted">
              <Clock className="w-3.5 h-3.5 text-bambu-400" />
              {cooling || stateUpper === "FINISH" ? t("dash.heating") : t("dash.eta")}
            </div>
            <div className="mt-1 font-mono font-bold text-base tabular-nums flex items-baseline gap-2 flex-wrap">
              <strong>{cooling || (stateUpper === "FINISH" && !live.nozzle_target && !live.bed_target) ?
                t("dash.heating_off") : stateUpper === "FINISH" || stateUpper === "FAILED" ? "—" : formatEta(live.remaining_minutes)}</strong>
              {!cooling && live.online && isPrinting && (live.remaining_minutes || 0) > 0 && (
                <span className="finish-time" title={t("dash.finish_at")}>
                  <span className="sr-only">{t("dash.finish_at")} </span>
                  {new Date(Date.now() + Math.max(0, Number(live.remaining_minutes || 0)) * 60000).toLocaleTimeString(
                    lang === "pl" ? "pl-PL" : undefined,
                    { hour: "2-digit", minute: "2-digit" },
                  )}
                </span>
              )}
            </div>
          </div>
        </div>}

        </article>

        {/* Active Spool Live Filament Accounting Banner + Color Change Timeline Bar */}
        {activeSpool && (activeSpool.spool_name || activeSpool.spool_label) && (
          <div className="material" data-risk={risk} data-testid="active-spool-card">
            <div className="reel-header">
              <div>
                <span className="material-title">{t("dash.active_spool")}</span>
                {(activeSpool.active_slot_label || activeSpool.slot_label) && (
                  <span className="tray-label">{activeSpool.active_slot_label || activeSpool.slot_label}</span>
                )}
              </div>
              <h3>{activeSpool.spool_name || activeSpool.spool_label}</h3>
              <Reel color={swatchHex(activeSpool.spool_color_hex || activeSpool.hex || loaded?.spool?.rgba)}
                fraction={stock != null && loaded?.spool?.label_weight ? stock / loaded.spool.label_weight : 1} />
            </div>
            <div className="risk-info" role={risk === "shortage" ? "alert" : undefined}>
              <div className="empty:hidden">
                {Number(activeSpool.skipped_objects_count || live.skipped_objects_count || 0) > 0 && (
                  <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[11px] font-mono">
                    {t("dash.skipped_objects")}: {activeSpool.skipped_objects_count || live.skipped_objects_count}
                    {activeSpool.skipped_saved_g ? ` (-${Number(activeSpool.skipped_saved_g).toFixed(1)} g)` : ""}
                  </span>
                )}
              </div>

              {activeSpool.material_mismatch ? (
                <span role="alert" className="text-sm font-semibold text-amber-500">
                  {lang === "pl" ? "Niezgodny materiał. Sprawdź szpulę w tym podajniku przed rozliczeniem."
                    : "Material mismatch. Check the reel in this feeder before booking usage."}
                </span>
              ) : activeSpool.has_usage_estimate || Number(activeSpool.estimated_total_g || 0) > 0 ? (
                <div className="flex items-center gap-1.5 text-xs font-semibold">
                  {(activeSpool.risk_level || activeSpool.runout_risk) === "shortage" ? (
                    <>
                      <AlertTriangle className="w-4 h-4 text-red-400" />
                      <span>
                        {t("dash.risk_shortage")} {Math.ceil(activeSpool.shortfall_g || 0)} g
                      </span>
                    </>
                  ) : (activeSpool.risk_level || activeSpool.runout_risk) === "risk" ? (
                    <>
                      <AlertTriangle className="w-4 h-4 text-amber-400" />
                      <span>{t("dash.risk_tight")}</span>
                    </>
                  ) : risk === "safe" ? (
                    <>
                      <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                      <span>{t("work.safe")}</span>
                    </>
                  ) : (
                    <span>{t("dash.no_usage_est")}</span>
                  )}
                </div>
              ) : (
                <div className="text-xs space-y-1">
                  {activeBay?.before_g != null && <div className="font-semibold">{t("dash.before_print")} · {activeBay.before_g} g</div>}
                  <span>{activeBay ? t("bay.unknown") : t("dash.no_usage_est")}</span>
                </div>
              )}
            </div>

            {hasEstimate && !activeSpool.material_mismatch && (
              <div className="material-amounts tabular-nums">
                <div>
                  <div className="opacity-70">{t("dash.before_print")}</div>
                  <div className="font-bold text-sm">
                    {before == null ? "—" : Math.round(before) + " g"}
                  </div>
                </div>
                <div>
                  <div className="opacity-70">{forecast ? t("dash.forecast") : t("dash.now_rem")}</div>
                  <div className="font-bold text-sm">
                    {forecast ? "≈ " : ""}{stock == null ? "—" : Math.round(stock) + " g"}
                  </div>
                </div>
                {!compact && <div>
                  <div className="opacity-70">{t("dash.after_print")}</div>
                  <div className="font-bold text-sm">{after == null ? "—" : Math.round(after) + " g"}</div>
                </div>}
              </div>
            )}

            {diameterMismatch && <p role="alert" className="text-xs text-amber-500 font-bold">
              {t("dash.nozzle")} Ø {fitted} mm · {planSource === "profile" ? "G-code" : "3MF"} Ø {sliced} mm
            </p>}
            {isActiveJob && (plateGrams > 0 || plannedGrams > 0) && (
              <details className="print-plan tabular-nums" data-testid="mass-plan">
                <summary>
                  <span>{t("bay.plan")} <b>{(plannedGrams || plateGrams).toFixed(2)} g</b></span>
                  {!diameterMismatch && (fitted || sliced) ? <span>Ø {fitted || sliced} mm</span> : null}
                  {planSource === "3mf" && <span>3MF</span>}
                  {planSource === "cloud" && <span>Bambu Cloud</span>}
                  {planSource === "studio" && <span>Bambu Studio</span>}
                  {planSource === "profile" && <span>Bambu Cloud · G-code</span>}
                </summary>
                <div>
                  {plateGrams > 0 && <span>{t("dash.plate_mass")} · {plateGrams.toFixed(2)} g</span>}
                  {rawGrams > 0 && rawGrams !== plateGrams && <span>
                    {activeSpool.active_slot_label || activeSpool.slot_label} · {rawGrams.toFixed(2)} g
                  </span>}
                  {plannedGrams > 0 && rawGrams > 0 && plannedGrams !== rawGrams &&
                    <span>{t("dash.adjusted_mass")} · {plannedGrams.toFixed(2)} g</span>}
                  {planSource === "3mf" && activeSpool.ftps_status === "cloud_3mf" && <span>3MF · Bambu Cloud</span>}
                  {activeSpool.plan_owner && <span>{lang === "pl" ? "Plan zapisany na telefonie" : "Plan saved on phone"}</span>}
                  {planSource === "manual" && <span>{lang === "pl" ? "Plan ręczny" : "Manual plan"}</span>}
                  {(sliced || fitted) ? <span>{sliced ? (planSource === "profile" ? "G-code" : "3MF") : t("dash.nozzle")} · Ø {sliced || fitted} mm</span> : null}
                </div>
              </details>
            )}
            {planSource === "archive" && <p className="text-xs">{t("bay.archive")}</p>}
            {planSource === "cache" && <p className="text-xs">{t("bay.cache")}</p>}
            {planSource === "input" && <p className="text-xs">{t("bay.manual")}</p>}
            {activeSpool.plan_source === "studio" && !activeSpool.plan_confirmed && <span className="text-xs">
              {lang === "pl" ? "Prognoza · potwierdź szpulę przed rozliczeniem" : "Forecast · confirm reel before deduction"}
            </span>}
            {isActiveJob && <PlatePlan key={String(activeSpool.tracking_id)+"-"+activeSpool.spool_id} info={activeSpool}/>}

            {activeSpool.backup_covered && Array.isArray(activeSpool.backup_spools) && activeSpool.backup_spools.length > 0 && (
              <div
                data-testid="active-spool-backup-badge"
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-cyan-500/15 border border-cyan-400/35 text-xs text-cyan-200"
              >
                <span className="inline-flex items-center gap-1.5 font-semibold">
                  <RefreshCw className="w-3.5 h-3.5 text-cyan-300 shrink-0" />
                  {t("dash.backup_refill")}:{" "}
                  {activeSpool.backup_spools
                    .map((b) => `${b.slot_label} (+${Math.round(b.remaining_g)} g)`)
                    .join(", ")}
                </span>
                <span className="font-mono text-[11px] opacity-90">
                  {t("dash.backup_covered")}
                  {typeof activeSpool.pooled_after_print_g === "number"
                    ? ` • ${Math.round(activeSpool.pooled_after_print_g)} g`
                    : ""}
                </span>
              </div>
            )}

            {(!activeSpool.next_color_change?.schedule || activeSpool.next_color_change.schedule.length === 0) &&
              activeSpool.upcoming_color_changes &&
              activeSpool.upcoming_color_changes.length > 0 && (
                <div className="pt-2 border-t border-white/10">
                  <div className="text-[11px] uppercase tracking-wider opacity-75 mb-1.5">
                    {t("dash.color_timeline")}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {activeSpool.upcoming_color_changes.slice(0, 5).map((ev, i) => (
                      <span
                        key={i}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-black/25 text-xs font-mono"
                      >
                        <span
                          className="w-2.5 h-2.5 rounded-full"
                          style={{ backgroundColor: ev.to_color || "#00AE42" }}
                        />
                        <span>
                          L{ev.layer ?? "?"} → {ev.to_slot || ev.to_name || "AMS"}
                          {ev.eta_minutes ? ` (~${Math.round(ev.eta_minutes)}m)` : ""}
                        </span>
                      </span>
                    ))}
                  </div>
                </div>
              )}
          </div>
        )}
        <div className="print-controls">
          <div className="job-buttons">
            {isPrinting && !cooling && (
              <button
                data-control="pause"
                type="button"
                disabled={!live.online || busyAction !== null}
                onClick={() => void runPrinterPost("/api/printer/action", { action: "pause" }, t("dash.pause"))}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-400 border border-amber-500/30"
              >
                <Pause className="w-3.5 h-3.5" />
                {t("dash.pause")}
              </button>
            )}
            {isPaused && (
              <button
                type="button"
                disabled={!live.online || busyAction !== null}
                onClick={() => void runPrinterPost("/api/printer/action", { action: "resume" }, t("dash.resume"))}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-bambu-500/20 hover:bg-bambu-500/30 text-bambu-400 border border-bambu-500/40"
              >
                <Play className="w-3.5 h-3.5" />
                {t("dash.resume")}
              </button>
            )}
            {isActiveJob && (
              <button
                type="button"
                disabled={!live.online || busyAction !== null}
                onClick={() => {
                  if (window.confirm(`${t("dash.stop")}?`)) {
                    void runPrinterPost("/api/printer/action", { action: "stop" }, t("dash.stop"));
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-red-500/15 hover:bg-red-500/25 text-red-400 border border-red-500/30"
              >
                <Square className="w-3.5 h-3.5" />
                {t("dash.stop")}
              </button>
            )}
            <button
              type="button"
              disabled={!live.online || busyAction !== null}
              onClick={() => {
                const isLightOn = Boolean(live.chamber_light ?? live.light_on);
                void runPrinterPost("/api/printer/light", { on: !isLightOn }, t("dash.light"));
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border"
            >
              <Lightbulb
                className={`w-3.5 h-3.5 ${live.chamber_light || live.light_on ? "text-amber-400" : ""}`}
              />
              {t("dash.light")}
            </button>
            {compact && <button type="button" className="control-toggle" data-testid="more-print-controls"
              aria-expanded={moreControls} aria-controls="printer-options" title={t("dash.more_controls")}
              aria-label={t("dash.more_controls")} onClick={()=>setMoreControls(v=>!v)}>
              <SlidersHorizontal size={18}/>
            </button>}
          </div>
          <div id="printer-options" hidden={compact && !moreControls}>
        {/* Speed level switcher during active prints (PC, Paired Android, and Standalone Android MQTT) */}
        {isActiveJob && !cooling && (
          <div className="speed-row">
            <span className="text-slate-400 font-semibold">{t("dash.speed")}</span>
            {speeds.map((spOpt) => (
              <button
                key={spOpt.lvl}
                aria-pressed={live.speed_level === spOpt.lvl}
                type="button"
                disabled={!live.online || busyAction !== null}
                onClick={() => void runPrinterPost("/api/printer/speed", { level: spOpt.lvl }, spOpt.label)}
                className={`px-2.5 py-1 rounded-lg font-medium border transition-colors ${
                  live.speed_level === spOpt.lvl
                    ? "bg-bambu-500 text-white border-bambu-500"
                    : "bg-slate-100 dark:bg-cockpit-card border-slate-300 dark:border-cockpit-border hover:border-bambu-500/50"
                }`}
              >
                {spOpt.label}
              </button>
            ))}
          </div>
        )}

          <div className="job-buttons">
            <button
              type="button"
              disabled={!live.online || busyAction !== null || isActiveJob}
              onClick={() =>
                void runPrinterPost(
                  "/api/printer/cool-bed-now",
                  { arm: true, target_c: effectiveCoolTarget },
                  `${t("dash.cool_bed")} (${effectiveCoolTarget}°C)`,
                )
              }
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-sky-500/15 hover:bg-sky-500/25 text-sky-400 border border-sky-500/30 disabled:opacity-40"
            >
              <Wind className="w-3.5 h-3.5" />
              {t("dash.cool_bed")}
            </button>
            <button
              type="button"
              disabled={!live.online || busyAction !== null}
              onClick={() => {
                void runPrinterPost(
                  "/api/printer/bed-cooldown-watch",
                  { arm: !cooldownArmed, target_c: effectiveCoolTarget, persist_default: true },
                  !cooldownArmed ? t("dash.cooldown_armed") : t("dash.cooldown_watch"),
                );
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium border ${
                cooldownArmed
                  ? "bg-emerald-500/20 text-emerald-400 border-emerald-500/40"
                  : "bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border"
              }`}
            >
              <Thermometer className="w-3.5 h-3.5" />
              {cooldownArmed
                ? `${t("dash.cooldown_armed")} (${effectiveCoolTarget}°C)`
                : t("dash.cooldown_watch")}
            </button>
            <button
              type="button"
              disabled={!live.online || busyAction !== null || isActiveJob}
              onClick={() => void runPrinterPost("/api/printer/clear-plate", {}, t("dash.clear_plate"))}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border disabled:opacity-40"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {t("dash.clear_plate")}
            </button>
          </div>
          </div>
        </div>
      </section>}

        {/* Active HMS Printer Alerts */}
        {Array.isArray(live.hms_alerts) && live.hms_alerts.length > 0 && (
          <div
            className="rounded-xl p-3 bg-red-500/10 border border-red-500/40 text-xs text-red-300 space-y-1"
            data-testid="hms-alerts-banner"
          >
            <div className="font-bold flex items-center gap-1.5 text-red-400">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              {t("dash.hms_alerts")} ({live.hms_alerts.length})
            </div>
            {live.hms_alerts.slice(0, 4).map((al, i) => (
              <div key={i} className="font-mono text-[11px]">
                {al.code ? `[${al.code}] ` : ""}
                {al.msg || al.title || t("work.printerWarning")}
              </div>
            ))}
          </div>
        )}

      {/* AMS & External Slots Grid */}
      <section className="trays space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-cockpit-muted">
            {t("work.slots")}
          </h2>
          <button
            type="button"
            data-testid="btn-ams-auto-sync"
            disabled={busyAction !== null || transportMode === "android_standalone"}
            onClick={() => void handleAutoSyncAms()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400 border border-bambu-500/30 disabled:opacity-40"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busyAction === "/api/ams/sync-now" ? "animate-spin" : ""}`} />
            {t(lite ? "bay.refresh" : "dash.sync_ams")}
          </button>
        </div>

        {isActiveJob && !pendingEnd && transportMode === "android_standalone" && unpaired &&
          live.slot_forecasts?.rows.some(r => r.spool_id && r.source === "unknown" &&
            (r.slot_id === live.active_tray || live.active_tray == null)) && (
          <div className="text-sm space-y-2">
            <p>{t("bay.unpaired")}</p>
            <button type="button" className="text-bambu-500 font-bold underline" data-testid="pair-from-forecast"
              onClick={() => { setTab("settings"); useAppStore.getState().setQrScannerOpen(true); }}>
              {t("bay.scan")}
            </button>
          </div>
        )}
        <div className="tray-grid">
          {slots.map((slot) => {
            const sp = slot.spool;
            const plan = isActiveJob && !pendingEnd ? live.slot_forecasts : null;
            const estimate = plan?.rows.find(r => r.ams_id === slot.ams_id && r.slot_id === slot.slot_id && r.spool_id === (sp?.id ?? null));
            const reading = slotReading(slot);
            const issue = live.online ? slotIssue(slot) : undefined;
            const hex = swatchHex(sp?.rgba || reading?.tray_color);
            const isSlotActive = !!(hasReel && sp && loaded === slot);
            const left = isSlotActive && stock != null ? stock : sp?.remaining_g || 0;
            const pct = sp && sp.label_weight > 0 ? Math.max(0, Math.min(100, (left / sp.label_weight) * 100)) : 0;
            const liveTrayLabel = reading?.tray_sub_brands || reading?.tray_type || "";

            return (
              <div
                key={`${slot.ams_id}:${slot.slot_id}`}
                data-active={isSlotActive}
                className={`rounded-2xl p-4 bg-white dark:bg-cockpit-panel border transition-colors ${
                  isSlotActive
                    ? "border-bambu-500 ring-1 ring-bambu-500/40"
                    : "border-slate-200 dark:border-cockpit-border"
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-3">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="px-2 py-0.5 rounded-md bg-slate-100 dark:bg-cockpit-card font-mono text-xs font-bold">
                      {slot.title}
                    </span>
                    {isSlotActive && <span className="active-mark">{t("work.active")}</span>}
                    {slot.is_external && (
                      <span className="text-[10px] uppercase font-semibold text-sky-400">
                        {t("dash.external_slot")}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1 shrink-0 flex-wrap justify-end">
                    {slot.dryer_feed?.active ? (
                      <span
                        data-testid="slot-dryer-bypass-badge"
                        className="px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-600 dark:text-sky-300 text-[10px] font-bold"
                      >
                        🔥 {t("dash.dryer_bypass_badge")}
                        {slot.dryer_feed.lan_rfid_disabled ? " · RFID OFF" : ""}
                      </span>
                    ) : null}
                    {sp?.is_rfid && !slot.dryer_feed?.active ? (
                      <span className="px-1.5 py-0.5 rounded bg-bambu-500/15 text-bambu-400 text-[10px] font-bold">
                        RFID
                      </span>
                    ) : null}
                    {sp ? (
                      slot.manual_lock ? (
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-400 text-[10px] font-bold">
                          🔒 {t("dash.ams_locked_badge")}
                        </span>
                      ) : (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-400 text-[10px] font-bold">
                          {t("dash.ams_auto_badge")}
                        </span>
                      )
                    ) : null}
                  </div>
                </div>

                {issue && (
                  <div data-testid="slot-warning" className="mb-2 rounded-lg px-2.5 py-2 text-xs bg-amber-500/10 text-amber-700 dark:text-amber-300">
                    <div className="font-semibold">{t(issue)}</div>
                    <div className="mt-1 flex gap-1.5 items-center flex-wrap">
                      {reading?.tray_color && <span className="w-3 h-3 rounded-full ring-1 ring-slate-400" style={{ backgroundColor: swatchHex(reading.tray_color) }} />}
                      {reading?.tray_type || liveTrayLabel}
                      {sp && <span> · {t("dash.stock")} #{sp.id} {sp.material}</span>}
                    </div>
                  </div>
                )}
                {plan && estimate && <div className="mb-2"><BayEstimate
                  key={[plan.serial,plan.task,plan.subtask,plan.job,sp?.id].join("-")}
                  slot={slot} row={estimate} plan={plan}/></div>}
                {sp ? (
                  <div className="space-y-2.5">
                    <div className="flex items-center gap-2.5">
                      <Reel color={hex} fraction={pct/100} />
                      <div className="min-w-0">
                        <div className="font-semibold text-sm truncate">{sp.color_name}</div>
                        <div className="text-xs text-slate-500 dark:text-cockpit-muted truncate">
                          {sp.brand} {sp.material} {sp.subtype}
                        </div>
                      </div>
                    </div>

                    <div className="space-y-1">
                      <div className="flex justify-between text-xs font-mono tabular-nums">
                        <span className="font-bold">{Math.round(left)} g</span>
                        <span className="text-slate-400">{Math.round(pct)}%</span>
                      </div>
                      <div className="h-1.5 rounded-full bg-slate-200 dark:bg-cockpit-card overflow-hidden">
                        <div
                          className="h-full rounded-full"
                          style={{ width: `${pct}%`, backgroundColor: hex }}
                        />
                      </div>
                    </div>

                    <div className="flex items-center gap-2 pt-1">
                      <button
                        type="button"
                        data-testid="choose-slot" disabled={savingSlot}
                        onClick={() => {
                          setAssignManualLock(Boolean(slot.manual_lock || slot.dryer_feed?.active || (lite && slot.ams_id === 0)));
                          setAssignDryerFeed(Boolean(slot.dryer_feed?.active));
                          setAssignModalSlot(slot);
                        }}
                        className="flex-1 py-1 rounded-lg text-[11px] font-medium bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10"
                      >
                        {t("dash.assign_spool")}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleAssignSpool(slot, null)}
                        aria-label={t("dash.unassign")}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="py-4 text-center space-y-2">
                    <Disc3 className="w-7 h-7 mx-auto text-slate-400/50" />
                    {!issue && <div className="text-xs text-slate-400">{t("dash.empty_slot")}</div>}
                    {!issue && liveTrayLabel && (
                      <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-slate-100 dark:bg-cockpit-card text-[10px] font-mono text-slate-400">
                        <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: hex }} />
                        <span>{liveTrayLabel}</span>
                      </div>
                    )}
                    <div>
                      <button
                        type="button"
                        data-testid="choose-slot" disabled={savingSlot}
                        onClick={() => {
                          setAssignManualLock(Boolean(slot.dryer_feed?.active || (lite && slot.ams_id === 0)));
                          setAssignDryerFeed(Boolean(slot.dryer_feed?.active));
                          setAssignModalSlot(slot);
                        }}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        {t("dash.assign_spool")}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Auto-Detected LAN-Only & Developer Mode Pro Cockpit */}
      <LanProPanel />

      {/* KPI Stats Strip */}
      {stats && (
        <section className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {[
            { label: t("dash.stat_prints"), value: String(stats.total_prints) },
            { label: t("dash.stat_filament"), value: `${(stats.total_grams / 1000).toFixed(2)} kg` },
            {
              label: t("dash.stat_hours"),
              value: `${Math.max(Number(stats.motogodziny || 0), Number(stats.total_hours || 0)).toFixed(1)} h`,
            },
            { label: t("dash.stat_cost"), value: `${stats.combined_cost_pln.toFixed(0)} PLN` },
            { label: t("dash.stat_spools"), value: String(stats.active_spools_count) },
          ].map((kpi) => (
            <div
              key={kpi.label}
              className="rounded-xl p-3.5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border"
            >
              <div className="text-[11px] text-slate-500 dark:text-cockpit-muted">{kpi.label}</div>
              <div className="mt-1 font-mono font-bold text-lg tabular-nums">{kpi.value}</div>
            </div>
          ))}
        </section>
      )}

      {/* Assign Spool to Slot Modal */}
      <Modal
        open={assignModalSlot !== null}
        title={`${t("dash.assign_spool")} — ${assignModalSlot?.title || ""}`}
        onClose={() => { if (!savingSlot) setAssignModalSlot(null); }}
      >
        <div className="space-y-3">
          <label className="flex items-center gap-2 text-xs p-2.5 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border cursor-pointer">
            <input
              type="checkbox"
              checked={assignManualLock}
              onChange={(e) => setAssignManualLock(e.target.checked)}
              className="accent-bambu-500"
            />
            <span>{t("dash.ams_manual_lock_label")}</span>
          </label>
          {assignModalSlot && !assignModalSlot.is_external && (
            <div className="space-y-1.5">
              <label className="flex items-center gap-2 text-xs p-2.5 rounded-xl bg-sky-500/10 border border-sky-500/25 cursor-pointer">
                <input
                  type="checkbox"
                  data-testid="toggle-dryer-bypass"
                  checked={assignDryerFeed}
                  onChange={(e) => {
                    const next = e.target.checked;
                    setAssignDryerFeed(next);
                    if (next) setAssignManualLock(true);
                  }}
                  className="accent-sky-500"
                />
                <span className="font-medium text-sky-900 dark:text-sky-200">
                  🔥 {t("dash.dryer_bypass_label")}
                </span>
              </label>
              <p className="text-[11px] text-slate-600 dark:text-slate-300 px-1">
                {assignDryerFeed
                  ? (canLanWrite ? t("dash.dryer_bypass_lan_hint") : t("dash.dryer_bypass_cloud_hint"))
                  : t("dash.dryer_hint")}
              </p>
            </div>
          )}

          {assignModalSlot && <MountPicker slot={assignModalSlot} busy={savingSlot} dryerFeed={!assignModalSlot.is_external ? assignDryerFeed : undefined}
            assign={(spool,link,draft) => void handleAssignSpool(assignModalSlot, spool,link,draft)} />}
        </div>
      </Modal>
    </div>
  );
};
