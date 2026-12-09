#!/usr/bin/env python3
"""Regenerate `android/assets/www/gcode_studio_offline.js` directly from `backend/gcode_studio/`."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.gcode_studio import calibration_towers as cal_towers
from backend.gcode_studio import engine as eng
from backend.gcode_studio import gcode_reference as gref
from backend.gcode_studio import i18n_en
from backend.gcode_studio import melodies as mel
from backend.gcode_studio import melody_composer as mcomp
from backend.gcode_studio import official_bambu_specs as official_specs
from backend.gcode_studio import router as gs_router
from backend.gcode_studio import wizard_engine as wiz


def build_offline_payload() -> dict:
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
    return {
        "official_bambu_source": official_specs.OFFICIAL_BAMBU_SOURCE,
        "categories": gs_router.CATEGORIES_ORDER,
        "filament_subgroups": gs_router.FILAMENT_SUBGROUPS,
        "presets": presets_out,
        "process_profiles": process_out,
        "filament_profiles": filaments_out,
        "melodies": melodies_out,
        "wizard_melody_options": wiz.WIZARD_MELODY_OPTIONS,
        "wizard_templates": {k: asdict(v) for k, v in wiz.WIZARD_TEMPLATES.items()},
        "wizard_default": asdict(wiz.WizardConfig()),
        "available_printers": [
            f"{m} {nz} nozzle"
            for m in eng._ALL_BAMBU_COMPAT_BASES
            for nz in ("0.4", "0.2", "0.6", "0.8")
        ],
        "gcode_reference": gref.BAMBU_GCODE_REFERENCE,
        "rtttl_presets": mcomp.RTTTL_STARTER_PRESETS,
        "tower_modes": cal_towers.TOWER_MODES,
    }


def main() -> int:
    payload = build_offline_payload()
    out_file = REPO_ROOT / "android" / "assets" / "www" / "gcode_studio_offline.js"
    out_file.write_text(
        "window.GCODE_STUDIO_OFFLINE = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_file} ({out_file.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
