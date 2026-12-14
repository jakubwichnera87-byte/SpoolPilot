"""SpoolPilot G-code Studio v8.4.0 — Additive Calibration Tower Suite (PA K, Flow %, Speed %, Fan %).

100% additive module — does not alter existing engine.py generators.
Supports both Bambu Studio `.3mf` (`Metadata/project_settings.config` -> `before_layer_change_gcode`)
and raw `.gcode` files (injected cleanly at `; Z_HEIGHT:` / `;LAYER_CHANGE` transitions).
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import zipfile
from typing import Any

from .engine import _MAX_ZIP_MEMBER_BYTES, _MAX_ZIP_META_BYTES, _read_zip_member_capped

TOWER_MODES: dict[str, dict[str, Any]] = {
    "pa_k": {
        "name_en": "Pressure Advance (K-Factor)",
        "name_pl": "Pressure Advance (Współczynnik K)",
        "unit": "K",
        "min_val": 0.0,
        "max_val": 0.30,
        "default_start": 0.010,
        "default_end": 0.060,
        "default_step": 0.005,
        "decimals": 3,
    },
    "flow": {
        "name_en": "Flow Rate (%)",
        "name_pl": "Przepływ Flow (%)",
        "unit": "%",
        "min_val": 70.0,
        "max_val": 130.0,
        "default_start": 92.0,
        "default_end": 108.0,
        "default_step": 2.0,
        "decimals": 0,
    },
    "speed": {
        "name_en": "Print Speed / Feedrate (%)",
        "name_pl": "Prędkość druku (%)",
        "unit": "%",
        "min_val": 30.0,
        "max_val": 200.0,
        "default_start": 60.0,
        "default_end": 160.0,
        "default_step": 20.0,
        "decimals": 0,
    },
    "fan": {
        "name_en": "Part Cooling Fan (%)",
        "name_pl": "Wentylator chłodzenia (%)",
        "unit": "%",
        "min_val": 0.0,
        "max_val": 100.0,
        "default_start": 0.0,
        "default_end": 100.0,
        "default_step": 20.0,
        "decimals": 0,
    },
}


def _format_cmd(mode: str, val: float) -> tuple[str, str]:
    if mode == "pa_k":
        v = round(val, 4)
        return f"M900 K{v:.3f} L1000 M10", f"K = {v:.3f}"
    if mode == "flow":
        iv = int(round(val))
        return f"M221 S{iv}", f"{iv}%"
    if mode == "speed":
        iv = int(round(val))
        return f"M220 S{iv}", f"{iv}%"
    if mode == "fan":
        pct = max(0.0, min(100.0, float(val)))
        pwm = int(round(pct * 2.55))
        return f"M106 P1 S{pwm}", f"{int(round(pct))}% (S{pwm})"
    raise ValueError(f"Unsupported calibration tower mode: {mode}")


def build_tower_ruler(
    mode: str,
    start_val: float,
    end_val: float,
    step_val: float,
    step_height_mm: float = 5.0,
    base_height_mm: float = 1.0,
) -> list[dict[str, Any]]:
    mode_key = str(mode or "").strip().lower()
    if mode_key not in TOWER_MODES:
        raise ValueError(f"Unknown tower mode '{mode}'. Choose one of: {', '.join(TOWER_MODES)}")
    spec = TOWER_MODES[mode_key]
    for name, num in (
        ("start_val", start_val),
        ("end_val", end_val),
        ("step_val", step_val),
        ("step_height_mm", step_height_mm),
        ("base_height_mm", base_height_mm),
    ):
        if not math.isfinite(float(num)):
            raise ValueError(f"{name} must be a finite number")

    lo, hi = float(spec["min_val"]), float(spec["max_val"])
    if not (lo <= start_val <= hi) or not (lo <= end_val <= hi):
        raise ValueError(f"{mode_key} values must be between {lo} and {hi}")
    if step_val <= 0:
        raise ValueError("step_val must be > 0")
    if step_height_mm < 0.2 or step_height_mm > 100:
        raise ValueError("step_height_mm must be between 0.2 and 100 mm")
    if base_height_mm < 0 or base_height_mm > 100:
        raise ValueError("base_height_mm must be between 0 and 100 mm")

    direction = 1.0 if end_val >= start_val else -1.0
    delta = abs(end_val - start_val)
    n_steps = int(math.floor(delta / step_val + 1e-9)) + 1
    if n_steps > 25:
        raise ValueError(f"Too many tower steps ({n_steps} > 25). Increase step_val or narrow the range.")

    bands: list[dict[str, Any]] = []
    for idx in range(n_steps):
        val = start_val + direction * idx * step_val
        if direction > 0:
            val = min(end_val, val)
        else:
            val = max(end_val, val)
        z_from = round(base_height_mm + idx * step_height_mm, 2)
        z_to = round(base_height_mm + (idx + 1) * step_height_mm, 2)
        cmd, disp = _format_cmd(mode_key, val)
        bands.append(
            {
                "step": idx + 1,
                "z_from_mm": z_from,
                "z_to_mm": z_to,
                "value": round(val, 4),
                "display": disp,
                "gcode_cmd": cmd,
            }
        )
    return bands


def _build_bambu_layer_template(mode_key: str, bands: list[dict[str, Any]]) -> str:
    lines = [f"; === SpoolPilot v8.4 Calibration Tower ({mode_key.upper()}) ==="]
    for idx, b in enumerate(bands):
        kw = "if" if idx == 0 else "elsif"
        z0 = b["z_from_mm"]
        z1 = b["z_to_mm"]
        if idx == len(bands) - 1:
            cond = f"layer_z >= {z0}"
        else:
            cond = f"layer_z >= {z0} && layer_z < {z1}"
        lines.append(f"{{{kw} {cond}}}")
        lines.append(f"{b['gcode_cmd']} ; Step {b['step']}: {b['display']}")
    lines.append("{endif}")
    lines.append("; === End SpoolPilot Calibration Tower ===")
    return "\n".join(lines)


def _inject_tower_into_gcode_text(text: str, mode_key: str, bands: list[dict[str, Any]]) -> tuple[str, int]:
    lines = text.splitlines()
    out_lines: list[str] = []
    cur_band_idx = -1
    applied_steps = 0
    rel_xyz = False
    z_cmt_re = re.compile(r"^;\s*(?:Z_HEIGHT|Z):\s*([0-9]+(?:\.[0-9]+)?)", re.I)
    z_cmd_re = re.compile(r"^G[01]\s+.*\bZ([0-9]+(?:\.[0-9]+)?)", re.I)
    body_marker_re = re.compile(
        r"^;\s*(?:LAYER_CHANGE|CHANGE_LAYER|LAYER:|layer num/total_layer_count:|MACHINE_START_GCODE_END)",
        re.I,
    )
    end_marker_re = re.compile(r"^;\s*(?:MACHINE_END_GCODE_START|EXECUTABLE_BLOCK_END)", re.I)
    fan_p1_re = re.compile(r"^M106\b(?:\s+P1\b)?(?:\s+S\d+(?:\.\d+)?)?\s*$", re.I)

    has_body_markers = any(body_marker_re.match(ln.strip()) for ln in lines)
    has_z_comments = any(z_cmt_re.match(ln.strip()) for ln in lines)
    in_print_body = not has_body_markers

    for ln in lines:
        s = ln.strip()
        if s.startswith(";"):
            if end_marker_re.match(s):
                in_print_body = False
            elif body_marker_re.match(s):
                in_print_body = True

        # In Fan Tower mode, prevent slicer per-layer M106 P1 from clobbering the active tower band
        if mode_key == "fan" and in_print_body and cur_band_idx >= 0 and not s.startswith(";"):
            code_raw = s.split(";", 1)[0].strip().upper()
            if ("P2" not in code_raw and "P3" not in code_raw) and (fan_p1_re.match(code_raw) or code_raw.startswith("M107")):
                out_lines.append(f"; [SpoolPilot Fan Tower overridden] {ln}")
                continue

        out_lines.append(ln)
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
            elif not rel_xyz and not has_z_comments:
                mg = z_cmd_re.match(code)
                if mg:
                    z_val = float(mg.group(1))
        if z_val is not None:
            target_idx = -1
            for idx, b in enumerate(bands):
                if z_val >= b["z_from_mm"] - 1e-4:
                    target_idx = idx
            # Monotonic advancement prevents mid-layer Z-hop oscillation!
            if target_idx >= 0 and target_idx > cur_band_idx:
                b = bands[target_idx]
                out_lines.append(
                    f"{b['gcode_cmd']} ; SpoolPilot {mode_key.upper()} Tower Step {b['step']} (Z={z_val:.2f}mm -> {b['display']})"
                )
                cur_band_idx = target_idx
                applied_steps += 1

    return "\n".join(out_lines) + "\n", applied_steps


def inject_calibration_tower(
    raw_bytes: bytes,
    filename: str,
    mode: str,
    start_val: float,
    end_val: float,
    step_val: float,
    step_height_mm: float = 5.0,
    base_height_mm: float = 1.0,
) -> tuple[bytes, dict[str, Any]]:
    """Inject a PA K / Flow / Speed / Fan calibration tower into a `.3mf`, `.gcode.3mf`, or `.gcode` file."""
    if not raw_bytes or not raw_bytes.strip():
        raise ValueError("Uploaded file is empty.")
    mode_key = str(mode or "").strip().lower()
    bands = build_tower_ruler(
        mode=mode_key,
        start_val=float(start_val),
        end_val=float(end_val),
        step_val=float(step_val),
        step_height_mm=float(step_height_mm),
        base_height_mm=float(base_height_mm),
    )
    spec = TOWER_MODES[mode_key]
    low_name = (filename or "tower.3mf").lower()

    if low_name.endswith(".3mf"):
        tpl = _build_bambu_layer_template(mode_key, bands)
        in_buf = io.BytesIO(raw_bytes)
        out_buf = io.BytesIO()
        patched_cfg = False
        patched_plates = 0
        applied_total = 0
        plate_md5s: dict[str, str] = {}
        written_md5s: set[str] = set()
        with zipfile.ZipFile(in_buf, "r") as zin:
            names = zin.namelist()
            has_cfg = "Metadata/project_settings.config" in names
            plate_names = [n for n in names if n.startswith("Metadata/plate_") and n.endswith(".gcode")]
            prefer_gcode_plates = bool(plate_names) and (low_name.endswith(".gcode.3mf") or not has_cfg)
            patched_plate_bytes: dict[str, bytes] = {}
            if prefer_gcode_plates:
                for pn in plate_names:
                    txt = _read_zip_member_capped(zin, pn, _MAX_ZIP_META_BYTES).decode("utf-8", errors="replace")
                    new_txt, applied_cnt = _inject_tower_into_gcode_text(txt, mode_key, bands)
                    nb = new_txt.encode("utf-8")
                    patched_plate_bytes[pn] = nb
                    plate_md5s[pn + ".md5"] = hashlib.md5(nb).hexdigest().upper()
                    patched_plates += 1
                    applied_total += applied_cnt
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
                            r"; === SpoolPilot v8\.4 Calibration Tower.*?=== End SpoolPilot Calibration Tower ===\s*",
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
            "mode": mode_key,
            "mode_name_en": spec["name_en"],
            "mode_name_pl": spec["name_pl"],
            "file_type": "gcode.3mf" if patched_plates else "3mf",
            "steps_count": len(bands),
            "injected_transitions": applied_total if patched_plates else len(bands),
            "bands": bands,
            "injected_template": tpl if patched_cfg else "",
        }

    # Raw .gcode injection at Z height transitions
    if b"\x00" in raw_bytes[:8192]:
        raise ValueError("Uploaded .gcode file appears to be binary, not text G-code.")
    text = raw_bytes.decode("utf-8", errors="replace")
    out_text, applied_steps = _inject_tower_into_gcode_text(text, mode_key, bands)
    return out_text.encode("utf-8"), {
        "ok": True,
        "mode": mode_key,
        "mode_name_en": spec["name_en"],
        "mode_name_pl": spec["name_pl"],
        "file_type": "gcode",
        "steps_count": len(bands),
        "injected_transitions": applied_steps,
        "bands": bands,
    }
