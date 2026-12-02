"""Accurate 3D filament volume and density math (mm extruded -> exact grams)."""

from __future__ import annotations

import math

# Standard material densities in g/cm^3 (2025/2026 polymer datasheets)
MATERIAL_DENSITY_G_CM3: dict[str, float] = {
    "PLA": 1.24,
    "PLA+": 1.24,
    "PLA PRO": 1.24,
    "PLA MATTE": 1.26,
    "PLA SILK": 1.25,
    "PLA WOOD": 1.18,
    "PLA-CF": 1.29,
    "PLA-GF": 1.32,
    "PETG": 1.27,
    "PETG-HF": 1.27,
    "PETG-CF": 1.30,
    "PCTG": 1.23,
    "PET-CF": 1.35,
    "ABS": 1.04,
    "ABS+": 1.05,
    "ABS-GF": 1.12,
    "ASA": 1.07,
    "ASA-CF": 1.10,
    "HIPS": 1.04,
    "TPU": 1.21,
    "TPU 95A": 1.21,
    "TPU 85A": 1.19,
    "TPE": 1.18,
    "PA": 1.14,
    "NYLON": 1.14,
    "PA-CF": 1.22,
    "PA6-CF": 1.23,
    "PA12-CF": 1.18,
    "PAHT-CF": 1.24,
    "PPA-CF": 1.28,
    "PPS-CF": 1.36,
    "PC": 1.20,
    "PC-CF": 1.24,
    "PVA": 1.23,
    "BVOH": 1.14,
    "PP": 0.90,
}


def get_material_density(material: str | None) -> float:
    """Resolve polymer density in g/cm^3 from any brand/material label."""
    if not material:
        return 1.24
    norm = " ".join(str(material).upper().replace("_", "-").replace("PET-G", "PETG").split()).strip()
    if norm in MATERIAL_DENSITY_G_CM3:
        return MATERIAL_DENSITY_G_CM3[norm]
    # Check longest matching token first (e.g. "PLA-CF" before "PLA", "PETG-CF" before "PETG")
    # using token boundaries so words like "SUPPORT" or "PASTEL" do not false-match "PP" or "PA".
    import re as _re
    for key in sorted(MATERIAL_DENSITY_G_CM3.keys(), key=len, reverse=True):
        if _re.search(rf"(?:^|[^A-Z0-9]){_re.escape(key)}(?:$|[^A-Z0-9])", norm):
            return MATERIAL_DENSITY_G_CM3[key]
    if _re.search(r"(?:^|[^A-Z0-9])PA(?:6|12|HT)(?:$|[^A-Z0-9])", norm):
        return MATERIAL_DENSITY_G_CM3.get("PA", 1.14)
    if _re.search(r"(?:^|[^A-Z0-9])TPU\d{2}[AD](?:$|[^A-Z0-9])", norm):
        return MATERIAL_DENSITY_G_CM3.get("TPU", 1.21)
    first = norm.partition(" ")[0].split("-")[0]
    return MATERIAL_DENSITY_G_CM3.get(first, 1.24)


def mm_to_grams(length_mm: float, material: str | None = "PLA", diameter_mm: float = 1.75) -> float:
    """Convert extruded filament length (mm) into weight (grams) using cylinder volume x density.

    For 1.75 mm filament:
      area = pi * (1.75 / 2)^2 = 2.405281875 mm^2 = 0.002405281875 cm^3 per mm.
    """
    if length_mm is None:
        return 0.0
    try:
        len_val = float(length_mm)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(len_val) or len_val <= 0.0:
        return 0.0
    try:
        diam_raw = float(diameter_mm) if diameter_mm is not None else 1.75
        diam = diam_raw if (math.isfinite(diam_raw) and diam_raw > 0.0) else 1.75
    except (TypeError, ValueError):
        diam = 1.75
    radius_mm = diam / 2.0
    area_mm2 = math.pi * (radius_mm ** 2)
    volume_cm3 = (len_val * area_mm2) / 1000.0
    density = get_material_density(material)
    return round(volume_cm3 * density, 2)


def grams_to_mm(grams: float, material: str | None = "PLA", diameter_mm: float = 1.75) -> float:
    """Convert filament weight (grams) into length (mm)."""
    if grams is None:
        return 0.0
    try:
        g_val = float(grams)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(g_val) or g_val <= 0.0:
        return 0.0
    try:
        diam_raw = float(diameter_mm) if diameter_mm is not None else 1.75
        diam = diam_raw if (math.isfinite(diam_raw) and diam_raw > 0.0) else 1.75
    except (TypeError, ValueError):
        diam = 1.75
    area_mm2 = math.pi * ((diam / 2.0) ** 2)
    density = get_material_density(material)
    volume_cm3 = g_val / density
    return round((volume_cm3 * 1000.0) / area_mm2, 1)


filament_mm_to_grams = mm_to_grams

