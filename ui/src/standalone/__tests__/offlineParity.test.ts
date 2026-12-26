import manual from "../../../../tests/fixtures/manual_print.json";
import restock from "../../../../tests/fixtures/restock.json";
import { splitOrder } from "../restock";
import weighFixture from "../../../../tests/fixtures/precision_accounting_v2.json";
import batch from "../../../../tests/fixtures/repeat_batch.json";
import { estimatedGross } from "../accountingLocal";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import telemetry from "../../../../tests/fixtures/mqtt_ams_telemetry.json";
import tasks from "../../../../tests/fixtures/cloud_tasks_grams.json";
import { ApiClient, enqueuePendingOp, loadPendingOps, savePendingOps } from "../../platform/transport";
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

it("queues exactly one new note on a pending print and never deducts more filament", () => {
  const { state, addLocalPrint, addLocalPrintNote } = setup();
  state.spools = [manual.spool];
  addLocalPrint({ ...manual.draft, status: "failed" });
  const job = state.prints[0]!;
  addLocalPrintNote(job, manual.later_note, "note-1");
  addLocalPrintNote(job, manual.later_note, "note-1");
  expect(state.prints[0]?.notes).toEqual(manual.draft.notes + "\n" + manual.later_note);
  expect(state.spools[0]?.weight_used).toBe(manual.expected.weight_used);
  expect(loadPendingOps()).toHaveLength(2);
  expect(loadPendingOps()[1]?.payload.print_op_id).toBe(job.manual_op_id);
});

it("keeps measured inventory intact for earlier manual entries", () => {
  const { state, addLocalPrint } = setup();
  const { last_weighed_at, completed_at } = manual.historical;
  state.spools = [{ ...manual.spool, last_weighed_at }];
  const draft = { ...manual.draft, status: "failed" as const, completed_at };
  addLocalPrint(draft);
  expect(state.prints[0]).toMatchObject({
    completed_at: "2025-03-29 23:15:00", started_at: "2025-03-29 22:00:00", grams_deducted: false,
  });
  addLocalPrint({ ...draft, completed_at: "2025-03-31T23:00:00Z", deduct_spool: false });
  expect(state.spools[0]?.weight_used).toBe(manual.spool.weight_used);
  addLocalPrint({ ...draft, completed_at: "2025-03-31T23:00:00Z" });
  expect(state.spools[0]?.weight_used).toBe(manual.expected.weight_used);
});

it("replaces a core in one weighing and records the actual full-roll calibration time once", () => {
  const app = setup();
  const sample = weighFixture.tare;
  app.state.spools[0]!.label_weight = sample.label;
  app.applyLocalSpoolWeigh(1, sample.new_gross, "replace-core", sample.new_core);
  expect(app.state.spools[0]?.core_weight).toBe(sample.new_core);
  expect(app.state.spools[0]?.weight_used).toBe(sample.label - sample.net);
  expect(() => app.calibrateFullSpool(1, 200, "bad")).toThrow();
  app.calibrateFullSpool(1, sample.full_gross, "calibration");
  app.calibrateFullSpool(1, sample.full_gross, "calibration");
  expect(loadPendingOps()).toHaveLength(2);
  const operation = loadPendingOps()[1]!;
  expect(operation.kind).toBe("spool_tare");
  expect(app.state.spools[0]).toMatchObject({ weight_used: 0, core_weight: sample.calibrated, last_weighed_at: operation.ts });
});

it("writes a newly selected printer profile before asking the service to read it", () => {
  const app = setup();
  const { serial, model, name } = telemetry.initial_link;
  const events: string[] = [];
  vi.stubGlobal("NativeBridge", { startMqtt: () => events.push("start"), stopMqtt: vi.fn() });
  app.state.persistSnapshot = (sync?: boolean) => events.push(sync ? "saved" : "pending");
  app.applyLocalPrinterSave({ serial_number: serial, model, name, ip_address: "127.0.0.1:12345",
    access_code: "87654321", ams_count: 1, ams_type: "ams_lite" });
  expect(events).toEqual(["saved", "start"]);
});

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
  const emit = (ev: Parameters<typeof processNativeEvent>[0]) => processNativeEvent<State>(ev, set, get);
  return { state, spool, mqtt, emit, ...createOfflineSlice<State>(set, get) };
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
    tasks: [{ ...tasks.multicolor_slot_split_task, status: 2,
      amsDetailMapping: tasks.multicolor_slot_split_task.amsDetailMapping.map((m, i) =>
        i === 1 ? { ...m, filamentType: other.material } : m) }],
    existingPrints: [{ cloud_task_id: "9001000" } as PrintJob],
    slots: [spool, other].map((s, slot_id) => ({ ams_id: 0, slot_id, title: String(slot_id), spool: s })),
    spools: [spool, other],
    materialFactors: { "PLA MATTE": { samples: 1, waste_pct: 1 } },
  });
  expect(res.newPrints[0]?.slot_breakdown?.map((row) => row.grams)).toEqual([57.05, 30.6]);
  expect(res.newPrints[0]?.filament_grams).toBe(87.65);
  expect(res.updatedSpools.map((s) => s.grams_used_since_last_weigh)).toEqual([257.05, 230.6]);
});

