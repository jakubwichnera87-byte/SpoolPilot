import { afterEach, expect, it, vi } from "vitest";

afterEach(() => {
  vi.clearAllTimers();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.resetModules();
});

it("retries delayed Cloud results without a PC, respecting sync preferences", async () => {
  vi.useFakeTimers();
  const values = new Map<string, string>([
    ["spoolpilot_v10_pairing", JSON.stringify({ connectionMode: "standalone", pcBaseUrl: "http://192.0.2.3" })],
    ["spoolpilot_v10_snapshot", JSON.stringify({
      cloud: { token: "fake", uid: "1" }, settings: { cloud_sync_interval_sec: 60, cloud_sync_enabled: true },
      spools: [], prints: [],
    })],
  ]);
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
  });
  vi.stubGlobal("NativeBridge", { startMqtt: vi.fn() });
  const { useAppStore } = await import("../../store/useAppStore");
  const { apiClient } = await import("../../platform/transport");
  const pc = vi.spyOn(apiClient, "request").mockRejectedValue(new Error("No PC allowed"));
  const cloud = vi.spyOn(apiClient, "requestAbsolute").mockResolvedValue({ hits: [] });
  await useAppStore.getState().boot();
  expect(cloud).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(61000);
  expect(cloud).toHaveBeenCalledTimes(2);
  useAppStore.setState(s => ({ settings: { ...s.settings, cloud_sync_enabled: false } }));
  await vi.advanceTimersByTimeAsync(120000);
  expect(cloud).toHaveBeenCalledTimes(2);
  expect(pc).not.toHaveBeenCalled();
});

it("accounts the first observed job once after a restart without charging a replacement spool", async () => {
  const values = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
  });
  vi.stubGlobal("NativeBridge", { startMqtt: vi.fn() });
  const task = (await import("../../../../tests/fixtures/cloud_tasks_grams.json")).default.first_observed_print;
  const spool = { id: 1, material: "PLA", label_weight: 1000, weight_used: 0, remaining_g: 1000 };
  const makeSnapshot = (id: number) => ({
    cloud: { token: "fake", uid: "1" },
    printer_config: { serial_number: "TEST1" },
    dashboard: { printer: { online: true, subtask_name: task.title, gcode_state: id === 1 ? "RUNNING" : "FINISH" } },
    spools: [spool, { ...spool, id: 2 }],
    slots: [{ ams_id: 0, slot_id: 0, title: "A1", spool_id: id }],
    settings: { waste_multiplier_pct: 2, per_print_overhead_g: 1.5 },
  });
  for (const id of [1, 2]) {
    const { useAppStore } = await import("../../store/useAppStore");
    const { apiClient } = await import("../../platform/transport");
    const hits = [{ ...task, status: id }, { ...task, id: 79999, status: 2 }];
    vi.spyOn(apiClient, "requestAbsolute").mockResolvedValue({ hits });
    useAppStore.getState().hydrateFromBundle(makeSnapshot(id) as unknown as import("../../store/storeHelpers").PersistedSnapshot);
    await useAppStore.getState().syncBambuCloudStandalone();
    await useAppStore.getState().syncBambuCloudStandalone();
    const s = useAppStore.getState();
    expect(s.prints).toHaveLength(id === 1 ? 0 : 1);
    expect(s.spools.find(sp => sp.id === 1)?.weight_used).toBe(id === 1 ? 0 : task.expected_debit_g);
    expect(s.spools.find(sp => sp.id === 2)?.weight_used).toBe(0);
    vi.resetModules();
  }
});

it("retains a native backup when WebView rejects both reads and quota-limited writes", async () => {
  const { loadLocalSnapshot, saveLocalSnapshot } = await import("../../platform/transport");
  const unavailable = () => { throw new Error("QuotaExceededError"); };
  vi.stubGlobal("localStorage", { getItem: unavailable, setItem: unavailable });
  let state = "";
  vi.stubGlobal("NativeBridge", { saveState: (raw: string) => { state = raw; return true; }, loadState: () => state });
  expect(saveLocalSnapshot({ prints: [{ id: 11 }] })).toBe(true);
  expect(loadLocalSnapshot()).toMatchObject({ prints: [{ id: 11 }] });
  vi.stubGlobal("NativeBridge", { saveState: () => false });
  expect(saveLocalSnapshot({ prints: [] })).toBe(false);
});

it("migrates pending edits to native storage, surviving a reset of the local page", async () => {
  const values = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
  });
  const api = await import("../../platform/transport");
  api.enqueuePendingOp("slot", { spool_id: 3 });
  let raw = "";
  vi.stubGlobal("NativeBridge", { loadPendingOps: () => raw, savePendingOps: (val: string) => { raw = val; return true; } });
  api.enqueuePendingOp("spool_weigh", { spool_id: 3, gross_weight_g: 620 });
  values.clear();
  expect(api.loadPendingOps().map(op => op.kind)).toEqual(["slot", "spool_weigh"]);
  api.savePendingOps([]);
  expect(api.loadPendingOps()).toEqual([]);
  expect(raw).toBe("[]");
});

it("accepts only the offline job's unambiguous printer and task IDs", async () => {
  const {offlineResult} = await import("../cloudSync");
  const {DEFAULT_LIVE} = await import("../../store/storeHelpers");
  const frame = {...DEFAULT_LIVE, gcode_state:"RUNNING", online:false, task_id:"754", subtask_id:"124"};
  const task = {id:754,deviceId:"A1",status:2};
  expect(offlineResult([task],frame,"A1")).toBe("FINISH");
  expect(offlineResult([{...task,status:3}],frame,"A1")).toBe("FAILED");
  expect(offlineResult([{...task,id:124}],frame,"A1")).toBe("FINISH");
  expect(offlineResult([task],{...frame,online:true},"A1")).toBeNull();
  expect(offlineResult([task],{...frame,gcode_state:"FAILED"},"A1")).toBeNull();
  expect(offlineResult([task],frame,"OTHER")).toBeNull();
  expect(offlineResult([{...task,deviceId:undefined}],frame,"A1")).toBeNull();
  expect(offlineResult([task,{...task,id:124,status:1}],frame,"A1")).toBeNull();
  expect(offlineResult([{...task,id:0}],{...frame,task_id:"0"},"A1")).toBeNull();
  expect(offlineResult([{...task,id:755}],frame,"A1")).toBeNull();
});

it("recovers a background result only for the same printer and current print", async () => {
  const {restoredResult} = await import("../printResult");
  const {DEFAULT_LIVE} = await import("../../store/storeHelpers");
  const received = Date.now() - 1500;
  const receipt = {serial:"A1", task:"754", subtask:"124", state:"FINISH", received};
  vi.stubGlobal("NativeBridge", {lastPrintResult:()=>JSON.stringify(receipt)});
  const live = {...DEFAULT_LIVE, gcode_state:"RUNNING", task_id:"754", subtask_id:"124", last_report_ms:received-500};
  expect(restoredResult(live,"a1")).toEqual({state:"FINISH",received});
  expect(restoredResult(live,"A2")).toBeNull();
  for (const patch of [{task_id:"755"}, {subtask_id:"125"}, {task_id:"0",subtask_id:"-1"},
      {gcode_state:"FINISH"}, {last_report_ms:received+500}]) {
    expect(restoredResult({...live,...patch},"A1")).toBeNull();
  }
});
