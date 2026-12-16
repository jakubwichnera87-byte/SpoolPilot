import type { Language } from "../types/domain";

// The Python wizard and saved slicer profiles use these strings as keys.
// Translate the displayed text without altering a command, profile or option value.
const names: Record<string, [string, string]> = {
  "Textured PEI Plate (Teksturowana)": ["Textured PEI plate", "Płyta PEI teksturowana"],
  "Smooth PEI / High Temp Plate (Gładka)": ["Smooth PEI / high temperature plate", "Płyta PEI gładka / wysokotemperaturowa"],
  "Zamiennik PEO / PEY / Holo (Bez QR)": ["Third-party PEO / PEY / Holo (no QR)", "Zamiennik PEO / PEY / Holo (bez QR)"],
  "100 mm (fabryczny)": ["100 mm (factory)", "100 mm (fabryczne)"],
  "50 mm (połowa)": ["50 mm (half)", "50 mm (połowa)"],
  "25 mm (Poop Saver)": ["25 mm (reduced waste)", "25 mm (mniej odpadu)"],
  "10 mm (minimum)": ["10 mm (minimum)", "10 mm (minimum)"],
  "Auto Lift": ["Auto lift", "Automatyczne"],
  "Spiral Lift": ["Spiral lift", "Spiralne"],
  "Slope Lift": ["Slope lift", "Po skosie"],
  "Normal Lift": ["Normal lift", "Pionowe"],
  "Fabryczna Bambu": ["Bambu default", "Fabryczna Bambu"],
  "Cisza (Mute)": ["Mute", "Wycisz"],
  "☕ Codzienny Express (AMS)": ["☕ Everyday express (AMS)", "☕ Szybki start (AMS)"],
  "🛡️ Fabryczny (Baza)": ["🛡️ Factory defaults", "🛡️ Ustawienia fabryczne"],
  "🌙 Nocny Cichy": ["🌙 Quiet night", "🌙 Cichy tryb nocny"],
  "🔁 Seryjny (Ten sam kolor)": ["🔁 Repeat (same colour)", "🔁 Seria (ten sam kolor)"],
  "❄️ PETG Safe (Czekaj 39°C)": ["❄️ PETG (wait for 39°C)", "❄️ PETG (czekaj do 39°C)"],
  "🫧 TPU / Szpula Zewnętrzna": ["🫧 TPU / external spool", "🫧 TPU / szpula zewnętrzna"],
  "🧪 Nowa Płyta / Pełna Kalibracja": ["🧪 New plate / full calibration", "🧪 Nowa płyta / pełna kalibracja"],
};

const english: Record<string, string> = {
  "Tryb Ultra Start (BEZ ładowania AMS)": "Ultra Start (AMS loading disabled)",
  "Melodia startowa OFF": "Start melody off",
  "Melodia końcowa OFF": "End melody off",
  "Grzanie równoległe ON": "Parallel heating on",
  "Wygrzewanie stołu Heat Soak (2 min)": "Bed heat soak (2 min)",
  "Test wibracji OFF": "Vibration test off",
  "Szorowanie dyszy OFF": "Nozzle wipe off",
  "ABL G29 OFF (pewne G28 T145 + siatka G29.2 S1)": "ABL G29 off (G28 T145 and G29.2 S1 mesh retained)",
  "ABL G29 WYMUSZONY": "Force ABL G29",
  "Kalibracja przepływu M983 OFF": "Flow calibration M983 off",
  "Kalibracja przepływu M983 WYMUSZONA": "Force flow calibration M983",
  "Krótka linia prime 35 mm": "Short prime line (35 mm)",
  "Brak linii prime": "No prime line",
  "Wykrywanie splątania OFF": "Tangle detection off",
  "Wykrywanie płyty QR OFF": "Plate QR check off",
  "Redukcja hałasu silników OFF": "Motor noise reduction off",
  "Lampka głowicy OFF": "Toolhead light off",
  "Timelapse całkowicie wyłączony": "Timelapse disabled",
  "Sprawdzanie zatorów (Clump G39.3) OFF": "Clump check G39.3 off",
  "Wykrywanie spaghetti M981 OFF": "Spaghetti detection M981 off",
  "Bez cofania filamentu do AMS": "Leave filament loaded after the print",
  "Anty-nitka: czyszczenie końcówki dyszy na szczotce po druku": "Brush the nozzle tip after printing",
  "Stopniowe wygrzewanie Anti-Warp (55°C przez 2 min przed omiataniem LAN MQTT)": "Anti-warp hold at 55°C for 2 min before the LAN MQTT sweep",
  "Stopniowe wygrzewanie Anti-Warp (55°C przez 2 min bez M190 R)": "Anti-warp hold at 55°C for 2 min without M190 R",
  "Sygnał wizualny: 3× mrugnięcie LED (MQTT A1/A1 mini/P1S + M960 X1C)": "Three LED flashes (MQTT on A1/A1 mini/P1S, M960 on X1C)",
  "Poza Foto / Podgląd (Y180 + lampka ON)": "Photo position (Y180, light on)",
  "Prezentacja wydruku": "Present finished print",
  "Z-Hop: OFF (0 mm — szybki przejazd bez podskoków)": "Z-hop off (0 mm)",
  "Brak G29.2 S1 (siatka stołu)!": "Missing G29.2 S1 (bed mesh).",
  "Brak jawnego czekania na grzanie dyszy M109 (≥175°C) w Start G-code!": "Start G-code has no explicit M109 wait for nozzle heating to at least 175°C.",
  "Wykryto M190 R (wywołuje błąd HMS limitu stołu na A1 mini!)": "M190 R detected. This triggers a bed temperature limit error on the A1 mini.",
  "UWAGA: Ładowanie AMS jest wyłączone!": "Warning! AMS loading is disabled.",
  "Uwaga: Filament zostanie w głowicy po wydruku (przed zmianą użyj Unload)": "Filament will stay in the toolhead. Use Unload before changing filament.",
  "Uwaga: Auto-Eject tylko dla małych modeli na Textured PEI!": "Use auto-eject only for small models on textured PEI.",
  "Brak ładowania AMS (M620/M621) w start G-code!": "Missing AMS loading sequence (M620/M621) in start G-code.",
  "Brak włączenia siatki stołu (G29.2 S1)!": "Bed mesh is not enabled (G29.2 S1).",
  "Niezbalansowane bloki M620/M621 lub M622/M623!": "M620/M621 or M622/M623 blocks do not match.",
  "Wysoki model: chłodzenie CoreXY wyłącznie Aux P2 + Komora P3 (P1 wyłączony nad wiperem)": "Tall CoreXY model. Only AUX P2 and chamber P3 cooling, P1 off above the wiper.",
  "Pominięto Auto-Eject: funkcja jest przeznaczona wyłącznie dla drukarek bedslinger (A1 / A1 mini), a nie CoreXY (P1/X1/H2D)!": "Auto-eject skipped. Only supported on A1 and A1 mini bed slingers. Unsupported on CoreXY (P1/X1/H2D).",
  "Dodano miękki Auto-Eject (bezpiecznik M17 Y0.3 + strażnik PLA/Textured PEI + blokada tyłu stołu + G28 Y)": "Soft auto-eject (M17 Y0.3, PLA/textured PEI check, rear travel limit, G28 Y)",
  "Soft-Torque Auto-Eject był już obecny (pominięto duplikat)": "Soft auto-eject already present. Skipped duplicate.",
  "Chłodzenie końcowe było już skonfigurowane (pominięto duplikat)": "Final cooling already configured. Skipped duplicate.",
  "Omiatanie LAN MQTT było już obecne (pominięto duplikat)": "LAN MQTT sweep already present. Skipped duplicate.",
  "Hybrydowe chłodzenie dual-mode było już obecne (pominięto duplikat)": "Hybrid cooling already present. Skipped duplicate.",
};