it("creates independently addressable spools even at the same millisecond", () => {
  const { state, applyLocalSpoolCreate, applyLocalSlotAssign } = setup();
  const clock = vi.spyOn(Date, "now").mockReturnValue(1700000000000);
  const draft = { brand: "User", material: "PLA", subtype: "", color_name: "Test", rgba: "FFFFFFFF",
    cost_per_kg: 50, label_weight: 1000, core_weight: 250 };
  const ids = [applyLocalSpoolCreate(draft).id, applyLocalSpoolCreate(draft).id];
  clock.mockRestore();
  expect(ids.every(id => id < 0 && Number.isSafeInteger(id))).toBe(true);
  expect(new Set(ids).size).toBe(2);
  ids.forEach((id, i) => applyLocalSlotAssign(0, i, id));
  expect(state.slots.map(sl => sl.spool?.id)).toEqual(ids);
});

it.each(["applyLocalSpoolFinish", "applyLocalSpoolDelete"] as const)("releases manual locks on %s", action => {
  const app = setup();
  app.applyLocalSlotAssign(0, 1, 1, true);
  app[action](1);
  expect(app.state.slots[1]).toMatchObject({ spool_id: null, spool: null, manual_lock: false });
  if (action === "applyLocalSpoolFinish") app.applyLocalSpoolRestore(1);
  expect(app.state.slots[1]?.spool).toBeNull();
});

it("archives active spools with permanent=false and permanently deletes already-archived spools offline", () => {
  const app = setup();
  app.applyLocalSpoolDelete(1);
  expect(app.state.spools.find((s) => s.id === 1)).toBeUndefined();
  expect(app.state.archivedSpools.find((s) => s.id === 1)?.archived).toBe(true);
  const ops1 = loadPendingOps();
  expect(ops1[ops1.length - 1]).toMatchObject({ kind: "spool_delete", payload: { spool_id: 1, permanent: false } });

  app.applyLocalSpoolDelete(1, true);
  expect(app.state.archivedSpools.find((s) => s.id === 1)).toBeUndefined();
  const ops2 = loadPendingOps();
  expect(ops2[ops2.length - 1]).toMatchObject({ kind: "spool_delete", payload: { spool_id: 1, permanent: true } });
});

it("does not discard operations on a malformed sync acknowledgement", async () => {
  const client = new ApiClient();
  client.setPairing({ pcBaseUrl: "http://127.0.0.1:8090", pairToken: "test" });
  const queued = enqueuePendingOp("slot", { spool_id: 4 });
  vi.spyOn(client, "request").mockResolvedValue({});
  await expect(client.flushPendingOpsToPc()).rejects.toThrow();
  expect(loadPendingOps()).toEqual([queued]);
});

it("stars offline print records with their stable identifiers, leaving debits unchanged", () => {
  const { state, setLocalFavorite } = setup();
  const jobs = batch.jobs as PrintJob[];
  state.prints = [jobs[0]!, { ...jobs[2]!, id: -10 }];
  const before = JSON.stringify(state.spools);
  setLocalFavorite(state.prints[0]!, true);
  setLocalFavorite(state.prints[1]!, false);
  expect(state.prints.map(p => p.is_favorite)).toEqual([true, false]);
  expect(loadPendingOps()).toMatchObject([
    { kind: "print_fav", payload: { print_id: 31, is_favorite: true, print_data: { title: "Coaster set" } } },
    { kind: "print_fav", payload: { cloud_task_id: "9923901", is_favorite: false } },
  ]);
  expect(JSON.stringify(state.spools)).toBe(before);
});

it("remaps nested references queued during upload", async () => {
  const client = new ApiClient();
  client.setPairing({ pcBaseUrl: "http://127.0.0.1:8090", pairToken: "test" });
  enqueuePendingOp("spool_create", { client_temp_id: -42 });
  vi.spyOn(client, "request").mockResolvedValue({ applied: 1, id_map: { "-42": 7 } });
  const flush = client.flushPendingOpsToPc();
  enqueuePendingOp("cloud_task_spool_map", { slot_spool_map: { "0:0": -42, "0:1": 1 } });
  enqueuePendingOp("print_manual", { print_data: { spool_id: -42, title: "Test" } });
  await flush;
  expect(loadPendingOps().map(op => op.payload)).toEqual([
    { slot_spool_map: { "0:0": 7, "0:1": 1 } }, { print_data: { spool_id: 7, title: "Test" } },
  ]);
});

