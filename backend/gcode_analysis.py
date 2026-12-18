"""One-pass analysis of a sliced Bambu Studio / Orca G-code inside a .gcode.3mf.

Everything that needs "how much of which filament is used where" reads it from here:
  * partial (failed / cancelled) prints and skipped objects -> counted millimetres up to a layer
  * splitting a filament between two spools (spool swapped mid-print, AMS backup switch)
  * live "used so far", time until a layer, colour-change countdown
  * purge / prime-tower waste, per-object usage, the print settings snapshot

Formats verified on a real A1 mini file (Bambu Studio 02.09): "; CHANGE_LAYER" + "M73 L<n>" layers,
"M73 P.. R.." minutes left, T<n> tools (T255 / T1000+ are pseudo-tools), "; FLUSH_START/END",
"; FilamentChangeGCodeStart/End", "; FEATURE: Prime tower" / "; WIPE_TOWER_START/END",
"; start printing object, unique label id: N" / "; stop printing object, ...".
"""

from __future__ import annotations

import logging
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Slicer settings worth keeping with each print (config block keys).
SETTINGS_KEYS = (
    "print_settings_id",
    "printer_settings_id",
    "filament_settings_id",
    "filament_ids",
    "filament_type",
    "filament_density",
    "filament_colour",
    "layer_height",
    "initial_layer_print_height",
    "wall_loops",
    "top_shell_layers",
    "bottom_shell_layers",
    "sparse_infill_density",
    "sparse_infill_pattern",
    "enable_support",
    "support_type",
    "enable_prime_tower",
    "brim_type",
    "curr_bed_type",
    "nozzle_diameter",
    "nozzle_temperature",
    "hot_plate_temp",
    "textured_plate_temp",
    "filament_flow_ratio",
    "pressure_advance",
    "outer_wall_speed",
    "seam_position",
    "ironing_type",
    "print_sequence",
    "spiral_mode",
    "timelapse_type",
)

_LAYER_NUM_RE = re.compile(r";\s*layer\s+num/total_layer_(?:num|count):\s*(\d+)")
_CURA_LAYER_RE = re.compile(r"^;\s*LAYER\s*:\s*(\d+)\b", re.IGNORECASE)
_M73_R_RE = re.compile(r"^M73\s+(?:.*\s)?R(\d+)")
_M73_L_RE = re.compile(r"^M73\s+(?:.*\s)?L(\d+)")
_OBJ_START_RE = re.compile(r"start printing object, unique label id:\s*(\d+)")
_CFG_RE = re.compile(r"^;\s*([a-z0-9_]+)\s*=\s*(.*)$")


def _add(d: dict[int, dict[int, float]], layer: int, tool: int, mm: float) -> None:
    row = d.setdefault(layer, {})
    row[tool] = row.get(tool, 0.0) + mm


