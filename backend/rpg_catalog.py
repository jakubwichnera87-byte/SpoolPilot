"""🏆 RPG Gamification MAX Catalog & Evaluator for BambuSpool v7.1.0 MAX.

Modular catalog powering:
- 50 Rank Levels across 10 Leagues (Żelazo -> Mityczny Tytan 3D, XP curve up to 125,000+ XP)
- 16 Skill Trees × 6 Tiers = 96 Mastery Nodes with 1-click `+XP` model matching
- 60 Operational Challenges across 5 Categories (Szybkie, Techniczne, Tematyczne, Kolekcjonerskie, Mistrzowskie)
- 16 Weekly Bosses (+400–750 XP)
- 12 Seasonal Badges
- Dynamic 🔥 "Łowca Końcówek (Zero-Waste Bounty)" quest for the lowest active spool < 120 g
- Full PL + EN localization support (zero Polish strings when UI language != 'pl')
- Master switch `gamification_enabled` ON/OFF support
"""

from __future__ import annotations

import json
import logging
import re

logger = logging.getLogger(__name__)
from datetime import datetime, timedelta, timezone
from typing import Any

# ==============================================================================
# 1. 10 LEAGUES & 50 RANK LEVELS (Lv.1 -> Lv.50, 0 -> 125,000 XP)
# ==============================================================================

RPG_LEAGUES: list[dict[str, Any]] = [
    {"id": "iron", "index": 1, "icon": "🪨", "color": "#94a3b8", "name_pl": "Liga I: Żelazo", "name_en": "League I: Iron", "min_lvl": 1, "max_lvl": 5},
    {"id": "bronze", "index": 2, "icon": "🥉", "color": "#d97706", "name_pl": "Liga II: Brąz", "name_en": "League II: Bronze", "min_lvl": 6, "max_lvl": 10},
    {"id": "silver", "index": 3, "icon": "🥈", "color": "#cbd5e1", "name_pl": "Liga III: Srebro", "name_en": "League III: Silver", "min_lvl": 11, "max_lvl": 15},
    {"id": "gold", "index": 4, "icon": "🥇", "color": "#facc15", "name_pl": "Liga IV: Złoto", "name_en": "League IV: Gold", "min_lvl": 16, "max_lvl": 20},
    {"id": "platinum", "index": 5, "icon": "💠", "color": "#38bdf8", "name_pl": "Liga V: Platyna", "name_en": "League V: Platinum", "min_lvl": 21, "max_lvl": 25},
    {"id": "emerald", "index": 6, "icon": "💚", "color": "#10b981", "name_pl": "Liga VI: Szmaragd", "name_en": "League VI: Emerald", "min_lvl": 26, "max_lvl": 30},
    {"id": "diamond", "index": 7, "icon": "💎", "color": "#818cf8", "name_pl": "Liga VII: Diament", "name_en": "League VII: Diamond", "min_lvl": 31, "max_lvl": 35},
    {"id": "master", "index": 8, "icon": "👑", "color": "#c084fc", "name_pl": "Liga VIII: Mistrz", "name_en": "League VIII: Master", "min_lvl": 36, "max_lvl": 40},
    {"id": "grandmaster", "index": 9, "icon": "🔥", "color": "#f43f5e", "name_pl": "Liga IX: Arcymistrz", "name_en": "League IX: Grandmaster", "min_lvl": 41, "max_lvl": 45},
    {"id": "mythic_titan", "index": 10, "icon": "🌌", "color": "#fbbf24", "name_pl": "Liga X: Mityczny Tytan 3D", "name_en": "League X: Mythic 3D Titan", "min_lvl": 46, "max_lvl": 50},
]

# (level, xp_required, league_id, icon, title_pl, title_en, perk_pl, perk_en)
RPG_RANKS_50: list[tuple[int, int, str, str, str, str, str, str]] = [
    # Liga I: Żelazo (Lv.1-5)
    (1, 0, "iron", "🌱", "Adept Pierwszej Warstwy I", "First Layer Novice I", "Start przygody z drukiem 3D", "3D printing journey begins"),
    (2, 80, "iron", "🪨", "Adept Pierwszej Warstwy II", "First Layer Novice II", "Stabilna adhezja stołu PEI", "Stable PEI bed adhesion"),
    (3, 190, "iron", "🧱", "Zwiadowca Dyszy 0.4 mm", "0.4mm Nozzle Scout", "Czyste obrysy bez nitek", "Clean perimeters without stringing"),
    (4, 330, "iron", "🔩", "Praktykant Stołu Grzewczego", "Heatbed Apprentice", "Kontrola temperatur PLA", "PLA temperature mastery"),
    (5, 500, "iron", "🛠️", "Czeladnik Żelaznej Ramy", "Iron Frame Journeyman", "Awans na szczyt Ligi Żelaza", "Peak of Iron League"),
    # Liga II: Brąz (Lv.6-10)
    (6, 700, "bronze", "🥉", "Operator Filamentu I", "Filament Operator I", "Szybkie ładowanie szpul", "Fast spool loading"),
    (7, 940, "bronze", "🧵", "Łowca Szybkich Sprintów", "Quick Sprint Hunter", "Optymalizacja wydruków <45m", "Sub-45m print optimization"),
    (8, 1220, "bronze", "📐", "Kalibrator Mostów 3D", "3D Bridge Calibrator", "Pewne mosty i nawisy 45°", "Clean bridges & 45° overhangs"),
    (9, 1550, "bronze", "🧰", "Monter Warsztatowy", "Workshop Assembler", "Praktyczne uchwyty i klipsy", "Functional clips & holders"),
    (10, 1920, "bronze", "🛡️", "Strażnik Brązowej Dyszy", "Bronze Nozzle Warden", "Mistrzostwo Ligi Brązu", "Mastery of Bronze League"),
    # Liga III: Srebro (Lv.11-15)
    (11, 2350, "silver", "🥈", "Technik Slicera I", "Slicer Technician I", "Dobór wypełnień Gyroid & Grid", "Gyroid & Grid infill tuning"),
    (12, 2840, "silver", "⚙️", "Mechanik Print-in-Place", "Print-in-Place Mechanic", "Ruchome zawiasy prosto ze stołu", "Articulated hinges off the plate"),
    (13, 3400, "silver", "🎨", "Operator Wielokoloru AMS", "AMS Multicolor Operator", "Płynne zmiany kolorów w AMS", "Smooth AMS color swaps"),
    (14, 4030, "silver", "📦", "Architekt Szuflad Gridfinity", "Gridfinity Drawer Architect", "Modułowy porządek w warsztacie", "Modular workshop organization"),
    (15, 4750, "silver", "⚡", "Srebrny Konstruktor FDM", "Silver FDM Constructor", "Mistrzostwo Ligi Srebra", "Mastery of Silver League"),
    # Liga IV: Złoto (Lv.16-20)
    (16, 5550, "gold", "🥇", "Złoty Inżynier Stołu I", "Gold Plate Engineer I", "Pełne wykorzystanie pola roboczego", "Full build volume utilization"),
    (17, 6450, "gold", "🧪", "Specjalista Polimerów PETG", "PETG Polymer Specialist", "Wytrzymałe części użytkowe", "Durable functional PETG parts"),
    (18, 7450, "gold", "🚗", "Tuner Garażowy & Moto", "Garage & Auto Tuner", "Części odporne na wibracje", "Vibration-resistant auto parts"),
    (19, 8550, "gold", "✈️", "Mistrz Makiet & Kit Cards", "Scale & Kit Card Master", "Precyzyjne spasowanie 0.15 mm", "0.15mm snap-fit precision"),
    (20, 9800, "gold", "🌟", "Złoty Dowódca Bambu Lab", "Gold Bambu Commander", "Mistrzostwo Ligi Złota", "Mastery of Gold League"),
    # Liga V: Platyna (Lv.21-25)
    (21, 11200, "platinum", "💠", "Platynowy Technolog I", "Platinum Technologist I", "Zaawansowane profile przepływu", "Advanced flow rate profiles"),
    (22, 12750, "platinum", "🔥", "Strażnik Suchego Filamentu", "Dry Filament Guardian", "Zero wilgoci w PETG i TPU", "Zero moisture in PETG & TPU"),
    (23, 14450, "platinum", "🐉", "Animator Przegubów 3D", "3D Articulation Animator", "Złożone modele wieloczęściowe", "Complex articulated builds"),
    (24, 16300, "platinum", "🔌", "Projektant Obudów IoT", "IoT Enclosure Designer", "Idealne porty pod ESP32 i RPi", "Precision ESP32 & RPi enclosures"),
    (25, 18350, "platinum", "🔷", "Platynowy Architekt Druku", "Platinum Print Architect", "Mistrzostwo Ligi Platyny", "Mastery of Platinum League"),
    # Liga VI: Szmaragd (Lv.26-30)
    (26, 20600, "emerald", "💚", "Szmaragdowy Innowator I", "Emerald Innovator I", "Seryjne łączenie detali na stole", "Multi-part plate batching"),
    (27, 23050, "emerald", "♻️", "Ekspert Zero-Waste", "Zero-Waste Expert", "Wykorzystanie każdej końcówki szpuli", "Every last gram utilized"),
    (28, 25750, "emerald", "🌙", "Komendant Nocnych Zmian", "Night Shift Commander", "Bezpieczne maratony pod AI Guard", "Safe overnight AI Guard runs"),
    (29, 28700, "emerald", "💰", "Strateg Zyskownego ROI", "Profitable ROI Strategist", "Dodatni bilans finansowy warsztatu", "Positive workshop ROI balance"),
    (30, 31900, "emerald", "🟢", "Szmaragdowy Baron 3MF", "Emerald 3MF Baron", "Mistrzostwo Ligi Szmaragdu", "Mastery of Emerald League"),
    # Liga VII: Diament (Lv.31-35)
    (31, 35400, "diamond", "💎", "Diamentowy Wirtuoz I", "Diamond Virtuoso I", "Tolerancje 0.1 mm za pierwszym razem", "First-try 0.1mm tolerances"),
    (32, 39200, "diamond", "🧬", "Alchemik Kompozytów CF/TPU", "CF/TPU Composite Alchemist", "Elastyczne i zbrojone polimery", "Flexible & carbon-reinforced mastery"),
    (33, 43300, "diamond", "🏛️", "Kustosz Sześciu Baz 3D", "Six-Engine 3D Curator", "Bogata biblioteka globalnych modeli", "Global 6-engine model curator"),
    (34, 47700, "diamond", "🛰️", "Inżynier Mechanizmów Podatnych", "Compliant Mechanism Engineer", "Sprężyste mechanizmy bez śrub", "Hardware-free compliant mechanisms"),
    (35, 52500, "diamond", "💠", "Diamentowy Lord Kinematyki", "Diamond Kinematics Lord", "Mistrzostwo Ligi Diamentu", "Mastery of Diamond League"),
    # Liga VIII: Mistrz (Lv.36-40)
    (36, 57700, "master", "👑", "Mistrz Fabrykacji I", "Master Fabricator I", "Niezawodność przemysłowa w domu", "Industrial reliability at home"),
    (37, 63300, "master", "⚙️", "Mistrz Przekładni Planetarnych", "Planetary Gear Master", "Wielostopniowe napędy 3D", "Multi-stage 3D gear trains"),
    (38, 69300, "master", "🌈", "Mistrz Palety Wielokolorowej", "Multicolor Palette Master", "Perfekcyjny dobór barw AMS", "Flawless AMS palette matching"),
    (39, 75800, "master", "🏭", "Dyrektor Mikro-Fabryki 3D", "3D Micro-Factory Director", "Ciągłość kolejek i zapasów", "Seamless queue & inventory flow"),
    (40, 82800, "master", "⚜️", "Najwyższy Mistrz Slicingu", "Supreme Slicing Master", "Mistrzostwo Ligi Mistrzów", "Mastery of Master League"),
    # Liga IX: Arcymistrz (Lv.41-45)
    (41, 90300, "grandmaster", "🔥", "Arcymistrz Druku 3D I", "3D Print Grandmaster I", "Setki godzin bezawaryjnej pracy", "Hundreds of flawless print hours"),
    (42, 98200, "grandmaster", "🚀", "Arcymistrz Konstrukcji Lotniczych", "Aerospace Model Grandmaster", "Ultralight i cienkościenne profile", "Ultralight thin-wall profiles"),
    (43, 106500, "grandmaster", "🧠", "Arcymistrz Automatyzacji AI", "AI Automation Grandmaster", "Pełna synergia PC + Cloud + Mobile", "Full PC + Cloud + Mobile synergy"),
    (44, 115200, "grandmaster", "🏆", "Arcymistrz Inżynierii Zwrotnej", "Reverse Engineering Grandmaster", "Części zamienne nie do odróżnienia", "OEM-grade replacement parts"),
    (45, 120000, "grandmaster", "🌋", "Legendarny Arcymistrz FDM", "Legendary FDM Grandmaster", "Mistrzostwo Ligi Arcymistrzów", "Mastery of Grandmaster League"),
    # Liga X: Mityczny Tytan 3D (Lv.46-50)
    (46, 125000, "mythic_titan", "🌌", "Mityczny Tytan Polimerów I", "Mythic Polymer Titan I", "Wejście do elitarnej Ligi X", "Entered elite League X"),
    (47, 132000, "mythic_titan", "⚡", "Mityczny Tytan Prędkości CoreXY", "Mythic High-Speed Titan", "Maksymalne przyspieszenia bez echa", "Max acceleration with zero ringing"),
    (48, 140000, "mythic_titan", "🪐", "Mityczny Architekt Światów 3D", "Mythic 3D World Architect", "Monumentalne projekty wielopłytowe", "Monumental multi-plate creations"),
    (49, 150000, "mythic_titan", "☀️", "Nieśmiertelny Imperator AMS", "Immortal AMS Emperor", "Absolutna dominacja warsztatowa", "Absolute workshop mastery"),
    (50, 162000, "mythic_titan", "👑", "Mityczny Tytan 3D — Poziom MAX", "Mythic 3D Titan — MAX Level", "Szczyt ewolucji twórcy 3D (Lv.50)", "Apex of 3D Maker Evolution (Lv.50)"),
]

