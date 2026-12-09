"""AMS Multi-Color Continuation & Spool-Finisher 3MF Engine for SpoolPilot.

Solves Bambu Lab's AMS limitation where continuing a print with a DIFFERENT color
from another AMS slot is blocked by firmware (especially with Bambu RFID spools and
AMS Lite).

How Spool-Finisher 3MF works:
1. Parses a sliced `.gcode.3mf` (`Metadata/plate_*.gcode` + `Metadata/slice_info.config`).
2. Computes cumulative filament extruded (grams) at every layer boundary for the
   depleting source tool (`source_tool_idx`, 0-based).
3. Finds the exact layer `switch_layer` right before cumulative usage exceeds
   `remaining_g - safety_margin_g`.
4. Injects a clean, safe Bambu Lab AMS filament-change sequence (`M620 S<target>A` /
   `T<target>` / `M621 S<target>A` + controlled flush/prime + mode/temp restore) at
   the start of `switch_layer`, remaps any later `T<source>` references to
   `T<target>`, recalculates `Metadata/plate_*.gcode.md5`, and updates
   `Metadata/slice_info.config` so both Bambu Studio and SpoolPilot Pre-Flight see
   the two-slot split accurately.
"""

from __future__ import annotations

import hashlib
import io
import logging
import math
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

from backend.bambu_hardware import get_printer_spec
from backend.drivers.filament_math import grams_to_mm
from backend.threemf import _read_zip_member_capped

logger = logging.getLogger(__name__)
_MAX_SLICE_XML_BYTES = 8 * 1024 * 1024
_MAX_GCODE_BYTES = 32 * 1024 * 1024
_MAX_ARCHIVE_MEMBER_BYTES = 32 * 1024 * 1024

# Default filament densities (g/cm^3) for 1.75 mm filament when G-code doesn't specify density
_MATERIAL_DENSITY_G_CM3: dict[str, float] = {
    "PLA": 1.24,
    "PETG": 1.27,
    "ABS": 1.05,
    "ASA": 1.07,
    "TPU": 1.21,
    "TPE": 1.19,
    "PA": 1.14,
    "PA6": 1.14,
    "PAHT": 1.18,
    "PC": 1.20,
    "PVA": 1.23,
    "HIPS": 1.04,
    "SUPPORT": 1.24,
}

_LAYER_RE = re.compile(r"^\s*;\s*(?:CHANGE_LAYER|LAYER_CHANGE)\b", re.IGNORECASE)
_TOOL_RE = re.compile(r"^\s*T(\d{1,2})\b")
_G01_RE = re.compile(r"^\s*G[01]\b(.*)$", re.IGNORECASE)
_E_PARAM_RE = re.compile(r"\bE([-+]?\d*\.?\d+)")
_Z_PARAM_RE = re.compile(r"\bZ([-+]?\d*\.?\d+)")
_G92_E_RE = re.compile(r"^\s*G92\b.*\bE([-+]?\d*\.?\d+)", re.IGNORECASE)
_M620_S_RE = re.compile(r"^(\s*M620\s+S)(\d+)([A-Za-z]?)(.*)$")
_M621_S_RE = re.compile(r"^(\s*M621\s+S)(\d+)([A-Za-z]?)(.*)$")


def _density_for_material(mat: str) -> float:
    up = str(mat or "PLA").upper().strip()
    for prefix, dens in sorted(_MATERIAL_DENSITY_G_CM3.items(), key=lambda kv: len(kv[0]), reverse=True):
        if up.startswith(prefix):
            return dens
    return 1.24


def _mm_to_grams(mm: float, density_g_cm3: float = 1.24, diameter_mm: float = 1.75) -> float:
    if mm <= 0:
        return 0.0
    radius_mm = diameter_mm / 2.0
    vol_mm3 = math.pi * (radius_mm ** 2) * mm
    vol_cm3 = vol_mm3 / 1000.0
    return vol_cm3 * density_g_cm3


def _pick_plate_gcode_member(zf: zipfile.ZipFile, plate_index: int | None = None) -> str | None:
    gcode_members = sorted(n for n in zf.namelist() if n.lower().endswith(".gcode"))
    if not gcode_members:
        return None
    if plate_index is not None:
        wanted = f"metadata/plate_{int(plate_index)}.gcode"
        for m in gcode_members:
            if m.lower() == wanted:
                return m
    for m in gcode_members:
        if m.lower() == "metadata/plate_1.gcode":
            return m
    return gcode_members[0]