@dataclass
class GcodeAnalysis:
    total_layers: int = 0
    # layer -> tool -> extruded mm (everything: model, purge, tower)
    mm_layer_tool: dict[int, dict[int, float]] = field(default_factory=dict)
    # layer -> tool -> mm spent on purge / flush / prime tower (subset of the above)
    waste_layer_tool: dict[int, dict[int, float]] = field(default_factory=dict)
    # object id -> layer -> tool -> mm (model only)
    obj_layer_tool: dict[int, dict[int, dict[int, float]]] = field(default_factory=dict)
    layer_remaining_min: dict[int, int] = field(default_factory=dict)
    color_changes: list[dict[str, int]] = field(default_factory=list)
    start_tool: int | None = None  # tool printing when layer 1 begins (before the first colour change)
    settings: dict[str, str] = field(default_factory=dict)
    filament_ids: list[str] = field(default_factory=list)
    objects: dict[int, str] = field(default_factory=dict)
    wants_led_blink: bool = False
    wants_mqtt_bed_cool: bool = False
    mqtt_bed_cool_target_c: float | None = None
    mqtt_cool_sweep: dict[str, float] | None = None
    passive_tall_cooldown: bool = False
    corexy_aux_only_cooldown: bool = False
    has_gcode_timed_cool: bool = False
    max_z_mm: float = 0.0
    # Precision Filament Accounting v2 (v8.4.7)
    pre_layer1_mm_by_tool: dict[int, float] = field(default_factory=dict)
    has_m983_flow_cali: bool = False
    has_turbo_start: bool = False
    slicer_densities: list[float] = field(default_factory=list)

    # --- queries ------------------------------------------------------------------------------------------------
    def tool_total_mm(self, tool: int) -> float:
        return sum(row.get(tool, 0.0) for row in self.mm_layer_tool.values())

    def tools(self) -> list[int]:
        return sorted({t for row in self.mm_layer_tool.values() for t in row})

    def counted_mm(self, tool: int, stop_layer: int | None = None, skipped: dict[int, int] | None = None) -> float:
        """Millimetres of `tool` actually extruded up to and including `stop_layer` (None = whole print), minus the
        parts of skipped objects printed after the layer they were skipped at."""
        total = 0.0
        for layer, row in self.mm_layer_tool.items():
            if stop_layer is None or layer <= stop_layer:
                total += row.get(tool, 0.0)
        for obj_id, skip_layer in (skipped or {}).items():
            for layer, row in (self.obj_layer_tool.get(int(obj_id)) or {}).items():
                if layer > int(skip_layer) and (stop_layer is None or layer <= stop_layer):
                    total -= row.get(tool, 0.0)
        return max(0.0, total)

    def mm_in_layers(self, tool: int, after_layer: int, up_to_layer: int | None) -> float:
        """mm of `tool` in layers (after_layer, up_to_layer]."""
        return sum(
            row.get(tool, 0.0)
            for layer, row in self.mm_layer_tool.items()
            if layer > after_layer and (up_to_layer is None or layer <= up_to_layer)
        )

    def counted_mm_in_layer(self, tool: int, layer: int, skipped: dict[int, int] | None = None) -> float:
        """Extruded mm of `tool` on a single `layer`, excluding objects already skipped before `layer`."""
        lay = int(layer)
        total = float((self.mm_layer_tool.get(lay) or {}).get(tool, 0.0))
        if total <= 0.0:
            return 0.0
        for obj_id, skip_layer in (skipped or {}).items():
            if lay > int(skip_layer):
                total -= float(((self.obj_layer_tool.get(int(obj_id)) or {}).get(lay) or {}).get(tool, 0.0))
        return max(0.0, total)

    def waste_mm(self, tool: int, stop_layer: int | None = None) -> float:
        return sum(
            row.get(tool, 0.0) for layer, row in self.waste_layer_tool.items() if stop_layer is None or layer <= stop_layer
        )

    def resolve_slicer_density(
        self,
        tool: int,
        fallback_slot_density: float | None = None,
    ) -> tuple[float | None, str]:
        """Return `(slicer_density_g_cm3, source)` ONLY when genuinely extracted from G-code / 3MF metadata.

        Never blindly defaults to 1.24 g/cm³ (Generic PLA), preventing +6.45% double density correction on
        Bambu PLA Matte and other filled filaments when no file metadata is present.
        """
        t = int(tool or 0)
        if 0 <= t < len(self.slicer_densities):
            d = float(self.slicer_densities[t])
            if 0.6 <= d <= 3.0:
                return d, "gcode_filament_density"
        if len(self.slicer_densities) == 1 and len(self.tools()) <= 1:
            d0 = float(self.slicer_densities[0])
            if 0.6 <= d0 <= 3.0:
                return d0, "gcode_filament_density"
        if fallback_slot_density is not None:
            try:
                fd = float(fallback_slot_density)
                if 0.6 <= fd <= 3.0:
                    return fd, "3mf_project_settings"
            except (TypeError, ValueError):
                pass
        # Fallback to explicit filament_settings_id / filament_type from G-code config block
        raw_profiles = [x.strip().strip('"') for x in re.split(r"[;]", str(self.settings.get("filament_settings_id") or "")) if x.strip()]
        raw_types = [x.strip().strip('"') for x in re.split(r"[;,]", str(self.settings.get("filament_type") or "")) if x.strip()]
        prof_name = raw_profiles[t] if (0 <= t < len(raw_profiles)) else (raw_profiles[0] if len(raw_profiles) == 1 else "")
        type_name = raw_types[t] if (0 <= t < len(raw_types)) else (raw_types[0] if len(raw_types) == 1 else "")
        combo = f"{prof_name} {type_name}".upper().strip()
        if combo:
            for key, dens in _MATERIAL_DENSITY_TABLE:
                if key in combo:
                    return dens, "gcode_profile_name"
        return None, "unavailable"

    def slicer_density_for_tool(self, tool: int, fallback_material: str = "PLA") -> float:
        """Return the slicer's assumed filament density (g/cm³) for `tool` (0-based), or material default (for mm->g math)."""
        resolved, _src = self.resolve_slicer_density(tool)
        if resolved is not None:
            return resolved
        return default_density_for_material(fallback_material)

    def color_changes_up_to(self, stop_layer: int | None = None) -> list[dict[str, int]]:
        if stop_layer is None:
            return list(self.color_changes)
        sl = int(stop_layer)
        return [cc for cc in self.color_changes if int(cc.get("layer") or 0) <= sl]

    def color_changes_count_by_tool(self, stop_layer: int | None = None) -> dict[int, int]:
        """Count AMS color changes attributed to each target tool up to `stop_layer`."""
        counts: dict[int, int] = {}
        for cc in self.color_changes_up_to(stop_layer):
            t = int(cc.get("tool", 0))
            counts[t] = counts.get(t, 0) + 1
        return counts

    def compute_dynamic_startup_overhead_g(
        self,
        *,
        fallback_overhead_g: float = 1.5,
        m983_extra_g: float = 0.95,
        density_g_cm3: float = 1.24,
        diameter_mm: float = 1.75,
        saw_flow_cali: bool | None = None,
    ) -> tuple[float, dict[str, Any]]:
        """Compute exact startup purge/prime overhead from pre-layer-1 G-code extrusion + M983 Flow Dynamics detection.

        - Strictly mutually exclusive with static `fallback_overhead_g`: when dynamic pre-layer-1 G-code
          is present, `pre_g + flow_g` REPLACES `fallback_overhead_g`.
        - When no pre-layer-1 extrusion is present (`static_fallback`), falls back to `fallback_overhead_g`
          alone without adding `m983_extra_g` on top (preventing 1.5 + 0.95 = 2.45 g double-counting).
        """
        import math as _math

        fb = max(0.0, min(50.0, float(fallback_overhead_g or 0.0)))
        m983_g = max(0.0, min(5.0, float(m983_extra_g or 0.0)))
        dens = float(density_g_cm3) if (0.6 <= float(density_g_cm3 or 0.0) <= 3.0) else 1.24
        diam = float(diameter_mm) if (1.0 <= float(diameter_mm or 0.0) <= 3.5) else 1.75
        pre_mm = sum(max(0.0, float(v or 0.0)) for v in self.pre_layer1_mm_by_tool.values())
        area_mm2 = _math.pi * ((diam / 2.0) ** 2)
        pre_g = round((pre_mm * area_mm2 / 1000.0) * dens, 3)

        flow_cal_active = bool(saw_flow_cali) if saw_flow_cali is not None else bool(self.has_m983_flow_cali)
        flow_g = m983_g if flow_cal_active else 0.0

        if pre_mm > 0.5:
            eff_g = round(max(0.15, min(8.0, pre_g + flow_g)), 2)
            return eff_g, {
                "source": "gcode_dynamic",
                "pre_layer1_mm": round(pre_mm, 1),
                "pre_layer1_g": round(pre_g, 2),
                "flow_cali_active": flow_cal_active,
                "flow_cali_g": round(flow_g, 2),
                "has_turbo_start": bool(self.has_turbo_start),
                "overhead_g": eff_g,
            }
        # No pre-layer-1 extrusion moves in G-code: fall back cleanly to static overhead ONLY (never fb + m983!)
        eff_fb = round(max(0.0, min(50.0, fb)), 2)
        return eff_fb, {
            "source": "static_fallback",
            "pre_layer1_mm": round(pre_mm, 1),
            "pre_layer1_g": round(pre_g, 2),
            "flow_cali_active": flow_cal_active,
            "flow_cali_g": 0.0,
            "has_turbo_start": bool(self.has_turbo_start),
            "overhead_g": eff_fb,
        }

    def slicer_remaining_at_layer(self, layer: int) -> int | None:
        if not self.layer_remaining_min:
            return None
        target = int(layer)
        r = self.layer_remaining_min.get(target)
        if r is not None:
            return int(r)
        keys = sorted(self.layer_remaining_min.keys())
        lo = None
        hi = None
        for k in keys:
            if k < target:
                lo = k
            elif k > target:
                hi = k
                break
        if lo is not None and hi is not None:
            r_lo = self.layer_remaining_min[lo]
            r_hi = self.layer_remaining_min[hi]
            frac = (target - lo) / float(hi - lo)
            return int(round(r_lo + (r_hi - r_lo) * frac))
        if lo is not None:
            return int(self.layer_remaining_min[lo])
        if hi is not None:
            return int(self.layer_remaining_min[hi])
        return None

    def minutes_until_layer(
        self, layer: int, printer_remaining_min: int, cur_layer: int | None = None
    ) -> int | None:
        if printer_remaining_min <= 0 or not self.layer_remaining_min:
            return None
        r = self.slicer_remaining_at_layer(layer)
        if r is None:
            return None
        # When current layer has a slicer remaining-time mark, compute the remaining fraction proportionally
        # against the printer's own remaining_min so Sport/Ludicrous/Silent speed modes never clamp to 0 or double-scale.
        if cur_layer is not None and int(cur_layer) > 0:
            r_cur = self.slicer_remaining_at_layer(int(cur_layer))
            if r_cur is not None and r_cur > 0:
                delta_slicer = max(0, int(r_cur) - int(r))
                return int(round(int(printer_remaining_min) * (delta_slicer / float(r_cur))))
        return max(0, int(printer_remaining_min) - int(r))

    def object_mm(self, obj_id: int, tool: int | None = None) -> float:
        rows = self.obj_layer_tool.get(int(obj_id)) or {}
        return sum((row.get(tool, 0.0) if tool is not None else sum(row.values())) for row in rows.values())

    def object_remaining_mm(self, obj_id: int, skip_layer: int, tool: int | None = None) -> float:
        """Unprinted mm of `obj_id` strictly after `skip_layer` (already-extruded layers <= skip_layer are NOT refunded)."""
        rows = self.obj_layer_tool.get(int(obj_id)) or {}
        sl = int(skip_layer)
        return sum(
            (row.get(tool, 0.0) if tool is not None else sum(row.values()))
            for layer, row in rows.items()
            if int(layer) > sl
        )


