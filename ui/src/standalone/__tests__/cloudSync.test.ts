import { describe, expect, it } from "vitest";
import { computeStandaloneActiveSpoolInfo, findRunningCloudTask, reconcileFinishedCloudTasksOffline } from "../cloudSync";
import type { PrintJob, SlotView, Spool } from "../../types/domain";

function makeSpool(overrides: Partial<Spool> = {}): Spool {
  return {
    id: 10,
    brand: "Bambu Lab",
    material: "PLA",
    subtype: "Matte",
    color_name: "Ash Gray",
    rgba: "9B9EA0FF",
    label_weight: 1000,
    core_weight: 250,
    weight_used: 200,
    remaining_g: 800,
    theoretical_remaining_g: 800,
    cost_per_kg: 99,
    is_rfid: true,
    archived: false,
    ...overrides,
  };
}

function makeSlot(spool: Spool): SlotView {
  return {
    ams_id: 0,
    slot_id: 0,
    title: "AMS A1",
    spool_id: spool.id,
    spool,
  };
}

describe("standalone cloudSync offline helpers", () => {
  it("ignores an older job still marked running when printing the same model twice", () => {
    const old = { id: 73, title: "Gear", status: 1, weight: 67 };
    const next = { id: 74, title: "Gear", status: 1, weight: 18 };
    expect(findRunningCloudTask([old], "Gear", "74")).toBeNull();
    expect(findRunningCloudTask([old, next], "Gear", "74")).toBe(next);
    expect(findRunningCloudTask([old], "Gear", "0")).toBe(old);
  });

  it("finds actively running task by status=1 or falls back to subtaskName match", () => {
    const tasks = [
      { id: 101, title: "Old_Bench", status: 2, weight: 15 },
      { id: 102, title: "Gyro_Spinner", status: 1, weight: 48.5 },
    ];
    expect(findRunningCloudTask(tasks)?.id).toBe(102);

    const noStatusOne = [
      { id: 101, title: "Old_Bench", status: 2, weight: 15 },
      { id: 103, title: "My_Bracket_v2", status: 0, weight: 22 },
    ];
    expect(findRunningCloudTask(noStatusOne, "My_Bracket")?.id).toBe(103);
    expect(findRunningCloudTask(noStatusOne, "Unrelated_Model")).toBeNull();
  });

  it("reconciles only newer finished tasks with density_ratio=1.0 and skips known/deleted/old tasks", () => {
    const spool = makeSpool({ id: 10, label_weight: 1000, weight_used: 200, remaining_g: 800 });
    const slots = [makeSlot(spool)];
    const existingPrints: PrintJob[] = [
      {
        id: 1,
        cloud_task_id: "5000",
        title: "Already_Imported",
        status: "completed",
        filament_grams: 30,
        duration_seconds: 1200,
      },
    ];

    const tasks = [
      // Older than maxKnownNumericId=5000 -> must NOT be deducted
      { id: 4999, title: "Very_Old_Print", status: 2, weight: 100, amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 100 }] },
      // Already imported -> must NOT be double deducted
      { id: 5000, title: "Already_Imported", status: 2, weight: 30, amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 30 }] },
      // Deleted by user -> must NOT come back
      { id: 5001, title: "Deleted_By_User", status: 2, weight: 40, amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 40 }] },
      // Still running -> must NOT be finalized yet
      { id: 5003, title: "Still_Running", status: 1, weight: 50, amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 50 }] },
      // Brand new completed task -> MUST be added and deducted cleanly (50g + 2% = 51g + 1.5g overhead = 52.5g)
      { id: 5002, title: "New_Offline_Print", status: 2, weight: 50, costTime: 3600, amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 50 }] },
    ];

    const res = reconcileFinishedCloudTasksOffline({
      tasks,
      existingPrints,
      spools: [spool],
      slots,
      deletedCloudTaskIds: ["5001"],
      wasteMultiplierPct: 2.0,
      perPrintOverheadG: 1.5,
    });

    expect(res.deductedCount).toBe(1);
    expect(res.newPrints).toHaveLength(1);
    expect(res.newPrints[0]!.cloud_task_id).toBe("5002");
    expect(res.newPrints[0]!.filament_grams).toBeCloseTo(52.5, 1);
    expect(res.newPrints[0]!.slot_breakdown?.[0]?.breakdown?.density_factor).toBe(1.0);
    expect(res.updatedSpools[0]!.weight_used).toBeCloseTo(252.5, 1);
    expect(res.updatedSpools[0]!.remaining_g).toBeCloseTo(747.5, 1);
  });

  it("refuses retroactive deduction when existingPrints has no known numeric cloud_task_id", () => {
    const spool = makeSpool();
    const res = reconcileFinishedCloudTasksOffline({
      tasks: [{ id: 5002, title: "Old_Cloud_Task", status: 2, weight: 50, amsDetailMapping: [{ amsId: 0, slotId: 0, weight: 50 }] }],
      existingPrints: [],
      spools: [spool],
      slots: [makeSlot(spool)],
    });
    expect(res.deductedCount).toBe(0);
    expect(res.newPrints).toHaveLength(0);
    expect(res.updatedSpools[0]!.remaining_g).toBe(800);
  });
});

