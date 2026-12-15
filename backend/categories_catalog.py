"""🗂️ Mega-Catalog 3.0: 8 Departments, 48 Thematic Categories & 264 Curated 3D Blueprints for BambuSpool v7.1.0 MAX.

Provides offline-ready, bilingual (PL/EN) structured discovery data for both PC and Android:
- 8 Departments (`DEPARTMENTS_8`)
- 48 Thematic Categories (`CATEGORIES_48`, 6 per department) + featured `hot` All-Time/Trending feed
- 264 Proven 3D Printing Blueprints (`BLUEPRINTS_264`) with grams, minutes, material, XP, tags & 6-engine queries
"""

from __future__ import annotations

from typing import Any

# ==============================================================================
# 1. 8 DEPARTMENTS
# ==============================================================================

DEPARTMENTS_8: list[dict[str, str]] = [
    {"id": "dept_workshop", "icon": "🛠️", "label_pl": "Warsztat & Drukarka", "label_en": "Workshop & Printer"},
    {"id": "dept_tech", "icon": "💻", "label_pl": "Tech, Gaming & Elektronika", "label_en": "Tech, Gaming & Electronics"},
    {"id": "dept_auto_outdoor", "icon": "🚗", "label_pl": "Motoryzacja & Outdoor", "label_en": "Automotive & Outdoor"},
    {"id": "dept_home", "icon": "🏠", "label_pl": "Dom, Kuchnia & Ogród", "label_en": "Home, Kitchen & Garden"},
    {"id": "dept_models_kit", "icon": "✈️", "label_pl": "Modele, Kit Cards & Sci-Fi", "label_en": "Scale Models, Kit Cards & Sci-Fi"},
    {"id": "dept_games_flexi", "icon": "🐉", "label_pl": "Gry, Zabawki & Flexi", "label_en": "Games, Toys & Flexi"},
    {"id": "dept_art_roi", "icon": "🎨", "label_pl": "Sztuka, Design & Prezenty", "label_en": "Art, Design & ROI Gifts"},
    {"id": "dept_edu_calib", "icon": "🧪", "label_pl": "Edukacja, Muzea & Kalibracja", "label_en": "STEM, Museums & Calibration"},
]

DEPT_BY_ID: dict[str, dict[str, str]] = {d["id"]: d for d in DEPARTMENTS_8}

# ==============================================================================
# 2. 48 THEMATIC CATEGORIES (6 PER DEPARTMENT = 48 TOTAL)
# Tuple: (id, dept_id, theme_id, icon, label_pl, label_en, mw_q, pr_q, desc_pl, desc_en, pref_mat)
# ==============================================================================

_CAT_SPECS: list[tuple[str, str, str, str, str, str, str, str, str, str, str]] = [
    # 1. Warsztat & Drukarka (6)
    ("a1mini", "dept_workshop", "printer_mods", "🟢", "Tuning Bambu Lab A1 / P1 / X1", "Bambu Lab A1 / P1 / X1 Mods", "bambu a1 mini upgrade", "bambu printer upgrade", "Odrzutniki poop, prowadnice PTFE, osłony, wycieraczki dyszy i uchwyty", "Poop deflectors, PTFE guides, covers, nozzle wipers & mounts", "PETG"),
    ("ams_mods", "dept_workshop", "printer_mods", "🎨", "Ulepszenia AMS & Suszenie", "AMS Upgrades & Dryboxes", "bambu ams lite desiccant", "ams drybox spool", "Pojemniki na silikagel, adaptery tekturowych szpul, klipsy i obudowy AMS", "Silica desiccant pods, cardboard spool rings, filament clips & AMS mods", "PETG"),
    ("gridfinity", "dept_workshop", "workshop_org", "🧱", "System Szuflad Gridfinity", "Gridfinity Modular System", "gridfinity organizer bin", "gridfinity baseplate", "Siatki bazowe, pojemniki z etykietą, uchwyty na suwmiarki, klucze i bity", "Baseplates, labeled bins, caliper holders, wrench & hex bit racks", "PLA"),
    ("skadis", "dept_workshop", "workshop_org", "📌", "Tablice Narzędziowe Skadis & Ściana", "Skadis & Wall Pegboards", "ikea skadis holder hook", "skadis pegboard", "Haczyki T-Clip, półki na wkrętaki, szczypce, kleje i taśmy na tablicę", "T-clip hooks, screwdriver racks, plier mounts & tape dispensers", "PETG"),
    ("rugged_boxes", "dept_workshop", "workshop_org", "🧰", "Pancerne Walizki & Skrzynki", "Parametric Rugged Boxes", "parametric rugged box latch", "rugged storage box", "Zamykane klamrami walizki na śruby M3, karty SD, dysze i części", "Snap-latch rugged cases for M3 screws, SD cards, nozzles & tools", "PETG"),
    ("hand_tools", "dept_workshop", "mechanical", "🔧", "Narzędzia Ręczne, Imadła & Ściski", "3D Clamps, Vises & Jigs", "3d printed clamp vise", "workshop jig clamp", "Ściski stolarskie C-clamp, kątowniki 90°, skrobaki PEI i przymiary", "C-clamps, 90° corner jigs, safe PEI scrapers & drilling guides", "PETG"),

    # 2. Tech, Gaming & Elektronika (6)
    ("gaming_stands", "dept_tech", "edc_fidgets", "🎮", "Stojaki na Pady, Konsole & Słuchawki", "Controller & Headset Stands", "controller headphone stand", "ps5 xbox controller stand", "Ekspozytory na pady PS5/Xbox, słuchawki nauszne, Steam Deck i Switch", "PS5/Xbox controller stands, headset hangers, Steam Deck & Switch docks", "PLA"),
    ("cable_mgmt", "dept_tech", "workshop_org", "🔌", "Organizacja Kabli & Ładowarek", "Cable & Charger Management", "under desk cable organizer", "cable management clip", "Korytka podbiurkowe, zwijacze USB-C, uchwyty zasilaczy i grzebienie", "Under-desk trays, USB-C winders, power brick mounts & cable combs", "PETG"),
    ("keyboards_pc", "dept_tech", "edc_fidgets", "⌨️", "Klawiatury, Myszy & Stanowisko PC", "Keyboards, Mice & PC Desk", "mechanical keyboard stand keycap", "laptop vertical stand", "Pionowe stojaki na laptopa, keycapy, stacje smarowania switchy i kamery", "Vertical laptop docks, artisan keycaps, switch lubing stations & webcam mounts", "PLA"),
    ("esp32_iot", "dept_tech", "home_smart", "📡", "Obudowy ESP32, WLED & Czujniki", "ESP32, WLED & IoT Cases", "esp32 case enclosure sensor", "esp32 home assistant", "Wentylowane obudowy na ESP32, czujniki obecności mmWave, Zigbee i WLED", "Snap-fit cases for ESP32, mmWave presence sensors, Zigbee & WLED controllers", "PETG"),
    ("rpi_homelab", "dept_tech", "workshop_org", "🖥️", "Raspberry Pi, Mini-PC & Homelab", "Raspberry Pi & Homelab Racks", "raspberry pi 5 case rack", "mini pc rack mount", "Obudowy RPi 4/5, mini-szafy rack 10 cali, uchwyty SSD i routerów", "Raspberry Pi 4/5 cases, 10-inch mini racks, SSD sleds & router mounts", "PETG"),
    ("batteries_solder", "dept_tech", "workshop_org", "🔋", "Baterie, Ogniwa 18650 & Lutowanie", "Battery Dispensers & Soldering", "aa aaa battery dispenser", "soldering helping hands", "Podajniki grawitacyjne AA/AAA/18650, trzecia ręka lutownicza i mierniki", "Gravity AA/AAA/18650 dispensers, soldering fingers & multimeter stands", "PLA"),

    # 3. Motoryzacja & Outdoor (6)
    ("auto", "dept_auto_outdoor", "automotive", "🚗", "Wnętrze Auta, BMW & Uchwyty", "Car Interior & Phone Mounts", "bmw car accessory holder", "car interior clip holder", "Uchwyty w kratkę nawiewu, adaptery cupholderów, schowki i akcesoria BMW", "Air vent mounts, cupholder adapters, console trays & BMW accessories", "PETG"),
    ("garage_service", "dept_auto_outdoor", "automotive", "🛞", "Garaż, Lejki, Spinki & Detailing", "Garage, Clips & Detailing", "car trim clip funnel garage", "automotive funnel holder", "Spinki tapicerskie, lejki oleju i płynu spryskiwaczy, wieszaki na pędzle", "OEM trim clips, threaded oil/washer funnels & detailing brush racks", "PETG"),
    ("cycling", "dept_auto_outdoor", "automotive", "🚴", "Rower, Hulajnoga & AirTag", "Cycling, E-Scooter & AirTag", "bicycle mount airtag garmin", "bike bottle holder mount", "Ukryte uchwyty AirTag pod siodełko, koszyki bidonu, lampki i Garmin", "Stealth saddle AirTag mounts, bottle cages, light brackets & Garmin mounts", "PETG"),
    ("photo_gopro", "dept_auto_outdoor", "edc_fidgets", "📷", "Fotografia, GoPro & Statywy", "Photography, GoPro & Rigs", "gopro mount tripod adapter", "camera lens cap holder", "Szybkozłączki Arca-Swiss, ramiona GoPro, dekielki obiektywów i uchwyty kart", "Arca-Swiss plates, GoPro joints, lens cap holders & SD/CFexpress cases", "PETG"),
    ("camping_edc", "dept_auto_outdoor", "edc_fidgets", "🏕️", "Kemping, Survival & Karabinki EDC", "Camping, Survival & EDC", "edc carabiner whistle survival", "camping tent tensioner", "Gwizdki ratunkowe 118 dB, napinacze linek namiotowych, kapsuły i multitool", "118dB survival whistles, tent guyline tensioners, waterproof capsules & EDC", "PETG"),
    ("drones_rc", "dept_auto_outdoor", "kit_cards_models", "🚁", "Drony FPV, Modele RC & Osłony", "FPV Drones & RC Models", "fpv drone mount gopro tpu", "rc car stand parts", "Osłony z elastycznego TPU, stojaki serwisowe pod drony i auta RC", "TPU camera/arm guards, FPV goggle holders & RC car maintenance stands", "TPU"),

    # 4. Dom, Kuchnia & Ogród (6)
    ("kitchen", "dept_home", "home_smart", "🍳", "Kuchnia, Klipsy & Spiżarnia", "Kitchen, Bag Clips & Pantry", "kitchen bag clip dispenser", "kitchen organizer holder", "Szczelne klipsy z zakrętką do torebek, stojaki na pokrywki, gąbki i kapsułki", "Threaded pour-spout bag clips, lid racks, sponge holders & coffee pod towers", "PLA"),
    ("bathroom", "dept_home", "home_smart", "🪥", "Łazienka & Wyciskacze Pasty", "Bathroom & Tube Squeezers", "toothpaste squeezer soap dish", "bathroom toothbrush holder", "Obrotowe wyciskacze do tubek, mydelniczki ociekowe i uchwyty szczoteczek", "Ratchet tube squeezers, self-draining soap dishes & toothbrush mounts", "PETG"),
    ("planters_garden", "dept_home", "home_smart", "🪴", "Doniczki Samonawadniające & Ogród", "Self-Watering Planters & Garden", "self watering planter modern", "modern planter pot garden", "Geometryczne osłonki z rezerwuarem wody, znaczniki ziół i klipsy do roślin", "Self-watering reservoir pots, herb markers & climbing plant clips", "PLA"),
    ("lighting_lamps", "dept_home", "high_roi", "💡", "Lampy Stołowe, Klosze & LED", "LED Lamps, Shades & Diffusers", "led desk lamp shade spiral", "voronoi lamp shade", "Klosze faliste i Voronoi pod krążki LED Bambu Lab oraz taśmy COB", "Wave & Voronoi lampshades designed for Bambu LED puck lights & COB strips", "PLA"),
    ("smart_home_mounts", "dept_home", "home_smart", "🏠", "Smart-Home, Piloty & Gniazdka", "Smart-Home & Remote Wall Mounts", "smart home wall mount remote", "philips hue ikea zigbee mount", "Uchwyty ścienne na piloty klimatyzacji, przyciski Zigbee, routery i kamery", "No-drill wall mounts for AC remotes, Zigbee buttons, mesh Wi-Fi & cameras", "PLA"),
    ("closet_hooks", "dept_home", "home_smart", "🧥", "Szafa, Wieszaki & Przedpokój", "Closet Hooks & Entryway", "wall hook key holder organizer", "over door hook hanger", "Wieszaki naddrzwiowe bez wiercenia, półki na klucze, okulary i buty", "Over-the-door hooks, magnetic key racks, sunglasses stands & closet clips", "PETG"),

    # 5. Modele, Kit Cards & Sci-Fi (6)
    ("kit", "dept_models_kit", "kit_cards_models", "💳", "Karty Modelarskie Kit Cards", "Snap-Out Kit Cards", "kit card model snap", "kit card", "Płaskie wycinanki kieszonkowe składane na wcisk — idealne na szybki prezent", "Flat pocketable snap-together model cards — perfect quick gifts", "PLA"),
    ("aviation_jets", "dept_models_kit", "kit_cards_models", "✈️", "Lotnictwo, Odrzutowce & Szybowce", "Aviation, Fighter Jets & Gliders", "airplane fighter jet glider 3d", "aircraft scale model", "Modele F-22, SR-71, pasażerskich Boeing/Airbus oraz latające rzutki", "F-22, SR-71, Boeing/Airbus scale models & flying hand-launch gliders", "PLA"),
    ("space_rockets", "dept_models_kit", "kit_cards_models", "🚀", "Kosmos, Rakiety & Sondy NASA", "Space Rockets & NASA Probes", "space rocket starship nasa", "nasa apollojwst model", "Starship, Falcon 9, Saturn V, teleskop Webba i topografia Księżyca", "Starship, Falcon 9, Saturn V, James Webb Telescope & lunar terrain", "PLA"),
    ("cars_vehicles_3d", "dept_models_kit", "kit_cards_models", "🏎️", "Modele Samochodów, Czołgów & Pociągów", "Scale Cars, Tanks & Trains", "scale car model silhouette", "f1 car wall art model", "Sylwetki ścienne aut sportowych, bolidy F1, maszyny budowlane i lokomotywy", "Sports car wall silhouettes, F1 cars, heavy machinery & locomotives", "PLA"),
    ("retro_tech_models", "dept_models_kit", "kit_cards_models", "💾", "Miniatury Retro PC & Konsol", "Retro PC & Console Miniatures", "retro pc miniature model", "retro computer mini", "Kultowe komputery z lat 80./90., automaty arcade i stojaki na dyskietki", "Iconic 80s/90s desktop PC miniatures, mini arcade cabinets & retro stands", "PLA"),
    ("scifi_mecha", "dept_models_kit", "flexi_art", "🤖", "Sci-Fi, Mechy, Statki & Rekwizyty", "Sci-Fi, Mecha & Cosplay Props", "sci fi spaceship mecha prop", "cyberpunk helmet prop", "Statki kosmiczne, roboty bojowe, miecze teleskopowe i gadżety filmowe", "Starships, poseable mecha, collapsing blades & sci-fi desk props", "PLA"),

    # 6. Gry, Zabawki & Flexi (6)
    ("flexi", "dept_games_flexi", "flexi_art", "🐉", "Ruchome Smoki & Zwierzęta Flexi", "Articulated Dragons & Flexi Pets", "articulated flexi dragon animal", "articulated print in place", "Smoki kryształowe, ośmiornice, gekony i aksolotle wychodzące w całości ze stołu", "Crystal dragons, octopuses, geckos & axolotls printed fully assembled", "PLA Silk"),
    ("dummy13_figures", "dept_games_flexi", "flexi_art", "🥷", "Figurki Akcji DUMMY 13 & Akcesoria", "DUMMY 13 Action Figures & Gear", "dummy 13 action figure", "lucky 13 dummy 13 armor", "Kultowa figurka przegubowa, wymienne pancerze, skrzydła, stojaki i uzbrojenie", "Poseable DUMMY 13 system, custom armor sets, wings, stands & accessories", "PETG"),
    ("fidget", "dept_games_flexi", "edc_fidgets", "🌀", "Fidgety EDC, Slidery & Żyroskopy", "EDC Fidgets, Sliders & Gyros", "fidget slider clicker gyroscope", "infinity cube fidget toy", "Kostki nieskończoności, klikacze mechaniczne, pierścienie żyroskopowe i stożki", "Infinity cubes, haptic clickers, gyroscopic rings & impossible passthrough cones", "PLA"),
    ("puzzles_locks", "dept_games_flexi", "mechanical", "🔐", "Skrzynki Labiryntowe & Łamigłówki", "Puzzle Boxes & Secret Locks", "labyrinth puzzle box lock", "brain teaser 3d puzzle", "Tajne pojemniki prezentowe na gotówkę/kartę, zamki szyfrowe i układanki Burr", "Labyrinth cash gift tubes, rotary combination vaults & interlocking puzzles", "PLA"),
    ("boardgames_dice", "dept_games_flexi", "flexi_art", "🎲", "Gry Planszowe, Wieże Kości & RPG", "Board Games, Dice Towers & RPG", "dice tower board game insert", "dnd miniature terrain", "Wieże do rzucania kośćmi, inserty do pudełek z grami, podajniki kart i żetony", "Support-free dice towers, board game box inserts, card shoes & token trays", "PLA"),
    ("kids_bath_toys", "dept_games_flexi", "flexi_art", "🚤", "Zabawki Wodne, Nakręcane & Tory", "Bath Boats, Wind-Up & Marble Runs", "marble run bath boat toy", "pullchopter wind up toy", "Łódki kąpielowe, wyrzutnie śmigieł z linką, gwizdki-ptaszki i tory kulkowe", "Floating bath boats, pull-cord flying propellers & magnetic marble runs", "PLA"),

    # 7. Sztuka, Design & Prezenty (6)
    ("profit", "dept_art_roi", "high_roi", "💰", "Bestsellery ROI & Mała Produkcja", "High-ROI Bestsellers & Crafts", "bestseller modern planter stand", "craft fair 3d print", "Przedmioty o niskim zużyciu gramów i najwyższej postrzeganej wartości w PLN", "Low-gram, fast-printing items with high perceived retail & gift value", "PLA"),
    ("spiral_vases", "dept_art_roi", "high_roi", "🏺", "Wazony Spiralne (Tryb Wazy)", "Spiral Vase Mode Designs", "spiral vase mode container", "vase mode planter art", "Bezszwowe wazony, pojemniki na pędzle i kosze drukowane jedną ciągłą linią", "Seamless vases, pen cups & bowls printed in fast continuous spiral mode", "PLA Silk"),
    ("hueforge_wallart", "dept_art_roi", "high_roi", "🖼️", "Obrazy HueForge, Litofany & Ściana", "HueForge, Lithophanes & Wall Art", "hueforge wall art coaster", "lithophane frame wall art", "Wielowarstwowe obrazy filamentowe, ramki podświetlanych zdjęć i heksagony", "Layer-painted HueForge plaques, backlit lithophane frames & geometric wall art", "PLA"),
    ("gifts_occasions", "dept_art_roi", "high_roi", "🎁", "Prezenty, Podstawki & Gadżety Biurowe", "Personalized Gifts & Desk Decor", "gift box coaster bookmark", "desk nameplate business card", "Zestawy podkładek pod kubek, zakładki do książek, wizytowniki i róże 3D", "Coaster sets with holder, feather bookmarks, business card stands & 3D roses", "PLA"),
    ("sculptures_busts", "dept_art_roi", "flexi_art", "🗿", "Rzeźby Low-Poly & Sztuka Kinetyczna", "Low-Poly Sculptures & Kinetic Art", "low poly animal sculpture art", "voronoi statue kinetic", "Nowoczesne figurki geometryczne zwierząt, balansujące rzeźby i stojaki na biżuterię", "Geometric low-poly animals, tensegrity tables & jewelry tree stands", "PLA"),
    ("holiday_seasonal", "dept_art_roi", "high_roi", "🎄", "Dekoracje Sezonowe & Świąteczne", "Seasonal & Holiday Decor", "holiday ornament lantern decor", "christmas easter halloween 3d", "Bombki wielokolorowe, lampiony LED, ozdoby wielkanocne i jesienne dynie", "Multicolor ornaments, tea-light LED lanterns & festive seasonal table decor", "PLA"),

    # 8. Edukacja, Muzea & Kalibracja (6)
    ("calib", "dept_edu_calib", "calibration_pro", "📏", "Kalibracja, Tolerancje & Testy Tortur", "Calibration & 0.1mm Torture Tests", "calibration tolerance test", "clearance overhang test", "Testy luzów 0.05–0.3 mm, wieże temperatur, próbniki kolorów filamentu Swatch", "0.05–0.3mm clearance gauges, overhang benchmarks & filament color swatches", "PLA"),
    ("mech", "dept_edu_calib", "mechanical", "⚙️", "Przekładnie, Zębatki & Kinematyka", "Planetary Gears & Mechanisms", "planetary gear mechanism", "mechanical gear demo", "Przekładnie planetarne, ślimakowe, dyferencjały samochodowe i modele pokazowe", "Planetary, worm & differential gearboxes demonstrating mechanical ratios", "PLA"),
    ("compliant_mech", "dept_edu_calib", "mechanical", "🧬", "Mechanizmy Podatne (Compliant)", "Compliant & Bistable Mechanisms", "compliant mechanism bistable", "compliant pliers latch", "Jednoczęściowe szczypce, przełączniki bistabilne i sprężyny polimerowe bez osi", "Monolithic pliers, bistable snap switches & flexures with zero assembly", "PETG"),
    ("science_stem", "dept_edu_calib", "calibration_pro", "🔬", "Nauka STEM, Fizyka & Matematyka", "STEM, Physics & Math Models", "tensegrity physics stem model", "klein bottle fractal math", "Stoliki Tensegrity (pozorna lewitacja), wstęga Möbiusa, DNA i modele anatomiczne", "Floating tensegrity structures, Oloids, DNA helices & anatomical models", "PLA"),
    ("museum_fossils", "dept_edu_calib", "kit_cards_models", "🦖", "Muzea, Skamieniałości & Dinozaury", "Museum Scans & Dinosaur Fossils", "t-rex skull fossil museum", "smithsonian artifact dinosaur", "Czaszki T-Rexa, trylobity, popiersia antyczne i zabytki ze zbiorów Smithsonian", "T-Rex skulls, fossils, classical busts & museum scan reproductions", "PLA"),
    ("music_acoustic", "dept_edu_calib", "edc_fidgets", "🎸", "Muzyka, Akustyka & Instrumenty", "Music, Picks & Acoustic Amps", "guitar pick holder kazoo ocarina", "passive phone speaker stand", "Okaryny nastrojone akustycznie, kazoo, kostki gitarowe, kapodastry i wzmacniacze", "Tuned 12-hole ocarinas, kazoos, guitar pick holders & passive phone horns", "PLA"),
]


