import { afterEach, expect, it, vi } from "vitest";
import { maybeStartAndroidMqtt } from "../../store/storeHelpers";
import { ApiClient } from "../transport";
import fixture from "../../../../tests/fixtures/mqtt_ams_telemetry.json";

afterEach(() => vi.unstubAllGlobals());

it.each(fixture.routing)("selects only allowed telemetry routes $expected", row => {
  const startMqtt = vi.fn();
  vi.stubGlobal("NativeBridge", { startMqtt });
  const printer = { id: 1, name: "Test", model: "A1", serial_number: "TEST", is_active: true,
    lan_only: row.lan_only, ip_address: row.local ? "127.0.0.1" : "", access_code: row.local ? "fixture" : "" };
  maybeStartAndroidMqtt(printer, row.cloud ? { authenticated: true, token: "mock", uid: "test", region: "global", email: "" } : null);
  expect(startMqtt.mock.calls.map(x => x[5])).toEqual(row.expected === "none" ? [] : [row.expected]);
});

function paired() {
  vi.stubGlobal("NativeBridge", {});
  const api = new ApiClient();
  api.setPairing({ pcBaseUrl: "http://192.168.1.30:8090", tailscaleUrl: "http://100.64.1.2:8090", pairToken: "mock" });
  api.setPcReachable(true);
  return api;
}

it("reports loss after both addresses fail, without leaking local IP addresses, and recovers", async () => {
  const api = paired();
  const updates: string[] = [];
  api.subscribeRoute(() => updates.push(api.routeSnapshot()));
  const http = vi.fn().mockRejectedValue(new Error("failed to connect to /100.64.1.2 after 4500ms"));
  vi.stubGlobal("fetch", http);
  await expect(api.request("/api/gcode-studio/wizard/preview")).rejects.toThrow(/^PC unreachable\.(?!.*100\.64)/);
  expect(http).toHaveBeenCalledTimes(2);
  expect(updates).toEqual(["offline"]);
  http.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(new Response("{}"));
  await api.request("/api/dashboard");
  expect(updates).toEqual(["offline", "tailscale"]);
});

it("keeps a successful dashboard poll when an earlier preview times out", async () => {
  const api = paired();
  let fail!: (e: Error) => void;
  vi.stubGlobal("fetch", vi.fn().mockReturnValueOnce(new Promise((_, reject) => { fail = reject; }))
    .mockResolvedValueOnce(new Response("{}")).mockRejectedValue(new Error("offline")));
  const older = api.request("/api/gcode-studio/wizard/preview");
  await api.request("/api/dashboard");
  fail(new Error("offline"));
  await expect(older).rejects.toThrow();
  expect(api.routeSnapshot()).toBe("lan");
});
