import { expect, it, vi } from "vitest";
import C from "../../../../tests/fixtures/slot_forecasts.json";
import type { AppSettings, LivePrinterState, PrinterConfig, SlotView } from "../../types/domain";
import { phoneForecasts, shortageAlerts, alignActive } from "../slotForecast";
import { studioPrinter } from "../studioFile";

const printer = { ams_type:"ams_lite", serial_number:C.serial } as PrinterConfig;
const settings = { waste_multiplier_pct:0, per_print_overhead_g:1.5 } as AppSettings;
const task = { id:C.task, deviceId:C.serial, status:1, weight:110,
  amsDetailMapping:C.mapping.map((ams,i) => ({ ams,weight:C.grams[i]! })) };
const slots = C.stock.map((g,i) => ({ ams_type:"ams_lite",ams_id:0,slot_id:i,
  spool:{ id:i+1, material:"PLA", remaining_g:g } })) as SlotView[];

it("carries four bays to the phone and warns once for A4 while A2 is feeding", () => {
  const live = { gcode_state:"RUNNING", task_id:String(C.task), active_tray:C.active, progress_pct:40,
    active_print_filament:{ active_ams_id:0, active_slot_id:1, spool_id:2 } } as LivePrinterState;
  const plan = phoneForecasts(live, printer, slots, settings, task)!;
  expect(plan.rows.map(r => r.planned_g)).toEqual(C.planned);
  expect(plan.rows.map(r => r.after_g)).toEqual(C.after);
  expect(plan.rows.map(r => r.shortfall_g)).toEqual(C.shortfall);
  live.slot_forecasts = plan;
  alignActive(live);
  expect(live.active_print_filament?.after_print_g).toBe(C.after[1]);
  const send = vi.fn();
  let saved = "";
  const storage = { getItem:()=>saved, setItem:(_key:string,v:string)=>{ saved=v; } };
  shortageAlerts(plan,storage,send);
  const resumed = phoneForecasts(live,printer,slots,settings)!;
  shortageAlerts(resumed,storage,send);
  expect(send).toHaveBeenCalledTimes(1);
  expect(send.mock.calls[0]![0].slot_id).toBe(3);
  shortageAlerts({...plan,rows:plan.rows.map(r=>({...r,risk:"safe"}))},storage,send);
  shortageAlerts(plan,storage,send);
  expect(send).toHaveBeenCalledTimes(2);
  live.task_id = "123";
  expect(phoneForecasts(live,printer,slots,settings,task)?.rows.every(r=>r.after_g===null)).toBe(true);
});

it("selects the fitted nozzle even when only the 0.4 preset is cached",()=>{
  expect(studioPrinter("N1",["Bambu Lab A1 mini 0.4 nozzle"],String(C.nozzle))).toBe("Bambu Lab A1 mini 0.8 nozzle");
});

it("drops the old archive on a confirmed nozzle change without clearing forecasts on a temporary swap report", async()=>{
  const {parseBambuMqttPayload} = await import("../mqttEngine");
  const live = { gcode_state:"RUNNING", task_id:String(C.task), active_tray:C.active, progress_pct:40 } as LivePrinterState;
  const paired = phoneForecasts(live,printer,slots,settings,task)!;
  live.slot_forecasts = {...paired,nozzle_mm:C.nozzle, rows:paired.rows.map(r=>({...r,source:"archive"}))};
  const frame = (stage:number)=>parseBambuMqttPayload({print:{
    gcode_state:"RUNNING",nozzle_diameter:"0.4",stg_cur:stage,mc_percent:41,
    ams:{tray_exist_bits:"0a",ams:[{id:"0",tray:[{id:"0",tray_type:"PLA",tag_uid:"123456789"},{id:"1"}]}]}
  }})!;
  const swap = frame(24);
  expect(swap.trays).toHaveLength(0);
  expect(swap.livePatch.ams_units?.[0]?.trayMask).toBe(10);
  expect(swap.livePatch.printer_info).toBeUndefined();
  expect(phoneForecasts({...live,...swap.livePatch},printer,slots,settings)?.rows[1]?.planned_g).toBe(C.planned[1]);
  expect(phoneForecasts({...live,...frame(0).livePatch},printer,slots,settings)?.rows[1]?.planned_g).toBeNull();
});

it("recovers A2 from the matching cloud profile and rejects ambiguous or mismatched slices",async()=>{
  const {plateUrl,headerForecast} = await import("../cloudPlate");
  expect(plateUrl(C.profileTask,C.profile)).toBe("https://model-file.bambulab.com/right");
  expect(plateUrl(C.profileTask,{...C.profile,profile_id:0})).toBeUndefined();
  expect(plateUrl(C.profileTask,{...C.profile,context:{plates:[
    {index:2,gcode:{url:"https://model-file.bambulab.com.example.org/file"}}]}})).toBeUndefined();
  const live = {active_tray:1, total_layers:60,plate_idx:2,printer_info:{stable_nozzle_diameter:"0.8"}} as LivePrinterState;
  expect(headerForecast(C.header,C.profileTask,live,slots[1]!,settings)?.row.after_g).toBe(51.25);
  expect(headerForecast(C.header.replace("0, 72.25","10, 62.25"),C.profileTask,live,slots[1]!,settings)).toBeUndefined();
  expect(headerForecast(C.header.replace("0.8","0.4"),C.profileTask,live,slots[1]!,settings)).toBeUndefined();
});

it("keeps the PC's per-tool 3MF corrections and skipped objects after switching to cloud", () => {
  const live = { gcode_state:"RUNNING", task_id:String(C.task), active_tray:C.active, progress_pct:40 } as LivePrinterState;
  const plan = phoneForecasts(live, printer, slots, settings, task)!;
  live.slot_forecasts = {...plan, rows:plan.rows.map(r => r.slot_id === 1 ?
    {...r, source:"3mf", raw_g: 45, planned_g: 46.5} : r)};
  const resumed = phoneForecasts(live, printer, slots, settings, task)!;
  expect(resumed.rows[1]).toMatchObject({source:"3mf", planned_g:46.5, after_g:78.5});
});

it("holds an idle feeder's last layer and applies no layer estimate after a skip or nozzle change", () => {
  const live = {gcode_state:"RUNNING", task_id:String(C.task), active_tray:1, total_layers:60, current_layer:2, progress_pct:5,
    active_print_filament:{active_ams_id:0,active_slot_id:1, spool_id:2}} as LivePrinterState;
  const source = phoneForecasts(live, printer, slots, settings, task)!;
  live.slot_forecasts = {...source, nozzle_mm:.8, plate:2, rows:source.rows.map(row => row.slot_id === 1 ?
    {...row, source:"3mf", planned_g:56.6, layer_usage:[[1,1525,2900],[3,4285,5660]]} : row)};
  live.slot_forecasts = phoneForecasts(live,printer,slots,settings);
  alignActive(live);
  expect(live.active_print_filament).toMatchObject({used_so_far_g:29, now_remaining_g:96,used_source:"gcode"});
  live.current_layer=3;
  alignActive(live);
  expect(live.active_print_filament?.used_so_far_g).toBe(42.85);
  for (const patch of [{skipped_ids:[5]}, {plate_idx:3}, {total_layers:100}, {printer_info:{stable_nozzle_diameter:"0.6"}}]) {
    expect(phoneForecasts({...live,...patch},printer,slots,settings)?.rows[1]?.layer_usage).toBeUndefined();
  }
});
