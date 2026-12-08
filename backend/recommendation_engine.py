"""🧠 Mega-Scale Personalized Next-Print Recommendation Engine & RPG Gamification 2.0 (BambuSpool v7.0).

Built specifically so the user NEVER sees a tiny static list — delivers 180–280+ unique, live,
personalized 3D models per batch across 8 smart lanes + infinite `page`/`seed` pagination + 85+ Blueprints!

Core capabilities:
1. Personal Taste & Print History Profiler (`analyze_user_taste_profile`)
   - Scans real SQLite `prints` (weighting recent & favorite prints highest), `saved_models`, `model_library`,
     and user-pinned interest tags across 10 3D-printing domains.
   - Extracts exact recent print anchors (e.g. "Mini PC Kit Card", "Tendina posacenere Bmw E46",
     "Planetary Gears Finger Fidget Spinners", "AMS Lite Vertical Stand") and filters out already-printed
     and user-dismissed models (`dismissed_recommendations`).
2. RPG Gamification 2.0 (`evaluate_rpg_gamification`)
   - 10 Progression Ranks (Level 1 -> Level 10), Activity Streak, Weekly Boss Print (+350 XP),
     4 Skill Trees × 4 Tiers (16 Mastery Nodes) + 12 Operational Challenges = 28 Tracked Goals.
3. 8 High-Volume Live Recommendation Lanes + Unified Mega-Feed (`get_personalized_recommendations`)
   - Queries MakerWorld, Printables, Thangs 3D, MyMiniFactory, and GitHub/NASA 3D in parallel
     with rotating multi-query banks (`page` & `seed`), returning 180–280+ unique models per call
     and supporting unlimited "Load 150+ More" pagination!
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from .categories_catalog import (
    BLUEPRINTS_264,
    get_blueprints_localized,
    get_categories_48_localized,
    get_departments_localized,
)
from .model_hub import (
    _compute_smart_score,
    _enrich_makerworld_items_meta,
    compute_finish_by_max_minutes,
    enrich_model_pro_metadata,
    match_model_against_spools,
    passes_pro_filters_24,
    search_github_3d_repos,
    search_makerworld,
    search_myminifactory,
    search_printables,
    search_smithsonian_3d,
    search_thangs,
    sort_models_28,
)
from .qr_nfc_pricing import calculate_print_quote
from .rpg_catalog import RPG_RANKS_50, WEEKLY_BOSS_POOL_16, evaluate_rpg_max

logger = logging.getLogger(__name__)

_REC_LIVE_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_REC_CACHE_TTL_SEC = 300.0

TASTE_THEMES: list[dict[str, Any]] = [
    {
        "id": "automotive",
        "icon": "🚗",
        "label": "Motoryzacja & Auto (BMW / Klipsy / Wnętrze / Garaż)",
        "short": "Motoryzacja",
        "keywords": [
            "bmw", "e46", "e36", "e39", "e60", "e65", "e90", "audi", "vw", "mercedes", "toyota",
            "car", "auto", "automotive", "posacenere", "ashtray", "dash", "trim", "cupholder",
            "cup holder", "vent", "obd", "trunk", "headrest", "windshield", "garage", "tire",
        ],
        "queries": [
            "bmw e46 interior accessory",
            "bmw car clip holder mount",
            "car cup holder organizer",
            "automotive trim clip tool",
            "car headrest hook trunk organizer",
            "car vent phone mount accessory",
            "garage detailing bottle brush holder",
            "obd cover fuse car tool",
        ],
        "pref_mat": "PETG",
    },
    {
        "id": "printer_mods",
        "icon": "🟢",
        "label": "Tuning Drukarki & AMS (Ulepszenia Bambu Lab)",
        "short": "Tuning Bambu",
        "keywords": [
            "a1", "a1 mini", "a1mini", "ams", "bambu", "ptfe", "poop", "lube", "nozzle", "spool",
            "scraper", "riser", "extruder", "hotend", "pei", "cable guide", "filament clip", "clippy",
            "desiccant", "拓竹", "p1s", "x1c", "h2d",
        ],
        "queries": [
            "bambu a1 mini upgrade mod",
            "ams lite accessory guard",
            "bambu poop deflector chute bin",
            "bambu spool desiccant drybox",
            "bambu nozzle wiper scraper holder",
            "ptfe tube guide bambu",
            "bambu build plate stand holder",
            "filament swatch card bambu",
        ],
        "pref_mat": "PETG",
    },
    {
        "id": "mechanical",
        "icon": "⚙️",
        "label": "Mechanika, Przekładnie & Inżynieria Print-in-Place",
        "short": "Mechanika 3D",
        "keywords": [
            "gear", "planetary", "bearing", "ratchet", "ratcheted", "hinge", "mechanism", "spring",
            "bolt", "nut", "vise", "clamp", "squeezer", "lever", "turbine", "engine", "transmission",
            "compliant", "mechanical",
        ],
        "queries": [
            "planetary gear mechanism print in place",
            "compliant mechanism pliers tool",
            "fractal desk vise clamp 3d",
            "ratchet screwdriver print in place",
            "working engine turbine model",
            "mechanical iris box gear",
            "print in place hinge clamp",
            "ball bearing gear gadget",
        ],
        "pref_mat": "PLA",
    },
    {
        "id": "kit_cards_models",
        "icon": "✈️",
        "label": "Kit Cards, Lotnictwo, Retro PC & Modele Składane",
        "short": "Kit Cards & Modele",
        "keywords": [
            "kit card", "kitcard", "mini pc", "boeing", "737", "airbus", "airplane", "aircraft",
            "fighter", "jet", "helicopter", "tank", "ship", "locomotive", "chernobyl", "apollo",
            "nasa", "rocket", "starship", "car kit", "scale model",
        ],
        "queries": [
            "kit card airplane fighter jet",
            "kit card car truck vehicle",
            "retro computer console miniature",
            "aircraft boeing glider model",
            "spacecraft rocket nasa model",
            "kit card sci fi starfighter",
            "architecture monument diorama",
            "kit card desk toy",
        ],
        "pref_mat": "PLA",
    },
    {
        "id": "workshop_org",
        "icon": "🧰",
        "label": "Warsztat, Kable, Pudełka Zatrzaskowe & Gridfinity",
        "short": "Warsztat & Kable",
        "keywords": [
            "gridfinity", "multiboard", "organizer", "cable", "box", "stackable", "holder", "tray",
            "stand", "toolbox", "drawer", "battery", "screwdriver", "wrench", "caliper", "solder",
            "rugged box", "parametric box",
        ],
        "queries": [
            "gridfinity organizer bin holder",
            "rugged box latch print in place",
            "under desk cable organizer",
            "battery dispenser aa aaa case",
            "caliper screwdriver pliers stand",
            "stackable storage bin workshop",
            "multiboard wall tool holder",
            "electronics soldering station holder",
        ],
        "pref_mat": "PETG",
    },
    {
        "id": "edc_fidgets",
        "icon": "🎮",
        "label": "EDC Fidgety, Biurko & Gaming",
        "short": "EDC & Gaming",
        "keywords": [
            "fidget", "spinner", "slider", "infinity", "clicker", "edc", "headphone", "controller",
            "gamepad", "xbox", "ps5", "switch", "steam deck", "keycap", "laptop", "phone stand",
        ],
        "queries": [
            "fidget slider clicker print in place",
            "infinity cube mechanical fidget",
            "headphone stand desk clamp",
            "gaming controller stand holder",
            "foldable pocket phone stand",
            "edc utility knife carabiner",
            "gyroscope spinner ring fidget",
            "sd card usb desk holder",
        ],
        "pref_mat": "PLA",
    },
    {
        "id": "home_smart",
        "icon": "🏠",
        "label": "Dom, Kuchnia, Tryb Wazy & Smart-Home",
        "short": "Dom & Smart-Home",
        "keywords": [
            "vase", "planter", "lamp", "coaster", "kitchen", "toothpaste", "soap", "sponge",
            "bag clip", "coffee", "ikea", "skadis", "esp32", "zigbee", "home assistant", "sensor",
            "wall mount", "router",
        ],
        "queries": [
            "kitchen gadget organizer holder",
            "spiral vase mode modern container",
            "self watering planter pot",
            "ikea skadis pegboard hook bin",
            "esp32 smart home case mount",
            "bag clip screw cap spout",
            "bathroom soap toothbrush holder",
            "wall outlet shelf cable",
        ],
        "pref_mat": "PETG",
    },
    {
        "id": "flexi_art",
        "icon": "🐉",
        "label": "Ruchome Flexi, Figurki & DUMMY 13",
        "short": "Flexi & DUMMY 13",
        "keywords": [
            "flexi", "articulated", "dragon", "dummy 13", "dummy13", "lucky 13", "octopus",
            "gecko", "snake", "shark", "cat", "dog", "dinosaur", "rex", "statue", "figure",
        ],
        "queries": [
            "dummy 13 armor weapon",
            "articulated flexi animal",
            "articulated crystal dragon",
            "print in place cute flexi",
            "poseable robot action figure",
            "low poly sculpture decor",
            "articulated dinosaur skeleton",
            "flexi octopus gecko",
        ],
        "pref_mat": "PLA",
    },
    {
        "id": "high_roi",
        "icon": "💰",
        "label": "Hity Sprzedażowe & Prezenty (Wysokie ROI PLN/h)",
        "short": "Sprzedaż & Prezenty",
        "keywords": [
            "gift", "lamp shade", "led", "lithophane", "trophy", "wine", "jewelry", "earring",
            "bookmark", "chess", "puzzle box", "secret box", "business card", "book nook",
        ],
        "queries": [
            "led lamp shade spiral vase",
            "labyrinth puzzle gift money box",
            "geometric modern planter decor",
            "book nook shelf insert",
            "multicolor coaster set holder",
            "floating wine bottle holder",
            "jewelry tree organizer stand",
            "voronoi lamp sculpture",
        ],
        "pref_mat": "PLA",
    },
    {
        "id": "calibration_pro",
        "icon": "🧪",
        "label": "Kalibracja, Tolerancje 0.1mm & Benchmarki",
        "short": "Kalibracja",
        "keywords": [
            "cali", "calibration", "benchy", "tolerance", "clearance", "overhang", "bridge",
            "torture", "temp tower", "retraction", "flow", "swatch", "filament sample",
        ],
        "queries": [
            "clearance tolerance test print in place",
            "filament swatch sample box",
            "all in one 3d printer benchmark",
            "torture toaster print in place",
            "overhang bridge calibration test",
            "thread screw size gauge",
        ],
        "pref_mat": "PLA",
    },
]

THEME_BY_ID: dict[str, dict[str, Any]] = {t["id"]: t for t in TASTE_THEMES}

# Modular 264+ Curated Blueprints across 8 Departments & 48 Thematic Categories!
EXPANDED_BLUEPRINTS: list[dict[str, Any]] = BLUEPRINTS_264
_LEGACY_EXPANDED_BLUEPRINTS: list[dict[str, Any]] = [
    # --- 1. AUTOMOTIVE / BMW / GARAGE (10) ---
    {"id": "bp_bmw_clip", "theme": "automotive", "cat": "home", "title": "Zestaw spinek tapicerki i listew drzwiowych BMW E46 / E39 / E90", "grams": 14, "mins": 32, "mat": "PETG", "diff": "Łatwy", "xp": 95, "query": "bmw e46 trim clip interior", "why": "Odporne termicznie spinki z PETG — idealne uzupełnienie po Twojej roletce i klipsach BMW E46!"},
    {"id": "bp_bmw_cup", "theme": "automotive", "cat": "home", "title": "Podwójny uchwyt na kubek + schowek na monety do tunelu środkowego BMW E46", "grams": 74, "mins": 135, "mat": "PETG", "diff": "Średni", "xp": 150, "query": "bmw e46 cup holder center console", "why": "Klasyczny mod wnętrza E46 — czarny matowy/satynowy PETG pasuje fabrycznie do konsoli!"},
    {"id": "bp_car_hook", "theme": "automotive", "cat": "quick", "title": "Podwójny hak na zakupy na pręty zagłówka samochodowego (udźwig 12 kg)", "grams": 24, "mins": 42, "mat": "PETG", "diff": "Błyskawiczny", "xp": 85, "query": "car headrest grocery bag hook", "why": "Torby z zakupami nie wysypują się na zakrętach — 40 minut druku z czarnego PETG."},
    {"id": "bp_obd_cap", "theme": "automotive", "cat": "home", "title": "Zaślepka gniazda OBD2 + chwytak do bezpieczników samochodowych", "grams": 16, "mins": 30, "mat": "PETG", "diff": "Błyskawiczny", "xp": 80, "query": "bmw obd cover fuse puller", "why": "Chroni port diagnostyczny przed kurzem i zawsze masz pod ręką szczypce do bezpieczników."},
    {"id": "bp_vent_mount", "theme": "automotive", "cat": "home", "title": "Grawitacyjny uchwyt na telefon na kratkę nawiewu (Print-in-Place)", "grams": 38, "mins": 75, "mat": "PETG", "diff": "Średni", "xp": 120, "query": "gravity car phone mount air vent", "why": "Zaciska ramiona pod ciężarem samego telefonu — drukowany z PETG odpornego na nagrzane auto."},
    {"id": "bp_trunk_org", "theme": "automotive", "cat": "workshop", "title": "Kątowniki rzepowe stabilizujące skrzynkę i gaśnicę w bagażniku", "grams": 46, "mins": 85, "mat": "PETG", "diff": "Łatwy", "xp": 110, "query": "car trunk cargo organizer block", "why": "Koniec z latającym płynem do spryskiwaczy i skrzynką narzędziową w bagażniku."},
    {"id": "bp_tire_cap", "theme": "automotive", "cat": "quick", "title": "Kapturki na wentyle kół z gwintem + miernik głębokości bieżnika (mm)", "grams": 11, "mins": 25, "mat": "PETG", "diff": "Błyskawiczny", "xp": 80, "query": "tire tread depth gauge valve cap", "why": "Dwukolorowa skala zużycia opon (np. Black + Scarlet Red) w 25 minut!"},
    {"id": "bp_ice_scraper", "theme": "automotive", "cat": "home", "title": "Ergonomiczna skrobaczka do szyb samochodowych z lejkiem zimowym", "grams": 52, "mins": 88, "mat": "PETG", "diff": "Łatwy", "xp": 105, "query": "car ice scraper funnel", "why": "Twarda krawędź z PETG nie rysuje szkła, a kształt stożka służy też jako lejek do płynu!"},
    {"id": "bp_detail_brush", "theme": "automotive", "cat": "workshop", "title": "Wieszak garażowy na 6 pędzli detailingowych i atomizery 500 ml", "grams": 84, "mins": 145, "mat": "PETG", "diff": "Łatwy", "xp": 125, "query": "detailing brush spray bottle wall holder", "why": "Porządek na ścianie w garażu dla wszystkich pędzli i kosmetyków do auta."},
    {"id": "bp_sunvisor_clip", "theme": "automotive", "cat": "quick", "title": "Klips na okulary przeciwsłoneczne i kartę parkingową na osłonę słoneczną", "grams": 15, "mins": 32, "mat": "PETG", "diff": "Błyskawiczny", "xp": 85, "query": "car sun visor sunglasses ticket clip", "why": "Obsługiwany jedną ręką podczas jazdy — sprężysty zatrzask z PETG."},

    # --- 2. PRINTER MODS & AMS UPGRADES (10) ---
    {"id": "bp_poop", "theme": "printer_mods", "cat": "a1mini", "title": "Koszyk i deflektor „Poop Chute” z rampą do A1 / A1 Mini", "grams": 55, "mins": 95, "mat": "PLA", "diff": "Łatwy", "xp": 150, "query": "a1 mini poop deflector bin", "why": "Koniec z kulkami filamentu wystrzeliwanymi za biurko przy zmianie koloru w AMS Lite!"},
    {"id": "bp_ptfe", "theme": "printer_mods", "cat": "a1mini", "title": "Odciążenie rurek PTFE i prowadnica kabla nad głowicą Bambu", "grams": 12, "mins": 28, "mat": "PETG", "diff": "Łatwy", "xp": 100, "query": "a1 mini ptfe guide strain relief", "why": "Zapobiega zaginaniu rurek PTFE i błędom cofania filamentu HMS 0700."},
    {"id": "bp_desiccant", "theme": "printer_mods", "cat": "a1mini", "title": "Ażurowy pojemnik na silikagel wkręcany w rdzeń szpuli Bambu", "grams": 34, "mins": 70, "mat": "PETG", "diff": "Łatwy", "xp": 120, "query": "bambu spool core desiccant container", "why": "Utrzymuje suchy PETG i PLA Matte w worku próżniowym przez długie tygodnie!"},
    {"id": "bp_scraper", "theme": "printer_mods", "cat": "a1mini", "title": "Skrobak Bambu z wymiennym ostrzem + stacja dokująca na ramę", "grams": 28, "mins": 45, "mat": "PLA", "diff": "Łatwy", "xp": 100, "query": "bambu scraper holder a1 mini", "why": "Najbezpieczniejszy sposób zdejmowania linii kalibracyjnej bez rysowania płyty PEI."},
    {"id": "bp_ams_cover", "theme": "printer_mods", "cat": "a1mini", "title": "Osłony przeciwkurzowe na rolki AMS Lite z okienkiem higrometru", "grams": 115, "mins": 205, "mat": "PETG", "diff": "Średni", "xp": 180, "query": "ams lite spool enclosure drybox", "why": "Zamienia otwarty AMS Lite w zamknięty system chroniący filament przed wilgocią!"},
    {"id": "bp_plate_rack", "theme": "printer_mods", "cat": "a1mini", "title": "Stojak na 4 płyty robocze PEI / Smooth Plate z prowadnicami", "grams": 62, "mins": 110, "mat": "PLA", "diff": "Łatwy", "xp": 125, "query": "bambu a1 mini build plate holder stand", "why": "Płyty PEI stoją pionowo obok drukarki bez odcisków palców na warstwie adhezyjnej."},
    {"id": "bp_swatch_box", "theme": "printer_mods", "cat": "calib", "title": "Kasetka z płytkami wzorników kolorów i przezroczystości (Filament Swatches)", "grams": 38, "mins": 65, "mat": "PLA", "diff": "Łatwy", "xp": 115, "query": "bambu filament swatch sample box", "why": "Wydrukuj próbkę dla każdej swojej szpuli (grubości 0.2–2.0 mm pod światło)!"},
    {"id": "bp_nozzle_box", "theme": "printer_mods", "cat": "a1mini", "title": "Magnetyczne etui na zapasowe hotendy A1 (0.2 / 0.4 / 0.6 / 0.8 mm) i silikonowe skarpety", "grams": 48, "mins": 85, "mat": "PLA", "diff": "Łatwy", "xp": 120, "query": "bambu a1 hotend nozzle storage box", "why": "Każda dysza i obcinaczka filamentu ma swoje podpisane gniazdo."},
    {"id": "bp_cam_angle", "theme": "printer_mods", "cat": "a1mini", "title": "Adapter poprawiający kąt widzenia kamery A1 Mini + dyfuzor LED", "grams": 16, "mins": 34, "mat": "PETG", "diff": "Łatwy", "xp": 110, "query": "a1 mini camera angle mount light", "why": "Jeszcze wyraźniejszy kadr dla naszego Strażnika AI wykrywającego Spaghetti!"},
    {"id": "bp_tpu_feet", "theme": "printer_mods", "cat": "a1mini", "title": "Nóżki antywibracyjne pod drukarkę Bambu Lab", "grams": 40, "mins": 90, "mat": "TPU", "diff": "Średni", "xp": 135, "query": "a1 mini anti vibration feet damper", "why": "Izoluje drgania od blatu biurka przy szybkich ruchach głowicy."},

    # --- 3. KIT CARDS, AVIATION & SCALE MODELS (9) ---
    {"id": "bp_f22_kit", "theme": "kit_cards_models", "cat": "flexi", "title": "Myśliwiec F-22 Raptor / F-16 Kit Card z podstawką ekspozycyjną", "grams": 22, "mins": 42, "mat": "PLA", "diff": "Łatwy", "xp": 115, "query": "fighter jet f22 kit card stand", "why": "Skoro właśnie drukujesz Mini PC Kit Card i drukowałeś Boeinga 737 — pokochasz tę serię!"},
    {"id": "bp_concorde_kit", "theme": "kit_cards_models", "cat": "flexi", "title": "Naddźwiękowy Concorde / Airbus A380 na karcie montażowej Kit Card", "grams": 26, "mins": 48, "mat": "PLA", "diff": "Łatwy", "xp": 120, "query": "airplane airliner kit card model", "why": "Wygląda obłędnie w kolorze PLA Matte Ivory White z czarną podstawką!"},
    {"id": "bp_retro_pc2", "theme": "kit_cards_models", "cat": "fidget", "title": "Retro Konsola GameBoy / Arcade Automat Kit Card (Wielokolor AMS)", "grams": 29, "mins": 56, "mat": "PLA", "diff": "Łatwy", "xp": 135, "query": "retro arcade console kit card", "why": "Idealny towarzysz na biurko obok Twojego Mini PC Kit Card!"},
    {"id": "bp_bmw_m3_kit", "theme": "kit_cards_models", "cat": "fidget", "title": "Klasyczne Sportowe Coupe E30 / E46 M3 Kit Card z kręcącymi się kołami!", "grams": 31, "mins": 58, "mat": "PLA", "diff": "Średni", "xp": 145, "query": "bmw sports car kit card wheels", "why": "Łączy dwie Twoje pasje naraz: BMW oraz składane modele Kit Card!"},
    {"id": "bp_saturn_v", "theme": "kit_cards_models", "cat": "flexi", "title": "Rakieta NASA Saturn V / Starship rozkładana na stopnie (Multi-Stage)", "grams": 78, "mins": 140, "mat": "PLA", "diff": "Średni", "xp": 160, "query": "nasa saturn v starship rocket model", "why": "Druk w bieli i czerni bez malowania — stopnie rakiety rozłączają się jak w oryginale."},
    {"id": "bp_jet_engine", "theme": "kit_cards_models", "cat": "calib", "title": "Przekrój silnika odrzutowego Turbofan z ruchomymi łopatkami", "grams": 96, "mins": 185, "mat": "PLA", "diff": "Wyzwanie", "xp": 195, "query": "jet engine turbofan working model", "why": "Inżynieryjna perełka obok Boeinga 737 — wirnik kręci się na łożysku 3D!"},
    {"id": "bp_excavator_kit", "theme": "kit_cards_models", "cat": "flexi", "title": "Ruchoma Koparka / Spychacz Kit Card z zginanym ramieniem", "grams": 27, "mins": 52, "mat": "PLA", "diff": "Łatwy", "xp": 120, "query": "excavator truck kit card articulated", "why": "Wszystkie siłowniki i gąsienice zatrzaskują się bez kropli kleju."},
    {"id": "bp_tie_kit", "theme": "kit_cards_models", "cat": "flexi", "title": "Myśliwiec Kosmiczny Sci-Fi na ramce montażowej (Ash Gray + Black)", "grams": 25, "mins": 49, "mat": "PLA", "diff": "Łatwy", "xp": 125, "query": "sci fi starfighter space kit card", "why": "Matowy szary Ash Gray PLA z Twojego AMS daje filmową fakturę poszycia."},
    {"id": "bp_heli_pull", "theme": "kit_cards_models", "cat": "fidget", "title": "Wyrzutnia śmigła Pull-Copter z zębatym paskiem napędowym (Lata na 8 m!)", "grams": 24, "mins": 45, "mat": "PETG", "diff": "Łatwy", "xp": 130, "query": "pull copter flying propeller launcher", "why": "Pociągasz za pasek zębaty, a wirnik wystrzeliwuje pod sufit!"},

    # --- 4. MECHANICAL, GEARS & PRINT-IN-PLACE (9) ---
    {"id": "bp_planetary", "theme": "mechanical", "cat": "calib", "title": "Przekładnia planetarna 3-biegowa z korbką (Print-in-Place)", "grams": 44, "mins": 85, "mat": "PLA", "diff": "Wyzwanie", "xp": 160, "query": "planetary gear box crank print in place", "why": "Kolejny poziom po Twoim Planetary Gears Finger Spinnerze!"},
    {"id": "bp_fractal_vise", "theme": "mechanical", "cat": "workshop", "title": "Imadełko fraktalne dopasowujące szczęki do dowolnego kształtu (100% 3D)", "grams": 94, "mins": 170, "mat": "PETG", "diff": "Wyzwanie", "xp": 185, "query": "fractal vise print in place", "why": "Samonastawne szczęki łapią okrągłe, trójkątne i nieregularne przedmioty przy lutowaniu."},
    {"id": "bp_ratchet_drv", "theme": "mechanical", "cat": "workshop", "title": "Klucz grzechotkowy 1/4\" dwukierunkowy (Lewo/Prawo) z magazynkiem bitów", "grams": 36, "mins": 72, "mat": "PETG", "diff": "Średni", "xp": 155, "query": "reversible ratchet screwdriver hex bit", "why": "Podobny mechanizm zapadkowy jak w Twojej wyciskarce pasty — niezwykle mocny z PETG!"},
    {"id": "bp_compliant_pl", "theme": "mechanical", "cat": "calib", "title": "Szczypce sprężyste z jednej części (Compliant Mechanism — 0 przegubów)", "grams": 16, "mins": 30, "mat": "PETG", "diff": "Błyskawiczny", "xp": 110, "query": "compliant mechanism pliers bistable", "why": "Pokaz czystej fizyki sprężystości PETG z politechniki BYU."},
    {"id": "bp_iris_box", "theme": "mechanical", "cat": "profit", "title": "Mechaniczna szkatułka z przesłoną fotograficzną (Iris Aperture Box)", "grams": 68, "mins": 130, "mat": "PLA", "diff": "Średni", "xp": 165, "query": "mechanical iris box print in place", "why": "Przekręcasz pierścień, a 6 listków przesłony rozsuwa się spiralnie otwierając wnętrze!"},
    {"id": "bp_spring_clamp", "theme": "mechanical", "cat": "workshop", "title": "Ścisk stolarski / modelarski ze sprężyną piórową Print-in-Place", "grams": 22, "mins": 40, "mat": "PETG", "diff": "Łatwy", "xp": 105, "query": "spring clamp print in place strong", "why": "Zawsze przydatny przy klejeniu wydruków wieloczęściowych."},
    {"id": "bp_caliper_3d", "theme": "mechanical", "cat": "workshop", "title": "Kieszonkowa suwmiarka z noniuszem i blokadą kciukową (do 100 mm)", "grams": 19, "mins": 38, "mat": "PLA", "diff": "Łatwy", "xp": 115, "query": "pocket vernier caliper 3d print", "why": "Dwukolorowa podziałka z AMS pozwala szybko zmierzyć śrubę lub grubość detalu."},
    {"id": "bp_geneva_drive", "theme": "mechanical", "cat": "calib", "title": "Mechanizm maltański (Geneva Drive) — przerywany ruch zegarowy", "grams": 32, "mins": 60, "mat": "PLA", "diff": "Średni", "xp": 135, "query": "geneva mechanism drive gear", "why": "Hipnotyzujący model kinematyczny w kontrastowych kolorach Scarlet Red + Black."},
    {"id": "bp_combo_padlock", "theme": "mechanical", "cat": "fidget", "title": "Działająca kłódka szyfrowa 3-cyfrowa (100% drukowana)", "grams": 42, "mins": 85, "mat": "PLA", "diff": "Średni", "xp": 150, "query": "combination lock padlock 3d print", "why": "Ustawiasz własny 3-cyfrowy kod podczas składania bębenków!"},

    # --- 5. WORKSHOP, CABLES, BOXES & GRIDFINITY (10) ---
    {"id": "bp_grid_starter", "theme": "workshop_org", "cat": "workshop", "title": "Zestaw startowy Gridfinity 3×3 (baza 126×126 mm + 5 pojemników z etykietą)", "grams": 92, "mins": 150, "mat": "PLA", "diff": "Łatwy", "xp": 160, "query": "gridfinity baseplate 3x3 bin starter", "why": "Mieści się z zapasem na stole 180×180 mm A1 Mini (aż do 4×4 = 168×168 mm)!"},
    {"id": "bp_rugged_box", "theme": "workshop_org", "cat": "workshop", "title": "Wodoszczelna skrzynka zatrzaskowa Rugged Box (Print-in-Place)", "grams": 88, "mins": 150, "mat": "PETG", "diff": "Średni", "xp": 160, "query": "rugged box latch print in place", "why": "Pancerny pojemnik na karty SD, dysze, bity lub części elektroniczne."},
    {"id": "bp_battery_disp", "theme": "workshop_org", "cat": "workshop", "title": "Podajnik grawitacyjny FIFO na baterie AA oraz AAA", "grams": 94, "mins": 170, "mat": "PLA", "diff": "Średni", "xp": 150, "query": "aa aaa battery dispenser rack", "why": "Wyjmujesz najstarszą baterię od dołu, a pozostałe zjeżdżają po pochylni."},
    {"id": "bp_under_drawer", "theme": "workshop_org", "cat": "workshop", "title": "Ukryta szufladka obrotowa pod blat biurka (bez wiercenia)", "grams": 64, "mins": 115, "mat": "PETG", "diff": "Łatwy", "xp": 135, "query": "under desk swivel drawer organizer", "why": "Idealna na pendrive'y, czytnik microSD, suwmiarkę i klucze imbusowe Bambu."},
    {"id": "bp_cable_comb", "theme": "workshop_org", "cat": "quick", "title": "Zatrzaskowy grzebień na 6 kabli ładowarek na krawędź biurka (11 g)", "grams": 11, "mins": 24, "mat": "PETG", "diff": "Błyskawiczny", "xp": 85, "query": "desk edge cable clip holder", "why": "Rozwinięcie Twoich wcześniejszych klipsów kablowych — zero spadających końcówek USB-C."},
    {"id": "bp_filament_clip", "theme": "workshop_org", "cat": "quick", "title": "Płaski klips do szpuli niehaczyjący w AMS Lite (2.5 g / 8 min!)", "grams": 3, "mins": 8, "mat": "PLA", "diff": "Błyskawiczny", "xp": 70, "query": "flush filament spool clip bambu", "why": "Zostaje na rancie szpuli i nie koliduje z podajnikiem."},
    {"id": "bp_solder_help", "theme": "workshop_org", "cat": "workshop", "title": "Trzecia ręka lutownicza + uchwyt na cynę i płytkę PCB", "grams": 45, "mins": 82, "mat": "PETG", "diff": "Łatwy", "xp": 125, "query": "soldering helping hand pcb holder", "why": "Przytrzymuje złącza XT60, przewody i płytki ESP32 podczas lutowania."},
    {"id": "bp_allen_stand", "theme": "workshop_org", "cat": "workshop", "title": "Rękojeść T-Handle zamieniająca zwykłe imbusy z zestawu Bambu w wkrętaki Pro", "grams": 26, "mins": 48, "mat": "PETG", "diff": "Łatwy", "xp": 115, "query": "bambu allen wrench hex key handle", "why": "Wsuwasz oryginalne klucze H1.5 i H2.0 z drukarki w wygodny uchwyt warsztatowy!"},
    {"id": "bp_zip_tie_mount", "theme": "workshop_org", "cat": "quick", "title": "Pakiet 20 kotew samoprzylepnych pod opaski zaciskowe (Trytytki — 9 g)", "grams": 9, "mins": 20, "mat": "PETG", "diff": "Błyskawiczny", "xp": 80, "query": "zip tie cable mount adhesive", "why": "Najlepszy pożeracz końcówek szpul — porządkuje wiązki przewodów pod biurkiem."},
    {"id": "bp_screw_sorter", "theme": "workshop_org", "cat": "workshop", "title": "Taca magnetyczna z przegródkami i lejkiem do przesypywania śrubek M2–M5", "grams": 34, "mins": 58, "mat": "PLA", "diff": "Łatwy", "xp": 105, "query": "screw sorting funnel tray", "why": "Po naprawie jednym ruchem przesypujesz pozostałe śrubki z powrotem do woreczka."},

    # --- 6. EDC FIDGETS, DESK & GAMING (9) ---
    {"id": "bp_haptic_slider", "theme": "edc_fidgets", "cat": "fidget", "title": "Mechaniczny Fidget Slider z zapadką sprężynową (Zero magnesów!)", "grams": 19, "mins": 38, "mat": "PLA", "diff": "Łatwy", "xp": 115, "query": "mechanical fidget slider no magnets", "why": "Ostry, metaliczny klik prosto ze stołu bez kupowania magnesów neodymowych."},
    {"id": "bp_inf_cube", "theme": "edc_fidgets", "cat": "fidget", "title": "Dwukolorowa Kostka Nieskończoności Print-in-Place (Infinity Cube)", "grams": 38, "mins": 75, "mat": "PLA", "diff": "Średni", "xp": 140, "query": "infinity cube print in place", "why": "Genialnie wygląda w połączeniu Scarlet Red + Black lub Ivory White + Ash Gray!"},
    {"id": "bp_headphone", "theme": "edc_fidgets", "cat": "fidget", "title": "Wieszak na słuchawki ze śrubą zaciskową 3D na blat do 45 mm", "grams": 72, "mins": 130, "mat": "PETG", "diff": "Średni", "xp": 145, "query": "desk clamp headphone holder print in place", "why": "Mocny gwint z PETG utrzymuje ciężkie słuchawki bez klejenia do mebli."},
    {"id": "bp_gamepad_stand", "theme": "edc_fidgets", "cat": "fidget", "title": "Geometryczny stojak na pada Xbox / PS5 / Switch Pro", "grams": 56, "mins": 98, "mat": "PLA", "diff": "Łatwy", "xp": 120, "query": "controller stand holder xbox ps5", "why": "Matowy PLA Ash Gray lub Black tworzy elegancką podstawkę ekspozycyjną."},
    {"id": "bp_card_stand", "theme": "edc_fidgets", "cat": "quick", "title": "Składany stojak na smartfon formatu karty kredytowej (grubość 2.4 mm!)", "grams": 14, "mins": 28, "mat": "PLA", "diff": "Błyskawiczny", "xp": 95, "query": "credit card phone stand foldable", "why": "Nosisz w portfelu i rozkładasz wszędzie w 2 sekundy."},
    {"id": "bp_gyro_rings", "theme": "edc_fidgets", "cat": "fidget", "title": "Brelok żyroskopowy 5-pierścieniowy z logo własnym", "grams": 15, "mins": 30, "mat": "PLA", "diff": "Błyskawiczny", "xp": 95, "query": "gyroscope spinner keychain rings", "why": "Szybki 30-minutowy hit i test braku nitkowania."},
    {"id": "bp_sd_vault", "theme": "edc_fidgets", "cat": "quick", "title": "Wysuwany kaseton na 8 kart microSD, 4 karty SD i 4 pendrive'y USB", "grams": 32, "mins": 60, "mat": "PLA", "diff": "Łatwy", "xp": 110, "query": "sd microsd usb holder organizer", "why": "Porządek z kartami pamięci do drukarek, kamer i Raspberry Pi."},
    {"id": "bp_keycap_click", "theme": "edc_fidgets", "cat": "quick", "title": "Klikacz antystresowy Fidget Switch / Clicker (100% 3D sprężyna)", "grams": 12, "mins": 24, "mat": "PETG", "diff": "Błyskawiczny", "xp": 90, "query": "print in place button clicker fidget", "why": "Sprężyste kliknięcie mechanizmu z PETG w kieszonkowym breloku."},
    {"id": "bp_laptop_riser", "theme": "edc_fidgets", "cat": "workshop", "title": "Para wentylowanych podstawek pod laptopa pod kątem 15°", "grams": 66, "mins": 115, "mat": "PETG", "diff": "Łatwy", "xp": 130, "query": "laptop cooling stand feet portable", "why": "Obniża temperatury laptopa o 6–8°C poprawiając dopływ powietrza od spodu."},

    # --- 7. HOME, KITCHEN, VASE MODE & SMART-HOME (10) ---
    {"id": "bp_bag_spout", "theme": "home_smart", "cat": "home", "title": "Klips z gwintowanym dozownikiem i zakrętką do torebek z kawą / płatkami", "grams": 24, "mins": 46, "mat": "PLA", "diff": "Łatwy", "xp": 105, "query": "bag clip screw cap pour spout", "why": "Zamienia każde otwarte opakowanie w szczelny pojemnik z korkiem."},
    {"id": "bp_vase_bin", "theme": "home_smart", "cat": "home", "title": "Spiralny koszyczek biurkowy na zrywki filamentu (Tryb Wazy — 0 szwów!)", "grams": 44, "mins": 48, "mat": "PLA", "diff": "Łatwy", "xp": 115, "query": "spiral vase mode desk trash bin", "why": "Skoro drukowałeś Vase Mode Stackable Box z dyszą 0.4/1mm — ten wydruk zajmie tylko 48 min!"},
    {"id": "bp_self_water", "theme": "home_smart", "cat": "profit", "title": "Doniczka samonawadniająca ze spławikiem poziomu wody", "grams": 92, "mins": 165, "mat": "PETG", "diff": "Średni", "xp": 165, "query": "self watering planter water indicator", "why": "Szczelny zbiornik z PETG + dekoracyjna osłonka z matowego PLA Ivory White."},
    {"id": "bp_soap_drain", "theme": "home_smart", "cat": "home", "title": "Mydelniczka kaskadowa odprowadzająca wodę prosto do umywalki", "grams": 42, "mins": 78, "mat": "PETG", "diff": "Łatwy", "xp": 110, "query": "self draining waterfall soap dish", "why": "Mydło nigdy nie rozmaka, a PETG jest odporny na wilgoć i ciepłą wodę."},
    {"id": "bp_toothpaste_v2", "theme": "home_smart", "cat": "home", "title": "Stojąca wyciskarka do tubek z blokadą zapadkową v2", "grams": 34, "mins": 64, "mat": "PETG", "diff": "Łatwy", "xp": 110, "query": "standing toothpaste squeezer roller", "why": "Drugi egzemplarz do kuchni (na sosy/kremy) lub prezent dla rodziny!"},
    {"id": "bp_skadis_bins", "theme": "home_smart", "cat": "workshop", "title": "Zestaw haczyków i pojemników na tablicę IKEA SKÅDIS", "grams": 58, "mins": 95, "mat": "PLA", "diff": "Łatwy", "xp": 125, "query": "ikea skadis hook cup holder", "why": "Taniej i dokładnie pod wymiar Twoich narzędzi niż gotowe akcesoria ze sklepu."},
    {"id": "bp_router_mount", "theme": "home_smart", "cat": "home", "title": "Wentylowany uchwyt ścienny na router Wi-Fi / switch sieciowy / dysk SSD", "grams": 48, "mins": 85, "mat": "PETG", "diff": "Łatwy", "xp": 120, "query": "router mini pc wall mount bracket", "why": "Porządkuje sprzęt sieciowy za szafką RTV lub pod blatem biurka."},
    {"id": "bp_esp32_case", "theme": "home_smart", "cat": "home", "title": "Zatrzaskowa obudowa Snap-Fit na ESP32 / czujnik temperatury Home Assistant", "grams": 18, "mins": 34, "mat": "PETG", "diff": "Łatwy", "xp": 115, "query": "esp32 wroom snap fit case enclosure", "why": "Z otworami wentylacyjnymi i przepustem na przewód USB-C."},
    {"id": "bp_paper_towel", "theme": "home_smart", "cat": "home", "title": "Podszafkowy uchwyt na ręcznik papierowy z hamulcem sprężynowym", "grams": 68, "mins": 120, "mat": "PETG", "diff": "Łatwy", "xp": 130, "query": "under cabinet paper towel holder", "why": "Odrywasz listek jedną ręką w kuchni lub warsztacie."},
    {"id": "bp_sponge_sink", "theme": "home_smart", "cat": "home", "title": "Uchwyt na gąbkę i szczotkę zawieszany na wylewkę baterii kuchennej", "grams": 36, "mins": 66, "mat": "PETG", "diff": "Łatwy", "xp": 105, "query": "kitchen sink faucet sponge holder", "why": "Ażurowne dno błyskawicznie osusza gąbkę po zmywaniu."},

    # --- 8. FLEXI, ARTICULATED & DUMMY 13 (9) ---
    {"id": "bp_dummy13", "theme": "flexi_art", "cat": "flexi", "title": "Manekin akcji DUMMY 13 v1.0 (Szkielet PETG + Pancerz PLA!)", "grams": 42, "mins": 110, "mat": "PETG", "diff": "Wyzwanie", "xp": 200, "query": "dummy 13 printable jointed figure", "why": "Masz idealne szpule: czarny szkielet z PETG + czerwony/biały/szary pancerz PLA!"},
    {"id": "bp_dummy_weapons", "theme": "flexi_art", "cat": "flexi", "title": "Pakiet ekspozycyjny do DUMMY 13: podstawka + skrzynia + akcesoria", "grams": 28, "mins": 55, "mat": "PLA", "diff": "Łatwy", "xp": 130, "query": "dummy 13 stand armor accessories", "why": "Pozwala ustawić figurkę w dynamicznych pozach w powietrzu."},
    {"id": "bp_crystal_drg", "theme": "flexi_art", "cat": "flexi", "title": "Przegubowy Smok Kryształowy Print-in-Place (Zero podpór)", "grams": 65, "mins": 150, "mat": "PLA", "diff": "Średni", "xp": 180, "query": "articulated crystal dragon flexi", "why": "Wychodzi ze stołu w pełni ruchomy — w kolorze Scarlet Red robi niesamowity efekt!"},
    {"id": "bp_flexi_rex", "theme": "flexi_art", "cat": "flexi", "title": "Klasyczny przegubowy Flexi Rex / Szkielet T-Rexa (18 g)", "grams": 18, "mins": 36, "mat": "PLA", "diff": "Błyskawiczny", "xp": 95, "query": "flexi rex dinosaur articulated", "why": "W kolorze Ivory White wygląda jak muzealna skamielina z ruchomym kręgosłupem!"},
    {"id": "bp_flexi_octo", "theme": "flexi_art", "cat": "flexi", "title": "Ruchoma Mini-Ośmiorniczka Print-in-Place (8 zginanych macek — 15 g)", "grams": 15, "mins": 34, "mat": "PLA", "diff": "Błyskawiczny", "xp": 95, "query": "cute mini octopus articulated", "why": "Świetny test chłodzenia drobnych detali i przyczepności pierwszej warstwy."},
    {"id": "bp_flexi_shark", "theme": "flexi_art", "cat": "flexi", "title": "Przegubowy Rekin Młot / Orka dwukolorowa AMS", "grams": 38, "mins": 80, "mat": "PLA", "diff": "Łatwy", "xp": 135, "query": "articulated shark orca whale flexi", "why": "Orka drukowana z Twojego Black + Ivory White PLA wygląda jak żywa!"},
    {"id": "bp_gecko_wall", "theme": "flexi_art", "cat": "flexi", "title": "Jaszczurka Gekon Print-in-Place z oczkami pod taśmę na ścianę/monitor", "grams": 22, "mins": 44, "mat": "PLA", "diff": "Łatwy", "xp": 105, "query": "articulated lizard gecko flexi", "why": "Sympatyczna ozdoba na górną krawędź monitora."},
    {"id": "bp_lowpoly_fox", "theme": "flexi_art", "cat": "profit", "title": "Geometryczna rzeźba Low-Poly (Lis / Wilk / Kot — bez podpór)", "grams": 36, "mins": 68, "mat": "PLA", "diff": "Łatwy", "xp": 115, "query": "low poly fox wolf cat sculpture", "why": "Matowe filamenty Bambu (Ivory White / Ash Gray / Scarlet Red) ukrywają warstwy w 100%!"},
    {"id": "bp_robo_dog", "theme": "flexi_art", "cat": "flexi", "title": "Pozowalny Robo-Piesek w stylu Boston Dynamics Spot", "grams": 46, "mins": 95, "mat": "PETG", "diff": "Średni", "xp": 155, "query": "poseable robot dog dummy 13", "why": "Ciasne stawy kulowe z PETG trzymają każdą pozę na biurku."},

    # --- 9. HIGH-ROI SALES & WOW GIFTS (9) ---
    {"id": "bp_lamp_vase", "theme": "high_roi", "cat": "profit", "title": "Designerski klosz lampy stołowej LED (Spiral Vase — koszt ~3 zł, sprzedaż 79 zł!)", "grams": 48, "mins": 58, "mat": "PLA", "diff": "Łatwy", "xp": 175, "query": "spiral vase lamp shade led", "why": "Twój biały PLA Ivory White daje ciepłą poświatę — najwyższy zwrot PLN za godzinę pracy drukarki!"},
    {"id": "bp_puzzle_gift", "theme": "high_roi", "cat": "profit", "title": "Labiryntowa tuba prezentowa na banknoty (6 poziomów trudności)", "grams": 54, "mins": 105, "mat": "PLA", "diff": "Średni", "xp": 155, "query": "labyrinth gift box money puzzle", "why": "Hit urodzinowy — obdarowany musi rozwiązać labirynt, aby dostać się do środka!"},
    {"id": "bp_coasters_ams", "theme": "high_roi", "cat": "profit", "title": "Zestaw 4 dwukolorowych podkładek pod kubek ze stojakiem (AMS Face-Down)", "grams": 76, "mins": 135, "mat": "PETG", "diff": "Łatwy", "xp": 185, "query": "multicolor coaster set holder", "why": "Drukowane pierwszą warstwą na teksturowanym PEI z odpornego na gorącą kawę PETG!"},
    {"id": "bp_book_nook", "theme": "high_roi", "cat": "profit", "title": "Diorama między książki „Book Nook” z podświetleniem uliczki", "grams": 135, "mins": 240, "mat": "PLA", "diff": "Wyzwanie", "xp": 220, "query": "book nook shelf insert alley", "why": "Spektakularny projekt na nocny maraton lub prezent dla miłośnika książek."},
    {"id": "bp_wine_balance", "theme": "high_roi", "cat": "profit", "title": "Lewitujący stojak grawitacyjny na butelkę wina (Efekt iluzji!)", "grams": 68, "mins": 120, "mat": "PLA", "diff": "Łatwy", "xp": 150, "query": "floating balancing wine bottle holder", "why": "Wykorzystuje środek ciężkości butelki — każdy gość pyta jak to stoi i nie spada!"},
    {"id": "bp_voronoi_vase", "theme": "high_roi", "cat": "profit", "title": "Ażurowy wazon Voronoi z wkładem na suszone kwiaty", "grams": 72, "mins": 145, "mat": "PLA", "diff": "Średni", "xp": 160, "query": "voronoi modern vase decor", "why": "Wygląda jak rzeźba architektoniczna z galerii designu."},
    {"id": "bp_name_plate", "theme": "high_roi", "cat": "profit", "title": "Personalizowana dwukolorowa tabliczka na biurko / drzwi z przybornikiem", "grams": 52, "mins": 90, "mat": "PLA", "diff": "Łatwy", "xp": 145, "query": "desk name plate pen holder", "why": "Wysokomarżowy produkt na zamówienie dla firm i znajomych."},
    {"id": "bp_chess_spiral", "theme": "high_roi", "cat": "profit", "title": "Nowoczesne figury szachowe Bauhaus / Spiral (Black vs Ivory White!)", "grams": 110, "mins": 195, "mat": "PLA", "diff": "Średni", "xp": 190, "query": "modern spiral chess set", "why": "Masz już w AMS idealny zestaw szachowy: Black PLA oraz Ivory White PLA Matte!"},
    {"id": "bp_earring_tree", "theme": "high_roi", "cat": "profit", "title": "Minimalistyczne drzewko / stojak na biżuterię, zegarek i pierścionki", "grams": 46, "mins": 85, "mat": "PLA", "diff": "Łatwy", "xp": 135, "query": "jewelry tree organizer stand", "why": "Niski koszt materiału (~2,80 zł) i ogromna popularność prezentowa."},
]

RPG_RANKS: list[tuple[int, str, str, str]] = [
    (0, "🌱 Adept Pierwszej Warstwy", "Poziom 1", "Start przygody z drukiem 3D"),
    (350, "🛏️ Operator Stołu PEI", "Poziom 2", "Opanowane przygotowanie stołu i szybkie wydruki"),
    (800, "🧵 Technolog Filamentu", "Poziom 3", "Świadomy dobór PLA / PETG i kontrola wagi szpul"),
    (1400, "🎨 Inżynier Wielokoloru AMS", "Poziom 4", "Wielomateriałowe projekty i automatyzacja slotów"),
    (2100, "⚙️ Konstruktor Print-in-Place", "Poziom 5", "Mechanizmy ruchome, przekładnie i części funkcjonalne"),
    (2900, "🔬 Mistrz Kalibracji 0.1 mm", "Poziom 6", "Chirurgiczna precyzja pasowań i higiena suszenia"),
    (3900, "🌙 Nocny Strażnik Produkcji", "Poziom 7", "Wielogodzinne maratony ze Strażnikiem AI na pokładzie"),
    (5100, "🏭 Architekt Mikrolinii 3D", "Poziom 8", "Zorganizowany warsztat, kolejka zadań i powtarzalność"),
    (6500, "💎 Wirtuoz Polimerów Pro", "Poziom 9", "Zaawansowane zastosowania techniczne i zlecenia ROI"),
    (8500, "👑 Legenda Ekosystemu Bambu", "Poziom 10", "Pełne mistrzostwo sprzętu, slicera i produkcji 3D"),
]

WEEKLY_BOSS_POOL: list[dict[str, Any]] = [
    {
        "id": "boss_dummy13_squad",
        "title": "👑 Boss Tygodnia: Pełny Manekin Akcji DUMMY 13 (Szkielet PETG + Pancerz PLA)",
        "desc": "Wydrukuj wieloczęściowego, w pełni ruchomego manekina na karcie montażowej łącząc wytrzymały PETG na stawy i kontrastowy PLA na pancerz.",
        "xp_bonus": 350,
        "est_grams": 45,
        "est_mins": 115,
        "query": "dummy 13 v1.0 kit card",
        "theme": "flexi_art",
    },
    {
        "id": "boss_rugged_organizer",
        "title": "👑 Boss Tygodnia: Skrzynia Warsztatowa Rugged Box z Zatrzaskami Print-in-Place",
        "desc": "Stwórz pancerny pojemnik z zawiasami i klamrami na części zapasowe Bambu Lab lub akcesoria samochodowe.",
        "xp_bonus": 350,
        "est_grams": 95,
        "est_mins": 165,
        "query": "bambu a1 mini rugged accessory box",
        "theme": "workshop_org",
    },
    {
        "id": "boss_planetary_clock",
        "title": "👑 Boss Tygodnia: Wielostopniowy Mechanizm Planetarny / Imadło Fraktalne",
        "desc": "Udowodnij idealną kalibrację przepływu drukując złożony mechanizm zębaty pracujący płynnie prosto po zdjęciu ze stołu PEI.",
        "xp_bonus": 350,
        "est_grams": 78,
        "est_mins": 145,
        "query": "mechanical planetary gear gadget print in place",
        "theme": "mechanical",
    },
    {
        "id": "boss_gridfinity_station",
        "title": "👑 Boss Tygodnia: Stacja Biurkowa / Warsztatowa Gridfinity 3×3",
        "desc": "Zbuduj modułową bazę 3×3 z dedykowanymi uchwytami na suwmiarkę, klucze imbusowe, pęsetę i karty pamięci.",
        "xp_bonus": 350,
        "est_grams": 110,
        "est_mins": 185,
        "query": "gridfinity tool holder station bambu",
        "theme": "workshop_org",
    },
]


def _norm_key(text: str | None) -> str:
    if not text:
        return ""
    s = re.sub(r"\.(gcode|3mf|stl|step|stp|obj)$", "", str(text).lower().strip())
    s = re.sub(r"[^a-z0-9ąćęłńóśźż\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _is_calibration_auto_gcode(title: str) -> bool:
    tl = (title or "").lower()
    return "auto_cali" in tl or tl.startswith("cali_")


def _parse_dt(val: Any) -> datetime | None:
    if not val:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    norm = s.replace("T", " ").replace("Z", "").split(".")[0].strip()
    for fmt, slen in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(norm[:slen], fmt).replace(tzinfo=timezone.utc)
        except Exception:
            continue
    return None


def analyze_user_taste_profile(
    prints: list[dict[str, Any]],
    spools: list[dict[str, Any]],
    bookmarks: list[dict[str, Any]] | None = None,
    library_items: list[dict[str, Any]] | None = None,
    preferred_themes_csv: str = "",
) -> dict[str, Any]:
    """Extracts a deep, explainable taste profile from the user's real print history, bookmarks, and spools."""
    bookmarks = bookmarks or []
    library_items = library_items or []
    pinned_ids = {x.strip() for x in (preferred_themes_csv or "").split(",") if x.strip() in THEME_BY_ID}

    theme_scores: dict[str, float] = {t["id"]: 0.0 for t in TASTE_THEMES}
    theme_examples: dict[str, list[str]] = {t["id"]: [] for t in TASTE_THEMES}
    already_printed_norms: set[str] = set()
    already_printed_tokens: list[set[str]] = []
    recent_anchor_titles: list[str] = []

    valid_prints = [
        p for p in prints
        if p.get("title") and not _is_calibration_auto_gcode(str(p.get("title") or ""))
    ]

    for idx, p in enumerate(valid_prints):
        title = str(p.get("title") or "").strip()
        nt = _norm_key(title)
        if nt:
            already_printed_norms.add(nt)
            toks = {w for w in nt.split() if len(w) >= 3}
            if len(toks) >= 2:
                already_printed_tokens.append(toks)

        status = str(p.get("status") or "completed")
        if status not in ("completed", "printing") and not p.get("is_favorite"):
            continue

        if title not in recent_anchor_titles and len(recent_anchor_titles) < 6:
            recent_anchor_titles.append(title)

        recency_boost = 2.6 if idx < 8 else (1.6 if idx < 25 else 1.0)
        fav_boost = 1.6 if p.get("is_favorite") else 1.0
        weight = recency_boost * fav_boost
        tl_low = f"{title.lower()} {(p.get('notes') or '').lower()}"

        for t in TASTE_THEMES:
            tid = t["id"]
            if any(kw in tl_low for kw in t["keywords"]):
                theme_scores[tid] += weight
                if title not in theme_examples[tid] and len(theme_examples[tid]) < 4:
                    theme_examples[tid].append(title)

    for bm in bookmarks:
        btitle = str(bm.get("title") or "").strip()
        tl_low = btitle.lower()
        for t in TASTE_THEMES:
            if any(kw in tl_low for kw in t["keywords"]):
                theme_scores[t["id"]] += 1.8
                if btitle and btitle not in theme_examples[t["id"]] and len(theme_examples[t["id"]]) < 4:
                    theme_examples[t["id"]].append(btitle)

    for li in library_items:
        ltitle = str(li.get("title") or "").strip()
        tl_low = ltitle.lower()
        for t in TASTE_THEMES:
            if any(kw in tl_low for kw in t["keywords"]):
                theme_scores[t["id"]] += 1.3

    for pid in pinned_ids:
        theme_scores[pid] += 8.0

    mat_grams: dict[str, float] = {}
    durations_min: list[float] = []
    for p in valid_prints:
        if p.get("status") == "completed":
            m = (str(p.get("filament_type") or "PLA").upper().strip().partition(" ")[0]) or "PLA"
            g = float(p.get("filament_grams") or 0.0)
            if g > 0:
                mat_grams[m] = mat_grams.get(m, 0.0) + g
            ds = int(p.get("duration_seconds") or 0)
            if 180 <= ds <= 172800:
                durations_min.append(ds / 60.0)

    durations_sorted = sorted(durations_min)
    median_mins = int(round(durations_sorted[len(durations_sorted) // 2])) if durations_sorted else 65
    avg_mins = int(round(sum(durations_min) / len(durations_min))) if durations_min else 75
    fav_material = max(mat_grams.items(), key=lambda kv: kv[1])[0] if mat_grams else "PLA"

    max_score = max(theme_scores.values()) if theme_scores else 1.0
    if max_score <= 0:
        max_score = 1.0

    ranked_themes: list[dict[str, Any]] = []
    en_theme_map = {
        "automotive": ("Automotive", "Automotive & Garage (BMW / Clips / Mounts)"),
        "printer_mods": ("Bambu Upgrades", "Printer & AMS Mods (Bambu Lab)"),
        "mechanical": ("3D Mechanics", "Mechanics, Gears & Print-in-Place"),
        "kit_cards_models": ("Kit Cards & Models", "Kit Cards, Aviation, Retro PC & Scale Models"),
        "workshop_org": ("Workshop & Cables", "Workshop, Rugged Boxes & Gridfinity"),
        "edc_fidgets": ("EDC & Gaming", "EDC Fidgets, Desk & Gaming"),
        "home_smart": ("Home & Smart-Home", "Home, Kitchen, Vase Mode & Smart-Home"),
        "flexi_art": ("Flexi & DUMMY 13", "Articulated Flexi, Figures & DUMMY 13"),
        "high_roi": ("High-ROI Sales", "High-ROI Bestsellers & WOW Gifts"),
        "calibration_pro": ("Calibration", "0.1mm Calibration, Tolerances & Swatches"),
    }
    for t in TASTE_THEMES:
        tid = t["id"]
        raw_sc = theme_scores[tid]
        affinity_pct = int(min(100, round((raw_sc / max_score) * 100))) if raw_sc > 0 else 0
        en_short, en_lbl = en_theme_map.get(tid, (t["short"], t["label"]))
        ranked_themes.append(
            {
                "id": tid,
                "icon": t["icon"],
                "label": t["label"],
                "short": t["short"],
                "label_en": en_lbl,
                "short_en": en_short,
                "score": round(raw_sc, 1),
                "affinity_pct": affinity_pct,
                "pinned": tid in pinned_ids,
                "examples": theme_examples[tid],
                "pref_mat": t["pref_mat"],
            }
        )

    ranked_themes.sort(key=lambda x: (1 if x["pinned"] else 0, x["score"]), reverse=True)
    top_themes = [x for x in ranked_themes if x["score"] > 0][:5]
    if not top_themes:
        top_themes = ranked_themes[:4]

    unexplored_themes = [x for x in ranked_themes if x["score"] < 2.0 and not x["pinned"]]
    if not unexplored_themes:
        unexplored_themes = ranked_themes[-3:]

    loaded_spools = [s for s in spools if s.get("assigned_slots") and float(s.get("remaining_g") or 0) > 5]
    if not loaded_spools:
        loaded_spools = [s for s in spools if float(s.get("remaining_g") or 0) > 5][:4]

    return {
        "top_themes": top_themes,
        "all_themes": ranked_themes,
        "unexplored_themes": unexplored_themes[:4],
        "pinned_themes": sorted(pinned_ids),
        "recent_anchors": recent_anchor_titles,
        "favorite_material": fav_material,
        "material_breakdown_g": {k: round(v, 1) for k, v in sorted(mat_grams.items(), key=lambda kv: kv[1], reverse=True)},
        "sweet_spot_minutes": median_mins,
        "avg_print_minutes": avg_mins,
        "analyzed_prints_count": len(valid_prints),
        "loaded_spools_summary": [
            {
                "id": s["id"],
                "label": f"{s['material']} {s['color_name']}".strip(),
                "hex": s.get("hex") or "#00AE42",
                "remaining_g": round(float(s.get("remaining_g") or 0.0), 0),
                "material": (s.get("material") or "PLA").upper(),
            }
            for s in loaded_spools
        ],
        "_already_printed_norms": already_printed_norms,
        "_already_printed_tokens": already_printed_tokens,
    }


def _already_printed_or_dismissed(
    title: str,
    platform: str,
    ext_id: str,
    printed_norms: set[str],
    printed_tokens: list[set[str]],
    dismissed_keys: set[str],
) -> bool:
    mkey = f"{platform}:{ext_id}".lower()
    if mkey in dismissed_keys:
        return True
    nt = _norm_key(title)
    if not nt:
        return False
    if f"title:{nt}" in dismissed_keys or nt in printed_norms:
        return True
    cand_toks = {w for w in nt.split() if len(w) >= 3}
    if len(cand_toks) >= 3:
        for ptoks in printed_tokens:
            inter = len(cand_toks & ptoks)
            if inter >= 3 and (inter / max(1, min(len(cand_toks), len(ptoks)))) >= 0.82:
                return True
    return False


def evaluate_rpg_gamification(
    prints: list[dict[str, Any]],
    spools: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    motogodziny: float,
    bookmarks_count: int = 0,
    library_count: int = 0,
    gamification_enabled: bool = True,
    lang: str = "pl",
) -> dict[str, Any]:
    """Delegates to modular RPG MAX (50 Ranks/10 Leagues, 16×6=96 Skills, 60 Challenges, 16 Bosses, 12 Badges, Zero-Waste Bounty)."""
    return evaluate_rpg_max(
        prints=prints,
        spools=spools,
        orders=orders,
        motogodziny=motogodziny,
        bookmarks_count=bookmarks_count,
        library_count=library_count,
        gamification_enabled=gamification_enabled,
        lang=lang,
    )


def _legacy_evaluate_rpg_gamification_unused(
    prints: list[dict[str, Any]],
    spools: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    motogodziny: float,
    bookmarks_count: int = 0,
    library_count: int = 0,
) -> dict[str, Any]:
    """Legacy wrapper retained only for reference."""
    completed = [
        p for p in prints
        if p.get("status") == "completed" and not _is_calibration_auto_gcode(str(p.get("title") or ""))
    ]
    comp_cnt = len(completed)
    total_kg = sum(float(p.get("filament_grams") or 0.0) for p in completed) / 1000.0

    now_utc = datetime.now(timezone.utc)
    print_days: set[str] = set()
    prints_7d = 0
    for p in completed:
        dt = _parse_dt(p.get("completed_at") or p.get("started_at"))
        if dt:
            print_days.add((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone().strftime("%Y-%m-%d"))
            if (now_utc - dt).total_seconds() <= 7 * 86400:
                prints_7d += 1

    streak_days = 0
    cursor_d = now_utc.astimezone().date()
    if cursor_d.strftime("%Y-%m-%d") not in print_days and (cursor_d - timedelta(days=1)).strftime("%Y-%m-%d") in print_days:
        cursor_d = cursor_d - timedelta(days=1)
    while cursor_d.strftime("%Y-%m-%d") in print_days:
        streak_days += 1
        cursor_d -= timedelta(days=1)

    sprint_prints = [p for p in completed if 0 < float(p.get("duration_seconds") or 9999) <= 2100]
    marathon_prints = [p for p in completed if float(p.get("duration_seconds") or 0) >= 4 * 3600]
    multicolor_prints = []
    for p in completed:
        bd = p.get("slot_breakdown")
        if isinstance(bd, list) and len(bd) >= 2:
            multicolor_prints.append(p)
        elif isinstance(p.get("slot_breakdown_json"), str):
            try:
                if len(json.loads(p["slot_breakdown_json"])) >= 2:
                    multicolor_prints.append(p)
            except Exception:
                pass

    a1_upgrades = [p for p in completed if any(k in (p.get("title") or "").lower() for k in ("a1", "ams", "bambu", "poop", "scraper", "ptfe", "spool", "lube", "拓竹"))]
    mech_prints = [p for p in completed if any(k in (p.get("title") or "").lower() for k in ("gear", "planetary", "ratchet", "bearing", "hinge", "squeezer", "clip", "mechanism"))]
    flexi_prints = [p for p in completed if any(k in (p.get("title") or "").lower() for k in ("flexi", "articulated", "dragon", "keychain", "dummy", "fidget", "spinner"))]
    kit_prints = [p for p in completed if any(k in (p.get("title") or "").lower() for k in ("kit card", "mini pc", "boeing", "737", "chernobyl", "airplane", "jet", "rocket"))]
    grid_prints = [p for p in completed if any(k in (p.get("title") or "").lower() for k in ("gridfinity", "organizer", "box", "holder", "stand", "tray", "cable"))]
    auto_prints = [p for p in completed if any(k in (p.get("title") or "").lower() for k in ("bmw", "e46", "e65", "car", "auto", "posacenere", "dash", "trim", "cupholder"))]
    vase_prints = [p for p in completed if any(k in (p.get("title") or "").lower() for k in ("vase", "spiral", "lamp", "planter"))]
    petg_prints = [p for p in completed if "PETG" in (p.get("filament_type") or "").upper()]
    dried_spools = [s for s in spools if (s.get("drying") or {}).get("last_dried_at") or s.get("last_dried_at")]
    distinct_mats = len({(s.get("material") or "PLA").upper() for s in spools})
    profitable_orders = [o for o in orders if float(o.get("profit_pln") or 0) > 0]

    challenges = [
        {"id": "ch_sprint", "icon": "⚡", "title": "Sprint Poniżej 35 Minut", "desc": "Wydrukuj 5 błyskawicznych drobiazgów w mniej niż 35 minut (<15 g).", "xp": 120, "progress": min(5, len(sprint_prints)), "target": 5, "search_query": "quick print cable clip gadget", "theme": "workshop_org"},
        {"id": "ch_multicolor", "icon": "🌈", "title": "Mistrz Wielokoloru AMS", "desc": "Ukończ min. 5 wielokolorowych wydruków korzystających z co najmniej 2 slotów AMS.", "xp": 220, "progress": min(5, len(multicolor_prints)), "target": 5, "search_query": "multicolor ams coaster sign kit card", "theme": "edc_fidgets"},
        {"id": "ch_a1mod", "icon": "🟢", "title": "Konstruktor Własnej Drukarki", "desc": "Wydrukuj 5 modyfikacji sprzętowych do swojej drukarki Bambu Lab lub systemu AMS.", "xp": 180, "progress": min(5, len(a1_upgrades)), "target": 5, "search_query": "bambu a1 mini upgrade", "theme": "printer_mods"},
        {"id": "ch_auto_maker", "icon": "🚗", "title": "Inżynier Garażowy & Moto", "desc": "Wydrukuj 3 funkcjonalne części lub akcesoria samochodowe (np. BMW / spinki / uchwyty).", "xp": 200, "progress": min(3, len(auto_prints)), "target": 3, "search_query": "bmw e46 car interior holder clip", "theme": "automotive"},
        {"id": "ch_kit_collector", "icon": "✈️", "title": "Modelarz Kit Cards & Makiet", "desc": "Zbuduj kolekcję 4 modeli redukcyjnych lub kart montażowych Kit Card (samoloty, retro PC, auta).", "xp": 190, "progress": min(4, len(kit_prints)), "target": 4, "search_query": "kit card airplane car retro pc", "theme": "kit_cards_models"},
        {"id": "ch_flexi", "icon": "🐉", "title": "Magik Print-in-Place & Flexi", "desc": "Wydrukuj 5 modeli przegubowych lub mechanicznych wychodzących w całości ze stołu.", "xp": 180, "progress": min(5, len(flexi_prints) + len(mech_prints)), "target": 5, "search_query": "articulated print in place fidget gear", "theme": "mechanical"},
        {"id": "ch_marathon", "icon": "🌙", "title": "Nocny Maratończyk (> 4 godz.)", "desc": "Ukończ 3 duże projekty trwające ponad 4 godziny pod nadzorem Strażnika AI.", "xp": 260, "progress": min(3, len(marathon_prints)), "target": 3, "search_query": "rugged box organizer large stand", "theme": "workshop_org"},
        {"id": "ch_workshop", "icon": "🧰", "title": "Architekt Warsztatu & Kabli", "desc": "Wydrukuj 8 praktycznych pudełek, uchwytów lub modułów Gridfinity do domu i biurka.", "xp": 180, "progress": min(8, len(grid_prints)), "target": 8, "search_query": "gridfinity desk cable organizer", "theme": "workshop_org"},
        {"id": "ch_petg_pro", "icon": "🛡️", "title": "Specjalista Wytrzymałego PETG", "desc": "Ukończ 10 technicznych wydruków z wytrzymałego i odpornego termicznie filamentu PETG.", "xp": 200, "progress": min(10, len(petg_prints)), "target": 10, "search_query": "functional clamp hook petg", "theme": "mechanical"},
        {"id": "ch_dry", "icon": "🔥", "title": "Strażnik Suchej Nitki", "desc": "Zarejestruj suszenie min. 2 szpul filamentu lub wydrukuj pojemnik na silikagel.", "xp": 140, "progress": min(2, len(dried_spools)), "target": 2, "search_query": "spool desiccant container", "theme": "printer_mods"},
        {"id": "ch_poly", "icon": "🧪", "title": "Alchemik Polimerów (3+ Rodziny)", "desc": "Posiadaj w magazynie co najmniej 3 różne rodziny materiałów (np. PLA, PETG, TPU lub ASA).", "xp": 170, "progress": min(3, distinct_mats), "target": 3, "search_query": "tpu anti vibration feet damper", "theme": "calibration_pro"},
        {"id": "ch_roi", "icon": "💰", "title": "Drukarka Zarabia na Siebie", "desc": "Wyceń w kalkulatorze PLN i zapisz min. 2 zlecenia w rejestrze zwrotu inwestycji ROI.", "xp": 240, "progress": min(2, len(profitable_orders)), "target": 2, "search_query": "spiral vase lamp modern planter", "theme": "high_roi"},
    ]

    skill_trees = [
        {
            "id": "tree_engineer",
            "icon": "⚙️",
            "title": "Ścieżka Inżyniera & Mechaniki",
            "subtitle": "Części techniczne, PETG, przekładnie i modyfikacje",
            "nodes": [
                {"id": "sk_eng_1", "tier": 1, "title": "Pogromca PETG", "progress": min(5, len(petg_prints)), "target": 5, "xp": 100, "query": "functional clip holder petg"},
                {"id": "sk_eng_2", "tier": 2, "title": "Mechanik Przekładni", "progress": min(3, len(mech_prints)), "target": 3, "xp": 150, "query": "planetary gear ratchet print in place"},
                {"id": "sk_eng_3", "tier": 3, "title": "Tuner Bambu Lab", "progress": min(6, len(a1_upgrades)), "target": 6, "xp": 200, "query": "bambu a1 mini mod upgrade"},
                {"id": "sk_eng_4", "tier": 4, "title": "Mistrz Moto-Części", "progress": min(4, len(auto_prints)), "target": 4, "xp": 260, "query": "bmw car interior clip mount"},
            ],
        },
        {
            "id": "tree_creator",
            "icon": "🎨",
            "title": "Ścieżka Kreatora, Makiet & AMS",
            "subtitle": "Wielokolor, Kit Cards, tryb wazy i modele ruchome",
            "nodes": [
                {"id": "sk_cre_1", "tier": 1, "title": "Mistrz Trybu Wazy", "progress": min(2, len(vase_prints)), "target": 2, "xp": 100, "query": "spiral vase mode container lamp"},
                {"id": "sk_cre_2", "tier": 2, "title": "Kolekcjoner Kit Cards", "progress": min(3, len(kit_prints)), "target": 3, "xp": 150, "query": "kit card airplane retro pc"},
                {"id": "sk_cre_3", "tier": 3, "title": "Animator Flexi & DUMMY 13", "progress": min(4, len(flexi_prints)), "target": 4, "xp": 200, "query": "dummy 13 articulated dragon"},
                {"id": "sk_cre_4", "tier": 4, "title": "Dyrygent Wielokoloru AMS", "progress": min(5, len(multicolor_prints)), "target": 5, "xp": 280, "query": "multicolor ams art coaster"},
            ],
        },
        {
            "id": "tree_architect",
            "icon": "🧰",
            "title": "Ścieżka Architekta Przestrzeni",
            "subtitle": "Gridfinity, organizacja kabli, biurka i szuflad",
            "nodes": [
                {"id": "sk_arc_1", "tier": 1, "title": "Łowca Końcówek (<35 min)", "progress": min(5, len(sprint_prints)), "target": 5, "xp": 90, "query": "filament clip cable holder"},
                {"id": "sk_arc_2", "tier": 2, "title": "Porządek na Biurku", "progress": min(6, len(grid_prints)), "target": 6, "xp": 150, "query": "under desk headphone cable stand"},
                {"id": "sk_arc_3", "tier": 3, "title": "System Gridfinity", "progress": min(12, len(grid_prints)), "target": 12, "xp": 220, "query": "gridfinity baseplate bin"},
                {"id": "sk_arc_4", "tier": 4, "title": "Bibliotekarz 3D (10+ Modeli)", "progress": min(10, library_count + bookmarks_count), "target": 10, "xp": 200, "query": "rugged box organizer"},
            ],
        },
        {
            "id": "tree_tycoon",
            "icon": "💼",
            "title": "Ścieżka Produkcji & ROI",
            "subtitle": "Niezawodność, długie serie, suszenie i zarabianie",
            "nodes": [
                {"id": "sk_tyc_1", "tier": 1, "title": "Pięćdziesiątka na Stole", "progress": min(50, comp_cnt), "target": 50, "xp": 150, "query": "pocket phone stand gift"},
                {"id": "sk_tyc_2", "tier": 2, "title": "Setka Wydruków (100+)", "progress": min(100, comp_cnt), "target": 100, "xp": 250, "query": "trophy award stand"},
                {"id": "sk_tyc_3", "tier": 3, "title": "200 Wydruków Pro", "progress": min(200, comp_cnt), "target": 200, "xp": 400, "query": "self watering planter modern"},
                {"id": "sk_tyc_4", "tier": 4, "title": "Zyskowne Studio 3D (3 Zlecenia)", "progress": min(3, len(profitable_orders)), "target": 3, "xp": 320, "query": "vase lamp shade led"},
            ],
        },
    ]

    earned_xp = int(comp_cnt * 12 + round(motogodziny * 2.5) + streak_days * 15)
    completed_challenges = 0
    for ch in challenges:
        ch["done"] = ch["progress"] >= ch["target"]
        ch["missing"] = max(0, int(ch["target"]) - int(ch["progress"]))
        ch["pct"] = int(min(100, round((ch["progress"] / max(1, ch["target"])) * 100)))
        if ch["done"]:
            earned_xp += int(ch["xp"])
            completed_challenges += 1

    unlocked_nodes = 0
    total_nodes = 0
    for tree in skill_trees:
        tree_done = 0
        for node in tree["nodes"]:
            total_nodes += 1
            node["done"] = node["progress"] >= node["target"]
            node["pct"] = int(min(100, round((node["progress"] / max(1, node["target"])) * 100)))
            if node["done"]:
                earned_xp += int(node["xp"])
                unlocked_nodes += 1
                tree_done += 1
        tree["unlocked_count"] = tree_done
        tree["total_count"] = len(tree["nodes"])
        tree["pct"] = int(round((tree_done / max(1, len(tree["nodes"]))) * 100))

    level = 1
    rank_name = RPG_RANKS[0][1]
    rank_perk = RPG_RANKS[0][3]
    prev_threshold = 0
    next_xp = RPG_RANKS[1][0]
    for idx, (threshold, rname, _lvl_txt, perk) in enumerate(RPG_RANKS):
        if earned_xp >= threshold:
            level = idx + 1
            rank_name = rname
            rank_perk = perk
            prev_threshold = threshold
        else:
            next_xp = threshold
            break
    else:
        next_xp = earned_xp + 1500

    level_progress_pct = int(
        min(100, max(3, round(((earned_xp - prev_threshold) / max(1, next_xp - prev_threshold)) * 100)))
    )

    active_quests: list[dict[str, Any]] = []
    for ch in challenges:
        if not ch["done"]:
            active_quests.append(
                {
                    "id": ch["id"],
                    "icon": ch["icon"],
                    "title": ch["title"],
                    "desc": ch["desc"],
                    "xp": ch["xp"],
                    "progress": ch["progress"],
                    "target": ch["target"],
                    "missing": ch["missing"],
                    "pct": ch["pct"],
                    "search_query": ch["search_query"],
                    "kind": "challenge",
                }
            )
    for tree in skill_trees:
        for node in tree["nodes"]:
            if not node["done"]:
                active_quests.append(
                    {
                        "id": node["id"],
                        "icon": tree["icon"],
                        "title": f"{tree['title'].split()[1]}: {node['title']}",
                        "desc": f"Brakuje jeszcze {max(1, node['target'] - node['progress'])} do odblokowania Tieru {node['tier']}!",
                        "xp": node["xp"],
                        "progress": node["progress"],
                        "target": node["target"],
                        "missing": max(1, node["target"] - node["progress"]),
                        "pct": node["pct"],
                        "search_query": node["query"],
                        "kind": "skill_node",
                    }
                )
                break

    active_quests.sort(key=lambda q: (q["pct"], q["xp"]), reverse=True)
    iso_week = now_utc.isocalendar()[1]
    boss = dict(WEEKLY_BOSS_POOL[iso_week % len(WEEKLY_BOSS_POOL)])

    return {
        "xp": earned_xp,
        "prev_rank_xp": prev_threshold,
        "next_rank_xp": next_xp,
        "xp_to_next_rank": max(0, next_xp - earned_xp),
        "level": level,
        "max_level": len(RPG_RANKS),
        "level_progress_pct": level_progress_pct,
        "rank_title": rank_name,
        "rank_perk": rank_perk,
        "ranks_ladder": [
            {"level": i + 1, "xp_required": th, "title": rn, "perk": pk, "unlocked": earned_xp >= th}
            for i, (th, rn, _, pk) in enumerate(RPG_RANKS)
        ],
        "streak_days": streak_days,
        "prints_last_7_days": prints_7d,
        "completed_challenges": completed_challenges,
        "total_challenges": len(challenges),
        "unlocked_skill_nodes": unlocked_nodes,
        "total_skill_nodes": total_nodes,
        "total_kg_printed": round(total_kg, 2),
        "weekly_boss": boss,
        "next_best_quests": active_quests[:6],
        "skill_trees": skill_trees,
        "challenges": challenges,
    }


async def _cached_multi_engine_stream(
    query: str,
    bambu_token: str | None,
    page: int = 1,
    per_engine: int = 20,
    include_extra_engines: bool = True,
) -> list[dict[str, Any]]:
    """Queries MakerWorld + Printables + Thangs (+ MyMiniFactory + GitHub/NASA) concurrently for massive model volume!"""
    page = max(1, int(page or 1))
    offset = (page - 1) * per_engine
    ckey = f"{query.lower().strip()}|p{page}|n{per_engine}|x{int(include_extra_engines)}"
    now_m = time.monotonic()
    hit = _REC_LIVE_CACHE.get(ckey)
    if hit and (now_m - hit[0]) < _REC_CACHE_TTL_SEC:
        return [dict(x) for x in hit[1]]

    tasks: list[Any] = [
        search_makerworld(query, bambu_token, limit=per_engine, offset=offset, sort="downloads", enrich_meta=False),
        search_printables(query, limit=per_engine, offset=offset, sort="downloads"),
        search_thangs(query, page=page, page_size=min(24, per_engine)),
    ]
    if include_extra_engines:
        tasks.append(search_myminifactory(query, page=page, sort="smart"))
        tasks.append(search_github_3d_repos(query, limit=8, page=page, sort="smart"))
        if any(w in query.lower() for w in ("nasa", "space", "apollo", "dinosaur", "skeleton", "fossil", "shuttle")):
            tasks.append(search_smithsonian_3d(query, page=page, rows=8))

    raw_lists = await asyncio.gather(*tasks, return_exceptions=True)
    clean_lists: list[list[dict[str, Any]]] = [
        res if isinstance(res, list) else [] for res in raw_lists
    ]

    # Enrich top MakerWorld hits from SQLite cache + fast parallel API
    if clean_lists and clean_lists[0]:
        try:
            await _enrich_makerworld_items_meta(clean_lists[0][:8], bambu_token)
        except Exception:
            pass

    merged: list[dict[str, Any]] = []
    max_l = max((len(lst) for lst in clean_lists), default=0)
    for i in range(max_l):
        for lst in clean_lists:
            if i < len(lst):
                merged.append(dict(lst[i]))

    if merged:
        if len(_REC_LIVE_CACHE) >= 128:
            expired = [k for k, (ts, _) in _REC_LIVE_CACHE.items() if (now_m - ts) >= _REC_CACHE_TTL_SEC]
            for ek in expired:
                _REC_LIVE_CACHE.pop(ek, None)
            while len(_REC_LIVE_CACHE) >= 128:
                oldest_k = min(_REC_LIVE_CACHE, key=lambda k: _REC_LIVE_CACHE[k][0])
                _REC_LIVE_CACHE.pop(oldest_k, None)
        _REC_LIVE_CACHE[ckey] = (now_m, merged)
    return merged


def _decorate_recommendation_item(
    item: dict[str, Any],
    spools: list[dict[str, Any]],
    reason_pl: str,
    reason_badge: str,
    xp_reward: int,
    lane_id: str,
    default_cost_kg: float = 60.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
    bookmarked_keys: set[tuple[str, str]] | None = None,
    gamification_enabled: bool = True,
    printer_bed_mm: tuple[int, int, int] = (180, 180, 180),
) -> dict[str, Any]:
    out = dict(item)
    match_model_against_spools(
        out,
        spools,
        default_cost_kg=default_cost_kg,
        energy_rate_kwh=energy_rate_kwh,
        avg_watts=avg_watts,
    )
    wg = float(out.get("weight_g") or 0.0)
    dsec = int(out.get("duration_sec") or 0)
    est_g = wg if wg > 0 else 0.0
    est_min = int(round(dsec / 60.0)) if dsec > 0 else 0

    if wg > 0 and (out.get("estimated_cost_pln") is None or float(out.get("estimated_cost_pln") or 0) <= 0):
        q = calculate_print_quote(
            title=str(out.get("title") or "Model 3D"),
            grams=wg,
            print_seconds=dsec if dsec > 0 else int(round(wg * 100)),
            filament_cost_per_kg=default_cost_kg,
            energy_rate_kwh=energy_rate_kwh,
            avg_watts=avg_watts,
        )
        out["estimated_cost_pln"] = round(
            float((q.get("breakdown_unit") or {}).get("raw_cost_pln") or q.get("friend_unit_pln") or 0.0), 2
        )

    plat = str(out.get("platform") or "web")
    eid = str(out.get("id") or "")
    out["model_key"] = f"{plat}:{eid}"
    out["is_bookmarked"] = bool(bookmarked_keys and (plat, eid) in bookmarked_keys)
    out["bookmarked"] = out["is_bookmarked"]
    out["weight_grams"] = round(est_g, 1) if est_g > 0 else 0.0
    out["grams"] = out["weight_grams"]
    out["print_minutes"] = est_min
    out["minutes"] = est_min
    out["enough_filament"] = out.get("spool_match_status") != "insufficient"
    out["rec_lane"] = lane_id
    out["reason_pl"] = reason_pl
    out["reason_badge"] = reason_badge
    out["xp_reward"] = int(xp_reward) if gamification_enabled else 0
    out["smart_score"] = _compute_smart_score(out, 0)
    enrich_model_pro_metadata(
        out,
        spools,
        printer_bed_mm=printer_bed_mm,
        warmup_minutes=12,
        gamification_enabled=gamification_enabled,
    )
    return out


def build_offline_curated_recommendations(
    spools: list[dict[str, Any]],
    prints: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    motogodziny: float,
    preferred_themes_csv: str = "",
    dismissed_keys: set[str] | None = None,
    default_cost_kg: float = 60.0,
    gamification_enabled: bool = True,
    lang: str = "pl",
    bookmarks_count: int = 0,
    library_count: int = 0,
) -> dict[str, Any]:
    """Zero-network personalized Blueprint & RPG MAX snapshot (264 Blueprints, embedded in Dashboard & Mobile Seed!)."""
    is_pl = (lang or "pl").strip().lower().startswith("pl")
    dismissed = dismissed_keys or set()
    taste = analyze_user_taste_profile(prints, spools, preferred_themes_csv=preferred_themes_csv)
    rpg = evaluate_rpg_gamification(
        prints,
        spools,
        orders,
        motogodziny,
        bookmarks_count=bookmarks_count,
        library_count=library_count,
        gamification_enabled=gamification_enabled,
        lang=lang,
    )

    if not is_pl:
        for lst_k in ("top_themes", "all_themes", "unexplored_themes"):
            for th_obj in taste.get(lst_k, []):
                if th_obj.get("short_en"):
                    th_obj["short"] = th_obj["short_en"]
                if th_obj.get("label_en"):
                    th_obj["label"] = th_obj["label_en"]

    printed_norms = taste["_already_printed_norms"]
    printed_tokens = taste["_already_printed_tokens"]
    top_theme_ids = {t["id"]: idx for idx, t in enumerate(taste["top_themes"])}
    localized_bps = get_blueprints_localized(lang)

    enriched_bps: list[dict[str, Any]] = []
    for bp in localized_bps:
        if _already_printed_or_dismissed(bp["title"], "blueprint", bp["id"], printed_norms, printed_tokens, dismissed):
            continue
        want_mat = bp["mat"].upper().strip().partition(" ")[0]
        match_sp = next(
            (
                s for s in spools
                if (s.get("material") or "").upper().strip().partition(" ")[0] == want_mat
                and s.get("assigned_slots")
                and float(s.get("remaining_g") or 0) >= bp["grams"]
            ),
            next(
                (
                    s for s in spools
                    if (s.get("material") or "").upper().strip().partition(" ")[0] == want_mat
                    and float(s.get("remaining_g") or 0) >= bp["grams"]
                ),
                None,
            ),
        )
        fil_cost_kg = float((match_sp.get("effective_cost_per_kg") or match_sp.get("cost_per_kg") or default_cost_kg) if match_sp else default_cost_kg)
        self_pln = round((bp["grams"] / 1000.0) * fil_cost_kg * 1.08 + (bp["mins"] / 60.0) * 0.12, 2)
        t_info = THEME_BY_ID.get(bp["theme"], TASTE_THEMES[0])
        ex_list = next((x["examples"] for x in taste["all_themes"] if x["id"] == bp["theme"]), [])
        if ex_list:
            reason_txt = (
                f"{t_info['icon']} Bo drukowałeś: {ex_list[0][:38]}"
                if is_pl
                else f"{t_info['icon']} Because you printed: {ex_list[0][:38]}"
            )
        elif bp["theme"] in taste["pinned_themes"]:
            reason_txt = (
                f"📌 Twój ulubiony temat: {t_info['short']}"
                if is_pl
                else f"📌 Pinned theme: {bp.get('category_label') or t_info['id']}"
            )
        else:
            reason_txt = (
                f"🧭 Polecany projekt: {t_info['short']}"
                if is_pl
                else f"🧭 Recommended: {bp.get('category_label') or t_info['id']}"
            )

        rank_boost = (12 - top_theme_ids[bp["theme"]] * 2) if bp["theme"] in top_theme_ids else 1
        if match_sp and match_sp.get("assigned_slots"):
            rank_boost += 3

        enriched_bps.append(
            {
                **bp,
                "xp": int(bp["xp"]) if gamification_enabled else 0,
                "theme_label": t_info["short"] if is_pl else (bp.get("dept_label") or t_info["id"]),
                "theme_icon": t_info["icon"],
                "reason_pl": reason_txt,
                "estimated_cost_pln": self_pln,
                "ready_spool": (
                    f"{match_sp['material']} {match_sp['color_name']} ({match_sp['remaining_g']:.0f}g)"
                    if match_sp
                    else None
                ),
                "ready_spool_hex": match_sp.get("hex") if match_sp else None,
                "in_ams_now": bool(match_sp and match_sp.get("assigned_slots")),
                "_score": rank_boost,
            }
        )

    enriched_bps.sort(key=lambda x: (x["_score"], x["in_ams_now"], x["xp"]), reverse=True)
    clean_taste = {k: v for k, v in taste.items() if not k.startswith("_")}
    return {
        "taste_profile": clean_taste,
        "gamification": rpg,
        "smart_blueprints": enriched_bps,
        "top_picks_instant": enriched_bps[:16],
        "departments": get_departments_localized(lang),
        "categories_48": get_categories_48_localized(lang, include_hot=False),
    }


async def get_personalized_recommendations(
    *,
    bambu_token: str | None,
    spools: list[dict[str, Any]],
    prints: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    motogodziny: float,
    bookmarks: list[dict[str, Any]] | None = None,
    library_items: list[dict[str, Any]] | None = None,
    dismissed_keys: set[str] | None = None,
    preferred_themes_csv: str = "",
    purpose: str = "all",
    time_mode: str = "auto",
    spool_id: int = 0,
    only_3mf: bool = False,
    sort: str = "smart",
    only_my_spools: bool = False,
    match_ams_palette: bool = False,
    spool_killer_mode: bool = False,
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
    only_bookmarked: bool = False,
    can_inspect_only: bool = False,
    min_rating: float = 0.0,
    min_downloads: int = 0,
    min_likes: int = 0,
    open_license_only: bool = False,
    gamification_enabled: bool = True,
    lang: str = "pl",
    page: int = 1,
    seed: int = 0,
    default_cost_kg: float = 60.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
    printer_model: str = "A1 Mini",
    printer_bed_mm: tuple[int, int, int] = (180, 180, 180),
) -> dict[str, Any]:
    """Delivers 180–280+ unique live personalized 3D models per page across 8 smart lanes + 24 filters + 28 sorts!"""
    is_pl = (lang or "pl").strip().lower().startswith("pl")
    bookmarks = bookmarks or []
    library_items = library_items or []
    dismissed = dismissed_keys or set()
    page = max(1, int(page or 1))
    rng_idx = max(0, int(seed)) + (page - 1) * 2
    api_page = ((page - 1) // 2) + 1

    eff_max_minutes = int(max_minutes or 0)
    if finish_by_hhmm:
        fb_m = compute_finish_by_max_minutes(finish_by_hhmm, warmup_minutes=12)
        if fb_m > 0:
            eff_max_minutes = min(eff_max_minutes, fb_m) if eff_max_minutes > 0 else fb_m

    bm_keys = {(str(b.get("platform") or ""), str(b.get("external_id") or b.get("id") or "")) for b in bookmarks}

    taste = analyze_user_taste_profile(
        prints=prints,
        spools=spools,
        bookmarks=bookmarks,
        library_items=library_items,
        preferred_themes_csv=preferred_themes_csv,
    )
    rpg = evaluate_rpg_gamification(
        prints=prints,
        spools=spools,
        orders=orders,
        motogodziny=motogodziny,
        bookmarks_count=len(bookmarks),
        library_count=len(library_items),
        gamification_enabled=gamification_enabled,
        lang=lang,
    )

    if not is_pl:
        for lst_k in ("top_themes", "all_themes", "unexplored_themes"):
            for th_obj in taste.get(lst_k, []):
                if th_obj.get("short_en"):
                    th_obj["short"] = th_obj["short_en"]
                if th_obj.get("label_en"):
                    th_obj["label"] = th_obj["label_en"]

    printed_norms = taste["_already_printed_norms"]
    printed_tokens = taste["_already_printed_tokens"]

    selected_spool = next((s for s in spools if int(s["id"]) == int(spool_id)), None) if spool_id else None
    positive_spools = [s for s in spools if float(s.get("remaining_g") or 0) > 8]
    low_spool = min(positive_spools, key=lambda s: float(s.get("remaining_g") or 9999)) if positive_spools else None
    mounted_spools = [s for s in positive_spools if s.get("assigned_slots")] or positive_spools[:4]

    local_hour = datetime.now().hour
    effective_time_mode = time_mode
    if effective_time_mode == "auto":
        if local_hour >= 22 or local_hour < 6:
            effective_time_mode = "night_marathon"
        elif 6 <= local_hour < 12:
            effective_time_mode = "sprint_45m"
        elif 12 <= local_hour < 18:
            effective_time_mode = "afternoon_2h"
        else:
            effective_time_mode = "evening_90m"

    is_pl = (lang or "pl").strip().lower().startswith("pl")
    if not is_pl:
        for lst_k in ("top_themes", "all_themes", "unexplored_themes"):
            for th_obj in taste.get(lst_k, []):
                if th_obj.get("short_en"):
                    th_obj["short"] = th_obj["short_en"]
                if th_obj.get("label_en"):
                    th_obj["label"] = th_obj["label_en"]

    time_configs: dict[str, tuple[str, list[str], int, int]] = {
        "sprint_45m": (
            "⚡ Szybki Sprint (< 45 min)" if is_pl else "⚡ Quick Sprint (< 45 min)",
            ["quick print useful clip holder", "mini gadget keychain tool", "fast print cable organizer"],
            0,
            50,
        ),
        "evening_90m": (
            "☕ Wieczorny Projekt (45–120 min)" if is_pl else "☕ Evening Build (45–120 min)",
            ["desk gadget print in place", "phone headphone stand organizer", "clever home tool holder"],
            20,
            145,
        ),
        "afternoon_2h": (
            "🌤️ Popołudniowy Wydruk (1–3 godz.)" if is_pl else "🌤️ Afternoon Build (1–3h)",
            ["functional workshop organizer stand", "gridfinity storage bin holder", "modern planter desk lamp"],
            30,
            210,
        ),
        "night_marathon": (
            "🌙 Nocny Maraton (Drukuj gdy śpisz!)" if is_pl else "🌙 Overnight Marathon (Print While You Sleep!)",
            ["rugged box organizer large", "gridfinity tool station drawer", "articulated dragon dummy 13 armor"],
            75,
            960,
        ),
    }
    time_label, time_queries, min_mins_pref, max_mins_pref = time_configs.get(
        effective_time_mode, time_configs["evening_90m"]
    )
    q_time = time_queries[rng_idx % len(time_queries)]

    purpose_map: dict[str, tuple[str, list[str]]] = {
        "car_auto": ("🚗 Do Samochodu & Garażu" if is_pl else "🚗 Car & Garage", THEME_BY_ID["automotive"]["queries"]),
        "printer_upgrade": ("🟢 Ulepszenie Drukarki & AMS" if is_pl else "🟢 Printer & AMS Mods", THEME_BY_ID["printer_mods"]["queries"]),
        "workshop": ("🧰 Warsztat, Pudełka & Gridfinity" if is_pl else "🧰 Workshop, Boxes & Gridfinity", THEME_BY_ID["workshop_org"]["queries"]),
        "mechanical": ("⚙️ Ruchoma Mechanika & Przekładnie" if is_pl else "⚙️ Print-in-Place Mechanics & Gears", THEME_BY_ID["mechanical"]["queries"]),
        "kit_cards": ("✈️ Kit Cards & Modele Składane" if is_pl else "✈️ Kit Cards & Scale Models", THEME_BY_ID["kit_cards_models"]["queries"]),
        "gift": ("🎁 Efektowny Prezent WOW" if is_pl else "🎁 WOW Gift Ideas", ["articulated crystal dragon", "labyrinth puzzle gift box", "infinity cube print in place", "low poly animal sculpture"]),
        "sell_roi": ("💰 Hity Sprzedażowe ROI" if is_pl else "💰 High-ROI Bestsellers", THEME_BY_ID["high_roi"]["queries"]),
        "fun_flexi": ("🎮 Fidgety EDC & DUMMY 13" if is_pl else "🎮 EDC Fidgets & DUMMY 13", ["dummy 13 action figure", "fidget slider clicker", "articulated flexi octopus", "gyroscope spinner edc"]),
    }

    top_themes_list = taste["top_themes"]
    top_t1 = THEME_BY_ID.get(top_themes_list[0]["id"] if top_themes_list else "printer_mods", TASTE_THEMES[1])
    top_t2 = THEME_BY_ID.get(top_themes_list[1]["id"] if len(top_themes_list) > 1 else "workshop_org", TASTE_THEMES[4])
    top_t3 = THEME_BY_ID.get(top_themes_list[2]["id"] if len(top_themes_list) > 2 else "kit_cards_models", TASTE_THEMES[3])
    top_t4 = THEME_BY_ID.get(top_themes_list[3]["id"] if len(top_themes_list) > 3 else "automotive", TASTE_THEMES[0])
    unexp_t1 = THEME_BY_ID.get(taste["unexplored_themes"][0]["id"] if taste["unexplored_themes"] else "flexi_art", TASTE_THEMES[7])
    unexp_t2 = THEME_BY_ID.get(taste["unexplored_themes"][1]["id"] if len(taste["unexplored_themes"]) > 1 else "high_roi", TASTE_THEMES[8])

    if purpose in purpose_map:
        p_queries = purpose_map[purpose][1]
        q_fy_1 = p_queries[rng_idx % len(p_queries)]
        q_fy_2 = p_queries[(rng_idx + 1) % len(p_queries)]
        q_recent_1 = p_queries[(rng_idx + 2) % len(p_queries)]
    else:
        q_fy_1 = top_t1["queries"][rng_idx % len(top_t1["queries"])]
        q_fy_2 = top_t2["queries"][(rng_idx + 1) % len(top_t2["queries"])]
        # Recent-prints dedicated stream (e.g. Kit Cards + BMW/Automotive!)
        q_recent_1 = top_t3["queries"][rng_idx % len(top_t3["queries"])]
    q_recent_2 = top_t4["queries"][rng_idx % len(top_t4["queries"])]

    top_quest = rpg["next_best_quests"][0] if rpg["next_best_quests"] else {
        "title": "Mistrz Wielokoloru AMS" if is_pl else "AMS Multicolor Master",
        "xp": 220,
        "search_query": "multicolor ams coaster sign",
    }
    second_quest = rpg["next_best_quests"][1] if len(rpg["next_best_quests"]) > 1 else rpg["weekly_boss"]
    q_quest_1 = str(top_quest.get("search_query") or top_quest.get("query") or "bambu lab upgrade")
    q_quest_2 = str(second_quest.get("search_query") or second_quest.get("query") or rpg["weekly_boss"]["query"])

    has_petg_mounted = any("PETG" in (s.get("material") or "").upper() for s in mounted_spools)
    distinct_mounted_colors = len({s.get("hex") for s in mounted_spools})
    if selected_spool:
        sp_mat = (selected_spool.get("material") or "PLA").upper()
        sp_rem = float(selected_spool.get("remaining_g") or 0.0)
        if sp_rem < 90:
            q_spool = ["small quick print clip keychain", "mini holder cable comb"][rng_idx % 2]
        elif "PETG" in sp_mat:
            q_spool = ["functional bracket hook clamp", "car workshop organizer holder"][rng_idx % 2]
        else:
            q_spool = ["kit card stand gadget organizer", "print in place desk accessory"][rng_idx % 2]
        spool_lane_reason = (
            f"🧵 Pod wybraną szpulę #{selected_spool['id']} {sp_mat} {selected_spool['color_name']} ({sp_rem:.0f}g)"
            if is_pl
            else f"🧵 Matched to spool #{selected_spool['id']} {sp_mat} {selected_spool['color_name']} ({sp_rem:.0f}g)"
        )
    elif low_spool and float(low_spool.get("remaining_g") or 9999) <= 340:
        q_spool = [
            "filament clip cable holder keychain",
            "pocket phone stand edc mini",
            "kit card airplane car mini",
        ][rng_idx % 3]
        spool_lane_reason = (
            f"🧵 Pod szpulę #{low_spool['id']} {low_spool['material']} {low_spool['color_name']} ({low_spool['remaining_g']:.0f}g)"
            if is_pl
            else f"🧵 Ideal for spool #{low_spool['id']} {low_spool['material']} {low_spool['color_name']} ({low_spool['remaining_g']:.0f}g)"
        )
    elif distinct_mounted_colors >= 3:
        q_spool = "multicolor ams coaster sign kit card"
        spool_lane_reason = (
            f"🎨 Wykorzystuje Twoje {distinct_mounted_colors} kolory w AMS!"
            if is_pl
            else f"🎨 Uses your {distinct_mounted_colors} loaded AMS colors!"
        )
    elif has_petg_mounted:
        q_spool = "functional workshop clamp car holder"
        spool_lane_reason = "🛡️ Pod załadowany w AMS wytrzymały PETG" if is_pl else "🛡️ Tailored for your loaded tough PETG"
    else:
        q_spool = "print in place desk gadget"
        spool_lane_reason = "🧵 Dopasowane do Twoich załadowanych szpul" if is_pl else "🧵 Matched to your loaded spools"

    q_mech = THEME_BY_ID["mechanical"]["queries"][(rng_idx + 2) % len(THEME_BY_ID["mechanical"]["queries"])]
    q_roi = THEME_BY_ID["high_roi"]["queries"][rng_idx % len(THEME_BY_ID["high_roi"]["queries"])]
    q_explore_1 = unexp_t1["queries"][rng_idx % len(unexp_t1["queries"])]
    q_explore_2 = unexp_t2["queries"][(rng_idx + 1) % len(unexp_t2["queries"])]

    # Launch 11 high-volume multi-engine query streams in parallel -> 300+ raw candidates, 200+ unique clean models!
    async def _empty_stream() -> list[dict[str, Any]]:
        return []

    (
        fy1_raw,
        fy2_raw,
        rec1_raw,
        rec2_raw,
        q1_raw,
        q2_raw,
        sp_raw,
        tm_raw,
        mech_raw,
        roi_raw,
        exp1_raw,
        exp2_raw,
    ) = await asyncio.gather(
        _cached_multi_engine_stream(q_fy_1, bambu_token, page=api_page, per_engine=18, include_extra_engines=True),
        _cached_multi_engine_stream(q_fy_2, bambu_token, page=api_page, per_engine=16, include_extra_engines=False),
        _cached_multi_engine_stream(q_recent_1, bambu_token, page=api_page, per_engine=16, include_extra_engines=True),
        _cached_multi_engine_stream(q_recent_2, bambu_token, page=api_page, per_engine=16, include_extra_engines=False),
        (
            _cached_multi_engine_stream(q_quest_1, bambu_token, page=api_page, per_engine=16, include_extra_engines=False)
            if gamification_enabled
            else _empty_stream()
        ),
        (
            _cached_multi_engine_stream(q_quest_2, bambu_token, page=api_page, per_engine=14, include_extra_engines=False)
            if gamification_enabled
            else _empty_stream()
        ),
        _cached_multi_engine_stream(q_spool, bambu_token, page=api_page, per_engine=18, include_extra_engines=False),
        _cached_multi_engine_stream(q_time, bambu_token, page=api_page, per_engine=18, include_extra_engines=False),
        _cached_multi_engine_stream(q_mech, bambu_token, page=api_page, per_engine=18, include_extra_engines=True),
        _cached_multi_engine_stream(q_roi, bambu_token, page=api_page, per_engine=16, include_extra_engines=True),
        _cached_multi_engine_stream(q_explore_1, bambu_token, page=api_page, per_engine=16, include_extra_engines=True),
        _cached_multi_engine_stream(q_explore_2, bambu_token, page=api_page, per_engine=14, include_extra_engines=False),
    )

    seen_global: set[str] = set()

    def _collect_lane(
        raw_items: list[dict[str, Any]],
        lane_id: str,
        reason_pl: str,
        badge: str,
        xp_val: int,
        max_items: int = 36,
        max_grams_cap: float = 0.0,
        min_mins: int = 0,
        max_mins: int = 0,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for it in raw_items:
            plat = str(it.get("platform") or "")
            eid = str(it.get("id") or "")
            title = str(it.get("title") or "").strip()
            if not eid or not title:
                continue
            gkey = f"{plat}:{eid}"
            if gkey in seen_global:
                continue
            if only_3mf and not it.get("has_3mf") and plat != "makerworld":
                continue
            if _already_printed_or_dismissed(title, plat, eid, printed_norms, printed_tokens, dismissed):
                continue

            wg = float(it.get("weight_g") or 0.0)
            if max_grams_cap > 0 and wg > max_grams_cap:
                continue
            dsec = int(it.get("duration_sec") or 0)
            if dsec > 0:
                dmin = dsec / 60.0
                if max_mins > 0 and dmin > max_mins * 1.45:
                    continue
                if min_mins > 0 and dmin < min_mins * 0.5:
                    continue

            seen_global.add(gkey)
            dec = _decorate_recommendation_item(
                it,
                spools=spools,
                reason_pl=reason_pl,
                reason_badge=badge,
                xp_reward=xp_val,
                lane_id=lane_id,
                default_cost_kg=default_cost_kg,
                energy_rate_kwh=energy_rate_kwh,
                avg_watts=avg_watts,
                bookmarked_keys=bm_keys,
                gamification_enabled=gamification_enabled,
                printer_bed_mm=printer_bed_mm,
            )
            if not passes_pro_filters_24(
                dec,
                only_3mf=only_3mf,
                only_my_spools=only_my_spools,
                match_ams_palette=match_ams_palette,
                spool_killer_mode=spool_killer_mode,
                spool_id=spool_id,
                selected_spool=selected_spool,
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
                only_bookmarked=only_bookmarked,
                can_inspect_only=can_inspect_only,
                min_rating=min_rating,
                min_downloads=min_downloads,
                min_likes=min_likes,
                open_license_only=open_license_only,
            ):
                seen_global.discard(gkey)
                continue
            out.append(dec)
            if len(out) >= max_items:
                break
        return out

    t1_short = top_t1["short"] if is_pl else (top_themes_list[0].get("short") if top_themes_list else "Bambu Mods")
    t2_short = top_t2["short"] if is_pl else (top_themes_list[1].get("short") if len(top_themes_list) > 1 else "Workshop")
    t3_short = top_t3["short"] if is_pl else (top_themes_list[2].get("short") if len(top_themes_list) > 2 else "Kit Cards")
    t4_short = top_t4["short"] if is_pl else (top_themes_list[3].get("short") if len(top_themes_list) > 3 else "Automotive")
    ux1_lbl = unexp_t1["label"] if is_pl else (taste["unexplored_themes"][0].get("label") if taste["unexplored_themes"] else "Flexi & DUMMY 13")
    ux2_lbl = unexp_t2["label"] if is_pl else (taste["unexplored_themes"][1].get("label") if len(taste["unexplored_themes"]) > 1 else "High-ROI Sales")
    ux1_short = unexp_t1["short"] if is_pl else (taste["unexplored_themes"][0].get("short") if taste["unexplored_themes"] else "Flexi")
    ux2_short = unexp_t2["short"] if is_pl else (taste["unexplored_themes"][1].get("short") if len(taste["unexplored_themes"]) > 1 else "High-ROI")

    t1_ex = top_themes_list[0]["examples"][0][:34] if (top_themes_list and top_themes_list[0]["examples"]) else t1_short
    t2_ex = top_themes_list[1]["examples"][0][:34] if (len(top_themes_list) > 1 and top_themes_list[1]["examples"]) else t2_short
    t3_ex = top_themes_list[2]["examples"][0][:34] if (len(top_themes_list) > 2 and top_themes_list[2]["examples"]) else t3_short
    t4_ex = top_themes_list[3]["examples"][0][:34] if (len(top_themes_list) > 3 and top_themes_list[3]["examples"]) else t4_short

    fy_reason_1 = (
        (f"🎯 Kreator: {purpose_map[purpose][0]}" if is_pl else f"🎯 Goal: {purpose_map[purpose][0]}")
        if purpose in purpose_map
        else (f"{top_t1['icon']} W Twoim stylu (po: {t1_ex})" if is_pl else f"{top_t1['icon']} In your style (after: {t1_ex})")
    )
    fy_reason_2 = f"{top_t2['icon']} Pasuje do Twoich wydruków ({t2_ex})" if is_pl else f"{top_t2['icon']} Matches your prints ({t2_ex})"
    rec_reason_1 = f"{top_t3['icon']} Zainspirowane ostatnim: {t3_ex}" if is_pl else f"{top_t3['icon']} Inspired by recent: {t3_ex}"
    rec_reason_2 = f"{top_t4['icon']} Rozwinięcie serii: {t4_ex}" if is_pl else f"{top_t4['icon']} Continue series: {t4_ex}"

    b_style = "🧬 Twój Styl" if is_pl else "🧬 Your Style"
    b_recent = "Po Ostatnich" if is_pl else "Recent Series"
    lane_for_you = (
        _collect_lane(fy1_raw, "for_you", fy_reason_1, b_style, 145, max_items=28)
        + _collect_lane(fy2_raw, "for_you", fy_reason_2, b_style, 140, max_items=24)
    )
    lane_recent = (
        _collect_lane(rec1_raw, "recent_inspired", rec_reason_1, f"{top_t3['icon']} {b_recent}", 150, max_items=24)
        + _collect_lane(rec2_raw, "recent_inspired", rec_reason_2, f"{top_t4['icon']} {b_recent}", 150, max_items=24)
    )
    lane_quests = (
        _collect_lane(
            q1_raw, "xp_quests",
            f"🏆 {'Misja' if is_pl else 'Quest'}: {top_quest['title']} (+{top_quest['xp']} XP)",
            f"🏆 +{top_quest['xp']} XP", int(top_quest.get("xp") or 180), max_items=22
        )
        + _collect_lane(
            q2_raw, "xp_quests",
            f"👑 {'Wyzwanie' if is_pl else 'Challenge'}: {second_quest.get('title', 'Boss Print')[:42]}",
            "👑 Boss / Quest", int(second_quest.get("xp") or second_quest.get("xp_bonus") or 250), max_items=18
        )
    ) if gamification_enabled else []
    max_g_spool = float(selected_spool.get("remaining_g") or 0.0) if selected_spool else 0.0
    lane_spools = _collect_lane(
        sp_raw, "spool_match", spool_lane_reason,
        "🧵 Pod Twoje Szpule" if is_pl else "🧵 Spool Match", 135, max_items=34, max_grams_cap=max_g_spool
    )
    lane_time = _collect_lane(
        tm_raw, "time_fit", f"{time_label}",
        "⏱️ Na Teraz" if is_pl else "⏱️ Right Now", 130, max_items=34, min_mins=min_mins_pref, max_mins=max_mins_pref
    )
    lane_mech = _collect_lane(
        mech_raw, "mechanical_pip",
        "⚙️ Ruchoma Mechanika, Przekładnie & EDC" if is_pl else "⚙️ Moving Mechanics, Gears & EDC",
        "⚙️ Print-in-Place", 160, max_items=32
    )
    lane_roi = _collect_lane(
        roi_raw, "high_roi",
        "💰 Wysoka wartość rynkowa & Efekt WOW" if is_pl else "💰 High Market Value & WOW Factor",
        "💰 Hit ROI / Prezent" if is_pl else "💰 High ROI / Gift", 175, max_items=30
    )
    lane_explore = (
        _collect_lane(
            exp1_raw, "explore_new",
            f"🧭 {'Odkryj' if is_pl else 'Explore'}: {ux1_lbl}",
            f"{unexp_t1['icon']} {'Nowy Horyzont' if is_pl else 'New Horizon'}", 170, max_items=22
        )
        + _collect_lane(
            exp2_raw, "explore_new",
            f"🧭 {'Spróbuj' if is_pl else 'Try'}: {ux2_lbl}",
            f"{unexp_t2['icon']} {'Nowy Horyzont' if is_pl else 'New Horizon'}", 165, max_items=18
        )
    )

    lanes = [
        {
            "id": "for_you",
            "icon": "🧬",
            "title": "W Twoim Stylu — Główny Profil Gustu" if is_pl else "In Your Style — Personal Taste Profile",
            "subtitle": (
                f"Wybrane na podstawie {taste['analyzed_prints_count']} Twoich wydruków (automatycznie odfiltrowano już wydrukowane!)"
                if is_pl
                else f"Tailored from your {taste['analyzed_prints_count']} prints (already-printed models filtered out automatically!)"
            ),
            "items": lane_for_you,
        },
        {
            "id": "recent_inspired",
            "icon": "🚀",
            "title": f"Kontynuuj Swoje Ostatnie Serie ({t3_short} & {t4_short})" if is_pl else f"Continue Your Recent Series ({t3_short} & {t4_short})",
            "subtitle": (
                f"Na bazie Twoich najnowszych wydruków: {', '.join(taste['recent_anchors'][:3]) or 'Ostatnie projekty'}"
                if is_pl
                else f"Based on your latest prints: {', '.join(taste['recent_anchors'][:3]) or 'Recent projects'}"
            ),
            "items": lane_recent,
        },
        {
            "id": "xp_quests",
            "icon": "🏆",
            "title": f"Misje Szybkiego Awansu & Boss Tygodnia (+{top_quest['xp']}–550 XP)" if is_pl else f"Fast Rank-Up Quests & Weekly Boss (+{top_quest['xp']}–550 XP)",
            "subtitle": "Wydrukuj dowolny model z tego toru, aby wbić kolejną odznakę i poziom rangi!" if is_pl else "Print any model in this lane to unlock your next badge and rank!",
            "items": lane_quests,
        },
        {
            "id": "spool_match",
            "icon": "🧵",
            "title": "Idealne pod Twoje Załadowane Szpule i Końcówki" if is_pl else "Ideal for Your Loaded Spools & Remnants",
            "subtitle": spool_lane_reason,
            "items": lane_spools,
        },
        {
            "id": "time_fit",
            "icon": "⏱️",
            "title": f"Dopasowane do Czasu: {time_label}" if is_pl else f"Matched to Time Budget: {time_label}",
            "subtitle": "Modele dobrane do pory dnia i wybranego budżetu czasowego" if is_pl else "Models tailored to the current time of day and print window",
            "items": lane_time,
        },
        {
            "id": "mechanical_pip",
            "icon": "⚙️",
            "title": "Mechanika Print-in-Place, Przekładnie i Narzędzia 3D" if is_pl else "Print-in-Place Mechanics, Gears & 3D Tools",
            "subtitle": "Złożone ruchome mechanizmy wychodzące w całości ze stołu PEI" if is_pl else "Articulated mechanisms printing in one piece right off the PEI plate",
            "items": lane_mech,
        },
        {
            "id": "high_roi",
            "icon": "💰",
            "title": "Hity Sprzedażowe ROI & Prezenty Efektu WOW" if is_pl else "High-ROI Bestsellers & WOW Gift Ideas",
            "subtitle": "Niskie zużycie filamentu, wysoka wartość rynkowa w PLN" if is_pl else "Low filament usage with high perceived market value",
            "items": lane_roi,
        },
        {
            "id": "explore_new",
            "icon": "🧭",
            "title": f"Nowe Horyzonty ({ux1_short} & {ux2_short})" if is_pl else f"New Horizons ({ux1_short} & {ux2_short})",
            "subtitle": "Świeże kategorie, których jeszcze mało drukowałeś — rozwiń wszystkie 16 drzewek RPG!" if is_pl else "Fresh categories you haven't explored yet — master all 16 skill trees!",
            "items": lane_explore,
        },
    ]

    if not gamification_enabled:
        lanes = [ln for ln in lanes if ln["id"] != "xp_quests"]

    # Build interleaved Mega-Stream of ALL unique recommended models (typically 180–280+ models per page!)
    all_items_interleaved: list[dict[str, Any]] = []
    max_lane_len = max((len(ln["items"]) for ln in lanes), default=0)
    for idx in range(max_lane_len):
        for ln in lanes:
            if idx < len(ln["items"]):
                all_items_interleaved.append(ln["items"][idx])

    sort_clean = (sort or "smart").strip().lower()
    if sort_clean and sort_clean != "smart":
        taste_kws = []
        for th_obj in taste.get("top_themes", [])[:3]:
            t_def = THEME_BY_ID.get(th_obj["id"])
            if t_def:
                taste_kws.extend(t_def["keywords"][:8])
        all_items_interleaved = sort_models_28(all_items_interleaved, sort_clean, taste_keywords=taste_kws, seed=seed)

    offline_bundle = build_offline_curated_recommendations(
        spools=spools,
        prints=prints,
        orders=orders,
        motogodziny=motogodziny,
        preferred_themes_csv=preferred_themes_csv,
        dismissed_keys=dismissed,
        default_cost_kg=default_cost_kg,
        gamification_enabled=gamification_enabled,
        lang=lang,
    )

    return {
        "ok": True,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "page": page,
        "seed": seed,
        "sort": sort_clean,
        "finish_by_hhmm": finish_by_hhmm,
        "effective_max_minutes": eff_max_minutes,
        "has_more": len(all_items_interleaved) >= 24,
        "active_filters": {
            "purpose": purpose,
            "time_mode": effective_time_mode,
            "spool_id": spool_id,
            "only_3mf": only_3mf,
            "sort": sort_clean,
            "finish_by_hhmm": finish_by_hhmm,
            "match_ams_palette": match_ams_palette,
            "spool_killer_mode": spool_killer_mode,
        },
        "total_live_recommendations": len(all_items_interleaved),
        "total_blueprints_count": len(offline_bundle["smart_blueprints"]),
        "dismissed_count": len(dismissed),
        "taste_profile": {k: v for k, v in taste.items() if not k.startswith("_")},
        "gamification": rpg,
        "departments": offline_bundle["departments"],
        "categories_48": offline_bundle["categories_48"],
        "hero_picks": all_items_interleaved[:12],
        "all_items": all_items_interleaved,
        "lanes": lanes,
        "smart_blueprints": offline_bundle["smart_blueprints"],
        "purpose_options": [
            {"id": "all", "label": "✨ Wszystkie dopasowane (Maksymalna pula 200+)" if is_pl else "✨ All Personalized Picks (200+ Pool)"},
            *[{"id": k, "label": v[0]} for k, v in purpose_map.items()],
        ],
        "time_options": [
            {"id": "auto", "label": f"🕒 Auto ({time_label})"},
            {"id": "sprint_45m", "label": "⚡ Sprint < 45 min"},
            {"id": "evening_90m", "label": "☕ Wieczór (45–120 min)" if is_pl else "☕ Evening (45–120 min)"},
            {"id": "afternoon_2h", "label": "🌤️ Projekt (1–3 godz.)" if is_pl else "🌤️ Afternoon (1–3h)"},
            {"id": "night_marathon", "label": "🌙 Nocny Maraton (4h+)" if is_pl else "🌙 Night Marathon (4h+)"},
        ],
    }
