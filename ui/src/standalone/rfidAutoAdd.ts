/**
 * Zero-duplicate Bambu RFID matching & auto-add engine.
 * Verified against `tests/fixtures/rfid_dedupe_scenarios.json`.
 */
import type { Spool } from "../types/domain";
import {
  colorDistanceRgb,
  normalizeHex6,
  normalizeRgba,
  resolveBambuRfidColorName,
  resolveBambuRfidLine,
  type CatalogColorEntry,
} from "./bambuColors";
import { defaultDensityForMaterial } from "./accountingLocal";

export interface RfidTrayInput {
  ams_id: number;
  slot_id: number;
  tray_type: string;
  tray_sub_brands?: string;
  tray_info_idx?: string;
  tray_color: string;
  tag_uid?: string;
  tray_uuid?: string;
  remain?: number | null;
  tray_weight?: number;
}

export type RfidMatchDecision =
  | { action: "match_existing"; spool_id: number }
  | { action: "bind_existing"; spool_id: number; tag_uid: string; color_name: string }
  | {
      action: "create_new";
      draft: Omit<Spool, "id">;
    };

function cleanUid(v: string | undefined | null): string {
  const s = String(v || "").trim().toUpperCase();
  if (!s || /^0+$/.test(s)) return "";
  return s;
}

export function matchOrCreateBambuRfidSpool(
  existingSpools: Spool[],
  slotAssignmentSpoolId: number | null | undefined,
  tray: RfidTrayInput,
  extraCatalog?: CatalogColorEntry[],
): RfidMatchDecision {
  const uid = cleanUid(tray.tag_uid) || cleanUid(tray.tray_uuid);
  const line = resolveBambuRfidLine(tray.tray_type, tray.tray_sub_brands || "", tray.tray_info_idx || "");
  const rgba = normalizeRgba(tray.tray_color);
  const hex6 = normalizeHex6(rgba);
  const resolvedColor = resolveBambuRfidColorName(
    rgba,
    line.material,
    line.subtype,
    tray.tray_info_idx || "",
    extraCatalog,
  );

  const activeSpools = existingSpools.filter((s) => !s.archived);

  // 1. Hard UID match -> always reuse existing spool without duplicating
  if (uid) {
    const byUid = activeSpools.find(
      (s) => cleanUid(s.tag_uid) === uid || cleanUid(s.tray_uuid) === uid,
    );
    if (byUid) {
      return { action: "match_existing", spool_id: byUid.id };
    }
  }

  // 2. Manual spool already assigned in this slot with matching material + close color -> bind RFID UID
  if (slotAssignmentSpoolId !== null && slotAssignmentSpoolId !== undefined) {
    const slotSpool = activeSpools.find((s) => s.id === slotAssignmentSpoolId);
    if (slotSpool && !cleanUid(slotSpool.tag_uid)) {
      const matMatches =
        String(slotSpool.material || "").trim().toUpperCase() === line.material.toUpperCase();
      const dist = colorDistanceRgb(hex6, normalizeHex6(slotSpool.rgba));
      if (matMatches && dist <= 32) {
        return {
          action: "bind_existing",
          spool_id: slotSpool.id,
          tag_uid: uid,
          color_name:
            !slotSpool.color_name || slotSpool.color_name.startsWith("#")
              ? resolvedColor
              : slotSpool.color_name,
        };
      }
    }
  }

  // 3. Existing unbound manual Bambu spool with identical material + subtype + exact color
  const unboundManual = activeSpools.find((s) => {
    if (cleanUid(s.tag_uid) || s.is_rfid) return false;
    const sameMat = String(s.material || "").trim().toUpperCase() === line.material.toUpperCase();
    const sameSub =
      !line.subtype ||
      !s.subtype ||
      String(s.subtype).trim().toUpperCase() === line.subtype.toUpperCase();
    const dist = colorDistanceRgb(hex6, normalizeHex6(s.rgba));
    return sameMat && sameSub && dist <= 18;
  });
  if (unboundManual) {
    return {
      action: "bind_existing",
      spool_id: unboundManual.id,
      tag_uid: uid,
      color_name:
        !unboundManual.color_name || unboundManual.color_name.startsWith("#")
          ? resolvedColor
          : unboundManual.color_name,
    };
  }

  // 4. Genuine new RFID spool -> auto-create with official Bambu color name (never raw #HEX)
  const labelWeight = Math.max(100, Number(tray.tray_weight || 1000));
  const remainPct =
    tray.remain !== null && tray.remain !== undefined && Number.isFinite(tray.remain)
      ? Math.max(0, Math.min(100, Number(tray.remain)))
      : 100;
  const remainingG = Math.round(((labelWeight * remainPct) / 100) * 10) / 10;
  const weightUsed = Math.round((labelWeight - remainingG) * 10) / 10;

  return {
    action: "create_new",
    draft: {
      brand: "Bambu Lab",
      material: line.material,
      subtype: line.subtype,
      color_name: resolvedColor,
      rgba,
      label_weight: labelWeight,
      core_weight: 250,
      weight_used: weightUsed,
      remaining_g: remainingG,
      theoretical_remaining_g: remainingG,
      total_deducted_g: weightUsed,
      remaining_pct: remainPct,
      cost_per_kg: 80,
      density_g_cm3: defaultDensityForMaterial(line.material, line.subtype),
      tag_uid: uid,
      tray_uuid: cleanUid(tray.tray_uuid),
      tray_info_idx: String(tray.tray_info_idx || "").trim(),
      is_rfid: true,
      archived: false,
      notes: "",
    },
  };
}