LEAGUE_BY_ID: dict[str, dict[str, Any]] = {lg["id"]: lg for lg in RPG_LEAGUES}

# ==============================================================================
# 2. 16 SKILL TREES × 6 TIERS = 96 MASTERY NODES
# ==============================================================================

_TIER_XP = (80, 130, 190, 260, 360, 500)

SKILL_TREES_SPEC: list[dict[str, Any]] = [
    {
        "id": "tree_mechanics",
        "icon": "⚙️",
        "title_pl": "Mechanika & Przekładnie",
        "title_en": "Mechanics & Gears",
        "sub_pl": "Przekładnie planetarne, zawiasy, grzechotki i imadła 3D",
        "sub_en": "Planetary gears, hinges, ratchets & 3D vises",
        "metric": "mech_prints",
        "nodes": [
            (1, 1, "Pierwszy Zawias Ruchomy", "First Living Hinge", "print in place hinge box"),
            (2, 3, "Mechanik Przekładni", "Gear Train Mechanic", "planetary gear print in place"),
            (3, 6, "Konstruktor Grzechotek", "Ratchet Constructor", "reversible ratchet wrench 3d"),
            (4, 10, "Inżynier Imadeł i Zacisków", "Vise & Clamp Engineer", "fractal vise clamp print in place"),
            (5, 16, "Mistrz Mechanizmów Podatnych", "Compliant Mechanism Master", "compliant mechanism pliers bistable"),
            (6, 25, "Arcymistrz Kinematyki 3D", "3D Kinematics Grandmaster", "mechanical clock tourbillon gear"),
        ],
    },
    {
        "id": "tree_ams_creator",
        "icon": "🎨",
        "title_pl": "Kreator AMS & Wielokolor",
        "title_en": "AMS & Multicolor Creator",
        "sub_pl": "Wielokolorowe wydruki, podkładki, szyldy i malowanie warstwami",
        "sub_en": "Multicolor prints, coasters, signs & HueForge layer art",
        "metric": "multicolor_prints",
        "nodes": [
            (1, 1, "Debiut Dwukolorowy", "Two-Color Debut", "two color sign tag ams"),
            (2, 3, "Kierownik Czterech Slotów", "Four-Slot Conductor", "multicolor ams coaster"),
            (3, 6, "Malarz Warstw HueForge", "HueForge Layer Painter", "hueforge filament painting art"),
            (4, 10, "Twórca Szyldów i Logotypów", "Lightbox & Sign Maker", "led lightbox sign multicolor"),
            (5, 16, "Optymalizator Wieży Czyszczącej", "Flush-to-Object Optimizer", "multicolor mini figure ams"),
            (6, 25, "Wirtuoz Palety AMS", "AMS Palette Virtuoso", "multicolor stained glass art ams"),
        ],
    },
    {
        "id": "tree_workshop_grid",
        "icon": "🧰",
        "title_pl": "Warsztat & Gridfinity",
        "title_en": "Workshop & Gridfinity",
        "sub_pl": "Moduły Gridfinity, tablice Skadis, walizki i uchwyty narzędzi",
        "sub_en": "Gridfinity bins, Skadis pegboards, rugged boxes & tool mounts",
        "metric": "grid_prints",
        "nodes": [
            (1, 2, "Pierwsza Siatka Bazowa", "First Baseplate", "gridfinity baseplate 4x4"),
            (2, 5, "Pogromca Bałaganu w Szufladzie", "Drawer Clutter Tamer", "gridfinity bin organizer"),
            (3, 10, "Architekt Tablicy Skadis", "Skadis Pegboard Architect", "ikea skadis hook holder"),
            (4, 16, "Budowniczy Pancernych Skrzynek", "Rugged Box Builder", "parametric rugged box latch"),
            (5, 24, "Systemowy Magazyn Śrub i Bitów", "Hardware & Bit Vault", "screwdriver bit holder organizer"),
            (6, 35, "Perfekcyjny Warsztat 5S", " Ultimate 5S Workshop", "gridfinity modular tool station"),
        ],
    },
    {
        "id": "tree_production_roi",
        "icon": "💼",
        "title_pl": "Produkcja & ROI",
        "title_en": "Production & ROI",
        "sub_pl": "Zlecenia komercyjne, seryjna produkcja i zwrot kosztu drukarki",
        "sub_en": "Client orders, batch manufacturing & printer payback ROI",
        "metric": "roi_score",
        "nodes": [
            (1, 1, "Pierwsza Wycena Zlecenia", "First Quoted Order", "modern spiral planter gift"),
            (2, 3, "Trzy Zyskowne Projekty", "Three Profitable Jobs", "geometric desk lamp shade"),
            (3, 6, "Mała Seria Produkcyjna", "Small Batch Producer", "custom keychain tag business"),
            (4, 10, "Stały Przychód Warsztatu", "Steady Workshop Revenue", "wedding cake topper trophy"),
            (5, 16, "Zwrot 50% Kosztu Maszyny", "50% Printer Payback", "voron style organizer stand"),
            (6, 25, "Samofinansująca Mikro-Fabryka", "Self-Funding Micro-Factory", "luxury vase lamp design"),
        ],
    },
    {
        "id": "tree_automotive",
        "icon": "🚗",
        "title_pl": "Motoryzacja & Garaż",
        "title_en": "Automotive & Garage",
        "sub_pl": "Spinki tapicerki, uchwyty do aut, adaptery cupholderów i garaż",
        "sub_en": "Trim clips, car phone mounts, cupholder adapters & garage tools",
        "metric": "auto_prints",
        "nodes": [
            (1, 1, "Pierwszy Detal w Kabinie", "First Cabin Accessory", "car vent phone holder clip"),
            (2, 3, "Ratownik Spinek Tapicerki", "Trim Clip Rescuer", "bmw car trim clip fastener"),
            (3, 6, "Tuner Uchwytów na Kubek", "Cupholder Adapter Tuner", "car cup holder insert organizer"),
            (4, 10, "Inżynier Komory Silnika", "Engine Bay Funnel Maker", "oil funnel cap adapter garage"),
            (5, 15, "Renowator Klasyków & Youngtimerów", "Classic Car Restorer", "bmw e46 interior console tray"),
            (6, 22, "Szef Działu Motorsport 3D", "3D Motorsport Chief", "sim racing wheel mount car part"),
        ],
    },
    {
        "id": "tree_kit_aviation",
        "icon": "✈️",
        "title_pl": "Kit Cards & Lotnictwo",
        "title_en": "Kit Cards & Aviation",
        "sub_pl": "Karty modelarskie, odrzutowce, rakiety kosmiczne i makiety",
        "sub_en": "Snap-out kit cards, fighter jets, space rockets & scale models",
        "metric": "kit_prints",
        "nodes": [
            (1, 1, "Pierwsza Karta Wycinanka", "First Snap-Out Kit Card", "kit card airplane glider"),
            (2, 3, "Pilot Eskadry Biurkowej", "Desk Squadron Pilot", "fighter jet kit card model"),
            (3, 6, "Kolekcjoner Retro Sprzętu", "Retro Tech Collector", "retro pc miniature model kit"),
            (4, 10, "Inżynier Kosmiczny NASA", "Space Launch Engineer", "saturn v starship rocket model"),
            (5, 15, "Kustosz Hangaru 1:100", "1:100 Hangar Curator", "boeing airliner scale model stand"),
            (6, 22, "Admirał Floty Modelarskiej", "Scale Fleet Admiral", "detailed sci fi spaceship kit card"),
        ],
    },
    {
        "id": "tree_polymers",
        "icon": "🧪",
        "title_pl": "Alchemik Polimerów",
        "title_en": "Polymer Alchemist",
        "sub_pl": "Opanowanie PLA, PETG, TPU, Silk/Matte, ABS/ASA oraz CF",
        "sub_en": "Mastery across PLA, PETG, TPU, Silk/Matte, ABS/ASA & CF",
        "metric": "polymer_points",
        "nodes": [
            (1, 2, "Dwie Rodziny Polimerów", "Two Polymer Families", "calibration cube filament sample"),
            (2, 5, "Pogromca Wytrzymałego PETG", "Tough PETG Tamer", "heavy duty wall hook petg"),
            (3, 9, "Elastyczny Magik TPU 95A", "Flexible TPU 95A Mage", "tpu anti vibration damper feet"),
            (4, 14, "Esteta PLA Silk & Matte", "Silk & Matte Esthete", "silk pla dual color dragon vase"),
            (5, 20, "Inżynier Kompozytów Technicznych", "Technical Composite Pro", "heat resistant asa enclosure bracket"),
            (6, 28, "Wielki Alchemik Filamentów", "Grand Filament Alchemist", "filament swatch display book"),
        ],
    },
    {
        "id": "tree_service_dry",
        "icon": "🛡️",
        "title_pl": "Serwis, Niezawodność & Suszenie",
        "title_en": "Maintenance, Reliability & Drying",
        "sub_pl": "Modyfikacje drukarki, osuszacze silikagelu, motogodziny i czysta dysza",
        "sub_en": "Printer upgrades, desiccant pods, print hours & nozzle care",
        "metric": "service_points",
        "nodes": [
            (1, 2, "Pierwszy Tuning Bambu Lab", "First Bambu Upgrade", "bambu a1 mini poop deflector"),
            (2, 5, "Strażnik Silikagelu", "Silica Gel Guardian", "spool core desiccant container"),
            (3, 10, "50 Motogodzin Bez Awarii", "50h Flawless Uptime", "ptfe tube guide clip bambu"),
            (4, 18, "Konserwator Prowadnic i Osi", "Rail & Leadscrew Caretaker", "bambu z axis lube tool scraper"),
            (5, 28, "200 Godzin Przemysłowej Pracy", "200h Industrial Duty", "nozzle wiper tray bambu ams"),
            (6, 40, "Niezniszczalna Maszyna 99%", "99% Uptime Ironclad", "ams lite enclosure drybox mod"),
        ],
    },
    {
        "id": "tree_zero_waste",
        "icon": "⚡",
        "title_pl": "Sprinter Zero-Waste",
        "title_en": "Zero-Waste Sprinter",
        "sub_pl": "Błyskawiczne wydruki <35 min i ratowanie końcówek szpul <100 g",
        "sub_en": "Lightning prints <35 min & rescuing <100g spool remnants",
        "metric": "sprint_prints",
        "nodes": [
            (1, 2, "Szybki Strzał (<35 min)", "Quick Shot (<35 min)", "filament clip 2g quick print"),
            (2, 5, "Pogromca Resztek 20 g", "20g Remnant Slayer", "shopping cart token keychain"),
            (3, 10, "Dziesięć Ekspresowych Gadżetów", "Ten Express Gadgets", "cable comb clip organizer mini"),
            (4, 18, "Mistrz Ostatnich Metrów", "Last-Meter Master", "bag clip cord wrapper quick"),
            (5, 28, "Zero Zmarnowanego Grama", "Zero Wasted Grams", "micro sd card holder mini box"),
            (6, 40, "Legenda Ekologii Warsztatowej", "Zero-Waste Legend", "last meter filament project pack"),
        ],
    },
    {
        "id": "tree_night_marathon",
        "icon": "🌙",
        "title_pl": "Nocny Maratończyk",
        "title_en": "Night Marathoner",
        "sub_pl": "Wielogodzinne projekty >4h pod opieką AI Spaghetti Guard",
        "sub_en": "Long >4h prints guarded by AI Spaghetti Guard",
        "metric": "marathon_prints",
        "nodes": [
            (1, 1, "Pierwsza Nocna Warta (>4h)", "First Night Watch (>4h)", "large desk organizer stand"),
            (2, 3, "Trzy Spokojne Poranki", "Three Calm Mornings", "modular drawer tower storage"),
            (3, 6, "Sześć Ciężkich Wydruków", "Six Heavyweight Prints", "helmet headphone stand full size"),
            (4, 10, "Dziesięć Maratonów Non-Stop", "Ten Non-Stop Marathons", "castle dice tower terrain"),
            (5, 15, "Pogromca 12-Godzinnych Płyt", "12-Hour Plate Conqueror", "multi compartment tool chest"),
            (6, 22, "Władca Nocnej Taryfy G12", "Night Tariff Sovereign", "architectural lamp sculpture large"),
        ],
    },
    {
        "id": "tree_gaming_pc",
        "icon": "🎮",
        "title_pl": "Gaming & Stanowisko PC",
        "title_en": "Gaming & PC Setup",
        "sub_pl": "Stojaki na pady i słuchawki, kable, klawiatury i akcesoria konsolowe",
        "sub_en": "Controller & headphone stands, cable management, keycaps & consoles",
        "metric": "gaming_prints",
        "nodes": [
            (1, 1, "Porządek pod Monitorem", "Clean Under-Monitor", "under desk cable tray clip"),
            (2, 3, "Stojak na Słuchawki i Pada", "Headset & Gamepad Stand", "ps5 xbox controller headphone stand"),
            (3, 6, "Tuner Klawiatury Mechanicznej", "Mechanical Keyboard Tuner", "artisan keycap puller switch lubing"),
            (4, 10, "Architekt Battlestation RGB", "RGB Battlestation Architect", "stream deck laptop vertical stand"),
            (5, 15, "Kolekcjoner Akcesoriów Handheld", "Handheld Console Pro", "steam deck switch grip dock stand"),
            (6, 22, "E-Sportowy Inżynier Sprzętu", "Esports Gear Engineer", "ultralight mouse mod webcam mount"),
        ],
    },
    {
        "id": "tree_home_smart",
        "icon": "🏠",
        "title_pl": "Dom, Kuchnia & Smart-Home",
        "title_en": "Home, Kitchen & Smart-Home",
        "sub_pl": "Uchwyty domowe, doniczki samonawadniające, łazienka i kuchnia",
        "sub_en": "Clever household holders, self-watering planters, bath & kitchen",
        "metric": "home_prints",
        "nodes": [
            (1, 1, "Pierwszy Pomocnik Domowy", "First Home Helper", "toothpaste squeezer clip holder"),
            (2, 3, "Sprytna Kuchnia i Spiżarnia", "Clever Kitchen & Pantry", "bag clip pour spout dispenser"),
            (3, 6, "Ogrodnik Samonawadniający", "Self-Watering Gardener", "self watering planter pot modern"),
            (4, 10, "Mistrz Łazienki bez Wiercenia", "No-Drill Bath Organizer", "soap dish towel hook holder"),
            (5, 16, "Projektant Oświetlenia Wnętrz", "Interior Lighting Maker", "nordic pendant desk lamp shade"),
            (6, 24, "Architekt Funkcjonalnego Domu", "Functional Home Architect", "modular wall shelf honeycomb"),
        ],
    },
    {
        "id": "tree_flexi_dummy",
        "icon": "🐉",
        "title_pl": "Flexi, Figurki & DUMMY 13",
        "title_en": "Flexi, Figures & DUMMY 13",
        "sub_pl": "Smoki przegubowe, figurki akcji DUMMY 13, fidgety EDC i puzzle",
        "sub_en": "Articulated dragons, DUMMY 13 action figures, EDC fidgets & puzzles",
        "metric": "flexi_prints",
        "nodes": [
            (1, 1, "Pierwszy Fidget Kieszonkowy", "First Pocket Fidget", "infinity cube fidget slider edc"),
            (2, 3, "Pogromca Przegubowych Smoków", "Articulated Dragon Tamer", "articulated crystal dragon flexi"),
            (3, 6, "Zbrojmistrz DUMMY 13", "DUMMY 13 Armorer", "dummy 13 action figure armor"),
            (4, 10, "Twórca Zwierząt Ruchomych", "Flexi Creature Creator", "articulated octopus gecko axolotl"),
            (5, 16, "Mistrz Skrzynek Labiryntowych", "Puzzle Box Master", "labyrinth puzzle gift box secret"),
            (6, 24, "Legendarny Rzeźbiarz Ruchu", "Legendary Motion Sculptor", "poseable mecha robot figure 3d"),
        ],
    },
    {
        "id": "tree_electronics_iot",
        "icon": "🔌",
        "title_pl": "Elektronika, RPi & ESP32",
        "title_en": "Electronics, RPi & ESP32",
        "sub_pl": "Obudowy Raspberry Pi, czujniki ESP32/Zigbee, lutowanie i baterie",
        "sub_en": "Raspberry Pi cases, ESP32/Zigbee enclosures, soldering & batteries",
        "metric": "elec_prints",
        "nodes": [
            (1, 1, "Magazynier Ogniw AA/AAA/18650", "Battery Vault Keeper", "aa aaa 18650 battery dispenser"),
            (2, 3, "Obudowa Czujnika ESP32", "ESP32 Sensor Case", "esp32 wled case enclosure mount"),
            (3, 6, "Pomocnik Stacji Lutowniczej", "Soldering Station Helper", "soldering helping hands Wire holder"),
            (4, 10, "Inżynier Serwerowni RPi & Rack", "RPi & Mini-Rack Engineer", "raspberry pi 5 case fan mount"),
            (5, 15, "Integrator Home Assistant", "Home Assistant Integrator", "zigbee mmwave sensor wall mount"),
            (6, 22, "Mistrz Elektroniki Warsztatowej", "Lab Electronics Master", "multimeter bench power supply stand"),
        ],
    },
    {
        "id": "tree_outdoor_photo",
        "icon": "🏕️",
        "title_pl": "Outdoor, Rower & Foto",
        "title_en": "Outdoor, Cycling & Photo",
        "sub_pl": "Uchwyty rowerowe, GoPro/statywy, kemping, EDC i ogród",
        "sub_en": "Bike mounts, GoPro/tripod rigs, camping gear, EDC & garden",
        "metric": "outdoor_prints",
        "nodes": [
            (1, 1, "Gwizdek i Karabinek EDC", "Survival Whistle & Carabiner", "loud survival whistle carabiner"),
            (2, 3, "Serwisant Rowerowy 3D", "3D Bike Mechanic", "bicycle airtag bottle cage mount"),
            (3, 6, "Asystent Fotografa i GoPro", "Photo & GoPro Rig Maker", "gopro tripod phone mount adapter"),
            (4, 10, "Traper Kempingowy", "Camping Trailblazer", "tent guyline tensioner lantern hook"),
            (5, 15, "Pilot Dronów i FPV", "Drone & FPV Pilot", "fpv drone stand goggle holder"),
            (6, 22, "Odkrywca Ekspedycyjny 3D", "3D Expedition Explorer", "waterproof edc capsule rugged case"),
        ],
    },
    {
        "id": "tree_collector_6db",
        "icon": "🏛️",
        "title_pl": "Kolekcjoner & Odkrywca 6-Baz",
        "title_en": "6-Engine Collector & Explorer",
        "sub_pl": "Zakładki, lokalna biblioteka STL/3MF, skany muzealne i kolekcje",
        "sub_en": "Bookmarks, local STL/3MF library, museum scans & collections",
        "metric": "collector_points",
        "nodes": [
            (1, 3, "Pierwsze Zakładki w Kolekcji", "First Saved Bookmarks", "benchy display stand rack"),
            (2, 8, "Kustosz Lokalnej Biblioteki", "Local Library Curator", "museum artifact sculpture scan"),
            (3, 15, "Poszukiwacz Perełek Open-Source", "Open-Source Gem Hunter", "openscad parametric organizer"),
            (4, 25, "Archiwista 25 Modeli 3D", "25-Model 3D Archivist", "nasa apollo moon topography"),
            (5, 40, "Wielka Kolekcja 40 Projektów", "40-Project Grand Vault", "classical bust statue low poly"),
            (6, 60, "Wielki Bibliotekarz Sześciu Baz", "Grand Librarian of Six Databases", "display pedestal showcase stand"),
        ],
    },
]

