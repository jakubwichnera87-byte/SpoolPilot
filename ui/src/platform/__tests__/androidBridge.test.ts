import { afterEach, describe, expect, it, vi } from "vitest";
import {
  __resetAndroidBridgeForTest,
  attachAndroidBridgeHandler,
  mapLegacyTabName,
  nativeHttpRequestAsync,
  parseQrPairingUri,
  registerAndroidBridgeCallbacks,
  type BufferedNativeEvent,
} from "../androidBridge";

afterEach(() => {
  __resetAndroidBridgeForTest();
});

describe("Synchronous Android Java->JS Bridge (Hardening #2 & MainActivity Contract)", () => {
  it("buffers early native events fired before React mounts and flushes them in FIFO order", () => {
    registerAndroidBridgeCallbacks();
    const w = globalThis as unknown as Record<string, (...args: unknown[]) => unknown>;

    expect(typeof w.__onNativeHttpAsync).toBe("function");
    expect(typeof w.onNativeMqttMessage).toBe("function");
    expect(typeof w.onNativeMqttStatus).toBe("function");
    expect(typeof w.openQrScannerModal).toBe("function");
    expect(typeof w.mobTab).toBe("function");
    expect(typeof w.handleAndroidBack).toBe("function");
    expect(typeof w.flushPersistNow).toBe("function");

    // Simulate MainActivity firing events BEFORE React createRoot finishes
    w.onNativeMqttStatus!("connected", "cloud");
    // Older builds call the bridge with only the raw frame.
    w.onNativeMqttMessage!('{"print":{"gcode_state":"RUNNING"}}');
    w.openQrScannerModal!();
    w.mobTab!("spools");

    const received: BufferedNativeEvent[] = [];
    attachAndroidBridgeHandler({
      onEvent: (ev) => received.push(ev),
      onAndroidBack: () => true,
    });

    expect(received.map((e) => e.type)).toEqual([
      "mqtt_status",
      "mqtt_message",
      "open_qr_scanner",
      "mob_tab",
    ]);
    expect(received[0]).toEqual({ type: "mqtt_status", connected: true, detail: "cloud" });
    expect(received[1]).toEqual({
      type: "mqtt_message",
      topic: "",
      payload: '{"print":{"gcode_state":"RUNNING"}}',
    });
    expect(w.handleAndroidBack!()).toBe(true);
  });

  it("preserves broker standby and the original frame timestamp across startup", () => {
    registerAndroidBridgeCallbacks();
    const w = globalThis as unknown as Record<string, (...args: unknown[]) => unknown>;
    w.onNativeMqttStatus!("broker_connected", "LAN");
    w.onNativeMqttMessage!("device/A/report", "{}", 50123);
    const events: BufferedNativeEvent[] = [];
    attachAndroidBridgeHandler({ onEvent: ev => events.push(ev), onAndroidBack: () => false });
    expect(events).toEqual([
      { type: "mqtt_status", connected: false, waiting: true, detail: "LAN" },
      { type: "mqtt_message", topic: "device/A/report", payload: "{}", receivedMs: 50123 },
    ]);
  });

  it("matches exact MainActivity.java 5-arg httpRequestAsync and 2-arg JSON __onNativeHttpAsync", async () => {
    registerAndroidBridgeCallbacks();
    const w = globalThis as unknown as {
      NativeBridge?: { httpRequestAsync: ReturnType<typeof vi.fn> };
      __onNativeHttpAsync: (cbId: string, jsonRes: string) => void;
    };
    w.NativeBridge = {
      httpRequestAsync: vi.fn((cbId: string) => {
        setTimeout(
          () =>
            w.__onNativeHttpAsync(
              cbId,
              JSON.stringify({ ok: true, status: 200, body: '{"paired":true}' }),
            ),
          5,
        );
      }),
    };

    const res = await nativeHttpRequestAsync(
      "POST",
      "http://192.168.1.50:8090/api/mobile/sync-ops",
      { Authorization: "Bearer secret_tok_123", "Content-Type": "application/json" },
      '{"ops":[]}',
    );

    expect(res.status).toBe(200);
    expect(res.body).toBe('{"paired":true}');
    expect(w.NativeBridge.httpRequestAsync).toHaveBeenCalledTimes(1);
    const callArgs = w.NativeBridge.httpRequestAsync.mock.calls[0]!;
    expect(callArgs[1]).toBe("POST");
    expect(callArgs[2]).toBe("http://192.168.1.50:8090/api/mobile/sync-ops");
    expect(callArgs[3]).toBe('{"ops":[]}');
    expect(callArgs[4]).toBe("secret_tok_123");
    delete w.NativeBridge;
  });

  it("remains compatible with 4-arg mock __onNativeHttpAsync callback", async () => {
    registerAndroidBridgeCallbacks();
    const w = globalThis as unknown as {
      NativeBridge?: { httpRequestAsync: ReturnType<typeof vi.fn> };
      __onNativeHttpAsync: (id: string, status: number, body: string, err?: string) => void;
    };
    w.NativeBridge = {
      httpRequestAsync: vi.fn((reqId: string) => {
        setTimeout(() => w.__onNativeHttpAsync(reqId, 200, '{"ok":true}'), 5);
      }),
    };

    const res = await nativeHttpRequestAsync("GET", "http://192.168.1.50:8090/api/health");
    expect(res.status).toBe(200);
    expect(res.body).toBe('{"ok":true}');
    delete w.NativeBridge;
  });

  it("parses all SpoolPilot QR pairing URI formats (deep link, HTTP pair URL, JSON)", () => {
    const deep = parseQrPairingUri(
      "spoolpilot://pair?lan=http%3A%2F%2F192.168.1.50%3A8090&ts=http%3A%2F%2F100.64.0.9%3A8090&t=TOK_ABC",
    );
    expect(deep).toEqual({
      lanUrl: "http://192.168.1.50:8090",
      tailscaleUrl: "http://100.64.0.9:8090",
      token: "TOK_ABC",
    });

    const httpPair = parseQrPairingUri(
      "http://192.168.1.50:8090/pair?lan=http%3A%2F%2F192.168.1.50%3A8090&ts=http%3A%2F%2F100.64.0.9%3A8090&t=TOK_XYZ",
    );
    expect(httpPair).toEqual({
      lanUrl: "http://192.168.1.50:8090",
      tailscaleUrl: "http://100.64.0.9:8090",
      token: "TOK_XYZ",
    });

    const jsonPair = parseQrPairingUri(
      JSON.stringify({ lan_url: "http://192.168.1.77:8090/", tailscale_url: "http://100.77.0.1:8090", token: "T99" }),
    );
    expect(jsonPair).toEqual({
      lanUrl: "http://192.168.1.77:8090",
      tailscaleUrl: "http://100.77.0.1:8090",
      token: "T99",
    });

    expect(parseQrPairingUri("not-a-valid-qr")).toBeNull();
    expect(parseQrPairingUri("http://192.168.1.50:8090/pair")).toBeNull();
  });

  it("maps legacy widget tab names cleanly to v10 5-tab navigation", () => {
    expect(mapLegacyTabName("dashboard")).toBe("dashboard");
    expect(mapLegacyTabName("drying")).toBe("spools");
    expect(mapLegacyTabName("shopping")).toBe("spools");
    expect(mapLegacyTabName("analytics")).toBe("history");
    expect(mapLegacyTabName("maintenance")).toBe("history");
    expect(mapLegacyTabName("studio")).toBe("gcode");
    expect(mapLegacyTabName("more")).toBe("settings");
  });
});
