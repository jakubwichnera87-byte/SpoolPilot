import { describe, expect, it } from "vitest";

import bambuColorsFixture from "../../../../tests/fixtures/bambu_colors.json";
import precisionAccountingFixture from "../../../../tests/fixtures/precision_accounting_v2.json";
import mqttTelemetryFixture from "../../../../tests/fixtures/mqtt_ams_telemetry.json";
import rfidDedupeFixture from "../../../../tests/fixtures/rfid_dedupe_scenarios.json";
import cloudTasksFixture from "../../../../tests/fixtures/cloud_tasks_grams.json";
import repairFixture from "../../../../tests/fixtures/repair_before_after.json";
import amsBackupFixture from "../../../../tests/fixtures/ams_backup_runout.json";

import { resolveBambuRfidColorName, resolveBambuRfidLine } from "../bambuColors";
import {
  buildFilamentAccountingBreakdown,
  classifyRunoutRisk,
  computeDensityRatioWithMeta,
  computeSelfCalibratedWastePct,
  wasteForMaterial,
} from "../accountingLocal";
import { parseBambuMqttPayload } from "../mqttEngine";
import { matchOrCreateBambuRfidSpool } from "../rfidAutoAdd";
import { computeStandaloneActiveSpoolInfo, extractCloudTaskSlotGrams } from "../cloudSync";
import { previewSingleSpoolRepair } from "../repairLocal";
import { evaluateAmsBackupCoverage } from "../amsBackup";
import type { SlotView, Spool } from "../../types/domain";

const FIXTURES: Record<string, unknown> = {
  "bambu_colors.json": bambuColorsFixture,
  "precision_accounting_v2.json": precisionAccountingFixture,
  "mqtt_ams_telemetry.json": mqttTelemetryFixture,
  "rfid_dedupe_scenarios.json": rfidDedupeFixture,
  "cloud_tasks_grams.json": cloudTasksFixture,
  "repair_before_after.json": repairFixture,
  "ams_backup_runout.json": amsBackupFixture,
};

function loadFixture<T>(name: string): T {
  return FIXTURES[name] as T;
}

