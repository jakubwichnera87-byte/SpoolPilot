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

export function buildBambuGcodeLineCmd(gcode: string): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "gcode_line",
      param: gcode.endsWith("\n") ? gcode : `${gcode}\n`,
    },
  });
}

export function buildBambuAmsFilamentSettingCmd(params: {
  amsId: number;
  slotId: number;
  trayType: string;
  trayInfoIdx: string;
  trayColorRgba: string;
  nozzleTempMin?: number;
  nozzleTempMax?: number;
}): string {
  const wireAms = params.amsId === 255 ? 255 : Math.max(0, params.amsId);
  const wireTray = params.amsId === 255 ? 254 : Math.max(0, params.slotId);
  const rawCol = String(params.trayColorRgba || "00AE42FF").replace(/^#/, "").toUpperCase();
  const col = rawCol.length === 6 ? `${rawCol}FF` : rawCol.length === 8 ? rawCol : "00AE42FF";
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "ams_filament_setting",
      ams_id: wireAms,
      tray_id: wireTray,
      tray_info_idx: params.trayInfoIdx || "GFL99",
      tray_color: col,
      nozzle_temp_min: params.nozzleTempMin ?? 190,
      nozzle_temp_max: params.nozzleTempMax ?? 240,
      tray_type: String(params.trayType || "PLA").toUpperCase().slice(0, 16),
    },
  });
}

export function buildBambuExtrusionCaliCmd(amsId: number, slotId: number, kValue: number): string {
  const globalTray = amsId === 255 ? 254 : Math.max(0, amsId * 4 + slotId);
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "extrusion_cali_set",
      tray_id: globalTray,
      k_value: Math.round(kValue * 10000) / 10000,
      n_coef: 1.4,
    },
  });
}

export function buildBambuAmsUserSettingCmd(params: {
  amsId: number;
  trayReadOption?: boolean;
  startupReadOption?: boolean;
  calibrateRemainFlag?: boolean;
}): string {
  const inner: Record<string, unknown> = {
    sequence_id: nextSeq(),
    command: "ams_user_setting",
    ams_id: Math.max(0, params.amsId),
  };
  if (params.trayReadOption !== undefined) inner.tray_read_option = params.trayReadOption;
  if (params.startupReadOption !== undefined) inner.startup_read_option = params.startupReadOption;
  if (params.calibrateRemainFlag !== undefined) inner.calibrate_remain_flag = params.calibrateRemainFlag;
  return JSON.stringify({ print: inner });
}

export function buildBambuPrintOptionCmd(autoSwitchFilament: boolean): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "print_option",
      auto_switch_filament: Boolean(autoSwitchFilament),
    },
  });
}

export function buildBambuAmsChangeFilamentCmd(targetTray: number, targetTemp = 220): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "ams_change_filament",
      target: targetTray,
      curr_temp: targetTemp,
      tar_temp: targetTemp,
    },
  });
}

export function buildBambuUnloadFilamentCmd(): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "unload_filament",
      param: "",
    },
  });
}

export function buildBambuAmsControlCmd(cmd: "resume" | "reset" | "pause"): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "ams_control",
      param: cmd,
    },
  });
}

export function buildBambuSkipObjectsCmd(objList: number[]): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "skip_objects",
      obj_list: objList,
    },
  });
}

export function buildBambuCleanPrintErrorCmd(): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "clean_print_error",
      subtask_id: "0",
      print_error: 0,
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
