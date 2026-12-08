"""SpoolPilot G-code Studio v8.4.0 — Deep G-code Layer X-Ray & 10-Rule Hardware Safety Inspector.

100% additive module — does not alter existing engine.py analyze_file().
Streams `.gcode` or `.gcode.3mf` (`Metadata/plate_*.gcode`) to extract per-layer thermal/fan/speed
timelines (for crisp inline SVG sparklines), pause/toolchange events, and 10 bilingual safety checks.
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any

PRINTER_VOLUMES: dict[str, tuple[float, float, float]] = {
    "a1_mini": (180.0, 180.0, 180.0),
    "a1": (256.0, 256.0, 256.0),
    "p1_x1": (256.0, 256.0, 256.0),
    "h2d": (350.0, 320.0, 325.0),
    "large_350": (350.0, 350.0, 350.0),
}

_RE_Z_COMMENT = re.compile(r"^;\s*Z_HEIGHT:\s*([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_LAYER_NUM = re.compile(r"^;\s*LAYER:\s*(\d+)", re.I)
_RE_NOZ = re.compile(r"^M10[49]\b.*\bS([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_BED = re.compile(r"^M1[49]0\b.*\bS([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_FAN = re.compile(r"^M106\b(?:\s+P1\b)?.*\bS([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_SPD = re.compile(r"^M220\b.*\bS([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_TOOL_T = re.compile(r"^T(\d+)\b")
_RE_M620_S = re.compile(r"^M620\s+S(\d+)", re.I)
_RE_M621_S = re.compile(r"^M621\s+S(\d+)", re.I)
_RE_G01 = re.compile(r"^G[01]\b(.*)$", re.I)
_RE_AXIS = re.compile(r"\b([XYZEF])(-?[0-9]+(?:\.[0-9]+)?)", re.I)
_RE_UNEXPANDED = re.compile(r"\{[a-z_][a-z0-9_\[\]]*\}|\[[a-z_][a-z0-9_]*\]", re.I)


def _extract_gcode_text(raw_bytes: bytes, filename: str) -> tuple[str, str]:
    low = (filename or "print.gcode").lower()
    if low.endswith(".3mf"):
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            gcodes = [n for n in zf.namelist() if n.lower().endswith(".gcode")]
            if not gcodes:
                raise ValueError("No sliced .gcode found inside .3mf (export a sliced .gcode.3mf from Bambu Studio / OrcaSlicer).")
            gcodes.sort()
            chosen = gcodes[0]
            return zf.read(chosen).decode("utf-8", errors="replace"), chosen
    return raw_bytes.decode("utf-8", errors="replace"), (filename or "print.gcode")


def inspect_gcode_layers(
    raw_bytes: bytes,
    filename: str = "print.gcode",
    printer_profile: str = "a1",
    max_points: int = 180,
) -> dict[str, Any]:
    """Inspect full G-code for per-layer profiles, events, and 10 hardware safety checks."""
    text, source_name = _extract_gcode_text(raw_bytes, filename)
    vol_x, vol_y, vol_z = PRINTER_VOLUMES.get(str(printer_profile or "a1").lower(), (256.0, 256.0, 256.0))

    cur_layer = 0
    cur_z = 0.0
    cur_noz = 0.0
    cur_bed = 0.0
    cur_fan = 0.0
    cur_spd = 100.0
    cur_tool = 0
    relative_e = False
    cur_e = 0.0
    in_ams_macro = False

    max_noz = 0.0
    max_bed = 0.0
    max_z = 0.0
    max_f = 0.0
    min_x, max_x = 9999.0, -9999.0
    min_y, max_y = 9999.0, -9999.0

    # Safety counters
    m190_r_lines: list[int] = []
    m620_cnt = 0
    m621_cnt = 0
    m622_cnt = 0
    m623_cnt = 0
    has_mesh_enable = False
    unexpanded_lines: list[int] = []
    cold_extrusion_lines: list[int] = []
    out_of_bounds_lines: list[int] = []
    extreme_retract_lines: list[int] = []
    speed_anomaly_lines: list[int] = []
    has_hidden_modifiers = False

    layer_snapshots: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    total_lines = 0

    def _record_layer() -> None:
        layer_snapshots.append(
            {
                "layer": cur_layer,
                "z_mm": round(cur_z, 2),
                "nozzle_c": round(cur_noz, 1),
                "bed_c": round(cur_bed, 1),
                "fan_pct": round(cur_fan, 1),
                "speed_pct": round(cur_spd, 1),
                "tool": cur_tool,
            }
        )

    for line_no, raw_ln in enumerate(text.splitlines(), start=1):
        total_lines = line_no
        s = raw_ln.strip()
        if not s:
            continue

        if s.startswith(";"):
            low_c = s.lower()
            if low_c.startswith("; layer_change") or low_c.startswith(";layer_change"):
                if cur_layer > 0 or cur_z > 0:
                    _record_layer()
                cur_layer += 1
            else:
                ml = _RE_LAYER_NUM.match(s)
                if ml:
                    if cur_layer > 0:
                        _record_layer()
                    cur_layer = int(ml.group(1))
                mz = _RE_Z_COMMENT.match(s)
                if mz:
                    cur_z = float(mz.group(1))
                    if cur_z > max_z:
                        max_z = cur_z
                if "modifier" in low_c and ("slow" in low_c or "speed" in low_c):
                    has_hidden_modifiers = True
            continue

        code = s.split(";", 1)[0].strip()
        if not code:
            continue

        # Rule 5: unexpanded slicer template placeholders in executable G-code
        if ("{" in code or "[" in code) and _RE_UNEXPANDED.search(code) and len(unexpanded_lines) < 5:
            unexpanded_lines.append(line_no)

        up = code.upper()
        if up.startswith("M83"):
            relative_e = True
            continue
        if up.startswith("M82"):
            relative_e = False
            continue
        if up.startswith("G92") and "E0" in up:
            cur_e = 0.0
            continue

        # Rule 1: Bambu HMS M190 R trap
        if up.startswith("M190") and re.search(r"\bR\d", up):
            if len(m190_r_lines) < 5:
                m190_r_lines.append(line_no)

        # Rule 2 & 3: M620/M621 & M622/M623 balance
        if up.startswith("M620") and not up.startswith("M620.1") and not up.startswith("M620.2") and not up.startswith("M620.3") and not up.startswith("M620.6"):
            m620_cnt += 1
            in_ams_macro = True
            mm = _RE_M620_S.match(up)
            if mm:
                slot = int(mm.group(1))
                if slot < 255:
                    cur_tool = slot
                    if len(events) < 80:
                        events.append({"line": line_no, "layer": cur_layer, "z_mm": round(cur_z, 2), "kind": "toolchange", "detail": f"AMS Load T{slot}"})
        elif up.startswith("M621"):
            m621_cnt += 1
            in_ams_macro = False
        elif up.startswith("M622"):
            m622_cnt += 1
        elif up.startswith("M623"):
            m623_cnt += 1
        elif up.startswith("G29.2") and "S1" in up:
            has_mesh_enable = True
        elif up.startswith("M400 U1") or up.startswith("M600") or up.startswith("M0") or up.startswith("PAUSE"):
            if len(events) < 80:
                events.append({"line": line_no, "layer": cur_layer, "z_mm": round(cur_z, 2), "kind": "pause", "detail": code[:42]})

        mt = _RE_TOOL_T.match(up)
        if mt and cur_layer > 0:
            cur_tool = int(mt.group(1))
            if len(events) < 80:
                events.append({"line": line_no, "layer": cur_layer, "z_mm": round(cur_z, 2), "kind": "toolchange", "detail": f"T{cur_tool}"})

        mn = _RE_NOZ.match(up)
        if mn:
            cur_noz = float(mn.group(1))
            if cur_noz > max_noz:
                max_noz = cur_noz
            continue
        mb = _RE_BED.match(up)
        if mb:
            cur_bed = float(mb.group(1))
            if cur_bed > max_bed:
                max_bed = cur_bed
            continue
        mf = _RE_FAN.match(up)
        if mf:
            if "P2" not in up and "P3" not in up:
                cur_fan = min(100.0, max(0.0, float(mf.group(1)) / 2.55))
            continue
        if up.startswith("M107"):
            cur_fan = 0.0
            continue
        ms = _RE_SPD.match(up)
        if ms:
            cur_spd = float(ms.group(1))
            continue

        mg = _RE_G01.match(up)
        if mg:
            args = mg.group(1)
            for ax, val_s in _RE_AXIS.findall(args):
                v = float(val_s)
                if ax == "X":
                    if cur_layer >= 1:
                        min_x = min(min_x, v)
                        max_x = max(max_x, v)
                        if (v < -5.0 or v > vol_x + 12.0) and len(out_of_bounds_lines) < 5:
                            out_of_bounds_lines.append(line_no)
                elif ax == "Y":
                    if cur_layer >= 1:
                        min_y = min(min_y, v)
                        max_y = max(max_y, v)
                        if (v < -15.0 or v > vol_y + 15.0) and len(out_of_bounds_lines) < 5:
                            out_of_bounds_lines.append(line_no)
                elif ax == "Z":
                    cur_z = v
                    if v > max_z:
                        max_z = v
                    if v > vol_z + 5.0 and len(out_of_bounds_lines) < 5:
                        out_of_bounds_lines.append(line_no)
                elif ax == "F":
                    if v > max_f:
                        max_f = v
                    if v > 60000.0 and len(speed_anomaly_lines) < 5:
                        speed_anomaly_lines.append(line_no)
                elif ax == "E":
                    delta_e = v if relative_e else (v - cur_e)
                    if not relative_e:
                        cur_e = v
                    if delta_e > 0.05 and 0.0 < cur_noz < 170.0 and cur_layer >= 1 and not in_ams_macro:
                        if len(cold_extrusion_lines) < 5:
                            cold_extrusion_lines.append(line_no)
                    if delta_e < -15.0 and cur_layer >= 1 and not in_ams_macro:
                        if len(extreme_retract_lines) < 5:
                            extreme_retract_lines.append(line_no)

    if cur_layer > 0 or max_noz > 0 or max_bed > 0:
        _record_layer()

    # Downsample timeline evenly to max_points for clean SVG charts
    if len(layer_snapshots) > max_points and max_points > 2:
        step = (len(layer_snapshots) - 1) / float(max_points - 1)
        timeline = [layer_snapshots[int(round(i * step))] for i in range(max_points)]
    else:
        timeline = layer_snapshots

    # Build 10-rule Safety Audit checklist
    checks: list[dict[str, Any]] = [
        {
            "id": "m190_r_hms",
            "status": "fail" if m190_r_lines else "ok",
            "title_en": "No Bambu HMS M190 R trap",
            "title_pl": "Brak błędu HMS Bambu (M190 R)",
            "detail_en": f"Found M190 R on line(s) {m190_r_lines} — causes HMS error on Bambu!" if m190_r_lines else "Safe: no M190 R commands.",
            "detail_pl": f"Wykryto M190 R w linii {m190_r_lines} — wywołuje błąd HMS na Bambu!" if m190_r_lines else "Bezpiecznie: brak M190 R.",
        },
        {
            "id": "m620_balance",
            "status": "warn" if m620_cnt != m621_cnt else "ok",
            "title_en": "Balanced AMS M620/M621 pairs",
            "title_pl": "Zbalansowane pary AMS M620/M621",
            "detail_en": f"M620={m620_cnt}, M621={m621_cnt}" + (" (mismatch!)" if m620_cnt != m621_cnt else ""),
            "detail_pl": f"M620={m620_cnt}, M621={m621_cnt}" + (" (niezgodność!)" if m620_cnt != m621_cnt else ""),
        },
        {
            "id": "m622_balance",
            "status": "fail" if m622_cnt != m623_cnt else "ok",
            "title_en": "Balanced M622/M623 conditional blocks",
            "title_pl": "Zbalansowane bloki warunkowe M622/M623",
            "detail_en": f"M622={m622_cnt}, M623={m623_cnt}",
            "detail_pl": f"M622={m622_cnt}, M623={m623_cnt}",
        },
        {
            "id": "bed_mesh",
            "status": "ok" if has_mesh_enable else "info",
            "title_en": "Bed Mesh Compensation (G29.2 S1)",
            "title_pl": "Kompensacja siatki stołu (G29.2 S1)",
            "detail_en": "Active (G29.2 S1 found)." if has_mesh_enable else "No explicit G29.2 S1 (normal for non-Bambu / minimal G-code).",
            "detail_pl": "Aktywna (wykryto G29.2 S1)." if has_mesh_enable else "Brak jawnego G29.2 S1 (norma dla plików spoza Bambu).",
        },
        {
            "id": "unexpanded_vars",
            "status": "fail" if unexpanded_lines else "ok",
            "title_en": "No unexpanded slicer placeholders",
            "title_pl": "Brak nierozwiniętych zmiennych slicera",
            "detail_en": f"Found raw placeholder on line(s) {unexpanded_lines}" if unexpanded_lines else "All template variables properly expanded.",
            "detail_pl": f"Wykryto surową zmienną w linii {unexpanded_lines}" if unexpanded_lines else "Wszystkie zmienne szablonu są rozwinięte.",
        },
        {
            "id": "thermal_limits",
            "status": "fail" if (max_noz > 300.0 or max_bed > 120.0) else "ok",
            "title_en": "Thermal Safety Limits (≤300°C / ≤120°C)",
            "title_pl": "Bezpieczne limity temperatur (≤300°C / ≤120°C)",
            "detail_en": f"Peak Nozzle: {max_noz:.0f}°C, Peak Bed: {max_bed:.0f}°C",
            "detail_pl": f"Maks. dysza: {max_noz:.0f}°C, Maks. stół: {max_bed:.0f}°C",
        },
        {
            "id": "cold_extrusion",
            "status": "warn" if cold_extrusion_lines else "ok",
            "title_en": "Cold Extrusion Guard (<170°C)",
            "title_pl": "Ochrona przed zimną ekstruzją (<170°C)",
            "detail_en": f"Extrusion with target <170°C at line(s) {cold_extrusion_lines}" if cold_extrusion_lines else "All print extrusions at safe melt temp.",
            "detail_pl": f"Ekstruzja poniżej 170°C w linii {cold_extrusion_lines}" if cold_extrusion_lines else "Wszystkie ruchy ekstruzji w bezpiecznej temp.",
        },
        {
            "id": "build_volume",
            "status": "warn" if out_of_bounds_lines else "ok",
            "title_en": f"Build Volume Bounds ({int(vol_x)}×{int(vol_y)}×{int(vol_z)} mm)",
            "title_pl": f"Pole robocze drukarki ({int(vol_x)}×{int(vol_y)}×{int(vol_z)} mm)",
            "detail_en": f"Out-of-bounds move at line(s) {out_of_bounds_lines}" if out_of_bounds_lines else f"Max Z: {max_z:.2f} mm — fits build volume.",
            "detail_pl": f"Ruch poza polem w linii {out_of_bounds_lines}" if out_of_bounds_lines else f"Maks. Z: {max_z:.2f} mm — mieści się na stole.",
        },
        {
            "id": "extreme_retract",
            "status": "warn" if extreme_retract_lines else "ok",
            "title_en": "Retraction Sanity (≤15 mm)",
            "title_pl": "Bezpieczna retrakcja (≤15 mm)",
            "detail_en": f"Retraction >15 mm at line(s) {extreme_retract_lines}" if extreme_retract_lines else "No excessive mid-print retractions.",
            "detail_pl": f"Retrakcja >15 mm w linii {extreme_retract_lines}" if extreme_retract_lines else "Brak nadmiernych retrakcji w trakcie druku.",
        },
        {
            "id": "speed_sanity",
            "status": "warn" if (speed_anomaly_lines or has_hidden_modifiers) else "ok",
            "title_en": "Feedrate & Speed Modifiers",
            "title_pl": "Prędkości posuwu i modyfikatory",
            "detail_en": f"Peak F={max_f:.0f} mm/min" + (" (high feedrate!)" if speed_anomaly_lines else ""),
            "detail_pl": f"Maks. posuw F={max_f:.0f} mm/min" + (" (bardzo wysoki!)" if speed_anomaly_lines else ""),
        },
    ]

    fails = sum(1 for c in checks if c["status"] == "fail")
    warns = sum(1 for c in checks if c["status"] == "warn")
    return {
        "ok": True,
        "source_name": source_name,
        "printer_profile": printer_profile,
        "summary": {
            "total_lines": total_lines,
            "total_layers": cur_layer,
            "max_z_mm": round(max_z, 2),
            "peak_nozzle_c": round(max_noz, 1),
            "peak_bed_c": round(max_bed, 1),
            "peak_speed_mm_s": round(max_f / 60.0, 1),
            "bounds_x": [round(min_x, 1), round(max_x, 1)] if min_x <= max_x else None,
            "bounds_y": [round(min_y, 1), round(max_y, 1)] if min_y <= max_y else None,
            "events_count": len(events),
            "safety_fails": fails,
            "safety_warns": warns,
            "safety_grade": "FAIL" if fails > 0 else ("WARN" if warns > 0 else "PASS"),
        },
        "checks": checks,
        "timeline": timeline,
        "events": events,
    }
