import { describe, expect, it, vi, afterEach } from "vitest";
import {
  applyStandaloneDryerBypassMqtt,
  buildBambuAmsGetRfidCmd,
  buildBambuChamberLightCmd,
  buildBambuCoolBedCmd,
  buildBambuPrintActionCmd,
  buildBambuSpeedCmd,
  dispatchAndroidMqttCommand,
} from "../mqttCommands";
import { computeStandaloneActiveSpoolInfo } from "../cloudSync";
import type { SlotView, Spool } from "../../types/domain";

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

  it("builds ams_get_rfid and runs standalone LAN-Only dryer bypass unlock/restore sequence", () => {
    const rfid = JSON.parse(buildBambuAmsGetRfidCmd(0, 2));
    expect(rfid.print.command).toBe("ams_get_rfid");
    expect(rfid.print.ams_id).toBe(0);
    expect(rfid.print.slot_id).toBe(2);

    const sent: Array<Record<string, unknown>> = [];
    const sendFn = (_serial: string, cmd: string) => {
      sent.push(JSON.parse(cmd) as Record<string, unknown>);
      return true;
    };

    // Enable bypass -> pauses AMS RFID + pushes PETG profile
    const en = applyStandaloneDryerBypassMqtt({
      serial: "03099DRYER001",
      amsId: 0,
      slotId: 1,
      enable: true,
      spool: { material: "PETG", subtype: "Basic", rgba: "0066CCFF" },
      sendFn,
    });
    expect(en).toEqual({ okRfid: true, okFilament: true, rfidRestored: false });
    expect(sent).toHaveLength(2);
    expect((sent[0]!.print as Record<string, unknown>).command).toBe("ams_user_setting");
    expect((sent[0]!.print as Record<string, unknown>).tray_read_option).toBe(false);
    expect((sent[1]!.print as Record<string, unknown>).command).toBe("ams_filament_setting");
    expect((sent[1]!.print as Record<string, unknown>).tray_type).toBe("PETG");
    expect((sent[1]!.print as Record<string, unknown>).tray_color).toBe("0066CCFF");

    // Disable while another slot on same AMS is still bypassed -> only ams_get_rfid
    sent.length = 0;
    const disOther = applyStandaloneDryerBypassMqtt({
      serial: "03099DRYER001",
      amsId: 0,
      slotId: 1,
      enable: false,
      otherBypassOnSameAms: true,
      sendFn,
    });
    expect(disOther.rfidRestored).toBe(false);
    expect(sent).toHaveLength(1);
    expect((sent[0]!.print as Record<string, unknown>).command).toBe("ams_get_rfid");

    // Disable last bypassed slot on AMS -> restores ams_user_setting(true, true) + ams_get_rfid
    sent.length = 0;
    const disLast = applyStandaloneDryerBypassMqtt({
      serial: "03099DRYER001",
      amsId: 0,
      slotId: 1,
      enable: false,
      otherBypassOnSameAms: false,
      sendFn,
    });
    expect(disLast.rfidRestored).toBe(true);
    expect(sent).toHaveLength(2);
    expect((sent[0]!.print as Record<string, unknown>).command).toBe("ams_user_setting");
    expect((sent[0]!.print as Record<string, unknown>).tray_read_option).toBe(true);
    expect((sent[1]!.print as Record<string, unknown>).command).toBe("ams_get_rfid");
  });

  it("keeps Cloud live forecast on a Dryer Bypass slot even when physical spindle reports a different material", () => {
    const dryerSpool: Spool = {
      id: 42,
      brand: "Sunlu",
      material: "PETG",
      subtype: "Basic",
      color_name: "Blue",
      rgba: "0066CCFF",
      label_weight: 1000,
      core_weight: 200,
      cost_per_kg: 80,
      weight_used: 200,
      remaining_g: 800,
      theoretical_remaining_g: 800,
      is_rfid: false,
      archived: false,
    };
    const slot: SlotView = {
      ams_id: 0,
      slot_id: 0,
      title: "A1",
      spool: dryerSpool,
      spool_id: 42,
      manual_lock: true,
      dryer_feed: { active: true, mode: "dryer_feed", dryer_spool_id: 42 },
      hardware: { present: true, tray_type: "PLA", tag_uid: "AA11BB22CC33DD44", is_rfid: true },
    };
    const info = computeStandaloneActiveSpoolInfo({
      task: {
        id: "777",
        status: 1,
        weight: 60,
        amsDetailMapping: [{ ams: 0, weight: 60, filamentType: "PLA", targetFilamentType: "PLA" }],
      },
      progressPct: 25,
      activeAmsId: 0,
      activeSlotId: 0,
      slots: [slot],
      spools: [dryerSpool],
    });
    expect(info).not.toBeNull();
    expect(info?.spool_id).toBe(42);
    expect(info?.has_usage_estimate).toBe(true);
    expect(info?.estimated_total_g).toBeGreaterThanOrEqual(60);
  });
});