def compute_skipped_object_saved_g(object_total_g: float, skip_progress_pct: float) -> float:
    """Fallback saved-grams calculation when per-layer object G-code data is unavailable.

    Only the remaining unprinted share `1 - skip_progress` is subtracted; filament already
    extruded before the skip stays physically on the build plate and is never refunded.
    """
    tot = max(0.0, float(object_total_g or 0.0))
    frac_done = max(0.0, min(1.0, float(skip_progress_pct or 0.0) / 100.0))
    return max(0.0, tot * (1.0 - frac_done))


def compute_segmented_used_g(
    effective_total_g: float,
    current_progress_pct: float,
    skip_snapshots: list[dict[str, Any]] | None = None,
    prev_max_used_g: float = 0.0,
) -> tuple[float, str]:
    """Compute monotonic live `used_so_far_g` from percentage progress, anchored across any mid-print skips.

    - Without skip snapshots, uses `effective_total_g * (current_progress_pct / 100.0)` clamped to `>= prev_max_used_g`.
    - With one or more skip snapshots (`skip_progress`, `used_at_skip`), anchors at the latest snapshot
      and interpolates only the remaining unprinted grams over `[progress_at_skip, 100%]`:
          `remaining_after_skip = max(0.0, effective_total_g - used_at_skip)`
          `delta_frac = (current_progress - progress_at_skip) / (100.0 - progress_at_skip)`
          `used_so_far = used_at_skip + remaining_after_skip * delta_frac`
    - Never decreases below `prev_max_used_g` and safely handles `skip_progress == 0%` and `>= 100%`.
    """
    eff_total = max(0.0, float(effective_total_g or 0.0))
    pct = max(0.0, min(100.0, float(current_progress_pct or 0.0)))
    floor_g = max(0.0, float(prev_max_used_g or 0.0))

    valid_snaps: list[dict[str, Any]] = []
    for snap in (skip_snapshots or []):
        if not isinstance(snap, dict):
            continue
        try:
            sp = max(0.0, min(100.0, float(snap.get("skip_progress", 0.0))))
            ua = max(0.0, float(snap.get("used_at_skip", 0.0)))
            valid_snaps.append({"skip_progress": sp, "used_at_skip": ua})
        except (TypeError, ValueError):
            continue

    if not valid_snaps:
        raw = eff_total * (pct / 100.0) if eff_total > 0.0 else 0.0
        used = max(raw, floor_g)
        cap = max(eff_total, floor_g)
        return (min(used, cap) if cap > 0.0 else 0.0), "estimate"

    # Use the latest recorded skip snapshot as the current segment anchor (preserving chronological order;
    # ties broken by highest used_at_skip so sequential skips at the same progress never move backward).
    anchor = valid_snaps[-1]
    prog_at_skip = float(anchor["skip_progress"])
    anchor_used = float(anchor["used_at_skip"])
    remaining_after_skip = max(0.0, eff_total - anchor_used)

    if prog_at_skip >= 100.0:
        used = anchor_used + (remaining_after_skip if pct >= 100.0 else 0.0)
    elif pct <= prog_at_skip:
        used = anchor_used
    else:
        delta_frac = max(0.0, min(1.0, (pct - prog_at_skip) / (100.0 - prog_at_skip)))
        used = anchor_used + remaining_after_skip * delta_frac

    used = max(used, floor_g)
    cap = max(eff_total, anchor_used, floor_g)
    return (min(used, cap) if cap > 0.0 else 0.0), "segmented"


_MATERIAL_DENSITY_TABLE: list[tuple[str, float]] = [
    ("PLA MATTE", 1.32),
    ("PLA-MATTE", 1.32),
    ("PLA MARBLE", 1.31),
    ("PLA-CF", 1.29),
    ("PLA CF", 1.29),
    ("PLA SPARKLE", 1.28),
    ("PLA GALAXY", 1.28),
    ("PLA METAL", 1.28),
    ("PLA SILK", 1.25),
    ("PLA WOOD", 1.20),
    ("PLA AERO", 1.05),
    ("LW-PLA", 1.05),
    ("PLA", 1.24),
    ("PETG-CF", 1.30),
    ("PETG CF", 1.30),
    ("PETG-GF", 1.32),
    ("PETG", 1.27),
    ("ABS-GF", 1.15),
    ("ABS-CF", 1.14),
    ("ABS", 1.05),
    ("ASA-CF", 1.16),
    ("ASA", 1.07),
    ("TPU", 1.21),
    ("TPE", 1.19),
    ("PA6-CF", 1.18),
    ("PAHT-CF", 1.18),
    ("PA-CF", 1.18),
    ("PA12-CF", 1.17),
    ("PA", 1.14),
    ("NYLON", 1.14),
    ("PC-FR", 1.22),
    ("PC", 1.20),
    ("PVA", 1.23),
    ("HIPS", 1.04),
    ("SUPPORT", 1.24),
]


def default_density_for_material(material: str, subtype: str = "") -> float:
    """Return realistic filament density (g/cm³) taking subtype (Matte, CF, Marble, Silk, etc.) into account."""
    mat = str(material or "PLA").upper().strip()
    sub = str(subtype or "").upper().strip()
    combo = f"{mat} {sub}".strip()
    for key, dens in _MATERIAL_DENSITY_TABLE:
        if key in combo:
            return dens
    return 1.24


def normalize_material_cal_key(material: str, subtype: str = "") -> str:
    """Normalize material + subtype into a clean per-material self-calibration bucket (e.g. PLA, PLA MATTE, PLA-CF, PETG, TPU)."""
    mat = str(material or "PLA").upper().strip()
    sub = str(subtype or "").upper().strip()
    combo = f"{mat} {sub}".strip()
    if "PLA" in mat:
        if "MATTE" in combo:
            return "PLA MATTE"
        if "CF" in combo or "CARBON" in combo:
            return "PLA-CF"
        if "MARBLE" in combo:
            return "PLA MARBLE"
        if "SILK" in combo:
            return "PLA SILK"
        if "WOOD" in combo:
            return "PLA WOOD"
        if "AERO" in combo or "LW-PLA" in combo:
            return "LW-PLA"
        return "PLA"
    if "PETG" in mat:
        if "CF" in combo or "CARBON" in combo:
            return "PETG-CF"
        return "PETG"
    if "TPU" in mat or "TPE" in mat:
        return "TPU"
    if "ASA" in mat:
        return "ASA"
    if "ABS" in mat:
        return "ABS"
    if "PA" in mat or "NYLON" in mat:
        return "PA-CF" if ("CF" in combo or "HT" in combo) else "PA"
    if "PC" == mat or mat.startswith("PC ") or mat.startswith("PC-"):
        return "PC"
    if "PVA" in mat:
        return "PVA"
    return (mat.split()[0] if mat else "PLA")[:20]


