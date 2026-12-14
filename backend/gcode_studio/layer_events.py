"""SpoolPilot G-code Studio v8.4.0 — Multi-Layer Event Planner (Pauses, Swaps, Beeps, Speed/Temp/Fan).

100% additive module — does not alter existing engine.py generators.
Allows scheduling multiple distinct hardware actions at arbitrary Layer # or Z (mm) triggers
in both `.3mf` (`before_layer_change_gcode`) and raw `.gcode` files, with strict safety validation.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import zipfile
from typing import Any

from .engine import (
    _MAX_ZIP_MEMBER_BYTES,
    _MAX_ZIP_META_BYTES,
    _get_printer_thermal_caps,
    _read_zip_member_capped,
)

_FORBIDDEN_CUSTOM_OPS = frozenset({"G28", "G92", "M112", "M500", "M501", "M502", "M503", "M997"})


def _get_event_caps(printer_profile: str = "") -> dict[str, float]:
    """Return model-aware nozzle/bed/Z caps for layer event validation."""
    low = (printer_profile or "").strip().lower()
    if low:
        t = _get_printer_thermal_caps(low)
        z_max = 325.0 if "h2" in low else (256.0 if ("a1" in low and "mini" not in low and "a1m" not in low) else (180.0 if ("mini" in low or "a1m" in low) else 250.0))
        if not any(k in low for k in ("h2", "x1", "p1", "p2", "a1", "mini", "a1m")):
            z_max = 325.0
        return {"nozzle_max": float(t["nozzle_max"]), "bed_max": float(t["bed_max"]), "z_max": z_max}
    return {"nozzle_max": 300.0, "bed_max": 120.0, "z_max": 325.0}


def _validate_custom_gcode(clean: str, caps: dict[str, float]) -> None:
    """Strictly validate custom mid-print G-code against leading-zero obfuscation, OOB temps/Z, and unsafe opcodes."""
    rel_xyz = False
    for raw_ln in clean.splitlines():
        code = raw_ln.split(";", 1)[0].strip()
        if not code:
            continue
        op_matches = list(re.finditer(r"(?<![A-Z0-9_])([GM])0*(\d+(?:\.\d+)?)\b", code, re.I))
        if not op_matches:
            raise ValueError(f"Unsupported or malformed custom G-code command: '{code[:60]}'")
        for m in op_matches:
            letter = m.group(1).upper()
            num_norm = m.group(2).split(".", 1)[0]
            op = f"{letter}{num_norm}"
            if op in _FORBIDDEN_CUSTOM_OPS:
                raise ValueError(f"Blocked unsafe custom G-code command: {op}")
            rest = code[m.end():]
            next_op = re.search(r"(?<![A-Z0-9_])[GM]0*\d+", rest, re.I)
            seg = rest[:next_op.start()] if next_op else rest
            if op in ("M109", "M190") and re.search(r"(?:^|\s)R\s*-?\d", seg, re.I):
                raise ValueError(f"Blocked blocking cooldown command ({op} R) mid-print.")
            if op in ("M104", "M109"):
                ms = re.search(r"(?:^|\s)S\s*(-?\d+(?:\.\d+)?)", seg, re.I)
                if not ms:
                    raise ValueError(f"Custom {op} must specify a valid numeric S temperature.")
                t_val = float(ms.group(1))
                if not math.isfinite(t_val) or t_val < 0.0 or t_val > caps["nozzle_max"]:
                    raise ValueError(
                        f"Custom {op} nozzle temperature {t_val:g}°C exceeds safe limit (0..{int(caps['nozzle_max'])}°C)."
                    )
            elif op in ("M140", "M190"):
                ms = re.search(r"(?:^|\s)S\s*(-?\d+(?:\.\d+)?)", seg, re.I)
                if not ms:
                    raise ValueError(f"Custom {op} must specify a valid numeric S temperature.")
                b_val = float(ms.group(1))
                if not math.isfinite(b_val) or b_val < 0.0 or b_val > caps["bed_max"]:
                    raise ValueError(
                        f"Custom {op} bed temperature {b_val:g}°C exceeds safe limit (0..{int(caps['bed_max'])}°C)."
                    )
            elif op == "G91":
                rel_xyz = True
            elif op == "G90":
                rel_xyz = False
            elif op in ("G0", "G1") and not rel_xyz:
                mz = re.search(r"(?:^|\s)Z\s*(-?\d+(?:\.\d+)?)", seg, re.I)
                if mz:
                    zv = float(mz.group(1))
                    if not math.isfinite(zv) or zv < 0.0 or zv > caps["z_max"]:
                        raise ValueError(
                            f"Custom {op} Z={zv:g}mm is outside build volume [0..{caps['z_max']:g}mm]."
                        )


def _event_to_gcode(action: str, param: str, label: str, caps: dict[str, float] | None = None) -> str:
    caps = caps or _get_event_caps("")
    act = str(action or "").strip().lower()
    lbl = re.sub(r"[\r\n;]+", " ", str(label or "")).strip()[:60]
    cmt = f" ; SpoolPilot Event: {lbl}" if lbl else " ; SpoolPilot Layer Event"

    if act == "pause":
        return f"M400 U1{cmt}"
    if act == "m600_swap":
        target_ovr: int | None = None
        if str(param or "").strip():
            val = float(param)
            if not math.isfinite(val) or not (160.0 <= val <= caps["nozzle_max"]):
                raise ValueError(f"m600_swap target temperature must be between 160 and {int(caps['nozzle_max'])} °C")
            target_ovr = int(round(val))
        noz_expr = str(target_ovr) if target_ovr is not None else "{nozzle_temperature[current_extruder]}"
        return (
            f"M400 ; Filament Swap{(' - ' + lbl) if lbl else ''}\n"
            f"M140 S[bed_temperature_initial_layer_single] ; keep bed warm during swap\n"
            f"M600\n"
            f"M104 S{noz_expr}\n"
            f"M109 S{noz_expr} ; restore nozzle temp after swap"
        )
    if act == "beep":
        return f"M1006 S1\nM1006 A52 B10 L70 C52 D10 M70 E52 F10 N70\nM1006 W{cmt}"
    if act == "nozzle_temp":
        val = float(param)
        if not math.isfinite(val) or not (160.0 <= val <= caps["nozzle_max"]):
            raise ValueError(f"nozzle_temp must be between 160 and {int(caps['nozzle_max'])} °C")
        return f"M104 S{int(round(val))}{cmt}"
    if act == "bed_temp":
        val = float(param)
        if not math.isfinite(val) or not (0.0 <= val <= caps["bed_max"]):
            raise ValueError(f"bed_temp must be between 0 and {int(caps['bed_max'])} °C")
        return f"M140 S{int(round(val))}{cmt}"
    if act == "speed_pct":
        val = float(param)
        if not math.isfinite(val) or not (20.0 <= val <= 200.0):
            raise ValueError("speed_pct must be between 20 and 200 %")
        return f"M220 S{int(round(val))}{cmt}"
    if act == "fan_pct":
        val = float(param)
        if not math.isfinite(val) or not (0.0 <= val <= 100.0):
            raise ValueError("fan_pct must be between 0 and 100 %")
        return f"M106 P1 S{int(round(val * 2.55))}{cmt}"
    if act == "custom":
        clean = "\n".join(ln.strip() for ln in str(param or "").splitlines() if ln.strip())
        if not clean:
            raise ValueError("Custom G-code event cannot be empty")
        _validate_custom_gcode(clean, caps)
        return f"{clean}{cmt}"
    raise ValueError(f"Unsupported event action: {action}")


def normalize_layer_events(events: list[dict[str, Any]], printer_profile: str = "") -> list[dict[str, Any]]:
    if not isinstance(events, list) or not events:
        raise ValueError("Provide at least 1 layer event.")
    if len(events) > 30:
        raise ValueError("Maximum 30 layer events per file.")

    caps = _get_event_caps(printer_profile)
    norm: list[dict[str, Any]] = []
    for idx, ev in enumerate(events):
        if not isinstance(ev, dict):
            raise ValueError(f"Event #{idx + 1} must be an object.")
        trig = str(ev.get("trigger") or "layer").strip().lower()
        if trig not in ("layer", "z_mm"):
            raise ValueError(f"Event #{idx + 1}: trigger must be 'layer' or 'z_mm'.")
        val = float(ev.get("value", 0))
        if not math.isfinite(val) or val <= 0:
            raise ValueError(f"Event #{idx + 1}: trigger value must be > 0.")
        if trig == "layer":
            layer_int = int(round(val))
            if layer_int < 1:
                raise ValueError(f"Event #{idx + 1}: layer number must be >= 1.")
            val = float(layer_int)
        action = str(ev.get("action") or "pause").strip().lower()
        param = str(ev.get("param") if ev.get("param") is not None else "")
        label = str(ev.get("label") or "").strip()[:60]
        gcode = _event_to_gcode(action, param, label, caps=caps)
        norm.append(
            {
                "trigger": trig,
                "value": val,
                "action": action,
                "param": param,
                "label": label,
                "gcode": gcode,
            }
        )
    norm.sort(key=lambda e: (0 if e["trigger"] == "layer" else 1, e["value"]))
    return norm


def _render_raw_event_gcode(ev: dict[str, Any], last_noz: int | None, last_bed: int | None) -> str:
    if ev.get("action") != "m600_swap":
        return str(ev["gcode"])
    lbl = re.sub(r"[\r\n;]+", " ", str(ev.get("label") or "")).strip()[:60]
    param_raw = str(ev.get("param") or "").strip()
    target_noz = int(round(float(param_raw))) if param_raw else last_noz
    lines = [f"M400 ; Filament Swap{(' - ' + lbl) if lbl else ''}"]
    if last_bed is not None and last_bed > 0:
        lines.append(f"M140 S{last_bed} ; keep bed warm during filament swap")
    lines.append("M600")
    if last_bed is not None and last_bed > 0:
        lines.append(f"M140 S{last_bed} ; restore bed temperature on resume")
    if target_noz is not None and target_noz > 0:
        lines.append(f"M104 S{target_noz} ; restore nozzle temperature on resume")
        lines.append(f"M109 S{target_noz} ; wait for nozzle temperature on resume")
    return "\n".join(lines)


def _inject_events_into_gcode_text(text: str, norm: list[dict[str, Any]]) -> tuple[str, int]:
    lines_in = text.splitlines()
    out_lines: list[str] = []
    fired: set[int] = set()
    cur_layer = 0
    zero_based_layers = False
    has_seen_marker = False
    has_moved_since_marker = False
    rel_xyz = False
    last_noz: int | None = None
    last_bed: int | None = None
    z_cmt_re = re.compile(r"^;\s*(?:Z_HEIGHT|Z):\s*([0-9]+(?:\.[0-9]+)?)", re.I)
    z_cmd_re = re.compile(r"^G[01]\s+.*\bZ([0-9]+(?:\.[0-9]+)?)", re.I)
    l_re = re.compile(r"^;\s*(?:LAYER:|layer num/total_layer_count:)\s*(\d+)", re.I)
    body_marker_re = re.compile(
        r"^;\s*(?:LAYER_CHANGE|CHANGE_LAYER|LAYER:|layer num/total_layer_count:|MACHINE_START_GCODE_END)",
        re.I,
    )
    end_marker_re = re.compile(r"^;\s*(?:MACHINE_END_GCODE_START|EXECUTABLE_BLOCK_END)", re.I)

    has_body_markers = any(body_marker_re.match(ln.strip()) for ln in lines_in)
    has_z_comments = any(z_cmt_re.match(ln.strip()) for ln in lines_in)
    in_print_body = not has_body_markers

    for ln in lines_in:
        out_lines.append(ln)
        s = ln.strip()
        low = s.lower()
        if s.startswith(";"):
            if end_marker_re.match(s):
                in_print_body = False
            elif body_marker_re.match(s):
                in_print_body = True
        if not s.startswith(";"):
            code_hdr = s.split(";", 1)[0].strip().upper()
            mn = re.search(r"\bM10[49]\s+S(\d+(?:\.\d+)?)", code_hdr)
            if mn and float(mn.group(1)) > 0:
                last_noz = int(round(float(mn.group(1))))
            mb = re.search(r"\bM1[49]0\s+S(\d+(?:\.\d+)?)", code_hdr)
            if mb and float(mb.group(1)) > 0:
                last_bed = int(round(float(mb.group(1))))
        if low.startswith("; layer_change") or low.startswith(";layer_change") or low.startswith("; change_layer") or low.startswith(";change_layer"):
            if not has_seen_marker or has_moved_since_marker:
                cur_layer += 1
                has_seen_marker = True
                has_moved_since_marker = False
                for i, ev in enumerate(norm):
                    if i not in fired and ev["trigger"] == "layer" and int(ev["value"]) == cur_layer:
                        out_lines.append(_render_raw_event_gcode(ev, last_noz, last_bed))
                        fired.add(i)
            continue
        ml = l_re.match(s)
        if ml:
            parsed_l = int(ml.group(1))
            is_cura_layer = low.startswith(";layer:")
            if is_cura_layer and parsed_l == 0:
                zero_based_layers = True
            eff_l = (parsed_l + 1) if (is_cura_layer and zero_based_layers) else parsed_l
            if eff_l != cur_layer:
                cur_layer = eff_l
                has_seen_marker = True
                has_moved_since_marker = False
            for i, ev in enumerate(norm):
                if i not in fired and ev["trigger"] == "layer" and int(ev["value"]) == cur_layer:
                    out_lines.append(_render_raw_event_gcode(ev, last_noz, last_bed))
                    fired.add(i)
            continue
        if not in_print_body:
            continue
        z_val: float | None = None
        if s.startswith(";"):
            mc = z_cmt_re.match(s)
            if mc:
                z_val = float(mc.group(1))
        else:
            code = s.split(";", 1)[0].strip().upper()
            if code.startswith("G91") and (len(code) == 3 or code[3].isspace()):
                rel_xyz = True
            elif code.startswith("G90") and (len(code) == 3 or code[3].isspace()):
                rel_xyz = False
            elif code.startswith("G0 ") or code.startswith("G1 "):
                has_moved_since_marker = True
                if not rel_xyz and not has_z_comments:
                    mg = z_cmd_re.match(code)
                    if mg:
                        z_val = float(mg.group(1))
        if z_val is not None:
            for i, ev in enumerate(norm):
                if i not in fired and ev["trigger"] == "z_mm" and z_val >= float(ev["value"]) - 1e-4:
                    out_lines.append(_render_raw_event_gcode(ev, last_noz, last_bed))
                    fired.add(i)

    return "\n".join(out_lines) + "\n", len(fired)


def inject_layer_events(
    raw_bytes: bytes,
    filename: str,
    events: list[dict[str, Any]],
    printer_profile: str = "",
) -> tuple[bytes, dict[str, Any]]:
    if not raw_bytes or not raw_bytes.strip():
        raise ValueError("Uploaded file is empty.")
    norm = normalize_layer_events(events, printer_profile=printer_profile)
    low_name = (filename or "print.3mf").lower()

    if low_name.endswith(".3mf"):
        tpl_lines = ["; === SpoolPilot v8.4 Multi-Layer Events ==="]
        for ev in norm:
            if ev["trigger"] == "layer":
                # Bambu Studio before_layer_change_gcode layer_num is 0-based
                tpl_lines.append(f"{{if layer_num == {max(0, int(ev['value']) - 1)}}}")
            else:
                z0 = round(float(ev["value"]), 2)
                tpl_lines.append(f"{{if layer_z >= {z0} && (layer_z - layer_height) < {z0}}}")
            tpl_lines.append(ev["gcode"])
            tpl_lines.append("{endif}")
        tpl_lines.append("; === End SpoolPilot Multi-Layer Events ===")
        tpl = "\n".join(tpl_lines)

        in_buf = io.BytesIO(raw_bytes)
        out_buf = io.BytesIO()
        patched_cfg = False
        patched_plates = 0
        total_fired_plates = 0
        plate_md5s: dict[str, str] = {}
        written_md5s: set[str] = set()
        with zipfile.ZipFile(in_buf, "r") as zin:
            names = zin.namelist()
            has_cfg = "Metadata/project_settings.config" in names
            plate_names = [n for n in names if n.startswith("Metadata/plate_") and n.endswith(".gcode")]
            prefer_gcode_plates = bool(plate_names) and (low_name.endswith(".gcode.3mf") or not has_cfg)
            if prefer_gcode_plates:
                patched_plate_bytes: dict[str, bytes] = {}
                for pn in plate_names:
                    txt = _read_zip_member_capped(zin, pn, _MAX_ZIP_META_BYTES).decode("utf-8", errors="replace")
                    new_txt, fired_cnt = _inject_events_into_gcode_text(txt, norm)
                    nb = new_txt.encode("utf-8")
                    patched_plate_bytes[pn] = nb
                    plate_md5s[pn + ".md5"] = hashlib.md5(nb).hexdigest().upper()
                    patched_plates += 1
                    total_fired_plates += fired_cnt
            with zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    lim = _MAX_ZIP_META_BYTES if item.filename.startswith("Metadata/") else _MAX_ZIP_MEMBER_BYTES
                    data = _read_zip_member_capped(zin, item, lim)
                    if prefer_gcode_plates and item.filename in patched_plate_bytes:
                        zout.writestr(item.filename, patched_plate_bytes[item.filename])
                        continue
                    if prefer_gcode_plates and item.filename in plate_md5s:
                        zout.writestr(item.filename, plate_md5s[item.filename].encode("ascii"))
                        written_md5s.add(item.filename)
                        continue
                    if (not prefer_gcode_plates) and item.filename == "Metadata/project_settings.config":
                        cfg = json.loads(data.decode("utf-8", errors="replace"))
                        if not isinstance(cfg, dict):
                            raise ValueError("Metadata/project_settings.config is not a valid JSON object.")
                        existing = str(cfg.get("before_layer_change_gcode") or "")
                        existing = re.sub(
                            r"; === SpoolPilot v8\.4 Multi-Layer Events.*?=== End SpoolPilot Multi-Layer Events ===\s*",
                            "",
                            existing,
                            flags=re.S,
                        ).rstrip()
                        cfg["before_layer_change_gcode"] = (existing + "\n" + tpl).lstrip()
                        diffs = cfg.get("different_settings_to_system")
                        if isinstance(diffs, list) and diffs:
                            last_d = str(diffs[-1] or "")
                            parts = [p for p in last_d.split(";") if p]
                            if "before_layer_change_gcode" not in parts:
                                parts.append("before_layer_change_gcode")
                                diffs[-1] = ";".join(parts)
                        data = json.dumps(cfg, indent=4, ensure_ascii=False).encode("utf-8")
                        zout.writestr(item.filename, data)
                        patched_cfg = True
                        continue
                    zout.writestr(item, data)
                if prefer_gcode_plates:
                    for md5_name, md5_hex in plate_md5s.items():
                        if md5_name not in written_md5s:
                            zout.writestr(md5_name, md5_hex.encode("ascii"))
        if not patched_cfg and patched_plates == 0:
            raise ValueError("Uploaded .3mf is missing both Metadata/project_settings.config and sliced Metadata/plate_*.gcode.")
        return out_buf.getvalue(), {
            "ok": True,
            "file_type": "gcode.3mf" if patched_plates else "3mf",
            "events_count": len(norm),
            "injected_events": total_fired_plates if patched_plates else len(norm),
            "events": norm,
            "injected_template": tpl if patched_cfg else "",
        }

    # Raw .gcode injection
    if b"\x00" in raw_bytes[:8192]:
        raise ValueError("Uploaded .gcode file appears to be binary, not text G-code.")
    text = raw_bytes.decode("utf-8", errors="replace")
    out_text, fired_cnt = _inject_events_into_gcode_text(text, norm)
    return out_text.encode("utf-8"), {
        "ok": True,
        "file_type": "gcode",
        "events_count": len(norm),
        "injected_events": fired_cnt,
        "events": norm,
    }
