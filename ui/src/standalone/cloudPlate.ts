import type { AppSettings, LivePrinterState, SlotView } from "../types/domain";
import { nativeHttpRequestAsync } from "../platform/androidBridge";
import { apiClient } from "../platform/transport";
import { type CloudTaskPayload } from "./cloudSync";
import { bayResult } from "./slotForecast";
import { plainSummary } from "./studioFile";
import { materialConflict, slotIssue } from "./slotCheck";
import { buildFilamentAccountingBreakdown, wasteForMaterial } from "./accountingLocal";

type Profile = { profile_id?: number|string; model_id?: number|string;
  context?: { plates?: { index?: number; gcode?: { url?: string } }[] } };

export function plateUrl(task: CloudTaskPayload, response: Profile) {
  if (String(response.profile_id) !== String(task.profileId) || String(response.model_id) !== String(task.modelId)) return;
  const plates = response.context?.plates?.filter(p => Number(p.index) === Number(task.plateIndex));
  const raw = plates?.length === 1 && plates[0]?.gcode?.url;
  if (!raw || raw.length > 8192 || /[^!-~]|[#\\]/.test(raw)) return;
  const url = new URL(raw);
  if (url.protocol !== "https:" || url.port || url.username || url.password) return;
  const modelBucket = /^(or-cloud-model-prod\.)?s3(\.dualstack)?\.[a-z0-9-]+\.amazonaws\.com$/;
  if (["model-file.bambulab.com","model-file.bambulab.cn"].includes(url.hostname) ||
      (modelBucket.test(url.hostname) && (url.hostname.startsWith("or-cloud-model-prod.") ||
       url.pathname.startsWith("/or-cloud-model-prod/")))) return raw;
}

export function headerForecast(text:string, task:CloudTaskPayload, live:LivePrinterState, slot:SlotView, settings:AppSettings) {
  const sp = slot.spool;
  if (!sp || slotIssue(slot) || slot.slot_id !== live.active_tray || slot.ams_id !== 0 ||
      (live.plate_idx && live.plate_idx !== Number(task.plateIndex))) return;
  const layers = Number(text.match(/^;\s*total layer number\s*[:=]\s*(\d+)/im)?.[1]);
  const nozzle = Number(text.match(/^;\s*nozzle_diameter\s*[:=]\s*(0[.,]\d+)/im)?.[1]?.replace(",","."));
  const fitted = Number(live.printer_info?.stable_nozzle_diameter);
  if (!layers || layers !== live.total_layers || (fitted && fitted !== nozzle)) return;
  const line = text.match(/^;\s*filament used \[g\]\s*[:=]\s*([^\r\n]+)/im)?.[1];
  if (!line || line.trim().split(/[,;\s]+/).some(v => !Number.isFinite(Number(v)) || Number(v)<0)) return;
  const parsed = plainSummary(text);
  // Without a complete project-to-tray map a multi-tool header is ambiguous.
  const grams = parsed.strands[0]?.grams;
  if (parsed.strands.length !== 1 || !grams || grams > 10000 || Math.abs((parsed.grams ?? 0)-grams)>.05 ||
      materialConflict(sp.material,parsed.strands[0]?.material) ||
      (Number(task.weight)>0 && Math.abs(grams-Number(task.weight))>.05)) return;
  const total = buildFilamentAccountingBreakdown(grams,{
    ...wasteForMaterial(settings.waste_multiplier_pct, settings.material_waste_factors,
      sp.material,sp.subtype,settings.per_nozzle_calibration === false ? null : nozzle,settings.per_material_calibration), startup_overhead_g:settings.per_print_overhead_g, add_overhead:true,
  }).total_g;
  return {row:bayResult(slot,"profile",grams,total), nozzle:nozzle || null};
}

let lastKey = "", retryAt = 0;
export async function fetchPlateHeader(host:string, token:string, task:CloudTaskPayload, serial:string, valid:()=>boolean) {
  const model = String(task.modelId || ""), profile = String(task.profileId || "");
  if (!valid() || !/^[a-zA-Z0-9_-]{1,128}$/.test(model) || ["0","-1"].includes(model) ||
      !/^[1-9]\d{0,19}$/.test(profile) || !/^[1-9]\d{0,3}$/.test(String(task.plateIndex)) ||
      task.amsDetailMapping?.some(item=>Number(item.weight || 0)!==0)) return;
  const key = [serial,task.id,model,profile,task.plateIndex].join("/");
  if (lastKey === key && Date.now()<retryAt) return;
  lastKey=key;
  retryAt=Date.now()+300000;
  const response = await apiClient.requestAbsolute<Profile>(
    host+"/v1/iot-service/api/user/profile/"+profile+"?model_id="+encodeURIComponent(model),
    {bearerToken:token, timeoutMs:10000});
  const url = plateUrl(task,response);
  if (!url || !valid()) return;
  const result = await nativeHttpRequestAsync("PLATE_HEADER",url,{},"",16000);
  if (result.status===200 && valid()) return result.body;
}
