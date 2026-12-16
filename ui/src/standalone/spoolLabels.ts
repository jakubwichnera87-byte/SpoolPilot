import qrcode from "qrcode-generator";
import type { Language, Spool } from "../types/domain";

type Identity = Pick<Spool, "id" | "client_uuid" | "created_at">;
const alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

export function newSpoolIdentity() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, n => n.toString(16).padStart(2, "0")).join("");
}

/** A local lookup key, never a URL, access token or instruction. New offline
 * spools keep their UUID when sync replaces their temporary database ID. */
export function labelCode(spool: Identity): string | null {
  const key = spool.client_uuid?.trim() || (spool.id > 0 && spool.created_at
    ? [spool.id, spool.created_at].join("/") : null);
  if (!key) return null;
  let hash = 14695981039346656037n;
  for (const byte of new TextEncoder().encode(key)) {
    hash = BigInt.asUintN(64, (hash ^ BigInt(byte)) * 1099511628211n);
  }
  let text = "";
  for (let n = 0; n < 10; n++) {
    text += alphabet[Number(hash & 31n)];
    hash >>= 5n;
  }
  return "SP-" + text.slice(0, 5) + "-" + text.slice(5);
}

export function parseLabel(text: string) {
  const code = text.trim().toUpperCase().replace(/[- ]/g, "");
  return /^SP[0-9A-HJKMNP-TV-Z]{10}$/.test(code) ? "SP-" + code.slice(2, 7) + "-" + code.slice(7) : null;
}

export function labelImage(code: string) {
  if (!parseLabel(code)) throw new Error("Invalid label");
  const qr = qrcode(0, "Q");
  qr.addData(code, "Alphanumeric");
  qr.make();
  return qr.createDataURL(5, 20);
}

function escapeText(text: string | null | undefined) {
  return String(text ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

export type Paper = "a4" | "roll";
export const maxLabels = 100;
export function labelDocument(spools: Spool[], paper: Paper, language: Language) {
  if (!spools.length || spools.length > maxLabels) throw new RangeError("Label count");
  const used = new Set<string>();
  const entries = spools.map(sp => {
    const code = labelCode(sp);
    if (!code || used.has(code)) throw new Error("Ambiguous label");
    used.add(code);
    const color = /^#?[a-f0-9]{6}([a-f0-9]{2})?$/i.test(sp.rgba)
      ? "#" + sp.rgba.replace("#", "").slice(0, 6) : "white";
    const name = [sp.material, sp.subtype].filter(Boolean).join(" ");
    const core = Number.isFinite(sp.core_weight) && sp.core_weight > 0
      ? (language === "pl" ? "Tara " : "Tare ") + sp.core_weight.toLocaleString(language) + " g" : "";
    return `<article><img width="145" height="145" src="${labelImage(code)}" alt="${code}"><section>
<b><i style="background:${color}"></i>${escapeText(name)}</b>
<div>${escapeText(sp.color_name)}</div>
<div>${escapeText(sp.brand)}</div>
<div>${escapeText(core)}</div>
<code>${code}</code></section></article>`;
  });
  const a4 = paper === "a4";
  return `<!doctype html><html lang="${language === "pl" ? "pl" : "en"}"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>SpoolPilot · ${language === "pl" ? "Etykiety szpul" : "Spool labels"}</title>
<style>
@page{size:${a4 ? "A4 portrait;margin:10mm" : "50mm 25mm;margin:0"}}
*{box-sizing:border-box}body{margin:0;color:#111;background:#fff;font:8pt/1.26 Arial,sans-serif}
article{display:inline-flex;vertical-align:top;align-items:center;width:50mm;height:25mm;break-inside:avoid;
${a4 ? "border:0.15mm dashed #aaa;margin:0 2mm 1mm 0" : "display:flex"}}
${a4 ? "" : "article+article{break-before:page}"}
img{image-rendering:pixelated;width:20mm;height:20mm;flex:none}
section{min-width:0;flex:1;padding-right:1.2mm}div,b,code{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
i{display:inline-block;width:2.4mm;height:2.4mm;border:0.15mm solid #888;border-radius:50%;margin-right:1mm;print-color-adjust:exact}
code{font:bold 8pt monospace;margin-top:.7mm} @media screen{article{outline:1px solid #ccc}}
</style><body>${entries.join("")}</body></html>`;
}
