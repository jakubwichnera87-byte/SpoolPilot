/**
 * Backup-Aware AMS Auto-Refill runout check (inspired by Bambuddy #1762).
 * 1:1 parity mirror of `backend/services/ams_backup.py`, verified against
 * shared golden fixture `tests/fixtures/ams_backup_runout.json`.
 */
import type { AmsBackupSpoolCandidate, SlotView, Spool } from "../types/domain";

function normBaseMaterial(raw: unknown): string {
  const txt = String(raw || "")
    .trim()
    .toUpperCase();
  if (!txt) return "";
  return txt.split(/[\s\-_/]+/)[0] || "";
}

function normSubtype(raw: unknown): string {
  return String(raw || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "");
}

function hexToRgb(raw: unknown): [number, number, number] | null {
  const s = String(raw || "")
    .trim()
    .replace(/^#/, "");
  if (s.length >= 6 && /^[0-9a-fA-F]{6}/.test(s)) {
    return [
      parseInt(s.slice(0, 2), 16),
      parseInt(s.slice(2, 4), 16),
      parseInt(s.slice(4, 6), 16),
    ];
  }
  return null;
}

function rgbDistance(hexA: unknown, hexB: unknown): number {
  const a = hexToRgb(hexA);
  const b = hexToRgb(hexB);
  if (!a || !b) return 999.0;
  return Math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2);
}

function formatAmsSlotLabel(amsId: number, slotId: number): string {
  if (amsId >= 0 && amsId < 26) {
    return `AMS ${String.fromCharCode(65 + amsId)}${slotId + 1}`;
  }
  return `Slot ${amsId}:${slotId + 1}`;
}

export interface AmsBackupSpoolInput {
  id?: number | null;
  material?: string | null;
  subtype?: string | null;
  color_name?: string | null;
  hex?: string | null;
  rgba?: string | null;
  remaining_g?: number | null;
}

export interface AmsBackupSlotInput {
  ams_id: number;
  slot_id: number;
  label?: string | null;
  title?: string | null;
  spool?: AmsBackupSpoolInput | Spool | null;
}

export interface AmsBackupEvaluationResult {
  backup_spools: AmsBackupSpoolCandidate[];
  pooled_after_print_g: number | null;
  backup_covered: boolean;
}

export function evaluateAmsBackupCoverage(params: {
  active_spool: AmsBackupSpoolInput | Spool | null | undefined;
  active_ams_id: number | null | undefined;
  active_slot_id: number | null | undefined;
  slots: Array<AmsBackupSlotInput | SlotView>;
  after_print_g: number | null | undefined;
  drift_margin_g?: number;
  color_tolerance?: number;
}): AmsBackupEvaluationResult {
  const {
    active_spool,
    active_ams_id,
    active_slot_id,
    slots,
    after_print_g,
    drift_margin_g = 10.0,
    color_tolerance = 28.0,
  } = params;

  const roundedAfter =
    after_print_g !== null && after_print_g !== undefined && Number.isFinite(Number(after_print_g))
      ? Math.round(Number(after_print_g) * 10) / 10
      : null;

  const emptyRes: AmsBackupEvaluationResult = {
    backup_spools: [],
    pooled_after_print_g: roundedAfter,
    backup_covered: false,
  };

  if (
    !active_spool ||
    active_ams_id === null ||
    active_ams_id === undefined ||
    active_slot_id === null ||
    active_slot_id === undefined
  ) {
    return emptyRes;
  }

  const actAms = Math.trunc(Number(active_ams_id));
  const actSlot = Math.trunc(Number(active_slot_id));
  if (!Number.isFinite(actAms) || actAms < 0 || actAms >= 26) {
    return emptyRes;
  }

  const actId = typeof active_spool.id === "number" ? active_spool.id : null;
  const actMat = normBaseMaterial(active_spool.material);
  const actSub = normSubtype(active_spool.subtype);
  const actHex = (active_spool as AmsBackupSpoolInput).hex || active_spool.rgba || "";
  if (!actMat) {
    return emptyRes;
  }

  const backups: AmsBackupSpoolCandidate[] = [];
  const seenSpoolIds = new Set<number>();
  if (actId !== null) seenSpoolIds.add(actId);

  for (const sl of slots || []) {
    const slAms = Math.trunc(Number(sl.ams_id));
    const slSlot = Math.trunc(Number(sl.slot_id));
    if (!Number.isFinite(slAms) || !Number.isFinite(slSlot)) continue;
    if (slAms < 0 || slAms >= 26) continue;
    if (slAms === actAms && slSlot === actSlot) continue;

    const sp = sl.spool;
    if (!sp || typeof sp !== "object") continue;

    const spId = typeof sp.id === "number" ? sp.id : null;
    if (spId !== null && seenSpoolIds.has(spId)) continue;

    const remG = Math.max(0.0, Number(sp.remaining_g || 0));
    if (remG < 5.0) continue;

    const spMat = normBaseMaterial(sp.material);
    if (spMat !== actMat) continue;

    const spSub = normSubtype(sp.subtype);
    if (actSub && spSub && spSub !== actSub) continue;

    const spHex = (sp as AmsBackupSpoolInput).hex || sp.rgba || "";
    if (rgbDistance(actHex, spHex) > color_tolerance) continue;

    if (spId !== null) seenSpoolIds.add(spId);

    const labelParts = [
      String(sp.material || "").trim(),
      String(sp.subtype || "").trim(),
      String(sp.color_name || "").trim(),
    ].filter(Boolean);
    const spLabel = labelParts.join(" ") || `Spool #${spId ?? 0}`;
    const cleanHex = hexToRgb(spHex)
      ? `#${String(spHex).trim().replace(/^#/, "").slice(0, 6)}`
      : "";

    const rawSlotLabel = (sl as AmsBackupSlotInput).label || (sl as AmsBackupSlotInput).title;
    backups.push({
      slot_label: String(rawSlotLabel || formatAmsSlotLabel(slAms, slSlot)),
      ams_id: slAms,
      slot_id: slSlot,
      spool_id: spId ?? 0,
      spool_label: spLabel,
      remaining_g: Math.round(remG * 10) / 10,
      hex: cleanHex,
    });
  }

  backups.sort((a, b) => {
    if (b.remaining_g !== a.remaining_g) return b.remaining_g - a.remaining_g;
    if (a.ams_id !== b.ams_id) return a.ams_id - b.ams_id;
    return a.slot_id - b.slot_id;
  });

  const pooledBackupG = backups.reduce((acc, b) => acc + b.remaining_g, 0);

  if (roundedAfter === null) {
    return {
      backup_spools: backups,
      pooled_after_print_g: null,
      backup_covered: false,
    };
  }

  const pooledAfter = Math.round((Number(after_print_g) + pooledBackupG) * 10) / 10;
  const needsBackup = Number(after_print_g) < drift_margin_g;
  const covered = Boolean(backups.length > 0 && needsBackup && pooledAfter >= drift_margin_g);

  return {
    backup_spools: backups,
    pooled_after_print_g: pooledAfter,
    backup_covered: covered,
  };
}
