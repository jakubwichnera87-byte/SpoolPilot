import { afterEach, beforeEach, expect, it, vi } from "vitest";
import telemetry from "../../../../tests/fixtures/mqtt_ams_telemetry.json";
import tasks from "../../../../tests/fixtures/cloud_tasks_grams.json";
import { ApiClient, enqueuePendingOp, loadPendingOps } from "../../platform/transport";
import { createOfflineSlice, type OfflineSliceState } from "../../store/offlineSlice";
import { processNativeEvent, type NativeEventStoreContext } from "../../store/nativeEventHandler";
import { DEFAULT_LIVE, DEFAULT_SETTINGS } from "../../store/storeHelpers";
import type { PrintJob, Spool } from "../../types/domain";
import { computeStandaloneActiveSpoolInfo, reconcileFinishedCloudTasksOffline } from "../cloudSync";

beforeEach(() => {
  const values = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
  });
  vi.stubGlobal("NativeBridge", { stopMqtt: vi.fn() });
});
afterEach(() => vi.unstubAllGlobals());

function setup() {
  const spool: Spool = {
    id: 1, brand: "Bambu Lab", material: "PLA", subtype: "Matte", color_name: "Ash Gray",
    rgba: "9B9EA0FF", tag_uid: "A1B2C3D4", label_weight: 1000, core_weight: 250,
    weight_used: 965, remaining_g: 35, grams_used_since_last_weigh: 200,
    cost_per_kg: 80, is_rfid: true, archived: false,
  };
  type State = OfflineSliceState & NativeEventStoreContext;
  const state = {
    spools: [spool], settings: { ...DEFAULT_SETTINGS }, live: { ...DEFAULT_LIVE },
    slots: [0, 1].map((id) => ({ ams_id: 0, slot_id: id, title: String(id), spool: null })),
    transportMode: "android_standalone", persistSnapshot: vi.fn(), t: (key: string) => key,
    pairing: { pcBaseUrl: "", pairToken: "" }, archivedSpools: [], prints: [], maintenance: [], shoppingItems: [], dryingLogs: [],
  } as unknown as State;
  const get = () => state;
  const set = (patch: Partial<State> | ((s: State) => Partial<State>)) => {
    Object.assign(state, typeof patch === "function" ? patch(state) : patch);
  };
  const mqtt = () => processNativeEvent<State>({
    type: "mqtt_message", topic: "report", payload: JSON.stringify(telemetry.ams_printing_payload),
  }, set, get);
  return { state, spool, mqtt, ...createOfflineSlice<State>(set, get) };
}

it("preserves an offline manual lock against the same tag appearing in another bay", () => {
  const { state, mqtt, applyLocalSlotAssign, applyLocalPrinterSave } = setup();
  applyLocalPrinterSave({ serial_number: "TEST2" });
  applyLocalSlotAssign(0, 1, 1, true);
  expect(loadPendingOps()[1]?.payload).toMatchObject({ printer_serial: "TEST2", manual_lock: true, spool_id: 1 });
  mqtt();
  expect(state.live.progress_pct).toBe(21);
  expect(state.slots[1]).toMatchObject({ manual_lock: true, spool_id: 1 });
  expect(state.slots[0]?.spool).toBeNull();
  applyLocalSlotAssign(0, 1, null);
  expect(state.slots[1]?.manual_lock).toBe(false);
  mqtt();
  expect(state.slots[0]?.spool_id).toBe(1);
});

it("ignores both known and new tags without hiding printer telemetry", () => {
  const { state, mqtt } = setup();
  state.settings.ignore_ams_rfid = true;
  mqtt();
  expect(state.live.progress_pct).toBe(21);
  expect(state.spools).toHaveLength(1);
  expect(state.slots.every((slot) => !slot.spool)).toBe(true);
  expect(loadPendingOps()).toHaveLength(0);
});

