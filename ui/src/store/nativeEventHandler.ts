import type {
  AppSettings,
  DashboardPayload,
  LivePrinterState,
  SlotView,
  Spool,
  TabId,
  TransportMode,
} from "../types/domain";
import type { I18nKey } from "../i18n";
import { getNativeBridge, mapLegacyTabName, type BufferedNativeEvent } from "../platform/androidBridge";
import { enqueuePendingOp, loadPendingOps } from "../platform/transport";
import { parseBambuMqttPayload } from "../standalone/mqttEngine";
import { matchOrCreateBambuRfidSpool } from "../standalone/rfidAutoAdd";
import { computeStandaloneActiveSpoolInfo, type CloudTaskPayload } from "../standalone/cloudSync";
import { findBestNonRfidSpoolMatch, type CloudSessionSnapshot, type PersistedSnapshot } from "./storeHelpers";

export interface NativeEventStoreContext {
  activeTab: TabId;
  qrScannerOpen: boolean;
  transportMode: TransportMode;
  dashboard: DashboardPayload | null;
  live: LivePrinterState;
  spools: Spool[];
  slots: SlotView[];
  settings: AppSettings;
  cloudSession: CloudSessionSnapshot | null;
  lastCloudTask: CloudTaskPayload | null;
  pendingOpsCount: number;
  t: (key: I18nKey) => string;
  addToast: (text: string, kind?: "success" | "error" | "info") => void;
  persistSnapshot: () => void;
  claimQrPairing: (rawQrOrUrl: string) => Promise<boolean>;
  refreshAll: (silent?: boolean) => Promise<void>;
  syncBambuCloudStandalone: () => Promise<boolean>;
  hydrateFromBundle: (bundle: PersistedSnapshot, opts?: { persist?: boolean; startMqtt?: boolean }) => void;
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
    case "open_qr_scanner": {
      set({ activeTab: "settings", qrScannerOpen: true } as Partial<T>);
      break;
    }
    case "flush_persist": {
      st.persistSnapshot();
      break;
    }
    case "mqtt_status": {
      set((s) => ({
        live: { ...s.live, mqtt_connected: ev.connected, online: ev.connected || s.live.online },
      }) as Partial<T>);
      break;
    }
    case "cloud_auth_failed": {
      set((s) => ({
        live: { ...s.live, cloud_session_expired: true, cloud_session_error: ev.reason },
      }) as Partial<T>);
      break;
    }
    case "mqtt_message": {
      try {
        const json = JSON.parse(ev.payload) as unknown;
        const parsed = parseBambuMqttPayload(json);
        if (!parsed) return;

        const curSpools = [...st.spools];
        const curSlots = [...st.slots];
        let spoolsChanged = false;

        const assignSpoolToSlot = (targetIdx: number, spoolObj: Spool) => {
          if (targetIdx < 0 || !curSlots[targetIdx]) return;
          for (let j = 0; j < curSlots.length; j++) {
            if (j !== targetIdx && (curSlots[j]?.spool_id === spoolObj.id || curSlots[j]?.spool?.id === spoolObj.id)) {
              curSlots[j] = { ...curSlots[j]!, spool: null, spool_id: null };
              spoolsChanged = true;
            }
          }
          if (curSlots[targetIdx]!.spool_id !== spoolObj.id || curSlots[targetIdx]!.spool?.id !== spoolObj.id) {
            curSlots[targetIdx] = {
              ...curSlots[targetIdx]!,
              spool: spoolObj,
              spool_id: spoolObj.id,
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
            const decision = matchOrCreateBambuRfidSpool(curSpools, existingSlotSpoolId, tr);

            // A tag seen in another bay must never move a manually locked spool.
            if (decision.action !== "create_new" && curSlots.some(
              (slot) => slot.manual_lock && (slot.spool?.id ?? slot.spool_id) === decision.spool_id,
            )) continue;

            if (decision.action === "create_new" && st.settings.auto_create_rfid_spools !== false) {
              const tempId = -Math.floor((Date.now() % 1000000) + slotIdx + 1);
              const created: Spool = { id: tempId, ...decision.draft };
              curSpools.unshift(created);
              enqueuePendingOp("spool_create", {
                client_temp_id: tempId,
                spool_data: { ...decision.draft, _auto_rfid: true },
              });
              enqueuePendingOp("slot", {
                printer_serial: st.dashboard?.printer_config?.serial_number,
                ams_id: tr.ams_id,
                slot_id: tr.slot_id,
                spool_id: tempId,
              });
              spoolsChanged = true;
              occupiedSpoolIds.add(tempId);
              assignSpoolToSlot(slotIdx, created);
            } else if (decision.action === "bind_existing") {
              const spIdx = curSpools.findIndex((sp) => sp.id === decision.spool_id);
              if (spIdx >= 0 && curSpools[spIdx]) {
                const updated: Spool = {
                  ...curSpools[spIdx]!,
                  tag_uid: decision.tag_uid,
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
            if (tr.is_rfid) continue;
            const slotIdx = curSlots.findIndex((sl) => sl.ams_id === tr.ams_id && sl.slot_id === tr.slot_id);
            if (slotIdx < 0 || curSlots[slotIdx]?.manual_lock || curSlots[slotIdx]?.spool) continue;
            const matched = findBestNonRfidSpoolMatch(curSpools, occupiedSpoolIds, tr.tray_type, tr.tray_color);
            if (matched) {
              occupiedSpoolIds.add(matched.id);
              assignSpoolToSlot(slotIdx, matched);
            }
          }
        }

        const prevState = String(st.live.gcode_state || "").toUpperCase();
        const nextLive: LivePrinterState = { ...st.live, ...parsed.livePatch };
        const nextState = String(nextLive.gcode_state || "").toUpperCase();
        if (
          st.transportMode === "android_standalone" &&
          (nextState === "RUNNING" || nextState === "PAUSE")
        ) {
          const activeInfo = computeStandaloneActiveSpoolInfo({
            task: st.lastCloudTask,
            progressPct: nextLive.progress_pct,
            activeAmsId: parsed.activeAmsId,
            activeSlotId: parsed.activeSlotId,
            slots: curSlots,
            spools: curSpools,
          });
          if (activeInfo) {
            nextLive.active_print_filament = activeInfo;
          }
        }

        set({
          live: nextLive,
          ...(spoolsChanged ? { spools: curSpools, slots: curSlots, pendingOpsCount: loadPendingOps().length } : {}),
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

          const jobTitle = nextLive.subtask_name || st.dashboard?.printer_config?.name || "3D Print";
          if (prevState === "RUNNING" && nextState === "FINISH") {
            set((cur) => ({ live: { ...cur.live, plate_needs_clearing: true } }) as Partial<T>);
            notifyLocal(st.t("notif.print_finished_title"), jobTitle);
          } else if (prevState === "RUNNING" && nextState === "FAILED") {
            notifyLocal(st.t("notif.print_failed_title"), jobTitle);
          }

          if (
            nextState === "RUNNING" &&
            nextLive.active_print_filament?.risk_level === "shortage" &&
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

          const coolTarget = Number(st.settings.bed_cooled_temp_c || 39);
          if (
            st.live.bed_cooldown_armed &&
            nextLive.bed_temp > 0 &&
            nextLive.bed_temp <= coolTarget &&
            nextState !== "RUNNING"
          ) {
            set((cur) => ({ live: { ...cur.live, bed_cooldown_armed: false } }) as Partial<T>);
            notifyLocal(
              st.t("dash.cooldown_watch"),
              `${Math.round(nextLive.bed_temp)}°C ≤ ${coolTarget}°C`,
            );
          }

          if (st.cloudSession?.token) {
            if (prevState !== "RUNNING" && nextState === "RUNNING") {
              set({ lastCloudTask: null } as Partial<T>);
              setTimeout(() => void get().syncBambuCloudStandalone(), 6000);
              setTimeout(() => void get().syncBambuCloudStandalone(), 22000);
            } else if (prevState === "RUNNING" && (nextState === "FINISH" || nextState === "FAILED")) {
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
      st.addToast(ev.ok ? ev.detail || "Backup exported" : ev.detail || "Export failed", ev.ok ? "success" : "error");
      break;
    }
    case "backup_restored": {
      try {
        const parsed = JSON.parse(ev.json) as PersistedSnapshot;
        if (parsed && (Array.isArray(parsed.spools) || Array.isArray(parsed.prints))) {
          st.hydrateFromBundle(parsed, { persist: true, startMqtt: true });
          st.addToast("Backup restored", "success");
        } else {
          st.addToast("Invalid backup JSON", "error");
        }
      } catch {
        st.addToast("Invalid backup JSON", "error");
      }
      break;
    }
    default:
      break;
  }
}