def compute_density_ratio_with_meta(
    spool_density: float | None,
    spool_material: str,
    spool_subtype: str = "",
    slicer_density: float | None = None,
    slicer_material: str = "",
    *,
    slicer_density_source: str = "",
) -> tuple[float, dict[str, Any]]:
    """Compute `(spool_density / slicer_density, meta)` ONLY when `slicer_density` was genuinely read from file metadata.

    Rules to prevent double-counting (e.g. +6.45% phantom inflation on Bambu PLA Matte):
    - If `slicer_density` is None or out of range (e.g. Cloud mode without G-code/3MF metadata):
      return `1.0` (NEVER silently assume Generic PLA 1.24 g/cm³!) and log the skip reason.
    - If `abs(spool_density - slicer_density) <= 0.01` g/cm³ (e.g. 1.32 vs 1.31–1.32 Bambu PLA Matte profile):
      return `1.0` (zero correction).
    """
    sp_d = (
        float(spool_density)
        if (spool_density is not None and 0.6 <= float(spool_density) <= 3.0)
        else default_density_for_material(spool_material, spool_subtype)
    )
    sl_d: float | None = None
    if slicer_density is not None:
        try:
            cand = float(slicer_density)
            if 0.6 <= cand <= 3.0:
                sl_d = cand
        except (TypeError, ValueError):
            sl_d = None

    if sl_d is None:
        logger.debug(
            "[Density] Skipped density correction (ratio=1.0) for %s %s (spool=%.3f g/cm³): no slicer_density metadata (source=%s)",
            spool_material,
            spool_subtype,
            sp_d,
            slicer_density_source or "unavailable",
        )
        return 1.0, {
            "spool_density_g_cm3": round(sp_d, 3),
            "slicer_density_g_cm3": None,
            "density_factor": 1.0,
            "density_source": slicer_density_source or "skipped_no_slicer_meta",
            "applied": False,
        }

    if round(abs(sp_d - sl_d), 4) <= 0.01:
        return 1.0, {
            "spool_density_g_cm3": round(sp_d, 3),
            "slicer_density_g_cm3": round(sl_d, 3),
            "density_factor": 1.0,
            "density_source": f"{slicer_density_source or 'slicer'}_matched",
            "applied": False,
        }

    ratio = round(max(0.80, min(1.25, sp_d / sl_d)), 4)
    return ratio, {
        "spool_density_g_cm3": round(sp_d, 3),
        "slicer_density_g_cm3": round(sl_d, 3),
        "density_factor": ratio,
        "density_source": slicer_density_source or "slicer_density",
        "applied": True,
    }


def compute_density_ratio(
    spool_density: float | None,
    spool_material: str,
    spool_subtype: str = "",
    slicer_density: float | None = None,
    slicer_material: str = "",
) -> float:
    """Compute `spool_density / slicer_density` ratio (clamped 0.80..1.25) ONLY when `slicer_density` is explicitly known."""
    ratio, _meta = compute_density_ratio_with_meta(
        spool_density,
        spool_material,
        spool_subtype,
        slicer_density=slicer_density,
        slicer_material=slicer_material,
    )
    return ratio


def resolve_effective_waste_pct(
    global_waste_pct: float,
    material_factors: dict[str, Any] | None,
    material: str,
    subtype: str = "",
    *,
    use_per_material: bool = True,
    nozzle_mm: float | None = None,
) -> tuple[float, str]:
    """Return `(waste_pct, source_key)` using per-material calibrated waste % when available, else global."""
    g_pct = max(0.0, min(25.0, float(global_waste_pct or 0.0)))
    if not isinstance(material_factors, dict) or not material_factors:
        return g_pct, "global"
    mkey = normalize_material_cal_key(material, subtype)
    if nozzle_mm is not None:
        key = f"{mkey if use_per_material else '*'} @{nozzle_mm:.1f}"
        learned = material_factors.get(key)
        if isinstance(learned, dict):
            try:
                value = float(learned["waste_pct"])
                if math.isfinite(value) and int(learned.get("samples") or 0) > 0:
                    return max(0., min(25., value)), key
            except (TypeError, ValueError, KeyError, OverflowError):
                pass
    if not use_per_material:
        return g_pct, "global"
    entry = material_factors.get(mkey)
    if isinstance(entry, dict) and int(entry.get("samples") or 0) >= 1 and entry.get("waste_pct") is not None:
            try:
                mp = max(0.0, min(25.0, float(entry["waste_pct"])))
                return mp, mkey
            except (TypeError, ValueError) as exc:
                logger.debug("Invalid per-material waste_pct for %s: %s", mkey, exc)
    # Fallback to base material family (e.g. PLA MATTE -> PLA) if exact subtype hasn't been calibrated yet
    base_key = mkey.split()[0].split("-")[0]
    if base_key != mkey:
        b_ent = material_factors.get(base_key)
        if isinstance(b_ent, dict) and int(b_ent.get("samples") or 0) >= 1 and b_ent.get("waste_pct") is not None:
            try:
                mp = max(0.0, min(25.0, float(b_ent["waste_pct"])))
                return mp, base_key
            except (TypeError, ValueError) as exc:
                logger.debug("Invalid base-material waste_pct for %s: %s", base_key, exc)
    return g_pct, "global"


