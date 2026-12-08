"""SpoolPilot G-code Studio v8.4.0 — Multi-Layer Event Planner (Pauses, Swaps, Beeps, Speed/Temp/Fan).

100% additive module — does not alter existing engine.py generators.
Allows scheduling multiple distinct hardware actions at arbitrary Layer # or Z (mm) triggers
in both `.3mf` (`before_layer_change_gcode`) and raw `.gcode` files, with strict safety validation.
"""

from __future__ import annotations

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
            val = float(int(round(val)))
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


def inject_layer_events(
    raw_bytes: bytes,
    filename: str,
    events: list[dict[str, Any]],
) -> tuple[bytes, dict[str, Any]]:
    norm = normalize_layer_events(events)
    low_name = (filename or "print.3mf").lower()

    if low_name.endswith(".3mf"):
        tpl_lines = ["; === SpoolPilot v8.4 Multi-Layer Events ==="]
        for ev in norm:
            if ev["trigger"] == "layer":
                tpl_lines.append(f"{{if layer_num == {int(ev['value'])}}}")
            else:
                z0 = round(float(ev["value"]), 2)
                z1 = round(z0 + 0.25, 2)
                tpl_lines.append(f"{{if layer_z >= {z0} && layer_z < {z1}}}")
            tpl_lines.append(ev["gcode"])
            tpl_lines.append("{endif}")
        tpl_lines.append("; === End SpoolPilot Multi-Layer Events ===")
        tpl = "\n".join(tpl_lines)

        in_buf = io.BytesIO(raw_bytes)
        out_buf = io.BytesIO()
        patched = False
        with zipfile.ZipFile(in_buf, "r") as zin, zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "Metadata/project_settings.config":
                    cfg = json.loads(data.decode("utf-8", errors="replace"))
                    existing = str(cfg.get("before_layer_change_gcode") or "")
                    existing = re.sub(
                        r"; === SpoolPilot v8\.4 Multi-Layer Events.*?=== End SpoolPilot Multi-Layer Events ===\s*",
                        "",
                        existing,
                        flags=re.S,
                    ).rstrip()
                    cfg["before_layer_change_gcode"] = (existing + "\n" + tpl).lstrip()
                    data = json.dumps(cfg, indent=4, ensure_ascii=False).encode("utf-8")
                    patched = True
                zout.writestr(item, data)
        if not patched:
            raise ValueError("Uploaded .3mf is missing Metadata/project_settings.config.")
        return out_buf.getvalue(), {
            "ok": True,
            "file_type": "3mf",
            "events_count": len(norm),
            "injected_events": len(norm),
            "events": norm,
            "injected_template": tpl,
        }

    # Raw .gcode injection
    text = raw_bytes.decode("utf-8", errors="replace")
    out_lines: list[str] = []
    fired: set[int] = set()
    cur_layer = 0
    z_re = re.compile(r"^;\s*Z_HEIGHT:\s*([0-9]+(?:\.[0-9]+)?)|^G[01]\s+.*\bZ([0-9]+(?:\.[0-9]+)?)", re.I)
    l_re = re.compile(r"^;\s*LAYER:\s*(\d+)", re.I)

    for ln in text.splitlines():
        out_lines.append(ln)
        s = ln.strip()
        low = s.lower()
        if low.startswith("; layer_change") or low.startswith(";layer_change"):
            cur_layer += 1
            for i, ev in enumerate(norm):
                if i not in fired and ev["trigger"] == "layer" and int(ev["value"]) == cur_layer:
                    out_lines.append(ev["gcode"])
                    fired.add(i)
            continue
        ml = l_re.match(s)
        if ml:
            cur_layer = int(ml.group(1))
            for i, ev in enumerate(norm):
                if i not in fired and ev["trigger"] == "layer" and int(ev["value"]) == cur_layer:
                    out_lines.append(ev["gcode"])
                    fired.add(i)
            continue
        mz = z_re.match(s)
        if mz:
            z_val = float(mz.group(1) or mz.group(2))
            for i, ev in enumerate(norm):
                if i not in fired and ev["trigger"] == "z_mm" and z_val >= float(ev["value"]) - 1e-4:
                    out_lines.append(ev["gcode"])
                    fired.add(i)

    return ("\n".join(out_lines) + "\n").encode("utf-8"), {
        "ok": True,
        "file_type": "gcode",
        "events_count": len(norm),
        "injected_events": len(fired),
        "events": norm,
    }
