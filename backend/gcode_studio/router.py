"""FastAPI router exposing Bambu G-code & Profile Studio inside SpoolPilot (PC + Android)."""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import secrets
import shutil
import tempfile
import time
from .plates import plate_numbers
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..db import get_data_dir, get_db
from . import engine as eng
from . import profile_editor
from . import i18n_en
from . import melodies as mel
from . import wizard_engine as wiz

async def _require_pair_auth_on_mutating(request: Request) -> None:
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        from .. import main as main_mod
        if not await main_mod._request_has_pair_auth(request):
            raise HTTPException(
                status_code=403,
                detail="Remote G-code Studio mutation requires paired Bearer authorization.",
            )


router = APIRouter(
    prefix="/api/gcode-studio",
    tags=["gcode-studio"],
    dependencies=[Depends(_require_pair_auth_on_mutating)],
)

# Ephemeral download registry: token -> (Path, download_filename, created_monotonic)
_DOWNLOAD_STORE: dict[str, tuple[Path, str, float]] = {}
_DOWNLOAD_TTL_SEC = 1800.0
_MAX_DOWNLOAD_ENTRIES = 50
_MAX_UPLOAD_BYTES = 120 * 1024 * 1024  # 120 MB safety cap


def _read_file_capped(p: Path, max_bytes: int = _MAX_UPLOAD_BYTES) -> bytes:
    sz = p.stat().st_size
    if sz > max_bytes:
        raise ValueError(f"File '{p.name}' exceeds size limit ({sz} > {max_bytes} bytes).")
    return p.read_bytes()


def _out_dir() -> Path:
    d = get_data_dir() / "temp" / "gcode_studio_out"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _prune_downloads() -> None:
    now = time.monotonic()
    stale = [tok for tok, (_, _, ts) in _DOWNLOAD_STORE.items() if (now - ts) > _DOWNLOAD_TTL_SEC]
    for tok in stale:
        p, _, _ = _DOWNLOAD_STORE.pop(tok, (None, "", 0.0))
        if p and p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    # Cap in-memory registry size by evicting oldest entries
    if len(_DOWNLOAD_STORE) > _MAX_DOWNLOAD_ENTRIES:
        oldest = sorted(_DOWNLOAD_STORE.items(), key=lambda kv: kv[1][2])
        for tok, (p, _, _) in oldest[: len(_DOWNLOAD_STORE) - _MAX_DOWNLOAD_ENTRIES]:
            _DOWNLOAD_STORE.pop(tok, None)
            if p and p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass
    # Sweep orphaned temp files on disk older than TTL
    try:
        wall_now = time.time()
        tracked = {p.resolve() for p, _, _ in _DOWNLOAD_STORE.values() if p}
        for f in _out_dir().iterdir():
            if not f.is_file():
                continue
            try:
                if f.resolve() not in tracked and (wall_now - f.stat().st_mtime) > _DOWNLOAD_TTL_SEC:
                    f.unlink(missing_ok=True)
            except OSError:
                pass
    except OSError:
        pass


def _register_download(path: Path, filename: str) -> str:
    _prune_downloads()
    tok = secrets.token_urlsafe(16)
    _DOWNLOAD_STORE[tok] = (path, filename, time.monotonic())
    return tok


def _safe_filename(name: str, fallback: str = "output.3mf") -> str:
    base = Path(str(name or fallback)).name
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip(" .")
    return clean or fallback


def _split_3mf_stem_ext(filename: str, fallback_ext: str = ".3mf") -> tuple[str, str]:
    """Preserve double `.gcode.3mf` suffix when deriving patched output filenames."""
    name = str(filename or "").strip()
    low = name.lower()
    if low.endswith(".gcode.3mf"):
        return (name[:-10] or "plate"), ".gcode.3mf"
    p = Path(name)
    return (p.stem or "plate"), (p.suffix.lower() or fallback_ext)


def _slicer_user_roots() -> list[Path]:
    roots: list[Path] = []
    bs_root = eng._get_bambu_studio_root()
    if bs_root is not None:
        roots.append((bs_root / "user").resolve())
    orca_root = eng._get_orca_slicer_root()
    if orca_root is not None:
        roots.append((orca_root / "user").resolve())
    if not roots:
        raise HTTPException(status_code=400, detail="Bambu Studio / OrcaSlicer directory is not configured on this system.")
    return roots


def _validate_user_profile_path(
    raw_path: str,
    allowed_kinds: tuple[str, ...] = ("machine", "filament", "process"),
) -> Path:
    if not raw_path or not str(raw_path).strip():
        raise HTTPException(status_code=400, detail="Profile path is required.")
    p = Path(raw_path).resolve()
    rel = None
    for root in _slicer_user_roots():
        try:
            rel = p.relative_to(root)
            break
        except ValueError:
            continue
    if rel is None:
        raise HTTPException(status_code=403, detail="Profile path must reside inside BambuStudio or OrcaSlicer user directory.")
    if p.suffix.lower() != ".json":
        raise HTTPException(status_code=400, detail="Only .json profile files are allowed.")
    # Enforce exact <user_root>/<uid|default>/<kind>/<file>.json layout
    if len(rel.parts) != 3 or rel.parts[1] not in allowed_kinds:
        raise HTTPException(
            status_code=403,
            detail=f"Profile path must reside inside an allowed profile folder ({', '.join(allowed_kinds)}).",
        )
    if rel.parts[0] != "default" and not rel.parts[0].isdigit():
        raise HTTPException(status_code=403, detail="Invalid BambuStudio/OrcaSlicer user account folder.")
    return p




async def _save_upload_temp(upload: UploadFile, allowed_exts: tuple[str, ...]) -> tuple[Path, str]:
    orig_name = _safe_filename(upload.filename or "upload.3mf")
    ext = Path(orig_name).suffix.lower()
    if ext not in allowed_exts:
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(allowed_exts)}")
    data = await upload.read(_MAX_UPLOAD_BYTES + 1)
    if len(data) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 120 MB limit.")
    if not data.strip():
        raise HTTPException(status_code=400, detail="Empty upload.")
    tmp_path = _out_dir() / f"in_{secrets.token_hex(8)}{ext}"
    tmp_path.write_bytes(data)
    return tmp_path, orig_name


