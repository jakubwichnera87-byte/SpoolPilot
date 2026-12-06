"""AI Filament Spool Label & Barcode Scanner for SpoolPilot v8.2.0.

Uses Google Gemini Vision (`gemini-3-flash-preview` with automatic fallback to `gemini-3.1-flash-lite`)
to extract brand, material, subtype, color name, hex color, net/tare weights, print temperatures,
diameter, and EAN/UPC barcode from any spool label or box photo, then enriches against SpoolPilot's
color_catalog and spool_catalog tare database.
"""

from __future__ import annotations

import base64
import json
import logging
import math
import re
from typing import Any

import httpx

from .bambu_cloud import color_distance, hex6

logger = logging.getLogger(__name__)

SCANNER_GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash-lite",
)

# Built-in fallback brand tare weights (g) if spool_catalog lookup has no closer match
BRAND_TARE_HINTS: dict[str, float] = {
    "bambu lab": 250.0,
    "bambu": 250.0,
    "sunlu": 195.0,
    "jayo": 195.0,
    "esun": 140.0,
    "polymaker": 140.0,
    "prusament": 200.0,
    "fiberlogy": 240.0,
    "devil design": 230.0,
    "rosa3d": 165.0,
    "spectrum": 220.0,
    "elegoo": 150.0,
    "eryone": 150.0,
    "creality": 185.0,
    "overture": 145.0,
}

# Material default temperature envelopes if not printed on the label
MATERIAL_TEMP_DEFAULTS: dict[str, tuple[int, int, int]] = {
    "PLA": (195, 225, 60),
    "PETG": (230, 255, 75),
    "TPU": (215, 235, 45),
    "ABS": (245, 270, 100),
    "ASA": (250, 275, 100),
    "PC": (260, 285, 105),
    "PA": (265, 295, 95),
    "PVA": (190, 210, 50),
}

