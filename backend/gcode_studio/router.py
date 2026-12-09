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
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..db import get_data_dir, get_db
from . import engine as eng
from . import i18n_en
from . import melodies as mel
from . import official_bambu_specs as official_specs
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


def _bambu_user_root() -> Path:
    bs_root = eng._get_bambu_studio_root()
    if bs_root is None:
        raise HTTPException(status_code=400, detail="Bambu Studio directory is not configured on this system.")
    return (bs_root / "user").resolve()


def _validate_user_profile_path(
    raw_path: str,
    allowed_kinds: tuple[str, ...] = ("machine", "filament", "process"),
) -> Path:
    if not raw_path or not str(raw_path).strip():
        raise HTTPException(status_code=400, detail="Profile path is required.")
    p = Path(raw_path).resolve()
    root = _bambu_user_root()
    try:
        rel = p.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Profile path must reside inside BambuStudio user directory.") from exc
    if p.suffix.lower() != ".json":
        raise HTTPException(status_code=400, detail="Only .json profile files are allowed.")
    # Enforce exact <user_root>/<uid|default>/<kind>/<file>.json layout
    if len(rel.parts) != 3 or rel.parts[1] not in allowed_kinds:
        raise HTTPException(
            status_code=403,
            detail=f"Profile path must reside inside an allowed profile folder ({', '.join(allowed_kinds)}).",
        )
    if rel.parts[0] != "default" and not rel.parts[0].isdigit():
        raise HTTPException(status_code=403, detail="Invalid BambuStudio user account folder.")
    return p


async def _resolve_library_file(library_model_id: int) -> tuple[Path, str]:
    conn = await get_db()
    try:
        cur = await conn.execute(
            "SELECT id, title, file_path, filename, file_ext FROM model_library WHERE id = ?",
            (int(library_model_id),),
        )
        row = await cur.fetchone()
    finally:
        await conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Library model not found.")
    p = Path(str(row["file_path"] or ""))
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Model file is missing on disk.")
    ext = p.suffix.lower()
    if ext not in (".3mf", ".gcode"):
        raise HTTPException(status_code=400, detail="Only .3mf and .gcode files are supported by G-code Studio.")
    return p, str(row["filename"] or p.name)


async def _save_upload_temp(upload: UploadFile, allowed_exts: tuple[str, ...]) -> tuple[Path, str]:
    orig_name = _safe_filename(upload.filename or "upload.3mf")
    ext = Path(orig_name).suffix.lower()
    if ext not in allowed_exts:
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(allowed_exts)}")
    data = await upload.read(_MAX_UPLOAD_BYTES + 1)
    if len(data) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 120 MB limit.")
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
    "Filamenty (Tuned)",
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

    process_out = [
        i18n_en.enrich_process_en(
            {
                "id": pid,
                "nozzle": str(spec.get("nozzle", "0.4")),
                "height": str(spec.get("height", "")),
                "bambu_name": str(spec.get("bambu_name", pid)),
                "parent_name": str(spec.get("parent_name", "")),
                "desc": str(spec.get("desc", "")),
                "watch_out": str(spec.get("watch_out", "")),
                "process_ov": spec.get("process_ov", {}),
                "official_compare": official_specs.build_process_official_comparison(pid, spec),
            }
        )
        for pid, spec in eng.PROCESS_PRESET_SPECS.items()
    ]

    filaments_out = []
    for fid, spec in eng.FILAMENT_PRESET_SPECS.items():
        pr = eng.PRESET_BY_ID.get(fid)
        filaments_out.append(
            i18n_en.enrich_preset_en(
                {
                    "id": fid,
                    "bambu_name": str(spec.get("bambu_name", fid)),
                    "parent_name": str(spec.get("parent_name", "")),
                    "name": pr.name if pr else fid,
                    "badge": pr.badge if pr else "",
                    "sub_group": pr.sub_group if pr else "",
                    "short_desc": pr.short_desc if pr else "",
                    "watch_out": pr.watch_out if pr else "",
                    "filament_ov": spec.get("filament_ov", {}),
                    "official_compare": official_specs.build_filament_official_comparison(
                        fid, spec, eng._NO_02_NOZZLE_FILAMENTS
                    ),
                }
            )
        )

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
        "official_bambu_source": official_specs.OFFICIAL_BAMBU_SOURCE,
        "categories": CATEGORIES_ORDER,
        "filament_subgroups": FILAMENT_SUBGROUPS,
        "presets": presets_out,
        "process_profiles": process_out,
        "filament_profiles": filaments_out,
        "melodies": melodies_out,
        "wizard_melody_options": wiz.WIZARD_MELODY_OPTIONS,
        "wizard_templates": {k: _serialize_wizard_config(v) for k, v in wiz.WIZARD_TEMPLATES.items()},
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
    library_model_id: int | None = Form(None),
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
    elif library_model_id:
        in_path, orig_name = await _resolve_library_file(library_model_id)
    else:
        raise HTTPException(status_code=400, detail="Provide either a file upload or a library_model_id.")

    ext = in_path.suffix.lower()
    stem = Path(orig_name).stem
    out_filename = _safe_filename(f"{stem}_modded{ext}", f"modded{ext}")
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