async def _is_global_ams_auto_unload_disabled() -> bool:
    """Read global SpoolPilot `disable_ams_auto_unload` setting (Item 8) so generated End G-code respects it."""
    try:
        conn = await get_db()
        try:
            cur = await conn.execute("SELECT value FROM settings WHERE key = 'disable_ams_auto_unload' LIMIT 1")
            row = await cur.fetchone()
            return bool(row and str(row["value"] or "").strip().lower() in ("true", "1", "yes", "on"))
        finally:
            await conn.close()
    except Exception:
        return False


def _serialize_wizard_config(cfg: wiz.WizardConfig) -> dict[str, Any]:
    return asdict(cfg)


def _parse_bool_strict(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("false", "0", "no", "off", ""):
            return False
        if low in ("true", "1", "yes", "on"):
            return True
    return bool(val)


def _dict_to_wizard_config(data: dict[str, Any]) -> wiz.WizardConfig:
    import math
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Wizard config must be a JSON object.")
    defaults = asdict(wiz.WizardConfig())
    filtered: dict[str, Any] = {}
    for k, default_v in defaults.items():
        if k in data and data[k] is not None:
            raw_v = data[k]
            if isinstance(default_v, bool):
                filtered[k] = _parse_bool_strict(raw_v)
            elif isinstance(default_v, int):
                if isinstance(raw_v, bool):
                    filtered[k] = default_v
                else:
                    try:
                        filtered[k] = int(raw_v)
                    except (TypeError, ValueError):
                        filtered[k] = default_v
            else:
                filtered[k] = str(raw_v)
        else:
            filtered[k] = default_v
    raw_zoff = str(filtered.get("pei_z_offset", "-0.02")).strip()
    try:
        zoff_val = float(raw_zoff)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid pei_z_offset: must be a number between -0.15 and +0.15 mm.") from exc
    if not math.isfinite(zoff_val) or not (-0.15 <= zoff_val <= 0.15):
        raise HTTPException(status_code=400, detail="pei_z_offset out of safe range [-0.15, +0.15] mm.")
    filtered["pei_z_offset"] = f"{zoff_val:+.2f}" if zoff_val > 0 else f"{zoff_val:.2f}"
    return wiz.WizardConfig(**filtered)


# ---------------------------------------------------------------------------
# Catalog & Status
# ---------------------------------------------------------------------------

CATEGORIES_ORDER = [
    "Wszystkie",
    "Start & Przygotowanie",
    "Wyłączanie funkcji",
    "Szybkość & Sport",
    "Jakość & Cisza",
    "Koniec & Automatyzacja",
    "⭐ Moje Zestawy",
]

FILAMENT_SUBGROUPS = ["Wszystkie", "PLA Basic", "PLA Matte", "PETG Basic", "PETG HF", "TPU", "Inne"]


@router.get("/catalog")
async def get_gcode_studio_catalog() -> dict[str, Any]:
    """Full catalog of presets, 121 nozzle process profiles, 27 tuned filaments, 12 melodies, wizard & Bambu status."""
    presets_out = [
        i18n_en.enrich_preset_en(
            {
                "id": p.id,
                "name": p.name,
                "category": p.category,
                "icon": p.icon,
                "short_desc": p.short_desc,
                "details": p.details,
                "badge": p.badge,
                "supports_3mf": p.supports_3mf,
                "supports_gcode": p.supports_gcode,
                "requires_param": p.requires_param,
                "default_param": p.default_param,
                "watch_out": p.watch_out,
                "sub_group": p.sub_group,
                "melody_key": eng.MELODY_PRESET_MAP.get(p.id),
                "is_filament_tuned": p.id in eng.FILAMENT_PRESET_SPECS,
            }
        )
        for p in eng.PRESETS
    ]

    process_out: list[dict[str, Any]] = []
    filaments_out: list[dict[str, Any]] = []

    melodies_out = [
        i18n_en.enrich_melody_en(
            {
                "key": k,
                "label": str(sp.get("label", k)),
                "icon": str(sp.get("icon", "🎵")),
                "desc": str(sp.get("desc", "")),
                "watch_out": str(sp.get("watch_out", "")),
                "notes": [list(n) for n in sp.get("notes", [])],
                "gcode": mel.notes_to_m1006(sp.get("notes", []), volume_pct=100),
            }
        )
        for k, sp in mel.MELODY_SPECS.items()
    ]

    def _sys_info() -> dict[str, Any]:
        printers = wiz.list_available_printers()
        user_printers = [{"name": nm, "path": jp} for nm, jp in wiz.list_user_printer_profiles()]
        bambu_installed = eng._get_bambu_exe() is not None
        bambu_running = eng.is_bambu_studio_running()
        cloud_sync = eng.get_bambu_cloud_sync_enabled()
        open_proj = eng.detect_bambu_studio_project()
        combos = eng.load_custom_combos()
        return {
            "available_printers": printers,
            "user_printer_profiles": user_printers,
            "bambu_studio_installed": bambu_installed,
            "bambu_studio_running": bambu_running,
            "bambu_cloud_sync_enabled": cloud_sync,
            "open_project_path": open_proj,
            "combos": combos,
        }

    sys_info = await asyncio.to_thread(_sys_info)

    # Also return compatible .3mf / .gcode files from SpoolPilot's 3D library
    lib_files: list[dict[str, Any]] = []
    conn = await get_db()
    try:
        cur = await conn.execute(
            """
            SELECT id, title, filename, file_ext, size_bytes
            FROM model_library
            WHERE LOWER(file_ext) IN ('.3mf', '3mf', '.gcode', 'gcode')
            ORDER BY id DESC LIMIT 120
            """
        )
        lib_files = [dict(r) for r in await cur.fetchall()]
    except Exception:
        lib_files = []
    finally:
        await conn.close()

    return {
        "ok": True,
        "categories": CATEGORIES_ORDER,
        "filament_subgroups": FILAMENT_SUBGROUPS,
        "presets": presets_out,
        "exclusive_groups": eng.PRESET_EXCLUSIVE_GROUPS,
        "exclusive_group_labels": eng.PRESET_EXCLUSIVE_GROUP_LABELS,
        "conflict_rules": eng.PRESET_CONFLICT_RULES,
        "process_profiles": [],
        "filament_profiles": [],
        "melodies": melodies_out,
        "wizard_melody_options": wiz.WIZARD_MELODY_OPTIONS,
        "wizard_templates": {k: _serialize_wizard_config(v) for k, v in wiz.WIZARD_TEMPLATES.items()},
        "custom_wizard_templates": await asyncio.to_thread(wiz.load_custom_wizard_templates),
        "wizard_default": _serialize_wizard_config(wiz.WizardConfig()),
        "library_files": lib_files,
        **sys_info,
    }


# ---------------------------------------------------------------------------
# Custom Combos (Moje Zestawy)
# ---------------------------------------------------------------------------

class ComboSaveRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    preset_ids: list[str] = Field(..., min_length=1, max_length=60)


@router.post("/combos")
async def save_combo(payload: ComboSaveRequest) -> dict[str, Any]:
    clean_name = payload.name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Combo name cannot be empty.")
    valid_ids = [pid for pid in payload.preset_ids if pid in eng.PRESET_BY_ID]
    if not valid_ids:
        raise HTTPException(status_code=400, detail="No valid preset IDs selected.")

    def _save() -> dict[str, list[str]]:
        combos = eng.load_custom_combos()
        combos[clean_name] = valid_ids
        eng.save_custom_combos(combos)
        return combos

    combos = await asyncio.to_thread(_save)
    return {"ok": True, "combos": combos}


@router.delete("/combos/{combo_name:path}")
async def delete_combo(combo_name: str) -> dict[str, Any]:
    def _del() -> dict[str, list[str]]:
        combos = eng.load_custom_combos()
        combos.pop(combo_name, None)
        eng.save_custom_combos(combos)
        return combos

    combos = await asyncio.to_thread(_del)
    return {"ok": True, "combos": combos}


# ---------------------------------------------------------------------------
# Apply Presets to .3mf / .gcode
# ---------------------------------------------------------------------------

@router.post("/apply")
async def apply_presets_endpoint(
    preset_ids_json: str = Form(...),
    params_json: str = Form("{}"),
        open_in_studio: bool = Form(False),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    try:
        preset_ids = json.loads(preset_ids_json)
        params = json.loads(params_json or "{}")
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON for preset_ids or params.") from exc
    if not isinstance(preset_ids, list) or not preset_ids:
        raise HTTPException(status_code=400, detail="Select at least one preset.")
    unknown_pids = [str(x) for x in preset_ids if str(x) not in eng.PRESET_BY_ID]
    if unknown_pids:
        raise HTTPException(status_code=400, detail=f"Unknown preset ID(s): {', '.join(unknown_pids[:5])}")
    if not isinstance(params, dict):
        params = {}
    str_params = {str(k): str(v) for k, v in params.items()}

    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
        cleanup_in = in_path
    else:
        raise HTTPException(status_code=400, detail="Please upload a .3mf or .gcode file.")

    ext = in_path.suffix.lower()
    stem, out_ext_full = _split_3mf_stem_ext(orig_name, ext)
    out_filename = _safe_filename(f"{stem}_modded{out_ext_full}", f"modded{out_ext_full}")
    out_path = _out_dir() / f"out_{secrets.token_hex(8)}_{out_filename}"

    eff_preset_ids = [str(x) for x in preset_ids]
    if await _is_global_ams_auto_unload_disabled() and "disable_ams_unload_end" not in eff_preset_ids:
        eff_preset_ids.insert(0, "disable_ams_unload_end")

    try:
        if ext == ".3mf":
            changes = await asyncio.to_thread(
                eng.apply_presets_to_3mf, str(in_path), str(out_path), eff_preset_ids, str_params
            )
        else:
            changes = await asyncio.to_thread(
                eng.apply_presets_to_gcode, str(in_path), str(out_path), eff_preset_ids, str_params
            )
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if cleanup_in and cleanup_in.exists():
            try:
                cleanup_in.unlink()
            except OSError:
                pass

    opened_studio = False
    if open_in_studio and eng._get_bambu_exe() is not None:
        try:
            await asyncio.to_thread(eng.open_in_bambu_studio, str(out_path))
            opened_studio = True
        except Exception:
            opened_studio = False

    from urllib.parse import quote

    token = _register_download(out_path, out_filename)
    bc_url = (
        f"bambu-connect://import-file?path={quote(str(out_path.resolve()), safe='')}"
        f"&name={quote(out_filename, safe='')}&version=1.0.0"
    )
    return {
        "ok": True,
        "changes": changes,
        "output_filename": out_filename,
        "download_token": token,
        "download_url": f"/api/gcode-studio/download/{token}",
        "bambu_connect_url": bc_url,
        "opened_in_studio": opened_studio,
    }


@router.get("/download/{token}")
async def download_generated_file(token: str):
    _prune_downloads()
    entry = _DOWNLOAD_STORE.get(token)
    if not entry:
        raise HTTPException(status_code=404, detail="Download link expired or not found.")
    path, filename, _ = entry
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Generated file no longer exists.")
    return FileResponse(path=str(path), filename=filename, media_type="application/octet-stream")


def resolve_wizard_download_token(token: str) -> tuple[Path, str] | None:
    """Resolve a live G-code Studio download token to `(local_path, output_filename)`."""
    _prune_downloads()
    entry = _DOWNLOAD_STORE.get(str(token or "").strip())
    if not entry:
        return None
    path, filename, _ = entry
    if not path.is_file():
        return None
    return path, filename


# ---------------------------------------------------------------------------
# Save Printer Profile / Install Filament & Process Profiles to Bambu Studio
# ---------------------------------------------------------------------------

class SavePrinterProfileRequest(BaseModel):
    profile_name: str = Field(..., min_length=1, max_length=120)
    preset_ids: list[str] = Field(..., min_length=1)
    params: dict[str, str] = Field(default_factory=dict)


@router.post("/save-printer-profile")
async def save_printer_profile(payload: SavePrinterProfileRequest) -> dict[str, Any]:
    unknown_pids = [str(x) for x in payload.preset_ids if str(x) not in eng.PRESET_BY_ID]
    if unknown_pids:
        raise HTTPException(status_code=400, detail=f"Unknown preset ID(s): {', '.join(unknown_pids[:5])}")

    def _run() -> tuple[list[str], list[str], bool]:
        saved, logs = eng.save_as_bambu_printer_profile(
            payload.profile_name.strip(),
            payload.preset_ids,
            payload.params,
        )
        return saved, logs, eng.is_bambu_studio_running()

    try:
        saved, logs, running = await asyncio.to_thread(_run)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "saved_paths": saved, "changes": logs, "bambu_running": running}










# ---------------------------------------------------------------------------
# Melodies M1006 Generator
# ---------------------------------------------------------------------------

class MelodyGcodeRequest(BaseModel):
    melody_key: str
    volume_pct: int = Field(100, ge=5, le=100)


@router.post("/melodies/gcode")
async def generate_melody_gcode(payload: MelodyGcodeRequest) -> dict[str, Any]:
    sp = mel.MELODY_SPECS.get(payload.melody_key)
    if not sp:
        raise HTTPException(status_code=404, detail="Unknown melody key.")
    gcode = mel.notes_to_m1006(sp["notes"], volume_pct=payload.volume_pct)
    return {
        "ok": True,
        "key": payload.melody_key,
        "label": sp["label"],
        "volume_pct": payload.volume_pct,
        "gcode": gcode,
        "notes": [list(n) for n in sp["notes"]],
    }


# ---------------------------------------------------------------------------
# Permanent G-code Wizard
# ---------------------------------------------------------------------------

class WizardPayload(BaseModel):
    config: dict[str, Any]
    override_gcodes: dict[str, str] | None = None
    editing_path: str | None = None


@router.post("/wizard/preview")
async def wizard_preview(payload: WizardPayload) -> dict[str, Any]:
    cfg = _dict_to_wizard_config(payload.config)
    try:
        res = await asyncio.to_thread(wiz.build_wizard_gcodes, cfg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "config": _serialize_wizard_config(cfg), **res}


@router.post("/wizard/save")
async def wizard_save(payload: WizardPayload) -> dict[str, Any]:
    cfg = _dict_to_wizard_config(payload.config)
    validated_edit: str | None = None
    if payload.editing_path and str(payload.editing_path).strip():
        validated_edit = str(_validate_user_profile_path(payload.editing_path, allowed_kinds=("machine",)))

    def _run() -> tuple[list[str], dict[str, Any], bool]:
        saved, res = wiz.save_wizard_profile_to_bambu(cfg, payload.override_gcodes, validated_edit)
        return saved, res, eng.is_bambu_studio_running()

    try:
        saved, res, running = await asyncio.to_thread(_run)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "saved_paths": saved,
        "bambu_running": running,
        **res,
    }


class WizardTemplateSaveRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    config: dict[str, Any]


@router.get("/wizard/templates")
async def list_custom_wizard_templates() -> dict[str, Any]:
    tpls = await asyncio.to_thread(wiz.load_custom_wizard_templates)
    return {"ok": True, "templates": tpls}


@router.post("/wizard/templates")
async def save_custom_wizard_template_api(payload: WizardTemplateSaveRequest) -> dict[str, Any]:
    cfg = _dict_to_wizard_config(payload.config)
    try:
        tpls = await asyncio.to_thread(wiz.save_custom_wizard_template, payload.name, _serialize_wizard_config(cfg))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "templates": tpls}


@router.delete("/wizard/templates/{tpl_name:path}")
async def delete_custom_wizard_template_api(tpl_name: str) -> dict[str, Any]:
    tpls = await asyncio.to_thread(wiz.delete_custom_wizard_template, tpl_name)
    return {"ok": True, "templates": tpls}


@router.post("/wizard/apply-file")
async def wizard_apply_to_file(
    config_json: str = Form(...),
    override_gcodes_json: str = Form(""),
    dry_run: bool = Form(False),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    try:
        cfg = _dict_to_wizard_config(json.loads(config_json))
        override_g = json.loads(override_gcodes_json) if override_gcodes_json.strip() else None
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid wizard JSON.") from exc
    if override_g is not None and not isinstance(override_g, dict):
        raise HTTPException(status_code=400, detail="override_gcodes_json must be a JSON object.")

    if file is None or not file.filename:
        raise HTTPException(status_code=400, detail="Upload a .3mf or .gcode file to apply Wizard settings.")
    in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
    ext = in_path.suffix.lower()
    stem, out_ext_full = _split_3mf_stem_ext(orig_name, ext)
    out_filename = _safe_filename(f"{stem}_SpoolPilot_Wizard{out_ext_full}", f"SpoolPilot_Wizard{out_ext_full}")
    out_path = _out_dir() / f"wiz_{secrets.token_hex(8)}{ext}"
    try:
        res = await asyncio.to_thread(
            wiz.apply_wizard_config_to_file,
            cfg,
            str(in_path),
            str(out_path),
            override_g,
            bool(dry_run),
        )
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if in_path.exists():
            try:
                in_path.unlink()
            except OSError:
                pass

    if dry_run:
        out_path.unlink(missing_ok=True)
        return {
            "ok": True,
            "output_filename": out_filename,
            **res,
        }

    try:
        plates = await asyncio.to_thread(plate_numbers, out_path)
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    token = _register_download(out_path, out_filename)
    return {
        "ok": True,
        "output_filename": out_filename,
        "plate_indices": plates,
        "download_token": token,
        "download_url": f"/api/gcode-studio/download/{token}",
        **res,
    }


class WizardLoadProfileRequest(BaseModel):
    json_path: str


@router.post("/wizard/load-profile")
async def wizard_load_profile(payload: WizardLoadProfileRequest) -> dict[str, Any]:
    p = _validate_user_profile_path(payload.json_path, allowed_kinds=("machine",))
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Printer profile not found.")
    try:
        cfg, notes = await asyncio.to_thread(wiz.load_wizard_config_from_profile, str(p))
        raw_d = json.loads(await asyncio.to_thread(p.read_text, encoding="utf-8-sig"))
        audit = profile_editor.audit_profile("machine", raw_d, raw_d)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "config": _serialize_wizard_config(cfg),
        "notes": notes,
        "editing_path": str(p),
        "raw_gcodes": {
            "machine_start_gcode": str(raw_d.get("machine_start_gcode") or ""),
            "machine_end_gcode": str(raw_d.get("machine_end_gcode") or ""),
            "before_layer_change_gcode": str(raw_d.get("before_layer_change_gcode") or ""),
            "time_lapse_gcode": str(raw_d.get("time_lapse_gcode") or ""),
        },
        "audit": audit,
        "bambu_running": await asyncio.to_thread(eng.is_bambu_studio_running),
    }


