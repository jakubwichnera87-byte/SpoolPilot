import { alignActive, phoneForecasts } from "../standalone/slotForecast";
import { materialConflict } from "../standalone/slotCheck";
import { newSpoolIdentity } from "../standalone/spoolLabels";
import { editService, type ServiceDraft } from "../standalone/serviceHistory";
import { appendNote } from "../standalone/sync";
import { delivery, orderParts, splitOrder } from "../standalone/restock";
import { dryerClock } from "../standalone/dryer";
import { fullRollTare, weightSnapshot } from "../standalone/weighSeries";
import { beforeLastWeigh, manualRecord, type ManualPrint } from "../standalone/manualPrint";
import { annotateUsage, historyLinkPayload } from "../standalone/spoolHistory";
import { applyStandaloneDryerBypassMqtt } from "../standalone/mqttCommands";
import type {
  AppSettings,
  DashboardPayload,
  DryingLog,
  LivePrinterState,
  MaintenanceItem,
  MaintenanceLog,
  PrintJob,
  PrinterConfig,
  RepairPreviewResponse,
  ShoppingItem,
  SlotView,
  Spool,
} from "../types/domain";
import { getNativeBridge } from "../platform/androidBridge";
import { enqueuePendingOp, loadPendingOps, requirePendingOps, newPendingOp, savePendingOps, temporaryIdAllocator, type PairingConfig } from "../platform/transport";
import { agreedNozzle, wasteForMaterial, round2, roundDecimal, computeSelfCalibratedWastePct, gramsSinceWeigh, materialKey, type EmaCalibrationResult } from "../standalone/accountingLocal";
import {
  DEFAULT_LIVE,
  computeStatsFromPrints,
  hydrateSlotSpools,
  maybeStartAndroidMqtt,
  type CloudSessionSnapshot,
} from "./storeHelpers";

function cancelLocalShoppingAdd(itemId: number, replacements: ReturnType<typeof newPendingOp>[] = []) {
  const kept = requirePendingOps().filter(op => op.kind !== "shop_add" || op.payload?.client_temp_id !== itemId);
  // One durable write so a failed multi-roll purchase never queues a partial order.
  savePendingOps([...kept, ...replacements]);
}

function detachSpool(s: OfflineSliceState, id: number) {
  const slots = s.slots.map(sl => sl.spool_id === id || sl.spool?.id === id
    ? { ...sl, spool_id: null, spool: null, manual_lock: false } : sl);
  const live = s.live.active_print_filament?.spool_id === id ? { ...s.live, active_print_filament: null } : s.live;
  return { slots, live, dashboard: s.dashboard && {
    ...s.dashboard, slots, printer: live, active_print_filament: live.active_print_filament ?? null,
  } };
}

export interface OfflineSliceState {
  dashboard: DashboardPayload | null;
  live: LivePrinterState;
  spools: Spool[];
  archivedSpools: Spool[];
  slots: SlotView[];
  prints: PrintJob[];
  totalPrintsCount: number;
  deletedCloudTaskIds: string[];
  maintenance: MaintenanceItem[];
  maintenanceLogs: MaintenanceLog[];
  shoppingItems: ShoppingItem[];
  dryingLogs: DryingLog[];
  settings: AppSettings;
  cloudSession: CloudSessionSnapshot | null;
  pairing: PairingConfig;
  pendingOpsCount: number;
  persistSnapshot: (synchronous?: boolean) => void;
}

function measuredSettings(st: OfflineSliceState, target: Spool, measuredRem: number, prevTheoretical: number, sampleGrams: number) {
  const mixed = st.prints.some(job => (!target.last_weighed_at || !job.completed_at ||
    job.completed_at >= target.last_weighed_at) && job.slot_breakdown?.some(row =>
      (row.spool_id ?? row.history_spool_id) === target.id && materialConflict(row.filament_type,target.material)));
  let calRes: EmaCalibrationResult | null = null;
  let nextSettings = st.settings;
  if (!mixed && st.settings.auto_calibrate_waste_factor !== false && st.settings.per_nozzle_calibration !== false) {
    const sizes = new Set<number | null>();
    let sum = 0;
    for (const job of st.prints) {
      if (!job.grams_deducted || beforeLastWeigh(job.completed_at ?? undefined, target.last_weighed_at)) continue;
      for (const row of job.slot_breakdown ?? []) {
        if (row.spool_id !== target.id || !(row.grams > 0)) continue;
        sum += row.grams;
        sizes.add(row.nozzle_mm === null ? null : agreedNozzle(row.nozzle_mm, job.settings?.nozzle));
      }
    }
    const nozzle = sizes.size === 1 && Math.abs(sum - sampleGrams) <= .05 ? [...sizes][0] : null;
    const perMaterial = st.settings.per_material_calibration !== false;
    const factors = st.settings.material_waste_factors;
    const current = wasteForMaterial(st.settings.waste_multiplier_pct, factors, target.material,
      target.subtype, nozzle, perMaterial).waste_multiplier_pct;
    calRes = computeSelfCalibratedWastePct(current, prevTheoretical, measuredRem, sampleGrams);
    if (!nozzle && calRes.updated) {
      calRes = {...calRes, updated:false, new_waste_pct:current,
        reason:[...sizes].filter(Boolean).length > 1 ? "mixed_nozzles" : "unknown_nozzle"};
    } else if (nozzle && calRes.updated) {
      const key = (perMaterial ? materialKey(target.material,target.subtype) : "*") + " @" + nozzle.toFixed(1);
      calRes.nozzle_mm = nozzle;
      nextSettings = {...st.settings, waste_calibration_samples:(st.settings.waste_calibration_samples || 0)+1,
        waste_last_drift_g:calRes.drift_g, waste_last_calibrated_at:new Date().toISOString(),
        material_waste_factors:{...factors,[key]:{waste_pct:calRes.new_waste_pct,samples:(factors?.[key]?.samples || 0)+1}}};
    }
  } else if (!mixed && st.settings.auto_calibrate_waste_factor !== false) {
    calRes = computeSelfCalibratedWastePct(
      st.settings.waste_multiplier_pct,
      prevTheoretical,
      measuredRem,
      sampleGrams,
    );
    if (calRes.updated) {
      nextSettings = {
        ...st.settings,
        waste_multiplier_pct: calRes.new_waste_pct,
        waste_calibration_samples: Number(st.settings.waste_calibration_samples || 0) + 1,
        waste_last_drift_g: calRes.drift_g,
        waste_last_calibrated_at: new Date().toISOString(),
      };
      if (st.settings.per_material_calibration) {
        const key = materialKey(target.material, target.subtype);
        const factors = st.settings.material_waste_factors;
        const prev = factors?.[key];
        const local = computeSelfCalibratedWastePct(
          prev?.waste_pct ?? (st.settings.waste_multiplier_pct ?? 2),
          prevTheoretical, measuredRem, sampleGrams,
        );
        nextSettings.material_waste_factors = {
          ...factors,
          [key]: { waste_pct: local.new_waste_pct, samples: Number(prev?.samples || 0) + 1 },
        };
      }
    }
  }

  return { nextSettings, calRes, mixed };
}

