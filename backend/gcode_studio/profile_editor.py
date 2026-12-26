"""Read the last saved Bambu selection, audit safety/duplicates, tune filament profiles per nozzle, and patch a single account's preset."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from . import engine as eng

KINDS = {"machine": "printer_settings_id", "process": "print_settings_id", "filament": "filament_settings_id"}
LOCKED = eng._PROTECTED_PARAM_KEYS | {
    "include", "setting_id", "filament_id", "user_id", "base_id", "printer_model", "printer_variant",
    "compatible_prints", "compatible_printers_condition", "compatible_prints_condition",
}
MAX_SIZE = 2 * 1024 * 1024
_lock = threading.Lock()


def _selection():
    section = (eng._read_bambu_conf() or {}).get("presets", {})
    result = {k: [] for k in KINDS}
    if isinstance(section, dict):
        for key, value in section.items():
            kind = {"printer": "machine", "print": "process"}.get(key, key)
            if re.fullmatch(r"filament_?\d+", kind):
                kind = "filament"
            if kind in result:
                for name in value if isinstance(value, list) else [value]:
                    if isinstance(name, str) and name and name not in result[kind]:
                        result[kind].append(name)
    return result


def _read(p: Path) -> bytes:
    if p.is_symlink() or p.stat().st_size > MAX_SIZE:
        raise ValueError("Invalid preset file")
    return p.read_bytes()


def _json(raw: bytes) -> dict[str, Any]:
    obj = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError("Invalid preset")
    return obj


def _system_dirs(kind: str):
    root = eng._get_bambu_studio_root()
    if root:
        yield root / "system" / "BBL" / kind
    exe = eng._get_bambu_exe()
    if exe:
        yield exe.parent / "resources" / "profiles" / "BBL" / kind


def _system(kind: str, name: Any):
    if not isinstance(name, str) or not name or re.search(r'[\\/:\x00]', name) or name.startswith("."):
        return None
    for folder in _system_dirs(kind):
        path = folder / (name + ".json")
        if path.is_file() and not path.is_symlink() and path.resolve().parent == folder.resolve():
            return path
    return None


def _entries(active):
    for account, _ in eng._get_all_bambu_user_dirs():
        if account.is_symlink() or account.parent.is_symlink() or not (account.name == "default" or account.name.isdigit()):
            continue
        for kind in KINDS:
            folder = account / kind
            if folder.is_symlink() or folder.resolve() != folder.absolute():
                continue
            names = set()
            for p in sorted(folder.glob("*.json")):
                try:
                    info = p.with_suffix(".info")
                    if p.is_symlink() or info.is_symlink() or p.resolve().parent != folder.resolve():
                        continue
                    data = _json(_read(p))
                    name = data.get("name", p.stem)
                    if not isinstance(name, str) or data.get("from", "user").lower() != "user":
                        continue
                    if info.exists() and eng._parse_info_file(info).get("sync_info") == "delete":
                        continue
                except (ValueError, AttributeError, OSError):
                    continue
                names.add(name)
                yield folder, name, p, False
            for name in active[kind]:
                if name not in names and (p := _system(kind, name)):
                    yield folder, name, p, True


def catalog(target=None):
    active = _selection()
    items = []
    for folder, name, path, factory in _entries(active):
        kind = folder.name
        key = hashlib.sha256(f"{folder}\n{path}".encode()).hexdigest()
        if target == key:
            return folder, name, path, factory
        items.append(dict(
            key=key,
            account=folder.parent.name,
            kind=kind,
            name=name,
            factory=factory,
            current=name in active[kind],
            filename=path.name,
            path=str(path) if not factory else "",
        ))
    if target is not None:
        raise HTTPException(404, "Profile not available")
    return dict(items=sorted(items, key=lambda x: (not x["current"], x["factory"])), active=active)


def _first_scalar(val: Any) -> Any:
    if isinstance(val, list):
        return val[0] if val else None
    return val


def _as_float(val: Any) -> float | None:
    raw = _first_scalar(val)
    if raw is None or isinstance(raw, bool):
        return None
    s = str(raw).strip().rstrip("%").replace(",", ".")
    if not s:
        return None
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def _detect_nozzle_mm(data: dict[str, Any], fields: dict[str, Any]) -> str | None:
    nd = _as_float(fields.get("nozzle_diameter") or data.get("nozzle_diameter"))
    if nd and 0.15 <= nd <= 1.2:
        for std in ("0.2", "0.4", "0.6", "0.8"):
            if abs(nd - float(std)) < 0.05:
                return std
    blob = " ".join(
        str(x)
        for x in (
            data.get("name") or "",
            data.get("inherits") or "",
            data.get("printer_variant") or "",
            " ".join(data.get("compatible_printers") or []) if isinstance(data.get("compatible_printers"), list) else "",
        )
    ).lower()
    # Explicit nozzle mention in profile name/inherits takes priority
    for text in (str(data.get("name") or "").lower(), str(data.get("inherits") or "").lower()):
        m = re.search(r"\b(0\.[2468])\s*(?:mm|nozzle|dysza)?\b", text)
        if m:
            return m.group(1)
    # If compatible_printers targets exactly ONE nozzle size, infer it;
    # if it lists multiple nozzle sizes (0.2/0.4/0.6/0.8), do NOT falsely lock onto 0.2!
    compat = data.get("compatible_printers")
    if isinstance(compat, list) and compat:
        found = set()
        for cp in compat:
            m = re.search(r"\b(0\.[2468])\s*(?:mm|nozzle)?\b", str(cp).lower())
            if m:
                found.add(m.group(1))
        if len(found) == 1:
            return next(iter(found))
        if len(found) > 1:
            return None
    m_any = re.search(r"\b(0\.[2468])\s*(?:nozzle|mm)\b", blob)
    return m_any.group(1) if m_any else None


def _detect_material_family(data: dict[str, Any], fields: dict[str, Any]) -> str:
    ft = str(_first_scalar(fields.get("filament_type") or data.get("filament_type")) or "").strip().upper()
    blob = f"{data.get('name') or ''} {data.get('inherits') or ''} {ft}".lower()
    if "tpu" in blob:
        no_ams_negation = bool(re.search(r"\b(?:bez|no|non|without)\s*[-_]?\s*ams\b", blob))
        if ("for ams" in blob or "ams safe" in blob or ("ams" in blob and not no_ams_negation)):
            return "TPU_AMS"
        if "hf" in blob:
            return "TPU_HF"
        return "TPU"
    if "petg" in blob:
        if "cf" in blob or "gf" in blob:
            return "PETG_CF"
        if "hf" in blob:
            return "PETG_HF"
        return "PETG"
    if "abs" in blob or "asa" in blob:
        return "ABS_ASA"
    if "pla" in blob or ft == "PLA":
        if any(k in blob for k in ("-cf", " cf", "wood", "glow", "marble", "sparkle", "galaxy", "metal")):
            return "PLA_CF"
        if "silk" in blob:
            return "PLA_SILK"
        if "matte" in blob:
            return "PLA_MATTE"
        return "PLA"
    return ft or "PLA"


def _is_a1_mini_profile(data: dict[str, Any], fields: dict[str, Any]) -> bool:
    blob = " ".join(
        str(x)
        for x in (
            data.get("name") or "",
            data.get("inherits") or "",
            data.get("printer_model") or "",
            str(fields.get("machine_start_gcode") or "")[:300],
            " ".join(data.get("compatible_printers") or []) if isinstance(data.get("compatible_printers"), list) else "",
        )
    ).lower()
    return any(tok in blob for tok in ("a1 mini", "a1m", "bbl a1m"))


def audit_profile(
    kind: str,
    data: dict[str, Any],
    fields: dict[str, Any],
    *,
    target_nozzle: str | None = None,
) -> dict[str, Any]:
    """Audit machine or filament presets for safety, Bambu firmware syntax, A1 Mini limits, and duplicates."""
    issues: list[dict[str, str]] = []
    is_a1m = _is_a1_mini_profile(data, fields)
    nozzle = target_nozzle or _detect_nozzle_mm(data, fields)
    material = _detect_material_family(data, fields)

    def add(level: str, code: str, field: str, pl: str, en: str) -> None:
        issues.append({"level": level, "code": code, "field": field, "message_pl": pl, "message_en": en})

    stats: dict[str, Any] = {
        "is_a1_mini": is_a1m,
        "detected_nozzle": nozzle,
        "detected_material": material,
        "duplicates_found": 0,
    }

    if kind == "machine" or any(re.search(r"gcode|g_code", k, re.I) for k in fields):
        sg = str(fields.get("machine_start_gcode") or "")
        eg = str(fields.get("machine_end_gcode") or "")
        tl = str(fields.get("time_lapse_gcode") or "")
        bl = str(fields.get("before_layer_change_gcode") or "")
        cf = str(fields.get("change_filament_gcode") or "")

        stats["start_lines"] = len(sg.splitlines()) if sg else 0
        stats["end_lines"] = len(eg.splitlines()) if eg else 0

        # 1. Structural Bambu G-code balance checks
        m620 = len(re.findall(r"^\s*M620\s+S", sg, flags=re.M))
        m621 = len(re.findall(r"^\s*M621\s+S", sg, flags=re.M))
        m622_s = len(re.findall(r"^\s*M622\s+[JS]", sg, flags=re.M))
        m623_s = len(re.findall(r"^\s*M623\b", sg, flags=re.M))
        m622_e = len(re.findall(r"^\s*M622\s+[JS]", eg, flags=re.M))
        m623_e = len(re.findall(r"^\s*M623\b", eg, flags=re.M))
        m622_t = len(re.findall(r"^\s*M622\s+[JS]", tl, flags=re.M))
        m623_t = len(re.findall(r"^\s*M623\b", tl, flags=re.M))

        stats["m620_balanced"] = m620 == m621
        stats["m622_balanced"] = (m622_s == m623_s) and (m622_e == m623_e) and (m622_t == m623_t)
        stats["has_mesh"] = ("G29.2 S1" in sg) if len(sg.splitlines()) >= 10 else True
        stats["has_m109"] = eng._has_working_nozzle_m109(sg) if len(sg.splitlines()) >= 10 else True

        if m620 != m621:
            add(
                "error", "m620_unbalanced", "machine_start_gcode",
                f"Niezbalansowane bloki AMS M620 ({m620}) / M621 ({m621}) w Start G-code — drukarka przerwie start!",
                f"Unbalanced AMS M620 ({m620}) / M621 ({m621}) blocks in Start G-code — printer will abort!",
            )
        if m622_s != m623_s:
            add(
                "error", "m622_start_unbalanced", "machine_start_gcode",
                f"Niezbalansowane bloki warunkowe M622 ({m622_s}) / M623 ({m623_s}) w Start G-code!",
                f"Unbalanced M622 ({m622_s}) / M623 ({m623_s}) conditional blocks in Start G-code!",
            )
        if m622_e != m623_e:
            add(
                "error", "m622_end_unbalanced", "machine_end_gcode",
                f"Niezbalansowane bloki warunkowe M622 ({m622_e}) / M623 ({m623_e}) w End G-code!",
                f"Unbalanced M622 ({m622_e}) / M623 ({m623_e}) conditional blocks in End G-code!",
            )
        if m622_t != m623_t:
            add(
                "error", "m622_tl_unbalanced", "time_lapse_gcode",
                f"Niezbalansowane bloki M622 ({m622_t}) / M623 ({m623_t}) w Timelapse G-code!",
                f"Unbalanced M622 ({m622_t}) / M623 ({m623_t}) blocks in Timelapse G-code!",
            )

        # Check {if ...} / {endif} template balance and legacy curly @WIZARD_STATE
        for fname, txt in (
            ("machine_start_gcode", sg),
            ("machine_end_gcode", eg),
            ("before_layer_change_gcode", bl),
            ("time_lapse_gcode", tl),
            ("change_filament_gcode", cf),
        ):
            if not txt:
                continue
            if re.search(r";\s*@WIZARD_STATE\s+\{", txt):
                add(
                    "error", "legacy_braces_comment", fname,
                    "Wykryto stary komentarz @WIZARD_STATE z klamrami {...} — Bambu Studio odrzuci taki G-code!",
                    "Found legacy @WIZARD_STATE comment with curly braces {...} — Bambu Studio parser rejects this!",
                )
            n_if = len(re.findall(r"\{if\b", txt))
            n_end = len(re.findall(r"\{endif\}", txt))
            if n_if != n_end:
                add(
                    "error", "template_if_unbalanced", fname,
                    f"Niezbalansowane makra Bambu Studio {{if}} ({n_if}) / {{endif}} ({n_end}) w {fname}!",
                    f"Unbalanced Bambu Studio template {{if}} ({n_if}) / {{endif}} ({n_end}) in {fname}!",
                )

        # Essential start G-code safety (only when full Bambu script >= 10 lines)
        if len(sg.splitlines()) >= 10:
            if not stats["has_mesh"]:
                add(
                    "warning", "missing_mesh", "machine_start_gcode",
                    "Brak komendy G29.2 S1 (wczytanie siatki stołu) w Start G-code — pierwsza warstwa może być nierówna.",
                    "Missing G29.2 S1 (bed mesh enable) in Start G-code — first layer may be uneven.",
                )
            if not stats["has_m109"]:
                add(
                    "error", "missing_m109", "machine_start_gcode",
                    "Brak czekania na temperaturę dyszy M109 (≥175°C) w Start G-code — ryzyko zimnego wytłaczania!",
                    "Missing M109 nozzle heat wait (>=175°C) in Start G-code — risk of cold extrusion!",
                )

        # Forbidden M190 R on A1 / A1 Mini (HMS bed limit error)
        for fname, txt in (("machine_start_gcode", sg), ("machine_end_gcode", eg)):
            if re.search(r"^\s*M190\s+R\d+", txt, flags=re.M):
                add(
                    "error", "forbidden_m190_r", fname,
                    "Wykryto komendę M190 R w G-code — na A1 / A1 mini powoduje błąd HMS limitu temperatury stołu!",
                    "Found M190 R command — triggers a bed-temperature limit HMS error on A1 / A1 mini!",
                )

        # A1 Mini physical bounds & thermal limits
        if is_a1m:
            for fname, txt in (("machine_start_gcode", sg), ("machine_end_gcode", eg)):
                if not txt:
                    continue
                seen_codes: set[str] = set()
                for line in txt.splitlines():
                    code_part = line.split(";", 1)[0].strip()
                    if not code_part:
                        continue
                    if re.match(r"^G[01]\b", code_part):
                        mx = re.search(r"\bX(-?\d+(?:\.\d+)?)", code_part)
                        my = re.search(r"\bY(-?\d+(?:\.\d+)?)", code_part)
                        mz = re.search(r"\bZ(-?\d+(?:\.\d+)?)", code_part)
                        if mx and "a1m_x_bounds" not in seen_codes and (float(mx.group(1)) > 185.0 or float(mx.group(1)) < -35.0):
                            seen_codes.add("a1m_x_bounds")
                            add(
                                "warning", "a1m_x_bounds", fname,
                                f"Ruch poza typowy zakres osi X dla A1 mini ([-35..185 mm]): {code_part[:60]}",
                                f"Move outside safe A1 mini X axis bounds ([-35..185 mm]): {code_part[:60]}",
                            )
                        if my and "a1m_y_bounds" not in seen_codes and (float(my.group(1)) > 188.0 or float(my.group(1)) < -10.0):
                            seen_codes.add("a1m_y_bounds")
                            add(
                                "warning", "a1m_y_bounds", fname,
                                f"Ruch poza typowy zakres osi Y dla A1 mini ([-10..188 mm]): {code_part[:60]}",
                                f"Move outside safe A1 mini Y axis bounds ([-10..188 mm]): {code_part[:60]}",
                            )
                        if mz and "a1m_z_bounds" not in seen_codes and float(mz.group(1)) > 180.5:
                            seen_codes.add("a1m_z_bounds")
                            add(
                                "error", "a1m_z_bounds", fname,
                                f"Ruch osi Z przekracza limit A1 mini (180 mm): {code_part[:60]}",
                                f"Z move exceeds A1 mini 180 mm height limit: {code_part[:60]}",
                            )
                    mb = re.match(r"^M1[49]0\s+S(\d+(?:\.\d+)?)\b", code_part)
                    if mb and "a1m_bed_temp_limit" not in seen_codes and float(mb.group(1)) > 80.0:
                        seen_codes.add("a1m_bed_temp_limit")
                        add(
                            "error", "a1m_bed_temp_limit", fname,
                            f"Temperatura stołu {mb.group(1)}°C przekracza limit A1 mini (maks. 80°C)!",
                            f"Bed temperature {mb.group(1)}°C exceeds A1 mini hardware limit (max 80°C)!",
                        )
                    mn = re.match(r"^M10[49]\s+S(\d+(?:\.\d+)?)\b", code_part)
                    if mn and "a1m_nozzle_temp_limit" not in seen_codes and float(mn.group(1)) > 300.0:
                        seen_codes.add("a1m_nozzle_temp_limit")
                        add(
                            "error", "a1m_nozzle_temp_limit", fname,
                            f"Temperatura dyszy {mn.group(1)}°C przekracza limit A1 mini (maks. 300°C)!",
                            f"Nozzle temperature {mn.group(1)}°C exceeds A1 mini hardware limit (max 300°C)!",
                        )
                    mf = re.match(r"^M106\s+P([23])\s+S(\d+)", code_part)
                    if mf and "a1m_no_aux_chamber_fan" not in seen_codes and int(mf.group(2)) > 0:
                        seen_codes.add("a1m_no_aux_chamber_fan")
                        add(
                            "warning", "a1m_no_aux_chamber_fan", fname,
                            f"Włączono wentylator P{mf.group(1)} (S{mf.group(2)}) — A1 mini nie ma wentylatora Aux ani komory.",
                            f"Fan P{mf.group(1)} turned ON (S{mf.group(2)}) — A1 mini has no aux or chamber fan.",
                        )

        # Duplicate block / command detection
        dup_count = 0
        for fname, txt in (("machine_start_gcode", sg), ("machine_end_gcode", eg)):
            if not txt:
                continue
            preset_lines = [m.strip() for m in re.findall(r";\s*\((?:Preset|Anti-Ooze)[^\n]*", txt)]
            seen_p: dict[str, int] = {}
            for pline in preset_lines:
                seen_p[pline] = seen_p.get(pline, 0) + 1
            dups = [k for k, v in seen_p.items() if v > 1]
            if dups:
                dup_count += len(dups)
                add(
                    "warning", "duplicate_preset_block", fname,
                    f"Wykryto zduplikowane bloki w {fname}: {dups[0]}",
                    f"Detected duplicate preset block(s) in {fname}: {dups[0]}",
                )
            # Duplicate M1006 W (start-play) commands in one script
            m1006_w = len(re.findall(r"^\s*M1006\s+W\b", txt, flags=re.M))
            if m1006_w > 1:
                dup_count += 1
                add(
                    "warning", "duplicate_melody", fname,
                    f"Wykryto {m1006_w}× wywołanie melodii M1006 W w {fname} — melodia może zagrać podwójnie.",
                    f"Found {m1006_w}× M1006 W melody triggers in {fname} — melody may play twice.",
                )
            # Duplicate G29.1 Z offsets outside conditional blocks
            if fname == "machine_start_gcode":
                z_offs = re.findall(r"^\s*G29\.1\s+Z[+-]?0\.\d+", txt, flags=re.M)
                if len(z_offs) > 2:
                    dup_count += 1
                    add(
                        "warning", "duplicate_z_offset", fname,
                        f"Wykryto {len(z_offs)} komendy G29.1 Z w Start G-code — sprawdź, czy Z-offset nie nakłada się wielokrotnie.",
                        f"Found {len(z_offs)} G29.1 Z commands in Start G-code — check that Z-offset is not duplicated.",
                    )
        stats["duplicates_found"] = dup_count

    if kind == "filament":
        # Nozzle + material safety checks (especially A1 Mini)
        nozzle_t = _as_float(fields.get("nozzle_temperature"))
        nozzle_t0 = _as_float(fields.get("nozzle_temperature_initial_layer"))
        vol_spd = _as_float(fields.get("filament_max_volumetric_speed"))
        flow = _as_float(fields.get("filament_flow_ratio"))
        pa_k = _as_float(fields.get("pressure_advance"))
        ret_len = _as_float(fields.get("filament_retraction_length"))
        z_hop = _as_float(fields.get("filament_z_hop"))
        fan_min = _as_float(fields.get("fan_min_speed"))
        fan_max = _as_float(fields.get("fan_max_speed"))

        if nozzle == "0.2" and material in ("PLA_CF", "PETG_CF"):
            add(
                "error", "nozzle_02_abrasive_clog", "compatible_printers",
                "Dysza 0.2 mm zatka się przy filamencie CF/GF/Wood/Glow! Użyj dyszy hartowanej ≥0.4 mm (zalecane 0.6 mm).",
                "A 0.2 mm nozzle will clog with CF/GF/Wood/Glow filament! Use a hardened >=0.4 mm nozzle (0.6 mm recommended).",
            )
        elif material in ("PLA_CF", "PETG_CF"):
            add(
                "warning", "hardened_nozzle_recommended", "filament_type",
                "Filament ścierny (CF/Wood/Glow) — na A1 mini wymagana jest dysza ze stali hartowanej (Hardened Steel 0.4/0.6/0.8 mm).",
                "Abrasive filament (CF/Wood/Glow) — requires a Hardened Steel nozzle (0.4/0.6/0.8 mm) on A1 mini.",
            )

        if material in ("TPU", "TPU_HF"):
            add(
                "warning", "tpu_no_ams_lite", "filament_type",
                "Standardowe TPU 90A/95A/95A HF nie nadaje się do AMS Lite (ryzyko splątania) — drukuj ze szpuli zewnętrznej (External Spool).",
                "Standard TPU 90A/95A/95A HF is incompatible with AMS Lite — feed from the External Spool holder.",
            )
            if ret_len is not None and ret_len > 0.8:
                add(
                    "warning", "tpu_retraction_high", "filament_retraction_length",
                    f"Retrakcja {ret_len:g} mm jest wysoka dla TPU (zalecane 0.0–0.5 mm — wyższa może zaklinować miękki filament w ekstruderze).",
                    f"Retraction {ret_len:g} mm is high for TPU (recommended 0.0–0.5 mm to avoid extruder jams).",
                )

        if material.startswith("PETG"):
            hpt = _as_float(fields.get("hot_plate_temp"))
            if hpt is not None and hpt >= 60.0:
                add(
                    "info", "petg_smooth_pei_glue", "hot_plate_temp",
                    "Wskazówka PETG: na gładkiej płycie Smooth PEI użyj kleju w sztyfcie jako separatora; Textured PEI działa bezpośrednio bez kleju.",
                    "PETG tip: apply glue stick as a release agent on Smooth PEI; Textured PEI works natively without glue.",
                )

        if is_a1m and material == "ABS_ASA":
            add(
                "warning", "abs_open_frame_a1m", "filament_type",
                "ABS/ASA na otwartej A1 mini (stół maks. 80°C) ma wysokie ryzyko odklejania/warpingu bez obudowy.",
                "ABS/ASA on open-frame A1 mini (80°C max bed) has high warping risk without an enclosure.",
            )

        for bed_k in ("textured_plate_temp", "textured_plate_temp_initial_layer", "hot_plate_temp", "hot_plate_temp_initial_layer", "cool_plate_temp", "supertack_plate_temp"):
            bt = _as_float(fields.get(bed_k))
            if is_a1m and bt is not None and bt > 80.0:
                add(
                    "error", "a1m_bed_temp_limit", bed_k,
                    f"{bed_k} = {bt:g}°C przekracza maksymalną temperaturę stołu A1 mini (80°C)!",
                    f"{bed_k} = {bt:g}°C exceeds A1 mini maximum bed temperature (80°C)!",
                )
        for nk, nv in (("nozzle_temperature", nozzle_t), ("nozzle_temperature_initial_layer", nozzle_t0)):
            if nv is not None and nv > 300.0:
                add(
                    "error", "a1m_nozzle_temp_limit", nk,
                    f"{nk} = {nv:g}°C przekracza limit dyszy A1 mini (300°C)!",
                    f"{nk} = {nv:g}°C exceeds A1 mini nozzle limit (300°C)!",
                )
            elif nv is not None and 0 < nv < 170.0:
                add(
                    "error", "nozzle_temp_too_low", nk,
                    f"{nk} = {nv:g}°C jest za niska (<170°C) — ryzyko zatkania i przeskakiwania ekstrudera!",
                    f"{nk} = {nv:g}°C is too low (<170°C) — risk of clogs and extruder skipping!",
                )
        if nozzle_t is not None and nozzle_t0 is not None and abs(nozzle_t - nozzle_t0) > 25.0:
            add(
                "warning", "temp_gap_large", "nozzle_temperature_initial_layer",
                f"Duża różnica między 1. warstwą ({nozzle_t0:g}°C) a resztą ({nozzle_t:g}°C) — sprawdź, czy to zamierzone.",
                f"Large gap between first layer ({nozzle_t0:g}°C) and other layers ({nozzle_t:g}°C).",
            )

        if vol_spd is not None:
            # A1 mini ceramic hotend melt ceilings by nozzle & material
            ceil_map = {
                ("0.2", "PLA"): 6.0, ("0.2", "PLA_MATTE"): 5.5, ("0.2", "PLA_SILK"): 4.5, ("0.2", "PETG"): 4.5, ("0.2", "PETG_HF"): 5.0, ("0.2", "TPU"): 2.5,
                ("0.4", "PLA"): 25.0, ("0.4", "PLA_MATTE"): 23.0, ("0.4", "PLA_SILK"): 15.0, ("0.4", "PLA_CF"): 18.0, ("0.4", "PETG"): 16.0, ("0.4", "PETG_HF"): 21.0, ("0.4", "PETG_CF"): 14.0, ("0.4", "TPU"): 6.0, ("0.4", "TPU_HF"): 12.0, ("0.4", "TPU_AMS"): 13.0,
                ("0.6", "PLA"): 28.0, ("0.6", "PLA_MATTE"): 26.0, ("0.6", "PLA_SILK"): 18.0, ("0.6", "PLA_CF"): 20.0, ("0.6", "PETG"): 19.0, ("0.6", "PETG_HF"): 24.0, ("0.6", "PETG_CF"): 16.0, ("0.6", "TPU"): 8.0, ("0.6", "TPU_HF"): 14.5, ("0.6", "TPU_AMS"): 15.0,
                ("0.8", "PLA"): 29.0, ("0.8", "PLA_MATTE"): 27.0, ("0.8", "PLA_SILK"): 20.0, ("0.8", "PLA_CF"): 22.0, ("0.8", "PETG"): 20.0, ("0.8", "PETG_HF"): 26.0, ("0.8", "PETG_CF"): 18.0, ("0.8", "TPU"): 9.0, ("0.8", "TPU_HF"): 16.0, ("0.8", "TPU_AMS"): 16.0,
            }
            lim = ceil_map.get((nozzle or "0.4", material))
            if lim and vol_spd > lim:
                add(
                    "warning", "volumetric_too_high", "filament_max_volumetric_speed",
                    f"Max Volumetric Speed {vol_spd:g} mm³/s jest wysoki dla {material} na dyszy {nozzle or '0.4'} mm A1 mini (zalecane ≤ {lim:g} mm³/s) — ryzyko niedolewania i matowych warstw.",
                    f"Max Volumetric Speed {vol_spd:g} mm³/s is high for {material} on A1 mini {nozzle or '0.4'} mm nozzle (recommended <= {lim:g} mm³/s) — risk of under-extrusion.",
                )

        if flow is not None and (flow < 0.80 or flow > 1.15):
            add(
                "warning", "flow_out_of_range", "filament_flow_ratio",
                f"Flow Ratio {flow:g} poza typowym zakresem 0.85–1.05 — sprawdź wartość.",
                f"Flow Ratio {flow:g} outside typical 0.85–1.05 range.",
            )
        if pa_k is not None and (pa_k < 0 or pa_k > 0.12):
            add(
                "warning", "pa_out_of_range", "pressure_advance",
                f"Pressure Advance K = {pa_k:g} jest poza zakresem Direct Drive A1 mini (typowo 0.015–0.05).",
                f"Pressure Advance K = {pa_k:g} is outside A1 mini Direct Drive range (typically 0.015–0.05).",
            )
        elif pa_k is not None and nozzle == "0.8" and pa_k > 0.045:
            add(
                "warning", "pa_high_08", "pressure_advance",
                f"Pressure Advance K = {pa_k:g} jest wysokie dla dyszy 0.8 mm (zwykle 0.012–0.025).",
                f"Pressure Advance K = {pa_k:g} is high for a 0.8 mm nozzle (usually 0.012–0.025).",
            )
        if ret_len is not None and ret_len > 2.0:
            add(
                "warning", "retraction_too_long", "filament_retraction_length",
                f"Retrakcja {ret_len:g} mm jest za długa dla Direct Drive A1 mini (zalecane 0.4–1.0 mm) — grozi zatkaniem (heat creep).",
                f"Retraction {ret_len:g} mm is too long for A1 mini Direct Drive (recommended 0.4–1.0 mm) — heat-creep clog risk.",
            )
        if z_hop is not None and z_hop > 1.5:
            add(
                "warning", "zhop_too_high", "filament_z_hop",
                f"Z-Hop {z_hop:g} mm jest bardzo duży (typowo 0.2–0.8 mm) — może wydłużać druk i zwiększać nitkowanie.",
                f"Z-Hop {z_hop:g} mm is very high (typically 0.2–0.8 mm).",
            )
        if fan_min is not None and fan_max is not None and fan_min > fan_max:
            add(
                "warning", "fan_min_gt_max", "fan_min_speed",
                f"Minimalny nawiew ({fan_min:g}%) jest wyższy niż maksymalny ({fan_max:g}%).",
                f"Min fan speed ({fan_min:g}%) is higher than max fan speed ({fan_max:g}%).",
            )
        if material.startswith("PETG") and fan_min is not None and fan_min > 60:
            add(
                "warning", "petg_fan_too_high", "fan_min_speed",
                f"Wysoki minimalny nawiew ({fan_min:g}%) dla PETG osłabia spoistość warstw (zalecane 15–35%).",
                f"High minimum fan ({fan_min:g}%) for PETG weakens layer adhesion (recommended 15–35%).",
            )

    has_err = any(i["level"] == "error" for i in issues)
    has_warn = any(i["level"] == "warning" for i in issues)
    severity = "error" if has_err else ("warning" if has_warn else "ok")
    return {"ok": not has_err, "severity": severity, "issues": issues, "stats": stats}


# Nozzle-specific A1 Mini filament tuning profiles:
# (material_family, nozzle_mm) -> base "balanced" dict; styles adjust volumetric/temp/fan/retraction cleanly.
_NOZZLE_BASE_SPECS: dict[tuple[str, str], dict[str, Any]] = {
    # --- PLA Basic ---
    ("PLA", "0.2"): dict(vol=4.2, t=215, t0=215, bed=60, bed0=65, st=45, flow=0.98, pa=0.040, fmin=70, fmax=100, ovh=100, foff=1, sdt=7, sds=20, ret=0.45, wipe=1, wdist=1.0, zhop=0.25, ztype="Spiral Lift"),
    ("PLA", "0.4"): dict(vol=22.0, t=220, t0=220, bed=60, bed0=65, st=45, flow=0.98, pa=0.020, fmin=60, fmax=100, ovh=100, foff=1, sdt=4, sds=45, ret=0.6, wipe=1, wdist=1.2, zhop=0.4, ztype="Spiral Lift"),
    ("PLA", "0.6"): dict(vol=25.0, t=225, t0=225, bed=60, bed0=65, st=45, flow=0.98, pa=0.018, fmin=70, fmax=100, ovh=100, foff=1, sdt=6, sds=35, ret=0.75, wipe=1, wdist=1.8, zhop=0.5, ztype="Spiral Lift"),
    ("PLA", "0.8"): dict(vol=26.0, t=228, t0=228, bed=62, bed0=65, st=45, flow=0.98, pa=0.016, fmin=80, fmax=100, ovh=100, foff=1, sdt=7, sds=30, ret=0.85, wipe=1, wdist=2.0, zhop=0.6, ztype="Spiral Lift"),
    # --- PLA Matte ---
    ("PLA_MATTE", "0.2"): dict(vol=3.8, t=215, t0=215, bed=60, bed0=65, st=45, flow=0.98, pa=0.042, fmin=70, fmax=100, ovh=100, foff=1, sdt=7, sds=20, ret=0.5, wipe=1, wdist=1.0, zhop=0.25, ztype="Spiral Lift"),
    ("PLA_MATTE", "0.4"): dict(vol=21.0, t=220, t0=220, bed=60, bed0=65, st=45, flow=0.98, pa=0.022, fmin=60, fmax=100, ovh=100, foff=1, sdt=5, sds=40, ret=0.65, wipe=1, wdist=1.2, zhop=0.4, ztype="Spiral Lift"),
    ("PLA_MATTE", "0.6"): dict(vol=23.5, t=225, t0=225, bed=60, bed0=65, st=45, flow=0.98, pa=0.019, fmin=70, fmax=100, ovh=100, foff=1, sdt=6, sds=35, ret=0.8, wipe=1, wdist=1.8, zhop=0.5, ztype="Spiral Lift"),
    ("PLA_MATTE", "0.8"): dict(vol=24.5, t=230, t0=228, bed=62, bed0=65, st=45, flow=0.98, pa=0.017, fmin=80, fmax=100, ovh=100, foff=1, sdt=8, sds=28, ret=0.9, wipe=1, wdist=2.2, zhop=0.6, ztype="Spiral Lift"),
    # --- PLA Silk ---
    ("PLA_SILK", "0.2"): dict(vol=3.0, t=220, t0=220, bed=60, bed0=65, st=45, flow=0.97, pa=0.040, fmin=60, fmax=100, ovh=100, foff=1, sdt=8, sds=18, ret=0.5, wipe=1, wdist=1.0, zhop=0.3, ztype="Spiral Lift"),
    ("PLA_SILK", "0.4"): dict(vol=12.0, t=225, t0=225, bed=60, bed0=65, st=45, flow=0.97, pa=0.025, fmin=60, fmax=100, ovh=100, foff=1, sdt=6, sds=30, ret=0.7, wipe=1, wdist=1.5, zhop=0.4, ztype="Spiral Lift"),
    ("PLA_SILK", "0.6"): dict(vol=15.0, t=230, t0=228, bed=60, bed0=65, st=45, flow=0.97, pa=0.020, fmin=70, fmax=100, ovh=100, foff=1, sdt=7, sds=25, ret=0.8, wipe=1, wdist=1.8, zhop=0.5, ztype="Spiral Lift"),
    ("PLA_SILK", "0.8"): dict(vol=16.5, t=232, t0=230, bed=62, bed0=65, st=45, flow=0.97, pa=0.018, fmin=80, fmax=100, ovh=100, foff=1, sdt=8, sds=22, ret=0.9, wipe=1, wdist=2.0, zhop=0.6, ztype="Spiral Lift"),
    # --- PLA-CF / Wood / Glow ---
    ("PLA_CF", "0.4"): dict(vol=15.0, t=225, t0=225, bed=60, bed0=65, st=45, flow=0.96, pa=0.022, fmin=60, fmax=100, ovh=100, foff=1, sdt=5, sds=35, ret=0.7, wipe=1, wdist=1.5, zhop=0.5, ztype="Spiral Lift"),
    ("PLA_CF", "0.6"): dict(vol=18.5, t=230, t0=228, bed=60, bed0=65, st=45, flow=0.96, pa=0.019, fmin=70, fmax=100, ovh=100, foff=1, sdt=6, sds=30, ret=0.8, wipe=1, wdist=2.0, zhop=0.6, ztype="Spiral Lift"),
    ("PLA_CF", "0.8"): dict(vol=20.0, t=235, t0=230, bed=62, bed0=65, st=45, flow=0.96, pa=0.017, fmin=75, fmax=100, ovh=100, foff=1, sdt=7, sds=25, ret=0.9, wipe=1, wdist=2.2, zhop=0.6, ztype="Spiral Lift"),
    # --- PETG Basic ---
    ("PETG", "0.2"): dict(vol=3.0, t=245, t0=240, bed=70, bed0=72, st=70, flow=0.94, pa=0.045, fmin=20, fmax=45, ovh=70, foff=3, sdt=8, sds=18, ret=0.5, wipe=1, wdist=1.2, zhop=0.3, ztype="Spiral Lift"),
    ("PETG", "0.4"): dict(vol=14.0, t=250, t0=245, bed=70, bed0=72, st=70, flow=0.94, pa=0.030, fmin=25, fmax=50, ovh=80, foff=3, sdt=6, sds=25, ret=0.65, wipe=1, wdist=1.5, zhop=0.6, ztype="Spiral Lift"),
    ("PETG", "0.6"): dict(vol=17.5, t=255, t0=250, bed=70, bed0=74, st=70, flow=0.94, pa=0.024, fmin=30, fmax=55, ovh=85, foff=3, sdt=7, sds=22, ret=0.8, wipe=1, wdist=2.0, zhop=0.6, ztype="Spiral Lift"),
    ("PETG", "0.8"): dict(vol=18.5, t=260, t0=252, bed=72, bed0=75, st=70, flow=0.94, pa=0.020, fmin=35, fmax=65, ovh=90, foff=3, sdt=9, sds=20, ret=0.95, wipe=1, wdist=2.5, zhop=0.7, ztype="Spiral Lift"),
    # --- PETG HF ---
    ("PETG_HF", "0.2"): dict(vol=3.6, t=240, t0=235, bed=70, bed0=72, st=70, flow=0.95, pa=0.040, fmin=25, fmax=55, ovh=80, foff=3, sdt=7, sds=20, ret=0.5, wipe=1, wdist=1.2, zhop=0.3, ztype="Spiral Lift"),
    ("PETG_HF", "0.4"): dict(vol=19.5, t=245, t0=240, bed=70, bed0=72, st=70, flow=0.95, pa=0.025, fmin=30, fmax=60, ovh=85, foff=3, sdt=5, sds=30, ret=0.6, wipe=1, wdist=1.5, zhop=0.5, ztype="Spiral Lift"),
    ("PETG_HF", "0.6"): dict(vol=22.5, t=250, t0=245, bed=70, bed0=74, st=70, flow=0.95, pa=0.020, fmin=35, fmax=65, ovh=90, foff=3, sdt=6, sds=25, ret=0.75, wipe=1, wdist=2.0, zhop=0.6, ztype="Spiral Lift"),
    ("PETG_HF", "0.8"): dict(vol=23.5, t=255, t0=248, bed=72, bed0=75, st=70, flow=0.95, pa=0.018, fmin=40, fmax=70, ovh=95, foff=3, sdt=8, sds=22, ret=0.9, wipe=1, wdist=2.2, zhop=0.7, ztype="Spiral Lift"),
    # --- PETG-CF ---
    ("PETG_CF", "0.4"): dict(vol=11.0, t=255, t0=250, bed=70, bed0=74, st=70, flow=0.94, pa=0.028, fmin=20, fmax=45, ovh=75, foff=3, sdt=6, sds=22, ret=0.7, wipe=1, wdist=1.8, zhop=0.6, ztype="Spiral Lift"),
    ("PETG_CF", "0.6"): dict(vol=14.0, t=260, t0=255, bed=70, bed0=75, st=70, flow=0.94, pa=0.022, fmin=25, fmax=50, ovh=80, foff=3, sdt=7, sds=20, ret=0.8, wipe=1, wdist=2.2, zhop=0.6, ztype="Spiral Lift"),
    ("PETG_CF", "0.8"): dict(vol=15.5, t=265, t0=258, bed=72, bed0=75, st=70, flow=0.94, pa=0.020, fmin=30, fmax=55, ovh=85, foff=3, sdt=8, sds=18, ret=0.95, wipe=1, wdist=2.5, zhop=0.7, ztype="Spiral Lift"),
    # --- TPU 95A (External Spool) ---
    ("TPU", "0.4"): dict(vol=4.5, t=230, t0=230, bed=35, bed0=40, st=35, flow=1.00, pa=0.040, fmin=50, fmax=80, ovh=90, foff=2, sdt=6, sds=15, ret=0.3, wipe=0, wdist=0.5, zhop=0.4, ztype="Normal Lift"),
    ("TPU", "0.6"): dict(vol=6.5, t=235, t0=232, bed=35, bed0=40, st=35, flow=1.00, pa=0.032, fmin=60, fmax=90, ovh=95, foff=2, sdt=7, sds=15, ret=0.4, wipe=0, wdist=0.8, zhop=0.5, ztype="Normal Lift"),
    ("TPU", "0.8"): dict(vol=8.0, t=238, t0=235, bed=35, bed0=40, st=35, flow=1.00, pa=0.028, fmin=70, fmax=100, ovh=100, foff=2, sdt=8, sds=15, ret=0.4, wipe=0, wdist=1.0, zhop=0.6, ztype="Normal Lift"),
    # --- TPU 95A HF (External Spool) ---
    ("TPU_HF", "0.4"): dict(vol=10.0, t=230, t0=230, bed=35, bed0=40, st=35, flow=0.99, pa=0.036, fmin=55, fmax=85, ovh=95, foff=2, sdt=6, sds=18, ret=0.35, wipe=1, wdist=0.8, zhop=0.4, ztype="Normal Lift"),
    ("TPU_HF", "0.6"): dict(vol=12.5, t=235, t0=232, bed=35, bed0=40, st=35, flow=0.99, pa=0.028, fmin=65, fmax=95, ovh=100, foff=2, sdt=7, sds=18, ret=0.45, wipe=1, wdist=1.0, zhop=0.5, ztype="Normal Lift"),
    ("TPU_HF", "0.8"): dict(vol=14.0, t=238, t0=235, bed=35, bed0=40, st=35, flow=0.99, pa=0.024, fmin=75, fmax=100, ovh=100, foff=2, sdt=8, sds=16, ret=0.5, wipe=1, wdist=1.2, zhop=0.6, ztype="Normal Lift"),
    # --- TPU for AMS ---
    ("TPU_AMS", "0.4"): dict(vol=11.0, t=235, t0=235, bed=40, bed0=45, st=40, flow=0.98, pa=0.035, fmin=50, fmax=80, ovh=90, foff=2, sdt=6, sds=20, ret=0.5, wipe=1, wdist=1.0, zhop=0.4, ztype="Spiral Lift"),
    ("TPU_AMS", "0.6"): dict(vol=13.5, t=240, t0=238, bed=40, bed0=45, st=40, flow=0.98, pa=0.028, fmin=60, fmax=90, ovh=95, foff=2, sdt=7, sds=20, ret=0.65, wipe=1, wdist=1.4, zhop=0.5, ztype="Spiral Lift"),
    ("TPU_AMS", "0.8"): dict(vol=15.0, t=242, t0=240, bed=40, bed0=45, st=40, flow=0.98, pa=0.024, fmin=70, fmax=100, ovh=100, foff=2, sdt=8, sds=18, ret=0.8, wipe=1, wdist=1.8, zhop=0.6, ztype="Spiral Lift"),
}


def _match_field_shape(template_val: Any, raw_scalar: str) -> Any:
    if isinstance(template_val, list):
        return [
            (float(raw_scalar) if isinstance(x, float) else int(float(raw_scalar)) if isinstance(x, int) and not isinstance(x, bool) else raw_scalar)
            for x in template_val
        ]
    if isinstance(template_val, bool):
        return raw_scalar.lower() in ("1", "true", "yes")
    if isinstance(template_val, int):
        return int(float(raw_scalar))
    if isinstance(template_val, float):
        return float(raw_scalar)
    return raw_scalar


def recommend_filament_for_nozzle(
    key: str,
    nozzle_mm: str,
    style: str = "balanced",
    *,
    material_override: str | None = None,
    spool_flow_ratio: float | None = None,
    spool_pa_k: float | None = None,
) -> dict[str, Any]:
    """Compute safe A1 Mini nozzle-specific filament parameter overrides matching the preset's exact field schema."""
    doc, _folder, _path, _raw, _meta = _snapshot(key)
    nozzle = str(nozzle_mm).strip()
    if nozzle not in ("0.2", "0.4", "0.6", "0.8"):
        raise HTTPException(400, "Unsupported nozzle size (choose 0.2, 0.4, 0.6, or 0.8).")
    style_key = style if style in ("quality", "balanced", "speed", "strength") else "balanced"
    material = (material_override or _detect_material_family(doc["data"], doc["fields"])).upper()
    if material not in ("PLA", "PLA_MATTE", "PLA_SILK", "PLA_CF", "PETG", "PETG_HF", "PETG_CF", "TPU", "TPU_HF", "TPU_AMS"):
        material = "PLA"

    warnings_pl: list[str] = []
    warnings_en: list[str] = []
    spec = _NOZZLE_BASE_SPECS.get((material, nozzle))
    if spec is None:
        if nozzle == "0.2" and material in ("PLA_CF", "PETG_CF"):
            raise HTTPException(
                422,
                "0.2 mm nozzle is unsafe for CF/Wood/Glow abrasive filaments (instant clog). Choose 0.4, 0.6 or 0.8 mm hardened steel.",
            )
        if nozzle == "0.2" and material.startswith("TPU"):
            raise HTTPException(
                422,
                "0.2 mm nozzle is not recommended for flexible TPU on A1 mini (buckling/clog risk). Choose 0.4, 0.6 or 0.8 mm.",
            )
        spec = dict(_NOZZLE_BASE_SPECS.get(("PLA", nozzle), _NOZZLE_BASE_SPECS[("PLA", "0.4")]))
    else:
        spec = dict(spec)

    # Apply goal style adjustments safely within A1 Mini thermal & mechanical bounds
    if style_key == "quality":
        spec["vol"] = round(max(1.5, spec["vol"] * 0.78), 1)
        spec["t"] = max(190, spec["t"] - 5)
        spec["fmin"] = min(100, spec["fmin"] + 10)
        spec["sdt"] = min(15, spec["sdt"] + 2)
        spec["sds"] = max(12, spec["sds"] - 10)
    elif style_key == "speed":
        cap = 28.0 if material.startswith("PLA") else (25.0 if material == "PETG_HF" else (20.0 if material.startswith("PETG") else 15.0))
        if nozzle == "0.2":
            cap = min(cap, 5.2)
        spec["vol"] = round(min(cap, spec["vol"] * 1.12), 1)
        spec["t"] = min(280, spec["t"] + 5)
        spec["t0"] = min(275, spec["t0"] + 3)
        spec["sdt"] = max(3, spec["sdt"] - 1)
    elif style_key == "strength":
        spec["vol"] = round(max(1.5, spec["vol"] * 0.85), 1)
        spec["t"] = min(280, spec["t"] + 5)
        spec["fmin"] = max(10, spec["fmin"] - 15)
        spec["fmax"] = max(spec["fmin"] + 10, spec["fmax"] - 15)
        spec["foff"] = max(spec["foff"], 3)

    if spool_flow_ratio is not None and 0.80 <= spool_flow_ratio <= 1.15:
        spec["flow"] = round(float(spool_flow_ratio), 3)
    if spool_pa_k is not None and 0.0 <= spool_pa_k <= 0.12:
        spec["pa"] = round(float(spool_pa_k), 4)

    if material in ("PLA_CF", "PETG_CF"):
        warnings_pl.append("Wymagana dysza hartowana (Hardened Steel) — stal nierdzewna szybko się wytrze.")
        warnings_en.append("Hardened Steel nozzle required — stainless steel will wear out rapidly.")
    if material == "TPU":
        warnings_pl.append("Drukuj ze szpuli zewnętrznej (External Spool), nie z AMS Lite.")
        warnings_en.append("Feed from the External Spool holder, not AMS Lite.")
    if nozzle == "0.8":
        warnings_pl.append("Dysza 0.8 mm: podniesiono temperaturę i czas chłodzenia warstwy, aby uniknąć podwijania i matowych ścian.")
        warnings_en.append("0.8 mm nozzle: raised temperature and layer cooling time to prevent curling and dull layers.")
    elif nozzle == "0.2":
        warnings_pl.append("Dysza 0.2 mm: obniżony przepływ objętościowy i delikatna retrakcja chronią przed zatkaniem.")
        warnings_en.append("0.2 mm nozzle: reduced volumetric flow and gentle retraction prevent heat-creep clogs.")

    desired_scalars: dict[str, str] = {
        "filament_max_volumetric_speed": f"{spec['vol']:g}",
        "nozzle_temperature": str(int(spec["t"])),
        "nozzle_temperature_initial_layer": str(int(spec["t0"])),
        "textured_plate_temp": str(min(80, int(spec["bed"]))),
        "textured_plate_temp_initial_layer": str(min(80, int(spec["bed0"]))),
        "hot_plate_temp": str(min(80, int(spec["bed"]))),
        "hot_plate_temp_initial_layer": str(min(80, int(spec["bed0"]))),
        "supertack_plate_temp": str(min(80, int(spec["st"]))),
        "supertack_plate_temp_initial_layer": str(min(80, int(spec["st"]))),
        "filament_flow_ratio": f"{spec['flow']:g}",
        "fan_min_speed": str(int(spec["fmin"])),
        "fan_max_speed": str(int(spec["fmax"])),
        "overhang_fan_speed": str(int(spec["ovh"])),
        "close_fan_the_first_x_layers": str(int(spec["foff"])),
        "slow_down_layer_time": str(int(spec["sdt"])),
        "slow_down_min_speed": str(int(spec["sds"])),
        "filament_retraction_length": f"{spec['ret']:g}",
        "filament_wipe": str(int(spec["wipe"])),
        "filament_wipe_distance": f"{spec['wdist']:g}",
        "filament_z_hop": f"{spec['zhop']:g}",
        "filament_z_hop_types": str(spec["ztype"]),
        "pressure_advance": f"{spec['pa']:g}",
        "enable_pressure_advance": "1",
    }

    fields = doc["fields"]
    patch: dict[str, Any] = {}
    for fk, raw_s in desired_scalars.items():
        if fk in fields:
            patch[fk] = _match_field_shape(fields[fk], raw_s)

    base_name = re.sub(r"\s*-\s*(?:0\.[2468]\s*(?:mm|nozzle)[^-]*|SpoolPilot.*)$", "", str(doc["data"].get("name") or "")).strip()
    style_labels_pl = {"quality": "Jakość", "balanced": "Codzienny", "speed": "Szybki", "strength": "Mocny"}
    suggested_name = f"{base_name} - {nozzle} nozzle ({style_labels_pl[style_key]})"

    merged_fields = {**fields, **patch}
    audit = audit_profile("filament", doc["data"], merged_fields, target_nozzle=nozzle)

    return {
        "ok": True,
        "nozzle_mm": nozzle,
        "material": material,
        "style": style_key,
        "patch": patch,
        "suggested_name": suggested_name,
        "warnings_pl": warnings_pl,
        "warnings_en": warnings_en,
        "audit": audit,
    }


