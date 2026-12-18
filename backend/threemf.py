"""Parser for Bambu Lab .3mf / .gcode.3mf sliced files."""

from __future__ import annotations

import html
import json
import logging
import math
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

logger = logging.getLogger(__name__)


@dataclass
class FilamentSlotEstimate:
    slot_id: int  # 1-based slicer filament slot
    used_g: float
    used_m: float = 0.0
    filament_type: str = ""
    color_hex: str = ""  # #RRGGBB
    flow_ratio: float | None = None
    pa_k: float | None = None


@dataclass
class Parsed3MF:
    title: str | None = None
    plate_index: int | None = None
    estimated_time_sec: int | None = None
    total_grams: float = 0.0
    purge_grams: float = 0.0
    total_layers: int | None = None
    slots: list[FilamentSlotEstimate] = field(default_factory=list)
    layer_mm_by_slot: dict[int, dict[int, float]] = field(default_factory=dict)
    slot_density: dict[int, float] = field(default_factory=dict)
    slot_flow_ratio: dict[int, float] = field(default_factory=dict)
    slot_pa_k: dict[int, float] = field(default_factory=dict)
    thumbnail_bytes: bytes | None = None
    nozzle_mm: float | None = None


def _norm_hex(color: str | None) -> str:
    if not color:
        return ""
    c = color.strip().lstrip("#").upper()
    if len(c) >= 6:
        return f"#{c[:6]}"
    return ""


def _read_plate_idx(plate_el: ET.Element) -> int | None:
    for meta in plate_el.findall("metadata"):
        if meta.get("key") == "index":
            try:
                return int(meta.get("value") or "")
            except ValueError:
                return None
    return None


def _slice_plate(plates: list[ET.Element], index: int | None) -> ET.Element | None:
    """Only one unambiguous slice can contribute to the current job."""
    if len(plates) == 1:
        actual = _read_plate_idx(plates[0])
        return plates[0] if index is None or actual is None or actual == index else None
    if index is None:
        return None
    matches = [plate for plate in plates if _read_plate_idx(plate) == index]
    return matches[0] if len(matches) == 1 else None


def _read_zip_member_capped(zf: zipfile.ZipFile, name: str, max_bytes: int) -> bytes | None:
    """Stream-reads a zip member up to `max_bytes`, ignoring spoofable central-directory sizes."""
    try:
        chunks: list[bytes] = []
        total = 0
        with zf.open(name) as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    return None
                chunks.append(chunk)
        return b"".join(chunks)
    except Exception:
        return None


