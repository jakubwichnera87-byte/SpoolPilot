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

from .engine import _MAX_ZIP_META_BYTES, _get_printer_thermal_caps, _read_zip_member_capped

PRINTER_VOLUMES: dict[str, tuple[float, float, float]] = {
    "a1_mini": (180.0, 180.0, 180.0),
    "a1m": (180.0, 180.0, 180.0),
    "a1": (256.0, 256.0, 256.0),
    "p1p": (256.0, 256.0, 250.0),
    "p1s": (256.0, 256.0, 250.0),
    "x1": (256.0, 256.0, 250.0),
    "x1c": (256.0, 256.0, 250.0),
    "x1e": (256.0, 256.0, 250.0),
    "p1_x1": (256.0, 256.0, 256.0),
    "h2d": (350.0, 320.0, 325.0),
    "h2d_laser": (350.0, 320.0, 325.0),
    "large_350": (350.0, 350.0, 350.0),
}


def _inspector_thermal_limits(printer_profile: str) -> tuple[float, float]:
    key = str(printer_profile or "a1").strip().lower()
    if key == "large_350":
        return 350.0, 120.0
    if key == "p1_x1":
        return 300.0, 110.0
    caps = _get_printer_thermal_caps(key.replace("_", " "))
    return float(caps["nozzle_max"]), float(caps["bed_max"])

