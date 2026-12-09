"""6-Engine 3D Model Meta-Search Pro, Bilingual PL↔EN Query Expander, Spool Matchmaker,
MakerWorld / Printables / Thangs / MyMiniFactory / GitHub+NASA / Smithsonian 3D Hub & Studio Bridge!
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import random
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, quote_plus, unquote, urljoin, urlparse

import httpx

from .bambu_cloud import color_distance, hex6
from .bambu_studio import launch_bambu_studio_smart_plate
from .db import ensure_dirs, get_data_dir, get_db
from .mesh_engine import SUPPORTED_3D_EXTS, ingest_3d_file_or_zip

logger = logging.getLogger(__name__)

_BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

# Per-engine HTTP 403/429 Circuit Breaker: pauses an external engine for 60 min after 2 consecutive 403/429 responses
_ENGINE_CB_THRESHOLD: int = 2
_ENGINE_CB_PAUSE_SEC: float = 3600.0
_ENGINE_CB_STATE: dict[str, dict[str, float | int]] = {}


def is_engine_circuit_open(engine: str, now_mono: float | None = None) -> bool:
    st = _ENGINE_CB_STATE.get(engine)
    if not st:
        return False
    now_m = time.monotonic() if now_mono is None else now_mono
    open_until = float(st.get("open_until", 0.0) or 0.0)
    if open_until > now_m:
        return True
    if open_until > 0.0:
        st["open_until"] = 0.0
        st["streak"] = 0
    return False


def record_engine_http_status(
    engine: str,
    status_code: int,
    *,
    retry_after_header: str | None = None,
    now_mono: float | None = None,
) -> bool:
    """Record an HTTP status for an external model-search engine; returns True if circuit breaker opened."""
    now_m = time.monotonic() if now_mono is None else now_mono
    st = _ENGINE_CB_STATE.setdefault(engine, {"streak": 0, "open_until": 0.0})
    if status_code in (403, 429):
        streak = int(st.get("streak", 0) or 0) + 1
        st["streak"] = streak
        if streak >= _ENGINE_CB_THRESHOLD:
            pause_sec = _ENGINE_CB_PAUSE_SEC
            if retry_after_header:
                try:
                    ra = float(str(retry_after_header).strip())
                    if math.isfinite(ra) and ra > pause_sec:
                        pause_sec = min(7200.0, ra)
                except ValueError:
                    pass
            st["open_until"] = now_m + pause_sec
            logger.warning(
                "Circuit Breaker OPEN for %s (%s consecutive HTTP %s) — pausing requests for %d min",
                engine,
                streak,
                status_code,
                int(round(pause_sec / 60.0)),
            )
            return True
        return False
    if 200 <= status_code < 400:
        st["streak"] = 0
        st["open_until"] = 0.0
    return False


def get_engine_circuit_state(engine: str) -> dict[str, Any]:
    st = _ENGINE_CB_STATE.get(engine) or {"streak": 0, "open_until": 0.0}
    now_m = time.monotonic()
    rem = max(0.0, float(st.get("open_until", 0.0) or 0.0) - now_m)
    return {"engine": engine, "streak": int(st.get("streak", 0) or 0), "open": rem > 0.0, "remaining_sec": round(rem, 1)}


def reset_engine_circuit_breakers() -> None:
    _ENGINE_CB_STATE.clear()

# ~190 Polish -> English 3D printing & workshop phrases/terms (phrases first, then single words)
PL_TO_EN_PHRASES: list[tuple[str, str]] = [
    ("uchwyt na słuchawki", "headphone holder stand"),
    ("uchwyt na sluchawki", "headphone holder stand"),
    ("stojak na słuchawki", "headphone stand"),
    ("stojak na sluchawki", "headphone stand"),
    ("uchwyt na telefon", "phone holder mount"),
    ("stojak na telefon", "phone stand"),
    ("podstawka pod telefon", "phone stand"),
    ("podstawka pod kubek", "coaster"),
    ("uchwyt na kubek", "cup holder"),
    ("uchwyt do auta", "car mount holder"),
    ("uchwyt samochodowy", "car phone mount"),
    ("stojak na pada", "controller stand"),
    ("uchwyt na pada", "controller holder"),
    ("stojak na laptopa", "laptop stand"),
    ("organizer do szuflady", "drawer organizer"),
    ("organizer na biurko", "desk organizer"),
    ("organizer kabli", "cable organizer clip"),
    ("uchwyt na kable", "cable holder clip"),
    ("klips do filamentu", "filament clip"),
    ("klips do torebek", "bag clip"),
    ("otwieracz do butelek", "bottle opener"),
    ("żeton do wózka", "shopping cart coin"),
    ("zeton do wozka", "shopping cart coin"),
    ("wózek sklepowy", "shopping cart token"),
    ("kostka kalibracyjna", "calibration cube"),
    ("wieża temperatur", "temperature tower"),
    ("wieza temperatur", "temperature tower"),
    ("łożysko kulkowe", "ball bearing"),
    ("lozysko kulkowe", "ball bearing"),
    ("łożysko planetarne", "planetary gear bearing"),
    ("przekładnia planetarna", "planetary gear"),
    ("koło zębate", "spur gear"),
    ("kolo zebate", "spur gear"),
    ("stacja kosmiczna", "iss space station"),
    ("boże narodzenie", "christmas ornament"),
    ("boze narodzenie", "christmas ornament"),
    ("kości do gry", "polyhedral dice"),
    ("kosci do gry", "polyhedral dice"),
    ("pochłaniacz wilgoci", "desiccant container"),
    ("pochlaniacz wilgoci", "desiccant container"),
    ("doniczka samonawadniająca", "self watering planter"),
    ("doniczka samonawadniajaca", "self watering planter"),
    ("skrzynka narzędziowa", "toolbox organizer"),
    ("skrzynka narzedziowa", "toolbox organizer"),
    ("pojemnik na baterie", "battery dispenser case"),
    ("pudełko na karty", "deck box card holder"),
    ("pudelko na karty", "deck box card holder"),
    ("osłona wentylatora", "fan grill cover"),
    ("oslona wentylatora", "fan grill cover"),
    ("prowadnica filamentu", "filament guide"),
    ("czyścik filamentu", "filament dust filter cleaner"),
    ("czyscik filamentu", "filament dust filter cleaner"),
    ("stacja dokująca", "charging dock stand"),
    ("stacja dokujaca", "charging dock stand"),
    ("organizer do szuflady", "drawer organizer gridfinity"),
    ("organizer szuflady", "drawer organizer"),
    ("organizer na biurko", "desk organizer"),
    ("organizer kabli", "cable management organizer"),
    ("prowadnica kabli", "cable chain management"),
    ("uchwyt na słuchawki", "headphone stand holder"),
    ("uchwyt na sluchawki", "headphone stand holder"),
    ("uchwyt na telefon", "phone stand holder"),
    ("stojak na telefon", "phone stand"),
    ("stojak na pada", "controller stand"),
    ("uchwyt na pada", "controller mount holder"),
    ("pojemnik na śrubki", "screw storage bin"),
    ("pojemnik na srubki", "screw storage bin"),
    ("zsyp na odpady", "bambu poop chute bin"),
    ("pojemnik na poop", "bambu poop chute bin"),
    ("płytka kalibracyjna", "calibration test plate"),
    ("plytka kalibracyjna", "calibration test plate"),
    ("test nawisów", "overhang test"),
    ("test nitkowania", "stringing retraction test"),
    ("otwieracz do butelek", "bottle opener"),
    ("wyciskarka do pasty", "toothpaste squeezer"),
    ("uchwyt ścienny", "wall mount bracket"),
    ("uchwyt scienny", "wall mount bracket"),
]

PL_TO_EN_WORDS: dict[str, str] = {
    "uchwyt": "holder",
    "uchwyty": "holders",
    "wieszak": "hanger hook",
    "haczyk": "hook",
    "hak": "hook",
    "stojak": "stand",
    "podstawka": "stand",
    "podkładka": "coaster pad",
    "podkladka": "coaster pad",
    "pudełko": "box",
    "pudelko": "box",
    "skrzyneczka": "case box",
    "pojemnik": "container bin",
    "szuflada": "drawer",
    "szufladka": "drawer",
    "półka": "shelf",
    "polka": "shelf",
    "wspornik": "bracket",
    "kątownik": "corner bracket",
    "katownik": "corner bracket",
    "zacisk": "clamp",
    "ścisk": "clamp",
    "scisk": "clamp",
    "imadło": "vise",
    "imadlo": "vise",
    "klips": "clip",
    "klamra": "buckle clip",
    "zatrzask": "latch snap",
    "zawias": "hinge",
    "zamek": "lock",
    "zasuwka": "slide bolt latch",
    "śruba": "screw bolt",
    "sruba": "screw bolt",
    "nakrętka": "nut",
    "nakretka": "nut",
    "gwint": "thread",
    "zębatka": "gear",
    "zebatka": "gear",
    "przekładnia": "gearbox",
    "przekladnia": "gearbox",
    "łożysko": "bearing",
    "lozysko": "bearing",
    "tulejka": "bushing",
    "dystans": "spacer",
    "obudowa": "case enclosure",
    "osłona": "cover guard",
    "oslona": "cover guard",
    "pokrywka": "lid cover",
    "wieczko": "lid",
    "zaślepka": "end cap plug",
    "zaslepka": "end cap plug",
    "korek": "plug cap",
    "zakrętka": "screw cap",
    "zakretka": "screw cap",
    "lejek": "funnel",
    "miarka": "scoop",
    "szufelka": "scoop",
    "skrobak": "scraper",
    "szpachelka": "scraper",
    "nożyk": "utility knife",
    "nozyk": "utility knife",
    "ostrze": "blade",
    "prowadnica": "guide",
    "odrzutnik": "poop deflector",
    "koszyk": "basket bin",
    "kosz": "bin",
    "szpula": "spool",
    "przewijarka": "spool winder",
    "suszarka": "dryer",
    "silikagel": "desiccant",
    "dysza": "nozzle",
    "głowica": "toolhead",
    "glowica": "toolhead",
    "nóżki": "anti vibration feet",
    "nozki": "anti vibration feet",
    "doniczka": "planter pot",
    "osłonka": "planter",
    "wazon": "vase",
    "lampa": "lamp",
    "lampka": "lamp light",
    "abażur": "lamp shade",
    "abazur": "lamp shade",
    "świecznik": "candle holder",
    "swiecznik": "candle holder",
    "ramka": "frame",
    "zegar": "clock",
    "zegarek": "watch stand",
    "okulary": "glasses",
    "portfel": "wallet",
    "wizytownik": "business card holder",
    "brelok": "keychain",
    "breloczek": "keychain",
    "klucze": "key holder",
    "klucz": "wrench key",
    "śrubokręt": "screwdriver",
    "srubokret": "screwdriver",
    "bity": "hex bit holder",
    "wiertarka": "drill",
    "suwmiarka": "caliper",
    "linijka": "ruler",
    "kątomierz": "protractor",
    "narzędzia": "tools",
    "narzedzia": "tools",
    "warsztat": "workshop",
    "biurko": "desk",
    "kuchnia": "kitchen",
    "łazienka": "bathroom",
    "lazienka": "bathroom",
    "mydelniczka": "soap dish",
    "szczoteczka": "toothbrush holder",
    "pasta": "toothpaste squeezer",
    "gąbka": "sponge holder",
    "gabka": "sponge holder",
    "ręcznik": "towel hook",
    "recznik": "towel hook",
    "papier": "paper holder",
    "słuchawki": "headphones",
    "sluchawki": "headphones",
    "telefon": "phone",
    "ładowarka": "charger",
    "ladowarka": "charger",
    "kabel": "cable",
    "kable": "cable",
    "przewody": "cables",
    "bateria": "battery",
    "baterie": "batteries",
    "akumulator": "battery",
    "myszka": "mouse",
    "klawiatura": "keyboard",
    "kamera": "camera",
    "głośnik": "speaker",
    "glosnik": "speaker",
    "pilot": "remote holder",
    "samochód": "car",
    "samochod": "car",
    "auto": "car",
    "felga": "wheel rim",
    "silnik": "engine",
    "rower": "bike",
    "hulajnoga": "scooter",
    "dron": "drone",
    "samolot": "airplane",
    "statek": "ship boat",
    "łódka": "boat benchy",
    "lodka": "boat",
    "pociąg": "train",
    "pociag": "train",
    "rakieta": "rocket",
    "kosmos": "space",
    "satelita": "satellite",
    "łazik": "mars rover",
    "lazik": "mars rover",
    "księżyc": "moon lithophane",
    "ksiezyc": "moon",
    "smok": "articulated dragon",
    "dinozaur": "dinosaur",
    "rekin": "shark",
    "ośmiornica": "octopus",
    "osmiornica": "octopus",
    "żółw": "turtle",
    "zolw": "turtle",
    "żaba": "frog",
    "zaba": "frog",
    "jaszczurka": "lizard gecko",
    "wąż": "articulated snake",
    "waz": "snake",
    "pająk": "spider",
    "pajak": "spider",
    "kot": "cat",
    "kotek": "cute cat",
    "pies": "dog",
    "piesek": "dog",
    "sowa": "owl",
    "lis": "fox",
    "niedźwiedź": "bear",
    "ptak": "bird",
    "karmnik": "bird feeder",
    "ryba": "fish",
    "czaszka": "skull",
    "szkielet": "skeleton",
    "figurka": "miniature figure",
    "rycerz": "knight",
    "miecz": "sword",
    "tarcza": "shield",
    "pistolet": "blaster toy",
    "zabawka": "toy",
    "gwizdek": "whistle",
    "bączek": "spinning top",
    "układanka": "puzzle",
    "ukladanka": "puzzle",
    "szachy": "chess",
    "klocki": "bricks",
    "ruchomy": "articulated",
    "przegubowy": "articulated print in place",
    "składany": "foldable",
    "skladany": "foldable",
    "magnetyczny": "magnetic",
    "ścienny": "wall mount",
    "scienny": "wall mount",
    "narożny": "corner",
    "obrotowy": "rotating",
    "choinka": "christmas tree",
    "święta": "christmas",
    "swieta": "christmas",
    "bombka": "christmas ornament bauble",
    "śnieżynka": "snowflake",
    "wielkanoc": "easter",
    "jajko": "egg",
    "królik": "bunny",
    "zając": "easter bunny",
    "dynia": "pumpkin halloween",
    "serce": "heart",
    "prezent": "gift box",
    "puchar": "trophy",
    "medal": "medal",
    "biżuteria": "jewelry stand",
    "bizuteria": "jewelry stand",
    "pierścionek": "ring holder",
    "kolczyki": "earring stand",
    "organizer": "organizer",
    "organizery": "organizer",
    "pad": "controller",
    "pada": "controller",
    "pady": "controller",
    "kontroler": "controller",
    "konsola": "console",
    "odkurzacz": "vacuum adapter",
    "przejściówka": "adapter",
    "przejsciowka": "adapter",
    "adapter": "adapter",
    "złączka": "connector coupler",
    "zlaczka": "connector coupler",
    "statyw": "tripod mount",
    "pokrętło": "knob",
    "pokretlo": "knob",
    "gałka": "knob",
    "galka": "knob",
    "uchwycik": "clip holder",
    "etui": "case",
    "pokrowiec": "case cover",
    "magnes": "magnet",
    "magnesy": "magnetic",
    "śrubki": "screws",
    "srubki": "screws",
    "wkręty": "screws",
    "podstawki": "coasters stands",
    "kubek": "mug cup",
    "butelka": "bottle",
    "puszka": "can holder",
    "karta": "card",
    "karty": "cards",
    "monety": "coin sorter",
    "długopis": "pen holder",
    "dlugopis": "pen holder",
    "ołówek": "pencil",
    "malina": "raspberry pi case",
    "esp32": "esp32 case",
    "arduino": "arduino case",
    "litofan": "lithophane",
    "zakładka": "bookmark",
    "zakladka": "bookmark",
    "breloki": "keychains",
    "skrobaczka": "scraper",
    "poop": "poop chute",
    "zsyp": "poop chute",
}

_PL_ASCII_MAP = str.maketrans("ąćęłńóśźż", "acelnoszz")


def _strip_pl_accents(s: str) -> str:
    return s.lower().translate(_PL_ASCII_MAP)


_PL_TO_EN_ASCII_WORDS: dict[str, str] = {_strip_pl_accents(k): v for k, v in PL_TO_EN_WORDS.items()}

_PL_IRREGULAR_STEMS: dict[str, str] = {
    "sluchawek": "headphones",
    "pudelek": "box",
    "pudelka": "box",
    "doniczek": "planter pot",
    "podkladek": "coaster pad",
    "srubek": "screws",
    "nakretek": "nut",
    "narzedzi": "tools",
    "narzedziowa": "toolbox",
    "narzedziowe": "toolbox",
    "narzedziowy": "toolbox",
    "szuflad": "drawer",
    "szufladzie": "drawer",
    "kabli": "cable",
    "przewodow": "cables",
    "baterii": "battery",
    "uchwytow": "holder",
    "stojakow": "stand",
    "pojemnikow": "container bin",
    "haczykow": "hook",
    "wieszakow": "hanger hook",
    "kluczy": "key holder",
    "lozysk": "bearing",
    "zebatek": "gear",
    "figurek": "miniature figure",
    "zabawek": "toy",
    "ksiazek": "book stand",
    "okularow": "glasses",
    "zegarkow": "watch stand",
    "telefonow": "phone",
    "glosnikow": "speaker",
    "rowerowy": "bike mount",
    "rowerowe": "bike",
    "samochodowy": "car mount",
    "kuchenny": "kitchen",
    "kuchenne": "kitchen",
    "lazienkowy": "bathroom",
    "lazienkowe": "bathroom",
    "biurkowy": "desk",
    "scienne": "wall mount",
}


def _lookup_pl_word_stemmed(raw_tok: str) -> str | None:
    low = raw_tok.lower()
    if low in PL_TO_EN_WORDS:
        return PL_TO_EN_WORDS[low]
    asc = _strip_pl_accents(low)
    if asc in _PL_TO_EN_ASCII_WORDS:
        return _PL_TO_EN_ASCII_WORDS[asc]
    if asc in _PL_IRREGULAR_STEMS:
        return _PL_IRREGULAR_STEMS[asc]
    if len(asc) >= 4:
        for sfx in ("ami", "ach", "om", "ow", "em", "ie", "ego", "emu", "ych", "ymi", "ka", "ki", "ek", "owka", "owy", "owa", "owe", "y", "i", "a", "e", "u", "o"):
            if asc.endswith(sfx) and len(asc) - len(sfx) >= 3:
                stem = asc[: -len(sfx)]
                for cand in (stem, stem + "a", stem + "o", stem + "ka", stem + "ek", stem + "ko"):
                    if cand in _PL_TO_EN_ASCII_WORDS:
                        return _PL_TO_EN_ASCII_WORDS[cand]
                    if cand in _PL_IRREGULAR_STEMS:
                        return _PL_IRREGULAR_STEMS[cand]
    return None

_PL_STOPWORDS = {"na", "do", "pod", "dla", "nad", "przy", "ze", "od", "po", "bez", "lub", "oraz", "w", "z", "i", "o"}
_PL_DIACRITICS_RE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
_SPACE_NASA_KEYWORDS = {
    "nasa",
    "apollo",
    "rover",
    "perseverance",
    "curiosity",
    "ingenuity",
    "iss",
    "space",
    "kosmos",
    "satellite",
    "satelita",
    "hubble",
    "webb",
    "jwst",
    "artemis",
    "orion",
    "shuttle",
    "mars",
    "moon",
    "lunar",
    "asteroid",
    "voyager",
    "cassini",
    "lander",
    "rocket",
    "rakieta",
}

_nasa_tree_cache: list[dict[str, Any]] | None = None


def _bambu_headers(token: str | None = None) -> dict[str, str]:
    h = {
        "User-Agent": "BambuSpool/6.5",
        "Accept": "application/json",
    }
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def build_external_platform_links(query: str) -> list[dict[str, str]]:
    q = quote_plus(query.strip() or "a1 mini")
    return [
        {"platform": "Thangs (Meta-Index 3D)", "badge": "🟣 Thangs (wszystkie portale)", "url": f"https://thangs.com/search/{q}?scope=all", "hint": "Kliknij Pobierz na stronie — BambuSpool sam rozpakuje .ZIP/.STL!"},
        {"platform": "Thingiverse", "badge": "🔵 Thingiverse", "url": f"https://www.thingiverse.com/search?q={q}&type=things", "hint": "Kliknij Download — Strażnik Pobranych automatycznie rozpakuje paczkę .ZIP!"},
        {"platform": "Cults3D (Darmowe)", "badge": "🟣 Cults3D Free", "url": f"https://cults3d.com/en/search?only_free=true&q={q}", "hint": "Pobierz .ZIP/.STL — BambuSpool od razu policzy wymiary i gramy!"},
        {"platform": "MyMiniFactory", "badge": "🟢 MyMiniFactory", "url": f"https://www.myminifactory.com/search#/?{{\"searchString\":\"{q}\"}}", "hint": "Automatyczne przechwytywanie pobranych modeli do Biblioteki 3D"},
        {"platform": "Smithsonian 3D (CC0)", "badge": "🏛️ Smithsonian CC0", "url": f"https://3d.si.edu/explore?q={q}", "hint": "Skany muzealne i kosmiczne NASA/Apollo na licencji CC0"},
        {"platform": "GrabCAD (STEP/CAD)", "badge": "⚙️ GrabCAD", "url": f"https://grabcad.com/library?query={q}", "hint": "Modele inżynieryjne .STEP otwierane prosto w Bambu Studio"},
        {"platform": "MakerOnline", "badge": "🟠 MakerOnline", "url": f"https://www.makeronline.com/en/model/search.html?keyword={q}", "hint": "Dodatkowa baza modeli .3MF i .STL"},
        {"platform": "Printables Web", "badge": "🟠 Printables", "url": f"https://www.printables.com/search/models?q={q}", "hint": "Pełny katalog Printables"},
    ]


async def expand_query_pl_en(query: str, bilingual: bool = True) -> str | None:
    """Translates/expands Polish 3D printing queries into English using local 190-term dictionary
    + cached MyMemory online fallback (2.5s timeout). Returns `en_query` if different from `query`, else `None`.
    """
    orig = re.sub(r"\s+", " ", (query or "").strip())
    if not bilingual or not orig or orig.startswith("http") or len(orig) < 2:
        return None

    low_orig = orig.lower()

    # 1. Check SQLite translation_cache first
    try:
        conn = await get_db()
        try:
            cur = await conn.execute("SELECT en_text FROM translation_cache WHERE src_text = ? LIMIT 1", (low_orig,))
            cached = await cur.fetchone()
            if cached and cached["en_text"]:
                en_cached = str(cached["en_text"]).strip()
                return en_cached if en_cached.lower() != low_orig else None
        finally:
            await conn.close()
    except Exception:
        pass

    working = low_orig
    matched_any_dict = False

    # 2. Phrase-level replacements
    for pl_phrase, en_phrase in PL_TO_EN_PHRASES:
        if pl_phrase in working:
            working = working.replace(pl_phrase, en_phrase)
            matched_any_dict = True

    # 3. Token-level replacements
    tokens = working.split()
    out_tokens: list[str] = []
    untranslated_pl_looking = False
    for tok in tokens:
        clean_tok = tok.strip(",.;:!?()[]{}\"'")
        if not clean_tok:
            continue
        stemmed_en = _lookup_pl_word_stemmed(clean_tok)
        if stemmed_en:
            out_tokens.append(stemmed_en)
            matched_any_dict = True
        elif clean_tok in _PL_STOPWORDS and (matched_any_dict or _PL_DIACRITICS_RE.search(low_orig)):
            continue
        else:
            out_tokens.append(clean_tok)
            if _PL_DIACRITICS_RE.search(clean_tok) or clean_tok.endswith(("nik", "arka", "acz", "ówka", "owka", "enie", "anie", "czyk")):
                untranslated_pl_looking = True

    candidate_en = " ".join(out_tokens).strip()

    # 4. Online MyMemory fallback if Polish words remain untranslated
    if untranslated_pl_looking or (_PL_DIACRITICS_RE.search(low_orig) and not matched_any_dict):
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                r = await client.get(
                    "https://api.mymemory.translated.net/get",
                    params={"q": orig, "langpair": "pl|en"},
                )
            if r.status_code == 200:
                tr = str(((r.json().get("responseData") or {}).get("translatedText")) or "").strip()
                if tr and "MYMEMORY WARNING" not in tr.upper() and len(tr) <= 120:
                    candidate_en = tr
                    matched_any_dict = True
        except Exception as exc:
            logger.debug("Online PL->EN fallback skipped: %s", exc)

    candidate_en = re.sub(r"\s+", " ", candidate_en).strip()
    if not matched_any_dict or not candidate_en or candidate_en.lower() == low_orig:
        return None

    # Persist into translation_cache
    try:
        conn = await get_db()
        try:
            await conn.execute(
                "INSERT OR REPLACE INTO translation_cache (src_text, en_text) VALUES (?, ?)",
                (low_orig, candidate_en),
            )
            await conn.commit()
        finally:
            await conn.close()
    except Exception:
        pass

    return candidate_en


async def _enrich_makerworld_items_meta(items: list[dict[str, Any]], token: str | None) -> None:
    """Enriches MakerWorld cards with `weight_g`, `duration_sec`, `filaments`, and `has_3mf`
    from `model_meta_cache` + parallel `/v1/design-service/design/{id}` for up to 10 uncached cards!
    """
    if not items:
        return

    cache_keys = [f"mw:{it['id']}" for it in items]
    cached_map: dict[str, dict[str, Any]] = {}
    try:
        conn = await get_db()
        try:
            placeholders = ",".join("?" for _ in cache_keys)
            cur = await conn.execute(
                f"SELECT * FROM model_meta_cache WHERE cache_key IN ({placeholders})",
                cache_keys,
            )
            for r in await cur.fetchall():
                cached_map[str(r["cache_key"])] = dict(r)
        finally:
            await conn.close()
    except Exception:
        pass

    uncached: list[dict[str, Any]] = []
    for it in items:
        ck = f"mw:{it['id']}"
        c_row = cached_map.get(ck)
        if c_row is not None and float(c_row.get("weight_g") or 0.0) > 0:
            it["weight_g"] = round(float(c_row.get("weight_g") or 0.0), 1)
            it["duration_sec"] = int(c_row.get("duration_sec") or 0)
            it["has_3mf"] = bool(c_row.get("has_3mf"))
            try:
                it["filaments"] = json.loads(c_row.get("filaments_json") or "[]")
            except Exception:
                it["filaments"] = []
        elif float(it.get("weight_g") or 0.0) <= 0:
            uncached.append(it)

    to_fetch = uncached[:14]
    if not to_fetch:
        return

    sem = asyncio.Semaphore(5)
    new_cache_rows: list[tuple[str, float, int, str, int]] = []

    async with httpx.AsyncClient(timeout=2.5, follow_redirects=True) as client:
        async def _fetch_one(card: dict[str, Any]) -> None:
            did = card["id"]
            async with sem:
                try:
                    resp = await client.get(
                        f"https://api.bambulab.com/v1/design-service/design/{did}",
                        headers=_bambu_headers(token),
                    )
                    if resp.status_code != 200:
                        return
                    d = resp.json()
                    insts = d.get("instances") or []
                    if not insts:
                        return
                    inst0 = next((ix for ix in insts if float(ix.get("weight") or 0.0) > 0), insts[0])
                    wg = round(float(inst0.get("weight") or 0.0), 1)
                    dsec = int(float(inst0.get("prediction") or 0))
                    fils = [
                        {
                            "type": str(f.get("type") or "PLA").strip(),
                            "color": hex6(f.get("color") or "#00AE42"),
                            "grams": round(float(f.get("usedG") or 0.0), 1),
                        }
                        for f in (inst0.get("instanceFilaments") or [])
                    ]
                    if wg <= 0 and fils:
                        wg = round(sum(float(f["grams"]) for f in fils), 1)
                    if wg <= 0:
                        return
                    card["weight_g"] = wg
                    card["duration_sec"] = dsec
                    card["has_3mf"] = True
                    card["filaments"] = fils
                    new_cache_rows.append((f"mw:{did}", wg, dsec, json.dumps(fils, ensure_ascii=False), 1))
                except Exception:
                    return

        await asyncio.gather(*[_fetch_one(c) for c in to_fetch])

    if new_cache_rows:
        try:
            conn = await get_db()
            try:
                await conn.executemany(
                    """
                    INSERT OR REPLACE INTO model_meta_cache (cache_key, weight_g, duration_sec, filaments_json, has_3mf, updated_at)
                    VALUES (?, ?, ?, ?, ?, datetime('now'))
                    """,
                    new_cache_rows,
                )
                await conn.commit()
            finally:
                await conn.close()
        except Exception:
            pass


async def search_makerworld(
    query: str,
    token: str | None,
    limit: int = 28,
    offset: int = 0,
    sort: str = "smart",
    only_3mf: bool = False,
    enrich_meta: bool = True,
) -> list[dict[str, Any]]:
    url = "https://api.bambulab.com/v1/search-service/select/design2"
    params: dict[str, Any] = {"keyword": query, "limit": limit, "offset": max(0, offset)}
    order_map = {
        "downloads": "downloadCount",
        "likes": "likeCount",
        "prints": "printCount",
        "makes": "printCount",
        "newest": "pubTime",
        "hot": "hotScore",
    }
    if sort in order_map:
        params["orderBy"] = order_map[sort]
    elif query == "":
        # Empty query = All-Time Global TOP Ranking on MakerWorld!
        params["orderBy"] = "downloadCount"
    if only_3mf:
        params["isPrintable"] = "true"

    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(url, params=params, headers=_bambu_headers(token))
        if resp.status_code != 200:
            return []
        hits = resp.json().get("hits") or []
        out: list[dict[str, Any]] = []
        for h in hits:
            did = h.get("id")
            if not did:
                continue
            creator = (h.get("designCreator") or {}).get("name") or h.get("creatorName") or "MakerWorld"
            has_inst = bool(h.get("instances") or h.get("has3mf", True))
            out.append(
                {
                    "platform": "makerworld",
                    "platform_label": "MakerWorld",
                    "id": str(did),
                    "title": h.get("title") or f"Model #{did}",
                    "author": creator,
                    "thumbnail_url": h.get("cover") or "",
                    "likes": int(h.get("likeCount") or 0),
                    "downloads": int(h.get("downloadCount") or 0),
                    "prints_count": int(h.get("printCount") or 0),
                    "weight_g": round(float(h.get("weight") or 0.0), 1),
                    "duration_sec": int(float(h.get("prediction") or 0)),
                    "has_3mf": has_inst,
                    "web_url": f"https://makerworld.com/en/models/{did}",
                    "can_inspect": True,
                }
            )
        if enrich_meta and out:
            await _enrich_makerworld_items_meta(out, token)
        return out
    except Exception as exc:
        logger.debug("MakerWorld search error: %s", exc)
        return []


async def _fetch_printables_all_time_top(
    limit: int = 28,
    offset: int = 0,
    sort: str = "downloads",
) -> list[dict[str, Any]]:
    """Fetches Printables Global All-Time TOP ranking via `morePrints` when query is empty (`q=""`)."""
    ord_map = {
        "likes": "-likes_count",
        "prints": "-makes_count",
        "makes": "-makes_count",
        "newest": "-first_publish",
        "rating": "-rating_avg",
        "hot": "-likes_count_7_days",
    }
    ordering = ord_map.get(sort, "-download_count")
    gql = {
        "query": """
        query TopModels($limit: Int!, $offset: Int!, $ordering: String!) {
          result: morePrints(limit: $limit, offset: $offset, ordering: $ordering) {
            items {
              id
              name
              slug
              likesCount
              downloadCount
              makesCount
              ratingAvg
              weight
              printDuration
              image { filePath }
              user { publicUsername }
            }
          }
        }
        """,
        "variables": {"limit": int(limit), "offset": max(0, int(offset)), "ordering": ordering},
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
        body = resp.json() if resp.status_code == 200 else {}
        items = (((body.get("data") or {}).get("result") or {}).get("items")) or []
        if not items:
            if resp.status_code in (403, 429) or is_engine_circuit_open("api.printables.com"):
                return []
            return await search_printables("3d print", limit=limit, offset=offset, sort="downloads")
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
                dur_hours = float(it.get("printDuration") or 0.0)
                dsec = int(round(dur_hours * 3600)) if dur_hours > 0 else 0
            except (ValueError, TypeError):
                dsec = 0
            try:
                rating = round(float(it.get("ratingAvg") or 0.0), 2)
            except (ValueError, TypeError):
                rating = 0.0
            out.append(
                {
                    "platform": "printables",
                    "platform_label": "Printables 🏆 TOP",
                    "id": pid,
                    "title": it.get("name") or f"Printables #{pid}",
                    "author": (it.get("user") or {}).get("publicUsername") or "Printables",
                    "thumbnail_url": thumb,
                    "likes": int(it.get("likesCount") or 0),
                    "downloads": int(it.get("downloadCount") or 0),
                    "prints_count": int(it.get("makesCount") or 0),
                    "makes_count": int(it.get("makesCount") or 0),
                    "rating": rating,
                    "weight_g": wg,
                    "duration_sec": dsec,
                    "has_3mf": False,
                    "web_url": f"https://www.printables.com/model/{pid}-{slug}",
                    "can_inspect": True,
                }
            )
        return out
    except Exception as exc:
        logger.debug("Printables all-time top error: %s", exc)
        return []


async def search_printables(
    query: str,
    limit: int = 28,
    offset: int = 0,
    sort: str = "smart",
) -> list[dict[str, Any]]:
    if not (query or "").strip():
        return await _fetch_printables_all_time_top(limit=limit, offset=offset, sort=sort)

    ordering_map = {
        "smart": "best_match",
        "downloads": "popular",
        "likes": "popular",
        "newest": "latest",
        "rating": "rating",
        "prints": "makes_count",
        "makes": "makes_count",
    }
    ordering = ordering_map.get(sort, "best_match")

    rich_gql = {
        "query": f"""
        query SearchModels($q: String!, $limit: Int!, $offset: Int!) {{
          result: searchPrints2(query: $q, limit: $limit, offset: $offset, ordering: {ordering}, paid: free) {{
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
              hasModel
              image {{ filePath }}
              user {{ publicUsername }}
            }}
          }}
        }}
        """,
        "variables": {"q": query, "limit": limit, "offset": max(0, offset)},
    }
    fallback_gql = {
        "query": """
        query SearchModelsFallback($q: String!, $limit: Int!, $offset: Int!) {
          result: searchPrints2(query: $q, limit: $limit, offset: $offset) {
            items {
              id
              name
              slug
              likesCount
              downloadCount
              image { filePath }
              user { publicUsername }
            }
          }
        }
        """,
        "variables": {"q": query, "limit": limit, "offset": max(0, offset)},
    }

    try:
        if is_engine_circuit_open("api.printables.com"):
            return []
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://api.printables.com/graphql/",
                json=rich_gql,
                headers={"User-Agent": _BROWSER_UA},
            )
            record_engine_http_status("api.printables.com", resp.status_code, retry_after_header=(getattr(resp, "headers", None) or {}).get("Retry-After"))
            if resp.status_code in (403, 429) or is_engine_circuit_open("api.printables.com"):
                return []
            body = resp.json() if resp.status_code == 200 else {}
            if resp.status_code != 200 or body.get("errors"):
                resp = await client.post(
                    "https://api.printables.com/graphql/",
                    json=fallback_gql,
                    headers={"User-Agent": _BROWSER_UA},
                )
                record_engine_http_status("api.printables.com", resp.status_code, retry_after_header=(getattr(resp, "headers", None) or {}).get("Retry-After"))
                body = resp.json() if resp.status_code == 200 else {}

        items = (((body.get("data") or {}).get("result") or {}).get("items")) or []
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
                # Printables `printDuration` is reported in hours (e.g. "2.45")
                dur_hours = float(it.get("printDuration") or 0.0)
                dsec = int(round(dur_hours * 3600)) if dur_hours > 0 else 0
            except (ValueError, TypeError):
                dsec = 0
            try:
                rating = round(float(it.get("ratingAvg") or 0.0), 2)
            except (ValueError, TypeError):
                rating = 0.0

            out.append(
                {
                    "platform": "printables",
                    "platform_label": "Printables",
                    "id": pid,
                    "title": it.get("name") or f"Printables #{pid}",
                    "author": (it.get("user") or {}).get("publicUsername") or "Printables",
                    "thumbnail_url": thumb,
                    "likes": int(it.get("likesCount") or 0),
                    "downloads": int(it.get("downloadCount") or 0),
                    "prints_count": int(it.get("makesCount") or 0),
                    "makes_count": int(it.get("makesCount") or 0),
                    "rating": rating,
                    "weight_g": wg,
                    "duration_sec": dsec,
                    "has_3mf": False,
                    "web_url": f"https://www.printables.com/model/{pid}-{slug}",
                    "can_inspect": True,
                }
            )
        return out
    except Exception as exc:
        logger.debug("Printables search error: %s", exc)
        return []


async def search_thangs(query: str, page: int = 1, page_size: int = 25) -> list[dict[str, Any]]:
    """Searches Thangs v3 Meta-Index across free 3D models."""
    url = "https://thangs.com/api/models/v3/search-by-text"
    eff_q = (query or "").strip() or "3d print"
    params = {
        "searchTerm": eff_q,
        "scope": "all",
        "page": max(0, page - 1),
        "pageSize": min(30, max(5, page_size)),
        "freeModels": "true",
    }
    try:
        if is_engine_circuit_open("thangs.com"):
            return []
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(url, params=params, headers={"User-Agent": _BROWSER_UA, "Accept": "application/json"})
        record_engine_http_status("thangs.com", resp.status_code, retry_after_header=(getattr(resp, "headers", None) or {}).get("Retry-After"))
        if resp.status_code != 200:
            return []
        data = resp.json()
        results = data.get("results") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        out: list[dict[str, Any]] = []
        for r in (results or []):
            if not isinstance(r, dict):
                continue
            mid = str(r.get("modelId") or r.get("id") or "")
            if not mid:
                continue
            domain = str(r.get("domain") or "Thangs").strip()
            thumbs = r.get("thumbnails") or []
            raw_thumb = str(r.get("thumbnailUrl") or (thumbs[0] if thumbs else "") or "").strip()
            # Filter out deprecated Thangs GCS bucket URLs that consistently return HTTP 404
            thumb = "" if "storage.googleapis.com/thangs-thumbnails/" in raw_thumb else raw_thumb
            ftypes = [str(ft).lower() for ft in (r.get("fileTypes") or [])]
            is_native_thangs = domain.lower() == "thangs"
            web_u = str(r.get("modelPageUrl") or r.get("attributionUrl") or f"https://thangs.com/m/{mid}")
            dl_u = str(r.get("downloadUrl") or "")
            out.append(
                {
                    "platform": "thangs",
                    "platform_label": "Thangs" if is_native_thangs else f"Thangs • {domain}",
                    "id": mid,
                    "title": r.get("name") or r.get("modelTitle") or f"Thangs #{mid}",
                    "author": r.get("ownerUsername") or domain,
                    "thumbnail_url": thumb,
                    "likes": int(r.get("likesCount") or r.get("nLikes") or 0),
                    "downloads": int(r.get("downloadCount") or r.get("nDownloads") or 0),
                    "weight_g": 0.0,
                    "duration_sec": 0,
                    "has_3mf": "3mf" in ftypes,
                    "download_url": dl_u if dl_u.startswith("http") else "",
                    "web_url": web_u,
                    "can_inspect": is_native_thangs,
                }
            )
        return out
    except Exception as exc:
        logger.debug("Thangs search error: %s", exc)
        return []


async def inspect_thangs_model(model_id: str | int) -> dict[str, Any]:
    """Queries `https://thangs.com/api/models/{model_id}` for model metadata and `parts` file list."""
    clean_id = str(model_id or "").strip()
    if not re.fullmatch(r"\d{1,20}", clean_id):
        raise ValueError("Invalid Thangs model ID.")
    url = f"https://thangs.com/api/models/{clean_id}"
    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        resp = await client.get(url, headers={"User-Agent": _BROWSER_UA, "Accept": "application/json"})
        resp.raise_for_status()
        m = resp.json()

    parts_out: list[dict[str, Any]] = []
    for idx, p in enumerate(m.get("parts") or []):
        if not isinstance(p, dict):
            continue
        pname = str(p.get("originalFileName") or p.get("name") or f"part_{idx + 1}.stl")
        size_b = float(p.get("size") or 0.0)
        dl_url = str(p.get("downloadUrl") or "")
        parts_out.append(
            {
                "part_id": str(p.get("partIdentifier") or idx),
                "name": pname,
                "filename": Path(pname).name,
                "size_mb": round(size_b / (1024 * 1024), 2) if size_b > 0 else 0.0,
                "thumbnail_url": p.get("thumbnailUrl") or "",
                "download_url": dl_url if dl_url.startswith("http") else "",
            }
        )

    owner = m.get("owner")
    author = owner.get("username") if isinstance(owner, dict) else str(owner or "Thangs")
    attachments = m.get("attachments") or []
    cover = ""
    if isinstance(m.get("image"), str):
        cover = m["image"]
    elif attachments and isinstance(attachments[0], dict):
        cover = str(attachments[0].get("imageUrl") or attachments[0].get("thumbnailUrl") or "")
    elif parts_out and parts_out[0].get("thumbnail_url"):
        cover = parts_out[0]["thumbnail_url"]

    return {
        "platform": "thangs",
        "id": str(m.get("id") or clean_id),
        "title": m.get("name") or f"Thangs #{clean_id}",
        "description": (m.get("description") or "")[:600],
        "author": author,
        "cover_url": cover,
        "likes": int(m.get("likesCount") or 0),
        "downloads": int(m.get("downloadCount") or 0),
        "weight_g": round(float(m.get("weight") or 0.0), 1),
        "web_url": f"https://thangs.com/m/{clean_id}",
        "parts": parts_out[:50],
        "files": parts_out[:50],
    }


async def search_myminifactory(query: str, page: int = 1, sort: str = "smart") -> list[dict[str, Any]]:
    """Searches MyMiniFactory free 3D printable objects."""
    mmf_sort = "date" if sort == "newest" else "popularity"
    url = "https://www.myminifactory.com/search/fetch_search"
    params = {
        "query": (query or "").strip() or "3d print",
        "page": max(1, page),
        "only_free": 1,
        "price": "free",
        "sort": mmf_sort,
    }
    try:
        if is_engine_circuit_open("myminifactory.com"):
            return []
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(
                url,
                params=params,
                headers={
                    "User-Agent": _BROWSER_UA,
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
        record_engine_http_status("myminifactory.com", resp.status_code, retry_after_header=(getattr(resp, "headers", None) or {}).get("Retry-After"))
        if resp.status_code != 200:
            return []
        data = resp.json()
        raw_items = data.get("objectResults") or data.get("items") or []
        out: list[dict[str, Any]] = []
        for it in raw_items:
            if not isinstance(it, dict):
                continue
            price_obj = it.get("price")
            if isinstance(price_obj, dict):
                try:
                    if float(price_obj.get("value") or 0.0) > 0.001:
                        continue
                except (ValueError, TypeError):
                    pass
            oid = str(it.get("id") or "")
            if not oid:
                continue
            abs_u = str(it.get("absolute_url") or "").strip()
            slug = str(it.get("url") or "").strip()
            if abs_u.startswith("http"):
                web_u = abs_u
            elif abs_u.startswith("/"):
                web_u = f"https://www.myminifactory.com{abs_u}"
            elif slug:
                web_u = f"https://www.myminifactory.com/object/3d-print-{slug}"
            else:
                web_u = f"https://www.myminifactory.com/object/{oid}"
            views = int(it.get("visits") or 0)
            likes = int(it.get("likes") or max(0, views // 25))
            out.append(
                {
                    "platform": "myminifactory",
                    "platform_label": "MyMiniFactory",
                    "id": oid,
                    "title": it.get("name") or f"MyMiniFactory #{oid}",
                    "author": it.get("user_name") or it.get("user_username") or "MyMiniFactory",
                    "thumbnail_url": str(it.get("obj_img") or it.get("obj_original_img") or "").replace("\\/", "/"),
                    "likes": likes,
                    "downloads": views,
                    "weight_g": 0.0,
                    "duration_sec": 0,
                    "has_3mf": False,
                    "web_url": web_u,
                    "can_inspect": False,
                }
            )
        return out
    except Exception as exc:
        logger.debug("MyMiniFactory search error: %s", exc)
        return []


_nasa_tree_retry_after: float = 0.0


async def _search_nasa_3d_resources(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Searches official `nasa/NASA-3D-Resources` GitHub tree when query touches aerospace/NASA topics."""
    global _nasa_tree_cache, _nasa_tree_retry_after
    q_words = {w.lower() for w in re.split(r"\W+", query) if len(w) >= 3}
    if not (q_words & _SPACE_NASA_KEYWORDS):
        return []

    if _nasa_tree_cache is None and time.monotonic() >= _nasa_tree_retry_after and not is_engine_circuit_open("api.github.com"):
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                r = await client.get(
                    "https://api.github.com/repos/nasa/NASA-3D-Resources/git/trees/master?recursive=1",
                    headers={"User-Agent": "BambuSpool/6.5", "Accept": "application/vnd.github+json"},
                )
            record_engine_http_status("api.github.com", r.status_code, retry_after_header=(getattr(r, "headers", None) or {}).get("Retry-After"))
            if r.status_code == 200:
                _nasa_tree_cache = [
                    n for n in (r.json().get("tree") or [])
                    if isinstance(n, dict)
                    and n.get("type") == "blob"
                    and Path(str(n.get("path") or "")).suffix.lower() in {".stl", ".3mf", ".obj"}
                ]
            else:
                _nasa_tree_retry_after = time.monotonic() + 120.0
        except Exception:
            _nasa_tree_retry_after = time.monotonic() + 120.0

    if not _nasa_tree_cache:
        return []

    search_terms = [w for w in q_words if w not in {"nasa", "space", "kosmos"}] or ["apollo", "iss", "rover"]
    matched: list[dict[str, Any]] = []
    for node in _nasa_tree_cache:
        p_str = str(node.get("path") or "")
        p_low = p_str.lower()
        if any(term in p_low for term in search_terms):
            enc = "/".join(quote(seg, safe="") for seg in p_str.split("/"))
            raw_url = f"https://raw.githubusercontent.com/nasa/NASA-3D-Resources/master/{enc}"
            fname = Path(p_str).name
            pretty = Path(p_str).stem.replace("_", " ").replace("-", " ")
            matched.append(
                {
                    "platform": "github",
                    "platform_label": "NASA 3D Official",
                    "id": f"nasa:{p_str}",
                    "title": f"🚀 NASA 3D: {pretty}",
                    "author": "NASA",
                    "thumbnail_url": "https://avatars.githubusercontent.com/u/848102?v=4",
                    "likes": 450,
                    "downloads": 1200,
                    "weight_g": 0.0,
                    "duration_sec": 0,
                    "has_3mf": fname.lower().endswith(".3mf"),
                    "download_url": raw_url,
                    "filename": fname,
                    "web_url": f"https://github.com/nasa/NASA-3D-Resources/blob/master/{p_str}",
                    "can_inspect": False,
                }
            )
            if len(matched) >= limit:
                break
    return matched


