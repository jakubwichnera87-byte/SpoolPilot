/**
 * Pure Bambu MQTT telemetry parser for standalone Android (and unit tests).
 * Verified against `tests/fixtures/mqtt_ams_telemetry.json`.
 */
import type { LivePrinterState } from "../types/domain";
import { normalizeRgba } from "./bambuColors";

export interface ParsedTrayTelemetry {
  ams_id: number;
  slot_id: number;
  tray_type: string;
  tray_sub_brands: string;
  tray_info_idx: string;
  tray_color: string;
  tray_uuid: string;
  tag_uid: string;
  remain: number | null;
  tray_weight: number;
  is_rfid: boolean;
}

export interface ParsedMqttUpdate {
  hasReading: boolean;
  livePatch: Partial<LivePrinterState>;
  trays: ParsedTrayTelemetry[];
  activeAmsId: number | null;
  activeSlotId: number | null;
}

function asNum(v: unknown, fallback = 0): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
}

function parseSingleTray(amsId: number, raw: Record<string, unknown>, fallbackSlot: number): ParsedTrayTelemetry | null {
  const trayType = String(raw.tray_type || "").trim();
  const trayColor = String(raw.tray_color || "").trim();
  if (!trayType && !trayColor) return null;

  const slotId = raw.id !== undefined ? asNum(raw.id, fallbackSlot) : fallbackSlot;
  const tagUid = String(raw.tag_uid || "").trim();
  const trayUuid = String(raw.tray_uuid || "").trim();
  const hasTag = [tagUid, trayUuid].some(id => id.length >= 8 && !/^0+$/.test(id));
  const weight = asNum(raw.tray_weight);
  const remainRaw = raw.remain !== undefined && raw.remain !== null ? Number(raw.remain) : null;

  return {
    ams_id: amsId,
    slot_id: amsId === 255 ? 0 : slotId,
    tray_type: trayType || "PLA",
    tray_sub_brands: String(raw.tray_sub_brands || "").trim(),
    tray_info_idx: String(raw.tray_info_idx || "").trim(),
    tray_color: normalizeRgba(trayColor || "808080FF"),
    tray_uuid: trayUuid,
    tag_uid: tagUid,
    remain: remainRaw !== null && Number.isFinite(remainRaw) && remainRaw >= 0 ? remainRaw : null,
    tray_weight: weight > 0 && weight <= 20000 ? weight : 1000,
    is_rfid: hasTag,
  };
}

export function resolveTrayNowToSlot(trayNow: number | string | null | undefined): {
  amsId: number | null;
  slotId: number | null;
} {
  if (trayNow === null || trayNow === undefined || trayNow === "") {
    return { amsId: null, slotId: null };
  }
  const n = Number(trayNow);
  if (!Number.isFinite(n) || n === 255 || n < 0) {
    return { amsId: null, slotId: null };
  }
  // External spool (Bambu sends 254 for vt_tray, 253 for secondary external spool on dual-nozzle)
  if (n === 254) {
    return { amsId: 255, slotId: 0 };
  }
  if (n === 253) {
    return { amsId: 254, slotId: 0 };
  }
  // AMS HT (128..252) or packed HT (>= 512)
  if (n >= 128 && n < 253) {
    return { amsId: n, slotId: 0 };
  }
  if (n >= 512 && n < 1024) {
    return { amsId: Math.floor(n / 4), slotId: n % 4 };
  }
  if (n >= 0 && n < 64) {
    return { amsId: Math.floor(n / 4), slotId: n % 4 };
  }
  return { amsId: null, slotId: null };
}

function validNumber(value: unknown): boolean {
  return (typeof value === "number" || (typeof value === "string" && value.trim() !== "")) &&
    Number.isFinite(Number(value));
}

function isReading(pr: Record<string, unknown>): boolean {
  if (typeof pr.gcode_state === "string" && pr.gcode_state.trim()) return true;
  if ([pr.nozzle_temper, pr.bed_temper, pr.mc_percent, pr.layer_num].some(validNumber)) return true;
  return [pr.ams, pr.vt_tray].some(v => v && typeof v === "object" && !Array.isArray(v) && Object.keys(v).length > 0);
}