def get_departments_localized(lang: str = "pl") -> list[dict[str, str]]:
    is_pl = (lang or "pl").strip().lower().startswith("pl")
    return [
        {
            "id": d["id"],
            "icon": d["icon"],
            "label": d["label_pl"] if is_pl else d["label_en"],
            "label_pl": d["label_pl"],
            "label_en": d["label_en"],
        }
        for d in DEPARTMENTS_8
    ]


def get_categories_48_localized(lang: str = "pl", include_hot: bool = False) -> list[dict[str, Any]]:
    is_pl = (lang or "pl").strip().lower().startswith("pl")
    out: list[dict[str, Any]] = []
    if include_hot:
        out.append(
            {
                "id": "hot",
                "dept_id": "all",
                "theme": "printer_mods",
                "icon": "🔥",
                "label": "🔥 Gorące Trendy & TOP (100+)" if is_pl else "🔥 Hot Trending & All-Time TOP",
                "label_pl": "🔥 Gorące Trendy & TOP (100+)",
                "label_en": "🔥 Hot Trending & All-Time TOP",
                "mw_q": "",
                "pr_q": "trending gadget",
                "desc": "Najpopularniejsze viralowe projekty i hity wszech czasów z 6 baz 3D" if is_pl else "Most popular viral designs and all-time hits across 6 3D platforms",
                "pref_mat": "PLA",
            }
        )
    for cid, dept_id, theme_id, icon, lpl, len_s, mw_q, pr_q, dpl, den, pmat in _CAT_SPECS:
        dept = DEPT_BY_ID[dept_id]
        out.append(
            {
                "id": cid,
                "dept_id": dept_id,
                "dept_label": dept["label_pl"] if is_pl else dept["label_en"],
                "dept_icon": dept["icon"],
                "theme": theme_id,
                "icon": icon,
                "label": f"{icon} {lpl if is_pl else len_s}",
                "short_label": lpl if is_pl else len_s,
                "label_pl": f"{icon} {lpl}",
                "label_en": f"{icon} {len_s}",
                "mw_q": mw_q,
                "pr_q": pr_q,
                "desc": dpl if is_pl else den,
                "desc_pl": dpl,
                "desc_en": den,
                "pref_mat": pmat,
            }
        )
    return out


CATEGORIES_48: list[dict[str, Any]] = get_categories_48_localized("pl", include_hot=False)
DISCOVER_CATEGORIES_ALL: list[dict[str, Any]] = get_categories_48_localized("pl", include_hot=True)
CATEGORY_BY_ID: dict[str, dict[str, Any]] = {c["id"]: c for c in DISCOVER_CATEGORIES_ALL}

# ==============================================================================
# 3. 264 CURATED PROVEN 3D BLUEPRINTS (5-6 PER CATEGORY × 48 CATEGORIES = 264)
# Compact tuple per blueprint:
#   (cat_id, title_pl, title_en, grams, mins, mat, xp, query, why_pl, why_en, flags_str)
#   flags_str letters: 'S'=no_supports, 'H'=no_hardware, 'M'=multicolor, 'V'=vase_mode
# ==============================================================================