# ==============================================================================
# 3. 60 OPERATIONAL CHALLENGES ACROSS 5 CATEGORIES (12 × 5 = 60)
# ==============================================================================

CHALLENGE_CATEGORIES: list[dict[str, str]] = [
    {"id": "all", "icon": "✨", "label_pl": "Wszystkie (60)", "label_en": "All (60)"},
    {"id": "quick", "icon": "⚡", "label_pl": "Szybkie (12)", "label_en": "Quick (12)"},
    {"id": "technical", "icon": "⚙️", "label_pl": "Techniczne (12)", "label_en": "Technical (12)"},
    {"id": "thematic", "icon": "🎨", "label_pl": "Tematyczne (12)", "label_en": "Thematic (12)"},
    {"id": "collector", "icon": "🏛️", "label_pl": "Kolekcjonerskie (12)", "label_en": "Collector (12)"},
    {"id": "master", "icon": "👑", "label_pl": "Mistrzowskie (12)", "label_en": "Master (12)"},
]

# Tuple format: (id, category, icon, title_pl, title_en, desc_pl, desc_en, xp, metric, target, query)
CHALLENGES_60_SPEC: list[tuple[str, str, str, str, str, str, str, int, str, int, str]] = [
    # --- QUICK (12) ---
    ("ch_q01", "quick", "⚡", "Pierwsza Iskra (<35m)", "First Spark (<35m)", "Ukończ 1 błyskawiczny wydruk poniżej 35 minut.", "Complete 1 lightning print under 35 minutes.", 70, "sprint_prints", 1, "quick print clip 15 min"),
    ("ch_q02", "quick", "🏃", "Piątka Ekspresowa", "Express Five", "Wydrukuj 5 szybkich drobiazgów poniżej 35 minut.", "Print 5 quick gadgets under 35 minutes.", 120, "sprint_prints", 5, "quick print cable clip gadget"),
    ("ch_q03", "quick", "🚀", "Piętnastka Sprintera", "Sprinter Fifteen", "Ukończ 15 krótkich wydruków ekspresowych.", "Complete 15 express sprint prints.", 210, "sprint_prints", 15, "fast print everyday carry mini"),
    ("ch_q04", "quick", "🪶", "Waga Piórkowa (<15g)", "Featherweight (<15g)", "Ukończ 5 ultralekkich modeli zużywających mniej niż 15 g.", "Finish 5 ultralight models using under 15g.", 110, "ultralight_prints", 5, "filament clip token <10g"),
    ("ch_q05", "quick", "🪙", "Pogromca Monet i Żetonów", "Token & Keychain Maker", "Ukończ 12 lekkich gadżetów poniżej 15 g.", "Complete 12 lightweight <15g gadgets.", 180, "ultralight_prints", 12, "shopping cart coin keychain"),
    ("ch_q06", "quick", "🔥", "Dwa Dni w Ruchu", "2-Day Print Streak", "Utrzymaj serię drukowania przez 2 dni z rzędu.", "Maintain a 2-day consecutive printing streak.", 90, "streak_days", 2, "desk gadget quick print"),
    ("ch_q07", "quick", "📅", "Aktywny Tydzień (3 Wydruki)", "Active Week (3 Prints)", "Ukończ co najmniej 3 wydruki w ostatnich 7 dniach.", "Complete at least 3 prints in the last 7 days.", 110, "prints_7d", 3, "useful home clip holder"),
    ("ch_q08", "quick", "⚡", "Siedem w Tydzień", "Seven in a Week", "Ukończ 7 wydruków w ciągu ostatnich 7 dni.", "Complete 7 prints within the last 7 days.", 190, "prints_7d", 7, "gridfinity small bin clip"),
    ("ch_q09", "quick", "📎", "Pogromca Kabli", "Cable Tamer", "Wydrukuj 3 organizery lub klipsy do kabli.", "Print 3 cable clips or cord organizers.", 100, "cable_prints", 3, "cable organizer clip holder"),
    ("ch_q10", "quick", "🧴", "Zero Zmarnowanej Pasty", "Tube Squeezer Sprint", "Ukończ 10 praktycznych drobiazgów domowych lub warsztatowych.", "Complete 10 practical home or workshop helpers.", 140, "comp_cnt", 10, "toothpaste squeezer bag clip"),
    ("ch_q11", "quick", "🎯", "Rozgrzewka Stołu PEI", "PEI Bed Warmup", "Ukończ łącznie 3 udane wydruki.", "Complete 3 successful prints in total.", 80, "comp_cnt", 3, "pocket phone stand mini"),
    ("ch_q12", "quick", "♻️", "Ratownik Końcówki (<120g)", "Spool Remnant Rescuer", "Posiadaj i wykorzystuj końcówkę szpuli lub wykonaj 8 lekkich wydruków.", "Finish 8 ultralight zero-waste prints.", 150, "ultralight_prints", 8, "filament clip keychain mini"),

    # --- TECHNICAL (12) ---
    ("ch_t01", "technical", "🛡️", "Debiut w PETG", "PETG Debut", "Ukończ 3 wytrzymałe wydruki z materiału PETG.", "Complete 3 durable prints in PETG.", 120, "petg_prints", 3, "heavy duty bracket hook petg"),
    ("ch_t02", "technical", "🔩", "Dziesiątka Techniczna PETG", "Ten Tough PETG Parts", "Ukończ 10 wydruków z wytrzymałego filamentu PETG.", "Complete 10 prints using durable PETG filament.", 210, "petg_prints", 10, "functional clamp mount petg"),
    ("ch_t03", "technical", "⚙️", "Mechanik Bez Śrub", "Hardware-Free Mechanic", "Wydrukuj 3 modele z przekładnią, zawiasem lub zapadką.", "Print 3 models featuring gears, hinges, or ratchets.", 160, "mech_prints", 3, "planetary gear hinge print in place"),
    ("ch_t04", "technical", "🔧", " Fabryka Przekładni (8x)", "Gearbox Factory (8x)", "Ukończ 8 wydruków mechanicznych lub narzędziowych.", "Complete 8 mechanical or tool prints.", 250, "mech_prints", 8, "ratchet screwdriver fractal vise"),
    ("ch_t05", "technical", "🟢", "Tuner Własnej Drukarki (3x)", "Printer Modder (3x)", "Wydrukuj 3 ulepszenia do swojej drukarki Bambu Lab / AMS.", "Print 3 upgrades for your Bambu Lab printer or AMS.", 140, "a1_upgrades", 3, "bambu a1 mini upgrade poop"),
    ("ch_t06", "technical", "🛠️", "Pełny Pakiet Modyfikacji (8x)", "Full Printer Mod Suite (8x)", "Wydrukuj 8 modyfikacji sprzętowych drukarki lub AMS.", "Print 8 hardware upgrades for your printer or AMS.", 240, "a1_upgrades", 8, "bambu ams lite ptfe scraper"),
    ("ch_t07", "technical", "🔥", "Strażnik Suchej Nitki", "Dry Filament Keeper", "Zarejestruj suszenie min. 2 szpul filamentu.", "Log filament drying for at least 2 spools.", 150, "dried_spools_cnt", 2, "spool desiccant silica container"),
    ("ch_t08", "technical", "🌡️", "Mistrz Komory Suszenia (5x)", "Drying Chamber Pro (5x)", "Utrzymuj 5 wysuszonych szpul w historii magazynu.", "Maintain 5 dried spools in inventory history.", 230, "dried_spools_cnt", 5, "hygrometer mount drybox"),
    ("ch_t09", "technical", "🧪", "Trzy Rodziny Polimerów", "Three Polymer Families", "Posiadaj w magazynie co najmniej 3 różne materiały (np. PLA, PETG, TPU).", "Stock at least 3 distinct material families.", 170, "distinct_mats", 3, "tpu damper petg clip"),
    ("ch_t10", "technical", "🧬", "Cztery Polimery Inżynierskie", "Four Engineering Polymers", "Zgromadź w magazynie 4 różne rodziny filamentów.", "Stock 4 distinct filament material families.", 260, "distinct_mats", 4, "asa abs carbon fiber test"),
    ("ch_t11", "technical", "📏", "Mistrz Kalibracji 0.1 mm", "0.1mm Tolerance Tester", "Wydrukuj 2 testy tolerancji, mostów lub kalibracji.", "Print 2 tolerance, overhang, or calibration tests.", 130, "calib_prints", 2, "clearance tolerance test 0.1mm"),
    ("ch_t12", "technical", "🔌", "Konstruktor Elektroniki", "Electronics Enclosure Maker", "Wydrukuj 3 obudowy lub uchwyty pod elektronikę / baterie.", "Print 3 electronics cases or battery holders.", 180, "elec_prints", 3, "esp32 raspberry pi battery case"),

    # --- THEMATIC (12) ---
    ("ch_m01", "thematic", "🚗", "Garażowy Specjalista (3x)", "Garage Specialist (3x)", "Wydrukuj 3 części lub akcesoria samochodowe.", "Print 3 car accessories or automotive parts.", 190, "auto_prints", 3, "bmw car interior clip holder"),
    ("ch_m02", "thematic", "🏁", "Szef Parku Maszynowego (7x)", "Motorsport Pit Chief (7x)", "Wydrukuj 7 projektów motoryzacyjnych lub garażowych.", "Complete 7 automotive or garage projects.", 280, "auto_prints", 7, "car cupholder funnel mount"),
    ("ch_m03", "thematic", "✈️", "Eskadra Kit Cards (4x)", "Kit Card Squadron (4x)", "Wydrukuj 4 modele składane Kit Card lub makiety lotnicze.", "Print 4 snap-out Kit Cards or aviation models.", 190, "kit_prints", 4, "kit card airplane jet retro pc"),
    ("ch_m04", "thematic", "🛰️", "Muzeum Lotnictwa i Kosmosu (8x)", "Aerospace Hangar (8x)", "Zbuduj kolekcję 8 modeli Kit Card, samolotów lub rakiet.", "Build a collection of 8 Kit Cards, planes, or rockets.", 290, "kit_prints", 8, "nasa rocket airplane scale model"),
    ("ch_m05", "thematic", "🐉", "Pogromca Smoków & Flexi (5x)", "Flexi & Dragon Tamer (5x)", "Wydrukuj 5 modeli przegubowych, figurek DUMMY 13 lub fidgetów.", "Print 5 articulated models, DUMMY 13 figures, or fidgets.", 180, "flexi_prints", 5, "articulated dragon dummy 13 fidget"),
    ("ch_m06", "thematic", "🦖", "Armia Przegubowa (12x)", "Articulated Army (12x)", "Wydrukuj 12 ruchomych modeli Flexi / EDC.", "Print 12 articulated Flexi or EDC fidget models.", 280, "flexi_prints", 12, "flexi octopus slider infinity cube"),
    ("ch_m07", "thematic", "🧰", "Architekt Szuflad (6x)", "Drawer Architect (6x)", "Wydrukuj 6 modułów Gridfinity, pudełek lub organizerów.", "Print 6 Gridfinity bins, boxes, or organizers.", 170, "grid_prints", 6, "gridfinity bin desk organizer"),
    ("ch_m08", "thematic", "📦", "Imperium Porządku (15x)", "Order Empire (15x)", "Wydrukuj 15 organizerów warsztatowych i domowych.", "Print 15 workshop and home organizers.", 270, "grid_prints", 15, "rugged box skadis gridfinity"),
    ("ch_m09", "thematic", "🏺", "Artysta Trybu Wazy (3x)", "Spiral Vase Artist (3x)", "Wydrukuj 3 wazony, klosze lub doniczki.", "Print 3 spiral vases, lampshades, or planters.", 160, "vase_prints", 3, "spiral vase lamp modern planter"),
    ("ch_m10", "thematic", "🎮", "Architekt Stanowiska Gracza", "Gamer Desk Architect", "Wydrukuj 3 stojaki na słuchawki, pady lub akcesoria PC.", "Print 3 headphone stands, controller mounts, or PC gear.", 175, "gaming_prints", 3, "controller headphone stand desk"),
    ("ch_m11", "thematic", "🏠", "Domowy Racjonalizator (5x)", "Smart Home Improver (5x)", "Wydrukuj 5 praktycznych uchwytów do domu, kuchni lub łazienki.", "Print 5 clever holders for home, kitchen, or bath.", 175, "home_prints", 5, "kitchen holder planter soap dish"),
    ("ch_m12", "thematic", "🏕️", "Gotowy na Wyprawę Outdoor", "Outdoor Trail Maker", "Wydrukuj 3 akcesoria rowerowe, foto lub kempingowe.", "Print 3 cycling, camera, or camping accessories.", 180, "outdoor_prints", 3, "bike mount gopro carabiner"),

    # --- COLLECTOR (12) ---
    ("ch_c01", "collector", "🧵", "Magazyn Czterech Szpul", "Four-Spool Arsenal", "Posiadaj 4 aktywne szpule filamentu w magazynie.", "Maintain 4 active filament spools in inventory.", 110, "active_spools_cnt", 4, "filament swatch tag clip"),
    ("ch_c02", "collector", "🎨", "Paleta Ośmiu Barw", "Eight-Color Palette", "Rozbuduj magazyn do 8 aktywnych szpul filamentu.", "Expand your inventory to 8 active filament spools.", 190, "active_spools_cnt", 8, "filament rack storage bracket"),
    ("ch_c03", "collector", "🏭", "Hurtownia Dwunastu Szpul", "Twelve-Spool Warehouse", "Posiadaj 12 aktywnych szpul gotowych do pracy.", "Maintain 12 active spools ready for printing.", 280, "active_spools_cnt", 12, "spool wall rack holder"),
    ("ch_c04", "collector", "🌈", "Pełny AMS (4 Sloty)", "Full 4-Slot AMS", "Przypisz szpule jednocześnie do min. 4 slotów AMS.", "Assign spools to at least 4 AMS slots simultaneously.", 160, "mounted_spools_cnt", 4, "ams desiccant pod bambu"),
    ("ch_c05", "collector", "🔖", "Łowca Inspiracji (5 Zakładek)", "5 Saved Bookmarks", "Zapisz 5 ciekawych modeli z internetu do zakładek.", "Bookmark 5 interesting 3D models from the web.", 120, "bookmarks_cnt", 5, "cool desk gadget print in place"),
    ("ch_c06", "collector", "📚", "Kolekcjoner 20 Zakładek", "20-Model Wishlister", "Zapisz 20 modeli w swoich kolekcjach zakładek.", "Save 20 models in your bookmark collections.", 220, "bookmarks_cnt", 20, "top 3d print organizer gift"),
    ("ch_c07", "collector", "💾", "Lokalna Biblioteka 3D (5 Plików)", "5 Local 3D Files", "Zgromadź 5 plików STL/3MF w lokalnej Bibliotece 3D.", "Store 5 STL/3MF files in your local 3D Library.", 140, "library_cnt", 5, "gridfinity baseplate stl"),
    ("ch_c08", "collector", "🗄️", "Archiwum Inżyniera (20 Plików)", "20-File Local Archive", "Zgromadź 20 modeli w lokalnej Bibliotece 3D na PC.", "Build a 20-model local 3D Library on your PC.", 250, "library_cnt", 20, "parametric box organizer 3mf"),
    ("ch_c09", "collector", "🌈", "Debiut Wielokolorowy AMS (2x)", "Multicolor Explorer (2x)", "Ukończ 2 wydruki wielokolorowe korzystające z min. 2 slotów.", "Complete 2 multicolor prints using 2+ AMS slots.", 150, "multicolor_prints", 2, "multicolor keychain coaster ams"),
    ("ch_c10", "collector", "🎨", "Kolekcja Wielokolorowa (8x)", "Multicolor Gallery (8x)", "Ukończ 8 wydruków wielokolorowych z udziałem AMS.", "Complete 8 multicolor prints using AMS.", 260, "multicolor_prints", 8, "multicolor sign art figure"),
    ("ch_c11", "collector", "⚖️", "Pierwszy Kilogram Polimeru", "First Kilogram Extruded", "Przetop łącznie 1 kg filamentu na udane wydruki.", "Extrude 1 kg of filament across completed prints.", 160, "total_kg_int", 1, "desk organizer holder stand"),
    ("ch_c12", "collector", "🧱", "Pięć Kilogramów Doświadczenia", "Five Kilograms Extruded", "Przetop łącznie 5 kg filamentu w swoim warsztacie.", "Extrude 5 kg of filament in your workshop.", 300, "total_kg_int", 5, "modular storage drawer system"),

    # --- MASTER (12) ---
    ("ch_x01", "master", "🏅", "Ćwierćwiecze Stołu (25 Wydruków)", "25 Completed Prints", "Ukończ 25 udanych wydruków w historii BambuSpool.", "Complete 25 successful prints in BambuSpool.", 180, "comp_cnt", 25, "print in place tool gadget"),
    ("ch_x02", "master", "🎖️", "Pięćdziesiątka Mistrza (50x)", "50 Completed Prints", "Ukończ 50 udanych wydruków 3D.", "Complete 50 successful 3D prints.", 260, "comp_cnt", 50, "mechanical gear box organizer"),
    ("ch_x03", "master", "🏆", "Setka Warsztatowa (100x)", "Centurion Maker (100x)", "Przekrocz barierę 100 ukończonych wydruków!", "Cross the milestone of 100 completed prints!", 380, "comp_cnt", 100, "trophy award display stand"),
    ("ch_x04", "master", "👑", "Dwieście Pięćdziesiąt Wydruków", "250 Print Grandmaster", "Ukończ 250 udanych wydruków w swoim studiu.", "Complete 250 successful prints in your studio.", 550, "comp_cnt", 250, "kinetic sculpture clock 3d"),
    ("ch_x05", "master", "🌙", "Nocny Strażnik (3 Maratony >4h)", "Night Watcher (3x >4h)", "Ukończ 3 długie wydruki trwające ponad 4 godziny.", "Complete 3 long prints lasting over 4 hours.", 240, "marathon_prints", 3, "large rugged box stand"),
    ("ch_x06", "master", "🌌", "Weteran Długich Dystansów (10x >4h)", "Endurance Veteran (10x >4h)", "Ukończ 10 wielogodzinnych wydruków powyżej 4h.", "Complete 10 endurance prints over 4 hours each.", 420, "marathon_prints", 10, "multi drawer organizer tower"),
    ("ch_x07", "master", "⏱️", "100 Motogodzin Głowicy", "100 Print Hours", "Osiągnij 100 godzin łącznego czasu pracy drukarki.", "Reach 100 total hours of printer operation.", 260, "hours_int", 100, "functional desk lamp organizer"),
    ("ch_x08", "master", "⚙️", "300 Motogodzin Przemysłowych", "300 Industrial Hours", "Osiągnij 300 motogodzin pracy swojej drukarki.", "Reach 300 total machine operating hours.", 450, "hours_int", 300, "heavy duty workshop tool rack"),
    ("ch_x09", "master", "🔥", "Żelazna Seria 5 Dni", "5-Day Iron Streak", "Drukuj nieprzerwanie przez 5 kolejnych dni.", "Print on 5 consecutive calendar days.", 280, "streak_days", 5, "daily quick print gadget"),
    ("ch_x10", "master", "⚡", "Mistrzowski Tydzień 7/7", "7-Day Unbroken Streak", "Utrzymaj pełną 7-dniową serię codziennego druku!", "Maintain a full 7-day daily printing streak!", 450, "streak_days", 7, "articulated mini figure clip"),
    ("ch_x11", "master", "💰", "Zyskowne Studio ROI (3 Zlecenia)", "Profitable Studio (3 Orders)", "Zapisz 3 zyskowne zlecenia w kalkulatorze ROI.", "Log 3 profitable orders in the ROI register.", 320, "profitable_orders_cnt", 3, "modern planter vase lamp"),
    ("ch_x12", "master", "🏛️", "Dziesięć Kilogramów Tytana", "10 kg Titan Extruder", "Przetop łącznie 10 kg filamentu w historii warsztatu!", "Extrude 10 kg of total filament in your workshop!", 600, "total_kg_int", 10, "large modular storage system"),
]

