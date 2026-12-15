import { describe, expect, it, vi, afterEach } from "vitest";
import {
  maybeStartAndroidMqtt,
  normalizeActivePrintFilament,
  normalizeLiveState,
} from "../../store/useAppStore";
import type { LivePrinterState } from "../../types/domain";

const BASE_LIVE: LivePrinterState = {
  online: false,
  mqtt_connected: false,
  gcode_state: "IDLE",
  subtask_name: "",
  progress_pct: 0,
  current_layer: 0,
  total_layers: 0,
  remaining_minutes: 0,
  nozzle_temp: 0,
  nozzle_target: 0,
  bed_temp: 0,
  bed_target: 0,
  speed_level: 2,
  light_on: false,
  active_tray: 255,
  bed_cooldown_watch: false,
  active_print_filament: null,
};

describe("Live telemetry & active_print_filament normalization", () => {
  afterEach(() => {
    delete (globalThis as Record<string, unknown>).NativeBridge;
  });

  it("normalizes PC backend active_print_filament schema including next_color_change", () => {
    const raw = {
      spool_id: 4,
      spool_label: "Bambu Lab PLA Matte Ash Gray",
      slot_label: "AMS A1",
      hex: "#9B9EA0",
      spool_before_g: 200.0,
      spool_live_g: 175.4,
      spool_after_g: 150.0,
      estimated_total_g: 50.0,
      used_so_far_g: 24.6,
      runout_risk: "safe" as const,
      finish_epoch: 1765805000,
      next_color_change: {
        minutes: 14,
        layer: 95,
        slot_label: "AMS A2",
        spool_label: "PETG HF Black",
        hex: "#000000",
        total_min: 90,
        slicer_rem_cur: 48,
        time_factor: 1.05,
        schedule: [
          {
            layer: 95,
            remaining_min: 34,
            filament: 2,
            slot_label: "A2",
            color: "#000000",
            ams_id: 0,
            slot_id: 1,
          },
        ],
      },
    };
    const norm = normalizeActivePrintFilament(raw);
    expect(norm).not.toBeNull();
    expect(norm?.spool_name).toBe("Bambu Lab PLA Matte Ash Gray");
    expect(norm?.active_slot_label).toBe("AMS A1");
    expect(norm?.spool_color_hex).toBe("#9B9EA0");
    expect(norm?.before_print_g).toBe(200.0);
    expect(norm?.now_remaining_g).toBe(175.4);
    expect(norm?.after_print_g).toBe(150.0);
    expect(norm?.total_job_g).toBe(50.0);
    expect(norm?.has_usage_estimate).toBe(true);
    expect(norm?.risk_level).toBe("safe");
    expect(norm?.next_color_change?.minutes).toBe(14);
    expect(norm?.next_color_change?.schedule).toHaveLength(1);
  });

  it("maps backend printer_online, chamber_light and bed_cooldown_waiting into unified LivePrinterState", () => {
    const live = normalizeLiveState(
      BASE_LIVE,
      {
        printer_online: true,
        broker_connected: true,
        gcode_state: "RUNNING",
        chamber_light: true,
        bed_cooldown_waiting: true,
        progress_pct: 47,
      },
      {
        spool_label: "PLA Basic Jade White",
        slot_label: "AMS A3",
        hex: "#FFFFFF",
        spool_before_g: 35,
        spool_live_g: 20,
        spool_after_g: -15,
        estimated_total_g: 50,
        runout_risk: "shortage",
      },
    );
    expect(live.online).toBe(true);
    expect(live.mqtt_connected).toBe(true);
    expect(live.light_on).toBe(true);
    expect(live.bed_cooldown_watch).toBe(true);
    expect(live.active_print_filament?.risk_level).toBe("shortage");
    expect(live.active_print_filament?.after_print_g).toBe(-15);
  });

  it("starts Bambu Cloud MQTT when token & uid are present, and falls back to Direct LAN MQTT when offline", () => {
    const startMqtt = vi.fn();
    (globalThis as Record<string, unknown>).NativeBridge = { startMqtt };

    maybeStartAndroidMqtt(
      {
        id: 1,
        name: "A1 Mini",
        model: "A1 Mini",
        serial_number: "0309CA4C0501234",
        ip_address: "192.168.1.50",
        access_code: "87654321",
        is_active: true,
      },
      { authenticated: true, token: "cloud_tok", uid: "998877", region: "global", email: "u@example.com" },
    );
    expect(startMqtt).toHaveBeenCalledWith(
      "us.mqtt.bambulab.com",
      8883,
      "u_998877",
      "cloud_tok",
      "0309CA4C0501234",
      "cloud",
    );

    startMqtt.mockClear();
    maybeStartAndroidMqtt(
      {
        id: 1,
        name: "A1 Mini",
        model: "A1 Mini",
        serial_number: "0309CA4C0501234",
        ip_address: "192.168.1.50",
        access_code: "87654321",
        is_active: true,
      },
      null,
    );
    expect(startMqtt).toHaveBeenCalledWith(
      "192.168.1.50",
      8883,
      "bblp",
      "87654321",
      "0309CA4C0501234",
      "lan",
    );
  });
});
