/** Bilingual PL/EN human-readable descriptions & A1 Mini guidance for Bambu Studio preset fields. */

export type FieldCategory = "gcode" | "temp" | "flow" | "cooling" | "retract" | "speed" | "other";

export interface ProfileFieldInfo {
  cat: FieldCategory;
  pl: string;
  en: string;
  hint_pl?: string;
  hint_en?: string;
}

export const PROFILE_FIELD_INFO: Record<string, ProfileFieldInfo> = {
  machine_start_gcode: {
    cat: "gcode",
    pl: "G-code startowy drukarki — sekwencja nagrzewania, homingu (G28), poziomowania (G29), kalibracji i linii prime przed 1. warstwą.",
    en: "Printer Start G-code — preheat, homing (G28), bed leveling (G29), flow calibration, and prime line before layer 1.",
    hint_pl: "A1 mini: zawsze zachowuj G29.2 S1 (siatka stołu) i M109 ≥175°C; nigdy nie używaj M190 R (błąd HMS stołu).",
    hint_en: "A1 mini: always keep G29.2 S1 (bed mesh) and M109 >=175°C; never use M190 R (HMS bed limit error).",
  },
  machine_end_gcode: {
    cat: "gcode",
    pl: "G-code końcowy — retrakcja anty-nitka, cięcie i cofanie AMS, chłodzenie stołu, melodia M1006 i parkowanie głowicy.",
    en: "Printer End G-code — anti-ooze retract, AMS cut/unload, bed cooldown, M1006 finish melody, and parking.",
    hint_pl: "A1 mini: max Z = 180 mm, max Y = 185 mm, max stół = 80°C. Unikaj M190 R.",
    hint_en: "A1 mini: max Z = 180 mm, max Y = 185 mm, max bed = 80°C. Avoid M190 R.",
  },
  before_layer_change_gcode: {
    cat: "gcode",
    pl: "G-code wykonywany przed każdą zmianą warstwy (np. zmiana prędkości M220 od 2. warstwy).",
    en: "G-code executed before each layer change (e.g. M220 speed change from layer 2).",
  },
  layer_change_gcode: {
    cat: "gcode",
    pl: "G-code wykonywany zaraz po przejściu na kolejną warstwę.",
    en: "G-code executed right after advancing to the next layer.",
  },
  change_filament_gcode: {
    cat: "gcode",
    pl: "Sekwencja zmiany filamentu AMS (cięcie, wycofanie, ładowanie i czyszczenie koloru w rynnie).",
    en: "AMS filament swap sequence (cut, unload, load, and purge in the chute).",
  },
  time_lapse_gcode: {
    cat: "gcode",
    pl: "G-code wyzwalacza kamery timelapse i czujnika zatoru dyszy (G39.3 Clump Detection).",
    en: "Timelapse camera trigger and nozzle clump detection (G39.3) G-code.",
  },
  machine_pause_gcode: {
    cat: "gcode",
    pl: "G-code wykonywany podczas pauzy wydruku (np. wymiana szpuli lub wkładanie magnesów).",
    en: "G-code executed on print pause (e.g. filament swap or inserting magnets).",
  },
  filament_start_gcode: {
    cat: "gcode",
    pl: "Dodatkowy G-code wstrzykiwany przy starcie konkretnego filamentu (np. ustawienie PA K przez M900).",
    en: "Extra G-code injected when this filament starts (e.g. M900 Pressure Advance).",
  },
  filament_end_gcode: {
    cat: "gcode",
    pl: "Dodatkowy G-code wykonywany po zakończeniu drukowania tym filamentem.",
    en: "Extra G-code executed when finishing with this filament.",
  },
  nozzle_temperature: {
    cat: "temp",
    pl: "Docelowa temperatura dyszy (°C) od 2. warstwy.",
    en: "Target nozzle temperature (°C) from layer 2 onward.",
    hint_pl: "A1 mini: PLA 215–230°C (wyżej dla dysz 0.6/0.8 mm), PETG 245–260°C, TPU 225–240°C. Maks. 300°C.",
    hint_en: "A1 mini: PLA 215–230°C (higher for 0.6/0.8 mm), PETG 245–260°C, TPU 225–240°C. Max 300°C.",
  },
  nozzle_temperature_initial_layer: {
    cat: "temp",
    pl: "Temperatura dyszy na 1. warstwie (°C) — wpływa na przyczepność i brak nitkowania na starcie.",
    en: "First-layer nozzle temperature (°C) — controls adhesion and initial ooze.",
  },
  nozzle_temperature_range_low: {
    cat: "temp",
    pl: "Minimalna zalecana temperatura dyszy dla tego filamentu (°C).",
    en: "Minimum recommended nozzle temperature for this filament (°C).",
  },
  nozzle_temperature_range_high: {
    cat: "temp",
    pl: "Maksymalna bezpieczna temperatura dyszy dla tego filamentu (°C).",
    en: "Maximum safe nozzle temperature for this filament (°C).",
  },
  textured_plate_temp: {
    cat: "temp",
    pl: "Temperatura stołu dla płyty Textured PEI (°C) od 2. warstwy.",
    en: "Textured PEI build plate temperature (°C) from layer 2.",
    hint_pl: "A1 mini: maks. 80°C! PLA 60–65°C, PETG 70–75°C, TPU 35–40°C.",
    hint_en: "A1 mini: max 80°C! PLA 60–65°C, PETG 70–75°C, TPU 35–40°C.",
  },
  textured_plate_temp_initial_layer: {
    cat: "temp",
    pl: "Temperatura płyty Textured PEI na 1. warstwie (°C) — o 2–5°C wyższa poprawia trzymanie narożników.",
    en: "First-layer Textured PEI bed temperature (°C) — +2–5°C improves corner adhesion.",
  },
  hot_plate_temp: {
    cat: "temp",
    pl: "Temperatura dla gładkiej płyty Smooth PEI / High Temp (°C).",
    en: "Smooth PEI / High Temp plate temperature (°C).",
    hint_pl: "PETG na Smooth PEI wymaga kleju jako separatora!",
    hint_en: "PETG on Smooth PEI requires glue stick as a release agent!",
  },
  hot_plate_temp_initial_layer: {
    cat: "temp",
    pl: "Temperatura gładkiej płyty Smooth PEI na 1. warstwie (°C).",
    en: "First-layer Smooth PEI / High Temp plate temperature (°C).",
  },
  supertack_plate_temp: {
    cat: "temp",
    pl: "Temperatura dla płyty Bambu Cool Plate SuperTack (°C) — zwykle 45°C PLA, 70°C PETG.",
    en: "Bambu Cool Plate SuperTack temperature (°C) — typically 45°C PLA, 70°C PETG.",
  },
  supertack_plate_temp_initial_layer: {
    cat: "temp",
    pl: "Temperatura płyty SuperTack na 1. warstwie (°C).",
    en: "First-layer SuperTack plate temperature (°C).",
  },
  cool_plate_temp: {
    cat: "temp",
    pl: "Temperatura dla płyty Cool Plate (°C) — 0 wyłącza obsługę tej płyty.",
    en: "Cool Plate bed temperature (°C) — 0 disables this plate.",
  },
  cool_plate_temp_initial_layer: {
    cat: "temp",
    pl: "Temperatura płyty Cool Plate na 1. warstwie (°C).",
    en: "First-layer Cool Plate temperature (°C).",
  },
  filament_max_volumetric_speed: {
    cat: "flow",
    pl: "Maksymalny przepływ objętościowy (mm³/s) — realny kaganiec prędkości, chroniący przed niedolewaniem i przeskakiwaniem ekstrudera.",
    en: "Maximum volumetric flow (mm³/s) — true melt-rate cap preventing under-extrusion and extruder skipping.",
    hint_pl: "A1 mini: 0.2 mm → 3–4.5 | 0.4 mm → PLA 21–23, PETG 13–15 | 0.6/0.8 mm → PLA 24–27, PETG 17–19, PETG HF 22–24 mm³/s.",
    hint_en: "A1 mini: 0.2 mm -> 3–4.5 | 0.4 mm -> PLA 21–23, PETG 13–15 | 0.6/0.8 mm -> PLA 24–27, PETG 17–19, PETG HF 22–24 mm³/s.",
  },
  filament_flow_ratio: {
    cat: "flow",
    pl: "Współczynnik podawania materiału (Flow Ratio) — kompensuje puchnięcie i tolerancję średnicy filamentu.",
    en: "Extrusion multiplier (Flow Ratio) — compensates for filament swelling and diameter tolerance.",
    hint_pl: "Typowo: PLA 0.96–0.98, PETG 0.93–0.95, TPU 0.98–1.00.",
    hint_en: "Typical: PLA 0.96–0.98, PETG 0.93–0.95, TPU 0.98–1.00.",
  },
  pressure_advance: {
    cat: "flow",
    pl: "Współczynnik Pressure Advance (PA K) — wyrównuje ciśnienie w dyszy na narożnikach i szwach.",
    en: "Pressure Advance (PA K) — sharpens corners and reduces seam bulges.",
    hint_pl: "A1 mini Direct Drive: 0.2 mm ~0.040 | 0.4 mm ~0.020–0.030 | 0.6 mm ~0.018–0.024 | 0.8 mm ~0.014–0.020.",
    hint_en: "A1 mini Direct Drive: 0.2 mm ~0.040 | 0.4 mm ~0.020–0.030 | 0.6 mm ~0.018–0.024 | 0.8 mm ~0.014–0.020.",
  },
  enable_pressure_advance: {
    cat: "flow",
    pl: "Włącza zapisany współczynnik Pressure Advance (1 = ON, 0 = OFF / użyj domyślnego z drukarki).",
    en: "Enables preset Pressure Advance value (1 = ON, 0 = OFF / printer default).",
  },
  filament_density: {
    cat: "flow",
    pl: "Gęstość filamentu (g/cm³) — używana przez slicer i SpoolPilot do dokładnego liczenia gramów.",
    en: "Filament density (g/cm³) — used by slicer and SpoolPilot for accurate gram calculation.",
    hint_pl: "PLA Basic ~1.24, PLA Matte ~1.31, PETG ~1.27, TPU ~1.21.",
    hint_en: "PLA Basic ~1.24, PLA Matte ~1.31, PETG ~1.27, TPU ~1.21.",
  },
  fan_min_speed: {
    cat: "cooling",
    pl: "Minimalna prędkość wentylatora chłodzenia wydruku (%).",
    en: "Minimum part-cooling fan speed (%).",
    hint_pl: "PLA: 60–80%, PETG: 20–35% (zbyt mocny nawiew osłabia PETG!), TPU: 50–70%.",
    hint_en: "PLA: 60–80%, PETG: 20–35% (excess cooling weakens PETG!), TPU: 50–70%.",
  },
  fan_max_speed: {
    cat: "cooling",
    pl: "Maksymalna prędkość wentylatora chłodzenia na szybkich/małych warstwach (%).",
    en: "Maximum part-cooling fan speed on short layers (%).",
  },
  overhang_fan_speed: {
    cat: "cooling",
    pl: "Prędkość wentylatora na nawisach i mostach (%) — zapobiega opadaniu krawędzi.",
    en: "Fan speed on overhangs and bridges (%) — prevents curling edges.",
  },
  overhang_fan_threshold: {
    cat: "cooling",
    pl: "Próg nawisu (%), od którego uruchamiany jest nawiew na nawisy (np. 25%).",
    en: "Overhang threshold (%) triggering extra overhang cooling (e.g. 25%).",
  },
  close_fan_the_first_x_layers: {
    cat: "cooling",
    pl: "Liczba pierwszych warstw z całkowicie wyłączonym wentylatorem (poprawia przyczepność do stołu).",
    en: "Number of initial layers with part fan completely off (improves bed adhesion).",
    hint_pl: "PLA: 1 warstwa, PETG: 3 warstwy, TPU: 2 warstwy.",
    hint_en: "PLA: 1 layer, PETG: 3 layers, TPU: 2 layers.",
  },
  slow_down_layer_time: {
    cat: "cooling",
    pl: "Minimalny czas trwania warstwy (s) — drukarka zwalnia na małych detalach, żeby plastik zdążył ostygnąć.",
    en: "Minimum layer time (s) — slows down on small details so plastic cools before the next layer.",
    hint_pl: "Dla dyszy 0.6/0.8 mm zwiększ do 6–9 s (grube ścieżki stygną wolniej!).",
    hint_en: "For 0.6/0.8 mm nozzles raise to 6–9 s (thick extrusions hold more heat!).",
  },
  slow_down_min_speed: {
    cat: "cooling",
    pl: "Minimalna prędkość druku (mm/s), do jakiej slicer może zwolnić przy chłodzeniu krótkiej warstwy.",
    en: "Minimum print speed (mm/s) when slowing down for layer cooling.",
  },
  fan_cooling_layer_time: {
    cat: "cooling",
    pl: "Próg czasu warstwy (s), poniżej którego wentylator płynnie przyspiesza z Min do Max.",
    en: "Layer time threshold (s) below which fan ramps from Min to Max speed.",
  },
  filament_retraction_length: {
    cat: "retract",
    pl: "Długość retrakcji (mm) przy przejazdach — ogranicza nitkowanie (stringing).",
    en: "Retraction length (mm) during travel moves — reduces stringing.",
    hint_pl: "A1 mini Direct Drive: 0.2 mm → 0.45 | 0.4 mm → 0.6 | 0.6/0.8 mm → 0.8–0.95 | TPU → 0.0–0.4 mm. Nie przekraczaj 1.5 mm!",
    hint_en: "A1 mini Direct Drive: 0.2 mm -> 0.45 | 0.4 mm -> 0.6 | 0.6/0.8 mm -> 0.8–0.95 | TPU -> 0.0–0.4 mm. Keep under 1.5 mm!",
  },
  filament_retraction_speed: {
    cat: "retract",
    pl: "Prędkość retrakcji (mm/s) — typowo 30–40 mm/s dla PLA/PETG, 20–25 mm/s dla TPU.",
    en: "Retraction speed (mm/s) — typically 30–40 mm/s for PLA/PETG, 20–25 mm/s for TPU.",
  },
  filament_z_hop: {
    cat: "retract",
    pl: "Wysokość podskoku osi Z (Z-Hop, mm) dla tego filamentu — chroni przed uderzaniem dyszy w zawinięte krawędzie.",
    en: "Filament-specific Z-hop lift height (mm) — prevents nozzle strikes on curled edges.",
    hint_pl: "0.2 mm → 0.25 | 0.4 mm → 0.4–0.5 | 0.6/0.8 mm → 0.5–0.7 mm.",
    hint_en: "0.2 mm -> 0.25 | 0.4 mm -> 0.4–0.5 | 0.6/0.8 mm -> 0.5–0.7 mm.",
  },
  filament_z_hop_types: {
    cat: "retract",
    pl: "Typ ruchu Z-Hop (Spiral Lift / Slope Lift / Normal Lift / Auto Lift) — Spiral Lift najlepiej ucina nitki na PLA i PETG.",
    en: "Z-Hop trajectory type (Spiral / Slope / Normal / Auto Lift) — Spiral Lift cuts stringing best on PLA/PETG.",
  },
  z_hop: {
    cat: "retract",
    pl: "Domyślna wysokość podskoku Z-Hop w profilu drukarki (mm).",
    en: "Default machine profile Z-hop height (mm).",
  },
  z_hop_types: {
    cat: "retract",
    pl: "Domyślny typ ruchu Z-Hop w profilu drukarki.",
    en: "Default machine profile Z-hop trajectory type.",
  },
  retract_lift_above: {
    cat: "retract",
    pl: "Aktywuj Z-Hop dopiero powyżej tej wysokości Z (mm) — 0.2 mm chroni 1. warstwę przed smugami.",
    en: "Enable Z-hop only above this Z height (mm) — 0.2 mm keeps layer 1 clean.",
  },
  retract_lift_below: {
    cat: "retract",
    pl: "Wyłącz Z-Hop powyżej tej wysokości Z (mm) — 0 oznacza brak górnego limitu.",
    en: "Disable Z-hop above this Z height (mm) — 0 means no upper limit.",
  },
  filament_wipe: {
    cat: "retract",
    pl: "Wycieranie dyszy po obrysie podczas retrakcji (1 = ON, 0 = OFF) — bardzo skuteczne na 0.6/0.8 mm i PETG.",
    en: "Wipe nozzle along perimeter during retraction (1 = ON, 0 = OFF) — great for 0.6/0.8 mm nozzles & PETG.",
  },
  filament_wipe_distance: {
    cat: "retract",
    pl: "Dystans wycierania dyszy (mm) — dla dysz 0.6/0.8 mm zalecane 1.8–2.5 mm.",
    en: "Nozzle wipe distance (mm) — 1.8–2.5 mm recommended for 0.6/0.8 mm nozzles.",
  },
  layer_height: {
    cat: "speed",
    pl: "Wysokość warstwy (mm) — zwykle 25–70% średnicy dyszy (dla 0.4 mm: 0.12–0.28; dla 0.8 mm: 0.24–0.56 mm).",
    en: "Layer height (mm) — typically 25–70% of nozzle diameter (0.4 mm: 0.12–0.28; 0.8 mm: 0.24–0.56 mm).",
  },
  initial_layer_print_height: {
    cat: "speed",
    pl: "Wysokość 1. warstwy (mm) — grubsza 1. warstwa łatwiej niweluje nierówności płyty.",
    en: "First-layer height (mm) — slightly thicker first layer improves bed tolerance.",
  },
  wall_loops: {
    cat: "speed",
    pl: "Liczba obrysów (ścian) modelu — mocniej wpływa na wytrzymałość niż samo wypełnienie.",
    en: "Number of perimeter wall loops — drives part strength more than infill %.",
  },
  sparse_infill_density: {
    cat: "speed",
    pl: "Gęstość wypełnienia (%) — np. 15% na co dzień, 25–35% dla części obciążonych.",
    en: "Sparse infill density (%) — e.g. 15% daily, 25–35% structural parts.",
  },
  sparse_infill_pattern: {
    cat: "speed",
    pl: "Wzór wypełnienia — Gyroid i Crosshatch nie powodują zahaczania dyszy (w przeciwieństwie do Grid!).",
    en: "Infill pattern — Gyroid and Crosshatch avoid nozzle collisions (unlike Grid!).",
  },
  outer_wall_speed: {
    cat: "speed",
    pl: "Prędkość ścian zewnętrznych (mm/s) — niższa prędkość daje bardziej równomierny połysk i lepsze wymiary.",
    en: "Outer wall speed (mm/s) — lower speed gives more uniform sheen and dimensional accuracy.",
  },
  inner_wall_speed: {
    cat: "speed",
    pl: "Prędkość ścian wewnętrznych (mm/s).",
    en: "Inner wall speed (mm/s).",
  },
  initial_layer_speed: {
    cat: "speed",
    pl: "Prędkość 1. warstwy (mm/s) — typowo 40–50 mm/s na A1 mini dla pewnego przyklejenia.",
    en: "First-layer print speed (mm/s) — typically 40–50 mm/s on A1 mini for solid adhesion.",
  },
  bridge_speed: {
    cat: "speed",
    pl: "Prędkość drukowania mostów w powietrzu (mm/s) — typowo 25–50 mm/s.",
    en: "Bridge printing speed (mm/s) — typically 25–50 mm/s.",
  },
  seam_position: {
    cat: "other",
    pl: "Pozycja szwu (aligned / nearest / back / random) — gdzie każda warstwa się zaczyna i kończy.",
    en: "Seam placement (aligned / nearest / back / random) — where each layer starts and ends.",
  },
  brim_type: {
    cat: "other",
    pl: "Typ kołnierza (brim) stabilizującego model na stole (no_brim / outer_only / brim_ears / auto_brim).",
    en: "Brim type for bed adhesion (no_brim / outer_only / brim_ears / auto_brim).",
  },
};

export function fieldInfo(key: string): ProfileFieldInfo | undefined {
  return PROFILE_FIELD_INFO[key];
}

export function fieldCategory(key: string): FieldCategory {
  const known = PROFILE_FIELD_INFO[key];
  if (known) return known.cat;
  const k = key.toLowerCase();
  if (/gcode|g_code/.test(k)) return "gcode";
  if (/temp|bed_type/.test(k)) return "temp";
  if (/flow|volumetric|pressure_advance|density|shrinkage/.test(k)) return "flow";
  if (/fan|cool|slow_down/.test(k)) return "cooling";
  if (/retract|z_hop|wipe|deretract/.test(k)) return "retract";
  if (/speed|accel|jerk|layer_height|wall|infill/.test(k)) return "speed";
  return "other";
}
