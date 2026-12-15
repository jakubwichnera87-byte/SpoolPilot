"""Pure deep-analytics enrichment service for SpoolPilot (zero import *)."""

from __future__ import annotations

import json
import math
from typing import Any

# Standard 1.75 mm filament cross-section area in cm^2: pi * (0.0875 cm)^2 = 0.0240528 cm^2
_FILAMENT_AREA_CM2 = math.pi * (0.175 / 2.0) ** 2

_MATERIAL_DENSITY_G_CM3: dict[str, float] = {
    "PLA": 1.24,
    "PETG": 1.27,
    "ABS": 1.04,
    "ASA": 1.07,
    "TPU": 1.21,
    "PA": 1.14,
    "PA6": 1.14,
    "PA12": 1.02,
    "PC": 1.20,
    "PVA": 1.23,
    "HIPS": 1.04,
    "PCTG": 1.23,
}


def estimate_filament_meters(grams: float, material: str = "PLA") -> float:
    """Estimate 1.75 mm filament length in meters from mass (g) and base material."""
    g = max(0.0, float(grams or 0.0))
    if g <= 0.0:
        return 0.0
    base_mat = str(material or "PLA").strip().upper().split()[0]
    density = _MATERIAL_DENSITY_G_CM3.get(base_mat, 1.24)
    # volume_cm3 = g / density; length_cm = volume_cm3 / area_cm2; length_m = length_cm / 100
    length_m = (g / density) / _FILAMENT_AREA_CM2 / 100.0
    return round(length_m, 1)