# ==============================================================================
# 4. 16 WEEKLY BOSSES (+400–750 XP)
# ==============================================================================

WEEKLY_BOSS_POOL_16: list[dict[str, Any]] = [
    {"id": "boss_01", "title": "👑 Boss Tygodnia: Przekładnia Planetarna 0.15 mm", "title_en": "👑 Weekly Boss: 0.15mm Planetary Gearbox", "desc": "Wydrukuj wielostopniową przekładnię Print-in-Place bez sklejania kół zębatych!", "desc_en": "Print a multi-stage Print-in-Place planetary gearbox with clean gear clearance!", "xp_bonus": 450, "query": "planetary gear print in place", "difficulty": "Średni / Medium", "est_hours": "1.5–3h"},
    {"id": "boss_02", "title": "👑 Boss Tygodnia: Pełny Zestaw DUMMY 13 z Pancerzem", "title_en": "👑 Weekly Boss: Full Armored DUMMY 13", "desc": "Złożona figurka przegubowa ze szkieletem PETG i pancerzem PLA — test precyzji!", "desc_en": "Full articulated action figure with PETG frame and PLA armor!", "xp_bonus": 520, "query": "dummy 13 action figure armor", "difficulty": "Zaawansowany / Pro", "est_hours": "2.5–4h"},
    {"id": "boss_03", "title": "👑 Boss Tygodnia: Pancerna Walizka Parametric Rugged Box", "title_en": "👑 Weekly Boss: Parametric Rugged Case", "desc": "Wodoszczelna skrzynka warsztatowa z klamrami zatrzaskowymi i zawiasem!", "desc_en": "Heavy-duty workshop rugged box with snap latches and hinges!", "xp_bonus": 480, "query": "parametric rugged box organizer", "difficulty": "Średni / Medium", "est_hours": "3–5h"},
    {"id": "boss_04", "title": "👑 Boss Tygodnia: Imadło Fraktalne Print-in-Place", "title_en": "👑 Weekly Boss: Print-in-Place Fractal Vise", "desc": "Samodopasowujące szczęki chwytające dowolny kształt — majstersztyk mechaniki 3D!", "desc_en": "Self-adjusting fractal jaws gripping any irregular part!", "xp_bonus": 580, "query": "fractal vise print in place", "difficulty": "Ekspert / Expert", "est_hours": "3.5–6h"},
    {"id": "boss_05", "title": "👑 Boss Tygodnia: Stacja Szufladowa Gridfinity 4×4", "title_en": "👑 Weekly Boss: 4×4 Gridfinity Station", "desc": "Kompletna baza magnetyczna + zestaw pojemników na narzędzia i śruby.", "desc_en": "Complete baseplate + modular tool & screw bin organizer set.", "xp_bonus": 440, "query": "gridfinity tool station organizer", "difficulty": "Średni / Medium", "est_hours": "2.5–4.5h"},
    {"id": "boss_06", "title": "👑 Boss Tygodnia: Kryształowy Smok Przegubowy 45 cm", "title_en": "👑 Weekly Boss: 45cm Articulated Crystal Dragon", "desc": "Dziesiątki ruchomych ogniw na całej powierzchni stołu — test perfekcyjnej 1. warstwy!", "desc_en": "Dozens of articulated links coiled across the entire PEI bed!", "xp_bonus": 500, "query": "articulated crystal dragon flexi", "difficulty": "Zaawansowany / Pro", "est_hours": "3–5.5h"},
    {"id": "boss_07", "title": "👑 Boss Tygodnia: Podświetlany Lightbox LED Wielokolor AMS", "title_en": "👑 Weekly Boss: Multicolor AMS LED Lightbox", "desc": "Wielokolorowy kaseton świetlny wykorzystujący 4 kolory z Twojego AMS!", "desc_en": "4-color backlit sign showcasing crisp AMS color transitions!", "xp_bonus": 560, "query": "multicolor led lightbox sign ams", "difficulty": "Zaawansowany / Pro", "est_hours": "2.5–4.5h"},
    {"id": "boss_08", "title": "👑 Boss Tygodnia: Rakieta Kosmiczna Starship / Saturn V", "title_en": "👑 Weekly Boss: Scale Space Rocket Build", "desc": "Wysoka makieta kosmiczna z dokładnymi dyszami i statecznikami.", "desc_en": "Tall multi-stage aerospace scale model with detailed fins & nozzles.", "xp_bonus": 540, "query": "starship saturn v rocket scale model", "difficulty": "Zaawansowany / Pro", "est_hours": "3–6h"},
    {"id": "boss_09", "title": "👑 Boss Tygodnia: Mechaniczny Skarbiec Labiryntowy", "title_en": "👑 Weekly Boss: Secret Labyrinth Vault Box", "desc": "Tajna skrzynka prezentowa z wielostopniowym zamkiem obrotowym!", "desc_en": "Gift puzzle vault with a multi-ring rotary combination lock!", "xp_bonus": 490, "query": "labyrinth puzzle box combination lock", "difficulty": "Średni / Medium", "est_hours": "2.5–4h"},
    {"id": "boss_10", "title": "👑 Boss Tygodnia: Wieża Kości RPG Zamkowa (Dice Tower)", "title_en": "👑 Weekly Boss: Castle RPG Dice Tower", "desc": "Bogato zdobiona wieża bez podpór do gier planszowych i sesji RPG.", "desc_en": "Support-free medieval dice tower with spiral stairs and tray.", "xp_bonus": 470, "query": "castle dice tower support free", "difficulty": "Średni / Medium", "est_hours": "3.5–6h"},
    {"id": "boss_11", "title": "👑 Boss Tygodnia: Obraz Warstwowy HueForge 4-Kolorowy", "title_en": "👑 Weekly Boss: 4-Color HueForge Filament Art", "desc": "Fotorealistyczny obraz z ultracienkich warstw 0.08 mm!", "desc_en": "Photorealistic 0.08mm layer-blended filament painting!", "xp_bonus": 530, "query": "hueforge filament painting art", "difficulty": "Zaawansowany / Pro", "est_hours": "2–3.5h"},
    {"id": "boss_12", "title": "👑 Boss Tygodnia: Designerska Lampa Stołowa LED", "title_en": "👑 Weekly Boss: Architectural LED Desk Lamp", "desc": " geometryczny klosz rozpraszający ciepłe światło LED o wysokiej wartości ROI.", "desc_en": "Sculptural Voronoi/spiral LED lamp with high market value.", "xp_bonus": 460, "query": "voronoi spiral led lamp shade", "difficulty": "Średni / Medium", "est_hours": "2.5–4.5h"},
    {"id": "boss_13", "title": "👑 Boss Tygodnia: Silnik Pokazowy V8 / Turbowentylatorowy", "title_en": "👑 Weekly Boss: Cutaway Jet / V8 Engine Model", "desc": "Ruchomy model edukacyjny z obracającym się wałem i łopatkami!", "desc_en": "Functional cutaway jet turbofan or V8 block with spinning rotor!", "xp_bonus": 680, "query": "jet engine turbofan cutaway working model", "difficulty": "Ekspert / Expert", "est_hours": "5–8h"},
    {"id": "boss_14", "title": "👑 Boss Tygodnia: Centrum Ładowania i Dokowania Biurkowego", "title_en": "👑 Weekly Boss: All-in-One Desk Charging Dock", "desc": "Zintegrowana stacja na telefon, zegarek, słuchawki i ukryte przewody USB-C.", "desc_en": "Unified charging dock for phone, watch, earbuds & hidden USB-C routing.", "xp_bonus": 450, "query": "charging dock station phone watch earbuds", "difficulty": "Średni / Medium", "est_hours": "2.5–4h"},
    {"id": "boss_15", "title": "👑 Boss Tygodnia: Obudowa Mini-Serwera NAS / Raspberry Pi", "title_en": "👑 Weekly Boss: Mini-NAS / Raspberry Pi Tower", "desc": "Wentylowana obudowa z zatokami dysków SSD i kanałami powietrznymi.", "desc_en": "Ventilated mini-rack enclosure with SSD bays and fan mount.", "xp_bonus": 590, "query": "raspberry pi mini rack nas case", "difficulty": "Zaawansowany / Pro", "est_hours": "3.5–5.5h"},
    {"id": "boss_16", "title": "👑 Boss Tygodnia: Mechaniczny Tourbillon / Zegar Kinetyczny", "title_en": "👑 Weekly Boss: Mechanical Tourbillon Sculpture", "desc": "Ostateczny sprawdzian kalibracji przepływu, retrakcji i tolerancji 0.1 mm!", "desc_en": "The ultimate test of flow calibration, retraction & 0.1mm tolerances!", "xp_bonus": 750, "query": "mechanical tourbillon kinetic sculpture", "difficulty": "Mityczny / Mythic", "est_hours": "5–9h"},
]