it("keeps new and retryable operations and resolves temporary spool IDs during sync", async () => {
  const client = new ApiClient();
  client.setPairing({ pcBaseUrl: "http://127.0.0.1:8090", pairToken: "test" });
  enqueuePendingOp("spool_create", { client_temp_id: -42 });
  const retry = enqueuePendingOp("slot", { spool_id: -42 });
  vi.spyOn(client, "request").mockResolvedValue({
    applied: 1, failed_op_ids: [retry.id], id_map: { "-42": 7 },
  });
  const pending = client.flushPendingOpsToPc();
  const added = enqueuePendingOp("spool_weigh", { spool_id: -42 });
  expect(await pending).toEqual({ applied: 1, remaining: 2 });
  expect(loadPendingOps().map((op) => [op.id, op.payload.spool_id])).toEqual([[retry.id, 7], [added.id, 7]]);
});

it("does not calibrate twice from a single period of consumption", () => {
  const { applyLocalSpoolWeigh, state } = setup();
  expect(applyLocalSpoolWeigh(1, 280)?.sample_grams).toBe(200);
  expect(applyLocalSpoolWeigh(1, 280)?.reason).toBe("sample_too_small");
  expect(state.spools[0]?.grams_used_since_last_weigh).toBe(0);
});

it("retains planned grams without debiting a cancelled Cloud job", () => {
  const { spool } = setup();
  const res = reconcileFinishedCloudTasksOffline({
    tasks: [{ ...tasks.single_color_runout_task, status: 3 }],
    existingPrints: [{ cloud_task_id: "9001000" } as PrintJob],
    slots: [{ ams_id: 0, slot_id: 0, title: "A1", spool }], spools: [spool],
  });
  expect(res.newPrints[0]).toMatchObject({
    planned_grams: 62.5, grams_deducted: false, filament_grams: 0, status: "cancelled",
  });
  expect(res.deductedCount).toBe(0);
  expect(res.updatedSpools[0]).toEqual(spool);
});

it("keeps the projected deficit constant as print progress changes", () => {
  const { spool } = setup();
  for (const progressPct of [0, 21, 70, 99]) {
    const info = computeStandaloneActiveSpoolInfo({
      task: tasks.single_color_runout_task, progressPct, activeAmsId: 0, activeSlotId: 0,
      slots: [{ ams_id: 0, slot_id: 0, title: "A1", spool }], spools: [spool],
    });
    expect(info?.shortfall_g).toBe(27.5);
    expect(info?.risk_level).toBe("shortage");
  }
});

it("clears both LAN fields locally and queues an explicit clear", () => {
  const { state, applyLocalPrinterSave } = setup();
  applyLocalPrinterSave({ serial_number: "P1", ip_address: "192.0.2.1", access_code: "12345678" });
  applyLocalPrinterSave({ serial_number: "P1", ip_address: "", access_code: "" });
  expect(state.dashboard?.printer_config?.ip_address).toBe("192.0.2.1");
  applyLocalPrinterSave({ serial_number: "P1", clear_lan: true });
  expect(state.dashboard?.printer_config).toMatchObject({ ip_address: "", access_code: "" });
  expect(loadPendingOps()[2]?.payload.printer_data).toMatchObject({ clear_lan: true });
});

it("uses the calibrated material and charges startup once across two AMS slots", () => {
  const { spool } = setup();
  const other = { ...spool, id: 2, material: "PETG", subtype: "Basic" };
  const res = reconcileFinishedCloudTasksOffline({
    tasks: [{ ...tasks.multicolor_slot_split_task, status: 2 }],
    existingPrints: [{ cloud_task_id: "9001000" } as PrintJob],
    slots: [spool, other].map((s, slot_id) => ({ ams_id: 0, slot_id, title: String(slot_id), spool: s })),
    spools: [spool, other],
    materialFactors: { "PLA MATTE": { samples: 1, waste_pct: 1 } },
  });
  expect(res.newPrints[0]?.slot_breakdown?.map((row) => row.grams)).toEqual([57.05, 30.6]);
  expect(res.newPrints[0]?.filament_grams).toBe(87.65);
  expect(res.updatedSpools.map((s) => s.grams_used_since_last_weigh)).toEqual([257.05, 230.6]);
});
