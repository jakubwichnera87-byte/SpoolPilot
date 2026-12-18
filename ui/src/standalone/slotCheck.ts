import type { SlotView, Spool } from "../types/domain";

type Tray = NonNullable<SlotView["live_tray"]>;
const material = (raw?: string) => String(raw || "").trim().toUpperCase().split(/[\s-]+/)[0];
// Keep family names consistent with the server, including PET-G and PLA+.
export function materialConflict(a?: string, b?: string): boolean {
  const family = (raw?: string) => String(raw || "").trim().toUpperCase().replace(/PET-G/g, "PETG")
    .split(/\s+/)[0]?.replace(/\++$/, "").replace(/-(HF|BASIC|MATTE|SILK|PRO)$/, "");
  const left = family(a), right = family(b);
  return !!left && !!right && left !== right;
}
export const tag = (raw?: string) => {
  const value = String(raw || "").trim().toUpperCase();
  return value.length >= 8 && !/^0+$/.test(value) ? value : "";
};

export function slotReading(slot: SlotView): Tray | undefined {
  const tray = slot.live_tray ?? slot.hardware;
  if (!tray || tray.present === false) return;
  return { ...tray, tray_color: tray.tray_color || tray.rgba || tray.hex };
}

export function slotIssue(slot: SlotView): "dash.no_link" | "dash.wrong_material" | "dash.wrong_tag" | undefined {
  const reading = slotReading(slot);
  const reported = material(reading?.tray_type);
  if (!reading || slot.dryer_feed?.active) return;
  const spool = slot.spool;
  if (!spool) return reported ? "dash.no_link" : undefined;
  if (materialConflict(reading.tray_type, spool.material)) return "dash.wrong_material";
  const a = tag(reading.tag_uid), b = tag(spool.tag_uid);
  const c = tag(reading.tray_uuid), d = tag(spool.tray_uuid);
  if (slot.ams_type === "ams_lite" && (a || c) && ![a,c].some(id => id && (id === b || id === d)))
    return "dash.wrong_tag";
  if ((c && d && c !== d) || (a && b && a !== b && b !== c && !(c && c === d))) return "dash.wrong_tag";
}

// Rank explicit tag and tray readings ahead of guesses. An exact color is just a hint.
export function mountOptions(slot: SlotView, spools: Spool[], slots: SlotView[], online: boolean, query: string, free: boolean) {
  const reading = online ? slotReading(slot) : undefined;
  const reported = material(reading?.tray_type);
  const shade = (hex?: string) => String(hex || "").replace(/^#/, "").slice(0, 6).toUpperCase();
  const color = shade(reading?.tray_color);
  const tags = [tag(reading?.tag_uid), tag(reading?.tray_uuid)].filter(Boolean);
  const q = query.trim().toLowerCase();
  const mounts = new Map<number, SlotView>();
  for (const sl of slots) {
    const id = sl.spool_id ?? sl.spool?.id;
    if (id) mounts.set(id, sl);
  }
  return spools.flatMap(sp => {
    if (sp.archived) return [];
    const source = mounts.get(sp.id);
    const current = source && source.ams_id === slot.ams_id && source.slot_id === slot.slot_id;
    const owner = sp.other_mount;
    const from = owner ? (owner.name || "#" + owner.printer_id) + " · " + owner.label : source?.title;
    if (free && (from || sp.dryer_active || sp.remaining_g <= 0)) return [];
    const fields = [sp.brand, sp.material, sp.subtype, sp.color_name, sp.ean_barcode,
      "#" + sp.id, "#" + shade(sp.rgba), sp.storage_location, from];
    if (q && !fields.filter(Boolean).join(" ").toLowerCase().includes(q)) return [];
    const match = !!reported && material(sp.material) === reported;
    const rgb = match && /^[A-F0-9]{6}$/.test(color) && shade(sp.rgba) === color;
    const identified = tags.some(id => [tag(sp.tag_uid), tag(sp.tray_uuid)].includes(id));
    const issue = reading ? slotIssue({ ...slot, spool: sp }) : undefined;
    const rank = (identified ? 20 : 0) + (rgb ? 8 : match ? 4 : 0) + (current ? 2 : 0) +
      (from || sp.dryer_active || sp.remaining_g <= 0 ? 0 : 1);
    return [{ sp, from, current, match, rgb, identified, issue, rank, locked: source?.manual_lock }];
  }).sort((a, b) => b.rank - a.rank);
}