it("retains the active slot across partial frames until unload and resets stale counters", () => {
  const { state, emit, applyLocalSlotAssign } = setup();
  applyLocalSlotAssign(0, 1, 1);
  for (const [i, payload] of telemetry.partial_job_sequence.entries()) {
    emit({ type: "mqtt_message", topic: "report", payload: JSON.stringify(payload) });
    if (i < 2) expect(state.live.active_print_filament?.spool_id).toBe(1);
    else expect(state.live.active_print_filament).toBeNull();
  }
  expect(state.live).toMatchObject({ progress_pct: 0, remaining_minutes: 0, current_layer: 0, total_layers: 0 });
});

it("does not apply the previous job's last counters to a new print of the same model", () => {
  const { state, emit } = setup();
  for (const { print, expected } of telemetry.consecutive_jobs) {
    emit({ type: "mqtt_message", topic: "report", payload: JSON.stringify({ print }) });
    const job = state.live;
    expect([job.progress_pct, job.current_layer, job.total_layers, job.remaining_minutes]).toEqual(expected);
  }
});

it("waits for a fresh printer report after broker reconnection", () => {
  const { state, mqtt, emit } = setup();
  mqtt();
  for (const connected of [false, true]) {
    emit({ type: "mqtt_status", connected, detail: "" });
    expect(state.live.online).toBe(false);
  }
  emit({ type: "mqtt_message", topic: "report", payload: "{}" });
  expect(state.live.online).toBe(false);
  mqtt();
  expect(state.live.online).toBe(true);
});

it("keeps the original age when replaying a cached report and ignores ACKs", () => {
  const { state, emit } = setup();
  const topic = "report";
  const receivedMs = Date.now() - 15000;
  const payload = JSON.stringify(telemetry.ams_printing_payload);
  emit({ type: "mqtt_status", connected: false, waiting: true, detail: "LAN" });
  for (const frame of telemetry.report_recognition.ignore) {
    emit({ type: "mqtt_message", topic, payload: JSON.stringify(frame) });
  }
  expect(state.live).toMatchObject({ online: false, awaiting_report: true });
  emit({ type: "mqtt_message", topic, payload, receivedMs });
  expect(state.live).toMatchObject({ online: true, awaiting_report: false, last_report_ms: receivedMs });
  emit({ type: "mqtt_message", topic, payload: JSON.stringify(telemetry.initial_link.ack_only) });
  emit({ type: "mqtt_message", topic, payload, receivedMs });
  expect(state.live.last_report_ms).toBe(receivedMs);
});

it("does not move the old printer's slot or telemetry to the new serial", () => {
  const { state, emit, mqtt, applyLocalPrinterSave, applyLocalSlotAssign } = setup();
  applyLocalPrinterSave({ serial_number: "TEST1" });
  applyLocalSlotAssign(0, 1, 1, true);
  mqtt();
  applyLocalPrinterSave({ serial_number: "TEST2" });
  emit({ type: "mqtt_message", topic: "device/TEST1/report", payload: JSON.stringify(telemetry.ams_printing_payload) });
  expect(state.live.online).toBe(false);
  expect(state.slots.every(sl => !sl.spool && !sl.manual_lock)).toBe(true);
  emit({ type: "mqtt_message", topic: "device/TEST2/report", payload: JSON.stringify(telemetry.ams_printing_payload) });
  expect(state.live.progress_pct).toBe(21);
});

it.each(["applyLocalShopDelete", "applyLocalShopToStock"] as const)("cancels the unsent shopping request on %s", action => {
  const app = setup();
  app.applyLocalShopAdd({ brand: "User", material: "PLA", subtype: "", color_name: "Test", rgba: "FFFFFFFF", quantity: 2 });
  app[action](app.state.shoppingItems[0]!.id);
  expect(loadPendingOps().map(op => op.kind)).toEqual(action === "applyLocalShopDelete" ? [] : ["spool_create", "spool_create"]);
});

