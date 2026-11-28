"""🔥 Trending Radar, Curated 3D Ideas Database, Smart Spool Matchmaker & Print Challenges Hub!

Powers both the Windows Desktop PC app and the Android Mobile APK with:
1. Live Trending & Category Feeds across MakerWorld + Printables (`get_trending_and_curated_feed`)
2. Gamified Print Challenges & Printer Mastery XP/Rank (`evaluate_print_challenges`)
   — auto-verified from the user's real SQLite `prints`, `spools`, `client_orders`, and `slot_breakdown`!
3. Curated Database of 36+ Proven 3D Printing Ideas ("Baza Pomysłów Must-Have") + Smart "Co dziś wydrukować?" Matchmaker!
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from typing import Any

import httpx

from .model_hub import match_model_against_spools, search_makerworld, search_printables, search_thangs
from .recommendation_engine import EXPANDED_BLUEPRINTS, evaluate_rpg_gamification

logger = logging.getLogger(__name__)
_BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

_THEME_TO_CAT_MAP: dict[str, str] = {
    "printer_mods": "a1mini",
    "workshop_org": "workshop",
    "edc_fidgets": "fidget",
    "home_smart": "home",
    "flexi_art": "flexi",
    "high_roi": "profit",
    "calibration_pro": "calib",
    "automotive": "auto",
    "mechanical": "mech",
    "kit_cards_models": "kit",
}

TRENDING_CATEGORIES: list[dict[str, str]] = [
    {"id": "hot", "label": "🔥 Gorące Trendy (100+)", "mw_q": "gadget", "pr_q": "trending gadget", "desc": "Najpopularniejsze viralowe gadżety i nowości tygodnia z 3 platform"},
    {"id": "auto", "label": "🚗 Motoryzacja & Auto (BMW / Garaż)", "mw_q": "bmw car accessory", "pr_q": "car interior holder clip", "desc": "Akcesoria do aut, uchwyty, spinki tapicerki, zaślepki i organizery garażowe"},
    {"id": "kit", "label": "✈️ Kit Cards, Samoloty & Retro PC", "mw_q": "kit card model", "pr_q": "kit card airplane", "desc": "Składane karty modelarskie, odrzutowce, samoloty, rakiety i mini-komputery"},
    {"id": "mech", "label": "⚙️ Mechanika & Przekładnie 3D", "mw_q": "planetary gear print in place", "pr_q": "compliant mechanism gear", "desc": "Przekładnie planetarne, grzechotki, imadła i mechanizmy bez montażu"},
    {"id": "a1mini", "label": "🟢 Tuning Bambu Lab & AMS", "mw_q": "bambu a1 mini upgrade", "pr_q": "bambu ams upgrade", "desc": "Odrzutniki poop, prowadnice PTFE, uchwyty skrobaka, osuszacze i osłony"},
    {"id": "quick", "label": "⚡ Szybkie < 45 min (Końcówki szpul)", "mw_q": "quick print clip", "pr_q": "quick print", "desc": "Małe, błyskawiczne modele poniżej 25 g idealne na resztki filamentu"},
    {"id": "flexi", "label": "🐉 Ruchome Flexi & DUMMY 13", "mw_q": "articulated flexi dummy 13", "pr_q": "print in place articulated", "desc": "Modele wychodzące ze stołu od razu ruchome oraz figurki akcji"},
    {"id": "workshop", "label": "🧰 Warsztat, Gridfinity & Kable", "mw_q": "gridfinity organizer", "pr_q": "gridfinity", "desc": "Modułowa organizacja szuflad, narzędzi, baterii, kabli i śrubek"},
    {"id": "fidget", "label": "🎮 EDC Fidgety & Gaming", "mw_q": "fidget slider edc", "pr_q": "fidget toy", "desc": "Klikacze magnetyczne, żyroskopy, stojaki na pada i słuchawki"},
    {"id": "home", "label": "🏠 Dom, Kuchnia i Smart-Home", "mw_q": "home clever organizer", "pr_q": "kitchen holder", "desc": "Użyteczne uchwyty, klipsy z zakrętką, doniczki i obudowy ESP32"},
    {"id": "profit", "label": "💰 Hity Sprzedażowe (Wysokie ROI)", "mw_q": "vase lamp planter", "pr_q": "modern planter stand", "desc": "Efektowne przedmioty o niskim koszcie materiału i wysokiej wartości rynkowej"},
    {"id": "calib", "label": "🧪 Kalibracja & Tolerancje 0.1 mm", "mw_q": "tolerance test torture", "pr_q": "calibration torture test", "desc": "Sprawdź limity swojej drukarki: tolerancje 0.1 mm, mosty 60 mm i nawisy"},
]

CURATED_IDEA_CARDS: list[dict[str, Any]] = [
    {
        **bp,
        "cat": "quick" if int(bp.get("mins") or 99) <= 35 and bp.get("theme") not in ("automotive", "kit_cards_models") else _THEME_TO_CAT_MAP.get(bp["theme"], "hot"),
    }
    for bp in EXPANDED_BLUEPRINTS
]


def evaluate_print_challenges(
    prints: list[dict[str, Any]],
    spools: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    motogodziny: float,
) -> dict[str, Any]:
    """Delegates to RPG Gamification 2.0 (10 Ranks, Weekly Boss Print, 4 Skill Trees + 12 Challenges = 28 Goals)."""
    return evaluate_rpg_gamification(prints, spools, orders, motogodziny)


async def _fetch_printables_7day_trending(limit: int = 24) -> list[dict[str, Any]]:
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
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://api.printables.com/graphql/",
                json=gql,
                headers={"User-Agent": _BROWSER_UA},
            )
        if resp.status_code != 200:
            return []
        body = resp.json()
        if body.get("errors"):
            return await search_printables("3d print", limit=limit, sort="downloads")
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
                    "platform_label": "Printables 🔥 7 dni",
                    "id": pid,
                    "title": it.get("name") or f"Printables #{pid}",
                    "author": (it.get("user") or {}).get("publicUsername") or "Printables",
                    "thumbnail_url": thumb,
                    "likes": int(it.get("likesCount") or 0),
                    "downloads": int(it.get("downloadCount") or 0),
                    "prints_count": int(it.get("makesCount") or 0),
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
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                "https://api.printables.com/graphql/",
                json=gql,
                headers={"User-Agent": _BROWSER_UA},
            )
        if resp.status_code != 200:
            return []
        comps = ((resp.json().get("data") or {}).get("competitions")) or []
        out: list[dict[str, Any]] = []
        for c in comps:
            if not isinstance(c, dict) or not c.get("id"):
                continue
            cid = str(c["id"])
            slug = str(c.get("slug") or "").strip()
            name = str(c.get("name") or f"Konkurs #{cid}").strip()
            out.append(
                {
                    "id": cid,
                    "title": name,
                    "slug": slug,
                    "entries_count": int(c.get("printsCount") or 0),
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
) -> dict[str, Any]:
    cat = next((c for c in TRENDING_CATEGORIES if c["id"] == category_id), TRENDING_CATEGORIES[0])

    if cat["id"] == "hot":
        mw_items, pr_items, th_items, live_contests = await asyncio.gather(
            search_makerworld("", bambu_token, limit=40, sort="hot"),
            _fetch_printables_7day_trending(limit=40),
            search_thangs("3d print gadget", page=1, page_size=24),
            _fetch_printables_live_contests(limit=10),
        )
    else:
        mw_items, pr_items, th_items, live_contests = await asyncio.gather(
            search_makerworld(cat["mw_q"], bambu_token, limit=36, sort="downloads"),
            search_printables(cat["pr_q"], limit=36, sort="downloads"),
            search_thangs(cat["pr_q"], page=1, page_size=24),
            _fetch_printables_live_contests(limit=10),
        )

    # Interleave MakerWorld + Printables + Thangs (90-104+ live trending models!) with full spool matching
    live_trending: list[dict[str, Any]] = []
    seen_tr: set[str] = set()
    max_len = max(len(mw_items), len(pr_items), len(th_items), 0)
    for i in range(max_len):
        for bucket in (mw_items, pr_items, th_items):
            if i < len(bucket):
                it = bucket[i]
                k = f"{it.get('platform')}:{it.get('id')}"
                if k not in seen_tr:
                    seen_tr.add(k)
                    match_model_against_spools(it, spools)
                    live_trending.append(it)

    # Filter all 85 curated idea blueprints matching category (or ALL 85 if 'hot'), enriched with user's actual spools!
    ideas = [
        i for i in CURATED_IDEA_CARDS
        if category_id in ("hot", i["cat"], i.get("theme"))
    ]
    enriched_ideas = []
    for idea in ideas:
        want_mat = idea["mat"].upper()
        match_sp = next(
            (s for s in spools if (s.get("material") or "").upper() == want_mat and float(s.get("remaining_g") or 0) >= idea["grams"]),
            None,
        )
        enriched_ideas.append(
            {
                **idea,
                "ready_spool": f"{match_sp['material']} {match_sp['color_name']} ({match_sp['remaining_g']:.0f}g)" if match_sp else None,
            }
        )

    # Smart Spool Matchmaker suggestion (e.g. lowest remaining spool > 10g for zero-waste challenge!)
    low_spool = None
    positive_spools = [s for s in spools if float(s.get("remaining_g") or 0) > 5]
    if positive_spools:
        low_spool = min(positive_spools, key=lambda s: float(s.get("remaining_g") or 9999))

    challenge_state = evaluate_print_challenges(prints, spools, orders, motogodziny)
    random_pick = random.choice(enriched_ideas or CURATED_IDEA_CARDS)

    return {
        "active_category": cat,
        "categories": TRENDING_CATEGORIES,
        "trending_models": live_trending,
        "live_contests": live_contests,
        "curated_ideas": enriched_ideas,
        "daily_roulette": random_pick,
        "low_spool_tip": (
            f"Szpula #{low_spool['id']} {low_spool['material']} {low_spool['color_name']} ma {low_spool['remaining_g']:.0f} g — idealna na Szybkie Wydruki!"
            if low_spool
            else ""
        ),
        "gamification": challenge_state,
    }
