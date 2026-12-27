import { closeObservedJob } from "../standalone/printResult";
import { coolingReadings, REPORT_STALE_MS } from "../standalone/cooling";
import { alignActive, phoneForecasts } from "../standalone/slotForecast";
import { materialConflict, tag, slotIssue } from "../standalone/slotCheck";
import { parseLabel } from "../standalone/spoolLabels";
import type {
  AppSettings,
  DashboardPayload,
  LivePrinterState,
  PrintJob,
  SlotView,
  Spool,
  TabId,
  TransportMode,
} from "../types/domain";
import type { I18nKey } from "../i18n";
import { getNativeBridge, mapLegacyTabName, type BufferedNativeEvent } from "../platform/androidBridge";
import { newPendingOp, loadPendingOps, requirePendingOps, savePendingOps, temporaryIdAllocator } from "../platform/transport";
import { parseBambuMqttPayload, resolveTrayNowToSlot } from "../standalone/mqttEngine";
import { matchOrCreateBambuRfidSpool } from "../standalone/rfidAutoAdd";
import { computeStandaloneActiveSpoolInfo, type CloudTaskPayload } from "../standalone/cloudSync";
import { findBestNonRfidSpoolMatch, type CloudSessionSnapshot } from "./storeHelpers";

export interface NativeEventStoreContext {
  activeTab: TabId;
  qrScannerOpen: boolean;
  inventoryShortcut?: { query?: string } | null;
  transportMode: TransportMode;
  dashboard: DashboardPayload | null;
  live: LivePrinterState;
  spools: Spool[];
  prints: PrintJob[];
  archivedSpools?: Spool[];
  slots: SlotView[];
  settings: AppSettings;
  cloudSession: CloudSessionSnapshot | null;
  lastCloudTask: CloudTaskPayload | null;
  pendingOpsCount: number;
  t: (key: I18nKey) => string;
  addToast: (text: string, kind?: "success" | "error" | "info") => void;
  persistSnapshot: (synchronous?: boolean) => void;
  claimQrPairing: (rawQrOrUrl: string) => Promise<boolean>;
  refreshAll: (silent?: boolean) => Promise<void>;
  syncBambuCloudStandalone: () => Promise<boolean>;
  backupFile: string | null;
}

type StoreSet<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