def _extract_slicer_slot_grams(
    zf: zipfile.ZipFile,
    source_tool_idx: int,
    plate_index: int | None = None,
) -> tuple[float | None, str, str]:
    """Return `(used_g_from_slice_info, material_type, color_hex)` for 1-based slot `source_tool_idx + 1` on `plate_index`."""
    if "Metadata/slice_info.config" not in zf.namelist():
        return None, "PLA", "#FFFFFF"
    try:
        raw_bytes = _read_zip_member_capped(zf, "Metadata/slice_info.config", _MAX_SLICE_XML_BYTES)
        if not raw_bytes:
            return None, "PLA", "#FFFFFF"
        raw = raw_bytes.decode("utf-8", errors="ignore")
        root = ET.fromstring(raw)
        target_id = str(int(source_tool_idx) + 1)
        plates = root.findall(".//plate")
        selected_plate = None
        if plate_index is not None:
            want_idx = str(int(plate_index))
            for pl in plates:
                for md in pl.findall("metadata"):
                    if md.get("key") == "index" and str(md.get("value") or "").strip() == want_idx:
                        selected_plate = pl
                        break
                if selected_plate is not None:
                    break
        search_plates = [selected_plate] if selected_plate is not None else plates
        for pl in search_plates:
            if pl is None:
                continue
            for fil in pl.findall("filament"):
                if str(fil.get("id") or "") == target_id:
                    ug = float(fil.get("used_g") or 0.0)
                    mat = (fil.get("type") or "PLA").strip() or "PLA"
                    col = (fil.get("color") or "#FFFFFF").strip() or "#FFFFFF"
                    return (ug if math.isfinite(ug) and ug > 0 else None), mat, col
    except Exception as exc:
        logger.debug("slice_info extraction skipped: %s", exc)
    return None, "PLA", "#FFFFFF"


def _scan_gcode_layers(
    lines: list[str],
    source_tool_idx: int,
    density_g_cm3: float,
    slicer_total_g: float | None = None,
) -> dict[str, Any]:
    """Scan plate G-code line-by-line and compute cumulative grams for `source_tool_idx` at every layer boundary."""
    abs_extrusion = True
    cur_e = 0.0
    cur_tool = 0
    cur_z = 0.4
    layer_num = 0
    raw_mm_source = 0.0
    raw_mm_total = 0.0

    # Each entry: {"layer": int, "line_idx": int, "raw_mm_source": float, "z": float, "abs_e": bool}
    layer_points: list[dict[str, Any]] = []
    # Also remember first G-code layer start
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if _LAYER_RE.match(line):
            layer_num += 1
            layer_points.append(
                {
                    "layer": layer_num,
                    "line_idx": idx,
                    "raw_mm_source": raw_mm_source,
                    "z": cur_z,
                    "abs_e": abs_extrusion,
                    "cur_e": cur_e,
                    "cur_tool": cur_tool,
                }
            )
            continue
        if stripped.startswith(";"):
            continue

        # Strip inline comment
        code = stripped.split(";", 1)[0].strip()
        if not code:
            continue
        up = code.upper()

        if up.startswith("M82"):
            abs_extrusion = True
            continue
        if up.startswith("M83"):
            abs_extrusion = False
            continue
        m_g92 = _G92_E_RE.match(code)
        if m_g92:
            try:
                g92_e = float(m_g92.group(1))
                if math.isfinite(g92_e):
                    cur_e = g92_e
            except ValueError as exc:
                logger.debug("Ignoring invalid G92 E value: %s", exc)
            continue
        m_tool = _TOOL_RE.match(code)
        if m_tool:
            t_num = int(m_tool.group(1))
            if t_num < 16:  # Ignore T255 unload sentinel
                cur_tool = t_num
            continue

        m_g01 = _G01_RE.match(code)
        if m_g01:
            args = m_g01.group(1)
            m_z = _Z_PARAM_RE.search(args)
            if m_z:
                try:
                    zv = float(m_z.group(1))
                    if math.isfinite(zv) and 0 <= zv <= 500:
                        cur_z = zv
                except ValueError as exc:
                    logger.debug("Ignoring invalid Z token: %s", exc)
            m_e = _E_PARAM_RE.search(args)
            if m_e:
                try:
                    ev = float(m_e.group(1))
                except ValueError:
                    continue
                if not math.isfinite(ev):
                    continue
                if abs_extrusion:
                    delta = ev - cur_e
                    cur_e = ev
                else:
                    delta = ev
                if math.isfinite(delta) and delta > 0 and delta < 500:  # ignore bogus spikes
                    raw_mm_total += delta
                    if cur_tool == source_tool_idx:
                        raw_mm_source += delta

    raw_source_g = _mm_to_grams(raw_mm_source, density_g_cm3)
    # Calibrate linear scale factor against slicer's authoritative `used_g` when present
    if slicer_total_g is not None and slicer_total_g > 0 and raw_source_g > 0.1:
        scale = slicer_total_g / raw_source_g
        total_source_g = slicer_total_g
    else:
        scale = 1.0
        total_source_g = raw_source_g

    for pt in layer_points:
        pt["cum_g"] = round(_mm_to_grams(pt["raw_mm_source"], density_g_cm3) * scale, 2)

    return {
        "total_layers": layer_num,
        "total_source_g": round(total_source_g, 2),
        "layer_points": layer_points,
        "scale": scale,
    }


