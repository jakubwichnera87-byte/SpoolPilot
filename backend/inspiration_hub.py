"""🔥 Trending Radar 3.0, 48 Thematic Categories (8 Departments), 264 Curated Blueprints & RPG MAX Hub!"""

from __future__ import annotations

import asyncio
import logging
import math
import random
from typing import Any

import httpx

from .categories_catalog import (
    BLUEPRINTS_264,
    CATEGORIES_48,
    DEPARTMENTS_8,
    DISCOVER_CATEGORIES_ALL,
    get_blueprints_localized,
    get_categories_48_localized,
    get_departments_localized,
)
from .model_hub import (
    enrich_model_pro_metadata,
    is_engine_circuit_open,
    match_model_against_spools,
    record_engine_http_status,
    search_makerworld,
    search_printables,
    search_thangs,
)
from .rpg_catalog import evaluate_rpg_max

logger = logging.getLogger(__name__)
_BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

TRENDING_CATEGORIES: list[dict[str, Any]] = DISCOVER_CATEGORIES_ALL
CURATED_IDEA_CARDS: list[dict[str, Any]] = BLUEPRINTS_264


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        f = float(val)
        return int(f) if math.isfinite(f) else default
    except (ValueError, TypeError):
        return default


def evaluate_print_challenges(
    prints: list[dict[str, Any]],
    spools: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    motogodziny: float,
    gamification_enabled: bool = True,
    lang: str = "pl",
) -> dict[str, Any]:
    """Delegates to RPG Gamification MAX (50 Ranks/10 Leagues, 16×6=96 Skills, 60 Challenges, 16 Bosses, 12 Badges)."""
    return evaluate_rpg_max(
        prints=prints,
        spools=spools,
        orders=orders,
        motogodziny=motogodziny,
        gamification_enabled=gamification_enabled,
        lang=lang,
    )


async def _fetch_printables_7day_trending(limit: int = 28) -> list[dict[str, Any]]:
    """Fetches Printables official 7-day trending ranking (`morePrints(ordering: '-likes_count_7_days')`)."""
    gql = {
        "query": f"""
        {{
          morePrints(limit: {int(limit)}, ordering: "-likes_count_7_days") {{
            items {{
              id
              name
              slug
              likesCount
              downloadCount
              makesCount
              ratingAvg
              weight
              printDuration
              image {{ filePath }}
              user {{ publicUsername }}
            }}
          }}
        }}
        """
    }
    try:
        if is_engine_circuit_open("api.printables.com"):
            return []
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://api.printables.com/graphql/",
                json=gql,
                headers={"User-Agent": _BROWSER_UA},
            )
        record_engine_http_status("api.printables.com", resp.status_code, retry_after_header=(getattr(resp, "headers", None) or {}).get("Retry-After"))
        if resp.status_code != 200:
            return []
        body = resp.json()
        if body.get("errors"):
            return await search_printables("", limit=limit, sort="downloads")
        items = (((body.get("data") or {}).get("morePrints") or {}).get("items")) or []
        out: list[dict[str, Any]] = []
        for it in items:
            pid = str(it.get("id") or "")
            if not pid:
                continue
            fp = ((it.get("image") or {}).get("filePath") or "").lstrip("/")
            thumb = f"https://media.printables.com/{fp}" if fp else ""
            slug = it.get("slug") or "model"
            try:
                wg = round(float(it.get("weight") or 0.0), 1)
            except (ValueError, TypeError):
                wg = 0.0
            try:
                dur_h = float(it.get("printDuration") or 0.0)
                dsec = int(round(dur_h * 3600)) if dur_h > 0 else 0
            except (ValueError, TypeError):
                dsec = 0
            out.append(
                {
                    "platform": "printables",
                    "platform_label": "Printables 🔥 7d",
                    "id": pid,
                    "title": it.get("name") or f"Printables #{pid}",
                    "author": (it.get("user") or {}).get("publicUsername") or "Printables",
                    "thumbnail_url": thumb,
                    "likes": _safe_int(it.get("likesCount")),
                    "downloads": _safe_int(it.get("downloadCount")),
                    "prints_count": _safe_int(it.get("makesCount")),
                    "weight_g": wg,
                    "duration_sec": dsec,
                    "has_3mf": False,
                    "web_url": f"https://www.printables.com/model/{pid}-{slug}",
                    "can_inspect": True,
                }
            )
        return out
    except Exception as exc:
        logger.debug("Printables 7-day trending fetch failed: %s", exc)
        return []


