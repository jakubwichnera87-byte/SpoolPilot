"""3D Geometry Engine, Isometric Thumbnail Renderer, Smart A1 Mini .3MF Packager & Downloads Watcher!

Capabilities:
1. Parses Binary STL, ASCII STL, Wavefront OBJ, and 3MF XML meshes in pure Python:
   - Exact X × Y × Z mm dimensions, signed volume (cm³), surface area (cm²), triangle count
   - Automatic Bambu Lab A1 Mini (180 × 180 × 180 mm) build-volume fit check (OK / Rotate 45° / Scale %)
   - Physics-based filament weight (g) & print duration (s) estimation BEFORE slicing!
2. Renders shaded isometric 3D preview thumbnails (.png) for raw .stl / .obj models & serves decimated
   WebGL/Canvas interactive 3D mesh JSON (`extract_preview_triangles`)!
3. Smart A1 Mini `.3MF` Multi-Model Studio Builder (`build_smart_studio_3mf`):
   - Packs 1 or N models (.stl / .obj / .3mf) onto a centered 180×180 mm A1 Mini plate
   - Pre-injects the user's real AMS Lite spools (material, #RRGGBB color, PLN/kg cost, calibrated Flow Ratio)
     into `Metadata/project_settings.config` so Bambu Studio opens ready to slice!
4. Automatic `.ZIP` 3D Model Unpacker & Windows `Downloads` Folder Auto-Catcher
   (catches downloads from Thingiverse, Cults3D, MyMiniFactory, Thangs, GrabCAD, Patreon, Discord!).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import shutil
import struct
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from .db import ensure_dirs, get_data_dir
from .threemf import parse_3mf_file

logger = logging.getLogger(__name__)

SUPPORTED_3D_EXTS = {".3mf", ".stl", ".step", ".stp", ".obj"}
MATERIAL_DENSITY_G_CM3 = {
    "PLA": 1.24,
    "PETG": 1.27,
    "TPU": 1.21,
    "ABS": 1.04,
    "ASA": 1.07,
    "PA": 1.14,
}


@dataclass
class MeshStats:
    dim_x_mm: float = 0.0
    dim_y_mm: float = 0.0
    dim_z_mm: float = 0.0
    volume_cm3: float = 0.0
    area_cm2: float = 0.0
    triangles: int = 0
    fits_a1_mini: str = "unknown"
    estimated_grams: float = 0.0
    estimated_seconds: int = 0
    is_sliced_3mf: bool = False


def evaluate_a1_mini_fit(
    dx: float,
    dy: float,
    dz: float,
    bed_x: float = 180.0,
    bed_y: float = 180.0,
    bed_z: float = 180.0,
) -> str:
    if dx <= 0.01 and dy <= 0.01 and dz <= 0.01:
        return "unknown"
    bx = max(10.0, float(bed_x or 180.0))
    by = max(10.0, float(bed_y or 180.0))
    bz = max(10.0, float(bed_z or 180.0))
    if dz <= bz and ((dx <= bx and dy <= by) or (dx <= by and dy <= bx)):
        return "ok"
    # Check 45-degree rotation on bed: bounding square side of rotated rect is (dx + dy) / sqrt(2)
    min_xy = min(bx, by)
    if dz <= bz and ((dx + dy) / math.sqrt(2.0)) <= (min_xy - 2.0) and min(dx, dy) <= (min_xy * 0.695):
        return "rotate45"
    scale_std = min(bx / max(dx, 0.1), by / max(dy, 0.1), bz / max(dz, 0.1))
    scale_rot90 = min(bx / max(dy, 0.1), by / max(dx, 0.1), bz / max(dz, 0.1))
    scale = max(scale_std, scale_rot90)
    pct = max(1, int(math.floor(scale * 100.0)))
    return f"scale:{pct}"


evaluate_bed_fit = evaluate_a1_mini_fit


def estimate_print_from_volume(volume_cm3: float, area_cm2: float, material: str = "PLA") -> tuple[float, int]:
    if not math.isfinite(volume_cm3) or volume_cm3 <= 0.001:
        return 0.0, 0
    safe_area = area_cm2 if (math.isfinite(area_cm2) and area_cm2 > 0.0) else 0.0
    dens = MATERIAL_DENSITY_G_CM3.get(material.upper().strip().partition(" ")[0], 1.24)
    # Typical FDM shell (~0.85 mm average wall/top/bottom) + 16% sparse infill + ~6% purge/skirt
    shell_cm3 = min(volume_cm3, max(0.0, safe_area * 0.085))
    interior_cm3 = max(0.0, volume_cm3 - shell_cm3) * 0.16
    extruded_cm3 = (shell_cm3 + interior_cm3) * 1.06
    if not math.isfinite(extruded_cm3) or extruded_cm3 > 1e9:
        return 0.0, 0
    grams = round(max(0.5, extruded_cm3 * dens), 1)
    # Effective A1 Mini volumetric throughput including start bed-leveling (~390s) + travels (~9.5 mm3/s)
    seconds = int(390 + (extruded_cm3 * 1000.0) / 9.5)
    return grams, seconds


def _read_stl_triangles(path: Path) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    data = path.read_bytes()
    if len(data) < 84:
        return []
    n_tri = struct.unpack_from("<I", data, 80)[0]
    expected_len = 84 + n_tri * 50

    # Binary STL check (allow minor trailing bytes)
    if 0 < n_tri <= 2_500_000 and expected_len <= len(data) <= expected_len + 512:
        tris = []
        offset = 84
        unpack = struct.Struct("<12fH").unpack_from
        for _ in range(n_tri):
            vals = unpack(data, offset)
            offset += 50
            if all(math.isfinite(vals[j]) for j in range(3, 12)):
                tris.append(((vals[3], vals[4], vals[5]), (vals[6], vals[7], vals[8]), (vals[9], vals[10], vals[11])))
        return tris

    # Fallback: ASCII STL (parse per facet outer-loop so one malformed vertex never shifts subsequent triangles)
    text = data.decode("utf-8", errors="ignore")
    num_pat = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
    vert_re = re.compile(rf"vertex\s+({num_pat})\s+({num_pat})\s+({num_pat})", re.IGNORECASE)
    loop_re = re.compile(r"outer\s+loop(.*?)endloop", re.IGNORECASE | re.DOTALL)
    ascii_tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    found_loops = False
    for lm in loop_re.finditer(text):
        found_loops = True
        f_verts: list[tuple[float, float, float]] = []
        for vm in vert_re.finditer(lm.group(1)):
            try:
                vx, vy, vz = float(vm.group(1)), float(vm.group(2)), float(vm.group(3))
                if math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz):
                    f_verts.append((vx, vy, vz))
            except ValueError:
                continue
        if len(f_verts) == 3:
            ascii_tris.append((f_verts[0], f_verts[1], f_verts[2]))
    if found_loops:
        return ascii_tris
    # Fallback for stripped ASCII STL without outer loop/endloop wrappers
    verts: list[tuple[float, float, float]] = []
    for vm in vert_re.finditer(text):
        try:
            vx, vy, vz = float(vm.group(1)), float(vm.group(2)), float(vm.group(3))
            if math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz):
                verts.append((vx, vy, vz))
        except ValueError:
            continue
    return [(verts[i], verts[i + 1], verts[i + 2]) for i in range(0, len(verts) - 2, 3)]


def _read_obj_triangles(path: Path) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    verts: list[tuple[float, float, float] | None] = []
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            parts = s.split()
            tag = parts[0]
            if tag == "v":
                if len(parts) >= 4:
                    try:
                        vx, vy, vz = float(parts[1]), float(parts[2]), float(parts[3])
                        if math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz):
                            verts.append((vx, vy, vz))
                        else:
                            verts.append(None)
                    except ValueError:
                        verts.append(None)
                else:
                    verts.append(None)
            elif tag == "f":
                idxs = []
                for p in parts[1:]:
                    tok = p.split("/")[0].strip()
                    if not tok:
                        continue
                    try:
                        vi = int(tok)
                    except ValueError:
                        continue
                    idxs.append(vi - 1 if vi > 0 else len(verts) + vi)
                for k in range(1, len(idxs) - 1):
                    i0, i1, i2 = idxs[0], idxs[k], idxs[k + 1]
                    if 0 <= i0 < len(verts) and 0 <= i1 < len(verts) and 0 <= i2 < len(verts):
                        v0, v1, v2 = verts[i0], verts[i1], verts[i2]
                        if v0 is not None and v1 is not None and v2 is not None:
                            tris.append((v0, v1, v2))
    return tris


def _read_zip_member_capped(zf: zipfile.ZipFile, name: str, max_bytes: int) -> bytes | None:
    """Stream-reads a zip member up to `max_bytes` regardless of central-directory header size."""
    try:
        chunks: list[bytes] = []
        total = 0
        with zf.open(name) as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    return None
                chunks.append(chunk)
        return b"".join(chunks)
    except Exception:
        return None


_3MF_UNIT_MM: dict[str, float] = {
    "micron": 0.001,
    "millimeter": 1.0,
    "centimeter": 10.0,
    "inch": 25.4,
    "foot": 304.8,
    "meter": 1000.0,
}

_IDENTITY_3MF_MAT: tuple[float, ...] = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)


def _parse_3mf_transform(raw: str | None) -> tuple[float, ...]:
    if not raw:
        return _IDENTITY_3MF_MAT
    parts = raw.strip().split()
    if len(parts) != 12:
        return _IDENTITY_3MF_MAT
    try:
        vals = tuple(float(x) for x in parts)
    except ValueError:
        return _IDENTITY_3MF_MAT
    return vals if all(math.isfinite(v) for v in vals) else _IDENTITY_3MF_MAT


def _mul_3mf_mat(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, ...]:
    """Row-vector affine matrix composition (v * a) * b per 3MF Core Spec."""
    return (
        a[0] * b[0] + a[1] * b[3] + a[2] * b[6],
        a[0] * b[1] + a[1] * b[4] + a[2] * b[7],
        a[0] * b[2] + a[1] * b[5] + a[2] * b[8],
        a[3] * b[0] + a[4] * b[3] + a[5] * b[6],
        a[3] * b[1] + a[4] * b[4] + a[5] * b[7],
        a[3] * b[2] + a[4] * b[5] + a[5] * b[8],
        a[6] * b[0] + a[7] * b[3] + a[8] * b[6],
        a[6] * b[1] + a[7] * b[4] + a[8] * b[7],
        a[6] * b[2] + a[7] * b[5] + a[8] * b[8],
        a[9] * b[0] + a[10] * b[3] + a[11] * b[6] + b[9],
        a[9] * b[1] + a[10] * b[4] + a[11] * b[7] + b[10],
        a[9] * b[2] + a[10] * b[5] + a[11] * b[8] + b[11],
    )


def _apply_3mf_mat(p: tuple[float, float, float], m: tuple[float, ...], scale: float) -> tuple[float, float, float] | None:
    x = (p[0] * m[0] + p[1] * m[3] + p[2] * m[6] + m[9]) * scale
    y = (p[0] * m[1] + p[1] * m[4] + p[2] * m[7] + m[10]) * scale
    z = (p[0] * m[2] + p[1] * m[5] + p[2] * m[8] + m[11]) * scale
    if math.isfinite(x) and math.isfinite(y) and math.isfinite(z):
        return (x, y, z)
    return None


def _read_3mf_triangles(path: Path) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            model_files = [n for n in zf.namelist() if n.lower().endswith(".model")]
            cum_bytes = 0
            max_cum_bytes = 128 * 1024 * 1024

            def _norm_model_path(p_str: str) -> str:
                return p_str.strip().lstrip("/").replace("\\", "/").lower()

            parsed_models: dict[str, tuple[float, dict[str, list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]], dict[str, list[tuple[str | None, str, tuple[float, ...]]]], list[tuple[str, tuple[float, ...]]]]] = {}
            ordered_keys: list[str] = []

            for mf in model_files[:128]:
                budget = min(64 * 1024 * 1024, max_cum_bytes - cum_bytes)
                if budget <= 0:
                    break
                xml_bytes = _read_zip_member_capped(zf, mf, budget)
                if not xml_bytes:
                    continue
                cum_bytes += len(xml_bytes)
                try:
                    root = ET.fromstring(xml_bytes)
                except Exception:
                    continue
                unit_name = str(root.attrib.get("unit") or "millimeter").strip().lower()
                unit_scale = _3MF_UNIT_MM.get(unit_name, 1.0)
                obj_meshes: dict[str, list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]] = {}
                obj_comps: dict[str, list[tuple[str | None, str, tuple[float, ...]]]] = {}
                build_items: list[tuple[str, tuple[float, ...]]] = []

                for elem in root.iter():
                    if elem.tag.endswith("object"):
                        oid = str(elem.attrib.get("id") or "")
                        for child in elem:
                            if child.tag.endswith("mesh"):
                                v_list: list[tuple[float, float, float] | None] = []
                                m_tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
                                for mchild in child:
                                    if mchild.tag.endswith("vertices"):
                                        for v in mchild:
                                            if v.tag.endswith("vertex"):
                                                try:
                                                    vx = float(v.attrib.get("x", 0))
                                                    vy = float(v.attrib.get("y", 0))
                                                    vz = float(v.attrib.get("z", 0))
                                                    if math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz):
                                                        v_list.append((vx, vy, vz))
                                                    else:
                                                        v_list.append(None)
                                                except (TypeError, ValueError):
                                                    v_list.append(None)
                                    elif mchild.tag.endswith("triangles") and v_list:
                                        n_v = len(v_list)
                                        for t in mchild:
                                            if t.tag.endswith("triangle"):
                                                try:
                                                    i1 = int(t.attrib.get("v1", 0))
                                                    i2 = int(t.attrib.get("v2", 0))
                                                    i3 = int(t.attrib.get("v3", 0))
                                                except (TypeError, ValueError):
                                                    continue
                                                if 0 <= i1 < n_v and 0 <= i2 < n_v and 0 <= i3 < n_v:
                                                    p1, p2, p3 = v_list[i1], v_list[i2], v_list[i3]
                                                    if p1 is not None and p2 is not None and p3 is not None:
                                                        m_tris.append((p1, p2, p3))
                                if m_tris:
                                    obj_meshes.setdefault(oid, []).extend(m_tris)
                            elif child.tag.endswith("components"):
                                for comp in child:
                                    if comp.tag.endswith("component"):
                                        cid = str(comp.attrib.get("objectid") or "")
                                        cpath = None
                                        for ak, av in comp.attrib.items():
                                            if ak == "path" or ak.endswith("}path"):
                                                cpath = _norm_model_path(av)
                                                break
                                        cmat = _parse_3mf_transform(comp.attrib.get("transform"))
                                        if cid:
                                            obj_comps.setdefault(oid, []).append((cpath, cid, cmat))
                    elif elem.tag.endswith("build"):
                        for item in elem:
                            if item.tag.endswith("item"):
                                iid = str(item.attrib.get("objectid") or "")
                                imat = _parse_3mf_transform(item.attrib.get("transform"))
                                if iid:
                                    build_items.append((iid, imat))

                mkey = _norm_model_path(mf)
                parsed_models[mkey] = (unit_scale, obj_meshes, obj_comps, build_items)
                ordered_keys.append(mkey)

            def _emit_object(mkey: str, oid: str, mat: tuple[float, ...], scale: float, depth: int = 0) -> None:
                if depth > 12 or mkey not in parsed_models:
                    return
                _, meshes_map, comps_map, _ = parsed_models[mkey]
                for p1, p2, p3 in meshes_map.get(oid, ()):
                    q1 = _apply_3mf_mat(p1, mat, scale)
                    q2 = _apply_3mf_mat(p2, mat, scale)
                    q3 = _apply_3mf_mat(p3, mat, scale)
                    if q1 is not None and q2 is not None and q3 is not None:
                        tris.append((q1, q2, q3))
                for cpath, cid, cmat in comps_map.get(oid, ()):
                    target_mkey = cpath if (cpath and cpath in parsed_models) else mkey
                    _emit_object(target_mkey, cid, _mul_3mf_mat(cmat, mat), scale, depth + 1)

            used_build = False
            for mkey in ordered_keys:
                unit_scale, _, _, build_items = parsed_models[mkey]
                if build_items:
                    used_build = True
                    for iid, imat in build_items:
                        _emit_object(mkey, iid, imat, unit_scale, 0)

            if not used_build or not tris:
                for mkey in ordered_keys:
                    unit_scale, meshes_map, _, _ = parsed_models[mkey]
                    for m_tris in meshes_map.values():
                        if unit_scale == 1.0:
                            tris.extend(m_tris)
                        else:
                            for p1, p2, p3 in m_tris:
                                q1 = _apply_3mf_mat(p1, _IDENTITY_3MF_MAT, unit_scale)
                                q2 = _apply_3mf_mat(p2, _IDENTITY_3MF_MAT, unit_scale)
                                q3 = _apply_3mf_mat(p3, _IDENTITY_3MF_MAT, unit_scale)
                                if q1 is not None and q2 is not None and q3 is not None:
                                    tris.append((q1, q2, q3))
    except Exception as exc:
        logger.debug("3MF mesh parse fallback for %s: %s", path.name, exc)
    return tris


def load_mesh_triangles(path: Path) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    ext = path.suffix.lower()
    if ext == ".stl":
        return _read_stl_triangles(path)
    if ext == ".obj":
        return _read_obj_triangles(path)
    if ext == ".3mf":
        return _read_3mf_triangles(path)
    return []


def compute_mesh_stats(
    path: Path,
    material: str = "PLA",
    bed_x: float = 180.0,
    bed_y: float = 180.0,
    bed_z: float = 180.0,
) -> MeshStats:
    ext = path.suffix.lower()
    sliced_grams = 0.0
    sliced_sec = 0
    is_sliced = False

    if ext == ".3mf":
        try:
            p3 = parse_3mf_file(path)
            if p3.total_grams > 0:
                sliced_grams = round(p3.total_grams, 1)
                sliced_sec = int(p3.estimated_time_sec or 0)
                is_sliced = True
        except Exception:
            pass

    tris = load_mesh_triangles(path)
    if not tris:
        return MeshStats(
            estimated_grams=sliced_grams,
            estimated_seconds=sliced_sec,
            is_sliced_3mf=is_sliced,
        )

    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    vol6 = 0.0
    area2 = 0.0

    for (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) in tris:
        if x0 < min_x: min_x = x0
        if x1 < min_x: min_x = x1
        if x2 < min_x: min_x = x2
        if x0 > max_x: max_x = x0
        if x1 > max_x: max_x = x1
        if x2 > max_x: max_x = x2

        if y0 < min_y: min_y = y0
        if y1 < min_y: min_y = y1
        if y2 < min_y: min_y = y2
        if y0 > max_y: max_y = y0
        if y1 > max_y: max_y = y1
        if y2 > max_y: max_y = y2

        if z0 < min_z: min_z = z0
        if z1 < min_z: min_z = z1
        if z2 < min_z: min_z = z2
        if z0 > max_z: max_z = z0
        if z1 > max_z: max_z = z1
        if z2 > max_z: max_z = z2

        # Signed tetrahedron volume * 6
        vol6 += x0 * (y1 * z2 - y2 * z1) - x1 * (y0 * z2 - y2 * z0) + x2 * (y0 * z1 - y1 * z0)

        # Cross product magnitude for area * 2
        ux, uy, uz = x1 - x0, y1 - y0, z1 - z0
        vx, vy, vz = x2 - x0, y2 - y0, z2 - z0
        cx = uy * vz - uz * vy
        cy = uz * vx - ux * vz
        cz = ux * vy - uy * vx
        area2 += math.sqrt(cx * cx + cy * cy + cz * cz)

    dx_raw = max_x - min_x
    dy_raw = max_y - min_y
    dz_raw = max_z - min_z
    dx = round(max(0.0, dx_raw), 1) if math.isfinite(dx_raw) else 0.0
    dy = round(max(0.0, dy_raw), 1) if math.isfinite(dy_raw) else 0.0
    dz = round(max(0.0, dz_raw), 1) if math.isfinite(dz_raw) else 0.0
    vol_cm3 = round(abs(vol6) / 6000.0, 2) if math.isfinite(vol6) else 0.0
    area_cm2 = round(area2 / 200.0, 2) if math.isfinite(area2) else 0.0

    est_g, est_s = estimate_print_from_volume(vol_cm3, area_cm2, material)
    if is_sliced and sliced_grams > 0:
        est_g = sliced_grams
        if sliced_sec > 0:
            est_s = sliced_sec

    return MeshStats(
        dim_x_mm=dx,
        dim_y_mm=dy,
        dim_z_mm=dz,
        volume_cm3=vol_cm3,
        area_cm2=area_cm2,
        triangles=len(tris),
        fits_a1_mini=evaluate_a1_mini_fit(dx, dy, dz, bed_x=bed_x, bed_y=bed_y, bed_z=bed_z),
        estimated_grams=est_g,
        estimated_seconds=est_s,
        is_sliced_3mf=is_sliced,
    )


def render_isometric_mesh_thumbnail(path: Path, out_png: Path, accent_rgb: tuple[int, int, int] = (0, 196, 84)) -> bool:
    """Renders a clean shaded isometric 3D preview PNG for .stl / .obj / unsliced .3mf models!"""
    tris = load_mesh_triangles(path)
    if not tris:
        return False

    # Decimate to <= 2600 triangles for fast software Z-sort rendering
    step = max(1, len(tris) // 2600)
    sampled = tris[::step]

    xs = [v[0] for t in sampled for v in t]
    ys = [v[1] for t in sampled for v in t]
    zs = [v[2] for t in sampled for v in t]
    cx = (min(xs) + max(xs)) * 0.5
    cy = (min(ys) + max(ys)) * 0.5
    cz = (min(zs) + max(zs)) * 0.5
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs), 1.0)
    if not (math.isfinite(cx) and math.isfinite(cy) and math.isfinite(cz) and math.isfinite(span) and span > 0.0):
        return False

    size = 320
    img = Image.new("RGB", (size, size), (15, 22, 32))
    draw = ImageDraw.Draw(img)

    # Isometric projection angles
    ca, sa = math.cos(math.radians(38)), math.sin(math.radians(38))
    cb, sb = math.cos(math.radians(28)), math.sin(math.radians(28))
    scale = (size * 0.66) / span

    def proj(x: float, y: float, z: float) -> tuple[float, float, float]:
        rx = (x - cx) * ca - (y - cy) * sa
        ry = (x - cx) * sa + (y - cy) * ca
        rz = z - cz
        px = size * 0.5 + rx * scale
        py = size * 0.54 - (rz * cb - ry * sb * 0.55) * scale
        depth = ry * cb + rz * sb
        return px, py, depth

    # Subtle build-plate diamond underneath
    half_s = span * 0.58
    min_z_rel = min(zs) - cz
    plate_pts = [
        proj(cx - half_s, cy - half_s, cz + min_z_rel)[:2],
        proj(cx + half_s, cy - half_s, cz + min_z_rel)[:2],
        proj(cx + half_s, cy + half_s, cz + min_z_rel)[:2],
        proj(cx - half_s, cy + half_s, cz + min_z_rel)[:2],
    ]
    draw.polygon(plate_pts, fill=(24, 34, 48), outline=(48, 72, 98))

    faces = []
    lx, ly, lz = -0.45, -0.55, 0.70  # Directional key light
    for v0, v1, v2 in sampled:
        p0 = proj(*v0)
        p1 = proj(*v1)
        p2 = proj(*v2)
        ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
        if not math.isfinite(nlen) or nlen <= 0.0:
            dot = 0.5
        else:
            raw_dot = abs((nx * lx + ny * ly + nz * lz) / nlen)
            dot = raw_dot if math.isfinite(raw_dot) else 0.5
        shade = max(0.0, min(1.0, 0.34 + 0.66 * dot))
        col = (
            min(255, max(0, int(accent_rgb[0] * shade + 18))),
            min(255, max(0, int(accent_rgb[1] * shade + 22))),
            min(255, max(0, int(accent_rgb[2] * shade + 26))),
        )
        avg_depth = (p0[2] + p1[2] + p2[2]) / 3.0
        if not (math.isfinite(avg_depth) and all(math.isfinite(c) for pt in (p0, p1, p2) for c in pt[:2])):
            continue
        faces.append((avg_depth, [(p0[0], p0[1]), (p1[0], p1[1]), (p2[0], p2[1])], col))

    faces.sort(key=lambda x: x[0], reverse=True)
    for _, poly, col in faces:
        draw.polygon(poly, fill=col)

    ensure_dirs()
    img.save(out_png, format="PNG")
    return True


def extract_preview_triangles_json(path: Path, max_tris: int = 4000) -> dict[str, Any]:
    """Returns decimated, centered mesh triangles for the interactive 360° 3D viewer in the UI."""
    tris = load_mesh_triangles(path)
    if not tris:
        return {"ok": False, "triangles": [], "dims": [0, 0, 0]}

    step = max(1, len(tris) // max_tris)
    sampled = tris[::step]
    xs = [v[0] for t in sampled for v in t]
    ys = [v[1] for t in sampled for v in t]
    zs = [v[2] for t in sampled for v in t]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5

    # Flatten as compact rounded array [[x0,y0,z0, x1,y1,z1, x2,y2,z2], ...] sitting on z=0 bed!
    compact = [
        [
            round(v0[0] - cx, 2), round(v0[1] - cy, 2), round(v0[2] - min_z, 2),
            round(v1[0] - cx, 2), round(v1[1] - cy, 2), round(v1[2] - min_z, 2),
            round(v2[0] - cx, 2), round(v2[1] - cy, 2), round(v2[2] - min_z, 2),
        ]
        for v0, v1, v2 in sampled
    ]
    return {
        "ok": True,
        "dims": [round(max_x - min_x, 1), round(max_y - min_y, 1), round(max_z - min_z, 1)],
        "total_triangles": len(tris),
        "shown_triangles": len(compact),
        "triangles": compact,
    }


def build_smart_studio_3mf(
    source_paths: list[Path],
    active_spools: list[dict[str, Any]],
    output_name: str = "BambuSpool_Plate_A1Mini.3mf",
    printer_spec: dict[str, Any] | None = None,
) -> Path | None:
    """Packs 1 or multiple .stl / .obj / .3mf meshes onto a centered Bambu Lab .3mf build plate
    WITH the user's real AMS spools (material, #RRGGBB color, PLN/kg cost) pre-injected!
    """
    ensure_dirs()
    meshes: list[tuple[str, list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]]] = []
    for sp in source_paths:
        if not sp.is_file():
            continue
        t = load_mesh_triangles(sp)
        if t:
            meshes.append((sp.stem, t))

    if not meshes:
        return None

    bed_x = float((printer_spec or {}).get("bed_x") or 180.0)
    bed_y = float((printer_spec or {}).get("bed_y") or 180.0)
    center_x = round(bed_x * 0.5, 1)
    center_y = round(bed_y * 0.5, 1)

    # Arrange N objects neatly around center of build plate
    n_objs = len(meshes)
    cols = max(1, math.ceil(math.sqrt(n_objs)))
    rows = max(1, math.ceil(n_objs / cols))
    usable_span = max(80.0, min(bed_x, bed_y) - 40.0)
    spacing = min(72.0, usable_span / max(cols, rows))

    obj_xml_parts: list[str] = []
    build_xml_parts: list[str] = []
    model_settings_objs: list[str] = []

    for idx, (name, tris) in enumerate(meshes, start=1):
        xs = [v[0] for t in tris for v in t]
        ys = [v[1] for t in tris for v in t]
        zs = [v[2] for t in tris for v in t]
        cx = (min(xs) + max(xs)) * 0.5
        cy = (min(ys) + max(ys)) * 0.5
        min_z = min(zs)

        vert_map: dict[tuple[float, float, float], int] = {}
        verts_xml: list[str] = []
        tris_xml: list[str] = []

        for v0, v1, v2 in tris:
            v_indices = []
            for vx, vy, vz in (v0, v1, v2):
                key = (round(vx - cx, 4), round(vy - cy, 4), round(vz - min_z, 4))
                vi = vert_map.get(key)
                if vi is None:
                    vi = len(verts_xml)
                    vert_map[key] = vi
                    verts_xml.append(f'<vertex x="{key[0]}" y="{key[1]}" z="{key[2]}"/>')
                v_indices.append(vi)
            if len({v_indices[0], v_indices[1], v_indices[2]}) == 3:
                tris_xml.append(f'<triangle v1="{v_indices[0]}" v2="{v_indices[1]}" v3="{v_indices[2]}"/>')

        safe_name = re.sub(r'[&<>"\']', "", name)[:60] or f"Model_{idx}"
        obj_xml_parts.append(
            f'<object id="{idx}" name="{safe_name}" type="model"><mesh>'
            f'<vertices>{"".join(verts_xml)}</vertices>'
            f'<triangles>{"".join(tris_xml)}</triangles>'
            f'</mesh></object>'
        )

        col_i = (idx - 1) % cols
        row_i = (idx - 1) // cols
        tx = round(center_x + (col_i - (cols - 1) * 0.5) * spacing, 2)
        ty = round(center_y + (row_i - (rows - 1) * 0.5) * spacing, 2)
        build_xml_parts.append(f'<item objectid="{idx}" transform="1 0 0 0 1 0 0 0 1 {tx} {ty} 0" printable="1"/>')
        model_settings_objs.append(
            f'  <object id="{idx}">\n'
            f'    <metadata key="name" value="{safe_name}"/>\n'
            f'    <metadata key="extruder" value="1"/>\n'
            f'    <part id="{idx}" subtype="normal_part">\n'
            f'      <metadata key="name" value="{safe_name}"/>\n'
            f'      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
            f'    </part>\n'
            f'  </object>'
        )

    # Standard Generic 3MF header (without BambuStudio:3mfVersion production indirection) + Metadata/model_settings.config
    # Guarantees 100% visible mesh import in Bambu Studio 1.x, Bambu Studio 2.07+, OrcaSlicer & PrusaSlicer!
    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        '<metadata name="Application">BambuSpool-3MF</metadata>'
        f'<resources>{"".join(obj_xml_parts)}</resources>'
        f'<build>{"".join(build_xml_parts)}</build>'
        '</model>'
    )
    model_settings_xml = '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + "\n".join(model_settings_objs) + "\n</config>\n"

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
        '<Default Extension="config" ContentType="text/xml"/>'
        '</Types>'
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        '</Relationships>'
    )

    # Pre-populate user's real AMS spools (A1..D4) into Bambu Studio project settings!
    chosen = active_spools[:16] if active_spools else []
    if not chosen:
        chosen = [{"material": "PLA", "hex": "#00AE42", "effective_cost_per_kg": 60.0}]

    slicer_sfx = str((printer_spec or {}).get("slicer_suffix") or "@BBL A1M")
    studio_machine = str((printer_spec or {}).get("studio_machine") or "Bambu Lab A1 mini")
    studio_preset = str((printer_spec or {}).get("studio_preset") or "Bambu Lab A1 mini 0.4 nozzle")

    fil_types = []
    fil_cols = []
    fil_costs = []
    fil_settings = []
    fil_flows = []
    fil_pas = []
    fil_pa_en = []
    any_custom_flow = False
    any_custom_pa = False
    default_flows_by_mat = {
        "PLA": 0.98,
        "PETG": 0.95,
        "TPU": 1.00,
        "ABS": 0.95,
        "ASA": 0.95,
        "PC": 0.96,
        "PA": 0.98,
    }
    for sp in chosen:
        mat = (sp.get("material") or "PLA").upper().strip().partition(" ")[0]
        preset = {
            "PLA": f"Bambu PLA Basic {slicer_sfx}",
            "PETG": f"Bambu PETG HF {slicer_sfx}",
            "TPU": f"Bambu TPU 95A {slicer_sfx}",
            "ABS": f"Bambu ABS {slicer_sfx}",
            "ASA": f"Bambu ASA {slicer_sfx}",
        }.get(mat, f"Generic PLA {slicer_sfx}")
        fil_types.append(mat)
        fil_cols.append(sp.get("hex") or "#00AE42")
        raw_cost = sp.get("effective_cost_per_kg")
        if raw_cost is None:
            raw_cost = sp.get("cost_per_kg")
        try:
            cv = float(raw_cost) if raw_cost is not None else 60.0
            if not math.isfinite(cv):
                cv = 60.0
        except (TypeError, ValueError):
            cv = 60.0
        fil_costs.append(str(round(max(0.0, cv), 2)))
        fil_settings.append(preset)

        mat_def_flow = 0.94 if mat == "PETG" else default_flows_by_mat.get(mat, 0.98)
        raw_fr = sp.get("flow_ratio")
        slot_fr = mat_def_flow
        if raw_fr is not None:
            try:
                fv = float(raw_fr)
                if math.isfinite(fv) and 0.50 <= fv <= 1.50:
                    slot_fr = fv
                    any_custom_flow = True
            except (ValueError, TypeError):
                pass
        fil_flows.append(f"{slot_fr:.3f}")

        raw_pa = sp.get("pa_k")
        slot_pa = 0.02
        pa_enabled = "0"
        if raw_pa is not None:
            try:
                kv = float(raw_pa)
                if math.isfinite(kv) and 0.0 <= kv <= 2.0:
                    slot_pa = kv
                    pa_enabled = "1"
                    any_custom_pa = True
            except (ValueError, TypeError):
                pass
        fil_pas.append(f"{slot_pa:.4f}")
        fil_pa_en.append(pa_enabled)

    proj_cfg: dict[str, Any] = {
        "printer_model": studio_machine,
        "printer_settings_id": studio_preset,
        "print_settings_id": f"0.20mm Standard {slicer_sfx}",
        "curr_bed_type": "Textured PEI Plate",
        "filament_type": fil_types,
        "filament_colour": fil_cols,
        "filament_cost": fil_costs,
        "filament_settings_id": fil_settings,
    }
    if any_custom_flow:
        proj_cfg["filament_flow_ratio"] = fil_flows
    if any_custom_pa:
        proj_cfg["enable_pressure_advance"] = fil_pa_en
        proj_cfg["pressure_advance"] = fil_pas

    safe_out = re.sub(r'[^A-Za-z0-9._ -]', "_", output_name)
    if not safe_out.lower().endswith(".3mf"):
        safe_out += ".3mf"
    temp_dir = get_data_dir() / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    out_path = temp_dir / safe_out

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("3D/3dmodel.model", model_xml)
        zf.writestr("Metadata/model_settings.config", model_settings_xml)
        zf.writestr("Metadata/project_settings.config", json.dumps(proj_cfg, indent=2))

    return out_path


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _disambiguate_library_dest(
    directory: Path,
    filename: str,
    payload_bytes: bytes | None = None,
    src_file: Path | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / filename
    if not candidate.exists():
        return candidate

    incoming_hash: str | None = None
    if payload_bytes is not None:
        incoming_hash = hashlib.sha256(payload_bytes).hexdigest()
    elif src_file is not None and src_file.is_file():
        if candidate.resolve() == src_file.resolve():
            return candidate
        incoming_hash = _file_sha256(src_file)

    if incoming_hash is not None and candidate.is_file() and _file_sha256(candidate) == incoming_hash:
        return candidate

    low = filename.lower()
    if low.endswith(".gcode.3mf"):
        stem = filename[:-10]
        ext = filename[-10:]
    else:
        p = Path(filename)
        stem = p.stem
        ext = p.suffix

    for idx in range(2, 10000):
        alt = directory / f"{stem}_{idx}{ext}"
        if not alt.exists():
            return alt
        if incoming_hash is not None and alt.is_file() and _file_sha256(alt) == incoming_hash:
            return alt
    return directory / f"{stem}_{hashlib.md5((incoming_hash or filename).encode('utf-8')).hexdigest()[:8]}{ext}"


def ingest_3d_file_or_zip(
    src_path: Path,
    platform: str = "local",
    source_url: str = "",
    preferred_title: str = "",
    copy_into_library: bool = True,
) -> list[dict[str, Any]]:
    """Ingests a single .stl/.3mf/.step/.obj OR unpacks a 3D .zip bundle (like Thingiverse/Cults3D packs)
    into library/, renders isometric 3D thumbnails, and returns metadata dicts ready for `model_library`!
    """
    ensure_dirs()
    data_dir = get_data_dir()
    lib_dir = data_dir / "library"
    thumbs_dir = data_dir / "thumbnails"
    lib_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    ext = src_path.suffix.lower()

    if ext == ".zip":
        try:
            with zipfile.ZipFile(src_path, "r") as zf:
                names = zf.namelist()
                model_members = [
                    n for n in names
                    if not n.endswith("/") and "__MACOSX" not in n and Path(n).suffix.lower() in SUPPORTED_3D_EXTS
                ]
                if not model_members:
                    return []
                img_members = [
                    n for n in names
                    if not n.endswith("/") and "__MACOSX" not in n and Path(n).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
                ]
                pack_slug = re.sub(r"[^A-Za-z0-9_-]", "_", src_path.stem)[:45] or "pack_3d"
                pack_dir = (lib_dir / pack_slug).resolve()
                if lib_dir.resolve() not in pack_dir.parents and pack_dir != lib_dir.resolve():
                    return []
                pack_dir.mkdir(parents=True, exist_ok=True)

                pack_thumb_url = ""
                if img_members:
                    img_m = img_members[0]
                    img_bytes = _read_zip_member_capped(zf, img_m, 20 * 1024 * 1024)
                    if img_bytes:
                        h_img = hashlib.sha256(img_bytes).hexdigest()[:12]
                        ext_img = Path(img_m).suffix.lower()
                        tpath = thumbs_dir / f"lib_{h_img}{ext_img}"
                        tpath.write_bytes(img_bytes)
                        pack_thumb_url = f"/thumbnails/{tpath.name}"

                cum_zip_bytes = 0
                max_cum_zip_bytes = 250 * 1024 * 1024
                for mm in model_members[:25]:
                    remaining_budget = min(150 * 1024 * 1024, max_cum_zip_bytes - cum_zip_bytes)
                    if remaining_budget <= 0:
                        break
                    safe_fn = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(mm).name).lstrip(".")
                    if not safe_fn:
                        continue
                    member_bytes = _read_zip_member_capped(zf, mm, remaining_budget)
                    if not member_bytes:
                        continue
                    cum_zip_bytes += len(member_bytes)
                    dst = _disambiguate_library_dest(pack_dir, safe_fn, payload_bytes=member_bytes).resolve()
                    if pack_dir not in dst.parents:
                        continue
                    if not dst.is_file():
                        dst.write_bytes(member_bytes)
                    item = _build_ingested_record(
                        dst,
                        platform=platform,
                        source_url=source_url,
                        preferred_title=f"{preferred_title or src_path.stem} — {dst.stem}" if len(model_members) > 1 else (preferred_title or dst.stem),
                        fallback_thumb_url=pack_thumb_url,
                    )
                    results.append(item)
        except Exception as exc:
            logger.debug("Skipping invalid zip %s: %s", src_path, exc)
        return results

    if ext not in SUPPORTED_3D_EXTS:
        return []

    dst = src_path
    if copy_into_library and src_path.parent.resolve() != lib_dir.resolve():
        safe_fn = re.sub(r"[^A-Za-z0-9._ -]", "_", src_path.name)
        dst = _disambiguate_library_dest(lib_dir, safe_fn, src_file=src_path)
        if dst.resolve() != src_path.resolve() and not dst.is_file():
            shutil.copy2(src_path, dst)

    results.append(
        _build_ingested_record(
            dst,
            platform=platform,
            source_url=source_url,
            preferred_title=preferred_title or dst.stem.replace("_", " "),
        )
    )
    return results


def _build_ingested_record(
    file_path: Path,
    platform: str,
    source_url: str,
    preferred_title: str,
    fallback_thumb_url: str = "",
) -> dict[str, Any]:
    thumbs_dir = get_data_dir() / "thumbnails"
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    stats = compute_mesh_stats(file_path)
    h = hashlib.md5(str(file_path).encode("utf-8")).hexdigest()[:12]
    thumb_url = fallback_thumb_url

    # Extract embedded 3MF thumbnail if available, otherwise render isometric 3D mesh PNG!
    if file_path.suffix.lower() == ".3mf":
        try:
            p3 = parse_3mf_file(file_path)
            if p3.thumbnail_bytes:
                tp = thumbs_dir / f"lib3mf_{h}.png"
                tp.write_bytes(p3.thumbnail_bytes)
                thumb_url = f"/thumbnails/{tp.name}"
        except Exception:
            pass

    if not thumb_url and stats.triangles > 0:
        tp = thumbs_dir / f"mesh_{h}.png"
        if tp.is_file() or render_isometric_mesh_thumbnail(file_path, tp):
            thumb_url = f"/thumbnails/{tp.name}"

    return {
        "title": preferred_title.strip() or file_path.stem,
        "platform": platform,
        "source_url": source_url,
        "file_path": str(file_path),
        "filename": file_path.name,
        "file_ext": file_path.suffix.lower().lstrip("."),
        "size_bytes": file_path.stat().st_size,
        "thumbnail_url": thumb_url,
        "dim_x_mm": stats.dim_x_mm,
        "dim_y_mm": stats.dim_y_mm,
        "dim_z_mm": stats.dim_z_mm,
        "volume_cm3": stats.volume_cm3,
        "triangles": stats.triangles,
        "fits_a1_mini": stats.fits_a1_mini,
        "estimated_grams": stats.estimated_grams,
        "estimated_seconds": stats.estimated_seconds,
        "filament_type": "PLA",
    }


def zip_contains_3d_models(zip_path: Path) -> bool:
    try:
        if zip_path.stat().st_size > 250 * 1024 * 1024:
            return False
        with zipfile.ZipFile(zip_path, "r") as zf:
            for n in zf.namelist():
                if not n.endswith("/") and "__MACOSX" not in n and Path(n).suffix.lower() in SUPPORTED_3D_EXTS:
                    return True
    except Exception:
        pass
    return False
