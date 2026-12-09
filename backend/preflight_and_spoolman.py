"""Multi-Color `.3mf` Pre-Flight Spool Check & 1-Click Spoolman Importer for SpoolPilot v8.2.0."""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import httpx

from .bambu_cloud import color_distance, hex6, normalize_rgba
from .gcode_analysis import apply_filament_loss_factor, classify_runout_risk, compute_drift_margin_g
from .threemf import FilamentSlotEstimate, Parsed3MF, parse_3mf_file

logger = logging.getLogger(__name__)


def _finite_nonneg(val: Any) -> float:
    try:
        fv = float(val or 0.0)
    except (ValueError, TypeError):
        return 0.0
    return fv if (math.isfinite(fv) and fv > 0.0) else 0.0


def _parse_gcode_multifilament_fallback(
    file_path: Path,
    parsed: Parsed3MF,
    wanted_plate: int | None = None,
) -> Parsed3MF:
    """Enhance Parsed3MF with PrusaSlicer / OrcaSlicer / Creality Print G-code headers if slice_info.config is missing."""
    needs_meta = bool(parsed.slots) and any(not (s.filament_type or "").strip() for s in parsed.slots)
    if parsed.slots and not needs_meta:
        return parsed
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            gcodes = [n for n in zf.namelist() if n.lower().endswith(".gcode")]
            if not gcodes:
                return parsed
            target_plate = wanted_plate if wanted_plate is not None else getattr(parsed, "plate_index", None)
            entry = None
            if target_plate is not None:
                want_name = f"metadata/plate_{int(target_plate)}.gcode"
                entry = next((n for n in gcodes if n.lower() == want_name), None)
            if entry is None:
                entry = next((n for n in gcodes if n.lower() == "metadata/plate_1.gcode"), None)
            if entry is None:
                entry = sorted(gcodes)[0]
            head_chunks: list[bytes] = []
            head_len = 0
            tail_buf = b""
            total_read = 0
            max_scan_bytes = 150 * 1024 * 1024
            with zf.open(entry) as gf:
                while total_read < max_scan_bytes:
                    chunk = gf.read(65536)
                    if not chunk:
                        break
                    total_read += len(chunk)
                    if head_len < 131072:
                        need = 131072 - head_len
                        head_chunks.append(chunk[:need])
                        head_len += min(len(chunk), need)
                    if len(chunk) >= 65536:
                        tail_buf = chunk[-65536:]
                    else:
                        tail_buf = (tail_buf + chunk)[-65536:]
            raw_bytes = b"".join(head_chunks)
            tail_bytes = tail_buf if total_read > 131072 else b""
            text = raw_bytes.decode("utf-8", errors="ignore") + "\n" + tail_bytes.decode("utf-8", errors="ignore")

            indexed_grams: list[tuple[int, float]] = []
            m_fg = re.search(r";\s*filament\s+used\s*\[g\]\s*=\s*([^\r\n]+)", text, re.IGNORECASE)
            if m_fg:
                raw_tokens = [tok.strip() for tok in re.split(r"[,;\s]+", m_fg.group(1).strip()) if tok.strip()]
                for orig_idx, tok in enumerate(raw_tokens):
                    try:
                        v = float(tok)
                        if math.isfinite(v) and v > 0:
                            indexed_grams.append((orig_idx, round(v, 2)))
                    except ValueError:
                        pass
            if not indexed_grams:
                m_wt = re.search(r";\s*total\s+filament\s+weight\s*\[g\]\s*[:=]\s*([^\r\n]+)", text, re.IGNORECASE)
                if m_wt:
                    raw_wt_tokens = [tok.strip() for tok in re.split(r"[,;\s]+", m_wt.group(1).strip()) if tok.strip()]
                    for orig_idx, tok in enumerate(raw_wt_tokens):
                        try:
                            wt_v = float(tok)
                            if math.isfinite(wt_v) and wt_v > 0:
                                indexed_grams.append((orig_idx, round(wt_v, 2)))
                        except ValueError:
                            pass

            types_list: list[str] = []
            m_ft = re.search(r";\s*filament_type\s*=\s*([^\r\n]+)", text, re.IGNORECASE)
            if m_ft:
                types_list = [t.strip() for t in re.split(r"[;,]", m_ft.group(1).strip()) if t.strip()]

            colors_list: list[str] = []
            m_fc = re.search(r";\s*(?:filament_colour|extruder_colour)\s*=\s*([^\r\n]+)", text, re.IGNORECASE)
            if m_fc:
                colors_list = [c.strip() for c in re.split(r"[;,]", m_fc.group(1).strip()) if c.strip()]

            if indexed_grams:
                slots: list[FilamentSlotEstimate] = []
                for orig_idx, g in indexed_grams:
                    ft = types_list[orig_idx] if orig_idx < len(types_list) else (types_list[0] if types_list else "PLA")
                    fc = colors_list[orig_idx] if orig_idx < len(colors_list) else ""
                    slots.append(
                        FilamentSlotEstimate(
                            slot_id=orig_idx + 1,
                            used_g=g,
                            filament_type=ft,
                            color_hex=hex6(fc) if fc else "",
                        )
                    )
                parsed.slots = slots
                parsed.total_grams = round(sum(s.used_g for s in slots), 2)
            elif needs_meta:
                for sl in parsed.slots:
                    idx0 = max(0, int(sl.slot_id) - 1)
                    if not (sl.filament_type or "").strip():
                        sl.filament_type = types_list[idx0] if idx0 < len(types_list) else (types_list[0] if types_list else "PLA")
                    if not (sl.color_hex or "").strip():
                        fc = colors_list[idx0] if idx0 < len(colors_list) else ""
                        if fc:
                            sl.color_hex = hex6(fc)
    except Exception as exc:
        logger.debug("3MF G-code multifilament fallback error: %s", exc)
    return parsed