it("keeps refill and full-roll quantities in a mixed order", () => {
  const app = setup();
  const order = restock.mixed_order;
  expect(splitOrder(0, 0)).toBeNull();
  expect(splitOrder(80, 20)).toBeNull();
  expect(splitOrder(2.4, 1)).toBeNull();
  const draft = { ...order, quantity: order.qty, brand: "User", subtype: "", rgba: "FFFFFFFF", receipt: "shop" };
  app.applyLocalShopAdd(draft);
  app.applyLocalShopAdd(draft);
  expect(app.state.shoppingItems).toHaveLength(1);
  expect(loadPendingOps()[0]?.payload.shop_data).toMatchObject({ qty: 5, refill_qty: 3, spool_qty: 2 });
  app.applyLocalShopToStock(app.state.shoppingItems[0]!.id);
  expect(loadPendingOps().filter(op => (op.payload.spool_data as Spool).is_refill)).toHaveLength(3);
  expect(loadPendingOps()).toHaveLength(5);
});

it("keeps the original add intact after a lost response and links both partial deliveries to its receipt", () => {
  const app = setup();
  const order = restock.mixed_order;
  app.applyLocalShopAdd({ ...order, quantity: order.qty, brand: "User", subtype: "", rgba: "FFFFFFFF", receipt: "orig" });
  const pending = { ...loadPendingOps()[0]!, submitted: true };
  savePendingOps([pending]);
  const id = app.state.shoppingItems[0]!.id;
  expect(() => app.applyLocalShopToStock(id, { spools: 3, refills: 1 })).toThrow();
  app.applyLocalShopToStock(id, { spools: 1, refills: 1 });
  expect(app.state.shoppingItems[0]).toMatchObject({ qty: 3, quantity: 3, spool_qty: 1, refill_qty: 2, is_refill: false });
  expect(loadPendingOps()[0]).toEqual(pending);
  expect(loadPendingOps()[1]?.payload).toMatchObject({ shop_data: restock.delivery, shop_op_id: "orig" });
  savePendingOps([]);
  app.applyLocalShopToStock(id);
  expect(app.state.shoppingItems).toHaveLength(0);
  expect(loadPendingOps()[0]?.payload).toMatchObject({ shop_op_id: "orig", shop_data: { count: 3, refill_count: 2 } });
});

it("discovers AMS bays without a PC bundle and persists a new assignment only once", () => {
  const { state, mqtt } = setup();
  state.slots = [];
  mqtt();
  expect(state.slots.find(sl => sl.ams_id === 0 && sl.slot_id === 0)?.spool_id).toBe(1);
  expect(state.persistSnapshot).toHaveBeenCalledTimes(1);
  mqtt();
  expect(state.persistSnapshot).toHaveBeenCalledTimes(1);
});

it("persists end of print and clears the offline schedule before a restart", () => {
  const { state, emit } = setup();
  state.live.gcode_state = "RUNNING";
  emit({ type: "mqtt_message", topic: "report", payload: '{"print":{"gcode_state":"FINISH"}}' });
  expect(state.persistSnapshot).toHaveBeenCalledOnce();
  expect(state.live.plate_needs_clearing).toBe(true);
});

it("drops a delayed native report while paired to the PC", () => {
  const { state, mqtt } = setup();
  state.transportMode = "android_paired";
  state.live.progress_pct = 65;
  mqtt();
  expect(state.live.progress_pct).toBe(65);
  expect(loadPendingOps()).toHaveLength(0);
});

it("does not consume an archived RFID tag or rebind an occupied manual spool", () => {
  const { state, emit, spool } = setup();
  state.archivedSpools = [{ ...spool, archived: true }];
  state.spools = [{ ...spool, id: 9, tag_uid: "", is_rfid: false }];
  state.slots[1] = { ...state.slots[1]!, spool: state.spools[0]!, spool_id: 9 };
  const emitTray = (tag_uid: string) => emit({ type: "mqtt_message", topic: "report",
    payload: JSON.stringify({ print: { ams: { ams: [{ id: "0", tray: [
      { id: 0, tray_type: "PLA", tray_info_idx: "GFA01", tray_color: spool.rgba, tag_uid },
    ] }] } } }),
  });
  emitTray(spool.tag_uid!);
  expect(state.spools).toHaveLength(1);
  expect(state.slots[0]!.spool).toBeNull();
  emitTray("ABCDEF12");
  expect(state.slots[1]!.spool?.id).toBe(9);
  expect(state.slots[0]!.spool?.id).toBeLessThan(0);
});

it("requires a fresh bed reading outside a paused print and disarms all cooldown flags", () => {
  const { state, emit } = setup();
  const notifyUser = vi.fn();
  vi.stubGlobal("NativeBridge", { notifyUser });
  Object.assign(state.live, { bed_cooldown_watch: true, bed_cooldown_waiting: true, bed_cooldown_armed: true });
  const report = (print: object) => emit({ type: "mqtt_message", topic: "report", payload: JSON.stringify({ print }) });
  report({ gcode_state: "PAUSE", bed_temper: 29 });
  report({ gcode_state: "IDLE" });
  expect(notifyUser).not.toHaveBeenCalled();
  report({ bed_temper: 29 });
  report({ bed_temper: 28 });
  expect(notifyUser).toHaveBeenCalledTimes(1);
  expect(state.live).toMatchObject({ bed_cooldown_watch: false, bed_cooldown_waiting: false, bed_cooldown_armed: false });
});