@router.post("/wizard/test-cli")
async def wizard_test_cli(
    config_json: str = Form(...),
    override_gcodes_json: str = Form(""),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    if eng._get_bambu_exe() is None:
        raise HTTPException(status_code=400, detail="Bambu Studio executable not found on this PC.")
    try:
        cfg = _dict_to_wizard_config(json.loads(config_json))
        override_g = json.loads(override_gcodes_json) if override_gcodes_json.strip() else None
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid wizard JSON.") from exc
    if override_g is not None and not isinstance(override_g, dict):
        raise HTTPException(status_code=400, detail="override_gcodes_json must be a JSON object.")

    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, _ = await _save_upload_temp(file, (".3mf",))
        cleanup_in = in_path
        if in_path.suffix.lower() != ".3mf":
            raise HTTPException(status_code=400, detail="CLI slicing test requires a .3mf project file.")
    else:
        raise HTTPException(status_code=400, detail="Select a sample .3mf file (upload or library) for CLI test.")

    try:
        res = await asyncio.to_thread(wiz.test_wizard_in_cli, cfg, str(in_path), override_g)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if cleanup_in and cleanup_in.exists():
            try:
                cleanup_in.unlink()
            except OSError:
                pass
    return {"ok": bool(res.get("ok")), **res}


# ---------------------------------------------------------------------------
# Bambu Studio User Profile Manager
# ---------------------------------------------------------------------------

@router.get("/profiles")
async def list_bambu_profiles() -> dict[str, Any]:
    def _load() -> dict[str, Any]:
        profs = eng.list_user_bambu_profiles()
        keep_dups, rm_dups = eng.find_duplicate_bambuspools()
        all_dups = eng.find_all_duplicate_profiles()
        return {
            "ok": True,
            "profiles": profs,
            "bambu_running": eng.is_bambu_studio_running(),
            "cloud_sync_enabled": eng.get_bambu_cloud_sync_enabled(),
            "duplicate_bambuspools_count": len(rm_dups),
            "duplicate_bambuspools_keep": len(keep_dups),
            "duplicate_profiles_count": all_dups["total_duplicates"],
            "duplicate_profiles_by_category": all_dups["by_category"],
            "duplicate_profiles": all_dups["items"],
        }

    return await asyncio.to_thread(_load)


@router.get("/profiles/duplicates")
async def list_duplicate_profiles() -> dict[str, Any]:
    res = await asyncio.to_thread(eng.find_all_duplicate_profiles)
    return {"ok": True, **res}


class ProfilePathRequest(BaseModel):
    json_path: str


class ProfileRenameRequest(BaseModel):
    json_path: str
    new_name: str = Field(..., min_length=1, max_length=140)


class ProfileUpdateParamsRequest(BaseModel):
    json_path: str
    kind: str  # "filament" | "process"
    updates: dict[str, str]


class ProfileExportZipRequest(BaseModel):
    json_paths: list[str] = Field(..., min_length=1)


class CloudSyncToggleRequest(BaseModel):
    enabled: bool


@router.post("/profiles/rename")
async def rename_profile(payload: ProfileRenameRequest) -> dict[str, Any]:
    p = _validate_user_profile_path(payload.json_path)
    try:
        new_path = await asyncio.to_thread(eng.rename_user_bambu_profile, str(p), payload.new_name.strip())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "new_path": new_path}


