"""SpoolPilot G-code Studio v8.4.0 — Additive Calibration Tower Suite (PA K, Flow %, Speed %, Fan %).

100% additive module — does not alter existing engine.py generators.
Supports both Bambu Studio `.3mf` (`Metadata/project_settings.config` -> `before_layer_change_gcode`)
and raw `.gcode` files (injected cleanly at `; Z_HEIGHT:` / `;LAYER_CHANGE` transitions).
"""

from __future__ import annotations

import io
import json
import math
import re
import zipfile
from typing import Any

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
    if step_height_mm <= 0 or step_height_mm > 100:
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
    """Inject a PA K / Flow / Speed / Fan calibration tower into a `.3mf` or `.gcode` file."""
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
        with zipfile.ZipFile(in_buf, "r") as zin, zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "Metadata/project_settings.config":
                    cfg = json.loads(data.decode("utf-8", errors="replace"))
                    existing = str(cfg.get("before_layer_change_gcode") or "")
                    # Strip any previous SpoolPilot calibration block for idempotency
                    existing = re.sub(
                        r"; === SpoolPilot v8\.4 Calibration Tower.*?=== End SpoolPilot Calibration Tower ===\s*",
                        "",
                        existing,
                        flags=re.S,
                    ).rstrip()
                    cfg["before_layer_change_gcode"] = (existing + "\n" + tpl).lstrip()
                    data = json.dumps(cfg, indent=4, ensure_ascii=False).encode("utf-8")
                    patched_cfg = True
                zout.writestr(item, data)
        if not patched_cfg:
            raise ValueError("Uploaded .3mf is missing Metadata/project_settings.config (export from Bambu Studio / OrcaSlicer).")
        return out_buf.getvalue(), {
            "ok": True,
            "mode": mode_key,
            "mode_name_en": spec["name_en"],
            "mode_name_pl": spec["name_pl"],
            "file_type": "3mf",
            "steps_count": len(bands),
            "bands": bands,
            "injected_template": tpl,
        }

    # Raw .gcode injection at Z height transitions
    text = raw_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    out_lines: list[str] = []
    cur_band_idx = -1
    applied_steps = 0
    z_re = re.compile(r"^;\s*Z_HEIGHT:\s*([0-9]+(?:\.[0-9]+)?)|^G[01]\s+.*\bZ([0-9]+(?:\.[0-9]+)?)", re.I)

    for ln in lines:
        out_lines.append(ln)
        m = z_re.match(ln.strip())
        if m:
            z_val = float(m.group(1) or m.group(2))
            target_idx = -1
            for idx, b in enumerate(bands):
                if z_val >= b["z_from_mm"] - 1e-4:
                    target_idx = idx
            if target_idx >= 0 and target_idx != cur_band_idx:
                b = bands[target_idx]
                out_lines.append(
                    f"{b['gcode_cmd']} ; SpoolPilot v8.4 {mode_key.upper()} Tower Step {b['step']} (Z={z_val:.2f}mm -> {b['display']})"
                )
                cur_band_idx = target_idx
                applied_steps += 1

    out_bytes = ("\n".join(out_lines) + "\n").encode("utf-8")
    return out_bytes, {
        "ok": True,
        "mode": mode_key,
        "mode_name_en": spec["name_en"],
        "mode_name_pl": spec["name_pl"],
        "file_type": "gcode",
        "steps_count": len(bands),
        "injected_transitions": applied_steps,
        "bands": bands,
    }
