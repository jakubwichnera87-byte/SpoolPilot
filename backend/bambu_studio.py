"""Deep local Bambu Studio integration & Smart Multi-Model Plate Bridge for Windows.

Provides:
- Recent Bambu Studio .3mf projects inspector (thumbnails, grams per slot, time, PLN cost)
- Pre-flight spool sufficiency & drying readiness check
- Active Bambu Studio slicer presets, K-Factor/Flow Ratio calibrations & AMS 4x4 flush matrix
- Universal Bambu Studio launcher supporting .3mf, .stl, .step, .stp, .obj, .amf + multi-file plates!
- Smart A1 Mini Plate Packager: injects active AMS Lite spools (colors + PLN/kg costs) into raw .stl/.obj plates!
- 1-Click Export of BambuSpool spools into Bambu Studio User Filament Presets (with PLN/kg costs!)
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .bambu_cloud import color_distance, hex6
from .db import ensure_dirs, get_data_dir
from .mesh_engine import SUPPORTED_3D_EXTS, build_smart_studio_3mf
from .threemf import parse_3mf_file

logger = logging.getLogger(__name__)

_PROJECT_CACHE_MAX = 128
_project_cache: dict[tuple[str, float], dict[str, Any]] = {}
_sys_filament_index_cache: dict[str, dict[str, Any]] | None = None
STUDIO_OPEN_EXTS = {".3mf", ".stl", ".step", ".stp", ".obj", ".amf", ".svg"}


def find_bambu_studio_exe() -> Path | None:
    candidates: list[Path] = [
        Path(r"C:\Program Files\Bambu Studio\bambu-studio.exe"),
    ]
    local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
    if local_app:
        candidates.append(Path(local_app) / "Programs" / "Bambu Studio" / "bambu-studio.exe")
    candidates.extend(
        [
            Path(r"C:\Program Files (x86)\Bambu Studio\bambu-studio.exe"),
            Path("/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"),
        ]
    )
    for c in candidates:
        if c.is_file():
            return c
    for wname in ("bambu-studio", "BambuStudio"):
        found = shutil.which(wname)
        if found:
            return Path(found)
    return None


def get_bambu_studio_appdata_dir() -> Path | None:
    env_dir = (os.environ.get("BAMBUSPOOL_STUDIO_APPDATA_DIR") or "").strip()
    if env_dir:
        return Path(env_dir)
    appdata = (os.environ.get("APPDATA") or "").strip()
    if appdata:
        return Path(appdata) / "BambuStudio"
    if sys.platform == "darwin":
        mac_dir = Path.home() / "Library" / "Application Support" / "BambuStudio"
        return mac_dir if mac_dir.exists() else None
    xdg = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    linux_dir = (Path(xdg) if xdg else (Path.home() / ".config")) / "BambuStudio"
    return linux_dir if linux_dir.exists() else None


def _read_studio_conf(appdata_override: Path | None = None) -> dict[str, Any]:
    studio_root = appdata_override if appdata_override is not None else get_bambu_studio_appdata_dir()
    if studio_root is None:
        return {}
    conf_path = studio_root / "BambuStudio.conf"
    if not conf_path.is_file():
        return {}
    try:
        raw = conf_path.read_text(encoding="utf-8-sig", errors="ignore").lstrip()
        if not raw:
            return {}
        data, _ = json.JSONDecoder().raw_decode(raw)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.debug("Failed to parse BambuStudio.conf: %s", exc)
        return {}


def detect_bambu_studio_preset_version(appdata_override: Path | None = None) -> str:
    """Dynamically detect installed Bambu Studio version from `BBL.json` / `BambuStudio.conf`
    so `BambuStudio.dll` 2.09+ never rejects user presets with `version mismatch with app version`.
    """
    studio_root = appdata_override if appdata_override is not None else get_bambu_studio_appdata_dir()
    found_versions: list[tuple[tuple[int, ...], str]] = []

    def _consider(raw_ver: Any) -> None:
        v_str = str(raw_ver or "").strip()
        if not re.match(r"^\d+\.\d+\.\d+\.\d+$", v_str):
            return
        try:
            parts = tuple(int(x) for x in v_str.split("."))
            if parts[0] >= 1:
                found_versions.append((parts, v_str))
        except ValueError:
            pass

    # 1. Check BambuStudio.conf `app.version` (exact running app version, e.g. "02.09.02.62")
    conf = _read_studio_conf(appdata_override=appdata_override)
    app_block = conf.get("app")
    if isinstance(app_block, dict):
        _consider(app_block.get("version"))
    _consider(conf.get("version"))

    # 2. Check `%APPDATA%\BambuStudio\system\BBL.json` and installed `resources\profiles\BBL.json`
    bbl_candidates: list[Path] = [studio_root / "system" / "BBL.json"] if studio_root is not None else []
    if appdata_override is None:
        bbl_candidates.append(Path(r"C:\Program Files\Bambu Studio\resources\profiles\BBL.json"))
        local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
        if local_app:
            bbl_candidates.append(Path(local_app) / "Programs" / "Bambu Studio" / "resources" / "profiles" / "BBL.json")
        bbl_candidates.append(Path(r"C:\Program Files (x86)\Bambu Studio\resources\profiles\BBL.json"))
    for bbl_p in bbl_candidates:
        if bbl_p.is_file():
            try:
                raw = bbl_p.read_text(encoding="utf-8-sig", errors="ignore").lstrip()
                if raw:
                    data, _ = json.JSONDecoder().raw_decode(raw)
                    if isinstance(data, dict):
                        _consider(data.get("version"))
            except Exception:
                continue

    if found_versions:
        found_versions.sort(key=lambda item: item[0], reverse=True)
        return found_versions[0][1]
    return "02.09.00.89"


def _parse_flush_matrix(raw_matrix: str | None, colors_csv: str | None) -> list[list[float]]:
    if not raw_matrix:
        return []
    try:
        vals = [round(float(x), 0) for x in raw_matrix.split("|") if x.strip() != ""]
        n = int(len(vals) ** 0.5)
        if n >= 2 and n * n == len(vals):
            return [vals[i * n : (i + 1) * n] for i in range(n)]
    except Exception:
        pass
    return []


_STUDIO_PA_FAMILY = {"NYLON", "PA", "PA6", "PA12", "PAHT", "PA-CF", "PA6-CF", "PA12-CF", "PAHT-CF", "PA6-GF"}


def _studio_materials_compatible(req_mat: str, spool_mat: str) -> bool:
    a = (req_mat or "").strip().upper().strip().partition(" ")[0].replace("PET-G", "PETG")
    b = (spool_mat or "").strip().upper().strip().partition(" ")[0].replace("PET-G", "PETG")
    if not a or not b:
        return False
    if a == b:
        return True
    if a in _STUDIO_PA_FAMILY and b in _STUDIO_PA_FAMILY:
        return True
    if a.startswith(f"{b}-") or a.startswith(f"{b}+") or b.startswith(f"{a}-") or b.startswith(f"{a}+"):
        return True
    return False


def inspect_3mf_with_spools(
    file_path: Path,
    spools: list[dict[str, Any]],
    default_cost_kg: float = 60.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
    display_filename: str | None = None,
    ephemeral: bool = False,
) -> dict[str, Any]:
    """Parse a .3mf file and match each required filament slot against user's spools + drying state."""
    ensure_dirs()
    data_dir = get_data_dir()
    stat = file_path.stat()
    is_ephemeral = ephemeral or file_path.name.startswith("upload_")
    cache_key = (str(file_path), round(stat.st_mtime, 2))

    if not is_ephemeral and cache_key in _project_cache:
        base = dict(_project_cache[cache_key])
    else:
        parsed = parse_3mf_file(file_path)
        thumb_url = None
        if parsed.thumbnail_bytes and not is_ephemeral:
            h = hashlib.md5(str(file_path).encode("utf-8")).hexdigest()[:12]
            tname = f"bs_{h}.png"
            thumbs_dir = data_dir / "thumbnails"
            thumbs_dir.mkdir(parents=True, exist_ok=True)
            tpath = thumbs_dir / tname
            tpath.write_bytes(parsed.thumbnail_bytes)
            thumb_url = f"/thumbnails/{tname}"

        fname = display_filename or file_path.name
        stem = fname[:-10] if fname.lower().endswith(".gcode.3mf") else (fname[:-4] if fname.lower().endswith(".3mf") else fname)
        base = {
            "path": str(file_path),
            "filename": fname,
            "title": parsed.title or stem.replace("_", " "),
            "size_mb": round(stat.st_size / (1024 * 1024), 2),
            "modified_ts": stat.st_mtime,
            "is_sliced": parsed.total_grams > 0 or bool(parsed.slots),
            "total_grams": round(parsed.total_grams, 2),
            "estimated_time_sec": parsed.estimated_time_sec or 0,
            "total_layers": parsed.total_layers or 0,
            "thumbnail_url": thumb_url,
            "raw_slots": [
                {
                    "slot_id": s.slot_id,
                    "used_g": s.used_g,
                    "used_m": s.used_m,
                    "filament_type": s.filament_type or "PLA",
                    "color_hex": s.color_hex or "#CCCCCC",
                    "sliced_flow_ratio": s.flow_ratio,
                }
                for s in parsed.slots
            ],
        }
        if not is_ephemeral:
            while len(_project_cache) >= _PROJECT_CACHE_MAX:
                oldest_k = next(iter(_project_cache))
                _project_cache.pop(oldest_k, None)
            _project_cache[cache_key] = dict(base)

    slot_checks: list[dict[str, Any]] = []
    allocated_by_spool: dict[int, float] = {}
    filament_cost_pln = 0.0
    all_sufficient = True
    any_drying_due = False
    any_flow_mismatch = False

    def _avail_g(sp: dict[str, Any]) -> float:
        raw_v = sp.get("free_after_queue_g")
        raw_av = float((raw_v if raw_v is not None else sp.get("remaining_g")) or 0.0)
        return max(0.0, raw_av - allocated_by_spool.get(int(sp["id"]), 0.0))

    for rs in base["raw_slots"]:
        wanted_mat = (rs["filament_type"] or "PLA").strip()
        wanted_col = rs["color_hex"]
        req_g = max(0.0, float(rs.get("used_g") or 0.0))

        compat_spools = [
            sp for sp in spools
            if not sp.get("archived") and _studio_materials_compatible(wanted_mat, str(sp.get("material") or ""))
        ]
        best_sp: dict[str, Any] | None = None
        if compat_spools:
            best_sp = min(
                compat_spools,
                key=lambda sp: (
                    0 if _avail_g(sp) >= req_g else 1,
                    color_distance(sp.get("hex") or sp.get("rgba") or "#FFFFFF", wanted_col)
                    + (-15.0 if sp.get("assigned_slots") else 0.0),
                    -_avail_g(sp),
                ),
            )

        if best_sp is not None:
            eff_c = best_sp.get("effective_cost_per_kg")
            eff_rate = float(eff_c) if eff_c is not None else (float(best_sp["cost_per_kg"]) if best_sp.get("cost_per_kg") is not None else default_cost_kg)
        else:
            eff_rate = default_cost_kg
        scost = round((req_g / 1000.0) * eff_rate, 2)
        filament_cost_pln = round(filament_cost_pln + scost, 2)

        rem_g = _avail_g(best_sp) if best_sp else 0.0
        enough = bool(best_sp is not None and rem_g >= req_g)
        if best_sp is not None and req_g > 0:
            allocated_by_spool[int(best_sp["id"])] = allocated_by_spool.get(int(best_sp["id"]), 0.0) + min(rem_g, req_g)

        drying_meta = (best_sp.get("drying") or {}) if best_sp else {}
        dry_due = bool(best_sp and (drying_meta.get("needs_drying") or drying_meta.get("is_due")))
        if dry_due:
            any_drying_due = True
        if best_sp is None or (not enough and req_g > 0):
            all_sufficient = False

        sp_flow: float | None = None
        if best_sp is not None and best_sp.get("flow_ratio") is not None:
            try:
                f_sp = float(best_sp["flow_ratio"])
                if math.isfinite(f_sp) and 0.50 <= f_sp <= 1.50:
                    sp_flow = round(f_sp, 4)
            except (ValueError, TypeError):
                pass
        sl_flow = rs.get("sliced_flow_ratio")
        flow_mismatch = bool(sl_flow is not None and sp_flow is not None and abs(float(sl_flow) - sp_flow) >= 0.015)
        if flow_mismatch:
            any_flow_mismatch = True

        slot_checks.append(
            {
                **rs,
                "matched_spool_id": best_sp["id"] if best_sp else None,
                "matched_spool_name": (
                    f"{best_sp.get('brand', '')} {best_sp.get('material', '')} {best_sp.get('subtype', '')} — {best_sp.get('color_name', '')}".strip()
                    if best_sp
                    else "Brak pasującej szpuli"
                ),
                "matched_remaining_g": round(rem_g, 1),
                "spool_flow_ratio": sp_flow,
                "flow_mismatch": flow_mismatch,
                "drying_due": dry_due,
                "enough_filament": enough,
                "cost_pln": scost,
            }
        )

    est_sec = int(base["estimated_time_sec"] or 0)
    energy_kwh = round((est_sec / 3600.0) * (avg_watts / 1000.0), 3) if est_sec > 0 else 0.0
    energy_pln = round(energy_kwh * energy_rate_kwh, 2)

    return {
        **base,
        "slots": slot_checks,
        "filament_cost_pln": filament_cost_pln,
        "energy_kwh": energy_kwh,
        "energy_cost_pln": energy_pln,
        "total_cost_pln": round(filament_cost_pln + energy_pln, 2),
        "can_print_now": all_sufficient if base["is_sliced"] else None,
        "drying_warning": any_drying_due,
        "flow_warning": any_flow_mismatch,
    }


