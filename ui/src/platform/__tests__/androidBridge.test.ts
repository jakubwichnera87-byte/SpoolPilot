import { afterEach, describe, expect, it, vi } from "vitest";
import {
  __resetAndroidBridgeForTest,
  attachAndroidBridgeHandler,
  mapLegacyTabName,
  nativeHttpRequestAsync,
  registerAndroidBridgeCallbacks,
  type BufferedNativeEvent,
} from "../androidBridge";

afterEach(() => {
  __resetAndroidBridgeForTest();
});

describe("Synchronous Android Java->JS Bridge (Hardening #2)", () => {
  it("buffers early native events fired before React mounts and flushes them in FIFO order", () => {
    registerAndroidBridgeCallbacks();
    const w = globalThis as unknown as Record<string, (...args: unknown[]) => unknown>;

    expect(typeof w.__onNativeHttpAsync).toBe("function");
    expect(typeof w.onNativeMqttMessage).toBe("function");
    expect(typeof w.mobTab).toBe("function");
    expect(typeof w.handleAndroidBack).toBe("function");
    expect(typeof w.flushPersistNow).toBe("function");

    // Simulate MainActivity firing events BEFORE React createRoot finishes
    w.onNativeMqttStatus!(true, "connected");
    w.onNativeMqttMessage!("device/SN123/report", '{"print":{"gcode_state":"RUNNING"}}');
    w.mobTab!("spools");

    const received: BufferedNativeEvent[] = [];
    attachAndroidBridgeHandler({
      onEvent: (ev) => received.push(ev),
      onAndroidBack: () => true,
    });

    expect(received.map((e) => e.type)).toEqual(["mqtt_status", "mqtt_message", "mob_tab"]);
    expect(w.handleAndroidBack!()).toBe(true);
  });

  it("resolves nativeHttpRequestAsync via __onNativeHttpAsync", async () => {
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