def parse_3mf_file(file_path: Path, wanted_plate: int | None = None) -> Parsed3MF:
    out = Parsed3MF()
    if not file_path.is_file():
        return out

    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            names = set(zf.namelist())
            gcode_candidates = [n for n in names if n.lower().endswith(".gcode")]
            effective_wanted_plate = wanted_plate
            if effective_wanted_plate is None and len(gcode_candidates) == 1:
                m_single = re.search(r"plate_(\d+)\.gcode$", gcode_candidates[0], re.IGNORECASE)
                if m_single:
                    effective_wanted_plate = int(m_single.group(1))

            out.plate_index = effective_wanted_plate
            # 1. Parse Metadata/slice_info.config
            if "Metadata/slice_info.config" in names:
                raw_slice = _read_zip_member_capped(zf, "Metadata/slice_info.config", 16 * 1024 * 1024)
            else:
                raw_slice = None
            if raw_slice is not None:
                xml_text = raw_slice.decode("utf-8", errors="ignore")
                try:
                    root = ET.fromstring(xml_text)
                except ET.ParseError as exc:
                    logger.warning("Malformed Metadata/slice_info.config in %s: %s", file_path, exc)
                    root = None
                plates = root.findall(".//plate") if root is not None else []
                selected = _slice_plate(plates, effective_wanted_plate)
                if effective_wanted_plate is None and len(gcode_candidates) > 1:
                    selected = None
                if selected is not None:
                    out.plate_index = _read_plate_idx(selected) or effective_wanted_plate or 1

                total_sec = 0
                has_sec = False
                total_purge_g = 0.0
                slot_totals: dict[int, FilamentSlotEstimate] = {}

                if selected is not None:
                    plate = selected
                    plate_flush_g = 0.0
                    plate_wipe_g = 0.0
                    for meta in plate.findall("metadata"):
                        k = (meta.get("key") or "").strip().lower()
                        v = (meta.get("value") or "").strip()
                        if k == "prediction" and v:
                            try:
                                pv = float(v)
                                if math.isfinite(pv) and pv >= 0:
                                    total_sec += int(pv)
                                    has_sec = True
                            except (ValueError, OverflowError):
                                pass
                        elif k in ("flush_weight", "flushed_weight", "purge_weight", "purge_grams") and v:
                            try:
                                fv = float(v)
                                if math.isfinite(fv) and fv > 0:
                                    plate_flush_g = max(plate_flush_g, fv)
                            except ValueError:
                                pass
                        elif k in ("wipe_tower_weight", "prime_tower_weight") and v:
                            try:
                                wv = float(v)
                                if math.isfinite(wv) and wv > 0:
                                    plate_wipe_g = max(plate_wipe_g, wv)
                            except ValueError:
                                pass
                    fil_flush_sum = 0.0
                    for fil in plate.findall("filament"):
                        try:
                            sid = int(fil.get("id") or "0")
                            used_g = float(fil.get("used_g") or "0")
                            used_m = float(fil.get("used_m") or "0")
                        except ValueError:
                            continue
                        if not math.isfinite(used_g) or used_g < 0:
                            used_g = 0.0
                        if not math.isfinite(used_m) or used_m < 0:
                            used_m = 0.0
                        if sid <= 0 or used_g <= 0:
                            continue
                        for fk in ("flush_g", "purge_g", "flushed_g"):
                            raw_fg = fil.get(fk)
                            if raw_fg:
                                try:
                                    fg = float(raw_fg)
                                    if math.isfinite(fg) and fg > 0:
                                        fil_flush_sum += fg
                                        break
                                except ValueError:
                                    pass
                        ftype = (fil.get("type") or "").strip()
                        fcol = _norm_hex(fil.get("color"))
                        if sid in slot_totals:
                            slot_totals[sid].used_g = round(slot_totals[sid].used_g + used_g, 2)
                            slot_totals[sid].used_m = round(slot_totals[sid].used_m + used_m, 2)
                        else:
                            slot_totals[sid] = FilamentSlotEstimate(
                                slot_id=sid,
                                used_g=round(used_g, 2),
                                used_m=round(used_m, 2),
                                filament_type=ftype,
                                color_hex=fcol,
                            )
                    total_purge_g += max(plate_flush_g, fil_flush_sum) + plate_wipe_g

                if has_sec:
                    out.estimated_time_sec = total_sec
                out.slots = [slot_totals[k] for k in sorted(slot_totals)]
                total_g = sum(s.used_g for s in out.slots if math.isfinite(s.used_g) and s.used_g > 0)
                out.total_grams = round(total_g, 2) if math.isfinite(total_g) and total_g > 0 else 0.0
                if math.isfinite(total_purge_g) and total_purge_g > 0:
                    clamped_purge = min(total_purge_g, out.total_grams) if out.total_grams > 0 else total_purge_g
                    out.purge_grams = round(clamped_purge, 2) if math.isfinite(clamped_purge) else 0.0

            project_types = []
            # 2. Extract density, flow_ratio & pressure_advance per slot from project_settings.config
            if "Metadata/project_settings.config" in names:
                try:
                    raw_proj = _read_zip_member_capped(zf, "Metadata/project_settings.config", 16 * 1024 * 1024)
                    proj = json.loads(raw_proj.decode("utf-8", errors="ignore")) if raw_proj else {}
                    if isinstance(proj.get("filament_type"),list):
                        project_types = [v.strip() if isinstance(v,str) else "" for v in proj["filament_type"]]
                    nozzle = proj.get("nozzle_diameter")
                    if isinstance(nozzle, list):
                        nozzle = nozzle[0] if nozzle else None
                    if re.fullmatch(r"0[.,]\d+", str(nozzle)):
                        out.nozzle_mm = float(str(nozzle).replace(",", "."))
                    densities = proj.get("filament_density") or []
                    if isinstance(densities, list):
                        for idx, d in enumerate(densities):
                            try:
                                dv = float(d)
                                if math.isfinite(dv) and dv > 0:
                                    out.slot_density[idx + 1] = dv
                            except (ValueError, TypeError):
                                pass
                    flow_list = proj.get("filament_flow_ratio") or []
                    if isinstance(flow_list, list):
                        for idx, fr in enumerate(flow_list):
                            try:
                                fv = float(fr)
                                if math.isfinite(fv) and 0.50 <= fv <= 1.50:
                                    out.slot_flow_ratio[idx + 1] = round(fv, 4)
                            except (ValueError, TypeError):
                                pass
                    pa_list = proj.get("pressure_advance") or []
                    if isinstance(pa_list, list):
                        for idx, pk in enumerate(pa_list):
                            try:
                                kv = float(pk)
                                if math.isfinite(kv) and 0.0 <= kv <= 2.0:
                                    out.slot_pa_k[idx + 1] = round(kv, 4)
                            except (ValueError, TypeError):
                                pass
                except Exception:
                    pass

            # 3. Parse title from 3D/3dmodel.model (streaming only metadata, skipping mesh)
            if "3D/3dmodel.model" in names:
                try:
                    with zf.open("3D/3dmodel.model") as fh:
                        head_b = fh.read(32768)
                        head = head_b.decode("utf-8", errors="ignore")
                        tail = ""
                        if len(head_b) == 32768:
                            # Stream-read safely up to 30 MB to capture trailing Title metadata without zip-bomb risk
                            tail_buf = head_b
                            total_model_b = len(head_b)
                            while total_model_b < 30 * 1024 * 1024:
                                chunk = fh.read(65536)
                                if not chunk:
                                    break
                                total_model_b += len(chunk)
                                tail_buf = (tail_buf + chunk)[-32768:]
                            tail = tail_buf.decode("utf-8", errors="ignore")
                        blob = head + "\n" + tail
                        for m_name, m_val in re.findall(r'<metadata\s+name="([^"]+)"[^>]*>([^<]*)</metadata>', blob):
                            if m_name == "Title" and m_val.strip():
                                decoded = m_val.strip()
                                prev = None
                                while prev != decoded:
                                    prev = decoded
                                    decoded = html.unescape(decoded)
                                out.title = decoded
                                break
                except Exception:
                    pass

            # 4. Parse G-code header (total layers & fallback grams) + per-layer extrusion
            gcode_entry = _plate_gcode(gcode_candidates, out.plate_index)
            if gcode_entry:
                try:
                    with zf.open(gcode_entry) as gf:
                        head_raw = gf.read(65536)
                        tail_buf = head_raw
                        total_gc_b = len(head_raw)
                        if (not out.slot_flow_ratio or not out.slot_pa_k) and len(head_raw) == 65536:
                            while total_gc_b < 96 * 1024 * 1024:
                                chunk = gf.read(65536)
                                if not chunk:
                                    break
                                total_gc_b += len(chunk)
                                tail_buf = (tail_buf + chunk)[-65536:]
                        header_bytes = head_raw.decode("utf-8", errors="ignore")
                        tail_text = tail_buf.decode("utf-8", errors="ignore") if tail_buf is not head_raw else header_bytes
                    cfg_blob = header_bytes + ("\n" + tail_text if tail_text is not header_bytes else "")
                    if not out.slot_flow_ratio:
                        m_fr = re.search(r";\s*filament_flow_ratio\s*=\s*([^\r\n]+)", cfg_blob, re.IGNORECASE)
                        if m_fr:
                            for idx_f, tok in enumerate(re.split(r"[,;\s]+", m_fr.group(1).strip())):
                                try:
                                    fv = float(tok.strip().strip('"'))
                                    if math.isfinite(fv) and 0.50 <= fv <= 1.50:
                                        out.slot_flow_ratio[idx_f + 1] = round(fv, 4)
                                except ValueError:
                                    pass
                    if not out.slot_pa_k:
                        m_pa = re.search(r";\s*pressure_advance\s*=\s*([^\r\n]+)", cfg_blob, re.IGNORECASE)
                        if m_pa:
                            for idx_p, tok in enumerate(re.split(r"[,;\s]+", m_pa.group(1).strip())):
                                try:
                                    kv = float(tok.strip().strip('"'))
                                    if math.isfinite(kv) and 0.0 <= kv <= 2.0:
                                        out.slot_pa_k[idx_p + 1] = round(kv, 4)
                                except ValueError:
                                    pass
                    nozzle = re.search(r"^;\s*nozzle_diameter\s*[:=]\s*(0[.,]\d+)", cfg_blob, re.I | re.M)
                    if nozzle:
                        out.nozzle_mm = float(nozzle[1].replace(",", "."))
                    m_layers = re.search(r";\s*total\s+layer\s+number[:=\s]+(\d+)", header_bytes, re.IGNORECASE)
                    if m_layers:
                        out.total_layers = int(m_layers.group(1))
                    # The total does not identify tools. Preserve zero positions in per-tool data.
                    types = re.search(r"^\s*;\s*filament_type\s*[:=]\s*([^\r\n]+)", cfg_blob, re.I | re.M)
                    if types:
                        project_types = [v.strip().strip('"').strip() for v in re.split("[;,]",types[1])]
                    if out.total_grams <= 0:
                        m_wt = re.search(r";\s*filament\s+used\s*\[g\]\s*[:=]\s*([^\r\n]+)", header_bytes, re.I)
                        if not m_wt:
                            m_wt = re.search(r";\s*total\s+filament\s+weight\s*\[g\]\s*[:=]\s*([^\r\n]+)", header_bytes, re.I)
                        if m_wt:
                            raw_toks = [t.strip() for t in re.split(r"[,;\s]+", m_wt.group(1).strip()) if t.strip()]
                            parsed_slots: list[FilamentSlotEstimate] = []
                            for idx_tok, tok in enumerate(raw_toks):
                                try:
                                    wt_v = float(tok)
                                except ValueError:
                                    continue
                                if math.isfinite(wt_v) and wt_v > 0:
                                    parsed_slots.append(FilamentSlotEstimate(slot_id=idx_tok + 1, used_g=round(wt_v, 2)))
                            if parsed_slots:
                                out.total_grams = round(sum(s.used_g for s in parsed_slots), 2)
                                if not out.slots:
                                    out.slots = parsed_slots
                    if out.purge_grams <= 0:
                        g_flush = 0.0
                        g_wipe = 0.0
                        m_fl = re.search(
                            r";\s*(?:total\s+)?(?:flushed|flush|purged|purge)\s*(?:filament\s*)?(?:weight\s*)?(?:\[g\]\s*)?[:=]\s*([\d., \t]+)",
                            header_bytes,
                            re.IGNORECASE,
                        )
                        if m_fl:
                            for tok in re.findall(r"\d+(?:\.\d+)?", m_fl.group(1)):
                                fv = float(tok)
                                if math.isfinite(fv) and fv > 0:
                                    g_flush += fv
                        m_wp = re.search(
                            r";\s*(?:wipe|prime)\s*tower\s*(?:filament\s*)?(?:weight\s*)?(?:\[g\]\s*)?[:=]\s*([\d., \t]+)",
                            header_bytes,
                            re.IGNORECASE,
                        )
                        if m_wp:
                            for tok in re.findall(r"\d+(?:\.\d+)?", m_wp.group(1)):
                                wv = float(tok)
                                if math.isfinite(wv) and wv > 0:
                                    g_wipe += wv
                        g_purge = g_flush + g_wipe
                        if g_purge > 0:
                            out.purge_grams = round(min(g_purge, out.total_grams) if out.total_grams > 0 else g_purge, 2)
                except Exception:
                    pass

            for sl_obj in out.slots:
                if not sl_obj.filament_type and 1 <= sl_obj.slot_id <= len(project_types):
                    sl_obj.filament_type = project_types[sl_obj.slot_id-1][:64]
                if sl_obj.slot_id in out.slot_flow_ratio:
                    sl_obj.flow_ratio = out.slot_flow_ratio[sl_obj.slot_id]
                if sl_obj.slot_id in out.slot_pa_k:
                    sl_obj.pa_k = out.slot_pa_k[sl_obj.slot_id]

            # 5. Extract best thumbnail PNG
            thumb_candidates = [
                *([f"Metadata/plate_{out.plate_index}.png"] if out.plate_index else []),
                "Metadata/thumbnail.png",
                "Metadata/model_thumbnail.png",
                "Auxiliaries/.thumbnails/thumbnail_middle.png",
                "Auxiliaries/.thumbnails/thumbnail_3mf.png",
            ]
            for tc in thumb_candidates:
                if tc in names:
                    t_bytes = _read_zip_member_capped(zf, tc, 16 * 1024 * 1024)
                    if t_bytes:
                        out.thumbnail_bytes = t_bytes
                        break

    except Exception as exc:
        logger.warning("Failed to parse 3MF %s: %s", file_path, exc)

    return out