class InstallFilamentRequest(BaseModel):
    preset_id: str | None = None
    mode: str = "single"  # "single" | "safe" | "core" | "all"


@router.post("/install-filament")
async def install_filament_profiles(payload: InstallFilamentRequest) -> dict[str, Any]:
    if payload.mode not in ("single", "safe", "core", "all"):
        raise HTTPException(status_code=400, detail="Invalid mode: must be 'single', 'safe', 'core', or 'all'.")
    if payload.mode == "single" and (not payload.preset_id or payload.preset_id not in eng.FILAMENT_PRESET_SPECS):
        raise HTTPException(status_code=400, detail="Unknown tuned filament preset ID.")

    def _run() -> tuple[list[str], bool]:
        if payload.mode == "single":
            installed = [eng.install_single_filament_to_bambu(str(payload.preset_id))]
        elif payload.mode == "safe":
            installed = eng.install_all_tuned_filaments_to_bambu(True, False)
        elif payload.mode == "core":
            installed = eng.install_all_tuned_filaments_to_bambu(False, True)
        else:
            installed = eng.install_all_tuned_filaments_to_bambu(False, False)
        return installed, eng.is_bambu_studio_running()

    try:
        installed, running = await asyncio.to_thread(_run)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "installed_count": len(installed), "paths": installed, "bambu_running": running}


class InstallProcessRequest(BaseModel):
    preset_ids: list[str] | None = None
    nozzle: str | None = None  # "0.2" | "0.4" | "0.6" | "0.8" | None (all)
    mode: str | None = None  # optional: "all" | "safe"


@router.post("/install-process")
async def install_process_profiles(payload: InstallProcessRequest) -> dict[str, Any]:
    if payload.nozzle is not None and payload.nozzle not in ("0.2", "0.4", "0.6", "0.8"):
        raise HTTPException(status_code=400, detail=f"Invalid nozzle size: {payload.nozzle!r}")
    if payload.mode is not None and payload.mode not in ("all", "safe"):
        raise HTTPException(status_code=400, detail=f"Invalid install mode: {payload.mode!r}")
    if payload.preset_ids is not None:
        unknown = [pid for pid in payload.preset_ids if pid not in eng.PROCESS_PRESET_SPECS]
        if unknown:
            raise HTTPException(status_code=400, detail=f"Unknown process preset_id(s): {', '.join(unknown[:5])}")

    def _run() -> tuple[list[str], bool]:
        installed = eng.install_custom_process_profiles_to_bambu(
            payload.preset_ids,
            payload.nozzle,
            only_safe=(payload.mode == "safe"),
        )
        return installed, eng.is_bambu_studio_running()

    try:
        installed, running = await asyncio.to_thread(_run)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "installed_count": len(installed), "paths": installed, "bambu_running": running}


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
    if await _is_global_ams_auto_unload_disabled():
        cfg.ams_unload_end = False
    try:
        res = await asyncio.to_thread(wiz.build_wizard_gcodes, cfg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "config": _serialize_wizard_config(cfg), **res}


