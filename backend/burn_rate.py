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

    try:
        raw_extra_r = float(cfg.get("extra_reusable_spools") or 0)
        extra_reusable_spools = max(0, min(500, int(raw_extra_r))) if math.isfinite(raw_extra_r) else 0
    except (ValueError, TypeError, OverflowError):
        extra_reusable_spools = 0

    if not spools:
        return {
            "reorder_lead_days": lead_days,
            "order_now_count": 0,
            "order_soon_count": 0,
            "watch_count": 0,
            "total_spools_to_order": 0,
            "total_recommended_rolls": 0,
            "total_recommended_refills": 0,
            "total_recommended_with_spool": 0,
            "free_reusable_spools": extra_reusable_spools,
            "total_estimated_cost_pln": 0.0,
            "next_order_by_date": None,
            "bulk_bundle": {
                "min_rolls_for_discount": 4,
                "current_urgent_rolls": 0,
                "combined_30d_rolls": 0,
                "rolls_needed_for_bulk": 4,
                "qualifies_now": False,
                "qualifies_with_watch": False,
                "est_bulk_savings_pln": 0.0,
            },
            "material_demand_30d": [],
            "watch_items": [],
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

    # 1. Direct 30-day spool_usage_logs per spool (all spools incl. archived, excluding empty_spool reconciliation)
    cur_ul = await conn.execute(
        """
        SELECT ul.spool_id,
               COALESCE(NULLIF(s.material, ''), 'PLA') AS mat,
               COALESCE(SUM(ul.grams_used), 0) AS grams_30d,
               COUNT(*) AS prints_30d
        FROM spool_usage_logs ul
        LEFT JOIN spools s ON s.id = ul.spool_id
        WHERE ul.spool_id IS NOT NULL
          AND ul.grams_used > 0
          AND COALESCE(ul.source, '') != 'empty_spool'
          AND ul.created_at >= datetime('now', '-30 days')
        GROUP BY ul.spool_id
        """
    )
    direct_30d: dict[int, tuple[float, int]] = {}
    direct_by_mat: dict[str, float] = {}
    for r in await cur_ul.fetchall():
        sid_r = int(r["spool_id"])
        g_r = float(r["grams_30d"] or 0.0)
        p_r = int(r["prints_30d"] or 0)
        direct_30d[sid_r] = (g_r, p_r)
        if g_r > 0.01:
            fam_r = _norm_mat(r["mat"])
            direct_by_mat[fam_r] = direct_by_mat.get(fam_r, 0.0) + g_r

    # 2. Fallback 30-day material history from `prints`
    cur_pr = await conn.execute(
        """
        SELECT COALESCE(NULLIF(filament_type, ''), 'PLA') AS ftype,
               COALESCE(SUM(filament_grams), 0) AS grams_30d,
               COUNT(*) AS prints_30d
        FROM prints
        WHERE filament_grams > 0
          AND COALESCE(status, 'completed') NOT IN ('cancelled', 'printing', 'finalizing')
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

    # Count weights of *unattributed* participating active spools
    active_spools = [s for s in spools if not s.get("archived")]
    unattrib_weights: dict[str, float] = {}
    for sp in active_spools:
        fam = _norm_mat(sp.get("material"))
        sid_a = int(sp["id"])
        g_dir, _ = direct_30d.get(sid_a, (0.0, 0))
        if g_dir <= 0.01 and (bool(sp.get("assigned_slots")) or float(sp.get("weight_used") or 0) > 0):
            w = 1.6 if sp.get("assigned_slots") else 1.0
            unattrib_weights[fam] = unattrib_weights.get(fam, 0.0) + w

    now_utc = datetime.now(timezone.utc)
    today_date = now_utc.date()

    try:
        raw_low_val = cfg.get("low_spool_threshold_g")
        raw_low = float(raw_low_val) if (raw_low_val is not None and str(raw_low_val).strip() != "") else 100.0
        low_thresh = max(0.0, raw_low) if math.isfinite(raw_low) else 100.0
    except (ValueError, TypeError, OverflowError):
        low_thresh = 100.0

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
            # Fallback A: distribute ONLY unattributed 30-day material usage across unattributed participating spools
            fam_stats = mat_30d.get(fam)
            unattrib_g = max(0.0, (fam_stats[0] if fam_stats else 0.0) - direct_by_mat.get(fam, 0.0))
            is_participating = bool(sp.get("assigned_slots")) or float(sp.get("weight_used") or 0.0) > 0
            if fam_stats and unattrib_g > 0.5 and is_participating:
                sp_w = 1.6 if sp.get("assigned_slots") else 1.0
                tot_w = max(sp_w, unattrib_weights.get(fam, sp_w))
                share = sp_w / tot_w
                g30 = round(unattrib_g * share, 1)
                unattrib_ratio = min(1.0, unattrib_g / max(1.0, fam_stats[0]))
                p30 = max(1, int(round(fam_stats[1] * unattrib_ratio * share)))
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

    archived_reusable_bambu = 0
    try:
        cur_arch_r = await conn.execute(
            "SELECT COUNT(*) AS c FROM spools WHERE archived = 1 AND COALESCE(is_refill, 0) = 0 AND LOWER(COALESCE(brand, '')) LIKE '%bambu%'"
        )
        row_arch_r = await cur_arch_r.fetchone()
        archived_reusable_bambu = int(row_arch_r["c"] or 0) if row_arch_r else 0
    except Exception:  # noqa: BLE001 - optional fallback
        archived_reusable_bambu = 0

    return build_filament_shopping_list(
        spools,
        default_cost_kg=default_cost_kg,
        lead_days=lead_days,
        archived_reusable_spools=archived_reusable_bambu + extra_reusable_spools,
    )


def build_filament_shopping_list(
    spools: list[dict[str, Any]],
    default_cost_kg: float = 60.0,
    lead_days: int = 5,
    archived_reusable_spools: int = 0,
) -> dict[str, Any]:
    """Builds the Smart Filament Shopping List (`order_now` + `order_soon`) with roll & Refill/With-Spool split
    recommendations, watch list (15-45d), 30/60-day material demand forecast, and bulk-order bundle advisor."""
    from .db import format_spool_filament_label

    candidates: list[dict[str, Any]] = []
    watch_items: list[dict[str, Any]] = []
    mat_agg: dict[str, dict[str, Any]] = {}
    free_archived_reusable = max(0, int(archived_reusable_spools or 0))
    has_reusable_bambu_spool = free_archived_reusable > 0 or any(
        (not sp.get("archived"))
        and ("bambu" in str(sp.get("brand") or "").lower())
        and (not bool(sp.get("is_refill")))
        for sp in spools
    )

    for sp in spools:
        if sp.get("archived"):
            continue
        fc = sp.get("forecast") or {}
        st = fc.get("reorder_status") or "idle"
        gpd = float(fc.get("grams_per_day") or 0.0)
        gpw = float(fc.get("grams_per_week") or round(gpd * 7.0, 1))
        g30 = float(fc.get("grams_30d") or round(gpd * 30.0, 1))
        avail_g = float(fc.get("free_after_queue_g", sp.get("remaining_g") or 0.0))
        rem_g = float(sp.get("remaining_g") or 0.0)
        label_w = max(250.0, float(sp.get("label_weight") or 1000.0))
        roll_kg = round(label_w / 1000.0, 2)
        eff_c = sp.get("effective_cost_per_kg")
        unit_cost_kg = float(eff_c) if eff_c is not None else (float(sp["cost_per_kg"]) if sp.get("cost_per_kg") is not None else default_cost_kg)
        roll_price_pln = round(unit_cost_kg * roll_kg, 2)
        fil_label = format_spool_filament_label(sp) or f"{sp.get('material') or 'PLA'} {sp.get('color_name') or ''}".strip()

        # Aggregate 30d/60d demand & stock per material family
        fam = _norm_mat(sp.get("material"))
        m_ent = mat_agg.setdefault(
            fam,
            {
                "material": fam,
                "active_spools": 0,
                "stock_g": 0.0,
                "free_stock_g": 0.0,
                "demand_30d_g": 0.0,
                "demand_60d_g": 0.0,
                "grams_per_week": 0.0,
                "unit_cost_kg": unit_cost_kg,
            },
        )
        m_ent["active_spools"] += 1
        m_ent["stock_g"] += rem_g
        m_ent["free_stock_g"] += avail_g
        m_ent["demand_30d_g"] += g30
        m_ent["demand_60d_g"] += g30 * 2.0
        m_ent["grams_per_week"] += gpw

        days_rem = fc.get("days_remaining")
        is_bambu = "bambu" in str(sp.get("brand") or "").lower()
        refill_eligible = bool(is_bambu and (has_reusable_bambu_spool or sp.get("is_refill")))
        reserved_q = float(sp.get("reserved_queue_g") or 0.0)

        if reserved_q > rem_g and reserved_q > 0:
            reason = "queue_exceeds_stock"
        elif days_rem is not None and days_rem <= lead_days:
            reason = "runout_before_delivery"
        elif st == "order_now":
            reason = "low_stock"
        elif st == "order_soon":
            reason = "order_soon"
        else:
            reason = "plan_ahead"

        # Recommend enough rolls to cover at least 30 days of burn-rate (minimum 1 roll, max 5)
        needed_30d_g = max(label_w * 0.5, (gpd * 30.0) - avail_g)
        rec_rolls = max(1, min(5, int(math.ceil(needed_30d_g / label_w))))
        est_cost = round(rec_rolls * roll_price_pln, 2)

        entry = {
            "spool_id": int(sp["id"]),
            "brand": sp.get("brand") or "Bambu Lab",
            "material": sp.get("material") or "PLA",
            "subtype": sp.get("subtype") or "",
            "color_name": sp.get("color_name") or "",
            "filament_label": fil_label,
            "hex": sp.get("hex") or "#00AE42",
            "remaining_g": round(rem_g, 1),
            "free_after_queue_g": round(avail_g, 1),
            "reserved_queue_g": round(reserved_q, 1),
            "in_ams": bool(sp.get("assigned_slots")),
            "is_refill": bool(sp.get("is_refill")),
            "refill_eligible": refill_eligible,
            "grams_per_day": gpd,
            "grams_per_week": round(gpw, 1),
            "grams_30d": round(g30, 1),
            "days_remaining": days_rem,
            "estimated_runout_date": fc.get("estimated_runout_date"),
            "reorder_by_date": fc.get("reorder_by_date"),
            "reorder_status": st,
            "urgency_reason": reason,
            "recommended_rolls": rec_rolls,
            "recommended_refills": 0,
            "recommended_with_spool": rec_rolls,
            "roll_weight_g": int(round(label_w)),
            "unit_roll_price_pln": roll_price_pln,
            "estimated_cost_pln": est_cost,
        }

        if st in ("order_now", "order_soon"):
            candidates.append(entry)
        elif days_rem is not None and days_rem <= 45:
            watch_items.append(entry)

    candidates.sort(
        key=lambda x: (
            0 if x["reorder_status"] == "order_now" else 1,
            x["days_remaining"] if x["days_remaining"] is not None else 999,
            x["free_after_queue_g"],
        )
    )
    watch_items.sort(key=lambda x: (x["days_remaining"] if x["days_remaining"] is not None else 999, x["free_after_queue_g"]))

    # Allocate Refill vs With-Spool recommendations using the spool's own emptying reusable shell + free archived Bambu shells
    shelf_reusable_pool = free_archived_reusable
    for entry in (*candidates, *watch_items):
        rec_r = max(1, int(entry["recommended_rolls"]))
        if entry["refill_eligible"]:
            # 1st replacement roll reuses the plastic shell freed by this spool emptying; extra rolls draw from archived free shells
            own_shell = 1
            extra_needed = max(0, rec_r - own_shell)
            from_shelf = min(extra_needed, shelf_reusable_pool)
            shelf_reusable_pool -= from_shelf
            rec_refills = min(rec_r, own_shell + from_shelf)
            rec_with_spool = max(0, rec_r - rec_refills)
        else:
            rec_refills = 0
            rec_with_spool = rec_r
        entry["recommended_refills"] = rec_refills
        entry["recommended_with_spool"] = rec_with_spool

    order_now_cnt = sum(1 for c in candidates if c["reorder_status"] == "order_now")
    order_soon_cnt = sum(1 for c in candidates if c["reorder_status"] == "order_soon")
    tot_rolls = sum(int(c["recommended_rolls"]) for c in candidates)
    tot_refills = sum(int(c["recommended_refills"]) for c in candidates)
    tot_with_spool = sum(int(c["recommended_with_spool"]) for c in candidates)
    tot_pln = round(sum(float(c["estimated_cost_pln"]) for c in candidates), 2)

    # Bulk-order bundle advisor (Bambu / common EU 4+ roll bulk discount tier ~15%)
    bulk_min_rolls = 4
    combined_30d_rolls = tot_rolls + sum(int(w["recommended_rolls"]) for w in watch_items if (w["days_remaining"] or 99) <= 30)
    rolls_to_bulk = max(0, bulk_min_rolls - tot_rolls)
    est_bulk_savings_pln = round(tot_pln * 0.15, 2) if tot_rolls >= bulk_min_rolls else round(
        (tot_pln + rolls_to_bulk * default_cost_kg) * 0.15, 2
    ) if candidates else 0.0
    next_order_date = next((c["reorder_by_date"] for c in candidates if c.get("reorder_by_date")), None)

    material_demand_30d: list[dict[str, Any]] = []
    for fam, m in mat_agg.items():
        d30 = round(m["demand_30d_g"], 1)
        d60 = round(m["demand_60d_g"], 1)
        stk = round(m["stock_g"], 1)
        free_stk = round(m["free_stock_g"], 1)
        gpd_fam = d30 / 30.0 if d30 > 0 else 0.0
        runway = int(round(free_stk / gpd_fam)) if gpd_fam >= 0.15 else None
        deficit_30d = round(max(0.0, d30 - free_stk), 1)
        deficit_60d = round(max(0.0, d60 - free_stk), 1)
        rec_rolls_30 = int(math.ceil(deficit_30d / 1000.0)) if deficit_30d > 50 else 0
        rec_rolls_60 = int(math.ceil(deficit_60d / 1000.0)) if deficit_60d > 50 else 0
        material_demand_30d.append(
            {
                "material": fam,
                "active_spools": m["active_spools"],
                "stock_g": stk,
                "free_stock_g": free_stk,
                "grams_per_week": round(m["grams_per_week"], 1),
                "demand_30d_g": d30,
                "demand_60d_g": d60,
                "runway_days": runway,
                "deficit_30d_g": deficit_30d,
                "deficit_60d_g": deficit_60d,
                "recommended_rolls_30d": rec_rolls_30,
                "recommended_rolls_60d": rec_rolls_60,
                "est_cost_30d_pln": round(rec_rolls_30 * (float(m["unit_cost_kg"]) if m.get("unit_cost_kg") is not None else default_cost_kg), 2),
            }
        )
    material_demand_30d.sort(key=lambda x: (-x["demand_30d_g"], x["runway_days"] if x["runway_days"] is not None else 9999))

    return {
        "reorder_lead_days": lead_days,
        "order_now_count": order_now_cnt,
        "order_soon_count": order_soon_cnt,
        "watch_count": len(watch_items),
        "total_spools_to_order": len(candidates),
        "total_recommended_rolls": tot_rolls,
        "total_recommended_refills": tot_refills,
        "total_recommended_with_spool": tot_with_spool,
        "free_reusable_spools": free_archived_reusable,
        "total_estimated_cost_pln": tot_pln,
        "next_order_by_date": next_order_date,
        "bulk_bundle": {
            "min_rolls_for_discount": bulk_min_rolls,
            "current_urgent_rolls": tot_rolls,
            "combined_30d_rolls": combined_30d_rolls,
            "rolls_needed_for_bulk": rolls_to_bulk,
            "qualifies_now": tot_rolls >= bulk_min_rolls,
            "qualifies_with_watch": combined_30d_rolls >= bulk_min_rolls,
            "est_bulk_savings_pln": est_bulk_savings_pln,
        },
        "material_demand_30d": material_demand_30d,
        "watch_items": watch_items[:12],
        "items": candidates,
    }