def _plate_gcode(names: list[str], index: int | None) -> str | None:
    """Avoid using another plate's extrusion or colour timeline as a fallback."""
    entries = [n for n in names if n.lower().endswith(".gcode")]
    if not entries or (index is None and len(entries) > 1):
        return None
    expected = f"plate_{index or 1}.gcode"
    if f"Metadata/{expected}" in entries:
        return f"Metadata/{expected}"
    for entry in entries:
        if entry.rsplit("/", 1)[-1].lower() == expected:
            return entry
    if index and (len(entries) > 1 or re.search(r"(?:^|/)plate_\d+\.gcode$", entries[0], re.I)):
        return None
    return sorted(entries)[0]


def compute_partial_slot_grams(
    file_path: Path,
    parsed: Parsed3MF,
    stopped_layer: int,
    progress_pct: float,
) -> dict[int, float]:
    """Compute per-slot grams for an aborted/failed print using G-code layers or progress."""
    scale = max(0.0, min((progress_pct or 0.0) / 100.0, 1.0))
    if stopped_layer > 0 and parsed.total_layers and parsed.total_layers > 0:
        layer_ratio = max(0.0, min(stopped_layer / parsed.total_layers, 1.0))
        if scale <= 0:
            scale = layer_ratio

    # Try exact G-code extrusion summing up to stopped_layer if file exists and stopped_layer > 0
    if file_path.is_file() and stopped_layer > 0:
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                entry = _plate_gcode(zf.namelist(), parsed.plate_index)
                if entry:
                    current_layer = 0
                    current_tool = 0  # 0-based
                    rel_e = True
                    last_e = 0.0
                    retract_debt = 0.0
                    in_flush = False
                    in_change = False
                    mm_by_tool: dict[int, float] = {}
                    total_mm_by_tool: dict[int, float] = {}
                    layer_re = re.compile(r"^;\s*LAYER_CHANGE|;\s*layer\s+num/total_layer_(?:num|count):\s*(\d+)")
                    with zf.open(entry) as fh:
                        for raw_line in iter_zip_lines_bounded(fh):
                            line = raw_line.decode("ascii", errors="ignore").strip()
                            if not line:
                                continue
                            if line.startswith(";"):
                                comment = line[1:].lstrip()
                                if "layer num/total_layer_" in line:
                                    m = layer_re.search(line)
                                    if m and m.group(1):
                                        current_layer = int(m.group(1))
                                elif comment.startswith(("LAYER_CHANGE", "CHANGE_LAYER")):
                                    # Bambu Studio / Orca / PrusaSlicer emit "; CHANGE_LAYER" or ";LAYER_CHANGE". Without
                                    # it the layer stayed 0, every line counted as "before the stop" and every failed or
                                    # cancelled print was charged its FULL estimate.
                                    current_layer += 1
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
                                continue
                            code = line.split(";", 1)[0].strip()
                            if not code:
                                continue
                            if code.startswith("M73 ") or code.startswith("M73\t"):
                                m_l73 = re.match(r"^M73\s+(?:.*\s)?L(\d+)", code)
                                if m_l73:
                                    current_layer = int(m_l73.group(1))
                                continue
                            if code == "M83":
                                rel_e = True
                            elif code == "M82":
                                rel_e = False
                            elif code.startswith("G92"):
                                if "E" in code:
                                    try:
                                        val = float(code.split("E", 1)[1].split()[0])
                                        if math.isfinite(val):
                                            last_e = val
                                    except (ValueError, IndexError):
                                        last_e = 0.0
                            elif code.startswith("T") and len(code) <= 5 and code[1:].isdigit():
                                t_idx = int(code[1:])
                                # Bambu firmware uses T254 (external spool), T255 (unload), and T1000/T1100 (cutter/nozzle)
                                # as pseudo-tools; real AMS/toolhead slots are < 64.
                                if t_idx < 64:
                                    current_tool = t_idx
                                    retract_debt = 0.0
                            elif code.startswith(("G0 ", "G1 ", "G2 ", "G3 ")) and "E" in code:
                                for tok in code.split()[1:]:
                                    if tok.startswith("E"):
                                        try:
                                            ev = float(tok[1:])
                                            if not math.isfinite(ev):
                                                continue
                                            delta = ev if rel_e else (ev - last_e)
                                            if not math.isfinite(delta):
                                                continue
                                            if not rel_e:
                                                last_e = ev
                                            if delta < 0:
                                                if not (in_flush or in_change):
                                                    retract_debt = min(retract_debt + (-delta), 15.0)
                                            elif delta > 0:
                                                net = delta
                                                if retract_debt > 0.0 and not (in_flush or in_change):
                                                    paid = min(retract_debt, net)
                                                    retract_debt -= paid
                                                    net -= paid
                                                if net > 0:
                                                    total_mm_by_tool[current_tool] = total_mm_by_tool.get(current_tool, 0.0) + net
                                                    if current_layer <= stopped_layer:
                                                        mm_by_tool[current_tool] = mm_by_tool.get(current_tool, 0.0) + net
                                        except ValueError:
                                            pass
                                        break
                    # With no usable layer labels, all extrusion was attributed to
                    # layer zero. Fall back to the reported progress in that case.
                    if current_layer > 0 and total_mm_by_tool:
                        result: dict[int, float] = {}
                        only_tool0 = list(total_mm_by_tool.keys()) == [0]
                        for slot in parsed.slots:
                            tool = slot.slot_id - 1
                            if total_mm_by_tool.get(tool, 0.0) <= 0 and len(parsed.slots) == 1 and only_tool0:
                                tool = 0
                            tot_mm = total_mm_by_tool.get(tool, 0.0)
                            used_mm = mm_by_tool.get(tool, 0.0)
                            if tot_mm > 0:
                                result[slot.slot_id] = round(slot.used_g * min(1.0, used_mm / tot_mm), 2)
                            else:
                                density = parsed.slot_density.get(slot.slot_id, 1.24)
                                area = math.pi * ((1.75 / 2.0) ** 2)
                                grams = (used_mm * area / 1000.0) * density
                                # A stopped print never costs more than the finished one.
                                result[slot.slot_id] = round(min(grams, slot.used_g) if slot.used_g > 0 else grams, 2)
                        return result
        except Exception as exc:
            logger.debug("Per-layer G-code partial calc fallback: %s", exc)

    return {s.slot_id: round(s.used_g * scale, 2) for s in parsed.slots}


