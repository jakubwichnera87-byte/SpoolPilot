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

export function buildBambuAmsGetRfidCmd(amsId: number, slotId: number): string {
  return JSON.stringify({
    print: {
      sequence_id: nextSeq(),
      command: "ams_get_rfid",
      ams_id: Math.max(0, Math.trunc(amsId)),
      slot_id: Math.max(0, Math.min(3, Math.trunc(slotId))),
    },
  });
}

const STANDALONE_MATERIAL_DEFAULTS: Record<string, { idx: string; min: number; max: number }> = {
  PLA: { idx: "GFL99", min: 190, max: 230 },
  "PLA-CF": { idx: "GFL98", min: 210, max: 240 },
  PETG: { idx: "GFG99", min: 220, max: 270 },
  "PETG-CF": { idx: "GFG98", min: 240, max: 270 },
  ABS: { idx: "GFB99", min: 240, max: 280 },
  ASA: { idx: "GFB98", min: 240, max: 280 },
  TPU: { idx: "GFU99", min: 200, max: 250 },
  PA: { idx: "GFN99", min: 260, max: 300 },
  "PA-CF": { idx: "GFN98", min: 260, max: 300 },
  PC: { idx: "GFC99", min: 260, max: 300 },
  PVA: { idx: "GFS99", min: 190, max: 220 },
  HIPS: { idx: "GFS98", min: 220, max: 260 },
};

export function applyStandaloneDryerBypassMqtt(params: {
  serial: string;
  amsId: number;
  slotId: number;
  enable: boolean;
  spool?: {
    material?: string;
    subtype?: string;
    rgba?: string;
    hex?: string;
    tray_info_idx?: string;
  } | null;
  otherBypassOnSameAms?: boolean;
  sendFn?: (serial: string, cmd: string) => boolean;
}): { okRfid: boolean; okFilament: boolean; rfidRestored: boolean } {
  const send = params.sendFn ?? dispatchAndroidMqttCommand;
  const serial = String(params.serial || "").trim();
  if (!serial || params.amsId === 255 || params.amsId === 254) {
    return { okRfid: false, okFilament: false, rfidRestored: false };
  }

  if (params.enable) {
    const okRfid = send(
      serial,
      buildBambuAmsUserSettingCmd({
        amsId: params.amsId,
        trayReadOption: false,
        startupReadOption: false,
      }),
    );
    let okFilament = false;
    if (params.spool) {
      const rawMat = String(params.spool.material || "PLA").trim().toUpperCase();
      const sub = String(params.spool.subtype || "").trim().toUpperCase();
      const combined = (sub === "CF" || sub === "GF") && !rawMat.endsWith(`-${sub}`) ? `${rawMat}-${sub}` : rawMat;
      const baseMat = STANDALONE_MATERIAL_DEFAULTS[combined] ? combined : (rawMat.split(/\s+/)[0] || "PLA");
      const defaults = STANDALONE_MATERIAL_DEFAULTS[baseMat] ?? { idx: "GFL99", min: 190, max: 240 };
      okFilament = send(
        serial,
        buildBambuAmsFilamentSettingCmd({
          amsId: params.amsId,
          slotId: params.slotId,
          trayType: baseMat,
          trayInfoIdx: String(params.spool.tray_info_idx || "").trim() || defaults.idx,
          trayColorRgba: params.spool.rgba || params.spool.hex || "00AE42FF",
          nozzleTempMin: defaults.min,
          nozzleTempMax: defaults.max,
        }),
      );
    }
    return { okRfid, okFilament, rfidRestored: false };
  }

  let rfidRestored = false;
  if (!params.otherBypassOnSameAms) {
    rfidRestored = send(
      serial,
      buildBambuAmsUserSettingCmd({
        amsId: params.amsId,
        trayReadOption: true,
        startupReadOption: true,
      }),
    );
  }
  send(serial, buildBambuAmsGetRfidCmd(params.amsId, params.slotId));
  return { okRfid: false, okFilament: false, rfidRestored };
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