it("links and unlinks a historical cloud row offline without claiming a debit", () => {
  const { state, linkLocalHistory, spool } = setup();
  const job = { id: 72, cloud_task_id: "72", title: "Test", slot_breakdown: [{ grams: 5, spool_id: null }] } as PrintJob;
  state.prints = [job];
  linkLocalHistory(job, 0, spool);
  const updated = state.prints[0]!;
  expect(updated.slot_breakdown![0]).toMatchObject({ history_spool_id: 1, spool_id: null, grams: 5 });
  expect(loadPendingOps()[0]).toMatchObject({ kind: "history_link", payload: { spool_id: 1, cloud_task_id: "72" } });
  linkLocalHistory(updated, 0);
  expect(state.prints[0]!.slot_breakdown![0]!.history_spool_id).toBeUndefined();
  expect(state.spools[0]!.remaining_g).toBe(35);
});

it("reports actual AMS material without changing a locked assignment on partial updates", async () => {
  const { slotIssue } = await import("../slotCheck");
  const { state, emit, spool } = setup();
  state.slots[0] = { ...state.slots[0]!, spool_id: 1, spool, manual_lock: true };
  for (const payload of [telemetry.material_conflict, { print: { mc_percent: 8 } }]) {
    emit({ type: "mqtt_message", topic: "report", payload: JSON.stringify(payload) });
    expect(slotIssue(state.slots[0]!)).toBe("dash.wrong_material");
    expect(slotIssue(state.slots[1]!)).toBe("dash.no_link");
    expect(state.slots[0]?.spool).toBe(spool);
    expect(loadPendingOps()).toHaveLength(0);
  }
  expect(slotIssue({ ...state.slots[0]!, live_tray: undefined, hardware: { present: false, tray_type: "PETG" } })).toBeUndefined();
  expect(slotIssue({ ...state.slots[0]!, live_tray: undefined, hardware: { present: true, tray_type: "PETG" } })).toBe("dash.wrong_material");
  expect(slotIssue({ ...state.slots[0]!, live_tray: { tray_type: "PLA", tag_uid: "DEADBEEF" } })).toBe("dash.wrong_tag");
});

it("maps Cloud flat positions even with default zero fields and sums decimals before rounding", async () => {
  const { cloudSlotKey, extractCloudTaskSlotGrams } = await import("../cloudSync");
  for (const row of tasks.slot_keys) expect(cloudSlotKey(row)).toBe(row.key);
  const a2 = { ams: 1, amsId: 0, slotId: 0, weight: 11.13 };
  const task = { id: 40, weight: 30, amsDetailMapping: [a2, a2, a2] };
  expect(extractCloudTaskSlotGrams(task)).toEqual({ totalJobG: 33.39, perSlotGrams: { "0:1": 33.39 } });
  const { spool } = setup();
  const a1 = computeStandaloneActiveSpoolInfo({
    task, progressPct: 20, activeAmsId: 0, activeSlotId: 0,
    slots: [{ ams_id: 0, slot_id: 0, title: "A1", spool }], spools: [spool],
  });
  expect(a1).toMatchObject({ has_usage_estimate: false, used_so_far_g: 0 });
});

it("leaves unlocated or conflicting Cloud use visible and does not debit an unrelated reel", () => {
  const { spool } = setup();
  const result = reconcileFinishedCloudTasksOffline({
    tasks: [{ id: 2, status: 2, amsDetailMapping: [{ weight: 11.13 }, { ams: 0, weight: 52.38 }] }],
    existingPrints: [{ id: 1, cloud_task_id: "1" } as PrintJob],
    slots: [{ ams_id: 0, slot_id: 0, title: "A1", spool, live_tray: { tray_type: "PETG" } }], spools: [spool],
  });
  expect(result.deductedCount).toBe(0);
  expect(result.updatedSpools[0]).toEqual(spool);
  expect(result.newPrints[0]?.slot_breakdown?.map(row => row.spool_id)).toEqual([null, null]);
});