_PA_FAMILY = {"NYLON", "PA", "PA6", "PA12", "PAHT", "PA-CF", "PA6-CF", "PA12-CF", "PAHT-CF", "PA6-GF"}
_MAX_CROSS_SLOT_COLOR_DIST = 85.0


def _materials_compatible(req_mat: str, spool_mat: str) -> bool:
    a = (req_mat or "").strip().upper().split()[0].replace("PET-G", "PETG") if (req_mat or "").strip() else ""
    b = (spool_mat or "").strip().upper().split()[0].replace("PET-G", "PETG") if (spool_mat or "").strip() else ""
    if not a or not b:
        return True
    if a == b:
        return True
    if a in _PA_FAMILY and b in _PA_FAMILY:
        return True
    if a.startswith(f"{b}-") or a.startswith(f"{b}+") or b.startswith(f"{a}-") or b.startswith(f"{a}+"):
        return True
    return False


def _pick_best_replacement_spool(
    req_mat: str,
    req_hex: str,
    req_grams: float,
    spools: list[dict[str, Any]],
    exclude_ids: set[int],
    claimed_grams: dict[int, float] | None = None,
) -> dict[str, Any] | None:
    """Suggest the closest matching shelf spool by material compatibility + RGB/ΔE color distance."""
    claimed = claimed_grams or {}
    best: dict[str, Any] | None = None
    best_key: tuple[int, int, float, float] | None = None
    for sp in spools:
        sid = int(sp["id"])
        if sid in exclude_ids:
            continue
        rem = max(0.0, float(sp.get("remaining_g") or 0.0) - claimed.get(sid, 0.0))
        mat_ok = 0 if _materials_compatible(req_mat, sp.get("material") or "") else 1
        enough = 0 if rem >= req_grams else 1
        dist = color_distance(req_hex, sp.get("hex") or sp.get("rgba")) if req_hex else 50.0
        sort_key = (mat_ok, enough, dist, -rem)
        if best_key is None or sort_key < best_key:
            best_key = sort_key
            best = {
                "spool_id": sid,
                "label": f"#{sid} {sp.get('brand', '')} {sp.get('material', '')} {sp.get('color_name', '')}".strip(),
                "material": sp.get("material") or "PLA",
                "color_hex": sp.get("hex") or "#CCCCCC",
                "remaining_g": round(rem, 1),
                "has_enough": rem >= req_grams,
                "color_delta": round(dist, 1),
                "material_match": mat_ok == 0,
            }
    return best