def analyze_3mf_for_spool_finisher(
    content: bytes,
    filename: str,
    remaining_g: float,
    safety_margin_g: float = 6.0,
    source_tool_idx: int = 0,
    plate_index: int | None = None,
) -> dict[str, Any]:
    """Analyze a sliced `.gcode.3mf` and compute the exact cutover layer before the source spool runs dry."""
    try:
        rem_f = float(remaining_g if remaining_g is not None else 0.0)
        remaining_g = max(0.0, rem_f) if math.isfinite(rem_f) else 0.0
    except (TypeError, ValueError):
        remaining_g = 0.0
    try:
        margin_f = 6.0 if safety_margin_g is None else float(safety_margin_g)
        safety_margin_g = max(0.0, min(50.0, margin_f)) if math.isfinite(margin_f) else 6.0
    except (TypeError, ValueError):
        safety_margin_g = 6.0
    source_tool_idx = max(0, min(15, int(source_tool_idx or 0)))

    try:
        with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
            plate_member = _pick_plate_gcode_member(zf, plate_index=plate_index)
            if not plate_member:
                return {
                    "ok": False,
                    "status": "unsliced_3mf",
                    "error": "This .3mf file does not contain sliced G-code (Metadata/plate_*.gcode). Export a sliced .gcode.3mf from Bambu Studio first.",
                }

            resolved_plate_idx = plate_index
            if resolved_plate_idx is None:
                m_pl = re.search(r"plate_(\d+)\.gcode$", plate_member, re.IGNORECASE)
                if m_pl:
                    resolved_plate_idx = int(m_pl.group(1))
            slicer_g, src_mat, src_col = _extract_slicer_slot_grams(zf, source_tool_idx, plate_index=resolved_plate_idx)
            density = _density_for_material(src_mat)
            raw_gcode = _read_zip_member_capped(zf, plate_member, _MAX_GCODE_BYTES)
            if raw_gcode is None:
                return {
                    "ok": False,
                    "status": "file_too_large",
                    "error": f"Plate G-code '{plate_member}' exceeds maximum safe size limit.",
                }
            gcode_text = raw_gcode.decode("utf-8", errors="replace")
            lines = gcode_text.splitlines()
            scan = _scan_gcode_layers(lines, source_tool_idx, density, slicer_g)
    except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError, OSError):
        return {"ok": False, "status": "invalid_zip", "error": "Invalid, encrypted, or corrupted .3mf / ZIP archive."}

    total_source_g = float(scan["total_source_g"])
    total_layers = int(scan["total_layers"])
    layer_points = scan["layer_points"]

    if total_layers < 2 or total_source_g <= 0.05:
        return {
            "ok": False,
            "status": "no_layers_or_usage",
            "error": f"Could not detect layer boundaries or extrusion for tool T{source_tool_idx} in {plate_member}.",
        }

    target_cutover_g = round(max(0.0, remaining_g - safety_margin_g), 2)
    if total_source_g <= target_cutover_g:
        return {
            "ok": True,
            "status": "enough_filament",
            "filename": filename,
            "plate_member": plate_member,
            "source_material": src_mat,
            "source_color": src_col,
            "total_layers": total_layers,
            "total_source_g": total_source_g,
            "remaining_g": round(remaining_g, 2),
            "safety_margin_g": safety_margin_g,
            "target_cutover_g": target_cutover_g,
            "switch_needed": False,
            "switch_layer": None,
            "switch_pct": 100.0,
            "source_used_before_switch_g": total_source_g,
            "target_used_after_switch_g": 0.0,
            "source_leftover_g": round(remaining_g - total_source_g, 2),
        }

    if target_cutover_g < 1.0:
        pt0 = layer_points[0]
        return {
            "ok": True,
            "status": "insufficient_even_margin",
            "filename": filename,
            "plate_member": plate_member,
            "source_material": src_mat,
            "source_color": src_col,
            "total_layers": total_layers,
            "total_source_g": total_source_g,
            "remaining_g": round(remaining_g, 2),
            "safety_margin_g": safety_margin_g,
            "target_cutover_g": target_cutover_g,
            "switch_needed": True,
            "switch_layer": 1,
            "switch_line_idx": int(pt0["line_idx"]),
            "switch_z": round(float(pt0["z"]), 2),
            "switch_abs_e": bool(pt0["abs_e"]),
            "switch_cur_e": float(pt0.get("cur_e", 0.0)),
            "switch_cur_tool": int(pt0.get("cur_tool", source_tool_idx)),
            "switch_pct": 0.0,
            "source_used_before_switch_g": 0.0,
            "target_used_after_switch_g": total_source_g,
            "source_leftover_g": round(remaining_g, 2),
        }

    # Pick the last layer boundary where cumulative usage is <= target_cutover_g
    chosen = layer_points[0]
    for pt in layer_points:
        if pt["cum_g"] <= target_cutover_g:
            chosen = pt
        else:
            break

    # Ensure we switch at least at layer 2 when possible so layer 1 finishes cleanly on one filament
    if chosen["layer"] == 1 and len(layer_points) > 1 and layer_points[1]["cum_g"] <= remaining_g:
        chosen = layer_points[1]

    used_before = float(chosen["cum_g"])
    used_after = round(max(0.0, total_source_g - used_before), 2)
    switch_pct = round((chosen["layer"] / max(1, total_layers)) * 100.0, 1)

    return {
        "ok": True,
        "status": "switch_needed",
        "filename": filename,
        "plate_member": plate_member,
        "source_material": src_mat,
        "source_color": src_col,
        "total_layers": total_layers,
        "total_source_g": total_source_g,
        "remaining_g": round(remaining_g, 2),
        "safety_margin_g": safety_margin_g,
        "target_cutover_g": target_cutover_g,
        "switch_needed": True,
        "switch_layer": int(chosen["layer"]),
        "switch_line_idx": int(chosen["line_idx"]),
        "switch_z": round(float(chosen["z"]), 2),
        "switch_abs_e": bool(chosen["abs_e"]),
        "switch_cur_e": float(chosen.get("cur_e", 0.0)),
        "switch_cur_tool": int(chosen.get("cur_tool", source_tool_idx)),
        "switch_pct": switch_pct,
        "source_used_before_switch_g": used_before,
        "target_used_after_switch_g": used_after,
        "source_leftover_g": round(max(0.0, remaining_g - used_before), 2),
    }