class ZipDecompressionLimitError(ValueError):
    """Raised when a ZIP entry exceeds safe decompressed byte or line limits."""


def iter_zip_lines_bounded(
    fh: Any,
    *,
    max_bytes: int = 256 * 1024 * 1024,
    max_line_bytes: int = 1 * 1024 * 1024,
    chunk_size: int = 65536,
):
    """Yield raw lines from a ZIP stream while enforcing total-byte and line-length caps."""
    total = 0
    buf = b""
    while True:
        chunk = fh.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ZipDecompressionLimitError(f"ZIP entry exceeded {max_bytes} decompressed bytes")
        data = buf + chunk if buf else chunk
        start = 0
        while True:
            nl = data.find(b"\n", start)
            if nl < 0:
                rem = data[start:]
                if len(rem) > max_line_bytes:
                    raise ZipDecompressionLimitError(f"ZIP entry line exceeded {max_line_bytes} bytes")
                buf = rem
                break
            end = nl + 1
            if end - start > max_line_bytes:
                raise ZipDecompressionLimitError(f"ZIP entry line exceeded {max_line_bytes} bytes")
            yield data[start:end]
            start = end
    if buf:
        if len(buf) > max_line_bytes:
            raise ZipDecompressionLimitError(f"ZIP entry line exceeded {max_line_bytes} bytes")
        yield buf


