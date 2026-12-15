/**
 * Protocol-exact Bambu Lab MQTT command builders for Android Standalone mode
 * (used via `NativeBridge.sendMqttCommand(serial, json)` when PC is turned off).
 */
import { getNativeBridge } from "../platform/androidBridge";

let mqttSeq = 2000;

function nextSeq(): string {
  mqttSeq = (mqttSeq + 1) % 900000;
  return String(mqttSeq);
}

export function buildBambuPrintActionCmd(action: "pause" | "resume" | "stop"): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: action,
      param: "",
    },
  });
}

export function buildBambuChamberLightCmd(on: boolean): string {
  return JSON.stringify({
    system: {
      sequence_id: nextSeq(),
      command: "ledctrl",
      led_node: "chamber_light",
      led_mode: on ? "on" : "off",
      led_on_time: 500,
      led_off_time: 500,
      loop_times: 0,
      interval_time: 0,
    },
  });
}

export function buildBambuSpeedCmd(level: 1 | 2 | 3 | 4): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "print_speed",
      param: String(level),
    },
  });
}

export function buildBambuCoolBedCmd(arm: boolean): string {
  const gcode = arm ? "M140 S0\nM104 S0\nM106 P1 S255\n" : "M106 P1 S0\n";
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "gcode_line",
      param: gcode,
    },
  });
}

export function dispatchAndroidMqttCommand(serial: string, commandJson: string): boolean {
  const cleanSerial = String(serial || "").trim();
  if (!cleanSerial) return false;
  const nb = getNativeBridge();
  if (!nb || typeof nb.sendMqttCommand !== "function") return false;
  try {
    const ok = Boolean(nb.sendMqttCommand(cleanSerial, commandJson));
    if (ok && typeof nb.vibrateShort === "function") {
      try {
        nb.vibrateShort();
      } catch {
        // ignore haptic error
      }
    }
    return ok;
  } catch {
    return false;
  }
}