import tasks from "../../../../tests/fixtures/cloud_tasks_grams.json";
import { materialConflict } from "../slotCheck";

it.each(tasks.material_checks)("checks polymer identity separately from colour", sample => {
  expect(materialConflict(sample.report, sample.reel)).toBe(sample.conflict);
});

it("uses the historical reel per slot and does not debit a replacement", () => {
  const task = tasks.historical_swap;
  const spools = [1, 2].map(id => makeSpool({ id, rgba: "000000FF" }));
  const slots = spools.map((spool, slot_id) => ({ ...makeSlot(spool), slot_id, assigned_at: "2026-01-03T10:00:00Z" }));
  const args = { tasks: [task], slots, existingPrints: [{ cloud_task_id: "800" } as PrintJob],
    spools, wasteMultiplierPct: 0, perPrintOverheadG: 0 };
  const unmatched = reconcileFinishedCloudTasksOffline(args);
  expect(unmatched.deductedCount).toBe(0);
  const observedSlots = new Map([[String(task.id), task.during]]);
  const result = reconcileFinishedCloudTasksOffline({ ...args, observedSlots });
  expect(result.updatedSpools.map(sp => sp.weight_used - 200)).toEqual(task.debit);
  expect(result.newPrints[0]?.slot_breakdown?.map(r => r.spool_id)).toEqual([2, 1]);
  const different = { ...task, amsDetailMapping: task.amsDetailMapping.map(item =>
    ({ ...item, targetColor: "000000FF", targetFilamentType: "PETG" })) };
  const conflict = reconcileFinishedCloudTasksOffline({ ...args, observedSlots, tasks: [different] });
  expect(conflict.updatedSpools.map(sp => sp.weight_used)).toEqual([200, 200]);
  expect(conflict.newPrints[0]?.slot_breakdown?.map(r => r.spool_id)).toEqual([null, null]);
});

import { findBestNonRfidSpoolMatch } from "../../store/storeHelpers";

it("requires a reel choice for identical dryer spools and rejects stale PLA in a locked AMS slot", () => {
  const reels = ["PLA", "PETG", "PETG"].map((material, i) =>
    makeSpool({ id: i + 1, rgba: "000000FF", is_rfid: false, material }));
  expect(findBestNonRfidSpoolMatch(reels, new Set(), "PETG", "000000FF")).toBeNull();
  const task = { ...tasks.historical_swap, amsDetailMapping: [{ ams: 0, weight: 45 }] };
  const args = { tasks: [task], existingPrints: [{ cloud_task_id: "800" } as PrintJob],
    spools: reels, wasteMultiplierPct: 0, perPrintOverheadG: 0 };
  function feed(index: number) {
    const slots = [{ ...makeSlot(reels[index]!), live_tray: { tray_type: "PETG", present: true }, manual_lock: true }];
    return reconcileFinishedCloudTasksOffline({ ...args, slots }).updatedSpools.map(sp => sp.weight_used);
  }
  expect(feed(0)).toEqual([200, 200, 200]);
  expect(feed(2)).toEqual([200, 200, 245]);
});

it("shows the slicer mass of A2 without charging heating time or other trays", () => {
  const task = tasks.single_feed_live;
  const spool = makeSpool({ remaining_g: task.stock });
  const params = { slots: [{ ...makeSlot(spool), slot_id: 1 }], spools: [spool],
    activeAmsId: 0, activeSlotId: 1, progressPct: 4, task };
  for (const [percent, layer] of task.phases) {
    const info = computeStandaloneActiveSpoolInfo({ ...params, progressPct: percent!, preparing: !layer });
    expect(info?.total_job_g).toBe(task.weight);
    expect(info?.plate_grams).toBe(task.weight);
    expect(info?.after_print_g).toBeCloseTo(task.remaining, 1);
    if (!layer) expect(info?.used_so_far_g).toBe(0);
  }
  expect(computeStandaloneActiveSpoolInfo({ ...params, task: null })?.risk_level).toBe("unknown");
  const noMap = { ...task, amsDetailMapping: [] };
  expect(computeStandaloneActiveSpoolInfo({ ...params, task: noMap })?.has_usage_estimate).toBe(false);
});

it("accepts either firmware ID but rejects ambiguous running tasks", () => {
  const running = { id: 70001, status: 1 };
  expect(findRunningCloudTask([running], "", "81001", "70001")).toBe(running);
  expect(findRunningCloudTask([running, { ...running, id: 81001 }], "", "81001", "70001")).toBeNull();
});