LABEL_SCAN_PROMPT = """You are a 3D printing filament spool label OCR & catalog expert.
Inspect this photo of a 3D printing filament spool label, box, sticker, or barcode.
Extract ALL visible filament specifications and return ONLY a single valid JSON object (no markdown fences, no commentary) with these exact keys:
{
  "brand": "Manufacturer name (e.g. Bambu Lab, Sunlu, eSUN, Rosa3D, Devil Design, Prusament, Polymaker, Elegoo, Creality, Fiberlogy, Spectrum, Generic)",
  "material": "Base polymer family (PLA, PETG, TPU, ABS, ASA, PC, PA, PVA, PET, HIPS)",
  "subtype": "Variant/finish (e.g. Basic, Matte, Silk, HF, Plus, PLA+, Rapid, Hyper, CF, GF, 95A, or empty string)",
  "color_name": "Human-readable color name in English (e.g. Charcoal Black, Jade White, Prusa Orange)",
  "color_hex": "Best 6-digit hex color like #1E293B matching the printed swatch/filament/color name",
  "initial_grams": 1000,
  "spool_tare_grams": null,
  "nozzle_temp_min": 195,
  "nozzle_temp_max": 225,
  "bed_temp": 60,
  "diameter_mm": 1.75,
  "ean_barcode": "Digits of EAN-13/UPC barcode if visible, else empty string",
  "confidence": 0.92
}
Rules:
- Convert kg to grams (1 kg = 1000, 0.85 kg = 850, 0.5 kg = 500, 0.25 kg = 250).
- If spool_tare_grams is not printed on the label, set null (backend will enrich from catalog).
- Always return valid JSON with numeric values for weights/temperatures and a #RRGGBB hex string."""


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    txt = (raw_text or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\s*```$", "", txt)
    try:
        obj = json.loads(txt)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", txt)
    if m:
        obj = json.loads(m.group(0))
        if isinstance(obj, dict):
            return obj
    raise ValueError("Could not parse JSON from Gemini response")


def _safe_float(val: Any, default: float | None = None) -> float | None:
    if val is None or val == "" or isinstance(val, bool):
        return default
    try:
        fv = float(str(val).replace(",", ".").strip())
        return fv if math.isfinite(fv) else default
    except (ValueError, TypeError):
        return default


def _safe_int(val: Any, default: int | None = None) -> int | None:
    f = _safe_float(val, None)
    if f is None or not math.isfinite(f):
        return default
    return int(round(f))


def enrich_scanned_spool(
    raw: dict[str, Any],
    color_catalog: list[dict[str, Any]] | None = None,
    spool_catalog: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Normalize Gemini output and enrich with SpoolPilot's color & tare catalogs."""
    brand = str(raw.get("brand") or "Generic").strip() or "Generic"
    material = str(raw.get("material") or "PLA").strip().upper() or "PLA"
    # Normalize common compound materials like "PLA+" or "PETG HF"
    subtype = str(raw.get("subtype") or "").strip()
    for base in ("PCTG", "PETG", "PLA", "TPU", "ABS", "ASA", "PC", "PA", "PVA"):
        if material.startswith(base) and len(material) > len(base):
            next_ch = material[len(base)]
            if next_ch not in (" ", "-", "+", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"):
                continue
            rest = material[len(base):].strip(" -")
            if rest and not subtype:
                subtype = rest
            material = base
            break

    color_name = str(raw.get("color_name") or "").strip()
    raw_hex = str(raw.get("color_hex") or "").strip()
    clean_hex = hex6(raw_hex) if re.match(r"^#?[0-9A-Fa-f]{6,8}$", raw_hex) else ""

    catalog_color_match = None
    if color_catalog:
        brand_low = brand.lower()
        cname_low = color_name.lower()
        best_score = -1.0
        for item in color_catalog:
            mfr = str(item.get("manufacturer") or "").lower()
            ic_name = str(item.get("color_name") or "").lower()
            ic_hex = hex6(str(item.get("hex_color") or "#FFFFFF"))
            score = 0.0
            if brand_low and mfr and (brand_low in mfr or mfr in brand_low):
                score += 3.0
            if cname_low and ic_name:
                if cname_low == ic_name:
                    score += 6.0
                elif cname_low in ic_name or ic_name in cname_low:
                    score += 3.5
            if clean_hex:
                dist = color_distance(clean_hex, ic_hex)
                if dist <= 18.0:
                    score += 4.0
                elif dist <= 45.0:
                    score += 1.5
            if score > best_score and score >= 4.0:
                best_score = score
                catalog_color_match = item

        if catalog_color_match is not None:
            if not clean_hex:
                clean_hex = hex6(str(catalog_color_match.get("hex_color") or "#00AE42"))
            if not color_name:
                color_name = str(catalog_color_match.get("color_name") or "")

    if not clean_hex:
        clean_hex = "#00AE42"
    if not color_name:
        color_name = clean_hex

    initial_g = _safe_float(raw.get("initial_grams"), 1000.0) or 1000.0
    if initial_g < 50.0 or initial_g > 20000.0:
        initial_g = 1000.0

    tare_g = _safe_float(raw.get("spool_tare_grams"), None)
    tare_source = "label"
    if tare_g is None or tare_g <= 0.0 or tare_g > 600.0:
        tare_g = None
        brand_low = brand.lower()
        if spool_catalog:
            for tc in spool_catalog:
                tname = str(tc.get("name") or "").lower()
                if brand_low and (brand_low in tname or any(tok in tname for tok in brand_low.split() if len(tok) >= 4)):
                    tare_g = float(tc.get("core_weight") or 200.0)
                    tare_source = f"catalog:{tc.get('name')}"
                    break
        if tare_g is None:
            for k, v in BRAND_TARE_HINTS.items():
                if k in brand_low:
                    tare_g = v
                    tare_source = f"brand_default:{k}"
                    break
        if tare_g is None:
            tare_g = 200.0
            tare_source = "generic_default"

    t_min_def, t_max_def, bed_def = MATERIAL_TEMP_DEFAULTS.get(material, (200, 225, 60))
    noz_min = _safe_int(raw.get("nozzle_temp_min"), t_min_def)
    noz_min = t_min_def if noz_min is None else noz_min
    noz_max = _safe_int(raw.get("nozzle_temp_max"), t_max_def)
    noz_max = t_max_def if noz_max is None else noz_max
    # Model output is untrusted: keep temperatures physically plausible (a misread "2100" must not become a preset).
    if not (150 <= noz_min <= 450):
        noz_min = t_min_def
    if not (150 <= noz_max <= 450):
        noz_max = t_max_def
    if noz_max < noz_min:
        noz_min, noz_max = noz_max, noz_min
    raw_bed_i = _safe_int(raw.get("bed_temp"), bed_def)
    bed_temp = bed_def if raw_bed_i is None else raw_bed_i
    if not (0 <= bed_temp <= 150):
        bed_temp = bed_def

    diam = _safe_float(raw.get("diameter_mm"), 1.75) or 1.75
    if diam not in (1.75, 2.85, 3.0):
        diam = 1.75

    ean = re.sub(r"[^0-9]", "", str(raw.get("ean_barcode") or ""))
    raw_conf = _safe_float(raw.get("confidence"), 0.85)
    conf = 0.85 if raw_conf is None else raw_conf
    conf = round(max(0.0, min(1.0, conf)), 2)

    return {
        "brand": brand,
        "material": material,
        "subtype": subtype,
        "color_name": color_name,
        "color_hex": clean_hex,
        "initial_grams": round(initial_g, 1),
        "spool_tare_grams": round(float(tare_g), 1),
        "tare_source": tare_source,
        "nozzle_temp_min": noz_min,
        "nozzle_temp_max": noz_max,
        "bed_temp": bed_temp,
        "diameter_mm": diam,
        "ean_barcode": ean,
        "confidence": conf,
        "catalog_matched": catalog_color_match is not None,
    }


async def scan_spool_label_with_gemini(
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
    api_key: str = "",
    color_catalog: list[dict[str, Any]] | None = None,
    spool_catalog: list[dict[str, Any]] | None = None,
    barcode_hint: str = "",
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Call Gemini 3 Flash (fallback Gemini 3.1 Flash Lite) to scan a spool label photo."""
    clean_key = (api_key or "").strip()
    if not clean_key:
        # Graceful missing-key hint + local EAN/barcode prefix fallback if hint provided
        fallback = None
        clean_ean = re.sub(r"[^0-9]", "", barcode_hint or "")
        if clean_ean:
            fallback = enrich_scanned_spool(
                {"brand": "Generic", "material": "PLA", "ean_barcode": clean_ean, "confidence": 0.4},
                color_catalog=color_catalog,
                spool_catalog=spool_catalog,
            )
        return {
            "ok": False,
            "needs_api_key": True,
            "error": "Gemini API key is not configured. Add your free Google AI Studio key in Settings -> AI Guard to enable AI Spool Label Scanning.",
            "spool": fallback,
        }

    if not image_bytes or len(image_bytes) < 64:
        return {"ok": False, "error": "Uploaded image is empty or invalid."}

    safe_mime = mime_type if mime_type in ("image/jpeg", "image/png", "image/webp") else "image/jpeg"
    b64 = base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": LABEL_SCAN_PROMPT},
                    {"inline_data": {"mime_type": safe_mime, "data": b64}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 512,
            "responseMimeType": "application/json",
        },
    }

    own_client = http_client is None
    if own_client:
        http_client = httpx.AsyncClient(timeout=25.0)
    last_err = "Gemini label scan failed."
    try:
        from .ai_guard import discover_gemini_vision_models, get_ordered_gemini_models
        candidates = get_ordered_gemini_models(list(SCANNER_GEMINI_MODELS), prefer_extra=True)
        tried: set[str] = set()
        for phase in range(2):
            for model_name in candidates:
                if model_name in tried:
                    continue
                tried.add(model_name)
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
                try:
                    resp = await http_client.post(url, json=payload, headers={"x-goog-api-key": clean_key})
                    if resp.status_code != 200:
                        err_txt = ""
                        try:
                            err_txt = str(resp.json().get("error", {}).get("message") or "")[:180]
                        except Exception:
                            err_txt = resp.text[:180]
                        last_err = f"HTTP {resp.status_code} ({model_name}): {err_txt}"
                        if resp.status_code in (401, 403):
                            return {"ok": False, "model": model_name, "error": last_err}
                        continue
                    data = resp.json()
                    cands = data.get("candidates") or []
                    parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                    non_thought = [
                        str(p.get("text") or "")
                        for p in parts
                        if isinstance(p, dict) and not p.get("thought") and p.get("text")
                    ]
                    if not non_thought:
                        non_thought = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and p.get("text")]
                    text_out = "".join(non_thought).strip()
                    parsed_raw = _parse_json_object(text_out)
                    if barcode_hint and not parsed_raw.get("ean_barcode"):
                        parsed_raw["ean_barcode"] = barcode_hint
                    enriched = enrich_scanned_spool(parsed_raw, color_catalog=color_catalog, spool_catalog=spool_catalog)
                    return {
                        "ok": True,
                        "model": model_name,
                        "spool": enriched,
                    }
                except Exception as exc:
                    last_err = f"{model_name}: {exc}"
            if phase == 0:
                candidates = await discover_gemini_vision_models(http_client, clean_key)
        return {"ok": False, "error": last_err}
    finally:
        if own_client and http_client is not None:
            await http_client.aclose()