export interface OfflineActions {
  applyLocalSpoolCreate: (draft: Omit<Spool, "id" | "remaining_g" | "weight_used" | "is_rfid" | "archived">) => Spool;
  applyLocalSpoolUpdate: (spoolId: number, patch: Partial<Spool>) => void;
  applyLocalSpoolWeigh: (spoolId: number, grossWeightG: number, receipt?: string, coreWeight?: number) => EmaCalibrationResult | null;
  calibrateFullSpool: (spoolId: number, grossWeightG: number, receipt: string) => void;
  applyLocalSpoolFinish: (spoolId: number) => EmaCalibrationResult | null;
  applyLocalSpoolRestore: (spoolId: number) => void;
  applyLocalSpoolDelete: (spoolId: number, permanent?: boolean) => void;
  applyLocalSlotAssign: (
    amsId: number,
    slotId: number,
    spoolId: number | null,
    manualLock?: boolean,
    link?: {link_tag:string;link_uuid:string},
    dryerFeed?: boolean,
  ) => { lanHardwareOverride?: boolean; lanRfidRestored?: boolean } | void;
  applyLocalDryerStart: (spoolId: number, durationHours: number, tempC: number) => void;
  applyLocalDryerStop: (spoolId: number, complete?: boolean) => void;
  applyLocalRecordDrying: (spoolId: number, durationHours: number, tempC: number) => void;
  applyLocalDrySnooze: (spoolId: number, days: number) => void;
  linkLocalHistory: (job: PrintJob, index: number, spool?: Spool) => void;
  setLocalFavorite: (job: PrintJob, value: boolean) => void;
  addLocalPrintNote: (job: PrintJob, text: string, receipt: string) => void;
  addLocalPrint: (draft: ManualPrint, operationId?: string) => void;
  applyLocalDeletePrint: (printId: number) => void;
  saveLocalService: (draft: ServiceDraft, existing: number | undefined, receipt: string) => void;
  applyLocalPerformMaint: (maintId: number, notes?: string, operationId?: string) => void;
  applyLocalShopAdd: (draft: {
    brand: string;
    material: string;
    subtype: string;
    color_name: string;
    rgba: string;
    quantity: number;
    refill_qty?: number;
    receipt?: string;
    is_refill?: boolean;
    label_weight?: number;
    source_spool_id?: number;
    only_if_missing?: boolean;
    notes?: string;
  }) => void;
  applyLocalShopToStock: (itemId: number, received?: { spools: number; refills: number }) => void;
  applyLocalShopDelete: (itemId: number) => void;
  applyLocalRepair: (preview: RepairPreviewResponse) => void;
  applyLocalPrinterSave: (printer: Partial<PrinterConfig> & { serial_number: string; clear_lan?: boolean }) => void;
}

type StoreSet<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