@router.post("/profiles/duplicate")
async def duplicate_profile(payload: ProfileRenameRequest) -> dict[str, Any]:
    p = _validate_user_profile_path(payload.json_path)
    try:
        new_path = await asyncio.to_thread(eng.duplicate_user_bambu_profile, str(p), payload.new_name.strip())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "new_path": new_path}


@router.post("/profiles/delete")
async def delete_profile(payload: ProfilePathRequest) -> dict[str, Any]:
    p = _validate_user_profile_path(payload.json_path)
    try:
        msg = await asyncio.to_thread(eng.delete_user_bambu_profile, str(p))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "deleted": msg}


@router.post("/profiles/update-params")
async def update_profile_params(payload: ProfileUpdateParamsRequest) -> dict[str, Any]:
    if payload.kind not in ("filament", "process"):
        raise HTTPException(status_code=400, detail="kind must be 'filament' or 'process'.")
    p = _validate_user_profile_path(payload.json_path, allowed_kinds=(payload.kind,))
    try:
        if payload.kind == "filament":
            res = await asyncio.to_thread(eng.update_filament_profile_params, str(p), payload.updates)
        else:
            res = await asyncio.to_thread(eng.update_process_profile_params, str(p), payload.updates)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "updated": res}


@router.post("/profiles/export-zip")
async def export_profiles_zip(payload: ProfileExportZipRequest) -> dict[str, Any]:
    valid_paths = [str(_validate_user_profile_path(rp)) for rp in payload.json_paths]
    out_name = f"bambu_profiles_export_{int(time.time())}.zip"
    out_path = _out_dir() / f"zip_{secrets.token_hex(8)}_{out_name}"
    try:
        cnt = await asyncio.to_thread(eng.export_user_profiles_zip, valid_paths, str(out_path))
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    token = _register_download(out_path, out_name)
    return {"ok": True, "count": cnt, "download_token": token, "download_url": f"/api/gcode-studio/download/{token}"}


@router.post("/profiles/import-zip")
async def import_profiles_zip(file: UploadFile = File(...)) -> dict[str, Any]:
    tmp_zip, _ = await _save_upload_temp(file, (".zip",))
    try:
        imported = await asyncio.to_thread(eng.import_user_profiles_zip, str(tmp_zip))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if tmp_zip.exists():
            try:
                tmp_zip.unlink()
            except OSError:
                pass
    return {"ok": True, "imported_count": len(imported), "imported": imported}


class ProfileRawUpdateRequest(BaseModel):
    json_path: str
    raw_json: dict[str, Any]


class ProfileSetBedTypeRequest(BaseModel):
    json_path: str
    bed_type: str = Field(..., min_length=1, max_length=80)


class ProfileBatchDeleteRequest(BaseModel):
    json_paths: list[str] = Field(..., min_length=1, max_length=200)


