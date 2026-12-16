import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiClient, enqueuePendingOp, loadPendingOps, queueUnreadable, savePendingOps } from "../../platform/transport";
import storage from "../../../../tests/fixtures/phone_storage.json";
import { needsCurrentHost, queueRows, type SyncAck } from "../sync";

function target() {
  const client = new ApiClient();
  client.setPairing({ pcBaseUrl: "http://127.0.0.1:8090", pairToken: "test" });
  return client;
}

beforeEach(() => {
  const values = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
  });
  vi.stubGlobal("NativeBridge", { stopMqtt: vi.fn() });
});
afterEach(() => vi.unstubAllGlobals());

it("keeps compatible operations available without letting an old server silently drop new fields", () => {
  const path = "/api/mobile/sync-ops";
  expect(needsCurrentHost(path, { ops: [{ kind: "spool_create", spool_data: { brand: "Lab" } }] })).toBe(false);
  expect(needsCurrentHost(path, { ops: [{ kind: "spool_create", spool_data: { storage_location: "A" } }] })).toBe(true);
  expect(needsCurrentHost(path, { ops: [{ kind: "settings_patch", settings_data: { material_reserves_g: {} } }] })).toBe(true);
  expect(needsCurrentHost("/api/slots/assign", { expected_owner_id: 0 })).toBe(true);
});

it("checks each fallback host before sending and keeps a whole mixed batch after an incompatible reply", async () => {
  const client = target();
  client.setPairing({ pcBaseUrl: "http://127.0.0.1:8090", tailscaleUrl: "http://100.64.0.1:8090", pairToken: "test" });
  enqueuePendingOp("spool_create", { client_temp_id: -43 });
  enqueuePendingOp("shop_to_stock", { shop_item_id: 1, shop_data: { count: 2, refill_count: 1 } });
  const initial = loadPendingOps();
  const network = vi.fn().mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce(Response.json(storage.legacy))
    .mockResolvedValueOnce(Response.json(storage.current)).mockResolvedValueOnce(Response.json({ applied: 2 }));
  vi.stubGlobal("fetch", network);
  await expect(client.flushPendingOpsToPc()).rejects.toMatchObject({ status: 426 });
  expect(network.mock.calls.map(call => call[1].method)).toEqual(["GET", "GET"]);
  expect(network.mock.calls[0]![1].headers.Authorization).toBeUndefined();
  expect(loadPendingOps()).toEqual(initial);
  expect(await client.flushPendingOpsToPc()).toEqual({ applied: 2, remaining: 0 });
  expect(network.mock.calls[3]![0]).toBe("http://100.64.0.1:8090/api/mobile/sync-ops");
  expect(loadPendingOps()).toEqual([]);
});

it.each(storage.damaged)("leaves an unreadable operation store untouched %#", async raw => {
  const client = target();
  const save = vi.fn();
  vi.stubGlobal("NativeBridge", { loadPendingOps: () => raw, savePendingOps: save });
  const request = vi.spyOn(client, "request");
  expect(queueUnreadable()).toBe(true);
  expect(() => savePendingOps([])).toThrow();
  expect(() => enqueuePendingOp("slot", {})).toThrow();
  await expect(client.flushPendingOpsToPc()).rejects.toThrow();
  expect(request).not.toHaveBeenCalled();
  expect(save).not.toHaveBeenCalled();
});

it("keeps the previous receipt when storage becomes unreadable during an upload", async () => {
  const client = target();
  let raw = JSON.stringify(storage.valid);
  const save = vi.fn();
  vi.stubGlobal("NativeBridge", { loadPendingOps: () => raw, savePendingOps: save });
  vi.spyOn(client, "request").mockImplementation(async () => { raw = "["; return { applied: 1 }; });
  await expect(client.flushPendingOpsToPc()).rejects.toThrow();
  expect(save).not.toHaveBeenCalled();
  expect(client.getSyncReceipt()).toBeNull();
});

it.each([
  { applied: 0 }, { applied: 1, ok: false }, { applied: 1, skipped_duplicates: 1 },
  { applied: 0, rejected_op_ids: ["unknown"] }, { applied: 1, id_map: { "-5": -2 } },
  { applied: 0, skipped_stale: -1 }, { applied: 0, failed_op_ids: ["unknown"] },
])("retains the queue on an invalid reply %#", async reply => {
  const client = target();
  const op = enqueuePendingOp("slot", { spool_id: 4 });
  vi.spyOn(client, "request").mockResolvedValue(reply);
  await expect(client.flushPendingOpsToPc()).rejects.toThrow("INVALID_SYNC_ACK");
  expect(loadPendingOps()).toEqual([op]);
  expect(client.getSyncReceipt()).toBeNull();
});

it("coalesces a manual retry and poll, preserving new changes and partitioning server replies", async () => {
  const client = target();
  enqueuePendingOp("spool_create", { client_temp_id: -4 });
  const retry = enqueuePendingOp("slot", { spool_id: -4 });
  const waiting = enqueuePendingOp("history_link", { spool_id: -4 });
  const rejected = enqueuePendingOp("shop_del", { shop_item_id: 8 });
  enqueuePendingOp("spool_weigh", { spool_id: 1, gross_weight_g: 160 });
  enqueuePendingOp("settings_patch", { settings_data: { ui_theme: "dark" } });
  const reply: SyncAck = { ok: true, applied: 1, skipped_duplicates: 1, skipped_stale: 1, rejected_op_ids: [rejected.id],
    failed_op_ids: [retry.id], unapplied_op_ids: [waiting.id], id_map: { "-4": 91 } };
  const upload = vi.spyOn(client, "request").mockResolvedValue(reply);
  const a = client.flushPendingOpsToPc();
  const b = client.flushPendingOpsToPc();
  const added = enqueuePendingOp("dry", { spool_id: -4 });
  expect(a).toBe(b);
  expect(await a).toEqual({ applied: 1, remaining: 3 });
  expect(upload).toHaveBeenCalledTimes(1);
  expect(client.getSyncReceipt()).toMatchObject({ applied: 1, stale: 1, duplicate: 1, retry: 1, waiting: 1, rejected: 1 });
  expect(loadPendingOps().map(op => [op.id, op.payload.spool_id])).toEqual([[retry.id, 91], [waiting.id, 91], [added.id, 91]]);
});

it("does not display raw payloads or unknown operation names", () => {
  const known = enqueuePendingOp("printer_save", { printer_data: { access_code: "private" } });
  const unknown = enqueuePendingOp("private", { value: "private" });
  const rows = queueRows([known, unknown]);
  expect(rows.map(row => row.label)).toEqual(["sync.printer", "sync.other"]);
  expect(JSON.stringify(rows)).not.toContain("private");
});