def update_material_waste_factors(
    material_factors: dict[str, Any] | None,
    material: str,
    subtype: str,
    global_waste_pct: float,
    expected_remaining_g: float,
    measured_remaining_g: float,
    grams_used_since_last_weigh: float,
    *,
    timestamp_str: str = "",
    min_sample_g: float = 150.0,
    max_outlier_pct: float = 15.0,
    ema_alpha: float = 0.30,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run per-material EMA waste self-calibration without distorting other materials."""
    factors = dict(material_factors) if isinstance(material_factors, dict) else {}
    mkey = normalize_material_cal_key(material, subtype)
    existing = factors.get(mkey) if isinstance(factors.get(mkey), dict) else None
    cur_pct = float(existing["waste_pct"]) if (existing and existing.get("waste_pct") is not None) else float(2.0 if global_waste_pct is None else global_waste_pct)
    cal = compute_self_calibrated_waste_pct(
        cur_pct,
        expected_remaining_g=expected_remaining_g,
        measured_remaining_g=measured_remaining_g,
        grams_used_since_last_weigh=grams_used_since_last_weigh,
        min_sample_g=min_sample_g,
        max_outlier_pct=max_outlier_pct,
        ema_alpha=ema_alpha,
    )
    cal["material_key"] = mkey
    if cal.get("updated"):
        prev_samples = int(existing.get("samples") or 0) if existing else 0
        factors[mkey] = {
            "waste_pct": round(float(cal["new_waste_pct"]), 2),
            "samples": prev_samples + 1,
            "last_drift_g": round(float(cal["drift_g"]), 1),
            "updated_at": timestamp_str,
        }
        cal["samples"] = prev_samples + 1
    return factors, cal


def apply_filament_loss_factor(
    raw_g: float,
    waste_multiplier_pct: float = 0.0,
    per_print_overhead_g: float = 0.0,
    *,
    add_overhead: bool = True,
    density_ratio: float = 1.0,
    ams_changes_count: int = 0,
    ams_change_waste_g: float = 0.0,
) -> float:
    """Apply density correction, configurable waste %, startup overhead, and AMS color-change micro-waste.

    Formula: `effective_g = raw_g * density_ratio * (1 + waste_multiplier_pct / 100) + overhead_g + (ams_changes_count * ams_change_waste_g)`.
    Overhead is only added when `add_overhead` is True.
    """
    base = max(0.0, float(raw_g or 0.0))
    d_ratio = max(0.80, min(1.25, float(density_ratio if density_ratio is not None else 1.0)))
    mult = max(0.0, min(25.0, float(waste_multiplier_pct or 0.0)))
    over = max(0.0, min(50.0, float(per_print_overhead_g or 0.0))) if add_overhead else 0.0
    swaps_n = max(0, int(ams_changes_count or 0))
    swap_g = max(0.0, min(3.0, float(ams_change_waste_g or 0.0))) * swaps_n
    if base <= 0.0 and over <= 0.0 and swap_g <= 0.0:
        return 0.0
    return round(base * d_ratio * (1.0 + mult / 100.0) + over + swap_g, 2)


def build_filament_accounting_breakdown(
    raw_g: float,
    *,
    waste_multiplier_pct: float = 0.0,
    waste_source: str = "global",
    startup_overhead_g: float = 0.0,
    add_overhead: bool = True,
    overhead_source: str = "static_fallback",
    flow_cali_active: bool = False,
    density_ratio: float = 1.0,
    density_meta: dict[str, Any] | None = None,
    ams_changes_count: int = 0,
    ams_change_waste_g: float = 0.0,
    ams_waste_skipped_reason: str = "",
) -> tuple[float, dict[str, Any]]:
    """Compute deducted grams AND return a transparent audit breakdown for tooltips, history, and debug logs."""
    base = max(0.0, float(raw_g or 0.0))
    d_ratio = max(0.80, min(1.25, float(density_ratio if density_ratio is not None else 1.0)))
    mult = max(0.0, min(25.0, float(waste_multiplier_pct or 0.0)))
    over = max(0.0, min(50.0, float(startup_overhead_g or 0.0))) if add_overhead else 0.0
    swaps_n = max(0, int(ams_changes_count or 0))
    swap_g = round(max(0.0, min(3.0, float(ams_change_waste_g or 0.0))) * swaps_n, 2)
    after_density = base * d_ratio
    density_delta_g = round(after_density - base, 2)
    waste_factor_g = round(after_density * (mult / 100.0), 2)
    total_g = apply_filament_loss_factor(
        base,
        waste_multiplier_pct=mult,
        per_print_overhead_g=over,
        add_overhead=add_overhead,
        density_ratio=d_ratio,
        ams_changes_count=swaps_n,
        ams_change_waste_g=ams_change_waste_g,
    )
    dm = density_meta or {}
    breakdown = {
        "base_slicer_g": round(base, 2),
        "density_factor": round(d_ratio, 4),
        "density_delta_g": density_delta_g,
        "slicer_density_g_cm3": dm.get("slicer_density_g_cm3"),
        "spool_density_g_cm3": dm.get("spool_density_g_cm3"),
        "density_source": dm.get("density_source") or ("applied" if abs(d_ratio - 1.0) >= 0.004 else "skipped"),
        "startup_overhead_g": round(over, 2),
        "overhead_source": overhead_source if over > 0.0 else "none",
        "flow_cali_active": bool(flow_cali_active),
        "ams_swaps": swaps_n,
        "ams_waste_g": swap_g,
        "ams_waste_skipped_reason": ams_waste_skipped_reason,
        "waste_pct": round(mult, 2),
        "waste_source": waste_source,
        "waste_factor_g": waste_factor_g,
        "total_deducted_g": total_g,
        # Backwards-compatible aliases
        "raw_g": round(base, 2),
        "density_ratio": round(d_ratio, 4),
        "overhead_g": round(over, 2),
        "ams_swap_waste_g": swap_g,
    }
    return total_g, breakdown


def compute_drift_margin_g(grams_used_since_last_weigh: float) -> float:
    """Dynamic uncertainty margin growing with unweighed consumption: clamp(grams_since_weigh * 0.025, 5, 30)."""
    since = max(0.0, float(grams_used_since_last_weigh or 0.0))
    return round(max(5.0, min(30.0, since * 0.025)), 1)


def classify_runout_risk(after_print_raw_g: float, drift_margin_g: float) -> dict[str, Any]:
    """3-state runout risk classification for active prints and Pre-Flight checks.

    - `safe` (Green): `after_print_raw_g >= drift_margin_g`
    - `risk` (Yellow/Amber): `0 <= after_print_raw_g < drift_margin_g`
    - `shortage` (Red): `after_print_raw_g < 0`
    """
    after_v = float(after_print_raw_g or 0.0)
    margin = max(5.0, float(drift_margin_g or 5.0))
    if after_v < 0.0:
        level = "shortage"
    elif after_v < margin:
        level = "risk"
    else:
        level = "safe"
    return {
        "level": level,
        "after_print_raw_g": round(after_v, 1),
        "drift_margin_g": round(margin, 1),
        "shortfall_g": round(max(0.0, -after_v), 1),
        "buffer_g": round(max(0.0, after_v), 1),
    }


def compute_self_calibrated_waste_pct(
    current_waste_pct: float,
    expected_remaining_g: float,
    measured_remaining_g: float,
    grams_used_since_last_weigh: float,
    *,
    min_sample_g: float = 150.0,
    max_outlier_pct: float = 15.0,
    ema_alpha: float = 0.30,
    min_pct: float = 0.0,
    max_pct: float = 6.0,
) -> dict[str, Any]:
    """Self-calibrate `waste_multiplier_pct` on spool weigh-in using outlier-protected EMA smoothing.

    - `expected_remaining_g` MUST be the unclamped theoretical remaining (`label_weight - weight_used`),
      which may be negative when over-deduction pushed display remaining to 0.0 g.
    - Positive `drift_g = expected_remaining_g - measured_remaining_g` means the physical spool lost MORE
      filament than tracked (we under-counted), nudging `waste_multiplier_pct` upward.
    - Negative `drift_g` (physical spool has MORE filament left than tracked, e.g. 90 g actual vs 0 g or -20 g
      theoretical) drives `waste_multiplier_pct` DOWNWARD toward `min_pct` (0.0%).
    """
    try:
        raw_cur = float(current_waste_pct if current_waste_pct is not None else 0.0)
    except (TypeError, ValueError):
        raw_cur = 0.0
    if not math.isfinite(raw_cur):
        raw_cur = 0.0
    eff_max = max(float(max_pct), min(15.0, raw_cur))
    cur_pct = max(min_pct, min(eff_max, raw_cur))
    try:
        raw_sample = float(grams_used_since_last_weigh if grams_used_since_last_weigh is not None else 0.0)
        exp_rem = float(expected_remaining_g)
        meas_rem = float(measured_remaining_g)
    except (TypeError, ValueError):
        return {
            "updated": False,
            "reason": "invalid_input",
            "old_waste_pct": round(cur_pct, 2),
            "new_waste_pct": round(cur_pct, 2),
            "drift_g": 0.0,
            "observed_extra_pct": 0.0,
            "sample_grams": 0.0,
            "outlier_limit_pct": float(max_outlier_pct),
        }
    # Allow negative unclamped theoretical expected_remaining_g (over-deducted spool at 0.0 g UI),
    # while still rejecting non-finite numbers and negative physical measured weight.
    if not (math.isfinite(raw_sample) and math.isfinite(exp_rem) and math.isfinite(meas_rem)) or meas_rem < 0.0:
        return {
            "updated": False,
            "reason": "invalid_input",
            "old_waste_pct": round(cur_pct, 2),
            "new_waste_pct": round(cur_pct, 2),
            "drift_g": 0.0,
            "observed_extra_pct": 0.0,
            "sample_grams": round(max(0.0, raw_sample), 1) if math.isfinite(raw_sample) else 0.0,
            "outlier_limit_pct": float(max_outlier_pct),
        }
    sample_g = max(0.0, raw_sample)
    drift_g = exp_rem - meas_rem
    if sample_g < min_sample_g:
        return {
            "updated": False,
            "reason": "sample_too_small",
            "old_waste_pct": round(cur_pct, 2),
            "new_waste_pct": round(cur_pct, 2),
            "drift_g": round(drift_g, 1),
            "observed_extra_pct": 0.0,
            "sample_grams": round(sample_g, 1),
            "theoretical_expected_g": round(exp_rem, 1),
            "outlier_limit_pct": float(max_outlier_pct),
        }
    observed_extra_pct = (drift_g / sample_g) * 100.0
    if abs(observed_extra_pct) > max_outlier_pct:
        return {
            "updated": False,
            "reason": "outlier",
            "old_waste_pct": round(cur_pct, 2),
            "new_waste_pct": round(cur_pct, 2),
            "drift_g": round(drift_g, 1),
            "observed_extra_pct": round(observed_extra_pct, 2),
            "sample_grams": round(sample_g, 1),
            "theoretical_expected_g": round(exp_rem, 1),
            "outlier_limit_pct": float(max_outlier_pct),
        }
    implied_target = max(min_pct, min(eff_max, cur_pct + observed_extra_pct))
    new_pct = round(max(min_pct, min(eff_max, (1.0 - ema_alpha) * cur_pct + ema_alpha * implied_target)), 2)
    return {
        "updated": True,
        "reason": "calibrated",
        "old_waste_pct": round(cur_pct, 2),
        "new_waste_pct": new_pct,
        "drift_g": round(drift_g, 1),
        "observed_extra_pct": round(observed_extra_pct, 2),
        "sample_grams": round(sample_g, 1),
        "theoretical_expected_g": round(exp_rem, 1),
        "outlier_limit_pct": float(max_outlier_pct),
    }


from backend.threemf import _plate_gcode, _read_zip_member_capped, _slice_plate


def _read_slice_info_objects(zf: zipfile.ZipFile, plate_index: int) -> dict[int, str]:
    out: dict[int, str] = {}
    try:
        if "Metadata/slice_info.config" not in zf.namelist():
            return out
        raw_xml = _read_zip_member_capped(zf, "Metadata/slice_info.config", 16 * 1024 * 1024)
        if not raw_xml:
            return out
        root = ET.fromstring(raw_xml)
        plate = _slice_plate(root.findall(".//plate"), plate_index)
        if plate is not None:
            for obj in plate.findall("object"):
                try:
                    oid = int(obj.get("identify_id") or 0)
                    if oid > 0:
                        out[oid] = str(obj.get("name") or "").strip()
                except ValueError:
                    continue
    except Exception as exc:  # optional metadata
        logger.debug("slice_info objects unavailable: %s", exc)
    return out


_M625_ID_RE = re.compile(r"^M625\s+(?:.*\s)?I(\d+)")
_EXCL_OBJ_START_RE = re.compile(r"""^EXCLUDE_OBJECT_START\s+.*NAME=(?:"([^"]+)"|'([^']+)'|([^\s;]+))""")