async def _fetch_printables_live_contests(limit: int = 8) -> list[dict[str, Any]]:
    """Fetches official active Printables 3D design competitions (`competitions(limit: 8)`)."""
    gql = {
        "query": f"""
        {{
          competitions(limit: {int(limit)}) {{
            id
            name
            slug
            printsCount
          }}
        }}
        """
    }
    try:
        if is_engine_circuit_open("api.printables.com"):
            return []
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                "https://api.printables.com/graphql/",
                json=gql,
                headers={"User-Agent": _BROWSER_UA},
            )
        record_engine_http_status("api.printables.com", resp.status_code, retry_after_header=(getattr(resp, "headers", None) or {}).get("Retry-After"))
        if resp.status_code != 200:
            return []
        comps = ((resp.json().get("data") or {}).get("competitions")) or []
        out: list[dict[str, Any]] = []
        for c in comps:
            if not isinstance(c, dict) or not c.get("id"):
                continue
            cid = str(c["id"])
            slug = str(c.get("slug") or "").strip()
            name = str(c.get("name") or f"Contest #{cid}").strip()
            out.append(
                {
                    "id": cid,
                    "title": name,
                    "slug": slug,
                    "entries_count": _safe_int(c.get("printsCount")),
                    "platform": "printables",
                    "search_query": name,
                    "web_url": f"https://www.printables.com/contest/{cid}-{slug}" if slug else "https://www.printables.com/contests",
                }
            )
        return out
    except Exception as exc:
        logger.debug("Printables live contests fetch failed: %s", exc)
        return []


async def get_trending_and_curated_feed(
    category_id: str,
    bambu_token: str | None,
    spools: list[dict[str, Any]],
    prints: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    motogodziny: float,
    gamification_enabled: bool = True,
    lang: str = "pl",
) -> dict[str, Any]:
    is_pl = (lang or "pl").strip().lower().startswith("pl")
    cats_all = get_categories_48_localized(lang, include_hot=True)
    cats_48 = get_categories_48_localized(lang, include_hot=False)
    depts_8 = get_departments_localized(lang)
    cat = next((c for c in cats_all if c["id"] == category_id), cats_all[0])

    if cat["id"] == "hot":
        raw_res = await asyncio.gather(
            search_makerworld("", bambu_token, limit=40, sort="hot"),
            _fetch_printables_7day_trending(limit=40),
            search_thangs("3d print gadget", page=1, page_size=24),
            _fetch_printables_live_contests(limit=10),
            return_exceptions=True,
        )
    else:
        raw_res = await asyncio.gather(
            search_makerworld(cat["mw_q"], bambu_token, limit=36, sort="downloads"),
            search_printables(cat["pr_q"], limit=36, sort="downloads"),
            search_thangs(cat["pr_q"], page=1, page_size=24),
            _fetch_printables_live_contests(limit=10),
            return_exceptions=True,
        )
    mw_items, pr_items, th_items, live_contests = [
        (r if isinstance(r, list) else []) for r in raw_res
    ]

    live_trending: list[dict[str, Any]] = []
    seen_tr: set[str] = set()
    max_len = max(len(mw_items), len(pr_items), len(th_items), 0)
    for i in range(max_len):
        for bucket in (mw_items, pr_items, th_items):
            if i < len(bucket):
                it = dict(bucket[i])
                k = f"{it.get('platform')}:{it.get('id')}"
                if k not in seen_tr:
                    seen_tr.add(k)
                    match_model_against_spools(it, spools)
                    enrich_model_pro_metadata(it, spools, gamification_enabled=gamification_enabled)
                    live_trending.append(it)

    localized_bps = get_blueprints_localized(lang)
    eff_cat_id = cat["id"]
    ideas = [
        i for i in localized_bps
        if eff_cat_id in ("hot", i["cat"], i.get("dept_id"), i.get("theme"))
    ]
    if not ideas:
        ideas = list(localized_bps)
    enriched_ideas = []
    for idea in ideas:
        want_mat = idea["mat"].upper().strip().partition(" ")[0]
        match_sp = next(
            (s for s in spools if (s.get("material") or "").upper().strip().partition(" ")[0] == want_mat and float(s.get("remaining_g") or 0) >= idea["grams"]),
            None,
        )
        enriched_ideas.append(
            {
                **idea,
                "xp": idea["xp"] if gamification_enabled else 0,
                "ready_spool": f"{match_sp['material']} {match_sp['color_name']} ({match_sp['remaining_g']:.0f}g)" if match_sp else None,
            }
        )

    low_spool = None
    positive_spools = [s for s in spools if float(s.get("remaining_g") or 0) > 5]
    if positive_spools:
        low_spool = min(positive_spools, key=lambda s: float(s.get("remaining_g") or 9999))

    challenge_state = evaluate_print_challenges(
        prints, spools, orders, motogodziny, gamification_enabled=gamification_enabled, lang=lang
    )
    random_pick = random.choice(enriched_ideas) if enriched_ideas else None

    return {
        "active_category": cat,
        "departments": depts_8,
        "categories": cats_all,
        "categories_48": cats_48,
        "trending_models": live_trending,
        "live_contests": live_contests,
        "curated_ideas": enriched_ideas,
        "total_blueprints": len(localized_bps),
        "daily_roulette": random_pick,
        "low_spool_tip": (
            (
                f"Szpula #{low_spool['id']} {low_spool['material']} {low_spool['color_name']} ma {low_spool['remaining_g']:.0f} g — idealna na Szybkie Wydruki!"
                if is_pl
                else f"Spool #{low_spool['id']} {low_spool['material']} {low_spool['color_name']} has {low_spool['remaining_g']:.0f} g left — great for quick prints!"
            )
            if low_spool
            else ""
        ),
        "gamification": challenge_state,
    }