it("retains a PC forecast only for this printer, job and physical spool offline", () => {
  const sp = makeSpool({ remaining_g: 924 });
  const carry = { plan_source: "studio" as const, raw_estimated_total_g: 195.87, estimated_total_g: 201.29,
    plan_owner: { serial:"sim", task:"123", subtask:"124", captured:Date.now() }, spool_id:sp.id,
    plate_grams:195.87, active_ams_id:0, active_slot_id:1 };
  const base = { task:null, serial:"sim", taskId:"123", subtaskId:"124", progressPct:23, activeAmsId:0, activeSlotId:1,
    slots:[{ ...makeSlot(sp),slot_id:1 }], spools:[sp], carry };
  expect(computeStandaloneActiveSpoolInfo(base)).toMatchObject({
    plate_grams:195.87, estimated_total_g:201.29, after_print_g:722.7, plan_source:"studio",
  });
  for (const change of [{serial:"other"},{taskId:"125"},{subtaskId:"126"},{carry:{...carry,spool_id:20}}]) {
    expect(computeStandaloneActiveSpoolInfo({...base,...change})?.has_usage_estimate).toBe(false);
  }
  expect(sp.remaining_g).toBe(924);
});

describe("same job on PC and Android after PC shutdown", () => {
  const {open, task, printer} = tasks.phone_handoff;
  const saved = makeSpool();
  const installed = makeSpool({id: 15});
  const args = {printer, existingPrints:[open] as PrintJob[], spools:[saved,installed],
    slots:[{...makeSlot(installed),slot_id:1,assigned_at:"2026-03-06T14:00:00Z"}],
    tasks:[task,task], wasteMultiplierPct:0, perPrintOverheadG:0};
  it.each(["printing","finalizing","needs_review"])("updates %s once and keeps the prior reel and notes", status=>{
    const result = reconcileFinishedCloudTasksOffline({...args, existingPrints:[{...open,status}]});
    expect(result.newPrints).toEqual([]);
    expect(result.mergedPrints).toHaveLength(1);
    expect(result.mergedPrints[0]).toMatchObject({id:31,notes:"retain",status:"completed",
      grams_deducted:true,cloud_task_id:"888",filament_grams:45});
    expect(result.updatedSpools.map(s=>s.weight_used)).toEqual([245,200]);
    const retry = reconcileFinishedCloudTasksOffline({...args,existingPrints:result.mergedPrints,spools:result.updatedSpools});
    expect(retry.deductedCount).toBe(0);
    expect(retry.mergedPrints).toEqual(result.mergedPrints);
  });
  it("accepts a positive device-bound subtask id or an open cloud id",()=>{
    for(const row of [{...open,subtask_id:"888",reported_task_id:null},{...open,cloud_task_id:"888"}]){
      expect(reconcileFinishedCloudTasksOffline({...args,existingPrints:[row]}).deductedCount).toBe(1);
    }
  });
  it("refuses title guesses, conflicting identities and already billed jobs",()=>{
    for(const result of [
      reconcileFinishedCloudTasksOffline({...args,tasks:[{...task,id:999}]}),
      reconcileFinishedCloudTasksOffline({...args,tasks:[{...task,deviceId:"ANOTHER"}]}),
      reconcileFinishedCloudTasksOffline({...args,tasks:[{...task,deviceId:""}]}),
      reconcileFinishedCloudTasksOffline({...args,printer:{...printer,id:6}}),
      reconcileFinishedCloudTasksOffline({...args,existingPrints:[{...open,grams_deducted:true}]}),
      reconcileFinishedCloudTasksOffline({...args,existingPrints:[open,{...open,id:32}]}),
      reconcileFinishedCloudTasksOffline({...args,tasks:[task,{...task,id:777}]}),
      reconcileFinishedCloudTasksOffline({...args,deletedCloudTaskIds:["888"]})
    ]){
      expect(result.deductedCount).toBe(0);
      expect(result.newPrints).toEqual([]);
    }
  });
  it("keeps separate jobs with equal names and ignores an already billed LAN receipt",()=>{
    const old = {...open,id:19,status:"completed",cloud_task_id:"501",grams_deducted:true};
    const result = reconcileFinishedCloudTasksOffline({...args,existingPrints:[open,old],
      tasks:[task,{...task,id:501}]});
    expect(result.mergedPrints.map(p=>p.id)).toEqual([31,19]);
    const replay = reconcileFinishedCloudTasksOffline({...args,existingPrints:[old,{...open,status:"completed",grams_deducted:true}]});
    expect(replay.deductedCount).toBe(0);
  });
  it("preserves the plan on cancellation and avoids wrong materials and later weighing",()=>{
    const cancelled = reconcileFinishedCloudTasksOffline({...args,tasks:[{...task,status:3,weight:0,amsDetailMapping:[]}]});
    expect(cancelled.mergedPrints[0]).toMatchObject({id:31,status:"cancelled",filament_grams:0,planned_grams:45,grams_deducted:false});
    const clash = reconcileFinishedCloudTasksOffline({...args,tasks:[{...task,amsDetailMapping:[
      {...task.amsDetailMapping[0]!,filamentType:"PETG"}]}]});
    expect(clash.deductedCount).toBe(0);
    const weighed = reconcileFinishedCloudTasksOffline({...args,spools:[{...saved,last_weighed_at:"2026-03-07T00:00:00Z"}]});
    expect(weighed.deductedCount).toBe(0);
    const ambiguous = reconcileFinishedCloudTasksOffline({...args,existingPrints:[{...open,running_feed:{}}]});
    expect(ambiguous.deductedCount).toBe(0);
  });
});
