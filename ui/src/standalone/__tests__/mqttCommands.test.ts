import { describe, expect, it, vi, afterEach } from "vitest";
import {
  buildBambuChamberLightCmd,
  buildBambuCoolBedCmd,
  buildBambuPrintActionCmd,
  buildBambuSpeedCmd,
  dispatchAndroidMqttCommand,
} from "../mqttCommands";

describe("Standalone Bambu MQTT Commands", () => {
  afterEach(() => {
    delete (globalThis as unknown as { NativeBridge?: unknown }).NativeBridge;
  });

  it("builds exact Bambu print action JSON payloads", () => {
    const pause = JSON.parse(buildBambuPrintActionCmd("pause"));
    expect(pause.print.command).toBe("pause");
    expect(pause.print.param).toBe("");
    expect(typeof pause.print.sequence_id).toBe("string");

    const stop = JSON.parse(buildBambuPrintActionCmd("stop"));
    expect(stop.print.command).toBe("stop");
  });

  it("builds exact Bambu chamber ledctrl payload", () => {
    const on = JSON.parse(buildBambuChamberLightCmd(true));
    expect(on.system.command).toBe("ledctrl");
    expect(on.system.led_node).toBe("chamber_light");
    expect(on.system.led_mode).toBe("on");

    const off = JSON.parse(buildBambuChamberLightCmd(false));
    expect(off.system.led_mode).toBe("off");
  });

  it("builds exact Bambu print_speed and cool-bed gcode_line payloads", () => {
    const sport = JSON.parse(buildBambuSpeedCmd(3));
    expect(sport.print.command).toBe("print_speed");
    expect(sport.print.param).toBe("3");

    const cool = JSON.parse(buildBambuCoolBedCmd(true));
    expect(cool.print.command).toBe("gcode_line");
    expect(cool.print.param).toContain("M140 S0");
    expect(cool.print.param).toContain("M106 P1 S255");
  });

  it("dispatches command via NativeBridge.sendMqttCommand and triggers haptics", () => {
    const sendMqttCommand = vi.fn(() => true);
    const vibrateShort = vi.fn();
    (globalThis as unknown as { NativeBridge: unknown }).NativeBridge = {
      sendMqttCommand,
      vibrateShort,
    };

    const cmd = buildBambuPrintActionCmd("resume");
    const ok = dispatchAndroidMqttCommand("0309DA4A0100001", cmd);
    expect(ok).toBe(true);
    expect(sendMqttCommand).toHaveBeenCalledWith("0309DA4A0100001", cmd);
    expect(vibrateShort).toHaveBeenCalledTimes(1);

    // Rejects empty serial safely
    expect(dispatchAndroidMqttCommand("", cmd)).toBe(false);
  });
});
