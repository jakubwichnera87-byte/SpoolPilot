"""Comprehensive multi-brand, multi-material filament color catalog & material metadata.

Single source of truth for SpoolPilot PC backend (seeded into SQLite `color_catalog` via
`backend/db.py`) and synchronized into the Android WebView offline catalog.
"""

from __future__ import annotations

from typing import Any

# Base entries shipped since initial SpoolPilot releases (kept verbatim for backwards compatibility)
DEFAULT_COLOR_CATALOG: list[tuple[str, str, str, str]] = [
    ("Bambu Lab", "PLA Basic", "Bambu Green", "#00AE42"),
    ("Bambu Lab", "PLA Basic", "Black", "#000000"),
    ("Bambu Lab", "PLA Basic", "Jade White", "#FFFFFF"),
    ("Bambu Lab", "PLA Basic", "Gold", "#E4BD68"),
    ("Bambu Lab", "PLA Basic", "Silver", "#A6A9AA"),
    ("Bambu Lab", "PLA Basic", "Orange", "#FF6A13"),
    ("Bambu Lab", "PLA Basic", "Sunflower Yellow", "#FEC600"),
    ("Bambu Lab", "PLA Basic", "Cobalt Blue", "#0056B8"),
    ("Bambu Lab", "PLA Basic", "Cyan", "#0086D6"),
    ("Bambu Lab", "PLA Basic", "Magenta", "#EC008C"),
    ("Bambu Lab", "PLA Matte", "Charcoal", "#1E293B"),
    ("Bambu Lab", "PLA Matte", "Ivory White", "#F8FAFC"),
    ("Bambu Lab", "PLA Matte", "Ash Gray", "#9B9EA0"),
    ("Bambu Lab", "PLA Matte", "Scarlet Red", "#DE4343"),
    ("Bambu Lab", "PLA Matte", "Ice Blue", "#A3D8E1"),
    ("Bambu Lab", "PLA Matte", "Sakura Pink", "#E8AFCF"),
    ("Bambu Lab", "PLA Matte", "Latte Brown", "#AE835B"),
    ("Bambu Lab", "PLA Matte", "Lemon Yellow", "#F7D959"),
    ("Bambu Lab", "PLA Matte", "Marine Blue", "#0078BF"),
    ("Bambu Lab", "PLA Matte", "Dark Green", "#2D5A27"),
    ("Bambu Lab", "PLA Silk", "Gold", "#D97706"),
    ("Bambu Lab", "PLA Silk", "Copper", "#B45309"),
    ("Bambu Lab", "PLA Silk", "Silver", "#CBD5E1"),
    ("Bambu Lab", "PETG HF", "Black", "#111827"),
    ("Bambu Lab", "PETG HF", "White", "#F1F5F9"),
    ("Bambu Lab", "PETG HF", "Gray", "#64748B"),
    ("Bambu Lab", "PETG HF", "Blue", "#0056B8"),
    ("Bambu Lab", "PETG HF", "Red", "#DC2626"),
    ("Bambu Lab", "PETG HF", "Green", "#00AE42"),
    ("Bambu Lab", "ASA", "Black", "#18181B"),
    ("Bambu Lab", "ASA", "Gray", "#71717A"),
    ("Bambu Lab", "TPU 95A HF", "Black", "#0F172A"),
    ("Bambu Lab", "TPU 95A HF", "Yellow", "#EAB308"),
    ("Polymaker", "PolyTerra PLA Matte", "Charcoal Black", "#1F2937"),
    ("Polymaker", "PolyTerra PLA Matte", "Cotton White", "#F4F4F0"),
    ("Polymaker", "PolyLite PETG", "Teal", "#14B8A6"),
    ("Polymaker", "PolyLite ASA", "Galaxy Gray", "#6B7280"),
    ("Fiberlogy", "Easy PLA", "Graphite", "#334155"),
    ("Fiberlogy", "Easy PET-G", "Orange", "#F97316"),
    ("Devil Design", "PLA", "Bright Green", "#22C55E"),
    ("Devil Design", "PETG", "Ruby Red", "#B91C1C"),
    ("Prusament", "PLA", "Prusa Orange", "#FA6831"),
    ("Prusament", "PETG", "Galaxy Black", "#1E1E24"),
    ("Sunlu", "PLA+", "Black", "#090D16"),
    ("Sunlu", "PETG", "Pure White", "#FFFFFF"),
    ("eSUN", "PLA+", "Cold White", "#F8FAFC"),
    ("eSUN", "ABS+", "Fire Engine Red", "#EF4444"),
]