@router.post("/wizard/save")
async def wizard_save(payload: WizardPayload) -> dict[str, Any]:
    cfg = _dict_to_wizard_config(payload.config)
    if await _is_global_ams_auto_unload_disabled():
        cfg.ams_unload_end = False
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


class WizardLoadProfileRequest(BaseModel):
    json_path: str


@router.post("/wizard/load-profile")
async def wizard_load_profile(payload: WizardLoadProfileRequest) -> dict[str, Any]:
    p = _validate_user_profile_path(payload.json_path, allowed_kinds=("machine",))
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Printer profile not found.")
    try:
        cfg, notes = await asyncio.to_thread(wiz.load_wizard_config_from_profile, str(p))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "config": _serialize_wizard_config(cfg), "notes": notes}


@router.post("/wizard/test-cli")
async def wizard_test_cli(
    config_json: str = Form(...),
    override_gcodes_json: str = Form(""),
    library_model_id: int | None = Form(None),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    if eng._get_bambu_exe() is None:
        raise HTTPException(status_code=400, detail="Bambu Studio executable not found on this PC.")
    try:
        cfg = _dict_to_wizard_config(json.loads(config_json))
        if await _is_global_ams_auto_unload_disabled():
            cfg.ams_unload_end = False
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
    elif library_model_id:
        in_path, _ = await _resolve_library_file(library_model_id)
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
    library_model_id: int | None = Form(None),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    import math
    if not math.isfinite(price_per_kg_pln) or price_per_kg_pln < 0 or price_per_kg_pln > 100000:
        raise HTTPException(status_code=400, detail="Invalid price_per_kg_pln: must be a finite number >= 0.")
    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
        cleanup_in = in_path
    elif library_model_id:
        in_path, orig_name = await _resolve_library_file(library_model_id)
    else:
        raise HTTPException(status_code=400, detail="Provide a .3mf/.gcode upload or a library_model_id.")

    try:
        info = await asyncio.to_thread(eng.analyze_file, str(in_path), float(price_per_kg_pln))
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
    library_model_id: int | None = Form(None),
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
    elif library_model_id:
        in_path, orig_name = await _resolve_library_file(library_model_id)
    else:
        raise HTTPException(status_code=400, detail="Provide a .3mf/.gcode upload or library_model_id.")

    out_ext = in_path.suffix.lower()
    out_name = _safe_filename(f"{Path(orig_name).stem}_temptower_{start_temp}-{end_temp}C{out_ext}", f"temptower{out_ext}")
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
    library_model_id: int | None = Form(None),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    from urllib.parse import quote
    from .calibration_towers import inject_calibration_tower

    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
        cleanup_in = in_path
    elif library_model_id:
        in_path, orig_name = await _resolve_library_file(library_model_id)
    else:
        raise HTTPException(status_code=400, detail="Provide a .3mf/.gcode upload or library_model_id.")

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

    out_ext = in_path.suffix.lower()
    out_name = _safe_filename(f"{Path(orig_name).stem}_{meta['mode']}_tower{out_ext}", f"cal_tower{out_ext}")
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
    library_model_id: int | None = Form(None),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    from .gcode_inspector import inspect_gcode_layers

    cleanup_in: Path | None = None
    if file is not None and file.filename:
        in_path, orig_name = await _save_upload_temp(file, (".3mf", ".gcode"))
        cleanup_in = in_path
    elif library_model_id:
        in_path, orig_name = await _resolve_library_file(library_model_id)
    else:
        raise HTTPException(status_code=400, detail="Provide a .gcode or sliced .gcode.3mf upload.")

    try:
        raw_bytes = await asyncio.to_thread(_read_file_capped, in_path)
        return await asyncio.to_thread(inspect_gcode_layers, raw_bytes, orig_name, printer_profile)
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
    library_model_id: int | None = Form(None),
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
    elif library_model_id:
        in_path, orig_name = await _resolve_library_file(library_model_id)
    else:
        raise HTTPException(status_code=400, detail="Provide a .3mf/.gcode upload or library_model_id.")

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

    out_ext = in_path.suffix.lower()
    out_name = _safe_filename(f"{Path(orig_name).stem}_events{out_ext}", f"events{out_ext}")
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
