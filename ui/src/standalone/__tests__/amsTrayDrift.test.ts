import { describe, expect, it } from "vitest";
import FIXTURE from "../../../../tests/fixtures/ams_tray_drift.json";
import {
  commitTrayRunDry,
  effectiveTrayDriftMarginG,
  trayDriftKey,
  updateTrayDriftFromPrint,
  type AmsTrayDriftMap,
} from "../amsTrayDrift";
import { parseBambuMqttPayload, resolveTrayNowToSlot } from "../mqttEngine";
import { alignActive, phoneForecasts } from "../slotForecast";
import { computeStandaloneActiveSpoolInfo, reconcileFinishedCloudTasksOffline } from "../cloudSync";
import type { AppSettings, LivePrinterState, PrintJob, PrinterConfig, SlotView, Spool } from "../../types/domain";

function makeSpool(overrides: Partial<Spool> = {}): Spool {
  return {
    id: 1,
    brand: "Bambu Lab",
    material: "PLA",
    subtype: "Basic",
    color_name: "Jade White",
    rgba: "FFFFFFFF",
    label_weight: 1000,
    core_weight: 250,
    weight_used: 900,
    remaining_g: 100,
    theoretical_remaining_g: 100,
    cost_per_kg: 90,
    is_rfid: true,
    archived: false,
    ...overrides,
  };
}

describe("amsTrayDrift golden fixture parity", () => {
  it("normalizes per-slot keys identically to Python", () => {
    for (const c of FIXTURE.key_cases) {
      expect(trayDriftKey(c.serial, c.ams_id, c.slot_id, c.printer_id)).toBe(c.expected);
    }
  });

  it("matches the Golden Fixture 4-step EMA print sequence", () => {
    let map: AmsTrayDriftMap = {};
    const key = "03099A123456:0:2";
    for (const step of FIXTURE.print_sample_sequence.steps) {
      const res = updateTrayDriftFromPrint(map, {
        serial_number: "03099a123456",
        printer_id: 1,
        ams_id: 0,
        slot_id: 2,
        start_pct: step.start_pct,
        end_pct: step.end_pct,
        actual_g: step.actual_g,
        label_weight_g: step.label_weight_g,
      });
      map = res.map;
      expect(res.accepted).toBe(step.expected_accepted);
      const rec = map[key]!;
      expect(rec.samples).toBe(step.expected_samples);
      expect(rec.ema_error_g).toBeCloseTo(step.expected_ema_error_g, 2);
      expect(rec.recommended_reserve_g).toBeCloseTo(step.expected_reserve_g, 1);
    }
  });

  it("matches the Golden Fixture run-dry & tangle retraction cases", () => {
    for (const c of FIXTURE.run_dry_cases) {
      let map: AmsTrayDriftMap = {};
      const key = trayDriftKey("SER1", 0, 1, 1);
      const res = commitTrayRunDry(map, {
        serial_number: "SER1",
        printer_id: 1,
        ams_id: 0,
        slot_id: 1,
        last_pct: c.last_pct,
        label_weight_g: c.label_weight_g,
        retracted_by_tangle: c.retracted_by_tangle,
      });
      map = res.map;
      expect(map[key]?.run_dry_g ?? 0).toBeCloseTo(c.expected_run_dry_g, 1);
      const eff = effectiveTrayDriftMarginG(5.0, map, "SER1", 0, 1, 1, true);
      expect(eff.effectiveMarginG).toBeCloseTo(c.expected_effective_margin_when_base_5, 1);
      const off = effectiveTrayDriftMarginG(5.0, map, "SER1", 0, 1, 1, false);
      expect(off.effectiveMarginG).toBe(5.0);
      expect(off.learnedReserveG).toBe(0);
    }
  });
});