# Extended official palettes across 15 manufacturers & 70+ material lines (including PLA Matte everywhere)
CATALOG_ADDITIONS: list[tuple[str, str, str, str]] = [
    # ------------------------------------------------------------------
    # BAMBU LAB — Full Official Lineup
    # ------------------------------------------------------------------
    # PLA Basic
    ("Bambu Lab", "PLA Basic", "Red", "#C12E1F"),
    ("Bambu Lab", "PLA Basic", "Light Gray", "#D1D3D5"),
    ("Bambu Lab", "PLA Basic", "Gray", "#8E9089"),
    ("Bambu Lab", "PLA Basic", "Dark Gray", "#545454"),
    ("Bambu Lab", "PLA Basic", "Blue", "#0A2CA5"),
    ("Bambu Lab", "PLA Basic", "Blue Gray", "#5B6579"),
    ("Bambu Lab", "PLA Basic", "Indigo Purple", "#482960"),
    ("Bambu Lab", "PLA Basic", "Purple", "#5E43B7"),
    ("Bambu Lab", "PLA Basic", "Pink", "#F55A74"),
    ("Bambu Lab", "PLA Basic", "Hot Pink", "#F5547C"),
    ("Bambu Lab", "PLA Basic", "Beige", "#F7E6DE"),
    ("Bambu Lab", "PLA Basic", "Brown", "#9D432C"),
    ("Bambu Lab", "PLA Basic", "Cocoa Brown", "#6F5034"),
    ("Bambu Lab", "PLA Basic", "Bronze", "#847D48"),
    ("Bambu Lab", "PLA Basic", "Maroon Red", "#9D2235"),
    ("Bambu Lab", "PLA Basic", "Mistletoe Green", "#3F8E43"),
    ("Bambu Lab", "PLA Basic", "Bright Green", "#BECF00"),
    ("Bambu Lab", "PLA Basic", "Turquoise", "#00B1B7"),
    ("Bambu Lab", "PLA Basic", "Yellow", "#F4EE2A"),
    ("Bambu Lab", "PLA Basic", "Pumpkin Orange", "#FF9016"),
    # PLA Matte
    ("Bambu Lab", "PLA Matte", "Nardo Gray", "#757575"),
    ("Bambu Lab", "PLA Matte", "Bone White", "#CBC6B8"),
    ("Bambu Lab", "PLA Matte", "Desert Tan", "#E8DBB7"),
    ("Bambu Lab", "PLA Matte", "Lilac Purple", "#AE96D4"),
    ("Bambu Lab", "PLA Matte", "Terracotta", "#B15533"),
    ("Bambu Lab", "PLA Matte", "Grass Green", "#61C680"),
    ("Bambu Lab", "PLA Matte", "Apple Green", "#98C93C"),
    ("Bambu Lab", "PLA Matte", "Sky Blue", "#56B7E6"),
    ("Bambu Lab", "PLA Matte", "Plum", "#950051"),
    ("Bambu Lab", "PLA Matte", "Mandarin Orange", "#F99963"),
    ("Bambu Lab", "PLA Matte", "Dark Blue", "#042F56"),
    ("Bambu Lab", "PLA Matte", "Dark Red", "#BB3D43"),
    ("Bambu Lab", "PLA Matte", "Dark Brown", "#7D6556"),
    ("Bambu Lab", "PLA Matte", "Dark Chocolate", "#4D3324"),
    ("Bambu Lab", "PLA Matte", "Caramel", "#AE835B"),
    ("Bambu Lab", "PLA Matte", "Cinder Black", "#141414"),
    # PLA Silk & Silk+
    ("Bambu Lab", "PLA Silk", "White", "#F4F5F6"),
    ("Bambu Lab", "PLA Silk", "Blue", "#008BDA"),
    ("Bambu Lab", "PLA Silk", "Candy Red", "#D02727"),
    ("Bambu Lab", "PLA Silk", "Candy Green", "#018814"),
    ("Bambu Lab", "PLA Silk", "Purple", "#8671CB"),
    ("Bambu Lab", "PLA Silk", "Pink", "#F3A1B8"),
    ("Bambu Lab", "PLA Silk", "Rose Gold", "#BA9594"),
    ("Bambu Lab", "PLA Silk", "Mint", "#96DFCE"),
    ("Bambu Lab", "PLA Silk", "Champagne", "#F3CFA2"),
    ("Bambu Lab", "PLA Silk", "Titan Gray", "#5F6367"),
    ("Bambu Lab", "PLA Silk", "Black", "#1E1E22"),
    # PLA Metal
    ("Bambu Lab", "PLA Metal", "Iridium Gold", "#B39B84"),
    ("Bambu Lab", "PLA Metal", "Copper Brown", "#AA6443"),
    ("Bambu Lab", "PLA Metal", "Oxide Green", "#1D7C6A"),
    ("Bambu Lab", "PLA Metal", "Cobalt Blue", "#39699E"),
    ("Bambu Lab", "PLA Metal", "Iron Gray", "#43403D"),
    ("Bambu Lab", "PLA Metal", "Black", "#242426"),
    # PLA Marble
    ("Bambu Lab", "PLA Marble", "White Marble", "#F2F1EC"),
    ("Bambu Lab", "PLA Marble", "Red Granite", "#AD4E38"),
    ("Bambu Lab", "PLA Marble", "Slate Gray", "#7A7E82"),
    ("Bambu Lab", "PLA Marble", "Limestone", "#D6CFC2"),
    # PLA Sparkle
    ("Bambu Lab", "PLA Sparkle", "Classic Gold", "#CEA629"),
    ("Bambu Lab", "PLA Sparkle", "Crimson Red", "#792B36"),
    ("Bambu Lab", "PLA Sparkle", "Alpine Green", "#3F5443"),
    ("Bambu Lab", "PLA Sparkle", "Royal Purple", "#483D8B"),
    ("Bambu Lab", "PLA Sparkle", "Slate Gray", "#8E9089"),
    ("Bambu Lab", "PLA Sparkle", "Onyx Black", "#2D2B28"),
    # PLA Galaxy
    ("Bambu Lab", "PLA Galaxy", "Nebulae", "#424379"),
    ("Bambu Lab", "PLA Galaxy", "Purple", "#594177"),
    ("Bambu Lab", "PLA Galaxy", "Green", "#3B665E"),
    ("Bambu Lab", "PLA Galaxy", "Brown", "#684A43"),
    ("Bambu Lab", "PLA Galaxy", "Black", "#1A1B24"),
    # PLA Glow
    ("Bambu Lab", "PLA Glow", "Glow Green", "#A1FFAC"),
    ("Bambu Lab", "PLA Glow", "Glow Yellow", "#F8FF80"),
    ("Bambu Lab", "PLA Glow", "Glow Pink", "#F17B8F"),
    ("Bambu Lab", "PLA Glow", "Glow Blue", "#7AC0E9"),
    ("Bambu Lab", "PLA Glow", "Glow Orange", "#FF9D5B"),
    # PLA Wood
    ("Bambu Lab", "PLA Wood", "Classic Birch", "#E2C9A2"),
    ("Bambu Lab", "PLA Wood", "White Oak", "#D6B78D"),
    ("Bambu Lab", "PLA Wood", "Clay Brown", "#9A6646"),
    ("Bambu Lab", "PLA Wood", "Black Walnut", "#5A3D2B"),
    ("Bambu Lab", "PLA Wood", "Rosewood", "#7C3F38"),
    # PLA-CF
    ("Bambu Lab", "PLA-CF", "Black", "#1A1A1A"),
    ("Bambu Lab", "PLA-CF", "Matcha Green", "#5C9748"),
    ("Bambu Lab", "PLA-CF", "Burgundy Red", "#951E23"),
    ("Bambu Lab", "PLA-CF", "Jeans Blue", "#6E88BC"),
    ("Bambu Lab", "PLA-CF", "Lava Gray", "#4D5054"),
    ("Bambu Lab", "PLA-CF", "Royal Blue", "#2842AD"),
    ("Bambu Lab", "PLA-CF", "Iris Purple", "#69398E"),
    # PETG HF
    ("Bambu Lab", "PETG HF", "Yellow", "#FFD00B"),
    ("Bambu Lab", "PETG HF", "Orange", "#F75403"),
    ("Bambu Lab", "PETG HF", "Lake Blue", "#1F79E5"),
    ("Bambu Lab", "PETG HF", "Cream", "#F9DFB9"),
    ("Bambu Lab", "PETG HF", "Dark Gray", "#515151"),
    ("Bambu Lab", "PETG HF", "Forest Green", "#39541A"),
    ("Bambu Lab", "PETG HF", "Lime Green", "#6EE53C"),
    ("Bambu Lab", "PETG HF", "Peanut Brown", "#875718"),
    ("Bambu Lab", "PETG HF", "Charcoal", "#24292F"),
    # PETG Basic
    ("Bambu Lab", "PETG Basic", "Black", "#000000"),
    ("Bambu Lab", "PETG Basic", "White", "#FFFFFF"),
    ("Bambu Lab", "PETG Basic", "Gray", "#8E9089"),
    ("Bambu Lab", "PETG Basic", "Red", "#C12E1F"),
    ("Bambu Lab", "PETG Basic", "Orange", "#F75403"),
    ("Bambu Lab", "PETG Basic", "Yellow", "#F4D53F"),
    ("Bambu Lab", "PETG Basic", "Green", "#00AE42"),
    ("Bambu Lab", "PETG Basic", "Blue", "#0A2CA5"),
    ("Bambu Lab", "PETG Basic", "Reflex Blue", "#1F2A8C"),
    ("Bambu Lab", "PETG Basic", "Navy Blue", "#0C2340"),
    ("Bambu Lab", "PETG Basic", "Misty Blue", "#8AA8C8"),
    ("Bambu Lab", "PETG Basic", "Dark Brown", "#4D3324"),
    # PETG Translucent
    ("Bambu Lab", "PETG Translucent", "Clear", "#F2F4F7"),
    ("Bambu Lab", "PETG Translucent", "Gray", "#8E8E8E"),
    ("Bambu Lab", "PETG Translucent", "Teal", "#77EDD7"),
    ("Bambu Lab", "PETG Translucent", "Light Blue", "#61B0FF"),
    ("Bambu Lab", "PETG Translucent", "Orange", "#FF911A"),
    ("Bambu Lab", "PETG Translucent", "Olive", "#748C45"),
    ("Bambu Lab", "PETG Translucent", "Brown", "#C9A381"),
    ("Bambu Lab", "PETG Translucent", "Purple", "#D6ABFF"),
    ("Bambu Lab", "PETG Translucent", "Pink", "#F9A8D4"),
    # PETG-CF
    ("Bambu Lab", "PETG-CF", "Black", "#171717"),
    ("Bambu Lab", "PETG-CF", "Titan Gray", "#565656"),
    ("Bambu Lab", "PETG-CF", "Malachite Green", "#16B08E"),
    ("Bambu Lab", "PETG-CF", "Indigo Blue", "#324585"),
    ("Bambu Lab", "PETG-CF", "Brick Red", "#9F332A"),
    ("Bambu Lab", "PETG-CF", "Violet Purple", "#583061"),
    # ABS
    ("Bambu Lab", "ABS", "Black", "#000000"),
    ("Bambu Lab", "ABS", "White", "#FFFFFF"),
    ("Bambu Lab", "ABS", "Silver", "#87909A"),
    ("Bambu Lab", "ABS", "Gray", "#6B7280"),
    ("Bambu Lab", "ABS", "Red", "#D32941"),
    ("Bambu Lab", "ABS", "Blue", "#0A2CA5"),
    ("Bambu Lab", "ABS", "Orange", "#FF6A13"),
    ("Bambu Lab", "ABS", "Bambu Green", "#00AE42"),
    ("Bambu Lab", "ABS", "Tangerine Yellow", "#FFC72C"),
    ("Bambu Lab", "ABS", "Azure", "#489FDF"),
    # ASA
    ("Bambu Lab", "ASA", "White", "#FFFFFF"),
    ("Bambu Lab", "ASA", "Blue", "#2140B4"),
    ("Bambu Lab", "ASA", "Red", "#E02928"),
    ("Bambu Lab", "ASA", "Green", "#00A6A0"),
    ("Bambu Lab", "ASA", "Yellow", "#F4D53F"),
    ("Bambu Lab", "ASA", "Orange", "#F75403"),
    # TPU 95A HF
    ("Bambu Lab", "TPU 95A HF", "White", "#FFFFFF"),
    ("Bambu Lab", "TPU 95A HF", "Gray", "#939393"),
    ("Bambu Lab", "TPU 95A HF", "Red", "#EC0000"),
    ("Bambu Lab", "TPU 95A HF", "Blue", "#5EA9FD"),
    ("Bambu Lab", "TPU 95A HF", "Neon Green", "#90FF1A"),
    # TPU for AMS (68D — AMS/AMS Lite compatible)
    ("Bambu Lab", "TPU for AMS", "Black", "#18181B"),
    ("Bambu Lab", "TPU for AMS", "White", "#F8FAFC"),
    ("Bambu Lab", "TPU for AMS", "Gray", "#8C929A"),
    ("Bambu Lab", "TPU for AMS", "Red", "#DC2626"),
    ("Bambu Lab", "TPU for AMS", "Blue", "#2563EB"),
    ("Bambu Lab", "TPU for AMS", "Yellow", "#EAB308"),
    ("Bambu Lab", "TPU for AMS", "Neon Green", "#84CC16"),
    # TPU 90A & 85A (Ultra-Soft — external spool only)
    ("Bambu Lab", "TPU 90A", "Black", "#18181B"),
    ("Bambu Lab", "TPU 90A", "White", "#F8FAFC"),
    ("Bambu Lab", "TPU 90A", "Quicksand", "#C2B280"),
    ("Bambu Lab", "TPU 85A", "Black", "#18181B"),
    ("Bambu Lab", "TPU 85A", "White", "#F8FAFC"),
    ("Bambu Lab", "TPU 85A", "Flesh", "#E5B89B"),
    # Engineering & Support
    ("Bambu Lab", "PAHT-CF", "Black", "#18181B"),
    ("Bambu Lab", "PAHT-CF", "Natural", "#D4CFC7"),
    ("Bambu Lab", "PC", "Transparent", "#E2E8F0"),
    ("Bambu Lab", "PC", "Black", "#111827"),
    ("Bambu Lab", "PC", "White", "#F8FAFC"),
    ("Bambu Lab", "Support for PLA", "White", "#F8FAFC"),
    ("Bambu Lab", "Support for PLA", "Nature", "#E5E7EB"),

    # ------------------------------------------------------------------
    # POLYMAKER — PolyTerra Matte, PolyLite, PolySonic, PolyFlex
    # ------------------------------------------------------------------
    ("Polymaker", "PolyTerra PLA Matte", "Charcoal Black", "#1F2937"),
    ("Polymaker", "PolyTerra PLA Matte", "Cotton White", "#F4F4F0"),
    ("Polymaker", "PolyTerra PLA Matte", "Fossil Grey", "#8D8F8C"),
    ("Polymaker", "PolyTerra PLA Matte", "Army Beige", "#CBBBA0"),
    ("Polymaker", "PolyTerra PLA Matte", "Savannah Yellow", "#E7C14E"),
    ("Polymaker", "PolyTerra PLA Matte", "Sunrise Orange", "#E97A4A"),
    ("Polymaker", "PolyTerra PLA Matte", "Lava Red", "#C93B3B"),
    ("Polymaker", "PolyTerra PLA Matte", "Sakura Pink", "#E7A8C2"),
    ("Polymaker", "PolyTerra PLA Matte", "Lavender Purple", "#9E89C2"),
    ("Polymaker", "PolyTerra PLA Matte", "Muted Blue", "#4F759B"),
    ("Polymaker", "PolyTerra PLA Matte", "Arctic Teal", "#58A4A6"),
    ("Polymaker", "PolyTerra PLA Matte", "Forest Green", "#2F5E3F"),
    ("Polymaker", "PolyTerra PLA Matte", "Army Green", "#636B46"),
    ("Polymaker", "PolyTerra PLA Matte", "Earth Brown", "#75523B"),
    ("Polymaker", "PolyTerra PLA Matte", "Wood Brown", "#B8946D"),
    ("Polymaker", "PolyTerra PLA Matte", "Terracotta", "#B85C42"),
    ("Polymaker", "PolyLite PLA", "Black", "#111111"),
    ("Polymaker", "PolyLite PLA", "White", "#FFFFFF"),
    ("Polymaker", "PolyLite PLA", "Grey", "#7C828A"),
    ("Polymaker", "PolyLite PLA", "Red", "#C82333"),
    ("Polymaker", "PolyLite PLA", "Blue", "#1D4ED8"),
    ("Polymaker", "PolyLite PLA", "Green", "#16A34A"),
    ("Polymaker", "PolyLite PLA", "Yellow", "#FACC15"),
    ("Polymaker", "PolyLite PLA", "Orange", "#F97316"),
    ("Polymaker", "PolyLite PLA", "Silk Gold", "#D4AF37"),
    ("Polymaker", "PolyLite PLA", "Silk Silver", "#C0C6CE"),
    ("Polymaker", "PolyLite PLA Pro", "Black", "#16161A"),
    ("Polymaker", "PolyLite PLA Pro", "White", "#F8FAFC"),
    ("Polymaker", "PolyLite PLA Pro", "Metallic Silver", "#94A3B8"),
    ("Polymaker", "PolyLite PLA Pro", "Army Red", "#991B1B"),
    ("Polymaker", "PolyLite PLA Pro", "Cold White", "#EEF2F6"),
    ("Polymaker", "PolyLite PLA Pro", "Blue", "#2563EB"),
    ("Polymaker", "PolyLite PETG", "Black", "#121212"),
    ("Polymaker", "PolyLite PETG", "White", "#F8FAFC"),
    ("Polymaker", "PolyLite PETG", "Translucent Blue", "#3B82F6"),
    ("Polymaker", "PolyLite PETG", "Orange", "#EA580C"),
    ("Polymaker", "PolyLite PETG", "Grey", "#64748B"),
    ("Polymaker", "PolyLite ASA", "Black", "#18181B"),
    ("Polymaker", "PolyLite ASA", "White", "#F8FAFC"),
    ("Polymaker", "PolyLite ASA", "Red", "#DC2626"),
    ("Polymaker", "PolyLite ASA", "Army Green", "#4D5D3B"),
    ("Polymaker", "PolyFlex TPU95", "Black", "#18181B"),
    ("Polymaker", "PolyFlex TPU95", "White", "#F8FAFC"),
    ("Polymaker", "PolyFlex TPU95", "Yellow", "#FACC15"),

    # ------------------------------------------------------------------
    # SUNLU — PLA Matte, PLA+, PLA Meta, PLA Silk, PETG
    # ------------------------------------------------------------------
    ("Sunlu", "PLA Matte", "Matte Black", "#1C1E21"),
    ("Sunlu", "PLA Matte", "Matte White", "#F3F4F6"),
    ("Sunlu", "PLA Matte", "Matte Grey", "#8A8F98"),
    ("Sunlu", "PLA Matte", "Matte Clay Red", "#B64B42"),
    ("Sunlu", "PLA Matte", "Matte Olive Green", "#5C6F47"),
    ("Sunlu", "PLA Matte", "Matte Navy Blue", "#1E3A5F"),
    ("Sunlu", "PLA Matte", "Matte Sakura Pink", "#E9B5C7"),
    ("Sunlu", "PLA Matte", "Matte Sand", "#D9C7A7"),
    ("Sunlu", "PLA Matte", "Matte Mint", "#8FD3C1"),
    ("Sunlu", "PLA Matte", "Matte Terracotta", "#BC6545"),
    ("Sunlu", "PLA+", "White", "#F9FAFB"),
    ("Sunlu", "PLA+", "Grey", "#7B8189"),
    ("Sunlu", "PLA+", "Red", "#D62828"),
    ("Sunlu", "PLA+", "Blue", "#1D4ED8"),
    ("Sunlu", "PLA+", "Green", "#22C55E"),
    ("Sunlu", "PLA+", "Yellow", "#FACC15"),
    ("Sunlu", "PLA+", "Orange", "#F97316"),
    ("Sunlu", "PLA+", "Coffee", "#6F4E37"),
    ("Sunlu", "PLA+", "Purple", "#7C3AED"),
    ("Sunlu", "PLA Meta", "Black", "#111827"),
    ("Sunlu", "PLA Meta", "White", "#FFFFFF"),
    ("Sunlu", "PLA Meta", "Macaron Pink", "#F4B6C2"),
    ("Sunlu", "PLA Meta", "Macaron Blue", "#9ECAE1"),
    ("Sunlu", "PLA Meta", "Cream Yellow", "#FBE8A6"),
    ("Sunlu", "PLA Meta", "Mint Green", "#98E2C6"),
    ("Sunlu", "PLA Silk", "Silk Gold", "#D4AF37"),
    ("Sunlu", "PLA Silk", "Silk Silver", "#C9CFD6"),
    ("Sunlu", "PLA Silk", "Silk Copper", "#B86B35"),
    ("Sunlu", "PLA Silk", "Silk Red", "#C92A3E"),
    ("Sunlu", "PLA Silk", "Silk Blue", "#1E6FD9"),
    ("Sunlu", "PLA Silk", "Silk Green", "#169B62"),
    ("Sunlu", "PETG", "Black", "#111827"),
    ("Sunlu", "PETG", "Grey", "#6B7280"),
    ("Sunlu", "PETG", "Transparent", "#E2E8F0"),
    ("Sunlu", "PETG", "Blue", "#2563EB"),
    ("Sunlu", "PETG", "Red", "#DC2626"),

    # ------------------------------------------------------------------
    # eSUN — ePLA-Matte, PLA+, ePLA-Silk, PETG, ABS+
    # ------------------------------------------------------------------
    ("eSUN", "ePLA-Matte", "Deep Black", "#1B1D20"),
    ("eSUN", "ePLA-Matte", "Milky White", "#F4F2EC"),
    ("eSUN", "ePLA-Matte", "Light Khaki", "#D3C4A8"),
    ("eSUN", "ePLA-Matte", "Almond Yellow", "#EDD28B"),
    ("eSUN", "ePLA-Matte", "Peach Pink", "#F2A99D"),
    ("eSUN", "ePLA-Matte", "Mint Green", "#9AD3BE"),
    ("eSUN", "ePLA-Matte", "Morandi Green", "#778F7E"),
    ("eSUN", "ePLA-Matte", "Navy Blue", "#253C59"),
    ("eSUN", "ePLA-Matte", "Dark Grey", "#55595E"),
    ("eSUN", "ePLA-Matte", "Lilac", "#B39DDB"),
    ("eSUN", "PLA+", "Black", "#111111"),
    ("eSUN", "PLA+", "Warm White", "#F5F0E6"),
    ("eSUN", "PLA+", "Grey", "#80868B"),
    ("eSUN", "PLA+", "Fire Engine Red", "#D92626"),
    ("eSUN", "PLA+", "Peak Green", "#15803D"),
    ("eSUN", "PLA+", "Blue", "#1D4ED8"),
    ("eSUN", "PLA+", "Yellow", "#EAB308"),
    ("eSUN", "PLA+", "Orange", "#EA580C"),
    ("eSUN", "PLA+", "Bone White", "#E6DEC8"),
    ("eSUN", "ePLA-Silk", "Silk Gold", "#CFA53A"),
    ("eSUN", "ePLA-Silk", "Silk Silver", "#C5CBD3"),
    ("eSUN", "ePLA-Silk", "Silk Copper", "#B66634"),
    ("eSUN", "ePLA-Silk", "Silk Bronze", "#8D6A46"),
    ("eSUN", "ePLA-Silk", "Silk Rose", "#D48897"),
    ("eSUN", "ePLA-Silk", "Silk Magic Red-Blue", "#7A3E9D"),
    ("eSUN", "PETG", "Solid Black", "#141414"),
    ("eSUN", "PETG", "Solid White", "#FFFFFF"),
    ("eSUN", "PETG", "Solid Grey", "#6E737A"),
    ("eSUN", "PETG", "Transparent", "#E2E8F0"),
    ("eSUN", "PETG", "Blue", "#2563EB"),
    ("eSUN", "PETG", "Red", "#DC2626"),
    ("eSUN", "ABS+", "Black", "#121212"),
    ("eSUN", "ABS+", "White", "#F8FAFC"),
    ("eSUN", "ABS+", "Grey", "#64748B"),

    # ------------------------------------------------------------------
    # ELEGOO — PLA Matte, Rapid PLA+, PLA, PLA Silk, Rapid PETG
    # ------------------------------------------------------------------
    ("Elegoo", "PLA Matte", "Matte Black", "#1D1F22"),
    ("Elegoo", "PLA Matte", "Matte White", "#F5F5F3"),
    ("Elegoo", "PLA Matte", "Matte Slate Grey", "#6E7681"),
    ("Elegoo", "PLA Matte", "Matte Ruby Red", "#B53841"),
    ("Elegoo", "PLA Matte", "Matte Ice Blue", "#9ECBE0"),
    ("Elegoo", "PLA Matte", "Matte Navy Blue", "#1D3557"),
    ("Elegoo", "PLA Matte", "Matte Earth Brown", "#7E5C45"),
    ("Elegoo", "PLA Matte", "Matte Teal Green", "#3B8C82"),
    ("Elegoo", "PLA Matte", "Matte Beige", "#DFCFAF"),
    ("Elegoo", "PLA Matte", "Matte Lavender", "#A994C8"),
    ("Elegoo", "Rapid PLA+", "Black", "#111111"),
    ("Elegoo", "Rapid PLA+", "White", "#FFFFFF"),
    ("Elegoo", "Rapid PLA+", "Grey", "#7A8088"),
    ("Elegoo", "Rapid PLA+", "Red", "#D62828"),
    ("Elegoo", "Rapid PLA+", "Blue", "#1D4ED8"),
    ("Elegoo", "Rapid PLA+", "Green", "#16A34A"),
    ("Elegoo", "Rapid PLA+", "Orange", "#F97316"),
    ("Elegoo", "Rapid PLA+", "Yellow", "#FACC15"),
    ("Elegoo", "PLA", "Black", "#0E0F12"),
    ("Elegoo", "PLA", "White", "#F9FAFB"),
    ("Elegoo", "PLA", "Space Grey", "#525866"),
    ("Elegoo", "PLA", "Sea Green", "#2E9E8B"),
    ("Elegoo", "PLA", "Sky Blue", "#38BDF8"),
    ("Elegoo", "PLA", "Pink", "#F472B6"),
    ("Elegoo", "PLA Silk", "Silk Gold", "#D4AF37"),
    ("Elegoo", "PLA Silk", "Silk Silver", "#CBD5E1"),
    ("Elegoo", "PLA Silk", "Silk Copper", "#B86B35"),
    ("Elegoo", "PLA Silk", "Silk Blue-Green", "#0D9488"),
    ("Elegoo", "Rapid PETG", "Black", "#111827"),
    ("Elegoo", "Rapid PETG", "White", "#F8FAFC"),
    ("Elegoo", "Rapid PETG", "Grey", "#64748B"),
    ("Elegoo", "Rapid PETG", "Space Blue", "#1E40AF"),

    # ------------------------------------------------------------------
    # PRUSAMENT — PLA, PLA Matte, PETG, ASA, PC Blend
    # ------------------------------------------------------------------
    ("Prusament", "PLA", "Jet Black", "#141416"),
    ("Prusament", "PLA", "Pristine White", "#F8FAFC"),
    ("Prusament", "PLA", "Galaxy Black", "#23232A"),
    ("Prusament", "PLA", "Galaxy Silver", "#9CA3AF"),
    ("Prusament", "PLA", "Galaxy Purple", "#4C1D95"),
    ("Prusament", "PLA", "Lipstick Red", "#DC2626"),
    ("Prusament", "PLA", "Royal Blue", "#1D4ED8"),
    ("Prusament", "PLA", "Ms. Pink", "#EC4899"),
    ("Prusament", "PLA", "Gravity Grey", "#64748B"),
    ("Prusament", "PLA Matte", "Matte Black", "#1C1D20"),
    ("Prusament", "PLA Matte", "Matte White", "#F1F3F5"),
    ("Prusament", "PLA Matte", "Matte Army Green", "#4F6242"),
    ("Prusament", "PLA Matte", "Matte Terracotta", "#B4563D"),
    ("Prusament", "PETG", "Prusa Orange", "#FA6831"),
    ("Prusament", "PETG", "Jet Black", "#111111"),
    ("Prusament", "PETG", "Signal White", "#FFFFFF"),
    ("Prusament", "PETG", "Urban Grey", "#71767C"),
    ("Prusament", "PETG", "Carmine Red", "#B91C1C"),
    ("Prusament", "PETG", "Ultramarine Blue", "#1E3A8A"),
    ("Prusament", "PETG", "Clear", "#E5E7EB"),
    ("Prusament", "ASA", "Prusa Orange", "#FA6831"),
    ("Prusament", "ASA", "Jet Black", "#141416"),
    ("Prusament", "ASA", "Signal White", "#F8FAFC"),
    ("Prusament", "ASA", "Galaxy Black", "#26262F"),
    ("Prusament", "PC Blend", "Jet Black", "#18181B"),
    ("Prusament", "PC Blend", "Urban Grey", "#6B7280"),

    # ------------------------------------------------------------------
    # OVERTURE — Matte PLA, PLA, Silk PLA, PETG, TPU
    # ------------------------------------------------------------------
    ("Overture", "Matte PLA", "Matte Black", "#1E1F22"),
    ("Overture", "Matte PLA", "Matte White", "#F4F5F6"),
    ("Overture", "Matte PLA", "Matte Light Gray", "#B0B5BC"),
    ("Overture", "Matte PLA", "Matte Charcoal", "#3B3E44"),
    ("Overture", "Matte PLA", "Matte Terracotta", "#BA5C43"),
    ("Overture", "Matte PLA", "Matte Army Green", "#586847"),
    ("Overture", "Matte PLA", "Matte Light Blue", "#8CC4DE"),
    ("Overture", "Matte PLA", "Matte Navy", "#223A5E"),
    ("Overture", "Matte PLA", "Matte Pink", "#E8A2B8"),
    ("Overture", "Matte PLA", "Matte Grass Green", "#68B56B"),
    ("Overture", "PLA", "Black", "#111111"),
    ("Overture", "PLA", "White", "#FFFFFF"),
    ("Overture", "PLA", "Space Gray", "#6B7280"),
    ("Overture", "PLA", "Red", "#DC2626"),
    ("Overture", "PLA", "Blue", "#2563EB"),
    ("Overture", "PLA", "Digital Blue", "#0284C7"),
    ("Overture", "Silk PLA", "Silk Gold", "#D4AF37"),
    ("Overture", "Silk PLA", "Silk Silver", "#CBD5E1"),
    ("Overture", "Silk PLA", "Silk Copper", "#B86B35"),
    ("Overture", "Silk PLA", "Silk Bronze", "#8C6239"),
    ("Overture", "PETG", "Black", "#111827"),
    ("Overture", "PETG", "White", "#F8FAFC"),
    ("Overture", "PETG", "Space Gray", "#64748B"),
    ("Overture", "PETG", "Transparent", "#E2E8F0"),
    ("Overture", "PETG", "Red", "#DC2626"),
    ("Overture", "TPU", "Black", "#18181B"),
    ("Overture", "TPU", "White", "#F8FAFC"),
    ("Overture", "TPU", "Space Gray", "#64748B"),

    # ------------------------------------------------------------------
    # CREALITY — CR-PLA Matte, Hyper PLA, CR-Silk, CR-PETG
    # ------------------------------------------------------------------
    ("Creality", "CR-PLA Matte", "Matte Black", "#1C1D20"),
    ("Creality", "CR-PLA Matte", "Matte White", "#F4F4F2"),
    ("Creality", "CR-PLA Matte", "Matte Grey", "#8B9097"),
    ("Creality", "CR-PLA Matte", "Matte Red", "#C94040"),
    ("Creality", "CR-PLA Matte", "Matte Blue", "#3B6FA0"),
    ("Creality", "CR-PLA Matte", "Matte Green", "#4D8B5C"),
    ("Creality", "CR-PLA Matte", "Matte Pink", "#E9A9BE"),
    ("Creality", "CR-PLA Matte", "Matte Khaki", "#CDBB9E"),
    ("Creality", "Hyper PLA", "Black", "#111111"),
    ("Creality", "Hyper PLA", "White", "#FFFFFF"),
    ("Creality", "Hyper PLA", "Grey", "#787E87"),
    ("Creality", "Hyper PLA", "Red", "#DC2626"),
    ("Creality", "Hyper PLA", "Blue", "#2563EB"),
    ("Creality", "Hyper PLA", "Yellow", "#FACC15"),
    ("Creality", "Hyper PLA", "Green", "#16A34A"),
    ("Creality", "Hyper PLA", "Orange", "#F97316"),
    ("Creality", "CR-Silk", "Gold", "#D4AF37"),
    ("Creality", "CR-Silk", "Silver", "#CBD5E1"),
    ("Creality", "CR-Silk", "Copper", "#B86B35"),
    ("Creality", "CR-Silk", "Red-Blue", "#6D28D9"),
    ("Creality", "CR-PETG", "Black", "#111827"),
    ("Creality", "CR-PETG", "White", "#F8FAFC"),
    ("Creality", "CR-PETG", "Grey", "#64748B"),
    ("Creality", "CR-PETG", "Blue", "#1D4ED8"),

    # ------------------------------------------------------------------
    # ROSA3D — Popular PL/EU Brand (PLA Matte, PLA Starter, Magic Silk, PET-G, ASA)
    # ------------------------------------------------------------------
    ("Rosa3D", "PLA Matte", "Matte Black", "#1D1E22"),
    ("Rosa3D", "PLA Matte", "Matte White", "#F5F5F2"),
    ("Rosa3D", "PLA Matte", "Matte Ash Grey", "#8E939A"),
    ("Rosa3D", "PLA Matte", "Matte Olive", "#5D6B44"),
    ("Rosa3D", "PLA Matte", "Matte Terracotta", "#B85C41"),
    ("Rosa3D", "PLA Matte", "Matte Navy", "#1F3A5F"),
    ("Rosa3D", "PLA Matte", "Matte Pastel Pink", "#EBB6C8"),
    ("Rosa3D", "PLA Matte", "Matte Sand", "#DCC8A5"),
    ("Rosa3D", "PLA Starter", "Black", "#111111"),
    ("Rosa3D", "PLA Starter", "White", "#FFFFFF"),
    ("Rosa3D", "PLA Starter", "Grey", "#7C828B"),
    ("Rosa3D", "PLA Starter", "Red", "#DC2626"),
    ("Rosa3D", "PLA Starter", "Blue", "#2563EB"),
    ("Rosa3D", "PLA Starter", "Green", "#16A34A"),
    ("Rosa3D", "PLA Starter", "Yellow", "#FACC15"),
    ("Rosa3D", "PLA Starter", "Orange", "#F97316"),
    ("Rosa3D", "PLA Magic Silk", "Gold", "#D4AF37"),
    ("Rosa3D", "PLA Magic Silk", "Silver", "#CBD5E1"),
    ("Rosa3D", "PLA Magic Silk", "Copper", "#B86B35"),
    ("Rosa3D", "PLA Magic Silk", "Emerald-Gold", "#15803D"),
    ("Rosa3D", "PLA Magic Silk", "Neon Sunset", "#EC4899"),
    ("Rosa3D", "PLA Magic Silk", "Galaxy Blue", "#3B82F6"),
    ("Rosa3D", "PET-G Standard", "Black", "#111827"),
    ("Rosa3D", "PET-G Standard", "White", "#F8FAFC"),
    ("Rosa3D", "PET-G Standard", "Transparent", "#E2E8F0"),
    ("Rosa3D", "PET-G Standard", "Graphite", "#475569"),
    ("Rosa3D", "PET-G Standard", "Red", "#DC2626"),
    ("Rosa3D", "ASA", "Black", "#18181B"),
    ("Rosa3D", "ASA", "White", "#F8FAFC"),
    ("Rosa3D", "ASA", "Light Grey", "#9CA3AF"),

    # ------------------------------------------------------------------
    # SPECTRUM FILAMENTS — Popular PL/EU Brand (PLA Matt, PLA Premium, Silk, PET-G, ASA 275)
    # ------------------------------------------------------------------
    ("Spectrum Filaments", "PLA Matt", "Deep Black Matt", "#1A1C1F"),
    ("Spectrum Filaments", "PLA Matt", "Polar White Matt", "#F3F4F6"),
    ("Spectrum Filaments", "PLA Matt", "Ash Grey Matt", "#8C9197"),
    ("Spectrum Filaments", "PLA Matt", "Rust Copper Matt", "#A8563A"),
    ("Spectrum Filaments", "PLA Matt", "Military Khaki Matt", "#6B6E4E"),
    ("Spectrum Filaments", "PLA Matt", "Navy Blue Matt", "#1E3656"),
    ("Spectrum Filaments", "PLA Matt", "Forest Green Matt", "#355C40"),
    ("Spectrum Filaments", "PLA Matt", "Pastel Lilac Matt", "#B39ED1"),
    ("Spectrum Filaments", "PLA Premium", "Deep Black", "#111111"),
    ("Spectrum Filaments", "PLA Premium", "Polar White", "#FFFFFF"),
    ("Spectrum Filaments", "PLA Premium", "Silver Star", "#9CA3AF"),
    ("Spectrum Filaments", "PLA Premium", "Bloody Red", "#C81E1E"),
    ("Spectrum Filaments", "PLA Premium", "Bahama Yellow", "#FACC15"),
    ("Spectrum Filaments", "PLA Premium", "Lime Green", "#65A30D"),
    ("Spectrum Filaments", "PLA Premium", "Pacific Blue", "#0284C7"),
    ("Spectrum Filaments", "PLA Premium", "Lion Orange", "#EA580C"),
    ("Spectrum Filaments", "PLA Silk", "Glorious Gold", "#D4AF37"),
    ("Spectrum Filaments", "PLA Silk", "Sterling Silver", "#CBD5E1"),
    ("Spectrum Filaments", "PLA Silk", "Royal Blue", "#1D4ED8"),
    ("Spectrum Filaments", "PLA Silk", "Ruby Red", "#BE123C"),
    ("Spectrum Filaments", "PET-G Premium", "Deep Black", "#111827"),
    ("Spectrum Filaments", "PET-G Premium", "Polar White", "#F8FAFC"),
    ("Spectrum Filaments", "PET-G Premium", "Transparent", "#E2E8F0"),
    ("Spectrum Filaments", "PET-G Premium", "Bloody Red", "#C81E1E"),
    ("Spectrum Filaments", "PET-G Premium", "Traffic Yellow", "#EAB308"),
    ("Spectrum Filaments", "PET-G Premium", "Pacific Blue", "#0284C7"),
    ("Spectrum Filaments", "ASA 275", "Deep Black", "#18181B"),
    ("Spectrum Filaments", "ASA 275", "Polar White", "#F8FAFC"),
    ("Spectrum Filaments", "ASA 275", "Silver Star", "#94A3B8"),
    ("Spectrum Filaments", "ASA 275", "Traffic Red", "#DC2626"),

    # ------------------------------------------------------------------
    # FIBERLOGY — Easy PLA, PLA Matte, FiberSilk, Easy PET-G, ASA
    # ------------------------------------------------------------------
    ("Fiberlogy", "Easy PLA", "Black", "#111111"),
    ("Fiberlogy", "Easy PLA", "White", "#FFFFFF"),
    ("Fiberlogy", "Easy PLA", "Gray", "#80868D"),
    ("Fiberlogy", "Easy PLA", "True Red", "#C81E1E"),
    ("Fiberlogy", "Easy PLA", "Orange", "#F97316"),
    ("Fiberlogy", "Easy PLA", "Yellow", "#FACC15"),
    ("Fiberlogy", "Easy PLA", "Vertigo", "#3F4756"),
    ("Fiberlogy", "Easy PLA", "Blue", "#2563EB"),
    ("Fiberlogy", "PLA Matte", "Matte Black", "#1D1F22"),
    ("Fiberlogy", "PLA Matte", "Matte White", "#F3F4F5"),
    ("Fiberlogy", "PLA Matte", "Matte Graphite", "#4A525D"),
    ("Fiberlogy", "PLA Matte", "Matte Olive", "#5E6B47"),
    ("Fiberlogy", "PLA Matte", "Matte Clay", "#B56248"),
    ("Fiberlogy", "FiberSilk", "Metallic Gold", "#D4AF37"),
    ("Fiberlogy", "FiberSilk", "Metallic Silver", "#C7CDD4"),
    ("Fiberlogy", "FiberSilk", "Metallic Copper", "#B66838"),
    ("Fiberlogy", "FiberSilk", "Metallic Ruby", "#B91C1C"),
    ("Fiberlogy", "Easy PET-G", "Black", "#111827"),
    ("Fiberlogy", "Easy PET-G", "White", "#F8FAFC"),
    ("Fiberlogy", "Easy PET-G", "Pure Transparent", "#E2E8F0"),
    ("Fiberlogy", "Easy PET-G", "Graphite", "#475569"),
    ("Fiberlogy", "ASA", "Black", "#18181B"),
    ("Fiberlogy", "ASA", "Natural", "#E5E0D5"),
    ("Fiberlogy", "ASA", "Graphite", "#4B5563"),

    # ------------------------------------------------------------------
    # DEVIL DESIGN — PLA, PLA Matte, Silk PLA, PETG, ASA
    # ------------------------------------------------------------------
    ("Devil Design", "PLA", "Black", "#111111"),
    ("Devil Design", "PLA", "White", "#FFFFFF"),
    ("Devil Design", "PLA", "Gray", "#7E848C"),
    ("Devil Design", "PLA", "Red", "#DC2626"),
    ("Devil Design", "PLA", "Blue", "#2563EB"),
    ("Devil Design", "PLA", "Yellow", "#FACC15"),
    ("Devil Design", "PLA", "Orange", "#F97316"),
    ("Devil Design", "PLA", "Galaxy Black", "#23252E"),
    ("Devil Design", "PLA Matte", "Matte Black", "#1B1D20"),
    ("Devil Design", "PLA Matte", "Matte White", "#F4F4F1"),
    ("Devil Design", "PLA Matte", "Matte Gray", "#8C9197"),
    ("Devil Design", "PLA Matte", "Matte Olive", "#5D6E48"),
    ("Devil Design", "PLA Matte", "Matte Beige", "#DCCBB0"),
    ("Devil Design", "Silk PLA", "Gold", "#D4AF37"),
    ("Devil Design", "Silk PLA", "Silver", "#CBD5E1"),
    ("Devil Design", "Silk PLA", "Copper", "#B86B35"),
    ("Devil Design", "Silk PLA", "Blue", "#1D4ED8"),
    ("Devil Design", "PETG", "Black", "#111827"),
    ("Devil Design", "PETG", "White", "#F8FAFC"),
    ("Devil Design", "PETG", "Transparent", "#E2E8F0"),
    ("Devil Design", "PETG", "Bright Blue", "#0284C7"),
    ("Devil Design", "ASA", "Black", "#18181B"),
    ("Devil Design", "ASA", "White", "#F8FAFC"),
    ("Devil Design", "ASA", "Light Gray", "#9CA3AF"),

    # ------------------------------------------------------------------
    # ERYONE — PLA Matte, PLA+, Silk PLA, PETG
    # ------------------------------------------------------------------
    ("Eryone", "PLA Matte", "Matte Black", "#1C1E21"),
    ("Eryone", "PLA Matte", "Matte White", "#F5F5F4"),
    ("Eryone", "PLA Matte", "Matte Navy", "#1E3A5F"),
    ("Eryone", "PLA Matte", "Matte Olive Green", "#5C6D46"),
    ("Eryone", "PLA Matte", "Matte Lilac", "#AF97D1"),
    ("Eryone", "PLA Matte", "Matte Peach", "#F2A898"),
    ("Eryone", "PLA Matte", "Matte Terracotta", "#B85C42"),
    ("Eryone", "PLA Matte", "Matte Grey", "#8B9097"),
    ("Eryone", "PLA+", "Black", "#111111"),
    ("Eryone", "PLA+", "White", "#FFFFFF"),
    ("Eryone", "PLA+", "Grey", "#787E86"),
    ("Eryone", "PLA+", "Red", "#DC2626"),
    ("Eryone", "PLA+", "Blue", "#2563EB"),
    ("Eryone", "Silk PLA", "Silk Gold", "#D4AF37"),
    ("Eryone", "Silk PLA", "Silk Silver", "#CBD5E1"),
    ("Eryone", "Silk PLA", "Dual Red-Gold", "#C2410C"),
    ("Eryone", "Silk PLA", "Tri-Color RGB", "#7C3AED"),
    ("Eryone", "PETG", "Black", "#111827"),
    ("Eryone", "PETG", "White", "#F8FAFC"),
    ("Eryone", "PETG", "Clear", "#E2E8F0"),

    # ------------------------------------------------------------------
    # ANYCUBIC — PLA Matte, High Speed PLA, PLA Silk, PETG
    # ------------------------------------------------------------------
    ("Anycubic", "PLA Matte", "Matte Black", "#1C1D20"),
    ("Anycubic", "PLA Matte", "Matte White", "#F4F4F2"),
    ("Anycubic", "PLA Matte", "Matte Grey", "#8C9197"),
    ("Anycubic", "PLA Matte", "Matte Matcha Green", "#7FA665"),
    ("Anycubic", "PLA Matte", "Matte Lavender", "#B19CD9"),
    ("Anycubic", "PLA Matte", "Matte Peach", "#F3AE99"),
    ("Anycubic", "High Speed PLA", "Black", "#111111"),
    ("Anycubic", "High Speed PLA", "White", "#FFFFFF"),
    ("Anycubic", "High Speed PLA", "Grey", "#787F87"),
    ("Anycubic", "High Speed PLA", "Red", "#DC2626"),
    ("Anycubic", "High Speed PLA", "Blue", "#2563EB"),
    ("Anycubic", "High Speed PLA", "Yellow", "#FACC15"),
    ("Anycubic", "PLA Silk", "Silk Gold", "#D4AF37"),
    ("Anycubic", "PLA Silk", "Silk Silver", "#CBD5E1"),
    ("Anycubic", "PLA Silk", "Silk Blue", "#2563EB"),
    ("Anycubic", "PETG", "Black", "#111827"),
    ("Anycubic", "PETG", "White", "#F8FAFC"),
    ("Anycubic", "PETG", "Grey", "#64748B"),

    # ------------------------------------------------------------------
    # 3DJAKE — ecoPLA Matt, ecoPLA, magicPLA, PETG
    # ------------------------------------------------------------------
    ("3DJake", "ecoPLA Matt", "Matt Black", "#1C1E21"),
    ("3DJake", "ecoPLA Matt", "Matt White", "#F5F5F3"),
    ("3DJake", "ecoPLA Matt", "Matt Grey", "#8B9097"),
    ("3DJake", "ecoPLA Matt", "Matt Pastel Blue", "#9EC8E0"),
    ("3DJake", "ecoPLA Matt", "Matt Pastel Mint", "#95D5C1"),
    ("3DJake", "ecoPLA Matt", "Matt Clay", "#B96449"),
    ("3DJake", "ecoPLA", "Black", "#111111"),
    ("3DJake", "ecoPLA", "White", "#FFFFFF"),
    ("3DJake", "ecoPLA", "Silver", "#9CA3AF"),
    ("3DJake", "ecoPLA", "Red", "#DC2626"),
    ("3DJake", "ecoPLA", "Blue", "#2563EB"),
    ("3DJake", "magicPLA", "Deep Space", "#312E81"),
    ("3DJake", "magicPLA", "Frozen", "#38BDF8"),
    ("3DJake", "PETG", "Black", "#111827"),
    ("3DJake", "PETG", "White", "#F8FAFC"),
    ("3DJake", "PETG", "Clear", "#E2E8F0"),
]