async def search_github_3d_repos(
    query: str,
    limit: int = 18,
    page: int = 1,
    sort: str = "smart",
) -> list[dict[str, Any]]:
    """Searches GitHub open-source 3D printing repositories + official NASA 3D models for aerospace queries."""
    q_clean = (query or "").strip()
    gh_q = f"{q_clean} (stl OR 3mf OR 3d-printing)" if q_clean else "topic:3d-printing stars:>25"
    gh_sort = "updated" if sort == "newest" else "stars"

    nasa_task = _search_nasa_3d_resources(q_clean or "apollo", limit=6) if page == 1 else asyncio.sleep(0, result=[])

    async def _fetch_repos() -> list[dict[str, Any]]:
        if is_engine_circuit_open("api.github.com"):
            return []
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://api.github.com/search/repositories",
                    params={"q": gh_q, "sort": gh_sort, "per_page": limit, "page": max(1, page)},
                    headers={"User-Agent": "BambuSpool/6.5", "Accept": "application/vnd.github+json"},
                )
            record_engine_http_status("api.github.com", resp.status_code, retry_after_header=(getattr(resp, "headers", None) or {}).get("Retry-After"))
            if resp.status_code != 200:
                return []
            items = resp.json().get("items") or []
            out = []
            for it in items:
                full_name = it.get("full_name") or ""
                if not full_name:
                    continue
                owner = (it.get("owner") or {}).get("login") or "GitHub"
                avatar = (it.get("owner") or {}).get("avatar_url") or ""
                desc = (it.get("description") or "").strip()
                title = it.get("name") or full_name
                if desc:
                    title = f"{title} — {desc[:65]}"
                out.append(
                    {
                        "platform": "github",
                        "platform_label": "GitHub 3D / CAD",
                        "id": full_name,
                        "title": title,
                        "author": owner,
                        "thumbnail_url": avatar,
                        "likes": int(it.get("stargazers_count") or 0),
                        "downloads": int(it.get("forks_count") or 0),
                        "weight_g": 0.0,
                        "duration_sec": 0,
                        "has_3mf": "3mf" in desc.lower(),
                        "web_url": it.get("html_url") or f"https://github.com/{full_name}",
                        "can_inspect": True,
                    }
                )
            return out
        except Exception as exc:
            logger.debug("GitHub 3D search error: %s", exc)
            return []

    nasa_items, repo_items = await asyncio.gather(nasa_task, _fetch_repos())
    return [*nasa_items, *repo_items]


