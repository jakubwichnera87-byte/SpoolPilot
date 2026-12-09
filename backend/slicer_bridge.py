"""Universal Slicer Bridge for SpoolPilot v8.0 (Bambu Studio, OrcaSlicer, PrusaSlicer, Creality Print).

Supports:
1. Auto-detecting installed desktop slicers on Windows/macOS/Linux (`detect_installed_slicers`).
2. 1-click `.3mf` / `.stl` / `.obj` / `.step` launching in the user's preferred or auto-matched slicer.
3. Exporting active SpoolPilot filament inventory (exact color HEX, density, cost, flow ratio, temps, remaining grams) to:
   - Bambu Studio 2.09+ (`user/<uid>/filament/*.json` + `filament_inventory/spools.json`)
   - OrcaSlicer (`user/default/filament/*.json` + `.info`)
   - Creality Print (`user/default/filament/*.json`)
   - PrusaSlicer (`filament/*.ini` + `SpoolPilot_Config_Bundle.ini`)
"""

from __future__ import annotations

import configparser
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .bambu_cloud import hex6
from .bambu_studio import (
    STUDIO_OPEN_EXTS,
    _SPOOL_ID_STEM_RE,
    _WEIGHT_SUFFIX_STEM_RE,
    cleanup_duplicate_bambu_studio_presets,
    export_spools_to_bambu_studio_presets,
    find_bambu_studio_exe,
    launch_bambu_studio,
    launch_bambu_studio_smart_plate,
)
from .drivers.filament_math import get_material_density

MATERIAL_SLICER_DEFAULTS: dict[str, dict[str, Any]] = {
    "PLA": {"nozzle": 220, "bed": 60, "flow": 0.98, "inherits": "Generic PLA"},
    "PLA+": {"nozzle": 220, "bed": 60, "flow": 0.98, "inherits": "Generic PLA"},
    "PLA-CF": {"nozzle": 225, "bed": 60, "flow": 0.96, "inherits": "Generic PLA-CF"},
    "PETG": {"nozzle": 245, "bed": 70, "flow": 0.95, "inherits": "Generic PETG"},
    "PETG-CF": {"nozzle": 255, "bed": 70, "flow": 0.95, "inherits": "Generic PETG-CF"},
    "PCTG": {"nozzle": 260, "bed": 75, "flow": 0.96, "inherits": "Generic PCTG"},
    "PET-CF": {"nozzle": 280, "bed": 90, "flow": 0.96, "inherits": "Generic PET-CF"},
    "TPU": {"nozzle": 230, "bed": 45, "flow": 1.00, "inherits": "Generic TPU"},
    "ABS": {"nozzle": 260, "bed": 95, "flow": 0.95, "inherits": "Generic ABS"},
    "ASA": {"nozzle": 260, "bed": 95, "flow": 0.95, "inherits": "Generic ASA"},
    "HIPS": {"nozzle": 240, "bed": 95, "flow": 0.96, "inherits": "Generic HIPS"},
    "PP": {"nozzle": 230, "bed": 85, "flow": 0.97, "inherits": "Generic PP"},
    "PA": {"nozzle": 275, "bed": 90, "flow": 0.98, "inherits": "Generic PA"},
    "PA-CF": {"nozzle": 285, "bed": 90, "flow": 0.96, "inherits": "Generic PA-CF"},
    "PPA-CF": {"nozzle": 300, "bed": 100, "flow": 0.96, "inherits": "Generic PPA-CF"},
    "PPS-CF": {"nozzle": 320, "bed": 110, "flow": 0.96, "inherits": "Generic PPS-CF"},
    "PC": {"nozzle": 275, "bed": 100, "flow": 0.96, "inherits": "Generic PC"},
    "PVA": {"nozzle": 215, "bed": 60, "flow": 0.98, "inherits": "Generic PVA"},
}


def _default_flow_for_spool(sp: dict[str, Any], mat: str, m_def: dict[str, Any]) -> float:
    sub_up = f"{sp.get('material') or ''} {sp.get('subtype') or ''}".upper()
    if str(mat or "").upper().startswith("PETG") and ("HF" in sub_up.split() or "PETG-HF" in sub_up or "HIGH FLOW" in sub_up):
        return 0.94
    return float(m_def.get("flow", 0.98))