def run_preflight_check_3mf(
    file_path: Path,
    filename: str,
    slots_view: list[dict[str, Any]],
    spools: list[dict[str, Any]],
    mounted_spool_id: int | None = None,
    wanted_plate: int | None = None,
    per_print_overhead_g: float = 0.0,
    waste_multiplier_pct: float = 0.0,
) -> dict[str, Any]:
    """Compare sliced `.3mf` per-filament gram requirements against loaded AMS/mounted spools & shelf inventory."""
    parsed = parse_3mf_file(file_path, wanted_plate=wanted_plate)
    parsed = _parse_gcode_multifilament_fallback(file_path, parsed, wanted_plate=wanted_plate)

    if not parsed.slots:
        raise ValueError("No sliced filament usage found in .3mf file (slice the model first in Bambu Studio / OrcaSlicer / PrusaSlicer).")

    spools_by_id = {int(s["id"]): s for s in spools}
    # Map 1-based slicer slot_id -> loaded spool (from AMS slots or mounted_spool_id)
    loaded_by_index: dict[int, dict[str, Any]] = {}
    ext_loaded_sp: dict[str, Any] | None = None
    for idx, sl in enumerate(slots_view):
        sp = sl.get("spool")
        if sp and sp.get("id"):
            if sl.get("is_external"):
                ext_loaded_sp = sp
                continue
            loaded_by_index[idx + 1] = sp
    if 1 not in loaded_by_index and len(parsed.slots) == 1:
        if mounted_spool_id and int(mounted_spool_id) in spools_by_id:
            loaded_by_index[1] = spools_by_id[int(mounted_spool_id)]
        elif ext_loaded_sp is not None:
            loaded_by_index[1] = ext_loaded_sp
    elif not loaded_by_index and mounted_spool_id and int(mounted_spool_id) in spools_by_id:
        loaded_by_index[1] = spools_by_id[int(mounted_spool_id)]

    results: list[dict[str, Any]] = []
    moisture_warnings: list[dict[str, Any]] = []
    flow_warnings: list[dict[str, Any]] = []
    risk_warnings: list[dict[str, Any]] = []
    claimed_grams_by_spool: dict[int, float] = {}
    shortage_count = 0
    swap_needed_count = 0
    ok_count = 0
    overhead_applied = False
    eff_total_req_g = 0.0

    for f_slot in parsed.slots:
        raw_req_g = round(_finite_nonneg(f_slot.used_g), 2)
        if raw_req_g > 0.0 and (waste_multiplier_pct > 0.0 or per_print_overhead_g > 0.0):
            req_g = apply_filament_loss_factor(
                raw_req_g,
                waste_multiplier_pct=waste_multiplier_pct,
                per_print_overhead_g=per_print_overhead_g,
                add_overhead=not overhead_applied,
            )
            overhead_applied = True
        else:
            req_g = raw_req_g
        eff_total_req_g += req_g
        req_mat = (f_slot.filament_type or "PLA").strip()
        req_hex = f_slot.color_hex or "#CCCCCC"
        sliced_flow = f_slot.flow_ratio if f_slot.flow_ratio is not None else parsed.slot_flow_ratio.get(f_slot.slot_id)

        loaded = loaded_by_index.get(f_slot.slot_id)
        matched_loaded = loaded
        matched_slot_num: int | None = f_slot.slot_id if loaded else None
        matched_from_other_slot = False

        if loaded is None or not _materials_compatible(req_mat, loaded.get("material") or ""):
            best_loaded = None
            best_loaded_dist = _MAX_CROSS_SLOT_COLOR_DIST + 0.001
            best_loaded_num = None
            for l_idx, l_sp in loaded_by_index.items():
                if l_idx == f_slot.slot_id:
                    continue
                if not _materials_compatible(req_mat, l_sp.get("material") or ""):
                    continue
                l_avail = max(0.0, float(l_sp.get("remaining_g") or 0.0) - claimed_grams_by_spool.get(int(l_sp["id"]), 0.0))
                if l_avail < req_g:
                    continue
                d = color_distance(req_hex, l_sp.get("hex") or l_sp.get("rgba")) if req_hex else 0.0
                if d <= _MAX_CROSS_SLOT_COLOR_DIST and d < best_loaded_dist:
                    best_loaded_dist = d
                    best_loaded = l_sp
                    best_loaded_num = l_idx
            if best_loaded is not None:
                matched_loaded = best_loaded
                matched_slot_num = best_loaded_num
                matched_from_other_slot = True

        loaded_info = None
        exclude_ids: set[int] = set()
        if loaded is not None and loaded.get("id"):
            exclude_ids.add(int(loaded["id"]))
        if matched_loaded is not None:
            lid = int(matched_loaded["id"])
            exclude_ids.add(lid)
            l_rem = max(0.0, float(matched_loaded.get("remaining_g") or 0.0) - claimed_grams_by_spool.get(lid, 0.0))
            l_mat_ok = _materials_compatible(req_mat, matched_loaded.get("material") or "")
            dr_meta = matched_loaded.get("drying") if isinstance(matched_loaded.get("drying"), dict) else {}
            m_needs = bool(dr_meta.get("needs_drying") or dr_meta.get("is_due"))
            m_state = str(dr_meta.get("moisture_state") or ("wet" if m_needs else "dry"))
            d_label = str(dr_meta.get("label") or "")
            raw_sp_flow = matched_loaded.get("flow_ratio")
            sp_flow_val: float | None = None
            if raw_sp_flow is not None:
                try:
                    fv_sp = float(raw_sp_flow)
                    if math.isfinite(fv_sp) and 0.50 <= fv_sp <= 1.50:
                        sp_flow_val = round(fv_sp, 4)
                except (ValueError, TypeError):
                    pass
            flow_mismatch = bool(
                sliced_flow is not None
                and sp_flow_val is not None
                and abs(float(sliced_flow) - sp_flow_val) >= 0.015
            )
            since_weigh = float(matched_loaded.get("grams_used_since_last_weigh") or 0.0)
            if since_weigh <= 0.0 and not matched_loaded.get("last_weighed_at"):
                since_weigh = float(matched_loaded.get("weight_used") or 0.0)
            l_drift_margin = compute_drift_margin_g(since_weigh)
            l_risk = classify_runout_risk(l_rem - req_g, l_drift_margin)
            loaded_info = {
                "spool_id": lid,
                "slot_number": matched_slot_num,
                "label": f"#{lid} {matched_loaded.get('brand', '')} {matched_loaded.get('material', '')} {matched_loaded.get('color_name', '')}".strip(),
                "material": matched_loaded.get("material") or "PLA",
                "color_hex": matched_loaded.get("hex") or "#CCCCCC",
                "remaining_g": round(l_rem, 1),
                "after_print_g": round(max(0.0, l_rem - req_g), 1),
                "drift_margin_g": l_drift_margin,
                "grams_used_since_last_weigh": round(since_weigh, 1),
                "runout_risk": l_risk["level"],
                "material_match": l_mat_ok,
                "color_delta": round(color_distance(req_hex, matched_loaded.get("hex") or matched_loaded.get("rgba")), 1),
                "moisture_state": m_state,
                "needs_drying": m_needs,
                "drying_label": d_label,
                "spool_flow_ratio": sp_flow_val,
                "sliced_flow_ratio": sliced_flow,
                "flow_mismatch": flow_mismatch,
            }
            if l_mat_ok and l_risk["level"] in ("risk", "shortage"):
                risk_warnings.append(
                    {
                        "slot_id": f_slot.slot_id,
                        "spool_id": lid,
                        "label": loaded_info["label"],
                        "level": l_risk["level"],
                        "after_print_g": loaded_info["after_print_g"],
                        "drift_margin_g": l_drift_margin,
                        "grams_used_since_last_weigh": round(since_weigh, 1),
                        "shortfall_g": l_risk["shortfall_g"],
                    }
                )
            if l_mat_ok and flow_mismatch:
                flow_warnings.append(
                    {
                        "slot_id": f_slot.slot_id,
                        "spool_id": lid,
                        "label": loaded_info["label"],
                        "sliced_flow_ratio": sliced_flow,
                        "spool_flow_ratio": sp_flow_val,
                        "delta": round(sp_flow_val - float(sliced_flow), 4),
                    }
                )
            if l_mat_ok and (m_needs or m_state == "wet"):
                moisture_warnings.append(
                    {
                        "slot_id": f_slot.slot_id,
                        "spool_id": lid,
                        "label": loaded_info["label"],
                        "material": loaded_info["material"],
                        "moisture_state": m_state,
                        "drying_label": d_label,
                    }
                )

        replacement = _pick_best_replacement_spool(req_mat, req_hex, req_g, spools, exclude_ids, claimed_grams_by_spool)

        if loaded_info and not matched_from_other_slot and loaded_info["material_match"] and l_rem >= req_g:
            status = "ok"
            shortage_g = 0.0
            ok_count += 1
            claimed_grams_by_spool[loaded_info["spool_id"]] = claimed_grams_by_spool.get(loaded_info["spool_id"], 0.0) + req_g
        elif loaded_info and matched_from_other_slot and loaded_info["material_match"] and l_rem >= req_g:
            status = "swap_needed"
            shortage_g = 0.0
            swap_needed_count += 1
            claimed_grams_by_spool[loaded_info["spool_id"]] = claimed_grams_by_spool.get(loaded_info["spool_id"], 0.0) + req_g
        elif replacement and replacement["material_match"] and replacement["has_enough"]:
            status = "swap_needed"
            direct_avail = (
                loaded_info["remaining_g"]
                if (loaded_info and not matched_from_other_slot and loaded_info["material_match"])
                else 0.0
            )
            shortage_g = round(max(0.0, req_g - direct_avail), 1)
            swap_needed_count += 1
            rep_sid = int(replacement["spool_id"])
            claimed_grams_by_spool[rep_sid] = claimed_grams_by_spool.get(rep_sid, 0.0) + req_g
        else:
            status = "shortage"
            avail = (
                loaded_info["remaining_g"]
                if (loaded_info and not matched_from_other_slot and loaded_info["material_match"])
                else 0.0
            )
            shortage_g = round(max(0.0, req_g - avail), 1)
            shortage_count += 1
            if loaded_info and not matched_from_other_slot and loaded_info["material_match"] and avail > 0:
                claimed_grams_by_spool[loaded_info["spool_id"]] = claimed_grams_by_spool.get(loaded_info["spool_id"], 0.0) + avail

        results.append(
            {
                "slot_id": f_slot.slot_id,
                "required_grams": req_g,
                "raw_required_grams": raw_req_g,
                "material": req_mat,
                "color_hex": req_hex,
                "sliced_flow_ratio": sliced_flow,
                "status": status,  # "ok" | "swap_needed" | "shortage"
                "runout_risk": loaded_info["runout_risk"] if loaded_info else ("shortage" if status == "shortage" else "safe"),
                "drift_margin_g": loaded_info["drift_margin_g"] if loaded_info else 5.0,
                "after_print_g": loaded_info["after_print_g"] if loaded_info else 0.0,
                "shortage_grams": shortage_g,
                "loaded_spool": loaded_info,
                "suggested_replacement": replacement,
            }
        )

    ready = shortage_count == 0 and swap_needed_count == 0
    raw_total_req_g = round(_finite_nonneg(parsed.total_grams), 2)
    total_req_g = round(eff_total_req_g if eff_total_req_g > 0 else raw_total_req_g, 2)
    est_purge_g = round(_finite_nonneg(parsed.purge_grams), 2)
    est_waste_pct = round((est_purge_g / raw_total_req_g) * 100.0, 1) if raw_total_req_g > 0 else 0.0
    if not math.isfinite(est_waste_pct):
        est_waste_pct = 0.0
    overall_risk = (
        "shortage"
        if (shortage_count > 0 or any(w["level"] == "shortage" for w in risk_warnings))
        else ("risk" if risk_warnings else "safe")
    )
    return {
        "ok": True,
        "ready": ready,
        "can_print_after_swap": shortage_count == 0,
        "runout_risk": overall_risk,
        "risk_warning_count": len(risk_warnings),
        "risk_warnings": risk_warnings,
        "title": parsed.title or Path(filename).stem,
        "filename": filename,
        "plate_index": parsed.plate_index or 1,
        "total_required_grams": total_req_g,
        "raw_total_required_grams": raw_total_req_g,
        "estimated_purge_grams": est_purge_g,
        "estimated_waste_pct": est_waste_pct,
        "estimated_time_sec": parsed.estimated_time_sec or 0,
        "total_layers": parsed.total_layers or 0,
        "ok_count": ok_count,
        "swap_needed_count": swap_needed_count,
        "shortage_count": shortage_count,
        "moisture_warning_count": len(moisture_warnings),
        "moisture_warnings": moisture_warnings,
        "flow_warning_count": len(flow_warnings),
        "flow_warnings": flow_warnings,
        "filaments": results,
    }