export function studioText(value: string, language: Language): string {
  const polish = language === "pl";
  for (const [source, labels] of Object.entries(names)) value = value.split(source).join(labels[polish ? 1 : 0]);
  if (polish) return value.replace(/(\d\.\d) nozzle$/, "$1 mm").replace(" (Klasyk)", " (klasyczny)");
  if (Object.hasOwnProperty.call(english, value)) return english[value]!;
  return value
    .replace("Krótkie 'Pip'", "Short beep").replace("Potrójne 'Pip-Pip-Pip'", "Triple beep")
    .replace("Cichy 'Zen Gong' (spokojny)", "Quiet Zen gong").replace(" (Klasyk)", " (classic)")
    .replace("Fanfara Zwycięstwa (FF Victory)", "Victory fanfare")
    .replace("Głośność melodii startowej:", "Start volume").replace("Głośność melodii końcowej:", "End volume")
    .replace("Ustawiono melodię startową:", "Start melody ·").replace("Ustawiono melodię końcową:", "End melody ·")
    .replace("Flush startowy:", "Initial purge ·").replace("Płyta:", "Plate ·")
    .replace("Prędkość od 2. warstwy:", "Speed from layer 2 ·").replace("(Nocny)", "(night)")
    .replace("Stół po druku:", "Bed after print ·").replace("powyżej", "above").replace("poniżej", "below")
    .replace("Niezbalansowane", "Mismatched").replace(" w Start", " in start G-code").replace(" w Timelapse", " in timelapse")
    .replace("Spokojne dochłodzenie po Anti-Warp", "Gentle cooling after anti-warp")
    .replace("Bezpieczne chłodzenie", "Cooling").replace("s nadmuchu +10 mm z omiataniem; dla wysokich modeli:", "s airflow with sweep at +10 mm. Tall models use")
    .replace("Omiatanie +10 mm nad modelem do", "Sweep 10 mm above the model to")
    .replace("; dla wysokich:", ". Tall models use").replace("ciche pasywne", "passive cooling")
    .replace("bez P1 nad wiperem", "with P1 off over the wiper").replace("P1 wył. nad wiperem", "P1 off over the wiper")
    .replace("samo Aux P2+Komora P3 (P1 wył.)", "only AUX P2 and chamber P3 (P1 off)")
    .replace("samo P2+P3", "only P2 and P3").replace("auto-parkowanie", "auto park")
    .replace("Hybrydowe Chłodzenie Auto do", "Hybrid cooling to")
    .replace("(Cloud/Offline: czasówka G-code • LAN Developer: dogaszenie MQTT do dokładnego termistora!)",
      "(timed G-code in Cloud or offline mode, MQTT sensor readings in LAN Developer mode)")
    .replace("Wysoka temperatura stołu", "High bed temperature").replace("Limit dla tej drukarki to", "The printer limit is")
    .replace("— zachowaj zapas!", "Allow a margin.").replace("Niebezpiecznie wysoki", "Dangerously high")
    .replace("zalecane", "recommended").replace("Plik zawiera", "The file contains")
    .replace("ukrytych brył-modyfikatorów (mogą spowalniać druk)", "hidden modifiers that may slow down printing")
    .replace(/^Wykryto komendę M190 R .+$/, "M190 R can trigger a false bed temperature error on the A1 mini (HMS 0300-0100-0003-0008). Remove it in the wizard.");
}
