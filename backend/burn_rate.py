"""Filament Burn-Rate & Smart Reorder Forecasting Engine for BambuSpool v7.1.0 MAX.

Calculates per-spool 30-day consumption velocity (`grams_per_day`, `grams_per_week`),
remaining runway (`days_remaining`, `estimated_runout_date`, `reorder_by_date`),
actionable `reorder_status` (`order_now` | `order_soon` | `ok` | `idle`), and
a consolidated Smart Filament Shopping List with roll counts & PLN estimates.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any


_BURN_MAT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("PETG", re.compile(r"(?:^|[^A-Z0-9])PET-?G(?:[^A-Z0-9]|$)")),
    ("PCTG", re.compile(r"(?:^|[^A-Z0-9])PCTG(?:[^A-Z0-9]|$)")),
    ("TPU", re.compile(r"(?:^|[^A-Z0-9])TPU(?:[^A-Z0-9]|$)")),
    ("ASA", re.compile(r"(?:^|[^A-Z0-9])ASA(?:[^A-Z0-9]|$)")),
    ("ABS", re.compile(r"(?:^|[^A-Z0-9])ABS(?:[^A-Z0-9]|$)")),
    ("PPA", re.compile(r"(?:^|[^A-Z0-9])PPA(?:[^A-Z0-9]|$)")),
    ("PA", re.compile(r"(?:^|[^A-Z0-9])(?:PAHT|PA(?:\d+)?)(?:[^A-Z0-9]|$)")),
    ("NYLON", re.compile(r"(?:^|[^A-Z0-9])NYLON(?:[^A-Z0-9]|$)")),
    ("PVA", re.compile(r"(?:^|[^A-Z0-9])PVA(?:[^A-Z0-9]|$)")),
    ("HIPS", re.compile(r"(?:^|[^A-Z0-9])HIPS(?:[^A-Z0-9]|$)")),
    ("PC", re.compile(r"(?:^|[^A-Z0-9])PC(?:[^A-Z0-9]|$)")),
    ("PLA", re.compile(r"(?:^|[^A-Z0-9])PLA(?:[^A-Z0-9]|$)")),
]


def _norm_mat(raw: str | None) -> str:
    txt = (raw or "PLA").strip().upper()
    if not txt:
        return "PLA"
    for fam, pat in _BURN_MAT_PATTERNS:
        if pat.search(txt):
            return fam
    return txt.split()[0]


def _parse_iso_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    s = str(val).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        try:
            return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except Exception:
            return None


async def enrich_spools_with_burn_rate(
    conn: Any,
    spools: list[dict[str, Any]],
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attaches `forecast` to each spool dict in-place and returns `filament_shopping_list`."""
    cfg = settings or {}
    try:
        raw_lead = float(cfg.get("reorder_lead_days") or 5)
        lead_days = max(1, min(60, int(raw_lead))) if math.isfinite(raw_lead) else 5
    except (ValueError, TypeError, OverflowError):
        lead_days = 5
    try:
        raw_cost = float(cfg.get("default_cost_per_kg") or 60.0)
        default_cost_kg = max(1.0, raw_cost) if math.isfinite(raw_cost) else 60.0
    except (ValueError, TypeError, OverflowError):
        default_cost_kg = 60.0

    if not spools:
        return {
            "reorder_lead_days": lead_days,
            "order_now_count": 0,
            "order_soon_count": 0,
            "total_spools_to_order": 0,
            "total_recommended_rolls": 0,
            "total_estimated_cost_pln": 0.0,
            "items": [],
        }

    # Ensure queue reservation is populated even when called from endpoints like /api/spools or /api/mobile/bundle
    missing_queue_info = any("free_after_queue_g" not in sp for sp in spools)
    reserved_map: dict[int, tuple[float, int]] = {}
    if missing_queue_info:
        cur_q = await conn.execute(
            "SELECT spool_id, COALESCE(SUM(estimated_grams), 0) AS rg, COUNT(*) AS cnt "
            "FROM print_queue WHERE status = 'queued' AND spool_id IS NOT NULL GROUP BY spool_id"
        )
        reserved_map = {
            int(r["spool_id"]): (float(r["rg"] or 0.0), int(r["cnt"] or 0))
            for r in await cur_q.fetchall()
        }

    # 1. Direct 30-day spool_usage_logs per spool
    cur_ul = await conn.execute(
        """
        SELECT spool_id,
               COALESCE(SUM(grams_used), 0) AS grams_30d,
               COUNT(*) AS prints_30d
        FROM spool_usage_logs
        WHERE spool_id IS NOT NULL
          AND grams_used > 0
          AND COALESCE(status, 'completed') != 'cancelled'
          AND created_at >= datetime('now', '-30 days')
        GROUP BY spool_id
        """
    )
    direct_30d: dict[int, tuple[float, int]] = {
        int(r["spool_id"]): (float(r["grams_30d"] or 0.0), int(r["prints_30d"] or 0))
        for r in await cur_ul.fetchall()
    }

    # 2. Fallback 30-day material history from `prints`
    cur_pr = await conn.execute(
        """
        SELECT COALESCE(NULLIF(filament_type, ''), 'PLA') AS ftype,
               COALESCE(SUM(filament_grams), 0) AS grams_30d,
               COUNT(*) AS prints_30d
        FROM prints
        WHERE filament_grams > 0
          AND COALESCE(status, 'completed') NOT IN ('cancelled', 'printing')
          AND COALESCE(completed_at, started_at, created_at) >= datetime('now', '-30 days')
        GROUP BY COALESCE(NULLIF(filament_type, ''), 'PLA')
        """
    )
    mat_30d: dict[str, list[float]] = {}
    for r in await cur_pr.fetchall():
        fam = _norm_mat(r["ftype"])
        acc = mat_30d.setdefault(fam, [0.0, 0.0])
        acc[0] += float(r["grams_30d"] or 0.0)
        acc[1] += int(r["prints_30d"] or 0)

    # Count active spools per material family (weighted toward AMS-mounted or used spools)
    active_spools = [s for s in spools if not s.get("archived")]
    mat_active_weights: dict[str, float] = {}
    for sp in active_spools:
        fam = _norm_mat(sp.get("material"))
        w = 1.6 if sp.get("assigned_slots") else (1.0 if float(sp.get("weight_used") or 0) > 0 else 0.4)
        mat_active_weights[fam] = mat_active_weights.get(fam, 0.0) + w

    now_utc = datetime.now(timezone.utc)
    today_date = now_utc.date()

    try:
        raw_low = float(cfg.get("low_spool_threshold_g") or 120.0)
        low_thresh = max(10.0, raw_low) if math.isfinite(raw_low) else 120.0
    except (ValueError, TypeError, OverflowError):
        low_thresh = 120.0

    for sp in spools:
        sid = int(sp["id"])
        if "free_after_queue_g" not in sp:
            rg, qcnt = reserved_map.get(sid, (0.0, 0))
            sp["reserved_queue_g"] = round(rg, 1)
            sp["queue_jobs_count"] = qcnt
            sp["free_after_queue_g"] = round(max(0.0, float(sp.get("remaining_g") or 0.0) - rg), 1)

        avail_g = max(0.0, float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0.0)))
        fam = _norm_mat(sp.get("material"))

        g30, p30 = direct_30d.get(sid, (0.0, 0))
        source = "usage_logs_30d"

        if g30 <= 0.01 and not sp.get("archived"):
            # Fallback A: share of 30-day material family usage if spool is mounted or has been used
            fam_stats = mat_30d.get(fam)
            is_participating = bool(sp.get("assigned_slots")) or float(sp.get("weight_used") or 0.0) > 0
            if fam_stats and fam_stats[0] > 0.5 and is_participating:
                sp_w = 1.6 if sp.get("assigned_slots") else 1.0
                tot_w = max(sp_w, mat_active_weights.get(fam, 1.0))
                share = sp_w / tot_w
                g30 = round(fam_stats[0] * share, 1)
                p30 = max(1, int(round(fam_stats[1] * share)))
                source = "material_history_30d"
            elif float(sp.get("weight_used") or 0.0) > 5.0 and sp.get("last_used_at"):
                # Fallback B: recent usage timestamp within 45 days
                lu_dt = _parse_iso_dt(sp.get("last_used_at"))
                if lu_dt and (now_utc - lu_dt).total_seconds() <= 45 * 86400:
                    used_total = float(sp.get("weight_used") or 0.0)
                    g30 = round(min(used_total, used_total * 0.65), 1)
                    p30 = max(1, int(round(g30 / 35.0)))
                    source = "spool_recent_usage"

        if g30 <= 0.01:
            source = "idle"

        grams_per_day = round(g30 / 30.0, 2) if g30 > 0 else 0.0
        grams_per_week = round(grams_per_day * 7.0, 1)

        if grams_per_day >= 0.15:
            raw_days = avail_g / grams_per_day
            days_remaining: int | None = max(0, min(999, int(round(raw_days))))
            runout_dt = today_date + timedelta(days=days_remaining)
            reorder_dt = runout_dt - timedelta(days=lead_days)
            if reorder_dt < today_date:
                reorder_dt = today_date
            est_runout_str: str | None = runout_dt.strftime("%Y-%m-%d")
            reorder_by_str: str | None = reorder_dt.strftime("%Y-%m-%d")
        else:
            days_remaining = None
            est_runout_str = None
            reorder_by_str = today_date.strftime("%Y-%m-%d") if avail_g < low_thresh else None

        if sp.get("archived"):
            status = "idle"
        elif avail_g < low_thresh or (days_remaining is not None and days_remaining <= lead_days):
            status = "order_now"
            if reorder_by_str is None:
                reorder_by_str = today_date.strftime("%Y-%m-%d")
        elif days_remaining is not None and days_remaining <= max(14, lead_days + 7):
            status = "order_soon"
        elif days_remaining is not None:
            status = "ok"
        else:
            status = "idle"

        sp["forecast"] = {
            "grams_per_day": grams_per_day,
            "grams_per_week": grams_per_week,
            "prints_30d": int(p30),
            "grams_30d": round(g30, 1),
            "free_after_queue_g": round(avail_g, 1),
            "days_remaining": days_remaining,
            "estimated_runout_date": est_runout_str,
            "reorder_by_date": reorder_by_str,
            "reorder_lead_days": lead_days,
            "reorder_status": status,
            "source": source,
        }

    return build_filament_shopping_list(spools, default_cost_kg=default_cost_kg, lead_days=lead_days)