def get_full_builtin_color_catalog() -> list[tuple[str, str, str, str]]:
    """Return deduplicated full built-in color catalog preserving insertion order."""
    seen: set[tuple[str, str, str]] = set()
    out: list[tuple[str, str, str, str]] = []
    for row in (*DEFAULT_COLOR_CATALOG, *CATALOG_ADDITIONS):
        key = (row[0].strip().lower(), row[1].strip().lower(), row[2].strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


# Material-family metadata returned by /api/catalogs for rich UI hints
MATERIAL_CATEGORY_META: dict[str, dict[str, Any]] = {
    "pla_matte": {
        "label_en": "PLA Matte",
        "label_pl": "PLA Matte (Matowy)",
        "nozzle_c": "190–230°C",
        "bed_c": "35–65°C",
        "ams_ok": True,
        "finish": "matte",
    },
    "pla_basic": {
        "label_en": "PLA / PLA+",
        "label_pl": "PLA / PLA+",
        "nozzle_c": "190–230°C",
        "bed_c": "35–65°C",
        "ams_ok": True,
        "finish": "gloss",
    },
    "pla_silk": {
        "label_en": "PLA Silk",
        "label_pl": "PLA Silk (Jedwab)",
        "nozzle_c": "210–230°C",
        "bed_c": "45–65°C",
        "ams_ok": True,
        "finish": "silk",
    },
    "pla_special": {
        "label_en": "PLA Special (Metal / Marble / Wood / CF)",
        "label_pl": "PLA Specjalny (Metal / Marble / Wood / CF)",
        "nozzle_c": "200–240°C",
        "bed_c": "45–65°C",
        "ams_ok": True,
        "finish": "special",
    },
    "petg": {
        "label_en": "PETG / PETG HF",
        "label_pl": "PETG / PETG HF",
        "nozzle_c": "230–260°C",
        "bed_c": "65–80°C",
        "ams_ok": True,
        "finish": "gloss",
    },
    "abs_asa": {
        "label_en": "ABS / ASA",
        "label_pl": "ABS / ASA",
        "nozzle_c": "240–270°C",
        "bed_c": "90–105°C",
        "ams_ok": True,
        "finish": "satin",
    },
    "tpu": {
        "label_en": "TPU / Flex",
        "label_pl": "TPU / Elastyczny",
        "nozzle_c": "220–240°C",
        "bed_c": "30–50°C",
        "ams_ok": False,
        "finish": "flex",
    },
    "engineering": {
        "label_en": "Engineering (PA / PC / Support)",
        "label_pl": "Techniczne (PA / PC / Support)",
        "nozzle_c": "260–300°C",
        "bed_c": "80–110°C",
        "ams_ok": True,
        "finish": "technical",
    },
}

# Brands that officially offer filament-only refills / masterspool coils
REFILL_BRANDS: dict[str, dict[str, Any]] = {
    "bambu lab": {"has_refill": True, "default_tare_g": 250.0, "refill_lines": ["PLA Basic", "PLA Matte", "PLA Silk", "PETG HF", "PETG Basic", "PETG Translucent", "ABS", "ASA"]},
    "polymaker": {"has_refill": True, "default_tare_g": 140.0, "refill_lines": ["PolyTerra PLA Matte", "PolyLite PLA"]},
    "sunlu": {"has_refill": True, "default_tare_g": 195.0, "refill_lines": ["PLA+", "PLA Matte", "PETG"]},
    "esun": {"has_refill": True, "default_tare_g": 140.0, "refill_lines": ["PLA+", "ePLA-Matte"]},
    "rosa3d": {"has_refill": True, "default_tare_g": 165.0, "refill_lines": ["PLA Starter", "PLA Matte", "PET-G Standard"]},
    "fiberlogy": {"has_refill": True, "default_tare_g": 240.0, "refill_lines": ["Easy PLA", "Easy PET-G", "PLA Matte"]},
    "prusament": {"has_refill": True, "default_tare_g": 200.0, "refill_lines": ["PLA", "PETG"]},
    "spectrum filaments": {"has_refill": True, "default_tare_g": 220.0, "refill_lines": ["PLA Premium", "PLA Matt", "PET-G Premium"]},
    "elegoo": {"has_refill": False, "default_tare_g": 150.0, "refill_lines": []},
    "overture": {"has_refill": False, "default_tare_g": 145.0, "refill_lines": []},
    "creality": {"has_refill": False, "default_tare_g": 185.0, "refill_lines": []},
    "devil design": {"has_refill": False, "default_tare_g": 230.0, "refill_lines": []},
    "eryone": {"has_refill": False, "default_tare_g": 150.0, "refill_lines": []},
    "anycubic": {"has_refill": False, "default_tare_g": 170.0, "refill_lines": []},
    "3djake": {"has_refill": False, "default_tare_g": 190.0, "refill_lines": []},
}


# ----------------------------------------------------------------------
# Bambu Lab RFID -> Canonical Material Line & Accurate Color Resolution
# ----------------------------------------------------------------------

# Maps Bambu firmware `tray_info_idx` codes -> (base_material, subtype, canonical_line)
BAMBU_TRAY_IDX_TO_LINE: dict[str, tuple[str, str, str]] = {
    "GFA00": ("PLA", "Basic", "PLA Basic"),
    "GFA01": ("PLA", "Matte", "PLA Matte"),
    "GFA02": ("PLA", "Metal", "PLA Metal"),
    "GFA05": ("PLA", "Silk", "PLA Silk"),
    "GFA06": ("PLA", "Silk+", "PLA Silk+"),
    "GFA07": ("PLA", "Marble", "PLA Marble"),
    "GFA08": ("PLA", "Sparkle", "PLA Sparkle"),
    "GFA09": ("PLA", "Tough", "PLA Tough"),
    "GFA10": ("PLA", "Tough+", "PLA Tough+"),
    "GFA11": ("PLA", "Aero", "PLA Aero"),
    "GFA12": ("PLA", "Glow", "PLA Glow"),
    "GFA13": ("PLA", "Dynamic", "PLA Dynamic"),
    "GFA15": ("PLA", "Galaxy", "PLA Galaxy"),
    "GFA16": ("PLA", "Wood", "PLA Wood"),
    "GFA17": ("PLA", "Translucent", "PLA Translucent"),
    "GFA18": ("PLA", "Lite", "PLA Lite"),
    "GFA19": ("PLA", "Pure", "PLA Pure"),
    "GFA50": ("PLA-CF", "", "PLA-CF"),
    "GFG00": ("PETG", "Basic", "PETG Basic"),
    "GFG01": ("PETG", "Translucent", "PETG Translucent"),
    "GFG02": ("PETG", "HF", "PETG HF"),
    "GFG03": ("PETG", "Matte", "PETG Matte"),
    "GFG50": ("PETG-CF", "", "PETG-CF"),
    "GFB00": ("ABS", "", "ABS"),
    "GFB01": ("ASA", "", "ASA"),
    "GFB02": ("ASA-Aero", "", "ASA-Aero"),
    "GFB50": ("ABS-GF", "", "ABS-GF"),
    "GFB51": ("ASA-CF", "", "ASA-CF"),
    "GFU00": ("TPU", "95A HF", "TPU 95A HF"),
    "GFU01": ("TPU", "95A", "TPU 95A"),
    "GFU02": ("TPU", "for AMS", "TPU for AMS"),
    "GFU03": ("TPU", "90A", "TPU 90A"),
    "GFU04": ("TPU", "85A", "TPU 85A"),
    "GFC00": ("PC", "", "PC"),
    "GFC01": ("PC", "FR", "PC FR"),
    "GFN03": ("PA-CF", "", "PA-CF"),
    "GFN04": ("PAHT-CF", "", "PAHT-CF"),
    "GFN05": ("PA6-CF", "", "PA6-CF"),
    "GFN06": ("PPA-CF", "", "PPA-CF"),
    "GFN08": ("PA6-GF", "", "PA6-GF"),
    "GFT01": ("PET-CF", "", "PET-CF"),
    "GFT02": ("PPS-CF", "", "PPS-CF"),
    "GFS02": ("Support", "for PLA", "Support for PLA"),
    "GFS04": ("PVA", "", "PVA"),
    "GFS05": ("Support", "for PLA/PETG", "Support for PLA/PETG"),
}

# Official Bambu RFID tag HEX codes per canonical line where firmware broadcasts
# pure/specific RGB values (e.g. #000000 for PLA Matte Charcoal, #FFFFFF for PLA Basic Jade White,
# #68724D for PLA Matte Dark Green, #BC0900 for PETG HF Red) that differ from UI swatch hexes.
BAMBU_RFID_EXACT_COLORS: dict[tuple[str, str], str] = {
    # PLA Basic
    ("PLA BASIC", "FFFFFF"): "Jade White",
    ("PLA BASIC", "000000"): "Black",
    ("PLA BASIC", "C12E1F"): "Red",
    ("PLA BASIC", "00AE42"): "Bambu Green",
    ("PLA BASIC", "8E9089"): "Gray",
    ("PLA BASIC", "D1D3D5"): "Light Gray",
    ("PLA BASIC", "545454"): "Dark Gray",
    ("PLA BASIC", "0A2CA5"): "Blue",
    ("PLA BASIC", "0056B8"): "Cobalt Blue",
    ("PLA BASIC", "0086D6"): "Cyan",
    ("PLA BASIC", "EC008C"): "Magenta",
    ("PLA BASIC", "F4EE2A"): "Yellow",
    ("PLA BASIC", "FEC600"): "Sunflower Yellow",
    ("PLA BASIC", "FF6A13"): "Orange",
    ("PLA BASIC", "FF9016"): "Pumpkin Orange",
    ("PLA BASIC", "E4BD68"): "Gold",
    ("PLA BASIC", "A6A9AA"): "Silver",
    ("PLA BASIC", "F55A74"): "Pink",
    ("PLA BASIC", "F5547C"): "Hot Pink",
    ("PLA BASIC", "5E43B7"): "Purple",
    ("PLA BASIC", "482960"): "Indigo Purple",
    ("PLA BASIC", "5B6579"): "Blue Gray",
    ("PLA BASIC", "F7E6DE"): "Beige",
    ("PLA BASIC", "9D432C"): "Brown",
    ("PLA BASIC", "6F5034"): "Cocoa Brown",
    ("PLA BASIC", "847D48"): "Bronze",
    ("PLA BASIC", "9D2235"): "Maroon Red",
    ("PLA BASIC", "3F8E43"): "Mistletoe Green",
    ("PLA BASIC", "BECF00"): "Bright Green",
    ("PLA BASIC", "00B1B7"): "Turquoise",
    # PLA Matte
    ("PLA MATTE", "000000"): "Charcoal",
    ("PLA MATTE", "1E293B"): "Charcoal",
    ("PLA MATTE", "141414"): "Cinder Black",
    ("PLA MATTE", "FFFFFF"): "Ivory White",
    ("PLA MATTE", "F8FAFC"): "Ivory White",
    ("PLA MATTE", "9B9EA0"): "Ash Gray",
    ("PLA MATTE", "757575"): "Nardo Gray",
    ("PLA MATTE", "CBC6B8"): "Bone White",
    ("PLA MATTE", "E8DBB7"): "Desert Tan",
    ("PLA MATTE", "DE4343"): "Scarlet Red",
    ("PLA MATTE", "BB3D43"): "Dark Red",
    ("PLA MATTE", "A3D8E1"): "Ice Blue",
    ("PLA MATTE", "56B7E6"): "Sky Blue",
    ("PLA MATTE", "0078BF"): "Marine Blue",
    ("PLA MATTE", "042F56"): "Dark Blue",
    ("PLA MATTE", "E8AFCF"): "Sakura Pink",
    ("PLA MATTE", "AE96D4"): "Lilac Purple",
    ("PLA MATTE", "950051"): "Plum",
    ("PLA MATTE", "AE835B"): "Latte Brown",
    ("PLA MATTE", "7D6556"): "Dark Brown",
    ("PLA MATTE", "4D3324"): "Dark Chocolate",
    ("PLA MATTE", "B15533"): "Terracotta",
    ("PLA MATTE", "F99963"): "Mandarin Orange",
    ("PLA MATTE", "F7D959"): "Lemon Yellow",
    ("PLA MATTE", "61C680"): "Grass Green",
    ("PLA MATTE", "98C93C"): "Apple Green",
    ("PLA MATTE", "C2E189"): "Apple Green",
    ("PLA MATTE", "68724D"): "Dark Green",
    ("PLA MATTE", "2D5A27"): "Dark Green",
    # PETG HF
    ("PETG HF", "000000"): "Black",
    ("PETG HF", "111827"): "Black",
    ("PETG HF", "FFFFFF"): "White",
    ("PETG HF", "F1F5F9"): "White",
    ("PETG HF", "ADB1B2"): "Gray",
    ("PETG HF", "64748B"): "Gray",
    ("PETG HF", "262E30"): "Dark Gray",
    ("PETG HF", "515151"): "Dark Gray",
    ("PETG HF", "24292F"): "Charcoal",
    ("PETG HF", "BC0900"): "Red",
    ("PETG HF", "DC2626"): "Red",
    ("PETG HF", "002E96"): "Blue",
    ("PETG HF", "0056B8"): "Blue",
    ("PETG HF", "1F79E5"): "Lake Blue",
    ("PETG HF", "00AE42"): "Green",
    ("PETG HF", "39541A"): "Forest Green",
    ("PETG HF", "6EE53C"): "Lime Green",
    ("PETG HF", "FFD00B"): "Yellow",
    ("PETG HF", "F75403"): "Orange",
    ("PETG HF", "F9DFB9"): "Cream",
    ("PETG HF", "875718"): "Peanut Brown",
    # PETG Basic / Translucent / CF
    ("PETG BASIC", "000000"): "Black",
    ("PETG BASIC", "FFFFFF"): "White",
    ("PETG BASIC", "8E9089"): "Gray",
    ("PETG BASIC", "C12E1F"): "Red",
    ("PETG TRANSLUCENT", "FFFFFF"): "Clear",
    ("PETG TRANSLUCENT", "F2F4F7"): "Clear",
    ("PETG-CF", "000000"): "Black",
    # PLA Silk / Silk+ / CF / Wood / Marble / Metal
    ("PLA SILK", "FFFFFF"): "White",
    ("PLA SILK", "000000"): "Black",
    ("PLA SILK+", "FFFFFF"): "White",
    ("PLA SILK+", "000000"): "Black",
    ("PLA-CF", "000000"): "Black",
    # ABS / ASA / PC / PAHT-CF / TPU
    ("ABS", "000000"): "Black",
    ("ABS", "FFFFFF"): "White",
    ("ASA", "000000"): "Black",
    ("ASA", "FFFFFF"): "White",
    ("PC", "000000"): "Black",
    ("PC", "FFFFFF"): "White",
    ("PAHT-CF", "000000"): "Black",
    ("TPU 95A HF", "000000"): "Black",
    ("TPU 95A HF", "FFFFFF"): "White",
    ("TPU 95A", "000000"): "Black",
    ("TPU 95A", "FFFFFF"): "White",
    ("TPU FOR AMS", "000000"): "Black",
    ("TPU FOR AMS", "FFFFFF"): "White",
    ("TPU 90A", "000000"): "Black",
    ("TPU 90A", "FFFFFF"): "White",
    ("TPU 85A", "000000"): "Black",
    ("TPU 85A", "FFFFFF"): "White",
}


def _hex6_clean(val: str | None) -> str:
    raw = str(val or "").strip().lstrip("#").upper()
    cleaned = "".join(ch for ch in raw if ch in "0123456789ABCDEF")
    if len(cleaned) >= 6:
        return cleaned[:6]
    if len(cleaned) == 3:
        return "".join(ch * 2 for ch in cleaned)
    return "FFFFFF"


def _rgb_dist(h1: str, h2: str) -> float:
    c1, c2 = _hex6_clean(h1), _hex6_clean(h2)
    r1, g1, b1 = int(c1[0:2], 16), int(c1[2:4], 16), int(c1[4:6], 16)
    r2, g2, b2 = int(c2[0:2], 16), int(c2[2:4], 16), int(c2[4:6], 16)
    return ((r1 - r2) ** 2 + (g1 - g2) ** 2 + (b1 - b2) ** 2) ** 0.5


def resolve_bambu_rfid_line(
    tray_type: str = "",
    tray_sub_brands: str = "",
    tray_info_idx: str = "",
) -> tuple[str, str, str]:
    """Resolve Bambu RFID tray fields -> (material, subtype, canonical_line).

    Prefers firmware `tray_info_idx` (e.g. GFA01 -> ('PLA', 'Matte', 'PLA Matte'))
    when `tray_sub_brands` is absent or incomplete, while respecting explicit
    `tray_sub_brands` when present.
    """
    idx_up = str(tray_info_idx or "").strip().upper()
    raw_type = str(tray_type or "").strip()
    raw_sub = str(tray_sub_brands or "").strip()

    idx_hit = BAMBU_TRAY_IDX_TO_LINE.get(idx_up)
    if idx_hit is not None:
        idx_mat, idx_sub, idx_line = idx_hit
        if not raw_sub or raw_sub.upper() == raw_type.upper():
            return idx_mat, idx_sub, idx_line

    mat = raw_type or (idx_hit[0] if idx_hit else "PLA")
    sub = raw_sub
    if sub:
        if sub.upper() == mat.upper():
            sub = ""
        elif sub.upper().startswith(mat.upper() + " "):
            sub = sub[len(mat):].strip()
        elif sub.upper().startswith(mat.upper() + "-"):
            # e.g. tray_type="PLA", tray_sub_brands="PLA-CF" -> material="PLA-CF", subtype=""
            mat = sub
            sub = ""
    if not sub and idx_hit is not None and idx_hit[0].upper() == mat.upper():
        sub = idx_hit[1]
    canonical = f"{mat} {sub}".strip() if sub else mat
    return mat, sub, canonical


def resolve_bambu_rfid_color_name(
    rgba: str,
    material: str = "",
    subtype: str = "",
    tray_info_idx: str = "",
    extra_catalog: list[tuple[str, str, str, str]] | None = None,
) -> str:
    """Resolve a Bambu Lab RFID HEX/RGBA color to its official color name.

    Uses `material`, `subtype`, and `tray_info_idx` so shared HEX values like
    #FFFFFF (PLA Basic = Jade White, PLA Matte = Ivory White, PETG HF = White)
    and #000000 (PLA Basic = Black, PLA Matte = Charcoal) resolve accurately.
    """
    h = _hex6_clean(rgba)
    if material or subtype or tray_info_idx:
        mat, sub, canonical = resolve_bambu_rfid_line(material, subtype, tray_info_idx)
        line_up = canonical.upper()
        alt_lines = [line_up]
        if line_up.endswith("+"):
            alt_lines.append(line_up[:-1].strip())
        if line_up == "TPU 95A":
            alt_lines.append("TPU 95A HF")
    else:
        mat, sub, canonical = "", "", ""
        alt_lines = []

    # 1. Exact official Bambu RFID HEX override for this line
    for ln in alt_lines:
        hit = BAMBU_RFID_EXACT_COLORS.get((ln, h))
        if hit:
            return hit

    # Build combined Bambu Lab catalog (DB custom rows take priority, then built-in 195 Bambu rows)
    bambu_rows: list[tuple[str, str, str]] = []  # (line_upper, color_name, hex6)
    seen_entries: set[tuple[str, str]] = set()
    for src in (extra_catalog or (), get_full_builtin_color_catalog()):
        for row in src:
            if len(row) < 4:
                continue
            brand_r = str(row[0] or "").strip().lower()
            if "bambu" not in brand_r:
                continue
            ln_r = str(row[1] or "").strip().upper()
            cname_r = str(row[2] or "").strip()
            hx_r = _hex6_clean(row[3])
            if not cname_r:
                continue
            k = (ln_r, cname_r.lower())
            if k in seen_entries:
                continue
            seen_entries.add(k)
            bambu_rows.append((ln_r, cname_r, hx_r))

    # 2. Exact HEX match inside the same canonical Bambu material line
    same_line = [(cname, hx) for ln, cname, hx in bambu_rows if ln in alt_lines]
    for cname, hx in same_line:
        if hx == h:
            return cname

    # 3. Nearest color inside the same canonical Bambu material line
    r_v, g_v, b_v = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    is_extreme_bw = (r_v <= 24 and g_v <= 24 and b_v <= 24) or (r_v >= 235 and g_v >= 235 and b_v >= 235)
    same_line_thresh = 55.0 if is_extreme_bw else 28.0
    if same_line:
        best_name, best_d = "", 999.0
        for cname, hx in same_line:
            d = _rgb_dist(h, hx)
            if d < best_d:
                best_d = d
                best_name = cname
        if best_d <= same_line_thresh:
            return best_name

    # 4. Exact HEX match inside any Bambu line sharing the same base material (e.g. PLA, PETG)
    mat_up = mat.strip().upper()
    if mat_up:
        same_mat = [
            (cname, hx)
            for ln, cname, hx in bambu_rows
            if ln == mat_up or ln.startswith(mat_up + " ") or ln.startswith(mat_up + "-")
        ]
        for cname, hx in same_mat:
            if hx == h:
                return cname
        if same_mat:
            best_name, best_d = "", 999.0
            for cname, hx in same_mat:
                d = _rgb_dist(h, hx)
                if d < best_d:
                    best_d = d
                    best_name = cname
            if best_d <= 22.0:
                return best_name

    # 5. Exact HEX match across all Bambu Lab entries (when material wasn't supplied)
    if h == "000000":
        return "Black"
    if h == "FFFFFF":
        return "White"
    for _ln, cname, hx in bambu_rows:
        if hx == h:
            return cname

    # 6. Tight nearest match across all Bambu Lab entries — avoid mislabeling distant hues
    best_name, best_d = "", 999.0
    for _ln, cname, hx in bambu_rows:
        d = _rgb_dist(h, hx)
        if d < best_d:
            best_d = d
            best_name = cname
    if best_d <= 18.0 and best_name:
        return best_name

    return f"#{h}"