class OpenDownloadInStudioRequest(BaseModel):
    download_token: str = Field(..., min_length=4, max_length=128)


@router.post("/profiles/raw-update")
async def update_profile_raw_json(payload: ProfileRawUpdateRequest) -> dict[str, Any]:
    p = _validate_user_profile_path(payload.json_path)
    try:
        updated = await asyncio.to_thread(eng.update_raw_user_profile_json, str(p), payload.raw_json)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "updated": updated}


@router.post("/profiles/set-bed-type")
async def set_profile_bed_type(payload: ProfileSetBedTypeRequest) -> dict[str, Any]:
    p = _validate_user_profile_path(payload.json_path, allowed_kinds=("machine",))
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Printer profile not found.")
    try:
        data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        prof_name = str(data.get("name") or p.stem)
    except Exception:
        prof_name = p.stem
    raw_bed = payload.bed_type.strip()
    raw_bed_low = raw_bed.lower()
    if raw_bed in eng.BAMBU_BED_NAME_TO_ID:
        bambu_bed = raw_bed
    elif any(k in raw_bed_low for k in ("textured", "supertack", "cool plate", "smooth pei", "high temp", "zamiennik", "engineering")):
        bambu_bed = wiz._wizard_plate_to_bambu(raw_bed)[0]
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported bed_type: {raw_bed}")
    ok, msg = await asyncio.to_thread(eng.set_bambu_profile_bed_type, prof_name, bambu_bed)
    return {"ok": ok, "profile_name": prof_name, "bed_type": bambu_bed, "message": msg}


@router.post("/profiles/batch-delete")
async def batch_delete_profiles(payload: ProfileBatchDeleteRequest) -> dict[str, Any]:
    valid_paths = [_validate_user_profile_path(rp) for rp in payload.json_paths]
    deleted_local = 0
    queued_cloud = 0
    errors: list[str] = []
    for p in valid_paths:
        try:
            mode = await asyncio.to_thread(eng.delete_user_bambu_profile, str(p))
            if mode == "queued_cloud_delete":
                queued_cloud += 1
            else:
                deleted_local += 1
        except Exception as exc:
            errors.append(f"{p.name}: {exc}")
    return {
        "ok": True,
        "deleted_local": deleted_local,
        "queued_cloud_delete": queued_cloud,
        "total_deleted": deleted_local + queued_cloud,
        "errors": errors,
    }


class CleanupDuplicatesRequest(BaseModel):
    paths: list[str] | None = None
    scope: str = "all"  # "all" | "bambuspool"


@router.post("/profiles/cleanup-duplicates")
async def cleanup_duplicate_profiles(payload: CleanupDuplicatesRequest | None = None) -> dict[str, Any]:
    scope = (payload.scope if payload else "all") or "all"
    if scope == "bambuspool":
        cnt, msg = await asyncio.to_thread(eng.cleanup_duplicate_bambuspools)
        return {"ok": True, "removed_count": cnt, "message": msg}
    valid_paths: list[str] | None = None
    if payload and payload.paths is not None:
        valid_paths = [str(_validate_user_profile_path(rp)) for rp in payload.paths]
    res = await asyncio.to_thread(eng.cleanup_all_duplicate_profiles, valid_paths)
    return {
        "ok": True,
        "message": f"Removed {res['removed_count']} duplicate/superseded profile(s) (backup: {res['backup_dir'] or 'none'}).",
        **res,
    }


@router.post("/profiles/cloud-sync")
async def toggle_bambu_cloud_sync(payload: CloudSyncToggleRequest) -> dict[str, Any]:
    def _run() -> tuple[bool, str, bool | None]:
        ok, msg = eng.set_bambu_cloud_sync_enabled(payload.enabled)
        return ok, msg, eng.get_bambu_cloud_sync_enabled()

    ok, msg, enabled_now = await asyncio.to_thread(_run)
    return {"ok": ok, "message": msg, "cloud_sync_enabled": enabled_now}


@router.post("/profiles/close-bambu")
async def close_bambu_studio_proc() -> dict[str, Any]:
    def _run() -> tuple[bool, bool]:
        closed = eng.close_bambu_studio()
        return closed, eng.is_bambu_studio_running()

    closed, running = await asyncio.to_thread(_run)
    return {"ok": True, "closed": closed, "bambu_running": running}


@router.post("/tools/open-in-studio")
async def open_generated_in_bambu_studio(payload: OpenDownloadInStudioRequest) -> dict[str, Any]:
    _prune_downloads()
    entry = _DOWNLOAD_STORE.get(payload.download_token)
    if not entry:
        raise HTTPException(status_code=404, detail="Download link expired or not found.")
    path, filename, _ = entry
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Generated file no longer exists.")
    if eng._get_bambu_exe() is None:
        raise HTTPException(status_code=400, detail="Bambu Studio executable not found on this PC.")
    try:
        await asyncio.to_thread(eng.open_in_bambu_studio, str(path))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "opened": filename}


# ---------------------------------------------------------------------------
# Tools: File Analyzer, .3mf Diff, Temp Tower Generator
# ---------------------------------------------------------------------------