async def search_smithsonian_3d(query: str, page: int = 1, rows: int = 16) -> list[dict[str, Any]]:
    """Searches Smithsonian Open Access 3D API (`3d-api.si.edu`) for CC0 `.stl` / `.zip` 3D scans!"""
    url = "https://3d-api.si.edu/api/v1.0/content/file/search"
    params = {
        "q": (query or "").strip() or "apollo",
        "model_type": "stl",
        "rows": rows,
        "start": max(0, (page - 1) * rows),
    }
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(url, params=params, headers={"User-Agent": _BROWSER_UA})
        if resp.status_code != 200:
            return []
        raw_rows = resp.json().get("rows") or []
        out: list[dict[str, Any]] = []
        seen_pkgs: set[str] = set()
        for idx, r in enumerate(raw_rows):
            if not isinstance(r, dict):
                continue
            content = r.get("content") or {}
            dl_uri = str(content.get("uri") or "").strip()
            if not dl_uri.startswith("http"):
                continue
            model_pkg = str(content.get("model_url") or "")
            uuid = model_pkg.split(":", 1)[1] if ":" in model_pkg else f"si_{page}_{idx}"
            if uuid in seen_pkgs:
                continue
            seen_pkgs.add(uuid)
            title = str(r.get("title") or f"Smithsonian 3D #{uuid[:8]}").strip()
            fsize_mb = round(float(content.get("file_size") or 0.0) / (1024 * 1024), 2)
            fname = Path(urlparse(dl_uri).path).name or f"smithsonian_{uuid[:8]}.zip"
            thumb_u = (
                f"https://3d-api.si.edu/content/document/{model_pkg}/resources/{uuid}-image-thumb.jpg"
                if model_pkg.startswith("3d_package:")
                else ""
            )
            out.append(
                {
                    "platform": "smithsonian",
                    "platform_label": "Smithsonian 3D (CC0)",
                    "id": uuid,
                    "title": title,
                    "author": "Smithsonian Institution (CC0)",
                    "thumbnail_url": thumb_u,
                    "likes": 100,
                    "downloads": 250,
                    "weight_g": 0.0,
                    "duration_sec": 0,
                    "size_mb": fsize_mb,
                    "has_3mf": False,
                    "download_url": dl_uri,
                    "filename": fname,
                    "web_url": f"https://3d.si.edu/object/3d/{uuid}",
                    "can_inspect": False,
                }
            )
        return out
    except Exception as exc:
        logger.debug("Smithsonian 3D search error: %s", exc)
        return []