it("measures dryer time across Android sleep and stops only the active timer", async () => {
  const { default: cases } = await import("../../../../tests/fixtures/dryer_sessions.json");
  const { dryerClock } = await import("../dryer");
  vi.useFakeTimers();
  try {
    for (const sample of cases) {
      const { state, applyLocalDryerStart, applyLocalDryerStop } = setup();
      const start = Date.parse("2026-03-29T00:50:00Z");
      vi.setSystemTime(start);
      applyLocalDryerStart(1, sample.target / 60, 53);
      vi.setSystemTime(start + sample.elapsed * 60_000);
      const sp = state.spools[0]!;
      expect(dryerClock(sp)?.remaining).toEqual(sample.remaining);
      expect(dryerClock({ ...sp, dryer_active: { ...sp.dryer_active, started_at: "2026-03-29 00:50:00" } }))
        .toEqual(dryerClock(sp));
      const queued = loadPendingOps().length;
      applyLocalDryerStop(1);
      applyLocalDryerStop(1);
      expect(loadPendingOps()).toHaveLength(queued + Number(sample.remaining > 0));
      expect(state.dryingLogs).toHaveLength(1);
      expect(state.dryingLogs[0]).toMatchObject({
        duration_minutes: sample.logged,
        dried_at: new Date(start + sample.logged * 60_000).toISOString(),
      });
      expect(state.spools[0]!.drying_until).toBeNull();
      applyLocalDryerStart(1, 1, 48);
      applyLocalDryerStop(1, false);
      expect(state.dryingLogs).toHaveLength(1);
      expect(loadPendingOps().slice(-1)[0]?.payload.complete).toBe(false);
    }
  } finally { vi.useRealTimers(); }
});

it.each(weighFixture.weigh_cases)("preserves gross weight to 0.01g for $gross with core $core", (c) => {
  const { state, spool, applyLocalSpoolWeigh, applyLocalSpoolUpdate } = setup();
  Object.assign(spool, { core_weight: c.core, label_weight: c.label });
  for (const bad of [NaN, Infinity, -0.01, 50001]) applyLocalSpoolWeigh(1, bad);
  expect(loadPendingOps()).toHaveLength(0);
  applyLocalSpoolWeigh(1, c.gross);
  expect(state.spools[0]).toMatchObject({ weight_used: c.used, label_weight: c.after_label, grams_used_since_last_weigh: 0 });
  expect(estimatedGross(state.spools[0]!)).toBe(c.gross);
  state.spools[0]!.grams_used_since_last_weigh = 10;
  applyLocalSpoolUpdate(1, { weight_used: 18.21 });
  expect(state.spools[0]!.grams_used_since_last_weigh).toBe(0);
});

it("records a failed print on the phone and keeps subsequent changes linked to its receipt", () => {
  const { state, addLocalPrint, setLocalFavorite, applyLocalDeletePrint } = setup();
  state.spools = [manual.spool];
  state.settings = { ...DEFAULT_SETTINGS, ...manual.settings, language: "pl" };
  addLocalPrint({ ...manual.draft, status: "failed" });
  const result = state.prints[0]!;
  expect(state.spools[0]).toMatchObject({ weight_used: manual.expected.weight_used, remaining_g: manual.expected.remaining_g });
  expect(result).toMatchObject({
    duration_seconds: manual.expected.duration_seconds, energy_kwh: manual.expected.energy_kwh,
    cost_pln: manual.expected.cost_pln, energy_cost_pln: manual.expected.energy_cost_pln, grams_deducted: true,
  });
  setLocalFavorite(result, true);
  applyLocalDeletePrint(result.id);
  const ops = loadPendingOps();
  expect(ops.map(op => op.kind)).toEqual(["print_manual", "print_fav", "print_del"]);
  expect(ops.slice(1).map(op => op.payload.print_op_id)).toEqual([ops[0]!.id, ops[0]!.id]);
  expect(state.spools[0]?.weight_used).toBe(manual.expected.weight_used);
});

it("keeps local balances intact on invalid input or a failed queue write", () => {
  const { state, addLocalPrint } = setup();
  const draft = { ...manual.draft, status: "completed" as const, spool_id: 1 };
  expect(() => addLocalPrint({ ...draft, spool_id: 999 })).toThrow();
  expect(() => addLocalPrint({ ...draft, filament_grams: NaN })).toThrow();
  expect(() => addLocalPrint({ ...draft, title: " " })).toThrow();
  vi.stubGlobal("NativeBridge", { savePendingOps: () => false, loadPendingOps: () => "[]" });
  expect(() => addLocalPrint(draft)).toThrow();
  expect(state.spools[0]?.weight_used).toBe(965);
  expect(state.prints).toEqual([]);
});