def _list_backups_for(path: Path, factory: bool) -> list[dict[str, Any]]:
    if factory or not path.parent.exists():
        return []
    prefix = path.name + "."
    items = []
    for p in sorted(path.parent.glob(f"{path.name}.*.bak"), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_symlink() or not p.is_file() or not p.name.startswith(prefix):
            continue
        try:
            st = p.stat()
            items.append({
                "filename": p.name,
                "size": st.st_size,
                "mtime": int(st.st_mtime),
            })
        except OSError:
            continue
    return items[:20]


def _snapshot(key):
    folder, name, path, factory = catalog(key)
    raw = _read(path)
    data = _json(raw)
    info = path.with_suffix(".info")
    meta = _read(info) if not factory and info.exists() else None
    digest = hashlib.sha256(raw + b"\x00" + (meta or b""))
    # Resolve exact parent and include files only. A 0.4 preset is never a substitute for 0.8.
    effective = {}
    seen = set()

    def inherit(parent):
        source = _system(folder.name, parent)
        if not source or source in seen or len(seen) >= 48:
            return
        seen.add(source)
        payload = _read(source)
        digest.update(hashlib.sha256(payload).digest())
        expand(_json(payload))

    def expand(obj):
        inherit(obj.get("inherits"))
        includes = obj.get("include", [])
        if isinstance(includes, list):
            for inc in includes:
                inherit(inc)
        effective.update(obj)

    expand(data)
    fields = {k: v for k, v in effective.items() if k not in LOCKED and (
        isinstance(v, (str, float, int)) or
        (isinstance(v, list) and v and all(isinstance(x, (str, float, int)) for x in v)))}
    if factory:
        title = name + " - SpoolPilot"
        data = {"name": title, "from": "User", "inherits": name, "is_custom_defined": "0",
                "version": eng._detect_bambu_preset_version(),
                KINDS[folder.name]: [title] if folder.name == "filament" else title}
    audit = audit_profile(folder.name, data, fields)
    result = dict(
        key=key,
        kind=folder.name,
        account=folder.parent.name,
        path=str(path) if not factory else "",
        filename=path.name,
        data=data,
        fields=fields,
        revision=digest.hexdigest(),
        factory=factory,
        audit=audit,
        backups=_list_backups_for(path, factory),
        detected_nozzle=_detect_nozzle_mm(data, fields),
        detected_material=_detect_material_family(data, fields),
        compatible_printers=data.get("compatible_printers") if isinstance(data.get("compatible_printers"), list) else [],
    )
    return result, folder, path, raw, meta


def read(key):
    return _snapshot(key)[0]


def audit_edits(key: str, changes: dict[str, Any], target_nozzle: str | None = None) -> dict[str, Any]:
    doc, _folder, _path, _raw, _meta = _snapshot(key)
    merged = dict(doc["fields"])
    for k, v in (changes or {}).items():
        if k in merged and _same_shape(merged[k], v):
            merged[k] = v
    return audit_profile(doc["kind"], doc["data"], merged, target_nozzle=target_nozzle)


def _atomic(path: Path, content: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(content)
            out.close()
            os.replace(temp, path)
        finally:
            out.close()
            temp.unlink(missing_ok=True)


def _metadata(meta, folder, base_id):
    text = (meta or b"").decode("utf-8-sig")
    old = dict(re.findall(r"^([\w]+)[ \t]*=[ \t]*(.*)$", text, re.M))
    uid = folder.parent.name if folder.parent.name.isdigit() else ""
    stamp = max(int(time.time()), int(old.get("updated_time", "0").strip() or "0") + 1)
    updates = {"sync_info": "update" if old.get("setting_id", "").strip() else "create",
               "updated_time": str(stamp)}
    for k, v in {"user_id": uid, "base_id": base_id, "setting_id": ""}.items():
        if k not in old:
            updates[k] = v
    for k, v in updates.items():
        line = f"{k} = {v}"
        if k in old:
            text = re.sub(rf"^{k}[ \t]*=.*$", lambda _: line, text, flags=re.M)
        else:
            text = text.rstrip("\r\n") + ("\n" if text else "") + line + "\n"
    return text.encode()


def _same_shape(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_same_shape(x, y) for x, y in zip(a, b))
    return not isinstance(b, str) or "\0" not in b


def _matching_nozzle_printers(account_dir: Path, nozzle_mm: str, base_compat: Any) -> list[str]:
    """Build compatible_printers list binding a filament profile specifically to `nozzle_mm` on A1 Mini (incl. custom profiles)."""
    out: list[str] = []
    stock = f"Bambu Lab A1 mini {nozzle_mm} nozzle"
    out.append(stock)
    # Preserve any matching-nozzle entries from base compatible_printers
    if isinstance(base_compat, list):
        for cp in base_compat:
            s = str(cp).strip()
            if s and re.search(rf"\b{re.escape(nozzle_mm)}\s*nozzle\b", s, re.I) and s not in out:
                out.append(s)
    # Include user's custom machine profiles for this exact nozzle in the same account folder
    mdir = account_dir / "machine"
    if mdir.is_dir() and not mdir.is_symlink():
        for jf in sorted(mdir.glob("*.json")):
            if jf.is_symlink():
                continue
            try:
                d = _json(_read(jf))
                nm = str(d.get("name") or jf.stem).strip()
                inh = str(d.get("inherits") or "").strip()
                if nm and nm not in out and (
                    re.search(rf"\b{re.escape(nozzle_mm)}\s*nozzle\b", nm, re.I)
                    or re.search(rf"\b{re.escape(nozzle_mm)}\s*nozzle\b", inh, re.I)
                ):
                    out.append(nm)
            except (ValueError, OSError):
                continue
    return out


def save(key, revision, changes):
    with _lock:
        if eng.is_bambu_studio_running():
            raise HTTPException(409, "studio_open")
        doc, folder, path, raw, meta = _snapshot(key)
        if revision != doc["revision"]:
            raise HTTPException(409, "profile_changed")
        data = doc["data"]
        for k, v in changes.items():
            if k not in doc["fields"] or not _same_shape(doc["fields"][k], v):
                raise HTTPException(422, "Invalid profile field")
            data[k] = v
        content = json.dumps(data, ensure_ascii=False, indent=4, allow_nan=False).encode()
        if not changes or len(content) > MAX_SIZE:
            raise HTTPException(422, "Invalid preset size or empty patch")
        base_id = ""
        if doc["factory"]:
            base_id = _json(raw).get("setting_id", "")
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (eng._sanitize_profile_filename(data["name"]) + ".json")
            if path.exists() or path.is_symlink() or path.with_suffix(".info").exists() or path.with_suffix(".info").is_symlink():
                raise HTTPException(409, "profile_changed")
        info = path.with_suffix(".info")
        new_info = _metadata(meta, folder, base_id)
        backup = None
        if not doc["factory"]:
            backup = path.with_name(path.name + f".{time.time_ns()}.bak")
            with backup.open("xb") as out:
                out.write(raw)
            if meta is not None:
                with backup.with_suffix(".info.bak").open("xb") as out:
                    out.write(meta)
            if _read(path) != raw or (info.exists() and _read(info) != meta) or (meta is not None and not info.exists()):
                raise HTTPException(409, "profile_changed")
        _atomic(path, content)
        try:
            _atomic(info, new_info)
        except OSError:
            if doc["factory"]:
                path.unlink()
            else:
                _atomic(path, raw)
            raise
        return dict(saved=path.name, backup=backup.name if backup else None)


def save_copy(
    key: str,
    revision: str,
    new_name: str,
    changes: dict[str, Any],
    *,
    target_nozzle: str | None = None,
) -> dict[str, Any]:
    """Create a brand-new user preset copy (optionally bound to a specific nozzle via compatible_printers)."""
    clean_name = str(new_name or "").strip()
    if not clean_name or len(clean_name) > 140:
        raise HTTPException(422, "Invalid profile name")
    with _lock:
        if eng.is_bambu_studio_running():
            raise HTTPException(409, "studio_open")
        doc, folder, _src_path, raw, _meta = _snapshot(key)
        if revision != doc["revision"]:
            raise HTTPException(409, "profile_changed")
        data = dict(doc["data"])
        for k, v in (changes or {}).items():
            if k not in doc["fields"] or not _same_shape(doc["fields"][k], v):
                raise HTTPException(422, "Invalid profile field")
            data[k] = v
        data["name"] = clean_name
        data["from"] = "User"
        data["is_custom_defined"] = "0"
        data["version"] = data.get("version") or eng._detect_bambu_preset_version()
        id_key = KINDS[folder.name]
        data[id_key] = [clean_name] if folder.name == "filament" else clean_name
        if folder.name == "filament" and target_nozzle in ("0.2", "0.4", "0.6", "0.8"):
            data["compatible_printers"] = _matching_nozzle_printers(
                folder.parent, target_nozzle, data.get("compatible_printers")
            )
        content = json.dumps(data, ensure_ascii=False, indent=4, allow_nan=False).encode()
        if len(content) > MAX_SIZE:
            raise HTTPException(422, "Invalid preset size")
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / (eng._sanitize_profile_filename(clean_name) + ".json")
        if dest.resolve().parent != folder.resolve():
            raise HTTPException(422, "Invalid profile filename")
        if dest.exists() or dest.is_symlink() or dest.with_suffix(".info").exists() or dest.with_suffix(".info").is_symlink():
            raise HTTPException(409, "profile_changed")
        base_id = _json(raw).get("setting_id", "") if doc["factory"] else ""
        info = dest.with_suffix(".info")
        new_info = _metadata(None, folder, base_id)
        _atomic(dest, content)
        try:
            _atomic(info, new_info)
        except OSError:
            dest.unlink(missing_ok=True)
            raise
        new_key = hashlib.sha256(f"{folder}\n{dest}".encode()).hexdigest()
        return dict(saved=dest.name, name=clean_name, key=new_key, compatible_printers=data.get("compatible_printers"))


def restore_backup(key: str, revision: str, backup_name: str) -> dict[str, Any]:
    """Atomically restore a previously created .bak backup for a user profile (creating a safety backup of current state first)."""
    if not isinstance(backup_name, str) or not backup_name.endswith(".bak") or re.search(r'[\\/:\x00]', backup_name):
        raise HTTPException(422, "Invalid backup filename")
    with _lock:
        if eng.is_bambu_studio_running():
            raise HTTPException(409, "studio_open")
        doc, folder, path, raw, meta = _snapshot(key)
        if doc["factory"]:
            raise HTTPException(400, "Cannot restore backup on a factory preset")
        if revision != doc["revision"]:
            raise HTTPException(409, "profile_changed")
        bak_path = path.parent / backup_name
        if (
            not backup_name.startswith(path.name + ".")
            or not bak_path.is_file()
            or bak_path.is_symlink()
            or bak_path.resolve().parent != path.parent.resolve()
        ):
            raise HTTPException(404, "Backup file not found")
        bak_raw = _read(bak_path)
        _json(bak_raw)  # Validate JSON integrity before restoring!
        safety_bak = path.with_name(path.name + f".{time.time_ns()}.bak")
        with safety_bak.open("xb") as out:
            out.write(raw)
        if meta is not None:
            with safety_bak.with_suffix(".info.bak").open("xb") as out:
                out.write(meta)
        info = path.with_suffix(".info")
        bak_info = bak_path.with_suffix(".info.bak")
        new_info = _metadata(_read(bak_info) if bak_info.is_file() and not bak_info.is_symlink() else meta, folder, "")
        _atomic(path, bak_raw)
        try:
            _atomic(info, new_info)
        except OSError:
            _atomic(path, raw)
            raise
        return dict(restored=path.name, from_backup=backup_name, safety_backup=safety_bak.name)