# ==============================================================================
# 5. 12 SEASONAL BADGES
# ==============================================================================

SEASONAL_BADGES_12: list[dict[str, Any]] = [
    {"id": "sb_01", "month": 1, "icon": "❄️", "title_pl": "Zimowy Porządek Warsztatu", "title_en": "Winter Workshop Reset", "metric": "grid_prints", "target": 3, "xp": 150, "query": "gridfinity organizer"},
    {"id": "sb_02", "month": 2, "icon": "💝", "title_pl": "Kreator Prezentów & Serc 3D", "title_en": "Gift & Keepsake Maker", "metric": "vase_prints", "target": 2, "xp": 150, "query": "gift puzzle box heart"},
    {"id": "sb_03", "month": 3, "icon": "🌱", "title_pl": "Wiosenny Serwis Drukarki", "title_en": "Spring Printer Tune-Up", "metric": "a1_upgrades", "target": 3, "xp": 160, "query": "bambu maintenance upgrade"},
    {"id": "sb_04", "month": 4, "icon": "🪴", "title_pl": "Zielony Balkon & Doniczki", "title_en": "Smart Planter Season", "metric": "home_prints", "target": 3, "xp": 160, "query": "self watering planter"},
    {"id": "sb_05", "month": 5, "icon": "🚴", "title_pl": "Otwarcie Sezonu Rower & Moto", "title_en": "Cycling & Garage Opener", "metric": "auto_outdoor_sum", "target": 3, "xp": 170, "query": "bike car mount holder"},
    {"id": "sb_06", "month": 6, "icon": "☀️", "title_pl": "Letni Ekspres EDC (<35 min)", "title_en": "Summer EDC Sprinter", "metric": "sprint_prints", "target": 6, "xp": 170, "query": "edc carabiner whistle clip"},
    {"id": "sb_07", "month": 7, "icon": "✈️", "title_pl": "Wakacyjna Eskadra Kit Cards", "title_en": "Holiday Kit Card Fleet", "metric": "kit_prints", "target": 3, "xp": 175, "query": "kit card glider boat"},
    {"id": "sb_08", "month": 8, "icon": "🏕️", "title_pl": "Mistrz Odpornego PETG", "title_en": "Heatproof PETG Master", "metric": "petg_prints", "target": 5, "xp": 180, "query": "outdoor hook petg clamp"},
    {"id": "sb_09", "month": 9, "icon": "🎒", "title_pl": "Powrót do Biurka & Ergonomii", "title_en": "Back-to-Desk Ergonomics", "metric": "gaming_prints", "target": 3, "xp": 170, "query": "headphone laptop desk stand"},
    {"id": "sb_10", "month": 10, "icon": "🎃", "title_pl": "Jesienne Lampiony & Flexi", "title_en": "Autumn Lanterns & Flexi", "metric": "flexi_prints", "target": 4, "xp": 180, "query": "articulated lantern dragon"},
    {"id": "sb_11", "month": 11, "icon": "🌙", "title_pl": "Listopadowy Nocny Maraton", "title_en": "November Night Marathon", "metric": "marathon_prints", "target": 2, "xp": 200, "query": "large organizer lamp"},
    {"id": "sb_12", "month": 12, "icon": "🎄", "title_pl": "Świąteczna Fabryka Prezentów", "title_en": "Holiday Gift Factory", "metric": "multicolor_prints", "target": 3, "xp": 220, "query": "christmas ornament gift box ams"},
]


