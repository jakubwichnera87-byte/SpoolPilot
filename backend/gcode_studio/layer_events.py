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

_FORBIDDEN_CUSTOM_RE = re.compile(r"\bM190\s+R|\bM502\b|\bM997\b|\bG28\b", re.I)


def _event_to_gcode(action: str, param: str, label: str) -> str:
    act = str(action or "").strip().lower()
    lbl = re.sub(r"[\r\n;]+", " ", str(label or "")).strip()[:60]
    cmt = f" ; SpoolPilot Event: {lbl}" if lbl else " ; SpoolPilot Layer Event"

    if act == "pause":
        return f"M400 U1{cmt}"
    if act == "m600_swap":
        return f"M400 U1 ; Filament Swap{(' - ' + lbl) if lbl else ''}\nM600"
    if act == "beep":
        return f"M1006 S1\nM1006 A52 B10 L70 C52 D10 M70 E52 F10 N70\nM1006 W{cmt}"
    if act == "nozzle_temp":
        val = float(param)
        if not math.isfinite(val) or not (160.0 <= val <= 300.0):
            raise ValueError("nozzle_temp must be between 160 and 300 °C")
        return f"M104 S{int(round(val))}{cmt}"
    if act == "bed_temp":
        val = float(param)
        if not math.isfinite(val) or not (0.0 <= val <= 120.0):
            raise ValueError("bed_temp must be between 0 and 120 °C")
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
        if _FORBIDDEN_CUSTOM_RE.search(clean):
            raise ValueError("Blocked unsafe custom G-code (M190 R / M502 / M997 / G28 mid-print).")
        return f"{clean}{cmt}"
    raise ValueError(f"Unsupported event action: {action}")


def normalize_layer_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(events, list) or not events:
        raise ValueError("Provide at least 1 layer event.")
    if len(events) > 30:
        raise ValueError("Maximum 30 layer events per file.")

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
        gcode = _event_to_gcode(action, param, label)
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


def _inject_events_into_gcode_text(text: str, norm: list[dict[str, Any]]) -> tuple[str, int]:
    out_lines: list[str] = []
    fired: set[int] = set()
    cur_layer = 0
    has_seen_marker = False
    has_moved_since_marker = False
    rel_xyz = False
    z_cmt_re = re.compile(r"^;\s*(?:Z_HEIGHT|Z):\s*([0-9]+(?:\.[0-9]+)?)", re.I)
    z_cmd_re = re.compile(r"^G[01]\s+.*\bZ([0-9]+(?:\.[0-9]+)?)", re.I)
    l_re = re.compile(r"^;\s*(?:LAYER:|layer num/total_layer_count:)\s*(\d+)", re.I)

    for ln in text.splitlines():
        out_lines.append(ln)
        s = ln.strip()
        low = s.lower()
        if low.startswith("; layer_change") or low.startswith(";layer_change") or low.startswith("; change_layer") or low.startswith(";change_layer"):
            if not has_seen_marker or has_moved_since_marker:
                cur_layer += 1
                has_seen_marker = True
                has_moved_since_marker = False
                for i, ev in enumerate(norm):
                    if i not in fired and ev["trigger"] == "layer" and int(ev["value"]) == cur_layer:
                        out_lines.append(ev["gcode"])
                        fired.add(i)
            continue
        ml = l_re.match(s)
        if ml:
            parsed_l = int(ml.group(1))
            if parsed_l != cur_layer:
                cur_layer = parsed_l
                has_seen_marker = True
                has_moved_since_marker = False
            for i, ev in enumerate(norm):
                if i not in fired and ev["trigger"] == "layer" and int(ev["value"]) == cur_layer:
                    out_lines.append(ev["gcode"])
                    fired.add(i)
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
                if not rel_xyz:
                    mg = z_cmd_re.match(code)
                    if mg:
                        z_val = float(mg.group(1))
        if z_val is not None:
            for i, ev in enumerate(norm):
                if i not in fired and ev["trigger"] == "z_mm" and z_val >= float(ev["value"]) - 1e-4:
                    out_lines.append(ev["gcode"])
                    fired.add(i)

    return "\n".join(out_lines) + "\n", len(fired)


def inject_layer_events(
    raw_bytes: bytes,
    filename: str,
    events: list[dict[str, Any]],
) -> tuple[bytes, dict[str, Any]]:
    if not raw_bytes or not raw_bytes.strip():
        raise ValueError("Uploaded file is empty.")
    norm = normalize_layer_events(events)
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
        with zipfile.ZipFile(in_buf, "r") as zin:
            names = zin.namelist()
            has_cfg = "Metadata/project_settings.config" in names
            plate_names = [n for n in names if n.startswith("Metadata/plate_") and n.endswith(".gcode")]
            prefer_gcode_plates = bool(plate_names) and (low_name.endswith(".gcode.3mf") or not has_cfg)
            if prefer_gcode_plates:
                patched_plate_bytes: dict[str, bytes] = {}
                for pn in plate_names:
                    txt = zin.read(pn).decode("utf-8", errors="replace")
                    new_txt, fired_cnt = _inject_events_into_gcode_text(txt, norm)
                    nb = new_txt.encode("utf-8")
                    patched_plate_bytes[pn] = nb
                    plate_md5s[pn + ".md5"] = hashlib.md5(nb).hexdigest().upper()
                    patched_plates += 1
                    total_fired_plates += fired_cnt
            with zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    data = zin.read(item.filename)
                    if prefer_gcode_plates and item.filename in patched_plate_bytes:
                        zout.writestr(item.filename, patched_plate_bytes[item.filename])
                        continue
                    if prefer_gcode_plates and item.filename in plate_md5s:
                        zout.writestr(item.filename, plate_md5s[item.filename].encode("ascii"))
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
