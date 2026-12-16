import { describe, expect, it, beforeEach } from "vitest";
import { computeLocalRichAnalytics, estimateFilamentMeters } from "../analyticsLocal";
import { loadPairingConfig, savePairingConfig } from "../../platform/transport";
import { DEFAULT_SETTINGS } from "../../store/storeHelpers";
import type { PrintJob, Spool } from "../../types/domain";

describe("Deep 3D Printing Analytics (local standalone parity)", () => {
  const now = new Date("2026-12-15T14:00:00Z");

  const spools: Spool[] = [
    {
      id: 1,
      brand: "Bambu Lab",
      material: "PLA",
      subtype: "Matte",
      color_name: "Ash Gray",
      rgba: "#9B9EA0FF",
      label_weight: 1000,
      core_weight: 250,
      weight_used: 200,
      remaining_g: 800,
      cost_per_kg: 90,
      is_rfid: true,
      archived: false,
    },
    {
      id: 2,
      brand: "Bambu Lab",
      material: "PETG",
      subtype: "Basic",
      color_name: "Black",
      rgba: "#111111FF",
      label_weight: 1000,
      core_weight: 250,
      weight_used: 950,
      remaining_g: 50,
      cost_per_kg: 80,
      is_rfid: true,
      archived: false,
    },
  ];

  const prints: PrintJob[] = [
    {
      id: 10,
      title: "Dragon Multicolor",
      status: "completed",
      filament_grams: 320,
      filament_type: "PLA",
      cost_pln: 28.8,
      energy_cost_pln: 2.2,
      energy_kwh: 2.0,
      duration_seconds: 11 * 3600,
      completed_at: "2026-12-15T03:30:00Z",
      slot_breakdown: [
        { ams_id: 0, slot_id: 0, spool_id: 1, grams: 220 },
        { ams_id: 0, slot_id: 1, spool_id: 2, grams: 100 },
      ],
    },
    {
      id: 9,
      title: "Bracket",
      status: "completed",
      filament_grams: 55,
      filament_type: "PETG",
      cost_pln: 4.4,
      energy_cost_pln: 0.6,
      energy_kwh: 0.5,
      duration_seconds: 2 * 3600,
      completed_at: "2026-12-14T15:00:00Z",
      spool_id: 2,
    },
    {
      id: 8,
      title: "Test Cube",
      status: "failed",
      filament_grams: 12,
      filament_type: "PLA",
      cost_pln: 1.0,
      energy_cost_pln: 0.2,
      energy_kwh: 0.2,
      duration_seconds: 1800,
      completed_at: "2026-12-13T10:00:00Z",
      spool_id: 1,
    },
    {
      id: 7,
      title: "Old Vase",
      status: "completed",
      filament_grams: 150,
      filament_type: "PLA",
      cost_pln: 13.5,
      energy_cost_pln: 1.0,
      energy_kwh: 0.9,
      duration_seconds: 5 * 3600,
      completed_at: "2026-11-01T12:00:00Z",
      spool_id: 1,
    },
  ];

  it("keeps a zero price, zero tariff and a disabled low-stock threshold", () => {
    const report = computeLocalRichAnalytics({
      prints: [{ ...prints[0]!, cost_pln: 0, energy_cost_pln: 0 }],
      spools: [{ ...spools[1]!, cost_per_kg: 0 }],
      settings: { ...DEFAULT_SETTINGS, energy_cost_per_kwh: 0, energy_night_rate_kwh: 0,
        default_cost_per_kg: 65, low_spool_threshold_g: 0 },
      now,
    });
    expect(report.summary?.filament_cost_pln).toBe(0);
    expect(report.summary?.combined_cost_pln).toBe(0);
    expect(report.inventory_valuation?.total_remaining_value_pln).toBe(0);
    expect(report.inventory_valuation?.low_spools_count).toBe(0);
  });

  it("estimates filament meters accurately by material", () => {
    const pla = estimateFilamentMeters(100, "PLA");
    const abs = estimateFilamentMeters(100, "ABS");
    expect(pla).toBeGreaterThan(32);
    expect(pla).toBeLessThan(35);
    expect(abs).toBeGreaterThan(pla);
  });

  it("computes full rich analytics for All Time and filters cleanly for 7d", () => {
    const all = computeLocalRichAnalytics({
      prints,
      spools,
      settings: DEFAULT_SETTINGS,
      days: 0,
      now,
    });

    expect(all.summary?.total_finished).toBe(4);
    expect(all.summary?.completed_count).toBe(3);
    expect(all.summary?.failed_count).toBe(1);
    expect(all.summary?.success_rate_pct).toBe(75);
    expect(all.summary?.total_grams).toBe(537);
    expect(all.summary?.spool_equivalents_1kg).toBe(0.54);
    expect((all.summary?.estimated_meters || 0)).toBeGreaterThan(170);

    // Consecutive completed prints: #7(ok), #8(fail), #9(ok), #10(ok) -> best=2, cur=2
    expect(all.streaks?.current_ok_prints).toBe(2);
    expect(all.streaks?.best_ok_prints).toBe(2);

    // Multicolor & Records
    expect(all.multicolor?.multi_count).toBe(1);
    expect(all.multicolor?.single_count).toBe(3);
    expect(all.records?.heaviest?.title).toBe("Dragon Multicolor");
    expect(all.records?.longest?.title).toBe("Dragon Multicolor");
    expect(all.records?.busiest_day?.grams).toBe(320);

    // Inventory valuation: 0.8*90 + 0.05*80 = 76 PLN; avg fill = (80 + 5) / 2 = 42.5%
    expect(all.inventory_valuation?.total_remaining_value_pln).toBe(76);
    expect(all.inventory_valuation?.low_spools_count).toBe(1);
    expect(all.inventory_health?.avg_spool_fill_pct).toBe(42.5);

    // 7-day filter excludes Old Vase (Nov 1)
    const week = computeLocalRichAnalytics({
      prints,
      spools,
      settings: DEFAULT_SETTINGS,
      days: 7,
      now,
    });
    expect(week.summary?.total_finished).toBe(3);
    expect(week.summary?.total_grams).toBe(387);
  });
});

describe("Android Remote Client connectionMode persistence", () => {
  const memStore = new Map<string, string>();
  beforeEach(() => {
    memStore.clear();
    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      value: {
        getItem: (k: string) => memStore.get(k) ?? null,
        setItem: (k: string, v: string) => {
          memStore.set(k, String(v));
        },
        removeItem: (k: string) => {
          memStore.delete(k);
        },
        clear: () => {
          memStore.clear();
        },
      },
    });
  });

  it("persists and reloads connectionMode alongside LAN & Tailscale URLs", () => {
    savePairingConfig({
      pcBaseUrl: "http://192.168.1.50:8090/",
      tailscaleUrl: "http://100.64.0.10:8090/",
      pairToken: "tok_abc",
      connectionMode: "remote_client",
    });

    const loaded = loadPairingConfig();
    expect(loaded.pcBaseUrl).toBe("http://192.168.1.50:8090");
    expect(loaded.tailscaleUrl).toBe("http://100.64.0.10:8090");
    expect(loaded.pairToken).toBe("tok_abc");
    expect(loaded.connectionMode).toBe("remote_client");
  });
});