_RE_Z_COMMENT = re.compile(r"^;\s*(?:Z_HEIGHT|Z):\s*([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_LAYER_NUM = re.compile(r"^;\s*LAYER:\s*(\d+)", re.I)
_RE_M622 = re.compile(r"^M622(?:\s|$)")
_RE_M623 = re.compile(r"^M623(?:\s|$)")
_RE_M0_PAUSE = re.compile(r"^(?:M400\s+U1|M600|M0|PAUSE)(?:\s|$)")
_RE_NOZ = re.compile(r"^M10[49]\b.*\bS([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_BED = re.compile(r"^M1[49]0\b.*\bS([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_FAN = re.compile(r"^M106\b(?:\s+P1\b)?.*\bS([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_SPD = re.compile(r"^M220\b.*\bS([0-9]+(?:\.[0-9]+)?)", re.I)
_RE_TOOL_T = re.compile(r"^T(\d+)\b")
_RE_M620_S = re.compile(r"^M620\s+S(\d+)", re.I)
_RE_M621_S = re.compile(r"^M621\s+S(\d+)", re.I)
_RE_G01 = re.compile(r"^G[01]\b(.*)$", re.I)
_RE_AXIS = re.compile(r"\b([XYZEF])(-?[0-9]+(?:\.[0-9]+)?)", re.I)
_RE_UNEXPANDED = re.compile(
    r"\{[a-z_][a-z0-9_\[\]]*\}|\[[a-z_][a-z0-9_]*\]"
    r"|\{[^}\n]*(?:\b(?:layer_num|layer_z|max_layer_z|nozzle_temperature|bed_temperature|curr_bed_type|filament_type|first_layer_|initial_extruder|print_sequence)\b|\b(?:if|elsif|else|endif)\b)[^}\n]*\}",
    re.I,
)


def _extract_gcode_text(raw_bytes: bytes, filename: str, plate_index: int | None = None) -> tuple[str, str]:
    if not raw_bytes or not raw_bytes.strip():
        raise ValueError("Uploaded file is empty.")
    low = (filename or "print.gcode").lower()
    if low.endswith(".3mf"):
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            gcodes = [n for n in zf.namelist() if n.lower().endswith(".gcode")]
            if not gcodes:
                raise ValueError("No sliced .gcode found inside .3mf (export a sliced .gcode.3mf from Bambu Studio / OrcaSlicer).")
            from .plates import selected_plate, sliced_plates
            numbers = sliced_plates(zf)
            plate = selected_plate(numbers, plate_index)
            chosen = numbers[plate] if plate is not None else sorted(gcodes)[0]
            txt = _read_zip_member_capped(zf, chosen, _MAX_ZIP_META_BYTES).decode("utf-8", errors="replace")
            if not txt.strip():
                raise ValueError("Sliced .gcode inside .3mf is empty.")
            return txt, chosen
    if b"\x00" in raw_bytes[:8192]:
        raise ValueError("Uploaded .gcode file appears to be binary, not text G-code.")
    return raw_bytes.decode("utf-8", errors="replace"), (filename or "print.gcode")


def inspect_gcode_layers(
    raw_bytes: bytes,
    filename: str = "print.gcode",
    printer_profile: str = "a1",
    max_points: int = 180,
    plate_index: int | None = None,
) -> dict[str, Any]:
    """Inspect full G-code for per-layer profiles, events, and 11 hardware safety checks."""
    text, source_name = _extract_gcode_text(raw_bytes, filename, plate_index)
    vol_x, vol_y, vol_z = PRINTER_VOLUMES.get(str(printer_profile or "a1").lower(), (256.0, 256.0, 256.0))
    noz_limit, bed_limit = _inspector_thermal_limits(printer_profile)

    cur_layer = 0
    cur_z = 0.0
    cur_noz = 0.0
    cur_bed = 0.0
    cur_fan = 0.0
    cur_spd = 100.0
    cur_tool = 0
    relative_e = False
    relative_xyz = False
    cur_e = 0.0
    in_ams_macro = False
    in_end_gcode = False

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
    m983_count = 0
    m984_count = 0
    flow_cal_forced = False
    flow_cal_has_retry = False
    has_start_working_m109 = False

    layer_snapshots: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    total_lines = 0
    has_moved_since_layer_marker = False
    has_seen_layer_marker = False
    zero_based_layers = False
    in_start_gcode = True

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
            if "machine_end_gcode_start" in low_c:
                in_end_gcode = True
                in_start_gcode = False
            elif "machine_start_gcode_end" in low_c:
                in_start_gcode = False
            elif "config_block_start" in low_c or "executable_block_end" in low_c:
                break
            if low_c.startswith("; layer_change") or low_c.startswith(";layer_change") or low_c.startswith("; change_layer") or low_c.startswith(";change_layer"):
                in_start_gcode = False
                if not has_seen_layer_marker or has_moved_since_layer_marker:
                    if cur_layer > 0 or cur_z > 0:
                        _record_layer()
                    cur_layer += 1
                    has_seen_layer_marker = True
                    has_moved_since_layer_marker = False
            else:
                ml = _RE_LAYER_NUM.match(s)
                if ml:
                    in_start_gcode = False
                    parsed_layer = int(ml.group(1))
                    is_cura_layer = low_c.startswith(";layer:")
                    if is_cura_layer and parsed_layer == 0:
                        zero_based_layers = True
                    eff_layer = (parsed_layer + 1) if (is_cura_layer and zero_based_layers) else parsed_layer
                    if eff_layer != cur_layer:
                        if cur_layer > 0 and has_moved_since_layer_marker:
                            _record_layer()
                        cur_layer = eff_layer
                        has_seen_layer_marker = True
                        has_moved_since_layer_marker = False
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
        if up.startswith("G91") and (len(up) == 3 or up[3].isspace()):
            relative_xyz = True
            continue
        if up.startswith("G90") and (len(up) == 3 or up[3].isspace()):
            relative_xyz = False
            continue
        if up.startswith("M83"):
            relative_e = True
            continue
        if up.startswith("M82"):
            relative_e = False
            continue
        if up.startswith("G92") and (len(up) == 3 or up[3].isspace()):
            mg92_e = re.search(r"\bE(-?[0-9]+(?:\.[0-9]+)?)", up)
            if mg92_e:
                cur_e = float(mg92_e.group(1))
            continue

        # Rule 11: M983/M984 Flow Dynamics Calibration & retry detection
        if cur_layer <= 1 and not in_end_gcode:
            if up == "M983" or up.startswith(("M983 ", "M983\t", "M983.1", "M983.3")):
                m983_count += 1
            elif up == "M984" or up.startswith(("M984 ", "M984\t")):
                m984_count += 1
            elif "SET_FLAG" in up and "EXTRUDE_CALI_FLAG=1" in up:
                flow_cal_forced = True
            elif "JUDGE_LAST_EXTRUDE_CALI_SUCCESS" in up:
                flow_cal_has_retry = True

        # Rule 1: Bambu HMS M190 R trap
        if up.startswith("M190") and re.search(r"\bR\d", up):
            if len(m190_r_lines) < 5:
                m190_r_lines.append(line_no)

        # Rule 2 & 3: M620 S / M621 S & exact M622 / M623 balance (exclude M620 M and M622.1)
        mm620 = _RE_M620_S.match(up)
        if mm620:
            m620_cnt += 1
            in_ams_macro = True
            slot = int(mm620.group(1))
            if slot < 255:
                cur_tool = slot
                if len(events) < 80:
                    events.append({"line": line_no, "layer": cur_layer, "z_mm": round(cur_z, 2), "kind": "toolchange", "detail": f"AMS Load T{slot}"})
        elif _RE_M621_S.match(up):
            m621_cnt += 1
            in_ams_macro = False
        elif _RE_M622.match(up):
            m622_cnt += 1
        elif _RE_M623.match(up):
            m623_cnt += 1
        elif up.startswith("G29.2") and "S1" in up:
            has_mesh_enable = True
        elif _RE_M0_PAUSE.match(up):
            if len(events) < 80:
                events.append({"line": line_no, "layer": cur_layer, "z_mm": round(cur_z, 2), "kind": "pause", "detail": code[:42]})

        mt = _RE_TOOL_T.match(up)
        if mt and cur_layer > 0 and not in_end_gcode:
            t_num = int(mt.group(1))
            if t_num < 255:
                cur_tool = t_num
                if len(events) < 80:
                    events.append({"line": line_no, "layer": cur_layer, "z_mm": round(cur_z, 2), "kind": "toolchange", "detail": f"T{cur_tool}"})

        mn = _RE_NOZ.match(up)
        if mn:
            cur_noz = float(mn.group(1))
            if up.startswith("M109") and cur_noz >= 175.0 and (in_start_gcode or cur_layer == 0) and not in_end_gcode:
                has_start_working_m109 = True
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
            has_moved_since_layer_marker = True
            args = mg.group(1)
            for ax, val_s in _RE_AXIS.findall(args):
                v = float(val_s)
                if ax == "X":
                    if cur_layer >= 1 and not relative_xyz and not in_end_gcode and not in_ams_macro:
                        min_x = min(min_x, v)
                        max_x = max(max_x, v)
                        if (v < -2.0 or v > vol_x + 2.0) and len(out_of_bounds_lines) < 5:
                            out_of_bounds_lines.append(line_no)
                elif ax == "Y":
                    if cur_layer >= 1 and not relative_xyz and not in_end_gcode and not in_ams_macro:
                        min_y = min(min_y, v)
                        max_y = max(max_y, v)
                        if (v < -2.0 or v > vol_y + 2.0) and len(out_of_bounds_lines) < 5:
                            out_of_bounds_lines.append(line_no)
                elif ax == "Z":
                    if relative_xyz:
                        cur_z = max(0.0, cur_z + v)
                    else:
                        cur_z = v
                    if cur_z > max_z:
                        max_z = cur_z
                    if cur_z > vol_z + 0.5 and len(out_of_bounds_lines) < 5:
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

    # Rule 11 summary for Flow Dynamics Calibration (M983/M984) & preheat safety
    has_bambu_flow_context = bool(
        has_mesh_enable
        or m620_cnt > 0
        or re.search(r"flow\s*(?:cal|dynamics)|m983|extrude_cali", text[:8000], re.I)
    )
    missing_heat_after_strip = (
        has_bambu_flow_context
        and (max_noz >= 175.0)
        and (not has_start_working_m109)
        and (cur_layer >= 1)
        and (m983_count == 0)
    )
    if missing_heat_after_strip:
        fc_status = "warn"
        fc_en = "Flow Cal OFF, but no explicit M109 ≥175°C wait detected before Layer 1 (verify nozzle heat wait!)."
        fc_pl = "Flow Cal wyłączone, ale brak jawnego M109 ≥175°C przed 1. warstwą (sprawdź grzanie dyszy!)."
    elif m983_count == 0:
        fc_status = "ok"
        fc_en = "Disabled (0× M983) — fast start, ~0.95 g less startup waste."
        fc_pl = "Wyłączona (0× M983) — szybki start i ok. 0,95 g mniej odpadu startowego."
    elif flow_cal_forced:
        fc_status = "info"
        fc_en = f"Forced via set_flag extrude_cali_flag=1 ({m983_count}× M983" + (", includes factory retry block)" if flow_cal_has_retry else ")")
        fc_pl = f"Wymuszona flagą extrude_cali_flag=1 ({m983_count}× M983" + (", zawiera fabryczny blok retry)" if flow_cal_has_retry else ")")
    else:
        fc_status = "ok"
        fc_en = f"Controlled by Bambu Studio checkbox ({m983_count}× M983" + (", includes factory retry M622 J0)" if flow_cal_has_retry else ")")
        fc_pl = f"Sterowana checkboxem w Bambu Studio ({m983_count}× M983" + (", zawiera fabryczny blok retry M622 J0)" if flow_cal_has_retry else ")")

    # Build 11-rule Safety Audit checklist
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
            "status": "fail" if (max_noz > noz_limit or max_bed > bed_limit) else "ok",
            "title_en": f"Thermal Safety Limits (≤{int(noz_limit)}°C / ≤{int(bed_limit)}°C)",
            "title_pl": f"Bezpieczne limity temperatur (≤{int(noz_limit)}°C / ≤{int(bed_limit)}°C)",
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
            "detail_en": f"Peak F={max_f:.0f} mm/min" + (" (high feedrate!)" if speed_anomaly_lines else "") + (" (slow speed modifier detected)" if has_hidden_modifiers else ""),
            "detail_pl": f"Maks. posuw F={max_f:.0f} mm/min" + (" (bardzo wysoki!)" if speed_anomaly_lines else "") + (" (wykryto modyfikator zwalniający)" if has_hidden_modifiers else ""),
        },
        {
            "id": "flow_cal_status",
            "status": fc_status,
            "title_en": "Flow Dynamics Calibration (M983/M984)",
            "title_pl": "Kalibracja przepływu Flow Dynamics (M983/M984)",
            "detail_en": fc_en,
            "detail_pl": fc_pl,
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
            "m983_count": m983_count,
            "flow_cal_forced": flow_cal_forced,
            "flow_cal_has_retry": flow_cal_has_retry,
            "safety_fails": fails,
            "safety_warns": warns,
            "safety_grade": "FAIL" if fails > 0 else ("WARN" if warns > 0 else "PASS"),
        },
        "checks": checks,
        "timeline": timeline,
        "events": events,
    }