export function createOfflineSlice<T extends OfflineSliceState>(
  set: StoreSet<T>,
  get: () => T,
): OfflineActions {
  return {
    applyLocalSpoolCreate: (draft) => {
      const tempId = temporaryIdAllocator([...get().spools, ...get().archivedSpools])();
      const labelW = Math.max(1, Number(draft.label_weight || 1000));
      const identity = newSpoolIdentity();
      const created: Spool = {
        ...draft,
        client_uuid: identity,
        id: tempId,
        weight_used: Number((draft as Partial<Spool>).weight_used ?? 0),
        created_at: new Date().toISOString(),
        remaining_g: (draft as Partial<Spool>).remaining_g ?? labelW,
        theoretical_remaining_g: (draft as Partial<Spool>).remaining_g ?? labelW,
        is_rfid: !!(draft.tag_uid || draft.tray_uuid),
        archived: false,
      };
      enqueuePendingOp("spool_create", {
        client_temp_id: tempId,
        spool_data: { ...draft, client_uuid: identity, ...(created.is_rfid && {_explicit_rfid:true}) },
      });
      set((s) => ({
        spools: [created, ...s.spools],
        pendingOpsCount: loadPendingOps().length,
      }) as Partial<T>);
      get().persistSnapshot();
      return created;
    },

    applyLocalSpoolUpdate: (spoolId, patch) => {
      enqueuePendingOp("spool_update", {
        spool_id: spoolId,
        spool_data: { ...patch },
      });
      set((s) => {
        const nextSpools = s.spools.map((sp) => {
          if (sp.id !== spoolId) return sp;
          const merged = { ...sp, ...patch };
          if (merged.drying && patch.dry_interval_days !== undefined) {
            merged.drying = { ...merged.drying, custom_interval_days: patch.dry_interval_days };
          }
          const labelW = Number(merged.label_weight || sp.label_weight || 1000);
          const used = Number(merged.weight_used || 0);
          if (Math.abs(labelW - used - (sp.label_weight - sp.weight_used)) >= 0.05) {
            merged.grams_used_since_last_weigh = 0;
            merged.last_weighed_at = new Date().toISOString();
          }
          const theoretical = roundDecimal(labelW - used, 1);
          return { ...merged, theoretical_remaining_g: theoretical, remaining_g: Math.max(0, theoretical) };
        });
        return {
          spools: nextSpools,
          slots: hydrateSlotSpools(s.slots, nextSpools),
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    calibrateFullSpool: (spoolId, grossWeightG, receipt) => {
      const current = get().spools.find(sp => sp.id === spoolId && !sp.archived);
      if (!current) throw new Error("Missing roll");
      const tare = fullRollTare(current.label_weight, grossWeightG);
      if (tare === null) throw new Error("Invalid tare");
      const pending = requirePendingOps();
      if (pending.some(row => row.id === receipt)) return;
      const op = newPendingOp("spool_tare", {
        spool_id: spoolId, gross_weight_g: grossWeightG, spool_data: weightSnapshot(current),
      });
      op.id = receipt;
      savePendingOps([...pending, op]);
      set(s => {
        const spools = s.spools.map(sp => sp.id !== spoolId ? sp : {
          ...sp, core_weight: tare, weight_used: 0, grams_used_since_last_weigh: 0, last_weighed_at: op.ts,
          remaining_g: sp.label_weight, theoretical_remaining_g: sp.label_weight,
        });
        return { spools, slots: hydrateSlotSpools(s.slots, spools), pendingOpsCount: pending.length + 1 } as Partial<T>;
      });
      get().persistSnapshot();
    },

    applyLocalSpoolWeigh: (spoolId, grossWeightG, receipt, coreWeight) => {
      const st = get();
      const target = st.spools.find((sp) => sp.id === spoolId);
      if (!target || !Number.isFinite(grossWeightG) || grossWeightG < 0 || grossWeightG > 50000) return null;

      const core = Number(coreWeight ?? target.core_weight ?? 250);
      if (!Number.isFinite(core) || core < 0 || core > 10000) throw new Error("Invalid tare");
      const measuredRem = Math.max(0, grossWeightG - core);
      const labelW = Math.max(1, Number(target.label_weight || 1000));
      const prevTheoretical = labelW - Number(target.weight_used || 0);
      const sampleGrams = gramsSinceWeigh(target);

      const { nextSettings, calRes } = measuredSettings(st,target,measuredRem,prevTheoretical,sampleGrams);
      const newLabel = measuredRem > labelW ? round2(measuredRem) : labelW;
      const newUsed = round2(Math.max(0, newLabel - measuredRem));
      const displayed = roundDecimal(newLabel - newUsed, 1);
      const op = newPendingOp("spool_weigh", { spool_id: spoolId, gross_weight_g: grossWeightG, core_weight_g: coreWeight });
      if (receipt) op.id = receipt;
      const pending = requirePendingOps();
      if (pending.some(row => row.id === op.id)) return null;
      savePendingOps([...pending, op]);
      set((s) => {
        const nextSpools = s.spools.map((sp) =>
          sp.id === spoolId
            ? {
                ...sp,
                core_weight: core,
                weight_used: newUsed,
                label_weight: newLabel,
                grams_used_since_last_weigh: 0,
                last_weighed_at: op.ts,
                remaining_g: displayed,
                theoretical_remaining_g: displayed,
              }
            : sp,
        );
        return {
          spools: nextSpools,
          slots: hydrateSlotSpools(s.slots, nextSpools),
          settings: nextSettings,
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
      return calRes;
    },

    applyLocalSpoolFinish: (spoolId) => {
      const st = get();
      const original = st.spools.find(sp => sp.id === spoolId);
      if (!original || original.archived) return null;
      if (["PREPARE","RUNNING","PAUSE"].includes(st.live.gcode_state) &&
          st.live.active_print_filament?.spool_id === spoolId) throw Error("Active print");
      const { nextSettings, calRes, mixed } = measuredSettings(st, original, 0,
        original.label_weight-original.weight_used, gramsSinceWeigh(original));
      const op = enqueuePendingOp("spool_finish", {
        spool_id: spoolId,
        skip_calibration: mixed,
        ...(original.cloud_spool_id ? { cloud_spool_id: original.cloud_spool_id } : {}),
      });
      set((s) => {
        const target = s.spools.find((sp) => sp.id === spoolId);
        if (!target) return { pendingOpsCount: loadPendingOps().length } as Partial<T>;
        const archivedItem: Spool = {
          ...target,
          archived: true,
          remaining_g: 0,
          weight_used: Math.max(target.label_weight, target.weight_used),
          grams_used_since_last_weigh: 0, last_weighed_at: op.ts, theoretical_remaining_g: 0,
          empty_undo: { op: op.id, used: original.weight_used, remaining: original.remaining_g,
            since:original.grams_used_since_last_weigh, weighed:original.last_weighed_at,
            stamp:nextSettings.waste_last_calibrated_at, previous: {
              waste_multiplier_pct:st.settings.waste_multiplier_pct, waste_calibration_samples:st.settings.waste_calibration_samples,
              waste_last_drift_g:st.settings.waste_last_drift_g, waste_last_calibrated_at:st.settings.waste_last_calibrated_at,
              material_waste_factors:st.settings.material_waste_factors,
            } },
        };
        const nextSpools = s.spools.filter((sp) => sp.id !== spoolId);
        return {
          spools: nextSpools,
          settings: nextSettings,
          archivedSpools: [archivedItem, ...s.archivedSpools.filter((sp) => sp.id !== spoolId)],
          ...detachSpool(s, spoolId),
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
      return calRes;
    },

    applyLocalSpoolRestore: (spoolId) => {
      const undo = get().archivedSpools.find(sp => sp.id === spoolId)?.empty_undo;
      const queue = requirePendingOps();
      const pending = undo && queue.some(o => o.id === undo.op && o.kind === "spool_finish") ? undo : null;
      if (pending) savePendingOps(queue.filter(o => o.id !== pending.op));
      else enqueuePendingOp("spool_restore", { spool_id: spoolId });
      set((s) => {
        const target = s.archivedSpools.find((sp) => sp.id === spoolId);
        if (!target) return { pendingOpsCount: loadPendingOps().length } as Partial<T>;
        const restored: Spool = { ...target, archived: false, empty_undo:undefined,
          ...(pending ? { weight_used:pending.used, remaining_g:pending.remaining, theoretical_remaining_g:target.label_weight-pending.used,
            grams_used_since_last_weigh:pending.since, last_weighed_at:pending.weighed } : {}) };
        const nextSpools = [restored, ...s.spools.filter((sp) => sp.id !== spoolId)];
        const nextArchived = s.archivedSpools.filter((sp) => sp.id !== spoolId);
        return {
          spools: nextSpools,
          archivedSpools: nextArchived,
          settings: pending && pending.stamp===s.settings.waste_last_calibrated_at ? { ...s.settings,...pending.previous } : s.settings,
          slots: hydrateSlotSpools(s.slots, nextSpools),
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    applyLocalSpoolDelete: (spoolId, permanent = false) => {
      const st = get();
      const activeTarget = st.spools.find((sp) => sp.id === spoolId);
      const archivedTarget = st.archivedSpools.find((sp) => sp.id === spoolId);
      const target = activeTarget ?? archivedTarget;
      const isPermanent = Boolean(permanent || (!activeTarget && archivedTarget));
      enqueuePendingOp("spool_delete", {
        spool_id: spoolId,
        permanent: isPermanent,
        ...(target?.cloud_spool_id ? { cloud_spool_id: target.cloud_spool_id } : {}),
      });
      set((s) => {
        const nextSpools = s.spools.filter((sp) => sp.id !== spoolId);
        const curActive = s.spools.find((sp) => sp.id === spoolId);
        const nextArchived = isPermanent
          ? s.archivedSpools.filter((sp) => sp.id !== spoolId)
          : curActive
            ? [
                {
                  ...curActive,
                  archived: true,
                  dryer_active: null,
                  drying_started_at: undefined,
                  drying_until: undefined,
                  drying_target_temp: undefined,
                },
                ...s.archivedSpools.filter((sp) => sp.id !== spoolId),
              ]
            : s.archivedSpools;
        return {
          spools: nextSpools,
          archivedSpools: nextArchived,
          ...detachSpool(s, spoolId),
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    applyLocalSlotAssign: (amsId, slotId, spoolId, manualLock = false, link, dryerFeed) => {
      const stateBefore = get();
      const current = spoolId ? stateBefore.spools.find(sp => sp.id === spoolId) : undefined;
      if (spoolId && !current) throw new Error("Missing spool");
      const isExt = amsId === 255 || amsId === 254;
      const effDryerFeed = !isExt && spoolId != null ? dryerFeed : undefined;
      const effManualLock = effDryerFeed === true ? true : manualLock;
      const effLink = effDryerFeed === true ? undefined : link;

      const prevSlot = stateBefore.slots.find((sl) => sl.ams_id === amsId && sl.slot_id === slotId);
      const wasBypassed = Boolean(prevSlot?.dryer_feed?.active);

      const prCfg = stateBefore.dashboard?.printer_config;
      const serial = String(prCfg?.serial_number || "").trim();
      const canLanWrite = Boolean(
        !isExt && serial && prCfg?.ip_address && prCfg?.access_code && stateBefore.live.online && stateBefore.live.lan_connected,
      );

      let lanHardwareOverride = false;
      let lanRfidRestored = false;
      let okRfid = false;
      let okFil = false;

      if (canLanWrite && effDryerFeed === true && current) {
        const mqttRes = applyStandaloneDryerBypassMqtt({
          serial,
          amsId,
          slotId,
          enable: true,
          spool: current,
        });
        okRfid = mqttRes.okRfid;
        okFil = mqttRes.okFilament;
        lanHardwareOverride = Boolean(okRfid || okFil);
      } else if (canLanWrite && wasBypassed && (spoolId == null || effDryerFeed === false)) {
        const otherBypassOnSameAms = stateBefore.slots.some(
          (sl) =>
            sl.ams_id === amsId &&
            sl.slot_id !== slotId &&
            Boolean(sl.dryer_feed?.active) &&
            !(current && (sl.spool_id === current.id || sl.spool?.id === current.id)),
        );
        const mqttRes = applyStandaloneDryerBypassMqtt({
          serial,
          amsId,
          slotId,
          enable: false,
          otherBypassOnSameAms,
        });
        lanRfidRestored = mqttRes.rfidRestored;
      }

      enqueuePendingOp("slot", {
        ...effLink,
        expected_owner_id: current?.other_mount?.printer_id ?? 0,
        printer_serial: prCfg?.serial_number,
        ams_id: amsId,
        slot_id: slotId,
        manual_lock: spoolId != null && effManualLock,
        ...(effDryerFeed !== undefined ? { dryer_feed: effDryerFeed } : {}),
        spool_id: spoolId ?? 0,
      });
      set((s) => {
        const chosen = current ? { ...current, other_mount: undefined,
          ...(effLink && {tag_uid:effLink.link_tag, tray_uuid:effLink.link_uuid, is_rfid:true}) } : null;
        const nextSlots = s.slots.map((sl) => {
          if (sl.ams_id === amsId && sl.slot_id === slotId) {
            const nextDryerFeed = !chosen
              ? null
              : effDryerFeed === true
                ? {
                    active: true,
                    mode: "dryer_feed",
                    dryer_spool_id: chosen.id,
                    lan_rfid_disabled: okRfid || Boolean(sl.dryer_feed?.lan_rfid_disabled),
                    lan_profile_pushed: okFil || Boolean(sl.dryer_feed?.lan_profile_pushed),
                  }
                : effDryerFeed === false
                  ? null
                  : sl.dryer_feed?.active
                    ? { ...sl.dryer_feed, dryer_spool_id: chosen.id }
                    : sl.dryer_feed ?? null;
            return { ...sl, spool_id: chosen ? chosen.id : null, spool: chosen, manual_lock: !!chosen && effManualLock,
              dryer_feed: nextDryerFeed,
              assigned_at: chosen && chosen.id !== (sl.spool_id ?? sl.spool?.id) ? new Date().toISOString() : sl.assigned_at };
          }
          if (chosen && (sl.spool_id === chosen.id || sl.spool?.id === chosen.id)) {
            return { ...sl, spool_id: null, spool: null, manual_lock: false, dryer_feed: null };
          }
          return sl;
        });
        const live = {...s.live};
        live.slot_forecasts = phoneForecasts(live,s.dashboard?.printer_config,nextSlots,s.settings);
        if (live.active_print_filament?.active_ams_id === amsId && live.active_print_filament?.active_slot_id === slotId &&
            live.active_print_filament.spool_id !== spoolId) live.active_print_filament = null;
        alignActive(live);
        const linkIds = effLink ? [effLink.link_tag, effLink.link_uuid].map(v => String(v || "").trim().toUpperCase()).filter(v => v.length >= 8 && !/^0+$/.test(v)) : [];
        const nextArchived = linkIds.length
          ? s.archivedSpools.map((sp) => {
              const t1 = String(sp.tag_uid || "").trim().toUpperCase();
              const t2 = String(sp.tray_uuid || "").trim().toUpperCase();
              if (linkIds.includes(t1) || linkIds.includes(t2)) {
                return { ...sp, tag_uid: "", tray_uuid: "", is_rfid: false };
              }
              return sp;
            })
          : s.archivedSpools;
        return {
          live,
          spools: chosen ? s.spools.map(sp => sp.id === chosen.id ? chosen : sp) : s.spools,
          archivedSpools: nextArchived,
          slots: nextSlots,
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
      return { lanHardwareOverride, lanRfidRestored };
    },

    applyLocalDryerStart: (spoolId, durationHours, tempC) => {
      const nowIso = new Date().toISOString();
      enqueuePendingOp("dryer_start", {
        spool_id: spoolId,
        duration_hours: durationHours,
        target_temp_c: Math.round(tempC),
        started_at: nowIso,
      });
      set((s) => {
        const nextSpools = s.spools.map((sp) =>
          sp.id === spoolId
            ? {
                ...sp,
                drying_started_at: nowIso,
                drying_until: new Date(Date.parse(nowIso) + durationHours * 3_600_000).toISOString(),
                drying_target_temp: Math.round(tempC),
                dryer_active: {
                  started_at: nowIso,
                  target_minutes: Math.round(durationHours * 60),
                  temp_c: Math.round(tempC),
                  remaining_minutes: Math.round(durationHours * 60),
                },
              }
            : sp,
        );
        return {
          spools: nextSpools,
          slots: hydrateSlotSpools(s.slots, nextSpools),
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    applyLocalDryerStop: (spoolId, complete = true) => {
      const spool = get().spools.find((sp) => sp.id === spoolId);
      if (!spool?.dryer_active) return;
      const clock = dryerClock(spool);
      const ended = clock?.endedAt ?? new Date().toISOString();
      const temp = spool.dryer_active.temp_c ?? 55;
      const minutes = clock?.minutes ?? Math.max(0,
        (spool.dryer_active.target_minutes ?? 0) - (spool.dryer_active.remaining_minutes ?? 0));
      const hours = clock?.hours ?? Math.max(1 / 3600, minutes / 60);
      // The PC auto-completes the original timer. A late stop could end a newer session.
      if (!clock?.ended) enqueuePendingOp("dryer_stop", { spool_id: spoolId, complete });
      set((s) => {
        const nextSpools = s.spools.map((sp) =>
          sp.id === spoolId
            ? {
                ...sp,
                dryer_active: null,
                drying_started_at: null,
                drying_until: null,
                drying_target_temp: null,
                ...(complete ? {
                  last_dried_at: ended, last_dried_hours: hours, last_dried_temp: temp,
                  drying_snoozed_until: null,
                  drying_status: { ...sp.drying_status, level: "ok", days_since_dried: 0 },
                } : {}),
              }
            : sp,
        );
        const nextLogs: DryingLog[] = complete
          ? [{
              id: temporaryIdAllocator(s.dryingLogs)(),
              spool_id: spoolId,
              spool_name: [spool.brand, spool.material, spool.color_name].filter(Boolean).join(" "),
              duration_minutes: minutes,
              duration_hours: hours,
              temp_c: temp,
              dried_at: ended,
              notes: "Offline Android",
            }, ...s.dryingLogs]
          : s.dryingLogs;
        return {
          spools: nextSpools,
          slots: hydrateSlotSpools(s.slots, nextSpools),
          dryingLogs: nextLogs,
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    applyLocalRecordDrying: (spoolId, durationHours, tempC) => {
      const nowIso = new Date().toISOString();
      enqueuePendingOp("dry", {
        spool_id: spoolId,
        duration_hours: durationHours,
        target_temp_c: Math.round(tempC),
      });
      set((s) => {
        const spObj = s.spools.find((x) => x.id === spoolId);
        const nextSpools = s.spools.map((sp) =>
          sp.id === spoolId ? {
            ...sp, last_dried_at: nowIso, last_dried_hours: durationHours, last_dried_temp: Math.round(tempC),
            drying_snoozed_until: null,
            drying_status: { ...sp.drying_status, level: "ok", days_since_dried: 0 },
          } : sp,
        );
        const nextLogs: DryingLog[] = spObj
          ? [
              {
                id: temporaryIdAllocator(s.dryingLogs)(),
                spool_id: spoolId,
                spool_name: `${spObj.brand} ${spObj.material} ${spObj.color_name}`.trim(),
                duration_minutes: Math.round(durationHours * 60),
                temp_c: Math.round(tempC),
                dried_at: nowIso,
                notes: "Offline Android",
              },
              ...s.dryingLogs,
            ]
          : s.dryingLogs;
        return {
          spools: nextSpools,
          slots: hydrateSlotSpools(s.slots, nextSpools),
          dryingLogs: nextLogs,
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    applyLocalDrySnooze: (spoolId, days) => {
      const op = enqueuePendingOp("dry_snooze", {
        spool_id: spoolId,
        snooze_days: days,
      });
      set((s) => {
        const nextSpools = s.spools.map((sp) =>
          sp.id === spoolId
            ? {
                ...sp,
                drying_snoozed_until: new Date(Date.parse(op.ts) + days * 86_400_000).toISOString(),
                drying_status: sp.drying_status
                  ? { ...sp.drying_status, level: "ok", days_remaining: days }
                  : { level: "ok", days_remaining: days },
              }
            : sp,
        );
        return {
          spools: nextSpools,
          slots: hydrateSlotSpools(s.slots, nextSpools),
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    linkLocalHistory: (job, index, spool) => {
      const current = get().prints.find(p => p.id === job.id);
      if (!current || current !== job) throw new Error("Print changed");
      const payload = historyLinkPayload(current, index, spool);
      if (payload.print_id || payload.cloud_task_id) enqueuePendingOp("history_link", payload);
      set(s => ({
        prints: s.prints.map(p => p.id === current.id ? annotateUsage(p, index, spool) : p),
        pendingOpsCount: loadPendingOps().length,
      } as Partial<T>));
      get().persistSnapshot();
    },

    addLocalPrint: (draft, operationId) => {
      const current = get();
      const id = temporaryIdAllocator(current.prints)();
      const spool = current.spools.find(sp => sp.id === draft.spool_id);
      const active = current.dashboard?.printer_config;
      const printer = draft.printer_id == null || draft.printer_id === active?.id ? active :
        current.dashboard?.printers_list?.find(p => p.id === draft.printer_id);
      if (draft.printer_id != null && !printer) throw new Error("Missing printer");
      const op = newPendingOp("print_manual", {
        print_data: draft, printer_id: printer?.id || undefined, printer_serial: printer?.serial_number || undefined,
      });
      if (operationId) op.id = operationId;
      const settings = { ...current.settings, printer_avg_watts: printer?.avg_watts || current.settings.printer_avg_watts };
      const { print, updated } = manualRecord({ ...draft, printer_id: printer?.id }, spool, settings, op.ts, id, op.id);
      savePendingOps([...requirePendingOps(), op]);
      set(s => {
        const spools = updated ? s.spools.map(sp => sp.id === updated.id ? updated : sp) : s.spools;
        const prints = [print, ...s.prints];
        const slots = updated ? hydrateSlotSpools(s.slots, spools) : s.slots;
        return {
          prints, spools, slots, totalPrintsCount: Math.max(s.totalPrintsCount || 0, s.prints.length) + 1,
          pendingOpsCount: loadPendingOps().length,
          dashboard: s.dashboard && {
            ...s.dashboard, slots, recent_prints: prints.slice(0, 20),
            stats: computeStatsFromPrints(prints, spools, s.dashboard.printer_config || null),
          },
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    addLocalPrintNote: (job, text, receipt) => {
      const current = get().prints.find(p => p.id === job.id);
      if (!current || current.title !== job.title || current.cloud_task_id !== job.cloud_task_id ||
        current.manual_op_id !== job.manual_op_id) throw new Error("Print changed");
      const task = job.cloud_task_id && String(job.cloud_task_id) !== "0" ? String(job.cloud_task_id) : undefined;
      const notes = appendNote(current.notes, text);
      if (job.id > 0 || task || job.manual_op_id) {
        const ops = requirePendingOps();
        if (ops.some(op => op.id === receipt)) return;
        const op = newPendingOp("print_note", {
          print_id: job.id > 0 ? job.id : undefined, print_op_id: job.id < 0 ? job.manual_op_id : undefined,
          cloud_task_id: task, notes: text.trim(), print_data: { title: job.title },
        });
        savePendingOps([...ops, { ...op, id: receipt }]);
      }
      set(s => ({
        prints: s.prints.map(p => p === current ? { ...p, notes } : p),
        pendingOpsCount: loadPendingOps().length,
      } as Partial<T>));
      get().persistSnapshot();
    },

    setLocalFavorite: (job, value) => {
      if (!get().prints.includes(job)) throw new Error("Print changed");
      const task = job.cloud_task_id && String(job.cloud_task_id) !== "0" ? String(job.cloud_task_id) : undefined;
      if (job.id > 0 || task || job.manual_op_id) enqueuePendingOp("print_fav", {
        print_id: job.id > 0 ? job.id : undefined,
        print_op_id: job.id < 0 ? job.manual_op_id : undefined,
        cloud_task_id: task,
        is_favorite: value,
        print_data: { title: job.title },
      });
      set(s => ({
        prints: s.prints.map(p => p === job ? { ...p, is_favorite: value } : p),
        pendingOpsCount: loadPendingOps().length,
      } as Partial<T>));
      get().persistSnapshot();
    },

    applyLocalDeletePrint: (printId) => {
      const target = get().prints.find((p) => p.id === printId);
      const cloudTid = target?.cloud_task_id ? String(target.cloud_task_id) : undefined;
      if (printId > 0 || target?.manual_op_id || cloudTid) enqueuePendingOp("print_del", {
        print_id: printId > 0 ? printId : undefined,
        print_op_id: printId < 0 ? target?.manual_op_id : undefined,
        cloud_task_id: cloudTid,
      });
      set((s) => {
        const nextPrints = s.prints.filter((p) => p.id !== printId);
        const nextDeleted =
          cloudTid && !s.deletedCloudTaskIds.includes(cloudTid)
            ? [...s.deletedCloudTaskIds, cloudTid]
            : s.deletedCloudTaskIds;
        return {
          prints: nextPrints,
          totalPrintsCount: Math.max(0, nextPrints.length),
          dashboard: s.dashboard && {
            ...s.dashboard, recent_prints: nextPrints.slice(0, 20),
            stats: computeStatsFromPrints(nextPrints, s.spools, s.dashboard.printer_config || null),
          },
          deletedCloudTaskIds: nextDeleted,
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    saveLocalService: (draft, existing, receipt) => {
      const current = get();
      const printer = current.dashboard?.printer_config;
      const previous = current.maintenance.find(item => item.id === existing);
      if ((!printer?.id && !printer?.serial_number) || (existing !== undefined && !previous) ||
          (previous?.printer_id != null && previous.printer_id !== printer?.id)) {
        throw new Error("Missing printer");
      }
      const updated = editService(draft, previous, printer, temporaryIdAllocator(current.maintenance)(), receipt);
      const op = newPendingOp(previous ? "maint_patch" : "maint_add", {
        maint_id: previous && previous.id > 0 ? previous.id : undefined,
        maint_op_id: previous?.creation_op_id,
        printer_serial: printer.serial_number || undefined, printer_id: printer.id || undefined,
        maint_data: { ...draft, current_hours: updated.current_hours },
      });
      op.id = receipt;
      savePendingOps([...requirePendingOps(), op]);
      set(s => ({
        maintenance: previous ? s.maintenance.map(m => m.id === previous.id ? updated : m) : [...s.maintenance, updated],
        pendingOpsCount: loadPendingOps().length,
      } as Partial<T>));
      get().persistSnapshot();
    },

    applyLocalPerformMaint: (maintId, notes = "", operationId) => {
      const state = get();
      const item = state.maintenance.find(m => m.id === maintId);
      const printer = state.dashboard?.printer_config;
      if (!item || (item.printer_id != null && item.printer_id !== printer?.id)) throw new Error("Service item not found");
      const hours = item.current_hours ?? printer?.total_print_hours ?? item.last_performed_hours + (item.hours_since ?? 0);
      const op = newPendingOp("maint_done", {
        maint_id: maintId > 0 ? maintId : undefined, maint_op_id: item.creation_op_id,
        notes: notes.trim(), printer_serial: printer?.serial_number || undefined,
        printer_id: item.printer_id ?? printer?.id, maint_data: { current_hours: hours },
      });
      if (operationId) op.id = operationId;
      const nowIso = op.ts.replace("T", " ").slice(0, 19);
      const log: MaintenanceLog = {
        id: temporaryIdAllocator(state.maintenanceLogs)(), printer_id: item.printer_id ?? printer?.id,
        maintenance_item_id: item.id, item_name: item.name, performed_at: nowIso,
        hours_at_maintenance: hours, notes: notes.trim(),
      };
      savePendingOps([...requirePendingOps(), op]);
      set((s) => ({
        maintenanceLogs: [log, ...s.maintenanceLogs],
        maintenance: s.maintenance.map((m) =>
          m.id === maintId
            ? {
                ...m,
                last_performed_at: nowIso,
                last_performed_hours: hours,
                hours_since: 0,
                hours_remaining: m.interval_hours,
                pct_used: 0,
                pct_worn: 0,
                status: "ok",
              }
            : m,
        ),
        pendingOpsCount: loadPendingOps().length,
      }) as Partial<T>);
      get().persistSnapshot();
    },

    applyLocalShopAdd: (draft) => {
      const hx = String(draft.rgba || "#00AE42").replace(/^#/, "").toUpperCase();
      const rgbaNorm = hx.length === 6 ? `${hx}FF` : hx;
      const qty = Math.min(99, Math.max(1, Math.trunc(Number(draft.quantity || 1))));
      const refills = draft.refill_qty ?? (draft.is_refill ? qty : 0);
      const split = splitOrder(qty - refills, refills);
      if (!split) throw new Error("Invalid order quantity");
      const weight = draft.label_weight ?? 1000;
      const tempId = temporaryIdAllocator(get().shoppingItems)();
      const op = newPendingOp("shop_add", {
        client_temp_id: tempId,
        shop_data: {
          brand: draft.brand,
          material: draft.material,
          subtype: draft.subtype,
          color_name: draft.color_name,
          rgba: rgbaNorm,
          ...split,
          label_weight: weight,
          source_spool_id: draft.source_spool_id,
          only_if_missing: draft.only_if_missing,
          note: draft.notes || "",
        },
      });
      if (draft.receipt) op.id = draft.receipt;
      const pending = requirePendingOps();
      if (pending.some(row => row.id === op.id)) return;
      savePendingOps([...pending, op]);
      set((s) => {
        const created: ShoppingItem = {
          id: tempId,
          creation_op_id: op.id,
          brand: draft.brand,
          material: draft.material,
          subtype: draft.subtype,
          color_name: draft.color_name,
          rgba: rgbaNorm,
          hex: `#${hx.slice(0, 6)}`,
          ...split,
          quantity: qty,
          label_weight: weight,
          source_spool_id: draft.source_spool_id,
          bought: false,
          note: draft.notes || "",
          notes: draft.notes || "",
        };
        return {
          shoppingItems: [created, ...s.shoppingItems],
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    applyLocalShopToStock: (itemId, received) => {
      const s = get();
      const item = s.shoppingItems.find((it) => it.id === itemId);
      if (!item) throw new Error("Missing shopping item");
      const batch = delivery(item, received);
      if (!batch) throw new Error("Invalid delivery");
      const { qty, refill_qty: refills } = batch.take;
      const defaultCostKg = Number(s.settings.default_cost_per_kg ?? 60);
      const source = [...s.spools, ...s.archivedSpools].find(sp => sp.id === item.source_spool_id);
      const label = item.label_weight ?? 1000;
      const rgba = (item.rgba || item.hex || "00AE42FF").replace(/^#/, "").slice(0, 8).toUpperCase();
      const nextId = temporaryIdAllocator([...s.spools, ...s.archivedSpools]);
      const addedSpools: Spool[] = Array.from({ length: qty }, (_, i) => ({
        id: nextId(),
        brand: item.brand || "Bambu Lab",
        material: item.material || "PLA",
        subtype: item.subtype || "",
        color_name: item.color_name || "Filament",
        rgba: rgba.length === 6 ? rgba + "FF" : rgba,
        label_weight: label,
        core_weight: source?.core_weight ?? 250,
        cost_per_kg: source?.cost_per_kg ?? defaultCostKg,
        created_at: new Date().toISOString(),
        weight_used: 0,
        remaining_g: label,
        theoretical_remaining_g: label,
        is_rfid: false,
        is_refill: i >= qty - refills,
        archived: false,
      }));
      const pendingAdd = requirePendingOps().find(o => o.kind === "shop_add" && o.payload?.client_temp_id === itemId);
      if (itemId > 0 || pendingAdd?.submitted || (!pendingAdd && item.creation_op_id)) {
        enqueuePendingOp("shop_to_stock", { shop_item_id: itemId, stock_temp_ids: addedSpools.map(sp => sp.id),
          shop_data: batch.request, shop_op_id: itemId < 0 ? item.creation_op_id || pendingAdd?.id : undefined });
      } else {
        const creates = addedSpools.map(sp => newPendingOp("spool_create", {
          client_temp_id: sp.id,
          spool_data: {
            brand: sp.brand,
            material: sp.material,
            subtype: sp.subtype,
            color_name: sp.color_name,
            rgba: sp.rgba,
            label_weight: sp.label_weight,
            core_weight: sp.core_weight,
            cost_per_kg: sp.cost_per_kg,
            is_refill: sp.is_refill,
          },
        }));
        if (batch.rest && pendingAdd) {
          const data = pendingAdd.payload.shop_data as Record<string, unknown>;
          creates.unshift({ ...pendingAdd, payload: { ...pendingAdd.payload, shop_data: { ...data, ...batch.rest } } });
        }
        cancelLocalShoppingAdd(itemId, creates);
      }
      const remaining = batch.rest ? { ...item, ...batch.rest, quantity: batch.rest.qty } : null;
      set((cur) => ({
        shoppingItems: remaining ? cur.shoppingItems.map(it => it.id === itemId ? remaining : it)
          : cur.shoppingItems.filter(it => it.id !== itemId),
        spools: [...addedSpools, ...cur.spools],
        pendingOpsCount: loadPendingOps().length,
      }) as Partial<T>);
      get().persistSnapshot();
    },

    applyLocalShopDelete: (itemId) => {
      const item = get().shoppingItems.find(it => it.id === itemId);
      const pending = requirePendingOps().find(o => o.kind === "shop_add" && o.payload?.client_temp_id === itemId);
      if (item && (itemId > 0 || pending?.submitted || (!pending && item.creation_op_id))) {
        const parts = orderParts(item);
        enqueuePendingOp("shop_del", { shop_item_id: itemId, shop_op_id: itemId < 0 ? item.creation_op_id || pending?.id : undefined,
          shop_data: { expected_qty: parts.qty, expected_refill_qty: parts.refills } });
      } else {
        cancelLocalShoppingAdd(itemId);
      }
      set((s) => ({
        shoppingItems: s.shoppingItems.filter((it) => it.id !== itemId),
        pendingOpsCount: loadPendingOps().length,
      }) as Partial<T>);
      get().persistSnapshot();
    },

    applyLocalRepair: (preview) => {
      const byId = new Map(preview.affected_spools.map((item) => [item.spool_id, item]));
      if (byId.size === 0) return;
      enqueuePendingOp("repair_accounting", {
        target_waste_pct: Number(get().settings.waste_multiplier_pct ?? 2.0),
        reset_ema: true,
      });
      set((s) => {
        const nextSpools = s.spools.map((sp) => {
          const fix = byId.get(sp.id);
          if (!fix) return sp;
          const newRem = fix.new_remaining_g ?? fix.after_remaining_g ?? sp.remaining_g;
          const newUsed = fix.new_weight_used_g ?? Math.max(0, Math.round((sp.label_weight - newRem) * 10) / 10);
          const newColor = fix.new_color_name || fix.color_after || sp.color_name;
          return {
            ...sp,
            color_name: newColor,
            weight_used: newUsed,
            remaining_g: newRem,
            theoretical_remaining_g: newRem,
          };
        });
        return {
          spools: nextSpools,
          slots: hydrateSlotSpools(s.slots, nextSpools),
          pendingOpsCount: loadPendingOps().length,
        } as Partial<T>;
      });
      get().persistSnapshot();
    },

    applyLocalPrinterSave: (printer) => {
      const s = get();
      const cleanSn = String(printer.serial_number || "").trim();
      if (!cleanSn) return;
      const prevList = s.dashboard?.printers_list || [];
      const existingIdx = prevList.findIndex(
        (p) => (printer.id && p.id === printer.id) || p.serial_number === cleanSn,
      );
      const previous = prevList.find((p) => p.serial_number === cleanSn);
      const saved: PrinterConfig = {
        id: existingIdx >= 0 ? prevList[existingIdx]!.id : printer.id || Date.now(),
        name: String(printer.name || `Bambu Lab ${printer.model || "A1 Mini"}`).trim(),
        model: String(printer.model || "A1 Mini").trim(),
        serial_number: cleanSn,
        lan_only: printer.lan_only ?? previous?.lan_only,
        ip_address: printer.clear_lan ? "" : String(printer.ip_address || "").trim() || previous?.ip_address || "",
        access_code: printer.clear_lan ? "" : String(printer.access_code || "").trim() || previous?.access_code || "",
        ams_type: String(printer.ams_type || "ams_lite"),
        ams_count: Number(printer.ams_count ?? 1),
        is_active: true,
      };
      enqueuePendingOp("printer_save", {
        printer_data: { ...saved, clear_lan: printer.clear_lan === true },
      });
      const nextList: PrinterConfig[] = prevList.map((p) => ({ ...p, is_active: false }));
      if (existingIdx >= 0) {
        nextList[existingIdx] = saved;
      } else {
        nextList.push(saved);
      }
      const baseDash: DashboardPayload = s.dashboard || {
        has_configured_printer: true,
        archived_spools_count: s.archivedSpools.length,
        printer: s.live,
        active_print_filament: s.live.active_print_filament ?? null,
        printer_config: saved,
        printers_list: nextList,
        slots: s.slots,
        spools: s.spools,
        lan_base_url: s.pairing.pcBaseUrl,
        stats: computeStatsFromPrints(s.prints, s.spools, saved),
        cloud: {
          authenticated: Boolean(s.cloudSession?.authenticated),
          email: s.cloudSession?.email || "",
          uid: s.cloudSession?.uid || "",
          region: s.cloudSession?.region || "global",
        },
        settings: s.settings,
        recent_prints: s.prints.slice(0, 20),
      };
      const previousSerial = s.dashboard?.printer_config?.serial_number;
      const changed = !!previousSerial && previousSerial.toUpperCase() !== cleanSn.toUpperCase();
      const live = changed ? { ...DEFAULT_LIVE } : s.live;
      const slots = changed ? s.slots.map(sl => ({
        ams_id: sl.ams_id, slot_id: sl.slot_id, title: sl.title, spool_id: null, spool: null, manual_lock: false,
      })) : s.slots;
      set({
        live, slots, ...(changed ? { lastCloudTask: null } : {}),
        dashboard: {
          ...baseDash,
          printer: live, slots, active_print_filament: live.active_print_filament ?? null,
          has_configured_printer: true,
          printer_config: saved,
          printers_list: nextList,
        },
        pendingOpsCount: loadPendingOps().length,
      } as Partial<T>);
      // The service reads the saved profile as soon as startMqtt is called.
      get().persistSnapshot(true);
      if (changed || printer.clear_lan || previous?.lan_only !== saved.lan_only) getNativeBridge()?.stopMqtt?.();
      maybeStartAndroidMqtt(saved, s.cloudSession);
    },
  };
}