describe("PC-off / standalone gram prediction & MQTT regression fixes", () => {
  it("decodes secondary external tray 253 and shifts multi-AMS global tray_exist_bits per unit", () => {
    expect(resolveTrayNowToSlot(253)).toEqual({ amsId: 254, slotId: 0 });
    expect(resolveTrayNowToSlot(128)).toEqual({ amsId: 128, slotId: 0 });
    expect(resolveTrayNowToSlot(515)).toEqual({ amsId: 128, slotId: 3 });

    // Unit 0 has slot 0 (0x01); Unit 1 has slots 0 & 2 (bits 4 and 6 => 0x50); global mask = 0x51
    const parsed = parseBambuMqttPayload({
      print: {
        gcode_state: "IDLE",
        ams: {
          tray_exist_bits: "51",
          ams: [
            { id: "0", tray: [{ id: "0", tray_type: "PLA" }] },
            { id: "1", tray: [{ id: "0", tray_type: "PETG" }, { id: "2", tray_type: "ABS" }] },
          ],
        },
      },
    });
    expect(parsed?.livePatch.ams_units?.find((u) => u.id === 0)?.trayMask).toBe(0x1);
    expect(parsed?.livePatch.ams_units?.find((u) => u.id === 1)?.trayMask).toBe(0x5);
  });

  it("keeps PREPARE usage at 0g in alignActive and accepts Cloud status=0 during PREPARE + learned AMS drift reserve", () => {
    const sp = makeSpool({ remaining_g: 62 }); // 62g stock - 50g planned = 12g left -> safe at 5g base, risk at 20g learned reserve!
    const printer = { id: 1, ams_type: "ams_lite", serial_number: "SER1" } as PrinterConfig;
    const settings = {
      waste_multiplier_pct: 0,
      per_print_overhead_g: 0,
      ams_tray_drift_enabled: true,
      ams_tray_drift: {
        "SER1:0:0": {
          samples: 2,
          ema_error_g: 10,
          ema_ratio: 1.1,
          max_under_read_g: 10,
          run_dry_g: 20,
          run_dry_samples: 1,
          recommended_reserve_g: 20,
        },
      },
    } as unknown as AppSettings;
    const slots: SlotView[] = [{ ams_type: "ams_lite", ams_id: 0, slot_id: 0, title: "A1", spool_id: 1, spool: sp }];
    const cloud = {
      id: 901,
      deviceId: "SER1",
      status: 0, // PREPARE / queued in Cloud
      weight: 50,
      amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 50 }],
    };
    const live = {
      gcode_state: "PREPARE",
      task_id: "901",
      active_tray: 0,
      progress_pct: 12, // calibration progress during PREPARE must NOT charge 12% filament!
      current_layer: 0,
      total_layers: 80,
      active_print_filament: { active_ams_id: 0, active_slot_id: 0, spool_id: 1 },
    } as LivePrinterState;

    const plan = phoneForecasts(live, printer, slots, settings, cloud)!;
    expect(plan.rows[0]?.planned_g).toBe(50);
    expect(plan.rows[0]?.risk).toBe("risk");
    expect(plan.rows[0]?.learned_reserve_g).toBe(20);

    live.slot_forecasts = plan;
    alignActive(live);
    expect(live.active_print_filament?.used_so_far_g).toBe(0);
    expect(live.active_print_filament?.now_remaining_g).toBe(62);
    expect(live.active_print_filament?.risk_level).toBe("risk");
  });

  it("applies Precision Accounting v2, monotonicity, ignore_ams_rfid, and external spool fallback offline", () => {
    const extSpool = makeSpool({ id: 9, remaining_g: 300, weight_used: 700 });
    const amsSpool = makeSpool({ id: 2, remaining_g: 800, weight_used: 200 });
    const slots: SlotView[] = [
      { ams_id: 0, slot_id: 0, title: "A1", spool_id: 2, spool: amsSpool },
      { ams_id: 255, slot_id: 0, title: "EXT", spool_id: 9, spool: extSpool },
    ];
    const settings = {
      waste_multiplier_pct: 2.0,
      per_print_overhead_g: 1.5,
      ignore_ams_rfid: true,
    } as AppSettings;
    const task = { id: 777, deviceId: "SER1", status: 1, weight: 50, amsDetailMapping: [] };

    // External spool works even when printer also has AMS slots, and applies waste + overhead (50 * 1.02 + 1.5 = 52.5g)
    const info1 = computeStandaloneActiveSpoolInfo({
      task,
      progressPct: 40,
      activeAmsId: 255,
      activeSlotId: 0,
      slots,
      spools: [amsSpool, extSpool],
      settings,
    });
    expect(info1?.estimated_total_g).toBeCloseTo(52.5, 1);
    expect(info1?.raw_estimated_total_g).toBe(50);
    expect(info1?.used_so_far_g).toBeCloseTo(21.0, 1);

    // Brief mc_percent=0 blip mid-print must NOT drop used_so_far_g backward
    const info2 = computeStandaloneActiveSpoolInfo({
      task,
      carry: info1,
      progressPct: 0,
      preparing: false,
      activeAmsId: 255,
      activeSlotId: 0,
      slots,
      spools: [amsSpool, extSpool],
      settings,
    });
    expect(info2?.used_so_far_g).toBeCloseTo(21.0, 1);

    // Offline Cloud reconciliation deducts unambiguous external spool job when amsDetailMapping is empty
    const reconciled = reconcileFinishedCloudTasksOffline({
      tasks: [{ id: 801, deviceId: "SER1", status: 2, weight: 40, amsDetailMapping: [] }],
      printer: { id: 1, serial_number: "SER1" },
      existingPrints: [{ id: 1, cloud_task_id: "800", title: "Prev", status: "completed", filament_grams: 10, duration_seconds: 60 } as PrintJob],
      spools: [extSpool],
      slots: [{ ams_id: 255, slot_id: 0, title: "EXT", spool_id: 9, spool: extSpool }],
      wasteMultiplierPct: 0,
      perPrintOverheadG: 0,
    });
    expect(reconciled.deductedCount).toBe(1);
    expect(reconciled.updatedSpools[0]?.weight_used).toBe(740);
  });
});