export function processNativeEvent<T extends NativeEventStoreContext>(
  ev: BufferedNativeEvent,
  set: StoreSet<T>,
  get: () => T,
): void {
  const st = get();
  switch (ev.type) {
    case "mob_tab": {
      set({ activeTab: mapLegacyTabName(ev.tab) } as Partial<T>);
      break;
    }
    case "spool_scanned": {
      const query = parseLabel(ev.raw) || (/^[1-9]\d{0,9}$/.test(ev.raw) ? "#" + ev.raw : "");
      if (query) set({ activeTab: "spools", inventoryShortcut: { query }, qrScannerOpen: false } as Partial<T>);
      break;
    }
    case "open_qr_scanner": {
      if (ev.spool) set({ activeTab: "spools", inventoryShortcut: {}, qrScannerOpen: false } as Partial<T>);
      else set({ activeTab: "settings", qrScannerOpen: true, inventoryShortcut: null } as Partial<T>);
      break;
    }
    case "flush_persist": {
      st.persistSnapshot();
      break;
    }
    case "mqtt_status": {
      if (st.transportMode !== "android_standalone") return;
      // Connecting to a broker is not proof that the printer is reporting.
      set((s) => ({
        live: {
          ...s.live, broker_connected: ev.connected || !!ev.waiting, mqtt_connected: ev.connected || !!ev.waiting, online: ev.connected && s.live.online,
          awaiting_report: !!ev.waiting || (ev.connected && !s.live.online),
          printer_online: ev.connected && s.live.online,
          lan_connected: ev.connected && /\bLAN\b/i.test(ev.detail),
          cloud_mqtt_connected: ev.connected && /cloud/i.test(ev.detail),
        },
      }) as Partial<T>);
      if (!ev.connected && st.live.online && ["RUNNING","PAUSE","PREPARE"].includes(st.live.gcode_state)) {
        get().persistSnapshot();
        if (coolingReadings(st.live)) void get().syncBambuCloudStandalone();
      }
      break;
    }
    case "cloud_auth_failed": {
      set((s) => ({
        live: { ...s.live, cloud_session_expired: true, cloud_session_error: ev.reason },
      }) as Partial<T>);
      break;
    }
    case "mqtt_message": {
      if (st.transportMode !== "android_standalone") return;
      try {
        const serial = st.dashboard?.printer_config?.serial_number?.trim().toUpperCase();
        const source = ev.topic?.match(/^\/?device\/([^/]+)\/report$/i)?.[1]?.toUpperCase();
        if (serial && source && serial !== source) return;
        const json = JSON.parse(ev.payload) as unknown;
        const parsed = parseBambuMqttPayload(json);
        if (!parsed || (!parsed.hasReading && !st.live.online)) return;
        if (parsed.hasReading) {
          // Replaying the latest frame on resume must preserve its original age.
          const received = ev.receivedMs && Number.isFinite(ev.receivedMs) && ev.receivedMs > 0
            ? ev.receivedMs : Date.now();
          // An Android service replay is a snapshot, not a new job after a cloud receipt.
          const prior = st.live.last_report_ms;
          const closed = ["FINISH","FAILED"].includes(st.live.gcode_state);
          if (ev.receivedMs && prior && prior <= Date.now() &&
              (received < prior || (closed && received === prior))) return;
          const replay = Date.now() - received >= REPORT_STALE_MS;
          if (replay && closed && ["RUNNING","PAUSE","PREPARE"].includes(parsed.livePatch.gcode_state ?? "")) return;
          parsed.livePatch.last_report_ms = received;
          parsed.livePatch.printer_online = !replay;
          if (replay) parsed.livePatch.online = false;
        }

        const prevState = String(st.live.gcode_state || "").toUpperCase();
        const patch = parsed.livePatch;
        const ending = ["FINISH","FAILED"].includes(patch.gcode_state ?? "");
        const valid = (value?: string | null) => !!value && value !== "0" && value !== "-1";
        // Some final frames clear the IDs. Keep the last known identity, but
        // reject a delayed result for a different job before processing AMS data.
        if (ending) {
          if (!valid(patch.task_id)) delete patch.task_id;
          if (!valid(patch.subtask_id)) delete patch.subtask_id;
        }
        const changedId = valid(patch.subtask_id) && valid(st.live.subtask_id) && st.live.subtask_id !== patch.subtask_id;
        const changedTask = valid(patch.task_id) && valid(st.live.task_id) && st.live.task_id !== patch.task_id;
        if (ending && ["PREPARE","RUNNING","PAUSE"].includes(prevState) && (changedTask || changedId)) return;

        const lite = st.dashboard?.printer_config?.ams_type === "ams_lite";
        const curSpools = [...st.spools];
        const curSlots = [...st.slots];
        let spoolsChanged = false;

        // A fresh Android installation has never downloaded the PC's slot layout.
        // Discover physical bays from the printer, including empty bays in a full report.
        const ensureSlot = (ams: number, slot: number) => {
          if (!Number.isInteger(ams) || ams < 0 || !Number.isInteger(slot) || slot < 0 || slot > 3) return;
          if (curSlots.some(s => s.ams_id === ams && s.slot_id === slot)) return;
          const title = ams === 255 ? "EXT" : ams >= 128 ? "HT " + (ams - 127)
            : String.fromCharCode(65 + ams) + (slot + 1);
          curSlots.push({ ams_type: lite ? "ams_lite" : undefined, ams_id: ams, slot_id: slot, title, is_external: ams === 255, spool: null, spool_id: null });
          spoolsChanged = true;
        };
        let telemetryChanged = false;
        const updateReading = (ams: number, id: number, raw: Record<string, unknown>, present?: boolean) => {
          ensureSlot(ams, id);
          const index = curSlots.findIndex(slot => slot.ams_id === ams && slot.slot_id === id);
          const slot = curSlots[index];
          if (!slot) return;
          const previous = slot.live_tray || slot.hardware || {};
          if (lite && ams === 0 && (present === false || (present == null && Object.keys(raw).every(k => k === "id")))) {
            curSlots[index] = { ...slot, live_tray: {present:false} };
            telemetryChanged = true;
            return;
          }
          const reading = { ...previous };
          let changed = previous.present !== true;
          reading.present = true;
          if (materialConflict(String(raw.tray_type || ""),previous.tray_type)) {
            delete reading.tag_uid;
            delete reading.tray_uuid;
          }
          if (raw.tray_weight != null && Number(raw.tray_weight) !== previous.tray_weight) {
            reading.tray_weight = Number(raw.tray_weight);
            changed = true;
          }
          if (raw.remain != null && Number(raw.remain) !== previous.remain) {
            reading.remain = Number(raw.remain);
            changed = true;
          }
          for (const field of ["tray_type", "tray_color", "tray_sub_brands", "tray_info_idx", "tray_uuid", "tag_uid"] as const) {
            if (raw[field] === undefined || raw[field] === null) continue;
            const value = String(raw[field]).trim();
            if (value !== previous[field]) {
              reading[field] = value;
              changed = true;
            }
          }
          if (changed) {
            curSlots[index] = { ...slot, live_tray: reading };
            telemetryChanged = true;
          }
        };
        if (lite) for (let i=0; i<4; i++) ensureSlot(0,i);
        for (const unit of parsed.livePatch.ams_units ?? []) {
          const mask = lite && unit.id === 0 ? unit.trayMask : undefined;
          (unit.trays ?? []).forEach((tray,i) => {
            const id = Number(tray.id ?? i);
            updateReading(Number(unit.id),id,tray,mask == null ? undefined : !!(mask & (1 << id)));
          });
          if (mask != null) for (let i=0; i<4; i++) {
            if (!(mask & (1 << i))) updateReading(0,i,{},false);
          }
        }
        for (const tray of parsed.trays) {
          if (tray.ams_id === 255) updateReading(255, 0, { ...tray });
          else ensureSlot(tray.ams_id, tray.slot_id);
        }
        if (parsed.activeAmsId != null && parsed.activeSlotId != null) {
          ensureSlot(parsed.activeAmsId, parsed.activeSlotId);
        }

        const assignSpoolToSlot = (targetIdx: number, spoolObj: Spool) => {
          if (targetIdx < 0 || !curSlots[targetIdx]) return;
          for (let j = 0; j < curSlots.length; j++) {
            if (j !== targetIdx && (curSlots[j]?.spool_id === spoolObj.id || curSlots[j]?.spool?.id === spoolObj.id)) {
              curSlots[j] = { ...curSlots[j]!, spool: null, spool_id: null };
              spoolsChanged = true;
            }
          }
          if (curSlots[targetIdx]!.spool_id !== spoolObj.id || curSlots[targetIdx]!.spool !== spoolObj) {
            curSlots[targetIdx] = {
              ...curSlots[targetIdx]!,
              spool: spoolObj,
              spool_id: spoolObj.id,
              assigned_at: curSlots[targetIdx]!.spool_id === spoolObj.id
                ? curSlots[targetIdx]!.assigned_at : new Date().toISOString(),
              manual_lock: false,
            };
            spoolsChanged = true;
          }
        };

        if (parsed.trays.length > 0) {
          const occupiedSpoolIds = new Set<number>();
          for (const sl of curSlots) {
            const sid = sl.spool?.id ?? sl.spool_id;
            if (typeof sid === "number") occupiedSpoolIds.add(sid);
          }

          // Pass 1: RFID trays (exact tag_uid / tray_uuid / manual-to-RFID auto-bind / auto-create)
          for (const tr of parsed.trays) {
            if (!tr.is_rfid || st.settings.ignore_ams_rfid) continue;
            const slotIdx = curSlots.findIndex((sl) => sl.ams_id === tr.ams_id && sl.slot_id === tr.slot_id);
            if (slotIdx < 0 || curSlots[slotIdx]?.manual_lock) continue;

            const existingSlotSpoolId =
              slotIdx >= 0 ? curSlots[slotIdx]?.spool?.id ?? curSlots[slotIdx]?.spool_id ?? null : null;
            const matchesTag = (sp: Spool) => [tr.tag_uid, tr.tray_uuid].some(id =>
              id.length >= 8 && !/^0+$/.test(id) &&
              [sp.tag_uid, sp.tray_uuid].some(value => value?.trim().toUpperCase() === id.toUpperCase()));
            if (st.archivedSpools?.some(matchesTag) && (lite || !curSpools.some(matchesTag))) continue;
            if (lite && tr.ams_id === 0) {
              const matches = curSpools.filter(matchesTag);
              const sp = matches[0], target = curSlots[slotIdx]!;
              if (!sp || matches.length !== 1 || sp.other_mount || target.dryer_feed?.active ||
                  slotIssue({...target, spool:sp}) || curSlots.some(sl => sl !== target &&
                    (sl.spool?.id === sp.id && sl.manual_lock || sl.live_tray?.present &&
                     [tag(sl.live_tray.tag_uid),tag(sl.live_tray.tray_uuid)].some(id => id &&
                       [tag(tr.tag_uid),tag(tr.tray_uuid)].includes(id))))) continue;
              occupiedSpoolIds.add(sp.id);
              assignSpoolToSlot(slotIdx,sp);
              continue;
            }
            const available = curSpools.filter(sp => sp.id === existingSlotSpoolId ||
              !occupiedSpoolIds.has(sp.id) || matchesTag(sp));
            const decision = matchOrCreateBambuRfidSpool(available, existingSlotSpoolId, tr);

            // A tag seen in another bay must never move a manually locked spool.
            if (decision.action !== "create_new" && curSlots.some(
              (slot) => slot.manual_lock && (slot.spool?.id ?? slot.spool_id) === decision.spool_id,
            )) continue;

            if (decision.action === "create_new" && st.settings.auto_create_rfid_spools !== false) {
              const tempId = temporaryIdAllocator(curSpools)();
              const created: Spool = { id: tempId, ...decision.draft };
              try {
                savePendingOps([...requirePendingOps(),
                  newPendingOp("spool_create", {
                    client_temp_id: tempId, spool_data: { ...decision.draft, _auto_rfid: true },
                  }),
                  newPendingOp("slot", {
                    printer_serial: st.dashboard?.printer_config?.serial_number,
                    ams_id: tr.ams_id, slot_id: tr.slot_id, spool_id: tempId,
                  }),
                ]);
              } catch {
                st.addToast(st.t("set.storage_error"), "error");
                continue;
              }
              curSpools.unshift(created);
              spoolsChanged = true;
              occupiedSpoolIds.add(tempId);
              assignSpoolToSlot(slotIdx, created);
            } else if (decision.action === "bind_existing") {
              const spIdx = curSpools.findIndex((sp) => sp.id === decision.spool_id);
              if (spIdx >= 0 && curSpools[spIdx]) {
                const updated: Spool = {
                  ...curSpools[spIdx]!,
                  tag_uid: decision.tag_uid,
                  tray_uuid: tr.tray_uuid && !/^0+$/.test(tr.tray_uuid) ? tr.tray_uuid : "",
                  color_name: decision.color_name,
                  is_rfid: true,
                };
                curSpools[spIdx] = updated;
                spoolsChanged = true;
                occupiedSpoolIds.add(updated.id);
                assignSpoolToSlot(slotIdx, updated);
              }
            } else if (decision.action === "match_existing") {
              const matched = curSpools.find((sp) => sp.id === decision.spool_id);
              if (matched) {
                occupiedSpoolIds.add(matched.id);
                assignSpoolToSlot(slotIdx, matched);
              }
            }
          }

          // Pass 2: Non-RFID trays (3rd-party filaments configured in Bambu Studio/Handy -> auto-match by material + color)
          for (const tr of parsed.trays) {
            if (tr.is_rfid || (lite && tr.ams_id === 0)) continue;
            const slotIdx = curSlots.findIndex((sl) => sl.ams_id === tr.ams_id && sl.slot_id === tr.slot_id);
            if (slotIdx < 0 || curSlots[slotIdx]?.manual_lock || curSlots[slotIdx]?.spool) continue;
            const matched = findBestNonRfidSpoolMatch(curSpools, occupiedSpoolIds, tr.tray_type, tr.tray_color);
            if (matched) {
              occupiedSpoolIds.add(matched.id);
              assignSpoolToSlot(slotIdx, matched);
            }
          }
        }

        const freshJob = (changedTask || changedId || ["FINISH", "FAILED", "IDLE"].includes(prevState))
          && ["PREPARE", "RUNNING", "PAUSE"].includes(parsed.livePatch.gcode_state ?? "");
        const nextLive: LivePrinterState = {
          ...st.live,
          ...(freshJob ? {
            active_tray:null, plate_idx:undefined, skipped_ids:undefined, progress_pct: 0, current_layer: 0, total_layers: 0, remaining_minutes: 0,
            plate_needs_clearing: false, subtask_name: "", subtask_id: "", task_id: "", cover_url: "",
          } : {}),
          ...parsed.livePatch,
        };
        const nextStateRaw = String(nextLive.gcode_state || "").toUpperCase();
        // A Bambu printer can occasionally jump directly RUNNING/PAUSE (98-100% or last layer) -> IDLE
        // without delivering the brief FINISH frame. Treat near-complete IDLE transitions as FINISH.
        const inferredFinishOnIdle =
          ["RUNNING", "PAUSE"].includes(prevState) &&
          nextStateRaw === "IDLE" &&
          (st.live.progress_pct >= 98 ||
            (st.live.total_layers > 0 && st.live.current_layer >= st.live.total_layers && st.live.progress_pct >= 90) ||
            (st.live.progress_pct >= 95 && (nextLive.nozzle_target || 0) <= 0.1 && (nextLive.bed_target || 0) <= 0.1));
        if (inferredFinishOnIdle) {
          nextLive.gcode_state = "FINISH";
          nextLive.progress_pct = 100;
        }
        const nextState = String(nextLive.gcode_state || "").toUpperCase();
        // A new PREPARE may still contain the previous job's last counters.
        if (nextState === "PREPARE") {
          if (nextLive.progress_pct >= 99) nextLive.progress_pct = 0;
          if (!nextLive.progress_pct && nextLive.current_layer > 1) nextLive.current_layer = 0;
        }
        const terminal = ["FINISH", "FAILED", "IDLE"].includes(nextState);
        if (terminal) nextLive.remaining_minutes = 0;
        if (nextState === "FINISH") nextLive.progress_pct = 100;

        // Track bed cooldown start temp and progress % (matches PC & Android lock-screen bar)
        const effCoolTarget = Math.max(
          20,
          Math.min(65, Number(nextLive.bed_cooldown_target ?? st.settings.bed_cooled_temp_c ?? 35)),
        );
        if (["RUNNING", "PREPARE", "PAUSE"].includes(nextState)) {
          if (nextLive.bed_temp > (nextLive.bed_cooldown_start_temp || 0)) {
            nextLive.bed_cooldown_start_temp = nextLive.bed_temp;
          }
          if (nextState === "RUNNING" || nextState === "PREPARE") {
            nextLive.bed_cooldown_armed = false;
            nextLive.bed_cooldown_waiting = false;
            nextLive.bed_cooldown_watch = false;
            nextLive.bed_cooldown_progress_pct = 0;
          }
        } else if (nextLive.bed_temp > 0) {
          const peakStart = Math.max(
            Number(nextLive.bed_cooldown_start_temp || 0),
            Number(st.live.bed_temp || 0),
            Number(nextLive.bed_temp || 0),
            effCoolTarget + 5,
          );
          nextLive.bed_cooldown_target = effCoolTarget;
          nextLive.bed_cooldown_start_temp = Math.round(peakStart * 10) / 10;
          if (nextLive.bed_temp <= effCoolTarget) {
            nextLive.bed_cooldown_progress_pct = 100;
          } else {
            const span = Math.max(5, peakStart - effCoolTarget);
            nextLive.bed_cooldown_progress_pct = Math.max(
              0,
              Math.min(99, Math.round(((peakStart - nextLive.bed_temp) / span) * 100)),
            );
          }
        }
        if (st.transportMode === "android_standalone") {
          const { amsId, slotId } = resolveTrayNowToSlot(nextLive.active_tray);
          nextLive.active_print_filament = (nextState === "RUNNING" || nextState === "PAUSE" || nextState === "PREPARE") && amsId !== null
            ? computeStandaloneActiveSpoolInfo({
                task: freshJob || changedId || changedTask ? null : st.lastCloudTask,
                carry: freshJob ? null : st.live.active_print_filament,
                serial: st.dashboard?.printer_config?.serial_number,
                printerId: st.dashboard?.printer_config?.id,
                subtaskId: nextLive.subtask_id, taskId: nextLive.task_id,
                progressPct: nextLive.progress_pct, preparing: nextLive.gcode_state === "PREPARE" || (nextLive.current_layer === 0 && nextLive.total_layers > 0),
                activeAmsId: amsId, activeSlotId: slotId,
                slots: curSlots, spools: curSpools,
                settings: st.settings,
              })
            : null;
          // Carry a PC-derived schedule through a LAN outage, never across jobs.
          // Recompute the position from the latest remaining time instead of
          // replaying an exact countdown from the previous layer.
          const plan = st.live.active_print_filament?.next_color_change;
          if (!freshJob && !terminal && nextLive.active_print_filament && plan?.schedule?.length && st.live.subtask_name &&
              st.live.subtask_name === nextLive.subtask_name) {
            const prevMinutes = st.live.remaining_minutes;
            const slicerNow = nextState === "PREPARE" || nextLive.current_layer <= 0
              ? (plan.total_min || plan.slicer_rem_cur || nextLive.remaining_minutes)
              : (plan.slicer_rem_cur && prevMinutes > 0
                ? plan.slicer_rem_cur * nextLive.remaining_minutes / prevMinutes
                : nextLive.remaining_minutes / (plan.time_factor || 1));
            nextLive.active_print_filament = {
              ...nextLive.active_print_filament,
              next_color_change: { ...plan, minutes: null, slicer_rem_cur: slicerNow },
            };
          }
        }

        if (freshJob || changedId || changedTask) nextLive.slot_forecasts = null;
        nextLive.slot_forecasts = phoneForecasts(nextLive, st.dashboard?.printer_config, curSlots, st.settings,
          freshJob || changedId || changedTask ? null : st.lastCloudTask);
        alignActive(nextLive);
        set({
          live: nextLive,
          ...(nextState === "FINISH" && prevState !== "FINISH" ? {
            prints: closeObservedJob(st.prints, st.dashboard?.printer_config?.id, nextLive, nextLive.last_report_ms),
          } : {}),
          ...(terminal || freshJob ? { lastCloudTask: null } : {}),
          ...(spoolsChanged ? { spools: curSpools, slots: curSlots, pendingOpsCount: loadPendingOps().length } : telemetryChanged ? { slots: curSlots } : {}),
        } as Partial<T>);

        // Native Android alerts (print finished/failed, filament runout shortage, bed cooldown reached)
        if (st.transportMode === "android_standalone") {
          const nb = getNativeBridge();
          const notifyLocal = (title: string, body: string) => {
            try {
              if (nb && typeof nb.notifyUser === "function") {
                nb.notifyUser(title, body);
              }
              if (nb && typeof nb.vibrateShort === "function") {
                nb.vibrateShort();
              }
            } catch {
              // ignore notification errors
            }
            if (st.settings.voice_tts_enabled && typeof window !== "undefined" && "speechSynthesis" in window) {
              try {
                const u = new SpeechSynthesisUtterance(`${title}. ${body}`);
                u.lang = st.settings.language === "pl" ? "pl-PL" : "en-US";
                window.speechSynthesis.speak(u);
              } catch {
                // ignore TTS errors
              }
            }
          };

          const jobTitle = nextLive.subtask_name || st.dashboard?.printer_config?.name || st.t("work.print");
          const justFinished =
            (["RUNNING", "PAUSE", "PREPARE", "OFFLINE"].includes(prevState) && nextState === "FINISH") ||
            inferredFinishOnIdle;
          const coolTarget = effCoolTarget;
          if (justFinished) {
            const shouldArmCool = nextLive.bed_temp > coolTarget;
            const startC = Math.max(
              Number(nextLive.bed_cooldown_start_temp || 0),
              Number(nextLive.bed_temp || 0),
              coolTarget + 5,
            );
            set((cur) => ({
              live: {
                ...cur.live,
                plate_needs_clearing: true,
                bed_cooldown_armed: shouldArmCool,
                bed_cooldown_waiting: shouldArmCool,
                bed_cooldown_watch: shouldArmCool,
                bed_cooldown_target: coolTarget,
                bed_cooldown_start_temp: Math.round(startC * 10) / 10,
                bed_cooldown_progress_pct: shouldArmCool ? (nextLive.bed_cooldown_progress_pct ?? 0) : 100,
              },
            }) as Partial<T>);
            if (shouldArmCool && nb && typeof nb.syncBedCooldown === "function") {
              try {
                nb.syncBedCooldown(true, coolTarget, startC);
              } catch {
                // ignore bridge error
              }
            }
            if (prevState !== "OFFLINE" || inferredFinishOnIdle) {
              notifyLocal(st.t("notif.print_finished_title"), jobTitle);
            }
          } else if (["RUNNING", "PAUSE"].includes(prevState) && nextState === "FAILED") {
            notifyLocal(st.t("notif.print_failed_title"), jobTitle);
          }

          if (
            nextState === "RUNNING" &&
            !nextLive.slot_forecasts && nextLive.active_print_filament?.risk_level === "shortage" &&
            !nextLive.active_print_filament?.backup_covered &&
            st.live.active_print_filament?.risk_level !== "shortage"
          ) {
            const spName = nextLive.active_print_filament.spool_name || "";
            const deficit = Math.round(
              nextLive.active_print_filament.shortfall_g ??
                Math.abs(nextLive.active_print_filament.after_print_g ?? 0),
            );
            notifyLocal(
              st.t("notif.runout_title"),
              `${spName ? `${spName} — ` : ""}${st.t("notif.runout_body")} (-${deficit} g)`,
            );
          }

          if (
            st.live.bed_cooldown_armed &&
            parsed.livePatch.bed_temp !== undefined &&
            nextLive.bed_temp > 0 &&
            nextLive.bed_temp <= coolTarget &&
            terminal
          ) {
            set((cur) => ({
              live: {
                ...cur.live,
                bed_cooldown_armed: false,
                bed_cooldown_waiting: false,
                bed_cooldown_watch: false,
                bed_cooldown_progress_pct: 100,
              },
            }) as Partial<T>);
            get().persistSnapshot();
            notifyLocal(
              st.t("dash.cooldown_watch"),
              `${Math.round(nextLive.bed_temp)}°C ≤ ${coolTarget}°C`,
            );
          }

          if (spoolsChanged || prevState !== nextState || justFinished) get().persistSnapshot(terminal);

          if (st.cloudSession?.token && st.settings.cloud_sync_enabled !== false) {
            if (prevState !== "PREPARE" && nextState === "PREPARE") {
              set({ lastCloudTask: null } as Partial<T>);
              setTimeout(() => void get().syncBambuCloudStandalone(), 4000);
              setTimeout(() => void get().syncBambuCloudStandalone(), 15000);
            } else if (!["RUNNING", "PAUSE"].includes(prevState) && nextState === "RUNNING") {
              if (prevState !== "PREPARE" || freshJob) {
                set({ lastCloudTask: null } as Partial<T>);
              }
              setTimeout(() => void get().syncBambuCloudStandalone(), 6000);
              setTimeout(() => void get().syncBambuCloudStandalone(), 22000);
            } else if (justFinished || (["RUNNING", "PAUSE"].includes(prevState) && nextState === "FAILED")) {
              setTimeout(() => void get().syncBambuCloudStandalone(), 8000);
            }
          }
        }
      } catch {
        // ignore malformed MQTT frame
      }
      break;
    }
    case "qr_scanned": {
      void st.claimQrPairing(ev.raw);
      break;
    }
    case "wifi_auto_sync": {
      void st.refreshAll(true);
      break;
    }
    case "lock_bar_status": {
      st.addToast(
        ev.active ? st.t("set.android_lockbar_preview") : st.t("set.android_lockbar_stop"),
        ev.active ? "success" : "info",
      );
      break;
    }
    case "export_result": {
      if (!ev.ok && ev.detail === "File save cancelled") break;
      st.addToast(ev.ok ? st.t("work.backupSaved") : st.t("work.exportFail"), ev.ok ? "success" : "error");
      break;
    }
    case "backup_restored": {
      if (st.backupFile === null) set({ backupFile: ev.json } as Partial<T>);
      break;
    }
    default:
      break;
  }
}
