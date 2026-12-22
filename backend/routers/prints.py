"""SpoolPilot API router: prints."""

from __future__ import annotations

from fastapi import APIRouter

from ..bambu_cloud import weighed_after_print
from ..core import *  # noqa: F401, F403
from ..services.analytics_extra import compute_extra_analytics

router = APIRouter()


@router.get("/api/analytics")
async def get_analytics(days: int = Query(0, ge=0, le=3650)):
    conn = await get_db()
    try:
        spools_lookup = await _load_spools_lookup(conn)
        period_clause = ""
        period_params: tuple[Any, ...] = ()
        if days > 0:
            period_clause = " AND COALESCE(completed_at, started_at, created_at) >= datetime('now', ?)"
            period_params = (f"-{int(days)} days",)

        ul_join_clause = " AND ul.created_at >= datetime('now', ?)" if days > 0 else ""
        cur_sp = await conn.execute(
            f"""
            SELECT s.id, s.brand, s.material, s.subtype, s.color_name, s.rgba,
                   ROUND(COALESCE(s.weight_used, 0.0), 1) AS grams_used,
                   ROUND(COALESCE(SUM(ul.grams_used), 0.0), 1) AS logged_grams_used,
                   ROUND(COALESCE(SUM(ul.cost_pln), 0), 2) AS cost_pln,
                   COUNT(ul.id) AS prints_count
            FROM spools s
            LEFT JOIN spool_usage_logs ul ON ul.spool_id = s.id{ul_join_clause}
            GROUP BY s.id
            ORDER BY {"logged_grams_used DESC, grams_used DESC" if days > 0 else "grams_used DESC"}
            """,
            period_params,
        )
        by_spool = [
            {**dict(r), "hex": hex6(r["rgba"]), "filament_label": format_spool_filament_label(r)}
            for r in await cur_sp.fetchall()
        ]

        # Last 14 days daily grams & count. Timestamps are stored in UTC; group by the user's LOCAL calendar day/month,
        # otherwise a print finished at 00:30 local time is counted on the previous day (or month).
        daily_win = 13 if days == 0 else max(6, min(29, int(days) - 1))
        cur_daily = await conn.execute(
            """
            SELECT substr(COALESCE(datetime(COALESCE(completed_at, started_at, created_at), 'localtime'), COALESCE(completed_at, started_at, created_at)), 1, 10) AS day,
                   ROUND(COALESCE(SUM(COALESCE(filament_grams, 0)), 0), 1) AS grams,
                   ROUND(COALESCE(SUM(COALESCE(cost_pln, 0)), 0), 2) AS filament_pln,
                   ROUND(COALESCE(SUM(COALESCE(energy_cost_pln, 0)), 0), 2) AS energy_pln,
                   COUNT(*) AS prints_count
            FROM prints
            WHERE status NOT IN ('printing', 'finalizing')
              AND substr(COALESCE(datetime(COALESCE(completed_at, started_at, created_at), 'localtime'), COALESCE(completed_at, started_at, created_at)), 1, 10) >= date('now', 'localtime', ?)
            GROUP BY day
            ORDER BY day ASC
            """,
            (f"-{daily_win} days",),
        )
        daily_14d = [dict(r) for r in await cur_daily.fetchall()]

        # Monthly summary (with completed/failed/cancelled counts, combined cost & success rate %)
        cur_mon = await conn.execute(
            """
            SELECT substr(COALESCE(datetime(COALESCE(completed_at, started_at, created_at), 'localtime'), COALESCE(completed_at, started_at, created_at)), 1, 7) AS month,
                   COUNT(*) AS prints_count,
                   SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS ok_cnt,
                   SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS fail_cnt,
                   SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancel_cnt,
                   ROUND(COALESCE(SUM(COALESCE(filament_grams, 0)), 0), 1) AS grams,
                   ROUND(COALESCE(SUM(COALESCE(cost_pln, 0)), 0), 2) AS filament_pln,
                   ROUND(COALESCE(SUM(COALESCE(energy_cost_pln, 0)), 0), 2) AS energy_pln,
                   ROUND(COALESCE(SUM(COALESCE(energy_kwh, 0)), 0), 2) AS energy_kwh,
                   ROUND(COALESCE(SUM(COALESCE(duration_seconds, 0)), 0) / 3600.0, 1) AS hours
            FROM prints
            WHERE status NOT IN ('printing', 'finalizing')
            GROUP BY month
            ORDER BY month DESC
            LIMIT 12
            """
        )
        monthly = []
        for r in await cur_mon.fetchall():
            d = dict(r)
            cnt = int(d.get("prints_count") or 0)
            ok_m = int(d.get("ok_cnt") or 0)
            d["ok_cnt"] = ok_m
            d["fail_cnt"] = int(d.get("fail_cnt") or 0)
            d["cancel_cnt"] = int(d.get("cancel_cnt") or 0)
            d["total_cost_pln"] = round(float(d.get("filament_pln") or 0.0) + float(d.get("energy_pln") or 0.0), 2)
            d["success_rate_pct"] = round((ok_m / cnt) * 100.0, 1) if cnt > 0 else 100.0
            monthly.append(d)

        cur_tot = await conn.execute(
            f"""
            SELECT COUNT(*) AS total_finished,
                   SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS ok_cnt,
                   SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS fail_cnt,
                   SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancel_cnt,
                   ROUND(SUM(COALESCE(filament_grams, 0)), 1) AS total_grams,
                   ROUND(SUM(COALESCE(duration_seconds, 0)) / 3600.0, 2) AS total_hours,
                   ROUND(AVG(CASE WHEN filament_grams > 0 THEN filament_grams END), 1) AS avg_grams,
                   ROUND(AVG(CASE WHEN duration_seconds > 0 THEN duration_seconds END) / 60.0, 0) AS avg_minutes,
                   ROUND(SUM(COALESCE(cost_pln, 0)), 2) AS fil_pln,
                   ROUND(SUM(COALESCE(energy_cost_pln, 0)), 2) AS en_pln,
                   ROUND(SUM(COALESCE(energy_kwh, 0)), 2) AS en_kwh
            FROM prints
            WHERE status NOT IN ('printing', 'finalizing')
              {period_clause}
            """,
            period_params,
        )
        tot = await cur_tot.fetchone()
        fin = int(tot["total_finished"] or 0)
        ok_cnt = int(tot["ok_cnt"] or 0)
        fail_cnt = int(tot["fail_cnt"] or 0)
        cancel_cnt = int(tot["cancel_cnt"] or 0)
        total_grams = float(tot["total_grams"] or 0.0)
        total_hours = float(tot["total_hours"] or 0.0)
        fil_pln = float(tot["fil_pln"] or 0.0)
        en_pln = float(tot["en_pln"] or 0.0)
        comb_pln = round(fil_pln + en_pln, 2)
        success_rate = round((ok_cnt / fin) * 100.0, 1) if fin > 0 else 100.0

        # Deep print analytics (by_color with full PLA Matte Ash Gray label, weekday/hour rhythm, streaks, records)
        cur_all_p = await conn.execute(
            """
            SELECT id, title, status, filament_grams, filament_type, filament_color,
                   cost_pln, energy_cost_pln, duration_seconds, slot_breakdown_json,
                   COALESCE(completed_at, started_at, created_at) AS ts
            FROM prints
            WHERE status NOT IN ('printing', 'finalizing')
            ORDER BY COALESCE(completed_at, started_at, created_at) DESC
            LIMIT 2000
            """
        )
        all_rows = await cur_all_p.fetchall()
        now_utc = datetime.now(timezone.utc)
        cutoff_dt = (now_utc - timedelta(days=days)) if days > 0 else None
        prev_cutoff_dt = (now_utc - timedelta(days=days * 2)) if days > 0 else None

        by_color_map: dict[str, dict[str, Any]] = {}
        by_material_map: dict[str, dict[str, Any]] = {}
        by_weekday = [0, 0, 0, 0, 0, 0, 0]
        by_weekday_grams = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        by_hour_blocks = [0, 0, 0, 0]  # 0-6, 6-12, 12-18, 18-24
        heatmap_7x4 = [[0, 0, 0, 0] for _ in range(7)]
        heatmap_7x4_grams = [[0.0, 0.0, 0.0, 0.0] for _ in range(7)]
        active_days_set: set[str] = set()
        all_days_ordinals: set[int] = set()
        longest_rec: dict[str, Any] | None = None
        heaviest_rec: dict[str, Any] | None = None
        costliest_rec: dict[str, Any] | None = None
        fastest_rec: dict[str, Any] | None = None
        economical_rec: dict[str, Any] | None = None
        title_counts: dict[str, dict[str, Any]] = {}
        prev_grams = 0.0
        earliest_in_period: datetime | None = None
        dt_30d = now_utc - timedelta(days=30)
        dt_60d = now_utc - timedelta(days=60)
        cur_30d_grams = 0.0
        prev_30d_grams = 0.0
        cur_30d_prints = 0
        prev_30d_prints = 0
        cur_30d_cost_pln = 0.0
        prev_30d_cost_pln = 0.0
        cur_30d_hours = 0.0
        prev_30d_hours = 0.0

        # Build canonical color-bucket matcher so bare/hex-only historical entries (e.g. "PETG", "PETG (#000000)",
        # "PLA (#000000)") automatically merge into the matching spool ("PETG Basic Black", "PLA Basic Black", etc.)
        # instead of fragmenting "Most Used Colors" into duplicate rows.
        def _norm_hex6(raw_hx: Any) -> str:
            s = str(raw_hx or "").strip().lstrip("#").upper()
            if len(s) == 8 and all(c in "0123456789ABCDEF" for c in s):
                s = s[:6]
            if len(s) == 3 and all(c in "0123456789ABCDEF" for c in s):
                s = "".join(c * 2 for c in s)
            if len(s) == 6 and all(c in "0123456789ABCDEF" for c in s):
                return f"#{s}"
            return ""

        def _hex_rgb(hx6: str) -> tuple[int, int, int] | None:
            if not hx6 or len(hx6) != 7 or not hx6.startswith("#"):
                return None
            try:
                return (int(hx6[1:3], 16), int(hx6[3:5], 16), int(hx6[5:7], 16))
            except ValueError:
                return None

        def _rgb_dist(h1: str, h2: str) -> float:
            c1, c2 = _hex_rgb(h1), _hex_rgb(h2)
            if c1 is None or c2 is None:
                return 999.0
            return ((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2) ** 0.5

        def _base_mat(raw_m: Any) -> str:
            s = re.sub(r"\s*\(#?[0-9A-Fa-f]{3,8}\)\s*", " ", str(raw_m or "")).strip()
            tok = re.split(r"[\s\-_/]+", s)[0].upper() if s else ""
            return tok or "PLA"

        _GENERIC_SUBTYPES = {"BASIC", "MATTE", "SILK", "HF", "CF", "GF", "PRO", "PLUS", "PLA+", "TOUGH", "SPARKLE", "METAL", "MARBLE", "WOOD", "GLOW", "AERO", "SUPPORT", "TRANSPARENT", "TRANSLUCENT"}

        def _is_generic_color_label(lbl_str: str, mat_base: str) -> bool:
            s = re.sub(r"\s*\(#?[0-9A-Fa-f]{3,8}\)\s*", " ", lbl_str or "").strip()
            s = re.sub(r"#?[0-9A-Fa-f]{6,8}\b", "", s).strip(" -–—:/()")
            if not s or s == "?":
                return True
            toks = [t.upper() for t in re.split(r"[\s\-_/]+", s) if t]
            if not toks:
                return True
            if len(toks) == 1 and (toks[0] == mat_base or toks[0] in ("PLA", "PETG", "ABS", "ASA", "TPU", "PC", "PA", "PA6", "PA12", "PVA", "HIPS", "PCTG", "PET")):
                return True
            if len(toks) == 2 and toks[0] == mat_base and toks[1] in _GENERIC_SUBTYPES:
                return True
            return False

        def _default_color_for_hex(hx6: str) -> str:
            rgb = _hex_rgb(hx6)
            if rgb is None:
                return ""
            r, g, b = rgb
            mx, mn = max(r, g, b), min(r, g, b)
            if mx <= 42:
                return "Basic Black"
            if mn >= 232:
                return "Basic White"
            if (mx - mn) <= 18 and 95 <= mx <= 195:
                return "Basic Gray"
            return ""

        # Collect inventory spool candidates for generic label resolution
        spool_color_cands: list[dict[str, Any]] = []
        for sp_row in spools_lookup.values():
            sp_lbl = format_spool_filament_label(sp_row)
            sp_mat = _base_mat(sp_row.get("material"))
            sp_hx = _norm_hex6(sp_row.get("hex") or sp_row.get("rgba"))
            if sp_lbl and sp_hx and not _is_generic_color_label(sp_lbl, sp_mat):
                spool_color_cands.append(
                    {
                        "name": sp_lbl,
                        "mat": sp_mat,
                        "hex": sp_hx,
                        "archived": bool(sp_row.get("archived")),
                        "is_basic": "basic" in str(sp_row.get("subtype") or sp_lbl).lower(),
                        "used_g": float(sp_row.get("weight_used") or 0.0),
                    }
                )

        raw_color_items: list[dict[str, Any]] = []
        named_history_cands: list[dict[str, Any]] = []
        period_extra_rows: list[dict[str, Any]] = []
        ts_cache: dict[str, tuple[datetime, datetime] | None] = {}

        for pr_row in all_rows:
            ts_raw = pr_row["ts"]
            if ts_raw:
                ts_s = str(ts_raw)
                cached_ts = ts_cache.get(ts_s)
                if cached_ts is None and ts_s not in ts_cache:
                    dt_parsed = parse_iso(ts_s)
                    cached_ts = (dt_parsed, dt_parsed.astimezone()) if dt_parsed is not None else None
                    ts_cache[ts_s] = cached_ts
                if cached_ts is not None:
                    dt_p, local_dt = cached_ts
                    all_days_ordinals.add(local_dt.date().toordinal())
                else:
                    dt_p = None
                    local_dt = None
            else:
                dt_p = None
                local_dt = None

            g_val = float(pr_row["filament_grams"] or 0.0)
            dur_s_all = int(pr_row["duration_seconds"] or 0)
            tot_c_all = round(float(pr_row["cost_pln"] or 0.0) + float(pr_row["energy_cost_pln"] or 0.0), 2)
            if dt_p is not None:
                if dt_p >= dt_30d:
                    cur_30d_grams += g_val
                    cur_30d_prints += 1
                    cur_30d_cost_pln += tot_c_all
                    cur_30d_hours += dur_s_all / 3600.0
                elif dt_p >= dt_60d:
                    prev_30d_grams += g_val
                    prev_30d_prints += 1
                    prev_30d_cost_pln += tot_c_all
                    prev_30d_hours += dur_s_all / 3600.0

            if cutoff_dt is not None and (dt_p is None or dt_p < cutoff_dt):
                if dt_p is not None and prev_cutoff_dt is not None and dt_p >= prev_cutoff_dt:
                    prev_grams += g_val
                continue

            if dt_p is not None and (earliest_in_period is None or dt_p < earliest_in_period):
                earliest_in_period = dt_p

            local_day_str = local_dt.strftime("%Y-%m-%d") if local_dt is not None else None
            period_extra_rows.append(
                {
                    "status": pr_row["status"],
                    "filament_grams": g_val,
                    "filament_type": pr_row["filament_type"],
                    "duration_seconds": dur_s_all,
                    "slot_breakdown_json": pr_row["slot_breakdown_json"],
                    "local_day": local_day_str,
                }
            )

            if local_dt is not None:
                wd = local_dt.weekday()
                hb = min(3, local_dt.hour // 6)
                by_weekday[wd] += 1
                by_weekday_grams[wd] = round(by_weekday_grams[wd] + g_val, 1)
                by_hour_blocks[hb] += 1
                heatmap_7x4[wd][hb] += 1
                heatmap_7x4_grams[wd][hb] = round(heatmap_7x4_grams[wd][hb] + g_val, 1)
                active_days_set.add(local_day_str or local_dt.strftime("%Y-%m-%d"))

            dur_s = dur_s_all
            tot_c = tot_c_all
            p_title = str(pr_row["title"] or "").strip() or f"#{pr_row['id']}"
            if dur_s > 0 and (longest_rec is None or dur_s > longest_rec["duration_seconds"]):
                longest_rec = {"id": int(pr_row["id"]), "title": p_title, "duration_seconds": dur_s}
            if g_val > 0 and (heaviest_rec is None or g_val > heaviest_rec["grams"]):
                heaviest_rec = {"id": int(pr_row["id"]), "title": p_title, "grams": round(g_val, 1)}
            if tot_c > 0 and (costliest_rec is None or tot_c > costliest_rec["total_cost_pln"]):
                costliest_rec = {"id": int(pr_row["id"]), "title": p_title, "total_cost_pln": tot_c}
            if dur_s >= 600 and g_val >= 5.0 and str(pr_row["status"] or "").lower() == "completed":
                gph = round(g_val / (dur_s / 3600.0), 1)
                if fastest_rec is None or gph > fastest_rec["grams_per_hour"]:
                    fastest_rec = {
                        "id": int(pr_row["id"]),
                        "title": p_title,
                        "grams_per_hour": gph,
                        "grams": round(g_val, 1),
                        "duration_seconds": dur_s,
                    }
            if g_val >= 10.0 and tot_c > 0 and str(pr_row["status"] or "").lower() == "completed":
                cpg = round(tot_c / g_val, 4)
                if economical_rec is None or cpg < economical_rec["cost_per_gram_pln"]:
                    economical_rec = {
                        "id": int(pr_row["id"]),
                        "title": p_title,
                        "cost_per_gram_pln": round(cpg, 3),
                        "grams": round(g_val, 1),
                        "total_cost_pln": tot_c,
                    }

            norm_t = re.sub(r"\s+", " ", p_title).strip()
            tk = norm_t.lower()
            tc = title_counts.setdefault(tk, {"title": norm_t, "count": 0, "grams": 0.0})
            tc["count"] += 1
            tc["grams"] = round(tc["grams"] + g_val, 1)

            raw_bd_list = _json_or(pr_row["slot_breakdown_json"], [])
            if not isinstance(raw_bd_list, list):
                raw_bd_list = []
            bd_list = [
                _enrich_breakdown_entry(b, spools_lookup, infer_hex_color_names=False)
                for b in raw_bd_list
                if isinstance(b, dict) and float(b.get("grams") or 0) > 0
            ]
            is_ok_print = str(pr_row["status"] or "").lower() == "completed"
            mats_in_print: set[str] = set()
            if bd_list:
                for b in bd_list:
                    bg = float(b.get("grams") or 0.0)
                    bc = float(b.get("cost_pln") or 0.0)
                    lbl_raw = str(b.get("filament_label") or b.get("spool_name") or b.get("filament_type") or b.get("material") or pr_row["filament_type"] or "PLA").strip()
                    lbl_raw = re.sub(r"^Bambu Lab\s+", "", lbl_raw, flags=re.IGNORECASE).strip()
                    m_hx = re.search(r"#([0-9A-Fa-f]{6,8})\b", lbl_raw)
                    hx = _norm_hex6(b.get("color") or (m_hx.group(1) if m_hx else "") or pr_row["filament_color"]) or hex6(b.get("color") or pr_row["filament_color"] or "#00AE42")
                    m_name = _base_mat(b.get("filament_type") or b.get("material") or pr_row["filament_type"] or "PLA")
                    raw_color_items.append({"lbl": lbl_raw, "mat": m_name, "hex": hx, "grams": bg, "cost": bc, "has_spool": b.get("spool_id") is not None})
                    if not _is_generic_color_label(lbl_raw, m_name):
                        named_history_cands.append({"name": lbl_raw, "mat": m_name, "hex": hx, "is_basic": "basic" in lbl_raw.lower(), "grams": bg})

                    me = by_material_map.setdefault(
                        m_name,
                        {"material": m_name, "count": 0, "completed_count": 0, "grams": 0.0, "cost_pln": 0.0},
                    )
                    me["grams"] = round(me["grams"] + bg, 1)
                    me["cost_pln"] = round(me["cost_pln"] + bc, 2)
                    mats_in_print.add(m_name)
            elif g_val > 0:
                m_name = _base_mat(pr_row["filament_type"] or "PLA")
                hx = _norm_hex6(pr_row["filament_color"]) or hex6(pr_row["filament_color"] or "#00AE42")
                raw_color_items.append({"lbl": m_name, "mat": m_name, "hex": hx, "grams": g_val, "cost": float(pr_row["cost_pln"] or 0.0), "has_spool": False})

                me = by_material_map.setdefault(
                    m_name,
                    {"material": m_name, "count": 0, "completed_count": 0, "grams": 0.0, "cost_pln": 0.0},
                )
                me["grams"] = round(me["grams"] + g_val, 1)
                me["cost_pln"] = round(me["cost_pln"] + float(pr_row["cost_pln"] or 0.0), 2)
                mats_in_print.add(m_name)
            for m_seen in mats_in_print:
                by_material_map[m_seen]["count"] += 1
                if is_ok_print:
                    by_material_map[m_seen]["completed_count"] += 1

        # Aggregate named history candidates by canonical name
        hist_named_agg: dict[str, dict[str, Any]] = {}
        for nc in named_history_cands:
            nk = nc["name"].lower()
            cur_h = hist_named_agg.setdefault(nk, {**nc, "grams": 0.0})
            cur_h["grams"] += nc["grams"]
        hist_cands_list = list(hist_named_agg.values())

        color_res_cache: dict[tuple[str, str, str], tuple[str, str]] = {}

        def _resolve_color_label(item: dict[str, Any]) -> tuple[str, str]:
            lbl = item["lbl"]
            mat = item["mat"]
            hx = item["hex"]
            ck_res = (lbl, mat, hx)
            cached_res = color_res_cache.get(ck_res)
            if cached_res is not None:
                return cached_res
            if _is_generic_color_label(lbl, mat):
                # 1. Best matching spool in user's inventory (same base material, RGB dist <= 45; Basic preferred on tie)
                best_sp = None
                best_sp_score: tuple[float, int, int, float] | None = None
                for sc in spool_color_cands:
                    if sc["mat"] != mat:
                        continue
                    dist = _rgb_dist(hx, sc["hex"])
                    if dist > 45.0:
                        continue
                    score = (0.0 if dist <= 12.0 else dist, 1 if sc["archived"] else 0, 0 if sc["is_basic"] else 1, -sc["used_g"])
                    if best_sp_score is None or score < best_sp_score:
                        best_sp_score = score
                        best_sp = sc
                if best_sp is not None:
                    res_pair = (best_sp["name"], best_sp["hex"])
                    color_res_cache[ck_res] = res_pair
                    return res_pair
                # 2. Best matching named filament already present in print history
                best_h = None
                best_h_score: tuple[float, int, float] | None = None
                for hc in hist_cands_list:
                    if hc["mat"] != mat:
                        continue
                    dist = _rgb_dist(hx, hc["hex"])
                    if dist > 45.0:
                        continue
                    score_h = (0.0 if dist <= 12.0 else dist, 0 if hc["is_basic"] else 1, -hc["grams"])
                    if best_h_score is None or score_h < best_h_score:
                        best_h_score = score_h
                        best_h = hc
                if best_h is not None:
                    res_pair = (best_h["name"], best_h["hex"])
                    color_res_cache[ck_res] = res_pair
                    return res_pair
                # 3. Clean standard colour fallback (e.g. #000000 -> "PLA Basic Black", #FFFFFF -> "PLA Basic White")
                def_col = _default_color_for_hex(hx)
                if def_col:
                    res_pair = (f"{mat} {def_col}", hx)
                    color_res_cache[ck_res] = res_pair
                    return res_pair
                res_pair = (mat, hx)
                color_res_cache[ck_res] = res_pair
                return res_pair
            # Strip trailing raw hex tag if a real name is already present
            clean_lbl = re.sub(r"\s*\(#?[0-9A-Fa-f]{6,8}\)\s*$", "", lbl).strip() or mat
            res_pair = (clean_lbl, hx)
            color_res_cache[ck_res] = res_pair
            return res_pair

        for item in raw_color_items:
            canon_lbl, canon_hx = _resolve_color_label(item)
            ckey = canon_lbl.lower()
            ce = by_color_map.setdefault(
                ckey,
                {"name": canon_lbl, "hex": canon_hx, "grams": 0.0, "cost_pln": 0.0, "prints_count": 0},
            )
            ce["grams"] = round(ce["grams"] + item["grams"], 1)
            ce["cost_pln"] = round(ce["cost_pln"] + item["cost"], 2)
            ce["prints_count"] += 1

        by_material = []
        for me in sorted(by_material_map.values(), key=lambda x: -x["grams"]):
            cnt_m = int(me["count"] or 0)
            okc_m = int(me["completed_count"] or 0)
            me["success_rate_pct"] = round((okc_m / cnt_m) * 100.0, 1) if cnt_m > 0 else 100.0
            by_material.append(me)

        by_color = sorted(by_color_map.values(), key=lambda x: -x["grams"])[:12]
        top_repeated = sorted(
            [v for v in title_counts.values() if v["count"] >= 2],
            key=lambda x: (-x["count"], -x["grams"]),
        )[:5]

        # Streaks across all history
        sorted_ords = sorted(all_days_ordinals)
        best_streak = 0
        run_streak = 0
        prev_ord: int | None = None
        for od in sorted_ords:
            run_streak = (run_streak + 1) if (prev_ord is not None and od == prev_ord + 1) else 1
            if run_streak > best_streak:
                best_streak = run_streak
            prev_ord = od
        today_ord = datetime.now().date().toordinal()
        cur_ord = today_ord if today_ord in all_days_ordinals else ((today_ord - 1) if (today_ord - 1) in all_days_ordinals else None)
        cur_streak = 0
        while cur_ord is not None and cur_ord in all_days_ordinals:
            cur_streak += 1
            cur_ord -= 1

        span_days = float(days) if days > 0 else (
            max(1.0, (now_utc - earliest_in_period).total_seconds() / 86400.0) if earliest_in_period else 1.0
        )
        grams_per_week = round((total_grams / span_days) * 7.0, 1) if total_grams > 0 else 0.0
        trend_pct = (
            int(round(((total_grams - prev_grams) / prev_grams) * 100.0))
            if (days > 0 and prev_grams > 0.5)
            else None
        )

        all_spools_an, _, settings_an, shopping_list_an = await _load_serialized_spools(
            conn, include_archived=True, return_shopping_list=True
        )
        active_sp_an = [s for s in all_spools_an if not s.get("archived")]
        waste = await _compute_waste_summary(conn, days=days)
        low_thr_an = _float_set(settings_an, "low_spool_threshold_g", 100.0)
        def_cost_an = _float_set(settings_an, "default_cost_per_kg", 60.0)
        stock_g_tot = round(sum(float(s.get("remaining_g") or 0.0) for s in active_sp_an), 1)
        def _spool_unit_cost(sp_d: dict[str, Any]) -> float:
            if sp_d.get("effective_cost_per_kg") is not None:
                return float(sp_d["effective_cost_per_kg"])
            if sp_d.get("cost_per_kg") is not None:
                return float(sp_d["cost_per_kg"])
            return def_cost_an

        stock_val_tot = round(
            sum((float(s.get("remaining_g") or 0.0) / 1000.0) * _spool_unit_cost(s) for s in active_sp_an),
            2,
        )
        low_cnt_an = sum(1 for s in active_sp_an if float(s.get("remaining_g") or 0.0) < low_thr_an)
        wet_cnt_an = sum(1 for s in active_sp_an if (s.get("drying") or {}).get("needs_drying"))
        refill_cnt_an = sum(1 for s in active_sp_an if s.get("is_refill"))
        runway_weeks = round(stock_g_tot / grams_per_week, 1) if grams_per_week >= 1.0 else None

        dry_where = " WHERE dried_at >= datetime('now', ?)" if days > 0 else ""
        cur_dry_st = await conn.execute(
            f"SELECT COUNT(*) AS cnt, ROUND(COALESCE(SUM(duration_hours), 0), 1) AS hrs, MAX(dried_at) AS last_at FROM spool_drying_logs{dry_where}",
            period_params,
        )
        dry_st_row = await cur_dry_st.fetchone()

        # Brand leaderboard & Inventory valuation
        by_spool_period_map = {int(bs["id"]): bs for bs in by_spool}
        brand_map: dict[str, dict[str, Any]] = {}
        cheapest_sp: dict[str, Any] | None = None
        priciest_sp: dict[str, Any] | None = None
        for sp_d in all_spools_an:
            bname = (str(sp_d.get("brand") or "").strip() or "Generic")
            bk = bname.lower()
            uc = _spool_unit_cost(sp_d)
            is_arch = bool(sp_d.get("archived"))
            rem_g = float(sp_d.get("remaining_g") or 0.0) if not is_arch else 0.0
            sp_bs = by_spool_period_map.get(int(sp_d["id"])) or {}
            used_g_val = float(sp_bs.get("logged_grams_used") if days > 0 else (sp_d.get("weight_used") or 0.0))
            be = brand_map.setdefault(
                bk,
                {
                    "brand": bname,
                    "spools_count": 0,
                    "active_spools": 0,
                    "total_used_g": 0.0,
                    "remaining_g": 0.0,
                    "stock_value_pln": 0.0,
                    "_cost_sum": 0.0,
                },
            )
            be["spools_count"] += 1
            if not is_arch:
                be["active_spools"] += 1
                be["remaining_g"] = round(be["remaining_g"] + rem_g, 1)
                be["stock_value_pln"] = round(be["stock_value_pln"] + (rem_g / 1000.0) * uc, 2)
                sp_label = f"{bname} {format_spool_filament_label(sp_d)}".strip()
                if cheapest_sp is None or uc < cheapest_sp["cost_per_kg"]:
                    cheapest_sp = {"id": int(sp_d["id"]), "label": sp_label, "cost_per_kg": round(uc, 2)}
                if priciest_sp is None or uc > priciest_sp["cost_per_kg"]:
                    priciest_sp = {"id": int(sp_d["id"]), "label": sp_label, "cost_per_kg": round(uc, 2)}
            be["total_used_g"] = round(be["total_used_g"] + used_g_val, 1)
            be["_cost_sum"] += uc

        by_brand = []
        for be in sorted(brand_map.values(), key=lambda x: (-x["total_used_g"], -x["remaining_g"])):
            cnt_b = max(1, int(be["spools_count"]))
            by_brand.append(
                {
                    "brand": be["brand"],
                    "spools_count": be["spools_count"],
                    "active_spools": be["active_spools"],
                    "total_used_g": be["total_used_g"],
                    "remaining_g": be["remaining_g"],
                    "stock_value_pln": be["stock_value_pln"],
                    "avg_cost_per_kg": round(be["_cost_sum"] / cnt_b, 2),
                }
            )

        purchased_val_tot = round(
            sum((float(s.get("label_weight") or 1000.0) / 1000.0) * _spool_unit_cost(s) for s in all_spools_an),
            2,
        )
        consumed_val_tot = round(
            sum((float(s.get("weight_used") or 0.0) / 1000.0) * _spool_unit_cost(s) for s in all_spools_an),
            2,
        )
        archived_cnt_an = sum(1 for s in all_spools_an if s.get("archived"))
        reusable_empty_cnt = sum(
            1 for s in all_spools_an if s.get("archived") and not s.get("is_refill")
        ) + _int_set(settings_an, "extra_reusable_spools", 0)
        avg_price_kg_an = (
            round(sum(_spool_unit_cost(s) for s in active_sp_an) / len(active_sp_an), 2)
            if active_sp_an
            else round(def_cost_an, 2)
        )

        # Efficiency & Tariff savings
        day_rate_kwh = _float_set(settings_an, "energy_cost_per_kwh", 1.15)
        night_rate_kwh = _float_set(settings_an, "energy_night_rate_kwh", 0.75)
        en_kwh_tot = float(tot["en_kwh"] or 0.0)
        hb_tot = sum(by_hour_blocks)
        night_share_pct = round((by_hour_blocks[0] / hb_tot) * 100.0, 1) if hb_tot > 0 else 0.0
        day_share_ratio = max(0.0, 1.0 - (by_hour_blocks[0] / hb_tot)) if hb_tot > 0 else 0.75
        est_night_savings = round(max(0.0, en_kwh_tot * day_share_ratio * max(0.0, day_rate_kwh - night_rate_kwh)), 2)
        duty_cycle_pct = (
            round(min(100.0, (total_hours / max(24.0, span_days * 24.0)) * 100.0), 1)
            if total_hours > 0.01
            else 0.0
        )

        def _delta_pct(cur_v: float, prev_v: float) -> float | None:
            if prev_v <= 0.01:
                return None
            return round(((cur_v - prev_v) / prev_v) * 100.0, 1)

        ord_st = None
        ord_prof = 0.0
        payoff_pct = 0.0
        printer_cost_an = 0.0

        extra_an = compute_extra_analytics(period_extra_rows, active_sp_an)

        return {
            "period_days": days,
            "by_material": by_material,
            "by_color": by_color,
            "by_spool": by_spool,
            "by_brand": by_brand,
            "by_weekday": by_weekday,
            "by_weekday_grams": by_weekday_grams,
            "by_hour_blocks": by_hour_blocks,
            "heatmap_7x4": heatmap_7x4,
            "heatmap_7x4_grams": heatmap_7x4_grams,
            "size_buckets": extra_an["size_buckets"],
            "duration_buckets": extra_an["duration_buckets"],
            "multicolor": extra_an["multicolor"],
            "streaks": {
                "current_days": cur_streak,
                "best_days": best_streak,
                "active_days": len(active_days_set),
                "grams_per_week": grams_per_week,
                "trend_pct": trend_pct,
                "current_ok_prints": extra_an["success_streaks"]["current_ok"],
                "best_ok_prints": extra_an["success_streaks"]["best_ok"],
            },
            "mom_comparison": {
                "cur_30d_grams": round(cur_30d_grams, 1),
                "prev_30d_grams": round(prev_30d_grams, 1),
                "grams_delta_pct": _delta_pct(cur_30d_grams, prev_30d_grams),
                "cur_30d_prints": cur_30d_prints,
                "prev_30d_prints": prev_30d_prints,
                "prints_delta_pct": _delta_pct(float(cur_30d_prints), float(prev_30d_prints)),
                "cur_30d_cost_pln": round(cur_30d_cost_pln, 2),
                "prev_30d_cost_pln": round(prev_30d_cost_pln, 2),
                "cost_delta_pct": _delta_pct(cur_30d_cost_pln, prev_30d_cost_pln),
                "cur_30d_hours": round(cur_30d_hours, 1),
                "prev_30d_hours": round(prev_30d_hours, 1),
                "hours_delta_pct": _delta_pct(cur_30d_hours, prev_30d_hours),
            },
            "efficiency": {
                "cost_per_gram_pln": round(comb_pln / total_grams, 3) if total_grams > 0.5 else 0.0,
                "cost_per_hour_pln": round(comb_pln / total_hours, 2) if total_hours > 0.05 else 0.0,
                "avg_cost_per_print_pln": round(comb_pln / fin, 2) if fin > 0 else 0.0,
                "grams_per_hour_avg": round(total_grams / total_hours, 1) if total_hours > 0.05 else 0.0,
                "duty_cycle_pct": duty_cycle_pct,
                "fil_share_pct": round((fil_pln / comb_pln) * 100.0, 1) if comb_pln > 0.01 else 100.0,
                "energy_share_pct": round((en_pln / comb_pln) * 100.0, 1) if comb_pln > 0.01 else 0.0,
                "night_prints_share_pct": night_share_pct,
                "est_night_tariff_savings_pln": est_night_savings,
            },
            "outcomes": {
                "total_cnt": fin,
                "ok_cnt": ok_cnt,
                "cancel_cnt": cancel_cnt,
                "fail_cnt": fail_cnt,
                "ok_pct": round((ok_cnt / fin) * 100.0, 1) if fin > 0 else 100.0,
                "cancel_pct": round((cancel_cnt / fin) * 100.0, 1) if fin > 0 else 0.0,
                "fail_pct": round((fail_cnt / fin) * 100.0, 1) if fin > 0 else 0.0,
                "wasted_grams": waste["total_waste_grams"],
                "wasted_pln": waste["total_waste_cost_pln"],
                "failed_scrap_grams": waste["failed_scrap_grams"],
                "completed_purge_grams": waste["completed_purge_grams"],
            },
            "records": {
                "longest": longest_rec,
                "heaviest": heaviest_rec,
                "most_expensive": costliest_rec,
                "fastest_throughput": fastest_rec,
                "most_economical": economical_rec,
                "busiest_day": extra_an["busiest_day"],
                "top_repeated": top_repeated,
            },
            "inventory_health": {
                "active_spools": len(active_sp_an),
                "total_stock_g": stock_g_tot,
                "total_stock_value_pln": stock_val_tot,
                "runway_weeks": runway_weeks,
                "low_spools_count": low_cnt_an,
                "wet_spools_count": wet_cnt_an,
                "refill_spools_count": refill_cnt_an,
                "avg_spool_fill_pct": extra_an["avg_spool_fill_pct"],
            },
            "inventory_valuation": {
                "total_remaining_value_pln": stock_val_tot,
                "total_purchased_value_pln": purchased_val_tot,
                "consumed_value_pln": consumed_val_tot,
                "active_spools_count": len(active_sp_an),
                "archived_spools_count": archived_cnt_an,
                "low_spools_count": low_cnt_an,
                "wet_spools_count": wet_cnt_an,
                "refill_spools_count": refill_cnt_an,
                "reusable_empty_spools": reusable_empty_cnt,
                "avg_price_per_kg": avg_price_kg_an,
                "avg_spool_fill_pct": extra_an["avg_spool_fill_pct"],
                "cheapest_spool": cheapest_sp,
                "priciest_spool": priciest_sp,
            },
            "business_roi": {
                "orders_count": int(ord_st["cnt"] or 0) if ord_st else 0,
                "orders_revenue_pln": round(float(ord_st["rev"] or 0.0), 2) if ord_st else 0.0,
                "net_profit_pln": ord_prof,
                "paid_profit_pln": round(float(ord_st["paid_prof"] or 0.0), 2) if ord_st else 0.0,
                "printer_price_pln": printer_cost_an,
                "printer_payoff_pct": payoff_pct,
            },
            "drying_stats": {
                "total_sessions": int(dry_st_row["cnt"] or 0) if dry_st_row else 0,
                "total_hours": float(dry_st_row["hrs"] or 0.0) if dry_st_row else 0.0,
                "last_dried_at": dry_st_row["last_at"] if dry_st_row else None,
            },
            "spools_forecast": [
                {
                    "id": s["id"],
                    "brand": s["brand"],
                    "material": s["material"],
                    "subtype": s.get("subtype") or "",
                    "color_name": s["color_name"],
                    "filament_label": format_spool_filament_label(s),
                    "hex": s["hex"],
                    "remaining_g": s["remaining_g"],
                    "forecast": s.get("forecast"),
                }
                for s in all_spools_an
            ],
            "filament_shopping_list": shopping_list_an,
            "daily_14d": daily_14d,
            "monthly": monthly,
            "waste": waste,
            "summary": {
                "period_days": days,
                "total_finished": fin,
                "completed_count": ok_cnt,
                "failed_count": fail_cnt,
                "cancelled_count": cancel_cnt,
                "success_rate_pct": success_rate,
                "total_grams": total_grams,
                "total_hours": total_hours,
                "estimated_meters": extra_an["estimated_meters"],
                "spool_equivalents_1kg": extra_an["spool_equivalents_1kg"],
                "avg_grams_per_print": float(tot["avg_grams"] or 0.0),
                "avg_minutes_per_print": int(tot["avg_minutes"] or 0),
                "filament_cost_pln": fil_pln,
                "energy_cost_pln": en_pln,
                "energy_kwh": float(tot["en_kwh"] or 0.0),
                "combined_cost_pln": comb_pln,
                "cost_per_print_pln": round(comb_pln / fin, 2) if fin > 0 else 0.0,
                "cost_per_hour_pln": round(comb_pln / total_hours, 2) if total_hours > 0.05 else 0.0,
                "cost_per_gram_pln": round(comb_pln / total_grams, 3) if total_grams > 0.5 else 0.0,
                "total_waste_grams": waste["total_waste_grams"],
                "waste_pct": waste["waste_pct"],
                "total_waste_cost_pln": waste["total_waste_cost_pln"],
                "failed_scrap_grams": waste["failed_scrap_grams"],
                "completed_purge_grams": waste["completed_purge_grams"],
            },
        }
    finally:
        await conn.close()


@router.get("/api/prints")
async def list_prints(
    search: str = "",
    status: str = "all",
    source: str = "all",
    favorites_only: bool = False,
    limit: int = Query(100, ge=1, le=10000),
    offset: int = Query(0, ge=0),
):
    conn = await get_db()
    try:
        clauses = ["1=1"]
        params: list[Any] = []
        if search.strip():
            clauses.append(
                "(LOWER(title) LIKE ? OR LOWER(filename) LIKE ? OR LOWER(COALESCE(filament_type, '')) LIKE ? OR LOWER(COALESCE(notes, '')) LIKE ? OR LOWER(COALESCE(slot_breakdown_json, '')) LIKE ?)"
            )
            q = f"%{search.strip().lower()}%"
            params.extend([q, q, q, q, q])
        if status != "all":
            if status == "failed":
                clauses.append("status IN ('failed', 'cancelled')")
            else:
                clauses.append("status = ?")
                params.append(status)
        if source != "all":
            if source == "cloud":
                clauses.append("source IN ('cloud', 'hybrid')")
            else:
                clauses.append("source = ?")
                params.append(source)
        if favorites_only:
            clauses.append("is_favorite = 1")

        where_sql = " AND ".join(clauses)
        cur_cnt = await conn.execute(f"SELECT COUNT(*) AS cnt FROM prints WHERE {where_sql}", params)
        total = int((await cur_cnt.fetchone())["cnt"])

        spools_lookup = await _load_spools_lookup(conn)
        cur = await conn.execute(
            f"""
            SELECT * FROM prints
            WHERE {where_sql}
            ORDER BY COALESCE(completed_at, started_at, created_at) DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
        items = [_serialize_print(r, spools_lookup) for r in await cur.fetchall()]
        # A legacy receipt can reference a different job after a restore.
        # Report discrepancies without altering either the receipt or the job.
        by_id = {p["id"]: p for p in items}
        ids = list(by_id)
        for start in range(0, len(ids), 500):
            batch = ids[start:start + 500]
            marks = ",".join("?" for _ in batch)
            rows = await conn.execute_fetchall(
                f"""SELECT print_id, ROUND(SUM(grams_used), 2) AS logged
                    FROM spool_usage_logs WHERE print_id IN ({marks}) GROUP BY print_id""", batch)
            for row in rows:
                by_id[row["print_id"]]["logged_grams"] = row["logged"]
        return {"total": total, "items": items}
    finally:
        await conn.close()


async def _append_print_note(print_id: int | None, payload: PrintNoteRequest, *, task: str = ""):
    """Append in one transaction so concurrent workshop notes never overwrite one another."""
    note, receipt = payload.note.strip(), payload.op_id.strip()
    if not note or not receipt:
        raise HTTPException(status_code=422, detail="A note and receipt are required")
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        previous = await conn.execute("SELECT 1 FROM processed_sync_ops WHERE op_id = ?", (receipt,))
        if await previous.fetchone():
            return {"ok": True, "deduplicated": True}
        if task and task != "0":
            cur = await conn.execute("SELECT id, notes FROM prints WHERE cloud_task_id = ? LIMIT 2", (task,))
            rows = await cur.fetchall()
            if not rows:
                return {"waiting": True}
            if len(rows) != 1:
                raise HTTPException(status_code=409, detail="Ambiguous print")
            row = rows[0]
        else:
            cur = await conn.execute("SELECT id, title, notes FROM prints WHERE id = ?", (print_id,))
            row = await cur.fetchone()
            if not row or (payload.title is not None and row["title"] != payload.title):
                raise HTTPException(status_code=404, detail="Print not found")
        old = row["notes"] or ""
        merged = old + ("\n" if old and not old.endswith("\n") else "") + note
        await conn.execute("UPDATE prints SET notes = ? WHERE id = ?", (merged, row["id"]))
        await conn.execute("INSERT INTO processed_sync_ops (op_id) VALUES (?)", (receipt,))
        await conn.commit()
        await hub.broadcast("refresh")
        return {"ok": True}
    finally:
        await conn.close()


@router.post("/api/prints/{print_id}/notes")
async def append_print_note(print_id: int, payload: PrintNoteRequest):
    return await _append_print_note(print_id, payload)


@router.patch("/api/prints/{print_id}")
async def patch_print(print_id: int, payload: PrintPatchRequest):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        # A star toggled during a live print must not rewrite concurrent usage or status.
        if payload.model_fields_set == {"is_favorite"} and payload.is_favorite is not None:
            await conn.execute("UPDATE prints SET is_favorite = ? WHERE id = ?", (int(payload.is_favorite), print_id))
            await conn.commit()
            cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
            saved = await cur.fetchone()
            if not saved:
                raise HTTPException(status_code=404, detail="Print not found")
            return _serialize_print(saved, await _load_spools_lookup(conn))
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Print not found")
        new_status = row["status"]
        if payload.status is not None:
            st_norm = payload.status.strip().lower()
            if st_norm not in ("completed", "failed", "cancelled", "printing"):
                raise HTTPException(status_code=422, detail="Invalid print status (allowed: completed, failed, cancelled, printing)")
            new_status = st_norm
        new_grams = (
            round(float(payload.filament_grams), 2)
            if payload.filament_grams is not None
            else float(row["filament_grams"] or 0.0)
        )
        new_photo_file = row["photo_file"]
        if payload.photo_base64:
            import base64
            raw_b64 = payload.photo_base64.strip()
            if raw_b64.startswith("data:") and "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            try:
                img_bytes = base64.b64decode(raw_b64, validate=True)
            except Exception as exc:
                raise HTTPException(status_code=422, detail=f"Invalid photo_base64 payload: {exc}") from exc
            if len(img_bytes) > 15 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Uploaded photo exceeds 15 MB limit.")
            ext = ".png" if img_bytes.startswith(b"\x89PNG") else (".webp" if img_bytes[:4] == b"RIFF" else ".jpg")
            photos_dir = get_data_dir() / "photos"
            photos_dir.mkdir(parents=True, exist_ok=True)
            fname = f"print_{print_id}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')}{ext}"
            (photos_dir / fname).write_bytes(img_bytes)
            new_photo_file = fname
        elif payload.photo_file is not None:
            leaf = Path(payload.photo_file.strip()).name if payload.photo_file.strip() else ""
            new_photo_file = leaf or None
        purge_val = (
            round(float(payload.purge_grams), 2)
            if payload.purge_grams is not None
            else (row["purge_grams"] if "purge_grams" in row.keys() else 0.0)
        )
        await conn.execute(
            """
            UPDATE prints
            SET is_favorite = ?,
                notes = ?,
                makerworld_url = ?,
                title = ?,
                purge_grams = ?,
                status = ?,
                filament_grams = ?,
                photo_file = ?
            WHERE id = ?
            """,
            (
                (1 if payload.is_favorite else 0) if payload.is_favorite is not None else row["is_favorite"],
                payload.notes if payload.notes is not None else row["notes"],
                payload.makerworld_url if payload.makerworld_url is not None else row["makerworld_url"],
                payload.title.strip() if (payload.title and payload.title.strip()) else row["title"],
                purge_val,
                new_status,
                new_grams,
                new_photo_file,
                print_id,
            ),
        )
        await conn.commit()
        cur2 = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        spools_lookup = await _load_spools_lookup(conn)
        return _serialize_print(await cur2.fetchone(), spools_lookup)
    finally:
        await conn.close()


async def _save_manual_print(payload: ManualPrintCreateRequest, op_id: str = ""):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        if op_id:
            cur = await conn.execute("SELECT created_print_id FROM processed_sync_ops WHERE op_id = ?", (op_id,))
            previous = await cur.fetchone()
            if previous:
                cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (previous["created_print_id"],))
                existing = await cur.fetchone()
                if not existing:
                    raise HTTPException(status_code=409, detail="This entry was already handled")
                saved = _serialize_print(existing, await _load_spools_lookup(conn))
                return {"ok": True, "deduplicated": True, "id": saved["id"], "print": saved}
        if payload.spool_id is not None:
            cur = await conn.execute("SELECT id FROM spools WHERE id = ?", (payload.spool_id,))
            if not await cur.fetchone():
                raise HTTPException(status_code=404, detail="Spool not found")
        serialized = await _insert_manual_print_record(conn, payload, commit=False)
        if op_id:
            # Record the operation before broadcasting. A lost response must
            # not duplicate either the history entry or its inventory debit.
            await conn.execute("INSERT INTO processed_sync_ops(op_id,created_print_id) VALUES (?,?)",
                               (op_id, serialized["id"]))
        await conn.commit()
    except Exception:
        await conn.rollback()
        raise
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "id": serialized["id"], "print": serialized}


@router.post("/api/prints/manual")
async def create_manual_print(payload: ManualPrintCreateRequest):
    return await _save_manual_print(payload, (payload.op_id or "").strip())


@router.get("/api/prints/{print_id}/download-3mf")
async def download_archived_3mf(print_id: int, request: Request):
    if not await _request_has_pair_auth(request):
        raise HTTPException(
            status_code=403,
            detail="Remote API access requires local PC access or Authorization: Bearer <mobile_pair_token>.",
        )
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT title, filename, archive_3mf_path FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
    finally:
        await conn.close()
    if not row or not row["archive_3mf_path"]:
        raise HTTPException(status_code=404, detail="No archived .3mf file for this print")
    fpath = Path(row["archive_3mf_path"])
    try:
        resolved = fpath.resolve()
        data_root = get_data_dir().resolve()
    except Exception:
        raise HTTPException(status_code=403, detail="Invalid archived .3mf path")
    if (resolved != data_root and data_root not in resolved.parents) or resolved.suffix.lower() != ".3mf":
        raise HTTPException(status_code=403, detail="Access denied: archived file is outside allowed SpoolPilot data directory")
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="The .3mf file no longer exists on disk")
    dl_name = row["filename"] if str(row["filename"] or "").endswith(".3mf") else f"{row['title']}.3mf"
    return FileResponse(resolved, filename=dl_name)


@router.post("/api/prints/{print_id}/quick-deduct")
async def quick_deduct_cancelled_print(print_id: int, payload: QuickDeductPrintRequest):
    """One-tap gram deduction for a cancelled/failed print (`[25%] [50%] [75%] [Custom g]`).

    Enforces strict single-deduction (`grams_deducted == 0 -> 1`) so a print can NEVER be deducted twice!
    """
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Print record not found.")
        if str(row["status"] or "") in ("printing", "finalizing"):
            raise HTTPException(
                status_code=409,
                detail="This print is still active. Wait until it finishes before applying quick-deduct.",
            )
        if int(row["grams_deducted"] or 0) == 1:
            spools_lookup = await _load_spools_lookup(conn)
            return {"ok": True, "already_deducted": True, "print": _serialize_print(row, spools_lookup)}

        if row["status"]=="needs_review":
            raise HTTPException(409,"Confirm the print outcome and reel in History.")
        planned_g = float(row["planned_grams"] or 0.0) if "planned_grams" in row.keys() else 0.0
        breakdown: list[dict[str, Any]] = []
        if row["slot_breakdown_json"]:
            try:
                raw_bd_qd = json.loads(row["slot_breakdown_json"])
                if isinstance(raw_bd_qd, list):
                    breakdown = [b for b in raw_bd_qd if isinstance(b, dict)]
            except Exception:
                breakdown = []
        if planned_g <= 0.0 and breakdown:
            planned_g = sum(float(b.get("planned_grams") or b.get("grams") or 0.0) for b in breakdown)

        if payload.grams is not None:
            target_total_g = round(max(0.0, float(payload.grams)), 2)
        elif payload.percent is not None:
            pct = max(0.0, min(100.0, float(payload.percent)))
            target_total_g = round(planned_g * (pct / 100.0), 2)
        else:
            raise HTTPException(status_code=400, detail="Provide either 'percent' (0-100) or 'grams'.")

        if target_total_g <= 0.0:
            raise HTTPException(
                status_code=400,
                detail="Deducted amount must be greater than 0g (specify custom grams if planned grams is unknown).",
            )

        selected_spool_row = None
        if payload.spool_id is not None:
            cur_chk_sp = await conn.execute("SELECT * FROM spools WHERE id = ? AND archived = 0", (int(payload.spool_id),))
            selected_spool_row = await cur_chk_sp.fetchone()
            if selected_spool_row is None:
                raise HTTPException(status_code=404, detail="Selected spool not found.")

        updated_breakdown: list[dict[str, Any]] = []
        total_cost = 0.0
        deducted_entries: list[tuple[int, float, float]] = []

        if breakdown and payload.spool_id is None:
            plan_sum = sum(float(b.get("planned_grams") or b.get("grams") or 0.0) for b in breakdown)
            for b in breakdown:
                b_copy = dict(b)
                b_plan = float(b.get("planned_grams") or b.get("grams") or 0.0)
                ratio = (b_plan / plan_sum) if plan_sum > 0 else (1.0 / len(breakdown))
                g_part = round(target_total_g * ratio, 2)
                sp_id = b.get("spool_id")
                sr = None
                if sp_id:
                    cur_s = await conn.execute("SELECT id, cost_per_kg FROM spools WHERE id = ? AND archived = 0", (int(sp_id),))
                    sr = await cur_s.fetchone()
                cost_kg = float(sr["cost_per_kg"]) if (sr and sr["cost_per_kg"] is not None) else default_cost_kg
                c_part = round((g_part / 1000.0) * cost_kg, 2)
                b_copy["grams"] = g_part
                b_copy["cost_pln"] = c_part
                updated_breakdown.append(b_copy)
                total_cost = round(total_cost + c_part, 2)
                if sr and g_part > 0:
                    deducted_entries.append((int(sr["id"]), g_part, c_part))

        if not deducted_entries:
            updated_breakdown = []
            total_cost = 0.0
            spool_row = selected_spool_row
            eff_printer_id = row["printer_id"]
            if not eff_printer_id:
                cur_act_p = await conn.execute("SELECT id, mounted_spool_id FROM printers WHERE is_active = 1 ORDER BY id LIMIT 1")
                act_p = await cur_act_p.fetchone()
                if act_p:
                    eff_printer_id = int(act_p["id"])

            if spool_row is None and eff_printer_id:
                cur_p = await conn.execute("SELECT mounted_spool_id FROM printers WHERE id = ?", (eff_printer_id,))
                pr = await cur_p.fetchone()
                if pr and pr["mounted_spool_id"]:
                    cur_s = await conn.execute("SELECT * FROM spools WHERE id = ? AND archived = 0", (int(pr["mounted_spool_id"]),))
                    spool_row = await cur_s.fetchone()

            if spool_row is None and eff_printer_id:
                cur_sa = await conn.execute(
                    """
                    SELECT s.*, sa.ams_id, sa.slot_id
                    FROM slot_assignments sa
                    JOIN spools s ON s.id = sa.spool_id
                    WHERE sa.printer_id = ? AND s.archived = 0
                    ORDER BY sa.ams_id ASC, sa.slot_id ASC
                    """,
                    (eff_printer_id,),
                )
                sa_rows = await cur_sa.fetchall()
                want_mat = str(row["filament_type"] or "").strip().upper().strip().partition(" ")[0] if row["filament_type"] else ""
                if want_mat:
                    spool_row = next(
                        (
                            sr
                            for sr in sa_rows
                            if str(sr["material"] or "").strip().upper().strip().partition(" ")[0] == want_mat
                        ),
                        None,
                    )
                if spool_row is None and len(sa_rows) == 1:
                    spool_row = sa_rows[0]

            if spool_row is None:
                raise HTTPException(
                    status_code=400,
                    detail="No mounted or assigned spool found to deduct from — select a spool first.",
                )

            cost_kg = float(spool_row["cost_per_kg"]) if spool_row["cost_per_kg"] is not None else default_cost_kg
            total_cost = round((target_total_g / 1000.0) * cost_kg, 2)
            updated_breakdown = [
                {
                    "ams_id": EXTERNAL_AMS_ID,
                    "slot_id": EXTERNAL_SLOT_ID,
                    "slot_label": "Quick Deduct",
                    "grams": target_total_g,
                    "planned_grams": planned_g,
                    "filament_type": spool_row["material"] or (row["filament_type"] or "PLA"),
                    "color": hex6(spool_row["rgba"]),
                    "spool_id": int(spool_row["id"]),
                    "spool_name": format_spool_display_name(spool_row),
                    "filament_label": format_spool_filament_label(spool_row),
                    "cost_pln": total_cost,
                }
            ]
            if target_total_g > 0:
                deducted_entries.append((int(spool_row["id"]), target_total_g, total_cost))

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        cur_claim = await conn.execute(
            "UPDATE prints SET grams_deducted = 1 WHERE id = ? AND grams_deducted = 0",
            (print_id,),
        )
        if cur_claim.rowcount == 0:
            cur_ref = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
            spools_lookup = await _load_spools_lookup(conn)
            return {"ok": True, "already_deducted": True, "print": _serialize_print(await cur_ref.fetchone(), spools_lookup)}

        for sp_id_d, g_used_d, c_used_d in deducted_entries:
            await conn.execute(
                """
                UPDATE spools
                SET weight_used = ROUND(COALESCE(weight_used, 0.0) + ?, 2),
                    grams_used_since_last_weigh = ROUND(COALESCE(grams_used_since_last_weigh, 0.0) + ?, 2),
                    last_used_at = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (g_used_d, g_used_d, now_iso, sp_id_d),
            )
            await conn.execute(
                """
                INSERT INTO spool_usage_logs (
                    spool_id, print_id, printer_id, print_title,
                    grams_used, cost_pln, status, source, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'quick_deduct', ?)
                """,
                (sp_id_d, print_id, row["printer_id"], row["title"], g_used_d, c_used_d, row["status"], now_iso),
            )

        new_fil_type_qd = (updated_breakdown[0].get("filament_type") if updated_breakdown else None) or row["filament_type"]
        new_fil_col_qd = (updated_breakdown[0].get("color") if updated_breakdown else None) or row["filament_color"]
        await conn.execute(
            """
            UPDATE prints
            SET filament_grams = ?,
                cost_pln = ?,
                filament_type = ?,
                filament_color = ?,
                slot_breakdown_json = ?,
                grams_deducted = 1
            WHERE id = ?
            """,
            (target_total_g, total_cost, new_fil_type_qd, new_fil_col_qd, json.dumps(updated_breakdown, ensure_ascii=False), print_id),
        )
        await conn.commit()
        cur_final = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        final_row = await cur_final.fetchone()
        spools_lookup = await _load_spools_lookup(conn)
        actual_deducted_g = round(sum(float(g_d) for _, g_d, _ in deducted_entries), 2)
        await hub.broadcast("refresh")
        return {
            "ok": True,
            "already_deducted": False,
            "deducted_grams": actual_deducted_g,
            "recorded_grams": target_total_g,
            "deducted_spool_ids": [int(sp_id_d) for sp_id_d, _, _ in deducted_entries],
            "print": _serialize_print(final_row, spools_lookup),
        }
    finally:
        await conn.close()


@router.get("/api/prints/{print_id}")
async def get_single_print(print_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Print record not found.")
        spools_lookup = await _load_spools_lookup(conn)
        return _serialize_print(row, spools_lookup)
    finally:
        await conn.close()


@router.post("/api/prints/{print_id}/resync-cloud")
async def resync_print_breakdown_from_cloud(print_id: int):
    """Fetch exact per-slot breakdown from Bambu Cloud using the fixed multi-material mapper so users can
    inspect exact PLA vs PETG grams and apply a 1-click correction to an archived print."""
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Print record not found.")
        return await fetch_cloud_breakdown_for_print(conn, row)
    finally:
        await conn.close()


@router.post("/api/prints/{print_id}/correct-usage")
async def correct_print_usage(print_id: int, payload: UsageCorrectionRequest):
    """Fix what a finished print used, per spool. Spools change only by the difference to what was deducted
    before (from the usage ledger), so nothing is ever counted twice; the print's breakdown and ledger are rewritten."""
    if len(payload.entries) > 16:
        raise HTTPException(status_code=400, detail="Too many spools.")
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        settings = await get_all_settings(conn)
        default_cost_kg = _float_set(settings, "default_cost_per_kg", 60.0)
        cur = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Print record not found.")
        if str(row["status"] or "") in ("printing", "finalizing"):
            await conn.rollback()
            raise HTTPException(status_code=409, detail="The print is still running or finalizing.")

        current_status = str(row["status"] or "")
        result_status = current_status
        if payload.offline_outcome is not None or current_status == "needs_review":
            eligible = (current_status == "needs_review" or (
                current_status == "completed" and row["source"] in ("lan","cloud","hybrid")
                and (row["slot_breakdown_json"] or "").strip() in ("", "[]") and float(row["planned_grams"] or 0)>0))
            if (not eligible or current_status != payload.expected_status or row["grams_deducted"]
                    or payload.offline_outcome not in ("completed","failed","cancelled")
                    or payload.expected_grams is None or await (await conn.execute(
                        "SELECT 1 FROM spool_usage_logs WHERE print_id=? LIMIT 1",(print_id,))).fetchone()):
                await conn.rollback()
                raise HTTPException(409,"Refresh history and confirm the unresolved print.")
            if (payload.offline_outcome == "cancelled") != (not any(round(e.grams, 2) > 0 for e in payload.entries)):
                await conn.rollback()
                raise HTTPException(422,"Select the reel and enter the actual consumption.")
            result_status=payload.offline_outcome
        if payload.expected_grams is not None and round(payload.expected_grams, 2) != round(float(row["filament_grams"] or 0), 2):
            await conn.rollback()
            raise HTTPException(status_code=409, detail="Print usage has changed. Refresh the history and retry.")

        new_by_spool: dict[int, float] = {}
        for e in payload.entries:
            new_by_spool[int(e.spool_id)] = round(new_by_spool.get(int(e.spool_id), 0.0) + float(e.grams), 2)
        new_by_spool = {k: v for k, v in new_by_spool.items() if v > 0}

        old_bd: list[dict[str, Any]] = []
        try:
            raw_old_bd = json.loads(row["slot_breakdown_json"] or "[]")
            if isinstance(raw_old_bd, list):
                old_bd = [b for b in raw_old_bd if isinstance(b, dict)]
        except (TypeError, ValueError):
            old_bd = []
        slot_of = {}
        for b in old_bd:
            if b.get("spool_id") is not None:
                try:
                    slot_of[int(b["spool_id"])] = b
                except (TypeError, ValueError):
                    pass

        cur_l = await conn.execute(
            "SELECT spool_id, SUM(grams_used) AS g, MAX(source = 'cloud_pre_weigh') AS pre_weigh "
            "FROM spool_usage_logs WHERE print_id = ? AND spool_id IS NOT NULL GROUP BY spool_id",
            (print_id,),
        )
        receipts = await cur_l.fetchall()
        old_by_spool = {int(r["spool_id"]): round(float(r["g"] or 0.0), 2) for r in receipts}
        included_in_weighing = {int(r["spool_id"]) for r in receipts if r["pre_weigh"]}
        # Fallback for legacy / pre-ledger restored prints that had grams_deducted=1 without spool_usage_logs rows:
        if not old_by_spool and int(row["grams_deducted"] or 0) == 1:
            for b in old_bd:
                if b.get("spool_id") is not None and float(b.get("grams") or 0.0) > 0:
                    try:
                        bsid = int(b["spool_id"])
                        old_by_spool[bsid] = round(old_by_spool.get(bsid, 0.0) + float(b["grams"]), 2)
                    except (TypeError, ValueError):
                        pass

        spools: dict[int, Any] = {}
        for sid in set(new_by_spool) | set(old_by_spool):
            cur_s = await conn.execute("SELECT * FROM spools WHERE id = ?", (sid,))
            sr = await cur_s.fetchone()
            if sr is None and sid in new_by_spool:
                await conn.rollback()
                raise HTTPException(status_code=404, detail=f"Spool #{sid} not found.")
            if sr is not None:
                spools[sid] = sr
                if (weighed_after_print(sr["last_weighed_at"], row["completed_at"]) or
                        (payload.offline_outcome and weighed_after_print(sr["last_weighed_at"], row["started_at"]))):
                    included_in_weighing.add(sid)

        # Look up current slot assignments for neutral/accurate slot labels when adding a spool not in old_bd
        cur_sa_map: dict[int, tuple[int, int, str]] = {}
        try:
            pr_id_for_lbl = row["printer_id"]
            ams_type_lbl = "ams_lite"
            if pr_id_for_lbl is not None:
                cur_pt = await conn.execute("SELECT ams_type FROM printers WHERE id = ?", (int(pr_id_for_lbl),))
                rpt = await cur_pt.fetchone()
                if rpt and rpt["ams_type"]:
                    ams_type_lbl = str(rpt["ams_type"])
                cur_sa = await conn.execute(
                    "SELECT spool_id, ams_id, slot_id FROM slot_assignments WHERE printer_id = ?",
                    (int(pr_id_for_lbl),),
                )
            else:
                cur_sa = await conn.execute("SELECT spool_id, ams_id, slot_id FROM slot_assignments")
            for sar in await cur_sa.fetchall():
                if sar["spool_id"] is not None:
                    a_i, s_i = int(sar["ams_id"]), int(sar["slot_id"])
                    cur_sa_map[int(sar["spool_id"])] = (a_i, s_i, format_slot_label(a_i, s_i, ams_type_lbl))
        except Exception:
            pass

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        log_ts = row["completed_at"] or row["started_at"] or now_iso
        new_bd: list[dict[str, Any]] = []
        total_g = 0.0
        total_cost = 0.0
        for sid, g in sorted(new_by_spool.items(), key=lambda kv: -kv[1]):
            sr = spools[sid]
            cost_kg = float(sr["cost_per_kg"]) if sr["cost_per_kg"] is not None else default_cost_kg
            c = round(g / 1000.0 * cost_kg, 2)
            prev = slot_of.get(sid, {})
            sa_info = cur_sa_map.get(sid)
            new_bd.append(
                {
                    "ams_id": prev.get("ams_id", sa_info[0] if sa_info else EXTERNAL_AMS_ID),
                    "slot_id": prev.get("slot_id", sa_info[1] if sa_info else EXTERNAL_SLOT_ID),
                    "slot_label": prev.get("slot_label") or (sa_info[2] if sa_info else "Manual"),
                    "grams": g,
                    "planned_grams": prev.get("planned_grams", g),
                    "filament_type": sr["material"] or "PLA",
                    "color": hex6(sr["rgba"]),
                    "spool_id": sid,
                    "spool_name": format_spool_display_name(sr),
                    "filament_label": format_spool_filament_label(sr),
                    "cost_pln": c,
                    "corrected": True,
                }
            )
            total_g = round(total_g + g, 2)
            total_cost = round(total_cost + c, 2)

        changed: dict[int, float] = {}
        if payload.adjust_spools:
            for sid in spools:
                if sid in included_in_weighing:
                    continue
                delta = round(new_by_spool.get(sid, 0.0) - old_by_spool.get(sid, 0.0), 2)
                if abs(delta) < 0.005:
                    continue
                await conn.execute(
                    "UPDATE spools SET weight_used = MAX(0, ROUND(COALESCE(weight_used, 0.0) + ?, 2)), grams_used_since_last_weigh = MAX(0, ROUND(COALESCE(grams_used_since_last_weigh, 0.0) + ?, 2)), updated_at = datetime('now') WHERE id = ?",
                    (delta, delta, sid),
                )
                changed[sid] = delta
        await conn.execute("DELETE FROM spool_usage_logs WHERE print_id = ?", (print_id,))
        for b in new_bd:
            await conn.execute(
                """
                INSERT INTO spool_usage_logs (
                    spool_id, print_id, printer_id, print_title, grams_used, cost_pln, status, source, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (b["spool_id"], print_id, row["printer_id"], row["title"], b["grams"], b["cost_pln"], result_status,
                 "cloud_pre_weigh" if b["spool_id"] in included_in_weighing else "correction", log_ts),
            )
        new_fil_type = new_bd[0]["filament_type"] if new_bd else row["filament_type"]
        new_fil_col = new_bd[0]["color"] if new_bd else row["filament_color"]
        new_deducted = int(bool(payload.offline_outcome or total_g > 0 or result_status=="completed"))
        await conn.execute(
            """
            UPDATE prints
            SET filament_grams = ?,
                cost_pln = ?,
                filament_type = ?,
                filament_color = ?,
                slot_breakdown_json = ?,
                grams_deducted = ?, status = ?
            WHERE id = ?
            """,
            (total_g, total_cost, new_fil_type, new_fil_col, json.dumps(new_bd, ensure_ascii=False), new_deducted, result_status, print_id),
        )
        await conn.commit()
        cur_f = await conn.execute("SELECT * FROM prints WHERE id = ?", (print_id,))
        final_row = await cur_f.fetchone()
        spools_lookup = await _load_spools_lookup(conn)
    finally:
        await conn.close()
    await hub.broadcast("refresh")
    return {"ok": True, "spool_changes": changed, "previous": old_by_spool, "print": _serialize_print(final_row, spools_lookup)}


@router.delete("/api/prints/{print_id}")
async def delete_print(print_id: int, restore_grams: bool = False):
    conn = await get_db()
    try:
        await conn.execute("BEGIN IMMEDIATE")
        cur_ct = await conn.execute(
            "SELECT cloud_task_id, subtask_id, status, completed_at, created_at, archive_3mf_path, grams_deducted, slot_breakdown_json FROM prints WHERE id = ?",
            (print_id,),
        )
        row_ct = await cur_ct.fetchone()
        if not row_ct:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Print not found.")
        sess = getattr(hub, "_active_session", None)
        p_status = str(row_ct["status"] or "")
        is_owned_by_live_sess = (
            sess is not None
            and not getattr(sess, "finalized", True)
            and int(getattr(sess, "print_db_id", 0) or 0) == int(print_id)
        )
        is_fresh_finalizing = False
        if p_status == "finalizing":
            dt_fin = parse_iso(row_ct["completed_at"] or row_ct["created_at"])
            is_fresh_finalizing = is_owned_by_live_sess or dt_fin is None or (
                (datetime.now(timezone.utc) - dt_fin).total_seconds() <= 180
            )
        if is_fresh_finalizing or (p_status == "printing" and is_owned_by_live_sess):
            await conn.rollback()
            raise HTTPException(
                status_code=409,
                detail="This print is still running or finalizing. Delete it after it finishes, otherwise its filament usage is lost.",
            )
        # Tombstone every id the Bambu Cloud sync can match on. A LAN-recorded print carries the cloud task id in
        # subtask_id before it gets linked (cloud_task_id), so deleting it early let the next cloud sync re-import
        # the same job as a new print and deduct its grams a second time.
        for tomb in (row_ct["cloud_task_id"], row_ct["subtask_id"]):
            tomb_s = str(tomb or "").strip()
            if tomb_s and tomb_s != "0":
                await conn.execute("INSERT OR REPLACE INTO deleted_cloud_tasks (cloud_task_id) VALUES (?)", (tomb_s,))

        usage_rows = []
        had_pre_weigh_logs = False
        if restore_grams:
            cur = await conn.execute("SELECT spool_id, grams_used, source FROM spool_usage_logs WHERE print_id = ?", (print_id,))
            all_u_rows = await cur.fetchall()
            had_pre_weigh_logs = any(str(r["source"] or "") == "cloud_pre_weigh" for r in all_u_rows)
            usage_rows = [r for r in all_u_rows if str(r["source"] or "") != "cloud_pre_weigh"]
            await conn.execute("DELETE FROM spool_usage_logs WHERE print_id = ?", (print_id,))

        cur_del = await conn.execute("DELETE FROM prints WHERE id = ?", (print_id,))
        if (cur_del.rowcount or 0) != 1:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="Print not found.")

        restored_any = False
        if restore_grams:
            restore_pairs: list[tuple[int, float]] = []
            for r in usage_rows:
                g_val = float(r["grams_used"] or 0.0)
                if g_val > 0.0 and r["spool_id"] is not None:
                    restore_pairs.append((int(r["spool_id"]), g_val))
            if not restore_pairs and not had_pre_weigh_logs and int(row_ct["grams_deducted"] or 0) == 1 and row_ct["slot_breakdown_json"]:
                try:
                    bd = json.loads(str(row_ct["slot_breakdown_json"]))
                    if isinstance(bd, list):
                        for item in bd:
                            if not isinstance(item, dict):
                                continue
                            sid_b = item.get("spool_id")
                            g_b = float(item.get("grams") or 0.0)
                            if sid_b is not None and math.isfinite(g_b) and g_b > 0.0:
                                restore_pairs.append((int(sid_b), round(g_b, 2)))
                except Exception:
                    pass
            for sid_r, g_val in restore_pairs:
                weighing = await conn.execute("SELECT last_weighed_at FROM spools WHERE id = ?", (sid_r,))
                spool = await weighing.fetchone()
                if not spool or weighed_after_print(spool["last_weighed_at"], row_ct["completed_at"]):
                    continue
                restored_any = True
                await conn.execute(
                    "UPDATE spools SET weight_used = MAX(0, ROUND(weight_used - ?, 2)), grams_used_since_last_weigh = MAX(0, ROUND(COALESCE(grams_used_since_last_weigh, 0.0) - ?, 2)), updated_at = datetime('now') WHERE id = ?",
                    (g_val, g_val, sid_r),
                )
        await conn.commit()
        _remove_print_owned_files(int(print_id), row_ct["archive_3mf_path"])
        await hub.broadcast("refresh")
        return {"ok": True}
    except HTTPException:
        raise
    except Exception:
        try:
            await conn.rollback()
        except Exception:
            pass
        raise
    finally:
        await conn.close()


@router.post("/api/import/bambuddy")
async def trigger_bambuddy_import():
    res = await import_from_bambuddy()
    await hub.force_reconnect()
    return res