async def search_thingiverse_official(query: str, api_token: str, page: int = 1, per_page: int = 20) -> list[dict[str, Any]]:
    """Optional official Thingiverse REST API search when user supplies `thingiverse_api_token`."""
    tok = (api_token or "").strip()
    if not tok:
        return []
    url = f"https://api.thingiverse.com/search/{quote_plus(query)}"
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(
                url,
                params={"type": "things", "page": max(1, page), "per_page": per_page},
                headers={"Authorization": f"Bearer {tok}", "User-Agent": "BambuSpool/6.5"},
            )
        if resp.status_code != 200:
            return []
        hits = resp.json().get("hits") or []
        out: list[dict[str, Any]] = []
        for h in hits:
            if not isinstance(h, dict) or not h.get("id"):
                continue
            tid = str(h["id"])
            out.append(
                {
                    "platform": "thingiverse",
                    "platform_label": "Thingiverse",
                    "id": tid,
                    "title": h.get("name") or f"Thing #{tid}",
                    "author": (h.get("creator") or {}).get("name") or "Thingiverse",
                    "thumbnail_url": h.get("preview_image") or h.get("thumbnail") or "",
                    "likes": int(h.get("like_count") or 0),
                    "downloads": int(h.get("download_count") or h.get("collect_count") or 0),
                    "weight_g": 0.0,
                    "duration_sec": 0,
                    "has_3mf": False,
                    "web_url": h.get("public_url") or f"https://www.thingiverse.com/thing:{tid}",
                    "can_inspect": False,
                }
            )
        return out
    except Exception as exc:
        logger.debug("Thingiverse official API search skipped: %s", exc)
        return []


def _sync_unified_model_card_fields(item: dict[str, Any]) -> None:
    """Populate unified metric/spool aliases so PC UI, Android APK, Bookmarks, and Print Queue all read exact metadata."""
    wg = round(float(item.get("weight_g") or item.get("weight_grams") or item.get("grams") or 0.0), 1)
    dsec = int(item.get("duration_sec") or 0)
    dmin = int(item.get("duration_min") or (round(dsec / 60.0) if dsec > 0 else 0))
    item["weight_g"] = wg
    item["weight_grams"] = wg
    item["grams"] = wg
    item["duration_sec"] = dsec if dsec > 0 else (dmin * 60 if dmin > 0 else 0)
    item["duration_min"] = dmin
    item["print_minutes"] = dmin
    item["minutes"] = dmin
    lbl = str(item.get("matched_spool_label") or item.get("matched_spool") or "")
    item["matched_spool_label"] = lbl
    item["matched_spool"] = lbl
    item["spool_match_label"] = lbl
    item["enough_filament"] = item.get("spool_match_status") != "insufficient"


_MODEL_PA_FAMILY = {"NYLON", "PA", "PA6", "PA12", "PAHT", "PA-CF", "PA6-CF", "PA12-CF", "PAHT-CF", "PA6-GF"}


def _model_materials_compatible(req_mat: str, spool_mat: str) -> bool:
    a = (req_mat or "").strip().upper().strip().partition(" ")[0].replace("PET-G", "PETG")
    b = (spool_mat or "").strip().upper().strip().partition(" ")[0].replace("PET-G", "PETG")
    if not a or not b:
        return False
    if a == b:
        return True
    if a in _MODEL_PA_FAMILY and b in _MODEL_PA_FAMILY:
        return True
    if a.startswith(f"{b}-") or a.startswith(f"{b}+") or b.startswith(f"{a}-") or b.startswith(f"{a}+"):
        return True
    return False


def match_model_against_spools(
    item: dict[str, Any],
    spools: list[dict[str, Any]],
    default_cost_kg: float = 60.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
) -> None:
    """Mutates `item` in-place with `spool_match_status` ('ready' | 'other_color' | 'insufficient' | 'unknown'),
    `estimated_cost_pln`, `matched_spool_label`, and unified PC/Android metric aliases.
    """
    wg = float(item.get("weight_g") or item.get("weight_grams") or item.get("grams") or 0.0)
    dsec = int(item.get("duration_sec") or 0)
    fils = item.get("filaments") if isinstance(item.get("filaments"), list) else []
    item["duration_min"] = int(round(dsec / 60.0)) if dsec > 0 else int(item.get("duration_min") or 0)

    if wg <= 0 and not fils:
        item["spool_match_status"] = "unknown"
        item["estimated_cost_pln"] = None
        item["matched_spool_label"] = ""
        _sync_unified_model_card_fields(item)
        return

    active_spools = [sp for sp in spools if not sp.get("archived")]
    if not active_spools:
        en_pln = round(((dsec / 3600.0) * (avg_watts / 1000.0)) * energy_rate_kwh, 2) if dsec > 0 else 0.0
        fil_pln = round((wg / 1000.0) * default_cost_kg, 2) if wg > 0 else 0.0
        item["spool_match_status"] = "insufficient" if (wg > 0 or fils) else "unknown"
        item["estimated_cost_pln"] = round(fil_pln + en_pln, 2)
        item["matched_spool_label"] = ""
        _sync_unified_model_card_fields(item)
        return

    if fils:
        all_enough = True
        all_color_close = True
        fil_cost = 0.0
        primary_label = ""
        allocated_by_spool: dict[int, float] = {}
        raw_fil_sum = sum(max(0.0, float(f.get("grams") or 0.0)) for f in fils)
        fallback_each_g = (wg / len(fils)) if (raw_fil_sum <= 0.0 and wg > 0.0) else 0.0

        def _avail(sp: dict[str, Any]) -> float:
            base_av = float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0.0))
            return max(0.0, base_av - allocated_by_spool.get(int(sp["id"]), 0.0))

        for f in fils:
            fg = max(0.0, float(f.get("grams") or 0.0)) or fallback_each_g
            want_mat = str(f.get("type") or "PLA").strip()
            want_col = str(f.get("color") or "")
            mat_spools = [
                sp for sp in active_spools
                if _model_materials_compatible(want_mat, str(sp.get("material") or ""))
                and _avail(sp) >= (fg if fg > 0 else 1.0)
            ]
            if not mat_spools:
                all_enough = False
                fil_cost += (fg / 1000.0) * default_cost_kg
                continue
            best_sp = min(
                mat_spools,
                key=lambda sp: (
                    (color_distance(sp.get("hex") or sp.get("rgba") or "#FFFFFF", want_col) if want_col else 0.0)
                    - (12.0 if sp.get("assigned_slots") else 0.0),
                    -_avail(sp),
                ),
            )
            avail_before = _avail(best_sp)
            if fg > 0:
                allocated_by_spool[int(best_sp["id"])] = allocated_by_spool.get(int(best_sp["id"]), 0.0) + fg
            dist = color_distance(best_sp.get("hex") or best_sp.get("rgba") or "#FFFFFF", want_col) if want_col else 0.0
            if want_col and dist > 85.0:
                all_color_close = False
            rate = float(best_sp.get("effective_cost_per_kg") or best_sp.get("cost_per_kg") or default_cost_kg)
            fil_cost += (fg / 1000.0) * rate
            if not primary_label:
                primary_label = f"{best_sp.get('brand', '')} {best_sp.get('material', '')} {best_sp.get('color_name', '')} ({avail_before:.0f}g)".strip()

        en_pln = round(((dsec / 3600.0) * (avg_watts / 1000.0)) * energy_rate_kwh, 2) if dsec > 0 else 0.0
        item["estimated_cost_pln"] = round(fil_cost + en_pln, 2)
        item["matched_spool_label"] = primary_label
        item["spool_match_status"] = (
            "insufficient" if not all_enough else ("ready" if all_color_close else "other_color")
        )
        _sync_unified_model_card_fields(item)
        return

    # Single weight_g known without explicit color requirement (e.g. Printables / local library)
    req_single_mat = str(item.get("filament_type") or item.get("material") or "").strip()
    suff_spools = [
        sp for sp in active_spools
        if float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0.0)) >= wg
        and (not req_single_mat or _model_materials_compatible(req_single_mat, str(sp.get("material") or "")))
    ]
    if not suff_spools:
        en_pln = round(((dsec / 3600.0) * (avg_watts / 1000.0)) * energy_rate_kwh, 2) if dsec > 0 else 0.0
        item["spool_match_status"] = "insufficient"
        item["estimated_cost_pln"] = round((wg / 1000.0) * default_cost_kg + en_pln, 2)
        item["matched_spool_label"] = ""
        _sync_unified_model_card_fields(item)
        return

    # Prefer AMS-mounted PLA/PETG spool
    best_sp = sorted(
        suff_spools,
        key=lambda sp: (
            0 if sp.get("assigned_slots") else 1,
            0 if (sp.get("material") or "").upper() == "PLA" else 1,
            -float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0.0)),
        ),
    )[0]
    rate = float(best_sp.get("effective_cost_per_kg") or best_sp.get("cost_per_kg") or default_cost_kg)
    en_pln = round(((dsec / 3600.0) * (avg_watts / 1000.0)) * energy_rate_kwh, 2) if dsec > 0 else 0.0
    avail = float(best_sp.get("free_after_queue_g", best_sp.get("remaining_g") or 0.0))
    item["spool_match_status"] = "ready"
    item["estimated_cost_pln"] = round((wg / 1000.0) * rate + en_pln, 2)
    item["matched_spool_label"] = f"{best_sp.get('brand', '')} {best_sp.get('material', '')} {best_sp.get('color_name', '')} ({avail:.0f}g)".strip()
    _sync_unified_model_card_fields(item)


_SEARCH_NOISE_TOKENS = {
    "the", "for", "and", "with", "from", "into", "onto", "model", "models", "3d", "print", "printed", "printable",
    "na", "do", "pod", "dla", "nad", "przy", "ze", "od", "po", "bez", "lub", "oraz",
}


def _extract_relevance_tokens(q_str: str | None) -> list[str]:
    if not q_str:
        return []
    norm = _strip_pl_accents(q_str.lower())
    toks = [t for t in re.split(r"[^a-z0-9]+", norm) if len(t) >= 2 and t not in _SEARCH_NOISE_TOKENS]
    seen: list[str] = []
    for t in toks:
        if t not in seen:
            seen.append(t)
    return seen


def _token_hits_hay(hay_norm: str, hay_words: set[str], tok: str) -> bool:
    if tok in hay_words or tok in hay_norm:
        return True
    if len(tok) >= 4 and tok.endswith("s") and (tok[:-1] in hay_words or tok[:-1] in hay_norm):
        return True
    if len(tok) >= 5 and hay_norm.find(tok[: len(tok) - 1]) >= 0:
        return True
    return False


def _compute_smart_score(
    item: dict[str, Any],
    rank_idx: int,
    query_tokens: list[str] | None = None,
    alt_tokens: list[str] | None = None,
    phrases: list[str] | None = None,
) -> float:
    dl = max(0, int(item.get("downloads") or 0))
    lk = max(0, int(item.get("likes") or 0))
    pop = math.log1p(dl) * 10.5 + math.log1p(lk) * 9.0
    rel_bonus = max(0.0, 52.0 - rank_idx * 1.7)
    b_3mf = 14.0 if item.get("has_3mf") else 0.0
    b_spool = 12.0 if item.get("spool_match_status") == "ready" else (6.0 if item.get("spool_match_status") == "other_color" else 0.0)

    lex_bonus = 0.0
    q_toks = [t for t in (query_tokens or []) if t]
    a_toks = [t for t in (alt_tokens or []) if t]
    if q_toks or a_toks:
        title_norm = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", _strip_pl_accents(str(item.get("title") or "")))).strip()
        tags_raw = item.get("tags") if isinstance(item.get("tags"), list) else []
        extra_norm = _strip_pl_accents(f"{' '.join(str(x) for x in tags_raw)} {item.get('category') or ''} {item.get('author') or ''}")
        full_hay = f"{title_norm} {extra_norm}".strip()
        title_words = set(title_norm.split()) if title_norm else set()
        hay_words = set(re.split(r"[^a-z0-9]+", full_hay)) if full_hay else set()

        # Check verbatim multi-word phrase match in title
        phrase_hit = False
        for ph in (phrases or []):
            ph_norm = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", _strip_pl_accents(ph))).strip()
            if len(ph_norm) >= 4 and ph_norm in title_norm:
                lex_bonus += 72.0
                phrase_hit = True
                break

        def _ratio_for(tok_list: list[str]) -> tuple[float, float]:
            if not tok_list:
                return 0.0, 0.0
            t_hits = sum(1 for t in tok_list if _token_hits_hay(title_norm, title_words, t))
            h_hits = sum(1 for t in tok_list if _token_hits_hay(full_hay, hay_words, t))
            return t_hits / len(tok_list), h_hits / len(tok_list)

        t_rat_q, h_rat_q = _ratio_for(q_toks)
        t_rat_a, h_rat_a = _ratio_for(a_toks)
        best_title_ratio = max(t_rat_q, t_rat_a)
        best_hay_ratio = max(h_rat_q, h_rat_a)

        if best_title_ratio >= 0.999:
            lex_bonus += 58.0
        elif best_title_ratio > 0:
            lex_bonus += 44.0 * best_title_ratio
        elif best_hay_ratio > 0:
            lex_bonus += 24.0 * best_hay_ratio
        elif not phrase_hit and not all(t.isdigit() for t in (q_toks or a_toks)):
            lex_bonus -= 42.0

        for first_t in (q_toks[:1] + a_toks[:1]):
            if first_t and title_norm.startswith(first_t):
                lex_bonus += 14.0
                break

    return round(pop + rel_bonus + b_3mf + b_spool + lex_bonus, 2)