def extract_color_changes(file_path: Path, plate_index: int | None = None) -> list[dict[str, int]]:
    """Filament (colour) changes planned in the sliced G-code, in print order.

    Returns [{"layer": N, "tool": T (0-based project filament), "remaining_min": R}], where R is the slicer's
    "minutes left" (M73 R) at the moment of the change. During a print, (printer remaining minutes - R) is the time
    until that change. The first tool selection before the first layer is not a change and is skipped.
    """
    out: list[dict[str, int]] = []
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            entry = _plate_gcode(zf.namelist(), plate_index)
            if not entry:
                return out
            cur_layer = 0
            cur_tool: int | None = None
            last_r = -1
            # "M73 P12 R150" = progress / minutes left, "M73 L3" = layer (Bambu). NOT "M73.2 R1.0" (time-magnitude reset).
            m73_r_re = re.compile(r"^M73\s+(?:.*\s)?R(\d+)")
            m73_l_re = re.compile(r"^M73\s+(?:.*\s)?L(\d+)")
            layer_re = re.compile(r";\s*layer\s+num/total_layer_(?:num|count):\s*(\d+)")
            with zf.open(entry) as fh:
                for raw_line in iter_zip_lines_bounded(fh):
                    line = raw_line.decode("ascii", errors="ignore").strip()
                    if not line:
                        continue
                    if line.startswith(";"):
                        comment = line[1:].lstrip()
                        m = layer_re.search(line)
                        if m:
                            cur_layer = int(m.group(1))
                        elif comment.startswith(("CHANGE_LAYER", "LAYER_CHANGE")):
                            cur_layer += 1
                        continue
                    code = line.split(";", 1)[0].strip()
                    if not code:
                        continue
                    if code.startswith("M73 ") or code.startswith("M73\t"):
                        m_l = m73_l_re.match(code)
                        if m_l:
                            cur_layer = int(m_l.group(1))
                        m = m73_r_re.match(code)
                        if m:
                            last_r = int(m.group(1))
                        continue
                    if code[0] == "T" and 1 < len(code) <= 5 and code[1:].isdigit():
                        t_idx = int(code[1:])
                        if t_idx >= 64:  # T254 external, T255 unload, T1000/T1100 cutter / nozzle ops: not a project filament
                            continue
                        if cur_tool is not None and t_idx != cur_tool and cur_layer >= 1:
                            out.append({"layer": cur_layer, "tool": t_idx, "remaining_min": last_r})
                        cur_tool = t_idx
            total_r = max((int(c["remaining_min"]) for c in out if int(c["remaining_min"]) > 0), default=0)
            if last_r > total_r:
                total_r = last_r
            for c in out:
                if int(c["remaining_min"]) < 0:
                    c["remaining_min"] = max(0, total_r)
    except Exception as exc:
        logger.debug("Colour-change extraction failed for %s: %s", file_path, exc)
        return []
    return out


parse_3mf = parse_3mf_file