def analyze_gcode_in_3mf(file_path: Path, plate_index: int | None = None) -> GcodeAnalysis | None:
    """Parse the plate's G-code once. Returns None when the file has no G-code (unsliced project)."""
    out = GcodeAnalysis()
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            entry = _plate_gcode(zf.namelist(), plate_index)
            if entry is None:
                return None
            p_idx = plate_index or 1
            m_idx = re.search(r"plate_(\d+)\.gcode$", entry, re.I)
            out.objects = _read_slice_info_objects(zf, int(m_idx.group(1)) if m_idx else p_idx)
            obj_name_to_id = {name: oid for oid, name in out.objects.items() if name}

            layer = 0
            tool: int | None = None
            rel_e = True
            last_e = 0.0
            retract_debt = 0.0
            last_r = -1
            in_flush = False
            in_change = False
            in_tower = False
            in_config = False
            in_end_gcode = False
            rel_xyz = False
            cur_obj: int | None = None

            from backend.threemf import ZipDecompressionLimitError, iter_zip_lines_bounded
            with zf.open(entry) as fh:
                for raw in iter_zip_lines_bounded(fh):
                    line = raw.decode("utf-8", errors="ignore").strip()
                    if not line:
                        continue
                    if line[0] == ";":
                        if in_config:
                            if "CONFIG_BLOCK_END" in line:
                                in_config = False
                                continue
                            m = _CFG_RE.match(line)
                            if m and m.group(1) in SETTINGS_KEYS:
                                out.settings[m.group(1)] = m.group(2).strip()[:400]
                            continue
                        comment = line[1:].lstrip()
                        if "CONFIG_BLOCK_START" in line:
                            in_config = True
                            continue
                        if "MACHINE_END_GCODE_START" in line or "EXECUTABLE_BLOCK_END" in line:
                            in_end_gcode = True
                        m = _LAYER_NUM_RE.search(line)
                        if m:
                            layer = int(m.group(1))
                        elif (mc := _CURA_LAYER_RE.match(line)) is not None:
                            layer = int(mc.group(1))
                        elif comment.startswith(("CHANGE_LAYER", "LAYER_CHANGE")):
                            layer += 1
                        elif comment.startswith("FLUSH_START"):
                            in_flush = True
                            retract_debt = 0.0
                        elif comment.startswith("FLUSH_END"):
                            in_flush = False
                        elif comment.startswith("FilamentChangeGCodeStart"):
                            in_change = True
                            retract_debt = 0.0
                        elif comment.startswith("FilamentChangeGCodeEnd"):
                            in_change = False
                        elif comment.startswith("WIPE_TOWER_START"):
                            in_tower = True
                        elif comment.startswith("WIPE_TOWER_END"):
                            in_tower = False
                        elif "Visual LED blink completion alert" in line:
                            out.wants_led_blink = True
                        elif layer == 0 and ("Turbo Start" in line or "Poop Saver" in line or "SpoolPilot" in line):
                            out.has_turbo_start = True
                        elif (
                            "Unified Post-Print Cooling" in line
                            or "Post-Print Turbo Fan" in line
                            or "Wait for bed to cool" in line
                        ):
                            out.has_gcode_timed_cool = True
                        elif "Park Center Over Bed for Live MQTT Bed Cooling" in line or "Hybrid Dual-Mode Bed Cooling" in line:
                            out.wants_mqtt_bed_cool = True
                            mt = re.search(r"\bTARGET=(\d+(?:\.\d+)?)", line)
                            if mt:
                                try:
                                    tv = float(mt.group(1))
                                    if 20.0 <= tv <= 65.0:
                                        out.mqtt_bed_cool_target_c = tv
                                except ValueError:
                                    pass
                        elif "MQTT_COOL_PASSIVE_TALL" in line and "{" not in line:
                            out.passive_tall_cooldown = True
                            mt = re.search(r"\bTARGET=(\d+(?:\.\d+)?)", line)
                            if mt:
                                try:
                                    tv = float(mt.group(1))
                                    if 20.0 <= tv <= 65.0:
                                        out.mqtt_bed_cool_target_c = tv
                                except ValueError:
                                    pass
                        elif "MQTT_COOL_COREXY_AUX_ONLY" in line and "{" not in line:
                            out.corexy_aux_only_cooldown = True
                            out.wants_mqtt_bed_cool = True
                            mt = re.search(r"\bTARGET=(\d+(?:\.\d+)?)", line)
                            if mt:
                                try:
                                    tv = float(mt.group(1))
                                    if 20.0 <= tv <= 65.0:
                                        out.mqtt_bed_cool_target_c = tv
                                except ValueError:
                                    pass
                        elif "MQTT_COOL_SWEEP_SAFE" in line and "{" not in line:
                            out.wants_mqtt_bed_cool = True
                            kv: dict[str, float] = {}
                            for km in re.finditer(r"\b(XMIN|XMAX|XMID|YMIN|YMAX|YMID|ZUP|ZHOVER|PARKX|PARKY|TARGET)=(-?\d+(?:\.\d+)?)", line):
                                try:
                                    fval = float(km.group(2))
                                    if math.isfinite(fval):
                                        kname = km.group(1).lower()
                                        if kname in ("zup", "zhover"):
                                            fval = max(0.0, min(400.0, fval))
                                        elif kname == "target":
                                            fval = max(0.0, min(120.0, fval))
                                        else:
                                            fval = max(-100.0, min(500.0, fval))
                                        kv[kname] = fval
                                except ValueError as exc:
                                    logger.debug("Invalid sweep metadata token: %s", exc)
                            req_keys = ("xmin", "xmax", "xmid", "ymin", "ymax", "ymid", "zup", "parkx", "parky")
                            if all(k in kv for k in req_keys):
                                out.mqtt_cool_sweep = kv
                            if "target" in kv and 20.0 <= kv["target"] <= 65.0:
                                out.mqtt_bed_cool_target_c = kv["target"]
                        elif comment.startswith("FEATURE:"):
                            in_tower = "prime tower" in comment.lower() or "wipe tower" in comment.lower()
                        elif "start printing object" in line:
                            mo = _OBJ_START_RE.search(line)
                            cur_obj = int(mo.group(1)) if mo else None
                        elif "stop printing object" in line:
                            cur_obj = None
                        continue
                    code = line.split(";", 1)[0].strip()
                    if not code:
                        continue
                    c0 = code[0]
                    if c0 == "E":
                        if code.startswith("EXCLUDE_OBJECT_START"):
                            me = _EXCL_OBJ_START_RE.match(code)
                            if me:
                                raw_name = (me.group(1) or me.group(2) or me.group(3) or "").strip()
                                cur_obj = obj_name_to_id.get(raw_name)
                        elif code.startswith("EXCLUDE_OBJECT_END"):
                            cur_obj = None
                        continue
                    if c0 == "M":
                        if code.startswith("M73 ") or code.startswith("M73\t"):
                            ml = _M73_L_RE.match(code)
                            if ml:
                                layer = int(ml.group(1))
                            mr = _M73_R_RE.match(code)
                            if mr:
                                last_r = int(mr.group(1))
                                if layer >= 1 and layer not in out.layer_remaining_min:
                                    out.layer_remaining_min[layer] = last_r
                        elif code.startswith("M625 ") or code.startswith("M625\t"):
                            m625 = _M625_ID_RE.match(code)
                            if m625:
                                oid = int(m625.group(1))
                                cur_obj = oid if oid > 0 else None
                        elif code == "M83":
                            rel_e = True
                        elif code == "M82":
                            rel_e = False
                        elif layer == 0 and (
                            code == "M983"
                            or code.startswith(("M983 ", "M983\t", "M983.1", "M983.3"))
                        ):
                            out.has_m983_flow_cali = True
                        continue
                    if c0 == "T" and 1 < len(code) <= 5 and code[1:].isdigit():
                        t_idx = int(code[1:])
                        if t_idx >= 64:  # T254 external, T255 unload, T1000/T1100 cutter/nozzle ops: not a project filament
                            continue
                        if tool is not None and t_idx != tool and layer >= 1:
                            if out.start_tool is None:
                                out.start_tool = tool
                            out.color_changes.append({"layer": layer, "tool": t_idx, "remaining_min": last_r})
                        tool = t_idx
                        retract_debt = 0.0
                        continue
                    if c0 == "G":
                        if code == "G91" or code.startswith(("G91 ", "G91\t")):
                            rel_xyz = True
                            continue
                        if code == "G90" or code.startswith(("G90 ", "G90\t")):
                            rel_xyz = False
                            continue
                        if code.startswith("G92"):
                            if "E" in code:
                                try:
                                    g92_e = float(code.split("E", 1)[1].split()[0])
                                    if math.isfinite(g92_e):
                                        last_e = g92_e
                                except (ValueError, IndexError):
                                    last_e = 0.0
                            continue
                        if code[:3] not in ("G0 ", "G1 ", "G2 ", "G3 "):
                            continue
                        if "Z" in code and layer >= 1 and not in_change and not in_end_gcode and not rel_xyz:
                            for tok_z in code.split()[1:]:
                                if tok_z[0] == "Z":
                                    try:
                                        zv = float(tok_z[1:])
                                        if math.isfinite(zv) and 0.0 < zv <= 400.0 and zv > out.max_z_mm:
                                            out.max_z_mm = zv
                                    except ValueError:
                                        logger.debug("Ignoring non-numeric Z token %r", tok_z)
                                    break
                        if "E" not in code:
                            continue
                        for tok in code.split()[1:]:
                            if tok[0] == "E":
                                try:
                                    ev = float(tok[1:])
                                except ValueError:
                                    break
                                if not math.isfinite(ev):
                                    break
                                delta = ev if rel_e else (ev - last_e)
                                if not rel_e:
                                    last_e = ev
                                if delta < 0:
                                    if not (in_flush or in_change):
                                        retract_debt = min(retract_debt + (-delta), 15.0)
                                elif delta > 0:
                                    net_delta = delta
                                    if retract_debt > 0.0 and not (in_flush or in_change):
                                        paid = min(retract_debt, net_delta)
                                        retract_debt -= paid
                                        net_delta -= paid
                                    if net_delta > 0.0:
                                        if tool is None and layer >= 1:
                                            tool = 0
                                        t_use = tool if tool is not None else 0
                                        if layer == 0:
                                            out.pre_layer1_mm_by_tool[t_use] = out.pre_layer1_mm_by_tool.get(t_use, 0.0) + net_delta
                                        _add(out.mm_layer_tool, layer, t_use, net_delta)
                                        if in_flush or in_change or in_tower:
                                            _add(out.waste_layer_tool, layer, t_use, net_delta)
                                        elif cur_obj is not None:
                                            _add(out.obj_layer_tool.setdefault(cur_obj, {}), layer, t_use, net_delta)
                                break
            out.total_layers = max([layer] + list(out.mm_layer_tool.keys()))
            if out.color_changes:
                total_r = max(out.layer_remaining_min.values()) if out.layer_remaining_min else 0
                for cc in out.color_changes:
                    if int(cc.get("remaining_min", -1)) < 0:
                        cc["remaining_min"] = max(0, int(total_r))
            ids = out.settings.get("filament_ids", "")
            out.filament_ids = [x.strip() for x in ids.split(";")] if ids else []
            raw_dens = str(out.settings.get("filament_density", "")).strip()
            if raw_dens:
                parsed_dens: list[float] = []
                for part in re.split(r"[,;]", raw_dens):
                    ps = part.strip().strip('"')
                    # Preserve the tool index when a project has empty/invalid density fields.
                    try:
                        dv = float(ps)
                    except ValueError:
                        dv = 0.0
                    parsed_dens.append(dv if 0.6 <= dv <= 3.0 else 0.0)
                out.slicer_densities = parsed_dens
    except Exception as exc:
        logger.debug("G-code analysis failed for %s: %s", file_path, exc)
        return None
    return out