async def _run_engines_for_single_query(
    q_text: str,
    enabled_platforms: set[str],
    bambu_token: str | None,
    page: int,
    per_source: int,
    sort: str,
    only_3mf: bool,
    thingiverse_token: str,
    enrich_mw: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    offset = (page - 1) * per_source
    coros: dict[str, Any] = {}

    if "makerworld" in enabled_platforms:
        coros["makerworld"] = search_makerworld(
            q_text, bambu_token, limit=per_source, offset=offset, sort=sort, only_3mf=only_3mf, enrich_meta=enrich_mw
        )
    if "printables" in enabled_platforms:
        coros["printables"] = search_printables(q_text, limit=per_source, offset=offset, sort=sort)
    if "thangs" in enabled_platforms:
        coros["thangs"] = search_thangs(q_text, page=page, page_size=min(25, per_source))
    if "myminifactory" in enabled_platforms:
        coros["myminifactory"] = search_myminifactory(q_text, page=page, sort=sort)
    if "github" in enabled_platforms:
        coros["github"] = search_github_3d_repos(q_text, limit=min(18, per_source), page=page, sort=sort)
    if "smithsonian" in enabled_platforms:
        coros["smithsonian"] = search_smithsonian_3d(q_text, page=page, rows=16)
    if "thingiverse" in enabled_platforms and thingiverse_token:
        coros["thingiverse"] = search_thingiverse_official(q_text, thingiverse_token, page=page, per_page=20)

    keys = list(coros.keys())
    results = await asyncio.gather(*[coros[k] for k in keys], return_exceptions=True)
    by_plat: dict[str, list[dict[str, Any]]] = {}
    for k, res in zip(keys, results):
        by_plat[k] = res if isinstance(res, list) else []
    return by_plat


def compute_finish_by_max_minutes(finish_by_hhmm: str, warmup_minutes: int = 12) -> int:
    """Computes available print duration in minutes from now until `HH:MM` (minus printer warmup)."""
    raw = (finish_by_hhmm or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", raw)
    if not m:
        return 0
    hh, mm = int(m.group(1)), int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return 0
    now = datetime.now()
    target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if target <= now + timedelta(minutes=2):
        target += timedelta(days=1)
    diff_min = int((target - now).total_seconds() // 60) - max(0, int(warmup_minutes))
    return max(5, diff_min)


def enrich_model_pro_metadata(
    item: dict[str, Any],
    spools: list[dict[str, Any]],
    printer_bed_mm: tuple[int, int, int] = (180, 180, 180),
    warmup_minutes: int = 12,
    gamification_enabled: bool = True,
) -> None:
    """Enriches `item` in-place with AMS palette match %, ETA HH:MM, Spool Killer %, and 24-filter flags."""
    title = str(item.get("title") or "")
    tl = title.lower()
    plat = str(item.get("platform") or "").lower()
    wg = float(item.get("weight_g") or 0.0)
    dmin = int(item.get("duration_min") or 0)
    dl = max(0, int(item.get("downloads") or 0))
    lk = max(0, int(item.get("likes") or 0))
    fils = item.get("filaments") if isinstance(item.get("filaments"), list) else []

    if dmin > 0:
        eta_dt = datetime.now() + timedelta(minutes=warmup_minutes + dmin)
        item["finish_eta_hhmm"] = eta_dt.strftime("%H:%M")
    else:
        item["finish_eta_hhmm"] = ""

    fil_colors = {str(f.get("color") or "").upper() for f in fils if f.get("color")}
    is_mc = bool(
        item.get("multicolor")
        or len(fils) >= 2
        or len(fil_colors) >= 2
        or any(k in tl for k in ("multicolor", "multi-color", "ams", "hueforge", "4 color", "4-color", "dual color", "wielokolor"))
    )
    item["is_multicolor"] = is_mc

    is_vase = bool(
        item.get("vase_mode")
        or any(k in tl for k in ("vase mode", "spiral vase", "vase", "spiral", "wazon"))
    )
    item["is_vase_mode"] = is_vase

    no_sup = bool(
        item.get("no_supports")
        or is_vase
        or any(
            k in tl
            for k in (
                "no support", "support-free", "support free", "supportless", "zero support",
                "print in place", "print-in-place", "kit card", "kitcard", "gridfinity",
                "flexi", "articulated", "coaster", "swatch", "bookmark", "clip", "box", "holder",
            )
        )
    )
    item["no_supports"] = no_sup

    needs_hw = any(k in tl for k in ("m3x", "m4x", "608zz", "magnet 6x", "heat-set", "threaded insert", "led kit"))
    no_hw = bool(
        item.get("no_hardware")
        or (
            not needs_hw
            and any(
                k in tl
                for k in (
                    "no hardware", "hardware-free", "snap fit", "snap-fit", "print in place",
                    "print-in-place", "compliant", "kit card", "vase", "clip", "one piece", "100% printed",
                )
            )
        )
    )
    item["no_hardware"] = no_hw

    is_open = bool(
        plat in ("smithsonian", "github")
        or any(k in tl for k in ("cc0", "public domain", "open source", "openscad", "parametric", "mit license"))
    )
    item["is_open_license"] = is_open

    bx = int(printer_bed_mm[0] if printer_bed_mm else 180)
    not_mini = bx <= 185 and (
        any(k in tl for k in ("not for a1 mini", "p1s/x1c only", "256x256 only", "h2d only"))
        or wg > 620.0
    )
    item["fits_active_bed"] = not not_mini

    raw_rating = float(item.get("rating") or 0.0)
    if raw_rating > 0:
        eff_rating = round(raw_rating, 2)
    elif dl >= 10 or lk >= 5:
        ratio = lk / max(10.0, float(dl))
        eff_rating = round(min(4.95, 3.85 + min(1.1, ratio * 4.5 + math.log10(max(1, lk)) * 0.14)), 2)
    else:
        eff_rating = 0.0
    item["effective_rating"] = eff_rating
    if raw_rating <= 0 and eff_rating > 0:
        item["rating"] = eff_rating

    active_spools_enr = [s for s in (spools or []) if not s.get("archived")]
    ams_spools = [s for s in active_spools_enr if s.get("assigned_slots") and float(s.get("free_after_queue_g", s.get("remaining_g") or 0)) > 5]
    pool = ams_spools or [s for s in active_spools_enr if float(s.get("free_after_queue_g", s.get("remaining_g") or 0)) > 5]
    ams_pct = 0
    if pool:
        if fils:
            scores = []
            for f in fils:
                fg = max(1.0, float(f.get("grams") or 0.0))
                fmat = str(f.get("type") or "PLA").upper().strip().partition(" ")[0]
                fcol = str(f.get("color") or "")
                cands = [
                    sp for sp in pool
                    if (sp.get("material") or "").upper().strip().partition(" ")[0] == fmat
                    and float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0)) >= fg
                ]
                if not cands:
                    scores.append(0.0)
                elif not fcol:
                    scores.append(100.0 if ams_spools else 80.0)
                else:
                    best_d = min(color_distance(sp.get("hex") or "#FFFFFF", fcol) for sp in cands)
                    col_sc = max(35.0, 100.0 - best_d * 0.48)
                    scores.append(col_sc if ams_spools else col_sc * 0.85)
            ams_pct = int(round(sum(scores) / max(1, len(scores))))
        elif wg > 0:
            has_ams_ready = any(float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0)) >= wg for sp in ams_spools)
            has_any_ready = any(float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0)) >= wg for sp in pool)
            ams_pct = 96 if has_ams_ready else (76 if has_any_ready else 0)
        else:
            ams_pct = 80 if ams_spools else 55
    item["ams_palette_match_pct"] = ams_pct
    item["ams_palette_badge"] = f"🎨 {ams_pct}% AMS" if ams_pct >= 75 else ""

    sk_pct = 0.0
    if wg > 0 and active_spools_enr:
        for sp in active_spools_enr:
            avail = float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0.0))
            if avail >= wg and 8.0 <= avail <= 300.0:
                use_ratio = (wg / avail) * 100.0
                if use_ratio > sk_pct:
                    sk_pct = round(min(100.0, use_ratio), 1)
    item["spool_killer_pct"] = sk_pct

    if not gamification_enabled:
        item["xp_reward"] = 0
    elif not item.get("xp_reward"):
        xp_est = 75 + (25 if item.get("has_3mf") else 0) + (25 if is_mc else 0) + min(95, int(wg * 0.35))
        item["xp_reward"] = int(xp_est)


def passes_pro_filters_24(
    item: dict[str, Any],
    *,
    only_3mf: bool = False,
    only_my_spools: bool = False,
    match_ams_palette: bool = False,
    spool_killer_mode: bool = False,
    spool_id: int = 0,
    selected_spool: dict[str, Any] | None = None,
    material: str = "",
    min_grams: float = 0.0,
    max_grams: float = 0.0,
    min_minutes: int = 0,
    max_minutes: int = 0,
    max_cost_pln: float = 0.0,
    no_supports: bool = False,
    no_hardware: bool = False,
    multicolor_only: bool = False,
    single_color_only: bool = False,
    vase_mode_only: bool = False,
    fits_active_bed: bool = False,
    hide_printed: bool = False,
    printed_norms: set[str] | None = None,
    dismissed_keys: set[str] | None = None,
    only_bookmarked: bool = False,
    can_inspect_only: bool = False,
    min_rating: float = 0.0,
    min_downloads: int = 0,
    min_likes: int = 0,
    open_license_only: bool = False,
) -> bool:
    if only_3mf and not item.get("has_3mf"):
        return False
    if only_my_spools and item.get("spool_match_status") not in ("ready", "other_color"):
        return False
    if match_ams_palette and int(item.get("ams_palette_match_pct") or 0) < 75:
        return False
    if spool_killer_mode and float(item.get("spool_killer_pct") or 0.0) < 20.0:
        return False

    wg = float(item.get("weight_g") or 0.0)
    dsec = int(item.get("duration_sec") or 0)
    dmin = int(round(dsec / 60.0)) if dsec > 0 else int(item.get("duration_min") or 0)
    cost_pln = float(item.get("estimated_cost_pln") or 0.0)
    tl = str(item.get("title") or "").lower()
    fils = item.get("filaments") if isinstance(item.get("filaments"), list) else []

    if spool_id and selected_spool:
        sp_avail = float(selected_spool.get("free_after_queue_g", selected_spool.get("remaining_g") or 0.0))
        sp_mat = str(selected_spool.get("material") or "PLA").upper().strip().partition(" ")[0]
        if wg > 0 and wg > sp_avail:
            return False
        if fils:
            f_mats = {str(f.get("type") or "PLA").upper().strip().partition(" ")[0] for f in fils}
            if sp_mat not in f_mats:
                return False

    if material:
        m_up = material.strip().upper()
        fil_str = " ".join(str(f.get("type") or "") for f in fils).upper()
        combined_mat = f"{fil_str} {tl.upper()}"
        if m_up in ("ABS/ASA", "ABS", "ASA"):
            if not any(x in combined_mat for x in ("ABS", "ASA")):
                return False
        elif m_up in ("SILK/MATTE", "SILK", "MATTE"):
            if not any(x in combined_mat for x in ("SILK", "MATTE", "VASE", "DRAGON", "LOW POLY")):
                return False
        elif m_up == "CF":
            if not any(x in combined_mat for x in ("CF", "CARBON", "PAHT", "PET-CF", "PLA-CF", "PETG-CF")):
                return False
        elif m_up in ("TPU", "PETG"):
            if m_up not in combined_mat:
                return False
        elif m_up == "PLA":
            if fils and not any("PLA" in str(f.get("type") or "PLA").upper() for f in fils):
                return False
        else:
            if m_up not in combined_mat:
                return False

    if min_grams > 0 and wg < min_grams:
        return False
    if max_grams > 0 and (wg <= 0 or wg > max_grams):
        return False
    if min_minutes > 0 and dmin < min_minutes:
        return False
    if max_minutes > 0 and (dmin <= 0 or dmin > max_minutes):
        return False
    if max_cost_pln > 0 and (cost_pln <= 0 or cost_pln > max_cost_pln):
        return False

    if no_supports and not item.get("no_supports"):
        return False
    if no_hardware and not item.get("no_hardware"):
        return False
    if multicolor_only and not item.get("is_multicolor"):
        return False
    if single_color_only and item.get("is_multicolor"):
        return False
    if vase_mode_only and not item.get("is_vase_mode"):
        return False
    if fits_active_bed and not item.get("fits_active_bed", True):
        return False
    if only_bookmarked and not item.get("is_bookmarked"):
        return False
    if can_inspect_only and not (item.get("can_inspect") or item.get("download_url")):
        return False
    if min_rating > 0 and float(item.get("effective_rating") or item.get("rating") or 0.0) < min_rating:
        return False
    if min_downloads > 0 and int(item.get("downloads") or 0) < min_downloads:
        return False
    if min_likes > 0 and int(item.get("likes") or 0) < min_likes:
        return False
    if open_license_only and not item.get("is_open_license"):
        return False

    if hide_printed:
        plat = str(item.get("platform") or "").lower()
        eid = str(item.get("id") or "")
        mkey = f"{plat}:{eid}"
        if dismissed_keys and mkey in dismissed_keys:
            return False
        if printed_norms:
            nt = re.sub(r"[^a-z0-9ąćęłńóśźż]+", " ", tl).strip()
            if nt and nt in printed_norms:
                return False

    return True


SORT_MODES_28: tuple[str, ...] = (
    "smart", "taste", "ready_now", "ams_match", "spool_killer", "xp", "next_upgrade",
    "fastest", "longest", "time_of_day", "night_safe", "quick_win",
    "cheapest", "priciest", "lightest", "heaviest", "roi", "zero_waste",
    "downloads", "likes", "makes", "proven_ratio", "viral_ratio", "rating", "hidden_gems", "newest", "small_bed", "random",
)