describe("Shared Golden Fixtures Parity (TS <-> Python)", () => {
  it("matches bambu_colors.json 100%", () => {
    const fx = loadFixture<{
      color_cases: Array<{
        rgba: string;
        material: string;
        subtype: string;
        tray_info_idx: string;
        expected_name: string;
      }>;
      line_cases: Array<{
        tray_type: string;
        tray_sub_brands: string;
        tray_info_idx: string;
        expected_material: string;
        expected_subtype: string;
        expected_label: string;
      }>;
    }>("bambu_colors.json");

    for (const c of fx.color_cases) {
      expect(resolveBambuRfidColorName(c.rgba, c.material, c.subtype, c.tray_info_idx)).toBe(
        c.expected_name,
      );
    }
    for (const c of fx.line_cases) {
      const res = resolveBambuRfidLine(c.tray_type, c.tray_sub_brands, c.tray_info_idx);
      expect(res.material).toBe(c.expected_material);
      expect(res.subtype).toBe(c.expected_subtype);
      expect(res.label).toBe(c.expected_label);
    }
  });

  it("reconciles all three debits from an AMS refill followed by a same-slot reel swap", () => {
    const data = precisionAccountingFixture.refill_then_swap;
    for (const reel of data.reels) {
      expect(buildFilamentAccountingBreakdown(reel.base, {
        waste_multiplier_pct: data.waste_pct, startup_overhead_g: reel.startup, add_overhead: reel.startup > 0,
      }).total_g).toBeCloseTo(reel.grams, 2);
    }
    const combined = buildFilamentAccountingBreakdown(data.slicer_g, {
      waste_multiplier_pct: data.waste_pct, startup_overhead_g: data.startup_g, add_overhead: true,
    });
    expect(data.reels.reduce((sum, reel) => sum + reel.grams, 0)).toBeCloseTo(combined.total_g, 2);
  });

  it("matches precision_accounting_v2.json 100%", () => {
    const fx = loadFixture<{
      density_cases: Array<{
        name: string;
        spool_density: number | null;
        spool_material: string;
        spool_subtype: string;
        slicer_density: number | null;
        slicer_material: string;
        slicer_density_source: string;
        expected_ratio: number;
        expected_applied: boolean;
        expected_source: string;
      }>;
      breakdown_cases: Array<{
        name: string;
        raw_g: number;
        waste_multiplier_pct: number;
        startup_overhead_g: number;
        add_overhead: boolean;
        overhead_source: string;
        flow_cali_active: boolean;
        density_ratio: number;
        ams_changes_count: number;
        ams_change_waste_g: number;
        expected_total_g: number;
        expected_waste_factor_g: number;
        expected_ams_waste_g: number;
      }>;
      ema_cases: Array<{
        name: string;
        current_waste_pct: number;
        expected_remaining_g: number;
        measured_remaining_g: number;
        grams_used_since_last_weigh: number;
        expected_updated: boolean;
        expected_reason: string;
        expected_new_waste_pct: number;
        expected_drift_g: number;
      }>;
      runout_risk_cases: Array<{
        after_print_raw_g: number;
        drift_margin_g: number;
        expected_level: string;
        expected_shortfall_g: number;
      }>;
    }>("precision_accounting_v2.json");

    for (const c of precisionAccountingFixture.material_cases) {
      expect(wasteForMaterial(2, precisionAccountingFixture.material_factors, c.material, c.subtype))
        .toEqual({ waste_multiplier_pct: c.pct, waste_source: c.source });
    }
    for (const c of fx.density_cases) {
      const res = computeDensityRatioWithMeta(
        c.spool_density,
        c.spool_material,
        c.spool_subtype,
        c.slicer_density,
        c.slicer_material,
        c.slicer_density_source,
      );
      expect(res.ratio).toBeCloseTo(c.expected_ratio, 4);
      expect(res.meta.applied).toBe(c.expected_applied);
      expect(res.meta.density_source).toBe(c.expected_source);
    }

    for (const c of fx.breakdown_cases) {
      const { total_g, breakdown } = buildFilamentAccountingBreakdown(c.raw_g, {
        waste_multiplier_pct: c.waste_multiplier_pct,
        startup_overhead_g: c.startup_overhead_g,
        add_overhead: c.add_overhead,
        overhead_source: c.overhead_source,
        flow_cali_active: c.flow_cali_active,
        density_ratio: c.density_ratio,
        ams_changes_count: c.ams_changes_count,
        ams_change_waste_g: c.ams_change_waste_g,
      });
      expect(total_g).toBeCloseTo(c.expected_total_g, 2);
      expect(breakdown.waste_factor_g).toBeCloseTo(c.expected_waste_factor_g, 2);
      expect(breakdown.ams_waste_g).toBeCloseTo(c.expected_ams_waste_g, 2);
    }

    for (const c of fx.ema_cases) {
      const res = computeSelfCalibratedWastePct(
        c.current_waste_pct,
        c.expected_remaining_g,
        c.measured_remaining_g,
        c.grams_used_since_last_weigh,
      );
      expect(res.updated).toBe(c.expected_updated);
      expect(res.reason).toBe(c.expected_reason);
      expect(res.new_waste_pct).toBeCloseTo(c.expected_new_waste_pct, 2);
      expect(res.drift_g).toBeCloseTo(c.expected_drift_g, 1);
    }

    for (const c of fx.runout_risk_cases) {
      const res = classifyRunoutRisk(c.after_print_raw_g, c.drift_margin_g);
      expect(res.level).toBe(c.expected_level);
      expect(res.shortfall_g).toBeCloseTo(c.expected_shortfall_g, 2);
    }
  });

  it("matches mqtt_ams_telemetry.json 100%", () => {
    const fx = loadFixture<{
      ams_printing_payload: unknown;
      initial_link: { ack_only: unknown; version_only: unknown };
      report_recognition: { ignore: unknown[]; accept: unknown[] };
      external_spool_active_payload: unknown;
    }>("mqtt_ams_telemetry.json");

    const parsedAms = parseBambuMqttPayload(fx.ams_printing_payload);
    expect(parseBambuMqttPayload(fx.initial_link.ack_only)).toBeNull();
    expect(parseBambuMqttPayload(fx.initial_link.version_only)).toBeNull();
    for (const raw of fx.report_recognition.ignore) expect(parseBambuMqttPayload(raw)?.hasReading ?? false).toBe(false);
    for (const raw of fx.report_recognition.accept) expect(parseBambuMqttPayload(raw)?.hasReading).toBe(true);
    expect(parsedAms).not.toBeNull();
    expect(parsedAms?.livePatch.gcode_state).toBe("RUNNING");
    expect(parsedAms?.livePatch.progress_pct).toBe(21);
    expect(parsedAms?.livePatch.speed_level).toBe(3);
    expect(parseBambuMqttPayload({ print: { spd_lvl: 0 } })?.livePatch.speed_level).toBeUndefined();
    expect(parsedAms?.activeAmsId).toBe(0);
    expect(parsedAms?.activeSlotId).toBe(0);
    expect(parsedAms?.trays.length).toBe(3);

    const parsedExt = parseBambuMqttPayload(fx.external_spool_active_payload);
    expect(parsedExt?.activeAmsId).toBe(255);
    expect(parsedExt?.activeSlotId).toBe(0);
  });

  it("matches rfid_dedupe_scenarios.json 100%", () => {
    const fx = loadFixture<{
      scenarios: Array<{
        name: string;
        existing_spools: Spool[];
        slot_assignment_spool_id: number | null;
        tray: {
          ams_id: number;
          slot_id: number;
          tray_type: string;
          tray_sub_brands: string;
          tray_info_idx: string;
          tray_color: string;
          tag_uid: string;
          remain: number;
          tray_weight: number;
        };
        expected_action: string;
        expected_spool_id?: number;
        expected_color_name?: string;
        expected_material?: string;
        expected_subtype?: string;
      }>;
    }>("rfid_dedupe_scenarios.json");

    for (const sc of fx.scenarios) {
      const dec = matchOrCreateBambuRfidSpool(sc.existing_spools, sc.slot_assignment_spool_id, sc.tray);
      expect(dec.action).toBe(sc.expected_action);
      if (dec.action === "match_existing" || dec.action === "bind_existing") {
        expect(dec.spool_id).toBe(sc.expected_spool_id);
      } else {
        expect(dec.draft.color_name).toBe(sc.expected_color_name);
        expect(dec.draft.material).toBe(sc.expected_material);
        expect(dec.draft.subtype).toBe(sc.expected_subtype);
      }
    }
  });

  it("matches cloud_tasks_grams.json 100%", () => {
    const fx = loadFixture<{
      single_color_runout_task: {
        id: number;
        title: string;
        weight: number;
        amsDetailMapping: Array<{ ams: number; weight: number }>;
        spool_remaining_g: number;
        progress_pct: number;
        expected_total_job_g: number;
        expected_used_so_far_g: number;
        expected_remaining_needed_g: number;
        expected_after_print_g: number;
        expected_shortfall_g: number;
        expected_risk_level: string;
      };
      multicolor_slot_split_task: {
        id: number;
        title: string;
        weight: number;
        amsDetailMapping: Array<{ ams: number; weight: number }>;
        expected_slot_grams: Record<string, number>;
      };
    }>("cloud_tasks_grams.json");

    const t1 = fx.single_color_runout_task;
    const spool: Spool = {
      id: 4,
      brand: "Bambu Lab",
      material: "PLA",
      subtype: "Matte",
      color_name: "Ash Gray",
      rgba: "9B9EA0FF",
      label_weight: 1000,
      core_weight: 250,
      weight_used: 965,
      remaining_g: t1.spool_remaining_g,
      cost_per_kg: 80,
      is_rfid: true,
      archived: false,
    };
    const slot: SlotView = { ams_id: 0, slot_id: 0, title: "A1", spool };
    const info = computeStandaloneActiveSpoolInfo({
      task: t1,
      progressPct: t1.progress_pct,
      activeAmsId: 0,
      activeSlotId: 0,
      slots: [slot],
      spools: [spool],
      driftMarginG: 10,
    });
    expect(info?.total_job_g).toBeCloseTo(t1.expected_total_job_g, 1);
    expect(info?.used_so_far_g).toBeCloseTo(t1.expected_used_so_far_g, 1);
    expect(info?.remaining_needed_g).toBeCloseTo(t1.expected_remaining_needed_g, 1);
    expect(info?.after_print_g).toBeCloseTo(t1.expected_after_print_g, 1);
    expect(info?.shortfall_g).toBe(t1.expected_shortfall_g);
    expect(info?.risk_level).toBe(t1.expected_risk_level);

    const t2 = fx.multicolor_slot_split_task;
    const split = extractCloudTaskSlotGrams(t2);
    expect(split.perSlotGrams).toEqual(t2.expected_slot_grams);
  });

  it("matches repair_before_after.json 100%", () => {
    const fx = loadFixture<{
      spool_overdeduction_case: {
        spool: Spool;
        expected_repaired_color_name: string;
        prints: Array<{ id: number; base_slicer_g: number; old_deducted_g: number; overhead_g: number; waste_pct: number }>;
        expected_old_sum_g: number;
        expected_new_sum_g: number;
        expected_saved_g: number;
      };
    }>("repair_before_after.json");

    const c = fx.spool_overdeduction_case;
    const res = previewSingleSpoolRepair(c.spool, c.prints);
    expect(res.preview.new_color_name).toBe(c.expected_repaired_color_name);
    expect(res.preview.color_changed).toBe(true);
    expect(res.old_sum_g).toBeCloseTo(c.expected_old_sum_g, 1);
    expect(res.new_sum_g).toBeCloseTo(c.expected_new_sum_g, 1);
    expect(res.saved_g).toBeCloseTo(c.expected_saved_g, 1);
  });

  it("matches ams_backup_runout.json 100%", () => {
    const fx = loadFixture<{
      cases: Array<{
        name: string;
        active_ams_id: number;
        active_slot_id: number;
        active_spool: {
          id: number;
          material: string;
          subtype: string;
          color_name: string;
          hex: string;
          remaining_g: number;
        };
        slots: Array<{
          ams_id: number;
          slot_id: number;
          label: string;
          spool: {
            id: number;
            material: string;
            subtype: string;
            color_name: string;
            hex: string;
            remaining_g: number;
          };
        }>;
        after_print_g: number;
        drift_margin_g: number;
        expected_backup_covered: boolean;
        expected_backup_count: number;
        expected_first_backup_slot: string | null;
        expected_pooled_after_print_g: number;
      }>;
    }>("ams_backup_runout.json");

    for (const c of fx.cases) {
      const res = evaluateAmsBackupCoverage({
        active_spool: c.active_spool,
        active_ams_id: c.active_ams_id,
        active_slot_id: c.active_slot_id,
        slots: c.slots,
        after_print_g: c.after_print_g,
        drift_margin_g: c.drift_margin_g,
      });
      expect(res.backup_covered, c.name).toBe(c.expected_backup_covered);
      expect(res.backup_spools.length, c.name).toBe(c.expected_backup_count);
      expect(res.backup_spools[0]?.slot_label ?? null, c.name).toBe(c.expected_first_backup_slot);
      expect(res.pooled_after_print_g, c.name).toBeCloseTo(c.expected_pooled_after_print_g, 1);
    }

    // Verify end-to-end standalone active spool calculation downgrades shortage -> safe when AMS Auto-Refill covers it
    const activeSpool: Spool = {
      id: 10,
      brand: "Bambu Lab",
      material: "PLA",
      subtype: "Matte",
      color_name: "Ash Gray",
      rgba: "9B9EA0FF",
      label_weight: 1000,
      core_weight: 250,
      weight_used: 965,
      remaining_g: 35,
      cost_per_kg: 80,
      is_rfid: true,
      archived: false,
    };
    const backupSpool: Spool = {
      ...activeSpool,
      id: 11,
      weight_used: 200,
      remaining_g: 800,
    };
    const slots: SlotView[] = [
      { ams_id: 0, slot_id: 0, title: "AMS A1", spool: activeSpool },
      { ams_id: 0, slot_id: 2, title: "AMS A3", spool: backupSpool },
    ];
    const info = computeStandaloneActiveSpoolInfo({
      task: { id: 999, title: "Big Print", weight: 90, amsDetailMapping: [{ ams: 0, weight: 90 }] },
      progressPct: 10,
      activeAmsId: 0,
      activeSlotId: 0,
      slots,
      spools: [activeSpool, backupSpool],
      driftMarginG: 10,
    });
    expect(info?.backup_covered).toBe(true);
    expect(info?.risk_level).toBe("safe");
    expect(info?.backup_spools?.length).toBe(1);
    expect(info?.backup_spools?.[0]?.slot_label).toBe("AMS A3");
  });
});

it("uses the tray UUID when tag UID is zero and handles missing AMS lite capacity", () => {
  for (const sample of rfidDedupeFixture.capacity) {
    const raw = { ...sample, id: "0", tray_type: "PLA", tray_color: "FEC600FF", tag_uid: "00000000", tray_uuid: "A1B2C3D4" };
    const tray = parseBambuMqttPayload({ print: { ams: { ams: [{ id: "0", tray: [raw] }] } } })!.trays[0]!;
    expect(tray.is_rfid).toBe(true);
    const result = matchOrCreateBambuRfidSpool([], null, tray);
    expect(result).toMatchObject({ action: "create_new", draft: { remaining_g: sample.expected_remaining } });
    if (result.action !== "create_new") throw new Error("Missing draft");
    const spool = { ...result.draft, id: 1 };
    const again = matchOrCreateBambuRfidSpool([spool], null, { ...tray, tag_uid: "11223344" });
    expect(again).toEqual({ action: "match_existing", spool_id: 1 });
  }
});