it.each(tasks.weigh_dates)("respects each spool's weighing when a Cloud result is late", sample => {
  const { spool } = setup();
  const spools = [sample.first, sample.second].map((last_weighed_at, i) => ({
    ...spool, id: i + 1, weight_used: 120, grams_used_since_last_weigh: last_weighed_at ? 0 : 120, last_weighed_at,
  }));
  const args = {
    tasks: [tasks.delayed_two_color, tasks.delayed_two_color],
    existingPrints: [{ id: 1, cloud_task_id: "800" } as PrintJob],
    slots: spools.map((spool, slot_id) => ({ ams_id: 0, slot_id, title: String(slot_id), spool })),
    spools, wasteMultiplierPct: 0, perPrintOverheadG: 0,
  };
  const result = reconcileFinishedCloudTasksOffline(args);
  expect(result.newPrints).toHaveLength(1);
  expect(result.newPrints[0]).toMatchObject({ completed_at: "2026-01-01 13:00:00.500", filament_grams: 45 });
  expect(result.deductedCount).toBe(sample.debit.filter(Boolean).length);
  expect(result.updatedSpools.map(s => s.weight_used)).toEqual(sample.debit.map(g => 120 + g));
  expect(result.updatedSpools.map(s => s.grams_used_since_last_weigh)).toEqual(
    spools.map((s, i) => s.grams_used_since_last_weigh + sample.debit[i]!),
  );
  const replay = reconcileFinishedCloudTasksOffline({
    ...args, existingPrints: result.newPrints, spools: result.updatedSpools,
  });
  expect(replay.newPrints).toHaveLength(0);
  expect(replay.updatedSpools).toEqual(result.updatedSpools);
});

it("learns an empty reel once, including offline undo and conflicting polymers", () => {
  const app = setup();
  const c = weighFixture.empty_spool;
  Object.assign(app.spool, { label_weight:c.label, weight_used:c.used, remaining_g:c.drift, grams_used_since_last_weigh:c.used });
  app.state.settings.per_nozzle_calibration = false; // legacy global learning without job history
  app.state.settings.waste_multiplier_pct = c.old;
  app.state.settings.auto_calibrate_waste_factor = true;
  expect(app.applyLocalSpoolFinish(1)).toMatchObject({updated:true,new_waste_pct:c.new});
  expect(app.applyLocalSpoolFinish(1)).toBeNull();
  expect(loadPendingOps()).toHaveLength(1);
  expect(app.state.settings.waste_multiplier_pct).toBe(c.new);
  app.applyLocalSpoolRestore(1);
  expect(app.state.settings.waste_multiplier_pct).toBe(c.old);
  expect(loadPendingOps()).toHaveLength(0);
  expect(app.state.spools[0]?.remaining_g).toBe(c.drift);
  app.state.prints = [{slot_breakdown:[{spool_id: 1,filament_type:"PETG"}]} as PrintJob];
  expect(app.applyLocalSpoolFinish(1)).toBeNull();
  expect(app.state.settings.waste_multiplier_pct).toBe(c.old);
  expect(loadPendingOps()[0]?.payload.skip_calibration).toBe(true);
});

it.each(weighFixture.nozzle_samples.map(sizes => ({sizes})))("isolates nozzle learning for $sizes", ({sizes}) => {
  const app = setup();
  const c = weighFixture.empty_spool;
  Object.assign(app.spool, { label_weight:c.label, weight_used:c.used, remaining_g:c.drift, grams_used_since_last_weigh:c.used });
  Object.assign(app.state.settings, {auto_calibrate_waste_factor:true, waste_multiplier_pct:c.old, material_waste_factors:{}});
  app.state.prints = sizes.map(nozzle_mm => ({
    grams_deducted:true, slot_breakdown:[{spool_id:1, nozzle_mm, grams:c.used/sizes.length, filament_type:"PLA"}],
  } as PrintJob));
  const result = app.applyLocalSpoolFinish(1);
  expect(app.state.settings.waste_multiplier_pct).toBe(c.old);
  if (sizes.length === 1 && sizes[0]) {
    expect(result).toMatchObject({updated:true,new_waste_pct:c.new,nozzle_mm:sizes[0]});
    expect(app.state.settings.material_waste_factors).toEqual({["PLA MATTE @" + sizes[0]]:{samples:1,waste_pct:c.new}});
    app.applyLocalSpoolRestore(1);
    expect(app.state.settings.material_waste_factors).toEqual({});
  } else {
    expect(result).toMatchObject({updated:false,reason:sizes.includes(null) ? "unknown_nozzle" : "mixed_nozzles"});
    expect(app.state.settings.material_waste_factors).toEqual({});
  }
});