@router.post("/tools/analyze")
async def analyze_gcode_or_3mf(
    price_per_kg_pln: float = Form(60.0),
    plate_index: int | None = Form(None),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    import math
    if not math.isfinite(price_per_kg_pln) or price_per_kg_pln < 0 or price_per_kg_pln > 100000:
        raise HTTPException(status_code=400, detail="Invalid price_per_kg_pln: must be a finite number >= 0.")
    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
        cleanup_in = in_path
    else:
        raise HTTPException(status_code=400, detail="Please upload a .3mf or .gcode file.")

    try:
        info = await asyncio.to_thread(eng.analyze_file, str(in_path), float(price_per_kg_pln), plate_index)
        if info.get("ok") is False:
            raise ValueError(info.get("error") or "Invalid G-code file")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if cleanup_in and cleanup_in.exists():
            try:
                cleanup_in.unlink()
            except OSError:
                pass
    return {"ok": True, "filename": orig_name, "analysis": info}


@router.post("/tools/compare-3mf")
async def compare_two_3mf(
    file_a: UploadFile = File(...),
    file_b: UploadFile = File(...),
) -> dict[str, Any]:
    pa, na = await _save_upload_temp(file_a, (".3mf",))
    pb: Path | None = None
    try:
        pb, nb = await _save_upload_temp(file_b, (".3mf",))
        diffs = await asyncio.to_thread(eng.compare_3mf_files, str(pa), str(pb))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        for p in (pa, pb):
            if p and p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass
    return {
        "ok": True,
        "file_a": na,
        "file_b": nb,
        "diff_count": len(diffs),
        "diffs": [{"key": k, "val_a": va, "val_b": vb} for k, va, vb in diffs],
    }


@router.post("/tools/temp-tower")
async def create_temp_tower(
    start_temp: int = Form(230),
    end_temp: int = Form(195),
    step_temp: int = Form(5),
    step_mm: float = Form(5.0),
    base_height_mm: float = Form(1.0),
        file: UploadFile | None = File(None),
) -> dict[str, Any]:
    if not (160 <= start_temp <= 320 and 160 <= end_temp <= 320):
        raise HTTPException(status_code=400, detail="Temperatures must be between 160°C and 320°C.")
    if step_temp < 1 or step_temp > 30:
        raise HTTPException(status_code=400, detail="step_temp must be between 1 and 30°C.")
    if not math.isfinite(step_mm) or step_mm < 0.5 or step_mm > 50:
        raise HTTPException(status_code=400, detail="step_mm must be between 0.5 and 50 mm.")
    if not math.isfinite(base_height_mm) or base_height_mm < 0 or base_height_mm > 200:
        raise HTTPException(status_code=400, detail="base_height_mm must be between 0 and 200 mm.")

    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
        cleanup_in = in_path
    else:
        raise HTTPException(status_code=400, detail="Please upload a .3mf or .gcode file.")

    stem_tt, out_ext_tt = _split_3mf_stem_ext(orig_name, in_path.suffix.lower())
    out_name = _safe_filename(f"{stem_tt}_temptower_{start_temp}-{end_temp}C{out_ext_tt}", f"temptower{out_ext_tt}")
    out_path = _out_dir() / f"tt_{secrets.token_hex(8)}_{out_name}"
    try:
        logs = await asyncio.to_thread(
            eng.inject_temp_tower,
            str(in_path),
            str(out_path),
            int(start_temp),
            int(end_temp),
            int(step_temp),
            float(step_mm),
            float(base_height_mm),
        )
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if cleanup_in and cleanup_in.exists():
            try:
                cleanup_in.unlink()
            except OSError:
                pass
    from urllib.parse import quote

    token = _register_download(out_path, out_name)
    bc_url = (
        f"bambu-connect://import-file?path={quote(str(out_path.resolve()), safe='')}"
        f"&name={quote(out_name, safe='')}&version=1.0.0"
    )
    return {
        "ok": True,
        "changes": logs,
        "output_filename": out_name,
        "download_token": token,
        "download_url": f"/api/gcode-studio/download/{token}",
        "bambu_connect_url": bc_url,
    }


# ---------------------------------------------------------------------------
# v8.4.0 100% Additive G-code Studio Power Tools (Zero Touches to Existing)
# ---------------------------------------------------------------------------


@router.get("/reference")
async def get_gcode_reference() -> dict[str, Any]:
    from .calibration_towers import TOWER_MODES
    from .gcode_reference import BAMBU_GCODE_REFERENCE
    from .melody_composer import RTTTL_STARTER_PRESETS

    return {
        "ok": True,
        "commands": BAMBU_GCODE_REFERENCE,
        "rtttl_presets": RTTTL_STARTER_PRESETS,
        "tower_modes": TOWER_MODES,
    }


class ParseRtttlReq(BaseModel):
    rtttl: str = Field(..., min_length=4, max_length=2500)
    volume_pct: int = Field(80, ge=5, le=100)
    tempo_scale: float = Field(1.0, ge=0.4, le=2.5)
    transpose_semitones: int = Field(0, ge=-24, le=24)


@router.post("/melodies/parse-rtttl")
async def parse_custom_rtttl_melody(req: ParseRtttlReq) -> dict[str, Any]:
    from .melody_composer import parse_rtttl_to_m1006

    try:
        return parse_rtttl_to_m1006(
            req.rtttl,
            volume_pct=req.volume_pct,
            tempo_scale=req.tempo_scale,
            transpose_semitones=req.transpose_semitones,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/tools/calibration-tower")
async def create_calibration_tower(
    mode: str = Form("pa_k"),
    start_val: float = Form(0.010),
    end_val: float = Form(0.060),
    step_val: float = Form(0.005),
    step_height_mm: float = Form(5.0),
    base_height_mm: float = Form(1.0),
        file: UploadFile | None = File(None),
) -> dict[str, Any]:
    from urllib.parse import quote
    from .calibration_towers import inject_calibration_tower

    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
        cleanup_in = in_path
    else:
        raise HTTPException(status_code=400, detail="Please upload a .3mf or .gcode file.")

    try:
        raw_bytes = await asyncio.to_thread(_read_file_capped, in_path)
        out_bytes, meta = await asyncio.to_thread(
            inject_calibration_tower,
            raw_bytes,
            orig_name,
            mode,
            float(start_val),
            float(end_val),
            float(step_val),
            float(step_height_mm),
            float(base_height_mm),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if cleanup_in and cleanup_in.exists():
            try:
                cleanup_in.unlink()
            except OSError:
                pass

    stem_ct, out_ext_ct = _split_3mf_stem_ext(orig_name, in_path.suffix.lower())
    out_name = _safe_filename(f"{stem_ct}_{meta['mode']}_tower{out_ext_ct}", f"cal_tower{out_ext_ct}")
    out_path = _out_dir() / f"ct_{secrets.token_hex(8)}_{out_name}"
    await asyncio.to_thread(out_path.write_bytes, out_bytes)
    token = _register_download(out_path, out_name)
    bc_url = (
        f"bambu-connect://import-file?path={quote(str(out_path.resolve()), safe='')}"
        f"&name={quote(out_name, safe='')}&version=1.0.0"
    )
    meta.update(
        {
            "output_filename": out_name,
            "download_token": token,
            "download_url": f"/api/gcode-studio/download/{token}",
            "bambu_connect_url": bc_url,
        }
    )
    return meta


@router.post("/tools/inspect-layers")
async def inspect_layers_xray(
    printer_profile: str = Form("a1"),
    plate_index: int | None = Form(None),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    from .gcode_inspector import inspect_gcode_layers

    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
        cleanup_in = in_path
    else:
        raise HTTPException(status_code=400, detail="Provide a .gcode or sliced .gcode.3mf upload.")

    try:
        raw_bytes = await asyncio.to_thread(_read_file_capped, in_path)
        return await asyncio.to_thread(inspect_gcode_layers, raw_bytes, orig_name, printer_profile, plate_index=plate_index)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if cleanup_in and cleanup_in.exists():
            try:
                cleanup_in.unlink()
            except OSError:
                pass


@router.post("/tools/inject-layer-events")
async def inject_multi_layer_events(
    events_json: str = Form(...),
    printer_profile: str = Form(""),
        file: UploadFile | None = File(None),
) -> dict[str, Any]:
    from urllib.parse import quote
    from .layer_events import inject_layer_events

    try:
        events = json.loads(events_json)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid events_json: {exc}") from exc

    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
        cleanup_in = in_path
    else:
        raise HTTPException(status_code=400, detail="Please upload a .3mf or .gcode file.")

    try:
        raw_bytes = await asyncio.to_thread(_read_file_capped, in_path)
        out_bytes, meta = await asyncio.to_thread(inject_layer_events, raw_bytes, orig_name, events, printer_profile)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if cleanup_in and cleanup_in.exists():
            try:
                cleanup_in.unlink()
            except OSError:
                pass

    stem_ev, out_ext_ev = _split_3mf_stem_ext(orig_name, in_path.suffix.lower())
    out_name = _safe_filename(f"{stem_ev}_events{out_ext_ev}", f"events{out_ext_ev}")
    out_path = _out_dir() / f"ev_{secrets.token_hex(8)}_{out_name}"
    await asyncio.to_thread(out_path.write_bytes, out_bytes)
    token = _register_download(out_path, out_name)
    bc_url = (
        f"bambu-connect://import-file?path={quote(str(out_path.resolve()), safe='')}"
        f"&name={quote(out_name, safe='')}&version=1.0.0"
    )
    meta.update(
        {
            "output_filename": out_name,
            "download_token": token,
            "download_url": f"/api/gcode-studio/download/{token}",
            "bambu_connect_url": bc_url,
        }
    )
    return meta


class ProfileDiffReq(BaseModel):
    path_a: str
    path_b: str


@router.post("/profiles/diff")
async def diff_user_profiles(req: ProfileDiffReq) -> dict[str, Any]:
    pa = _validate_user_profile_path(req.path_a)
    pb = _validate_user_profile_path(req.path_b)
    if not pa.is_file() or not pb.is_file():
        raise HTTPException(status_code=404, detail="One or both profile files do not exist.")
    try:
        da = json.loads(await asyncio.to_thread(pa.read_text, encoding="utf-8", errors="replace"))
        db = json.loads(await asyncio.to_thread(pb.read_text, encoding="utf-8", errors="replace"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse profile JSON: {exc}") from exc
    if not isinstance(da, dict) or not isinstance(db, dict):
        raise HTTPException(status_code=400, detail="Both profile JSON files must contain JSON objects.")

    all_keys = sorted(set(da.keys()) | set(db.keys()))
    diffs = []
    for k in all_keys:
        va, vb = da.get(k), db.get(k)
        if va != vb:
            diffs.append({"key": k, "val_a": va, "val_b": vb})
    return {
        "ok": True,
        "name_a": da.get("name") or pa.name,
        "name_b": db.get("name") or pb.name,
        "total_keys": len(all_keys),
        "diff_count": len(diffs),
        "diffs": diffs,
    }


class EditorSelection(BaseModel):
    key: str = Field(pattern=r"^[a-f0-9]{64}$")


class EditorPatch(EditorSelection):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    changes: dict[str, Any]


def _editor_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except (ValueError, OSError, TypeError) as exc:
        raise HTTPException(400, "Could not read or write this Bambu Studio preset.") from exc


@router.get("/profiles/editor")
def profile_catalog():
    return _editor_call(profile_editor.catalog)


@router.post("/profiles/editor/read")
def read_profile(payload: EditorSelection):
    return _editor_call(profile_editor.read, payload.key)


class EditorAuditRequest(EditorSelection):
    changes: dict[str, Any] = Field(default_factory=dict)
    target_nozzle: str | None = None


class EditorRecommendNozzleRequest(EditorSelection):
    nozzle_mm: str = Field(pattern=r"^0\.[2468]$")
    style: str = "balanced"
    material_override: str | None = None
    spool_flow_ratio: float | None = None
    spool_pa_k: float | None = None


class EditorSaveCopyRequest(EditorSelection):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    new_name: str = Field(..., min_length=1, max_length=140)
    changes: dict[str, Any] = Field(default_factory=dict)
    target_nozzle: str | None = None


class EditorRestoreRequest(EditorSelection):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    backup_name: str = Field(..., min_length=5, max_length=200)


@router.post("/profiles/editor/save")
def save_profile(payload: EditorPatch):
    return _editor_call(profile_editor.save, payload.key, payload.revision, payload.changes)


@router.post("/profiles/editor/audit")
def audit_profile_edits(payload: EditorAuditRequest):
    return _editor_call(profile_editor.audit_edits, payload.key, payload.changes, payload.target_nozzle)


@router.post("/profiles/editor/recommend-nozzle")
def recommend_nozzle_filament(payload: EditorRecommendNozzleRequest):
    return _editor_call(
        profile_editor.recommend_filament_for_nozzle,
        payload.key,
        payload.nozzle_mm,
        payload.style,
        material_override=payload.material_override,
        spool_flow_ratio=payload.spool_flow_ratio,
        spool_pa_k=payload.spool_pa_k,
    )


@router.post("/profiles/editor/save-copy")
def save_profile_copy(payload: EditorSaveCopyRequest):
    return _editor_call(
        profile_editor.save_copy,
        payload.key,
        payload.revision,
        payload.new_name,
        payload.changes,
        target_nozzle=payload.target_nozzle,
    )


@router.post("/profiles/editor/restore")
def restore_profile_backup(payload: EditorRestoreRequest):
    return _editor_call(profile_editor.restore_backup, payload.key, payload.revision, payload.backup_name)