def run_preflight_check_3mf_bytes(
    content: bytes,
    filename: str,
    slots_view: list[dict[str, Any]],
    spools: list[dict[str, Any]],
    mounted_spool_id: int | None = None,
    wanted_plate: int | None = None,
    per_print_overhead_g: float = 0.0,
    waste_multiplier_pct: float = 0.0,
) -> dict[str, Any]:
    if not content or content[:2] != b"PK":
        raise ValueError("Invalid .3mf file (must be a valid ZIP/.3mf archive).")
    with tempfile.NamedTemporaryFile(suffix=".3mf", delete=False) as tf:
        tf.write(content)
        tmp_path = Path(tf.name)
    try:
        return run_preflight_check_3mf(
            tmp_path,
            filename,
            slots_view=slots_view,
            spools=spools,
            mounted_spool_id=mounted_spool_id,
            wanted_plate=wanted_plate,
            per_print_overhead_g=per_print_overhead_g,
            waste_multiplier_pct=waste_multiplier_pct,
        )
    finally:
        tmp_path.unlink(missing_ok=True)


# --- 1-Click Spoolman Importer (Live API URL + JSON + CSV) ---


def _decode_spoolman_bytes(content: bytes) -> str:
    if not content:
        return ""
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return content.decode("utf-16")
        except UnicodeDecodeError:
            pass
    if b"\x00" in content[:200]:
        for enc in ("utf-16-le", "utf-16-be"):
            try:
                return content.decode(enc)
            except UnicodeDecodeError:
                pass
    for enc in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _parse_spoolman_item_detailed(raw: Any) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(raw, dict):
        return None, "Row is not an object"
    fil = raw.get("filament") if isinstance(raw.get("filament"), dict) else {}
    vendor_obj = fil.get("vendor") if isinstance(fil.get("vendor"), dict) else {}

    sm_id_raw = raw.get("id") or raw.get("spool_id") or raw.get("spoolman_id")
    try:
        sm_id = int(sm_id_raw) if sm_id_raw not in (None, "") else None
    except (ValueError, TypeError):
        return None, f"Invalid spool id: {sm_id_raw!r}"

    brand = str(
        vendor_obj.get("name")
        or raw.get("filament.vendor.name")
        or raw.get("vendor")
        or raw.get("brand")
        or "Generic"
    ).strip() or "Generic"

    has_explicit_mat_key = any(k in raw for k in ("material", "filament.material")) or ("material" in fil)
    raw_material = (
        fil.get("material")
        or raw.get("filament.material")
        or raw.get("material")
        or ""
    )
    material = str(raw_material or "").strip()
    if has_explicit_mat_key and not material:
        return None, "Missing filament material"
    if not material:
        material = "PLA"

    fil_name = str(
        fil.get("name")
        or raw.get("filament.name")
        or raw.get("color_name")
        or raw.get("name")
        or ""
    ).strip()

    raw_color = str(
        fil.get("color_hex")
        or raw.get("filament.color_hex")
        or raw.get("color_hex")
        or raw.get("color")
        or "#FFFFFF"
    ).strip()
    rgba = normalize_rgba(raw_color)

    def _f_strict(v: Any) -> tuple[bool, float | None]:
        """Returns (provided_nonempty, parsed_finite_float_or_None)."""
        if v is None or (isinstance(v, str) and not v.strip()):
            return False, None
        if isinstance(v, bool):
            return True, None
        try:
            fv = float(str(v).replace(",", ".").strip())
            return True, (fv if math.isfinite(fv) else None)
        except (ValueError, TypeError):
            return True, None

    # Validate weight fields strictly when explicitly present so corrupt rows are reported, not fabricated!
    init_provided = False
    init_parsed: float | None = None
    for cand in (raw.get("initial_weight"), fil.get("weight"), raw.get("filament.weight")):
        prov, val = _f_strict(cand)
        if prov:
            init_provided = True
            init_parsed = val
            break
    if init_provided and (init_parsed is None or init_parsed < 50.0 or init_parsed > 50000.0):
        return None, "Invalid initial_weight (must be 50-50000 g)"
    initial_w = init_parsed if init_parsed is not None else 1000.0

    rem_prov, rem_w = _f_strict(raw.get("remaining_weight"))
    if rem_prov and (rem_w is None or rem_w < 0.0 or rem_w > 50000.0):
        return None, "Invalid remaining_weight (must be >= 0 g)"

    used_prov, used_w_direct = _f_strict(raw.get("used_weight"))
    if used_prov and (used_w_direct is None or used_w_direct < 0.0 or used_w_direct > 50000.0):
        return None, "Invalid used_weight (must be >= 0 g)"

    if rem_w is not None:
        if rem_w > initial_w:
            initial_w = rem_w
        used_w = round(max(0.0, initial_w - rem_w), 2)
    elif used_w_direct is not None:
        used_w = round(max(0.0, min(initial_w, used_w_direct)), 2)
    else:
        used_w = 0.0

    def _f(v: Any, default: float | None = None) -> float | None:
        _, fv = _f_strict(v)
        return fv if fv is not None else default

    tare_candidates = (
        _f(raw.get("spool_weight")),
        _f(fil.get("spool_weight")),
        _f(raw.get("filament.spool_weight")),
    )
    tare_w = next((v for v in tare_candidates if v is not None and 0.0 <= v <= 1000.0), 200.0)

    fil_full_w = _f(fil.get("weight")) or _f(raw.get("filament.weight"))
    if fil_full_w is None or fil_full_w < 50.0 or fil_full_w > 50000.0:
        fil_full_w = initial_w

    spool_price = _f(raw.get("price"))
    if spool_price is not None:
        price_total = spool_price
        price_basis_w = initial_w
    else:
        price_total = _f(fil.get("price"))
        if price_total is None:
            price_total = _f(raw.get("filament.price"))
        price_basis_w = fil_full_w
    cost_per_kg = round((price_total / (price_basis_w / 1000.0)), 2) if (price_total is not None and price_total > 0 and price_basis_w > 0) else None

    archived_raw = raw.get("archived")
    archived = 1 if str(archived_raw).strip().lower() in ("true", "1", "yes") else 0

    comment = str(raw.get("comment") or raw.get("notes") or "").strip()
    if sm_id is not None and f"Spoolman #{sm_id}" not in comment:
        comment = f"{comment} [Spoolman #{sm_id}]".strip() if comment else f"Imported from Spoolman #{sm_id}"

    return {
        "spoolman_id": sm_id,
        "brand": brand,
        "material": material,
        "subtype": "",
        "color_name": fil_name or f"#{rgba[:6]}",
        "rgba": rgba,
        "label_weight": round(initial_w, 1),
        "core_weight": round(tare_w, 1),
        "weight_used": used_w,
        "cost_per_kg": cost_per_kg,
        "notes": comment,
        "archived": archived,
    }, None