it("does not revive a finished job from an old Android MQTT replay", () => {
  const {state,emit,spool} = setup();
  const old = Date.now() - 11 * 3600000;
  const replay = {type:"mqtt_message" as const, topic:"report", receivedMs:old,
    payload:JSON.stringify({print:telemetry.lost_finish})};
  emit(replay);
  expect(state.live).toMatchObject({online:false,progress_pct:93,current_layer:204});
  const initial = spool.weight_used;
  emit({type:"mqtt_message",topic:"report",payload:JSON.stringify({print:{gcode_state:"FINISH",task_id:"754"}})});
  emit(replay);
  expect(state.live).toMatchObject({gcode_state:"FINISH",progress_pct:100,remaining_minutes:0});
  expect(spool.weight_used).toBe(initial);
  emit({type:"mqtt_message",topic:"report",payload:JSON.stringify({print:{gcode_state:"RUNNING",task_id:"755",mc_percent:1}})});
  expect(state.live).toMatchObject({gcode_state:"RUNNING",online:true,progress_pct:1,current_layer:0});
});

it("closes immediately at FINISH, then charges once when the Cloud reports grams", () => {
  const {state,emit,applyLocalPrinterSave,spool} = setup();
  const {open,task,printer} = tasks.phone_handoff;
  applyLocalPrinterSave(printer);
  const printerId = state.dashboard!.printer_config!.id;
  state.prints = [{...open,printer_id:printerId} as PrintJob];
  state.spools = [{...spool,id:10,weight_used:200,remaining_g:800}];
  const send = (gcode_state:string,task_id:string) => emit({type:"mqtt_message", topic:"report",
    payload:JSON.stringify({print:{gcode_state,task_id,mc_percent:93,mc_remaining_time:5}})});
  send("RUNNING","888");
  send("FINISH","999");
  expect(state.live.gcode_state).toBe("RUNNING");
  expect(state.prints[0]?.status).toBe("printing");
  send("FINISH","0");
  send("FINISH","0");
  expect(state.live).toMatchObject({gcode_state:"FINISH",task_id:"888",progress_pct:100,remaining_minutes:0,
    plate_needs_clearing:true,active_print_filament:null});
  expect(state.persistSnapshot).toHaveBeenLastCalledWith(true);
  expect(state.prints[0]).toMatchObject({status:"completed",awaiting_cloud_usage:true,notes:"retain"});
  expect(state.spools[0]?.weight_used).toBe(200);
  const params = {printer:state.dashboard!.printer_config,existingPrints:state.prints,spools:state.spools,
    tasks:[task],slots:state.slots,wasteMultiplierPct:0,perPrintOverheadG:0};
  const result = reconcileFinishedCloudTasksOffline(params);
  expect(result.mergedPrints).toHaveLength(1);
  expect(result.mergedPrints[0]).toMatchObject({id:31,grams_deducted:true,status:"completed",notes:"retain"});
  expect(result.updatedSpools[0]?.weight_used).toBe(245);
  const retry = reconcileFinishedCloudTasksOffline({...params,existingPrints:result.mergedPrints,spools:result.updatedSpools});
  expect(retry.deductedCount).toBe(0);
  expect(retry.updatedSpools[0]?.weight_used).toBe(245);
});

it("does not close a different subtask or ambiguous history row", async () => {
  const {closeObservedJob} = await import("../printResult");
  const {open,printer} = tasks.phone_handoff;
  const live = {...DEFAULT_LIVE,task_id:"888",subtask_id:"777"};
  for (const rows of [[open,{...open,id:33}], [{...open,subtask_id:"778"}], [{...open,printer_id:6}]]) {
    expect(closeObservedJob(rows as PrintJob[],printer.id,live)).toBe(rows);
  }
});

it("transfers an RFID tag away from an archived duplicate when manually linking an active spool offline", () => {
  const { state, applyLocalSlotAssign } = setup();
  const activeOrange: Spool = {
    ...state.spools[0]!,
    id: 13,
    color_name: "Pumpkin Orange",
    rgba: "FF9016FF",
    is_rfid: false,
    tag_uid: "",
    tray_uuid: "",
    archived: false,
  };
  const archivedDup: Spool = {
    ...activeOrange,
    id: 23,
    color_name: "Orange",
    is_rfid: true,
    tag_uid: "DAECEAA600000100",
    tray_uuid: "933B9FA226C14A6C843F0670E5EA036E",
    archived: true,
  };
  state.spools = [activeOrange];
  state.archivedSpools = [archivedDup];
  applyLocalSlotAssign(0, 1, 13, false, {
    link_tag: "DAECEAA600000100",
    link_uuid: "933B9FA226C14A6C843F0670E5EA036E",
  });
  expect(state.spools[0]).toMatchObject({
    id: 13,
    is_rfid: true,
    tag_uid: "DAECEAA600000100",
    tray_uuid: "933B9FA226C14A6C843F0670E5EA036E",
  });
  expect(state.archivedSpools[0]).toMatchObject({
    id: 23,
    is_rfid: false,
    tag_uid: "",
    tray_uuid: "",
  });
});
