import { expect, it } from "vitest";
import type { ActivePrintFilament, LivePrinterState } from "../../types/domain";
import { coolingAfterLayers, displayedStock } from "../cooling";

const frame = {gcode_state:"RUNNING",online:true,progress_pct:95,total_layers:100,current_layer:100,
  nozzle_temp:120,nozzle_target:0,bed_temp:55,bed_target:0} as LivePrinterState;
it("labels the cooling script without changing the job state or stock",()=>{
  const info={has_usage_estimate:true,now_remaining_g:62,after_print_g:55} as ActivePrintFilament;
  expect(coolingAfterLayers(frame)).toBe(true);
  expect(displayedStock(info,true)).toEqual({grams:55,forecast:true});
  expect(displayedStock({...info,used_source:"printer"},true)).toEqual({grams:62,forecast:false});
  expect(info.now_remaining_g).toBe(62);
  expect(frame.gcode_state).toBe("RUNNING");
});
it("keeps real print, pause, offline and terminal states distinct",()=>{
  for(const changes of [{current_layer:99},{nozzle_target:210},{bed_target:60},{nozzle_temp:210},{progress_pct:2},
    {online:false},{awaiting_report:true},{gcode_state:"PAUSE"},{gcode_state:"FINISH"},{gcode_state:"FAILED"}]){
    expect(coolingAfterLayers({...frame,...changes} as LivePrinterState)).toBe(false);
  }
});