_RAW_BLUEPRINTS: list[tuple[str, str, str, int, int, str, int, str, str, str, str]] = [
    # --- 1. a1mini (6) ---
    ("a1mini", "Odrzutnik i Kosz Poop Deflector A1 / A1 Mini", "A1 / A1 Mini Poop Deflector & Bin", 48, 75, "PLA", 110, "bambu a1 mini poop deflector bin", "Koniec z kulkami filamentu za biurkiem podczas zmian kolorów.", "Stops purged filament from flying behind your desk.", "SH"),
    ("a1mini", "Bezpieczny Skrobak Stołu PEI na Wymienne Ostrza", "Safe PEI Bed Scraper Grip", 22, 32, "PLA", 85, "bambu bed scraper print", "Zdejmuje pierwszą warstwę bez rysowania powłoki PEI.", "Removes brims and purge lines without scratching PEI.", "SH"),
    ("a1mini", "Prowadnica Rurek PTFE nad Głowicą Extrudera", "Extruder PTFE Tube Strain Relief", 9, 18, "PETG", 80, "bambu a1 mini ptfe guide clip", "Zapobiega załamywaniu rurek PTFE i błędom cofania AMS.", "Prevents PTFE kinking and AMS feed errors.", "SH"),
    ("a1mini", "Osłona Wentylatora Płyty i Gniazda Karty MicroSD", "Mainboard Dust Cover & SD Guide", 16, 28, "PLA", 85, "bambu a1 mini dust cover sd", "Chroni elektronikę przed drobinami filamentu.", "Protects vents and guides MicroSD insertion.", "SH"),
    ("a1mini", "Uchwyt Smarownicy Śruby Trapezowej Osi Z", "Z-Axis Leadscrew Grease Applicator", 14, 24, "PETG", 90, "bambu leadscrew lube tool", "Równomiernie nakłada smar bez brudzenia rąk.", "Applies grease cleanly to Z/Y rails in seconds.", "SH"),
    ("a1mini", "Boczna Kieszeń Narzędziowa na Ramę Drukarki", "Side Frame Hex & Cutter Caddy", 42, 68, "PLA", 105, "bambu a1 mini tool holder mount", "Klucze imbusowe, cążki i igła zawsze przy drukarce.", "Keeps hex keys, flush cutters, and scraper mounted on frame.", "SH"),

    # --- 2. ams_mods (6) ---
    ("ams_mods", "Koszyk na Silikagel w Środek Szpuli (Desiccant Pod)", "Spool Core Silica Desiccant Pod", 32, 52, "PETG", 115, "spool core desiccant container", "Utrzymuje szpulę suchą i obciąża lekkie końcówki.", "Absorbs moisture inside spool core & adds weight.", "SH"),
    ("ams_mods", "Pierścień Adaptera Szpul Tekturowych 200 mm", "Cardboard Spool Rim Adapter Ring", 26, 38, "PLA", 95, "cardboard spool adapter ring bambu", "Chroni rolki przed pyłem z krawędzi tektury.", "Eliminates cardboard dust and Improves AMS traction.", "SH"),
    ("ams_mods", "Klips Filamentu 1.75 mm Montowany w Rancie (Zero-Tangling)", "Zero-Tangle Spool Rim Filament Clip", 3, 9, "PETG", 65, "filament clip 1.75 spool", "Koniec ze splątanym końcem drutu przy przechowywaniu.", "Secures loose filament end in 9 minutes using 3g.", "SH"),
    ("ams_mods", "Klucz Odłączania Rurek Złączek PTFE (Disconnect Tool)", "PTFE Hub Quick-Release Tool", 7, 14, "PETG", 75, "bambu ptfe disconnect tool", "Bezpieczne wypinanie rurek z huba 4-w-1 bez łamania paznokci.", "Releases PTFE collets effortlessly without damage.", "SH"),
    ("ams_mods", "Górny Uchwyt Montażowy AMS Lite (Top Mount Bracket)", "AMS Lite Space-Saving Top Mount", 165, 220, "PETG", 190, "ams lite top mount bracket", "Oszczędza połowę miejsca na blacie roboczym!", "Saves 50% desk footprint by mounting AMS cleanly.", "S"),
    ("ams_mods", "Ramka Higrometru Cyfrowego 45×26 mm do Dryboxa", "Drybox Mini Hygrometer Bezel Mount", 11, 20, "PLA", 80, "mini hygrometer mount drybox", "Kontrola wilgotności %RH w pojemniku na szpule.", "Clean snap-in holder for standard LCD hygrometers.", "SH"),

    # --- 3. gridfinity (6) ---
    ("gridfinity", "Płytka Bazowa Gridfinity 4×4 Ultralekka (Click-Lock)", "Gridfinity 4×4 Ultralight Baseplate", 38, 55, "PLA", 100, "gridfinity ultralight baseplate 4x4", "Fundament porządku w każdej szufladzie warsztatowej.", "Snap-together foundation for modular drawer storage.", "SH"),
    ("gridfinity", "Pojemnik Gridfinity 1×2 z Rampą na Drobne Śrubki", "Gridfinity 1×2 Scoop Bin with Label", 28, 42, "PLA", 90, "gridfinity bin scoop label", "Zaokrąglone dno ułatwia wyjmowanie najmniejszych nakrętek M2/M3.", "Curved finger scoop makes grabbing tiny M2/M3 parts easy.", "SH"),
    ("gridfinity", "Stojak Gridfinity na Suwmiarkę Cyfrową 150 mm", "Gridfinity 150mm Digital Caliper Cradle", 46, 68, "PLA", 110, "gridfinity caliper holder", "Chroni szczęki pomiarowe najwspanialszego narzędzia twórcy 3D.", "Dedicated padded cradle for your digital calipers.", "SH"),
    ("gridfinity", "Moduł Gridfinity na 36 Bitów Sześciokątnych 1/4\"", "Gridfinity 36-Slot Hex Bit Holder", 36, 54, "PLA", 105, "gridfinity hex bit holder", "Wszystkie końcówki PH, PZ, Torx i Imbus w równych rzędach.", "Holds 36 standard 1/4-inch screwdriver bits upright.", "SH"),
    ("gridfinity", "Stojak Gridfinity na Klej CA, Izopropanol i Taśmę", "Gridfinity Glue, IPA & Tape Caddy", 58, 85, "PLA", 115, "gridfinity glue bottle holder", "Koniec z przewróconymi buteleczkami kleju cyjanoakrylowego.", "Prevents superglue and IPA bottles from tipping over.", "SH"),
    ("gridfinity", "Pojemnik Gridfinity na Dysze Hotendy Bambu Lab", "Gridfinity Bambu Hotend & Nozzle Bin", 34, 50, "PLA", 110, "gridfinity bambu nozzle hotend", "Osobne gniazda dla dysz 0.2, 0.4, 0.6 i 0.8 mm.", "Custom-molded slots for 0.2/0.4/0.6/0.8mm hotends.", "SH"),

    # --- 4. skadis (5) ---
    ("skadis", "Zestaw Uniwersalnych Haczyków T-Clip IKEA Skadis", "IKEA Skadis T-Clip Hook Assortment", 24, 38, "PETG", 95, "ikea skadis t-clip hook set", "Sztywne mocowanie przekręcane o 90° bez wypadania z tablicy.", "Twist-lock T-clips hold firmly without wobbling.", "SH"),
    ("skadis", "Wieszak Skadis na 6 Wkrętaków Precyzyjnych", "Skadis 6-Slot Precision Screwdriver Rack", 35, 52, "PLA", 100, "skadis screwdriver holder", "Błyskawiczny dostęp do śrubokrętów nad blatem.", "Keeps precision drivers organized at eye level.", "SH"),
    ("skadis", "Uchwyt Skadis na Szczypce Boczne i Kombinerki", "Skadis Flush Cutter & Pliers Holster", 30, 45, "PETG", 100, "skadis pliers cutter holder", "Idealnie wyprofilowany pod cążki modelarskie 170.", "Angled slots for side cutters and needle-nose pliers.", "SH"),
    ("skadis", "Półka Skadis na Rolki Taśmy Malarskiej i Kaptonowej", "Skadis Tape Roll Dispenser Bar", 44, 65, "PETG", 110, "skadis tape holder dispenser", "Wygodne odwijanie taśm jedną ręką.", "Holds multiple rolls of masking, VHB, and Kapton tape.", "SH"),
    ("skadis", "Koszyk Skadis na Puszki Spray / IPA / Kontakt", "Skadis Aerosol & IPA Bottle Holder", 68, 98, "PETG", 125, "skadis spray can bottle holder", "Wytrzymały kosz na chemię warsztatową i sprężone powietrze.", "Heavy-duty ring basket for IPA sprays and air dusters.", "SH"),

    # --- 5. rugged_boxes (6) ---
    ("rugged_boxes", "Pancerna Skrzynka Zatrzaskowa na Śruby M2/M3/M4", "Rugged Snap-Latch M3 Hardware Case", 135, 195, "PETG", 180, "parametric rugged box organizer", "Szczelna walizeczka z przegródkami, które nie mieszają zawartości.", "Flush lid ribs prevent small screws migrating between compartments.", "S"),
    ("rugged_boxes", "Kieszonkowe Etui Pancerne na 12 Kart SD i MicroSD", "Rugged 12-Slot SD & MicroSD Vault", 38, 56, "PETG", 115, "rugged sd microsd card case", "Chroni karty z projektami 3D i zdjęciami przed złamaniem.", "Crushproof pocket case with snap latch.", "SH"),
    ("rugged_boxes", "Walizka Serwisowa na Części Zamienne Drukarki 3D", "3D Printer Spare Parts Rugged Chest", 155, 215, "PETG", 190, "bambu spare parts rugged box", "Miejsce na nożyki, termistory, skarpety silikonowe i smary.", "Stores spare cutters, silicone socks, wipers & grease.", "S"),
    ("rugged_boxes", "Wodoszczelny Pojemnik z Uszczelką TPU na Drobiazgi", "Gasket-Sealed Waterproof Stash Box", 82, 120, "PETG", 150, "waterproof rugged box gasket", "Rowek pod uszczelkę z filamentu 1.75 mm lub TPU.", "Uses a 1.75mm filament strand as an O-ring seal!", "SH"),
    ("rugged_boxes", "Pudełko Print-in-Place z Zawiasem Bez Śrub", "Hardware-Free Print-in-Place Latch Box", 64, 92, "PLA", 135, "print in place hinged latch box", "Wychodzi ze stołu w 100% złożone i gotowe do zamknięcia.", "Prints fully assembled in one piece — zero M3 pins needed.", "SH"),
    ("rugged_boxes", "Kasetka na Wkładki Gwintowane Mosiądz (Heat-Set Inserts)", "Heat-Set Brass Insert Assortment Case", 72, 105, "PLA", 130, "heat set insert storage box", "Podpisane gniazda M2, M2.5, M3, M4 i M5.", "Embossed size labels for M2–M5 brass inserts.", "SHM"),

    # --- 6. hand_tools (5) ---
    ("hand_tools", "Wytrzymały Ścisk Stolarski C-Clamp z Radełkowaną Śrubą", "Heavy-Duty 3D Printed C-Clamp", 46, 72, "PETG", 130, "heavy duty g clamp 3d print", "Ruchoma stopka dociskowa do klejenia wydruków wieloczęściowych.", "Swivel pad holds glued parts firmly without marring.", "SH"),
    ("hand_tools", "Kątownik Montażowy 90° do Klejenia Skrzynek", "90-Degree Corner Clamping Square", 52, 78, "PETG", 120, "90 degree corner clamp square", "Gwarantuje idealny kąt prosty podczas montażu obudów.", "Locks panels at an exact 90° right angle.", "SH"),
    ("hand_tools", "Uchwyt do Papieru Ściernego z Napinaczem Klinowym", "Wedge-Lock Sanding Block Tool", 44, 65, "PLA", 115, "sanding block holder wedge", "Wygodne szlifowanie wydruków bez zmęczenia palców.", "Uses standard sandpaper strips with quick-tension wedge.", "SH"),
    ("hand_tools", "Przymiar Średnicy Śrub i Nakrętek Metrycznych M2–M10", "Metric Bolt & Nut Sizer Gauge M2–M10", 26, 40, "PLA", 105, "metric screw bolt gauge m2 m10", "W sekundę rozpoznasz długość i gwint każdej śrubki z szuflady.", "Instantly measures thread diameter and length.", "SHM"),
    ("hand_tools", "Odciąg Pyłu pod Wiertło przy Wierceniu w Ścianie", "Wall Drill Dust Collector Funnel", 34, 52, "PETG", 110, "drill dust collector catcher", "Przywiera do ściany i łapie cały urobek podczas wiercenia pod kołek.", "Catches drywall dust right beneath the drill bit.", "SH"),

    # --- 7. gaming_stands (6) ---
    ("gaming_stands", "Podwójny Stojak na Pady PS5 DualSense / Xbox", "Dual PS5 / Xbox Controller Tower", 92, 135, "PLA", 140, "dual controller stand ps5 xbox", "Stabilna ekspozycja kontrolerów na biurku lub przy TV.", "Balanced low-center-of-gravity stand for two gamepads.", "SH"),
    ("gaming_stands", "Klamra Podbiurkowa na Słuchawki z Prowadnicą Kabla", "Under-Desk Clamp Headphone Hanger", 54, 82, "PETG", 125, "under desk headphone clamp mount", "Zwalnia miejsce na biurku bez wiercenia ani taśmy klejącej.", "Screw-clamp design grips desks 15–42mm thick.", "SH"),
    ("gaming_stands", "Stacja Dokująca Steam Deck / ROG Ally z Przelotem USB-C", "Steam Deck / Handheld Cooling Stand", 68, 98, "PLA", 130, "steam deck dock stand", "Utrzymuje konsolę pod idealnym kątem z odsłoniętym wlotem powietrza.", "Keeps rear intake vents unobstructed while charging.", "SH"),
    ("gaming_stands", "Uchwyt na 12 Kartridży i Kart Gier Nintendo Switch", "Switch Game Cartridge Cube Case", 36, 55, "PLA", 110, "nintendo switch game card holder", "Kompaktowa kostka zatrzaskowa na gry w podróży.", "Snap-fit pocket cube protecting 12 game cards.", "SH"),
    ("gaming_stands", "Stojak Nabiurkowy na Słuchawki o Strukturze plastra miodu", "Honeycomb Desktop Headset Stand", 115, 165, "PLA", 150, "honeycomb headphone stand desk", "Szeroki łuk nie odkształca miękkiej gąbki pałąka słuchawek.", "Wide contoured arch preserves headband padding.", "SH"),
    ("gaming_stands", "Uchwyt Ścienny pod Gogle VR i Dwa Kontrolery", "VR Headset & Touch Controller Wall Mount", 88, 128, "PETG", 145, "quest 3 vr wall mount stand", "Chroni soczewki VR przed kurzem i światłem słonecznym.", "Shields VR lenses while organizing both controllers.", "SH"),

    # --- 8. cable_mgmt (5) ---
    ("cable_mgmt", "Magnetyczny Organizer 5 Przewodów USB na Krawędź Biurka", "Desk-Edge 5-Cable Clip Holder", 18, 28, "PLA", 85, "desk cable clip organizer usb", "Kable ładowania już nigdy nie spadną za tylną krawędź blatu.", "Stops charging cables sliding behind your desk.", "SH"),
    ("cable_mgmt", "Kieszonkowy Zwijacz Przewodu USB-C Print-in-Place", "Rotary Pocket USB-C Cable Winder", 24, 38, "PLA", 105, "rotary cable winder print in place", "Obrotowy bębenek zwija 1-metrowy przewód w 3 sekundy.", "Twists a 1m charging cord neatly into your backpack.", "SH"),
    ("cable_mgmt", "Koszyk Podbiurkowy na Listwę Zasilającą i Zasilacz", "Under-Desk Power Strip Tray Bracket", 76, 110, "PETG", 130, "under desk power strip holder", "Ukrywa plątaninę kabli zasilających pod blatem.", "Lifts power bricks and surge protectors off the floor.", "SH"),
    ("cable_mgmt", "Etykiety Oznacznikowe na Kable HDMI / LAN / Zasilanie", "Snap-On Cable ID Tag Clips (Set of 8)", 10, 18, "PLA", 75, "cable label tag clip set", "Koniec ze zgadywaniem, która wtyczka w listwie jest od monitora.", "Color-code every cord behind your PC and TV.", "SHM"),
    ("cable_mgmt", "Osłona Przeciwzgięciowa Wtyczki Ładowarki USB-C", "USB-C Strain Relief Saver Clip", 4, 10, "TPU", 75, "usb c cable protector saver", "Idealny wydruk na 4 gramy elastycznego TPU!", "Uses just 4g of TPU to double charger cable lifespan.", "SH"),

    # --- 9. keyboards_pc (6) ---
    ("keyboards_pc", "Pionowy Stojak Regulowany na Dwa Laptopy", "Dual Vertical Laptop Desk Dock", 96, 140, "PETG", 145, "vertical laptop stand adjustable", "Ustawia zamknięty laptop pionowo i odzyskuje 80% miejsca.", "Holds MacBook/ThinkPad vertically for clean clamshell mode.", "SH"),
    ("keyboards_pc", "Ekspozytor Schodkowy na 2 Klawiatury Mechaniczne", "2-Tier Mechanical Keyboard Display Stand", 78, 115, "PLA", 130, "mechanical keyboard display stand", "Stabilny stojak dla kolekcjonerów customowych klawiatur.", "Showcases custom keyboards cleanly on shelves.", "SH"),
    ("keyboards_pc", "Stacja Smarowania 24 Przełączników Mechanicznych MX", "24-Switch Lubing & Opener Station", 48, 72, "PLA", 120, "cherry mx switch lubing station", "Zintegrowany otwieracz switchy + gniazda na sprężynki i stem.", "Built-in switch opener plus stem and spring wells.", "SH"),
    ("keyboards_pc", "Uchwyt Smartfona jako Kamery Internetowej na Monitor", "Monitor Continuity Camera Phone Mount", 22, 34, "PETG", 95, "monitor phone webcam mount", "Zamienia aparat telefonu w kamerę 4K do wideokonferencji.", "Clips gently onto flat or curved monitors.", "SH"),
    ("keyboards_pc", "Podstawka Chłodząca pod Mac Mini / Mini-PC", "Elevated Airflow Stand for Mini-PC", 52, 78, "PLA", 115, "mac mini nuc cooling stand", "Poprawia obieg powietrza i daje dostęp do przycisków.", "Raises compact PCs 25mm for cooler intake airflow.", "SH"),
    ("keyboards_pc", "Przepust Kablowy w Blacie Biurka 60 mm z Przesłoną", "60mm Desk Cable Grommet Cover", 20, 32, "PLA", 90, "60mm desk cable grommet", "Estetyczne wykończenie otworu na przewody monitora i myszy.", "Drop-in replacement for missing office desk grommets.", "SH"),

    # --- 10. esp32_iot (5) ---
    ("esp32_iot", "Wentylowana Obudowa Zatrzaskowa ESP32-WROOM USB-C", "Snap-Fit Ventilated ESP32 DevKit Case", 20, 32, "PETG", 110, "esp32 devkit snap fit case", "Montaż płytki na wcisk z wycięciem pod antenę Wi-Fi.", "Tool-less snap case with Wi-Fi antenna window.", "SH"),
    ("esp32_iot", "Przegubowy Uchwyt Ścienny pod Czujnik Obecności mmWave", "Ball-Joint Wall Mount for mmWave Sensor", 26, 42, "PLA", 115, "ld2410 mmwave sensor ball mount", "Pozwala wycelować radar obecności dokładnie w strefę biurka.", "360° swivel aims LD2410/Everything Presence sensors.", "SH"),
    ("esp32_iot", "Obudowa Kontrolera Taśm Adresowalnych WLED + Wago", "WLED ESP32 Controller Box with Wago Slots", 44, 68, "PETG", 130, "wled esp32 wago enclosure", "Bezpieczne gniazda na złączki Wago 221 i przewód zasilający.", "Holds ESP32 and three Wago 221 lever nuts cleanly.", "SH"),
    ("esp32_iot", "Osłona Zewnętrzna Stevenson Screen na Czujnik Pogody", "Mini Stevenson Screen Weather Shield", 58, 90, "ASA", 145, "stevenson screen zigbee temperature", "Chroni czujnik BME280 / Aqara przed słońcem i deszczem.", "Louvered radiation shield for accurate outdoor readings.", "SH"),
    ("esp32_iot", "Uchwyt na Szynę DIN 35 mm pod Moduły przekaźników i Shelly", "35mm DIN Rail Clip Bracket for IoT Relays", 16, 26, "PETG", 105, "shelly din rail mount bracket", "Porządek w rozdzielnicy automatyki domowej.", "Snaps smart relays directly onto standard 35mm DIN rails.", "SH"),

    # --- 11. rpi_homelab (5) ---
    ("rpi_homelab", "Obudowa Raspberry Pi 5 z Kanałem pod Aktywny Cooler", "Raspberry Pi 5 Case for Active Cooler", 42, 65, "PETG", 130, "raspberry pi 5 active cooler case", "Pełny dostęp do GPIO, HDMI i złącza taśmy PCIe/NVMe.", "Engineered around the official RPi 5 blower heatsink.", "SH"),
    ("rpi_homelab", "Sanki Adaptera 2× Dysk SSD 2.5\" w Zatoce 3.5\"", "Dual 2.5\" SSD to 3.5\" Drive Bay Caddy", 34, 52, "PETG", 115, "dual 2.5 ssd to 3.5 bracket", "Błyskawiczny montaż dysków SSD w obudowie PC lub NAS.", "Mounts two SATA SSDs in one standard desktop bay.", "SH"),
    ("rpi_homelab", "Uchwyt Ścienny pod Switch Sieciowy Gigabit 5/8-Port", "Network Switch Wall & Under-Desk Bracket", 38, 58, "PETG", 115, "tp-link netgear switch wall mount", "Wsuwane uszy pod popularne switche TP-Link / Netgear / UniFi.", "Slide-in brackets keep network switches tidy.", "SH"),
    ("rpi_homelab", "Półka Modułowa Mini-Rack 10 Cali (Homelab)", "10-Inch Mini-Rack Vented Shelf", 95, 140, "PETG", 160, "10 inch mini rack shelf", "Idealna pod domowy klaster Home Assistant, Pi-hole i modem.", "Fits standard 10\" SOHO network racks.", "SH"),
    ("rpi_homelab", "Klucz Wypinania Wtyczek RJ45 w Ciasnych Patchpanelach", "RJ45 Patch Cable Release Tool", 12, 20, "PETG", 85, "rj45 clip release tool network", "Ratuje palce przy przepinaniu przewodów krosowych.", "Depresses recessed RJ45 boots in dense switches.", "SH"),

    # --- 12. batteries_solder (6) ---
    ("batteries_solder", "Podajnik Grawitacyjny na 20 Baterii AA i AAA", "Gravity-Fed AA & AAA Battery Dispenser", 86, 128, "PLA", 140, "aa aaa battery dispenser FIFO", "Zasada FIFO: wkładasz naładowane od góry, pobierasz od dołu.", "First-in first-out ramp rotates rechargeable cells.", "SH"),
    ("batteries_solder", "Kasetka Bezpieczna na 4 Ogniwa Li-Ion 18650 / 21700", "4-Cell 18650 Li-Ion Protective Case", 36, 54, "PETG", 115, "18650 battery case 4x", "Izoluje bieguny akumulatorów w plecaku i szufladzie.", "Prevents accidental short circuits during transport.", "SH"),
    ("batteries_solder", "Podstawka Lutownicza z Grzebieniem Przytrzymującym Przewody", "Soldering Wire Alignment Comb Clamp", 22, 34, "PETG", 110, "soldering wire holder clamp", "Trzyma dwa pobielone przewody naprzeciw siebie podczas lutowania!", "Holds wires steady face-to-face for clean solder joints.", "SH"),
    ("batteries_solder", "Podajnik Szpulki Cyny Lutowniczej z Prowadnicą", "Solder Spool Stand & Feeder Reel", 48, 72, "PLA", 115, "solder wire spool dispenser stand", "Płynne wysuwanie cyny bez przewracania rolki na biurku.", "Weighted base feeds solder smoothly one-handed.", "SH"),
    ("batteries_solder", "Stojak Kątowy 45° na Multimetr Cyfrowy i Sondy", "45° Bench Multimeter Stand with Probe Clips", 64, 95, "PLA", 125, "multimeter stand probe holder", "Czytelny ekran miernika i uporządkowane przewody pomiarowe.", "Tilts LCD screen for glare-free bench readings.", "SH"),
    ("batteries_solder", "Pudełko z Przegrodami na Rezystory i Moduły Arduino", "SMD & Through-Hole Component Tray", 40, 60, "PLA", 105, "electronics component tray organizer", "Zaokrąglone przegródki do pracy pęsetą podczas prototypowania.", "Curved ESD-friendly wells for tweezers during assembly.", "SH"),

    # --- 13. auto (6) ---
    ("auto", "Grawitacyjny Uchwyt na Telefon w Kratkę Nawiewu Auta", "Gravity Car Air Vent Phone Holder", 44, 68, "PETG", 135, "gravity car phone mount vent", "Zaciska ramiona pod ciężarem telefonu — drukuj koniecznie z PETG/ASA!", "Auto-clamps under phone weight — print in heat-resistant PETG!", "SH"),
    ("auto", "Adapter Uchwytu na Kubek (Cupholder Expander BMW / Auto)", "Car Cupholder Adapter & Coin Insert", 58, 88, "PETG", 140, "bmw car cupholder adapter insert", "Stabilizuje puszki 250 ml i kubki termiczne na zakrętach.", "Eliminates rattle for slim cans and travel mugs.", "SH"),
    ("auto", "Wieszak na Zakupy Montowany na Pręty Zagłówka Fotela", "Car Headrest Grocery Bag Hook", 22, 34, "PETG", 110, "car headrest bag hook", "Siateczki z zakupami nie rozsypują się po całym bagażniku.", "Snaps onto headrest posts in 2 seconds without removing headrest.", "SH"),
    ("auto", "Klips na Okulary Przeciwsłoneczne i Kartę Parkingową na Osłonę", "Sun Visor Sunglasses & Ticket Clip", 16, 26, "PETG", 95, "car sun visor sunglasses clip", "Obsługa jedną ręką bez zasłaniania widoczności.", "Holds glasses and parking passes securely on sun visor.", "SH"),
    ("auto", "Organizer Konsoli Środkowej / Popielniczki (Seria BMW)", "Center Console Coin & Key Tray Insert", 64, 95, "PETG", 145, "bmw e46 console organizer tray", "Zamienia nieużywaną wnękę w nowoczesny schowek na klucze i USB.", "Replaces worn console inserts with clean modular storage.", "SH"),
    ("auto", "Uchwyt Ścienny Garażowy na Wtyczkę Ładowarki EV Typ 2", "EV Type 2 Charger Holster & Cable Hook", 98, 145, "PETG", 165, "type 2 ev charger wall holster", "Chroni styki wtyczki Type 2 przed kurzem i uderzeniem.", "Locks Type 2 plug nozzle cleanly on garage wall.", "SH"),

    # --- 14. garage_service (5) ---
    ("garage_service", "Zestaw Spinek Tapicerki Samochodowej 6/8/10 mm", "Automotive Trim Push-Clip Assortment", 14, 24, "PETG", 115, "car trim push rivet clip kit", "Ratuje sytuację, gdy fabryczna spinka nadkola pęknie przy demontażu!", "Replaces snapped bumper and door panel clips immediately.", "SH"),
    ("garage_service", "Lejek z Gwintem do Płynu Spryskiwaczy i Oleju Silnikowego", "Threaded Spill-Free Washer & Oil Funnel", 38, 58, "PETG", 125, "car washer fluid funnel threaded", "Wkręcany bezpośrednio w szyjkę wlewu — wolne obie ręce!", "Threads onto filler neck so zero fluid spills on engine bay.", "SHV"),
    ("garage_service", "Klin Pod Koła / Najazd Kontrolny Modelarski Warsztatowy", "Garage Tire Valve Cap & Core Tool Set", 12, 20, "PETG", 90, "tire valve stem cap tool", "Nakrętki zaworów + kluczyk wkładki Schrader.", "Custom knurled valve caps with integrated core tool.", "SH"),
    ("garage_service", "Wieszak Ścienny na 5 Pędzli Detailingowych i Butelki", "Auto Detailing Brush & Spray Bottle Rack", 74, 110, "PETG", 140, "detailing brush bottle wall rack", "Porządek w strefie mycia i pielęgnacji samochodu.", "Hangs 5 detailing brushes and 3 trigger bottles.", "SH"),
    ("garage_service", "Magnetyczna Tacka Warsztatowa na Śruby przy Naprawie", "Magnetic Mechanic Parts Bowl (Insert Slot)", 48, 70, "PETG", 120, "magnetic parts tray mechanic", "Kieszeń na magnes z odzysku utrzymuje śruby nawet pionowo na błotniku.", "Recessed magnet pocket keeps nuts stuck during repairs.", "SH"),

    # --- 15. cycling (6) ---
    ("cycling", "Ukryty Uchwyt Lokalizatora AirTag pod Siodełko Roweru", "Stealth Under-Saddle AirTag Bike Mount", 18, 28, "PETG", 120, "bicycle saddle airtag stealth mount", "Niewidoczny antykradzieżowy schowek montowany do prętów siodła.", "Hides tracker cleanly between standard 7mm saddle rails.", "S"),
    ("cycling", "Ulubiony Koszyk na Bidon Rowerowy Boczne Wkładanie", "Side-Load Flex Bicycle Bottle Cage", 36, 56, "PETG", 130, "side load bicycle bottle cage", "Wygodne wyjmowanie bidonu nawet w małych ramach full-suspension.", "PETG flex grips standard 74mm cycling bottles tightly.", "SH"),
    ("cycling", "Adapter Montażowy Licznika Garmin / Wahoo na Mostek", "Garmin Quarter-Turn Stem & Out-Front Mount", 22, 35, "PETG", 125, "garmin quarter turn bike mount", "Pewny zatrzask ćwierćobrotowy pod komputer rowerowy lub lampkę.", "Crisp quarter-turn lock for GPS computers.", "S"),
    ("cycling", "Stojak Podłogowy pod Tylną Oś / Korbowód Roweru", "Portable Bicycle Crank & Axle Stand", 110, 160, "PETG", 155, "bicycle stand portable crank", "Stabilne parkowanie i regulacja przerzutek bez opierania o ścianę.", "Holds road or MTB upright for quick chain lubing.", "SH"),
    ("cycling", "Haczyk na Torbę i Kask na Kierownicę Hulajnogi Elektrycznej", "E-Scooter Stem Bag & Helmet Hook", 20, 32, "PETG", 105, "electric scooter bag hook xiaomi", "Wytrzymały zaczep na codzienne dojazdy po mieście.", "Clamps securely around scooter stem tubes.", "S"),
    ("cycling", "Przymiar Zużycia Łańcucha Rowerowego 0.5% / 0.75%", "Bicycle Chain Wear Checker Gauge", 14, 22, "PETG", 100, "bicycle chain wear gauge 3d", "Sprawdź w 5 sekund, kiedy wymienić łańcuch zanim zużyje kasetę.", "Quickly checks 0.5% and 0.75% chain stretch.", "SH"),

    # --- 16. photo_gopro (5) ---
    ("photo_gopro", "Szybkozłączka Statywowa w Standardzie Arca-Swiss 38 mm", "38mm Arca-Swiss Tripod Quick Plate", 16, 26, "PETG", 105, "arca swiss quick release plate", "Pasuje do głowic fotograficznych i uchwytów plecakowych.", "Fits standard 38mm Arca-Swiss ballheads.", "S"),
    ("photo_gopro", "Zacisk Biurkowy i Rurowy pod Kamerę Sportową GoPro", "GoPro Desk & Handlebar Clamp Rig", 48, 74, "PETG", 130, "gopro clamp mount print in place", "Idealny do ujęć poklatkowych (timelapse) z druku 3D!", "Clamps right onto printer desk for crisp 3D print timelapses!", "SH"),
    ("photo_gopro", "Uchwyt Dekielka Obiektywu na Pasek Aparatu (52–77 mm)", "Camera Strap Lens Cap Keeper Buckle", 12, 20, "PLA", 95, "camera lens cap strap holder", "Koniec z gubieniem dekielka w kieszeniach podczas pleneru.", "Slides onto 38mm camera straps and snaps lens caps in place.", "SH"),
    ("photo_gopro", "Składany Stojak Kieszonkowy Mini-Tripod na Smartfona", "Pocket Folding Phone Tripod Stand", 28, 44, "PETG", 115, "folding pocket phone tripod", "Mieści się w portfelu lub kieszeni spodni.", "Folds flat to credit-card thickness for travel.", "SH"),
    ("photo_gopro", "Dyfuzor Wbudowanej Lampy Błyskowej / Pierścienia Makro", "Macro Flash Softbox Diffuser Clip", 32, 48, "PLA", 110, "camera flash diffuser macro", "Białe cienkie PLA daje cudownie miękkie światło bez ostrych cieni.", "Thin white PLA diffuses harsh LED/flash light evenly.", "SH"),

    # --- 17. camping_edc (6) ---
    ("camping_edc", "Gwizdek Ratunkowy Dwukomorowy 118 dB na Klucze", "118dB Dual-Tone Survival Whistle", 8, 15, "PETG", 85, "loud survival whistle 118db", "Brak kulki w środku — działa nawet po zamoczeniu w deszczu!", "Pealess acoustic chambers work wet or freezing.", "SH"),
    ("camping_edc", "Karabinek Sprężysty EDC z Blokadą Przesuwną", "Locking Compliant EDC Carabiner Clip", 16, 26, "PETG", 105, "locking carabiner clip petg", "Świetny do przypięcia rękawic, kluczy czy kubka do plecaka.", "Slide-lock gate keeps gear clipped to MOLLE straps.", "SH"),
    ("camping_edc", "Napinacz Linek Namiotowych i Tarpa ( zestaw 6 szt.)", "Tent Guyline Cam Tensioners (6-Pack)", 18, 28, "PETG", 95, "tent guyline tensioner cord lock", "Błyskawiczny naciąg płachty biwakowej bez wiązania węzłów.", "Locks paracord taut without complicated knots.", "SH"),
    ("camping_edc", "Zakręcana Kapsuła Wodoszczelna EDC na Zapałki / Banknot", "Threaded Knurled EDC Stash Capsule", 24, 38, "PETG", 110, "threaded edc capsule container", "Precyzyjny gwint trapezowy z radełkowanym chwytem.", "Smooth printed threads store emergency cash or tinder.", "SH"),
    ("camping_edc", "Składana Podstawka pod Kartusz Turystyczny 100g/230g", "Folding Camping Gas Canister Stabilizer", 34, 52, "PETG", 120, "camping gas canister stand", "Zapobiega wywróceniu kuchenki turystycznej na nierównym gruncie.", "Clips onto EN417 gas canisters for rock-solid cooking.", "SH"),
    ("camping_edc", "Kleszczołap i Pęseta Precyzyjna Print-in-Place do Apteczki", "First-Aid Tick Remover & Compliant Tweezers", 7, 14, "PETG", 80, "tick remover tweezers edc", "Lekki, płaski przyrząd do apteczki rowerowej i spacerowej.", "Ultralight flat tool for hiking and pet kits.", "SH"),

    # --- 18. drones_rc (5) ---
    ("drones_rc", "Elastyczne Stopki Lądowania i Osłony Ramion Drona FPV", "TPU FPV Drone Arm & Landing Skids", 16, 30, "TPU", 125, "fpv drone arm guard tpu", "Pochłania uderzenia o beton i chroni silniki bezszczotkowe.", "95A TPU absorbs hard concrete landings.", "SH"),
    ("drones_rc", "Kątowy Uchwyt Kamery Action / O3 Air Unit 25°", "25° FPV Action Camera Mount TPU", 22, 38, "TPU", 130, "fpv camera mount 25 degree tpu", "Tłumi mikrowibracje (jello) w nagraniach 4K.", "Dampens high-frequency prop vibrations for smooth footage.", "SH"),
    ("drones_rc", "Osłona Drążków Gimbalowych Radia RC (Stick Protector)", "RC Transmitter Gimbal Stick Guard", 18, 28, "PLA", 100, "radiomaster gimbal stick protector", "Bezpieczny transport aparatury RadioMaster / Jumper w plecaku.", "Locks Hall-effect gimbals safely in transit.", "SH"),
    ("drones_rc", "Obrotowy Stojak Serwisowy pod Modele Samochodów RC 1:10", "1:10 RC Car Maintenance Work Stand", 92, 138, "PETG", 145, "1 10 rc car work stand", "Koła w powietrzu i kieszonki na amortyzatory olejowe.", "Lifts tires clear of bench with built-in shock holes.", "SH"),
    ("drones_rc", "Wskaźnik Naładowania Pakietów LiPo (Czerwone / Zielone Okno)", "Sliding LiPo Charged / Storage Tag Clip", 6, 12, "PLA", 85, "lipo battery charge indicator slider", "Przesuń suwak po ładowaniu i nigdy nie pomyl pustego pakietu!", "Slide green/red window onto XT60 balance leads.", "SHM"),

    # --- 19. kitchen (6) ---
    ("kitchen", "Klips z Zakręcanym Lejkiem do Torebek z Kawą, Ryżem i Płatkami", "Bag Clip with Threaded Pour Spout Cap", 28, 42, "PLA", 110, "bag clip pour spout cap", "Zamienia zwykłą foliową torebkę w wygodny dozownik z zakrętką!", "Turns any open plastic bag into a resealable dispenser!", "SH"),
    ("kitchen", "Stojak Ociekowy na Gąbkę i Szczotkę na Krawędź Zlewu", "Self-Draining Sink Sponge & Brush Caddy", 52, 78, "PETG", 120, "sink sponge holder drain spout", "Dzióbek odprowadza wodę prosto do komory zlewozmywaka.", "Angled chute drains water straight into the sink.", "SH"),
    ("kitchen", "Wieża Dozująca na 20 Kapsułek Nespresso / Dolce Gusto", "Rotating Coffee Pod Dispenser Tower", 88, 130, "PLA", 140, "nespresso capsule holder tower", "Elegancki stojak obok ekspresu ciśnieniowego.", "Slim countertop footprint holding 20+ coffee pods.", "SH"),
    ("kitchen", "Uchwyt Wewnętrzny Drzwiczek Szafki na Pokrywki Garnków", "Cabinet Door Pot Lid Wall Brackets", 38, 56, "PETG", 115, "cabinet door pot lid holder", "Montowany na taśmę dwustronną VHB — uwalnia całą szufladę.", "Mounts inside pantry doors with 3M VHB strips.", "SH"),
    ("kitchen", "Miarka Kawy Ziarnistej z Klipsem Zamykającym Opakowanie", "2-in-1 Coffee Bean Scoop & Bag Clip", 18, 28, "PLA", 95, "coffee scoop bag clip", "Odmierz porcję 10 g i od razu zatrzaśnij torebkę.", "Measures one espresso dose and clips the bag shut.", "SH"),
    ("kitchen", "Podstawka pod Gorącą Łyżkę i Pokrywkę przy Gotowaniu", "Countertop Ladle & Pot Lid Rest", 46, 68, "PETG", 115, "pot lid spoon rest holder", "PETG wytrzymuje gorące krople i mycie pod bieżącą wodą.", "Catches condensation and sauce drips cleanly.", "SH"),

    # --- 20. bathroom (5) ---
    ("bathroom", "Zapadkowy Wyciskacz Pasty do Zębów Print-in-Place", "Ratchet Toothpaste Tube Squeezer", 24, 36, "PLA", 105, "ratchet toothpaste squeezer", "Zębatka z blokadą wyciska każdą tubkę do ostatniego grama.", "Built-in pawl stops tube from unrolling.", "SH"),
    ("bathroom", "Dwuczęściowa Mydelniczka Ociekowa w Stylu Wodospadu", "Waterfall Self-Draining Soap Dish", 42, 62, "PETG", 115, "self draining waterfall soap dish", "Kostka mydła pozostaje sucha i wystarcza na 2× dłużej.", "Raised fins keep bar soap dry and firm.", "SH"),
    ("bathroom", "Uchwyt Ścienny na Końcówki Szczoteczki Elektrycznej (4x)", "4-Head Electric Toothbrush Stand", 26, 40, "PETG", 100, "oral b philips toothbrush head holder", "Higieniczne wietrzenie końcówek bez zbierania osadu.", "Open-bottom drip design prevents water pooling.", "SH"),
    ("bathroom", "Wieszak na Maszynkę do Golenia na Szybę Kabiny Prysznicowej", "Over-Glass Shower Razor & Loofah Hook", 22, 34, "PETG", 100, "shower glass door hook razor", "Nasuwa się na szybę 6–8 mm bez przyssawek i kleju.", "Hooks right over 6–8mm frameless shower glass.", "SH"),
    ("bathroom", "Pojemnik Dozujący na Patyczki i Płatki Kosmetyczne", "Cotton Swab & Pad Vanity Organizer", 68, 98, "PLA", 125, "cotton pad swab bathroom organizer", "Minimalistyczny zestaw z pokrywką na półkę łazienkową.", "Dust-proof bamboo-style ribbed bathroom jar.", "SH"),

    # --- 21. planters_garden (6) ---
    ("planters_garden", "Nowoczesna Doniczka Samonawadniająca z Wskaźnikiem Wody", "Modern Self-Watering Planter with Float", 125, 185, "PETG", 165, "self watering planter water level", "Rośliny przetrwają 2 tygodnie urlopu dzięki dolnemu rezerwuarowi!", "Buoyant indicator shows exact water reserve!", "SH"),
    ("planters_garden", "Geometryczna Osłonka Sukulentowa Low-Poly 90 mm", "Geometric Low-Poly Succulent Pot", 44, 65, "PLA", 110, "low poly succulent planter pot", "Szybki, stylowy akcent na biurko pod małego kaktusa.", "Faceted modern pot with integrated drainage saucer.", "SH"),
    ("planters_garden", "Zestaw Tabliczek Oznacznikowych do Ziół (Bazylia, Mięta…)", "Embossed Herb Garden Stakes Set", 20, 30, "PETG", 95, "herb garden plant markers", "Dwukolorowy napis czytelny z daleka na parapecie i grządce.", "Weatherproof stakes with crisp raised lettering.", "SHM"),
    ("planters_garden", "Modułowa Kratka Podporowa dla Roślin Pnących (Monstera)", "Hexagon Climbing Plant Trellis", 32, 48, "PLA", 110, "hexagon plant trellis modular", "Łącz kolejne plastry miodu w miarę wzrostu rośliny!", "Snap additional hex rings on top as vines grow!", "SH"),
    ("planters_garden", "Konewka Nakręcana na Zwykłą Butelkę PET (Gwint 28 mm)", "PET Bottle Watering Rose Cap Spout", 16, 25, "PETG", 90, "bottle watering spout cap 28mm", "Zamienia każdą butelkę po wodzie w delikatną konewkę do siewek.", "Gentle rain shower nozzle for seedlings.", "SH"),
    ("planters_garden", "Klipsy Ogrodnicze Wielokrotnego Użytku do Pomidorów (12x)", "Quick-Snap Tomato & Stem Clips (12x)", 18, 28, "PETG", 95, "tomato plant stem clips", "Delikatnie podtrzymują łodygi bez wcinania się w roślinę.", "Loose-ring hinge clips support heavy stems.", "SH"),

    # --- 22. lighting_lamps (5) ---
    ("lighting_lamps", "Klosz Falisty pod Zestaw Bambu Lab LED Lamp Kit 001", "Ripple Wave Shade for Bambu LED Kit 001", 92, 140, "PLA", 165, "bambu led lamp kit 001 shade", "Ciepłe, nastrojowe światło — jeden z największych hitów prezentowych!", "Designed specifically for the 5V USB LED puck!", "SHV"),
    ("lighting_lamps", "Lampa Stołowa Ażurowa w Strukturze Komórkowej Voronoi", "Sculptural Voronoi Shadow Desk Lamp", 115, 175, "PLA", 175, "voronoi lamp shade led", "Rzuca niesamowite geometryczne cienie na ściany wieczorem.", "Projects dramatic organic shadow patterns across walls.", "SH"),
    ("lighting_lamps", "Kula Księżycowa z Prawdziwą Topografią NASA (Moon Lamp)", "NASA High-Detail Lithophane Moon Globe", 145, 240, "PLA", 210, "nasa moon lamp lithophane", "Po podświetleniu od środka ujawnia kratery Księżyca w 3D!", "Glows with photorealistic lunar craters when lit!", "SH"),
    ("lighting_lamps", "Uchwyt Kątowy 45° pod Profil i Taśmę LED Oświetlenia Drukarki", "45° LED Strip Bar Bracket for 3D Printer", 28, 42, "PETG", 110, "3d printer led bar mount 45", "Idealnie doświetla dyszę dla kamery i AI Spaghetti Guard!", "Eliminates shadows on build plate for camera & AI Guard!", "SH"),
    ("lighting_lamps", "Miniaturowy Lampion Japoński Kumiko na Świeczkę LED", "Japanese Kumiko LED Tea-Light Lantern", 54, 84, "PLA", 135, "kumiko led tea light lantern", "Składane na wcisk ścianki bez użycia kropli kleju.", "Snap-fit lattice panels for safe flameless LED candles.", "SH"),

    # --- 23. smart_home_mounts (5) ---
    ("smart_home_mounts", "Uniwersalny Uchwyt Ścienny na Pilot TV i Klimatyzacji", "No-Drill Remote Control Wall Cradle", 24, 36, "PLA", 95, "remote control wall holder mount", "Pasuje na pasek Command — pilot zawsze w jednym miejscu.", "Sized for removable adhesive strips — zero wall holes.", "SH"),
    ("smart_home_mounts", "Półeczka Gniazdkowa pod Głośnik Smart / Router Wi-Fi Mesh", "Outlet Cover Shelf for Mesh Wi-Fi & Speaker", 62, 92, "PETG", 125, "wall outlet shelf router speaker", "Wykorzystuje gniazdko ścienne i chowa nadmiar kabla pod spodem.", "Coils excess power cord invisibly underneath.", "SH"),
    ("smart_home_mounts", "Ramka Magnetyczna na Przycisk IKEA Tradfri / Aqara / Hue", "Magnetic Wall Plate for Zigbee Smart Switch", 20, 30, "PLA", 100, "ikea styrbar aqara wall mount", "Estetyczny montaż inteligentnych przełączników obok zwykłych.", "Cleanly docks wireless Zigbee dimmers and buttons.", "SH"),
    ("smart_home_mounts", "Narożna Półka pod Kamerę Domową Tapo / Aqara / Reolink", "90° Corner Wall Shelf for Indoor Camera", 36, 54, "PLA", 110, "indoor security camera corner mount", "Daje pełne pole widzenia 110° na całe pomieszczenie.", "High corner vantage covers entire room cleanly.", "SH"),
    ("smart_home_mounts", "Blokada Bezpieczeństwa Przełącznika Ściennego (Nie Wyłączaj!)", "Smart Bulb Wall Switch Guard Cover", 12, 20, "PLA", 85, "light switch guard smart bulb", "Chroni żarówki Zigbee/Hue przed odcięciem zasilania przez domowników.", "Prevents guests cutting power to smart bulbs.", "SH"),

    # --- 24. closet_hooks (6) ---
    ("closet_hooks", "Mocny Wieszak Naddrzwiowy na Kurtkę i Plecak (Drzwi 40 mm)", "Heavy-Duty Over-the-Door Coat Hook", 38, 58, "PETG", 115, "over the door hook 40mm", "Zakładasz na górną krawędź drzwi w sekundę bez narzędzi.", "Fits standard 40mm interior doors with snug tolerance.", "SH"),
    ("closet_hooks", "Wieszak Kaskadowy Łączący 5 Wieszaków Ubraniowych w Szafie", "Space-Saving Cascading Closet Hanger", 26, 40, "PETG", 105, "closet space saving hanger chain", "Potraja wolne miejsce na drążku w wąskiej garderobie.", "Triples hanging rod capacity vertically.", "SH"),
    ("closet_hooks", "Półka Przedpokojowa na Klucze z Ukrytymi Haczykami", "Entryway Key Rack & Mail Ledge", 64, 96, "PLA", 125, "wall key holder shelf modern", "Klucze do mieszkania, auta i portfel w jednym punkcie.", "Top ledge holds wallet & sunglasses above 5 key hooks.", "SH"),
    ("closet_hooks", "Stojak Pionowy na 4 Pary Okularów Słonecznych i Korekcyjnych", "4-Pair Sunglasses Display Tree Stand", 42, 64, "PLA", 115, "sunglasses stand holder 4 pairs", "Chroni soczewki przed zarysowaniem na komodzie.", "Keeps eyewear organized and scratch-free.", "SH"),
    ("closet_hooks", "Klips Łączący Parę Butów / Klapek na Półce lub w Walizce", "Shoe Stacker & Travel Flip-Flop Clip", 34, 52, "PLA", 100, "shoe slot organizer stacker", "Układa parę butów piętrowo w wąskiej szafce.", "Doubles shoe rack capacity in compact hallways.", "SH"),
    ("closet_hooks", "Długa Łyżka do Butów z Ergonomicznym Uchem do Zawieszenia", "Ergonomic 18cm Everyday Shoe Horn", 28, 44, "PETG", 100, "ergonomic shoe horn sturdy", "Sprężysty PETG nie pęka nawet przy sztywnych zimowych butach.", "Smooth curved heel glide printed diagonally on bed.", "SH"),

    # --- 25. kit (6) ---
    ("kit", "Kit Card: Myśliwiec Odrzutowy F-22 Raptor (Karta Składana)", "Kit Card: F-22 Stealth Jet Snap Model", 18, 28, "PLA", 105, "kit card f22 fighter jet", "Mieści się w kopercie — wyłam części z ramki i złóż w 2 minuty!", "Fits in a greeting card envelope — fun snap-together build!", "SH"),
    ("kit", "Kit Card: Klasyczny Samochód Sportowy Retro 80s", "Kit Card: 80s Retro Sports Coupe", 22, 34, "PLA", 110, "kit card sports car model", "Obrotowe koła zatrzaskiwane bezpośrednio na osiach z ramki.", "Rolling wheels snap right onto printed axles.", "SH"),
    ("kit", "Kit Card: Dwupłatowiec Historyczny z Obrotowym Śmigłem", "Kit Card: Vintage Biplane with Spinning Prop", 20, 32, "PLA", 105, "kit card biplane airplane", "Cienka warstwa 0.2 mm drukuje się błyskawicznie bez podpór.", "Prints flat in 32 minutes with spinning propeller.", "SH"),
    ("kit", "Kit Card: Koparka Gąsienicowa z Ruchomym Ramieniem", "Kit Card: Articulated Excavator Loader", 26, 40, "PLA", 115, "kit card excavator construction", "Ruchoma łyżka i ramię po wyłamaniu z karty.", "Working boom and bucket joints!", "SH"),
    ("kit", "Kit Card: Szkielet Welociraptora 3D na Podstawce", "Kit Card: Velociraptor Fossil Skeleton", 24, 36, "PLA", 110, "kit card dinosaur skeleton", "Efektowna mini-makieta edukacyjna na biurko.", "Snap-fit museum skeleton puzzle card.", "SH"),
    ("kit", "Kit Card: Świąteczny Renifer i Sanie 3D", "Kit Card: Reindeer & Sleigh Snap Ornament", 19, 30, "PLA", 100, "kit card reindeer christmas", "Idealny płaski upominek do paczki lub pod choinkę.", "Flat-pack stocking stuffer for friends & family.", "SH"),

    # --- 26. aviation_jets (5) ---
    ("aviation_jets", "Szybowiec Rzutka Balansowany na Stole 180 mm (Lata 20 m!)", "High-Glide Hand-Launch Plane (Flies 20m!)", 12, 22, "PLA", 105, "flying glider airplane 3d print", "Cienkie skrzydła 0.4 mm faktycznie szybują przez cały ogród!", "Aero-profiled 0.4mm wings glide smoothly outdoors!", "SH"),
    ("aviation_jets", "Makieta Samolotu Pasażerskiego Boeing 737 / Airbus na Stojaku", "Commercial Airliner Desk Model with Stand", 68, 105, "PLA", 145, "boeing 737 scale model stand", "Elegancka makieta biurkowa z pochyłą stopką ekspozycyjną.", "Clean fuselage split with angled display pylon.", "SH"),
    ("aviation_jets", "Legendarny Zwiadowca SR-71 Blackbird w Czarnym PLA Matte", "SR-71 Blackbird Reconnaissance Jet Model", 54, 85, "PLA", 140, "sr-71 blackbird model stand", "Wygląda obłędnie wydrukowany z czarnego matowego PLA!", "Stunning stealth silhouette in Matte Black PLA!", "SH"),
    ("aviation_jets", "Śmigłowiec Toroidalny z Wyrzutnią Linkową (Pull-Copter)", "Toroidal Propeller Pull-Cord Launcher", 34, 52, "PLA", 125, "toroidal propeller launcher pull", "Cichy wirnik toroidalny wznosi się na kilkanaście metrów!", "Whisper-quiet toroidal rotor launches sky-high!", "SH"),
    ("aviation_jets", "Ruchomy Model Silnika Odrzutowego Turbowentylatorowego", "Spinning Mini Turbofan Jet Engine Desk Toy", 85, 135, "PLA", 165, "mini jet engine fan desk model", "Dmuchnij w dyszę, a łopatki sprężarki zaczną wirować!", "Spins smoothly on a puff of air or desk fan!", "SH"),

    # --- 27. space_rockets (6) ---
    ("space_rockets", "Rakieta SpaceX Starship & Super Heavy na Wieży Startowej", "Starship & Super Heavy Stack Model", 95, 150, "PLA Silk", 170, "spacex starship super heavy model", "Srebrny PLA Silk daje realistyczny połysk stali nierdzewnej!", "Silver Silk PLA mimics stainless steel hull!", "SH"),
    ("space_rockets", "Historyczna Rakieta Księżycowa NASA Saturn V (Składana)", "Apollo Saturn V Multi-Stage Rocket", 110, 170, "PLA", 175, "apollo saturn v scale model", "Rozdzielane stopnie w biało-czarnej kolorystyce bez AMS.", "Color-separated stages assemble without painting!", "SHM"),
    ("space_rockets", "Złote Lustro Teleskopu Kosmicznego Jamesa Webba (JWST)", "James Webb Space Telescope Hex Mirror", 38, 60, "PLA Silk", 135, "james webb telescope mirror coaster", "18 heksagonalnych segmentów jako dekoracja ścienna lub podstawka.", "18 golden hex segments celebrate deep-space astronomy.", "SHM"),
    ("space_rockets", "Płaskorzeźba Krateru Tycho / Miejsca Lądowania Apollo 11", "Apollo 11 Lunar Landing Site Terrain Map", 56, 90, "PLA", 140, "apollo 11 lunar terrain 3d map", "Autentyczne dane wysokościowe LRO NASA na Twoim biurku.", "True NASA LRO elevation topography.", "SH"),
    ("space_rockets", "Wahadłowiec Kosmiczny Space Shuttle Discovery na Podstawce", "Space Shuttle Orbiter Display Model", 64, 98, "PLA", 145, "space shuttle discovery model", "Ikona inżynierii kosmicznej gotowa do ekspozycji.", "Clean orbiter geometry angled in orbital climb.", "SH"),
    ("space_rockets", "Łazik Marsjański Perseverance — Miniatura Biurkowa", "Mars Rover Perseverance Mini Model", 48, 76, "PLA", 135, "mars perseverance rover mini", "Świetny projekt dla fanów eksploracji Czerwonej Planety.", "Compact rover desk companion.", "SH"),

    # --- 28. cars_vehicles_3d (5) ---
    ("cars_vehicles_3d", "Sylwetka Ścienna 2D/3D Klasycznego Coupe (Wall Art)", "Sports Car Line-Art Wall Silhouette", 26, 38, "PLA", 110, "car silhouette wall art bmw porsche", "Płaski czarny kontur 3 mm wygląda na ścianie jak metalowy wycinany laserem!", "3mm matte black contour looks like laser-cut steel!", "SH"),
    ("cars_vehicles_3d", "Bolid Formuły 1 z Obrotowymi Kołami Print-in-Place", "Print-in-Place Formula Race Car", 38, 58, "PLA", 125, "print in place race car f1", "Koła obracają się od razu po zdjęciu ze stołu PEI.", "Rolling wheels print captive right on the plate.", "SH"),
    ("cars_vehicles_3d", "Sześciobiegowa Skrzynia Biegów H-Shifter Fidget Brelok", "6-Speed Manual Gearbox Keychain Fidget", 16, 26, "PLA", 115, "6 speed gearbox fidget keychain", "Satysfakcjonujące wrzucanie biegów 1–6 + R w kieszeni!", "Crisp H-pattern gate shifts through 1–6 and Reverse!", "SH"),
    ("cars_vehicles_3d", "Ciężarówka Wywrotka z Ruchomą Skrzynią Bez Montażu", "Articulated Dump Truck Print-in-Place", 48, 74, "PLA", 125, "print in place dump truck", "Pancerna konstrukcja jednoelementowa bez małych luźnych części.", "One-piece hinged bed tips smoothly.", "SH"),
    ("cars_vehicles_3d", "Stojak Ekspozycyjny Kaskadowy na 8 Autek Hot Wheels 1:64", "1:64 Diecast Hot Wheels Parking Tower", 72, 108, "PLA", 135, "hot wheels 1 64 display stand", "Modułowy garaż piętrowy pod kolekcję modeli 1:64.", "Angled tiers showcase 8 diecast 1:64 cars.", "SH"),

    # --- 29. retro_tech_models (5) ---
    ("retro_tech_models", "Miniaturowy Komputer Retro PC IBM / Commodore z lat 80.", "80s Retro Desktop PC Miniature", 42, 65, "PLA", 130, "retro pc miniature monitor model", "Kultowy monitor CRT ze stacją dyskietek 5.25\" na biurko!", "Nostalgic CRT monitor and floppy tower miniature!", "SHM"),
    ("retro_tech_models", "Obudowa Zegarka Apple Watch w Stylu Klasycznego Macintosha", "Retro Macintosh Stand for Smart Watch", 46, 70, "PLA", 130, "macintosh watch charging stand", "Po włożeniu zegarka ekran zmienia się w zielony monitor z 1984 roku!", "Turns charging watch face into a 1984 desktop!", "SH"),
    ("retro_tech_models", "Podkładki pod Kubek w Kształcie Dyskietek 3.5 Cala (4 szt.)", "3.5\" Floppy Disk Coasters with Box", 58, 86, "PLA", 135, "floppy disk coaster set", "Ikona zapisu w fizycznej wersji wielokolorowej na biurko IT.", "Multicolor save-icon coasters for programmers & makers.", "SHM"),
    ("retro_tech_models", "Mini Automat Arcade (Obudowa pod Ekran Telefonu / ESP32)", "Desktop Mini Arcade Cabinet Stand", 84, 126, "PLA", 150, "mini arcade cabinet phone stand", "Zamienia smartfon lub mały ekranik w automat salonowy.", "Retro arcade marquee stand for phones or ESP32.", "SH"),
    ("retro_tech_models", "Kaseta Magnetofonowa — Pudełeczko na Karty Pamięci i Pendrive", "Cassette Tape SD & USB Flash Case", 32, 48, "PLA", 115, "cassette tape sd card holder", "Retro wygląd z nowoczesnym wnętrzem na nośniki cyfrowe.", "Hinged 90s mixtape hiding USB drives & SD cards.", "SH"),

    # --- 30. scifi_mecha (5) ---
    ("scifi_mecha", "Teleskopowy Miecz Świetlny / Katana Rozkładana z Rękojeści", "Collapsing Print-in-Place Katana / Saber", 115, 175, "PLA Silk", 185, "collapsing sword katana print in place", "Test idealnego chłodzenia i retrakcji — ostrze wysuwa się jednym ruchem!", "Ultimate retraction test — blade snaps out full-length!", "SH"),
    ("scifi_mecha", "Przegubowy Robot Bojowy Mecha z Ruchomymi Stawami", "Poseable Mecha Walker Robot Figure", 74, 115, "PETG", 160, "poseable mecha robot figure", "Stawy kulowe z PETG utrzymują dynamiczne pozy bez luzowania.", "PETG ball joints hold heroic stances for years.", "SH"),
    ("scifi_mecha", "Kapsuła Kryształowa Sci-Fi ze Skręcanym Pierścieniem Zamka", "Sci-Fi Twist-Lock Cryo Canister", 62, 95, "PLA Silk", 145, "sci fi container twist lock", "Przekręć górną kopułę, aby zsynchronizować rygle pokrywy!", "Iris/bayonet collar locks with futuristic click!", "SH"),
    ("scifi_mecha", "Podstawka na Smartfona w Kształcie Tronu / Monolitu Sci-Fi", "Cyberpunk Desk Phone Dock", 56, 84, "PLA", 130, "cyberpunk phone stand dock", "Geometryczne żebrowanie z ukrytym kanałem ładowania.", "Futuristic ribbed cradle with USB-C pass-through.", "SH"),
    ("scifi_mecha", " Zestaw Płytek Ściennych Hex Sci-Fi (Modułowy Panel)", "Sci-Fi Greeble Hex Wall Tile", 38, 56, "PLA", 120, "sci fi hex wall tile panel", "Świetne tło za drukarką lub monitorem gamingowym.", "Creates studio-grade sci-fi backdrop behind desk.", "SH"),

    # --- 31. flexi (6) ---
    ("flexi", "Przegubowy Kryształowy Smok 35 cm (Zero Podpór!)", "35cm Articulated Crystal Dragon", 62, 105, "PLA Silk", 160, "articulated crystal dragon", "Absolutny klasyk druku 3D — hipnotyzuje dwukolorowym filamentem Silk!", "Mesmerizing movement in dual-color Silk PLA!", "SH"),
    ("flexi", "Słodka Ruchoma Ośmiornica Flexi (8 Przegubowych Macki)", "Cute Mini Articulated Flexi Octopus", 22, 38, "PLA", 105, "cute mini octopus articulated", "Niezawodny, szybki wydruk wywołujący uśmiech u każdego.", "8 wiggly tentacles straight off the build plate.", "SH"),
    ("flexi", "Przegubowy Aksolotl / Gekon z Ruchomym Ogonem", "Articulated Flexi Axolotl & Gecko", 28, 46, "PLA", 115, "articulated axolotl flexi", "Świetny test przyczepności drobnych segmentów na stole PEI.", "Smooth chain links flex effortlessly.", "SHM"),
    ("flexi", "Ruchomy Brelok Flexi Rex (Kultowy Dinozaur 3D)", "Classic Flexi-Rex Keychain", 14, 24, "PLA", 90, "flexi rex articulated keychain", "Zużywa tylko 14 gramów — idealny na końcówki szpul!", "Iconic 14g zero-waste print.", "SH"),
    ("flexi", "Przegubowy Rekin Młot / Orka Print-in-Place", "Articulated Ocean Shark & Orca", 34, 54, "PLA", 120, "articulated shark print in place", "Dwukolorowe przejście góra-dół wygląda rewelacyjnie.", "Natural two-tone color swap at mid-height.", "SHM"),
    ("flexi", "Rozciągana Gwiazda / Mandala Fraktalna Antystresowa", "Expanding Fractal Fidget Star", 42, 68, "PLA Silk", 140, "expanding fractal fidget star", "Zagnieżdżone ośmiokąty przelewają się w dłoniach jak ciecz!", "Concentric nested stars cascade hypnotically!", "SH"),

    # --- 32. dummy13_figures (5) ---
    ("dummy13_figures", "DUMMY 13 v1.0 — Kompletna Figurka Przegubowa na Karcie", "DUMMY 13 v1.0 Printable Action Figure", 38, 65, "PETG", 155, "dummy 13 v1.0 action figure", "Szkielet z PETG + pancerz z PLA = najlepsza figurka w świecie 3D!", "PETG inner frame + PLA armor = legendary poseability!", "SHM"),
    ("dummy13_figures", "Podstawka Ekspozycyjna z Ramieniem Lotu dla DUMMY 13", "DUMMY 13 Dynamic Flight Action Stand", 26, 40, "PETG", 115, "dummy 13 display stand arm", "Pozwala ustawić figurkę w wyskoku i scenach walki.", "Articulated boom holds dynamic mid-air poses.", "SH"),
    ("dummy13_figures", "Pakiet Uzbrojenia Samuraja / Rycerza dla DUMMY 13", "DUMMY 13 Samurai & Knight Armor Pack", 24, 38, "PLA", 120, "dummy 13 samurai knight armor", "Wymienne naramienniki, hełmy i miecze.", "Snap-on pauldrons, visors, and katanas.", "SH"),
    ("dummy13_figures", "Rozkładane Skrzydła Mechaniczne Jetpack dla DUMMY 13", "DUMMY 13 Articulated Mecha Wings", 32, 52, "PLA", 130, "dummy 13 wings jetpack", "Wpinane bezpośrednio w plecak figurki bez kleju.", "Plugs right into back mount socket.", "SH"),
    ("dummy13_figures", "Zwierzęcy Towarzysz Pies-Robot K-9 w Skali DUMMY 13", "DUMMY 13 Cyber-Hound Companion", 30, 48, "PETG", 125, "dummy 13 dog companion", "Przegubowy czworonóg z tego samego systemu stawów!", "Uses the same snap-skeleton joint standard!", "SH"),

    # --- 33. fidget (6) ---
    ("fidget", "Kostka Nieskończoności (Infinity Cube Print-in-Place)", "Print-in-Place Infinity Fidget Cube", 34, 52, "PLA", 125, "infinity cube print in place", "8 połączonych zawiasami kostek składa się bez końca jedną dłonią.", "8 hinged cubes fold endlessly in one hand.", "SH"),
    ("fidget", "Pierścienie Żyroskopowe EDC z Obrotowym Środkiem", "Planetary Gyroscope Spinner Rings", 20, 32, "PLA Silk", 110, "gyroscope rings spinner edc", "Sprawdza kalibrację luzów 0.2 mm i świetnie kręci się w palcach.", "Concentric rings spin freely right off the bed.", "SH"),
    ("fidget", "Niemożliwy Stożek Przenikający (Impossible Passthrough Cone)", "Impossible Spiral Passthrough Illusion", 36, 56, "PLA Silk", 130, "impossible passthrough cone spiral", "Optyczna iluzja fizyki — dwie części przenikają przez siebie bez oporu!", "Mind-bending helical illusion loved by guests!", "SHM"),
    ("fidget", "Mechaniczny Klikacz Sprężynkowy EDC (Bez Magnesów!)", "Compliant Haptic Clicker Slider (No Magnets)", 16, 26, "PETG", 115, "compliant fidget slider no magnets", "Sprężyna z PETG daje wyczuwalne kliknięcie bez kupowania magnesów.", "Printed PETG leaf spring delivers crisp tactile clicks.", "SH"),
    ("fidget", "Przełącznik Kołyskowy Bistabilny Kieszonkowy", "Bistable Snap-Toggle Fidget Switch", 12, 20, "PETG", 95, "bistable toggle switch fidget", "Uzależniający przeskok mechaniczny mieszczący się na breloku.", "Snaps sharply between two stable states.", "SH"),
    ("fidget", "Bączek Wirowy generowany Krzywizną Eulera", "High-Spin Precision Euler Spinning Top", 10, 18, "PLA", 85, "precision spinning top edc", "Kręci się ponad 90 sekund na gładkim blacie!", "Balanced rim mass spins for 90+ seconds.", "SH"),

    # --- 34. puzzles_locks (5) ---
    ("puzzles_locks", "Tuba Labiryntowa na Gotówkę lub Kartę Podarunkową", "Labyrinth Gift Cash Puzzle Tube", 46, 72, "PLA", 135, "labyrinth puzzle gift box tube", "Najlepsze opakowanie na prezent — obdarowany musi pokonać ślepe zaułki!", "Turns cash or gift cards into a 10-minute challenge!", "SH"),
    ("puzzles_locks", "Skrzynka Sejf z 3-Cyfrowym Zamkiem Szyfrowym", "3-Dial Combination Lock Vault Box", 88, 135, "PLA", 165, "combination lock box 3d print", "Prawdziwy mechanizm zapadkowy z własnym kodem PIN.", "Customizable 3-ring mechanical code lock.", "SH"),
    ("puzzles_locks", "Klasyczna Łamigłówka Drewnopodobna 6-Elementowa (Burr Puzzle)", "6-Piece Interlocking Burr Brain Teaser", 38, 58, "PLA", 125, "interlocking burr puzzle 6 piece", "Łatwo rozłożyć, znacznie trudniej złożyć z powrotem!", "Deceptively tricky geometric assembly puzzle.", "SH"),
    ("puzzles_locks", "Układanka Kieszonkowa Packing Puzzle (Zmieść 10 Klocków)", "Pocket Tray Tangram Packing Puzzle", 30, 46, "PLA", 115, "pocket packing puzzle tray", "Świetna rozrywka w pociągu i samolocie bez ekranu.", "Screen-free travel logic game.", "SHM"),
    ("puzzles_locks", "Kłódka Pokazowa Przekrojowa z Kluczem 3D", "Cutaway Working Padlock & Key Demo", 42, 66, "PLA", 135, "working padlock key 3d print", "Widać pracę zapadek podczas przekręcania klucza!", "Shows internal locking pawls in action!", "SH"),

    # --- 35. boardgames_dice (5) ---
    ("boardgames_dice", "Kompaktowa Składana Wieża Kości (Foldable Dice Tower)", "Pocket Magnetic/Snap Folding Dice Tower", 68, 105, "PLA", 145, "folding dice tower compact", "Składa się w płaskie pudełko mieszczące komplet kości D20.", "Folds into a slim travel case holding polyhedral dice.", "SH"),
    ("boardgames_dice", "Zamkowa Wieża Kości ze Spiralnymi Schodami (Bez Podpór)", "Support-Free Medieval Castle Dice Tower", 135, 210, "PLA", 180, "castle dice tower support free", "Klimatyczna ozdoba stołu na sesje RPG i gry planszowe.", "Crenellated stone battlements print with zero supports.", "SH"),
    ("boardgames_dice", "Miseczki Sześciokątne Łączone na Żetony Planszówkowe (6x)", "Interlocking Hex Board Game Token Trays", 54, 80, "PLA", 120, "hex board game token trays", "Koniec z rozsypanymi znacznikami i monetami na stole.", "Dovetail edges link trays together around the board.", "SH"),
    ("boardgames_dice", "Podajnik i Uchwyt Kart do Gry w Koszulkach (Card Shoe)", "Board Game Sleeved Card Draw Holder", 48, 72, "PLA", 120, "board game card holder sleeved", "Śliskie koszulki ochronne nie zsuwają się już ze stosu!", "Angled base stops sleeved decks sliding apart.", "SH"),
    ("boardgames_dice", "Licznik Punktów Życia / Zwycięstwa 00–99 na Klikających Kołach", "00–99 Detent Click Life Counter Dial", 22, 35, "PLA", 110, "life counter dial 0 99 rpg", "Wyczuwalny skok co 1 oczko do karcianek i bitewniaków.", "Tactile spring detents hold score securely.", "SHM"),

    # --- 36. kids_bath_toys (5) ---
    ("kids_bath_toys", "Klasyczny Holownik Benchmarkowy 3DBenchy Unoszący się w Wodzie", "Floating Tugboat Bath & Pool Fleet", 16, 28, "PLA", 90, "floating bath boat tugboat", "Szerszy kadłub z komorą wypornościową pływa prosto bez wywracania!", "Balanced hull floats upright in bathtub!", "SH"),
    ("kids_bath_toys", "Łódka Napędzana Powietrzem z Balonika (Balloon Boat)", "Balloon-Powered Jet Bath Boat", 28, 44, "PLA", 110, "balloon powered boat toy", "Fizyka odrzutu w wannie lub ogrodowym basenie!", "Air jet propels boat across water!", "SH"),
    ("kids_bath_toys", "Gwizdek Wodny Ptaszek Świergoczący po Nalaniu Wody", "Chirping Water Bird Whistle", 24, 38, "PLA", 105, "water bird whistle chirping", "Nalej łyżeczkę wody, a wyda realistyczny trel ptaka!", "Warbles like a songbird when filled with water!", "SH"),
    ("kids_bath_toys", "Modułowy Tor Kulkowy Magnetyczny na Lodówkę", "Fridge Magnet Modular Marble Run", 65, 98, "PLA", 140, "magnetic marble run tracks", "Rynienki, lejki i zakręty układane dowolnie na drzwiach lodówki.", "Ramps, funnels, and switches rearrange endlessly.", "SH"),
    ("kids_bath_toys", "Samochodzik Nakręcany Sprężyną Polimerową Print-in-Place", "Pull-Back / Wind-Up Compliant Toy Car", 36, 56, "PETG", 130, "wind up spring car 3d print", "Sprężyna spiralna z PETG napędza koła na kilka metrów!", "PETG spiral mainspring drives rear axle!", "SH"),

    # --- 37. profit (6) ---
    ("profit", "Zestaw 6 Designerskich Podkładek pod Kubek ze Stojakiem", "Modern 6-Coaster Set with Caddy", 78, 115, "PLA", 150, "modern coaster set holder", "Koszt materiału ~4.80 zł, świetny produkt prezentowy i targowy.", "Under 5 PLN filament cost with premium retail look.", "SHM"),
    ("profit", "Minimalistyczny Stojak na Biżuterię i Pierścionki (Jeleń / Drzewko)", "Minimalist Antler & Dish Jewelry Stand", 48, 74, "PLA", 135, "jewelry tree stand tray", "Błyskawiczny bestseller o minimalnym zużyciu gramów.", "High-margin organizer tray with branched hooks.", "SH"),
    ("profit", "Wizytownik Biurkowy z Miejscem na Własne Logo Wielokolorowe", "Executive Business Card Display Stand", 32, 48, "PLA", 125, "business card stand desk modern", "Idealny do małych zleceń B2B dla lokalnych firm i salonów.", "Easy to customize with 2-color company logos in Studio.", "SHM"),
    ("profit", "Stojak Ekspozycyjny na Zegarek Naręczny Mechaniczny", "Luxury Wristwatch Display Pedestal", 42, 64, "PLA", 130, "wristwatch display stand holder", "Matowe czarne PLA z akcentem złota wygląda jak produkt butikowy.", "Matte black + Silk Gold pairing looks boutique-grade.", "SH"),
    ("profit", "Składana Podstawka pod Książkę Kucharską i Tablet", "Folding Cookbook & Tablet Easel Stand", 56, 84, "PLA", 135, "folding tablet cookbook stand", "Płaska po złożeniu, bardzo poszukiwana na prezent praktyczny.", "Folds flat in kitchen drawers, holds heavy hardcovers.", "SH"),
    ("profit", "Wieczna Róża Geometryczna na Łodydze (Prezent Okolicznościowy)", "Long-Stem Geometric 3D Rose", 34, 54, "PLA Silk", 135, "spiral rose stem gift", "Czerwony Silk PLA + zielona łodyga — hit na Dzień Kobiet i Walentynki!", "Red Silk petals + green stem print separately without AMS!", "SH"),

    # --- 38. spiral_vases (5) ---
    ("spiral_vases", "Wazon Skręcany Ribbon w Trybie Wazy (0 Szwa, 38 Minut!)", "Twisted Ribbon Spiral Vase", 42, 38, "PLA Silk", 125, "twisted spiral vase mode", "Tryb Spiral Vase drukuje 16 cm wysokości w niecałe 40 minut!", "Continuous spiral perimeter prints seamlessly in 38m!", "SHV"),
    ("spiral_vases", "Pojemnik Biurkowy na Długopisy i Pędzle o Strukturze Fali", "Wave Ribbed Pen & Brush Cup (Vase Mode)", 26, 24, "PLA", 100, "vase mode pen holder cup", "Podwójna szerokość linii 0.8 mm na dyszy 0.4 mm daje zaskakującą sztywność!", "0.8mm line width on a 0.4mm nozzle makes rock-solid walls!", "SHV"),
    ("spiral_vases", "Geometryczny Kosz na Owoce i Pieczywo (Spiral Mode)", "Faceted Geometric Fruit Bowl", 64, 58, "PLA", 130, "geometric bowl spiral vase", "Duży obiekt użytkowy przy minimalnym czasie pracy maszyny.", "Large centerpiece bowl in under an hour.", "SHV"),
    ("spiral_vases", "Osłonka Plisowana Origami na Doniczkę Produkcyjną 12 cm", "Origami Pleated Cachepot Planter", 52, 48, "PLA", 125, "origami planter vase mode", "Matowy biały lub szałwiowy filament wygląda jak ceramika.", "Matte PLA finish looks indistinguishable from ceramic.", "SHV"),
    ("spiral_vases", "Kosz Biurkowy Mini na Ścinki i Nitki Purge z Drukarki", "Mini Desk Waste & Purge Bin (Vase Mode)", 36, 32, "PLA", 105, "mini desk trash bin vase mode", "Idealny pojemnik obok drukarki na linie testowe.", "Handy purge-line bin printed in 32 minutes.", "SHV"),

    # --- 39. hueforge_wallart (5) ---
    ("hueforge_wallart", "Wielka Fala w Kanagawie — Płaskorzeźba Warstwowa 4-Kolor", "Great Wave Layered Filament Relief Art", 44, 85, "PLA", 160, "great wave layered wall art", "Zmiana koloru na wysokości warstwy — działa nawet bez AMS (przez pauzę)!", "Height-based color swaps work with AMS or manual pause!", "SHM"),
    ("hueforge_wallart", "Górski Krajobraz o Zachodzie Słońca w Ramce Heksagonalnej", "Mountain Sunset Hexagon Wall Plaque", 38, 62, "PLA", 145, "mountain hexagon wall art", "Stylowa dekoracja nad biurko wykorzystująca resztki 3 kolorów.", "Uses small amounts of 3–4 contrasting filaments.", "SHM"),
    ("hueforge_wallart", "Podstawka Ramka z Gniazdem LED pod Litofan Zdjęcia 10×15 cm", "Backlit Curved Lithophane Frame Stand", 52, 78, "PLA", 140, "curved lithophane stand led", "Wsuń wydrukowane zdjęcie z białego PLA i podświetl od tyłu!", "Slot-in stand for 100×150mm white PLA lithophanes.", "SH"),
    ("hueforge_wallart", "Zestaw 4 Podkładek Artystycznych Witrażowych Wielokolor", "Stained-Glass Multicolor Art Coasters", 48, 76, "PLA", 145, "stained glass multicolor coasters", "Wydruk licem do teksturowanej płyty PEI daje fabryczną powierzchnię!", "Face-down on textured PEI yields commercial finish!", "SHM"),
    ("hueforge_wallart", " geometryczny Wilk / Jeleń Ażurowy na Ścianę (3 mm)", "Geometric Wolf / Stag Wall Decor", 30, 45, "PLA", 115, "geometric wolf wall art 3d", "Ultralekka ozdoba przyklejana na taśmę montażową.", "Mounts cleanly with command putty in 10 seconds.", "SH"),

    # --- 40. gifts_occasions (5) ---
    ("gifts_occasions", "Ultracienka Zakładka do Książki Pióro / Smok (0.8 mm, 4 g!)", "0.8mm Feather & Dragon Bookmarks (3-Pack)", 8, 16, "PLA", 85, "thin 3d bookmark dragon feather", "Genialny drobiazg do książki zużywający poniżej 3 g na sztukę!", "Under 3g per bookmark — ultimate zero-waste gift!", "SHM"),
    ("gifts_occasions", "Personalizowany Stojak pod Pad i Słuchawki na Prezent", "Gift Gamer Desk Tidy Caddy", 76, 112, "PLA", 135, "gamer desk tidy gift stand", "Miejsce na telefon, zegarek, klucze i kontroler w jednym.", " Keeps bedside or gaming desk clutter-free.", "SH"),
    ("gifts_occasions", "Pudełeczko Prezentowe Serce z Pokrywką Przekręcaną", "Twist-Open Geometric Heart Gift Box", 36, 55, "PLA Silk", 120, "geometric heart jewelry box", "Idealne opakowanie na kolczyki, pierścionek lub słodycze.", "Smooth twist lid printed in Silk Red or Gold.", "SH"),
    ("gifts_occasions", "Trofeum Puchar Zwycięzcy Turnieju Domowego / Biurowego", "Custom Champion Mini Trophy Cup", 48, 74, "PLA Silk", 130, "trophy cup award customizable", "Dodaj tekst na cokole prosto w Bambu Studio (klawisz T)!", "Add custom text on the plinth right inside Bambu Studio!", "SH"),
    ("gifts_occasions", "Otwieracz do Butelek z Miejscem na Monetę 5 Groszy / 1 Euro", "Coin-Edge Ergonomic Bottle Opener", 20, 30, "PETG", 100, "coin bottle opener 3d print", "Moneta wciśnięta w szczelinę podważa kapsle bez zużycia plastiku!", "Inserted coin edge pops bottle caps effortlessly!", "SH"),

    # --- 41. sculptures_busts (5) ---
    ("sculptures_busts", "Kot i Pies w Stylu Geometrycznym Low-Poly (Zestaw)", "Low-Poly Sitting Cat & Dog Sculptures", 42, 65, "PLA", 120, "low poly cat dog statue", "Czyste fasety bez jednej podpory — ozdoba każdej półki z książkami.", "Crisp support-free facets look great on bookshelves.", "SH"),
    ("sculptures_busts", "Myśliciel w Strukturze Ażurowej Voronoi (Bez Podpór!)", "Voronoi Thinker Modern Sculpture", 58, 95, "PLA", 150, "voronoi thinker statue", "Pokazuje potęgę druku przyrostowego niemożliwą do odlania z formy!", "Showcases additive geometry impossible by injection molding!", "SH"),
    ("sculptures_busts", "Balansujący Ptak Środka Ciężkości na Czubku Piramidy", "Center-of-Gravity Balancing Bird & Stand", 26, 40, "PLA", 115, "balancing bird pyramid 3d print", "Utrzymuje równowagę na samym dziobie bez magnesów — czysta fizyka!", "Balances on the tip of its beak via wingtip mass!", "SH"),
    ("sculptures_busts", "Rzeźba Kinetyczna Fala Powietrzna na Biurko", "Helical Desktop Kinetic Spinner Sculpture", 52, 82, "PLA Silk", 140, "helical kinetic desk sculpture", "Hipnotyzujący ruch spiralny po lekkim zakręceniu.", "Spins smoothly creating rising optical waves.", "SH"),
    ("sculptures_busts", "Popiersie Dawida / Marka Aureliusza (Styl Marmurowy PLA)", "Classical Bust of Marcus Aurelius", 95, 155, "PLA", 155, "marcus aurelius bust support free", "Filament Marble PLA daje efekt wykucia w białym kamieniu.", "Marble-speckled PLA looks like carved Carrara stone.", "SH"),

    # --- 42. holiday_seasonal (5) ---
    ("holiday_seasonal", " Bombka Choinkowa Spiralna z Wewnętrzną Gwiazdą", "Spiral Nested Christmas Bauble Ornament", 24, 38, "PLA Silk", 115, "spiral christmas ornament print in place", "Nietłukąca, lekka ozdoba mieniąca się światłem lampek.", "Shatterproof ornament catches tree lights beautifully.", "SH"),
    ("holiday_seasonal", "Podświetlana Choinka / Lampion Zimowy pod Świeczkę LED", "Nordic Winter Village LED Tea-Light House", 46, 72, "PLA", 130, "nordic christmas led house lantern", "Tworzy ciepły klimat na zimowym parapecie.", "Cozy glowing windows using safe LED tea-lights.", "SH"),
    ("holiday_seasonal", "Dynia Ażurowa Jack-O'-Lantern (Jesienna Dekoracja LED)", "Faceted Autumn Pumpkin LED Lantern", 52, 80, "PLA", 125, "voronoi halloween pumpkin led", "Pomarańczowe PLA + ciepły LED bez bałaganu z drążeniem!", "Reusable autumn centerpiece in Bambu Orange PLA.", "SH"),
    ("holiday_seasonal", "Jajko Smocze Gwintowane na Słodycze / Wielkanoc", "Threaded Dragon Scale Mystery Egg", 58, 92, "PLA Silk", 140, "threaded dragon egg container", "Ukryty gwint zamyka się na równo z łuskami pancerza!", "Seamless hidden threads align scales when closed!", "SH"),
    ("holiday_seasonal", "Stojak na Serwetki i Karteczki Imienne na Stół Świąteczny", "Festive Table Napkin Ring & Place Card Set", 28, 42, "PLA", 105, "napkin ring holder modern", "Elegancka oprawa rodzinnej kolacji wydrukowana w godzinę.", "Elevates holiday table settings effortlessly.", "SH"),

    # --- 43. calib (6) ---
    ("calib", "Próbnik Kolorów Filamentu z Testem Prześwitu (Filament Swatch)", "Filament Color & Opacity Swatch Card", 6, 12, "PLA", 80, "filament swatch card box", "Zrób wzornik każdej szpuli BambuSpool ze stopniami grubości 0.2–1.0 mm!", "Tests 0.2–1.0mm translucency for every spool you own!", "SH"),
    ("calib", "Test Tolerancji i Luzów Obrotowych 0.05 – 0.35 mm", "0.05–0.35mm Clearance Tolerance Gauge", 22, 34, "PLA", 110, "clearance tolerance test gauge", "Sprawdź, jaki najmniejszy luz wychodzi ruchomy na Twoim profilu filamentu.", "Reveals exact print-in-place clearance capability.", "SH"),
    ("calib", "Kompaktowy Test Wszystko-w-Jednym (Mosty, Nawisy 70°, Nitkowanie)", "All-in-One Micro Torture Benchmark", 18, 30, "PLA", 105, "micro all in one 3d printer test", "W pół godziny weryfikuje chłodzenie, retrakcję i wymiary X/Y.", "Benchmarks overhangs up to 70°, bridges & stringing in 30m.", "SH"),
    ("calib", "Kostka Kalibracyjna Voron / XYZ 20 mm do Szybkiej Kontroli Flow", "Precision XYZ & Flow Calibration Cube", 9, 16, "PLA", 75, "voron calibration cube test", "Klasyczny szybki sprawdzian po zmianie dyszy lub rodzaju materiału.", "Quick dimensional and corner-bulge verification.", "SH"),
    ("calib", "Stojak Kaskadowy / Segregator na 40 Próbników Filamentu", "40-Slot Filament Swatch Display Case", 56, 84, "PLA", 125, "filament swatch holder case", "Klienci i domownicy mogą wybrać kolor wydruku z fizycznego wzornika!", "Let clients pick exact filament colors hands-on!", "SH"),
    ("calib", "Test Pierwszej Warstwy 5 Punktów Stołu (0.20 mm)", "5-Point First Layer Bed Adhesion Squares", 4, 8, "PLA", 70, "first layer calibration squares", "W 8 minut sprawdzisz czystość i poziomowanie płyty PEI.", "Verifies PEI cleanliness across all four corners + center.", "SH"),

    # --- 44. mech (6) ---
    ("mech", "Łożysko Wałeczkowe Planetarne 608 Print-in-Place", "Print-in-Place Planetary 608 Bearing", 14, 24, "PLA", 115, "planetary gear bearing 608", "Zastępuje stalowe łożysko 608 (22×8×7 mm) w rolkach i zabawkach!", "Drop-in 22×8×7mm herring-bone gear bearing!", "SH"),
    ("mech", "Imadło Fraktalne Miniaturowe Samodopasowujące", "Mini Self-Adjusting Fractal Vise", 78, 125, "PETG", 175, "mini fractal vise print in place", "Szczęki obracają się kaskadowo i chwytają nieregularne detale!", "Pivoting fractal jaws grip round or angled parts!", "SH"),
    ("mech", "Przekładnia Ślimakowa Samohamowna — Model Edukacyjny", "Self-Locking Worm Gear Demo Stand", 42, 66, "PLA", 130, "worm gear demonstration model", "Pokazuje dlaczego ślimak napędza koło, ale koło nie cofnie ślimaka.", "Tactile mechanical engineering desk demonstrator.", "SH"),
    ("mech", "Mechanizm Różnicowy (Dyferencjał Samochodowy) na Stojaku", "Working Open Differential Gear Model", 68, 108, "PLA", 155, "working differential gear 3d print", "Zatrzymaj jedno koło i zobacz, jak drugie przyspiesza dwukrotnie!", "Demonstrates automotive cornering physics clearly!", "SH"),
    ("mech", "Grzechotka Dwukierunkowa 1/4 Cala na Bity Wkrętaka", "Reversible 1/4\" Hex Bit Ratchet Wrench", 26, 42, "PETG", 135, "reversible ratchet bit wrench", "Prawdziwe użyteczne narzędzie do ciasnych miejsc!", "Compact high-torque ratchet for tight cabinet corners!", "SH"),
    ("mech", "Podnośnik Nożycowy z Pokrętłem Śrubowym (Scissor Jack)", "Mini Screw-Drive Scissor Platform Jack", 52, 82, "PETG", 140, "mini scissor jack lab stand", "Płynna regulacja wysokości pod czujniki, kamery lub laser.", "Smooth micro-height lab jack platform.", "SH"),

    # --- 45. compliant_mech (5) ---
    ("compliant_mech", "Jednoczęściowe Szczypce Chwytakowe Compliant (0 Części do Złożenia)", "One-Piece Compliant Mechanism Pliers", 22, 34, "PETG", 125, "compliant mechanism pliers", "Zaprojektowane przez BYU CMR — sprężyste zawiasy działają tysiące cykli!", "BYU-inspired monolithic flexures bend cleanly in PETG!", "SH"),
    ("compliant_mech", "Wyrzutnia Dyskowa Napędzana Łukiem Sprężystym", "Compliant Bow-Spring Disc Launcher", 28, 44, "PETG", 125, "compliant disc launcher toy", "Gromadzi energię sprężystą w wygiętych ramionach polimeru.", "Stores elastic energy in curved PETG beams.", "SH"),
    ("compliant_mech", "Klamra Zatrzaskowa Płaska o Zerowej Grubości Zawiasu", " monolithic Zero-Backlash Snap Latch", 14, 22, "PETG", 105, "compliant latch mechanism", "Świetny wzór konstrukcyjny do własnych projektów CAD.", "Reference flexure geometry for custom CAD makers.", "SH"),
    ("compliant_mech", "Uchwyt Biurkowy Samozaciskowy na Długopis / Skalpel", "Compliant Spring-Grip Pen & Craft Knife Holder", 16, 26, "PETG", 100, "compliant pen clip holder", "Elastyczne skrzydełka dopasowują się do średnicy 7–13 mm.", "Flexing jaws grip markers, pens, and X-Acto knives.", "SH"),
    ("compliant_mech", "Waga Szalkowa Kieszonkowa na Bazie Belki Ugięcia", "Compliant Flexure Pocket Gram Scale", 30, 48, "PETG", 130, "compliant pocket gram scale", "Mierzy małe ciężary wyłącznie przez skalibrowane ugięcie belki!", "Measures weight purely via calibrated beam deflection!", "SH"),

    # --- 46. science_stem (5) ---
    ("science_stem", "Lewitujący Stolik Tensegrity (Fizyka Naprężeń Nici)", "Impossible Floating Tensegrity Table", 44, 68, "PLA", 145, "tensegrity floating table", "Trzy kawałki żyłki sprawiają, że górny blat zdaje się wisieć w powietrzu!", "Upper platform floats on tensioned fishing line!", "SH"),
    ("science_stem", "Oloid Toczący się po Płaszczyźnie Całą Swoją Powierzchnią", "Geometric Rolling Oloid Desk Solid", 32, 48, "PLA", 115, "geometric oloid desk toy", "Fascynująca bryła geometryczna odkryta w 1929 roku.", "Hypnotic wobbling solid touching every surface point.", "SH"),
    ("science_stem", "Podwójna Helisa DNA — Składany Model Dydaktyczny Kolorowy", "Snap-Together Color DNA Double Helix", 54, 85, "PLA", 140, "dna double helix model", "Pary zasad A-T i C-G kodowane kolorami twoich szpul!", "Color-coded base pairs snap into helical rails!", "SHM"),
    ("science_stem", "Butelka Kleina w Przekroju (Bryła Jednostronna 4D w 3D)", "Cutaway Klein Bottle Topology Model", 62, 98, "PLA Silk", 145, "klein bottle topology model", "Nie posiada wnętrza ani zewnętrza — genialny temat rozmów!", "Single-sided non-orientable mathematical surface!", "SH"),
    ("science_stem", "Układ Słoneczny Kieszonkowy / Orrery na Zębatkach", "Geared Desktop Planetarium Orrery", 96, 155, "PLA", 175, "solar system orrery geared", "Obracaj korbką i obserwuj ruch Ziemi oraz Księżyca wokół Słońca.", "Hand-cranked gears orbit Earth and Moon around the Sun.", "SHM"),

    # --- 47. museum_fossils (5) ---
    ("museum_fossils", "Czaszka Tyranozaura T-Rex na Postumencie Muzealnym", "T-Rex Skull Fossil with Display Stand", 82, 135, "PLA", 160, "t-rex skull stand support free", "Zoptymalizowana pod druk FDM bez trudnych podpór wewnętrznych!", "Oriented to print cleanly with crisp teeth!", "SH"),
    ("museum_fossils", "Skamieniałość Amonitu i Trylobita — Płaskorzeźba", "Ammonite & Trilobite Fossil Plaque", 48, 76, "PLA", 130, "trilobite ammonite fossil 3d", "Beżowy lub kamienny filament daje wygląd prawdziwej skały jurajskiej.", "Matte beige/stone PLA looks dug straight from shale.", "SH"),
    ("museum_fossils", "Kamień z Rosetty — Miniaturowa Replika Muzealna", "Rosetta Stone British Museum Replica", 54, 88, "PLA", 135, "rosetta stone replica model", " Skan historycznego artefaktu na biurko miłośnika historii.", "Detailed historical artifact scan for bookshelves.", "SH"),
    ("museum_fossils", "Szachy w Stylu Wyspy Lewis / Nowoczesny Zestaw Spiralny", "Isle of Lewis / Modern Minimalist Chess Set", 145, 220, "PLA", 185, "minimalist chess set board", "Wydrukuj białe i czarne figury z dwóch podstawowych szpul PLA!", "Two classic PLA spools create an heirloom chess set!", "SHM"),
    ("museum_fossils", "Pazur Welociraptora w Skali 1:1 (Replika Paleontologiczna)", "1:1 Scale Velociraptor Sickle Claw", 28, 44, "PLA", 115, "velociraptor claw 1 1 fossil", "Naturalnej wielkości skamieniałość mieszcząca się w dłoni.", "Life-size fossil replica printed in 44 minutes.", "SH"),

    # --- 48. music_acoustic (5) ---
    ("music_acoustic", "Okaryna 12-Otworowa Nastrojona w Tonacji C-Dur", "Concert-Tuned 12-Hole C-Major Ocarina", 58, 92, "PLA", 150, "12 hole ocarina tuned", "Prawdziwy, czysto brzmiący instrument dęty prosto z drukarki!", "Acoustically tuned wind instrument with rich tone!", "SH"),
    ("music_acoustic", "Pasywny Wzmacniacz Tubowy Dźwięku na Smartfona (Bez Prądu)", "Acoustic Horn Passive Phone Amplifier", 72, 110, "PLA", 135, "passive phone speaker amplifier horn", "Fizyka tuby wykładniczej podbija głośność o +10 dB w ogrodzie i warsztacie!", "Exponential horn boosts mid-range volume naturally!", "SH"),
    ("music_acoustic", "Zestaw Ergonomicznych Kostek Gitarowych + Etui na Gryf", "Textured Guitar Picks & Headstock Holder", 10, 18, "PETG", 90, "guitar pick holder set", "Różne grubości 0.6 / 0.8 / 1.0 mm z wypukłym chwytem antypoślizgowym.", "Grippy textured picks in three gauges + clip holder.", "SH"),
    ("music_acoustic", "Kazoo Membrankowe (Wystarczy Kawałek Torebki Foliowej!)", "Classic Acoustic Kazoo (Uses Grocery Bag Film)", 14, 22, "PLA", 95, "3d printed kazoo membrane", "Wkręcany pierścień napina kawałek folii i gra od pierwszej sekundy!", "Threaded cap tensions thin plastic wrap as resonator!", "SH"),
    ("music_acoustic", "Wieszak Ścienny na Gitarę Akustyczną / Elektryczną (Wzmocniony)", "Reinforced Wall Guitar Neck Hanger", 84, 130, "PETG", 150, "guitar wall mount hanger", " Drukuj z 5 obrysami z PETG + nakładki z miękkiego TPU na widełki!", "Print 5-wall PETG core with soft TPU yoke sleeves!", "S"),
]