export function parseBambuMqttPayload(rawPayload: unknown): ParsedMqttUpdate | null {
  if (!rawPayload || typeof rawPayload !== "object") return null;
  const root = rawPayload as Record<string, unknown>;
  const pr = (root.print && typeof root.print === "object" ? root.print : root) as Record<string, unknown>;

  const hasReading = isReading(pr);
  const livePatch: Partial<LivePrinterState> = {};
  if (typeof pr.gcode_state === "string" && pr.gcode_state.trim()) {
    livePatch.gcode_state = pr.gcode_state.trim().toUpperCase();
  }
  const nozzle = Number(String(pr.nozzle_diameter ?? "").replace(",", "."));
  if ([0.2,0.4,0.6,0.8].includes(nozzle) && ["IDLE","RUNNING","PAUSE","FINISH"].includes(livePatch.gcode_state ?? "")
      && ![4,24].includes(Number(pr.stg_cur))) {
    livePatch.printer_info = {stable_nozzle_diameter:String(nozzle)};
  }
  const speed = Number(pr.spd_lvl);
  if ([1, 2, 3, 4].includes(speed)) livePatch.speed_level = speed;
  if (validNumber(pr.mc_percent)) livePatch.progress_pct = Math.min(100, Math.max(0, asNum(pr.mc_percent, 0)));
  if (Array.isArray(pr.s_obj)) livePatch.skipped_ids = pr.s_obj.map(Number).filter(Number.isInteger);
  if (validNumber(pr.layer_num)) livePatch.current_layer = asNum(pr.layer_num, 0);
  if (Number.isInteger(Number(pr.plate_idx)) && Number(pr.plate_idx) > 0) livePatch.plate_idx = Number(pr.plate_idx);
  if (pr.total_layer_num !== undefined) livePatch.total_layers = asNum(pr.total_layer_num, 0);
  if (pr.mc_remaining_time !== undefined) livePatch.remaining_minutes = asNum(pr.mc_remaining_time, 0);
  if (validNumber(pr.nozzle_temper)) livePatch.nozzle_temp = asNum(pr.nozzle_temper, 0);
  if (pr.nozzle_target_temper !== undefined) livePatch.nozzle_target = asNum(pr.nozzle_target_temper, 0);
  if (validNumber(pr.bed_temper)) livePatch.bed_temp = asNum(pr.bed_temper, 0);
  if (pr.bed_target_temper !== undefined) livePatch.bed_target = asNum(pr.bed_target_temper, 0);
  if (pr.chamber_temper !== undefined) livePatch.chamber_temp = asNum(pr.chamber_temper, 0);
  if (typeof pr.subtask_name === "string") livePatch.subtask_name = pr.subtask_name;
  if (typeof pr.task_id === "number" || typeof pr.task_id === "string") livePatch.task_id = String(pr.task_id).trim();
  if (pr.subtask_id != null && (typeof pr.subtask_id === "number" || typeof pr.subtask_id === "string")) {
    livePatch.subtask_id = String(pr.subtask_id).trim();
  }

  const trays: ParsedTrayTelemetry[] = [];
  let activeAmsId: number | null = null;
  let activeSlotId: number | null = null;

  const amsObj = pr.ams && typeof pr.ams === "object" ? (pr.ams as Record<string, unknown>) : null;
  if (amsObj) {
    if (amsObj.tray_now != null && amsObj.tray_now !== "") {
      const n = Number(amsObj.tray_now);
      if (Number.isFinite(n)) livePatch.active_tray = n;
      const mapped = resolveTrayNowToSlot(amsObj.tray_now as string | number);
      activeAmsId = mapped.amsId;
      activeSlotId = mapped.slotId;
    }
    const parseMask = (rawBits: unknown): number | undefined =>
      typeof rawBits === "number" && Number.isSafeInteger(rawBits) && rawBits >= 0
        ? rawBits
        : typeof rawBits === "string" && /^(0x)?[0-9a-f]+$/i.test(rawBits.trim())
          ? parseInt(rawBits.trim(), 16)
          : undefined;
    const globalMask = parseMask(amsObj.tray_exist_bits);
    const units = Array.isArray(amsObj.ams) ? (amsObj.ams as Array<Record<string, unknown>>) : [];
    if (units.length > 0) {
      livePatch.ams_units = units.map((u) => {
        const uid = asNum(u.id, 0);
        const unitMask = parseMask(u.tray_exist_bits);
        const trayMask = unitMask !== undefined
          ? unitMask
          : (globalMask !== undefined && uid >= 0 && uid < 4 ? (globalMask >> (uid * 4)) & 0xF : undefined);
        const rawTrays = Array.isArray(u.tray) ? (u.tray as Array<Record<string, unknown>>) : [];
        rawTrays.forEach((tr, idx) => {
          if (trayMask != null && !(trayMask & (1 << asNum(tr.id,idx)))) return;
          const parsed = parseSingleTray(uid, tr, idx);
          if (parsed) trays.push(parsed);
        });
        return {
          id: uid,
          humidity: (u.humidity as string | number | null) ?? null,
          temp: (u.temp as string | number | null) ?? null,
          trays: rawTrays, ...(trayMask != null && {trayMask}),
        };
      });
    }
  }

  const vtTray = pr.vt_tray && typeof pr.vt_tray === "object" ? (pr.vt_tray as Record<string, unknown>) : null;
  if (vtTray) {
    const parsedExt = parseSingleTray(255, vtTray, 0);
    if (parsedExt) trays.push(parsedExt);
  }

  if (hasReading) {
    livePatch.online = true;
    livePatch.mqtt_connected = true;
    livePatch.awaiting_report = false;
  } else if (!Object.keys(livePatch).length && !trays.length) return null;
  return { hasReading, livePatch, trays, activeAmsId, activeSlotId };
}