def _parse_spoolman_item(raw: dict[str, Any]) -> dict[str, Any] | None:
    item, _err = _parse_spoolman_item_detailed(raw)
    return item


def parse_spoolman_json_bytes_with_errors(content: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    text = _decode_spoolman_bytes(content)
    data = json.loads(text)
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("spools") or data.get("items") or []
    else:
        raise ValueError("Expected JSON array or object of Spoolman spools.")
    if not isinstance(items, list):
        raise ValueError("Expected JSON array of Spoolman spools.")
    out: list[dict[str, Any]] = []
    errors: list[str] = []
    for idx, item in enumerate(items, start=1):
        parsed, err = _parse_spoolman_item_detailed(item)
        if parsed is not None:
            out.append(parsed)
        elif err:
            errors.append(f"Row {idx}: {err}")
    return out, errors


def parse_spoolman_json_bytes(content: bytes) -> list[dict[str, Any]]:
    out, _ = parse_spoolman_json_bytes_with_errors(content)
    return out


def parse_spoolman_csv_bytes_with_errors(content: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    text = _decode_spoolman_bytes(content)
    sample = text[:2048]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    out: list[dict[str, Any]] = []
    errors: list[str] = []
    for row_num, row in enumerate(reader, start=2):
        clean_row = {str(k or "").strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k is not None}
        if not any(v not in (None, "") for v in clean_row.values()):
            continue
        parsed, err = _parse_spoolman_item_detailed(clean_row)
        if parsed is not None:
            out.append(parsed)
        elif err:
            errors.append(f"Row {row_num}: {err}")
    return out, errors


def parse_spoolman_csv_bytes(content: bytes) -> list[dict[str, Any]]:
    out, _ = parse_spoolman_csv_bytes_with_errors(content)
    return out


async def fetch_spoolman_live_spools(
    base_url: str,
    http_client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    import ipaddress
    import socket
    from urllib.parse import urlparse

    clean_base = (base_url or "").strip().rstrip("/")
    if not clean_base or any(ch in clean_base for ch in ("\r", "\n", "\x00")):
        raise ValueError("Provide a valid Spoolman server URL (e.g. http://192.168.1.50:7912).")
    if "://" in clean_base:
        scheme_prefix = clean_base.split("://", 1)[0].lower()
        if scheme_prefix not in ("http", "https"):
            raise ValueError("Spoolman URL must use http:// or https:// scheme.")
    elif re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", clean_base) and not re.match(r"^[A-Za-z0-9.-]+:\d+(?:/.*)?$", clean_base):
        raise ValueError("Spoolman URL must use http:// or https:// scheme.")
    else:
        clean_base = f"http://{clean_base}"

    parsed_u = urlparse(clean_base)
    if parsed_u.scheme.lower() not in ("http", "https") or not parsed_u.hostname:
        raise ValueError("Spoolman URL must be a valid http:// or https:// URL.")
    if parsed_u.username is not None or parsed_u.password is not None or "@" in (parsed_u.netloc or ""):
        raise ValueError("Spoolman URL must not contain embedded credentials.")
    if parsed_u.query or parsed_u.fragment:
        raise ValueError("Spoolman URL must not include query parameters or fragments.")

    host = parsed_u.hostname.strip().lower().rstrip(".")
    if host in ("metadata.google.internal", "169.254.169.254", "0.0.0.0"):
        raise ValueError("Blocked unsafe Spoolman host.")
    try:
        lit_ip = ipaddress.ip_address(host)
        if lit_ip.is_link_local or lit_ip.is_unspecified or lit_ip.is_multicast:
            raise ValueError("Blocked unsafe Spoolman IP address.")
    except ValueError as ip_exc:
        if "Blocked unsafe" in str(ip_exc):
            raise
        # Check shorthand IPv4 (e.g. 169.254.43518) and DNS resolution when no mock client injected
        try:
            packed = socket.inet_aton(host)
            sh_ip = ipaddress.IPv4Address(packed)
            if sh_ip.is_link_local or sh_ip.is_unspecified or sh_ip.is_multicast:
                raise ValueError("Blocked unsafe Spoolman IP address.")
        except OSError:
            if http_client is None:
                try:
                    import asyncio
                    port_num = parsed_u.port or (443 if parsed_u.scheme.lower() == "https" else 80)
                    infos = await asyncio.to_thread(socket.getaddrinfo, host, port_num, type=socket.SOCK_STREAM)
                    for info in infos:
                        res_ip = ipaddress.ip_address(info[4][0])
                        if res_ip.is_link_local or res_ip.is_unspecified or res_ip.is_multicast:
                            raise ValueError("Blocked unsafe Spoolman host (resolved to restricted IP).")
                except ValueError:
                    raise
                except Exception:
                    pass

    norm_path = (parsed_u.path or "").rstrip("/")
    final_path = norm_path if norm_path.endswith("/api/v1/spool") else f"{norm_path}/api/v1/spool"
    api_url = f"{parsed_u.scheme.lower()}://{parsed_u.netloc}{final_path}"

    own_client = http_client is None
    if own_client:
        http_client = httpx.AsyncClient(timeout=15.0, follow_redirects=False)
    try:
        resp = await http_client.get(api_url, headers={"Accept": "application/json"})
        resp.raise_for_status()
        return parse_spoolman_json_bytes(resp.content)
    finally:
        if own_client and http_client is not None:
            await http_client.aclose()