def get_bambu_studio_overview(
    spools: list[dict[str, Any]],
    default_cost_kg: float = 60.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
) -> dict[str, Any]:
    exe = find_bambu_studio_exe()
    conf = _read_studio_conf()
    presets = conf.get("presets") if isinstance(conf.get("presets"), dict) else {}

    colors_csv = str(presets.get("filament_colors") or "")
    preset_colors = [hex6(c) for c in colors_csv.split(",") if c.strip()]
    preset_filaments = presets.get("filaments") if isinstance(presets.get("filaments"), list) else []
    flush_matrix = _parse_flush_matrix(presets.get("flush_volumes_matrix"), colors_csv)

    raw_recent = conf.get("recent_projects") or {}
    candidate_paths: list[Path] = []
    seen_lower: set[str] = set()

    if isinstance(raw_recent, dict):
        for k in sorted(raw_recent.keys()):
            p_str = str(raw_recent[k] or "").strip()
            if p_str:
                p = Path(p_str)
                if p.suffix.lower() == ".3mf" and p.is_file() and p_str.lower() not in seen_lower:
                    seen_lower.add(p_str.lower())
                    candidate_paths.append(p)

    ensure_dirs()
    data_dir = get_data_dir()
    for folder in (data_dir / "downloads", data_dir / "library"):
        if not folder.is_dir():
            continue
        def _safe_mtime(p: Path) -> float:
            try:
                return p.stat().st_mtime
            except OSError:
                return 0.0
        for dl_f in sorted(folder.glob("*.3mf"), key=_safe_mtime, reverse=True)[:12]:
            if str(dl_f).lower() not in seen_lower:
                seen_lower.add(str(dl_f).lower())
                candidate_paths.insert(0, dl_f)

    calibrations: list[dict[str, Any]] = []
    raw_calis = conf.get("calis") if isinstance(conf.get("calis"), list) else []
    for cal in raw_calis:
        if not isinstance(cal, dict):
            continue
        try:
            fr = round(float(cal.get("flow_ratio") or 0.98), 3)
        except (ValueError, TypeError):
            fr = 0.98
        for pr_item in (cal.get("presets") if isinstance(cal.get("presets"), list) else []):
            if isinstance(pr_item, dict):
                try:
                    nd = round(float(pr_item.get("nozzle_diameter") or 0.4), 2)
                except (ValueError, TypeError):
                    nd = 0.4
                calibrations.append(
                    {
                        "dev_id": cal.get("dev_id") or "",
                        "filament_name": pr_item.get("name") or "",
                        "filament_id": pr_item.get("filament_id") or "",
                        "nozzle_diameter": nd,
                        "tray_id": pr_item.get("tray_id"),
                        "flow_ratio": fr,
                    }
                )

    ams_filament_ids = conf.get("ams_filament_ids") if isinstance(conf.get("ams_filament_ids"), dict) else {}

    custom_profiles: list[dict[str, str]] = []
    studio_root = get_bambu_studio_appdata_dir()
    user_dir = (studio_root / "user") if studio_root is not None else None
    if user_dir is not None and user_dir.is_dir():
        for sub in user_dir.iterdir():
            if not sub.is_dir():
                continue
            for cat, cat_pl in (("filament", "Profil filamentu"), ("process", "Profil druku")):
                cdir = sub / cat
                if cdir.is_dir():
                    for jf in list(cdir.rglob("*.json"))[:40]:
                        custom_profiles.append({"name": jf.stem, "category": cat_pl, "account": sub.name})

    projects_out: list[dict[str, Any]] = []
    for p in candidate_paths[:20]:
        try:
            projects_out.append(
                inspect_3mf_with_spools(p, spools, default_cost_kg, energy_rate_kwh, avg_watts)
            )
        except Exception as exc:
            logger.debug("Skipping .3mf project %s: %s", p, exc)

    return {
        "installed": exe is not None,
        "exe_path": str(exe) if exe else None,
        "machine_preset": presets.get("machine") or "Bambu Lab A1 mini 0.4 nozzle",
        "process_preset": presets.get("process") or "",
        "filament_presets": preset_filaments,
        "filament_colors": preset_colors,
        "flush_matrix_mm3": flush_matrix,
        "calibrations": calibrations,
        "ams_filament_ids": ams_filament_ids,
        "custom_profiles": custom_profiles,
        "recent_projects": projects_out,
    }