def _build_bambu_ams_swap_block(
    target_tool_idx: int,
    source_tool_idx: int,
    switch_layer: int,
    target_nozzle_temp: int,
    flush_mm: float,
    restore_abs_e: bool,
    printer_model: str = "A1",
    restore_cur_e: float = 0.0,
    switch_z: float = 0.0,
) -> list[str]:
    """Generate a safe Bambu Lab AMS filament-change G-code block for mid-print cutover."""
    t_idx = max(0, min(15, int(target_tool_idx)))
    s_idx = max(0, min(15, int(source_tool_idx)))
    spec = get_printer_spec(printer_model)
    max_noz_c = int(spec.get("max_nozzle_c") or 300)
    bed_z = float(spec.get("bed_z") or 256.0)
    temp_c = max(170, min(max_noz_c, int(target_nozzle_temp or 220)))
    purge_mm = max(15.0, min(120.0, float(flush_mm or 45.0)))
    model_up = str(printer_model or "A1").upper()
    is_a1_mini = "MINI" in model_up or "A1M" in model_up
    is_h2 = "H2" in model_up
    if is_a1_mini:
        park_x, park_y = -13.5, 0.0
    elif "A1" in model_up:
        park_x, park_y = -2.0, 0.0
    elif is_h2:
        park_x, park_y = 175.0, 325.0
    else:
        park_x, park_y = 60.0, 260.0

    z_hop = 1.5
    if switch_z > 0.0 and bed_z > 0.0:
        z_hop = max(0.0, min(1.5, round(bed_z - float(switch_z), 2)))

    restore_e_lines = (
        [
            "M82 ; restore absolute extrusion",
            f"G92 E{float(restore_cur_e):.5f} ; restore cumulative absolute E before next layer",
        ]
        if restore_abs_e
        else [
            "G92 E0",
            "M83 ; restore relative extrusion",
        ]
    )

    z_hop_lines = (
        [
            "G91 ; relative positioning for safe Z-hop",
            f"G1 Z{z_hop:g} F1200",
            "G90 ; back to absolute positioning",
        ]
        if z_hop >= 0.2
        else ["G90 ; absolute positioning (near Z ceiling, skip Z-hop)"]
    )

    lines = [
        f";===== SpoolPilot Spool-Finisher AMS Swap: T{s_idx} -> T{t_idx} at layer {switch_layer} =====",
        "M400 ; finish prior moves before swap",
        "M83 ; relative extrusion during filament swap",
        "G1 E-1.8 F3600 ; retract to prevent ooze",
        *z_hop_lines,
        f"G1 X{park_x:g} Y{park_y:g} F12000 ; park near purge chute / wiper",
        f"M104 S{temp_c} ; set target filament nozzle temperature",
        f"M620 S{t_idx}A ; begin AMS filament change to slot {t_idx + 1}",
        f"T{t_idx} ; load target AMS slot {t_idx + 1}",
        f"M621 S{t_idx}A ; confirm AMS filament loaded",
        f"M109 S{temp_c} ; ensure target nozzle temperature before flush",
        "G92 E0",
        f"G1 E{purge_mm:.1f} F240 ; flush old color out of meltzone",
        "G1 E-0.8 F2400 ; release nozzle pressure after flush",
        "M400",
        *restore_e_lines,
        f";===== End SpoolPilot Spool-Finisher AMS Swap (now active: T{t_idx}) =====",
    ]
    return lines


