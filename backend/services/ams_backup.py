"""Backup-Aware AMS Auto-Refill runout check (inspired by Bambuddy #1762).

When an active AMS spool is projected to run low or run out during a print, this service
checks other loaded AMS slots for compatible same-material, same-subtype, same-color backup
spools so SpoolPilot can recognize Bambu Lab AMS Auto-Refill coverage instead of raising a
false red runout alarm.
"""

from __future__ import annotations

import math
import re
from typing import Any


def _norm_base_material(raw: Any) -> str:
    txt = str(raw or "").strip().upper()
    if not txt:
        return ""
    tok = re.split(r"[\s\-_/]+", txt)[0]
    return tok


def _norm_subtype(raw: Any) -> str:
    txt = str(raw or "").strip().lower()
    txt = re.sub(r"[^a-z0-9]+", "", txt)
    return txt


def _hex_to_rgb(raw: Any) -> tuple[int, int, int] | None:
    s = str(raw or "").strip().lstrip("#")
    if len(s) >= 6 and all(c in "0123456789abcdefABCDEF" for c in s[:6]):
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    return None


def _rgb_distance(hex_a: Any, hex_b: Any) -> float:
    rgb_a = _hex_to_rgb(hex_a)
    rgb_b = _hex_to_rgb(hex_b)
    if rgb_a is None or rgb_b is None:
        return 999.0
    return math.sqrt(
        (rgb_a[0] - rgb_b[0]) ** 2
        + (rgb_a[1] - rgb_b[1]) ** 2
        + (rgb_a[2] - rgb_b[2]) ** 2
    )


def _format_ams_slot_label(ams_id: int, slot_id: int) -> str:
    if 0 <= ams_id < 26:
        return f"AMS {chr(ord('A') + ams_id)}{slot_id + 1}"
    return f"Slot {ams_id}:{slot_id + 1}"


def evaluate_ams_backup_coverage(
    active_spool: dict[str, Any] | None,
    active_ams_id: int | None,
    active_slot_id: int | None,
    slots: list[dict[str, Any]],
    after_print_g: float | None,
    drift_margin_g: float = 10.0,
    color_tolerance: float = 28.0,
) -> dict[str, Any]:
    """Return compatible AMS backup spools and whether pooled filament covers the print.

    External spool slots (ams_id >= 26 or 254) never participate in AMS Auto-Refill.
    """
    empty_res: dict[str, Any] = {
        "backup_spools": [],
        "pooled_after_print_g": round(float(after_print_g), 1) if after_print_g is not None else None,
        "backup_covered": False,
    }
    if not active_spool or active_ams_id is None or active_slot_id is None:
        return empty_res
    if int(active_ams_id) < 0 or int(active_ams_id) >= 26:
        return empty_res

    act_id = active_spool.get("id")
    act_mat = _norm_base_material(active_spool.get("material"))
    act_sub = _norm_subtype(active_spool.get("subtype"))
    act_hex = active_spool.get("hex") or active_spool.get("rgba") or ""
    if not act_mat:
        return empty_res

    backups: list[dict[str, Any]] = []
    seen_spool_ids: set[int] = set()
    if isinstance(act_id, int):
        seen_spool_ids.add(act_id)

    for sl in slots or []:
        try:
            sl_ams = int(sl.get("ams_id"))
            sl_slot = int(sl.get("slot_id"))
        except (TypeError, ValueError):
            continue
        if sl_ams < 0 or sl_ams >= 26:
            continue
        if sl_ams == int(active_ams_id) and sl_slot == int(active_slot_id):
            continue

        sp = sl.get("spool")
        if not isinstance(sp, dict):
            continue
        sp_id = sp.get("id")
        if isinstance(sp_id, int) and sp_id in seen_spool_ids:
            continue

        rem_g = max(0.0, float(sp.get("remaining_g") or 0.0))
        if rem_g < 5.0:
            continue

        sp_mat = _norm_base_material(sp.get("material"))
        if sp_mat != act_mat:
            continue

        sp_sub = _norm_subtype(sp.get("subtype"))
        if act_sub and sp_sub and sp_sub != act_sub:
            continue

        sp_hex = sp.get("hex") or sp.get("rgba") or ""
        if _rgb_distance(act_hex, sp_hex) > color_tolerance:
            continue

        if isinstance(sp_id, int):
            seen_spool_ids.add(sp_id)

        label_parts = [
            str(sp.get("material") or "").strip(),
            str(sp.get("subtype") or "").strip(),
            str(sp.get("color_name") or "").strip(),
        ]
        sp_label = " ".join(p for p in label_parts if p) or f"Spool #{sp_id}"
        clean_hex = f"#{str(sp_hex).lstrip('#')[:6]}" if _hex_to_rgb(sp_hex) else ""

        backups.append(
            {
                "slot_label": str(sl.get("label") or sl.get("title") or _format_ams_slot_label(sl_ams, sl_slot)),
                "ams_id": sl_ams,
                "slot_id": sl_slot,
                "spool_id": int(sp_id) if isinstance(sp_id, int) else 0,
                "spool_label": sp_label,
                "remaining_g": round(rem_g, 1),
                "hex": clean_hex,
            }
        )

    backups.sort(key=lambda b: (-float(b["remaining_g"]), int(b["ams_id"]), int(b["slot_id"])))
    pooled_backup_g = sum(float(b["remaining_g"]) for b in backups)

    if after_print_g is None:
        return {
            "backup_spools": backups,
            "pooled_after_print_g": None,
            "backup_covered": False,
        }

    pooled_after = round(float(after_print_g) + pooled_backup_g, 1)
    needs_backup = float(after_print_g) < float(drift_margin_g)
    covered = bool(backups and needs_backup and pooled_after >= float(drift_margin_g))
    return {
        "backup_spools": backups,
        "pooled_after_print_g": pooled_after,
        "backup_covered": covered,
    }
