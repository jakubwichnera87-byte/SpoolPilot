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
  // External spool (Bambu sends 254 for vt_tray)
  if (n === 254) {
    return { amsId: 255, slotId: 0 };
  }
  // AMS HT (128..135)
  if (n >= 128 && n <= 135) {
    return { amsId: n, slotId: 0 };
  }
  return { amsId: Math.floor(n / 4), slotId: n % 4 };
}

export function parseBambuMqttPayload(rawPayload: unknown): ParsedMqttUpdate | null {
  if (!rawPayload || typeof rawPayload !== "object") return null;
  const root = rawPayload as Record<string, unknown>;
  const pr = (root.print && typeof root.print === "object" ? root.print : root) as Record<string, unknown>;

  const livePatch: Partial<LivePrinterState> = { online: true, mqtt_connected: true };
  if (typeof pr.gcode_state === "string" && pr.gcode_state) {
    livePatch.gcode_state = pr.gcode_state.toUpperCase();
  }
  const speed = Number(pr.spd_lvl);
  if ([1, 2, 3, 4].includes(speed)) livePatch.speed_level = speed;
  if (pr.mc_percent !== undefined) livePatch.progress_pct = Math.min(100, Math.max(0, asNum(pr.mc_percent, 0)));
  if (pr.layer_num !== undefined) livePatch.current_layer = asNum(pr.layer_num, 0);
  if (pr.total_layer_num !== undefined) livePatch.total_layers = asNum(pr.total_layer_num, 0);
  if (pr.mc_remaining_time !== undefined) livePatch.remaining_minutes = asNum(pr.mc_remaining_time, 0);
  if (pr.nozzle_temper !== undefined) livePatch.nozzle_temp = asNum(pr.nozzle_temper, 0);
  if (pr.nozzle_target_temper !== undefined) livePatch.nozzle_target = asNum(pr.nozzle_target_temper, 0);
  if (pr.bed_temper !== undefined) livePatch.bed_temp = asNum(pr.bed_temper, 0);
  if (pr.bed_target_temper !== undefined) livePatch.bed_target = asNum(pr.bed_target_temper, 0);
  if (pr.chamber_temper !== undefined) livePatch.chamber_temp = asNum(pr.chamber_temper, 0);
  if (typeof pr.subtask_name === "string") livePatch.subtask_name = pr.subtask_name;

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
    const units = Array.isArray(amsObj.ams) ? (amsObj.ams as Array<Record<string, unknown>>) : [];
    if (units.length > 0) {
      livePatch.ams_units = units.map((u) => {
        const uid = asNum(u.id, 0);
        const rawTrays = Array.isArray(u.tray) ? (u.tray as Array<Record<string, unknown>>) : [];
        rawTrays.forEach((tr, idx) => {
          const parsed = parseSingleTray(uid, tr, idx);
          if (parsed) trays.push(parsed);
        });
        return {
          id: uid,
          humidity: (u.humidity as string | number | null) ?? null,
          temp: (u.temp as string | number | null) ?? null,
          trays: rawTrays,
        };
      });
    }
  }

  const vtTray = pr.vt_tray && typeof pr.vt_tray === "object" ? (pr.vt_tray as Record<string, unknown>) : null;
  if (vtTray) {
    const parsedExt = parseSingleTray(255, vtTray, 0);
    if (parsedExt) trays.push(parsedExt);
  }

  if (Object.keys(livePatch).length === 2 && !trays.length) return null;
  return { livePatch, trays, activeAmsId, activeSlotId };
}
