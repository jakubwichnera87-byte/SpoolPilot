"""
Bambu Lab Permanent G-code Wizard Engine
Builds custom Start / End / Before-Layer / Timelapse G-code from real Bambu Studio
system machine templates, validates hardware safety live, tests via Bambu CLI,
and saves directly as a permanent User Printer Profile in Bambu Studio.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import time
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .engine import (
    _ALL_BAMBU_COMPAT_BASES,
    _MAX_ZIP_MEMBER_BYTES,
    _MAX_ZIP_META_BYTES,
    BAMBU_EXE,
    ULTRA_START_GCODE_NO_AMS,
    build_ultra_start_no_ams,
    _get_all_slicer_user_dirs,
    _get_orca_slicer_root,
    _merge_diff_list,
    _read_zip_member_capped,
    _apply_anti_ooze_clean_tip,
    _apply_auto_eject,
    _apply_bed_heat_soak,
    _apply_cool_park_center,
    _apply_hybrid_cool_mqtt_markers,
    _apply_disable_abl,
    _apply_disable_ams_unload_end,
    _apply_disable_clump_detect,
    _apply_disable_flow_cal,
    _apply_disable_logo_lamp,
    _apply_disable_motor_noise_cancel,
    _apply_disable_plate_detect,
    _apply_disable_tangle,
    _apply_disable_vibration_sweep,
    _apply_end_lamp_blink,
    _apply_end_showcase_pose,
    _apply_keep_bed_warm,
    _apply_no_prime_line,
    _apply_parallel_preheat,
    _apply_present_print,
    _apply_short_prime_line,
    _apply_skip_nozzle_wipe,
    _apply_unified_post_cooling,
    _sanitize_end_gcode,
    _bed_cool_seconds_for_target,
    _detect_bambu_preset_version,
    _get_active_bambu_user_dir,
    _get_all_bambu_user_dirs,
    _get_bambu_exe,
    _get_bambu_studio_root,
    _mute_m1006,
    _replace_initial_flush,
    _replace_melody,
    _replace_start_melody,
    _sanitize_profile_filename,
    _write_bambu_info_file,
    _write_updated_info_preserve_cloud,
    delete_user_bambu_profile,
    get_bambu_profile_bed_type,
    set_bambu_profile_bed_type,
)
from .melodies import MELODY_SPECS, melody_key_from_label, scale_m1006_volume

WIZARD_MELODY_OPTIONS: List[str] = [
    "Fabryczna Bambu",
    "Cisza (Mute)",
] + [f"{sp['icon']} {sp['label']}" for sp in MELODY_SPECS.values()]


@dataclass
class WizardConfig:
    base_printer: str = "Bambu Lab A1 mini 0.4 nozzle"
    profile_name: str = "Bambu Lab A1 mini 0.4 nozzle - Moj Start"
    build_plate: str = "Textured PEI Plate (Teksturowana)"

    # Start G-code options
    ams_load: bool = True
    flush_amount: str = "25 mm (Poop Saver)"  # "100 mm (fabryczny)", "50 mm (połowa)", "25 mm (Poop Saver)", "10 mm (minimum)"
    start_sound: bool = False
    start_melody: str = "Cisza (Mute)"
    start_melody_volume: int = 100
    parallel_preheat: bool = True
    bed_heat_soak: bool = False
    vibration_sweep: bool = False
    nozzle_wipe: bool = False
    abl_mode: str = "checkbox"          # "checkbox", "skip", "force"
    flow_cal_mode: str = "skip"         # "checkbox", "skip", "force"
    prime_line: str = "short"           # "factory", "short", "none"
    pei_z_offset: str = "-0.02"         # "-0.04", "-0.02", "0.00", "+0.02", "+0.04"

    # Sensors & Extras
    tangle_detect: bool = True
    plate_detect: bool = True
    clump_detect: bool = False
    spaghetti_detect: bool = True
    motor_noise_cancel: bool = True
    logo_lamp: bool = True
    clear_timelapse: bool = False

    # End G-code & Speed
    end_sound: bool = True
    end_melody: str = "Fabryczna Bambu"
    end_melody_volume: int = 100
    ams_unload_end: bool = True
    anti_ooze_tip: bool = True
    end_bed_mode: str = "off"           # "off", "warm_55", "warm_70"
    wait_bed_cool: bool = False
    wait_bed_cool_temp: str = "39"      # "35", "39", "42", "45"
    wait_bed_cool_sec: int = 0          # 0 = auto from wait_bed_cool_temp, >0 = explicit fan blow seconds
    post_fan_cool_90s: bool = False
    slow_anneal_cooldown: bool = False
    cool_park_center: bool = False
    cool_target_temp: int = 35
    end_lamp_blink: bool = False
    end_showcase_pose: bool = False
    present_print: bool = True
    auto_eject: bool = False
    layer2_speed: str = "100%"          # "100%", "50%", "124%", "166%"

    # Z-Hop (Bambu Studio Printer / Extruder settings)
    z_hop_height: str = "factory"       # "factory", "0", "0.2", "0.4", "0.6", "0.8", "1.0", "1.2"
    z_hop_type: str = "factory"         # "factory", "Auto Lift", "Spiral Lift", "Slope Lift", "Normal Lift"
    z_hop_above: str = "0"              # "0", "0.16", "0.2", "0.4", "0.6", "1.0" (retract_lift_above mm)
    z_hop_below: str = "0"              # "0" = no upper limit, or positive mm (retract_lift_below mm)


WIZARD_TEMPLATES: Dict[str, WizardConfig] = {
    "☕ Codzienny Express (AMS)": WizardConfig(
        profile_name="Bambu Lab A1 mini 0.4 nozzle - Codzienny Express",
        ams_load=True,
        flush_amount="25 mm (Poop Saver)",
        start_sound=False,
        parallel_preheat=True,
        vibration_sweep=False,
        nozzle_wipe=False,
        abl_mode="checkbox",
        flow_cal_mode="skip",
        prime_line="short",
        pei_z_offset="-0.02",
        tangle_detect=True,
        plate_detect=True,
        clump_detect=False,
        spaghetti_detect=True,
        motor_noise_cancel=True,
        logo_lamp=True,
        clear_timelapse=False,
        end_sound=True,
        ams_unload_end=True,
        end_bed_mode="off",
        present_print=True,
        auto_eject=False,
        layer2_speed="100%",
    ),
    "🛡️ Fabryczny (Baza)": WizardConfig(
        profile_name="Bambu Lab A1 mini 0.4 nozzle - Wlasny",
        ams_load=True,
        flush_amount="100 mm (fabryczny)",
        start_sound=True,
        start_melody="Fabryczna Bambu",
        parallel_preheat=False,
        vibration_sweep=True,
        nozzle_wipe=True,
        abl_mode="checkbox",
        flow_cal_mode="checkbox",
        prime_line="factory",
        pei_z_offset="-0.02",
        tangle_detect=True,
        plate_detect=True,
        clump_detect=True,
        spaghetti_detect=True,
        motor_noise_cancel=True,
        logo_lamp=True,
        clear_timelapse=False,
        end_sound=True,
        ams_unload_end=True,
        end_bed_mode="off",
        present_print=False,
        auto_eject=False,
        layer2_speed="100%",
    ),
    "🌙 Nocny Cichy": WizardConfig(
        profile_name="Bambu Lab A1 mini 0.4 nozzle - Nocny Cichy",
        ams_load=True,
        flush_amount="25 mm (Poop Saver)",
        start_sound=False,
        parallel_preheat=True,
        vibration_sweep=False,
        nozzle_wipe=False,
        abl_mode="skip",
        flow_cal_mode="skip",
        prime_line="short",
        pei_z_offset="-0.02",
        tangle_detect=True,
        plate_detect=True,
        clump_detect=False,
        spaghetti_detect=True,
        motor_noise_cancel=True,
        logo_lamp=False,
        clear_timelapse=True,
        end_sound=False,
        end_melody="Cisza (Mute)",
        ams_unload_end=True,
        end_bed_mode="off",
        present_print=True,
        auto_eject=False,
        layer2_speed="50%",
    ),
    "🔁 Seryjny (Ten sam kolor)": WizardConfig(
        profile_name="Bambu Lab A1 mini 0.4 nozzle - Seryjny",
        ams_load=True,
        flush_amount="10 mm (minimum)",
        start_sound=False,
        parallel_preheat=True,
        vibration_sweep=False,
        nozzle_wipe=False,
        abl_mode="skip",
        flow_cal_mode="skip",
        prime_line="short",
        pei_z_offset="-0.02",
        tangle_detect=True,
        plate_detect=False,
        clump_detect=False,
        spaghetti_detect=True,
        motor_noise_cancel=True,
        logo_lamp=True,
        clear_timelapse=True,
        end_sound=True,
        ams_unload_end=False,
        end_bed_mode="warm_55",
        present_print=True,
        auto_eject=False,
        layer2_speed="100%",
    ),
    "❄️ PETG Safe (Czekaj 39°C)": WizardConfig(
        profile_name="Bambu Lab A1 mini 0.4 nozzle - PETG Chlodzenie 39C",
        ams_load=True,
        flush_amount="25 mm (Poop Saver)",
        start_sound=False,
        parallel_preheat=True,
        bed_heat_soak=False,
        vibration_sweep=False,
        nozzle_wipe=False,
        abl_mode="checkbox",
        flow_cal_mode="skip",
        prime_line="short",
        pei_z_offset="0.00",
        tangle_detect=True,
        plate_detect=True,
        clump_detect=False,
        spaghetti_detect=True,
        motor_noise_cancel=True,
        logo_lamp=True,
        clear_timelapse=False,
        end_sound=True,
        end_melody="🔔 Potrójne 'Pip-Pip-Pip'",
        ams_unload_end=True,
        end_bed_mode="off",
        wait_bed_cool=True,
        wait_bed_cool_temp="39",
        end_lamp_blink=True,
        present_print=True,
        auto_eject=False,
        layer2_speed="100%",
    ),
    "🫧 TPU / Szpula Zewnętrzna": WizardConfig(
        profile_name="Bambu Lab A1 mini 0.4 nozzle - TPU External",
        ams_load=True,
        flush_amount="25 mm (Poop Saver)",
        start_sound=False,
        parallel_preheat=True,
        bed_heat_soak=False,
        vibration_sweep=False,
        nozzle_wipe=False,
        abl_mode="checkbox",
        flow_cal_mode="skip",
        prime_line="short",
        pei_z_offset="0.00",
        tangle_detect=False,
        plate_detect=True,
        clump_detect=False,
        spaghetti_detect=True,
        motor_noise_cancel=True,
        logo_lamp=True,
        clear_timelapse=True,
        end_sound=True,
        ams_unload_end=False,
        anti_ooze_tip=True,
        end_bed_mode="off",
        wait_bed_cool=False,
        present_print=True,
        auto_eject=False,
        layer2_speed="100%",
        z_hop_height="0",
        z_hop_type="Auto Lift",
    ),
    "🧪 Nowa Płyta / Pełna Kalibracja": WizardConfig(
        profile_name="Bambu Lab A1 mini 0.4 nozzle - Pelna Kalibracja",
        ams_load=True,
        flush_amount="50 mm (połowa)",
        start_sound=True,
        start_melody="Fabryczna Bambu",
        parallel_preheat=False,
        bed_heat_soak=True,
        vibration_sweep=True,
        nozzle_wipe=True,
        abl_mode="force",
        flow_cal_mode="force",
        prime_line="factory",
        pei_z_offset="-0.02",
        tangle_detect=True,
        plate_detect=True,
        clump_detect=True,
        spaghetti_detect=True,
        motor_noise_cancel=True,
        logo_lamp=True,
        clear_timelapse=False,
        end_sound=True,
        ams_unload_end=True,
        anti_ooze_tip=True,
        end_bed_mode="off",
        present_print=True,
        auto_eject=False,
        layer2_speed="100%",
    ),
}


def _find_system_machine_dirs() -> List[Path]:
    dirs: List[Path] = []
    bs_root = _get_bambu_studio_root()
    if bs_root is not None:
        dirs.append(bs_root / "system" / "BBL" / "machine")
    orca_root = _get_orca_slicer_root()
    if orca_root is not None:
        dirs.append(orca_root / "system" / "BBL" / "machine")
    if not (os.environ.get("BAMBUSPOOL_STUDIO_APPDATA_DIR") or "").strip():
        exe = _get_bambu_exe()
        if exe is not None:
            dirs.append(exe.parent / "resources" / "profiles" / "BBL" / "machine")
    return [d for d in dirs if d.exists()]


def list_available_printers() -> List[str]:
    """Lists installed Bambu Studio / OrcaSlicer machine presets across ALL supported Bambu Lab printer models."""
    sys_dirs = _find_system_machine_dirs()
    found: List[str] = []
    preferred = [
        f"{m} {nz} nozzle"
        for m in _ALL_BAMBU_COMPAT_BASES
        for nz in ("0.4", "0.2", "0.6", "0.8")
    ]
    for name in preferred:
        if any((d / f"{name}.json").is_file() for d in sys_dirs):
            if name not in found:
                found.append(name)
    for d in sys_dirs:
        for p in sorted(d.glob("Bambu Lab * nozzle.json")):
            stem = p.stem
            if stem not in found:
                found.append(stem)
    return found or [f"{base} 0.4 nozzle" for base in _ALL_BAMBU_COMPAT_BASES]


def _validate_system_template_name(raw_name: str) -> str:
    name = str(raw_name or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name or ":" in name or name.startswith("."):
        raise ValueError(f"Nieprawidłowa nazwa szablonu drukarki: {raw_name!r}")
    return name


def load_printer_templates(base_printer: str) -> Dict[str, Any]:
    """Resolves machine JSON + included start/end/timelapse templates for any A1 / A1 mini preset safely."""
    safe_printer = _validate_system_template_name(base_printer)
    sys_dirs = _find_system_machine_dirs()
    if not sys_dirs:
        raise FileNotFoundError("Nie znaleziono katalogu systemowych profili drukarek Bambu Studio.")

    sys_m: Optional[Path] = None
    p_file: Optional[Path] = None
    for d in sys_dirs:
        cand = (d / f"{safe_printer}.json").resolve()
        if cand.is_relative_to(d.resolve()) and cand.is_file():
            sys_m = d
            p_file = cand
            break

    if p_file is None or sys_m is None:
        raise FileNotFoundError(f"Nie znaleziono szablonu systemowego dla drukarki '{safe_printer}'.")

    meta = json.loads(p_file.read_text(encoding="utf-8"))
    setting_id = meta.get("setting_id", "GM020")

    start_g = meta.get("machine_start_gcode", "")
    end_g = meta.get("machine_end_gcode", "")
    tl_g = meta.get("time_lapse_gcode", "")

    sys_m_resolved = sys_m.resolve()
    for inc in meta.get("include", []):
        if not isinstance(inc, str):
            continue
        try:
            safe_inc = _validate_system_template_name(inc)
        except ValueError:
            continue
        inc_p = (sys_m / f"{safe_inc}.json").resolve()
        if inc_p.is_relative_to(sys_m_resolved) and inc_p.is_file():
            inc_d = json.loads(inc_p.read_text(encoding="utf-8"))
            if "machine_start_gcode" in inc_d:
                start_g = inc_d["machine_start_gcode"]
            if "machine_end_gcode" in inc_d:
                end_g = inc_d["machine_end_gcode"]
            if "time_lapse_gcode" in inc_d:
                tl_g = inc_d["time_lapse_gcode"]

    # Fallback if nozzle variant inherits templates from 0.4 nozzle of the SAME printer family
    if not start_g:
        fallback = safe_printer
        for base_m in sorted(_ALL_BAMBU_COMPAT_BASES, key=len, reverse=True):
            if base_m.lower() in safe_printer.lower():
                fallback = f"{base_m} 0.4 nozzle"
                break
        if fallback != safe_printer:
            fb = load_printer_templates(fallback)
            start_g = start_g or fb["machine_start_gcode"]
            end_g = end_g or fb["machine_end_gcode"]
            tl_g = tl_g or fb["time_lapse_gcode"]

    return {
        "setting_id": setting_id,
        "machine_start_gcode": start_g,
        "machine_end_gcode": end_g,
        "time_lapse_gcode": tl_g,
    }


def _apply_custom_flush(start_gcode: str, flush_choice: str) -> Tuple[str, int]:
    """Adjusts initial AMS flush length cleanly at clog-safe F200 on both A1 mini and full A1."""
    if "100 mm" in flush_choice:
        return start_gcode, 0
    if "50 mm" in flush_choice:
        e1, e2, saved = 25, 25, 12
    elif "25 mm" in flush_choice:
        e1, e2, saved = 15, 10, 20
    else:  # 10 mm
        e1, e2, saved = 6, 4, 25

    g, hits = _replace_initial_flush(start_gcode, e1, e2, "Wizard")
    return g, saved if hits else 0


def _apply_exact_pei_offset(start_gcode: str, offset_str: str, build_plate: str = "Textured PEI Plate (Teksturowana)") -> str:
    val = float(offset_str)
    if not math.isfinite(val) or not (-0.15 <= val <= 0.15):
        raise ValueError(f"pei_z_offset out of safe range [-0.15, +0.15] mm: {offset_str!r}")
    safe_plate = re.sub(r"[\r\n{}[\]]+", " ", str(build_plate or "")).strip()[:80]
    is_textured = "textured pei" in safe_plate.lower()
    g29_line_pat = r"^\s*G29\.1\s+Z\{?\s*[+-]?0\.\d+\s*\}?.*$"
    g29_inline_pat = r"G29\.1\s+Z\{?\s*[+-]?0\.\d+\s*\}?"
    if abs(val) < 1e-6:
        g, _ = re.subn(
            g29_line_pat,
            lambda _m: f"; (Wizard) Build plate ({safe_plate}) Z-offset set to 0.00",
            start_gcode,
            flags=re.M,
        )
        return g
    formatted = f"{val:.2f}"
    if is_textured:
        g, n = re.subn(g29_inline_pat, f"G29.1 Z{{{formatted}}}", start_gcode)
        if n:
            return g
    else:
        # Non-Textured plate with custom Z-offset: apply unconditionally and remove Textured-only offset
        g, _ = re.subn(
            g29_line_pat,
            "; (Wizard) Replaced default Textured PEI offset",
            start_gcode,
            flags=re.M,
        )
        return g.rstrip() + f"\n; (Wizard) Custom Z-offset for {safe_plate}\nG29.1 Z{{{formatted}}}\n"
    return start_gcode + f"\n; (Wizard) Custom Z-offset\nG29.1 Z{{{formatted}}}\n"


def _build_synthetic_fallback_template(base_printer: str) -> Dict[str, Any]:
    """Built-in Bambu Lab A1/P1/X1/H2D baseline template used when Bambu Studio is not installed locally."""
    safe_name = _validate_system_template_name(base_printer)
    start_g = (
        f";===== Built-in SpoolPilot Fallback Template ({safe_name}) =====\n"
        "M1006 S1\n"
        "M1006 A0 B0 L100 C37 D10 M100 E37 F10 N100\n"
        "M1006 W\n"
        ";===== heatbed preheat =====\n"
        "M140 S[bed_temperature_initial_layer_single]\n"
        "M190 S[bed_temperature_initial_layer_single]\n"
        "M104 S140\n"
        "G28\n"
        "G29.2 S1\n"
        ";===== prepare print temperature and material =====\n"
        "M620 S[initial_no_support_extruder]A\n"
        "M109 S[nozzle_temperature_initial_layer]\n"
        "G92 E0\n"
        "G1 E50 F200\n"
        "M400\n"
        "G92 E0\n"
        "G1 E50 F200\n"
        "M621 S[initial_no_support_extruder]A\n"
        ";===== mech mode fast check =====\n"
        "M970.3 Q1 A7 B30 C80 H15 K0\n"
        ";===== auto bed leveling =====\n"
        "M622.1 S1\n"
        "M622 J1\n"
        "G29 A X0 Y0 I180 J180\n"
        "M623\n"
        ";===== extrude cali test =====\n"
        "M1002 judge_flag extrude_cali_flag\n"
        "M622 J1\n"
        "M109 S[nozzle_temperature_initial_layer]\n"
        "M983 F0.8 A0.3 H[nozzle_diameter]\n"
        "M106 P1 S178\n"
        "M400 S3\n"
        "M984 A0.1 E1 S1 F0.8 H[nozzle_diameter]\n"
        "M623\n"
        "M109 S[nozzle_temperature_initial_layer]\n"
        ";===== nozzle load line =====\n"
        "G90\n"
        "M83\n"
        "G1 X10 Y5 Z0.28 F3000\n"
        "G1 X100 E12 F1200\n"
        "G92 E0\n"
        ";===== Textured PEI Plate offset =====\n"
        "{if curr_bed_type==\"Textured PEI Plate\"}\n"
        "G29.1 Z{-0.02}\n"
        "{endif}\n"
    )
    end_g = (
        ";===== machine_end_gcode =====\n"
        "M400\n"
        "G92 E0\n"
        "G1 E-0.8 F1800\n"
        "M104 S0\n"
        "M140 S0\n"
        "M106 P1 S0\n"
        "M620 S255\n"
        "M621 S255\n"
        "G90\n"
        "G1 X175 Y175 F6000\n"
        "M1006 S1\n"
        "M1006 A0 B0 L100 C52 D10 M100 E52 F10 N100\n"
        "M1006 W\n"
        "M84\n"
    )
    tl_g = ";===== time_lapse_gcode =====\nM622.1 S1\nM622 J1\nM400 P300\nM971 S11 C10 O0\nM623\n"
    return {
        "setting_id": "GM020_FALLBACK",
        "machine_start_gcode": start_g,
        "machine_end_gcode": end_g,
        "time_lapse_gcode": tl_g,
        "fallback_template": True,
    }


def build_wizard_gcodes(
    cfg: WizardConfig,
    *,
    disable_ams_auto_unload: bool | None = None,
) -> Dict[str, Any]:
    """
    Generates Start, End, Before-Layer, and Timelapse G-code + live safety report
    + estimated seconds saved per print.
    """
    using_fallback = False
    try:
        tpl = load_printer_templates(cfg.base_printer)
    except FileNotFoundError:
        tpl = _build_synthetic_fallback_template(cfg.base_printer)
        using_fallback = True
    orig_start = tpl["machine_start_gcode"]
    orig_end = tpl["machine_end_gcode"]
    orig_tl = tpl["time_lapse_gcode"]
    eff_ams_unload_end = False if disable_ams_auto_unload is True else bool(cfg.ams_unload_end)

    start_g = orig_start
    end_g = orig_end
    tl_g = orig_tl
    layer_blocks: List[str] = []
    saved_sec = 0
    changes: List[str] = []

    # --- START G-CODE ---
    if not cfg.ams_load:
        start_g = build_ultra_start_no_ams(cfg.base_printer)
        saved_sec += 220
        changes.append("Tryb Ultra Start (BEZ ładowania AMS)")
        if cfg.pei_z_offset != "-0.02" or "Textured PEI" not in cfg.build_plate:
            start_g = _apply_exact_pei_offset(start_g, cfg.pei_z_offset, cfg.build_plate)
            changes.append(f"Płyta: {cfg.build_plate} (Z-offset {cfg.pei_z_offset} mm)")
    else:
        smkey = melody_key_from_label(cfg.start_melody)
        svol = max(5, min(100, int(cfg.start_melody_volume)))
        if smkey in MELODY_SPECS:
            start_g, note = _replace_start_melody(start_g, smkey, svol)
            changes.append(note)
        elif smkey == "mute" or (not cfg.start_sound and smkey in ("factory", "")):
            start_g, c = _mute_m1006(start_g)
            if c:
                saved_sec += 5
                changes.append("Melodia startowa OFF")
        else:
            # Factory Bambu start melody (or legacy start_sound=True)
            if svol < 100:
                start_g = scale_m1006_volume(start_g, svol)
                changes.append(f"Głośność melodii startowej: {svol}%")

        if cfg.flush_amount != "100 mm (fabryczny)":
            start_g, s = _apply_custom_flush(start_g, cfg.flush_amount)
            saved_sec += s
            changes.append(f"Flush startowy: {cfg.flush_amount}")

        if cfg.parallel_preheat:
            start_g, _ = _apply_parallel_preheat(start_g)
            saved_sec += 35
            changes.append("Grzanie równoległe ON")

        if cfg.bed_heat_soak:
            start_g, _ = _apply_bed_heat_soak(start_g, 120)
            changes.append("Wygrzewanie stołu Heat Soak (2 min)")

        if not cfg.vibration_sweep:
            start_g, _ = _apply_disable_vibration_sweep(start_g)
            saved_sec += 20
            changes.append("Test wibracji OFF")

        if not cfg.nozzle_wipe:
            start_g, _ = _apply_skip_nozzle_wipe(start_g)
            saved_sec += 70
            changes.append("Szorowanie dyszy OFF")

        if cfg.abl_mode == "skip":
            start_g, _ = _apply_disable_abl(start_g)
            saved_sec += 75
            changes.append("ABL G29 OFF (pewne G28 T145 + siatka G29.2 S1)")
        elif cfg.abl_mode == "force":
            from .engine import _force_m1002_flag
            start_g, _ = _force_m1002_flag(start_g, "g29_before_print_flag")
            changes.append("ABL G29 WYMUSZONY")

        if cfg.flow_cal_mode == "skip":
            start_g, _ = _apply_disable_flow_cal(start_g)
            saved_sec += 45
            changes.append("Kalibracja przepływu M983 OFF")
        elif cfg.flow_cal_mode == "force":
            from .engine import _force_m1002_flag
            start_g, _ = _force_m1002_flag(start_g, "extrude_cali_flag")
            changes.append("Kalibracja przepływu M983 WYMUSZONA")

        if cfg.prime_line == "short":
            start_g, _ = _apply_short_prime_line(start_g, base_printer=cfg.base_printer)
            saved_sec += 8
            changes.append("Krótka linia prime 35 mm")
        elif cfg.prime_line == "none":
            start_g, _ = _apply_no_prime_line(start_g)
            saved_sec += 12
            changes.append("Brak linii prime")

        if cfg.pei_z_offset != "-0.02" or "Textured PEI" not in cfg.build_plate:
            start_g = _apply_exact_pei_offset(start_g, cfg.pei_z_offset, cfg.build_plate)
            changes.append(f"Płyta: {cfg.build_plate} (Z-offset {cfg.pei_z_offset} mm)")

        if not cfg.tangle_detect:
            start_g, _ = _apply_disable_tangle(start_g)
            changes.append("Wykrywanie splątania OFF")

        if not cfg.plate_detect or "Zamiennik" in cfg.build_plate:
            start_g, _ = _apply_disable_plate_detect(start_g)
            saved_sec += 6
            changes.append("Wykrywanie płyty QR OFF")

        if not cfg.motor_noise_cancel:
            start_g, _ = _apply_disable_motor_noise_cancel(start_g)
            changes.append("Redukcja hałasu silników OFF")

        if not cfg.logo_lamp:
            start_g, _ = _apply_disable_logo_lamp(start_g)
            changes.append("Lampka głowicy OFF")

    # --- SENSORS IN TIMELAPSE / LAYER ---
    if cfg.clear_timelapse:
        tl_g = ""
        changes.append("Timelapse całkowicie wyłączony")
    elif not cfg.clump_detect:
        tl_g, _ = _apply_disable_clump_detect(tl_g)
        changes.append("Sprawdzanie zatorów (Clump G39.3) OFF")

    if not cfg.spaghetti_detect:
        layer_blocks.append("{if layer_num == 0}\nM981 S0 ; (Wizard) spaghetti detector off\n{endif}")
        changes.append("Wykrywanie spaghetti M981 OFF")

    if cfg.layer2_speed == "50%":
        layer_blocks.append("{if layer_num == 1}\nM220 S50 ; (Wizard) Silent 50% from layer 2\nM204 S4000\n{endif}")
        changes.append("Prędkość od 2. warstwy: 50% (Nocny)")
    elif cfg.layer2_speed == "124%":
        layer_blocks.append("{if layer_num == 1}\nM220 S124 ; (Wizard) Sport 124% from layer 2\n{endif}")
        changes.append("Prędkość od 2. warstwy: 124% (Sport)")
    elif cfg.layer2_speed == "166%":
        layer_blocks.append("{if layer_num == 1}\nM220 S166 ; (Wizard) Ludicrous 166% from layer 2\n{endif}")
        changes.append("Prędkość od 2. warstwy: 166% (Ludicrous)")

    before_layer_g = "\n".join(layer_blocks) + ("\n" if layer_blocks else "")

    # --- END G-CODE ---
    mkey = melody_key_from_label(cfg.end_melody)
    evol = max(5, min(100, int(cfg.end_melody_volume)))
    if mkey in MELODY_SPECS:
        end_g, note = _replace_melody(end_g, mkey, evol)
        changes.append(note)
    elif mkey == "mute" or (not cfg.end_sound and mkey in ("factory", "")):
        end_g, _ = _mute_m1006(end_g)
        changes.append("Melodia końcowa OFF")
    elif evol < 100:
        end_g = scale_m1006_volume(end_g, evol)
        changes.append(f"Głośność melodii końcowej: {evol}%")

    if not eff_ams_unload_end:
        end_g, _ = _apply_disable_ams_unload_end(end_g)
        saved_sec += 25
        changes.append("Bez cofania filamentu do AMS")

    if cfg.anti_ooze_tip:
        end_g, ao_notes = _apply_anti_ooze_clean_tip(end_g, base_printer=cfg.base_printer)
        changes.append("Anty-nitka: czyszczenie końcówki dyszy na szczotce po druku")

    hybrid_dual_cool = bool(cfg.cool_park_center and (cfg.wait_bed_cool or cfg.post_fan_cool_90s) and not cfg.auto_eject)
    use_live_mqtt_sweep = bool(cfg.cool_park_center and not cfg.auto_eject and not hybrid_dual_cool)
    has_timed_cool = bool((cfg.wait_bed_cool or cfg.post_fan_cool_90s) and not use_live_mqtt_sweep)
    has_any_cool = bool(has_timed_cool or cfg.slow_anneal_cooldown)
    if cfg.end_bed_mode == "warm_55" and not has_any_cool and not use_live_mqtt_sweep and not hybrid_dual_cool and not cfg.auto_eject:
        end_g, _ = _apply_keep_bed_warm(end_g, 55)
        changes.append("Stół po druku: 55°C")
    elif cfg.end_bed_mode == "warm_70" and not has_any_cool and not use_live_mqtt_sweep and not hybrid_dual_cool and not cfg.auto_eject:
        end_g, _ = _apply_keep_bed_warm(end_g, 70)
        changes.append("Stół po druku: 70°C")

    # Unified single-motion post-print cooling (ZERO double up-down dance, ZERO M190 R!)
    prior_cool_sec = 0
    if has_any_cool:
        if use_live_mqtt_sweep and cfg.slow_anneal_cooldown:
            # Anti-Warp 2-min 55C hold ONLY — live MQTT sweep handles the active cooling right after!
            anneal_block = (
                "\n; (Preset) Anti-Warp 55C Hold (2 min) before Live MQTT Cooling Sweep\n"
                "M400\nM104 S0\nM106 P1 S0\nM140 S55\nG4 S120\nM140 S0\n"
            )
            from .engine import _inject_before_finish_sound_or_m18
            end_g = _inject_before_finish_sound_or_m18(end_g, anneal_block)
            changes.append("Stopniowe wygrzewanie Anti-Warp (55°C przez 2 min przed omiataniem LAN MQTT)")
        else:
            t_cool: Optional[int] = None
            exp_sec: Optional[int] = None
            turbo_sec = 90 if cfg.post_fan_cool_90s else 0
            if cfg.wait_bed_cool:
                raw_mode = str(cfg.wait_bed_cool_temp or "39").strip().lower()
                if raw_mode in ("90s", "turbo90", "quick90"):
                    turbo_sec = max(turbo_sec, 90)
                else:
                    try:
                        t_cool = max(25, min(60, int(raw_mode)))
                    except ValueError:
                        t_cool = 39
                if cfg.wait_bed_cool_sec and int(cfg.wait_bed_cool_sec) > 0:
                    exp_sec = max(15, min(1800, int(cfg.wait_bed_cool_sec)))
            if exp_sec is not None:
                prior_cool_sec = max(prior_cool_sec, exp_sec)
            elif t_cool is not None:
                prior_cool_sec = max(prior_cool_sec, _bed_cool_seconds_for_target(t_cool))
            elif turbo_sec > 0:
                prior_cool_sec = max(prior_cool_sec, turbo_sec)

            end_g, c_notes = _apply_unified_post_cooling(
                end_g,
                wait_bed_temp=t_cool,
                turbo_fan_sec=turbo_sec,
                slow_anneal=cfg.slow_anneal_cooldown,
                explicit_cool_sec=exp_sec,
                base_printer=cfg.base_printer,
            )
            changes.extend(c_notes)

    if cfg.end_lamp_blink:
        end_g, _ = _apply_end_lamp_blink(end_g, 3)
        changes.append("Sygnał wizualny: 3× mrugnięcie LED (MQTT A1/A1 mini/P1S + M960 X1C)")

    if hybrid_dual_cool:
        end_g, hyb_notes = _apply_hybrid_cool_mqtt_markers(
            end_g,
            base_printer=cfg.base_printer,
            target_temp=cfg.cool_target_temp,
        )
        changes.extend(hyb_notes)
    elif use_live_mqtt_sweep:
        end_g, cp_notes = _apply_cool_park_center(
            end_g,
            is_raw_gcode=False,
            base_printer=cfg.base_printer,
            target_temp=cfg.cool_target_temp,
        )
        changes.extend(cp_notes)
    elif cfg.end_showcase_pose and not cfg.auto_eject:
        end_g, _ = _apply_end_showcase_pose(end_g, base_printer=cfg.base_printer)
        changes.append("Poza Foto / Podgląd (Y180 + lampka ON)")
    elif cfg.present_print and not cfg.auto_eject:
        end_g, _ = _apply_present_print(end_g, base_printer=cfg.base_printer)
        changes.append("Prezentacja wydruku")

    if cfg.auto_eject:
        end_g, ej_notes = _apply_auto_eject(
            end_g,
            is_raw_gcode=False,
            base_printer=cfg.base_printer,
            prior_cool_sec=prior_cool_sec,
        )
        changes.extend(ej_notes)

    end_g = _sanitize_end_gcode(end_g, base_printer=cfg.base_printer)

    # --- Z-HOP / EXTRUDER MACHINE OVERRIDES ---
    machine_overrides, zhop_changes = _build_wizard_machine_overrides(cfg)
    changes.extend(zhop_changes)

    # --- LIVE SAFETY CHECK ---
    from .engine import _has_working_nozzle_m109
    safety_warnings: List[str] = []
    m620 = len(re.findall(r"^\s*M620\s+S", start_g, flags=re.M))
    m621 = len(re.findall(r"^\s*M621\s+S", start_g, flags=re.M))
    m622 = len(re.findall(r"^\s*M622\s+[JS]", start_g, flags=re.M))
    m623 = len(re.findall(r"^\s*M623\b", start_g, flags=re.M))
    tl_622 = len(re.findall(r"^\s*M622\s+[JS]", tl_g, flags=re.M))
    tl_623 = len(re.findall(r"^\s*M623\b", tl_g, flags=re.M))
    nozzle_heat_ok = _has_working_nozzle_m109(start_g)
    has_m983 = bool(re.search(r"^\s*M983\b", start_g, flags=re.M))
    flow_cal_forced = bool(re.search(r"^\s*M1002\s+set_flag\s+extrude_cali_flag=1\b", start_g, flags=re.M))
    flow_cal_has_retry = bool(re.search(r"judge_last_extrude_cali_success", start_g))
    flow_cal_status = "disabled" if not has_m983 else ("forced" if flow_cal_forced else "checkbox")

    if m620 != m621:
        safety_warnings.append(f"Niezbalansowane M620({m620})/M621({m621})")
    if m622 != m623:
        safety_warnings.append(f"Niezbalansowane M622({m622})/M623({m623}) w Start")
    if tl_622 != tl_623:
        safety_warnings.append(f"Niezbalansowane M622({tl_622})/M623({tl_623}) w Timelapse")
    if "G29.2 S1" not in start_g:
        safety_warnings.append("Brak G29.2 S1 (siatka stołu)!")
    if not nozzle_heat_ok:
        safety_warnings.append("Brak jawnego czekania na grzanie dyszy M109 (≥175°C) w Start G-code!")
    if re.search(r"^\s*M190\s+R\d+", start_g + "\n" + end_g, flags=re.M):
        safety_warnings.append("Wykryto M190 R (wywołuje błąd HMS limitu stołu na A1 mini!)")
    if not cfg.ams_load:
        safety_warnings.append("UWAGA: Ładowanie AMS jest wyłączone!")
    if not eff_ams_unload_end:
        safety_warnings.append("Uwaga: Filament zostanie w głowicy po wydruku (przed zmianą użyj Unload)")
    if cfg.auto_eject:
        safety_warnings.append("Uwaga: Auto-Eject tylko dla małych modeli na Textured PEI!")
    if cfg.prime_line == "none" and cfg.ams_load:
        safety_warnings.append("Uwaga: Brak linii prime — po zmianie filamentu pierwsze milimetry 1. warstwy mogą mieć niedolewanie.")

    from .profile_editor import audit_profile
    gcode_audit = audit_profile(
        "machine",
        {"name": cfg.profile_name, "inherits": cfg.base_printer},
        {
            "machine_start_gcode": start_g,
            "machine_end_gcode": end_g,
            "time_lapse_gcode": tl_g,
            "before_layer_change_gcode": before_layer_g,
        },
    )
    for iss in gcode_audit.get("issues", []):
        if iss.get("code") in ("a1m_x_bounds", "a1m_y_bounds", "a1m_z_bounds", "a1m_bed_temp_limit", "a1m_nozzle_temp_limit", "duplicate_preset_block", "duplicate_melody", "duplicate_z_offset", "template_if_unbalanced"):
            msg_pl = str(iss.get("message_pl") or "")
            if msg_pl and msg_pl not in safety_warnings:
                safety_warnings.append(msg_pl)

    # Estimate startup filament saved per print (g) vs stock Bambu start
    est_waste_saved_g = 0.0
    if not cfg.ams_load:
        est_waste_saved_g = 1.25
    else:
        if "50 mm" in cfg.flush_amount:
            est_waste_saved_g += 0.15
        elif "25 mm" in cfg.flush_amount:
            est_waste_saved_g += 0.22
        elif "10 mm" in cfg.flush_amount:
            est_waste_saved_g += 0.27
        if cfg.flow_cal_mode == "skip":
            est_waste_saved_g += 0.95
        if cfg.prime_line == "short":
            est_waste_saved_g += 0.08
        elif cfg.prime_line == "none":
            est_waste_saved_g += 0.12
    est_waste_saved_g = round(est_waste_saved_g, 2)

    return {
        "base_setting_id": tpl["setting_id"],
        "machine_start_gcode": start_g,
        "machine_end_gcode": end_g,
        "time_lapse_gcode": tl_g,
        "before_layer_change_gcode": before_layer_g,
        "machine_overrides": machine_overrides,
        "orig_start": orig_start,
        "orig_end": orig_end,
        "orig_tl": orig_tl,
        "saved_sec": saved_sec,
        "est_waste_saved_g": est_waste_saved_g,
        "changes": changes,
        "safety_warnings": safety_warnings,
        "ams_ok": m620 >= 1 and m620 == m621,
        "balance_ok": (m620 == m621) and (m622 == m623) and (tl_622 == tl_623),
        "mesh_ok": "G29.2 S1" in start_g,
        "nozzle_heat_ok": nozzle_heat_ok,
        "flow_cal_status": flow_cal_status,
        "flow_cal_has_retry": flow_cal_has_retry,
        "fallback_template": using_fallback,
        "audit": gcode_audit,
    }


_VALID_ZHOP_TYPES = ("Auto Lift", "Spiral Lift", "Slope Lift", "Normal Lift")


def _fmt_mm_opt(raw: Any, lo: float, hi: float) -> Optional[str]:
    s = str(raw if raw is not None else "").strip().replace(",", ".")
    if not s or s.lower() == "factory":
        return None
    try:
        v = float(s)
    except (ValueError, TypeError):
        return None
    if not math.isfinite(v):
        return None
    v = max(lo, min(hi, round(v, 2)))
    return "0" if v == 0.0 else f"{v:g}"


def _build_wizard_machine_overrides(cfg: WizardConfig) -> Tuple[Dict[str, Any], List[str]]:
    """Builds Bambu Studio printer JSON Z-hop overrides and human-readable summary lines."""
    ov: Dict[str, Any] = {}
    notes: List[str] = []

    zh_str = _fmt_mm_opt(cfg.z_hop_height, 0.0, 2.0)
    ztype = str(cfg.z_hop_type or "factory").strip()
    above_str = _fmt_mm_opt(cfg.z_hop_above, 0.0, 50.0) or "0"
    below_str = _fmt_mm_opt(cfg.z_hop_below, 0.0, 350.0) or "0"

    ext_n = 2 if "h2d" in str(cfg.base_printer or "").lower() else 1
    if zh_str is not None:
        ov["z_hop"] = [zh_str] * ext_n
    if zh_str == "0":
        notes.append("Z-Hop: OFF (0 mm — szybki przejazd bez podskoków)")
        return ov, notes

    if ztype in _VALID_ZHOP_TYPES:
        ov["z_hop_types"] = [ztype] * ext_n
    if above_str != "0":
        ov["retract_lift_above"] = [above_str] * ext_n
    if below_str != "0":
        ov["retract_lift_below"] = [below_str] * ext_n

    if ov:
        parts = []
        if "z_hop" in ov:
            parts.append(f"{ov['z_hop'][0]} mm")
        if "z_hop_types" in ov:
            parts.append(ov["z_hop_types"][0])
        if "retract_lift_above" in ov:
            parts.append(f"powyżej {ov['retract_lift_above'][0]} mm")
        if "retract_lift_below" in ov:
            parts.append(f"poniżej {ov['retract_lift_below'][0]} mm")
        notes.append(f"Z-Hop: {', '.join(parts)}")
    return ov, notes


def _encode_wizard_state_comment(cfg: WizardConfig) -> str:
    """
    Encodes WizardConfig as pure ASCII URL-safe Base64 (ZERO curly/square braces!).
    Bambu Studio's G-code PlaceholderParser parses '{...}' even inside ';' comments,
    so raw JSON in comments causes 'Expecting tag literal-char' — Base64 is 100% safe.
    """
    raw = json.dumps(asdict(cfg), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii")
    return f"; @WIZARD_STATE_B64 {b64}"


def _strip_wizard_state_comments(gcode: str) -> str:
    cleaned = re.sub(r"\n?;\s*@WIZARD_STATE_B64\s+[A-Za-z0-9_\-=]+\s*", "", gcode)
    cleaned = re.sub(r"\n?;\s*@WIZARD_STATE\s+\{[^\n]*\}\s*", "", cleaned)
    return cleaned.rstrip()


def _decode_wizard_state_comment(gcode: str) -> Optional[Dict[str, Any]]:
    m_b64 = re.search(r";\s*@WIZARD_STATE_B64\s+([A-Za-z0-9_\-=]+)", gcode)
    if m_b64:
        try:
            raw = base64.urlsafe_b64decode(m_b64.group(1).encode("ascii"))
            return json.loads(raw.decode("utf-8"))
        except Exception:
            pass
    m_legacy = re.search(r";\s*@WIZARD_STATE\s+(\{[^\n]*\})", gcode)
    if m_legacy:
        try:
            return json.loads(m_legacy.group(1))
        except Exception:
            pass
    return None


def _bambu_bed_name_to_wizard_label(bambu_bed: str, plate_detect_off: bool = False) -> str:
    if bambu_bed == "Supertack Plate":
        return "Bambu Cool Plate SuperTack"
    if bambu_bed == "Cool Plate":
        return "Bambu Cool Plate"
    if bambu_bed == "High Temp Plate":
        if plate_detect_off:
            return "Zamiennik PEO / PEY / Holo (Bez QR)"
        return "Smooth PEI / High Temp Plate (Gładka)"
    return "Textured PEI Plate (Teksturowana)"


def save_wizard_profile_to_bambu(
    cfg: WizardConfig,
    override_gcodes: Optional[Dict[str, str]] = None,
    editing_path: Optional[str] = None,
    disable_ams_auto_unload: Optional[bool] = None,
) -> Tuple[List[str], Dict[str, Any]]:
    """
    Writes or updates in-place the permanent User Printer Profile (.json + .info) into Bambu Studio / OrcaSlicer,
    syncs the selected build plate into BambuStudio.conf ('user_bed_type_list' + 'curr_bed_type' + MD5),
    and embeds a brace-free '; @WIZARD_STATE_B64 ...' comment for 100% lossless reload.
    """
    built = build_wizard_gcodes(cfg, disable_ams_auto_unload=disable_ams_auto_unload)
    if override_gcodes:
        for k in ("machine_start_gcode", "machine_end_gcode", "time_lapse_gcode", "before_layer_change_gcode"):
            if k in override_gcodes and override_gcodes[k] is not None:
                built[k] = str(override_gcodes[k])
    # Embed 100% Bambu-parser-safe Base64 state comment (NO curly braces!)
    end_clean = _strip_wizard_state_comments(built["machine_end_gcode"])
    built["machine_end_gcode"] = f"{end_clean}\n{_encode_wizard_state_comment(cfg)}\n"

    profile_name = cfg.profile_name.strip() or f"{cfg.base_printer} - Custom"
    safe_fname = _sanitize_profile_filename(profile_name)
    preset_version = _detect_bambu_preset_version()

    profile_data: Dict[str, Any] = {}
    if editing_path:
        ep_existing = Path(editing_path)
        if ep_existing.is_file():
            try:
                old_doc = json.loads(ep_existing.read_text(encoding="utf-8-sig"))
                if isinstance(old_doc, dict):
                    _WIZARD_OWNED_KEYS = {
                        "machine_start_gcode",
                        "machine_end_gcode",
                        "time_lapse_gcode",
                        "before_layer_change_gcode",
                        "z_hop",
                        "z_hop_types",
                        "retract_lift_above",
                        "retract_lift_below",
                    }
                    for k, v in old_doc.items():
                        if k not in _WIZARD_OWNED_KEYS:
                            profile_data[k] = v
            except Exception:
                profile_data = {}
    profile_data.update({
        "from": "User",
        "inherits": cfg.base_printer,
        "is_custom_defined": "0",
        "name": profile_name,
        "printer_settings_id": profile_name,
        "version": preset_version,
    })
    if built.get("machine_overrides"):
        profile_data.update(built["machine_overrides"])
    if built["machine_start_gcode"] != built["orig_start"]:
        profile_data["machine_start_gcode"] = built["machine_start_gcode"]
    if built["machine_end_gcode"] != built["orig_end"]:
        profile_data["machine_end_gcode"] = built["machine_end_gcode"]
    if built["time_lapse_gcode"] != built["orig_tl"]:
        profile_data["time_lapse_gcode"] = built["time_lapse_gcode"]
    if built["before_layer_change_gcode"].strip():
        profile_data["before_layer_change_gcode"] = built["before_layer_change_gcode"]

    targets = [(udir / "machine", uid) for udir, uid, _slicer in _get_all_slicer_user_dirs()]
    if not targets:
        targets = [(udir / "machine", uid) for udir, uid in _get_all_bambu_user_dirs()]
    if not targets:
        raise FileNotFoundError("Nie znaleziono katalogu użytkownika Bambu Studio ani OrcaSlicer.")

    now = int(time.time())
    base_id = built["base_setting_id"]
    saved_paths: List[str] = []
    overwrote_existing = False

    # Write new/updated profile atomically FIRST (with automatic .bak backup when overwriting!)
    backup_paths: List[str] = []
    payload_bytes = json.dumps(profile_data, indent=4, ensure_ascii=False).encode("utf-8")
    for mdir, uid in targets:
        mdir.mkdir(parents=True, exist_ok=True)
        jpath = mdir / f"{safe_fname}.json"
        ipath = mdir / f"{safe_fname}.info"
        existed = jpath.is_file() or ipath.is_file()
        if existed:
            overwrote_existing = True
            if jpath.is_file() and not jpath.is_symlink():
                bak = jpath.with_name(f"{jpath.name}.{time.time_ns()}.bak")
                try:
                    bak.write_bytes(jpath.read_bytes())
                    backup_paths.append(bak.name)
                    if ipath.is_file() and not ipath.is_symlink():
                        bak.with_suffix(".info.bak").write_bytes(ipath.read_bytes())
                except OSError:
                    pass
        with tempfile.NamedTemporaryFile(dir=mdir, delete=False) as tf:
            tmp_p = Path(tf.name)
            try:
                tf.write(payload_bytes)
                tf.close()
                os.replace(tmp_p, jpath)
            finally:
                tf.close()
                tmp_p.unlink(missing_ok=True)
        if existed:
            _write_updated_info_preserve_cloud(ipath, uid, base_id, now)
        else:
            _write_bambu_info_file(ipath, uid, base_id, now)
        saved_paths.append(str(jpath))

    # Handle in-place rename cleanly AFTER writing the new profile
    replaced_old_path: Optional[str] = None
    if editing_path:
        ep = Path(editing_path)
        if ep.is_file():
            old_stem = ep.stem
            is_different = (old_stem.lower() != safe_fname.lower()) if os.name == "nt" else (old_stem != safe_fname)
            if is_different:
                try:
                    delete_user_bambu_profile(str(ep))
                    replaced_old_path = str(ep)
                except Exception:
                    pass

    curr_bed = _wizard_plate_to_bambu(cfg.build_plate)[0]
    plate_ok, plate_msg = set_bambu_profile_bed_type(profile_name, curr_bed)
    built["plate_bambu_name"] = curr_bed
    built["plate_sync_ok"] = plate_ok
    built["plate_sync_msg"] = plate_msg
    built["overwrote_existing"] = overwrote_existing or (replaced_old_path is not None)
    built["replaced_old_path"] = replaced_old_path
    built["primary_path"] = saved_paths[0] if saved_paths else ""
    built["backup_names"] = backup_paths

    return saved_paths, built


def list_user_printer_profiles() -> List[Tuple[str, str]]:
    """Returns [(display_name, json_path), ...] of all user printer profiles in active Bambu Studio dir."""
    active = _get_active_bambu_user_dir()
    if active is None:
        return []
    mdir = active / "machine"
    if not mdir.exists():
        return []
    out: List[Tuple[str, str]] = []
    for jf in sorted(mdir.glob("*.json"), key=lambda p: p.name.lower()):
        try:
            d = json.loads(jf.read_text(encoding="utf-8", errors="ignore"))
            nm = d.get("name") or jf.stem
            out.append((nm, str(jf)))
        except Exception:
            out.append((jf.stem, str(jf)))
    return out


def load_wizard_config_from_profile(json_path: str) -> Tuple[WizardConfig, List[str]]:
    """
    Loads an existing Bambu Studio user printer profile (.json) back into a WizardConfig!
    1) Uses embedded '; @WIZARD_STATE_B64 ...' if present (100% exact restore).
    2) Otherwise heuristically detects EVERY setting from start/end/layer/timelapse G-code!
    Returns (WizardConfig, detected_notes).
    """
    p = Path(json_path)
    d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
    name = d.get("name") or p.stem
    inherits = d.get("inherits") or "Bambu Lab A1 mini 0.4 nozzle"
    sg = d.get("machine_start_gcode", "")
    eg = d.get("machine_end_gcode", "")
    tl = d.get("time_lapse_gcode", None)
    bl = d.get("before_layer_change_gcode", "")

    notes: List[str] = []
    conf_bed = get_bambu_profile_bed_type(name)

    # 1. Exact restore from embedded @WIZARD_STATE_B64 (or legacy @WIZARD_STATE) if present
    raw_state = _decode_wizard_state_comment(eg)
    if raw_state is not None:
        try:
            valid_fields = {f.name for f in WizardConfig.__dataclass_fields__.values()}
            filtered = {k: v for k, v in raw_state.items() if k in valid_fields}
            filtered["profile_name"] = name
            filtered["base_printer"] = inherits
            cfg = WizardConfig(**filtered)
            if cfg.post_fan_cool_90s and not cfg.wait_bed_cool:
                cfg.wait_bed_cool = True
                cfg.wait_bed_cool_temp = "90s"
            cfg.post_fan_cool_90s = False
            notes.append("Wczytano dokładny zapisany stan wszystkich przełączników")
            if conf_bed and _wizard_plate_to_bambu(cfg.build_plate)[0] != conf_bed:
                cfg.build_plate = _bambu_bed_name_to_wizard_label(conf_bed, plate_detect_off=(not cfg.plate_detect))
                notes.append(f"Zsynchronizowano płytę z Bambu Studio: {conf_bed}")
            if re.search(r";\s*@WIZARD_STATE\s+\{", eg):
                notes.append("⚠️ Wykryto stary znacznik @WIZARD_STATE z klamrami — zapisz profil ponownie, aby go naprawić!")
            return cfg, notes
        except Exception:
            pass

    # 2. Smart G-code heuristic auto-detection for any existing profile
    cfg = WizardConfig(base_printer=inherits, profile_name=name)

    if sg:
        cfg.ams_load = ("M620 S" in sg) and ("ULTRA_START" not in sg.upper())
        # Exact match order matching _apply_custom_flush (6+4=10mm, 15+10=25mm, 25+25=50mm) at F200 + legacy F300 patterns
        if any(k in sg for k in ("G1 E6 F200", "G1 E6 F300", "G1 E4 F{", "G1 E4 F200", "G1 E5 ")):
            cfg.flush_amount = "10 mm (minimum)"
        elif any(k in sg for k in ("G1 E15 F200", "G1 E15 F300", "G1 E10 F{", "G1 E10 F200", "G1 E18 ", "G1 E12 F{")):
            cfg.flush_amount = "25 mm (Poop Saver)"
        elif any(k in sg for k in ("G1 E25 F200", "G1 E25 F300", "G1 E25 F{", "G1 E30 ")):
            cfg.flush_amount = "50 mm (połowa)"
        else:
            cfg.flush_amount = "100 mm (fabryczny)"

        m_smel = re.search(r";\s*\(Preset\)\s*Custom start melody:\s*([a-z0-9_]+)", sg)
        has_start_m1006 = bool(re.search(r"^\s*M1006\b", sg, flags=re.M))
        if not has_start_m1006:
            cfg.start_sound = False
            cfg.start_melody = "Cisza (Mute)"
        elif m_smel and m_smel.group(1) in MELODY_SPECS:
            sp = MELODY_SPECS[m_smel.group(1)]
            cfg.start_sound = True
            cfg.start_melody = f"{sp['icon']} {sp['label']}"
        else:
            cfg.start_sound = True
            cfg.start_melody = "Fabryczna Bambu"
        if has_start_m1006:
            vols = [int(x) for x in re.findall(r"M1006\s+A[1-9]\d*\s+B\d+\s+L(\d+)", sg)]
            if not vols:
                vols = [int(x) for x in re.findall(r"M1006\s+[^\n]*C[1-9]\d*\s+D\d+\s+M(\d+)", sg)]
            if vols:
                cfg.start_melody_volume = max(5, min(100, max(vols)))
        cfg.parallel_preheat = ("keep nozzle prewarmed" in sg) or ("parallel" in sg.lower()) or ("M104 S140" in sg and "M190 S" in sg)
        cfg.bed_heat_soak = ("Heat Soak" in sg) or bool(re.search(r"M190[^\n]*\n\s*;[^\n]*Heat Soak", sg))
        cfg.vibration_sweep = bool(re.search(r"^\s*M970\b", sg, flags=re.M))
        cfg.nozzle_wipe = (
            "Skipped nozzle wipe" not in sg
            and "Skipped long nozzle wipe" not in sg
            and (
                ";===== wipe nozzle" in sg.lower()
                or (("G1 X-13.5" in sg or "G1 X-48.2" in sg or "G1 X-48" in sg) and "wipe nozzle" in sg.lower())
            )
        )
        if "Skipped ABL" in sg or not re.search(r"^\s*G29\s+A1\b", sg, flags=re.M):
            cfg.abl_mode = "skip"
        elif re.search(r"^\s*M1002\s+set_flag\s+g29_before_print_flag=1", sg, flags=re.M):
            cfg.abl_mode = "force"
        else:
            cfg.abl_mode = "checkbox"

        if not re.search(r"^\s*M983\b", sg, flags=re.M):
            cfg.flow_cal_mode = "skip"
        elif re.search(r"^\s*M1002\s+set_flag\s+extrude_cali_flag=1", sg, flags=re.M):
            cfg.flow_cal_mode = "force"
        else:
            cfg.flow_cal_mode = "checkbox"

        if "Skipped prime line" in sg or "Prime line removed" in sg or "No Prime Line" in sg:
            cfg.prime_line = "none"
        elif "Short 35mm prime line" in sg:
            cfg.prime_line = "short"
        else:
            cfg.prime_line = "factory"

        m_zoff = re.search(r"^\s*G29\.1\s+Z\{?([+-]?0\.\d\d)\}?", sg, flags=re.M)
        if m_zoff:
            zval = float(m_zoff.group(1))
            cfg.pei_z_offset = f"{zval:+.2f}" if zval > 0 else f"{zval:.2f}"
        elif "Z-offset set to 0.00" in sg or "Disabled PEI Z-offset" in sg:
            cfg.pei_z_offset = "0.00"

        cfg.tangle_detect = bool(re.search(r"^\s*M620\.3\s+W1", sg, flags=re.M))
        cfg.plate_detect = bool(re.search(r"^\s*G39\.4\b", sg, flags=re.M))
        cfg.motor_noise_cancel = "M982.2" not in sg or bool(re.search(r"^\s*M982\.2\s+S1", sg, flags=re.M))
        cfg.logo_lamp = not bool(re.search(r"^\s*M960\s+S5\s+P0", sg, flags=re.M))
        if conf_bed:
            cfg.build_plate = _bambu_bed_name_to_wizard_label(conf_bed, plate_detect_off=(not cfg.plate_detect))
        elif not cfg.plate_detect and cfg.pei_z_offset == "0.00":
            cfg.build_plate = "Zamiennik PEO / PEY / Holo (Bez QR)"

    if tl is not None:
        cfg.clear_timelapse = (tl.strip() == "")
        cfg.clump_detect = ("G39.3" in tl) if not cfg.clear_timelapse else False

    if bl:
        cfg.spaghetti_detect = ("M981 S0" not in bl)
        if "M220 S50" in bl:
            cfg.layer2_speed = "50%"
        elif "M220 S166" in bl:
            cfg.layer2_speed = "166%"
        elif "M220 S124" in bl:
            cfg.layer2_speed = "124%"
        else:
            cfg.layer2_speed = "100%"

    if eg:
        m_mel = re.search(r";\s*\(Preset\)\s*Custom melody:\s*([a-z0-9_]+)", eg)
        has_m1006 = bool(re.search(r"^\s*M1006\b", eg, flags=re.M))
        if not has_m1006:
            cfg.end_sound = False
            cfg.end_melody = "Cisza (Mute)"
        elif m_mel and m_mel.group(1) in MELODY_SPECS:
            sp = MELODY_SPECS[m_mel.group(1)]
            cfg.end_sound = True
            cfg.end_melody = f"{sp['icon']} {sp['label']}"
        else:
            cfg.end_sound = True
            cfg.end_melody = "Fabryczna Bambu"
        if has_m1006:
            vols = [int(x) for x in re.findall(r"M1006\s+A[1-9]\d*\s+B\d+\s+L(\d+)", eg)]
            if not vols:
                vols = [int(x) for x in re.findall(r"M1006\s+[^\n]*C[1-9]\d*\s+D\d+\s+M(\d+)", eg)]
            if vols:
                cfg.end_melody_volume = max(5, min(100, max(vols)))

        cfg.ams_unload_end = ("M620 S255" in eg) and ("AMS unload skipped" not in eg)
        cfg.anti_ooze_tip = ("Anti-Ooze Clean Tip" in eg)
        if "M140 S70" in eg:
            cfg.end_bed_mode = "warm_70"
        elif "M140 S55" in eg and "anneal" not in eg.lower():
            cfg.end_bed_mode = "warm_55"
        else:
            cfg.end_bed_mode = "off"

        cfg.slow_anneal_cooldown = ("Anti-Warp" in eg) or ("anneal" in eg.lower())
        m_tot_cool = re.search(r"(?:total |unified active cooldown \()(\d+)s", eg)
        m_cool = re.search(r"(?:Wait for bed to cool to |M190 R)(\d+)", eg)
        if m_tot_cool:
            s_det = int(m_tot_cool.group(1))
            if cfg.slow_anneal_cooldown and s_det == 180 and not m_cool:
                cfg.wait_bed_cool = False
            else:
                cfg.wait_bed_cool = True
                if s_det == 90:
                    cfg.wait_bed_cool_temp = "90s"
                    cfg.wait_bed_cool_sec = 0
                else:
                    best_t = min(("35", "39", "42", "45"), key=lambda x: abs(_bed_cool_seconds_for_target(int(x)) - s_det))
                    cfg.wait_bed_cool_temp = best_t
                    cfg.wait_bed_cool_sec = 0 if abs(_bed_cool_seconds_for_target(int(best_t)) - s_det) <= 5 else s_det
        elif m_cool:
            cfg.wait_bed_cool = True
            t_det = int(m_cool.group(1))
            cfg.wait_bed_cool_temp = min(("35", "39", "42", "45"), key=lambda x: abs(int(x) - t_det))
            cfg.wait_bed_cool_sec = 0
        elif ("turbo fan cooling" in eg.lower()) or ("G4 S90" in eg):
            cfg.wait_bed_cool = True
            cfg.wait_bed_cool_temp = "90s"
            cfg.wait_bed_cool_sec = 0
        cfg.post_fan_cool_90s = False
        cfg.cool_park_center = (
            ("Park Center Over Bed for Live MQTT Bed Cooling" in eg)
            or ("Hybrid Dual-Mode Bed Cooling" in eg)
        )
        m_mqtt_t = re.search(
            r"(?:Park Center Over Bed for Live MQTT Bed Cooling|Hybrid Dual-Mode Bed Cooling)[^\n]*\bTARGET=(\d+)",
            eg,
        )
        if not m_mqtt_t:
            m_mqtt_t = re.search(r"MQTT_COOL_SWEEP_SAFE[^\n]*\bTARGET=(\d+)", eg)
        if m_mqtt_t:
            cfg.cool_target_temp = max(20, min(65, int(m_mqtt_t.group(1))))
        cfg.end_lamp_blink = ("LED blink" in eg)
        cfg.end_showcase_pose = ("Showcase Pose" in eg)
        cfg.present_print = ("(Preset) Present print" in eg)
        cfg.auto_eject = ("Auto-Eject" in eg)
        if re.search(r"^\s*M190\s+R\d+", eg, flags=re.M):
            notes.append("⚠️ Wykryto stare M190 R (przyczynę błędu limitu stołu) — zapisanie profilu automatycznie usunie ten błąd!")

    # Detect Bambu Studio printer JSON Z-hop overrides (if set on machine profile)
    def _first_str(val: Any) -> str:
        if isinstance(val, list) and val:
            return str(val[0]).strip()
        return str(val).strip() if val is not None else ""

    zh_raw = _first_str(d.get("z_hop"))
    if zh_raw:
        zh_norm = _fmt_mm_opt(zh_raw, 0.0, 2.0)
        if zh_norm is not None:
            cfg.z_hop_height = zh_norm
    zt_raw = _first_str(d.get("z_hop_types"))
    if zt_raw in _VALID_ZHOP_TYPES:
        cfg.z_hop_type = zt_raw
    za_raw = _first_str(d.get("retract_lift_above"))
    if za_raw:
        za_norm = _fmt_mm_opt(za_raw, 0.0, 50.0)
        if za_norm is not None:
            cfg.z_hop_above = za_norm
    zb_raw = _first_str(d.get("retract_lift_below"))
    if zb_raw:
        zb_norm = _fmt_mm_opt(zb_raw, 0.0, 350.0)
        if zb_norm is not None:
            cfg.z_hop_below = zb_norm

    notes.append(f"Auto-wykryto bieżące ustawienia z profilu '{name}'")
    return cfg, notes


def _wizard_plate_to_bambu(build_plate: str) -> Tuple[str, str, str, str, str]:
    """Maps Wizard UI build_plate label -> (curr_bed_type, plate_json_bed, temp_key, init_temp_key, default_pla_temp)."""
    pl = (build_plate or "").lower()
    if "supertack" in pl:
        return ("Supertack Plate", "supertack_plate", "supertack_plate_temp", "supertack_plate_temp_initial_layer", "45")
    if "cool plate" in pl:
        return ("Cool Plate", "cool_plate", "cool_plate_temp", "cool_plate_temp_initial_layer", "35")
    if "engineering" in pl:
        return ("Engineering Plate", "eng_plate", "eng_plate_temp", "eng_plate_temp_initial_layer", "60")
    if "smooth pei" in pl or "high temp" in pl or "zamiennik" in pl:
        return ("High Temp Plate", "hot_plate", "hot_plate_temp", "hot_plate_temp_initial_layer", "60")
    return ("Textured PEI Plate", "textured_plate", "textured_plate_temp", "textured_plate_temp_initial_layer", "65")


def test_wizard_in_cli(
    cfg: WizardConfig,
    sample_3mf: str,
    override_gcodes: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Tests the generated wizard G-code by actually slicing sample_3mf through Bambu Studio CLI."""
    bambu_exe = _get_bambu_exe()
    if not bambu_exe:
        return {"ok": False, "error": "Brak bambu-studio.exe"}
    if not os.path.isfile(sample_3mf):
        return {"ok": False, "error": "Wybierz najpierw plik .3mf do testu cięcia"}

    built = build_wizard_gcodes(cfg)
    if override_gcodes:
        for k in ("machine_start_gcode", "machine_end_gcode", "time_lapse_gcode", "before_layer_change_gcode"):
            if k in override_gcodes and override_gcodes[k] is not None:
                built[k] = str(override_gcodes[k])
    # Include the exact Base64 state tag that save_wizard_profile_to_bambu writes so CLI tests it too
    built["machine_end_gcode"] = f"{_strip_wizard_state_comments(built['machine_end_gcode'])}\n{_encode_wizard_state_comment(cfg)}\n"

    curr_bed, json_bed, t_key, t_init_key, default_t = _wizard_plate_to_bambu(cfg.build_plate)

    with tempfile.TemporaryDirectory(prefix="wizard_cli_test_") as td:
        tmp_3mf = str(Path(td) / "wizard_test.3mf")
        out_dir = str(Path(td) / "out")
        os.makedirs(out_dir)

        patched_settings = False
        try:
            with zipfile.ZipFile(sample_3mf, "r") as zin, zipfile.ZipFile(tmp_3mf, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    if re.match(r"Metadata/plate_\d+\.gcode(\.md5)?$", item.filename):
                        continue
                    lim = _MAX_ZIP_META_BYTES if item.filename.startswith("Metadata/") else _MAX_ZIP_MEMBER_BYTES
                    data = _read_zip_member_capped(zin, item, lim)
                    if item.filename == "Metadata/project_settings.config":
                        d = json.loads(data.decode("utf-8"))
                        d["machine_start_gcode"] = built["machine_start_gcode"]
                        d["machine_end_gcode"] = built["machine_end_gcode"]
                        d["time_lapse_gcode"] = built["time_lapse_gcode"]
                        d["before_layer_change_gcode"] = built["before_layer_change_gcode"]
                        d["curr_bed_type"] = curr_bed
                        cur_t = d.get(t_key, ["0"])
                        cur_t0 = cur_t[0] if isinstance(cur_t, list) and cur_t else str(cur_t)
                        if cur_t0 in ("0", ""):
                            raw_nt = d.get("nozzle_temperature", ["220"])
                            n_fil = max(1, len(raw_nt) if isinstance(raw_nt, list) else 1)
                            d[t_key] = [default_t] * n_fil
                            d[t_init_key] = [default_t] * n_fil
                        data = json.dumps(d, indent=4).encode("utf-8")
                        patched_settings = True
                    elif re.match(r"Metadata/plate_\d+\.json$", item.filename):
                        try:
                            pj = json.loads(data.decode("utf-8"))
                            pj["bed_type"] = json_bed
                            data = json.dumps(pj).encode("utf-8")
                        except Exception:
                            pass
                    elif item.filename == "Metadata/model_settings.config":
                        txt = data.decode("utf-8", errors="ignore")
                        txt = re.sub(r'\s*<metadata\s+key="bed_type"\s+value="[^"]*"\s*/>', "", txt)
                        data = txt.encode("utf-8")
                    zout.writestr(item, data)
        except (zipfile.BadZipFile, json.JSONDecodeError, OSError) as exc:
            return {"ok": False, "error": f"Nieprawidłowy plik .3mf: {exc}"}

        if not patched_settings:
            return {"ok": False, "error": "Plik .3mf nie zawiera Metadata/project_settings.config (nie jest projektem Bambu Studio)."}

        run_kw: Dict[str, Any] = {"timeout": 35, "check": False, "capture_output": True}
        if os.name == "nt":
            run_kw["creationflags"] = 0x08000000
        try:
            r = subprocess.run([str(bambu_exe), "--slice", "0", "--outputdir", out_dir, tmp_3mf], **run_kw)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "Przekroczono limit czasu testu CLI (35s)."}

        gfiles = sorted(Path(out_dir).glob("plate_*.gcode"))
        if r.returncode != 0 or not gfiles:
            return {"ok": False, "error": f"Błąd cięcia CLI (kod {r.returncode}) — sprawdź składnię G-code!"}

        gfile = gfiles[0]
        gcode = gfile.read_text(encoding="utf-8", errors="ignore")
        # Check for leaked placeholders in executable commands
        s = gcode.find("; EXECUTABLE_BLOCK_START")
        e = gcode.rfind("; EXECUTABLE_BLOCK_END")
        exe = gcode[s:e] if (s != -1 and e != -1) else gcode
        for line in exe.splitlines():
            cmd = line.split(";", 1)[0].strip()
            if cmd and any(ch in cmd for ch in "[]{}"):
                return {"ok": False, "error": f"Nierozwinięty placeholder w G-code: {cmd[:60]}"}

        m_t = re.search(r"model printing time:\s*([^;]+);\s*total estimated time:\s*([^\r\n]+)", gcode[:600])
        return {
            "ok": True,
            "model_time": m_t.group(1).strip() if m_t else "?",
            "total_time": m_t.group(2).strip() if m_t else "?",
        }