def sort_models_28(
    items: list[dict[str, Any]],
    sort_mode: str,
    taste_keywords: list[str] | None = None,
    seed: int = 0,
) -> list[dict[str, Any]]:
    s = (sort_mode or "smart").strip().lower()
    if s == "prints":
        s = "makes"
    out = list(items)
    if not out:
        return out

    tkws = [k.lower() for k in (taste_keywords or []) if k]
    cur_h = datetime.now().hour

    if s == "smart":
        out.sort(key=lambda x: float(x.get("smart_score") or 0.0), reverse=True)
    elif s == "taste":
        def _taste_sc(x: dict[str, Any]) -> float:
            tl = str(x.get("title") or "").lower()
            kw_hits = sum(18.0 for k in tkws if k in tl)
            lane_b = 25.0 if x.get("rec_lane") in ("for_you", "recent_inspired") else 0.0
            return kw_hits + lane_b + float(x.get("smart_score") or 0.0)
        out.sort(key=_taste_sc, reverse=True)
    elif s == "ready_now":
        out.sort(
            key=lambda x: (
                1 if x.get("spool_match_status") == "ready" else 0,
                int(x.get("ams_palette_match_pct") or 0),
                1 if x.get("has_3mf") else 0,
                float(x.get("smart_score") or 0.0),
            ),
            reverse=True,
        )
    elif s == "ams_match":
        out.sort(
            key=lambda x: (
                int(x.get("ams_palette_match_pct") or 0),
                1 if x.get("is_multicolor") else 0,
                float(x.get("smart_score") or 0.0),
            ),
            reverse=True,
        )
    elif s == "spool_killer":
        out.sort(
            key=lambda x: (
                float(x.get("spool_killer_pct") or 0.0),
                1 if 0 < float(x.get("weight_g") or 0.0) <= 95.0 else 0,
                float(x.get("smart_score") or 0.0),
            ),
            reverse=True,
        )
    elif s == "xp":
        out.sort(key=lambda x: (int(x.get("xp_reward") or 0), float(x.get("smart_score") or 0.0)), reverse=True)
    elif s == "next_upgrade":
        upg_kws = ("bambu", "a1", "p1s", "x1c", "ams", "poop", "ptfe", "scraper", "desiccant", "nozzle", "gridfinity", "skadis")
        out.sort(
            key=lambda x: (
                sum(25 for k in upg_kws if k in str(x.get("title") or "").lower()),
                float(x.get("smart_score") or 0.0),
            ),
            reverse=True,
        )
    elif s == "fastest":
        out.sort(
            key=lambda x: (
                0 if int(x.get("duration_sec") or 0) > 0 else 1,
                int(x.get("duration_sec") or 9999999) if int(x.get("duration_sec") or 0) > 0 else 9999999,
            )
        )
    elif s == "longest":
        out.sort(key=lambda x: (int(x.get("duration_sec") or 0), float(x.get("weight_g") or 0.0)), reverse=True)
    elif s == "time_of_day":
        ideal_min = 260 if (cur_h >= 22 or cur_h < 6) else (35 if cur_h < 12 else (110 if cur_h < 18 else 75))
        def _tod_sc(x: dict[str, Any]) -> float:
            dm = int(x.get("duration_min") or 0)
            if dm <= 0:
                return -9999.0 + float(x.get("smart_score") or 0.0) * 0.1
            dist = abs(dm - ideal_min)
            return max(0.0, 220.0 - dist) + float(x.get("smart_score") or 0.0) * 0.4
        out.sort(key=_tod_sc, reverse=True)
    elif s == "night_safe":
        def _night_sc(x: dict[str, Any]) -> float:
            dm = int(x.get("duration_min") or 0)
            dur_ok = 80.0 if 120 <= dm <= 660 else (30.0 if dm > 660 else 0.0)
            sup_b = 45.0 if x.get("no_supports") else 0.0
            sp_b = 25.0 if x.get("spool_match_status") == "ready" else 0.0
            return dur_ok + sup_b + sp_b + float(x.get("smart_score") or 0.0) * 0.5
        out.sort(key=_night_sc, reverse=True)
    elif s == "quick_win":
        def _qw_sc(x: dict[str, Any]) -> float:
            dm = int(x.get("duration_min") or 0)
            wg = float(x.get("weight_g") or 0.0)
            fast_b = 90.0 if (0 < dm <= 50 or (dm == 0 and 0 < wg <= 25)) else 0.0
            ready_b = 35.0 if x.get("spool_match_status") == "ready" else 0.0
            return fast_b + ready_b + float(x.get("smart_score") or 0.0) * 0.6
        out.sort(key=_qw_sc, reverse=True)
    elif s == "cheapest":
        out.sort(
            key=lambda x: (
                0 if float(x.get("estimated_cost_pln") or 0.0) > 0 else 1,
                float(x.get("estimated_cost_pln") or 999999.0) if float(x.get("estimated_cost_pln") or 0.0) > 0 else 999999.0,
            )
        )
    elif s == "priciest":
        out.sort(key=lambda x: (float(x.get("estimated_cost_pln") or 0.0), float(x.get("weight_g") or 0.0)), reverse=True)
    elif s == "lightest":
        out.sort(
            key=lambda x: (
                0 if float(x.get("weight_g") or 0.0) > 0 else 1,
                float(x.get("weight_g") or 999999.0) if float(x.get("weight_g") or 0.0) > 0 else 999999.0,
            )
        )
    elif s == "heaviest":
        out.sort(key=lambda x: float(x.get("weight_g") or 0.0), reverse=True)
    elif s == "roi":
        roi_kws = ("vase", "lamp", "planter", "stand", "coaster", "gift", "dragon", "holder", "hueforge", "jewelry", "rose")
        def _roi_sc(x: dict[str, Any]) -> float:
            tl = str(x.get("title") or "").lower()
            cost = max(0.8, float(x.get("estimated_cost_pln") or 4.5))
            kw_b = 45.0 if any(k in tl for k in roi_kws) else 0.0
            pop = math.log1p(int(x.get("likes") or 0)) * 12.0 + math.log1p(int(x.get("downloads") or 0)) * 8.0
            return (pop + kw_b) / math.sqrt(cost)
        out.sort(key=_roi_sc, reverse=True)
    elif s == "zero_waste":
        out.sort(
            key=lambda x: (
                0 if 0 < float(x.get("weight_g") or 0.0) <= 25.0 else (1 if float(x.get("weight_g") or 0.0) > 25.0 else 2),
                float(x.get("weight_g") or 9999.0) if float(x.get("weight_g") or 0.0) > 0 else 9999.0,
                -float(x.get("smart_score") or 0.0),
            )
        )
    elif s == "downloads":
        out.sort(key=lambda x: int(x.get("downloads") or 0), reverse=True)
    elif s == "likes":
        out.sort(key=lambda x: int(x.get("likes") or 0), reverse=True)
    elif s == "makes":
        out.sort(key=lambda x: int(x.get("prints_count") or x.get("makes_count") or x.get("downloads") or 0), reverse=True)
    elif s == "proven_ratio":
        def _prov_sc(x: dict[str, Any]) -> float:
            pr = int(x.get("prints_count") or x.get("makes_count") or 0)
            dl = max(15, int(x.get("downloads") or 0))
            return (pr / dl) * 100.0 + math.log1p(pr) * 6.0
        out.sort(key=_prov_sc, reverse=True)
    elif s == "viral_ratio":
        def _vir_sc(x: dict[str, Any]) -> float:
            lk = int(x.get("likes") or 0)
            dl = max(15, int(x.get("downloads") or 0))
            return (lk / dl) * 100.0 + math.log1p(lk) * 5.0
        out.sort(key=_vir_sc, reverse=True)
    elif s == "rating":
        out.sort(key=lambda x: (float(x.get("effective_rating") or x.get("rating") or 0.0), int(x.get("likes") or 0)), reverse=True)
    elif s == "hidden_gems":
        def _gem_sc(x: dict[str, Any]) -> float:
            dl = int(x.get("downloads") or 0)
            lk = int(x.get("likes") or 0)
            sweet = 65.0 if 25 <= dl <= 3500 else (20.0 if dl < 25 else 0.0)
            ratio = (lk / max(10, dl)) * 120.0
            return sweet + min(90.0, ratio) + (15.0 if x.get("has_3mf") else 0.0)
        out.sort(key=_gem_sc, reverse=True)
    elif s == "newest":
        pass
    elif s == "small_bed":
        out.sort(
            key=lambda x: (
                1 if x.get("fits_active_bed", True) else 0,
                1 if 0 < float(x.get("weight_g") or 0.0) <= 140.0 else 0,
                float(x.get("smart_score") or 0.0),
            ),
            reverse=True,
        )
    elif s == "random":
        rng = random.Random(seed if seed else int(datetime.now().timestamp() // 15))
        rng.shuffle(out)
    else:
        out.sort(key=lambda x: float(x.get("smart_score") or 0.0), reverse=True)

    return out


async def search_similar_models(
    *,
    title: str,
    author: str = "",
    platform: str = "",
    exclude_id: str = "",
    bambu_token: str | None = None,
    spools: list[dict[str, Any]] | None = None,
    bookmarked_keys: set[tuple[str, str]] | None = None,
    default_cost_kg: float = 60.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
    gamification_enabled: bool = True,
) -> dict[str, Any]:
    raw_t = re.sub(r"\b(v\d+(?:\.\d+)*|3mf|stl|model|print|free|for|the|and|with)\b", " ", (title or ""), flags=re.I)
    words = [w for w in re.split(r"[^A-Za-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻ-]+", raw_t) if len(w) >= 3][:4]
    core_q = " ".join(words).strip() or (title or "3d gadget")[:36]
    en_q = await expand_query_pl_en(core_q, bilingual=True)
    q_final = en_q or core_q

    clean_author = (author or "").strip()
    generic_authors = {"makerworld", "printables", "thangs", "myminifactory", "github", "smithsonian institution (cc0)", "nasa", ""}
    has_real_author = clean_author.lower() not in generic_authors and len(clean_author) >= 3

    tasks: list[Any] = [
        search_makerworld(q_final, bambu_token, limit=18, sort="downloads", enrich_meta=True),
        search_printables(q_final, limit=16, sort="downloads"),
        search_thangs(q_final, page=1, page_size=14),
    ]
    if has_real_author:
        tasks.append(search_makerworld(clean_author, bambu_token, limit=10, sort="downloads", enrich_meta=True))
        tasks.append(search_printables(clean_author, limit=10, sort="downloads"))

    lists = await asyncio.gather(*tasks, return_exceptions=True)
    spools_list = spools or []
    bm_set = bookmarked_keys or set()
    norm_orig = re.sub(r"\W+", "", (title or "").lower())

    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    ordered_buckets = []
    if has_real_author and len(lists) >= 5:
        ordered_buckets.extend([lists[3], lists[4]])
    ordered_buckets.extend(lists[:3])

    sim_q_tokens = _extract_relevance_tokens(q_final)
    sim_alt_tokens = _extract_relevance_tokens(core_q)
    sim_phrases = [p for p in (q_final, core_q) if p and " " in p.strip()]
    for b in ordered_buckets:
        if not isinstance(b, list):
            continue
        for idx, it in enumerate(b):
            plat = str(it.get("platform") or "")
            eid = str(it.get("id") or "")
            k = f"{plat}:{eid}"
            if not eid or k in seen:
                continue
            if exclude_id and eid == str(exclude_id) and (not platform or plat == platform.lower()):
                continue
            if norm_orig and re.sub(r"\W+", "", str(it.get("title") or "").lower()) == norm_orig and plat == platform.lower():
                continue
            seen.add(k)
            cand = dict(it)
            match_model_against_spools(
                cand, spools_list, default_cost_kg=default_cost_kg, energy_rate_kwh=energy_rate_kwh, avg_watts=avg_watts
            )
            cand["is_bookmarked"] = (plat, eid) in bm_set
            cand["smart_score"] = _compute_smart_score(cand, idx, query_tokens=sim_q_tokens, alt_tokens=sim_alt_tokens, phrases=sim_phrases)
            enrich_model_pro_metadata(cand, spools_list, gamification_enabled=gamification_enabled)
            if has_real_author and clean_author.lower() in str(cand.get("author") or "").lower():
                cand["same_author"] = True
                cand["smart_score"] = round(float(cand["smart_score"]) + 30.0, 2)
            merged.append(cand)

    merged.sort(key=lambda x: (1 if x.get("same_author") else 0, float(x.get("smart_score") or 0.0)), reverse=True)
    return {
        "ok": True,
        "source_title": title,
        "author": clean_author if has_real_author else "",
        "query_used": q_final,
        "total": len(merged),
        "items": merged[:48],
    }


async def search_all_3d_platforms(
    query: str,
    bambu_token: str | None,
    platform_filter: str = "all",
    page: int = 1,
    per_source: int = 28,
    sort: str = "smart",
    only_3mf: bool = False,
    only_my_spools: bool = False,
    match_ams_palette: bool = False,
    spool_killer_mode: bool = False,
    spool_id: int = 0,
    material: str = "",
    min_grams: float = 0.0,
    max_grams: float = 0.0,
    min_minutes: int = 0,
    max_minutes: int = 0,
    finish_by_hhmm: str = "",
    max_cost_pln: float = 0.0,
    no_supports: bool = False,
    no_hardware: bool = False,
    multicolor_only: bool = False,
    single_color_only: bool = False,
    vase_mode_only: bool = False,
    fits_active_bed: bool = False,
    hide_printed: bool = False,
    only_bookmarked: bool = False,
    can_inspect_only: bool = False,
    min_rating: float = 0.0,
    min_downloads: int = 0,
    min_likes: int = 0,
    open_license_only: bool = False,
    bilingual: bool = True,
    spools: list[dict[str, Any]] | None = None,
    bookmarked_keys: set[tuple[str, str]] | None = None,
    printed_norms: set[str] | None = None,
    dismissed_keys: set[str] | None = None,
    taste_keywords: list[str] | None = None,
    printer_bed_mm: tuple[int, int, int] = (180, 180, 180),
    gamification_enabled: bool = True,
    default_cost_kg: float = 60.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
    thingiverse_token: str = "",
) -> dict[str, Any]:
    orig_q = (query or "").strip()
    is_all_time_top = orig_q == ""
    page = max(1, int(page or 1))
    sort_clean = (sort or "smart").strip().lower()

    eff_max_minutes = int(max_minutes or 0)
    if finish_by_hhmm:
        fb_mins = compute_finish_by_max_minutes(finish_by_hhmm, warmup_minutes=12)
        if fb_mins > 0:
            eff_max_minutes = min(eff_max_minutes, fb_mins) if eff_max_minutes > 0 else fb_mins

    mw_match = re.search(r"makerworld\.com/(?:[a-z-]+/)?models/(\d+)", orig_q, re.IGNORECASE) if orig_q else None
    pr_match = re.search(r"printables\.com/model/(\d+)", orig_q, re.IGNORECASE) if orig_q else None
    gh_match = re.search(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", orig_q, re.IGNORECASE) if orig_q else None

    all_six = {"makerworld", "printables", "thangs", "myminifactory", "github", "smithsonian"}
    if thingiverse_token:
        all_six.add("thingiverse")

    pf_clean = (platform_filter or "all").strip().lower()
    if pf_clean in ("all", ""):
        enabled_platforms = set(all_six)
    else:
        requested = {p.strip() for p in pf_clean.split(",") if p.strip()}
        enabled_platforms = requested & (all_six | {"thingiverse"})
        if not enabled_platforms:
            enabled_platforms = set(all_six)

    en_q: str | None = None
    if orig_q and bilingual and not (mw_match or pr_match or gh_match):
        en_q = await expand_query_pl_en(orig_q, bilingual=True)

    primary_q = (
        mw_match.group(1) if mw_match else (pr_match.group(1) if pr_match else (gh_match.group(1) if gh_match else (en_q if en_q is not None else orig_q)))
    )
    engine_sort = "downloads" if (is_all_time_top and sort_clean == "smart") else sort_clean

    if orig_q and en_q and en_q.lower() != orig_q.lower():
        # Search in parallel for English expanded query (full budget) + original Polish query (secondary budget)
        en_task = _run_engines_for_single_query(
            en_q, enabled_platforms, bambu_token, page, per_source, engine_sort, only_3mf, thingiverse_token, enrich_mw=True
        )
        pl_task = _run_engines_for_single_query(
            orig_q,
            enabled_platforms & {"makerworld", "printables", "thangs"},
            bambu_token,
            page,
            max(10, per_source // 2),
            engine_sort,
            only_3mf,
            thingiverse_token,
            enrich_mw=False,
        )
        by_plat_en, by_plat_pl = await asyncio.gather(en_task, pl_task)
        by_plat: dict[str, list[dict[str, Any]]] = {}
        for plat in enabled_platforms:
            merged_list: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            for src_list in (by_plat_en.get(plat) or [], by_plat_pl.get(plat) or []):
                for item in src_list:
                    iid = str(item.get("id") or "")
                    if iid and iid not in seen_ids:
                        seen_ids.add(iid)
                        merged_list.append(item)
            by_plat[plat] = merged_list
        if "makerworld" in by_plat and by_plat["makerworld"]:
            unenriched_mw = [it for it in by_plat["makerworld"] if not it.get("weight_g")][:14]
            if unenriched_mw:
                await _enrich_makerworld_items_meta(unenriched_mw, bambu_token)
    else:
        by_plat = await _run_engines_for_single_query(
            primary_q, enabled_platforms, bambu_token, page, per_source, engine_sort, only_3mf, thingiverse_token, enrich_mw=True
        )
        if "makerworld" in by_plat and by_plat["makerworld"]:
            unenriched_mw = [it for it in by_plat["makerworld"] if not it.get("weight_g")][:14]
            if unenriched_mw:
                await _enrich_makerworld_items_meta(unenriched_mw, bambu_token)

    spools_list = spools or []
    selected_sp = next((s for s in spools_list if int(s["id"]) == int(spool_id)), None) if spool_id else None
    bm_set = bookmarked_keys or set()
    raw_source_counts = {k: len(v) for k, v in by_plat.items()}
    any_full_page = any(
        len(by_plat.get(k) or []) >= (14 if k in ("smithsonian", "github") else 18)
        for k in by_plat
    )

    # Enrich & filter items per platform
    rel_primary_tokens = _extract_relevance_tokens(primary_q) if not is_all_time_top else []
    rel_orig_tokens = _extract_relevance_tokens(orig_q) if (orig_q and not (mw_match or pr_match or gh_match)) else []
    rel_phrases = [p for p in (en_q, orig_q) if p and not (mw_match or pr_match or gh_match) and len(p.strip()) >= 4]
    filtered_by_plat: dict[str, list[dict[str, Any]]] = {}
    for plat, plist in by_plat.items():
        kept: list[dict[str, Any]] = []
        for idx, item in enumerate(plist):
            match_model_against_spools(
                item,
                spools_list,
                default_cost_kg=default_cost_kg,
                energy_rate_kwh=energy_rate_kwh,
                avg_watts=avg_watts,
            )
            item["is_bookmarked"] = (str(item.get("platform")), str(item.get("id"))) in bm_set
            item["smart_score"] = _compute_smart_score(
                item,
                idx,
                query_tokens=rel_primary_tokens,
                alt_tokens=rel_orig_tokens,
                phrases=rel_phrases,
            )
            enrich_model_pro_metadata(
                item,
                spools_list,
                printer_bed_mm=printer_bed_mm,
                warmup_minutes=12,
                gamification_enabled=gamification_enabled,
            )

            if not passes_pro_filters_24(
                item,
                only_3mf=only_3mf,
                only_my_spools=only_my_spools,
                match_ams_palette=match_ams_palette,
                spool_killer_mode=spool_killer_mode,
                spool_id=spool_id,
                selected_spool=selected_sp,
                material=material,
                min_grams=min_grams,
                max_grams=max_grams,
                min_minutes=min_minutes,
                max_minutes=eff_max_minutes,
                max_cost_pln=max_cost_pln,
                no_supports=no_supports,
                no_hardware=no_hardware,
                multicolor_only=multicolor_only,
                single_color_only=single_color_only,
                vase_mode_only=vase_mode_only,
                fits_active_bed=fits_active_bed,
                hide_printed=hide_printed,
                printed_norms=printed_norms,
                dismissed_keys=dismissed_keys,
                only_bookmarked=only_bookmarked,
                can_inspect_only=can_inspect_only,
                min_rating=min_rating,
                min_downloads=min_downloads,
                min_likes=min_likes,
                open_license_only=open_license_only,
            ):
                continue
            kept.append(item)

        if sort_clean == "smart" and not is_all_time_top:
            kept.sort(key=lambda x: float(x.get("smart_score") or 0.0), reverse=True)
        filtered_by_plat[plat] = kept

    source_counts = {k: len(v) for k, v in filtered_by_plat.items()}

    # Interleave or globally sort
    combined: list[dict[str, Any]] = []
    plat_order = ["makerworld", "printables", "thangs", "myminifactory", "github", "smithsonian", "thingiverse"]

    if sort_clean in ("smart", "newest") and not is_all_time_top:
        quotas = {
            "makerworld": 2,
            "printables": 2,
            "thangs": 1,
            "myminifactory": 1,
            "github": 1,
            "smithsonian": 1,
            "thingiverse": 1,
        }
        cursors = {p: 0 for p in plat_order}
        while True:
            progressed = False
            for p in plat_order:
                arr = filtered_by_plat.get(p) or []
                c = cursors[p]
                step = quotas.get(p, 1)
                if c < len(arr):
                    combined.extend(arr[c : c + step])
                    cursors[p] = c + step
                    progressed = True
            if not progressed:
                break
    else:
        for p in plat_order:
            combined.extend(filtered_by_plat.get(p) or [])
        eff_sort = "downloads" if (is_all_time_top and sort_clean == "smart") else sort_clean
        combined = sort_models_28(combined, eff_sort, taste_keywords=taste_keywords)

    raw_tot = sum(raw_source_counts.values())
    total_estimated = raw_tot * max(page + (3 if any_full_page else 0), 1) if any_full_page else len(combined)

    return {
        "query": orig_q,
        "is_all_time_top": is_all_time_top,
        "expanded_query": en_q,
        "sort": sort_clean,
        "finish_by_hhmm": finish_by_hhmm,
        "effective_max_minutes": eff_max_minutes,
        "page": page,
        "has_more": bool(any_full_page and len(combined) > 0),
        "total_estimated": total_estimated,
        "source_counts": source_counts,
        "raw_source_counts": raw_source_counts,
        "direct_makerworld_id": mw_match.group(1) if mw_match else None,
        "direct_printables_id": pr_match.group(1) if pr_match else None,
        "direct_github_repo": gh_match.group(1) if gh_match else None,
        "items": combined,
        "external_portals": build_external_platform_links(en_q or orig_q or "3d print"),
    }


def _disambiguate_download_dest(directory: Path, filename: str, payload: bytes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / filename
    if not candidate.exists():
        return candidate

    incoming_hash = hashlib.sha256(payload).hexdigest()
    if candidate.is_file() and hashlib.sha256(candidate.read_bytes()).hexdigest() == incoming_hash:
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
        if alt.is_file() and hashlib.sha256(alt.read_bytes()).hexdigest() == incoming_hash:
            return alt
    return directory / f"{stem}_{time.time_ns()}{ext}"


async def inspect_makerworld_design(
    design_id: str | int,
    token: str | None,
    spools: list[dict[str, Any]],
    default_cost_kg: float = 60.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
) -> dict[str, Any]:
    clean_did = str(design_id or "").strip()
    if not re.fullmatch(r"\d{1,20}", clean_did):
        raise ValueError("Invalid MakerWorld design ID.")
    url = f"https://api.bambulab.com/v1/design-service/design/{clean_did}"
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(url, headers=_bambu_headers(token))
        resp.raise_for_status()
        d = resp.json()
    if not isinstance(d, dict):
        raise ValueError("Unexpected MakerWorld response format.")

    active_spools = [sp for sp in spools if not sp.get("archived")]
    profiles: list[dict[str, Any]] = []
    for inst in (d.get("instances") or [])[:12]:
        if not isinstance(inst, dict):
            continue
        iid = inst.get("id")
        weight_g = float(inst.get("weight") or 0.0)
        pred_sec = int(float(inst.get("prediction") or 0))
        fils = [x for x in (inst.get("instanceFilaments") or []) if isinstance(x, dict)]

        slot_checks = []
        allocated_by_spool: dict[int, float] = {}
        fil_cost = 0.0
        all_ok = True
        any_wet = False

        def _avail_g(sp: dict[str, Any]) -> float:
            raw_av = float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0.0))
            return max(0.0, raw_av - allocated_by_spool.get(int(sp["id"]), 0.0))

        raw_fil_sum = sum(max(0.0, float(f.get("usedG") or 0.0)) for f in fils)
        fallback_each_g = (weight_g / len(fils)) if (fils and raw_fil_sum <= 0.0 and weight_g > 0.0) else 0.0
        for f in fils:
            fg = max(0.0, float(f.get("usedG") or 0.0)) or fallback_each_g
            ftype = (f.get("type") or "PLA").strip()
            fcol = hex6(f.get("color") or "#00AE42")

            compat_spools = [
                sp for sp in active_spools
                if _model_materials_compatible(ftype, str(sp.get("material") or ""))
            ]
            best_sp: dict[str, Any] | None = None
            if compat_spools:
                best_sp = min(
                    compat_spools,
                    key=lambda sp: (
                        0 if _avail_g(sp) >= fg else 1,
                        color_distance(sp.get("hex") or sp.get("rgba") or "#FFFFFF", fcol)
                        - (15.0 if sp.get("assigned_slots") else 0.0),
                        -_avail_g(sp),
                    ),
                )

            rate = float(best_sp.get("effective_cost_per_kg") or best_sp.get("cost_per_kg") or default_cost_kg) if best_sp else default_cost_kg
            scost = round((fg / 1000.0) * rate, 2)
            fil_cost = round(fil_cost + scost, 2)
            avail_g = _avail_g(best_sp) if best_sp else 0.0
            enough = bool(best_sp is not None and avail_g >= fg)
            if best_sp is not None and fg > 0:
                allocated_by_spool[int(best_sp["id"])] = allocated_by_spool.get(int(best_sp["id"]), 0.0) + min(avail_g, fg)
            drying_meta = (best_sp.get("drying") or {}) if best_sp else {}
            is_wet = bool(best_sp and (drying_meta.get("is_due") or drying_meta.get("needs_drying")))
            if is_wet:
                any_wet = True
            if best_sp is None or (not enough and fg > 0):
                all_ok = False
            slot_checks.append(
                {
                    "type": ftype,
                    "color": fcol,
                    "grams": fg,
                    "matched_spool_id": best_sp["id"] if best_sp else None,
                    "matched_spool": f"{best_sp.get('material', '')} {best_sp.get('color_name', '')} (wolne: {avail_g:.0f}g)".strip()
                    if best_sp
                    else "Brak pasującej szpuli",
                    "enough": enough,
                    "drying_due": is_wet,
                }
            )

        if not fils and weight_g > 0:
            fil_cost = round((weight_g / 1000.0) * default_cost_kg, 2)
            has_any_suff = any(
                float(sp.get("free_after_queue_g", sp.get("remaining_g") or 0.0)) >= weight_g
                for sp in active_spools
            )
            if not has_any_suff:
                all_ok = False

        en_kwh = round((pred_sec / 3600.0) * (avg_watts / 1000.0), 3) if pred_sec > 0 else 0.0
        en_pln = round(en_kwh * energy_rate_kwh, 2)

        profiles.append(
            {
                "instance_id": iid,
                "title": inst.get("title") or f"Profil #{iid}",
                "weight_grams": round(weight_g, 1),
                "prediction_sec": pred_sec,
                "downloads": int(inst.get("downloadCount") or 0),
                "filaments": slot_checks,
                "filament_cost_pln": fil_cost,
                "energy_cost_pln": en_pln,
                "total_cost_pln": round(fil_cost + en_pln, 2),
                "can_print_now": all_ok,
                "drying_warning": any_wet,
            }
        )

    return {
        "platform": "makerworld",
        "id": str(d.get("id") or clean_did),
        "title": d.get("title") or f"MakerWorld #{clean_did}",
        "author": (d.get("designCreator") or {}).get("name") or "",
        "cover_url": d.get("coverUrl") or "",
        "likes": int(d.get("likeCount") or 0),
        "downloads": int(d.get("downloadCount") or 0),
        "web_url": f"https://makerworld.com/en/models/{clean_did}",
        "profiles": profiles,
    }


async def download_and_open_makerworld_instance(
    instance_id: int | str,
    token: str | None,
    open_studio: bool = True,
    active_spools: list[dict[str, Any]] | None = None,
    design_title: str = "",
    design_id: int | str | None = None,
) -> dict[str, Any]:
    if not token:
        return {"ok": False, "error": "Log in to Bambu Cloud to download .3mf profiles directly from MakerWorld."}
    clean_iid = str(instance_id or "").strip()
    if not re.fullmatch(r"\d{1,20}", clean_iid):
        return {"ok": False, "error": "Invalid MakerWorld profile ID."}
    ensure_dirs()
    downloads_dir = get_data_dir() / "downloads"
    url = f"https://api.bambulab.com/v1/design-service/instance/{clean_iid}/f3mf"
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
            r = await client.get(url, params={"type": "download"}, headers=_bambu_headers(token))
            if r.status_code != 200:
                return {"ok": False, "error": f"MakerWorld refused the profile download (HTTP {r.status_code})"}
            info = r.json()
            if not isinstance(info, dict):
                return {"ok": False, "error": "Unexpected MakerWorld download response format."}
            dl_url = info.get("url") or ""
            raw_fname = Path(str(info.get("name") or f"makerworld_{clean_iid}.3mf")).name
            fname = re.sub(r"[^A-Za-z0-9._ -]", "_", raw_fname).strip().lstrip(".")
            if not fname or fname in (".", ".."):
                fname = f"makerworld_{clean_iid}.3mf"
            if not fname.lower().endswith(".3mf"):
                fname += ".3mf"
            if not dl_url:
                return {"ok": False, "error": "No .3mf link in the MakerWorld response"}

            ok_dl, content, dl_err = await _stream_safe_public_download(client, dl_url)
            if not ok_dl:
                return {"ok": False, "error": dl_err}
    except (httpx.HTTPError, ValueError) as exc:
        return {"ok": False, "error": f"MakerWorld download failed: {exc}"}
    if not content:
        return {"ok": False, "error": "The downloaded file is empty (0 bytes)."}

    clean_did = str(design_id or info.get("designId") or info.get("design_id") or "").strip()
    model_url = f"https://makerworld.com/en/models/{clean_did}" if re.fullmatch(r"\d{1,20}", clean_did) else f"https://makerworld.com/en/models/{clean_iid}"

    def _save_and_ingest() -> tuple[Path, list[dict[str, Any]]]:
        d_path = _disambiguate_download_dest(downloads_dir, fname, content)
        d_path.write_bytes(content)
        ing = ingest_3d_file_or_zip(
            d_path,
            platform="makerworld",
            source_url=model_url,
            preferred_title=design_title or d_path.stem,
        )
        return d_path, ing

    try:
        dest, ingested = await asyncio.to_thread(_save_and_ingest)
    except OSError as exc:
        return {"ok": False, "error": f"Failed to save downloaded MakerWorld file: {exc}"}
    fname = dest.name

    launched = False
    if open_studio:
        target = ingested[0]["file_path"] if ingested else str(dest)
        st_res = launch_bambu_studio_smart_plate([target], active_spools or [], inject_spools=False)
        launched = bool(st_res.get("ok"))

    return {
        "ok": True,
        "filename": fname,
        "path": ingested[0]["file_path"] if ingested else str(dest),
        "size_mb": round(dest.stat().st_size / (1024 * 1024), 2),
        "launched_bambu_studio": launched,
        "ingested_items": ingested,
    }


async def inspect_printables_model(model_id: str | int) -> dict[str, Any]:
    gql = {
        "query": """
        query ModelDetails($id: ID!) {
          model: print(id: $id) {
            id
            name
            slug
            likesCount
            downloadCount
            image { filePath }
            user { publicUsername }
            stls { id name fileSize }
            slas { id name fileSize }
          }
        }
        """,
        "variables": {"id": str(model_id)},
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            "https://api.printables.com/graphql/",
            json=gql,
            headers={"User-Agent": _BROWSER_UA},
        )
        resp.raise_for_status()
        body = resp.json()
        data_node = body.get("data") if isinstance(body, dict) else None
        m = (data_node.get("model") if isinstance(data_node, dict) else None) or {}
        if not isinstance(m, dict):
            m = {}

    files = []
    for f in (m.get("stls") or []):
        if not isinstance(f, dict):
            continue
        fn = f.get("name") or "model.stl"
        ext = Path(fn).suffix.lower()
        if ext in SUPPORTED_3D_EXTS or ext == ".zip":
            files.append(
                {
                    "file_id": str(f.get("id")),
                    "name": fn,
                    "size_mb": round(float(f.get("fileSize") or 0) / (1024 * 1024), 2),
                    "file_type": "stl",
                }
            )
    img_node = m.get("image") if isinstance(m.get("image"), dict) else {}
    usr_node = m.get("user") if isinstance(m.get("user"), dict) else {}
    fp = (img_node.get("filePath") or "").lstrip("/")
    return {
        "platform": "printables",
        "id": str(m.get("id") or model_id),
        "title": m.get("name") or f"Printables #{model_id}",
        "author": usr_node.get("publicUsername") or "",
        "cover_url": f"https://media.printables.com/{fp}" if fp else "",
        "likes": int(m.get("likesCount") or 0),
        "downloads": int(m.get("downloadCount") or 0),
        "web_url": f"https://www.printables.com/model/{model_id}-{m.get('slug') or 'model'}",
        "files": files[:30],
    }


async def download_and_open_printables_file(
    model_id: str | int,
    file_id: str | int,
    filename: str,
    open_studio: bool = True,
    inject_spools: bool = True,
    active_spools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    ensure_dirs()
    downloads_dir = get_data_dir() / "downloads"
    gql = {
        "query": """
        mutation GetLink($id: ID!, $modelId: ID!) {
          getDownloadLink(id: $id, printId: $modelId, fileType: stl, source: model_detail) {
            ok
            output { link }
          }
        }
        """,
        "variables": {"id": str(file_id), "modelId": str(model_id)},
    }
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
            r = await client.post(
                "https://api.printables.com/graphql/",
                json=gql,
                headers={"User-Agent": _BROWSER_UA},
            )
            r.raise_for_status()
            rb = r.json()
            d_obj = rb.get("data") if isinstance(rb, dict) else None
            gdl_obj = d_obj.get("getDownloadLink") if isinstance(d_obj, dict) else None
            out_obj = gdl_obj.get("output") if isinstance(gdl_obj, dict) else None
            dl_url = (out_obj.get("link") if isinstance(out_obj, dict) else "") or ""
            if not dl_url:
                return {"ok": False, "error": "Printables did not return a direct download link."}

            raw_name = Path(filename or "").name
            safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", raw_name).lstrip(".")
            if not safe_name or safe_name in (".", ".."):
                safe_name = f"printables_{file_id}.stl"
            ok_dl, content, dl_err = await _stream_safe_public_download(client, dl_url)
            if not ok_dl:
                return {"ok": False, "error": dl_err}
    except (httpx.HTTPError, ValueError) as exc:
        return {"ok": False, "error": f"Printables download failed: {exc}"}
    if not content:
        return {"ok": False, "error": "The downloaded file is empty (0 bytes)."}
    if content[:512].lstrip().lower().startswith((b"<!doctype html", b"<html")):
        return {"ok": False, "error": "Printables returned an HTML page instead of the 3D model file."}
    dest = _disambiguate_download_dest(downloads_dir, safe_name, content)
    safe_name = dest.name
    dest.write_bytes(content)

    ingested = ingest_3d_file_or_zip(
        dest,
        platform="printables",
        source_url=f"https://www.printables.com/model/{model_id}",
        preferred_title=dest.stem.replace("_", " "),
    )

    launched = False
    if open_studio and ingested:
        st_res = launch_bambu_studio_smart_plate(
            [x["file_path"] for x in ingested[:6]],
            active_spools or [],
            inject_spools=inject_spools,
            plate_name=f"Printables_{dest.stem}.3mf",
        )
        launched = bool(st_res.get("ok"))

    return {
        "ok": True,
        "filename": safe_name,
        "path": ingested[0]["file_path"] if ingested else str(dest),
        "size_mb": round(dest.stat().st_size / (1024 * 1024), 2),
        "launched_bambu_studio": launched,
        "ingested_items": ingested,
    }


async def inspect_github_3d_repo(full_repo: str) -> dict[str, Any]:
    """Lists all downloadable .stl, .3mf, .step, .obj, and .zip files inside a GitHub repository & its Releases!"""
    clean_repo = (full_repo or "").strip().strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}", clean_repo) or ".." in clean_repo.split("/"):
        raise ValueError("Invalid GitHub repository identifier.")
    headers = {"User-Agent": "BambuSpool/6.5", "Accept": "application/vnd.github+json"}
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=headers) as client:
        r_repo = await client.get(f"https://api.github.com/repos/{clean_repo}")
        r_repo.raise_for_status()
        repo = r_repo.json()
        if not isinstance(repo, dict):
            raise ValueError("Unexpected GitHub repository response format.")
        branch = quote(str(repo.get("default_branch") or "main"), safe="")

        r_tree, r_rel = await asyncio.gather(
            client.get(f"https://api.github.com/repos/{clean_repo}/git/trees/{branch}?recursive=1"),
            client.get(f"https://api.github.com/repos/{clean_repo}/releases?per_page=3"),
        )

    files: list[dict[str, Any]] = []
    if r_rel.status_code == 200:
        rel_data = r_rel.json()
        for rel in (rel_data if isinstance(rel_data, list) else []):
            if not isinstance(rel, dict):
                continue
            for asset in (rel.get("assets") or []):
                if not isinstance(asset, dict):
                    continue
                aname = asset.get("name") or ""
                ext = Path(aname).suffix.lower()
                if ext in SUPPORTED_3D_EXTS or ext == ".zip":
                    files.append(
                        {
                            "name": f"[Release] {aname}",
                            "filename": aname,
                            "download_url": asset.get("browser_download_url") or "",
                            "size_mb": round(float(asset.get("size") or 0) / (1024 * 1024), 2),
                        }
                    )

    if r_tree.status_code == 200:
        tree_data = r_tree.json()
        tree_nodes = tree_data.get("tree") if isinstance(tree_data, dict) else []
        for node in (tree_nodes if isinstance(tree_nodes, list) else []):
            if not isinstance(node, dict) or node.get("type") != "blob":
                continue
            p_str = node.get("path") or ""
            ext = Path(p_str).suffix.lower()
            if ext in SUPPORTED_3D_EXTS:
                encoded_path = "/".join(quote(seg, safe="") for seg in p_str.split("/"))
                files.append(
                    {
                        "name": p_str,
                        "filename": Path(p_str).name,
                        "download_url": f"https://raw.githubusercontent.com/{clean_repo}/{branch}/{encoded_path}",
                        "size_mb": round(float(node.get("size") or 0) / (1024 * 1024), 2),
                    }
                )

    return {
        "platform": "github",
        "id": clean_repo,
        "title": repo.get("full_name") or clean_repo,
        "description": repo.get("description") or "",
        "author": (repo.get("owner") or {}).get("login") or "",
        "cover_url": (repo.get("owner") or {}).get("avatar_url") or "",
        "likes": int(repo.get("stargazers_count") or 0),
        "web_url": repo.get("html_url") or f"https://github.com/{clean_repo}",
        "files": files[:60],
    }


def _is_public_ip(ip_obj: Any) -> bool:
    return bool(
        ip_obj.is_global
        and not ip_obj.is_multicast
        and not ip_obj.is_loopback
        and not ip_obj.is_private
        and not ip_obj.is_link_local
        and not ip_obj.is_unspecified
        and not ip_obj.is_reserved
    )


def _is_safe_public_http_url(raw_url: str) -> tuple[bool, str]:
    """Validate HTTP(S) scheme and block SSRF to non-global IPs (loopback, LAN, CGNAT/Tailscale, link-local, metadata)."""
    import ipaddress
    import socket as _sock

    if not raw_url or any(ch in raw_url for ch in ("\r", "\n", "\x00")):
        return False, "Invalid URL."
    p = urlparse(raw_url.strip())
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        return False, "Only public http:// and https:// URLs are allowed."
    host = p.hostname.strip().lower().rstrip(".")
    if host in ("localhost", "0.0.0.0") or host.endswith((".local", ".lan", ".internal", ".localhost")):
        return False, "Local or internal address blocked (SSRF protection)."
    try:
        ip_obj = ipaddress.ip_address(host)
        if not _is_public_ip(ip_obj):
            return False, "Private, CGNAT, or local IP address blocked (SSRF protection)."
    except ValueError:
        try:
            port_num = p.port or (443 if p.scheme.lower() == "https" else 80)
        except ValueError:
            return False, "Invalid URL port."
        try:
            infos = _sock.getaddrinfo(host, port_num)
        except OSError:
            return False, "Could not resolve domain to a public IP address (SSRF protection)."
        resolved_any = False
        for fam, _st, _pr, _cn, sockaddr in infos:
            if fam in (_sock.AF_INET, _sock.AF_INET6):
                resolved_any = True
                ip_r = ipaddress.ip_address(sockaddr[0])
                if not _is_public_ip(ip_r):
                    return False, "Domain resolves to an internal or non-public IP address (SSRF protection)."
        if not resolved_any:
            return False, "Domain did not resolve to any valid public IP address (SSRF protection)."
    return True, ""


async def _stream_safe_public_download(
    client: httpx.AsyncClient,
    start_url: str,
    max_bytes: int = 150 * 1024 * 1024,
    max_redirects: int = 5,
) -> tuple[bool, bytes, str]:
    """Safely stream-downloads an upstream URL with SSRF validation on every redirect hop and strict RAM cap."""
    current_url = (start_url or "").strip()
    for hop in range(max_redirects + 1):
        ok_hop, hop_err = _is_safe_public_http_url(current_url)
        if not ok_hop:
            return False, b"", hop_err
        async with client.stream("GET", current_url) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = (resp.headers.get("location") or "").strip()
                if not loc:
                    return False, b"", "Upstream redirect missing Location header."
                if hop >= max_redirects:
                    return False, b"", f"Too many HTTP redirects (limit: {max_redirects})."
                next_url = urljoin(str(resp.url), loc)
                ok_next, next_err = _is_safe_public_http_url(next_url)
                if not ok_next:
                    return False, b"", next_err
                current_url = next_url
                continue
            resp.raise_for_status()
            chunks: list[bytes] = []
            total_read = 0
            async for chunk in resp.aiter_bytes(65536):
                total_read += len(chunk)
                if total_read > max_bytes:
                    return False, b"", "The download exceeds the maximum allowed file size (150 MB)."
                chunks.append(chunk)
            return True, b"".join(chunks), ""
    return False, b"", f"Too many HTTP redirects (limit: {max_redirects})."


async def download_direct_3d_url(
    url: str,
    filename_hint: str = "",
    platform: str = "url",
    source_page: str = "",
    open_studio: bool = True,
    inject_spools: bool = True,
    active_spools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Downloads any direct .stl / .3mf / .step / .obj / .zip URL, unpacks & analyzes 3D geometry,
    saves into `model_library`, and optionally launches on a Smart Plate in Bambu Studio!
    """
    ensure_dirs()
    data_dir = get_data_dir()
    downloads_dir = data_dir / "downloads"
    temp_dir = data_dir / "temp"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    temp_dir.mkdir(parents=True, exist_ok=True)

    clean_url = (url or "").strip()
    ok_url, url_err = _is_safe_public_http_url(clean_url)
    if not ok_url:
        return {"ok": False, "error": url_err}

    parsed_in = urlparse(clean_url)
    if (parsed_in.hostname or "").lower() == "github.com":
        gh_blob = re.match(r"^/([^/]+/[^/]+)/blob/(.+)$", parsed_in.path, re.IGNORECASE)
        if gh_blob:
            enc_blob_rest = "/".join(quote(unquote(seg), safe="") for seg in gh_blob.group(2).split("/"))
            clean_url = f"https://raw.githubusercontent.com/{gh_blob.group(1)}/{enc_blob_rest}"

    parsed_u = urlparse(clean_url)
    guessed_name = Path(unquote(parsed_u.path)).name or filename_hint or "model_pobrany.stl"
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", guessed_name).lstrip(".") or "model_pobrany.stl"

    headers = {
        "User-Agent": _BROWSER_UA,
        "Accept": "*/*",
    }
    max_dl_bytes = 150 * 1024 * 1024
    max_redirects = 5
    current_url = clean_url
    resp_content_type = ""
    content = b""

    try:
        async with httpx.AsyncClient(timeout=40.0, follow_redirects=False, headers=headers) as client:
            for hop in range(max_redirects + 1):
                ok_hop, hop_err = _is_safe_public_http_url(current_url)
                if not ok_hop:
                    return {"ok": False, "error": hop_err}
                async with client.stream("GET", current_url) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        loc = (resp.headers.get("location") or "").strip()
                        if not loc:
                            return {"ok": False, "error": "The server returned a redirect without a Location header."}
                        if hop >= max_redirects:
                            return {"ok": False, "error": "Too many HTTP redirects (limit: 5)."}
                        next_url = urljoin(str(resp.url), loc)
                        ok_next, next_err = _is_safe_public_http_url(next_url)
                        if not ok_next:
                            return {"ok": False, "error": next_err}
                        current_url = next_url
                        continue

                    resp.raise_for_status()
                    resp_content_type = (resp.headers.get("content-type") or "").lower()
                    cd = resp.headers.get("content-disposition") or ""
                    m_cd = re.search(r'filename\*?=(?:UTF-8\'\')?["\']?([^"\';]+)', cd, re.IGNORECASE)
                    if m_cd:
                        cand_cd = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(unquote(m_cd.group(1).strip())).name).lstrip(".")
                        if cand_cd:
                            safe_name = cand_cd
                    chunks: list[bytes] = []
                    total_read = 0
                    async for chunk in resp.aiter_bytes(65536):
                        total_read += len(chunk)
                        if total_read > max_dl_bytes:
                            return {"ok": False, "error": "The download exceeds the maximum allowed file size (150 MB)."}
                        chunks.append(chunk)
                    content = b"".join(chunks)
                    break
    except Exception as exc:
        return {"ok": False, "error": f"Failed to download the file from the given URL: {exc}"}

    if not content:
        return {"ok": False, "error": "The downloaded file is empty (0 bytes)."}

    head_sample = content[:512].lstrip().lower()
    if (
        "text/html" in resp_content_type
        or "application/xhtml+xml" in resp_content_type
        or head_sample.startswith((b"<!doctype html", b"<html", b'<?xml version="1.0"?><!doctype html'))
    ):
        return {
            "ok": False,
            "error": "The URL returns an HTML page instead of a direct 3D model file (.stl / .3mf / .step / .obj / .zip).",
        }

    if Path(safe_name).suffix.lower() not in (SUPPORTED_3D_EXTS | {".zip"}):
        if content[:2] == b"PK":
            tmp_probe = temp_dir / f"probe_pkg_{os.getpid()}_{time.time_ns()}.zip"
            tmp_probe.write_bytes(content)
            import zipfile as zf_mod

            try:
                with zf_mod.ZipFile(tmp_probe, "r") as z:
                    has_3dmodel = any(n.lower().endswith(".model") for n in z.namelist())
                safe_name += ".3mf" if has_3dmodel else ".zip"
            except Exception:
                safe_name += ".stl"
            finally:
                tmp_probe.unlink(missing_ok=True)
        else:
            safe_name += ".stl"

    dest = _disambiguate_download_dest(downloads_dir, safe_name, content)
    safe_name = dest.name
    dest.write_bytes(content)

    ingested = ingest_3d_file_or_zip(
        dest,
        platform=platform,
        source_url=source_page or url,
        preferred_title=Path(safe_name).stem.replace("_", " "),
    )
    if not ingested:
        return {"ok": False, "error": "The downloaded file contains no supported 3D meshes (.stl / .3mf / .step / .obj)."}

    launched = False
    if open_studio:
        st_res = launch_bambu_studio_smart_plate(
            [x["file_path"] for x in ingested[:8]],
            active_spools or [],
            inject_spools=inject_spools,
            plate_name=f"{Path(safe_name).stem}_A1Mini.3mf",
        )
        launched = bool(st_res.get("ok"))

    return {
        "ok": True,
        "filename": safe_name,
        "launched_bambu_studio": launched,
        "ingested_items": ingested,
    }


async def import_from_any_3d_url(
    url: str,
    bambu_token: str | None,
    active_spools: list[dict[str, Any]],
    open_studio: bool = True,
    inject_spools: bool = True,
) -> dict[str, Any]:
    """Universal 1-Click URL Importer:
    Automatically detects MakerWorld, Printables, GitHub repo/blob, Smithsonian CC0, or direct .stl/.3mf/.step/.obj/.zip URLs!
    """
    u = (url or "").strip()
    if not u:
        return {"ok": False, "error": "Wklej adres URL modelu 3D."}

    try:
        # 1. MakerWorld Design URL
        mw = re.search(r"makerworld\.com/(?:[a-z-]+/)?models/(\d+)", u, re.IGNORECASE)
        if mw:
            design_id = mw.group(1)
            info = await inspect_makerworld_design(design_id, bambu_token, active_spools)
            profs = info.get("profiles") or []
            if not profs:
                return {"ok": False, "error": "This MakerWorld model has no .3mf profile — open the page and download the raw STL."}
            return await download_and_open_makerworld_instance(
                profs[0]["instance_id"],
                bambu_token,
                open_studio=open_studio,
                active_spools=active_spools,
                design_title=info.get("title") or "",
                design_id=design_id,
            )

        # 2. Printables Model URL
        pr = re.search(r"printables\.com/model/(\d+)", u, re.IGNORECASE)
        if pr:
            pid = pr.group(1)
            info = await inspect_printables_model(pid)
            files = info.get("files") or []
            if not files:
                return {"ok": False, "error": "No .stl/.3mf files found in this Printables model."}
            chosen = next((f for f in files if f["name"].lower().endswith(".3mf")), files[0])
            return await download_and_open_printables_file(
                pid,
                chosen["file_id"],
                chosen["name"],
                open_studio=open_studio,
                inject_spools=inject_spools,
                active_spools=active_spools,
            )

        # 3. GitHub Repository Root URL
        gh_repo = re.match(r"^https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/?(?:\?.*|#.*)?$", u, re.IGNORECASE)
        if gh_repo:
            info = await inspect_github_3d_repo(gh_repo.group(1))
            files = info.get("files") or []
            if not files:
                return {"ok": False, "error": "No .stl / .3mf / .step files found in this GitHub repository."}
            chosen = next((f for f in files if f["filename"].lower().endswith(".3mf")), files[0])
            return await download_direct_3d_url(
                chosen["download_url"],
                filename_hint=chosen["filename"],
                platform="github",
                source_page=u,
                open_studio=open_studio,
                inject_spools=inject_spools,
                active_spools=active_spools,
            )

        # 4. Direct .stl / .3mf / .step / .obj / .zip link (including Smithsonian CC0 & GitHub blob/release links!)
        plat = "smithsonian" if "si.edu" in u.lower() else ("github" if "github" in u.lower() else "url")
        return await download_direct_3d_url(
            u,
            platform=plat,
            source_page=u,
            open_studio=open_studio,
            inject_spools=inject_spools,
            active_spools=active_spools,
        )
    except (httpx.HTTPError, ValueError) as exc:
        return {"ok": False, "error": f"Failed to download the model from the given URL: {exc}"}