def _is_calib_gcode(title: str) -> bool:
    tl = title.lower().strip()
    return tl in ("auto_cali_for_user_param.gcode", "calibration") or tl.startswith("auto_cali_")


def _parse_dt(raw: Any) -> datetime | None:
    if not raw:
        return None
    s = str(raw).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        try:
            return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except Exception:
            return None


def _has_kw(title: str, keywords: tuple[str, ...]) -> bool:
    tl = title.lower()
    return any(k in tl for k in keywords)


def evaluate_rpg_max(
    prints: list[dict[str, Any]],
    spools: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    motogodziny: float,
    bookmarks_count: int = 0,
    library_count: int = 0,
    gamification_enabled: bool = True,
    lang: str = "pl",
) -> dict[str, Any]:
    """Evaluates complete RPG MAX state (50 Ranks/10 Leagues, 16×6=96 Skills, 60 Challenges, 16 Bosses, 12 Badges, Zero-Waste Bounty)."""
    is_pl = (lang or "pl").strip().lower().startswith("pl")

    completed = [
        p for p in prints
        if p.get("status") == "completed" and not _is_calib_gcode(str(p.get("title") or ""))
    ]
    comp_cnt = len(completed)
    total_grams = sum(float(p.get("filament_grams") or 0.0) for p in completed)
    total_kg = total_grams / 1000.0

    now_utc = datetime.now(timezone.utc)
    print_days: set[str] = set()
    prints_7d = 0
    for p in completed:
        dt = _parse_dt(p.get("completed_at") or p.get("started_at") or p.get("created_at"))
        if dt:
            # Calendar days in the user's local time zone (stored timestamps are UTC).
            print_days.add(dt.astimezone().strftime("%Y-%m-%d"))
            if (now_utc - dt).total_seconds() <= 7 * 86400:
                prints_7d += 1

    streak_days = 0
    cursor_d = now_utc.astimezone().date()
    if cursor_d.strftime("%Y-%m-%d") not in print_days and (cursor_d - timedelta(days=1)).strftime("%Y-%m-%d") in print_days:
        cursor_d = cursor_d - timedelta(days=1)
    while cursor_d.strftime("%Y-%m-%d") in print_days:
        streak_days += 1
        cursor_d -= timedelta(days=1)

    sprint_prints = [p for p in completed if 0 < float(p.get("duration_seconds") or 99999) <= 2100]
    ultralight_prints = [p for p in completed if 0 < float(p.get("filament_grams") or 9999) <= 15.0]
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
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                logger.debug("Invalid slot_breakdown_json in RPG evaluation: %s", exc)
        elif _has_kw(str(p.get("title") or ""), ("multicolor", "ams", "hueforge", "dual color", "4 color")):
            multicolor_prints.append(p)

    a1_upgrades = [p for p in completed if _has_kw(str(p.get("title") or ""), ("a1", "ams", "bambu", "poop", "scraper", "ptfe", "spool", "lube", "nozzle", "拓竹", "wiper"))]
    mech_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("gear", "planetary", "ratchet", "bearing", "hinge", "squeezer", "clip", "mechanism", "vise", "clamp", "pliers", "przekład", "zawias", "imad"))]
    flexi_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("flexi", "articulated", "dragon", "keychain", "dummy", "fidget", "spinner", "octopus", "puzzle", "cube", "smok"))]
    kit_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("kit card", "kitcard", "mini pc", "boeing", "737", "chernobyl", "airplane", "jet", "rocket", "starship", "saturn", "glider", "samolot"))]
    grid_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("gridfinity", "skadis", "organizer", "box", "holder", "stand", "tray", "cable", "drawer", "bin", "pudełk", "uchwyt"))]
    auto_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("bmw", "e46", "e65", "audi", "vw", "toyota", "tesla", "car", "auto", "posacenere", "dash", "trim", "cupholder", "garage", "funnel"))]
    vase_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("vase", "spiral", "lamp", "planter", "pot", "shade", "wazon", "donicz", "lampa"))]
    gaming_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("headphone", "headset", "controller", "xbox", "ps5", "switch", "steam deck", "keycap", "keyboard", "mouse", "laptop", "monitor", "webcam", "pad"))]
    home_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("kitchen", "bath", "soap", "towel", "toothpaste", "squeezer", "planter", "hook", "shelf", "coaster", "spoon", "bag clip", "dom", "kuchni"))]
    elec_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("esp32", "esp8266", "raspberry", "rpi", "arduino", "zigbee", "sensor", "battery", "18650", "aa ", "aaa", "solder", "multimeter", "wled", "usb"))]
    outdoor_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("bike", "bicycle", "cycling", "gopro", "tripod", "camera", "whistle", "carabiner", "camping", "tent", "drone", "fpv", "airtag", "rower"))]
    calib_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("benchy", "calib", "tolerance", "clearance", "temp tower", "overhang", "torture", "test"))]
    cable_prints = [p for p in completed if _has_kw(str(p.get("title") or ""), ("cable", "cord", "wire", "usb", "charger", "kabel", "przewód"))]

    petg_prints = [p for p in completed if "PETG" in (p.get("filament_type") or "").upper()]
    tpu_prints = [p for p in completed if "TPU" in (p.get("filament_type") or "").upper()]
    active_spools = [s for s in spools if not s.get("archived")]
    mounted_spools = [s for s in active_spools if s.get("assigned_slots")]
    dried_spools = [s for s in spools if (s.get("drying") or {}).get("last_dried_at") or s.get("last_dried_at")]
    distinct_mats = len({(s.get("material") or "PLA").upper().strip().partition(" ")[0] for s in spools})
    distinct_subtypes = len({f"{(s.get('material') or 'PLA').upper()}:{(s.get('subtype') or '').upper()}" for s in spools})
    profitable_orders = [o for o in orders if float(o.get("profit_pln") or 0) > 0]

    metrics: dict[str, int] = {
        "comp_cnt": comp_cnt,
        "sprint_prints": len(sprint_prints),
        "ultralight_prints": len(ultralight_prints),
        "marathon_prints": len(marathon_prints),
        "multicolor_prints": len(multicolor_prints),
        "a1_upgrades": len(a1_upgrades),
        "mech_prints": len(mech_prints),
        "flexi_prints": len(flexi_prints),
        "kit_prints": len(kit_prints),
        "grid_prints": len(grid_prints),
        "auto_prints": len(auto_prints),
        "vase_prints": len(vase_prints),
        "gaming_prints": max(len(gaming_prints), min(3, len(grid_prints) // 3)),
        "home_prints": max(len(home_prints), len(vase_prints)),
        "elec_prints": len(elec_prints),
        "outdoor_prints": len(outdoor_prints),
        "auto_outdoor_sum": len(auto_prints) + len(outdoor_prints),
        "calib_prints": len(calib_prints),
        "cable_prints": len(cable_prints),
        "petg_prints": len(petg_prints),
        "dried_spools_cnt": len(dried_spools),
        "distinct_mats": distinct_mats,
        "polymer_points": distinct_mats * 2 + distinct_subtypes + len(petg_prints) // 2 + len(tpu_prints) * 2,
        "service_points": len(a1_upgrades) * 2 + len(dried_spools) * 2 + int(motogodziny // 15),
        "roi_score": len(profitable_orders) * 3 + len(orders) + (comp_cnt // 15),
        "collector_points": int(bookmarks_count) + int(library_count) + max(0, len(active_spools) - 1),
        "active_spools_cnt": len(active_spools),
        "mounted_spools_cnt": len(mounted_spools),
        "bookmarks_cnt": int(bookmarks_count),
        "library_cnt": int(library_count),
        "streak_days": streak_days,
        "prints_7d": prints_7d,
        "total_kg_int": int(total_kg),
        "hours_int": int(round(motogodziny)),
        "profitable_orders_cnt": len(profitable_orders),
    }

    # Build 60 Challenges
    cat_label_map = {
        c["id"]: (c["label_pl"] if is_pl else c["label_en"])
        for c in CHALLENGE_CATEGORIES
    }
    challenges: list[dict[str, Any]] = []
    completed_challenges = 0
    challenges_xp = 0

    for cid, cat, icon, tpl, ten, dpl, den, xp, mkey, target, sq in CHALLENGES_60_SPEC:
        raw_val = int(metrics.get(mkey, 0))
        prog = min(target, raw_val)
        done = prog >= target
        pct = int(min(100, round((prog / max(1, target)) * 100)))
        if done:
            completed_challenges += 1
            challenges_xp += xp
        challenges.append(
            {
                "id": cid,
                "category": cat,
                "category_label": re.sub(r"\s*\(\d+\)$", "", cat_label_map.get(cat, cat)),
                "icon": icon,
                "title": tpl if is_pl else ten,
                "title_pl": tpl,
                "title_en": ten,
                "desc": dpl if is_pl else den,
                "desc_pl": dpl,
                "desc_en": den,
                "xp": xp,
                "progress": prog,
                "target": target,
                "done": done,
                "missing": max(0, target - prog),
                "pct": pct,
                "search_query": sq,
            }
        )

    # Build 16 Skill Trees × 6 Tiers = 96 Nodes
    skill_trees: list[dict[str, Any]] = []
    unlocked_nodes = 0
    total_nodes = 0
    skills_xp = 0

    for tspec in SKILL_TREES_SPEC:
        tid = tspec["id"]
        mval = int(metrics.get(tspec["metric"], 0))
        t_title = tspec["title_pl"] if is_pl else tspec["title_en"]
        t_sub = tspec["sub_pl"] if is_pl else tspec["sub_en"]
        nodes_out: list[dict[str, Any]] = []
        tree_done = 0

        for tier, target, n_pl, n_en, n_query in tspec["nodes"]:
            total_nodes += 1
            xp_val = _TIER_XP[tier - 1]
            prog = min(target, mval)
            done = prog >= target
            pct = int(min(100, round((prog / max(1, target)) * 100)))
            if done:
                unlocked_nodes += 1
                tree_done += 1
                skills_xp += xp_val
            nodes_out.append(
                {
                    "id": f"{tid}_t{tier}",
                    "tree_id": tid,
                    "tier": tier,
                    "title": n_pl if is_pl else n_en,
                    "title_pl": n_pl,
                    "title_en": n_en,
                    "progress": prog,
                    "target": target,
                    "missing": max(0, target - prog),
                    "xp": xp_val,
                    "done": done,
                    "pct": pct,
                    "query": n_query,
                }
            )

        skill_trees.append(
            {
                "id": tid,
                "icon": tspec["icon"],
                "title": t_title,
                "title_pl": tspec["title_pl"],
                "title_en": tspec["title_en"],
                "subtitle": t_sub,
                "unlocked_count": tree_done,
                "total_count": len(nodes_out),
                "pct": int(round((tree_done / max(1, len(nodes_out))) * 100)),
                "nodes": nodes_out,
            }
        )

    # Build 12 Seasonal Badges
    cur_month = now_utc.month
    seasonal_badges: list[dict[str, Any]] = []
    unlocked_badges = 0
    badges_xp = 0
    for sb in SEASONAL_BADGES_12:
        raw_v = int(metrics.get(sb["metric"], 0))
        tgt = int(sb["target"])
        prog = min(tgt, raw_v)
        done = prog >= tgt
        if done:
            unlocked_badges += 1
            badges_xp += int(sb["xp"])
        seasonal_badges.append(
            {
                "id": sb["id"],
                "month": sb["month"],
                "is_current_season": sb["month"] == cur_month,
                "icon": sb["icon"],
                "title": sb["title_pl"] if is_pl else sb["title_en"],
                "xp": sb["xp"],
                "progress": prog,
                "target": tgt,
                "pct": int(min(100, round((prog / max(1, tgt)) * 100))),
                "done": done,
                "query": sb["query"],
            }
        )

    # Base activity XP + Challenge XP + Skill Nodes XP + Seasonal Badges XP
    base_xp = int(comp_cnt * 15 + round(motogodziny * 3.0) + streak_days * 20 + round(total_kg * 40))
    earned_xp = base_xp + challenges_xp + skills_xp + badges_xp

    # Determine Rank (1..50) & League (1..10)
    level = 1
    cur_rank_tuple = RPG_RANKS_50[0]
    prev_threshold = 0
    next_xp = RPG_RANKS_50[1][1]

    for idx, r_tup in enumerate(RPG_RANKS_50):
        th = r_tup[1]
        if earned_xp >= th:
            level = r_tup[0]
            cur_rank_tuple = r_tup
            prev_threshold = th
        else:
            next_xp = th
            break
    else:
        next_xp = earned_xp + 5000

    cur_league = LEAGUE_BY_ID[cur_rank_tuple[2]]
    rank_title = f"{cur_rank_tuple[3]} {cur_rank_tuple[4] if is_pl else cur_rank_tuple[5]}"
    rank_perk = cur_rank_tuple[6] if is_pl else cur_rank_tuple[7]
    league_name = cur_league["name_pl"] if is_pl else cur_league["name_en"]

    level_progress_pct = int(
        min(100, max(3, round(((earned_xp - prev_threshold) / max(1, next_xp - prev_threshold)) * 100)))
    )

    ranks_ladder = []
    for lvl, th, lg_id, ic, r_pl, r_en, pk_pl, pk_en in RPG_RANKS_50:
        lg = LEAGUE_BY_ID[lg_id]
        ranks_ladder.append(
            {
                "level": lvl,
                "xp_required": th,
                "league_id": lg_id,
                "league_index": lg["index"],
                "league_name": lg["name_pl"] if is_pl else lg["name_en"],
                "league_icon": lg["icon"],
                "league_color": lg["color"],
                "icon": ic,
                "title": f"{ic} {r_pl if is_pl else r_en}",
                "perk": pk_pl if is_pl else pk_en,
                "unlocked": earned_xp >= th,
            }
        )

    leagues_summary = []
    for lg in RPG_LEAGUES:
        leagues_summary.append(
            {
                "id": lg["id"],
                "index": lg["index"],
                "icon": lg["icon"],
                "color": lg["color"],
                "name": lg["name_pl"] if is_pl else lg["name_en"],
                "min_lvl": lg["min_lvl"],
                "max_lvl": lg["max_lvl"],
                "unlocked": level >= lg["min_lvl"],
                "current": lg["min_lvl"] <= level <= lg["max_lvl"],
            }
        )

    # Dynamic 🔥 "Łowca Końcówek (Zero-Waste Bounty)" quest for lowest active spool < 120g
    remnant_spools = [
        s for s in active_spools
        if 3.0 <= float(s.get("free_after_queue_g", s.get("remaining_g") or 0.0)) < 120.0
    ]
    zero_waste_bounty: dict[str, Any] | None = None
    if remnant_spools:
        low_sp = min(remnant_spools, key=lambda s: float(s.get("free_after_queue_g", s.get("remaining_g") or 999.0)))
        rem_g = round(float(low_sp.get("free_after_queue_g", low_sp.get("remaining_g") or 0.0)), 1)
        sp_lbl = f"#{low_sp['id']} {low_sp.get('material', 'PLA')} {low_sp.get('color_name', '')}".strip()
        bounty_xp = 280 if rem_g <= 50 else 210
        zero_waste_bounty = {
            "id": f"bounty_spool_{low_sp['id']}",
            "active": True,
            "icon": "🔥",
            "spool_id": int(low_sp["id"]),
            "spool_label": sp_lbl,
            "remaining_g": rem_g,
            "hex": low_sp.get("hex") or "#f59e0b",
            "xp": bounty_xp,
            "max_grams": max(5, int(rem_g - 2)),
            "title": (
                f"🔥 Łowca Końcówek: Wykorzystaj {sp_lbl} ({rem_g:.0f} g)"
                if is_pl
                else f"🔥 Zero-Waste Bounty: Finish {sp_lbl} ({rem_g:.0f} g)"
            ),
            "desc": (
                f"Dobierz lekki model poniżej {max(5, int(rem_g - 2))} g idealnie pod resztkę tej szpuli i zgarnij +{bounty_xp} XP!"
                if is_pl
                else f"Pick a lightweight model under {max(5, int(rem_g - 2))} g for this remnant spool to earn +{bounty_xp} XP!"
            ),
            "search_query": "quick print clip holder keychain mini",
        }

    # Build `near_completion` ("🔥 Blisko 100%") & `next_best_quests`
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
                    "category": ch["category"],
                }
            )

    for tree in skill_trees:
        for node in tree["nodes"]:
            if not node["done"]:
                active_quests.append(
                    {
                        "id": node["id"],
                        "icon": tree["icon"],
                        "title": f"{tree['title']}: {node['title']}",
                        "desc": (
                            f"Brakuje jeszcze {max(1, node['missing'])} do odblokowania Tieru {node['tier']}!"
                            if is_pl
                            else f"{max(1, node['missing'])} more needed to unlock Tier {node['tier']}!"
                        ),
                        "xp": node["xp"],
                        "progress": node["progress"],
                        "target": node["target"],
                        "missing": max(1, node["missing"]),
                        "pct": node["pct"],
                        "search_query": node["query"],
                        "kind": "skill_node",
                        "tree_id": tree["id"],
                    }
                )
                break  # Only next unlockable tier per tree in near-completion view

    active_quests.sort(key=lambda q: (q["pct"], q["xp"]), reverse=True)
    near_completion = list(active_quests[:12])
    if zero_waste_bounty:
        near_completion.insert(
            0,
            {
                "id": zero_waste_bounty["id"],
                "icon": "🔥",
                "title": zero_waste_bounty["title"],
                "desc": zero_waste_bounty["desc"],
                "xp": zero_waste_bounty["xp"],
                "progress": int(max(1, round(120 - zero_waste_bounty["remaining_g"]))),
                "target": 120,
                "missing": 1,
                "pct": min(96, max(45, int(round((120 - zero_waste_bounty["remaining_g"]) / 120.0 * 100)))),
                "search_query": zero_waste_bounty["search_query"],
                "spool_id": zero_waste_bounty["spool_id"],
                "max_grams": zero_waste_bounty["max_grams"],
                "kind": "zero_waste_bounty",
            },
        )

    iso_week = now_utc.isocalendar()[1]
    raw_boss = WEEKLY_BOSS_POOL_16[iso_week % len(WEEKLY_BOSS_POOL_16)]
    boss = {
        **raw_boss,
        "title": raw_boss["title"] if is_pl else raw_boss["title_en"],
        "desc": raw_boss["desc"] if is_pl else raw_boss["desc_en"],
        "difficulty": raw_boss["difficulty"].split(" / ")[0 if is_pl else -1],
    }
    boss_pool_localized = [
        {
            **b,
            "title": b["title"] if is_pl else b["title_en"],
            "desc": b["desc"] if is_pl else b["desc_en"],
            "difficulty": b["difficulty"].split(" / ")[0 if is_pl else -1],
        }
        for b in WEEKLY_BOSS_POOL_16
    ]
    cat_filters_localized = [
        {
            "id": c["id"],
            "icon": c["icon"],
            "label": c["label_pl"] if is_pl else c["label_en"],
        }
        for c in CHALLENGE_CATEGORIES
    ]

    return {
        "enabled": bool(gamification_enabled),
        "xp": earned_xp,
        "prev_rank_xp": prev_threshold,
        "next_rank_xp": next_xp,
        "xp_to_next_rank": max(0, next_xp - earned_xp),
        "level": level,
        "max_level": len(RPG_RANKS_50),
        "level_progress_pct": level_progress_pct,
        "rank_title": rank_title,
        "rank_perk": rank_perk,
        "league_id": cur_league["id"],
        "league_index": cur_league["index"],
        "league_name": league_name,
        "league_icon": cur_league["icon"],
        "league_color": cur_league["color"],
        "leagues": leagues_summary,
        "ranks_ladder": ranks_ladder,
        "streak_days": streak_days,
        "prints_last_7_days": prints_7d,
        "completed_challenges": completed_challenges,
        "total_challenges": len(challenges),
        "unlocked_skill_nodes": unlocked_nodes,
        "total_skill_nodes": total_nodes,
        "unlocked_seasonal_badges": unlocked_badges,
        "total_seasonal_badges": len(seasonal_badges),
        "total_kg_printed": round(total_kg, 2),
        "weekly_boss": boss,
        "weekly_boss_pool": boss_pool_localized,
        "zero_waste_bounty": zero_waste_bounty,
        "near_completion": near_completion[:12],
        "next_best_quests": near_completion[:8],
        "skill_trees": skill_trees,
        "challenge_categories": cat_filters_localized,
        "challenges": challenges,
        "seasonal_badges": seasonal_badges,
    }