# ---------------------------------------------------------------------------
# Custom User Wizard Templates (CRUD in SPOOLPILOT_DATA_DIR)
# ---------------------------------------------------------------------------

def _get_custom_wizard_templates_path() -> Path:
    from ..db import get_data_dir
    base = get_data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "custom_wizard_templates.json"


def _write_custom_wizard_templates_atomic(tpls: Dict[str, Dict[str, Any]]) -> None:
    p = _get_custom_wizard_templates_path()
    tmp_p = p.with_suffix(".json.tmp")
    tmp_p.write_text(json.dumps(tpls, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_p, p)


def load_custom_wizard_templates() -> Dict[str, Dict[str, Any]]:
    p = _get_custom_wizard_templates_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def save_custom_wizard_template(name: str, cfg_dict: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    clean_name = re.sub(r"\s+", " ", str(name or "").strip())[:64]
    if not clean_name:
        raise ValueError("Template name cannot be empty.")
    tpls = load_custom_wizard_templates()
    if clean_name not in tpls and len(tpls) >= 50:
        raise ValueError("Maximum 50 custom templates reached. Delete an unused template first.")
    tpls[clean_name] = dict(cfg_dict or {})
    _write_custom_wizard_templates_atomic(tpls)
    return tpls


def delete_custom_wizard_template(name: str) -> Dict[str, Dict[str, Any]]:
    tpls = load_custom_wizard_templates()
    tpls.pop(str(name or "").strip(), None)
    _write_custom_wizard_templates_atomic(tpls)
    return tpls


# ---------------------------------------------------------------------------
# Direct Apply Wizard Config to .3mf / .gcode (with Dry-Run Diff & X-Ray)
# ---------------------------------------------------------------------------

def _wizard_config_to_gcode_preset_ids(cfg: WizardConfig) -> List[str]:
    """Translate a WizardConfig into equivalent raw .gcode engine preset IDs (zero placeholders!)."""
    pids: List[str] = []
    if not cfg.ams_load:
        pids.append("ultra_start_no_ams")
    else:
        if cfg.parallel_preheat:
            pids.append("parallel_preheat")
        if cfg.bed_heat_soak:
            pids.append("bed_heat_soak_2min")
        if not cfg.vibration_sweep:
            pids.append("disable_vibration_sweep")
        if not cfg.nozzle_wipe:
            pids.append("skip_nozzle_wipe")
        if cfg.abl_mode == "skip":
            pids.append("disable_bed_leveling")
        if cfg.flow_cal_mode == "skip":
            pids.append("disable_flow_calibration")
        if cfg.abl_mode == "force" or cfg.flow_cal_mode == "force":
            pids.append("force_full_calibration")
        if cfg.prime_line == "short":
            pids.append("short_prime_line")
        elif cfg.prime_line == "none":
            pids.append("no_prime_line")
        if cfg.flush_amount != "100 mm (fabryczny)":
            pids.append("half_flush_poop")
        if not cfg.tangle_detect:
            pids.append("disable_tangle_detect")
        if not cfg.plate_detect or "Zamiennik" in cfg.build_plate:
            pids.append("disable_plate_detect")
        if not cfg.motor_noise_cancel:
            pids.append("disable_motor_noise_cancel")
        if not cfg.logo_lamp:
            pids.append("disable_logo_lamp")
        if cfg.pei_z_offset == "0.00":
            pids.append("disable_pei_z_offset")
        elif cfg.pei_z_offset == "+0.02":
            pids.append("z_offset_plus_002")
        elif cfg.pei_z_offset == "-0.04":
            pids.append("z_offset_minus_002")

        smkey = melody_key_from_label(cfg.start_melody)
        if smkey == "mute" or (not cfg.start_sound and smkey == "factory"):
            pids.append("mute_start_sound_only")

    if cfg.clear_timelapse:
        pids.append("disable_timelapse")
    elif not cfg.clump_detect:
        pids.append("disable_clump_detect")
    if not cfg.spaghetti_detect:
        pids.append("disable_spaghetti_detect")

    if cfg.layer2_speed == "50%":
        pids.append("night_silent_mode")
    elif cfg.layer2_speed == "124%":
        pids.append("sport_mode_124")
    elif cfg.layer2_speed == "166%":
        pids.append("ludicrous_166")

    emkey = melody_key_from_label(cfg.end_melody)
    if emkey == "mute" or (not cfg.end_sound and emkey == "factory"):
        pids.append("mute_end_sound_only")
    elif emkey in MELODY_SPECS:
        from .engine import MELODY_PRESET_MAP
        for m_pid, m_k in MELODY_PRESET_MAP.items():
            if m_k == emkey:
                pids.append(m_pid)
                break

    if not cfg.ams_unload_end:
        pids.append("disable_ams_unload_end")
    if cfg.anti_ooze_tip:
        pids.append("anti_ooze_clean_tip")
    if cfg.wait_bed_cool:
        pids.append("wait_bed_cool_39")
    if cfg.post_fan_cool_90s:
        pids.append("post_print_fan_cool_90s")
    if cfg.slow_anneal_cooldown:
        pids.append("slow_anneal_cooldown")
    if cfg.end_bed_mode in ("warm_55", "warm_70") and not (cfg.wait_bed_cool or cfg.post_fan_cool_90s or cfg.slow_anneal_cooldown or cfg.auto_eject):
        pids.append("keep_bed_warm")
    if cfg.end_lamp_blink:
        pids.append("end_lamp_blink_signal")
    if cfg.auto_eject:
        pids.append("auto_eject_cool")
    elif cfg.end_showcase_pose:
        pids.append("end_showcase_pose")
    elif cfg.present_print:
        pids.append("present_print")
    return pids


def _build_compact_diff(before_txt: str, after_txt: str, max_lines: int = 160) -> List[str]:
    import difflib
    diff = list(
        difflib.unified_diff(
            before_txt.splitlines(),
            after_txt.splitlines(),
            fromfile="before",
            tofile="after",
            lineterm="",
            n=1,
        )
    )
    out = [ln for ln in diff if not ln.startswith(("---", "+++"))]
    if len(out) > max_lines:
        omitted = len(out) - max_lines
        out = out[:max_lines] + [f"... (+{omitted} more diff lines)"]
    return out


def _printer_key_from_base(base_printer: str) -> str:
    low = str(base_printer or "").lower()
    if "a1 mini" in low or "a1m" in low:
        return "a1_mini"
    if "h2d" in low:
        return "h2d"
    if "x1e" in low:
        return "x1e"
    if "x1" in low:
        return "x1c"
    if "p1s" in low:
        return "p1s"
    if "p1p" in low:
        return "p1p"
    return "a1"


def apply_wizard_config_to_file(
    cfg: WizardConfig,
    src_path: str,
    dst_path: str,
    override_gcodes: Optional[Dict[str, str]] = None,
    dry_run: bool = False,
    disable_ams_auto_unload: Optional[bool] = None,
) -> Dict[str, Any]:
    """Apply a WizardConfig directly to a `.3mf` project or raw `.gcode` file.

    When `dry_run=True`, writes nothing to `dst_path` and returns the full diff,
    config changes, estimated savings, and 11-rule X-Ray safety audit.
    """
    from .engine import _MAX_ZIP_META_BYTES, _read_zip_member_capped, apply_presets_to_gcode
    from .gcode_inspector import inspect_gcode_layers

    src = Path(src_path)
    ext = src.suffix.lower()
    if ext not in (".3mf", ".gcode"):
        raise ValueError("Only .3mf and .gcode files are supported.")

    wiz_preview = build_wizard_gcodes(cfg, disable_ams_auto_unload=disable_ams_auto_unload)
    if override_gcodes:
        for k in ("machine_start_gcode", "machine_end_gcode", "time_lapse_gcode", "before_layer_change_gcode"):
            if k in override_gcodes and isinstance(override_gcodes[k], str):
                wiz_preview[k] = override_gcodes[k]

    if ext == ".gcode":
        before_txt = src.read_text(encoding="utf-8", errors="replace")
        pids = _wizard_config_to_gcode_preset_ids(cfg)
        with tempfile.TemporaryDirectory(prefix="sp_wiz_gc_") as td:
            tmp_out = Path(td) / "patched.gcode"
            logs = apply_presets_to_gcode(str(src), str(tmp_out), pids)
            after_txt = tmp_out.read_text(encoding="utf-8", errors="replace")
            if not dry_run:
                Path(dst_path).write_text(after_txt, encoding="utf-8")
        diff_lines = _build_compact_diff(before_txt, after_txt, max_lines=160)
        insp = inspect_gcode_layers(
            after_txt.encode("utf-8"),
            filename=src.name,
            printer_profile=_printer_key_from_base(cfg.base_printer),
        )
        return {
            "ok": True,
            "file_kind": "gcode",
            "dry_run": bool(dry_run),
            "changes": logs or wiz_preview["changes"],
            "safety_warnings": wiz_preview["safety_warnings"],
            "saved_sec": wiz_preview["saved_sec"],
            "est_waste_saved_g": wiz_preview["est_waste_saved_g"],
            "diff_lines": diff_lines,
            "config_diffs": [],
            "safety_after": {
                "grade": insp["summary"]["safety_grade"],
                "fails": insp["summary"]["safety_fails"],
                "warns": insp["summary"]["safety_warns"],
                "checks": insp["checks"],
            },
        }

    # .3mf project patching: update project_settings.config with Wizard G-codes & Z-Hop overrides
    bed_map = {
        "Textured PEI": "Textured PEI Plate",
        "Smooth PEI": "High Temp Plate",
        "SuperTack": "Supertack Plate",
        "Cool Plate": "Cool Plate",
        "Zamiennik": "High Temp Plate",
    }
    target_bed = "Textured PEI Plate"
    for tok, bval in bed_map.items():
        if tok in cfg.build_plate:
            target_bed = bval
            break

    config_diffs: List[Dict[str, str]] = []
    diff_lines: List[str] = []
    with zipfile.ZipFile(src, "r") as zin:
        if "Metadata/project_settings.config" not in zin.namelist():
            raise ValueError("Plik .3mf nie zawiera Metadata/project_settings.config.")
        cfg_raw = _read_zip_member_capped(zin, "Metadata/project_settings.config", _MAX_ZIP_META_BYTES).decode("utf-8", errors="replace")
        proj_cfg = json.loads(cfg_raw)
        if not isinstance(proj_cfg, dict):
            raise ValueError("Invalid 3MF project settings.")
        if any(name.startswith("Metadata/plate_") and name.endswith(".gcode") for name in zin.namelist()):
            # A different machine's sliced moves are not converted by changing a profile.
            def known_machine(value: object) -> str:
                text = str(value or "").strip().lower()
                return next((base for base in sorted(_ALL_BAMBU_COMPAT_BASES, key=len, reverse=True)
                             if text == base.lower() or text.startswith(base.lower() + " ")), "")
            source_machine = known_machine(proj_cfg.get("printer_model")) or known_machine(proj_cfg.get("printer_settings_id"))
            target_machine = known_machine(cfg.base_printer)
            if source_machine and target_machine and source_machine != target_machine:
                raise ValueError(f"{source_machine} → {target_machine}: re-slice the project for the target printer.")

        before_start = str(proj_cfg.get("machine_start_gcode", "") or "")
        before_end = str(proj_cfg.get("machine_end_gcode", "") or "")
        proj_cfg["machine_start_gcode"] = wiz_preview["machine_start_gcode"]
        proj_cfg["machine_end_gcode"] = wiz_preview["machine_end_gcode"]
        proj_cfg["time_lapse_gcode"] = wiz_preview["time_lapse_gcode"]
        proj_cfg["before_layer_change_gcode"] = wiz_preview.get("before_layer_change_gcode") or ""

        changed_machine_keys: list[str] = ["machine_start_gcode", "machine_end_gcode", "time_lapse_gcode", "before_layer_change_gcode"]
        old_bed = str(proj_cfg.get("curr_bed_type", ""))
        if old_bed != target_bed:
            proj_cfg["curr_bed_type"] = target_bed
            changed_machine_keys.append("curr_bed_type")
            config_diffs.append({"key": "curr_bed_type", "before": old_bed or "—", "after": target_bed})

        existing_ext_n = len(proj_cfg.get("z_hop")) if isinstance(proj_cfg.get("z_hop"), list) and len(proj_cfg.get("z_hop")) > 1 else 1
        for mk, mv in (wiz_preview.get("machine_overrides") or {}).items():
            eff_mv = (mv * existing_ext_n)[:existing_ext_n] if (isinstance(mv, list) and len(mv) == 1 and existing_ext_n > 1) else mv
            old_v = proj_cfg.get(mk)
            if old_v != eff_mv:
                proj_cfg[mk] = eff_mv
                changed_machine_keys.append(mk)
                config_diffs.append({"key": mk, "before": str(old_v), "after": str(eff_mv)})

        diffs = proj_cfg.get("different_settings_to_system", [])
        if isinstance(diffs, list) and len(diffs) >= 3:
            diffs[-1] = _merge_diff_list(diffs[-1], changed_machine_keys)
            proj_cfg["different_settings_to_system"] = diffs

        diff_lines.extend(_build_compact_diff(before_start, wiz_preview["machine_start_gcode"], max_lines=100))
        end_diff = _build_compact_diff(before_end, wiz_preview["machine_end_gcode"], max_lines=60)
        if end_diff:
            diff_lines.append("@@ END G-CODE @@")
            diff_lines.extend(end_diff)

        if not dry_run:
            has_sliced_plates = any(
                n.lower().startswith("metadata/plate_") and n.lower().endswith(".gcode")
                for n in zin.namelist()
            )
            pids = _wizard_config_to_gcode_preset_ids(cfg) if has_sliced_plates else []
            updated_md5_map: Dict[str, bytes] = {}
            tmp_dst = Path(dst_path).with_suffix(".3mf.tmp")
            with zipfile.ZipFile(tmp_dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    low_n = item.filename.lower()
                    if low_n.startswith("metadata/plate_") and low_n.endswith(".gcode.md5"):
                        # Re-emitted below with freshly computed MD5 for patched sliced plates
                        continue
                    lim = _MAX_ZIP_META_BYTES if item.filename.startswith("Metadata/") else _MAX_ZIP_MEMBER_BYTES
                    raw_item = _read_zip_member_capped(zin, item, lim)
                    if low_n.startswith("metadata/plate_") and low_n.endswith(".gcode"):
                        patched_bytes = raw_item
                        if pids:
                            with tempfile.TemporaryDirectory(prefix="sp_wiz_3mf_gc_") as td_gc:
                                in_gc = Path(td_gc) / "plate_in.gcode"
                                out_gc = Path(td_gc) / "plate_out.gcode"
                                in_gc.write_bytes(raw_item)
                                apply_presets_to_gcode(str(in_gc), str(out_gc), pids)
                                patched_bytes = out_gc.read_bytes()
                        updated_md5_map[f"{item.filename}.md5"] = (
                            hashlib.md5(patched_bytes).hexdigest().upper().encode("ascii")
                        )
                        zout.writestr(item, patched_bytes)
                    elif item.filename == "Metadata/project_settings.config":
                        zout.writestr(item, json.dumps(proj_cfg, indent=4, ensure_ascii=False))
                    elif low_n.startswith("metadata/plate_") and low_n.endswith(".json"):
                        try:
                            pj = json.loads(raw_item.decode("utf-8", errors="replace"))
                            if isinstance(pj, dict):
                                if not has_sliced_plates and "gcode_file" in pj:
                                    pj["gcode_file"] = ""
                                if target_bed:
                                    pj["bed_type"] = target_bed
                            zout.writestr(item, json.dumps(pj, indent=2, ensure_ascii=False))
                        except Exception:
                            zout.writestr(item, raw_item)
                    else:
                        zout.writestr(item, raw_item)
                for md5_name, md5_bytes in updated_md5_map.items():
                    zout.writestr(md5_name, md5_bytes)
            os.replace(tmp_dst, dst_path)

    return {
        "ok": True,
        "file_kind": "3mf",
        "dry_run": bool(dry_run),
        "changes": wiz_preview["changes"],
        "safety_warnings": wiz_preview["safety_warnings"],
        "saved_sec": wiz_preview["saved_sec"],
        "est_waste_saved_g": wiz_preview["est_waste_saved_g"],
        "diff_lines": diff_lines,
        "config_diffs": config_diffs,
        "safety_after": {
            "grade": "FAIL" if not wiz_preview["balance_ok"] or not wiz_preview["nozzle_heat_ok"] else ("WARN" if wiz_preview["safety_warnings"] else "PASS"),
            "fails": int(not wiz_preview["balance_ok"]) + int(not wiz_preview["nozzle_heat_ok"]),
            "warns": len(wiz_preview["safety_warnings"]),
            "checks": [],
        },
    }