def _safe_breakdown_list(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [x for x in parsed if isinstance(x, dict)]
        except Exception:
            return []
    return []


def compute_extra_analytics(
    period_rows: list[dict[str, Any]],
    active_spools: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute supplemental 3D printing statistics for the selected period rows and active spools.

    Each entry in `period_rows` is expected to have:
      - status (str)
      - filament_grams (float)
      - filament_type (str)
      - duration_seconds (int)
      - slot_breakdown_json (str | list)
      - local_day (str | None, format YYYY-MM-DD)
    Rows are expected in descending chronological order (newest first), matching prints.py.
    """
    total_grams = 0.0
    total_meters = 0.0

    # Weight distribution buckets
    size_defs = [
        ("tiny", "<20 g"),
        ("small", "20–100 g"),
        ("medium", "100–300 g"),
        ("large", "300+ g"),
    ]
    size_acc = {k: {"key": k, "label": lbl, "count": 0, "grams": 0.0} for k, lbl in size_defs}

    # Duration distribution buckets
    dur_defs = [
        ("quick", "<1 h"),
        ("short", "1–4 h"),
        ("long", "4–10 h"),
        ("marathon", "10+ h"),
    ]
    dur_acc = {k: {"key": k, "label": lbl, "count": 0, "hours": 0.0} for k, lbl in dur_defs}

    # Busiest day accumulator
    day_acc: dict[str, dict[str, Any]] = {}

    # Multicolor stats
    single_count = 0
    multi_count = 0
    max_colors = 0
    multi_colors_sum = 0

    for row in period_rows:
        g = max(0.0, float(row.get("filament_grams") or 0.0))
        dur_s = max(0, int(row.get("duration_seconds") or 0))
        mat = str(row.get("filament_type") or "PLA")
        total_grams += g
        total_meters += estimate_filament_meters(g, mat)

        # Size bucket
        if g < 20.0:
            sk = "tiny"
        elif g < 100.0:
            sk = "small"
        elif g < 300.0:
            sk = "medium"
        else:
            sk = "large"
        size_acc[sk]["count"] += 1
        size_acc[sk]["grams"] = round(size_acc[sk]["grams"] + g, 1)

        # Duration bucket
        hrs = dur_s / 3600.0
        if hrs < 1.0:
            dk = "quick"
        elif hrs < 4.0:
            dk = "short"
        elif hrs < 10.0:
            dk = "long"
        else:
            dk = "marathon"
        dur_acc[dk]["count"] += 1
        dur_acc[dk]["hours"] = round(dur_acc[dk]["hours"] + hrs, 2)

        # Busiest day
        day_key = str(row.get("local_day") or "").strip()
        if day_key:
            d_entry = day_acc.setdefault(day_key, {"day": day_key, "prints_count": 0, "grams": 0.0, "hours": 0.0})
            d_entry["prints_count"] += 1
            d_entry["grams"] = round(d_entry["grams"] + g, 1)
            d_entry["hours"] = round(d_entry["hours"] + hrs, 2)

        # Single vs multicolor detection
        bd = _safe_breakdown_list(row.get("slot_breakdown_json"))
        active_entries = [b for b in bd if float(b.get("grams") or 0.0) > 0.05]
        color_keys: set[str] = set()
        for idx, b in enumerate(active_entries):
            sid = b.get("spool_id")
            slot_key = f"{b.get('ams_id')}:{b.get('slot_id')}" if b.get("slot_id") is not None else ""
            col_key = str(b.get("color") or b.get("color_hex") or "").strip().upper()
            color_keys.add(f"sp:{sid}" if sid else (slot_key or col_key or f"idx:{idx}"))
        n_colors = max(1, len(color_keys)) if active_entries else 1
        if n_colors > max_colors:
            max_colors = n_colors
        if n_colors >= 2:
            multi_count += 1
            multi_colors_sum += n_colors
        else:
            single_count += 1

    # Consecutive completed-print success streaks (chronological oldest -> newest)
    best_ok_streak = 0
    run_ok = 0
    for row in reversed(period_rows):
        st = str(row.get("status") or "").lower()
        if st == "completed":
            run_ok += 1
            if run_ok > best_ok_streak:
                best_ok_streak = run_ok
        elif st in ("failed", "cancelled", "canceled"):
            run_ok = 0
    current_ok_streak = run_ok

    total_n = len(period_rows)
    size_buckets = []
    for k, _ in size_defs:
        item = size_acc[k]
        item["pct"] = round((item["count"] / total_n) * 100.0, 1) if total_n > 0 else 0.0
        size_buckets.append(item)

    duration_buckets = []
    for k, _ in dur_defs:
        item = dur_acc[k]
        item["pct"] = round((item["count"] / total_n) * 100.0, 1) if total_n > 0 else 0.0
        duration_buckets.append(item)

    busiest_day: dict[str, Any] | None = None
    if day_acc:
        busiest_day = max(day_acc.values(), key=lambda x: (x["grams"], x["prints_count"]))

    # Average spool fill percentage across active spools
    fill_pcts: list[float] = []
    for sp in active_spools:
        lw = float(sp.get("label_weight") or 1000.0)
        rem = max(0.0, float(sp.get("remaining_g") or 0.0))
        if lw > 0:
            fill_pcts.append(min(100.0, (rem / lw) * 100.0))
    avg_spool_fill_pct = round(sum(fill_pcts) / len(fill_pcts), 1) if fill_pcts else 0.0

    total_color_prints = single_count + multi_count
    return {
        "estimated_meters": round(total_meters, 1),
        "spool_equivalents_1kg": round(total_grams / 1000.0, 2),
        "busiest_day": busiest_day,
        "success_streaks": {
            "current_ok": current_ok_streak,
            "best_ok": best_ok_streak,
        },
        "size_buckets": size_buckets,
        "duration_buckets": duration_buckets,
        "multicolor": {
            "single_count": single_count,
            "multi_count": multi_count,
            "multi_pct": round((multi_count / total_color_prints) * 100.0, 1) if total_color_prints > 0 else 0.0,
            "max_colors": max_colors,
            "avg_colors_in_multi": round(multi_colors_sum / multi_count, 1) if multi_count > 0 else 0.0,
        },
        "avg_spool_fill_pct": avg_spool_fill_pct,
    }
