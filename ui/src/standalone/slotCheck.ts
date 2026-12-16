import type { SlotView, Spool } from "../types/domain";

type Tray = NonNullable<SlotView["live_tray"]>;
const material = (raw?: string) => String(raw || "").trim().toUpperCase().split(/[\s-]+/)[0];
const tag = (raw?: string) => {
  const value = String(raw || "").trim().toUpperCase();
  return value.length >= 8 && !/^0+$/.test(value) ? value : "";
};

export function slotReading(slot: SlotView): Tray | undefined {
  const tray = slot.live_tray ?? slot.hardware;
  if (!tray || tray.present === false) return;
  return { ...tray, tray_color: tray.tray_color || tray.rgba || tray.hex };
}

export function slotIssue(slot: SlotView) {
  const reading = slotReading(slot);
  const reported = material(reading?.tray_type);
  if (!reading) return;
  const spool = slot.spool;
  if (!spool) return reported ? "dash.no_link" : undefined;
  if (reported && material(spool.material) && reported !== material(spool.material)) return "dash.wrong_material";
  const a = tag(reading.tag_uid), b = tag(spool.tag_uid);
  const c = tag(reading.tray_uuid), d = tag(spool.tray_uuid);
  if ((c && d && c !== d) || (a && b && a !== b && b !== c && !(c && c === d))) return "dash.wrong_tag";
}

export function sameMaterialOptions(slot: SlotView, spools: Spool[]) {
  const reported = material(slotReading(slot)?.tray_type);
  return !reported ? spools : [...spools].sort((a, b) =>
    Number(material(b.material) === reported) - Number(material(a.material) === reported));
}