def _safe_filename_part(raw: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", str(raw or ""))
    cleaned = cleaned.replace("..", " ").strip()
    return re.sub(r"\s+", " ", cleaned) or "Generic"


def _safe_ini_part(raw: str) -> str:
    cleaned = re.sub(r"[\r\n\[\]\x00-\x1f]+", " ", str(raw or "")).strip()
    return re.sub(r"\s+", " ", cleaned) or "Generic"

SLICER_DEFINITIONS: dict[str, dict[str, Any]] = {
    "bambu_studio": {
        "id": "bambu_studio",
        "name": "Bambu Studio",
        "which_names": ["bambu-studio", "BambuStudio"],
        "win_rel_paths": [
            r"Bambu Studio\bambu-studio.exe",
            r"BambuStudio\bambu-studio.exe",
        ],
        "appdata_folder": "BambuStudio",
    },
    "orcaslicer": {
        "id": "orcaslicer",
        "name": "OrcaSlicer",
        "which_names": ["orca-slicer", "OrcaSlicer"],
        "win_rel_paths": [
            r"OrcaSlicer\orca-slicer.exe",
        ],
        "appdata_folder": "OrcaSlicer",
    },
    "prusaslicer": {
        "id": "prusaslicer",
        "name": "PrusaSlicer",
        "which_names": ["prusa-slicer", "prusaslicer"],
        "win_rel_paths": [
            r"Prusa3D\PrusaSlicer\prusa-slicer.exe",
            r"PrusaSlicer\prusa-slicer.exe",
        ],
        "appdata_folder": "PrusaSlicer",
    },
    "creality_print": {
        "id": "creality_print",
        "name": "Creality Print",
        "which_names": ["CrealityPrint", "creality-print"],
        "win_rel_paths": [
            r"Creality\Creality Print 6.0\CrealityPrint.exe",
            r"Creality\Creality Print 5.1\CrealityPrint.exe",
            r"Creality\Creality Print 5.0\CrealityPrint.exe",
            r"Creality\Creality Print\CrealityPrint.exe",
            r"Creality Print\CrealityPrint.exe",
        ],
        "appdata_folder": ("Creality", "Creality Print"),
    },
}


def find_slicer_exe(slicer_id: str) -> Path | None:
    sid = str(slicer_id or "").strip().lower()
    if sid == "bambu_studio":
        return find_bambu_studio_exe()
    spec = SLICER_DEFINITIONS.get(sid)
    if not spec:
        return None

    local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
    roots = [
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    ]
    if local_app:
        roots.append(os.path.join(local_app, "Programs"))
        roots.append(local_app)
    for root in roots:
        if not root:
            continue
        for rel in spec["win_rel_paths"]:
            cand = Path(root) / rel
            if cand.is_file():
                return cand

    for wname in spec["which_names"]:
        found = shutil.which(wname)
        if found:
            return Path(found)
    return None


def detect_installed_slicers() -> list[dict[str, Any]]:
    appdata = _resolve_slicer_appdata()
    out: list[dict[str, Any]] = []
    for sid, spec in SLICER_DEFINITIONS.items():
        exe = find_slicer_exe(sid)
        folder_spec = spec["appdata_folder"]
        if isinstance(folder_spec, tuple):
            cfg_dir = appdata.joinpath(*folder_spec) if appdata else None
        else:
            cfg_dir = (appdata / folder_spec) if appdata else None
        out.append(
            {
                "id": sid,
                "name": spec["name"],
                "installed": exe is not None,
                "exe_path": str(exe) if exe else None,
                "config_dir": str(cfg_dir) if (cfg_dir and cfg_dir.exists()) else None,
            }
        )
    return out


def resolve_preferred_slicer(preferred_slicer: str = "auto", active_driver_type: str = "bambu") -> str:
    pref = str(preferred_slicer or "auto").strip().lower()
    pref = {"orca": "orcaslicer", "prusa": "prusaslicer", "bambu": "bambu_studio"}.get(pref, pref)
    installed_map = {item["id"]: item["installed"] for item in detect_installed_slicers()}

    if pref in SLICER_DEFINITIONS and installed_map.get(pref):
        return pref

    drv = str(active_driver_type or "bambu").strip().lower()
    if drv == "prusalink":
        order = ["prusaslicer", "orcaslicer", "bambu_studio", "creality_print"]
    elif drv in ("moonraker", "octoprint"):
        order = ["orcaslicer", "creality_print", "prusaslicer", "bambu_studio"]
    else:
        order = ["bambu_studio", "orcaslicer", "prusaslicer", "creality_print"]

    for cand in order:
        if installed_map.get(cand):
            return cand
    return pref if pref in SLICER_DEFINITIONS else "bambu_studio"


def open_in_slicer(
    model_paths: list[str | Path] | None = None,
    slicer_id: str = "auto",
    active_driver_type: str = "bambu",
    active_spools: list[dict[str, Any]] | None = None,
    inject_spools: bool = True,
    printer_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Launch 1 or N 3D model files (or empty slicer window) in the resolved desktop slicer."""
    chosen = resolve_preferred_slicer(slicer_id, active_driver_type)
    slicer_name = SLICER_DEFINITIONS.get(chosen, {}).get("name", chosen)

    raw_inputs = [p for p in (model_paths or []) if p is not None and str(p).strip()]
    paths: list[Path] = []
    for raw_p in raw_inputs:
        s_raw = str(raw_p).strip()
        if any(ch in s_raw for ch in ("\x00", "\r", "\n")) or s_raw.startswith("-") or s_raw.startswith(("\\\\", "//")):
            return {
                "ok": False,
                "slicer_id": chosen,
                "slicer_name": slicer_name,
                "error": f"Invalid model path rejected: {s_raw}",
            }
        cand = Path(s_raw)
        if cand.name.startswith("-"):
            return {
                "ok": False,
                "slicer_id": chosen,
                "slicer_name": slicer_name,
                "error": f"CLI flag-like filename rejected: {cand.name}",
            }
        try:
            rp = cand.resolve()
            is_valid_file = not rp.name.startswith("-") and rp.is_file() and rp.suffix.lower() in STUDIO_OPEN_EXTS
        except OSError as exc:
            return {
                "ok": False,
                "slicer_id": chosen,
                "slicer_name": slicer_name,
                "error": f"Invalid or inaccessible model path: {exc}",
            }
        if is_valid_file:
            paths.append(rp)

    if raw_inputs and not paths:
        return {
            "ok": False,
            "slicer_id": chosen,
            "slicer_name": slicer_name,
            "error": "No existing files with supported 3D extensions (.3mf, .stl, .step, .stp, .obj, .amf, .svg).",
        }

    if chosen == "bambu_studio":
        if paths:
            res = launch_bambu_studio_smart_plate(
                [str(p) for p in paths],
                active_spools or [],
                inject_spools=inject_spools,
                printer_spec=printer_spec,
            )
            return {**res, "slicer_id": "bambu_studio", "slicer_name": "Bambu Studio"}
        res = launch_bambu_studio(None)
        return {**res, "slicer_id": "bambu_studio", "slicer_name": "Bambu Studio"}

    exe = find_slicer_exe(chosen)
    if exe is None:
        return {
            "ok": False,
            "slicer_id": chosen,
            "slicer_name": slicer_name,
            "error": f"{slicer_name} was not found on this PC. Install {slicer_name} or choose another slicer in Settings.",
        }

    cmd = [str(exe)] + [str(p) for p in paths]
    creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        return {
            "ok": True,
            "slicer_id": chosen,
            "slicer_name": slicer_name,
            "exe_path": str(exe),
            "opened_files": [str(p) for p in paths],
        }
    except Exception as exc:
        return {"ok": False, "slicer_id": chosen, "slicer_name": slicer_name, "error": str(exc)}


def _resolve_slicer_material_defaults(raw_material: Any) -> tuple[str, dict[str, Any], str]:
    mat_raw = str(raw_material or "PLA").upper().strip().replace("_", "-").replace("PET-G", "PETG")
    mat = _safe_filename_part(mat_raw)
    base_key = _safe_filename_part(mat.split("-")[0].strip().partition(" ")[0])
    alias_key = None
    if mat_raw in ("PA6-CF", "PA12-CF", "PAHT-CF", "PA6-GF", "PA12-GF", "NYLON-CF"):
        alias_key = "PA-CF"
    elif mat_raw in ("PA6", "PA12", "PAHT", "NYLON") or base_key in ("PA6", "PA12", "PAHT", "NYLON"):
        alias_key = "PA"
    elif mat_raw in ("PET-GF", "PET-CF"):
        alias_key = "PET-CF" if "PET-CF" in MATERIAL_SLICER_DEFAULTS else "PETG-CF"
    elif base_key == "TPE":
        alias_key = "TPU"
    elif base_key == "BVOH":
        alias_key = "PVA"
    elif mat_raw in ("PLA+", "PLA-GF", "PLA-SILK", "PLA-MATTE"):
        alias_key = "PLA"

    for k in (mat_raw, mat, alias_key, base_key):
        if k and k in MATERIAL_SLICER_DEFAULTS:
            return mat, MATERIAL_SLICER_DEFAULTS[k], k
    return mat, MATERIAL_SLICER_DEFAULTS["PLA"], "PLA"


def _safe_nonneg_float(val: Any, default: float) -> float:
    if val is None or val == "":
        return default
    try:
        f = float(val)
        return max(0.0, f) if math.isfinite(f) else default
    except (ValueError, TypeError):
        return default


_SLICER_MATERIAL_BASE_IDS: dict[str, str] = {
    "PLA": "GFSL99_02",
    "PLA+": "GFSL99_02",
    "PLA-CF": "GFSL98_00",
    "PETG": "GFSG99_02",
    "PETG-CF": "GFSG98_00",
    "PCTG": "GFSG97_00",
    "TPU": "GFSU99_02",
    "ABS": "GFSB99_00",
    "ASA": "GFSB98_00",
    "PC": "GFSC99_00",
    "PA": "GFSN99_00",
    "PA-CF": "GFSN98_00",
    "PPA-CF": "GFSN97_00",
    "PPS-CF": "GFST98_00",
    "PET-CF": "GFST99_00",
    "PVA": "GFSS99_00",
}


def _build_json_filament_preset(
    sp: dict[str, Any],
    app_prefix: str = "SpoolPilot",
    version_str: str = "2.2.0.0",
    include_remaining_in_name: bool = False,
    user_id: str = "default",
    sync_mode: str = "create",
) -> tuple[str, dict[str, Any], str]:
    _ = include_remaining_in_name  # Permanently disabled so spool weight changes never spawn duplicate .json files.
    mat, m_def, eff_filament_type = _resolve_slicer_material_defaults(sp.get("material"))

    brand = _safe_filename_part(str(sp.get("brand") or "Generic"))
    color_name = _safe_filename_part(str(sp.get("color_name") or "Color"))
    preset_name = _safe_filename_part(f"{app_prefix} #{sp.get('id')} {brand} {mat} {color_name}")[:110].rstrip(" ._-")
    preset_id = f"SP_FIL_{int(sp.get('id') or 0):04d}"

    color_hex = hex6(sp.get("rgba") or sp.get("hex") or sp.get("color_hex") or "#CCCCCC")
    raw_cost = sp.get("effective_cost_per_kg")
    if raw_cost is None or raw_cost == "":
        raw_cost = sp.get("cost_per_kg")
    cost_val = round(_safe_nonneg_float(raw_cost, 25.0), 2)
    density = get_material_density(mat)
    raw_flow = sp.get("flow_ratio")
    flow_ratio = _default_flow_for_spool(sp, mat, m_def)
    if raw_flow is not None:
        try:
            fv = float(raw_flow)
            if math.isfinite(fv) and 0.50 <= fv <= 1.50:
                flow_ratio = fv
        except (ValueError, TypeError):
            pass

    raw_nozzle = sp.get("nozzle_temp") if sp.get("nozzle_temp") is not None else sp.get("nozzle_temp_opt")
    nozzle_val = int(m_def["nozzle"])
    if raw_nozzle is not None:
        try:
            nt = int(raw_nozzle)
            if 150 <= nt <= 500:
                nozzle_val = nt
        except (ValueError, TypeError):
            pass
    nozzle_t = str(nozzle_val)

    raw_bed = sp.get("bed_temp") if sp.get("bed_temp") is not None else sp.get("bed_temp_opt")
    bed_val = int(m_def["bed"])
    if raw_bed is not None:
        try:
            bt = int(raw_bed)
            if 0 <= bt <= 200:
                bed_val = bt
        except (ValueError, TypeError):
            pass
    bed_t = str(bed_val)

    payload = {
        "type": "filament",
        "name": preset_name,
        "from": "User",
        "instantiation": "true",
        "inherits": m_def["inherits"],
        "filament_id": preset_id,
        "setting_id": preset_id,
        "filament_settings_id": [preset_name],
        "filament_vendor": [brand],
        "filament_type": [eff_filament_type],
        "default_filament_colour": [color_hex],
        "filament_colour": [color_hex],
        "filament_cost": [f"{cost_val:.2f}"],
        "filament_density": [f"{density:.2f}"],
        "filament_flow_ratio": [f"{flow_ratio:.3f}"],
        "nozzle_temperature": [nozzle_t],
        "nozzle_temperature_initial_layer": [nozzle_t],
        "hot_plate_temp": [bed_t],
        "hot_plate_temp_initial_layer": [bed_t],
        "textured_plate_temp": [bed_t],
        "textured_plate_temp_initial_layer": [bed_t],
        "version": version_str,
    }
    raw_pa = sp.get("pa_k")
    if raw_pa is not None:
        try:
            pa_val = float(raw_pa)
            if math.isfinite(pa_val) and 0.0 <= pa_val <= 2.0:
                payload["enable_pressure_advance"] = ["1"]
                payload["pressure_advance"] = [f"{pa_val:.4f}"]
        except (ValueError, TypeError):
            pass
    now_ts = int(time.time())
    uid_raw = str(user_id or "").strip()
    eff_uid = uid_raw if uid_raw.isdigit() else ""
    eff_sync = "update" if sync_mode == "update" else "create"
    base_id = _SLICER_MATERIAL_BASE_IDS.get(eff_filament_type, "GFSL99_02")
    info_text = (
        f"sync_info = {eff_sync}\n"
        f"user_id = {eff_uid}\n"
        f"setting_id = {preset_id}\n"
        f"base_id = {base_id}\n"
        f"updated_time = {now_ts}\n"
    )
    return preset_name, payload, info_text


def _resolve_slicer_appdata(appdata_override: Path | None = None) -> Path | None:
    if appdata_override is not None:
        return appdata_override
    if os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"])
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    xdg = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    return Path(xdg) if xdg else (Path.home() / ".config")


def _cleanup_duplicate_files_in_dir(f_dir: Path, extensions: tuple[str, ...]) -> int:
    """Remove legacy weight-suffixed and duplicate BambuSpool/SpoolPilot preset files in `f_dir`."""
    if not f_dir.is_dir():
        return 0
    removed = 0
    primary_ext = extensions[0]
    for prefix in ("SpoolPilot #*", "BambuSpool #*"):
        for ext in extensions:
            for p in list(f_dir.glob(f"{prefix}{ext}")):
                if _WEIGHT_SUFFIX_STEM_RE.match(p.stem):
                    try:
                        p.unlink(missing_ok=True)
                        removed += 1
                    except Exception:
                        pass
    by_sid: dict[int, list[Path]] = {}
    for prefix in ("SpoolPilot #*", "BambuSpool #*"):
        for p in f_dir.glob(f"{prefix}{primary_ext}"):
            m = _SPOOL_ID_STEM_RE.match(p.stem)
            if m:
                by_sid.setdefault(int(m.group(1)), []).append(p)
    for _sid, paths in by_sid.items():
        if len(paths) <= 1:
            continue
        def _mtime_key(fp: Path) -> tuple[float, str]:
            try:
                return (fp.stat().st_mtime, fp.name)
            except OSError:
                return (0.0, fp.name)
        paths.sort(key=_mtime_key, reverse=True)
        for stale in paths[1:]:
            try:
                stale.unlink(missing_ok=True)
                removed += 1
            except Exception:
                pass
            for side_ext in extensions[1:]:
                side_p = stale.with_suffix(side_ext)
                if side_p.is_file():
                    try:
                        side_p.unlink(missing_ok=True)
                        removed += 1
                    except Exception:
                        pass
    return removed


def cleanup_duplicate_slicer_presets(
    bambu_uid: str | None = None,
    appdata_override: Path | None = None,
) -> dict[str, Any]:
    """Sweep legacy weight-suffixed (`[850g]` / `(850g)`) and duplicate preset files across all installed slicers."""
    removed_by_slicer: dict[str, int] = {
        "bambu_studio": 0,
        "orcaslicer": 0,
        "creality_print": 0,
        "prusaslicer": 0,
    }
    bs_override = (appdata_override / "BambuStudio") if appdata_override is not None else None
    try:
        bs_clean = cleanup_duplicate_bambu_studio_presets(bambu_uid=bambu_uid, appdata_override=bs_override)
        removed_by_slicer["bambu_studio"] = int(bs_clean.get("removed_files") or 0)
    except Exception:
        pass

    base_appdata = _resolve_slicer_appdata(appdata_override)
    if base_appdata is not None:
        orca_user = base_appdata / "OrcaSlicer" / "user"
        if orca_user.is_dir():
            for child in orca_user.iterdir():
                if child.is_dir():
                    removed_by_slicer["orcaslicer"] += _cleanup_duplicate_files_in_dir(
                        child / "filament", (".json", ".info")
                    )
                    removed_by_slicer["orcaslicer"] += _cleanup_duplicate_files_in_dir(
                        child / "filament" / "base", (".json", ".info")
                    )
        creality_root = base_appdata / "Creality" / "Creality Print"
        if creality_root.is_dir():
            for ver_d in creality_root.iterdir():
                u_root = ver_d / "user"
                if u_root.is_dir():
                    for child in u_root.iterdir():
                        if child.is_dir():
                            removed_by_slicer["creality_print"] += _cleanup_duplicate_files_in_dir(
                                child / "filament", (".json", ".info")
                            )
        prusa_fil = base_appdata / "PrusaSlicer" / "filament"
        if prusa_fil.is_dir():
            removed_by_slicer["prusaslicer"] += _cleanup_duplicate_files_in_dir(prusa_fil, (".ini",))

    total_removed = sum(removed_by_slicer.values())
    return {
        "ok": True,
        "removed_files": total_removed,
        "removed_by_slicer": removed_by_slicer,
    }


def export_spools_to_orcaslicer(
    spools: list[dict[str, Any]],
    include_remaining_in_name: bool = False,
    appdata_override: Path | None = None,
) -> dict[str, Any]:
    _ = include_remaining_in_name  # Permanently disabled to prevent duplicate .json files on weight changes.
    base_appdata = _resolve_slicer_appdata(appdata_override)
    if base_appdata is None:
        return {"ok": False, "slicer": "orcaslicer", "written": 0, "error": "APPDATA not set"}

    orca_root = base_appdata / "OrcaSlicer"
    version_str = "2.2.0.0"
    conf_file = orca_root / "OrcaSlicer.conf"
    if conf_file.is_file():
        try:
            conf_json = json.loads(conf_file.read_text(encoding="utf-8-sig", errors="ignore"))
            raw_v = str((conf_json.get("header") or {}).get("version") or "").strip() if isinstance(conf_json, dict) else ""
            if re.match(r"^\d+\.\d+\.\d+", raw_v):
                parts = raw_v.split(".")
                version_str = ".".join((parts + ["0", "0", "0", "0"])[:4])
        except Exception:
            pass

    target_entries: list[tuple[Path, str]] = [(orca_root / "user" / "default" / "filament", "default")]
    seen_dirs: set[Path] = {target_entries[0][0]}
    user_root = orca_root / "user"
    if user_root.is_dir():
        for child in user_root.iterdir():
            if child.is_dir() and child.name.isdigit():
                sub = child / "filament"
                if sub not in seen_dirs:
                    seen_dirs.add(sub)
                    target_entries.append((sub, child.name))

    active_spools = [s for s in spools if not s.get("archived")]
    written = 0
    files_written = 0
    unchanged_count = 0
    removed_orphans = 0
    for f_dir, eff_uid in target_entries:
        try:
            f_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.debug("OrcaSlicer preset directory not writable (%s): %s", f_dir, exc)
            continue
        prepared: list[tuple[str, str, dict[str, Any]]] = []
        canonical_stems: set[str] = set()
        for sp in active_spools:
            p_name, data, _ = _build_json_filament_preset(
                sp,
                app_prefix="SpoolPilot",
                version_str=version_str,
                include_remaining_in_name=False,
                user_id=eff_uid,
            )
            raw_json = json.dumps(data, indent=2, ensure_ascii=False)
            canonical_stems.add(p_name)
            prepared.append((p_name, raw_json, sp))

        clean_dirs = [f_dir]
        if (f_dir / "base").is_dir():
            clean_dirs.append(f_dir / "base")
        for cdir in clean_dirs:
            for pattern in ("SpoolPilot #*.json", "SpoolPilot #*.info", "BambuSpool #*.json", "BambuSpool #*.info"):
                for old in cdir.glob(pattern):
                    if cdir == f_dir and old.stem in canonical_stems:
                        continue
                    try:
                        old.unlink(missing_ok=True)
                        removed_orphans += 1
                    except OSError:
                        pass

        for p_name, raw_json, sp in prepared:
            json_path = f_dir / f"{p_name}.json"
            info_path = f_dir / f"{p_name}.info"
            written += 1
            if json_path.is_file() and info_path.is_file():
                try:
                    info_existing = info_path.read_text(encoding="utf-8", errors="ignore")
                    is_marked_delete = bool(re.search(r"^\s*sync_info\s*=\s*delete\b", info_existing, re.MULTILINE | re.IGNORECASE))
                    if not is_marked_delete and json_path.read_text(encoding="utf-8", errors="ignore") == raw_json:
                        unchanged_count += 1
                        continue
                except OSError:
                    pass
            sync_mode = "update" if (json_path.is_file() or info_path.is_file()) else "create"
            _, _, info_txt = _build_json_filament_preset(
                sp,
                app_prefix="SpoolPilot",
                version_str=version_str,
                include_remaining_in_name=False,
                user_id=eff_uid,
                sync_mode=sync_mode,
            )
            try:
                json_path.write_text(raw_json, encoding="utf-8")
                info_path.write_text(info_txt, encoding="utf-8")
                files_written += 1
            except OSError:
                pass

    return {
        "ok": True,
        "slicer": "orcaslicer",
        "written": written,
        "files_written": files_written,
        "unchanged_count": unchanged_count,
        "removed_orphans": removed_orphans,
        "spools_count": len(active_spools),
        "target_folders": [str(d) for d, _ in target_entries],
    }


def export_spools_to_creality_print(
    spools: list[dict[str, Any]],
    include_remaining_in_name: bool = False,
    appdata_override: Path | None = None,
) -> dict[str, Any]:
    _ = include_remaining_in_name  # Permanently disabled to prevent duplicate .json files on weight changes.
    base_appdata = _resolve_slicer_appdata(appdata_override)
    if base_appdata is None:
        return {"ok": False, "slicer": "creality_print", "written": 0, "error": "APPDATA not set"}

    creality_root = base_appdata / "Creality" / "Creality Print"
    target_entries: list[tuple[Path, str, str]] = []
    if creality_root.is_dir():
        ver_dirs = [
            d for d in creality_root.iterdir()
            if d.is_dir() and re.match(r"^\d+(?:\.\d+)*$", d.name)
        ]
        ver_dirs.sort(key=lambda d: tuple(int(part) for part in d.name.split(".")), reverse=True)
        if ver_dirs:
            best_ver = ver_dirs[0]
            ver_parts = best_ver.name.split(".")
            ver_str = ".".join((ver_parts + ["0", "0", "0", "0"])[:4])
            default_dir = best_ver / "user" / "default" / "filament"
            target_entries.append((default_dir, ver_str, "default"))
            seen_creality = {default_dir}
            u_root = best_ver / "user"
            if u_root.is_dir():
                for child in u_root.iterdir():
                    if child.is_dir() and child.name.isdigit():
                        sub = child / "filament"
                        if sub not in seen_creality:
                            seen_creality.add(sub)
                            target_entries.append((sub, ver_str, child.name))
    if not target_entries:
        target_entries.append((creality_root / "6.0" / "user" / "default" / "filament", "6.0.0.0", "default"))

    active_spools = [s for s in spools if not s.get("archived")]
    written = 0
    files_written = 0
    unchanged_count = 0
    removed_orphans = 0
    for f_dir, ver_str, eff_uid in target_entries:
        try:
            f_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        prepared: list[tuple[str, str]] = []
        canonical_stems: set[str] = set()
        for sp in active_spools:
            p_name, data, _ = _build_json_filament_preset(
                sp, app_prefix="SpoolPilot", version_str=ver_str, include_remaining_in_name=False, user_id=eff_uid
            )
            raw_json = json.dumps(data, indent=2, ensure_ascii=False)
            canonical_stems.add(p_name)
            prepared.append((p_name, raw_json))

        for pattern in ("SpoolPilot #*.json", "SpoolPilot #*.info", "BambuSpool #*.json", "BambuSpool #*.info"):
            for old in f_dir.glob(pattern):
                if old.stem in canonical_stems and old.suffix == ".json":
                    continue
                try:
                    old.unlink(missing_ok=True)
                    removed_orphans += 1
                except OSError:
                    pass

        for p_name, raw_json in prepared:
            json_path = f_dir / f"{p_name}.json"
            written += 1
            if json_path.is_file():
                try:
                    if json_path.read_text(encoding="utf-8", errors="ignore") == raw_json:
                        unchanged_count += 1
                        continue
                except OSError:
                    pass
            try:
                json_path.write_text(raw_json, encoding="utf-8")
                files_written += 1
            except OSError:
                pass

    return {
        "ok": True,
        "slicer": "creality_print",
        "written": written,
        "files_written": files_written,
        "unchanged_count": unchanged_count,
        "removed_orphans": removed_orphans,
        "spools_count": len(active_spools),
        "target_folders": [str(d) for d, _, _ in target_entries],
    }


def export_spools_to_prusaslicer(
    spools: list[dict[str, Any]],
    include_remaining_in_name: bool = False,
    appdata_override: Path | None = None,
) -> dict[str, Any]:
    _ = include_remaining_in_name  # Permanently disabled so spool weight changes never spawn duplicate .ini files.
    base_appdata = _resolve_slicer_appdata(appdata_override)
    if base_appdata is None:
        return {"ok": False, "slicer": "prusaslicer", "written": 0, "error": "APPDATA not set"}

    cfg_dir = base_appdata / "PrusaSlicer"
    fil_dir = cfg_dir / "filament"
    try:
        fil_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "slicer": "prusaslicer", "written": 0, "error": f"Cannot create PrusaSlicer folder: {exc}"}
    try:
        (fil_dir / "SpoolPilot_Config_Bundle.ini").unlink(missing_ok=True)
    except OSError:
        pass

    active_spools = [s for s in spools if not s.get("archived")]
    bundle_lines: list[str] = ["# generated by SpoolPilot v8.3.78 — PrusaSlicer Filament Config Bundle", ""]
    prepared: list[tuple[str, str]] = []
    canonical_stems: set[str] = set()
    written = 0

    for sp in active_spools:
        mat_s, m_def, base_key = _resolve_slicer_material_defaults(sp.get("material"))
        mat = _safe_ini_part(mat_s)
        brand = _safe_ini_part(_safe_filename_part(str(sp.get("brand") or "Generic")))
        color_name = _safe_ini_part(_safe_filename_part(str(sp.get("color_name") or "Color")))
        rem_g = int(round(_safe_nonneg_float(sp.get("remaining_g"), 0.0)))
        preset_name = _safe_ini_part(_safe_filename_part(f"SpoolPilot #{sp.get('id')} {brand} {mat} {color_name}"))[:110].rstrip(" ._-")

        color_hex = hex6(sp.get("rgba") or sp.get("hex") or sp.get("color_hex") or "#CCCCCC")
        raw_cost = sp.get("effective_cost_per_kg")
        if raw_cost is None or raw_cost == "":
            raw_cost = sp.get("cost_per_kg")
        cost_val = round(_safe_nonneg_float(raw_cost, 25.0), 2)
        density = get_material_density(mat)

        raw_diam = sp.get("diameter_mm")
        diam_val = 1.75
        if raw_diam is not None:
            try:
                dv = float(raw_diam)
                if math.isfinite(dv) and 0.5 <= dv <= 5.0:
                    diam_val = dv
            except (ValueError, TypeError):
                pass

        raw_flow = sp.get("flow_ratio")
        flow_ratio = _default_flow_for_spool(sp, mat, m_def)
        if raw_flow is not None:
            try:
                fv = float(raw_flow)
                if math.isfinite(fv) and 0.50 <= fv <= 1.50:
                    flow_ratio = fv
            except (ValueError, TypeError):
                pass

        raw_nozzle = sp.get("nozzle_temp") if sp.get("nozzle_temp") is not None else sp.get("nozzle_temp_opt")
        nozzle_t = int(m_def["nozzle"])
        if raw_nozzle is not None:
            try:
                nt = int(raw_nozzle)
                if 150 <= nt <= 500:
                    nozzle_t = nt
            except (ValueError, TypeError):
                pass

        raw_bed = sp.get("bed_temp") if sp.get("bed_temp") is not None else sp.get("bed_temp_opt")
        bed_t = int(m_def["bed"])
        if raw_bed is not None:
            try:
                bt = int(raw_bed)
                if 0 <= bt <= 200:
                    bed_t = bt
            except (ValueError, TypeError):
                pass

        kv_lines = [
            f"filament_type = {base_key}",
            f"filament_vendor = {brand}",
            f"filament_colour = {color_hex}",
            f"filament_diameter = {diam_val:.2f}",
            f"filament_density = {density:.2f}",
            f"filament_cost = {cost_val:.2f}",
            f"extrusion_multiplier = {flow_ratio:.3f}",
            f"temperature = {nozzle_t}",
            f"first_layer_temperature = {nozzle_t}",
            f"bed_temperature = {bed_t}",
            f"first_layer_bed_temperature = {bed_t}",
            f'filament_notes = "Synced from SpoolPilot spool #{sp.get("id")} ({rem_g}g remaining)"',
        ]
        raw_pa = sp.get("pa_k")
        if raw_pa is not None:
            try:
                pa_val = float(raw_pa)
                if math.isfinite(pa_val) and 0.0 <= pa_val <= 2.0:
                    kv_lines.append(f'start_filament_gcode = "M900 K{pa_val:.4f} ; SpoolPilot PA K-factor"')
            except (ValueError, TypeError):
                pass
        ini_text = "# generated by SpoolPilot v8.3.78\n" + "\n".join(kv_lines) + "\n"
        canonical_stems.add(preset_name)
        prepared.append((preset_name, ini_text))

        bundle_lines.append(f"[filament:{preset_name}]")
        bundle_lines.extend(kv_lines)
        bundle_lines.append("")
        written += 1

    removed_orphans = 0
    for pattern in ("SpoolPilot #*.ini", "BambuSpool #*.ini"):
        for old in fil_dir.glob(pattern):
            if old.stem in canonical_stems:
                continue
            try:
                old.unlink(missing_ok=True)
                removed_orphans += 1
            except OSError:
                pass

    for preset_name, ini_text in prepared:
        ini_path = fil_dir / f"{preset_name}.ini"
        if ini_path.is_file():
            try:
                if ini_path.read_text(encoding="utf-8", errors="ignore") == ini_text:
                    continue
            except OSError:
                pass
        try:
            ini_path.write_text(ini_text, encoding="utf-8")
        except OSError:
            pass

    bundle_path = cfg_dir / "SpoolPilot_Config_Bundle.ini"
    try:
        bundle_path.write_text("\n".join(bundle_lines), encoding="utf-8")
    except OSError:
        pass

    return {
        "ok": True,
        "slicer": "prusaslicer",
        "written": written,
        "removed_orphans": removed_orphans,
        "spools_count": len(active_spools),
        "bundle_path": str(bundle_path),
        "target_folders": [str(fil_dir)],
    }


def export_spools_to_all_slicers(
    spools: list[dict[str, Any]],
    bambu_uid: str | None = None,
    include_remaining_in_name: bool = False,
    target_slicers: list[str] | None = None,
    appdata_override: Path | None = None,
    printer_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Export spools across Bambu Studio, OrcaSlicer, PrusaSlicer, and Creality Print."""
    _ = include_remaining_in_name  # Permanently disabled so spool weight changes never create duplicate presets.
    targets = [s.lower() for s in target_slicers] if target_slicers else ["bambu_studio", "orcaslicer", "prusaslicer", "creality_print"]
    results: dict[str, Any] = {}
    counts_by_slicer: dict[str, int] = {}
    total_written = 0

    if "bambu_studio" in targets:
        bs_res = export_spools_to_bambu_studio_presets(
            spools,
            bambu_uid=bambu_uid,
            include_grams_in_name=False,
            appdata_override=(appdata_override / "BambuStudio") if appdata_override is not None else None,
            printer_spec=printer_spec,
        )
        results["bambu_studio"] = bs_res
        bs_written = int(
            bs_res.get("exported_count")
            if bs_res.get("exported_count") is not None
            else (bs_res.get("presets_written") or 0)
        )
        counts_by_slicer["bambu_studio"] = bs_written
        total_written += bs_written

    if "orcaslicer" in targets:
        orca_res = export_spools_to_orcaslicer(spools, False, appdata_override=appdata_override)
        results["orcaslicer"] = orca_res
        orca_written = int(orca_res.get("written") or 0)
        counts_by_slicer["orcaslicer"] = orca_written
        total_written += orca_written

    if "prusaslicer" in targets:
        prusa_res = export_spools_to_prusaslicer(spools, False, appdata_override=appdata_override)
        results["prusaslicer"] = prusa_res
        prusa_written = int(prusa_res.get("written") or 0)
        counts_by_slicer["prusaslicer"] = prusa_written
        total_written += prusa_written

    if "creality_print" in targets:
        cr_res = export_spools_to_creality_print(spools, False, appdata_override=appdata_override)
        results["creality_print"] = cr_res
        cr_written = int(cr_res.get("written") or 0)
        counts_by_slicer["creality_print"] = cr_written
        total_written += cr_written

    any_ok = any(bool(r.get("ok")) for r in results.values()) if results else False
    return {
        "ok": any_ok,
        "total_written": total_written,
        "total_exported": total_written,
        "slicers": results,
        "counts_by_slicer": counts_by_slicer,
    }