def get_blueprints_localized(lang: str = "pl") -> list[dict[str, Any]]:
    is_pl = (lang or "pl").strip().lower().startswith("pl")
    cat_map = {c["id"]: c for c in get_categories_48_localized(lang, include_hot=False)}
    out: list[dict[str, Any]] = []
    for idx, (cid, tpl, ten, grams, mins, mat, xp, query, wpl, wen, flags) in enumerate(_RAW_BLUEPRINTS, start=1):
        cinfo = cat_map.get(cid) or {}
        if mins <= 40:
            diff_pl, diff_en = "Łatwy", "Easy"
        elif mins <= 140:
            diff_pl, diff_en = "Średni", "Medium"
        else:
            diff_pl, diff_en = "Pro", "Pro"

        out.append(
            {
                "id": f"bp_{idx:03d}",
                "cat": cid,
                "category_label": cinfo.get("label") or cid,
                "dept_id": cinfo.get("dept_id") or "dept_workshop",
                "dept_label": cinfo.get("dept_label") or "",
                "theme": cinfo.get("theme") or "workshop_org",
                "title": tpl if is_pl else ten,
                "title_pl": tpl,
                "title_en": ten,
                "grams": int(grams),
                "mins": int(mins),
                "mat": mat,
                "diff": diff_pl if is_pl else diff_en,
                "xp": int(xp),
                "query": query,
                "why": wpl if is_pl else wen,
                "why_pl": wpl,
                "why_en": wen,
                "no_supports": "S" in flags,
                "no_hardware": "H" in flags,
                "multicolor": "M" in flags,
                "vase_mode": "V" in flags,
            }
        )
    return out


BLUEPRINTS_264: list[dict[str, Any]] = get_blueprints_localized("pl")