def launch_bambu_studio(project_path: str | None = None) -> dict[str, Any]:
    """Launches Bambu Studio empty or with any supported 3D model (.3mf, .stl, .step, .stp, .obj, .amf)."""
    exe = find_bambu_studio_exe()
    if exe is None:
        return {"ok": False, "error": "Bambu Studio installation not found."}
    args = [str(exe)]
    if project_path:
        raw_p = str(project_path).strip()
        if any(ch in raw_p for ch in ("\x00", "\r", "\n")):
            return {"ok": False, "error": "Invalid characters in the project path."}
        p = Path(raw_p).resolve()
        if p.name.startswith("-") or not p.is_file() or p.suffix.lower() not in STUDIO_OPEN_EXTS:
            return {"ok": False, "error": f"Model file does not exist or has an unsupported extension: {project_path}"}
        args.append(str(p))
    try:
        subprocess.Popen(args, cwd=str(exe.parent), close_fds=True)
        return {"ok": True, "launched": args}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def launch_bambu_studio_smart_plate(
    file_paths: list[str],
    active_spools: list[dict[str, Any]],
    inject_spools: bool = True,
    plate_name: str = "BambuSpool_Stol_A1Mini.3mf",
    printer_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Opens 1 or multiple 3D models onto a Bambu Studio plate!
    - For single .stl / .step / .obj / .3mf downloads (like Printables!), passes the resolved file path
      directly to `bambu-studio.exe` (with `cwd=exe.parent`) so Bambu Studio 2.07's native C++ importer
      loads 100% of meshes onto the current/active plate reliably (even when Bambu Studio is already open!).
    - For multi-model Plate Basket (`len(valid) > 1` and `inject_spools=True`), packs all meshes onto a
      standard Generic 3MF + `Metadata/model_settings.config` + AMS Lite spools!
    """
    exe = find_bambu_studio_exe()
    if exe is None:
        return {"ok": False, "error": "Bambu Studio installation not found."}

    valid: list[Path] = []
    for fp in file_paths:
        raw_fp = str(fp or "").strip()
        if not raw_fp or any(ch in raw_fp for ch in ("\x00", "\r", "\n")):
            continue
        p = Path(raw_fp).resolve()
        if not p.name.startswith("-") and p.is_file() and p.suffix.lower() in STUDIO_OPEN_EXTS:
            valid.append(p)

    if not valid:
        return {"ok": False, "error": "No valid 3D files to open."}

    # Multi-model Plate Basket: pack multiple .stl/.obj/.3mf meshes into one arranged plate with AMS spools!
    if inject_spools and len(valid) > 1 and all(p.suffix.lower() in {".stl", ".obj", ".3mf"} for p in valid):
        stem_base = Path(plate_name).stem if plate_name else "BambuSpool_Stol"
        unique_plate_name = f"{stem_base}_{int(time.time() * 1000)}.3mf"
        smart_3mf = build_smart_studio_3mf(valid, active_spools, output_name=unique_plate_name, printer_spec=printer_spec)
        if smart_3mf and smart_3mf.is_file():
            try:
                subprocess.Popen([str(exe), str(smart_3mf.resolve())], cwd=str(exe.parent), close_fds=True)
            except Exception as exc:
                return {"ok": False, "error": f"Failed to launch Bambu Studio: {exc}"}
            return {
                "ok": True,
                "mode": "smart_multi_plate_3mf",
                "plate_path": str(smart_3mf.resolve()),
                "models_count": len(valid),
            }

    # Direct native Bambu Studio CLI import — 100% guaranteed to appear on Bambu Studio 2.07 build plate!
    args = [str(exe)] + [str(p) for p in valid]
    try:
        subprocess.Popen(args, cwd=str(exe.parent), close_fds=True)
    except Exception as exc:
        return {"ok": False, "error": f"Failed to launch Bambu Studio: {exc}"}
    return {
        "ok": True,
        "mode": "direct_native_import",
        "plate_path": str(valid[0]),
        "models_count": len(valid),
    }


def _load_system_filament_index() -> dict[str, dict[str, Any]]:
    """Scan installed Bambu Studio BBL filament profiles once to resolve real `inherits`, `setting_id`, and `filament_id`."""
    global _sys_filament_index_cache
    if _sys_filament_index_cache is not None:
        return _sys_filament_index_cache

    index: dict[str, dict[str, Any]] = {}
    raw_by_stem: dict[str, dict[str, Any]] = {}
    cand_dirs: list[Path] = []
    studio_appdata = get_bambu_studio_appdata_dir()
    if studio_appdata is not None:
        cand_dirs.append(studio_appdata / "system" / "BBL" / "filament")
    cand_dirs.append(Path(r"C:\Program Files\Bambu Studio\resources\profiles\BBL\filament"))
    local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
    if local_app:
        cand_dirs.append(Path(local_app) / "Programs" / "Bambu Studio" / "resources" / "profiles" / "BBL" / "filament")
    cand_dirs.append(Path(r"C:\Program Files (x86)\Bambu Studio\resources\profiles\BBL\filament"))
    prof_dir = next((d for d in cand_dirs if d.is_dir()), None)
    if prof_dir is not None:
        try:
            for jf in prof_dir.rglob("*.json"):
                try:
                    data = json.loads(jf.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                raw_by_stem[jf.stem] = data
                pname = str(data.get("name") or "").strip()
                if pname:
                    raw_by_stem[pname] = data

            def _resolve_field(entry: dict[str, Any], field_name: str, depth: int = 0) -> Any:
                if depth > 6 or not isinstance(entry, dict):
                    return None
                val = entry.get(field_name)
                if val:
                    return val
                parent_key = str(entry.get("inherits") or "").strip()
                if parent_key and parent_key in raw_by_stem:
                    return _resolve_field(raw_by_stem[parent_key], field_name, depth + 1)
                return None

            for key_name, data in raw_by_stem.items():
                pname = str(data.get("name") or "").strip()
                if not pname or data.get("instantiation") == "false":
                    continue
                setting_id = str(data.get("setting_id") or "").strip()
                fil_id = str(_resolve_field(data, "filament_id") or "").strip()
                if not fil_id and setting_id:
                    fil_id = setting_id.split("_")[0]
                compat = _resolve_field(data, "compatible_printers")
                index[pname] = {
                    "name": pname,
                    "setting_id": setting_id,
                    "filament_id": fil_id,
                    "base_id": setting_id or fil_id,
                    "compatible_printers": compat if isinstance(compat, list) else [],
                }
        except Exception as exc:
            logger.debug("BBL system filament profile scan skipped: %s", exc)

    _sys_filament_index_cache = index
    return index


_FALLBACK_FILAMENT_BASE_CODES: dict[tuple[bool, str], tuple[str, str, str]] = {
    # (is_bambu_brand, material) -> (default_preset_prefix, filament_id, parent_setting_base_id)
    (True, "PLA"): ("Bambu PLA Basic", "GFA00", "GFSA00_02"),
    (False, "PLA"): ("Generic PLA", "GFL99", "GFSL99_02"),
    (True, "PLA-CF"): ("Bambu PLA-CF", "GFA50", "GFSA50_02"),
    (False, "PLA-CF"): ("Generic PLA-CF", "GFL98", "GFSL98_00"),
    (True, "PETG"): ("Bambu PETG HF", "GFG02", "GFSG02_06"),
    (False, "PETG"): ("Generic PETG", "GFG99", "GFSG99_02"),
    (True, "PETG-CF"): ("Bambu PETG-CF", "GFG50", "GFSG50_02"),
    (False, "PETG-CF"): ("Generic PETG-CF", "GFG98", "GFSG98_00"),
    (True, "PCTG"): ("Generic PCTG", "GFG97", "GFSG97_00"),
    (False, "PCTG"): ("Generic PCTG", "GFG97", "GFSG97_00"),
    (True, "TPU"): ("Bambu TPU 95A", "GFU01", "GFSU01_00"),
    (False, "TPU"): ("Generic TPU", "GFU99", "GFSU99_02"),
    (True, "ABS"): ("Bambu ABS", "GFB00", "GFSB00_00"),
    (False, "ABS"): ("Generic ABS", "GFB99", "GFSB99_00"),
    (True, "ASA"): ("Bambu ASA", "GFB01", "GFSB01_00"),
    (False, "ASA"): ("Generic ASA", "GFB98", "GFSB98_00"),
    (True, "HIPS"): ("Generic HIPS", "GFS98", "GFSS98_00"),
    (False, "HIPS"): ("Generic HIPS", "GFS98", "GFSS98_00"),
    (True, "PC"): ("Bambu PC", "GFC00", "GFSC00_00"),
    (False, "PC"): ("Generic PC", "GFC99", "GFSC99_00"),
    (True, "PA"): ("Bambu PAHT-CF", "GFN04", "GFSN04_00"),
    (False, "PA"): ("Generic PA", "GFN99", "GFSN99_00"),
    (True, "PPA-CF"): ("Bambu PPA-CF", "GFN06", "GFSN06_00"),
    (False, "PPA-CF"): ("Generic PPA-CF", "GFN97", "GFSN97_00"),
    (True, "PPS-CF"): ("Bambu PPS-CF", "GFT02", "GFST02_00"),
    (False, "PPS-CF"): ("Generic PPS-CF", "GFT98", "GFST98_00"),
    (True, "PET-CF"): ("Bambu PET-CF", "GFT01", "GFST01_00"),
    (False, "PET-CF"): ("Generic PET-CF", "GFT99", "GFST99_00"),
    (True, "PP"): ("Generic PP", "GFP99", "GFSP99_00"),
    (False, "PP"): ("Generic PP", "GFP99", "GFSP99_00"),
    (True, "PVA"): ("Bambu Support For PLA", "GFS02", "GFSS02_00"),
    (False, "PVA"): ("Generic PVA", "GFS99", "GFSS99_00"),
}

_MATERIAL_DEFAULT_TEMPS: dict[str, tuple[int, int]] = {
    # material -> (nozzle_c, bed_c)
    "PLA": (220, 60),
    "PLA-CF": (230, 60),
    "PETG": (240, 70),
    "PETG-CF": (255, 70),
    "PCTG": (260, 75),
    "TPU": (230, 45),
    "PVA": (215, 55),
    "ABS": (260, 90),
    "ASA": (260, 90),
    "HIPS": (240, 95),
    "PP": (230, 85),
    "PC": (270, 100),
    "PA": (280, 100),
    "PET-CF": (280, 90),
    "PPA-CF": (300, 100),
    "PPS-CF": (320, 110),
}

_HIGH_TEMP_ENCLOSED_MATERIALS = {
    "ABS",
    "ASA",
    "HIPS",
    "PP",
    "PC",
    "PA",
    "PA-CF",
    "PAHT-CF",
    "PPA-CF",
    "PPS-CF",
    "PET-CF",
}


def _is_no_02_nozzle_material(raw_mat: str, subtype: str = "") -> bool:
    """Returns True for abrasive/filled/flexible materials that MUST NOT be printed through a 0.2 mm nozzle."""
    comb = f"{raw_mat or ''} {subtype or ''}".upper()
    return any(tok in comb for tok in ("-CF", " CF", "-GF", " GF", "CARBON", "GLASS", "WOOD", "MARBLE", "GLOW", "SPARKLE", "GALAXY", "METAL", "TPU", "TPE"))


def _normalize_studio_material(raw_mat: str) -> str:
    norm_full = " ".join((raw_mat or "PLA").strip().upper().replace("_", "-").split())
    m = norm_full.split()[0] if norm_full else "PLA"
    if m in ("PPA-CF", "PPA-GF", "PPA") or norm_full.startswith("PPA"):
        return "PPA-CF"
    if m in ("PPS-CF", "PPS-GF", "PPS") or norm_full.startswith("PPS"):
        return "PPS-CF"
    if m in ("PET-CF", "PET-GF") or norm_full.startswith("PET-CF"):
        return "PET-CF"
    if m in ("PLA-CF", "PLA-GF") or norm_full.startswith(("PLA-CF", "PLA CF")):
        return "PLA-CF"
    if m in ("PETG-CF", "PETG-GF") or norm_full.startswith(("PETG-CF", "PETG CF")):
        return "PETG-CF"
    if m.startswith("PCTG"):
        return "PCTG"
    if m == "PP" or m.startswith(("PP-", "PP+")) or m == "POLYPROPYLENE":
        return "PP"
    if m.startswith("HIPS"):
        return "HIPS"
    if m == "PA" or m.startswith(("NYLON", "PA-", "PA6", "PA12", "PAHT")):
        return "PA"
    if m.startswith("PLA"):
        return "PLA"
    if m.startswith("PETG") or m.startswith("PET-G"):
        return "PETG"
    if m.startswith("TPU") or m.startswith("TPE"):
        return "TPU"
    if m.startswith("ABS"):
        return "ABS"
    if m.startswith("ASA"):
        return "ASA"
    if m.startswith("PC"):
        return "PC"
    if m.startswith("PVA") or m.startswith("BVOH"):
        return "PVA"
    return m or "PLA"


def detect_bambu_studio_user_targets(
    bambu_uid: str | None = None,
    appdata_override: Path | None = None,
) -> list[tuple[str, Path, Path]]:
    """Detect `(uid_str, filament_dir, account_dir)` targets under `%APPDATA%\\BambuStudio\\user\\`."""
    studio_root = appdata_override if appdata_override is not None else get_bambu_studio_appdata_dir()
    if studio_root is None:
        return []
    user_root = studio_root / "user"
    conf = _read_studio_conf(appdata_override=appdata_override)
    conf_uid = str(((conf.get("user_info") or {}).get("uid") if isinstance(conf.get("user_info"), dict) else "") or "").strip()

    seen_fdirs: set[str] = set()
    targets: list[tuple[str, Path, Path]] = []

    def _add_uid(u_str: str) -> None:
        clean_u = u_str.strip()
        if not clean_u or clean_u in (".", "..") or any(ch in clean_u for ch in ("/", "\\", "\x00")):
            return
        acc_dir = user_root / clean_u
        try:
            if acc_dir.resolve().parent != user_root.resolve():
                return
        except Exception:
            return
        f_dir = acc_dir / "filament"
        norm = str(f_dir).lower()
        if norm not in seen_fdirs:
            seen_fdirs.add(norm)
            targets.append((clean_u, f_dir, acc_dir))

    if bambu_uid and str(bambu_uid).strip():
        _add_uid(str(bambu_uid).strip())
    if conf_uid and conf_uid.isdigit():
        _add_uid(conf_uid)

    if user_root.is_dir():
        # Prioritize real numeric Bambu account folders (e.g. 1234567890) first!
        subs = sorted(
            [s for s in user_root.iterdir() if s.is_dir()],
            key=lambda p: (0 if p.name.isdigit() else (1 if p.name.lower() == "default" else 2), p.name),
        )
        for sub in subs:
            if sub.name.isdigit() or sub.name.lower() == "default" or (sub / "filament").is_dir():
                _add_uid(sub.name)

    # Always ensure user\default\filament fallback if no target was found
    if not targets:
        _add_uid("default")
    elif (user_root / "default").is_dir():
        _add_uid("default")

    return targets


def _resolve_parent_filament_preset(
    mat_family: str,
    is_bambu_brand: bool,
    slicer_sfx: str,
    studio_machine: str,
    default_compat_printers: list[str],
    sys_index: dict[str, dict[str, Any]],
) -> tuple[str, str, str, list[str]]:
    """Return `(inherits_name, filament_id_code, info_base_id, compatible_printers)` 100% valid for BambuStudio.dll 2.07-2.09."""
    is_a1_mini = slicer_sfx == "@BBL A1M" or "a1 mini" in studio_machine.lower()
    is_high_temp = mat_family in _HIGH_TEMP_ENCLOSED_MATERIALS

    # High-temp polymers (ABS/ASA/PC/PA) have no `@BBL A1M` profile in Bambu Studio — use `@BBL X1C`!
    effective_sfx = "@BBL X1C" if (is_a1_mini and is_high_temp) else slicer_sfx

    pref_vendor, fallback_fil_code, fallback_setting_base = _FALLBACK_FILAMENT_BASE_CODES.get(
        (is_bambu_brand, mat_family),
        _FALLBACK_FILAMENT_BASE_CODES.get((False, mat_family), ("Generic PLA", "GFL99", "GFSL99_02")),
    )
    gen_vendor, gen_fil_code, gen_setting_base = _FALLBACK_FILAMENT_BASE_CODES.get(
        (False, mat_family), ("Generic PLA", "GFL99", "GFSL99_02")
    )

    candidates: list[str] = [
        f"{pref_vendor} {effective_sfx}",
        f"{gen_vendor} {effective_sfx}",
    ]
    if effective_sfx != "@BBL X1C":
        candidates.extend([f"{pref_vendor} @BBL X1C", f"{gen_vendor} @BBL X1C"])
    if not is_high_temp and effective_sfx != "@BBL A1M":
        candidates.append(f"{gen_vendor} @BBL A1M")
    candidates.extend([pref_vendor, gen_vendor])

    chosen_name = candidates[0]
    chosen_fil_id = fallback_fil_code
    chosen_base_id = fallback_setting_base
    compat = list(default_compat_printers)

    if is_a1_mini and is_high_temp:
        compat = [
            "Bambu Lab X1 Carbon 0.4 nozzle",
            "Bambu Lab X1 Carbon 0.6 nozzle",
            "Bambu Lab P1S 0.4 nozzle",
            "Bambu Lab P1S 0.6 nozzle",
            "Bambu Lab X1E 0.4 nozzle",
            "Bambu Lab H2D 0.4 nozzle",
            "Bambu Lab A1 0.4 nozzle",
        ]

    if sys_index:
        matched_meta = None
        for cand in candidates:
            if cand in sys_index:
                matched_meta = sys_index[cand]
                break
        if matched_meta is None:
            # Fuzzy fallback by material prefix inside installed BBL index
            for k, meta in sys_index.items():
                ku = k.upper()
                if f"GENERIC {mat_family}" in ku and (effective_sfx.upper() in ku or "@BBL X1C" in ku):
                    matched_meta = meta
                    break
        if matched_meta is not None:
            chosen_name = matched_meta["name"]
            if matched_meta.get("filament_id"):
                chosen_fil_id = matched_meta["filament_id"]
            if matched_meta.get("setting_id") or matched_meta.get("base_id"):
                chosen_base_id = matched_meta.get("setting_id") or matched_meta["base_id"]
            sys_compat = matched_meta.get("compatible_printers") or []
            if sys_compat:
                compat = list(sys_compat)
                for pr_c in default_compat_printers:
                    if not (is_a1_mini and is_high_temp and "a1 mini" in pr_c.lower()) and pr_c not in compat:
                        compat.append(pr_c)

    if not is_bambu_brand and chosen_name.startswith("Generic"):
        chosen_fil_id = chosen_fil_id or gen_fil_code
        chosen_base_id = chosen_base_id or gen_setting_base

    return chosen_name, chosen_fil_id, chosen_base_id, compat


_MANAGED_PRESET_GLOBS = (
    "BambuSpool #*.json",
    "BambuSpool #*.info",
    "SpoolPilot #*.json",
    "SpoolPilot #*.info",
)
_WEIGHT_SUFFIX_STEM_RE = re.compile(
    r"^(?:BambuSpool|SpoolPilot)\s+#\d+\b.*?(?:\[\d+\s*g\]|\(\d+\s*g\))\s*$",
    re.IGNORECASE,
)
_SPOOL_ID_STEM_RE = re.compile(r"^(?:BambuSpool|SpoolPilot)\s+#(\d+)\b", re.IGNORECASE)


def cleanup_duplicate_bambu_studio_presets(
    bambu_uid: str | None = None,
    appdata_override: Path | None = None,
) -> dict[str, Any]:
    """Remove legacy weight-suffixed (`[850g]` / `(850g)`) and duplicate BambuSpool/SpoolPilot `.json` + `.info` files (with Cloud Sync tombstones)."""
    targets = detect_bambu_studio_user_targets(bambu_uid=bambu_uid, appdata_override=appdata_override)
    conf = _read_studio_conf(appdata_override=appdata_override)
    app_blk = conf.get("app") if isinstance(conf.get("app"), dict) else {}
    cloud_sync_on = app_blk.get("sync_user_preset") is True
    now_epoch = int(time.time())
    removed_files = 0
    scanned_folders: list[str] = []

    def _remove_or_tombstone(stem_base: Path, uid_clean: str, allow_tombstone: bool) -> int:
        jp = stem_base.parent / f"{stem_base.name}.json"
        ip = stem_base.parent / f"{stem_base.name}.info"
        if allow_tombstone and cloud_sync_on and uid_clean and ip.is_file():
            info_kv: dict[str, str] = {}
            try:
                for ln in ip.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if "=" in ln:
                        k, v = ln.split("=", 1)
                        info_kv[k.strip()] = v.strip()
            except OSError:
                pass
            sid_val = info_kv.get("setting_id", "").strip()
            if sid_val:
                if info_kv.get("sync_info") != "delete":
                    try:
                        prev_t = int(info_kv.get("updated_time") or "0")
                    except ValueError:
                        prev_t = 0
                    ts = max(now_epoch, prev_t + 10)
                    try:
                        ip.write_text(
                            f"sync_info = delete\nuser_id = {uid_clean}\nsetting_id = {sid_val}\n"
                            f"base_id = {info_kv.get('base_id', '')}\nupdated_time = {ts}\n",
                            encoding="utf-8",
                        )
                        return 1
                    except OSError:
                        return 0
                return 0
        cnt = 0
        for fp in (jp, ip):
            if fp.is_file():
                try:
                    fp.unlink(missing_ok=True)
                    cnt += 1
                except Exception:
                    pass
        return cnt

    for uid_str, f_dir, _acc_dir in targets:
        uid_clean = uid_str if uid_str.isdigit() else ""
        clean_dirs: list[Path] = []
        if f_dir.is_dir():
            clean_dirs.append(f_dir)
        if (f_dir / "base").is_dir():
            clean_dirs.append(f_dir / "base")
        for cdir in clean_dirs:
            scanned_folders.append(str(cdir))
            # 1. Always remove/tombstone any weight-suffixed legacy preset files (`[123g]` or `(123g)`).
            legacy_stems: set[str] = set()
            for pattern in _MANAGED_PRESET_GLOBS:
                for p in list(cdir.glob(pattern)):
                    if _WEIGHT_SUFFIX_STEM_RE.match(p.stem):
                        legacy_stems.add(p.stem)
            for lstem in legacy_stems:
                removed_files += _remove_or_tombstone(cdir / lstem, uid_clean, allow_tombstone=(cdir == f_dir))
            # 2. If multiple managed `.json` files still exist for the same spool ID, keep only the newest one.
            by_sid: dict[int, list[Path]] = {}
            for pattern in ("BambuSpool #*.json", "SpoolPilot #*.json"):
                for p in cdir.glob(pattern):
                    if _WEIGHT_SUFFIX_STEM_RE.match(p.stem):
                        continue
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
                    removed_files += _remove_or_tombstone(stale.with_suffix(""), uid_clean, allow_tombstone=(cdir == f_dir))

    return {
        "ok": True,
        "removed_files": removed_files,
        "target_folders": scanned_folders,
    }


def export_spools_to_bambu_studio_presets(
    spools: list[dict[str, Any]],
    bambu_uid: str | None = None,
    printer_spec: dict[str, Any] | None = None,
    include_grams_in_name: bool = False,
    appdata_override: Path | None = None,
) -> dict[str, Any]:
    """Exports all active spools into Bambu Studio 2.07–2.09 User Filament Presets
    with stable weight-free filenames (zero duplicate `.json` churn on weight changes),
    in-place skip-if-unchanged updates, and automatic orphan/duplicate cleanup.
    """
    _ = include_grams_in_name  # Permanently disabled so spool weight changes never spawn duplicate .json files.
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    targets = detect_bambu_studio_user_targets(bambu_uid=bambu_uid, appdata_override=appdata_override)
    preset_version = detect_bambu_studio_preset_version(appdata_override=appdata_override)
    if not targets:
        return {
            "ok": False,
            "preset_version": preset_version,
            "exported_count": 0,
            "removed_orphans": 0,
            "removed_duplicates": 0,
            "files_written": 0,
            "unchanged_count": 0,
            "synced_at": now_iso,
            "target_folders": [],
            "inventory_files": [],
            "profiles": [],
            "error": "Bambu Studio user directory not found",
        }

    sys_index = _load_system_filament_index()

    conf = _read_studio_conf(appdata_override=appdata_override)
    cali_map: dict[str, str] = {}
    raw_calis = conf.get("calis") if isinstance(conf.get("calis"), list) else []
    for cal in raw_calis:
        if isinstance(cal, dict) and cal.get("flow_ratio") is not None:
            try:
                fr_str = str(round(float(cal["flow_ratio"]), 3))
            except (ValueError, TypeError):
                continue
            for p in (cal.get("presets") if isinstance(cal.get("presets"), list) else []):
                if isinstance(p, dict) and p.get("name"):
                    cali_map[str(p["name"]).upper()] = fr_str

    slicer_sfx = str((printer_spec or {}).get("slicer_suffix") or "@BBL A1M")
    studio_machine = str((printer_spec or {}).get("studio_machine") or "Bambu Lab A1 mini")
    max_bed_c = int((printer_spec or {}).get("max_bed_c") or 80)

    default_compat_printers = [
        f"{studio_machine} {noz} nozzle"
        for noz in ("0.4", "0.2", "0.6", "0.8")
    ]
    for common_pr in (
        "Bambu Lab A1 mini 0.4 nozzle",
        "Bambu Lab A1 0.4 nozzle",
        "Bambu Lab P1S 0.4 nozzle",
        "Bambu Lab X1 Carbon 0.4 nozzle",
        "Bambu Lab H2D 0.4 nozzle",
    ):
        if common_pr not in default_compat_printers:
            default_compat_printers.append(common_pr)

    exported = 0
    files_written = 0
    unchanged_count = 0
    written_names: list[str] = []
    inventory_records: list[dict[str, Any]] = []
    now_epoch = int(time.time())

    active_spools = [sp for sp in spools if not sp.get("archived")]
    prepared_presets: list[tuple[str, str, str, str, str]] = []
    canonical_stems: set[str] = set()

    for sp in active_spools:
        sid = int(sp["id"])
        raw_mat = str(sp.get("material") or "PLA").strip()
        mat = _normalize_studio_material(raw_mat)
        raw_brand = re.sub(r"[\x00-\x1f]+", " ", str(sp.get("brand") or "Generic")).strip() or "Generic"
        brand = raw_brand[:36].strip() or "Generic"
        is_bambu = "bambu" in brand.lower()
        raw_col_name = re.sub(r"[\x00-\x1f]+", " ", str(sp.get("color_name") or "Kolor")).strip() or "Kolor"
        col_name = raw_col_name[:40].strip() or "Kolor"

        # Permanent weight-free preset name & filename: 1 spool == 1 stable .json file forever!
        profile_name = f"BambuSpool #{sid} {brand} {mat} {col_name}"[:104].rstrip()
        safe_stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", profile_name)[:110].rstrip(". ") or f"BambuSpool #{sid}"

        inherits_name, setting_base_code, parent_base_id, compat_printers = _resolve_parent_filament_preset(
            mat_family=mat,
            is_bambu_brand=is_bambu,
            slicer_sfx=slicer_sfx,
            studio_machine=studio_machine,
            default_compat_printers=default_compat_printers,
            sys_index=sys_index,
        )
        if _is_no_02_nozzle_material(raw_mat, str(sp.get("subtype") or "")):
            compat_printers = [cp for cp in compat_printers if "0.2 nozzle" not in cp.lower()]

        def _safe_num(val: Any, default: float) -> float:
            if val is None or val == "":
                return default
            try:
                f = float(val)
                return f if math.isfinite(f) else default
            except (ValueError, TypeError):
                return default

        eff_c_exp = sp.get("effective_cost_per_kg")
        raw_cost_exp = _safe_num(eff_c_exp, _safe_num(sp.get("cost_per_kg"), 60.0))
        cost_kg = round(max(0.0, raw_cost_exp), 2)
        cost_str = f"{cost_kg:.2f}" if cost_kg % 1 else str(int(cost_kg))
        col_hex = hex6(sp.get("hex") or sp.get("rgba") or "#00AE42")
        explicit_cali_flow = next(
            (v for k, v in cali_map.items() if inherits_name.upper() == k or profile_name.upper() == k),
            None,
        )

        # Stable setting_id per spool ID so saved .3mf files never lose their filament preset!
        det_10 = hashlib.md5(f"bambuspool_v65_spool_{sid}".encode("utf-8")).hexdigest()[:10].upper()
        user_setting_id = f"GFUS{det_10}"

        # Inherit official BBL temperatures & flow_ratio (e.g. 65°C Textured PEI for PLA, 0.94 for PETG HF, 1.0 for TPU)
        # from `inherits` unless the user explicitly calibrated K/Flow in Bambu Studio!
        preset_data: dict[str, Any] = {
            "type": "filament",
            "name": profile_name,
            "version": preset_version,
            "from": "User",
            "instantiation": "true",
            "filament_settings_id": [profile_name],
            "filament_id": setting_base_code,
            "inherits": inherits_name,
            "filament_type": [mat],
            "filament_vendor": [brand],
            "filament_cost": [cost_str],
            "default_filament_colour": [col_hex],
            "compatible_printers": compat_printers,
        }
        # Per-spool DB calibration takes priority; uncalibrated fields inherit official BBL preset defaults
        raw_flow = sp.get("flow_ratio")
        spool_flow_str: str | None = None
        if raw_flow is not None:
            try:
                fv = float(raw_flow)
                if math.isfinite(fv) and 0.50 <= fv <= 1.50:
                    spool_flow_str = f"{fv:.3f}"
            except (ValueError, TypeError):
                pass
        if spool_flow_str:
            preset_data["filament_flow_ratio"] = [spool_flow_str]
        elif explicit_cali_flow:
            preset_data["filament_flow_ratio"] = [explicit_cali_flow]

        raw_pa = sp.get("pa_k")
        if raw_pa is not None:
            try:
                pa_val = float(raw_pa)
                if math.isfinite(pa_val) and 0.0 <= pa_val <= 2.0:
                    preset_data["enable_pressure_advance"] = ["1"]
                    preset_data["pressure_advance"] = [f"{pa_val:.4f}"]
            except (ValueError, TypeError):
                pass

        raw_nozzle = sp.get("nozzle_temp") if sp.get("nozzle_temp") is not None else sp.get("nozzle_temp_opt")
        if raw_nozzle is not None:
            try:
                nf = float(raw_nozzle)
                if math.isfinite(nf):
                    nt = int(round(nf))
                    if 150 <= nt <= 500:
                        preset_data["nozzle_temperature"] = [str(nt)]
                        preset_data["nozzle_temperature_initial_layer"] = [str(nt)]
            except (ValueError, TypeError):
                pass

        raw_bed = sp.get("bed_temp") if sp.get("bed_temp") is not None else sp.get("bed_temp_opt")
        if raw_bed is not None:
            try:
                bf = float(raw_bed)
                if math.isfinite(bf):
                    bt = int(round(bf))
                    if 0 <= bt <= 200:
                        if max_bed_c > 0 and mat not in _HIGH_TEMP_ENCLOSED_MATERIALS:
                            bt = min(bt, max_bed_c)
                        preset_data["hot_plate_temp"] = [str(bt)]
                        preset_data["hot_plate_temp_initial_layer"] = [str(bt)]
                        preset_data["textured_plate_temp"] = [str(bt)]
                        preset_data["textured_plate_temp_initial_layer"] = [str(bt)]
            except (ValueError, TypeError):
                pass

        raw_json = json.dumps(preset_data, indent=4, ensure_ascii=False)
        canonical_stems.add(safe_stem)
        prepared_presets.append((safe_stem, profile_name, raw_json, user_setting_id, parent_base_id))

        exported += 1
        written_names.append(profile_name)
        drying_meta = sp.get("drying") or {}
        eff_inv_flow: float | None = None
        if spool_flow_str:
            eff_inv_flow = round(float(spool_flow_str), 4)
        elif explicit_cali_flow:
            try:
                eff_inv_flow = round(float(explicit_cali_flow), 4)
            except (ValueError, TypeError):
                pass
        eff_inv_pa: float | None = None
        if raw_pa is not None:
            try:
                pv = float(raw_pa)
                if math.isfinite(pv) and 0.0 <= pv <= 2.0:
                    eff_inv_pa = round(pv, 4)
            except (ValueError, TypeError):
                pass
        inventory_records.append(
            {
                "spool_id": sid,
                "profile_name": profile_name,
                "setting_id": user_setting_id,
                "base_id": parent_base_id,
                "filament_id": setting_base_code,
                "inherits": inherits_name,
                "brand": brand,
                "material": mat,
                "subtype": sp.get("subtype") or "",
                "color_name": col_name,
                "color_hex": col_hex,
                "remaining_g": round(max(0.0, _safe_num(sp.get("remaining_g"), 0.0)), 1),
                "cost_per_kg_pln": cost_kg,
                "flow_ratio": eff_inv_flow,
                "pa_k": eff_inv_pa,
                "assigned_slots": sp.get("assigned_slots") or [],
                "needs_drying": bool(drying_meta.get("needs_drying") or drying_meta.get("is_due")),
            }
        )

    def _parse_info_kv(ip: Path) -> dict[str, str]:
        out: dict[str, str] = {}
        if not ip.is_file():
            return out
        try:
            for ln in ip.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "=" in ln:
                    k, v = ln.split("=", 1)
                    out[k.strip()] = v.strip()
        except OSError:
            pass
        return out

    app_blk = conf.get("app") if isinstance(conf.get("app"), dict) else {}
    cloud_sync_on = app_blk.get("sync_user_preset") is True

    # 1. Sweep any orphaned, archived, renamed, or legacy weight-suffixed BambuSpool/SpoolPilot .json/.info files
    #    without deleting unchanged canonical files (prevents Bambu Cloud preset duplication!).
    removed_orphans = 0
    removed_duplicates = 0
    for uid_str, f_dir, _acc_dir in targets:
        try:
            f_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        eff_uid_clean = uid_str if uid_str.isdigit() else ""
        clean_dirs = [f_dir]
        if (f_dir / "base").is_dir():
            clean_dirs.append(f_dir / "base")
        for cdir in clean_dirs:
            # Handle orphaned stems (pair .json + .info cleanly so Cloud Sync tombstones work)
            orphan_stems: set[str] = set()
            for pattern in _MANAGED_PRESET_GLOBS:
                for old_f in cdir.glob(pattern):
                    if cdir == f_dir and old_f.stem in canonical_stems:
                        continue
                    orphan_stems.add(old_f.stem)
            for ostem in orphan_stems:
                oj = cdir / f"{ostem}.json"
                oi = cdir / f"{ostem}.info"
                is_dup = bool(_WEIGHT_SUFFIX_STEM_RE.match(ostem))
                o_info = _parse_info_kv(oi)
                o_sid = o_info.get("setting_id", "").strip()
                if cloud_sync_on and eff_uid_clean and o_sid and oi.is_file() and cdir == f_dir:
                    if o_info.get("sync_info") != "delete":
                        try:
                            prev_t = int(o_info.get("updated_time") or "0")
                        except ValueError:
                            prev_t = 0
                        ts = max(now_epoch, prev_t + 10)
                        try:
                            oi.write_text(
                                f"sync_info = delete\nuser_id = {eff_uid_clean}\nsetting_id = {o_sid}\n"
                                f"base_id = {o_info.get('base_id', '')}\nupdated_time = {ts}\n",
                                encoding="utf-8",
                            )
                            removed_orphans += 1
                            if is_dup:
                                removed_duplicates += 1
                        except OSError:
                            pass
                    continue
                for target_f in (oj, oi):
                    if target_f.is_file():
                        try:
                            target_f.unlink(missing_ok=True)
                            removed_orphans += 1
                            if is_dup:
                                removed_duplicates += 1
                        except OSError:
                            pass

    # 2. Write only new or actually modified canonical presets (skip identical files so weight updates cause 0 churn)
    for safe_stem, _profile_name, raw_json, user_setting_id, parent_base_id in prepared_presets:
        for uid_str, f_dir, _acc_dir in targets:
            json_path = f_dir / f"{safe_stem}.json"
            info_path = f_dir / f"{safe_stem}.info"
            cur_info = _parse_info_kv(info_path)
            if json_path.is_file() and info_path.is_file() and cur_info.get("sync_info") != "delete":
                try:
                    if json_path.read_text(encoding="utf-8", errors="ignore") == raw_json:
                        unchanged_count += 1
                        continue
                except OSError:
                    pass
            # `user\default\filament\*.info` requires empty `user_id = `, while numeric account folders get `uid_str`
            eff_uid = uid_str if uid_str.isdigit() else ""
            existing_sid = cur_info.get("setting_id", "").strip()
            eff_sid = existing_sid or user_setting_id
            sync_mode = "update" if (json_path.is_file() or info_path.is_file()) else "create"
            try:
                prev_t = int(cur_info.get("updated_time") or "0")
            except ValueError:
                prev_t = 0
            eff_ts = max(now_epoch, prev_t + 5)
            info_text = (
                f"sync_info = {sync_mode}\n"
                f"user_id = {eff_uid}\n"
                f"setting_id = {eff_sid}\n"
                f"base_id = {cur_info.get('base_id') or parent_base_id}\n"
                f"updated_time = {eff_ts}\n"
            )
            try:
                json_path.write_text(raw_json, encoding="utf-8")
                info_path.write_text(info_text, encoding="utf-8")
                files_written += 1
            except OSError as exc:
                logger.debug("Skipping locked preset %s: %s", json_path, exc)

    # 3. Remove legacy dead `filament_inventory/bambuspool_inventory.json` and save diagnostic snapshot in SpoolPilot data/
    for _uid_str, _f_dir, acc_dir in targets:
        dead_inv = acc_dir / "filament_inventory" / "bambuspool_inventory.json"
        if dead_inv.is_file():
            try:
                dead_inv.unlink(missing_ok=True)
            except Exception:
                pass

    inventory_paths: list[str] = []
    try:
        if appdata_override is not None:
            local_snap = appdata_override / "studio_synced_spools.json"
        else:
            ensure_dirs()
            local_snap = get_data_dir() / "studio_synced_spools.json"
        inv_payload = {
            "app": "SpoolPilot",
            "version": "8.3.78",
            "preset_version": preset_version,
            "synced_at": now_iso,
            "spools_count": len(inventory_records),
            "spools": inventory_records,
        }
        local_snap.write_text(json.dumps(inv_payload, indent=2, ensure_ascii=False), encoding="utf-8")
        inventory_paths.append(str(local_snap))
    except Exception:
        pass

    return {
        "ok": True,
        "preset_version": preset_version,
        "exported_count": exported,
        "removed_orphans": removed_orphans,
        "removed_duplicates": removed_duplicates,
        "files_written": files_written,
        "unchanged_count": unchanged_count,
        "synced_at": now_iso,
        "target_folders": [str(f_dir) for _, f_dir, _ in targets],
        "inventory_files": inventory_paths,
        "profiles": written_names,
    }


def match_bambu_studio_calibrations_to_spools(
    spools: list[dict[str, Any]],
    appdata_override: Path | None = None,
) -> dict[str, Any]:
    """Reads `calis` from `BambuStudio.conf` and user `.json` filament presets, matching calibrated
    `flow_ratio` and `pa_k` (`k` / `pressure_advance`) back onto active SpoolPilot spools.
    """
    conf = _read_studio_conf(appdata_override=appdata_override)
    raw_calis = conf.get("calis") if isinstance(conf.get("calis"), list) else []
    active = [s for s in spools if not s.get("archived")]
    by_id = {int(s["id"]): s for s in active if s.get("id") is not None}

    # Map AMS slot label (e.g. A1..D4 / tray_id 0..15) -> spool_id
    slot_to_spool: dict[str, int] = {}
    for sp in active:
        sid = int(sp["id"])
        for sl_entry in (sp.get("assigned_slots") or []):
            if isinstance(sl_entry, dict):
                a_id = sl_entry.get("ams_id")
                s_id = sl_entry.get("slot_id")
                if isinstance(a_id, int) and isinstance(s_id, int) and 0 <= a_id < 4 and 0 <= s_id < 4:
                    slot_to_spool[f"{chr(ord('A') + a_id)}{s_id + 1}"] = sid
                elif isinstance(a_id, int) and a_id in (254, 255):
                    slot_to_spool["EXT"] = sid
                raw_lbl = str(sl_entry.get("label") or "").strip().upper().replace("AMS ", "")
                if raw_lbl:
                    slot_to_spool[raw_lbl] = sid
            else:
                s_up = str(sl_entry or "").strip().upper().replace("AMS ", "")
                if s_up:
                    slot_to_spool[s_up] = sid

    matched_updates: dict[int, dict[str, Any]] = {}
    total_entries = 0

    def _tray_to_label(tray_raw: Any) -> str:
        try:
            t_int = int(tray_raw)
        except (ValueError, TypeError):
            return ""
        if 0 <= t_int < 16:
            ams_chr = chr(ord("A") + (t_int // 4))
            return f"{ams_chr}{(t_int % 4) + 1}"
        if t_int in (254, 255):
            return "EXT"
        return ""

    for cal in raw_calis:
        if not isinstance(cal, dict):
            continue
        flow_v: float | None = None
        if cal.get("flow_ratio") is not None:
            try:
                fv = float(cal["flow_ratio"])
                if math.isfinite(fv) and 0.50 <= fv <= 1.50:
                    flow_v = round(fv, 4)
            except (ValueError, TypeError):
                pass
        pa_v: float | None = None
        for pk_key in ("k", "k_value", "pa_k", "pressure_advance"):
            if cal.get(pk_key) is not None:
                try:
                    kv = float(cal[pk_key])
                    if math.isfinite(kv) and 0.0 <= kv <= 2.0:
                        pa_v = round(kv, 4)
                        break
                except (ValueError, TypeError):
                    pass
        if flow_v is None and pa_v is None:
            continue

        presets_list = cal.get("presets") if isinstance(cal.get("presets"), list) else [cal]
        for pr_item in presets_list:
            if not isinstance(pr_item, dict):
                continue
            total_entries += 1
            fname = str(pr_item.get("name") or cal.get("name") or "").strip()
            target_spools: list[int] = []

            # 1. Exact SpoolPilot/BambuSpool #<id> match in preset name
            m_id = _SPOOL_ID_STEM_RE.match(fname)
            if m_id and int(m_id.group(1)) in by_id:
                target_spools = [int(m_id.group(1))]

            # 2. AMS tray_id match against assigned spool slot
            if not target_spools:
                sl_lbl = _tray_to_label(pr_item.get("tray_id") if pr_item.get("tray_id") is not None else cal.get("tray_id"))
                if sl_lbl and sl_lbl in slot_to_spool:
                    sp_cand = by_id[slot_to_spool[sl_lbl]]
                    if not fname or _studio_materials_compatible(fname.replace("Bambu ", "").replace("Generic ", ""), str(sp_cand.get("material") or "")):
                        target_spools = [int(sp_cand["id"])]

            # 3. Brand + Material match when unambiguous or matching Bambu/Generic preset
            if not target_spools and fname:
                fn_clean = re.sub(r"\s*@.*$", "", fname).strip().upper()
                fn_norm = re.sub(r"[-_\s]+", " ", fn_clean).strip()
                cands = []
                for sp in active:
                    b_up = str(sp.get("brand") or "").strip().upper()
                    raw_mat = str(sp.get("material") or "PLA").strip().upper()
                    m_up = _normalize_studio_material(raw_mat)
                    sub_up = str(sp.get("subtype") or "").strip().upper()
                    if not sub_up:
                        m_suf = re.match(r"^[A-Z0-9]+[-\s]+([A-Z0-9+]+)$", raw_mat)
                        if m_suf:
                            sub_up = m_suf.group(1).strip().upper()
                    is_bambu = "BAMBU" in b_up
                    if sub_up and fn_norm == f"BAMBU {m_up} {sub_up}" and is_bambu:
                        cands.append(int(sp["id"]))
                    elif is_bambu and (not sub_up or sub_up == "BASIC") and fn_norm in (f"BAMBU {m_up}", f"BAMBU {m_up} BASIC"):
                        cands.append(int(sp["id"]))
                    elif not is_bambu and fn_norm in (f"GENERIC {m_up}", f"GENERIC {m_up} {sub_up}".strip()):
                        cands.append(int(sp["id"]))
                if len(cands) == 1:
                    target_spools = cands

            for sid in target_spools:
                rec = matched_updates.setdefault(sid, {"spool_id": sid, "source_name": fname})
                if flow_v is not None:
                    rec["flow_ratio"] = flow_v
                if pa_v is not None:
                    rec["pa_k"] = pa_v

    # Also check user filament `.json` files edited inside Bambu Studio (`BambuSpool #<id> *.json`)
    targets = detect_bambu_studio_user_targets(appdata_override=appdata_override)
    for _uid_str, f_dir, _acc_dir in targets:
        if not f_dir.is_dir():
            continue
        for pattern in ("BambuSpool #*.json", "SpoolPilot #*.json"):
            def _jf_mtime(fp: Path) -> float:
                try:
                    return fp.stat().st_mtime
                except OSError:
                    return 0.0

            for jf in sorted(f_dir.glob(pattern), key=_jf_mtime, reverse=True):
                m_sid = _SPOOL_ID_STEM_RE.match(jf.stem)
                if not m_sid:
                    continue
                sid = int(m_sid.group(1))
                if sid not in by_id:
                    continue
                # Skip Bambu Cloud deletion tombstones (old renamed presets left on disk with sync_info = delete)
                info_p = jf.parent / f"{jf.stem}.info"
                if info_p.is_file():
                    try:
                        info_txt = info_p.read_text(encoding="utf-8", errors="ignore")
                        if re.search(r"^\s*sync_info\s*=\s*delete\s*$", info_txt, re.M):
                            continue
                    except OSError:
                        pass
                existing_rec = matched_updates.get(sid)
                if existing_rec and "flow_ratio" in existing_rec and "pa_k" in existing_rec:
                    continue
                try:
                    jdata = json.loads(jf.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    continue
                if not isinstance(jdata, dict):
                    continue
                fr_arr = jdata.get("filament_flow_ratio")
                pa_arr = jdata.get("pressure_advance")
                fr_v = None
                pa_v = None
                if isinstance(fr_arr, list) and fr_arr:
                    try:
                        fv = float(fr_arr[0])
                        if math.isfinite(fv) and 0.50 <= fv <= 1.50:
                            fr_v = round(fv, 4)
                    except (ValueError, TypeError):
                        pass
                if isinstance(pa_arr, list) and pa_arr:
                    try:
                        kv = float(pa_arr[0])
                        if math.isfinite(kv) and 0.0 <= kv <= 2.0:
                            pa_v = round(kv, 4)
                    except (ValueError, TypeError):
                        pass
                cur_sp = by_id[sid]
                cur_fr = cur_sp.get("flow_ratio")
                cur_pa = cur_sp.get("pa_k")
                changed_fr = (
                    fr_v is not None
                    and (not existing_rec or "flow_ratio" not in existing_rec)
                    and (cur_fr is None or abs(float(cur_fr) - fr_v) >= 0.0005)
                )
                changed_pa = (
                    pa_v is not None
                    and (not existing_rec or "pa_k" not in existing_rec)
                    and (cur_pa is None or abs(float(cur_pa) - pa_v) >= 0.0001)
                )
                if changed_fr or changed_pa:
                    total_entries += 1
                    rec = matched_updates.setdefault(sid, {"spool_id": sid, "source_name": jf.stem})
                    if changed_fr:
                        rec["flow_ratio"] = fr_v
                    if changed_pa:
                        rec["pa_k"] = pa_v

    return {
        "total_calibrations_scanned": total_entries,
        "matched": list(matched_updates.values()),
    }


def analyze_uploaded_3mf_bytes(
    content: bytes,
    filename: str,
    spools: list[dict[str, Any]],
    default_cost_kg: float = 60.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
) -> dict[str, Any]:
    import zipfile

    if not content or len(content) < 64 or content[:2] != b"PK":
        raise ValueError("The uploaded file is not a valid .3mf archive (corrupted ZIP header).")
    ensure_dirs()
    raw_leaf = Path(filename or "projekt.3mf").name
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", raw_leaf) or "projekt.3mf"
    if not safe_name.lower().endswith(".3mf"):
        safe_name += ".3mf"
    temp_dir = get_data_dir() / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = temp_dir / f"upload_{os.getpid()}_{time.time_ns()}_{safe_name}"
    tmp_path.write_bytes(content)
    try:
        try:
            with zipfile.ZipFile(tmp_path, "r") as zf:
                names = zf.namelist()
                has_3mf_struct = any(
                    n.lower().endswith((".model", ".gcode", "slice_info.config", "project_settings.config"))
                    for n in names
                )
                if not has_3mf_struct:
                    raise ValueError("The archive contains no .3mf geometry or project metadata.")
        except zipfile.BadZipFile as zexc:
            raise ValueError(f"Uszkodzone archiwum .3mf: {zexc}") from zexc

        res = inspect_3mf_with_spools(
            tmp_path,
            spools,
            default_cost_kg,
            energy_rate_kwh,
            avg_watts,
            display_filename=safe_name,
            ephemeral=True,
        )
        res["path"] = None
        return res
    finally:
        tmp_path.unlink(missing_ok=True)