def slot_grams_from_analysis(
    analysis: GcodeAnalysis,
    slot_used_g: dict[int, float],
    stop_layer: int | None = None,
    skipped: dict[int, int] | None = None,
) -> dict[int, float]:
    """Grams per 3MF filament slot (1-based): slicer weight x share of that filament's G-code millimetres actually
    run (up to `stop_layer`, without skipped objects). Never more than the slicer weight."""
    out: dict[int, float] = {}
    all_tools = analysis.tools()
    for sid, used_g in slot_used_g.items():
        tool = int(sid) - 1
        tot = analysis.tool_total_mm(tool)
        if tot <= 0 and len(slot_used_g) == 1 and all_tools == [0]:
            tool = 0
            tot = analysis.tool_total_mm(0)
        if tot <= 0:
            out[int(sid)] = round(float(used_g), 2) if stop_layer is None and not skipped else 0.0
            continue
        share = min(1.0, analysis.counted_mm(tool, stop_layer, skipped) / tot)
        out[int(sid)] = round(float(used_g) * share, 2)
    return out


def settings_summary(analysis: GcodeAnalysis) -> dict[str, Any]:
    """Compact, display-friendly copy of the slicer settings."""
    s = analysis.settings

    def first(key: str) -> str:
        return str(s.get(key, "")).split(";")[0].split(",")[0].strip().strip('"')

    used_tools = [t for t in analysis.tools() if analysis.tool_total_mm(t) > 0.1]

    raw_profiles = [x.strip().strip('"') for x in s.get("filament_settings_id", "").split(";") if x.strip()]
    if used_tools and raw_profiles:
        picked_profiles = [raw_profiles[t] for t in used_tools if 0 <= t < len(raw_profiles)]
        filament_profiles = list(dict.fromkeys(picked_profiles or raw_profiles))
    else:
        filament_profiles = list(dict.fromkeys(raw_profiles))

    raw_temps_str = str(s.get("nozzle_temperature", "")).strip()
    raw_temps = [x.strip().strip('"') for x in re.split(r"[,;]", raw_temps_str) if x.strip()]
    if used_tools and raw_temps:
        picked_temps = [raw_temps[t] for t in used_tools if 0 <= t < len(raw_temps)]
        nozzle_temps = " / ".join(dict.fromkeys(picked_temps or raw_temps))
    else:
        nozzle_temps = " / ".join(dict.fromkeys(raw_temps)) if raw_temps else raw_temps_str

    def _pick_tool_float_str(setting_key: str, min_v: float, max_v: float, max_dec: int = 3) -> str:
        raw_str = str(s.get(setting_key, "")).strip()
        if not raw_str:
            return ""
        raw_parts = [x.strip().strip('"') for x in re.split(r"[,;]", raw_str) if x.strip()]
        chosen = [raw_parts[t] for t in used_tools if 0 <= t < len(raw_parts)] if (used_tools and raw_parts) else raw_parts
        formatted: list[str] = []
        for item in chosen:
            try:
                fv = float(item)
                if min_v <= fv <= max_v:
                    txt = f"{fv:.{max_dec}f}".rstrip("0").rstrip(".")
                    if "." not in txt and max_dec <= 3 and setting_key == "filament_flow_ratio":
                        txt = f"{fv:.2f}"
                    elif setting_key == "filament_flow_ratio" and len(txt.split(".")[-1]) < 2:
                        txt = f"{fv:.2f}"
                    if txt not in formatted:
                        formatted.append(txt)
            except ValueError:
                pass
        return " / ".join(formatted)

    flow_ratios = _pick_tool_float_str("filament_flow_ratio", 0.50, 1.50, 3)
    pa_summary = _pick_tool_float_str("pressure_advance", 0.0001, 2.0, 4)

    return {
        "print_profile": first("print_settings_id"),
        "printer_profile": first("printer_settings_id"),
        "filament_profiles": filament_profiles,
        "layer_height": first("layer_height"),
        "first_layer_height": first("initial_layer_print_height"),
        "walls": first("wall_loops"),
        "top_layers": first("top_shell_layers"),
        "bottom_layers": first("bottom_shell_layers"),
        "infill": first("sparse_infill_density"),
        "infill_pattern": first("sparse_infill_pattern"),
        "supports": (first("support_type") if first("enable_support") == "1" else "off"),
        "prime_tower": first("enable_prime_tower") == "1",
        "brim": first("brim_type"),
        "bed": first("curr_bed_type"),
        "nozzle": first("nozzle_diameter"),
        "nozzle_temps": nozzle_temps,
        "flow_ratios": flow_ratios,
        "pressure_advance": pa_summary,
        "seam": first("seam_position"),
        "ironing": first("ironing_type"),
        "sequence": first("print_sequence"),
        "vase": first("spiral_mode") == "1",
    }