def build_filament_shopping_list(
    spools: list[dict[str, Any]],
    default_cost_kg: float = 60.0,
    lead_days: int = 5,
) -> dict[str, Any]:
    """Builds the Smart Filament Shopping List (`order_now` + `order_soon`) with roll recommendations & PLN cost."""
    candidates: list[dict[str, Any]] = []
    for sp in spools:
        if sp.get("archived"):
            continue
        fc = sp.get("forecast") or {}
        st = fc.get("reorder_status")
        if st not in ("order_now", "order_soon"):
            continue

        gpd = float(fc.get("grams_per_day") or 0.0)
        avail_g = float(fc.get("free_after_queue_g", sp.get("remaining_g") or 0.0))
        label_w = max(250.0, float(sp.get("label_weight") or 1000.0))
        roll_kg = round(label_w / 1000.0, 2)
        unit_cost_kg = float(sp.get("effective_cost_per_kg") or sp.get("cost_per_kg") or default_cost_kg)
        roll_price_pln = round(unit_cost_kg * roll_kg, 2)

        # Recommend enough rolls to cover at least 30 days of burn-rate (minimum 1 roll, max 5)
        needed_30d_g = max(label_w * 0.5, (gpd * 30.0) - avail_g)
        rec_rolls = max(1, min(5, int(math.ceil(needed_30d_g / label_w))))
        est_cost = round(rec_rolls * roll_price_pln, 2)

        candidates.append(
            {
                "spool_id": int(sp["id"]),
                "brand": sp.get("brand") or "Bambu Lab",
                "material": sp.get("material") or "PLA",
                "subtype": sp.get("subtype") or "",
                "color_name": sp.get("color_name") or "",
                "hex": sp.get("hex") or "#00AE42",
                "remaining_g": round(float(sp.get("remaining_g") or 0.0), 1),
                "free_after_queue_g": round(avail_g, 1),
                "in_ams": bool(sp.get("assigned_slots")),
                "grams_per_day": gpd,
                "days_remaining": fc.get("days_remaining"),
                "estimated_runout_date": fc.get("estimated_runout_date"),
                "reorder_by_date": fc.get("reorder_by_date"),
                "reorder_status": st,
                "recommended_rolls": rec_rolls,
                "roll_weight_g": int(round(label_w)),
                "unit_roll_price_pln": roll_price_pln,
                "estimated_cost_pln": est_cost,
            }
        )

    candidates.sort(
        key=lambda x: (
            0 if x["reorder_status"] == "order_now" else 1,
            x["days_remaining"] if x["days_remaining"] is not None else 999,
            x["free_after_queue_g"],
        )
    )

    order_now_cnt = sum(1 for c in candidates if c["reorder_status"] == "order_now")
    order_soon_cnt = sum(1 for c in candidates if c["reorder_status"] == "order_soon")
    tot_rolls = sum(int(c["recommended_rolls"]) for c in candidates)
    tot_pln = round(sum(float(c["estimated_cost_pln"]) for c in candidates), 2)

    return {
        "reorder_lead_days": lead_days,
        "order_now_count": order_now_cnt,
        "order_soon_count": order_soon_cnt,
        "total_spools_to_order": len(candidates),
        "total_recommended_rolls": tot_rolls,
        "total_estimated_cost_pln": tot_pln,
        "items": candidates,
    }
