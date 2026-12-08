/**
 * SpoolPilot Studio Guides Expansion Pack (+20 Pro Categories -> 52 Categories, 460+ Tips)
 * Shared topic groups, bilingual PL/EN expert cheat sheets, and quick 3D reference data.
 */
(function () {
  "use strict";

  window.STUDIO_GUIDE_GROUPS = [
    { id: "all", icon: "🌐", pl: "Wszystkie", en: "All" },
    { id: "saved", icon: "⭐", pl: "Zapisane", en: "Saved" },
    {
      id: "slicer",
      icon: "⚙️",
      pl: "Slicer i Ustawienia",
      en: "Slicer & Settings",
      ids: [
        "lines",
        "walls",
        "infill",
        "supports",
        "tree_support_antiknock",
        "seams",
        "seams_surface",
        "speed",
        "checkboxes",
        "presets_recipes",
        "overhangs_bridges",
        "modifiers_mesh",
        "bambu_workflow",
        "orca_vs_bambu",
        "bambu_3mf_studio_tips",
      ],
    },
    {
      id: "materials",
      icon: "🧪",
      pl: "Materiały i Filamenty",
      en: "Materials & Filaments",
      ids: [
        "materials",
        "filaments_pro",
        "multi_material_interface",
        "tpu_flexible_pro",
        "cf_gf_engineering",
        "drying_storage",
        "clear_glass",
        "quick_decision_matrix",
      ],
    },
    {
      id: "creative",
      icon: "🎨",
      pl: "AMS, Figurki i Tekstury",
      en: "AMS, Minis & Creative",
      ids: [
        "purge",
        "painting_ams",
        "lithophane_hueforge",
        "miniatures_fdm",
        "vase_fuzzy_textures",
        "cosplay_large_parts",
        "post_processing",
      ],
    },
    {
      id: "cad",
      icon: "📐",
      pl: "CAD, Mechanika i Pro",
      en: "CAD, Mechanics & Pro",
      ids: [
        "tolerances",
        "mechanics",
        "threads_fasteners",
        "print_in_place",
        "cad_dfm_rules",
        "watertight_foodsafe",
        "gridfinity_multiboard",
        "gcode_macros_pause",
      ],
    },
    {
      id: "hardware",
      icon: "🖨️",
      pl: "Sprzęt, Płyty i Farma",
      en: "Hardware, Plates & Farm",
      ids: [
        "adhesion",
        "build_plates",
        "nozzles",
        "printers_bambu",
        "cooling_chambers",
        "batch_farm",
        "maintenance_schedule",
        "noise_vibration",
        "safety_ventilation",
        "klipper_nonbambu",
        "pricing_3d_business",
      ],
    },
    {
      id: "fixes",
      icon: "🛠️",
      pl: "Kalibracja i Naprawy",
      en: "Calibration & Fixes",
      ids: ["calibration", "troubleshoot", "tree_support_antiknock", "error_codes", "shortcuts"],
    },
  ];

  window.STUDIO_BOLT_TABLE = {
    M2: { clear: "2.25 mm", tight: "2.10 mm", tap: "1.75 mm", insert: "3.2 mm (depth 4 mm)", nut: "4.2 mm" },
    "M2.5": { clear: "2.75 mm", tight: "2.60 mm", tap: "2.20 mm", insert: "3.8 mm (depth 5 mm)", nut: "5.2 mm" },
    M3: { clear: "3.30 mm", tight: "3.15 mm", tap: "2.75 mm", insert: "4.6–4.8 mm (depth 6 mm)", nut: "5.7 mm" },
    M4: { clear: "4.35 mm", tight: "4.20 mm", tap: "3.65 mm", insert: "5.6–5.8 mm (depth 8 mm)", nut: "7.2 mm" },
    M5: { clear: "5.40 mm", tight: "5.20 mm", tap: "4.60 mm", insert: "6.4–6.6 mm (depth 10 mm)", nut: "8.2 mm" },
    M6: { clear: "6.45 mm", tight: "6.25 mm", tap: "5.55 mm", insert: "8.0 mm (depth 12 mm)", nut: "10.3 mm" },
  };

  window.getExtraStudioCheatSheetsData = function (pl) {
    return [
      {
        id: "multi_material_interface",
        cat: pl ? "🔀 Łączenie materiałów" : "🔀 Multi-Material",
        title: pl
          ? "🔀 Łączenie materiałów w AMS (PLA+PETG, Interfejsy, Rozpuszczalne)"
          : "🔀 Multi-Material AMS Recipes (PLA+PETG, Interfaces, Soluble)",
        headers: pl ? ["Kombinacja / Parametr", "Wartość", "Zastosowanie"] : ["Combo / Setting", "Value", "Use Case"],
        rows: pl
          ? [
              ["PLA + PETG (interfejs podpór)", "Z-dist 0 mm • Interface 2–3 warstwy", "PLA i PETG się NIE kleją — podpora odchodzi palcem jak szkło bez śladu!"],
              ["Przepłukiwanie PLA↔PETG (Purge)", "Minimum 500–650 mm³!", "Zbyt małe płukanie osłabia spójność warstw (zanieczyszczony PETG w PLA pęka w rękach!)."],
              ["Bambu Support for PLA / PA", "Tylko Support Interface (NIE baza)", "Oszczędza 85% drogiego filamentu — baza z PLA, tylko 2 warstwy styku z Support."],
              ["PVA / BVOH (wodorozpuszczalny)", "Ciepła woda 40°C • Z-dist 0 mm", "Do niemożliwych kanałów wewnętrznych; susz 50°C przed każdym drukiem (chłonie wilgoć w 2h!)."],
              ["HIPS jako podpora dla ABS/ASA", "Rozpuszcza się w D-Limonenie", "Idealna zgodność termiczna (komora 55°C) — zero wypaczania podpór przy ABS."],
              ["TPU + PLA / PETG (2-materiałowe)", "Mechaniczne zazębienie (jaskółczy ogon)", "TPU słabo klei się chemicznie do PLA — zaprojektuj fizyczne kotwy w modelu CAD."],
              ["Prime Tower przy 2 materiałach", "Width 35–45 mm • Volume 35 mm³", "Stabilizuje ciśnienie w dyszy po zmianie temperatury między PLA (220°C) i PETG (250°C)."],
            ]
          : [
              ["PLA + PETG Support Interface", "Top Z-dist 0 mm • 2–3 interface layers", "PLA & PETG do not bond — supports peel off with zero scarring and glossy undersides!"],
              ["PLA↔PETG Flush Volume", "Minimum 500–650 mm³!", "Too little purge contaminates the melt and makes layers snap apart effortlessly."],
              ["Bambu Support for PLA / PA", "Support Interface ONLY (never base)", "Saves 85% of pricey support filament — print trunk in PLA, only 2 contact layers in Support."],
              ["PVA / BVOH Water-Soluble", "Warm water 40C • Top Z-dist 0 mm", "Best for trapped internal channels; dry at 50C right before printing (absorbs moisture in 2h)."],
              ["HIPS Support for ABS / ASA", "Dissolves cleanly in D-Limonene", "Matches chamber temp (55C) — zero support warping on enclosed ABS/ASA parts."],
              ["TPU + PLA / PETG Overmolding", "Mechanical dovetail interlocks", "TPU bonds weakly to PLA chemically — add interlocking tabs/ribs in CAD for permanent grip."],
              ["Prime Tower (Dual-Material)", "Width 35–45 mm • Prime 35 mm³", "Stabilizes nozzle pressure after large temp swings between PLA (220C) and PETG (250C)."],
            ],
        tip: pl
          ? "Przy interfejsie PETG pod PLA wyłącz 'Flush into infill' i 'Flush into objects' — inaczej PETG osłabi wnętrze Twojego modelu!"
          : "When using PETG as a PLA support interface, disable 'Flush into infill' and 'Flush into objects' — otherwise PETG ruins internal layer strength!",
        warn: pl
          ? "Ustaw jednakową temperaturę stołu (np. 60–65°C) dla obu materiałów, inaczej płyta będzie studzić/grzać przy każdej zmianie warstwy!"
          : "Match bed temperature (e.g. 60–65C) on both filament profiles so the printer doesn't stall waiting for bed heat/cool on every layer swap!",
      },
      {
        id: "miniatures_fdm",
        cat: pl ? "🐉 Figurki RPG / Miniatury" : "🐉 Miniatures (FDM)",
        title: pl
          ? "🐉 Druk Figurek RPG i Miniatur 28–32 mm w jakości „prawie żywica”"
          : "🐉 Printing 28–32 mm Tabletop Miniatures at Near-Resin FDM Quality",
        headers: pl ? ["Parametr", "Wartość (Dysza 0.2 mm)", "Efekt"] : ["Setting", "Value (0.2 mm Nozzle)", "Result"],
        rows: pl
          ? [
              ["Dysza i wysokość warstwy", "0.2 mm • Layer 0.06–0.08 mm", "Warstwy stają się praktycznie niewidoczne pod podkładem modelarskim."],
              ["Generator ścian + Min Width", "Arachne • Min wall 70–75%", "Oddaje ostre detale oczu, mieczy, palców i zbroi bez znikania cienkich części."],
              ["Prędkość ścian zewnętrznych", "35–50 mm/s • Accel 1500–2500", "Eliminuje echo (ringing) na drobnych rzeźbieniach twarzy i tarcz."],
              ["Orientacja figurki (Tilting)", "Przechyl do tyłu o 35–45°", "Wszystkie ślady podpór lądują na plecach/pelerynie, a twarz i przód są idealne!"],
              ["Podpory pod miniatury", "Tree Slim • Top Z 0.12 mm • Angle 30°", "Cienkie gałęzie odchodzą cążkami bez wyłamywania mieczy i dłoni."],
              ["Materiał pod malowanie farbami", "PLA Matte (Ash Gray / Ivory White)", "Matowe PLA świetnie chwyta podkład akrylowy (Citadel/Vallejo) i maskuje warstwy."],
              ["Flow & Retrakcja (0.2 mm)", "Flow 0.96 • Retract 0.4–0.6 mm", "Zapobiega nitkowaniu między bronią a głową oraz przelaniu mikrowarstw."],
            ]
          : [
              ["Nozzle & Layer Height", "0.2 mm • Layer 0.06–0.08 mm", "Layer lines virtually vanish once primed with miniature spray primer."],
              ["Wall Generator + Min Width", "Arachne • Min wall 70–75%", "Captures razor-sharp eyes, fingers, swords, and filigree without dropping thin features."],
              ["Outer Wall Speed & Accel", "35–50 mm/s • Accel 1500–2500", "Eliminates ringing/ghosting on fine facial sculpts and emblems."],
              ["Model Tilt Orientation", "Tilt backward 35–45°", "Pushes every support mark onto the cape/back while keeping face and chest spotless!"],
              ["Miniature Supports", "Tree Slim • Top Z 0.12 mm • 30°", "Delicate slim branches snap off with flush cutters without snapping swords or hands."],
              ["Best Filament for Painting", "PLA Matte (Ash Gray / Ivory White)", "Matte finish hides micro-layers and grips Citadel / Vallejo acrylic primers superbly."],
              ["Flow & Retraction (0.2 mm)", "Flow 0.96 • Retract 0.4–0.6 mm", "Prevents fine wisps between weapons/heads and avoids over-extruded blobs."],
            ],
        tip: pl
          ? "Po zdjęciu podpór przeleć figurkę 1 sekundę ciepłą zapalniczką żarową lub opalarką — wszystkie mikro-włoski znikną natychmiast!"
          : "Pass a heat gun or quick lighter pass over the mini for 1 second after removing supports — microscopic fuzz vanishes instantly!",
      },
      {
        id: "overhangs_bridges",
        cat: pl ? "🌉 Nawisy i Mosty" : "🌉 Overhangs & Bridges",
        title: pl
          ? "🌉 Perfekcyjne Nawisy (Overhangs) i Mosty (Bridging) bez Podpór"
          : "🌉 Crisp Overhangs & Clean Bridges Without Supports",
        headers: pl ? ["Parametr", "Rekomendacja", "Dlaczego działa"] : ["Setting", "Recommended Value", "Why It Works"],
        rows: pl
          ? [
              ["Slow down for overhangs", "ON (10%: 60 / 25%: 40 / 50%: 25 / 75%: 15 mm/s)", "Daje wentylatorowi czas na zamrożenie krawędzi zanim się zawinie w górę."],
              ["Kolejność ścian (Wall Order)", "Inner/Outer (dla nawisów!)", "Wewnętrzna ściana daje fizyczną półkę dla zewnętrznej na stromych kątach 55–65°."],
              ["Bridge Flow & Bridge Speed", "Flow 0.85–0.92 • Speed 25–35 mm/s", "Lekkie naciągnięcie nitki w powietrzu sprawia, że most jest prosty jak struna."],
              ["Thick Bridges", "OFF (wyłączone!)", "Włączone 'Thick bridges' leje grube kluski; wyłączone daje równe, płaskie podbicie."],
              ["Wysokość warstwy na nawisach", "Mniejsza warstwa (0.12–0.16 mm)", "Im cieńsza warstwa przy tej samej szerokości 0.45 mm, tym większe zazębienie (Step-over)!"],
              ["Chłodzenie na mostach/nawisach", "Part Fan 100% (PLA) • 60–80% (PETG)", "Maksymalny nawiew natychmiast usztywnia zwisający plastik."],
              ["Fazowanie (Chamfer) vs Zaokrąglenie", "Chamfer 45° na dolnych krawędziach", "Dolny Fillet zaczyna się od kąta 80° (zawsze brzydki!) — Chamfer drukuje się idealnie."],
            ]
          : [
              ["Slow Down for Overhangs", "ON (10%: 60 / 25%: 40 / 50%: 25 / 75%: 15 mm/s)", "Gives part cooling fan time to freeze steep edges before they curl upward."],
              ["Wall Printing Order", "Inner/Outer (for overhangs!)", "Inner wall creates a physical ledge supporting the outer wall on 55–65° angles."],
              ["Bridge Flow & Speed", "Flow 0.85–0.92 • Speed 25–35 mm/s", "Slight tension pulls molten strands taut across gaps for laser-flat bridges."],
              ["Thick Bridges", "OFF", "Thick bridges extrudes droopy noodles; OFF creates clean, crisp bridge undersides."],
              ["Layer Height on Overhangs", "Thinner layers (0.12–0.16 mm)", "Lower layer height with 0.45 mm width dramatically increases layer-to-layer overlap."],
              ["Overhang / Bridge Cooling", "Part Fan 100% (PLA) • 60–80% (PETG)", "Full fan blasts freeze unsupported strands before gravity pulls them down."],
              ["Bottom Chamfer vs Fillet", "Use 45° Chamfer on bottom edges", "Bottom fillets start near 80° (guaranteed curl); 45° chamfers print razor clean."],
            ],
        tip: pl
          ? "Masz nawis na jednym fragmencie wysokiego modelu? Użyj Adaptive Layer Height (klawisz Variable Layer Height) tylko na strefie nawisu!"
          : "Steep overhang on just one band of a tall model? Paint finer layers with Variable Layer Height right on that band only!",
      },
      {
        id: "print_in_place",
        cat: pl ? "🦾 Print-in-Place & Flexi" : "🦾 Print-in-Place & Flexi",
        title: pl
          ? "🦾 Modele Ruchome Print-in-Place, Smoki Flexi i Zawiasy"
          : "🦾 Print-in-Place Articulated Models, Flexi Dragons & Hinges",
        headers: pl ? ["Parametr", "Wartość", "Po co"] : ["Setting", "Value", "Purpose"],
        rows: pl
          ? [
              ["Prędkość 1. warstwy", "30–40 mm/s (wolno!)", "Dziesiątki małych segmentów (łuski, łapki) muszą przykleić się jak skała."],
              ["Elephant Foot Compensation", "0.15–0.20 mm", "Zapobiega rozlaniu 1. warstwy, które skleja przeguby i zawiasy w jeden blok!"],
              ["Brim przy Flexi", "Tylko Outer Brim (lub brak!)", "NIGDY Brim wewnętrzny — zaklei szczeliny między segmentami i zepsuje ruch."],
              ["XY Hole / Contour Compensation", "XY Contour -0.04 mm (gdy za ciasno)", "Gdy zawiasy są sklejone po wydruku, delikatny minus na konturze uwalnia wszystkie luzy."],
              ["Z-Hop przy retrakcji", "0.4 mm (Auto / Spiral)", "Dysza nie zahacza o lekko podwinięte kolce ogona czy małe ogniwa."],
              ["Szew (Seam Position)", "Aligned / Back (z dala od osi)", "Losowy szew potrafi wrzucić kropelkę plastiku prosto w szczelinę zawiasu."],
              ["Skalowanie w dół (Uwaga!)", "Nie skaluj poniżej 75–80%", "Skalując model 50%, zmniejszasz też luz 0.30 mm → 0.15 mm i segmenty się zespawają!"],
            ]
          : [
              ["First Layer Speed", "30–40 mm/s (slow!)", "Dozens of tiny footprints (scales, feet, links) must lock onto the PEI plate solidly."],
              ["Elephant Foot Compensation", "0.15–0.20 mm", "Prevents first-layer squish from fusing articulated joints and hinge clearances."],
              ["Brim on Flexi Models", "Outer Brim Only (or None!)", "NEVER use inner brim — it welds inside joint clearances and ruins articulation."],
              ["XY Contour Compensation", "-0.04 mm (if joints fuse)", "If hinges stick together, a tiny negative XY contour compensation frees every joint."],
              ["Z-Hop on Retraction", "0.4 mm (Auto / Spiral)", "Stops the nozzle from clipping curled tail spikes or knocking small links off the bed."],
              ["Seam Position", "Aligned / Back (away from pins)", "Random seams can drop tiny blobs right inside tight hinge clearances."],
              ["Scaling Down Warning", "Avoid scaling below 75–80%", "Scaling a model to 50% shrinks 0.30 mm joint clearance to 0.15 mm — joints fuse solid!"],
            ],
        warn: pl
          ? "Przed drukiem smoka Flexi ZAWSZE umyj płytę PEI ciepłą wodą z płynem do naczyń — jeden tłusty ślad palca odklei ogniwo w 4. godzinie!"
          : "ALWAYS dish-soap wash your PEI plate before a multi-hour Flexi dragon — one invisible fingerprint pops a tiny link loose at hour 4!",
      },
      {
        id: "vase_fuzzy_textures",
        cat: pl ? "🏺 Waza i Fuzzy Skin" : "🏺 Vase Mode & Fuzzy Skin",
        title: pl
          ? "🏺 Spiral Vase Mode (Wazy) i Tekstury Fuzzy Skin (Skóra/Odlew)"
          : "🏺 Spiral Vase Mode & Fuzzy Skin Surface Textures",
        headers: pl ? ["Przepis / Parametr", "Wartość", "Efekt wizualny"] : ["Recipe / Setting", "Value", "Visual Effect"],
        rows: pl
          ? [
              ["Spiral Vase — gruba ściana!", "Outer Wall Width 0.65–0.85 mm (dysza 0.4!)", "Sztywna, szczelna waza z 1 ciągłej ścieżki — zero szwu, wydruk w 40 min!"],
              ["Spiral Vase — dno i temp", "Bottom Layers 4–6 • Temp +10°C", "Daje mocne, wodoszczelne dno i idealne zlanie szerokiej ścieżki 0.8 mm."],
              ["Fuzzy Skin: Matowa skóra / Guma", "Point dist 0.25 mm • Thickness 0.12 mm", "Subtelna tekstura proszkowego lakieru — całkowicie ukrywa linie warstw i szwy!"],
              ["Fuzzy Skin: Żeliwo / Piaskowany metal", "Point dist 0.40 mm • Thickness 0.25 mm", "Wygląda jak odlew lub obudowa profesjonalnego elektronarzędzia."],
              ["Fuzzy Skin: Radełkowany uchwyt", "Point dist 0.60 mm • Thickness 0.35 mm", "Antypoślizgowy chwyt na rękojeści, pokrętła i osłony narzędzi."],
              ["Malowanie Fuzzy Skin (Modifier)", "Tylko na uchwycie / korpusie", "Wstaw modyfikator lub maluj Fuzzy Skin — gwinty i napisy pozostają gładkie!"],
              ["Top Surface Pattern (Dekor)", "Hilbert Curve / Octagram Spiral", "Efektowne, artystyczne wzory na płaskich pokrywkach i podstawkach."],
            ]
          : [
              ["Spiral Vase — Thick Wall Trick", "Outer Wall Width 0.65–0.85 mm (0.4 nozzle!)", "Rigid, watertight vase from one seamless spiral — zero Z-seam, prints in ~40 min!"],
              ["Spiral Vase — Bottom & Temp", "Bottom Layers 4–6 • Nozzle +10C", "Builds a leak-free base and ensures strong fusion for wide 0.8 mm extrusions."],
              ["Fuzzy Skin: Fine Powder-Coat", "Point dist 0.25 mm • Thickness 0.12 mm", "Subtle matte texture that completely erases layer lines and vertical seams!"],
              ["Fuzzy Skin: Cast Iron / Tool", "Point dist 0.40 mm • Thickness 0.25 mm", "Looks like sand-cast metal or an injection-molded power tool housing."],
              ["Fuzzy Skin: Aggressive Grip", "Point dist 0.60 mm • Thickness 0.35 mm", "High-friction non-slip grip for handles, knobs, and ergonomic grips."],
              ["Selective Fuzzy Skin (Modifier)", "Apply via Modifier / Paint-on", "Keep threads, mating faces, and logos smooth while texturing only the grip area!"],
              ["Decorative Top Surface", "Hilbert Curve / Octagram Spiral", "Eye-catching geometric textures on flat coasters, lids, and boxes."],
            ],
        tip: pl
          ? "Przy Spiral Vase z szerokością 0.8 mm ogranicz prędkość ściany do 45–60 mm/s, żeby nie przekroczyć Max Volumetric Speed dyszy!"
          : "When printing Spiral Vase at 0.8 mm width, cap wall speed at 45–60 mm/s so you stay comfortably under the hotend's Max Volumetric Speed!",
      },
      {
        id: "tpu_flexible_pro",
        cat: pl ? "🛞 TPU i Elastyczne" : "🛞 TPU & Flexibles",
        title: pl
          ? "🛞 Druk TPU i Filamentów Elastycznych (85A, 90A, 95A, 68D)"
          : "🛞 Mastering TPU & Flexible Filaments (85A, 90A, 95A, 68D)",
        headers: pl ? ["Parametr", "Wartość", "Kluczowa zasada"] : ["Setting", "Value", "Key Rule"],
        rows: pl
          ? [
              ["Zasilanie TPU (AMS vs Zewn.)", "Zewn. szpula (NIE zwykły AMS!)", "Zwykłe TPU 95A/85A zakleszczy rurki AMS; w AMS działa tylko sztywne 'TPU for AMS' (68D)."],
              ["Suszenie TPU przed drukiem", "55°C przez 8 godzin (OBOWIĄZKOWO)", "Mokre TPU bąbelkuje, strzela, tworzy chropowatą gąbkę i masowe nitki!"],
              ["Max Volumetric Speed (TPU)", "2.5–3.5 mm³/s (HF: do 6 mm³/s)", "Zbyt szybkie pchanie gnie miękki filament w ekstruderze i kończy się zatorem."],
              ["Retrakcja & Avoid Crossing Walls", "Retract 0.4–0.8 mm • Avoid Crossing ON", "Krótka retrakcja + jazda wewnątrz ścian niemal do zera tnie nitkowanie TPU."],
              ["Ochrona płyty Smooth PEI!", "Klej w sztyfcie jako ROZDZIELACZ!", "TPU potrafi zwulkanizować się ze Smooth PEI i wyrwać powłokę — na Textured PEI odchodzi łatwiej."],
              ["Skala twardości Shore", "85A miękki • 95A etui/odboje • 68D twardy", "95A jest najbardziej uniwersalny; 85A wymaga ultrawolnych 15–20 mm/s i zero oporu szpuli."],
              ["Regulacja miękkości wydruku", "2 ściany + 10% Gyroid = gąbka", "Twardość gotowej części kontrolujesz liczbą ścian i % wypełnienia Gyroid/Crosshatch!"],
            ]
          : [
              ["Feeding TPU (AMS vs External)", "External Spool (NOT standard AMS!)", "Soft 85A–95A TPU jams AMS feeders; only rigid 'TPU for AMS' (68D) works in AMS."],
              ["Pre-Print Drying", "55C for 8 hours (MANDATORY)", "Wet TPU pops, foams, leaves rough pimples, and strings heavily across every gap."],
              ["Max Volumetric Speed", "2.5–3.5 mm³/s (TPU HF: up to 6 mm³/s)", "Pushing too fast buckles soft filament inside the extruder gears."],
              ["Retraction & Crossing Walls", "Retract 0.4–0.8 mm • Avoid Crossing ON", "Short retraction + keeping travels inside walls eliminates 90% of TPU stringing."],
              ["Smooth PEI Protection", "Glue stick as RELEASE AGENT!", "TPU bonds ferociously to Smooth PEI and can rip the sheet — Textured PEI releases safer."],
              ["Shore Hardness Guide", "85A soft • 95A cases/bumpers • 68D rigid", "95A is the easiest all-rounder; 85A needs 15–20 mm/s and a low-friction bearing holder."],
              ["Tuning Part Squishiness", "2 walls + 10% Gyroid = squishy", "Dial exact flexibility using wall count + Gyroid/Crosshatch infill density (5%–40%)."],
            ],
        warn: pl
          ? "Po druku miękkiego TPU zdejmij resztki z rurki PTFE i zamontuj szpulę na łożyskowanym uchwycie — duże tarcie szpuli rozciąga TPU jak gumkę!"
          : "Mount soft TPU on a low-friction bearing spool holder — high spool drag stretches TPU thin and causes under-extrusion!",
      },
      {
        id: "cf_gf_engineering",
        cat: pl ? "🧬 Kompozyty CF/GF & PA" : "🧬 CF/GF & Engineering",
        title: pl
          ? "🧬 Kompozyty z Włóknem Węglowym/Szklanym (PLA-CF, PETG-CF, PA6-CF, PPA)"
          : "🧬 Carbon/Glass Fiber Composites & Engineering Polymers (CF/GF/PA/PPA)",
        headers: pl ? ["Wymaganie / Proces", "Wartość", "Dlaczego krytyczne"] : ["Requirement / Process", "Value", "Why It's Critical"],
        rows: pl
          ? [
              ["Dysza i zębatki ekstrudera", "Hardened Steel (Stal hartowana!)", "Włókna CF/GF ścierają mosiężną lub nierdzewną dyszę w pół szpuli!"],
              ["Średnica dyszy pod CF/GF", "0.4 mm (Bambu CF) • 0.6 mm (inne/GF)", "Dysza 0.6 mm eliminuje zatory od długich włókien i skraca czas druku o 40%."],
              ["Suszenie PA6-CF / PAHT-CF", "80–90°C przez 8–12 h + druk z dryboxa", "Nylon chłonie wodę z powietrza w 30 minut — bez suszenia paruje i traci 50% wytrzymałości."],
              ["Wyżarzanie (Annealing) w piecu", "PA-CF: 80–100°C / 6h • PLA: 70°C / 2h", "Podnosi odporność termiczną (HDT) nawet o +40–60°C i redukuje naprężenia wewnętrzne."],
              ["Komora i płyta pod PA/PC", "Komora 55–65°C • Engineering/Textured + klej", "Wygrzej stół 100°C przez 15 min przed startem — stabilizuje komorę i blokuje warping."],
              ["Kondycjonowanie Nylonu (PA6)", "Po druku odczekaj 48h (lub wilgoć)", "Świeżo wysuszony PA6-CF jest twardy ale kruchy; po wchłonięciu ~2% wilgoci zyskuje udarność!"],
              ["Bezpieczeństwo włókien CF", "Nie dotykaj gołą skórą przy szlifowaniu", "Mikrowłókna wbijają się w skórę — szlifuj na mokro w rękawiczkach lub lakieruj."],
            ]
          : [
              ["Nozzle & Extruder Gears", "Hardened Steel (Mandatory!)", "Carbon/glass fibers grind through brass or stainless nozzles in half a spool!"],
              ["Nozzle Size for CF/GF", "0.4 mm (Bambu CF) • 0.6 mm (heavy CF/GF)", "0.6 mm nozzles prevent fiber clogs and slash engineering print times by ~40%."],
              ["Drying PA6-CF / PAHT-CF", "80–90C for 8–12h + print from drybox", "Nylon absorbs room humidity in 30 minutes — wet PA steams and loses half its strength."],
              ["Oven Annealing", "PA-CF: 80–100C / 6h • PLA: 70C / 2h", "Boosts Heat Deflection Temp (HDT) by +40–60C and relieves internal print stress."],
              ["Chamber & Bed Prep (PA/PC)", "Chamber 55–65C • Glue stick + 8 mm Brim", "Heat-soak bed at 100C for 15 min before starting to stabilize chamber and stop warp."],
              ["Nylon Moisture Conditioning", "Let PA6-CF rest 48h after printing", "Bone-dry PA6 is stiff but brittle; absorbing ~2% ambient moisture unlocks huge impact toughness."],
              ["Fiber Handling Safety", "Wet-sand with gloves or clear-coat", "Micro carbon/glass splinters irritate skin — avoid dry-sanding CF/GF barehanded."],
            ],
        tip: pl
          ? "PETG-CF i ABS-GF wyglądają obłędnie matowo i niemal całkowicie ukrywają linie warstw — idealne na obudowy i uchwyty do auta!"
          : "PETG-CF and ABS-GF hide layer lines with a stealth matte finish — unbeatable for automotive brackets and industrial enclosures!",
      },
      {
        id: "post_processing",
        cat: pl ? "🖌️ Post-Processing" : "🖌️ Post-Processing",
        title: pl
          ? "🖌️ Szlifowanie, Klejenie, Podkład i Malowanie Wydruków 3D"
          : "🖌️ Sanding, Gluing, Priming & Painting 3D Prints",
        headers: pl ? ["Etap / Technika", "Materiał / Narzędzie", "Wskazówka Pro"] : ["Step / Technique", "Material / Tool", "Pro Tip"],
        rows: pl
          ? [
              ["Szlifowanie PLA na mokro!", "Papier wodny 120 → 240 → 400 → 800", "Na sucho PLA topi się od tarcia i zapycha papier — woda chłodzi i daje gładkość lustra."],
              ["Szpachlówka w sprayu", "Filler Primer (akrylowy podkład wypełniający)", "2 cienkie warstwy + mokre szlifowanie 400 usuwa 99% linii warstw przed malowaniem."],
              ["Klejenie PLA / PETG", "Cyjanoakryl (żel) + Aktywator / 3D Gloop", "Klej CA + szczypta sody oczyszczonej błyskawicznie wypełnia i spawa szpary."],
              ["Spawanie ABS / ASA", "Aceton lub „ABS Slurry” (ABS + aceton)", "Rozpuszcza plastik i tworzy chemiczną spoinę mocniejszą niż sama warstwa!"],
              ["Wygładzanie żywicą UV", "Cienka warstwa żywicy UV + lampa 405 nm", "W 3 minuty zalewa wszystkie warstwy na hełmach i figurkach — potem lekko zmatowić 600."],
              ["Usuwanie nitek (Stringing)", "Opalarka 250°C (1–2 s z daleka)", "Rozpuszcza pajęczynki bez topienia detalu — usuwa też białe ślady po zginaniu PLA!"],
              ["Zabezpieczenie farby", "Lakier bezbarwny Mat / Satyna / Połysk", "Matowy lakier akrylowy chroni figurki przed ścieraniem i nadaje profesjonalny wygląd."],
            ]
          : [
              ["Wet Sanding PLA", "Wet sandpaper 120 → 240 → 400 → 800", "Dry sanding friction melts PLA and gums up paper — water keeps it cool and glass-smooth."],
              ["Filler Primer", "Automotive High-Build Filler Primer", "2 light coats + 400-grit wet sanding erases 99% of FDM layer lines before color coats."],
              ["Gluing PLA / PETG", "Gel CA Superglue + Activator / 3D Gloop", "CA glue + a pinch of baking soda creates an instant rock-hard gap filler."],
              ["Welding ABS / ASA", "Acetone or 'ABS Slurry' (scraps+acetone)", "Chemically fuses parts into a single solid piece stronger than raw layer adhesion!"],
              ["UV Resin Smoothing", "Thin brush coat UV resin + 405 nm lamp", "Fills helmet/prop layer lines in 3 minutes — lightly wet-sand 600 grit before priming."],
              ["Blushing & Fuzz Fix", "Heat gun / mini torch (quick 1s sweep)", "Vapors fine stringing and instantly erases white stress marks from snapped supports!"],
              ["Protective Clear Coat", "Matte / Satin / Gloss Acrylic Varnish", "Seals acrylic paints against hand oils and gives props a factory-finished sheen."],
            ],
        tip: pl
          ? "Chcesz efekt chromu lub starego brązu? Pomaluj czarnym połyskiem, a na krawędzie nałóż palcem wosk metaliczny (Rub 'n Buff)!"
          : "Want realistic weathered metal? Base-coat gloss black, then dry-brush or finger-rub metallic wax (Rub 'n Buff) onto raised edges!",
      },
      {
        id: "cad_dfm_rules",
        cat: pl ? "📐 Projektowanie CAD/DFM" : "📐 CAD & DFM Design",
        title: pl
          ? "📐 Złote Zasady Projektowania pod Druk 3D (CAD & DFM)"
          : "📐 Golden Rules of Designing Parts for FDM (CAD & DFM)",
        headers: pl ? ["Zasada CAD", "Wymiar / Reguła", "Korzyść w druku"] : ["CAD Rule", "Dimension / Rule", "Printing Benefit"],
        rows: pl
          ? [
              ["Grubość ścian = wielokrotność dyszy", "1.68 mm (4×0.42) lub 2.52 mm (6×0.42)", "Zero zbędnego Gap Fill, maksymalna sztywność i o 30% szybszy druk!"],
              ["Otwory poziome (Teardrop)", "Kształt łezki (góra 45°) zamiast koła", "Poziome otwory pod śruby drukują się okrągłe bez zwisania i bez podpór!"],
              ["Pływające zagłębienie pod łeb śruby", "1 warstwa mostu (0.20 mm) pod otworem", "Tzw. sacrificial bridge — zero podpór wewnątrz kieszeni, po druku przebijasz śrubą."],
              ["Faza 45° na styku ze stołem", "Chamfer 0.8–1.5 mm zamiast Fillet", "Eliminuje stopę słonia i brzydkie zwisanie na pierwszych 5 warstwach."],
              ["Zatrzaski (Snap-Fits)", "Drukuj płasko w osi XY (NIGDY w Z!)", "Zatrzask w osi Z pęknie wzdłuż warstw przy 1. kliknięciu; w XY wytrzyma tysiące cykli."],
              ["Kierunek obciążeń", "Siła rozciągająca wzdłuż warstw (XY)", "Druk FDM jest 2–3× mocniejszy w XY niż na rozrywanie między warstwami Z."],
              ["Format eksportu z CAD", "Zawsze .STEP (NIE .STL!)", "Bambu Studio i OrcaSlicer natywnie czytają .STEP — idealne łuki bez trójkątnych schodków!"],
            ]
          : [
              ["Wall Thickness = Nozzle Multiple", "1.68 mm (4×0.42) or 2.52 mm (6×0.42)", "Zero slow gap-fill wiggle, peak structural rigidity, and ~30% faster prints!"],
              ["Horizontal Holes (Teardrop)", "45° teardrop peak at top of circle", "Horizontal bolt holes print dimensionally accurate with zero droop and zero supports."],
              ["Floating Counterbore Trick", "1-layer (0.20 mm) sacrificial bridge", "Print upside-down screw pockets without supports, then poke through with the bolt!"],
              ["Bed-Side Edge Relief", "0.8–1.5 mm 45° Chamfer (never Fillet)", "Kills elephant foot and eliminates ugly curled overhangs on the bottom 5 layers."],
              ["Cantilever Snap-Fits", "Orient flat on XY plane (NEVER Z!)", "Z-oriented snaps shear along layer lines on click #1; XY snaps survive thousands of flexes."],
              ["Load Path Orientation", "Align tensile stress along XY layers", "FDM parts are 2–3× stronger along XY extrusions than pulling layers apart in Z."],
              ["CAD Export Format", "Always export .STEP (not .STL!)", "Bambu Studio & OrcaSlicer slice .STEP natively — silky true arcs with zero polygon facets!"],
            ],
        tip: pl
          ? "Dodawaj pionowe żeberka (ribs) lub zaokrąglenia (fillets) w wewnętrznych narożnikach 90° — w CAD w osi XY likwidują koncentrację naprężeń!"
          : "Add internal fillets/gussets to 90° corners along the XY plane — they drastically multiply bracket strength for almost zero extra filament!",
      },
      {
        id: "watertight_foodsafe",
        cat: pl ? "💦 Wodoszczelność i Żywność" : "💦 Watertight & Food-Safe",
        title: pl
          ? "💦 Wydruki Wodoszczelne, Doniczki i Bezpieczny Kontakt z Żywnością"
          : "💦 Watertight Prints, Planters & Food-Safe Best Practices",
        headers: pl ? ["Parametr / Zasada", "Ustawienie", "Dlaczego działa"] : ["Parameter / Rule", "Setting", "Why It Works"],
        rows: pl
          ? [
              ["Ściany i dno (Wodoszczelność)", "4–5 ścian • 5–6 warstw dna", "Eliminuje mikropory; woda najczęściej przecieka właśnie na styku dna ze ścianą!"],
              ["Lekkie nadlewanie (Flow) + Temp", "Flow Ratio +3–5% (1.03) • Temp +10°C", "Wciska stopiony plastik w szczeliny między ścieżkami i poprawia zgrzew warstw."],
              ["Szerokość ścieżki", "0.48–0.52 mm na dyszy 0.4 mm", "Mocniejsze dociśnięcie ścieżek do siebie niż przy standardowych 0.42 mm."],
              ["Szew (Seam) w naczyniach", "Scarf Seam ON lub Random Seam", "Zwykły pionowy szew w linii tworzy mikro-szczelinę od góry do dołu."],
              ["Najlepsze materiały na wodę", "PETG / PP / ASA (lepsze niż PLA)", "PLA po miesiącach w wilgoci traci sztywność; PETG i PP są obojętne i trwałe."],
              ["Higiena przy żywności (Uwaga!)", "Uszczelnij żywicą epoksydową FDA", "Gołe wydruki FDM mają mikroszczeliny między warstwami, gdzie mnożą się bakterie!"],
              ["Dysza do foremek / żywności", "Stal nierdzewna (Stainless Steel)", "Zwykłe dysze mosiężne mogą zawierać śladowy ołów; stal nierdzewna jest bezpieczna."],
            ]
          : [
              ["Walls & Bottom (Watertight)", "4–5 walls • 5–6 bottom layers", "Eliminates pinholes; leaks most commonly form right where bottom layers meet walls."],
              ["Slight Over-Extrusion + Heat", "Flow Ratio +3–5% (1.03) • Temp +10C", "Forces molten plastic into micro-voids and maximizes inter-layer melt bonding."],
              ["Wider Line Width", "0.48–0.52 mm on a 0.4 mm nozzle", "Squishes adjacent lines tighter together than default 0.42 mm extrusion width."],
              ["Watertight Seam Strategy", "Scarf Seam ON or Random Seam", "Aligned vertical seams leave a continuous pinhole seam from base to rim."],
              ["Best Waterproof Polymers", "PETG / PP / ASA (over PLA)", "PLA degrades slowly in standing water; PETG and PP stay tough and waterproof long-term."],
              ["Food-Safe Hygiene Rule", "Seal with FDA food-safe epoxy", "Raw FDM layer grooves trap moisture and bacteria — seal for reusable foodware or treat as single-use."],
              ["Food-Contact Nozzle", "Stainless Steel nozzle", "Standard brass nozzles can contain trace lead; stainless steel avoids lead contamination."],
            ],
        warn: pl
          ? "NIGDY nie myj PLA ani zwykłego PETG w zmywarce (65–70°C) — wyjdą zdeformowane! Do zmywarki nadaje się tylko ASA, PC lub wyżarzony HT-PLA."
          : "NEVER put PLA or standard PETG in a dishwasher (65–70C) — they will warp! Only ASA, PC, or annealed HT-PLA survives hot wash cycles.",
      },
      {
        id: "gridfinity_multiboard",
        cat: pl ? "🗂️ Gridfinity & Multiboard" : "🗂️ Gridfinity & Multiboard",
        title: pl
          ? "🗂️ Gridfinity, Multiboard i IKEA Skådis — Szybki Druk Organizacji"
          : "🗂️ Gridfinity, Multiboard & IKEA Skådis Organization Presets",
        headers: pl ? ["System / Element", "Optymalne ustawienia", "Oszczędność i trwałość"] : ["System / Part", "Optimal Settings", "Savings & Strength"],
        rows: pl
          ? [
              ["Gridfinity Bins (Pojemniki)", "2 ściany • 0.28 mm • 10% Lightning/Gyroid", "Każdy pojemnik jest 2× szybszy i zużywa o 35% mniej filamentu, a nadal sztywny."],
              ["Gridfinity z dyszą 0.6 mm", "Layer 0.30 mm • Line width 0.65 mm", "Szuflada na 20 pojemników drukuje się w 1 dzień zamiast 3!"],
              ["Gridfinity Magnesy 6×2 mm", "Otwór press-fit 6.15 mm (bez kleju!)", "Skalibruj XY Hole Comp raz, a magnesy wciskasz na klik bez brudzenia klejem."],
              ["Multiboard Tiles (Płytki ścienne)", "3 ściany • 15% Infill • 0.20 mm", "Oficjalna specyfikacja — 2 ściany pękają przy wkręcaniu ciężkich zatrzasków!"],
              ["Multiboard Stack Printing!", "Stos 4–8 płytek z pauzą / Ironing 0.2 mm", "Puszczasz na noc stos 6 płytek jedna na drugiej (PLA+PETG separacja) — zero pracy!"],
              ["IKEA Skådis (Haczyki)", "Drukuj NA BOKU (nie pionowo!)", "Haczyk drukowany na boku ma ciągłe włókna przez całe zgięcie — wytrzymuje 5× większy ciężar."],
              ["Wypełnienie dla szuflad", "Cross Hatch 10% lub Adaptive Cubic", "Zero grzechotania dyszy na dużych płaskich dnach przy szybkich ruchach."],
            ]
          : [
              ["Gridfinity Bins", "2 walls • 0.28 mm • 10% Lightning/Gyroid", "2× faster and 35% less filament per bin while staying plenty rigid for drawers."],
              ["Gridfinity with 0.6 mm Nozzle", "0.30 mm layer • 0.65 mm line width", "Print an entire 20-bin workshop drawer in a single day instead of three!"],
              ["Gridfinity 6×2 mm Magnets", "Press-fit 6.15 mm hole (glue-free!)", "Dial XY Hole Comp once and press magnets straight in cleanly with zero superglue mess."],
              ["Multiboard Wall Tiles", "3 walls • 15% Infill • 0.20 mm layer", "Official spec — 2 walls snap when torquing heavy snaps and pegboard bolts!"],
              ["Multiboard Overnight Stacks", "4–8 stacked tiles (PLA/PETG separator)", "Print a 6-tile stack overnight on a single plate and peel them apart cleanly in the morning."],
              ["IKEA Skådis Hooks", "Print FLAT on their side!", "Side-printed hooks align continuous extrusions around the hook bend — 5× load capacity."],
              ["Large Base Infill", "Cross Hatch 10% or Adaptive Cubic", "Zero nozzle scraping on wide flat bin bottoms during high-speed travel moves."],
            ],
        tip: pl
          ? "Do szuflad użyj cienkiej podstawy Gridfinity Lite (baseplate bez magnesów) — 14 g filamentu zamiast 45 g na kratkę 4×4!"
          : "For drawers that don't tip over, print skeletonized Gridfinity Lite baseplates — 14 g instead of 45 g per 4×4 grid!",
      },
      {
        id: "cosplay_large_parts",
        cat: pl ? "🛡️ Cosplay i Duże Modele" : "🛡️ Cosplay & Large Parts",
        title: pl
          ? "🛡️ Cosplay, Hełmy i Dzielenie Dużych Modeli w Bambu Studio"
          : "🛡️ Cosplay, Helmets & Splitting Oversized Models in Bambu Studio",
        headers: pl ? ["Narzędzie / Ustawienie", "Wartość", "Po co"] : ["Tool / Setting", "Value", "Purpose"],
        rows: pl
          ? [
              ["Narzędzie Cut (klawisz C)", "Cut + Connectors: Dovetail / Dowel", "Bambu Studio samo robi kołki ustalające i jaskółcze ogony — części pasują idealnie!"],
              ["Wypełnienie hełmów (Lekkie)", "Lightning 10–15% lub Support Cubic 8%", "Hełm waży 450 g zamiast 1.1 kg i drukuje się o 40% szybciej."],
              ["Grubość ścian w zbrojach", "3 ściany (0.4 mm) lub 2 ściany (0.6 mm)", "Wystarczający zapas materiału na głębokie szlifowanie szwów bez przetarcia do wypełnienia."],
              ["Pomiar głowy przed drukiem", "Skaluj +10–15 mm luzu na gąbkę", "Wydrukuj najpierw 1-centymetrowy plasterek (ring) na wysokości uszu — test w 20 min!"],
              ["Spawanie łączeń (Plastic Welding)", "Lutownica 220°C + resztki filamentu", "Zgrzewaj szwy od środka hełmu — spoina nie pęknie nawet przy upadku."],
              ["Skierowanie kopuły hełmu", "Otworem w dół + Bloker podpór w środku!", "Kopuła od środka nie wymaga podpór (samonośny łuk) — oszczędzasz 300 g i 8 godzin!"],
              ["PLA+ / PETG na zbroje na słońce", "PETG / ASA (lub PLA+ wyżarzony)", "Zwykłe PLA mięknie w upalnym bagażniku samochodu (55°C) w 15 minut!"],
            ]
          : [
              ["Studio Cut Tool (Key: C)", "Cut + Connectors: Dovetail / Dowel", "Bambu Studio generates precision alignment pins & dovetails automatically when splitting!"],
              ["Lightweight Helmet Infill", "Lightning 10–15% or Support Cubic 8%", "Drops helmet weight from 1.1 kg to ~450 g and cuts print time by ~40%."],
              ["Armor Wall Count", "3 walls (0.4 mm) or 2 walls (0.6 mm)", "Leaves enough plastic thickness for aggressive sanding without breaking through to infill."],
              ["Head Sizing Test Ring", "Slice a 10 mm band at ear level first", "Verify fit (+10–15 mm foam padding) in 20 minutes before committing to a 24h helmet print!"],
              ["Seam Plastic Welding", "Soldering iron 220C + scrap filament", "Weld split seams from the inside — joint won't crack even if dropped on concrete."],
              ["Helmet Dome Support Blocker", "Paint Support Blocker inside dome crown", "Spherical inner domes are self-supporting arches — blocking center supports saves 300 g & 8h!"],
              ["Hot-Weather Armor Filament", "PETG / ASA (avoid plain PLA in cars)", "Plain PLA warps in a hot car trunk (55C) in 15 minutes; PETG holds shape outdoors."],
            ],
        tip: pl
          ? "Włącz 'Save as separate parts' po cięciu narzędziem Cut i rozrzuć połówki na 2 osobne płyty (Plates) w tym samym projekcie .3MF!"
          : "Use 'Split to objects' after cutting and place halves onto separate Build Plates inside the same .3MF project file!",
      },
      {
        id: "gcode_macros_pause",
        cat: pl ? "💻 Pauzy, Magnesy i G-Code" : "💻 Pauses, Magnets & G-Code",
        title: pl
          ? "💻 Pauzy na Warstwie, Ukryte Magnesy, Nakrętki i Triki G-Code"
          : "💻 Layer Pauses, Embedded Magnets, Captive Nuts & G-Code Tricks",
        headers: pl ? ["Technika", "Jak ustawić w Slicerze", "Ważny detal"] : ["Technique", "How to Set in Slicer", "Critical Detail"],
        rows: pl
          ? [
              ["Pauza na włożenie magnesu/nakrętki", "Preview → suwak warstw → PPM → Add Pause", "Ustaw pauzę NA PIERWSZEJ WARSTWIE, która zamyka (przykrywa) kieszeń!"],
              ["Zabezpieczenie magnesu przed dyszą!", "Kropla kleju CA + 0.3 mm luzu góra", "Dysza ze stali hartowanej jest magnetyczna — przyklej magnes, inaczej wyskoczy na dyszę!"],
              ["Sprawdź polaryzację magnesów", "Zaznacz markerem stronę N przed włożeniem", "Włożenie jednego magnesu odwrotnie w zamkniętym wydruku jest nieodwracalne."],
              ["Zmiana koloru bez AMS", "PPM na suwaku warstw → Add Pause / Change Filament", "Drukarka zaparkuje głowicę, wyładujesz szpulę, załadujesz nowy kolor i klikniesz Resume."],
              ["Dodawanie obciążników (śruby/monety)", "Pauza + kieszeń z 0% infill wewnątrz", "Daje wydrukom ciężar „premium” (podstawki, figurki, statywy na telefon)."],
              ["Podgrzanie komory przed ABS/ASA", "Start G-Code lub 10 min stół 100°C", "Wygrzana komora (45–55°C) przed 1. warstwą drastycznie ogranicza odrywanie rogów."],
              ["Smooth Timelapse (Parkowanie)", "Timelapse: Smooth + Prime Tower", "Głowica zjeżdża na bok do każdego zdjęcia — Prime Tower wyciera kroplę po powrocie."],
            ]
          : [
              ["Pause for Magnet / Nut Insert", "Preview → Layer slider → Right-click → Add Pause", "Place the pause ON the first bridging layer that roofs over the cavity!"],
              ["Stop Magnets Jumping to Nozzle!", "Drop of superglue + 0.3 mm top clearance", "Hardened steel nozzles are magnetic — glue magnets down or they snap onto the nozzle!"],
              ["Magnet Polarity Check", "Sharpie-mark the North face beforehand", "One flipped magnet sealed inside a finished print cannot be fixed."],
              ["Manual Color Swap (No AMS)", "Right-click layer slider → Add Pause", "Printer parks toolhead cleanly; unload old spool, load new color, hit Resume."],
              ["Weighted Premium Prints", "Pause + internal cavity for pennies/bolts", "Gives phone stands, bases, and chess pieces a heavy, premium hand feel."],
              ["Chamber Heat-Soak (ABS/ASA)", "Pre-heat bed 100C for 10–15 min", "Pre-warming the chamber to 45–55C before layer 1 eliminates corner lifting."],
              ["Smooth Timelapse Hygiene", "Timelapse: Smooth + Prime Tower ON", "Toolhead parks per layer; Prime Tower wipes ooze clean before touching the model."],
            ],
        warn: pl
          ? "Po włożeniu magnesu lub nakrętki sprawdź palcem, czy element jest MINIMALNIE poniżej powierzchni — wystający 0.2 mm metal zniszczy dyszę!"
          : "Run a finger across any inserted nut or magnet before resuming — metal sitting even 0.2 mm proud will crash and chip your nozzle!",
      },
      {
        id: "maintenance_schedule",
        cat: pl ? "🔧 Harmonogram Konserwacji" : "🔧 Maintenance Schedule",
        title: pl
          ? "🔧 Harmonogram Konserwacji Drukarki (Co 50h – 1000h)"
          : "🔧 Complete Printer Maintenance Schedule (Every 50h – 1000h)",
        headers: pl ? ["Interwał", "Czynność", "Czym i na co uważać"] : ["Interval", "Task", "Supplies & Warning"],
        rows: pl
          ? [
              ["Co 20–50 h", "Mycie płyty PEI + czyszczenie dyszy/wipera", "Ciepła woda + płyn do naczyń; przetrzyj silikonowy wiper ze skrawków."],
              ["Co 50–100 h (P1/X1)", "Czyszczenie prętów karbonowych osi X", "WYŁĄCZNIE alkohol IPA 99% + ściereczka bezpyłowa — NIGDY NIE SMARUJ karbonu!"],
              ["Co 100–150 h", "Smarowanie prowadnic Y/Z i śrub trapezowych", "Olej maszynowy na prowadnice liniowe (A1/Mini), smar litowy/PTFE na śruby Z."],
              ["Co 250 h", "Naciąg pasków XY + Kalibracja rezonansów", "Poluzuj napinacze, przesuń głowicę 5×, dokręć i puść Input Shaping (Calibration)."],
              ["Co 500 h", "Inspekcja rurek PTFE + ostrza noża filamentu", "Wymień przetarte PTFE (4×2.5 mm) i stępione ostrze noża (koszt grosze, ratuje AMS!)."],
              ["Co 500–800 h", "Czyszczenie zębatek ekstrudera + filtra", "Wydmuchaj pył filamentu ze środka ekstrudera; wymień filtr węglowy komory."],
              ["Co 1000 h", "Skarpeta silikonowa + wentylatory chłodzące", "Pęknięta skarpeta powoduje wahania temp dyszy; oczyść łopatki wentylatorów z kurzu."],
            ]
          : [
              ["Every 20–50 h", "Wash PEI plate + inspect nozzle wiper", "Warm water + dish soap; clear plastic strings off the silicone nozzle wiper."],
              ["Every 50–100 h (P1/X1)", "Clean X-axis carbon fiber rods", "99% IPA + lint-free cloth ONLY — NEVER oil or grease carbon rods!"],
              ["Every 100–150 h", "Lubricate Y/Z rails & Z leadscrews", "Light machine oil (WD-40 Specialist / Bambu oil) on linear rails; PTFE grease on Z screws."],
              ["Every 250 h", "Re-tension XY belts + Input Shaping", "Loosen rear tensioners, move toolhead 5×, re-tighten, and run vibration calibration."],
              ["Every 500 h", "Inspect PTFE tubes & filament cutter", "Replace worn 4×2.5 mm PTFE bends and dull cutter blades to prevent random AMS errors."],
              ["Every 500–800 h", "Clean extruder gears & carbon filter", "Brush filament dust off extruder teeth; swap exhausted chamber carbon/HEPA filter."],
              ["Every 1000 h", "Check silicone sock & cooling fans", "Torn socks cause nozzle temp swings; clean dust off hotend and part-cooling fan blades."],
            ],
        tip: pl
          ? "Wszystkie te interwały możesz śledzić automatycznie z licznikiem godzin w zakładce Konserwacja w SpoolPilot!"
          : "Track every one of these intervals automatically by real print hours in SpoolPilot's Maintenance tab!",
      },
      {
        id: "noise_vibration",
        cat: pl ? "🔇 Cisza i Wibracje (VFA)" : "🔇 Noise & Vibration (VFA)",
        title: pl
          ? "🔇 Wyciszanie Drukarki (Nocny Druk) i Walka z Rezonansami VFA"
          : "🔇 Quiet Night Printing & Eliminating VFA Ringing",
        headers: pl ? ["Technika", "Ustawienie / Mod", "Efekt akustyczny / jakości"] : ["Technique", "Setting / Mod", "Acoustic / Quality Effect"],
        rows: pl
          ? [
              ["Płyta chodnikowa 40×40 + pianka", "Ciężka płyta betonowa na piance EVA/gumie", "Najtańszy i NAJLEPSZY mod — odcina 70% basowego dudnienia biurka!"],
              ["Tryb Silent (50% prędkości)", "Włącz na noc z aplikacji / ekranu", "Natychmiast redukuje hałas silników i świst głowicy bez psucia jakości."],
              ["Aux Fan (Boczny wentylator)", "Ogranicz do 0–30% przy PLA", "Aux Fan na 70–100% to najgłośniejszy element P1S/X1C (i powoduje warping lewej strony!)."],
              ["Motor Noise Cancellation", "Uruchom pełną kalibrację w drukarce", "Aktywnie wycisza pisk silników krokowych o ~6–8 dB (niezbędne po aktualizacji firmware)."],
              ["Test VFA (Vertical Fine Artifacts)", "OrcaSlicer → Calibration → VFA Test", "Wskazuje prędkości (często 140–200 mm/s), przy których pionowe ścianki są gładkie jak szkło!"],
              ["Prędkość ścian zewnętrznych", "Unikaj strefy rezonansu 60–100 mm/s", "Paradoksalnie szybsze 150–180 mm/s na CoreXY często daje MNIEJ prążków VFA niż 80 mm/s."],
              ["Nóżki antywibracyjne", "Gumowe stopy Bambu / HULA feet", "Tłumią drgania boczne na lekkich regałach (uwaga: drukarka wizualnie się kołysze — to normalne!)."],
            ]
          : [
              ["Concrete Paver + Foam Pad", "40×40 cm paver sitting on EVA foam", "Cheapest, highest-impact noise mod — kills ~70% of desk resonance boom!"],
              ["Silent Mode (50% Speed)", "Toggle at night from app / touchscreen", "Immediately drops motor whine and toolhead swoosh for bedroom/apartment printing."],
              ["Auxiliary Cooling Fan", "Cap at 0–30% for PLA", "The Aux Fan at 70–100% is the loudest part of P1S/X1C (and causes left-side warping!)."],
              ["Motor Noise Cancellation", "Run full onboard calibration", "Actively cancels stepper motor whine by ~6–8 dB (re-run after firmware updates)."],
              ["VFA Speed Sweep Test", "OrcaSlicer → Calibration → VFA", "Pinpoints exact speeds (often 140–200 mm/s) where vertical walls print ripple-free!"],
              ["Outer Wall Sweet Spot", "Avoid 60–100 mm/s resonance band", "Counter-intuitively, 150–180 mm/s on CoreXY often shows LESS VFA ringing than 80 mm/s."],
              ["Anti-Vibration Feet", "Bambu Rubber Feet / HULA", "Isolates shaky shelves (the printer visibly sways on rubber feet — that's expected!)."],
            ],
        tip: pl
          ? "W SpoolPilot możesz włączyć Ciche Godziny (Quiet Hours) dla powiadomień + Smart Plug Auto-Off po zakończeniu nocnego druku!"
          : "Enable Quiet Hours in SpoolPilot notifications + Smart Plug Night Auto-Off so overnight prints shut down silently once cooled!",
      },
      {
        id: "safety_ventilation",
        cat: pl ? "🛡️ Bezpieczeństwo i Opary" : "🛡️ Safety & Ventilation",
        title: pl
          ? "🛡️ Bezpieczeństwo, Opary VOC / UFP i Filtracja Powietrza"
          : "🛡️ 3D Printing Safety, VOC / UFP Fumes & Air Filtration",
        headers: pl ? ["Materiał / Zagrożenie", "Poziom emisji", "Zalecana ochrona"] : ["Material / Hazard", "Emission Level", "Recommended Protection"],
        rows: pl
          ? [
              ["PLA / PLA Matte / PETG / TPU", "Niskie VOC (głównie laktid + lekkie UFP)", "Wystarczy normalna wentylacja pokoju; w małej sypialni nie śpij tuż obok pracującej drukarki."],
              ["ABS / ASA (Styren!)", "WYSOKIE VOC + zapach + cząstki UFP", "WYŁĄCZNIE zamknięta komora + filtracja węgiel aktywny + HEPA (BentoBox/Nevermore) lub wyciąg za okno!"],
              ["PA (Nylon) / PC / POM", "Wysokie VOC (kaprolaktam / bisfenol)", "Zamknięta komora + aktywny wyciąg rurą na zewnątrz; wietrz po zakończeniu druku."],
              ["Węgiel aktywny (UWAGA!)", "WYŁĄCZNIE Acid-Free (bezkwasowy!)", "Tani węgiel akwariowy/kwasowy powoduje rdzewienie prowadnic liniowych w 2 tygodnie!"],
              ["Zwierzęta domowe (Ptaki!)", "PTFE > 250–260°C jest śmiertelne dla ptaków", "Papugi i kanarki mają ultrawrażliwe płuca — nigdy nie drukuj w tym samym pokoju co ptaki."],
              ["Bezpieczeństwo pożarowe", "Czujnik dymu + Smart Plug + AI Guard", "Czujnik dymu nad drukarką + inteligentne gniazdko z pomiarem mocy to podstawa spokoju."],
              ["Pył ze szlifowania / Żywica", "Maska FFP2/P3 przy szlifowaniu CF/GF", "Zawsze szlifuj na mokro, żeby pył plastiku i włókien węglowych nie unosił się w powietrzu."],
            ]
          : [
              ["PLA / PLA Matte / PETG / TPU", "Low VOC (mild lactide + minor UFP)", "Normal room ventilation is fine; avoid sleeping directly next to a printer in a sealed room."],
              ["ABS / ASA (Styrene!)", "HIGH VOC + odor + UFP particles", "Enclosed chamber ONLY + recirculating carbon+HEPA (BentoBox/Nevermore) or window exhaust!"],
              ["PA (Nylon) / PC / POM", "High VOC (caprolactam / high-temp fumes)", "Enclosed printer with active outdoor ducting; let chamber vent before opening door."],
              ["Activated Carbon Warning!", "Acid-Free pellets ONLY!", "Cheap acid-washed aquarium carbon releases chlorine gas and rusts steel rails in 2 weeks!"],
              ["Pet Birds Safety", "PTFE > 250–260C is lethal to birds", "Parrots and pet birds have ultra-sensitive lungs — never print in the same room as birds."],
              ["Fire & Thermal Safety", "Smoke detector + Smart Plug + AI Guard", "An overhead smoke alarm + power-monitoring Smart Plug is cheap peace of mind."],
              ["Sanding Dust (CF/GF)", "Wet-sand + P2/N95 respirator", "Always wet-sand composites so airborne carbon/glass micro-dust stays trapped in water."],
            ],
        warn: pl
          ? "Po druku ABS/ASA odczekaj 10–15 minut z zamkniętymi drzwiami i włączonym filtrem komory — stężenie styrenu spada wtedy o ~80%!"
          : "Wait 10–15 minutes with the door closed and chamber filter running after ABS/ASA — trapped styrene drops by ~80% before you open up!",
      },
      {
        id: "klipper_nonbambu",
        cat: pl ? "🐙 Klipper & Inne Marki" : "🐙 Klipper & Multi-Vendor",
        title: pl
          ? "🐙 Klipper, Moonraker, Prusa, Creality i Elegoo w SpoolPilot"
          : "🐙 Klipper, Moonraker, Prusa, Creality & Elegoo Quick Guide",
        headers: pl ? ["Funkcja / Komenda", "Ustawienie", "Zastosowanie"] : ["Feature / Command", "Setting", "Use Case"],
        rows: pl
          ? [
              ["Exclude Object (Klipper)", "[exclude_object] w printer.cfg + Slicer", "Pozwala anulować 1 zepsutą część na pełnym stole i uratować pozostałe 11 modeli!"],
              ["Pressure Advance (Klipper)", "TUNING_TOWER / Orca PA Pattern", "Odpowiednik K-Factor w Bambu — usuwa zaokrąglone rogi i wybrzuszenia na szwach."],
              ["Input Shaper (ADXL345)", "SHAPER_CALIBRATE (ZV / MZV / EI)", "Mierzy rezonans ramy akcelerometrem i pozwala drukować 250+ mm/s bez echa (ghosting)."],
              ["KAMP (Adaptive Bed Mesh)", "BED_MESH_CALIBRATE ADAPTIVE=1", "Sonduje siatkę stołu TYLKO pod obszarem wydruku — start w 30 s zamiast 4 min!"],
              ["OrcaSlicer Multi-Vendor", "Jeden slicer dla Bambu + Klipper + Prusa", "SpoolPilot automatycznie synchronizuje profile filamentów do Bambu Studio i OrcaSlicer."],
              ["PrusaLink / OctoPrint API", "Klucz API w zakładce Ustawienia → Flota", "Dodaj Prusa MK4/Core One, Voron, Creality K1/K2 lub Elegoo Centauri do jednej floty!"],
              ["PID Tuning stołu i dyszy", "PID_CALIBRATE HEATER=extruder TARGET=220", "Po każdej zmianie dyszy, termistora lub skarpety silikonowej — stabilizuje temperaturę ±0.2°C."],
            ]
          : [
              ["Exclude Object (Klipper)", "[exclude_object] in printer.cfg + Slicer", "Cancel one failed part mid-print on a crowded plate while saving the other 11 parts!"],
              ["Pressure Advance (Klipper)", "TUNING_TOWER or Orca PA Pattern", "Klipper's equivalent of Bambu K-Factor — eliminates bulging corners and thick seams."],
              ["Input Shaper (ADXL345)", "SHAPER_CALIBRATE (ZV / MZV / EI)", "Measures frame resonance so you can print at 250+ mm/s with zero ghosting/ringing."],
              ["Adaptive Bed Mesh (KAMP)", "BED_MESH_CALIBRATE ADAPTIVE=1", "Probes bed mesh ONLY under the print footprint — starts in 30s instead of 4 minutes!"],
              ["OrcaSlicer Unified Workflow", "One slicer for Bambu + Klipper + Prusa", "SpoolPilot syncs your spool library presets straight into both Bambu Studio and OrcaSlicer."],
              ["Multi-Vendor Fleet Setup", "Settings → Fleet (Moonraker / Octo / Prusa)", "Monitor Bambu Lab, Voron, Creality K1/K2, Prusa MK4/Core One, and Elegoo in one hub!"],
              ["PID Heater Tuning", "PID_CALIBRATE HEATER=extruder TARGET=220", "Run after any nozzle, thermistor, or silicone sock swap to hold ±0.2C temp stability."],
            ],
        tip: pl
          ? "W Klipperze ustaw w slicerze 'Label objects = ON', inaczej Exclude Object nie zobaczy nazw poszczególnych modeli na płycie!"
          : "Enable 'Label objects = ON' in OrcaSlicer, otherwise Klipper's Exclude Object won't see individual model boundaries!",
      },
      {
        id: "pricing_3d_business",
        cat: pl ? "💰 Wycena i Biznes 3D" : "💰 3D Pricing & Business",
        title: pl
          ? "💰 Realistyczna Wycena Wydruków 3D i Rentowność Małej Farmy"
          : "💰 Realistic 3D Print Pricing & Micro-Farm Profitability",
        headers: pl ? ["Składnik kosztu", "Wzór / Stawka", "Uwagi praktyczne"] : ["Cost Component", "Formula / Rate", "Practical Notes"],
        rows: pl
          ? [
              ["Materiał + odpady/purge", "Waga (g) × Cena/g × 1.15", "Zawsze dolicz +15% na wieże czyszczące, podpory, brim i resztki na końcówce szpuli."],
              ["Energia elektryczna", "Godziny × 0.10–0.18 kW × stawka kWh", "A1/A1 Mini ~95 W (PLA), P1S/X1C ~120–160 W (ABS/ASA). Nocna taryfa tnie rachunek o 35%!"],
              ["Amortyzacja drukarki", "1.50–3.00 PLN / godzinę druku", "Pokrywa wymianę dysz, płyt PEI, pasków, PTFE i spłatę maszyny w ~1500–2500 h."],
              ["Margines nieudanych wydruków", "+10–15% do kosztu wytworzenia", "Nawet na niezawodnym Bambu zdarzają się błędy, splątana szpula lub prąd — wlicz to w cenę."],
              ["Praca ręczna (Post-processing)", "Minuty pracy × Twoja stawka/h", "Ściąganie podpór, wklejanie magnesów, pakowanie i kontakt z klientem często kosztują więcej niż filament!"],
              ["Mnożnik sprzedaży (Marża)", "B2C: 3×–5× kosztu • B2B/Serie: 2×–3×", "Uwzględnia prowizje (Allegro/Etsy ~15–20%), podatki, pudełka i reklamacje."],
              ["Zysk na pełnych płytach (Batch)", "12 sztuk na 1 płycie = 1× purge & 1× start", "Przy AMS wielokolorowym 1 sztuka ma 80 g poopa, a 12 sztuk dzieli te same 80 g przez 12 (6.6 g/szt)!"],
            ]
          : [
              ["Filament + Waste Factor", "Grams × Price/g × 1.15", "Always add +15% for supports, purge towers, brims, and unusable spool-end scraps."],
              ["Electricity", "Hours × 0.10–0.18 kW × kWh rate", "A1/A1 Mini averages ~95W (PLA); P1S/X1C ~120–160W (ABS/ASA). Night tariff saves ~35%!"],
              ["Machine Depreciation", "$0.40–$0.80 (1.5–3.0 PLN) / print hour", "Covers nozzles, PEI sheets, belts, PTFE tubes, and printer replacement over ~2,000h."],
              ["Failure / Scrap Buffer", "+10–15% on production cost", "Even on reliable Bambu printers, tangles or power blips happen — price it in upfront."],
              ["Hands-On Labor", "Minutes × your hourly rate", "Support removal, magnet gluing, QC, packing, and messaging often cost more than plastic!"],
              ["Retail Margin Multiplier", "B2C: 3×–5× COGS • B2B Batch: 2×–3×", "Absorbs marketplace fees (Etsy/eBay ~15–20%), boxes, taxes, and occasional replacements."],
              ["AMS Batch Multiplier", "12 copies on 1 plate = 1× purge total", "A single multicolor part wastes 80 g purge; 12 copies split that same 80 g into 6.6 g each!"],
            ],
        tip: pl
          ? "SpoolPilot automatycznie liczy realny koszt filamentu + prądu + amortyzacji w Kalkulatorze Wycen i Klienci / Zamówienia!"
          : "SpoolPilot calculates real filament + power + depreciation + margin automatically in the Cost Calculator & Client Orders tab!",
      },
      {
        id: "bambu_3mf_studio_tips",
        cat: pl ? "📦 .3MF, STEP & Projekty" : "📦 .3MF, STEP & Projects",
        title: pl
          ? "📦 Projekty .3MF, Obiekty vs Złożenia i Higiena MakerWorld"
          : "📦 .3MF Projects, Objects vs Assemblies & MakerWorld Hygiene",
        headers: pl ? ["Funkcja Bambu Studio", "Działanie", "Kiedy używać"] : ["Bambu Studio Feature", "Behavior", "When to Use"],
        rows: pl
          ? [
              ["Save Project (.3mf)", "Zapisuje geometrię + malowanie + ustawienia", "Zawsze zapisuj projekt .3MF (nie samo STL) — wrócisz za miesiąc i odtworzysz identyczny wydruk."],
              ["Import .STEP zamiast .STL", "Prawdziwe krzywe NURBS (tesselacja w slicerze)", "Okrągłe otwory i gładkie łuki bez fasetek/wielokątów — eksportuj .STEP z Fusion/Onshape!"],
              ["Assembly (Złożenie) vs Objects", "Parts trzymają pozycję XYZ w powietrzu", "Użyj 'Load as single object with multiple parts' dla wielokolorowych złożeń i wstawek!"],
              ["Zakładka Global vs Objects", "Nadpisania per-obiekt na tej samej płycie", "Drukuj element A z 6 ścianami (mocny) i element B z 2 ścianami (lekki) w jednym zadaniu!"],
              ["Synchronizacja AMS (Sync)", "Kliknij 'Sync Info from AMS' przed cięciem", "Pobiera aktualne kolory i profile z fizycznych slotów — zero pomyłek slotów przy druku."],
              ["Print Sequence: By Object", "Drukuje 1 cały model, potem następny", "Zero nitek między modelami i w razie błędu tracisz 1 sztukę, nie całą płytę (uwaga na kolizje!)."],
              ["Pobieranie z MakerWorld", "Zawsze sprawdź profil przed drukiem!", "Upewnij się, że profil ma właściwy typ płyty (Textured vs Smooth PEI) i Twoją dyszę!"],
            ]
          : [
              ["Save Project (.3mf)", "Saves mesh + AMS paint + modifiers + settings", "Always save as .3MF (not raw STL) so you can reproduce an identical print months later."],
              ["Import .STEP over .STL", "True smooth curves tessellated cleanly", "Eliminates faceted circles/arcs — export .STEP from Fusion 360, Onshape, or SolidWorks!"],
              ["Assembly vs Separate Objects", "Parts preserve exact floating XYZ offsets", "Choose 'Load as single object with multiple parts' for multi-color or multi-part assemblies."],
              ["Global vs Objects Tab", "Per-object overrides on one plate", "Print bracket A with 6 walls (strong) next to cover B with 2 walls (fast) in one job!"],
              ["Sync Info from AMS", "Click Sync before slicing every job", "Pulls live loaded filaments & colors from AMS slots so you never print on the wrong roll."],
              ["Print Sequence: By Object", "Finishes Part 1 completely before Part 2", "Zero inter-part stringing and a failure only ruins one part (watch gantry clearance!)."],
              ["MakerWorld Profile Check", "Verify Plate Type & Nozzle before hitting Print", "Always confirm the downloaded .3mf matches your actual build plate (Textured vs Smooth) and nozzle!"],
            ],
        tip: pl
          ? "Przeciągnij plik .3MF bezpośrednio do Biblioteki 3D w SpoolPilot — automatycznie wyciągniemy wymiary, miniaturkę i gramaturę!"
          : "Drop any .3MF straight into SpoolPilot's 3D Library — dimensions, thumbnail, and estimated filament grams are extracted automatically!",
      },
      {
        id: "quick_decision_matrix",
        cat: pl ? "🧭 Matryca Wyboru" : "🧭 Quick Decision Matrix",
        title: pl
          ? "🧭 Szybka Matryca Wyboru — Jaki Materiał, Dysza i Ustawienie?"
          : "🧭 Quick Decision Matrix — Which Material, Nozzle & Preset?",
        headers: pl ? ["Potrzeba / Scenariusz", "Najlepszy wybór", "Czego unikać"] : ["Goal / Scenario", "Best Choice", "What to Avoid"],
        rows: pl
          ? [
              ["Na zewnątrz (Słońce, UV, Deszcz)", "ASA (lub PETG przy mniejszym cieple)", "Unikaj PLA (żółknie, mięknie w słońcu) i zwykłego ABS (degradacja UV)."],
              ["Wnętrze samochodu (do 75°C latem)", "ASA / ABS / PC / PA-CF", "NIGDY PLA — w lipcu na desce rozdzielczej wygnie się w banana w 20 minut!"],
              ["Najładniejszy wygląd (ukryte warstwy)", "PLA Matte / PLA-CF / PETG-CF", "Unikaj błyszczącego czarnego PLA Basic (bezlitośnie pokazuje każdą warstwę)."],
              ["Najwyższa udarność i giętkość", "PETG / TPU 95A / PA6-CF / PLA+", "Unikaj zwykłego PLA Silk (ma najsłabsze wiązanie między warstwami — łatwo pęka!)."],
              ["Figurki, biżuteria, mikronapisy", "Dysza 0.2 mm + PLA Matte (0.08 mm)", "Unikaj filamentów CF/Wood/Marble/Glow na dyszy 0.2 mm — natychmiastowy zator!"],
              ["Najszybszy prototyp / duży organizer", "Dysza 0.6 mm + 0.30 mm + PLA Basic/HF", "Unikaj 0.12 mm na dużych pudełkach — druk 3× dłuższy bez żadnej korzyści użytkowej."],
              ["Części w pobliżu elektroniki / grzałek", "ASA / PC / PAHT-CF / ABS-GF", "Unikaj PLA (>55°C) i PETG (>75°C) przy gorących zasilaczach i silnikach krokowych."],
            ]
          : [
              ["Outdoors (UV, Rain, Sun)", "ASA (or PETG for mild sun)", "Avoid PLA (softens/fades outdoors) and raw ABS (yellows & embrittles in UV)."],
              ["Car Interior (up to 75C summer)", "ASA / ABS / PC / PA-CF", "NEVER PLA — a hot summer dashboard melts PLA clips into pretzels in 20 minutes!"],
              ["Cleanest Look (Hidden Layers)", "PLA Matte / PLA-CF / PETG-CF", "Avoid glossy jet-black PLA Basic (spotlights every tiny layer variation)."],
              ["Impact & Drop Toughness", "PETG / TPU 95A / PA6-CF / PLA+", "Avoid PLA Silk for load-bearing parts (weakest inter-layer adhesion of all PLAs!)."],
              ["Miniatures & Micro Text", "0.2 mm nozzle + PLA Matte (0.08 mm)", "NEVER run CF/Wood/Marble/Glow through a 0.2 mm nozzle — instant clog!"],
              ["Fastest Drafts & Large Bins", "0.6 mm nozzle + 0.30 mm + PLA HF/Basic", "Avoid 0.12 mm layers on big boxes — 3× print time with zero functional benefit."],
              ["Near Motors / Warm Electronics", "ASA / PC / PAHT-CF / ABS-GF", "Avoid PLA (>55C) and PETG (>75C) touching hot stepper motors or power supplies."],
            ],
        tip: pl
          ? "Nie wiesz od czego zacząć? Do 80% domowych wydruków wybierz PLA Matte (wygląd) lub PETG HF (wytrzymałość i temperatura)!"
          : "Unsure what to pick? For 80% of daily prints choose PLA Matte (best aesthetics) or PETG HF (toughness & heat resistance)!",
      },
      {
        id: "tree_support_antiknock",
        cat: pl ? "🌲 Łamanie Podpór Drzewiastych" : "🌲 Tree Support Anti-Knock",
        title: pl
          ? "🌲 Łamanie i Przewracanie Podpór Drzewiastych (A1 / A1 mini / P1 / X1) — Kompleksowy Poradnik Naprawy"
          : "🌲 Stopping Broken & Knocked-Over Tree Supports (A1 / A1 mini / P1 / X1) — Complete Anti-Knock Fix Guide",
        headers: pl ? ["Przyczyna / Parametr", "Zalecane Ustawienie", "Dlaczego to naprawia łamanie podpór"] : ["Root Cause / Setting", "Recommended Value", "Why It Stops Snapped Tree Supports"],
        rows: pl
          ? [
              ["#1 Kolizyjne wypełnienie (Grid/Cubic!)", "Zmień na Gyroid lub Cross Hatch", "Wypełnienie Grid/Cubic krzyżuje się na tej samej warstwie i tworzy zgrubienia, o które uderza dysza — wibracja natychmiast łamie wysokie gałęzie!"],
              ["#2 Ścianki gałęzi (Tree Wall Loops)", "2 ścianki (zamiast Auto/1!)", "Domyślna 1 cienka ścianka pęka przy najmniejszym drganiu stołu. 2 ścianki czynią gałęzie 2× sztywniejszymi (+5% filamentu)."],
              ["#3 Styl podpór (Tree Style)", "Tree Strong lub Tree Hybrid", "Zamiast cienkiego Tree Slim wybierz Tree Strong — szerszy pień i łagodniejszy rozkład sił na wysokich figurkach."],
              ["#4 Średnica i kąt gałęzi", "Branch Diameter 2.5–3.5 mm • Angle 6°", "Grubszy rdzeń gałęzi + lekko rozszerzający się stożek nie uginają się podczas przyspieszania stołu Y (A1/A1 mini)."],
              ["#5 Kołnierz podpór (Tree Brim Width)", "8–10 mm (zamiast Auto/0!) • Expansion 6 mm", "Większość „złamanych” podpór tak naprawdę odkleja się od płyty PEI — 8 mm Brim spawa podstawę drzewa jak beton."],
              ["#6 Z-Hop & Omijanie Ścian", "Z-Hop Spiral Lift 0.6 mm + Avoid Crossing Walls ON", "Dysza podnosi się spiralnie przy przeskokach i omija pnie podpór — gotowe w 1 klik w SpoolPilot G-code Studio (Kreator + preset Anti-Knock)!"],
              ["#7 Orientacja modelu na A1 / A1 mini (BEZ zwalniania!)", "Ustaw wysoki model wzdłuż osi Y (0% utraty prędkości)", "Na ruchomym stole (bedslinger) ustawienie długiego boku wzdłuż osi Y zmniejsza bezwładność bez spowalniania druku!"],
              ["#8 Płyta PEI, Nawiew AUX i Wilgoć", "Umyj PEI płynem • AUX 0% • Wysusz szpulę", "Tłusty palec odkleja gałąź; wiatr z AUX podwija gałązkę w górę (dysza ją ścina!), a mokry PETG/PLA tworzy kluski zahaczające dyszę."],
              ["#9 Łatwe odrywanie (Top Z Distance)", "0.20–0.22 mm (warstwa 0.20 mm) • 2 warstwy interfejsu", "Daje idealny balans: podpora trzyma nawis jak skała, a po druku odchodzi czysto bez wyrywania detali modelu."],
            ]
          : [
              ["#1 Crossing Infill (Grid / Cubic!)", "Switch to Gyroid or Cross Hatch", "Grid/Cubic cross themselves on the same layer creating raised ridges that clip the nozzle — the impact immediately snaps tall slender branches!"],
              ["#2 Tree Branch Wall Loops", "2 Wall Loops (instead of Auto/1!)", "A single 0.42 mm wall snaps at the slightest bed jerk. 2 wall loops double branch stiffness for only ~5% extra support filament."],
              ["#3 Tree Support Style", "Tree Strong or Tree Hybrid", "Replace fragile Tree Slim with Tree Strong — wider trunks and stronger base geometry for tall overhangs and figurines."],
              ["#4 Branch Diameter & Flare Angle", "Branch Diameter 2.5–3.5 mm • Angle 6°", "Thicker branch cores + gently flared cones resist whipping during rapid Y-axis bed acceleration on A1 / A1 mini bedslingers."],
              ["#5 Tree Support Brim Width", "8–10 mm (instead of Auto/0!) • Expansion 6 mm", "Most 'broken' supports actually pop off the build plate first — an 8 mm tree brim anchors every trunk solidly to PEI."],
              ["#6 Z-Hop & Avoid Crossing Walls", "0.6 mm Spiral Lift + Avoid Crossing Walls ON", "Lifts the nozzle cleanly above curled tips and routes travels around trunks — 1-click ready in SpoolPilot G-code Studio (Wizard + Anti-Knock preset)!"],
              ["#7 Model Orientation on A1 / A1 mini (ZERO Slowdown!)", "Align tall/narrow parts along the Y-axis (0% speed loss)", "On bedslingers, aligning the long axis with Y cuts whipping inertia without sacrificing print speed!"],
              ["#8 PEI Wash, Aux Fan & Dry Filament", "Dish-soap wash PEI • Aux Fan 0% • Dry spool", "Finger oils detach bases; Aux fan curls branch tips upward into the nozzle path; wet PETG/PLA forms hard blobs that catch branches."],
              ["#9 Clean Release (Top Z-Distance)", "0.20–0.22 mm (at 0.20 mm layer) • 2 Interface Layers", "Holds overhangs firmly without fusing so reinforced Tree Strong supports still snap off cleanly after printing."],
            ],
        tip: pl
          ? "⚡ WBUDOWANE W KAŻDY PROFIL (0% ZWALNIANIA!): Wszystkie 124 profile dysz SpoolPilot (0.2 / 0.4 / 0.6 / 0.8 mm) oraz wszystkie 27 profili filamentów mają teraz FABRYCZNIE wbudowaną pełnopredkościową ochronę Anti-Knock (Tree Strong + 2 ściany + Brim 6–8 mm + kąt 6° + omijanie ścian + Spiral Lift Z-Hop)! Dla gotowych plików .3mf z MakerWorld użyj 1-klikowego presetu '🌲 Podpory Drzewiaste Anty-Łamanie'!"
          : "⚡ BUILT INTO EVERY SINGLE PROFILE (0% SLOWDOWN!): All 124 SpoolPilot nozzle profiles (0.2 / 0.4 / 0.6 / 0.8 mm) and all 27 filament profiles now include full-speed Anti-Knock protection built in (Tree Strong + 2 walls + 6–8 mm brim + 6° flare + avoid crossing walls + Spiral Lift Z-Hop)! For downloaded MakerWorld .3mf files, apply the 1-click '🌲 Tree Support Anti-Knock' preset!",
        warn: pl
          ? "Na Bambu A1 / A1 mini (ruchomy stół Y) ZAWSZE sprawdzaj, czy w projekcie .3mf z MakerWorld ktoś nie zostawił wypełnienia Grid + 1 ścianki na podporach — to przyczyna 8 na 10 połamanych drzew!"
          : "On Bambu A1 / A1 mini bedslingers, ALWAYS check MakerWorld .3mf files — 8 out of 10 broken tree supports come from leftover Grid infill + 1-wall slim trees!",
      },
    ];
  };

  window.STUDIO_MATERIAL_COMPARE = {
    "PLA Basic": { hdt: "55°C", uv: "Low", tough: "★★★☆☆", ease: "★★★★★", ams: "✅ Yes", dry: "50°C / 6h", cost: "$16–24 / 65–95 PLN" },
    "PLA Matte": { hdt: "55°C", uv: "Low", tough: "★★★☆☆", ease: "★★★★★", ams: "✅ Yes", dry: "50°C / 6h", cost: "$19–26 / 75–105 PLN" },
    "PETG HF": { hdt: "72°C", uv: "Good", tough: "★★★★☆", ease: "★★★★☆", ams: "✅ Yes", dry: "65°C / 8h", cost: "$19–28 / 75–110 PLN" },
    ABS: { hdt: "95°C", uv: "Low", tough: "★★★★☆", ease: "★★★☆☆", ams: "✅ Yes (Encl.)", dry: "80°C / 8h", cost: "$20–29 / 80–115 PLN" },
    ASA: { hdt: "100°C", uv: "★★★★★", tough: "★★★★☆", ease: "★★★☆☆", ams: "✅ Yes (Encl.)", dry: "80°C / 8h", cost: "$24–34 / 95–135 PLN" },
    "TPU 95A": { hdt: "60°C", uv: "Good", tough: "★★★★★", ease: "★★★☆☆", ams: "⚠️ External", dry: "55°C / 8h", cost: "$28–38 / 110–150 PLN" },
    "PLA-CF": { hdt: "58°C", uv: "Med", tough: "★★★★☆", ease: "★★★★☆", ams: "✅ Hardened", dry: "55°C / 8h", cost: "$32–42 / 130–170 PLN" },
    "PA6-CF": { hdt: "180°C", uv: "Good", tough: "★★★★★", ease: "★★☆☆☆", ams: "⚠️ Drybox+Hard.", dry: "85°C / 12h", cost: "$55–80 / 220–320 PLN" },
  };

  window.getStudioPrintDoctorData = function (pl) {
    return [
      {
        id: "tree_support_knock",
        icon: "🌲",
        label: pl ? "Łamanie / Przewracanie podpór drzewiastych" : "Broken / Knocked-Over Tree Supports",
        guideId: "tree_support_antiknock",
        base: pl
          ? [
              "ZMIEŃ wypełnienie z Grid/Cubic na Gyroid lub Cross Hatch + włącz 'Avoid crossing walls' (omijanie ścian).",
              "Wzmocnij podpory: Styl 'Tree Strong', Tree Support Wall Loops = 2, Branch Diameter = 3.0 mm, Tree Brim Width = 8 mm!",
              "Włącz Z-Hop 'Spiral Lift 0.5–0.6 mm' (wbudowany w każdy z 27 profili filamentów SpoolPilot + wszystkie 124 profile dysz mają już Anti-Knock BEZ zwalniania prędkości!).",
            ]
          : [
              "SWITCH infill from Grid/Cubic to Gyroid or Cross Hatch + enable 'Avoid crossing walls'.",
              "Reinforce trees: Style = 'Tree Strong', Tree Support Wall Loops = 2, Branch Diameter = 3.0 mm, Tree Brim Width = 8 mm!",
              "Enable Z-Hop 'Spiral Lift 0.5–0.6 mm' (built into all 27 SpoolPilot filament profiles + all 124 nozzle profiles already include Anti-Knock with ZERO slowdown!).",
            ],
        byMat: {
          PLA: pl ? "PLA: Umyj PEI płynem do naczyń • Stół 62–65°C • Aux Fan 0% • Support Speed 80 mm/s." : "PLA: Dish-soap wash PEI • Bed 62–65C • Aux Fan 0% • Support Speed 80 mm/s.",
          PETG: pl ? "PETG: OSUSZ szpulę 65°C/8h (kluski PETG urywają gałęzie!) • Spiral Lift 0.6 mm • Support Speed 65 mm/s." : "PETG: DRY spool 65C/8h (PETG nozzle blobs snap branches!) • Spiral Lift 0.6 mm • Support Speed 65 mm/s.",
          ABS: pl ? "ABS/ASA: Komora min 50°C (skurcz podwija gałęzie w górę!) • Tree Brim 10 mm • Part Fan max 20%." : "ABS/ASA: Chamber ≥50C (shrinkage curls branches up into nozzle!) • Tree Brim 10 mm • Fan ≤20%.",
          TPU: pl ? "TPU: Tree Strong + 2 ściany + Top Z-dist 0.24 mm • Wolne 40 mm/s • Avoid Crossing Walls ON." : "TPU: Tree Strong + 2 walls + Top Z-dist 0.24 mm • Calm 40 mm/s • Avoid Crossing Walls ON.",
          CF: pl ? "CF/GF: Sztywne gałęzie świetnie się trzymają — wystarczy 2 ściany, Brim 8 mm i sucha szpula." : "CF/GF: Stiff fiber branches hold tall heights great — 2 walls, 8 mm brim & dry filament.",
        },
      },
      {
        id: "stringing",
        icon: "🕸️",
        label: pl ? "Nitkowanie (Stringing)" : "Stringing / Oozing",
        guideId: "drying_storage",
        base: pl
          ? [
              "Wysusz szpulę przed drukiem (wilgoć gotuje się w dyszy i wypycha nitki!).",
              "Obniż temperaturę dyszy o -5°C do -10°C i sprawdź Retraction Length (0.8 mm direct drive).",
              "Włącz 'Avoid crossing walls' oraz 'Z-hop = Auto/Spiral 0.4 mm' w zakładce Quality/Others.",
            ]
          : [
              "Dry the spool first (trapped moisture boils inside the nozzle and pushes molten wisps!).",
              "Drop nozzle temp by -5C to -10C and verify Retraction Length (0.8 mm direct drive).",
              "Enable 'Avoid crossing walls' and 'Z-hop = Auto/Spiral 0.4 mm'.",
            ],
        byMat: {
          PLA: pl ? "PLA: 205–215°C • Susz 50°C / 6h • Retract 0.8 mm." : "PLA: 205–215C • Dry 50C / 6h • Retract 0.8 mm.",
          PETG: pl ? "PETG: ZAWSZE susz 65°C / 8h • 235–245°C • Retract 0.8–1.0 mm, Wipe ON." : "PETG: ALWAYS dry 65C / 8h • 235–245C • Retract 0.8–1.0 mm, Wipe ON.",
          ABS: pl ? "ABS/ASA: Susz 80°C / 8h • 250–260°C • Retract 0.8 mm." : "ABS/ASA: Dry 80C / 8h • 250–260C • Retract 0.8 mm.",
          TPU: pl ? "TPU: OBOWIĄZKOWO susz 55°C / 8h • 220–228°C • Avoid Crossing Walls ON + Retract 0.5 mm." : "TPU: MUST dry 55C / 8h • 220–228C • Avoid Crossing Walls ON + Retract 0.5 mm.",
          CF: pl ? "PA/CF: Susz 80–90°C / 10h i drukuj z aktywnego dryboxa!" : "PA/CF: Dry 80–90C / 10h and feed straight from an active drybox!",
        },
      },
      {
        id: "warping",
        icon: "🍌",
        label: pl ? "Odklejone rogi (Warping)" : "Warping / Corner Lift",
        guideId: "adhesion",
        base: pl
          ? [
              "Umyj płytę PEI ciepłą wodą z płynem do naczyń (IPA tylko rozmazuje tłuszcz z palców!).",
              "Dodaj Outer Brim 5–8 mm (Brim-object gap 0.1 mm) lub Mouse Ears na ostrych narożnikach.",
              "Wyłącz Aux Fan (0%) i chłodzenie na pierwszych 3 warstwach ('No cooling for first 3 layers').",
            ]
          : [
              "Wash PEI plate with warm water & dish soap (IPA alone only smears finger oils!).",
              "Add Outer Brim 5–8 mm (0.1 mm gap) or Mouse Ears on sharp model corners.",
              "Turn Aux Fan OFF (0%) and set 'No cooling for first 3 layers'.",
            ],
        byMat: {
          PLA: pl ? "PLA: Stół 60–65°C (Textured PEI) • Aux Fan 0% • Zamknij okno/przeciągi." : "PLA: Bed 60–65C (Textured PEI) • Aux Fan 0% • Block room drafts.",
          PETG: pl ? "PETG: Stół 75–80°C • Wentylator 0% przez 3 warstwy, potem max 40%." : "PETG: Bed 75–80C • Part fan 0% for 3 layers, then max 40%.",
          ABS: pl ? "ABS/ASA: Stół 100°C + wygrzej komorę 15 min (50–60°C) • Drzwi ZAMKNIĘTE • Brim 8 mm." : "ABS/ASA: Bed 100C + 15 min chamber heat-soak (50–60C) • Door CLOSED • 8 mm Brim.",
          TPU: pl ? "TPU: Stół 40–45°C • Wolna 1. warstwa 25 mm/s (bez brima)." : "TPU: Bed 40–45C • Slow 1st layer 25 mm/s (no brim needed).",
          CF: pl ? "PA-CF: Stół 100°C + klej w sztyfcie + komora 60°C + Brim 10 mm!" : "PA-CF: Bed 100C + glue stick + 60C chamber + 10 mm Brim!",
        },
      },
      {
        id: "layershift",
        icon: "📉",
        label: pl ? "Przesunięcie warstw" : "Layer Shift",
        guideId: "infill",
        base: pl
          ? [
              "ZMIEŃ wypełnienie z Grid na Gyroid lub Cross Hatch (Grid uderza dyszą w skrzyżowania!).",
              "Włącz 'Reduce infill retraction = OFF' + 'Z-Hop 0.4 mm' oraz sprawdź naciąg pasków XY.",
              "Upewnij się, że kabel stołu/PTFE ani podwinięty nawis nie blokują ruchu głowicy.",
            ]
          : [
              "SWITCH infill from Grid to Gyroid or Cross Hatch (Grid crosses over itself and clips the nozzle!).",
              "Set 'Reduce infill retraction = OFF' + 'Z-Hop 0.4 mm' and verify XY belt tension.",
              "Check for curled overhangs, snagging PTFE tubes, or loose bed plate alignment.",
            ],
        byMat: {
          PLA: pl ? "PLA: Zwolnij Travel do 400 mm/s i zwiększ chłodzenie nawisów, żeby rogi się nie podwijały." : "PLA: Lower travel to 400 mm/s and boost overhang fan so edges don't curl up into the nozzle.",
          PETG: pl ? "PETG: Oczyść dyszę z klusków (bloby twardnieją i wybijają krok silnika!)." : "PETG: Wipe nozzle blobs — hardened PETG globs catch the nozzle and skip stepper steps!",
          ABS: pl ? "ABS/ASA: Jeśli róg się podwinął w górę, głowica w niego uderzy — najpierw usuń warping." : "ABS/ASA: A warped corner lifting 1 mm will strike the toolhead — fix bed adhesion first.",
          TPU: pl ? "TPU: Sprawdź opór szpuli i zmniejsz Travel Accel do 4000 mm/s²." : "TPU: Reduce spool drag and lower Travel Accel to 4000 mm/s².",
          CF: pl ? "CF: Obniż przyspieszenie ścian do 5000 mm/s² przy ciężkich częściach." : "CF: Cap wall accel to 5000 mm/s² on tall heavy engineering parts.",
        },
      },
      {
        id: "pillowing",
        icon: "🕳️",
        label: pl ? "Dziury na górze (Pillowing)" : "Top Holes / Pillowing",
        guideId: "walls",
        base: pl
          ? [
              "Zwiększ Top Shell Layers do minimum 5 (lub Top Shell Thickness ≥ 1.0 mm).",
              "Podnieś Infill z 5–10% do 15–20% (Gyroid / Adaptive Cubic) pod płaskimi dachami.",
              "Zwiększ chłodzenie (Part Fan) na mostach nad wypełnieniem, żeby nitki nie zapadały się w dół.",
            ]
          : [
              "Increase Top Shell Layers to at least 5 (or Top Shell Thickness ≥ 1.0 mm).",
              "Raise Sparse Infill from 5–10% to 15–20% (Gyroid / Adaptive Cubic) under flat roofs.",
              "Boost Part Fan speed on internal bridges so strands don't sag into infill pockets.",
            ],
        byMat: {
          PLA: pl ? "PLA: 5–6 warstw góry przy 0.16–0.20 mm • Part Fan 100%." : "PLA: 5–6 top layers at 0.16–0.20 mm • Part Fan 100%.",
          PETG: pl ? "PETG: 5 warstw góry • Bridge Fan 70% • Flow Ratio sprawdź kalibracją." : "PETG: 5 top layers • Bridge Fan 70% • Check Flow Ratio calibration.",
          ABS: pl ? "ABS/ASA: 6 warstw góry + 20% Gyroid (niższy nawiew wymaga więcej warstw przykrycia)." : "ABS/ASA: 6 top layers + 20% Gyroid (low fan needs extra layers to bridge cleanly).",
          TPU: pl ? "TPU: 6 warstw góry • 20% Gyroid • Wolny Top Surface 40 mm/s." : "TPU: 6 top layers • 20% Gyroid • Slow Top Surface 40 mm/s.",
          CF: pl ? "CF: 5 warstw góry • Top Surface Width 0.40 mm dla gładkiego dachu." : "CF: 5 top layers • Top Surface Width 0.40 mm for crisp roof finish.",
        },
      },
      {
        id: "overhangs",
        icon: "🌊",
        label: pl ? "Brzydkie nawisy / Mosty" : "Droopy Overhangs / Bridges",
        guideId: "overhangs_bridges",
        base: pl
          ? [
              "Włącz 'Slow down for overhangs' (50% → 25 mm/s, 75% → 15 mm/s) i wyłącz 'Thick bridges'.",
              "Zmień Wall Order na 'Inner/Outer' i zmniejsz wysokość warstwy (0.12–0.16 mm) na strefie nawisu.",
              "Ustaw Bridge Flow 0.88–0.92 oraz max nawiew (Part Fan 100% PLA / 70% PETG) na mostach.",
            ]
          : [
              "Enable 'Slow down for overhangs' (50% → 25 mm/s, 75% → 15 mm/s) and set 'Thick bridges = OFF'.",
              "Switch Wall Order to 'Inner/Outer' and use thinner layers (0.12–0.16 mm) on steep slopes.",
              "Set Bridge Flow 0.88–0.92 and peak fan (100% PLA / 70% PETG) on overhangs.",
            ],
        byMat: {
          PLA: pl ? "PLA: Obniż dyszę do 210°C + Part Fan 100% + otwórz drzwi/pokrywę w P1S/X1C!" : "PLA: Drop nozzle to 210C + Part Fan 100% + crack door/top lid open on P1S/X1C!",
          PETG: pl ? "PETG: 235–240°C • Overhang Fan 75% • Bridge Speed 25 mm/s." : "PETG: 235–240C • Overhang Fan 75% • Bridge Speed 25 mm/s.",
          ABS: pl ? "ABS/ASA: Włącz krótkie podbicie wentylatora (Overhang Fan 40–50%) tylko na mostach!" : "ABS/ASA: Enable targeted Overhang/Bridge Fan 40–50% while keeping normal fan low!",
          TPU: pl ? "TPU: Unikaj nawisów >45° lub użyj Tree Supports z Top Z-dist 0.24 mm." : "TPU: Avoid overhangs >45° or add Tree Supports with 0.24 mm Top Z-distance.",
          CF: pl ? "CF: Włókna węglowe świetnie trzymają nawisy — wystarczy 0.16 mm + 30 mm/s." : "CF: Carbon fiber stiffens overhangs well — 0.16 mm + 30 mm/s prints super crisp.",
        },
      },
      {
        id: "blobs",
        icon: "🫧",
        label: pl ? "Bąble, pryszcze i strzelanie" : "Blobs, Zits & Popping",
        guideId: "drying_storage",
        base: pl
          ? [
              "Słyszysz ciche strzelanie z dyszy? Filament jest MOKRY — wysusz go w suszarce przed drukiem!",
              "Sprawdź czy to nie Random Seam (zmień na Aligned) lub Power-Loss Recovery na wolnej karcie SD.",
              "Zrób kalibrację Flow Ratio (za duży Flow = nadmiar plastiku wyciska się w krosty).",
            ]
          : [
              "Hear faint popping/crackling at the nozzle? Filament is WET — dry it thoroughly first!",
              "Check if Seam Position is 'Random' (switch to Aligned) or if slow SD card stalls moves.",
              "Run Flow Ratio calibration (over-extrusion squeezes excess blobs onto outer walls).",
            ],
        byMat: {
          PLA: pl ? "PLA: Susz 50°C / 6h • Flow 0.96–0.98 • Wyłącz Random Seam." : "PLA: Dry 50C / 6h • Flow 0.96–0.98 • Avoid Random Seam.",
          PETG: pl ? "PETG: #1 przyczyna pryszczy to wilgoć — susz 65°C / 8h + zmniejsz Flow o -2%." : "PETG: #1 cause of zits is moisture — dry 65C / 8h + drop Flow by -2%.",
          ABS: pl ? "ABS/ASA: Susz 80°C / 8h • Sprawdź K-Factor (Pressure Advance)." : "ABS/ASA: Dry 80C / 8h • Calibrate K-Factor (Pressure Advance).",
          TPU: pl ? "TPU: Mokre TPU tworzy pianę i pryszcze po 1 dniu na powietrzu — susz 55°C / 8h!" : "TPU: Wet TPU foams & zits after just 1 humid day — dry 55C / 8h!",
          CF: pl ? "PA/CF: ZAWSZE drukuj z zamkniętego dryboxa po suszeniu 85°C / 10h." : "PA/CF: ALWAYS print from a sealed drybox after drying at 85C / 10h.",
        },
      },
      {
        id: "delamination",
        icon: "📏",
        label: pl ? "Pękanie / Rozwarstwianie" : "Weak Layers / Cracking",
        guideId: "cooling_chambers",
        base: pl
          ? [
              "Podnieś temperaturę dyszy o +10°C (za zimny plastik nie zgrzewa się z dolną warstwą!).",
              "Zmniejsz chłodzenie (Part Fan / Aux Fan) — zbyt silny nawiew zamraża warstwę przed zgrzaniem.",
              "Sprawdź Max Volumetric Speed — przy zbyt szybkim druku hotend nie nadąża topić rdzenia nitki.",
            ]
          : [
              "Raise nozzle temp by +10C (too cold prevents polymer chains from fusing across layers!).",
              "Lower Part Fan & Aux Fan — excessive cooling freezes strands before they weld.",
              "Verify Max Volumetric Speed — outrunning hotend melt capacity creates brittle layers.",
            ],
        byMat: {
          PLA: pl ? "PLA/Silk: 220–225°C (Silk wymaga wyższej temp i max 60 mm/s na ścianie!)." : "PLA/Silk: 220–225C (PLA Silk needs higher temp and max 60 mm/s outer walls!).",
          PETG: pl ? "PETG: 250–255°C • Part Fan max 30–40% (100% fan czyni PETG kruchym jak szkło!)." : "PETG: 250–255C • Cap Part Fan at 30–40% (100% fan makes PETG brittle!).",
          ABS: pl ? "ABS/ASA: Komora min 50°C • Part Fan 10–20% • Zero przeciągów!" : "ABS/ASA: Chamber min 50C • Part Fan 10–20% • Zero cold drafts!",
          TPU: pl ? "TPU: 228–235°C • Part Fan 30–50% • Max Vol Speed 3 mm³/s." : "TPU: 228–235C • Part Fan 30–50% • Max Vol Speed 3 mm³/s.",
          CF: pl ? "PA-CF: 280–295°C • Part Fan 0–15% • Wyżarzanie 90°C/6h wzmacnia spoiny!" : "PA-CF: 280–295C • Part Fan 0–15% • Annealing 90C/6h boosts layer bond!",
        },
      },
      {
        id: "elephant",
        icon: "🐘",
        label: pl ? "Stopa słonia (Elephant Foot)" : "Elephant Foot (Squished Base)",
        guideId: "tolerances",
        base: pl
          ? [
              "Ustaw 'Elephant foot compensation' na 0.15–0.20 mm (zakładka Quality).",
              "Obniż temperaturę stołu o -5°C po 1. warstwie i dodaj w CAD fazkę Chamfer 0.5–1.0 mm na spodzie.",
              "Sprawdź 1st Layer Flow Ratio (obniż na 0.95 jeśli spód wyraźnie wylewa się na boki).",
            ]
          : [
              "Set 'Elephant foot compensation' to 0.15–0.20 mm under Quality settings.",
              "Drop bed temp -5C after layer 1 and add a 0.5–1.0 mm bottom Chamfer in CAD.",
              "Check 1st Layer Flow Ratio (lower to 0.95 if the first layer squishes wide).",
            ],
        byMat: {
          PLA: pl ? "PLA: Comp 0.15 mm • Stół 55–60°C (nie 70°C — PLA mięknie przy 60°C!)." : "PLA: Comp 0.15 mm • Bed 55–60C (never 70C — PLA softens at 60C!).",
          PETG: pl ? "PETG: Comp 0.18 mm • Stół 75°C." : "PETG: Comp 0.18 mm • Bed 75C.",
          ABS: pl ? "ABS/ASA: Comp 0.20 mm • Stół 100°C (nie wyżej niż trzeba)." : "ABS/ASA: Comp 0.20 mm • Bed 100C.",
          TPU: pl ? "TPU: Comp 0.15 mm • Stół 40°C." : "TPU: Comp 0.15 mm • Bed 40C.",
          CF: pl ? "CF: Comp 0.15 mm • Zawsze fazuj dolną krawędź w CAD." : "CF: Comp 0.15 mm • Always chamfer bottom edges in CAD.",
        },
      },
      {
        id: "ringing",
        icon: "🦓",
        label: pl ? "Prążki VFA / Ghosting" : "VFA / Ringing / Ghosting",
        guideId: "noise_vibration",
        base: pl
          ? [
              "Uruchom ponownie kalibrację rezonansów (Input Shaping / Vibration Compensation) i sprawdź paski XY.",
              "Postaw drukarkę na ciężkiej płycie betonowej 40×40 cm + piance zamiast na chybotliwym biurku.",
              "Puść test VFA w OrcaSlicer — na CoreXY prędkość 150–180 mm/s daje często MNIEJ prążków niż 80 mm/s!",
            ]
          : [
              "Re-run Input Shaping / Vibration Compensation and check XY belt tension.",
              "Place printer on a heavy 40×40 cm concrete paver + foam pad instead of a wobbly desk.",
              "Run OrcaSlicer's VFA speed test — 150–180 mm/s on CoreXY often beats 80 mm/s for smooth walls!",
            ],
        byMat: {
          PLA: pl ? "PLA: Przełącz na PLA Matte (ukrywa 80% VFA) lub ustaw Outer Wall 150–170 mm/s." : "PLA: Switch to PLA Matte (hides 80% of VFA) or tune Outer Wall to 150–170 mm/s.",
          PETG: pl ? "PETG: Błyszczący PETG uwypukla VFA — ustaw stałą prędkość ścian zewnętrznych 100–130 mm/s." : "PETG: Glossy PETG highlights VFA — keep outer wall speed uniform at 100–130 mm/s.",
          ABS: pl ? "ABS/ASA: Accel Outer Wall 3000–4000 mm/s² + stabilna temperatura komory." : "ABS/ASA: Outer Wall Accel 3000–4000 mm/s² + steady chamber temp.",
          TPU: pl ? "TPU: Wolne równe 30–40 mm/s eliminuje falowanie." : "TPU: Uniform 30–40 mm/s removes wall ripples.",
          CF: pl ? "CF: Matowe włókna niemal całkowicie maskują VFA." : "CF: Matte carbon texture naturally conceals VFA.",
        },
      },
      {
        id: "seam",
        icon: "🪡",
        label: pl ? "Brzydki szew (Z-Seam)" : "Visible / Bulging Z-Seam",
        guideId: "seams_surface",
        base: pl
          ? [
              "Włącz 'Scarf Joint Seam' (Contour, długość 15–20 mm, 10 kroków) — szew znika na cylindrach!",
              "Skalibruj K-Factor / Pressure Advance (zły K robi dziurę albo zgrubienie dokładnie na szwie).",
              "Namaluj ręcznie linię szwu (Seam Painting) w tylnym, ostrym narożniku modelu.",
            ]
          : [
              "Enable 'Scarf Joint Seam' (Contour, length 15–20 mm, 10 steps) — erases seams on cylinders!",
              "Calibrate K-Factor / Pressure Advance (bad PA creates gaps or bulges right at the seam).",
              "Use Seam Painting to hide the seam cleanly inside a sharp rear corner.",
            ],
        byMat: {
          PLA: pl ? "PLA: Scarf Seam + K-Factor ~0.020 • Seam Gap 8–10%." : "PLA: Scarf Seam + K-Factor ~0.020 • Seam Gap 8–10%.",
          PETG: pl ? "PETG: Scarf Seam + K-Factor ~0.035–0.045 • Wipe before external loop ON." : "PETG: Scarf Seam + K-Factor ~0.035–0.045 • Wipe before external loop ON.",
          ABS: pl ? "ABS/ASA: K-Factor ~0.025–0.035 • Seam Aligned." : "ABS/ASA: K-Factor ~0.025–0.035 • Seam Aligned.",
          TPU: pl ? "TPU: Bez Scarf Seam (użyj Aligned + Wipe on loops)." : "TPU: Skip Scarf Seam (use Aligned + Wipe on loops).",
          CF: pl ? "CF: Scarf Seam na PLA-CF/PETG-CF daje praktycznie bezszwowe obudowy!" : "CF: Scarf Seam on PLA-CF/PETG-CF yields virtually seamless enclosures!",
        },
      },
      {
        id: "clog",
        icon: "🚫",
        label: pl ? "Zator dyszy / Brak ekstruzji" : "Nozzle Clog / Under-Extrusion",
        guideId: "error_codes",
        base: pl
          ? [
              "Wykonaj Cold Pull: grzej 250°C (przepchnij PLA) → schłódź do 95°C → stanowczo wyciągnij filament!",
              "Sprawdź Heat Creep: przy PLA w zamkniętym P1S/X1C uchyl górną szybę lub drzwi (komora >38°C topi PLA w ekstruderze!).",
              "Sprawdź czy filament z drobinkami (CF/Wood/Marble/Glow) nie był puszczony przez dyszę 0.2 mm.",
            ]
          : [
              "Run a Cold Pull: heat to 250C (push PLA) → cool to 95C → pull firmly upward!",
              "Check for Heat Creep: on enclosed P1S/X1C crack the top glass/door open for PLA (chamber >38C jams extruder!).",
              "Verify abrasive/filled filaments (CF/Wood/Marble/Glow) weren't run through a 0.2 mm nozzle.",
            ],
        byMat: {
          PLA: pl ? "PLA: Otwórz drzwi/szybę w P1S/X1C! Cold Pull na 95°C czyści dyszę w 2 min." : "PLA: Vent door/top lid on P1S/X1C! 95C Cold Pull clears partial clogs in 2 min.",
          PETG: pl ? "PETG: Po PETG przepłucz dyszę PLA na 250°C zanim przejdziesz na niższe temperatury." : "PETG: Purge at 250C when switching down from PETG to PLA.",
          ABS: pl ? "ABS/ASA: Jeśli zmieniasz z ABS na PLA, przepchnij 100 mm PLA w 255°C żeby wypchnąć resztki ABS!" : "ABS/ASA: When swapping ABS→PLA, purge 100 mm PLA at 255C to flush high-temp residue!",
          TPU: pl ? "TPU: Zbyt szybki druk zgniótł filament w zębatkach — zwolnij Max Vol Speed do 2.5 mm³/s." : "TPU: Excessive speed buckled filament in gears — cap Max Vol Speed to 2.5 mm³/s.",
          CF: pl ? "CF/Wood: Przejdź na dyszę 0.6 mm ze stali hartowanej." : "CF/Wood: Step up to a 0.6 mm hardened steel nozzle.",
        },
      },
      {
        id: "firstlayer",
        icon: "🧲",
        label: pl ? "Zła 1. warstwa (Szpary / Fale)" : "Bad 1st Layer (Gaps / Ripples)",
        guideId: "build_plates",
        base: pl
          ? [
              "Sprawdź w Bambu Studio czy wybrany typ płyty (Textured PEI vs Smooth PEI) zgadza się z fizyczną płytą!",
              "Oczyść końcówkę dyszy z resztek plastiku przed poziomowaniem (brudna dysza fałszuje Z-offset!).",
              "Umyj płytę płynem do naczyń i włącz Auto Bed Leveling przed drukiem (na A1 sprawdź 3 śrubki mocowania grzałki hotendu!).",
            ]
          : [
              "Verify the selected Build Plate in Bambu Studio (Textured vs Smooth PEI) matches your physical plate!",
              "Wipe molten ooze off the nozzle tip before bed leveling (ooze skews Z-offset probe!).",
              "Wash plate with dish soap, enable Bed Leveling (on A1/A1 Mini check the 3 heater-block screws behind the hotend!).",
            ],
        byMat: {
          PLA: pl ? "PLA: Textured PEI 60°C • 1st Layer Speed 40–50 mm/s." : "PLA: Textured PEI 60C • 1st Layer Speed 40–50 mm/s.",
          PETG: pl ? "PETG: Textured PEI 75–80°C • 1st Layer Speed 35 mm/s (nie wciskaj zbyt nisko!)." : "PETG: Textured PEI 75–80C • 1st Layer Speed 35 mm/s (don't over-squish!).",
          ABS: pl ? "ABS/ASA: Textured/Engineering 100°C + cienka warstwa kleju w sztyfcie." : "ABS/ASA: Textured/Engineering 100C + thin glue stick coat.",
          TPU: pl ? "TPU: 1st Layer 25 mm/s • Na Smooth PEI ZAWSZE daj klej rozdzielający!" : "TPU: 1st Layer 25 mm/s • On Smooth PEI ALWAYS apply glue stick as release agent!",
          CF: pl ? "PA-CF: Engineering/Textured 100°C + klej PVP + wolna 1. warstwa 30 mm/s." : "PA-CF: Engineering/Textured 100C + PVP glue + slow 30 mm/s 1st layer.",
        },
      },
    ];
  };
})();