def _update_slice_info_xml(
    xml_bytes: bytes,
    source_tool_idx: int,
    target_tool_idx: int,
    source_used_g: float,
    target_used_g: float,
    target_material: str,
    target_color_hex: str,
    plate_index: int | None = None,
    diameter_mm: float = 1.75,
) -> bytes:
    """Update Metadata/slice_info.config so the target plate's slots appear with their split gram usage."""
    try:
        text = xml_bytes.decode("utf-8", errors="ignore")
        root = ET.fromstring(text)
    except Exception:
        return xml_bytes

    src_id = str(int(source_tool_idx) + 1)
    tgt_id = str(int(target_tool_idx) + 1)
    clean_hex = str(target_color_hex or "#3B82F6").strip().upper()
    if not clean_hex.startswith("#"):
        clean_hex = "#" + clean_hex
    if len(clean_hex) == 9:
        clean_hex = clean_hex[:7]
    clean_mat = str(target_material or "PLA").strip() or "PLA"

    plates = root.findall(".//plate")
    target_plates = []
    if plate_index is not None:
        want_idx = str(int(plate_index))
        for plate in plates:
            idx_val = None
            for md in plate.findall("metadata"):
                if md.get("key") == "index":
                    idx_val = str(md.get("value") or "").strip()
                    break
            if idx_val == want_idx:
                target_plates.append(plate)
    if not target_plates and plates:
        target_plates = [plates[0]]

    for plate in target_plates:
        filaments = plate.findall("filament")
        src_el = None
        tgt_el = None
        for fil in filaments:
            fid = str(fil.get("id") or "")
            if fid == src_id:
                src_el = fil
            elif fid == tgt_id:
                tgt_el = fil
        if src_el is not None:
            src_el.set("used_g", f"{max(0.1, source_used_g):.2f}")
        if tgt_el is not None:
            prev_g = float(tgt_el.get("used_g") or 0.0)
            tgt_el.set("used_g", f"{max(0.1, prev_g + target_used_g):.2f}")
        else:
            new_fil = ET.SubElement(plate, "filament")
            new_fil.set("id", tgt_id)
            new_fil.set("tray_info_idx", "")
            new_fil.set("type", clean_mat)
            new_fil.set("color", clean_hex)
            used_m = grams_to_mm(max(0.1, float(target_used_g)), clean_mat, diameter_mm) / 1000.0
            new_fil.set("used_m", f"{used_m:.2f}")
            new_fil.set("used_g", f"{max(0.1, target_used_g):.2f}")

    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def build_3mf_spool_finisher(
    content: bytes,
    filename: str,
    target_tool_idx: int,
    remaining_g: float,
    safety_margin_g: float = 6.0,
    source_tool_idx: int = 0,
    target_color_hex: str = "#3B82F6",
    target_material: str = "PLA",
    target_nozzle_temp: int = 220,
    flush_mm: float = 45.0,
    printer_model: str = "A1",
    plate_index: int | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Build a modified `.gcode.3mf` that automatically switches from `source_tool_idx` to `target_tool_idx`."""
    source_tool_idx = max(0, min(15, int(source_tool_idx or 0)))
    target_tool_idx = max(0, min(15, int(target_tool_idx or 0)))
    if target_tool_idx == source_tool_idx:
        raise ValueError("Target AMS slot must be different from the depleting source AMS slot.")

    plan = analyze_3mf_for_spool_finisher(
        content=content,
        filename=filename,
        remaining_g=remaining_g,
        safety_margin_g=safety_margin_g,
        source_tool_idx=source_tool_idx,
        plate_index=plate_index,
    )
    if not plan.get("ok"):
        raise ValueError(plan.get("error") or "Failed to analyze 3MF file.")
    if not plan.get("switch_needed"):
        raise ValueError(
            f"Source spool already has enough filament ({plan['remaining_g']} g >= {plan['total_source_g']} g + {plan['safety_margin_g']} g margin)."
        )

    plate_member = str(plan["plate_member"])
    m_pidx = re.search(r"plate_(\d+)\.gcode$", plate_member, flags=re.IGNORECASE)
    resolved_plate_idx = int(m_pidx.group(1)) if m_pidx else (int(plate_index) if plate_index is not None else 1)
    switch_line_idx = int(plan["switch_line_idx"])
    switch_layer = int(plan["switch_layer"])
    restore_abs_e = bool(plan.get("switch_abs_e", False))
    restore_cur_e = float(plan.get("switch_cur_e", 0.0))
    switch_cur_tool = int(plan.get("switch_cur_tool", source_tool_idx))

    swap_block = (
        _build_bambu_ams_swap_block(
            target_tool_idx=target_tool_idx,
            source_tool_idx=source_tool_idx,
            switch_layer=switch_layer,
            target_nozzle_temp=target_nozzle_temp,
            flush_mm=flush_mm,
            restore_abs_e=restore_abs_e,
            printer_model=printer_model,
            restore_cur_e=restore_cur_e,
            switch_z=float(plan.get("switch_z") or 0.0),
        )
        if switch_cur_tool == source_tool_idx
        else [
            f";===== SpoolPilot Spool-Finisher: deferred remap T{source_tool_idx} -> T{target_tool_idx} from layer {switch_layer} (T{switch_cur_tool} currently active) ====="
        ]
    )

    out_buf = io.BytesIO()
    md5_member = plate_member + ".md5"
    with zipfile.ZipFile(io.BytesIO(content), "r") as zin:
        raw_plate = _read_zip_member_capped(zin, plate_member, _MAX_GCODE_BYTES)
        if raw_plate is None:
            raise ValueError(f"Plate G-code '{plate_member}' exceeds maximum safe size limit.")
        gcode_lines = raw_plate.decode("utf-8", errors="replace").splitlines()
        before = gcode_lines[:switch_line_idx]
        after_raw = gcode_lines[switch_line_idx:]

        # Remap any subsequent calls back to the depleted source tool after switch_layer
        after_remapped: list[str] = []
        for ln in after_raw:
            code_part = ln.split(";", 1)[0].strip()
            m_t = _TOOL_RE.match(code_part)
            if m_t and int(m_t.group(1)) == source_tool_idx:
                after_remapped.append(f"T{target_tool_idx} ; remapped from empty T{source_tool_idx} by SpoolPilot")
                continue
            m_620 = _M620_S_RE.match(ln)
            if m_620 and int(m_620.group(2)) == source_tool_idx:
                after_remapped.append(f"{m_620.group(1)}{target_tool_idx}{m_620.group(3)}{m_620.group(4)}")
                continue
            m_621 = _M621_S_RE.match(ln)
            if m_621 and int(m_621.group(2)) == source_tool_idx:
                after_remapped.append(f"{m_621.group(1)}{target_tool_idx}{m_621.group(3)}{m_621.group(4)}")
                continue
            after_remapped.append(ln)

        new_gcode_bytes = ("\n".join(before + swap_block + after_remapped) + "\n").encode("utf-8")
        new_md5_hex = hashlib.md5(new_gcode_bytes).hexdigest().upper().encode("ascii")

        with zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            has_md5_entry = False
            for item in zin.infolist():
                if item.filename == plate_member:
                    zout.writestr(item, new_gcode_bytes)
                elif item.filename.lower() == md5_member.lower():
                    zout.writestr(item, new_md5_hex)
                    has_md5_entry = True
                elif item.filename == "Metadata/slice_info.config":
                    raw_slice = _read_zip_member_capped(zin, item.filename, _MAX_SLICE_XML_BYTES)
                    if raw_slice is None:
                        raise ValueError("Metadata/slice_info.config exceeds maximum safe size limit.")
                    updated_xml = _update_slice_info_xml(
                        raw_slice,
                        source_tool_idx=source_tool_idx,
                        target_tool_idx=target_tool_idx,
                        source_used_g=float(plan["source_used_before_switch_g"]),
                        target_used_g=float(plan["target_used_after_switch_g"]),
                        target_material=target_material,
                        target_color_hex=target_color_hex,
                        plate_index=resolved_plate_idx,
                    )
                    zout.writestr(item, updated_xml)
                else:
                    member_bytes = _read_zip_member_capped(zin, item.filename, _MAX_ARCHIVE_MEMBER_BYTES)
                    if member_bytes is None:
                        raise ValueError(f"Archive entry '{item.filename}' exceeds maximum safe size limit.")
                    zout.writestr(item, member_bytes)
            if not has_md5_entry:
                zout.writestr(md5_member, new_md5_hex)

    plan["target_tool_idx"] = target_tool_idx
    plan["target_slot_label"] = f"A{target_tool_idx + 1}" if target_tool_idx < 4 else f"T{target_tool_idx + 1}"
    plan["source_slot_label"] = f"A{source_tool_idx + 1}" if source_tool_idx < 4 else f"T{source_tool_idx + 1}"
    plan["target_material"] = target_material
    plan["target_color_hex"] = target_color_hex
    plan["new_gcode_md5"] = new_md5_hex.decode("ascii")
    return out_buf.getvalue(), plan


# ---------------------------------------------------------------------------
# Virtual RFID Helpers — Map SpoolPilot inventory to exact Bambu MQTT profiles
# ---------------------------------------------------------------------------

_BAMBU_OFFICIAL_TRAY_IDX: list[tuple[str, str, str]] = [
    # (material_prefix, subtype_keyword, tray_info_idx)
    ("PLA", "MATTE", "GFA01"),
    ("PLA", "SILK", "GFA05"),
    ("PLA", "METAL", "GFA02"),
    ("PLA", "SPARKLE", "GFA08"),
    ("PLA", "GALAXY", "GFA15"),
    ("PLA", "MARBLE", "GFA07"),
    ("PLA", "GLOW", "GFA12"),
    ("PLA", "AERO", "GFA11"),
    ("PLA", "CF", "GFA50"),
    ("PLA", "TOUGH", "GFA09"),
    ("PLA", "BASIC", "GFA00"),
    ("PLA", "", "GFA00"),
    ("PETG", "HF", "GFG02"),
    ("PETG", "TRANSLUCENT", "GFG01"),
    ("PETG", "CF", "GFG50"),
    ("PETG", "", "GFG00"),
    ("ABS", "GF", "GFB50"),
    ("ABS", "", "GFB00"),
    ("ASA", "AERO", "GFB02"),
    ("ASA", "", "GFB01"),
    ("TPU", "AMS", "GFU02"),
    ("TPU", "HF", "GFU01"),
    ("TPU", "", "GFU01"),
    ("PAHT", "", "GFN04"),
    ("PA6", "GF", "GFN08"),
    ("PA6", "CF", "GFN05"),
    ("PA", "CF", "GFN03"),
    ("PC", "", "GFC00"),
    ("PVA", "", "GFS04"),
    ("SUPPORT", "PETG", "GFS03"),
    ("SUPPORT", "", "GFS02"),
]

_GENERIC_TRAY_IDX: dict[str, str] = {
    "PLA-CF": "GFL98",
    "PLA SILK": "GFL96",
    "PLA": "GFL99",
    "PETG-CF": "GFG98",
    "PETG": "GFG99",
    "ABS": "GFB99",
    "ASA": "GFB98",
    "TPU": "GFU99",
    "TPE": "GFU99",
    "PA-CF": "GFN98",
    "PA6-CF": "GFN98",
    "PA": "GFN99",
    "PC": "GFC99",
    "PVA": "GFS99",
    "HIPS": "GFS98",
    "SUPPORT": "GFS99",
}

_MATERIAL_TEMP_DEFAULTS: dict[str, tuple[int, int]] = {
    "PLA": (190, 230),
    "PETG": (220, 260),
    "ABS": (240, 270),
    "ASA": (240, 275),
    "TPU": (210, 240),
    "PA": (260, 290),
    "PC": (260, 290),
    "PVA": (190, 220),
    "HIPS": (220, 250),
    "SUPPORT": (190, 230),
}


def normalize_bambu_tray_type(material: str, subtype: str = "") -> str:
    """Normalize SpoolPilot material strings into Bambu firmware-recognized `tray_type` tokens."""
    mat = str(material or "PLA").upper().strip()
    sub = str(subtype or "").upper().strip()
    combo = f"{mat} {sub}".strip()
    if "PLA-CF" in combo or ("PLA" in mat and "CF" in sub):
        return "PLA-CF"
    if "PETG-CF" in combo or ("PETG" in mat and "CF" in sub):
        return "PETG-CF"
    if "PA6-CF" in combo or "PA-CF" in combo or ("PA" in mat and "CF" in sub):
        return "PA-CF"
    if "PAHT" in combo:
        return "PA-CF"
    if "PETG" in mat:
        return "PETG"
    if "PLA" in mat:
        return "PLA"
    if "ASA" in mat:
        return "ASA"
    if "ABS" in mat:
        return "ABS"
    if "TPU" in mat or "TPE" in mat:
        return "TPU"
    if "PVA" in mat:
        return "PVA"
    if "HIPS" in mat:
        return "HIPS"
    if "PC" == mat or mat.startswith("PC-") or mat.startswith("PC "):
        return "PC"
    if "PA" == mat or mat.startswith("PA6") or mat.startswith("PA12") or "NYLON" in mat:
        return "PA"
    if "SUPPORT" in mat:
        return "PLA"
    return (mat.split()[0] if mat else "PLA")[:16]


def resolve_bambu_tray_info_idx(
    brand: str = "",
    material: str = "PLA",
    subtype: str = "",
    existing_idx: str = "",
) -> str:
    """Resolve the best Bambu `tray_info_idx` (e.g. GFA00 / GFL99 / GFG99) for Virtual RFID MQTT writes."""
    ex = str(existing_idx or "").strip().upper()
    if re.fullmatch(r"GF[A-Z0-9]{3,6}", ex):
        return ex
    br = str(brand or "").lower().strip()
    mat = str(material or "PLA").upper().strip()
    sub = str(subtype or "").upper().strip()
    combo = f"{mat} {sub}".strip()

    if "bambu" in br:
        for m_pref, s_kw, idx in _BAMBU_OFFICIAL_TRAY_IDX:
            if mat.startswith(m_pref) and (not s_kw or s_kw in combo):
                return idx

    if "PLA" in mat and "CF" in combo:
        return _GENERIC_TRAY_IDX["PLA-CF"]
    if "PLA" in mat and "SILK" in combo:
        return _GENERIC_TRAY_IDX["PLA SILK"]
    if "PETG" in mat and "CF" in combo:
        return _GENERIC_TRAY_IDX["PETG-CF"]
    if "PA" in mat and "CF" in combo:
        return _GENERIC_TRAY_IDX["PA-CF"]

    norm = normalize_bambu_tray_type(mat, sub)
    if norm in _GENERIC_TRAY_IDX:
        return _GENERIC_TRAY_IDX[norm]
    for k, v in _GENERIC_TRAY_IDX.items():
        if norm.startswith(k):
            return v
    return "GFL99"


def default_nozzle_temps_for_material(
    material: str,
    t_min: int | None = None,
    t_max: int | None = None,
    t_opt: int | None = None,
) -> tuple[int, int]:
    """Return validated `(nozzle_temp_min, nozzle_temp_max)` for Bambu `ams_filament_setting`."""
    norm = normalize_bambu_tray_type(material)
    base_min, base_max = (190, 230)
    for k, pair in _MATERIAL_TEMP_DEFAULTS.items():
        if norm.startswith(k):
            base_min, base_max = pair
            break

    lo = int(t_min) if t_min and int(t_min) >= 160 else None
    hi = int(t_max) if t_max and int(t_max) >= 170 else None
    opt = int(t_opt) if t_opt and int(t_opt) >= 165 else None

    if lo is None and hi is None and opt is not None:
        lo = max(160, opt - 15)
        hi = min(340, opt + 15)
    elif lo is None:
        lo = base_min
    if hi is None:
        hi = max(lo + 10, base_max)
    lo = max(160, min(320, lo))
    hi = max(lo, min(340, hi))
    return lo, hi


def parse_ams_tool_index(val: Any, default: int = 0) -> int:
    """Parse either an integer tool index (`0`..`15`) or `ams_id:slot_id` (`0:1` -> `1`, `1:2` -> `6`)."""
    if val is None:
        return max(0, min(15, int(default)))
    s = str(val).strip()
    if not s:
        return max(0, min(15, int(default)))
    if ":" in s:
        parts = s.split(":", 1)
        try:
            ams_id = int(parts[0].strip())
            slot_id = int(parts[1].strip())
            if ams_id >= 0 and slot_id >= 0:
                return max(0, min(15, ams_id * 4 + slot_id))
        except (ValueError, TypeError) as exc:
            logger.debug("Invalid parse_ams_tool_index colon value %r: %s", s, exc)
    try:
        return max(0, min(15, int(float(s))))
    except (ValueError, TypeError):
        return max(0, min(15, int(default)))


def inspect_sliced_3mf_quick(path: Path) -> dict[str, Any] | None:
    """Fast header-only inspection verifying that `path` is a sliced `.gcode.3mf` with plate G-code.

    Reads only the ZIP directory and small `Metadata/slice_info.config` XML (never decompresses G-code).
    Returns `None` for unsliced geometry `.3mf` files, invalid ZIPs, or oversized (>250 MB) files.
    """
    try:
        st = path.stat()
    except OSError:
        return None
    if st.st_size < 64 or st.st_size > 250 * 1024 * 1024:
        return None
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            gcode_members = sorted(n for n in names if n.lower().endswith(".gcode"))
            if not gcode_members:
                return None
            plate_member = _pick_plate_gcode_member(zf)
            if not plate_member:
                return None
            slots: list[dict[str, Any]] = []
            total_g = 0.0
            if "Metadata/slice_info.config" in names:
                try:
                    raw_xml = _read_zip_member_capped(zf, "Metadata/slice_info.config", 2 * 1024 * 1024)
                    if raw_xml:
                        root = ET.fromstring(raw_xml.decode("utf-8", errors="ignore"))
                        plates = root.findall(".//plate")
                        target_plate = plates[0] if plates else None
                        m_pl = re.search(r"plate_(\d+)\.gcode$", plate_member, re.IGNORECASE)
                        if m_pl and plates:
                            want_idx = m_pl.group(1)
                            for pl_el in plates:
                                for md in pl_el.findall("metadata"):
                                    if md.get("key") == "index" and str(md.get("value") or "").strip() == want_idx:
                                        target_plate = pl_el
                                        break
                        if target_plate is not None:
                            for fil in target_plate.findall("filament"):
                                try:
                                    fid = int(fil.get("id") or 0)
                                except (ValueError, TypeError):
                                    continue
                                try:
                                    ug = float(fil.get("used_g") or 0.0)
                                except (ValueError, TypeError):
                                    ug = 0.0
                                if ug > 0:
                                    total_g += ug
                                slots.append({
                                    "id": fid,
                                    "tool_idx": max(0, fid - 1),
                                    "type": str(fil.get("type") or "PLA"),
                                    "color": str(fil.get("color") or "#888888"),
                                    "used_g": round(ug, 2),
                                })
                except Exception as exc:
                    logger.debug("inspect_sliced_3mf_quick slice_info parse skipped: %s", exc)
            return {
                "plate_member": plate_member,
                "plate_count": len(gcode_members),
                "total_grams": round(total_g, 2),
                "slots": slots,
                "size_bytes": int(st.st_size),
                "mtime": float(st.st_mtime),
            }
    except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError, OSError):
        return None


